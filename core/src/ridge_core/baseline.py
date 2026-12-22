"""Baseline contours (0.88.0; Fen 261217: "if we export to DXF we'll be trying to match new contours directly back
to the survey contours that came from the engineer"; "wonder if we need to establish like base or existing contours
as a baseline, which could be basically the contours cut say at the end of a given phase, or point to a specific
input layer like a survey").

The existing contours a design's new contours are measured from and tied into. Until 0.88 they were always cut from
the From terrain's mesh (New Contours' From; the DXF's existing contours). A mesh is within its tolerance of the
ground it was made from, and on gentle ground that is feet sideways: on Site A, of the existing ground's contours
inside the survey, 70 % of their points lay within half a foot of the engineer's own lines in Exact (tolerance 0.25
ft), 39 % in Draft (0.5 ft), 80 % at a tolerance of 0.10 ft; the furthest 11 to 14 ft off, whatever the tolerance.

So the baseline may be **a survey's own lines**: a TIN operation whose break lines are contours (each at one
height: what a survey's contour drawing brings in) is offered by name. Chosen (`choose`, `get`; kept in the IFC),
then inside the ground those lines cover (`Baseline.cover`):

* the existing contours ARE those lines (`existing`): the DXF writes them as they were drawn, never cut again from
  a mesh;
* a new contour is what the design's contour is where the ground changed, and each end of it is brought onto the
  survey's line of its height where that is within `TIE_FT` (`tie`): it meets the engineer's line, by construction,
  whatever the mesh and its tolerance.

Not chosen (""), or outside what the lines cover: as until 0.88, the From terrain's own contours.

0.92.0 (Fen 261217: "the baseline contours taken from linework (or a TIN, or starting DEM contours, selectable)"):
two more sources. **The DEM's own contours** (`DEM`): cut from the survey's cells themselves in the project area, at
the contours' interval, never from a mesh made of them. **A line layer brought in as context** (`CONTEXT` + its
name): its lines each at one height, from the heights they came in with (their Z) or from a number field named for
an elevation (`ELEVATION_FIELDS`). A linked CAD drawing keeps no heights in Ridge, so it can't be one: bring the
engineer's contours in as context (with their Z) for that.

Nothing here is stored but the choice.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely
import shapely.ops

from . import log
from .pset_cache import cached_pset

KEY = "BaselineContours"  # (Ridge_Project) "", "tin:<GlobalId>", "dem" or "context:<layer>"
TIN = "tin:"
DEM = "dem"  # (0.92.0) the DEM's own contours
CONTEXT = "context:"  # (0.92.0) a context line layer's lines, each at its height
ELEVATION_FIELDS = ("elevation", "elev", "contour", "contour_el", "z", "height", "level")
MIN_LINES = 3  # a TIN operation with at least this many break lines each at one height is a survey of contours
LEVEL_TOL_FT = 0.005  # a break line is a contour when its heights are all within this
TIE_FT = 15.0  # an end of a new contour is brought onto the baseline's line of its height within this
COVER_FT = 25.0  # the ground the lines cover: within this of them, less a little at its edge


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


@dataclass
class Baseline:
    """A survey's own contour lines: {level (local, rounded): [LineString]} and the ground they cover."""

    source: str
    name: str
    lines: dict = field(default_factory=dict)
    cover: object = None

    def at(self, level: float):
        """The lines at a level (local), as one geometry, or None."""
        got = self.lines.get(round(float(level), 3))
        return shapely.union_all(got) if got else None

    def segments(self) -> tuple:
        """(segments (n, 2, 2), levels (n,)) of every line: as `terrain.contour_segments` gives a terrain's."""
        segs, levels = [], []
        for level, lines in self.lines.items():
            for g in lines:
                xy = np.asarray(g.coords, float)[:, :2]
                if len(xy) >= 2:
                    segs.append(np.stack([xy[:-1], xy[1:]], axis=1))
                    levels.append(np.full(len(xy) - 1, level))
        if not segs:
            return np.zeros((0, 2, 2)), np.zeros(0)
        return np.concatenate(segs), np.concatenate(levels)


def get(project) -> str:
    """The baseline chosen: "" (the From terrain's own contours) or "tin:<GlobalId>"."""
    if project is None:
        return ""
    return str((cached_pset(project.ifc_project, "Ridge_Project") or {}).get(KEY) or "")


def choose(project, source: str) -> None:
    source = str(source or "")
    if source and source not in dict(choices(project)):
        raise ValueError("That is not a survey of contour lines in this project")
    if get(project) != source:
        project.set_pset(project.ifc_project, "Ridge_Project", {KEY: source or None})


def _contour_lines(project, op, sid) -> dict:
    """{level (local, rounded): [LineString]} of a TIN operation's break lines that are each at one height."""
    from . import tin

    tol = LEVEL_TOL_FT * _ft(project)
    out = {}
    for el in tin.input_elements(project, op, sid):
        if tin.role(el) != "break":
            continue
        pts = np.asarray(tin.break_points(el), float)
        if len(pts) < 2 or not np.isfinite(pts).all() or np.ptp(pts[:, 2]) > tol:
            continue
        if float(np.hypot(*np.diff(pts[:, :2], axis=0).T).sum()) <= 0:
            continue
        out.setdefault(round(float(np.median(pts[:, 2])), 3), []).append(shapely.LineString(pts[:, :2]))
    return out


def _surveys(project) -> list:
    """[(TIN operation, the state it is in)] of every state's TIN operations, the Existing phase's first."""
    from . import kinds, operations, states

    out, seen = [], set()
    reg = sorted(states._registry(project), key=lambda s: 0 if s.get("phase") == "existing" else 1)
    for s in reg:
        try:
            ops = operations.operations(project, s["id"])
        except Exception as e:  # noqa: BLE001 (a state that cannot be read: none of its operations offered)
            log.caught(e, f"baseline contours: the operations of {s.get('id')}")
            continue
        for op in ops:
            if op.GlobalId in seen:
                continue
            try:
                is_tin = kinds.operation(op).key == "TIN"
            except Exception:  # noqa: BLE001 (not an operation Ridge knows)
                is_tin = False
            if is_tin:
                seen.add(op.GlobalId)
                out.append((op, s["id"]))
    return out


def _context_lines(project, layer) -> dict:
    """{level (local, rounded): [LineString]} of a context layer's lines, each at one height: the heights it came in
    with, else a number field named for an elevation. {} when it has neither."""
    from . import context_read

    tol = LEVEL_TOL_FT * _ft(project)
    oz = project.origin[2]
    out = {}
    for el in context_read.features(project, layer):
        try:
            g = context_read.feature_geometry_map(project, el, heights=True)
        except Exception as e:  # noqa: BLE001 (that one left out, said)
            log.caught(e, f"baseline contours: a line of {layer}")
            continue
        lines = [x for x in shapely.get_parts(g) if x.geom_type == "LineString"] if g is not None else []
        if not lines:
            continue
        level = None
        z = np.concatenate([np.asarray(x.coords, float)[:, 2] for x in lines if x.has_z]) if any(
            x.has_z for x in lines) else np.zeros(0)  # fmt: skip
        if len(z) and np.isfinite(z).all() and np.ptp(z) <= tol * project.map_scale:
            level = float(np.median(z)) / project.map_scale - oz
        if level is None:
            vals = project.pset_values(el, "Ridge_Attributes") or {}
            for name, v in vals.items():
                if str(name).lower() in ELEVATION_FIELDS and isinstance(v, (int, float)) and not isinstance(v, bool):
                    level = float(v) / project.map_scale - oz
                    break
        if level is None:
            continue
        for x in lines:
            c = np.asarray(x.coords, float)[:, :2]
            loc = np.column_stack(project.to_local_xy(c[:, 0], c[:, 1]))
            if len(loc) >= 2:
                out.setdefault(round(level, 3), []).append(shapely.LineString(loc))
    return out


def _dem_lines(project, interval: float) -> dict:
    """{level (local, rounded): [LineString]}: the DEM's own contours over the project area's tiles, cut from its
    cells (never from a mesh made of them)."""
    from . import contours, terrain
    from .survey import SurveyGrid, block_tin, full_grid

    grid = SurveyGrid(project)
    if not grid.available or grid.reader is None:
        return {}
    segs, levels = [], []
    offset = (-project.origin[2]) % interval
    gt = project.local_gt(grid.gt)
    for el in terrain.surfaces(project, "EXISTING"):
        p = cached_pset(el, "Ridge_Terrain") or {}
        if terrain.tile_key(el) is None or "BlockCol" not in p:
            continue
        zb = grid.reader.read(p["BlockCol"], p["BlockRow"], p["BlockCols"], p["BlockRows"])  # (every DEM cell)
        verts, tris = full_grid(zb)
        t = block_tin(zb, verts, tris, p["BlockCol"], p["BlockRow"], gt, project.local_origin)
        s, lev = terrain.contour_segments(t.points, t.triangles, interval, offset, snap=contours.snap(project))
        if len(s):
            segs.append(s[:, :, :2])
            levels.append(lev)
    out = {}
    if not segs:
        return out
    s, lev = np.concatenate(segs), np.round(np.concatenate(levels), 3)
    for level in np.unique(lev):
        merged = shapely.line_merge(shapely.union_all(shapely.linestrings(s[lev == level]), grid_size=1e-6))
        out[float(level)] = [g for g in shapely.get_parts(merged) if g.geom_type == "LineString"]
    return out


def choices(project) -> tuple:
    """(("", "The From terrain's own contours"), ("dem", "The DEM's own contours"), ("tin:<id>", "<name>: its own
    lines"), ("context:<layer>", "<layer>: its lines"), ...): every TIN operation whose break lines are contours, and
    every context layer of lines each at one height."""
    out = [("", "The From terrain's own contours")]
    if project is None:
        return tuple(out)
    from . import survey

    if survey.reference(project):
        out.append((DEM, "The DEM's own contours"))
    for op, sid in _surveys(project):
        try:
            lines = _contour_lines(project, op, sid)
        except Exception as e:  # noqa: BLE001 (said: that one is not offered)
            log.caught(e, f"baseline contours: reading {op.Name}")
            continue
        if sum(len(v) for v in lines.values()) >= MIN_LINES:
            out.append((TIN + op.GlobalId, f"{op.Name or 'TIN'}: its own lines"))
    from . import context_read

    for layer in context_read.layers(project):
        try:
            lines = _context_lines(project, layer)
        except Exception as e:  # noqa: BLE001 (said: that one is not offered)
            log.caught(e, f"baseline contours: reading {layer}")
            continue
        if sum(len(v) for v in lines.values()) >= MIN_LINES:
            out.append((CONTEXT + layer, f"{layer}: its lines"))
    return tuple(out)


def _baseline(project, source, name, lines):
    if not lines:
        return None
    ft = _ft(project)
    every = shapely.union_all([g for v in lines.values() for g in v])
    cover = every.buffer(COVER_FT * ft).buffer(-(COVER_FT + 3.0) * ft)
    return Baseline(source, name, lines, cover if not cover.is_empty else None)


def read(project, source=None, interval: float | None = None):
    """The Baseline chosen (or `source`), or None: none chosen, or it is no longer in the project (said in the log:
    then as with none). interval: the contours' (project units), for the DEM's own contours."""
    source = get(project) if source is None else str(source or "")
    if source == DEM:
        every = interval or 1.0 * _ft(project)
        return _baseline(project, source, "The DEM", _dem_lines(project, float(every)))
    if source.startswith(CONTEXT):
        from . import context_read

        layer = source[len(CONTEXT) :]
        if layer not in context_read.layers(project):
            log.note(f"Baseline contours: {layer} is no longer in the project; the From terrain's own contours used")
            return None
        return _baseline(project, source, layer, _context_lines(project, layer))
    if not source.startswith(TIN):
        return None
    guid = source[len(TIN) :]
    for op, sid in _surveys(project):
        if op.GlobalId != guid:
            continue
        return _baseline(project, source, str(op.Name or "TIN"), _contour_lines(project, op, sid))
    log.note(f"Baseline contours: {source} is no longer in the project; the From terrain's own contours used", "INFO")
    return None


def existing(base: Baseline, segs, levels) -> tuple:
    """A terrain's contours (segments (n, 2, k), levels) with the baseline's own lines in place of them inside what
    the baseline covers: (segments (m, 2, 2), levels (m,))."""
    segs = np.asarray(segs, float)
    levels = np.asarray(levels, float)
    own_s, own_l = base.segments()
    if base.cover is None or not len(segs):
        keep = np.ones(len(segs), bool)
    else:
        mid = segs[:, :, :2].mean(axis=1)
        keep = ~shapely.contains_xy(base.cover, mid[:, 0], mid[:, 1])
    out_s = [segs[keep][:, :, :2]] if keep.any() else []
    out_l = [levels[keep]] if keep.any() else []
    if len(own_s):
        out_s.append(own_s)
        out_l.append(own_l)
    if not out_s:
        return np.zeros((0, 2, 2)), np.zeros(0)
    return np.concatenate(out_s), np.concatenate(out_l)


def tie(base: Baseline, xy, level: float, within: float) -> np.ndarray:
    """A new contour's line (n, 2) with each end brought onto the baseline's line of its level, where one is within
    `within` of that end: a point added there (the line as it was between its ends). A closed line is left alone."""
    xy = np.asarray(xy, float)[:, :2]
    if len(xy) < 2 or np.allclose(xy[0], xy[-1]):
        return xy
    old = base.at(level)
    if old is None or old.is_empty:
        return xy
    out = [xy]
    for end, first in ((xy[0], True), (xy[-1], False)):
        pt = shapely.Point(end)
        d = float(shapely.distance(old, pt))
        if d < 1e-6 or d > within:
            continue
        on = shapely.ops.nearest_points(old, pt)[0]
        q = np.array([[on.x, on.y]])
        out = [q, *out] if first else [*out, q]
    return np.vstack(out)
