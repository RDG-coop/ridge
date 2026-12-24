"""0.105.53 (Fen 261224): grading faster with the same ground; a new paving holds its ground with a step."""

import numpy as np
from test_fromscan import site  # noqa: F401 (the fixture)


def test_a_new_paving_holds_its_ground_with_a_step(site):  # noqa: F811
    """Fen 261224: "Under 'where graded over', the default should be 'hold its ground (a step)', under
    alignments". A new one's; one in a file from before, with nothing written, reads as it did."""
    from ridge_core import grading, hardscape, states

    p = site
    line = grading.add_linear(p, [(20.0, 20.0, 0.0), (80.0, 30.0, 0.0)], name="Path")
    paving = hardscape.add(p, hardscape.LINEAR, follows=grading.tag_of(line))
    assert hardscape.params(paving)["HoldsGround"] == "holds"
    asked = hardscape.add(p, hardscape.LINEAR, follows=grading.tag_of(line), HoldsGround="wall")
    assert hardscape.params(asked)["HoldsGround"] == "wall"  # (what is asked for is kept)
    assert hardscape.DEFAULTS["HoldsGround"] == "wall" and hardscape.hold_mode("") == "wall"  # (older files)
    assert states.is_standard(p, paving)


def test_a_points_place_along_a_line_is_asked_once_and_is_the_same(monkeypatch):
    """Site E, Fen 261224: "very long grading refresh times". Grading asked where the same points lie along the
    same line three and four times running, each a look along the whole line. Asked once, and the same numbers as
    shapely's own."""
    import shapely

    from ridge_core import sections, util

    rng = np.random.default_rng(3)
    line = np.cumsum(rng.uniform(1.0, 9.0, (40, 2)), axis=0)
    xy = rng.uniform(0.0, 200.0, (500, 2))
    want = shapely.line_locate_point(shapely.LineString(line), shapely.points(xy))
    util._ALONG.clear()
    calls = []
    real = shapely.line_locate_point
    monkeypatch.setattr(shapely, "line_locate_point", lambda *a, **k: calls.append(1) or real(*a, **k))
    d1 = util.along(line, xy)
    d2, _o = sections.locate(line, xy)
    d3 = util.along(line.copy(), xy.copy())  # (the same numbers in other arrays: still the one answer)
    assert len(calls) == 1 and np.array_equal(d1, want) and np.array_equal(d2, want) and d3 is d1
    assert not d1.flags.writeable  # (shared: never changed in place)
    util.along(line, xy + 1.0)
    assert len(calls) == 2  # (other points: looked for)
    for k in range(util.ALONG_KEPT + 3):  # (only the last few are kept)
        util.along(line, xy + 2.0 + k)
    assert len(util._ALONG) <= util.ALONG_KEPT


def test_the_grounds_heights_are_what_each_triangle_gives():
    """The ground read at many points while grading (0.105.53: each triangle's own numbers worked out once): every
    height is its triangle's plane at the point, the first triangle in the surface's order where two overlap, and
    nothing outside."""
    from ridge_core.sampling import TinSampler
    from ridge_core.terrain import Tin

    rng = np.random.default_rng(5)
    n = 12
    gx, gy = np.meshgrid(np.arange(n) * 10.0, np.arange(n) * 10.0)
    pts = np.column_stack([gx.ravel(), gy.ravel(), rng.uniform(0.0, 30.0, n * n)])
    tris = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            tris += [(a, a + 1, a + n + 1), (a, a + n + 1, a + n)]
    tris = np.array(tris)
    s = TinSampler(Tin(pts, tris, None))
    xy = rng.uniform(-5.0, (n - 1) * 10.0 + 5.0, (4000, 2))
    got = s.sample(xy)
    want = np.full(len(xy), np.nan)
    for k, (x, y) in enumerate(xy):  # (the plain way, a point and a triangle at a time)
        for t in tris:
            a, b, c = pts[t]
            v0, v1, v2 = b[:2] - a[:2], c[:2] - a[:2], np.array([x, y]) - a[:2]
            den = v0[0] * v1[1] - v1[0] * v0[1]
            u = (v2[0] * v1[1] - v1[0] * v2[1]) / den
            v = (v0[0] * v2[1] - v2[0] * v0[1]) / den
            if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9:
                want[k] = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
                break
    assert np.array_equal(np.isnan(got), np.isnan(want)) and np.isnan(got).any() and np.isfinite(got).sum() > 3000
    assert np.array_equal(got[np.isfinite(got)], want[np.isfinite(want)])  # (to the last bit)
    assert len(TinSampler(Tin(pts, tris[:0], None)).sample(xy[:5])) == 5  # (no triangles: nothing, no error)


def test_an_existing_tree_of_unknown_age_is_sized_at_the_first_phase_and_grows_on(site, tmp_path):  # noqa: F811
    """Fen 261224: "If Im building a new existing site, often I dont know the age of the trees. Id like to be able
    to place a tree and scale it to the size shown in the Lidar Scan ... can it remember that and just age the tree
    to the relative proportion of its mature size? ... they should still work with the time based system." Its
    height at the first phase is typed; its age is worked out along its species' growth; it grows on. As tall as
    its species' mature height or taller: full grown at that height."""
    import datetime

    import ifcopenshell.util.element
    import pytest
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan, plantbrowser, plantlife
    from ridge_core.fromscan_sample import sample

    p = site
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    fromscan.bring_in_trees(p, run)
    el = fromscan.scanned(p, "tree")[0]
    t = ifcopenshell.util.element.get_type(el)
    assert plantlife.planted_on(p, el)[1]  # (an existing plant)
    mature = plantlife.value(p, t, "MatureHeight")[0]
    planted = plantlife.value(p, t, "PlantedHeight")[0]
    first = plantlife.phase_dates(p)[0][2]

    def size(years=0.0):
        prep = plantlife.prepare(p, [el])[0]
        return plantlife.at(prep, first + datetime.timedelta(days=round(365.25 * years)))

    keys = [f.key for f, _v in plantbrowser.plant_fields(p, el, None)]
    assert "HeightNow" in keys and "WidthNow" in keys
    h = planted + 0.4 * (mature - planted)
    plantbrowser.set_plant_value(p, el, "HeightNow", h)
    assert size()["height"] == pytest.approx(h, abs=0.01)
    assert 0 < plantbrowser.own_values(el)["PlantedAge"] < plantlife.value(p, t, "MatureAge")[0]
    assert h + 0.1 < size(10)["height"] <= mature + 1e-6  # (it grows on, toward its species' mature height)
    assert size(500)["height"] == pytest.approx(mature, abs=0.01)
    shown = dict((f.key, v) for f, v in plantbrowser.plant_fields(p, el, None))
    assert shown["HeightNow"] == pytest.approx(h, abs=0.01)
    # its width now: kept as its own proportion as it grows
    plantbrowser.set_plant_value(p, el, "WidthNow", 7.5)
    assert size()["spread"] == pytest.approx(7.5, abs=0.01) and size(10)["spread"] > 7.5
    assert size()["height"] == pytest.approx(h, abs=0.01)  # (its height is as typed)
    # taller than its species grows: full grown, at that height, now and later
    plantbrowser.set_plant_value(p, el, "HeightNow", mature * 1.5)
    assert size()["height"] == pytest.approx(mature * 1.5, abs=0.01)
    assert size(10)["height"] == pytest.approx(mature * 1.5, abs=0.01)
    assert "PlantedAge" not in plantbrowser.own_values(el)
    # emptied: its species' again (an existing plant: full grown)
    plantbrowser.set_plant_value(p, el, "HeightNow", 0)
    plantbrowser.set_plant_value(p, el, "WidthNow", 0)
    assert size()["height"] == pytest.approx(mature, abs=0.01) and not plantbrowser.own_values(el)
    # the rule itself
    v = {"PlantedHeight": 5.0, "MatureHeight": 50.0, "MatureAge": 40.0, "PlantedAge": 3.0}
    assert plantlife.age_for_height(v, 3.0, 60.0) is None and plantlife.age_for_height(v, 3.0, 4.0) == 3.0
    a = plantlife.age_for_height(v, 3.0, 27.5)
    assert 5.0 + plantlife.growth(a, 3.0, 40.0) * 45.0 == pytest.approx(27.5, abs=1e-6)


def test_scanned_trees_grow_and_a_plant_marked_existing_is_the_first_phases(site, tmp_path):  # noqa: F811
    """Fen 261224, of trees from Ridge Points: "they can grow relative to the mature height and width of the species
    assigned to them" (they were full grown at the scan's size, whatever their species); and "if the tree is marked
    existing, it goes into the Existing phase and follows these rules"."""
    import datetime

    import ifcopenshell.util.element
    from test_fromscan import E0, H0, N0

    from ridge_core import fromscan, phases, plantbrowser, plantlife, plants, states
    from ridge_core.fromscan_sample import sample
    from ridge_core.hostsession import HostSession

    p = site
    if len(phases.phases(p)) < 2:
        phases.add_phase(p, "Proposed")
    first, last = phases.phases(p)[0]["id"], phases.phases(p)[-1]["id"]
    run = fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5))
    fromscan.bring_in_trees(p, run)
    day0 = plantlife.phase_dates(p)[0][2]
    grows = 0
    for el in fromscan.scanned(p, "tree"):
        t = ifcopenshell.util.element.get_type(el)
        over = plantbrowser.own_values(el)
        mature = plantlife.value(p, t, "MatureHeight")[0]
        prep = plantlife.prepare(p, [el])[0]
        now = plantlife.at(prep, day0)["height"]
        later = plantlife.at(prep, day0 + datetime.timedelta(days=3653))["height"]
        if "MatureHeight" in over:  # (taller than its species grows: full grown at the scan's height)
            assert over["MatureHeight"] >= mature - 1e-6 and later == now
        else:  # (smaller: it is the scan's height now, and grows toward its species')
            assert "PlantedAge" in over and now < mature and later > now
            grows += 1
    assert grows  # (the made-up scan has trees smaller than their species grows)
    # a plant placed in the Proposed phase, then marked Existing: the first phase's
    s = HostSession()
    s.project = p
    s.sid = phases.base_of(p, last)
    t = next(iter(plants.species_types(p).values()))
    x, y, _z = states.position(p, fromscan.scanned(p, "tree")[0], s.sid)  # (on the ground: beside a tree)

    class Level:  # (the made-up site has no ground here: any height does)
        def sample(self, xy):
            return [float(_z)] * len(xy)

    new = plants.place_plant(p, t, x + 2.0, y + 2.0, Level(), sid=s.sid)
    assert phases.phase_of(p, new) == last and not plantlife.planted_on(p, new)[1]
    s.plants.set_plant_status([new.GlobalId], "Existing")
    assert phases.phase_of(p, new) == first and plantlife.planted_on(p, new)[1]
    assert states.visible(p, new, phases.base_of(p, first)) and states.visible(p, new, s.sid)
