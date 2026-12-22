"""Areas, Alignments, profiles and armatures (RDG design 261120: docs/briefs: design-grading-engine)."""

import math

import ifcopenshell
import ifcopenshell.util.element
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import armature, grading, operations, pads, profiles, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

TILE = 50.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Grading", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def z_at(p, xy, sid=states.BASE):
    return GradeSampler(p, sid).sample(np.atleast_2d(np.asarray(xy, float)))


# ---------- armatures


def test_fillet_rounds_corners_to_the_radius_and_resample_keeps_them():
    square = np.array([[0, 0], [20, 0], [20, 20], [0, 20]], float)
    f = armature.fillet(square, 4.0, closed=True)
    # the corner at (20, 20): its arc keeps 4 from (16, 16) and touches both sides 4 back
    centre = np.array([16.0, 16.0])
    arc = f[(f[:, 0] > 16 - 1e-9) & (f[:, 1] > 16 - 1e-9)]
    assert len(arc) >= 3 and np.allclose(np.linalg.norm(arc - centre, axis=1), 4.0)
    assert any(np.allclose(q, [20, 16]) for q in f) and any(np.allclose(q, [16, 20]) for q in f)
    assert not any(np.allclose(q, [20, 20]) for q in f)  # the sharp corner is gone
    r = armature.resample(f, 1.0, closed=True)
    assert all(any(np.allclose(q, k) for k in r) for q in f)  # every point kept
    steps = np.linalg.norm(np.diff(np.vstack([r, r[:1]]), axis=0), axis=1)
    assert steps.max() <= 1.0 + 1e-9
    # a corner too tight for the radius takes what its segments allow
    tight = armature.fillet(np.array([[0, 0], [2, 0], [2, 2]], float), 50.0, closed=False)
    assert np.allclose(tight[0], [0, 0]) and np.allclose(tight[-1], [2, 2])


def test_base_edge_rail_has_its_own_fillet():
    line = shapely.LineString([(0, 0), (40, 0), (40, 40)])
    sharp = armature.base_edge(line, 3.0, armature.LineSettings(), closed=False)
    round_ = armature.base_edge(line, 3.0, armature.LineSettings(fillet=5.0), closed=False)
    assert sharp.area > round_.area > 0.95 * sharp.area  # only the corners changed
    assert sharp.contains(shapely.Point(42.9, -2.9))  # mitred: the outside corner is square
    assert not round_.contains(shapely.Point(42.9, -2.9))


# ---------- profiles


def test_profiles_are_ifc_open_cross_profiles_with_tagged_points(proj, tmp_path):
    prof = profiles.Profile("Swale", base_width=6.0, cut_run=2.0, fill_run=4.0)
    profiles.save(proj, prof)
    assert profiles.get(proj, "Swale") == prof and profiles.names(proj)[-1] == "Swale"
    f = ifcopenshell.open(str(proj.save(tmp_path / "p.ifc")))
    defs = {d.ProfileName: d for d in f.by_type("IfcOpenCrossProfileDef")}
    cut, fill = defs["Swale (cut)"], defs["Swale (fill)"]
    assert list(cut.Tags) == ["Armature", "BaseEdge", "TopOfSlope"]
    assert cut.Widths[0] == pytest.approx(3.0) and cut.Slopes[1] == pytest.approx(math.atan(1 / 2))
    assert fill.Slopes[1] == pytest.approx(-math.atan(1 / 4))
    # the profile curve: base, then the side
    c = prof.curve("cut")
    assert np.allclose(c[:2], [[0, 0], [3, 0]]) and c[2, 1] / (c[2, 0] - 3) == pytest.approx(0.5)


def test_cut_and_fill_slopes_are_separate():
    prof = profiles.Profile("P", 0.0, cut_run=2.0, fill_run=4.0)
    d = np.array([4.0, 4.0])
    z = prof.surface(d, np.array([10.0, 10.0]), np.array([20.0, 0.0]))
    assert z == pytest.approx([12.0, 9.0])  # cut rises 1 in 2, fill falls 1 in 4


# ---------- Areas


def test_an_area_grades_like_the_pad_it_replaces(proj):
    """A pad (0.8.5) and an Area with the same outline, elevation and daylight slope give the
    same terrain: pads became Areas without changing anyone's grading."""
    poly = shapely.box(-20, -20, 20, 20)
    before = {k: terrain.read_surface(e) for k, e in terrain.terrain_view(proj, states.BASE).items()}
    expected = terrain.pad_tiles(before, poly, 6.0, 3.0)
    el = pads.add_pad(proj, poly, 6.0, 3.0)
    assert grading.kind_of(el) == grading.AREA and grading.tag_of(el) == "A1"
    refresh(proj)
    view = terrain.terrain_view(proj, states.BASE)
    for key, tin in expected.items():
        assert np.allclose(terrain.read_surface(view[key]).points[:, 2], tin.points[:, 2], atol=2e-3), key
    assert pads.pad_params(el)["slope"] == 3.0


def test_an_area_slopes_toward_a_direction(proj):
    from ridge_core import panel

    field = next(f for f in panel.FIELDS[grading.AREA] if f.key == "Direction")
    assert (field.min, field.max) == (-360, 360)
    el = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0, Slope=2.0, Direction=180.0)
    refresh(proj)
    north, south, centre = z_at(proj, [(0, 15), (0, -15), (0, 0)])
    assert centre == pytest.approx(6.0, abs=0.01)
    assert north - south == pytest.approx(0.02 * 30, abs=0.02)  # falls toward the south
    grading.edit(proj, el, Direction=90.0)  # now toward the east
    refresh(proj)
    west, east = z_at(proj, [(-15, 0), (15, 0)])
    assert west - east == pytest.approx(0.6, abs=0.02)
    grading.edit(proj, el, Direction=-90.0)  # negative degrees: counter-clockwise from north (toward the west)
    refresh(proj)
    west, east = z_at(proj, [(-15, 0), (15, 0)])
    assert east - west == pytest.approx(0.6, abs=0.02)


def test_an_areas_elevation_at_a_vertex_an_edge_or_two_vertices(proj):
    """0.59.0 (Fen 261213: the pickleball court, "the path downhill at 1044.5 ... the 2% slope to go up from that edge"):
    an Area's Elevation at its center (as before), at a vertex, along an edge (level, the slope square to it, rising or
    falling away into the Area), or through two vertices each at its own elevation."""
    from ridge_core import kinds

    # drawn clockwise from the south-west corner: V1 (-20,-20), V2 (-20,20), V3 (20,20), V4 (20,-20)
    ring = [(-20, -20), (-20, 20), (20, 20), (20, -20), (-20, -20)]
    el = grading.add_area(proj, shapely.Polygon(ring), 6.0, Slope=2.0, AreaAnchor="edge", AnchorVertex=4)
    refresh(proj)  # V4 to V1 is the south edge: level at 6.0, 2 % up to the north
    sw, se, mid, north = z_at(proj, [(-15, -19.9), (15, -19.9), (0, 0), (0, 19.9)])
    assert sw == pytest.approx(6.0, abs=0.02) and se == pytest.approx(6.0, abs=0.02)
    assert mid == pytest.approx(6.0 + 0.02 * 20, abs=0.02) and north == pytest.approx(6.0 + 0.02 * 39.9, abs=0.02)
    el = grading.edit(proj, el, AnchorRises="falls")
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(6.0 - 0.4, abs=0.02)
    # drawn the other way round, the same edge (V1 to V2 now): rising into the Area all the same
    el = grading.edit(
        proj, el, coords=np.array([(x, y, 0.0) for x, y in ring[::-1]]), AnchorVertex=1, AnchorRises="rises"
    )
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(6.4, abs=0.02)
    # at a vertex, falling toward the east: V1 (now the south-west corner) at 6.0
    el = grading.edit(proj, el, AreaAnchor="vertex", AnchorVertex=1, Direction=90.0)
    refresh(proj)
    sw, ne = z_at(proj, [(-19.9, -19.9), (19.9, 19.9)])
    assert sw == pytest.approx(6.0, abs=0.02) and ne == pytest.approx(6.0 - 0.02 * 39.8, abs=0.02)
    # through two vertices: V1 at 6.0, V3 (the north-east corner) at 7.0; level square to the line between them
    el = grading.edit(proj, el, AreaAnchor="points", AnchorVertex=1, AnchorVertex2=3, Elevation2=7.0)
    refresh(proj)
    sw, ne, nw, se = z_at(proj, [(-19.9, -19.9), (19.9, 19.9), (-19.9, 19.9), (19.9, -19.9)])
    assert sw == pytest.approx(6.0, abs=0.02) and ne == pytest.approx(7.0, abs=0.02)
    assert nw == pytest.approx(6.5, abs=0.02) and se == pytest.approx(6.5, abs=0.02)
    # a vertex the Area hasn't: said (0.60.1: and graded from its center meanwhile, never a failure)
    assert "V9" in grading.anchor_problem(dict(grading.params(el), AnchorVertex=9))
    # options: the elevations true, the fields only those that apply
    v = type("V", (), {"fields": [], "lines": [], "buttons": [], "sublist": None})()
    kinds.REGISTRY.operation(el).options(proj, el, states.BASE, v)
    from ridge_core import panel

    vals = {f.key: val for f, val in v.fields}
    shown = {f.key for f, _ in v.fields if panel.depends_met(f, vals)}
    assert vals["Elevation2"] == pytest.approx(7.0 + proj.origin[2])
    assert {"AnchorVertex", "AnchorVertex2", "Elevation2"} <= shown and not {"Slope", "Direction"} & shown
    assert v.lines == ["Slope 1.77 %, falling toward 225° from north"]  # (1 ft over 56.6 ft, toward the south-west)


def test_through_two_vertices_one_vertex_twice_is_said_and_never_a_failure(proj):
    """0.60.1 (Fen 261214: "when I turn on through two vertices the surface goes crazy", Vertex 2 and Second vertex 2:
    "The two vertices are one point" then failed the hardscape, the wall, the spots, the rail preview and the
    labels): one vertex twice is said in the Area's options, the Area graded from its center meanwhile and
    everything else still read; choosing the first vertex where the second is moves the second on; choosing the
    second where the first is, is refused in words."""
    from ridge_core import kinds

    ring = [(-20, -20), (-20, 20), (20, 20), (20, -20), (-20, -20)]
    el = grading.add_area(proj, shapely.Polygon(ring), 6.0, Slope=0.0)
    el = grading.edit(proj, el, AreaAnchor="points", AnchorVertex=2, AnchorVertex2=2, Elevation2=22.0)
    refresh(proj)  # graded, from its center: level at 6.0
    assert z_at(proj, [(0, 0), (15, 15)]) == pytest.approx([6.0, 6.0], abs=0.02)
    v = type("V", (), {"fields": [], "lines": [], "buttons": [], "sublist": None})()
    op = kinds.REGISTRY.operation(el)
    op.options(proj, el, states.BASE, v)
    assert any(ln.startswith("⚠ The two vertices are one point") for ln in v.lines)
    # the first vertex set where the second is: the second moves to the next vertex
    op.set_option(proj, el, states.BASE, "AnchorVertex2", 3)
    el = proj.model.by_guid(el.GlobalId)
    op.set_option(proj, el, states.BASE, "AnchorVertex", 3)
    prm = grading.params(proj.model.by_guid(el.GlobalId))
    assert (prm["AnchorVertex"], prm["AnchorVertex2"]) == (3, 4) and grading.anchor_problem(prm) == ""
    # the second set where the first is: refused, in words
    with pytest.raises(kinds.OperationError, match="already the first vertex"):
        op.set_option(proj, proj.model.by_guid(el.GlobalId), states.BASE, "AnchorVertex2", 3)


def test_spots_and_break_lines_inside_an_area_relative_to_its_base(proj):
    """0.59.0 (Fen 261213: "TIN inside an Area ... spot elevations and break lines", "relative to the area's height by
    default"): inside an Area, spots and break lines raise or lower its base as a TIN of offsets, 0 at its outline;
    a relative one moves with the Area, one at its own height stays."""
    from ridge_core import areatin

    el = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(6.0, abs=0.01)
    spot = areatin.add_spot(proj, el, (0.0, 0.0, 1.0))  # a foot above the base, in the middle
    refresh(proj)
    mid, half, edge = z_at(proj, [(0, 0), (10, 0), (19.9, 0)])
    assert (
        mid == pytest.approx(7.0, abs=0.02)
        and half == pytest.approx(6.5, abs=0.05)
        and edge == pytest.approx(6.0, abs=0.05)
    )
    # a break line: a swale half a foot down along x = -10 (kept as an edge of the TIN)
    areatin.add_break(proj, el, [(-10.0, -15.0, -0.5), (-10.0, 15.0, -0.5)])
    refresh(proj)
    assert z_at(proj, [(-10, 5)])[0] == pytest.approx(5.5, abs=0.02)
    # the Area raised: the relative inputs go with it
    el = grading.edit(proj, el, Elevation=8.0)
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(9.0, abs=0.02)
    # one at its own height stays there however the Area moves, and is shown at its height
    areatin.set_relative(proj, el, spot, False)
    assert areatin.shown_z(proj, spot, states.BASE)[0, 2] == pytest.approx(9.0, abs=0.01)
    el = grading.edit(proj, el, Elevation=6.0)
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(9.0, abs=0.02)
    # what an app writes back: true heights, kept as offsets (a new one drawn on the plan at 0: on the base)
    from ridge_core import tin

    areatin.set_relative(proj, el, spot, True)
    assert tin.spot_point(spot)[2] == pytest.approx(3.0, abs=0.01)
    assert areatin.stored_z(proj, el, None, [(5.0, 5.0, np.nan)], states.BASE)[0, 2] == pytest.approx(0.0)
    assert areatin.stored_z(proj, el, None, [(5.0, 5.0, -900.0)], states.BASE)[0, 2] == pytest.approx(0.0)
    assert areatin.stored_z(proj, el, None, [(5.0, 5.0, 7.0)], states.BASE)[0, 2] == pytest.approx(1.0)
    # an iteration's copy of the Area keeps its inside
    sid = states.create_state(proj, "Option")
    copy = grading.edit(proj, el, sid, Elevation=10.0)
    assert copy.GlobalId != el.GlobalId and len(areatin.inputs(proj, copy, sid)) == 2
    refresh(proj, sid)
    assert z_at(proj, [(0, 0)], sid)[0] == pytest.approx(13.0, abs=0.02)
    # the Area removed: its inside with it (in Base; the iteration's copy is the iteration's)
    operations.remove(proj, el, states.BASE)
    assert areatin.inputs(proj, el, states.BASE) == []


def test_an_area_with_its_own_heights(proj):
    ring = np.array([[-20, -20, 4.0], [20, -20, 4.0], [20, 20, 8.0], [-20, 20, 8.0]])
    grading.add_area(proj, ring, ZMode="keep")
    refresh(proj)
    # (the DEM's points are at odd coordinates: these sit on them)
    assert z_at(proj, [(1, -15)])[0] == pytest.approx(4.5, abs=0.01)
    assert z_at(proj, [(1, 1)])[0] == pytest.approx(6.1, abs=0.01)


def test_a_bench_and_separate_cut_and_fill_slopes(proj):
    """An Area's profile base is a bench outside its edge, then cut at 1:2 and fill at 1:4."""
    prof = profiles.Profile("Bench", base_width=8.0, cut_run=2.0, fill_run=4.0)
    grading.add_area(proj, shapely.box(-10, -10, 10, 10), 3.0, profile=prof)
    refresh(proj)
    assert z_at(proj, [(13, 1)])[0] == pytest.approx(3.0, abs=0.01)  # on the 4 ft bench
    ground = z_at(proj, [(31, 1)], sid="base-existing")[0]
    z = z_at(proj, [(31, 1)])[0]
    d = 31 - 14
    assert z == pytest.approx(max(ground, 3.0 - d / 4) if ground < 3.0 else min(ground, 3.0 + d / 2), abs=0.02)


# ---------- Linears


def test_a_linear_runs_its_profile_along_the_line(proj):
    prof = profiles.Profile("Path", base_width=6.0, cut_run=2.0, fill_run=3.0)
    line = np.array([[-60, -31, 2.0], [60, -31, 2.0]])
    el = grading.add_linear(proj, line, profile=prof)
    assert grading.tag_of(el) == "L1" and operations.kind(el) == "Linear"
    refresh(proj)
    assert z_at(proj, [(1, -31), (1, -29)]) == pytest.approx([2.0, 2.0], abs=0.01)
    ground = z_at(proj, [(1, -21)], sid="base-existing")[0]
    z = z_at(proj, [(1, -21)])[0]
    d = 10 - 3
    want = min(ground, 2.0 + d / 2) if ground > 2.0 else max(ground, 2.0 - d / 3)
    assert z == pytest.approx(want, abs=0.02)


def test_an_alignment_drawn_along_the_left_or_right_edge_of_its_base(proj):
    """0.43 (Fen 261209: "alignment as left/right edge"): the drawn line is that edge of the base, the base to the
    other side of it; its heights are the line's; a bend keeps the base's width (mitred)."""
    from ridge_core import armature

    prof = profiles.Profile("Path", base_width=6.0, cut_run=2.0, fill_run=3.0)
    line = np.array([[-60, -31, 2.0], [0, -31, 2.0], [40, -11, 2.0]])
    el = grading.add_linear(proj, line, profile=prof, BaseLine="left")
    d = grading.Design(proj, el, lambda xy: np.zeros(len(xy)))
    assert d.base_line == "left"
    ls = shapely.LineString(line[:, :2])
    centre = shapely.LineString(d.arm.points[:, :2])
    for f in (0.1, 0.3, 0.8, 0.95):  # half the base across, all along (a little more at the bend's mitre)
        assert ls.distance(centre.interpolate(f, normalized=True)) == pytest.approx(3.0, abs=1e-6)
    assert d.arm.points[0, :2] == pytest.approx([-60, -34])  # (to the right, walking from the start)
    assert d.region.distance(shapely.Point(-30, -33)) < 1e-6  # (the base: right of the line)
    assert d.region.distance(shapely.Point(-30, -29)) > 1.5  # (nothing left of it)
    assert d.region.distance(shapely.Point(-30, -31.01)) < 1e-6  # (the drawn line is its edge)
    refresh(proj)
    assert z_at(proj, [(-30, -32), (-30, -36)]) == pytest.approx([2.0, 2.0], abs=0.01)
    grading.edit(proj, el, BaseLine="right")
    d = grading.Design(proj, el, lambda xy: np.zeros(len(xy)))
    assert d.arm.points[0, :2] == pytest.approx([-60, -28])
    grading.edit(proj, el, BaseLine="centre")
    d = grading.Design(proj, el, lambda xy: np.zeros(len(xy)))
    assert d.arm.points[0, :2] == pytest.approx([-60, -31])
    # the move keeps every point and its height; a corner is mitred
    bent = armature.side_shift(np.array([[0, 0, 1.0], [10, 0, 2.0], [10, 10, 3.0]]), 1.0)
    assert bent == pytest.approx(np.array([[0, 1, 1.0], [9, 1, 2.0], [9, 10, 3.0]]))


def test_fixed_width_sides_stop(proj):
    prof = profiles.Profile("Path", base_width=4.0, cut_run=2.0, fill_run=2.0)
    line = np.array([[-60, 1, -5.0], [60, 1, -5.0]])  # well below the hill: deep cut
    grading.add_linear(proj, line, profile=prof, Sides="fixed", SideWidth=5.0)
    refresh(proj)
    inside, beyond = z_at(proj, [(1, 6.0), (1, 9.0)])
    ground_beyond = z_at(proj, [(1, 9.0)], sid="base-existing")[0]
    assert inside == pytest.approx(-5.0 + 3.0 / 2, abs=0.02)  # base edge at 3 off the line: 3 into the side
    assert beyond == pytest.approx(ground_beyond, abs=1e-3)  # beyond the side: untouched


def test_project_to_terrain_drapes_only_the_control_points_plus_an_offset(proj):
    """RDG request (0.8.7): only the control points take the terrain's height (so the points you
    keep set the grades), plus a vertical offset; the stored heights stay for Keep Z."""
    line = np.array([[-59, 31, 123.0], [1, 31, 123.0], [41, 31, 123.0]])
    el = grading.add_linear(proj, line, ZMode="project", Offset=0.5, profile=profiles.Profile("Trail", 2.0, 2.0, 2.0))
    ground = z_at(proj, [(-59, 31), (1, 31), (41, 31), (21, 31)], sid="base-existing")
    refresh(proj)
    graded = z_at(proj, [(1, 31), (41, 31), (21, 31)])
    assert graded[:2] == pytest.approx(ground[1:3] + 0.5, abs=0.05)
    assert graded[2] == pytest.approx((ground[1] + ground[2]) / 2 + 0.5, abs=0.05)  # straight between points
    assert abs(graded[2] - (ground[3] + 0.5)) > 0.05  # not following the ground between them
    shown = grading.display_points(proj, [el], states.BASE)[el.GlobalId]
    assert shown[:, 2] == pytest.approx(ground[:3] + 0.5, abs=0.05)  # drawn where it grades
    assert grading.params(el)["points"][:, 2] == pytest.approx([123.0] * 3)  # stored heights kept
    moved = grading.stored_heights(el, [(-59, 31), (1, 35), (41, 31)], closed=False, given=[1, 2, 3])
    assert moved[:, 2] == pytest.approx([123.0] * 3)  # an edit in Project mode never stores terrain heights


def test_default_profiles(proj):
    """RDG request (0.8.7): an Alignment starts with a 6' base and 1:3 sides, an Area with 1:3 sides."""
    lin = grading.add_linear(proj, np.array([[0, 0, 0.0], [10, 0, 0.0]]))
    area = grading.add_area(proj, shapely.box(-5, -5, 5, 5), 1.0)
    assert profiles.get(proj, grading.params(lin)["Profile"]) == profiles.Profile("Base 6', 1:3", 6.0, 3.0, 3.0)
    assert profiles.get(proj, grading.params(area)["Profile"]) == profiles.Profile("Daylight 1:3", 0.0, 3.0, 3.0)


# ---------- iterations, ids, upgrades


def test_editing_in_an_iteration_never_changes_base(proj):
    el = grading.add_area(proj, shapely.box(-20, -20, 20, 20), 6.0)
    refresh(proj)
    sid = states.create_state(proj, "Iteration 1")
    copy = grading.edit(proj, el, sid, Elevation=2.0)
    assert copy is not el and grading.params(el)["Elevation"] == 6.0
    assert grading.tag_of(copy) == grading.tag_of(el) == "A1"  # the same Area, changed in the iteration
    refresh(proj)
    assert z_at(proj, [(0, 0)])[0] == pytest.approx(6.0, abs=0.01)
    assert z_at(proj, [(0, 0)], sid=sid)[0] == pytest.approx(2.0, abs=0.01)


def test_ids_are_short_and_unique_per_kind(proj):
    from ridge_core import tin

    a1 = grading.add_area(proj, shapely.box(-5, -5, 5, 5), 1.0)
    a2 = grading.add_area(proj, shapely.box(10, 10, 20, 20), 1.0)
    l1 = grading.add_linear(proj, np.array([[0, 0, 0.0], [10, 0, 0.0]]))
    t1 = tin.add_operation(proj, "Survey")
    assert [grading.tag_of(e) for e in (a1, a2, l1, t1)] == ["A1", "A2", "L1", "T1"]


def test_pads_in_older_files_become_areas(proj, tmp_path):
    """Format 2 files kept pads in Ridge_Pad: opening one makes them Areas with the same results."""
    import ifcopenshell.api

    m = proj.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name="Old pad")
    el.PredefinedType, el.ObjectType = "USERDEFINED", "Ridge pad"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=proj.site)
    ring = [[-20.0, -20.0], [20.0, -20.0], [20.0, 20.0], [-20.0, 20.0]]
    curve = m.createIfcIndexedPolyCurve(
        m.createIfcCartesianPointList2D(ring), [m.createIfcLineIndex([1, 2, 3, 4, 1])]
    )
    rep = m.createIfcShapeRepresentation(proj.context("FootPrint"), "FootPrint", "GeometricCurveSet",
                                         [m.createIfcGeometricCurveSet([curve])])  # fmt: skip
    el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])
    pset = ifcopenshell.api.run("pset.add_pset", m, product=el, name="Ridge_Pad")
    ifcopenshell.api.run(
        "pset.edit_pset", m, pset=pset, properties={"RidgeKind": "Pad", "Elevation": 6.0, "Slope": 2.0}
    )
    proj.set_pset(proj.ifc_project, "Ridge_Project", {"FormatVersion": 2})
    path = proj.save(tmp_path / "old.ifc")
    q = RidgeProject.open(path)
    [area] = pads.pads(q)
    assert area.GlobalId == el.GlobalId and grading.tag_of(area) == "A1"
    assert not ifcopenshell.util.element.get_pset(area, "Ridge_Pad")
    assert pads.pad_params(area) == {"polygon": pads.pad_params(area)["polygon"], "elevation": 6.0, "slope": 2.0}
    assert profiles.get(q, "Daylight 1:2") == profiles.Profile("Daylight 1:2", 0.0, 2.0, 2.0)
    refresh(q)
    assert z_at(q, [(0, 0)])[0] == pytest.approx(6.0, abs=0.01)


# ---------- the profile dialog (both apps: HostSession.profile_of / save_profile)


def _session(p, sid=states.BASE):
    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def show(self):
            pass

        def has_pending_edits(self):
            return False

    s = S()
    s.project, s.sid = p, sid
    s.rails.set_rail_preview("precise")  # (the tests were written with these on: 0.70.0 starts them off)
    s.rails.set_grading_limit(True)
    return s


def test_editing_a_shared_profile_changes_every_user_and_a_new_one_only_this(proj):
    sq = shapely.box(100, 100, 130, 130)
    a1 = grading.add_area(proj, sq, 1040.0 - proj.origin[2])
    a2 = grading.add_area(proj, shapely.box(200, 200, 230, 230), 1040.0 - proj.origin[2])
    s = _session(proj)
    v = s.alignments.profile_of(a1.GlobalId)
    assert v["name"] == "Daylight 1:3" and v["cut_run"] == 3 and v["users"] == 2
    # edit (and rename): both Areas follow
    s.alignments.save_profile(a1.GlobalId, dict(v, name="Swale bank", cut_run=4.0), new=False)
    for el in (a1, a2):
        assert grading.params(el)["Profile"] == "Swale bank"
    assert profiles.get(proj, "Swale bank").cut_run == 4.0 and profiles.get(proj, "Daylight 1:3") is None
    # a new profile goes to this Area only
    s.alignments.save_profile(a1.GlobalId, dict(v, name="Steep", cut_run=1.5, fill_run=2.0), new=True)
    assert grading.params(a1)["Profile"] == "Steep" and grading.params(a2)["Profile"] == "Swale bank"
    with pytest.raises(ValueError):  # names are unique
        s.alignments.save_profile(a1.GlobalId, dict(v, name="Swale bank"), new=True)
    with pytest.raises(ValueError):
        s.alignments.save_profile(a1.GlobalId, dict(v, name="Flat", cut_run=0.0), new=True)


def test_editing_a_profile_in_an_iteration_never_changes_base(proj):
    a = grading.add_area(proj, shapely.box(100, 100, 130, 130), 1040.0 - proj.origin[2])
    it = states.create_state(proj, "Try steeper", states.BASE)
    s = _session(proj, it)
    v = s.alignments.profile_of(a.GlobalId)
    now = s.alignments.save_profile(a.GlobalId, dict(v, cut_run=1.5), new=False)
    assert profiles.get(proj, "Daylight 1:3").cut_run == 3.0  # Base's profile unchanged
    assert grading.params(a)["Profile"] == "Daylight 1:3"
    copy = proj.model.by_guid(now)
    assert copy != a and profiles.get(proj, grading.params(copy)["Profile"]).cut_run == 1.5


def test_a_line_redrawn_in_plan_keeps_its_heights():
    old = np.array([[0, 0, 10], [10, 0, 20]], float)
    new = armature.carry_heights([[0, 0], [5, 1], [10, 0], [12, 0]], old, closed=False)
    assert np.allclose(new[:, 2], [10, 15, 20, 20])
    typed = armature.carry_heights([[0, 0], [5, 0]], old, closed=False, given=[0.0, 99.0])
    assert np.allclose(typed[:, 2], [10, 99])  # a height the person typed wins; 0 is QGIS's "none"


def test_a_slope_that_runs_further_than_expected_does_not_stop_dead_at_a_tiles_edge():
    """Fen 261207/08: "upright comb pieces on the terrain". On Site B the graded ground stood 9 to 13 ft
    off the ground beside it along a tile's edge (y = 300): a cut slope chasing a hillside nearly as steep as
    itself runs much further than Ridge reckoned (the reach, from the ground within 30 ft), and only the
    tiles within that reach were regraded: all of each, so the slope carried to the last one's edge and
    stopped there, a wall. The tiles beside a regraded tile whose change reaches the shared edge are now
    regraded too, on outward until the slope has met the ground."""
    from ridge_core import profiles, regrade

    rows, cols, cell = 200, 200, 2.0
    x0, y0 = ORIGIN[0] - cols * cell / 2, ORIGIN[1] + rows * cell / 2
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    y = (rows / 2 - ii) * cell
    # flat at 300 south of y = 20, then a hillside rising 0.45 ft a foot (a 1:2 cut gains only 0.05 on it)
    z = 300.0 + np.clip(y - 20.0, 0.0, None) * 0.45 + 0.0 * jj
    z = np.where(y > 160.0, 300.0 + 140.0 * 0.45, z)  # (a shelf above: the slope meets it)
    p = RidgeProject.create("Steep", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, (x0, cell, 0.0, y0, 0.0, -cell), p, TILE).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    line = np.array([[-80.0, 10.0, -8.0], [80.0, 10.0, -8.0]])  # 8 ft below the flat, beside the hill's foot
    el = grading.add_linear(p, line, profile=profiles.Profile("Bench", 6.0, 2.0, 2.0))
    regrade.regrade(p)
    before = GradeSampler(p, states.BASE)
    fin = terrain.terrain_view(p, states.BASE, "FINISHED")
    exi = terrain.terrain_view(p, states.BASE, "EXISTING")
    worst = 0.0
    same = {k for k in fin if k in exi and fin[k].GlobalId == exi[k].GlobalId}
    assert same and len(same) < len(fin)
    for key, f in fin.items():
        if key in same:
            continue
        t, e = terrain.read_surface(f), terrain.read_surface(exi[key])
        pts = t.points
        lo, hi = pts[:, :2].min(axis=0), pts[:, :2].max(axis=0)
        edge = (np.abs(pts[:, :2] - lo) < 1e-6).any(axis=1) | (np.abs(pts[:, :2] - hi) < 1e-6).any(axis=1)
        for q in pts[edge]:
            # the tile across this edge: where it was not regraded, the ground must already be met here
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (key[0] + dx, key[1] + dy)
                if nb in same:
                    eb = terrain.read_surface(exi[nb]).points
                    near = eb[np.hypot(*(eb[:, :2] - q[:2]).T) < 1e-6]
                    if len(near):
                        worst = max(worst, abs(float(near[0, 2] - q[2])))
        del e
    assert worst < 0.3, f"the graded ground stands {worst:.1f} ft off the ground beside it at a tile's edge"
    del before, el


def test_the_sharp_mesh_follows_the_slopes_where_a_linears_legs_meet(proj):  # noqa: F811
    """Fen 261207: "finer triangles inside an Alignment's loop". The Sharp mesh keeps only the rails inside a
    design's footprint, so between two legs of a switchback, where the slope down from one meets the slope
    up from the other in a valley or along a ridge that is no rail, long triangles spanned straight across
    and the ground drawn was feet off the design. Where the mesh is off the design by more than a tenth of
    a foot at one of the tile's own points, that point is kept: smaller triangles there, nowhere else."""
    from ridge_core import profiles, regrade
    from ridge_core.sampling import TinSampler

    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    # a switchback: two legs 24 ft apart, the upper 6 ft above the lower, joined at the east end
    line = np.array([[-70.0, -12.0, g - 4.0], [40.0, -12.0, g - 4.0], [52.0, 0.0, g - 1.0],
                     [40.0, 12.0, g + 2.0], [-70.0, 12.0, g + 2.0]])  # fmt: skip
    el = grading.add_linear(p, line, profile=profiles.Profile("Path", 6.0, 2.0, 2.0))
    before = GradeSampler(p, states.BASE)
    design = grading.Design(p, el, before.sample)
    regrade.regrade(p)
    fin = terrain.terrain_view(p, states.BASE, "FINISHED")
    xs, ys = np.meshgrid(np.arange(-60.0, 40.0, 1.0), np.arange(-9.0, 9.5, 0.5))
    q = np.column_stack([xs.ravel(), ys.ravel()])  # between the legs
    want = design.grade(q, before.sample(q))
    got = np.full(len(q), np.nan)
    for el_t in fin.values():
        t = terrain.read_surface(el_t)
        z = TinSampler(t).sample(q)
        got = np.where(np.isfinite(z), z, got)
    # the design itself has no wall along the line midway between the legs (it stood 2.9 ft there: the fill
    # coming down from the upper leg stopped where the lower leg became the nearer)
    grid = want.reshape(xs.shape)[:, xs[0] < 25.0]  # (the two legs, clear of the bend that joins them)
    step = np.abs(np.diff(grid, axis=0))  # (rows are half a foot apart: a 1:2 slope steps a quarter)
    assert step.max() < 0.6, f"the design steps {step.max():.2f} ft between the legs"
    off = np.abs(got - want)
    worst = q[np.argsort(-np.nan_to_num(off))[:6]].tolist()
    # (the tile's own points are 2 ft apart: a crease between two of them is up to half a foot off)
    assert np.isfinite(off).all() and off.max() < 0.6, f"the mesh is {off.max():.2f} ft off the design at {worst}"
    assert np.percentile(off, 95) < 0.2


def test_sampling_far_more_tiles_than_the_terrain_has_is_quick(proj):
    """0.42 (Fen 261209: "the Blender open of the IFC attached is super long"): a linked CAD drawing far wider
    than the terrain was draped line by line, and each call looked through every point once for every tile
    square its points fell in (thousands, nearly all off the terrain): 44 of the 75 seconds of his open. The
    points are now put in their squares in one go; the heights are the same."""
    import time

    rng = np.random.default_rng(7)
    near = rng.uniform(-140, 140, (20000, 2))  # on and round the terrain
    far = rng.uniform(-60000, 60000, (180000, 2))  # a drawing's extent: some 5000 squares, none with terrain
    xy = np.vstack([near, far])[rng.permutation(200000)]
    g = GradeSampler(proj)
    g.sample(xy[:10])  # (the tiles read once: not what is timed)
    t = time.perf_counter()
    z = g.sample(xy)
    took = time.perf_counter() - t
    inside = np.isfinite(z)
    assert inside.sum() > 1000 and not np.isfinite(z[np.abs(xy).max(axis=1) > 1000]).any()
    one_by_one = np.concatenate([g.sample(xy[i : i + 50]) for i in range(0, 3000, 50)])  # the same heights
    assert np.array_equal(z[:3000], one_by_one, equal_nan=True)
    assert took < 3.0, f"{took:.1f} s for 200,000 points (it took over 20 s)"


def test_an_areas_inside_is_the_terrain_everywhere_not_only_at_its_spots(proj):
    """0.67.0 (Fen 261215, the pickleball court: "contours cutting straight through ... a lot of noise"; the court's
    ground was up to 0.8 ft off its design beside its break line): the terrain inside an Area with a spot and a
    break line is the Area's design everywhere, its inside's own triangles kept in the graded mesh."""
    from ridge_core import areatin
    from ridge_core.sampling import GradeSampler

    el = grading.add_area(proj, shapely.box(-30, -20, 30, 20), 6.0, Slope=2.0, Direction=90.0)
    areatin.add_spot(proj, el, (5.0, 3.0, 1.5))
    areatin.add_break(proj, el, [(-20.0, -12.0, 0.0), (-8.0, 14.0, 0.0)])
    refresh(proj)
    g = GradeSampler(proj, states.BASE)
    design = grading.Design(proj, grading.current_in(proj, el, states.BASE), g.sample)
    q = np.random.default_rng(1).uniform([-27, -17], [27, 17], (400, 2))
    off = np.abs(g.sample(q) - design.base_z(q))
    assert float(off.max()) < 0.02, float(off.max())
