# Ridge 0.23.1: independent review

4 December 2026. Reviewed: `main` at 0.23.1 (commit 4670dba), on Fen's Site B project
(2,160 plants of 65 species, 2 TINs, 11 context layers, 38 MB IFC).

Nothing in the repository was changed. This is findings and recommendations only.

## How to read the numbers

Timings were measured headless on a Linux server: Blender 5.3 (Fen's version) and QGIS 3.34
(Fen runs 4.4; 3.34 is what this server has). A Mac will be faster in absolute terms. What
carries over is the proportion: where the time goes, and what gets redone when nothing changed.

## The short version

1. **Ridge redoes everything on every Refresh, in both apps.** With nothing changed, Refresh takes
   17 s in QGIS and 22 s in Blender. Moving one plant and refreshing takes the same 22 s. The core
   knows nothing changed (the terrain is skipped), but each app then rebuilds its whole view.
2. **Plant data is read from the IFC again and again.** Each of the 2,160 plants has its
   properties looked up 10 or more times per rebuild, and nothing is remembered between clicks.
   This is behind the slow Plantings list (2 s per click) and most of the slow open and Refresh.
3. **The billboard problem has a specific cause**, described below. It is a bug, not a limit of
   Blender.
4. **Working Together has two real failures** on this file: two people who both refresh grading
   cannot both save, and two people clicking different eyes get a conflict.
5. **The architecture is holding up better than the file sizes suggest.** The rules in
   CONTRIBUTING.md are mostly followed. The structural weakness is the panel lists, which are
   written out three times (core, QGIS, Blender).

## 1. Performance

### What was measured

| Action | QGIS 3.34 | Blender 5.3 |
|---|---|---|
| Open | 12 s | 21–24 s |
| Refresh, nothing changed | 14–17 s | 22 s |
| Refresh after moving one plant | not measured | 22 s |
| Save | 17 s | 41 s |
| Click a type or species in Plantings | not measured | 2.0 s |
| Change the plant render style | n/a | 14–15 s |
| Each view move with Billboards on | n/a | 0.5 s (0.012 s with Simple) |

### Where the time goes

**A. The view is rebuilt whole every time (largest item).**
- QGIS: `refresh` ends with `load_layers`, which rebuilds every layer's features. The Plants layer
  alone is 6–7 s of each Refresh.
- Blender: `refresh` ends with `build_view` (13–17 s). Inside one rebuild the panel lists are
  worked out twice in full (about 2.5 s each) and partly a third time.
- Blender Save runs Refresh (which rebuilds the view), writes the file, then rebuilds the view a
  second time. That is why Save is 41 s.

**B. No memory of what the file says about each element.**
Plant status, phase, visibility, position, type and life-cycle values are each read with
IfcOpenShell's general property lookup, per plant, per question, per rebuild. A large share of
the time in the plant code is inside that one IfcOpenShell function.

**C. Work done before checking whether it is needed.**
The core regrade spends 3.0 of its 3.4 s working out how far each TIN reaches, then discovers
nothing changed and skips. The check should come first.

**D. The Plantings list rebuilds itself on every click.**
Opening a type or picking a species refills the whole list, which works out the status of all
2,160 plants again. ARCHITECTURE §17 already suspected this ("if it shows as a pause on every
pick…"). It does.

### Billboards and the blue lines

Cause, confirmed by measurement:
1. Each of the 2,160 plants is its own Blender object with a "Locked Track" constraint pointing at
   a hidden marker that Ridge moves to the viewport's eye 20 times a second.
2. **The blue lines are Blender drawing one "relationship line" from every constrained plant to
   that marker.** 2,160 lines to one point.
3. Every time the marker moves, Blender reports all 2,160 plants as "moved". Ridge's own
   handler takes that to mean the person moved them and re-snaps every plant to the ground,
   sampling the terrain one plant at a time. That is 94 % of the 0.5 s per view move.

Quick fix (small): ignore constraint-driven changes in the handler, and switch relationship lines
off for these objects. That removes the lag and the lines.

Proper fix (medium, a design change): draw each species as one object whose plants are instances
turned towards the eye inside Geometry Nodes. 65 objects in place of 2,160, no constraints, no
lines, and every rebuild gets faster too. This changes how plants are selected and moved in
Blender, so it needs a conversation first.

### Recommendations, in order

| # | Change | Size | Expected effect |
|---|---|---|---|
| P1 | Billboard quick fix (handler ignores constraint updates; no relationship lines) | Small | View moves back to normal; blue lines gone |
| P2 | Regrade: check "did anything change" before working out reach | Small | About 3 s off every Refresh and Save, both apps |
| P3 | Blender Save: one view rebuild, not two; lists worked out once per rebuild, not two or three times | Small | Save roughly halves |
| P4 | An element index in the core: each element's Ridge properties read once, kept until that element is edited | Medium | Plant-heavy steps several times faster everywhere |
| P5 | Plantings list: keep counts between clicks; open/close a row without refilling | Small–medium, easier after P4 | Clicks from 2 s to well under 0.2 s |
| P6 | Refresh redraws only what changed: the core reports which elements and tiles changed, each app updates those | Medium–large | Unchanged Refresh near-instant; one-plant move a second or two |
| P7 | Changing render style restyles plants only, no full rebuild | Small after P6 | 14 s to about 1 s |
| P8 | Speed tests: a few timed checks on a 2,000-plant sample so this cannot creep back | Small | Protects all of the above |

P1–P3 are safe and independent. P4 and P6 are the two that change how the code is organised and
are where most of the gain is.

## 2. Working Together

Simulated two people on Site B with Ridge's own merge code.

| Scenario | Result |
|---|---|
| Each moves a different plant | Works. Second save 10 s. |
| Both move the same plant | Works as designed: theirs kept, conflict listed. Save 20 s. |
| Each adds a plant | Works. |
| One refreshes grading, the other moves a plant | Works. |
| **Both refresh grading (each switched a different TIN off)** | **Second person cannot save.** Message: "0 conflicting change(s); nothing was saved". |
| **Each clicks a different eye** | **Conflict.** Second person's choice is set aside. |

**Both refresh grading.** The terrain tiles are derived data, but they live in the shared file, so
two regrades collide entity by entity and the merge tool gives up. This is the biggest risk to
the multi-user goal. Fix (medium): when terrain collides, don't merge it. Take both people's
operations (which do merge), then rebuild the terrain from them. Rule 4 already says terrain is
regenerable; the merge should use that.

**Eyes.** All hidden items are one list in one value on the project (`Ridge_Project.Hidden`). That
is exactly what rule 9 says not to do. Slope classes and plant type defaults are stored the same
way. Fix (small): one property per hidden item. Worth asking separately whether an eye click
should mark the project as changed at all.

**Speed.** Every merged save costs 10–20 s on this file. Acceptable for now.

## 3. The six questions in the brief

**1. Does the code follow §2.1 and CONTRIBUTING.md?** Mostly yes.
- No QGIS or Blender imports in the core. Properties are declared and tested.
- Rule 9 broken in three places (above).
- "Don't hang attributes on the project": `merge` and `team` hang seven (`snapshot`, `base_fp`,
  `base_time`, `base_counts`, `session`, `team`, `last_conflicts`). Small.
- `project._set_pset` (a private name) is called from 60 places outside the project; 0.8.0 made `set_pset` the public name. Small, mechanical.

**2. Is logic leaking into the hosts? Where do the panels drift?**
- Leak is modest. The hosts call IfcOpenShell directly in about 80 places, mostly Blender's
  `lists.py`, `display.py` and `edits.py`.
- The drift risk is structural: every panel list exists as a function pair in `panel.py`,
  methods in `hostsession.py`, a provider class in QGIS `dock.py` (15 classes, 1,700 lines), and
  branches in Blender `lists.py` (133 `if key == …` checks). Adding a list means touching four
  files in three styles.

**3. Is the IFC model sound?**
- Site B fails the schema check in two places: a TIN break line with a single point is
  written as a curve with an empty segment list. Small bug; needs a test.
- `tools/validate_ifc.py` prints "%s" in place of the problem text. The validator itself is
  failing silently. Small.
- Many values are JSON text inside a property (`Params`, `Events`, `Mix`, `Stations`, `Points`).
  They merge and round-trip, but other IFC software sees opaque text. Plant events per phase is
  the one I would move to standard IFC (tasks) first. Medium; not urgent.

**4. Where is the core too big? What to split, in what order?**
- `hostsession.py` is already seven mixins in one file. Split into one file each: mechanical.
- The real fix is a **list registry**, the same pattern as the operation-kind registry from
  0.8.0: each list is one class in the core (items, options, set, add, remove, rename,
  reorder), and each app supplies only what is truly its own (the eye, selecting in the view).
  That shrinks `panel.py`, `hostsession.py`, `dock.py` and `lists.py` together and ends the
  drift. Large; do it one list at a time, Plantings first, since it needs rework for speed anyway.
- `tin.py` (1,514 lines) is the next candidate. Lower priority.

**5. Are the tests and error handling adequate?**
- 618 tests. Blender: all pass on 5.3. Core: all pass. QGIS: three of four chunks pass; the
  fourth crashed on this server's QGIS 3.34 after 26 tests with no message. Cause not
  established; may be this server.
- Gaps: no speed tests, no two-person test for terrain, no test that runs the validator on a
  real project.
- Error handling is good. Of about 320 handlers, nearly all log or show the error. A few in
  Blender's `labels.py` return quietly.

**6. Biggest risks in §17 and §18?**
1. Working Together "untested with real people" plus the two failures above.
2. "A Blender open changes the House pad": any false edit becomes a false conflict once two
   people share a file. Worth finding before real multi-user use.
3. Plants as one Blender object each. Billboards, Complex plants and by-distance levels all push
   against this.
4. "Blender memory per project opened": unresolved; matters for long sessions.
5. The live preview (§18 "Performance, next") is the right idea, and P6 is its foundation.

## 4. Hunches, not verified

- Fen's `.blend` holds 3,794 objects and 1,320 meshes; a fresh open of the same IFC makes 2,590
  and 118. Some of the difference will be Fen's own models, but it is worth checking whether old
  Ridge meshes are being left behind.
- Opening a file runs an upgrade step (`regroup_by_species`, 0.8 s) every time, though the file
  is already current.
- The per-entity overhead inside IfcOpenShell (a version lookup by text pattern on every
  property read) is about 15–20 % of plant time. P4 sidesteps it.

## 5. Suggested order of work

1. **Quick wins, one build:** P1, P2, P3, the eye storage, the single-point break line, the
   validator message. All small, all independently testable.
2. **Decide together:** P4 + P6 (the element index and redraw-only-what-changed), and plants as
   instances in Blender. These are design changes.
3. **Then:** terrain merge by rebuild; the list registry starting with Plantings; speed tests.

## 6. What was built from this review (0.23.2, 0.24.0, 0.24.1)

| Finding | Done in | How |
|---|---|---|
| P1 billboards | 0.23.2 | `snap_to_ground` only for plants that moved in plan; handler uses the object itself; relationship lines off |
| P2 regrade checks first | 0.23.2 | `regrade._cover_if_changed` |
| P3 Save draws once | 0.23.2 | Blender `_save`; `lists.one_pass` |
| P4 element index | 0.24.0 | `ridge_core.pset_cache` |
| P5 Plantings clicks | 0.24.0, 0.24.1 | remembered properties; a click only selects |
| P6 redraw only what changed | 0.24.0, in part | an unchanged Refresh redraws nothing; a changed one still redraws all |
| P7 render style without a rebuild | not done | |
| P8 speed tests | in part | tests count the work (reads, redraws, reach); no timed test on a 2,000-plant sample yet |
| Both refresh grading | 0.24.1 | terrain rebuilt after the merge |
| Eyes | 0.23.2 | `Ridge_Hidden`, one property each |
| Single-point curve, validator | 0.23.2 | |
| List registry, JSON in properties, attributes hung on the project | not done | |

A lesson from this work worth keeping: the first version of the element index did nothing at all
(the cache was keyed by Python's `id()` of `element.file`, which is a new object on every access,
and a project's first model was never registered), yet every test passed and the first timings
looked better for other reasons. It was caught only because a profile still showed IfcOpenShell's
lookup. A cache needs a test that counts real reads, and a measurement that names the function.
