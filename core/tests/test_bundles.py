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
    # a spline moved far away is a new one (and the old one was deleted)
    assert bundles.match(OLD[:1], [sq(900, 900)]) == [None]
