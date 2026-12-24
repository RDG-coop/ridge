# 0.105.45: what is switched off is never read as moved; Esc; QGIS draw order and plan; lines to move; solar access seen

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/46
- **Ridge version it starts from**: 0.105.44

## Asked for

Fen, testing 0.105.44 on a Mac (Blender 5.3.1, QGIS 4.4):

- "Just had a crazy error in Blender ... It just reproduced tons of copies of the building all over. It was when
  the section was on, appears it did something similar to the trees. Can you look into this, and make sure its
  fixed for all objects?" (the panel: "Edits not refreshed: 51 buildings moved"); "it seems to be doing something
  almost the same as when the trees were all stacked up".
- "hitting ESC doesnt reliably take the action the 'All Sections' does ... very non-responsive and sometimes only
  works after hitting it a few times. In QGIS it seems to only work when the mouse is over the viewport, not when
  the mouse is over the panel. It should work in both apps no matter where the mouse/cursor is, quickly and
  immediately."
- "when QGIS starts, it starts with the '?' instead of the cursor, and hitting escape doesnt get rid of it."
- "I added an ortho image below the full layer stack in QGIS, but for some reason all of ridge draws below it,
  even with the ortho being at the bottom ... Id like to be able to work over the ortho."
- "In QGIS, turning on the plan no longer shows the floor plan of the building?"
- "It would be great if dimensions were based on an actual line that shows up in blender, and that can be TAB
  edited to change its location and size after the dimension is created. The line should have a transparent line
  type so you cant see it. Similarly for leaders, they need to be able to be clickable and move the arrow head and
  the text location independently ... the arrow head tip, the elbow where the arrow line meets the leader and the
  text location independently."
- "Under solar secondary... the line that I was looking for was the one on the ground, not the solar banana. Just
  a second rail preview type line on the ground showing the second option. Might as well keep the banana as a
  separate toggle since its already built."
- Solar access at 80%: "the clearing shrinks considerably, and the solar banana gets bigger. Can you explain how
  to interpret the solar banana and whats cleared in this context?"; of drawing the banana by energy, "that would
  be amazing"; "Would it be possible to preview the trees by every 10% ... Or maybe showing that gradation in
  preview rail lines of different colors?"

## Done

**Blender: what is switched off in the view is never read as moved.** Blender works out `matrix_world` only for
what is shown. An object switched off in the viewport comes back from a .blend opened again, and from Undo, with
no world matrix (its place, turn and size are kept): a test holds this to Blender itself. A section's cut switches
off the original of everything it slices, so after the .blend was opened again every such building read as
standing on the project's origin, and Refresh moved it there.
- `view.world_of(obj)`: the world matrix from the object's own settings and its parent's. `view.switched_off`,
  `view.settle_switched_off()`: every switched-off object given the matrix its settings say; called when a .blend
  is opened (`__init__._on_load_post`), after Undo and Redo (`undo.after`), before edits are read
  (`EditsMixin._diff`) and before a cut is made (`section_solid`).
- The readers of an edit use `world_of`: `scan_view` (`moved`, `carry_unseen`, `take_copies`, `_world`),
  `edits._splines` and the Bezier handles, `section_solid` (the copies, the ghosts, `carry_moves`).
- `section_solid.AT` is now the copy's `matrix_basis` (property `ridge_section_basis`), compared by `_same_place`
  (a millionth of its size); `carry_moves` writes nothing while Blender draws and carries later (`_carry_later`).

**Esc.** Blender: `ridge.focus_clear` in the Window keymap (`KEYMAP_OF`, `SPACE_OF`); `ui.redraw_panels` after it.
QGIS: `dock.all_key` an application shortcut on QGIS's window, `_escape`, `_esc_update`; `_hud_by_default` no
longer switches click for options on.

**QGIS.** `layers.lines_on_top`: layers not Ridge's under all of Ridge's are last. `plans.cut_lines`, `_areas`: a
part's closed cut lines as areas with holes; the `plan_cut` layer is MultiLineString with a `rings` field;
`styles.PLAN_FILL`.

**Dimensions and leaders.** Core: `annotate.Placed.handle`, `reshaped`, `Note` params `lx`, `ly`,
`annotateservice.reshape`. Blender: new `note_view.py` (`sync`, `moved`, `pending`, `take_edits`, `show`,
`drop_gone`), called from `display.build_notes`, `edits` (pending, apply), `switches`, `deleted_view`.

**Solar.** `clearing.secondary_shown` (now the ground line), `secondary_banana_shown`, `secondary_asks`,
`secondary_limit`, `secondary_stale`, `limit_round`, `STEPS`, `steps_shown`, `steps_kept`, `step_limits`;
`solarclearing.work_out(secondary=)`, `secondary_limit_now`, `_steps`, `Result.steps`, `SunPath.surface(weights)`;
`clearingservice._secondary_limit`; panel fields `ShowSecondary` (relabelled), `ShowSecondaryBanana`, `ShowSteps`;
properties `ShowSecondaryBanana`, `SecLimit`, `SecFor`, `ShowSteps`; line kinds `solar_secondary_limit`,
`access_step_100/90/80/70`; Blender `display._limit_line`, `solar_view.ENERGY_ALPHA`; QGIS
`styles.CLEARING_LIMITS`.

## Decisions

- **Read from the object's own settings, and put the world matrix back** (both): `world_of` alone would have
  meant changing some ninety reads of `matrix_world`; putting the matrices back alone leaves a read made while
  Blender draws (where nothing may be written) wrong. The readers that decide an edit use `world_of`; the rest are
  covered by `settle_switched_off`.
- **Click for options is not on at start in QGIS.** This reverses 0.79.0 (Fen 261216: "Can we also have the HUD on
  by default?"), on Fen's report of the "?" cursor at start.
- **The dimension's and leader's line is not invisible, but lies on what Ridge draws.** Blender has no wire that is
  both unseen and clickable; the line's points are on the dimension line, the extension lines and the leader, so
  it adds nothing to the picture. A mesh of edges (not a curve): its points are read in Edit Mode as a plan's
  outline is.
- **A moved measured point snaps as a click does**, and is free where it is near nothing; one not moved keeps what
  it is tied to.
- **The steps are lines, not tinted trees**: trees are drawn by species, a tint on them reads poorly. Each step's
  line is drawn tight round its own trees, so a lower step's line is not always wholly inside the next.
- **The Secondary is in hours of sun**, whatever the clearing's own measure.
- Turned down: reading "moved by hand" from a flag set by an operator (a move by G has none to hook).

## Tested

- Core: `core/tests/test_10545.py` (the Secondary's line; a dimension's and a leader's line moved; the steps of
  solar access; the banana's energy), `test_10540.py` updated.
- QGIS: `qgis/tests/test_10545_qgis.py` (a layer under Ridge with Terrain at the top of the draw order, failing
  before; click for options off at start and Esc; a ring of walls as one part filled round its rooms).
- Blender: `blender/tests/test_10545_blender.py` (a skewed original cut three times: not moved; a part switched off
  with no world matrix: not read as moved, put back; Blender keeps no world matrix for what is switched off; a
  dimension's and a leader's line moved, a point deleted, the line deleted; the limits' lines and the banana's
  strengths).
- The three suites in full, ruff, `check_docs`, `check_private`: results in the pull request.
- A real Blender window: the solar clearing's lines and banana, and a dimension's line.

**Not tested:** a real QGIS window; a Mac; the project in which the buildings were scattered (its buildings are
not put back by this: it stops it happening). The write refused while Blender draws (`_carry_later`) is not
reproduced by a test: there is no drawing in the test run.

## Open

- A skewed object's cut copy is drawn where its place, turn and size say, which is not quite where the original is
  (Blender cannot hold a skew on an object). Nothing is moved by it now.
- QGIS does not draw the banana by energy (it draws lines only).
- Dimensions and leaders are not moved by a line in QGIS (Place again there, as before).
