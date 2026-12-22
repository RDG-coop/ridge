# Status

Where Ridge stands now and what comes next. Kept current at every build by the maintainers. What changed in each
version is in `docs/CHANGELOG.md`.

## Now (20 Dec 2026)

- **0.89.0 and 0.89.1 released by Fen (17 Dec). Built since: 0.90.0** (Holds its ground beside a wall, new
  projects' Terrain Precision, Cumulative meshing, Python errors kept, New context layer, Blender's empty point
  cloud) **0.91.0** (Views, search, the pop-up menu and Click for options in both apps, buildings moved in QGIS) **and
  0.92.0** (a finer band beside the design; baseline contours from the DEM or a context line layer) **0.93.0**
  (Solar Clearing), **0.94.0** (Import an IFC) **0.95.0** (Water and SWMM, snow, photo-real textures), **0.96.0** (the whole site's water, the cut through snow
  and water, Blender materials and the broken-up repeats, the Ridge caret's rows) **0.97.0** (water drawn as
  water, snow on roofs and trees, the season's slider, compound coordinate systems) **0.98.0** (snow and water
  cut as solids, snow on roofs, Refresh works out the water) **0.99.0** (snow on any tree, roofs and paving
  done right, ponds that overflow, 6,500 scanned trees) **and 0.100.0** (Ridge Points light and limited, Crop
  project, Forest, clearings that work on 6,500 trees) **and 0.101.0** (the water as one surface that follows the
  ground) **and 0.102.0** (Ridge Points managed, Forests as lists, every list the same, snow from above, the water
  unbroken) **and 0.103.0** (Wind: NOAA's hourly records, OpenFOAM site studies, comfort, safety, wind chill, the
  plants' exposure) **and 0.104.0** (safety nets: a check on GitHub, strict tests, the code's layers, the plants
  bench; Ridge Points' current cloud names) **and 0.104.1** (plants and their drawing in QGIS ten times quicker,
  operations' results kept between sessions, Ridge Points' contract 6) **and 0.104.2** (the panel: Firm, Help,
  Check project, General tidied) **and 0.105.0** (the session composed, first steps: Wind's and the HUD's parts
  as services) **and 0.105.1** (Working Together, the readout, the timeline and Section Views as services) **and 0.105.2** (the terrain analyses and Planting Areas as services; their properties gathered in one place) **and 0.105.3** (water and snow, Ridge Points and the soils as services) **and 0.105.4** (hardscape and Lib's assemblies and materials as services) **and 0.105.5** (clearings, Habitat Pattern, soil carbon and Structures as services) **and 0.105.6** (plants, the office plant library, linked CAD drawings and Work Areas as services) **and 0.105.7** (Spot elevations, Cross-sections and the Alignments' stations, vertices and profiles as services) **and 0.105.8** (contours, Slope Analysis, the Wetness Index and the rail preview as services) **and 0.105.9** (Terrain Precision, Color by elevation and the DXF export as services; the regrade's passes registered; one cut; Clearings on the standard list) **and 0.105.10** (the panel a package; Spot elevations and Habitat Pattern on the standard list) **and 0.105.11** (`dock.py` and `lists.py` split; Materials, Soils and Structures on the standard list) **and 0.105.12** (the retaining wall's code split; Terrain Analysis, Slope classes and linked CAD drawings on the standard list) **and 0.105.13** (Cross-sections on the standard list; one test for all seventeen; the lists that stay their own written down) **and 0.105.14** (snow: its cut face whole, none indoors, clumps on trees, up to the house under its eaves) **and 0.105.16** (the first test of 0.105.15: a Refresh on 2,697 scanned trees from 48 s to 6 s, paving held by a retaining wall, a solar clearing's previews at once and its two limits by the same hours, Refresh in a second design state) **and 0.105.15** (Fen's testing of 0.105.14: snow at walls and under houses, Crop, Ridge Points in metres, Bonsai mode, clearings drawn and edited in both apps, held until Refresh, any point cloud, the solar banana and the limits of clearing).
- **Built: 0.82.0 to 0.89.0** (on `main`; 0.87: Graded ground
  tolerance, no grid for a new project, a species' row sets its plants; 0.88: Baseline contours; 0.89: paving
  graded over is said and can hold its ground, the analyses read every DEM cell): Quality TIN made right, no
  Apply button, Run performance test, the view fixes; the plants' panels; arcs stay arcs; Graded ground as a choice
  (Meshed once; Meshed once, quality as a trial) and the notches along paving (`docs/CHANGELOG.md`). 0.81.0 is the
  last release.
- **File format 3.** Versions are bumped only by the maintainers, at a build.

## Next

0. **Left from 0.105.16 to 0.105.19** (Fen 261222; what was built is in the changelog):
   - **Snow on Site D's own house**: the band on the gable wall and the cut's fill were reproduced and fixed on a
     made-up gable house (0.105.18); the house itself is an architect's linked model, not in the file sent. A roof
     of it that is not a closed solid will still be seen through where it is cut: the linked IFC is needed (asked).
   - **Nothing redrawn unless it changed**: 0.105.16 took the redraw on Site E from 46 s to 2 s; 0.105.18 took
     three of what was left out (2.3 to 2.6 s after a clearing change, 2.4 s with nothing changed). Nothing is made
     again; the time is reading every plant to see that it is the same. Next: the plants' part skipped whole when
     nothing it reads was written (the model's writes, the state, the phase, the year and season, the plants'
     display settings), and only the plants a clearing touches read again; the ground's solid rebuilt only where
     tiles changed (6.2 s of a 15.2 s Refresh on Site A).
   - **The carbon lost to a clearing**: not built. Ridge has carbon for materials (`carbon.py`) and for soil
     (`soilcarbon.py`), none for a standing tree. It needs a method first (biomass from height and spread, or from
     trunk diameter, by species group): Fen to say which.
   - **Clearings**: dragging rows to reorder in QGIS (the arrows only); the outline's styled line while it is being
     reshaped (it follows at the next redraw).
   - **The sun's hours**: the exact map compared with Sun Shade on one site (VI-Suite can't be run here: Fen to
     compare); the exact map with the trees cut before Refresh; a GeoTIFF of a map; crowns that let nothing through,
     as a choice.
   - **Paving held by a wall**: seen on the made-up site only; Site A by Fen.
   - **The graded ground written only at Save**: not worth doing (writing 20 tiles took 0.12 s of 15.2 s on Site A).
1. Fen's feedback on 0.82.0 to 0.89.0; his comparison of Graded ground's three choices on Site A. Then: Meshed
   once made the default (and the others removed) if he finds it right; Draft's own ways (coarser rails, TINs read
   at the tile's points) made Exact's.
2. Baseline contours (0.88.0): a layer of contour lines that is no TIN operation's input as the baseline (the
   engineer's drawing linked as CAD); the ends further than 15 ft from the survey's line named in the panel.
3. **With Fen: a retaining wall offered along the step** a paving that holds its ground leaves (0.89.0), "the
   hardscape cuts a retaining wall up or down". Also from 0.89: a hardscape added or moved with no operation
   changed does not grade the phase again, so its outline is cut into the ground only at the next regrade.
4. A finer band of natural ground beside the design (the Graded ground tolerance reaching the phase before, seams
   kept); the thin strips between a paving's edge and a rail (the paving taking the rail itself within its Merge
   distance).
5. The slow first Refresh in Draft with lidar points (about 11 minutes on Site A).
6. The Work Area limiting Refresh (#66): measured in 0.82 (Refresh 1 to 6 s on Site A); held unless drawing is
   the cause too.

## Known, found at 0.87.0

- **QGIS draws Draft's existing ground coarser only for a Grid**; a TIN mesh's is drawn as stored.
- (Fixed in 0.89.0: the analyses on a TIN mesh read too few points, issue #68.)

## Known, found at 0.89.0

- **A change shallower than the mesh's tolerance, far from any deeper one, is not counted by the comparison on
  TIN ground** (`compare._at_dem_cells`, as `earthworks.at_cells`): a tile meshed afresh differs from the one it
  came from by up to the tolerance everywhere, so only cells that moved by more, and two cells round them, are
  read. Cut and fill per operation is measured on each operation's own footprint and has no such limit.
- **The Existing phase is found out of date at every Refresh of a new project in the QGIS tests** (seen in a
  regrade's report while looking into #68: `base-existing` not skipped, nothing written). Not looked into yet.

## Open on GitHub

The issues and pull requests are the list of open work: read them at every build
(`gh api "repos/RDG-coop/ridge/issues?state=open"`, which lists pull requests too).

- Issue #5 (Bas: the daylight line and the grading): fixed in 0.42 and released in 0.44 (a test reproduces it:
  `core/tests/test_tin_inputs.py`, `test_a_side_slope_stops_at_its_first_daylight`); for Fen to close.
- Pull request #47 (Bas): applied on `build/0.82.0` and closed.

## Backlog

**In GitHub issues**, by label: `bug` (something wrong), `watch` (a known limit or risk), `future` (nice to have,
deferred), `needs Fen` (a decision for Fen). The backlog of 16 Dec 2026 is issues #49 to #64, grouped by subject;
their details are in `docs/ARCHITECTURE.md` §17 (flags) and §18 (deferred work). New work goes in an issue.
