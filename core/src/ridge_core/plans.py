"""Plans (0.71.0, Fen 261215: "a feature under General, beneath Section Views as its own carrot menu called "Plans".
If I could draw a rectangle and assign it an elevation, it could cut a plan view through the plane looking down. It
would want to have a list and be setup just like work areas or section Views").

A plan is an outline (drawn, the work area's, or a selected shape), an elevation it cuts at and how far below it is
seen (its depth; 0: all the way down). Kept with the project as work areas are (``Ridge_Plans.<id>``: its name, its
outline's WKT in local coordinates, its elevation (true, project units) and its depth; one property each, so two
people's plans merge) and which one cuts (``Ridge_Plans.Active``). Display only: nothing is cut, changed or left out
of the design. Ridge's own record (Fen 261215, option B), not Bonsai's drawings.

Blender cuts the model at the plan (section_solid: the outline's sides and a level plane at its elevation) and looks
down on it with a camera; QGIS draws what the plane passes through as lines (`cut_lines`).
"""

from __future__ import annotations

import json

import numpy as np
import shapely

LIST = "Ridge_Plans"
ACTIVE = "Active"
GHOST_OPACITY = 20.0  # % (0.74.0, Fen 261215: "the full model visible over the plan at say 20% opacity")
CUT_ABOVE_FT = 4.0  # a new plan cuts this far above the ground at its middle (a floor plan's usual cut)


def _list(project) -> dict:
    from .pset_cache import cached_pset

    return (cached_pset(project.ifc_project, LIST) or {}) if project is not None else {}


def _order(key) -> tuple:
    return (0, int(key), "") if str(key).isdigit() else (1, 0, str(key))


def plans(project) -> list:
    """Every plan: [{"id", "name", "geom" (None if it can't be read), "elevation", "depth"}], in the order made."""
    out = []
    ps = _list(project)
    for k in sorted((k for k in ps if k not in ("id", ACTIVE) and ps[k]), key=_order):
        try:
            rec = json.loads(ps[k])
        except (TypeError, ValueError):
            rec = {}
        try:
            g = shapely.from_wkt(str(rec.get("wkt") or ""))
            g = g if (g is not None and not g.is_empty and g.area > 0) else None
        except Exception:  # noqa: BLE001 (damaged: said in its row)
            g = None
        z, depth = float(rec.get("elevation") or 0.0), float(rec.get("depth") or 0.0)
        out.append({"id": k, "name": str(rec.get("name") or "Plan"), "geom": g, "elevation": z, "depth": depth,
                    "ghost": bool(rec.get("ghost", True)),
                    "ghost_opacity": float(rec.get("ghost_opacity", GHOST_OPACITY))})  # fmt: skip
    return out


def plan(project, ident):
    return next((p for p in plans(project) if p["id"] == str(ident)), None)


def active_id(project) -> str:
    return str(_list(project).get(ACTIVE) or "")


def active(project):
    """The plan cutting (its record), or None."""
    a = plan(project, active_id(project)) if project is not None else None
    return a if a is not None and a["geom"] is not None else None


def _write(project, ident, rec) -> None:
    project.set_pset(
        project.ifc_project, LIST, {str(ident): None if rec is None else json.dumps(rec, sort_keys=True)}
    )


def _rec(p) -> dict:
    wkt = shapely.to_wkt(p["geom"], rounding_precision=4) if p["geom"] is not None else ""
    return {"name": p["name"], "wkt": wkt, "elevation": round(float(p["elevation"]), 4),
            "depth": round(float(p["depth"]), 4), "ghost": bool(p.get("ghost", True)),
            "ghost_opacity": round(float(p.get("ghost_opacity", GHOST_OPACITY)), 2)}  # fmt: skip


def add(project, geom, name: str = "", elevation=None, depth: float = 0.0, ground=None) -> str:
    """Keep a new plan (an outline in local coordinates) and use it. Its elevation, when not given, CUT_ABOVE_FT above
    the ground at its middle (ground: a sampler of local heights). Returns its id."""
    from .workarea import checked

    g = checked(geom)
    used = {p["id"] for p in plans(project)}
    n = 1
    while str(n) in used:
        n += 1
    ident = str(n)
    if elevation is None:
        z = np.nan
        if ground is not None:
            c = g.representative_point()
            z = float(np.asarray(ground.sample(np.array([[c.x, c.y]])), float)[0])
        z = z if np.isfinite(z) else 0.0
        ft = 0.3048 / project.length_unit.metres
        elevation = z + project.origin[2] + CUT_ABOVE_FT * ft
    name = str(name or "").strip()[:60] or f"Plan {ident}"
    _write(project, ident, _rec({"name": name, "geom": g, "elevation": float(elevation), "depth": float(depth),
                                 "ghost": True, "ghost_opacity": GHOST_OPACITY}))  # fmt: skip
    project.set_pset(project.ifc_project, LIST, {ACTIVE: ident})
    return ident


def set_value(project, ident, key, value) -> None:
    p = plan(project, ident)
    if p is None:
        raise ValueError("That plan is gone")
    if key == "Elevation":
        p["elevation"] = float(value)
    elif key == "Depth":
        p["depth"] = max(float(value), 0.0)
    elif key == "Ghost":
        p["ghost"] = bool(value)
    elif key == "GhostOpacity":
        p["ghost_opacity"] = min(max(float(value), 0.0), 100.0)
    else:
        raise KeyError(key)
    _write(project, ident, _rec(p))


def rename(project, ident, name) -> bool:
    p = plan(project, ident)
    name = str(name or "").strip()[:60]
    if p is None or not name or name == p["name"]:
        return False
    p["name"] = name
    _write(project, ident, _rec(p))
    return True


def remove(project, ident) -> bool:
    if plan(project, ident) is None:
        return False
    _write(project, ident, None)
    if active_id(project) == str(ident):
        project.set_pset(project.ifc_project, LIST, {ACTIVE: ""})
    return True


def use(project, ident) -> None:
    ident = str(ident or "")
    if ident and plan(project, ident) is None:
        raise ValueError("That plan is gone")
    project.set_pset(project.ifc_project, LIST, {ACTIVE: ident})


# ---------- what the plane passes through (QGIS draws these; Blender cuts the meshes themselves)


def plane_segments(verts, tris, z) -> np.ndarray:
    """Where a mesh crosses the level z: segments (n, 2, 2) in plan. Upright faces too (a wall's cut is its
    outline)."""
    v = np.asarray(verts, float)
    t = np.asarray(tris, np.int64)
    if not len(t):
        return np.zeros((0, 2, 2))
    s = v[t][:, :, 2] - z
    s = np.where(np.abs(s) < 1e-9, 1e-9, s)
    pts = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        cross = (s[:, a] > 0) != (s[:, b] > 0)
        f = np.where(cross, s[:, a] / np.where(cross, s[:, a] - s[:, b], 1.0), 0.0)
        va, vb = v[t[:, a]][:, :2], v[t[:, b]][:, :2]
        pts.append((va + f[:, None] * (vb - va), cross))
    out = np.full((len(t), 2, 2), np.nan)
    filled = np.zeros(len(t), np.int64)
    for q, cross in pts:
        idx = np.nonzero(cross & (filled < 2))[0]
        out[idx, filled[idx]] = q[idx]
        filled[idx] += 1
    return out[filled == 2]


def _tris(faces) -> np.ndarray:
    """Polygons (lists of indices) as triangles (a fan each)."""
    out = [(f[0], f[k], f[k + 1]) for f in faces for k in range(1, len(f) - 1)]
    return np.asarray(out, np.int64).reshape(-1, 3)


def triangles_of(faces) -> np.ndarray:
    """A part's faces as triangles (n, 3): as they are when every face is a triangle, each fanned otherwise.
    0.105.36 (a colleague's project, QGIS on Windows, turning a plan on: "setting an array element with a
    sequence. The requested array has an inhomogeneous shape after 1 dimensions. The detected shape was (28,)"): a
    part whose faces have different numbers of corners (a volume made in Blender: quads and n-gons) cannot be made
    an array to look at; they are never made one."""
    faces = list(faces) if not isinstance(faces, np.ndarray) else faces
    if isinstance(faces, np.ndarray) and faces.ndim == 2 and faces.shape[1] == 3:
        return faces.astype(np.int64)
    if len(faces) and all(len(f) == 3 for f in faces):
        return np.asarray([[int(i) for i in f] for f in faces], np.int64).reshape(-1, 3)
    return _tris(faces)


def cut_lines(project, sid, p, session=None) -> list:
    """What the plan's level passes through, inside its outline: [(kind, shapely geometry, local)], kind "ground"
    (the terrain's line at that height), "building" or "hardscape", and (0.105.46, first) "inside": the area inside
    each building the plan cuts or sees below its cut (`_inside`), for a white ground under its plan.
    The geometry is a LineString, or (0.105.45) a
    MultiLineString: one area a part is cut through, its outline first and then the holes in it (a ring of walls
    built as one part has the rooms as its hole; a slab, its stair opening). Fen 261223: "In QGIS, turning on the
    plan no longer shows the floor plan of the building": what is cut through is filled since 0.105.39, and every
    closed line was filled by itself, so a part cut as a ring was filled across its hole, over the rooms."""
    from . import fromscan, structures, terrain

    if p is None or p["geom"] is None:
        return []
    z = float(p["elevation"]) - project.origin[2]
    out = []
    covered = []  # (0.105.46: what each building covers under the cut, and its cut's own segments)
    low = z - float(p.get("depth") or 0.0) if float(p.get("depth") or 0.0) > 0 else -np.inf
    pts, tris = terrain.merged_view(terrain.terrain_view(project, sid))
    if len(tris):
        out.append(("ground", plane_segments(pts, tris, z)))
    for b in structures.buildings(project, sid):
        if structures.hidden(b):
            continue
        for part in fromscan.shapes(project, b, sid):  # (0.105.24: as this design state has them)
            if part["kind"] == "opening":
                continue
            tri = triangles_of(part["faces"])
            segs = plane_segments(part["verts"], tri, z)
            out.append(("building", segs))
            zs = np.asarray(part["verts"], float)[:, 2] if len(part["verts"]) else np.zeros(0)
            if len(zs) and zs.min() <= z and zs.max() >= low:  # (at the cut or seen below it: not what is above)
                covered.append((b.GlobalId, fromscan.plan_shape(part["verts"], part["faces"]), segs))
    if session is not None:
        try:
            ok, _bad = session.hardscape.hardscape_solids()
            for _el, solids in ok:
                for s in solids:
                    out.append(("hardscape", plane_segments(s.verts, s.tris, z)))
        except Exception as e:  # noqa: BLE001 (said: the rest still drawn)
            from . import log

            log.caught(e, "the plan's cut through the hardscape")
    inner = p["geom"]
    lines = [("inside", g) for g in _inside(covered, inner)]  # (first: drawn under the rest)
    for kind, segs in out:
        if not len(segs):
            continue
        from .newcontours import joined

        segs3 = np.concatenate([segs, np.zeros((len(segs), 2, 1))], axis=2)
        closed = []
        for g in joined(segs3):
            g = shapely.force_2d(g).intersection(inner)
            for piece in shapely.get_parts(g):
                if piece.geom_type == "LineString" and piece.length > 1e-6:
                    if kind != "ground" and piece.is_closed and len(piece.coords) >= 4:
                        closed.append(piece)
                    else:
                        lines.append((kind, piece))
        lines += [(kind, g) for g in _areas(closed)]
    return lines


def _inside(covered, inner) -> list:
    """The inside of each building a plan cuts or sees below its cut (0.105.46, Fen 261224: "is it possible that
    when buildings are cut with a plan, that anywhere inside the building has the area below it blocked out? ... My
    goal is to have anywhere thats cut by a plan have a white background to block out the terrain below"): what its
    parts at the cut and below it cover seen from above (its floors and slabs: not the roof or the storeys above,
    whose eaves would reach past the walls), and what the lines of its cut close round (the rooms inside its
    walls, where a building has no floor: one from a scan, brought in light). A courtyard stays open. Each area a
    LineString (no hole) or a MultiLineString (its outline, then its holes), inside the plan's outline."""
    by = {}
    for gid, shape, segs in covered:
        shapes, lines = by.setdefault(gid, ([], []))
        if shape is not None and not shape.is_empty:
            shapes.append(shape)
        lines += [shapely.LineString(sg) for sg in segs if not np.allclose(sg[0], sg[1])]
    out = []
    for shapes, lines in by.values():
        try:
            if lines:
                # (snapped to a grid so walls that meet at a corner close: each part is cut by itself)
                noded = shapely.unary_union(shapely.set_precision(np.array(lines, dtype=object), 1e-4))
                rooms = shapely.get_parts(shapely.polygonize(list(shapely.get_parts(noded))))
                shapes = shapes + [q for q in rooms if q.geom_type == "Polygon" and q.area > 0]
            if not shapes:
                continue
            got = shapely.union_all(shapely.make_valid(np.array(shapes, dtype=object))).intersection(inner)
        except Exception as e:  # noqa: BLE001 (said: that building has no white under it, the cut still drawn)
            from . import log

            log.caught(e, "the inside of a building under a plan's cut")
            continue
        for poly in shapely.get_parts(got):
            if poly.geom_type != "Polygon" or poly.is_empty or poly.area <= 1e-9:
                continue
            rings = [shapely.LineString(poly.exterior.coords)]
            rings += [shapely.LineString(r.coords) for r in poly.interiors]
            out.append(rings[0] if len(rings) == 1 else shapely.MultiLineString(rings))
    return out


def _areas(closed) -> list:
    """The closed lines one part is cut in, as the areas they bound: a line inside another is a hole in it (and one
    inside a hole an area again). Each area a LineString (no hole) or a MultiLineString (its outline, then its
    holes); a line that bounds nothing is given back as it is."""
    if len(closed) < 2:
        return list(closed)
    area, loose = None, []
    for ln in closed:
        poly = shapely.Polygon(ln)
        if not poly.is_valid or poly.area <= 0:
            loose.append(ln)
            continue
        area = poly if area is None else area.symmetric_difference(poly)
    out = list(loose)
    for poly in shapely.get_parts(area) if area is not None else ():
        if poly.geom_type != "Polygon" or poly.is_empty:
            continue
        rings = [shapely.LineString(poly.exterior.coords), *[shapely.LineString(r.coords) for r in poly.interiors]]
        out.append(rings[0] if len(rings) == 1 else shapely.MultiLineString(rings))
    return out


def said(project, p) -> list[str]:
    from .workarea import area_text

    if p is None:
        return []
    if p["geom"] is None:
        return ["⚠ Its outline couldn't be read: make it again"]
    depth = f"{p['depth']:,.2f}" if p["depth"] > 0 else "all the way down"
    return [f"Cuts at {p['elevation']:,.2f}, seen {depth} below; {area_text(project, p['geom'])}"]
