<p align="center"><img src="docs/images/ridge-logo.svg" alt="Ridge" width="120"></p>

# Ridge

Landscape design with IFC, by Regenerative Design Group. One IFC 4.3 file holds the
design (terrain, grading, plants, hardscape, objects, GIS context, surveys and
design states), and QGIS and Blender are two editors of it.

| Package | What it is |
|---|---|
| `core/` | **Ridge Core**: pure Python on IfcOpenShell. All logic lives here. No QGIS or Blender imports. |
| `qgis/` | **Ridge for QGIS**: a QGIS 3.34–4.x plugin. Thin: layers, panel, and translating edits. |
| `blender/` | **Ridge for Blender**: a Blender 5.1+ extension. Thin: the Ridge collection tree, panels, and translating edits. |

Both plugins bundle a copy of Ridge Core at build time.

## Build

    python tools/build.py              # dist/ridge_qgis-*.zip and dist/ridge_blender-*.zip
    python tools/build.py qgis         # or just one

To try a build, install the QGIS zip with Plugins > Install from ZIP, and the Blender zip with
Preferences > Get Extensions > Install from Disk (or use each plugin's Update button).

## Install a release

Releases come from RDG's plugin repository (`RDG-coop/RDG-Plugins`), and update from there:

- **QGIS**: Plugins > Manage and Install Plugins > Settings > Add, with
  `https://rdg-coop.github.io/RDG-Plugins/qgis/plugins.xml`; then search for Ridge.
- **Blender** (5.1+): Preferences > Get Extensions > Repositories > + > Add Remote Repository, with
  `https://rdg-coop.github.io/RDG-Plugins/blender/index.json`; then install Ridge.

## Test

    python tools/test.py               # all suites; or: core | qgis | blender

The QGIS suite needs a Python with QGIS bindings; the Blender suite needs Python 3.13 with
`bpy==5.2.*` (`RIDGE_BLENDER_PYTHON`). Real-data tests run when `RIDGE_SITE_DATA` (a DEM
plus Shapefiles), `RIDGE_SCAN` (a COPC file), `RIDGE_BLENDER_FIXTURE` and `RIDGE_IFCMERGE`
are set; otherwise they are skipped. Bonsai mode is tested with a stand-in
(`blender/tests/fake_bonsai.py`).

## Working on Ridge

**Start at `docs/README.md`**: the road map of the documents. **Agents (and people) then read `AGENTS.md`**: the
rules, the map of the code, and the contract for a contribution (a fork, a pull request, and a brief in
`docs/briefs/`). Ridge's home is `RDG-coop/ridge`; everyone works on a fork and opens a pull request into its `main`. Only Fen
(`fenjoh`) merges into `main` and makes releases.

## Licence

Ridge is free software under the **GNU General Public License v3.0 or later** (`LICENSE`): core, plugins, tools
and documents. Anyone may use, change and share it, firms included for paid design work; anything built on it must
be published under the GPL with its source, so Ridge can't go inside a closed product. Keep the credit to
Regenerative Design Group in `NOTICE`, which also lists the licences of what Ridge carries.
