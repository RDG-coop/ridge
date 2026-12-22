"""0.86.0: Graded ground, "Meshed once, quality" (Fen 261217: "fans arent bad but slivers are. Slivers do seem to mess
up the contours"; "the Civil 3D solution sounds interesting, can we integrate that?"; "Very curious about 3"):
`finish.refine`, points added to a mesh just meshed once: along a design's long straight edges, and where a triangle
is still thin outside the narrow strips between two lines side by side."""

import numpy as np
from test_085_core import _graded, _view
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import finish, regrade, states, terrain_display
from ridge_core.background import MeshHeights
from ridge_core.refresh import refresh


def _court_in_a_field():
    """A flat court 60 by 30, a field round it out to 20 beyond, sloping away at 1 in 10: as meshed once, the court
    two triangles, the field joined to its four corners only."""
    court = np.array([[0, 0, 5], [60, 0, 5], [60, 30, 5], [0, 30, 5]], float)
    far = np.array([[-20, -20, 3], [80, -20, 3], [80, 50, 3], [-20, 50, 3]], float)
    v = np.vstack([court, far])
    t = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 1], [4, 1, 0], [5, 6, 2], [5, 2, 1], [6, 7, 3], [6, 3, 2],
                  [7, 4, 0], [7, 0, 3]], np.int64)  # fmt: skip
    return v, t


def test_no_edge_of_a_design_longer_than_the_longest_edge():
    """Civil 3D's supplementing distance: the court's 60 ft sides are given points 15 ft apart (its 30 ft ends one
    each), at the edge's own height, and the field meets them there instead of fanning to the corners. The outline
    is given none (the tiles beside an area have none there)."""
    v, t = _court_in_a_field()
    quality = {"longest": 15.0, "shortest": 1.0}
    p0, t0 = finish.remesh(v, t, None, 0.02)
    p, tri = finish.remesh(v, t, None, 0.02, quality=quality)
    assert len(p0) == 8 and len(p) > len(p0)
    on_court = lambda q: (abs(q[1]) < 1e-6 or abs(q[1] - 30) < 1e-6) and -1e-6 <= q[0] <= 60 + 1e-6  # noqa: E731
    xs = sorted(round(float(q[0]), 3) for q in p if abs(q[1]) < 1e-6 and on_court(q))
    assert xs == [0.0, 15.0, 30.0, 45.0, 60.0]
    assert all(abs(q[2] - 5.0) < 1e-9 for q in p if on_court(q))
    outline = [q for q in p if abs(q[0] + 20) < 1e-6 or abs(q[0] - 80) < 1e-6 or abs(q[1] + 20) < 1e-6
               or abs(q[1] - 50) < 1e-6]  # fmt: skip
    assert len(outline) == 4  # (its four corners, as it was)
    assert finish.moved(v, t, p, tri) < 1e-9  # (points on the old surface: not a height moved)
    # the field meets the court's lower side in four places now, not one
    below = [q for q in tri if sum(abs(p[i][1]) < 1e-6 and 0 <= p[i][0] <= 60 for i in q) == 2
             and p[q][:, 1].min() < -1e-6]  # fmt: skip
    assert len(below) == 4 and len(t0) < len(tri)


def test_a_thin_triangle_gets_a_point_but_a_narrow_strip_does_not():
    """A sliver across open ground is cured; the strip half a foot wide between a paving's edge and a rail is left
    as its one diagonal makes it (points would only make it many small triangles)."""
    # open ground 40 by 40 with one point near the middle of its lower side: a sliver along that side
    v = np.array([[0, 0, 0], [40, 0, 0], [40, 40, 4], [0, 40, 4], [20, 1.5, 0.15]], float)
    t = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]], np.int64)
    e = np.array([[0, 1], [1, 2], [2, 3], [3, 0]], np.int64)
    old = MeshHeights(v, t)
    covered = lambda p, tri: tri  # noqa: E731
    p, e2 = finish.refine(v, t, e, np.zeros(4, bool), old, covered, longest=0.0, shortest=1.0)
    assert len(p) > len(v)
    # a strip 0.5 wide and 40 long: nothing added
    v = np.array([[0, 0, 0], [40, 0, 0], [40, 0.5, 0], [0, 0.5, 0]], float)
    t = np.array([[0, 1, 2], [0, 2, 3]], np.int64)
    e = np.array([[0, 1], [1, 2], [2, 3], [3, 0]], np.int64)
    p, e2 = finish.refine(v, t, e, np.zeros(4, bool), MeshHeights(v, t), covered, longest=0.0, shortest=1.0)
    assert len(p) == 4 and len(e2) == 4


def test_quality_on_a_design_fewer_slivers_within_the_tolerance(proj):  # noqa: F811
    p = proj
    _graded(p)
    terrain_display.set_graded_ground(p, "once")
    refresh(p)
    once = _view(p)
    terrain_display.set_graded_ground(p, "quality")
    assert terrain_display.graded_longest(p) > 0
    key = terrain_display.grading_key(p)
    terrain_display.set_graded_longest(p, 10.0)
    assert terrain_display.grading_key(p) != key  # (graded again with it)
    refresh(p)
    rep = regrade.last_finish(p, states.BASE)
    assert rep["groups"] >= 1 and not rep["left"] and rep["moved"] <= finish.tolerance(p) * 1.05
    quality = _view(p)

    def slivers(view):  # (thin, and no narrow strip)
        n = 0
        for t in view.values():
            a = finish.min_angles(t.points, t.triangles)
            q = t.points[t.triangles][:, :, :2]
            side = np.linalg.norm(q - np.roll(q, 1, axis=1), axis=2).max(axis=1)
            n += int(((a < 10) & (2 * finish._areas(t.points, t.triangles) / side > 1.0)).sum())
        return n

    assert slivers(quality) <= slivers(once)
    assert sum(len(t.points) for t in quality.values()) > sum(len(t.points) for t in once.values())
    # every tile edge still meets its neighbour
    for (i, j), t in quality.items():
        for di, dj, col in ((1, 0, 0), (0, 1, 1)):
            other = quality.get((i + di, j + dj))
            if other is None:
                continue
            line = t.points[:, col].max()
            a = {tuple(q) for q in np.round(t.points[np.abs(t.points[:, col] - line) < 1e-6], 3)}
            b = {tuple(q) for q in np.round(other.points[np.abs(other.points[:, col] - line) < 1e-6], 3)}
            assert a == b
    stats = refresh(p)["terrain"]
    assert all(not s.get("written") for s in stats.values())  # (nothing written the second time)
