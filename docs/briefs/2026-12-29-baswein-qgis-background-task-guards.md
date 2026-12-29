# QGIS: guard main-thread timers and UI handlers during background tasks

- **Date**: 2026-12-29
- **Author**: baswein, with Antigravity
- **Pull request**: # (add once opened)
- **Ridge version it starts from**: 0.105.57

## Asked for

Investigate and fix a Windows C++ access violation in `ifcopenshell` during **Save** in QGIS: a background `QgsTask` (`persist()` → `core_refresh()` → `hardscape.write_bodies()` → `geometry.remove_representation`) crashed inside `serialise_value` / `get_element_inverses` while the main thread was concurrently inside `_update_pending()` → `_update_status()`.

## Done

Blocked main-thread timers, selection hooks, HUD interactions, and task-launching UI slots from reading or touching `session` / `project.model` while `_busy_now` is `True`:

- `qgis/ridge_qgis/dock.py`: Added `_busy_now` early returns in `show_readout()`, `_timeline_set()`, `_timeline_redraw()`, `update_badges()`, `_update_status()`, `_team_tick()`, `_status_action()`, `_update_pending()` (so it no longer calls `_update_status()` while busy), `new_project()`, `open_project()`, `reload()`, `close_project()`, `flatten()`, and `_show_undo()`.
- `qgis/ridge_qgis/tasks.py`: Disabled `save_as_btn`, `flatten_btn`, `close_btn`, `new_btn`, `open_btn`, `hud_btn`, `undo_btn`, and `redo_btn` while `_set_busy(True)` is active, refreshed `_show_undo()` on `_set_busy(False)`, and refreshed `show_readout()` in `finished()` when the HUD readout is enabled.
- `qgis/ridge_qgis/list_providers.py`: Guarded `_Plants.follow_map_selection()` with `getattr(self.dock, "_busy_now", False)`.
- `qgis/ridge_qgis/hud_qt.py`: Guarded `HudBox._set()`, `HudBox._act()`, and `HudTool.click()` with `getattr(self.dock, "_busy_now", False)`.
- `qgis/tests/test_busy_guards_qgis.py`: Added regression test asserting `_set_busy` button states and verifying none of the guarded handlers call into `session`/`project.model` while `_busy_now` is `True`.

## Decisions

Kept QGIS's background `QgsTask` model and added `_busy_now` guards at the main-thread entry points (matching Blender's observation in `blender/ridge_blender/session.py`'s `background_allowed()` that background IFC writes must not run concurrently with main-thread model reads).

## Tested

- `ruff check core/src qgis/ridge_qgis blender/ridge_blender tools qgis/tests/test_busy_guards_qgis.py` — passed.
- `ruff format --check core qgis blender` — passed.
- `python3 tools/check_docs.py` — passed (`Ridge 0.105.57`).
- `python3 tools/check_private.py` — passed.
- Ran `qgis/tests/test_busy_guards_qgis.py` standalone under QGIS 4.4.0 (`PyQt6`) and QGIS 3.44 (`PyQt5`) using stubbed `ifcopenshell`/`shapely` modules for CLI mode — both passed (`OK`).
- **Not run locally**: Full `qgis` / `core` / `blender` `pytest` suites, and single-threaded stress testing on the colleague's original `.ifc` file.

## Open

- Confirm with the full CI / maintainer QGIS test suite (`test_busy_guards_qgis.py` + `test_session.py`).
- If a similar crash ever occurs without concurrent main-thread activity, inspect `hardscape.write_bodies()`'s `geometry.remove_representation` call on the specific `.ifc` file.
