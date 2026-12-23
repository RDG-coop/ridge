"""Existing terrain from a DEM, at any size.

The source DEM is the authoritative existing terrain. The IFC carries:
  * a reference to it (relative path, SHA-256, grid window), and
  * tiles of a TIN simplified to a vertical tolerance (default 0.25 ft), for
    other IFC software and for every Ridge host's derived data.

Build is streamed one row of tiles at a time, so memory does not grow with
site size. Each tile is simplified with Delatin (pydelatin) to the tolerance,
then every grid point along the tile's edges is restored, so tiles meet
neighbors (simplified or full resolution) without cracks.

Where you grade, proposed tiles are built at full DEM resolution from the DEM
itself (see full_res_tile), falling back to the IFC tile if the DEM is absent.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np
import shapely

from . import log as ridge_log
from .pset_cache import cached_pset
from .terrain import Tin, _ccw, write_tile
from .util import portable_rel

DEFAULT_TOLERANCE_FT = 0.25
ROUNDING_MARGIN = 0.0005  # coordinates are stored to 0.001; keep the tolerance promise after rounding


# ------------------------------------------------------------------ readers


class DemReader:
    """Windowed float reads with NaN for nodata.

    Backends, in order: GDAL (QGIS), rasterio, then tifffile (pure Python,
    bundled in Blender; memory-maps uncompressed GeoTIFFs, so windows are
    nearly free). tifffile cannot decode every compression (e.g. LZW without
    imagecodecs); then it raises ImportError and callers use the IFC tiles."""

    def __init__(self, path):
        self.path = str(path)
        for opener in (self._open_gdal, self._open_rasterio, self._open_tifffile):
            try:
                opener()
                return
            except ImportError:
                continue
        raise ImportError("no GeoTIFF reader available (GDAL, rasterio or tifffile)")

    def _open_gdal(self):
        from osgeo import gdal

        gdal.UseExceptions()
        self._ds = gdal.Open(self.path)
        self._kind = "gdal"
        self.width, self.height = self._ds.RasterXSize, self._ds.RasterYSize
        self.geotransform = tuple(self._ds.GetGeoTransform())
        self.nodata = self._ds.GetRasterBand(1).GetNoDataValue()

    def _open_rasterio(self):
        import rasterio

        self._ds = rasterio.open(self.path)
        self._kind = "rasterio"
        self.width, self.height = self._ds.width, self._ds.height
        t = self._ds.transform
        self.geotransform = (t.c, t.a, 0.0, t.f, 0.0, t.e)
        self.nodata = self._ds.nodata

    def _open_tifffile(self):
        import logging

        import tifffile

        # tifffile warns that GDAL's nodata text doesn't fit float32; Ridge reads that tag itself below
        logging.getLogger("tifffile").setLevel(logging.ERROR)

        with tifffile.TiffFile(self.path) as tf:
            page = tf.pages[0]
            tags = page.tags
            if "ModelPixelScaleTag" not in tags or "ModelTiepointTag" not in tags:
                raise ImportError("not a GeoTIFF that tifffile can georeference")
            sx, sy = tags["ModelPixelScaleTag"].value[:2]
            i, j, _k, x, y, _z = tags["ModelTiepointTag"].value[:6]
            nd = tags.get(42113)  # GDAL_NODATA, stored as text
            self.nodata = float(str(nd.value).strip("\x00 ")) if nd is not None else None
            self.height, self.width = page.shape[:2]
            compressed = page.compression != 1  # 1 = none
        self.geotransform = (x - i * sx, sx, 0.0, y + j * sy, 0.0, -sy)
        try:
            self._arr = tifffile.memmap(self.path, mode="r") if not compressed else None
        except ValueError:
            self._arr = None
        if self._arr is None:
            try:
                self._arr = tifffile.imread(self.path)  # compressed: decoded once
            except Exception as e:
                raise ImportError(f"tifffile cannot decode {self.path}: {e}") from e
        self._kind = "tifffile"

    def read(self, col, row, ncols, nrows) -> np.ndarray:
        """Read a window of the DEM as float, NaN for nodata."""
        if self._kind == "gdal":
            from osgeo import gdal

            raw = self._ds.GetRasterBand(1).ReadRaster(col, row, ncols, nrows, buf_type=gdal.GDT_Float32)
            z = np.frombuffer(raw, dtype=np.float32).reshape(nrows, ncols).astype(float)
        elif self._kind == "rasterio":
            from rasterio.windows import Window

            z = self._ds.read(1, window=Window(col, row, ncols, nrows)).astype(float)
        else:
            z = np.array(self._arr[row : row + nrows, col : col + ncols], dtype=float)
        if self.nodata is not None:
            z[z == np.float32(self.nodata)] = np.nan
        return z

    def window_for(self, bounds):
        """(col, row, ncols, nrows) of vertices covering bounds (xmin, ymin, xmax, ymax)."""
        x0, dx, _, y0, _, dy = self.geotransform
        xmin, ymin, xmax, ymax = bounds
        c0 = max(0, int(np.floor((xmin - x0) / dx)))
        c1 = min(self.width, int(np.ceil((xmax - x0) / dx)))
        r0 = max(0, int(np.floor((ymax - y0) / dy)))
        r1 = min(self.height, int(np.ceil((ymin - y0) / dy)))
        if c1 - c0 < 2 or r1 - r0 < 2:
            raise ValueError("the working area does not overlap the DEM")
        return c0, r0, c1 - c0, r1 - r0


_SHA_CACHE: dict = {}


def sha256(path) -> str:
    """SHA-256 of a file, remembered per (path, size, modification time) for the session."""
    st = os.stat(path)
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _SHA_CACHE:
        _SHA_CACHE[key] = _sha256(path)
    return _SHA_CACHE[key]


def _sha256(path) -> str:
    """SHA-256 of a file, read in chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ tile layout


@dataclass
class TileBlock:
    """A tile's vertex range within the DEM window."""

    key: tuple
    c0: int  # vertex column range within the window, inclusive
    c1: int
    r0: int
    r1: int


def _runs(tile_index: np.ndarray):
    """Contiguous runs of equal tile index over quads -> [(index, q_first, q_last)]."""
    out, start = [], 0
    for q in range(1, len(tile_index) + 1):
        if q == len(tile_index) or tile_index[q] != tile_index[start]:
            out.append((int(tile_index[start]), start, q - 1))
            start = q
    return out


def layout(window, geotransform, origin, tile_size):
    """Tile blocks for a vertex window. Each DEM quad belongs to the tile
    containing its center, so blocks share their edge vertices with neighbors.
    Returns (column runs, row runs) to combine into TileBlocks."""
    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = geotransform
    oe, on, _ = origin
    qx = x0 + (col + np.arange(ncols - 1) + 1.0) * dx - oe  # quad centres, local
    qy = y0 + (row + np.arange(nrows - 1) + 1.0) * dy - on
    ti = np.floor(qx / tile_size).astype(np.int64)
    tj = np.floor(qy / tile_size).astype(np.int64)
    return _runs(ti), _runs(tj)


# ------------------------------------------------------------------ simplification


def _delatin():
    try:
        from pydelatin import Delatin

        return Delatin
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "survey._delatin")
        return None


def full_grid(z) -> tuple[np.ndarray, np.ndarray]:
    """All grid points; two triangles per quad with all Site A valid.
    Returns (verts as (col, row) int, triangles)."""
    nrows, ncols = z.shape
    jj, ii = np.meshgrid(np.arange(ncols), np.arange(nrows))
    idx = np.arange(nrows * ncols).reshape(nrows, ncols)
    valid = np.isfinite(z)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    ok = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    tris = np.vstack([np.column_stack([a[ok], c[ok], b[ok]]), np.column_stack([b[ok], c[ok], d[ok]])])
    verts = np.column_stack([jj.ravel(), ii.ravel()])
    used = np.unique(tris)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    return verts[used], remap[tris]


def densify_border(verts: np.ndarray, tris: np.ndarray, ncols: int, nrows: int):
    """Insert every grid point along the block's four edges, splitting the
    triangle on each long border edge into a fan. verts are (col, row) ints."""
    index = {tuple(v): i for i, v in enumerate(map(tuple, verts.tolist()))}
    verts = [tuple(v) for v in verts.tolist()]

    def vid(p):
        if p not in index:
            index[p] = len(verts)
            verts.append(p)
        return index[p]

    def border_line(p, q):
        if p[0] == q[0] and p[0] in (0, ncols - 1):
            return True
        return p[1] == q[1] and p[1] in (0, nrows - 1)

    out, queue = [], [tuple(t) for t in tris.tolist()]
    while queue:
        t = queue.pop()
        split = False
        for k in range(3):
            a, b, w = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
            pa, pb = verts[a], verts[b]
            steps = max(abs(pb[0] - pa[0]), abs(pb[1] - pa[1]))
            if steps > 1 and border_line(pa, pb):
                sx = (pb[0] - pa[0]) // steps
                sy = (pb[1] - pa[1]) // steps
                chain = [a] + [vid((pa[0] + s * sx, pa[1] + s * sy)) for s in range(1, steps)] + [b]
                queue.extend((chain[m], chain[m + 1], w) for m in range(len(chain) - 1))
                split = True
                break
        if not split:
            out.append(t)
    return np.array(verts, dtype=np.int64), np.array(out, dtype=np.int64)


def tin_errors(verts: np.ndarray, tris: np.ndarray, z: np.ndarray, ref: np.ndarray | None = None) -> np.ndarray:
    """|TIN - ref| at every grid cell (ref: z itself unless given; 0.77.0: the DEM, for a TIN of another source).
    verts are integer (col, row), the TIN's heights z's. Vectorised barycentric rasterisation; cells outside the
    TIN are infinite."""
    ref = z if ref is None else ref
    p = verts.astype(float)
    a, b, c = p[tris[:, 0]], p[tris[:, 1]], p[tris[:, 2]]
    za, zb, zc = (z[verts[tris[:, k], 1], verts[tris[:, k], 0]] for k in range(3))
    lo = np.floor(np.minimum(np.minimum(a, b), c)).astype(np.int64)
    hi = np.ceil(np.maximum(np.maximum(a, b), c)).astype(np.int64)
    w = hi[:, 0] - lo[:, 0] + 1
    h = hi[:, 1] - lo[:, 1] + 1
    n = w * h
    tri = np.repeat(np.arange(len(tris)), n)
    k = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    cx = lo[tri, 0] + k % w[tri]
    cy = lo[tri, 1] + k // w[tri]
    v0, v1 = b[tri] - a[tri], c[tri] - a[tri]
    v2 = np.column_stack([cx, cy]) - a[tri]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
        v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    inside = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (den != 0)
    zi = za[tri] + u * (zb[tri] - za[tri]) + v * (zc[tri] - za[tri])
    covered = np.zeros(z.shape, dtype=bool)
    err = np.zeros(z.shape)
    cyi, cxi = cy[inside], cx[inside]
    covered[cyi, cxi] = True
    np.maximum.at(err, (cyi, cxi), np.abs(zi[inside] - ref[cyi, cxi]))
    err[~covered] = np.inf
    return err


def tin_max_error(verts: np.ndarray, tris: np.ndarray, z: np.ndarray) -> float:
    """Max |TIN - grid| over every grid cell (infinite if a cell is outside the TIN)."""
    return float(tin_errors(verts, tris, z).max())


def _orient(tin_vertices, z):
    """Map Delatin vertices to grid (col, row), whatever row/column order this
    build of pydelatin uses: pick the orientation whose heights match the grid."""
    H, W = z.shape
    x = np.round(tin_vertices[:, 0]).astype(np.int64)
    y = np.round(tin_vertices[:, 1]).astype(np.int64)
    zv = tin_vertices[:, 2]
    candidates = {
        "rows from bottom": (x, H - 1 - y),  # pydelatin 0.2.8 / 0.4.0 on Linux
        "rows from top": (x, y),
        "transposed": (y, x),
        "transposed, flipped": (y, W - 1 - x),
    }
    best, best_err = None, np.inf
    for name, (c, r) in candidates.items():
        if c.min() < 0 or r.min() < 0 or c.max() >= W or r.max() >= H:
            continue
        err = float(np.abs(zv - z[r, c]).max())
        if err < best_err:
            best, best_err = (name, np.column_stack([c, r])), err
    if best is None or best_err > 1e-3:
        return None, f"orientation mismatch (best height error {best_err:.3f})"
    return best[1], best[0]


def simplify_block(z: np.ndarray, tolerance: float):
    """(verts (col,row), triangles, method). The result is verified at every
    grid cell: if restoring full-resolution edges pushed any cell past the
    tolerance, the tile is re-simplified with a tighter internal setting.
    method is "delatin", or "full: <reason>" when the tile stays at full resolution."""
    Delatin = _delatin()
    if z.ndim != 2 or min(z.shape) < 2:
        # pydelatin crashes the whole app (a segmentation fault) on an empty or one-cell-wide grid
        raise ValueError(f"A terrain block needs at least 2 x 2 cells to triangulate (got {z.shape})")
    if tolerance <= 0:
        v, t = full_grid(z)
        return v, t, "full: tolerance 0"
    if Delatin is None:
        v, t = full_grid(z)
        return v, t, "full: pydelatin not installed"
    if not np.isfinite(z).all():
        v, t = full_grid(z)
        return v, t, "full: nodata in tile"
    zf = np.ascontiguousarray(z, dtype=np.float32)
    reason = ""
    for factor in (1.0, 0.8, 0.6, 0.4, 0.2):
        tin = Delatin(zf, max_error=float(tolerance * factor))
        v, how = _orient(np.asarray(tin.vertices, dtype=float), zf)
        if v is None:
            reason = how
            break
        t = np.asarray(tin.triangles, dtype=np.int64)
        v, t = densify_border(v, t, z.shape[1], z.shape[0])
        err = tin_max_error(v, t, z)
        if err <= tolerance - ROUNDING_MARGIN:  # stored coordinates are rounded to 0.001
            return v, t, "delatin"
        reason = f"error {err:.3f} at tolerance {tolerance:g}"
    v, t = full_grid(z)
    return v, t, "full: " + reason


def _edge_cells(z, tolerance, col0=0, row0=0, stride=0) -> list:
    """The cells kept along a block's four edges (col, row in the block), chosen from that edge's own cells only, so
    the block beside it, sharing the edge, chooses the same (0.79.0: until then every cell of every edge was kept,
    and the triangles fanned out from them). stride: those whose window column (row) is a multiple of it (Coarse
    grid); else a Douglas-Peucker of the edge's heights within the tolerance (Quality TIN)."""
    nrows, ncols = z.shape
    out = set()
    edges = (
        [(c, 0) for c in range(ncols)],
        [(c, nrows - 1) for c in range(ncols)],
        [(0, r) for r in range(nrows)],
        [(ncols - 1, r) for r in range(nrows)],
    )
    for cells in edges:
        out.add(cells[0])
        out.add(cells[-1])
        if stride:
            for c, r in cells:
                along = (col0 + c) if cells[0][1] == cells[-1][1] else (row0 + r)
                if along % stride == 0:
                    out.add((c, r))
            continue
        h = np.array([z[r, c] for c, r in cells], float)
        keep = np.zeros(len(h), bool)
        keep[[0, -1]] = True
        spans = [(0, len(h) - 1)]
        while spans:
            a, b = spans.pop()
            if b - a < 2:
                continue
            t = np.arange(a + 1, b)
            line = h[a] + (h[b] - h[a]) * (t - a) / (b - a)
            d = np.abs(h[a + 1 : b] - line)
            k = int(np.argmax(d))
            if d[k] > tolerance:
                m = a + 1 + k
                keep[m] = True
                spans += [(a, m), (m, b)]
        out.update(cells[i] for i in np.flatnonzero(keep))
    return sorted(out)


def _delaunay_cells(verts):
    """Delaunay triangles of integer cells (col, row): PythonCDT, no constraints."""
    from .tin import _cdt_dropping

    v, t = _cdt_dropping(np.asarray(verts, float), np.zeros((0, 2), np.int64))
    v = np.round(np.asarray(v, float)[:, :2]).astype(np.int64)
    return v, np.asarray(t, np.int64)


def _refined(z, verts, tolerance, rounds: int = 25):
    """Delaunay triangles on verts, with the worst cells added until every cell of z is within tolerance of them
    (a few hundred a round). (verts, triangles)."""
    verts = np.unique(np.asarray(verts, np.int64).reshape(-1, 2), axis=0)
    for _ in range(rounds):
        v, t = _delaunay_cells(verts)
        err = tin_errors(v, t, z)
        bad = np.isfinite(z) & (err > tolerance - ROUNDING_MARGIN)
        if not bad.any():
            return v, t
        rr, cc = np.nonzero(bad)
        order = np.argsort(-err[rr, cc])[:400]
        verts = np.unique(np.vstack([verts, np.column_stack([cc[order], rr[order]])]), axis=0)
    return _delaunay_cells(verts)


def fitted_grid(z) -> tuple[np.ndarray, np.ndarray]:
    """Every cell, each square split along the diagonal whose two ends differ least in height (0.81.0, Fen 261217:
    "Grid (fitted diagonals)"): the diagonals lie along the contours, not across them, where the grid's one way of
    splitting stepped a contour running at 45 degrees. (verts (col, row), triangles)."""
    nrows, ncols = z.shape
    jj, ii = np.meshgrid(np.arange(ncols), np.arange(nrows))
    idx = np.arange(nrows * ncols).reshape(nrows, ncols)
    valid = np.isfinite(z)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    ok = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    zf = np.where(valid, z, 0.0)
    bc = np.abs(zf[:-1, 1:] - zf[1:, :-1])  # (the b-c diagonal's rise)
    ad = np.abs(zf[:-1, :-1] - zf[1:, 1:])
    use_ad = ok & (ad < bc - 1e-9)
    use_bc = ok & ~use_ad
    tris = np.vstack([
        np.column_stack([a[use_bc], c[use_bc], b[use_bc]]), np.column_stack([b[use_bc], c[use_bc], d[use_bc]]),
        np.column_stack([a[use_ad], c[use_ad], d[use_ad]]), np.column_stack([a[use_ad], d[use_ad], b[use_ad]]),
    ])  # fmt: skip
    verts = np.column_stack([jj.ravel(), ii.ravel()])
    used = np.unique(tris)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    return verts[used], remap[tris]


def _lattice_cells(nrows, ncols, col0, row0, step: int = 2) -> np.ndarray:
    """A triangular lattice on the cells (0.81.0): rows `step` apart, points `step` apart along them, every other row
    shifted by half that, counted in the window so a tile's neighbour has the same ones on their shared edge."""
    out = []
    for r in range(nrows):
        gr = row0 + r
        if gr % step:
            continue
        shift = (step // 2) if (gr // step) % 2 else 0
        for c in range(ncols):
            if (col0 + c - shift) % step == 0:
                out.append((c, r))
    return np.array(out, np.int64).reshape(-1, 2)


def _spacing(k, tolerance):
    """The spacing (in cells, 1 to 16) at which a straight line stays within the tolerance of ground bending by k."""
    return np.clip(np.sqrt(8.0 * max(tolerance, 1e-6) / np.maximum(k, 1e-9)), 1.0, 16.0)


def _isotropic_edges(zf, tolerance) -> list:
    """The cells kept along a block's four edges for the isotropic mesh, spaced as the inside is, but by the bend
    along the edge alone (its own cells: the block beside it, sharing the edge, chooses the same), each edge walked
    the same way in both blocks. [(col, row, spacing)]."""
    nrows, ncols = zf.shape
    edges = (
        [(c, 0) for c in range(ncols)],
        [(c, nrows - 1) for c in range(ncols)],
        [(0, r) for r in range(nrows)],
        [(ncols - 1, r) for r in range(nrows)],
    )
    out = {}
    for cells in edges:
        h = np.array([zf[r, c] for c, r in cells], float)
        hp = np.pad(h, 1, mode="edge")
        sp = _spacing(np.abs(hp[2:] - 2 * h + hp[:-2]), tolerance)
        last = 0
        out[cells[0]] = sp[0]
        for i in range(1, len(cells)):
            if i - last >= 0.8 * min(sp[last], sp[i]) and (len(cells) - 1 - i) >= 0.5 * sp[i]:
                out[cells[i]] = sp[i]
                last = i
        out[cells[-1]] = sp[-1]
    return [(c, r, s) for (c, r), s in out.items()]


def _isotropic_cells(z, tolerance, cell_edge_ok) -> np.ndarray:
    """Points spaced by how sharply the ground bends (0.81.0, Fen 261217: "Can we try the isotropic adaptive remesh"):
    where a straight line between two points L apart stays within the tolerance of a ground bending by k, L =
    sqrt(8 tolerance / k) (in cells, 1 to 16); taken finest first, each kept when no point already kept lies nearer
    than 0.8 of either's spacing. Triangulated (Delaunay), the triangles come out near equilateral, small where the
    ground bends and large where it is flat.

    0.82.0 (Fen 261216, "isotropic adaptive does bad stuff at the seams"): the edge's points are spaced the same way
    (`_isotropic_edges`) and the inside grows out from them, so nothing crowds a tile's edge: until then the inside
    came up to the edge while the edge had only a few points, and slivers along every seam bent the contours."""
    zz = np.asarray(z, float)
    zf = np.where(np.isfinite(zz), zz, np.nanmean(zz) if np.isfinite(zz).any() else 0.0)
    # (bend: the largest second difference at each cell, along the rows, the columns and both diagonals)
    p = np.pad(zf, 1, mode="edge")
    c = p[1:-1, 1:-1]
    bends = [
        np.abs(p[1:-1, 2:] - 2 * c + p[1:-1, :-2]),
        np.abs(p[2:, 1:-1] - 2 * c + p[:-2, 1:-1]),
        np.abs(p[2:, 2:] - 2 * c + p[:-2, :-2]) / 2.0,
        np.abs(p[2:, :-2] - 2 * c + p[:-2, 2:]) / 2.0,
    ]
    spacing = _spacing(np.maximum.reduce(bends), tolerance)
    edge = _isotropic_edges(zf, tolerance)
    rr, cc = np.nonzero(~cell_edge_ok)  # (inside the block: its edge is the edge's own)
    order = np.lexsort((cc, rr, spacing[rr, cc]))  # (finest first; then row, column: the same every time)
    kept_xy = [(x, y) for x, y, _s in edge]
    kept_s = [s for _x, _y, s in edge]
    for i in order:
        x, y, s = cc[i], rr[i], spacing[rr[i], cc[i]]
        q = np.asarray(kept_xy, float)
        d = np.hypot(q[:, 0] - x, q[:, 1] - y)
        if (d < 0.8 * np.minimum(np.asarray(kept_s), s)).any():
            continue
        kept_xy.append((x, y))
        kept_s.append(s)
    return np.array(kept_xy, np.int64).reshape(-1, 2)


def mesh_block(z, mesh: str, tolerance: float, col0: int = 0, row0: int = 0, stride: int = 0):
    """A tile's block of cells as a mesh of the chosen kind (Terrain Precision, 0.79.0): (verts (col, row),
    triangles, method).

        grid         every cell (what grading starts from with Grid; stored within the tolerance: "triangles")
        triangles    Delatin within the tolerance, every edge cell kept (Ridge's TIN since 0.6)
        coarse       the cells every `stride` in the window (Coarse grid), plus what the tolerance still needs
        quality      Delatin's own points inside, the edge's by a Douglas-Peucker, Delaunay throughout, then what
                     the tolerance still needs: no fans from the edges (Quality TIN; lidar is meshed so too)
        grid_fit     every cell, each square split along its more level diagonal (0.81.0)
        lattice      a triangular lattice two cells apart, then what the tolerance still needs (0.81.0)
        isotropic    points spaced by how the ground bends, Delaunay, then what the tolerance needs (0.81.0)
    """
    if mesh == "grid":
        v, t = full_grid(z)
        return v, t, "full: grid"
    if mesh == "grid_fit":
        v, t = fitted_grid(z)
        return v, t, "grid_fit"
    if mesh in ("triangles", "smoothed") or tolerance <= 0 or not np.isfinite(z).all() or min(z.shape) < 3:
        return simplify_block(z, tolerance)
    nrows, ncols = z.shape
    if mesh == "coarse":
        st = max(1, int(stride or 1))
        cc = np.arange(ncols)[(col0 + np.arange(ncols)) % st == 0]
        rr = np.arange(nrows)[(row0 + np.arange(nrows)) % st == 0]
        g = np.array([(c, r) for r in rr for c in cc], np.int64).reshape(-1, 2)
        verts = np.vstack([g, np.array(_edge_cells(z, tolerance, col0, row0, st), np.int64)])
    elif mesh == "lattice":
        on_lattice = _lattice_cells(nrows, ncols, col0, row0)
        edge = (on_lattice[:, 0] == 0) | (on_lattice[:, 0] == ncols - 1) | (on_lattice[:, 1] == 0) | (
            on_lattice[:, 1] == nrows - 1)  # fmt: skip
        # (the edge's own: the lattice's points on it, and what its heights need, as the tile beside it chooses)
        verts = np.vstack([on_lattice[~edge], np.array(_edge_cells(z, tolerance), np.int64), on_lattice[edge]])
    elif mesh == "isotropic":
        border = np.zeros(z.shape, bool)
        border[0, :] = border[-1, :] = border[:, 0] = border[:, -1] = True
        verts = np.vstack([_isotropic_cells(z, tolerance, border), np.array(_edge_cells(z, tolerance), np.int64)])
    else:  # quality (and lidar)
        Delatin = _delatin()
        inner = np.zeros((0, 2), np.int64)
        if Delatin is not None:
            tin = Delatin(np.ascontiguousarray(z, dtype=np.float32), max_error=float(tolerance))
            v, _how = _orient(np.asarray(tin.vertices, dtype=float), np.asarray(z, np.float32))
            if v is not None:
                v = np.asarray(v, np.int64)
                on_edge = (v[:, 0] == 0) | (v[:, 0] == ncols - 1) | (v[:, 1] == 0) | (v[:, 1] == nrows - 1)
                inner = v[~on_edge]
        verts = np.vstack([inner, np.array(_edge_cells(z, tolerance), np.int64)])
    v, t = _refined(z, verts, tolerance)
    return v, t, mesh


def coarse_stride(z, tolerance: float) -> int:
    """The widest spacing (in cells) whose grid stays within the tolerance on most of the ground (99.5% of cells;
    the rest are added where needed), the same for every tile."""
    z = np.asarray(z, float)
    best = 1
    for s in (2, 3, 4, 6, 8, 12, 16):
        if z.shape[0] < 2 * s or z.shape[1] < 2 * s:
            break
        sub = z[::s, ::s]
        # bilinear between the grid's own points, against every cell
        rows = np.arange(z.shape[0]) / s
        cols = np.arange(z.shape[1]) / s
        r0 = np.minimum(np.floor(rows).astype(int), sub.shape[0] - 2)
        c0 = np.minimum(np.floor(cols).astype(int), sub.shape[1] - 2)
        fr, fc = (rows - r0)[:, None], (cols - c0)[None, :]
        est = (sub[r0][:, c0] * (1 - fr) * (1 - fc) + sub[r0][:, c0 + 1] * (1 - fr) * fc
               + sub[r0 + 1][:, c0] * fr * (1 - fc) + sub[r0 + 1][:, c0 + 1] * fr * fc)  # fmt: skip
        err = np.abs(est - z)
        err = err[np.isfinite(err)]
        if len(err) and np.percentile(err, 99.5) <= tolerance:
            best = s
        else:
            break
    return best


def stored_mesh(mesh: str) -> str:
    """How a mesh's ground is stored: Grid's within the tolerance as a TIN (light; grading reads every DEM cell
    itself), lidar's as a Quality TIN, the rest as themselves."""
    return {"grid": "triangles", "smoothed": "triangles", "lidar": "quality"}.get(mesh, mesh)


def stride_for(project, reader, settings, src=None) -> int:
    """Coarse grid's spacing for these settings, the same for every tile (worked out once on the DEM's middle)."""
    if settings.get("mesh") != "coarse":
        return 0
    key = f"coarse_stride:{settings.get('tolerance')}:{settings.get('smoothing')}"
    got = project.recall(key) if project is not None else None
    if got is not None:
        return got
    w, h = reader.width, reader.height
    n = min(300, w, h)
    c0, r0 = max(0, (w - n) // 2), max(0, (h - n) // 2)
    z = (src or reader).read(c0, r0, n, n)
    st = coarse_stride(z, float(settings.get("tolerance") or 0.0))
    if project is not None:
        project.keep(key, st)
    return st


def tile_from_dem(project, reader, element, settings) -> Tin:
    """A tile's ground made from the DEM with these Terrain Precision settings (0.79.0: Draft's, while in Draft),
    on the stored tile's own block of cells."""
    from . import groundsource

    p = cached_pset(element, "Ridge_Terrain") or {}
    src = groundsource.GroundSource(
        project, reader, settings.get("mesh", "grid"), groundsource.terrain_display_smoothing(settings),
        groundsource.terrain_display_cloud(project, settings),
    )  # fmt: skip
    col, row, ncols, nrows = p["BlockCol"], p["BlockRow"], p["BlockCols"], p["BlockRows"]
    zb = src.read(col, row, ncols, nrows)
    mesh = settings.get("mesh", "grid")
    verts, tris, _how = mesh_block(zb, "grid" if mesh == "grid" else stored_mesh(mesh),
                                   float(settings.get("tolerance") or 0.0), col, row,
                                   stride_for(project, reader, settings, src))  # fmt: skip
    return block_tin(zb, verts, tris, col, row, project.local_gt(reader.geotransform), project.local_origin)


def simplify_whole(z: np.ndarray, tolerance: float) -> np.ndarray:
    """Delatin over a whole DEM window at a tolerance: the chosen vertices as (col, row).
    NaN cells are filled with the nearest finite height for the simplifier only."""
    Delatin = _delatin()
    zf = np.array(z, dtype=np.float32)
    bad = ~np.isfinite(zf)
    if bad.any():
        zf[bad] = np.nanmedian(zf)
    if Delatin is None:
        step = max(1, int(round(tolerance * 4)))
        rr, cc = np.mgrid[0 : z.shape[0] : step, 0 : z.shape[1] : step]
        return np.column_stack([cc.ravel(), rr.ravel()])
    tin = Delatin(np.ascontiguousarray(zf), max_error=float(tolerance))
    v, _how = _orient(np.asarray(tin.vertices, dtype=float), zf)
    if v is None:
        raise RuntimeError("terrain simplification returned an unexpected layout")
    return v


def block_tin(z_block, verts, tris, block_col, block_row, geotransform, origin) -> Tin:
    """A TIN in local coordinates from grid vertices of a DEM block."""
    x0, dx, _, y0, _, dy = geotransform
    oe, on, oh = origin
    cols, rows = verts[:, 0], verts[:, 1]
    pts = np.column_stack(
        [x0 + (block_col + cols + 0.5) * dx - oe, y0 + (block_row + rows + 0.5) * dy - on, z_block[rows, cols] - oh]
    )
    return Tin(pts, _ccw(pts, tris), None)


# ------------------------------------------------------------------ build


def build_existing(
    project,
    dem_path,
    bounds,
    tile_size: float,
    tolerance: float,
    survey_date=None,
    progress=None,
    log=print,
    zones=None,
    keep_keys=None,
    skip_keys=None,
) -> dict:
    """Stream a DEM into existing terrain. Returns statistics.

    With accuracy zones (see zones.py): tiles at `tolerance` only where the project
    area (else the property) is, plus keep_keys (tiles that grading replaced);
    the property and background each become one surface at their own tolerance.
    Without a fine area, or with all_fine, every tile is built (survey accuracy)."""
    reader = DemReader(dem_path)
    window = reader.window_for(bounds)
    col, row, ncols, nrows = window
    gt = reader.geotransform
    col_runs, row_runs = layout(window, project.local_gt(gt), project.local_origin, tile_size)
    stats = {
        "tiles": 0,
        "cells": 0,
        "triangles": 0,
        "full_tiles": 0,
        "max_vertices": 0,
        "fallback_reasons": {},
        "zones": {},
    }
    from . import zones as _zones

    zs = zones if zones is not None else _zones.get(project)
    fine = None if zs.get("all_fine") else _zones.fine_area(zs)
    keep_keys = set(keep_keys or ())
    skip_keys = set(skip_keys or ())  # tiles that already exist and are kept (incremental rebuild)
    if tolerance > 0 and _delatin() is None:
        raise RuntimeError("Terrain simplification (pydelatin) isn't installed, so terrain can't be built here.")
    name = Path(dem_path).name
    n_rows_of_tiles = len(row_runs)
    # (0.77.0) the project area's ground from its Exact mesh: the DEM's every cell (grid), a TIN of the DEM, of the
    # DEM smoothed, or of a cloud's ground points, all read at the DEM's cells (groundsource)
    from . import groundsource, terrain_display

    prec = terrain_display.precision(project)["exact"]
    src = groundsource.source_for(project, reader, "project", prec["project"])
    # Grid: grading starts from every DEM cell (regrade.StartingTerrain.full); the ground nothing grades is still
    # stored within the tolerance, as before 0.77, so the file stays light. (0.79.0: the others as their mesh)
    tile_tol = tolerance
    store = stored_mesh(prec["project"].get("mesh", "grid"))
    stride = stride_for(project, reader, {**prec["project"], "tolerance": tolerance}, src)
    errors, tile_tris = [], 0
    for jr, (tj, qr0, qr1) in enumerate(row_runs):
        band = src.read(col, row + qr0, ncols, qr1 - qr0 + 2)  # vertices of this tile row
        dem_band = reader.read(col, row + qr0, ncols, qr1 - qr0 + 2) if src.mesh in ("smoothed", "lidar") else band
        for ti, qc0, qc1 in col_runs:
            if (
                fine is not None
                and (ti, tj) not in keep_keys
                and not shapely.intersects(
                    fine, shapely.box(ti * tile_size, tj * tile_size, (ti + 1) * tile_size, (tj + 1) * tile_size)
                )
            ):
                continue  # outside the project area: part of a coarse zone surface
            if (ti, tj) in skip_keys:
                continue  # already built
            zb = band[:, qc0 : qc1 + 2]
            verts, tris, method = mesh_block(zb, store, tile_tol, col + qc0, row + qr0, stride)
            if len(tris) == 0:
                continue
            e = tin_errors(verts, tris, zb, dem_band[:, qc0 : qc1 + 2])  # (how far from the DEM, at its cells)
            e = e[np.isfinite(e) & np.isfinite(dem_band[:, qc0 : qc1 + 2])]
            errors.append(e if len(e) <= 20_000 else np.random.default_rng(len(errors)).choice(e, 20_000))
            tile_tris += len(tris)
            tin = block_tin(zb, verts, tris, col + qc0, row + qr0, project.local_gt(gt), project.local_origin)
            el = write_tile(project, (ti, tj), tin, "EXISTING", tile_size, survey=name, survey_date=survey_date)
            zf = zb[np.isfinite(zb)]
            project._set_pset(
                el,
                "Ridge_Terrain",
                {
                    "Tolerance": float(
                        tile_tol if method in ("delatin", "coarse", "quality", "lattice", "isotropic") else 0.0
                    ),  # fmt: skip
                    "ZMin": float(zf.min() - project.origin[2]),
                    "ZMax": float(zf.max() - project.origin[2]),
                    "BlockCol": int(col + qc0),
                    "BlockRow": int(row + qr0),
                    "BlockCols": int(zb.shape[1]),
                    "BlockRows": int(zb.shape[0]),
                },
            )
            stats["tiles"] += 1
            stats["cells"] += int(np.isfinite(zb).sum())
            stats["triangles"] += len(tris)
            if method not in ("delatin", "coarse", "quality", "lattice", "isotropic", "grid_fit"):
                stats["full_tiles"] += 1
                reason = method.split(": ", 1)[-1]
                stats["fallback_reasons"][reason] = stats["fallback_reasons"].get(reason, 0) + 1
                if (
                    stats["tiles"] >= 8
                    and stats["full_tiles"] == stats["tiles"]
                    and tolerance > 0
                    and "nodata" not in reason
                ):
                    raise RuntimeError(
                        f"Terrain simplification is failing on every tile ({reason}). Stopping rather than "
                        "writing full-resolution terrain. Please send Ridge diagnostics."
                    )
            stats["max_vertices"] = max(stats["max_vertices"], len(verts))
        if progress:
            progress(100.0 * (jr + 1) / n_rows_of_tiles, f"Terrain tiles: row {jr + 1} of {n_rows_of_tiles}")
    built = terrain_display.built(project) if skip_keys else {}
    if errors or tile_tris:
        e = np.concatenate(errors) if errors else np.zeros(0)
        prev = built.get("project") or {}
        built["project"] = {
            "mesh": src.mesh,
            "tolerance": float(tile_tol),
            "triangles": int(tile_tris + (prev.get("triangles", 0) if skip_keys else 0)),
            "p95": float(max(np.percentile(e, 95) if len(e) else 0.0, prev.get("p95", 0.0) if skip_keys else 0.0)),
            "max": float(max(e.max() if len(e) else 0.0, prev.get("max", 0.0) if skip_keys else 0.0)),
        }
        if src.notes:
            built["project"]["note"] = "; ".join(src.notes)
    if fine is not None:
        _build_zones(project, reader, window, gt, zs, stats, progress, built=built)
    terrain_display.set_built(project, built)
    terrain_display.set_built_with(project)  # (0.82.0: what Refresh compares the settings with)
    write_reference(project, dem_path, window, gt, tolerance, tile_size, date=survey_date or "")
    return stats


def _build_zones(project, reader, window, gt, zs, stats, progress, built=None):
    """The property and background surfaces, meeting the tiles' edges exactly (edge points
    are taken from every existing tile, including tiles kept from before)."""
    from . import zones as _zones
    from .terrain import read_surface, surfaces, tile_key, write_surface

    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = project.local_gt(gt)  # cells in local coordinates (map scale: 0.11.1)
    oe, on = 0.0, 0.0
    if progress:
        progress(100.0, "Terrain: property and background")
    z = reader.read(col, row, ncols, nrows)
    from . import groundsource

    sources = {}  # (0.77.0) each zone's heights from its own Exact mesh: {zone: z}

    def zone_z(name):
        if name not in sources:
            src = groundsource.source_for(project, reader, name)
            sources[name] = (z if src.mesh in ("grid", "triangles") else src.read(col, row, ncols, nrows), src)
        return sources[name][0]

    extent = shapely.box(
        x0 + (col + 0.5) * dx - oe,
        y0 + (row + nrows - 0.5) * dy - on,
        x0 + (col + ncols - 0.5) * dx - oe,
        y0 + (row + 0.5) * dy - on,
    )
    fine = _zones.fine_region(project)
    fine = fine if fine is not None else shapely.Polygon()
    tiles = [read_surface(e).points for e in surfaces(project, "EXISTING") if tile_key(e) is not None]
    bpts = np.vstack(tiles) if tiles else np.zeros((0, 3))
    if len(bpts) and not fine.is_empty:
        bpts = bpts[shapely.distance(fine.boundary, shapely.points(bpts[:, :2])) < 1e-3]  # stored to 0.001
    prop = _zones.property_area(zs)
    prop = prop.intersection(extent) if prop is not None else None
    lines = [fine.boundary] if not fine.is_empty else []
    shared = np.zeros((0, 3))
    regions = {}
    if prop is not None and not prop.is_empty:
        regions["property"] = prop.difference(fine)
        regions["background"] = extent.difference(prop.union(fine))
        pline = prop.boundary.difference(fine.buffer(1e-6)) if not fine.is_empty else prop.boundary
        pline = pline.difference(extent.exterior.buffer(1e-6))
        sxy = _zones.densify(pline, abs(dx))
        if len(sxy):
            shared = np.column_stack(  # (the property's own ground: both sides take these)
                [sxy, _zones.bilinear(zone_z("property"), project.local_gt(gt), window, project.local_origin, sxy)]
            )
        lines.append(pline)
    else:
        regions["background"] = extent.difference(fine)
    avoid = shapely.union_all(lines) if lines else None
    for name, region in regions.items():
        if region.is_empty or region.area < abs(dx * dy):
            continue
        rb = region.boundary
        pts = [p for p in (bpts, shared) if len(p)]
        pts = np.vstack(pts) if pts else np.zeros((0, 3))
        if len(pts):
            pts = pts[shapely.distance(rb, shapely.points(pts[:, :2])) < 1e-3]
        tol = float(zs["tolerances"][name])
        zz = zone_z(name)
        tin = _zones.coarse_surface(zz, project.local_gt(gt), window, project.local_origin, region, pts, tol, avoid)
        if tin is None:
            continue
        el = write_surface(project, tin, f"Existing grade ({name})", "EXISTING")
        project._set_pset(el, "Ridge_Terrain", {"Zone": name, "Tolerance": tol})
        stats["zones"][name] = len(tin.triangles)
        stats["triangles"] += len(tin.triangles)
        if built is not None:
            src = sources[name][1]
            p95, mx = _error_vs_dem(project, tin, z, gt, window, region)
            built[name] = {"mesh": src.mesh, "tolerance": tol, "triangles": len(tin.triangles), "p95": p95, "max": mx}
            if src.notes:
                built[name]["note"] = "; ".join(src.notes)


def _error_vs_dem(project, tin, z, gt, window, region, n=200_000) -> tuple:
    """(95th percentile, max) of |surface - DEM| at up to n of the DEM's cells inside region (0.77.0)."""
    from .sampling import TinSampler

    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = project.local_gt(gt)
    rng = np.random.default_rng(0)
    k = min(n, ncols * nrows)
    ci, ri = rng.integers(0, ncols, k), rng.integers(0, nrows, k)
    xy = np.column_stack([x0 + (col + ci + 0.5) * dx, y0 + (row + ri + 0.5) * dy])
    inside = shapely.contains_xy(region, xy[:, 0], xy[:, 1])
    zd = np.asarray(z, float)[ri[inside], ci[inside]] - project.origin[2]
    zt = TinSampler(tin).sample(xy[inside])
    d = np.abs(zt - zd)
    d = d[np.isfinite(d)]
    return (float(np.percentile(d, 95)), float(d.max())) if len(d) else (None, None)


# ------------------------------------------------------------------ reference to the DEM


def write_reference(project, dem_path, window, geotransform, tolerance, tile_size, date: str = ""):
    """Record the DEM on the project: Ridge_Survey pset plus a standard
    IfcDocumentReference (relative path), so any IFC tool can see the source."""
    m = project.model
    dem_path = Path(dem_path).resolve()
    rel = None
    if project.path is not None:
        try:
            rel = portable_rel(dem_path, Path(project.path).resolve().parent)
        except ValueError:  # different drive on Windows
            rel = None
    info = {
        "RelativePath": rel or "",  # nothing about this computer goes in the IFC (see sources)
        "SHA256": sha256(dem_path),
        "Window": json.dumps(list(map(int, window))),
        "GeoTransform": json.dumps(list(geotransform)),
        "Tolerance": float(tolerance),
        "TileSize": float(tile_size),
        "FileName": dem_path.name,
        "Date": date,
    }
    project._set_pset(project.ifc_project, "Ridge_Survey", info)
    ref = m.createIfcDocumentReference(
        rel or dem_path.name, None, dem_path.name, "Source DEM for existing terrain (authoritative)", None
    )
    m.createIfcRelAssociatesDocument(ifcopenshell.guid.new(), None, "Ridge survey", None, [project.ifc_project], ref)
    from . import sources

    sources.remember(project, "dem", dem_path)  # for this computer only, in the Ridge cache


def reference(project) -> dict | None:
    """The project's DEM reference (Ridge_Survey), or None."""
    return cached_pset(project.ifc_project, "Ridge_Survey") or None


def locate_dem(project, verify=True):
    """Path to the source DEM if it can be found on this computer and is unchanged, else None
    (see sources: relative path, beside the IFC, where it was last found here, then a search
    of the project folder; always checked against its fingerprint)."""
    from . import sources

    source = sources.dem_source(project)
    return sources.find(project, source) if source is not None else None


def require_dem(project):
    """The DEM's path, or a refusal in words (`sources.SourceMissing`: which file, whether it is away or changed,
    and Locate DEM…) when the terrain can't be rebuilt from it here (0.105.23)."""
    from . import sources

    sources.require_dem(project)
    dem = locate_dem(project)
    if dem is None:
        raise sources.SourceMissing(
            "The terrain can't be rebuilt: the project's DEM isn't on this computer, or has changed since the "
            "project was made. Use Locate DEM… in Advanced (Terrain) to point Ridge at it, then Refresh"
        )
    return dem


class SurveyGrid:
    """Full-resolution existing terrain per tile, read from the DEM. If the DEM
    is missing or changed, falls back to the IFC tiles (within tolerance)."""

    def __init__(self, project):
        self.project = project
        self.path = locate_dem(project)
        self.reader = None
        if self.path:
            try:
                self.reader = DemReader(self.path)
            except ImportError:  # no GDAL or rasterio here (e.g. Blender): use the IFC tiles
                self.reader = None
        ref = reference(project) or {}
        self.gt = tuple(json.loads(ref["GeoTransform"])) if ref else None

    @property
    def available(self) -> bool:
        """Whether the DEM was found, is unchanged and can be read here."""
        return self.reader is not None

    @property
    def mesh(self) -> str:
        """The project area's mesh in the mode in use (Terrain Precision, 0.77.0; Draft's in Draft, 0.79.0)."""
        if not hasattr(self, "_mesh"):
            from . import terrain_display

            self._mode = terrain_display.terrain_mode(self.project)
            self._settings = dict(terrain_display.precision(self.project)[self._mode]["project"])
            self._mesh = self._settings.get("mesh", "grid")
        return self._mesh

    def full_res_tile(self, element) -> Tin:
        """Full-resolution TIN for a tile from the DEM (or the IFC tile as fallback)."""
        from .terrain import read_surface

        p = cached_pset(element, "Ridge_Terrain") or {}
        if self.reader is not None and "BlockCol" in p and self.mesh != "grid" and self._mode == "draft":
            memo = self.__dict__.setdefault("_draft", {})  # (0.79.0: Draft's own mesh, as Draft grades from it)
            if element.GlobalId not in memo:
                memo[element.GlobalId] = tile_from_dem(self.project, self.reader, element, self._settings)
            return memo[element.GlobalId]
        if self.reader is None or "BlockCol" not in p or self.mesh != "grid":
            return read_surface(element)  # (0.77.0: with a TIN mesh the stored tile is the starting ground)
        zb = self.reader.read(p["BlockCol"], p["BlockRow"], p["BlockCols"], p["BlockRows"])
        verts, tris = full_grid(zb)
        return block_tin(
            zb, verts, tris, p["BlockCol"], p["BlockRow"], self.project.local_gt(self.gt), self.project.local_origin
        )
