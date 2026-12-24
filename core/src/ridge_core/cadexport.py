"""The finished linework of a phase as a DXF drawing (0.41, Fen 261209: "A DXF ... export, which exports
the finished linework for the given phase to a set file, and the file path stays so we can 'refresh'
it which overwrites the file"; "export to the layer names that are the CAD standards"; "Lets include
the Z data"; "Start with circles with a center point for now").

Three parts:

* **the layer table** (`Row`, `DEFAULTS`, `table`): which CAD layer each kind of Ridge line goes on, whether
  the layer's name gets a status, its linetype and its pen. RDG's pens (`PENS`): the color number is the
  pen, and the office's plot style (LFX.ctb) turns it into a weight, so a layer only needs its color.
  The office keeps the table as ``CadLayers.csv`` in the office library (the sheet's own columns, so the
  sheet downloaded as CSV is the file); a project remembers the table it last exported with, for a
  computer without the library.
* **the collector** (`collect`): everything shown in the open state, as `Item`s in map coordinates with
  heights, each with the status of the thing it came from.
* **the writer** (`write_dxf`): a plain R12 ASCII DXF, which every CAD program reads: layers with color and
  linetype, 3D polylines, circles, points and text. (R12 has no lineweights: the pen gives the weight.)

Status in a layer's name (Fen 261209): ``-E`` existing, ``-D`` removed in the exported phase, ``-N`` new when
the project has one design phase, ``-N1``, ``-N2`` (the thing's own phase) when it has several; a design state
other than its phase's Base adds its number at the very end (``-N1-1``).
"""

from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import shapely

from . import contours, log
from .pset_cache import cached_pset

PSET = "Ridge_CadExport"
LIBRARY_FILE = "CadLayers.csv"
TEXT_FT = 2.0  # the height of text, feet on the ground (1/10 inch at 1 inch = 20 feet)

# RDG's pens (Land F/X Pen Color and Weight Standards, LFX.ctb): colour number -> what it plots at, mm
PENS = {
    8: 0.13, 13: 0.13, 150: 0.13, 191: 0.13,
    1: 0.25, 4: 0.25, 7: 0.25, 15: 0.25,
    6: 0.35, 11: 0.35, 32: 0.35, 123: 0.35,
    3: 0.50, 5: 0.50, 52: 0.50,
    30: 0.70, 74: 0.70,
    40: 1.00,
    254: 0.13, 253: 0.13, 252: 0.13, 251: 0.25, 250: 0.35, 249: 0.35,  # screened 10% to 60%
    141: 0.50, 140: 0.50, 142: 0.50, 152: 0.50, 154: 0.50, 202: 1.00, 220: 1.00,
}  # fmt: skip

# name -> (description, pattern in drawing units: dash positive, gap negative)
LINETYPES = {
    "CONTINUOUS": ("Solid line", ()),
    "DASHED": ("Dashed __ __ __", (0.5, -0.25)),
    "HIDDEN": ("Hidden _ _ _ _", (0.25, -0.125)),
    "CENTER": ("Center ____ _ ____", (1.25, -0.25, 0.25, -0.25)),
    "PHANTOM": ("Phantom ____ _ _ ____", (1.25, -0.25, 0.25, -0.25, 0.25, -0.25)),
}


@dataclass(frozen=True)
class Row:
    """One row of the layer table."""

    key: str
    label: str  # the sheet's "Ridge line"
    layer: str
    status: bool  # the layer's name gets the status
    export: bool
    group: str
    linetype: str
    pen: int
    note: str = ""

    @property
    def mm(self) -> float | None:
        return PENS.get(self.pen)


def _r(key, label, layer, status, group, pen, linetype="Continuous", export=True, note=""):
    return Row(key, label, layer, status, export, group, linetype, pen, note)


# (the layer names are RDG's, from Fen's review sheet of 261209; the pens from the office's pen table)
DEFAULTS = (
    _r("contour_existing_major", "Existing major contours", "L-TOPO-MAJ", True, "Terrain", 250),
    _r("contour_existing_minor", "Existing minor contours", "L-TOPO-MIN", True, "Terrain", 253),
    _r("contour_new_major", "Proposed major contours", "L-TOPO-MAJ", True, "Terrain", 3),
    _r("contour_new_minor", "Proposed minor contours", "L-TOPO-MIN", True, "Terrain", 15),
    _r("top_of_slope", "Top of slope (grading meets existing ground)", "LS-TOPO-LIMI", False, "Terrain", 4, "Dashed"),
    _r(
        "grading_limit",
        "Overall limit of grading (every operation's merged)",
        "LS-TOPO-LIMI-ALL",
        False,
        "Terrain",
        30,
        "Dashed",
    ),  # 0.45 (Fen 261210)
    _r("spot", "Spot elevations (vertices, grade points)", "LS-TOPO-SPOT", False, "Terrain", 8),
    _r("centre_line", "Alignment center line", "LS-TOPO-ALGN", False, "Terrain", 1, "Center"),
    _r("station_tick", "Station ticks", "LS-TOPO-TICK", False, "Terrain", 8),
    _r("base_edge", "Base edge of an Alignment", "LS-TOPO-LIMI", False, "Terrain", 7),
    _r("xsection_line", "Cross-section lines (swale, shoulder)", "LS-MISC", False, "Terrain", 13),
    _r("area_outline", "Area (pad) outline", "LS-TOPO-AREA", False, "Terrain", 7),
    _r("wall", "Retaining walls", "L-WALL", True, "Built", 5),
    _r("curb_face", "Curb face", "LS-CURB-FACE", True, "Built", 6),
    _r("curb_back", "Curb back", "LS-CURB-BACK", True, "Built", 7),
    _r("hardscape", "Hardscape outlines", "LS-PVMT", True, "Built", 32),
    _r("walk", "Hardscape that is a path", "LS-PATH", True, "Built", 32),
    _r("structure", "Structures", "L-BLDG", True, "Built", 5),
    _r("object", "Entourage and objects", "LS-FURN", True, "Built", 7),
    _r("tree", "Trees", "LP-TREE", True, "Planting", 123),
    _r("shrub", "Shrubs", "LP-SHRB", True, "Planting", 150),
    _r("vine", "Vines", "LP-VINE", True, "Planting", 150),
    _r("plant", "Other plants (perennials, groundcover)", "LP-PLNT", True, "Planting", 150),
    _r("planting_area", "Planting area outlines", "LP-PLNT-AREA", True, "Planting", 15),
    _r("scan_tree", "Existing trees from the scan", "LP-TREE-EXST", True, "Planting", 252),
    _r("clearing", "Clearing outlines", "LD-PLNT-LIMI", False, "Planting", 11, "Dashed"),
    _r("property", "Property line", "V-PROP", False, "Site", 52, "Phantom"),
    _r("context", "Context layers", "V-SITE", False, "Site", 252),
    _r("soil", "Soil unit lines", "V-SOIL", False, "Site", 13, "Dashed", export=False),
    _r("section_line", "Section lines", "L-ANNO-SYMB", False, "Annotation", 5),
    _r("spot_label", "Spot elevations (Labels)", "LS-TOPO-SPOT", False, "Annotation", 7),  # 0.45
    _r("contour_label", "Contour labels", "L-ANNO-LABL", False, "Annotation", 7),
    _r("station_label", "Station labels", "L-ANNO-LABL", False, "Annotation", 7),
    _r("plant_tag", "Plant tags", "L-ANNO-LABL", False, "Annotation", 7),
    _r("dimension", "Dimensions", "L-ANNO-DIMS", False, "Annotation", 8),
    _r("leader", "Leaders", "L-ANNO-NOTE", False, "Annotation", 7),  # 0.105.36
)
# rows the table has and this version does not draw yet (said in every export's notes: never silently)
NOT_YET = ("curb_face", "curb_back", "vine", "scan_tree", "soil", "contour_label")  # (0.105.36: dimensions drawn)

HEADERS = ("Key", "Ridge line", "CAD layer", "Add status", "Export", "Group", "Linetype", "Pen", "Notes")


class CadExportError(RuntimeError):
    """An export that can't be made, in plain words."""


def _yes(v, default: bool) -> bool:
    s = str(v or "").strip().lower()
    return default if not s else s in ("yes", "y", "true", "1", "x")


def layer_name(text: str) -> str:
    """A name every CAD program takes: capitals, digits, - _ $ (anything else a -), 31 letters at most."""
    s = re.sub(r"[^A-Z0-9$_-]+", "-", str(text or "").strip().upper()).strip("-")
    return s[:31] or "0"


def rows_from_csv(path, base=DEFAULTS) -> tuple[list[Row], list[str]]:
    """(the table with a CSV's rows over base, what was wrong in plain words). The CSV has the sheet's
    columns (found by how their titles start); a row is matched by its Key, else by its "Ridge line"."""
    notes = []
    by_key = {r.key: r for r in base}
    by_label = {r.label.strip().lower(): r.key for r in base}
    with open(path, newline="", encoding="utf-8-sig") as f:
        got = list(csv.reader(f))
    if not got:
        return list(base), [f"{Path(path).name} is empty: Ridge's own layers used"]
    head = [h.strip().lower() for h in got[0]]

    def col(*starts):
        return next((i for i, h in enumerate(head) if any(h.startswith(s) for s in starts)), None)

    c = {
        "key": col("key"), "label": col("ridge line"), "layer": col("cad layer"),
        "status": col("add status", "status"),
        "export": col("export"), "group": col("group"), "linetype": col("linetype"),
        "pen": col("pen", "color", "colour"), "note": col("notes", "note"),
    }  # fmt: skip
    if c["layer"] is None or (c["key"] is None and c["label"] is None):
        return list(base), [f"{Path(path).name} has no 'CAD layer' and 'Ridge line' columns: Ridge's own used"]
    for n, line in enumerate(got[1:], start=2):
        cell = lambda k, line=line: line[c[k]].strip() if c[k] is not None and c[k] < len(line) else ""  # noqa: E731
        if not any(x.strip() for x in line):
            continue
        key = cell("key") if cell("key") in by_key else by_label.get(cell("label").lower())
        if key is None:
            notes.append(f"{Path(path).name} row {n}: '{cell('label') or cell('key')}' is not a line Ridge exports")
            continue
        old = by_key[key]
        pen = old.pen
        if cell("pen"):
            try:
                pen = int(float(cell("pen")))
                if not 1 <= pen <= 255:
                    raise ValueError
            except ValueError:
                notes.append(f"{Path(path).name} row {n}: pen '{cell('pen')}' is not a color number 1 to 255; "
                             f"{old.pen} kept")  # fmt: skip
                pen = old.pen
        lt = (cell("linetype") or old.linetype).strip()
        if lt.upper() not in LINETYPES:
            notes.append(f"{Path(path).name} row {n}: linetype '{lt}' is not one Ridge writes "
                         f"({', '.join(k.title() for k in LINETYPES)}); Continuous used")  # fmt: skip
            lt = "Continuous"
        by_key[key] = replace(
            old,
            layer=layer_name(cell("layer")) if cell("layer") else old.layer,
            status=_yes(cell("status"), old.status),
            export=_yes(cell("export"), old.export),
            group=cell("group") or old.group,
            linetype=lt,
            pen=pen,
            note=cell("note") if c["note"] is not None else old.note,
        )
    return [by_key[r.key] for r in base], notes


def write_csv(path, rows=DEFAULTS) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for r in rows:
            w.writerow([r.key, r.label, r.layer, "Yes" if r.status else "No", "Yes" if r.export else "No",
                        r.group, r.linetype, r.pen, r.note])  # fmt: skip


def library_path():
    """The office library's CadLayers.csv (None: no office library is set)."""
    from . import assemblies

    folder = assemblies.library_folder()
    return Path(folder) / LIBRARY_FILE if folder else None


def _stored(project) -> dict:
    return dict(cached_pset(project.ifc_project, PSET) or {})


def _json(text, default):
    try:
        return json.loads(text) if text else default
    except (TypeError, ValueError):
        return default


def table(project=None) -> tuple[list[Row], str, list[str]]:
    """(the layer table, where it came from in plain words, notes). The office library's CadLayers.csv
    when there is one (written there from Ridge's own the first time, for the office to edit); without
    an office library, the table this project was last exported with; else Ridge's own."""
    path = library_path()
    if path is not None:
        if not path.exists():
            try:
                write_csv(path)
                return list(DEFAULTS), f"Ridge's own layers, now in the office library as {LIBRARY_FILE} to edit", []
            except OSError as e:
                return list(DEFAULTS), "Ridge's own layers", [f"{LIBRARY_FILE} could not be written: {e}"]
        try:
            rows, notes = rows_from_csv(path)
            return rows, f"the office library's {LIBRARY_FILE}", notes
        except (OSError, csv.Error, UnicodeError) as e:
            return list(DEFAULTS), "Ridge's own layers", [f"{LIBRARY_FILE} could not be read ({e})"]
    if project is not None:
        kept = _json(_stored(project).get("Layers"), None)
        if isinstance(kept, list):
            by_key = {r.key: r for r in DEFAULTS}
            for d in kept:
                old = by_key.get(d.get("key")) if isinstance(d, dict) else None
                if old is not None:
                    try:
                        by_key[old.key] = replace(
                            old, layer=layer_name(d.get("layer", old.layer)),
                            status=bool(d.get("status", old.status)),
                            export=bool(d.get("export", old.export)), linetype=str(d.get("linetype", old.linetype)),
                            pen=int(d.get("pen", old.pen)))  # fmt: skip
                    except (TypeError, ValueError):
                        pass
            return [by_key[r.key] for r in DEFAULTS], "the layers this project was last exported with", []
    return list(DEFAULTS), "Ridge's own layers", []


# ------------------------------------------------------------------ what is drawn


@dataclass
class Item:
    """One thing in the drawing, in map coordinates with heights. kind: line (pts (n, 3); closed),
    circle (pts one center; radius), point, text (pts one place; text, turn in degrees).
    status: "E", "D", a phase's id (new in it), or "" (no status)."""

    row: str
    kind: str
    pts: np.ndarray
    status: str = ""
    closed: bool = False
    radius: float = 0.0
    text: str = ""
    turn: float = 0.0
    halign: int = 0  # a text's side at its point: 0 its left end (as before), 1 its middle, 2 its right end
    pen: int = 0  # its own colour and linetype, when its row's differ from its layer's (two rows on one layer)
    linetype: str = ""


@dataclass
class Result:
    path: Path | None = None
    layers: dict = field(default_factory=dict)  # layer name -> how many things on it
    notes: list = field(default_factory=list)
    source: str = ""

    @property
    def count(self) -> int:
        return sum(self.layers.values())

    def summary(self) -> str:
        if self.path is None:
            return "Nothing exported"
        s = f"{self.count} lines and marks on {len(self.layers)} layers written to {self.path.name}"
        return s + (f" ({len(self.notes)} notes)" if self.notes else "")


def design_phases(project) -> list[str]:
    """The phases after the existing conditions, in order (their ids)."""
    from . import phases

    existing = phases.current_conditions(project)
    return [p["id"] for p in phases.phases(project) if p["id"] != existing]


def suffix(project, row: Row, status: str, sid: str = "base") -> str:
    """What a layer's name gets after it (Fen 261209): -E existing, -D removed, -N new when the project has
    one design phase and -N1, -N2 (the thing's own phase) when it has several; a design state other than
    its phase's Base adds its number among the phase's other states: -N1-1, -E-2."""
    from . import phases, states

    out = ""
    if row.status and status:
        if status in ("E", "D"):
            out = f"-{status}"
        else:
            ids = design_phases(project)
            out = f"-N{ids.index(status) + 1}" if len(ids) > 1 and status in ids else "-N"
    if not states.is_base(project, sid):
        pid = phases.phase_of_state(project, sid)
        ids = [s["id"] for s in states.states(project) if not states.is_base(project, s["id"])]
        ids = [i for i in ids if phases.phase_of_state(project, i) == pid]
        if sid in ids:
            out += f"-{ids.index(sid) + 1}"
    return out


class Collector:
    """Everything shown in a session's open state, as Items (see `collect`)."""

    def __init__(self, session, rows):
        from . import phases

        self.s = session
        self.p = session.project
        self.sid = session.sid
        self.pid = phases.phase_of_state(self.p, self.sid)
        self.existing = phases.current_conditions(self.p)
        order = [ph["id"] for ph in phases.phases(self.p)]
        self.order = {pid: i for i, pid in enumerate(order)}
        self.on = {r.key for r in rows if r.export}
        self.items: list[Item] = []
        self.notes: list[str] = []
        self.oh = float(self.p.origin[2])
        self.text_h = TEXT_FT * 0.3048 / self.p.length_unit.metres
        self._grade, self._off_said = None, False

    # -- helpers
    def xyz(self, pts, z=None):
        """Local points (n, 2 or 3) to the map's, with heights (z: one height, local, for flat points)."""
        pts = np.atleast_2d(np.asarray(pts, float))
        x, y = self.p.to_map_xy(pts[:, 0], pts[:, 1])
        if pts.shape[1] >= 3 and z is None:
            h = pts[:, 2] + self.oh
        else:
            h = np.full(len(pts), (0.0 if z is None else float(z)) + (0.0 if z is None else self.oh))
        return np.column_stack([x, y, h])

    def status_of(self, el) -> str:
        """An element's status against the exported phase: existing, or the phase it is new in."""
        from . import phases

        ph = phases.phase_of(self.p, el)
        if ph is None:
            return self.pid if self.pid != self.existing else "E"
        return "E" if ph == self.existing else ph

    def line(self, row, pts, status="", closed=False, z=None):
        if row not in self.on:
            return
        pts = np.asarray(pts, float)
        if len(pts) < 2:
            return
        if closed and len(pts) > 2 and np.allclose(pts[0, :2], pts[-1, :2]):
            pts = pts[:-1]
        if isinstance(z, str):  # "ground": set on the finished ground, with a point every few feet
            pts, z = self.draped(pts[:, :2], closed), None
        self.items.append(Item(row, "line", self.xyz(pts, z), status, closed))

    def draped(self, xy, closed=False):
        """Plan points (local) set on the finished ground of the open state, made dense so the line follows
        it; a point off the terrain takes its neighbors' height (all off it: 0, said once)."""
        from . import linework
        from .sampling import GradeSampler

        if self._grade is None:
            self._grade = GradeSampler(self.p, self.sid)
        every = 5.0 * 0.3048 / self.p.length_unit.metres
        d = linework.densify(np.vstack([xy, xy[:1]]) if closed else xy, every)
        d = d[:-1] if closed else d
        z = np.asarray(self._grade.sample(d[:, :2]), float)
        miss = ~np.isfinite(z)
        if miss.all():
            if not self._off_said:
                self._off_said = True
                self.notes.append("Lines beyond the terrain are drawn at elevation 0")
            return np.column_stack([d[:, :2], np.full(len(d), -self.oh)])
        if miss.any():
            idx = np.arange(len(z))
            z[miss] = np.interp(idx[miss], idx[~miss], z[~miss])
        return np.column_stack([d[:, :2], z])

    def polygon(self, row, poly, status="", z=None):
        """A shapely polygon's rings (local) as closed lines."""
        if poly is None or poly.is_empty:
            return
        for g in getattr(poly, "geoms", [poly]):
            if g.geom_type != "Polygon":
                continue
            for ring in (g.exterior, *g.interiors):
                self.line(row, np.asarray(ring.coords, float), status, True, z)

    def text(self, row, at, text, status="", turn=0.0):
        if row in self.on and text:
            self.items.append(Item(row, "text", self.xyz([at]), status, text=str(text), turn=float(turn)))

    def step(self, what, fn):
        """One part of the drawing; a part that fails is said and the rest still drawn."""
        try:
            fn()
        except Exception as e:  # noqa: BLE001 never silently, never the whole export lost to one part
            log.caught(e, f"DXF export: {what}")
            self.notes.append(f"{what} could not be drawn: {e}")

    # -- the parts
    def contours(self):
        from . import newcontours, terrain

        p, major = self.p, float(getattr(getattr(self.s, "contours", None), "MAJOR_EVERY", 5.0))
        interval = 1.0

        ft = 0.3048 / p.length_unit.metres

        def add(segs, levels, rows, status):
            # 0.60.2 (Fen 261214: "could all the contour lines be "joined" so they arent tons of separate lines",
            # "its a little shakey"): each contour one polyline (its tiles' pieces snapped together), smoothed
            for level in np.unique(np.round(levels, 6)):
                sel = segs[np.abs(levels - level) < 1e-6]
                elev = float(level) + self.oh
                is_major = abs(elev / major - round(elev / major)) < 1e-6
                for g in newcontours.joined(sel):
                    # (0.64.0: the design never smoothed, only natural ground; the new contours come as traced)
                    for c in newcontours.smoothed_outside(g, ft, designed if status == "E" else g.buffer(1.0)):
                        if len(c) >= 2:
                            closed = len(c) > 3 and np.allclose(c[0], c[-1])
                            self.line(rows[0 if is_major else 1], c, status, closed, z=float(level))

        try:  # (where the ground was designed: its contours drawn exactly as traced)
            designed = newcontours.designed_ground(p, self.sid, self.s.compare_grid())
        except Exception as e:  # noqa: BLE001 (said: then everything is smoothed as natural ground)
            log.caught(e, "DXF export: where the ground was designed")
            designed = None
        if self.pid == self.existing:
            view = terrain.terrain_view(p, self.sid)
            start = None
        else:
            start = f"start:{self.pid}"
            view = newcontours.view_of(p, self.sid, start)
        if not view:
            self.notes.append("No terrain: no contours drawn")
            return
        pts, tris = terrain.merged_view(view)
        # 0.88.0 (Fen 261217: "we'll be trying to match new contours directly back to the survey contours that came
        # from the engineer"): with a survey's own lines the baseline, the existing contours inside what they cover
        # are those lines as drawn, never cut again from the mesh
        from . import baseline

        try:
            base = baseline.read(p, interval=interval)
        except Exception as e:  # noqa: BLE001 (said: then the mesh's contours everywhere)
            log.caught(e, "DXF export: the baseline contours")
            self.notes.append(
                f"The baseline contours could not be read ({e}): existing contours cut from the terrain"
            )
            base = None
        if len(tris):
            segs, levels = terrain.contour_segments(
                pts, tris, interval, offset=-self.oh % interval, snap=contours.snap(p)
            )
            if base is not None and base.cover is not None and len(segs):
                mid = np.asarray(segs, float)[:, :, :2].mean(axis=1)
                out = ~shapely.contains_xy(base.cover, mid[:, 0], mid[:, 1])
                segs, levels = np.asarray(segs)[out], np.asarray(levels)[out]
            add(segs, levels, ("contour_existing_major", "contour_existing_minor"), "E")
        if base is not None:
            n = 0
            for level, lines in sorted(base.lines.items()):
                elev = float(level) + self.oh
                if abs(elev / interval - round(elev / interval)) > 1e-3:
                    continue  # (a line between the contours' levels: a spot height's ring, not a contour)
                is_major = abs(elev / major - round(elev / major)) < 1e-6
                for g in lines:
                    c = np.asarray(g.coords, float)[:, :2]
                    if len(c) >= 2:
                        closed = len(c) > 3 and np.allclose(c[0], c[-1])
                        self.line("contour_existing_major" if is_major else "contour_existing_minor", c, "E",
                                  closed, z=float(level))  # fmt: skip
                        n += 1
            self.notes.append(f"Existing contours inside the survey are its own lines ({base.name}: {n})")
        if start is not None and {"contour_new_major", "contour_new_minor"} & self.on:
            unit = 0.01 if p.length_unit.is_metric else 0.0254
            m = p.length_unit.metres
            variance = float(getattr(getattr(self.s, "contours", None), "new_contours_variance", 1.0)) * unit / m
            moved = (
                float(getattr(getattr(self.s, "contours", None), "new_contours_moved", 1.0))
                * (1.0 if p.length_unit.is_metric else 0.3048)
                / m
            )
            segs, levels = newcontours.changed(p, self.sid, start, self.pid, self.s.compare_grid(), interval,
                                               variance, moved)  # fmt: skip
            if len(segs):
                add(np.asarray(segs, float), np.asarray(levels, float),
                    ("contour_new_major", "contour_new_minor"), self.pid)  # fmt: skip

    def grading(self):
        from . import grading, operations

        p = self.p
        els = [e for e in grading.elements(p, sid=self.sid) if operations.enabled(p, e, self.sid)]
        guids = [e.GlobalId for e in els]
        rails = self.s.rails.rail_preview(guids, mode="precise") if guids else {}
        for el in els:
            st = self.status_of(el)
            item = rails.get(el.GlobalId) or {}
            if item.get("note"):
                self.notes.append(f"{el.Name}: {item['note']}")
            linear = grading.kind_of(el) == grading.LINEAR
            lines = item.get("lines") or {}
            for name, row in (("Armature", "centre_line" if linear else "area_outline"),
                              ("BaseEdge", "base_edge" if linear else "area_outline"),
                              ("DaylightLine", "top_of_slope"), ("SideEnd", "xsection_line"),
                              ("SectionPoint", "xsection_line")):  # fmt: skip
                if not linear and name == "BaseEdge":
                    continue  # (an Area's base edge is its outline)
                for pl in lines.get(name) or []:
                    pl = np.asarray(pl, float)
                    closed = len(pl) > 3 and np.allclose(pl[0], pl[-1])
                    self.line(row, pl, st, closed)
            try:
                drawn = np.asarray(grading.display_points(p, [el], self.sid)[el.GlobalId], float)
            except Exception as e:  # noqa: BLE001
                log.caught(e, f"DXF export: {el.Name}'s points")
                continue
            if "spot" in self.on:
                for pt in drawn:
                    self.items.append(Item("spot", "point", self.xyz([pt]), st))
                    self.items.append(Item("spot", "text", self.xyz([pt]), st, text=f"{pt[2] + self.oh:.2f}"))
        if "grading_limit" in self.on:  # 0.45 (Fen 261210); 0.60.2: where the ground changed, TINs included
            for ring in self.s.rails.grading_limit():
                self.line("grading_limit", ring, "", closed=True)

    def stations(self):
        from . import stations

        for mark in self.s.alignments.station_marks(heights=True):
            zs = mark.get("tick_z")
            half = float(mark.get("half") or 1.0)
            for i, (station, xy, d, is_major) in enumerate(mark["ticks"]):
                z = float(zs[i]) if zs is not None and i < len(zs) else 0.0
                xy, d = np.asarray(xy, float), np.asarray(d, float)
                n = np.array([-d[1], d[0]]) * half * (1.0 if is_major else 0.5)
                self.line("station_tick", [[*(xy - n), z], [*(xy + n), z]])
                if is_major:
                    turn = float(np.degrees(np.arctan2(n[1], n[0])))
                    self.text("station_label", [*(xy + n * 1.2), z], stations.text(self.p, station), turn=turn)

    def walls(self):
        from . import retaining

        for w in retaining.all_walls(self.p, self.sid):
            top = float(np.asarray(w.verts, float)[:, 2].max()) if len(w.verts) else 0.0
            self.polygon("wall", w.outline, self.status_of(w.linear), z=top)

    def hardscape(self):
        from . import hardscape

        for el, outline in hardscape.footprints(self.p, self.sid):
            name = f"{el.Name or ''} {getattr(el, 'ObjectType', '') or ''}".lower()
            row = "walk" if re.search(r"\b(path|walk|trail|sidewalk)", name) else "hardscape"
            self.polygon(row, outline, self.status_of(el), z="ground")
        from . import seams  # (0.46) where hardscapes meet, Merge on: a line on the hardscape layer

        for ln in seams.seam_lines(self.p, self.sid):
            self.line("hardscape", self.draped(np.asarray(ln.coords, float)[:, :2]), "")

    def structures(self):
        from . import fromscan, structures

        for b in structures.buildings(self.p, self.sid):
            polys, top = [], 0.0
            for part in fromscan.shapes(self.p, b, self.sid):  # (0.105.24: as this design state has them)
                if part.get("kind") not in ("wall", "roof", "step", "other", "shell"):
                    continue
                v = np.asarray(part["verts"], float)
                if not len(v):
                    continue
                top = max(top, float(v[:, 2].max()))
                for f in part["faces"]:
                    ring = v[list(f), :2]
                    if len(ring) >= 3:
                        g = shapely.Polygon(ring)
                        if g.is_valid and g.area > 1e-9:
                            polys.append(g)
            if polys:
                self.polygon("structure", shapely.union_all(polys).buffer(0), self.status_of(b), z=top)

    def objects(self):
        from . import objects, states

        for el in objects.mesh_elements(self.p):
            if not states.visible(self.p, el, self.sid):
                continue
            verts, _tris = objects.mesh_of(el)
            if not len(verts):
                continue
            m = objects.placement_matrix(el).copy()
            m[:3, 3] = states.position(self.p, el, self.sid)
            world = verts @ m[:3, :3].T + m[:3, 3]
            hull = shapely.MultiPoint(world[:, :2]).convex_hull
            self.polygon("object", hull, self.status_of(el), z=float(world[:, 2].min()))

    def plants(self):
        import ifcopenshell.util.element

        from . import plantlife, plants, states

        p, spreads = self.p, {}
        rows = {"Tree": "tree", "Shrub": "shrub"}
        for el in plants.plants(p):
            if not states.visible(p, el, self.sid):
                continue
            st = plants.status_in(p, el, self.pid)
            if st == "Gone":
                continue
            t = ifcopenshell.util.element.get_type(el)
            row = rows.get(plants.plant_type(t), "plant") if t is not None else "plant"
            if row not in self.on:
                continue
            if st == "Existing":
                status = "E"
            elif st in ("Kill", "Remove"):
                status = "D"
            else:
                events = _json((cached_pset(el, "Ridge_Plant") or {}).get("Events"), {})
                new_in = [k for k, v in events.items() if v == "New" and k in self.order]
                status = min(new_in, key=self.order.get) if new_in else self.status_of(el)
            if t is not None and t.id() not in spreads:
                try:
                    spreads[t.id()] = float(plantlife.value(p, t, "MatureSpread")[0])
                except Exception as e:  # noqa: BLE001
                    log.caught(e, f"DXF export: {t.Name}'s width")
                    spreads[t.id()] = 0.0
            r = spreads.get(t.id(), 0.0) / 2.0 if t is not None else 0.0
            at = self.xyz([states.position(p, el, self.sid)])
            if r > 0:
                self.items.append(Item(row, "circle", at, status, radius=r * float(getattr(p, "map_scale", 1.0))))
            else:
                self._no_width = getattr(self, "_no_width", 0) + 1
            self.items.append(Item(row, "point", at, status))
            if "plant_tag" in self.on:
                self.items.append(
                    Item("plant_tag", "text", at, status, text=(t.Name if t is not None else el.Name) or "")
                )
        if getattr(self, "_no_width", 0):
            self.notes.append(f"{self._no_width} plants have no mature width: drawn as a center point only")

    def areas(self):
        from . import clearing, plantareas

        for el in plantareas.elements(self.p, self.sid):
            self.polygon("planting_area", plantareas.outline(el), self.status_of(el), z="ground")
        for el in clearing.all_clearings(self.p):
            self.polygon("clearing", clearing.outline(el), z="ground")

    def context(self):
        from . import states
        from .eject import footprint_geometry

        for el in self.p.model.by_type("IfcAnnotation"):
            src = cached_pset(el, "Ridge_Source")
            if not (src and src.get("Layer")) or not states.visible(self.p, el, self.sid):
                continue
            row = "property" if re.search(r"propert|parcel|boundar", str(src["Layer"]).lower()) else "context"
            if row not in self.on:
                continue
            geom = footprint_geometry(self.p, el)  # (already the map's)
            if geom is None:
                continue
            for g in _parts(geom):
                if g.geom_type == "Point":
                    self.items.append(Item(row, "point", np.array([[g.x, g.y, 0.0]])))
                    continue
                rings = [g] if g.geom_type in ("LineString", "LinearRing") else [g.exterior, *g.interiors]
                for ring in rings:
                    c = np.asarray(ring.coords, float)[:, :2]
                    closed = g.geom_type == "Polygon"
                    if closed and len(c) > 2 and np.allclose(c[0], c[-1]):
                        c = c[:-1]
                    if len(c) >= 2:
                        self.items.append(Item(row, "line", np.column_stack([c, np.zeros(len(c))]), "", closed))

    def section_lines(self):
        from .sectionviews import SectionLine

        for sec in SectionLine.all(self.p):
            pts = sec.points
            if pts is not None and len(pts) >= 2:
                self.line("section_line", pts, z="ground")
                self.text("section_line", pts[0], sec.name)

    def spot_labels(self):
        """Spot elevations (0.45, Fen 261210): a circle with a cross, the elevation to its right, as in RDG's plans. A
        spot that couldn't be worked out is left out and said in the notes."""
        from . import spots

        r = spots.symbol_radius(self.p)
        for m in spots.place(self.p, self.sid):
            if m.xy is None or m.z is None:
                self.notes.append(f"Spot elevation “{m.name}” left out: {m.problem}")
                continue
            if "spot_label" not in self.on:
                continue
            at = [m.xy[0], m.xy[1], m.z]
            self.items.append(Item("spot_label", "circle", self.xyz([at]), "", radius=r))
            for ln in spots.symbol_lines(m.xy, r)[1:]:
                self.line("spot_label", [[x, y, m.z] for x, y in ln])
            self.text("spot_label", [m.xy[0] + r * 1.4, m.xy[1] - r * 0.5, m.z], m.text)

    def notes_drawn(self):
        """Dimensions and Leaders (0.105.36, Fen 261223): their lines, their arrowheads and dots as closed lines,
        their text at its own height and turn (a dimension's centred over its line). One that couldn't be worked
        out is left out and said in the notes."""
        import math

        from . import annotate

        for kind, row in ((annotate.DIMENSION, "dimension"), (annotate.LEADER, "leader")):
            for m in annotate.place(self.p, self.sid, kind):
                if m.problem or m.text_at is None:
                    self.notes.append(f"{annotate.WORDS[kind]} “{m.name}” left out: {m.problem or 'not placed'}")
                    continue
                if row not in self.on:
                    continue
                z = m.z if m.z is not None else 0.0
                for ln in m.lines:
                    self.line(row, [[x, y, z] for x, y in ln])
                for ln in m.filled:
                    self.line(row, [[x, y, z] for x, y in ln], closed=True)
                at = [m.text_at[0], m.text_at[1], z]
                if m.align != "centre":  # (beside its landing: its middle at that height)
                    at[1] -= m.size / 2.0
                self.items.append(Item(row, "text", self.xyz([at]), "", text=m.text, turn=math.degrees(m.angle),
                                       radius=m.size, halign={"centre": 1, "right": 2}.get(m.align, 0)))  # fmt: skip

    def run(self):
        for what, fn in (("The contours", self.contours), ("The grading's lines", self.grading),
                         ("The stations", self.stations), ("The retaining walls", self.walls),
                         ("The hardscape", self.hardscape), ("The structures", self.structures),
                         ("The objects", self.objects), ("The plants", self.plants),
                         ("The planting areas and clearings", self.areas), ("The context", self.context),
                         ("The section lines", self.section_lines),
                         ("The spot elevations", self.spot_labels),
                         ("The dimensions and leaders", self.notes_drawn)):  # fmt: skip
            self.step(what, fn)
        return self


def _parts(geom):
    if hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from _parts(g)
    else:
        yield geom


def collect(session, rows=None) -> Collector:
    """Everything shown in the session's open state that the table exports."""
    rows = table(session.project)[0] if rows is None else rows
    return Collector(session, rows).run()


# ------------------------------------------------------------------ the DXF itself


def _n(v) -> str:
    return f"{float(v):.4f}"


def write_dxf(path, layers: dict, entities: list) -> None:
    """An R12 ASCII DXF. layers: {name: (pen, linetype)}; entities: [(layer, Item)]."""
    out = []
    w = lambda code, value: out.append(f"{code:>3}\n{value}")  # noqa: E731
    pts = np.vstack([it.pts for _l, it in entities]) if entities else np.zeros((1, 3))
    w(0, "SECTION"), w(2, "HEADER")
    w(9, "$ACADVER"), w(1, "AC1009")
    for name, c in (("$EXTMIN", pts.min(axis=0)), ("$EXTMAX", pts.max(axis=0))):
        w(9, name), w(10, _n(c[0])), w(20, _n(c[1])), w(30, _n(c[2]))
    w(0, "ENDSEC")
    w(0, "SECTION"), w(2, "TABLES")
    lts = {lt for _pen, lt in layers.values()} | {it.linetype for _l, it in entities if it.linetype}
    used = ["CONTINUOUS"] + sorted(lts - {"CONTINUOUS"})
    w(0, "TABLE"), w(2, "LTYPE"), w(70, len(used))
    for lt in used:
        text, pattern = LINETYPES[lt]
        w(0, "LTYPE"), w(2, lt), w(70, 0), w(3, text), w(72, 65), w(73, len(pattern))
        w(40, _n(sum(abs(x) for x in pattern)))
        for x in pattern:
            w(49, _n(x))
    w(0, "ENDTAB")
    w(0, "TABLE"), w(2, "LAYER"), w(70, len(layers) + 1)
    w(0, "LAYER"), w(2, "0"), w(70, 0), w(62, 7), w(6, "CONTINUOUS")
    for name, (pen, lt) in sorted(layers.items()):
        w(0, "LAYER"), w(2, name), w(70, 0), w(62, int(pen)), w(6, lt)
    w(0, "ENDTAB")
    w(0, "TABLE"), w(2, "STYLE"), w(70, 1)
    w(0, "STYLE"), w(2, "STANDARD"), w(70, 0), w(40, "0.0"), w(41, "1.0"), w(50, "0.0"), w(71, 0)
    w(42, "0.2"), w(3, "txt"), w(4, "")
    w(0, "ENDTAB"), w(0, "ENDSEC")
    w(0, "SECTION"), w(2, "ENTITIES")

    def own(it):  # (after the layer: a line's own linetype and colour, when it has them)
        if it.linetype:
            w(6, it.linetype)
        if it.pen:
            w(62, int(it.pen))

    for layer, it in entities:
        p0 = it.pts[0]
        if it.kind == "line":
            w(0, "POLYLINE"), w(8, layer), own(it), w(66, 1), w(10, "0.0"), w(20, "0.0"), w(30, "0.0")
            w(70, 8 + (1 if it.closed else 0))
            for x, y, z in it.pts:
                w(0, "VERTEX"), w(8, layer), w(10, _n(x)), w(20, _n(y)), w(30, _n(z)), w(70, 32)
            w(0, "SEQEND"), w(8, layer)
        elif it.kind == "circle":
            (
                w(0, "CIRCLE"),
                w(8, layer),
                own(it),
                w(10, _n(p0[0])),
                w(20, _n(p0[1])),
                w(30, _n(p0[2])),
                w(40, _n(it.radius)),
            )
        elif it.kind == "point":
            w(0, "POINT"), w(8, layer), own(it), w(10, _n(p0[0])), w(20, _n(p0[1])), w(30, _n(p0[2]))
        elif it.kind == "text":
            text = re.sub(r"[\r\n]+", " ", it.text).encode("ascii", "replace").decode()[:250]
            w(0, "TEXT"), w(8, layer), own(it), w(10, _n(p0[0])), w(20, _n(p0[1])), w(30, _n(p0[2]))
            w(40, _n(it.radius or 1.0)), w(1, text), w(50, _n(it.turn))
            if it.halign:  # (0.105.36: centred on or ending at its point; R12 takes that point a second time)
                w(72, it.halign), w(11, _n(p0[0])), w(21, _n(p0[1])), w(31, _n(p0[2]))
    w(0, "ENDSEC"), w(0, "EOF")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text("\n".join(out) + "\n", encoding="ascii", newline="\r\n")
    os.replace(tmp, path)  # (the old drawing stays whole until the new one is)


SECTION_LAYERS = {  # the section's own layers in its DXF: name: (pen, linetype)
    "RIDGE-SECT-TERRAIN": (7, "CONTINUOUS"),
    "RIDGE-SECT-TERRAIN-COMPARED": (8, "DASHED"),
    "RIDGE-SECT-HARDSCAPE": (1, "CONTINUOUS"),
    "RIDGE-SECT-GROUND-TREATMENT": (30, "CONTINUOUS"),
    "RIDGE-SECT-SOIL": (32, "HIDDEN"),
    "RIDGE-SECT-WATER": (5, "DASHED"),
    "RIDGE-SECT-PLANTS": (3, "CONTINUOUS"),
    "RIDGE-SECT-BUILDINGS": (9, "CONTINUOUS"),  # (0.105.55) what is seen of each building beyond the line
    "RIDGE-SECT-BUILDINGS-CUT": (2, "CONTINUOUS"),  # where the line passes through one
    "RIDGE-SECT-DATUM": (8, "CONTINUOUS"),
    "RIDGE-SECT-TEXT": (7, "CONTINUOUS"),
}


def section_items(project, c, unit: str = "ft") -> tuple:
    """The section as lines for a DXF (0.105.54, Fen 261224: "include a button that exports a DXF as well"):
    (layers, entities) for `write_dxf`. Here, not in `sectionviews`, which is a layer below. Drawn at its true
    size in the project's units: across, the distance along the line from its start; up, the elevation, times the
    section's vertical exaggeration. The terrains, each hardscape's and treated ground's layers, the soil's
    horizons, the water table, the plants' outlines, a datum line with the stations, and the names. No fills: a
    DXF's lines are what CAD works with."""
    from . import svgpage
    from .sectionviews import _nice

    sec = c.section
    ex = float(sec.params["exaggeration"])
    datum = float(project.origin[2])
    out = []

    def pts(dd, zz):
        return np.column_stack([np.asarray(dd, float), (np.asarray(zz, float) + datum) * ex, np.zeros(len(dd))])

    def runs(layer, zz, **more):  # (a line where it has heights: broken where it has none)
        good = np.isfinite(zz)
        start = None
        for k in range(len(zz) + 1):
            if k < len(zz) and good[k]:
                start = k if start is None else start
            elif start is not None:
                if k - start >= 2:
                    out.append((layer, Item("", "line", pts(c.d[start:k], zz[start:k]), **more)))
                start = None

    def text(d, z, s, height, layer="RIDGE-SECT-TEXT", halign=1):
        out.append((layer, Item("", "text", pts([d], [z]), text=str(s), radius=height, halign=halign)))

    ok = np.isfinite(c.z)
    zlo, zhi = c.z_range()
    size = max((zhi - zlo) * ex, c.d[-1] - c.d[0]) / 120.0  # (text a little under a hundredth of the drawing)
    runs("RIDGE-SECT-TERRAIN", c.z)
    if c.z_before is not None:
        runs("RIDGE-SECT-TERRAIN-COMPARED", c.z_before)
    inch = 1.0 / 12.0 if unit == "ft" else 0.0254
    for layer, rows_in in (("RIDGE-SECT-GROUND-TREATMENT", c.ground), ("RIDGE-SECT-HARDSCAPE", c.hardscape)):
        for h in rows_in:
            inside = (c.d >= h["d0"]) & (c.d <= h["d1"]) & ok
            if inside.sum() < 2:
                continue
            dd, top = c.d[inside], c.z[inside]
            depth = 0.0
            for _m, inches, _rgb in h["layers"]:  # (each layer's underside, and the two ends down to it)
                depth += inches * inch
                out.append((layer, Item("", "line", pts(dd, top - depth))))
            for k in (0, -1):
                out.append((layer, Item("", "line", pts([dd[k], dd[k]], [top[k], top[k] - depth]))))
            if layer == "RIDGE-SECT-HARDSCAPE":
                text((h["d0"] + h["d1"]) / 2.0, float(np.nanmax(top)) + size / ex, h["name"], size)
    under = c.z if c.z_before is None else np.where(np.isfinite(c.z_before), np.fmin(c.z, c.z_before), c.z)
    for s in c.strata:  # (each horizon's top where it is still in the ground)
        top = np.where(np.isfinite(s["top"]) & (s["top"] <= under + 1e-6) & (np.abs(s["top"] - under) > 1e-6),
                       s["top"], np.nan)  # fmt: skip
        runs("RIDGE-SECT-SOIL", top)
    for ln in c.lines:
        runs("RIDGE-SECT-WATER", ln["z"])
    for p in c.plants:
        ring = p.get("profile")
        if ring is None or len(ring) < 3:
            continue
        r = np.asarray(ring, float)
        out.append(("RIDGE-SECT-PLANTS", Item("", "line", pts(p["d"] + r[:, 0], p["z"] + r[:, 1]), closed=True)))
    for b in getattr(c, "buildings", ()):  # (0.105.55)
        for ring in b["seen"]:
            out.append(("RIDGE-SECT-BUILDINGS", Item("", "line", pts(ring[:-1, 0], ring[:-1, 1]), closed=True)))
        for (s0, z0), (s1, z1) in b["cut"]:
            out.append(("RIDGE-SECT-BUILDINGS-CUT", Item("", "line", pts([s0, s1], [z0, z1]))))
    # the datum under it, a tick and its number at each station, and what it is
    foot = zlo - max((zhi - zlo) * 0.08, 1.0)
    out.append(("RIDGE-SECT-DATUM", Item("", "line", pts([c.d[0], c.d[-1]], [foot, foot]))))
    for dd in np.arange(0.0, sec.length + 1e-9, _nice(sec.length, 12)):
        out.append(("RIDGE-SECT-DATUM", Item("", "line", pts([dd, dd], [foot, foot - size / ex]))))
        text(dd, foot - 2.6 * size / ex, svgpage.station(dd), size)
    for bd in c.bends:
        out.append(("RIDGE-SECT-DATUM", Item("", "line", pts([bd, bd], [foot, zhi]), linetype="DASHED")))
    said = f"Section: {sec.name}; datum elevation {foot + datum:g} {unit}"
    if abs(ex - 1.0) > 1e-6:
        said += f"; heights drawn {ex:g} times the lengths"
    text(c.d[0], foot - 5.5 * size / ex, said, size, halign=0)
    used = {layer for layer, _it in out}
    return {k: v for k, v in SECTION_LAYERS.items() if k in used}, out


def read_dxf(path) -> dict:
    """What a DXF holds, read back (the tests' and the report's check): {"layers": {name: (pen, linetype)},
    "entities": [{"type", "layer", "points": [(x, y, z)], "closed", "radius", "text"}]}."""
    lines = Path(path).read_text(encoding="ascii").splitlines()
    pairs = [(int(lines[i].strip()), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    layers, ents, section, table_name, cur = {}, [], "", "", None
    for i, (code, value) in enumerate(pairs):
        if code == 0:
            if value == "SECTION":
                section = pairs[i + 1][1]
            elif value == "TABLE":
                table_name = pairs[i + 1][1]
            if section == "TABLES" and table_name == "LAYER" and value == "LAYER":
                cur = {"type": "LAYERDEF"}
            elif section == "ENTITIES" and value in ("POLYLINE", "CIRCLE", "POINT", "TEXT"):
                cur = {
                    "type": value,
                    "layer": "",
                    "points": [],
                    "closed": False,
                    "radius": 0.0,
                    "text": "",
                    "pen": 0,
                    "linetype": "",
                }
                ents.append(cur)
            elif section == "ENTITIES" and value == "VERTEX":
                cur = {"type": "VERTEX", "of": next(e for e in reversed(ents) if e["type"] == "POLYLINE")}
            else:
                cur = None
            continue
        if cur is None:
            continue
        if cur["type"] == "LAYERDEF":
            if code == 2:
                cur["name"] = value
            elif code == 62:
                cur["pen"] = int(value)
            elif code == 6:
                layers[cur["name"]] = (cur.get("pen", 7), value)
        elif cur["type"] == "VERTEX":
            if code == 10:
                cur["of"]["points"].append([float(value), 0.0, 0.0])
            elif code in (20, 30):
                cur["of"]["points"][-1][code // 10 - 1] = float(value)
        else:
            if code == 8:
                cur["layer"] = value
            elif code == 62:
                cur["pen"] = int(value)
            elif code == 6:
                cur["linetype"] = value
            elif code == 70 and cur["type"] == "POLYLINE":
                cur["closed"] = bool(int(value) & 1)
            elif code == 10 and cur["type"] != "POLYLINE":
                cur["points"].append([float(value), 0.0, 0.0])
            elif code in (20, 30) and cur["type"] != "POLYLINE":
                cur["points"][-1][code // 10 - 1] = float(value)
            elif code == 40:
                cur["radius"] = float(value)
            elif code == 1:
                cur["text"] = value
    return {"layers": layers, "entities": ents}


# ------------------------------------------------------------------ export and refresh


def _key(session) -> str:
    from . import phases

    return f"{phases.phase_of_state(session.project, session.sid)}|{session.sid}"


def kept_path(session):
    """The file this phase and state were last exported to (None: never; or the project has no file)."""
    p = session.project
    rel = _json(_stored(p).get("Paths"), {}).get(_key(session))
    if not rel:
        return None
    rel = Path(rel)
    if rel.is_absolute() or p.path is None:
        return rel
    return (Path(p.path).parent / rel).resolve()


def default_path(session):
    """Beside the project: <project> - <phase>[ - <state>].dxf."""
    from . import phases, states

    p = session.project
    if p.path is None:
        return None
    name = phases.phase(p, phases.phase_of_state(p, session.sid))["name"]
    state = next((s["name"] for s in states.states(p) if s["id"] == session.sid), "")
    tail = f" - {state}" if state and not states.is_base(p, session.sid) else ""
    safe = re.sub(r'[\\/:*?"<>|]+', "-", f"{Path(p.path).stem} - {name}{tail}")
    return Path(p.path).parent / f"{safe}.dxf"


def export(session, path=None) -> Result:
    """Write the open state's linework to path (None: where it was last written: Refresh). The path is
    kept, relative to the project's folder, for this phase and state."""
    p = session.project
    if p is None:
        raise CadExportError("Open a project first")
    path = Path(path) if path else kept_path(session)
    if path is None:
        raise CadExportError("This phase has not been exported yet: choose a file first")
    if path.suffix.lower() != ".dxf":
        path = path.with_name(path.name + ".dxf")
    rows, source, notes = table(p)
    by_key = {r.key: r for r in rows}
    got = collect(session, rows)
    res = Result(path=path, notes=list(notes) + got.notes, source=source)
    layers, ents = {}, []
    # 0.43 (Fen 261209: "Even though its just an inch, I want this perfect not an inch off"): written in the
    # office's coordinate system when the project has one (officecrs); heights as they are
    from . import officecrs

    office = officecrs.code(p)
    if office is not None and got.items:
        sizes = [len(it.pts) for it in got.items]
        try:
            moved, how = officecrs.to_office(p, np.vstack([it.pts[:, :2] for it in got.items]))
        except officecrs.OfficeCrsError as e:
            raise CadExportError(f"The drawing is to be in EPSG:{office}, the office's coordinate system. {e}") from e
        at = 0
        for it, n in zip(got.items, sizes):
            it.pts = np.column_stack([moved[at : at + n], it.pts[:, 2]])
            at += n
        note = f"Coordinates are in EPSG:{office}, the office's coordinate system (the project is EPSG:{p.epsg})"
        if how == "fit":
            note += (
                f", by the conversion kept with the project (within {officecrs.fit(p)['error']:.4f} across the site)"
            )
        res.notes.insert(0, note)
    place = {r.key: i for i, r in enumerate(rows)}
    for it in sorted(got.items, key=lambda it: place[it.row]):  # (in the table's order: a layer is its first row's)
        row = by_key[it.row]
        base = row.layer
        if row.status:  # a status typed into the table's name is not written twice (L-TOPO-MAJ-E + -E)
            base = re.sub(r"-(E|D|N\d*)$", "", base)
        name = layer_name(base + suffix(p, row, it.status, session.sid))
        look = (row.pen, row.linetype.upper())
        if layers.setdefault(name, look) != look:  # two rows on one layer: the layer is the first's, this
            it.pen, it.linetype = look  # line carries its own pen and linetype
        if it.kind == "text" and not it.radius:  # (0.105.36: a dimension's or leader's text has its own height)
            it.radius = got.text_h
        ents.append((name, it))
        res.layers[name] = res.layers.get(name, 0) + 1
    try:
        from . import cad

        linked = [str(el.Name or "") for el in cad.links(p)]
    except Exception as e:  # noqa: BLE001 (the note alone is lost: said in the log)
        log.caught(e, "DXF export: looking for linked drawings")
        linked = []
    if linked:  # (Fen 261209: "i assume it doesnt export the CAD context right?")
        res.notes.append("Linked CAD drawings are not exported (they are already in CAD): " + ", ".join(linked))
    drawn = {it.row for it in got.items}
    waiting = [by_key[k].label for k in NOT_YET if by_key[k].export]
    if waiting:
        res.notes.append("Not drawn by this version yet: " + ", ".join(waiting))
    empty = [r.label for r in rows if r.export and r.key not in drawn and r.key not in NOT_YET]
    if empty:
        res.notes.append("Nothing to draw in this phase: " + ", ".join(empty))
    off = [r.label for r in rows if not r.export]
    if off:
        res.notes.append("Switched off in the layer table: " + ", ".join(off))
    if not ents:
        raise CadExportError("There is nothing to export in this phase")
    try:
        write_dxf(path, layers, ents)
    except OSError as e:
        raise CadExportError(f"{path.name} could not be written ({e}). Is it open in another program?") from e
    paths = _json(_stored(p).get("Paths"), {})
    rel = path
    if p.path is not None:
        try:
            rel = Path(os.path.relpath(path, Path(p.path).parent))
        except ValueError:  # (another drive: no way from the project's folder to it)
            res.notes.append("The file is on another drive than the project: its whole path is kept")
    paths[_key(session)] = rel.as_posix()
    kept = [{"key": r.key, "layer": r.layer, "status": r.status, "export": r.export, "linetype": r.linetype,
             "pen": r.pen} for r in rows]  # fmt: skip
    p.set_pset(p.ifc_project, PSET, {"Paths": json.dumps(paths, sort_keys=True), "Layers": json.dumps(kept)})
    return res
