# 0.105.35: trees stay where they stand under a section's cut; one part of a building taken out

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.34

## Asked for

Fen 261223: "is the ability to delete specific structures elements in one of these upcoming builds?"; "for
structures, when you select them all, their origin is still at the 0,0,0 or maybe just for IFC imports"; "add both
of these building features (origin and delete only a part) to the next build. If an IFC is refreshed, that portion
of the IFC should stay deleted". Then, with a colleague's project file, a screenshot and QGIS diagnostics: "in QGIS
were getting this strange object on the Plantings layer ... almost looks like all the plant sizes are overlaid on
this crazy concentric plant. Can you look into?"

## Done

- **The concentric plant.** In the file 648 of 693 scanned trees stood on the project's origin. The cause is in
  Blender: `edits.plant_where` took the middle of `bound_box` for a plant's place when it lay off the origin, and
  `bound_box` is the shape after modifiers; the section's cut trims trees with one. Now read from `matrix_basis`
  and the plant's own mesh (only when the mesh is its own); a plant with `hide_viewport` is never read as moved.
  `fromscan._stacked` and `bring_in_trees`: scanned trees sharing a spot are put back where the scan has them.
- **A part of a building taken out**: `structures.remove_part`, `structureservice.remove_parts`/`restore_parts`,
  `linked.remove_parts`/`restore_parts`, `Ridge_LinkedModel.Removed` (`profile.py`); buttons
  `building_remove_part`, `building_restore_parts` (`panel/__init__.py`, `panel/texts.py`; Blender `lists.py`,
  `list_ops.py`; QGIS `list_providers.py`, where the first says parts are picked in Blender). Blender
  `scan_view.removed`, `take_removed`: a part's object deleted is the same, at Refresh.
- **A building's origin** (Blender, `scan_view.py`): `AT`, set in `show` for a linked model's parts and in
  `_draw_joined` for a scanned building; `moved` measures from it.
- **QGIS on Windows**: `project_events.saved_at` (the hour without "%-I").
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- A linked model's removed parts are the project's, not a design state's (as its place and hidden layers are).
- A part in this file: deleted in a Base, hidden in an iteration.
- Bringing trees in again puts stacked trees back: an exception to "never undoes what was changed here", because
  two trees on one spot is never a person's choice. Turned down: a repair at opening (it would move things without
  being asked, and without the scan there is nowhere to put them).
- QGIS has no picking of a building's parts (it draws outlines): the button there says so.

## Tested

RESULTS

## Open

- The exact path by which the colleague's trees went to the origin itself (rather than beside where they stood)
  was not reproduced; the reading that caused both is gone. Blender's own diagnostics from that computer would show.
- `section_view.hide_outside` and `work_area.apply` still read a plant's `matrix_world` to decide what is outside;
  that decides only what is shown.
