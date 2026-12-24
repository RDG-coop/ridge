# 0.105.44: deleted by hand, three more kinds; QGIS line styles in Blender; protected trees

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #45
- **Ridge version it starts from**: 0.105.43

## Asked for

Fen 261223, of the list of what was asked for and not yet built: "Can you build all the items in the 'asked for by
you but not built yet'? Except no need for opacity control in QGIS, that's native and already available there. The
rest can hold for now!" The items, in his earlier words:

- "When you delete a ridge object in the blender or QGIS outliner, should ridge check in and see if it should
  delete the related Ridge objects?" (0.105.39 did six kinds.)
- "When context is imported with QGIS line styles, are those rendered as grease pencils? ... They dont seem to
  come in looking right in Blender."
- 261222: "Protected trees ... a tree no clearing ever cuts, even worked out again; how many hours of sun keeping
  it costs; easy to spot in both apps. We're using this to save oaks that are hundreds of years old."

## Done

- **Deleted by hand.** `blender/ridge_blender/deleted_view.py`: `OWN` (hardscape, point clouds), linked CAD
  drawings by their collection, one item counted once, `take` noting afresh.
- **Line styles.** `core/src/ridge_core/layerstyles.py`: `part_role`, `class_parts`, `feature_look`,
  `set_feature_looks`, `drop_parts`; `profile.py` (`Ridge_Source.Look`). `qgis/ridge_qgis/styles.py`:
  `_line_parts`, `feature_looks`; `reconcile.store_layer_styles`. `blender/ridge_blender/display.py`:
  `_context_objects` (an object a part of a class).
- **Protected trees.** `core/src/ridge_core/clearing.py`: `protected`, `protected_plants`, `removals` and its
  batch form; `solarclearing.py`: `Result.protected`, `keep`, `lines`; `panel/__init__.py`: the field's label and
  text, an Area clearing's line and rows; `linework.py` (the kind "protected_tree"), `naming.py`. Blender
  `solar_view.build_protected`, `display.py`; QGIS `layers._load_protected`.
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- **A hardscape and a drawing are removed only when none of their objects is left.** One layer or piece deleted
  alone is far more likely a slip than a wish to remove the whole thing, and it is drawn again.
- **Protection is asked where removals are worked out**, once, not in each clearing's own choosing: so a list of
  cuts ticked by hand, or made before the tree was marked, cannot remove it either.
- **The cost of a protected tree** is what the clearing would gain were it cut with the rest (not its shade
  alone, which other trees may share).
- **A casing is two bands, not a wide line under the fill**: overlapping line objects in Blender are drawn in
  an order that depends on the view; bands side by side are not.
- **Line styles: lines only.** Each part of a symbol is one line with a color, a width and dashes; a marker line
  is dots. Fills, labels and point markers are not carried: Blender's context is outlines.
- **A class's parts are styles named "<layer>#<class>~<part>"**, beside the layer's own: the layer's own look is
  still read by everything that read it.
- **Turned down:** the opacity control in QGIS (Fen: native there); dimensions, leaders and spots deleted by hand
  (they have no object in Blender to delete).
- **Proposed for `docs/DECISIONS.md`**: the three rows of 261223 for 0.105.44.

## Tested

- Added: `core/tests/test_10544.py` (2), `blender/tests/test_10544_blender.py` (3),
  `qgis/tests/test_10544_qgis.py` (2).
- Full runs on this build's code: core all passed (467 s); QGIS all passed (222 s); Blender all passed (271 s,
  on the last commit, with the casing drawn as bands).
- **In a real Blender 5.3 window**: a context layer with two classes: one feature cased (a light line with a dark
  band each side), the other red; a protected tree's gold ring. The look changed the build: a fill drawn on its
  casing came out in patches (lines one on another are drawn in an order that changes with the view), so a
  casing is now the two bands beside its fill.
- **Not tested**: a real QGIS window (none here); a Mac. Rule-based and graduated styles (the same reading as
  categories, by the legend's entries, but only categories are in the test). A real project's context layers.

## Open

- In QGIS a deleted feature removes its element and a removed Ridge layer comes back, as before: nothing new
  there.
- A marker line's own marker shape (an arrow, a tick) is drawn as a dot.
