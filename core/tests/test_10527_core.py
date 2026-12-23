"""0.105.27: a scanned tree's own crown, kept from its points in the cloud, for its shade."""

import numpy as np
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import fromscan, plants, pointclouds, solarclearing
from ridge_core.sampling import GradeSampler


def test_a_scanned_trees_own_crown_is_kept_from_the_cloud_and_shades(flat, monkeypatch):  # noqa: F811
    """Fen 261222, of the plants' rounded crowns in a solar clearing: "convex hull might be better to get a good
    wrap of the canopy". Each scanned tree's points in the project's point cloud (its TreeID) are kept on its plant
    as the few that span them, relative to where it stands; a solar clearing fills the cubes inside their hull, not
    a rounded crown: a tree whose crown leans east shades to the east and not to the west. A tree with too few
    points keeps its rounded crown; one that has a crown is not read again unless asked."""
    p = flat
    oak = plants.add_species(p, "Oak")
    grade = GradeSampler(p)
    a = plants.place_plant(p, oak, 100.0, 100.0, grade)
    b = plants.place_plant(p, oak, 100.0, 140.0, grade)
    for el, tid in ((a, 7), (b, 8)):
        p.set_pset(el, fromscan.PSET, {"Kind": "tree", "Source": "scan.gpkg", "SourceId": str(tid)})
    z0 = float(grade.sample([(100.0, 100.0)])[0])
    rng = np.random.default_rng(3)
    # tree 7: a crown from 20 to 50 above the ground, 4 wide to the west of its trunk and 16 to the east
    lean = np.column_stack([100.0 + rng.uniform(-4, 16, 600), 100.0 + rng.uniform(-8, 8, 600),
                            z0 + rng.uniform(20, 50, 600)])  # fmt: skip
    few = np.column_stack([100.0 + rng.uniform(-3, 3, 5), 140.0 + rng.uniform(-3, 3, 5), z0 + rng.uniform(10, 20, 5)])
    xyz = np.vstack([lean, few, [[150.0, 150.0, z0 + 1.0]]])
    tid = np.array([7] * 600 + [8] * 5 + [0])
    cloud = type("C", (), {"GlobalId": "CLOUD-1", "Name": "Scan"})()
    reads = []
    monkeypatch.setattr(pointclouds, "point_clouds", lambda project, sid=None: [cloud])
    monkeypatch.setattr(pointclouds, "locate", lambda project, el: "scan.laz")
    monkeypatch.setattr(pointclouds, "read_for_display",
                        lambda *a, **k: reads.append(1) or (xyz.copy(), None, None, tid.copy()))  # fmt: skip
    assert fromscan.crown_of(a) is None
    kept, notes = fromscan.keep_crowns(p)
    assert kept == 1 and notes == [] and fromscan.crown_of(b) is None
    own = fromscan.crown_of(a)
    assert own is not None and 4 <= len(own) <= 62
    assert -4.5 < own[:, 0].min() < -3.0 and 15.0 < own[:, 0].max() < 16.5  # (relative to its trunk)
    assert 19.5 < own[:, 2].min() < 22.0 and 48.0 < own[:, 2].max() < 50.5  # (and to the ground there)
    assert fromscan.keep_crowns(p)[0] == 0 and len(reads) == 2  # (tree 8 looked for again; tree 7 is kept)
    assert fromscan.keep_crowns(p, again=True)[0] == 1
    assert fromscan.keep_crowns(p, mark=True)[0] == 0 and len(reads) == 4  # (tree 8: looked for, none: marked)
    assert fromscan.keep_crowns(p)[0] == 0 and len(reads) == 4 and fromscan.crown_of(b) is None  # (not read again)

    # in the sun's cubes: inside its own hull only
    grid = solarclearing._Grid(p, (60.0, 60.0, 140.0, 140.0), z0 - 5.0, z0 + 80.0, 1.0, 2.0)
    grid.ground[:] = z0
    tree = solarclearing.Tree("plant:a", "Oak")
    solarclearing._fill_tree(grid, 0, tree, (100.0, 100.0), 15.0, 50.0, 12.0, a)
    assert tree.hull and tree.crown is not None
    i, j, k = np.nonzero(grid.tree == 0)
    x, y = grid.centres(i, j)
    z = grid.z0 + (k + 0.5) * grid.v
    assert len(x) > 200 and x.min() > 95.0 and x.max() > 112.0 and x.max() < 117.0
    assert z.min() > z0 + 19.0 and z.max() < z0 + 51.0
    other = solarclearing.Tree("plant:b", "Oak")  # (no crown kept: its rounded crown, the same on every side)
    solarclearing._fill_tree(grid, 1, other, (100.0, 100.0), 15.0, 50.0, 12.0, b)
    assert not other.hull
    i, _j, _k = np.nonzero(grid.tree == 1)
    xr, _y = grid.centres(i, _j)
    assert xr.min() < 92.0 and xr.max() > 108.0
