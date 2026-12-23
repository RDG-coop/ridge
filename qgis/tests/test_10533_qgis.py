"""0.105.33 in QGIS: a project whose DEM is not found opens (found opening a copy of Site E here: "Unable to allocate
742. GiB for an array with shape (499002, 399002)")."""

import numpy as np


def test_a_tins_points_are_not_taken_for_a_grid():
    """The terrain as a picture needs its points on a grid. A TIN's points are kept to a thousandth, so every one of
    them lies on a grid a thousandth wide, and that was taken for a grid: billions of cells for a few thousand
    points, which no computer holds, and the project did not open. A grid is one its points fill."""
    from ridge_qgis import raster

    xs, ys = np.meshgrid(np.arange(0.0, 50.0, 2.0), np.arange(0.0, 40.0, 2.0))
    grid = np.column_stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)])
    got = raster.grid_of(grid)
    assert got is not None and got[2:] == (2.0, 2.0, 25, 20)
    # a DEM's cells with a few missing (a hole, an edge): still a grid
    assert raster.grid_of(grid[np.arange(len(grid)) % 7 != 0]) is not None
    # a TIN: points anywhere, each kept to a thousandth
    rng = np.random.default_rng(3)
    tin = np.round(np.column_stack([rng.uniform(0, 500, 4000), rng.uniform(0, 400, 4000), np.zeros(4000)]), 3)
    assert raster.grid_of(tin) is None
    # and a grid with one stray point a thousandth off its line: no grid, never one a thousand times finer
    stray = np.vstack([grid, [[10.001, 10.0, 0.0]]])
    assert raster.grid_of(stray) is None
