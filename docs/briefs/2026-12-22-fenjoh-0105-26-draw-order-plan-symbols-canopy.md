# 0.105.26: the draw order; the office's plan symbols and a canopy outline in QGIS; a new project's DEM kept

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.25

## Asked for

Fen: "maybe under general there could be a draw order list for major elements where the order matters ... terrain
would be at the bottom, then hardscape, then contours lines, then plants and objects over the contours and
buildings would be at the top with nothing over them. Right now contours come through buildings and its very
confusing"; "Our firm has a styles database, and in the attached there are a lot of great parametric tree styles.
Ideally in QGIS, Id love for the way trees and plants are made visibile to use these ... scaled so their diameter
is set by the correct diameter of the tree" (Deciduous-07, Evergreen-03 and, "for shrub you can use this",
Shrub-02); "in the 2D representation in QGIS could there be a canopy outline. That would basically 'dissolve' all
the trees and just show an outline where there are clearings?"; "you'll be saving the dem used in the Ridge Files
folder from now on right?".

## Done

See `docs/CHANGELOG.md`, 0.105.26. Files: `draworder.py` and `plansymbols.py` (new), `profile.py`, `naming.py`,
`hostsession.py`, `plantservice.py`, `panel/layout.py`, `panel/texts.py`, `intake/newproject.py`; Blender `ui.py`,
`ops.py`, `display.py`; QGIS `dock.py`, `layers.py`, `styles.py`; `AGENTS.md` (the two new modules).

## Decisions

- The draw order is the project's (one list, in the IFC), not each app's. In Blender it is used only for what lies
  on the ground (contours inside a building's outline); depth decides the rest there.
- The office's symbols are read from the office's own style database in the office library's folder. They are not
  shipped in Ridge: the repository is public and the symbols are the office's. Turned down for now: copying the
  symbols into the plugin. Fen decides.
- The symbol is sized from the plant's crown on the timeline's date (the `canopy` field), its largest part as wide
  as the crown and the rest in proportion.
- Canopy outline: trees only; a view setting (not in the IFC), off at first; QGIS only (a plan drawing).
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added, passing: core `test_draworder.py`, `test_plansymbols.py` (a made-up style database: found, listed, a symbol
chosen by kind and by a species' own choice); Blender `test_071_blender.py` (a contour not drawn inside a building
over it, drawn again with Contours moved above Structures); QGIS `test_cad_qgis.py` (the layers in the draw order,
Contours moved over the plants), `test_hardscape.py` (the plants drawn by the office's symbols sized from their
crowns, Ridge's own outline left out for them, all as before without a database; the canopy outline: one shape,
two parts for trees apart, the fern outside it, emptied when off), `test_session.py` (a new project's DEM beside
it). The full runs: core all passed; Blender all passed (20 processes); QGIS all but
`test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19).

**Not tested, or not seen:**

- QGIS in a real window: it does not start here. The office's symbols were read from a made-up database in the
  tests, and the office's real one only by its names and parts (read-only, outside the repository), never drawn.
- The draw order panel itself in a real Blender window (the sidebar's tab cannot be opened by script).
  The build was installed in a real Blender (5.3, Linux) and a copy of Site E opened: the order is read and moved
  there, but from above a roof hides the contours either way, so the pictures show no difference; the contours left
  out inside a building are counted by the test only.
- A Mac.

## Open

- A species' own choice of office symbol has its setting (`Ridge_PlantType.OfficeSymbol`) and no panel field yet.
- Whether the office's symbols should also be shipped in the plugin: Fen's call.
- Left for 0.105.27: the rest of the design-state list, QGIS Rasters, a scanned tree's own hull.
