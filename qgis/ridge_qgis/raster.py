"""Terrain to QGIS rasters.

Terrain tiles come from a DEM, so every vertex sits exactly on a DEM cell
center. When that holds, the finished grade (or existing grade) can be written
as a GeoTIFF at the DEM's own resolution with no loss at all, and QGIS draws
rasters of any size quickly, with hillshade and contours natively.

If a surface is not on a regular grid (future armature or breakline TINs),
grid_of() returns None and the caller falls back to a mesh layer.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from osgeo import gdal, osr

from .mesh import _view_key
from .ridge_core import terrain
from .ridge_core.merge import cache_dir, temp_path

gdal.UseExceptions()
NODATA = -9999.0
GRID_SPARSE = 4  # points on a grid fill it: with this many times more cells than points it is no grid (grid_of)
CHANGE = 0.01  # smaller differences are rounding (coordinates are stored to 0.001), not grading


def grid_of(points, tol=1e-4):
    """(x0, y_top, dx, dy, ncols, nrows) if all points lie on one regular grid."""
    if len(points) < 4:
        return None
    xs, ys = np.unique(np.round(points[:, 0], 6)), np.unique(np.round(points[:, 1], 6))
    if len(xs) < 2 or len(ys) < 2:
        return None
    dx, dy = float(np.min(np.diff(xs))), float(np.min(np.diff(ys)))
    x0, y0 = float(xs[0]), float(ys[-1])
    cols = (points[:, 0] - x0) / dx
    rows = (y0 - points[:, 1]) / dy
    if np.abs(cols - np.round(cols)).max() > tol or np.abs(rows - np.round(rows)).max() > tol:
        return None
    ncols, nrows = int(round(cols.max())) + 1, int(round(rows.max())) + 1
    # 0.105.33 (found opening a copy of Site E whose DEM was not on the computer: "Unable to allocate 742. GiB for
    # an array with shape (499002, 399002)", and the project did not open in QGIS at all). The points of a TIN are
    # kept to a thousandth, so they all lie on a grid a thousandth wide: a "grid" of two hundred billion cells with
    # half a million of them filled. A grid is one its points fill: more cells than GRID_SPARSE times its points is
    # no grid, and the caller draws a mesh
    if ncols * nrows > GRID_SPARSE * len(points):
        return None
    return x0, y0, dx, dy, ncols, nrows


def terrain_raster_file(project, sid: str, kind: str, progress=None) -> Path | None:
    """Up-to-date GeoTIFF of the view, or None if it cannot be made exactly.

    With a source DEM: existing terrain is the DEM itself; finished grade is
    the DEM with proposed (full-resolution, grid-aligned) tiles burned in.
    Without one: rasterise the tiles if they lie on a grid."""
    from .ridge_core import survey

    dem = survey.locate_dem(project)
    if dem is not None:
        return _from_dem(project, sid, kind, dem)
    view = terrain.terrain_view(project, sid, kind)
    path = cache_dir(project.path) / f"{Path(project.path).stem}.{kind.lower()}.{_view_key(view)}.tif"
    if path.exists():
        return path
    oh = project.origin[2]
    tins, n = [], len(view)
    for i, key in enumerate(sorted(view)):
        tins.append(terrain.read_surface(view[key]).points)
        if progress and i % 25 == 0:
            progress(100.0 * i / max(n, 1))
    pts = np.vstack(tins)
    g = grid_of(pts)
    if g is None:
        return None
    x0, y0, dx, dy, ncols, nrows = g
    z = np.full((nrows, ncols), NODATA, dtype=np.float32)
    c = np.round((pts[:, 0] - x0) / dx).astype(np.int64)
    r = np.round((y0 - pts[:, 1]) / dy).astype(np.int64)
    z[r, c] = (pts[:, 2] + oh).astype(np.float32)

    tmp = temp_path(path)
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(
        str(tmp),
        ncols,
        nrows,
        1,
        gdal.GDT_Float32,
        options=["TILED=YES", "COMPRESS=DEFLATE", "PREDICTOR=3", "BIGTIFF=IF_SAFER"],
    )
    # cell edges: vertices are cell centres
    s = project.map_scale  # cells in map units (international feet on a survey-foot CRS: 0.11.1)
    ex, ny = project.to_map_xy(x0 - dx / 2, y0 + dy / 2)
    ds.SetGeoTransform((ex, dx * s, 0.0, ny, 0.0, -dy * s))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(project.epsg)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteRaster(0, 0, ncols, nrows, z.tobytes(), buf_type=gdal.GDT_Float32)
    band.FlushCache()
    ds.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32])
    ds = None
    tmp.replace(path)
    return path


def _from_dem(project, sid, kind, dem) -> Path:
    """The survey is a copy of the DEM window (written once). A phase's starting
    ("EXISTING") and finished terrain are tiny virtual rasters (VRT) layering one
    full-resolution patch per changed tile over it, so a pad edit writes a few small
    files, not the whole site."""
    import json

    from .ridge_core import survey

    ref = survey.reference(project)
    stem = Path(project.path).stem
    base = cache_dir(project.path) / f"{stem}.existing.{ref['SHA256'][:8]}.tif"
    from .ridge_core import terrain_display

    if terrain_display.terrain_mode(project) == "draft":  # Fen 0.9.0: Draft drawn coarser in QGIS too
        base = _draft_base(project, ref, dem) or base
    if not base.exists():
        col, row, ncols, nrows = json.loads(ref["Window"])
        reader = survey.DemReader(dem)
        z = reader.read(col, row, ncols, nrows).astype(np.float32)
        z[~np.isfinite(z)] = NODATA
        x0, dx, _, y0, _, dy = reader.geotransform
        _write_tif(base, z, (x0 + col * dx, dx, 0.0, y0 + row * dy, 0.0, dy), project.epsg, overviews=True)
    proposed = _proposed(project, sid, kind)
    # (0.77.0) the project area's ground as Terrain Precision built it, when not the DEM's every cell: drawn (and
    # contoured) as it is, under the graded tiles
    ground = {}
    if terrain_display.precision(project)["exact"]["project"].get("mesh", "grid") != "grid":
        ground = {k: e for e in terrain.surfaces(project, "EXISTING") if (k := terrain.tile_key(e)) is not None}
    if not proposed and not ground:
        return base
    patches = [_patch(project, el, ref) for el in [*ground.values(), *proposed.values()]]  # (the last on top)
    gkey = ("g" + _view_key(ground)[:8]) if ground else ""
    vrt = cache_dir(project.path) / f"{stem}.{kind.lower()}.{_view_key(proposed)}{gkey}{ref['SHA256'][:8]}.vrt"
    if not vrt.exists():
        tmp = temp_path(vrt)
        gdal.BuildVRT(
            str(tmp),
            [str(base)] + [str(p) for p in patches],
            options=gdal.BuildVRTOptions(srcNodata=NODATA, VRTNodata=NODATA, resolution="highest"),
        )
        tmp.replace(vrt)
    return vrt


def _draft_base(project, ref, dem):
    """The DEM window as Draft draws it: each zone as coarse as its Draft tolerance allows
    (ridge_core.background.BackgroundTerrain.coarsened), written once per setting."""
    from .ridge_core import terrain_display
    from .ridge_core.background import BackgroundTerrain

    prec = terrain_display.precision(project)["draft"]
    want = {z: {"tolerance": float(d["tolerance"]), "mesh": "grid"} for z, d in prec.items()}
    try:
        bg = BackgroundTerrain(project, cache_dir=cache_dir(project.path), precision=want,
                               property_region=terrain_display.draft_region(project))  # fmt: skip
        if not bg.available:
            return None
        path = cache_dir(project.path) / f"{Path(project.path).stem}.existing-draft.{bg.key()[:12]}.tif"
        if not path.exists():
            import json

            col, row, _ncols, _nrows = json.loads(ref["Window"])
            z = bg.coarsened().astype(np.float32)
            z[~np.isfinite(z)] = NODATA
            x0, dx, _, y0, _, dy = bg.reader.geotransform
            _write_tif(path, z, (x0 + col * dx, dx, 0.0, y0 + row * dy, 0.0, dy), project.epsg, overviews=True)
        return path
    except Exception as e:  # Draft drawn from the DEM itself then, and said
        from .ridge_core import log

        log.caught(e, "making the Draft terrain raster")
        return None


_MEMO: dict = {}  # graded tiles per (model, state) for one display update; see begin_update()


def begin_update():
    """Forget memoised graded tiles (call at the start of each display update)."""
    _MEMO.clear()


def _proposed(project, sid, kind="FINISHED") -> dict:
    """Changed (NEW) tiles of the phase's finished or starting ("EXISTING") terrain."""
    key = (id(project.model), sid, kind)
    if key not in _MEMO:
        view = terrain.terrain_view(project, sid, kind)
        _MEMO[key] = {k: e for k, e in view.items() if terrain.status_of(e) == "NEW"}
    return _MEMO[key]


def _own(project, sid) -> dict:
    """Tiles this state's phase changed itself (finished differs from start)."""
    start = _proposed(project, sid, "EXISTING")
    return {k: e for k, e in _proposed(project, sid).items() if not terrain.same(start.get(k), e)}


def _grid_of_tile(project, el, ref):
    """(col0, row0, values 2D with NaN, geotransform parts) of a tile on the DEM's cells
    (Sharp meshes are sampled at the cell centers: ridge_core.sampling.on_dem_cells)."""
    import json

    from .ridge_core.sampling import on_dem_cells

    x0, dx, _, y0, _, dy = json.loads(ref["GeoTransform"])
    c0, r0, a = on_dem_cells(project, el, ref)
    return c0, r0, a, (x0, dx, y0, dy)


def _patch(project, el, ref) -> Path:
    """A small GeoTIFF of one graded tile (immutable: keyed by the tile's id)."""
    path = cache_dir(project.path) / f"patch2-{el.GlobalId}.tif"  # 2: Sharp meshes sampled (0.9.0)
    if path.exists():
        return path
    c0, r0, a, (x0, dx, y0, dy) = _grid_of_tile(project, el, ref)
    a[~np.isfinite(a)] = NODATA
    _write_tif(path, a, (x0 + c0 * dx, dx, 0.0, y0 + r0 * dy, 0.0, dy), project.epsg)
    return path


def _write_tif(path, a, gt, epsg, overviews=False):
    tmp = temp_path(path)
    nrows, ncols = a.shape
    ds = gdal.GetDriverByName("GTiff").Create(
        str(tmp),
        ncols,
        nrows,
        1,
        gdal.GDT_Float32,
        options=["TILED=YES", "COMPRESS=DEFLATE", "PREDICTOR=3", "BIGTIFF=IF_SAFER"],
    )
    ds.SetGeoTransform(gt)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteRaster(0, 0, ncols, nrows, np.ascontiguousarray(a, np.float32).tobytes(), buf_type=gdal.GDT_Float32)
    if overviews:
        ds.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32])
    ds = None
    tmp.replace(path)


def graded_region(project, sid, margin_cells=2):
    """The graded area (union of proposed tiles' extents, map coordinates) as a shapely
    geometry, grown by a couple of DEM cells; None when nothing is graded."""
    import json

    import shapely

    from .ridge_core import survey

    ref = survey.reference(project)
    proposed = _own(project, sid) if ref else {}
    if not proposed:
        return None
    dx = abs(json.loads(ref["GeoTransform"])[1])
    boxes = []
    for el in proposed.values():
        p = terrain.read_surface(el).points
        lo, hi = project.map_points(p[:, :2].min(axis=0)), project.map_points(p[:, :2].max(axis=0))
        boxes.append(shapely.box(lo[0], lo[1], hi[0], hi[1]))
    return shapely.union_all(boxes).buffer(margin_cells * dx, join_style="mitre")


def cut_fill_file(project, sid: str, against: str | None = None, threshold: float | None = None) -> Path | None:
    """Depth of cut (negative) or fill (positive): the state's finished terrain minus the
    terrain it is compared with (see ridge_core.compare; default: the phase's start), as a
    GeoTIFF covering only the tiles that differ; None when nothing differs or there is no DEM.
    Differences below threshold (default CHANGE: rounding, as coordinates are stored to 0.001)
    are left out, so the terrain shows through; the threshold is a display setting."""
    from .ridge_core import compare, survey

    dem = survey.locate_dem(project)
    if dem is None:
        return None
    against = compare.resolve(project, sid, against)
    thr = max(float(threshold if threshold is not None else CHANGE), CHANGE)
    fin, ref, keys = compare.differing(project, sid, against)
    if not keys:
        return None
    fin_new = {k: fin[k] for k in keys if terrain.status_of(fin[k]) == "NEW"}
    ref_new = {k: ref[k] for k in keys if terrain.status_of(ref[k]) == "NEW"}
    meta = survey.reference(project)
    path = cache_dir(project.path) / (
        f"{Path(project.path).stem}.cutfill.{_view_key(fin_new)[:8]}{_view_key(ref_new)[:8]}"
        f"{__import__('hashlib').md5(f'{against}:{thr:.4f}'.encode()).hexdigest()[:6]}{meta['SHA256'][:8]}.tif"
    )
    if path.exists():
        return path
    fg = {k: _grid_of_tile(project, el, meta) for k, el in fin_new.items()}
    rg = {k: _grid_of_tile(project, el, meta) for k, el in ref_new.items()}
    grids = list(fg.values()) + list(rg.values())
    c0 = min(g[0] for g in grids)
    r0 = min(g[1] for g in grids)
    c1 = max(g[0] + g[2].shape[1] for g in grids)
    r1 = max(g[1] + g[2].shape[0] for g in grids)
    reader = survey.DemReader(dem)
    z0 = reader.read(c0, r0, c1 - c0, r1 - r0).astype(np.float32)
    covered = np.zeros(z0.shape, bool)

    def overlay(gs):
        z = z0.copy()
        for c, r, a, _ in gs.values():
            sub = z[r - r0 : r - r0 + a.shape[0], c - c0 : c - c0 + a.shape[1]]
            aa = a[: sub.shape[0], : sub.shape[1]]
            ok = np.isfinite(aa)
            sub[ok] = aa[ok]
            covered[r - r0 : r - r0 + a.shape[0], c - c0 : c - c0 + a.shape[1]] |= ok
        return z

    d = overlay(fg) - overlay(rg)
    dz = np.full(z0.shape, NODATA, np.float32)
    changed = covered & np.isfinite(d) & (np.abs(d) > thr)
    dz[changed] = d[changed]
    x0, dx, y0, dy = grids[0][3]
    _write_tif(path, dz, (x0 + c0 * dx, dx, 0.0, y0 + r0 * dy, 0.0, dy), project.epsg)
    return path


def cut_fill_outline_file(tif: Path) -> Path | None:
    """The edges of the cut and fill areas in a cut/fill raster: polygons with sign -1 (cut) or
    +1 (fill), written next to it as a GeoPackage (GDAL's Polygonize, cell-exact edges)."""
    from osgeo import gdal, ogr, osr

    out = Path(str(tif).replace(".tif", ".outline2.gpkg"))  # 2: cut outlines too (0.6.7)
    if out.exists():
        return out
    src = gdal.Open(str(tif))
    band = src.GetRasterBand(1)
    a = band.ReadAsArray()
    sign = np.where(a == NODATA, 0, np.sign(a)).astype(np.int16)
    mem = gdal.GetDriverByName("MEM").Create("", src.RasterXSize, src.RasterYSize, 2, gdal.GDT_Int16)
    mem.SetGeoTransform(src.GetGeoTransform())
    mem.SetProjection(src.GetProjection())
    mb = mem.GetRasterBand(1)
    mb.WriteArray(sign)
    # GDAL reads a mask as 0–255: a -1 (cut) would count as "no data", so the mask is its own band
    mask = mem.GetRasterBand(2)
    mask.WriteArray((sign != 0).astype(np.int16))
    tmp = Path(str(out) + ".tmp.gpkg")
    tmp.unlink(missing_ok=True)
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(tmp))
    srs = osr.SpatialReference()
    srs.ImportFromWkt(src.GetProjection())
    lyr = ds.CreateLayer("cutfill_outline", srs, ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn("sign", ogr.OFTInteger))
    gdal.Polygonize(mb, mask, lyr, 0, [], callback=None)
    ds = None
    tmp.replace(out)
    return out


def slope_file(project, terrain_tif) -> Path | None:
    """Slope Analysis (0.18.7, Fen 261201): the ending terrain's slope, in percent, beside the
    other display files (GDAL's slope; reused while the terrain is unchanged)."""
    src = Path(terrain_tif)
    if not src.exists():
        return None
    st = src.stat()
    key = __import__("hashlib").md5(f"{src}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:12]
    path = cache_dir(project.path) / f"{Path(project.path).stem}.slope.{key}.tif"
    if path.exists():
        return path
    ds = gdal.Open(str(src))
    srs = osr.SpatialReference(wkt=ds.GetProjection())
    horiz = srs.GetLinearUnits() or 1.0  # metres per map unit
    scale = horiz / project.length_unit.metres  # (GDAL: a map unit in elevation units)
    ds = None
    tmp = temp_path(path)
    out = gdal.DEMProcessing(
        str(tmp), str(src), "slope", slopeFormat="percent", scale=scale, computeEdges=True,
        creationOptions=["TILED=YES", "COMPRESS=DEFLATE", "PREDICTOR=3", "BIGTIFF=IF_SAFER"],
    )  # fmt: skip
    if out is None:
        raise RuntimeError("GDAL couldn't work out the terrain's slope")
    out.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32])
    out = None
    tmp.replace(path)
    return path
