# AGENTS.md: the briefing for anyone working on Ridge

This is for every person and every coding agent (Claude Code, Codex, Cursor, or anything else) working in this
repository. Read it whole before changing anything. `docs/README.md` is the road map of the documents; this file
is the rules, the contract and the map of the code.

Ridge: one IFC 4.3 file holds a landscape design (its alternatives are **iterations**: "design states" until 0.105.40, and still `states.py`, `sid` and "state" in the code and the IFC); QGIS and Blender are two editors of it; all logic is in Ridge
Core (`core/src/ridge_core/`), the plugins are thin. Current version: **0.105.47** (file format 3).

## Rules for everyone

1. **Ridge's home is `RDG-coop/ridge`** (RDG's account on GitHub; from 0.105.18, 22 Dec 2026. Before that it
   was Fen's own repository, kept as `fenjoh/ridge-archive`, dormant). **Only Fen merges into its `main` and
   publishes releases.** The one exception: the maintainers' Claude merges the pull request of its own build
   (`build/<version>`) once the build is delivered and fully tested (`docs/MAINTAINING.md`). Nobody else pushes to
   `main`, merges a pull request, bumps the version or makes a release.
2. **Everyone works on a fork, the maintainers too** (Fen 261222: "when I'm doing work it will be a fork to my
   personal account and a pull request back to the organization's main trunk"), on a branch named for the work
   (`fix/rotation-input`, `feature/stair-landings`; a build, `build/<version>`), and opens a pull request into
   `RDG-coop/ridge` `main`.
3. **Every pull request has a brief** in `docs/briefs/` (the contract below). No brief, no review.
4. **No private information in the repository**: no one's email address, phone number or home details; no
   client data (DEMs, point clouds, project IFC, .blend or .qgz files, shapefiles, scans, survey or soil data);
   no file paths from anyone's computer; no keys or passwords. Tests use the made-up site from
   `python tools/make_sample_site.py DIR`. Client projects are named only by a code (Site A, Site B ...), never by
   their name, location or file names, in code, tests, comments, docs and briefs alike. Which code is which site is
   kept outside the repository. **The repository is public** (from 22 Dec 2026), and so are its issues and pull
   requests: the same holds there, and for every picture attached (a screenshot shows a site: crop it to the
   panel, or use the made-up site). `python tools/check_private.py` looks for all of this in every tracked file
   (data files, pictures, paths, email addresses, and the names in a maintainer's own `.ridge-private-names`,
   which git never takes); it runs with `tools/check_docs.py`, so with the core suite and every build.
5. **Keep to the principles and rules**: `docs/ARCHITECTURE.md` §2.1 (the working principles) and §2.2 (the rules
   the reviews left, each with a test), and `CONTRIBUTING.md` (the ten rules that protect the user's data and the repository).
6. **Settled decisions are not reopened without Fen** (the "Settled" list at the top of `docs/DECISIONS.md`).
   If your person asks for something that goes against one, say so in your brief and in the pull request, and
   build it only if they still want it after hearing why.
7. **Say what you did not test or could not see** (a real window, a Mac, Blender's display): in the brief and the
   pull request. Never claim a check that was not run.
8. **Never fail silently**, in the code and in what you report.
9. **Ridge is GPL-3.0-or-later** (`LICENSE`, `NOTICE`). Sign off every commit (`git commit -s`). Add nothing under
   a licence that doesn't fit the GPL, and no data that is licensed non-commercial.

## The contract: a brief and a pull request

**The brief.** One new file per piece of work: `docs/briefs/YYYY-MM-DD-<github-user>-<topic>.md`, from
`docs/briefs/_TEMPLATE.md`. It is how the next person (and the maintainers) learn what you did and why. It says:

- **Asked for**: what your person asked, in their own words where you can.
- **Done**: what changed, in plain words, and the files touched.
- **Decisions**: what you decided and why; the options you turned down. Proposed decisions for
  `docs/DECISIONS.md` go here: the maintainers record them when they merge.
- **Tested**: which tests you added and ran, what passed; **what was not tested**.
- **Open**: what is left, and questions for the maintainers.

Write only your own brief. Never edit someone else's.

**The pull request.** Fill in the template GitHub offers (`.github/pull_request_template.md`): a summary, the link
to the brief, the tests run, the documents touched. Keep it small: one subject per pull request.

**What you change, and what you leave to the maintainers.**

| You change | You leave alone (the maintainers update these when they merge) |
|---|---|
| The code and its tests | `docs/DECISIONS.md`, `docs/CHANGELOG.md`, `docs/STATUS.md` |
| `docs/ARCHITECTURE.md`, where your work changes how something works | The three version files (below), `dist/`, releases |
| This file's map, when you add, rename or remove a module | Other people's briefs |
| Your own brief | `main` |

**Code.** A test for every change; a test that reproduces a reported bug before the fix. Logic in the core, both
apps' panels kept in step (the `panel` package first). `ruff` clean. Run the suites that cover what you touched
(`docs/DEVELOPMENT.md`); say in the brief which.

**After review.** The maintainers may ask for changes on the pull request. Answer there, and add what changed to
your brief.

## Map of the code

What each part is **now**, and the rule to keep when touching it. How each came to be: `docs/CHANGELOG.md`,
`docs/DECISIONS.md`. How it works and why: `docs/ARCHITECTURE.md`.

### The three packages

| Path | What |
|---|---|
| `core/src/ridge_core/` | **Ridge Core**: pure Python on IfcOpenShell. All logic. No QGIS or Blender imports. `intake/` (GIS readers, context import) needs pyproj/GDAL and is not shipped to Blender. |
| `qgis/ridge_qgis/` | Ridge for QGIS (3.34 to 4.x). Thin: layers, panel, edit reconciliation. |
| `blender/ridge_blender/` | Ridge for Blender (5.1+, tested 5.2; Fen runs 5.3). Thin: the `Ridge: <project>` collection tree, N-panel, edits. |
| `extensions/` | RDG's own Blender add-ons (Sun Shade), copied into Ridge for Blender by the build. RDG's scripts kept verbatim are excluded from ruff. |
| `tools/` | `build.py` (both zips into `dist/`; copies the core into each plugin), `test.py` (the suites, each with its own Python), `make_sample_site.py` (a made-up site, so every suite runs without RDG's data), `validate_ifc.py` (as validate.buildingsmart.org checks), `check_private.py` (nothing private in the repository: rule 4, checked). |

### Core: what both apps share

| Module | What | Keep to |
|---|---|---|
| `hostsession.py` | `HostSession`, the base class of both apps' sessions: states, phases, lists, analyses, recovery, Undo steps. | What both apps must do the same way goes here, once. An id from the panel means the open state's element: `_operation(guid)`, never `model.by_guid(guid)` for an operation. |
| `panel/` (`layout.py`, `texts.py`, and the package itself) | **The panel, described once** (a package since 0.105.10: its layout in `layout.py`, its labels and hover texts in `texts.py`, the lists' items and each feature's fields in the package's own file; all of it still reached as `panel.X`): sections, rows, labels, hover texts, list items, option fields; five tabs (`TABS`, `TAB_SECTIONS`: General, Geo, Bio, Anthro, Lib) under one Ridge caret (`TOP_ROWS`); Lib reached by a field's pencil (`LIB_OF`); the Ridge menu (`MENU`). | Change the panel here, then both renderers. A new section must be put in a tab. App-specific controls are "slot:" rows. |
| `naming.py` | Every group and layer name both apps show. | Groups and layers are found by role tags, never by name. |
| `diagnostics.py`, `log.py` | What the rolling diagnostics file says by itself (kept three days; 0.105.39: every Python error either app did not handle, Blender's through `undo._wrapped` and the panels' draw; "Did: …" for each thing done, `log.did`; where the code is when a Refresh or a Save runs past two minutes, `log.hang_watch`): a line at each opening, at each Refresh (every operation's time), "Started: …" before a Refresh, each operation and each pass begins (`log.started`, 0.105.37: where a hang stopped), for a wall as graded; Blender adds the view's steps and a check of the view after every update (`stage._check`). | Never in the way of the work: a failure here is said in the log and nothing more. |
| `kinds.py` | The element-kind registry. | A new kind of element or terrain operation is a class registered here, not an `if` elsewhere. |
| `profile.py` | Every `Ridge_*` property, declared. | Add a property in code and here; the tests fail if they differ. |
| `pset_cache.py` | Each element's property sets, read once and remembered. | Read with `cached_pset`, never IfcOpenShell's `get_pset`; write with `RidgeProject.set_pset`. |
| `history.py` | Undo and Redo: the IFC recorded all the time, cut into named steps (`History.mark`, `HostSession.step`). | Never call the model's `begin_transaction` yourself. |
| `regrade.py`, `refresh.py`, `opresults.py` | A phase's terrain from its operations in list order, then the registered passes (`regrade.PASSES`: paving's hold, the hardscape's edges, the finish; 0.105.9); only changed tiles written; an unchanged operation's result replayed (from memory, or from the cache folder: `opresults`, 0.104.1). | A report says what was written, never what exists. A new pass is a `regrade.Pass` registered, never an `if`. |
| `grading.py`, `armature.py`, `rails.py`, `railservice.py`, `sections.py`, `xsections.py` | Areas and Alignments ("Linear" in code and IFC): the graded line, its rails, cross-sections as recipes compiled into named points. Every hardscape's outline cut into the ground after a phase's operations (`regrade._hardscape_breaks`). The rail preview and the Limit of Grading are a part of the session, `session.rails` (0.105.8). | Code that cuts into a tile takes the tile's square from its own points, never `run.start.box`. An Area builds its cross-section's pieces round its edge (0.105.41, `grading.Design._edge_pieces`): its edge is a line that closes on itself (`ring`, the outside its right) carrying the pieces as a `sections.Sections` (`edge`); `region` is the base with them, `core` the Area itself. What must stop at the Area's own outline reads `core`. |
| `areatin.py` | An Area's spots and break lines inside it (TIN Inside Area), and any design's on its sides (TIN Outside Area, TIN On Sides; 0.80.0): offsets above its base, or above its slopes (`SideOffsets`: zero at the base edge and the daylight line). | Design surfaces were taken out in 0.80.0: Tiles is the only way. Measure any change to how tiles are built with `tools/wall_bench.py` (lean rails failed it). |
| `groundsource.py`, `terrain_display.py`, `precisionservice.py` | **Terrain Precision** (0.77.0; 0.79.0): each zone's mesh (Grid, Grid (fitted diagonals), Coarse grid, TIN, Quality TIN, Triangular lattice, Isotropic adaptive (0.81.0), TIN from lidar points; `survey.mesh_block`) and its Smoothing, read at the DEM's cells (`GroundSource`); what was built and how far from the DEM (`built`). Draft and Exact are the project area's (the other zones one setting, Exact's). Exact grades from the stored ground, Draft from Draft's mesh built at Refresh (`regrade.StartingTerrain.full`); a change regrades every phase (`GradedWith`). Terrain zones' and Terrain Precision's part of the session is `session.precision` (0.105.9). | The DEM stays the record. Cut and fill are measured at every DEM cell against the DEM (`earthworks.at_cells`), whatever the mesh. No scipy in what Blender loads. |
| `finish.py` | **Graded ground meshed once** (0.85.0): the last pass of a regrade when Terrain Precision's Graded ground says so: each group of changed tiles as one mesh, its flat faces, its edges thinned to where they bend, one triangulation, handed back by tile; "Meshed once, quality" (0.86.0, a trial) then adds points (`refine`). | The operations never read it: it runs after them. A group that would move a height past its tolerance, or cross a tile line, is left as it was and said. New ways of meshing are added as choices beside the old (`terrain_display.GRADED_GROUND`) and measured on Site A and the wall bench before one becomes the way. |
| `facets.py` | **Flat faces** (0.78.0): a closed mesh's triangles in one plane (within the panel tolerance) joined into one face, its outline and holes as loops of the mesh's own vertices; every edge checked to meet its neighbour (`complete`). Hardscape bodies as IfcPolygonalFaceSet, Blender n-gons. | The triangles stay with each face (`Face.tris`): anything that needs triangles uses them. |
| `stations.py`, `vertical.py`, `alignmentservice.py` | Stations along an Alignment; each corner's fillet; the profile laid over the line as it was (`build_over`); the stations', vertices' and profiles' part of the session, `session.alignments` (0.105.7). | `stations.line_settings(el)` and `corner_radii` are what every reader of a graded line uses. A station's rows are `panel.STATION_*_FIELDS`. |
| `wallop.py`, `wallshape.py` | **The Retaining Wall operation** (an Alignment whose `Role` is "wall"): its faces as break lines in the tiles, square out to the first base, slopes to the ground where there is none. Its shape (settings, top and foot, what it holds back, the ground beside it: `Shape`, in three parts) is `wallshape.py` (0.105.12), still reached as `wallop.X`; `wallop.py` cuts it into the tiles. | Read its module text and ARCHITECTURE §5.9.2 first. Never bring "the operations on the left" back into its grading (held back point by point). What a held-back operation did is taken out of the ground from the terrain's own tiles (`RegradeRun.steps`, `Shape._rebuilt`), never by grading a point again alone and comparing. Measure a change on a real wall (`docs/DEVELOPMENT.md, "The wall bench"`). |
| `retaining.py` | Retaining walls as IfcWall solids, from cross-sections and from the wall operation; each a row of the Hardscape list. | Derived at Refresh; written only when changed. An Area's wall (0.105.41) is on the side `retaining.AREA_SIDE`, round its edge. |
| `hardscape.py`, `hardscapeservice.py`, `stairs.py`, `seams.py`, `assemblies.py`, `materials.py`, `assemblyservice.py` | Hardscape and what it is built of: stairs, seams where hardscapes meet, assemblies (`layers_of`), materials' looks; hardscape's and Lib's assemblies' parts of the session, `session.hardscape`, `session.assemblies` (0.105.4). Ridge's standard assemblies (`assemblies.STARTER`) are given to a project once, at Refresh (`ensure_standard`, 0.105.42). | |
| `pavinghold.py` | **Paving and the operations that grade over it** (0.89.0): which later operation moved the ground under a paving that follows a design, said in its settings and on its row; Where graded over (0.105.16): held by a retaining wall along the step (`walls`), holds its ground with a step, or bends; where two pavings cross, the later in the list has the ground. | Runs at the end of a phase's operations, before `finish`. Only an operation that moved a height there is named (`RegradeRun.steps`). Never on a retaining wall's own ground: near its faces (`_near_faces`), not all the ground it regrades. |
| `soils.py`, `soilservice.py`, `ground_solid.py` | Soil units, test pits and horizons (their part of the session, `session.soils`, 0.105.3); the ground as a closed solid; the cut ground colored by horizon (`cut_pieces`). | Nothing stored as solids; all worked out from the terrain. The solid is closed whatever cuts it (`edges_open`, `upright_gaps`). |
| `sectionviews.py`, `workarea.py`, `workareaservice.py`, `plans.py`, `viewcut.py` | (0.105.46: a plan's cut says the inside of each building it cuts or sees below, `plans._inside`, white under its plan in QGIS.) Sections (a stored line, its side, its depth), Work Areas (a list, one used; their part of the session, `session.workareas`, 0.105.6) and Plans (an outline, an elevation, a depth; 0.71.0); what they cut, said once as blocks of planes (`viewcut`, 0.105.9: each app applies them). | Display only. A new kind of cut is a function in `viewcut` that returns blocks. (`sections.py` is an Alignment's cross-section: another thing.) |
| `listkinds.py` | **The standard list** (0.71.0, Fen 261215): rows, options, +, rename, bin, the dot, one way in both apps (`HostSession.kept_*`; Blender `lists._kept`; QGIS `dock._Kept`). Plans, Work Areas, Sections, Ponds, Seasons, Textures, Wind studies, (0.105.9) Clearings and (0.105.10) Spot elevations and Habitat Pattern and (0.105.11) Materials, Soils and Structures and (0.105.12) Terrain Analysis, Slope classes and linked CAD drawings and (0.105.13) Cross-sections: eighteen (0.105.29: Lib › Vehicles), twenty (0.105.36: Views › Dimensions, Leaders), each held to the standard by `core/tests/test_listkinds.py` (each app's exceptions: Blender `lists._KeptApp`, QGIS a `_Kept` subclass). | A list moved here says only how it differs. The lists that stay their own (ARCHITECTURE §4.3.1) are not moved without Fen. The bin's own words are what `remove` returns; why it can't, a ValueError. Move the rest a few at a time, each with a test. |
| `spots.py`, `spotservice.py`, `labelplace.py`, `linework.py` | Spot elevations (never stored: worked out each time; their part of the session, `session.spots`, 0.105.7), labels placed apart, every kind of line and its look. | |
| `annotate.py`, `annotateservice.py` | (0.105.45: each one's points to be moved by, on the lines drawn, `Placed.handle`; what a moved point changes, `reshaped`; a leader's text where it is put, `lx`, `ly`.) **Dimensions and Leaders** (0.105.36; Views): each an IfcAnnotation with its points (free, or snapped to an Area's or Alignment's vertex or station, a plant, a building: `snap`, `point_at`) and how it is drawn; `place` works out its lines, filled ends and text each time, as plain polylines both apps and the DXF draw; a dimension's distance in the units chosen (`length_text`); their part of the session, `session.annotations`. | Display only: nothing is graded or measured from them. Nothing drawn is stored. A point whose thing is gone says so and is not drawn, never guessed. A new way of drawing an end or writing a distance is added in `annotate`, not in an app. |
| `plantbrowser.py`, `clearing.py`, `clearingservice.py`, `solarclearing.py`, `sunenergy.py`, `habitat.py`, `habitatservice.py`, `carbon.py`, `soilcarbon.py`, `soilcarbonservice.py` | The plants list; clearing (an Area, or Solar: the trees cut for the sun wanted, 0.93.0; 0.105.15: what clearings clear is held until Refresh, `clearing.hold`, and a solar one worked out there; 0.105.17: by design state, each with its switch, eye and place in the list, `clearing.use_state`, `own`, and the hours of sun mapped, `sun_map`, `site_sun_map`, Blender's exact one `solar_view.exact_hours`; 0.105.45: its Secondary sun's limit on the ground, `clearing.secondary_limit`, worked out at Refresh, and the steps of solar access as limits, `clearing.STEPS`, `step_limits`; 0.105.44: a plant marked Protected (never cut) is removed by no clearing, `clearing.protected`, asked where every clearing's removals are worked out (`removals`), and marked in both apps (`protected_plants`); 0.105.43: its Measure: hours of sun (the default) or solar access, the share of the sun's energy, `sunenergy.py` (the beam under a clear sky or the site's weather kept in the cache folder, on the clearing's plane, level ground or facing the sun), `clearing.MEASURES`, `energy_settings`; 0.105.40: its sun asked for by hours a day or by a window, `clearing.SUN_BY`, read by the working-out through `clearing.solar_asked`, and a Secondary sun, `secondary_settings`, drawn only; 0.105.19: one path of the sun, `SunPath`, drawn, cutting and clearing; 0.105.23: the banana its dome's and its outline's hull, `SunPath.surface`, and all clearing switched per design state, `clearing.all_on`); habitat pattern (reports, never scores; only settings stored); a clearing taken from faces keeps them and its building's points and follows the building at Refresh (`clearing.follow_faces`, 0.105.30), and the trees' limit is one outward boundary (0.105.30); clearings' and Habitat Pattern's parts of the session, `session.clearings`, `session.habitat`, and soil carbon's, `session.soilcarbon` (0.105.5); carbon and soil carbon. | The ecology method is kept current in `docs/briefs/2026-12-09-claude-ecology-proposal.md`, "Methodology as built". |
| `wetness.py`, `wetnessservice.py`, `water.py`, `swmm.py`, `snow.py`, `waterservice.py`, `roofsnow.py`, `plantsnow.py`, `textures.py`, `reverse.py` | The Wetness Index's runoff weights (TR-55, the soils' hydrologic groups) and its saved result (cache folder, never the IFC; its part of the session, `session.wetness`, 0.105.8); ponds filled and spilled, where the water goes, and EPA SWMM's storm over time (0.95.0); water's and snow's part of the session, `session.water` (0.105.3); snow on the season's day (Daymet or typed; sun, canopy, wind; hardscape cleared and piled; 0.99.0: on roofs as lumps, on plants as Botaniq's winter models or Ridge's drifts) and photo-real textures (Poly Haven, the office library; the terrain by the season) (0.95.0); Reverse direction of an Alignment (checked against the design, taken back if anything moves). | The storm is a setting in the IFC; the result is worked out again, never stored. |
| `wind.py`, `windfoam.py`, `windstudy.py`, `windservice.py`, `wind_sample.py` | **Wind** (0.103.0): NOAA's hourly station records, the wind rose and the directions a study runs, the measures (Lawson's comfort and safety, wind chill, exposure); a study's OpenFOAM case written, run and read back (one a direction); a study built from the project, combined with the season's hours, its heat map's colours; Wind's part of the session, `session.wind` (0.105.0: the first service of the session composed); a made-up record for the tests. | The record, the cases and the results are in the cache folder, never the IFC (only the settings). A run is prepared on the main thread (it reads the project); its cases run in the background (they read nothing of it). The results are read from OpenFOAM's own files, never by its function objects. |
| `fromscan.py`, `scanservice.py`, `structures.py`, `structureservice.py`, `linked.py`, `ifcimport.py` | Trees and buildings from Ridge Points' GeoPackage (contract 1 to 6; its part of the session, `session.scan`, 0.105.3); every IfcBuilding (their part of the session, `session.structures`, 0.105.5); architects' IFC buildings linked, not copied; an outside IFC imported (0.94.0: its plants Ridge's, the rest linked). | Bringing in again never undoes what was changed here (but trees standing on one spot are put back: `fromscan._stacked`, 0.105.35). A building's outline is its parts' true shape (`fromscan.plan_shape`, 0.105.39: never a hull, apart where the parts are apart). A building brought in light is one shell (0.105.42, `build_light`, `LIGHT_SHELL`: each wall's outside face and each roof face's top, no thickness). Ridge Points' traced trunks are not brought in or drawn unless the project says so (`fromscan.trunks_shown`, 0.105.39). One part of a building is taken out by `structures.remove_part`; a linked model's removed parts are kept with the link (`linked.remove_parts`) and stay out when its file is read again (0.105.35). |
| `cadexport.py`, `dxfservice.py`, `officecrs.py`, `cloudcrs.py`, `arexport.py` | The DXF export (Ridge's own R12 writer, the office's layer table; its part of the session, `session.dxf`, 0.105.9), the office's coordinate system, clouds in another system, AR. | An export's notes say what was left out. |
| `vehicles.py` | **Vehicles** (0.105.29): Lib › Vehicles (a passenger car, AASHTO P; a fire apparatus, IFC Appendix D and NFPA 1; more added), the Vehicle an Alignment is checked for, the ground its body sweeps along the graded line (`sweep`) against the travelled way, and turnarounds' outlines. | Display and a note only: nothing is graded from it. The local fire official's numbers come first: they are typed in. |
| `xsectionlib.py`, `xsection_picture.py`, `xsectionservice.py` | Cross-sections in the office library; the profile preview both apps show; the list's part of the session, `session.xsections` (0.105.7). | |

### Blender

| Module | What | Keep to |
|---|---|---|
| `stage.py` | **The ground stage**: the one routine that draws the work area, the cuts' colors, the section's cut, the soils' lines, the lines cut to the section and the ground's solid, in one order, from settings read in one place. | Draw any of these only through `stage.update`. `reset` when a project is let go. |
| `cutface.py` | **What a cut shows where it passes through a thing** (0.105.18): each kind of thing built (the ground and its soils, from the ground's own profile), filled (a solid: sliced, and its outline filled by `fill`, a constrained triangulation kept inside by winding or even-odd) or open (a surface, a line), said once in `HOW`; `fill_segments` for a plant's trunk (Sections › Fill cut trunks). | A new kind of solid that should show a face where it is cut is added to `HOW`, never to the cutting code. Hold a change to `fill` to `blender/tests/test_cutface_blender.py`. |
| `section_solid.py`, `section_view.py` | The exact cut (meshes really sliced: copies shown, originals switched off; point clouds copied with the points inside) and the section line (a curve), its camera and the draft cut; plants trimmed to the cut, and Cut plants' line (0.81.0). | Never rebuilt from inside Blender's scene-changed call. Read the line through `_own_points`, never `foreach_get` on edit data. |
| `ground_view.py`, `soil_view.py`, `work_area.py`, `walls_view.py`, `hardscape_view.py`, `wetness_view.py`, `zone_view.py` | The drawers of the ground's solid, soils, the work area, walls, hardscape and (0.81.0) Show boundaries. | |
| `view.py` `ELEMENT_KINDS` | What can be read as the user's work: only the kinds that ARE elements. | Anything else with a `ridge_kind` is something Ridge drew: never an edit, never written. |
| `view.py` `world_of`, `settle_switched_off` | **Where an object is** (0.105.45): Blender works out `matrix_world` only for what is shown; what is switched off in the viewport (a cut's original, an eye off) has none after its .blend is opened again or after Undo. | Read an edit's place through `view.world_of(obj)`, never `obj.matrix_world`. A cut copy is moved by hand only when its own place, turn or size changed (`section_solid.AT`, `_same_place`). |
| `display.py` | The whole view (`build_view`). | What was deleted by hand since the view was last drawn is kept out of it when it is drawn again (0.105.47, `_deleted_by_hand`, `_keep_deleted`): it still waits for Refresh. An object's new data goes in through `_put_data` (nothing touched when it holds the same). Each Area and each Alignment is a curve object of its own with its GlobalId on it (0.105.34, `_line_objects`; one started here is `new_line_object`, marked `NEW_LINE` until a Refresh applies it): which Area an object is is read from its id, never worked out by comparing shapes. Their origin is the middle of their line (0.105.32): read their points through the object's matrix. The Targets are still one object (`_bundle_object`, `bundle_local`, `ridge_core.bundles`). |
| `edits.py` `plant_where` | Where a plant stands, for reading an edit (0.105.35). | Read from the object's own settings and its own mesh, never from `bound_box` or the evaluated shape (a section's cut trims it; one switched off has none). A plant switched off in the viewport is never read as moved. |
| `undo.py` | Ridge's steps joined to Blender's own Undo (off by default). | Every operator (`undo.watch`) and panel field (`update=undo.marks(...)`) marks a step. After Blender's Undo or Redo NOTHING is drawn or removed (`undo.settle`). Never `ed.undo_push` inside an operator. |
| `selfcheck.py` | Advanced › Testing › Check the view: random changes of the display switches in the real window, the scene checked after each. | Add a check for every new thing the stage draws. |
| `lists.py`, `list_ops.py`, `ui.py`, `props.py`, `ops.py` | The lists (several rows by each row's dot: `picked`, `together`) and their operators (`list_ops.py`, out of `lists.py` in 0.105.11, still reached as `lists.X`), the panels, properties, operators. | Panels follow "the split layout" (ARCHITECTURE §9.1). A section is never opened as a floating panel: `ui.show_alone` shows it alone in the Ridge panel (`ui.draw_alone`, the last rows of the Ridge caret; 0.105.30). An icon Blender may rename is named through `lists._icon`. A choice whose items are the project's own needs no menu written for it: it is drawn as a pulldown (`ridge.pick_choice`, 0.105.31). What the search, the pop-up menu and a click for options go to is shown alone (`ui.show_alone`; QGIS `dock.show_alone`, 0.105.40); Esc is All sections while one is. |
| `plant_looks.py`, `plant_models.py`, `model_share.py`, `model_library.py` | How plants are drawn; a species points at one shared model. | |
| `__init__.py` `_auto_attach` | **Ridge always opens on its own**: never attached to a project Bonsai has loaded; the panel's Open too (`ops.RIDGE_OT_open_project`, 0.105.30). Ridge's three keys are one list (`ridge_keys`: bound at register, drawn in the add-on's preferences). Refresh runs in the foreground (0.56.3: the background preference is gone; `SESSION.background_allowed()` is False). | Do not bring automatic attaching back. Test standalone first; Fen does not use Bonsai. The project a .blend remembers (`scene["ridge_path"]`) is Ridge's, whatever file Bonsai has loaded (0.105.39: `session.bonsai_other_file`, General's "Let Bonsai's file go"). |

### QGIS

| Module | What |
|---|---|
| `dock.py`, `list_providers.py`, `panel_qt.py` | (0.105.40: one section shown alone, `dock.show_alone`, `show_alone_for`, `show_all_sections`.) The panel, its lists (each list's provider: what it shows and what its buttons do; out of `dock.py` in 0.105.11, still reached as `dock._X`) and its widgets. A list made inside a form goes with the form: loop over `dock.live_lists()`, never `dock.lists.values()` (0.105.38). |
| `session.py`, `layers.py`, `reconcile.py` | The session, the layer tree, and layer edits turned into IFC edits. A layer with edits Refresh has not applied is never emptied and filled again (`layers._sync_vector_now`); of two features with one id, the one that was there is the element (`reconcile._diff`). |
| `tasks.py`, `project_events.py` | Background work; auto-open, drop-to-add, indicators. |
| `wind_qgis.py` | A wind study run as a QGIS task (0.103.0). |
| `wetness_qgis.py` | The Wetness Index: SAGA Next Gen's run with Ridge's weights, its files in the cache folder, Export GeoTIFF. |
| `station_table.py`, `station_hover.py`, `ridge_menu.py`, `work_area.py`, `zone_bounds.py` | The stations table, hover and click, the Ridge menu, the work area's mask layer, Show boundaries' layer (0.81.0). |

### The rest of the code, by subject

Modules with no special rule beyond `CONTRIBUTING.md`. One line each; the module's own docstring says more.

**Core** (`core/src/ridge_core/`)

| Subject | Modules |
|---|---|
| The project and its file | `project.py` (a Ridge project: the IFC, its origin, units), `units.py` (lengths; the US survey foot), `inputunits.py` (feet or inches beside each length), `sources.py` (source files such as DEMs and clouds, referenced, never copied), `merge.py` (merge on save), `crop.py` (Crop project: the project cropped to a rectangle into a new file, 0.100.0), `team.py` (working together on one project), `togetherservice.py` (its part of the session, `session.together`; 0.105.1), `housekeeping.py` (keeping the IFC valid for other software), `firm.py` (the firm and the author, set in General, written into every IFC saved; 0.104.2), `helpdocs.py` (Help: the Manual made from the panel, What's new from the changelog, Shortcuts, Report a problem; 0.104.2), `checkproject.py` (Check project: the file's health in plain words, Fix what Save does; 0.104.2), `eject.py` (emergency export), `pluginzip.py` (Update from zip), `util.py`'s paths (0.105.37: a path kept in the IFC, a .blend or a QGIS project is written by `portable_rel`, with forward slashes, read by `from_rel`, either slash, and a file remembered by another computer's whole path is found by `find_moved`: never `os.path.relpath` or `os.path.basename` on a kept path), `updates.py` (whether a newer Ridge is in RDG's plugin repository: its public listing read at most once a day, in the background; 0.105.24), `progress.py` (a long job's real percentage), `util.py` (with `cdt_edges`: how edges go to PythonCDT, on Windows too; 0.105.32) |
| States and phases | `states.py` (iterations), `edits.py` (edits every host makes, always in a state), `phases.py` (phases), `operations.py` (terrain operations), `listorder.py` (a list's order as the person put it) |
| Terrain | `survey.py` (existing terrain from a DEM, at any size; the meshes), `terrain.py` (terrain surfaces as TINs in the IFC), `zones.py` (the accuracy zones), `sampling.py` (heights from the terrain), `background.py` (the surroundings, from the DEM, for display), `tin.py` (TIN operations), `pads.py` (Areas, once pads), `profiles.py` (grading profiles: base and slopes), `vertexgrade.py` (an Alignment's vertices one by one), `arcs.py` (an arc drawn in QGIS kept as a Bezier's handles, and drawn there again as an arc; a Bezier from Blender drawn in QGIS as a few arcs within an inch of it, `to_parts(fit=)`, and put back as it was when an edit there leaves it alone, `put_back`; 0.105.31), `footing.py` (a wall's bottom, footing and batter), `balance.py`, `balance_within.py` (Balance within box) |
| Analysis and contours | `analysis.py`, `slope.py` (terrain analyses, slope), `slopeservice.py` (Slope Analysis' part of the session, `session.slope`; 0.105.8), `earthworks.py` (cut and fill), `compare.py` (cut and fill against a chosen terrain), `cutfill_colours.py`, `elevation.py` (Color by elevation), `elevationservice.py` (its part of the session, `session.elevation`; 0.105.9), `contours.py`, `newcontours.py` (New Contours), `contourservice.py` (contours' part of the session, `session.contours`; 0.105.8), `baseline.py` (Baseline contours: a survey's own lines, the DEM's own contours or a context line layer as the existing contours new ones tie into, in the DXF too), `report.py` (the analysis report), `svgpage.py` (a page as SVG and PDF, an engineering station, the pages' cut and fill colours: the report's, Section Views' and, through the report, Balance within's; 0.105.9), `resultrasters.py` (rasters a tool made), `hud.py` (the HUD), `hudservice.py` (the HUD's part of the session, `session.hud`; 0.105.0), `readoutservice.py` (the HUD readout's, `session.readout`; 0.105.1), `timelineservice.py` (the timeline's and the seasons', `session.timeline`; 0.105.1), `sectionservice.py` (Section Views', `session.sections`; 0.105.1), `analysisservice.py` (the terrain analyses', `session.analyses`; 0.105.2), `plantingservice.py` (Planting Areas', `session.planting`; 0.105.2), `perftest.py` (Run performance test: every mesh in Draft and Exact, on a copy) |
| Plants | `plants.py`, `plantservice.py` (plants' part of the session, `session.plants`; 0.105.6), `plantlife.py` (growth and seasons), `plantlibrary.py` (RDG's office plant library), `libraryservice.py` (its part of the session, `session.library`; 0.105.6), `plantmodels.py`, `plansymbols.py` (the office's plan symbols for plants in QGIS, from its style database in the office library, or a file chosen on this computer: `libraryservice.symbols_source`; 0.105.26, 0.105.30), `plantareas.py` (Planting Areas), `landfx.py`, `landfx_dwg.py` (LandFX schedules and drawings) |
| Objects, context and clouds | `objects.py`, `objectkinds.py` (meshes made in a host; their Kind list), `beneath.py` (context beneath the design), `bundles.py` (many lines in one object, told apart by comparing them with what was drawn: the Targets in Blender; Areas and Alignments were, until 0.105.34 made each an object), `context_read.py` (the GIS context in the IFC), `ctxrasters.py` (a QGIS raster layer's picture draped on the ground: QGIS Rasters, 0.105.28; 0.105.42: one draped from its own file, `add_file`, where it lies read with Python alone, `picture_frame`, and each one's opacity), `cad.py` (linked CAD drawings), `cadservice.py` (their part of the session, `session.cad`; 0.105.6), `layerstyles.py` (0.105.44: a layer's looks by class, `class_parts`, `feature_look`, `set_feature_looks`: categories, rules, a symbol of several lines), `draworder.py` (the major elements' draw order, bottom to top: QGIS's layer order, and what hides a line on the ground in Blender; 0.105.26), `pointclouds.py` (clouds as surveys), `lidar.py`, `pdaltools.py` (PDAL), `fromscan_sample.py` (a made-up Ridge Points GeoPackage, for tests), `dimensions.py` (dimensions while drawing) |
| Intake (`intake/`, not in Blender) | `newproject.py` (a new project from a DEM and GIS layers), `context.py` (GIS context into the IFC), `readers.py` (file readers outside QGIS), `ssurgo.py` (a soil survey), `socma.py` (SOCMA soil carbon) |

**Blender** (`blender/ridge_blender/`)

| Subject | Modules |
|---|---|
| The session and its edits | `shared_paths.py` (0.105.39: a .blend's pictures and linked files found from the project's folder on another computer, and kept by their path from the .blend at saving), `note_view.py` (0.105.45: each dimension's and leader's line in the view, moved in Edit Mode and taken at Refresh), `deleted_view.py` (0.105.39: what stands for a list's item, deleted by hand in the view, removes the item at Refresh: sections, plans, ponds, work areas, clearings, a building from a scan; 0.105.44: a hardscape, a point cloud, a linked CAD drawing, `OWN`), `session.py`, `edits.py` (changes in the Ridge tree into IFC edits), `entourage.py` (Blender objects added to the project), `draw_tool.py` (drawing with dimensions), `switches.py` (each section's switch), `enum_items.py` (dropdown items kept alive), `progress_ui.py`, `cloud_save.py` (clouds kept out of the .blend) |
| Drawing | `water_view.py`, `pond_view.py`, `snow_view.py`, `textures_view.py` (0.95.0: the water, a pond's outline (0.99.0), the snow, the textures' materials), `raster_view.py` (0.105.28: a QGIS raster's picture draped on the ground), `wind_view.py`, `wind_run.py` (0.103.0: the wind studies' heat maps; a study run in the background), `solar_view.py` (0.105.15: a solar clearing's solar banana), `plant_opacity.py` (0.105.22: Planting's Opacity, display only), `linestyle.py` (lines), `labels.py` (operations' names in the view), `tin_view.py`, `planting_view.py`, `plan_view.py`, `analysis_view.py`, `habitat_view.py`, `scan_view.py` (buildings; 0.105.35: a scanned or linked building's origin is under it, `AT`, a move measured from there, and a part whose object is deleted is taken out at Refresh, `removed`), `cad_view.py`, `hud_view.py`, `readout_view.py`, `material_preview.py`, `xsection_preview.py`, `ar.py` (the model for AR), `speed.py` (how fast plants draw here) |

**QGIS** (`qgis/ridge_qgis/`)

| Subject | Modules |
|---|---|
| Plugin and panel | `plugin.py`, `dialogs.py`, `badges.py` (each section's info icon), `hud_qt.py`, `readout_qt.py`, `compat.py` (QGIS 3.34 and 4), `deps.py` (dependencies in QGIS's Python) |
| Layers and tools | `raster.py`, `mesh.py` (terrain as rasters and meshes), `contours.py`, `contour_compare.py`, `analysis_layers.py`, `tin_layers.py`, `cad_layers.py`, `styles.py`, `qgis_io.py` (reading through QGIS and GDAL), `pdal.py`, `profile_view.py` (an Alignment's profile), `station_tool.py`, `rect_tool.py` |

### Tests that guard everything at once

| Test | What it guards |
|---|---|
| `blender/tests/test_stable_blender.py::test_the_quiet_refresh`; QGIS's in `qgis/tests/test_hardscape.py` | Principle 15: Refresh twice, redraw: nothing written, nothing drawn again, nothing renamed. **Put every new kind of drawn or written thing in its project.** |
| `test_everything_remembered_is_let_go` | What a module remembers about a project is emptied in `drop_caches` or `stage.reset`. |
| `test_every_operator_and_every_panel_field_marks_its_step` | Every change to the IFC is in a step of Undo. |
| `blender/tests/fake_bonsai.py` | Bonsai mode, by a stand-in. |

## Versions

The version lives in three files: `qgis/ridge_qgis/metadata.txt` (`version=`),
`blender/ridge_blender/blender_manifest.toml` (`version =`) and `core/src/ridge_core/__init__.py`
(`__version__`, stamped into every IFC). Only the maintainers bump them, all three together, at a build
(`tools/build.py` refuses a build when they differ).

## Commands

    python tools/test.py core -- -k rails # a quick check while working (docs/DEVELOPMENT.md)
    python tools/test.py core             # one suite: core, qgis or blender
    python tools/test.py                  # every suite (the maintainers' full run before a build)
    python tools/build.py                 # both plugins into dist/ (maintainers)
    python tools/check_docs.py            # the documents agree with the code (also run by the core suite)
    ruff check core/src qgis/ridge_qgis blender/ridge_blender tools && ruff format --check core qgis blender
