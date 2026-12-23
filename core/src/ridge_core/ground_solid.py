"""The ground as a solid (0.33, Fen 261206: "We're trying to create the illusion that its always solid ... They
should never be open to any side"): the terrain shown is its top; walls stand on every edge of what is shown (the
terrain's own edge, or a section's cut and its other sides) showing the soil as it is there, horizon by horizon as
the edge passes from one soil to the next; an underside closes it where what is known ends. With Soils off, the
same solid in plain earth to a set depth.

One outline, one soil model: the walls are built along the outline's points and the underside is triangulated with
those same points as its edge (PythonCDT, constrained), so walls and underside meet exactly, and nothing is left
standing inside (the walls between soil areas and the grid-stepped edges of 0.27–0.31 are gone). The layer cake at
each point is soils.skirt's: blended between soil units, fill where the ground was raised, the water table as its
own line.

0.33.3 (Fen 261207: "The only things we have modeled would be what we have data for, so the bottom would just be a
cap"): the underside follows the bottom of what is known (0.33.2's flat base is gone), each of its points kept under
the lowest ground round it (`lowest`, from the very mesh the app draws), so it never comes up through the terrain
between its points: 0.33's "lumps", where the soil was thin (a gravel pit) and the mesh drawn coarser than the
surfaces it was measured on.

0.50 (Fen 261211, on Site A: 255,000 of the ground's 384,000 faces were its underside. "It's just a cap to
make the thing feel solid ... way less detail, orders of magnitude less. It should just fit tightly to the bottom of
the soil sides and generally move across the bottom in a way that's not at risk of intersecting the top half"): the
underside is as coarse as the ground lets it be. Its edge is the walls' feet, point for point (so they meet
exactly); inside, rings of points step in from the walls, each twice as far and twice as sparse as the last, and
beyond them a few points on a wide grid. The one rule that keeps it under the terrain is checked on the triangles
as made: **no point is higher than the lowest ground anywhere in the triangles it is a corner of**. A point sits
at the bottom of what is known where the rule lets it, and lower where it does not (on a slope a wide triangle's
uphill corner must come down). Where that would put a grid point more than CAP_SAG_FT under the bottom of what is
known (and CAP_SAG_RISE more for each foot it is from the walls: nobody reads the middle's depth), points are
added round it at half the spacing and it is tried again, so the cap stays near the soil's bottom by the walls
without being fine everywhere: level ground gets a handful of triangles, a steep bank what it needs. The walls'
feet go down with the underside beside them, which is fine-spaced there, so they stay tight to the soil.

Pure (numpy, shapely, PythonCDT); the app draws the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely

from . import soils
from .util import cdt_edges

EARTH_FT = 3.0  # how deep the plain earth goes with Soils off (Terrain, Advanced)
WALL_EVERY_FT = 1.0  # a wall's points along the edge: as often as this, so its top follows the ground
WALL_MOST_FT = 12.0  # ... and no further apart than this where the ground, the soil and its depths run straight
FOOT_OFF_FT = 1.0  # ... and no longer than leaves its feet within this of the soil's bottom, where shorter helps
THIN_TOL_FT = 0.02  # "straight": within this of the line between the points kept (0.50)
CAP_POINTS = 150  # the underside's wide grid starts with about this many points (0.50; it was 120,000, all kept)
RIM_FT = 4.0  # the first ring of the underside's points this far in from the walls; also its finest spacing
CAP_ROUNDS = 10  # how many times the underside is made finer where it must be
CAP_SAG_FT = 8.0  # the underside's wide points are made finer where they would hang further than this under the soil
CAP_SAG_RISE = 0.05  # ... and this much more for each foot they are from the walls (the middle may hang lower)
BELOW_FT = 0.05  # the soil's bands kept at least this far under the ground (where grading went deeper than the soil)


@dataclass
class Solid:
    """The ground's walls and underside, local coordinates: verts (n, 3), faces [tuple of indices], each face's
    name (a horizon, "Fill", "Earth", "Underside") and colors {name: rgb}; water: the water table along the walls
    [(a (3,), b (3,))]."""

    verts: np.ndarray
    faces: list
    names: list
    colours: dict = field(default_factory=dict)
    water: list = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.faces


def rings(region, every: float) -> list:
    """The outline of a region (shapely polygon or multipolygon, local) as closed rings of points (n, 2), each at
    most `every` apart, turned so a wall built along it (soils.skirt's quads) faces out: the outer edges clockwise,
    the holes' anticlockwise."""
    out = []
    for poly in shapely.get_parts(region):
        if poly.is_empty or poly.geom_type != "Polygon":
            continue
        poly = shapely.geometry.polygon.orient(poly, sign=-1.0)  # (outer edge clockwise, holes anticlockwise)
        for ring in [poly.exterior, *poly.interiors]:
            dense = shapely.segmentize(ring, every)
            c = np.asarray(dense.coords, float)[:, :2]
            if len(c) >= 4:
                out.append(c[:-1])
    return out


def _thin(closed, channels, code, tol: float, most: float, feet=None) -> np.ndarray:
    """Which points of a closed ring (first point repeated last) a wall needs: indices, in order, the first and
    last always. Between two kept points every channel (the ground, the soil's depths) stays within `tol` of the
    straight line between them, `code` (which soil; on a cut or not) does not change, and they are no more than
    `most` apart. feet: (lengths, [how far under the soil a foot would go with panels that long, at each point],
    the most allowed): a panel is no longer than keeps both its ends' feet within that."""
    n = len(closed)
    if n < 4:
        return np.arange(n)
    dist = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(closed, axis=0).T))])
    turn = np.zeros(n, bool)  # the outline's own corners are kept (a wall goes round them)
    v = np.diff(closed, axis=0)
    cross = np.abs(v[:-1, 0] * v[1:, 1] - v[:-1, 1] * v[1:, 0])
    turn[1:-1] = cross > 1e-9 * np.maximum(np.hypot(*v[:-1].T) * np.hypot(*v[1:].T), 1e-30)
    change = np.zeros(n, bool)
    change[1:] |= code[1:] != code[:-1]
    change[:-1] |= code[1:] != code[:-1]
    must = turn | change
    must[0] = must[-1] = True
    chans = [np.asarray(c, float) for c in channels]

    def straight(i, j):
        if j - i < 2:
            return True
        if feet is not None:
            lengths, offs, most_off = feet
            off = offs[min(int(np.searchsorted(lengths, dist[j] - dist[i])), len(offs) - 1)]
            if off[i] > most_off or off[j] > most_off:
                return False
        t = (dist[i + 1 : j] - dist[i]) / max(dist[j] - dist[i], 1e-30)
        for c in chans:
            if np.abs(c[i + 1 : j] - (c[i] + (c[j] - c[i]) * t)).max() > tol:
                return False
        return True

    stops = np.flatnonzero(must)
    out = [0]
    i = 0
    while i < n - 1:
        nxt = int(stops[np.searchsorted(stops, i, side="right")])  # the next point that must be kept
        far = int(min(nxt, np.searchsorted(dist, dist[i] + most, side="right") - 1))
        far = max(far, i + 1)
        j = far
        while j > i + 1 and not straight(i, j):  # (the furthest that is straight: halving back to it)
            j = i + max((j - i) // 2, 1)
        out.append(j)
        i = j
    return np.asarray(out, np.int64)


def stencil_lowest(shown, n: int = 5, fine: float | None = None, most: int = 65):
    """lowest(xy, r) from shown(xy) alone: the least of shown on a stencil over the square of half-width r round
    each point (the apps pass a lower bound from the very mesh they draw instead). n x n points, or with `fine`
    given (0.50: the underside's wide triangles ask about wide squares) as many as put them no more than `fine`
    apart, up to `most` a side."""

    def lowest(xy, r):
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        r = np.broadcast_to(np.asarray(r, float), (len(xy),))
        k = n
        if fine and len(r):
            k = int(min(max(n, np.ceil(2.0 * float(r.max()) / fine) + 1), most))
        off = np.linspace(-1.0, 1.0, k)
        dx, dy = np.meshgrid(off, off)
        out = np.full(len(xy), np.inf)
        for a in range(0, len(xy), 4096):  # (in pieces: a wide stencil over many points is a lot at once)
            q, rr = xy[a : a + 4096], r[a : a + 4096]
            pts = (q[:, None, :] + np.stack([dx.ravel(), dy.ravel()], 1)[None, :, :] * rr[:, None, None]).reshape(
                -1, 2
            )
            z = np.asarray(shown(pts), float).reshape(len(q), -1)
            out[a : a + 4096] = np.min(np.where(np.isfinite(z), z, np.inf), axis=1)
        return out

    return lowest


def build(project, region, surveyed, shown, g=None, earth: float | None = None, every: float | None = None,
          cap_points: int = CAP_POINTS, lowest=None, exact=None) -> Solid:  # fmt: skip
    """The solid of the ground inside `region`: surveyed(xy) and shown(xy) -> z are the ground as surveyed and as
    shown (graded); g: the soils (soils.ground), or None (Soils off: plain earth `earth` deep). lowest(xy, r) -> z:
    no point of the ground drawn within r (a square) of each point is lower (the underside is kept under it, so
    it never comes up through the terrain between its own points); by default from shown on a stencil. exact(xy) ->
    bool: points whose top is the ground itself, never lowered (a section's cut: the soil meets the terrain's cut
    line there exactly)."""
    if g:  # (0.69.0: where the survey has a gap at its edge, the nearest soil carried across, not nothing)
        was = getattr(g, "extrapolate", False)
        g.extrapolate = True
        try:
            return _build(project, region, surveyed, shown, g, earth, every, cap_points, lowest, exact)
        finally:
            g.extrapolate = was
    return _build(project, region, surveyed, shown, g, earth, every, cap_points, lowest, exact)


def _build(project, region, surveyed, shown, g, earth, every, cap_points, lowest, exact) -> Solid:
    ft = soils._ft(project)
    every = WALL_EVERY_FT * ft if every is None else float(every)
    earth = EARTH_FT * ft if earth is None else float(earth)
    below = BELOW_FT * ft
    lowest = stencil_lowest(shown, fine=every) if lowest is None else lowest
    verts, faces, names, colours, water = [], [], [], {}, []
    foot_xy, foot_z, edges = [], [], []
    if region is None or region.is_empty:
        return Solid(np.zeros((0, 3)), [], [], {}, [])

    def name_of(label, rgb):
        colours.setdefault(label, tuple(float(c) for c in rgb))
        return label

    earth_name = name_of("Earth", soils.colour(project, "Earth", soils.DEEP_RGB))
    rings_made = []  # (0.50) each ring's walls, kept until the underside has settled their feet
    for ring in rings(region, every):
        closed = np.vstack([ring, ring[:1]])
        zn = np.asarray(shown(closed), float)
        zs = np.asarray(surveyed(closed), float) if g else zn.copy()
        ok = np.isfinite(zn)
        if not ok.all():  # (a point off the ground: its neighbours' height)
            if not ok.any():
                continue
            idx = np.arange(len(zn))
            zn[~ok] = np.interp(idx[~ok], idx[ok], zn[ok])
        zs = np.where(np.isfinite(zs), zs, zn)
        # each top no higher than the ground halfway to the points either side, so where the ground dips between
        # them the wall stays under it (0.34, Fen 261207: the far wall "shows through the top of the terrain")
        mid = np.asarray(shown((closed[:-1] + closed[1:]) / 2.0), float)
        mid = np.where(np.isfinite(mid), mid, np.inf)
        was = zn.copy()
        zn[:-1] = np.minimum(zn[:-1], mid)
        zn[1:] = np.minimum(zn[1:], mid)
        zn[0] = zn[-1] = min(zn[0], zn[-1])  # (the ring's first point is its last)
        if exact is not None:  # (on a section's cut: the ground's own height, as the terrain's cut line has it)
            keep = np.asarray(exact(closed), bool)
            zn[keep] = was[keep]
        zs = zs + (zn - was)  # (the surveyed ground moved with it: what grading did is the same)
        # 0.50: only the points the wall needs (_thin). Along a straight edge of coarse terrain the ground, the
        # soil's depths and the soil itself run straight for many feet, and one panel does for what was dozens.
        tol = THIN_TOL_FT * ft
        chans = [zn, zs]
        code = np.zeros(len(closed), np.int64)
        if g:
            code = np.asarray(g.at(closed), np.int64)
            for what in ("end", "water", "rock"):
                d = np.asarray(g.depths(closed, what), float)
                chans.append(np.where(np.isfinite(d), d, -1.0e6))
        if exact is not None:
            code = code * 2 + keep.astype(np.int64)  # (where the edge turns onto or off a section's cut)
        # ... and no longer than leaves its feet near the soil: a foot is no higher than the lowest ground in the
        # underside's triangles it is a corner of, which reach as far as its panels do; where the ground falls
        # away, long panels would put the feet well under the soil, so they are kept short there
        if g:
            d_end = np.asarray(g.depths(closed, "end"), float)
            known = zs - np.where(np.isfinite(d_end), np.maximum(d_end, 0.0), soils.THIN_FT * ft)
        else:
            known = zn - earth
        reaches, offs = [], []
        length = every
        while length < WALL_MOST_FT * ft * 1.999:
            length = min(length, WALL_MOST_FT * ft)
            lw = np.asarray(lowest(closed, length), float)
            reaches.append(length)
            offs.append(np.where(np.isfinite(lw), known - (lw - below), 0.0))
            if length >= WALL_MOST_FT * ft:
                break
            length *= 2.0
        kept = _thin(closed, chans, code, tol, WALL_MOST_FT * ft, (np.asarray(reaches), offs, FOOT_OFF_FT * ft))
        if len(kept) < len(closed):
            on_cut = keep[kept] if exact is not None else np.zeros(len(kept), bool)
            closed, zn, zs = closed[kept], zn[kept], zs[kept]
            zn = np.where(on_cut, zn, zn - tol)  # (straight between its points now: under the ground between them)
            zs = np.where(on_cut, zs, zs - tol)
            zn[0] = zn[-1] = min(zn[0], zn[-1])
            zs[0] = zs[-1] = min(zs[0], zs[-1])
            ring = closed[:-1]
        steps: dict = {}
        if g:  # the soil's bands
            cake = soils.skirt(project, g, closed, zs, zn)
            water += cake["water"]
            bottom = np.minimum(np.asarray(cake["bottom"], float), zn - below)
            at = {tuple(np.round(q, 7)): k for k, q in reversed(list(enumerate(closed)))}  # (first point: index 0)
            for quad, rgb, label in cake["quads"]:
                k = at.get(tuple(np.round(quad[0, :2], 7)))
                if k is not None:
                    steps.setdefault(k, []).append([np.array(quad, float), name_of(label, rgb)])
            # where grading went deeper than what is known: plain earth from the ground (a step with one end cut
            # deeper than what is known is plain earth whole: soil panels and earth there would overlap without
            # sharing their edges)
            deep = np.asarray(cake["bottom"], float) > zn - below
            for k in np.flatnonzero(deep[:-1] | deep[1:]):
                steps.pop(int(k), None)
            for k, quads in steps.items():
                # each step's lowest panel reaches exactly the bottom (at a step from one soil to the next
                # soils.skirt keeps the first soil's depths for the step: without this a sliver would stay open)
                for q, _label in quads:  # (no band below the bottom at either end: a deeper soil's step)
                    q[[0, 3], 2] = np.maximum(q[[0, 3], 2], bottom[k])
                    q[[1, 2], 2] = np.maximum(q[[1, 2], 2], bottom[k + 1])
                lowq = min(quads, key=lambda qn: qn[0][2, 2] + qn[0][3, 2])
                lowq[0][3, 2], lowq[0][2, 2] = bottom[k], bottom[k + 1]
            # the foot: the bottom of what is known, and never above the lowest ground near (so the underside
            # it edges stays under the terrain). 0.50: the underside settles it (_underside), moving it down only
            # where the underside beside it had to go down (never seen from the side below the wall: 0.34).
            foot = bottom.copy()
        else:
            bottom = zn.copy()
            # 0.35 (Fen 261207, Soils off: "I turned soils off and got this jagged bottom"): the earth's own
            # depth under the ground at each point (smooth); the lowest ground near only where it is lower still
            foot = zn - earth
        start = len(foot_xy)
        foot_xy += ring.tolist()
        foot_z += foot[:-1].tolist()
        n = len(ring)
        edges += [(start + i, start + (i + 1) % n) for i in range(n)]
        rings_made.append((closed, zn, bottom, steps, start, n))
    if not rings_made:
        return Solid(np.zeros((0, 3)), [], [], {}, [])
    cap = _underside(project, region, np.asarray(foot_xy, float), np.asarray(foot_z, float), edges, surveyed,
                     shown, lowest, g, earth, below, cap_points)  # fmt: skip
    feet = np.asarray(foot_z, float) if cap is None else cap[2]
    for closed, zn, bottom, steps, start, n in rings_made:
        foot = np.concatenate([feet[start : start + n], feet[start : start + 1]])
        for k in range(len(closed) - 1):
            for q, label in steps.get(k, []):
                n0 = len(verts)
                verts += q.tolist()
                faces.append((n0, n0 + 1, n0 + 2, n0 + 3))
                names.append(label)
            top0, top1 = (bottom[k], bottom[k + 1]) if k in steps else (zn[k], zn[k + 1])
            if top0 - foot[k] > 1e-9 or top1 - foot[k + 1] > 1e-9:  # under the bands (or no band): plain earth
                n0 = len(verts)
                verts += [[*closed[k], top0], [*closed[k + 1], top1], [*closed[k + 1], foot[k + 1]],
                          [*closed[k], foot[k]]]  # fmt: skip
                faces.append((n0, n0 + 1, n0 + 2, n0 + 3))
                names.append(earth_name)
    if not faces:
        return Solid(np.zeros((0, 3)), [], [], {}, [])
    if cap is not None:
        pts, tris, _feet = cap
        n0 = len(verts)
        verts += pts.tolist()
        faces += [(n0 + int(a), n0 + int(c), n0 + int(b)) for a, b, c in tris]  # (turned: facing down)
        label = name_of("Underside", soils.DEEP_RGB if g else soils.colour(project, "Earth", soils.DEEP_RGB))
        names += [label] * len(tris)
    return Solid(np.asarray(verts, float), faces, names, colours, water)


def _known_bottom(project, g, xy, surveyed, shown, earth):
    """(the bottom of what is known under each point, the ground shown there): the soil's own depth under the
    ground as surveyed, or `earth` under the ground shown with Soils off. NaN where the ground is not shown."""
    zn = np.asarray(shown(xy), float)
    if not g:
        return zn - earth, zn
    zs = np.asarray(surveyed(xy), float)
    zs = np.where(np.isfinite(zs), zs, zn)
    return zs - soils.bottom_depth(project, g, xy), zn


def _lowest_within(lowest, xy, reach, unit):
    """lowest(xy, r) asked for each point's own reach: the points taken in groups of like reach (each group asked
    with its largest, so no point is given too high a floor), since an app's `lowest` takes one reach a call."""
    out = np.full(len(xy), np.nan)
    if not len(xy):
        return out
    group = np.ceil(np.log2(np.maximum(reach, 1e-9) / unit)).astype(int)
    for k in np.unique(group):
        sel = group == k
        out[sel] = np.asarray(lowest(xy[sel], float(reach[sel].max())), float)
    return out


def _triangulate(xy, edges):
    """(points (m, 2), triangles (t, 3)) of the points inside their constraint edges (PythonCDT); the first len(xy)
    points are xy's own (any after them are where two edges crossed). None when there is nothing to make."""
    import pythoncdt as cdt

    t = cdt.Triangulation(cdt.VertexInsertionOrder.AS_PROVIDED, cdt.IntersectingConstraintEdges.TRY_RESOLVE, 0.0)
    t.insert_vertices(np.ascontiguousarray(xy, float))
    t.insert_edges(cdt_edges(edges))  # (0.105.32: the type Windows takes too)
    t.erase_outer_triangles_and_holes()
    v = t.vertices_array()
    tris = t.triangles_array()["vertices"].astype(np.int64)
    if not len(tris):
        return None
    return np.column_stack([v["x"], v["y"]]), tris


def _reach(pts, tris):
    """How far each point's triangles go from it: the longest of the edges it is an end of (a square of this
    half-width round it holds every triangle it is a corner of)."""
    out = np.zeros(len(pts))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        d = np.hypot(*(pts[tris[:, a]] - pts[tris[:, b]]).T)
        np.maximum.at(out, tris[:, a], d)
        np.maximum.at(out, tris[:, b], d)
    return out


CAP_GRID_FT = 15.0  # (0.69.0) the underside's grid inside, this far apart at least
CAP_NEAR_FT = 1.0  # ... where the ground comes nearer than this to it (grading cut deeper than the soil) ...
CAP_PROBE_FT = 1.5  # (0.88.0) the underside is held under the ground at points this far apart in each triangle
CAP_PROBE_UNDER_FT = (
    1.5  # ... and this far under it there (ground steeper than 2:1 between two of them is still over it)
)
CAP_PROBE_MOST = 32  # ... at most this many along a side (a very wide triangle: 561 points)
CAP_PROBE_ROUNDS = 12
CAP_CLEAR_FT = 10.0  # ... it goes this far under that ground there (Fen 261215: "more like 10 by default")


def _underside(project, region, foot_xy, foot_z, edges, surveyed, shown, lowest, g, earth, below, most):
    """(points (n, 3), triangles, the walls' feet (len(foot_xy),)) closing the ground underneath (0.69.0, Fen 261215:
    "take the perimeter soil depths from the edge, drop and remesh (making it vastly simpler and lighter) ... and then
    warp it to match all the soil lower edges ... It would just be a simple offset and simplified mesh"). Its edge is
    the walls' feet, point for point; a ring of points RIM_FT in from them, and a plain grid CAP_GRID_FT apart
    inside; each at the bottom of what is known there, smoothed (the mean of it round each point: the soils' steps
    and the survey's noise not drawn), so it is light and never steps. Where the ground comes nearer to it than
    CAP_NEAR_FT (grading cut deeper than the soil) it goes CAP_CLEAR_FT under that ground there instead, and it is
    worked out again with the ground each time it is drawn. `most` is kept for callers (the grid's count is its
    spacing's)."""
    ft = soils._ft(project)
    r0 = RIM_FT * ft
    # the grid: CAP_GRID_FT apart, wider over a large ground so it has about `most` points (Site A' whole site,
    # 19 million sq ft: a 15 ft grid was 83,000 points)
    grid = max(CAP_GRID_FT * ft, float(np.sqrt(max(region.area, 1e-9) / max(int(most), 1))))
    near, clear = CAP_NEAR_FT * ft, CAP_CLEAR_FT * ft
    foot_xy = np.asarray(foot_xy, float)
    foot_z = np.asarray(foot_z, float)
    extra = []
    o, last = r0, 0.0
    while o < 0.75 * grid or not last:  # rings in from the walls, each twice as far and as sparse, up to the grid
        inside = region.buffer(-o)
        if inside.is_empty:
            break
        for poly in shapely.get_parts(inside):
            if poly.is_empty or poly.geom_type != "Polygon":
                continue
            for ring in [poly.exterior, *poly.interiors]:
                extra.append(np.asarray(shapely.segmentize(ring, o).coords, float)[:-1, :2])
        last, o = o, o * 2.0
    core = region.buffer(-(last + grid / 2.0))
    if not core.is_empty:  # the grid inside
        x0, y0, x1, y1 = core.bounds
        gx, gy = np.meshgrid(np.arange(x0 + grid / 2, x1, grid), np.arange(y0 + grid / 2, y1, grid))
        c = np.column_stack([gx.ravel(), gy.ravel()])
        if len(c):
            extra.append(c[shapely.contains_xy(core, c[:, 0], c[:, 1])])
    pts_in = np.vstack([e for e in extra if len(e)]) if any(len(e) for e in extra) else np.zeros((0, 2))
    xy = np.vstack([foot_xy, pts_in]) if len(pts_in) else foot_xy
    _u, first, inv = np.unique(np.round(xy, 7), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    ee = np.asarray(edges, np.int64).reshape(-1, 2)
    ee = inv[ee] if len(ee) else ee
    e = ee[ee[:, 0] != ee[:, 1]].astype(np.uint32) if len(ee) else np.zeros((0, 2), np.uint32)
    if len(first) < 3 or not len(e):
        return None
    made = _triangulate(xy[first], e)
    if made is None:
        return None
    pts, tris = made
    n_rim = len(foot_xy)
    rim_at = inv[:n_rim]
    is_rim = np.zeros(len(pts), bool)
    is_rim[np.unique(rim_at)] = True
    inner = np.flatnonzero(~is_rim)
    z = np.full(len(pts), np.nan)
    if len(inner):
        q = pts[inner]
        # the bottom of what is known, smoothed: its mean at the point and round it, CAP_GRID_FT/2 away
        h = CAP_GRID_FT * ft / 2.0
        offsets = [(0.0, 0.0), (h, 0.0), (-h, 0.0), (0.0, h), (0.0, -h)]
        stack = []
        for dx, dy in offsets:
            kb, _zn = _known_bottom(project, g, q + np.array([dx, dy]), surveyed, shown, earth)
            stack.append(kb)
        known = np.nanmean(np.vstack(stack), axis=0) if len(stack) else np.full(len(q), np.nan)
        zn_q = np.asarray(shown(q), float)
        zq = known.copy()
        # where the ground itself came down to within CAP_NEAR_FT of the soil's bottom (grading cut through it)
        cut = np.isfinite(zn_q) & np.isfinite(zq) & (zn_q - zq < near)
        zq = np.where(cut, zn_q - clear, zq)

        bad = ~np.isfinite(zq)
        if bad.any():
            zn = np.asarray(shown(q[bad]), float)
            zq[bad] = np.where(np.isfinite(zn), zn - earth, np.nanmin(foot_z) if np.isfinite(foot_z).any() else 0.0)
        z[inner] = zq
    # the walls' feet: as given (the bottom of what is known at the wall), and where data is missing there, the
    # nearest feet's carried along the wall (Fen 261215: "it should extrapolate a rim between the two neighboring
    # datasets rather than nothing"); never higher than the underside beside them less a hair
    feet = foot_z.copy()
    if not np.isfinite(feet).all() and np.isfinite(feet).any():
        idx = np.arange(len(feet))
        ok = np.isfinite(feet)
        feet[~ok] = np.interp(idx[~ok], idx[ok], feet[ok])
    feet = np.where(np.isfinite(feet), feet, 0.0)
    foot_at = np.full(len(pts), np.inf)
    np.minimum.at(foot_at, rim_at, feet)
    rim_idx = np.unique(rim_at)
    z[rim_idx] = foot_at[rim_idx]
    # a foot next to an inner point that had to go deep (grading cut near the wall) goes down with it
    drop = np.full(len(pts), np.inf)
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for u, v in ((tris[:, a], tris[:, b]), (tris[:, b], tris[:, a])):
            sel = is_rim[u] & ~is_rim[v]
            np.minimum.at(drop, u[sel], z[v[sel]] + below)
    low_rim = np.asarray(lowest(pts[rim_idx], r0), float)
    z[rim_idx] = np.minimum(z[rim_idx], np.where(np.isfinite(low_rim), low_rim - below, np.inf))
    deep = np.isfinite(drop[rim_idx]) & (drop[rim_idx] < z[rim_idx] - clear / 2.0)
    z[rim_idx] = np.where(deep, drop[rim_idx], z[rim_idx])
    missing = ~np.isfinite(z)
    if missing.any():
        z[missing] = np.nanmin(z) if np.isfinite(z).any() else 0.0
    # never up through the ground between its points. 0.88.0 (Fen 261217: "the bottom cap terrain comes through the
    # terrain in places ... where the terrain is steep"): held under the ground at points CAP_PROBE_FT apart all
    # over each triangle (until now at four: its middle and its sides' middles, and a steep bank or a gully between
    # those came up through it); where one would come nearer the ground than CAP_PROBE_UNDER_FT, its corners go down
    # by as much, until none does (a corner moved moves its other triangles: a few times)
    probe_ft, under = CAP_PROBE_FT * ft, max(CAP_PROBE_UNDER_FT * ft, below)
    c2 = pts[tris]
    longest = np.maximum.reduce([np.hypot(*(c2[:, i] - c2[:, (i + 1) % 3]).T) for i in range(3)])
    weights = {}

    def lattice(n):
        if n not in weights:
            ij = [(i, j) for i in range(n + 1) for j in range(n + 1 - i)]
            weights[n] = np.array([[i / n, j / n, (n - i - j) / n] for i, j in ij])
        return weights[n]

    level = np.clip(np.ceil(longest / probe_ft).astype(int), 2, CAP_PROBE_MOST)
    active = np.ones(len(tris), bool)  # (after the first time, only the triangles a moved corner belongs to)
    for _round in range(CAP_PROBE_ROUNDS):
        corners = np.column_stack([pts, z])[tris]  # (t, 3, 3)
        over = np.zeros(len(tris))
        for n in np.unique(level[active]):
            w, which = lattice(int(n)), np.flatnonzero(active & (level == n))
            probe = np.einsum("kj,tjc->tkc", w, corners[which]).reshape(-1, 3)
            zn_p = np.asarray(shown(probe[:, :2]), float)
            o = np.where(np.isfinite(zn_p), probe[:, 2] - (zn_p - under), 0.0).reshape(len(which), len(w))
            over[which] = o.max(axis=1)
        if not (over > 1e-6).any():
            break
        down = np.zeros(len(pts))
        for k in range(3):
            np.maximum.at(down, tris[:, k], np.maximum(over, 0.0))
        down[is_rim] = np.minimum(down[is_rim], np.maximum(over.max(), 0.0))
        z = z - down
        active = (down[tris] > 0).any(axis=1)
    return np.column_stack([pts, z]), tris, z[rim_at]


def edges_open(solid: Solid, tol: float = 1e-6, report: list | None = None) -> int:
    """How many edges of the solid's faces lie open (the tests' check that walls and underside meet): an edge that
    only one face has, leaving out the walls' tops (the terrain is the top) and upright edges (where two wall
    steps meet, each side's panels may split the height differently; each side reaching from the top to the same
    foot is checked by `upright_gaps`). 0.60.0: every edge at once (an edge at a time, 5.3 s of each update of
    Site A' view, where the view is checked after every update)."""
    verts = np.asarray(solid.verts, float)
    if not len(solid.faces):
        return 0
    key = np.round(verts / max(tol, 1e-12)).astype(np.int64)
    _, vid = np.unique(key, axis=0, return_inverse=True)
    vid = vid.ravel()
    sizes = np.fromiter((len(f) for f in solid.faces), np.int64, len(solid.faces))
    flat = np.fromiter((i for f in solid.faces for i in f), np.int64, int(sizes.sum()))
    start = np.concatenate([[0], np.cumsum(sizes)[:-1]])
    nxt = np.arange(len(flat)) + 1
    last = start + sizes - 1
    nxt[last] = start  # (each face's last point back to its first)
    i_, j_ = flat, flat[nxt]
    a, b = vid[i_], vid[j_]
    upright = np.isclose(verts[i_, :2], verts[j_, :2], atol=tol).all(axis=1)  # (as np.allclose did, edge by edge)
    ok = (a != b) & ~upright
    lo, hi_ = np.minimum(a, b)[ok], np.maximum(a, b)[ok]
    pairs, counts = np.unique(np.column_stack([lo, hi_]), axis=0, return_counts=True)
    # the walls' tops: a wall edge whose both ends are the highest of the wall at their point
    names = np.asarray(solid.names, object)
    wall = names != "Underside"
    in_wall = np.repeat(wall, sizes)
    xykey = np.round(verts[:, :2] / tol).astype(np.int64)
    ukeys, kid = np.unique(xykey, axis=0, return_inverse=True)
    kid = kid.ravel()
    top = np.full(len(ukeys), -np.inf)
    w = flat[in_wall]
    np.maximum.at(top, kid[w], verts[w, 2])
    quads = np.flatnonzero(wall & (sizes == 4))
    qa, qb = flat[start[quads]], flat[start[quads] + 1]
    is_top = (np.abs(verts[qa, 2] - top[kid[qa]]) < 1e-6) & (np.abs(verts[qb, 2] - top[kid[qb]]) < 1e-6)
    tops = np.column_stack([np.minimum(vid[qa], vid[qb]), np.maximum(vid[qa], vid[qb])])[is_top]
    once = pairs[counts == 1]
    if len(tops) and len(once):
        top_set = {(int(x), int(y)) for x, y in tops}
        once = np.array([e for e in once if (int(e[0]), int(e[1])) not in top_set], np.int64).reshape(-1, 2)
    if report is not None and len(once):
        first = np.full(int(vid.max()) + 1, -1, np.int64)
        first[vid[::-1]] = np.arange(len(vid))[::-1]
        report += [(verts[first[x]], verts[first[y]]) for x, y in once]
    return int(len(once))


def upright_gaps(solid: Solid, tol: float = 1e-6, report: list | None = None) -> int:
    """Where two wall steps meet: points at which the panels on one side don't reach from the same top to the
    same foot as on the other (0: no slit open between them)."""
    left, right = {}, {}
    for f, name in zip(solid.faces, solid.names, strict=True):
        if name == "Underside" or len(f) != 4:
            continue
        q = solid.verts[list(f)]
        for side, (t, bt) in ((right, (0, 3)), (left, (1, 2))):  # (the step's start, and its end)
            k = tuple(np.round(q[t, :2] / tol).astype(np.int64))
            lo, hi = side.get(k, (np.inf, -np.inf))
            side[k] = (min(lo, q[bt, 2]), max(hi, q[t, 2]))
    bad = [k for k in left.keys() & right.keys()
           if abs(left[k][0] - right[k][0]) > 1e-6 or abs(left[k][1] - right[k][1]) > 1e-6]  # fmt: skip
    if report is not None:
        report += [(np.array(k) * tol, left[k], right[k]) for k in bad]
    return len(bad)
