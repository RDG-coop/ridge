"""0.105.53 (Fen 261224): grading faster with the same ground; a new paving holds its ground with a step."""

import numpy as np
from test_fromscan import site  # noqa: F401 (the fixture)


def test_a_new_paving_holds_its_ground_with_a_step(site):  # noqa: F811
    """Fen 261224: "Under 'where graded over', the default should be 'hold its ground (a step)', under
    alignments". A new one's; one in a file from before, with nothing written, reads as it did."""
    from ridge_core import grading, hardscape, states

    p = site
    line = grading.add_linear(p, [(20.0, 20.0, 0.0), (80.0, 30.0, 0.0)], name="Path")
    paving = hardscape.add(p, hardscape.LINEAR, follows=grading.tag_of(line))
    assert hardscape.params(paving)["HoldsGround"] == "holds"
    asked = hardscape.add(p, hardscape.LINEAR, follows=grading.tag_of(line), HoldsGround="wall")
    assert hardscape.params(asked)["HoldsGround"] == "wall"  # (what is asked for is kept)
    assert hardscape.DEFAULTS["HoldsGround"] == "wall" and hardscape.hold_mode("") == "wall"  # (older files)
    assert states.is_standard(p, paving)


def test_a_points_place_along_a_line_is_asked_once_and_is_the_same(monkeypatch):
    """Site E, Fen 261224: "very long grading refresh times". Grading asked where the same points lie along the
    same line three and four times running, each a look along the whole line. Asked once, and the same numbers as
    shapely's own."""
    import shapely

    from ridge_core import sections, util

    rng = np.random.default_rng(3)
    line = np.cumsum(rng.uniform(1.0, 9.0, (40, 2)), axis=0)
    xy = rng.uniform(0.0, 200.0, (500, 2))
    want = shapely.line_locate_point(shapely.LineString(line), shapely.points(xy))
    util._ALONG.clear()
    calls = []
    real = shapely.line_locate_point
    monkeypatch.setattr(shapely, "line_locate_point", lambda *a, **k: calls.append(1) or real(*a, **k))
    d1 = util.along(line, xy)
    d2, _o = sections.locate(line, xy)
    d3 = util.along(line.copy(), xy.copy())  # (the same numbers in other arrays: still the one answer)
    assert len(calls) == 1 and np.array_equal(d1, want) and np.array_equal(d2, want) and d3 is d1
    assert not d1.flags.writeable  # (shared: never changed in place)
    util.along(line, xy + 1.0)
    assert len(calls) == 2  # (other points: looked for)
    for k in range(util.ALONG_KEPT + 3):  # (only the last few are kept)
        util.along(line, xy + 2.0 + k)
    assert len(util._ALONG) <= util.ALONG_KEPT


def test_the_grounds_heights_are_what_each_triangle_gives():
    """The ground read at many points while grading (0.105.53: each triangle's own numbers worked out once): every
    height is its triangle's plane at the point, the first triangle in the surface's order where two overlap, and
    nothing outside."""
    from ridge_core.sampling import TinSampler
    from ridge_core.terrain import Tin

    rng = np.random.default_rng(5)
    n = 12
    gx, gy = np.meshgrid(np.arange(n) * 10.0, np.arange(n) * 10.0)
    pts = np.column_stack([gx.ravel(), gy.ravel(), rng.uniform(0.0, 30.0, n * n)])
    tris = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            tris += [(a, a + 1, a + n + 1), (a, a + n + 1, a + n)]
    tris = np.array(tris)
    s = TinSampler(Tin(pts, tris, None))
    xy = rng.uniform(-5.0, (n - 1) * 10.0 + 5.0, (4000, 2))
    got = s.sample(xy)
    want = np.full(len(xy), np.nan)
    for k, (x, y) in enumerate(xy):  # (the plain way, a point and a triangle at a time)
        for t in tris:
            a, b, c = pts[t]
            v0, v1, v2 = b[:2] - a[:2], c[:2] - a[:2], np.array([x, y]) - a[:2]
            den = v0[0] * v1[1] - v1[0] * v0[1]
            u = (v2[0] * v1[1] - v1[0] * v2[1]) / den
            v = (v0[0] * v2[1] - v2[0] * v0[1]) / den
            if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9:
                want[k] = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
                break
    assert np.array_equal(np.isnan(got), np.isnan(want)) and np.isnan(got).any() and np.isfinite(got).sum() > 3000
    assert np.array_equal(got[np.isfinite(got)], want[np.isfinite(want)])  # (to the last bit)
    assert len(TinSampler(Tin(pts, tris[:0], None)).sample(xy[:5])) == 5  # (no triangles: nothing, no error)
