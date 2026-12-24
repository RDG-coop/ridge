# 0.105.47: what is deleted by hand in Blender stays deleted when the view is drawn again

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/48
- **Ridge version it starts from**: 0.105.46

## Asked for

Fen, testing 0.105.45: "When I have an item in entourage, and in Blender delete it from the Collections, it still
shows in Ridge. Can you make sure all items that are deleted in Blender or QGIS interface are deleted from Ridge
too, and visa-versa?" 0.105.46 could not make it happen and asked whether the row stayed after a Refresh: "Stayed
after Refresh".

## Done

A deletion by hand waits for Refresh and is known only by the object being gone. `build_view` (the season, the
year, an eye, a switch) draws every element again, so the object came back and Refresh had nothing to remove.

`blender/ridge_blender/display.py`: `build_view` reads, before drawing, what was deleted by hand since it last
drew (`_deleted_by_hand`: plants and objects from the session's record of its objects, Areas and Alignments from
theirs, and `deleted_view.deleted` for what stands for a list's item), and after drawing takes those objects out
again with the cut's copies of them (`_keep_deleted`). The session's record still names them, so the edits
waiting count them and Refresh removes them. `session.view_of` (the iteration and phase the view was drawn for;
`session.py`) keeps a deletion from being carried to another iteration or phase.

## Decisions

- **Kept out of the view, not removed from the project at once**: a deletion by hand is an edit like a move,
  applied at Refresh (0.105.39).
- **Not carried to another iteration or phase**: the edit was made in the one shown; shown another before
  Refresh, the object is drawn again and nothing is removed. Turned down: remembering it for the return.
- **QGIS not changed**: a layer with edits waiting is never emptied and filled again there (0.105.38), so a
  deleted feature does not come back before Refresh. Not tried again here.
- "Vice versa" (a row's bin takes the object out of the view) is as it was, and held by the lists' own tests.

## Tested

- Added: `blender/tests/test_10547_blender.py`: an entourage object, a plant, an Area and a section's line
  deleted by hand, the view drawn again twice: still waiting, not drawn; removed at Refresh; another iteration
  shown before Refresh removes nothing. It fails without `_keep_deleted` ("nothing was waiting").
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: a real Blender window or a Mac; Fen's own case (taken to be this from "Stayed after Refresh":
  not confirmed); Targets and a TIN's inputs (read by their own code, not looked at); QGIS.

## Open

- If it still happens for Fen after this: how the object was deleted, and what was clicked between deleting and
  Refresh.
