"""Telling the splines of one object apart after an edit (ridge_core.bundles; RDG request 0.8.6)."""

import numpy as np

from ridge_core import bundles


def sq(x, y, s=10.0):
    return np.array([[x, y, 0], [x + s, y, 0], [x + s, y + s, 0], [x, y + s, 0]], float)


OLD = [("a", sq(0, 0)), ("b", sq(100, 0)), ("c", sq(200, 0))]


def test_unchanged_reshaped_deleted_added_and_duplicated():
    assert bundles.match(OLD, [p for _g, p in OLD]) == ["a", "b", "c"]
    moved = sq(103, 2)  # b nudged
    assert bundles.match(OLD, [OLD[0][1], moved, OLD[2][1]]) == ["a", "b", "c"]
    assert bundles.match(OLD, [OLD[0][1], OLD[2][1]]) == ["a", "c"]  # b deleted
    assert bundles.match(OLD, [p for _g, p in OLD] + [sq(500, 500)]) == ["a", "b", "c", None]  # one drawn
    # b deleted and c reshaped at once: c is still c
    assert bundles.match(OLD, [OLD[0][1], sq(201, 1, 12)]) == ["a", "c"]
    # a duplicate of a: the first is a, the copy is new
    assert bundles.match(OLD, [OLD[0][1], OLD[1][1], OLD[2][1], OLD[0][1]]) == ["a", "b", "c", None]
    # 0.105.31 (Fen 261223: an Area moved far in an iteration became a new operation, and the paving that followed
    # it lost it): with as many lines as before, a spline moved far away is still the line it was
    assert bundles.match(OLD[:1], [sq(900, 900)]) == ["a"]
    assert bundles.match(OLD, [OLD[0][1], sq(900, 900), OLD[2][1]]) == ["a", "b", "c"]
    assert bundles.match(OLD, [sq(700, 0), sq(900, 900), OLD[2][1]]) == ["a", "b", "c"]  # (two moved far)
    # one moved far and one more drawn: the far one is told from the new one by their order only when it is near
    assert bundles.match(OLD[:1], [sq(900, 900), sq(1, 1)]) == [None, "a"]
