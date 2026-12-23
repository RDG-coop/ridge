# 0.105.38: QGIS: a list that went with its form is never refreshed

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.37

## Asked for

Fen 261223, with a screenshot of QGIS's yellow bar and the trace: "Python error: An error has occurred while
executing Python code ... RuntimeError: wrapped C/C++ object of type RidgeList has been deleted ... Just had this
error, thoughts?" (`badges.act` → `dock._status_action` → `refresh_ui` → `RidgeList.refresh` → `keep_place`).

## Done

- `qgis/ridge_qgis/dock.py`: `live_lists()`; used by `_refresh_ui` and the two other loops over the lists;
  `show_plant_library` takes "forest_mix" off the roll when the form it was in is thrown away.
- `qgis/ridge_qgis/panel_qt.py`: `RidgeList.refresh` does nothing on a deleted list.
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- Both the cause (the entry removed with its form) and a guard for any list (`live_lists`): the guard alone
  would hide the next such mistake only until someone read `dock.lists` directly; the removal alone would not
  cover another list made inside a form later.

## Tested

RESULTS

## Open

- Which badge's button was clicked is not known and does not matter: any action that refreshed the whole panel
  after a Forest's settings had been shown and left would have raised it.
