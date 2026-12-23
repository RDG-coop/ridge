# 0.105.36: Dimensions and Leaders; Labels named Spot elevations

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.35

## Asked for

Fen 261223: "Can we do a quick build with a few new features: Under Views, can change the name of "Labels" to spot
elevations, and add two more carrot menus under: Dimensions - can you make CAD style dimensions, so that you can
click a first point and second point (at any angle) and it gives you a dimensions line? Ideally if you click a
point on a ridge object, it would stay snapped to that. Leaders - CAD style text labels with leader lines. On both,
please allow the text size to be changed, and the units to be changed (dimesions). Refer to standard CAD features
and build it out, trust your judgement".

## Done

- Core: `annotate.py` (the two kinds, their points, snapping, the distance in words, the lines) and
  `annotateservice.py` (`session.annotations`); `listkinds.Dimensions`, `Leaders`; the panel's two sections,
  fields, items, options and words (`panel/layout.py`, `panel/__init__.py`, `panel/texts.py`); `profile.py`
  (`Ridge_Dimension`, `Ridge_Leader`); `naming.py` (the layers' names); `cadexport.py` (drawn in the DXF; a
  Leaders row; a text's own height and side).
- Blender: `display.build_notes`; `labels.note_marks`, `_fill_notes`, `note_text_places` and their drawing;
  `lists.RIDGE_OT_note_click`, the two + menus, `_NotesApp`; `list_ops` (Place again, Make free); `ui.py` (the two
  panels; the Spot elevations panel no longer repeats its name); `switches.py`.
- QGIS: `layers.load_notes`, `styles.style_notes`, `rect_tool.ClicksTool`, `DimensionTool`, `LeaderTool`,
  `list_providers._Notes`, `_Dimensions`, `_Leaders`, `dock.py`.
- `plans.triangles_of`: a plan's cut through a building part whose faces differ in their number of corners (a
  colleague's project, during this build: "We were just trying to turn on the plan settings in QGIS and got this
  error in windows").
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- Ridge's own annotations, worked out each time (as spot elevations), not IFC's dimension entities and not Blender
  objects (DECISIONS, 261223).
- Text size is a height on the ground. Default 1.5 ft.
- Snaps to: a vertex of an Area or Alignment (by its id), a plant, a building's outline corner (kept as it lies
  from the outline's middle: it follows a move, not a turn). A station can be followed too (the point's settings
  allow it) but nothing offers it yet.
- A dimension measures in plan.
- The section's key stays `labels`; only its title changed.
- In QGIS the two layers are display only; a dimension is changed in its settings or placed again.

## Tested

- Added: core `test_10536.py` (the Views tab; a distance in every unit; a dimension at an angle, horizontal and
  vertical, its line, extension lines, ends and text; snapping to an Area's vertex and a plant, following them, a
  deleted plant said, Make free; a building's corner followed when the building moves; a leader and its text
  following a moved corner; a plan cutting a building part of
  mixed faces) and `test_cadexport.py` (both in the DXF); Blender `test_10536_blender.py` (drawn over the view,
  each section's switch, options, saved and reopened; the click tool: three clicks, snapping, Enter, Place again);
  QGIS `test_10536_qgis.py` (lists, layers, style, a rendered picture, nothing redrawn when nothing changed).
  Older tests that list the Views tab's sections, the panels, the lists and the styles were given the new ones.
- Full runs on the commit before the plan fix: core all passed (586 s); Blender all passed (520 s); QGIS all but
  the known `test_text_added_to_a_closed_section_is_not_drawn_over_its_title`. On the final commit: core in full
  again, and every plan test in Blender and QGIS (results in the pull request).
- Seen: QGIS's layers rendered to a picture without a window (the text along its line at its angle, ticks, a
  filled arrowhead, the leader's text beside its landing). A real Blender window (5.3, Linux, the built zip, the
  made-up site): two dimensions snapped to the pad's corners and a leader, from above and tilted (the text
  readable in both, turned with its line); the pad made wider and Refresh: 70'-0" became 105'-0".
- On a copy of the colleague's file (kept outside the repository): 92 building parts have faces of mixed corner
  counts; a plan's cut is worked out with the fix.
- **Not tested**: clicking in a real window in either app (the click tools are tested with made-up clicks);
  Windows; a Mac; Blender 5.2; a real QGIS window; a building's corner followed through a turn (it is not);
  a DXF opened in CAD.

## Open

- Not built: slope distance, chained and baseline dimensions, angles, radii, several lines of text, dragging in
  the view, a preview line while clicking in Blender.
- A building's corner is not followed when the building is turned.
