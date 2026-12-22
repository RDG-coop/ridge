"""0.99.0 (Fen 261220): snow on roofs as a lump tapering to the roof's edges, none on window sills."""

import math

import numpy as np
import shapely

from ridge_core import roofsnow


def _gable():
    """A 20 x 30 ft house, its gable roof at 25° from 10 ft up to its ridge, and a sill 0.4 ft deep along its side."""
    h = 10 * math.tan(math.radians(25))
    eaves = [(0, 0, 10), (20, 0, 10), (20, 30, 10), (0, 30, 10)]
    ridge = [(10, 0, 10 + h), (10, 30, 10 + h)]
    sill = [(-0.4, 5, 4), (0, 5, 4), (0, 9, 4), (-0.4, 9, 4)]  # (flat, narrow)
    v = eaves + ridge + sill
    t = [(0, 4, 5), (0, 5, 3), (4, 1, 2), (4, 2, 5), (6, 7, 8), (6, 8, 9)]
    return np.array(v, float), np.array(t), h


def test_a_roofs_snow_is_a_lump_and_leaves_the_sill():
    v, t, h = _gable()
    depth = 1.0
    sv, st = roofsnow.layer(v, t, depth, 1.0)
    assert len(st)
    n = len(sv) // 2
    top, bottom = sv[:n], sv[n:]
    thick = top[:, 2] - bottom[:, 2]
    xy = top[:, :2]
    assert not ((xy[:, 0] < 0) & (xy[:, 1] > 4) & (xy[:, 1] < 10)).any()  # (none on the sill)
    plan = shapely.box(0, 0, 20, 30)
    edge = np.asarray(shapely.distance(plan.boundary, shapely.points(xy)), float) < 1e-6
    assert edge.any() and np.allclose(thick[edge], 0.0, atol=1e-2)  # (nothing at the eaves: it rounds down)
    middle = (np.abs(xy[:, 0] - 5) < 1) & (np.abs(xy[:, 1] - 15) < 1)
    assert middle.any() and np.all(thick[middle] > 0.9 * depth)  # (25°: shallower than the slope it slides from)
    roof_z = 10 + (10 - np.abs(xy[middle, 0] - 10)) * math.tan(math.radians(25))
    assert np.allclose(bottom[middle, 2], roof_z, atol=0.05)  # (on the roof itself)


def test_a_steep_roof_holds_none():
    v, t, _h = _gable()
    steep = v.copy()
    steep[4:6, 2] = 10 + 10 * math.tan(math.radians(60))
    sv, st = roofsnow.layer(steep[:6], t[:4], 1.0, 1.0)
    assert not len(st)


def test_a_pond_filled_over_its_bank_spills_downhill():
    """Fen 261220: "Ive set the pond level way over that, but it just stops rather than flowing over. Ideally the
    water would flow over at the lowest point and flow downhil until if found the next lowest point"."""
    from test_095_water_core import BOWLS, R, _site

    from ridge_core import states, water

    p = _site()
    up = water.add(p, shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper")
    water.set_value(p, up, "WaterBy", "level")
    w0 = water.work_out(p, states.BASE)
    [u0] = w0.ponds
    bank = u0.spill + p.origin[2]
    water.set_value(p, up, "WaterLevel", bank + 3.0)
    w = water.work_out(p, states.BASE)
    [u] = w.ponds
    assert u.level == u0.spill and u.out_spill > 0  # (full to its bank; the rest over it)
    assert any("spills over there and runs downhill" in x for x in u.notes)
    moving = [f for f in w.flows if f.volume > 0]
    assert moving and moving[0].line[0, 0] > BOWLS[0][0]  # (from its lowest bank, east, downhill)
    assert w.lows  # (it reaches the lower bowl and fills it)
    lx = np.mean([shapely.centroid(poly).x for poly, _z in w.lows])
    assert abs(lx - BOWLS[1][0]) < R
    d = water.drawing(p, w)
    assert d["channels"]  # (drawn as water running down)


def test_snow_lumps_on_any_tree_like_botaniqs():
    """Fen 261220: "If it was possible to see how botaniq adds snow to a normal tree ... and just have ridge do
    something on any of the trees": lumps on what faces up and is open to the sky, none underneath."""
    from ridge_core import plantsnow

    rng = np.random.default_rng(1)
    # a made-up crown: flat leaves (facing up) in three tiers, and a trunk's sides
    verts, tris = [], []
    for z in (2.0, 3.0, 4.0):
        for _ in range(60):
            x, y = rng.uniform(-1, 1, 2) * (5 - z) / 3
            i = len(verts)
            verts += [(x, y, z), (x + 0.2, y, z), (x, y + 0.2, z)]
            tris.append((i, i + 1, i + 2))
    i = len(verts)
    verts += [(-0.1, 0, 0), (0.1, 0, 0), (0.1, 0, 2), (-0.1, 0, 2)]
    tris += [(i, i + 1, i + 2), (i, i + 2, i + 3)]
    v, t = plantsnow.lumps(np.array(verts), np.array(tris), seed=3)
    assert len(t) and len(v) % (2 * plantsnow.SIDES + 2) == 0
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    _u, cnt = np.unique(e, axis=0, return_counts=True)
    assert (cnt == 2).all()  # (each lump closed)
    assert v[:, 2].min() > 1.5  # (on the leaves, none on the trunk's sides)
    again, _t = plantsnow.lumps(np.array(verts), np.array(tris), seed=3)
    assert np.allclose(again, v)  # (the same each time: made once a model)


def test_botaniqs_winter_model_is_found_for_its_summer_one():
    from ridge_core import plantsnow

    names = ["bq_Tree_Cedrus-brevifolia_A_winter", "bq_Tree_Cedrus-brevifolia_A_winter.001",
             "bq_Tree_Chamaecyparis-lawsoniana_B_winter", "bq_Tree_Picea-abies_C_winter"]  # fmt: skip
    f = plantsnow.winter_partner
    assert f("bq_Tree_Chamaecyparis-lawsoniana_B_spring-summer-autumn.001", names) == names[2]
    assert f("bq_Tree_Cedrus-brevifolia_B_spring-summer-autumn", names) == names[0]  # (another letter: still it)
    assert f("bq_Tree_Acer-rubrum_A_summer", names) is None and f("Oak", names) is None
    assert f("bq_Tree_Cedrus-brevifolia_A_winter", names) is None


def test_thousands_of_scanned_trees_come_in_quickly(tmp_path):
    """Fen 261220: 6,500 trees from Ridge Points "on a pinwheel for a few minutes": each tree joined the site's, the
    species' and the planting group's lists one at a time, every list written again whole each time (3,000 took 31 s,
    the time going up with the square of the number). All at once now, with its progress said."""
    import time

    from test_hardscape import ORIGIN, TILE, _flat

    from ridge_core import fromscan, plants, terrain
    from ridge_core.fromscan_sample import write_gpkg
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Trees", 6590, *ORIGIN, tile_size=TILE, unit=US_SURVEY_FOOT)
    z, gt = _flat(z0=300.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    rng = np.random.default_rng(0)
    n = 1500
    trees = [(shapely.Point(ORIGIN[0] + rng.uniform(-200, 200), ORIGIN[1] + rng.uniform(-200, 200)), i, 300.0,
              40.0, 25.0, 10.0, 1.0, 0.8, "traced", "traced") for i in range(n)]  # fmt: skip
    write_gpkg(tmp_path / "t.gpkg", trees)
    said = []
    t0 = time.perf_counter()
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)  # (0.100.0: the project area by default)
    got = fromscan.bring_in_trees(p, fromscan.open_run(tmp_path / "t.gpkg"), progress=said.append)
    took = time.perf_counter() - t0
    assert got.added == n and len(plants.plants(p)) == n
    assert took < 15.0, took  # (7 s here; 12 s before, and 31 s for 3,000)
    assert said and said == sorted(said) and said[-1] <= 1.0
    el = plants.plants(p)[0]
    assert el.ContainedInStructure and el.IsTypedBy  # (in the site, of its species: as one at a time)
    assert fromscan.bring_in_trees(p, fromscan.open_run(tmp_path / "t.gpkg")).updated == n  # (again: the same)


def test_many_trees_left_out_as_ranges():
    """Fen 261220: 6,521 trees brought in; "its trees' points couldn't be left out (QGIS refused the filter)".
    A long list is written as the ranges between the trees: the same points kept, a few terms."""
    import re

    from ridge_core import fromscan

    assert fromscan.tree_filter({2, 1}) == "TreeID NOT IN (1,2)"
    ids = set(range(1, 6522)) - {300, 301} | {7000}
    f = fromscan.tree_filter(ids)
    assert len(f) < 200 and "NOT IN" not in f

    gaps = [(int(a), int(b)) for a, b in re.findall(r"TreeID > (\d+) AND TreeID < (\d+)", f)]

    def kept(t):
        return t < 1 or t > 7000 or any(lo < t < hi for lo, hi in gaps)

    assert all(kept(t) != (t in ids) for t in range(0, 7100))


def _box(x0, y0, x1, y1, z0, z1):
    v = [
        (x0, y0, z0),
        (x1, y0, z0),
        (x1, y1, z0),
        (x0, y1, z0),
        (x0, y0, z1),
        (x1, y0, z1),
        (x1, y1, z1),
        (x0, y1, z1),
    ]
    t = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
         (3, 0, 4), (3, 4, 7)]  # fmt: skip
    return np.array(v, float), np.array(t)


def test_no_snow_lies_indoors():
    """0.105.14 (Fen 261222, a section through a house in winter: "the interior of the buildings has snow in it"): a
    house given whole, a floor, a table on it and a flat roof over both: the roof alone is open to the sky and
    holds the snow; the table and the floor none (each part was taken alone, so each had its own "roof")."""
    parts = [_box(0, 0, 30, 20, 0, 0.5), _box(10, 8, 14, 11, 0.5, 3.0), _box(-1, -1, 31, 21, 9, 9.5)]
    v = np.vstack([p[0] for p in parts])
    t = np.vstack([p[1] + 8 * k for k, p in enumerate(parts)])
    open_ = roofsnow.sky(v, t)
    tops = [k * 12 + 2 for k in range(3)]  # (each box's two top triangles: 2 and 3)
    assert not open_[tops[0]] and not open_[tops[1]] and open_[tops[2]] and open_[tops[2] + 1]
    sv, st = roofsnow.layer(v, t, 1.0, 1.0)
    assert len(st) and sv[:, 2].min() > 9.0  # (all of it on the roof)
    # the table alone, as before: it is its own top
    assert roofsnow.sky(*parts[1])[2]


def test_clumps_of_snow_on_boughs_and_thick_branches():
    """0.105.14 (Fen 261222: "the accumulation of snow on trees is now too thin ... clumping on evergreens. On
    deciduous without leaves ... a little thicker clumping especially on the thick branches"): the boughs open to the
    sky carry clumps a few hundredths of the tree's height across; a thick limb carries clumps as wide as itself, a
    twig none; the coat on the wood is more than twice as thick as it was."""
    from ridge_core import plantsnow

    assert plantsnow.COAT >= 0.012
    # two boughs (flat cards, 10 units up and 4 up, the lower under the upper), a thick limb and a twig (boxes)
    bough = [(0, 0, 10), (6, 0, 10), (6, 6, 10), (0, 6, 10), (1, 1, 4), (5, 1, 4), (5, 5, 4), (1, 5, 4)]
    tv = np.array(bough, float)
    tt = np.array([(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)])
    limb_v, limb_t = _box(10, 0, 20, 1.0, 5, 6.0)
    twig_v, twig_t = _box(10, 5, 20, 5.02, 5, 5.02)
    v = np.vstack([tv, limb_v, twig_v, [[0, 0, 0], [0, 0, 20]]])  # (the tree 20 units high)
    t = np.vstack([tt, limb_t + 8, twig_t + 16])
    roles = np.array(["leaves"] * 4 + ["wood"] * 24, dtype=object)
    open_ = plantsnow.exposure(v, t, 20.0)
    kv, kt = plantsnow.clumps(v, t, open_, roles, 20.0)
    per = 2 * plantsnow.SIDES + 2
    assert len(kt) and len(kv) % per == 0
    lump = kv.reshape(-1, per, 3)
    mid, width = lump[:, : plantsnow.SIDES].mean(axis=1), np.ptp(lump[:, : plantsnow.SIDES, 0], axis=1)
    on_bough = (mid[:, 0] < 7) & (mid[:, 2] > 9)
    on_limb = (mid[:, 0] > 9) & (mid[:, 1] < 2)
    assert (
        on_bough.any() and on_limb.any() and (on_bough | on_limb).all()
    )  # (none on the twig, none on the lower bough)
    # (0.105.15, Fen 261222: "the clumps of snow are now too big again": about 0.013 of 20 in radius, 0.5 across)
    assert 0.25 < np.median(width[on_bough]) < 0.8 and width.max() <= 2 * plantsnow.CLUMP * 20 * 1.45
    assert np.median(width[on_limb]) > 0.25
    # and the whole of it comes with the coat (what Blender draws in the snow's material)
    cv, ct, white = plantsnow.snow_cover(v, t, roles)
    assert len(ct) > len(kt) and white[:2].min() > 0.5 and white[2:4].max() < 0.6


def test_snow_lies_up_to_a_houses_wall_under_its_eaves(monkeypatch):
    """0.105.14 (Fen 261222: "up against the house, under the roof overhangs, there is zero snow on the ground ...
    realistically, it would slump and pack against the house"): a linked house's footprint is everything of it seen
    from above, its eaves too. Where it stands is its walls' outline at the ground; the rest is under its eaves,
    where the snow lies, less towards the wall."""
    from conftest import EPSG, ORIGIN

    from ridge_core import fromscan, linked, snow, structures, water
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Eaves", EPSG, *ORIGIN)
    walls = [_box(0, 0, 30, 0.5, -2, 9)[0], _box(0, 19.5, 30, 20, -2, 9)[0], _box(0, 0, 0.5, 20, -2, 9)[0],
             _box(29.5, 0, 30, 20, -2, 9)[0]]  # fmt: skip
    roof = _box(-3, -3, 33, 23, 9, 10)[0]  # (3 ft of eaves all round)
    floor = _box(0.5, 0.5, 29.5, 19.5, 1.0, 1.5)[0]
    monkeypatch.setattr(linked, "shapes", lambda project, b: [{"verts": v} for v in [*walls, roof, floor]])
    stands = linked.standing(p, object(), 0.0, 7.0)
    assert stands.symmetric_difference(shapely.box(0, 0, 30, 20)).area < 1e-6  # (the walls' outline; not the roof's)
    assert linked.standing(p, object(), -20.0, 7.0) is None  # (nothing of it is that low)
    # a house on piers (0.105.15, Fen 261222: the snow "is running across the whole terrain under the house"): its
    # walls start 3 ft up, on four piers; it stands on all its floor, not on its piers alone
    piers = [_box(x, y, x + 1, y + 1, -2, 3)[0] for x in (0, 29) for y in (0, 19)]
    up = [w + (0, 0, 5) for w in walls]  # (their feet 3 ft above the ground)
    monkeypatch.setattr(
        linked, "shapes", lambda project, b: [{"verts": v} for v in [*piers, *up, roof, floor + (0, 0, 2)]]
    )
    assert linked.standing(p, object(), 0.0, 7.0).symmetric_difference(shapely.box(0, 0, 30, 20)).area < 1e-6
    monkeypatch.setattr(structures, "buildings", lambda project: ["house"])
    monkeypatch.setattr(fromscan, "footprint", lambda project, b: shapely.box(-3, -3, 33, 23))
    monkeypatch.setattr(linked, "is_linked", lambda b: True)
    g = water.Grid(np.zeros((60, 80)), -20.0, -20.0, 1.0)
    ft = snow._ft(p)
    monkeypatch.setattr(
        linked, "standing", lambda project, b, z, below: shapely.box(0, 0, 30, 20) if z == 0 else None
    )
    roofed, eaves = snow._footprints(p, shapely.box(-20, -20, 60, 40), g)
    assert roofed.symmetric_difference(shapely.box(0, 0, 30, 20)).area < 1e-6
    assert eaves.area == shapely.box(-3, -3, 33, 23).area - roofed.area
    assert snow.UNDER_EAVES > 0.3 and snow.EAVES_SLUMP_FT * ft > 0
    # a house that is not linked: its footprint is its walls' already; nothing is under eaves
    monkeypatch.setattr(linked, "is_linked", lambda b: False)
    roofed, eaves = snow._footprints(p, shapely.box(-20, -20, 60, 40), g)
    assert roofed.symmetric_difference(shapely.box(-3, -3, 33, 23)).area < 1e-6 and eaves is None


def test_a_low_roof_beside_a_high_one_has_its_own_snow():
    """0.105.15 (Fen 261222, a picture: "the snow is doing some strange things here, the texture is merged up the
    whole side"): a house given whole, a deck 1 ft up against a roof 12 ft up: each has its own snow; none of it
    stands up the wall between them (laid as one, sheets of snow joined the two)."""
    high, low = _box(0, 0, 20, 20, 11.5, 12.0), _box(20, 0, 30, 20, 0.5, 1.0)
    v = np.vstack([high[0], low[0]])
    t = np.vstack([high[1], low[1] + 8])
    sv, st = roofsnow.layer(v, t, 1.0, 1.0)
    assert len(st)
    z = sv[st][:, :, 2]
    assert (np.ptp(z, axis=1) < 1.5).all()  # (no triangle from the deck up to the roof)
    assert (z.max(axis=1) > 12.5).any() and (z.max(axis=1) < 2.5).any()  # (snow on both)


def _gable_house(roof_thick=0.5, wall=1.0):
    """A gable house 20 x 30 ft: its ridge along y at x = 10, eaves at 10 ft, ridge at 18; the roof (two slabs)
    overhangs 2 ft all round; the gable walls rise under it to its underside, their tops sloping with it.
    (points, triangles, the roof's top at x)."""

    def box(x0, x1, y0, y1, bot, top):
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        v = [(x, y, bot(x)) for x, y in c] + [(x, y, top(x)) for x, y in c]
        t = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7),
             (2, 7, 6), (3, 0, 4), (3, 4, 7)]  # fmt: skip
        return np.array(v, float), np.array(t)

    def under(x):
        return 10 + 0.8 * (10 - abs(x - 10))

    def top(x):
        return under(x) + roof_thick

    parts = [box(xa, xb, -2, 32, under, top) for xa, xb in ((-2, 10), (10, 22))]
    for ya in (0.0, 30.0 - wall):
        parts += [box(xa, xb, ya, ya + wall, lambda x: 0.0, under) for xa, xb in ((0, 10), (10, 20))]
    for xa in (0.0, 20.0 - wall):
        parts.append(box(xa, xa + wall, 0, 30, lambda x: 0.0, lambda x, xa=xa: under(xa + wall / 2)))
    vs, ts, n = [], [], 0
    for v, t in parts:
        vs.append(v)
        ts.append(t + n)
        n += len(v)
    return np.vstack(vs), np.vstack(ts), top


def test_no_snow_on_a_walls_top_under_a_thin_roof():
    """0.105.18 (Fen 261222, Site D, a picture: "One glitch on the facade": a sloping band of snow on a gable wall
    under the roof's overhang): a wall's top under a roof thinner than a foot counted as open to the sky, and held a
    band of snow of its own. Reproduced on a made-up gable house with a 6 in and a 3 in roof (616 and 492 of the
    snow's points lay under the roof); none now, whatever the roof's thickness; the roof's own snow as it was."""
    from ridge_core import roofsnow

    counts = set()
    for thick in (0.25, 0.5, 1.5):
        w, t, top = _gable_house(thick)
        sv, st = roofsnow.layer(w, t, 1.0, 1.0)
        assert len(st) and not (sv[:, 2] < np.array([top(x) for x in sv[:, 0]]) - 0.05).any(), thick
        counts.add(len(sv))
        open_ = roofsnow.sky(w, t)
        mids = w[t][open_].mean(axis=1)
        assert (mids[:, 2] >= np.array([top(x) for x in mids[:, 0]]) - 0.3).all()  # (open: the roof's own faces)
    assert len(counts) == 1  # (the same snow on the same roof, thick or thin)
