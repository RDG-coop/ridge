"""Snow on roofs (0.99.0, Fen 261220: "on the roofs, it should taper at the edges, like a lump rather than like a
straight line"; "snow is also piling on top of window sills in an odd way"; see snow.py for the snow on the ground).

(0.105.14: a building is given whole, every part of it together, and only what is open to the sky holds snow: `sky`.)

A building's surfaces that face up enough to hold snow (shallower than SLIDE_DEG's second angle) are seen from
above as one outline; ledges narrower than ROOF_LEAST_FT are left out (a window sill, trim). Its plan is sampled
about every foot, each point raised to the highest of those surfaces over it, and the snow laid on: as deep as on open
ground, less on a steeper roof, rounding down to nothing at the outline's edge over EDGE_ROUND times its depth. A
closed solid (water.slab). Pure geometry, in whatever units it is given (Blender's, in the app)."""

from __future__ import annotations

import math

import numpy as np
import shapely

ROOF_LEAST_FT = 1.0  # a ledge narrower than this holds none (window sills, trim)
EDGE_ROUND = 2.0  # the snow rounds down to nothing over this many times its depth from a roof's edge
STEP_FT = 1.0  # the plan sampled this often
# a surface this far or more under another is not open to the sky (0.105.14: a floor, a table indoors). 0.105.18
# (Fen 261222, Site D: "One glitch on the facade", a sloping band of snow on a gable wall under the roof's overhang):
# it was a foot, so the top of a wall under a roof thinner than that was open, and held a band of snow of its own
# along the wall. An inch: only what is over a surface in its own plane (a roof's coats) is no cover.
SKY_FT = 1.0 / 12.0


def sky(world, tris, ft: float = 1.0) -> np.ndarray:
    """Which triangles are open to the sky (0.105.14, Fen 261222: "the interior of the buildings has snow in it"):
    seen from straight above, its middle is the highest of everything over it, within SKY_FT. Give it a whole
    building, every part: a floor, a counter and a table lie under the roof."""
    world = np.asarray(world, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris):
        return np.zeros(0, bool)
    a, b, c = world[tris[:, 0]], world[tris[:, 1]], world[tris[:, 2]]
    n = np.cross(b - a, c - a)
    flat = np.abs(n[:, 2]) > 1e-9 * np.maximum(np.linalg.norm(n, axis=1), 1e-30)  # (an upright one covers nothing)
    mid = (a + b + c) / 3.0
    top = mid[:, 2].copy()
    if flat.any():
        fa, fb, fc, fn = a[flat], b[flat], c[flat], n[flat]
        polys = shapely.polygons(np.stack([fa[:, :2], fb[:, :2], fc[:, :2], fa[:, :2]], axis=1))
        pi, ti = shapely.STRtree(polys).query(shapely.points(mid[:, :2]), predicate="intersects")
        if len(pi):
            z = fa[ti, 2] - (fn[ti, 0] * (mid[pi, 0] - fa[ti, 0]) + fn[ti, 1] * (mid[pi, 1] - fa[ti, 1])) / fn[ti, 2]
            np.maximum.at(top, pi, z)
    return mid[:, 2] >= top - SKY_FT * ft


def layer(world, tris, depth, ft, slide_deg=(38.0, 50.0)) -> tuple:
    """The snow on one building: world (n, 3) its vertices, tris (m, 3); depth: the snow on open ground; ft: a foot in
    these units. (verts (k, 3), tris (l, 3)), empty when it holds none."""

    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    world = np.asarray(world, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris) or depth <= 0:
        return empty
    a, b, c = world[tris[:, 0]], world[tris[:, 1]], world[tris[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    up = n[:, 2] / np.maximum(ln, 1e-12)
    lo, hi = (math.cos(math.radians(x)) for x in slide_deg)
    keep = (up >= hi) & (ln > 1e-12)
    if keep.any():  # (0.105.14: and open to the sky: nothing lies on a floor or a table under the roof)
        keep &= sky(world, tris, ft)
    if not keep.any():
        return empty
    a, b, c, n, up = a[keep], b[keep], c[keep], n[keep], up[keep]
    # (0.105.15, Fen 261222, a picture: the snow "merged up the whole side" of a house): each roof on its own. Laid as
    # one, a low roof or a deck beside a high one was joined to it by sheets of snow standing up the wall between.
    # Triangles that share a corner are one roof (its two slopes share the ridge).
    corner = np.unique(np.round(np.vstack([a, b, c]) / max(ft * 0.01, 1e-12)), axis=0, return_inverse=True)[1]
    corner = corner.reshape(3, -1)
    root = np.arange(int(corner.max()) + 1)

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for p, q, r in corner.T:
        fp, fq, fr = find(p), find(q), find(r)
        root[fq] = fp
        root[fr] = fp
    which = np.array([find(x) for x in corner[0]])
    vs, ts, base = [], [], 0
    for one in np.unique(which):
        sel = which == one
        sv, st = _lay(a[sel], b[sel], c[sel], n[sel], up[sel], hi, lo, depth, ft)
        if len(st):
            vs.append(sv)
            ts.append(st + base)
            base += len(sv)
    if not vs:
        return empty
    return np.vstack(vs), np.vstack(ts)


def _lay(a, b, c, n, up, hi, lo, depth, ft) -> tuple:
    """The snow on one roof (its triangles a, b, c, their normals n and how far up they face): see `layer`."""
    from . import water

    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    hold = np.clip((up - hi) / max(lo - hi, 1e-6), 0.0, 1.0)
    polys = shapely.polygons(np.stack([a[:, :2], b[:, :2], c[:, :2], a[:, :2]], axis=1))
    # each flat surface on its own (its triangles in one plane): one narrower than ROOF_LEAST_FT is a ledge
    unit = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    off = np.einsum("ij,ij->i", unit, a)
    key = np.column_stack([np.round(unit, 2), np.round(off / max(ft * 0.05, 1e-9))])
    _u, group = np.unique(key, axis=0, return_inverse=True)
    w = ROOF_LEAST_FT * ft / 2.0
    keep_parts = []
    for gi in range(int(group.max()) + 1):
        for part in shapely.get_parts(shapely.union_all(polys[group.ravel() == gi])):
            if part.geom_type == "Polygon" and not part.buffer(-w * 0.999).is_empty:
                keep_parts.append(part)
    if not keep_parts:
        return empty
    plan = shapely.union_all(keep_parts)
    plan = shapely.union_all([q for q in shapely.get_parts(shapely.make_valid(plan)) if q.geom_type == "Polygon"])
    if plan.is_empty:
        return empty
    step = STEP_FT * ft
    x0, y0, x1, y1 = plan.bounds
    gx, gy = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    inner = np.column_stack([gx.ravel(), gy.ravel()])
    inner = inner[shapely.contains_xy(plan.buffer(-step * 0.3), inner[:, 0], inner[:, 1])] if len(inner) else inner
    edge = shapely.get_coordinates(plan.boundary.segmentize(step))
    pts = np.unique(np.round(np.vstack([edge, inner]), 6), axis=0)
    if len(pts) < 3:
        return empty
    # each point's roof: the highest kept surface over it
    tree = shapely.STRtree(polys)
    pi, ti = tree.query(shapely.points(pts), predicate="dwithin", distance=step * 1e-3)
    if not len(pi):
        return empty
    nz = np.where(np.abs(n[ti, 2]) > 1e-12, n[ti, 2], 1e-12)
    z = a[ti, 2] - (n[ti, 0] * (pts[pi, 0] - a[ti, 0]) + n[ti, 1] * (pts[pi, 1] - a[ti, 1])) / nz
    roof = np.full(len(pts), -np.inf)
    np.maximum.at(roof, pi, z)
    best = np.full(len(pts), -1)
    order = np.argsort(z)
    best[pi[order]] = ti[order]  # (the last written: the highest)
    ok = np.isfinite(roof)
    dist = np.asarray(shapely.distance(plan.boundary, shapely.points(pts)), float)
    t = np.clip(dist / max(EDGE_ROUND * depth, 1e-9), 0.0, 1.0)
    d = depth * np.where(best >= 0, hold[np.maximum(best, 0)], 0.0) * (t * t * (3 - 2 * t))
    tri2 = shapely.get_parts(shapely.delaunay_triangles(shapely.MultiPoint(pts[ok])))
    if not len(tri2):
        return empty
    inside = shapely.contains_xy(plan, *shapely.get_coordinates(shapely.centroid(tri2)).T)
    corners = shapely.get_coordinates(tri2[inside]).reshape(-1, 4, 2)[:, :3]
    if not len(corners):
        return empty
    idx_of = {tuple(np.round(p, 6)): i for i, p in enumerate(pts)}
    faces = np.array([[idx_of[tuple(np.round(q, 6))] for q in tr] for tr in corners], np.int64)
    # (0.105.18) never a sheet of snow hung between two levels of one roof (a step in it, a trim's top beside the
    # slope): a triangle of the snow steeper than any surface that holds snow joins two surfaces, and is left out;
    # each level's snow then ends at its own edge
    fa, fb, fc = (np.column_stack([pts[faces[:, k]], roof[faces[:, k]]]) for k in range(3))
    fn = np.cross(fb - fa, fc - fa)
    fup = np.abs(fn[:, 2]) / np.maximum(np.linalg.norm(fn, axis=1), 1e-12)
    faces = faces[fup >= hi * 0.9]
    if not len(faces):
        return empty
    used, inv = np.unique(faces, return_inverse=True)
    top = np.column_stack([pts[used], roof[used] + d[used]])
    return water.slab(top, inv.reshape(-1, 3), roof[used] + 1e-3 * ft)
