"""0.84.0: arcs drawn in QGIS stay arcs (#48; Fen 261217: "In QGIS if I make an arc line, and then it goes into ridge,
its arc becomes a series of hundreds of vertexes ... a system that allows arc in QGIS and then Bezier in Blender").

An arc is kept as a Bezier line's points and handles (`arcs`), the way a line drawn in Blender is; QGIS reads and
writes it as a CompoundCurve (an Area as a CurvePolygon).
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import arcs, armature, grading
from ridge_core.refresh import refresh


def _half_circle(r=10.0, cx=0.0, cy=0.0, z=(5.0, 5.0)):
    """A half circle drawn in QGIS: start, a point on it, end."""
    return np.array([[cx + r, cy, z[0]], [cx, cy + r, (z[0] + z[1]) / 2], [cx - r, cy, z[1]]])


def test_an_arc_is_a_few_points_and_handles_not_hundreds():
    """A half circle of radius 10: its two ends and one point between, its handles following the circle within
    0.03 % of the radius, all along."""
    coords, handles = arcs.from_parts([("arc", _half_circle())])
    assert len(coords) == 3  # (split at its middle: each piece a quarter circle)
    traced = armature.bezier(coords, handles, closed=False)
    r = np.hypot(traced[:, 0], traced[:, 1])
    assert np.abs(r - 10.0).max() < 10.0 * 3e-4


def test_an_arc_reads_back_as_one_arc():
    coords, handles = arcs.from_parts([("line", [[20, 0, 5], [10, 0, 5]]), ("arc", _half_circle())])
    parts = arcs.to_parts(coords, handles)
    assert [k for k, _ in parts] == ["line", "arc"]
    a = parts[1][1]
    assert len(a) == 3  # (one CircularString: start, a point on it, end)
    np.testing.assert_allclose(a[0][:2], [10, 0], atol=1e-6)
    np.testing.assert_allclose(a[-1][:2], [-10, 0], atol=1e-6)
    assert abs(math.hypot(*a[1][:2]) - 10.0) < 1e-6


def test_a_round_area_is_a_whole_circle_and_reads_back():
    """An Area drawn as a circle (two half arcs) round-trips: kept as 4 points with handles, drawn again as arcs that
    end where they start."""
    ring = [
        ("arc", np.array([[10, 0, 0], [0, 10, 0], [-10, 0, 0]])),
        ("arc", np.array([[-10, 0, 0], [0, -10, 0], [10, 0, 0]])),
    ]
    coords, handles = arcs.from_parts(ring, closed=True)
    assert len(coords) == 4 and all(h is not None for h in handles)
    traced = armature.bezier(coords, handles, closed=True)
    assert np.abs(np.hypot(traced[:, 0], traced[:, 1]) - 10).max() < 10 * 3e-4
    wkt = arcs.to_wkt(arcs.to_parts(coords, handles, closed=True), closed=True, z=False)
    assert wkt.startswith("CURVEPOLYGON (COMPOUNDCURVE (CIRCULARSTRING")
    parts, closed = arcs.parts_of_wkt(wkt)
    assert closed
    c2, h2 = arcs.from_parts(parts, closed=True)
    np.testing.assert_allclose(c2[:, :2], coords[:, :2], atol=1e-6)
    for a, b in zip(h2, handles):
        np.testing.assert_allclose(np.ravel(a), np.ravel(b), atol=1e-6)


@pytest.mark.parametrize(
    "wkt,kinds,closed",
    [
        ("LineString Z (0 0 1, 5 0 1, 5 5 2)", ["line"], False),
        ("CircularString (0 0, 5 5, 10 0)", ["arc"], False),
        (
            "CompoundCurve Z ((0 0 1, 5 0 1), CircularString Z (5 0 1, 10 5 1, 15 0 1), (15 0 1, 20 0 1))",
            ["line", "arc", "line"],
            False,
        ),  # fmt: skip
        ("CurvePolygon (CompoundCurve (CircularString (0 0, 5 5, 10 0), (10 0, 0 0)))", ["arc", "line"], True),
        ("Polygon ((0 0, 10 0, 10 10, 0 0))", ["line"], True),
        ("MultiLineString Z ((0 0 1, 1 1 1))", ["line"], False),
        ("CompoundCurveZ ((0 0 1, 5 0 1),CircularStringZ (5 0 1, 10 5 1, 15 0 1))", ["line", "arc"], False),
        (
            "CurvePolygonZ (CompoundCurveZ ((0 0 1, 5 0 1),CircularStringZ (5 0 1, 2 3 1, 0 0 1)))",
            ["line", "arc"],
            True,
        ),
        ("MultiCurveZ (CompoundCurveZ ((0 0 1, 5 0 1)))", ["line"], False),
        ("MultiSurface (CurvePolygon ((0 0, 1 0, 1 1, 0 0)))", ["line"], True),
        ("MultiPolygon (((0 0, 10 0, 10 10, 0 0)))", ["line"], True),
    ],
)
def test_every_line_qgis_gives_is_read(wkt, kinds, closed):
    """(0.84.0: QGIS writes "CompoundCurveZ", no space: an arc drawn there was read as no line at all)"""
    parts, c = arcs.parts_of_wkt(wkt)
    assert [k for k, _ in parts] == kinds and c == closed


def test_a_height_not_given_stays_not_given_inside_an_arc():
    """QGIS's new vertex has no height (read as NaN): the points of an arc between it and the next have none either,
    so the Alignment takes the ground's there, not a height halfway to nothing."""
    coords, _ = arcs.from_parts([("arc", np.array([[10, 0, np.nan], [0, 10, np.nan], [-10, 0, 7.0]]))])
    assert np.isnan(coords[:2, 2]).all() and coords[-1, 2] == 7.0


def test_a_bezier_from_blender_is_drawn_straight_and_kept_through_an_edit_in_qgis():
    """A Bezier that is no arc (drawn in Blender) is shown in QGIS as before, straight between its points, never as
    hundreds of points; moving another point in QGIS keeps its handles. A stretch that was an arc and is drawn
    straight in QGIS now is straight."""
    coords = np.array([[0, 0, 0], [10, 0, 0], [20, 5, 0], [30, 0, 0]], float)
    s_curve = ((-2, -3, 0), (2, 3, 0))  # (an S: no arc)
    handles = (None, s_curve, None, None)
    parts = arcs.to_parts(coords, handles)
    assert [k for k, _ in parts] == ["line"] and len(parts[0][1]) == 4
    moved = coords.copy()
    moved[3] = [31, 1, 0]
    new_parts, _ = arcs.parts_of_wkt(arcs.to_wkt([("line", moved)]))
    c2, h2 = arcs.from_parts(new_parts)
    kept = arcs.carry(coords, handles, c2, h2)
    np.testing.assert_allclose(np.ravel(kept[1]), np.ravel(s_curve))
    # an arc stretch, now drawn straight in QGIS: no handles left
    ac, ah = arcs.from_parts([("arc", _half_circle())])
    straight, _ = arcs.from_parts([("line", ac)])
    kept = arcs.carry(ac, ah, straight, (None,) * len(straight))
    assert all(h is None for h in kept)


def test_an_alignment_drawn_with_an_arc_is_graded_along_it(proj):  # noqa: F811
    """The handles are the line's own (`grading` "Handles"), so the graded line follows the circle; an Area's too."""
    p = proj
    coords, handles = arcs.from_parts([("arc", _half_circle(r=20.0))])
    el = grading.add_linear(p, coords, name="Curve", Handles=grading.handles_text(handles))
    prm = grading.params(el)
    assert len(prm["points"]) == 3 and grading.handles_of(prm)
    line = grading.Design(p, el, lambda xy: np.full(len(xy), 5.0)).arm.points
    assert len(line) > 10 and np.allclose(np.hypot(line[:, 0], line[:, 1]), 20.0, atol=0.2)
    ring = [("arc", np.array([[30, 0, 0], [0, 30, 0], [-30, 0, 0]])), ("line", [[-30, 0, 0], [30, 0, 0]])]
    c2, h2 = arcs.from_parts(ring, closed=True)
    area = grading.add_area(p, c2[:, :2], 5.0, name="Round", Handles=grading.handles_text(h2))
    assert len(grading.params(area)["points"]) == 3 and grading.handles_of(grading.params(area))
    refresh(p)  # (graded without trouble)
