"""0.85.0: Graded ground meshed once (Fen 261217, screenshots of Site A: "we're still getting a ton of that heavy fan
triangulation where the terrain operations are happening"; "if we can add the options as pulldowns ... so that I can
trial them side by side"; "we're at a landscape scale ... a say 2\\" or 0.2' tolerance in the terrain [is] totally
fine"). `ridge_core.finish`: a last pass over the ground the operations left, when Terrain Precision's Graded ground
says so."""

import numpy as np
import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import finish, grading, regrade, states, terrain, terrain_display
from ridge_core.background import MeshHeights
from ridge_core.refresh import refresh


def _ladder(n=100, bump=0.0):
    """A straight path 100 long and 6 wide, a rung at every unit along it (as a rail leaves it), sloping 2 % along
    and level across; with bump, the rungs' heights wander by that much."""
    x = np.arange(n + 1, dtype=float)
    rng = np.random.default_rng(1)
    z = 0.02 * x + (rng.uniform(-bump, bump, n + 1) if bump else 0.0)
    v = np.vstack([np.column_stack([x, np.zeros(n + 1), z]), np.column_stack([x, np.full(n + 1, 6.0), z])])
    t = []
    for i in range(n):
        t += [[i, i + 1, n + 1 + i], [i + 1, n + 2 + i, n + 1 + i]]
    return v, np.array(t, np.int64)


def test_a_straight_path_is_a_few_triangles_not_a_ladder():
    """A flat rectangle needs two triangles: it had two hundred, a rung at every point of its rails."""
    v, t = _ladder()
    p, tri = finish.remesh(v, t, None, 0.02, keep_outline=False)
    assert len(tri) == 2 and len(p) == 4
    assert finish.moved(v, t, p, tri) < 1e-9  # (not a height moved)
    # its outline kept whole where the ground beside it is not meshed again (the tiles beside a graded area)
    p, tri = finish.remesh(v, t, None, 0.02)
    assert len(p) == len(v)


def test_heights_stay_within_the_tolerance_and_edges_where_they_were_drawn():
    """Rungs that wander by 0.05 are thinned at a tolerance of 0.2 and kept at one of 0.01; a bend of the edge in
    plan is kept whatever the tolerance in height (the paving on it still meets the ground)."""
    v, t = _ladder(bump=0.05)
    p, tri = finish.remesh(v, t, None, 0.2, 0.02, keep_outline=False)
    assert len(tri) < 20 and finish.moved(v, t, p, tri) <= 0.2
    p2, tri2 = finish.remesh(v, t, None, 0.01, 0.02, keep_outline=False)
    assert len(tri2) > 100 and finish.moved(v, t, p2, tri2) <= 0.01
    bent = v.copy()
    bent[50, 1] = -0.5  # (the edge steps half a unit aside at one point)
    p3, _t3 = finish.remesh(bent, t, None, 0.2, 0.02, keep_outline=False)
    assert any(np.allclose(q[:2], [50.0, -0.5]) for q in p3)


def test_no_triangle_crosses_a_tile_line():
    """Two tiles of one flat path: meshed together, and still no triangle of one reaches into the other (their line is
    among the fixed edges, with no point on it that nothing meets)."""
    v, t = _ladder()
    own = (v[t].mean(axis=1)[:, 0] > 50).astype(np.int64)
    p, tri = finish.remesh(v, t, own, 0.02, keep_outline=False)
    x = p[tri][:, :, 0]
    assert not ((x.min(axis=1) < 50 - 1e-9) & (x.max(axis=1) > 50 + 1e-9)).any()
    assert len(tri) == 4


def _graded(p):
    g = float(np.nanmean(terrain.read_surface(next(iter(terrain.surfaces(p, "EXISTING")))).points[:, 2]))
    grading.add_area(p, np.array([[60.0, 60.0], [140.0, 60.0], [140.0, 110.0], [60.0, 110.0]]), g, name="Court")
    grading.add_linear(p, np.array([[20.0, 30.0, g], [150.0, 40.0, g + 2.0], [170.0, 120.0, g + 1.0]]), name="Path")
    return g


def _view(p):
    return {k: terrain.read_surface(e) for k, e in terrain.terrain_view(p, states.BASE).items()}


def test_meshed_once_is_the_same_ground_with_fewer_triangles(proj):  # noqa: F811
    """The pulldown's two choices on one design: the same heights within the tolerance, fewer triangles, every tile
    edge still meeting its neighbour, the same cut and fill; and a second Refresh writes nothing."""
    from ridge_core import earthworks

    p = proj
    _graded(p)
    assert terrain_display.graded_ground(p) == "operations"  # (the default: as until 0.85)
    key0 = terrain_display.grading_key(p)
    refresh(p)
    before = _view(p)
    vols0 = sorted((round(e["cut"], 1), round(e["fill"], 1)) for e in earthworks.summary(p, states.BASE))
    terrain_display.set_graded_ground(p, "once")
    assert terrain_display.grading_key(p) != key0  # (so every phase is graded again at Refresh)
    refresh(p)
    after = _view(p)
    rep = regrade.last_finish(p, states.BASE)
    assert rep["groups"] >= 1 and not rep["left"]
    n0 = sum(len(t.triangles) for t in before.values())
    n1 = sum(len(t.triangles) for t in after.values())
    assert n1 < 0.8 * n0 and rep["triangles_after"] < rep["triangles_before"]
    tol = finish.tolerance(p)
    for k, t in before.items():
        z = MeshHeights(after[k].points, after[k].triangles).nearby(t.points[:, :2], 0.01)
        assert np.nanmax(np.abs(z - t.points[:, 2])) <= tol * 1.05 + 1e-6
    # every tile edge meets its neighbour: the points along a shared line are the same on both sides
    for (i, j), t in after.items():
        for di, dj, col in ((1, 0, 0), (0, 1, 1)):
            other = after.get((i + di, j + dj))
            if other is None:
                continue
            line = t.points[:, col].max()
            a = np.round(t.points[np.abs(t.points[:, col] - line) < 1e-6], 3)
            b = np.round(other.points[np.abs(other.points[:, col] - line) < 1e-6], 3)
            assert {tuple(q) for q in a} == {tuple(q) for q in b}
    vols1 = sorted((round(e["cut"], 1), round(e["fill"], 1)) for e in earthworks.summary(p, states.BASE))
    assert vols1 == vols0  # (cut and fill are the operations', measured before the pass)
    stats = refresh(p)["terrain"]
    assert all(not s.get("written") for s in stats.values())  # (nothing written the second time)
    terrain_display.set_graded_ground(p, "operations")
    assert terrain_display.grading_key(p) == key0
    with pytest.raises(ValueError):
        terrain_display.set_graded_ground(p, "sideways")


def test_an_area_whose_heights_would_move_is_left_as_it_was_and_said(proj, monkeypatch):  # noqa: F811
    p = proj
    _graded(p)
    refresh(p)
    before = _view(p)
    terrain_display.set_graded_ground(p, "once")
    monkeypatch.setattr(finish, "moved", lambda v, *a, **k: np.full(len(v), 9.0))
    refresh(p)
    rep = regrade.last_finish(p, states.BASE)
    assert rep["groups"] == 0 and rep["left"] and "heights would move" in rep["left"][0][1]
    after = _view(p)
    assert all(len(after[k].triangles) == len(t.triangles) for k, t in before.items())
