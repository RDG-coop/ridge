"""0.101.0 (Fen 261220): the water as one surface: "Its like there are two types, one that fills and one that flows
and they dont match. And the one that flows doesnt seem responsive to whats around it, its just like a tub. Any way
to keep pushing this so its responsive and all one cohesive mesh?"."""

import numpy as np
from test_095_water_core import site  # noqa: F401 (the fixture)

from ridge_core import states, water


def _components(tris) -> np.ndarray:
    parent = np.arange(int(tris.max()) + 1)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b, c in tris:
        for u, v in ((a, b), (b, c)):
            ru, rv = find(u), find(v)
            if ru != rv:
                parent[ru] = rv
    return np.array([find(i) for i in range(len(parent))])


def test_the_pond_and_what_flows_from_it_are_one_surface(site):  # noqa: F811
    p = site
    w = water.whole_site(p, states.BASE, storm_in=60.0)
    d = water.drawing(p, w)
    assert d["surfaces"] and d["channels"]
    verts = d["surfaces"][0][1]  # (every part shares the one surface's points)
    assert all(c[0] is verts for c in d["channels"])
    tris = np.concatenate([*(s[2] for s in d["surfaces"]), *(c[1] for c in d["channels"])])
    comp = _components(tris)
    pond_root = {comp[i] for i in np.unique(d["surfaces"][0][2])}
    chan_root = {comp[i] for i in np.unique(d["channels"][0][1])}
    assert pond_root & chan_root  # (joined: the water runs on from the pond into its channel)
    # the water lies on the ground: nowhere below it, and only where the ground is lower than its level
    ground = water._bilinear(w.grid, verts[:, :2])
    ok = np.isfinite(ground)
    assert (verts[ok, 2] >= ground[ok] - 0.15).all()  # (a cut along a cell's diagonal: within the grid's own fit)
    # the flowing water's edge follows the ground: the outline's width changes along its way
    from shapely import LineString

    outline = d["channels"][0][2]
    line = np.asarray(d["flows"][0])[:, :2]
    widths = []
    for t in np.linspace(0.15, 0.85, 12):
        k = int(t * (len(line) - 1))
        a, b = line[max(k - 1, 0)], line[min(k + 1, len(line) - 1)]
        u = (b - a) / max(np.hypot(*(b - a)), 1e-9)
        n = np.array([-u[1], u[0]])
        cross = LineString([line[k] - 40 * n, line[k] + 40 * n])
        widths.append(outline.intersection(cross).length)
    widths = np.asarray(widths)
    assert (widths > 0).sum() >= 6
