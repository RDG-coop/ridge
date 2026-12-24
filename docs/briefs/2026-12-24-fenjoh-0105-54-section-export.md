# 0.105.54: a section's drawing saved where it is chosen, on a paper chosen, and as a DXF

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/55
- **Ridge version it starts from**: 0.105.53

## Asked for

Fen: "Im noticing that under section, the Section Drawing export was never figured out. Can you make the PDF
export actually work, and also include a button that exports a DXF as well? Can there be a standard paper size
selector for the PDF too? Say all the Arch and Ansi paper sizes?"

## Done

- **The page's sheet** (`core/src/ridge_core/svgpage.py` `PAPERS`, `paper_px`, `paper_label`, `SvgPage.size`,
  `_page_stream`, `pdf_of`; `sectionviews.py` `page`, a section's `paper`).
- **Saved where chosen** (`core/src/ridge_core/sectionservice.py` `drawing_path`, `section_pdf`, `section_dxf`,
  `DRAWINGS`; `qgis/ridge_qgis/list_providers.py` `_ask_where`, `open_pdf`, `export_dxf`;
  `blender/ridge_blender/list_ops.py` `section_export`, `RIDGE_OT_section_export`, `_section_action`).
- **The DXF** (`core/src/ridge_core/cadexport.py` `section_items`, `SECTION_LAYERS`).
- **The panel** (`core/src/ridge_core/panel/__init__.py` the section's fields, `SECTION_PAPERS`;
  `panel/texts.py`): Paper, Export PDF…, Export DXF… under Section drawing.
- The scale bar moved above the drawing (`sectionviews.page`).
- **A hardscape's Phase** (asked while this was built: "I drew a hardscape in Proposed that was supposed to be
  existing"; `core/src/ridge_core/hostsession.py` `phase_field`, `set_phase_of`, `PHASE_KEY`;
  `hardscapeservice.py` `hardscape_options`, `set_hardscape_option`).

- **Scanned trees sized in one step** (`core/src/ridge_core/plantbrowser.py` `set_sizes_now`, `_size_now`;
  `plantlife.py` `prepare(kinds=)`; `fromscan.py` `_sized`): 0.105.53 had made bringing in a scan two thirds
  slower, and GitHub's run of `test_thousands_of_scanned_trees_come_in_quickly` failed on this pull request
  (18.3 s against 15 s). Measured here: 3.7 s on 0.105.52, 6.1 s on 0.105.53, 3.9 s now.

## Decisions

- **The sheet's own size, not a 17 x 11 page scaled**: a scale asked for is true on the sheet; text keeps its
  size in points, as on any drawing.
- **Asked where, each time**, starting at Ridge Files › Drawings: a file the person can find. The temporary
  folder and "Save as from your viewer" are gone.
- **The DXF at true size, lines only**, on its own `RIDGE-SECT-` layers (not the office's plan layers: a
  section is another drawing).
- **`section_items` is in `cadexport`**: `sectionviews` is a layer below it (the layers' test).

## Tested

- Added: `core/tests/test_10554.py`, `qgis/tests/test_10554_qgis.py`, `blender/tests/test_10554_blender.py`;
  `core/tests/test_sectionviews.py` brought to the new fields.
- Made on a copy of Site E and looked at as a PDF: 17 x 11 in fitted, and Arch D at 1 in = 10 ft.
- Full runs: core, QGIS and Blender (the results in the pull request). The first full run failed two older
  section tests that held the earlier buttons (and that the PDF is opened with no window): brought up to date.
  `test_099_qgis.py`'s crop test failed in the full runs: it reads the layer's coordinate system through a
  QGIS lookup that is left stale by a test run before it in the same process (the same on 0.105.53: the new
  tests moved the groups). The system itself is right; the test reads its name now. Two core panel tests
  expected a hardscape's texture last: the Phase choice goes before it.
- **Not tested**: real windows (QGIS's Save dialog, Blender's file browser, the PDF opening after it is saved);
  a Mac; the DXF opened in a CAD program (read back by Ridge's own reader only).

## Open

- Which step of the old export failed for Fen was not seen: if this one fails too, the diagnostics will say.
- The Phase choice for entourage objects; moving an Area or an Alignment to another phase.
- Hatches or fills in the DXF; a title block; several sections on one sheet.
- Point clouds' hidden areas as a list (asked 261224): the next build.
