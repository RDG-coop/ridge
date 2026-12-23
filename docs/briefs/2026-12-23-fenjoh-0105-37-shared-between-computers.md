# 0.105.37: a project shared between computers; a clearing's phase; a hang leaves a trace

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.36

## Asked for

Fen 261223, with a colleague's project file, .blend screenshots and both apps' diagnostics: "she had a problem
where Blender was hanging, I think when she hit refresh, but I cant remember the context. She was also having an
issue in blender where she was selecting a Cross Section for an area operation called I think retaining walls. Can
you review. Also see screenshot ... it appears many of the paths stored in the blender are full paths vs relative,
including the Ridge file. So when I open the Blend file, Im seeing this. Thoughts?"; "do you see any other issues
with sharing files between different people that are on different computers? Paths? Missing data? Everything
should be stored in the IFC, Ridge Files, etc and relative paths should find them. Any other possible issues?";
"I have a clearing thats in the proposed phase, but when Im viewing existing, I still see it."

## Done

- `util.portable_rel`, `from_rel`, `file_name`, `find_moved`; used in `sources.py`, `linked.py`, `survey.py`,
  `pointclouds.py`, `cad.py`, `resultrasters.py`, `ctxrasters.py`.
- Blender: `ops.RIDGE_OT_reconnect` looks from the .blend's folder; `session.remember_from_blend` (at open and
  before every save, `__init__._on_save_pre`); `ui.py` (the file's name; "Find it from this Blender file's
  folder").
- QGIS: `project_events._project_path`; `layers.py` keeps `ridge/project_rel`.
- Blender `textures_view.pictures_here`: a texture's material (one look, and the by-season one) is made again
  when the pictures it reads are not files on this computer.
- `clearingservice.in_phase`, part of `shown`; QGIS `layers.load_clearings`; a line in the clearing's options.
- `log.started`; called in `hostsession.core_refresh` and `regrade` (each operation, each pass).
- Documents: CTried on a copy of her project with its DEM (kept outside the
  repository), in Blender without a window on Linux: the "Retaining Wall Patio" cross-section put on her Area and
  taken off again, with a Refresh each time, in the Base and in both iterations, with the section's exact cut and
  the work area on: each Refresh finished in about 2 s. Also her cross-sections and Area settings on the made-up
  site: the same. Her Blender diagnostics end with a Save and nothing after: a hang wrote nothing. Not tried: her
  Windows computer, a real window, Blender's own Undo, her .blend (not sent). With this build the file will say
  what was started last.ELOG, DECISIONS, STATUS, ARCHITECTURE, the map in AGENTS.md; the three version files.

## Decisions

- Old files are not rewritten: their backslash paths are read as they are.
- The whole path stays in the .blend and the QGIS project beside the new relative one.
- A clearing with no phase is every phase's. A later phase's clearing stays in the list.
- "Started" lines go to the file only, not among the handled problems.

## Tested

- Added: core `test_10537.py` (a relative path kept with forward slashes and read with either; a file kept by
  another computer's path found from this one's folder; a linked model and a source kept with backslashes found; a
  later phase's clearing not shown, and said; "Started" lines in the diagnostics file); Blender
  `test_10537_blender.py` (a .blend carrying a Windows path reconnects; a later phase's clearing not drawn; a
  texture's material made again when its pictures are elsewhere); QGIS `test_10537_qgis.py` (a QGIS project
  carrying a Windows path finds its IFC; a later phase's clearing not in the layer, and not read as deleted).
- Full runs: core all passed (585 s) and QGIS all but the known
  `test_text_added_to_a_closed_section_is_not_drawn_over_its_title`, both on the commit before the texture
  change (Blender only); Blender all passed (370 s) on the final commit.
- On a copy of the colleague's project with its DEM (outside the repository), on Linux: the DEM, kept as
  "Ridge Files\\Sources\\…", was found and the terrain regraded.
- **Not tested**: a Mac; Windows; a real shared drive mounted under two roots; a real window in either app (the
  panel's new button and wording were not looked at); the colleague's point cloud and linked model themselves
  (their files were not here: the reading of their kept paths is tested with made-up files).

## Open

- **The colleague's hang at Refresh was not reproduced.** Tried on a copy of her project with its DEM (kept outside the
  repository), in Blender without a window on Linux: the "Retaining Wall Patio" cross-section put on her Area and
  taken off again, with a Refresh each time, in the Base and in both iterations, with the section's exact cut and
  the work area on: each Refresh finished in about 2 s. Also her cross-sections and Area settings on the made-up
  site: the same. Her Blender diagnostics end with a Save and nothing after: a hang wrote nothing. Not tried: her
  Windows computer, a real window, Blender's own Undo, her .blend (not sent). With this build the file will say
  what was started last.
- What stays each computer's own: the Ridge Points file chosen, the office library, the cache folder; Blender's
  own external paths (textures, models outside Ridge Files).
