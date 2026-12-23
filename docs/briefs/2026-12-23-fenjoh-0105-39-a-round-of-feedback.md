# 0.105.39: a round of feedback from two computers

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #40
- **Ridge version it starts from**: 0.105.38

## Asked for

Fen 261223, in a series of notes over a day of work on two projects with a colleague (Blender and QGIS, a Mac
and a Windows computer), each with a screenshot or diagnostics. In his words:

- "I had a 'template' blender file ... its opening the old project somehow ... coming back like a ghost."
- "the textures for the trees didnt come in properly ... Any ideas how to fix, so that it will work on both our
  computers?"
- "the way Ridge draws an outline around buildings includes the entire exterior, like a convex hull ... Outlines
  should be true outlines and shouldnt merge separate objects within a structure"; "no contours below the decks,
  but there are non between them either".
- "there are two full copies of the building offset" (QGIS's Plan); then: "I deleted that buildings import in the
  blender layers, but it must have stayed stored in the IFC somehow".
- "I do a section cut and then under Structures 'select its objects' ... not all of the objects select".
- "even when I make an assembly and refresh, and then go back to a hardscape, that assembly isnt offered in the
  assemblies pulldown."
- "Import > Ridge points ... 'bring in all' button"; "When you delete a ridge object in the blender or QGIS
  outliner, should ridge check in and see if it should delete the related Ridge objects?"; "on the right of
  design states / iterations, can you add little plus mark to add a new iteration right from there? Same for
  phases"; "By default when you make a new iteration, base should always be default"; a copied part of a structure
  "gets confused"; "if you click off of the terrain, say in the Npanel, it should stop".
- "when I close the QGIS carrot in Blender, not all its settings are under the carrot ... QGIS Rasters should be
  its own carrot".
- Blender's "Save 1 modified image(s)" at closing; "somehow two Ridge projects got opened at the same time in
  QGIS?"; "Saving in blender just took forever and I force quit".
- "yes please add the windows and mac tests to github too".
- "I know our diagnostics dont seem to capture python errors, anything we should do to make the diagnostics more
  robust? Should they self delete too after say 3 days".
- "There appears to be trunk data importing with the Ridge Points import ... We dont need this trunk data, so it
  shouldnt come in with the import".
- An Area with a cross-section that holds a retaining wall: "that retaining wall doesnt show up in the actual
  grading after refresh?" (the building of it is 0.105.41; here, the Area says so).

## Done

- **Bonsai's other file.** `blender/ridge_blender/__init__.py` (`_auto_attach` does not follow Bonsai when the
  scene names another project), `session.py` (`bonsai_other_file`, `bonsai_let_go`), `ops.py`
  (`RIDGE_OT_bonsai_let_go`), `ui.py` (General's box and button).
- **A .blend's files on another computer.** `blender/ridge_blender/shared_paths.py` (new: `missing`,
  `found_again`, `kept_relative`), called from `session.open_standalone` and `_on_save_pre`;
  `plant_looks.readable`; `core/src/ridge_core/util.py` (`find_moved` no longer stops above the first folder);
  `list_ops.assembly_section_image` packs its picture.
- **Buildings.** `core/src/ridge_core/fromscan.py` (`plan_shape`, `_parts_outline`: the true union),
  `linked.footprint`; `blender/ridge_blender/section_solid.py` (`stand_ins`, `carry_moves`), `scan_view.py`
  (`carry_unseen`, `is_copy`, `copies`, `take_copies`, `DRAWN_AS`), `list_ops._select_building`;
  `qgis/ridge_qgis/styles.py` (`style_plan_cut` 2: filled).
- **Deleted by hand.** `blender/ridge_blender/deleted_view.py` (new), hooked in `undo.done`, `undo.settle`,
  `display.build_view`, `stage.update`, `edits.pending_edits` and Refresh.
- **The panel.** `core/src/ridge_core/panel/texts.py`, `layout.py` (`scan_all`, `top_new_phase`,
  `top_new_state`, `CARET_HOLDS_OPTIONS`, "Rasters"); Blender `ui.py`, `ops.py` (`RIDGE_OT_new_state` based on
  the Base), `list_ops.py` (`RIDGE_OT_pick_choice` opens `popup_menu`; `choice_rows`, `draw_choices`; Bring in
  all), `lists.py` (`click_in_view`), `draw_tool.py`; QGIS `dock.py` (the two + buttons, Bring in all, the Base
  by default), `layers.py` (`_root_group` by file name, `_merge_group`).
- **An Area's unused pieces.** `core/src/ridge_core/grading.py` (`area_pieces_unused`, a line in its options).
- **Speed.** `grading.Design._other_legs`: each place's distance along the edge from the piece it lies on, and
  pieces that cannot be another leg left out before anything is measured.
- **Diagnostics.** `core/src/ridge_core/log.py` (`KEEP_S` three days, `did`, `hang_watch`, `hang_watched`),
  `hostsession.step`; Blender `undo._wrapped`, `ui._timed_draw`, `session.refresh`, `session.save(progress=)`,
  `ops.RIDGE_OT_save`; QGIS `session.refresh`, `session.persist`, `dock._button`.
- **Trunks.** `fromscan.settings` ("trunks"), `set_settings(trunks=)`, `trunks_shown`, `profile.py`
  (`TreesTrunks`), `scan_view.show_trunks`.
- **A line's width.** `qgis/ridge_qgis/styles.py` (`_in_mm`).
- **No project open.** `blender/ridge_blender/session.py` (`state_items`).
- **Checks.** `.github/workflows/checks.yml` (`core-other-systems`: Windows and a Mac, `continue-on-error`).
- Documents: CHANGELOG, DECISIONS, STATUS (with four backlog items), ARCHITECTURE, the map in AGENTS.md; the
  three version files.

## Decisions

- **Let Bonsai's file go is a button, not done silently**: someone may have loaded that file in Bonsai on
  purpose. Ridge only stops following it.
- **Deleted by hand is applied at Refresh, as a pending edit**: Blender's own Undo can bring the object back
  before anything is taken from the IFC. Six kinds, each with a test; the others are in the backlog, not guessed.
- **The Assembly pulldown is a button and a menu**, not Blender's `operator_menu_enum`: that asks for the choices
  before the button's own values are set, so in a real window it had none. The suite could not see this (a
  stand-in layout): it was found by looking.
- **Trunks: a setting in the IFC with no panel field.** Nobody asked for a switch; the data is kept reachable
  for a scan that needs it. Turned down: deleting the stored trunks from existing files (they are no longer
  drawn, and the next bring-in takes them off).
- **The speed-up is held to the same ground**, not to a tolerance: before and after were compared at every point
  of Site E's graded terrain.
- **The other systems' check is not required yet.** It reports. It becomes required when its runs have been read
  and pass.
- **Proposed for `docs/DECISIONS.md`**: the seven rows of 261223 there.

## Tested

- Added: `core/tests/test_10539.py` (5), `blender/tests/test_10539_blender.py` (12),
  `qgis/tests/test_10539_qgis.py` (5). Changed for what changed: `test_10531_blender.py`, `test_056_blender.py`,
  `test_10536_blender.py`, `test_cad_blender.py`, `test_hud_blender.py`, `test_fromscan_blender.py`,
  `core/tests/test_10537.py`, `test_fromscan.py`, `test_log.py`, `test_structures.py`.
- **Measured** on a copy of Site E (three operations; the Road, 11 points): a regrade of its phase with an empty
  cache, the Road 25.4 s before and 17.8 s after; the terrain's 249,007 points identical (largest difference 0.0).
- Full runs on this build's code: core all passed (436 s); Blender all passed (278 s); QGIS all but the known
  `test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (548 s). A first Blender run, made while the
  other two suites and a Blender window were running, had two groups stopped by the system for memory; run again
  alone, all passed.
- **In a real Blender 5.3 window, with the real Bonsai 0.9.0 installed**: the + beside each pulldown at the top;
  General's "Bonsai also loads template.ifc ..." and its button, after which Bonsai had no file and Ridge still
  had its own; a hardscape's Assembly pulldown open with its three choices; Save reporting progress eleven times
  and the diagnostics holding "Started: Save" and the "Did:" lines. The look also found the iteration pulldown
  raising in the console with no project open (fixed, with a test).
- **Not tested**: a real QGIS window (none here: its tests run QGIS without one; the plan's filled cut was
  rendered to a picture). A Mac and Windows, beyond the core suite GitHub now runs there. Bonsai was given its
  link the way a .blend keeps it (`IfcStore`, `BIMProperties.ifc_file`), not by its Load project command, which
  blocks when run from a script. The hang report was tested with a step made to run on, not with a real hang.
  The found-again pictures were tested with files made by the test, not with the colleague's .blend.

## Open

- **Not found.** Why Blender's pop-up menu key did nothing on the colleague's Windows computer: the key is bound
  the same way on every system and nothing in her diagnostics names it. The add-on's preferences show the key,
  or say it is missing from the keymap; a picture of that would settle it.
- **Not reproduced.** A hardscape's options slow to draw on Site E: 0.1 to 0.25 s the first time on the copy,
  then remembered. Slow draws are logged, so the next diagnostics will name it.
- **Context lines in Blender** are curves (not grease pencil) drawn with the layer's first symbol: its color,
  width and dashes. Widths in points and pixels are now right. A categorized layer's other symbols, a symbol of
  several layers and marker lines are not carried (backlog).
- **In QGIS** a feature deleted from a layer removes its element, as before; a whole Ridge layer removed from
  the Layers panel is put back at the next Refresh. No change was needed there.
- The Road on Site E is still 17.8 s: the rest is spread (reading heights from the ground, 6 s; the finish pass,
  3 s; the cross-section's places, 4 s). A further cut wants its own build and the wall bench.
