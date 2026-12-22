"""LandFX plant data: RDG's schedule processor and its plant sizes on Ridge's plants.

From RDG's "LandFX Schedule Processor" (QGIS script) and "LandFX Points Processor" (Blender
add-on), 2026-08: four LandFX exports (Plant Schedule, As Planted Sizes, Growth Rates,
Height/Width reference) make the Processed Template (one row per plant symbol: mature and
planted height, width and age); its values then go on the plants. In Ridge they go on the
plant types (IfcTypeProduct, property set Ridge_PlantType), so QGIS and Blender both see them
and the plant symbols draw at their sizes. A value changed by hand is locked: re-importing the
schedule doesn't overwrite it (as the Blender add-on's edit locks).

The calculations are the script's own:
* mature height / width: the mean of the flagged range columns' values (Height/Width reference);
* mature age: Growth Rates by type and the flagged rate (slow, moderate, fast);
* planted width: trees from CANOPY ("15'"), others from As Planted Sizes by type and size;
  trees' planted height scaled from the mature shape;
* planted age: planted width / mature width × mature age.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .pset_cache import cached_pset

HEIGHT_COLUMNS = [
    "< 6IN. HT.", "6 - 18IN. HT.", "18 - 36IN. HT.", "3 - 6FT. HT.", "6 - 10FT. HT.", "10 - 15FT. HT.",
    "15 - 25FT. HT.", "25 - 40FT. HT.", "40 - 65FT. HT.", "> 65FT. HT.",
]  # fmt: skip
WIDTH_COLUMNS = [
    "< 1FT. W.", "1 - 3FT. W.", "3 - 6FT. W.", "6 - 10FT. W.", "10 - 15FT. W.", "15 - 25FT. W.", "25 - 40FT. W.",
    "40 - 65FT. W.", "65 - 90FT. W.",
]  # fmt: skip
PT_HEADERS = [
    "Symbol", "Type", "Code", "Botanical Name", "Common Name",
    "Mature Height", "Mature Width", "Mature Age", "Planted Height", "Planted Width", "Planted Age",
]  # fmt: skip
NUMERIC = PT_HEADERS[5:]
PSET = "Ridge_PlantType"
# Processed Template column -> Ridge_PlantType property (MatureSpread is what the symbols draw)
PROPS = {
    "Type": "PlantType", "Code": "Code", "Botanical Name": "Botanical", "Common Name": "Common",
    "Mature Height": "MatureHeight", "Mature Width": "MatureSpread", "Mature Age": "MatureAge",
    "Planted Height": "PlantedHeight", "Planted Width": "PlantedWidth", "Planted Age": "PlantedAge",
}  # fmt: skip


class SheetError(ValueError):
    """A spreadsheet can't be read; the message says which and why."""


class Sheet:
    """The first sheet of an .xls / .xlsx / .csv file as rows of values (header first)."""

    def __init__(self, rows: list):
        self.rows = rows

    @classmethod
    def read(cls, path) -> Sheet:
        path = Path(path)
        if not path.exists():
            raise SheetError(f"{path.name} wasn't found")
        if path.suffix.lower() == ".csv":
            with open(path, newline="", encoding="utf-8-sig") as fh:
                return cls([[_num(v) for v in row] for row in csv.reader(fh)])
        for reader in (cls._xlrd, cls._gdal):
            try:
                return reader(path)
            except ImportError:
                continue
        raise SheetError(
            f"{path.name}: no spreadsheet reader here (xlrd or GDAL). Save it as .csv, or use Install Ridge "
            "dependencies in QGIS."
        )

    @classmethod
    def _xlrd(cls, path):
        import xlrd

        sh = xlrd.open_workbook(str(path)).sheet_by_index(0)
        return cls([[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)])

    @classmethod
    def _gdal(cls, path):
        from osgeo import gdal, ogr

        gdal.UseExceptions()
        gdal.SetConfigOption("OGR_XLS_HEADERS", "DISABLE")
        gdal.SetConfigOption("OGR_XLSX_HEADERS", "DISABLE")
        gdal.SetConfigOption("OGR_XLS_FIELD_TYPES", "STRING")
        ds = ogr.Open(str(path))
        if ds is None:
            raise SheetError(f"{path.name} couldn't be opened as a spreadsheet")
        lyr = ds.GetLayer(0)
        n = lyr.GetLayerDefn().GetFieldCount()
        rows = [[_num(f.GetField(i)) if f.IsFieldSet(i) else "" for i in range(n)] for f in lyr]
        return cls(rows)

    @property
    def header(self) -> list:
        return [str(v).strip() for v in self.rows[0]] if self.rows else []

    def body(self):
        return self.rows[1:]


def _num(v):
    if isinstance(v, (int, float)) or v is None:
        return "" if v is None else v
    s = str(v).strip()
    try:
        return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else s
    except ValueError:
        return s


def _norm(s) -> str:
    return str(s).strip().lower()


def _feet(val):
    """'15'' -> 15.0 (a canopy width); anything else (e.g. '48" o.c.') -> ''."""
    m = re.match(r"^([\d.]+)'$", str(val).strip())
    return float(m.group(1)) if m else ""


class ScheduleProcessor:
    """The four LandFX exports -> Processed Template rows (RDG's script, as a class)."""

    def __init__(self, plant_schedule, as_planted, growth_rates, height_width):
        self.ps = Sheet.read(plant_schedule) if not isinstance(plant_schedule, Sheet) else plant_schedule
        ap = Sheet.read(as_planted) if not isinstance(as_planted, Sheet) else as_planted
        gr = Sheet.read(growth_rates) if not isinstance(growth_rates, Sheet) else growth_rates
        hw = Sheet.read(height_width) if not isinstance(height_width, Sheet) else height_width
        self.hw_h, self.hw_w = {}, {}
        for r in hw.body():
            if len(r) > 4:
                {"height": self.hw_h, "width": self.hw_w}.get(_norm(r[0]), {})[str(r[1]).strip()] = r[4]
        self.ap = {(_norm(r[0]), _norm(r[1])): (r[2], r[3]) for r in ap.body() if len(r) > 3 and r[0] and r[1]}
        self.gr = {(_norm(r[0]), _norm(r[1])): r[2] for r in gr.body() if len(r) > 2 and r[0] and r[1]}

    def rows(self) -> list[dict]:
        head = self.ps.header
        col = {h: i for i, h in enumerate(head)}
        need = ["SYMBOL", "TYPE", "CODE", "BOTANICAL NAME", "COMMON NAME", "SIZE", "CANOPY"]
        missing = [h for h in need + HEIGHT_COLUMNS + WIDTH_COLUMNS if h not in col]
        if missing:
            raise SheetError(f"The Plant Schedule is missing columns: {', '.join(missing[:6])}")
        out, unknown = [], 0
        for r in self.ps.body():
            r = list(r) + [""] * (len(head) - len(r))

            def c(name, r=r):
                return str(r[col[name]]).strip()

            ptype = c("TYPE")
            if not ptype:
                continue
            symbol = c("SYMBOL")
            if not symbol:
                unknown += 1
                symbol = f"Unknown{unknown}"
            hs = [self.hw_h[h] for h in HEIGHT_COLUMNS if r[col[h]] == "X" and h in self.hw_h]
            ws = [self.hw_w[w] for w in WIDTH_COLUMNS if r[col[w]] == "X" and w in self.hw_w]
            mh = round(sum(hs) / len(hs), 2) if hs else ""
            mw = round(sum(ws) / len(ws), 2) if ws else ""
            rates = (("slow", "SLOW GROWTH RATE"), ("moderate", "MODERATE GROWTH RATE"), ("fast", "FAST GROWTH RATE"))
            rate = next((k for k, h in rates if h in col and r[col[h]] == "X"), None)
            age = self.gr.get((_norm(ptype), rate), "") if rate else ""
            if ptype == "TREES":
                pw = _feet(c("CANOPY"))
                ph = round(pw / mw * mh, 2) if pw != "" and mh != "" and mw not in ("", 0) else ""
            else:
                pw, ph = self.ap.get((_norm(ptype), _norm(c("SIZE"))), ("", ""))
            pa = round(pw / mw * age, 1) if pw not in ("", 0) and mw not in ("", 0) and age != "" else ""
            vals = [symbol, ptype, c("CODE"), c("BOTANICAL NAME"), c("COMMON NAME"), mh, mw, age, ph, pw, pa]
            out.append(dict(zip(PT_HEADERS, vals)))
        return out

    @staticmethod
    def write_csv(rows, path) -> Path:
        path = Path(path)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, PT_HEADERS)
            w.writeheader()
            w.writerows(rows)
        return path


def read_template(path) -> list[dict]:
    """A Processed Template (.csv / .xls) as rows."""
    sh = Sheet.read(path)
    head = sh.header
    return [dict(zip(head, r)) for r in sh.body() if any(str(v).strip() for v in r)]


def symbol_of(name: str) -> str:
    """A plant's symbol from its name: Blender's .001 suffixes removed ("LAFX-TREE-SIMP-020.001")."""
    return re.sub(r"(\.\d+)+$", "", str(name or "").strip())


class PlantData:
    """The Processed Template's values on the project's plant types, with edit locks."""

    def __init__(self, project):
        self.project = project

    def types(self) -> list:
        from . import plants

        return list(plants.species_types(self.project).values())

    def values(self, t) -> dict:
        return dict(_pset(t, PSET) or {})

    def locked(self, t) -> set:
        try:
            return set(json.loads(self.values(t).get("Locked") or "[]"))
        except ValueError:
            return set()

    def apply(self, rows) -> dict:
        """Put Processed Template rows on the matching plant types (by symbol, then code, then
        botanical name). Locked values stay. Returns {"matched", "unmatched": [names], "kept"}."""
        by = {}
        for row in rows:
            for k in ("Symbol", "Code", "Botanical Name"):
                v = str(row.get(k, "")).strip()
                if v:
                    by.setdefault(_norm(v), row)
        matched, unmatched, kept = 0, [], 0
        for t in self.types():
            row = by.get(_norm(symbol_of(t.Name)))
            if row is None:
                unmatched.append(t.Name)
                continue
            lock = self.locked(t)
            props = {}
            for col, prop in PROPS.items():
                v = row.get(col, "")
                if v in ("", None):
                    continue
                if prop in lock:
                    kept += 1
                    continue
                props[prop] = float(v) if col in NUMERIC else str(v)
            props["Symbol"] = str(row.get("Symbol", ""))
            if "MatureHeight" in props or "MatureSpread" in props:
                props["SizesArePlaceholder"] = False  # (the schedule's sizes now: plant models are made to them)
            self.project._set_pset(t, PSET, props)
            matched += 1
        return {"matched": matched, "unmatched": unmatched, "kept": kept}

    def edit(self, t, prop, value):
        """A value changed by hand: stored and locked (re-imports keep it)."""
        lock = self.locked(t) | {prop}
        v = float(value) if prop in {PROPS[c] for c in NUMERIC} else str(value)
        extra = {"SizesArePlaceholder": False} if prop in ("MatureHeight", "MatureSpread") else {}
        self.project._set_pset(t, PSET, {prop: v, "Locked": json.dumps(sorted(lock)), **extra})

    def unlock(self, t, prop=None):
        lock = set() if prop is None else self.locked(t) - {prop}
        self.project._set_pset(t, PSET, {"Locked": json.dumps(sorted(lock))})


def _pset(el, name):

    return cached_pset(el, name)
