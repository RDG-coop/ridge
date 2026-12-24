# 0.105.53: grading faster, Edit on more lists, Tab, an existing tree's size, models linked from Ridge Files

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/54
- **Ridge version it starts from**: 0.105.52

## Asked for

Fen, of Site E: "IM still getting very long grading refresh times in that file in .51"; "thats a important piece
of work. Ill wait on .53". "howabout just an 'edit' icon next to the trash on the right side above each list";
"can you unlock all the layers in QGIS that dont need to be locked?"; "Nothing should ever open the vertex
editor by default"; "if the 'Tab' in QGIS could toggle edit mode more reliably, that would be amazing". Of
existing trees: "often I dont know the age of the trees ... age the tree to the relative proportion of its
mature size". Of plant models: "linked from disk is the move, and by disk I mean the Ridge Files folder that
comes with each project". "Under 'where graded over', the default should be 'hold its ground (a step)'".

## Done

- **Grading** (`core/src/ridge_core/util.py` `along`; `sections.py` `locate`; `armature.py` `heights_along`;
  `sampling.py` `TinSampler`): the same points located along the same line once; each triangle's own numbers
  worked out once.
- **QGIS's Refresh** (`qgis/ridge_qgis/reconcile.py` `_GroundWhenAsked`, `apply_edits`): a grading edit is
  regraded by Refresh's own step.
- **Edit** (`core/src/ridge_core/panel/__init__.py` `EDIT_LISTS`; `hostsession.py` `edit_target`;
  `qgis/ridge_qgis/panel_qt.py` `EDIT_ROLES`, `edit_current`, `edit_feature`; `blender/ridge_blender/list_ops.py`
  `editable_object`, `RIDGE_OT_list_edit`).
- **Tab and the vertex tool** (`qgis/ridge_qgis/dock.py` `_install_tab`, `_tab_pressed`, `_tab_is_for_editing`,
  `toggle_editing`; `list_providers.py` the operations' `edit`).
- **An existing plant's size** (`core/src/ridge_core/plantlife.py` `age_for_height`; `plantbrowser.py`
  `plant_fields`, `set_size_now`, `set_plant_value`).
- **Sized by hand** (`blender/ridge_blender/plant_looks.py` `DRAWN`, `resized`, `resized_by_hand`, `apply_life`;
  `edits.py` `_diff`, `_take_sizes`), **scanned trees** (`core/src/ridge_core/fromscan.py` `_sized`), **marked
  Existing** (`plantservice.py` `set_plant_status`).
- **A hardscape's own outline in QGIS** (`core/src/ridge_core/hardscape.py` `own_outline`;
  `qgis/ridge_qgis/layers.py` `load_hardscape`; `reconcile.py` `_apply_hardscape_edits`).
- **Models** (`blender/ridge_blender/props.py` `ridge_models_offload`; `__init__.py` the save step; the hover
  text in `panel/texts.py`).
- **A new paving** (`core/src/ridge_core/hardscape.py` `NEW_HOLD`, `add`).

## Decisions

- **Only changes that give the same ground to the last bit.** The profile's other large parts (an Alignment's
  other legs, the daylight's samples of the ground, meshing once) would need a change to what is worked out.
- **The QGIS regrade moved, not removed**: it shows progress and its times, and the window answers.
- **A paving that follows something edits that thing**, with a line saying so, in place of a lock that says
  nothing.
- **Tab is passed on** when the mouse is not over the map or a field is being typed in.
- **A scale made by hand is told from Ridge's own** by the size Ridge wrote on the object when it drew it; only
  an existing plant's is taken (Fen: an existing phase's plants are "not planted but inherited").
- **Exact on the date shown**, not at the first phase: what is on screen is what was sized.
- **Scanned trees grow** (Fen's answer): at the first phase they are the scan's size, as before; later they are
  taller, which later phases' clearings and solar access will see.
- **The models' default** also applies to a .blend that never had it switched.
- **The Hardscape layer is unlocked only while an own-outline Area hardscape is drawn**; a change to any other
  feature in it is said and undone by the redraw. Soil units and test pits stay locked: nothing applies an edit
  of them yet. Every other locked layer is worked out.

## Tested

- Added: `core/tests/test_10553.py`, `qgis/tests/test_10553_qgis.py`, `blender/tests/test_10553_blender.py`.
- Measured on a copy of Site E, old code against new, the ground fingerprinted both times (the changelog).
- Full runs: core, QGIS and Blender (the results in the pull request). The first full run failed two older
  tests that held the earlier defaults (`test_089_core.py`: a new paving held by a wall;
  `test_model_share_blender.py`: a saved .blend holds its models): brought to the new ones, and run again.
- Looked at in a real window on the build PC: Tab (a map and two fields; five cases). It found a fault the
  suites could not: a Tab passed on as a key came back to Ridge's shortcut without end. Fixed, looked at again.
- **Not tested**: a Mac; Tab on a Mac; the other changes in real windows; the wall bench (nothing in how a
  tile is built changed); the 16 s of "Checking what changed" in Fen's log was not reproduced.

## Open

- More grading speed needs changes to what is worked out, each measured on Site A, Site E and the wall bench.
- Editing soil units and test pits in QGIS; a line hardscape's own line.
- Point clouds' hidden areas as a list (asked for 261224, for the next build).
