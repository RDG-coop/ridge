# 0.105.23: the banana a clean skin; clearing as a whole; planting, context and DEM fixes

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.22

## Asked for

Fen, testing 0.105.22 on Site E, in his words: "it should have the boundary on the ground, and the arc of the banana
at the outside, and loft between the two boundaries ... crossing itself. And still has those weird fins"; "get rid of
those two info items at the bottom"; label size "resets"; "the 'trees limit' toggles have no actual information";
the hours-of-sun map "looks a bit strange ... a carrot menu at the bottom with its legend"; "refreshing when the tree
clearing is on seems to take a very long time"; "the main check box next to its panel carrot should shut off or start
up the entire process below it"; a clearing from a building's face in one step; a tree picked in the view picked in
the Planting list; Type on a forest's tree; the forest mix's + error; a mix row's percentage; "the name and type
should be at the top of the options"; "that name is fixed ... there should just be a default that can be changed";
the By distance caret; a property boundary's style "comes out really odd"; "a 'resample length'"; "always show
above"; General's Advanced at the bottom; "The source DEM was not found ... its not clear where I reconnect it";
"two sets of the same building"; a building picked in Structures selected in the view.

## Done

See `docs/CHANGELOG.md`, 0.105.23, item by item. Files: `solarclearing.py`, `clearing.py`, `clearingservice.py`,
`sources.py`, `zones.py`, `log.py`, `hostsession.py`, `plantservice.py`, `plantingservice.py`, `plantlibrary.py`,
`fromscan.py`, `scanservice.py`, `beneath.py`, `linework.py`, `listkinds.py`, `profile.py`, `panel/`; Blender
`__init__.py`, `display.py`, `labels.py`, `linestyle.py`, `lists.py`, `list_ops.py`, `ops.py`, `props.py`,
`solar_view.py`, `switches.py`, `ui.py`; QGIS `dock.py`, `layers.py`, `list_providers.py`, `panel_qt.py`,
`project_events.py`; their tests.

## Decisions

- **The banana is a convex hull**, not a loft strip by strip. Three lofts were tried first (the outline matched to
  the dome's edge by distance, by compass direction, by angle round the path's middle): each left strips passing
  through the dome or each other on some outline (Site E: 14, then 2, of 200). A hull cannot. What it costs: an
  outline with a notch is drawn as though it had none. Cutting is unchanged.
- **Resample length is 2 ft at first, not the 5 ft asked** ("say 5'?"). Every line on the ground has had a point
  every 2 ft since 0.33; 5 ft would follow the ground less closely than today. The broken boundary line was not its
  points: a 5 mm line is a ribbon 2.5 ft wide, flat, and half of it was under the slope. For Fen to overrule.
- **Use this DEM anyway** takes the person's word that the file is the same survey, checked only by its grid, and only
  where GDAL or rasterio is there to read it (not in Blender, which says so).
- **Bonsai's drawing is switched off, not removed**, and only where Ridge opened the file Bonsai holds.
- **A building's part is read back by its shape**, not by its matrix: whatever was done to it (object or Edit Mode)
  is what is written, as a mesh. A part that was another program's wall becomes the mesh it was left as. In an
  iteration the part is copied there and the original hidden there, as clearings do. Not done: a scanned building
  moved as a whole still moves in every state (for the design-state audit, next build).
- **Exports, Import and Advanced have new panel names in Blender** (`RIDGE_PT_*_2`): the only way found to make
  Blender place them afresh in a .blend saved with an older order. Not seen in such a file here.
- **Over hardscape is not in this build.** A clearing is one outline everywhere in the solar code; one made of
  several pieces, each with its own sun, is a change through all of it. Moved to 0.105.24, to be built next.

## Tested

Added, all passing: core `test_093_core.py` (the hull's shape; no "Wanted" line; Label size; the Limits row; the map's
caret; the section's switch; From selected faces), `test_sources.py` (a DEM missing, written into, taken),
`test_10521_core.py` (a mix's +; a tree followed; Type; Name and Type apart; a scanned species renamed and chosen),
`test_linework.py`, `test_beneath.py`; Blender `test_093_blender.py`, `test_102_blender.py`, `test_cad_blender.py`;
QGIS `test_081_qgis.py`, `test_fromscan_qgis.py`, `test_cad_qgis.py`, `test_clearing_qgis.py`. The full runs and
the look in a real window: in the pull request.

**Not tested, or not seen:**
- **The slow Refresh as Fen has it.** Measured here headless on Site E's copy without its point cloud: 12.3 s to
  about 7 s. His 35 s, with the cloud and a window, was not reproduced; the new timing line will say where it goes.
- **A building picked in Structures.** Here, on Site E's copy, picking either building selects its object. Not
  reproduced; Bonsai's duplicate objects may have been what was looked at. No fix beyond saying why when nothing can
  be selected.
- **General › Advanced at the bottom.** Fen's picture showed Advanced above Import and Exports in a saved .blend;
  the renamed panels are untested in such a file.
- **A part's gizmo and selection outline** in a real window: its origin is tested, not what Blender then draws.
- **The banana's labels on a Mac.** Made larger; no Mac here.
- **The DEM message's Locate DEM… popup** in a real Blender window (headless has no window to pop up in).
- QGIS in a real window (it does not start here): its panel by the QGIS suite, offscreen.

## Open

- **The DEM kept with the project, and replaced on purpose.** Fen's DEM was Ridge Points' own output, deleted and
  made again: the project was orphaned. Proposed for the next build: Collect files as the default when a project
  is made (a copy in a Sources folder beside the IFC), and Replace DEM… in QGIS (the new survey checked against the
  site, its difference from the ground now said, the starting terrain rebuilt and every phase regraded). Until then
  a DEM taken "anyway" leaves the terrain in the file as the old one built it.

- Whether 5 ft is wanted for the resample length after all.
- Over hardscape, and vehicles: 0.105.24.
