# 0.105.20: the solar banana worked out clean, colored by month, cut by sections

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code (the maintainers' Claude, on Fen's PC)
- **Pull request**: #21
- **Ridge version it starts from**: 0.105.19

## Asked for

Fen, 261222, testing 0.105.19 on Site E in Blender, with pictures:

- "it looks like the mesh for the banana could be cleaned up, right now it looks blocky, ideally it should be cleanly
  fit between the wireframe of the actual data. Dont want any residue."
- "The mesh shows the full clearings areas worth, but the linework for the banana only shows from the middle. Could
  we have the linework and the mesh be the same, but in terms of the lines that go up, keep them simplified so it
  doesnt get really messy?"
- "In sections, work areas, etc coudl the banana mesh be cut too? Right now the lines do which is great."
- "could you make the color of the mesh gradiate from Yellow for the summer solstice to blue for the winter solstice
  ... maybe just month by month, and lets put an 'advanced tab' under clearing where these colors and the label sizes
  can be changed. Also put the banana reach there too." And: "Can you have an input that makes the labels bigger?"
- "Let make the solar banana reach 750 feet by default."
- "proceed to build the zips and release."

## Done

- **The banana's shape is worked out** (`solarclearing.SunPath.surface`): a far face over the sun's directions (the
  outline's hull corner farthest along each, plus the reach), sides along the edge of the directions, and rims
  between. No grid. Its lines (`banana`) are points of it: the arcs and hour lines on the far face, six lines up
  the sides that end on an arc, the far face's two edges. QGIS's flat banana (`banana_plan`) uses the same far face.
- **Colored by month**, summer color to winter color (`season`, `month_colour`), Blender a material a month
  (`solar_view._colour_by_month`), QGIS each month's line (`styles.style_solar_banana`, version 2).
- **Advanced (Clearing)** in both apps (`panel`): Banana reach, Summer color, Winter color, Label size; the colors
  and size kept with the clearing (`clearing.banana_style`, `set_banana_style`; `profile`), display only.
- **Banana reach 750 ft unless set** (`REACH_DEFAULT_FT`; `RULE` 3, so clearings are worked out again).
- **Sections, plans and work areas cut the banana** in Blender (`section_view.CUT_KINDS`), no outline round its cut
  (`section_solid.UNOUTLINED`).
- **QGIS's flat banana's labels** along its lines: round a point, none was ever drawn on the line layer.
- Pull request #19 merged into the branch (main); the documents: CHANGELOG, DECISIONS, ARCHITECTURE (the clearing's
  part), STATUS, DEVELOPMENT ("On Windows": the suites on Fen's PC, in WSL), AGENTS (version).

## Decisions

- The shape is drawn from the outline's convex hull: drawn from the outline itself, a notch makes faces that fold
  into each other. What cuts is still every ray from the outline itself, so in a notch the drawing is a little larger
  than what is cut. Said in the changelog.
- Month by month, not a smooth gradient (as asked), one material a month: Blender's Solid view shows a material's
  color, not a gradient.
- With no hours of sun asked, no banana (nothing is cut then either; it drew every hour the sun was up).

## Tested

- New and changed tests: `core/tests/test_093_core.py` (the clean shape: every point an outline corner or the reach
  from one along a ray; arcs on it; the months' colors; Advanced; the 750 ft default; lines that meet),
  `blender/tests/test_093_blender.py` (a material a month, the label size, a section cutting it),
  `qgis/tests/test_clearing_qgis.py` (the months' colors, the size, the labels along the lines).
- Full run on Fen's PC (WSL Ubuntu 26.04; QGIS 4.2.3 on Python 3.14, bpy 5.3 on Python 3.13, core on 3.12): see the
  pull request for the counts. Three QGIS tests fail on QGIS 4.2, on 0.105.19 alike (`docs/STATUS.md`).
- **Seen in a real window**: Blender 5.3 (Linux), Solid view and Material Preview, the made-up site with a solar
  clearing, and a section through it. QGIS: drawn by QGIS 4.2's own renderer, not in its window (a new QGIS profile
  here stops at its first-start screen).
- **Not tested**: Site E itself; a Mac; Windows' own QGIS and Blender.

## Open

- The three QGIS tests that fail on QGIS 4.2 (`docs/STATUS.md`, "Known, found at 0.105.20").
- A clearing above the ground (draped or free floating), and protected trees: asked for a later build (STATUS).
