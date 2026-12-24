# 0.105.40: Iterations; one section alone in both apps; a solar clearing's Sun by and Secondary

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #41
- **Ridge version it starts from**: 0.105.39

## Asked for

Fen 261223:

- "Lets rename design states 'Iterations' everywhere (including help and docs)."
- "I love this thing you did in blender ... shows only that panel in the NPanel, with the 'all sections' button
  ... Could hitting 'Esc' do the same as the All Section button? Also when you use the 'click for options' mode
  could it also do the same thing? Right now this doesnt do this in QGIS, would it be possible to use that same
  feature in QGIS? Also in QGIS the click for options mode does a pop up, would prefer it do what blender does,
  isolated it in the side panel."
- "Under solar clearing, there is the 'hours of the sun' and then there is the sun from and to. Are these two
  separate options that need a toggle between them? If so, can you add that? Can you also include a primary and
  a secondary... so the five inputs in the screenshot can stay as is, but under can there be a 'Secondary'
  Carrot, that has those same five features... and they dont impact the clearing or the solar banana, but they
  draw a separate second preview line."
- Loose ends he asked to have rolled in: the QGIS test failing since 0.105.19; the two section test files.

## Done

- **Iterations.** Every string the person reads in `core/src/ridge_core`, `qgis/ridge_qgis` and
  `blender/ridge_blender` (not comments, docstrings or names in the code); README, CONTRIBUTING, docs/README,
  AGENTS.md and ARCHITECTURE's present tense, with a note in §6. History (CHANGELOG, DECISIONS, older briefs,
  quoted words) is left as written.
- **One section alone.** Blender: `ui.RIDGE_OT_focus_clear.poll`, `__init__.ridge_keys` and `KEYMAP_OF` (Esc in
  "3D View Generic"), `hud_view._alone`, `_popup`, `show`. QGIS: `dock.show_alone`, `show_all_sections`,
  `_show_alone`, `show_alone_for`, the All sections button and Esc shortcut; `go_to_found`, the sections menu and
  `ridge_menu` use it; `hud_qt.HudTool.click`. Core: `hud.SECTION_OF`, `panel.ALL_SECTIONS_KEY`, the label and
  hover text "all_sections".
- **Solar.** `clearing.SUN_BY`, `_sun_by`, `solar_asked`, `hours_wanted`, `secondary_settings`,
  `secondary_shown`, `SECONDARY_DEFAULTS`, `set_solar` (SunBy and the `Sec*` names), `COPIED`;
  `solarclearing.SunPath`, `banana`, `banana_plan` (`secondary=`), `SECOND_COLOUR`; `linework` kind
  "solar_secondary"; panel fields `SunBy`, `ShowSecondary`, `Sec*` and `SECONDARY_GROUP`; `clearingservice`
  (`SECONDARY_KEYS`: set without anything waiting for Refresh); `profile.py`. Blender
  `solar_view._build_secondary`; QGIS `layers._load_solar_banana`.
- **UTF-8.** `encoding="utf-8"` on 39 text reads and writes in the three packages and on those of `core/tests`.
- **QGIS 4.** `panel_qt.add_to_box`.
- **Blender.** `session._forget_view_settings` (the way of cutting).
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- **The code and the IFC keep "state"** (`states.py`, `sid`, `RidgeDesignState`, the property names): renaming
  them would break every existing file and a great deal of code for nothing the person sees.
- **Esc by the operator's own `poll`**, not a modal handler: when no section is shown alone the key is not Ridge's
  at all.
- **A station and a vertex keep the small box** in click for options: they have no section of their own.
- **An older clearing's Sun by is worked out, not defaulted**, so that what it clears does not change by the
  update. Where both the hours and the window were limiting it (rare), the window is taken whole: said in the
  changelog.
- **The Secondary is not part of `solar_settings`**, so nothing that decides whether a clearing must be worked
  out again can see it.
- **Turned down:** a separate QGIS layer for the Secondary (its lines are in the banana's layer, marked and
  colored: one layer to switch); labels on the Secondary's lines in Blender (lines only, as asked).
- **Proposed for `docs/DECISIONS.md`**: the four rows of 261223 for 0.105.40.

## Tested

- Added: `core/tests/test_10540.py` (3), `blender/tests/test_10540_blender.py` (4),
  `qgis/tests/test_10540_qgis.py` (4). Changed: `test_10530_blender.py` (the keys), `test_093_core.py`,
  `test_1042_core.py`, `test_sources.py`, `test_lidar.py`.
- Full runs on this build's code: core all passed (466 s); Blender all passed (301 s); QGIS all passed but
  `test_hud.py::test_a_click_brings_up_a_plant_and_a_vertex`, which expected the box by the cursor: brought up to
  what was asked (the section alone) and passing, with its file, after. The QGIS test failing since 0.105.19
  passes. Tests that only checked the old wording ("design state") were brought up to the new name.
- **In a real Blender 5.3 window**: General's Iterations; a solar clearing's Sun by with only its own field, the
  Secondary caret, and the Secondary's purple lines inside the banana; click for options on a hardscape showing
  Hardscape alone; a real Esc key press, over the 3D view and over the Ridge panel, showing every section again.
- **Not tested**: a real QGIS window (none here: its tests run QGIS without one; Esc there is tested as the
  shortcut's own signal, not as a key press); a Mac; Windows beyond GitHub's run of the core suite.

## Open

- `test_081_blender.py` and `test_sections_blender.py` still fail when run in one Blender (each passes alone and
  in the suite's grouping). One cause is fixed here (the way of cutting carried over); another is left.
- The "faint copies over a plan" view fault: not looked at; there is nothing to reproduce it from.
- GitHub cancelled the Mac job of 0.105.39's check for want of a machine. If that goes on, the job should say so
  rather than show as failed.
