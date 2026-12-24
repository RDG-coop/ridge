# 0.105.41: an Area builds the retaining wall (and the other pieces) of its cross-section

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #42
- **Ridge version it starts from**: 0.105.40

## Asked for

Fen 261223: "Here's a weird one too. I have an Area that has a cross section called 'Retaining wall patio'
assigned to it. That cross section has a two foot retaining wall. But that retaining wall doesnt show up in the
actual grading after refresh?" Told that an Area took its cross-section's slopes only (0.105.39 says so in its
options): "ok please build, fine for that to be a separate build".

## Done

- `core/src/ridge_core/grading.py`: `Design._edge_pieces` (`ring`, `edge`, `core`, the grown `region`),
  `Design.base_z` (a point in the band: the Area's height at its edge plus the pieces'), `_core_z`,
  `_wall_signer` (an Area's edge as its line), `section_lines` (the Area's own edge and each piece's line),
  `area_pieces_built` in place of `area_pieces_unused`.
- `core/src/ridge_core/rails.py`: `exact_tile` takes the inner lines as break lines for an Area with pieces too.
- `core/src/ridge_core/retaining.py`: `AREA_SIDE`, `_found`, `walls`, `rows`, `all_walls` for Areas.
- `core/src/ridge_core/hardscape.py`: a paving that follows an Area takes `Design.core`.
- `core/src/ridge_core/panel/__init__.py`: a wall row's line for an Area ("Round the edge of ...").
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- **The Alignment's code, not a second way.** An Area's edge is a closed line with the pieces on its outside, so
  `sections.region`, `locate`, `cross`, `lines` and the wall's solid are the ones already measured and tested.
  Turned down: a step written into `Design._side` for a wall alone (no curb, shoulder or swale; a second
  definition of where a wall stands).
- **Outside the outline.** The Area drawn keeps its size; what is added lies beyond it, as the bench does.
- **Where the ring starts**: the middle of its longest side, so the two ends of the line meet straight and
  `sections.region` (which squares off an open line's ends) leaves no notch at a corner.
- **A paving that follows the Area reads `core`**: a patio's paving does not run under its wall.
- **Existing projects**: an Area whose cross-section already had pieces changes at its next Refresh. That is what
  was asked for; the changelog says it.
- **Proposed for `docs/DECISIONS.md`**: the row of 261223 for 0.105.41.

## Tested

- Added: `core/tests/test_10541.py` (5: a wall in fill; a wall lower than the fill; Cut and fill in cut, and Cut
  only; the terrain written and the rails; a curb and a shoulder, and a second Refresh writing nothing),
  `blender/tests/test_10541_blender.py` (1), `qgis/tests/test_10541_qgis.py` (1). Changed:
  `core/tests/test_10539.py` (the note).
- Full runs on this build's code: core all passed (the wall row's wording put back for an Alignment after the first
  run, then the whole suite again); QGIS all passed (214 s); Blender all passed (254 s).
- **In a real Blender 5.3 window**: a patio 3 ft above the ground with a 4 ft wall in its cross-section, after
  Refresh: level to its edge, the wall standing round it with its cap, sharp corners, the ground beyond; its row
  "A2 Retaining wall 1 (edge)" in the Hardscape list.
- **Not tested**: a real QGIS window (none here); a Mac. Not measured on a real site: no project here has an Area
  with a walled cross-section. `tools/wall_bench.py` measures the Retaining Wall operation, which this does not
  touch, and was not run. An Area whose outline has a hole, or that crosses itself, was not tried.

## Open

- A swale round an Area was not tested by itself (the same code path as a curb and a shoulder: points of the
  cross-section).
- The pieces of an Area cannot change along its edge (an Alignment's change by station): one cross-section, all
  the way round. If that is wanted, an Area's edge would need stations.
