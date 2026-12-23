# 0.105.31: a Blender Bezier drawn as arcs in QGIS; a lower clearing no longer takes a solar clearing's trees

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #32
- **Ridge version it starts from**: 0.105.30

## Asked for

Fen: "One note, bezier curves are not working for alignments in Blender. I can edit a curve alignment with Bezier,
but when it refreshes, it fully resets the curve to straight again."; "Re the bezier in Blender, how would this be
handled in QGIS, as I know QGIS doesnt have bezier? Can it be made into arcs which QGIS does handle?"; "please build
everything else first, and do the Beziers as a second build, the beziers arent as important."

And while this build was running: "One important thing for the next build ... When I have a hardscape clearing, and
then turn it off, it appears that the trees cleared by the hardscape then become invisible to the sun clearing, and
therefore arent cleared. Can you roll this into the build thats going now?"

Then: "when terrain operations are toggled off, the alignment is still visible. Shouldnt be"; "Can the phases and
design states carrot menus also both be closed by default when you open the general panel?"

And: "In one iteration, when I moved a structure vertically, the proposed roof clearing area didnt follow, and I
also cant move it up."

And: "Under hardscape, where do I select an assembly for the hardscape?"

And: "Somehow while doing design states with terrain operations and hardscapes, the hardscape for the area paving
got disconnected from the terrain operation" (with diagnostics).

## Done

See `docs/CHANGELOG.md`, 0.105.31. Files: `core/src/ridge_core/arcs.py` (`fit_arcs`, `to_parts(fit=)`, `put_back`,
`fit_for`), `qgis/ridge_qgis/layers.py`, `qgis/ridge_qgis/reconcile.py`; `AGENTS.md`, `docs/ARCHITECTURE.md`.

The first of the two asks, the Alignment going straight at Refresh, is **not fixed: it was not found.**

The clearing: `clearing.py` (`_counted`, used by `removals` and `removals_all`), `solarclearing.py` (`RULE` 4).

The iteration's copy: `clearing.py` (`COPIED`, `NOT_COPIED`); core `test_10531.py` holds the list to every
declared setting of a clearing, so one added later can't be left out again.

The Area that became a new one: `bundles.py` (`match`), `test_bundles.py`.

A hardscape's Assembly: Blender `lists.py` (a choice with no control of its own is a pulldown,
`ridge.pick_choice`), `list_ops.py`; `test_10531_blender.py`.

The switch: Blender `labels.py` (`linear_lines`, `label_points`, `_draw_lines`). The carets: Blender `ui.py`, QGIS
`dock.py`.

## Decisions

- A Bezier stretch is fitted with arcs by halving, each arc through a piece's ends and its middle, until within an
  inch in plan (sixteen arcs a stretch at most). Biarcs with matched tangents were turned down as more than the
  picture needs: within an inch of a smooth curve the tangents differ too little to see, and what is kept is never
  the arcs but the Bezier.
- What QGIS hands back is compared with the arcs it was given, stretch by stretch. Unmoved: the Bezier it was, its
  own points and handles. Moved: the arcs drawn. So a Save in QGIS, or an edit elsewhere on the line, never turns a
  Blender Bezier into arcs.
- A stretch reshaped in QGIS has more points afterwards in Blender (the arcs' ends). Said to Fen before building.
- The Alignment going straight was looked for in seven ways (below) and all seven are kept as tests, so the ways
  that do work stay working.
- While a solar clearing is worked out, every clearing after it in the list is left out of what takes plants
  away, the Area ones too. Only the solar ones were, which is how a lower Area clearing took its trees first. The
  point clouds' part (which points an Area clearing hides) is left as it was: Fen's case is the plants.
- `bundles.match`: with as many lines changed as there were, each is the line it was, in order, however far
  it moved. This turns round a rule the test held ("a spline moved far away is a new one"). What it costs: one
  line deleted and another drawn in the same edit, before a Refresh, is taken for the deleted one moved, and the
  new line has its id and settings. Moving an Area is everyday work and losing its id cuts loose whatever
  follows it; deleting one and drawing another between two Refreshes is rarer, and seen at once. The cause is
  read from Fen's log (the operations' order changed), not reproduced on his file.
- In Blender a choice field with neither a property nor a menu was passed over in silence; that is how a
  hardscape's Assembly, and before it an Alignment's Vehicle, went missing. It is drawn as a pulldown whose items
  are read when it opens. Other kinds of field with no control are still passed over: not looked into here.
- General's two carets have new names (Blender) and a new settings group (QGIS), because each app keeps a
  caret's state by name: one left open under the old name would have stayed open.
- `RULE` raised to 4, so a solar clearing worked out before is worked out again once: its kept trees were chosen
  under the old order.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added: core `test_10531.py` (the arcs within an inch; a line through QGIS's own text form and back, exact; a
stretch reshaped is arcs and the rest its Bezier; a closed outline); QGIS `test_10531_qgis.py` (a Bezier drawn as
CircularStrings of a few points, within an inch of the curve as QGIS itself traces it; exact after a Save and after
moving another point; arcs after an arc's end is dragged; and the two tries with a second session on the same
file); Blender `test_bezier_alignment_blender.py` (the four tries there).

Also core `test_10531.py`: a tree in a solar clearing's sun and inside an Area clearing below it in the list is
the solar clearing's own cut, and stays cut when the lower one is switched off. It fails with the old order (run
once that way: the solar clearing cut nothing).

Blender `test_10531_blender.py`: Terrain Operations off, nothing of an Alignment is seen or drawn over the view,
through a Refresh and a redraw, and all of it is back when on. The carets: `test_056_blender.py`,
`test_stations.py` (QGIS).

The full runs, with the merge tool switched on (the tests that combine two apps' saves had been skipped in the
full runs of the builds before: no `RIDGE_IFCMERGE` was set). The build was added to five times while it ran, so
the suites were run several times; the last of each:

- QGIS, on the commit before the last change (which is to `bundles.py`, a part of the core QGIS does not use, and
  its test): all but `test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19).
- Core and Blender, on the last code commit: their results are in the pull request. Before that last change both
  passed in full (core 574 s, Blender 397 s).

**The seven tries at the Alignment going straight**, each keeping the curve:

1. Blender: a two-point Alignment set to Bezier in Edit Mode, a handle pulled, Refresh twice.
2. The same, with Refresh pressed while still in Edit Mode.
3. Five vertices with corners, automatic handles.
4. Heights "Project to terrain" (Fen's setting).
5. A second session on the same file saves the Bezier; QGIS, open with the line as it was, saves; the second saves
   again (the merge tool used).
6. A line first drawn in QGIS; made a Bezier and a point moved from a second session; QGIS refreshes, saves,
   reloads, saves.
7. The same line read back from the file after each of those.

What is known of Fen's case: Blender 5.3.1 on a Mac, QGIS open on the same project, Heights projected to terrain,
no stations; the file he sent afterwards holds the Alignment with four points and no handles.

**Not tested, or not seen:**

- Nothing of this build was looked at in a real window: the arcs in QGIS, the Assembly pulldown, the carets,
  Terrain Operations off, a clearing following a building in an iteration. Tests only.

- The arcs in a real QGIS window: how they look, and dragging an arc's end with the vertex tool by hand.
- A Bezier on a real project sent Blender to QGIS and back by a person.
- A Mac.

## Open

- How Fen drew the Alignment and made it a Bezier (asked), to find the straightening.
