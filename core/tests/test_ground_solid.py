"""The ground as a solid (0.33, Fen 261206): "it should never show as planes, always as thickness that is cut
through ... They should never be open to any side". Walls on every edge of what is shown, the soil there horizon by
horizon, an underside that meets them; plain earth with Soils off. On a made-up site of two soils, a cut and a fill
(Fen's Site B: planes standing under the terrain, gaps in the soil block)."""

import numpy as np
import pytest
import shapely

from ridge_core import ground_solid, soils


class _Two:
    """Two soils side by side (x < 0 and x > 0) without a project's IFC: the parts of soils.Ground the solid
    reads, so the test needs nothing else."""


@pytest.fixture
def site():
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Solid", 6590, 0.0, 0.0, 0.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    soils.set_blend_width(p, 0.0)
    loam = soils.Column("Paxton fine sandy loam",
                        [soils.Horizon("Ap", 0.0, 0.75, "fine sandy loam"), soils.Horizon("Bw", 0.75, 2.5, "sandy loam"),
                         soils.Horizon("Cd", 2.5, 5.5, "gravelly sandy loam")], water=2.0)  # fmt: skip
    sand = soils.Column("Hinckley loamy sand", [soils.Horizon("A", 0.0, 0.5, "loamy sand"),
                                               soils.Horizon("C", 0.5, 5.0, "gravelly sand")])  # fmt: skip
    soils.add_unit(p, "Paxton", shapely.box(-200, -150, 0, 150), loam, "101", "PaB", "test")
    soils.add_unit(p, "Hinckley", shapely.box(0, -150, 200, 150), sand, "102", "HkC", "test")
    return p


def surveyed(xy):
    return 100.0 + 0.02 * xy[:, 0] + 0.01 * xy[:, 1]


def shown(xy):
    """Graded: a 3 ft cut round (-50, 0) and a 2 ft fill round (60, 20)."""
    z = surveyed(xy)
    z = z - 3.0 * np.clip(1 - np.hypot(xy[:, 0] + 50, xy[:, 1]) / 30, 0, 1)
    return z + 2.0 * np.clip(1 - np.hypot(xy[:, 0] - 60, xy[:, 1] - 20) / 25, 0, 1)


def test_the_ground_is_closed_on_every_side_and_shows_its_soils(site):
    region = shapely.box(-120, -80, 70, 80)  # (its east edge through the fill)
    s = ground_solid.build(site, region, surveyed, shown, soils.ground(site), cap_points=4000)
    assert not s.empty
    assert ground_solid.edges_open(s) == 0  # (walls and underside meet: nothing open)
    assert ground_solid.upright_gaps(s) == 0  # (no slit where one soil's wall meets the next's)
    names = set(s.names)
    assert {"Ap fine sandy loam", "A loamy sand", "Underside"} <= names or {"Ap", "A", "Underside"} <= names
    assert "Fill" in names  # (the raised ground's band, where the edge passes through the fill)
    assert s.water  # (the water table along the walls under the loam)
    # nothing stands inside: every wall point lies on the region's edge
    walls = np.array([s.verts[i] for f, n in zip(s.faces, s.names) for i in f if n != "Underside"])
    d = shapely.distance(region.exterior, shapely.points(walls[:, :2]))
    assert d.max() < 1e-6
    # the walls face out
    for f, n in zip(s.faces, s.names):
        if n == "Underside" or len(f) != 4:
            continue
        q = s.verts[list(f)]
        nrm = np.cross(q[1] - q[0], q[3] - q[0])
        mid = q.mean(axis=0)
        if np.linalg.norm(nrm[:2]) > 1e-9:
            out = mid[:2] + 0.5 * nrm[:2] / np.linalg.norm(nrm[:2])
            assert not region.contains(shapely.Point(out))
            break


def test_no_band_stands_above_the_ground_where_grading_cuts_partway_through_it(site):
    """Fen 261206 (Site B, screenshots 1-3): planes standing out of the ground. Where the cut took a horizon
    partly away, its wall panel was pinned at the horizon's own depth, above the cut ground."""
    xy = np.column_stack([np.linspace(-90, -10, 81), np.zeros(81)])  # (through the 3 ft cut round (-50, 0))
    cake = soils.skirt(site, soils.ground(site), xy, surveyed(xy), shown(xy))
    zn = shown(xy)
    at = {round(x, 6): k for k, x in enumerate(xy[:, 0])}
    for quad, _rgb, _name in cake["quads"]:
        for q in quad:
            assert q[2] <= zn[at[round(q[0], 6)]] + 1e-6


def test_a_section_is_the_same_solid_with_its_edge_moved(site):
    """A bent section's kept area (an L) cut out of the ground: closed on every side, the cut through the cut."""
    region = shapely.box(-120, -80, 120, 80).intersection(
        shapely.union_all([shapely.box(-100, -10, 0, 0), shapely.box(-10, -10, 0, 60)]))  # fmt: skip
    s = ground_solid.build(site, region, surveyed, shown, soils.ground(site), cap_points=2000)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    # where the cut is 3 ft deep, the loam's Ap (0.75 ft) is gone from the wall: Bw is at the top there
    assert any(n.startswith("Bw") for n in s.names)


def test_with_soils_off_the_ground_is_still_closed_in_plain_earth(site):
    region = shapely.Polygon([(-50, -50), (50, -50), (50, 50), (0, 10), (-50, 50)])  # (a notch: not convex)
    s = ground_solid.build(site, region, surveyed, shown, None, earth=3.0, cap_points=1000)
    assert ground_solid.edges_open(s) == 0
    assert set(s.names) == {"Earth", "Underside"} and not s.water
    walls = np.array([s.verts[list(f)] for f, n in zip(s.faces, s.names) if n == "Earth"])
    tops = walls[:, 0, 2]
    feet = walls[:, 3, 2]
    assert (tops - feet >= 3.0 - 1e-6).all() and (tops - feet < 6.0).all()  # (3 ft of earth, or down to the cap)


def test_nothing_to_show_is_nothing_drawn(site):
    assert ground_solid.build(site, None, surveyed, shown, None).empty
    assert ground_solid.build(site, shapely.Polygon(), surveyed, shown, None).empty


def test_the_cut_ground_takes_the_colour_of_the_horizon_it_lies_in(site):
    """Color cuts by soil horizon (Fen 261206: "texture mapping the terrain within those cut areas such that the
    areas between those lines match the color of that horizon"): at each point the bands' bottoms and colors."""
    g = soils.ground(site)
    xy = np.array([[-50.0, 0.0], [50.0, 0.0], [5000.0, 0.0]])
    bottoms, rgb = soils.layers_at(site, g, xy)
    assert bottoms.shape[0] == 3 and rgb.shape[:2] == bottoms.shape
    loam = bottoms[0]
    assert loam[0] == pytest.approx(0.75) and loam[1] == pytest.approx(2.5) and np.isinf(loam[2])
    sand = bottoms[1]
    assert sand[0] == pytest.approx(0.5) and np.isinf(sand[1])
    assert np.isinf(bottoms[2]).all()  # (no soil known there: plain earth all the way down)

    def colour_at(i, dug):
        return rgb[i, int(np.argmax(dug < bottoms[i]))]

    assert np.allclose(colour_at(0, 1.0), rgb[0, 1]) and np.allclose(colour_at(0, 9.0), rgb[0, 2])


def _rugged(xy):
    """Fen's Site B (261207): ground that rises and falls every few feet, over a soil only inches deep."""
    return 100.0 + 0.6 * np.sin(xy[:, 0] / 2.3) * np.cos(xy[:, 1] / 1.7) + 0.02 * xy[:, 0]


def test_the_underside_follows_what_is_known_and_never_comes_up_through_the_ground(site):
    """Fen 261207: "weird lumps in the mesh" (0.33): the underside followed the soil's bottom at its own points, a
    hair under the ground where the soil was thin (a gravel pit), and its triangles, straight between their points,
    came up through the terrain between them. Then (after 0.33.2's flat base): "The only things we have modelled
    would be what we have data for, so the bottom would just be a cap". The underside is as deep as the soil goes,
    and under the ground everywhere, between its points too."""
    pit = soils.Column("Pits, gravel", [soils.Horizon("H1", 0.0, 0.2, "very gravelly sand")])
    soils.add_unit(site, "Pit", shapely.box(-60, -60, 60, 60), pit, "103", "Pg", "test")
    region = shapely.box(-50, -50, 50, 50)
    s = ground_solid.build(site, region, _rugged, _rugged, soils.ground(site), cap_points=500)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    under = np.array([s.verts[list(f)] for f, n in zip(s.faces, s.names) if n == "Underside"])
    assert len(under)
    # every underside triangle, at many points inside it, under the ground
    w = np.random.default_rng(1).dirichlet([1, 1, 1], 40)
    pts = np.einsum("kj,tjc->tkc", w, under).reshape(-1, 3)
    assert (pts[:, 2] < _rugged(pts[:, :2])).all()
    # and a cap, not a base: it follows the ground (no deeper than the ground's own rise and fall and the soil)
    assert (_rugged(pts[:, :2]) - pts[:, 2]).max() < 5.5 + 2.5  # (the deepest soil here, 5.5 ft, and a little)
    assert "H1 very gravelly sand" in s.names


def test_the_cap_is_never_seen_from_the_side_below_a_wall(site):
    """Fen 261207 (screenshot 1): "underneath the soil there is a surface there now, but its very blocky and stepped
    ... I see it from the side ... where it meets the edge it doesnt show from the sides". The underside near the
    edge dropped below the walls' feet. Each wall now reaches down to the underside next to it."""
    region = shapely.box(-50, -50, 50, 50)
    s = ground_solid.build(site, region, _rugged, _rugged, soils.ground(site), cap_points=800)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    under = {tuple(np.round(s.verts[i], 6)) for f, n in zip(s.faces, s.names) if n == "Underside" for i in f}
    under = np.array(sorted(under))
    walls = np.array([s.verts[i] for f, n in zip(s.faces, s.names) if n != "Underside" for i in f])
    edge = shapely.distance(region.boundary, shapely.points(under[:, :2]))
    step = float(np.sqrt(100 * 100 / 800))
    near = under[edge < step]
    for x, y, z in near:  # every underside point by the edge is no lower than the wall feet beside it
        d = np.hypot(walls[:, 0] - x, walls[:, 1] - y)
        assert z >= walls[d < 2.5 * step, 2].min() - 1e-6


def test_with_soils_off_the_underside_is_the_ground_moved_down_no_steps(site):
    """0.35 (Fen 261207: "I turned soils off and got this jagged bottom ... which still looks like block"): plain
    earth hung from the lowest ground of the squares round each point: a stair on any slope. Now it is the earth's
    depth under the ground itself, and the walls' feet run along it without steps."""

    def slope(xy):
        xy = np.atleast_2d(np.asarray(xy, float))
        return 0.3 * xy[:, 0] + 0.1 * xy[:, 1]

    region = shapely.box(-60, -40, 60, 40)
    s = ground_solid.build(site, region, slope, slope, None, earth=3.0, cap_points=1500)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    under = np.array(sorted({tuple(np.round(s.verts[i], 6)) for f, n in zip(s.faces, s.names) if n == "Underside"
                             for i in f}))  # fmt: skip
    inside = shapely.distance(region.boundary, shapely.points(under[:, :2])) > 6.0
    assert inside.sum() > 10  # (0.69.0: a grid CAP_GRID_FT apart, not points everywhere)
    assert np.allclose(under[inside, 2], slope(under[inside, :2]) - 3.0, atol=1e-6)  # (the ground, 3 ft down)
    # along a wall's foot: no step from one point to the next (a foot apart) beyond what the slope itself makes
    feet = {}
    for f, n in zip(s.faces, s.names):
        if n != "Underside":
            for i in f:
                k = tuple(np.round(s.verts[i, :2], 6))
                feet[k] = min(feet.get(k, np.inf), s.verts[i, 2])
    south = sorted((k[0], z) for k, z in feet.items() if abs(k[1] + 40) < 1e-6)
    xs, zs = np.array([x for x, _z in south]), np.array([z for _x, z in south])
    # (0.50: the wall has only the points it needs: on this even slope one every WALL_MOST_FT, not one a foot)
    assert 10 <= len(zs) < 40
    # no stair: each foot is the earth's depth under the ground there, or a little more where the rule that keeps
    # the underside under the ground asks it (a long panel on a 30% slope), never above, never a riser's worth off
    off = zs - (slope(np.column_stack([xs, np.full(len(xs), -40.0)])) - 3.0)
    assert off.max() < 1e-6 and off.min() > -(0.4 * ground_solid.WALL_MOST_FT + 0.5)


def test_the_underside_is_as_coarse_as_the_ground_allows(site):
    """0.50 (Fen 261211, on Site A: 255,000 of the ground's 384,000 faces were its underside): "It's just a cap
    to make the thing feel solid ... way less detail, orders of magnitude less. It should just fit tightly to the
    bottom of the soil sides and generally move across the bottom in a way that's not at risk of intersecting the
    top half". Level ground: little more than the walls' own points. Broken ground: finer where it must be, and still
    under the ground everywhere."""

    def level(xy):
        return 100.0 + 0.0 * np.atleast_2d(np.asarray(xy, float))[:, 0]

    def under_of(s):
        return np.array([s.verts[list(f)] for f, n in zip(s.faces, s.names) if n == "Underside"])

    region = shapely.box(-150, -100, 150, 100)  # 1,000 ft of wall, a point a foot: 60,000 sq ft
    s = ground_solid.build(site, region, level, level, None, earth=3.0)
    flat = under_of(s)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    assert 100 < len(flat) < 1500  # (a triangle for each wall panel, and a few hundred across the middle)
    assert np.allclose(flat[:, :, 2], 97.0, atol=0.03)  # tight to the walls' feet, the earth's depth down, everywhere
    walls = [f for f, n in zip(s.faces, s.names) if n != "Underside"]
    assert len(walls) < 150  # (1,000 ft of wall over level ground: a panel every WALL_MOST_FT, not every foot)
    # broken ground under 3 ft of earth: the walls keep the points its rise and fall asks for (a triangle each),
    # and across the middle the same few do: they stay under it
    s = ground_solid.build(site, region, _rugged, _rugged, None, earth=3.0)
    broken = len(under_of(s))
    assert len(flat) < broken < 2600
    w = np.random.default_rng(2).dirichlet([1, 1, 1], 30)
    pts = np.einsum("kj,tjc->tkc", w, under_of(s)).reshape(-1, 3)
    assert (pts[:, 2] < _rugged(pts[:, :2])).all()

    # a steep bank (60%): 0.69.0 (Fen 261215: "vastly simpler and lighter ... a simple offset and simplified mesh"):
    # as coarse as on level ground, the earth's depth under it, and still under the ground everywhere
    def bank(xy):
        return 100.0 + 0.6 * np.atleast_2d(np.asarray(xy, float))[:, 0]

    s = ground_solid.build(site, region, bank, bank, None, earth=3.0)
    steep = under_of(s)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    assert len(steep) < 2 * len(flat)
    middle = steep[shapely.contains_xy(region.buffer(-20), steep[:, :, 0].mean(axis=1), steep[:, :, 1].mean(axis=1))]
    assert np.allclose(middle[:, :, 2], bank(middle.reshape(-1, 3)[:, :2]).reshape(-1, 3) - 3.0, atol=0.05)
    pts = np.einsum("kj,tjc->tkc", w, steep).reshape(-1, 3)
    assert (pts[:, 2] < bank(pts[:, :2])).all()
    far = shapely.distance(region.boundary, shapely.points(pts[:, :2]))
    hang = bank(pts[:, :2]) - pts[:, 2] - 3.0  # how far under the earth's depth
    assert (hang < ground_solid.CAP_SAG_FT + ground_solid.CAP_SAG_RISE * far + 6.0).all()  # (a cap, not a base)
    # the walls stay near the soil: their feet under the earth's depth by no more than the bank falls in one
    # panel's length (the rule that keeps the underside under the ground), not by what the middle hangs
    feet = {}
    for f, n in zip(s.faces, s.names):
        if n != "Underside":
            for i in f:
                k = tuple(np.round(s.verts[i, :2], 6))
                feet[k] = min(feet.get(k, np.inf), s.verts[i, 2])
    xy = np.array(list(feet))
    deep = bank(xy) - np.array(list(feet.values()))
    assert (
        deep.min() > 3.0 - 1e-6 and deep.max() < 3.0 + 0.6 * 2.5 * ground_solid.RIM_FT + 1.0 and np.median(deep) < 5.5
    )
    # thin earth over broken ground: nothing finer (it hangs inches, not feet), and still under the ground
    s = ground_solid.build(site, region, _rugged, _rugged, None, earth=0.5)
    pts = np.einsum("kj,tjc->tkc", w, under_of(s)).reshape(-1, 3)
    assert len(under_of(s)) <= broken + 50 and (pts[:, 2] < _rugged(pts[:, :2])).all()


def _rolling(xy):
    """Graded in waves: cut and fill by turns every 22 ft, so an edge crosses from one to the other again and again."""
    return surveyed(xy) + 1.5 * np.sin(xy[:, 0] / 7.0) * np.cos(xy[:, 1] / 9.0)


_ODD = {
    "a sliver": shapely.box(-150, -2, 150, 2),
    "an L": shapely.union(shapely.box(-100, -60, -60, 60), shapely.box(-100, -60, 80, -30)),
    "one with a hole": shapely.box(-120, -80, 120, 80).difference(shapely.box(-30, -30, 30, 30)),
    "two pieces": shapely.union(shapely.box(-150, -40, -70, 40), shapely.box(70, -40, 150, 40)),
    "a tiny one": shapely.box(-8, -8, 7, 7),
}


@pytest.mark.parametrize("shape", sorted(_ODD))
def test_the_ground_is_closed_where_an_edge_crosses_from_cut_to_fill(site, shape):
    """0.52 (Fen 261212: "make sure that whole soils, soil thickness, work area, section feature is bullet proof").
    On Site A, with Soils on, the ground cut by a work area or an exact section was open in 12 of 15 cases:
    3 to 71 open edges, slits between wall steps, points up to 0.15 ft above the terrain. Wherever one step of the
    edge had a cut at one end and fill at the other, the Fill band was drawn from the SURVEYED ground at the cut end,
    above the graded ground, and shared no edge with the band under it. Work areas of every odd shape, over ground
    graded in waves, with the soil and with plain earth."""
    region = _ODD[shape]
    for g in (soils.ground(site), None):
        s = ground_solid.build(site, region, surveyed, _rolling, g, cap_points=600)
        assert not s.empty
        rep = []
        assert ground_solid.edges_open(s, report=rep) == 0, rep[:3]
        assert ground_solid.upright_gaps(s, report=rep) == 0, rep[:3]
        walls = np.array([s.verts[i] for f, n in zip(s.faces, s.names, strict=True) for i in f if n != "Underside"])
        over = walls[:, 2] - _rolling(walls[:, :2])
        assert over.max() < 1e-6, f"{shape}: a wall point {over.max():.3f} ft above the ground"
        cap = np.array([s.verts[i] for f, n in zip(s.faces, s.names, strict=True) for i in f if n == "Underside"])
        assert (cap[:, 2] - _rolling(cap[:, :2])).max() < 0.0  # (the underside under the ground everywhere)


def test_fill_over_a_step_that_starts_in_a_cut_begins_at_the_ground(site):
    """The cause of the above, in soils.skirt itself: one step, cut at its first point, filled at its second. The
    Fill band is a wedge from the graded ground at the cut end (no thickness there), and its lower edge is the upper
    edge of the first band under it."""
    xy = np.array([[-50.0, 0.0], [-44.0, 0.0]])
    zg = np.array([100.0, 100.0])
    zn = np.array([99.5, 100.4])  # (half a foot cut, then 0.4 ft of fill)
    cake = soils.skirt(site, soils.ground(site), xy, zg, zn)
    fill = next(q for q, _rgb, name in cake["quads"] if name == "Fill")
    assert np.allclose(fill[:, 2], [99.5, 100.4, 100.0, 99.5])  # top: the graded ground; bottom: the lower of the two
    first = max((q for q, _rgb, name in cake["quads"] if name != "Fill"), key=lambda q: q[0, 2] + q[1, 2])
    assert np.allclose(first[[0, 1], 2], fill[[3, 2], 2])  # (they share that edge)


def test_where_the_survey_has_a_gap_the_walls_carry_the_nearest_soil(site):
    """0.69.0 (Fen 261215: "If for some reason the soils rim is missing data, it should extrapolate a rim between the
    two neighboring datasets rather than nothing"): the ground's solid reaching past the soil units (here 40 ft
    north of them) shows the nearest unit's soil on its walls there, not plain earth; the underside is a light grid;
    the solid stays closed. Elsewhere (the cut's colors) a place no unit covers is still said to have no soil."""
    region = shapely.box(-60, 100, 60, 190)  # (the units end at y = 150)
    s = ground_solid.build(site, region, surveyed, surveyed, soils.ground(site))
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    north = [n for f, n in zip(s.faces, s.names) if n != "Underside" and min(s.verts[i][1] for i in f) > 170.0]
    assert {"Ap fine sandy loam", "A loamy sand"} & set(north)  # (the soils carried north to the wall at y = 190)
    assert sum(1 for n in s.names if n == "Underside") < 400
    assert soils.ground(site).at([(0.0, 180.0)])[0] == -1
