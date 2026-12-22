"""Dimensions while drawing (0.17, Fen 261124): Tab through the sides and the angle, type them."""

import numpy as np

from ridge_core import dimensions as dims


def test_a_line_takes_a_typed_length_and_angle_and_the_cursor_for_the_rest():
    d = dims.DimInput(dims.LINE)
    d.cursor = (0.0, 0.0)
    d.click()
    d.cursor = (10.0, 10.0)
    v = d.values()
    assert np.isclose(v["Length"], np.hypot(10, 10)) and np.isclose(v["Angle"], 45.0)
    for ch in "25":
        d.type(ch)
    assert d.labels()[0][0] == "[25 ft]"
    d.tab()  # 25 held, now the angle
    assert d.held == {"Length": 25.0}
    assert np.allclose(d.preview()[-1], (25 / np.sqrt(2), 25 / np.sqrt(2)))
    for ch in "90":
        d.type(ch)
    d.click()
    assert np.allclose(d.points[-1], (0.0, 25.0))
    # the next side: the cursor again; the placed side's length is shown
    d.cursor = (10.0, 25.0)
    labels = [t for t, _p, _a in d.labels()]
    assert "25.00 ft" in labels and "[10.00 ft]" in labels
    d.backspace()  # (nothing typed: nothing held to drop)
    d.undo()
    assert len(d.points) == 1


def test_a_rectangle_by_width_depth_and_turn():
    d = dims.DimInput(dims.RECT)
    d.cursor = (5.0, 5.0)
    d.click()
    d.cursor = (8.0, 7.0)
    assert np.allclose(d.preview(), [(5, 5), (8, 5), (8, 7), (5, 7)])
    for ch in "20":
        d.type(ch)
    d.tab()
    for ch in "10":
        d.type(ch)
    d.tab()
    for ch in "90":
        d.type(ch)
    d.tab()
    assert d.held == {"Width": 20.0, "Depth": 10.0, "Angle": 90.0}
    d.cursor = (0.0, 30.0)  # up and to the left: the sides go that way
    done = d.click()
    assert done
    pts = np.array(d.finished_points())
    sides = np.hypot(*np.diff(np.vstack([pts, pts[:1]]), axis=0).T)
    assert np.allclose(sorted(sides), [10, 10, 20, 20])
    assert np.allclose(pts[1], (5.0, 25.0))  # 20 along the turned width (north)
