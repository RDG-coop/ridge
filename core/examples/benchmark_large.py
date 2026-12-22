"""Large-DEM benchmark: build a whole-DEM Ridge project and measure it.

python examples/benchmark_large.py DEM.tif OUT.ifc [--tolerance 0.25] [--tile 100]
"""

import argparse, json, os, resource, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import numpy as np

from ridge_core import survey, terrain
from ridge_core.project import RidgeProject


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def run(dem, out, tolerance, tile, check_every=25):
    r = survey.DemReader(dem)
    x0, dx, _, y0, _, dy = r.geotransform
    bounds = (x0, y0 + dy * r.height, x0 + dx * r.width, y0)
    cells = r.width * r.height
    sample = r.read(r.width // 2 - 50, r.height // 2 - 50, 100, 100)
    origin = (
        round((bounds[0] + bounds[2]) / 2, -1),
        round((bounds[1] + bounds[3]) / 2, -1),
        round(float(np.nanmedian(sample)), -1),
    )
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Benchmark", 6590, *origin, tile_size=tile, unit=US_SURVEY_FOOT)
    p.path = out
    t0 = time.time()
    stats = survey.build_existing(p, dem, bounds, tile, tolerance, progress=None, log=lambda *a: None)
    t1 = time.time()
    p.save(out)
    t2 = time.time()
    q = RidgeProject.open(out)
    els = terrain.surfaces(q, "EXISTING")
    t3 = time.time()
    # independent tolerance check on every Nth tile, every cell
    worst = 0.0
    for el in els[::check_every]:
        b = terrain.ifcopenshell.util.element.get_pset(el, "Ridge_Terrain")
        z = r.read(b["BlockCol"], b["BlockRow"], b["BlockCols"], b["BlockRows"])
        t = terrain.read_surface(el)
        oe, on, oh = q.origin
        c = np.round((t.points[:, 0] + oe - x0) / dx - 0.5).astype(int) - b["BlockCol"]
        rr = np.round((t.points[:, 1] + on - y0) / dy - 0.5).astype(int) - b["BlockRow"]
        worst = max(worst, survey.tin_max_error(np.column_stack([c, rr]), t.triangles, z))
    res = {
        "dem": os.path.basename(dem),
        "dem_mb": round(os.path.getsize(dem) / 1e6, 1),
        "cells": cells,
        "acres": round(cells * dx * dx / 43560, 1),
        "tolerance_ft": tolerance,
        "tile_ft": tile,
        "tiles": stats["tiles"],
        "triangles": stats["triangles"],
        "full_res_triangles": 2 * stats["cells"],
        "percent_of_full": round(100 * stats["triangles"] / (2 * stats["cells"]), 1),
        "tiles_at_full_res": stats["full_tiles"],
        "build_s": round(t1 - t0, 1),
        "save_s": round(t2 - t1, 1),
        "reopen_s": round(t3 - t2, 1),
        "ifc_mb": round(os.path.getsize(out) / 1e6, 1),
        "peak_memory_mb": round(rss_mb()),
        "worst_deviation_ft_checked_tiles": round(worst, 4),
        "tiles_checked": len(els[::check_every]),
    }
    print(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dem")
    ap.add_argument("out")
    ap.add_argument("--tolerance", type=float, default=0.25)
    ap.add_argument("--tile", type=float, default=100.0)
    a = ap.parse_args()
    run(a.dem, a.out, a.tolerance, a.tile)
