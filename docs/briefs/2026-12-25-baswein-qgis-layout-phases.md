# Multi-phase QGIS layouts: read-only phase groups, Map Themes, and Overlay styles

- **Date**: 2026-12-25
- **Author**: baswein, with Antigravity
- **Pull request**: (pending)
- **Ridge version it starts from**: 0.105.57

## Asked for

Display multiple phases at the same time in QGIS Print Layouts—both as overlays on the same map view and as different map views on the same layout—using QGIS Map Themes and multiple styles, with stale-phase warnings before printing and a live control starting under General › Phases.

## Done

- **Core (`ridge_core`)**:
  - `naming.py`: added `PHASE_LAYOUTS_GROUP`, `phase_group()`, and `phase_theme()` (supporting both phase Bases and unpromoted iterations `Phase: <phase> — <state>` / `Ridge: <phase> — <state>`).
  - `regrade.py`: added `stale_states()` sharing the `"stale"` cache entry so individual phases and iterations report exact staleness.
  - `panel/layout.py`, `panel/texts.py`: added `slot:phase_layouts` after `phases` in `General` plus labels and tooltips for layout phase controls (ignored by Blender's `ui.py`).
  - `timelineservice.py`, `plantingservice.py`, `hardscapeservice.py`, `clearingservice.py`, `structureservice.py`, `railservice.py`, `alignmentservice.py`, `contourservice.py`: added optional `sid`/`pid`/`date` parameters (defaulting to the active session state) and `plant_life_for_phase()` so read-only phase views query Core directly without duplicating logic.
- **QGIS (`ridge_qgis`)**:
  - `phase_layers.py` (new module, added to `AGENTS.md`):
    - `PhaseView(LayersMixin)` builds opt-in read-only `Phase: <name>` (or `Phase: <phase> — <iteration>`) groups under `Layout phases` (`layout_targets()` walks phase Bases plus unpromoted iterations from `states.tree()`), tagged with `ridge/phase_role` and `ridge/phase_group` (leaving `ridge/role`, `self.loaded`, and `reconcile.py` isolated).
    - `adopt_existing()` preserves phase-group QGIS layer IDs across `.qgz` save/reopen so Map Themes and Print Layout legends remain bound.
    - `sync_phase_themes()` maintains `Ridge: <Phase>` Map Themes for opted-in phases while leaving user-created Map Themes untouched, and tracks seeded layer IDs (`ridge/phase_theme_seeded/<pid>`) so layers turned off externally inside a `Ridge: <Phase>` theme stay off across syncs while newly added phase layers are still auto-included.
    - `order_layers()` integrates phase groups into `lines_on_top()` (later phases above earlier phases, below the active workspace and above `beneath_all`).
    - `install_designer_hooks()` / `stale_phases_in_layout()` warns in the Layout Designer and prompts before printing/exporting when any phase shown by the layout is out of date.
  - `styles.py`: added `DEFAULT_STYLE` (`"Ridge Default"`), `OVERLAY_STYLE` (`"Ridge Overlay"`), `ensure_default_style()`, `in_default_style()` (so Ridge's style refreshes never overwrite `"Ridge Overlay"` or user styles), and `seed_overlay_style()`.
  - `layers.py`: updated `capture_styles()` / `_restore_style()` to save and restore all named styles in `layer.styleManager()`, parameterized `LayersMixin` role/style/read-only hooks for `PhaseView`, and hooked `phase_layers.sync_enabled()` into `load_layers()` and `remove_all()` into `remove_layers()`.
  - `session.py`, `project_events.py`, `dock.py`: wired `phase_layers`, `drop_caches()` cleanup, layer-tree indicators, `.qgz` reconnect adoption, and the **Layout views (QGIS)** checkboxes + Update / Rebuild stale terrain buttons under `General › Phases`.

## Decisions

- Kept the active editable `Ridge: <project> [<phase>: <state>]` group unchanged and added opt-in read-only phase groups rather than replacing the single-phase workspace or introducing a secondary `.gpkg` store alongside the IFC (respecting `DECISIONS.md` on IFC truth, in-memory layers, Google Drive compatibility, and Blender parity).
- Stored opted-in layout phase IDs in the QGIS project (`.qgz`, `ridge/layout_phases`) alongside `draw_order_follow_layers` and `saved_styles` rather than in the IFC.
- Seeded `"Overlay"` styles and auto-maintained `Ridge: <Phase>` Map Themes for opted-in phases while leaving user-created themes and style edits untouched.

## Tested

- `python3 tools/check_docs.py` and `python3 tools/check_private.py` passed.
- `~/venvs/ridge-core/bin/python -m pytest -q core/tests/test_phase_layout_helpers.py core/tests/test_docs.py core/tests/test_panel.py core/tests/test_layers.py core/tests/test_plantlife.py`: **32 passed**.
- Full `core` suite (`RIDGE_SITE_DATA=<sample site> ~/venvs/ridge-core/bin/python tools/test.py core` on macOS ARM64):
  - `core 2`: **512 passed, 22 skipped**
  - `core 1`: **523 passed, 10 skipped, 1 failed** — `tests/test_093_core.py::test_the_solar_banana_of_a_clearing` (`3.0000000000000004 != 3.0`, unrelated floating-point rounding on ARM64; `solarclearing.py` and `clearing.py` were not modified).
- `py_compile` / AST check passed on all 19 modified/new `.py` files.
- **What was not tested**:
  - `qgis` test suite (`qgis/tests/test_phase_layouts.py` and regression tests): could not run under the local QGIS 4.4.0 CLI Python on macOS because macOS Hardened Runtime code-signing blocks `dlopen()` of `_ifcopenshell_wrapper.cpython-312-darwin.so` inside QGIS's signed `python3.12` binary (Team ID mismatch). Needs running inside a Linux/WSL QGIS environment or directly inside the QGIS GUI plugin session.
  - Interactive QGIS Print Layout window & Layout Designer Print/Export prompt guard (not run headless).
  - `ruff` lint/format check (`ruff` is not installed in the local core venv).
  - `blender` test suite (Blender `bpy` environment not run).

## Open

- Whether a dedicated Layout/Overlay section in `Views` should later replace or supplement the `General › Phases` controls.
