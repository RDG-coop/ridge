"""Lidar processing (RDG's lidar models as PDAL pipelines) and finding PDAL without a path."""

import json
import math
import os

import numpy as np
import pytest
from sitecoords import E, N  # (the test site, by distance from its corner)

from ridge_core import lidar
from ridge_core.pdaltools import PdalFailed, PdalNotFound, PdalTools

STATE = os.environ.get("RIDGE_STATE_LIDAR")  # RDG's 2015 state lidar sample (COPC)
PDAL_HOME = os.environ.get("RIDGE_PDAL_HOME")  # a folder with bin/pdal, found as an install place would be


def test_alignment_recovers_a_move_and_turn_like_the_model():
    """The four-point alignment (Lidar Scan: Step 2) as the model's expressions compute it."""
    rz, tx, ty = 23.0, 1500.0, -250.0
    m = np.array(lidar.transform_matrix(rz=rz, tx=tx, ty=ty)).reshape(4, 4)

    def move(p):
        return (m @ [p[0], p[1], 0.0, 1.0])[:2]

    s1, s2 = (100.0, 200.0), (180.0, 260.0)
    a = lidar.Alignment.from_points(s1, s2, move(s1), move(s2))
    assert a.rotate_z == pytest.approx(rz, abs=1e-9)
    assert (a.tx, a.ty) == pytest.approx((tx, ty), abs=1e-6)
    got = np.array(a.matrix()).reshape(4, 4)
    assert np.allclose(got, m)


def test_safe_offsets_keep_las_integers_small_after_a_big_turn():
    """RDG's Safe Offset script: "Unable to convert scaled value ... to int32" after large rotations."""
    bounds = (E(532.5), N(558.8), 900.0, E(1118.2), N(1372.5), 1060.0)
    m = lidar.transform_matrix(rz=170.0, tx=3.2e6, ty=2.7e5)
    off = lidar.safe_offsets(m, bounds)
    M = np.array(m).reshape(4, 4)
    corners = np.array([[x, y, z, 1] for x in bounds[0::3] for y in bounds[1::3] for z in bounds[2::3]]) @ M.T
    worst = np.abs((corners[:, :3] - off) / lidar.SCALE).max()
    assert worst < 2**31 - 1


def test_pipelines_keep_the_models_defaults():
    p = lidar.Pipelines.ground_raster("in.laz", "g.tif")
    smrf = next(s for s in p if s["type"] == "filters.smrf")
    assert {k: smrf[k] for k in lidar.SMRF} == {
        "cell": 1.0,
        "scalar": 1.25,
        "slope": 0.15,
        "threshold": 0.5,
        "window": 18.0,
    }
    c = lidar.Pipelines.correct("in.laz", "dz.tif", "out.copc.laz")
    assert c[1]["dimensions"] == "DZ:1" and "Z = Z + DZ" in c[2]["value"] and c[-1]["type"] == "writers.copc"
    assert any(s["type"] == "filters.hag_delaunay" and s["count"] == 10 for s in c)
    st = lidar.Pipelines.state_lidar("in.laz", "out.laz", "EPSG:6590", lidar.FEET_PER_METRE)
    mat = [float(v) for v in st[2]["matrix"].split()]
    assert mat[10] == pytest.approx(3.28084) and mat[0] == mat[5] == 1.0
    json.dumps(st)  # plain JSON, the same for the bindings and the pdal command


def test_pdal_is_looked_for_without_a_path(tmp_path, monkeypatch):
    """RDG request (0.7.0): find PDAL automatically; when it isn't anywhere, say how to get it."""
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # (Windows' name for it: 0.105.40, the suite's first run there)
    t = PdalTools(app_prefix=str(tmp_path / "QGIS.app" / "Contents" / "MacOS"))
    t._bindings = False
    assert any("homebrew" in c for c in t.candidates()) and any("OSGeo4W" in c for c in t.candidates())
    if t.executable is None:
        with pytest.raises(PdalNotFound, match="brew install pdal"):
            t.run([{"type": "readers.las", "filename": "x.laz"}])
    # an install in a conda environment under the home folder is found by itself
    env = tmp_path / "miniforge3" / "envs" / "lidar" / "bin"
    env.mkdir(parents=True)
    exe = env / "pdal"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    t2 = PdalTools()
    t2._bindings = False
    assert t2.executable == str(exe)


def _tools():
    home = PDAL_HOME
    t = PdalTools(saved_path=os.path.join(home, "bin", "pdal") if home else "")
    if not t.available:
        pytest.skip("PDAL isn't installed here (set RIDGE_PDAL_HOME)")
    return t


@pytest.mark.skipif(not STATE, reason="set RIDGE_STATE_LIDAR to RDG's 2015 state lidar sample")
def test_state_lidar_ground_dem_from_a_classified_cloud(tmp_path):
    """Process State Lidar (one run): keep the ground (Classification 2), clip, and make the
    ground DEM by triangulation, as RDG's model does."""
    gdal = pytest.importorskip("osgeo.gdal")  # (QGIS's Python has it; the plain core Python may not)
    t = _tools()
    b = PdalTools.bounds(t.info(STATE))
    cx, cy = (b[0] + b[3]) / 2, (b[1] + b[4]) / 2
    clip = f"POLYGON(({cx - 150} {cy - 150},{cx + 150} {cy - 150},{cx + 150} {cy + 150},{cx - 150} {cy + 150},{cx - 150} {cy - 150}))"
    ground = tmp_path / "ground.laz"
    t.run(lidar.Pipelines.state_lidar(STATE, ground, clip_wkt=clip, keep="Classification == 2"), "Ground points")
    dem = tmp_path / "ground.tif"
    t.run(lidar.Pipelines.dem(ground, dem, resolution=3.0), "Ground DEM")
    ds = gdal.Open(str(dem))
    z = ds.GetRasterBand(1).ReadAsArray().astype(float)
    z[z == -9999] = np.nan
    assert ds.RasterXSize > 50 and np.isfinite(z).mean() > 0.5
    assert b[2] <= np.nanmin(z) and np.nanmax(z) <= b[5]
    with pytest.raises(PdalFailed):
        t.run([{"type": "readers.las", "filename": str(tmp_path / "missing.laz")}], "A missing file")
    assert math.isfinite(float(np.nanmean(z)))


@pytest.mark.skipif(not STATE, reason="set RIDGE_STATE_LIDAR to RDG's 2015 state lidar sample")
def test_a_project_can_start_from_a_point_cloud(tmp_path):
    """RDG request (0.7.0): a new project from a point cloud: its ground (classified, or found)
    becomes the DEM, as RDG's Process State Lidar model makes it."""
    gdal = pytest.importorskip("osgeo.gdal")  # (QGIS's Python has it; the plain core Python may not)
    t = _tools()
    b = PdalTools.bounds(t.info(STATE))
    cx, cy = (b[0] + b[3]) / 2, (b[1] + b[4]) / 2
    clip = tmp_path / "clip.laz"
    w = f"POLYGON(({cx - 100} {cy - 100},{cx + 100} {cy - 100},{cx + 100} {cy + 100},{cx - 100} {cy + 100},{cx - 100} {cy - 100}))"
    t.run(lidar.Pipelines.state_lidar(STATE, clip, clip_wkt=w), "Clip")
    out = lidar.GroundDem(t).build(clip, tmp_path / "dem.tif", resolution=2.0)
    assert out["classified"] and out["ground_points"] > 1000
    ds = gdal.Open(out["path"])
    assert ds.RasterXSize > 50 and ds.RasterYSize > 50
    # an unclassified copy: the ground is found with SMRF
    raw = tmp_path / "raw.laz"
    t.run(
        [{"type": "readers.las", "filename": str(clip)}, {"type": "filters.assign", "value": "Classification = 1"},
         lidar.Pipelines.writer(raw)],
        "Unclassify",
    )  # fmt: skip
    out2 = lidar.GroundDem(t).build(raw, tmp_path / "dem2.tif", resolution=2.0)
    assert not out2["classified"] and out2["ground_points"] > 1000


def test_a_cleared_copy_of_a_scan_for_qgis(tmp_path):
    """Fen 261205: a clearing takes the point clouds' vegetation of its types out ("lets see how processor
    intensive that is. Assume this would only be on refresh"): QGIS can't leave points out itself, so PDAL
    writes a copy without them; ground, and vegetation outside or of another type, stay."""
    import laspy
    import numpy as np
    import shapely

    from ridge_core import clearing, phases
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    t = _tools()
    p = RidgeProject.create("Clear", 6590, E(810), N(950), 900.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    e0, n0 = p.to_map_xy(0.0, 0.0)
    hdr = laspy.LasHeader(point_format=3, version="1.4")
    hdr.offsets, hdr.scales = [e0, n0, 900.0], [0.01, 0.01, 0.01]
    las = laspy.LasData(hdr)
    pts = [(5, 5, 5), (5, 5, 4), (5, 5, 2), (5, 5, 1), (50, 50, 5)]  # (x, y local, class)
    las.x = np.array([e0 + q[0] for q in pts], float)
    las.y = np.array([n0 + q[1] for q in pts], float)
    las.z = np.full(len(pts), 910.0)
    las.classification = np.array([q[2] for q in pts], np.uint8)
    src = tmp_path / "scan.las"
    las.write(src)
    pid = phases.phases(p)[-1]["id"]
    assert clearing.pdal_pipeline(p, pid, src, tmp_path / "out.copc.laz", tmp_path) is None  # (nothing to clear)
    clearing.add(p, shapely.box(0, 0, 20, 20), "Woods", pid, types=("Tree",))
    out = tmp_path / "out.copc.laz"
    t.run(clearing.pdal_pipeline(p, pid, src, out, tmp_path), "Clearing")
    kept = sorted(int(c) for c in laspy.read(out).classification)
    assert kept == [2, 4, 5]  # the shrub and the ground inside, and the tree outside; the tree and the unclassed gone
