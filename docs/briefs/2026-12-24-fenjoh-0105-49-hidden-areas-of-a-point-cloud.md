# 0.105.49: areas of a point cloud hidden by outlines

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/50
- **Ridge version it starts from**: 0.105.48

## Asked for

Fen: "Could there also be an option under point clouds to add polygon(s) that hide areas of the point cloud?"

## Done

- **Core** (`core/src/ridge_core/pointclouds.py`, `profile.py`, `plantservice.py`, `panel/__init__.py`,
  `panel/texts.py`, `clearing.py`): the outlines are kept on the cloud (Ridge_PointCloudView.Hidden);
  `hidden_areas`, `hide_area`, `show_last`, `show_all`, `hidden_key`, `hidden_said`; the session's
  `plants.hide_cloud_area` and `show_cloud_areas`; the options' buttons (`panel.CLOUD_HIDE_ACTIONS`: the two that
  hide always, the two that show once something is hidden) and a line saying what is hidden;
  `clearing.pdal_pipeline(hidden=)` leaves the points inside them out of the copy QGIS draws.
- **Blender** (`display.py`, `lists.py`, `list_ops.py`, `draw_tool.py`): the hidden areas join the shapes a cloud
  leaves out; Hide an area: draw it starts the draw tool into "CLOUD_HIDE"; the selected shape is a closed
  curve's first spline or a mesh's hull; the clouds alone are drawn again.
- **QGIS** (`layers.py` `_cleared`, `list_providers.py` `_PointClouds`): the cloud's layer is the PDAL copy
  without the hidden areas (and the clearings'); drawn with the polygon tool, or the selected polygons.

## Decisions

- **Kept with the cloud**, not with an iteration or a phase: it is how a scan is looked at, as its other view
  settings are.
- **Everything inside is hidden**, ground too. Turned down: by class (the clearings do that).
- **A mesh's outline is its hull**, as a clearing over a selected mesh is.
- **No outline is drawn for a hidden area**: the hole in the cloud shows it. One can be added if they are hard to
  find again.

## Tested

- Added: `core/tests/test_10549.py`, `blender/tests/test_10549_blender.py` (the points really gone from the
  drawn cloud and its trees' clouds, back again when shown), `qgis/tests/test_10549_qgis.py` (the copy asked of
  PDAL once for each set of areas; the scan itself when none; PDAL stood in for).
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: PDAL really running the filter (it is not on the build computer; the stages are the kinds the
  clearings' filter uses); a real QGIS or Blender window; a Mac; a large scan (how long the copy takes).

## Open

- Whether a hidden area wants an outline drawn, and to be reshaped after.
