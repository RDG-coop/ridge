# 0.105.52: a plant model's pictures go with the Blender file, and trees from Ridge Points are in the first phase

- **Date**: 2026-12-24
- **Author**: fenjoh, with Claude Code
- **Pull request**: https://github.com/RDG-coop/ridge/pull/53
- **Ridge version it starts from**: 0.105.51

## Asked for

Fen, with a screenshot of pink trees and Ridge's diagnostics: "my trees lost their texture again. Can you debug
why this is happening?"

Fen: "whenever buildings and trees are brough in from Ridge Points, they should be placed in the Existing phase,
unless otherwise noted."

## Done

- **Pictures packed at saving** (`blender/ridge_blender/shared_paths.py` `kept_with_models`; called from
  `__init__.py` before the .blend is saved): the pictures of Ridge's plant models whose files are outside the
  project's folder.
- **Pictures looked for at opening** (`shared_paths.py` `found_again`, `find_by_name`, `library_folders`): by
  file name, in this computer's asset libraries.
- **An object with no id among the plants** (`blender/ridge_blender/plant_looks.py` `_facts`): passed over; it
  raised and stopped the plants being shown in another style.
- **Trees from Ridge Points** (`core/src/ridge_core/fromscan.py` `bring_in_trees`): placed in the first phase's
  Base; ones in a later phase moved there when brought in again.
- **An earlier phase's element in a later phase** (`core/src/ridge_core/states.py` `visible`;
  `core/src/ridge_core/edits.py` `delete`): an iteration's own showing or hiding is honoured; a plant deleted in
  a later phase's Base is marked Remove.

## Decisions

- **Packed, not copied into Ridge Files**: one step, nothing written beside the project, and it works for a
  person who has not got the library. It makes the .blend larger by those pictures.
- **Only the plant models' pictures**: other pictures a person loaded from elsewhere are theirs to keep where
  they are.
- **By name in the asset libraries**: a library keeps its file names on every computer. The first file of that
  name is taken; two libraries with one name for different pictures would give the wrong one (not seen).
- **Buildings were already in the first phase**: left as they were.
- **A scanned tree an iteration changed is not moved** to the first phase: only standard ones.

## Tested

- Added: `blender/tests/test_10552_blender.py` (a model's picture named by another computer's path is found in a
  made-up asset library, packed at saving, and still a picture with its file gone; one in no library is said;
  an object with no id among the plants is passed over). `core/tests/test_10552.py` (trees brought in are in
  the first phase and shown in both).
- Full runs: core, QGIS and Blender (the results in the pull request). The first core run failed the layers'
  test (`edits` imported `plants`, a layer above): the plant's part is now registered by `plants`
  (`edits.CARRIED`), and core was run whole again.
- **Not tested**: a real Blender window; a Mac; Botaniq's own library and its real pictures; the project the
  report came from (its .blend was not here: only its IFC).

## Open

- A .blend saved before this build by a computer that has the library still names the pictures by that
  computer's path: it must be saved once with this build there, or opened on a computer that has the library.
- The Edit button on every list; QGIS layers that need not be locked; the speed of grading; an existing tree's
  size at the first phase when its age is not known.
