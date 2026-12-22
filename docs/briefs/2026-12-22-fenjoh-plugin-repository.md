# Ridge in RDG's plugin repository: release rules, stable label, icon

- **Date**: 2026-12-22
- **Author**: fenjoh, with Claude Code
- **Pull request**: #PRNUM
- **Ridge version it starts from**: 0.105.18

## Asked for

Fen, after Ridge and Ridge Points were added to RDG's plugin repository (`RDG-coop/RDG-Plugins`) and installed from
it in QGIS and Blender: "Is there anything the Ridge and Ridge Points agents need to do to be involved in this?" The
release rules, the stable label and the install steps were proposed, and he asked for a pull request in each
repository. He had said both can be listed as stable. He then noticed that QGIS's plugin list shows Ridge
without its logo.

## Done

- `docs/MAINTAINING.md`, step 10 (Release): what RDG-Plugins needs from a release.
- `qgis/ridge_qgis/metadata.txt`: `experimental=False`, and `icon=icons/ridge32.png` (there was no icon line, so QGIS
  drew its own green puzzle piece). The version is untouched.
- `README.md`: installing a release from RDG-Plugins; the zip is for trying a build.
- `docs/ARCHITECTURE.md` §11: the update channels exist now (it said planned).

## Decisions

RDG-Plugins needs nothing from a build itself. It reads the newest published release every day, so what matters is how
a release is published; that is now written where a release is described. Proposed for `docs/DECISIONS.md`: Ridge for QGIS is no longer marked experimental (Fen, 261222: "Both can be
stable"), and releases reach people through RDG-Plugins.

## Tested

`tools/check_docs.py` and `tools/check_private.py` pass (without a private-names list on this computer);
`core/tests/test_docs.py` and `test_housekeeping.py`: 14 passed, 1 skipped. Both zips built with `tools/build.py`, and
the QGIS one put through RDG-Plugins' own packaging code: listed with its icon, not experimental.

**Not tested**: the icon in QGIS's own window; the full core, QGIS and Blender suites (no code changed, so no test was
added). `ruff check`, in the newest ruff, gives one warning in `core/src/ridge_core/tin.py` line 266, there before
this work and left alone.

## Open

The label and the icon reach people with the next release.
