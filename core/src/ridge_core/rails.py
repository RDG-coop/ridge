"""Rails worked out from a design, and the exact graded surface built on them (0.8.8).

An Area's or an Alignment's grading has three rails (docs/briefs: design-grading-engine): the
**Armature** (the authored line), the **BaseEdge** (where the flat base ends: the edge of the
region the profile's sides start from) and the **TopOfSlope** (where the sides meet the ground,
or stop: at a fixed width, at a target elevation or at a target line). Civil 3D shows these as
feature lines; IFC 4.3 as same-tag points of the cross-sections.

``Rails.of`` finds them quickly from the design (``grading.Design``) and the ground, without
regrading anything, which is what the **rail preview** draws while you edit (RDG request 0.8.8).
``exact_tile`` builds a tile of the graded terrain on them as breaklines (RDG request 0.8.8: "a
sharp perfect representation of the geometry": the base as flat planes, each side as clean faces
between its two rails), instead of re-heighting every DEM grid point (the Grid mesh).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely

from . import armature

TOL = 1e-3  # graded and ground heights closer than this are the same (the side has met the ground)


@dataclass
class Rails:
    """The rails of one Area or Alignment, in local coordinates, each an (n, 3) array of points
    (closed rings repeat no point)."""

    armature: np.ndarray
    closed: bool
    base_edge: np.ndarray  # the region's outline (a ring)
    top_of_slope: np.ndarray  # a ring round the base edge (the footprint's outline)
    footprint: object = None  # shapely Polygon inside the top of slope: what the design changes
    side_end: np.ndarray | None = None  # where a side stops short of the ground (Fixed width, Target
    # elevation): the side's last points, just inside the top of slope (the step between them)
    notes: list = field(default_factory=list)
    creases: list = field(default_factory=list)  # Mitred corners: [(2, 3) segments] base corner → tip
    spokes: list = field(default_factory=list)  # 0.75.0: each base point's way down its side to where it meets the
    # ground ((2, 3) segments, clipped to the footprint): Civil 3D's links, the design surface's ladder
    inner: list = field(default_factory=list)  # 0.10.0: the cross-section's inner points along a Linear
    # (a crown's edges, a swale's bottom and top): [(n, 3) lines], breaklines of the Sharp mesh

    @classmethod
    def of(cls, design, ground, spacing: float = 1.0, settings=None, rough: bool = False,
           cap: float | None = None, refine: int | None = None, corners: str = "round") -> Rails:  # fmt: skip
        """design: grading.Design; ground: z(xy) of the terrain it grades onto; spacing: the
        distance between rail points (the DEM cell); settings: the TopOfSlope rail's own
        LineSettings (fillet radius, resample spacing; 0: none). rough: the quick estimate (one
        or two ground heights per point, no search for where the side meets the ground), the
        sides no longer than cap (RDG request 0.8.8: "Rail Preview Rough").

        The top of slope is the outline of the ground the base and its sides cover (0.9.0: round
        a tight curve the lines cast out from the base edge cross, and a line through their ends
        tangled into stars), so it can't cross itself or the base edge."""
        region = design.region
        if region.geom_type != "Polygon":  # a Linear doubling back on itself: its largest part
            region = max(shapely.get_parts(region), key=lambda g: g.area)
        ring = shapely.orient_polygons(region).exterior if hasattr(shapely, "orient_polygons") else (
            shapely.geometry.polygon.orient(region, 1.0).exterior)  # fmt: skip
        base = armature.resample(np.asarray(ring.coords)[:-1, :2], spacing, True)
        base3 = np.column_stack([base, design.base_z(base)])
        base, normals, k = _fan(base, corners)
        base_z = design.base_z(base)
        tos_xy, end_xy = _march(design, ground, base, base_z, spacing, rough, cap, normals, refine, k)
        inner = region.buffer(STEP, quad_segs=2)
        fil = settings.fillet if settings is not None else 0.0
        res = settings.resample if settings is not None and settings.resample > 0 else spacing
        end3 = None
        if end_xy is not None:  # the side stops short: its end, then a hair beyond it the ground
            end_poly = _smooth(_largest(_swept(base, end_xy).union(inner)), fil).union(inner)
            end_poly = _largest(end_poly)
            exy = _ring_points(end_poly, res)
            g = ground(exy)
            ez = design.grade(exy, np.where(np.isfinite(g), g, np.nanmean(base_z)))
            if corners == "mitred":  # heights as the side has them at its end (a mitre's crease is
                # further from the base than the nearest distance design.grade goes by)
                ge = ground(end_xy)
                d_end = np.linalg.norm(end_xy - base, axis=1) * k
                z_end = design._side(d_end, base, base_z, np.where(np.isfinite(ge), ge, base_z))
                ez = z_end[_nearest(end_xy, exy)]
            end3 = np.column_stack([exy, ez])
            foot = _largest(end_poly.buffer(STEP, quad_segs=2))
        else:
            foot = _largest(_smooth(_largest(_swept(base, tos_xy).union(inner)), fil).union(inner))
        foot = shapely.Polygon(foot.exterior)  # holes filled: graded as the design says, no rail
        txy = _ring_points(foot, res)
        g = ground(txy)
        tos3 = np.column_stack([txy, np.where(np.isfinite(g), g, np.nanmean(base_z))])
        creases = []
        if corners == "mitred":  # each outside corner's crease, a breakline of the Sharp mesh
            tips = end3 if end3 is not None else tos3
            for i in np.nonzero(k < 0.999)[0]:
                j = _nearest(tips[:, :2], (end_xy if end_xy is not None else tos_xy)[i : i + 1])[0]
                creases.append(np.array([[*base[i], base_z[i]], tips[j]]))
        inner = list(getattr(design, "section_lines", lambda _s: {})(spacing).values())  # a crown's edges …
        spokes = []  # (0.75.0) each base point to its own end on the ground (or its side's end)
        tips = end_xy if end_xy is not None else tos_xy
        if tips is not None and len(tips) == len(base):
            gz = ground(tips)
            tz = design.grade(tips, np.where(np.isfinite(gz), gz, base_z))
            for i in range(len(base)):
                if np.hypot(*(tips[i] - base[i])) < 1e-3 or not np.isfinite(tz[i]):
                    continue
                seg = shapely.LineString([base[i], tips[i]]).intersection(foot.buffer(1e-6))
                if seg.geom_type == "LineString" and seg.length > 1e-3:
                    a, b = np.asarray(seg.coords, float)[[0, -1], :2]
                    za = (
                        base_z[i]
                        if np.hypot(*(a - base[i])) < 1e-6
                        else float(design.grade(a[None], a[None, :1][:, 0])[0])
                    )
                    zb = tz[i] if np.hypot(*(b - tips[i])) < 1e-6 else np.nan
                    spokes.append(np.array([[*a, za], [*b, zb]]))
        return cls(design.arm.points, design.kind == "Area", base3, tos3, foot, end3, creases=creases, inner=inner,
                   spokes=spokes)  # fmt: skip

    def lines(self) -> dict:
        """{rail name: [(n, 3) polylines]} for drawing (rings closed by repeating the first point)."""

        def ring(p):
            return np.vstack([p, p[:1]]) if len(p) else p

        arm = ring(self.armature) if self.closed else self.armature
        out = {"Armature": [arm], "BaseEdge": [ring(self.base_edge)], "DaylightLine": [ring(self.top_of_slope)]}
        if self.side_end is not None:
            out["SideEnd"] = [ring(self.side_end)]
        if self.inner:
            out["SectionPoint"] = list(self.inner)
        return out


def _outward_normals(ring_xy: np.ndarray) -> np.ndarray:
    """Unit normals pointing out of a counter-clockwise ring, at each point (the bisector of
    its two segments)."""
    nxt = np.roll(ring_xy, -1, axis=0) - ring_xy
    prv = ring_xy - np.roll(ring_xy, 1, axis=0)
    t = nxt / np.maximum(np.linalg.norm(nxt, axis=1), 1e-12)[:, None] + prv / np.maximum(
        np.linalg.norm(prv, axis=1), 1e-12)[:, None]  # fmt: skip
    t /= np.maximum(np.linalg.norm(t, axis=1), 1e-12)[:, None]
    return np.column_stack([t[:, 1], -t[:, 0]])  # right of the direction of travel: outside a CCW ring


def _fan(ring_xy, corners: str = "round"):
    """Base-edge points, their outward normals and how much of the distance along each normal is
    distance from the base edge. corners "round": a convex corner repeated with normals fanned
    round it (every 10°), so the sides go round it as a cone does (0.9.0). "mitred" (Fen 0.9.0):
    one normal at the corner, along its bisector, so the side's two faces meet in a sharp crease
    (distance from the edge there is the distance along the bisector × cos(half the turn))."""
    if corners == "mitred":
        nxt = np.roll(ring_xy, -1, axis=0) - ring_xy
        prv = ring_xy - np.roll(ring_xy, 1, axis=0)
        turn = (np.arctan2(nxt[:, 1], nxt[:, 0]) - np.arctan2(prv[:, 1], prv[:, 0]) + np.pi) % (2 * np.pi) - np.pi
        k = np.where(turn > 0, np.cos(np.minimum(turn, np.radians(170)) / 2), 1.0)
        return ring_xy, _outward_normals(ring_xy), k
    nxt = np.roll(ring_xy, -1, axis=0) - ring_xy
    prv = ring_xy - np.roll(ring_xy, 1, axis=0)
    a_in = np.arctan2(prv[:, 1], prv[:, 0])
    a_out = np.arctan2(nxt[:, 1], nxt[:, 0])
    turn = (a_out - a_in + np.pi) % (2 * np.pi) - np.pi  # > 0: left turn (convex on a CCW ring)
    xy, nn = [], []
    for i, p in enumerate(ring_xy):
        k = int(np.ceil(turn[i] / armature.ARC_STEP)) if turn[i] > armature.ARC_STEP else 0
        if k == 0:
            xy.append(p)
            nn.append(None)
            continue
        for f in np.linspace(0, 1, k + 1):
            a = a_in[i] + turn[i] * f
            xy.append(p)
            nn.append(np.array([np.sin(a), -np.cos(a)]))
    xy = np.array(xy)
    plain = _outward_normals(xy)
    n = np.array([m if m is not None else plain[i] for i, m in enumerate(nn)])
    return xy, n, np.ones(len(xy))


def _nearest(pts, to) -> np.ndarray:
    """For each point of `to`, the index of the nearest of `pts` (in chunks)."""
    pts, to = np.asarray(pts, float)[:, :2], np.asarray(to, float)[:, :2]
    out = np.empty(len(to), np.int64)
    for a in range(0, len(to), 2000):
        q = to[a : a + 2000]
        out[a : a + 2000] = np.argmin(((q[:, None, :] - pts[None, :, :]) ** 2).sum(axis=2), axis=1)
    return out


def _largest(g):
    """The largest polygon of a geometry (a union can leave slivers apart from the rest)."""
    parts = [p for p in shapely.get_parts(shapely.make_valid(g)) if p.geom_type == "Polygon"]
    if not parts:
        raise ValueError("no area left for the rails")
    return max(parts, key=lambda p: p.area)


def _swept(base_xy, out_xy):
    """The ground covered going straight out from each base-edge point to its point out_xy: two
    triangles per pair of neighboring points, unioned (always valid, however the lines cross)."""
    a, b = base_xy, np.roll(base_xy, -1, axis=0)
    c, d = out_xy, np.roll(out_xy, -1, axis=0)
    tris = np.concatenate([np.stack([a, b, c, a], axis=1), np.stack([b, d, c, b], axis=1)])
    polys = shapely.polygons(tris)
    polys = polys[shapely.area(polys) > 1e-12]
    return shapely.union_all(polys) if len(polys) else shapely.Polygon()


def _smooth(poly, radius):
    """A fillet of the outline (armature.round_corners)."""
    return armature.round_corners(poly, radius)


def _ring_points(poly, spacing):
    """A polygon's outline, counter-clockwise, as points no more than spacing apart (no repeat)."""
    ext = shapely.geometry.polygon.orient(poly, 1.0).exterior
    xy = np.asarray(shapely.simplify(ext, 1e-6).coords)[:-1, :2]
    return armature.resample(xy, spacing, True)


STEP = 0.01  # the gap between a side's last point and the ground beyond it, where a side stops short
# (0.9.0: 0.01, ten times the 0.001 coordinates are stored to, so the two never become one point)
REFINE = 14  # halvings of the coarse step when finding where a side meets the ground
COARSE = 60  # coarse steps out to the farthest the sides can reach


def _met(design, ground, base_xy, base_z, n, d, along=None):
    """Whether the side, d out from each base point (d broadcast to (m, k)), has met the ground."""
    m = len(base_xy)
    d = np.broadcast_to(np.asarray(d, float).reshape(m, -1), (m, np.asarray(d).reshape(m, -1).shape[1]))
    k = d.shape[1]
    pts = (base_xy[:, None, :] + n[:, None, :] * d[:, :, None]).reshape(-1, 2)
    g = ground(pts)
    edge = np.repeat(base_xy, k, axis=0)
    ez = np.repeat(base_z, k)
    dist = d.ravel() if along is None else (d * np.asarray(along, float)[:, None]).ravel()  # from the edge
    z = design._side(dist, edge, ez, np.where(np.isfinite(g), g, ez))
    return ((np.abs(z - g) < TOL) | ~np.isfinite(g)).reshape(m, k)


def _march(design, ground, base_xy, base_z, spacing, rough=False, cap=None, normals=None, refine=None, k=None):
    """Where the sides end, straight out from each base-edge point: (top of slope (m, 2), the
    side's end (m, 2) or None). Where a side runs to the ground, a coarse search out to the
    farthest it can reach, then halving the step where it meets (0.9.0: a few dozen ground
    heights per point, not hundreds); where it stops short (a fixed width, a target elevation),
    its stop. rough: from the height difference at the base edge and slope (RDG request 0.8.8)."""
    base_xy, base_z = np.asarray(base_xy, float), np.asarray(base_z, float)
    n = _outward_normals(base_xy) if normals is None else normals
    k = np.ones(len(base_xy)) if k is None else np.asarray(k, float)
    stop = design.stop_distance(base_xy, base_z)
    if stop is not None:
        stop = np.maximum(np.asarray(stop, float) / k, STEP)  # along the normal (a mitre: further)
        if cap is not None:
            stop = np.minimum(stop, cap)
        return base_xy + n * stop[:, None], base_xy + n * np.maximum(stop - STEP, STEP / 2)[:, None]
    if rough and design.sides == "daylight":
        prof = design.profile
        cut, fill = design.runs_at(base_xy) if hasattr(design, "runs_at") else (prof.cut_run, prof.fill_run)
        d = np.zeros(len(base_xy))
        for _ in range(2):  # the ground at the base edge, then once more where that reached
            g = ground(base_xy + n * d[:, None])
            g = np.where(np.isfinite(g), g, base_z)
            run = np.where(g > base_z, cut, fill)
            d = np.abs(g - base_z) * run / k
            if prof.side_width > 0:
                d = np.minimum(d, prof.side_width / k)
            if cap is not None:
                d = np.minimum(d, cap)
        return base_xy + n * np.maximum(d, STEP)[:, None], None
    far = max(design.reach_distance(ground, base_xy), spacing * 2)
    if cap is not None:
        far = min(far, cap)
    far = far / max(float(k.min()), 0.1)  # a mitre's corner reaches further along its bisector
    step = max(spacing, far / COARSE)
    ds = np.arange(step, far + step, step)
    met = _met(design, ground, base_xy, base_z, n, np.tile(ds, (len(base_xy), 1)), k)
    first = np.where(met.any(axis=1), met.argmax(axis=1), len(ds) - 1)
    hi = ds[first]
    lo = np.where(first > 0, ds[np.maximum(first - 1, 0)], 0.0)
    for _ in range(0 if rough else (REFINE if refine is None else refine)):
        mid = (lo + hi) / 2
        m = _met(design, ground, base_xy, base_z, n, mid[:, None], k)[:, 0]
        hi, lo = np.where(m, mid, hi), np.where(m, lo, mid)
    return base_xy + n * np.maximum(hi, STEP)[:, None], None


# ---------------------------------------------------------------- the exact mesh

DECIMALS = 3  # coordinates are stored to 0.001 (terrain.COORD_DECIMALS)
EDGE_SNAP = 1e-3  # a point this near the tile's edge is on it


def _ground_at(v, ground_before, pts, box):
    """The ground before grading at v. A point on the tile's very edge can fall a hair outside the
    tile's own triangles: read a hair inside, else the nearest point's height (Fen 261130, Sandbox:
    every point along a tile's edge took the tile's average height, 11 ft, a step to its neighbor)."""
    zg = np.asarray(ground_before(v), float)
    bad = ~np.isfinite(zg)
    if bad.any():
        c = np.array(box.centroid.coords[0])
        d = c - v[bad]
        n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-12)[:, None]
        zg[bad] = ground_before(v[bad] + d / n * 2 * EDGE_SNAP)
        bad = ~np.isfinite(zg)
    if bad.any():
        near = np.argmin(((v[bad][:, None, :] - pts[None, :, :2]) ** 2).sum(axis=2), axis=1)
        zg[bad] = pts[near, 2]
    return zg


def _on_box(xy, box):
    """Points within EDGE_SNAP of an axis-aligned box's sides moved onto them, then rounded to the
    stored precision (so points on one side are exactly in line, as stored)."""
    xy = np.array(xy, float)
    x0, y0, x1, y1 = box.bounds
    for col, (lo, hi) in ((0, (x0, x1)), (1, (y0, y1))):
        for edge in (lo, hi):
            near = np.abs(xy[:, col] - edge) < EDGE_SNAP
            xy[near, col] = edge
    return np.round(xy, DECIMALS)


def _weld(v, tri):
    """Points that will be one when stored (to 0.001) made one (the first, as it is), and no
    triangle left with two corners at one point or no area (the mesher can add crossing points
    closer than that)."""
    u, first, inv = np.unique(np.round(v, DECIMALS), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    order = np.argsort(first)
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    v = v[np.sort(first)]
    tri = rank[inv[tri]]
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
    ok = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2]) & (area > 1e-12)
    tri = tri[ok]
    used = np.unique(tri)
    remap = -np.ones(len(v), np.int64)
    remap[used] = np.arange(len(used))
    return v[used], remap[tri]


REFINE_TOL = 0.1  # project units: a tile's own point inside the footprint is kept where the mesh is this far off
REFINE_ROUNDS = 3


def exact_tile(before, box, design, rails: Rails, ground_before):
    """A tile of the graded terrain built on the rails (Mesh: Exact). before: the tile as it was
    (Tin); box: the tile's square (shapely); ground_before: z(xy) of the tile before.

    Returns (exact Tin, grid Tin): the exact one is the terrain; the grid one (the tile's own
    points re-heighted to the same design) keeps cut and fill counted per DEM cell, as for Grid.
    Every point on the tile's edge is kept (so neighboring tiles still meet), plus the points
    where rails cross it, which both neighbors add alike."""
    from .terrain import Tin, _ccw
    from .tin import _cdt_dropping

    foot = rails.footprint.intersection(box)
    pts = before.points
    xy = pts[:, :2]
    on_edge = shapely.distance(box.exterior, shapely.points(xy)) < EDGE_SNAP
    inside = shapely.contains_xy(rails.footprint, xy[:, 0], xy[:, 1]) & ~on_edge
    # (0.80.0) what is on its sides raises them (zero at the base edge and the daylight line)
    side = design.side_offsets(rails) if hasattr(design, "side_offsets") else None

    def graded(q, z0):
        z = design.grade(q, z0)
        return z if side is None else z + side(q)

    z_grid = graded(xy, pts[:, 2])
    grid = Tin(np.column_stack([xy, z_grid]), before.triangles.copy(), None)
    if foot.is_empty:
        return grid, grid
    keep = ~inside  # the ground's own points outside the footprint, and every edge point
    new_xy, new_edges = [], []
    lines = []  # every breakline, clipped to the tile
    rings = [rails.base_edge, rails.top_of_slope] + ([rails.side_end] if rails.side_end is not None else [])
    for ring3 in rings:
        line = ring3[:, :2]
        lines.append(shapely.LineString(np.vstack([line, line[:1]])))
    lines += [shapely.LineString(seg[:, :2]) for seg in rails.creases]  # Mitred corners: the creases
    if rails.closed is False:  # a Linear's own line: its crown, a breakline too (and its cross-section's points)
        lines.append(shapely.LineString(rails.armature[:, :2]))
    # (0.105.41: and an Area's own edge and its pieces' lines round it, when its cross-section has pieces)
    if rails.closed is False or getattr(design, "edge", None) is not None:
        inner = [shapely.LineString(q[:, :2]) for q in rails.inner if len(q) > 1]
        if inner:  # kept just inside the base edge (0.10.0)
            within = shapely.Polygon(rails.base_edge[:, :2]).buffer(-0.05)  # (not "inside": the points' mask)
            lines += [g for q in inner for g in shapely.get_parts(q.intersection(within)) if g.length > 1e-6]
    inner_off = design.offsets() if hasattr(design, "offsets") else None
    if (
        inner_off is not None and inner_off.lines
    ):  # (0.59.0) an Area's break lines inside it, breaklines of the mesh too
        within = shapely.Polygon(rails.base_edge[:, :2]).buffer(-0.05)
        lines += [g for q in inner_off.lines for g in shapely.get_parts(shapely.LineString(q).intersection(within))
                  if g.length > 1e-6]  # fmt: skip
    if inner_off is not None and len(getattr(inner_off, "edges", ())):  # (0.67.0) its own triangles' edges too
        within = shapely.Polygon(rails.base_edge[:, :2]).buffer(-0.05)
        segs = shapely.linestrings(np.asarray(inner_off.edges, float))
        segs = segs[shapely.intersects(segs, box)]
        lines += [g for g in shapely.get_parts(shapely.intersection(segs, within))
                  if g.geom_type == "LineString" and g.length > 1e-6]  # fmt: skip
    if side is not None:  # (0.80.0) its sides' break lines and its triangles' edges, break lines of the mesh too
        lines += [shapely.LineString(q) for q in side.lines if len(q) > 1]
        if len(side.edges):
            segs = shapely.linestrings(np.asarray(side.edges, float))
            lines += [g for g in segs[shapely.intersects(segs, box)] if g.length > 1e-6]
    # noded together: wherever two breaklines cross or touch there is a vertex of both (0.10.0: two
    # constraints crossing at a hair's angle stopped the triangulation, the tile then graded as a Grid)
    noded = shapely.union_all([shapely.intersection(g, box) for g in lines if not g.is_empty])
    for part in shapely.get_parts(shapely.line_merge(noded) if not noded.is_empty else noded):
        if part.geom_type != "LineString" or part.length < 1e-6:
            continue
        c = np.round(np.asarray(part.coords)[:, :2], 6)
        start = sum(len(q) for q in new_xy)
        new_xy.append(c)
        new_edges += [(start + i, start + i + 1) for i in range(len(c) - 1)]
    if inner_off is not None and len(
        inner_off.spots
    ):  # (0.59.0) and its spots, each a vertex (after the lines' points)
        sp = inner_off.spots
        sp = sp[shapely.contains_xy(box.buffer(-EDGE_SNAP), sp[:, 0], sp[:, 1])]
        if len(sp):
            new_xy.append(np.round(sp, 6))
    if side is not None and len(side.spots):  # (0.80.0) and those on its sides
        sp = side.spots[shapely.contains_xy(box.buffer(-EDGE_SNAP), side.spots[:, 0], side.spots[:, 1])]
        if len(sp):
            new_xy.append(np.round(sp, 6))
    extra = np.vstack(new_xy) if new_xy else np.zeros((0, 2))
    base_xy = xy[keep]
    # every point on (or a hair off) the tile's edge exactly on it, at the stored precision (Fen 261130,
    # Sandbox: the tile's own edge points sat 0.0000006 ft outside the square, where rails cross it
    # exactly on it, so the triangulation joined them with slivers; stored to 0.001 they became
    # upright "fins" up to 25 ft tall along the tile edges)
    raw_edges = np.array(new_edges, np.int64) + len(base_xy) if new_edges else np.zeros((0, 2), np.int64)

    def mesh(more=None):
        """The tile triangulated: its own points kept, the breaklines' points, and any more (after them)."""
        allxy = _on_box(np.vstack([base_xy, extra] + ([more] if more is not None and len(more) else [])), box)
        edges = raw_edges
        # the same point twice (a rail point on a grid point), or two closer than the 0.001 coordinates are
        # stored to (0.9.0: they became one point when saved, and its triangle crashed Blender): one vertex
        # (the tile's own points come first, so a rail point that close to one takes its exact place,
        # and tile edges still match their neighbours point for point)
        _u, first, inv = np.unique(np.round(allxy, DECIMALS), axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        uxy = allxy[np.sort(first)]
        order = np.argsort(first)
        rank = np.empty(len(order), np.int64)
        rank[order] = np.arange(len(order))
        edges = rank[inv[edges]] if len(edges) else edges
        edges = edges[edges[:, 0] != edges[:, 1]] if len(edges) else edges
        # (0.82.0: two lines all but crossing at a hair's angle failed the whole tile, "Intersection of constraint
        # edges ... can not be resolved", and it was graded as a Grid without its side spots: the shorter piece left
        # out instead, as a TIN's tile does since 0.67.0)
        v, tri = _cdt_dropping(uxy, edges)
        v, tri = _weld(np.asarray(v, float)[:, :2], np.asarray(tri, np.int64))
        return v, tri, graded(v, _ground_at(v, ground_before, pts, box))

    v, tri, z = mesh()
    # Smaller triangles where the rails alone miss the design (0.38, Fen 261207: "finer triangles inside a
    # Linear's loop"): between two legs of a switchback the slope from one meets the slope from the other
    # along a valley or a ridge that is no rail, and triangles from rail to rail cut straight across it (2.4
    # ft off in the test). The tile's own points inside the footprint, left out above, are put back where the
    # mesh is more than REFINE_TOL off the design at them; twice, since the first lot moves the triangles.
    cand, cand_z0 = xy[inside], pts[inside, 2]
    add = np.zeros(len(cand), bool)
    if len(cand) and len(tri) and not rails.creases:  # (Mitred corners: the rails' own heights are the design)
        from .sampling import TinSampler
        from .terrain import Tin as _Tin

        want = graded(cand, cand_z0)
        for _round in range(REFINE_ROUNDS):
            got = TinSampler(_Tin(np.column_stack([v, z]), np.asarray(tri, np.int64), None)).sample(cand)
            off = np.abs(got - want)
            worse = np.isfinite(off) & (off > REFINE_TOL) & ~add
            if not worse.any():
                break
            add |= worse
            v, tri, z = mesh(cand[add])
    # 0.82.0, the quality pass (Fen 261216: "only around operations like area or alignments that actually change": a
    # tile is built here only when its operation changed): on the ground round the footprint, no thin triangles
    # fanning from the ground's few points to the rails' many, and none laid across the ground's folds
    room = foot.buffer(QUALITY_NEAR)
    inside_foot = foot.buffer(-EDGE_SNAP)

    def around(q):
        return shapely.contains_xy(room, q[:, 0], q[:, 1]) & ~shapely.contains_xy(inside_foot, q[:, 0], q[:, 1])

    def ground_truth(q):
        return _ground_at(q, ground_before, pts, box)

    lines_here = [g for g in (shapely.intersection(ln, box) for ln in lines) if not g.is_empty]
    lines_here = [g for g in shapely.get_parts(shapely.union_all(lines_here)) if g.geom_type == "LineString"] if (
        lines_here) else []  # fmt: skip
    q_more = np.zeros((0, 2))
    refined = cand[add]
    for _round in range(QUALITY_ROUNDS):
        q = quality_points(v, np.asarray(tri, np.int64), np.asarray(z, float), box, around, ground_truth,
                           QUALITY_TOL, lines_here, q_more)  # fmt: skip
        if not len(q):
            break
        q_more = np.vstack([q_more, q])
        v, tri, z = mesh(np.vstack([refined, q_more]))
    if rails.creases:  # Mitred: the rails' own heights where a vertex is a rail point (design.grade
        # goes by the nearest distance, round at a corner)
        known = [r for r in (rails.side_end, rails.top_of_slope) if r is not None] + list(rails.creases)
        kp = np.vstack(known)
        keys = {tuple(q): zz for q, zz in zip(np.round(kp[:, :2], DECIMALS).tolist(), kp[:, 2])}
        for i, q in enumerate(np.round(v, DECIMALS).tolist()):
            hit = keys.get(tuple(q))
            if hit is not None:
                z[i] = hit
    exact = Tin(np.column_stack([v, z]), _ccw(np.column_stack([v, z]), np.asarray(tri, np.int64)), None)
    return exact, grid


OVERALL = "_overall"  # the rail preview's entry for the overall limit of grading (no operation's own)


def overall_limit(items, ground=None) -> list:
    """The overall limit of grading (0.45, Fen 261210: "an outside bound to the merged limits of grading for all
    the operations"): the outline of every previewed operation's daylight line merged, holes left out; each ring
    (n, 3) closed, its heights the ground's (ground(xy) -> z; else the daylight lines' own, nearest)."""
    rings, pts = [], []
    for item in items:
        for ring in (item.get("lines") or {}).get("DaylightLine") or []:
            r = np.asarray(ring, float)
            if len(r) >= 4:
                rings.append(shapely.Polygon(r[:, :2]).buffer(0))
                pts.append(r)
    if not rings:
        return []
    merged = shapely.union_all(rings)
    out = []
    for part in shapely.get_parts(merged):
        if part.geom_type != "Polygon" or part.is_empty:
            continue
        xy = np.asarray(part.exterior.coords, float)[:, :2]
        z = np.asarray(ground(xy), float) if ground is not None else np.full(len(xy), np.nan)
        if not np.isfinite(z).all():
            every = np.vstack(pts)
            near = _nearest(every[:, :2], xy)
            z = np.where(np.isfinite(z), z, every[near, 2])
        out.append(np.column_stack([xy, z]))
    return out


# ---------- lines cut into a tile where they lie (0.80.0: every hardscape's outline a break line of the ground)


DRAPE_TOL = 0.02  # project units: a hardscape edge keeps a point where the ground under it bends more than this
THIN_DEG = 20.0  # the quality pass: a triangle with an angle under this is thin
THIN_MIN = 1.0  # project units: ... unless its longest side is shorter than this (small triangles are fine)
QUALITY_ROUNDS = 4
QUALITY_MAX = 4000  # points the quality pass adds to one tile at most
QUALITY_TOL = 0.05  # project units: a triangle round a design this far off the ground at its middle is split
QUALITY_NEAR = 20.0  # project units: how far round a design's or hardscape's lines it looks


def _min_angles(v, tri):
    """Each triangle's smallest angle, in degrees."""
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]

    def ang(p0, p1, p2):
        u, w = p1 - p0, p2 - p0
        return np.degrees(np.arctan2(np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]), (u * w).sum(1)))

    return np.minimum.reduce([ang(a, b, c), ang(b, c, a), ang(c, a, b)])


def _longest(v, tri):
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    return np.maximum.reduce([np.hypot(*(b - a).T), np.hypot(*(c - b).T), np.hypot(*(a - c).T)])


def _circumcentres(v, tri):
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    d = 2 * (a[:, 0] * (b[:, 1] - c[:, 1]) + b[:, 0] * (c[:, 1] - a[:, 1]) + c[:, 0] * (a[:, 1] - b[:, 1]))
    with np.errstate(divide="ignore", invalid="ignore"):
        sa, sb, sc = (a**2).sum(1), (b**2).sum(1), (c**2).sum(1)
        ux = (sa * (b[:, 1] - c[:, 1]) + sb * (c[:, 1] - a[:, 1]) + sc * (a[:, 1] - b[:, 1])) / d
        uy = (sa * (c[:, 0] - b[:, 0]) + sb * (a[:, 0] - c[:, 0]) + sc * (b[:, 0] - a[:, 0])) / d
    return np.column_stack([ux, uy])


def quality_points(v, tri, z, box, where, truth, tolerance, constraints=None, have=None, thin_too=False):
    """The quality pass (0.82.0, Fen 261216: "just around the changed operations"): points to add to a tile just
    meshed again round a design's or hardscape's lines, so that, where `where(xy)` is True, no triangle is more than
    `tolerance` off `truth(xy)` at its middle (a triangle laid across the ground's own folds once points were left
    out). thin_too: also every thin one (an angle under THIN_DEG, its longest side over THIN_MIN) gets its
    circumcentre. Measured on Site A that only traded slivers for slivers beside dense break lines (2,575 thin
    triangles with it, 2,400 without, 4,000 more triangles), so it is off. Never on a break line, on the tile's edge
    (its neighbour has the same points there), or within a tenth of the triangle's size of a point it has. Returns
    (n, 2) points (may be none)."""
    if not len(tri):
        return np.zeros((0, 2))
    c = v[tri].mean(axis=1)
    ok = np.asarray(where(c), bool)
    if not ok.any():
        return np.zeros((0, 2))
    longest = _longest(v, tri)
    thin = ok & (_min_angles(v, tri) < THIN_DEG) & (longest > THIN_MIN) if thin_too else np.zeros(len(tri), bool)
    tin_z = z[tri].mean(axis=1)
    off = np.zeros(len(tri), bool)
    if ok.any():
        want = np.asarray(truth(c[ok]), float)
        got = tin_z[ok]
        bad = np.isfinite(want) & (np.abs(got - want) > tolerance) & (longest[ok] > THIN_MIN)
        off[np.flatnonzero(ok)[bad]] = True
    pick = thin | off
    if not pick.any():
        return np.zeros((0, 2))
    cc = _circumcentres(v, tri[pick])
    mid = c[pick]
    inner = box.buffer(-max(0.25 * THIN_MIN, 10 * EDGE_SNAP))
    use_cc = np.isfinite(cc).all(axis=1) & shapely.contains_xy(inner, cc[:, 0], cc[:, 1]) & thin[pick]
    q = np.where(use_cc[:, None], cc, mid)
    keep = shapely.contains_xy(inner, q[:, 0], q[:, 1])
    if constraints is not None and len(constraints):
        lines = shapely.union_all(constraints)
        near = shapely.distance(shapely.points(q), lines) < 0.05 * longest[pick]
        q = np.where((near & use_cc)[:, None], mid, q)  # (on a break line: the triangle's middle instead)
        keep &= shapely.distance(shapely.points(q), lines) > EDGE_SNAP * 10
    q, size = q[keep], longest[pick][keep]
    if not len(q):
        return q
    from .sampling import nearest_index

    pool = v if have is None else np.vstack([v, have])
    d = np.hypot(*(pool[nearest_index(pool, q)] - q).T)
    q, size = q[d > 0.1 * size], size[d > 0.1 * size]
    # (two picks a hair apart: the first)
    _u, first = np.unique(np.round(q / np.maximum(0.1 * size[:, None], 1e-3)), axis=0, return_index=True)
    q = q[np.sort(first)]
    return q[:QUALITY_MAX]


def _keep_bends(s, z, tol):
    """Douglas-Peucker on a profile (distance along, height): the indices to keep, both ends always."""
    keep = np.zeros(len(s), bool)
    keep[0] = keep[-1] = True
    spans = [(0, len(s) - 1)]
    while spans:
        a, b = spans.pop()
        if b - a < 2:
            continue
        t = (s[a + 1 : b] - s[a]) / max(s[b] - s[a], 1e-12)
        d = np.abs(z[a + 1 : b] - (z[a] + t * (z[b] - z[a])))
        k = int(np.argmax(d))
        if d[k] > tol:
            m = a + 1 + k
            keep[m] = True
            spans += [(a, m), (m, b)]
    return np.flatnonzero(keep)


def drape_lines(tile, box, lines, tolerance: float | None = None):
    """The tile with these lines (shapely, local, in plan) cut into it as break lines at the tile's own heights, its
    triangles' edges along the lines. Returns the tile, or None when no line crosses it.

    0.82.0 (Fen 261217: "Is part of this cleaning up the hardscape so its only making a bunch of points where the line
    isnt straight?"): a line keeps its own corners and, of the points where it crosses the ground's edges, only those
    where the ground under it bends by more than `tolerance` (until then every crossing was kept, and every edge it
    crossed split there: 1,223 points along Site A's 754 ft of paving, whose outlines have 60 corners, and fans of
    long triangles from the ground's few points to them). The ground round the line is meshed again and then the
    quality pass (`quality_points`) adds points where a triangle is thin or more than `tolerance` off the ground as
    it was. Every point of the tile is kept."""
    from .sampling import TinSampler
    from .terrain import Tin, _ccw
    from .tin import _cdt_dropping

    tolerance = DRAPE_TOL if tolerance is None else float(tolerance)
    pts = np.asarray(tile.points, float)
    if not len(pts) or not lines:
        return None
    clip = box.buffer(-EDGE_SNAP / 2)
    cut = [g for g in (shapely.intersection(ln, box) for ln in lines) if not g.is_empty and g.length > 1e-6]
    if not cut or not any(shapely.intersects(g, clip) for g in cut):
        return None
    xy = pts[:, :2]
    t = tile.triangles[tile.visible] if hasattr(tile, "visible") else tile.triangles
    own = np.unique(np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
    segs = shapely.linestrings(np.stack([xy[own[:, 0]], xy[own[:, 1]]], axis=1))
    linework = shapely.union_all(cut, grid_size=10.0**-DECIMALS)  # (noded: where two lines cross, a point of both)
    crossed = shapely.intersects(segs, linework) & ~shapely.covered_by(segs, linework)
    sample = TinSampler(tile).sample
    new_xy, new_edges = [], []
    start = len(xy)
    hits = shapely.union_all(list(shapely.intersection(segs[crossed], linework))) if crossed.any() else None
    for g in shapely.get_parts(linework):
        if g.geom_type != "LineString" or g.length <= 0:
            continue
        c = np.asarray(g.coords, float)[:, :2]
        corner = np.ones(len(c), bool)
        if hits is not None and not hits.is_empty:  # (the ground's profile under it: where it crosses its edges)
            hp = shapely.get_coordinates(shapely.intersection(hits, g.buffer(EDGE_SNAP)))
            if len(hp):
                c = np.vstack([c, hp[:, :2]])
                corner = np.r_[corner, np.zeros(len(hp), bool)]
        s = shapely.line_locate_point(g, shapely.points(c))
        order = np.argsort(s, kind="stable")
        c, corner, s = c[order], corner[order], s[order]
        z = np.asarray(sample(c), float)
        z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
        keep = np.zeros(len(c), bool)
        keep[_keep_bends(s, z, tolerance)] = True
        keep |= corner | (shapely.distance(box.exterior, shapely.points(c)) < EDGE_SNAP)
        c = c[keep]
        c = c[np.r_[True, np.hypot(*np.diff(c, axis=0).T) > 10.0**-DECIMALS]]
        if len(c) < 2:
            continue
        new_xy.append(c)
        new_edges += [(start + i, start + i + 1) for i in range(len(c) - 1)]
        start += len(c)
    keep_edges = own[~crossed]
    line_edges = np.array(new_edges, np.int64).reshape(-1, 2)
    base = np.vstack([xy, *new_xy]) if new_xy else xy
    constraint_lines = [g for g in shapely.get_parts(linework) if g.geom_type == "LineString"]

    def mesh(more=None):
        allxy = _on_box(np.vstack([base, more]) if more is not None and len(more) else base, box)
        _u, first, inv = np.unique(np.round(allxy, DECIMALS), axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        uxy = allxy[np.sort(first)]
        order = np.argsort(first)
        rank = np.empty(len(order), np.int64)
        rank[order] = np.arange(len(order))
        edges = np.vstack([keep_edges, line_edges])
        edges = rank[inv[edges]]
        edges = edges[edges[:, 0] != edges[:, 1]]
        v, tri = _cdt_dropping(uxy, edges)
        v, tri = _weld(np.asarray(v, float)[:, :2], np.asarray(tri, np.int64))
        c = v[tri].mean(axis=1)
        tri = tri[shapely.contains_xy(box.buffer(EDGE_SNAP), c[:, 0], c[:, 1])]
        z = sample(v)
        bad = ~np.isfinite(z)
        if bad.any():  # (a hair off the tile's own triangles: the nearest point of it)
            from .sampling import nearest_index

            z[bad] = pts[nearest_index(xy, v[bad]), 2]
        return v, tri, z

    v, tri, z = mesh()
    near = shapely.union_all(constraint_lines).buffer(QUALITY_NEAR)

    def where(q):  # (only round the lines: elsewhere the tile is its own triangles, as it was)
        return shapely.contains_xy(near, q[:, 0], q[:, 1])

    more = np.zeros((0, 2))
    for _round in range(QUALITY_ROUNDS):
        add = quality_points(v, tri, z, box, where, sample, tolerance, constraint_lines, more)
        if not len(add):
            break
        more = np.vstack([more, add])
        v, tri, z = mesh(more)
    p3 = np.column_stack([v, z])
    return Tin(p3, _ccw(p3, np.asarray(tri, np.int64)), None)
