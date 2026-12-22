"""Where the stored ground's heights come from, by mesh (0.77.0, Fen 261216: "the DEM stays the truth, and then
... flesh out the terrain precision section ... so I can compare and contrast the effect of different options").

Terrain Precision's mesh for a zone says how its ground is built from the survey:

    grid        every DEM cell, two triangles to each (as Ridge built graded ground until 0.77)
    triangles   a TIN of the DEM within the zone's tolerance
    smoothed    the DEM smoothed first (a Gaussian whose width is the zone's "smooth", in feet), then a TIN
    lidar       a TIN of a point cloud's ground points (class 2), within the tolerance

Every mesh is read here as heights at the DEM's own cells (GroundSource.read), so the tiles keep the DEM's
layout: their edges meet their neighbours' exactly whatever each is built from, cut and fill are still counted
at the DEM's cells, and the DEM stays the record (the built ground's distance from it is measured and shown:
terrain_display.built). A lidar TIN read at the cells and simplified within the tolerance is the points' own
surface within that tolerance. Outside the points (or where the DEM has no data) the DEM is used, and said.

Why (docs/briefs: hardscape-contours-stepback, and Fen's Site A): every 1.64 ft cell of a lidar
DEM carries its noise, about the size of the contours drawn from it; Civil 3D and the GIS literature build the
ground as a surface fitted to the data first (thinned, smoothed), then contour that.
"""

from __future__ import annotations

import json

import numpy as np

from . import log

MESHES = ("grid", "coarse", "triangles", "quality", "lidar", "smoothed",  # ("smoothed": 0.77's, read as triangles)
          "grid_fit", "lattice", "isotropic")  # (0.81.0)  # fmt: skip
NOISE_CLASSES = (7, 18)  # low and high noise (ASPRS): never ground
GROUND_CLASS = 2
POINT_BUDGET = 40_000_000  # points read from a cloud at most (its window only, at full detail)


class LidarMissing(RuntimeError):
    """The lidar mesh was chosen, but its points can't be read here (said in the panel)."""


class GroundSource:
    """Heights at the DEM's cells for one mesh: read(col, row, ncols, nrows) as DemReader.read does.

    reader: the DEM (survey.DemReader). smooth: the Gaussian's width (sigma) in project units, for "smoothed".
    cloud: the point cloud element, for "lidar". notes: what was said while reading (outside the points ...)."""

    def __init__(self, project, reader, mesh: str = "grid", smooth: float = 0.0, cloud=None):
        if mesh not in MESHES:
            raise ValueError(f"mesh {mesh!r}")
        self.project, self.reader, self.mesh = project, reader, mesh
        self.smooth = float(smooth or 0.0)
        self.cloud = cloud
        self.notes: list[str] = []
        self._lidar = None
        gt = reader.geotransform
        self._cell = abs(project.local_gt(gt)[1]) if project is not None else abs(gt[1])

    # ------------------------------------------------------------------ reading

    def read(self, col, row, ncols, nrows) -> np.ndarray:
        """The heights at a window's cells: the DEM's or the lidar's, smoothed when a smoothing is set (0.79.0: an
        amount for any mesh)."""
        if self.smooth > 0:
            return self._smoothed(col, row, ncols, nrows)
        return self._raw(col, row, ncols, nrows)

    def _raw(self, col, row, ncols, nrows):
        if self.mesh == "lidar":
            return self._from_points(col, row, ncols, nrows)
        return self.reader.read(col, row, ncols, nrows)

    def _smoothed(self, col, row, ncols, nrows):
        sigma = self.smooth / self._cell  # in cells
        m = int(np.ceil(3.0 * sigma)) + 1  # the filter's reach: read beyond the block so its edges are as inside
        c0, r0 = max(0, col - m), max(0, row - m)
        c1 = min(self.reader.width, col + ncols + m)
        r1 = min(self.reader.height, row + nrows + m)
        z = np.asarray(self._raw(c0, r0, c1 - c0, r1 - r0), float)
        bad = ~np.isfinite(z)
        if bad.all():
            return z[row - r0 : row - r0 + nrows, col - c0 : col - c0 + ncols]
        zs = gaussian(np.where(bad, np.nanmean(z), z), sigma, weights=(~bad).astype(float))
        zs[bad] = np.nan
        return zs[row - r0 : row - r0 + nrows, col - c0 : col - c0 + ncols]

    def _from_points(self, col, row, ncols, nrows):
        z = np.asarray(self.reader.read(col, row, ncols, nrows), float)
        f = self._points()
        x0, dx, _, y0, _, dy = self.reader.geotransform
        cx = x0 + (col + np.arange(ncols) + 0.5) * dx - f["ox"]
        cy = y0 + (row + np.arange(nrows) + 0.5) * dy - f["oy"]
        gx, gy = np.meshgrid(cx, cy)
        zi = f["sampler"].sample(np.column_stack([gx.ravel(), gy.ravel()])).reshape(gx.shape)
        got = np.isfinite(zi)
        if (~got & np.isfinite(z)).any() and "outside" not in f:
            f["outside"] = True
            self.notes.append("Part of the ground lies outside the lidar points: the DEM is used there")
        return np.where(got, zi, z)

    def _points(self) -> dict:
        """The cloud's ground points over the DEM's window, as a linear interpolator (built once)."""
        if self._lidar is not None:
            return self._lidar
        from . import pointclouds, survey
        from .sampling import TinSampler
        from .terrain import Tin
        from .tin import _cdt_dropping

        el = self.cloud
        if el is None:
            raise LidarMissing("Choose the lidar points (a point cloud of this project) for the lidar mesh")
        info = pointclouds.info(el)
        path = pointclouds.locate(self.project, el)
        if path is None:
            raise LidarMissing(f"The lidar points ({el.Name}) can't be found on this computer")
        epsg = info.get("EPSG")
        if epsg and self.project is not None and int(epsg) != int(self.project.epsg):
            raise LidarMissing(
                f"{el.Name} is in EPSG:{epsg}, the project in EPSG:{self.project.epsg}: bring it in in the project's "
                "coordinate system first"
            )
        ref = survey.reference(self.project) or {}
        col, row, ncols, nrows = json.loads(ref["Window"]) if ref.get("Window") else (0, 0, 0, 0)
        x0, dx, _, y0, _, dy = self.reader.geotransform
        if ncols:
            xs = sorted((x0 + col * dx, x0 + (col + ncols) * dx))
            ys = sorted((y0 + row * dy, y0 + (row + nrows) * dy))
            pad = 5.0 * abs(dx)
            bounds = (xs[0] - pad, ys[0] - pad, xs[1] + pad, ys[1] + pad)
        else:
            bounds = None
        try:
            xyz, _rgb, cls = pointclouds.read_for_display(path, (0.0, 0.0, 0.0), budget=POINT_BUDGET, bounds=bounds)
        except ImportError:  # (QGIS has no laspy: PDAL reads them, as it converts clouds)
            xyz, cls = _with_pdal(path, bounds)
        keep = cls == GROUND_CLASS
        if not keep.any():
            raise LidarMissing(f"{el.Name} has no ground points (class 2): classify it first")
        xyz = xyz[keep]
        t = np.asarray(json.loads(info.get("Transform") or "[]") or np.eye(4), float)
        if t.shape == (4, 4) and not np.allclose(t, np.eye(4)):  # (its alignment to the survey)
            xyz = (np.column_stack([xyz, np.ones(len(xyz))]) @ t.T)[:, :3]
        xyz = xyz[np.isfinite(xyz).all(axis=1)]
        ox, oy = float(np.mean(xyz[:, 0])), float(np.mean(xyz[:, 1]))  # (small numbers for the triangulation)
        xy = xyz[:, :2] - [ox, oy]
        xy, first = np.unique(np.round(xy, 3), axis=0, return_index=True)  # (one point per spot)
        v, t = _cdt_dropping(xy, np.zeros((0, 2), np.int64))  # (Delaunay: PythonCDT, which both apps carry)
        v = np.asarray(v, float)[:, :2]
        z = xyz[first, 2]
        if len(v) != len(xy):  # (a point dropped or moved: heights by nearest)
            from .sampling import nearest_index

            z = z[nearest_index(xy, v)]
        tin = Tin(np.column_stack([v, z]), np.asarray(t, np.int64), None)
        self._lidar = {"sampler": TinSampler(tin), "ox": ox, "oy": oy, "n": len(xy)}
        log.note(f"Lidar ground: {len(xy):,} points of {el.Name}")
        return self._lidar


def _with_pdal(path, bounds):
    """(xyz map, classification) of a cloud's ground points in bounds, read by PDAL (its bindings or command) into
    a text file. Raises LidarMissing when PDAL can't be found either."""
    import os
    import tempfile

    from .pdaltools import PdalNotFound, PdalTools

    reader = {"type": "readers.copc" if str(path).lower().endswith(".copc.laz") else "readers.las",
              "filename": str(path)}  # fmt: skip
    stages = [reader]
    if bounds is not None:
        stages.append({"type": "filters.crop", "bounds": f"([{bounds[0]}, {bounds[2]}], [{bounds[1]}, {bounds[3]}])"})
    stages.append({"type": "filters.range", "limits": f"Classification[{GROUND_CLASS}:{GROUND_CLASS}]"})
    fd, out = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    stages.append({"type": "writers.text", "filename": out, "order": "X,Y,Z", "keep_unspecified": False,
                   "precision": 3})  # fmt: skip
    try:
        PdalTools().run(stages, "Reading the lidar ground points")
        xyz = np.loadtxt(out, delimiter=",", skiprows=1, ndmin=2)
    except PdalNotFound as e:
        raise LidarMissing("Reading lidar points needs laspy or PDAL, and this app has neither") from e
    finally:
        try:
            os.unlink(out)
        except OSError:
            pass
    return xyz.reshape(-1, 3), np.full(len(xyz), GROUND_CLASS, np.uint8)


def gaussian(z, sigma: float, weights=None) -> np.ndarray:
    """A Gaussian smoothing of a grid, its width sigma in cells, its edges as the nearest cell (numpy alone: Blender
    has no scipy). weights: 1 where a cell counts, 0 where it doesn't (nodata), so those don't pull on the rest."""
    z = np.asarray(z, float)
    if sigma <= 0:
        return z.copy()
    r = int(np.ceil(3.0 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    w = np.ones_like(z) if weights is None else np.asarray(weights, float)

    def blur(a):
        for axis in (0, 1):
            p = np.pad(a, [(r, r) if i == axis else (0, 0) for i in range(2)], mode="edge")
            n = a.shape[axis]
            a = sum(k[i] * np.take(p, np.arange(i, i + n), axis=axis) for i in range(len(k)))
        return a

    num, den = blur(z * w), blur(w)
    return np.where(den > 1e-9, num / np.maximum(den, 1e-12), z)


def settings_of(project, zone: str, mode: str = "exact") -> dict:
    """A zone's settings as Terrain Precision has them (the project area's for the mode; the others' are one)."""
    from . import terrain_display

    return terrain_display.precision(project)[mode if zone == "project" else "exact"][zone]


def source_for(project, reader, zone: str, settings: dict | None = None) -> GroundSource:
    """The GroundSource of a zone's Exact settings (what the stored ground is built from), or of settings given."""
    from . import terrain_display

    s = settings if settings is not None else settings_of(project, zone)
    mesh = s.get("mesh", "grid")
    cloud = terrain_display.lidar_cloud(project) if mesh == "lidar" else None
    return GroundSource(project, reader, mesh, terrain_display.smoothing_of(s), cloud)


def terrain_display_smoothing(settings: dict) -> float:
    from . import terrain_display

    return terrain_display.smoothing_of(settings)


def terrain_display_cloud(project, settings: dict):
    from . import terrain_display

    return terrain_display.lidar_cloud(project) if settings.get("mesh") == "lidar" else None
