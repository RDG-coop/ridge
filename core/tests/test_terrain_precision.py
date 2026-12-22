"""Terrain Precision's meshes (0.77.0, Fen 261216: "the DEM stays the truth, and then you're going to flesh out the
terrain precision section under terrain so it actually works and I can compare and contrast the effect of different
options"; "It seems like what was supposed to control the project areas been overridden": until 0.77 grading always
started from every DEM cell, whatever the project area's mesh). On the real site DEM (RIDGE_SITE_DATA)."""

import numpy as np
import pytest
import shapely
from fake_cloudcrs import _cloud
from test_zones import DATA, HOUSE, _zoned
from test_zones import test_zones_meet_without_gaps as _zones_meet

from ridge_core import contours, earthworks, pads, pointclouds, survey, terrain, zones
from ridge_core import terrain_display as td
from ridge_core.refresh import refresh
from sitecoords import E, N  # (the test site, by distance from its corner)

pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")


def _tiles_triangles(p) -> int:
    return sum(len(terrain.read_surface(e).triangles) for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e))


def test_each_mesh_builds_the_ground_and_says_how_far_it_is_from_the_dem(tmp_path):
    p, dem = _zoned(tmp_path)
    b = td.built(p)["project"]
    assert b["mesh"] == "grid" and b["p95"] <= 0.25 and b["max"] <= 0.25  # (stored within its tolerance, as before)
    assert set(td.built(p)) == {"project", "property", "background"}
    assert "from the DEM: 95% within" in td.built_line(p, "project")
    plain = _tiles_triangles(p)
    # smoothed (0.79.0: an amount for any mesh): rebuilt from the DEM evened out (fewer triangles: the noise gone),
    # a little further from it
    assert not td.set_precision(p, "exact", "project", "mesh", "triangles")
    assert td.set_precision(p, "exact", "project", "smoothing", 2.0)
    zones.rezone(p)
    sm = td.built(p)["project"]
    assert sm["mesh"] == "triangles" and _tiles_triangles(p) < plain
    assert 0.0 < sm["p95"] < 1.0
    _zones_meet((p, None, None))  # (the zones still meet the tiles exactly)
    # lidar: a cloud of ground points (the DEM's own heights at scattered spots, a little noise)
    r = survey.DemReader(dem)
    x0, dx, _, y0, _, dy = r.geotransform
    rng = np.random.default_rng(0)
    c = rng.uniform(5, r.width - 5, 60_000)
    w = rng.uniform(5, r.height - 5, 60_000)
    z = r.read(0, 0, r.width, r.height)[w.astype(int), c.astype(int)]
    pts = np.column_stack(
        [x0 + (c.astype(int) + 0.5) * dx, y0 + (w.astype(int) + 0.5) * dy, z + rng.normal(0, 0.05, len(c))]
    )
    pts = pts[np.isfinite(pts[:, 2])]
    las = tmp_path / "lidar.las"
    _cloud(las, p.epsg, pts)
    el = pointclouds.register(p, las)
    assert td.set_precision(p, "exact", "project", "mesh", "lidar")  # (the only cloud: chosen)
    assert td.lidar_cloud(p) == el
    zones.rezone(p)
    li = td.built(p)["project"]
    assert li["mesh"] == "lidar" and li["p95"] < 0.6


def test_rebuild_only_when_the_heights_come_from_elsewhere(tmp_path):
    p, _ = _zoned(tmp_path)
    assert not td.set_precision(p, "exact", "project", "mesh", "triangles")  # (the same ground: Refresh regrades)
    assert td.set_precision(p, "exact", "project", "smoothing", 3.0)
    assert not td.set_precision(p, "exact", "project", "smoothing", 3.0)  # (the same: nothing to rebuild)
    assert not td.set_precision(p, "draft", "project", "smoothing", 1.0)  # (Draft: built at Refresh, not stored)
    assert td.set_precision(p, "exact", "project", "mesh", "quality")  # (0.79.0: stored as a Quality TIN)
    assert td.set_precision(p, "exact", "project", "mesh", "coarse")  # (stored as a coarse grid)
    with pytest.raises(ValueError, match="no point clouds"):
        td.set_precision(p, "exact", "property", "mesh", "lidar")
    with pytest.raises(ValueError):
        td.set_precision(p, "exact", "project", "smoothing", -1.0)
    with pytest.raises(ValueError):
        td.set_precision(p, "exact", "project", "mesh", "smoothed")  # (0.77's, now an amount for any mesh)


def test_grading_starts_from_the_chosen_mesh_and_volumes_count_every_cell(tmp_path):
    """Fen 261216: the project area's precision overridden. With a TIN of the DEM the graded tiles are built from
    the stored tile (a few hundred points, not every cell); cut and fill are still measured at every DEM cell, so
    the volumes agree with grading on the grid."""
    oe, on, oh = E(810), N(710), 950.0
    pad = shapely.box(HOUSE[0] - oe + 20, HOUSE[1] - on + 20, HOUSE[0] - oe + 80, HOUSE[1] - on + 70)
    out = {}
    for mesh in ("grid", "triangles"):
        (tmp_path / mesh).mkdir()
        p, _ = _zoned(tmp_path / mesh)
        td.set_precision(p, "exact", "project", "mesh", mesh)
        pads.add_pad(p, pad, 925.0 - oh, name="Shed")
        refresh(p)
        new = [terrain.read_surface(e) for e in terrain.surfaces(p, "NEW")]
        rows = earthworks.summary(p)
        out[mesh] = (sum(len(t.points) for t in new), {r["name"]: (r["cut"], r["fill"]) for r in rows})
    assert out["triangles"][0] < 0.5 * out["grid"][0]  # (no grid: far fewer points)
    for name, (c, f) in out["grid"][1].items():
        c2, f2 = out["triangles"][1][name]
        room = max(5.0, 0.01 * (c + f))  # (a few cubic feet where the start's edges differ: 1% of the earthwork)
        assert c2 == pytest.approx(c, rel=0.05, abs=room) and f2 == pytest.approx(f, rel=0.05, abs=room), name


def test_the_contour_offset_is_a_setting(tmp_path):
    """Fen 261216: "a setting for how much the contour is drawn below the actual elevation ... under Advanced
    Terrain". A flat a few thousandths above a level is wrapped with the default offset, not with 0."""
    p, _ = _zoned(tmp_path)
    assert contours.snap(p) == contours.LEVEL_SNAP
    xy = np.array([[0, 0], [10, 0], [10, 10], [0, 10], [5, 5], [-10, -10], [20, -10], [20, 20], [-10, 20]], float)
    z = np.array([10.004] * 5 + [9.0, 9.0, 9.0, 9.0])
    t = shapely.delaunay_triangles(shapely.multipoints(xy))
    tri = []
    for g in shapely.get_parts(t):
        c = np.asarray(g.exterior.coords)[:3]
        tri.append([int(np.argmin(np.hypot(*(xy - q).T))) for q in c])
    pts = np.column_stack([xy, z])
    wrapped, _ = terrain.contour_segments(pts, np.array(tri), 1.0, snap=contours.snap(p))
    contours.set_snap(p, 0.0)
    assert contours.snap(p) == 0.0
    grazed, _ = terrain.contour_segments(pts, np.array(tri), 1.0, snap=contours.snap(p))
    # wrapped: along the flat's own edge; grazed: just outside it, on the slope
    assert np.abs(wrapped[:, :, :2]).min() < 0.02 and np.abs(grazed[:, :, :2]).min() > 0.03
    with pytest.raises(ValueError):
        contours.set_snap(p, -1)


def test_a_phase_starting_from_an_earlier_phases_tin_counts_every_cell(tmp_path):
    """Found on Site A (0.79.0): the Proposed phase starts from the Existing phase's graded ground, its survey TIN
    (a few points), whatever the mesh; cut and fill were counted at those points only, the Pickleball Area 0 and 25 cu
    ft for about 1,200 and 600. Now at every DEM cell."""
    from ridge_core import phases, tin

    oe, on, oh = E(810), N(710), 950.0
    p, _ = _zoned(tmp_path)
    ex = next(s["id"] for s in phases.states_of(p, "existing"))
    x0, y0 = HOUSE[0] - oe + 10, HOUSE[1] - on + 10
    from ridge_core.sampling import GradeSampler

    z = float(GradeSampler(p).sample(np.array([[x0 + 40, y0 + 30]]))[0])
    op = tin.add_operation(p, "Survey", sid=ex)
    for x in np.linspace(x0, x0 + 80, 3):
        tin.add_break(p, op, [[x, y0, z], [x, y0 + 60, z]], sid=ex)  # (a level plane: three lines, six points)
    tin.add_boundary(p, op, shapely.box(x0 - 5, y0 - 5, x0 + 85, y0 + 65), sid=ex)
    refresh(p, phase="existing")
    pad = shapely.box(x0 + 20, y0 + 15, x0 + 60, y0 + 45)  # 40 x 30, two feet down
    pads.add_pad(p, pad, z - 2.0, name="Pad")
    refresh(p)
    row = next(r for r in earthworks.summary(p) if r["name"] == "Pad")
    assert row["cut"] >= 0.9 * pad.area * 2.0, row  # (the pit itself; its sides more)


def test_a_change_on_points_off_the_cells_is_still_counted(tmp_path):
    """The mechanism of the case above: a tile whose points are far fewer than the DEM's cells (an earlier phase's TIN)
    and the same tile lowered two feet inside a square. Counted at its points, each a cell's area (what Exact on the
    grid did until 0.79), a tenth of it; at every cell, the square's volume."""
    from ridge_core.terrain import Tin

    p, _ = _zoned(tmp_path)
    oe, on = E(810), N(710)
    x0, y0 = HOUSE[0] - oe + 10.3, HOUSE[1] - on + 10.3  # (off the cells)
    g = np.arange(0.0, 61.0, 6.0)
    gx, gy = np.meshgrid(x0 + g, y0 + g)
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    t = shapely.delaunay_triangles(shapely.multipoints(xy))
    tri = np.array([[int(np.argmin(np.hypot(*(xy - q).T))) for q in np.asarray(c.exterior.coords)[:3]]
                    for c in shapely.get_parts(t)])  # fmt: skip
    before = Tin(np.column_stack([xy, np.zeros(len(xy))]), tri, None)
    inside = (gx.ravel() > x0 + 10) & (gx.ravel() < x0 + 50) & (gy.ravel() > y0 + 10) & (gy.ravel() < y0 + 50)
    after = Tin(np.column_stack([xy, np.where(inside, -2.0, 0.0)]), tri, None)
    true = 2.0 * 36.0 * 36.0  # (lowered 2 ft between the points 12 ft in: at least the inner square)
    _xy, dz = earthworks.changes(before, after)
    assert earthworks.volumes(dz, _cell_area(p))[0] < 0.2 * true  # (its 49 points)
    _xy, dz = earthworks.changes(*earthworks.at_cells(p, before, after))
    assert earthworks.volumes(dz, _cell_area(p))[0] > 0.8 * true


def _cell_area(p) -> float:
    import json

    gt = p.local_gt(json.loads(survey.reference(p)["GeoTransform"]))
    return abs(gt[1] * gt[5])
