# Review of Ridge 0.48.0 (11 Dec 2026)

For Fen and the core developer instance. Review only: no code was changed. Commit reviewed: `d310750`
(main, "Merge pull request #36 from fenjoh/build-0.48").

Asked for: architecture, efficiency, stability, clarity, against ARCHITECTURE §2 and §2.1; hardest on the
terrain with thickness and soils, section cuts, the work area, and the soil horizons coloured on cut and
fill; general speed; and any better ideas.

## How to read this

Each finding says how it was established:

- **Measured**: run here, headless, on Site A (`site-a.ifc`, the 2024 DEM and the
  2015 lidar), or by the test suites.
- **Read**: seen in the code, not run.
- **Likely**: the code and outside documentation point to it, but it needs a live Blender window to
  confirm, which this sandbox does not have.

Timings are from a two-core sandbox with no graphics card. Fen's Mac will be faster; the proportions are
what matter.

## Summary

1. **Every Refresh and every Save in Blender adds a stray wall to the IFC** on any project with a
   retaining wall (measured). The same root makes a Refresh with nothing changed redraw everything.
2. **The soil colours on cuts use more per-point data than Blender's EEVEE viewport accepts** on Site
   A (likely). This is the best single explanation for that feature misbehaving in Material Preview.
3. **Ridge does not handle Blender's Undo** (read). After Ctrl+Z the scene goes back and Ridge's own
   memory of what it drew does not. This fits "works, then is broken" within a session.
4. **Headless, the ground stage is sound**: 100 random switch changes on Site A, checked after each,
   never left the scene in a wrong state (measured). What is unstable is therefore most likely where
   Ridge meets a live Blender: Undo, the viewport engine, events while drawing.
5. **Speed**: three specific things account for most of the waiting in Blender (the solid ground rebuilt
   too often and too heavy, every line re-made on every switch, the no-change Refresh). All measured.
6. **GitHub's automatic checks have not run at all** for at least the last 100 attempts: a billing limit
   on the account (measured). And the Blender suite needs about 4 GB a process, so the full run is killed
   for memory on a machine like this one.

## What was run

| Check | Result |
|---|---|
| Core suite | 548 passed, 19 skipped |
| Linter (`ruff check`, `ruff format --check`) | clean |
| Blender suite, as `tools/test.py blender` | 4 of 5 processes killed for memory (3 to 4 GB each) |
| Blender suite, in batches of 12, one at a time | 228 passed, 1 skipped, 2 failed (neither a product fault: see the end) |
| QGIS suite (QGIS 3.34 here; Fen runs 4.4) | 211 passed, 2 skipped |
| Site A in Blender 5.3: open, Refresh ×3, save, close, reopen | measured below |
| Site A in Blender: 70 random switch changes with scene checks | 0 wrong states, 0 errors |
| Fen's own `.blend` opened with 0.48, the IFC opened over it, 30 random switch changes | 0 wrong states, 0 errors |
| Site A in QGIS: open, panel, Refresh ×3, work area, save | measured below |
| The two errors in Fen's 0.43 diagnostics | both fixed in 0.48 (read) |

The scene checks after each random step: no cut copies or hidden originals left when nothing cuts; no
left-over cut or work-area modifiers; a ground solid exists exactly once when it should; no empty
material slot on the terrain; the terrain's material matches the colour switch; a cut copy looks like its
original; the stage reported no problem.

---

## A. Data and safety

### A1. Blender writes a stray wall into the IFC at every Refresh and Save (measured; high)

On Site A, which has one retaining wall:

| Step | IfcWall in the file |
|---|---|
| As uploaded | 2 (both real) |
| After 1 Refresh | 2 (one real, one stray; the two real ones became one under 0.48) |
| After Save | 3 |
| Reopened, 1 Refresh | 4 |
| Reopened, 2 Refreshes | 5 |

The strays are named `Retain (retaining wall)`, `.001`, `.002` … and carry `Ridge_Object` with
`Kind: wall`. Each Refresh says "1 added".

Cause: the wall Ridge draws (`walls_view.py`, `ridge_kind = "retaining_wall"`) is not in the list of
display-only kinds in `blender/ridge_blender/edits.py` `_diff` (line 97). It sits in a collection whose
role is "meshes", has geometry and an id the session did not load, so it is taken for an object the user
made.

This is the weak point named in the 0.26 to 0.28 brief ("each new display kind must stay in the skip
list"). It has now happened twice (ground rings in 0.26, walls now).

Suggested:
- Add the kind, with a test: a project with a wall, Refresh twice, the IfcWall count and "added" stay put.
- Turn the list round (see D1) so a new display kind is safe by default.
- A one-time clean-up for files already touched: remove IfcWall elements whose `Ridge_Object.TypeLabel`
  is `Retain (retaining wall)`. Fen's uploaded file has none yet.

### A2. Retaining walls are rewritten at every Refresh, in both apps (measured; high)

`retaining.write_bodies` (`core/src/ridge_core/retaining.py:401`) makes each wall's shape again at every
Refresh without comparing it to what is there.

- QGIS, Refresh with nothing changed: 57 entities removed, 68 added, so the file grows by 11 entities
  each time (4 `IfcColourRgb` among them are left behind).
- The entity numbers change every time, so two people's files differ after a Refresh that changed
  nothing (CONTRIBUTING: "store things so two people's work merges").
- It writes a property set each time, which counts as a change to the model, so the "nothing changed"
  guard (`HostSession.redraw_needed`, the 0.24.0 work) never holds on a project with a wall. With A1
  patched out for the measurement, a no-change Refresh in Blender still redrew everything (22 s, 15 s).

Suggested: give each wall a key of what it was made from (its points, triangles, outline, assembly),
keep it in its property set, and skip the write at the same key. Principle 15, with a test that counts
the writes.

### A3. GitHub's checks are not running (measured; high for process)

Every check on the 0.48 commit failed within three seconds with: "The job was not started because recent
account payments have failed or your spending limit needs to be increased." None of the last 100 runs
succeeded. So nothing outside the building instance's own sandbox has checked any build for some time.
Fen: this is under the repository owner's GitHub Settings, Billing and plans.

### A4. The Blender suite does not fit in memory when run as documented (measured; medium)

`python tools/test.py blender` runs two processes at a time; each reached 3 to 4 GB here and the kernel
killed four of five. A killed process reads as "CRASHED" with a few F's that are not real failures. If
the building instance works in a similar sandbox, its "full run before delivering" may be failing the
same way. Suggested: smaller chunks for the Blender suite (a process's memory grows with every project
it opens and closes), and `tools/test.py` saying plainly when a process was killed, not failed.

---

## B. Stability

### B1. Soil colours on cuts exceed EEVEE's limit on per-point data (likely; high)

`soil_view.soil_material` reads one attribute for the cut depth, one colour attribute for each band and
one depth attribute for each band but the last: 2k attributes for k bands. Site A has k = 9 (the
material is named `Ridge soil cut: Ridge terrain (9)`), so 18. Each terrain mesh carries 31 to 33
attributes with the switch on.

Blender's manual, under EEVEE's limitations, says only 14 geometry attributes are supported in a
material. Blender's developers describe what happens past the limit as attributes not updating or being
ignored. Cycles has no such limit, and Solid view uses the separate per-face colours, which is why the
headless Cycles pictures and the tests pass.

So in Material Preview and EEVEE renders on Site A the deepest bands' colours or depths are
probably not reaching the shader, and which ones may vary. A site whose soils have 7 bands or fewer
(14 attributes) would work, which would look like "works on one project, not on another".

To confirm on Fen's Mac: Site A, cuts coloured by horizon on, compare Solid view with Material
Preview over a deep cut.

Suggested, in order of robustness:
1. **Cut the terrain's display mesh along the lines where the grading crosses a horizon** (Ridge already
   works these lines out) and colour each face. One attribute, the same in every viewport mode, and it is
   the approach that made the section cut reliable (a real cut, not a shader).
2. Keep the per-pixel shader but pack it under the limit: the nine depths in three vector attributes, and
   the colours from a small lookup image indexed by one soil id, about five attributes in all.

### B2. Undo is not handled (read; high)

Ridge registers handlers for load, save, scene change and render (`__init__.py:621-629`), none for
`undo_post` or `redo_post`. Blender's Undo puts objects, meshes, materials and the scene's switches back.
Ridge's own memory does not go back: there are 61 module-level caches in the Blender plugin, many of them
"already drawn from this key" notes (`ground_view._LAST`, `section_solid.LAST`, `linestyle._SOURCE`,
`_BVH`, `_READ` …), plus the session's own state (which section is cutting, the object-name mapping).

After an Undo, a stage pass can find its key unchanged and skip drawing something Blender has just put
back to an older shape, or act on objects that no longer exist. Five of Ridge's operators register with
Undo, and ordinary Blender actions (moving a section line, editing a curve) create undo steps too.

To confirm on Fen's Mac: cut a section, change a switch or two, press Ctrl+Z a few times, and see whether
the view and the panel still agree.

Suggested: on `undo_post` and `redo_post`, call `stage.reset()`, rebuild the object mapping, read the
switches again and run `stage.update(force=True)`. See D2 for making "everything remembered" one list.

### B3. The ground moves the terrain's own points (read; medium)

`ground_view._skirts_inside` lifts the terrain mesh's seam-skirt points to the ground's underside, and
remembers their first heights in an attribute so the next pass can start from them. The ground is worked
out from the terrain shown, and then changes the terrain shown. That is a loop in what principle 7 calls
one-way derived data, and it is why the section cut has to be told to read the terrain again
(`section_solid._READ.pop`). It works, measured, but it is the kind of coupling where order matters.

Suggested: make seam skirts short and fixed when the terrain is built (they only need to hide a crack
seen from above), or leave them out where the solid ground is on, so nothing downstream edits the
terrain.

### B4. The terrain's materials are taken off and put back on every pass (measured; medium)

`display.apply_terrain_material` clears every terrain mesh's material slots and fills them again each
time the stage runs, changed or not, and sets `active_color_index = -1`, which Blender rejects with a
console line each time (two per terrain mesh per pass in the logs here). In a live viewport each of these
is a material change Blender must react to. Also:

- `soil_view.soil_material` and `_copy_for` delete a material and make it again when its version or
  source differs, while meshes may still point at it.
- `_copy_for`'s key includes `first.as_pointer()`. A pointer changes after Undo or a reload, so every
  colour copy is thrown away and remade then.

Suggested: compare the slots wanted with the slots present and do nothing when they match; key materials
by name and content, never by pointer; drop the `-1` line (`active_color = None` above it already does
it).

### B5. Objects change name at every Refresh (measured; low to medium)

After each Refresh, 20 CAD layers, the 7 rail previews, the stations and the wall came back with `.001`
names, and the next Refresh swapped them back. They are made again while the old ones still exist.
Anything looked up by name is exposed to this: `linestyle._SOURCE` is keyed by object name, and
`section_solid` finds a copy's original by name (`SOURCE`). Suggested: reuse the object and swap its data
(as `walls_view.build` does), and key Python-side memory by a custom id on the object, not its name.

### B6. What held up

- 70 random switch changes from a clean open and 30 from Fen's own saved `.blend`: every check passed.
- Counts of objects and meshes came back to the same numbers after each on/off cycle.
- The stage's rule that a failed step is said and the rest still drawn (`stage._pass`) is right.

This is why B1 and B2, which only show in a live window, are the main suspects.

---

## C. Speed (Blender unless noted; Site A)

| Action | Time here |
|---|---|
| Open | 60 to 78 s |
| Refresh, nothing changed | 15 to 40 s (QGIS: 1.7 s) |
| Any switch, nothing to do (`stage.update`) | 1.5 s |
| Soils on or off | 6 to 7 s |
| Earth depth changed | 5 s |
| Stop a section cut | 3.9 s |
| Work area off | 4 to 15 s |
| Show starting / ending terrain | 10 s |
| Cuts coloured by horizon, first time | 4.3 s, then 1.6 s |
| Exact section cut on | 0.7 to 2.4 s |
| Save | 21 s (QGIS: 6.5 s) |

### C1. The solid ground is heavy, built too often, and coloured face by face (measured; high)

- 384,165 faces and 651,578 points for the whole site. The terrain itself is 453,374 faces. 255,000 of
  the ground's faces are its underside.
- 15 to 17 s to build. Built **twice** during open: 39 of 78 s.
- Its key (`ground_view._stamp`) includes the model's count of property writes and the session's edit
  count, so any write anywhere (renaming a plant, a soil colour, the wall of A2) makes it again.
- While building, each face asks for its colour: 113,000 calls of `soils.horizon_rgb`, 226,000 of
  `custom_colours`, 250,000 property-set reads, about 4 s.
- Each face has its own points (1.7 points a face), then `from_pydata` on Python lists.

Suggested:
1. Key it on what it shows: the terrain meshes' keys, the region, the soils' serial, the soil colours,
   the earth depth.
2. Look colours up once for each horizon label, not for each face.
3. A coarse underside when nothing cuts (it is seen only from below); full detail at a cut or work area.
4. Build it once at open.
5. Share points between faces and fill the mesh with `foreach_set`.

### C2. Every line is re-made on every stage pass (measured; high for feel)

`linestyle.reclip_all` rebuilds the mesh of all 72 line objects each pass: 1.4 of the 1.5 s that any
switch costs when nothing else needs doing. Suggested: keep on each line the key of what it was last cut
to (its source and the cutting blocks) and skip it at the same key. This alone should take most switches
under a quarter of a second.

### C3. Refresh with nothing changed (measured; high)

See A1 and A2. With those fixed and C1's key narrowed, the existing guard should make this well under a
second in Blender, as it nearly is in QGIS.

### C4. Opening (measured; medium)

Of 78 s: the ground 39 (C1); loading the point cloud 14.5, reached through `session._remember` and
`switches.update`; CAD layers 10.9 (55 curves; 3.5 s computing `_piece_key`); the terrain sampler's
`np.unique` 13.6 spread through the rest.

On the sampler (`sampling.TinSampler._sample_pass`): `pair_point[hit]` is already in rising order, so the
first hit of each point is where the value changes (`np.flatnonzero(np.diff(...))`), with no sort. Same
result, and it removes most of that 13.6 s. The first Refresh after opening a file from an older version
also rewrote 2 terrain tiles; that is expected once.

### C5. The QGIS panel takes 0.6 to 0.85 s to refresh itself (measured; medium for feel)

`RidgeDock.refresh_ui` rebuilds its option forms each time (41 forms, 181 editors on Site A).
Suggested: rebuild a form only when its item or its fields changed.

### C6. Pending edits are polled, and scale with the scene (read; low now)

The Blender panel asks for pending edits at most every 2 s (`ui.pending_edits`), and each ask walks every
object in the Ridge tree. It is 0.01 s on Site A (few objects). On a planted site it will not be.
Blender already says which objects changed (`depsgraph.updates`, which Ridge listens to); keeping a set of
touched objects there would make this cost follow what changed, not what exists.

### C7. Small (measured)

- `work_area.apply` tests one plant at a time, and each test reads the outline from its stored text
  again: 0.4 s for 5,000 plants against 0.014 s in one call.
- `linestyle._SOURCE` keeps 108 MB of line coordinates in memory for Site A.
- Memory after close: about 1.6 GB stays, and each reopen adds 70 to 90 MB.

---

## D. Architecture and clarity

### D1. Display kinds: allow, don't skip (read)

`edits._diff` treats any object in a "meshes" collection as the user's unless its kind is on a list that
every new view module must remember to extend. Failing to do so writes to the IFC (A1). The same list
makes 55 CAD line objects raise "Not stored in the IFC (terrain and context are authored in QGIS)" at
every Refresh on Site A, a warning about nothing.

Suggested: one registry (beside `kinds.py`) where each view module declares its `ridge_kind` and whether
it is editable. The edit reader considers only objects with no kind (the user's) or an editable kind. A
test walks every `ridge_kind` string in the plugin and fails on one that is not declared.

### D2. One place for what Ridge remembers about the view (read)

61 module-level caches in the Blender plugin; `stage.reset` clears nine of them by name, and nine other
`forget` functions exist. Whether a given cache is cleared on close, on load, or after Undo has to be
worked out one by one. Suggested: a small `ViewCache` class that registers itself, so reset, load and
Undo clear all of them in one call, and a test can list them.

### D3. The pace (measured)

0.28 to 0.48 in six days: twenty releases, 267 files, about 44,000 lines added. Retaining walls arrived
in 0.45 to 0.48, and A1 and A2 came with them. STATUS quotes Fen on 7 Dec: "they work in one release and
are broken in the next". The stage (0.35) was the right answer to that and it holds. I would follow it
with **one release with no features**: A1, A2, B1, B2, C1, C2, the registry of D1, and CI running again.

### D4. File sizes (measured)

`qgis/ridge_qgis/dock.py` 8,157 lines and 545 methods; `core/.../hostsession.py` 5,773 lines, 472 methods
in 12 mixins; `blender/ridge_blender/lists.py` 5,788; `core/.../panel.py` 5,277. Newer features have
their own modules, which is the right direction; these four are where older ones still live together.
Splitting by feature (one mixin a file; the dock's sections as classes) would make each change easier to
check against the other app.

### D5. Catch-alls (measured)

490 `except Exception` in the two plugins (284 Blender, 206 QGIS). Only one passes silently, so
principle 6 is kept to the letter. But a caught error becomes a log line, and Fen's 0.43 diagnostics show
what that can mean: the same warning about 200 times, from every redraw. Suggested: the panel's status
line shows a count of problems caught since opening ("3 problems: Copy diagnostics"), and a repeat of the
same problem is counted, not logged again.

### D6. Smaller points (read)

- `soil_view.show_skirt` sets `edge = None` and then tests it: everything after is unreachable.
- ARCHITECTURE §1's "where it stands" stops at 0.33.
- CLAUDE.md says Fen runs QGIS 4.2.3; his diagnostics say 4.4.0. The QGIS suite here runs on 3.34 only,
  and 0.43's work-area error was a 4.4-only difference. A 4.x run somewhere would have caught it.
- `sampling.py:90` raises a NumPy "invalid value" warning on Site A at open (NaN heights reaching
  the comparison). Harmless, but it means some query points are NaN.

---

## E. Ideas

1. **A view self-check Fen can run.** The random-switch test used for this review, with its scene
   checks, as an Advanced button in Blender: it runs 50 switch changes in his real window and reports any
   wrong state with the step that caused it. Headless tests cannot see Undo, EEVEE or live events; this
   would. The harness is in the sandbox (`/home/claude/work/site-a/step6.py`) and can be handed over.
2. **Timings in Copy diagnostics.** The stage already runs named steps; record each step's seconds for
   the last pass and show the slowest in the status line when a pass takes over half a second. "It could
   be snappier" then comes with numbers from Fen's Mac.
3. **Soil colours as real geometry** (B1, option 1).
4. **The ground by default only where it is seen**: walls on the outside edge and at cuts, a coarse
   underside, full detail on demand. Keeps "always reads as solid" at a fraction of the cost.
5. **QGIS work area with QGIS's own Inverted Polygons renderer** on the outline itself, in place of a
   very large polygon with a hole. Same picture, an existing component (principle 1), no "far" distance
   to choose.
6. **Undo for Ridge's own actions.** Beyond B2's repair: design states are the safety net today
   (§14 says Undo is planned). Registering Ridge's panel actions with Blender's Undo, once B2 makes Ridge
   follow it, would make the tool feel native.

---

## Not checked

- Anything in a live window: Undo, EEVEE, Material Preview, Edit Mode, events while Ridge draws.
- Bonsai mode with the real Bonsai (the tests use a stand-in).
- QGIS 4.4 (3.34 here).
- The Massachusetts soil import (the soils are already in the IFC; the geodatabase was not supplied).
- Plants at scale: Site A has none placed.
- The features of 0.34 to 0.48 one by one (cross-sections, stairs, habitat, linked buildings, DXF): they
  were exercised only by their own tests.

## Test results

| Suite | Result |
|---|---|
| Core | 548 passed, 19 skipped |
| QGIS (3.34), each test in its own process | 211 passed, 2 skipped |
| Blender (5.3), batches of 12 | 228 passed, 1 skipped, 2 failed |

The two Blender failures:

- `test_cad_blender.py::test_a_point_clouds_points_are_not_kept_in_the_blend` needs the scan file
  (`RIDGE_SCAN`), which this sandbox does not have. Its neighbours skip without it
  (`@pytest.mark.skipif(not SCAN, ...)`); this one lacks the mark and fails with a `TypeError`. A test
  fault, not a product fault.
- `test_model_share_blender.py::test_models_kept_in_ridge_files` failed after the other model tests in
  the same process (two plant-model libraries were still linked) and **passes on its own**. It depends
  on what ran before it: an earlier test leaves linked libraries behind. Worth fixing, because a test
  that depends on order hides real failures and invents false ones.

The first attempt, `python tools/test.py blender` as documented, was killed for memory (A4), so the
figures above are from the batched run.

