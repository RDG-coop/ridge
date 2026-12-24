"""Sample elevations from IFC terrain surfaces.

Derived Z (plants, draped context outlines) comes from the IFC terrain, not
from the source DEM, so any host can recompute it from the file alone.
Finished grade = visible proposed (NEW) triangles where present, otherwise
existing, mirroring the IFC hole-fallback rule.
"""

from __future__ import annotations

import numpy as np

from .terrain import Tin, read_surface, surfaces

PAIRS_PER_PASS = 4_000_000  # point-triangle tests done at once (bounds memory on large queries)


class TinSampler:
    """Point-in-triangle lookup with a uniform grid index. Pure numpy.

    Built and queried with whole-array operations (0.8.1): the index is a sorted table of
    (grid cell, triangle) pairs, and a query tests every point against the triangles of its
    cell in one pass. The arithmetic and the choice among overlapping triangles (the first
    in the surface's own order) are exactly those of the earlier per-point loops, so results
    are identical to the last bit: only the time changed (several times faster on TINs)."""

    def __init__(self, tin: Tin, visible_only: bool = True):
        tris = tin.triangles[tin.visible] if visible_only else tin.triangles
        self.p = tin.points
        self.t = tris
        # 0.105.53 (Site E, Fen 261224: "very long grading refresh times"): what the test of a point against a
        # triangle needs of the triangle alone (its first corner, its two sides from there, their cross product),
        # worked out once, each a plain row of numbers. A query took the corners from the points again for every
        # point it tested: the largest part of reading the ground while grading. The same arithmetic on the same
        # values as before, so the same heights to the last bit.
        self._tri_of = None
        if len(tris):
            a, b, c = (np.asarray(self.p[tris[:, i]], float) for i in range(3))
            v0, v1 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2]
            self._tri_of = tuple(np.ascontiguousarray(q) for q in (
                a[:, 0], a[:, 1], v0[:, 0], v0[:, 1], v1[:, 0], v1[:, 1],
                v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1], a[:, 2], b[:, 2], c[:, 2]))  # fmt: skip
        self._starts = np.zeros(1, np.int64)
        self._tri = np.zeros(0, np.int64)
        self._shape = (0, 0)
        self.cell, self.origin = 1.0, np.zeros(2)
        if not len(tris):
            return
        xy = self.p[tris][:, :, :2]  # (m, 3, 2)
        self.lo, self.hi = xy.min(axis=1), xy.max(axis=1)
        span = self.hi - self.lo
        self.cell = max(float(np.median(span.max(axis=1))) * 2, 1e-6)
        self.origin = self.lo.min(axis=0)
        i0 = np.floor((self.lo - self.origin) / self.cell).astype(np.int64)
        i1 = np.floor((self.hi - self.origin) / self.cell).astype(np.int64)
        nx, ny = (int(v) + 1 for v in i1.max(axis=0))
        self._shape = (nx, ny)
        # every (triangle, cell it overlaps) pair, without a Python loop over triangles
        wx, wy = i1[:, 0] - i0[:, 0] + 1, i1[:, 1] - i0[:, 1] + 1
        count = wx * wy
        tri = np.repeat(np.arange(len(tris), dtype=np.int64), count)
        within = np.arange(int(count.sum()), dtype=np.int64) - np.repeat(np.cumsum(count) - count, count)
        a = np.repeat(i0[:, 0], count) + within // np.repeat(wy, count)
        b = np.repeat(i0[:, 1], count) + within % np.repeat(wy, count)
        cell_id = a * ny + b
        order = np.lexsort((tri, cell_id))  # by cell, then by triangle: the surface's own order
        self._tri = tri[order]
        self._starts = np.searchsorted(cell_id[order], np.arange(nx * ny + 1))

    def sample(self, xy) -> np.ndarray:
        """Return z for each (x, y); NaN where outside the surface."""
        xy = np.atleast_2d(np.asarray(xy, dtype=float))
        out = np.full(len(xy), np.nan)
        nx, ny = self._shape
        if not len(xy) or not len(self._tri):
            return out
        keys = np.floor((xy - self.origin) / self.cell).astype(np.int64)
        inside = (keys[:, 0] >= 0) & (keys[:, 0] < nx) & (keys[:, 1] >= 0) & (keys[:, 1] < ny)
        points = np.nonzero(inside)[0]
        cell_id = keys[points, 0] * ny + keys[points, 1]
        first, n = self._starts[cell_id], self._starts[cell_id + 1] - self._starts[cell_id]
        has = n > 0
        points, first, n = points[has], first[has], n[has]
        bounds = np.searchsorted(np.cumsum(n), np.arange(0, int(n.sum()) + PAIRS_PER_PASS, PAIRS_PER_PASS))
        for lo, hi in zip(bounds[:-1], bounds[1:]):  # normally a single pass
            if hi > lo:
                self._sample_pass(xy, out, points[lo:hi], first[lo:hi], n[lo:hi])
        return out

    def _sample_pass(self, xy, out, points, first, n) -> None:
        pair_point = np.repeat(np.arange(len(points)), n)  # which of these points each pair tests
        within = np.arange(int(n.sum()), dtype=np.int64) - np.repeat(np.cumsum(n) - n, n)
        cand = self._tri[np.repeat(first, n) + within]
        ax, ay, v0x, v0y, v1x, v1y, den_of, az, bz, cz = self._tri_of
        pt = xy[points][pair_point]
        v2x, v2y = pt[:, 0] - ax[cand], pt[:, 1] - ay[cand]
        den = den_of[cand]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = (v2x * v1y[cand] - v1x[cand] * v2y) / den
            v = (v0x[cand] * v2y - v2x * v0y[cand]) / den
        hit = np.nonzero((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9))[0]
        if not len(hit):
            return
        # Pairs are in point order, then the surface's triangle order: the first hit of each point. The hits'
        # points are therefore already in rising order, so each point's first hit is where the point changes:
        # no sort (0.50, review 261211: np.unique sorted them again, 13 s of opening Site A).
        pp = pair_point[hit]
        at = np.flatnonzero(np.concatenate([[True], pp[1:] != pp[:-1]]))
        which = pp[at]
        h = hit[at]
        t = cand[h]
        out[points[which]] = az[t] + u[h] * (bz[t] - az[t]) + v[h] * (cz[t] - az[t])


def tin_sampler(el) -> TinSampler:
    """A tile's sampler. While a view is drawn (terrain.viewing: nothing in the model changes) each tile's is built
    once and shared by every sampler made meanwhile (0.44, Fen 261210: "about 20 seconds to switch between design
    states": a switch made some 350 samplers, mostly of the same tiles)."""
    from . import terrain

    shared = terrain._VIEWING
    if shared is None:
        return TinSampler(read_surface(el))
    key = ("tin_sampler", getattr(el, "file_pointer", 0), el.id())
    hit = shared.get(key)
    if hit is None:
        hit = shared[key] = TinSampler(read_surface(el))
    return hit


class GradeSampler:
    """Finished grade in a given state.

    Tiled projects: each point is looked up in its tile, resolved for the
    state (proposed tile if present, else existing). Untiled surfaces fall
    back to proposed-over-existing layering.
    """

    def __init__(self, project, sid: str = "base"):
        from .terrain import terrain_view, tile_size

        self.project = project
        self.size = tile_size(project)
        if self.size:
            self.view = terrain_view(project, sid)
            self._cache = {}
            self.layers = None
        else:
            self.layers = [TinSampler(read_surface(el)) for el in surfaces(project, "NEW")]
            self.layers += [TinSampler(read_surface(el)) for el in surfaces(project, "EXISTING")]

    def _zones(self):
        if not hasattr(self, "_zone_samplers"):
            from . import terrain
            from .zones import zone_surfaces

            # (0.105.18: while a view is drawn, nothing in the model changes: the zones' samplers made once and
            # shared, as each tile's is. Measured on Site E: 28 made in one redraw, a quarter of a second)
            shared = terrain._VIEWING
            key = ("zones", hash(self.project.model))
            if shared is not None and key in shared:
                self._zone_samplers = shared[key]
            else:
                self._zone_samplers = [TinSampler(read_surface(el)) for el in zone_surfaces(self.project).values()]
                if shared is not None:
                    shared[key] = self._zone_samplers
        return self._zone_samplers

    def _tile(self, key):
        if key not in self._cache:
            el = self.view.get(key)
            self._cache[key] = tin_sampler(el) if el is not None else None
        return self._cache[key]

    def sample(self, xy) -> np.ndarray:
        """Finished-grade z at each (x, y); NaN outside the terrain."""
        if self.layers is None:
            xy = np.atleast_2d(np.asarray(xy, dtype=float))
            z = np.full(len(xy), np.nan)
            keys = np.floor(xy / self.size).astype(np.int64)
            if len(keys):
                # each point's tile square as one number, so the squares are found by sorting numbers, not pairs
                # (0.50: np.unique over rows was 13 s of opening Site A)
                ox, oy = int(keys[:, 0].min()), int(keys[:, 1].min())
                span = int(keys[:, 1].max()) - oy + 1
                code, group = np.unique((keys[:, 0] - ox) * span + (keys[:, 1] - oy), return_inverse=True)
                uniq = np.column_stack([code // span + ox, code % span + oy])
            else:
                uniq, group = np.zeros((0, 2), np.int64), np.zeros(0, np.int64)
            group = group.ravel()
            # the points of each tile square, found by sorting once (0.42, Fen 261209: a linked drawing far
            # wider than the terrain fell in thousands of squares, and every point was looked through once for
            # each of them: 44 s of a 75 s open); a square with no terrain in or beside it is passed over
            order = np.argsort(group, kind="stable")
            ends = np.cumsum(np.bincount(group, minlength=len(uniq)))
            have = set(self.view)
            for g, key in enumerate(map(tuple, uniq.tolist())):  # one pass per tile, not per point
                cands = [key] + [(key[0] + a, key[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
                if have.isdisjoint(cands):
                    continue
                todo = order[(ends[g - 1] if g else 0) : ends[g]]
                for k in cands:  # neighbours cover points on tile edges
                    t = self._tile(k)
                    if t is None:
                        continue
                    v = t.sample(xy[todo])
                    got = ~np.isnan(v)
                    z[todo[got]] = v[got]
                    todo = todo[~got]
                    if not len(todo):
                        break
            missing = np.isnan(z)
        if missing.any() and self.layers is None:  # outside the tiles: coarse zone surfaces
            for zs in self._zones():
                if not missing.any():
                    break
                v = zs.sample(np.atleast_2d(np.asarray(xy, dtype=float))[missing])
                z[np.nonzero(missing)[0][~np.isnan(v)]] = v[~np.isnan(v)]
                missing = np.isnan(z)
        return z
        return self._layered(xy)

    def _layered(self, xy) -> np.ndarray:
        xy = np.atleast_2d(np.asarray(xy, dtype=float))
        z = np.full(len(xy), np.nan)
        for layer in self.layers:
            todo = np.isnan(z)
            if not todo.any():
                break
            z[todo] = layer.sample(xy[todo])
        return z


def on_dem_cells(project, el, ref):
    """(col0, row0, heights 2D with NaN, true elevations) of one terrain tile on the DEM's cell
    centers (see tin_on_cells)."""
    c0, r0, a = tin_on_cells(project, read_surface(el), ref)
    return c0, r0, a + project.origin[2]


def tin_on_cells(project, tin, ref):
    """(col0, row0, local heights 2D with NaN) of a TIN on the DEM's cell centers.

    A Grid tile has one point per DEM cell and is copied as is. A Sharp mesh or any other TIN
    is sampled at the cell centers inside it (0.9.0: copying only the points that happen to sit
    on a cell center left a Sharp tile's edge rows, drawn as lines in QGIS)."""
    import json

    # the raster's cells in local coordinates (the map scale applied: 0.11.1)
    x0, dx, _, y0, _, dy = project.local_gt(json.loads(ref["GeoTransform"]) if isinstance(ref, dict) else ref)
    oe, on = 0.0, 0.0
    pts = tin.points
    cf = (pts[:, 0] + oe - x0) / dx - 0.5
    rf = (pts[:, 1] + on - y0) / dy - 0.5
    c, r = np.round(cf).astype(np.int64), np.round(rf).astype(np.int64)
    c0, r0 = int(c.min()), int(r.min())
    shape = (int(r.max()) - r0 + 1, int(c.max()) - c0 + 1)
    a = np.full(shape, np.nan)
    on_grid = np.abs(cf - c).max() < 1e-3 and np.abs(rf - r).max() < 1e-3
    if on_grid and len(pts) >= shape[0] * shape[1]:
        a[r - r0, c - c0] = pts[:, 2]
        return c0, r0, a
    cc, rr = np.meshgrid(np.arange(c0, c0 + shape[1]), np.arange(r0, r0 + shape[0]))
    xy = np.column_stack([(cc.ravel() + 0.5) * dx + x0 - oe, (rr.ravel() + 0.5) * dy + y0 - on])
    a[:] = TinSampler(tin).sample(xy).reshape(shape)
    return c0, r0, a


class CellGround:
    """z(xy) of a tiled terrain, bilinear between the DEM's cell centers (0.9.0: the rail preview
    read every height through a triangle search; this is a few array lookups per point).

    tile_of(key) gives a tile's TIN (or None outside the terrain); each tile is put on the DEM's
    cells once, when first needed."""

    def __init__(self, project, ref, size, tile_of):
        import json

        self.project = project
        self.gt = json.loads(ref["GeoTransform"]) if isinstance(ref, dict) else ref
        self.size = size
        self.tile_of = tile_of
        self._tiles = {}

    def _tile(self, key):
        if key not in self._tiles:
            tin = self.tile_of(key)  # a TIN, or (col0, row0, local heights) already on the cells
            if tin is None or isinstance(tin, tuple):
                self._tiles[key] = tin
            else:
                self._tiles[key] = tin_on_cells(self.project, tin, self.gt)
        return self._tiles[key]

    def _cells(self, c, r):
        x0, dx, _, y0, _, dy = self.project.local_gt(self.gt)  # (local coordinates: 0.11.1)
        oe, on = 0.0, 0.0
        x = (c + 0.5) * dx + x0 - oe
        y = (r + 0.5) * dy + y0 - on
        kx = np.floor(x / self.size).astype(np.int64)
        ky = np.floor(y / self.size).astype(np.int64)
        flat = (kx << 32) + (ky & 0xFFFFFFFF)  # one number per tile: sorting it is quick
        order = np.argsort(flat, kind="stable")
        sf = flat[order]
        starts = np.flatnonzero(np.r_[True, sf[1:] != sf[:-1]])
        bounds = np.r_[starts, len(sf)]
        out = np.full(len(c), np.nan)
        for g in range(len(starts)):
            first = order[bounds[g]]
            key = (int(kx[first]), int(ky[first]))
            t = self._tile(key)
            if t is None:
                continue
            sel = order[bounds[g] : bounds[g + 1]]
            c0, r0, a = t
            i, j = r[sel] - r0, c[sel] - c0
            ok = (i >= 0) & (i < a.shape[0]) & (j >= 0) & (j < a.shape[1])
            out[sel[ok]] = a[i[ok], j[ok]]
        return out

    def __call__(self, xy) -> np.ndarray:
        xy = np.atleast_2d(np.asarray(xy, float))
        x0, dx, _, y0, _, dy = self.project.local_gt(self.gt)  # (local coordinates: 0.11.1)
        oe, on = 0.0, 0.0
        cf = (xy[:, 0] + oe - x0) / dx - 0.5
        rf = (xy[:, 1] + on - y0) / dy - 0.5
        c, r = np.floor(cf).astype(np.int64), np.floor(rf).astype(np.int64)
        fc, fr = cf - c, rf - r
        n = len(xy)
        z = self._cells(np.concatenate([c, c + 1, c, c + 1]), np.concatenate([r, r, r + 1, r + 1])).reshape(4, n)
        w = np.vstack([(1 - fc) * (1 - fr), fc * (1 - fr), (1 - fc) * fr, fc * fr])
        ok = np.isfinite(z)
        w = np.where(ok, w, 0.0)
        tot = w.sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            out = np.where(ok, z, 0.0).__mul__(w).sum(axis=0) / tot
        out[tot < 1e-9] = np.nan
        return out


def nearest_index(xy, query) -> np.ndarray:
    """For each query point, the index of the nearest of xy (0.79.0: scipy's cKDTree was used, and Blender has no
    scipy: design surfaces failed there). shapely's STRtree, which both apps carry."""
    import shapely

    xy = np.asarray(xy, float).reshape(-1, 2)
    q = np.asarray(query, float).reshape(-1, 2)
    if not len(q):
        return np.zeros(0, np.int64)
    tree = shapely.STRtree(shapely.points(xy))
    got = tree.query_nearest(shapely.points(q), all_matches=False)
    out = np.zeros(len(q), np.int64)
    out[got[0]] = got[1]
    return out
