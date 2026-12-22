# Ridge Core (Phase 1, in progress)

App-independent Python core for Ridge (Regenerative Design Group).
No Blender or QGIS imports. LGPL-3.0-or-later.

## Layout

    src/ridge_core/
      project.py    IFC 4.3 project: georeferencing, units, contexts, chunks, tile size
      units.py      CRS length units, including the US survey foot
      terrain.py    terrain tiles (DEM -> full-resolution TIN tiles), pad stand-in, terrain views
      sampling.py   finished-grade sampling per state
      plants.py     species types (instanced proxy + plan symbol), plants, re-draping
      states.py     Base + named iterations: overrides, resolution, promotion, flattening
      merge.py      merge-on-save via ifcmerge, per-session base snapshots
      util.py       fingerprints and value cleaning
      intake/       source-data import (needs pyproj; rasterio/pyogrio outside QGIS)
        context.py  GIS features <-> IFC with attributes preserved
        readers.py  DEM and vector readers
    examples/build_site.py   build a project from a DEM plus Shapefiles
    tests/                   pytest suite

The light core (everything outside intake/) needs only numpy, shapely and
IfcOpenShell, all of which Bonsai already provides inside Blender.

## Running

    pip install -e .
    python -m pytest -s                                    # synthetic tests
    RIDGE_SITE_DATA=/path/to/site python -m pytest -s      # real-site tests
    RIDGE_IFCMERGE=/path/to/ifcmerge python -m pytest      # include merge tests

## ifcmerge

Merge-on-save uses ifcmerge (GPL-3.0, run as a separate program). Use the Rust
port: install Rust from rustup.rs, then

    cargo install --git https://github.com/brunopostle/ifcmerge --root ~/.local ifcmerge

or build from its rust/ folder. Point RIDGE_IFCMERGE at the binary. Platform
binaries will be bundled in ridge_core/vendor/ once the repository has CI.
