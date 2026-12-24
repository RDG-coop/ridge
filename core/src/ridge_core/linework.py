"""Linework (0.33, Fen 261206: "one central linework processing hub, so that its all done using the same tools,
line weights, etc."): every kind of line Ridge draws, its color, weight and dashes, said once.

Both apps draw from this list, each in its own way: QGIS at the weight in millimeters on the page, Blender at
its own weight × its Line scale (which grows as the view zooms out, so lines never fade to nothing), as Grease
Pencil strokes ("Styled") or as Blender's plain thin lines ("Plain"). A project's own weights are kept in the IFC
(Ridge_Linework on the project), so everyone on the project sees the same.

What is worked out here, once for both apps (plain numpy, no app imports):

* **draping**: a line in plan made dense and set on the ground shown, then lifted a hair, so it is never hidden in
  the ground nor cutting through it (Fen 261206: context "going under and over the surface");
* **clipping**: lines cut to a section's blocks (each a set of planes, kept where n·p + d >= 0), so nothing is left
  "floating around" beyond the cut (Fen 261205, 261206).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace

import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_Linework"
LIFT_FT = 0.15  # how far a line on the ground is lifted above it (feet)
DRAPE_FT = 2.0  # a line on the ground gets a point at least this often (feet), to follow it between corners


@dataclass(frozen=True)
class Kind:
    """One kind of line. mm: its weight on the page (QGIS, printed sections); blender: its weight in Blender
    (× the Line scale); dash: (dash, gap, ...) in mm, or None; ground: drawn on the ground (draped and lifted)."""

    key: str
    label: str
    rgb: tuple
    mm: float
    blender: float
    dash: tuple | None = None
    ground: bool = True


CONTOUR_RGB = (0.33, 0.21, 0.10)  # every contour's one dark brown (0.58.0)
KINDS = {
    k.key: k
    for k in (
        # 0.58.0 (Fen 261213: "They should all be the dark brown color. And min and maj contours should be the same
        # color, just with the maj being a thicker line weight")
        Kind("contour_major", "Major contours", CONTOUR_RGB, 0.35, 1.0),
        Kind("contour_minor", "Minor contours", CONTOUR_RGB, 0.18, 0.5),
        Kind("contour_new", "New contours", (0.90, 0.05, 0.05), 0.50, 1.5),
        Kind("soil_line", "Soil lines", (0.42, 0.30, 0.20), 0.25, 0.8, (4.0, 2.0)),
        # 0.56.5 (Fen 261213: "the soil horizons color is a brown the same as the contours ... a dotted green")
        Kind("soil_crossing", "Where grading crosses a horizon", (0.18, 0.55, 0.22), 0.35, 1.0, (1.0, 1.5)),
        Kind("water_table", "Water table", (0.18, 0.44, 0.82), 0.35, 0.5, (1.0, 1.5)),  # (Blender 0.5: Fen 261207)
        Kind("context", "Context", (0.0, 0.0, 0.0), 0.25, 0.8),
        # 0.105.19 (Fen 261222: "make the rails grease pencils ... Make them by default about 5x as big line weight so
        # their visible"): the clearing's three rails, solid (dots this thick run together)
        Kind("clearing", "Clearing: outline", (0.55, 0.15, 0.10), 1.75, 5.0),
        # 0.105.16 (Fen 261222: "the rails are just showing as wireframe, can you make them grease pencil colors like
        # the rail preview"): the limits of clearing, the trees' and the point cloud's
        Kind("clearing_limit", "Clearing: limit, trees", (0.95, 0.62, 0.05), 1.75, 5.0),
        # (0.105.17) the trees as the sun sees them: the crowns of those cut, and of those kept
        Kind("clearing_crown_cut", "Solar clearing: crowns cut", (0.85, 0.12, 0.10), 0.25, 1.0, None, False),
        Kind("clearing_crown_kept", "Solar clearing: crowns kept", (0.15, 0.55, 0.20), 0.25, 1.0, None, False),
        # (0.105.44, Fen 261222: protected trees "easy to spot in both apps": a ring on the ground round each)
        Kind("protected_tree", "Planting: protected trees' rings", (0.95, 0.72, 0.05), 0.6, 2.5, None, True),
        Kind("clearing_limit_cloud", "Clearing: limit, point cloud", (0.10, 0.50, 0.85), 1.75, 5.0),
        Kind("solar_banana", "Clearing: solar banana's lines", (0.95, 0.70, 0.05), 0.5, 2.0, None, False),
        # (0.105.40, Fen 261223: the Secondary sun's "separate second preview line")
        Kind("solar_secondary", "Clearing: Secondary sun's lines", (0.69, 0.25, 0.85), 0.5, 2.0, None, False),
        # (0.105.45, Fen 261223: "a second rail preview type line on the ground showing the second option")
        Kind("solar_secondary_limit", "Clearing: Secondary sun's limit", (0.69, 0.25, 0.85), 1.75, 5.0),
        # (0.105.45, Fen 261223: "preview the trees by every 10% ... that gradation in preview rail lines of
        # different colors"): what would be cut for 100, 90, 80 and 70% of the sun's energy
        Kind("access_step_100", "Clearing: solar access 100%", (0.70, 0.08, 0.10), 1.25, 4.0),
        Kind("access_step_90", "Clearing: solar access 90%", (0.92, 0.38, 0.05), 1.25, 4.0),
        Kind("access_step_80", "Clearing: solar access 80%", (0.90, 0.72, 0.05), 1.25, 4.0),
        Kind("access_step_70", "Clearing: solar access 70%", (0.30, 0.62, 0.20), 1.25, 4.0),
        Kind("building", "Building edges", (0.15, 0.15, 0.15), 0.35, 1.0, None, False),
        Kind("trunk", "Tree trunks (scan)", (0.40, 0.26, 0.13), 0.35, 2.0, None, False),  # 0.33: Ridge Points
        Kind("section_line", "Section lines", (0.0, 0.0, 0.0), 0.50, 0.5, None, False),  # (Blender: Fen 261207)
        Kind("section_outline", "Section cut outline", (0.0, 0.0, 0.0), 0.70, 0.5, None, False),
        # 0.43.1 (Fen 261210: "Solid red for the base rails. Dotted orange for the daylight areas where it hits grade.
        # Black for the centerline of the alignment and dotted black for the fillet preview ... base rail red a
        # slightly thicker line weight"): the rail preview, both apps
        Kind("rail_base", "Rail preview: base rails", (0.85, 0.08, 0.08), 0.8, 3.0, None, False),
        # 0.44 (Fen 261210): the daylight line solid ("can just be solid orange"); the Alignment as drawn a dark
        # black line, as graded (its corners rounded) dotted black, both always shown, so the rail preview is only
        # the base rails and the daylight line
        Kind("rail_daylight", "Rail preview: daylight", (0.93, 0.55, 0.10), 0.5, 2.0, None, False),
        # 0.45 (Fen 261210: "an outside bound to the merged limits of grading for all the operations"): a darker
        # orange, heavier, dashed
        Kind(
            "rail_overall", "Rail preview: overall limit of grading", (0.75, 0.38, 0.05), 1.0, 3.5, (4.0, 1.5), False
        ),
        # 0.105.29 (Fen 261222: a Vehicle on each Alignment "shown with the rail preview"): the ground its body
        # covers, and where that is off the travelled way
        Kind("rail_vehicle", "Rail preview: a vehicle's path", (0.05, 0.50, 0.55), 0.5, 2.0, (3.0, 1.5), False),
        Kind("rail_vehicle_over", "Rail preview: a vehicle off the way", (0.85, 0.10, 0.60), 0.9, 3.5, None, False),
        Kind("alignment", "Alignment line", (0.0, 0.0, 0.0), 0.7, 2.5, None, False),
        Kind(
            "alignment_graded", "Alignment as graded (corners rounded)", (0.0, 0.0, 0.0), 0.4, 1.6, (0.6, 0.9), False
        ),
    )
}
BLENDER_LINE_WIDTHS = 0.1  # Blender's Line widths (a scene setting) to start with (0.34, Fen 261207; 0.5 before)


RAIL_KINDS = {
    "BaseEdge": "rail_base",
    "DaylightLine": "rail_daylight",
    "OverallLimit": "rail_overall",
    "VehiclePath": "rail_vehicle",  # (0.105.29)
    "VehicleOver": "rail_vehicle_over",
}  # (0.43.1; 0.44 the Armature left out)


def kinds(project=None) -> dict:
    """Every kind, with the project's own weights where it has set them."""
    own = weights_set(project) if project is not None else {}
    out = {}
    for key, k in KINDS.items():
        w = own.get(key) or {}
        out[key] = replace(k, mm=float(w.get("mm", k.mm)), blender=float(w.get("blender", k.blender)))
    return out


def kind(project, key: str) -> Kind:
    if key not in KINDS:
        raise KeyError(f"No such kind of line: {key}")
    return kinds(project)[key]


def weights_set(project) -> dict:
    """The project's own weights: {key: {"mm": .., "blender": ..}} (only those it changed)."""
    v = cached_pset(project.model.by_type("IfcProject")[0], PSET) or {}
    try:
        got = json.loads(v.get("Weights") or "{}")
    except (TypeError, ValueError):
        return {}
    return {k: w for k, w in got.items() if k in KINDS and isinstance(w, dict)}


def set_weight(project, key: str, app: str, value: float | None) -> None:
    """A kind's weight in one app ("mm": QGIS and the page; "blender"); None: back to Ridge's own."""
    if key not in KINDS:
        raise KeyError(f"No such kind of line: {key}")
    if app not in ("mm", "blender"):
        raise ValueError(f"A weight is for 'mm' or 'blender', not {app!r}")
    own = weights_set(project)
    w = dict(own.get(key) or {})
    if value is None or abs(float(value) - getattr(KINDS[key], app)) < 1e-9:
        w.pop(app, None)
    else:
        if not np.isfinite(float(value)) or float(value) <= 0:
            raise ValueError("A line's weight is more than nothing")
        w[app] = round(float(value), 4)
    if w:
        own[key] = w
    else:
        own.pop(key, None)
    project.set_pset(project.model.by_type("IfcProject")[0], PSET, {"Weights": json.dumps(own, sort_keys=True)})


def lift(project) -> float:
    """How far a line on the ground is lifted above it, in project units."""
    return LIFT_FT * 0.3048 / project.length_unit.metres


# ---------------------------------------------------------------- draping


def densify(pts, every: float) -> np.ndarray:
    """A line's points with more between them, at most `every` apart (plan distance); its corners kept."""
    pts = np.asarray(pts, float)
    if len(pts) < 2 or every <= 0:
        return pts
    seg = np.diff(pts, axis=0)
    n = np.maximum(np.ceil(np.hypot(seg[:, 0], seg[:, 1]) / every).astype(int), 1)
    t = np.concatenate([np.arange(k) / k for k in n])
    start = np.repeat(np.arange(len(seg)), n)
    out = pts[start] + seg[start] * t[:, None]
    return np.vstack([out, pts[-1:]])


def _across(d, half: float) -> tuple:
    """The points half a line's width to each side of it ((n, 2) each), square to the way it runs there."""
    xy = d[:, :2]
    way = np.gradient(xy, axis=0) if len(xy) > 2 else np.repeat(xy[-1:] - xy[:1], len(xy), axis=0)
    n = np.linalg.norm(way, axis=1, keepdims=True)
    way = np.divide(way, n, out=np.zeros_like(way), where=n > 1e-12)
    side = np.column_stack([-way[:, 1], way[:, 0]]) * half
    return xy + side, xy - side


def drape(project, lines, ground, every: float | None = None, half: float = 0.0) -> list:
    """Lines in plan (local, each (n, 2 or 3)) set on the ground: made dense, each point at the ground's height
    there (ground(xy) -> z, NaN off it) plus the lift. A point off the ground keeps its own height if it has
    one, else its neighbors'. Returns [(m, 3)] local.

    half (0.105.23, Fen 261222, a property boundary drawn 5 mm wide in red showing only in bits: "it comes out
    really odd"): half the width the line is drawn with. A wide line is a flat ribbon; on a slope the ground beside
    its middle is higher than under it, and that half of it was under the ground. Each point is set on the highest
    of the ground under its middle and under its two edges, and lifted by half its width more: seen in a real window
    on Site E, set on the ground alone it still dipped under every rise between its points, and seen from the side
    (it is drawn facing the eye) its lower half stood in the ground."""
    if every is None:
        every = DRAPE_FT * 0.3048 / project.length_unit.metres
    up = lift(project)
    out = []
    for pts in lines:
        p = np.asarray(pts, float)
        if len(p) < 2:
            continue
        own_z = p.shape[1] >= 3
        d = densify(p if own_z else np.column_stack([p, np.full(len(p), np.nan)]), every)
        z = np.asarray(ground(d[:, :2]), float)
        if half > 0:
            for side in _across(d, float(half)):
                zs = np.asarray(ground(side), float)
                z = np.where(np.isfinite(zs) & (~np.isfinite(z) | (zs > z)), zs, z)
        miss = ~np.isfinite(z)
        if miss.any():
            z[miss] = d[miss, 2]
            miss = ~np.isfinite(z)
            if miss.all():
                continue
            if miss.any():
                idx = np.arange(len(z))
                z[miss] = np.interp(idx[miss], idx[~miss], z[~miss])
        out.append(np.column_stack([d[:, :2], z + up + max(float(half), 0.0)]))
    return out


# ---------------------------------------------------------------- clipping


def clip_segments(a, b, planes) -> tuple:
    """Segments ((m, 3) starts and ends) cut to one convex block: kept inside every plane (n·p + d >= 0),
    ends brought onto a plane where they cross it. All at once (contours are many thousands of segments)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    for pl in planes:
        n, d = np.asarray(pl[:3], float), float(pl[3])
        va, vb = a @ n + d, b @ n + d
        keep = (va >= 0) | (vb >= 0)
        a, b, va, vb = a[keep], b[keep], va[keep], vb[keep]
        den = va - vb
        f = va / np.where(np.abs(den) < 1e-12, 1.0, den)
        q = a + f[:, None] * (b - a)
        a = np.where((va < 0)[:, None], q, a)
        b = np.where((vb < 0)[:, None], q, b)
    return a, b


def clip(a, b, blocks) -> tuple:
    """Segments cut to a section's blocks (a bent section is several, each convex): what lies in any of them.
    blocks: [[plane]] or None (nothing cut)."""
    a, b = np.asarray(a, float).reshape(-1, 3), np.asarray(b, float).reshape(-1, 3)
    if not blocks:
        return a, b
    ka, kb = [], []
    for planes in blocks:
        ca, cb = clip_segments(a, b, planes)
        ka.append(ca)
        kb.append(cb)
    a, b = np.vstack(ka), np.vstack(kb)
    keep = np.linalg.norm(b - a, axis=1) > 1e-9
    return a[keep], b[keep]


def segments(lines) -> tuple:
    """Polylines as segments: (starts (m, 3), ends (m, 3))."""
    a, b = [], []
    for pts in lines:
        p = np.asarray(pts, float)
        if len(p) >= 2:
            a.append(p[:-1])
            b.append(p[1:])
    if not a:
        return np.zeros((0, 3)), np.zeros((0, 3))
    return np.vstack(a), np.vstack(b)


_DASHED: dict = {}  # (0.44) the last few lines' dashes, by the lines and the pattern: a state switched back to
DASHED_KEPT = 24


def dashed(lines, dash, per_mm: float) -> list:
    """Lines cut into their dashes: dash in mm, per_mm: line units in one mm (the dashes' size in the view). The same
    lines and pattern asked for again (a state switched back to: 0.44) are not cut again."""
    import hashlib

    from .layerstyles import dash_pieces

    if not dash:
        return [np.asarray(p, float) for p in lines]
    pat = tuple(float(d) * per_mm for d in dash)
    arrs = [np.ascontiguousarray(p, dtype=float) for p in lines]
    h = hashlib.sha1(repr(pat).encode())
    for a in arrs:
        h.update(a.tobytes())
        h.update(b"|")
    key = h.hexdigest()
    hit = _DASHED.pop(key, None)
    if hit is None:
        hit = [q for p in arrs for q in dash_pieces(p, pat) if len(q) >= 2]
    _DASHED[key] = hit
    while len(_DASHED) > DASHED_KEPT:
        _DASHED.pop(next(iter(_DASHED)))
    return [q.copy() for q in hit]
