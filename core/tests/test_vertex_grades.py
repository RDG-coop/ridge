"""An Alignment's vertices, edited one by one (0.33.4, Fen 261207): "a path with fixed percentage grade between vertex";
his colleague's Advanced Vertex Editor sets a slope "but ... doesn't change the Z height of all the next vertex".
Under Stations, a Vertices list: each vertex's elevation and the slope from the one before; a slope set moves it
and every vertex after it, the later slopes kept; a straight grade between two vertices; no stations needed."""

import numpy as np
import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import grading, panel, states, vertexgrade

BENT = np.array([[0.0, 0.0, 10.0], [40.0, 0.0, 12.0], [80.0, 30.0, 11.0], [120.0, 30.0, 11.5]])


def _z(p, el):
    return grading.params(el)["points"][:, 2]


def test_each_vertex_listed_with_its_station_elevation_and_slope(proj):  # noqa: F811
    el = grading.add_linear(proj, BENT, ZMode="keep")
    rows = vertexgrade.rows(proj, el, states.BASE)
    assert [r.no for r in rows] == [1, 2, 3, 4]
    assert [r.distance for r in rows] == pytest.approx([0.0, 40.0, 90.0, 130.0])
    assert rows[0].slope_in is None and rows[1].slope_in == pytest.approx(5.0)
    assert rows[2].slope_in == pytest.approx(-2.0) and rows[1].slope_out == pytest.approx(-2.0)
    items = panel.vertex_items(proj, el, states.BASE)
    assert (
        [it.tag for it in items] == ["V1", "V2", "V3", "V4"]
        and "+5.00%" in items[1].prefix
        and items[1].info == "40.00 ft"
    )


def test_a_slope_set_moves_that_vertex_and_every_one_after(proj):  # noqa: F811
    el = grading.add_linear(proj, BENT, ZMode="keep")
    el = vertexgrade.set_value(proj, el, states.BASE, 2, "v_slope", 10.0)
    assert _z(proj, el) == pytest.approx([10.0, 14.0, 13.0, 13.5])  # (all after up 2 ft: their slopes kept)
    el = vertexgrade.set_value(proj, el, states.BASE, 3, "v_elevation", 20.0 + proj.origin[2])
    assert _z(proj, el) == pytest.approx([10.0, 14.0, 20.0, 13.5])  # (an elevation: that vertex alone)


def test_a_straight_grade_between_two_vertices(proj):  # noqa: F811
    el = grading.add_linear(proj, BENT, ZMode="keep")
    el = vertexgrade.even(proj, el, states.BASE, 1, 4)
    z = _z(proj, el)
    assert z[0] == pytest.approx(10.0) and z[3] == pytest.approx(11.5)
    assert z[1] == pytest.approx(10.0 + 1.5 * 40 / 130) and z[2] == pytest.approx(10.0 + 1.5 * 90 / 130)


def test_only_a_line_at_its_own_heights_is_edited_here(proj):  # noqa: F811
    el = grading.add_linear(proj, BENT, ZMode="project")
    with pytest.raises(ValueError, match="Keep Z"):
        vertexgrade.set_value(proj, el, states.BASE, 2, "v_slope", 3.0)
    v = panel.vertex_options(proj, el, "2", states.BASE)
    assert {"v_slope", "v_elevation"} <= v.disabled and any("Keep Z" in line for line in v.lines)


def test_an_iteration_edits_its_own_copy(proj):  # noqa: F811
    el = grading.add_linear(proj, BENT, ZMode="keep")
    it = states.create_state(proj, "Try")
    new = vertexgrade.set_value(proj, el, it, 2, "v_slope", 10.0)
    assert new.GlobalId != el.GlobalId and _z(proj, el)[1] == pytest.approx(12.0)
