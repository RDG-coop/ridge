"""Build a Ridge IFC project from a DEM and GIS layers.

    python examples/build_site.py DATA_DIR OUT.ifc [--margin 250]

DATA_DIR holds one DEM (.tif) and Shapefiles. Layers named Plants* become
plants (field 'Species'); everything else becomes context.
"""

import argparse, glob, os, sys, time

import numpy as np
import shapely

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ridge_core.project import RidgeProject
from ridge_core import terrain, plants
from ridge_core.intake import context
from ridge_core.intake.readers import read_dem, read_vector
from ridge_core.sampling import GradeSampler


def build(data_dir, out, margin=250.0, pad_box=None, log=print, tile_size=100.0, demo_iteration=True):
    t0 = time.perf_counter()
    dem_path = glob.glob(os.path.join(data_dir, "*.tif"))[0]
    shps = sorted(glob.glob(os.path.join(data_dir, "*.shp")))
    vec = {os.path.splitext(os.path.basename(s))[0]: read_vector(s) for s in shps}
    plant_key = next((k for k in vec if k.lower().startswith("plant")), None)
    epsg = next(iter(vec.values()))[3]

    # working area: buildings and plants plus margin
    focus = [g for k, v in vec.items() if k.lower().startswith(("build", "plant")) for g in v[0]]
    work = shapely.union_all(focus).envelope.buffer(margin).envelope
    z, gt, nodata, dem_epsg = read_dem(dem_path, work.bounds)
    assert dem_epsg == epsg, (dem_epsg, epsg)
    cx, cy = work.centroid.x, work.centroid.y
    origin = (round(cx, -1), round(cy, -1), round(float(np.nanmedian(z)), -1))

    p = RidgeProject.create("Ridge Phase 1 test site", epsg, *origin, tile_size=tile_size)
    tiles = terrain.dem_to_tiles(z, gt, p, tile_size)
    for key, tin in tiles.items():
        terrain.write_tile(p, key, tin, "EXISTING", tile_size, survey=os.path.basename(dem_path), survey_date="2023")
    log(
        f"existing terrain: {len(tiles)} tiles of {tile_size:g} ft, "
        f"{sum(len(t.triangles) for t in tiles.values()):,} tris"
    )

    if pad_box:
        oe, on, oh = p.origin
        pad = shapely.box(pad_box[0] - oe, pad_box[1] - on, pad_box[2] - oe, pad_box[3] - on)
        pts = np.vstack([t.points for t in tiles.values()])
        inside = shapely.contains_xy(pad, pts[:, 0], pts[:, 1])
        if not inside.any():
            raise ValueError("pad lies outside the terrain extent; increase --margin")
        pad_z = float(np.round(np.median(pts[inside, 2]) + oh, 1)) - oh
        proposed = terrain.pad_tiles(tiles, pad, pad_z)
        for key, tin in proposed.items():
            terrain.write_tile(p, key, tin, "NEW", tile_size)
        log(f"proposed pad at {pad_z + oh:.1f} ft: {len(proposed)} tiles replaced")

    grade = GradeSampler(p)
    for key, (geoms, recs, schema, _) in vec.items():
        if key == plant_key:
            continue
        context.import_layer(p, geoms, recs, key, schema, source=key + ".shp", grade=grade)
        log(f"context layer {key}: {len(geoms)} features")

    if plant_key:
        geoms, recs, schema, _ = vec[plant_key]
        types = {}
        for i, (g, r) in enumerate(zip(geoms, recs)):
            sp = r.get("Species") or "Unknown"
            types.setdefault(sp, plants.add_species(p, sp))
            plants.add_plant(p, types[sp], g.x, g.y, grade, fid=i)
        log(f"plants: {len(geoms)} of {len(types)} species")

    if demo_iteration and pad_box:
        # Iteration 1: pad 3 ft lower, one tree moved, one removed, one added
        from ridge_core import states

        it = states.create_state(p, "Iteration 1")
        for el in terrain.surfaces(p, "NEW"):
            states.set_override(p, el, it, vis=False)
        for key, tin in terrain.pad_tiles(tiles, pad, pad_z - 3.0).items():
            terrain.write_tile(p, key, tin, "NEW", tile_size, state_id=it)
        g_it = GradeSampler(p, it)
        trees = plants.plants(p)
        x, y, _ = plants.plant_xyz(trees[0])
        plants.move_plant(p, trees[0], x + 25, y + 10, g_it, it)
        plants.remove_plant(p, trees[-1], it)
        plants.place_plant(
            p,
            plants.species_types(p)[trees[1].Name.rsplit(" ", 1)[0]],
            pad.centroid.x,
            pad.centroid.y,
            g_it,
            fid=100,
            sid=it,
        )
        plants.redrape(p, it, g_it)
        log("demo state 'Iteration 1': pad 3 ft lower, 1 tree moved, 1 removed, 1 added on the pad")

    t1 = time.perf_counter()
    p.save(out)
    t2 = time.perf_counter()
    log(f"build {t1 - t0:.1f}s, save {t2 - t1:.1f}s, file {os.path.getsize(out) / 1e6:.1f} MB")
    return p


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("out")
    ap.add_argument("--margin", type=float, default=250.0)
    ap.add_argument("--pad", type=float, nargs=4, metavar=("XMIN", "YMIN", "XMAX", "YMAX"))
    a = ap.parse_args()
    build(a.data_dir, a.out, a.margin, a.pad)
