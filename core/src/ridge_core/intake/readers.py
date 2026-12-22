"""File readers used outside QGIS (tests, command line).

Inside QGIS the adapter reads through QGIS/GDAL instead; the core functions
only ever receive numpy arrays, shapely geometries, and attribute dicts.
"""

from __future__ import annotations

import numpy as np
import shapely


def read_dem(path, bounds=None):
    """Return (z, geotransform, nodata, epsg), optionally clipped to bounds."""
    import rasterio
    import rasterio.windows

    with rasterio.open(path) as r:
        window = None
        if bounds is not None:
            window = rasterio.windows.from_bounds(*bounds, r.transform).round_offsets().round_lengths()
            window = window.intersection(rasterio.windows.Window(0, 0, r.width, r.height))
        z = r.read(1, window=window).astype(float)
        t = r.window_transform(window) if window is not None else r.transform
        nodata = r.nodata
        if nodata is not None:
            z[z == np.float32(nodata)] = np.nan
        return z, (t.c, t.a, 0.0, t.f, 0.0, t.e), None, r.crs.to_epsg()


def read_vector(path):
    """Return (geometries, records, schema, epsg)."""
    import pyproj
    from pyogrio.raw import read

    meta, _fids, geom, fields = read(path)
    geoms = shapely.from_wkb(geom)
    names = list(meta["fields"])
    schema = {n: str(t) for n, t in zip(names, meta["dtypes"])}
    records = [dict(zip(names, (col[i] for col in fields))) for i in range(len(geoms))]
    epsg = pyproj.CRS.from_user_input(meta["crs"]).to_epsg()
    return geoms, records, schema, epsg


def write_vector(path, geoms, records, schema, epsg):
    """Write geometries and records to a Shapefile (outside QGIS)."""
    from pyogrio.raw import write

    names = list(schema)
    cols = []
    for n in names:
        vals = [r.get(n) for r in records]
        kind = schema[n]
        if kind.startswith("int") and all(v is not None for v in vals):
            cols.append(np.array(vals, dtype=np.int64))
        elif kind.startswith(("int", "float")):
            cols.append(np.array([np.nan if v is None else v for v in vals], dtype=float))
        else:
            cols.append(np.array(vals, dtype=object))
    gtype = geoms[0].geom_type
    write(
        path,
        shapely.to_wkb(geoms),
        cols,
        fields=names,
        geometry_type=gtype,
        crs=f"EPSG:{epsg}",
        driver="ESRI Shapefile",
    )
