# Outside review of Ridge 0.102.0 (20 Dec 2026): structure before more parties join

- **Date**: 2026-12-20
- **Author**: fenjoh, with Claude (an outside instance, not the maintainers')
- **Pull request**: none (review only: no code was changed)
- **Ridge version it starts from**: 0.102.0, commit `374708c` (main)

For Fen and the maintainers' instance. The matching brief for Ridge Points is in its own repository
(`docs/briefs/2026-12-20-fenjoh-outside-review-0.8.7.8.md`); work items there are numbered P1 to P6, here R1 to R9.

## Asked for

Fen: "Every so often I pull out to another instance ... to do a review. I'm curious to get your outside input,
generally from your overall perspective, and also from angles of performance, object oriented / solid architecture.
We'll be working on this project with multiple parties soon so I want to make sure the architecture is set up
cleanly, and well delineated": the interface standards, terrain management, the engine that gives the terrain depth
(soils, snow), the engines that cut the terrain into work areas, sections and plans, "that the way trees and plants
are handled is efficient for the handling of thousands of trees, that the interface is clearly laid out and no
significant features or options are missing". And: "I'll take your recommendations, and have the other instance
build the recommendations ... I'm open to pushback".

## How to read this

Each finding says how it was established:

- **Measured**: run here, on Ridge Core alone, on made-up projects (two-core Linux, Python 3.13, IfcOpenShell
  0.9.0). Fen's Mac will differ; the proportions are what matter.
- **Scanned**: counted from the source by a script (imports, sizes of classes and functions, handlers). An import
  inside a function counts as a dependency.
- **Read**: seen in the code, not run.

Nothing here was seen in a window. Neither app was run.

## Summary

The foundations are right and the engines are sound: one IFC as the record, the DEM as terrain truth, operations
in list order with fingerprinted replay, the declared profile, one panel description, the one-way handoff from
Ridge Points. What is not yet ready for several parties is the structure between the modules.

1. **No automated checks on a pull request** (read). The test jobs were taken out of the workflow on 16 Dec.
2. **Ridge Core has no layers** (scanned): 72 of 127 modules import each other in one loop.
3. **`HostSession` and the two plugins carry too much** (scanned): 582 methods; the plugins hold 57,000 lines
   against the core's 70,000. Two people on different features meet in `panel.py`, `hostsession.py`, `dock.py`
   and `lists.py`.
4. **Ridge does not know Ridge Points' current labelled-cloud names** (read; to be tried on a real run).
5. **A plant costs 29 IFC entities and one object in each app** (measured). Nothing is quadratic; each is dear.
6. **Soils, snow, water and paving share no model; Work Areas, Plans and Sections share no model** (read).

One piece of pushback on pace: 0.82 to 0.102 were built between 16 and 20 Dec, with Wind next. Each is a vertical
through the same shared files. R1 to R5 before Wind will cost less than after.

## What was run

| Check | Result |
|---|---|
| Core suite (`pytest core/tests`, two workers) | 733 passed, 97 skipped, 5 failed, in 4 min 48 s |
| The 5 failures | This machine's: 4 in `test_082_core.py` want `RIDGE_SITE_DATA` (they fail where the others skip); 1 in `test_landfx_dwg.py` wants `ezdxf` |
| A dependency scan of `core/src/ridge_core` | One strongly connected component of 72 modules (and `swmm` with `water`); 682 imports inside functions, 207 at module top |
| Plants bench (below) | Linear in the number of plants |
| QGIS suite, Blender suite, either app | Not run |

## Findings

### 1. Structure (scanned, read)

- **The core is one knot.** `project` can reach `panel`; `terrain` can reach `hardscape`. The loop is hidden by
  imports placed inside functions. Fan-out: `hostsession` 94 modules, `panel` 66, `cadexport` 29.
- **`HostSession`**: 582 methods through 12 mixins in one 7,252-line file. The mixins share one `self`; 19 places
  test for an attribute with `hasattr` or `getattr`. Most methods forward two lines to a feature module.
- **The plugins are not thin**: QGIS 22,759 lines, Blender 34,377. `RidgeDock` is 6,461 lines and 267 methods
  (`_arrange_sections` 849 lines); Blender's `props.register` is 798 lines, `display._build_view` 436.
- **The registry stops at the engine.** `kinds.py` makes a new operation one class. A new list, drawn layer or panel
  section still needs edits in `panel.py`, `hostsession.py`, `dock.py`, `lists.py`, `props.py` and `ui.py`.
- **Remembered state is scattered**: 63 module-level stores, 43 keys made with `id(project)` or the like.
  `regrade.LAST_FINISH` is one: an id can be used again after a project is let go.
- **Records are untyped JSON**: 60 core modules write JSON strings into properties and read them with `.get`.
  The profile checks a property's name, not what is inside it.
- **Caught errors pass tests**: 167 `except Exception` in the core, 621 in the plugins. Right in the field; in a
  test a `TypeError` that was caught and logged is a pass.
- No type checker runs.

### 2. The interface standard (read)

- `panel.py` (6,543 lines) is three things: the layout, every feature's fields, and view logic
  (`station_dialog`, `earthworks_table`).
- **The standard list covers 6 of about 40 lists** (`listkinds`: Plans, Work Areas, Sections, Ponds, Seasons,
  Textures). The rest go by the list's key: Blender's `lists.py` tests `key == "…"` 241 times; QGIS has 36 small
  provider classes, inside `dock.py`.
- `panel.LIST_STANDARD` is five sentences that the tests hold lists to; the behaviour itself is written per app.
- **What the panel lacks**, read from the description: a Check project command (`tools/validate_ifc.py` and the
  profile exist; nothing in the panel runs them); Help has no manual, changelog or shortcuts; General holds eight
  sections (Point Clouds reads as Geo; Exports and Import as their own); the Interface section declares no rows;
  units and the coordinate system have no section of their own; nothing for utilities and drainage pipes,
  irrigation, lighting or cost (each may be out of scope: Fen's call).

### 3. Terrain (read)

The regrade is the strongest part and the model for the rest: `OperationKind` (`signature`, `reach`, `apply`),
`RegradeRun`, the chained fingerprint, replay.

- **Post passes are outside it.** `_compute` calls `pavinghold.apply`, `_hardscape_breaks` and `finish.apply` by
  name, and `_hardscape_breaks` names `wallop`. None is replayed.
- **The IFC is the working store for derived tiles.** ARCHITECTURE §16 says what is left of a Refresh is writing
  tiles into the IFC and redrawing; §18 and STATUS already propose regrading in memory and keeping results on disk.
- **Eight meshes, Draft and Exact, three or more ways to finish graded ground**: each pair is a path to keep
  working.
- `wallop.Shape` is 817 lines, `_tile_with_breaks` 230.

### 4. Depth and cuts (read)

- `ground_solid.py` and `soils.Ground` are careful, pure and well guarded (`edges_open`, `upright_gaps`).
- Snow is a raster built on `water.ground`; water its own surface; paving from `assemblies`. Each consumer names
  each provider: `sectionviews.cut` names hardscape, ground rings and plants; Blender's cut lists snow, water,
  hardscape and walls by kind (`section_solid.CAPPED`).
- `workarea.py` and `plans.py` keep near-identical JSON records on the project; Sections are elements with a class.
  The clip volumes (`plan_blocks`, `work_area_blocks`, `_section_blocks`) are built in Blender's
  `section_solid.py`, so QGIS cannot share them.
- `stage.update` is the right shape (one routine, one order); its dozen module-level stores are emptied by name.

### 5. Plants (measured)

An empty project, ten species, Ridge Core alone:

| Step | 2,000 plants | 10,000 plants |
|---|---|---|
| `place_plants` | 2.6 s | 15.8 s |
| IFC entities written per plant | 29 | 29 |
| File size | 3.5 MB | 17.9 MB |
| `status_in` for every plant (once a draw) | 0.17 s | 0.85 s |
| `states.visible` and `position` for every plant | 0.16 s | 0.88 s |
| `redrape`, every plant moves | 0.9 s | 8.4 s |
| `redrape`, none moves | 0.10 s | 0.70 s |

The 29: a placement, two mapped representations with their own transforms and eight directions, a property set of
five values, a phase assignment. Read, not measured:

- `redrape` samples one point a call and moves one plant a call.
- `status_in` works out the phase chain, the first phase and the clearings' removals again for every plant.
- `plants.plants()` asks every geographic element its predefined type at each of its 19 calls.
- Blender: one object a plant, four custom properties set on each at every draw, billboards turned one by one.
  Planting Areas are instanced by Geometry Nodes; single plants are not.
- QGIS: each plant's outline and symbol lines are WKT text in two fields, parsed by three geometry-generator
  expressions at every map draw; every feature is built again at every redraw to find the layer unchanged.

### 6. Ridge Points' files (read)

- `fromscan.CLOUD_SUFFIXES` is `_points.copc.laz`, `_pcc.copc.laz`. Since Ridge Points 0.8.7.5 the clouds are
  `<site>_airborne_classified.copc.laz`, `<source>_classified.copc.laz` and `<code>_scan_final.copc.laz`. No Ridge
  module names them, so as read `labelled_clouds` finds none for a current run (Show scanned trees as Points, the
  trees' points left out of the cloud).
- `fromscan.WHERE` finds the GeoPackage by seven folder-and-pattern pairs.
- Ridge's tests read `fromscan_sample.py`, a file Ridge writes itself.

### 7. Working together (read)

- The maintainers' builds go straight to `main`; at this pace a contributor's branch is stale within hours.
- 97 test files are named for a version (`test_079_core.py` … ), not a subject.
- `ARCHITECTURE.md` (2,749 lines): the summary says "where it stands (0.60.0)"; §14 lists Undo as planned (built
  0.53); §4.1 lists about 20 of 127 modules; §5.8c, §5.9.5c and §5.9.5d are each numbered twice.
- `core/pyproject.toml` says version 0.0.1 and four dependencies; the tests also need PythonCDT, pydelatin, laspy,
  tifffile and ezdxf. `CODEOWNERS` is one line.

## The work, in order

Each is its own build or pull request with its own brief, changes no behaviour unless it says so, and is proven by
the suites as they are and the quiet Refresh tests. None is to be mixed into a feature build.

**R1. Checks on pull requests.** *Small. Fen: the account's spending limit.*
- The core suite, `ruff` and `tools/check_docs.py` on Linux only (under five minutes), or a self-hosted runner;
  the QGIS suite in its container as before. Blender and the Mac stay with the maintainers' full run.
- A strict mode for `log.caught`, on in all three suites: `TypeError`, `AttributeError`, `KeyError` and `NameError`
  are raised again unless the test says it expects one.
- The four tests of `test_082_core.py` skip without the site, as the others do.
- Done when: a pull request that breaks a core test shows red without anyone running anything.

**R2. Ridge Points' files, read as they are now.** *Small, then medium with P1 to P3.*
- Now: `labelled_clouds` knows the names since 0.8.7.5; tried on a real run on Fen's machine.
- With contract 6 (P1, P2): read the outputs list in `run_info` and stop guessing names; accept any minor of a
  major Ridge knows; `WHERE` and the suffixes stay for older files only.
- With P3: the core suite reads Ridge Points' own golden GeoPackage beside `fromscan_sample.py`.
- Done when: a file from the current Ridge Points shows its trees as Points in both apps, and a renamed output
  needs no change in Ridge.

**R3. The layer rule.** *Medium, staged.*
- Four layers, each importing only downward: kernel (`project`, `units`, `pset_cache`, `profile`, `kinds`,
  `history`, `states`, `phases`, `log`, `progress`); terrain (`survey`, `terrain`, `zones`, `sampling`, `tin`,
  `operations`, `regrade`, `finish`, `earthworks`); features (grading, hardscape, plants, soils, water, snow,
  structures: each registers its kinds); presentation (`panel`, `listkinds`, `hostsession`, `report`, exports).
- A test (import-linter, or forty lines over the AST) with today's violations as an allowed list that may only
  shrink. In-function imports count.
- Done when: the test is in the core suite and a new upward import fails it.

**R4. The standard list, finished; `panel.py` a package.** *Large, a few lists at a time.*
- `LIST_STANDARD` becomes a base class holding the behaviour (several rows, the top eye, the bin's one question);
  every list a provider; a list that differs overrides a method. Blender's `key ==` branches go as each moves.
- `panel/` : layout, texts, and each feature's fields beside the feature, registered.
- Where a field's type, range, unit and tip are enough, the Blender property and the Qt widget are made from
  `panel.FIELDS`; hand-written code stays for "slot:" rows.
- Done when: adding a list is one class in the core and at most one small class per app.

**R5. The session composed.** *Large, one mixin at a time.*
- Each mixin becomes a service beside its feature (`session.plants`, `session.soils`, `session.cad` …) given the
  project and the open state. `HostSession` keeps the project, state, phase, the changed flag, Undo's steps and
  Refresh. `dock.py` and `lists.py` are split along the same providers.
- Module-level stores move onto the project, the session or one stage object, so letting go needs no list.
- Done when: `hostsession.py` imports the kernel and terrain layers only.

**R6. Plants.** *Medium. The stand is a file format change: Fen first (principle 10).*
- Quick: `redrape` in one array call, writing only those that moved; `status_in`'s chain, first phase and
  clearings worked out once a draw; `plants()` remembered until an edit; QGIS's symbols as real geometry (an
  outline layer and a lines layer, or one symbol a species sized by a field). Each with a test that counts the work.
- Then **a stand**: one element holding many trees as a table (place, height, spread, species, TreeID, status).
  Ridge Points' trees come in as stands; a tree someone changes is promoted to a plant, and the stand notes that it
  left. Blender: one point mesh instanced by Geometry Nodes; QGIS: one point layer sized by a field. Snow, solar
  clearing, sections and habitat read places as arrays from both through one function.
- Done when: 10,000 scanned trees open, Refresh and redraw within a time Fen sets, measured in both apps.

**R7. The regrade's passes and its store.** *Small, then medium.*
- A pass (paving's hold, the hardscape's break lines, the finish) is a registered kind with its own key, replayed
  like an operation; the wall's exception is the pass's own.
- Operation results kept on disk (as STATUS proposes); then tiles written into the IFC at Save, not at Refresh.
- Once the wall bench and Site A have chosen, the meshes and finishes that lost are taken out.
- `wallop.Shape` split into the wall's geometry and the cutting of tiles, measured on the wall bench.

**R8. One cut, one stack of layers.** *Medium. Before Wind.*
- `ViewCut` in the core: one record store, and its convex blocks as planes. Work Area, Plan and Section are three
  small kinds of it. Each app applies a list of blocks; Blender's bisect and caps stay in Blender.
- A **stratum**: a named layer with a top and a bottom at any point, a material and a key. Horizons, fill, paving
  courses, the water table, standing water and snow register, ordered from the sky down. The section, the ground's
  solid, the cuts' colours and the reports ask the registry. The ground's raster moves out of `water.py`.

**R9. As files are touched.**
- Tests named for their subject. `ARCHITECTURE.md` split: the principles and rules (§2), the layers and what may
  import what, the extension points (how to add an operation, a list, a stratum, a drawer); the rest is reference.
- A small dataclass per JSON record (`from_json`, `to_json`). `pyright`, basic, on changed core files.
- Every test dependency declared, so one command gives a working environment. Owners per area in `CODEOWNERS`.
- In the panel: Check project; Help's manual, changelog and shortcuts; a home for what General holds.

After R5, a fresh instance repeats the dependency scan and the plants bench and compares.

## Decisions

Proposed, for Fen. None is made by this brief.

- **Against rule 1 of `AGENTS.md` as it stands**: the maintainers' builds go through pull requests with the same
  checks as everyone's (R1), at a rhythm contributors can plan round. Why: at 20 versions in five days, others'
  branches conflict in the shared files daily. Turned down: leaving it, with contributors rebasing.
- **Touches "The IFC is the one source of truth"** (Settled): R7 keeps derived tiles in memory and a cache between
  Saves. The authored data (operations) stays in the IFC at every step, and a saved file is whole. Fen to say
  whether that reading holds.
- **A stand of trees** (R6) is a new element kind and a file format change. Turned down for now: instancing in the
  apps alone, which leaves the 29 entities a tree in the file.
- **Structure before Wind**: R1 to R5, and R8, before the next vertical.
- Supports, does not reopen: "All logic in Ridge Core; the plugins are thin. The panel is described once."

## Tested

Run: the core suite and the two scripts above (the scan, the bench), on made-up projects only.

**Not tested**: the QGIS and Blender suites; either app's window; a Mac; any real site; a real Ridge Points run
(finding 6 is read from both repositories' code); the apps' own drawing time for many plants. Not reviewed in
depth: Undo and `history.py`, merge on save, the retaining wall's method, the DXF export, and whether the water,
snow and carbon methods are right.

## Open

- Fen: is the account's limit lifted, or is a self-hosted runner the way (R1)?
- Fen: may unedited scanned trees live as one stand, or must every tree be its own plant in the IFC (R6)?
- Fen: which panel gaps are wanted, and which are out of scope (finding 2)?
- The maintainers' instance: does `labelled_clouds` find a current run's clouds some other way that this reading
  missed (finding 6)?
- The scan and the bench are short scripts, not in the repository; say if they should be added under `tools/`.
