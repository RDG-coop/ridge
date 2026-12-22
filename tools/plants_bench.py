"""How the core handles many plants (0.104.0; the outside review of 0.102.0's plants bench, kept so the next review
repeats it): an empty project, ten species, N plants; each step timed. Ridge Core alone, no app.

    python tools/plants_bench.py 2000 10000

Prints, for each N: placing them, IFC entities a plant, the file's size, every plant's status in a phase (one by
one, and all at once; with clearings too), every plant's visibility and position, redraping them (every one moved,
and none), and listing them.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core" / "src"))


class _Ground:
    def __init__(self, z):
        self.z = z

    def sample(self, xy):
        import numpy as np

        return np.full(len(xy), self.z)


def bench(n: int) -> dict:
    import numpy as np

    from ridge_core import phases, plants, states
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Bench", 6590, 0.0, 0.0, 100.0)
    kinds = [plants.add_species(p, f"Species {k}", f"Genus species{k}") for k in range(10)]
    rng = np.random.default_rng(1)
    pts = np.column_stack([rng.uniform(0, 2000, n), rng.uniform(0, 2000, n), np.full(n, 100.0)])
    before = len(list(p.model))
    out = {"plants": n}
    t = time.perf_counter()
    for k, t_ in enumerate(kinds):
        plants.place_plants(p, t_, pts[k::10], sid=states.BASE)
    out["place_plants s"] = time.perf_counter() - t
    out["entities a plant"] = (len(list(p.model)) - before) / n
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "bench.ifc"
        p.save(f)
        out["file MB"] = f.stat().st_size / 1e6
    els = plants.plants(p)
    pid = phases.phases(p)[0]["id"]
    t = time.perf_counter()
    for el in els:
        plants.status_in(p, el, pid)
    out["status_in every plant s"] = time.perf_counter() - t
    t = time.perf_counter()
    plants.statuses(p, els, pid)
    out["statuses, all at once s"] = time.perf_counter() - t
    # (0.104.1) with a second phase and four clearings in it, as on a site whose trees are being cleared
    import shapely

    from ridge_core import clearing

    pid2 = phases.add_phase(p, "Clearing")
    for k in range(4):
        clearing.add(p, shapely.box(k * 500, 0, k * 500 + 300, 2000), f"Clearing {k}", pid2)
    t = time.perf_counter()
    for el in els:
        plants.status_in(p, el, pid2)
    out["status_in, four clearings s"] = time.perf_counter() - t
    t = time.perf_counter()
    plants.statuses(p, els, pid2)
    out["statuses, four clearings s"] = time.perf_counter() - t
    t = time.perf_counter()
    for el in els:
        states.visible(p, el, states.BASE)
        states.position(p, el, states.BASE)
    out["visible and position s"] = time.perf_counter() - t
    t = time.perf_counter()
    plants.redrape(p, states.BASE, _Ground(101.0))
    out["redrape, every one moves s"] = time.perf_counter() - t
    t = time.perf_counter()
    plants.redrape(p, states.BASE, _Ground(101.0))
    out["redrape, none moves s"] = time.perf_counter() - t
    t = time.perf_counter()
    for _ in range(19):
        plants.plants(p)
    out["plants() 19 times s"] = time.perf_counter() - t
    return out


if __name__ == "__main__":
    for n in [int(a) for a in sys.argv[1:]] or [2000]:
        for k, v in bench(n).items():
            print(f"{k:>28}: {v:,.2f}" if isinstance(v, float) else f"{k:>28}: {v:,}")
        print()
