# 0.105.57: a building in a section hides what is behind it; the hidden areas' layer is out of sight unless edited

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/58
- **Ridge version it starts from**: 0.105.56

## Asked for

Fen: "Two small last changes: In the sections, the buildings cut are seethrough, the section should ideally see
the back walls of the building, not be transparent and see the trees behind. The point cloud hidden areas
polygons should default to not visibile in QGIS layers, and should only be made visible if editing."

## Done

- **The drawing's order** (`core/src/ridge_core/sectionviews.py` `page`): buildings and plants in one order, the
  farthest beyond the line first.
- **The layer's tick** (`qgis/ridge_qgis/layers.py` `load_cloud_hidden`, `show_layer`, `show_for_editing`,
  `SHOWN_ONLY_EDITING`; `panel_qt.py` `edit_feature`; `dock.py` `toggle_editing`).

## Decisions

- **One distance for each thing** (its nearest part beyond the line): no hidden lines face by face. A long
  building with a tree in front of its far end and behind its near end is drawn over that tree.
- **Unticked at every drawing unless in editing**: a tick the person sets by hand is lost at the next Refresh.
  That is what "only made visible if editing" asks for.

## Tested

- Added: `core/tests/test_10557.py`; `qgis/tests/test_10556_qgis.py` extended (out of sight, seen while
  edited, out of sight again after Refresh).
- Made on a copy of the project the report came from and looked at as a PDF: the cut building is solid, the
  trees behind it no longer show through.
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: real windows; a Mac.

## Open

- What was asked for and not built: `docs/STATUS.md`, "Asked for, not built".
