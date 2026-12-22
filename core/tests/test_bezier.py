"""Bezier Areas, Alignments and walls (0.48, Fen 261211: "in blender Id like to be able to use bezier curves for
the wall curve. Vertically and horizontally"; "Are bezier curves able to be uses for linear alignments and areas?";
"roll bezier into .48"): the handles kept in the IFC (Handles), the line graded along the curve, the heights set by
the points and straight along the curve between them."""

import json

import numpy as np
import pytest
import shapely
from test_grading import proj, z_at  # noqa: F401 (the fixture)

from ridge_core import armature, grading, states, wallop
from ridge_core.refresh import refresh


def _quarter(r=30.0):
    """A quarter circle's handles (the usual 0.5523 of the radius) from (r, 0) to (0, r)."""
    k = 0.5523 * r
    pts = np.array([[r, 0.0, 10.0], [0.0, r, 20.0]])
    handles = (((0.0, 0.0, 0.0), (0.0, k, 0.0)), ((k, 0.0, 0.0), (0.0, 0.0, 0.0)))
    return pts, handles


def test_a_bezier_stretch_is_traced_along_its_curve_with_straight_heights():
    pts, handles = _quarter()
    line = armature.bezier(pts, handles, False)
    assert len(line) == armature.BEZIER_STEPS + 1
    r = np.hypot(line[:, 0], line[:, 1])
    assert np.allclose(r, 30.0, atol=0.1)  # (a quarter circle, near enough)
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line[:, :2], axis=0).T))])
    assert np.allclose(line[:, 2], 10.0 + 10.0 * d / d[-1], atol=1e-6)  # the height straight by distance
    straight = armature.bezier(pts, (None, None), False)
    assert np.allclose(straight, pts)  # (no handles: straight)


def test_an_alignment_with_handles_is_graded_along_its_curve(proj):  # noqa: F811
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    pts, handles = _quarter()
    pts[:, 2] = g
    el = grading.add_linear(p, pts, name="Curve")
    el = grading.edit(p, el, states.BASE, Handles=grading.handles_text(handles))
    prm = grading.params(el)
    assert grading.handles_of(prm) == handles
    d = grading.Design(p, el, lambda xy: np.full(len(xy), g))
    line = d.arm.points
    assert len(line) > 10 and np.allclose(np.hypot(line[:, 0], line[:, 1]), 30.0, atol=0.2)
    # moved (QGIS: no handles of its own): each point keeps its handles
    moved = prm["points"] + (1.0, 0.0, 0.0)
    el = grading.edit(p, el, states.BASE, coords=moved)
    assert grading.handles_of(grading.params(el)) == handles
    # a point added: the old points keep theirs, the new one none
    more = np.vstack([moved[:1], [[25.0, 18.0, g]], moved[1:]])
    el = grading.edit(p, el, states.BASE, coords=more)
    got = grading.handles_of(grading.params(el))
    assert got[0] == handles[0] and got[1] is None and got[2] == handles[1]
    refresh(p)  # (graded without trouble)


def test_handles_that_dont_match_the_points_are_left_out_and_said():
    prm = {"Handles": json.dumps([[0, 0, 0, 1, 1, 0]]), "points": np.zeros((3, 3))}
    assert grading.handles_of(prm) == ()
    assert grading.handles_of({"Handles": "not json", "points": np.zeros((2, 3))}) == ()


def test_a_wall_follows_its_curve(proj):  # noqa: F811
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    pts, handles = _quarter(40.0)
    pts[:, 2] = g
    wall = grading.add_linear(p, pts, name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall", Handles=grading.handles_text(handles))
    line = wallop.line_of(wall)
    assert len(line) > 10 and np.allclose(np.hypot(line[:, 0], line[:, 1]), 40.0, atol=0.3)
    # the wall between a pad inside the curve and one outside it
    inner = shapely.Point(0, 0).buffer(36.0).intersection(shapely.box(0, 0, 50, 50))
    outer = shapely.Point(0, 0).buffer(60.0).difference(shapely.Point(0, 0).buffer(44.0)).intersection(
        shapely.box(0, 0, 70, 70))  # fmt: skip
    grading.add_area(p, np.asarray(inner.exterior.coords)[:-1], g + 4.0, name="Up")
    grading.add_area(p, np.asarray(outer.exterior.coords)[:-1], g - 4.0, name="Down")
    from ridge_core import operations

    operations.move(p, wall, states.BASE, 5)  # (below the two it divides)
    nb = wallop.neighbors(p, wall, states.BASE)
    assert {e.Name for e in nb["left"]} == {"Up"} and {e.Name for e in nb["right"]} == {"Down"}
    refresh(p)
    from ridge_core import retaining

    [w] = retaining.all_walls(p, states.BASE)
    r = np.hypot(w.verts[:, 0], w.verts[:, 1])
    assert np.allclose(r, 40.0, atol=0.6)  # (built along the curve, its thickness either side)
    assert w.length == pytest.approx(np.pi / 2 * 40.0, rel=0.03)


def test_a_bezier_walls_curve_sets_its_top(proj):  # noqa: F811
    """Fen 261211: "dont want the bezier curves to affect the heights anywhere but retaining walls, which I would
    like the bezier to affect the verticals by default": the wall's top follows its curve, handles and all (an
    Alignment's heights stay straight between its points)."""
    from test_wallop import _height_at, _long_pads_and_a_wall

    from ridge_core import retaining

    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    pts = grading.params(wall)["points"].copy()
    pts[:, 2] = g + 2.0  # (the curve's points at 2 ft over the ground's middle)
    lift = ((0.0, 0.0, 0.0), (0.0, 10.0, 6.0))  # (a handle up: the top bows up between its ends)
    back = ((0.0, -10.0, 6.0), (0.0, 0.0, 0.0))
    # (its ends square: 0.55, an end's slopes of 0; until then a taper length of 0)
    wall = grading.edit(p, wall, states.BASE, coords=pts, Handles=grading.handles_text((lift, back)),
                        WallStartSlopeBehind=0.0, WallStartSlopeFront=0.0, WallEndSlopeBehind=0.0,
                        WallEndSlopeFront=0.0)  # fmt: skip
    top = wallop.curve_top(p, wall, [0.0, 20.0, 40.0])
    assert top[0] == pytest.approx(g + 2.0) and top[2] == pytest.approx(g + 2.0) and top[1] > g + 5.0
    refresh(p)
    [w] = retaining.all_walls(p, states.BASE)
    v = w.verts
    mid = v[np.abs(v[:, 1]) < 0.6]
    assert mid[:, 2].max() == pytest.approx(top[1], abs=0.3)  # its top on the curve at the middle
    assert _height_at(w, 0.0, p) > 0
    # an Alignment's heights stay straight between its points, whatever its handles
    line = armature.bezier(pts, (lift, back), False)
    assert line[:, 2].max() == pytest.approx(g + 2.0)
