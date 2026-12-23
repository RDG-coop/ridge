# 0.105.28: QGIS Rasters draped on the ground; Over hardscape clearings (experimental)

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.27

## Asked for

Fen: "One other feature ... raster context ... draped on the terrain? ... say in Context theres another carrot menu
after QGIS called QGIS Rasters"; agreed: linked, rendered to an image in Ridge Files, a QGIS Rasters caret under
Context, draped in Blender. And Over hardscape clearing, experimental: "one clearing following the hardscape with
a buffer (5 ft default), a list with a checkbox and buffer per piece; for Solar each piece gets its own sun and
banana, with the limits merged".

## Done

See `docs/CHANGELOG.md`, 0.105.28. Files: `ctxrasters.py` (new), `hostsession.py`, `profile.py`, `panel/layout.py`,
`panel/texts.py`, `panel/__init__.py`, `clearing.py`, `clearingservice.py`, `listkinds.py`; Blender
`raster_view.py` (new), `display.py`, `ops.py`, `ui.py`, `session.py`, `list_ops.py`; QGIS `dock.py`,
`list_providers.py`; `AGENTS.md` (the two new modules).

## Decisions

- A raster is QGIS's picture of it, never data Ridge reads: GDAL is not in what Blender loads, and a web map has
  no file to read. The picture is over the part of the site the layer covers, 4,096 pixels on its longer side.
- QGIS Rasters is not one of the standard lists: it is a few rows each app draws (a checkbox a layer in QGIS; a
  name, an eye and a bin in Blender). Moving it into `listkinds` is open.
- Over hardscape is one clearing a hardscape. Asked for: one clearing with a list of pieces inside it. A
  clearing's outline is one polygon in every part of Ridge (the solar banana, the holds, the states, the lists),
  so a clearing a piece works everywhere at once; the row's own checkbox and Buffer are the per-piece ones. Not
  done: the limits merged into one line. Fen may want the other form: said in the changelog and the release.
- A hold is checked against its model (a weak reference), not only its id.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added, passing: core `test_ctxrasters.py` (the project's line, the grid), `test_10528_core.py` (a clearing over
each hardscape, its buffer, following it; a hold left behind is not another project's); QGIS `test_cad_qgis.py` (a
raster layer ticked: its picture written and kept, Update pictures, its layer gone, unticked); Blender
`test_071_blender.py` (the draped mesh on the ground, its picture, nothing made again, its eye, its bin). The full
runs: Blender all passed (20 processes); QGIS all but
`test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19); core all but one test of
its own that still named the clearings' three + choices (`test_plantareas.py`), corrected and run alone since. The
drape's change after the look (below) was run in `test_ctxrasters.py` and `test_071_blender.py`, not in a full run.

**Not tested, or not seen:**

- QGIS in a real window; a real aerial photo or a web map layer (the test drapes the made-up site's DEM as a
  raster layer).
- Over hardscape in a real window, and a solar one worked out on a real site.
- Seen in a real Blender window (5.3, Linux), on a copy of Site E with a made-up checker picture: draped at each
  corner's own height it was mostly hidden by rough ground between the corners; draped over the ground round each
  corner, on a finer grid (the change made), it shows on the open ground; plants stand over it, as they should.
  A real aerial photo was not tried.
- A Mac.

## Open

- Vehicles: the next build.
- The limits of clearings that follow hardscape, merged.
