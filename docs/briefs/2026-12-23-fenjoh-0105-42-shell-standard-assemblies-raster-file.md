# 0.105.42: a scanned building as one shell; standard assemblies; a raster from a GeoTIFF, with opacity

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #43
- **Ridge version it starts from**: 0.105.41

## Asked for

Fen 261223:

- "Note, when I imported I selected simple mesh, but ... it seems to be creating complex thick walls and roofs
  with different materials. In the 'simple' setting, it can just be one simple exterior mesh with no thickness,
  and the walls and roofs merged at a clean edge."
- "Re assemblies library, can ridge have it come preloaded with standard assemblies, even if its not connected to
  an office folder?"; "just propose a starter set and starter materials for now, and we can refine".
- "QGIS Rasters should be its own carrot, could this also just be rasters, and allow you to open a raster from a
  tif file? And could this have transparency, and by default be wrapped to the terrain?" (the caret and its name
  were 0.105.39).

## Done

- `core/src/ridge_core/fromscan.py`: `LIGHT_SHELL`, `_wall_face`, `_roof_face`, `build_light` (one open face set),
  `_face_set(closed=)`, `shapes` (kind "shell"). `blender/ridge_blender/scan_view.py`: the shell's color.
  `cadexport.py`: the shell is drawn as walls and roofs were. The panel's wording for Light.
- `core/src/ridge_core/assemblies.py`: `STARTER` grown (paving, walls, planting), `STANDARD`, `ensure_standard`;
  `hardscape.py`: ten more materials; `carbon.py`: their rows (or None); `profile.py`: `StandardAssemblies`;
  `hostsession.py`: given at the start of `core_refresh`.
- `core/src/ridge_core/ctxrasters.py`: a row's "opacity" and "source", `set_opacity`, `add_file`,
  `picture_frame`, `_tiff_tags`, `_picture_size_of`; `hostsession.py`: `add_raster_file`, `set_raster_opacity`.
  Blender: `ops.RIDGE_OT_raster_add`, `RIDGE_OT_raster` (what "opacity"), `ui.py` (the row's opacity icon, the
  button), `raster_view._material` (the fade). QGIS `dock.py`: a raster from a file is named as one and left
  alone when pictures are made again.
- Documents: CHANGELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- **Light is the shell; there is no third choice.** Fen asked for what "simple" should mean; the two-element form
  is gone for buildings brought in from now on. Full IFC and Make IFC are untouched.
- **Wall tops raised by the roof's thickness**, rather than the roof lowered: the roof's top is what was measured.
- **The standard set is added to the project, once, at Refresh** (not offered as rows that may be brought in):
  an assembly must be in the project to be chosen in a hardscape's pulldown, which is where Fen missed them. A
  project remembers it was given them, so deleting one is respected.
- **No reprojection in Blender.** Reading where a GeoTIFF lies needs only its tags; redrawing it in another
  coordinate system needs GDAL, which Blender has not got. Refused in words, with what to do.
- **The file is referenced, not copied**, as every source file is.
- **Opacity is asked for in a small box** (an icon on the row), not a slider on every row: the rows are drawn
  from the project's list, and a slider needs a property for each.
- **Proposed for `docs/DECISIONS.md`**: the three rows of 261223 for 0.105.42.

## Tested

- Added: `core/tests/test_10542.py` (2: the standard set; a GeoTIFF's place against rasterio's own reading, a
  BigTIFF, another coordinate system and a rotated one refused, a world file, the opacity),
  `blender/tests/test_10542_blender.py` (1). Changed: `core/tests/test_100_core.py` (the shell: no thickness, wall
  tops on the roof's surface), `test_ctxrasters.py`.
- Full runs on this build's code: QGIS all passed (217 s); Blender all passed (260 s); core all passed, after two
  materials tests that used "Bluestone" and "Granite" as made-up new names (now in the standard set) were given
  other names and the whole suite run again.
- **In a real Blender 5.3 window**: a building from a made-up scan brought in Light: one object, one color; a
  picture with a world file added from its file, draped on the ground, then faded to 40 %; the project given 30
  standard assemblies at its Refresh.
- **Not tested**: a real QGIS window (none here); a Mac. A real aerial photo of a site (the test's pictures are
  made up); a very large GeoTIFF in Blender (Blender reads the whole picture: not timed). The standard
  assemblies' build-ups are typical ones written from general practice, not checked against RDG's details.

## Open

- The standard assemblies and materials are for Fen to refine. Stone and brick are not counted in carbon (the
  source table's rows for them are not carried in Ridge yet): the carbon report says which.
- In QGIS a raster is added as before (a layer of the QGIS project, ticked); a file added in Blender shows in
  QGIS's list as "draped from its own file". Opacity has no control in QGIS's panel yet: there the layer's own
  opacity is in QGIS, and the draped one is Blender's.
