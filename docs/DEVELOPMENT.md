# Development: environments, test data, tests

Three test suites, each needing its own Python:

| Suite | Python | Needs |
|---|---|---|
| `core` | any Python 3.11+ | `pip install -e "core[intake,files,test]" "laspy[lazrs]" pydelatin pythoncdt xlrd tifffile matplotlib scipy ezdxf` (`ezdxf` is for one test of the LandFX DXF only; Ridge itself does not use it) |
| `qgis` | **the Python QGIS runs on** (QGIS's bindings import only there) | Ridge deps in a folder of their own on `PYTHONPATH`: `ifcopenshell pydelatin pythoncdt "laspy[lazrs]" pytest pytest-timeout tifffile xlrd rasterio pyogrio`, then **remove the numpy that came with them** so QGIS's own is used (or GDAL breaks) |
| `blender` | Python **3.13** venv with `bpy` from PyPI | `pip install "bpy==5.2.*" "ifcopenshell>=0.9,<0.10" shapely numpy pydelatin pythoncdt "laspy[lazrs]" tifffile pytest` (use the bpy matching the Blender you target if PyPI has it) |

## On Fen's Mac (macOS, Apple Silicon)

- **core**: `python3 -m venv ~/venvs/ridge-core && ~/venvs/ridge-core/bin/pip install ...` (list above).
- **qgis**: Fen runs QGIS 4.4.0 (Python 3.12); its Python is inside the app bundle (find it with
  `find /Applications/QGIS*.app -name "python3*" -type f`; for 4.0.3 it was
  `/Applications/QGIS-final-4_0_3.app/Contents/MacOS/bin/python3`). Install deps into
  a separate target folder and put it on `PYTHONPATH` rather than modifying the app bundle:
  `<qgis-python> -m pip install --target ~/venvs/ridge-qgis-deps ifcopenshell shapely pydelatin "laspy[lazrs]" pytest`,
  then set `PYTHONPATH=~/venvs/ridge-qgis-deps` when running tests. The headless tests set
  `QT_QPA_PLATFORM=offscreen`. (If this proves fiddly on macOS, Linux with `apt install qgis python3-qgis`
  works: that is how the suite was developed.)
- **blender**: `python3.13 -m venv ~/venvs/ridge-bpy && ~/venvs/ridge-bpy/bin/pip install "bpy==5.2.*" ...`
- **ifcmerge** (merge-on-save tests): `git clone https://github.com/brunopostle/ifcmerge && cd ifcmerge/rust && cargo build --release`

## On Linux (Ubuntu 24.04: how the suites were run for the review of 0.56)

    python3 -m venv ~/venvs/ridge-core && ~/venvs/ridge-core/bin/pip install -e "core[intake,files,test]" \
        "laspy[lazrs]" pydelatin pythoncdt xlrd tifffile matplotlib scipy ezdxf
    apt-get install -y --no-install-recommends qgis python3-qgis python3-pip     # QGIS 3.34, for Python 3.12
    /usr/bin/python3.12 -m pip install --break-system-packages --target ~/ridge-qgis-deps \
        "ifcopenshell>=0.9,<0.10" pydelatin pythoncdt "laspy[lazrs]" pytest pytest-timeout tifffile xlrd rasterio pyogrio
    rm -rf ~/ridge-qgis-deps/numpy ~/ridge-qgis-deps/numpy-* ~/ridge-qgis-deps/numpy.libs
    python3.13 -m venv ~/venvs/ridge-bpy && ~/venvs/ridge-bpy/bin/pip install "bpy==5.2.*" \
        "ifcopenshell>=0.9,<0.10" "laspy[lazrs]" tifffile pytest numpy shapely pyproj pydelatin pythoncdt rasterio pyogrio

Then `RIDGE_QGIS_PYTHON=/usr/bin/python3.12 PYTHONPATH=~/ridge-qgis-deps` for the QGIS suite and
`RIDGE_BLENDER_PYTHON=~/venvs/ridge-bpy/bin/python` for Blender's. Where `python3` is not the Python QGIS was
built for (here it was 3.13), QGIS's bindings fail to import with "No module named 'PyQt5.sip'": name QGIS's
own Python.

## On Windows (Fen's PC, 22 Dec 2026: the suites in WSL)

The three suites run on Fen's Windows PC inside **WSL** (Ubuntu 26.04), the way the maintainers' Claude works there;
QGIS and Blender for Windows are installed too but are not what the tests use. Nobody has run the suites with
Windows' own Python yet (below). What was done, as a user, with no administrator password: `uv` puts each Python in
the user's own folder.

    uv python install 3.12 3.13                       # 3.12 for core (as GitHub's check), 3.13 for bpy
    uv venv -p 3.12 ~/venvs/ridge-core
    VIRTUAL_ENV=~/venvs/ridge-core uv pip install -e "core[intake,files,test]" "laspy[lazrs]" pydelatin pythoncdt \
        xlrd tifffile matplotlib scipy ezdxf ruff pytest-xdist
    uv venv -p 3.13 ~/venvs/ridge-bpy
    VIRTUAL_ENV=~/venvs/ridge-bpy uv pip install "bpy==5.3.*" "ifcopenshell>=0.9,<0.10" "laspy[lazrs]" tifffile \
        pytest numpy shapely pyproj pydelatin pythoncdt rasterio pyogrio
    # QGIS 4.2.3 from Ubuntu's packages runs on the system's Python 3.14
    /usr/bin/python3.14 -m pip install --break-system-packages --target ~/venvs/ridge-qgis-deps \
        "ifcopenshell>=0.9,<0.10" pydelatin pythoncdt "laspy[lazrs]" pytest pytest-timeout tifffile xlrd rasterio pyogrio
    rm -rf ~/venvs/ridge-qgis-deps/numpy ~/venvs/ridge-qgis-deps/numpy-* ~/venvs/ridge-qgis-deps/numpy.libs

Then, for the suites:

    export RIDGE_QGIS_PYTHON=/usr/bin/python3.14
    export PYTHONPATH=/usr/share/qgis/python:$HOME/venvs/ridge-qgis-deps   # QGIS's own first: see below
    export RIDGE_BLENDER_PYTHON=~/venvs/ridge-bpy/bin/python

- **QGIS's bindings are in `/usr/share/qgis/python`** with Ubuntu's own QGIS 4 packages, found only because a line in
  `~/.bashrc` puts that folder on `PYTHONPATH`. Setting `PYTHONPATH` to the dependencies' folder alone hides it, and
  the QGIS suite stops at once with "No module named 'qgis'": name both.
- **bpy 5.3** (the Blender Fen runs) is on PyPI for Python 3.13; the suites pass with it.
- **ruff** is in the core environment: `~/venvs/ridge-core/bin/ruff`, the same newest release GitHub's check installs.
- **GitHub's check, run here**: `cd core && python -m pytest -q -n 4 tests` with `RIDGE_STRICT=1` and the made-up
  site, as `.github/workflows/checks.yml` does (GitHub's machine has 4 processors). It reproduced GitHub's one
  failure of 22 Dec 2026, which the suite chunked by `tools/test.py` never had.

With Windows' own Python (not tried): set `PYTHONUTF8=1` for every command (the tools read files without naming an
encoding, and Windows' own is not UTF-8); QGIS's Python is started by a `.bat` in its install folder
(`python-qgis.bat` under `bin`); and the full core run will not start as it is, since `tools/test.py` hands each chunk
its tests by name and a core chunk's names are about 36,000 characters, over Windows' 32,767 for a command (more
chunks, `CHUNKS`, or the names in a file, mends it; a `.bat` takes 8,191, and QGIS's chunks are near that).

## Running the tests (quick while working, the full run once before delivering)

    python tools/test.py core -- -k rails          # quick: tests matching a word, one process
    python tools/test.py core -- tests/test_rails.py   # quick: one file
    python tools/test.py core -- -rs               # every skipped test with its reason (which variable is missing)
    python tools/test.py                           # the full run, before delivering

The full run splits each suite into chunks (core 2, QGIS 6, Blender 20), each a process of its own with a fresh
cache folder, and runs as many at once as there are processors (`RIDGE_TEST_JOBS` to change it). It prints one
line per chunk, and for a failure the failing tests and where the whole output is (`RIDGE_TEST_LOGS`, default
`build/test-logs/`; a chunk that crashed leaves a log with no summary line). `--serial` runs one at a time with
the output as it comes.

- **How long**: with 4 processors and 15 GB, each suite on its own, on the made-up site: core 12 minutes, QGIS
  20 (one chunk at a time), Blender 22 (two at a time). On two processors and 8 GB the whole run took about 100
  minutes with `RIDGE_TEST_JOBS=1`, and two app suites at once were killed for memory (which reads as a failed or
  empty chunk): there, run one app suite at a time.
- **Never edit the working tree while a full run is going**: each suite copies Ridge Core into its plugin at its
  start, and a later edit leaves the two out of step. Run the suites from a separate `git worktree` (one for
  each suite running at the same time), and work in the main one.
- **Never stop a run** unless Fen asks (`docs/MAINTAINING.md`).
- Known unsteady where memory is short, each passing alone: QGIS's
  `test_the_cross_section_pulldowns_have_their_pencil` and `test_new_contours_only_where_the_ground_moved`.

## Strict mode, and the check on GitHub (0.104.0)

Ridge catches errors where a failure must not stop the work and says them in the log (`log.caught`). In the tests
that would hide a mistake in the code, so `tools/test.py` sets `RIDGE_STRICT=1`: a `TypeError`, `AttributeError`,
`KeyError` or `NameError` that reaches `log.caught` is raised again and the test fails. A test (or a few lines of
code) that means to catch one says so: `with log.expecting(KeyError): ...`. `RIDGE_STRICT=0` turns it off.

On GitHub, every pull request runs `.github/workflows/checks.yml` (also by hand: Actions › Checks › Run workflow):
ruff, `check_docs`, and the core suite on Linux, strict, on the made-up site (about 10 to 15 minutes). The QGIS and
Blender suites are not run there (too many minutes for the account): run them here.

## Environment variables for `tools/test.py`

    export RIDGE_SITE_DATA=<folder with the DEM and the Shapefiles>      # real-data tests skip without it
    export RIDGE_STRICT=0                                                # strict mode off (on by default)
    export RIDGE_CONTOURS_DATA=<folder with the site's lidar DEM and the two contour shapefiles>
    export RIDGE_STATE_LIDAR=<the state's lidar points (.copc.laz)>
    export RIDGE_PDAL_HOME=<a folder with bin/pdal, e.g. a conda-forge env: pdal python-pdal pdal_wrench>
    export RIDGE_LANDFX_DATA=<the unzipped Land_FX_Points_Processor_Sheets>
    export RIDGE_SCAN=<path to a classified scan, .copc.laz>
    export RIDGE_QGIS_PYTHON=<QGIS's python>
    export RIDGE_BLENDER_PYTHON=~/venvs/ridge-bpy/bin/python
    export RIDGE_BLENDER_FIXTURE=<path>/ridge-fixture.ifc               # build it once, see below
    export RIDGE_IFCMERGE=<path>/ifcmerge/rust/target/release/ifcmerge
    export RIDGE_GHERKIN_RULES=<path>/ifc-gherkin-rules                 # buildingSMART's rules (below)
    export RIDGE_GHERKIN_PYTHON=<path>/gherkin-venv/bin/python

Build the Blender fixture (site with a pad at 958.9 ft and "Iteration 1" with the pad at 955.9 ft):

    python blender/tests/make_fixture.py "$RIDGE_SITE_DATA" "$RIDGE_BLENDER_FIXTURE"

## Validating IFC files (0.11)

`tools/validate_ifc.py FILE.ifc` checks a file the way validate.buildingsmart.org does: the IFC 4.3
schema with its WHERE rules (IfcOpenShell), and, given `--rules`, buildingSMART's own normative
rules (their ifc-gherkin-rules repository, run with behave). The core tests do both on a full
project (`core/tests/test_housekeeping.py`; the rules test skips unless `RIDGE_GHERKIN_RULES` is
set). Setting up the rules once (any computer; they need their own Python):

    git clone --depth 1 https://github.com/buildingSMART/ifc-gherkin-rules.git
    rm -rf ifc-gherkin-rules/ifc_validation_models
    git clone --depth 1 https://github.com/buildingSMART/ifc-validation-data-model ifc-gherkin-rules/ifc_validation_models
    python3.12 -m venv gherkin-venv
    gherkin-venv/bin/pip install behave==1.2.6 numpy pandas tabulate pyparsing pydantic rtree lark-parser \
        pyspellchecker sqlalchemy sqlalchemy_utils django shapely pydot networkx python-dotenv pyproj mpmath \
        pytest "ifcopenshell>=0.9,<0.10"
    gherkin-venv/bin/python tools/validate_ifc.py my.ifc --rules ifc-gherkin-rules

Known and accepted: IFC430 warnings (ReferenceView doesn't list IfcOpenCrossProfileDef and a few
others Ridge writes; warnings only); PJS001 on files from before 0.11.1 (drawn in US survey feet).

## Without RDG's data: the made-up sample site

    python tools/make_sample_site.py ~/ridge-sample-site      # needs rasterio and pyogrio (the core suite's)
    export RIDGE_SITE_DATA=~/ridge-sample-site
    python blender/tests/make_fixture.py "$RIDGE_SITE_DATA" "$RIDGE_BLENDER_FIXTURE"

It has the file names the tests look for, a state-plane CRS in US survey feet (EPSG:6590) and a cell of about
a foot, at an invented place that is nobody's site (`core/tests/sitecoords.py`), with invented ground (958.9 ft
at the tests' house pad): this is what every suite runs on. Use
RDG's real data as well when you have it; it is rougher and larger, and has caught things the
made-up site can't (and the other way round: see the two bugs in `core/tests/test_regressions.py`).

## Test data

`RIDGE_SITE_DATA` is the folder `tools/make_sample_site.py` filled (above): a DEM, a few shapefiles (buildings, a
driveway, a road, a property boundary, five plants with a `Species` field) and nothing else. A real site's data is
never in the repository, and nothing about one is written here: not its place, its coordinates, its size or its
file names (`AGENTS.md`, rule 4; `python tools/check_private.py`). A maintainer who runs the suites on a real site
as well keeps it on their own computer, with its corner in a `SITE_ANCHOR.txt` beside it, which the tests read
(`core/tests/sitecoords.py`).

## Expected results (0.105.20)

| Suite | Result | With |
|---|---|---|
| core | 901 passed, 32 skipped | The made-up site, on Fen's PC in WSL (Python 3.12; 0.105.20, 22 Dec 2026) |
| qgis | 290 passed, 6 skipped, 3 failing | QGIS 4.2.3 on Python 3.14, the made-up site (the three: `docs/STATUS.md`; 293 passed on QGIS 3.34 at 0.105.19) |
| blender | 394 passed, 5 skipped | bpy 5.3, the made-up site and its fixture |

GitHub runs only the core suite, on a pull request (above). The maintainers run every suite by hand before each build
and merge; contributors run the suites their change touches and say which in their brief.

The real-data tests are the valuable ones; if you see many skips, the env vars are not set.

## The wall bench (`tools/wall_bench.py`)

*Measuring a retaining wall (0.56.2, 13 Dec 2026)*

The Retaining Wall operation took three builds to settle (0.54 to 0.56), each mending what Fen saw on Site A
in his window. Every one of those faults was a number before it was a picture: ground that should be flat and was
not, ground that moved where the wall has no say, a rule that asked for one thing while the mesh held another.
From 0.56.2 those numbers are taken before a wall change goes out, on a real wall.

    python tools/wall_bench.py PROJECT.ifc            # the project's first wall, as it is
    python tools/wall_bench.py PROJECT.ifc --vary     # ... and nine variations of it

The project is opened and regraded in memory (its DEM beside it) and never saved.

### What is measured

| Measure | What it is | Why |
|---|---|---|
| Off the rule | The terrain as graded, less what the wall's own rule (`wallop.Shape.ground`) gives from the ground as it was without the wall, on a quarter-foot grid round it (the drop under the wall left out) | Does the mesh hold what the rule says? A rule with a cliff or a narrow strip in it shows here, because no mesh can follow one |
| Moved | How far from the wall anything changed by more than 0.03 ft | Fen 261212: square out to the first base "and then stops" |
| Faces | The ground a hair outside each face, against the face's height | "should act like TIN break lines" |
| Kinks | Points standing more than 0.08 ft off the mean of their four neighbours (a quarter foot away) where the ground without the wall did not, 1 to 20 ft from the wall | Bumps |
| The mesh | Triangles steeper than 1:1 off the wall, thin triangles, points where two tiles disagree | Spikes, slivers, seams |
| The body | Its pieces and heights | |

### Site A' wall ("Retain": 24.6 ft with a bend, a pad below, a path above)

| | 0.56.1 | 0.56.2 |
|---|---|---|
| Off the rule, worst | 0.45 ft | 0.16 ft |
| Off the rule, 999 points in 1,000 within | 0.10 ft | 0.04 ft |
| Points more than 0.25 ft off | 14 | 0 |
| Farthest point moved | 9.0 ft | 4.2 ft |
| The pad beside the wall | a lip of 0.2 to 0.3 ft, 1.5 to 2.5 ft from the wall | flat to the wall's foot |
| Faces | 0.07 / 0.06 ft | the same |
| Kinks the wall made | 2 | 0 |
| Triangles steeper than 1:1 off the wall | 12 | 4 (the path's own, there without the wall) |
| Thin triangles off the wall | 53 (20 without the wall) | 52 |
| Points where tiles disagree | 0 | 0 |
| The wall's own time | 3.2 s | 2.5 s |

Stepped or following the grade gives the same ground to the last digit; only the wall's body differs.

Nine variations at 0.56.2 (each from the file as it is):

| Variation | Off the rule, worst / 99.9% | Moved to | Faces | Kinks | Retains |
|---|---|---|---|---|---|
| Top follows the grade | 0.16 / 0.04 | 4.2 ft | 0.07 / 0.06 | 0 | 1.50 ft |
| No top offset | 0.16 / 0.03 | 4.2 | 0.07 / 0.06 | 0 | 1.94 |
| Top +1 ft, foot −0.5 ft | 0.26 / 0.07 | 4.2 | 0.07 / 0.07 | 0 | 3.29 |
| Corner filleted, 3 ft | 0.13 / 0.03 | 4.2 | 0.06 / 0.03 | 0 | 1.50 |
| 5 ft longer at each end | 0.28 / 0.08 | 7.4 | 0.06 / 0.04 | 0 | 1.60 |
| Both ends taper past the end | 0.28 / 0.07 | 7.8 | 0.02 / 0.03 | 0 | 1.60 |
| Moved 0.7 ft toward the pad | 0.13 / 0.04 | 5.0 | 0.07 / 0.06 | 0 | 1.50 |
| Moved 0.7 ft toward the path | 0.16 / 0.05 | 3.8 | 0.06 / 0.06 | 0 | 1.50 |
| Thicker, 1.5 ft | 0.17 / 0.05 | 4.2 | 0.05 / 0.04 | 0 | 1.50 |

In every one the tiles meet point for point and the wall says nothing is wrong.

### What the measurements found, and what 0.56.2 changed

One cause lay under most of it. The wall "gave each side its own grade back" by grading a point again alone, without
the operation it holds back, and comparing that with the terrain. A point graded alone is never quite what the
terrain's mesh holds (the mesh runs on an operation's rails; the point does not), so the comparison needed a
threshold (leave what is under 0.15 ft, take what is over 0.45 ft, part of what lies between), and each threshold
left its own marks: the lip on the pad, points a hair apart at heights 0.17 ft apart, a strip inside the path
where the rule asked for 0.45 ft more. `own_side` now reads the terrain itself: the regrade keeps each operation's
tiles as it found them and as it left them (`RegradeRun.steps`), and the wall goes through the operations above
it in their order (`Shape._rebuilt`). Nothing is compared; nothing changes where nothing is held back.

Three more, each seen in the numbers:

- An operation was held back "less and less" over 10 ft from each end, whatever the wall: on a 25 ft wall,
  nowhere wholly. Now over each end's own taper.
- Past the first base the wall's reach went on, outside any base, as far as a held-back slope's last traces. Now
  it gives a base its own grade back and touches nothing else.
- The ground between a face and the first base ran to the base's own grade, also where a held-back slope still
  lay on the base's edge (at the wall's ends and past them): a cliff in the rule along that edge. It runs to the
  ground as it is left there.

### Open, for Fen's eye

- **Past the end of a tall wall.** Each end's two sides meet at a height between them, and past the end the ground
  slopes back to the ground as it was at 1 in 3. Where the meeting height is well below the ground there (a tall
  wall, "meet" set low), that is a pit past the end. On Site A the ends retain almost nothing and it does
  not show. How a tall wall should end is a design question.
- **Thin triangles beside the wall**: 31 more than without it on Site A, none steep, none changing a height.
  The points on the first base's edge land beside the base's own points. Worth tidying when the mesh is next
  worked on.
- **The wall still mends the ground after the operations beside it have graded as if it were not there.** With the
  tiles to read it no longer guesses, but an operation that grades TO a wall (the "four rails") would need no
  mending at all.

### 0.57.0: Freestanding (`--free`)

Site A' wall made Freestanding, nine variations (each from the file as it is). Off the rule: worst / 99.9 %.

| Variation | Off the rule | Moved to | Faces | Kinks | Steep | Retains |
|---|---|---|---|---|---|---|
| 3 ft, the higher side | 0.20 / 0.08 | 12.1 ft | 0.03 / 0.06 | 0 | 5 | 3.05 ft |
| 5 ft, its left | 0.18 / 0.09 | 10.3 | 0.05 / 0.01 | 0 | 6 | 4.78 |
| 5 ft, its right | 0.16 / 0.07 | 14.5 | 0.03 / 0.07 | 0 | 5 | 4.81 |
| Benches 4 ft -5 % / 2 ft +10 % | 0.41 / 0.11 | 16.3 | 0.03 / 0.04 | 3 | 8 | 4.05 |
| Foot -1, slopes 1:2 | 0.21 / 0.10 | 8.3 | 0.04 / 0.05 | 3 | 10 | 4.05 |
| Stepped 0.5 | 0.19 / 0.07 | 13.0 | 0.02 / 0.05 | 0 | 4 | 4.05 |
| At the heights drawn | 0.11 / 0.03 | 4.8 | 0.02 / 0.01 | 0 | 5 | 0 (drawn on the ground) |
| 4 ft, moved 60 ft off its neighbors | 0.11 / 0.06 | 13.1 | 0.02 / 0.05 | 0 | 2 | 3.94 |
| 4 ft, 60 ft the other way | 0.14 / 0.06 | 17.5 | 0.01 / 0.04 | 0 | 0 | 3.92 |

On the way: the first run had 99.9 % at 0.17 ft and 0.51 ft with benches. A 1 ft grid beside it (the slopes bend
along the ends' tapers, across a 2 ft grid), the sides decided by the side it retains (at its ends the two faces
are level, and a bench flipped sides: a half-foot step in the rule itself), and every stretch's slope combined
(the nearest stretch's slope stepped the ground inside the corner and square off the tapering start). The kinks
left with benches are the bench edges' own creases where they meet the ends; the 0.41 is within half a foot of
the face inside the corner. The existing wall's ten variations measured the same as at 0.56.2.


### 0.59.0: the bases' edges as break lines (Site A' wall, `--vary`)

A wall's slopes must never cut into another operation's base (Fen 261213). With Relative 1:3 on his wall the path's
edge was pulled down 0.15 ft: one triangle ran from a point on the wall's slope, 0.2 ft outside the path, to points
inside it. Each base's edge near the wall is now a break line of the wall's tiles (noded, snapped to the tile's own
points, the tile's edges along it dropped; where the triangulation still can't resolve a crossing, that tile keeps the
edge's points only, said in the log), and inside a base the wall leaves its grade. After: every base within 0.02 ft
of its own grade. The ten variations: worst points unchanged (0.12 to 0.46), 99.9 % 0.03 to 0.11 (0.01 more in two),
steep triangles fewer in most (7 for 8), tiles disagree 0, kinks unchanged.


### 0.61.0: round the outside of a corner, each point along its own way (Fen 261214)

Site A' wall, by the path: "its still missing that corner". A point in the wedge
round the outside of the wall's corner took the corner's own mitre line's distance to the path (4.9 ft) and past it was
left as it was; now it looks along its own way from the corner's face (`Shape._fan`). The wall's signature changed, so
every wall is graded once more.

| | before | after |
|---|---|---|
| off the rule, 99.9th percentile | 0.091 | 0.066 |
| points over 0.1 | 100 | 57 |
| points over 0.25 | 12 | 14 |
| worst (the path's far side, 10 ft off) | 0.388 | 0.388 |
| kinks the wall made | 7 | 5 |
| triangles steeper than 1:1 | 18 | 16 |
| moved beyond 12 ft of the wall | 0 | 0 |
