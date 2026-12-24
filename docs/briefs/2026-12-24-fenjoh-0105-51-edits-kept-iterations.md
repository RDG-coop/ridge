# 0.105.51: an edit made by hand is never put back by a redraw, and belongs to the iteration it was made in

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/52
- **Ridge version it starts from**: 0.105.50

## Asked for

Fen: "For that next 51 build, could you take a deep look at how the iterations works, and test all the different
systems to make sure its really resilient? I really need to be able to rely on it. It seems like sometimes theres
an issue when I move something, and if I dont refresh, itll revert the move. Or sometimes refreshing seems to
reset the move. Theres still some kinks to work out there."

And, of a solar clearing measured by solar access: "One of the solar studies isnt showing the maroon red line for
the 100%, the others are, just not this one. Am I missing a settings?"

Also asked, not in this build: an Edit button beside each list's bin ("I cant seem to edit hardscapes").

## Done

- **Blender** (`blender/ridge_blender/edits.py` `EditsMixin.keep_edits`, `apply_edits("wait")`; `display.py`
  `build_view`, `_deleted_by_hand`, `_keep_deleted`; `session.py` `keep_edits`): what was edited by hand is
  applied before the view is drawn again.
- **Both apps** (`core/src/ridge_core/hostsession.py` `keep_edits`, `set_state`, `new_state`, `promote`): what
  waits is applied to the iteration shown before another is shown or made.
- **QGIS** (`qgis/ridge_qgis/session.py` `keep_edits`; `dock.py` `_keep_edits_before`, `_state_chosen`,
  `_phase_chosen`): the same, in place of the refusal.

- **The steps of solar access** (`core/src/ridge_core/solarclearing.py` `_steps`; `clearing.py` `step_limits`,
  `stale`): each step keeps where every one of its trees stands; its line is drawn from them.

## Decisions

- **Applied at the next drawing, not remembered across it**: one rule for every kind of edit. Remembering each
  kind (a dozen, each in its own module) leaves the next kind added to be forgotten.
- **Two things still wait for Refresh**: a list's row whose drawing was deleted in the view (Ridge's own
  removals must never be read as the person's; its drawing is held out of the view meanwhile), and what was
  dragged out of Ridge's tree (Refresh asks what to do with it).
- **Never from a view not drawn whole, never inside a Refresh.** The second was found by the test: an object
  added by Refresh was read as new again by the drawing inside that Refresh, and added twice. QGIS alike: its
  layers still show an edit just applied until they are drawn again (`_edits_applied`); the full suite found a
  TIN's break applied twice when an iteration was made straight after.
- **The terrain is not graded again by a redraw**: an Area moved is in the project at once; its grading is
  Refresh's, as before.
- This changes 0.105.39's and 0.105.47's "nothing is applied before Refresh" for all but the two above.

## Tested

- Added: `blender/tests/test_10551_blender.py` (a plant, an entourage object and an Area moved in an iteration,
  the view drawn again: still moved, in the project, in that iteration only; a move, then another iteration
  shown; a move in Base, then an iteration made; what is dragged out of the tree is not removed);
  `qgis/tests/test_10551_qgis.py` (a move, then Base shown; a move in Base, then an iteration made).
- Added: `core/tests/test_10551.py` (a step's line is the same whatever the clearing lists; steps kept without
  places are worked out again).
- Changed to the new rule: `blender/tests/test_10547_blender.py`, `test_090_blender.py`, `test_blender.py`
  (switching iteration with an edit waiting), `test_10539_blender.py`.
- Tried in QGIS without a window, as described in the changelog: every editable kind moved in an iteration,
  with eight other actions between the move and the Refresh. Nothing found there.
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: real windows; a Mac; in Blender, one by one: a TIN's inputs, a pond's and a planting area's
  outline, a plan's and a work area's (they go through the same `apply_edits`); Bonsai mode.

## Open

- The Edit button on every list.
- A clearing's outline moved in Blender is not counted with the edits waiting (it is taken at Refresh, and a
  redraw leaves it where it was put): seen in passing, not changed.
