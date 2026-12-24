# 0.105.55: Name, Created in and Demolished in on every list of built things; buildings in a section

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.54

## Asked for

Fen: "Could additive objects (such as terrain operations, hardscapes, plantings, planting areas, clearings, ...
structures, and entourage/objects), all have under the list their first input be name, second be 'Created in',
and third be 'Demolished In'." "The 'created in' phase would always default to the one that you created it in,
the Demolished in would always default to 'Never'." "If you manually delete ... an object in a phase after it
was created ... it becomes demolished in that phase, and still exists in prior phases it was created in, but if
you manually delete in the phase it was created in, it outright deleted." "Re plants, their status can stay."
Of a demolished hardscape's ground: "Put it back".

Of 0.105.54's section drawing: "The trees arent using their profiles, many of them are those lollipop style.
And the building doesnt show up at all. Could you give this one more round".

## Done

- **Demolished in** (`core/src/ridge_core/phases.py` `demolished_in`, `can_demolish_in`, `set_demolished`,
  `gone_in`; `profile.py` `Ridge_Life`; `states.py` `visible`).
- **The delete rule** (`core/src/ridge_core/edits.py` `delete`; `hardscape.py` `remove`;
  `structureservice.py` `remove_building`).
- **The first options** (`core/src/ridge_core/hostsession.py` `life_fields`, `set_life`, `LIFE_LISTS`,
  `_life_of`, `list_life`, `set_list_life`; `panel/__init__.py` `NAME_KEY`, `DEMOLISHED_KEY`, `NEVER`,
  `LIFE_KEYS`, the labels of a building's and a clearing's phase; `qgis/ridge_qgis/panel_qt.py` `_with_life`,
  `_set_option`; `blender/ridge_blender/lists.py` `options`, `_own_options`, `set_option`).
- **The refill** (`core/src/ridge_core/earthworks.py` `_hardscape_rows`).
- **A section's buildings and stand-in trees** (`core/src/ridge_core/sectionviews.py` `_buildings`,
  `Cut.buildings`, `page`; `cadexport.py` `section_items`; `plantmodels.py` `_stock_profile`, `profile_for`).

## Decisions

- **Added where the apps read a list's options**, not in each list's own options: one rule, and the next list
  is one entry in `LIFE_LISTS`.
- **Plants' Status stays**; operations and clearings have no Demolished in; a building keeps its own Built in
  and Demolished in (0.105.30), renamed and after its Name.
- **"Put it back" is a count**: the terrain is the finished grade under a hardscape whatever happens to it.
- **A demolished row is not listed in the phases it is gone from.** It was said it would stay listed; it is
  undone from a phase it still stands in. Listing it greyed is open.
- **Buildings in a section from their parts' faces**, unioned: no hidden-line removal between buildings (the
  farthest is drawn first and palest, as the plants are).
- **A Forest's tree is its picked species' outline**, by the same pick as the view (`plants.forest_pick`): the
  stand-ins Fen saw were a Forest's 690 trees, not species without models (found from the project's file).
- **The stand-in tree** stays a stand-in for a species the IFC has no model for.

## Tested

- Added: `core/tests/test_10555.py`, `qgis/tests/test_10555_qgis.py`, `blender/tests/test_10555_blender.py`.
- Made on a copy of a real project and looked at as a PDF: a scanned building seen beyond the line, stand-in
  trees.
- Full runs: core, QGIS and Blender (the results in the pull request). The first full run failed four older
  tests of a building removed in a later phase (they expected it out of the project): brought to the rule.
- **Not tested**: real windows; a Mac; a linked architect's model in a section; each list's three options
  one by one in both apps (hardscape in both; the others through the core).

## Open

- **A question for Fen: a structure's Demolished in.** It keeps its 0.105.30 meaning (the last phase it is
  drawn in), so it reads one phase earlier than a hardscape's for the same thing. Changing it to read alike
  would change what every saved project's buildings say; the full runs showed the tests that hold the old
  meaning, and it was put back. Convert the saved value, or leave the two as they are?

- Demolished rows listed, greyed, in the phases they are gone from.
- Entourage objects' deletion by hand in Blender follows `edits.delete` (so the rule): not looked at.
- A section's buildings: openings, materials, hidden lines.
