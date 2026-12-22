# The 0.8.0 foundation pass: what changed, why, and how to build on it

19 Nov 2026 (261119). Written by the reviewer (Claude Fable 5.2) for whoever works on Ridge next:
Fen, his colleagues, and the Claude model he develops with day to day.

Fen asked for an outside review of Ridge 0.7.0 before building many more features on it, with the
goals and working principles of `docs/ARCHITECTURE.md` §2 as the measure. The review found the
design sound and the big decisions right. It also found six places where the foundation would not
carry what is planned: more features, colleagues working at the same time, and possibly a public
release. This pass fixed those. No feature was removed and no design decision reversed without
Fen's agreement; the decisions are in the architecture document's change log (Appendix A, 261119).

This document is about **the reasoning and the patterns**. For what the system is, read
`docs/ARCHITECTURE.md`; for the rules, `CONTRIBUTING.md`.

## 1. The ideas behind the changes

Six ideas explain almost everything that changed. When you add something, check it against them.

### 1.1 Declare each sort of thing once

In 0.7.0 pads, TINs, plants, objects, point clouds and analyses each repeated the same steps by
hand (create, find, phase, state), and the code that needed to tell them apart tested IFC classes
and property sets inline: `phases.carries_forward`, the regrade's `if kind == PAD … elif kind ==
TIN`, the panel's options. Adding a corridor would have meant editing the middle of the regrade,
the change detection, the area-growing step and the panel, and getting all four to agree.

Now each sort of element is an `ElementKind` (`ridge_core/kinds.py`), registered by the module
that owns it, and a terrain operation is an `OperationKind` that answers four questions itself:
what affects the terrain (`signature`), how far it can reach (`reach`), how it changes the terrain
(`apply`), and what the panel shows (`options`, `set_option`). `regrade.py` runs whatever is
registered. `core/tests/test_kinds.py` defines a new operation kind inside the test and shows the
regrade, the fingerprints, cut and fill and the panel all pick it up.

This is the first step of the feature registry the architecture document planned (§4.2), built
now because the grading engine is the next feature and it is exactly a new operation kind.

### 1.2 Store things so two people's work merges

Ridge merges saves entity by entity (ifcmerge): changes to different entities merge, two changes
to the same value conflict. 0.7.0 kept the phase list, the state registry and every state's
regrade fingerprint as single JSON texts on the IfcProject, and each element's overrides as one
JSON text. So two people who each added an iteration, **or only pressed Refresh**, changed the
same value, and the second save was refused. This was reproduced on 0.7.0 with real ifcmerge
(`test_two_people_each_add_an_iteration_and_refresh` fails there and passes now).

The fix is a rule, now in `CONTRIBUTING.md`: **never keep a list of independent things in one
value on a shared entity.** Give each thing its own entity or its own property:

| Thing | 0.7.0 | 0.8.0 |
|---|---|---|
| Phase | A row in JSON on the IfcProject, mirrored as an IfcTask | The IfcTask is the record (`Ridge_Phase` on it) |
| Design state | A row in JSON on the IfcProject | An IfcGroup of its own (`Ridge_State` on it) |
| Regrade fingerprint | All states in one JSON on the IfcProject | On each state's own group |
| An element's overrides | One JSON for all states | One property per state |

This also serves "standard IFC first": other software now sees phases and states by name. And it
removed a second copy of the truth: the tasks used to mirror the JSON, and a mirror can disagree.

Writing the merge test found a second, separate problem: when two people each give an element its
first property set of some name, the merge rightly keeps both, and code that looks a set up by
name sees only one. `merge.consolidate_psets` joins them after a merge, and reports a real
conflict (the same property with two values) instead of hiding it.

What did **not** need changing, contrary to the first review note: the list order
(`Ridge_ListOrder`) is already one property per list and is only written when someone reorders
that list. It was left alone.

### 1.3 One implementation for what both apps must do the same way

Each app's session had its own copy of the state methods (switch, new iteration, promote,
flatten), and they had drifted in small ways. `HostSession` (`ridge_core/hostsession.py`) is now
the base class of both; a host supplies only `show()` (redraw) and `has_pending_edits()`.
Creating a new project moved from the QGIS plugin into the core
(`ridge_core/intake/newproject.py`), where the rule "logic goes in Ridge Core" always said it
belonged. The object options (Kind, Follow ground) are described once in `panel.py` instead of
once per app.

A correction to the review's first report: it said Promote marked the file as changed in Blender
but not in QGIS. That was true of the session method (used by scripts and tests) but **not of the
QGIS panel**, which set the flag itself in its own copy of the promote steps. So there was no
user-visible bug, only duplicated code; the panel now calls the shared method.

### 1.4 Use IFC's own categories, without making it a chore

Everything in Entourage used to be the generic `IfcFurnishingElement` and everything in Hardscape
`IfcBuildingElementProxy`, each object carrying its own mesh and a text label for its "type".
Now an object has a **kind** from a short list (`ridge_core/objectkinds.py`), and the kind sets an
existing IFC 4.3 class: a sign is an `IfcSign`, a fence an `IfcRailing` (FENCE), a stone an
`IfcGeographicElement`. Ridge guesses the kind from the name, "Other" is always acceptable, and
nothing is required: Fen's condition was a good balance, not an onerous form. Geometry lives on
an IFC type and is shared by identical objects, as plants already did.

Every class and enumeration value in the list is checked against the IFC schema in a test, so the
list can't name something IFC doesn't have. That is the general lesson: **when you claim
something about the IFC standard, check it against the schema in code** (`ifcopenshell`'s schema
objects), not from memory.

The same idea produced `ridge_core/profile.py`: every `Ridge_*` property declared in one table
(type, meaning, authored or derived), with the tests failing if the code writes one that isn't
declared. It exports as standard IFC property set templates and is the starting point for the IDS.

### 1.5 The user's work is never at risk, and nothing fails silently

- **Saving** wrote straight over the only copy of the project. It now writes beside it and swaps
  the file in when complete, and keeps the version it replaces as a backup.
- **Recovery.** Fen asked for something like Blender's autosave without the app stopping every
  few minutes. Measured: writing the IFC blocks the app even from a background thread (about 3 s
  for the 27 MB Site C file). So the recovery copy is written **after each Refresh**, when the
  person is already waiting, never on a timer. It is offered back only if the project file is
  still exactly the version that work was based on, so recovering can never overwrite a
  colleague's save; otherwise the app says so and leaves the copy alone.
- **Handled errors.** About 27 handlers swallowed any error with `pass` (or `continue`, or
  returning nothing). Each now records what happened with `ridge_core.log.caught(error, "…")`, both
  panels' Copy diagnostics include those lines, and lint (ruff S110, S112) rejects a handler that
  only passes. A handler may still carry on; it may not carry on silently.
- **Nothing about one computer in the file.** 0.7.0 wrote the DEM's full path, account name
  included, into the IFC. Now only a relative path, a file name and a fingerprint travel with the
  file; where the file was last found on this computer is remembered in the Ridge cache
  (`ridge_core/sources.py`). A moved file is found by name and verified by fingerprint, and a
  different file with the same name is refused.

### 1.6 Tests anyone can run

43 of 98 core tests and every Blender test were skipped without RDG's private site data, and CI
ran none of the QGIS suite. `tools/make_sample_site.py` writes a made-up site with the same file
names, CRS and location, and CI now runs all three suites on it.

It paid for itself at once. The made-up site exposed two bugs the real data had been hiding:

- **A GIS field called "id" lost its values.** IfcOpenShell's `get_pset` adds its own `"id"`
  entry to what it returns, replacing a property of that name. RDG's layers have empty `id`
  fields, so the round-trip test passed. `"id"` is the default first field of a new QGIS layer.
  Use `RidgeProject.pset_values()` wherever property names are not Ridge's own.
- **An empty terrain block crashed the whole app** (a segmentation fault inside pydelatin).
  `survey.simplify_block` now refuses it in words.

The lesson: real data is necessary but not sufficient. Data that differs from the real site finds
different bugs.

## 2. How to add things now

### A new terrain operation (corridor, wall, swale)

1. Write the element's authoring functions in its own module (create, edit, read), using
   `project.new_element(...)` and `project.set_pset(...)`.
2. In that module, subclass `kinds.OperationKind`: set `key`, `label`, `pset`; implement
   `signature`, `reach`, `apply`, `options`, `set_option`; decorate with `@kinds.register`.
   `tin.TinOperation` and `pads.PadOperation` are the two examples; `test_kinds.RaiseOperation` is
   the smallest possible one.
3. Add the module's name to `kinds.BUILTIN`, its option fields to `panel.FIELDS[key]`, and its
   properties to `profile.py`.
4. In `apply`, read tiles with `run.before(key)` and put changed ones back with
   `run.replace(key, tin, source=element)`; pass `source` to have cut and fill recorded for it.
   Raise `kinds.OperationError` with a plain-words message when it can't be built: the regrade
   shows it on that operation and runs the rest.

Nothing in `regrade.py`, `operations.py`, `phases.py` or either app needs to change for the
terrain to be right. Each app still needs to draw and edit the new element's own geometry.

### A new property

Write it with `project.set_pset`, declare it in `profile.py`, and say whether it is authored or
derived. If it is one of many independent things, give each its own property or entity (§1.2).

### A new object kind

One line in `objectkinds.OBJECT_KINDS`: key, label, IFC class, predefined type, and the words in a
name that suggest it. The test checks the class and type against the schema. Both apps' dropdowns
follow.

### Something that must be the same in both apps

Put it on `HostSession` (behaviour) or in `panel.py` (what is shown). If you find yourself writing
the same method in `qgis/ridge_qgis/session.py` and `blender/ridge_blender/session.py`, stop.

### Remembering something about the model

`project.cached(key, build)` and `project.forget(key)`. Don't hang attributes on the project from
another module; replacing the model (a merge, a reload) must forget everything, and it only can
if it knows what was remembered.

### An error you want to carry on from

    try:
        restore_view()
    except Exception as e:      # narrow it where the cause is known
        log.caught(e, "restoring the 3D view")

If the person needs to know, tell them as well. If nothing can sensibly continue, let it raise.

### A change to how something is stored in the IFC

Raise `project.FORMAT_VERSION`, add a step to `RidgeProject.upgrade()` that is safe to run twice,
and add a test that writes the old form and opens it (see `test_objects.py` and
`test_sources.py` for the pattern). Hide the storage behind one class or module, as
`states.StateRegistry` does, so the next change touches one place.

## 3. What was verified, and how

- **Golden rebuild.** Fen's Site C project (two TINs and a pad) was opened, upgraded and
  fully rebuilt after each stage. All 75 changed tiles came out identical to the ones in his
  0.7.0 file every time, and cut and fill stayed at 257 yd³ and 148 yd³. His floodplain storage
  analysis, rerun on the upgraded file, reproduced his exported table exactly. This check caught
  one bug in the new code that every test suite had passed: with a point cloud in the project, the
  DEM's fingerprint check was comparing against the cloud's, the DEM was "not found", and the
  rebuild quietly used the simplified terrain in the IFC (19 yd³ of cut instead of 257). It is
  fixed and has a test, and a Refresh that rebuilds without the DEM now says so. **Keep this kind
  of whole-project check**: it sees what unit tests can't.
- **Core suite**: 127 tests. 117 pass with RDG's own sample site and equally with the made-up sample
  site; the other 10 need the barn scan, the LandFX sheets or PDAL, which were not available. With
  no data at all, 83 pass and 44 skip. (0.7.0: 98 tests, 86 passing with that site.)
- **QGIS suite**: 61 tests on QGIS 3.34, each in its own process (see §4): 57 pass, 4 skipped (PDAL
  and lidar samples), the same as 0.7.0 run the same way.
- **Blender suite**: 52 tests on Blender's 5.2 Python module: 51 pass, 1 skipped, both with a fixture
  written by 0.7.0 (so every test also exercises the file upgrade) and with one built from the
  made-up site. (0.7.0: 51 tests, 50 passing, 1 skipped.)
- **Merging**: with ifcmerge built from source, including the new two-people test, which fails on
  0.7.0.
- **IFC validity**: IfcOpenShell's schema validation with EXPRESS rules passes on the sample
  projects built in the tests, including the new object classes and the property set templates.
- **Regression tests reproduce first**: the two-people merge test, the "id" field test and the
  empty-block test were each run against the unchanged 0.7.0 code and fail there.

## 4. What was not verified, and what is not done

Be straight with Fen about these; he tests on his Mac and should know where to look.

- **Nothing was run on macOS, in QGIS 4, in Blender 5.3 or with real Bonsai.** The suites ran on
  Linux with QGIS 3.34, Blender's 5.2 Python module and the stand-in for Bonsai. The new dialogs
  and buttons (Kind dropdowns, Locate DEM, Collect files, the recovery prompts, the vertical datum
  field, the recovery preference) were exercised only as far as the headless tests reach; nobody
  has clicked them.
- **Bonsai mode.** The file upgrade runs on Bonsai's in-memory model, and changing an object's
  kind changes its IFC class in place. Ridge's objects are kept out of Bonsai, so this should be
  invisible to it, but it has only been tested against the stand-in.
- **The QGIS job in CI** was written without being run (it guesses the container tag). Check it on
  the first push.
- **Recovery** can't tell a crashed session from one still open in the other app (§17 flag).
- **A missing DEM still doesn't stop a rebuild.** By an earlier design decision (and an existing
  test), terrain is then rebuilt from the simplified copy in the IFC. On Site C that changed
  cut from 257 to 19 yd³. 0.8.0 makes it visible (the panel's DEM line, Locate DEM…, and a note on
  the Refresh result) but does not change the decision. Whether a rebuild should refuse instead is
  Fen's call.
- **A context layer with no outline on the terrain gets no object in Blender**, and nothing says
  so (seen when the made-up site's parcel lay wholly outside the work area). Not changed.
- **Not done from the review**: an IDS file; standard predefined types for annotations (SURVEY,
  CONTOURLINE); kinds recorded in `ObjectType` everywhere; a row-level panel description; licence
  files; the many remaining broad `except Exception` handlers that do report but could be
  narrower. All are listed in ARCHITECTURE §18.
- **Old names still work on purpose**: `pads.regrade`, `pads.stale`, `project._set_pset`,
  `operations._record`. The tests still use some of them, which proves the old names keep
  working; new code should use `regrade.regrade`, `regrade.stale`, `project.set_pset`,
  `operations.record`.

## 5. Costs Fen should know about

- **File format 2.** Files upgrade when opened and 0.7.0 can't open them afterwards. Install both
  plugins together. The file replaced by the first 0.8 save is kept as a backup in the cache.
- **Refresh is slower by one IFC write** (the recovery copy): about 3 s on Site C in this test
  environment. It has its own progress text and can be switched off in each app's settings.
- **"Boulder" in Entourage is now an `IfcGeographicElement`**, and so on for each recognised
  name. Anything unrecognised stays exactly as before.

## 6. Addendum: 0.8.1, after Fen's first test (same day)

Fen tested 0.8.0 on his Mac and asked for the regrade to be "super snappy", an emergency way
out of the plugin, and several fixes. What is worth learning from it:

- **Measure before optimising.** The request was about the regrade. A profile on his file showed
  the regrade was 3.6 s of a 19 s QGIS Refresh; 11 s was the contour layer being rewritten one
  line at a time (each line deleted while the layer was still being read, each change written
  to disk on its own). One transaction fixed it. The rest came from not doing work at all:
  an operation whose inputs didn't change is replayed from memory (`regrade._compute`), and the
  recovery copy is throttled.
- **How results are remembered.** What an operation produces depends only on the terrain it
  starts from and its own signature, so the key is a chain: the starting terrain's fingerprint,
  then each operation above it, then itself. Anything an operation does besides replacing tiles
  must go through the run (`run.record`, `run.also`) so a replay does it too. A new
  `OperationKind` gets this for free if it keeps to `run.before` / `run.replace`.
- **Faster must mean identical here.** Tiles are compared by content hash, so the rewritten
  sampler had to give the same bits as the old one. `test_sampling.py` keeps the old algorithm
  as the reference, and the Site C rebuild confirms it on real data.
- **A hash that differs is not a shape that differs.** A coordinate on a rounding boundary hashed
  differently after a round trip through Blender's single-precision numbers, so a large rock
  looked edited every time the project opened. Compare with a tolerance (`objects.same_mesh`)
  before believing a changed hash.
- **My own 0.8.0 cost him time**: the recovery copy on every Refresh (about 3 s) and, by mistake,
  one more just before every Blender save. When you add a safety feature, measure what it costs
  in the action people repeat most.
- **Emergency export** (`ridge_core/eject.py`): he proposed converting everything and wiping the
  IFC. The IFC was kept, because it is the open-standard record, and the export is a copy. It is
  core-only on purpose: an escape that needs the plugin is no use when the plugin is the problem.
- **Not solved**: cut and fill colours not showing in Blender's Solid view. The colours are on the
  mesh (checked on his file: about 38,000 coloured vertices beyond the pads), so it is a viewport
  display question, and changing someone's viewport settings is a design decision for Fen.
  Don't guess at fixes for display problems you can't see; say what you checked and ask.

## 7. Addendum: 0.8.2, after Fen's test of 0.8.1 (20 Nov 2026)

- **The Blender cut and fill bug, and what it teaches.** In 0.8.1 this was left as "not solved"
  with a guess that it was a viewport question. Fen reported it again as a major issue. The
  cause: the terrain's colours were a mesh colour attribute, read only by a material's nodes.
  Blender's Solid view (where he works) draws each face in its material's plain viewport colour
  and never reads attributes; the pads' solids are separate objects with plain material colours,
  which is why only they showed. The fix puts the colours where every viewport mode looks:
  `display._cut_fill_colours` also stores a band number per face, and
  `display.apply_terrain_material` gives the mesh the banded materials (`cut_fill_materials`) and
  each face its band. The test (`test_cut_and_fill_shows_in_solid_view`) reads what Solid view
  would draw: the face's material's `diffuse_color`. **Pattern:** when something is "there but not
  visible", write the test against what the screen reads, not against the data you stored. The
  old test checked the attribute and passed for three versions while the user saw grey.
- **A request to rename a button was really a missing feature.** "Rename Add inputs from layers
  to Add TIN boundary" came with an earlier question: where do I set a custom exterior curve? The
  button added breaks and spots too, so a rename would have mislabelled it. It became two buttons;
  the new one accepts closed lines as well as polygons (`tin.as_boundary`,
  `session.add_tin_boundary`). Button labels live in the operation kind's `options()` in the core,
  so both apps got them at once.
- **The panel split** was one edit to `panel.SECTIONS` plus a panel class in Blender; the tests
  that compare both apps' sections with the description caught the Blender side straight away.
  Extensions parent their Blender panels to `ui.TOOLS_PANEL` and their own steps to their main
  panel.
- **The report** now gets its contours from `analysis.GroundGrid` (the ending terrain sampled over
  the whole area and contoured with the existing `terrain.contour_segments`), not from the
  cut/fill grids, which only cover changed tiles. Section numbers come from one place
  (`AnalysisReport.numbered`) so the plan, the pages and QGIS's layer agree.
- **0.8.3, "there should be zero overlap, right?"** Fen saw the same red area on two band plans
  and read it as a bug. The numbers were right (each band holds only its slice of a cut column),
  but the drawing hid that: any cell with a hundredth of a foot in a band was solid red. Answer
  the question first, in plain words with one worked example, then offer options; he chose
  shading by thickness plus a sentence on the page. When a correct result looks wrong to the
  person who knows the site, treat the drawing as the bug.
