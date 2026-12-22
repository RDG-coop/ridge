"""Wetness Index in QGIS (0.66.0, Fen 261215: "Option A is great"; ridge_core.wetness): SAGA Next Gen's Wetness
Index run on the ending terrain's raster with Ridge's Weights grid (the share of the design storm that runs off each
cell), the soil-topographic index worked out from its result, both kept in the project's cache folder (never in the
IFC) with a copy Blender reads; a GeoTIFF exported only when asked."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from osgeo import gdal

from .ridge_core import log, wetness
from .ridge_core.merge import cache_dir, temp_path

gdal.UseExceptions()
ALG_IDS = ("sagang:sagawetnessindex", "saga:sagawetnessindex")
NODATA = -9999.0
NOT_INSTALLED = ("SAGA Next Gen isn't installed in QGIS: Plugins › Manage and Install Plugins…, “Processing Saga "
                 "NextGen Provider”, then Work it out again")  # fmt: skip


def algorithm():
    """SAGA's Wetness Index as QGIS's Processing has it, or None."""
    from qgis.core import QgsApplication

    reg = QgsApplication.processingRegistry()
    for a in ALG_IDS:
        alg = reg.algorithmById(a)
        if alg is not None:
            return alg
    for alg in reg.algorithms():
        prov = alg.provider().id() if alg.provider() is not None else ""
        if prov.startswith("saga") and "wetness" in alg.name().lower() and "saga" in alg.name().lower():
            return alg
    return None


def _param(alg, *names) -> str | None:
    have = {p.name().upper(): p.name() for p in alg.parameterDefinitions()}
    return next((have[n] for n in names if n in have), None)


def _processing_run(alg_id, params, feedback=None):
    """QGIS's Processing runs it (its own plugin's run)."""
    import processing

    return processing.run(alg_id, params, feedback=feedback)


def _cells(project, path):
    """(gt, shape, the cells' centers in local coordinates (n, 2), projection) of a raster."""
    ds = gdal.Open(str(path))
    gt, w, h, wkt = ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize, ds.GetProjection()
    ds = None
    cols, rows = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    e = gt[0] + cols * gt[1] + rows * gt[2]
    n = gt[3] + cols * gt[4] + rows * gt[5]
    lx, ly = project.to_local_xy(e.ravel(), n.ravel())
    return gt, (h, w), np.column_stack([lx, ly]), wkt


def _write(path, array, gt, wkt):
    tmp = temp_path(path)
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(str(tmp), array.shape[1], array.shape[0], 1, gdal.GDT_Float32,
                    ["TILED=YES", "COMPRESS=DEFLATE", "PREDICTOR=3"])  # fmt: skip
    ds.SetGeoTransform(gt)
    ds.SetProjection(wkt)
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(NODATA)
    band.WriteArray(np.where(np.isfinite(array), array, NODATA).astype(np.float32))
    ds = None
    tmp.replace(path)


def _read(path) -> np.ndarray:
    ds = gdal.Open(str(path))
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray().astype(float)
    nod = band.GetNoDataValue()
    if nod is not None:
        a[a == nod] = np.nan
    ds = None
    return a


LAYERS = ("twi", "twi_plain", "sti", "weights", "groups")  # (0.68.0: each its own layer, in a group)


def files(project, sid, dem) -> dict:
    """Where a result for this terrain, storm, soils and hardscape is kept: one file each of LAYERS, and "key". The
    TWI without weights doesn't depend on the storm, the soils or the hardscape: keyed by the terrain alone."""
    key = wetness.key(project, sid, Path(dem).name)
    d = cache_dir(project.path)
    stem = Path(project.path).stem
    plain = __import__("hashlib").sha1(Path(dem).name.encode()).hexdigest()[:12]
    return {"key": key, "twi": d / f"{stem}.twi.{key}.tif", "twi_plain": d / f"{stem}.twi_plain.{plain}.tif",
            "sti": d / f"{stem}.sti.{plain}.{key}.tif", "weights": d / f"{stem}.wetness_weights.{key}.tif",
            "groups": d / f"{stem}.soil_groups.{key}.tif"}  # fmt: skip


def _saga(dem, out, weights, progress, at, feedback):
    """SAGA's Wetness Index on dem into out (its TWI), weighted by weights (a file) or not (None)."""
    alg = algorithm()
    if alg is None:
        raise RuntimeError(NOT_INSTALLED)
    dem_p = _param(alg, "DEM", "ELEVATION")
    w_p = _param(alg, "WEIGHT", "WEIGHTS")
    twi_p = _param(alg, "TWI")
    if None in (dem_p, twi_p) or (weights is not None and w_p is None):
        raise RuntimeError(f"SAGA's {alg.displayName()} doesn't take the terrain and the weights and give the TWI "
                           "as Ridge expects: tell the developer which SAGA Next Gen version this is")  # fmt: skip
    params = {dem_p: str(dem), twi_p: str(out)}
    if weights is not None:
        params[w_p] = str(weights)
    for o in alg.outputDefinitions():  # (the others it can give: left to Processing's temporary files)
        if o.name() not in params:
            params[o.name()] = "TEMPORARY_OUTPUT"
    if progress:
        progress(at, "Wetness Index: SAGA" + (", with the weights" if weights is not None else ", without weights"))
    _processing_run(alg.id(), params, feedback)
    if not Path(out).exists():
        raise RuntimeError("SAGA's Wetness Index gave no result (see QGIS's Log Messages, Processing)")


def run(project, sid, progress=None, feedback=None) -> dict:
    """Work it out (or find it worked out already): the files, the notes. Raises with plain words when it can't.
    (0.68.0) Both TWIs, with the runoff weights and without; the soil-topographic index from the one without (the
    soil's own index: ln(a / (T tan β))); the weights and the soils' hydrologic groups as rasters of their own."""
    from . import raster

    dem = raster.terrain_raster_file(project, sid, "FINISHED")
    if dem is None:
        raise RuntimeError("There is no terrain raster to work on: Refresh first (it needs the project's DEM)")
    f = files(project, sid, dem)
    if progress:
        progress(5, "Wetness Index: the runoff weights")
    gt, shape, xy, wkt = _cells(project, dem)
    g = wetness.grids(project, sid, xy)
    if not f["weights"].exists():
        _write(f["weights"], g["weight"].reshape(shape), gt, wkt)
    if not f["groups"].exists():
        code = g["code"].reshape(shape)
        _write(f["groups"], np.where(code > 0, code, np.nan), gt, wkt)
    if not f["twi"].exists():
        _saga(dem, f["twi"], f["weights"], progress, 20, feedback)
    if not f["twi_plain"].exists():
        _saga(dem, f["twi_plain"], None, progress, 60, feedback)
    twi, plain = _read(f["twi"]), _read(f["twi_plain"])
    sti = wetness.soil_topographic(plain, g["t"].reshape(shape))
    if not f["sti"].exists():
        _write(f["sti"], sti, gt, wkt)
    wetness.save(project, sid, twi, sti, gt, g["notes"], f["key"], twi_plain=plain,
                 weights=g["weight"].reshape(shape))  # fmt: skip
    if progress:
        progress(100, "Wetness Index: done")
    return {**f, "notes": g["notes"]}


def current_files(project, sid) -> dict | None:
    """Each of LAYERS whose result is there for the terrain as it is now ({name: path}), or None."""
    from . import raster

    dem = raster.terrain_raster_file(project, sid, "FINISHED")
    if dem is None:
        return None
    f = files(project, sid, dem)
    have = {k: f[k] for k in LAYERS if f[k].exists()}
    return have or None


def shown_file(project, sid) -> Path | None:
    """The file of the index shown (as set), if its result is there for this terrain as it is now."""
    have = current_files(project, sid) or {}
    return have.get(wetness.settings(project)["show"])


def export(project, sid, target) -> Path:
    """The index shown, copied as a GeoTIFF where asked."""
    src = shown_file(project, sid)
    if src is None:
        raise RuntimeError("There is no result for the terrain as it is now: Work it out first")
    target = Path(target)
    if target.suffix.lower() not in (".tif", ".tiff"):
        target = target.with_suffix(".tif")
    shutil.copyfile(src, target)
    log.note(f"Wetness Index exported: {target}")
    return target
