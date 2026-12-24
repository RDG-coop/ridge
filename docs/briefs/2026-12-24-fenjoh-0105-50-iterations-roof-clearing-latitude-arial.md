# 0.105.50: iterations: a roof's clearing and its building; buildings by iteration in QGIS; the latitude; Arial

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/51
- **Ridge version it starts from**: 0.105.49

## Asked for

Fen, with a project of three iterations (Site E) and its diagnostics:

- "I have a file here where Id saved three different iterations with different clearing, structure and hardscape
  configurations. When I open it now, and change the iterations, in QGIS only the clearing moves, and in Blender,
  only the structure and clearing move ... the 'clearing area' is also acting very strangely, see screenshot, its
  huge. Can you look into this? Id really like the iterations and clearing to be very reliable."
- "can you use Open Sans font for all labels? Its more universal. Or even better Arial"
- A crash report of QGIS on a Mac, "on loading a file".
- (For the next build: "I cant seem to edit hardscapes ... howabout just an 'edit' icon next to the trash on the
  right side above each list"; "take a deep look at how the iterations works, and test all the different systems
  to make sure its really resilient".)

## Done

Looked at on a copy of the project, kept outside the repository.

- **The huge clearing** (`core/src/ridge_core/clearing.py` `building_under`, `adopt_building`;
  `clearingservice.py` `follow_buildings`): in two iterations the clearing's copy had no building, so the
  building it lies on was its shade. Found again at Refresh from the faces' own corners.
- **Buildings by iteration in QGIS** (`qgis/ridge_qgis/layers.py` `load_buildings`;
  `core/src/ridge_core/pointclouds.py` `left_out_shapes`): the outline asked for the iteration shown.
- **The latitude and longitude** (`qgis/ridge_qgis/session.py` `load_file`, `_write_site_latlon`): never kept
  from one project to the next.
- **Arial** (`qgis/ridge_qgis/styles.py` `label_font`, `StyleBook`; `blender/ridge_blender/labels.py`
  `label_font`).

## Decisions

- **The building is found from the faces, not asked for again**: the corners of faces taken from a building are
  that building's own points; nothing has to be picked again in each iteration.
- **Only the font's family is changed in QGIS**, and only on Ridge's own layers: sizes, weights and colors, and
  the person's own layers, are left.
- **Blender falls back** to the font metric-compatible with Arial, then to its own: a font is never shipped.
- The crash is in Qt's macOS code with no Python in the stack: nothing changed for it.

## Tested

- Added: `core/tests/test_10550.py`; `qgis/tests/test_10550_qgis.py` (a building's outline by iteration; the
  latitude after a project is loaded another way; every label in Arial, simple and by rules);
  `blender/tests/test_10550_blender.py` (the font loaded once, Blender's own when there is none).
- On a copy of Site E: no shade from buildings in any iteration (it was about half and two thirds); a few trees
  cut where it was every tree in reach; the building's outline where each iteration has it.
- Full runs: core, QGIS and Blender (the results in the pull request).
- **Not tested**: a real QGIS or Blender window; a Mac (Arial's file there is by its usual path, not seen); Fen's
  project after a Refresh in the apps themselves.

## Open

- **The iterations' hardscape**: the file holds one set, the same in every iteration, and an Alignment that
  belongs to no iteration shown. Not known whether the iterations' own were lost or never saved. Asked of Fen:
  in which app they were made, and whether an older copy has them.
- An Edit button on every list, and a deep look at iterations (asked 261224): the next build.
