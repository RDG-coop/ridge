"""A point cloud in another coordinate system (0.43, Fen 261209: "the system should be resilient to these issues ...
maybe ridge does the reprojection?"): an offer to convert a copy beside it, heights too, the original unchanged."""

import os

import laspy
import numpy as np
import pyproj
import pytest

from fake_cloudcrs import FakePdal, _cloud

from ridge_core import cloudcrs, pointclouds
from ridge_core.project import RidgeProject
from ridge_core.units import US_SURVEY_FOOT


def test_a_cloud_in_another_system_is_offered_converted_heights_too(tmp_path):
    p = RidgeProject.create("Mass", 3586, 386070.0, 2972373.0, 900.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    # the cloud in metres (NAD83(2011) Massachusetts Mainland), its heights in metres as the state's lidar is
    to_m = pyproj.Transformer.from_crs(3586, 6491, always_xy=True)
    e, n = to_m.transform(np.array([386070.0, 386170.0]), np.array([2972373.0, 2972473.0]))
    z_m = np.array([274.32, 280.416])  # (900 and 920 US survey feet, near enough)
    src = tmp_path / "scan.las"
    _cloud(src, 6491, np.column_stack([e, n, z_m]))
    before = src.read_bytes()
    with pytest.raises(cloudcrs.OtherCrs) as caught:
        pointclouds.register(p, src)
    err = caught.value
    assert (err.cloud_epsg, err.project_epsg) == (6491, 3586) and "converted copy" in str(err)
    fake = FakePdal()
    out, said = cloudcrs.convert(p, src, fake)
    assert out == tmp_path / "scan_EPSG3586.laz" and out.exists() and src.read_bytes() == before
    assert "EPSG:6491" in said[0] and "original is not changed" in said[0]
    assert "US survey foot" in said[1]  # (the heights: said, with the factor)
    got = laspy.read(out)
    back = pyproj.Transformer.from_crs(6491, 3586, always_xy=True).transform(e, n)
    assert np.asarray(got.x) == pytest.approx(back[0], abs=0.002)
    assert np.asarray(got.y) == pytest.approx(back[1], abs=0.002)
    assert np.asarray(got.z) == pytest.approx(z_m / 0.3048006096012192, abs=0.002)
    el = pointclouds.register(p, out)  # (the copy: in the project's system, added as any)
    assert el is not None
    # made once: a second time uses the copy (nothing done again unless what it depends on changed)
    out2, said2 = cloudcrs.convert(p, src, fake)
    assert out2 == out and len(fake.runs) == 1 and "used again" in said2[0]
    os.utime(src, (os.path.getmtime(out) + 10,) * 2)  # (the original changed after the copy was made)
    cloudcrs.convert(p, src, fake)
    assert len(fake.runs) == 2


def test_the_pipeline_says_every_step():
    stages = cloudcrs.pipeline("a.laz", "b.laz", 6491, 3586, 3.28)
    assert [s["type"] for s in stages] == ["readers.las", "filters.reprojection", "filters.assign", "writers.las"]
    assert stages[-1]["a_srs"] == "EPSG:3586" and stages[0]["override_srs"] == "EPSG:6491"
    assert [s["type"] for s in cloudcrs.pipeline("a", "b", 6492, 3586, 1.0)][2] == "writers.las"  # (same unit)


def test_a_cloud_in_a_compound_system_is_in_its_map_projection(tmp_path, monkeypatch):
    """0.99.0 (Fen 261220): a Ridge Points cloud in "NAD83(NSRS2007) / Massachusetts Mainland (ftUS) + NAVD88 height
    (ftUS)" was read as EPSG:6360 (its heights' system alone), "converted" into an empty copy and added. Its map
    projection is the project's: it is added as it is, with or without pyproj."""
    import builtins

    p = RidgeProject.create("Mass", 3586, 386070.0, 2972373.0, 900.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    src = tmp_path / "scan.copc.laz"
    hdr = laspy.LasHeader(point_format=3, version="1.4")
    hdr.scales = [0.001] * 3
    hdr.offsets = [386070.0, 2972373.0, 900.0]
    from laspy.vlrs.known import WktCoordinateSystemVlr

    hdr.vlrs.append(WktCoordinateSystemVlr(pyproj.CRS("EPSG:3586+6360").to_wkt()))  # (as Ridge Points writes it)
    hdr.global_encoding.wkt = True
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = np.array([386070.0, 386080.0]), np.array([2972373.0, 2972383.0]), np.array([900.0, 901.0])
    las.write(src)
    h = pointclouds.read_header(src)
    assert h["epsg"] == 3586
    assert pointclouds.register(p, src) is not None  # (no conversion asked for)
    out, said = cloudcrs.convert(p, src, FakePdal())
    assert out == src.resolve() and said == []
    real = builtins.__import__

    def no_pyproj(name, *a, **k):  # (as in Blender: the text read)
        if name == "pyproj":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_pyproj)
    assert pointclouds.epsg_from_wkt(h["wkt"]) == 3586


def test_a_conversion_that_makes_an_empty_copy_is_said_and_not_used(tmp_path):
    """0.99.0: "it tried to save one in a different CRS next to the point cloud, but it never wrote anything"."""
    p = RidgeProject.create("Mass", 3586, 386070.0, 2972373.0, 900.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    to_m = pyproj.Transformer.from_crs(3586, 6491, always_xy=True)
    e, n = to_m.transform(np.array([386070.0, 386170.0]), np.array([2972373.0, 2972473.0]))
    src = tmp_path / "scan.las"
    _cloud(src, 6491, np.column_stack([e, n, [274.0, 280.0]]))

    class Empty(FakePdal):
        def run(self, stages, label="PDAL"):
            w = stages[-1]
            hdr = laspy.LasHeader(point_format=3, version="1.4")
            hdr.add_crs(pyproj.CRS.from_epsg(3586))
            laspy.LasData(hdr).write(w["filename"])
            return 0

    with pytest.raises(ValueError, match="made a copy of 0 points of its 2"):
        cloudcrs.convert(p, src, Empty())
    assert not list(tmp_path.glob("*EPSG3586*"))
    # an empty copy left by an older Ridge is made again, not used
    out = cloudcrs.copy_path(src, 3586)
    Empty().run([{}, {}, {"filename": str(out)}])
    got, said = cloudcrs.convert(p, src, FakePdal())
    assert got == out and pointclouds.read_header(out)["point_count"] == 2 and "used again" not in said[0]
