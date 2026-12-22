"""Zone surfaces triangulate even where GEOS's Delaunay gives up."""

from pathlib import Path

import numpy as np
import pytest
import shapely

from ridge_core import zones

POINTS = Path(__file__).parent / "data" / "zone_points_geos_fails.npy"


def test_zone_surface_points_that_stop_geos_still_triangulate():
    """Found by the QGIS suite on the made-up site (CI, 261120): choosing a project area re-zoned
    the terrain and GEOS stopped with "Could not locate vertex" on these points (a coarse zone
    surface: 1,872 grid-aligned points, nearest pair 1.1 ft apart). The panel showed the error
    and the terrain wasn't rebuilt."""
    xy = np.load(POINTS)
    with pytest.raises(shapely.errors.GEOSException):  # the library alone can't (the reported failure)
        shapely.delaunay_triangles(shapely.MultiPoint(xy))
    tris = zones._delaunay(xy)
    assert tris.min() == 0 and tris.max() == len(xy) - 1 and len(np.unique(tris)) == len(xy)
    a, b, c = xy[tris[:, 0]], xy[tris[:, 1]], xy[tris[:, 2]]
    area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])) / 2
    assert area.min() > 0
    assert area.sum() == pytest.approx(shapely.MultiPoint(xy).convex_hull.area, rel=1e-9)  # no gaps, no overlaps


def test_zone_surfaces_still_use_geos_first():
    """Surfaces that build today come out exactly as before (tiles are compared by content)."""
    xy = np.load(POINTS)[:500]
    assert np.array_equal(zones._delaunay(xy), zones._delaunay_geos(xy))
