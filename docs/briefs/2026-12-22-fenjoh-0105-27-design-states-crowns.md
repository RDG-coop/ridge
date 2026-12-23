# 0.105.27: the rest of the design-state list; a scanned tree's own crown; a species' Office symbol

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: (added once opened)
- **Ridge version it starts from**: 0.105.26

## Asked for

Fen: "Can you do an audit of the system in the next build(s) that checks if any systems are not respond to the
design states, and make sure to fix?"; "Everything in the Lib panel is independent of design states, everything
else is by design state"; of the trees as the sun sees them, "convex hull might be better to get a good wrap of
the canopy"; and the office's plan symbols (0.105.26), whose per-species choice had no field.

## Done

See `docs/CHANGELOG.md`, 0.105.27. Files: `states.py` (`value`, `set_value`), `plants.py` (`own`; `set_species`),
`plantservice.py`, `plantareas.py`, `plantingservice.py`, `objects.py`, `panel/__init__.py`, `panel/layout.py`,
`fromscan.py` (the crowns), `solarclearing.py` (`_fill_tree`, `_fill_hull`), `clearingservice.py`,
`scanservice.py`, `profile.py`; Blender `display.py`, `edits.py`, `lists.py`; QGIS `list_providers.py`.

## Decisions

- Two ways for a setting to differ in an iteration: a value said by the state, or a copy of the element there. A
  plant is copied (its settings are read in some forty places with no state at hand); Follow ground is a value.
- An object's Kind is the object's own in every state: it is its IFC class. A linked building's place is the
  project's, as a linked drawing's. Both are said in the Manual's table. Fen may overrule either.
- A building's eye, snow's pile areas and a hardscape's texture were on the audit's list and are left as they
  are: an eye is a tool for looking, the pile areas are the season's set-up, a texture is a look from Lib.
- A crown is kept as at most 62 points (the furthest of the tree's points in fixed directions), not the full
  hull: about 600 bytes a tree. Turned down: reading the cloud at every Refresh (what 0.105.25 stopped).
- Proposed for `docs/DECISIONS.md`: recorded there by this build.

## Tested

Added, passing: core `test_states.py` (Follow ground and land cover by state; a plant changed in an iteration is
a copy there, the original as it was; a species change keeps an iteration's plant there), `test_10527_core.py` (a
leaning crown kept from a made-up cloud, the cubes filled inside it only; a tree with too few points; not read
again), `test_plansymbols.py` (the Office symbol pulldown). The full runs: core all passed; Blender all passed (20 processes); QGIS all but
`test_text_added_to_a_closed_section_is_not_drawn_over_its_title` (known since 0.105.19). The build was installed in
a real Blender (5.3, Linux) and a copy of Site E opened with its point cloud: 2,661 of 2,697 trees' crowns kept,
then a Refresh (6.9 s).

**Not tested, or not seen:**

- A plant changed in an iteration in a real window: the copy has a new id, so the row picked in the list may not
  stay picked after the change. Not looked at.
- The crowns' effect on which trees a real solar clearing cuts (Site E's copy: the crowns were kept and counted,
  no clearing was worked out with them and compared).
- Wind results are not marked stale when the design state changes (on the audit's list; left open).
- QGIS in a real window; a Mac.

## Open

- QGIS Rasters under Context, Over hardscape clearings and vehicles: the next builds.
