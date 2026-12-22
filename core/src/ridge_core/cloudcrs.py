"""A point cloud in another coordinate system, converted on the way in (0.43, Fen 261209: "reprojecting lidar DEMs is
a pain ... the system should be resilient to these issues ... maybe ridge does the reprojection?").

Adding a cloud whose system isn't the project's used to be refused. Now it is an offer: Ridge makes a converted copy
beside the original (``<name>_EPSG<code>.laz``; the original is never changed) with PDAL, which QGIS carries, and
adds the copy. Heights are converted too: where the cloud's system has no height system of its own, its heights
are taken to be in its horizontal unit (as lidar from the states is) and scaled to the project's unit, and the
message says so. A copy already made, and newer than the original, is used again rather than made again.
Blender can't convert (no PDAL or pyproj there): it says to add the cloud in QGIS.
"""

from __future__ import annotations

import os
from pathlib import Path


class OtherCrs(ValueError):
    """A cloud in another coordinate system than the project's: what the offer needs."""

    def __init__(self, path, cloud_epsg: int, project_epsg: int):
        self.path, self.cloud_epsg, self.project_epsg = Path(path), int(cloud_epsg), int(project_epsg)
        super().__init__(
            f"{self.path.name} is in EPSG:{cloud_epsg} and the project is in EPSG:{project_epsg}. "
            "Ridge can make a converted copy beside it (in QGIS) and add that; the original is not changed"
        )


def copy_path(path, epsg: int) -> Path:
    """Where the converted copy goes: beside the original, its system in the name."""
    p = Path(path)
    return p.with_name(f"{p.stem}_EPSG{int(epsg)}.laz")


def height_metres(wkt_or_epsg) -> tuple:
    """(meters in one of the cloud's height units, how that was known: "vertical" or "horizontal")."""
    import pyproj

    crs = pyproj.CRS.from_user_input(wkt_or_epsg)
    if crs.is_compound:
        for sub in crs.sub_crs_list:
            if sub.is_vertical and sub.axis_info:
                return float(sub.axis_info[0].unit_conversion_factor), "vertical"
    if crs.is_vertical and crs.axis_info:
        return float(crs.axis_info[0].unit_conversion_factor), "vertical"
    base = crs.sub_crs_list[0] if crs.is_compound else crs
    return float(base.axis_info[0].unit_conversion_factor), "horizontal"


def z_factor(project, wkt_or_epsg) -> tuple:
    """(what the cloud's heights are multiplied by to be in the project's unit, a sentence saying so)."""
    import pyproj

    m, how = height_metres(wkt_or_epsg)
    # (to the unit of the project's map system: what a cloud already in it, and the DEM, have their heights in)
    axis = pyproj.CRS.from_epsg(int(project.epsg)).axis_info[0]
    f = m / float(axis.unit_conversion_factor)
    if abs(f - 1.0) < 1e-12:
        return 1.0, ""
    whose = "its height system's unit" if how == "vertical" else "its horizontal unit (it names no height system)"
    return f, f"Heights converted from {whose} to {axis.unit_name} (times {f:.9g})"


def pipeline(src, out, cloud_epsg: int, project_epsg: int, zf: float) -> list:
    """The PDAL stages: read, convert, scale the heights, write a compressed LAS in the project's system."""
    stages = [
        {"type": "readers.las", "filename": str(src), "override_srs": f"EPSG:{int(cloud_epsg)}"},
        {"type": "filters.reprojection", "out_srs": f"EPSG:{int(project_epsg)}"},
    ]
    if abs(zf - 1.0) > 1e-12:
        stages.append({"type": "filters.assign", "value": f"Z = Z * {zf!r}"})
    stages.append({
        "type": "writers.las", "filename": str(out), "compression": "true", "a_srs": f"EPSG:{int(project_epsg)}",
        "forward": "header", "extra_dims": "all", "scale_x": "0.001", "scale_y": "0.001", "scale_z": "0.001",
        "offset_x": "auto", "offset_y": "auto", "offset_z": "auto",
    })  # fmt: skip
    return stages


def convert(project, path, runner, progress=None) -> tuple:
    """Make (or use again) the converted copy. Returns (its path, sentences saying what was done).
    ``runner`` is a pdaltools.PdalTools (or the tests' stand-in): anything with ``run(stages, label)``."""
    from . import pointclouds

    src = Path(path).resolve()
    hdr = pointclouds.read_header(src)
    cloud, proj = hdr["epsg"], int(project.epsg)
    if not cloud or int(cloud) == proj:
        return src, []
    out = copy_path(src, proj)
    zf, zsaid = z_factor(project, hdr["wkt"] or f"EPSG:{cloud}")
    said = [f"{src.name} converted from EPSG:{cloud} to the project's EPSG:{proj}: the copy is {out.name}, "
            "beside it; the original is not changed"]  # fmt: skip
    if zsaid:
        said.append(zsaid)
    want = int(hdr.get("point_count") or 0)
    if out.exists() and os.path.getmtime(out) >= os.path.getmtime(src) and _holds(out, want):
        return out, [f"{out.name} (made before from {src.name}) used again"]
    if progress is not None:
        progress(0.0, f"Converting {src.name} to EPSG:{proj}")
    tmp = out.with_name(out.stem + ".part.laz")
    runner.run(pipeline(src, tmp, cloud, proj, zf), label=f"Converting {src.name}")
    if not _holds(tmp, want):
        # 0.99.0 (Fen 261220: "it looked like it tried to save one in a different CRS next to the point cloud, but it
        # never wrote anything"): a copy without the cloud's points is never used, and said
        got = pointclouds.read_header(tmp)["point_count"] if tmp.exists() else 0
        if tmp.exists():
            tmp.unlink()
        raise ValueError(f"Converting {src.name} from EPSG:{cloud} to EPSG:{proj} made a copy of {got:,} points of "
                         f"its {want:,}: nothing was added. PDAL's messages are in the log")  # fmt: skip
    os.replace(tmp, out)  # (only a finished copy takes the name)
    if progress is not None:
        progress(1.0, f"Converted {src.name}")
    return out, said


def _holds(path, want: int) -> bool:
    """Whether a converted copy holds the cloud's points (all but a few: PDAL may drop none, or a handful)."""
    from . import pointclouds

    try:
        n = int(pointclouds.read_header(path)["point_count"])
    except Exception:  # noqa: BLE001 (unreadable: it doesn't)
        return False
    return n > 0 and (want <= 0 or n >= 0.99 * want)
