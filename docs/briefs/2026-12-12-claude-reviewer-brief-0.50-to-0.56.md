# The reviewer's brief: Ridge 0.50 to 0.56 (11–12 Dec 2026)

The one up-to-date brief for this run of work; it replaces the briefs for 0.50, 0.51 and 0.50 to 0.55. Seven builds
by a second Claude instance, asked by Fen to review Ridge from outside and build what the reviews found. Fen is
passing Ridge's development on; he asked for this brief (261212: "your full brief of the changes you've made and
your general perspective and feedback as a reviewer") to go to the instance that built Ridge, for its review and
for the full handoff document it will write. It has three parts: what changed, by subject; a reviewer's view of
the project; and what was tested, what could not be, and what is open.

| Build | Branch (PR) | What it is |
|---|---|---|
| 0.50 | `build-0.50` (#37) | Stabilising, after the review of 0.48 (`docs/briefs/2026-12-11-claude-review-0.48.md`) |
| 0.51 | `build-0.51` (#38) | "Nothing refreshes unless it changed", after a second review of the whole project (`2026-12-review-0.50.md`) |
| 0.52 | `build-0.52` (#39) | The ground closed whatever cuts it; hairpin alignments; the QGIS panel |
| 0.53 | `build-0.53` (#40) | Undo and Redo in both apps (in Blender: off by default, see "Open") |
| 0.54 | `build-0.54` (#41) | The retaining wall operation, built again where it meets the terrain |
| 0.55 | `build-0.55` (#42) | Ridge always on its own (never Bonsai mode by itself); the wall's ends, top, corner, reach |
| 0.56 | `build-0.56` | The wall's corner, ends and mesh; Exports; spots by a click; Refresh in the foreground |

Each branch sits on the one before, so merging the last brings all seven. Nothing is merged to main yet: main is 0.48.
Few new features: Undo, the wall's options, and Fen's small panel requests in 0.56. Read
`docs/ARCHITECTURE.md` §2.1 (principles 15 and 16 are the ones this work turns on) and §2.2 (fourteen rules, each
with a test) before building on it. Please check the work: the list of what to look at hardest is near the end.

## Standing instructions from Fen that are new

1. **Principle 15, in his words (261211): "Nothing should refresh that hasn't been changed, unless necessary."**
   Most of the faults and most of the slowness both reviews found were this. It is now guarded for everything at
   once by **the quiet Refresh test** in each app. When you add a kind of thing Ridge draws or writes at Refresh,
   put one in those tests' projects.
2. **Principle 16 (261212): at every build, read the open issues on GitHub first** and address each (a test, the
   fix, a comment with the version), checking in with Fen where one needs his discretion. Two are open now; see
   "GitHub issues" below.
3. **Check in before building, every time** (261212, twice: "Just a reminder to always check in before
   building"; "Lets discuss before you build"). Say what you are about to build and wait for his go, even when he
   asks "any ideas?". I started one fix (0.54.1) without it; he noticed at once, and his own rule replaced mine.
4. **Decisions**: a state's copy of an operation stays whole (no station-by-station overlay). Large project files
   are not split ("keep as simple as possible"). Hairpin alignments stay usable; nothing is ignored. Undo is
   joined to Blender's own. Fen never opens a project through Bonsai.

## What changed, by subject

### The file is left alone when nothing changed (0.50, 0.51)

- Only kinds that ARE elements can be read back as the user's work in Blender (`view.ELEMENT_KINDS`). The drawn
  retaining wall was written into the IFC at every Refresh and Save; strays are removed at open
  (`retaining.remove_strays`).
- Walls, hardscape bodies and layers' looks are written only when they changed (`Ridge_RetainingWall.Shape`,
  `Ridge_Hardscape.BodyKey`, `layerstyles._same`).
- `hardscape.write_bodies` returns how many it WROTE. It returned how many exist, which
  `HostSession.redraw_needed` read as "changed": both apps drew the whole view again at every Refresh of any
  project with a hardscape.
- `zones.follow_operations` no longer "grows" an automatic project area to the same area when the survey ends
  before the operations do (it re-zoned the existing terrain every Refresh).
- A context layer with a `ridge_guid` column of its own is no longer made again, in a new color, at every redraw.
- `housekeeping.dedupe_lines` never leaves a line with an empty list of segments (invalid IFC), and repairs those.
- A model a project takes starts its count of property writes from nothing (`pset_cache.watch(fresh=True)`).

### Blender's view (0.50, 0.51)

- The ground's solid: built only when what it is made from changed; a coarse underside under the walls' feet
  (`ground_solid._underside`), walls thinned to the points they need (`_thin`). 384,000 faces to 51,000.
- Cuts colored by soil horizon are a mesh of their own in plain materials (`soils.cut_pieces`,
  `soil_view.colour_cuts`); the old shader read more values than Blender's viewport takes.
- Drawn objects keep their object and data when unchanged (`display._put_data`, compared by content): stations,
  rail previews, Alignment and Area curves, context layers, earthworks.
- The ground under a point cloud is kept on disk (`display._ground_under_cache`).
- One place lets go of what is remembered about a project (`drop_caches`); a test finds a new cache in neither
  list. `selfcheck.py` is Advanced, Testing, "Check the view"; `stage.TIMES` is in Copy diagnostics.
- In a design state an operation's id means the state's own element (`hostsession._operation`).

### The ground closed whatever cuts it (0.52)

Fen: "make sure that whole soils, soil thickness, work area, section feature is bullet proof." On Site A,
with Soils on, the ground cut by a work area or an exact section was open in 12 of 15 cases.

- **Cause, in `soils.skirt`**: where one step of the edge starts in a cut and ends in fill, the Fill band was
  drawn from the surveyed ground at the cut end: above the terrain, sharing no edge with the band under it. Its
  top is now the graded ground and its bottom the lower of the two, at each end. 26 of 26 cases closed after.
- Tests grade the made-up site in waves under five odd work areas, with the soil and with plain earth.
- Check the view runs `ground_solid.edges_open` and `upright_gaps` on the ground as drawn. A work area holding all
  of the terrain is no alarm; one that misses it is said in the panel (`workarea.said(…, ground)`).

### Hairpin alignments (0.52)

IFC has nothing against them. `ifcopenshell.api.alignment.create_by_pi_method` rounds some hairpins the long way
round (a left turn of 166° written as a right turn of 194°), so the arc ends feet from the next segment.
`stations.mend_arcs` turns such an arc the other way after every write and in files already written; the corner
that shows it (Site A' Pickleball Path) is in `core/tests/test_stations.py`. **Worth reporting upstream.**

### The QGIS panel (0.52)

A list keeps its plain options form while what it shows is the same (`RidgeList._options_key`). The panel can be
pictured without a screen (`QWidget.grab`): every tab was identical before and after. Use that for any panel
change. The gain was modest (10 to 25 % by tab): the forms were less of the cost than the first review thought.

### Undo and Redo (0.53)

- **`ridge_core/history.py`**: the model is recorded ALL the time (IfcOpenShell's transactions) and cut into named
  steps by `mark`. `undo`, `redo`, `go_to(key)`. 30 steps. The tidy-up at Save is folded into the step before it
  (`absorb`); what is applied at Save is a step. A model replaced starts a new history.
- **`history._guard`**: IfcOpenShell's own functions begin and discard transactions (`api.alignment`), and the
  model keeps only one, so Ridge's recording was thrown away and switched off by any Refresh with an Alignment.
  On a recorded model a nested transaction is kept apart. **Never call the model's `begin_transaction` yourself.**
- **Blender, `undo.py`**: every operator (`watch`) and every panel field (`update=undo.marks(...)`) marks a step
  when done; the step's key is kept on the scene; Blender then records its own step with the key in it. After
  Blender's Undo or Redo, `after` steps the IFC to the key the scene now holds. What Ridge remembers and Blender
  does not put back is kept per step (`_keep`: what each object was loaded as, which is which, what each line was
  drawn from), so an edit not yet applied survives.
- **Blender records the step of a Ridge operator itself**: `watch` gives every operator that can change anything
  Blender's "UNDO" option. **Never call `ed.undo_push` from inside a running operator.** The first build did, at
  the end of each operator; the fixture passed thirty random presses, and on Site A the first Redo stopped
  Blender (the scene's collections pointing at objects that were gone). Operators that change nothing are named
  in `undo.NO_STEP`; Save in `undo.SAVES` (watched, no step of Blender's). A background Refresh, which ends
  outside any operator, asks for its own step (`done(push=True)`).
  (Whether that step was itself at fault, or only the first place Blender's stale collection list showed, is not settled: Blender's own step is how Blender means it either way.)
- **`undo.fresh_lists`** (0.52: in `_on_undo`): first thing after Blender's Undo or Redo, each collection's own
  switch is set to the value it has, so Blender drops the list the collection remembers of everything under it.
  Blender 5.3 keeps that list on a collection when one UNDER it changed; reading `all_objects` then stops it
  (plain Blender, no add-on, headless: `test_after_blenders_undo_a_collections_remembered_list_is_let_go` is the
  repro). On Site A this, not the nested push alone, was what stopped Redo. Worth reporting to Blender.
- **After Blender's Undo, Ridge draws nothing and removes nothing** (`settle`). 0.50 re-made the ground stage
  there; the next Redo then brought Blender down. Never work on Blender's data inside its undo handler. 0.52
  carries the same correction.
- **QGIS**: arrows left of Refresh, the Ridge menu, Ctrl+Alt+Z and Ctrl+Alt+Shift+Z (`dock.undo_last`,
  `HostSession.undo_last`). Steps are marked when the panel comes to rest. With edits waiting for Refresh it does
  nothing and says so (`edits_waiting`).
- A step's name is the session function's own (`hostsession.step_label`: "Set wall option") unless the app said.
- When it cannot follow (an older step, a merged file, during a background Refresh) the file is untouched and
  the panel says so (`SESSION.undo_said`). Off switch: Advanced, Testing.

### The retaining wall operation (0.54)

Fen tested it on Site A in 0.52 and found it unusable: a slope into the back of the wall and another at its
foot, the lower side not flat, "a jagged bump" far to the left, Start and End resetting. What he asked for
(261212): top and foot "should act like TIN break lines between the upper and lower operations"; level with the
uphill grade; existing ground where one side has no operation; no wall where nothing is retained; the ground
never steps; an offset for the whole wall's top and foot. `wallop.py` from `Shape` down is new; read its module
text and ARCHITECTURE §5.9 ("How the wall meets the terrain").

- **Break lines** (`_tile_with_breaks`): the footprint's outline (both faces, the ends) is cut into every tile it
  crosses, by CDT as `rails.exact_tile` does. **The tile's own edges are kept as constraints** (all that do not
  pass through the wall): triangulating the tile's points afresh laid triangles across its operations' rails and
  changed the ground 47 ft from the wall. Points are added beside the wall (the terrain's own grid, and along the
  neighbors' base outlines) where the tile's triangles are more than 0.02 ft off the ground wanted.
- **From the terrain as graded so far**, never again from the starting terrain for a whole side.
- **Held back point by point** (`_relate`): an operation is held back at a point when the straight way from the
  point to the nearest part of its base crosses the wall; less and less near the wall's ends. `neighbors()` (a
  list per side) is now only for what the panel says. Do not bring "the operations on the left" back into the
  grading: Pickleball Path is on the wall's right and comes round to its left.
- **`own_side` grades again, it does not correct.** Where an operation is held back the point is graded by the
  others from the starting terrain. Adding "with minus without" to the terrain as built carried the difference
  between an operation's mesh and its point-by-point grade (0.6 ft in Draft) into the pad.
- **`ground`**: from each face straight across to the nearest base on that side; none beyond: back to the ground
  as it was within Meets grade within; inside a base and behind one, nothing.
- **`grading.set_option`** took `WallStart`/`WallEnd` for numbers: `float("inside")`, an error nobody saw. Every
  wall option now goes through Refresh, save and reopening in a test.
- `Role` is still what makes an Alignment a wall (the + menu sets it); its field is gone from the panel, and the
  wall fields' `depends="Role=wall"` with it: `_GradingOperation.options` shows a wall `wallop.OPTION_KEYS` and an
  Alignment everything else.
- `SIGNATURE` is in the wall's signature, so a terrain graded by the old wall is done again at the next Refresh.

### Ridge always opens on its own (0.55)

**Fen's Blender had been in Bonsai mode all along without his choosing it**, and everything built and tested
here until 0.55 was tested standalone. `_auto_attach` attached Ridge to any Ridge project Bonsai had loaded; a
.blend saved with Bonsai's IFC loaded has Bonsai load it again on opening. In Bonsai mode his save went through
Bonsai's save operator (it failed on 261212, traceback cut off in the banner: `bonsai/bim/module/project/
operator.py` line 2044, `IfcStore.execute_ifc_operator`), and Bonsai's own Undo handler ran on the same file: the
best lead on the Ctrl+Z crash below. 0.55: `_auto_attach` opens that file standalone (once per file, said in the
panel); `ridge.reconnect` ignores a remembered "bonsai". Bonsai still has its own copy in memory; nothing of
Ridge's reads or writes it. **Please do not bring automatic attaching back**; Fen's words: "totally out of Bonsai
on the front end".

### The wall after Fen's second test (0.55)

- **Square out to the first base** (`Shape._first_base`): from each point along the wall, a ray from its face
  on each side; the first base met gives that side's own grade at the wall and the edge of the ruled surface.
  Replaces 0.54.0's "nearest base to each ground point within 50 ft" (which ran over a path's slopes) and a
  distance limit built in between (never delivered).
- **Ends** (`_meet_at_ends`, `_end_lengths`): the plan's high and low are clipped by two ramps from the meeting
  height at the wall's built end. `extended()` now takes the lengths, which the Shape works out from the grades
  at the drawn ends (so `_build` runs twice for an end that tapers past it).
- **`solid`** takes everything from the Shape (the same points, heights and corner as the terrain's footprint);
  a stepped top repeats a point at two heights for each riser (`retaining._strip` then makes an upright quad and
  two triangles without area: harmless so far, look if a mesh check objects).
- `WallStartLength`/`WallEndLength` are still declared (old files have them) and no longer read.

### The wall after Fen's third test (0.56)

Fen: "The retaining walls are working really well, just a few minorr issues."

- **The hole and spike at the corner.** At a corner the ray square out from the face missed the pad beside it
  and met a base 20 and 49 ft off (neighbours: 1.4 ft), so the foot was 0.4 and 1.1 ft low for one point.
  `_first_base` now takes the nearest base on that side (not across the wall, ahead of the face) when the ray's
  is much farther (more than three times and 3 ft more).
- **A tile is cut to its own square.** `apply` passed `run.start.box(key)`, which is 5 % of a tile wider than
  the tile; `grading.grade_tile` passes the bounds of the tile's points, and so does the wall now. With the wide
  square, points on the tile's real edge were not seen as edge points and the wall's outline was cut past the
  edge: a fan of triangles over the neighbouring tile. In since 0.54; found by a test of the ground past a wall's
  end that happened to run 0.6 ft from a tile's edge. **Any new code that cuts into tiles should take the
  square from the tile's points.**
- **`WallDaylight`** (1 in 3) replaces `WallBlend` (a distance): where no base is met, and past the ends, the
  ground runs from the wall's height to the ground as it was at that slope (`_to_ground`). `WallBlend` stays
  declared in `profile.py` and is not read.
- **The mesh** (`_tile_with_breaks`): a tile's own edges are still kept as break lines (0.54: without them a
  pad's edge stopped being an edge 47 ft away), except an edge with an end the wall moved, or a long edge along
  which the wall changes the ground (looked at 7 points; only long edges are looked along, because each point
  costs a regrade of the held sides: looking along all of them made the wall six times slower). Candidates for
  new points are a grid no coarser than 2 ft; every one the wall moves goes in, with the unmoved ones within
  1.6 cells, and rings round each end.
- **A stepped top** is level within the wall's thickness plus a foot of a corner.
- Left by design: where a held-back slope would have met the ground, a hump of up to 0.15 ft (`own_side`
  blends between a 0.15 and a 0.45 ft difference, to keep mesh-against-point differences out of flat pads).
  Narrowing that band is the next thing to try if Fen sees it.

### The panel and Blender's Refresh (0.56)

- **Refresh runs in the foreground in Blender unless the preference is switched on** (default changed). Fen:
  "when I refresh the entire ridge panel goes away ... would prefer the panels to just stay as they were"; he
  accepted "greyed out". I did not build greyed out: some 47 places in `ui.py` read the IFC while the Refresh
  thread writes it, and a greyed panel is still drawn. What he remembered as "before" was Bonsai mode, where
  the background Refresh was never allowed. If background Refresh matters later, the panel needs to draw from
  a snapshot taken on Blender's thread, not from the model.
- **General › Exports** (`panel.EXPORT_CARETS`): "Linework (DXF)" and "AR", each a caret, all closed at first;
  the rows are the old `cad_export` (from General) and `ar` (from Advanced). **Phases and Design states** each
  under a caret (`panel.GENERAL_CARETS`), open at first. Blender remembers layout panels in the file; QGIS's
  two carets use QGIS's own saved state (the rest of the QGIS panel does not remember carets).
- **Labels has a show/hide checkbox** (`SHOW_SWITCHES["labels"]`): QGIS hides the layer; Blender's spots are
  drawn over the view, so `labels.spot_marks` gives none while it is off.
- **Spot elevations by clicking on the terrain in Blender** (`lists.RIDGE_OT_spot_click`, modal, keeps placing
  until Esc or a right click; the ground is found as the drawing tool finds it).
- **The project was opened twice at each start** (his diagnostics): `ridge.reconnect` leaves a project that is
  open already alone.

### Open: Ctrl+Z stopped Fen's Blender (0.52, 261212)

macOS report: `EXC_BAD_ACCESS` at address 0 on the main thread, `wm_event_do_notifiers` → `scene_graph_update_tagged`
→ `DEG_graph_build_from_view_layer` → `build_object_data_geometry` → `DepsgraphNodeBuilder::build_materials + 52`.
That reads a mesh's (or curve's) material array: an array pointer of nothing with a count above zero. Site A,
a Retaining wall operation selected, a wall option just changed. **Not reproduced headless** with his file in 0.52's
code or 0.53's (options changed, Refresh, the wall switched off, Undo and Redo, `evaluated_depsgraph_get().update()`
after each). Unknown: which object, and whether Ridge swapping an object's data (`display._put_data`) or removing
materials between Blender's steps is what Blender's Undo cannot put back. Because of it the join is **off by
default** in 0.53 (`Scene.ridge_undo_on`). The Undo tests force the depsgraph after every press.

## Please check hardest

1. **Undo in a real window.** The tests press Blender's real Undo and Redo and compare every entity of the file,
   thirty presses at random. What they cannot reach: the timer that runs `undo.settle` (they call it), Undo in
   Edit Mode, the two arrow buttons' own timer (`undo._later`), Undo during a background Refresh.
   Also untested there: the step a background Refresh asks for from its timer (`undo._push` under a window), and
   Undo back past opening or closing a project (Blender puts the old scene back, Ridge says it cannot follow).
   `undo.NO_STEP` was chosen by reading the operators' names and code: one that does change something and is
   named there would be left out of Blender's steps (its change would ride in the next step).
2. **`history._guard`**: the nested transaction's operations are joined to Ridge's when it is ended. If
   IfcOpenShell ever batches inside a nested transaction, look again.
3. **`undo._keep` deep-copies `session.loaded` at every step.** Fine at Site A' size; on a project with tens
   of thousands of plants, measure it.
4. **`zones.follow_operations`' early return** relies on the `except` below it restoring the area when a re-zone
   fails part-way.
5. **`soils.skirt`'s Fill band**: straight between the wall's points, as every band is. Where the ground crosses
   the surveyed line inside a step the crossing itself is not a point; the bands still share their edges.
6. **`_put_data` on a curve in Edit Mode** (reading a curve's points there gives them from before the edit).
7. **`stations.mend_arcs`** changes only an arc that fails to meet the next segment and would meet it the other
   way round; one it cannot mend is said in the log.
8. **The wall's reach**: `SHADOW_FT` 150 (how far a base may be and still be held back, and how far a ray looks
   for its first base) is a guess that fits Site A. A first base 100 ft off, with nothing between, is run
   across to and nothing says so.
9. **`Shape._relate` near the wall's ends**: "held back less and less" is a blend by how far along the wall the
   way to the base crosses it. It keeps the ground from stepping where the wall stops; whether it is what a
   designer expects round a short wall is for Fen's eye.
10. **What a window shows and no test does** (0.54): Fen saw the terrain's surface gone after a contour switch
   (back after Draft/Exact) and the ground open with a wall. Headless, on his file, Check the view finds nothing,
   before and after 0.54. `_on_contour_rows` calls `build_view` from inside a property's update, as eight other
   switches do.
11. **Drawing after a terrain change** is the whole view (ARCHITECTURE §18, first item): 10 of 11 s on Site
   A for one changed tile. The largest thing left to make faster.

12. **0.56's wall mesh on a large site.** Measured only on Site A (one tile changed, the wall's own work
   about as before). A long wall across many tiles adds a 2 ft grid of candidates over the whole zone of each.
13. **The click tool for spots and the foreground Refresh** have only run through stand-ins for Blender's event
   and layout (no window here).

## GitHub issues (principle 16)

- **#28, QGIS crashes at start with Ridge installed** (a colleague's Mac: QGIS 4.4.0, Qt 6.11.3, Ridge 0.33.4).
  The crash report is an attachment this session could not open. What is known: it happens at the project
  chooser, not while plugins load, and not when Ridge's dependencies are missing, which points at one of the
  compiled libraries Ridge installs meeting QGIS's own copy. Needs the crash report's crashed thread, and a
  try with the current build. **With Fen.**
- **#5, the daylight edge and the grading differ** where grading reaches daylight and then resumes (reported
  23 Nov, a much older build). Needs its screenshot and a word on whether it still happens. **With Fen.**

## A reviewer's perspective

Written for whoever builds Ridge next; opinions, held with the confidence of two reviews and seven builds and no
more.

**What is strong.** One file, two editors, the logic in one core: it holds. Almost every fault I fixed was fixed
once, in the core, for both apps. The panel described once (`panel.py`) is the best idea in the code after that;
0.56's panel changes were a few lines there and a few in each app. The tests named after Fen's own sentences are
worth more than their coverage: they record why. Keep quoting him.

**Where the faults came from.** Three patterns account for nearly everything the reviews found.

1. *Doing again what had not changed* (principle 15). Writers that returned "how many exist" as "how many
   changed", drawers that deleted and re-made, lists of kinds to pass over that a new kind was never added to.
   The cure that worked was structural each time: compare by content in one place (`_put_data`, `_same`), make
   the safe case the default (`ELEMENT_KINDS` lists what IS the user's work), and one test for everything at
   once (the quiet Refresh). New drawn things should go in that test's project the day they are written.
2. *Pointwise patches on a surface problem.* The retaining wall took three builds because its first form
   re-heighted points, then corrected point by point, and each correction leaked somewhere else (a pad 47 ft
   away, a path's far leg). It settled when it became geometry: faces as break lines, a ruled surface to the
   first base, slopes instead of distances. Fen's own rules were better than mine both times ("hit the first
   operations base rail and then stops"; "by the slope rather than distance"): he thinks in rails and slopes,
   as Civil 3D does, and the code is soundest where it does too. His "four rails" idea (top of wall, bottom,
   soil line behind, soil line in front, and the slopes) is the natural next form of `Shape`: it already has
   those four lines inside it.
3. *What only a window shows.* Everything here was tested headless. That finds logic faults reliably and finds
   nothing about EEVEE, the depsgraph between Blender's own steps, timers, or a Mac's Qt. The Ctrl+Z crash, the
   terrain "gone" after a contour switch and issue #28 are all of that kind and all still open. Check the view
   (Advanced › Testing) was built to run in his window for this reason; ask him for its output and for Copy
   diagnostics, which settled more than one question at a glance (`mode: bonsai`; "Opened" twice).

**What I would do next, in order.**

1. *Merge.* Seven branches stacked on a main that is eight versions behind is the largest risk in the
   repository today. Nothing in them is experimental except the Undo join, which is off.
2. *Draw only what a terrain change touches* (§18, first item). A Refresh that changes one tile spends ten of
   its eleven seconds drawing the whole view, about half of that the ground's solid. This is what Fen feels
   every time he moves a wall, and now that Refresh is in the foreground he will feel it more.
3. *Settle the Ctrl+Z crash in his window* with the Undo join still off, now that Ridge is never in Bonsai
   mode. If it is gone, Bonsai's Undo was the cause and the join can be offered to him to try.
4. *The big files.* `dock.py`, `lists.py`, `ui.py` and `hostsession.py` are each thousands of lines, with rows
   handled in long `elif` chains. Every panel change costs a search. Splitting by section, and one description
   of a list for both apps, would make the next fifty requests cheaper. It needs his go: it changes nothing he
   can see.
5. *Bonsai mode.* Fen does not use it and asked to be kept out of it. It is still there by hand, with its own
   save path and tests. Decide with him whether it is kept; half-supported is the worst state for it.

**On working with Fen.** He tests within the hour and reports precisely, with pictures. Agree the behaviour in
his words before building; he will often simplify it. Tell him plainly when something was not tested or was
built differently from what was said (0.56's Refresh). He is rolling Ridge out in the office: a colleague's
QGIS already crashes at start (#28), on an old build; that one deserves a real answer before the rollout.

## How this was tested, and what was not

- Every build: the three suites in full (0.56: core 596 passed and 19 skipped; QGIS 218; Blender 253), by hand,
  because GitHub's checks fail on the account's billing limit. Every fault Fen reported has a test that failed
  first.
- On his own files (Site A, four saves of 11 and 12 Dec, kept out of the repository): Refresh, the wall
  on and off compared sample by sample at five distances, Undo and Redo of a terrain change, the view's
  self-check, timings.
- Not tested, anywhere: a real Blender or QGIS window; EEVEE and Material Preview; a Mac; Bonsai present for
  real (a stand-in only); two people saving at once; a site much larger than Site A.
- Known unsteady tests in the sandbox, each passing alone: QGIS's
  `test_the_cross_section_pulldowns_have_their_pencil` and `test_new_contours_only_where_the_ground_moved`
  (aborts inside Qt in a full run); several Blender panel tests depended on the tab or switch an earlier test
  left (three were fixed to set their own).

## Housekeeping left for Fen

- Branches only he can delete: `build-0.26`, `build-0.27`, `plants-0.25.0`, `speed-0.23.2`.
- GitHub Actions: the billing or spending limit.
- A commit named "0.54.1" sits in the history between 0.54 and 0.55; it was never delivered and 0.55 replaced
  what it did.

## Not done, and why

- A list described once for both apps (the review's R2), the four very large files split by feature (R3),
  Ridge's actions as QGIS Processing algorithms (R8): each a build of its own, waiting for Fen.
- GitHub's automatic checks still fail on the account's billing limit: every suite was run by hand.
- One QGIS panel test (`test_the_cross_section_pulldowns_have_their_pencil`) sometimes aborts inside Qt in the
  sandbox, at a button click. It passes on a rerun and on other runs. If it aborts on a real machine, it is real.

## Measured (Site A, a two-core sandbox; a Mac is faster, the proportions hold)

| | 0.48 | 0.53 to 0.56 |
|---|---|---|
| Refresh, nothing changed (Blender) | 15–40 s | 0.5 s |
| Refresh, nothing changed (QGIS) | 1.7 s | 0.5 s |
| Open (Blender) | 60–78 s | about 20 s from the second time |
| The ground's solid | 384,000 faces, 15–17 s | 51,000 faces, 3 s |
| Save (Blender) | 21 s | 5–8 s |
| The ground closed under odd work areas and sections, Soils on | 3 of 15 cases | 26 of 26 |
