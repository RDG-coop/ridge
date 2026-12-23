"""LandFX DWG import (0.13, Fen 261123): only the plants of a LandFX planting plan, with their ids.

In a LandFX drawing each plant is a block placed (an INSERT) on a plant layer (LP-TREE, LP-SHRB …)
carrying LandFX's own "PLANT" data (extended entity data, XDATA): its code ("FAG SYL"), category
(Trees, Shrubs, Perennials, Ferns/Grasses), botanical and common names, size ("5 gal."), status
("Existing"), type (TREES, SHRUBS), symbol (the block's name, "LAFX-TREE-SIMP-026") and canopy
size. Ridge reads those and nothing else in the drawing.

DWG is a closed format: the free LibreDWG's ``dwgread`` turns it into JSON (installed separately,
like PDAL: ``brew install libredwg`` on a Mac). The plants keep the drawing's coordinates, which
are taken to be the project's CRS (LandFX draws in State Plane feet); a drawing that lands off the
site is said, never placed silently.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import ifcopenshell.util.element

from .pset_cache import cached_pset

PLANT_APP = "PLANT"  # LandFX's XDATA application name on its plant blocks
CONCEPT_APP = "DGPLANT"  # … on its concept plants (Design Graphics: "DECIDUOUS SM", Fen 261125)
CANDIDATES = ("/opt/homebrew/bin/dwgread", "/usr/local/bin/dwgread", "/usr/bin/dwgread")
INSTALL = ("Install LibreDWG (Mac, in Terminal: brew install libredwg; Windows: its win64 zip from "
           "https://github.com/LibreDWG/libredwg/releases, its folder added to PATH), or in AutoCAD Save As a DXF "
           "and import that instead (nothing to install)")  # fmt: skip
INSTALL_MAC = "brew install libredwg"
# 0.105.32 (Fen 261223: "theres only a button to copy the mac install command. Can you add a second button to copy
# the windows URL?"): where its Windows zip is downloaded from
INSTALL_WINDOWS = "https://github.com/LibreDWG/libredwg/releases"
INSTALL_STEPS = (
    "Reading a LandFX .dwg needs LibreDWG (free).\n"
    "Mac: open Terminal and run:  brew install libredwg   (Homebrew: https://brew.sh)\n"
    "Windows: download libredwg-…-win64.zip from https://github.com/LibreDWG/libredwg/releases, unzip it, and add "
    "its folder to PATH (or set RIDGE_DWGREAD to its dwgread.exe).\n"
    "Or, with nothing to install: in AutoCAD, Save As › AutoCAD DXF, and import the .dxf."
)
# DWG INSUNITS → feet in one drawing unit (the ones a site plan uses)
UNITS = {1: 1 / 12.0, 2: 1.0, 4: 1 / 304.8, 5: 1 / 30.48, 6: 1 / 0.3048, 0: 1.0}


class DwgError(RuntimeError):
    """The drawing can't be read (plain words)."""


@dataclass
class DwgPlant:
    symbol: str  # the block's name: the plant symbol (LAFX-TREE-SIMP-026), the plant type's name
    code: str  # "FAG SYL"
    category: str  # Trees, Shrubs, Perennials, Ferns/Grasses
    botanical: str
    common: str
    size: str  # "5 gal."
    status: str  # "Existing" or ""
    kind: str  # TREES, SHRUBS …
    canopy: float  # canopy diameter (drawing units), 0 if none
    x: float
    y: float
    rotation: float
    layer: str
    xdata: list = None  # LandFX's data as it was, [(DXF group code, value)], for the export back (0.15)
    block_scale: float = 1.0  # the block's scale in the drawing (LandFX: the canopy)
    concept: bool = False  # a LandFX concept plant (DGPLANT: a size and kind, no species yet)

    @property
    def kind_name(self) -> str:
        """The Ridge plant kind it belongs to: its species (botanical name: 0.23, Fen 261203, "Type ▸
        Species ▸ Plant"; one LandFX symbol can stand for several species); a concept plant's
        description; else its symbol."""
        if self.concept and self.common:
            return f"{self.common} (concept)"
        return self.botanical.strip() if self.botanical and self.botanical.strip() else self.symbol


def dwgread_path() -> str | None:
    """LibreDWG's dwgread: RIDGE_DWGREAD, then PATH, then the usual Homebrew places."""
    env = os.environ.get("RIDGE_DWGREAD")
    if env and Path(env).exists():
        return env
    found = shutil.which("dwgread")
    if found:
        return found
    return next((c for c in CANDIDATES if Path(c).exists()), None)


def to_json(path, dwgread=None) -> dict:
    """The drawing as LibreDWG's JSON."""
    exe = dwgread or dwgread_path()
    if not exe:
        raise DwgError(f"Reading a DWG needs LibreDWG's dwgread. {INSTALL}.")
    out = Path(tempfile.mkdtemp()) / "drawing.json"
    try:
        r = subprocess.run([exe, "-O", "JSON", "-o", str(out), str(path)], capture_output=True, text=True,
                           timeout=600)  # fmt: skip
        if not out.exists():
            raise DwgError(f"LibreDWG couldn't read {Path(path).name}: {(r.stderr or r.stdout).strip()[-300:]}")
        # (LibreDWG writes the drawing's own text bytes: not always UTF-8)
        try:
            return json.loads(out.read_bytes().decode("utf-8", errors="replace"), strict=False)
        except json.JSONDecodeError as e:  # (Fen 261203: "Expecting ',' delimiter": his LibreDWG's listing)
            raise BrokenListing(
                f"LibreDWG's dwgread on this computer wrote a broken listing of {Path(path).name} ({e})"
            ) from e
    finally:
        shutil.rmtree(out.parent, ignore_errors=True)


class BrokenListing(ValueError):
    """dwgread's JSON couldn't be read (some LibreDWG builds write it broken)."""


def dwg2dxf_path(dwgread=None) -> str | None:
    """LibreDWG's dwg2dxf: beside dwgread, else on PATH."""
    exe = dwgread or dwgread_path()
    if exe:
        beside = Path(exe).with_name("dwg2dxf" + Path(exe).suffix)
        if beside.exists():
            return str(beside)
    return shutil.which("dwg2dxf")


def via_dxf(path, dwgread=None) -> dict:
    """A DWG read the other way LibreDWG offers: converted to a DXF with dwg2dxf, then read as one."""
    exe = dwg2dxf_path(dwgread)
    if not exe:
        raise DwgError(
            f"LibreDWG couldn't list {Path(path).name}, and its dwg2dxf wasn't found to read it another way. "
            "In AutoCAD, Save As a DXF and import that (nothing to install)."
        )
    out = Path(tempfile.mkdtemp()) / "drawing.dxf"
    try:
        r = subprocess.run([exe, "-y", "-o", str(out), str(path)], capture_output=True, text=True, timeout=600)
        if not out.exists():
            raise DwgError(f"LibreDWG couldn't convert {Path(path).name}: {(r.stderr or r.stdout).strip()[-300:]}")
        return dxf_data(out)
    finally:
        shutil.rmtree(out.parent, ignore_errors=True)


def _names(objs) -> dict:
    return {o["handle"][-1]: o for o in objs if o.get("handle")}


def _ref(byh, ref):
    if isinstance(ref, str):  # (a DXF's: the name itself)
        return {"name": ref}
    if not ref:
        return {}
    return byh.get(ref[-1]) or {}


def plants_in(data: dict) -> tuple[list[DwgPlant], dict]:
    """The LandFX plants of a drawing (model space), and notes {"origin": n left out at (0, 0),
    "unit": feet per drawing unit}."""
    objs = data.get("OBJECTS") or []
    byh = _names(objs)
    out, at_origin = [], 0
    for o in objs:
        if o.get("entity") != "INSERT":
            continue
        eed = o.get("eed") or []
        if not eed or eed[0].get("value") not in (PLANT_APP, CONCEPT_APP):
            continue
        concept = eed[0].get("value") == CONCEPT_APP
        if o.get("entmode", 2) != 2:  # (in a block or on a sheet: not a plant on the plan)
            continue
        text = [str(x.get("value") or "") for x in eed if x.get("code") == 0]
        nums = [float(x.get("value") or 0.0) for x in eed if x.get("code") == 40]

        def t(k, text=text):
            return text[k].strip() if k < len(text) else ""

        x, y = (o.get("ins_pt") or [0.0, 0.0])[:2]
        if x == 0.0 and y == 0.0:  # a plant at the drawing's origin: a legend's, not the plan's
            at_origin += 1
            continue
        if concept:  # [1] its id, [3] category, [5] description, [11] kind, [12] symbol
            out.append(
                DwgPlant(
                    symbol=t(12) or str(_ref(byh, o.get("block_header")).get("name") or ""), code=t(1),
                    category=t(3), botanical="", common=t(5), size="", status="", kind=t(11),
                    canopy=nums[0] if nums else 0.0, x=float(x), y=float(y),
                    rotation=float(o.get("rotation") or 0.0), layer=str(_ref(byh, o.get("layer")).get("name") or ""),
                    xdata=[(1000 + int(q.get("code") or 0), q.get("value")) for q in eed],
                    block_scale=float((o.get("scale") or [1.0])[0] or 1.0), concept=True,
                )
            )  # fmt: skip
            continue
        size = t(8).split("|")
        status = "Existing" if "existing" in t(8).lower() or t(3).lower().startswith("ex ") else ""
        symbol = t(12) or str(_ref(byh, o.get("block_header")).get("name") or "")
        out.append(
            DwgPlant(
                symbol=symbol, code=t(2), category=t(3), botanical=t(5), common=t(6),
                size=size[0] if size and size[0].lower() != "existing" else "", status=status, kind=t(11),
                canopy=nums[0] if nums else 0.0, x=float(x), y=float(y), rotation=float(o.get("rotation") or 0.0),
                layer=str(_ref(byh, o.get("layer")).get("name") or ""),
                xdata=[(1000 + int(q.get("code") or 0), q.get("value")) for q in eed],
                block_scale=float((o.get("scale") or [1.0])[0] or 1.0),
            )
        )  # fmt: skip
    units = (data.get("HEADER") or {}).get("INSUNITS")
    return out, {"origin": at_origin, "unit": UNITS.get(units, 1.0)}


def read(path, dwgread=None) -> tuple[list[DwgPlant], dict]:
    """A LandFX drawing's plants: a .dwg through LibreDWG, a .dxf (AutoCAD's Save As DXF) by Ridge
    itself, nothing to install (Fen 261125)."""
    if str(path).lower().endswith(".dxf"):
        return plants_in(dxf_data(path))
    try:
        return plants_in(to_json(path, dwgread))
    except BrokenListing as e:  # the other way: converted to a DXF (Fen 261203), and said which
        from . import log

        log.note(f"{e}: read it through dwg2dxf instead")
        plants, info = plants_in(via_dxf(path, dwgread))
        return plants, {**info, "via": "dwg2dxf"}


def dxf_data(path) -> dict:
    """An ASCII DXF's model-space INSERTs with their XDATA, shaped as LibreDWG's JSON is (what
    plants_in reads): {"HEADER": {"INSUNITS"}, "OBJECTS": [{"entity", "entmode", "eed", "ins_pt",
    "rotation" (radians), "scale", "layer" (its name), "block_header" (its name)}]}."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"AutoCAD Binary DXF"):
        raise DwgError(f"{Path(path).name} is a binary DXF: save it as an ASCII DXF (AutoCAD's default)")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    lines = text.splitlines()
    pairs = _pairs_of(lines)
    header, objs, section, cur, var, app = {}, [], "", None, "", ""

    def done():
        if cur is not None and cur.get("entity") == "INSERT":
            objs.append(cur)

    for code, value in pairs:
        try:
            c = int(code)
        except ValueError:
            continue
        v = value.strip()
        if c == 0:
            done()
            cur = None
            if v == "SECTION":
                section = ""
            elif v in ("ENDSEC", "EOF"):
                section = ""
            elif section in ("ENTITIES", "BLOCKS") and v == "INSERT":
                cur = {"entity": "INSERT", "entmode": 2 if section == "ENTITIES" else 0, "eed": [],
                       "ins_pt": [0.0, 0.0, 0.0], "rotation": 0.0, "scale": [1.0, 1.0, 1.0]}  # fmt: skip
                app = ""
            continue
        if c == 2 and not section and cur is None and v in ("HEADER", "ENTITIES", "BLOCKS", "TABLES", "OBJECTS",
                                                               "CLASSES"):  # fmt: skip
            section = v
            continue
        if section == "HEADER":
            if c == 9:
                var = v
            elif var == "$INSUNITS" and c == 70:
                header["INSUNITS"] = int(v)
            continue
        if cur is None:
            continue
        if c == 1001:
            app = v
        elif app:
            if 1000 <= c < 1100 and app.lower() in ("landfx", "plant", "dgplant"):
                val = float(v) if 1010 <= c < 1060 else (int(v) if 1060 <= c < 1080 else value.rstrip("\r"))
                cur["eed"].append({"code": c - 1000, "value": val})
        elif c == 67 and v == "1":
            cur["entmode"] = 1  # (on a sheet)
        elif c == 8:
            cur["layer"] = v
        elif c == 2:
            cur["block_header"] = v
        elif c in (10, 20, 30):
            cur["ins_pt"][(c - 10) // 10] = float(v)
        elif c in (41, 42, 43):
            cur["scale"][c - 41] = float(v)
        elif c == 50:
            cur["rotation"] = math.radians(float(v))
    done()
    return {"HEADER": header, "OBJECTS": objs}


def _pairs_of(lines) -> list:
    """A DXF's (group code, value) pairs. A value broken over two lines (a text with a line break in
    it, as LibreDWG's dwg2dxf writes some) would put every pair after it out of step: a line that
    isn't a group code where one is due is skipped, and the pairs are back in step."""
    out, i, n = [], 0, len(lines)
    while i < n - 1:
        code = lines[i].strip()
        if not code.lstrip("-").isdigit():
            i += 1
            continue
        out.append((code, lines[i + 1]))
        i += 2
    return out


def category_type(category: str, kind: str = "", botanical: str = "") -> str:
    """A LandFX category to Ridge's plant type: Tree, Shrub, Forb or Grass (Fen 261202). LandFX's
    "Ferns/Grasses": a fern (by its genus) is a Forb, anything else in it a Grass."""
    c = (category or kind).lower()  # (the category first: LandFX's type puts perennials under SHRUBS)
    if "tree" in c:
        return "Tree"
    if "shrub" in c:
        return "Shrub"
    if "grass" in c or "sedge" in c:
        name = f"{kind} {botanical} {category}".lower()
        return "Forb" if "fern" in name.replace("ferns/", "") or any(g in name for g in FERN_GENERA) else "Grass"
    return "Forb"


FERN_GENERA = ("adiantum", "athyrium", "dennstaedtia", "dryopteris", "matteuccia", "onoclea", "osmunda",
               "osmundastrum", "polystichum", "pteridium", "thelypteris", "woodsia", "cystopteris",
               "gymnocarpium", "asplenium", "blechnum", "polypodium")  # fmt: skip


def place(project, plants: list[DwgPlant], sid, grade=None, scale: float = 1.0, offset=(0.0, 0.0)) -> dict:
    """Put the drawing's plants in the project: a plant type per species (made the first time, with
    the drawing's code, names, category and canopy), a plant at each place. A drawing coordinate
    times scale, plus offset, is the project CRS's (1 and 0 when LandFX drew in the same State Plane
    feet). Plants more than 2,000 ft off the site are left out and counted. Returns {"placed",
    "types_new", "off_site", "types"}."""
    import shapely

    from . import plants as ridge_plants
    from .plantlibrary import key_of, species_name
    from .sampling import GradeSampler

    grade = grade or GradeSampler(project, sid)
    types = {key_of(species_name(t)): t for t in ridge_plants.species_types(project).values()}
    ft = 0.3048 / project.length_unit.metres  # project units in a foot
    try:
        from . import zones

        site = zones.fine_region(project)
        if site is None or site.is_empty:
            site = zones.get(project).get("project_area")
        site = None if site is None or site.is_empty else site.buffer(2000 * ft)
    except Exception:  # noqa: BLE001 (no zones yet: every plant is placed)
        site = None
    new, placed, off = 0, 0, 0
    for pl in plants:
        e, n = pl.x * scale + offset[0], pl.y * scale + offset[1]
        lx, ly = project.to_local_xy(e, n)
        if site is not None and not site.contains(shapely.Point(lx, ly)):
            off += 1
            continue
        t = types.get(key_of(pl.kind_name))
        if t is None:
            spread = pl.canopy * scale * project.map_scale**-1 if pl.canopy else None
            t = ridge_plants.add_species(project, pl.kind_name, pl.botanical or None, spread=spread)
            props = {"Code": pl.code, "Botanical": pl.botanical, "Common": pl.common, "Symbol": pl.symbol,
                     "Category": pl.category, "PlantType": category_type(pl.category, pl.kind, pl.botanical),
                     "PlantedSize": pl.size, "Concept": pl.concept}  # fmt: skip
            project._set_pset(t, "Ridge_PlantType", {k: v for k, v in props.items() if v})
            ridge_plants.set_plant_type(project, t, category_type(pl.category, pl.kind, pl.botanical))
            types[key_of(pl.kind_name)] = t
            new += 1
        el = ridge_plants.add_plant(project, t, e, n, grade, sid=sid)
        if pl.status:
            project._set_pset(el, "Ridge_Plant", {"Status": pl.status})
        if pl.xdata:  # (kept so the export puts it back as LandFX had it: 0.15)
            lfx = {"LandFXData": json.dumps(pl.xdata), "LandFXLayer": pl.layer, "LandFXScale": float(pl.block_scale),
                   "LandFXRotation": float(pl.rotation), "LandFXSymbol": pl.symbol}  # fmt: skip
            project._set_pset(el, "Ridge_Plant", {k: v for k, v in lfx.items() if v not in (None, "")})
            if not (cached_pset(t, "Ridge_PlantType") or {}).get("LandFXData"):
                project._set_pset(
                    t, "Ridge_PlantType", {k: lfx[k] for k in ("LandFXData", "LandFXLayer", "LandFXScale")}
                )
        placed += 1
    return {"placed": placed, "types_new": new, "off_site": off, "types": len({p.kind_name for p in plants}),
            "concept": sum(1 for p in plants if p.concept)}  # fmt: skip


# ---------- the export back to LandFX (0.15, Fen 261123) ----------

APP = "LandFX"  # the XDATA application LandFX's plant data is under


def _dxf_text(v) -> str:
    """A DXF string: ASCII, anything else as AutoCAD's \\U+XXXX."""
    return "".join(c if 32 <= ord(c) < 127 else f"\\U+{ord(c):04X}" for c in str(v))


def _pairs(pairs) -> str:
    out = []
    for code, v in pairs:
        if isinstance(v, float):
            v = repr(float(v))
        out.append(f"{code:>3}\n{_dxf_text(v) if isinstance(v, str) else v}")
    return "\n".join(out) + "\n"


def export_dxf(project, path, sid, pid=None, scale: float = 1.0, offset=(0.0, 0.0)) -> dict:
    """The project's LandFX plants as a DXF to Insert (or XREF) into the LandFX drawing: each plant
    as LandFX's own block (its symbol) on its layer at its place now, with LandFX's PLANT data as
    the drawing had it (a plant added here takes its kind's). Plants Removed in phase pid (or gone)
    are left out. A map coordinate minus offset, over scale, is the drawing's (the import's
    inverse). AutoCAD keeps the drawing's own block definitions; the DXF's (a circle each) are
    only for opening it alone. Returns {"written", "no_landfx" (plants of kinds LandFX never
    had), "removed", "path"}."""
    from . import phases, states
    from . import plants as ridge_plants

    pid = pid or phases.phases(project)[0]["id"]
    rows, layers, blocks = [], set(), set()
    no_lfx, removed = 0, 0
    for el in ridge_plants.plants(project):
        if not states.visible(project, el, sid):
            continue
        st = ridge_plants.status_in(project, el, pid)
        if st in ("Remove", ridge_plants.GONE):
            removed += 1
            continue
        t = ifcopenshell.util.element.get_type(el)
        own = cached_pset(el, "Ridge_Plant") or {}
        kind = (cached_pset(t, "Ridge_PlantType") or {}) if t is not None else {}
        raw = own.get("LandFXData") or kind.get("LandFXData")
        if not raw:
            no_lfx += 1
            continue
        xdata = [(int(c), v) for c, v in json.loads(raw)]
        layer = str(own.get("LandFXLayer") or kind.get("LandFXLayer") or "LP-PLANT")
        bs = float(own.get("LandFXScale") or kind.get("LandFXScale") or 1.0)
        x, y, _z = states.position(project, el, sid)
        e, n = project.to_map_xy(x, y)
        dx, dy = (float(e) - offset[0]) / scale, (float(n) - offset[1]) / scale
        block = str(own.get("LandFXSymbol") or kind.get("Symbol") or t.Name)  # (its own LandFX symbol: 0.23)
        rows.append((layer, block, dx, dy, bs, float(own.get("LandFXRotation") or 0.0), xdata))
        layers.add(layer)
        blocks.add(block)
    head = _pairs([(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (0, "ENDSEC")])
    tables = [(0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, len(layers))]
    for la in sorted(layers):
        tables += [(0, "LAYER"), (2, la), (70, 0), (62, 3), (6, "CONTINUOUS")]
    tables += [(0, "ENDTAB"), (0, "TABLE"), (2, "APPID"), (70, 2)]
    for app in ("ACAD", APP):
        tables += [(0, "APPID"), (2, app), (70, 0)]
    tables += [(0, "ENDTAB"), (0, "ENDSEC")]
    blk = [(0, "SECTION"), (2, "BLOCKS")]
    for b in sorted(blocks):  # (a stand-in: the drawing's own definition is the one kept)
        blk += [
            (0, "BLOCK"),
            (8, "0"),
            (2, b),
            (70, 0),
            (10, 0.0),
            (20, 0.0),
            (30, 0.0),
            (3, b),
            (0, "CIRCLE"),
            (8, "0"),
            (10, 0.0),
            (20, 0.0),
            (30, 0.0),
            (40, 0.5),
            (0, "ENDBLK"),
            (8, "0"),
        ]
    blk += [(0, "ENDSEC")]
    ents = [(0, "SECTION"), (2, "ENTITIES")]
    for layer, b, dx, dy, bs, rot, xdata in rows:
        ents += [(0, "INSERT"), (8, layer), (2, b), (10, dx), (20, dy), (30, 0.0), (41, bs), (42, bs), (43, bs),
                 (50, math.degrees(rot)), (1001, APP), *xdata]  # fmt: skip
    ents += [(0, "ENDSEC"), (0, "EOF")]
    path = Path(path)
    path.write_text(head + _pairs(tables) + _pairs(blk) + _pairs(ents), encoding="ascii")
    return {"written": len(rows), "no_landfx": no_lfx, "removed": removed, "path": str(path)}
