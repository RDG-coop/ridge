# 0.105.24: design states kept to; the DEM kept with the project; updates said in Ridge

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: #25
- **Ridge version it starts from**: 0.105.23

## Asked for

Fen: "Can you do an audit of the system in the next build(s) that checks if any systems are not respond to the
design states, and make sure to fix?"; "Everything in the Lib panel is independent of design states, everything
else is by design state"; "a table in the Manual"; "my file keeps saying refresh is needed, but when I refresh is
says nothing needs refreshed"; "should a copy [of the DEM] be stored in the Ridge Files folder? ... Agree to make
that default"; "roll that release updates right in Ridge into the next build".

## Done

See `docs/CHANGELOG.md`, 0.105.24. The audit was a reading of the whole core (every kind of thing: add, move,
reshape, setting, delete; every reader), its result in this brief's Open and in STATUS. Files: `structures.py`,
`structureservice.py`, `fromscan.py`, `water.py`, `swmm.py`, `listkinds.py`, `regrade.py`, `sources.py`, `merge.py`,
`updates.py` (new), `plans.py`, `snow.py`, `windstudy.py`, `cadexport.py`, `solarclearing.py`, `habitat.py`,
`soilcarbon.py`, `helpdocs.py`, `profile.py`, `panel/`; Blender `scan_view.py`, `pond_view.py`, `ui.py`, `ops.py`,
`props.py`; QGIS `dock.py`, `reconcile.py`; their tests.

## Decisions

- **What follows the design state** is Fen's rule, recorded in DECISIONS, with the three kinds of exception he
  agreed (the site's facts, the tools for looking, the analyses' set-ups). `panel.STATE_SCOPE` is the list.
- **A whole building moved in an iteration** has each of its parts reshaped there (a copy of its own). Its parts
  become meshes there; a wall's openings are not cut into the copy.
- **A pond's values by state are kept in its own record** (`states`, `only`, `gone`), not as an element a state:
  ponds are records on the project, not elements. A name is one name in every state, as an operation's.
- **The DEM is copied at a Save, not when it is first referred to**: a project not yet saved has no folder to copy
  it into. Point clouds are not copied by default (they are large; Collect files copies them).
- **A DEM whose content differs is offered in the panel, not in a popup.** 0.105.23's popup could not be seen in a
  real window here, and on Fen's Mac it went with the mouse. The session keeps the file chosen (`dem_offered`, this
  session only) and the panel draws the button.
- **The update check installs nothing itself.** Blender's extensions updater and QGIS's plugin manager already
  install from RDG's repository; Ridge says a version is there and starts them. The suites never reach the network.

## Tested

Added, passing: core `test_plans.py` (parts, a whole building, made and removed, by state), `test_093_core.py`
(the trees of the state), `test_097_water_core.py` (ponds by state), `test_listkinds.py` (the table),
`test_sources.py` (the badge, the DEM kept, its line), `test_updates.py`; Blender `test_xsections_blender.py` (the
update line). The full runs: core and Blender all passed; QGIS all but the three known since 0.105.19.

**Not tested, or not seen:**
- **The update button in a real window**, in either app: Blender's `extensions.repo_sync_all` and
  `package_upgrade_all` and QGIS's plugin manager are started, not watched to the end. No newer version existed to
  install while this was built.
- **The DEM's copy on a shared drive** (Fen's project is on one): copied with Python's own copy; not tried there.
- QGIS in a real window (it does not start here).

## Open

- The rest of the design-state list (STATUS, Next).
- `fromscan.shapes` places a part by its own placement, not `states.position`: a part given a position override
  (none is, today) would not be drawn there.
