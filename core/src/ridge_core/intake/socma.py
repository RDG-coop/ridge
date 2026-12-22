"""The study's map of today's soil carbon (SOCMA, 0-100 cm), read over the site's soil units (0.33, QGIS only: it
needs GDAL). The map is streamed from the study's cloud bucket (its Cloud Optimized GeoTIFF), only the window
over the site, at a coarse cell: each cell's carbon tells its land cover (soilcarbon.infer), and each soil unit
keeps the shares of its cells' covers (soilcarbon.set_existing_cover). Never silently: what was read, and what
couldn't be, is said."""

from __future__ import annotations

import time

import numpy as np

from .. import soilcarbon, soils
from ..pset_cache import cached_pset

CELL_FT = 10.0  # the cell the map is read at (the map's own is 1 m; the shares don't need it)


def read_map(project, tbl=None, source: str = soilcarbon.COG_100, cell_ft: float = CELL_FT) -> list[str]:
    """Each soil unit's existing land cover from the map. Returns what was done, said."""
    from osgeo import gdal

    gdal.UseExceptions()
    tbl = tbl if tbl is not None else soilcarbon.table(project)
    if not tbl:
        return ["Soil carbon: the study's table isn't in the office library yet, so the map can't be read"]
    units = [u for u in soils.units(project) if (cached_pset(u, soils.PSET) or {}).get("MapUnitKey")]
    if not units:
        return ["Soil carbon: no soil units with a map unit key to read the map over"]
    areas = [soils._area_of(u) for u in units]
    xs = np.concatenate([np.asarray(a.bounds)[[0, 2]] for a in areas if a is not None])
    ys = np.concatenate([np.asarray(a.bounds)[[1, 3]] for a in areas if a is not None])
    (e0, n0), (e1, n1) = project.to_map_xy(xs.min(), ys.min()), project.to_map_xy(xs.max(), ys.max())
    cell = cell_ft * 0.3048 / project.length_unit.metres  # (the CRS's own units are the project's)
    try:
        ds = gdal.Warp(
            "", source, format="MEM", dstSRS=f"EPSG:{project.epsg}", outputBounds=(e0, n0, e1, n1),
            xRes=cell, yRes=cell, resampleAlg="average",
        )  # fmt: skip
    except RuntimeError as e:
        return [f"Soil carbon: the study's map couldn't be read ({e}): set the existing land cover by hand"]
    band = ds.GetRasterBand(1)
    z = band.ReadAsArray().astype(float)
    nd = band.GetNoDataValue()
    gt = ds.GetGeoTransform()
    rows, cols = np.mgrid[0 : z.shape[0], 0 : z.shape[1]]
    e = gt[0] + (cols + 0.5) * gt[1]
    n = gt[3] + (rows + 0.5) * gt[5]
    ok = np.isfinite(z) & (z != nd if nd is not None else True) & (z >= 0)
    lx, ly = project.to_local_xy(e[ok], n[ok])
    got = soilcarbon.covers_from_map(project, tbl, np.column_stack([lx, ly]), z[ok])
    when = time.strftime("%Y-%m-%d")
    for u, tally in got.items():
        soilcarbon.set_existing_cover(project, u, tally, f"the study's map, {when}")
    left = [u.Name or "?" for u in units if u not in got]
    out = [f"Soil carbon: existing land cover read from the study's map for {len(got)} soil "
           f"unit{'s' if len(got) != 1 else ''}"]  # fmt: skip
    if left:
        out.append(
            f"No map there (outside Massachusetts?) for: {', '.join(left[:6])}" + ("…" if len(left) > 6 else "")
        )
    return out
