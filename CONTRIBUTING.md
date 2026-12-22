# Contributing to Ridge

Start with `docs/README.md` (the road map) and `AGENTS.md` (the rules for everyone, the contract for a brief and a
pull request, the map of the code): they apply to people and agents alike. Then `docs/ARCHITECTURE.md` §2: the
goals, and the working principles every change is checked against (§2.1).

This file holds **the one list of rules** that protect the user's data, and where code goes.

## Rules that keep the IFC trustworthy

1. **Logic goes in Ridge Core** (`core/src/ridge_core`). If QGIS and Blender would both need it, it
   belongs in the core. The plugins only translate between their own objects (layers, Blender
   objects) and core calls, and draw the interface.
2. **Lossless IFC.** Edit elements in place; never rebuild a file. Preserve what you don't
   understand.
3. **Every edit happens in a design state.** Use `ridge_core.states` and `ridge_core.edits`; Base is
   only changed when the active state is Base.
4. **The DEM is the terrain truth; derived data flows one way.** Everything downstream (IFC terrain
   tiles and zone surfaces, rasters, contours, display meshes) is regenerable from it and never
   feeds back. Derived data comes from the IFC alone, so every host computes the same thing.
   Source files (DEMs, point clouds) are referenced, never copied into the IFC.
5. **Standard IFC first.** Custom data goes in `Ridge_*` property sets only where nothing standard
   fits, and every such property is declared in `ridge_core/profile.py` (the tests fail otherwise).
6. **Units are explicit.** Project units are passed to IfcOpenShell (`is_si=False`); the US survey
   foot is never confused with the international foot.
7. **Never fail silently.** If something can't be done, say so in plain words. A handler that
   carries on after an error records it with `ridge_core.log.caught(error, "what was being done")`;
   lint rejects a handler that only passes.

Two more that follow from how files are shared:

8. **Nothing about one computer goes in the IFC.** No absolute paths, user names or cache locations.
   Per-computer facts live in the Ridge cache (see `ridge_core/sources.py`).
9. **Store things so two people's work merges.** Saves are merged entity by entity; two people
   changing the same value is a conflict. So never keep a list of independent things in one value
   on a shared entity (the IfcProject): give each thing its own entity or its own property, as
   phases (IfcTask), states (IfcGroup) and overrides (one property per state) do.

And one about the repository itself:

10. **No private information in the repository**: no email addresses or personal details, no client data (DEMs,
    point clouds, project files, shapefiles, scans, soil data), no file paths from anyone's computer, no keys.
    Tests run on the made-up site (`python tools/make_sample_site.py DIR`).

## Where code goes

- **One concern per module.** The large classes are split into mixins, each in its own file:
  - QGIS session: `session.py` (lifecycle, saving), `layers.py` (the layer tree), `reconcile.py`
    (layer edits to IFC edits).
  - QGIS panel: `dock.py` (the panel), `tasks.py` (background work), `project_events.py`
    (auto-open, drop-to-add, indicators).
  - Blender session: `session.py`, `display.py` (building the Ridge tree), `edits.py` (tree changes
    to IFC edits).

  Both sessions inherit `ridge_core.hostsession.HostSession`: anything both apps must do the same
  way (states, promote, flatten, phases, lists, analyses, recovery) goes there, once.

  Two people working on different features should rarely touch the same file.
- **Classes where there is identity or state** (the project, registries, element and operation
  kinds, sessions, readers, views); **plain functions for calculations** (simplification, sampling,
  volumes). Don't add classes for their own sake. (This is working principle 3.)
- **A new kind of element or terrain operation** is a class registered with `ridge_core.kinds`
  (ARCHITECTURE §4.2), not an `if` added to the regrade, the phases or the panel.
- **Other modules don't reach into a module's private names** (`_name`) or hang attributes on the
  project. What must be remembered about the model goes through `project.cached(key, build)`.

## Style and checks

- `ruff check` and `ruff format` must be clean (configured in `pyproject.toml`).
- Every public module, class and function has a docstring saying what it is for.
- Every change comes with a test; every reported bug gets a test that reproduces it first.
  Tests that need a site run on RDG's sample site or on the made-up one from
  `python tools/make_sample_site.py DIR` (set `RIDGE_SITE_DATA`); anything Bonsai-specific is
  tested with `fake_bonsai`.
- Run the suites your change touches before pushing (`docs/DEVELOPMENT.md`), and again after any automatic fix (ruff).

## Forks, branches and pull requests

- **Fork** `RDG-coop/ridge`, and work on a branch named for the work (`fix/rotation-input`). Keep your fork's
  `main` in step with ours (GitHub's "Sync fork").
- **One subject per pull request**, into `RDG-coop/ridge` `main`. Fill in the template; add your brief
  (`docs/briefs/`, `AGENTS.md`, "The contract").
- Small commits with a clear first line ("QGIS: contours from terrain rasters").
- **Sign off every commit** (`git commit -s`): the `Signed-off-by:` line says you wrote the change, or may contribute
  it, and that it is under Ridge's licence, the GPL-3.0-or-later (the Developer Certificate of Origin,
  https://developercertificate.org). Use your GitHub noreply address, not a private one.
- **Only Fen merges.** The maintainers review, run the suites, and record the decisions and the change in
  `docs/DECISIONS.md` and `docs/CHANGELOG.md` when it is merged. Leave those, `docs/STATUS.md` and the version
  files to them.
- Versions live in three places, bumped together by the maintainers at a build (`tools/build.py` refuses a build
  when they differ): `qgis/ridge_qgis/metadata.txt`, `blender/ridge_blender/blender_manifest.toml` and
  `core/src/ridge_core/__init__.py` (the version stamped into every IFC).
