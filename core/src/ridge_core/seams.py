"""Hardscapes meeting at a seam (0.46, Fen 261210: "When hardscapes meet or get within say a certain threshold, can we
have the actual geometries meet? Maybe they could have a "seam" line drawn but the meshes would merge together? This
could be a general option sitting just above the hardscape list, which could toggle on and off, have a distance
threshold ... The seam would keep different materials/textures separate"; 17:32: 0.5 ft the default).

With Merge on, the hardscapes shown are taken in the list's order. Each keeps its own outline, cut back where an
earlier one already is (an overlap goes to the earlier one), and grown across any gap to an earlier one no wider than
the distance (the gap between their facing edges filled). Where two meet is a **seam**: a line drawn in both apps and
the DXF. Each keeps its own material and layers up to the seam: the solids are still one per hardscape, their edges
on the seam. Each keeps its own height too: where two have different offsets a step shows at the seam.

Kept with the project (Ridge_HardscapeMerge on the IfcProject): On, Distance (feet)."""

from __future__ import annotations

import hashlib

import shapely

from .pset_cache import cached_pset

PSET = "Ridge_HardscapeMerge"
DEFAULT_FT = 0.5
_CACHE: dict = {}


def settings(project) -> tuple[bool, float]:
    """(on, distance in feet)."""
    p = cached_pset(project.ifc_project, PSET) or {}
    return bool(p.get("On", False)), float(p.get("Distance", DEFAULT_FT) or DEFAULT_FT)


def set_settings(project, on=None, distance=None) -> None:
    now_on, now_d = settings(project)
    on = now_on if on is None else bool(on)
    d = now_d if distance is None else max(float(distance), 0.0)
    project.set_pset(project.ifc_project, PSET, {"On": on, "Distance": d})
    _CACHE.clear()


def _signature(project, sid, raw) -> str:
    h = hashlib.sha1(repr(settings(project)).encode())
    h.update(sid.encode())
    for el, g in raw:
        h.update(el.GlobalId.encode())
        h.update(g.wkb if g is not None else b"-")
    return h.hexdigest()


def _gap_hull(mine, other, d):
    """The gap between an outline and an earlier one no further than d from it: the hull of the outline's edge that
    faces the other (within d of it) and that edge's points brought straight across onto the other."""
    import numpy as np

    near = mine.boundary.intersection(other.buffer(d * 1.01))
    if near.is_empty:
        return None
    pts = shapely.get_coordinates(shapely.segmentize(near, max(d, 1e-3)))
    if not len(pts):
        return None
    across = shapely.get_coordinates(shapely.shortest_line(other, shapely.points(pts)))[0::2]
    hull = shapely.MultiPoint(np.vstack([pts, across])).convex_hull
    return hull if hull.geom_type == "Polygon" else None


def merged(project, sid, raw) -> tuple[dict, list]:
    """raw: [(element, its own outline or None)] in the list's order. Returns ({GlobalId: outline as merged},
    [seam lines]). Off: the outlines as they are, no seams."""
    on, dist_ft = settings(project)
    if not on:
        return {el.GlobalId: g for el, g in raw if g is not None}, []
    key = _signature(project, sid, raw)
    if key in _CACHE:
        return _CACHE[key]
    d = dist_ft * 0.3048 / project.length_unit.metres
    placed = []  # [(GlobalId, outline)]
    out, seams = {}, []
    for el, g in raw:
        if g is None or g.is_empty:
            continue
        mine = g
        for _gid, other in placed:
            if shapely.distance(mine, other) <= d:
                hull = _gap_hull(g, other, d)
                if hull is not None:
                    mine = mine.union(hull)
        taken = shapely.union_all([o for _g, o in placed]) if placed else None
        if taken is not None:
            mine = mine.difference(taken)
            touch = mine.boundary.intersection(taken.boundary)
            if not touch.is_empty and touch.length > 1e-6:
                seams.extend(shapely.get_parts(shapely.line_merge(touch)) if touch.geom_type != "LineString"
                             else [touch])  # fmt: skip
        mine = shapely.make_valid(mine)
        mine = shapely.union_all([q for q in shapely.get_parts(mine) if q.geom_type == "Polygon" and q.area > 1e-9])
        out[el.GlobalId] = mine
        placed.append((el.GlobalId, mine))
    seams = [s for s in seams if s.geom_type == "LineString" and s.length > 1e-6]
    if len(_CACHE) > 16:
        _CACHE.clear()
    _CACHE[key] = (out, seams)
    return out, seams


def seam_lines(project, sid, grade=None) -> list:
    """The seams in state sid ([LineString] local); none with Merge off."""
    from . import hardscape

    return hardscape.merged_footprints(project, sid, grade)[1]


def said(project) -> str:
    on, d = settings(project)
    return f"Merged within {d:g} ft, seams drawn" if on else "Not merged: each hardscape as drawn"
