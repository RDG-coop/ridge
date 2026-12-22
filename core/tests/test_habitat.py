"""Habitat pattern, a first round (0.47; docs/briefs: ecology-proposal, step 1): woodland patches and their
interior, a clearing's before and after named as Forman's change, vernal pools and Calhoun & Klemens's checks."""

import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, habitat, hardscape, phases, plants, states
from ridge_core.intake import context
from ridge_core.sampling import GradeSampler


def _wood(p):
    """Existing oaks 25 ft apart over 300 x 200 ft (grown: one closed canopy)."""
    g = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    for x in range(-150, 151, 25):
        for y in range(-100, 101, 25):
            el = plants.place_plant(p, oak, float(x), float(y), g)
            p.set_pset(el, "Ridge_Plant", {"Status": "Existing"})  # (as Ridge Points brings them: grown)
    habitat.set_setting(p, "EdgeDepth", 30.0)
    return oak


_OAK = []


def test_woodland_patches_their_interior_and_shape(flat):  # noqa: F811
    p = flat
    _OAK[:] = [_wood(p)]
    v = habitat.view(p, states.BASE)
    [w] = v["patches"]
    from ridge_core import plantlife

    r = float(plantlife.value(p, _OAK[0], "MatureSpread")[0]) / 2  # (grown crowns)
    a, b = 300 + 2 * r, 200 + 2 * r
    assert w.ident == "W1" and w.area_ac == pytest.approx(a * b / 43560, rel=0.08)
    assert w.interior_ac == pytest.approx((a - 60) * (b - 60) / 43560, rel=0.1) and 0 < w.interior_share < 1
    assert 0.5 < w.compactness < 0.85 and w.elongation == pytest.approx(a / b, rel=0.1)
    assert "1 woodland patch" in v["lines"][0]
    hardscape.add(p, hardscape.AREA, "Court", coords=[(-20, -20), (20, -20), (20, 20), (-20, 20)])
    [w2] = habitat.view(p, states.BASE)["patches"]
    assert w2.area_ac < w.area_ac and w2.interior_ac < w.interior_ac  # (built: no longer woodland)


def test_a_clearing_is_named_as_the_change_it_makes(flat):  # noqa: F811
    p = flat
    _wood(p)
    pid = phases.phases(p)[-1]["id"]
    middle = clearing.add(p, shapely.box(-30, -30, 30, 30), "Glade", pid, types=("Tree",))
    lines = habitat.clearing_effect(p, middle, states.BASE)
    assert "Perforation" in lines[1] and "→" in lines[0]
    after = sum(q.interior_ac for q in habitat.patches(p, habitat.cover(p, states.BASE).woodland))
    before = sum(q.interior_ac for q in habitat.patches(p, habitat.cover(p, states.BASE, without=middle).woodland))
    assert after < before
    edge = clearing.add(p, shapely.box(120, -40, 200, 40), "Edge cut", pid, types=("Tree",))
    assert "Shrinkage" in habitat.clearing_effect(p, edge, states.BASE)[1]
    strip = clearing.add(p, shapely.box(-35, -200, 35, 200), "Drive", pid, types=("Tree",))
    assert "Dissection" in habitat.clearing_effect(p, strip, states.BASE)[1]


def test_vernal_pools_and_their_checks(flat):  # noqa: F811
    p = flat
    _wood(p)
    e, n, _ = p.origin

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    context.import_layer(p, [shapely.Point(e + 100.0, n).buffer(20.0)], [{"name": "Pool A"}], "Vernal pools",
                         {"name": "str"}, grade=Flat())  # fmt: skip
    habitat.set_setting(p, "PoolLayer", "Vernal pools")
    [pool] = habitat.pools(p, states.BASE)
    assert pool.ident == "VP1" and all(ok for _r, ok, _w in pool.checks) and pool.condition == "Meets"
    hardscape.add(p, hardscape.AREA, "Shed pad", coords=[(150, -10), (170, -10), (170, 10), (150, 10)])
    [pool] = habitat.pools(p, states.BASE)
    assert not pool.checks[0][1] and "envelope" in pool.checks[0][0]  # built within 100 ft
    hardscape.add(p, hardscape.AREA, "Lot", coords=[(-700, -700), (700, -700), (700, -40), (-700, -40)])
    [pool] = habitat.pools(p, states.BASE)
    assert not pool.checks[1][1] and pool.condition == "Does not meet"
    lines = habitat.pool_lines(pool)
    assert any("Calhoun & Klemens" in t for t in lines) and any("field survey" in t for t in lines)


def test_the_habitat_list_and_a_clearings_button(flat):  # noqa: F811
    """The Habitat Pattern list: Settings first (worked out on asking), patches, pools; a clearing's button."""
    from test_grading import _session

    from ridge_core import panel

    p = flat
    _wood(p)
    s = _session(p)
    assert [it.id for it in s.habitat.habitat_items()] == ["settings"]  # (nothing worked out until asked)
    # 0.105.10: the standard list (listkinds.Habitat) gives the same rows and options, and its button works it out
    from ridge_core import listkinds

    assert listkinds.get("habitat") is not None and [it.id for it in s.kept_items("habitat")] == ["settings"]
    assert s.kept_options("habitat", "settings").lines == s.habitat.habitat_options("settings").lines
    assert "worked out" in s.kept_action("habitat", "settings", "habitat_work_out")
    assert [it.id for it in s.kept_items("habitat")] == ["settings", "W1"]
    s.habitat._habitat = None  # (as it was before asking, for what follows)
    assert [it.id for it in s.habitat.habitat_items()] == ["settings"]
    assert any("Not worked out" in t for t in s.habitat.habitat_options("settings").lines)
    s.habitat.work_out_habitat()
    ids = [it.id for it in s.habitat.habitat_items()]
    assert ids == ["settings", "W1"]
    v = s.habitat.habitat_options("settings")
    assert [f.key for f, _v in v.fields] == [
        "EdgeDepth",
        "Years",
        "CanopyHeight",
        "Gap",
        "Reach",
        "CorridorWidth",
        "PoolLayer",
    ]
    assert ("habitat_work_out", panel.LABELS["habitat_work_out"]) in v.buttons
    s.habitat.set_habitat_option("settings", "EdgeDepth", 60.0)
    assert s.habitat.habitat_view()["patches"][0].interior_ac < 1.0
    assert s.habitat.habitat_lines()["woodland"]
    pid = phases.phases(p)[-1]["id"]
    c = clearing.add(p, shapely.box(-30, -30, 30, 30), "Glade", pid, types=("Tree",))
    assert ("habitat_effect", panel.LABELS["habitat_effect"]) in s.clearings.clearing_options(c.GlobalId).buttons
    s.habitat.clearing_habitat_effect(c.GlobalId)
    assert any("Perforation" in t for t in s.clearings.clearing_options(c.GlobalId).lines)


def test_the_pattern_as_volumes_on_the_ground():
    """Fen 261210: in Blender "very translucent volumes" over the buffers and areas: each a solid whose underside
    follows the ground and whose top stands its height above it (woodland to the canopy height, the interior a
    little lower inside it, a pool's envelope 8 ft, its critical habitat 3 ft)."""
    import numpy as np
    import shapely

    from ridge_core import habitat

    def z_of(xy):
        xy = np.atleast_2d(xy)
        return 100.0 + 0.05 * xy[:, 0]  # a slope

    v, t = habitat.draped_solid(shapely.box(0, 0, 200, 100), z_of, 20.0, 40.0)
    assert len(t) and t.max() < len(v)
    top = v[v[:, 2] > 100.0 + 0.05 * v[:, 0] + 10.0]
    assert np.allclose(top[:, 2], 100.0 + 0.05 * top[:, 0] + 20.0)  # the top follows the ground, inside too
    inside = (top[:, 0] > 1) & (top[:, 0] < 199) & (top[:, 1] > 1) & (top[:, 1] < 99)
    assert inside.any()  # (points inside, not only round the edge)
    ring = shapely.Point(0, 0).buffer(750).difference(shapely.Point(0, 0).buffer(100))
    v2, _t2 = habitat.draped_solid(ring, z_of, 3.0, 50.0)
    assert not shapely.contains_xy(shapely.Point(0, 0).buffer(99), v2[:, 0], v2[:, 1]).any()  # the hole stays
    assert habitat.draped_solid(shapely.Polygon(), z_of, 3.0, 50.0) is None


def test_edges_by_what_they_face_and_corridors_between_patches():
    """Fen 261210 21:05: "illustrate edge condition and different types of corridors from patch to patch": a
    patch's outline in runs, hard where it faces built ground, soft where shrubs, open otherwise; patches within
    Reach linked, unless a third lies between, named by what the link crosses."""
    import numpy as np

    class U:
        metres = 0.3048

    class P:  # (habitat needs only the unit and the settings here)
        length_unit = U
        ifc_project = None

    p = P()
    w1 = shapely.box(0, 0, 200, 200)
    w2 = shapely.box(300, 0, 500, 200)  # 100 ft east
    w3 = shapely.box(1000, 0, 1200, 200)  # 500 ft further: linked only through W2
    built = shapely.box(-60, 0, -5, 200)  # a road west of W1
    shrub = shapely.box(200, 0, 300, 200)  # shrubs between W1 and W2
    cov = habitat.Cover(shapely.union_all([w1, w2, w3]), shrub, built, None)
    ps = [habitat.Patch(f"W{i}", g, g.buffer(-30), 1.0, 0.5, 0.8, 1.0) for i, g in enumerate((w1, w2, w3), 1)]
    import unittest.mock as um

    with um.patch.object(habitat, "settings", lambda _p: dict(habitat.DEFAULTS)):
        es = habitat.edges(p, ps[0], cov)
        lengths = habitat.edge_lengths(p, es)
        assert lengths["hard"] == pytest.approx(200, abs=15) and lengths["soft"] == pytest.approx(200, abs=15)
        assert lengths["open"] == pytest.approx(400, abs=25)
        cs = habitat.corridors(p, ps, cov)
        # (Fen 261210 21:14, Forman: the narrowest width and the gaps decide; twice the edge depth holds interior)
        assert [(c.a, c.b, c.kind, c.quality) for c in cs] == [("W1", "W2", "strip", "Good"),
                                                               ("W2", "W3", "open", "Poor")]  # fmt: skip
        assert cs[0].length_ft == pytest.approx(100) and cs[1].length_ft == pytest.approx(500)
        assert cs[0].narrowest_ft == pytest.approx(200, abs=1) and cs[0].gap_ft == 0
        thin = habitat.Cover(cov.woodland, shapely.box(200, 70, 300, 130), built, None)
        [c] = [x for x in habitat.corridors(p, ps, thin) if x.b == "W2"]
        assert (c.kind, c.quality) == ("line", "Fair") and c.narrowest_ft == pytest.approx(60, abs=1)
        assert "all edge" in c.why[0]
        dots = habitat.Cover(cov.woodland, shapely.union_all([shapely.box(x, 70, x + 25, 130) for x in
                                                              (210, 255)]), built, None)  # fmt: skip
        [c] = [x for x in habitat.corridors(p, ps, dots) if x.b == "W2"]
        assert (
            c.kind == "stepping"
            and c.gap_ft == pytest.approx(40, abs=10)
            and c.longest_gap_ft == pytest.approx(20, abs=10)
        )
        assert c.quality == "Fair"
        pools = [habitat.Pool(f"VP{i}", "", shapely.Point(x, -900).buffer(20), None, None, [], "Meets")
                 for i, x in enumerate((0, 1000, 5000), 1)]  # fmt: skip
        links = [x for x in habitat.corridors(p, ps, cov, pools) if x.ident.startswith("P")]
        assert [(x.a, x.b) for x in links] == [("VP1", "VP2")] and "Calhoun" in habitat.corridor_lines(links[0])[-1]
        cov2 = habitat.Cover(cov.woodland, shapely.Polygon(), shapely.union(built, shapely.box(200, 0, 300, 200)),
                             None)  # fmt: skip
        assert habitat.corridors(p, ps, cov2)[0].kind == "broken"
        hv = {"patches": ps, "pools": [], "edges": {"W1": es}, "corridors": cs}
        z = lambda xy: np.zeros(len(np.atleast_2d(xy)))  # noqa: E731
        vols = habitat.volumes(p, hv, z)
    kinds = {v.kind for v in vols}
    assert {"woodland", "interior", "edge_hard", "edge_soft", "edge_open", "corridor_strip",
            "corridor_open"} <= kinds  # fmt: skip
    wood = next(v for v in vols if v.kind == "woodland")
    assert wood.verts[:, 2].max() == pytest.approx(20 + habitat.ABOVE)  # over the canopy
    f = habitat.fade(wood.verts, z, wood.verts[:, 2].max())
    assert f.max() == 1.0 and f.min() == 0.0  # fading out upward
