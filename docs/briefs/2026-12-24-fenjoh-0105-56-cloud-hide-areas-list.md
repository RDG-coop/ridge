# 0.105.56: a point cloud's hidden areas are a list, each one removed and reshaped by itself

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/57
- **Ridge version it starts from**: 0.105.55

## Asked for

Fen: "For point clouds, can you expand the hide features. Can this be under a carrot menu 'Hide Areas', and have
this be a list with our standard list functions that you can add and subtract items from either by drawing, or
by selecting a polygon. And they should be editable."

And, before leaving: "Lets pull up to 105.56 and hold there ... if we could keep tabs on those items that havent
been built, we can knock those out when Im back."

## Done

- **The rows** (`core/src/ridge_core/pointclouds.py` `remove_hidden`, `set_hidden`; `plantservice.py`
  `cloud_hidden_items`, `cloud_hidden_outline`, `remove_cloud_hidden`, `reshape_cloud_hidden`;
  `panel/__init__.py` the cloud's `sublist`, `LIST_TOOLS`, `LIST_HEADERS`, `EDIT_LISTS`; `panel/texts.py`;
  `naming.py` the layer's name).
- **QGIS** (`qgis/ridge_qgis/list_providers.py` `_CloudHidden`, `_PointClouds.sublist`, `picked`;
  `layers.py` `load_cloud_hidden`; `styles.py` `style_cloud_hidden`; `reconcile.py`
  `_apply_cloud_hidden_edits`; `panel_qt.py` `EDIT_ROLES`).
- **Blender** (`blender/ridge_blender/cloud_hide_view.py`, new; `lists.py` the key, its items, its caret,
  `cloud_hidden_remove`; `list_ops.py` `RIDGE_MT_add_cloud_hidden`, the bin, `editable_object`; `edits.py`
  the edits waiting and taken; `session.py` `drop_caches`).
- **The list of what was asked for and not built** (`docs/STATUS.md`, "Asked for, not built").

## Decisions

- **A list inside the cloud's options**, as a drawing's layers are, not one of the standard lists of
  `listkinds`: it has no life apart from its cloud.
- **A row is its cloud and its number**: the areas have no ids. A removal renumbers the rest, so removals are
  applied last and highest first, and Blender's outlines are taken away after one.
- **Blender's outline is made at Edit**, as a work area's: nothing more is drawn until it is asked for.
- **Hide (draw, selected) and Show last / all stay** as the cloud's buttons beside the list.

## Tested

- Added: `core/tests/test_10556.py`, `qgis/tests/test_10556_qgis.py`, `blender/tests/test_10556_blender.py`.
- Full runs: core, QGIS and Blender (the results in the pull request). The first full run failed QGIS's
  guard that every layer style is recorded (`test_session.py` `STYLES`): the new style recorded there.
- **Not tested**: real windows; a Mac; a real scan in QGIS (PDAL is not on the build PC: the copy without the
  hidden points is made by a stand-in in the tests); drawing an area with the list's + in a real window.

## Open

- What was asked for and not built: `docs/STATUS.md`, "Asked for, not built".
