"""0.70.0 (Fen 261215): contours on flat hardscape at a contour's elevation, and natural ground smoothed."""

import numpy as np


def _landing(noise):
    """A 10 x 10 landing flat at 1044.00 inside a slope falling away; its edge points a few thousandths off (where
    neighbouring designs meet it), as on Fen's landing (1043.991 to 1044.003)."""
    rng = np.random.default_rng(3)
    xs = np.arange(-10.0, 10.01, 1.0)
    gx, gy = np.meshgrid(xs, xs)
    r = np.maximum(np.abs(gx), np.abs(gy))
    z = np.where(r <= 5, 1044.0, 1044.0 - 0.2 * (r - 5))
    edge = r == 5
    z[edge] += rng.uniform(-noise, noise / 3, edge.sum())
    pts = np.column_stack([gx.ravel(), gy.ravel(), z.ravel()])
    n = len(xs)
    tris = []
    for i in range(n - 1):
        for j in range(n - 1):
            a, b, c, d = i * n + j, i * n + j + 1, (i + 1) * n + j, (i + 1) * n + j + 1
            tris += [(a, b, d), (a, d, c)]
    return pts, np.array(tris)


def test_a_flat_at_a_level_is_wrapped_by_one_clean_contour():
    """Fen 261215: "the contours are weird on flat hardscape at a contour's elevation". Its 1044 contour runs once
    round the landing's edge, not zig-zagging across it where the ground is a few thousandths below."""
    import shapely

    from ridge_core import newcontours
    from ridge_core.terrain import contour_segments

    pts, tris = _landing(0.009)
    seg, lev = contour_segments(pts, tris, 1.0)
    at = seg[np.abs(lev - 1044.0) < 1e-6]
    lines = newcontours.joined(at)
    assert len(lines) == 1, f"{len(lines)} pieces"
    ring = lines[0]
    assert ring.is_ring
    # round the landing (40 ft of edge), never into it
    assert 39.0 < ring.length < 41.5
    assert shapely.Polygon(ring.coords).area > 99.0


def test_ground_just_above_a_level_still_has_its_contour():
    """The snap never loses a contour: a slope whose points straddle 1044.005 still has its 1044 line."""
    from ridge_core.terrain import contour_segments

    pts = np.array([[0, 0, 1043.0], [10, 0, 1045.0], [0, 10, 1043.0], [10, 10, 1045.0]], float)
    tris = np.array([[0, 1, 3], [0, 3, 2]])
    seg, lev = contour_segments(pts, tris, 1.0)
    assert np.isclose(lev, 1044.0).sum() == 2


def test_natural_ground_smoothed_the_design_never():
    """Fen 261215: "scalloped rough contours" in QGIS and Blender. A contour stair-stepping across DEM cells is
    smoothed on natural ground (as the DXF's are), and drawn exactly as traced where the ground was designed."""
    import shapely

    from ridge_core import newcontours

    x = np.arange(0.0, 40.01, 0.5)
    y = np.where(np.arange(len(x)) % 2 == 0, 0.0, 0.1)  # a 0.1 ft zig-zag, a DEM's cells
    pts = np.column_stack([x, y, np.zeros(len(x))])
    segs = np.stack([pts[:-1], pts[1:]], axis=1)
    levels = np.zeros(len(segs))
    designed = shapely.box(20.0, -5.0, 45.0, 5.0)
    out, lev = newcontours.smoothed_segments(segs, levels, designed)
    assert len(lev) == len(out) and np.allclose(lev, 0.0)
    natural = out[out[:, :, 0].min(axis=1) < 18.0]
    inside = out[out[:, :, 0].min(axis=1) > 21.0]
    assert len(natural) and len(inside)
    assert np.ptp(natural[:, :, 1]) < 0.05  # the zig-zag taken out
    assert np.isclose(np.ptp(inside[:, :, 1]), 0.1)  # the design's line as traced
