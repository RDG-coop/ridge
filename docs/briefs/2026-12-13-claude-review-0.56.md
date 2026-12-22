# Third review of Ridge, on 0.56.0 (13 Dec 2026)

Asked for by Fen on the first evening after the handoff: an independent look by the instance taking Ridge on.
His brief (261213): does the code follow the principles in the first pages of the architecture document; what
could be improved; any pushback on choices; "run more efficiently and elegantly, be more stable"; with the two
histories he named (things refreshing that did not need to; the thick terrain unstable with sections, work
areas and grading such as the retaining wall), and a wish not to be biased by them.

**Nothing was changed in the code.** Everything here waits for his go.

How each thing is known:

- **Measured**: run here, in Blender 5.2 and QGIS 3.34 without a screen, on Site A (the save of 12 Dec,
  with its DEM and point cloud) or on the made-up test site.
- **Read**: from the code only. Four readers went through the Blender drawing code, the thick terrain, the QGIS
  plugin, and the rules in CONTRIBUTING one by one; what they reported was then checked by experiment where it
  mattered, and is marked "read" where it was not. One of their claims was wrong and is left out (a new wall's
  default sizes in a metre project: `wallop.settings` converts them).
- **Not seen at all**: a real window. No viewport, no mouse, no Mac, QGIS 4, Blender 5.3.

## The short version

1. **The shape is right and the principles are mostly kept where a test or a tool keeps them**, and drift where
   only habit does. Read through `cached_pset`: 0 misses. Kinds through the registry: kept. Every `Ridge_*`
   property declared: kept. Hosts writing the IFC directly: none. But "one concern per module", "no reaching into
   another module's private names", "the panel described once" for its sections, and "one thing, one value" (so
   two people's work merges) are each broken in dozens of places, because nothing fails when they are.
2. **"Terrain gone" is found, and it is one line of logic.** With a work area or an exact section on, and any
   hardscape in the project, a whole redraw that changes nothing removes the terrain's cut copies and leaves
   the terrain itself hidden. Measured on Site A and on the test site; the view's self-check says "nothing
   wrong" while no terrain is shown. This is very likely what Fen saw after a contour switch (F1).
3. **The thick terrain is in better shape than its history suggests.** On Site A the terrain's cut edge
   and the ground's solid meet within 0.03 to 0.08 ft under the work area, the section, and both, at 2,096 and
   1,880 points, the retaining wall included. I could not make it open. What is left is that it is closed by
   tolerance, not by sharing points, and that its checks look at a remembered copy and not at what is drawn (F1
   is the proof).
4. **"Nothing refreshes unless it changed" now holds when nothing changed, and not yet when one thing did.**
   A quiet Refresh on Site A: 0.6 s, nothing written, nothing drawn. One pad of three moved, far from the
   others: every pad's cut and fill removed from the file and written again, 12 % of the file's entities
   replaced, the whole view worked out again. Both apps decide "redraw everything or nothing".
5. **QGIS can lose an edit without a word**, two ways, both measured (F3, F4). These are the ones that touch
   his data.
6. **My one real pushback is about pace and proof, not design.** Fifty-six versions in five weeks, seven in the
   last two days, every one checked only without a screen, with GitHub's own checks not running. The faults in
   this review are all of the kind that an hour in a real window, or one test of the whole view, finds. I would
   spend the next builds on that before any new feature.

## What was run

| | Result |
|---|---|
| Core suite, made-up site | 585 passed, 29 skipped, 1 failed. The failure is the test environment: `core/tests/test_landfx_dwg.py` needs `ezdxf`, which neither `docs/DEVELOPMENT.md` nor the CI file installs. (586 + 29 = the reviewer's 596 + 19.) |
| QGIS suite (QGIS 3.34, made-up site) | All passed: 213 passed, 5 skipped (218, as the reviewer's), in 20 minutes |
| Blender suite (bpy 5.2.5, made-up site) | All passed: 249 passed, 4 skipped (253, as the reviewer's), in 22 minutes, two parts at a time |
| Site A in Blender, opened from its .blend | Opens in 42 s (first time here). First Refresh 23 s (one tile: the file was saved by 0.55, and 0.56 grades the wall again). Second and third Refresh 0.6 s: nothing written, nothing drawn. |
| Check the view on Site A, 40 changes, seed 1 | "Nothing wrong found" in 115 s, about 3 s a switch (the slowest: Soils, 4.2 s). |
| How long | Core 12 minutes, QGIS 20, Blender 22 on this session's machine (4 processors, 15 GB), each suite on its own: under an hour for all three, where the handoff's sandbox took about 100 minutes. |
| The delivered zips | Identical to `main`, file by file. |

## Findings that are faults (each measured unless it says read)

### F1. The terrain disappears after a whole redraw with a cut on (the fault Fen saw)

- **What happens.** Work area on (or an exact section), a hardscape in the project. `build_view()` with nothing
  changed. Before: 4 terrain objects hidden by the cut, 4 cut copies of them shown, 3 cut copies of the
  hardscape. After: the 4 terrain objects still hidden, **0 terrain copies**, 3 hardscape copies. No terrain on
  screen. A second redraw, `stage.update`, and a contour switch and back do not bring it back; a terrain change
  does (which is "back after Draft/Exact").
- **Why.** Two places, each reasonable alone:
  - `display.py:236-240`: the redraw removes every object in the terrain's collection that it did not just
    make. The cut's copies of the terrain live in that collection.
  - `section_solid.py:731`: the cut is not made again while its key is the same and *any* copy exists. The
    hardscape's copies exist, so it returns.
- **Why nothing caught it.** The quiet Refresh test's project has no cut that goes through the terrain *and*
  through a hardscape. Check the view asks whether any copy exists, not whether every hidden thing has one. It
  said "nothing wrong" on Site A with the terrain gone.
- **How often.** `build_view` runs from nine switches' own update (the contour rows among them) and from any
  Refresh that redraws without changing the terrain: a plant moved, a hardscape edited, a row hidden.
- **To fix** (small): the cut is made again when any original it switched off has no copy; the redraw leaves
  the cut's copies to the cut; Check the view requires a copy for every hidden original. The test is 20 lines
  and fails today.

### F2. One thing changed: everything is done again

Measured on the test site with three pads far apart, one of them moved:

- All 9 cut and fill elements were removed from the IFC and written again (0 kept), the two unchanged pads'
  included. `regrade._write_earthworks` removes every one of the state's and rewrites them, whatever changed.
  292 entities removed and 350 added of 2,427. For two people working in one file that is noise in every merge,
  and it is what makes Blender draw the untouched pads' cut and fill again.
- In Blender 11 objects were given new data: the untouched pads' earthworks, a context layer (Driveway), the
  ground's solid for the whole site (2.5 of the 14.7 s).
- On Site A, the one-tile Refresh also removed 13 of the 55 linked-drawing objects and made them again
  under new names (".001"), and gave the survey contours' context layer new data.
- **The cause is one decision, in both apps**: `HostSession.redraw_needed` answers yes or no, and yes means
  `build_view()` in Blender and every layer emptied and filled again in QGIS (`layers._sync_vector_now`), ending
  in `canvas.refreshAllLayers()`, which reloads the user's own basemaps too (read). The core knows which tiles
  and which elements changed; it does not say.
- **The same decision misfires on small things.** Hide one hardscape row with its eye, then Refresh with
  nothing else changed: "Terrain untouched, view redrawn (3.4 s)" on the test site. `view_key` holds a count of
  every property written and every edit, which ARCHITECTURE §2.2 rule 3 forbids in so many words.

### F3. QGIS: an edit not yet applied is thrown away by any action that reloads the layers

- Move a plant (the layer in edit mode), then do something that calls `load_layers()` before Refresh. Measured:
  pending edits (0, 1, 0) before, (0, 0, 0) after; the layer out of edit mode; the plant back where it was.
  Nothing is said.
- `layers._sync_vector_now` rolls the layer back, empties it and fills it from the IFC. 50 call sites in
  `dock.py` and `project_events.py`; changing state or phase, reload and Undo ask first, the rest do not (seen
  in the code for "Add TIN": `dock.py:5373`).
- **To fix**: one gate in `load_layers`: apply what is waiting, or refuse and say so.

### F4. QGIS: a plant copied and pasted moves the original, and the copy is lost

- A feature added with the same attributes as an existing plant (what QGIS's paste and "copy and move" do: the
  `ridge_guid` comes with it), 30 ft away. Measured: counted as 1 *changed*, 0 added; after applying there is
  one Oak, 30 ft from where it was. The original moved; no plant was added.
- `reconcile._diff` takes the id at its word. The second feature with an id already seen should be a new
  element. The same holds for every Ridge layer, Areas and Alignments included.

### F5. Fen's file carries his computer's folders and his account name 124 times

- Every context feature brought in from a QGIS layer has `Ridge_Source.SourceFile` = the layer's whole path:
  `/Users/<name>/Library/CloudStorage/GoogleDrive-<his RDG address>/Shared drives/…`. Counted in Site A:
  124. CONTRIBUTING rule 8: "Nothing about one computer goes in the IFC. No absolute paths, user names".
- `qgis/ridge_qgis/session.py:389` passes `layer.source()`; nothing reads the property back. An IFC sent to a
  client or an architect carries it.
- Read, same rule: a linked building or a DXF export on another drive stores its whole path
  (`linked.py:68-74`, `cadexport.py:990-996`).

### F6. A .blend opened on another computer cannot find its project

- The .blend remembers the IFC by its whole path (`ridge_path`). Opening Site A' .blend here: "Project
  file not found: /Users/…". `ridge.reconnect` does not look beside the .blend.
- On a shared drive every colleague's path to the same folder differs, so each of them meets this at the first
  opening of someone else's .blend. One line to try the .blend's own folder first.

### F7. Smaller, read and not run

- **The hardscape's drawing key leaves out its material** (`hardscape_view.py:157-160`): a layer changed to
  another material of the same thickness keeps the old look. The walls' key has it.
- **Habitat worked out in one project is drawn in the next** (`HostSession._habitat`, kept by state id only,
  not emptied when a project is let go).
- **Refresh in the background** (the preference, off by default): Blender's own Ctrl+S has no check and would
  start a second Refresh and a save on the main thread while the first writes the file; six timers and the
  General panel's header read the IFC meanwhile. I would remove the preference until the panel draws from a
  snapshot.
- **QGIS reads and re-checks every feature of every Ridge layer three times every 1.5 s**, always, the
  read-only layers and the context layers included (`pending_timer`, `reconcile._diff`). A likely source of
  stutter on a large project; not timed.
- **A failed delete is counted as done** in Blender's TIN inputs (`tin_view.py:321-325`); closing a QGIS
  project can skip "save first?" when reading the waiting edits fails (`project_events.py:40-43`).
- **Issue #28.** What 0.44 changed is right (Ridge's folder after QGIS's own on the path; numpy and shapely
  pinned). What remains: Ridge still loads its compiled libraries and builds its whole panel, with its timers
  and its listener on the map's drawing, at the project chooser, on every start, project or not; a folder
  installed by 0.43 or earlier still holds its own numpy and shapely. Loading nothing until a Ridge project is
  opened takes Ridge out of that screen whatever the cause. It still needs the crash report's crashed thread.

## Do the principles hold? One by one

| Principle or rule | Verdict | Evidence |
|---|---|---|
| Logic in the core, plugins thin | Mostly | Core 52,700 lines, Blender 28,200, QGIS 19,100. No host writes the IFC directly. But: "change it in place on Base, copy and hide in a state" is written out six times in the hosts; TIN inputs are built once per host; QGIS traces New Contours with GDAL where Blender uses the core (so the two can differ); the section's and the ground's plane-and-segment math (1,300 lines) is in Blender and cannot be tested in the core suite. |
| The panel described once | Lists and fields yes; sections no | Every list and option form comes from `panel.py`. A section's rows are only names: QGIS has one 61-branch chain (`dock.py:1844`), Blender 31 hand-written panels of which 3 read the row order. About 60 controls exist in one app only without being "slot:" rows. |
| Never fail silently | Mostly, on the paths that matter | Save, Refresh, merge and promote all say what failed. But the lint rule only catches untyped handlers: 241 typed ones pass, continue or return a default without a word (58, 38, 81, 64). |
| Read through `cached_pset` | Kept | 0 misses. |
| An operation's id means the open state's | Mostly | Five host sites read the Base element in a state (the profile's check mark, station hover, QGIS's profile view). Hardscape and planting areas are copied in a state the same way and have no such resolver: about 30 raw lookups. |
| No reaching into private names | Often not | 337 uses across modules; a third is `ops._fail`/`_ok`, which should simply be public; `project._set_pset` 67 times though `set_pset` exists. |
| Nothing about one computer in the IFC | Broken in one place that matters | F5. |
| Stored so two people's work merges | Often not | `Hidden` was mended in 0.23; the same shape remains in ten properties on the project (carbon factors, line weights, soil colours, the terrain's settings, the DXF's paths, …): two people changing different materials conflict. |
| Every property declared | Kept | 406 declared; about 24 dead or written and never read. |
| Units explicit | Mostly | Every named `_FT` constant is converted. About ten bare numbers are not (`buffer(30)`, `buffer(10.0)`, `+ 1.0`): 3.3 times too far in a metre project. The conversion itself is written out 42 times and as 8 private `_ft` functions. |
| Classes for state, one concern per module | Not in the big four | `HostSession`: 477 methods in 12 mixins in one 5,900-line file (CONTRIBUTING: "each in its own file"). `dock.py` 8,260 lines, one function of 721. |
| Principle 15 | When nothing changed: yes. When something did: no | F2. |
| Check in before building; a test per bug; verify before sending | Kept in the record | Every reported fault I looked up has its test, named in his words. |

Dead code is low: 37 functions nobody calls (361 lines).

## The thick terrain

**Measured on Site A** (Soils on, 3 ft of earth):

| View | Terrain edge points checked | Median gap to the solid | Worst |
|---|---|---|---|
| Work area on, as saved | 2,096 | 0.000 ft | 0.03 ft |
| Work area and Section 1 | 1,331 | 0.000 ft | 0.06 ft (at the retaining wall's end) |
| Whole site, nothing cutting | 880 | 0.08 ft | 0.34 ft (the far edge of the background) |

The solid's own top points sit on the terrain to the thousandth. So today it is sound on his file. Why it has
been unstable, and where it would break next (read):

- **Nine separate routines decide where the ground ends** (the mesh sliced by Blender's bisect in single
  precision; the region from shapely; the wall tops by casting rays at points a foot apart; the lines; the
  point clouds; the plants; the draft cut; the colored cuts; the outline). Only two pairs share their points.
  The rest are worked out separately and agree to a tolerance, and there are about thirty tolerances, in three
  kinds of unit.
- **The checks look at the wrong thing.** `edges_open` and `upright_gaps` test the solid the core last
  remembered, in double precision, top edges left out on purpose. They cannot see the terrain it sits under,
  the mesh Blender holds, or a missing copy (F1). After an Undo they have nothing to check and say "fine".
- **With the draft cut** (while a section is being dragged, or Exact off) the terrain is cut on the straight
  line between the section's ends and the ground on its real bends and depth: two different shapes.
- **"Steeper than about 78° is a seam, not ground"** (four places) is also true of a retaining wall's face over
  about 3.3 ft at the default thickness.

**What I would do**, in this order, each a build of its own:

1. Check what is drawn: every hidden original has its copy; the terrain's free edge on a cut lies on the solid
   within a stated tolerance; never "fine" with nothing to check. This is the measurement in the table above
   moved into Check the view and one test with a wall crossing a section inside an odd work area. Small.
2. Give the solid the cut's own points along a cut, where it now takes a point every foot and casts a ray. Then
   the top seam is closed because it is the same points. Medium.
3. One clipping routine in the core, in double precision, for the terrain copies, the colored cuts and the
   ground's ring. The largest; it removes the convex pieces, the joints and the single-precision bisect. Only
   with his go, and only if 1 shows faults that 2 does not cure.

## The retaining wall

It now does what he asked and the code says why at each step. Two things I would say plainly:

- **It is still a correction made after the fact.** The operations above it grade as if it were not there; the
  wall then decides, point by point, which of them to "hold back" and grades those points again by the others
  (`_relate`, `_fold`, `own_side`). The numbers that keep this steady are judgment calls: a base "much nearer"
  is 3 times and 3 ft; a difference under 0.15 ft is left and over 0.45 ft is taken; held back "less and less"
  over 10 ft; a reach of 150 ft. Each was found by a fault on Site A. Another site will find others.
- **Civil 3D's way, and his "four rails", point the other way round**: the wall as a line the neighbors grade
  *to*. An operation's slope that reaches the wall stops there (as it stops at daylight); the wall's top and
  foot are then the two heights where they stopped, and the wall itself only adds its two break lines. Nothing
  is held back or graded twice, and the thresholds above go. This is a rewrite of how operations meet, so it
  is a conversation first (principle 10), and not urgent while the present one holds.

## Efficiency: where the time goes now

- **Drawing after a change** (F2) is the largest. The quickest gain is inside the ground stage: its ray-casting
  trees, its footprint and its low grid are already built per terrain object and then thrown away together
  when one object changes (`ground_view.py:45`). Keeping them per object is a day or two and most of the "half
  of 10 s" on Site A.
- **After any Ctrl+Z in Blender** (even moving a lamp) the ground's solid, the cut and every line are made
  again at the next switch, because what they were made from is remembered in Python and not on the object
  (read: `ground_view._LAST`, `section_solid.LAST`, `linestyle._CUT_AS`). The terrain already keeps its key on
  the object, which Blender's Undo and the .blend carry for free.
- **With a work area on**, its outline is read from text again for every plant and object at every pass of the
  stage (`work_area.py:191`): thousands of times on a planting project.
- **Operations' results are remembered only while the project is open.** The first change after opening grades
  every operation again; later ones only what is below the change in the list. Fine for now; worth knowing.

## Suggestions, in the order I would take them

| | What | Size | Why first |
|---|---|---|---|
| 1 | F1: the vanishing terrain, with its test and the self-check's new rule | Small | He has seen it; it is found |
| 2 | F3, F4: QGIS never drops or misreads an edit | Small | His data |
| 3 | F5, F6: no computer's paths in the IFC; a .blend finds the IFC beside it | Small | Before the office uses it |
| 4 | A check of what is drawn (thick terrain, 1 above), in Check the view and one test | Small | Turns "unstable" into something measured at every build |
| 5 | GitHub's checks running again, or a script that runs the same on his PC before every delivery | Small, his call | 0.50's review said it; still true; everything since was checked by hand |
| 6 | The core says what changed (which tiles, which elements); both apps draw only that. Earthworks written per operation. `view_key` without counts | Medium to large, in steps | Principle 15 for "one thing changed"; what he feels at every Refresh |
| 7 | QGIS: edits tracked by the layers' own signals, not read every 1.5 s; nothing of Ridge loaded at the project chooser | Medium | Speed on large projects; issue #28 |
| 8 | The rules made checkable: lint for typed handlers that pass, for private names, for a list in one value on the project; `hostsession.py` into one file per mixin | Small each | So the principles that drift stop drifting |
| 9 | Remove Refresh in the background, or draw the panel from a snapshot | Small | It cannot be made safe as it is |
| 10 | The wall as a line its neighbors grade to; the panel's sections as data | Large | Conversations first |

## Pushback, plainly

- **Pace against proof.** The record is honest about what was not seen in a window; the list has grown with
  every build (Ctrl+Z, the terrain gone, the click tool, the foreground Refresh, the carets, AR on a phone).
  F1 sat inside that list for a day and was a twenty-line script away. I would rather deliver less often and
  have him run Check the view on each build than ship the next feature.
- **The documents are turning into a diary.** `CLAUDE.md`'s table is sixty rows, most of them a version's
  story; ARCHITECTURE has sections 5.9a to 5.9q named after his morning, afternoon and evening notes;
  `DEVELOPMENT.md` describes 0.8.1. The quotes are worth keeping, as the reviewer said. But a new person (or
  instance) needs "how it works now" in one place and "how it came to be" in another. I would move the history
  to STATUS and the decision log, and let ARCHITECTURE describe the present.
- **Breadth before the rollout.** Habitat, carbon, soil carbon, AR, stairs, linked buildings, Ridge Points,
  DXF: each is real and each is another thing to keep quiet at every Refresh. Before colleagues open it I would
  rather the five things they will do every day (open, draw, Refresh, section, save together) were proven in a
  window on two Macs, and #28 answered.
- **Undo joined to Blender's** is the right decision and the riskiest code in the project. Off by default is
  right. I would not switch it on for the office until the Ctrl+Z crash is settled in his window.

## What I did not check

- Anything in a window; Blender 5.3; QGIS 4; a Mac; Bonsai present for real; two people saving at once.
- The Undo and Redo code beyond reading the rules about it.
- Planting (models, looks, the browser), carbon, habitat, Ridge Points and the DXF export beyond what the
  suites cover.
- A site larger than Site A. Site B would be the next to measure.
- The readers' findings marked "read" were not run. Each has an experiment written beside it in this session's
  notes and can be run before any of them is built on.
