"""PDAL in QGIS: found by itself (ridge_core.pdaltools), with a path saved once as a fallback."""

from __future__ import annotations

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QSettings

SETTING = "ridge/pdal_path"


def tools(log=None):
    from .ridge_core.pdaltools import PdalTools

    return PdalTools(QSettings().value(SETTING, "") or "", QgsApplication.prefixPath(), log=log)


def save_path(path: str):
    QSettings().setValue(SETTING, path or "")


def ground_dem_from_cloud(src, out_tif, target_crs, z_scale=1.0, resolution=1.0, progress=None, log=None) -> dict:
    """A ground DEM from a point cloud (ridge_core.lidar.GroundDem), in the project's CRS."""
    from .ridge_core.lidar import GroundDem

    t = tools(log)
    srs = target_crs.authid() if target_crs is not None and target_crs.isValid() else None
    return GroundDem(t, log=log).build(src, out_tif, srs, z_scale, resolution, progress)
