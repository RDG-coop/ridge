"""The terrain sampler was rewritten with whole-array operations in 0.8.1 (several times faster).
Its results must stay exactly those of the simple per-point version it replaced, kept here as
the reference: terrain tiles are compared by content hash, so "nearly the same" is not enough."""

import numpy as np

from ridge_core.sampling import TinSampler
from ridge_core.terrain import Tin


def reference_sample(tin, xy):
    """The 0.8.0 sampler, one point at a time: the first visible triangle (in the surface's
    own order) that contains the point, with the same arithmetic and tolerance."""
    p, t = tin.points, tin.triangles[tin.visible]
    out = np.full(len(xy), np.nan)
    a, b, c = (p[t[:, i]] for i in range(3))
    v0, v1 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    for n, pt in enumerate(np.asarray(xy, float)):
        v2 = pt - a[:, :2]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
            v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
        hit = np.nonzero((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9))[0]
        if len(hit):
            h = hit[0]
            out[n] = a[h, 2] + u[h] * (b[h, 2] - a[h, 2]) + v[h] * (c[h, 2] - a[h, 2])
    return out


def rough_grid(n, rng, holes=0.1):
    gx, gy = np.meshgrid(np.arange(n) * 1.64, np.arange(n) * 1.64)
    jitter = rng.normal(0, 0.2, (n * n, 2))
    pts = np.column_stack([gx.ravel() + jitter[:, 0], gy.ravel() + jitter[:, 1], rng.normal(100, 3, n * n)])
    i = np.arange(n * n).reshape(n, n)
    lower = np.column_stack([i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[:-1, 1:].ravel()])
    upper = np.column_stack([i[:-1, 1:].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel()])
    tris = np.vstack([lower, upper])
    return Tin(pts, tris, np.where(rng.random(len(tris)) < holes, -1, 0))


def test_results_are_identical_to_the_per_point_reference():
    rng = np.random.default_rng(7)
    for n in (2, 9, 30):
        tin = rough_grid(n, rng)
        inside = rng.uniform(-4, n * 1.64 + 4, (1500, 2))  # inside, in holes, and off the edge
        on_vertices = tin.points[rng.integers(0, n * n, 200), :2]  # shared by several triangles
        on_edges = (tin.points[tin.triangles[:200, 0], :2] + tin.points[tin.triangles[:200, 1], :2]) / 2
        xy = np.vstack([inside, on_vertices, on_edges])
        assert np.array_equal(TinSampler(tin).sample(xy), reference_sample(tin, xy), equal_nan=True)


def test_empty_surfaces_and_empty_queries():
    tin = Tin(np.zeros((3, 3)), np.zeros((0, 3), int), None)
    assert np.isnan(TinSampler(tin).sample([(0.0, 0.0)])).all()
    assert len(TinSampler(rough_grid(4, np.random.default_rng(1))).sample(np.zeros((0, 2)))) == 0


def test_large_queries_are_split_without_changing_the_answer(monkeypatch):
    from ridge_core import sampling

    rng = np.random.default_rng(3)
    tin = rough_grid(20, rng, holes=0.0)
    xy = rng.uniform(0, 30, (3000, 2))
    whole = TinSampler(tin).sample(xy)
    monkeypatch.setattr(sampling, "PAIRS_PER_PASS", 500)
    assert np.array_equal(TinSampler(tin).sample(xy), whole, equal_nan=True)
