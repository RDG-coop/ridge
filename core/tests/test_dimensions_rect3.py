"""A rectangle from three points (0.25, Fen 261204: cut and fill by elevation's + "Draw on map ...
would use the 'rectangle from 3 points (distance)' option, so it can be at an angle")."""

import numpy as np
import pytest

from ridge_core import dimensions as dims


def test_rectangle_from_three_points_at_any_angle():
    c = dims.rectangle_from_three((0, 0), (10, 0), (3, 4))
    assert np.allclose(c, [(0, 0), (10, 0), (10, 4), (0, 4)])
    c = dims.rectangle_from_three((0, 0), (10, 0), (3, -4))  # on the cursor's side of the first side
    assert np.allclose(c, [(0, 0), (10, 0), (10, -4), (0, -4)])
    c = np.array(dims.rectangle_from_three((0, 0), (3, 4), (-4, 3)))  # a side at an angle
    sides = np.linalg.norm(np.roll(c, -1, axis=0) - c, axis=1)
    assert np.allclose(sides, [5, 5, 5, 5])
    assert abs(np.dot(c[1] - c[0], c[2] - c[1])) < 1e-9  # square corners
    assert np.allclose(dims.rectangle_from_three((0, 0), (10, 0), (3, 4), depth=7)[2], (10, 7))  # a typed distance


def test_drawing_it_click_by_click_with_typed_dimensions():
    d = dims.DimInput(dims.RECT3)
    assert d.fields == ("Length", "Depth")
    d.cursor = (0.0, 0.0)
    assert not d.click()  # its first corner
    d.cursor = (6.0, 8.0)
    assert d.values()["Length"] == pytest.approx(10.0) and len(d.preview()) == 2
    for ch in "20":
        d.type(ch)  # its side's length typed: toward the cursor, 20 long
    assert not d.click() and np.allclose(d.points[1], (12.0, 16.0))
    assert d.fields[d.active] == "Depth"
    d.cursor = (0.0, 10.0)  # off to the left of the side
    v = d.values()
    assert v["Length"] == pytest.approx(20.0) and v["Depth"] == pytest.approx(6.0)
    assert len(d.preview()) == 4 and [t for t, _w, _a in d.labels()][0].startswith("20.00")
    assert d.click() and d.done
    pts = np.array(d.finished_points())
    assert len(pts) == 4 and np.allclose(np.linalg.norm(np.roll(pts, -1, axis=0) - pts, axis=1), [20, 6, 20, 6])
    d2 = dims.DimInput(dims.RECT3)
    d2.cursor = (1.0, 1.0)
    d2.click()
    d2.undo()
    assert d2.points == []
