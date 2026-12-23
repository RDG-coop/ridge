# 0.105.34: each Area and Alignment an object of its own in Blender

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #35
- **Ridge version it starts from**: 0.105.33

## Asked for

Fen: "In a next build can you tackle these...

* A line that goes back to where it was in a new design state
* The Bezier Alignment that goes straight at Refresh
* Settings resetting and pavings coming loose in a new state
* Why your first Save from QGIS didn't write the latitude
* Each Area as its own object in Blender (gizmo on each one)

Please build and move onto this testing and deliver without any prompts. unless you have questions"

## Done

See `docs/CHANGELOG.md`, 0.105.34. Files: Blender `display.py` (`_line_objects`, `_line_curve`,
`new_line_object`, `build_grading_lines`), `edits.py` (`_grading_changes`, `_line_objects`, `edited_lines`),
`list_ops.py` (`_start_line`), `draw_tool.py`, `lists.py` (a list pick selects the object); QGIS `session.py`
(`_latlon_kept`); `AGENTS.md`, `docs/ARCHITECTURE.md`.

Of the five: the fifth is built; the third is answered by it and held by a test; the fourth is closed off without
its cause being known; the first two are still not reproduced.

## Decisions

- An object each, its id on it, rather than making the comparing of curves cleverer. The comparing was where
  every one of these faults could come from, and an id read is not a guess. This ends RDG's own request of 0.8.6
  (all Areas one object, like a shapefile), in Fen's words asking for the other.
- The objects stay directly in Terrain + Grading (not in a folder of their own): what finds them there, and the
  section's switch, go on working, and the Outliner shows them by id and name.
- A copy of an Area's object carries its id. The object Ridge drew for that id is the Area; the copy is a new
  one. Turned down: taking the copy's id off when it is made (Blender tells nobody of a duplicate).
- An object started with + is marked until a Refresh applies it, so that a redraw in between leaves it alone and
  the old shared object of a .blend saved before (which has no mark and no id) is taken away.
- The Targets are left as one object: nobody asked, and they are the last user of `bundles`. Open below.
- The latitude: nothing found, so the fix is a check after the Save rather than a change to the merge.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added or rewritten: Blender `test_blender.py::test_each_area_and_alignment_is_an_object_of_its_own` (in place of
the test of the 0.8.6 rule: an object each with its id and origin; + adds one; an Area moved ten times its size is
itself, with its settings; a copy is a new Area; deleting an object deletes its Area; the list selects it),
`test_iteration_edit_blender.py` (in a new iteration an Area and an Alignment with a paving each, moved further
than their size, twice: ids, settings and pavings kept, the Base as it was); QGIS `test_10534_qgis.py` (a Save
that lost the latitude: written again, said; one that kept it: saved once). The earlier tests of a line moved and
curved in an iteration and of a Bezier (0.105.31, 0.105.32) pass on the new structure unchanged.

The full runs are in the pull request.

**Seen in a real Blender window** (5.3, Linux), on the made-up site, with the add-on built from this branch: the
pad is one object ("A1 House pad"); + Area and + Alignment each made an object of its own, which Refresh turned
into "A2" and "L1" with their ids on them; with A2 picked the gizmo is on its own middle; A2 moved in Object Mode
and refreshed kept all three ids. That look found the new lines named "New Area" and "New Alignment": they are
"Area" and "Alignment" again.

**Not tested, or not seen:**

- **The two faults that were never reproduced** (a line going back; a Bezier going straight): nothing here shows
  they are cured.
- A .blend saved by an older Ridge, opened with this one (the old shared objects replaced): the code path is
  there and no test opens such a file.
- Drawing with dimensions into a new Area's object, by hand.
- Many Areas at once (dozens of objects) for speed; a real project.
- A Mac; Windows.

## Open

- A line going back to where it was in a new design state; the Bezier Alignment going straight at Refresh.
- The Targets as objects of their own, so `bundles` can go.
