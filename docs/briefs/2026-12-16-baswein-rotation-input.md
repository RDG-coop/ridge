# An Area's "Falls toward" takes negative degrees, and QGIS's number boxes take arithmetic

- **Date**: 2026-12-16 (the change; written up by the maintainers from pull request #47, at Fen's request)
- **Author**: baswein (Bas), with the maintainers' Claude writing this brief
- **Pull request**: #47, taken into `build/0.82.0` by the maintainers (without the stray `symbology-style.db`)
- **Ridge version it starts from**: 0.61.0 (applied cleanly onto 0.81.0)

## Asked for

Bas, in #47: "Rotation inputs don't allow for negative numbers or math. Added those features."

## Done

- **An Area's Falls toward** (the direction its base slopes down toward, degrees clockwise from north) accepts
  **-360 to 360**: a negative number turns counter-clockwise (-90 is west). It was 0 to 360
  (`core/src/ridge_core/panel.py`, the `Direction` field of `_grading_fields`). The grading already handled any
  angle; only the field's limits changed.
- **QGIS's number boxes** in the options forms are QGIS's own `QgsDoubleSpinBox` (was Qt's `QDoubleSpinBox`), which
  works out arithmetic typed into it (`180-45` gives 135), as QGIS's own rotation fields do. The direction's box
  wraps round (past 360 back to -360). Its clear button is hidden. (`qgis/ridge_qgis/panel_qt.py`, `options_form`)
- Blender's fields already take arithmetic; they take the new range from the same field.

## Decisions

- Every number box in the QGIS panel takes arithmetic now, not only directions: harmless, and the same as Blender.
- Kept from #47 unchanged, apart from leaving out `symbology-style.db` (an empty QGIS style database at the top of the
  repository, committed by accident) and crediting the commit to Bas's GitHub name rather than an email address
  (`AGENTS.md`, rule 4).

## Tested

- `core/tests/test_grading.py::test_an_area_slopes_toward_a_direction`: the field's range, and an Area at -90 falls
  toward the west. Passes.
- `qgis/tests/test_panel_widgets.py::test_direction_field_accepts_negative_degrees_and_wraps_like_qgis_rotation`:
  QGIS's box, its range, wrapping, `180-45` typed in. Passes (QGIS 3.34, headless).
- The full suites run before the next build (0.82.0).
- Not tested: typing in a real QGIS window on a Mac.

## Open

Nothing.
