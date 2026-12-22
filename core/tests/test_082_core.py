"""0.82.0 (Fen 261216-17): Quality TIN made right. Measured first on Site A (Exact, Quality TIN): 48,000 of the
109,000 triangles of its graded tiles were thin, 47,000 of them made by its TIN operations; the design's lines had a
point every DEM cell; the hardscape edges every crossing of the ground's edges."""

import os

import numpy as np
import pytest
import shapely
from sitecoords import E, N  # noqa: F401
from test_zones import HOUSE, _zoned

from ridge_core import rails, states, terrain, tin, zones
from ridge_core import terrain_display as td
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

# (0.104.0, the outside review of 0.102.0: these use the site's DEM through test_zones, and failed where the others
# skip when RIDGE_SITE_DATA isn't set)
pytestmark = pytest.mark.skipif(not os.environ.get("RIDGE_SITE_DATA"), reason="set RIDGE_SITE_DATA")


def _thin(points, tris, deg=10.0):
    return rails._min_angles(np.asarray(points, float)[:, :2], np.asarray(tris, np.int64)) < deg


def _meet(view):
    """Every pair of side-by-side tiles has the same points along their shared column."""
    pts = {k: terrain.read_surface(e).points for k, e in view.items()}
    for (i, j), p in pts.items():
        right = pts.get((i + 1, j))
        if right is None:
            continue
        a = p[np.abs(p[:, 0] - p[:, 0].max()) < 1e-6]
        b = right[np.abs(right[:, 0] - right[:, 0].min()) < 1e-6]
        if abs(a[:, 0].max() - b[:, 0].min()) > 1e-6:
            continue
        assert {tuple(np.round(q, 3)) for q in a} == {tuple(np.round(q, 3)) for q in b}, (i, j)


def test_a_tin_operation_is_meshed_as_the_zone_says(tmp_path):
    """#67, option A (Fen 261216: "when I set all to triangular lattice in exact ... it looks like grid
    then it looks like TIN elsewhere with crazy long triangles. Those long triangles are killer"; the zone's mesh
    drives the whole ground, TIN operations first). A TIN made of contour-like breaks (points 2 ft apart along them,
    12 ft between them: its own triangles are slivers) in Exact with a Quality TIN: inside it, the tiles are the
    zone's mesh of it, few thin triangles, within the zone's tolerance of the TIN on its breaks, and the tiles still
    meet. (Until 0.82 the TIN's own triangles were put in, with every ground point inside it.)"""
    p, _dem = _zoned(tmp_path)
    td.set_terrain_mode(p, "exact")
    td.set_precision(p, "exact", "project", "mesh", "quality")
    zones.rezone(p)
    oe, on, _oh = p.origin
    x0, y0, x1, y1 = HOUSE[0] - oe + 20, HOUSE[1] - on + 20, HOUSE[2] - oe - 20, HOUSE[3] - on - 20
    g = GradeSampler(p)
    op = tin.add_operation(p, "Contours")
    breaks = []
    for y in np.arange(y0, y1, 12.0):
        xs = np.arange(x0, x1, 2.0)
        z = g.sample(np.column_stack([xs, np.full(len(xs), y)])) + 1.5  # (raised: the TIN changes the ground)
        line = np.column_stack([xs, np.full(len(xs), y), z])
        breaks.append(line)
        tin.add_break(p, op, line.tolist())
    tin.add_boundary(p, op, shapely.box(x0 - 5, y0 - 5, x1 + 5, y1 + 5))
    refresh(p)
    view = terrain.terrain_view(p, states.BASE)
    inner = shapely.box(x0 + 2, y0 + 2, x1 - 2, y1 - 2)
    thin = total = 0
    for el in view.values():
        if terrain.status_of(el) != "NEW":
            continue
        t = terrain.read_surface(el)
        c = t.points[t.triangles][:, :, :2].mean(axis=1)
        here = shapely.contains_xy(inner, c[:, 0], c[:, 1])
        thin += int((_thin(t.points, t.triangles) & here).sum())
        total += int(here.sum())
    # (until 0.82: 6,518 triangles there, 5,933 of them thin; now the zone's Quality TIN of a smooth surface: a few
    # dozen, some long and thin where the ground is all but flat across a whole tile)
    assert 20 < total < 650 and thin < 100, (thin, total)
    tol = td.precision(p)["exact"]["project"]["tolerance"]
    on_breaks = np.vstack([b for b in breaks])
    keep = shapely.contains_xy(inner, on_breaks[:, 0], on_breaks[:, 1])
    got = GradeSampler(p, states.BASE).sample(on_breaks[keep, :2])
    assert np.nanmax(np.abs(got - on_breaks[keep, 2])) < tol + 0.02
    _meet(view)


def test_a_design_reaching_into_a_tile_between_its_points_is_graded_there(tmp_path):
    """Found on Site A (0.82.0): an Area or Alignment replaced a tile only where one of its own points moved; on a
    Quality TIN those are few, and a design reaching into a tile between them stopped at the tile's edge, the tile
    beside it without the design's points on their shared edge. A path across a tile edge on a Quality TIN: the tiles
    meet, and the path's level is there on both sides."""
    from ridge_core import grading

    p, _dem = _zoned(tmp_path)
    td.set_terrain_mode(p, "exact")
    td.set_precision(p, "exact", "project", "mesh", "quality")
    zones.rezone(p)
    oe, on, _oh = p.origin
    size = terrain.tile_size(p)
    xe = np.floor((HOUSE[0] - oe + HOUSE[2] - oe) / 2 / size) * size  # (a tile edge across the project area)
    yc = (HOUSE[1] - on + HOUSE[3] - on) / 2
    g = GradeSampler(p)
    level = float(g.sample(np.array([[xe, yc]]))[0]) + 0.5
    grading.add_area(p, shapely.box(xe - 6, yc - 3, xe + 2.5, yc + 3), level, name="Step")
    refresh(p)
    view = terrain.terrain_view(p, states.BASE)
    _meet(view)
    got = GradeSampler(p, states.BASE).sample(np.array([[xe - 3, yc], [xe + 1.5, yc]]))
    assert np.allclose(got, level, atol=0.02), got


def test_refresh_rebuilds_a_zone_whose_settings_changed(tmp_path):
    """Fen 261216: "can we do away with the Apply terrain precision button, and just have that as a refresh". A
    change to a zone's Exact settings is kept at once; that zone is said to wait for Refresh, and Refresh rebuilds
    the ground with it before grading; then nothing waits. A file whose ground was built before 0.82 has nothing to
    compare with: nothing waits."""
    from ridge_core.hostsession import HostSession

    p, _dem = _zoned(tmp_path)
    s = HostSession()
    s.project, s.sid = p, states.BASE
    assert s.precision.terrain_rebuild_due() == []
    # (kept: the stored ground is older)
    assert s.precision.set_terrain_precision("exact", "property", "tolerance", 2.0)
    assert (
        s.precision.terrain_rebuild_due() == ["property"]
        and s.precision.rebuild_note("property")
        and not s.precision.rebuild_note("project")
    )
    report = s.core_refresh(recovery=False)
    assert report["rebuilt"]["zones"] == ["property"]
    assert td.built(p)["property"]["tolerance"] == 2.0 and s.precision.terrain_rebuild_due() == []
    s.precision.set_terrain_precision("exact", "project", "mesh", "quality")
    assert s.precision.terrain_rebuild_due() == ["project"]
    s.core_refresh(recovery=False)
    assert td.built(p)["project"]["mesh"] == "quality" and s.precision.terrain_rebuild_due() == []
    # (Draft's: built at Refresh, never stored)
    s.precision.set_terrain_precision("draft", "project", "mesh", "lattice")
    assert s.precision.terrain_rebuild_due() == []
    p._set_pset(p.ifc_project, td.PRECISION_PSET, {"BuiltWith": ""})  # (built before 0.82)
    s.precision.set_terrain_precision("exact", "background", "tolerance", 5.0)
    assert s.precision.terrain_rebuild_due() == []


def test_the_performance_test_measures_each_mesh_on_a_copy(tmp_path, monkeypatch):
    """Fen 261216: "a performance test button ... run through all the mesh types in draft and exact, and give a table
    of the refresh times and quality", a spreadsheet and a copy in the diagnostics, progress and a way to stop. On a
    copy of the project as saved: the project itself is never changed."""
    import csv

    from ridge_core import perftest
    from ridge_core.hostsession import HostSession

    p, _dem = _zoned(tmp_path)
    before = p.path.read_bytes()
    mode = td.terrain_mode(p)
    monkeypatch.setattr(perftest, "meshes", lambda lidar=False: [("grid", "Grid"), ("quality", "Quality TIN")])
    s = HostSession()
    s.project, s.sid = p, states.BASE
    said = []
    rows = s.precision.performance_test(progress=lambda pct, text=None: said.append((pct, text)))
    assert [(r["Mode"], r["Mesh"]) for r in rows] == [("Draft", "Grid"), ("Draft", "Quality TIN"),
                                                      ("Exact", "Grid"), ("Exact", "Quality TIN")]  # fmt: skip
    for r in rows:
        assert isinstance(r["Refresh (s)"], float) and r["Triangles"] > 0 and isinstance(r["Zig-zags"], float)
    assert rows[2]["Rebuild (s)"] != "" and rows[0]["Rebuild (s)"] == ""
    assert rows[2]["95% of DEM within"] != "" and rows[0]["95% of DEM within"] == ""
    assert said and said[-1][0] == 100.0 and "Performance test" in (said[0][1] or "")
    out = s.precision.save_perf_csv(tmp_path / "perf.csv")
    got = list(csv.DictReader(open(out, encoding="utf-8")))
    assert len(got) == 4 and list(got[0]) == list(perftest.COLUMNS)
    assert p.path.read_bytes() == before  # (the project's file untouched)
    assert td.terrain_mode(p) == mode and td.rebuild_due(p) == []  # (the open project untouched)
    stop = iter([False, True])
    rows = s.precision.performance_test(cancelled=lambda: next(stop))  # (stopped after the first mesh)
    assert len(rows) == 1
