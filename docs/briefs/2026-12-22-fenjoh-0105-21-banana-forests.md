# 0.105.21: the banana without fins and drawn at once; forests' mixes, species and messages

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code (the maintainers' Claude, on Fen's PC)
- **Pull request**: #22
- **Ridge version it starts from**: 0.105.20

## Asked for

Fen, 261222, testing 0.105.20 on Site E (pictures, the diagnostics and the file): the banana's "fins"; check that the
clearing cuts "only what they absolutely need to"; the banana "very responsive in real time ... and isn't
automatically doing the cutting prior to refresh" (asked which: "1", the trees at Refresh); a checkbox for each limit
"just above the solar banana checkbox"; a Forest's mix showing empty with the error "all species are already in the
mix"; no + to add a species; no model inputs on a Forest; "a pulldown for 'type' above the status" to take a tree out
of a Forest; what "Mixed" means.

## Done

- `solarclearing.SunPath.surface`: sides and rims walk the hull's corners in order (`turning`, `link`, `zipper`).
- `clearingservice._preview`: works nothing out; the outline and banana are drawn by the app at once.
- `clearing.limits_shown` (`ShowTreeLimit`, `ShowCloudLimit`), the panel's two checkboxes beside each other.
- Blender `lists`: the mix list follows the pick; `plantservice.species_of_row`: a heading of one species stands for it.
- `plantservice.add_new_species`, + in Lib › Plants (Blender `ridge.add_species`, QGIS `_Species.add`).
- Blender `ui._plant_library`: no model inputs for a Forest (`panel.FOREST_LOOK`).
- `panel.species_field` (every species with its type) above Status; `set_plant_option`: Species on a species' row.
- `log.said`; Blender `ops._fail` and QGIS `_report` show Ridge's own messages as words.

## Decisions

The trees worked out at Refresh only (Fen's "1"), taking back 0.105.16's worked out at every change. Species, not
type, in the pulldown: a tree needs a species to be drawn with; each choice says its type. The solar rule unchanged:
checked ray by ray on Site E, every cut tree is in the sun's way.

## Tested

New: `core/tests/test_10521_core.py`; `test_093_core.py` (no fins on three outlines; the limits' checkboxes);
`blender/tests/test_102_blender.py` (the mix when picked; + and a Forest's look; words); `test_093_blender.py` (a limit
switched off leaves the view); `qgis/tests/test_081_qgis.py` (+). Tests that expected the trees worked out at once now
work them out as Refresh does. Full run: in the pull request. On Site E (a copy outside the repository, in Blender
without a window): the banana follows a change in 0.15 to 0.18 s. **Not tested**: Site E in a real window; a Mac.

## Open

0.105.22: a clearing draped, free floating or from selected faces; plants' opacity.
