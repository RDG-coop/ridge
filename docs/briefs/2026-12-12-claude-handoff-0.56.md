# Handoff: Ridge, to the instance that takes it on (12 Dec 2026, at 0.56.0)

Written by the Claude instance that built Ridge from 0.2 to 0.48 (Nov to 11 Dec 2026), at Fen's request, as he
moves the project to another account. It also carries the findings of the second instance, which reviewed Ridge
and built 0.50 to 0.56 (11 to 12 Dec); its own brief is `docs/briefs/2026-12-12-claude-reviewer-brief-0.50-to-0.56.md` and
is worth reading whole. The conversations behind all of this stay on the old account, so this file is meant to
make up for them: who Fen is and how he works, what was decided and why, where everything is, and what is open.

**Read in this order**: this file; `CLAUDE.md` (the map of the code); `docs/ARCHITECTURE.md` §2.1 and §2.2 (Fen's
principles and the rules the reviews left; check every change against them); `CONTRIBUTING.md` (the rules that
protect his data); the top of `docs/STATUS.md` (each version, newest first); the reviewer's brief. Then whatever
part of ARCHITECTURE the work touches: it is long (2,700 lines) and is the record of every design decision, with
a dated decision log at the end (Appendix A).

---

## 1. Fen, and how to work with him

**Who.** Fen (he goes by Fen; GitHub `fenjoh`; RDG email [email left out]) is a landscape designer
at **Regenerative Design Group (RDG)**, not a programmer. Ridge is RDG's own design system; he is rolling it out to
the office (a colleague, GitHub user baswein, filed issue #28). He knows Civil 3D, QGIS and Blender deeply as a
designer, thinks in rails, slopes, bases and break lines, and is usually right about how a terrain tool should
behave. When he describes behaviour in his own words, that description is the spec; he often simplifies what was
proposed.

**His machine.** A Mac (Apple Silicon): QGIS 4.4.0 on Python 3.12, Blender 5.3 (Bonsai 0.9 installed, but he does
not use Bonsai mode; see §4). He tests within the hour of a delivery and reports with screenshots, the panels'
**Copy diagnostics** output, and Ridge's log files (`<user> (Blender on Mac) - <project>.txt`). Read the
diagnostics closely: `mode:`, the last refresh's timings, "Opened" twice, and the recent log have each settled a
question at a glance. The new account is cleared to work on his desktop PC; its operating system and what is
installed on it are not known to me (see §8).

**How he likes to work** (each of these he has said, some more than once):

- **Plain words.** Explain in a designer's terms, show results (pictures, numbers), keep chat short. Tables and
  short bullet lists are fine; jargon is not. Status text in the interface is plain too.
- **Check in before building, every time** (261212, twice: "Just a reminder to always check in before
  building"; "Lets discuss before you build"). Say what you are about to build and wait for his go, even when he
  says "any ideas?". For a design question, lay out options with a recommendation first.
- **Ask before changing a settled design decision**; check in before any major rewrite (principle 10).
- **Civil 3D's way first** for terrain methods; ideas beyond it are offered as suggestions (principle 11).
- **Every bug he reports gets a test that reproduces it first**, then the fix (principle 8). Name tests after
  what he said and quote him in docstrings and docs: the reviewer rightly calls these quotes the most valuable
  record in the repository ("they record why").
- **Never fail silently** (principle 6 and 7): anything skipped, impossible or guessed is said in plain words in
  the panel or the log.
- **"Nothing should refresh that hasn't been changed, unless necessary"** (principle 15, 261211). The first
  thing to check in any change; guarded by the quiet Refresh test in each app (§5).
- **At every build, read the open GitHub issues first** (principle 16, 261212):
  `gh api "repos/fenjoh/ridge/issues?state=open"`. Address each (test, fix, a comment naming the version), or
  bring it to him with what is known.
- **"Please never stop the tests unless I explicitly ask you to."** A full run is long (§6); let it finish. A
  message from him mid-run is not a stop; only an explicit "stop that run" is.
- **Tell him plainly when something was not tested, or was built differently from what was said.** He took it
  well each time it was said up front (0.56's foreground Refresh instead of "greyed out"); he notices at once
  when it is not.
- **Be honest about what headless tests cannot see** (a real window, EEVEE, a Mac's Qt, Blender's depsgraph
  between steps). Ask him to run Advanced › Testing › Check the view and send its output.
- He likes being told what comes next and what a build contains before he installs it, and a short summary when
  it is done. He is generous and appreciative; match his warmth, keep the substance first.

**Git and GitHub rules he set** (keep to them exactly):

- Work on a branch (`build-0.NN`) and open a pull request; merge only when he asks. Commit as
  `git -c user.name=Fen -c user.email=250031752+fenjoh@users.noreply.github.com commit`.
- **No force pushes. Never delete branches**: he deletes them himself. **Keep `ifcmerge-bin`** (CI writes the
  ifcmerge programs there and `tools/build.py` fetches them).
- **His files are private and never committed**: the Site A project (IFC, .blend, .qgz, DEM, point cloud,
  DWG; on RDG's shared drive), Site B, shapefiles, scans, SOCMA data, anything he uploads. Tests use the
  made-up sample site (`tools/make_sample_site.py`); his data is used locally when he provides it.
- PRs were opened through the REST API (`gh api repos/fenjoh/ridge/pulls --input <json>`); the GraphQL side of
  `gh` was blocked in the old environment. GitHub Actions fail on the account's billing limit: every suite has
  been run by hand before each delivery.

**Delivering a build** (what he expects every time):

1. All three version numbers bumped together: `qgis/ridge_qgis/metadata.txt`, `blender/ridge_blender/
   blender_manifest.toml`, `core/src/ridge_core/__init__.py` (`tools/build.py` refuses when they differ).
2. Docs kept current: `docs/ARCHITECTURE.md` (header line; a section for the feature; §17 flags; §18 deferred
   items; a dated Appendix A row), the top of `docs/STATUS.md`, and `CLAUDE.md`'s layout table and "Current" line.
3. Ruff clean: `ruff check core/src qgis/ridge_qgis blender/ridge_blender && ruff format --check core qgis blender`.
4. The full run passes (§6).
5. `python tools/build.py`, then send him `dist/ridge_qgis-X.zip` and `dist/ridge_blender-X.zip` (both plugins
   have an "Update from zip" button).
6. A short message: what is in it, in his terms; what was not tested; what to try first.
7. When he asks to release: merge the PR into `main`, then on GitHub, Releases › Draft a new release, tag
   `v0.NN.0` on `main`, attach the two zips.

---

## 2. What Ridge is (one paragraph; ARCHITECTURE §1 has the rest)

One **IFC 4.3** file holds a landscape design: terrain (the DEM is the terrain truth; the IFC holds a verified,
zoned TIN of it), terrain operations (Areas, Alignments, TIN surveys, retaining walls) graded in list order into
each phase's terrain, plants (a species library, models, growth), hardscape, structures, soils, GIS context,
point clouds, phases and design states. **QGIS** (plan) and **Blender** (3D) are two editors of the same file.
All logic is in **Ridge Core** (`core/src/ridge_core/`, pure Python on IfcOpenShell, tested headless); the two
plugins are thin. The panel is **described once** (`panel.py`) and drawn by both apps, in five tabs (General,
Geo, Bio, Anthro, Lib) under one Ridge caret. Saving merges another person's or app's save (ifcmerge).

---

## 3. History in brief

- **0.2 to 0.33 (Nov to 6 Dec)**: the foundation (0.8.0 after an outside review), the grading engine
  (armatures, stations, cross-sections), planting, Working Together, assemblies, sections, soils, carbon,
  Clearing, Structures, Ridge Points. ARCHITECTURE Appendix A has every step.
- **0.34 to 0.43**: cross-sections as recipes, retaining walls on cross-sections, the profile preview, fillets
  per corner, the five tabs, the DXF export, Alignment profiles (0.42), the office's coordinate system and the
  Work Area (0.43).
- **0.44 (10 Dec)**: Work Areas as a list, materials (Lib), labels apart; fixed issue #28's first crash.
- **0.45 (10 Dec)**: Save As fixed; deleting an iteration re-parents its children; phases and states as lists;
  a filter and search row over every list; spot elevations (Labels); context kept beneath the design; the
  overall limit of grading; the Retaining Wall **operation** (an Alignment with Use "Retaining wall", dividing
  its neighbors); the PDAL location row removed.
- **0.46**: stairs (free-standing, or between two stations of an Alignment), hardscape merging with seams (0.5 ft),
  architects' IFC buildings linked (their layers' visibility read from their file).
- **0.47**: habitat pattern, a first round of the ecology proposal (§7); a tabletop AR export (Apple's viewer stands
  a model on its lowest point, so the full-size file floated on sloping ground); a QGIS crash in Lib › Materials'
  preview.
- **0.48 (11 Dec)**: the retaining wall's stations (top, foot, face), its ends, its own + menu entry; Bezier
  Areas, Alignments and walls in Blender.
- **0.50 to 0.56 (11 to 12 Dec, the reviewer)**: two reviews; stabilising; "nothing refreshes unless it changed"
  everywhere; the ground closed whatever cuts it; hairpin alignments mended; Undo and Redo (Blender's off by
  default); the retaining wall rebuilt where it meets the terrain (three rounds of Fen's testing, now "working
  really well"); Ridge always standalone (never Bonsai mode by itself); General › Exports; spots by a click;
  Blender's Refresh in the foreground. Measured on Site A: Refresh with nothing changed 15–40 s → 0.5 s in
  Blender; the ground's solid 384,000 → 51,000 faces; Save 21 s → 5–8 s.

`main` is at **0.56.0**, with everything merged (the reviewer's PRs #37 to #43 in one merge, 04aa802).

---

## 4. Decisions that are settled (do not reopen without Fen)

Each is in ARCHITECTURE with its date and his words; these are the ones most likely to be second-guessed.

- **IFC is the single source of truth**; .blend and .qgz hold presentation only. **The DEM is the terrain truth**;
  everything derived (zones, rasters, contours, meshes) can be regenerated and flows one way.
- **Ridge is always standalone in Blender** (0.55; Fen: "totally out of Bonsai on the front end - Ridge always
  standalone"). Never attach automatically to a project Bonsai has loaded. Bonsai mode exists only by hand, and
  whether it is kept at all is an open question for him (§7).
- **Undo is joined to Blender's own** (0.53) and is **off by default** in Blender until the Ctrl+Z crash is
  settled (§7). QGIS has its own arrows and shortcuts.
- **A state's copy of an operation stays whole** (261211): no station-by-station overlay between states.
- **Large project files are not split** (261212: "keep as simple as possible").
- **Hairpin alignments stay usable**; nothing is ignored (`stations.mend_arcs`).
- **The retaining wall** (current form, 0.54 to 0.56; ARCHITECTURE §5.9 "How the wall meets the terrain"):
  its top and foot act as break lines between the upper and lower operations; from each face the ground runs
  square out to the first base met on that side, and stops; where no base is met, and past the ends, it slopes
  to the ground as it was at 1 in 3 (`WallDaylight`); existing ground where a side has no operation; no wall where
  nothing is retained; the ground never steps; each end tapers inside its length or past its end, the two sides
  meeting at a height between them. It is still an Alignment underneath (`Role` = "wall"; the + menu sets it), its
  own kind in the list. Stations set its top, foot or face (0.48). **Do not bring "the operations on the left"
  back into its grading** (an operation is held back point by point, `Shape._relate`: a path can come round to the
  other side). Fen's "four rails" idea (top of wall, foot, soil line behind, soil line in front, and their slopes)
  is the natural next form of `Shape`; it is not built.
- **Bezier lines** (0.48, Fen 261211): an Area, Alignment or wall drawn as a Bezier in Blender keeps its handles
  (`Handles`, `grading.handles_of`), is drawn back as a Bezier and graded along the curve (`armature.bezier`).
  "Dont want the bezier curves to affect the heights anywhere but retaining walls": elsewhere the points carry the
  heights, straight along the curve between them; a wall's top follows its curve, handles and all
  (`wallop.curve_top`), stations still overriding. QGIS edits the points (moved points keep their handles).
- **The panel is described once** (`panel.py`), both apps draw it, and its layout stays the same in both and from
  version to version (principles 5, 12–14: hover text on every control, one-line info lines). App-specific
  controls are "slot:" rows.
- **Ecology**: Ridge reports patterns and cites its sources; it does not score a design or claim which species
  are present. The method is kept current in the ecology proposal's "Methodology as built" (Fen asked for that).

---

## 5. What the reviewer found, and my view of it

The reviewer's brief is thorough and I agree with nearly all of it. Its three root causes are right, and I made
the first two:

1. **Doing again what had not changed.** My writers returned "how many exist" for "how many changed", drawers
   deleted and re-made, skip-lists missed new kinds. The structural cures (compare by content in one place:
   `display._put_data`, `layerstyles._same`; `view.ELEMENT_KINDS` listing what IS the user's work; the quiet
   Refresh test with one of every kind) are the right ones. **Every new kind of thing Ridge draws or writes at
   Refresh goes into the quiet Refresh test's project the day it is written** (`blender/tests/
   test_stable_blender.py::test_the_quiet_refresh`; the QGIS one is named in ARCHITECTURE §2.2 rule 9).
2. **Point-by-point patches on a surface problem.** My 0.45 and 0.48 walls re-heighted points; the reviewer's
   0.54–0.56 made it geometry (faces as break lines cut into the tiles, a ruled surface to the first base, slopes
   instead of distances), following Fen's own rules. That is the better form, and it is now what he has tested
   and likes. Read its module text before touching it.
3. **What only a window shows.** Everything here was tested headless. The open items of that kind (§7) need
   Fen's window: ask for Check the view and Copy diagnostics.

**What I checked of the reviewer's work** (12 Dec): `main` is 0.56.0 and ruff clean; the reviewer ran all three
suites in full on 0.56 (core 596 passed, QGIS 218, Blender 253), so I did not wait for a second full run before
handing off. My 0.47 and 0.48 work survived the rewrites (Bezier handles, `curve_top`, habitat, AR sizes). On the reviewer's "please check hardest" list:

- `history._guard` (item 2): reads correctly; a nested transaction is rolled back alone or joined on end. It
  replaces three methods on the model instance; if IfcOpenShell ever adds batching inside nested transactions,
  look again, as the brief says.
- `undo.NO_STEP` (item 1): **one I would move out**: `ridge.collect_sources` sets `ifc_dirty` (it rewrites the
  sources' paths in the IFC), so its change rides in the next step instead of being a step of its own. Small; a
  one-line change with a test, at the next build (check in with Fen first, per his rule).
- `undo._keep` deep-copies `session.loaded` every step (item 3): fine at Site A' size; measure before a
  large planting project.
- The remaining items (the wall's reach `SHADOW_FT` 150 ft, `_relate` near short walls, the 0.15 ft hump left by
  design, the wall mesh on a large site, the click tool and foreground Refresh untested in a window) are as the
  brief says: watch for them in Fen's reports rather than change them blind.

**Where I'd differ slightly**: the brief's item "split the four big files" (`dock.py` 8,000 lines, `lists.py`,
`hostsession.py`, `panel.py` 5,000+) is sound engineering but changes nothing Fen sees; he decided against
splitting *project files* and has not yet been asked about *code files*. Offer it with its cost and benefit, and
let him choose; do not fold it into a feature build.

---

## 6. Building and testing

**Setup**: `docs/DEVELOPMENT.md`. Three suites, each with its own Python: `core` (any Python 3.11+), `qgis` (the
Python QGIS runs on, with Ridge's deps beside it; keep QGIS's own numpy), `blender` (a Python 3.13 venv with
`bpy` from PyPI). The environment variables (`RIDGE_SITE_DATA`, `RIDGE_BLENDER_PYTHON`, `RIDGE_BLENDER_FIXTURE`,
`RIDGE_QGIS_PYTHON`, `RIDGE_IFCMERGE`, `RIDGE_SCAN`, …) are listed there. Without RDG's data, make the sample site
(`tools/make_sample_site.py`) and the Blender fixture (`blender/tests/make_fixture.py`).

**How I ran them** (a two-core Linux sandbox, about 8 GB):

    python tools/test.py core -- -q -k name        # quick, while working (also: cd core && python -m pytest tests/x.py)
    python tools/test.py qgis -- -q -k name
    python tools/test.py blender -- -q -k name
    RIDGE_TEST_JOBS=1 python tools/test.py         # the full run, before delivering: about 100 minutes there

- **Run only one app suite at a time**: QGIS and Blender processes together ran out of memory and the kernel
  killed one, which looks like a failed or empty chunk. Running the core suite beside an app suite also caused
  kills late in the work. On a desktop with more memory and cores this may not apply; check before relying on
  parallel jobs.
- **Never edit the working tree while a full run is going**: the Blender suite copies Ridge Core into the plugin
  at the start, and a later edit leaves the two out of step (one 0.47 chunk failed that way). Work in a separate
  `git worktree` meanwhile.
- `RIDGE_TEST_LOGS=<folder>` keeps each chunk's log; a chunk that crashed leaves a log with no summary line.
- Known unsteady in the sandbox (each passes alone): QGIS `test_the_cross_section_pulldowns_have_their_pencil`
  and `test_new_contours_only_where_the_ground_moved` (abort inside Qt in a full run). A QGIS abort can be a real
  bug: 0.47's was a panel timer running after the project closed (an exception raised inside Qt's event loop
  aborts the process); find the test that ran before it and the pair that reproduces it.
- A test that adds a tool or row to the panel usually means updating the "every panel draws" tests in both apps,
  the native panel order in Blender, and the QGIS + menu and list-buttons tests.
- Pictures: render the QGIS panel without a screen (`QWidget.grab`), and Blender views with Cycles in a test,
  and look at them before sending. Fen values seeing results.

---

## 7. What is open, in the order I'd take it

1. **GitHub issues** (principle 16): **#28**, QGIS crashes at start on a colleague's Mac (QGIS 4.4.0, Qt 6.11.3,
   on Ridge 0.33.4; at the project chooser; the crash report could not be read). Points at a compiled library Ridge
   installs meeting QGIS's own. Needs the crashed thread from the report and a try with the current build; it
   deserves a real answer before the office rollout. **#5**, the daylight edge and the grading differ where
   grading reaches daylight and resumes (23 Nov, an old build): needs its screenshot and whether it still happens.
   Both are with Fen.
2. **The Ctrl+Z crash in Blender** (0.52; `EXC_BAD_ACCESS` in the depsgraph reading a material array). Not
   reproduced headless. Now that Ridge never enters Bonsai mode by itself, ask Fen to try Undo with the join off
   and then on; if it is gone, Bonsai's own Undo handler was the cause. Rules 12–14 in ARCHITECTURE §2.2 hold
   what is known; never work on Blender's data inside its undo handler, never `ed.undo_push` inside an operator.
3. **Draw only what a terrain change touches** (§18's first item): one changed tile still redraws the whole
   Blender view, 10 of 11 s on Site A. Now that Refresh runs in the foreground, this is what Fen feels most.
4. **Retaining wall, small things Fen may raise**: a hump of up to 0.15 ft where a held-back slope would have met
   the ground (by design; narrow `own_side`'s 0.15–0.45 ft band if he sees it); `SHADOW_FT` 150 ft reach unsaid
   when a far base is run across to; behaviour round a short wall's ends. `WallBlend`, `WallStartLength` and
   `WallEndLength` are declared for old files and no longer read.
5. **Ecology** (`docs/briefs/2026-12-09-claude-ecology-proposal.md`): the corridor ratings' figures (25 % built, 50 %
   cover, a 100 ft gap, 10× length to width) are Ridge's starting points, marked so; they wait for Forman's and
   Klemens's own (Fen owns *Land Mosaics*; he will scan or paste passages). Then the proposal's steps 2–4: the
   species-group table, edges in section and their softness, barriers and crossings. **Keep "Methodology as built"
   current as it evolves** (Fen asked for that).
6. **AR**: the tabletop USDZ (1:200 by default) has not been tried on a phone; whether colours and both sides of
   faces come through is unknown. The full-size file floats by how far its lowest point lies below the standing
   point (said at export).
7. **QGIS timers**: other `QTimer.singleShot` callbacks in `dock.py` may run after a project closes, as Lib ›
   Materials' did (0.47); each should do nothing when `_ok()` is false.
8. **Waiting for Fen's go** (each a build of its own): a list described once for both apps (R2); the big code
   files split by feature (R3); Ridge's actions as QGIS Processing algorithms (R8); whether Bonsai mode is kept.
9. **Housekeeping for Fen**: branches only he can delete (`build-0.26`, `build-0.27`, `plants-0.25.0`,
   `speed-0.23.2` per the reviewer, plus any `build-0.NN` already merged); GitHub Actions' billing limit; a commit
   named "0.54.1" in history that was never delivered.

---

## 8. Moving to the new account and machine

- The new account needs access to `github.com/fenjoh/ridge` (read and push; PRs). Everything Ridge needs is in the
  repository; the old conversations are not.
- His desktop PC's setup is unknown to me. The core suite runs anywhere; `bpy` wheels exist for Windows, macOS and
  Linux; on Windows the QGIS suite needs the Python of the QGIS (OSGeo4W) install. `docs/DEVELOPMENT.md` was
  written for his Mac and the Linux sandbox; add what the PC needs there once it works.
- RDG's real data (Site A: IFC, DEM, scans) comes from Fen when a test needs it; keep it outside the
  repository and point the `RIDGE_*` variables at it.
- Ridge writes a log per user, app and project, and Copy diagnostics in each panel; ask for both whenever he
  reports a problem.

---

## 9. Words he uses (and what they mean in the code)

| His word | In Ridge |
|---|---|
| Operation | A terrain operation in the Terrain Operations list, graded in order: Area (`IfcEarthworksFill`/cut, a pad), Alignment (a Linear, `IfcAlignment` with a cross-section), TIN, Retaining wall |
| Base, rails, daylight | An operation's flat or sloped base outline; the lines it is graded along (`rails.py`); where its slope meets the ground |
| Stations | Points along an Alignment (or wall) carrying settings from there on (`stations.py`) |
| Armature | An operation's graded line after fillets or Bezier (`armature.py`) |
| Phase, design state, iteration | Time (`IfcTask`) and alternatives (`IfcGroup`); Base is the main state; iterations copy what they change; Promote, Flatten |
| Refresh | Apply edits and regrade what changed; Draft and Exact are the terrain's precisions |
| Rail preview | QGIS and Blender's preview of an operation's rails before grading |
| Zones | Project, property and background accuracy of the terrain TIN |
| Work Area | An outline the view is cut to (display only) |
| Lib, office library | Pulldown contents (plants, materials, cross-sections, CAD layers), and RDG's shared folder of them |
| Ridge Points | The separate point-cloud classifier plugin (`fenjoh` repo ridge-pcc); Ridge reads its GeoPackage |
| Check the view | Blender, Advanced › Testing: the self-check of what is drawn (`selfcheck.py`) |

---

## 10. Addendum (13 Dec 2026): what the new instance asked, and the answers

Written by the instance that took Ridge on, on its first evening, with Fen's go. It read everything above, asked
the instance that built Ridge five questions through Fen, and checked what it could. Nothing above is changed;
where this differs from it, this is later.

**Checked on 13 Dec**

- `main` is 0.56.0 with this handoff merged (PR #44); the three version numbers agree.
- **The two 0.56.0 zips Fen holds are `main` exactly**: every code and data file in both compared with the
  repository, none different. No rebuild is needed to stand behind them.
- The newest release on GitHub is **v0.44.0**; nothing from 0.45 to 0.56 has been released there.
- Only `main`, `handoff` and `ifcmerge-bin` are left as branches (plus the new instance's working branch), so
  §7 item 9's old branches are gone already. GitHub's checks still fail, on `main` as well.
- Issues #28 and #5 are unchanged, with no comments. **#28's crash report cannot be opened from a cloud session
  either** (it may reach only the repository, not an issue's attachment): Fen pastes its crashed thread.
- Documents that are behind, to be put right at the next build: ARCHITECTURE's header line says v0.48.0;
  `docs/DEVELOPMENT.md` describes QGIS 4.0.3, the counts of 0.8.1 and a full run of 10 to 15 minutes (§6 above
  says about 100); `CLAUDE.md` says Fen's QGIS is 4.2.3, §1 above says 4.4.0 (Fen to say which).
- **The suites have not been run by the new instance yet**: its cloud session starts without QGIS, Blender's
  `bpy` or IfcOpenShell. Setting them up waits for Fen's go.

**The environment of the last full runs** (the builder's, 0.48, 11 Dec, its Linux sandbox)

- Set: `RIDGE_SITE_DATA` (RDG's real sample site: the 2023 lidar DEM, 62 MB, and the Buildings, Driveway, Road,
  Property and Plants shapefiles), `RIDGE_SCAN` (the barn scan), `RIDGE_BLENDER_PYTHON`, `RIDGE_BLENDER_FIXTURE`
  (built from that site), `RIDGE_QGIS_PYTHON`, `RIDGE_IFCMERGE`.
- Not set: `RIDGE_CONTOURS_DATA`, `RIDGE_STATE_LIDAR`, `RIDGE_PDAL_HOME`, `RIDGE_LANDFX_DATA`, `RIDGE_GHERKIN_RULES`,
  `RIDGE_GHERKIN_PYTHON`.
- With those, **the core suite skips 12 tests**. The reviewer's 19 skipped (§5) come from its own environment,
  which is not known. `python tools/test.py core -- -rs` lists each skip with its reason, which names the
  variable that is missing.

**Fen's files** (private; never committed; outside the repository; a cloud session loses them when it ends, so
they are sent again)

- Site A as saved on 12 Dec: `site-a.ifc` (last written by Ridge 0.55.0), its `.blend`
  and `.qgz`, and its DEM `the site's lidar DEM`. An upload turns the spaces in a name into
  underscores: put each file back under its own name beside the IFC, or Ridge does not find its sources.
- The IFC also names `the state lidar points (.copc.laz)` (the point cloud): needed only for what draws or
  clears the cloud.
- The real sample site and the barn scan (above) are a separate set; until Fen sends them the made-up site
  stands in.

**Discussed with Fen and not built, beyond §7** (the builder's list)

- **Ridge Points 0.8.1's folders.** Its brief to Ridge (12 Dec) says the GeoPackage and the ground DEM are
  unchanged, and the labelled clouds now sit in `Lidar_<code>/` and `Lidar Scan_<code>/`. Ridge looks beside each
  source and beside the GeoPackage, which should find both as long as the run's `sources` names the merged scans
  file. **Not checked against a real 0.8.1 run.**
- **The habitat volumes in Blender.** Fen asked to "riff back and forth" on their look; no feedback has come yet,
  so the colours, the 30 ft over the canopy and the fade are first guesses.
- **Bezier in QGIS.** First said: the curve shown as finely traced lines. Built: shown only in the Rail Preview
  (said to Fen with 0.48). Drawing it on the layer itself is a possible follow-up.
- **AR at full size.** Suggested: trim the export to a Work Area round the standing spot, so the model sits
  level. Not built.
- Everything else agreed and not built is in ARCHITECTURE §18: stairs' landings and handrails, dragging a linked
  model, spot leaders, the overall limit for a whole phase, a fillet typed for several vertices at once, the
  cross-section follow-ups.

**Ridge Points**

- The repository is now `fenjoh/ridge-points` (it was `ridge-pcc`; §9's table has the old name). It is at 0.8.1
  and its file contract is still version 5; Ridge reads versions 1 to 5, so nothing Ridge depends on is pending.
- The one open item is the folder check above. Ridge does not read the ground-flags raster that moved, and never
  reads from `working/`.
- Ridge Points' own next steps (shrub masses, building ids kept across runs) do not touch Ridge until its
  contract changes. The ecology plan's "cover by height band" from the point cloud would need a contract change,
  agreed with Fen first.

**How a cloud session differs from §1's git rules**

- It may push only to the branch it is given (`claude/<name>`), so a pull request comes from that branch and not
  from `build-0.NN`, unless Fen arranges otherwise. Commits are still authored as Fen, with the two lines every
  commit has carried since the handoff (`Co-Authored-By`, `Claude-Session`).
- It runs in Anthropic's cloud, not on Fen's computer: it sees his files only when he uploads them, and never a
  real window. §8's "cleared to work on his desktop PC" holds only when that PC is attached to the session.

**Still with Fen on 13 Dec**: where the work is done (cloud, or his PC attached); the go for the test setup;
branch names; #28's crashed thread and whether baswein has tried a newer build; whether #5 still happens; Undo in
Blender since 0.55, with the join off and then on; which QGIS and Blender he runs now; what comes first; whether
v0.56.0 is released on GitHub.

---

It has been a real pleasure to build Ridge with Fen. He is precise, quick to test, generous with his time and
clear about what he wants; agree the behaviour in his words, build exactly that, tell him plainly what was and
was not tested, and the work goes well.
