# 0.105.32: the Areas' and Alignments' origin on them; Project to terrain by default

- **Date**: 2026-12-23
- **Author**: fenjoh, with Claude Code
- **Pull request**: #33
- **Ridge version it starts from**: 0.105.31

## Asked for

Fen, while 0.105.31 was being built:

- "The center point / origin, ie. where the gadget centers, is way off of where the actual 'area' operation is."
- "Id like project to terrain to be the default height setting."
- "Sometimes when I move alignemnts or area in a new state, they end up reverting back to their original
  locations. Ill send a file and diagnostics shortly."
- "When I work on alignments and areas in a new iterations, all their settings (like for example their 'heights'
  settings) seem to reset to default."
- "In new design states, the hardscapes decouple from their alignments/areas."
- A colleague, opening a project in Blender 5.2 on Windows: "RuntimeError: Incompatible format: expected a
  CDT::VertInd array!" (with diagnostics); Fen: "Coud you run this build right away? Its a bit urgent."
- "When theres a new install, LibreDWG is needed but theres only a button to copy the mac install command. Can
  you add a second button to copy the windows URL?"
- "Proceed to the next build without holding. Never hold on a build in progress unless I specifically ask you to."

## Done

See `docs/CHANGELOG.md`, 0.105.32. Files: Blender `display.py` (`_bundle_object`, `bundle_local`), `list_ops.py`,
`draw_tool.py`, `edits.py`; QGIS `reconcile.py`; core `grading.py` (`NEW_HEIGHTS`); `AGENTS.md`,
`docs/ARCHITECTURE.md`.

The Windows opening: core `util.py` (`cdt_edges`), used in `background.py`, `hardscape.py`, `ground_solid.py`,
`tin.py`.

The Windows button: core `landfx_dwg.py` (`INSTALL_WINDOWS`), `panel/__init__.py`; both apps draw a notice's
copy buttons already.

**Not fixed, because not found:** a line going back to where it was in a new design state. The file and
diagnostics Fen said he would send had not come when this was built.

## Decisions

- The origin is the middle of the box round all of an object's lines. Each Area as an object of its own (the only
  way the gizmo could sit on each one in Object Mode) was turned down: one object a kind is how edits are told
  apart, and how Fen asked for them to be (0.8.6). Said to him; his to ask for.
- Project to terrain for both Areas and Alignments. Fen's words name no kind; he was asked whether he meant
  Alignments only and did not say, and the Area in his pictures is set to it. An Area with an elevation typed in
  QGIS stays a plane: an elevation typed is a plane asked for.
- The default is given where an app adds a line, not in `DEFAULTS`: that is what a line already in a file is read
  with when it says nothing, and changing it would change every such line.
- The three "in an iteration" reports: the core was checked for each before anything was changed, and keeps
  them. Nothing was changed for them here; what explains two of them is 0.105.31's fix.
- The Windows error is read as a type's name, not its size: numpy's uint32 is `unsigned long` on Windows and
  `unsigned int` elsewhere, and PythonCDT checks the name. `np.uintc` is `unsigned int` on all three. This was not
  run on Windows (there is none here to run it on): if the project still does not open there, the diagnosis was
  wrong and the diagnostics will say what it is instead.
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added: Blender `test_10532_blender.py` (the origin on the lines; a line added at the 3D cursor is where the cursor
is; the object moved whole is read; nothing waits as an edit; new lines projected, old ones as they were),
`test_iteration_edit_blender.py` (a line and an Area moved three times in an iteration; a line curved and moved
there, through a second Refresh, the Base and back, a save and reopening); QGIS `test_10532_qgis.py` (the default,
and the plane with an elevation typed); core `test_10532.py` (an iteration's copy keeps every setting). Two older
Blender tests read a point's height straight from the curve and now read it through the object's matrix.

Core `test_10532.py` also holds the edges' type and that every call to the library goes through it.

The full runs are in the pull request.

**Not tested, or not seen:**

- **Windows.** The fix for the project that would not open there is held only by a test of the type's name and of
  every call going through it, run on Linux.

- The gizmo itself in a real window; drawing with dimensions into the Areas object after the origin moved (the
  code path is changed; no test draws that way).
- Anything of this build in a real window; a Mac.

## Open

- A line going back to where it was in a new design state; the Bezier Alignment going straight at Refresh.
- Whether each Area should be an object of its own in Blender.
