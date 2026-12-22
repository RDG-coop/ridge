# The outside review of 0.102.0: Fen's answers and the plan

- **Date**: 2026-12-20
- **Author**: fenjoh, with Claude Code (the maintainers' instance)
- **Pull request**: none (the decisions and the plan; the work follows in 0.104.x)
- **Ridge version it starts from**: 0.103.0

The review: `docs/briefs/2026-12-20-claude-outside-review-0.102.md` (an outside instance; R1 to R9). Its matching
brief for Ridge Points (P1 to P6) is in Ridge Points' own repository.

## Checked by the maintainers' instance

- Finding 6 is right: `fromscan.CLOUD_SUFFIXES` still names `_points.copc.laz` and `_pcc.copc.laz`; nothing in Ridge
  finds Ridge Points' clouds as named since 0.8.7.5 (`…_classified.copc.laz`, `…_scan_final.copc.laz`). Show scanned
  trees as Points finds no cloud for a current run.
- The sizes hold (`hostsession.py` 7,454 lines, `panel.py` 6,626, QGIS `dock.py` 10,251, Blender `lists.py` 7,163
  with 244 `key == "…"` branches); the only workflow is the IFC merge's; `regrade.LAST_FINISH` is keyed by
  `id(project)`.
- R4 is partly done already: Blender makes its option properties from `panel.FIELDS`.
- Wind (0.103.0) was already built when the review came; it follows the review's shape (the standard list, the logic
  in the core, results in the cache folder), so it ships as it is and the foundation work comes next.

## Fen's answers (261220)

- **Order**: "ship 0.103.0 then make 104 the reviewers foundation. Can be 104 or a few in a row, 104.1, 104.2 etc".
- **Checks on GitHub (R1)**: Fen understood the account didn't support the tests. They were the QGIS and Blender
  suites (40 minutes and more a run). A Linux job of the core suite, `ruff` and `check_docs` (about 5 minutes), run
  only on pull requests and by hand, fits the free minutes; with a spending limit of $0, it pauses rather than
  charges. QGIS, Blender and the Mac stay with the maintainers' full run.
- **A stand of trees (R6)**: for scanned trees only (Ridge Points'); trees placed by hand stay plants. Fen: "So long
  as it works the same, thats fine for me". Built last, after the quick plant wins, measured before it is decided.
  It must keep what Fen does with scans (261220: "Id expect Ill have to delete a number of those trees in an area to
  place new accurate trees, as the scans trees categorized are approximate"): scanned trees picked in the view or the
  map, or inside an outline drawn, removed as plants are now (one Undo brings them back), and new trees placed among
  them; tested in both apps before the stand is used.
- **Derived terrain at Save (R7)**: Fen 261220: "only write the file on save? I think that makes sense". Agreed: a
  Refresh keeps the graded ground in Ridge's cache; Save writes it into the IFC, so a saved file is whole. What is
  authored goes into the IFC as now. First step: operations' results on disk; then the tiles written at Save.
- **Panel gaps**: the proposal below, but no Project section (Fen: "this can just be under General"). Utilities and
  drainage pipes, irrigation, lighting, quantities and cost: out of scope for now (Fen 261220).

## The plan

- **0.104.0, safety nets**: the 5-minute GitHub check (R1); `log.caught`'s strict mode in all three suites (R1);
  `test_082_core.py` skips without the site (R1); Ridge Points' current file names (R2, then contract 6 with P1, P2);
  the layer test with today's violations allowed and only shrinking (R3); `regrade.LAST_FINISH` and the like off
  `id(project)`.
- **Also in 0.104.0**: `ARCHITECTURE.md` swept whole (the summary's "where it stands", §14's Undo, §4.1's modules, the
  doubly numbered sections), and `check_docs.py` made to catch a doubly numbered section and a module the map or §4.1
  lacks, so the documents stay current beyond the parts each build touches.
- **0.104.1, speed**: the graded tiles written into the IFC at Save, after the results on disk; the plant quick wins (R6: `redrape` in one call, `status_in` once a draw, `plants()`
  remembered, QGIS's symbols as geometry), each measured before and after; operations' results on disk (R7, first
  step; also the slow first Refresh after Crop project).
- **0.104.2, the panel**: Check project (the IFC as buildingSMART checks it, the profile's types, the sources found,
  nothing pointing at what was deleted, ground waiting for a Refresh; a report, Fix where it is safe); Help (Manual,
  What's new, Shortcuts, Report a problem); General tidied (Point Clouds to Geo; the file, units and coordinate system
  in General itself, with Interface's settings; Import and Exports together at its bottom); and the firm (Fen 261220: "please make the address and
  other info a setting in General"): its name, address, phone, email and website, and the author's name, written
  into every IFC Ridge saves (its organization with its address, the header's organization and author). Kept in the
  office library's folder when there is one, so the office types it once; else on this computer. Empty: nothing
  written. (Built in 0.104.2; Regenerative Design Group stays only as the maker of Ridge in the header's originating
  system, which is who made the software.)
- **0.105.x**: R4 (the lists, a few at a time), R5 (the session composed, Wind's methods first), R8 (one cut, one
  stack of layers), R9 as files are touched; the stand of trees if the measurements say so. Then a fresh review
  repeats the scan and the plants bench.
- **Builds through pull requests** (against rule 1 as it stands): from the first outside contributor's branch on.

## Open

- The review's scan and plants bench: added under `tools/` in 0.104.0, so the next review repeats them.
- **The graded ground at Save, measured first** (0.104.1, with the operations' results on disk): on the test fixture
  (36 tiles; a pad raised, 2 tiles changed) a Refresh took 2.2 s, of which grading 2.1 s and writing the tiles into
  the IFC 0.01 to 0.02 s (about 7 ms a tile; the earthworks 0.1 s). Saving the file took 2 s. So writing at Save
  would save about 7 ms a changed tile at each Refresh: worth it only where a change rewrites hundreds of tiles. To
  measure on Site A (how many tiles a usual change rewrites) before changing where the ground is kept; asked of Fen
  with 0.104.1.

## Where it stands (22 Dec 2026, 0.105.13)

- **R5, the session composed: done as far as it goes.** Thirty-one services (`session.plants`, `session.soils`,
  `session.precision` …), `HostSession` 7,476 lines to about 1,800. What stays on the session is what every part
  shares: the project, the state and phase, the operations, the standard lists' machinery, Undo and Refresh
  (`ContextMixin`, `ListOrderMixin`, `ProjectToolsMixin`, `PhaseOpsMixin`). Its imports are not yet the kernel and
  terrain layers alone (the panel's option views are built there); `dock.py` and `lists.py` are split in 0.105.11.
- **R7: the passes registered** (`regrade.PASSES`: paving's hold, the hardscape's edges, the finish). Graded ground
  written at Save waits for the measurement on Site A (asked of Fen); `wallop.Shape` is split (0.105.12, `wallshape.py`; the same heights on 13
  made-up walls before and after; the wall bench on Site A still owed).
- **R8: one cut** (`viewcut.py`: Work Area, Plan and Section as blocks of planes, Blender applies them). The strata
  registry is not built: today only the soils make a stack in the ground (snow and water have their own solids), so a
  registry would have one user. It comes with the next layer that needs it.
- **R4: seventeen lists on the standard list, and it ends there** (0.105.13: Cross-sections, one test for all of
  them, and the lists that stay their own with why, `ARCHITECTURE` §4.3.1; 0.105.12: Terrain Analysis, Slope classes, linked CAD drawings; 0.105.11: Clearings, Spot elevations, Habitat Pattern, Materials, Soils
  and Structures since 0.105.9). `panel` is a package (0.105.10). `dock.py` and `lists.py` are split (0.105.11:
  `list_providers.py`, `list_ops.py`).
- **R6, the stand of trees: measured, not built.** `tools/plants_bench.py 10000`, Ridge Core alone: placing 10,000
  trees 21.7 s (once, at bring-in); every status 0.24 s; visibility and positions 0.65 s; redraping 9.0 s when
  every tree's ground moved, 0.5 s when none did; 29 IFC entities a tree, 17 MB. The quick wins of 0.104.1 already
  bring the drawing in QGIS to a quarter of a second at 6,500. A stand is a file-format change; by these numbers it
  is not needed yet. For Fen to decide, after he opens Site E (6,521 trees) in both apps on 0.105.x.
- **The scan repeated after R5** (`python tools/layers.py`, 0.105.9 against 0.105.0): upward imports 43 and 43; the
  largest tangle 74 modules in one loop in both; 172 modules. The services moved the session's code apart, but they
  reach each other through the session, so the import graph is as tangled as it was. Untangling it is the next
  structural step: each service given what it needs (the project, the state) rather than the whole session, one at a
  time, the scan run after each.

