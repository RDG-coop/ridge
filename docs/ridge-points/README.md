# For Ridge Points: what Ridge needs from it

This folder is where Ridge leaves word for **Ridge Points** (github.com/RDG-coop/ridge-points), RDG's point-cloud
classifier, and for whoever works on it (Fen, or Ridge Points' own agent). Point Ridge Points here.

- **What Ridge reads** is Ridge Points' own `docs/CONTRACT.md` (its version 6 now). That document is the contract;
  this folder never replaces it. Ridge reads it with `core/src/ridge_core/fromscan.py` (contracts 1 to 6).
- **A change Ridge asks for** is a brief here, one file each: `YYYY-MM-DD-<topic>.md`, newest last. Each says what
  Ridge needs, why, whether Ridge already copes without it, and how Ridge will read it once made.
- **The results file both test against** is Ridge Points' own `core/tests/data/golden_contract6.gpkg`, made at a
  made-up place; Ridge keeps a copy at the same path (`core/tests/test_fromscan.py`). When Ridge Points makes it
  again, copy it here again and run that test.
- **When Ridge Points makes one**, it changes its `docs/CONTRACT.md` (a new contract version if a layer or field
  is added) and says so in its own changelog; Ridge then adds the version to `fromscan.CONTRACTS`. Neither imports
  the other's code.

| Brief | Asks Ridge Points for | Needed? |
|---|---|---|
| `2026-12-20-buildings-area-crs.md` | Nothing for the light buildings; optionally an area to process; the map projection's EPSG in `run_info.crs` | Optional: Ridge copes without it |
| `2026-12-20-reply-categories-and-area.md` | Nothing: Ridge reads the Categories file and exports the area for the Boundary | Done (Ridge 0.100.0) |

Private data never goes here: no client names, places, files or paths (sites are Site A, Site B ...).
