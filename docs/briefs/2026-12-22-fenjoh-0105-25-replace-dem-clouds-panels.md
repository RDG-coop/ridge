# 0.105.25: Replace DEM; a switched-off cloud not read; panels in Ridge's order; picking both ways

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: #26
- **Ridge version it starts from**: 0.105.24

## Asked for

Fen, testing 0.105.23 on Site E: "can we refresh with a new DEM, like what Im trying to do now? Seems like this is
something we need to resolve"; "with these refreshes the point cloud has been off ... is it for some reason
refreshing the point cloud when its off?"; "context used to be at the top of the Views tab right? Now its showing
randomly down ... make sure theres not some issue rearranging those"; "thats how Id like all lists to work. IN
blender select the geometry, in QGIS select the layer in the layers but dont 'select' in the viewport"; "it should
go the other way too"; "the preview outline seems to be tunneling tree to tree"; and, from his log, the Planting
panel slow with a Forest picked and "It follows L1, which isn't in this state" at every redraw.

## Done

See `docs/CHANGELOG.md`, 0.105.25. Files: `zones.py`, `hostsession.py`, `pointclouds.py`, `solarclearing.py`,
`clearing.py`, `clearingservice.py`, `plantservice.py`, `plantlife.py`, `hardscape.py`, `beneath.py`, `profile.py`,
`panel/`; Blender `ui.py`, `ops.py`, `lists.py`, `session.py`, `display.py`; `extensions/sunshade/blender.py`; QGIS
`dock.py`, `layers.py`, `session.py`; their tests.

## Decisions

- **Replace DEM compares with the stored ground, not with the old DEM** (which may be gone, as Fen's was). It asks
  that the new one cover 98% of the ground the project was built from. In Blender it works where a DEM can be read
  there (rasterio or GDAL, and pydelatin); where it can't, it says so.
- **The panels' names carry the order**, rather than renaming a panel each time one moves (0.105.23 did that for
  three). The cost is said in the changelog: which carets were open starts again when the order changes.
- **A cloud that is off is left out altogether**, its trees' shade too: where the scan's trees are the project's
  plants the cloud would count them twice, and where they are not the person has switched it off.
- **This build was cut here** so that Replace DEM reaches Fen, who is stopped by it. What was also agreed for
  0.105.25 (the draw order list, QGIS Rasters, the office's plan symbols, the rest of the design-state list, the
  three old QGIS failures) is 0.105.26.

## Tested

Added, passing: core `test_zones.py` (a DEM on another grid, half a foot higher: compared, replaced, the ground half
a foot higher; one that covers a third refused), `test_093_core.py` (a switched-off cloud not read; the limit
without corridors), `test_10521_core.py` (alike plants worked out once), `test_hardscape.py` (the paving's note);
Blender `test_071_blender.py` (a plant's row selects it; a pick in the view picks its row and shows its tab), the
panels' names in `test_blender.py` and others. The full runs: core and Blender all passed; QGIS all but
`test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19).

**Not tested, or not seen:**
- **Replace DEM on Fen's own file and DEM**, and in a real window in either app. The made-up site's DEM, shifted
  and raised, stands in for it.
- **Fen's 35 s Refresh on his Mac.** Measured here on Site E's copy with its cloud, headless.
- **The panels' order in a .blend saved by an older Ridge**: the names are new to Blender, which is what makes it
  lay them out afresh; not seen in such a file.
- **A click in a real window** picking its row (the test makes the object active and calls what Blender calls).
- QGIS in a real window.

## Open

- QGIS: plants are still selected on the map when their row is picked (their Status applies to the selection).
  For Fen to say whether that should change too.
