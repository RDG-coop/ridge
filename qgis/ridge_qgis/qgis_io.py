"""Reading source data through QGIS and GDAL (no rasterio, pyogrio or pyproj).

Everything returned is plain numpy / shapely / dicts for Ridge Core.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from osgeo import gdal
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsUnitTypes,
    QgsVectorLayer,
)

from .compat import to_python
from .ridge_core.units import _KNOWN, LengthUnit

gdal.UseExceptions()


def crs_length_unit(crs: QgsCoordinateReferenceSystem) -> LengthUnit:
    """Length unit of a projected CRS, distinguishing US survey and international feet.

    The PROJ definition is the authority. QGIS's own mapUnits() reports US
    survey foot systems as international feet in some versions (3.34), which
    would silently shift state plane coordinates by about 2 ppm."""
    from .ridge_core.units import INTERNATIONAL_FOOT, METRE, US_SURVEY_FOOT

    if crs.isGeographic():
        raise ValueError(f"{crs.authid()} is geographic; Ridge needs a projected CRS")
    tokens = dict(t.lstrip("+").split("=", 1) for t in crs.toProj().split() if "=" in t)
    units = tokens.get("units")
    by_name = {"m": METRE, "us-ft": US_SURVEY_FOOT, "ft": INTERNATIONAL_FOOT}
    if units in by_name:
        return by_name[units]
    if "to_meter" in tokens:
        factor = float(tokens["to_meter"])
    else:
        factor = QgsUnitTypes.fromUnitToUnitFactor(crs.mapUnits(), Qgis.DistanceUnit.Meters)
    for unit in _KNOWN:
        if abs(unit.metres - factor) < 1e-9:
            return unit
    raise ValueError(f"{crs.authid()} uses an unsupported unit ({factor} m)")


def epsg_of(crs: QgsCoordinateReferenceSystem) -> int:
    """EPSG code of a QGIS CRS.

    0.97.0 (Fen 261219: "CRS NAD83(NSRS2007) / Massachusetts Mainland (ftUS) + NAVD88 height (ftUS) has no EPSG
    code"): a compound system (a map projection and a height system together) has no one code; its map projection's
    is used, the height system set aside, and that said in the log. Ridge's heights are the project's length unit,
    as the DEM gives them."""
    auth = crs.authid()
    if auth.upper().startswith("EPSG:"):
        code = auth.split(":", 1)[1]
        if code.isdigit():
            return int(code)
        if "+" in code and code.split("+")[0].isdigit():  # ("EPSG:3586+6360": the map projection's, first)
            return _said_compound(crs, int(code.split("+")[0]))
    horizontal = getattr(crs, "horizontalCrs", None)  # (QGIS 3.38 and later)
    if horizontal is not None:
        h = horizontal()
        if h.isValid() and h.authid().upper().startswith("EPSG:") and h.authid().split(":", 1)[1].isdigit():
            return _said_compound(crs, int(h.authid().split(":", 1)[1]))
    try:  # (any other: matched by PROJ, its map projection when it is compound)
        from pyproj import CRS

        c = CRS.from_wkt(crs.toWkt(Qgis.CrsWktVariant.Preferred if hasattr(Qgis, "CrsWktVariant") else 4))
        if c.is_compound and c.sub_crs_list:
            c = c.sub_crs_list[0]
        found = c.to_epsg(min_confidence=70)
    except Exception:  # noqa: BLE001 (no pyproj, or PROJ can't read it: said below)
        found = None
    if found:
        return _said_compound(crs, int(found))
    raise ValueError(
        f"The coordinate system {auth or crs.description()} has no EPSG code, and none matches it: set the layer's "
        "coordinate system to its map projection alone (Layer Properties › Source)"
    )


def _said_compound(crs, code: int) -> int:
    from .ridge_core import log as ridge_log

    ridge_log.note(
        f"{crs.description() or crs.authid()}: Ridge uses its map projection, EPSG:{code} (no one EPSG code "
        "covers it all; its height system is set aside, heights read as the DEM gives them)"
    )
    return code


def read_dem(path: str, bounds=None):
    """(z, geotransform) clipped to bounds (xmin, ymin, xmax, ymax); nodata -> NaN."""
    ds = gdal.Open(path)
    if ds is None:
        raise OSError(f"cannot open {path}")
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    band = ds.GetRasterBand(1)
    c0, r0, c1, r1 = 0, 0, ds.RasterXSize, ds.RasterYSize
    if bounds is not None:
        xmin, ymin, xmax, ymax = bounds
        c0 = max(0, int(math.floor((xmin - x0) / dx)))
        c1 = min(ds.RasterXSize, int(math.ceil((xmax - x0) / dx)))
        r0 = max(0, int(math.floor((ymax - y0) / dy)))
        r1 = min(ds.RasterYSize, int(math.ceil((ymin - y0) / dy)))
    if c1 <= c0 or r1 <= r0:
        raise ValueError("the working area does not overlap the DEM")
    # read raw float32 bytes rather than via gdal_array, which breaks when
    # GDAL and numpy were built against different numpy versions
    w, h = c1 - c0, r1 - r0
    raw = band.ReadRaster(c0, r0, w, h, buf_type=gdal.GDT_Float32)
    z = np.frombuffer(raw, dtype=np.float32).reshape(h, w).astype(float)
    nd = band.GetNoDataValue()
    if nd is not None:
        z[z == np.float32(nd)] = np.nan
    gt = (x0 + c0 * dx, dx, 0.0, y0 + r0 * dy, 0.0, dy)
    return z, gt


def dem_cell_count(path: str, bounds) -> int:
    """Number of DEM cells inside bounds (for estimates)."""
    ds = gdal.Open(path)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    xmin, ymin, xmax, ymax = bounds
    w = min(ds.RasterXSize * abs(dx), xmax - xmin) / abs(dx)
    h = min(ds.RasterYSize * abs(dy), ymax - ymin) / abs(dy)
    return int(max(w, 0) * max(h, 0))


def _kind(field) -> str:
    name = field.typeName().lower()
    if any(k in name for k in ("int", "integer")):
        return "int64"
    if any(k in name for k in ("real", "double", "float", "decimal", "numeric")):
        return "float64"
    if "bool" in name:
        return "bool"
    if "date" in name or "time" in name:
        return "datetime"
    return "object"


def _shapely_of(g):
    """A QGIS geometry as shapely. A "line" with a single point (shapefiles and CAD exports have them;
    GEOS refuses them) comes back as that point (Fen 261203, Site B's grading layers)."""
    wkb = bytes(g.asWkb())
    if not wkb:
        return None
    try:
        return shapely.from_wkb(wkb)
    except shapely.errors.GEOSException:
        pts = [(v.x(), v.y(), v.z()) if v.is3D() else (v.x(), v.y()) for v in g.vertices()]
        if not pts:
            return None
        return shapely.Point(pts[0]) if len({p[:2] for p in pts}) == 1 else shapely.LineString(pts)


def read_layer(layer: QgsVectorLayer, target_crs: QgsCoordinateReferenceSystem):
    """(geometries in target CRS, records, schema)."""
    xform = None
    if layer.crs() != target_crs:
        xform = QgsCoordinateTransform(layer.crs(), target_crs, QgsProject.instance())
    names = [f.name() for f in layer.fields()]
    schema = {f.name(): _kind(f) for f in layer.fields()}
    geoms, records = [], []
    for feat in layer.getFeatures():
        g = feat.geometry()
        if g is None or g.isEmpty():
            continue
        if xform is not None:
            g.transform(xform)
        geoms.append(_shapely_of(g))
        records.append({n: to_python(feat[n]) for n in names})
    return geoms, records, schema
