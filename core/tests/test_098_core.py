"""0.98.0 (Fen 261220): snow and water as closed solids (a section's cut shows their face); the snow sloping down to
the paving's edge, not the cells' steps."""

import numpy as np
import pytest
import shapely
from test_095_water_core import site  # noqa: F401 (the fixture)

from ridge_core import states, water


def _closed(tris) -> bool:
    e = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    _u, cnt = np.unique(e, axis=0, return_counts=True)
    return bool((cnt == 2).all())


def test_a_slab_is_closed_and_faces_out():
    v = np.array([[0.0, 0, 5], [10, 0, 5], [10, 10, 5], [0, 10, 5]])
    t = np.array([[0, 2, 1], [0, 3, 2]])  # (wound clockwise from above: turned)
    sv, st = water.slab(v, t, np.full(4, 1.0))
    assert len(sv) == 8 and _closed(st)
    a, b, c = sv[st[0]]
    assert np.cross(b - a, c - a)[2] > 0  # (the top faces up)
    vol = sum(np.dot(sv[i], np.cross(sv[j], sv[k])) for i, j, k in st) / 6.0
    assert vol == pytest.approx(400.0)  # (10 x 10 x 4, and positive: every face out)


def test_the_water_is_a_body_down_to_the_ground(site):  # noqa: F811
    p = site
    w = water.whole_site(p, states.BASE, storm_in=60.0)
    d = water.drawing(p, w)
    name, _v, _t, outline, level = d["surfaces"][0]
    verts, tris = d["water"]  # (0.101.0: the ponds and the channels one body)
    assert _closed(np.asarray(tris)) and verts[:, 2].max() >= level - 1e-6
    assert verts[:, 2].min() < level - 1.0  # (its bottom on the bowl's floor)
    assert d["channels"]


def test_the_snow_slopes_down_to_the_paving(site):  # noqa: F811
    """Fen 261220: "snow piled around hardscape has jagged edges, it should slope down to the edge of hardscape"."""
    from ridge_core import hardscape, snow

    p = site
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(-200, -40), (-150, -40), (-150, 40), (-200, 40)])
    snow.set_setting(p, "Source", "typed")
    snow.set_setting(p, "On", True)
    s = snow.grid(p, states.BASE, 20)
    assert s.paved is not None and s.cleared > 0
    verts, tris = snow.solid(s, 0.01, 1.0)
    assert _closed(tris)
    n = len(verts) // 2
    top, ground = verts[:n], verts[n:, 2] + 0.02
    paved = s.paved
    xy = top[:, :2]
    on = np.asarray(shapely.distance(paved.boundary, shapely.points(xy)), float) < 1e-3
    assert on.sum() > 10  # (its edge is the patio's own outline, not the cells')
    assert np.allclose(top[on, 2], ground[on], atol=0.03)  # (nothing at the paving's edge)
    dist = np.asarray(shapely.distance(paved, shapely.points(xy)), float)
    depth = top[:, 2] - ground
    assert (depth <= dist / snow.PILE_SLOPE + 0.03).all()  # (sloping up from it no steeper than the piles' sides)
    assert not shapely.contains_xy(paved.buffer(-0.5), xy[:, 0], xy[:, 1]).any()  # (none on the patio)


def test_refresh_works_out_the_water(site):  # noqa: F811
    """Fen 261220: "Rather than having to click 'work out the water' once its made can Refresh just 'work out the
    water'?": the drawn ponds whenever there are any; the whole site once it has been worked out; not with Water
    switched off."""
    from test_095_water_core import BOWLS, R
    from test_grading import _session

    p = site
    for k in water.ponds(p):
        water.remove(p, k["id"])
    s = _session(p)
    assert "water" not in s.core_refresh()  # (no pond: nothing to work out)
    s.kept_add("ponds", "pond_draw", shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper")
    rep = s.core_refresh()
    assert rep["water"].startswith("Water worked out") and s.water.water_result() is not None
    s.readout.set_sections_off({"water"})
    assert "water" not in s.core_refresh()
    s.readout.set_sections_off(())
    s.water.set_water_show("site")
    assert "water" not in s.core_refresh()  # (the whole site: only once it has been worked out)
    s.water.work_out_site_water()
    assert s.core_refresh()["water"].startswith("The whole site worked out")


def test_the_snow_meets_the_paving_and_no_snow_falls_in_a_house(site, monkeypatch):  # noqa: F811
    """0.99.0 (Fen 261220): "It should meet the hardscape like a break line, so the snows edge should be the same as
    the hardscape edge"; "snow also wouldnt fall inside the house"."""
    from ridge_core import hardscape, snow

    p = site
    house = shapely.box(-120, 60, -80, 100)
    monkeypatch.setattr(snow, "_footprints", lambda project, area, g=None: (house, None))
    if not hardscape.footprints(p, states.BASE):
        hardscape.add(p, hardscape.AREA, "Patio", coords=[(-200, -40), (-150, -40), (-150, 40), (-200, 40)])
    snow.set_setting(p, "Source", "typed")
    snow.set_setting(p, "On", True)
    s = snow.grid(p, states.BASE, 20)
    assert s.roofed is not None
    verts, tris = snow.solid(s, 0.01, 1.0)
    n = len(verts) // 2
    xy = verts[:n, :2]
    assert not shapely.contains_xy(house.buffer(-0.01), xy[:, 0], xy[:, 1]).any()  # (none inside the house)
    on_wall = np.asarray(shapely.distance(house.boundary, shapely.points(xy)), float) < 1e-3
    assert on_wall.sum() > 20  # (its edge along the house's own walls)
    # along the patio, every edge vertex of the snow near it lies on the patio's outline (no cell steps)
    paved = s.paved
    near = np.asarray(shapely.distance(paved, shapely.points(xy)), float) < 1.0
    gap = np.asarray(shapely.distance(paved.boundary, shapely.points(xy[near])), float)
    assert near.any() and (gap < 1e-3).mean() > 0.9  # (within a foot of the patio: on its very edge)
