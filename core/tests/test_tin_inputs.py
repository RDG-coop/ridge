"""TIN inputs that aren't clean lines (Fen 261203, Site B): point features in a grading layer,
lines on top of each other, the same line twice, and the breaks' elevation column."""

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import states, tin
from ridge_core.project import RidgeProject


@pytest.fixture
def proj():
    return RidgeProject.create("Inputs", EPSG, *ORIGIN, tile_size=50.0)


def test_a_point_from_a_grading_layer_becomes_a_spot_not_a_one_point_break(proj):
    """Site B: "First Grading" had a point feature (225) and "Garage Grading" seven. They came in
    as one-point breaks, and the TIN's Breaks layer then stopped loading (GEOSException: point array
    must contain 0 or >1 elements)."""
    p = proj
    op = tin.add_operation(p, "First Grading", sid=states.BASE)
    assert tin.add_line(p, op, [[1.0, 2.0, 940.0]])[0] == "spot"
    assert tin.add_line(p, op, [[1.0, 2.0, 940.0], [1.0, 2.0, 940.0]])[0] == "spot"  # the same place twice
    role, el = tin.add_line(p, op, [[0.0, 0.0, 940.0], [0.0, 0.0, 940.0], [5.0, 0.0, 940.0]])
    assert role == "break" and len(tin.break_points(el)) == 2
    with pytest.raises(tin.ShortBreak):
        tin.add_break(p, op, [[3.0, 3.0, 940.0]])
    with pytest.raises(tin.ShortBreak):
        tin.set_break(p, el, [[3.0, 3.0, 940.0]])
    assert sorted(tin.role(e) for e in tin.input_elements(p, op)) == ["break", "spot", "spot"]


def test_a_one_point_break_already_in_a_file_is_used_as_a_spot(proj):
    p = proj
    op = tin.add_operation(p, "Old", sid=states.BASE)
    el = tin.add_break(p, op, [[0.0, 0.0, 10.0], [4.0, 0.0, 10.0]])
    tin._set_rep(p, el, [tin._polyline_rep(p, np.array([[2.0, 2.0, 12.0]]))])  # as 0.21 could write it
    got = tin.gather(p, op, states.BASE)
    assert got["breaks"] == []
    assert got["spots"].tolist() == [[2.0, 2.0, 12.0]]


def test_elevation_column_shows_a_level_lines_height_or_varies():
    assert tin.line_elevation([[0, 0, 940.0], [5, 0, 940.0]]) == 940.0
    assert tin.line_elevation([[0, 0, 940.0], [5, 0, 941.0]]) == tin.VARIES
    assert tin.typed_elevation("942.5") == 942.5
    assert tin.typed_elevation(tin.VARIES) is None
    assert tin.typed_elevation("") is None and tin.typed_elevation(None) is None
    with pytest.raises(tin.TinError):
        tin.typed_elevation("high")


def _slope(z0=100.0):
    """Contours across a slope falling to the south (y): 1 ft every 5 ft."""
    return [np.array([[x, y, z0 + y / 5.0] for x in np.linspace(-40, 40, 9)]) for y in (-30, -20, -10, 10, 20, 30)]


def test_a_wall_drawn_on_top_of_itself_is_moved_downhill_and_noted():
    """Fen 261203: "If lines/points are located directly over one another ... offset them a tiny bit
    out towards the next lower contour so that it would run properly? And just note that it did that"."""
    wall_top = np.array([[x, 0.0, 104.0] for x in np.linspace(-40, 40, 9)])
    wall_bottom = wall_top - [0, 0, 4.0]
    inputs = {
        "breaks": [*_slope(), wall_top, wall_bottom],
        "spots": np.zeros((0, 3)),
        "boundary": shapely.box(-35, -35, 35, 35),
    }
    rep = {}
    prm = dict(tin.DEFAULTS, flat_triangles=False, flat_edges=False)
    pts, tris, _ = tin.build_surface(inputs, lambda xy: np.full(len(xy), 100.0), 5.0, prm, rep)
    assert rep["nudged"] > 0
    assert any(pr["kind"].startswith("On top of a higher line") for pr in rep["problems"])
    assert not any("averaged" in pr["kind"] for pr in rep["problems"])  # nothing was averaged
    # the bottom moved south (downhill), the top stayed: both heights are in the TIN
    near = pts[np.hypot(pts[:, 0] - 0.0, pts[:, 1]) < 0.2]
    assert near[:, 2].max() == pytest.approx(104.0)
    assert near[:, 2].min() == pytest.approx(100.0)
    bottom = near[np.isclose(near[:, 2], 100.0)]
    assert (bottom[:, 1] < 0).all() and np.abs(bottom[:, 1]).max() == pytest.approx(0.05, abs=1e-6)


def test_a_spot_under_a_higher_spot_is_moved_and_the_same_line_twice_is_left_out():
    line = _slope()[0]
    spots = np.array([[0.0, 0.0, 101.0], [0.0, 0.0, 99.0]])
    inputs = {
        "breaks": [*_slope(), line.copy(), line[::-1].copy()],
        "spots": spots,
        "boundary": shapely.box(-35, -35, 35, 35),
    }
    rep = {}
    tin.build_surface(inputs, lambda xy: np.full(len(xy), 100.0), 5.0, dict(tin.DEFAULTS), rep)
    assert rep["duplicates"] == 2
    assert rep["nudged"] == 1
    kinds = [pr["kind"] for pr in rep["problems"]]
    assert kinds.count("The same line twice: one left out") == 2


def test_a_side_slope_stops_at_its_first_daylight():
    """GitHub #5 (baswein, 261123): "if the grading reaches daylight and then resumes after that
    point the daylight line and the grading are different". Civil 3D stops a slope where it first
    meets the ground going out; so does Ridge's grading now, as its daylight line always did."""
    from ridge_core import grading

    d = grading.Design.__new__(grading.Design)
    d.sides, d.side_width = "daylight", 0.0
    d.runs_at = lambda xy: (np.full(len(xy), 3.0), np.full(len(xy), 3.0))

    def ground(xy):  # a bump 3 ft out, then a ditch far below the slope at 10 ft
        x = np.asarray(xy)[:, 0]
        return np.where(x < 2, 8.0, np.where(x < 6, 11.0, 0.0))

    d._ground = ground
    pts = np.array([[1.0, 0.0], [4.0, 0.0], [10.0, 0.0]])
    edge = np.zeros((3, 2))
    z = d._side(pts[:, 0], edge, np.full(3, 10.0), ground(pts), pts)
    assert z[0] == pytest.approx(10 - 1 / 3)  # filling down from the edge
    assert z[1] == pytest.approx(11.0)  # the bump: daylight
    assert z[2] == pytest.approx(0.0)  # beyond it the ground, not the slope "resuming" (it was 6.67)


def test_breaks_already_stored_at_elevation_zero_are_healed_when_the_tin_is_built(proj):
    """Fen 261208: a tower of terrain down to the XY plane, and "a plane that wraps far over the side". His
    "First Grading" file has stray vertices at elevation 0 (unset in CAD), brought in as heights before 0.38
    read them as missing. A break's vertex stored at exactly 0 on a site hundreds of feet up is no height:
    filled from its neighbours along the line when the TIN is built; a line wholly at 0 is left out."""
    p = proj
    z0 = -float(p.origin[2])  # elevation 0, as stored (heights are kept from the project's own origin)
    assert abs(z0) > 100.0
    op = tin.add_operation(p, "First Grading", sid=states.BASE)
    tin.add_break(p, op, [[0.0, 0.0, 4.0], [10.0, 0.0, z0], [20.0, 0.0, 8.0]])
    tin.add_break(p, op, [[0.0, 10.0, z0], [20.0, 10.0, z0]])
    tin.add_spot(p, op, [5.0, 5.0, z0])
    tin.add_spot(p, op, [15.0, 5.0, 6.0])
    got = tin.gather(p, op, states.BASE)
    assert len(got["breaks"]) == 1
    assert got["breaks"][0][:, 2] == pytest.approx([4.0, 6.0, 8.0])
    assert got["spots"][:, 2] == pytest.approx([6.0])
    assert got["healed"] == 4  # (one in the first line, two in the second, one spot: said at Refresh)
    # a project saved before 0.38 is regraded at its next Refresh: the TIN's fingerprint says it heals
    from ridge_core import kinds

    assert kinds.operation(op).signature(p, op, states.BASE)[-1] == "heights at elevation 0 taken as missing"
    clean = tin.add_operation(p, "Clean", sid=states.BASE)
    tin.add_break(p, clean, [[0.0, 0.0, 4.0], [10.0, 0.0, 5.0]])
    assert isinstance(kinds.operation(clean).signature(p, clean, states.BASE)[-1], tuple)


def test_a_tin_has_no_inside_list(proj):
    """0.68.0 (its full run: the Inside list asked the picked TIN for its spots and break lines, an Area's, and the
    lists' update stopped there): an operation that isn't an Area has none."""
    from ridge_core.hostsession import HostSession

    op = tin.add_operation(proj, "Survey", sid=states.BASE)
    s = HostSession()
    s.project, s.sid = proj, states.BASE
    assert s.area_inside_items(op.GlobalId) == [] and s.area_inside_options(op.GlobalId, "x") is None
