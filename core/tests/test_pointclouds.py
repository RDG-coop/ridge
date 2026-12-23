"""Point clouds as surveys. Uses the RDG barn scan if RIDGE_SCAN is set."""

import os
import shutil

import numpy as np
import pytest

from ridge_core import pointclouds as pc
from ridge_core.project import RidgeProject
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

SCAN = os.environ.get("RIDGE_SCAN")
pytestmark = pytest.mark.skipif(not SCAN, reason="set RIDGE_SCAN to a COPC .laz")


@pytest.fixture
def proj(tmp_path):
    p = RidgeProject.create("Scan test", 6590, E(810), N(950), 900.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    shutil.copyfile(SCAN, tmp_path / "barn.copc.laz")
    p.scan = tmp_path / "barn.copc.laz"
    return p


def test_header_matches_laspy():
    import laspy

    h = pc.read_header(SCAN)
    with laspy.open(SCAN) as f:
        assert h["point_count"] == f.header.point_count
        assert np.allclose(h["mins"], f.header.mins) and np.allclose(h["maxs"], f.header.maxs)
    assert h["epsg"] == 6590 and h["copc"] and h["has_rgb"]


def test_register_locate_and_detect_change(proj, tmp_path):
    p = proj
    el = pc.register(p, p.scan, date="2026-10-10", note="Barn scan", phase="Existing conditions")
    p.save(p.path)
    q = RidgeProject.open(p.path)
    [e] = pc.point_clouds(q)
    i = pc.info(e)
    assert i["PointCount"] == 15_509_915 and i["RelativePath"] == "barn.copc.laz" and i["Date"] == "2026-10-10"
    assert pc.locate(q, e) is not None
    s = pc.surveys(q)
    assert [x["Kind"] for x in s] == ["PointCloud"]
    with open(p.scan, "r+b") as f:  # an edit in the file
        f.seek(os.path.getsize(p.scan) // 2)
        f.write(b"\x00" * 64)
    assert pc.locate(q, e) is None
    q.forget(f"source:{e.GlobalId}")  # a "not found" is trusted for 10 s (0.8.1); let that time pass
    shutil.copyfile(SCAN, p.scan)  # restored: found again
    assert pc.locate(q, e) is not None
    with open(p.scan, "ab") as f:  # replaced by a different (longer) file
        f.write(b"x")
    assert pc.locate(q, e) is None


def test_wrong_crs_is_refused(tmp_path):
    p = RidgeProject.create("x", 2249, 0, 0, 0, unit=US_SURVEY_FOOT)
    with pytest.raises(ValueError, match="EPSG:6590"):
        pc.register(p, SCAN)


def test_display_read_respects_budget_and_covers_extent(proj):
    p = proj
    xyz, rgb, cls = pc.read_for_display(p.scan, p.origin, budget=500_000)
    assert len(xyz) == 500_000 and rgb.shape == (500_000, 3) and 0 <= rgb.min() and rgb.max() <= 1
    h = pc.read_header(p.scan)
    oe, on, oh = p.origin
    span = np.array(h["maxs"][:2]) - np.array(h["mins"][:2])
    got = xyz[:, :2].max(axis=0) - xyz[:, :2].min(axis=0)
    assert (got > 0.9 * span).all()  # coarse levels first: whole extent covered


def test_window_read_is_full_detail(proj):
    p = proj
    b = (E(700), N(700), E(800), N(800))
    xyz, _, cls = pc.read_for_display(p.scan, p.origin, budget=10_000_000, bounds=b)
    oe, on, _ = p.origin
    assert len(xyz) > 300_000
    assert (xyz[:, 0] + oe >= b[0] - 30).all() and (xyz[:, 0] + oe <= b[2] + 30).all()


def test_plain_laz_streams_with_budget(proj, tmp_path):
    import laspy

    plain = tmp_path / "plain.laz"
    with laspy.open(SCAN) as src:
        hdr = laspy.LasHeader(point_format=src.header.point_format, version=src.header.version)
        hdr.scales, hdr.offsets = src.header.scales, src.header.offsets
    with laspy.open(SCAN) as src, laspy.open(plain, mode="w", header=hdr, encoding="utf-8") as dst:
        for i, chunk in enumerate(src.chunk_iterator(1_000_000)):
            dst.write_points(chunk)
            if i == 2:
                break
    assert not pc.read_header(plain)["copc"]
    xyz, _, _ = pc.read_for_display(plain, proj.origin, budget=100_000)
    assert 90_000 <= len(xyz) <= 100_000
