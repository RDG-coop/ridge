"""The RDG plant library (0.23, Fen 261203): what Ridge knows about each plant species, kept once
for the whole office and copied into each project that uses it.

A LandFX plan gives each plant its place, code, botanical and common name, type and planting size
(a "5 gal." or a 2½" caliper). It doesn't give the mature size, growth rate, seasons or colors: LandFX
keeps those in its own database, and only its Plant Schedule export carries some of them. So Ridge
keeps them here, in four tables of plain CSV files in a folder on the shared drive (Fen: "the shared
drive template works for now"):

* **Species**: one row per botanical name, every value Ridge draws a plant with (feet, years, MMDD).
* **As Planted Sizes**: a type and a container or caliper size give a planted width and height.
* **Growth Rates**: a type and a rate (slow, moderate, fast) give the years to mature size.
* **Height and Width Reference**: the value each of LandFX's height and width ranges stands for.

The last three are rules for the whole office ("can be the same for all projects for now"). Species are
matched by botanical name, capitals and spaces ignored; a cultivar ('Arctic Fire') is its own species.

A project never depends on the library: the values are copied onto its plant types (Ridge_PlantType)
when a species comes in, and the project keeps them; when the library has different values for a
species later, Ridge offers them (`newer`), and nothing changes on its own. A value set by hand in a
project (locked) is never overwritten. Before a table is written, its last version is copied into
Backups/ with the date, so a bad edit can be undone.

CSV because the tables are opened in Excel, merged line by line, and read anywhere.
"""

from __future__ import annotations

import csv
import datetime
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .pset_cache import cached_pset

SPECIES = "Species.csv"
SIZES = "As Planted Sizes.csv"
RATES = "Growth Rates.csv"
RANGES = "Height and Width Reference.csv"
TABLES = {"species": SPECIES, "sizes": SIZES, "rates": RATES, "ranges": RANGES}
TABLE_LABELS = {
    "species": "Species",
    "sizes": "As Planted Sizes",
    "rates": "Growth Rates",
    "ranges": "Height and Width Reference",
}
# what a species carries: its names and type, then every value a plant is drawn with (plantlife.KEYS)
VALUE_KEYS = (
    "MatureHeight", "MatureSpread", "MatureAge", "DeathAge", "LeafOut", "LeafFall", "FallColour", "BloomColour",
    "BloomStart", "BloomEnd", "FruitColour", "FruitStart", "FruitEnd",
)  # fmt: skip
SPECIES_COLUMNS = ("Botanical", "Common", "Code", "Type", *VALUE_KEYS, "GrowthRate", "PlanSymbol", "Updated")
SIZE_COLUMNS = ("Type", "Size", "Width", "Height")
RATE_COLUMNS = ("Type", "Rate", "Years")
RANGE_COLUMNS = ("Kind", "Range", "Value")
COLUMNS = {"species": SPECIES_COLUMNS, "sizes": SIZE_COLUMNS, "rates": RATE_COLUMNS, "ranges": RANGE_COLUMNS}
# what a species needs before its plants are drawn right (the "Needs information" list)
NEEDED = ("MatureHeight", "MatureSpread", "MatureAge")
FEET = ("MatureHeight", "MatureSpread")  # lengths: feet in the library, project units in a project
RATES_KNOWN = ("slow", "moderate", "fast")
# LandFX's types (the Plant Schedule's TYPE) as Ridge's
LANDFX_TYPES = {"trees": "Tree", "shrubs": "Shrub", "evergreen shrubs": "Shrub", "ferns/grasses": "Grass",
                "perennials": "Forb", "groundcovers": "Forb", "vines": "Shrub"}  # fmt: skip


class LibraryError(ValueError):
    """The library can't be read or written (plain words)."""


def key_of(botanical) -> str:
    """How species are matched: the botanical name, capitals, extra spaces and curly quotes aside."""
    s = str(botanical or "").replace("‘", "'").replace("’", "'").replace("“", '"')
    s = s.replace("”", '"').replace("×", "x")
    return re.sub(r"\s+", " ", s).strip().lower()


def _num(v):
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    try:
        return float(s)
    except ValueError:
        return s


@dataclass
class MergeReport:
    """What bringing species in did: added, blanks filled, and where the two disagree (never changed)."""

    added: list = field(default_factory=list)
    filled: list = field(default_factory=list)  # [(botanical, [keys])]
    differ: list = field(default_factory=list)  # [(botanical, key, the library's, the incoming)]
    skipped: int = 0
    twice: list = field(default_factory=list)  # botanical names listed more than once (the first one taken)

    def text(self) -> str:
        parts = []
        if self.added:
            parts.append(f"{len(self.added)} species added")
        if self.filled:
            parts.append(f"blanks filled for {len(self.filled)}")
        if self.differ:
            parts.append(f"{len({d[0] for d in self.differ})} differ from the library (left as they were)")
        if self.twice:
            parts.append(f"{len(set(self.twice))} listed more than once (the first taken)")
        return "; ".join(parts) or "Nothing new"


class PlantLibrary:
    """The office's plant library: its folder and its four tables."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.species: dict[str, dict] = {}
        self.sizes: list[dict] = []
        self.rates: list[dict] = []
        self.ranges: list[dict] = []

    # ---------- reading and writing

    @classmethod
    def open(cls, folder, create: bool = True) -> PlantLibrary:
        """The library in folder (its tables made, empty, when create and they aren't there yet)."""
        lib = cls(folder)
        if not lib.folder.is_dir():
            if not create:
                raise LibraryError(f"The plant library folder {lib.folder} isn't there")
            lib.folder.mkdir(parents=True, exist_ok=True)
        for which in TABLES:
            rows = lib._read(which) if (lib.folder / TABLES[which]).exists() else None
            if rows is None and create:
                lib._write(which, [])
                rows = []
            lib._take(which, rows or [])
        return lib

    def _take(self, which, rows):
        if which == "species":
            self.species = {}
            for r in rows:
                k = key_of(r.get("Botanical"))
                if k:
                    self.species[k] = r
        else:
            setattr(self, which, rows)

    def _read(self, which) -> list[dict]:
        path = self.folder / TABLES[which]
        try:
            raw = path.read_bytes()
        except OSError as e:
            raise LibraryError(f"{TABLES[which]} couldn't be read: {e}") from e
        text = raw.decode("utf-8-sig", errors="replace")
        rows = list(csv.DictReader(text.splitlines()))
        return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in rows]

    def rows(self, which) -> list[dict]:
        if which == "species":
            return sorted(self.species.values(), key=lambda r: key_of(r.get("Botanical")))
        return list(getattr(self, which))

    def _write(self, which, rows, path=None):
        path = Path(path) if path is not None else self.folder / TABLES[which]
        path.parent.mkdir(parents=True, exist_ok=True)
        cols = COLUMNS[which]
        extra = sorted({k for r in rows for k in r} - set(cols))  # (columns someone added are kept)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, [*cols, *extra], extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: ("" if v is None else _out(v)) for k, v in r.items()})

    def save(self, which=None) -> None:
        """Write a table (all of them when which is None), its last version kept in Backups/ first."""
        for w in [which] if which else list(TABLES):
            path = self.folder / TABLES[w]
            if path.exists():
                backups = self.folder / "Backups"
                backups.mkdir(exist_ok=True)
                stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
                shutil.copy2(path, backups / f"{path.stem} {stamp}{path.suffix}")
            self._write(w, self.rows(w))

    def export(self, which, path) -> Path:
        """A table written somewhere else (to open in Excel, or to send)."""
        path = Path(path)
        self._write(which, self.rows(which), path)
        return path

    def import_csv(self, which, path, replace: bool = False) -> MergeReport | int:
        """A table read from a CSV (one exported and edited in Excel, say). Species are merged (blanks
        filled, new ones added; with replace, the file's values win); a rule table replaces the old.
        Saved at once."""
        text = Path(path).read_bytes().decode("utf-8-sig", errors="replace")
        rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(text.splitlines())]
        need = {"species": "Botanical", "sizes": "Size", "rates": "Rate", "ranges": "Range"}[which]
        if rows and need not in rows[0]:
            raise LibraryError(f"{Path(path).name} has no “{need}” column: is it the {TABLE_LABELS[which]} table?")
        if which == "species":
            rep = self.merge(rows, replace=replace)
            self.save("species")
            return rep
        setattr(self, which, rows)
        self.save(which)
        return len(rows)

    # ---------- species

    def find(self, botanical) -> dict | None:
        return self.species.get(key_of(botanical))

    def merge(self, rows, replace: bool = False) -> MergeReport:
        """Species brought in (a Plant Schedule's, a project's, a CSV's): a new one added; a known one's
        blanks filled; where both have a value and they differ, the library's kept (said) unless replace."""
        rep = MergeReport()
        today = datetime.date.today().isoformat()
        seen = set()
        for row in rows:
            k = key_of(row.get("Botanical"))
            if not k:
                rep.skipped += 1
                continue
            if k in seen:  # (a schedule lists a species twice: multi-trunk and single-stem, say)
                rep.twice.append(row.get("Botanical"))
                continue
            seen.add(k)
            new = {c: row.get(c, "") for c in SPECIES_COLUMNS if row.get(c, "") not in (None, "")}
            have = self.species.get(k)
            if have is None:
                self.species[k] = {**{c: "" for c in SPECIES_COLUMNS}, **new, "Updated": today}
                rep.added.append(row.get("Botanical"))
                continue
            filled = []
            for c, v in new.items():
                if c == "Updated":
                    continue
                old = have.get(c, "")
                if old in (None, ""):
                    have[c] = v
                    filled.append(c)
                elif _same(old, v):
                    continue
                elif replace:
                    have[c] = v
                    filled.append(c)
                else:
                    rep.differ.append((have.get("Botanical"), c, old, v))
            if filled:
                have["Updated"] = today
                rep.filled.append((have.get("Botanical"), filled))
        return rep

    # ---------- the office's rules

    def planted_size(self, ptype: str, size: str):
        """(width, height) in feet a plant of this type comes in at this size, or None."""
        t, s = _type_key(ptype), _size_key(size)
        for r in self.sizes:
            if _type_key(r.get("Type")) == t and _size_key(r.get("Size")) == s:
                w, h = _num(r.get("Width")), _num(r.get("Height"))
                if isinstance(w, float) and isinstance(h, float):
                    return w, h
        return None

    def years(self, ptype: str, rate: str):
        """Years to mature size for a type at a growth rate, or None."""
        t, rt = _type_key(ptype), str(rate or "").strip().lower()
        for r in self.rates:
            if _type_key(r.get("Type")) == t and str(r.get("Rate", "")).strip().lower() == rt:
                y = _num(r.get("Years"))
                return y if isinstance(y, float) else None
        return None

    def range_value(self, kind: str, label: str):
        for r in self.ranges:
            if str(r.get("Kind", "")).lower() == kind and str(r.get("Range", "")).strip() == str(label).strip():
                v = _num(r.get("Value"))
                return v if isinstance(v, float) else None
        return None

    def import_landfx_tables(self, as_planted=None, growth_rates=None, height_width=None) -> dict:
        """The office's LandFX tables (Fen's .xls exports) as the library's rule tables. Saved."""
        from .landfx import Sheet

        counts = {}
        if as_planted:
            self.sizes = [{"Type": r[0], "Size": r[1], "Width": _out(r[2]), "Height": _out(r[3])}
                          for r in Sheet.read(as_planted).body() if len(r) > 3 and r[0] and r[1]]  # fmt: skip
            counts["sizes"] = len(self.sizes)
            self.save("sizes")
        if growth_rates:
            self.rates = [{"Type": r[0], "Rate": r[1], "Years": _out(r[2])}
                          for r in Sheet.read(growth_rates).body() if len(r) > 2 and r[0] and r[1]]  # fmt: skip
            counts["rates"] = len(self.rates)
            self.save("rates")
        if height_width:
            self.ranges = [{"Kind": str(r[0]).strip().lower(), "Range": str(r[1]).strip(), "Value": _out(r[4])}
                           for r in Sheet.read(height_width).body() if len(r) > 4 and r[0] and r[1]]  # fmt: skip
            counts["ranges"] = len(self.ranges)
            self.save("ranges")
        return counts

    def species_from_schedule(self, plant_schedule) -> list[dict]:
        """A LandFX Plant Schedule export as species rows: mature height and width from its flagged
        ranges (the Height and Width Reference), the growth rate and years to mature (Growth Rates)."""
        from .landfx import HEIGHT_COLUMNS, WIDTH_COLUMNS, Sheet, SheetError

        sh = Sheet.read(plant_schedule)
        head = [str(h).strip() for h in sh.header]
        col = {h: i for i, h in enumerate(head)}
        if "BOTANICAL NAME" not in col:
            raise SheetError("That isn't a LandFX Plant Schedule: it has no BOTANICAL NAME column")
        out = []
        for r in sh.body():
            r = list(r) + [""] * (len(head) - len(r))

            def c(name, r=r):
                return str(r[col[name]]).strip() if name in col else ""

            bot = c("BOTANICAL NAME")
            if not bot:
                continue
            ptype = LANDFX_TYPES.get(c("TYPE").lower(), "")
            hs = [self.range_value("height", h) for h in HEIGHT_COLUMNS if h in col and c(h).upper() == "X"]
            ws = [self.range_value("width", w) for w in WIDTH_COLUMNS if w in col and c(w).upper() == "X"]
            hs, ws = [v for v in hs if v is not None], [v for v in ws if v is not None]
            rates = (("slow", "SLOW GROWTH RATE"), ("moderate", "MODERATE GROWTH RATE"), ("fast", "FAST GROWTH RATE"))
            rate = next((k for k, h in rates if h in col and c(h).upper() == "X"), "")
            years = self.years(c("TYPE"), rate) if rate else None
            row = {"Botanical": bot, "Common": c("COMMON NAME"), "Code": c("CODE"), "Type": ptype,
                   "MatureHeight": _out(round(sum(hs) / len(hs), 2)) if hs else "",
                   "MatureSpread": _out(round(sum(ws) / len(ws), 2)) if ws else "",
                   "MatureAge": _out(years) if years is not None else "", "GrowthRate": rate}  # fmt: skip
            out.append(row)
        return out

    def merge_schedule(self, plant_schedule) -> MergeReport:
        """Fen 261203: "export the whole Plant Schedule, select the file with Ridge, and ridge would pull the
        needed ones and append them to the main library itself": new species added, blanks filled, and
        where the schedule disagrees with the library, listed (never overwritten). Saved."""
        rep = self.merge(self.species_from_schedule(plant_schedule))
        self.save("species")
        return rep


def _same(a, b) -> bool:
    x, y = _num(a), _num(b)
    if isinstance(x, float) and isinstance(y, float):
        return abs(x - y) < 1e-6
    return str(a).strip().lower() == str(b).strip().lower()


def _out(v):
    if isinstance(v, float):
        return f"{v:g}"
    return v


def _type_key(t) -> str:
    """LandFX's or Ridge's type name as one key ("TREES", "Trees", "Tree" all "tree")."""
    s = str(t or "").strip().lower()
    s = LANDFX_TYPES.get(s, s)
    return str(s).rstrip("s").lower()


def _size_key(s) -> str:
    return re.sub(r"[\s.]+", "", str(s or "").lower())


# ---------- a project's species and the library ----------


def project_row(project, t) -> dict:
    """A project's species as a library row: its names and type, and its own values (feet)."""
    from . import plantlife, plants

    v = plantlife.own_values(t)
    ft = plantlife._ft(project)
    row = {"Botanical": species_name(t), "Common": v.get("Common") or "", "Code": v.get("Code") or "",
           "Type": plants.plant_type(t), "PlanSymbol": v.get("PlanSymbol") or ""}  # fmt: skip
    for k in VALUE_KEYS:
        val, default = plantlife.value(project, t, k)
        if default or val in (None, ""):
            continue
        row[k] = _out(round(float(val) / ft, 3)) if k in plantlife.LENGTHS else _out(val)
    return row


# Names Ridge itself gave a species it made, where a botanical name goes (0.105.23): none of them is one
PLACEHOLDER_NAMES = ("Unknown tree", "Forest (Ridge Points)", "Tree")


def species_name(t) -> str:
    """A plant kind's botanical name: LandFX's (Ridge_PlantType), the standard one (Pset_VegetationCommon),
    else its name. 0.105.23 (Fen 261222: "when a tree was set to 'unknown' from the Ridge Points import, that name
    is fixed, when I change it in the settings below it doesnt change"): a name Ridge put there itself for want of a
    botanical one (`PLACEHOLDER_NAMES`) is none: the species' own Name is what is shown."""

    v = cached_pset(t, "Ridge_PlantType") or {}
    veg = cached_pset(t, "Pset_VegetationCommon") or {}
    standard = str(veg.get("BotanicalName") or "").strip()
    if standard in PLACEHOLDER_NAMES:
        standard = ""
    return str(v.get("Botanical") or standard or t.Name or "").strip()


def needs(project, t) -> list[str]:
    """What a species is missing (NEEDED), by its keys: its mature size still Ridge's placeholder,
    or no mature age of its own."""
    from . import plantlife

    v = plantlife.own_values(t)
    out = []
    for k in NEEDED:
        own = v.get(k)
        placeholder = k in ("MatureHeight", "MatureSpread") and v.get("SizesArePlaceholder") is not False
        if own in (None, "") or placeholder:
            out.append(k)
    return out


def apply(project, lib: PlantLibrary, types=None, update: bool = False) -> dict:
    """The library's values onto the project's species where they have none of their own; with update
    (the offer of `newer` taken), over the values copied before too. Never a value set by hand. Returns
    {"species": how many took values, "values": how many values}."""
    from . import plantlife, plants
    from .landfx import PSET, PlantData

    data = PlantData(project)
    n_sp = n_val = 0
    for t in types if types is not None else plants.species_types(project).values():
        row = lib.find(species_name(t))
        if row is None:
            continue
        locked = data.locked(t)
        props = {}
        ft = plantlife._ft(project)
        for k in VALUE_KEYS:
            val = row.get(k, "")
            if val in ("", None) or k in locked:
                continue
            if not update and not plantlife.value(project, t, k)[1]:  # (it has its own: kept)
                continue
            if k in plantlife.DATES:
                props[k] = plantlife.parse_mmdd(val)
            elif k in plantlife.TEXTS:
                props[k] = plantlife.parse_colour(val)
            else:
                x = _num(val)
                if not isinstance(x, float):
                    continue
                props[k] = x * ft if k in plantlife.LENGTHS else x
        if row.get("Type") and "RidgeType" not in locked and row["Type"] in plantlife.TYPES:
            plants.set_plant_type(project, t, row["Type"])
        if row.get("Common") and not plantlife.own_values(t).get("Common"):
            props["Common"] = row["Common"]
        if props:
            if "MatureHeight" in props or "MatureSpread" in props:
                props["SizesArePlaceholder"] = False
            got = sorted(k for k in props if k in VALUE_KEYS)
            if got:  # (kept with the keys copied before: a value taken later adds to them)
                try:
                    before = set(json.loads(plantlife.own_values(t).get("FromLibrary") or "[]"))
                except ValueError:
                    before = set()
                props["FromLibrary"] = json.dumps(sorted(before | set(got)))
            project._set_pset(t, PSET, props)  # (it empties props: counted first)
            n_sp += 1
            n_val += len(got)
    return {"species": n_sp, "values": n_val}


def newer(project, lib: PlantLibrary) -> list:
    """[(type, [keys])]: species whose library values differ from the project's copy (values set by hand
    in the project aside): what "The office library has newer values for 4 species" offers."""
    from . import plantlife, plants
    from .landfx import PlantData

    data = PlantData(project)
    out = []
    for t in plants.species_types(project).values():
        row = lib.find(species_name(t))
        if row is None:
            continue
        locked = data.locked(t)
        mine = project_row(project, t)
        keys = [k for k in VALUE_KEYS if k not in locked and row.get(k, "") not in ("", None)
                and not _same(row.get(k), mine.get(k, ""))]  # fmt: skip
        if keys:
            out.append((t, keys))
    del plantlife
    return out


def save_species(project, lib: PlantLibrary, types) -> MergeReport:
    """Species of the project into the library (Fen: "Save to office library": the next job won't ask):
    new ones added, the library's blanks filled from the project; where they differ, the project's win
    (it was asked for). Saved."""
    rep = lib.merge([project_row(project, t) for t in types], replace=True)
    lib.save("species")
    return rep


# ---------- where the office library is (a setting of this computer's person: never in the IFC)

ENV = "RIDGE_PLANT_LIBRARY"  # a folder that wins over the setting (tests; a lab's own)


def settings_path() -> Path:
    """Ridge's settings for this person on this computer, shared by both apps (QGIS and Blender ask the
    same folder once)."""
    import os
    import sys

    if os.environ.get("RIDGE_CONFIG_DIR"):  # (0.105.1: each test process its own, tools/test.py)
        return Path(os.environ["RIDGE_CONFIG_DIR"]) / "settings.json"
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Ridge"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home) / "Ridge"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "ridge"
    return base / "settings.json"


def _settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def folder_setting() -> str:
    """The office plant library's folder ("" when none is set yet)."""
    import os

    return os.environ.get(ENV) or str(_settings().get("plant_library") or "")


def symbols_setting() -> str:
    """The style database the office's plan symbols are read from, chosen on this computer ("": the one in the
    office library's folder). 0.105.30 (Fen 261223: "can there be also an option to select a specific file path to
    it?"). Kept with the folder, on each computer: a shared drive's path is another on every colleague's."""
    return str(_settings().get("plan_symbols") or "")


def set_symbols_setting(path) -> None:
    file = settings_path()
    s = _settings()
    s["plan_symbols"] = str(path or "")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(s, indent=1), encoding="utf-8")


def set_folder_setting(folder) -> None:
    path = settings_path()
    s = _settings()
    s["plant_library"] = str(folder or "")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(s, indent=1), encoding="utf-8")
