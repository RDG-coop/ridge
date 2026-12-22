# 0.105.22: a clearing on a roof's faces or floating; Planting's Opacity

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code (the maintainers' Claude, on Fen's PC)
- **Pull request**: #23
- **Ridge version it starts from**: 0.105.21

## Asked for

Fen, 261222: "an optional pulldown to either shrinkwrap the mesh to the ground, or have it be free floating, so I can
move it to a roof. Shrinkwrap by default"; "We'll be using this clearing system to assess for solar panels as well, so
if it were possible to actually select the individual Blender face of a building and use that as the clearing, or one
or more faces, that would be amazing ... As one of the options for how a clearing shape is generated"; "a universal
opacity setting ... at the top of the plantings panel ... from 0 to 100"; "build both back to back".

## Done

- `clearing`: `PLACED`, `placed`, `plane_of`, `on_building`, `set_placed`, `set_elevation`, `set_from_faces`; in
  `asks` when off the ground. `solarclearing`: `SunPath` takes the plane; the work-out's points, cubes, terraces and
  buildings follow it. `clearingservice.use_faces`; the standard list's action `clearing_faces`;
  `HostSession.selected_faces` (Blender's in `session.py`). Panel: Placed, Elevation, Use selected faces. Blender
  `display._clearing_outlines` draws it on its plane.
- Blender `plant_opacity.py`, the scene's `ridge_plant_opacity`, applied after every redraw; QGIS
  `dock.set_plant_opacity`, the box at the top of Planting.

## Decisions

One plane per clearing (fitted to all the faces taken). Elevation a number in both apps. Opacity display only.

## Tested

`core/tests/test_093_core.py` (floating, faces, the plane, Refresh asked); `blender/tests/test_093_blender.py` (a
roof's two faces taken from a mesh; Opacity on plants with and without materials, after a redraw);
`qgis/tests/test_081_qgis.py` (Opacity on the plant layers). Full run: in the pull request. **Not tested**: a real
Ridge Points roof in a window; Botaniq's models with Opacity; a Mac.

## Open

Following the outline's own height when it is moved in Blender (Elevation is typed for now).
