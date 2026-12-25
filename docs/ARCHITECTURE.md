# Ridge Architecture Framework

Regenerative Design Group | v0.105.57 | 24 Dec 2026 (261224) | covers Ridge 0.105.57

*On the name: a ridge is a fundamental landform and grading feature, and R-D-G are its consonants
in order, R(i)D(G)e, after Regenerative Design Group.*

This document supersedes *Ridge Architecture Framework v0.6* (Word, 261109). It keeps that
document's vision and structure, records what has been built since (0.2 to 0.8.0), and gathers
every item flagged in conversation for later. Each part is marked:

- **Built (0.x)**: in the released plugins, with automated tests.
- **Partial**: some of it is built; the rest is noted.
- **Planned**: agreed direction, not built yet.
- **Open**: a question still to decide.

`docs/STATUS.md` holds where things stand and what is next; `docs/DEVELOPMENT.md` how to run the tests.

---

## 1. Summary

Ridge is an integrated landscape design system that makes **QGIS and Blender fully interoperable
through IFC 4.3**, the open buildingSMART standard. All design data lives in standard IFC files;
QGIS (plan, GIS, drafting) and Blender (3D, grading, visualisation) are two editors of the same
model, readable by any IFC software. Ridge builds on **IfcOpenShell** and **Bonsai** and adds
landscape-specific capability where none exists.

Where it stands (0.105.57, 24 Dec 2026): one IFC file holds terrain, grading, plants, hardscape, structures,
soils, GIS context, surveys, point clouds, **phases** and **iterations**. The source DEM stays the terrain truth;
the IFC carries a light, verified view of it in **accuracy zones**, meshed as Terrain Precision says. Each phase's
terrain is a **starting terrain plus an ordered list of operations** (TIN surveys, Areas, Alignments with
cross-sections by station, retaining walls), regraded tile by tile and only where something changed, then finished
(paving that holds its ground, hardscape break lines, the graded ground meshed once). Around that: hardscape with
real layers (assemblies), stairs, linked and scanned buildings (Ridge Points), spot elevations; planting (a species
library, plant models and their looks by season and snow, Forests, Planting Areas, growth, clearing, habitat
pattern); soils and the ground as a closed solid; carbon; water (ponds, the whole site's runoff, SWMM), snow, wind
studies (NOAA's records, OpenFOAM); textures; sections, plans and the Work Area; the DXF export; Undo and Redo;
Working Together (merge on save); Crop project. Both apps draw **one shared panel description** in six tabs (General,
Views, Geo, Bio, Anthro, Lib), every list keeping one standard (§9.4), and edit the same elements.

This document says **how Ridge works now, and why**. How it came to be is kept apart: each version in
`docs/CHANGELOG.md`; every decision, dated, in `docs/DECISIONS.md`; reviews, plans and contributors' notes in
`docs/briefs/`. Where to start is `docs/README.md`.

## 2. Goals and principles

Ridge serves the goals of RDG's workflow vision: fast, organised, precise, interoperable, versioned,
multi-user, beautiful in output, with native, parametric plant management.

1. **Don't reinvent the wheel.** Use open standards and existing tools; build only what is
   landscape-specific or missing (§3).
2. **IFC is the single source of truth.** `.blend` and `.qgz` files hold presentation only;
   deleting them loses no design data. Source surveys (DEMs, point clouds) stay in their own files
   and are referenced from the IFC (relative path + fingerprint).
3. **Logic lives in the core, not the hosts.** Ridge Core is app-independent and tested; the
   plugins translate and display. This is the main forward-compatibility strategy.
4. **Standard IFC first.** Standard entities and property sets wherever they fit; `Ridge_*`
   property sets only where nothing standard does, documented and (planned) machine-checked.
5. **Never lock the firm in.** Any project can be ejected to the QGIS + AutoCAD workflow (§13).

Principles added while building:

6. **The DEM is the terrain truth; nothing is one-way.** Everything downstream (IFC terrain, zones,
   rasters, contours, display meshes) is regenerable; zones, project areas and operations can be
   changed at any time without loss.
7. **Never fail silently.** If something can't be done (no property outline, DEM missing,
   simplifier unavailable), Ridge says so in plain words. Several early bugs were silent fallbacks.
8. **Rebuilds are safe.** Terrain is never removed before its replacement is complete (§5.5).
9. **The two apps look and behave the same**, apart from genuinely app-specific controls (§9.1).
10. **Fluid ownership.** Any element can be edited in either app (or other IFC software) and comes
    back up to date at full precision.

### 2.1 Working principles (Fen's list; checked before writing anything)

A running list kept by RDG; new items are appended. Every change is checked against it.

1. **Leverage existing components.** As far as possible use existing, out-of-the-box components
   and the defaults of existing software (QGIS, Blender, Bonsai, IfcOpenShell, their libraries).
2. **Verify headless before sending.** Run everything headless (all three test suites, real RDG
   data where it matters, rendered pictures of maps, panels and reports) before a build goes out.
3. **Object-oriented where there is identity or state.** Things that have identity or state are
   classes with clear responsibilities: the project, phase and state registries, element and
   operation kinds, sessions, readers, analyses. Pure calculations (simplification, sampling,
   volumes, contouring) stay plain functions. Existing modules are converted as they are touched.
   (Wording agreed 261119; it replaces "new code is written as classes", which CONTRIBUTING.md
   contradicted.)
4. **Consistent naming.** Names are the same across both apps' layers (QGIS groups and layers,
   Blender collections) and between those and the panels: one table, `ridge_core.naming`.
5. **Matched panels.** Panel design, naming, look and feel match across both apps, using each
   app's own defaults wherever they exist; app-specific differences are the exception.
6. **Never fail silently.** Say what went wrong, in plain words (see 7 above).
7. **Derived data flows one way.** Contours, rasters, display meshes and analyses are cut from the
   finished terrain and never feed back into it or into each other (the "firewall").
8. **Every reported bug gets a test** that reproduces it before it is fixed.
9. **Status bars always show actual status**: a real percentage and what is happening, from Ridge
   Core's own reporting (`ridge_core.progress`), never a bar that only moves.
10. **Check in before starting any major rewrite**, and wait for the go.
11. **Civil 3D's way first** for terrain methods RDG relies on; any idea beyond it is offered as a
    suggestion, not built in.
12. **Every control has hover text** that says what it does and gives its shortcut, if it has one
    (261120). The texts live once in `ridge_core/panel` (`TIPS` in its `texts.py`, `LIST_TOOLS`), so both apps
    say the same.
13. **The panel's layout stays the same in both apps** and from one version to the next, unless an
    app can't do something (then the difference is named in §17). Icons are each app's own
    standard ones.
14. **Every info line is one line**, never wrapped: a long one ends in "…", and the whole text
    (with any further detail) is its hover text (0.8.7; `panel_qt.OneLine`, Blender's
    `lists.info_line`). Details that need more room open on demand (the status line's details).
15. **Nothing is done again unless what it depends on changed** (0.24.0, Fen 261204: "when things
    are refreshing, only changed items are refreshing"). Read a property through
    `pset_cache.cached_pset`; redraw after a Refresh only when `HostSession.redraw_needed`; give
    anything costly a key of what it was made from and skip it at the same key. A slow step that
    runs when nothing changed is a bug, with a test that counts the work.
    Fen 261211, after two reviews in which most faults and most slowness came from this: "Nothing should
    refresh that hasn't been changed, unless necessary." It is the first thing to check in any change, and from
    0.51 it is guarded for everything at once, not feature by feature: **the quiet Refresh test** in each app
    (a project with one of every kind of thing; Refresh; Refresh again; the second must write nothing to the
    file, draw no layer or object again, and rename nothing). A new kind of thing is added to that project.
16. **At every build, the open issues on GitHub are read first** (Fen 261212): `gh api
    "repos/RDG-coop/ridge/issues?state=open"`. Each open issue or bug is addressed in the build (a test that
    reproduces it, the fix, a comment on the issue saying which version has it), or, where it needs Fen's
    discretion (a design question, something that cannot be reproduced without more from whoever reported it),
    brought to him with what is known. What was done with each goes in the build's report and in STATUS.

### 2.2 Rules the reviews left (from 0.50; each has a test)

What principles 6, 7 and 15 mean in practice, from the faults found on Site A
(docs/briefs/2026-12-11-claude-review-0.48.md):

1. **What Ridge draws is never an element.** In Blender only `view.ELEMENT_KINDS` can be read as the user's work.
   A new kind of drawn thing needs nothing; a new kind of element is added there.
2. **Refresh twice, and the second changes nothing in the file.** Whatever Refresh writes keeps the key of what it
   was made from and is left alone at the same key. The test compares every entity's number before and after.
3. **A key holds what the thing is made from, and nothing else.** Never a count of everything written, or of every
   edit: then anything at all makes it again.
4. **Look comes from geometry and plain materials where it can.** A material that reads values from the mesh's
   points must stay well under Blender's viewport limit (14 a material); a real cut is the same in every view.
5. **An id from the panel means the open state's element.** Session functions go through `_operation(guid)`.
6. **What Ridge remembers about the view can be dropped at any time.** Undo, Redo and a file loaded drop it
   (`stage.reset`); everything must draw correctly from the scene and the IFC alone.
7. **Every new thing the stage draws gets a check** in `selfcheck.problems`, so Check the view covers it in the
   real window, where the tests cannot go.
8. **A report says what was done, never what exists** (0.51). `refresh.refresh`'s counts are of what was written;
   a count of what there is reads as "changed" (it made QGIS draw every layer again at every Refresh).
9. **An object Ridge draws is given new data through `display._put_data`** (0.51): nothing touched when it holds the
   same; the old data gone before the new is named. A new kind of drawn thing goes into the quiet Refresh test's
   project (`blender/tests/test_stable_blender.py::test_the_quiet_refresh`; QGIS:
   `test_a_refresh_with_nothing_changed_draws_nothing_again_with_hardscape_in_the_project`).
10. **What a module remembers about a project is emptied in `drop_caches` or `stage.reset`**, or is on the test's
   list with why it is not a project's (`test_everything_remembered_is_let_go`).
11. **The ground's solid is closed, whatever cuts it** (0.52): `ground_solid.edges_open` and `upright_gaps` are 0
   for every work area and section, with the soil and without. The tests grade the ground in waves so an edge
   crosses from cut to fill again and again (`test_the_ground_is_closed_where_an_edge_crosses_from_cut_to_fill`);
   Check the view runs the same two checks on the ground as drawn.
12. **Every change to the IFC is in a step of Undo** (0.53, `ridge_core.history`). The model is recorded all the
   time; an action ends by marking a step (`HostSession.step`; Blender: `undo.done`, which every operator and
   every panel field's function goes through: `test_every_operator_and_every_panel_field_marks_its_step`).
   Whatever a step did, stepping back leaves the file exactly as it was (the tests compare every entity).
13. **After Blender's Undo or Redo, Ridge draws nothing and takes nothing out of Blender** (`undo.settle`). The
   scene Blender put back is the scene of that step, Ridge's drawings with it; Blender's Redo counts on every
   object and mesh of the step still being there, and re-making the ground after an Undo brought Blender down at
   the next Redo. Never work on Blender's data from inside its undo handler.
   **Never ask Blender for an Undo step from inside a running operator** (`ed.undo_push` there). Such a step is
   not sound to come back to: on Site A, Redo after it left the scene's collections pointing at objects
   that were gone, and Blender stopped. Every operator of Ridge's that can change anything carries Blender's own
   "UNDO" option instead (`undo.watch` gives it), so Blender records the step when the operator has finished;
   the ones that change nothing are named in `undo.NO_STEP`, and Save in `undo.SAVES` (watched, no step of
   Blender's). Only what ends outside any operator asks for its own step (a background Refresh).
  (Whether that step was itself at fault, or only the first place Blender's stale collection list showed, is not settled: Blender's own step is how Blender means it either way.)
   **Blender's own lists are let go first** (`undo.fresh_lists`, the first thing the handler does): after its
   Undo or Redo Blender 5.3 can keep the list a collection remembers of everything under it (`all_objects`) when
   a collection under it changed; reading it stops Blender, Ridge loaded or not
   (`test_after_blenders_undo_a_collections_remembered_list_is_let_go`).
14. **Record through the model's own `begin_transaction` / `end_transaction` only by way of `history`**: on a
   model Ridge records these are guarded (`history._guard`), because IfcOpenShell's own functions begin and
   discard transactions of their own (`api.alignment`), which threw away Ridge's.
15. **What one routine made is that routine's to take away, and a check looks at what is on screen** (0.56.1).
   The cut's copies of the terrain live in the terrain's collection; the whole redraw cleared them out with
   whatever else it had not just made, the cut found its key unchanged and a hardscape's copies still there,
   and no terrain was shown, while Check the view (asking "is any copy there?") said nothing was wrong. The
   redraw leaves the cut's copies alone; the cut is made again when a mesh it made copies of has none
   (`section_solid.missing`); and Check the view asks of the scene itself: is the terrain to be seen, has every
   mesh the cut switched off its copy, does the terrain's cut edge lie on the ground's solid
   (`selfcheck.cut_edge_gap`, within 0.25 ft). `test_a_whole_redraw_keeps_the_terrain_under_a_cut`,
   `test_the_view_check_sees_a_terrain_that_is_not_shown`,
   `test_the_view_check_measures_the_terrains_cut_edge_against_the_ground`.

## 3. Platform baseline and reused systems

Baseline: **Blender 5.3** (5.1+ supported, tests on 5.2), **Bonsai 0.9**, **QGIS 4.0.3** (3.34 to
4.x supported), **IfcOpenShell 0.9**, **IFC 4.3 (IFC4X3_ADD2)**, macOS Apple Silicon primary,
Windows secondary. Structured to port to IFCX (IFC5).

| System | Used for | Status / notes |
|---|---|---|
| IFC 4.3 | Schema: earthworks, TIN terrain, vegetation, courses and pavements, alignments, work schedules | Built on |
| IfcOpenShell 0.9 | IFC read/write (`ifcopenshell.api`), placement, groups, sequence (phases) | Built on; LGPL-3.0 |
| Bonsai 0.9 | Native IFC authoring in Blender; Ridge runs alongside it (hybrid mode, §9.3) | Built on; GPL-3.0 |
| Saikei Civil (in Bonsai) | IFC alignments and road corridors | **Planned**: write compatible structures for road-like work |
| Blender | 3D, rendering; Geometry Nodes for display and instancing only | Built on |
| QGIS 4 | GIS context, plan editing, rasters, point clouds | Built on |
| pydelatin | Terrain simplification to a vertical tolerance (Delatin) | Built in; bundled in Blender since 0.6.2 (no Intel-Mac build) |
| **PythonCDT** | Constrained Delaunay triangulation for TIN operations (MPL-2.0) | Built in 0.6.3; chosen over Triangle (licence) |
| Shapely / GEOS | 2D geometry, outlines, zones, simplification checks | Built in |
| numpy | All terrain arithmetic | Built in |
| GDAL (QGIS) / tifffile (Blender) | DEM reading; terrain rasters, VRTs | Built in; tifffile bundled in Blender |
| laspy + lazrs | Point clouds (COPC levels of detail, LAZ) in Blender | Built in; bundled |
| QGIS point cloud providers | Streaming COPC display | Built on |
| pyproj | CRS, units (US survey foot) | Built in (QGIS side) |
| ifcmerge (Rust port) | Three-way IFC merge on save | Built in; GPL-3.0, separate program |
| manifold3d | Fast manifold booleans for corridor cut/fill | **Open**: benchmark with the grading engine |
| IfcTester (IDS) | Validating the Ridge Profile | **Planned** |
| IfcDiff, git, Git LFS | Review and versioning | **Planned** (git by hand today) |
| ezdxf | DXF | Not used: Ridge writes its own R12 DXF (§13.1); one test reads with it |
| Sverchok | Not used (ties the system to Sverchok); referenced only for ideas | Decided 261105 |

## 4. System architecture

| Layer | Role | Status |
|---|---|---|
| Ridge Profile (+ IDS) | The contract: how Ridge uses IFC | Partial (0.8: `ridge_core.profile`, checked by the tests; IDS planned) |
| Ridge Core | Pure Python on IfcOpenShell; all logic | Built |
| Feature registry | Features plug in (IFC mapping, rules, engines, UI) | Partial (0.8: `ridge_core.kinds`; terrain operations plug in) |
| Host adapters | Ridge for QGIS, Ridge for Blender: UI and display | Built |

### 4.1 Ridge Core (Built)
Pure Python, no QGIS or Blender imports, shipped inside both plugins (`intake/`, which needs GDAL and pyproj, only in
QGIS's). **Every module and the rule to keep when touching it: the map in `AGENTS.md`** (kept complete by
`tools/check_docs.py`); it is not repeated here.

**Its layers** (0.104.0, the outside review of 0.102.0; `tools/layers.py`), each importing only from its own or a
lower one:

| Layer | What | Modules |
|---|---|---|
| 0 kernel | the project and its file, units, properties, the registry of kinds, Undo, states and phases, the log | `project`, `units`, `inputunits`, `pset_cache`, `profile`, `kinds`, `history`, `states`, `phases`, `edits`, `listorder`, `naming`, `log`, `progress`, `util` |
| 1 terrain | the ground: surveys, tiles, zones, sampling, TINs, operations, the regrade and its finish, cut and fill | `survey`, `terrain`, `zones`, `sampling`, `tin`, `operations`, `regrade`, `refresh`, `finish`, `earthworks`, `groundsource`, `terrain_display`, `facets`, `background`, `opresults`, `contours`, `pdaltools`, `context_read` |
| 2 features | what a design is made of and every analysis | every module not named in another layer |
| 3 presentation | the panel, the standard lists, the session and its services, reports, exports, Help, Check project | `panel`, `listkinds`, `hostsession`, `report`, `cadexport`, `arexport`, `diagnostics`, `hud`, `eject`, `helpdocs`, `checkproject`, `hudservice`, `togetherservice`, `readoutservice`, `timelineservice`, `sectionservice`, `analysisservice`, `plantingservice`, `scanservice`, `soilservice`, `assemblyservice`, `hardscapeservice`, `clearingservice`, `habitatservice`, `structureservice`, `soilcarbonservice`, `cadservice`, `workareaservice`, `libraryservice`, `plantservice`, `spotservice`, `annotateservice`, `xsectionservice`, `alignmentservice`, `contourservice`, `slopeservice`, `wetnessservice`, `railservice`, `elevationservice`, `dxfservice`, `precisionservice` |

Today's upward imports are listed in `core/tests/layers_allowed.txt`; `core/tests/test_layers.py` fails a new one,
and the list only shrinks. `python tools/layers.py` gives them, the modules tangled in one loop and each module's
reach (0.104.0: 136 modules, 43 upward imports, 72 tangled; 0.105.0: 141 modules, 43; 0.105.9: 173 modules, 37, 74 tangled: `contours`, `pdaltools` and `context_read` filed in the terrain layer, where what they read is; a station name's length in `naming`; the page writer out of `report` into `svgpage`).

**The session, composed** (0.105.0, the review's R5, one feature at a time): `HostSession` keeps the project, the
state and phase, the changed flag, Undo's steps and Refresh; a feature's part of the session is a service beside the
feature, given the session and reached as an attribute. One that holds the site's own data is let go with the project (`drop_caches`: Wind's); one that holds view settings outlives it, as those settings did on the session. The first is
Wind's: `session.wind` (`windservice.WindService`: stations, the record, the studies' options, runs and results, a
plant's exposure). Then the HUD's: `session.hud` (`hudservice.HudService`: what a click picked, its settings, a change); then (0.105.1) Working Together's: `session.together` (`togetherservice.TogetherService`: who has the file open, the file changed on disk, conflicts, the team's history), and the HUD readout's: `session.readout` (`readoutservice.ReadoutService`: its settings and its table), and the timeline's: `session.timeline` (`timelineservice.TimelineService`: the year and season shown, the plants' life), and Section Views': `session.sections` (`sectionservice.SectionService`: the list, the lines, the cut, the drawing; the soils' part of a section's drawing stays a hook on the session, `_section_extras`); then (0.105.2) the terrain analyses' (`session.analyses`) and Planting Areas' (`session.planting`); then (0.105.3) water's and snow's (`session.water`: what was worked out for the state and the season's day, let go with the project), and Ridge Points' (`session.scan`: the file chosen is this computer's, and outlives a project), and the soils' (`session.soils`: its view settings outlive a project; the soil in a section and in the rail preview stay hooks of the session); then (0.105.4) Lib's assemblies and materials (`session.assemblies`: the list's filter and the assembly being edited) and hardscape (`session.hardscape`; an Area's spots and break lines inside it stay with the session, for now a mixin of their own, `AreaInsideMixin`); then (0.105.5) clearings (`session.clearings`), Habitat Pattern (`session.habitat`, let go with the project), soil carbon (`session.soilcarbon`, the same) and Structures (`session.structures`); then (0.105.6) plants (`session.plants`: the list, a plant's and a species' options, Lib › Plants; `plants_pending`, a change waiting for Refresh), the office plant library (`session.library`), linked CAD drawings (`session.cad`) and Work Areas (`session.workareas`; the standard lists' `kept_*` stay on the session). A setting of a service is read through it (`session.timeline.season_day`), never by name on the session. Then (0.105.7) Spot elevations (`session.spots`), Cross-sections (`session.xsections`) and the Alignments' stations, vertices and profiles (`session.alignments`), out of the operations' part; then (0.105.8) contours (`session.contours`: their view settings, the overlay, New Contours; QGIS's session draws the overlay from its own contour files), Slope Analysis (`session.slope`) and the Wetness Index (`session.wetness`), and the rail preview and the Limit of Grading (`session.rails`: their switches outlive a project, what was worked out goes with it in `drop_caches`); then (0.105.9) Color by elevation (`session.elevation`), the DXF export (`session.dxf`) and terrain zones and Terrain Precision (`session.precision`: Draft and Exact, each zone's mesh, Graded ground, the presets, the performance test). What is still a mixin of `HostSession`: the operations and phases (`PhaseOpsMixin`), an Area's inside list (`AreaInsideMixin`) and what every part shares (`ContextMixin`: the standard lists' `kept_*`, the office coordinate system; `ListOrderMixin`; `ProjectToolsMixin`). That is where R5 stops: the session keeps the project, the state and phase, the operations, the lists' machinery, Undo and Refresh.

**One cut** (0.105.9, the outside review's R8): a Work Area, a Plan and a Section are three kinds of one thing, what of the model stays in view, said once in the core as blocks of planes (`viewcut.work_area`, `viewcut.plan`, `viewcut.section`, together `viewcut.combine`: the work area first, a section within it, a plan with them; `viewcut.kept` asks which points stay). Each app applies them its own way (Blender: `section_solid.blocks`, bisect and caps). Their records are still three stores (`workarea`, `plans`, `sectionviews`); one store would change the file, and waits for a reason to.

### 4.2 Feature registry (Partial: element and operation kinds built 0.8.0)
New capability (a profile component, element type, analysis, export) is added by registering a
feature module, not by editing the core: its IFC mapping, IDS rules, engine functions and UI.

**Built:** `ridge_core.kinds`. Every sort of element Ridge manages is an `ElementKind` registered
by the module that owns it (terrain surface, plant, object, pad, TIN, TIN input, earthworks, point
cloud, analysis); the rest of the core asks the registry (`kinds.of(element)`,
`kinds.carries_forward(element)`) instead of testing IFC classes and property sets by hand. A
terrain operation is an `OperationKind`, which says what it contributes to change detection
(`signature`), how far it can reach (`reach`), how it changes the terrain (`apply`, given a
`regrade.RegradeRun`) and what the panel shows for it (`options`, `set_option`; its fields in
`panel.FIELDS` under the same key). The regrade runs whatever kinds are registered, so **a new
operation kind (corridor, wall, swale) is one class and one `register` call**, with no edit to
the regrade, the fingerprints, the phases or either app. `core/tests/test_kinds.py` proves it
with a kind defined in the test.

**Planned:** registering a kind's IDS rules and its display in each app the same way; analyses
and exports as registered features.

### 4.3 Where to add what (0.105.10, the outside review of 0.102.0's R9)
Each kind of thing has one place it is registered; none needs an `if` added elsewhere.

| To add | Write | Register it | Its test to copy |
|---|---|---|---|
| A terrain operation | an `OperationKind` (`signature`, `reach`, `apply`, `options`) | `kinds.register` in its own module; its fields in `panel.FIELDS` under its key | `core/tests/test_kinds.py` |
| A pass after a phase's operations | a `regrade.Pass` (`key`, `applies`, `apply`, `signature`) | `regrade.register_pass` | `core/tests/test_regrade_passes.py` |
| A list | a `listkinds.KeptList` (its rows, options, +, rename, bin, buttons) | `@listkinds.register`; a section and rows in `panel/layout.py`; at most one small class an app for what it draws again (`lists._KeptApp`, a `dock._Kept` subclass) | `core/tests/test_plantareas.py::test_clearings_are_a_standard_list` |
| A cut of the view | a function in `viewcut` returning blocks of planes | `viewcut.combine` takes it; each app applies blocks | `core/tests/test_viewcut.py` |
| A feature's part of the session | a service class given the session (`<feature>service.py`) | a property on `HostSession`, under "the session's services"; named in `tools/layers.py` | any `*service` module |
| A property in the IFC | the value written with `RidgeProject.set_pset` | declared in `profile.py` (the tests fail if they differ) | `core/tests/test_profile.py` |
| A label or hover text | its key in `panel/texts.py` (`LABELS`, `TIPS`) | used by its row or field | |
| A module | the file | a line in `AGENTS.md`'s map (`tools/check_docs.py` fails without it); its layer in `tools/layers.py` if not a feature | |

### 4.3.1 The standard lists, and the lists that stay their own (0.105.13)
Seventeen lists are standard (`listkinds`): Plans, Work Areas, Sections, Ponds, Seasons, Textures, Wind studies,
Clearings, Spot elevations, Habitat Pattern, Materials, Soils, Structures, Terrain Analysis, Slope classes, linked
CAD drawings, Cross-sections. `core/tests/test_listkinds.py` holds every one to the same: its + choices have their
words and hover texts, a choice or a button it doesn't have is refused, its rows are the panel's Items.

These stay their own, each for what it does beyond rows, options, +, rename and the bin:

| List | What it does beyond the standard |
|---|---|
| Terrain Operations | its check runs an operation; a change waits for Refresh, with a preview; several kinds under one +; the stations, vertices and inside lists hang from the picked row |
| Hardscape | waits for Refresh with its outline in red; a retaining wall's row is derived, not removed; stations of its own |
| Plants, Lib › Plants | rows by type, species and plant, filtered; a setting acts on the plants selected in the view; the LandFX schedule |
| Planting Areas | its plants drawn again; a mix list of its own; an iteration's copy picked after a change |
| Assemblies | edit mode: a draft, saved locally or to the office library (asked twice), or dropped; a layers list of its own |
| Phases, Iterations | the tick switches everything shown; their bins ask and move what was in them |
| Point clouds, Objects, Context | rows are what a file or a layer holds; their eyes are the app's own |
| the lists under a row (stations, vertices, layers, pieces, mixes, conflicts) | rows of the picked row above them |

Moving one of these is a change to how it behaves, not a tidying: decided with Fen, one at a time, each with its
own tests in both apps.

## 5. Data model in IFC

### 5.1 Ridge Profile and IDS (Partial: profile built 0.8.0; IDS planned)
**Built:** `ridge_core.profile` declares every `Ridge_*` property set: the entities that carry
it and, for each property, its type, what it holds and whether it is authored or derived. The
core tests fail if the code writes a property the profile doesn't declare, so the two can't
drift. `profile.write_templates(path)` saves it as standard IfcPropertySetTemplates in an IFC
project library, which Bonsai and other software can load.

**Planned:** the Ridge Profile documents how Ridge uses IFC; its machine-readable form is an IDS
file validated with IfcTester. IDS does not make files proprietary: Ridge files stay plain IFC, openable and
editable anywhere, and the IDS does not travel with them. It detects data lost when files come back
from other software and can be published for consultants. Until it exists, the conventions are
this document and the core's tests. Custom properties use `Ridge_*` sets; each element type has
**authored** attributes (designer-set, editable anywhere) and **derived** ones (regenerated, never
edited).

### 5.2 Project structure and chunks (Built: single file + chunk groups; Planned: federation)
A project is **one IFC file**. Every element belongs to a logical chunk through a standard IfcGroup:

| Chunk | Contents | Principal IFC entities |
|---|---|---|
| Main (Project + Context) | Setup, georeferencing, states and phases registries, GIS context, armatures (planned) | IfcProject, IfcSite, IfcMapConversion, IfcAnnotation |
| Terrain + Grading | Survey terrain, zone surfaces, phase tiles, pads, TINs, earthworks, point cloud surveys | IfcGeographicElement (TERRAIN), IfcTriangulatedIrregularNetwork, IfcEarthworksCut/Fill, IfcAnnotation |
| Hardscape + Structures | Mesh elements, later paths, walls, curbs, buildings | The class of each object's kind (§5.10): IfcWall, IfcStair, IfcPavement, IfcKerb, IfcRailing …; IfcBuildingElementProxy for "Other"; later IfcCourse, Bonsai elements |
| Planting | Plants | IfcGeographicElement (VEGETATION) + types |
| Entourage + Objects | Stones, furniture, vehicles, signage | The class of each object's kind (§5.10): IfcFurniture, IfcSign, IfcVehicle, IfcLightFixture, IfcGeographicElement (stones) …; IfcFurnishingElement for "Other" |
| Design Drawings (planned) | Drawings, sheets, annotations | IfcAnnotation, IfcDocumentInformation |
| Library (planned, cross-project) | Species types, profiles, object types, asset references | IfcProjectLibrary, IfcGeographicElementType |

**Federation** ("Split into chunks" / "Merge chunks") stays an optional storage mode for very large
projects (Planned). A separate write-once **survey IFC file** was designed and **deferred**: accuracy
zones solved the size problem (Nov 2026).

### 5.3 Georeferencing and units (Built)
**Lengths typed in the panels** (0.56.5, Fen 261213): every length field has a feet or inches pulldown beside it
(`ridge_core.inputunits`; in a metre project, metres or centimetres). The choice is per field and kept with the
project (`Ridge_InputUnits` on the IfcProject, one property per field); what is stored is always the project's
unit, so the choice changes only what is typed and shown. Not yet in the stations table or the profile dialog.
CRS by EPSG through IfcProjectedCRS; IfcMapConversion carries a local origin near the site. **New
projects are drawn in the CRS's own unit, except a CRS in US survey feet, which gives international
feet** (0.11.1, Fen 261123: survey feet are being retired; buildingSMART's PJS001 accepts only the
international foot). IfcProjectedCRS.MapUnit stays the CRS's unit (Ridge defines the **US survey
foot**, 1200/3937 m, missing from IfcOpenShell) and IfcMapConversion.**Scale** records the 2 ppm
between the two (0.999998 survey feet to the foot). Every crossing between map and local coordinates
goes through `RidgeProject.to_local_xy / to_map_xy`, `map_points / local_points`, `geom_to_map /
geom_to_local` and, for rasters, `local_gt` with `local_origin`; X and Y are scaled, heights are not
(as IFC 4.3 applies Scale). Older files, drawn in survey feet with Scale 1, open and work as before
(not converted: Fen had none to keep). Ridge reads units from the PROJ definition (QGIS 3.34
misreports survey feet), and always passes project units to IfcOpenShell's placement API (which
assumes metres). Each would otherwise cause silent errors of 2 ppm to 3.28×. **Areas and volumes are declared in the project's own
units** (0.8.0: square and cubic feet of the same foot in a feet project; before, the file declared
square and cubic metres, so other software showed m³ in a feet project; stored quantities are
converted when an older file is opened; the panels show cubic yards as before). The
IfcProjectedCRS also carries the CRS's name, geodetic datum and projection (from pyproj) and a
**vertical datum** asked for in the New project dialog (prefilled NAVD88 for NAD83 systems; a
horizontal CRS doesn't say what heights are measured from). Every file is stamped with the Ridge
version that wrote it (IfcApplication and `Ridge_Project.RidgeVersion`) and a **file format
version** (`Ridge_Project.FormatVersion`, 2 since 0.8.0): `RidgeProject.upgrade()` brings older
files up to date when opened and refuses, in plain words, a file from a newer Ridge.
**Coordinates are stored to 0.001 project units** (saves about
3× faster; older files are rounded once on open). In Blender **Z is true elevation**; X/Y are offset
to the local origin (state-plane values would lose precision in 32-bit coordinates).

### 5.4 Surveys (Built)
A survey is a dated record of existing conditions, referenced, never embedded:

- **DEM**: `Ridge_Survey` property set + IfcDocumentReference (relative path, SHA-256, window,
  geotransform, survey date). It is the source of the survey terrain (§5.5).
- **Finding source files** (0.8.0, `ridge_core.sources`): the IFC holds a path relative to the
  IFC, the file name and a fingerprint, and **nothing about any one computer** (0.7.0 also wrote
  the full path on the Mac that made the file, account name included; it is removed when the file
  is opened). A source is looked for at its relative path, beside the IFC, where it was last found
  on this computer (remembered in the Ridge cache), then by name anywhere in the project folder;
  every candidate is checked against the fingerprint, so a different file with the same name is
  never used. Not found: the panel says so and offers **Locate DEM…**, which refuses a file whose
  content differs. **Collect files** copies the DEM and point clouds into a `Sources` folder
  beside the IFC and points the references there, so a project folder can be moved or handed
  over whole.
- **Point clouds**: COPC/LAZ files recorded as IfcAnnotation elements with an extent box (visible in
  any IFC software), `Ridge_Survey` (date, type, note), `Ridge_PointCloud` (file, sampled fingerprint
  of 33 blocks, count, CRS, bounds, alignment transform). QGIS streams COPC natively; Blender reads
  levels of detail to a point budget (default 3 M) with **Full detail here** for a box around the
  cursor. Measured: a 15.5 M-point COPC scan reads full-detail windows in a fraction of a second; a
  1.26 GB plain LAZ loaded a 2.9 M display in 40 s within 408 MB.
- The earlier "design basis" flag on surveys is **retired** (0.6.3): phases replace it (§5.6).

Planned for surveys: a **second DEM as a phase's start** (historic surveys); point-cloud ground
extraction as a TIN input or a new DEM; alignment of local scans to state lidar (the firm's rigid
and vertical-shear models); change detection between dates.

### 5.5 Terrain: survey terrain in accuracy zones (Built 0.6.0–0.6.2)
The IFC carries a **regenerable view of the DEM**, verified at **every DEM cell** (re-simplified
until all pass), in three zones:

| Zone | Default tolerance | Form |
|---|---|---|
| Project area (any polygon) | 0.25 ft | 100 ft tiles: IfcTriangulatedIrregularNetwork, Delatin-simplified, full-resolution edges |
| Property (+ optional buffer) | 1 ft | one surface |
| Background (rest of the DEM) | 3 ft | one surface |

- Zone surfaces meet tiles and each other exactly. Settings live in `Ridge_Zones` (project area,
  property, tolerances, AllFine, Buffer). With no project area, the (buffered) property is tiled.
- **Survey accuracy** mode tiles everything at 0.25 ft; switching back and forth is lossless.
- **Grading or a TIN beyond the tiled area grows the project area automatically** (any shape),
  **incrementally**: existing tiles stay, only new tiles and the two zone surfaces are built.
- **Rebuilds are transactional**: a preflight (DEM readable, simplifier present) runs first; old
  terrain is set aside (`Status=RETIRED`) and only deleted once the new is complete, restored on any
  failure. (0.6.1 lost terrain in Blender when a rebuild failed; this cannot happen now.)
- New projects are zoned by default: property boundary required, project area optional, the
  outline layers kept as context so zones can be changed later. No outline → a clear error, never a
  silent "tile everything".
- Status (Existing/New) lives in `Ridge_Terrain` because IFC 4.3 has no standard status property
  for geographic elements. Standard IfcGroups list proposed tiles and the survey tiles they replace,
  so plain IFC users can toggle them.
- Measured (470-acre DEM, 3,970 × 3,915 cells): full resolution 31.8 M triangles / 1.49 GB; uniform
  0.25 ft 3.0 M / 158 MB (0.2.0); zones ~165 K triangles / 5.9 MB in tests, ~30 MB on RDG's file.

### 5.6 Phases and terrain operations (Built 0.6.3)
- **Phases** are an ordered list: **Existing** (starts from the survey) and
  **Proposed** (starts from Existing) to begin with; any number can be added before or after.
  Nothing is special about Existing: a Historic phase can go before it, and Existing can then start
  from it. A **current-conditions marker** (default Existing) labels phases Historic / Existing /
  Proposed.
- Standard IFC: an **IfcWorkSchedule "Ridge phases"** with one **IfcTask** per phase (Status gives
  the label), and **one IfcRelAssignsToProcess per element** (merge-safe: two people adding elements
  never edit the same relationship). This is the structure Bonsai's 4D tools read. **The task is
  the record of the phase** (0.8.0): its Name is the phase's name, `Ridge_Phase` on it holds what
  it starts from, its Base state and its place in the list, and an IfcRelSequence from the
  starting phase's task shows the start to other software. (0.6.3 to 0.7.0 kept the list as JSON
  text on the IfcProject and only mirrored it as tasks; see §6 for why that changed.)
- **Each phase has its own iterations** (its own Base plus iterations). Elements with no phase
  (context, surveys, survey terrain) show in every phase; built things (tiles, plants, objects)
  carry into phases that build on theirs, as that phase's Base had them; operations and earthworks
  stay in their own phase.
- **Phase terrain = starting terrain + operations, in list order.** The starting terrain is the
  survey or an earlier phase's finished terrain (its Base). Operations today: **TIN** and **Pad**;
  each has Order and Enabled, and an iteration can override them (switch off, reorder, change a
  setting) like any element. Timings and reports of the last run are kept in memory.
- **Refresh rebuilds only the current phase.** Later phases are marked **out of date** (their stored
  input signature includes the starting terrain's tiles) and catch up when refreshed; **Update**
  next to Starting terrain rebuilds the phase before first, or every earlier phase.
- Changed tiles are full-resolution DEM-grid tiles (`Status NEW`) assigned to their phase; the
  terrain shown for a state is its own tiles, else the nearest phase in its start chain, else the
  survey. Cut and fill (the IFC earthworks) are measured **against the phase's starting terrain**;
  the display can compare with the DEM or any other phase instead (0.6.6, `ridge_core.compare`;
  default: the Existing phase for later phases).
- Files from before phases are converted on open: Base, iterations, pads, proposed tiles, earthworks,
  plants and objects become the Proposed phase.

### 5.7 TIN operations (Built 0.6.3)
- **Inputs** are IFC elements (`Ridge_TinInput`): **breaks** (3D IfcIndexedPolyCurve), **spot
  elevations** (points) and an optional **boundary with holes** (the starting terrain shows through
  holes). Contours are breaks; a retaining wall is two breaks (top and toe, slightly apart in plan).
  Without a boundary (0.7.0): a **tight wrap** round the inputs (a morphological closing: gaps
  between neighbouring lines up to "Wrap gaps up to", default 100 ft, are bridged; wider bays and
  empty corners are left out; enclosed gaps stay in), plus a settable **Buffer** (default 5 ft).
  On Site C the outline now sits a median 5.9 ft from the inputs (was ~52 ft in places).
- **Import** from shapefiles in QGIS (DXF/DWG are converted to shapefiles in QGIS first): lines →
  breaks, points → spots, polygons → boundary. **Elevation is the geometry's Z unless an attribute is
  chosen.** Each TIN also has editable layers in QGIS, and a collection in Blender (curves for
  breaks, a Spots mesh, a boundary curve).
- **Curves follow the authored/derived rule** (§5.9): a break drawn as a Bezier in Blender is stored
  as an exact IfcBSplineCurveWithKnots ("Ridge.Bezier") beside the derived polyline that QGIS and
  the TIN use. In QGIS it is **read-only**; "Convert curves to polylines…" turns it into an editable
  polyline after the user reads and accepts the consequence.
- **Preprocessing**: optional **simplify** (Douglas–Peucker in 3D with horizontal and vertical
  tolerances, always keeping corners sharper than an angle); **resample** (adds points only; every
  original vertex and corner kept); coincident points merged and disagreements reported; boundary
  heights taken from the starting terrain so the TIN meets it exactly.
- **Never fails on messy input** (0.6.4–0.6.5): points snapped to 0.001 and merged; breaks split
  where they cross, touch or nearly overlap; anything the library still rejects is merged or
  left out, with points-only as the last resort. Missing or "no data" heights are filled along
  the line or the line left out. Every fix is marked where it happened (red circles; in QGIS the
  lines involved are copied to a "problem lines" layer) and counted in the TIN's options.
- **Triangulation**: PythonCDT constrained Delaunay, so no triangle crosses a break; crossing breaks
  are split and differing heights reported. **Minimize flat areas, as Civil 3D** (0.7.0, replaces
  the flat-top fix; `tin.FlatAreas`): *add points to flat triangles* (a point at the middle of each
  non-break edge of a triangle whose corners all lie on one contour) and *add points to flat edges*
  (a non-break edge on one contour whose opposite points are both higher or both lower), one pass,
  both on by default. Heights by linear interpolation along the chain of flat triangles to the
  first non-flat one; where the chain never leaves the contour (a top or valley head) the slope
  from outside continues inwards. Never more than 45 % of the contour interval. Ground between two
  different lines at one height stays flat. Site C survey: 90 % of contour points within
  0.58 ft of their breaks (was 1.78 ft without; median 0.10 ft); build 1.6 s.
- **Panel**: Simplify lines (and its tolerances) shown; everything else under **Advanced (TIN)**
  (resample spacing, wrap, buffer, offset, the two flat-area options). Saved settings from earlier
  versions are upgraded (`tin.settings`).
- **Survey check**: inputs compared with the starting terrain (typical and largest difference), with
  a warning for a consistent offset (datum or units) and a **vertical offset** setting.
- The result is sampled at **every DEM cell** inside the boundary: breaks are honoured to DEM
  resolution (~1.15 ft on the RDG site). See flags (§17).
- **In Exact, a TIN's tiles are the zone's mesh of it** (0.82.0, #67 option A; Fen 261216: "those long triangles
  are killer"; `tin.zone_tile`): the TIN read at the tile's own DEM cells and meshed as Terrain Precision says for
  the project area (Quality TIN, Grid, …), within its tolerance; its outline a break line; outside it the tile as
  it was. Along a tile's edge, the cells where the TIN bends more than the tolerance (inside it by a cell or more),
  read in their coordinates' order, so the tile beside it keeps the same; a cell outside the tile's own triangles
  takes the ground round it (the tiles beside it too). A tile the TIN covers any of goes through it. Its contours are
  within the zone's tolerance of the survey's (0.65.0 to 0.81.0 put the TIN's own triangles in, with every ground
  point inside it: on Site A 47,000 of 109,000 graded triangles were slivers). With no DEM record, the TIN's own
  triangles as before (`tin.exact_tile`).

### 5.8 Pads and earthworks (Built 0.1–0.6; pads are Areas since 0.8.6, §5.9)
- **Pads** (IfcAnnotation: polygon, elevation, daylight slope) were the stand-in grading source until
  the grading engine. **0.8.6: every pad becomes an Area when a file is opened** (same outline,
  elevation and daylight slope, as a profile with cut = fill), with the same results; `pads.py` is
  kept as a thin layer so older scripts keep working.
- Each tile a pad reaches is rebuilt at full DEM resolution, per iteration; only reachable tiles
  are read, and states whose inputs are unchanged are skipped.
- **Earthworks**: per grading source and state, IfcEarthworksCut / IfcEarthworksFill with a footprint,
  a closed 3D solid and standard quantities (`Qto_EarthworksCutBaseQuantities.UndisturbedVolume`,
  `Qto_EarthworksFillBaseQuantities.CompactedVolume`) plus `Ridge_Earthworks`. Volumes by the grid
  (prismatic) method at DEM resolution; tile seams counted once. Red = cut, green = fill; unchanged
  ground keeps the terrain colour (rounding differences below 0.01 are ignored).
- **Cut and fill display** (0.6.6–0.6.7): against a chosen terrain (start, DEM, any phase), changes
  below a display threshold (default 1 inch) left out so the terrain shows through, a solid outline
  around each cut and fill area, colours from light at the threshold to full at 3 ft.
- Planned: cuts voiding the terrain through IfcRelVoidsElement (IFC's CSG subtraction).

### 5.8a Terrain analysis: cut and fill per elevation band (Built 0.6.7)
For floodplain compensatory storage: within a drawn **area**, the change between this phase's
refreshed terrain and the chosen comparison terrain is split into **elevation bands** (1 ft by
default, optionally only below a **top elevation**), and each band's cut, fill and net are found in
isolation, two ways (`ridge_core.analysis`):
- **Sections, average end area** (the engineer's method): sections across a **baseline** every
  interval (10 ft by default), clipped to the area; each section's cut and fill areas per band; volumes
  between neighbouring sections = average area × distance. Without a drawn baseline, the area's long
  axis (shown dashed).
- **Grid, exact**: each DEM cell's column between the surfaces, split by band (a check on the
  sections; equal to the whole-site cut/fill when the area holds all the change).
- The definition (area, baseline, settings) is an IfcAnnotation with `Ridge_Analysis`; results are
  derived, kept in memory.
- **Report** (`ridge_core.report`, SVG pages, tabloid): a summary (net per band chart, the table
  with the grid check, a key plan), the sections tiled along the baseline with bands labelled, and a
  plan per band; a CSV table. QGIS binds the pages into one PDF (Qt's PDF writer).
- **QGIS**: a group "Terrain analysis: <name>" with Area, Baseline, Sections and Cut and fill by band.
  **Blender**: one solid per band and kind ("Cut 1044–1045"), in place, each carrying its volume
  (checked against the mesh's own volume in the tests).

### 5.8c Terrain Mode and Terrain Precision (Built 0.9.0)
Fen's request (261121): a **Terrain Mode**, Draft or Exact, at the top of Terrain, and under
Advanced terrain a **Terrain Precision** with a heading for each mode: for each zone (project area,
property, **surroundings**: the word used everywhere for what was "background") a **tolerance** and a
**mesh type** (Grid / Triangles), and for the property a buffer around its line
(`ridge_core.terrain_display`, `Ridge_TerrainPrecision` on the IfcProject).
- The tolerance means the same for both mesh types: the most the terrain drawn may differ in height
  from the DEM. A grid takes every N-th DEM point, the coarsest N within the tolerance (99.5% of
  points, measured once per DEM: `BackgroundTerrain.stride_errors`; at most 2.4 million points);
  triangles are the DEM simplified to it (Delatin). Replaces 0.8.7's "every N-th point" spacing.
- **Exact** is what is stored: its tolerances and buffer are the zones' (`Ridge_Zones`), the stored
  terrain is built with them, and its Triangles are the IFC's own surfaces. **No Apply and rebuild terrain**
  (0.82.0, Fen 261216: "just have that as a refresh"): each zone's settings are kept when changed (the property
  and project area pickers too); what each zone's ground was built with is stored (`BuiltWith`,
  `terrain_display.rebuild_keys`), and Refresh rebuilds a zone whose settings differ before grading
  (`HostSession.core_refresh`), a note under the zone saying so until then. A file built before 0.82 has nothing to
  compare with and is taken as up to date.
- **Run performance test** (0.82.0, at the bottom; `perftest.py`): every mesh in Draft and in Exact on a copy of the
  project as saved: Rebuild, Refresh, Refresh again, Triangles, 95% of DEM within, Zig-zags (turns over 60° per
  100 ft of 1 ft contour on graded tiles), Cut + fill. A table, a CSV, each row in the diagnostics log; stopped
  between meshes (QGIS: Stop; Blender: Esc); lidar only when ticked.
- **Draft** is lighter, for designing: the terrain drawn from the DEM at Draft's precision, and
  Refresh works out the rails at twice the DEM cell with fewer halvings. Graded tiles made in Draft are
  marked (`Ridge_Terrain.Quality`); the mode is part of each grading operation's signature, so after
  switching to Exact the next Refresh builds them Exact (nothing is lost: the inputs are the same).
  Saving in Draft stores the Draft tiles, marked; the panel says so and Export warns first.
- Measured on Site C, the grading operations themselves are a small part of a Refresh (TINs, cut
  and fill records and writing tiles are most of it), and a rezone takes 23–32 s, so switching the mode
  never rebuilds the stored terrain; Draft's gain is mostly in drawing (Blender).
- **Presets**: named Terrain Precision settings on this computer (defaults.json, beside "Use these
  as my defaults", which now keeps Draft's settings too).
- QGIS draws the terrain as a raster from the DEM, so there the mesh type and Draft's tolerances only
  matter for Blender; the settings, the mode and Draft grading are the same in both apps.

**0.77.0: the meshes, for every zone, graded ground included** (Fen 261216; `groundsource.py`). Mesh is Grid, TIN
of the DEM, Smoothed TIN (the DEM evened out by a Gaussian of the zone's Smoothing width) or TIN from lidar points
(a chosen point cloud's class 2 points, read at the DEM's cells). Every mesh is read at the DEM's cells, so tiles
keep the DEM's layout and meet exactly; the DEM stays the record, and what each zone was built as and how far it is
from the DEM is kept (`Ridge_TerrainPrecision.Built`) and shown under it. The project area's Exact mesh is the ground
grading starts from (Grid: every DEM cell; a TIN: the stored tile). Cut and fill are measured at every DEM cell
(`earthworks.at_cells`). A zone meeting a neighbour built from another source takes the neighbour's heights on the
seam. Terrain Precision is its own caret above Advanced (Terrain).

**0.79.0: Draft for the project area only; five meshes; smoothing an amount** (Fen 261216: "if Draft mode only
applies to the project area, maybe it just needs that one settings"; "there use to be a simple "triangulated" option
that wasnt a TIN, can you add that back?"; "I think any "grid" mesh is going to cause trouble").
- **Draft and Exact are the project area's.** The property and the surroundings are never regraded, so each has
  one setting, Exact's, the same in both modes (`terrain_display.set_precision` stores theirs as Exact's).
- **Meshes** (`terrain_display.MODES`, every zone): **Grid** (every DEM cell; stored as a TIN within the tolerance,
  grading reads every cell), **Coarse grid** (every N-th cell, N the coarsest within the tolerance, the same N on
  every tile so tiles meet: `survey.stride_for`), **TIN** (Delatin: the fewest triangles within the tolerance),
  **Quality TIN** (Delaunay of the cells where the DEM bends, refined until within the tolerance, its edges taken
  from the cells along each tile edge alone so neighbours meet: `survey._refined`; fewer slivers than TIN: 5 against
  96 on one block of Site A), **TIN from lidar points** (stored as a Quality TIN). **Smoothing** is an amount
  (ft) for any mesh, 0 off (`groundsource.gaussian`, numpy only: Blender has no scipy).
- **Draft grades from Draft's own mesh**: the project area's start ground in Draft is built from the DEM with
  Draft's settings at Refresh (`survey.tile_from_dem`, `regrade.StartingTerrain.full`), never stored; Exact grades
  from the stored ground (Grid: every DEM cell).
- **A Terrain Precision change regrades every phase** at the next Refresh: what each phase was graded with is kept
  (`Ridge_TerrainPrecision.GradedWith`, `terrain_display.grading_key`); when it differs, Refresh regrades all phases
  (Fen's file had the Existing phase still graded on the grid after the project area was set to TIN).
- **Terrain Mode waits for Refresh** in both apps (Blender drew at once until 0.79).
- **Cut and fill at every DEM cell, always** (`earthworks.at_cells`): each operation measured on the tile it really
  made, only on the ground it shapes (`RegradeRun.where`: an Area's or Alignment's footprint, a wall's zone and the
  points it moved; else where it moved the ground by more than the mesh's tolerance), a start tile's "before" the
  DEM's own heights. Until 0.79 the grid counted at the tile's points, each as a cell: a phase starting from an
  earlier phase's TIN (Site A' Proposed, from the survey TIN) was undercounted (the Pickleball Area 0 and 25 cu
  ft for about 1,200 and 650). Grid and TIN starts now agree within 2% there and on the sample site.

**0.81.0: three more meshes; Show boundaries** (Fen 261217: "Can we add triangular lattice"; "Can we try the isotropic
adaptive remesh"; "an overlay that shows the bounds of the project area and property that are being used"). Every
mesh is made of the DEM's own cells (`survey.mesh_block`), so tiles meet exactly: **Grid (fitted diagonals)**
(`fitted_grid`: every cell; each square split along the diagonal whose ends differ least in height, so the diagonals
lie along the contours); **Triangular lattice** (`_lattice_cells`: rows two cells apart, points two apart along them,
every other row shifted one, counted in the window so a neighbour has the same ones on their edge; then what the
tolerance needs, `_refined`); **Isotropic adaptive** (`_isotropic_cells`: each cell's spacing from how sharply the
ground bends, L = sqrt(8 tolerance / bend), 1 to 16 cells, taken finest first; Delaunay; then what the tolerance
needs). The property and surroundings drawn in Blender from the whole DEM window take the lattice and isotropic meshes
as a TIN (`background.TINS`). **Show boundaries** (top of Terrain Precision, off): `zones.boundaries`, the project area
as tiled and the property with its buffer; Blender `zone_view` (lines on the ground, in front), QGIS `zone_bounds`
(one line layer at the top of Ridge's group, kept with the QGIS project).

**0.81.0: cuts and plants** (Fen 261217: "section cuts arent cutting point clouds"; "Would it be possible to slice
plants?"; "an option to actually cut the plant"; plant notes). A cut copies a point cloud with only the points inside
its blocks (`section_solid.cut_clouds`, the exact and the draft cut, plans too). A plant the cut passes through gets a
geometry-nodes modifier deleting its points outside the blocks (`section_view.trim_plants`, its group keyed by the
planes in the plant's own space, so nothing is rebuilt while nothing moves); with Cut plants on, the cut's face (a
section's FRONT, a plan's TOP) is intersected with each crossing plant's whole model, clipped to the block, one black
line object (`plant_cut`). A plant's place is where its model stands (`edits.plant_where`: the middle of its footprint
when its geometry is off its origin), so Apply Location changes nothing. Switching phase or state refreshes first
(`props._refresh_first`). Planted height, width and age are a plant's own (`plantbrowser.PLANTED`, out of the
species' fields); an existing plant's own age sets its size along its species' curve (`plantlife.at`: own_age with
the species' planted age as the curve's start). Leaves (`plantlife.HABIT`) is worked out from the leaf dates, never
stored: Evergreen writes no dates (`NO_DATE`), Deciduous its type's. Plant Visualization is Lib › Plants'
(`panel` rows `plant_library`, `plants_lib_advanced`); Blender shows the species last picked in either list
(`SESSION.species_from`).

### 5.8b Display of the surrounding terrain (Built 0.7.0)
Beyond the full-accuracy tiles the IFC keeps the property and background as simplified surfaces
(1 and 3 ft). Blender now draws that ground, and its contours, **straight from the DEM** at an even
reduced resolution (≤ 600,000 points), split into property and background
(`ridge_core.background.BackgroundTerrain`). It is worked out once and cached beside the IFC (not
in it); grading never changes it (tiles grow to cover any grading). Display only: the IFC surfaces
stay the record; without the DEM the IFC surfaces are drawn and the panel says why. A
**Property only** toggle beside Ending/Starting hides the contours beyond the property.

### 5.8d How contours are traced and drawn (0.70.0)
One tracer for every app and the DXF (`terrain.contour_segments`). Heights on a level count as a hair above it
(`contours.LEVEL_NUDGE`, as GDAL's levels a hair below), so ground at a level is wrapped, not crossed at random.
**Flat ground at a level** (`terrain._flat_at_level`): triangles whose corners all lie within `LEVEL_SNAP` (0.01)
of one level, together at least 1 sq ft and 0.5 ft wide, are flat ground; their corners count as on the level (a
thousandth above it), so the contour runs round the flat's edge where neighbouring designs meet it a few
thousandths off (Site A' landing at 1044.00, its edge 1043.991 to 1044.003). A slope's points near a level,
and the thin triangles at a surveyed contour's bends, are not flat ground: their contours stay exact. **Natural
ground is smoothed, the design never** (`newcontours.smoothed_segments`, `smoothed_outside`): outside where this
phase designed the ground (`newcontours.designed_ground`, the change from the phase's start), contours are smoothed
as the DXF's are, in QGIS (the DEM's raster contours, `contours._smooth`, and the tiles' own lines) and in Blender
(each block only by the designed ground within it, so a change elsewhere doesn't draw it again).

### 5.9 Armatures and the grading engine (first step Built 0.8.6; design: `docs/briefs/2026-11-21-claude-design-grading-engine.md`)
**Built 0.8.6**, on IFC 4.3's own profile system and Civil 3D's practice (agreed with RDG 261120):

- **Profiles** (`ridge_core/profiles.py`): a flat base (its width) and sides at 1:run, **cut and fill
  runs separate**. Stored once per name as two `IfcOpenCrossProfileDef` ("<name> (cut)", "<name>
  (fill)": Widths, Slopes, and a **tag** on each point: Armature, BaseEdge, TopOfSlope), the inputs in
  `Ridge_Profile`. Shared: editing one changes every Area and Linear that uses it; in an iteration
  the edit makes a copy for that iteration (Base never changes). New profile… / Edit profile… in both
  apps (`panel.PROFILE_FIELDS`, `HostSession.profile_of` / `save_profile`).
- **Armatures** (`ridge_core/armature.py`): the authored line, an `IfcAnnotation` with a 3D Axis
  curve. Fillet (radius) and resample (spacing; every original point kept, corners never move);
  heights **Keep Z** or **Project to terrain**.
- **Rails**: lines through the same tagged profile point all along (IFC: same-tag points joined
  between cross-sections; Civil 3D: feature lines from point codes). BaseEdge has its own fillet and
  resample (default: the armature's). TopOfSlope's own settings are deferred (§18).
- **Area** (was: pad): a closed armature; inside, a plane at its elevation with an optional slope %
  falling toward a direction (degrees from north), or the armature's own heights (Keep Z / Project);
  outside, the profile's sides from the edge (after an optional bench), cut where the ground is
  above, fill below, each at its run, to daylight.
- **Linear**: an open armature; the base across it at the armature's height, then the sides:
  **Daylight** or **Fixed width** (a toggle per Linear).
- Both are **operation kinds** (`kinds.py`), so regrade, change detection, cut and fill, the panel
  and both apps follow without code of their own. Each operation has a short **id** (T1, A1, L1;
  `Ridge_Operation.Id`, as IfcAnnotation has no Tag), kept by an iteration's copy, shown in the
  lists' ID column, on the QGIS map labels, in TIN group names, and drawn in Blender's viewport.
- **In the apps**: QGIS has an Areas polygon layer (elevation, slope, direction) and a Linears 3D
  line layer (a new Linear takes the terrain's heights, or those typed on its vertices; a line
  redrawn in plan keeps its heights: `armature.carry_heights`). In Blender all the Areas are **one
  curve object** and all the Linears another, a spline each, like a shapefile; splines are told
  apart after edits by `ridge_core.bundles` (order kept, then nearest shape). A curve drawn in
  Terrain + Grading still works: its closed splines become Areas, open ones Linears.

**Built 0.8.8** (agreed with RDG 261121; `ridge_core/rails.py`):
- **Rail preview** (on by default; a toggle beside the contour toggles): each Area's and Linear's
  BaseEdge and TopOfSlope worked out without a Refresh, on the phase's starting terrain (from each
  base-edge point straight out until the side meets the ground), following a line as it is
  reshaped. A display-only layer (QGIS) / curve object (Blender), never read back as edits.
- **Rail control** (Civil 3D's grading targets): Sides run to **Daylight**, a **Fixed width**, a
  **Target elevation**, or a **Target line** (an IfcAnnotation "Ridge target" with its id G1, G2 …,
  drawn in the Targets layer / object and picked in the options). The TopOfSlope rail has its own
  fillet and resample. Areas have Sides too.
- **Exact meshes** (Mesh: Exact, the default; Grid as before; pads upgraded from 0.8.5 stay Grid
  so their results don't change): graded tiles built on the rails as breaklines, so a base is flat
  planes and each side clean faces between its rails. Every tile edge point is kept and rail
  crossings are added alike on both sides, so tiles still meet. Cut and fill are counted on the
  tile's own grid points re-heighted to the same design (`OperationRun.replace(recorded=...)`), so
  volumes are per DEM cell as with Grid (within 2% in the tests).

**Built 0.9.0** (Fen's review of 0.8.8, agreed 261121):
- **Top of slope as an outline**: the sides are swept straight out from each base-edge point (convex
  corners fanned every 10°) and the TopOfSlope is the outline of the ground they cover (with the base),
  so it can't cross itself or the base edge. Round a tight curve the lines cast out cross; a line
  through their ends tangled, and its fillet made stars and broke the mesher. Rail fillets are
  outline roundings (a closing, then an opening, of the shape: `armature.round_corners`).
- **Rail settings are each rail's own**, 0 = none (−1 "the armature's" in 0.8.8 files reads as none).
- **Mesh: Sharp / Grid** (Exact renamed, so "Exact" means only the Terrain Mode).
- **Rail preview, fast**: ground heights bilinear between DEM cells (`sampling.CellGround`, read
  straight from the DEM block per tile), a coarse search then halving where a side meets the ground,
  and each operation worked out again only when it changed (`HostSession.rail_preview_key`): on
  RDG's Site C file the preview of every operation went from 6.9 s to 0.1–0.3 s per operation.
  **Rail Preview Rough / Precise** under the operations list, for the selected operation(s) (QGIS:
  Shift/Ctrl-click; Blender: a tick per row); Rough takes the sides from the height difference at the
  base edge and the slope (two ground heights per point), at most 50 ft out. It follows settings, and
  Blender redraws it only when what it shows changed (it had looped with Bonsai's updates).
- **Terrain Mode** Draft / Exact and **Terrain Precision** (§5.5).

**Still planned** (the structure allows it, §18): profiles varying along a Linear (IFC 4.3's
`IfcSectionedSurface` / `IfcSectionedSolidHorizontal`: cross-sections at stations, blended between
by matching tags), Bezier armatures stored as exact B-splines with a derived polyline (as TIN
breaks, §5.7), interior constraints for Areas, Points, composed profile components (swales, crowns,
curbs, walls), and drawn profile curves.

### 5.9a Stations, profiles and cross-sections by station (Built 0.10.0; design: `docs/briefs/2026-11-21-claude-design-stations.md`)

Civil 3D's corridor ideas on a Linear, with Civil 3D's and IFC's names (Fen 261122):

- **Stations** (`stations.py`): plain station numbers ("125.00 ft"), from the Linear's Start station,
  measured along the graded line (after its fillet; arcs drawn with 10° chords, within 0.1 ft of
  the true arc). Two kinds: **at a vertex** (tied by the vertex's id, IFC's own TagList on the
  armature's point list, carried through edits; at a filleted corner the middle of the arc; plus an
  offset) and **at a station number**. A station whose vertex is deleted or that lies past the end is
  flagged, never dropped. Short ids S1, S2 … and names up to 12 characters. Stored one property per
  station in `Ridge_Stations` (merges). Drawn in both apps: ticks every 25 ft, labelled every
  100 ft, each station blue with its id, station, name and summary one a line, labels off the line;
  a Station Labels toggle. Added by typing or by clicking on the line (QGIS map tool, Blender modal
  click). A list like every other, under the Linear's options, the picked station's fields below it.
- **Profile, part A** (`vertical.py`): Heights: **Profile**. A station can be a **grade point**
  (Civil 3D's PVI): the stretch ending there fixed by its **elevation** or by its **slope** from the
  grade point before, the other worked out and shown greyed; after the last, the last grade carries
  on. **Vertical curves** (symmetric parabolas) by **length or K**, the other shown; shortened where
  there's no room, and said so. The start at an elevation or on the ground plus the offset. Grading
  follows it (points added along curves); both apps draw the line at the profile's heights (QGIS:
  a 3D **Profiles** layer, its Linears layer keeps the stored heights it edits); QGIS's own elevation
  profile canvas is opened along the Linear (**Profile view…**). Blender's profile view: later (§18).
- **Vertices** (0.33.4, `vertexgrade.py`; Fen 261207, his colleague's QGIS Advanced Vertex Editor taken as the
  idea): a caret under a Linear's Stations listing its vertices (number, station, elevation, slope from the vertex
  before). With Heights: Keep Z, a vertex's **Elevation** moves it alone; its **Slope** moves it and every vertex
  after it by the same amount, so later slopes are kept (the plugin moved the one vertex); **Straight grade
  between them** sets the vertices between From and To on one grade by distance. No stations needed. With
  Profile or Project the heights are worked out: shown, greyed, said why. **Vertex Labels** (beside Station
  Labels): each vertex's number, station, elevation and slopes either side, in purple. The **stations list**
  shows each station's height and how its grade is set (Elevation set, or Slope and its %) between its id and
  name. **Grade points at every vertex** (0.33.3) is the Profile way: a grade point by slope at each vertex.
- **Cross-sections, part B** (`sections.py`): a cross-section is **named points on each side**
  (width, slope %) from the line outward; today's flat base is one point, EdgeOfBase (carried over
  unchanged: a Linear with one flat cross-section is graded exactly as before). A station can start
  another cross-section; between two, **each point's width and slope blend in a straight line by
  station**; points matched by name, a missing one grows from flat, a different order refused with a
  message; side slopes switch at the station (not blended). The base is tapered to the widths, its
  heights follow the points across; the inner points are rails (preview) and breaklines (Sharp mesh).
  **Presets** in every Cross-section dropdown (crown, cross slope, swale), stored once chosen; a
  cross-section editor comes later. Stored on `Ridge_Profile.Points`, and in the IFC def's widths,
  slopes and tags (left side).
- **IFC**: each Base Linear (and each exported state's) is written at Refresh as an **IfcAlignment**
  (PI method with the fillet radius; with Heights: Profile, its vertical layout too) with an
  IfcReferent per station, rewritten only when its signature changes (two people's Refresh merges).

### 5.9b Cross-sections as recipes and retaining walls (Built 0.34; `xsections.py`, `retaining.py`)
Fen 261207: a **Cross-sections** list with its own caret in Terrain Operations, both apps, in place of New… and
Edit… beside the dropdowns. A cross-section is a **recipe**: a base (width, crown in inches, cross slope falling
left or right), then **pieces in order** outward from the base edge (a swale: bottom width, side slope, depth; a
retaining wall: height, thickness, cap above the ground it holds back, in cut, fill or either; a curb: height in
inches and width; a shoulder: width and slope), each on the left, right or both sides, then the cut and fill
slopes (rise:run or percent). The recipe is JSON on the cross-section (`Ridge_Profile.Recipe`) and is compiled into
the named points the grading has used since 0.10 (§5.9a): the engine, blending by station and the rails are
unchanged. Points are named by kind and order (`Swale1In`, `Swale1`, `Swale1Out`, `RetainingWall1`, `Curb1Face`,
`Shoulder1` …), so two cross-sections can no longer disagree on order. Each piece's **At the next station**: Stop
(default: held whole to the next station, gone there; one starting at a station appears there) or Taper to
nothing (only that piece shrinks; the base and the slopes blend as before). An upright face (a curb's, a wall's)
is a step 0.05 ft wide in the graded surface. A wall "in cut and fill" steps up where the ground beyond it is
higher, down where it is lower (`Design._wall_signer`). Cross-sections from before 0.34 are read as recipes: the
first point each side is the base, each further point a shoulder (set to taper, as before); one whose base is
wider on one side keeps its points. Presets read the same way. The list counts users (Areas and Linears, a
Linear's stations once); a rename follows into them and their stations; the bin asks first when it is used, and
its users get the default cross-section, its stations none.

**Retaining walls are real IfcWall** (Fen: "Option B ... And it can have assemblies"): worked out at each Refresh
from the graded design (one-way derived), from the lower ground at the wall's foot up to the higher plus its cap;
one IfcWall per Linear, side and wall, its GlobalId from those three (it keeps its id and merges), its Body a
closed IfcTriangulatedFaceSet and its FootPrint an outline, typed by its assembly (an IfcWallType, §5.10a; none:
concrete its thickness). Blender draws them as solids, QGIS outlines them (Retaining walls, under Hardscape +
Structures), and the HUD counts their volume and carbon (an assembly's layers spread to the wall's thickness).

*Sections 5.9c to 5.9q of this document up to 0.56 told each build's story in turn; they are in the git history
(`docs/history/architecture-by-version.md` at tag `v0.81.0`). What follows is how each thing works now, by
subject.*

### 5.9.1 Retaining walls in a cross-section (`xsections.py`, `retaining.py`)

- **A piece of a cross-section** (§5.9b): height, thickness, cap, batter, in cut, fill or either. In the graded
  surface it is a step 0.05 ft wide. **Cut only** steps up; **Fill only** steps down; **Cut and fill holds the
  fill**: it steps down by its height where the ground beyond is lower and not at all where it is higher, and is
  built only where it holds fill.
- **A real IfcWall**, worked out at each Refresh from the graded design (one-way derived): one per Alignment, side
  and wall, its GlobalId made from those three, so it keeps its id and merges. Its Body is a closed
  IfcTriangulatedFaceSet, its FootPrint an outline, its type its assembly (none: concrete its thickness). Written
  only when its shape changed (`Ridge_RetainingWall.Shape`).
- **At a bend** the faces meet in one corner inside and go round outside (`retaining._samples`, `_unfolded`),
  by the same rule as every cross-section line (§5.9.3). **Batter**: the face that shows leans back; its back and
  foot stay. **A taper** changes its height only; its thickness is held while any of it remains.
- **A row of the Hardscape list** (`retaining.rows`, `panel.wall_options`, `HostSession.set_wall_option`): one row
  per Alignment, side and wall, its id the IfcWall's. A change goes to the cross-section's piece, so every
  Alignment using that cross-section follows. Its eye hides its solid (Blender) or outline (QGIS). It is not
  renamed or removed from the list: its side, place and taper stay in Cross-sections, Pieces.
- Blender draws them as solids (`walls_view.py`), QGIS as outlines; the HUD counts their volume and carbon.

*History: by-version §5.9b (0.34), §5.9f (0.38), §5.9g (0.39), §5.9n (0.45).*

### 5.9.2 The Retaining Wall operation (`wallop.py`, `wallshape.py`)

*(0.105.12: the wall's shape, `Shape` and all it reads, is in `wallshape.py`; `wallop.py` cuts it into the tiles
(`apply`, `_tile_with_breaks`). Every name is still `wallop.X`.)*

A wall between two terrain operations: its own kind in the + menu and the Operations list, an Alignment underneath
(`Role` = "wall"), drawn, moved and given stations as any Alignment. It grades nothing of its own. Fen's rules
(261212), which are the specification:

- **Its top and foot "act like TIN break lines between the upper and lower operations".** The two faces, the
  wall's thickness apart, are cut into every terrain tile they cross (`_tile_with_breaks`); the whole drop is under
  the wall. A tile is cut to its own square (its points' bounds); its old edges are kept as break lines except
  where the wall changes the ground along them; beside the wall the mesh has a point at least every 2 ft
  (`GRID_FT`) and rings of points round each end.
- **It starts from the terrain as graded so far** by the operations above it in the list.
- **From each point of the wall, square out to the first base met on that side, and no further**
  (`Shape._first_base`): that base's grade is that side's grade at the wall, and the ground between is a ruled
  surface from the face to the base. At a corner, where a ray can miss the base beside it, the nearest base on
  that side is taken.
- **Where no base is met, and past the wall's ends, the ground slopes to the ground as it was** at 1 in
  `WallDaylight` (3) (`_to_ground`). No distance is typed.
- **Which operation the wall holds back is decided point by point** (`Shape._crossed`): the straight way from the
  point to the nearest part of the operation's base crosses the wall. Never by a list of "the operations on the
  left": a path can come round to the other side. `neighbors()` is only for what the panel says.
- **What a held-back operation did is taken out of the ground from the terrain itself** (0.56.2, `own_side`,
  `Shape._rebuilt`): the regrade keeps each operation's tiles as it found them and as it left them
  (`RegradeRun.steps`); the operations above the wall are gone through in their order, and where the wall holds
  one back the ground stays what it was before it. Exact: nothing at all changes where nothing is held back. It
  is held back wholly where the wall stands at its full height, and less and less along each end's taper (the
  length that end's slopes need for its height). **Never by grading a point again alone and comparing it with the
  terrain**: the two never quite agree, and every threshold put between them left its own bumps.
- **Inside a base beside the wall, the base's own grade** ("The pad should go flat to the base of the retaining
  wall", Fen 261211): the slope of an operation on the other side that had come down onto it is gone. **Past the
  first base, outside every base, nothing changes**: the ground there stays exactly as it was.
- **The ground between a face and the first base runs to the ground as it is left at the base's edge**, so it
  meets the base without a step, at the wall's ends and past them too.
- **Grades above and below** (0.56.4, Fen 261213; `WallGrades`, its own heading above Start): **Fixed**, the top
  and foot at their sides' grades moved by Top offset and Foot offset; **Relative**, from the upper operation's
  base the ground runs down to the wall at 1 in `WallSlopeUpper` and that is the top, from the lower's it runs up
  at 1 in `WallSlopeLower` and that is the foot (`Shape._relative_grades`; 0 is level). Where a side meets no
  base its grade is the ground's, as before. A station's own top or foot still sets it there.
- **Its wall is a row of the Hardscape list** (0.56.4; `retaining.rows`, `Row.operation`): thickness, cap, top,
  step height and assembly there are the operation's own settings (`WALL_OPERATION_KEYS`); its eye hides the
  wall's body; it is taken out with the operation.
- **Freestanding** (0.57.0, Fen 261213: "needed if there are no operations above or below to work off of";
  `WallType`, a Type pulldown just below Top). The same wall on the same machinery (`Shape`), its heights its own:
  it retains one side (`WallRetains`: Automatic is the side whose ground is higher along the whole wall, so the
  face never flips); **its top comes first** (`free_top`): the ground just behind it plus a height, the line's own
  heights as drawn, or even from a top at its start to a top at its end (with no stations); the retained ground is
  the top less its cap; its foot is the ground in front, moved by the foot offset; a station's own top or foot
  still sets it there. Behind it and in front: a bench of a width and a slope (up or down away from the wall),
  then to the ground as it is at 1 in a run, up (cut) or down (fill) (`_free_side`). It holds back no operation
  and needs no neighbor; its heights are read from the phase's starting terrain. Beside a wall with corners the
  slopes from **every stretch** are combined, the most fill and the most cut any asks for (`_every_stretch`):
  taking the nearest stretch's slope stepped the ground inside a corner and square off a tapering end. Which side
  is behind is the side it retains, never a comparison of heights (equal at its ends). The mesh beside it has a
  point every foot (`FREE_GRID_FT`) and points on its creases (`free_creases`). Measured with
  `tools/wall_bench.py --free` (docs/DEVELOPMENT.md, "The wall bench").
- **Foundation depth** (0.57.0, Fen 261213; `WallFoundation`, just below the cap; a cross-section's wall piece's
  `foundation`): the wall's body carries on that far below the ground in front. The ground is not changed.
- **Drawn in the view** (0.56.4, Blender): the + menu's Retaining wall (and Area, and Alignment) start the drawing
  tool (`draw_tool`, into "WALL"), each point where the mouse meets the terrain, through anything standing on it.
- **Existing ground where a side has no operation. No wall where nothing is retained** (the sides within 0.05 ft).
  **The ground never steps.**
- **Each end** (`_meet_at_ends`, `_end_lengths`): the wall tapers inside its length or past its end; the two sides
  meet at a height between them (halfway unless set), the ground behind coming down to it and the ground in front
  coming up, each at its own slope (1 in 3).
- **Top**: follows the grade, or stepped (level runs a whole number of step heights below the highest; a riser
  always square across the wall, never on a corner). **Top offset** and **Foot offset** move the whole wall's top
  and foot, and the ground with them.
- **A station** sets its top, its foot or its face (Automatic: the lower side; Left; Right) from there on
  (`pins`, `plan`; `panel.STATION_WALL_FIELDS`). **Fillet**: an Alignment's own. **A Bezier wall's top** follows
  its curve (`curve_top`, §5.9.6).
- **Its body** (`solid`) is built from the same points, heights and corner as the footprint cut into the terrain,
  and written as an IfcWall with the cross-sections' walls. **Rail Preview** shows its two faces and, each side,
  the edge of what it will grade (`Shape.preview`).
- **Never silently**: a wall with nothing on one side, above its neighbors in the list, or drawn across a base,
  says so in its options.
- Declared for old files and no longer read: `WallBlend`, `WallStartLength`, `WallEndLength`.
- **Measured, not only tested** (0.56.2; `docs/DEVELOPMENT.md, "The wall bench"`): the terrain as graded against
  what the wall's own rule gives from the ground without it, on a quarter-foot grid; how far anything moved; the
  faces; kinks; the tiles' joins. Run on Site A' wall and nine variations of it before a change to the
  wall goes out.

*History: by-version §5.9n (0.45, and how it meets the terrain: 0.54 to 0.56), §5.9q (0.48). What comes next and
what to watch: `docs/briefs/2026-12-12-claude-reviewer-brief-0.50-to-0.56.md`, `docs/briefs/2026-12-13-claude-review-0.56.md`.*

### 5.9.3 Corners, fillets, tapers and where the line sits

- **Corners** (Fen 261209: "If no fillet is select anywhere the outside corners should be totally sharp"). Every
  line of a cross-section along an Alignment is its true offset (`sections.lines`, `_offset_line`): inside a corner
  the lines meet in one point and nothing folds back; outside they meet in one sharp point unless the corner has
  a fillet, when they go round it; beyond 150° the outside point is cut off flat. The graded ground
  (`sections.locate`), the base's edge (`sections.region`) and retaining walls follow the same rule.
- **A corner's own fillet** (`armature.LineSettings.corners`): a vertex's (`stations.set_vertex_fillet`, kept in
  `Ridge_Stations` under the vertex's id), else a station's "from here on", else the Alignment's
  (`stations.corner_radii`). **`stations.line_settings(el)` is the one place a graded line gets its settings**;
  never `LineSettings(prm["Fillet"] …)` directly. A corner may use the whole of a leg whose other corner is not
  rounded; a radius cut down is said (`armature.used_radii`).
- **A piece's taper** (`xsections.COMMON`): At the next station, Stop or Taper; `taper_over` (a length; 0: the
  whole stretch) and `taper_at` (end or start); worked out per stretch as a ramp (`sections._Span.ramps`).
- **The line as the base's edge** (`Ridge_Linear.BaseLine`: center, left, right): drawn along an edge, the center
  everything grades from is half the base across (`armature.side_shift`). Whole line only.
- **"Alignment"** is the word shown for what the code and the IFC call a Linear (Fen 261209). Stored kind names
  and tags (L1) are unchanged.

*History: by-version §5.9d (0.36), §5.9g (0.39), §5.9i (0.41), §5.9k (0.43), §5.9l (0.43.1).*

### 5.9.4 Stations and an Alignment's profile, as they are now (with §5.9a)

- **One list, Stations.** A station at every vertex is the quick setup ("Stations at every vertex" asks first;
  "Add stations to new vertices" fills only the gaps). S1, S2 … are numbered in order along the line
  (`stations.layout`); a stored id is not shown.
- **Stations stay with their vertex** through an edit (`stations.carry_ids`: old points between two that stayed
  are paired with the new ones in order and by least distance). One that loses its vertex is named, never dropped.
- **Heights**: Project to terrain, Keep Z, Profile. **Profile leaves the line where it was**
  (`Ridge_Linear.ProfileBase`; `vertical.build_over`, `OverBase`): every station is a node; an **(inherited)** one
  is at the line's height there; one with a height of its own **pins** the line (a custom elevation, a slope from
  the station before, or on the ground plus an offset: one rule a station, `grade_by`). Each stretch has one
  slope, shown as "after" on its first station and "before" on its second; what was typed sets the rule
  (`HostSession.set_station_value`); what cannot be set is greyed and refused in words. A vertical curve where the
  line is straight either side. A line from before 0.42 is graded as before (`vertical.build`).
- **A slope limit** on the Alignment flags steeper stretches in the list (`vertical.steep`); it changes nothing.
- **A station's rows** are `panel.STATION_*_FIELDS`: Name, Kind, Offset, Cross-section, Fillet, Grade point,
  Elevation, Slope before, Slope after; Vertical curve under Advanced.
- **Drawn**: the Alignment as drawn solid black, as graded dotted black; station lines the base's width, rail to
  rail; the rail preview's base rails red and daylight orange (`linework.RAIL_KINDS`). Labels are placed where
  they cover no other, with a leader (QGIS's own labelling; Blender `labelplace.py`). With Station Labels off, a
  station under the mouse shows its label; a click picks it in the list (`station_hover.py` in each app). QGIS:
  All stations as a table (`station_table.py`, each cell the panel's own row).
- **The overall limit of grading**: with two or more operations previewed, their daylight lines merged into one
  heavier dashed outline (`rails.overall_limit`).

*History: by-version §5.9j (0.42), §5.9k to §5.9n (0.43 to 0.45).*

### 5.9.5 How far a slope reaches, and the mesh on the rails

- **A side slope carries on until it meets the ground.** A design's reach is reckoned from the ground near its
  base; where a regraded tile's change reaches its edge, the tile across that edge is regraded too (`FLOOD_DZ`,
  up to `MAX_RINGS` tiles); a slope that still has not met the ground, or runs past the project area, is said
  beside the operation. Between two legs of an Alignment that doubles back, a slope from the farther leg that
  still stands above (fill) or below (cut) what the nearest gave carries on (`Design._other_legs`).
- **The Sharp mesh** keeps the rails as break lines; where it is then more than 0.1 off the design at one of the
  tile's own points, that point is put back, up to three rounds (`rails.exact_tile`). Round the footprint, a point
  is added where a triangle is more than `QUALITY_TOL` off the ground at its middle (0.82.0). **A tile the footprint
  covers any of is built with the rails** (0.82.0), whether or not one of its own points moves: on a Quality TIN
  those are few, and a design reaching into a tile between them stopped at its edge, the tile beside it without the
  rails' points on their shared edge. The rails keep every point (0.82.0: thinned to where they bend, they moved the
  ground round Site A's wall further, the 0.80 lesson; measured, it did little for the slivers).
- **Any code that cuts into a tile takes the tile's square from its own points**, never `run.start.box`, which is
  5 % wider (the wall's fan of triangles, 0.56).

*History: by-version §5.9f (0.38), §5.9i (0.41), §5.9n (0.56).*

### 5.9.5a Design surfaces taken out (0.80.0; they were 0.75.0 to 0.79.0)

Design surfaces (0.75.0, a prototype of Civil 3D's way: each operation its own surface, pasted into the ground) were
taken out in 0.80.0 (Fen 261216: "Tiles take 5-6 seconds to refresh and design surfaces take 15 seconds"; agreed:
Tiles the only way, what was worth keeping kept). `Ridge_Project.GroundFrom` is no longer read.

- **Tried and left out**, each measured on Site A' retaining wall: **lean rails** (the base edge thinned to where
  its shape or grade changes; design surfaces' 35 triangles on the court) moved the ground 34 ft from the wall (11.6
  without; `tools/wall_bench.py`), a wall grading out to its neighbours' bases and those bases no longer what their
  slopes were worked out from; cutting the kept links into the tiles did not help. **A tile's seam points dropped
  inside a design** (but where it bends along the seam) failed the wall's tests (`tests/test_wallop.py`), even with
  the designs beside a wall keeping theirs. Tiles build as in 0.79.
- **Apply and rebuild terrain** (0.80.0, Fen 261217: "it should just build whats shown in the Terrain Precision
  carrot menu") was taken out in 0.82.0: Refresh rebuilds a zone whose settings changed (§5.8c, Terrain Precision).
- Paving is laid on its design as before 0.76 (the ground's own triangles were design surfaces' only); flat-faced
  paving (`facets.py`, 0.78.0) stays.

### 5.9.5b Every hardscape's outline a break line of the ground (0.80.0)

Fen 261216: "when a hardscape is added, its setup now where its edges are break lines right?" (only where a design's
own lines ran); "Yes, ok re 3 please do that". After a phase's operations, every hardscape's outline is cut into the
tiles it crosses (`regrade._hardscape_breaks`, `rails.drape_lines`): its points at the ground's own heights. Since
0.82.0 (Fen 261217: "only making a bunch of points where the line isnt straight") it keeps its corners, the crossings
where the ground under it bends more than `DRAPE_TOL` (0.02) and every point on the tile's edge; the ground round it
is meshed again, a point added where a triangle is more than that off the ground (until then every crossing of the
ground's edges, each edge split there). No
triangle of the ground runs under a hardscape's edge; contours meet it there. Earthworks are not counted for it. Not
across a retaining wall's own ground (its faces all but upright: a point put on one takes the top's height or the
foot's; on Site A 250 more slivers by the wall).

### 5.9.5c A TIN's boundary snapped to the limits of grading above it (0.80.0)

Fen 261216: "a feature for TINs which says that it snaps its boundary to a neighboring operations with x threshold,
maybe 5 feet by default"; "that should be a toggle option, defaulting to on". A TIN's settings: **Snap boundary to
neighbours** (on) and **Within** (5 ft). Where its boundary (drawn or automatic) comes that near the limit of grading
of an Area or Alignment **above it in the list** (graded before it: `RegradeRun.where`), the boundary is moved onto
the limit (`tin.snap_boundary`). Only those above it: what is below it is not graded yet, and taking last Refresh's
limit would make each Refresh depend on the one before.

### 5.9.5d TIN Inside Area, TIN Outside Area, TIN On Sides (0.80.0)

Fen 261216: "TIN operations attached to a normal operation ... "TIN Inside Area" ... "TIN Outside Area", and for
Alignments call this "TIN On Sides"". The Area's Inside list (0.68.0) is **TIN Inside Area**. Under every Area's
options a second list, **TIN Outside Area**, and under every Alignment's, **TIN On Sides**: spot elevations and break
lines between its base edge and its daylight line (`areatin.SIDES`; the design's `Outer` key). They shape the side
slopes as a TIN of offsets, zero along the base edge and along the daylight line (`areatin.SideOffsets`), so the
limit of grading stays where the slopes put it; their lines, spots and triangles' edges are break lines of the
graded tiles (`rails.exact_tile`). Relative (the default) means above the side slope as graded without them. Each app
draws them as an Area's inside: QGIS layers `sides:<id>:spot|break` in a group "TIN Outside" / "TIN On Sides",
Blender a collection of that name; each list's + adds a spot or draws a break line. Sharp mesh only (an operation
graded as a Grid has no daylight line to hold them).

### 5.9.5g Graded ground meshed once (`finish.py`, 0.85.0)

Each operation cuts its lines into the ground the one before it left, a point about every foot along every rail,
and the hardscape's edges are cut in after them (§5.9.5b). The heights are right, but a flat court is hundreds of
triangles, a straight path a ladder of rungs, and a dense edge facing a sparse one makes slivers. Terrain Precision's
**Graded ground** (`terrain_display.graded_ground`, kept in the IFC, part of `grading_key`, so a change regrades
every phase) chooses what happens after them: **Meshed once** (`finish.apply`, the last step of `regrade`, after
`_hardscape_breaks`; a new project's since 0.90.0), **Meshed once, quality**, or **Cumulative meshing** (the
operations' tiles as they leave them; "As the operations leave it" until 0.90.0; a file with none stored).

**The passes** (0.105.9, the outside review's R7): what runs after a phase's operations is a list of registered
kinds, `regrade.PASSES`, each a `regrade.Pass` with its key, whether it applies, what it reads beyond the operations
(its part of the state's fingerprint) and its report (`regrade.last_pass`): Paving holds its ground, the hardscape's
edges, the finish, in that order. A new pass is a class registered there, never an `if` in `_compute`.

Meshed once: the tiles the operations changed, each connected group as one mesh across the tile lines; its flat
faces (`flat_faces`: grown from the largest triangle, the plane fitted again as the face grows, every triangle held
against the final plane); every edge between faces, every tile line and the group's outline thinned to where it
bends (`thinned`; the outline's points all kept: the tiles beside it are not changed); one constrained triangulation
(`remesh`); handed back tile by tile, each tile's square from its own points (no triangle crosses a tile line: they
are among the fixed edges). The operations read and write the ground as always, so nothing they grade moves: with
the default the wall bench is as in 0.82.

**Tolerances.** In height: the project area's own, of the mode in use (Fen 261217: "a say 2" or 0.2' tolerance in
the terrain [is] totally fine"), so Draft and Exact differ here by that alone; on ground an operation shaped
(`run.regions`) `DESIGN_TOL_FT` (0.03 ft: a wall's low end, a swale's line, a curb's reveal are the design). A face
is within half its tolerance of its plane, so whatever triangles fill it are within the whole. In plan every edge
stays within `FLAT_TOL_FT` (0.02 ft) of where it was (the paving on it still meets the ground). **Checked each
time**: a group whose new mesh is further than its tolerance from the old at any point the old one had, that would
cover more or less ground, or whose triangles would cross a tile line, is left as the operations made it, and the
note under the pulldown says so (`HostSession.graded_ground_note`). Cut and fill are the operations' own (measured
before the pass). Measured on Site A (Quality TIN): thin triangles (under 10°) 3,118 to 1,060 in Exact, 2,255 to
663 in Draft; near hardscape 2,181 to 372; every tile edge still meets; Refresh 10.0 to 10.5 s; slivers by the
retaining wall 61 to 14, the ground at its faces as before (0.01 and 0.06 ft).

**In Blender the ground's edge along a paving is on the ground** (`hardscape_view._Outside`, 0.85.0): the cut made
for display gave each edge point the height of the ground's nearest own point outside it (0.61, when the ground was
dug down under paving), far off in a mesh of few points: one edge point in twelve on Site A stood more than 0.1 ft
off the ground, the dark notches along the paving.

**Graded ground tolerance** (0.87.0; `terrain_display.graded_tolerance`, `design_tolerance(project, sid)`): one
number, 0 when not set. Where set, in every phase but Existing: a TIN operation's tiles are meshed to it
(`tin.zone_tile`; part of its signature), and the pass's tolerance on shaped ground is it (else `DESIGN_TOL_FT`). In
the Existing phase the pass holds all the ground to the project area's tolerance (the operations there build the
ground as surveyed). It does not refine natural ground beside a design: that ground is the phase before's, at the
project area's tolerance. A new project's zones are Quality TIN (`terrain_display.new_project_meshes`, called by
`intake.newproject`); `PRECISION_FT`'s "grid" is only how a file with no mesh stored is read.

**Meshed once, quality** (0.86.0, a trial; `finish.refine`): after the one triangulation, points are added and it
is triangulated again. (1) No edge of a flat face longer than **Longest edge** (`terrain_display.graded_longest`, 15
ft; Civil 3D's supplementing distance), at the edge's own heights. (2) A triangle with an angle under `MIN_ANGLE`
(15°), taller than `SHORTEST_FT` (so no narrow strip between two lines side by side), gets the middle of its circle;
where that crowds a fixed edge, or is off the mesh, the edge's middle instead (Ruppert's refinement). Never on the
outline, never a point twice, at most `MORE` (a quarter) more points, `ROUNDS` times. Should it fail the area is
meshed once without it (logged). Measured on Site A: ordinary slivers (thin, no narrow strip) 613 as the operations
leave them, 493 meshed once, 341 with quality in Exact, for 19,292, 15,286 and 19,544 triangles; in Draft 427, 337
and 563. Of the thin triangles Meshed once leaves, half are strips under a foot wide, a third strips of 1 to 3 ft,
one in seven on the outline: what points cannot better. Hence a trial. The hardscape's second cut needs no switch:
an edge it leaves across a flat face is dropped again by the pass, a crease kept.

### 5.9.5h Baseline contours (`baseline.py`, 0.88.0)

The existing contours a design's new contours are measured from and tied into (`baseline.get`, "BaselineContours" in
Ridge_Project): "" (the From terrain's own contours, cut from its mesh, as until 0.88) or `tin:<GlobalId>`, a
survey's own lines: a TIN operation whose break lines are each at one height (`_contour_lines`; offered by
`choices` when it has three or more). `read` gives a `Baseline`: its lines by level and the ground they cover (within
25 ft of them, less a little at the edge). With one chosen: `newcontours.changed` reads the old contours through
`baseline.existing` (the survey's lines inside its cover, the mesh's outside), and `finish` cuts each new piece to
the region where the ground changed (the ground the design left alone is not on the survey's line: its mesh is
within its tolerance of it, feet sideways on gentle ground) and ties each end onto the survey's line of its level
(`baseline.tie`, within `TIE_FT`); `cadexport.Collector.contours` writes the survey's lines themselves as the
existing contours inside the cover, unsmoothed, and says so in its notes. (Also 0.88.0: a coarser zone's edge
along a seam takes every point the finer surface has on it, `MeshHeights.points_on`, not only one every typical
triangle of it; the ground solid's underside is held under the ground at points `CAP_PROBE_FT` apart all over each
of its triangles, `CAP_PROBE_UNDER_FT` under it.) Measured on Site A: new contours' ends on
the engineer's line 6 % in Exact and none in Draft before, 98 % and 97 % with it.

### 5.9.5e Paving and the operations that grade over it (`pavinghold.py`, 0.89.0)

Paving that follows an Alignment or an Area takes its top from that design where the ground still holds it
(`hardscape.DesignTop`, within `DESIGN_HOLDS_FT`) and from the ground elsewhere. At the end of a phase's operations
(`regrade._compute`: after the list, before the hardscapes' outlines are cut in and before `finish`),
`pavinghold.apply(run)` looks at each such paving every `PROBE_FT`: where its design is not the ground, which
operation after the one it follows last moved that ground, read from the terrain's own tiles step by step
(`RegradeRun.steps`; nothing is named that did not move a height there). The `Collision` (area, how far, above or
below, by which operations, how much of it is a retaining wall's own ground) is remembered for the session and kept
in the hardscape's settings (`GradedOver`, JSON by state, written only when it changed); `panel.hardscape_options`
shows it as a line, `panel.hardscape_items` as the row's warning while it is not held.

With **Holds its ground** (`HoldsGround`, the paving's own setting) the ground where a later operation moved it,
`ROUND_FT` round, inside the paving and the design's base, is put back: the design as triangles (`hardscape._mesh`,
its heights `Design.base_z`) into each tile with `tin.exact_tile`, after a line `STEP_FT` out has been cut into the
ground at its own heights (`rails.drape_lines`, a point every two steps), so the step is no wider than that. Its
cut and fill are the followed operation's. Never on a retaining wall's own ground: where the wall last moved it
within half its thickness, its toe or heel and `WALL_CLEAR_FT` of its line (`_near_faces`, 0.90.0; until then all
the ground a wall moved, which on Site A is a band 77,406 sq ft wide, and the Pickleball Path's paving was left).
A paving that holds is part of what its state's terrain depends on (`pavinghold.signature` in
`regrade._inputs_signature`; nothing is added while none holds, so no file is graded again for it).

Also 0.89.0: `compare.depths` reads both terrains at every DEM cell where the tiles are not grids
(`_at_dem_cells`, through `earthworks.at_cells` with the project area's tolerance as its noise); an Area with
Mesh "grid" is built on its rails where the ground's points are not a grid (`_GradingOperation.apply`).

### 5.9.5f The band beside the design and more baselines (0.92.0)

**Band beside the design** (`terrain_display.graded_band`, "GradedBand", part of `grading_key` when set): in
`finish.apply`, the band is what the operations shaped (`run.regions`) grown by the width, less itself; its
triangles take the design's tolerance, and `_band_points` adds the DEM's cells inside it (every
`BAND_SPACING_CELLS`), in the group's tiles that start from the survey itself (`StartingTerrain.overlay` holds the
others), where the ground misses the cell by more than that tolerance but by no more than 1.5 times the ground's
(more is ground an operation moved). `remesh(extra=)` keeps them as they are; the check of how far heights move
allows the band the ground's tolerance (its heights go onto the survey's).

**Baseline contours' sources** (`baseline.read(project, source, interval)`): "" (the From terrain's), `tin:<id>`,
`dem` (`_dem_lines`: each starting tile's DEM block as `survey.block_tin`, contoured at the interval, merged across
tiles), `context:<layer>` (`_context_lines`: its features' lines each at one height, by `Ridge_Source` SourceZ or a
`Ridge_Attributes` number field named in `ELEVATION_FIELDS`).

### 5.9.6 Bezier lines

An Area, Alignment or wall drawn as a Bezier in Blender keeps its handles (`Handles`; `grading.handles_of`), is
drawn back as a Bezier and is graded along its curve (`armature.bezier`, through `LineSettings.handles`, in place
of fillets). Fen 261211: "dont want the bezier curves to affect the heights anywhere but retaining walls": the
points carry the heights, straight along the curve between them; only a wall's top follows the curve, handles
and all (`wallop.curve_top`; stations still set it). QGIS edits the points; a moved point keeps its handles; the
curve shows there only in the Rail Preview.

**Arcs (0.84.0, #48)**: an arc drawn in QGIS is kept as a Bezier's points and handles, the same `Handles`
(`arcs.from_parts`): its ends, its handles those of the circle, an arc over 90° split so each piece is within 0.03 %
of the radius. So the grading, Blender (a Bezier, editable) and the IFC need nothing new. QGIS's Areas and Alignments
layers are curve layers (CurvePolygon, CompoundCurve Z): a stretch whose handles follow a circle is drawn there as an
arc (`arcs.to_parts`, `to_wkt`), editable as one, and read back as one (`parts_of_wkt`; `reconcile._drawn_line`). Any
other Bezier stretch (drawn in Blender) shows in QGIS straight between its points, as before, and keeps its handles
through an edit there where its points weren't moved (`arcs.carry`); a stretch QGIS showed as an arc is what QGIS says
it is now. Blender compares handles within 1e-4 (`edits._same_handles`): its single-precision points are a millionth
off a handle worked out in QGIS.

*History: by-version §5.9q (0.48); arcs 0.84.0.*

### 5.9.7 The profile preview (`xsection_picture.py`)

The selected cross-section drawn across on a grid, true to scale: the base, each piece in its own color, the cut
slope and the fill slope dashed beyond the last piece, a retaining wall as the wall (not the graded step). One
square image both apps show (`raster`, pure numpy; QGIS `panel_qt.xsection_preview_box`, Blender
`xsection_preview.py`, a preview image of Ridge's own: nothing is added to the .blend), with its caption. Painted
again only when the cross-section changes.

*History: by-version §5.9e (0.37), §5.9f (0.38).*

### 5.10 Hardscape, structures and objects (Partial)
- **Hardscape (0.12, Fen 261123; docs/briefs/2026-11-23-claude-design-hardscape.md)**: a **Hardscape** section (under
  Point Clouds) lists `IfcPavement` elements of two shapes only, **Linear** and **Area**, named by
  the person (no fixed types). Each follows a Linear or Area of the grading by its id (L1, A1: the
  same in an iteration's copy) or a line or outline of its own (an Axis curve). Its build-up is
  **IFC's own material layers** (`IfcMaterialLayerSet`: material and thickness per layer, top
  down; starting layers per shape); settings in `Ridge_Hardscape`: Width (ft; 0 = the Linear's
  cross-section base width at each station, so it changes with them), Side, Offset (in, top above
  the finished grade), Cut the terrain (on: the dig-out is a row in Cut and Fill), Spacing. The
  terrain stays the finished grade; the solids (one closed mesh per layer) are worked out from the
  settings and the finished grade whenever drawn (`hardscape.solids`), and Refresh writes them as
  the Base element's Body (styled per material) and FootPrint for other viewers. Blender draws the
  solids in Hardscape with procedural textures at true scale (world mapped), and cuts every terrain
  mesh out exactly under the outlines (`display.HS_CUT`), so nothing flickers; QGIS draws a
  read-only "Hardscape" outline layer coloured by the top layer. A follows-armature hardscape keeps
  a "Reference" curve as its shape until Refresh writes its Body (Base content has a shape).
  A starter material library (`hardscape.MATERIALS`): concrete, asphalt, pavers, stone dust,
  gravel, gravel base, bedding sand, wood decking, steel. Later: its own stations (independent
  widths), hardscape edited by drawing in QGIS, IfcCourse / IfcKerb parts, steps and walls.
- **Built**: meshes added in Blender's Hardscape or Entourage collections become IFC elements
  with tessellated geometry and placement; a content hash detects reshaping; moving between
  collections changes the category; **Follow ground** (by
  origin; an "origin to base" tool) drapes them on every Refresh. QGIS shows footprints that can be
  moved or deleted.
- **Kinds and IFC classes** (0.8.0, `ridge_core.objectkinds`, `objects`): each object has a
  **kind** from a short list (Seating, Table, Planter, Sign, Light, Stone, Vehicle, Fence, Wall,
  Steps, Paving, Edging, Structure, Other), and the kind sets its IFC class, always an existing
  IFC 4.3 one (a sign is an IfcSign, a fence an IfcRailing of type FENCE, a stone an
  IfcGeographicElement); only "Other" keeps the generic class of its group. Ridge guesses the
  kind from the object's name ("Bench.002" is Seating), both apps offer the list as a searchable
  dropdown when an object is added and in its options, and nothing is required. Changing the kind
  changes the class and keeps the element's identity, place, phase and states. The list and every
  class and enumeration value in it are checked against the IFC schema in the tests.
- **Types** (0.8.0): an object's geometry lives on an IFC type (IfcFurnitureType, IfcSignType …),
  stored once: objects with the same type name and mesh are occurrences of one type and share
  its geometry through a mapped representation, as plants do.
- **Planned**: paths, patios and roads as IfcCourse/IfcPavement with real thickness embedded in the
  terrain; curbs as IfcKerb (buildings: Structures, §5.10d, since 0.33; embodied carbon: §5.10e, since 0.28); rotation of objects per iteration (only position is stored per state today); QGIS
  data management by object (groups rather than one layer per category, flagged 261110).

### 5.10a Assemblies and section views (Built 0.26)
- **Assemblies** (`ridge_core.assemblies`): see the decision log (261204). `layers_of(element)` is
  what anything is built of (its assembly's layers, else its own); `section_rows` and
  `section_pixels` draw a build-up for both apps; `Library` is the office table; `ground_rings`,
  `ground_meshes` and `ground_quantities` are the ground treated round plants.
- **Section views** (`ridge_core.sectionviews`): `SectionLine` (the stored line; `frame`, `band`,
  `planes`, `camera`), `cut` (what it shows: `Cut`, with `strata` and `lines` for what lies in the
  ground) and `page` (the drawing). The session's `sections` (`sectionservice`) is the list, the options and the
  PDF for both apps; `panel.SECTION_APP_BUTTONS` names what only one app does. QGIS:
  `rect_tool.Line2Tool`, `layers.load_section_lines`, `profile_view.SectionProfileView`. Blender:
  `section_view.py` (the line as an object, `take_edits`, `apply_clip`, `follow`, `camera`).

### 5.10b Soils (Built 0.27)
`ridge_core.soils`: `Column` and `Horizon` (the ground at a place); `add_unit`, `add_pit`,
`set_pit`, `remove_survey`; `Ground` (which column applies where: `at`, `column_at`; its `serial`
changes when the soils do); `along` (a section's strata and lines), `cut_report` and
`hardscape_dug` (volumes by horizon, flags), `crossings` and `level_lines` (the lines on the graded
ground), `side_crossings` and `rail_marks` (the rail preview), `exposed` and `exposed_areas` (the
horizon a cut lies in), `skirt` (the wall). `session.soils` (`soilservice.SoilService`) is the list, a pit's
options, `soil_report` (worked out again only when the terrain, the hardscape or the soils
changed); the hooks into sections and the rail preview stay on the session. QGIS: `layers.load_soils`,
`load_soil_results`, the `_Soils` list. Blender: `soil_view.py`.

**The ground is a solid (0.33, Fen 261206: "never open to any side")**. `ridge_core.ground_solid.build` makes
one closed mesh of the ground shown: the terrain on top, a wall on every edge that shows (the site's edge, and
each section's planes), a closed underside. Each wall is the layer cake (`soils.skirt`), every band clamped below
the ground (the old rule pinned them above a cut: the "planes" Fen saw) and above the underside; where a step
is deeper than anything known it is plain earth; with Soils off, or where no soil is known, plain earth to the
**Earth depth** (Terrain › Advanced, 3 ft). **The underside is a cap on what is known** (0.33.3, Fen 261207: "The
only things we have modelled would be what we have data for, so the bottom would just be a cap"): as deep as the
soil goes at each point (with Soils off, the Earth depth), and each of its points kept under the lowest ground
round it (`lowest(xy, r)`: in Blender a grid of lower bounds from the very terrain mesh drawn), so no triangle of
it comes up through the terrain between its points (0.33's "lumps", where the soil was thin and the Draft mesh
coarser than the surfaces it was measured on). 0.33.2's flat base (Civil 3D's Fixed elevation) was tried for a
day and dropped: 200 ft of plain earth under a few feet of soil. The terrain's seam skirts (`_skirts_inside`) are
ended at the underside, inside the solid (they hung up to 12 ft under it: "the ghost vertical planes"). The
underside is triangulated by PythonCDT with the walls' feet as fixed edges. (In 0.33 it followed the soil's bottom
a hair under the ground at its own points only: the lumps.) `edges_open` and `upright_gaps` check it is closed (tests, and Site B: none).
Blender (`ground_view.py`): the region is where the terrain meshes drawn really are (`footprint`: each mesh's
upward faces' own edge, seams closed, no holes, 0.02 ft inside so heights are read on the terrain; 0.33.2, Fen
261207 "Edges are peeling away": the terrain surfaces' boxes reached past where the coarser ring ends), cut by
the section blocks only when the terrain really is cut (`section_view.is_cut`; Fen's screenshots 261207: a block of
ground under a whole terrain); the shown ground comes from ray
casts on the drawn terrain mesh (cast from just above its top: from far above, float32 lost 0.06 ft); the
surveyed ground is hung from it (shown minus graded plus surveyed), so the surface and the walls meet exactly;
one "Ground" mesh with a material a horizon, rebuilt only when what it depends on changes. "Soil under the
terrain" is gone: the ground is always solid. **Colour cuts** colour the terrain itself between the crossing
lines (per-vertex horizon depths, the material picks a colour a pixel; 0.33.2, Fen 261207 "not working": Solid
view shows each material's viewport colour only, so each cut face also takes a copy of that material in its
horizon's colour, `soil_view.materials_for`). The **Key** is grouped by horizon (O,
A, E, B, C, H: `soils.GROUPS`), each horizon's own colour under a Detailed caret.

### 5.10c From Ridge Points (Built 0.32; contract 5 in 0.33; contract 6 in 0.104.1)
The point cloud plugin is **Ridge Points** since its 0.7 (Ridge-PCC before; github.com/RDG-coop/ridge-points); the
caret is "From Ridge Points". **Contract 6** (0.104.1; Ridge Points 0.8.8, its `docs/CONTRACT.md`): a two-part
version, any minor of a major Ridge knows read (`contract_minor`; what Ridge doesn't know passed over); the run lists
the files it made in `run_info.outputs` (role, path relative to the GeoPackage's folder, size, fingerprint), and
Ridge finds them there by role, never by name (`ScanRun.output`: the labelled clouds are `cloud_air` and
`cloud_ground`). The GeoPackage is `Ridge Points to Ridge_<code>_<YYMMDD>.gpkg` in the project folder, the latest
date; the older names are still found (`fromscan.WHERE`), and an older run's clouds by their names beside each scan
(`CLOUD_SUFFIXES`, `labelled_clouds`). Contract 5 (read with 1 to 4): several ground-based scans a site
(`run_info.sources`; a tree has the same TreeID in every cloud); a file of several runs is read as its last.
`ridge_core.fromscan` reads Ridge Points' GeoPackage with sqlite3 alone (no GDAL: both
apps read it): `open_run` (its `run_info`, CRS and units checked, a contract version Ridge doesn't know said
plainly), `bring_in_trees` and `bring_in_buildings`. Everything brought in carries `Ridge_FromScan` (its file's
name, run, id there, confidence, a fingerprint of how it was made). Brought in again, an element whose fingerprint
still matches is redone from the file; one changed here since is left as it is and said; one gone from the run is
left in place and said.
- **Trees** are plants (`plants.place_plant`) of the species "Unknown tree" (type Tree), Existing in the first
  phase, at the trunk on the existing ground, the scan's height and canopy their own values, the DBH and crown
  base kept. 0.33: only those inside a chosen context layer's outline, at least a least height and as sure as a
  least confidence (`settings`/`set_settings`, `Ridge_FromScanSettings` on the project, so both apps agree;
  what is left out is counted and said; one brought in before and left out now stays, said). How each was found
  (`method`: traced or canopy) is kept, and a traced tree's stems (`trunks`, 3D lines) as `Ridge_FromScan.Trunks`.
  **Show scanned trees as** Plants, Points or Both: as Plants, the points of the trees brought in are hidden
  (Blender leaves them out of the cloud; QGIS filters the layer, `TreeID NOT IN (…)`: `tree_filter`); as Points,
  their plants aren't drawn. Blender draws each tree's points as an object of its own ("Tree N points", in the
  cloud's "… trees" collection: selecting one selects the whole tree), and the traced trunks as hub lines.
- **Buildings** are standard IFC: an `IfcBuilding` under the site with a storey "Ground"; an `IfcWall` per wall
  of an "Existing wall" type (6 in wood frame; a measured thickness that differs gets its own type), placed with
  X along the wall and Y inward, its layer set usage `POSITIVE` with no offset: **the wall's line is its outside
  face and the thickness grows inward**, so a thicker assembly never moves the outside (Fen 261206); corners
  joined (`IfcRelConnectsPathElements`). The roof an `IfcRoof` of `IfcSlab` faces (an "Existing roof" type, 8 in
  roofing, `ROOF`). Each opening an `IfcOpeningElement` voiding its wall, filled by an `IfcWindow` or `IfcDoor`.
  `Pset_*Common.Status` is EXISTING. No inside walls (Fen 261206). With no walls in the file, they are drawn
  from the building's outline up to its eave. 0.33 (contract 5): a wall with a **wall face** (`building_wall_faces`:
  its outside from the ground up to the roof's underside, a gable end to its peak) is that outline in elevation
  pushed inward by its thickness (an `IfcExtrudedAreaSolid` of an `IfcArbitraryClosedProfileDef` in the wall's
  XZ plane, extruded along its +Y); the **steps between roof levels** (`building_roof_steps`) are short walls of
  their own (`IfcWall` USERDEFINED, ObjectType "Roof step"; not part of the outline, not joined). The outline is
  the walls' outside lines joined into a ring (until 0.33 the corners in the order the file listed the parts:
  RDG's house came out 3,229 sq ft for 3,935). Windows and doors wait for Ridge Points' `building_openings`.
- **Demolition**: `Ridge_Building.Events` as plants' events: a Remove in a phase draws the building in that phase
  and not after (`demolished_in`, `set_demolished`, `standing`).
- **Drawing**: `fromscan.shapes` turns each part's IFC shape (extruded solids and face sets, the two Ridge writes)
  into a mesh in local coordinates; both apps draw from it (Blender has no IFC geometry engine bundled). QGIS: a
  Buildings layer of outlines in Hardscape + Structures. Blender: Hardscape + Structures ▸ Buildings, an object
  a part, the walls cut by their openings (Boolean modifiers, the openings hidden); in Bonsai mode Bonsai draws
  them and Ridge only hides those demolished.
- `fromscan_sample.py` writes a made-up GeoPackage of the contract's shape (v4, or v5 with wall faces, a roof
  step, a trunk and a short tree; RDG's scans are private). Checked on Ridge Points' real sample (RDG's house and
  barn: 3 buildings, 1,004 trees): 61 walls all drawn, valid IFC, the outlines as the file's.

### 5.10d Structures (Built 0.33)
A main section, under Hardscape: **every `IfcBuilding`**, whatever made it (`ridge_core.structures`): brought in
from Ridge Points, made here, or from an architect's IFC (the From column says which). Ridge keeps no building
of its own (Fen 261206: "New building would create a new building in the IFC. Ridge would just read this"):
**+ (New building)** makes an empty IfcBuilding under the site with a ground storey, to draw into with Bonsai's
tools; **Add selected to building** puts the selected walls, roofs, slabs, windows and doors in the picked one's
storey (`spatial.assign_container`; one in another building is moved, and said; a place or a non-building part is
refused, and said; QGIS draws buildings as outlines, so their parts are picked in Blender). Each building:
**Demolished in** (the same events as before), its **eye** (`Ridge_Building.Hidden`, kept in the IFC so both apps
agree), delete (with its parts). Both apps draw every standing, shown building from `fromscan.shapes`, which
draws a shape Ridge doesn't write with IfcOpenShell's own geometry. Bonsai mode: Bonsai's objects, hidden as
Structures says.

### 5.10e Carbon (Built 0.28; soil carbon 0.33)
Two kinds of carbon, said apart, both worked out and never stored (one-way derived data).

**Making the materials** (`ridge_core.carbon`, 0.28): every hardscape and treated ground is layers of named
materials with a thickness over an area (`assemblies.layers_of`); carbon of a layer = volume × density × factor
(kg CO2e a kg: low, typical, high), wood's stored carbon apart. Factors: the **Carbon Conscience Dataset by
Sasaki** (Version 3, 2024, Table 1c; CC BY-NC 4.0, named wherever its figures show), each Ridge material matched by
hand to one of its rows (`SOURCE_ROW`); a project's own factors come first (`Ridge_Project.CarbonFactors`).
Moving earth: its rows 44 (fuel a cubic metre), on the larger of cut and fill. Assumptions: cradle to gate only
(A1–A3): not hauling, laying, replacing or the end of life; Wood frame and Roofing (the scanned buildings'
assemblies) have no figure yet and are said, never counted as zero.

**Soil carbon** (`ridge_core.soilcarbon`, 0.33, Fen 261206: "integrate this into our soil system"): what the
design does to the carbon the soil holds, long term, from RDG's own study, **Land Cover-Adjusted Soil Organic
Carbon Mapping for Massachusetts** (SOCMA, 2025). Soils › Soil carbon, both apps; each phase's change in the
panel; the state's in the HUD (a last row). How it works, and every assumption:
1. **The table**: the study's carbon for every SSURGO map unit × 17 land covers (t C an acre at 0–30 cm, 0–100 cm
   and full depth), from its GeoPackage into the office library as `SoilCarbon.csv` (`import_study`), for every
   project. Ridge's soil units carry their mukey (`Ridge_Soil.MapUnitKey`): Site B's 10 all match.
2. **The conversion multipliers** for the 8 upland covers, with the bootstrap 95% range, copied into the code as
   the study sent them (`CONVERSIONS`). They are for 0–100 cm, so the change is at 0–100 cm only.
3. **The existing land cover** of each soil unit, as shares (`Ridge_SoilCarbon.ExistingCover`): read in QGIS at
   Refresh, when a unit has none, from the study's own streamed map of today's carbon at 0–100 cm (its Cloud
   Optimized GeoTIFF, only the window over the site, 10 ft cells: `intake/socma.py`). The map holds carbon, not
   cover: **a cell's cover is the one whose table figure for that soil is nearest the map's** (uplands first in a
   tie). Assumption: the shares apply evenly over the unit. Where the map has none (outside Massachusetts, or not
   read yet): the project's fallback ("Existing land cover where the map has none"; "Not counted" by default). A
   Planting Area can say what is under it now (its "Under it now" option), which wins.
4. **The design's land cover**, the first that applies (Fen 261206; the mapping sent to RDG's colleagues, which
   they are checking): sealed hardscape and new buildings Impervious; **permeable paving left out** (its top layer
   or name says gravel, stone dust, permeable, deck…) ⚑; a new Planting Area by its Land cover option, or by its
   plants (mostly grasses and forbs Grassland, shrubs Scrub/Shrub, trees Deciduous Forest, evergreens Evergreen
   Forest); Lawn Developed Open Space; **food forest Deciduous Forest for now** ⚑ (to map later); vegetables
   Cultivated Land; hay Pasture/Hay; rain garden Grassland ⚑; mulched bed Developed Open Space ⚑; a new tree's or
   shrub's mature canopy; **ground graded and not covered by anything above Developed Open Space** ⚑, and cleared
   ground the same ⚑; a demolished scanned building's footprint Developed Open Space ⚑. Green roofs: Impervious
   (no ground soil under them) ⚑. What the existing state already has (its hardscape, Existing plants and areas,
   scanned buildings standing) is no change.
5. **The change**: in each piece of each soil unit, the table's carbon for the soil and the existing cover ×
   (multiplier − 1) × acres, × 44/12 for CO2e; low and high from the multipliers' 95% range. Positive: more held.
6. **Grading disturbs** the top 30 cm where the grading cuts or fills (its earthworks' bodies in plan): that
   carbon is said apart, at risk, not added (kept if the topsoil is kept and spread again).
7. Said in plain words: long term (where the soil settles over decades, not this year); Massachusetts only; no
   multipliers for wetlands, bare land, shore and cranberry (left as they are, their acres said); the study's
   Cultivated Land holds more than Developed Open Space, against expectation (its report explains), and Ridge
   follows its figures; acres with no soil unit or no known cover are counted and said, never guessed.

### 5.10f Stairs, seams, linked buildings and spot elevations

- **Stairs** (`stairs.py`) are a hardscape whose Shape is Stairs, an **IfcStair**, so they are listed, drawn,
  given an assembly, written and counted as any hardscape is. Free-standing (along a line of their own, bottom on
  the ground, top on the ground at the other end unless a Top elevation is given) or in an Alignment between two
  of its stations (the Alignment grades the slope; the stairs fill it). As many equal risers as it takes for none
  to be higher than Rise; a run shorter than Run is said ("too steep"), never hidden. Each step is a solid block
  down to its structure depth. Not yet: landings, handrails, nosings, a typed riser count (§18).
- **Hardscapes meet at seams** (`seams.py`; `Ridge_HardscapeMerge`: on, a distance, 0.5 ft). In the list's order
  each keeps its own outline, cut back where an earlier one is and grown across a gap no wider than the distance.
  `hardscape.footprint` is the merged outline, `own_footprint` as drawn. The seam is drawn in both apps and the
  DXF; each side keeps its own material and height.
- **Architects' IFC buildings, linked** (`linked.py`): an IfcBuilding of Ridge's project, a row of Structures,
  pointing at their file (relative to the project's folder) with where it goes and its hidden layers in
  `Ridge_LinkedModel`. Nothing of their model is copied: it is read from their file (remembered while unchanged),
  placed by its IfcMapConversion (else at the project's center, said), then moved and turned as one from its
  options. Its layers are the presentation layers their software wrote. Drawn as any building
  (`fromscan.shapes`, `footprint`). The map conversion's Scale turns their own unit into the map's (0.94.0: a file
  in millimetres with Scale 0.001 is drawn at its true size; the points are read in metres already).
- **Import an IFC** (`ifcimport.py`; General › Import › IFC; 0.94.0): an IFC no Ridge made is never opened as a
  project (`project.is_ridge_model`; Ridge would write its phases and states into it). Brought into the open
  project instead: its vegetation (a geographic element of PredefinedType VEGETATION, or whose name or type says
  tree, shrub, hedge ...; never grass, lawn or verge, which IFC calls vegetation too; at least 0.3 m) becomes
  Ridge plants, one species per name, at the middle of each one's base on the state's ground (beyond the terrain:
  at its own base, said), each remembering its file and GlobalId (`Ridge_Imported`, so a second import adds none);
  the rest is the file linked as one building of Structures, the plants left out of it (`Ridge_LinkedModel`
  Skip). One with no map position, or one placed more than 5 km away by it (another coordinate system), is put at
  the property's centre, its origin on the ground. The report (kept with the linked model) lists each category of
  element, how many, and where it went.
- **Spot elevations** (`spots.py`; Views › Spot elevations, "Labels" until 0.105.36): an IfcAnnotation each, free or tied to an
  operation's vertex or station. **Its elevation is never stored**: what is on top there in the state shown (a
  hardscape's top where one covers it, else the finished grade), worked out each time (`place`, `top_at`). One
  that cannot be placed has no number and says why. A circle with a cross and the number (`symbol_lines`): a
  point layer in QGIS, over the view in Blender (placed by typing or by clicking on the terrain), on
  LS-TOPO-SPOT in the DXF.

*History: by-version §5.9n (0.45), §5.9o (0.46); spots by a click: STATUS 0.56.*

### 5.11 Planting (Partial)
- **Built**: each species is an IfcGeographicElementType (VEGETATION) with `Pset_VegetationCommon`;
  plants are occurrences whose XY is authored and Z derived from finished grade (always on the
  terrain, in every host); instanced in Blender (one mesh per species).
- **Planned**:
  - **Species library** (the Library chunk) with defaults: names, LandFX identifiers, sizes and ages
    at planting and maturity, growth curve, lifespan; per-plant planting date, removal date,
    overrides.
  - **Representation tiers** with fallback: 2D plan symbol and elevation symbol, simple proxy body
    (visible in any IFC software), Deep Tree model (fast, referenced), Botaniq model (renders,
    referenced). Heavy models stay in the asset store on Google Drive, never embedded; a Blender
    display layer places the best available model; Bonsai and others see the proxy.
  - **Instancing everywhere**: geometry once per species type as a representation map; occurrences
    are mapped items; Geometry Nodes instances in Blender; symbols in QGIS. Same for repeated objects.
  - **Seasons** (requested 261117): plants carry seasonal appearance, so choosing a season (later a
    date) changes how they are drawn: leaves off in winter, flowering, autumn colour. Species types
    hold seasonal variants or parameters; a project/scene setting picks the season.
  - **Growth and succession** over time from stored dates and curves (animation in Blender).
  - **Open plant schema** published through bSDD now, namespaced IFCX later.
  - **LandFX**: import from LandFX schedules (earlier tools exist); the return path to LandFX is
    deferred (IFC keeps the identifiers it needs).

### 9.7 Scripts & Models, the HUD, drawing with dimensions (Built 0.16.0, 0.17.0)
- **Scripts & Models** (QGIS only; its own plugin from 0.22, and its own repository after 0.30, with
  nothing of it left in Ridge: github.com/fenjoh/models-scripts-organizer; as it was when it left): QGIS's Processing scripts and models, from the folders QGIS's
  Processing settings name, as two lists (shown name, group, subfolder, 🔒 when read-only, ⚠ when
  something it needs is missing). Changes are made in the files as QGIS reads them
  (`ridge_core.processing_library`): rename = a script's displayName / @alg label, a model's name
  (other models that run it are changed to the new id); group = group/groupId or model_group; a
  subfolder is a real folder; the file name in each item's options; needs = imports and the
  algorithm ids it runs, checked against QGIS's Processing registry. Deleting a non-empty group or
  subfolder warns first, then moves its items to no group / its files up. Works with no project.
- **The HUD** (both apps, Ctrl+Alt+H or its toolbar button): a click on a plant, Pad, Linear, one of
  a Linear's stations or vertices, hardscape or a Planting Area shows its basic settings (the
  panel's own fields, nothing Advanced) in a compact box by the cursor. What was picked and its
  settings are `ridge_core.hud` and the session's `hud` (`hudservice`); QGIS draws a floating box (smaller font), Blender
  a popup panel (tighter rows). A vertex of a Keep Z line gets its height.
- **Drawing with dimensions**: QGIS has its own (the Advanced Digitizing floater: distance and angle
  by the cursor, Tab between them), which Ridge switches on when it starts a drawing. Blender has
  none, so Ridge has a tool (`ridge.draw_dims`; logic in `ridge_core.dimensions`): a rectangle
  (width, depth, turn) or point by point (length, angle), Tab between them, type to hold a value,
  into the Areas or Linears object, or as a plain curve for hardscape and Planting Areas.

### 5.11c Plant models and LandFX export (Built 0.15.0)
A plant type's Complex model lives in the Blender file only (the hidden "Ridge plant library": the
whole model, its wood, its leaves); the IFC holds the Simple model traced from it (0.18.1): three
crossed upright planes, each the model's silhouette seen square on, and its plan outline a third of
the way up, so any IFC program shows a plant of the right size and shape. The plan outline is also
the type's FootPrint (standard IFC), which QGIS draws as the plant's plan, with a mark at its middle
by status (an empty circle Existing, a plus New, an x Kill or Remove). (0.104.1: the outlines and their branches
or spokes are shapes in their own read-only layers, Plant outlines and Plant lines, under the Plants layer's marks;
until then text in the Plants layer read again at every map draw: 6,500 plants 2.2 s a draw, now 0.23 s.) Blender draws Simple or
Complex (a scene setting), a Kill plant as its wood. The model is picked from the selection or by
name (a search of the scene's objects). The LandFX export writes a DXF of the plants (blocks, layers, LandFX's PLANT
data as imported) to Insert into the LandFX drawing; Ridge never writes DWG.

**Shared, not copied (0.33.1, Fen 261206: his .blend reached 2 GB).** Until 0.33.1 a species given a model
(from the plant model library, another species or its plant type) took a copy of every mesh, scaled to its
height, and each look (fall, foliage, flowers, fruit, its season mesh) was another copy a species: 14 of
Site B's trees were one Botaniq tree, 3 or 4 copies of about 50 MB each. Now (`blender/model_share.py`)
a species points at the model it shows (`model_key`; the map is kept on the plant library collection, in the
.blend). A model's meshes stay at the model's own height: each plant object is scaled by its species' height
over the model's (`factor`, on top of its size on the timeline's date; a Planting Area's library objects the
same, its Collection Info keeping their transform). A look's parts are joined once a model; a species' fall,
bloom and fruit colours and its season materials go on its plants' material slots (object-level materials:
`look_slots`, `dress`): the season-by-material mesh is the model itself. A species taking a model of its own
again leaves the others with the old one (`rehome`); one given a bare or dead model of its own gets its own
copy first (`materialise`). Opening an older file shares the copies that are one model at another height
(`consolidate`, said once). The models are kept in the .blend (Fen: "just keep the models in the blender
file"); **Advanced › Plant models › Keep them in Ridge Files** writes each model once to "Ridge Files › Plant
models" and links it (relative), the looks made from it staying in the .blend; a model changed here is brought
back first and moved again at the next save. No copy a species goes to Plant models any more; one picture file
a model in Plant images. "Remove the older files" deletes what nothing uses there (asked first).

### 5.11b Planting Areas (Built 0.14.0)
Grass, groundcover and planted mixes over an Outline (in or out, holes, an edge feather) or a
Painted grid (its weights in the IFC, painted in Blender). Only the area is stored: an
`IfcGeographicElement` (USERDEFINED `PLANTINGAREA`) with a FootPrint and `Ridge_PlantingArea`.
Ridge Core chooses the plants' places from the area's seed (a jittered grid at the density, so a
minimum spacing; kept by the weight; off hardscape and tree canopies), the same in both apps; QGIS
draws them as points, Blender instances them with Geometry Nodes. Draft (grass blades) or
Simple/Complex (a mix of the project's plants with shares); the mix's counts go to the plants list.
Status as events, as single plants. See docs/briefs/2026-11-23-claude-design-planting-areas.md.

### 5.11a LandFX plant data (Built 0.7.0)
RDG's LandFX Schedule Processor (four LandFX exports → Processed Template) is in Ridge Core
(`ridge_core.landfx`, checked row for row against RDG's script) and in Ridge's toolbox. The
Processed Template's values go on the **plant types** (Ridge_PlantType: PlantType, Code,
Botanical, Common, MatureHeight, MatureSpread, MatureAge, PlantedHeight, PlantedWidth, PlantedAge),
so both apps see them and the symbols draw at their sizes. The **Planting list** (both apps) lists
plants by LandFX type and botanical name with counts; values are editable, and an edited value is
**locked** against re-imports (as RDG's Blender add-on). Matching by symbol, then code, then
botanical name.

### 5.11d Habitat pattern (`habitat.py`; Bio › Habitat Pattern)

Step 1 of the ecology proposal (`docs/briefs/2026-12-09-claude-ecology-proposal.md`). Region: New England. **Ridge
reports patterns and names its sources; it does not score a design or say which species are present.** The method,
and which figures are sourced and which are Ridge's starting points, is under "Methodology as built" below, kept
current.

- **Cover** for the state shown some years after its phase (Years, 20): canopy (trees whose crowns, grown by the
  Timeline, reach Canopy from), shrub, built. Clearings take their plants away as they always do.
- **Woodland patches** (W1 … by size): area, interior beyond the Edge depth (100 ft), shape. **Edge condition**:
  each outline in runs by what lies outside it (hard, soft, open).
- **A clearing's before and after**: woodland and interior with and without it, and which of Forman's changes it
  is (`change_of`).
- **Vernal pools** from a chosen context layer: the 100 ft envelope and the 100 to 750 ft critical habitat, with
  the checks of Calhoun and Klemens that Ridge can make.
- **Corridors** between patches within a distance (C1 …), each named and rated by what it crosses.
- **Nothing is stored but the settings** (`Ridge_Habitat`); everything is worked out when asked
  (`HostSession.habitat_*`). Drawn as lines in both apps; in Blender also as pale volumes over the canopy
  (`habitat_view.py`), whose look is a first guess awaiting Fen's eye.

*History: by-version §5.9p (0.47).*

#### Methodology as built (kept current as it evolves)

What Ridge works out today, how, and which figures are sourced and which are Ridge's own starting points to tune.
Code: `core/src/ridge_core/habitat.py`. Settings (Bio › Habitat Pattern › Settings) are the only thing stored
(`Ridge_Habitat`); everything else is worked out again when asked.

**1. Cover** for the state shown, *Years after the phase* (20) on. Its plants are taken as grown by the Timeline.
- Canopy: trees at least *Canopy from* tall (20 ft), as their crowns. Gaps narrower than *Close canopy gaps under*
  (15 ft) are closed.
- Shrub: smaller trees and shrubs.
- Planting areas count by their tallest tree.
- Built: hardscape, buildings, and the bases of grading operations.
- Clearings remove their plants as they do everywhere in Ridge.

Limit: only the plants Ridge holds. A wood the scan missed is not there.

**2. Woodland patches** (W1 … by size): canopy pieces of 2,000 sq ft or more. For each:
- area;
- interior, beyond the *Edge depth* (100 ft; tens of metres for light and wind, NOAA 57185);
- compactness, 4πA/P² (1 is a circle);
- elongation.

Compact patches keep interior; long, thin ones are all edge (Forman 1995).

**3. Edge condition** (Fen 261210). Ridge looks at each patch's outline every 10 ft and checks what lies 15 ft
outside it:
- hard: built ground, within 2 ft;
- soft: shrubs (a feathered edge);
- open: anything else, such as meadow, lawn or field.

Runs of one kind are joined. A patch's options give the length and share of each kind. The 10 ft and 15 ft are
Ridge's own figures. Not yet: softness in height (the step-down from canopy through shrub to meadow), which needs
the section and the point cloud's height bands.

**4. A clearing's before and after.** Ridge works out woodland and interior with and without the clearing, and names
the change by Forman's types:
- perforation: a hole inside the patch;
- dissection: a strip through it, so one patch becomes two with a barrier between;
- fragmentation: several pieces;
- shrinkage: the edge trimmed back;
- attrition: a small patch gone.

**5. Corridors** (Fen 261210 21:14: "notes about corridor width and distance … quality of corridors").

*Which pairs are linked.*
- Patches within *Corridors within* (600 ft; Ridge's start) of each other. A pair is skipped when a third patch lies
  nearer to both, since the way runs through it.
- Vernal pools within 1,550 ft of each other (pool links P1 …): Calhoun & Klemens treat pools as clusters, and wood
  frog juveniles travel about 1,550 ft. The juveniles' figure is still to check, see Numbers below.

*How a link is measured.*
- Each link is the shortest line between the two, taken from the middle of where they face each other.
- Every 10 ft along the line, Ridge measures the width of continuous cover (shrub or canopy) at right angles to it.
  This gives the **narrowest width**, the **gaps** (stretches with no cover across them: their total and the
  longest) and whether the line crosses built ground.
- Over a band *Corridor width* wide (50 ft), Ridge also works out the share of cover and the share of built ground.

*Rating* (Forman: the narrowest width and the gaps decide a corridor's use):

| Kind | Rule | Quality |
|---|---|---|
| Broken | 25% or more built (a barrier to most woodland species) | Poor |
| Strip corridor | No gaps, and at least twice the edge depth at its narrowest, so interior runs all the way (Forman's strip corridor) | Good |
| Line corridor | No gaps, but under twice the edge depth at its narrowest: all edge (Forman's line corridor) | Fair, or Poor if narrower than *Corridor width* |
| Stepping stones | Gaps, but half or more covered | Fair, or Poor if a gap is longer than 100 ft |
| Open gap | Anything else | Poor |

A corridor longer than 10 times its narrowest width drops one grade, because longer corridors need to be wider
(USDA National Agroforestry Center buffer guide 2.9).

The 25%, the 50%, the 100 ft and the 10 times are **Ridge's starting figures, to be replaced by Forman's,
Dramstad's and Klemens's own** once the books' passages are in hand. Their source and the assumptions behind them
are said in each corridor's options.

**6. Vernal pools** (Calhoun & Klemens 2002). They come from a chosen context layer, as points (given a 10 ft
depression) or outlines. Each pool gets:
- the envelope, 0 to 100 ft;
- the critical terrestrial habitat, 100 to 750 ft.

Ridge checks the rules it can: nothing built, cleared or graded in the envelope, and under 25% of the critical
habitat developed. From those it states the habitat condition. Biological value needs a field survey, and Ridge
says so.

**7. Showing it.**
- QGIS: the Habitat pattern layer, as lines.
- Blender: translucent volumes on the ground (`habitat_view.py`).
  - Woodland and interior rise 30 ft over the canopy height.
  - Edges are low, thin curtains, 8 ft high (rust hard, yellow-green soft, straw open).
  - Corridors are bands: dark green strip, green line, light green stepping stones, straw open, red broken.
  - Pools are blues.
  - Each volume fades from its foot to clear at its top.

**Next** (the Order below): edges in section and their softness in height; barriers from Linears with a traffic
setting; the species-group table, so that a corridor's quality is given per group (the same gap stops a beetle but
not a deer); Forman's and Klemens's own figures in place of Ridge's starting ones.

### 5.11e Solar clearing (`solarclearing.py`; Bio › Clearing, Kind Solar; 0.93.0)

A clearing is of a kind (`clearing.kind_of`): **Area** (0.31: the plants of its types whose trunk is inside are
removed from its phase on) or **Solar** (Fen 261217: "how much sun I want there from what month to month ... what
trees need to be cut down to get that sun to that spot"). A solar clearing keeps its months, the hours of direct sun a
day wanted (on average over those months, over all of it; 80% of it until 0.105.16) and the trees it cuts (`Cut`), nothing else of its own.

- **Work out** follows the sun (the site's latitude; the 15th of each month, every half hour of solar time) from points
  over the outline, half a foot above the phase's ground, through a grid of 2 ft cubes reaching 300 ft round it: the
  ground (never cut, its share said), each Ridge tree and shrub standing at the clearing's phase (its size then, its
  crown an ellipsoid from 0.3 of its height to its top) and each tree of a labelled point cloud (its own points, by
  TreeID; one brought in from Ridge Points as a plant is that plant).
- **Leaves**: a crown in leaf lets 10% of the sun through; a deciduous one out of leaf (its own Leaf out and Leaf
  fall) 60%. A cloud's tree with no plant is in leaf all year.
- **The trees chosen**: every one whose crown is in the sun's path (0.105.19, `SunPath`, below; until 0.105.18 the
  fewest that brought the hours); whole trees. A tree off the property (the project's property outline) is cut too,
  unless Keep trees off the property. The person cuts or keeps any tree by its button; Work out again replaces what is ticked.
- **What a cut does**: a plant is removed at the clearing's phase whatever phase it was planted in (an Existing tree
  cut from Proposed; one planted after the clearing's phase is not there to cut). A point cloud's tree is left out of
  the cloud from that phase on: Blender drops its points; QGIS filters the layer by TreeID, as Show scanned trees as
  Plants does. A plant brought in from Ridge Points takes its points with it.
- Its own cuts are not counted while it is worked out again (`clearing.without`), so a tree it cut is in the way again.

**0.105.15** (Fen 261222, testing on Site E):
- **Held until Refresh.** A session holds what the clearings clear as it was before the first change
  (`clearing.hold`, taken by every changing call of `ClearingService`); the plants removed and the point clouds'
  points are read from that (`clearing._applied`) until Refresh lets it go (`core_refresh`: `release`, then the solar
  clearings that changed since they were worked out, `work_out_stale`, by `clearing.asks` against `WorkedFor`). The
  lists, options, outlines and lines show the clearings as they are. Without a session nothing is held.
- **Any point cloud.** An Area clearing takes everything inside it but the ground, buildings and the vegetation of
  the types not ticked (`kept_classes`). A Solar clearing takes what stands in the sun's path to it
  (`solarclearing.sun_bands`): slabs of height 10 ft thick, each the clearing moved towards the sun by that height for
  every hour wanted; the clearing's ground is level pieces 5 ft apart (`_terraces`), each moved from its own height,
  to 200 ft above it; a point less than 3 ft above the ground under it stays (`clearing.off_ground`; not in QGIS's
  PDAL copy, which has only the cloud's own ground class).
- **The trees chosen**: each tried on its own rays only, and cut only when it brings a point to the hours wanted or
  gives the clearing 0.05 h a day more on average (`WORTH_H`): hours that can't be had no longer cut sixty trees.
- **Time-of-day window** (`FromHour`, `ToHour`, solar time): only that sun counts, everywhere the sun is read.
- **What is drawn** (display only, both apps unless said): the **limit of clearing** (`clearing.limits`: round the
  clearing and the trees it cuts; round the points it takes out of the clouds, read at work-out and kept as
  `CloudLimit`); the **solar banana** when asked for (`ShowBanana`): Blender, the sun's path as a see-through shape
  colored by month, its arcs a month, lines an hour and a few rays from the outline's corners, labelled as text over
  the view (`solar_view.py`, `solarclearing.banana`; 0.105.20, below); QGIS, the same flat on the map, or for a tree
  of `TreeHeight` when set (`banana_plan`). Its look and its reach are under Advanced (Clearing).
- **Outlines** are drawn corner by corner or taken from a selected shape in both apps, and reshaped after: QGIS, the
  Clearings layer edited as any other (`reconcile._apply_clearing_edits`); Blender, Tab on the outline.

**0.105.16** (Fen 261222, the first test of 0.105.15 on Site E):
- A solar clearing's trees are worked out as soon as what it asks changes (`ClearingService._preview`, against the
  clearings as they are: `clearing.as_they_are`), so its list, limits and lines follow at once; what it clears is
  still held until Refresh. No button.
- The hours wanted are had over **all** of the clearing (`SHARE` 1.0; 0.8 before), by the trees cut and by the sun's
  path cleared from a point cloud alike; that path is the hours wanted round solar noon (`wanted_sun`), not every
  hour the sun is up.
- The trees' limit is drawn close round the clearing and each cut tree's crown (a concave hull; a convex one took in
  every tree between). The limits are lines of their own kinds (`linework`: `clearing_limit`,
  `clearing_limit_cloud`), styled in Blender as the rail preview is.

**What a cut shows** (`blender/ridge_blender/cutface.py`, 0.105.18; Fen 261222: "having that operation rock solid
would be ideal"). Each kind of drawn thing shows in a section's, a plan's or a work area's cut in one of three
ways, said once (`cutface.HOW`): **built** (the ground and its soils: the face made from the ground's own profile,
`soil_view.show_section_wall`), **filled** (a solid: sliced by `section_solid._slice`, the outline the slice leaves
filled by `cutface.fill`) or **open** (a surface or a line: sliced only). `fill` lays the cut's edges flat in its
plane, triangulates them with themselves as constraints (Blender's constrained Delaunay) and keeps the triangles
inside: by winding where every edge knows its solid's side and the outline goes round (two solids passing through
each other both filled, a hollow kept), even-odd otherwise. A plant is not sliced as a mesh (a modifier trims it):
where the cut passes through it is worked out as segments, and `cutface.fill_segments` fills the rings that close
(a trunk, a thick stem) when Sections › Fill cut trunks is on. A new kind of solid is one line in `HOW`.

**0.105.29** (Fen 261222). **Vehicles** (`vehicles.py`; Ridge_Project.Vehicles; Lib › Vehicles, the eighteenth
standard list, `listkinds.Vehicles`). A vehicle is six lengths: its length, width, wheelbase and front overhang,
and its tightest turn as the radius its inside rear sweeps and the radius its outside front corner sweeps. Two
come with Ridge: AASHTO's passenger car P, and a fire apparatus as the fire codes ask of an access road (IFC
Appendix D, NFPA 1: 28 ft inside, 48 ft outside, its wheelbase and overhang worked out from those). An open
Alignment has a **Vehicle** (`Ridge_Vehicle` on it: not one of its grading settings, so setting it regrades
nothing). With the rail preview on, `railservice.vehicle_lines` drives it along the graded line (`vehicles.sweep`:
the front axle on the line, the rear axle pulled after it a wheelbase behind, the body a rectangle on the two) and
adds two rails: **VehiclePath**, the edge of the ground its body covers, and **VehicleOver**, where that is off
the Alignment's own base (its travelled way). What it found is a line in the Alignment's options: how far it
leaves the way and near which station, which turns are tighter than it steers (the line's radius over a few
steps against `min_front_radius`), and for the fire apparatus a dead end over 150 ft. **Add a turnaround**
(`vehicles.turnaround`, `HostSession.add_turnaround`) puts Appendix D's hammerhead, Y or cul-de-sac at the line's
end as a hardscape Area of its own. Display and a note only: nothing is graded from a vehicle.

**0.105.30** (Fen 261223). **Open, keys, the section shown alone** (Blender). The panel's Open is
`RIDGE_OT_open_project`, which opens on Ridge's own whatever is installed. Ridge's three keys are one list
(`ridge_blender.ridge_keys`: Refresh, the pop-up menu, Click for options, each as `ridge_core.panel` words it),
bound at register and drawn in the add-on's preferences, where Blender keeps a changed one; in QGIS each is an
action registered with QGIS (`plugin.py`, `ridge_menu.keys`), changed in its Keyboard Shortcuts. The pop-up menu
is `RIDGE_MT_tabs`, a menu of the tabs' menus. Blender has no call that opens a panel's caret, so a section picked
(from the menu, from the search: `ui.show_alone`) is drawn alone by `ui.draw_alone`, as the last rows of the Ridge caret, under the tabs: the
section's own draw, with its panel's values (`ui._As`), and the sections inside it as carets; every other section
is left out by its poll (`ui.focused_away`) until All sections, or a tab, is clicked. **Built in**
(`fromscan.built_in`, `standing`): a building's phase, `Ridge_Building.BuiltIn`; `standing` is what every reader
asks (what is drawn, the sun's shade, the wind, the snow, the point clouds), so they all follow. **A clearing
follows its building** (`clearing.set_from_faces`, `follow_faces`; `clearingservice.follow_buildings`, at Refresh
before the solar clearings are worked out): it keeps its faces' corners and every point of the building as drawn
(`Faces`, `FaceRef`); each corner goes where the point it was is now, so a move, a turn or a reshaping point by
point is followed exactly; other points than then, it goes as far as the building's middle and says so. **The
latitude** (`RidgeProject.work_out_latlon`, `keep_latlon`, where pyproj is: a new project, QGIS): written when a
project is made, and by QGIS into a file that has none as soon as it is opened; every Save says itself in the
diagnostics (`merge._said_saved`). **The plan symbols' source** (`libraryservice.symbols_source`): a file chosen
on this computer (`plantlibrary.symbols_setting`), else the office library's folder.

**0.105.31** (Fen 261223). **A Bezier in QGIS** (`arcs.py`). QGIS has arcs and no Beziers. A stretch of a line
whose handles follow a circle was already an arc there (0.84.0). Any other curved stretch is now drawn as a few
arcs: `fit_arcs` cuts the cubic in half (de Casteljau) until the arc through a piece's ends and its middle stays
within `fit_for(project)` (an inch) of it in plan, `FIT_MOST` times at most; `to_parts(fit=)` gives them as one
CircularString part. QGIS hands a changed line back as points and the circles' handles (`from_parts`), the arcs'
ends among them. `put_back` looks, for each such stretch of the line as it was, for the very arcs it was given
(their ends where they were, their handles the circles'): found, the ends between the stretch's own two points
are taken out again and its two handles are the Bezier's own, so a stretch QGIS left alone is exactly what it was;
not found, the stretch is what QGIS drew. `reconcile` calls it before `carry` for Areas, Alignments and the lines
previewed while editing; `layers._curve_geometry` draws with the fit. **Clearings' order** (`clearing._counted`):
while a solar clearing is worked out (`without`), the clearings after it in the list are left out of what takes
plants away, Area clearings as well as solar ones; `solarclearing.RULE` is 4, so older work-outs are done again.

**0.105.32** (Fen 261223). **The origin of the Areas and Alignments objects** (Blender, `display._bundle_object`).
Each kind is one curve object, a spline a line. Its origin is the middle of its lines' box, set when it is drawn
(`matrix_world`, so it can be read at once), and its points are written from there. What reads a spline goes
through the object's matrix (`edits._splines`, `labels`, the tests' `pad_world_points`); what adds one writes
through `display.bundle_local` (the + buttons, `list_ops._start_line`; drawing with dimensions, `draw_tool`).
The object moved whole in Object Mode is read as every line moved, as before. **New lines' Heights**
(`grading.NEW_HEIGHTS`): given where an app adds one (`edits._apply_grading`, `reconcile`), not in `DEFAULTS`,
which is what a line already in a file is read with.

**0.105.34** (Fen 261223). **Areas and Alignments as objects** (Blender). Each is a curve object of one spline
(`display._line_objects`, from `build_grading_lines`), named by its id and name, its GlobalId on it
(`ridge_guid`), its origin the middle of its line. `session.loaded["bundle:areas"]` keeps what was drawn as
before (`lines`, `handles`) and which object was drawn for which id (`objects`). `edits._grading_changes(role)`
reads every object of the kind in the Ridge tree: one whose id was drawn, and is the first to claim it (the object
Ridge drew comes first), is that Area, an edit when its points or handles differ; its further splines, an object
without an id (`display.new_line_object`: the + buttons, drawing with dimensions; marked `NEW_LINE`), and a copy
carrying an id already claimed are new lines, and those objects are taken away once Refresh has made them Areas
(with the strays); an id drawn and not claimed is a deletion; a line closed or opened is a new one of the other
kind and the old one deleted. At a redraw an object whose id is no longer drawn (deleted, hidden, not in this
state) is removed, as is the one object of all of them from a .blend saved before. The Targets are still one
object told apart by `ridge_core.bundles`. **The latitude after a Save** (QGIS, `session._latlon_kept`): looked
for in the file after `merge.save`, written and saved again when it is not there.

**0.105.35** (Fen 261223). **Where a plant stands, read as an edit** (Blender, `edits.plant_where`): its
`matrix_basis` (it has no parent) and, only when its mesh is its own (Apply Location makes it so; every plant Ridge
draws shares its species' model), the bounds of that mesh's own vertices. Never `bound_box` or `matrix_world`: the
first is the shape after the modifiers (the section's cut trims a tree with one), the second is not worked out for
an object switched off. `_diff` never reads a plant with `hide_viewport` as moved. `fromscan._stacked`: the scanned
trees that share a place with another; `bring_in_trees` moves those back to the scan's place and stamps them again
(`Brought.unstacked`). **A part of a building taken out** (`structures.remove_part`, `structureservice.remove_parts`):
a linked model's by `linked.remove_parts` (the part's GlobalId in their file added to `Ridge_LinkedModel.Removed`;
`linked.shapes` leaves those out; `restore_parts`); a part in this file removed with its openings and their fillings
in a Base or when it exists only in the state shown, otherwise hidden in that state (`states.set_override`); a light
building refused in words. In Blender `scan_view.show` notes each part it draws (`session.building_parts`); one
whose object is gone is `scan_view.removed`, counted with the buildings' pending edits and applied first in
`take_edits`. **A building's origin** (`scan_view.AT`): a scanned building's one object and every part of a linked
model are written about one point under the building at its foot and placed there; `moved` reads the move as the
object's matrix times the inverse of that placing.

**0.105.36** (Fen 261223). **Dimensions and Leaders** (`annotate.py`, `annotateservice.py`; Views, after Spot
elevations, which was "Labels"). An IfcAnnotation each (`Ridge_Dimension`, `Ridge_Leader`: `Params`, JSON). A point
is `{x, y, tied, op, at}`: free; `vertex` or `station` of an Area or Alignment (resolved by `spots.tied_point`, as
a spot elevation's); `plant` (its position in the state shown); `building` (the point kept as it lies from the
middle of the building's outline, so it moves with the building and is not turned with it). `annotate.snap` turns
a click into a point: the nearest vertex, plant or building corner within the tolerance the app gives (QGIS: ten
pixels of the map; Blender: a sixtieth of the view's distance, never less than `SNAP_FT`). `place(project, sid,
kind)` returns each one's polylines, filled shapes (arrowheads, dots), text, where the text goes, its turn (kept
readable: `readable`), its side and its height on the ground; a dimension is aligned, horizontal or vertical, its
line off its points by `offset` (`offset_from`: the third click), its text `length_text` in the units and
precision chosen or the typed text with `<>` for the distance; a leader keeps where its text stands as it lies
from its point (`dx`, `dy`). Two standard lists (`listkinds.Dimensions`, `Leaders`; `panel.FIELDS["Dimension"]`,
`["Leader"]`; `note_items`, `note_options`). **Blender**: nothing is an object; `display.build_notes` (with
`build_spots`) keeps the lines, fills and texts per kind, `labels._draw_lines` draws the lines and fills,
`labels.note_text_places` sizes each text from its height on the ground as the view sees it and turns it with its
line; `lists.RIDGE_OT_note_click` takes the clicks (a dimension's two points and its line's place, Enter for the
usual offset; a leader's point and text place), keeps placing until Esc, and places one again (`again`).
**QGIS**: a line layer for each kind (`layers.load_notes`, display only: `DERIVED_ROLES`), a feature a line, the
filled ends features of `part` "fill" drawn by a geometry generator, the first feature of each carrying the text
with its place, turn, side and height, which `styles.style_notes` gives the label as data-defined position,
rotation, alignment and size in map units; `rect_tool.DimensionTool`, `LeaderTool` take the clicks. **DXF**
(`cadexport.notes_drawn`): the office table's Dimensions row, which was waiting, and a new Leaders row; text at
its own height, centred or ending at its point (`Item.halign`).

**0.105.37** (Fen 261223). **A project shared between computers.** The IFC keeps no whole path, only paths from
its own folder (the DEM, point clouds, linked models, linked drawings, result rasters, the last DXF). Those were
written by `os.path.relpath`, so with backslashes on Windows, and joined to the folder as they were, so a Mac read
"..\GIS\scan.copc.laz" as one file name: a cloud or a linked model outside the project's folder was not found
there (the DEM was, by the search under the folder). Now written by `util.portable_rel` (forward slashes on every
system) and read by `util.from_rel` (either). **The app's own file** (`ridge_path` in a .blend's scene,
`ridge/project_path` in a QGIS project) is the IFC's whole path on the computer that saved it; beside it both now
keep the path from the file itself (`ridge_path_rel`, kept at open and at every save of the .blend:
`session.remember_from_blend`; `ridge/project_rel`), and when the whole path is not there `util.find_moved` looks
from the file's folder: that relative path, the IFC's name beside it, then the IFC's last folders under each
folder above (a shared drive has another root on every computer). `util.file_name` reads a Windows path's name on
a Mac. **A texture's material** (`textures_view.pictures_here`): reused only while every picture it reads is a file on
this computer; else made again from this computer's copy of the texture. **A clearing's phase** (`clearingservice.in_phase`, part of `shown`): one whose phase is not the phase
shown or one that phase builds on (`phases.start_chain`) is not drawn in either app; its row stays and says so.
**`log.started`**: "Started: …" written to the rolling file (only the file) before a Refresh, each operation
(`regrade`) and each pass begins.

**0.105.38** (Fen 261223). **QGIS: a list that went with its form.** `dock.lists` is the panel's roll of
`RidgeList` widgets by key. One of them, a Forest species' mix, is made inside the plant library's settings form
(`show_plant_library`), which is thrown away and built again whenever another species is shown; the list went
with it and its entry stayed, so the next `_refresh_ui` called `refresh` on a deleted Qt object. The entry is
taken out when that form goes; `dock.live_lists()` gives the lists that are still widgets (and drops the rest
from the roll) and is what every loop over them uses; `RidgeList.refresh` on a deleted list does nothing.

**0.105.45** (Fen 261223, testing 0.105.44). **Where an object is, in Blender** (`view.world_of`,
`view.settle_switched_off`): Blender works out `matrix_world` only for what is shown; an object switched off in
the viewport (a cut's original, a row whose eye is off) has none after its .blend is opened again or after Undo.
What reads an edit reads `world_of` (the object's own place, turn and size, and its parent's); the world matrices
of everything switched off are put back when a .blend is opened, after Undo and Redo, before edits are read
(`EditsMixin._diff`) and before a cut is made. A cut copy keeps its own place, turn and size as it was put
(`section_solid.AT`, a `matrix_basis`), and is moved by hand only when those change (`_same_place`); what is found
while Blender draws is carried when it no longer does (`_carry_later`). **Esc**: `ridge.focus_clear` is in the
Window keymap (`KEYMAP_OF`, `SPACE_OF`) and tells every sidebar to draw (`ui.redraw_panels`); QGIS has one
application-wide Esc (`dock.all_key`, `_escape`, `_esc_update`), on while a section is alone or click for options
is on. **QGIS's draw order** (`layers.lines_on_top`): layers not Ridge's that lie under all of Ridge's in the panel
are last in the order. **A plan's cut** (`plans.cut_lines`, `_areas`): the closed lines a part is cut in become
areas by even-odd, each given as its outline and its holes; `styles.PLAN_FILL` fills between them. **Dimensions'
and leaders' lines** (`annotate.Placed.handle`, `annotate.reshaped`, `annotateservice.reshape`; Blender
`note_view.py`): the points an app gives a line to be moved by lie on what is drawn; `reshaped` says what each
moved point changes; Blender's line is a mesh of edges, its points as drawn kept on it (`DRAWN`), read back and
taken at Refresh (`take_edits`), drawn again when its edit is taken or cannot be (`AGAIN`). A leader's text begins
at `lx`, `ly` from its elbow. **Solar** (`clearing.secondary_limit`, `secondary_asks`, `secondary_stale`;
`solarclearing.secondary_limit_now`; `clearingservice._secondary_limit`): the Secondary's limit is worked out at
Refresh for what the clearing and the Secondary ask (`SecFor`) and kept (`SecLimit`). The steps of solar access
(`clearing.STEPS`, `step_limits`; `solarclearing._steps`) are one pass of the clearing's own choosing, stopped at
each share, kept in what it said (`Said["steps"]`); each is a limit of its own kind of line. The banana's shape
carries each triangle's share of the most energy (`SunPath.surface(weights)`, "energy"), drawn in four strengths
(`solar_view.ENERGY_ALPHA`).

**0.105.46** (Fen 261224). **The inside of a building under a plan's cut** (`plans._inside`): `plans.cut_lines`
gives, before what the level passes through, the kind "inside": for each building, what its parts at the cut and
below it (down to the plan's Seen below) cover seen from above (`fromscan.plan_shape`), joined with the areas the
segments of its cut close round (noded on a grid of 1e-4 so walls cut part by part meet at their corners, then
polygonized), inside the plan's outline; each area a LineString or its outline and holes, as the cut's own areas
are. QGIS draws it white with no line, the layer's first features, so under the cut (`styles.style_plan_cut`).
Display only; Blender does not use it.

**0.105.47** (Fen 261224). **A deletion by hand and the view drawn again** (Blender, `display._deleted_by_hand`,
`_keep_deleted`): a deletion by hand is known only by an object Ridge drew being gone (`edits._diff`,
`_grading_changes`, `deleted_view.deleted`), and `build_view` draws every element again. So `build_view` first
reads what is gone (only when it draws for the iteration and phase it last drew for, `session.view_of`), and
after drawing removes those objects again, and the cut's copies of them: the session's record of what it drew
still names them, so the deletion is counted and applied at Refresh as it would have been.

**0.105.48** (Fen 261224). **The draw order** (`draworder.py`) has a seventh kind, Point clouds, over Terrain
(QGIS: the layers whose role begins "survey:", `kind_of_role`; they were of no kind, over everything), and is a
standard list (`listkinds.DrawOrder`, key "draw_order": `moves`, not renamable, no + and no bin; a row up the
list is `draworder.move(+1)`), drawn by both apps as every list is. In QGIS **Follow the Layers panel**
(`layers.follows_layers_panel`, kept with the QGIS project) makes `lines_on_top` set no custom layer order at
all. **Clearing's Labels** (`clearing.labels_shown`, Ridge_Project.ClearingLabelsOff; `session.clearings`): off,
Blender's `solar_view.labels_to_draw` gives none and QGIS's banana layer is not labelled. **Diagnostics**:
`refresh._step` says each of Refresh's steps after the terrain before it starts and times it; `log.HANG_S` is
30 seconds.

**0.105.49** (Fen 261224). **Hidden areas of a point cloud** (`pointclouds.hidden_areas`, `hide_area`,
`show_last`, `show_all`, `hidden_key`): outlines kept on the cloud as Ridge_PointCloudView.Hidden (a
MultiPolygon's WKT, local), so one set for both apps and every iteration. Blender adds them to the shapes a cloud
leaves out (`display`: with `left_out_shapes`' buildings and plants, before the trees' points are split off) and
to the key its drawing is remembered by. QGIS draws the copy `layers._cleared` makes with PDAL: its name carries
the areas' hash, and `clearing.pdal_pipeline(hidden=)` overlays them as the dimension HiddenByHand and leaves
those points out. The options' buttons are `panel.CLOUD_HIDE_ACTIONS`; drawing is each app's own tool (Blender
`draw_tool` into "CLOUD_HIDE"; QGIS `rect_tool.PolygonTool`).

**0.105.50** (Fen 261224, Site E). **A clearing taken from faces and its building**: `clearing.on_building` is
what the clearing was told; where it is empty, `clearingservice.follow_buildings` (Refresh) asks
`clearing.building_under` for the building whose own points the faces' corners are (within `FACE_NEAR`, in the
iteration shown) and `adopt_building` keeps it with the building's points, so `solarclearing._buildings` leaves
it out of the shade and `follow_faces` follows it. **QGIS** asks `fromscan.footprint` with the iteration shown,
and lets go of the latitude and longitude it worked out wherever a file is loaded (`session.load_file`), working
them out for the project being saved when it has none (`_write_site_latlon`). **Labels' font**: QGIS
`styles.label_font` (called by `StyleBook.apply` and, for a layer whose style is current, `refresh`), Blender
`labels.label_font`.

**0.105.51** (Fen 261224). **Edits made by hand are kept** (`HostSession.keep_edits`, each app's own). An edit
by hand is known only by the app's objects or features differing from what Ridge drew; until 0.105.51 it was
applied at Refresh alone. In Blender `build_view` draws every element where the project has it, so it now calls
`keep_edits` first (`EditsMixin.keep_edits`: `apply_edits("wait")`, which leaves what was dragged out of the tree
and the lists' rows deleted in the view for Refresh), when it draws for the iteration and phase it last drew for,
the view was drawn whole, and nothing was applied since the last drawing (`applied_undrawn`: inside a Refresh
the objects do not yet stand for what was just applied). `HostSession.set_state`, `new_state` and `promote`
call `keep_edits` before the iteration shown changes, so the edit is in the iteration it was made in; QGIS's is
`RidgeSession.keep_edits` (`apply_edits` on its layers), called also by the panel before it switches iteration
or phase (`dock._keep_edits_before`).

**0.105.52** (Fen 261224). **A plant model's pictures on another computer** (`shared_paths`). 0.105.39 dealt
with what a .blend reads from under the project's folder. A model taken from another library reads its
pictures from that library's folder, which is under no project. `kept_with_models`, before the .blend is saved,
packs the pictures of Ridge's plant models (`model_share.is_model_mesh`) whose files are outside the project's
folder; `found_again` looks for what is still missing by its file's name under this computer's asset libraries
(`library_folders`, `find_by_name`: the first of that name, at most `LOOKED_AT_MOST` files looked at).
**Trees from Ridge Points are in the first phase** (`fromscan.bring_in_trees`: placed in `phases.base_of` the
first phase; ones in a later phase moved by `phases.assign` when brought in again and still standard). An
element carried from an earlier phase follows an iteration's own override of whether it is shown
(`states.visible`), and a plant of an earlier phase deleted in a later phase's Base gets the status Remove
(`edits.delete`, through `edits.CARRIED`: what a kind does instead is registered by its own module, `plants`,
a layer above).

**0.105.53** (Fen 261224). **Grading's two slowest steps** (measured on Site E's copy; the ground the same to
the last bit). `util.along(line_xy, xy)` is shapely's `line_locate_point` with the last few answers kept by the
line's and the points' own bytes: `sections.locate` and `Armature.heights_along` ask through it, so a base's
height, its cross-section and its sides' runs at the same points look along the line once. `TinSampler` keeps,
per triangle, its first corner, its two sides and their cross product as rows of numbers (`_tri_of`); a query
gathers those for its candidate pairs. **QGIS** `apply_edits` hands what it places a `_GroundWhenAsked`: the
phase is regraded the first time a height is asked of it, else by `core_refresh` (in the task, with progress).
**Edit** (`panel.EDIT_LISTS`, `HostSession.edit_target`): QGIS `RidgeList.edit_current` and Blender
`list_ops.editable_object` both ask it; QGIS's Tab is a window shortcut (`dock._tab_pressed`,
`_tab_is_for_editing`: the mouse over the map, no field with the keyboard; else the keyboard is moved to the next
widget in the focus chain: the key is never sent on, it would come back to the shortcut), and with no editable layer current edits the item of `panel_qt.LAST_EDITABLE`. **An
existing plant's size at the first phase** (`plantbrowser.set_size_now`): `plantlife.age_for_height` reads
`at`'s growth backwards (a bisection); the age is its own `PlantedAge`, a height past its species' its own
`MatureHeight`, its width its own `MatureSpread` scaled so that it is that wide now. **Sized by hand in
Blender**: `plant_looks.apply_life` writes the scale it gives a plant's object on the object (`DRAWN`); one
whose scale is off that by more than `BY_HAND`, of an existing plant, is not sized again (`resized_by_hand`),
is listed by `edits._diff` as "resized", and `_take_sizes` sets its height and width on the timeline's date
(`set_size_now(..., when)`: the age at the first phase is the age for that height less the years since). A
scanned tree's size goes the same way (`fromscan._sized`). **QGIS's Hardscape layer** is read as edits only
while an Area hardscape with its own outline is drawn (`hardscape.own_outline`; else `loaded` forgets it and
the layer is read-only, as before): `reconcile._apply_hardscape_edits`.

**0.105.54** (Fen 261224). **A section's drawing.** `SvgPage` has a `size` (page pixels, 96 to the inch;
`svgpage.PAPERS`, `paper_px`), which `svg()` and `pdf_of` take in place of the module's 17 x 11 in;
`sectionviews.page` lays out on the section's `paper`. `SectionService.section_pdf(guid, path=)` writes where
it is told (`drawing_path`: Ridge Files › Drawings when not), and `section_dxf` writes
`cadexport.section_items` (in `cadexport`, a layer above `sectionviews`): the cut's lines with x the station
and y the elevation times the exaggeration, through Ridge's own R12 writer. The apps only ask where: QGIS
`_Sections._ask_where`, Blender `ridge.section_export`.

**0.105.55** (Fen 261224). **When a built thing is there.** It is created in the phase it is assigned to
(`phases.phase_of`) and, new, demolished in `Ridge_Life.DemolishedIn` (`phases.set_demolished`, only a phase in
`can_demolish_in`: one that builds on the phase it was created in). `states.visible` returns False for a state
whose phase is that one or builds on it (`gone_in`), before anything else is asked. `edits.delete`,
`hardscape.remove` and `StructureService.remove_building` demolish instead of removing when the state is the
Base of such a phase (a building through its own `fromscan.set_demolished`, there since 0.105.30). The options
are `HostSession.life_fields` (keys `panel.NAME_KEY`, `PHASE_KEY`, `DEMOLISHED_KEY`), put first by `list_life`
for the lists in `LIFE_LISTS` and set by `set_list_life`; QGIS's `RidgeList` and Blender's `lists.options` and
`set_option` call those two, so a list's own options function knows nothing of them.
**A section's buildings** (`sectionviews._buildings`): every face of every part (`fromscan.shapes`) is
located along and beyond the line (`SectionLine.locate`); faces wholly on the viewer's side or past the depth
are left; the rest are unioned as (station, height) outlines; a face the line passes through gives the segment
where it does.

**0.105.56** (Fen 261224). **A point cloud's hidden areas as a list.** They are still one MultiPolygon on the
cloud (`Ridge_PointCloudView.Hidden`); a row is "<the cloud's id>:<its number>" (`PlantService.cloud_hidden_items`,
`_cloud_hidden`), and `pointclouds.remove_hidden` and `set_hidden` change one. The cloud's options name the
list (`sublist = "cloud_hidden"`); QGIS's provider is `_CloudHidden`, Blender's key `cloud_hidden`. QGIS draws
them in one editable layer (`load_cloud_hidden`) and applies its edits at Refresh
(`_apply_cloud_hidden_edits`: removals last, highest number first, since the numbers move). Blender makes an
outline object for a row when its Edit is pressed (`cloud_hide_view.outline_object`), and `take_edits`, called
with the other edits made by hand, takes a reshaped one and removes the area of one deleted; after a removal
every outline is taken away (`take_away`), since they are named by number.

**0.105.57** (Fen 261224). `sectionviews.page` draws a cut's buildings and plants from one list sorted by
`behind` (the nearest part's distance beyond the line), the farthest first, a building after a plant at one
distance: a painter's order, which is enough for a building to cover what is beyond it. QGIS's layers whose
role is in `layers.SHOWN_ONLY_EDITING` are unticked by their loader unless `isEditable()`, and ticked by
`show_for_editing` where Ridge starts editing a layer (`panel_qt.edit_feature`, `dock.toggle_editing`).

**0.105.44** (Fen 261223, three things asked for and not yet built). **Deleted by hand, three more kinds**
(`deleted_view.OWN`): a hardscape (an object a layer: gone when none is left), a point cloud (the project lets
go of it; its file stays) and a linked CAD drawing (its objects are in its own collection, `cad:<id>`: gone when
none is left; one layer or piece deleted alone is drawn again). `take` now notes what is drawn afresh instead of
forgetting it: after a Refresh that drew nothing again nothing was noted, and a deletion made straight after was
never seen. Dimensions, leaders and spot elevations are drawn over the view and have no object. **A context
layer's looks by class** (`layerstyles.class_parts`, `feature_look`, `set_feature_looks`, `drop_parts`;
`Ridge_Source.Look`): a layer had one look, its first symbol's. QGIS's `styles.feature_looks` reads, for a line
or outline layer, each legend entry's symbol as the lines it is drawn with, bottom first (`_line_parts`: a simple
line, a fill's stroke, marks or hashes along a line as dots at their spacing), and which entry each feature is
drawn with (`legendKeysForFeature`); `reconcile.store_layer_styles` keeps the parts as the styles
"<layer>#<class>~<part>", each feature's class with it, and takes out parts no class has any more. A single
symbol of one plain line has no classes: as before. Blender's `display._context_objects` groups a layer's
features by class and draws an object a part; a wider line under a narrower one (a road's casing under its
fill) as the two bands that show either side of it (`_bands`: lines drawn one on another come out in an order
that changes with the view); a look set for the layer in Blender is still the layer's own. **Protected trees** (`clearing.protected`,
`protected_plants`): a plant's Never cut (0.105.17) is asked in `clearing.removals` and its batch form, where
every clearing's removals are worked out, so no clearing of either kind removes it, whatever a list of cuts
says; an Area clearing's lines and rows say Protected; a solar clearing's result carries what keeping its
protected trees costs (`Result.protected`: the gain were they cut with the rest, in hours a day or a share of
the energy). Marked in both apps: a ring on the ground in Blender (`solar_view.build_protected`, the lines' kind
"protected_tree"), a gold disc in QGIS (`layers._load_protected`, the layer "Protected trees").

**0.105.43** (Fen 261223). **A solar clearing measured by the sun's energy** (`sunenergy.py`;
`Ridge_Clearing.Measure`, `AccessTarget`, `AccessSurface`, `Weather`). Hours of sun counts every half hour of
direct sun the same; a panel takes energy, and an hour near noon gives far more of it. Measure is a pulldown
before the clearing's months: **Hours of sun**, the default, asks and does exactly what it did (its settings
hold none of the new ones, so nothing is worked out again); **Solar access** is the trade's measure: the energy
that reaches the clearing as a share of what would with no shade. `solarclearing._work_out` then looks at every
hour the sun is up (`clearing.solar_asked`), gives each look a weight (`sunenergy.energy`: the beam, W/m2, times
the cosine it strikes the surface at) and a point's value is the weighted share that gets through the trees. The
**beam** is a clear sky's (`clear_beam`: Kasten and Young's air mass, Meinel's 0.7 ^ AM ^ 0.678) or the site's
weather: a table of its mean beam by month and hour of solar time (`Weather`), fetched once by a button
(`clearingservice.fetch_weather`) and kept in the cache folder, never the IFC: NASA POWER's last three full years
(`nasa_urls`, `nasa_table`; no key) or NREL's typical year through PVWatts (`nrel_url`, `nrel_table`; the
person's key, kept in their own settings file and sent in the request's header). Each asks only for the site's
latitude and longitude rounded to a hundredth of a degree. With none fetched on a computer it is worked out with
a clear sky and says so. The **surface** is the clearing's own plane (`SunPath.plane`: a roof's faces, the
ground's slope), level ground, or one that faces the sun (`normal_of`). **Which trees**: the one that takes the
most energy first, until the clearing as a whole has the share wanted (hours of sun cuts every tree in the sun's
path, as before); each tree's row says what it costs in percent; the lines say the share now and with the trees
cut, by month, what it was reckoned with, and the same as peak sun hours a day. Only the beam is counted (the
sky's diffuse light is much the same with a tree or without): said in the panel. The hours-of-sun map stays in
hours.

**0.105.42** (Fen 261223). **A light building is one shell** (`fromscan.build_light`, `LIGHT_SHELL`,
`_wall_face`, `_roof_face`): one element, an open IfcPolygonalFaceSet of each wall's outside face and each roof
face's top surface, with no thickness and one color (kind "shell" in `shapes`). It was two elements, the walls
as closed prisms and the roof as slabs. A wall's outline stops at the roof's underside, so the shell raises its
top by the roof's thickness and wall and roof meet in one edge. What it was made from is kept as before
(`Ridge_Building.Light`), so Make IFC builds it whole. A building already in a project becomes a shell when it is
brought in again unchanged. **Standard assemblies** (`assemblies.STARTER`, `ensure_standard`,
`Ridge_Project.StandardAssemblies`): thirty-odd build-ups for paving, walls and planting, of materials Ridge
knows (`hardscape.MATERIALS`, each with its row in `carbon.SOURCE_ROW` or None), added to a project that has not
been given them at the start of a Refresh (`HostSession.core_refresh`), once: the project remembers, so one
deleted stays deleted, and one it already has by name is left as it is. No office folder is needed. **A raster
from its own file** (`ctxrasters.add_file`, `picture_frame`, `_tiff_tags`): a GeoTIFF's pixel scale and tie point
(or its matrix), its size and its EPSG are read from its tags with Python's `struct` alone, classic TIFF and
BigTIFF, or a world file beside a TIFF, PNG or JPEG; so Blender, which has no GDAL, can add one
(`ridge.raster_add`). It must be in the project's coordinate system and square to the map: otherwise it is
refused in words that say to add it in QGIS. The file is named by its path from the project (`util.portable_rel`)
and never copied. **Opacity** (`set_opacity`; the row's "opacity"): the material's alpha is the picture's own
times it (`raster_view._material`, a Math node), changed without the mesh being made again.

**0.105.41** (Fen 261223). **An Area builds its cross-section's pieces.** Until now an Area took its
cross-section's cut and fill slopes and nothing else; a retaining wall, a curb, a shoulder or a swale in it was
built along an Alignment only. `grading.Design._edge_pieces` gives an Area what an Alignment has: its base edge
(the outline grown by its bench) is taken as a line that closes on itself, `ring`, counter-clockwise so that the
outside is its right, started in the middle of its longest side so that its two ends meet in a straight line;
the cross-section's points beyond its base edge are that line's right side, `edge`, a `sections.Sections` with
one entry. From there the Alignment's own code does the work: `sections.region` grows the base by the pieces
(`region`; `core` is the Area itself), `sections.locate` and `Sections.cross` give a point in the band its
height above the edge (`Design.base_z`: the Area's own height at the nearest place on its edge, plus the
pieces'), a wall in Cut and fill steps down only where the ground beyond is lower (`_wall_signer`, as 0.45),
`sections.lines` sets out each piece's line (`section_lines`, with the Area's own edge), and the tile's mesh
takes them as break lines (`rails.exact_tile`, which read them for an Alignment alone). The side slopes start at
the grown base's edge, unchanged. `retaining.walls` builds the wall's solid from the same ring (its side is
`retaining.AREA_SIDE`, "edge"), `rows` lists it in Hardscape, `all_walls` draws it. A paving that follows an Area
takes `core`: it stops at the wall. The 0.105.39 note that an Area does not build its pieces is replaced by one
saying what it builds (`area_pieces_built`).

**0.105.40** (Fen 261223). **Iterations.** Design states are called iterations in every text the person reads
(the panel's labels and hover texts, messages, the Manual made from them, the emergency export's README) and in
the documents' present tense; the code and the IFC keep "state" (§6). **One section alone.** What the search, the
pop-up menu and a click for options go to is shown alone in the panel, in both apps: Blender `ui.show_alone`
(0.105.30) now also from `hud_view.show` (`_alone`; a vertex's height keeps its small popup), and Esc is bound to
`ridge.focus_clear` in "3D View Generic" (so over the panel too), whose `poll` is true only while a section is
shown alone; QGIS `dock.show_alone`, `show_alone_for` (the clicked thing picked in its list), `show_all_sections`,
an All sections button, a click on any tab, and Esc as a shortcut enabled only meanwhile. Which section holds a
clicked thing is said once (`hud.SECTION_OF`). **A solar clearing's sun** is asked for one way or the other
(`clearing.SUN_BY`, `Ridge_Clearing.SunBy`): so many hours a day round solar noon, or from an hour to an hour; the
working-out reads it through `clearing.solar_asked`, which takes out the way not chosen (by hours: the whole day
open; by a window: the hours wanted are its length, `hours_wanted`). A file from before, which read both at once,
is read as the one that was deciding it (`_sun_by`). **The Secondary sun** (`secondary_settings`, the `Sec*`
settings, `ShowSecondary`): its own months and hours, never read by what is cleared or by the banana;
`SunPath(..., secondary=True)`, `banana(..., secondary=True)` and `banana_plan(..., secondary=True)` give its
lines, drawn in Blender as an object of the lines' kind "solar_secondary" (`solar_view._build_secondary`) and in
QGIS in the banana's layer (kinds `second_*`, `solarclearing.SECOND_COLOUR`). **UTF-8.** Every text read and
write in the three packages says its encoding (`core/tests/test_10540.py` holds it): the core suite's first run
on Windows read the report's "320–321" as other letters. **QGIS 4** (`panel_qt.add_to_box`): a widget added to a
closed section is hidden with QGIS's own mark instead of opening and closing the box round it, which showed it
again a moment later. Blender forgets the last project's way of cutting a section when it is closed.

**0.105.39** (Fen 261223, a round of feedback from two computers). **The project a .blend remembers is
Ridge's.** `_auto_attach` no longer follows the file Bonsai has loaded when the scene names another
(`scene["ridge_path"]`): a .blend made from a template kept Bonsai's link to the template's project, and Ridge
opened that one. `session.bonsai_other_file` says so in General, and `bonsai_let_go` empties Bonsai's store
(`IfcStore.purge`, `BIMProperties.ifc_file`, its `IfcProject/` collections). **A .blend's files on another
computer** (`shared_paths.py`): pictures and linked libraries whose path is not found are looked for under the
project's folder (`util.find_moved`, which no longer gives up above the first folder) when a project is opened,
and written by their path from the .blend at saving. **A building's outline** (`fromscan.plan_shape`,
`_parts_outline`, `linked.footprint`): the union of its parts' own shapes seen from above, a MultiPolygon where
parts stand apart; it was a hull, which joined two decks and hid the contours between them. **What a plan cuts**
is filled in QGIS (`styles.style_plan_cut` 2, a geometry generator). **Under a section's exact cut**
(`section_solid.stand_ins`, `carry_moves`; `scan_view.carry_unseen`): a building is selected by the copies that
stand for its parts, and a move of them is carried to the originals. **A copy of a part** made by hand
(`scan_view.is_copy`, `take_copies`) carries its original's id: it is told apart by `DRAWN_AS`, never taken for
the part, and becomes a part of its own at Refresh. **What stands for a list's item, deleted by hand**
(`deleted_view.py`): Ridge notes what it drew after each action (`undo.done`, `stage.update`,
`display.build_view`); a section's line, a plan, a pond, a work area, a clearing or a scanned building that is
no longer there is a pending edit ("deleted in the view") and is removed through `session.kept_remove` at Refresh.
In QGIS a feature deleted from a layer has always removed its element, and a whole Ridge layer removed from the
Layers panel is put back. **Lists and the top bar.** A + beside the Phase and the Iteration pulldowns
(`ridge.new_phase`, `ridge.new_state`; QGIS two tool buttons); a new iteration is based on the Base of the phase
unless another is chosen. Import › Ridge Points has Bring in all. Blender's Assembly pulldown is a button that
opens `popup_menu` (`ridge.pick_choice`: `operator_menu_enum` asked for its items before the button's key was
set). A click tool ends on a click in a panel (`lists.click_in_view`). Context's QGIS settings are inside its
caret (`CARET_HOLDS_OPTIONS`), Rasters a caret of its own. QGIS finds its root group by the project's file name
and merges two into one (`layers._root_group`, `_merge_group`). **Faster.** `grading.Design._other_legs`
measured how far along the edge every place was against the whole edge; it is now the piece's start plus the
place along the piece, and pieces all within the point's own stretch are left out first: Site E's Road
25.4 s to 17.8 s, the ground identical at all 249,007 points. **Diagnostics** (`log.py`): kept three days;
`log.did` writes each thing done (`HostSession.step`, Blender's finished operators, QGIS's buttons);
`log.hang_watch` round Refresh and Save has Python's `faulthandler` write where every thread is after two
minutes, and each two after, from a thread of its own; Blender's operators (`undo._wrapped`) and panels
(`ui._timed_draw`) write an error nothing handled before Blender has it; what waits is written before a
Refresh applies it. Blender's Save shows Refresh's progress (`session.save(progress=)`). **Ridge Points'
traced trunks** are not brought in or drawn unless `Ridge_FromScanSettings.TreesTrunks` says so
(`fromscan.trunks_shown`). **A QGIS line's width** in points, pixels or inches is stored in millimetres
(`styles._in_mm`). An Area whose cross-section has pieces says they are not built
(`grading.area_pieces_unused`). GitHub's check also runs the core suite on Windows and a Mac
(`core-other-systems`, reported, not yet required).

**0.105.28** (Fen 261222). **QGIS Rasters** (`ctxrasters.py`; Ridge_Project.ContextRasters; Context › QGIS
Rasters): a raster layer of the QGIS project is never read by Ridge. QGIS renders it as it is styled there, over
the part of the site it covers, to a picture in Ridge Files › Rasters (`dock._render_raster`), and the project
keeps a line about it (its name, the picture's file, its rectangle in local coordinates). Blender drapes the
picture on the ground (`raster_view.build`: `ctxrasters.drape`'s grid, a tenth of a foot above the terrain, made
again only when the picture, its rectangle or the ground under it changed). The same in every design state, as
the rest of Context. **Over hardscape** (experimental; `clearing.follows`, `followed_outline`,
`clearingservice.add_over_hardscape`, `follow_hardscape`): a clearing whose outline is a hardscape's, a buffer
wider, written again at Refresh when it differs; one clearing a hardscape, so each is a row with its switch and,
made Solar, its own sun. **A hold knows its model** (`clearing._held_rows`): what the clearings clear was held
under the model's id alone, and a project let go without a Refresh left a hold a later project could read.

**0.105.27** (Fen 261222). **The rest of the design-state audit.** A setting that differs in an iteration is kept
one of two ways. A single value is said by the state (`states.value`, `set_value`: the nearest state of the chain
that says it, else the element's own): an object's Follow ground. An element whose change is more than a value
becomes a copy that exists only in that iteration, the original hidden there: a plant (`plants.own`: its own size
and dates, its species, Never cut), as a Planting Area already was (`plantareas.edit`, which now takes the area's
land cover with it, `CARRIED`). What stays the element's own in every state, and why, is said in
`panel.STATE_SCOPE`: an object's Kind (its IFC class) and a linked building's place (a linked file).
**A scanned tree's own crown** (`fromscan.keep_crowns`, `crown_points`, `crown_of`; Ridge_FromScan.Crown): the
points of each tree in the project's point clouds (TreeID = the plant's id in Ridge Points) that span it, the
furthest in each of 62 directions, kept on the plant relative to where it stands and the ground there, at bring-in
and once a session before the first solar clearing is worked out. A solar clearing fills the cubes inside their
hull (`solarclearing._fill_tree`, `_fill_hull`), where it filled an ellipsoid. **A species' Office symbol**
(`panel.office_symbol_field`) is a pulldown of the office's plan symbols, offered when the database is there.

**0.105.26** (Fen 261222). **The draw order** (`draworder.py`; Ridge_Project.DrawOrder; General › Interface › Draw
order in both apps): the major kinds of things from the bottom up (terrain, hardscape, contours, planting, objects,
structures by default). QGIS orders its layers by it (`layers.lines_on_top`); Blender, where depth already decides
what is in front, uses it for lines that lie on the ground: a contour is left out inside the outline of a building
that is over it (`display._contours_hidden_under`). **The office's plan symbols** (`plansymbols.py`): a QGIS style
database in the office library's folder (never in the repository); a species is drawn in QGIS with its own choice
(`Ridge_PlantType.OfficeSymbol`) or its kind's default, by a categorized renderer on the Plants layer's
`office_symbol` field, every part of the symbol sized in map units from the plant's `canopy`
(`styles.office_plant_symbols`); Ridge's own outline is not drawn for those plants. **Canopy outline** (QGIS,
`plantservice.canopy_outline_on`, a view setting): the trees' crowns unioned into one feature of a display-only
layer (`plant_canopy`), their own outlines and symbols left out. **A new project's DEM** is copied beside it before
its first save (`intake/newproject.py`, `sources.keep_dem`).

**0.105.25** (Fen 261222). **Replace DEM** (`zones.compare_dem`, `replace_dem`, `HostSession.replace_dem`): another
survey of the same ground is compared with the stored ground (no need of the old DEM), must cover it, then the
reference is pointed at it, `rezone` rebuilds the starting terrain (the old set aside and put back on any failure)
and every phase is regraded. **Point clouds that are switched off are not read** by a solar clearing
(`pointclouds.set_off`, `in_use`; `HostSession.clouds_off`, each app adding Point Clouds' own switch): not for its
shade (`solarclearing._clouds`), not for its limit in them (`clearingservice._cloud_limit`, kept with what it was
worked out for, `CloudFor`, and caught up at the first Refresh with a cloud on), not for what a held clearing hides
of them (`clearing._Held`). **Blender's panels are registered under names that carry the sections' order**
(`ui.panel_id`, `ORDER_TAG`): Blender keeps a panel's place in the .blend by its name, so a changed order is new
panels, laid out afresh. **A pick in the view picks its row and shows its tab** (`lists._follow_other`,
`_show_section`); a single plant's row selects that plant. The trees' limit of clearing is the clearing and each
cut tree's crown joined only where they are near (`clearing.limit`: a MultiPolygon where trees stand apart). A
species' row builds its planted fields once for plants that are alike (`plantservice.plant_options`). A paving
whose Alignment is not in the state says so (`hardscape.lost`).

**0.105.24** (Fen 261222): **what follows the design state.** Lib is the same in every state; what describes the
site and the tools for looking at it are the project's; everything else is the design, and a change in an iteration
is made there only. It is declared once, a line a section (`panel.STATE_SCOPE`), printed in the Manual and held by
a test. Made so in this build: a building's existence (`structures.in_state`, `remove_in_state`: Ridge_Building
OnlyIn, RemovedIn), a whole building's move (`structures.move(sid=)`: its parts reshaped in that state), its
footprint (`fromscan.footprint(sid=)`), the readers of buildings and their parts (plans, snow, wind, the DXF, the
solar shade, habitat, soil carbon), the trees solar clearings and snow read (`solarclearing._plants(sid=)`), and
ponds (`water.ponds(sid)`: a record's own values by state, `only`, `gone`; a name is one name). A phase left alone
for want of the DEM is noted as dealt with (`regrade.regrade`), so it is not out of date for ever. The DEM is kept
with the project at a Save (`sources.keep_dem`: Ridge Files › Sources). A newer Ridge in RDG's plugin repository is
said at the top of the panel (`updates.py`: the public listing, once a day, in the background; each app's own
updater does the installing).

**0.105.23** (Fen 261222). The banana's shape is the convex hull of two sets of points (`SunPath.surface`, Ridge's
own `_hull`: no scipy in what Blender loads): the dome (`SunPath.dome`: each of the sun's directions, the reach out
from the clearing's middle, `centre`) and the corners of the clearing's outline on its plane; its floor left open. A
hull cannot fold or stand fins, whatever the outline; it is a picture of the path, and what is cut is still every ray
from the outline itself (`holds`, `catches`). The ground under the path (`footprint`) is worked out from the outline's
corners, a hull a cell of the directions, not by joining outlines; the sun's bands for the point cloud are remembered
by what they are made from (`clearing.asks`, the terraces' heights). All clearing is switched per design state
(`clearing.all_on`, `clears`: Ridge_Project.ClearingsOff), the Clearing section's own checkbox in both apps. The
hours-of-sun map's squares have their corners on the ground (`solar_view._on_ground`); its settings, legend and
numbers are one group (`panel.SUN_MAP_GROUP`, `sun_map_notes`). A checkbox labelled "Row: Box" shares its row with
others (`panel.box_text`). A source file that can't be used says which of two things it is (`sources.trouble`:
missing, or there with other content) and one there can be taken (`accept_changed`, a DEM's grid compared where it
can be read). A species' Name and Type are drawn apart from Plant Visualization (`panel.SPECIES_TOP`, `only_keys`,
`without_keys`); a botanical name Ridge itself put there is none (`plantlibrary.PLACEHOLDER_NAMES`); the species the
scan's trees come in as is a setting kept by its id (`fromscan.tree_species`). A context layer is always shown above
(`beneath.above`) or resampled at its own length (`beneath.resample`), and a line drawn wide is set on the highest
ground across its width (`linework.drape(half=)`). A part of a building made here is drawn with its origin under it and read back by its shape
(`scan_view.reshaped`, `structures.reshape_in_state`: in an iteration a copy there only, the one it came from hidden
there; `fromscan.shapes(sid=)`). Where Ridge opens on its own a file Bonsai has loaded, Bonsai's
drawing of it is left out of the view (`ridge_blender.bonsai_copy_aside`).

**0.105.22** (Fen 261222): a solar clearing's place (`clearing.placed`: "ground", "float", "faces"; `plane_of`,
`on_building`; `set_from_faces` from the faces Blender gives, `RidgeBlenderSession.selected_faces`). Off the ground,
`SunPath` takes its plane rather than fitting one to the ground, the work-out's points lie on it, the cubes reach above
it, the point cloud's terraces follow it, its building is left out of the shade (`_buildings(skip=)`) and a tree
under it is not in its way for standing there. Planting's Opacity: display only (Blender `plant_opacity.py`: one
shared node group in each plant material, the viewport colors; QGIS: the plant layers' opacity, `set_plant_opacity`).

**0.105.21** (Fen 261222, Site E): the banana's sides and rims go round the clearing's hull corner by corner as the
outward direction turns (`surface`: `turning`, `link`; runs joined by `zipper`), never straight across it; at a corner
of the sun's path its far end keeps a flat face. A change to a solar clearing draws its outline and banana at once and
works nothing out (`ClearingService._preview`); its trees at Refresh (`work_out_stale`). Each limit has its own switch
(`clearing.limits_shown`: `ShowTreeLimit`, `ShowCloudLimit`).

**0.105.20** (Fen 261222, Site E: "the mesh for the banana could be cleaned up ... cleanly fit between the wireframe of
the actual data"; "Could we have the linework and the mesh be the same"): the banana is **worked out, not sampled**.
The path is every ray from the clearing within the reach (the outline on its plane, swept along the sun's directions),
so its outside is made of three parts (`SunPath.surface`): the **far face**, over each of the sun's directions the
outline's hull corner farthest along it plus the reach (`far`, `support`), a grid of the months and the hours; the
**sides**, along the edge of the directions (`_border`, each with its outward direction across the sky), the rays from
the hull corner farthest out to that side, from the ground to the far face; and the **rims** between, on the far
outline. Open only on the clearing's ground. The arcs, hour lines and the few lines that go up (the far face's
corners and each end month's noon, up a side and along its rim) are points of that shape (`banana`), so the lines
and the mesh are one. Each triangle has its month (`month_of_row`), colored from the clearing's summer to its winter
color by how near its day's sun is to each solstice (`season`, `month_colour`; `clearing.banana_style`: summer,
winter, label size, display only and not in `asks`). Blender draws a material a month (`solar_view._colour_by_month`)
and lets sections, plans and work areas cut the shape as an open surface (`section_view.CUT_KINDS`, no outline:
`section_solid.UNOUTLINED`); QGIS draws each month's line in its color and its labels at the clearing's Label size.
The outline is taken by its convex hull for the drawing only: what is cut is still every ray from the outline itself
(`holds`, `catches`). The reach not set is 750 ft (`REACH_DEFAULT_FT`; `RULE` 3).

**0.105.19** (Fen 261222: "trees that land in it should be cut"): **one path of the sun**, `solarclearing.SunPath`: every
point from which a ray of the hours wanted comes down inside the outline, as far as `reach` along the ray (`Reach`, or
`reach_of`), the clearing's ground one plane fitted to it. The banana draws it (`surface`; 0.105.20: worked out, above;
until then over each point of its footprint, from the lowest to the highest a ray passes); a tree is cut when its crown is in it (`catches`: exact for
each direction, the crown's shadow along it on the plane against the outline; points spread over a crown miss the
thin sheet a low sun makes along a slope); a point cloud is cleared along the same directions and as far
(`sun_bands`). The cubes (`_Grid`) are only for the hours of sun. A tree off the property is cut unless `KeepOff`.
What a clearing asks (`clearing.asks`) has `RULE` in it: raise it when the way trees are chosen changes, or a file
worked out before keeps its old trees.

**0.105.18** (Fen 261222: "Any tree where the top interferes with the sun should be cut"): a solar clearing cuts
every tree a ray of the hours wanted (`wanted_sun`) passes through on its way to any point of it (`_work_out`: the
rays marked `asked`), not the fewest that bring the hours; and out of a point cloud it takes the whole of each tree
whose top stands in the sun's path (`whole_trees`, kept as `CloudTrees`, one more band of `clearing._bands` at
every height, so `point_mask` and QGIS's PDAL copy take it alike).

**0.105.17** (Fen 261222):
- **By design state.** The clearings read are those visible in the state shown (`clearing.use_state`, told by the
  session whenever its project or state changes; `states.visible`), in that state's order, and only those switched
  on clear (`Enabled`, `Order`: property-set values in a Base, overrides in an iteration, as an operation's are).
  One added in an iteration exists only there (`states.mark_added_in_state`); a change there is made to a copy of
  its own (`clearing.own`: copy-on-write, the original hidden in that state; `ClearingService.now` tells the apps
  where its row went). A row's eye (`ClearingService.shown`) hides what is drawn for it, never what it clears.
- **In order.** A solar clearing is worked out with its own cuts and those of the clearings after it left standing
  (`clearing.without(el, project)`), and keeps a hash of what those above it cut (`WorkedAbove`, `clearing.above`):
  Refresh works it out again when that differs (`stale_in`), top to bottom.
- **The hours of sun** over a solar clearing, three ways. Quick (`solarclearing.sun_map`): from the rays the last
  work-out kept in memory (`_MAPS`), per month, before and after the cut; nothing followed again. The whole site
  (`site_sun_map`): its own rays over the property (else the project area), at most `SITE_SAMPLES` points, the
  cubes made larger to stay under `SITE_CUBES`, kept until its key changes (`_SITE`). Exact (Blender,
  `solar_view.exact_hours`): `Scene.ray_cast` from each point along `sun_rays`, Ridge's own flat drawings put out
  of the way meanwhile; the view as it is, so no before and after. None is stored: only the settings (`SunMap`,
  `SunMapCut`, `SunMapOver`, `SunMapHow`).
- Buildings fill `grid.solid` and end a ray as the ground does (`_buildings`); a plant marked `NeverCut` is never
  chosen; `ShowCrowns` draws each crown as the work-out took it (`crown_lines`).

**Paving held by a retaining wall** (`pavinghold.py`, 0.105.16; Fen 261222: "the idea was to just have a retaining
wall hold it up at its base rails ... not be stepped, follow contours"): `HoldsGround` is a choice
(`hardscape.HOLD_MODES`): "wall" (the default), "holds" (0.89.0's step), "bends" (True and False from before read as
the last two, however the file gives them back). Held, the runs of its edge that stand 0.25 ft or more from the
ground beside them are kept with its note (`Collision.steps`), and `pavinghold.walls` makes a `retaining.Wall` of
each (in the step itself, 0.5 ft thick, its top the higher side all along, its bottom 1 ft below the lower),
gathered by `retaining.all_walls`. Where two pavings overlap, the one whose operation is later in the list has the
ground; the earlier holds the rest and meets it at its edge, and no wall crosses it. Each is a row of the Hardscape
list (0.105.17: `retaining.Row.paving`; nothing of its own to set, `panel._paving_wall_options`).

### 5.11f Water, snow and textures (0.95.0)

- **Water** (`water.py`, `swmm.py`; Geo › Water, the standard list of ponds): worked out when asked, never stored.
  The finished ground of the state shown on 2 ft cells over the project area (coarser past 1.5 million cells, said);
  priority-flood (Barnes, Lehman & Mulla 2014) gives each cell's lowest way out; a pond's basin is the low spot its
  lowest point is in, its spill point the lowest cell of the basin's rim, its storage table each level's area and
  volume (a cell counts from the level it is reached at from the lowest point). The design storm (the Wetness Index's
  setting) runs off every cell draining into the basin by TR-55's curve numbers; what rises above the outlet's
  invert leaves by it, above the spill elevation over the bank; from the spill point the water follows the steepest
  way down (D8 on the filled ground) into the next pond (its inflow) or low spot (filled, spilling on), upstream ponds
  first. `swmm.inp` writes the same as an EPA SWMM model (a subcatchment, a storage node, the outlet and a bank weir
  per pond; NRCS Type II or III over 24 hours) and `swmm.run` runs it with pyswmm, reading each pond's peak.
- **Snow** (`snow.py`; Bio › Seasons): the depth on open level ground on the season's day (Daymet's median SWE per
  day, at a settled density of 0.25, or a typed rise and fall), times the sun's share of the day on each cell (a
  slope facing the sun holds less; 38° to 50° sheds it), the canopy (evergreen ×0.5, bare ×0.85), and Winstral's
  shelter index upwind within 300 ft (terrain, evergreen crowns and buildings). Every hardscape's cells are cleared;
  its volume is a bank on the soft ground beside it (triangular, sides 1.5:1, up to the pile height; flat-topped and
  wider past it), or spread over the pile areas drawn. Worked out on 3 ft cells, kept per state and day.
- **Textures** (`textures.py`; Lib › Textures): Poly Haven's CC0 textures (ambientCG's by id the same way),
  downloaded on first use into the office library's Textures folder (`folder`), each with its maps and real size.
  Where they are used is kept with the project (`Ridge_Textures`): the terrain's (one, or by the season: four looks
  on four dates, blended over two weeks, `season_weights`), each hardscape's and each planting area's. Blender lays
  them on in world coordinates at their real size (`textures_view`): no UVs, tiles and paving line up.
- **0.96.0.** A pond's low spot is the deepest one inside its outline. **The whole site** (`water.whole_site`): every
  low spot of the priority-flood (at least 50 sq ft and 0.1 ft deep) gets the storm's runoff of its own catchment
  (TR-55 per cell); taken from the highest spill down, a full one passes what it can't hold along its spill path to
  the next low spot or off the site. **Terrain › Texture** is None, Material or By the season (`textures.terrain_mode`);
  each look is a reference: Ridge's key, or `material:<name>` (the .blend's own, used as it is, the terrain given a
  "Ridge metres" UV map, `textures_view.ensure_uv`). By the season blends only Ridge's looks; an own one switches on
  its day. Ridge's materials break up their repeats (`_maps_nodes(vary=True)`: two offset layers of Voronoi patches,
  each patch's texture shifted and turned at random, each map read once per layer, the layers weighed by the distance
  to each one's patch edges); the season's material holds only the day's looks (two at most). **The section** cuts snow, water and textured ground too; Show the rest (`ghost`,
  `ghost_opacity`) draws what lies beyond faintly (`section_solid._ghost_planes`).
- **0.97.0.** Geo › Water's **Water from** (`water.show`): the whole site or the drawn ponds, one drawn at a time,
  each pond with an eye. What is drawn (`water.drawing`): a pond's water clipped where its level meets the ground on
  the grid's cell triangles (`shore`); each flow as water in its channel (`channel`): at each step the ground's
  cross-section filled to Manning's depth for the flow's peak (`peak_cfs`: NRCS triangular hydrograph, Kirpich Tc),
  bank to bank (30 ft each side at most; with no banks, a stream's width for the flow, Leopold & Maddock's ≈ 2.5 √Q
  ft, its edges down to the ground). **Snow on roofs and trees** (`snow_view.cover`): every plant's and
  building's material mixes toward the snow's white by a shared node group (its upward normal times the day's
  amount). Anything drawn again on its own is cut again, from scratch (`stage.redrawn` forgets the cut's last key: a new
  drawing can match the old one's name, size and even its freed mesh's address).
- **0.98.0.** Snow and water are closed solids (`water.slab`), capped by every cut in their own material; the cut
  caps each plane from all its open edges once every plane has cut, joining the ends along the corner of two planes
  (a solid crossing the line and its end). The snow (`snow.solid`) is triangulated over its cells less the
  hardscape's own outline, its depth falling to zero at the paving (1.5:1). Roofs carry a layer (`snow_view.roofs`);
  the cover reaches any material's color (Principled, Diffuse or Translucent, in a node group too). A section's rest
  is drawn only beyond its line (`_ghost_blocks`: the far side, `ghost_depth` deep, between its ends). Refresh works
  out the water when due (`HostSession._water_due`).

- **0.99.0.** Snow on plants: a model variant shown from `PlantsFrom` inches (`snow.on_plants`): the species' With
  snow model (Botaniq's winter one, found by `plantsnow.winter_partner` when its summer one is set), else its model
  with Ridge's drifts (`plantsnow.lumps`, made once a model, `plant_models.lumped`). Textures box-mapped
  (`textures_view.TEX_V`). The snow's region takes in the paving's and buildings' cells, then their outlines are cut
  out (`snow.solid`); buildings' footprints get none (`Snow.roofed`). Roofs: `roofsnow.layer`. A pond filled over
  its bank pours on (`water.work_out`, `_follow` with the volume). A pond's outline: `pond_view`. Scanned trees in
  one batch (`plants.place_plants`). A compound CRS's map projection is the cloud's (`pointclouds._horizontal_part`);
  a conversion short of points is refused (`cloudcrs._holds`); many trees left out as ranges (`fromscan.tree_filter`).
- **0.100.0.** Ridge Points: buildings light by default (`fromscan.build_light`: an IfcBuilding with two
  IfcBuildingElementProxy, walls and roof, each one IfcPolygonalFaceSet; what it was made from kept in
  `Ridge_Building.Light` for `make_ifc`); `fromscan.area` limits what comes in (the project area by default); the
  Categories file first (`fromscan.WHERE`); `export_area` writes the Boundary GeoPackage with SQLite alone. Crop project
  (`crop.crop`): a copy of the model cropped and saved as a new file (`sources.save_as`), the open one untouched; tiles
  removed whole, coarse TINs trimmed in place, clouds cropped by PDAL and registered again. Forest: `plants.FOREST`,
  `plant_type` says Tree, `forest_pick` by the plant's id (Blender's `plant_looks._facts`). `states.placement_xyz`
  reads a position straight from the placements when they aren't turned. Plants' snow by part
  (`plantsnow.on_model`: lumps on leaves, `coat` on wood).
- **0.101.0.** The water as one surface: `water.level_field` (a level a grid cell: ponds and low spots flat, each flow's
  stations' Manning levels, a cell wet when lower than the nearest station's level and joined to its way), then
  `water.surface` (the grid's triangles at their levels, cut where the level meets the ground); `drawing` gives the one
  body (`"water"`) and each pond's and channel's part of it (their outlines for QGIS).
- **0.102.0.** A flow's level read along its way (`shapely.line_locate_point`), tapered past its width (`TAPER`), its
  path never dry (`PATH_DEPTH_FT`); `level_field(reach=True)` gives the level a dry cell beside the water would have,
  which `surface` cuts the edge with. Plants' snow by exposure from above (`plantsnow.exposure`, `snow_cover`: the
  leaves' whiteness as the face attribute `ridge_snow`, their materials' winter copies mixing towards white by it;
  the coat on exposed wood); `plant_looks.snow_picture` for Simple and Billboard. Ridge Points: `fromscan.remove_all`,
  `what_came_in`, `remove_products` (many at once); its buildings one object each (`scan_view._draw_joined`). The list
  standard: §9.4.
### 5.11g Wind (0.103.0)

Geo › Wind, the standard list of studies (`listkinds.WindStudies`). Plan and Fen's answers:
`docs/briefs/2026-12-20-claude-wind-plan.md`.

- **The record** (`wind.py`): NOAA's station list (isd-history, kept a month) and hourly records (Global Hourly, read
  from NOAA's Open Data copy, where NOAA's own address now sends them; each year kept). The stations nearest the site
  covering the years asked; the one picked is the most complete of those about as near as the nearest. Wind speed,
  direction, gusts and temperature an hour; calms below 0.5 m/s. Everything read is in the cache folder; the station,
  its years, the site's roughness and the studies are `Ridge_Wind` on the IfcProject.
- **A study** (`windstudy.py`): a season (summer May to September in leaf; winter December to March bare; the year),
  a detail (Draft, Fine), a height (4 ft), the directions (from the rose: the 16 sectors ranked by share x mean
  cube of the speed, as many as bring 95% of that, 6 to 16; each sector's hours to the nearest run). Built from the
  state shown: the ground (sampled over the whole domain, the gaps beyond Ridge's ground the nearest of it), the
  buildings standing in its phase (`fromscan.shapes`), the trees and shrubs 4 ft and over at maturity (a crown from a
  third of the height up, evergreen when their leaves never fall), the points (a grid over the project area at the
  height, 3 m apart at Draft, 1.5 m at Fine).
- **A case a direction** (`windfoam.py`): the site turned so the wind blows along +x; blockMesh's box (5 heights
  upwind, 10 downwind, 5 to the sides, 6 above the tallest thing, 10 m at least), cut by the ground and the buildings
  and refined near them (snappyHexMesh; Draft 6 m cells, 3 m at the ground, 1.5 m at buildings; Fine half),
  checkMesh; the crowns a cell zone (topoSet's cylinders) with a Darcy-Forchheimer drag F = 2 Cd LAD (Cd 0.2, LAD 1.0
  in leaf, 0.25 bare); simpleFoam, k-epsilon, the atmospheric boundary layer of the site's roughness at the inlet,
  the ground rough. Its results are read from OpenFOAM's own files (the mesh's cells, the last U) and sampled at the
  points (the 4 nearest cells' inverse-distance mean): OpenFOAM's function objects are not used (Ubuntu's v1912
  fails in them). A point's speed over the station's 10 m open-field speed for the same wind (`wind.to_site`: up to
  60 m over the station's z0 0.03, down over the site's) is its speed-up.
- **Combined** (`windstudy.combine`): the speed-ups weighted by the directions' shares (the mean, mph at the station's
  mean); Lawson's comfort (the speed passed no more than 5% of the season's hours: sitting 4, standing 6, strolling 8,
  walking 10 m/s) and safety (gust-equivalent 1.85 x the mean, past 15 m/s more than 2 hours a year); wind chill (NWS
  2001) on the winter's coldest tenth of hours; exposure (the mean against the open field at the height: sheltered
  under 0.6, moderate under 0.9). A plant's options give its exposure in each study run; a species' Wind tolerance
  (Low, Medium by default, High) against it says "at risk" (windthrow for a tree over 30 ft, winter burn for an
  evergreen in a winter study).
- **Running it**: prepared on the main thread (it reads the project; the cases written), run in the background
  (Blender a thread, QGIS a task; they read nothing of the project), finished on the main thread (`results.npz`). A
  direction whose case was made from the same design is not run again (`windfoam.case_key`). OpenFOAM is found as a
  launcher (the Mac app's, the ESI line's `etc/openfoam`, `RIDGE_OPENFOAM`); missing, Wind's info says so with its
  steps and download buttons.
- **Drawn**: each study shown (its eye) as squares at its points in the colors of its Show (`windstudy.colours`,
  both apps the same): Blender's Wind collection under the terrain, QGIS's Wind layer (display only).

### 5.12 GIS context (Built)
Any vector layer (Shapefile, GeoPackage, GeoJSON …) is imported with attributes and field schema;
features become IfcAnnotation elements (or a matching entity where one fits) with their source in a
property set; Blender shows draped 3D outlines. Context shows in every phase. Added by dragging into
the Ridge group, right-click → Add to Ridge project, or + in the Context list.

### 5.12a What context keeps, and what is mended on the way in

- **Context keeps the heights it came with** (`Ridge_Source.SourceZ`): a line or point feature read with heights
  keeps them (QGIS's context layers are then `LineStringZ`/`PointZ`); polygons keep none.
- **The TIN inputs form never chooses a field that is not named as an elevation** (`dialogs.elevation_name`);
  otherwise it waits at "(choose a field)". Heights far from the ground (their middle value more than 15 m off)
  are counted, said and marked, and still taken.
- **A height of exactly 0 is a missing height** where the ground is far from 0: filled from its neighbors along
  the line on the way in, and healed the same way when a TIN is built (`tin.gather`), both said.
- **The property from loose lines** (`zones._joined_rings`): separate two-point lines in no order are chained end
  to end, small gaps bridged and said, the longest chain closed and said; one that crosses itself is refused.
- **Context beneath the design** (`beneath.py`; `Ridge_ContextBelow` keeps the ones that are not): QGIS draws
  those layers under Ridge's own (`lines_on_top` is the layer order); Blender drapes them a little under the
  ground where a hardscape covers it.
- **A point cloud in another coordinate system** (`cloudcrs.py`, QGIS): a converted copy is made beside it with
  PDAL and added; the original is never changed.
- **No computer's folders come in with context** (0.56.3; CONTRIBUTING rule 8): of the file a layer was read from
  only the name is kept (`context_read.source_name`), and a field of the layer's own whose value is a folder
  path is emptied (`context_read.no_folders`; Fen 261213: "we dont need that data once its in ridge"). A file
  from before is cleaned at its next save (`housekeeping.no_computer_paths`).

*History: by-version §5.9d (0.36), §5.9f (0.38), §5.9k (0.43), §5.9n (0.45).*

### 5.13 Design drawings (Planned)
Bonsai's drawing and sheet system is the **working default, flagged for improvement**. Drawing
definitions and annotations are IFC elements in the Design Drawings chunk; Bonsai generates SVG
drawings and sheets. QGIS joins in phases: annotations (dimensions, labels, plant tags, hatches) and
GIS-rendered underlays; QGIS print layouts stay for GIS maps. Sections come from Bonsai rather than
QGIS. Open: where drafting lives (§17).

### 5.14 IFCX readiness (Planned)
IFC 4.3 until IFCX (IFC5) is production-ready, with clean mappings kept: states ↔ layers, federation
↔ composition, Ridge property sets ↔ namespaced schemas. IFCX would be a second file format in the
core's storage layer, not a rewrite; an IFCX bridge also opens a drafting path (Open CAD Studio).

## 6. Iterations (Built 0.1; per phase since 0.6.3)
Iterations are alternative designs to toggle, distinct from phases (time) and from git history. They were called
**design states** until 0.105.40 (Fen 261223: "Lets rename design states 'Iterations' everywhere"); the Base of a
phase is one of them. The code and the IFC keep the old word (`states.py`, `sid`, "state" in a function's name,
ObjectType `RidgeDesignState`, the `Ridge_State*` properties): a file made before reads as it did, and where this
document says "state" below it means an iteration.

- Each phase has **one Base and any number of named iterations**; iterations can derive from
  iterations. Each state has a hidden permanent ID, so renaming never breaks references.
- **Each state is a standard IfcGroup** (0.8.0; ObjectType `RidgeDesignState`) named as the person
  named it, with `Ridge_State` holding its id, parent, phase, place in the list and the fingerprint
  of its last regrade. Other IFC software sees the states by name.
- Stored **in-file** as sparse per-element overrides (visibility, position, and since 0.6.3 operation
  settings) in `Ridge_StateOverrides`, **one property per state** (0.8.0), and the element is a
  member of each such state's group, so a state's group lists what that state changes.
- **Why groups and one property per state** (decided 261119): until 0.7.0 the phase list, the state
  registry and every state's regrade fingerprint were single JSON texts on the IfcProject, and
  each element's overrides one JSON text. Two people who each added an iteration, or only pressed
  Refresh, changed the same value, and by the merge rule (§10) the second save was refused. Now
  each is its own entity or property, so those saves merge; a conflict only arises when two people
  change the same state. `StateRegistry` (states) and the phase functions are the only code that
  knows the storage, so it can change again (IFCX layers) without touching the rest. Iteration-only elements have no
  representation and sit outside the spatial structure, so every viewer shows Base only; their
  geometry lives on their type or a holder type's representation maps. (Custom representation
  contexts were tested and rejected: geometry engines draw every representation.)
- Base occupies the standard representations. **Promote** makes an iteration the Base of its phase in
  one operation (the old Base becomes an iteration). **Flatten** writes clean standalone IFC of one
  state for deliverables.
- Each state has its own proposed terrain and earthworks; unchanged states are skipped on Refresh.
- Alternatives retained if in-file states prove problematic: overlay files per state, git branches,
  duplicate grouped elements (§17).

### 6.1 Iterations, as they behave now

- **One copy per iteration**: the first change to an element in an iteration hides Base's and makes the
  iteration's own copy (same short id); every later change goes to that copy (`grading.current_in`;
  `HostSession._operation(guid)` for anything the panel names: never `model.by_guid` for an operation).
- **A state's copy of an operation stays whole** (Fen 261211): no station-by-station overlay between states.
- **Deleting one iteration deletes only it**: those made from it are re-based on what it was based on and keep
  what they showed (`states._carried`).
- **Phases and Iterations are lists** in General (+, the bin, ▲ ▼, one tick), iterations indented under what
  they were made from; the pulldowns under the Ridge caret are the quick switch.
- **Undo and Redo** (`history.py`; §2.2 rules 12 to 14): the IFC is recorded all the time and cut into named
  steps; in Blender joined to Blender's own Undo (off by default until the Ctrl+Z crash is settled); in QGIS the
  arrows left of Refresh.

*History: by-version §5.9m (0.44), §5.9n (0.45); Undo: STATUS 0.53.*

## 7. Phasing and scheduling (Partial)
- **Built (0.6.3)**: phases as an IfcWorkSchedule with IfcTasks, element assignment, start chains,
  per-phase states and terrain (§5.6). The phase dropdown sits above the state dropdown.
- **Planned**: detailed scheduling (planting waves, staged demolition, maintenance and succession
  tasks) with dates and sequencing, building on Bonsai's construction-sequencing tools; the standard
  Status values (Existing, New, Demolish, Temporary) on elements where IFC defines them; demolition
  as an operation; plant dates mapping to task dates.

## 8. Computation and refresh model (Built)
- **On demand, not continuous.** One command, **Refresh** (Ctrl+Shift+E in both apps; left-hand
  reachable), applies edits, rebuilds the current phase's terrain and re-drapes. Saving also
  refreshes. (Renamed from "Update" in 0.4.)
- **Fingerprints**: each state's inputs (its operations, its parent's, the starting terrain's tiles,
  its own tiles) are hashed; unchanged states are skipped without reading terrain; only reachable
  tiles are rebuilt, each keyed by a content hash; only changed display blocks redraw.
- **Per phase** (0.6.3): later phases become out of date rather than rebuilding unseen.
- **Per operation** (0.8.1): an operation whose inputs haven't changed isn't run again. Each
  operation's result (the tiles it replaced, what it reported) is remembered in memory under a
  fingerprint of the terrain it starts from, every operation above it in the list, and itself,
  and replayed. Switching a pad off no longer rebuilds the TIN above it; changing a TIN still
  rebuilds everything below it. The terrain sampler works on whole arrays (identical results,
  several times faster). On RDG's Site C project a pad toggle's regrade went from 3.6 s to
  0.9 s and the survey TIN from 8 s to 2 s (§16).
- **Results on disk** (0.104.1, `opresults.py`): each result is also written to Ridge's cache folder for the
  project (an `.npz` of its tiles, its report as JSON; never the IFC), so the first Refresh after opening a project
  replays them too. Its name adds Ridge's version and the DEM's (and a lidar mesh's cloud's) fingerprint to the
  chain's. What an operation does beside its tiles is kept as data (`opresults.also`: a TIN's automatic boundary);
  a result that does something else is kept in memory only. A file that can't be read is said in the log and the
  operation runs. The folder is kept under 400 MB, the results read longest ago removed first.
- **A rebuild needs the DEM** (0.8.1): when the project refers to a DEM that can't be found on
  this computer, a rebuild is refused in plain words and nothing is changed (before, it carried on
  from the simplified copy in the IFC and gave different volumes). Opening, viewing, editing and
  saving don't need it. Projects with no DEM reference are unaffected.
- **Safe and incremental** terrain rebuilds (§5.5).
- Planned with the corridor engine: per-armature regeneration of only changed armatures, a live
  preview of an armature's corridor and profile while editing (without the terrain boolean), and
  terrain recomposed only where changed armatures reach.

## 9. Hosts

### 9.1 One panel, two apps (Built 0.6.3)
`ridge_core.panel` describes the panel once: sections, rows, labels, tips, status texts ("IFC saved
3 min ago"), list items and option fields. Ridge for QGIS (Qt) and Ridge for Blender (native panels,
UIList) both draw it; app-specific controls fill "slot:" rows. Changing the panel means changing the
description, then both renderers (a rule for future work).

Sections, in order: **General** (0.11, Fen 261123: was "Ridge", with no caret in QGIS; now a caret
and part of the accordion in both apps: the icon bar, the file name, the status line, **Phase** then
**State** with + buttons and Promote),
**Terrain** (Starting terrain + Update, operation list and options, display toggles, Advanced: terrain
detail, property boundary, project area, tolerances, buffer, DEM), **Point Clouds**, **Terrain
Analysis** (cut/fill toggle, against, threshold, table, the analyses list), **Planting**, **Entourage
and Objects**, **Context**, **Tools** (Blender only since 0.11: RDG's Blender add-ons, the extensions of
§9.6, each a sub-panel with its steps as sub-panels of that, such as Sun Shade Analysis; a section's
`apps` says which apps draw it) and last **Advanced** (settings, PDAL's place in QGIS, emergency
export, diagnostics, update from zip, cache). Two sections since 0.8.2 (RDG 261120).

**An item's options, in order** (0.11, Fen 261123): its fields; its info line; its buttons (a TIN's
Add breaks…, Check against terrain); its own list (a Linear's Stations, under a caret); and last
any **Advanced** section (`panel.drawn_last`). Buttons beside a field are icons
(`panel.FIELD_ICONS`: the Cross-section's + for New and pencil for Edit). Terrain Operations' list
sits under a caret of its own, **Operations**, with the picked item's options below it. No summary
line above an Area's or Linear's options (the Cross-section dropdown says it), and none under Show
ending (the Draft note is the Terrain Mode's hover text in QGIS).

**The split layout** (Blender, 0.11, Fen 261123; the name to use when talking about it): the
standard for every Ridge panel in Blender, as Blender's own View panel draws it.
- Labels at the left, right aligned; controls at the right, all in one column of the same width
  (`use_property_split`; `lists.split_row` for a menu or a field with icons beside it).
- Sub-sections are Blender's layout panels: a caret, and their contents in a darker box (Terrain
  Precision, and Draft and Exact inside it; an item's Advanced; Stations). A heading that groups
  rows is a sub-section or a column heading, never a plain line of text.
- A unit beside a value is a narrow dropdown, never wider than the value.
- A list's toolbar, column headers and rows sit in one box, read as one block.
- New panels follow it; a QGIS form already reads this way (QFormLayout).

The shared **list-and-options** widget (modelled on the Modifier List add-on, simpler): add / remove
/ move (each app's own icons) above a list of items with time or date, name (double-click to rename
where allowed), an **eye** (shown) and a **check** (runs: operations only), a grip to make it taller;
rows can be dragged to reorder in QGIS; the selected item's options below. Used for terrain
operations, point clouds, objects, context and analyses.

**Names** (0.6.7): every group and layer name both apps show comes from one table,
`ridge_core.naming` (working principle 4): QGIS groups and layers and Blender collections are found by
role tags, never by name. Top group "Ridge: <project> [<phase>: <state>]"; groups Context, Planting,
Hardscape + Structures, Entourage + Objects, Surveys, Terrain + Grading; layers Terrain, Starting
terrain, Contours (with RDG's 1', 2', 5', 10', 50' classes), Starting contours, Cut and fill, Cut and
fill outline, Pads, Plants; each TIN in a group "TIN: <name>" (Breaks, Spot elevations, Boundary,
Problems, Problem lines); each analysis in "Terrain analysis: <name>".

### 9.1a The panel's shape now: the Ridge caret, six tabs, Lib, the Ridge menu

- **Six tabs** (`panel.TABS`, `TAB_SECTIONS`, `tab_of`): **General · Views · Geo · Bio · Anthro · Lib** (Fen
  261209, after the earth sciences' spheres; Views 0.91.0). Every top-level section is in exactly one tab (the
  build fails otherwise); a sub-section goes with its parent. A tab's sections come in `TAB_SECTIONS`' order, in
  both apps (0.104.2: `SECTIONS` is put in that order). Brief: `docs/briefs/2026-12-09-claude-interface-groups.md`.
- **The Ridge caret** above the tabs (`TOP_TITLE`, `TOP_ROWS`), never part of a tab: the icon bar with the
  status words, Phase and State side by side, Year, Section and (0.56.3, Fen 261213) Work Area: the two ticks
  are Section Views' and the Work Area's own switches. Closed, it is the word "Ridge".
- **Lib** holds what a pulldown elsewhere chooses from: Cross-sections, Assemblies, Plants, Materials. A field's
  pencil goes there (`panel.LIB_OF`, each app's `go_lib`) and Back returns. Hardscape shows only its assembly's
  pulldown and pencil; its layers are edited in Lib.
- **General** (0.104.2, the outside review of 0.102.0): Phases and Iterations as lists, each under a caret;
  Working Together; **Firm** (the firm's name, address, phone, email and website, kept in the office library's
  folder, else on this computer; the author, each person's own; written into every IFC saved: `firm.py`, the
  header's organization and author, an IfcOrganization with its addresses acting for the IfcProject); Interface;
  Advanced; then **Import** and **Exports** (`panel.EXPORT_CARETS`: Linework (DXF), AR) together at the bottom.
  Point Clouds is Geo's.
- **Check project** (0.104.2, `checkproject.py`, the Ridge menu's Project): the IFC schema, Ridge's own
  properties, the source files, Ridge properties naming an element no longer in the file, ground waiting for a
  Refresh, what Save tidies; a report in the browser. **Fix** does only what every Save does
  (`housekeeping.tidy`), as its own step of Undo; the rest is said with what to do.
- **Help** (0.104.2, `helpdocs.py`, the Ridge menu's Help): Manual (made from the panel's own description, so it
  is always this version's), What's new (the changelog, copied into each plugin by the build), Shortcuts, Report a
  problem (GitHub's issue form with the version, the app and the system only), each a page in the browser.
- **Every list** has a type pulldown and a search (`panel.filter_kinds`, `panel.matches`), and a show/hide
  checkbox on its section (`SHOW_SWITCHES`).
- **Several rows selected.** QGIS: Shift and Ctrl. Blender's list holds one row and tells an add-on nothing of
  Ctrl or Shift, so each row of a `MULTI` list has a dot (`ridge.list_pick`; Shift: a range); `lists.picked`,
  `together`; the eye, Run and the bin act on them all.
- **The Ridge menu** (`panel.MENU`, `MENU_TOP`, `CONTEXT_MENU`; `ridge_menu.py` in each app): in the menu bar, on
  the right-click menu, and the tabs by the mouse on Ctrl+Shift+R. Its contents as plain text:
  `panel.menu_outline()` (a copy: `docs/briefs/2026-12-09-claude-ridge-menu-sketch.md`).
- **In Blender**: the caret is `RIDGE_PT_bar`, the tabs its last row; each section's `poll` asks `in_tab`.
  **In QGIS**: a collapsible box outside the accordion and a `QTabBar` (`dock.show_tab`); every panel button
  calls its method with nothing (`dock._no_click_value`: a click hands a method Qt's "checked").

*History: by-version §5.9g (0.39), §5.9h (0.40), §5.9j to §5.9n (0.42 to 0.45); STATUS 0.56.*

### 9.1b Lib and the office library

- **The office library** is RDG's shared folder of what pulldowns choose from: `Assemblies.csv`, plants,
  `CrossSections.json` (`xsectionlib.py`), `Materials.csv` with its `Materials/` pictures (`materials.py`),
  `CadLayers.csv`, `SoilCarbon.csv`. Each kind is saved to the office, brought into a project, or updated from
  the office; its status is found by comparing (Local, Office, Local changed, Office has newer).
- **Lib › Plants** (`panel.species_items`, `species_lib_options`): what each species is, every value saying where
  it comes from, grey where not its own, × to take it back. Since 0.83.0 its list is Type ▸ Species as Planting's
  (`HostSession.toggle_species_row`, one type open; a search opens all; the pencil from a plant opens its type:
  `reveal_species`), a type's row its defaults; the office plant library at its top.
- **Bio › Planting** (0.83.0, Fen 261217): a plant's options are its status and how it was planted
  (`plantbrowser.plant_fields`): its species' values grey until set for it, then its own, `Field.own`, drawn green
  (Blender: a green mark, `SEQUENCE_COLOR_04`); a value of its species set for it before is shown the same way.
  Show: Edited plants (`plantbrowser.SHOW`, `Item.own`). A type's row there is its plants' status. LandFX's import
  and export, No two alike and Complex models in its Advanced; Place by clicking just under the list (Blender,
  `lists.draw(after_list=...)`).
- **Lib › Materials**: each material's color, pattern (Ridge's own, or a picture) and scale in feet a repeat,
  kept with the project (`Ridge_Materials`); `swatch` is the preview both apps show. Blender draws hardscape and
  walls in it (`hardscape_view._material`); QGIS fills with its color.

*History: by-version §5.9k (0.43), §5.9m (0.44).*

### 9.1c QGIS: edits that wait for Refresh are never lost (0.56.3)

- **A layer with edits Refresh has not applied is left as it is** when the layers are drawn again
  (`layers._sync_vector_now`): not rolled back, not emptied, still in editing; which layers were left is said.
  Once Refresh has applied them (`apply_edits`, `adopt_new_grading`) every layer is drawn from the IFC.
- **Of two features with one id, the one that was there before is the element; the other is new**
  (`reconcile._diff`): QGIS's paste and "copy and move feature" copy Ridge's id with every other attribute.

### 9.2 Ridge for QGIS (Built)
- Ridge layers are in-memory layers filled from the IFC, recognised by a hidden role tag (not their
  group), so they can be **moved anywhere**; the Ridge chevron logo marks them, also after moving.
  New layers go into a Ridge group whose sub-groups mirror Blender, terrain last.
- Edits are reconciled into the IFC (in the active state) on Refresh/Save; saving the QGIS project
  saves the IFC; opening a QGIS project reopens its IFC.
- Terrain as rasters: survey = DEM copy; a phase's starting and finished terrain = VRTs of the DEM
  plus small full-resolution patches per changed tile; contours as GeoPackages (only changed areas
  regenerated); cut/fill raster over changed tiles; bilinear resampling; styles survive rebuilds.
- TIN inputs as layers per TIN (breaks, spot elevations, boundary).
- Ridge layers carry QGIS's `skipMemoryLayersCheck` property, so closing QGIS doesn't warn about
  "scratch layers" (they are rebuilt from the IFC).
- The panel **scrolls inside itself** (opening sections never pushes QGIS off screen).
- New project dialog: DEM and date, working area, property boundary, optional project area, zoned by
  default, Advanced (margin, tile size, tolerances, buffer), context and plant layers.
- One background task at a time; widgets touched only on the main thread. Dependencies (IfcOpenShell,
  pydelatin, PythonCDT) are installed into a Ridge folder in the QGIS profile by a button.

### 9.3 Ridge for Blender (Built)
- Collection tree **`Ridge: <project> [<phase>: <state>]`** (green), one sub-collection per category,
  always present, named as in QGIS (§9.1): Terrain + Grading (Terrain, Starting terrain, Contours and
  Starting contours with a collection per contour class, Cut and fill, a collection per TIN and per
  analysis, pads), Planting, Hardscape + Structures, Entourage + Objects, Context (one object per
  context layer), Surveys.
  **The collection is the category.** Objects map to IFC elements by a hidden `ridge_guid` and are
  updated in place (materials and modifiers survive). Dragging out of the tree asks whether to remove
  from the IFC.
- Terrain in display blocks of 8×8 tiles (a preference), normals across block edges (no seams),
  contours from the full-resolution DEM cached per tile.
- **Bonsai hybrid mode** (default when Bonsai is installed): Bonsai loads buildings and annotations;
  a blacklist keeps terrain, vegetation, Ridge objects, earthworks and TIN inputs out of Bonsai; Ridge
  hides Bonsai's copies of what it draws. Standalone mode also available. (Plain Bonsai took 3–5
  minutes to open the test site and lagged.)
- **Reload stays in the same .blend** (0.6.3): in Bonsai mode Ridge removes Bonsai's objects for the
  old file and has Bonsai load it again without a fresh session; viewport and tool settings are also
  snapshotted and restored. Cmd+S saves the IFC too (in the background in standalone mode).
- Native N-panel panels like the View tab; a Ridge menu in the top bar; the last result stays in the
  panel.
- Bundled wheels: laspy, lazrs, tifffile, pydelatin (none for Intel Macs), pythoncdt.

### 9.3a Blender: the ground stage, the cut and the Work Area

Fen 261207: "The section cut and soils are still very shakey ... really try to fix is so they're robust and
reliable." What came of it, and what has been added since:

- **`stage.update(session)` is the only way any of this is drawn**: the settings; the work area; the cuts
  colored by horizon; the section's cut; the sections' own switches; the soils' outlines and crossing lines;
  every line cut to the section; the ground as a solid; what Show terrain hides; the scale bar. One order (the
  terrain is colored before it is cut, because the cut copies it as it looks; the ground is drawn after the
  cut). `stage.settings` reads every setting from the scene, each pass. A step that fails is said in the panel
  and the log, and the steps after it still run. While `build_view` runs nothing is drawn here; it calls the
  stage once, last. `stage.reset` lets go of everything these modules remember.
- **The exact cut** (`section_solid.py`): every mesh the section's planes pass through is really sliced; the
  copies are shown and the originals switched off. Its stamp holds the planes, the meshes and how they look, so
  the copies are made again when any of those change, and when a mesh it made copies of has none
  (`missing`, §2.2 rule 15). The copies are the cut's alone to make and take away. The **draft cut** is a modifier (`section_view.py`), used
  while a section is moved or with Exact off. Never rebuilt from inside Blender's scene-changed call.
- **The Work Area cuts as the section does**: its outline in convex pieces (`workarea.convex_pieces`) given to
  `section_solid` as blocks; a cutting section's blocks are intersected with them ("work area first, then
  section on the work area"). Points, clouds and context are clipped by a modifier (`work_area.py`); plants and
  objects are hidden whole by where they stand. Work areas are a list (`Ridge_WorkAreas`, one used); display
  only, nothing in the design, Refresh or an export changes. QGIS: one mask layer.
- **The ground as a closed solid** (`ground_solid.py`, drawn by `ground_view.py`): §5.10b and §2.2 rule 11.
- **The cut ground colored by horizon** is a mesh of its own in plain materials (`soils.cut_pieces`,
  `soil_view.colour_cuts`). Nothing of the soils is written on the terrain's meshes.
- **The section line is a curve**: one plain spline, redrawn in Edit Mode with Blender's own tools, read point by
  point (`section_view._own_points`; never `foreach_get` on edit data). The scale bar stands upright in the
  section's plane.
- **What Ridge draws is never an element** (`view.ELEMENT_KINDS`, §2.2 rule 1); an object's new data goes in
  through `display._put_data` (rule 9); the quiet Refresh test guards all of it at once (principle 15).
- **Nothing is smooth shaded**; lines are welded so a contour is one stroke (`linestyle.welded`); Bonsai's copies
  of anything carrying a `Ridge_*` property set are hidden.
- **Check the view** (`selfcheck.py`; Advanced › Testing): random changes of the display switches in the real
  window, the scene checked after each. Every new thing the stage draws gets a check there (rule 7). It looks at
  what is on screen: the terrain to be seen, every mesh the cut switched off with its copy, and the terrain's cut
  edge on the ground's solid (`cut_edge_gap`).
- **Refresh runs in the foreground.** The preference to run it in the background is gone (0.56.3): while its
  thread wrote the IFC, Blender's own save and six timers went on reading and writing the model, and hiding the
  panel covered only the panel. To offer it again, the panel and the timers must draw from a snapshot taken on
  Blender's own thread (§18). **Ridge always opens on its own**, never attached to a project Bonsai has loaded
  (Fen 261212). **A .blend finds its IFC beside it** when the path it remembers is not there (another computer,
  a moved folder), and says where it was last.

*History: by-version §5.9c (0.35), §5.9d (0.36), §5.9e (0.37), §5.9f (0.38), §5.9m (0.44); the reviewer's brief
for 0.50 to 0.56; `docs/briefs/2026-12-13-claude-review-0.56.md` (F1, mended in 0.56.1).*

### 9.4 Lists, progress and shared looks (Built 0.7.0; the standard written down 0.102.0)
**What every list does, in both apps** (0.102.0, Fen 261220: "the default ... should be there in all lists ...
is there somewhere in the docs that defines default interface behavior?"). Declared once in `panel.LIST_STANDARD`
(`panel.picks_several`, `panel.ONE_AT_A_TIME`); each app has a test that holds its lists to it
(`blender/tests/test_102_blender.py`, `qgis/tests/test_102_qgis.py`). A list that differs says so in the `panel` package.

1. A click on a row picks it: its options below it, and it selected in the view and the layers.
2. **Shift+click** picks every row from the one picked to it; **Ctrl+click** (Cmd+click on a Mac) adds one row, or
   takes it out. QGIS: the tree's own extended selection. Blender: its lists can't read the keys, so the window's
   watcher (`station_hover`'s, which sees every click) notes them and the row's pick reads them
   (`lists.clicked_with`, `lists.several`); the dot beside each row does the same by itself, but in the lists whose
   dot is the one in use (Sections, Work Areas, Plans), where a ✓ marks a row picked with others.
   (In Blender, Ctrl+click on a name that can be renamed renames it: Cmd on a Mac, or the dot, there.)
3. The bin removes every row picked, one question for them all; the eye or the tick of a picked row acts on every
   row picked.
4. A list whose rows have an eye has an eye at its top: everything hidden if anything shows, else all shown
   (Blender `lists.has_top_eye`; QGIS wherever the provider has `set_shown`).
5. + adds; ▲ ▼ move the picked row where the order matters; the search and the type pulldown sit over it.

- **Every list** (operations, point clouds, entourage, context, analyses, plants) has the same
  + − ▲ ▼; in QGIS also drag to reorder and **column headers** (from `panel.headers`, faint
  column lines, movable columns, like QGIS's own lists). Blender's lists can't be dragged or have
  movable columns: ▲ ▼ there, and a header row. The order of lists other than operations is kept
  in the IFC (`ridge_core.listorder`, Ridge_ListOrder on the IfcProject).
- **Progress**: Refresh and Save report real percentages and steps (phase, state, operation,
  tiles) through `ridge_core.progress.Progress`; QGIS shows them on the bar and in its label (macOS
  draws no percentage on bars), Blender in the status bar and the cursor.
- **Shared looks**: when QGIS saves, each Ridge layer's colour and line style is written as
  standard IFC presentation styles (IfcSurfaceStyle, IfcCurveStyle; `ridge_core.layerstyles`),
  and Blender colours its objects from them. Visibility stays separate in each app (RDG decision).
- **The eye** in Blender's lists is the outliner's eye (objects: `hide_get/hide_set`;
  collections: the layer collection), read live, so the two never disagree.
- **Blender Save saves the IFC** (preference on by default), just after the .blend, from the main
  loop (works in Bonsai mode), with the result shown in the panel.

### 9.4a Switches, what starts off, and where visibility is kept

- **A section's switch is off altogether** (Fen 261208: "a hard kill switch"): off takes with it what the section
  does to other things in the view, and its numbers in the HUD (`HostSession.sections_off`; a view setting, never
  in the IFC). Hardscape off leaves the terrain whole (no hole under the paving); Terrain Operations off shows the
  terrain the phase starts from. Nothing is regraded and nothing in the IFC changes.
- **Where visibility is kept** (Fen 261207: "ALL visibility settings get saved with the file"): the eyes of the
  lists are in the IFC, shared by both apps. Everything else is each app's own, in its file: Blender's on the
  scene (.blend), QGIS's in the .qgz.
- **Entourage follows the ground** (0.56.4, `view.follows_ground`): a plant always; an object as its Follow ground
  says; one with no word either way if it is Ridge's or in Entourage + Objects. Only its height changes, so its
  scale and turns stay its own.
- **What starts off**: Section Views, Terrain Analysis, Cut and Fill by Elevation, soil lines and labels, the
  major contours' labels, Exports' carets. A new project starts in Draft. A file that never touched a setting
  follows the current start.

*History: by-version §5.9c (0.35), §5.9d (0.36), §5.9e (0.37), §5.9f (0.38), §5.9j (0.42).*

### 9.5 Entourage in both apps (Built 0.7.0)
- Blender: right-click **Add to Ridge ▸ Entourage + Objects / Hardscape + Structures**, the list's
  +, or drop into the collection (picked up at Refresh or Save). Meshes, curves, text and empties
  placing a collection (asset library objects) are accepted.
- QGIS: each object's **outline** (its footprint) in a layer per type; **moving or rotating** it
  moves or turns the 3D object (its shape stays Blender's; a reshape is said, not applied). + makes
  a **placeholder block** (a polygon or a point, with a height); outlines drawn straight into an
  entourage layer become placeholders too. Every Ridge group exists even when empty.

### 9.6 Extensions (Built 0.7.0; Blender only since 0.11)
RDG's own Blender add-ons live in `extensions/` in the Ridge repository and ship inside Ridge for
Blender (no separate download; an outside program they need, such as VI-Suite, is said). Each is
switched on or off in Ridge's preferences; switched-off ones are never imported.
- **QGIS (removed in 0.11, Fen 261123)**: RDG's QGIS scripts and models stay in QGIS's own Scripts
  and Models folders (organized from Ridge's Scripts & Models section since 0.16, §9.7). The Lidar scripts, the
  Initial Map Set Process and the LandFX Schedule Processor left the repository with the Ridge
  Processing provider and QGIS's Tools section. The LandFX step is Planting's file button (a
  Processed Template, or a folder with the four LandFX exports: `HostSession.import_plant_template`);
  PDAL's place is set in Advanced; `ridge_core.lidar` stays (Point Clouds' ground DEM). What QGIS
  had until 0.10:
  - *Lidar*: **Process Lidar Scan** (RDG's three Lidar Scan models and the manual TIN Interpolation
    step in one run: assign CRS, reproject, scale Z, four-point alignment, vertical correction
    from a reference DEM or EMLID points with the edge taper, ground and Height Above Ground),
    **Process State Lidar** (clip, reproject, scale Z, ground DEM, all-returns DEM, cloud without
    ground), and the four building blocks (Height Above DEM, Merge Two Clouds, Transform (Safe
    Offset), Apply Vertical Correction). PDAL is **found by itself** (`ridge_core.pdaltools`:
    Python bindings, a saved path, PATH, the QGIS bundle, MacPorts, Homebrew, OSGeo4W, conda) and
    when it isn't there the tool says how to install it. Pipelines are `ridge_core.lidar`.
  - *Initial Map Set Process* (kept as RDG wrote it; merging with New project is later).
  - *LandFX Schedule Processor*.
- **Blender**: *Sun Shade Analysis* under Terrain Analysis (needs VI-Suite); its location comes
  from the project and each run writes the sun hours beside the IFC, recorded in it
  (`ridge_core.resultrasters`), so QGIS loads it as a layer.
- **New project from a point cloud** (QGIS): its ground (classified, or found with PDAL's SMRF)
  becomes the DEM, as RDG's Process State Lidar model makes it; the cloud is added as a survey.

### 9.8 The linework hub (Built 0.33)
Fen 261206: "one central linework processing hub". `ridge_core.linework` is every kind of line Ridge draws, once
(`KINDS`: contours major, minor and new, soil lines and crossings, the water table, context, clearings, building
edges, scanned trunks, section lines and the section's cut outline), each with its colour, weight in mm (QGIS and
the page) and in Blender, dashes, and whether it lies on the ground. A project's own weights
(`Ridge_Linework.Weights`) come first; **General › Interface › Lines** sets them in both apps. The hub drapes a
line on the ground shown (densified every 2 ft, lifted 0.15 ft: contours had sat exactly on the terrain and
flickered out of sight), cuts it to the section's blocks (`clip`, so nothing runs past a section) and dashes it.
Blender (`linestyle.py`): every line an edge mesh; **Styled** (a Geometry Nodes group: curve, radius, Grease
Pencil) or **Plain** (Blender's own thin lines); widths grow with the view's distance (a zoom factor in steps of
√2, read twice a second). QGIS: the weights on the layers' symbols. The section's direction ticks became an
arrow drawn by the app over the view (Blender: a GPU overlay), not geometry.

Smaller 0.33 changes in the panel: minor contours carry on when Major is off; **Section Views** has a main switch;
**Assemblies**: one "Name (layers)" column; picking one shows it read-only; Edit opens it, then Close without
saving, Save (this project) or Save (office, warned); Refresh from office; "Used by"; a mark when the project's
copy differs from the office's; an assembly being edited with unsaved changes stays picked.

## 10. Interoperability and sync
Ownership is fluid: any element may be edited in QGIS, Blender or other IFC software. Four rules:

1. **Lossless round trips** (Built): elements edited in place; what isn't understood is preserved;
   files are never regenerated wholesale.
2. **Authored vs derived** (Built for plants, pads, TIN curves): editing an authored attribute marks
   dependents stale (moving a tree re-drapes it; editing a pad or TIN marks its phase for Refresh).
3. **Change detection** (Partial): fingerprints of derived data; flagging derived data edited
   elsewhere is planned with the IDS.
4. **Merge-on-save** (Built): each session keeps a snapshot of the file as it opened it (in the local
   cache, never beside the project); if the file changed on disk, a three-way merge with ifcmerge;
   edits to different elements merge; the same element edited twice is refused with a report.
   After a merge, property sets of the same name on one element are joined (0.8.0: two people who
   each gave an element its first set of some name left two, and readers saw only one); the same
   property with two values is reported as a conflict.

A fully live multi-user model on a shared database stays a future direction; the core's storage
access keeps it open.

## 11. Versioning and collaboration (Working Together built 0.21; git planned)

**Working Together** (Built 0.21, Fen 261202; `ridge_core.team`, `merge`, the panel's Working
Together section in both apps). Beside "Site.ifc" a folder "Ridge Files" ("Site Ridge" until 0.33.1:
renamed at open, the IFC's paths into it following) holds what Ridge keeps for
the project and shares through Drive with it: **People** (one small JSON file per person, app and
computer: who, where (phase › state), opened, last seen, and a log: opened, saved with the saved
file's fingerprint and the one it was based on and a summary of what changed, merged, conflicts,
closed), **Conflicts**, **Plant images**, **Plant models**, **Emergency export**, **Sources**.
Each person writes only their own file (two writers of one file on Drive leave "x (1)" copies).
An app says it's still there every 90 s; one not seen for 10 minutes no longer has it open (a
crash never locks anyone out). Opening a file another person has open opens it **read-only** (Save
refused) with **Edit anyway**; your own other app doesn't count. Another person's save is
announced in the status line ("Alex saved at 3:02: 12 plants added") with **Get their changes**
once the IFC on this computer is the one they logged (Drive may bring the small file first: "their
file is still arriving"); a save elsewhere with no log entry, and Drive's own copies ("Site (1).ifc",
**Merge it in**), are found too. **Conflicts** (both changed the same thing): theirs is kept, yours
put back as it was so the merge goes on, your whole version set aside in Conflicts first; flagged
at once (a message listing them) and listed (Working Together › Conflicts) in plain words ("Oak 14:
you and they both changed its position"), each with **Use mine** (yours copied back from what was
set aside; entities newer than the base made anew, since two files' new entities can share ids) and
**Keep theirs**. The log entries are what git commits need (author, time, message, fingerprint,
parent), so a move to GitHub or local history turns them into history.

The rest of this section is the plan for git:


The plugins will perform all git operations behind four plain actions: **Save**, **Save Version**
(named snapshot), **Get Latest**, **Share**. One shared line of history; states live in files, so
branches stay hidden; conflicts are shown per element in plain words; ifcmerge for merges, IfcDiff for
review. Sign-in once, credentials in the OS keychain; plain git only, so GitHub can be swapped for a
self-hosted Gitea/Forgejo. Save modes: Manual (default), Autosave (at pauses, never mid-operation),
Auto-sync (experimental). Plugin updates come from RDG's plugin repository
(`RDG-coop/RDG-Plugins`: a QGIS plugin repository and a Blender extensions repository, filled from
Ridge's GitHub releases), or from a zip.

## 12. Storage

| What | Where | Why |
|---|---|---|
| Project IFC files | Google Drive today (saved in place: Drive keeps revisions); later a git working copy | History, merging; git internals must not sit in a Drive-synced folder |
| The project's own folder "Ridge Files" (0.21; "<name> Ridge" until 0.33.1) | Beside the IFC: People, Conflicts, Plant images, Plant models, Emergency export, Sources | Shared with the IFC; each person writes only their own file in People |
| Thin .blend / .qgz files | Beside the IFC | Presentation only |
| Raw surveys (DEMs, point clouds) | Google Drive | Very large; referenced by relative path + fingerprint |
| Plant library, heavy assets (Botaniq, Deep Tree) | Google Drive via an asset root | Shared firm-wide |
| Published outputs | Google Drive, via Publish | Sharing with clients and consultants |
| Caches, merge snapshots | `~/Library/Caches/Ridge` (macOS), never beside the project | Disposable; keyed to fingerprints |
| Backups, recovery copies, remembered file locations | The same folder, but **kept by Clear cache** | Not disposable (0.8.0, see below) |

**Saving and recovery** (0.8.0): a save writes the IFC under a temporary name and swaps it in only
when complete, so a crash or a full disk mid-save can't damage the project, and the version being
replaced is kept as a backup (the last five). After a **Refresh**, when the person is already
waiting, Ridge writes a **recovery copy** of the unsaved model: at most once every five minutes
(0.8.1; never on a timer, and never by the refresh that is part of a save: writing the IFC blocks
the app for as long as a save, about 3 s on the 27 MB Site C file). It is a preference in both
apps and has its own progress text. After a crash at most five minutes of refreshed work is lost. If the app closes without saving, opening the project
offers the work up to the last Refresh back, but only if the project file is still exactly the
version that work was based on; if someone has saved since, it says so and leaves the copy where
it is rather than overwrite their save. Each session has its own copy, so one app saving never
removes another's.

Today projects are opened from wherever they are (RDG tests on a Google Drive shared drive); the
git/Drive split arrives with git automation. Git LFS for survey surfaces is no longer needed while
zones keep files small.

## 13. Exports: flatten and eject
- **Flatten** (Built): one clean IFC of a chosen state for outside parties.
- **Emergency export** (Built 0.8.1, `ridge_core.eject`; RDG request 261119: "if something happens
  to this plugin we have easy access to the data in Blender and QGIS separately"). Everything in
  the project as plain files that need no Ridge, for every phase and iteration: a clean IFC
  of the state; every element as GeoJSON features with attributes (context layers, plants, pads,
  object outlines, TIN breaks, spot elevations and boundaries, contours) and the finished terrain
  as an ESRI ASCII grid, for QGIS; the terrain and the objects as OBJ meshes and the plants as CSV,
  for Blender (metres, X and Y from the project origin, Z true elevation, as Ridge shows it); a
  copy of the DEM; a README saying what everything is. **The IFC is never changed or removed**: it
  is a copy to fall back on (the IFC is itself an open-standard record). The formats are the
  dullest available (text, documented, read by nearly everything without add-ons). It is Ridge
  Core only, so it runs when a plugin is broken: `python -m ridge_core.eject project.ifc folder`.
  In both apps: **Emergency export…** under Advanced, and an option to write it at
  every Save (off by default: about 19 s on Site C, 9 s per iteration, against a 4 s save).
  Not preserved: QGIS styling and Blender materials (they live in the .qgz and .blend).
- **Augmented reality** (Built 0.26, `ridge_core.arexport`, `ridge_blender/ar.py`; Advanced ›
  Augmented Reality): a **USDZ** from Blender (what shows, in metres, Y up, its origin at a standing
  point on the ground with a ring and an arrow to the north; nothing in the scene is moved: the
  objects are linked into one more collection whose shifted instance is exported from a scene of its
  own) and a **trimmed IFC** from both apps (the flattened state less every annotation, replaced
  terrain and earthworks; georeferenced as the project). 0.47 (Fen 261210: "the USDZ didnt seem to work … I'd love
  to get at least a tabletop version going"): a **Size**, Tabletop 1:200 (the default), 1:100, 1:500 or Full size.
  Apple's viewer stands a model on its lowest point (the bottom of its bounding box), not on its origin: a tabletop
  model is scaled with its origin under its middle at its bottom, so it sits on a table anywhere; a full-size one
  on sloping ground floats by how far its lowest point lies below the standing point, which the export now says
  (with what to do: stand at the lowest spot, or show less with a Work Area).
- **Eject to CAD** (Partial): the linework as DXF is built (§13.1). Planned: plants as attributed blocks,
  armature linework as arcs; a styled QGIS project. True DWG later
  (acadrust, via Open CAD Studio's library).

### 13.1 The DXF export and the office's coordinate system (Built 0.41, 0.43)

- **General › Exports › Linework (DXF)** (`cadexport.py`) writes the open state's finished linework to an R12
  ASCII DXF that Ridge writes itself (no library): layers with color and linetype, 3D polylines, circles, points,
  text, in map coordinates with heights. *Refresh export* writes it again to the same file, remembered per phase
  and state (`Ridge_CadExport`).
- **The layer table** (`DEFAULTS`; the office library's `CadLayers.csv`): one row per kind of Ridge line: CAD
  layer (RDG's naming guidelines), whether the name gets a status, export or not, linetype, pen. `PENS` is RDG's
  color to weight.
- **Status in a layer's name**: `-E` existing, `-D` removed, `-N` new (`-N1`, `-N2` with several design phases);
  a state other than its phase's Base adds its number.
- **Never silently**: `Result.notes` say what the table switched off, what there was nothing of, what is not
  drawn yet, and anything that failed.
- **The office's coordinate system** (`officecrs.py`; `Ridge_Project.OfficeCrs`): the project stays in its DEM's
  system; with the office's EPSG code set, the DXF is written in it and a newly linked drawing read in it. QGIS
  converts with pyproj and keeps an affine fit over the site (`OfficeFit`) that Blender, which has no pyproj,
  uses. Without a fit Blender says to save once in QGIS; it never writes a drawing in the wrong system.
- **AR** (the other caret): a trimmed standalone IFC or a tabletop USDZ (`arexport.py`; Blender `ar.py`).

*History: by-version §5.9i (0.41), §5.9k (0.43); STATUS 0.47, 0.56.*

## 14. Engineering practices
- **Forward compatibility**: logic in Ridge Core; thin adapters; stable APIs; no script-generated node
  trees for anything critical; a tested Blender + Bonsai + QGIS combination; tests on each upgrade.
- **Tests** (Built): three suites (core, QGIS headless, Blender via the `bpy` module, with a stand-in
  for Bonsai); real-data tests on the RDG site; every reported bug gets a regression test first
  (core 72, QGIS 35, Blender 40 at 0.6.3; core 137, QGIS 61, Blender 53 at 0.8.1). Since 0.8.0 every
  suite also runs **without RDG's data**: `tools/make_sample_site.py` writes a made-up site with the
  file names the tests look for, at an invented place, and CI runs the core, QGIS and Blender suites on it.
- **Working rules**: `CONTRIBUTING.md` holds the one list of rules that protect the user's data
  (`CLAUDE.md` points to it); the working principles are §2.1 here. Keep the two panels in sync;
  plain-words status text; ask before big design changes; keep this document and the decision log
  current.
- **Never silent** (0.8.0): a handler that carries on after an error must record it with
  `ridge_core.log.caught(error, "what was being done")`; both panels' Copy diagnostics include
  those lines, and a lint rule (ruff S110, S112) rejects a handler that only passes.
- **Dependencies**: Blender uses Bonsai's IfcOpenShell; the QGIS installer adds matching versions;
  compiled libraries are bundled per platform in the Blender extension.
- **Performance target**: a typical project opens in 15–30 s on a work laptop (met: 9 s in Blender
  with Bonsai on the 470-acre file). Measurements in §16.
- **Undo** (Built 0.53): the IFC recorded all the time and cut into named steps (`history.py`); in QGIS its own
  arrows, in Blender joined to Blender's Undo (off by default, §9.3).
- **Licensing** (16 Dec 2026, Fen): GPL-3.0-or-later for all of Ridge, core and plugins (`LICENSE`; attribution and
  third-party licences in `NOTICE`). Nothing built on it can be closed.
  Internal first, structured for open-source release. Dependencies chosen for compatible licences
  (PythonCDT MPL-2.0 rather than Triangle).
- **Code review for clutter** (requested 261113): remove mechanisms superseded by later fixes. Done
  in part; remaining items in §18.

### 14.1 Diagnostics

Each panel's **Copy diagnostics**, and everything noted in the log, is also written to `Ridge Files/Diagnostics/
<person> (<app> on <computer>) - <ifc>.txt` (`log.follow`, `team.diagnostics_file`); entries older than a day are
dropped. Blender's includes each step's seconds for the last update of the view (`stage.TIMES`). When Fen
reports a fault, ask for the file: it says more than a description can.

**What the file says by itself** (0.56.3, `diagnostics.py`; Fen 261213: "I wonder if those diagnostics files can
be really robust so you get lots of info"), one line each, only when the thing happens:

- **at each opening**: Ridge's version, the app and its version, the computer's system, the file format, the
  terrain mode, and what is in the project (phases, states, operations by kind, plants, hardscape, buildings);
- **at each Refresh**: what it did, the phase and state, the tiles written, and each operation's seconds, with
  whether it was worked out or replayed; in Blender also every step of the view's seconds;
- **for a retaining wall as it is graded**: its length, what it retains, where it met a base, how much it moved
  the terrain's points and how far from itself;
- **in Blender, after every update of the view** (`stage._check`): what Check the view looks for in the scene, a
  tenth of a second. A fault is written once, with the switches as they were, and once more when the view is
  right again. The full Check the view (forty random changes) stays a button;
- **in QGIS**: which layers were left as drawn because edits were waiting for Refresh.

Nothing here may fail an opening or a Refresh: a failure is said in the log and nothing more.

*History: by-version §5.9c (0.35).*

## 15. Build phases and status

| Phase | Scope | Status |
|---|---|---|
| 1 | Interoperability and states: Core, both plugins, terrain, a simple pad, GIS context, plants, states, merge-on-save | **Done** (0.1–0.3) |
| 1+ (added) | Large DEMs, point clouds, mesh objects, earthworks, contours, accuracy zones, phases, TIN operations, shared panel | **Done** (0.2–0.6.3) |
| 2 | Armatures and grading: design document first, then Bezier armatures, profiles, corridor engine as terrain operations, earthworks per armature | **Done** (0.8.6–0.18; refined since) |
| 3 | Collaboration: git behind plain actions, save modes, conflict presentation, update channels | **Partial** (Working Together and conflicts 0.21; git planned) |
| 4 | Planting: species library, tiers and fallback, Deep Tree/Botaniq display, growth, seasons | **Done** (0.13–0.25) |
| 5 | Hardscape, design drawings, eject | **Partial** (hardscape 0.12, assemblies and section drawings 0.26–0.30, Structures 0.33, the DXF export 0.41; plan drawings and the rest of eject planned) |
| 5+ (added) | Soils, carbon, Clearing, Ridge Points, the linework hub | **Done** (0.27–0.33) |
| 6+ | Federation, detailed scheduling, LandXML, hosted web viewer, IFCX, drafting environment | Planned |

Phase 1 acceptance tests: QGIS → Bonsai → QGIS without loss; a move in one app appears in the other;
Shapefile round trip; states created, toggled and promoted in both apps with Base standard elsewhere;
concurrent saves merge — all covered by the suites. Passing an IDS check awaits the IDS (§5.1).

## 16. Performance reference (RDG 470-acre site)

| Measure | History |
|---|---|
| IFC size | 1.49 GB (full resolution, 0.1) → 158 MB (0.25 ft verified, 0.2) → ~30 MB (zones, 0.6.1, RDG file) |
| Blender open (Bonsai) | 3–5 min plain Bonsai (0.1) → 45 s → 9 s (zones, 0.6.1) |
| Blender pad edit | 12 s (0.4) → 25–30 s (0.5, before zones) → ~10 s inside the property, 20–25 s when grading grows the project area (0.6.2) |
| Blender reload after QGIS edits | 1–2 min (0.5) → 15 s (0.6.1); in-place reload in 0.6.3 to be measured |
| QGIS pad edit | 15 s (0.4.1) → 5 s (0.5) → ~12 s for two pads (0.6.1) |
| QGIS save | 28 s (0.5) → 6 s (0.6.1) |
| Save with coordinates to 0.001 | 43 s → 14 s (0.5) |

**0.8.1, Site C project (27 MB; two TINs, three pads), measured headless on a Linux server**
(QGIS 3.34, Blender's 5.2 module; RDG's Mac will differ in absolute numbers):

| Action | 0.8.0 | 0.8.1 | What changed |
|---|---|---|---|
| QGIS Refresh, pads switched off | 19.3 s + 2.3 s redraw | 2.4 s + 2.1 s redraw | Contour layer updated in one transaction (11 s); recovery copy throttled (2.4 s); TIN not re-run (1.6 s) |
| QGIS Refresh, survey TIN switched on | 19.9 s | 5.8 s | The same, and the faster sampler |
| Blender Refresh, pads switched off | 11.3 s | 4.3 s | Recovery copy throttled (2.9 s); TIN not re-run; faster sampler |
| Blender Save | 9.1 s | 6.8 s | No recovery copy just before a save |
| Core regrade alone, pads switched off | 3.6 s | 0.9 s | |
| Core regrade alone, survey TIN | 8.1 s | 2.1 s (0.02 s when remembered) | |

What is left in a Blender Refresh is spread thin: writing changed tiles into the IFC (IfcOpenShell's
per-entity overhead) and redrawing. The next step is a live preview that regrades in memory and
writes tiles only at Save (§18).

Next targets: QGIS redraw after a refresh (2 s), Blender reload in Bonsai mode, growth of the project area.

## 17. Flags: issues to watch

*The open ones are tracked as GitHub issues (labels `watch`, `bug`, `needs Fen`; the archive's #49 to #64 on 16 Dec 2026, copied to `RDG-coop/ridge`).
This section keeps the detail.*

| Flag | Concern and mitigation |
|---|---|
| An Alignment's standard IFC curve at a hairpin (0.51; mended 0.52) | IfcOpenShell's `create_by_pi_method` rounds some hairpin corners the long way round (a left turn of 166° as a right turn of 194°), ending away from the next segment (IFC's `CurveContinuous`). `stations.mend_arcs` turns such an arc the other way after every write, and in files already written; one it cannot mend is said in the log. Worth reporting to IfcOpenShell with Site A' Pickleball Path corner (in `core/tests/test_stations.py`). |
| Undo: what could not be tested without a window (0.53) | Blender's real Undo and Redo run headless and are what the tests press. Not reachable there: the timer that runs `undo.settle` a moment after an Undo (the tests call it), Undo while in Edit Mode (Blender's own edit-mode undo, which Ridge leaves alone), Undo during a background Refresh (said in the panel, the file untouched), and the two arrow buttons' own timer (`undo._later`). Advanced, Testing, "Ridge joins Blender's Undo" switches it off. Not undone, by design: a saved file, a DXF, the office library, anything QGIS did (each app's history is its own session's). |
| The QGIS panel's refresh (0.48 review C5; 0.52) | A list's plain options form is kept when what it shows is the same (`RidgeList._options_key`); a form holding lists or a preview of its own is still built again. Refresh on Site A 0.42–0.87 s to 0.40–0.76 s by tab: the forms were less of it than the first review thought. What is left is spread thin (`tidy_closed_boxes` 0.07 s, the pending-edits count). The panel can be pictured headless (`QWidget.grab`): every tab's picture was the same before and after the change. |
| States in non-visual tools | Iteration-only elements may appear in takeoffs, schedules, clash checks or IDS checks elsewhere. Mitigated by keeping them out of the spatial structure and flattening for deliverables; software that rebuilds IFC on save may drop state data (IDS will detect). |
| Alternative state storage | Overlay files per state, git branches, duplicate grouped elements: kept as fallbacks. |
| Phases in other software | IfcTasks and per-element assignments are standard, but how other tools show Ridge's phase/state combination is untested. |
| Undo and the viewport, unseen by tests (0.50) | Headless tests cannot press Ctrl+Z or draw with EEVEE. 0.50's Undo handling and colored cuts are tested as far as that allows; Advanced › Testing › Check the view runs the checks in the real window. Ask for its result with any report of the view misbehaving. |
| The ground moves the terrain's seam skirts (0.33.3) | `ground_view._skirts_inside` raises the terrain mesh's skirt points to the ground's underside: what is worked out from the terrain changes the terrain (principle 7). Measured stable in 0.50 and left; the cleaner answer is short fixed skirts made with the terrain. |
| A state's copy of an operation is whole (0.9) | What Base gains after a state changed an operation (a station, a moved point) does not reach the state. Decided 261211 (Fen): kept so; see §18 "A state's copy of an operation stays whole". |
| Names change at Refresh (0.48 review) | CAD layers, rail previews, stations and walls are made again beside their old objects and come back as `.001`, then swap back. Anything found by name is exposed (`linestyle._SOURCE`, a cut copy's source). |
| Carbon figures (0.28) | A trial. Sasaki's figures are for making a material (A1 to A3) and are licensed non-commercial; which of their rows each Ridge material counts as is Ridge's judgement (`carbon.SOURCE_ROW`); the earth moved is taken as the larger of cut and fill. The readout's check for changes reads every hardscape's and Planting Area's settings on each look: unmeasured on a large project. |
| Bonsai reload in place (0.6.3) | New: Ridge removes Bonsai's objects and reloads into the same file; watch for leftovers or duplicates in real Bonsai. |
| Bonsai mode at scale | Hybrid loading needs continued real-world timing. |
| TIN at DEM resolution | Breaks are honoured to the DEM cell size (~1.15 ft), not exactly; exact TIN tiles are possible later if needed. |
| Contours along valley and ridge lines | Addressed in 0.7.0 by Civil 3D's Minimize flat areas (§5.7): 90 % within 0.58 ft on Site C. A few short stray pieces remain where widely spaced contours leave large flat bays; watch on new data. |
| Lidar model defaults | Kept exactly (EPSG:3585 in, project CRS out, × 3.28084, SMRF 1 / 1.25 / 0.15 / 0.5 / 18, 1 ft rasters). The state model's thinning radius couldn't be read from the model file, so thinning isn't done; say if it's needed. |
| QGIS without PDAL | QGIS builds without the PDAL provider can't open .laz layers; Ridge's tools run PDAL themselves, but write COPC (.copc.laz) when QGIS should open the result. |
| Point cloud plugin's contract (0.32) | Built against made-up files of the contract's v4 proposal (walls, roofs, openings); GitHub's CONTRACT.md was still v1 (trees) on 261206. Ridge reads versions 1 to 4 and says plainly when a file is newer. Check against a real `<site>_pcc.gpkg` when the plugin's team sends one. |
| Buildings in Bonsai (0.32) | Bonsai draws the buildings after it loads the file again; Ridge hides Bonsai's objects of a demolished building. Untested in real Bonsai. |
| Analysis sections vs grid | Average end area differs from the exact grid where change starts or ends between sections (a few % at 10 ft); both are reported. |
| Second DEM | A phase can start from the project DEM or an earlier phase, not from another DEM file yet. |
| Zone settings in Blender | Terrain detail, property and project area are changed in QGIS; Blender shows them. |
| pydelatin on Intel Macs | No build exists; Blender on an Intel Mac can't rebuild terrain (QGIS can) and says so. An earlier macOS issue (97.7 % of tiles falling back) is handled by automatic orientation detection and a self-test in diagnostics. |
| Out-of-date phases | Later phases show stale terrain until refreshed; the file records it, but plain IFC viewers just see the last computed terrain. |
| Performance | QGIS grading (~12 s for two pads), QGIS save (~6 s), Blender reload (15 s) and project-area growth (20–25 s) are the current slow spots. |
| Heavy plant assets | Botaniq lagged Blender in testing; the tiered plant display (§5.11) is the planned answer. |
| Plain LAS/LAZ | Works but slow (streamed and thinned); COPC recommended. |
| Object rotation in iterations | Only position is stored per state for mesh elements. |
| Cross-file links | In a federated project, armature-to-output links are Ridge conventions others can't see. |
| Drawing interoperability | Other IFC software generally won't reproduce Bonsai drawings; drawings travel as PDF/DXF. |
| Design Drawings default | Bonsai as the drawing system is a working option, not final. |
| Where drafting lives | Open: QGIS, Bonsai or a drafting tool. Leading candidate Open CAD Studio (DWG/DXF native, IFCX since Nov 2026); needs an IFC 4.3/IFCX bridge. |
| Geometry library for grading | Open: IfcOpenShell's engine (very costly on dense TINs: ~19 KB/triangle with OpenCASCADE) vs Shapely and manifold3d; concerns: B-spline offsets at sharp corners, boolean speed on large terrain. |
| DWG output | Eject produces DXF; true DWG via acadrust later. |
| QGIS data provider | In-memory layers with reconciliation work well; a direct IFC provider is a later option. |
| Git LFS / survey file | Deferred while zones keep files small (~30 MB). |
| File format 3 (0.8.6) | Pads become Areas and operations get ids when a file is opened; Ridge 0.8.5 can't open the file afterwards: update both plugins together. |
| File format 2 (0.8.0) | Files are upgraded when opened and Ridge 0.7.0 can't open them afterwards: update both plugins together. The file being replaced by the first 0.8 save is kept as a backup. |
| Recovery copy cost | Writing the IFC to the cache takes about as long as a save (Site C, 27 MB: about 3 s here). Since 0.8.1 at most once every five minutes and never before a save; a preference in both apps. |
| Recovery from another app's session | The recovery offer can't tell a crashed session from one still open in the other app; restoring is refused only when the project file has changed. If Ridge is open elsewhere with unsaved work, choose "not now". |
| Object types in Blender | Objects with the same type name and mesh now share one IFC type. Verified in the core and Blender suites; watch linked duplicates and asset-library objects in real use. |
| DEM missing during a rebuild | **Decided 261119 (0.8.1): a rebuild is refused** until the DEM is located (§8). Before, terrain was rebuilt from the simplified copy in the IFC; on Site C that changed cut from 257 to 19 yd³. Display still falls back to the IFC copy, and says so. |
| Cut and fill colours in Blender's Solid view | **Fixed 0.8.2** (RDG report 0.8.0 and 261120: only the pads' solids showed). Solid view draws each face in its material's plain viewport colour and never reads colour attributes. The terrain now carries both: the per-vertex `CutFill` colours (smooth, read by the material's nodes in Material Preview and Rendered view) and a band number per face (`CutFillBand`) that picks one of 13 banded materials whose viewport colour Solid view draws. No viewport setting is changed. In Solid view the colours step in bands of half a foot; the smooth gradient is in Material Preview. Not seen on screen by the author (headless): on RDG's file 115,000 terrain faces outside the pads now carry a cut or fill material. |
| Recovery copy interval (0.8.1) | A copy is written at most every five minutes of Refreshes, so a crash can lose up to that much refreshed work. |
| Unit names (PJS001) | buildingSMART's validator flags "square / cubic US survey foot" (its non-binding table has only the international foot). Kept on purpose (RDG 261120): the names are right. |
| Blender list columns | Not resizable: Blender's lists would have to be drawn by hand. |
| New project in Blender | Projects are made in QGIS (GIS libraries); Blender's New icon says so. |
| Context layer off the terrain | A context layer with no outline on the terrain gets no object in Blender, with no message. |
| Splines in one Blender object (0.8.6) | Blender's splines can't carry an id, so Ridge tells the Areas (and Linears) in their object apart after an edit by order and nearest shape (`ridge_core.bundles`). Moving a spline very far in one edit, while also deleting another, can make it count as deleted and new (same shape, new id). |
| Rail preview while editing (0.8.8) | QGIS follows a reshaped line every 1.5 s; Blender after each change outside Edit Mode (a curve's points are read back when you leave Edit Mode). Target line sides use the ground at the nearest point of the line. |
| Exact meshes at tile edges (0.8.8) | Tile edge points are kept (so neighbours meet), so a base crossing a tile edge has a row of points there, all on the design. |
| Terrain display in QGIS (0.8.7) | QGIS draws the terrain as a raster, so the Grid / Triangles choice per zone is Blender's only; the zone tolerances, buffer and outlines are in both. 0.9.0: the same holds for Terrain Precision's Draft tolerances. |
| Background Refresh in Bonsai mode (0.9.0) | In Blender the terrain is worked out in a thread while Ridge's panel shows only the progress and its buttons wait (nothing of Ridge reads the IFC meanwhile). In Bonsai mode Bonsai reads the same IFC, so it is off unless switched on in the preferences ("Also in Bonsai mode (experimental)"). QGIS has run Refresh as a background task since 0.6; its panel is locked meanwhile, the map is not. |
| Blender memory per project opened (0.9.1) | Each project opened in one Blender session keeps about 70 MB after it is closed (found when the real-data Blender suite ran out of memory; the suite is run in two halves meanwhile). 0.9.1 lets go of the IFC model and Ridge's caches on close; what still holds the rest is not found yet. |
| Rail preview Rough (0.9.0) | Rough takes the ground at the base edge and once where that reaches: on ground that turns (a bank beyond a flat) it can be well off; Precise is a fraction of a second per operation. |
| Draft grading (0.9.0) | Only the rails differ (twice the DEM cell, fewer halvings); TINs, cut and fill and the base are the same as Exact. Rezoning per mode was not done: 23–32 s on Site C. |
| Hidden Areas and Linears (0.8.7) | The eye hides a line in this app only (a view setting): hidden lines are left out of Blender's curve objects and drawn invisible in QGIS, and never taken for deleted ones. |
| Linear heights in QGIS (0.8.6) | QGIS gives a new vertex Z = 0; Ridge reads 0 as "no height" (the terrain's, or the old line's there). A Linear really at elevation 0 can't be typed in QGIS. |
| QGIS suite in CI | **Running since 0.8.4** (official `qgis/qgis:ltr` image; the tag first written didn't exist). A stuck test fails after 5 minutes with its stack; a message box in a test never waits for a click. |
| Panel tests on QGIS 3.34 | **Fixed 0.8.4**: the abort came from a panel one test made and never closed, which reacted to a later test's project. Every panel a test makes is now closed when it ends; the suite runs in one process again. |
| Linked drawings need LibreDWG (0.19) | A DWG is read with LibreDWG's `dwgread` on each computer that reads it again (as the LandFX import). Without it, the last copy in the IFC shows and the panel says the drawing couldn't be read. Drawings in another coordinate system are placed with pyproj (QGIS has it; Blender then needs the copy QGIS made, or a shift by hand). |
| Grease Pencil lines (0.19) | Styled lines are the curves plus Grease Pencil strokes made by a Geometry Nodes modifier (`Ridge line style`). Verified headless (the strokes and their width and material are there); how they look in Blender 5.3's viewport is to be confirmed by RDG. The curves stay, so nothing disappears if the strokes don't draw. |
| QGIS styles carried to Blender (0.19) | A layer's first symbol only (categorized and rule-based context styles give one look), except linked drawings, carried by category (one look per drawing layer). Dashes carry from simple lines in millimetres. Ridge's own contours keep their colours in Blender, not yet their widths. |
| Balance within box moves a lot of earth (0.19.3) | Smoothing the ground counts as cut and fill: on Fen's 261201 file a 700 by 650 ft box moved about 70,000 to 140,000 ft³ (mostly shaving the lidar's bumps) to net out a 5,000 ft³ imbalance. Fine for a pond or a small area; a large box regrades everything in it. Flat ground (under the gentlest slope) is reported, not prevented. |
| Slow panel actions are timed (0.20) | Fen 261202: an eye in QGIS lagged 5-10 s; on his file headless (with a map canvas) it takes 0.3 s and the map 0.1 s, so the lag is in his live QGIS. List actions over 0.5 s and map drawings over 1.5 s are noted in Copy diagnostics with where the time went; the eye no longer rebuilds the options below the list. |
| Blender's 3D Print Toolbox volume (0.20) | It shows cubic metres (Ridge's Blender scene is in metres, shown as feet) under a feet sign: 60.67 for 79.35 yd³. Ridge's Terrain Analysis section shows the selected solids' volume in the project's units. |
| Shared TIN arrays (0.20.1) | A terrain TIN is read from the file once and its arrays shared read-only: code that changes heights in place now fails loudly (copy first). A TIN changed in place in the file must call terrain.forget_surfaces (rounding coordinates on save does). |
| Drawing changes nothing (0.20.1) | Each state's terrain is resolved once while a view or the panel is drawn (terrain.viewing). Anything that edits the model during a redraw would be drawn from the view as it was; keep edits out of build_view, load_layers and refresh_ui. |
| Working Together on Drive (0.21) | Presence and logs ride Google Drive's sync: a minute or two late, never instant. Read-only is a recommendation (Edit anyway), not a lock. Conflicts keep theirs and set yours aside; Use mine copies yours back, with anything newer than the base made anew. Untested with real people on Drive. |
| A Blender open changes the House pad (0.21) | In tests, a project just opened in Blender already differs from the file in the House pad's shape and position, so another person's save touching it is a conflict. To look at. |
| Plant model files (0.21) | Plant models are packed (their pictures inside): 30 Botaniq kinds made 320 MB here without their pictures; with them, more. Kept beside the IFC on Drive. 0.33.1: written there only with Keep them in Ridge Files on, one file a model. |
| Ridge Files shared by IFCs (0.33.1) | Several IFCs in one folder share one "Ridge Files": People files carry the IFC's name, and each IFC's people are its own; Plant images and models are named by model, so two IFCs with a species of one name and different models would share its pictures. |
| Complex plants (0.21) | Botaniq's models average 115,000 triangles: 2,000 Complex plants are 229 M, far past a laptop's viewport; Complex is for a few dozen close up. Billboard 360 renders 8 views a kind the first time it's shown (about 5 s a kind). |
| Deep Tree models (0.21) | Their material is made for their own size and orientation (Y up): taken as a kind's model (scaled, turned Z up) they render wrong. Billboard 360 does the same trick from our own models. |

| Blender's pinwheel (0.22) | Measured headless with a stand-in for Bonsai (its thousands of collections simulated): panels now draw in a few milliseconds and look for edits once per change. Real Bonsai and Fen's other add-ons weren't available here: if a pause remains, Copy diagnostics lists any panel part slower than 0.25 s. |
| Plants by distance (0.22) | Levels change as the view moves (each plant whose band changed takes a new mesh, checked every twentieth of the Close by distance) and from the camera for a render. Without pictures a Billboard falls back to the Simple model, so the levels look alike until the pictures are made. |
| TIN nudging (0.22) | Only stretches lying along a higher line move (two or more points on it); lines that merely cross keep Civil 3D's crossing rule (averaged and noted). The downhill side comes from a plane fitted to the inputs within 200 nudges (10 ft); on flat ground the line moves to its right. |
| Plant kinds are species (0.23) | A file from before is regrouped when it opens: a kind named by its LandFX symbol becomes one kind per botanical name (Site B: 61 symbols, 65 species; LAFX-SHRB-ALPH-010-001 drew 7). Kinds named by hand, and kinds in a Planting Area's mix, keep their name. Each plant keeps its own LandFX symbol for the export back. |
| The plants list on large plans (0.23) | Site B (2,160 plants, 65 species) builds its list in about 0.6 s, as the flat list did: it works out each plant's status in the phase. Fine on a refresh; if it shows as a pause on every pick, the next step is to keep the counts between picks. |
| Billboards on large plans | **Eased 0.23.2**: 500 ms to 45 ms per view move on Site B (headless). What is left is Blender evaluating one constraint per plant. If it still stutters on Fen's Mac, turn them inside one shared node group per model (no constraints), keeping each plant its own object. Watch. |
| Speed in general | **0.24.0**: each element's properties are remembered and an unchanged Refresh redraws nothing (Site B, Blender: 22 s to 1 s). **Still open**: when something did change, the whole view is drawn again (a one-plant move: 6 s). Next: draw only the changed elements, starting with plants; `tin_view.build` redraws every TIN's inputs each time (1.5 s); lists ask for every plant's objects per row. |
| Soils (0.27) | The survey is a map at 1:12,000 to 1:24,000: a unit's line can be 50 ft off, and a unit holds other soils (listed). A test pit is the correction. Depths hang from the terrain a design is measured against: after an earlier phase's grading that is no longer the surveyed ground. Hardscape's excavation is sampled every foot. |
| Soil drawings (0.27) | Not seen on a screen. Blender's cuts coloured by horizon need Show cut and fill, and Solid view set to Attribute colour. The skirt follows the tiles' extent. QGIS's coloured cuts are squares a DEM cell, thinned beyond 150,000. Horizon colours are close to each other by design (Fen: dark brown to dark grey). |
| The section cut (0.27.2) | A face the plane passes through is drawn in onto the plane sideways, so its edge is as much too high or low as the ground falls across that face (inches on a 2 ft mesh). A plant standing on the line stays whole. With thousands of plants the switching off runs a quarter second after the line stops moving. Planting Areas are not cut. |
| AR files (0.26) | Fen 261210: the full-size USDZ showed only glimmers away from site (Apple's viewer stands it on its lowest point: 0.47's tabletop sizes and the float warning). Whether faces show from both sides and the terrain's colours come through is still to check on a device. A USDZ of Complex plants is far too heavy for a phone (the export says so over 500,000 triangles). Whether GAMMA AR and SiteVision draw an `IfcTriangulatedIrregularNetwork` terrain is unknown: if not, the terrain needs writing as a faceted body in the trimmed IFC. |
| Assemblies (0.26) | A hardscape's thickness changes when its assembly does, at the next Refresh (its excavation with it). The office table is whole-file: two people pushing at once, the last wins. Rings of two different assemblies that overlap are both counted. |
| Section drawing (0.26) | Plants are drawn as an ellipse on a stem at their size now, not their model's outline. A line that leaves the terrain draws a gap. One sheet size (17 × 11). |
| Billboards turned by Ridge (0.25) | Not seen on a screen yet. Watch that they keep up while orbiting (750 a look), face the camera in a rendered animation (`for_render` turns them before each frame), and that a file saved by 0.24 loses its constraints. |
| Seasons by material (0.25, experimental) | Hidden leaves are still drawn; Solid view fades evenly; Cycles is let through 64 see-through surfaces while rendering. Choose one way with Fen and remove the other. |
| Lighter Complex models (0.25) | Decimate thins models that are mostly leaf cards unevenly: judged by eye, not measured. |
| The plant model library on Google Drive (0.25) | Two people keeping the same model at once: the last one written wins (the files are whole, not merged). Large: about 15 MB a model. Botaniq is licensed: the folder stays on RDG's drives. |
| Plant display speed (0.25) | Every figure in the review is Ridge's and Blender's own work without a graphics card. Frames a second come from Measure plant display speed on a real machine. |
| Complex models given to a whole type (0.24.1) | One mesh copy per species. Watch the .blend's size and Blender's memory on a type with many species; sharing one mesh with a per-species scale is the alternative. |
| Office plant library (0.23) | A folder of four CSV tables on the shared drive, chosen once per computer (a settings file both apps share, never in the IFC). Two people saving the same table at once: the last save wins, the one before it kept in Backups/. Species are matched by botanical name, capitals, spaces and quote styles ignored. |
| The solid section cut (0.30) | Timed on a made-up terrain here (2 CPUs): 0.2 s for 0.5 million triangles, 0.9 s for 2 million, 1.6 s for 4 million; not yet on Site B in Blender itself. Above about a second a move, switch Exact cut off (the draft follows at once). The cut meshes carry their UVs, colours and materials over; anything else a material reads from the original object (not its mesh) would be lost on the copy. |
| A species' Profile (0.30) | Set when a model is given to it. A project whose species got their models before 0.30 has no profiles until each model is given again: sections draw the plain outline for its type meanwhile. |
| `Ridge_Plant.OwnValues` (0.29) | One JSON property a plant: two people changing different values of the same plant at once would conflict as one property. |
| Soil carbon (0.33) | A first version, to check with RDG's colleagues: the land cover mapping (food forest, rain gardens, mulched beds, green roofs, permeable paving, graded-not-planted are flagged in the panel), and the existing cover told from the map's carbon (the nearest table figure for the soil) and spread evenly over each soil unit. The map is streamed from the study's cloud bucket: not reachable from the build's test machine, so read there only from a made-up file; untested against the real bucket. |
| Ridge Points (0.33) | Built against the 0.7 sample (contract 5). Windows and doors wait for its `building_openings`. One object a tree in Blender (1,000 trees: 1,000 objects) is to watch on big sites. QGIS hides trees' points with a layer filter (`TreeID NOT IN (…)`): long for many trees; the test machine's QGIS can't open point clouds, so it is untested there. |
| .blend size (0.33) | Fen's .blend reached 2 GB. Not changed yet: what is saved in it is to be measured (the console lines were asked for) before anything stops being saved. |
| Section cut on Fen's Mac (0.33.2–0.33.3) | Fen 261207: "turned on, but nothings happening". Headless, on his own file, the cut works (exact and draft). Fixed what could cause it (the switch kept from the file before; Bonsai's touches read as moves) and the switch now says when a cut made nothing; if it happens again, his Copy diagnostics will say why. |
| Bonsai's copies (0.33.3) | Ridge hides Bonsai's copies of what it draws; they were hidden with the eye only (Alt+H brought them back) and a Linear's paving wasn't among them. Now switched off in viewports too. Fen's terrain showing whole over a cut (261207) is thought to be this; Copy diagnostics now lists any other large mesh showing. |
| Balance preview PDF (0.22) | Ridge's own PDF writer (Helvetica, no other fonts): text widths are estimated, so a right-aligned figure can sit a little off. |

| Cross-sections caret (0.34) | Built as a sub-section at the bottom of Terrain Operations (below the selected operation's Advanced), not inside the options above Advanced: to move if Fen meant the latter. Retaining walls are drawn in Hardscape + Structures; Terrain Operations' switch doesn't hide them yet. |
| Recipes from old cross-sections (0.34) | Their points are renamed (EdgeOfPath → EdgeOfBase, SwaleBottom/SwaleTop → a base and a shoulder): the same shape, but rails in the preview take the new names, and a Linear using one regrades once. The Swale preset's base is its 2 ft bottom (an Area's bench with it: 2 ft, was 8). |
| Drawings and Refresh (0.34) | A drawing's fingerprint is now its whole file's hash (a drawing is read again once after updating). Refresh reads again any linked drawing that changed (only opening did before). |

| Fen's Site B, 261207 (0.35) | Not settled: the upright "comb" pieces he sees along the two TIN operations' edges (First Grading, Garage Grading, both run in every IFC since 261206). Seen here too; whether they are the TINs' own edges meeting the ground without a slope, or seam skirts, is not pinned. The skirts can no longer stand above the terrain (0.35). The dark band along L1 with Hardscape off: not reproduced. |
| Context heights (0.36) | Only context brought in from 0.36 on keeps its heights (`SourceZ`); older context layers are plan only and say so in the TIN inputs form. A vertex added to a height-carrying context line in QGIS gets QGIS's default Z (0 unless set), which a TIN then reads as a missing height filled from its neighbours only if it is nan: check new vertices' Z. |
| Hardscape off and the terrain (0.36) | Off, the terrain is drawn whole: the paving's cut is a view-time hole, nothing in the IFC. The grading under a paving (its Linear or Area) is not undone by the switch. QGIS draws no such hole. |
| The comb pieces and color cuts on Fen's Mac (0.36) | Still not settled: his 261208 project's terrain was built from wrong TIN heights (above), so neither could be judged on it. To look at again on his next file. |
| The profile preview in Blender (0.37) | Drawn with `template_icon` from a preview image painted in Python; tested headless (the image and the panel's calls), not seen in a window here. If Blender refuses the painting while it draws the panel, it is painted a moment later (`_late`) and said in the log. |
| A section off and the numbers (0.37) | Left out of the HUD only. Reports, takeoff tables and the balance preview still count everything in the IFC. |
| A sharp bend on a ramp (0.38) | Inside one bend of a Linear that climbs steeply, the side slope still steps where the nearest edge place changes (0.8 ft in the switchback test's bend): the two places are too close along the edge to count as two legs. Smaller than the midline wall it sat beside; to look at with the slope set out from the bend itself. |
| Retaining walls and the Hardscape list (0.39) | Built as proposed (§5.9.1; its story: by-version §5.9g). A wall on both sides is two rows and one piece: a change on either changes both. A wall's settings differ along a Linear only by giving a station another cross-section; the row edits the first, and names the others. |
| A corner's fillet and older Ridge (0.39) | A vertex's fillet is kept in `Ridge_Stations` under the vertex's id. Ridge before 0.39 reads every entry there as a station, so a file with vertex fillets opened in 0.38 or older shows them as stations at the start of the line. |
| Where a station's fillet begins (0.39) | Reckoned along the line as drawn, not as rounded: a station number set within a rounded corner's length of a corner may fall on the other side of it. A vertex station is exact. |
| A taper past a station (0.39) | A piece tapers within the stretch before the next station (at either end of it). "On the other side" of a vertex, the wall running on past it, is done by giving the station an Offset along the line, not by a setting of the taper. To ask Fen whether a second distance (past the station) is wanted. |
| The tabs (0.40) | The picked tab is not kept between sessions (General at first). Blender's General still shows the Phase and State dropdowns with their buttons (the Ridge caret has them too). A fifth tab for views, analysis and time ("Noo") was discussed and left out: Section Views and Timeline are in General. |
| Sharp corners (0.41) | An outside corner sharper than 150° is cut off flat, not brought to a point. A corner's lines are mitred from the drawn points: a fillet smaller than a line's offset inside a corner still closes to a point there. |
| DXF export (0.41) | R12 carries no lineweights: the pen (colour) gives the weight through the office's plot style. Linetype patterns are in drawing units (set LTSCALE in CAD). Text is 2 ft tall on the ground. A thing with no phase of its own takes the exported phase's status. A path is told from other paving by its name (path, walk, trail, sidewalk). Plants: mature width, not the width at the phase's date. The layer table is kept as JSON on the project, not yet as IfcPresentationLayerAssignment. Not drawn yet: curbs, vines, the scan's trees apart, soil lines, contour labels, dimensions. |
| Stations over the line (0.42) | "Project to terrain" puts each vertex on the ground and runs straight between them: that is what an inherited stretch follows. After the last station the line returns to its own height at its end (a line from before 0.42: its last slope carries on). The derived IfcAlignment writes a profile over the line as straight grades between its stations. A vertex's own fillet can now only be set through a station at that vertex. |
| Not reproduced here (0.42) | Two of Fen's QGIS reports could not be made to happen without a window (the panel jumping to the top; the asterisk after Ctrl+S): the cause each most likely has is fixed and tested as a mechanism. The Blender tab row cannot be made wider than a panel's own margins. |
| Measured, not fixed (0.42) | Site A: a Blender save draws the view again when any property was written (14 s: `ground_view._stamp` includes every write), writes the IFC (3 s) and the .blend (8 s, 65 MB: the cloud's 2 million points are in it). Bonsai's own loading was not measured (not installed in the test environment). |
| The office CRS in Blender (0.43) | By the fit QGIS keeps at save (worst error said); a code set in Blender has no fit until the project is saved in QGIS: said, nothing written. |
| Work Area in QGIS (0.43) | A mask layer in the map's background colour: a basemap under Ridge's layers is covered outside it too. |
| Lib › Plants (0.43) | A plant's species is shown in Bio, not changed there; the base's outside fillet by vertex/station not built. |
| Station numbers in order (0.44) | S1, S2 … follow the order along the line, so they change when a station or vertex is added before them. The record keeps its old stored id (unused). |
| Work area as a solid cut (0.44) | With the work area on, the cut is always the exact one (the section's draft cut is not used). Lines of the linework hub are cut to its blocks; points, clouds and context still by the modifier. |
| Material pictures (0.44) | A picture is found in the office library's Materials folder (or as the full path chosen); on another computer without it the material shows its color, said in its options. QGIS fills hardscape with the color only. |
| Habitat pattern (0.47) | Worked out from the plants Ridge has (the scan's trees, planted ones by their growth), not from the point cloud's foliage layers; a wood the scan missed is not there. Built includes every grading base (a lawn graded by an Area counts as built). |
| Linked buildings (0.46) | Read from the architect's file each time Ridge draws (remembered while the file is unchanged); a very large model makes a redraw slow. Their file's map unit is read when given, else their model's own length unit. |
| Seams (0.46) | The gap is filled by the hull of the later one's facing edge brought across: two pieces meeting at a sharp angle may get a filled wedge wider than the gap itself. |
| Retaining Wall operation (0.45; how it meets the terrain built again in 0.54) | An operation lower in the list than the wall overwrites what the wall decided (said in the wall's options). The wall holds an operation back by its base alone: one whose base is more than 150 ft from the wall is not held back at all. From each point of the wall the ground runs square out to the first base met and stops (0.55; 0.54.0 took the base nearest each point of the ground up to 50 ft off, and ran across a path's slopes 20 to 40 ft from the wall). The first base may be far: up to 150 ft, with nothing said. Where the wall and the base's edge are not parallel the surface between them fans. Where the wall holds an operation back, the ground is graded again point by point, which is not to the last inch what the operation's own mesh (on its rails, coarser in Draft) gave: up to about 0.1 ft where the two meet at the edge of what the wall holds back. Not reproduced without a window (Fen 261212, 0.52): the terrain's surface gone after a contour switch until Draft/Exact was pressed; the ground open with a wall. Check the view found nothing wrong headless on his file, before and after 0.54. |
| Spot elevations (0.45) | Worked out each time they are drawn (a hardscape's top, else the finished grade); hundreds of spots on a big site would slow a redraw. |
| Several rows in Blender (0.39) | A dot per row, not Ctrl/Shift on the row itself (Blender gives an add-on no modifier state on a list click). Removing several rebuilds the view once per row. |
| The comb pieces on Fen's Mac (0.38) | Two causes found and fixed from his 261203 file by measurement (walls in the stored terrain at a tile's edge and between legs), without his screenshots to compare: to confirm on his next test. This supersedes the 0.36 row above. |
| QGIS checkboxes kept by their label (0.35) | `check/<label>` in the .qgz: a checkbox whose label changes starts from its default once. |

## 18. Deferred and future work

*Tracked as GitHub issues (label `future`; the archive's #49 to #64 on 16 Dec 2026, copied to `RDG-coop/ridge`). This section keeps the detail.*
Gathered from the conversation; dates are when each was raised (yymmdd).
- **Wetness Index: ground cover in its runoff weights** (261215, Fen: "it should ideally, but we'll have to roll that
  in when we have more control and understanding of the ground cover"). The Wetness Index (planned 0.65.0: SAGA's
  Wetness Index run from QGIS with a Weights grid Ridge makes; the soil-topographic index beside it) weights each
  cell by the share of the design storm that runs off it: hardscape by its paving (impervious, or permeable as
  soilcarbon reads it) and soils by their hydrologic soil group (from the horizons' Ksat and the depths to a
  restrictive layer and to water), as TR-55's curve numbers do. Ground cover (meadow, lawn, woods; Planting Areas
  and what they hold) also sets a curve number, and is left out until Ridge knows the ground cover well enough.
  When it is added: the cover per cell from the Planting Areas, a curve number per cover and soil group (TR-55's
  table, the office's own if it has one), and the weights worked out again when a Planting Area changes.
- **Wetness Index results kept out of the IFC** (proposed 261215): the IFC holds the analysis (its area, the design
  storm, which results to show); the rasters are worked out into Ridge's cache and drawn from there, as the cut and
  fill is; an Export GeoTIFF writes one beside the project on request.
- **Draw only what a terrain change touches** (261212, measured building 0.54). After any change to the terrain
  Blender draws the whole view again (`display.build_view`: 10 of 11 s on Site A in the sandbox, 8 to 10 s
  on Fen's Mac by his log), half of it the ground as a solid for the whole site (`ground_solid.build`, its
  underside, the clipping round the buildings), the rest every terrain object, the hardscape's cut, the lines and
  the context. One tile had changed. Not built: the ground's solid and the terrain's objects kept per tile and
  made again only where a tile changed (principle 15).
- **A state's copy of an operation stays whole** (decided 261211, Fen: "if any aspect of an alignment or object
  changes, that whole object gets shifted to the design state. Seems like micromanaging stations in that way
  would get too complex"). No station-by-station overlay. What follows from it: once a state has its own copy,
  Base's later changes to that operation do not reach the state. If that bites: a line in the operation's options,
  "this is the state's own copy", with a button to take Base's again (not built).
- **After the second review** (261211, docs/briefs/2026-12-11-claude-review-0.50.md): Ridge's actions and Blender's Undo
  (R1: decided 261212, joined to Blender's Undo, built in 0.53); a list described once for both apps (R2); the
  four very large files split by feature (R3); the first-draw costs (R6); Ridge's actions in QGIS's Processing
  toolbox (R8). R2, R3, R6 and R8 wait for Fen's go. Splitting large project files: decided against (261212).
- **After the review of 0.48** (261211): the QGIS panel rebuilt only where it changed (0.6 s a refresh now);
  pending edits from Blender's own list of what changed, not a walk of every object every 2 s; the four very large
  files split by feature; QGIS's work area with its own Inverted Polygons renderer; one register for what the
  Blender plugin remembers about the view (61 module-level stores; `stage.reset` clears them by name).
- **After 0.47** (261211): the ecology proposal's next steps: the species-group table (office library), edges in
  section and their softness, barriers from Linears and hardscape with a traffic setting, corridors and the network,
  the point cloud's cover by height band (a Ridge Points contract change).
- **After 0.46** (261211): stairs' landings, handrails and nosings; seams that blend two hardscapes' heights;
  a linked model moved by dragging it in Blender's view; its layers' colors.
- **After 0.45** (261210): spot elevations with a leader when they crowd; the overall limit of grading for the whole phase, not only the operations previewed.
- **After 0.44** (261210): tidying elements that no state shows (Fen's 8 hidden copies of L1); a first visit to a
  iteration in Blender still builds the ground's solid with its soils (about half of the 23 s on Site A);
  QGIS hardscape filled with a material's picture, not only its color.
- (Done: the cross-section lines at a tight bend, 0.36; the profile preview, 0.37; smaller triangles inside a
  Linear's loop, 0.38; several rows selected in Blender's lists, retaining walls under Hardscape, 0.39.)
- **Fillets and tapers, next** (0.39): a radius typed for several selected vertices at once; a taper that runs
  on past its station; removing several rows in Blender with one rebuild of the view.
- **A section's switch, further**: 0.37 leaves a switched-off section out of the HUD and shows the starting
  terrain with Terrain Operations off. Not yet: plants and hardscape set back on the starting ground while
  Operations is off (they stay at their graded heights), and the same switch for reports.
- **Cross-sections, next** (Fen 261207): a picture of the selected cross-section beside its settings; a wall's
  footing below grade; walls on Areas (only Linears have pieces); a jump from an operation's Cross-section dropdown
  to the list.
- **A grades table** (Fen 261207): every stretch of a Linear with its slope typed in one table (0.33.3 gives each
  station's slope in the list and one at a time below it); "hold the end" (a slope changed, the next one taking up
  the difference) as an option.

**From Fen 261206 (0.33)**
- Soil carbon: the food forest's own land cover ("lets map it later"); permeable paving and graded-not-planted
  resolved with RDG's colleagues; the existing cover from MassGIS's land cover itself rather than told from the
  carbon; the 0–30 cm and full-depth figures in the change; outside Massachusetts.
- Ridge Points: windows and doors (`building_openings`), the trees' species, picking a tree's points selecting its
  plant; trunks drawn in QGIS's 3D view.
- Structures: an architect's IFC brought in as a building (from a file), storeys above the ground.
- A smaller .blend (once measured).

**From Fen 261206 (the point cloud plugin, 0.32)**
- Inside walls (left out at Fen's word), storeys above the ground, chimneys and porches.
- Picking a building's part in the view selects the building in its list; the "check this" items clickable.
- Buildings in QGIS's 3D view; buildings standing on the graded ground rather than at the scan's ground height.
- The trees' species, when the plugin can tell them.

**From Fen 261205 (carbon, 0.28)**
- Carbon in the schedules and takeoffs (it is only in the HUD so far), and a panel for a project's own factors.
- What plants and soil take up: Sasaki's planting types (their Tables 1d nursery carbon, 1e and 5
  sequestration over 60 years by ecosystem) matched to Planting Areas and plant types.
- RDG's own soil carbon map, read with the soil horizons, for what grading and cuts release (0.33: SOCMA, §5.10e).
- Hauling distance, replacement cycles (both are columns in Sasaki's tables), choices within a
  material (concrete with less cement, recycled aggregate, hardwood).
- Which of the two HUDs is renamed.

**From Fen 261203 (after 0.22)**
- **From Fen 261205, agreed, not built in 0.30** (0.31 built (1) and (3); the rest stands): (1) assemblies: their layers as a real list (add, delete,
  reorder), icons in each row (edit, delete, save local, save office, duplicate), layers shown only while
  editing; Advanced below the assemblies in Hardscape; (2) one office library folder set in the top-level
  Advanced for plants, plant models, assemblies and carbon figures, the Office Plant Library caret gone, and
  Plant Visualization's two choices (make one locally, or pick from the office library by its icons);
  (3) (done after 0.30) the Scripts and Models Organizer in its own repository
  (github.com/fenjoh/models-scripts-organizer);
  (4) from the review: topsoil reused on site or imported, Sasaki's table kept in the office library, one
  declared list of display kinds.
- (built in 0.23.0) the plant browser and the RDG plant library. Not yet: a QGIS attribute-table view of
  the library (the CSV opens in Excel and comes back through Import a table instead), a type's row eye
  (hide all trees at once), a plant row's own eye.
- Office-wide As Planted Sizes and Growth Rates "for now"; a project's own exceptions later.
- A more robust office library than a shared folder (Fen: "Going forward we'll probably want a more robust
  system").

**Next, agreed with Fen 261123 (in this order, each its own version)**
- (built in 0.12.0) **Hardscape** (a section under Point Clouds): Linear and Area hardscape on the same
  stations, layer stacks (surface, base, subbase) as IfcPavement / IfcCourse / IfcKerb with real
  volumes; the terrain cut under it on by default (contours from the finished grade, the subgrade
  for volumes and Blender's mesh); a starter material library with textures sized in feet.
- 0.13 **Planting**: single plants Tree / Shrub / Perennial (a Type column); status as phase events
  (Existing, New, Kill, Remove); visual levels (2D plan, section/elevation, Simple, Complex). A
  Complex model is added in Blender from the scene (Botanique): made real, single user, wood and
  leaves kept as two parts (the wood alone is the dead plant), origin at the trunk's base,
  scaled to the type's height (Tree 30 ft, Shrub 6 ft, Perennial 2 ft; LandFX's mature height
  first), in a hidden plant library collection, every plant an instance; the simpler levels made
  from it. **Planting Areas**: Outline (in or out, with holes and an edge feather) or Painted (a
  fixed grid draped on the terrain, its weights in the IFC); Draft blades (4-sided, height, random
  turn and tilt) or Simple/Complex plant lists with a share and size variation each; plants per sq
  ft with a minimum spacing; locations chosen by Ridge Core from a seed (the same in both apps),
  instanced in Blender with Geometry Nodes; only the area is stored (counts go to the schedule);
  keep-clear of hardscape and canopies; status events like single plants. (Single plants' type,
  status and the LandFX DWG import built in 0.13.0; Planting Areas in 0.14.0; the complex models
  next.)
- 0.15 **Scripts/Models organizer** (QGIS only): the Processing Scripts and Models folders as
  lists (name, group, subfolder, editable); new and delete group / subfolder (warning when not
  empty); rename changes the shown name only; the file name shown and changeable in each item's
  options; each item's dependencies (Python libraries, scripts, the tools a model calls) listed,
  found or missing, with a count.

**How work is checked (agreed 261121, first thing next session)**
- Rounds were getting long (0.9.1: about two hours of a round was the full test suites: ~35–40 min a
  pass on RDG's data and the sample site, run three or four times). Agreed with Fen:
  1. **Quick checks while working**: only the tests of what is being changed (by file or marker);
     **the full suites once, before delivering** (and again only if that pass needed a fix).
  2. **Suites at the same time**: core, QGIS and Blender run in parallel by `tools/test.py`, and the
     Blender suite split into chunks in separate processes (which also keeps it under the memory
     limit: §17, Blender memory per project opened).
- Why it matters for the design: the core is shared, so a change in one place (a rail, a tile) can
  surface in the other app's drawing (0.9.1's Blender crash came from a core change to Sharp tiles).
  Object-oriented code keeps each change in one place; the end-to-end check is still the whole chain.
- Grading and terrain are the most tangled part (rails, meshes, tiles, comparisons, two apps' drawing);
  plants, their display and the profile database should be simpler rounds.

**Stations, profiles and cross-sections (261122; built in 0.10.0, §5.9a)**
- Not yet: per-station changes to a cross-section's values (a station picks one from the library);
  per-station side types (only the side slopes switch at a station; Sides stays the Linear's);
  a cross-section editor (presets and base width only); a cross slope's right side in the IFC def
  (the def records the left; Ridge_Profile.Points has both); "From terrain" grade points.
- **Blender profile view deferred** (Fen: "lets use whats readily available, and we can build out
  blender specific tools later. Please note this"): the vertical design is viewed in QGIS's own
  Elevation Profile for now.
- Tick and label spacing fixed at 25 / 100 ft (10 / 50 m); a setting if needed.
- An iteration's Linears get their IfcAlignment when that state is exported (only Base Linears in
  the working file).
- Fen expects to rework the Terrain Operations panel and station labels once he has used them.

**Open from 0.9.1 (261121)**
- QGIS: "'NoneType' object has no attribute 'path'" on Save, not reproduced. Guarded (a save keeps
  its project if QGIS clears its own meanwhile); the error box now carries the details for next time.
- Blender: about 70 MB kept per project opened in one session (§17).
- New project: simplifying the terrain tiles (`survey.simplify_block` and its accuracy check) is the
  rest of the time; Delatin holds Python's lock, so threads don't help: would need separate processes.
- Draft: what it changes is drawing (both apps), coarser rails, and no 3D cut and fill bodies;
  confirm with Fen's timings (Copy diagnostics: "last refresh") whether more is worth it.

**Terrain and grading**
- ~~Grading engine design document, then armatures and the corridor engine as operations (§5.9).~~
  First step done 0.8.6 (profiles, armatures, Areas, Linears). 261105
- Profiles varying along a Linear: cross-sections at stations (or set on a vertex, as RDG's earlier
  vertex-radius setup), blended by tag (IFC's `IfcSectionedSurface`). Asked 261120; after 0.8.6 is
  tested. **Design written 261121** with elevation by station (Civil 3D profile, PVIs, vertical
  curves): `docs/briefs/2026-11-21-claude-design-stations.md`, to discuss with Fen before building.
- ~~TopOfSlope rail with its own fillet and resample~~ (done 0.8.8). Rails edited by hand (drag a
  top of slope; Civil 3D's feature line editing). 261120
- Area options "drastically expanded" (RDG, 261120), to be specified separately.
- A Draft / Accurate mode for Refresh (RDG idea, 261121): Draft grades on a thinned DEM, Accurate
  rebuilds in full; its settings under a caret below it. Waiting on how 0.8.7's speed-ups feel.
- Bezier armatures (exact B-spline in the IFC, polyline derived), tools to edit armature heights
  (grades along a Linear), Points. 261120
- Walls as a break input (one line + top and bottom heights → two breaks). 261117
- Separate handling for contours, if wanted, as an option on TIN breaks. 261117
- Exact TIN tiles (breaks honoured exactly, not at DEM resolution). 261117
- A difference map between a TIN and its starting terrain (offered with the survey check; only the
  report is built). 261117
- Cumulative cut/fill against Existing beside the per-phase figures. 261117
- A second DEM as a phase's starting terrain (historic surveys). 261117
- Point clouds: ground extraction as a TIN input or new DEM, alignment to state lidar, change
  detection, linking scans to phases. 261109
- Project area drawn in Blender; zone settings editable in Blender. 261116
- Geometry Nodes terrain display and multi-resolution DEM reading (held: not needed at current
  sizes). 261114
- ~~Cuts voiding the terrain via IfcRelVoidsElement.~~ Done 0.8.5 (each cut voids the survey tile it cuts most). 261105
- Demolition and other cut/fill operation kinds in the operation list. 261117
- Suggestions for the lidar scripts (RDG to choose, 261118): read the scan's Z units from its CRS
  instead of a fixed 3.28084; write COPC always; one "Process Lidar" that picks the scan or state
  path from the file; keep the intermediate files on request.
- Merge Initial Map Set Process with New project (one "create new project"). 261118
- Property-only contours in QGIS (Blender has the toggle; QGIS needs a clip of the contour layers). 261118
- LandFX browser: the three-level Type › Botanical › Object accordion and per-object locks of RDG's
  Blender add-on (Ridge's list is Type › Botanical with per-type locks today). 261118
- Terrain analysis: an IFC record of results (quantities per band) if reviewers need it in the
  model; band solids in QGIS 3D. 261118
- A choice of default buffer around the property (0 today; 25 ft suggested). 261116

**Planting**: species library and Library chunk; representation tiers (plan/elevation symbols, proxy,
Deep Tree, Botaniq); seasons (261117); growth and succession; open plant schema (bSDD/IFCX); LandFX
return path (261105).

**Hardscape and objects**: IfcCourse/IfcPavement/IfcKerb with thickness; embodied carbon; object
rotation per state; QGIS groups by object for hardscape/entourage (261110).

**Drawings and drafting**: Bonsai drawings and sheets; QGIS annotation authoring; QGIS CAD-style
drafting aids (command line, snapping, offsets, layout manager: from the vision document); drafting
environment (Open CAD Studio); DWG.

**Analysis** (from the vision document): sun/shade, slope, water-sheeting/flow; Mega-polis and
Whitebox as references, not dependencies.

**Collaboration and delivery**: git automation and save modes; GitHub repository and plugin update
channels (261110); hosted view-only web model on each Share (access control first; 261106);
live multi-user model (shared database); eject to QGIS/DXF; federation; IDS and the feature
registry; undo integration; LandXML/stakeout for surveyors.

**Scheduling**: detailed phasing (planting waves, maintenance, succession) on IFC work schedules.

**From the 0.8.0 review (261119), not done**: an IDS file from `ridge_core.profile`; standard
predefined types where they fit (IfcAnnotation SURVEY for point cloud surveys, CONTOURLINE for
contour breaks); element kinds recorded in `ObjectType` everywhere instead of `RidgeKind` in each
property set; the row-level panel description (each row's controls described once, so the two
renderers become generic); the plugins' remaining broad `except Exception` handlers that report
to the user but could name narrower errors; licence files before any public release; metric
defaults (not needed: RDG works in feet); a timed autosave (decided against: it would pause the
app; the recovery copy after Refresh replaces it).

**Performance, next** (261119): a live preview that regrades in memory and writes tiles to the
IFC only at Save; remembering operation results across sessions (in the cache) so the first
Refresh after opening is also quick; QGIS redraw after a refresh.

**From RDG's test of 0.8.0 (261119)**: a custom TIN edge from a layer is built (0.8.2: "Add TIN
boundary…", polygons and closed lines). Open: layer visibility shared
between the two apps (today separate by an earlier decision; within Blender the lists now follow
the outliner's collections too).

**Housekeeping**: remaining clutter audit (QGIS mesh-terrain fallback, duplicate style-memory paths,
old-layout migration code, two fingerprint methods, leftover hole flags, Reconnect buttons vs
auto-open); performance targets (§16); IFCX tracking.

**From Fen 261201 (0.19)**: texts of linked drawings in Blender (QGIS labels them); a drawing's
layers placed in QGIS's own layer order; Ridge's contours drawn with width in Blender. A dashed
drawing layer is one Blender curve per dash (L-KEY-MAP on Fen's Site A plan: 228,048 splines): to be
drawn as one line with a dash pattern when it shows to be slow.

**From Fen 261202 (0.20)**: Balance within box: the gentlest slope only reported, not held (a hard
minimum needs a direction to drain: toward a point or edge, the old ground's fall, or a drawn flow
line; to ask Fen); more wild cards (a bowl, terraces) if the four tries leave strategies unseen.
Multi-select in Blender's lists (Blender's lists select one item: checkboxes would be needed). The
file foundation Fen agreed to (261202, §11): (1) "saved elsewhere" notice with one-click Reload; (2)
local version history (Save Version, History, Restore) on dulwich (git in Python, nothing to
install), (3) sharing between people, with a Drive-hosted history as the first route (each person
writes only their own files in it, so Drive's sync never meets two writers of one file).

**From Fen 261202 (0.20.1)**: the project area drawn automatically round terrain operations by default (today it grows to cover each operation's reach at Refresh and never shrinks). (Built in 0.21: the project area follows the operations; the plant levels, colours, dead stages, growth curve and plan symbols.) Later: a sapling model that hands over to the grown tree; Complex plants close to the eye and simpler ones farther (by distance); Deep Tree models taken as they are (their own orientation); a per-kind growth curve; git history (local, then GitHub) from the People logs. A linked drawing's layers drawn for each phase kept (today a switch back redraws the layers on ground the other phase changed). The last of a phase switch's time: the cut and fill colours (compare.depths, ~0.5 s), seamless normals (~0.8 s) and the lists (~0.7 s), on Fen's file headless.
