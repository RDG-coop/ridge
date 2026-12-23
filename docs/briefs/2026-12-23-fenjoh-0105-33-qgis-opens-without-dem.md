# 0.105.33: a project whose DEM is not found opens in QGIS

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #34
- **Ridge version it starts from**: 0.105.32

## Asked for

Fen: "Please continue on all builds too!" Nothing new was asked for this one. It is a fault found while looking
for something he had reported (the scanned buildings he did not see in QGIS): a copy of his project file (Site E)
was opened in a QGIS session on a computer that does not have its DEM, and did not open.

## Done

See `docs/CHANGELOG.md`, 0.105.33. Files: `qgis/ridge_qgis/raster.py` (`grid_of`, `GRID_SPARSE`);
`qgis/tests/test_10533_qgis.py`.

## Decisions

- A grid is one its points fill: no more than four times as many cells as points. Turned down: a limit on the
  picture's size alone (a large DEM's own cells are a real, large grid; what was wrong was not the size but that
  the points were not a grid).
- Nothing was changed for the scanned buildings: on that copy they are in QGIS's Buildings layer, shown, in each
  design state.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added: QGIS `test_10533_qgis.py` (a DEM's cells are a grid, with some missing too; a TIN's points are not; a grid
with one point a thousandth off its line is not taken for a grid a thousand times finer).

Seen, not kept as a test (it needs a client's file): the copy of Site E opened in a QGIS session here after the
change, where before it stopped with "Unable to allocate 742. GiB"; its Buildings layer held three buildings in
each of its three states. The copy was deleted afterwards.

The full runs are in the pull request.

**Not tested, or not seen:**

- QGIS in a real window (the session was run without one); the mesh the terrain is then drawn as, looked at.
- Whether this is what a colleague has met: nobody reported it.

## Open

- A line going back to where it was in a new design state; the Bezier Alignment going straight at Refresh; the
  Windows fix of 0.105.32, on Windows.
