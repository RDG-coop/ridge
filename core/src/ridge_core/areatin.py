"""Spot elevations and break lines inside an Area (0.59.0, Fen 261213: "TIN inside an Area"), and on a design's sides
(0.80.0, Fen 261216: "TIN Outside Area", and for Alignments "TIN On Sides").

An Area's base is a plane (or its outline's own heights); inside it, spots and break lines shape it further, as a TIN
of offsets: zero all round its outline, each spot's and each break's point at its own offset, the rest in between
(break lines kept as edges, as a TIN operation's). By default an input's height is RELATIVE: how far above (or below)
the Area's base it is, so moving the Area or changing its slope carries it along. One whose Relative is off is at its
own height (true elevation, kept local), the offset worked out from the base under it.

The inputs are a TIN's (tin.py: IfcAnnotation, Ridge_TinInput) joined to the Area by its `Inner` key (Ridge_Area),
which a copy of the Area in a design state keeps, so its inputs follow it. What the apps show and what they write is
the TRUE height (`shown_z`, `stored_z`): only the IFC holds the offset.

**On its sides** (an Area's outside, an Alignment's sides: between its base edge and its daylight line), spots and
break lines shape the side slopes the same way: a TIN of offsets, zero along the base edge and along the daylight
line, so the limit of grading stays where the slopes put it (`SideOffsets`, applied in the graded tiles by
`rails.exact_tile`). Relative there means above the side slope as graded without them. They carry the design's
`Outer` key (on Ridge_Area or Ridge_Linear).
"""

from __future__ import annotations

import numpy as np

from . import kinds, states, tin
from .pset_cache import cached_pset

RELATIVE = "Relative"  # on Ridge_TinInput: its z is above the Area's base (True, the default for an Area's)
INNER = "Inner"  # on Ridge_Area: the key its inputs carry
OUTER = "Outer"  # (0.80.0) on Ridge_Area or Ridge_Linear: the key its inputs on its sides carry
INSIDE, SIDES = "inside", "sides"


def _pset(op) -> str:
    from . import grading

    return grading.PSETS.get(grading.kind_of(op) or grading.AREA, "Ridge_Area")


def _key_name(where) -> str:
    return OUTER if where == SIDES else INNER


def key_of(op, where=INSIDE) -> str:
    """The key the design's inputs there carry ("" none yet)."""
    return str((cached_pset(op, _pset(op)) or {}).get(_key_name(where)) or "")


def is_design(op) -> bool:
    """An Area or an Alignment (not a wall): a design that can have spots and break lines on its sides."""
    from . import grading, wallop

    return op is not None and grading.kind_of(op) in (grading.AREA, grading.LINEAR) and not wallop.is_wall(op)


EDGE_SPACING_FT = 2.0  # (until 0.72.0: the outline and breaks cut this often; now their own points only)


def is_area(op) -> bool:
    from . import grading

    return op is not None and grading.kind_of(op) == grading.AREA


def owner_of(project, el):
    """(the design an input belongs to, "inside" or "sides"), or (None, None): a TIN's input, or the design gone."""
    from . import grading

    key = (cached_pset(el, "Ridge_TinInput") or {}).get("Inputs")
    if not key:
        return None, None
    for a in project.model.by_type("IfcAnnotation"):
        ps = cached_pset(a, grading.PSETS[grading.AREA]) or cached_pset(a, grading.PSETS[grading.LINEAR]) or {}
        if ps.get(INNER) == key:
            return a, INSIDE
        if ps.get(OUTER) == key:
            return a, SIDES
    return None, None


def area_of(project, el):
    """The Area (or, on its sides, the Alignment) an input belongs to, or None (a TIN's input, or it is gone)."""
    return owner_of(project, el)[0]


def place_of(project, el) -> str:
    """Where an input of a design lies: "inside" or "sides" (None: no design's)."""
    return owner_of(project, el)[1]


def ensure_key(project, area, where=INSIDE) -> str:
    """The design's key for its inputs there, given it the first time (inside: its GlobalId; on its sides: its
    GlobalId and ":sides"): its copies keep it."""
    key = key_of(area, where)
    if not key:
        key = area.GlobalId + (":sides" if where == SIDES else "")
        project.set_pset(area, _pset(area), {_key_name(where): key})
    return key


def has_inside(area) -> bool:
    """Whether the Area has spots and break lines inside it, or they were started (its inner key given)."""
    return bool((cached_pset(area, "Ridge_Area") or {}).get(INNER))


def has_sides(op) -> bool:
    """Whether the design has spots and break lines on its sides, or they were started (0.80.0)."""
    return bool(key_of(op, SIDES))


def base_of(project, area, sid):
    """The Area's base before its inside (xy -> z, local): to show many inputs at their heights with one."""
    return _base(project, area, sid)


def relative(el) -> bool:
    return bool((cached_pset(el, "Ridge_TinInput") or {}).get(RELATIVE, False))


def inputs(project, area, sid, where=INSIDE) -> list:
    """The design's spots and breaks there seen in sid (boundaries are not a design's: its outline is)."""
    key = key_of(area, where)
    if not key:
        return []
    return [el for el in tin.input_elements(project, area, sid, key=key) if tin.role(el) in ("spot", "break")]


def _base(project, area, sid, where=INSIDE):
    """What a relative input's height is above (xy -> z, local): inside, the Area's base before its inside (NaN
    outside it); on the sides, the side slopes as graded without what is on them."""
    from . import grading, phases, regrade

    start = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).cell_ground()
    if where == SIDES:
        d = grading.Design(project, area, start, sid=sid)
        return lambda xy: np.asarray(
            d.grade(np.asarray(xy, float).reshape(-1, 2), start(np.asarray(xy, float).reshape(-1, 2))), float
        )
    d = grading.Design(project, area, start, inner=False)
    return lambda xy: np.asarray(d.base_z(np.asarray(xy, float).reshape(-1, 2)), float)


def _points(el) -> np.ndarray:
    return tin.break_points(el) if tin.role(el) == "break" else np.atleast_2d(tin.spot_point(el))


def shown_z(project, el, sid, base=None) -> np.ndarray:
    """An input's points at their true height (local): the offset put on the Area's base under them."""
    pts = _points(el).copy()
    if relative(el):
        area, where = owner_of(project, el)
        if area is not None:
            base = base or _base(project, area, sid, where)
            pts[:, 2] = pts[:, 2] + base(pts[:, :2])
    return pts


def stored_z(project, area, el, pts, sid, base=None, where=INSIDE) -> np.ndarray:
    """Points shown at their true height (local), as the input keeps them: its offset when relative. A new input
    (el None) is relative, at the offset it was drawn at when that is within 10 ft of the base, else at the base
    itself (drawn on the plan); a point with no height (NaN: QGIS's plan) is on the base."""
    pts = np.array(pts, float).reshape(-1, 3)
    if el is not None and not relative(el):
        return pts
    base = base or _base(project, area, sid, where)
    b = base(pts[:, :2])
    dz = pts[:, 2] - np.where(np.isfinite(b), b, pts[:, 2])
    if el is None:
        ft = 0.3048 / project.length_unit.metres
        dz = np.where(np.abs(dz) <= 10.0 * ft, dz, 0.0)  # (drawn far off the base: on the plan, at its height)
    dz = np.where(np.isfinite(dz), dz, 0.0)  # (no height: QGIS's plan, at the base)
    pts[:, 2] = dz
    return pts


def add_spot(project, area, xyz, sid=states.BASE, name="Spot", relative_=True, where=INSIDE):
    """A spot inside the Area (or on a design's sides): xyz's z its offset above the base (relative) or its own
    height (local)."""
    key = ensure_key(project, area, where)
    el = tin.add_spot(project, area, xyz, sid=sid, name=name)
    project.set_pset(el, "Ridge_TinInput", {RELATIVE: bool(relative_), "Inputs": key})
    return el


def add_break(project, area, pts3, sid=states.BASE, name="Break", relative_=True, where=INSIDE):
    """A break line inside the Area (or on a design's sides): its points' z their offsets (relative) or their own
    heights (local)."""
    key = ensure_key(project, area, where)
    el = tin.add_break(project, area, pts3, sid=sid, name=name)
    project.set_pset(el, "Ridge_TinInput", {RELATIVE: bool(relative_), "Inputs": key})
    return el


def set_relative(project, area, el, on: bool, sid=states.BASE) -> None:
    """Relative switched: its points kept where they are (their heights now offsets, or offsets now heights)."""
    if relative(el) == bool(on):
        return
    pts = shown_z(project, el, sid)
    if on:
        project.set_pset(el, "Ridge_TinInput", {RELATIVE: True})
        pts = stored_z(project, area, el, pts, sid, where=place_of(project, el) or INSIDE)
    else:
        project.set_pset(el, "Ridge_TinInput", {RELATIVE: False})
    (tin.set_break if tin.role(el) == "break" else tin.set_spot)(
        project, el, pts if tin.role(el) == "break" else pts[0]
    )


def above(project, el, sid, base=None):
    """An input's height above the Area: a number (the same at every point), or "varies"; None for none."""
    pts = _points(el)
    if not len(pts) or not np.isfinite(pts).all():
        return None
    if relative(el):
        dz = pts[:, 2]
    else:
        area, where = owner_of(project, el)
        if area is None:
            return None
        dz = pts[:, 2] - (base or _base(project, area, sid, where))(pts[:, :2])
    return round(float(dz[0]), 3) if np.ptp(dz) < 1e-3 else tin.VARIES


def apply_edit(project, area, el, role, pts, sid, name=None, typed=None, where=None):
    """An input added (el None) or changed in an app, as both apps write it: pts its points as shown (true local
    heights; NaN where it has none), typed a height above the Area typed in for all its points (or None). In a design
    state its Base copy is kept (copy-on-write). Returns the element now holding it."""
    pts = np.array(pts, float).reshape(-1, 3)
    rel = True if el is None else relative(el)
    where = where or (place_of(project, el) if el is not None else None) or INSIDE
    base = _base(project, area, sid, where)
    if typed is not None:
        dz = np.full(len(pts), float(typed))
        pts[:, 2] = dz if rel else base(pts[:, :2]) + dz
    else:
        pts = stored_z(project, area, el, pts, sid, base, where)
    if role == "break" and len(tin.distinct_points(pts)) < 2:
        role = "spot"  # (one point drawn in Breaks: a spot, as a TIN's)
    add = add_break if role == "break" else add_spot
    geom = pts if role == "break" else pts[0]
    if el is None:
        return add(project, area, geom, sid=sid, name=name or role.title(), relative_=True, where=where)
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        (tin.set_break if tin.role(el) == "break" else tin.set_spot)(project, el, geom)
        return el
    states.set_override(project, el, sid, vis=False)
    return add(project, area, geom, sid=sid, name=el.Name, relative_=rel, where=where)


def signature(project, area, sid, where=INSIDE) -> list:
    """What the inside (or the sides) depend on: each input's points and whether it is relative."""
    out = []
    for el in sorted(inputs(project, area, sid, where), key=lambda e: e.GlobalId):
        out.append([tin.role(el), relative(el), np.round(_points(el), 4).tolist()])
    return out


class Offsets:
    """The inside's offsets: xy -> how far the base is raised (0 on the outline and outside it)."""

    def __init__(self, project, area, sid, outline, base_fn):
        from .background import MeshHeights

        els = inputs(project, area, sid)
        self.empty = not els
        self.lines, self.spots = [], np.zeros((0, 2))  # (kept in the graded mesh: rails.exact_tile)
        self.edges = np.zeros((0, 2, 2))  # (0.67.0) every edge of its own triangles: breaklines of the mesh too
        if self.empty:
            return
        ring = np.asarray(outline, float)[:, :2]
        if not np.allclose(ring[0], ring[-1]):
            ring = np.vstack([ring, ring[:1]])
        # 0.72.0 (Fen 261215, the court's 1,240 triangles): the outline's own corners only, as Civil 3D triangulates
        # the points it is given; cut into 2 ft pieces (until 0.71), every piece fanned to each spot: thin triangles,
        # each its own slope (a seam at every one of them on paving, contours stepping across them)
        edge = np.column_stack([ring, np.zeros(len(ring))])[:-1]
        pts = [edge]
        edges = []
        n = len(edge)
        edges += [(i, (i + 1) % n) for i in range(n)]  # (the outline kept as edges: nothing outside it)
        k = n
        for el in els:
            p = _points(el).copy()
            if not np.isfinite(p).all():
                continue
            if not relative(el):
                b = base_fn(p[:, :2])
                p[:, 2] = p[:, 2] - np.where(np.isfinite(b), b, p[:, 2])
            if tin.role(el) == "break":
                self.lines.append(p[:, :2].copy())
                edges += [(k + i, k + i + 1) for i in range(len(p) - 1)]
            if tin.role(el) == "spot":
                self.spots = np.vstack([self.spots, p[:, :2]])
            pts.append(p)
            k += len(p)
        P = np.vstack(pts)
        report: dict = {}
        Q, tris, _e, _f = tin._triangulate(P, np.asarray(edges, np.int64), report)
        inside = _inside(Q, tris, ring)
        if not inside.any():
            raise kinds.OperationError("The spots and break lines inside the Area are not inside its outline")
        self.mesh = MeshHeights(Q, tris[inside])
        # (0.67.0, Fen 261215, the court's contours: the graded mesh had the spots and break lines but not these
        # triangles' other edges, so it cut across them, 0.8 ft off by the break line)
        t = tris[inside]
        e = np.unique(np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
        self.edges = np.stack([Q[e[:, 0], :2], Q[e[:, 1], :2]], axis=1)
        self._q, self._t = np.asarray(Q, float), np.asarray(t, np.int64)

    def creases(self, min_change: float = 0.002) -> np.ndarray:
        """(0.72.0) the edges of its own triangles where the slope changes (the two triangles either side differ in
        grade by more than min_change, rise over run): where paving on the Area shows a seam. (n, 2, 2) in plan."""
        if self.empty or not len(getattr(self, "_t", ())):
            return np.zeros((0, 2, 2))
        q, t = self._q, self._t
        p = q[t]
        a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
        n = np.cross(a, b)
        n = n / np.where(np.abs(n[:, 2:3]) > 1e-12, n[:, 2:3], 1.0)
        grad = -n[:, :2]  # (dz/dx, dz/dy of each triangle's plane)
        owner: dict = {}
        out = []
        for k, tri in enumerate(t):
            for i, j in ((0, 1), (1, 2), (2, 0)):
                key = (min(tri[i], tri[j]), max(tri[i], tri[j]))
                if key in owner:
                    if float(np.hypot(*(grad[k] - grad[owner[key]]))) > min_change:
                        out.append((q[key[0], :2], q[key[1], :2]))
                else:
                    owner[key] = k
        return np.asarray(out, float).reshape(-1, 2, 2)

    def __call__(self, xy) -> np.ndarray:
        if self.empty:
            return np.zeros(len(np.asarray(xy).reshape(-1, 2)))
        z = self.mesh(np.asarray(xy, float).reshape(-1, 2))
        return np.where(np.isfinite(z), z, 0.0)


class SideOffsets:
    """A design's spots and break lines on its sides (0.80.0): xy -> how far its side slopes are raised, zero along
    its base edge and its daylight line (and off its sides). Its lines, spots and triangles' edges are kept in the
    graded tiles (rails.exact_tile), as an Area's inside's are."""

    def __init__(self, project, op, sid, base_ring, top_ring, side_z):
        import shapely

        from .background import MeshHeights

        els = inputs(project, op, sid, SIDES)
        self.empty = True
        self.lines, self.spots = [], np.zeros((0, 2))
        self.edges = np.zeros((0, 2, 2))
        if not els or base_ring is None or top_ring is None or len(top_ring) < 3:
            return
        rings = []
        for r in (base_ring, top_ring):
            r = np.asarray(r, float)[:, :2]
            if np.allclose(r[0], r[-1]):
                r = r[:-1]
            rings.append(r)
        band = shapely.make_valid(shapely.Polygon(rings[1])).difference(shapely.make_valid(shapely.Polygon(rings[0])))
        if band.is_empty:
            return
        pts, edges, k = [], [], 0
        for r in rings:
            n = len(r)
            pts.append(np.column_stack([r, np.zeros(n)]))
            edges += [(k + i, k + (i + 1) % n) for i in range(n)]
            k += n
        for el in els:
            p = _points(el).copy()
            if not np.isfinite(p).all():
                continue
            if not relative(el):
                b = np.asarray(side_z(p[:, :2]), float)
                p[:, 2] = p[:, 2] - np.where(np.isfinite(b), b, p[:, 2])
            on = shapely.contains_xy(band.buffer(-1e-3), p[:, 0], p[:, 1])
            if tin.role(el) == "break":
                for run in _runs(p, on):  # (only its pieces on the sides)
                    edges += [(k + i, k + i + 1) for i in range(len(run) - 1)]
                    pts.append(run)
                    self.lines.append(run[:, :2].copy())
                    k += len(run)
            else:
                q = p[on]
                if len(q):
                    pts.append(q)
                    self.spots = np.vstack([self.spots, q[:, :2]])
                    k += len(q)
        if not len(self.lines) and not len(self.spots):
            return
        P = np.vstack(pts)
        report: dict = {}
        Q, tris, _e, _f = tin._triangulate(P, np.asarray(edges, np.int64), report)
        c = Q[tris][:, :, :2].mean(axis=1)
        t = tris[shapely.contains_xy(band, c[:, 0], c[:, 1])]
        if not len(t):
            return
        self.empty = False
        self.band = band
        self.mesh = MeshHeights(Q, t)
        e = np.unique(np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
        self.edges = np.stack([Q[e[:, 0], :2], Q[e[:, 1], :2]], axis=1)

    def __call__(self, xy) -> np.ndarray:
        xy = np.asarray(xy, float).reshape(-1, 2)
        if self.empty:
            return np.zeros(len(xy))
        z = self.mesh(xy)
        return np.where(np.isfinite(z), z, 0.0)


def _runs(p, on) -> list:
    """The runs of a line's points that lie on the sides, each of two points at least."""
    out, cur = [], []
    for q, ok in zip(p, on, strict=True):
        if ok:
            cur.append(q)
        else:
            if len(cur) >= 2:
                out.append(np.array(cur))
            cur = []
    if len(cur) >= 2:
        out.append(np.array(cur))
    return out


def _inside(Q, tris, ring) -> np.ndarray:
    import shapely

    poly = shapely.Polygon(ring).buffer(1e-6)
    c = Q[tris][:, :, :2].mean(axis=1)
    return shapely.contains_xy(poly, c[:, 0], c[:, 1])
