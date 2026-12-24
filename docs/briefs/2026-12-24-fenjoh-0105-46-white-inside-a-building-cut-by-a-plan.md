# 0.105.46: the inside of a building cut by a plan is white in QGIS

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/47
- **Ridge version it starts from**: 0.105.45

## Asked for

Fen, testing 0.105.45 on a Mac:

- "is it possible that when buildings are cut with a plan, that anywhere inside the building has the area below it
  blocked out? For IFC buildings from Architects, I would think it would do this because of the floors below the
  plan cut, but in QGIS, I see the terrain below. My goal is to have anywhere thats cut by a plan have a white
  background to block out the terrain below. Thoughts?"
- "When I have an item in entourage, and in Blender delete it from the Collections, it still shows in Ridge. Can
  you make sure all items that are deleted in Blender or QGIS interface are deleted from Ridge too, and
  visa-versa?"

## Done

**The inside of a building under a plan's cut** (`core/src/ridge_core/plans.py`, `qgis/ridge_qgis/styles.py`).
QGIS draws a plan's cut as lines and fills over the terrain's layers; a floor below the cut was never drawn, so
the terrain showed through the rooms. `plans.cut_lines` now gives, first, the kind "inside" (`plans._inside`): for
each building, what its parts at the cut and below it (down to Seen below) cover seen from above, joined with
what the lines of its cut close round, inside the plan's outline. `styles.style_plan_cut` (version 4) draws it
white, with no line, as the category "Inside the buildings"; being the layer's first features it is under what is
cut. Blender cuts the meshes themselves and does not use it.

**The entourage object: nothing changed.** Tried in Blender without a window: an object added to Entourage and
then deleted is counted as an edit waiting ("1 deleted") and removed at Refresh, from the project and from its
list, when deleted plainly, with a section cutting, and in a second iteration. Until Refresh its row stays, as
for every deletion by hand.

## Decisions

- **What is above the cut is not part of the inside**: a roof's eaves reach past the walls, and white would show
  outside them. Only parts that reach down to the cut, and up to its Seen below, count.
- **What the cut's lines close round is added**, because a building from a scan brought in light has walls and no
  floor: nothing below the cut to cover its rooms.
- **Always on, no switch.** Turned down: a checkbox in Plans. One can be added if a plan over the terrain is
  wanted.
- **A courtyard stays open**: it is not inside the building.

Proposed for `docs/DECISIONS.md`: the row of 261224 there.

## Tested

- Added: `core/tests/test_10546.py` (a house of walls, a floor and a wider roof: the inside is the floor, not the
  roof; a shed of four upright faces: the inside is what they close round; Seen below; a plan under a building
  has none), `qgis/tests/test_10546_qgis.py` (the feature is first; its fill; the category is white with no line;
  drawn to a picture over a red layer, the room is white and the ground outside red).
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: a real QGIS window (the layer was drawn to a picture without one, and looked at); a Mac; an
  architect's IFC (parts of very many faces are taken as their hull, as a building's outline is); how long the
  inside takes on a building of thousands of parts.
- The entourage report was not reproduced, so nothing is tested for it.

## Open

- For Fen: after deleting the entourage object, did its row stay after a Refresh, or only until one? And how was
  it deleted (the object, or a collection)?
- The white covers what is under the Plan cut layer in its group (the terrain, contours, Areas); a tree's canopy
  over a building is above it and still shows.
