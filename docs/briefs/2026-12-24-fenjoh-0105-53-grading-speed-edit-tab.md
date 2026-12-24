# 0.105.53: grading faster, Edit on more lists, Tab, an existing tree's size, models linked from Ridge Files

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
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
- **Height typed, not a scale read from Blender**: Ridge sizes plant objects itself (growth, the season).
- **Scanned trees left as they were**: their measured size is used by the solar clearings.
- **The models' default** also applies to a .blend that never had it switched.
- **Not unlocked**: a hardscape with its own outline, soil units and test pits are the only locked QGIS layers
  that are the person's own shapes; nothing applies an edit of them yet. Every other locked layer is worked out.

## Tested

- Added: `core/tests/test_10553.py`, `qgis/tests/test_10553_qgis.py`, `blender/tests/test_10553_blender.py`.
- Measured on a copy of Site E, old code against new, the ground fingerprinted both times (the changelog).
- Full runs: core, QGIS and Blender (the results in the pull request). The first full run failed two older
  tests that held the earlier defaults (`test_089_core.py`: a new paving held by a wall;
  `test_model_share_blender.py`: a saved .blend holds its models): brought to the new ones, and run again.
- **Not tested**: a Mac; Tab's focus anywhere but what the pull request says; the wall bench (nothing in how a
  tile is built changed); the 16 s of "Checking what changed" in Fen's log was not reproduced.

## Open

- More grading speed needs changes to what is worked out, each measured on Site A, Site E and the wall bench.
- Editing a hardscape's own outline, soil units and test pits in QGIS.
- A size scaled by hand in Blender ("Take its size from the view").
