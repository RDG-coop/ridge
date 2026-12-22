"""The Contours Overlay traced as QGIS shows contours (0.19, Fen 261201: "they are rendering differently, and this is
causing issues where those differences are showing up in the new contours").

The contours QGIS shows are GDAL's, traced on the terrain rasters (contours.py), and since 0.64.0 the Ending
contours where the state changed the ground are traced on its tiles' own triangles (contours.contour_file_tin), as
Blender and the DXF trace them. The overlay is taken from the same contour files the layers show. New Contours are
the core's own (ridge_core.newcontours.changed: the To contour less the From contour's thin band, with tie-ins),
the same in both apps and in the DXF (0.64.0, Fen 261214: "the new contours are still very oddly formed around
hardscape").
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from osgeo import gdal, ogr

from . import contours, raster
from .ridge_core import compare, phases, survey
from .ridge_core import contours as contours_core
from .ridge_core.contours import FIELD

DIFFERS = 1e-3  # project units: where two terrains differ for the overlay


def terrain_of(project, sid, which):
    """(state, kind) whose raster is the terrain a comparison id names ("start:<phase>", "<phase>",
    "survey"), as ridge_core.compare.reference_view reads it; kind "SURVEY" for the DEM itself."""
    against = compare.resolve(project, sid, which)
    pid = phases.phase_of_state(project, sid)
    if against == "survey":
        return None, "SURVEY"
    if against.startswith("start"):
        other = against.partition(":")[2] or pid
        return (sid if other == pid else phases.base_of(project, other)), "EXISTING"
    return phases.base_of(project, against), "FINISHED"


def raster_of(project, sid, kind) -> Path | None:
    if kind == "SURVEY":
        return survey.locate_dem(project)
    return raster.terrain_raster_file(project, sid, kind)


def contour_file_of(project, sid, kind, step) -> Path | None:
    """The contour file QGIS shows for this terrain (made just as LayersMixin.prepare_display makes it)."""
    path = raster_of(project, sid, kind)
    if path is None:
        return None
    if kind == "FINISHED":
        ex = raster.terrain_raster_file(project, sid, "EXISTING")
        base = contours.contour_file(ex, step, snap=contours_core.snap(project)) if ex else None
        return contours.contour_file_tin(project, sid, path, step, base)
    return contours.contour_file(path, step, snap=contours_core.snap(project))


def segments(project, path):
    """A contour file's lines as segments (n, 2, 3) local, at their levels (local heights), and the levels."""
    oh = project.origin[2]
    ds = ogr.Open(str(path))
    layer = ds.GetLayer(0)
    segs, levels = [], []
    for f in layer:
        g = f.GetGeometryRef()
        if g is None:
            continue
        lev = float(f.GetField(FIELD)) - oh
        parts = [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())] if g.GetGeometryCount() else [g]
        for part in parts:
            xy = np.array(part.GetPoints() or [], float)
            if len(xy) < 2:
                continue
            lx, ly = project.to_local_xy(xy[:, 0], xy[:, 1])
            pts = np.column_stack([lx, ly, np.full(len(xy), lev)])
            segs.append(np.stack([pts[:-1], pts[1:]], axis=1))
            levels.append(np.full(len(xy) - 1, lev))
    ds = None
    if not segs:
        return np.zeros((0, 2, 3)), np.zeros(0)
    return np.concatenate(segs), np.concatenate(levels)


class Heights:
    """A terrain raster's heights at local points (the cell's value; NaN off it or on nodata)."""

    def __init__(self, project, path):
        self.project = project
        ds = gdal.Open(str(path))
        band = ds.GetRasterBand(1)
        self.z = band.ReadAsArray().astype(float)
        nod = band.GetNoDataValue()
        if nod is not None:
            self.z[self.z == nod] = np.nan
        self.gt = ds.GetGeoTransform()
        ds = None

    def at(self, xy):
        xy = np.asarray(xy, float)
        e, n = self.project.to_map_xy(xy[:, 0], xy[:, 1])
        x0, dx, _, y0, _, dy = self.gt
        c = np.floor((e - x0) / dx).astype(np.int64)
        r = np.floor((n - y0) / dy).astype(np.int64)
        ok = (c >= 0) & (r >= 0) & (c < self.z.shape[1]) & (r < self.z.shape[0])
        out = np.full(len(xy), np.nan)
        out[ok] = self.z[r[ok], c[ok]]
        return out


class ContourCompareMixin:
    """RidgeSession's overlay and new contours, from the contour files QGIS shows (see the module)."""

    def contours_overlay_segments(self, interval=1.0):
        if self.project is None or not self.contours.contours_overlay:
            return np.zeros((0, 2, 3)), np.zeros(0)
        p = self.project
        sid_r, kind_r = terrain_of(p, self.sid, self.contours.contours_overlay)
        ref_file = contour_file_of(p, sid_r, kind_r, interval)
        shown, ref = raster.terrain_raster_file(p, self.sid, "FINISHED"), raster_of(p, sid_r, kind_r)
        if ref_file is None or shown is None or ref is None:  # (no DEM: Ridge's own tracing)
            return self.contours.contours_overlay_segments(interval)
        if Path(shown) == Path(ref):
            return np.zeros((0, 2, 3)), np.zeros(0)  # the terrain shown itself: nothing to add
        segs, levels = segments(p, ref_file)
        if not len(segs):
            return segs, levels
        mid = segs.mean(axis=1)[:, :2]
        d = np.abs(Heights(p, ref).at(mid) - Heights(p, shown).at(mid))
        keep = ~(d <= DIFFERS)  # (where either is unknown: kept)
        return segs[keep], levels[keep]
