"""Rails, side targets and exact meshes (0.8.8; RDG requests: a rail preview, control of the
rails, and graded surfaces as "a sharp perfect representation of the geometry")."""

import numpy as np
import pytest
import shapely
from test_grading import proj, z_at  # noqa: F401 (the fixture)

from ridge_core import grading, profiles, rails, regrade, states, terrain
from ridge_core.refresh import refresh


def _design(p, el):
    from ridge_core import phases

    ground = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).sampler({})
    return grading.Design(p, el, ground), ground


def test_rails_of_an_area_meet_the_ground_at_the_top_of_slope(proj):  # noqa: F811
    el = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    design, ground = _design(proj, el)
    r = rails.Rails.of(design, ground, 1.0)
    assert np.allclose(r.base_edge[:, 2], 6.0)  # a level base
    g = ground(r.top_of_slope[:, :2])
    ok = np.isfinite(g)
    assert np.abs(r.top_of_slope[ok, 2] - g[ok]).max() < 1e-6  # the top of slope is on the ground
    graded = design.grade(r.top_of_slope[ok, :2], g[ok])
    assert np.abs(graded - g[ok]).max() < 0.3  # and the side meets it there (within a march step)
    assert r.footprint.contains(shapely.box(-20, -20, 20, 20))
    assert set(r.lines()) == {"Armature", "BaseEdge", "DaylightLine"}


def test_an_exact_area_is_flat_planes_with_the_same_volumes_as_a_grid(proj):  # noqa: F811
    poly = shapely.box(-20, -20, 20, 20)
    exact = grading.add_area(proj, poly, 6.0)
    assert grading.params(exact)["Mesh"] == "sharp"
    refresh(proj)
    view = terrain.terrain_view(proj, states.BASE)
    flat = []
    for key, el in view.items():
        if terrain.status_of(el) != "NEW":
            continue
        tin = terrain.read_surface(el)
        inner = shapely.contains_xy(poly.buffer(-1e-3), tin.points[:, 0], tin.points[:, 1])
        assert np.allclose(tin.points[inner, 2], 6.0, atol=1e-6)
        lo, hi = tin.points[:, :2].min(axis=0), tin.points[:, :2].max(axis=0)
        edge = (np.abs(tin.points[:, :2] - lo) < 1e-6).any(axis=1) | (np.abs(tin.points[:, :2] - hi) < 1e-6).any(
            axis=1
        )
        flat.append((inner & ~edge).sum())
    # the base has no points of its own (only the tiles' shared edges): its triangles span it, flat
    assert sum(flat) == 0
    assert z_at(proj, [(0, 0), (10, -7)]) == pytest.approx([6.0, 6.0], abs=1e-6)
    # the same Area as a Grid: the same cut and fill (counted per DEM cell either way)
    cut_e, fill_e = _cutfill(proj, exact)
    grading.edit(proj, exact, states.BASE, Mesh="grid")
    refresh(proj)
    cut_g, fill_g = _cutfill(proj, exact)
    assert cut_e == pytest.approx(cut_g, rel=0.02) and fill_e == pytest.approx(fill_g, rel=0.02)


def _cutfill(p, el):
    import ifcopenshell.util.element as ue

    cut = fill = 0.0
    for e in p.model.by_type("IfcElement"):
        ps = ue.get_pset(e, "Ridge_Earthworks") or {}
        if ps.get("Source") == el.GlobalId and states.visible(p, e, states.BASE):
            if ps.get("Kind") == "CUT":
                cut += float(ps["Volume"])
            else:
                fill += float(ps["Volume"])
    assert cut + fill > 0
    return cut, fill


def test_exact_tiles_still_meet_their_neighbours(proj):  # noqa: F811
    grading.add_linear(proj, np.array([[-90, -45, 0.0], [90, 45, 0.0]]), ZMode="project", Offset=-2.0)
    refresh(proj)
    view = terrain.terrain_view(proj, states.BASE)
    pts = {k: terrain.read_surface(e).points for k, e in view.items()}
    size = terrain.tile_size(proj)
    for (i, j), p in pts.items():
        right = pts.get((i + 1, j))
        if right is None:
            continue
        x = (i + 1) * size
        a = p[np.abs(p[:, 0] - p[:, 0].max()) < 1e-6]
        b = right[np.abs(right[:, 0] - right[:, 0].min()) < 1e-6]
        if abs(a[:, 0].max() - b[:, 0].min()) > 1e-6:
            continue  # tiles that overlap by half a cell: their shared column
        sa = {tuple(np.round(q, 5)) for q in a}
        sb = {tuple(np.round(q, 5)) for q in b}
        assert sa == sb, (i, j, x)


def test_sides_to_a_target_elevation_and_to_a_target_line(proj):  # noqa: F811
    poly = shapely.box(-20, -20, 20, 20)
    el = grading.add_area(proj, poly, 6.0, Sides="elevation", TargetElevation=8.0,
                          profile=profiles.Profile("P", 0.0, 2.0, 2.0))  # fmt: skip
    design, ground = _design(proj, el)
    r = rails.Rails.of(design, ground, 1.0)
    assert r.side_end is not None and np.allclose(r.side_end[:, 2], 8.0, atol=0.01)  # up 2 at 1:2
    d = shapely.distance(shapely.Polygon(r.base_edge[:, :2]), shapely.points(r.side_end[:, :2]))
    assert np.median(d) == pytest.approx(4.0, abs=0.05)
    line = grading.add_target(proj, np.array([[-60, 35, 0.0], [60, 35, 0.0]]))
    assert grading.target_by_ref(proj, "G1") == line
    lin = grading.add_area(proj, shapely.box(-10, 5, 10, 15), 4.0, Sides="line", TargetLine=line.GlobalId)
    design, ground = _design(proj, lin)
    north = np.array([[0.0, 25.0]])  # halfway from the base edge (y 15) to the target line (y 35)
    gz = float(ground(np.array([[0.0, 35.0]]))[0])
    assert design.grade(north, ground(north))[0] == pytest.approx((4.0 + gz) / 2, abs=0.05)
    beyond = np.array([[0.0, 40.0]])
    assert design.grade(beyond, ground(beyond))[0] == pytest.approx(ground(beyond)[0])
    refresh(proj)  # both regrade without error
    from ridge_core import operations

    assert not operations.info(proj, el).get("error") and not operations.info(proj, lin).get("error")


def test_top_of_slope_rail_has_its_own_fillet(proj):  # noqa: F811
    from ridge_core import armature

    el = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    design, ground = _design(proj, el)
    sharp = rails.Rails.of(design, ground, 1.0)
    round_ = rails.Rails.of(design, ground, 1.0, armature.LineSettings(fillet=8.0, resample=1.0))
    assert len(round_.top_of_slope) != len(sharp.top_of_slope)
    assert grading.DEFAULTS[grading.AREA]["TopOfSlopeFillet"] == grading.RAIL_DEFAULT == 0.0


def test_the_rail_preview_needs_no_refresh(proj):  # noqa: F811
    from test_grading import _session

    a = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    s = _session(proj)
    assert s.rails.rail_preview_on and s.rails.rail_preview_mode == "precise"  # on by default (0.9.1: one toggle)
    assert s.rails.rail_preview() == {}  # only the selected operations (Fen 0.9.0)
    s.rails.set_rail_preview(pick={a.GlobalId})
    prev = s.rails.rail_preview()
    assert prev[a.GlobalId]["tag"] == "A1" and not prev[a.GlobalId]["note"]
    assert set(prev[a.GlobalId]["lines"]) >= {"BaseEdge", "DaylightLine"}
    assert not terrain.surfaces(proj, "NEW")  # nothing regraded


def test_rail_preview_rough_precise_and_following_settings(proj):  # noqa: F811
    """Fen (0.8.8): the preview took seconds and blocked work, and didn't follow a change of
    Sides. 0.9.0: Rough and Precise for the selected operations, each worked out again only when
    it changed, and its settings are part of what it depends on."""
    import time

    from test_grading import _session

    a = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    b = grading.add_area(proj, shapely.box(40, 40, 60, 60), 2.0)
    s = _session(proj)
    s.rails.set_rail_preview("precise", {a.GlobalId, b.GlobalId})
    k0 = s.rails.rail_preview_key()
    precise = s.rails.rail_preview()
    t = time.perf_counter()
    assert s.rails.rail_preview() is not None and s.rails.rail_preview_key() == k0  # nothing changed: kept
    assert time.perf_counter() - t < 0.05
    s.set_operation_option(a.GlobalId, "Sides", "fixed")
    s.set_operation_option(a.GlobalId, "SideWidth", 4.0)
    assert s.rails.rail_preview_key() != k0
    fixed = s.rails.rail_preview()
    assert fixed[b.GlobalId] is precise[b.GlobalId]  # the other one wasn't worked out again
    a_tos = fixed[a.GlobalId]["lines"]["DaylightLine"][0]
    d = shapely.distance(shapely.box(-20, -20, 20, 20).exterior, shapely.points(a_tos[:, :2]))
    assert d.max() == pytest.approx(4.0, abs=0.05)  # follows Sides: Fixed width 4
    assert "SideEnd" in fixed[a.GlobalId]["lines"]
    s.rails.set_rail_preview("rough")
    rough = s.rails.rail_preview()
    tb_r, tb_p = (x[b.GlobalId]["lines"]["DaylightLine"][0] for x in (rough, precise))
    area_r, area_p = (shapely.Polygon(t[:, :2]).area for t in (tb_r, tb_p))
    assert area_r == pytest.approx(area_p, rel=0.25)  # rough is close on gentle ground
    s.rails.set_rail_preview("off")
    assert s.rails.rail_preview() == {} and not s.rails.rail_preview_on


def test_cut_and_fill_comparisons_see_exact_tiles(proj):  # noqa: F811
    """Found in 0.8.8's own testing: comparisons assumed both tiles had the same points, so an
    Exact tile showed "no change" in Terrain Analysis. Now both are taken on the same points."""
    from ridge_core import compare
    from ridge_core.survey import SurveyGrid

    grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    refresh(proj)
    against = compare.default(proj, states.BASE)
    grid = SurveyGrid(proj)
    parts = compare.depths(proj, states.BASE, against, grid)
    assert parts and any((d != 0).any() for _p, d in parts.values())
    for key, (pts, d) in compare.depths(proj, states.BASE, against, grid, on_finished=True).items():
        fin = terrain.read_surface(terrain.terrain_view(proj, states.BASE)[key])
        assert len(pts) == len(fin.points) == len(d)  # one value per vertex of the mesh drawn


def _hairpin(p, **settings):
    a = np.linspace(-np.pi / 2, np.pi / 2, 25)
    arc = np.column_stack([8 * np.cos(a), 8 * np.sin(a), np.zeros_like(a)])
    pts = np.vstack([[[-30, -8, 0.0]], arc, [[-30, 8, 0.0]]])
    return grading.add_linear(p, pts, ZMode="project", **settings)


@pytest.mark.parametrize("sides", ["fixed", "daylight"])
def test_top_of_slope_round_a_tight_curve_does_not_cross_itself(proj, sides):  # noqa: F811
    """Fen (0.8.8): star shapes with fillets, and "constraint edges can't be resolved". Round a
    tight curve the lines cast out from the base edge cross, so the top of slope tangled; it is
    now the outline of the ground the sides cover, which can't cross itself, filleted after."""
    el = _hairpin(proj, Sides=sides, SideWidth=15.0, Offset=-4.0)
    design, ground = _design(proj, el)
    for fillet in (0.0, 5.0):
        r = rails.Rails.of(design, ground, 1.0, grading.armature.LineSettings(fillet, 0.0))
        for ring in [r.top_of_slope] + ([r.side_end] if r.side_end is not None else []):
            assert shapely.LinearRing(ring[:, :2]).is_simple
        assert r.footprint.is_valid and r.footprint.contains(design.region.buffer(-1e-3))
    refresh(proj)
    from ridge_core import operations

    assert not operations.info(proj, el).get("error")
    assert "note" not in operations.info(proj, el)


def test_rail_settings_default_to_none_and_are_their_own():
    """Fen (0.8.8): the rails' fillet and resample showed -1 ("the armature's"); 0 is none now,
    and each rail's own setting is used as it is."""
    assert grading.DEFAULTS[grading.AREA]["TopOfSlopeFillet"] == 0.0
    prm = dict(grading.DEFAULTS[grading.LINEAR], Fillet=4.0, Resample=2.0)
    s = grading._rail(prm, "TopOfSlope")
    assert (s.fillet, s.resample) == (0.0, 0.0)
    s = grading._rail(dict(prm, TopOfSlopeFillet=-1.0), "TopOfSlope")  # an 0.8.8 file: none
    assert s.fillet == 0.0


def test_sharp_tiles_have_no_points_closer_than_stored_coordinates(proj):  # noqa: F811
    """Found in 0.9.0's own testing (Blender crashed drawing a new Area): a Sharp tile had two
    points closer than the 0.001 coordinates are stored to; stored, they became one point and its
    triangle had two corners at it. Points are now welded at the stored precision."""
    rng = np.random.default_rng(3)
    for k in range(6):
        x, y = rng.uniform(-60, 40, 2)
        w, h = rng.uniform(8, 40, 2)
        grading.add_area(proj, shapely.box(x, y, x + w, y + h).buffer(rng.uniform(0, 4)), float(rng.uniform(-4, 8)),
                         Sides=["daylight", "fixed", "elevation"][k % 3], SideWidth=7.0)  # fmt: skip
    _hairpin(proj, Sides="fixed", SideWidth=9.0, Offset=-3.0)
    refresh(proj)
    n = 0
    for el in terrain.surfaces(proj, "NEW"):
        t = terrain.read_surface(el)
        xy = np.round(t.points[:, :2], 3)
        assert len(np.unique(xy, axis=0)) == len(xy)
        tr = t.triangles
        assert not ((tr[:, 0] == tr[:, 1]) | (tr[:, 1] == tr[:, 2]) | (tr[:, 0] == tr[:, 2])).any()
        n += 1
    assert n > 0


def test_cut_and_fill_colours_one_per_point_of_every_sharp_tile(proj):  # noqa: F811
    """Fen (0.9.0): Blender showed "index 72171 is out of bounds for axis 0 with size 72164" and
    no terrain. Edge points of a Sharp tile that the old ground doesn't reach were left out of the
    cut and fill colors, so there were fewer colors than points."""
    from ridge_core import compare
    from ridge_core.survey import SurveyGrid

    pts = np.array([[-150, 50, 0], [-100, -20, 0], [-40, 60, 0], [10, -30, 0], [60, 80, 0.0]])
    grading.add_linear(proj, pts, ZMode="project", Offset=2.0)
    grading.add_area(proj, shapely.box(-40, -40, 0, -10), 2.0)
    refresh(proj)
    against = compare.default(proj, states.BASE)
    view = terrain.terrain_view(proj, states.BASE)
    parts = compare.depths(proj, states.BASE, against, SurveyGrid(proj), on_finished=True)
    assert parts
    for key, (p, d) in parts.items():
        assert len(p) == len(d) == len(terrain.read_surface(view[key]).points)
    terrain.merged_view({k: view[k] for k in parts}, {k: d for k, (_p, d) in parts.items()})


def test_comparison_reaches_edge_points_rounded_when_saved():
    """Fen (0.9.0): "index 72171 is out of bounds for axis 0 with size 72164" in Blender, no terrain.
    Saved coordinates are rounded to 0.001, so a Sharp tile's edge points sat a hair outside the
    old ground's grid (x.30695 → x.307) and the comparison left them out: fewer cut and fill colors
    than points. They are now taken at the tile's edge."""
    from unittest import mock

    from ridge_core import compare
    from ridge_core.terrain import Tin

    g = np.arange(0, 11) * 1.0 + 0.30695  # a DEM grid not on 0.001
    xx, yy = np.meshgrid(g, g)
    pts = np.column_stack([xx.ravel(), yy.ravel()])
    idx = np.arange(121).reshape(11, 11)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    ref = Tin(np.column_stack([pts, np.zeros(len(pts))]), np.vstack([np.c_[a, b, d], np.c_[a, d, c]]), None)
    fin_pts = np.round(np.column_stack([pts * 1.0, np.ones(len(pts))]), 3)  # the finished tile, saved
    with mock.patch.object(compare.terrain, "read_surface", lambda el: ref), mock.patch.object(
        compare.terrain, "status_of", lambda el: "NEW"
    ):  # fmt: skip
        pf, pr = compare._on_same_points("fin", "ref", fin_pts, ref.points, None, on_finished=True)
    assert len(pf) == len(pr) == len(fin_pts)
    assert np.isfinite(pr[:, 2]).all() and np.allclose(pf[:, 2] - pr[:, 2], 1.0)


@pytest.mark.parametrize("sides", ["fixed", "daylight"])
def test_round_or_mitred_corners(proj, sides):  # noqa: F811
    """Fen (0.9.0): with every fillet at 0 the daylight line was rounded at outside corners (the
    sides go round them as a cone). Corners: Mitred keeps them sharp, as the base edge is."""
    from test_grading import _session

    box = shapely.box(-20, -20, 20, 20)
    a = grading.add_area(proj, box, 6.0, Sides=sides, SideWidth=4.0)
    s = _session(proj)
    s.rails.set_rail_preview("precise", {a.GlobalId})
    out = {}
    for corners in ("round", "mitred"):
        s.set_operation_option(a.GlobalId, "Corners", corners)
        day = s.rails.rail_preview()[a.GlobalId]["lines"]["DaylightLine"][0]
        out[corners] = shapely.Polygon(day[:, :2])
        far = shapely.distance(box, shapely.points(day[:, :2])).max()
        reach = float(shapely.distance(box, shapely.points(day[:, :2])).min()) if sides == "fixed" else None
        if corners == "round":
            assert far < (reach or far) * 1.05 + 0.1  # an arc: no point further than the sides reach
        else:
            assert sides != "fixed" or far == pytest.approx(4.0 * np.sqrt(2), rel=0.03)  # the mitre's tip
    assert out["mitred"].area > out["round"].area
    assert out["mitred"].contains(out["round"].buffer(-0.5))


def test_mitred_corners_graded_sharp(proj):  # noqa: F811
    """Corners: Mitred, graded (Mesh: Sharp): the side's end keeps its height round the corner and
    the crease is a breakline (no rounding back in the terrain)."""
    box = shapely.box(-20, -20, 20, 20)
    grading.add_area(proj, box, 6.0, Sides="fixed", SideWidth=4.0, Corners="mitred")
    refresh(proj)
    view = terrain.terrain_view(proj, states.BASE)
    tin = terrain.merged_tins({k: terrain.read_surface(e) for k, e in view.items() if terrain.status_of(e) == "NEW"})
    from ridge_core.sampling import TinSampler
    from ridge_core.terrain import Tin

    z = TinSampler(Tin(tin[0], tin[1], None)).sample(np.array([[21.5, 21.5], [-21.5, 21.5], [21.5, 0.0]]))
    assert np.allclose(z[:2], z[2], atol=0.05)  # on the crease, as high as along the side (1.5 out)


def test_a_winding_linear_lying_on_the_ground_builds_sharp(proj):  # noqa: F811
    """A guard for the 0.10.0 change to how breaklines go into a Sharp tile (all noded together
    first). It came from Site C's L3 switched on, where one tile fell back to a Grid ("Intersection
    of constraint edges can not be resolved"); that case was checked by hand on the private file
    (now built Sharp), as it could not be reproduced with made-up data."""
    from ridge_core import operations

    a = np.linspace(0, 2 * np.pi, 60)
    pts = np.column_stack([-60 + np.linspace(0, 120, 60), 15 * np.sin(a), np.zeros(60)])
    el = grading.add_linear(proj, pts, ZMode="project", Offset=0.0, Mesh="sharp", Fillet=5.0)
    refresh(proj)
    assert not operations.info(proj, el).get("note")


def test_station_lines_go_rail_to_rail_across_the_base(proj):  # noqa: F811
    """Fen 261210: "make the station blue lines just a fixed width, say the width of the base, and across the base
    (ie. if its left aligned the blue line would always go from base rail to base rail": the same with Rail Preview
    on or off, and never out to a far daylight or another stretch."""
    from test_grading import _session

    from ridge_core import states, stations

    lin = grading.add_linear(proj, np.array([[-40.0, 0.0, -3.0], [40.0, 0.0, -3.0]]), "Swale")
    lin = stations.add(proj, lin, states.BASE, station=40.0)[0]
    s = _session(proj)
    [m] = [m for m in s.alignments.station_marks() if m["guid"] == lin.GlobalId]
    half = m["half"]
    assert m["station_span"] == [(half, half)]
    s.rails.set_rail_preview(pick={lin.GlobalId})
    [m] = [m for m in s.alignments.station_marks() if m["guid"] == lin.GlobalId]
    assert m["station_span"] == [(half, half)]  # (not out to the preview's edges)
    s.rails.set_rail_preview("off")
    for side, want in (("left", (0.0, 2 * half)), ("right", (2 * half, 0.0))):
        lin = grading.edit(proj, lin, states.BASE, BaseLine=side)
        [m] = [m for m in s.alignments.station_marks() if m["guid"] == lin.GlobalId]
        assert m["station_span"] == [pytest.approx(want)]


def test_an_operation_switched_off_is_not_previewed(proj):  # noqa: F811
    """Fen 261207: "when I turn off an operation in the terrain operations list, the rail preview still shows"."""
    from test_grading import _session

    lin = grading.add_linear(proj, np.array([[-40.0, 0.0, -3.0], [40.0, 0.0, -3.0]]), "Swale")
    s = _session(proj)
    s.rails.set_rail_preview(pick={lin.GlobalId})
    assert lin.GlobalId in s.rails.rail_preview()
    key_on = s.rails.rail_preview_key()
    s.set_operation_enabled(lin.GlobalId, False)
    assert lin.GlobalId not in s.rails.rail_preview() and s.rails.rail_preview_key() != key_on
    s.set_operation_enabled(lin.GlobalId, True)
    assert lin.GlobalId in s.rails.rail_preview()
    s.rails.set_rail_preview("off")


def test_the_rail_preview_for_every_operation_shown(proj):  # noqa: F811
    """Fen 261207: "Option to turn just selected or all rails previews on ... either only selected, or all visible"."""
    from test_grading import _session

    a = grading.add_linear(proj, np.array([[-40.0, 0.0, -3.0], [40.0, 0.0, -3.0]]), "Swale")
    b = grading.add_linear(proj, np.array([[-40.0, 60.0, -3.0], [40.0, 60.0, -3.0]]), "Swale")
    s = _session(proj)
    s.rails.set_rail_preview(pick={a.GlobalId})
    assert set(s.rails.rail_preview()) == {a.GlobalId}
    s.rails.set_rail_preview_scope("all")
    assert {a.GlobalId, b.GlobalId} <= set(s.rails.rail_preview())
    s.set_operation_enabled(b.GlobalId, False)
    assert b.GlobalId not in s.rails.rail_preview()  # (switched off: not previewed)
    s.rails.set_rail_preview_scope("selected")
    s.rails.set_rail_preview("off")


def test_the_overall_limit_of_grading_merges_every_operations(proj):  # noqa: F811
    """Fen 261210: "Can the rail previews have an outside bound to the merged limits of grading for all the
    operations and can this also be export to the CAD"."""
    from test_grading import _session

    a = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    b = grading.add_area(proj, shapely.box(15, -10, 45, 10), 4.0)  # overlapping a's limit
    from ridge_core.refresh import refresh

    refresh(proj)  # (0.60.2: the limit is where the ground changed, read from the graded terrain)
    s = _session(proj)
    s.rails.set_rail_preview("precise", {a.GlobalId, b.GlobalId})
    prev = s.rails.rail_preview()
    [ring] = prev[rails.OVERALL]["lines"]["OverallLimit"]
    outline = shapely.Polygon(ring[:, :2])
    own = [shapely.Polygon(prev[g]["lines"]["DaylightLine"][0][:, :2]) for g in (a.GlobalId, b.GlobalId)]
    both = shapely.union_all(own)
    # (the outline of the ground changed by more than an inch: within the daylight lines, near all of them)
    assert outline.buffer(1.0).contains(shapely.box(-19, -19, 19, 19)) and outline.within(both.buffer(2.0))
    assert outline.area == pytest.approx(both.area, rel=0.15)
    assert outline.contains(shapely.box(-20, -20, 45, 10).buffer(-0.5))
    assert np.isfinite(ring[:, 2]).all()
