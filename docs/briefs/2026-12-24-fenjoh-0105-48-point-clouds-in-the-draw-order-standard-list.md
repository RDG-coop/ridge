# 0.105.48: point clouds in the draw order; the draw order a standard list; QGIS can follow its Layers panel

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/49
- **Ridge version it starts from**: 0.105.47

## Asked for

Fen: "In the next build can you add the point clouds to the draw order, and put them between hardscape and
terrain. Seems like this draw order panel should just be a standard list too"; "And/or, in QGIS, could there be a
toggle to just have the QGIS layer order drive the draw order". (Also asked, for the build after: "an option under
point clouds to add polygon(s) that hide areas of the point cloud"; and a long hang when saving in QGIS, for which
the diagnostics file was asked and sent.) "CAn you also add a toggle for clearing labels? That can be at the top of
the clearing panel above the list".

## Done

- **Point clouds, a kind of the draw order** (`core/src/ridge_core/draworder.py`): `KINDS` has "pointclouds" over
  "terrain"; `kind_of_role` takes a layer whose role begins "survey:" as one; `said` says what a kind is over and
  under. `qgis/ridge_qgis/layers.py` `lines_on_top` puts those layers where the kind is.
- **A standard list** (`core/src/ridge_core/listkinds.py` `DrawOrder`; `panel/layout.py`, `panel/__init__.py`,
  `panel/texts.py`): the section's row is the list "draw_order". Blender: `ui.RIDGE_PT_draw_order` draws it with
  `lists.draw`, `list_ops` moves it, `ops.RIDGE_OT_draw_order_move` is gone. QGIS: `dock.py` makes a `RidgeList`
  of `list_providers._DrawOrder` (no +, no bin), and its own rows of buttons are gone.
- **Follow the Layers panel** (QGIS; `layers.follows_layers_panel`, `set_follows_layers_panel`,
  `dock.set_draw_order_follow`, `show_draw_order`): a checkbox over the list; on, no custom layer order is set.

- **Clearing's Labels** (`clearing.labels_shown`, `set_labels_shown`; `profile.py` ClearingLabelsOff;
  `clearingservice`; the section's row "slot:clearing_labels"): Blender `ops.RIDGE_OT_clearing_labels`, drawn in
  `ui.RIDGE_PT_clearing`, read by `solar_view.labels_to_draw`; QGIS `dock.set_clearing_labels`,
  `layers.clearing_labels_now`.
- **The hang saving in QGIS**: not found. The file sent has "Started: Save" and "Saved" 92 seconds apart and
  nothing between. `refresh._step` now says and times each step of Refresh after the terrain;
  `qgis/ridge_qgis/session.py` says a save's own steps; `log.HANG_S` is 30 seconds.

## Decisions

- **Following the Layers panel is all or nothing**: Ridge's lines and mask are not put on top either. Turned
  down: following for the major kinds only (two orders at once would be hard to read).
- **The list has no +, bin or rename**: its rows are Ridge's own kinds. The bin's refusal is a ValueError with
  its words, as the standard asks.
- **Blender**: Point clouds is a row there too (one list in both apps) though it changes nothing drawn in three
  dimensions.

## Tested

- Added: core `test_draworder.py` (two tests: the kind and an older kept order; the list), QGIS
  `test_10548_qgis.py` (a point cloud's layer between the hardscape and the terrain, moved with its row; the
  switch). Changed to the list's arrows: `qgis/tests/test_cad_qgis.py`, `blender/tests/test_071_blender.py`,
  `core/tests/test_listkinds.py` (twenty-one lists).
- Added: core `test_10548.py` (the labels setting; Refresh's late steps in the diagnostics file); the labels
  switched off and on in `blender/tests/test_093_blender.py` and `qgis/tests/test_clearing_qgis.py`.
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: a real QGIS or Blender window (the list's look, the greyed list); a Mac; a real point cloud's
  layer in QGIS (a layer with its role stands for it in the test).

## Open

- The hang when saving in QGIS: cause not known. A hardscape's options were changed just before; the next file
  will say which step it is in.

- Polygons that hide parts of a point cloud (asked 261224): the next build.
