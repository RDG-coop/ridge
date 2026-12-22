"""Contours of the terrain (existing and proposed), as ordinary QGIS vector layers.

Generated with GDAL's contour generator from the terrain rasters Ridge already
writes, into GeoPackages in the user's local cache. Each line carries its elevation in
ELEV, and the layer is styled with RDG's standard rules (1', 2', 5', 10', 50' contours: see
ridge_core.contours). Levels are traced a hair below each elevation (ridge_core.contours.
LEVEL_NUDGE) so flat ground at a level is wrapped, not crossed at random. Natural ground's lines are smoothed as
the DXF's are (0.70.0, Fen 261215: "scalloped rough contours"); the design's never are.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from osgeo import gdal, ogr, osr
from qgis.PyQt.QtCore import QSettings

from .ridge_core.contours import FIELD, LEVEL_NUDGE
from .ridge_core.merge import temp_path

ogr.UseExceptions()

gdal.UseExceptions()
SETTING = "ridge/contour_interval"
FORMAT = "v4"  # bump when the file layout changes, so old cached files are not reused (v4, 0.70.0: smoothed)


def interval() -> float:
    """Contour interval in project units (default 1)."""
    try:
        return float(QSettings().value(SETTING, 1.0))
    except (TypeError, ValueError):
        return 1.0


def contour_file(raster_path, step: float, base=None, region=None, snap=None) -> Path:
    """Up-to-date contour GeoPackage for a terrain raster (cached by raster and interval).

    With base (the existing terrain's contour file) and region (the graded area,
    shapely, map coordinates), only the graded area is contoured: base contours
    are kept outside it and new ones are clipped to it. Outside the graded area the
    two rasters are identical, so the pieces meet exactly at the region's edge."""
    raster_path = Path(raster_path)
    tag = "" if snap is None else f"-o{snap:g}"  # (0.77.0: the contour offset, Advanced (Terrain))
    out = raster_path.with_name(f"{raster_path.stem}.contours{FORMAT}-{step:g}{tag}.gpkg")
    if out.exists():
        return out
    tmp = temp_path(out)
    if base is None or region is None:
        _generate(gdal.Open(str(raster_path)), tmp, step, snap)
    else:
        _patch_contours(raster_path, Path(base), region, tmp, step, snap)
    tmp.replace(out)
    return out


def contour_file_tin(project, sid, raster_path, step: float, base, smooth=False, designed=None) -> Path:
    """The Ending contours (0.64.0, Fen 261214: "the new contours are still very oddly formed around hardscape ...
    scalloped"): where this state changed the ground, traced on its tiles' own triangles (as Blender and the DXF
    trace them: a pad's or a path's edge is a line of the triangles, not a raster's cells, whose heights were the
    triangles' sampled at the cells' centers); elsewhere the Starting contours (base) as they are. Cached beside the
    raster, which is made again whenever the terrain changes."""
    import shapely

    from . import raster
    from .ridge_core import terrain

    raster_path = Path(raster_path)
    from .ridge_core import contours as contours_core

    snap = contours_core.snap(project)
    tag = f"-o{snap:g}"
    if smooth:  # (0.70.0: natural ground smoothed outside designed, the ground this phase designed)
        import hashlib

        tag = "-s" + (hashlib.sha1(designed.wkb).hexdigest()[:8] if designed is not None else "")
    out = raster_path.with_name(f"{raster_path.stem}.tincontours{FORMAT}-{step:g}{tag}.gpkg")
    if out.exists():
        return out
    tiles = raster._own(project, sid)
    if not tiles or base is None:
        return contour_file(raster_path, step, snap=snap)
    pts, tris = terrain.merged_view(tiles)
    oh = project.origin[2]
    segs, levels = terrain.contour_segments(pts, tris, step, offset=-oh % step, snap=snap)
    boxes = []
    for el in tiles.values():
        q = terrain.read_surface(el).points[:, :2]
        boxes.append(shapely.box(*q.min(axis=0), *q.max(axis=0)))
    region_local = shapely.union_all(boxes)
    lines = []
    from .ridge_core import newcontours

    ft = 0.3048 / project.length_unit.metres
    for level in np.unique(np.round(levels, 6)):
        for g in newcontours.joined(segs[np.abs(levels - level) < 1e-6]):
            if smooth:
                g = shapely.MultiLineString([c for c in newcontours.smoothed_outside(g, ft, designed) if len(c) >= 2])
            g = g.intersection(region_local)
            for piece in shapely.get_parts(shapely.line_merge(g) if g.geom_type == "MultiLineString" else g):
                if piece.geom_type == "LineString" and not piece.is_empty:
                    c = np.asarray(piece.coords, float)[:, :2]
                    e, n = project.to_map_xy(c[:, 0], c[:, 1])
                    lines.append((float(level) + oh, shapely.LineString(np.column_stack([e, n]))))
    region_map = shapely.union_all([shapely.Polygon(np.column_stack(project.to_map_xy(*np.asarray(
        b.exterior.coords, float)[:, :2].T))) for b in boxes])  # fmt: skip
    tmp = temp_path(out)
    _patch_lines(Path(base), region_map, lines, tmp, step)
    tmp.replace(out)
    return out


def _patch_lines(base, region, lines, path, step):
    """The base contour file with what lies in region taken out and lines (elevation, map LineString) put in."""
    import shutil

    import shapely

    shutil.copyfile(base, path)
    ds = ogr.Open(str(path), 1)
    layer = ds.GetLayer(0)
    defn = layer.GetLayerDefn()
    layer.SetSpatialFilterRect(*region.bounds)
    old = [(f.GetFID(), f.GetField(FIELD), bytes(f.GetGeometryRef().ExportToWkb())) for f in layer]
    layer.SetSpatialFilter(None)
    keep = []
    for _fid, elev, wkb in old:
        rest = shapely.from_wkb(wkb).difference(region)
        keep += [(elev, piece) for piece in shapely.get_parts(rest) if piece.geom_type == "LineString"]
    keep += lines
    layer.StartTransaction()
    for fid, _elev, _wkb in old:
        layer.DeleteFeature(fid)
    for elev, g in keep:
        nf = ogr.Feature(defn)
        nf.SetField(FIELD, float(elev))
        nf.SetGeometry(ogr.CreateGeometryFromWkb(shapely.to_wkb(g)))
        layer.CreateFeature(nf)
    layer.CommitTransaction()
    ds.ExecuteSQL(_round_sql(step), dialect="SQLite")
    ds = None


def _generate(src, path, step, snap=None):
    band = src.GetRasterBand(1)
    srs = osr.SpatialReference()
    srs.ImportFromWkt(src.GetProjection())
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
    layer = ds.CreateLayer("contours", srs, ogr.wkbLineString)
    layer.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    layer.CreateField(ogr.FieldDefn(FIELD, ogr.OFTReal))
    # GDAL's contour options take field positions, not names: id is field 0, ELEV field 1
    gdal.ContourGenerateEx(band, layer, options=_options(step, snap))
    _smooth(layer, srs)
    ds.ExecuteSQL(_round_sql(step), dialect="SQLite")
    ds = None


def _smooth(layer, srs):
    """Every line smoothed as natural ground is (ridge_core.newcontours.smoothed; 0.70.0, Fen 261215: "scalloped
    rough contours" where the DEM's cells show): the raster's contours are the ground as it was found."""
    import shapely

    from .ridge_core import newcontours

    try:
        per_unit = float(srs.GetLinearUnits() or 1.0)
    except Exception:  # noqa: BLE001 (no units said: metres, GDAL's own default)
        per_unit = 1.0
    ft = 0.3048 / per_unit
    layer.StartTransaction()
    for f in layer:
        g = shapely.from_wkb(bytes(f.GetGeometryRef().ExportToWkb()))
        if g.geom_type != "LineString" or len(g.coords) < 3:
            continue
        c = newcontours.smoothed(g, ft)
        if len(c) >= 2:
            f.SetGeometry(ogr.CreateGeometryFromWkb(shapely.to_wkb(shapely.LineString(c))))
            layer.SetFeature(f)
    layer.CommitTransaction()


def _options(step, snap=None):
    """Levels a nudge below each multiple of step (see ridge_core.contours); with snap (the project's contour offset,
    0.77.0), that far below, at most a twentieth of the interval as the TIN's contours are."""
    below = LEVEL_NUDGE if snap is None else max(LEVEL_NUDGE, min(float(snap), step / 20.0))
    return [f"LEVEL_INTERVAL={step}", f"LEVEL_BASE={-below}", "ID_FIELD=0", "ELEV_FIELD=1"]


def _round_sql(step):
    """Report each nudged level as the elevation itself."""
    return f'UPDATE contours SET "{FIELD}" = ROUND("{FIELD}" / {step}) * {step}'


def _patch_contours(raster_path, base, region, path, step, snap=None):
    import shutil

    import shapely

    shutil.copyfile(base, path)
    ds = ogr.Open(str(path), 1)
    layer = ds.GetLayer(0)
    defn = layer.GetLayerDefn()
    xmin, ymin, xmax, ymax = region.bounds
    layer.SetSpatialFilterRect(xmin, ymin, xmax, ymax)
    # Read every contour touching the graded area first, then change the file in one
    # transaction. (Until 0.8.0 each line was deleted while the layer was still being read and
    # each change was written to disk on its own: 11 of the 19 s of a Refresh on RDG's
    # Site C project. Same contours, about a tenth of a second.)
    old = [(f.GetFID(), f.GetField(FIELD), bytes(f.GetGeometryRef().ExportToWkb())) for f in layer]
    layer.SetSpatialFilter(None)
    keep = []
    for _fid, elev, wkb in old:
        rest = shapely.from_wkb(wkb).difference(region)
        keep += [(elev, piece) for piece in getattr(rest, "geoms", [rest]) if not piece.is_empty]
    # contour the graded area (plus a margin) from the new raster, then clip to the region
    margin = (xmax - xmin) * 0.02 + 1.0
    win = gdal.Translate(
        "", str(raster_path), format="MEM", projWin=[xmin - margin, ymax + margin, xmax + margin, ymin - margin]
    )
    tmp_ds = ogr.GetDriverByName("Memory").CreateDataSource("")
    srs = osr.SpatialReference()
    srs.ImportFromWkt(win.GetProjection())
    tl = tmp_ds.CreateLayer("c", srs, ogr.wkbLineString)
    tl.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    tl.CreateField(ogr.FieldDefn(FIELD, ogr.OFTReal))
    gdal.ContourGenerateEx(win.GetRasterBand(1), tl, options=_options(step, snap))
    for f in tl:
        g = shapely.from_wkb(bytes(f.GetGeometryRef().ExportToWkb())).intersection(region)
        keep += [
            (round(f.GetField(FIELD) / step) * step, piece)
            for piece in getattr(g, "geoms", [g])
            if not piece.is_empty and piece.geom_type == "LineString"
        ]
    layer.StartTransaction()
    for fid, _elev, _wkb in old:
        layer.DeleteFeature(fid)
    for elev, g in keep:
        if g.geom_type != "LineString":
            continue
        nf = ogr.Feature(defn)
        nf.SetField(FIELD, float(elev))
        nf.SetGeometry(ogr.CreateGeometryFromWkb(shapely.to_wkb(g)))
        layer.CreateFeature(nf)
    layer.CommitTransaction()
    ds.ExecuteSQL(_round_sql(step), dialect="SQLite")
    ds = None
