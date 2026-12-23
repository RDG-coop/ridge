"""The terrain around the design, drawn straight from the DEM for display.

Beyond the full-accuracy tiles, the IFC holds the property and background as simplified
surfaces (within their tolerances, 3 ft on the background by default). Drawn as they are,
those long triangles look jagged and their contours wander. RDG report (0.6.7): "the way it
renders it seems huge ... any ideas for the contours to not look so artificial".

The design never changes the ground out there (grading only touches the tiles, which grow to
cover it), so this is worked out once from the DEM at a reduced, even resolution and cached
next to the IFC (not in it: the file stays the same size); later opens read the cache. It is
display only: the IFC's surfaces stay the record, and derived data flows one way from the
DEM. Without the DEM (missing, changed, or unreadable here) the IFC surfaces are drawn
instead, and the panel says why.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import shapely

from . import contours as contours_mod
from . import log as ridge_log
from . import survey, zones
from .terrain import contour_segments
from .util import cdt_edges

PARTS = ("project", "property", "background")  # the same names as the zones


def _part_of(xy, fine, prop) -> np.ndarray:
    """0 project area, 1 property, 2 surroundings, for points (the project area wins)."""
    out = np.full(len(xy), 2, np.int8)
    if prop is not None:
        out[shapely.contains_xy(prop, xy[:, 0], xy[:, 1])] = 1
    if fine is not None:
        out[shapely.contains_xy(fine, xy[:, 0], xy[:, 1])] = 0
    return out


def _triangulate(poly):
    """A polygon (with holes) as triangles: (xy (k, 2), triangles (m, 3)). PythonCDT, exact."""
    import pythoncdt as cdt

    rings = [poly.exterior, *poly.interiors]
    pts, edges = [], []
    for ring in rings:
        c = np.asarray(ring.coords, float)[:-1, :2]
        start = len(pts)
        pts.extend(c.tolist())
        edges += [(start + i, start + (i + 1) % len(c)) for i in range(len(c))]
    xy = np.asarray(pts, float)
    xy, inv = np.unique(np.round(xy, 9), axis=0, return_inverse=True)
    inv = inv.ravel()
    e = np.array([(inv[i], inv[j]) for i, j in edges if inv[i] != inv[j]], np.uint32)
    if len(xy) < 3 or not len(e):
        return xy, np.zeros((0, 3), np.int64)
    t = cdt.Triangulation(cdt.VertexInsertionOrder.AS_PROVIDED, cdt.IntersectingConstraintEdges.TRY_RESOLVE, 0.0)
    t.insert_vertices(np.ascontiguousarray(xy))
    t.insert_edges(cdt_edges(e))  # (0.105.32: the type Windows takes too)
    t.erase_outer_triangles_and_holes()
    v = t.vertices_array()
    xy = np.column_stack([v["x"], v["y"]])
    return xy, t.triangles_array()["vertices"].astype(np.int64)


def near_boxes(tv, geom, pad: float = 0.0) -> np.ndarray:
    """Which triangles ((n, 3, ≥2) corners) have their bounding box, grown by pad, touching geom
    (a line or polygon, local): those it may cross or come within pad of. One spatial-index query
    of geom cut into short pieces (Fen 261202: an exact distance from every triangle to a detailed
    outline took 22 s of a 37 s phase switch in Blender)."""
    if not len(tv) or geom is None or geom.is_empty:
        return np.zeros(len(tv), bool)
    pieces = _pieces(geom)
    if pieces is None:
        return np.zeros(len(tv), bool)
    lo, hi = tv[:, :, :2].min(axis=1) - pad, tv[:, :, :2].max(axis=1) + pad
    boxes = shapely.box(lo[:, 0], lo[:, 1], hi[:, 0], hi[:, 1])
    hit = shapely.STRtree(pieces).query(boxes, predicate="intersects")[0]
    out = np.zeros(len(tv), bool)
    out[hit] = True
    if geom.geom_type.endswith("Polygon"):  # (a triangle wholly inside a polygon is near it too)
        cent = tv[:, :, :2].mean(axis=1)
        out |= shapely.intersects_xy(geom, cent[:, 0], cent[:, 1])
    return out


def _pieces(geom):
    """geom's lines cut into their single segments (a spatial index of them answers "near?" fast)."""
    g = geom.boundary if geom.geom_type.endswith("Polygon") else geom
    coords = [
        np.asarray(x.coords)[:, :2] for x in shapely.get_parts(g) if x.geom_type in ("LineString", "LinearRing")
    ]
    coords = [c for c in coords if len(c) > 1]
    if not coords:
        return None
    return shapely.linestrings(np.concatenate([np.stack([c[:-1], c[1:]], axis=1) for c in coords]))


def near_points(xy, geom, tol) -> np.ndarray:
    """Which points ((n, 2)) are within tol of geom's lines: one spatial-index query (as near_boxes)."""
    out = np.zeros(len(xy), bool)
    pieces = _pieces(geom) if geom is not None and not geom.is_empty else None
    if pieces is None or not len(xy):
        return out
    hit = shapely.STRtree(pieces).query(shapely.points(xy), predicate="dwithin", distance=tol)[0]
    out[hit] = True
    return out


class MeshHeights:
    """Heights of a triangle mesh at any points (barycentric, from the triangle each falls in):
    how a coarser surface takes a finer one's heights along the seam where they meet. Only the
    triangles near `near` (a shapely geometry, local) are kept, so a big mesh stays quick."""

    def __init__(self, verts, tris, near=None, reach=0.0):
        tv = np.asarray(verts, float)[np.asarray(tris, np.int64)] if len(tris) else np.zeros((0, 3, 3))
        self.spacing = 0.0  # the finer surface's typical edge near the seam: how closely to follow it
        if near is not None and not near.is_empty and len(tv):
            tv = tv[near_boxes(tv, near, reach)]
        if len(tv):
            edges = np.hypot(*(tv[:, [1, 2, 0], :2] - tv[:, :, :2]).transpose(2, 0, 1))
            self.spacing = float(np.median(edges))
        self.tv = tv
        self.tree = shapely.STRtree(shapely.polygons(tv[:, :, :2])) if len(tv) else None

    def __call__(self, xy) -> np.ndarray:
        """Heights at (n, 2) points; NaN where the mesh doesn't reach."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        z = np.full(len(xy), np.nan)
        if self.tree is None or not len(xy):
            return z
        pi, ti = self.tree.query(shapely.points(xy), predicate="intersects")
        if not len(pi):
            return z
        ok, zz = self._at(ti, xy[pi])
        z[pi[ok]] = zz[ok]  # (a point on an edge shared by two triangles: either, the same height)
        return z

    def points_on(self, lines, tol: float = 1e-3) -> np.ndarray:
        """The mesh's own corners that lie on `lines` (a shapely geometry): (n, 2), each once."""
        if not len(self.tv) or lines is None or lines.is_empty:
            return np.zeros((0, 2))
        pts = np.unique(np.round(self.tv[:, :, :2].reshape(-1, 2), 6), axis=0)
        return pts[near_points(pts, lines, tol)]

    def nearby(self, xy, reach) -> np.ndarray:
        """Heights at (n, 2) points, each from the mesh's nearest point within `reach` (the mesh's own height where it
        reaches); NaN farther off. 0.58.0: a seam skirt's points just past the edge of a section's ground take the
        height at its edge, so the cut through the skirt is not half way down to where it hung."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        z = self(xy)
        gap = np.flatnonzero(~np.isfinite(z))
        if self.tree is None or not len(gap) or reach <= 0:
            return z
        pts = shapely.points(xy[gap])
        pi, ti = self.tree.query_nearest(pts, max_distance=float(reach), all_matches=False)
        if not len(pi):
            return z
        tri = shapely.polygons(self.tv[ti, :, :2])
        near = shapely.get_coordinates(shapely.get_point(shapely.shortest_line(pts[pi], tri), 1))
        ok, zz = self._at(ti, near)
        z[gap[pi[ok]]] = zz[ok]
        return z

    def _at(self, ti, p):
        """Each point's height on its triangle's plane: (whether the triangle has one, the heights)."""
        a, b, c = self.tv[ti, 0], self.tv[ti, 1], self.tv[ti, 2]
        den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        ok = np.abs(den) > 1e-12
        den = np.where(ok, den, 1.0)
        w1 = ((b[:, 1] - c[:, 1]) * (p[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[:, 1] - c[:, 1])) / den
        w2 = ((c[:, 1] - a[:, 1]) * (p[:, 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[:, 1] - c[:, 1])) / den
        return ok, w1 * a[:, 2] + w2 * b[:, 2] + (1 - w1 - w2) * c[:, 2]


def unique_rows(pairs, return_counts=False):
    """np.unique(pairs, axis=0) for (n, 2) non-negative integers, as one number each (0.63.0: several times quicker;
    the same rows, in the same order)."""
    pairs = np.asarray(pairs, np.int64).reshape(-1, 2)
    if not len(pairs):
        empty = pairs[:0]
        return (empty, np.zeros(0, np.int64)) if return_counts else empty
    lo = pairs.min(axis=0)
    p = pairs - lo
    m = int(p[:, 1].max()) + 1
    got = np.unique(p[:, 0] * m + p[:, 1], return_counts=return_counts)
    code, count = got if return_counts else (got, None)
    rows = np.column_stack([code // m, code % m]) + lo
    return (rows, count) if return_counts else rows


def edges_once(edges) -> np.ndarray:
    """The edges (n, 2 vertex indices, either way round) that only one face has: a mesh's own outline."""
    e = np.sort(np.asarray(edges, np.int64).reshape(-1, 2), axis=1)
    rows, count = unique_rows(e, return_counts=True)
    return rows[count == 1]


def clip_mesh(verts, tris, region, seams=None, skirt=0.0, heights=None):
    """A mesh cut exactly to a region (shapely polygon, local): triangles inside kept, those across
    its edge cut along it, the rest left out (0.10.0, Fen: zones drawn over each other at their
    seams). Heights of the cut pieces from their triangle's plane. Along the parts of its edge on
    `seams` (where it meets another surface) a skirt hangs `skirt` down, so a step in height between
    the two isn't a slit. With `heights` (MeshHeights of the finer surface across the seam), the
    corners along the seam take that surface's heights, so the two meet instead of standing a step
    apart (Fen 261123: a dark wedge where graded tiles met the coarser terrain: the skirt showing
    through a step as big as the coarser surface's tolerance). Returns (verts, tris, how many are
    surface triangles: the skirts follow)."""
    if region is None or region.is_empty or not len(tris):
        return verts[:0], tris[:0], 0
    if heights is not None and heights.spacing > 0 and seams is not None and not seams.is_empty:
        # points along the seam as close as the finer surface's own, so the edge can follow it
        # between this mesh's corners too (not only meet it at them)
        region = shapely.segmentize(region, heights.spacing)
        # 0.88.0 (Fen 261217, 0.86: "a triangle out to the side that missing from the terrain"): and every point the
        # finer surface itself has on the seam. Its typical edge alone was enough while graded tiles were dense
        # all over; meshed once their triangles are large and their outline keeps all its points, so an edge given
        # a point only every typical triangle stepped over some of them and a slit opened between the two
        own = heights.points_on(seams)
        if len(own):
            region = shapely.snap(region, shapely.multipoints(own), 1e-3)
    shapely.prepare(region)
    vin = shapely.intersects_xy(region, verts[:, 0], verts[:, 1])  # (a corner on its edge counts as in)
    tv = verts[tris]
    all_in, none_in = vin[tris].all(axis=1), ~vin[tris].any(axis=1)
    cross = ~all_in & ~none_in
    # a triangle with every corner on one side can still be crossed by the edge (a narrow zone, a corner)
    edge = region.boundary
    cent = tv[:, :, :2].mean(axis=1)
    near = np.nonzero(~cross)[0]
    near = near[near_boxes(tv[near], edge)]
    if len(near):
        polys = shapely.polygons(tv[near][:, :, :2])
        cross[near[shapely.intersects(polys, edge) & ~shapely.touches(polys, edge)]] = True
    # every corner on its edge (a notch): which side is the triangle's middle on (0.10.0, Fen's file)
    mid_in = shapely.intersects_xy(region, cent[:, 0], cent[:, 1])
    cross |= (all_in & ~mid_in) | (none_in & mid_in)
    if heights is not None and heights.spacing > 0:  # a side lying along the seam: cut too (densified)
        on_edge = near_points(verts[:, :2], edge, 1e-6)
        cross |= all_in & (on_edge[tris].sum(axis=1) >= 2)
    keep = all_in & ~cross
    used = np.unique(tris[keep])
    remap = -np.ones(len(verts), np.int64)
    remap[used] = np.arange(len(used))
    out_v, out_t, n = [verts[used]], [remap[tris[keep]]], len(used)
    idx = np.nonzero(cross)[0]
    if len(idx):
        pieces = shapely.intersection(shapely.polygons(tv[idx][:, :, :2]), region)
        for k, piece in zip(idx, pieces):
            a, b, c = tv[k]
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-12:
                continue
            for poly in shapely.get_parts(piece):
                if poly.geom_type != "Polygon" or poly.area < 1e-9:
                    continue
                xy, tt = _triangulate(poly)
                if not len(tt):
                    continue
                w1 = ((b[1] - c[1]) * (xy[:, 0] - c[0]) + (c[0] - b[0]) * (xy[:, 1] - c[1])) / den
                w2 = ((c[1] - a[1]) * (xy[:, 0] - c[0]) + (a[0] - c[0]) * (xy[:, 1] - c[1])) / den
                z = w1 * a[2] + w2 * b[2] + (1 - w1 - w2) * c[2]
                out_v.append(np.column_stack([xy, z]))
                out_t.append(tt + n)
                n += len(xy)
    v, t = np.vstack(out_v), np.vstack(out_t)
    n_surface = len(t)
    if skirt > 0 and seams is not None and not seams.is_empty and len(t):
        outer = edges_once(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]))  # the mesh's own edges
        mid = v[outer][:, :, :2].mean(axis=1)
        on = near_points(mid, seams, 1e-4)
        se = outer[on]
        if len(se) and heights is not None:  # meet the finer surface along the seam (Fen 261123)
            at = np.unique(se.ravel())
            z = heights(v[at, :2])
            ok = np.isfinite(z)
            v = v.copy()
            v[at[ok], 2] = z[ok]
        if len(se):
            low = v[se.ravel()].copy()
            depth = np.full(len(se), float(skirt))
            if heights is not None:  # only as deep as the two surfaces can part along each edge
                depth = _seam_depths(v, se, heights, skirt)
            low[:, 2] -= np.repeat(depth, 2)
            base = len(v)
            i0, i1 = se[:, 0], se[:, 1]
            j0, j1 = base + 2 * np.arange(len(se)), base + 2 * np.arange(len(se)) + 1
            v = np.vstack([v, low])
            t = np.vstack([t, np.column_stack([i0, i1, j1]), np.column_stack([i0, j1, j0])])
    return v, t, n_surface


SEAM_SAMPLES = 8  # points along a seam edge where the finer surface is compared
SEAM_MARGIN = 1 / 200  # of the full skirt (0.1 ft of 20 ft), added to the widest parting along an edge


def _seam_depths(v, se, heights, skirt):
    """Each seam edge's skirt depth (Fen 261130: 20 ft skirts showed hanging below the terrain along
    every zone boundary): its ends already sit on the finer surface, so the two only part between
    them, by as much as the finer one bends away from the straight edge. That much and a margin,
    never more than `skirt` (where the finer surface can't be read, `skirt`)."""
    a, b = v[se[:, 0]], v[se[:, 1]]
    f = np.linspace(0.0, 1.0, SEAM_SAMPLES + 2)[1:-1]
    pts = a[:, None, :] + (b - a)[:, None, :] * f[None, :, None]  # (edges, samples, 3)
    flat = pts[:, :, :2].reshape(-1, 2)
    z = np.asarray(heights(flat), float)
    # a point on the very seam can fall a hair outside the finer surface's triangles: read a hair
    # to either side of the edge (Fen 261130: those took the full skirt, teeth below the terrain)
    d = (b - a)[:, :2]
    nrm = np.column_stack([-d[:, 1], d[:, 0]]) / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-12)[:, None]
    nrm = np.repeat(nrm, SEAM_SAMPLES, axis=0)
    for side in (1.0, -1.0):
        bad = ~np.isfinite(z)
        if not bad.any():
            break
        z[bad] = heights(flat[bad] + side * 1e-3 * nrm[bad])
    z = z.reshape(len(se), -1)
    part = np.abs(pts[:, :, 2] - z)
    part = np.where(np.isfinite(part), part, skirt)
    return np.minimum(part.max(axis=1) + SEAM_MARGIN * skirt, skirt)


def resize_skirts(v, t, n_surface, heights, skirt):
    """A mesh's skirts (the triangles after n_surface, two per seam edge as clip_mesh makes them)
    made only as deep as the surfaces part along each edge (_seam_depths)."""
    sk = t[n_surface:]
    if not len(sk):
        return v
    half = len(sk) // 2  # (clip_mesh puts every edge's (i0, i1, j1) first, then every (i0, j1, j0))
    first, second = sk[:half], sk[half:]
    se = first[:, :2]
    depth = _seam_depths(v, se, heights, skirt)
    v = v.copy()
    v[first[:, 2], 2] = v[se[:, 1], 2] - depth
    v[second[:, 2], 2] = v[se[:, 0], 2] - depth
    return v


def _surfaces(meshes: dict, own: dict):
    """The surface triangles (no skirts) of several zones' meshes, as one mesh: (verts, tris)."""
    vs, ts, n = [], [], 0
    for part, (v, t) in meshes.items():
        vs.append(v)
        ts.append(t[: own.get(part, len(t))] + n)
        n += len(v)
    return (np.vstack(vs), np.vstack(ts)) if vs else (np.zeros((0, 3)), np.zeros((0, 3), np.int64))


def _zone_regions(verts, fine, prop):
    """Each zone's region within the mesh's extent: the project area, the property less it, the rest."""
    whole = shapely.box(*verts[:, :2].min(axis=0), *verts[:, :2].max(axis=0)).buffer(1.0, join_style="mitre")
    inner = fine if prop is None else (prop if fine is None else prop.union(fine))
    return {
        "project": fine.intersection(whole) if fine is not None else None,
        "property": None if prop is None else (prop if fine is None else prop.difference(fine)).intersection(whole),
        "background": whole.difference(inner) if inner is not None else whole,
    }


def _zone_part(part, verts, tris, fine, prop, skirt, heights=None):
    """One zone's share of a mesh, cut exactly at the zone's edge (0.10.0, Fen: with Draft's coarse
    meshes the zones overlapped at their seams, the coarser one showing over the finer; before,
    0.9.2's cut by triangle middles left holes). Skirts hang along the seams; with heights (the
    finer zones' surfaces), its seam corners take theirs. Returns (verts, tris, how many are
    surface triangles)."""
    regions = _zone_regions(verts, fine, prop)
    seams = shapely.union_all([g.boundary for g in (fine, prop) if g is not None]) if (fine or prop) else None
    return clip_mesh(verts, tris, regions[part], seams, skirt, heights)


def footprint(pts, tris):
    """The ground a mesh covers, as a polygon (from its edges used by one triangle only)."""
    if not len(tris):
        return shapely.Polygon()
    outer = edges_once(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]))
    lines = shapely.linestrings(pts[outer][:, :, :2])
    polys = shapely.get_parts(shapely.polygonize(lines))
    if len(polys) > 1:  # only the faces the mesh covers: a ring of tiles round one left as it was
        # is also a face (Fen 261130: that tile went missing, cut out of the terrain round them)
        tri = shapely.polygons(pts[tris][:, :, :2])
        inside = shapely.point_on_surface(polys)
        hit = shapely.STRtree(tri).query(inside, predicate="intersects")
        polys = polys[np.unique(hit[0])] if hit.size else polys[:0]
    return shapely.make_valid(shapely.union_all(polys)) if len(polys) else shapely.Polygon()


def around(verts, tris, cut, skirt, heights=None):
    """A mesh with a region cut out exactly, a skirt hanging along the cut (0.10.0); with heights
    (MeshHeights of what fills the cut: the graded tiles), the corners along the cut meet it
    (Fen 261123). (verts, tris)"""
    if cut is None or cut.is_empty or not len(tris):
        return verts, tris
    whole = shapely.box(*verts[:, :2].min(axis=0), *verts[:, :2].max(axis=0)).buffer(1.0, join_style="mitre")
    v, t, _n = clip_mesh(verts, tris, whole.difference(cut), cut.boundary, skirt, heights)
    return v, t


def around_tiles(verts, tris, tiles, size, skirt):
    """The project area's mesh with the graded tiles' squares cut out exactly, a skirt along their
    edges (0.10.0: before, the coarse triangles along a tile's edge were kept whole and showed over
    the tile). Blender cuts round the tiles' own outline (`around` with `footprint`). (verts, tris)"""
    tiles = {tuple(k) for k in tiles}
    if not tiles:
        return verts, tris
    squares = shapely.union_all([shapely.box(i * size, j * size, (i + 1) * size, (j + 1) * size) for i, j in tiles])
    return around(verts, tris, squares, skirt)


class BackgroundTerrain:
    """The DEM beyond the tiles as regular-grid meshes, one per zone, with their contours."""

    MAX_POINTS = 600_000  # keeps the first build to a few seconds and the meshes light
    MAX_GRID = 2_400_000  # the most points a zone's grid may have, however tight its tolerance
    VERSION = 8  # 0.18.5: the finest zone's skirts sized right (7, 0.18.4: skirts only as deep as the
    # surfaces part; 6, 0.11: a coarser zone's seam takes the finer one's heights; 5, 0.10.0: cut exactly)
    STRIDES = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64)

    def __init__(self, project, cache_dir=None, max_points=None, spacing=None, precision=None, property_region=None):
        """spacing: {part: every N-th DEM point (0: automatic)} (before 0.9.0); precision: {part:
        {"tolerance", "mesh"}} (ridge_core.terrain_display, Fen 0.9.0), which wins; property_region:
        the property as this mode draws it (its own buffer), else the zones'."""
        self.project = project
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.max_points = int(max_points or self.MAX_POINTS)
        self.spacing = {k: int(v) for k, v in (spacing or {}).items()}
        self.precision = {k: dict(v) for k, v in (precision or {}).items()}
        self.property_region = property_region
        self.ref = survey.reference(project) or {}
        self.why = ""
        self.notes = {}  # {part: why it is drawn coarser than asked} (said in the panel)
        self.own_triangles = {}  # {part: how many of its triangles are surface (then the seam skirts)}
        self._reader = None

    # ------------------------------------------------------------------ availability

    @property
    def reader(self):
        if self._reader is None:
            path = survey.locate_dem(self.project)
            if path is None:
                self.why = "the DEM wasn't found next to the IFC (or it changed)"
                return None
            try:
                self._reader = survey.DemReader(path)
            except ImportError as e:
                self.why = f"the DEM can't be read here ({e})"
        return self._reader

    @property
    def available(self) -> bool:
        z = zones.get(self.project)
        if z["all_fine"] or z["property"] is None and z["project_area"] is None:
            self.why = "no zones: the whole site is at full accuracy"
            return False
        return bool(self.ref) and self.reader is not None

    # ------------------------------------------------------------------ the grid

    def stride(self, part=None) -> int:
        """Every how many DEM points the grid takes: from the part's tolerance (the coarsest grid
        within it), else its own spacing, else automatic (the whole window within max_points)."""
        _c, _r, ncols, nrows = json.loads(self.ref["Window"])
        if part and part in self.precision:
            return self.stride_for(float(self.precision[part]["tolerance"]), part)
        own = self.spacing.get(part, 0) if part else 0
        if own > 0:
            return own
        return max(1, int(np.ceil(np.sqrt(ncols * nrows / self.max_points))))

    def mesh_type(self, part) -> str:
        return (self.precision.get(part) or {}).get("mesh", "grid")

    # (0.79.0: Quality TIN drawn as a TIN here; 0.81.0: so are Triangular lattice and Isotropic adaptive, for the
    # property and surroundings drawn from the whole DEM window at once)
    TINS = ("triangles", "quality", "smoothed", "lidar", "lattice", "isotropic")

    def smoothing(self, part) -> float:
        """A zone's smoothing (0.79.0: an amount for any mesh; a 0.77 "smoothed" zone's width)."""
        d = self.precision.get(part) or {}
        try:
            return max(0.0, float(d.get("smoothing") or d.get("smooth") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    def stride_for(self, tolerance: float, part=None) -> int:
        """The coarsest grid (every N-th DEM point) whose heights stay within tolerance of the DEM
        (99.5% of points: a lone spike doesn't make the whole zone heavy), no more than MAX_GRID
        points over the window."""
        _c, _r, ncols, nrows = json.loads(self.ref["Window"])
        least = max(1, int(np.ceil(np.sqrt(ncols * nrows / self.MAX_GRID))))
        errors = self.stride_errors()
        best = 1
        for s in self.STRIDES:
            if errors.get(s, np.inf) <= tolerance:
                best = s
        if best < least and part:
            self.notes[part] = f"every {least} DEM points, not {best} (kept light)"
        return max(best, least)

    def stride_errors(self) -> dict:
        """{stride: height error (99.5th percentile) of a grid at every stride-th DEM point,
        between its points}, worked out once per DEM and cached."""
        if getattr(self, "_errors", None) is not None:
            return self._errors
        path = None
        if self.cache_dir is not None:
            win = hashlib.sha1(str(self.ref.get("Window")).encode()).hexdigest()[:8]
            path = self.cache_dir / f"background-errors-{str(self.ref.get('SHA256', ''))[:16]}-{win}.json"
            try:
                self._errors = {int(k): float(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
                return self._errors
            except (OSError, ValueError):
                pass
        z = np.asarray(self._full_reader(), float)
        rng = np.random.default_rng(0)
        out = {1: 0.0}
        h, w = z.shape
        for s in self.STRIDES[1:]:
            if h < 2 * s or w < 2 * s:
                break
            n = 200_000
            r = rng.uniform(0, (h - 1) // s * s, n)
            c = rng.uniform(0, (w - 1) // s * s, n)
            ri, ci = np.round(r).astype(int), np.round(c).astype(int)
            r0, c0 = (ri // s) * s, (ci // s) * s
            r1, c1 = np.minimum(r0 + s, h - 1), np.minimum(c0 + s, w - 1)
            fr, fc = (ri - r0) / s, (ci - c0) / s
            est = (z[r0, c0] * (1 - fr) * (1 - fc) + z[r0, c1] * (1 - fr) * fc + z[r1, c0] * fr * (1 - fc)
                   + z[r1, c1] * fr * fc)  # fmt: skip
            err = np.abs(est - z[ri, ci])
            err = err[np.isfinite(err)]
            out[s] = float(np.percentile(err, 99.5)) if len(err) else np.inf
        self._errors = out
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(out), encoding="utf-8")
            except OSError:
                pass
        return out

    def key(self) -> str:
        z = zones.get(self.project)
        h = hashlib.sha1()
        strides = [self.stride(p) for p in PARTS]
        meshes = [(self.mesh_type(p), (self.precision.get(p) or {}).get("tolerance")) for p in PARTS]
        # (0.77.0: a smoothed TIN's width; the lidar points chosen)
        meshes += [self.smoothing(p) for p in PARTS]  # (0.79.0: an amount for any mesh)
        if any(self.mesh_type(p) == "lidar" for p in PARTS):
            from . import terrain_display

            cloud = terrain_display.lidar_cloud(self.project)
            meshes.append(cloud.GlobalId if cloud is not None else "")
        h.update(
            json.dumps(
                [
                    self.VERSION,
                    self.ref.get("SHA256"),
                    self.ref.get("Window"),
                    strides,
                    meshes,
                    self.project.origin,
                    self.project.map_scale,
                ],
                default=str,
            ).encode()
        )
        prop = self.property_region if self.property_region is not None else zones.property_area(z)
        for g in (zones.fine_region(self.project), prop):
            h.update(b"-" if g is None else shapely.to_wkb(shapely.set_precision(g, 0.01)))
        return h.hexdigest()[:16]

    def _read_strided(self, s=None):
        """The DEM window at every s-th point (read in strips, never all at once)."""
        col, row, ncols, nrows = json.loads(self.ref["Window"])
        s = s or self.stride()
        rows = []
        strip = 256 * s
        for r0 in range(0, nrows, strip):
            n = min(strip, nrows - r0)
            z = self.reader.read(col, row + r0, ncols, n)
            rows.append(z[(-r0) % s :: s, ::s] if r0 % s else z[::s, ::s])
        return np.vstack(rows), s

    def meshes(self, progress=None) -> dict:
        """{part: (verts local (n, 3), triangles (m, 3))} for "project", "property" and
        "background", each at its own spacing."""
        cached = self._load("mesh")
        if cached is not None:
            return cached
        out = {}
        grids = {}
        fine = zones.fine_region(self.project)
        prop = self.property_region if self.property_region is not None else zones.property_area(
            zones.get(self.project))  # fmt: skip
        for part in PARTS:
            width = self.smoothing(part)
            if self.mesh_type(part) in self.TINS:  # (0.77.0: the TIN meshes)
                tol = float(self.precision[part]["tolerance"])
                kind = "lidar" if self.mesh_type(part) == "lidar" else "triangles"
                gk = ("tri", tol, kind, width)
                if gk not in grids:
                    if progress:
                        progress(0.1, "Simplifying the DEM for the terrain (once; cached after)")
                    grids[gk] = self._triangles(tol, kind, width)
                verts, tris = grids[gk]
            else:
                s = self.stride(part)  # (Grid and Coarse grid: as coarse as the tolerance allows)
                fit = self.mesh_type(part) == "grid_fit"  # (0.81.0: each square split along its more level diagonal)
                if (s, width, fit) not in grids:
                    if progress:
                        progress(0.1, "Reading the DEM for the terrain grid (once; cached after)")
                    grids[(s, width, fit)] = self._grid(s, width, fit=fit)
                verts, tris = grids[(s, width, fit)]
            # the finer zones already built (project, then property): the seams take their heights
            # (Fen 261123: steps as big as the coarser zone's tolerance showed its skirt)
            heights = None
            seams = shapely.union_all([g.boundary for g in (fine, prop) if g is not None])
            if out and not seams.is_empty:
                fv, ft = _surfaces(out, self.own_triangles)
                heights = MeshHeights(fv, ft, near=seams, reach=self.skirt())
            v, t, n_own = _zone_part(part, verts, tris, fine, prop, self.skirt(), heights)
            out[part] = (v, t)
            self.own_triangles[part] = n_own
        # the finest zone had no neighbour built to compare with: its skirts against the others now
        first = next(iter(out), None)
        others = {k: m for k, m in out.items() if k != first}
        if first is not None and others:
            fv, ft = _surfaces(others, self.own_triangles)
            v, t = out[first]
            sk = t[self.own_triangles[first] :]
            tops = sk[: len(sk) // 2, :2].ravel()  # (every edge's top corners: see resize_skirts)
            if len(tops):
                near = shapely.multipoints(v[tops, :2])
                heights = MeshHeights(fv, ft, near=near, reach=self.skirt())
                out[first] = (resize_skirts(v, t, self.own_triangles[first], heights, self.skirt()), t)
        arrays = {f"{k}_{n}": v for k, (vv, tt) in out.items() for n, v in (("v", vv), ("t", tt))}
        arrays.update({f"{k}_n": np.array([self.own_triangles[k]]) for k in out})
        self._save("mesh", arrays)
        return out

    def skirt(self) -> float:
        """How far the skirts along the zones' seams hang: twice the largest tolerance, at least 1 ft
        (the most two neighboring surfaces can differ there)."""
        tol = max(float(self.precision.get(p, {}).get("tolerance") or 0.0) for p in PARTS)
        return max(2.0 * tol, 1.0 * 0.3048 / self.project.length_unit.metres)

    def _grid(self, s, width=0.0, fit=False):
        """The whole DEM window as an even mesh at every s-th point: (verts, triangles); smoothed first by
        `width` (0.79.0)."""
        if width > 0:
            z = self._source_z("grid", width)[::s, ::s]
        else:
            z, s = self._read_strided(s)
        col, row, _nc, _nr = json.loads(self.ref["Window"])
        x0, dx, _, y0, _, dy = self.project.local_gt(self.reader.geotransform)  # local cells (0.11.1)
        oe, on, oh = self.project.local_origin
        nrows, ncols = z.shape
        jj, ii = np.meshgrid(np.arange(ncols), np.arange(nrows))
        x = x0 + (col + jj * s + 0.5) * dx - oe
        y = y0 + (row + ii * s + 0.5) * dy - on
        verts = np.column_stack([x.ravel(), y.ravel(), z.ravel() - oh])
        idx = np.arange(nrows * ncols).reshape(nrows, ncols)
        ok = np.isfinite(z)
        q = ok[:-1, :-1] & ok[:-1, 1:] & ok[1:, :-1] & ok[1:, 1:]
        a, b, c, d = idx[:-1, :-1][q], idx[:-1, 1:][q], idx[1:, :-1][q], idx[1:, 1:][q]
        if fit:  # (0.81.0) along the diagonal whose ends differ least in height
            zf = np.where(ok, z, 0.0)
            ad = (np.abs(zf[:-1, :-1] - zf[1:, 1:]) < np.abs(zf[:-1, 1:] - zf[1:, :-1]) - 1e-9)[q]
            tris = np.vstack([
                np.column_stack([a[~ad], c[~ad], b[~ad]]), np.column_stack([b[~ad], c[~ad], d[~ad]]),
                np.column_stack([a[ad], c[ad], d[ad]]), np.column_stack([a[ad], d[ad], b[ad]]),
            ])  # fmt: skip
        else:
            tris = np.vstack([np.column_stack([a, c, b]), np.column_stack([b, c, d])])
        if dx * dy > 0:  # keep triangles counter-clockwise seen from above
            tris = tris[:, ::-1]
        return verts, tris

    def coarsened(self) -> np.ndarray:
        """The DEM window at full size, each zone taken from a grid as coarse as its tolerance
        allows (bilinear between its points): what QGIS draws and makes contours from in Draft
        (Fen 0.9.0: "making the draft tolerances super high did not change the background or
        contours at all in QGIS")."""
        z = np.asarray(self._full_reader(), float)
        h, w = z.shape
        out = z.copy()
        col, row, _nc, _nr = json.loads(self.ref["Window"])
        x0, dx, _, y0, _, dy = self.project.local_gt(self.reader.geotransform)  # local cells (0.11.1)
        oe, on, _oh = self.project.local_origin
        cx = x0 + (col + np.arange(w) + 0.5) * dx - oe
        cy = y0 + (row + np.arange(h) + 0.5) * dy - on
        fine = zones.fine_region(self.project)
        prop = self.property_region if self.property_region is not None else zones.property_area(
            zones.get(self.project))  # fmt: skip
        xx, yy = np.meshgrid(cx, cy)
        part = np.full((h, w), 2, np.int8)  # 0 project area, 1 property, 2 surroundings
        if prop is not None:
            part[shapely.contains_xy(prop, xx, yy)] = 1
        if fine is not None:
            part[shapely.contains_xy(fine, xx, yy)] = 0
        for i, name in enumerate(PARTS):
            s = self.stride(name)
            sel = part == i
            if s <= 1 or not sel.any():
                continue
            rows = np.arange(0, h, s)
            cols = np.arange(0, w, s)
            if rows[-1] != h - 1:
                rows = np.append(rows, h - 1)
            if cols[-1] != w - 1:
                cols = np.append(cols, w - 1)
            coarse = z[np.ix_(rows, cols)]
            ri = np.clip(np.searchsorted(rows, np.arange(h), side="right") - 1, 0, len(rows) - 2)
            ci = np.clip(np.searchsorted(cols, np.arange(w), side="right") - 1, 0, len(cols) - 2)
            fr = ((np.arange(h) - rows[ri]) / (rows[ri + 1] - rows[ri]))[:, None]
            fc = ((np.arange(w) - cols[ci]) / (cols[ci + 1] - cols[ci]))[None, :]
            a, b = coarse[ri][:, ci], coarse[ri][:, ci + 1]
            c, d = coarse[ri + 1][:, ci], coarse[ri + 1][:, ci + 1]
            up = a * (1 - fr) * (1 - fc) + b * (1 - fr) * fc + c * fr * (1 - fc) + d * fr * fc
            out[sel] = np.where(np.isfinite(up[sel]), up[sel], z[sel])
        return out

    def _source_z(self, kind, width) -> np.ndarray:
        """The window's heights at every DEM cell: the DEM, or a cloud's ground points (lidar), smoothed by
        `width` (0.79.0: any mesh)."""
        z = np.asarray(self._full_reader(), np.float32)
        if kind != "lidar" and width <= 0:
            return z
        from . import groundsource, terrain_display

        cloud = terrain_display.lidar_cloud(self.project) if kind == "lidar" else None
        try:
            src = groundsource.GroundSource(self.project, self.reader, "lidar" if kind == "lidar" else "grid",
                                            width, cloud)  # fmt: skip
            col, row, ncols, nrows = json.loads(self.ref["Window"])
            z = np.asarray(src.read(col, row, ncols, nrows), np.float32)
            if src.notes:
                self.notes[kind] = "; ".join(src.notes)
        except groundsource.LidarMissing as e:  # (said: drawn from the DEM)
            self.notes[kind] = f"{e}: drawn from the DEM"
        return z

    def _triangles(self, tolerance, kind="triangles", width=0.0):
        """The whole DEM window simplified to a tolerance (Delatin): (verts, triangles); kind "smoothed" the DEM
        smoothed first, "lidar" a cloud's ground points read at the DEM's cells (0.77.0, groundsource). Without
        pydelatin here, a grid within the tolerance instead (said in the notes)."""
        if survey._delatin() is None:
            self.notes["triangles"] = "pydelatin isn't installed here: drawn as a grid"
            return self._grid(self.stride_for(tolerance))
        z = self._source_z(kind, width)
        bad = ~np.isfinite(z)
        zf = z.copy()
        if bad.any():
            zf[bad] = np.nanmedian(z)
        tin = survey._delatin()(np.ascontiguousarray(zf), max_error=float(tolerance))
        cr, _how = survey._orient(np.asarray(tin.vertices, dtype=float), zf)
        if cr is None:
            return self._grid(self.stride_for(tolerance))
        cr = np.asarray(cr, np.int64)
        tris = np.asarray(tin.triangles, np.int64)
        if bad.any():
            tris = tris[~bad[cr[tris][:, :, 1], cr[tris][:, :, 0]].any(axis=1)]
        col, row, _nc, _nr = json.loads(self.ref["Window"])
        x0, dx, _, y0, _, dy = self.project.local_gt(self.reader.geotransform)  # local cells (0.11.1)
        oe, on, oh = self.project.local_origin
        x = x0 + (col + cr[:, 0] + 0.5) * dx - oe
        y = y0 + (row + cr[:, 1] + 0.5) * dy - on
        verts = np.column_stack([x, y, z[cr[:, 1], cr[:, 0]].astype(float) - oh])
        from .terrain import _ccw

        return verts, _ccw(verts, tris)

    def normals(self, verts) -> np.ndarray:
        """Unit normals of the DEM itself at these points (its slope from the full-detail grid):
        every terrain mesh shaded with them shades the same at a shared edge, so the seams
        between zones and tiles don't show (RDG report 0.8.6)."""
        window = json.loads(self.ref["Window"])
        gt = self.project.local_gt(self.reader.geotransform)  # local cells (0.11.1)
        h = abs(gt[1])
        xy = np.asarray(verts, float)[:, :2]
        z = self._full_reader()

        def at(d):
            return zones.bilinear(z, gt, window, self.project.local_origin, xy + d)

        dzdx = (at((h, 0.0)) - at((-h, 0.0))) / (2 * h)
        dzdy = (at((0.0, h)) - at((0.0, -h))) / (2 * h)
        n = np.column_stack([-dzdx, -dzdy, np.ones(len(xy))])
        n[~np.isfinite(n).all(axis=1)] = (0.0, 0.0, 1.0)
        return n / np.linalg.norm(n, axis=1)[:, None]

    def _full_reader(self):
        """The DEM window at full detail, read once (for normals)."""
        if getattr(self, "_full", None) is None:
            col, row, ncols, nrows = json.loads(self.ref["Window"])
            self._full = self.reader.read(col, row, ncols, nrows)
        return self._full

    def contours(self, step: float, progress=None) -> dict:
        """{part: (segments (n, 2, 3), levels (n,))} at this interval (cached per interval)."""
        tag = f"contours-{step:g}"
        cached = self._load(tag)
        if cached is not None:
            return cached
        out = {}
        for part, (v, t) in self.meshes(progress).items():  # (the seam skirts have no contours of their own)
            out[part] = contour_segments(
                v, t[: self.own_triangles.get(part, len(t))], step, snap=contours_mod.snap(self.project)
            )
        self._save(tag, {f"{k}_{n}": a for k, (seg, lev) in out.items() for n, a in (("s", seg), ("l", lev))})
        return out

    # ------------------------------------------------------------------ cache

    def _path(self, tag):
        return None if self.cache_dir is None else self.cache_dir / f"background-{self.key()}-{tag}.npz"

    def _load(self, tag):
        path = self._path(tag)
        if path is None or not path.exists():
            return None
        try:
            with np.load(path) as f:
                if tag == "mesh":
                    self.own_triangles = {k: int(f[f"{k}_n"][0]) for k in PARTS}
                    return {k: (f[f"{k}_v"], f[f"{k}_t"]) for k in PARTS}
                return {k: (f[f"{k}_s"], f[f"{k}_l"]) for k in PARTS}
        except Exception as ridge_error:  # a damaged cache file is rebuilt, never trusted
            ridge_log.caught(ridge_error, "background._load")
            return None

    def _save(self, tag, arrays):
        path = self._path(tag)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp.npz")
            np.savez_compressed(tmp, **arrays)
            tmp.replace(path)
        except OSError:
            pass  # display cache only: the next open works it out again
