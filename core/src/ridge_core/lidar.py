"""Lidar processing as PDAL pipelines: the steps of RDG's lidar models, in one place.

RDG's QGIS models (Lidar Scan: Steps 1-3, Z-Correction Raster, Process State Lidar) were
split into many runs by limits of QGIS's model builder (TIN interpolation can't run inside a
model, a merge node can't take a model's output, the transform node overflowed on large
rotations). Here each step is a PDAL pipeline built by a small class, and Ridge's Processing
scripts run them start to finish (extensions/lidar). The defaults are the models' own, so the
results match; improvements are listed in docs/ARCHITECTURE.md as suggestions, not applied.

Conventions kept from the models and RDG's scripts:
* the transform matrix: scale, then rotate (Ry · Rx · Rz), then translate (row-major 4x4);
* LAS offsets computed from the transformed bounds (no int32 overflow on large rotations);
* the four-point alignment (S1 S2 source, D1 D2 destination: a rigid 2D move and turn);
* ground: PDAL's SMRF with cell 1, scalar 1.25, slope 0.15, threshold 0.5, window 18.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SMRF = {"cell": 1.0, "scalar": 1.25, "slope": 0.15, "threshold": 0.5, "window": 18.0}
FEET_PER_METRE = 3.28084  # the models' Z scale for scans in metres reprojected to a feet CRS
SCALE = 0.001  # LAS coordinate scale


def transform_matrix(rx=0.0, ry=0.0, rz=0.0, tx=0.0, ty=0.0, tz=0.0, sx=1.0, sy=1.0, sz=1.0) -> list:
    """4x4 (row-major, 16 values) as pdal_wrench / RDG's Safe Offset transform: scale, then
    rotate (Ry · Rx · Rz, degrees), then translate."""
    ax, ay, az = (math.radians(v) for v in (rx, ry, rz))
    cx, sx_ = math.cos(ax), math.sin(ax)
    cy, sy_ = math.cos(ay), math.sin(ay)
    cz, sz_ = math.cos(az), math.sin(az)
    r = [
        [cy * cz + sy_ * sx_ * sz_, -cy * sz_ + sy_ * sx_ * cz, sy_ * cx],
        [cx * sz_, cx * cz, -sx_],
        [-sy_ * cz + cy * sx_ * sz_, sy_ * sz_ + cy * sx_ * cz, cy * cx],
    ]
    s = (sx, sy, sz)
    m = [[r[i][j] * s[j] for j in range(3)] for i in range(3)]
    return [*m[0], tx, *m[1], ty, *m[2], tz, 0.0, 0.0, 0.0, 1.0]


def compose(a: list, b: list) -> list:
    """The matrix doing a, then b."""
    return (np.array(b, float).reshape(4, 4) @ np.array(a, float).reshape(4, 4)).ravel().tolist()


def safe_offsets(matrix, bounds) -> tuple:
    """LAS header offsets for the output: the middle of the transformed bounding box, so the
    stored integers stay far from int32's limit (RDG's Safe Offset script)."""
    m = np.array(matrix, float).reshape(4, 4)
    xmin, ymin, zmin, xmax, ymax, zmax = bounds
    corners = np.array([[x, y, z, 1.0] for x in (xmin, xmax) for y in (ymin, ymax) for z in (zmin, zmax)])
    t = corners @ m.T
    return tuple(float((t[:, k].min() + t[:, k].max()) / 2) for k in range(3))


def azimuth(a, b) -> float:
    """QGIS's azimuth(): radians clockwise from north."""
    return math.atan2(b[0] - a[0], b[1] - a[1])


@dataclass
class Alignment:
    """RDG's four-point alignment (Lidar Scan: Step 2 - Process and Align): S1 S2 on the scan,
    D1 D2 where they belong. Z rotation and X/Y translation exactly as the model's expressions
    (with heights left blank, as the model's notes ask, it is a rigid move and turn)."""

    rotate_z: float
    tx: float
    ty: float

    @classmethod
    def from_points(cls, s1, s2, d1, d2) -> Alignment:
        s1, s2, d1, d2 = (np.array(list(p) + [0.0] * (3 - len(p)), float)[:3] for p in (s1, s2, d1, d2))
        s1, s2, d1, d2 = (np.nan_to_num(p) for p in (s1, s2, d1, d2))
        az_s, az_d = azimuth(s1, s2), azimuth(d1, d2)
        t = math.atan2(d2[2] - d1[2], math.hypot(*(d2[:2] - d1[:2]))) - math.atan2(
            s2[2] - s1[2], math.hypot(*(s2[:2] - s1[:2]))
        )
        psi = az_s - az_d
        c = math.cos(t) - 1
        sd, cd = math.sin(az_d), math.cos(az_d)
        rz = math.degrees(
            math.atan2(
                (c * sd * cd) * math.cos(psi) + (c * cd**2 + 1) * math.sin(psi),
                -(c * sd * cd) * math.sin(psi) + (c * cd**2 + 1) * math.cos(psi),
            )
        )
        sm, dm = (s1 + s2) / 2, (d1 + d2) / 2
        tx = dm[0] - (
            ((c * sd**2 + 1) * math.cos(psi) + (c * sd * cd) * math.sin(psi)) * sm[0]
            + (-(c * sd**2 + 1) * math.sin(psi) + (c * sd * cd) * math.cos(psi)) * sm[1]
            + (-sd * math.sin(t)) * sm[2]
        )
        ty = dm[1] - (
            ((c * sd * cd) * math.cos(psi) + (c * cd**2 + 1) * math.sin(psi)) * sm[0]
            + (-(c * sd * cd) * math.sin(psi) + (c * cd**2 + 1) * math.cos(psi)) * sm[1]
            + (-math.sin(t) * cd) * sm[2]
        )
        return cls(rz, tx, ty)

    def matrix(self) -> list:
        return transform_matrix(rz=self.rotate_z, tx=self.tx, ty=self.ty)


class Pipelines:
    """PDAL pipelines for RDG's lidar steps (lists of stages; run with ridge_core.pdaltools)."""

    @staticmethod
    def writer(path, offsets=None, extra_dims="all", copc=None) -> dict:
        path = str(path)
        if copc or (copc is None and path.lower().endswith(".copc.laz")):
            return {"type": "writers.copc", "filename": path, "forward": "all", "extra_dims": extra_dims}
        w = {"type": "writers.las", "filename": path, "forward": "all", "extra_dims": extra_dims}
        if offsets is not None:
            w.update(
                offset_x=offsets[0],
                offset_y=offsets[1],
                offset_z=offsets[2],
                scale_x=SCALE,
                scale_y=SCALE,
                scale_z=SCALE,
            )
            w["forward"] = "header,vlr"
        return w

    @classmethod
    def place(cls, src, out, matrix, bounds_after_reproject, assigned_srs=None, target_srs=None) -> list:
        """Lidar Scan Steps 1-2 in one run: assign the scan's CRS, reproject, then scale Z and
        move/turn (one matrix), with safe LAS offsets."""
        stages = [{"type": "readers.las", "filename": str(src)}]
        if assigned_srs or target_srs:
            r = {"type": "filters.reprojection", "out_srs": target_srs or assigned_srs}
            if assigned_srs:
                r["in_srs"] = assigned_srs
            stages.append(r)
        stages.append({"type": "filters.transformation", "matrix": " ".join(repr(float(v)) for v in matrix)})
        stages.append(cls.writer(out, safe_offsets(matrix, bounds_after_reproject)))
        return stages

    @staticmethod
    def ground_raster(src, out, resolution=1.0, classify=True, expression="Classification == 2") -> list:
        """The scan's ground as a raster (the models' Classify ground + Filter + Export to raster
        (using triangulation)): SMRF, keep ground, triangulate, rasterize."""
        stages = [{"type": "readers.las", "filename": str(src)}]
        if classify:
            stages.append({"type": "filters.smrf", **SMRF})
        stages += [
            {"type": "filters.expression", "expression": expression},
            {"type": "filters.delaunay"},
            {"type": "filters.faceraster", "resolution": float(resolution)},
            {"type": "writers.raster", "filename": str(out), "data_type": "float32", "nodata": -9999},
        ]
        return stages

    @classmethod
    def correct(cls, src, dz_raster, out, keep_dz=True, hag=True, classify=True) -> list:
        """Apply Vertical Correction Shear, then Classify ground and Height above ground (using
        triangulation, 10 neighbors): Z' = Z + DZ where the raster has a value; points outside
        it keep their height."""
        stages = [
            {"type": "readers.las", "filename": str(src)},
            {"type": "filters.colorization", "raster": str(dz_raster), "dimensions": "DZ:1"},
            {"type": "filters.assign", "value": "Z = Z + DZ WHERE DZ == DZ && DZ > -1e8 && DZ < 1e8"},
        ]
        stages += cls._ground_and_hag(classify, hag)
        dims = (["DZ=float64"] if keep_dz else []) + (["HeightAboveGround=float32"] if hag else [])
        w = cls.writer(out, extra_dims=",".join(dims))
        if not dims:
            w.pop("extra_dims")
        return stages + [w]

    @staticmethod
    def _ground_and_hag(classify=True, hag=True) -> list:
        out = [{"type": "filters.smrf", **SMRF}] if classify else []
        if hag:
            out.append({"type": "filters.hag_delaunay", "count": 10})
        return out

    @classmethod
    def correct_none(cls, src, out) -> list:
        """No vertical correction: classify ground and add Height Above Ground only."""
        return [{"type": "readers.las", "filename": str(src)}, *cls._ground_and_hag(), cls.writer(out)]

    @classmethod
    def state_lidar(cls, src, out, target_srs=None, z_scale=1.0, clip_wkt=None, keep=None) -> list:
        """Process State Lidar: clip to the area, reproject, scale Z (meters to feet), keep
        (an expression, e.g. Classification == 2 for ground only)."""
        stages = [{"type": "readers.las", "filename": str(src)}]
        if clip_wkt:
            stages.append({"type": "filters.crop", "polygon": clip_wkt})
        if target_srs:
            stages.append({"type": "filters.reprojection", "out_srs": target_srs})
        if z_scale and abs(z_scale - 1.0) > 1e-12:
            stages.append(
                {"type": "filters.transformation", "matrix": " ".join(map(repr, transform_matrix(sz=z_scale)))}
            )
        if keep:
            stages.append({"type": "filters.expression", "expression": keep})
        stages.append(cls.writer(out))
        return stages

    @staticmethod
    def dem(src, out, resolution=1.0, expression=None, method="tin") -> list:
        """A DEM from a cloud: "tin" (triangulated, as Export to raster (using triangulation))
        or "max" / "mean" / "idw" (as Export to raster)."""
        stages = [{"type": "readers.las", "filename": str(src)}]
        if expression:
            stages.append({"type": "filters.expression", "expression": expression})
        if method == "tin":
            stages += [
                {"type": "filters.delaunay"},
                {"type": "filters.faceraster", "resolution": float(resolution)},
                {"type": "writers.raster", "filename": str(out), "data_type": "float32", "nodata": -9999},
            ]
        else:
            stages.append(
                {
                    "type": "writers.gdal",
                    "filename": str(out),
                    "resolution": float(resolution),
                    "output_type": method,
                    "data_type": "float32",
                    "nodata": -9999,
                    "gdalopts": "COMPRESS=DEFLATE",
                }
            )
        return stages


class GroundDem:
    """A ground DEM made from a point cloud, to start a project from a point cloud instead of
    a DEM (RDG request 0.7.0), following RDG's Process State Lidar model: reproject to the
    project's CRS, scale heights (meters to feet) when asked, keep the ground points, then
    triangulate them into a raster. A cloud with no ground classified gets PDAL's SMRF first
    (RDG's settings), so unclassified scans work too."""

    def __init__(self, tools, log=None):
        self.tools = tools
        self.log = log or (lambda *_a: None)

    def count(self, path) -> int:
        info = self.tools.info(path)
        s = info.get("summary") or info
        return int(s.get("num_points", 0))

    def build(self, src, out_tif, target_srs=None, z_scale=1.0, resolution=1.0, progress=None) -> dict:
        """Write the ground DEM; returns {"ground_points", "classified": bool, "path"}."""
        import os
        import tempfile

        progress = progress or (lambda *_a: None)
        tmp = tempfile.mkdtemp(prefix="ridge-ground-")
        ground = os.path.join(tmp, "ground.laz")
        progress(5, "Reading the point cloud and keeping its ground points")
        self.tools.run(
            Pipelines.state_lidar(src, ground, target_srs, z_scale, keep="Classification == 2"), "Ground points"
        )
        n = self.count(ground)
        classified = n > 0
        if not classified:
            progress(30, "No ground classified in this cloud: finding the ground (PDAL's SMRF)")
            placed = os.path.join(tmp, "placed.laz")
            self.tools.run(Pipelines.state_lidar(src, placed, target_srs, z_scale), "Reprojecting")
            self.tools.run(
                [
                    {"type": "readers.las", "filename": placed},
                    {"type": "filters.smrf", **SMRF},
                    {"type": "filters.expression", "expression": "Classification == 2"},
                    Pipelines.writer(ground),
                ],
                "Finding the ground",
            )
            n = self.count(ground)
        if n < 3:
            raise ValueError("No ground points could be found in this point cloud, so no DEM can be made from it.")
        progress(60, f"Triangulating {n:,} ground points into a DEM")
        self.tools.run(Pipelines.dem(ground, out_tif, resolution=resolution), "Ground DEM")
        progress(100, "Ground DEM made")
        return {"ground_points": n, "classified": classified, "path": str(out_tif)}
