"""0.88.0: Baseline contours (Fen 261217: "if we export to DXF we'll be trying to match new contours directly back to
the survey contours that came from the engineer"; "establish like base or existing contours as a baseline ... or
point to a specific input layer like a survey"). `ridge_core.baseline`."""

import numpy as np
import pytest
import shapely
from test_cadexport import s  # noqa: F401 (the fixture)
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import baseline, newcontours, states, tin


def _survey(p, n=5):
    """A survey brought in as contour lines: a TIN operation whose break lines are each at one height."""
    op = tin.add_operation(p, "Survey contours", sid=states.BASE)
    for k in range(n):
        y = 20.0 + 10.0 * k
        tin.add_break(p, op, [[0.0, y, 5.0 + k], [60.0, y + 1.0, 5.0 + k], [120.0, y, 5.0 + k]])
    tin.add_break(p, op, [[0.0, 90.0, 9.0], [120.0, 90.0, 10.5]])  # (a break line that is no contour)
    return op


def test_a_survey_of_contour_lines_is_offered_as_the_baseline_and_kept(proj):  # noqa: F811
    p = proj
    # (0.92.0: the DEM's own contours offered too, where there is a DEM)
    plain = [k for k, _l in baseline.choices(p)]
    assert plain in ([""], ["", baseline.DEM]) and baseline.read(p) is None
    op = _survey(p)
    other = tin.add_operation(p, "Grading", sid=states.BASE)  # (spots and sloping breaks: no survey of contours)
    tin.add_break(p, other, [[0.0, 0.0, 1.0], [10.0, 0.0, 2.0]])
    keys = [k for k, _label in baseline.choices(p)]
    assert keys == [*plain, baseline.TIN + op.GlobalId]
    with pytest.raises(ValueError):
        baseline.choose(p, baseline.TIN + other.GlobalId)
    baseline.choose(p, baseline.TIN + op.GlobalId)
    assert baseline.get(p) == baseline.TIN + op.GlobalId
    base = baseline.read(p)
    assert sorted(base.lines) == [5.0, 6.0, 7.0, 8.0, 9.0]  # (the sloping break line is no contour)
    assert base.cover is not None and base.cover.contains(shapely.Point(60.0, 40.0))
    assert not base.cover.contains(shapely.Point(60.0, 200.0))
    baseline.choose(p, "")
    assert baseline.read(p) is None


def test_inside_the_survey_the_existing_contours_are_its_own_lines():
    line = shapely.LineString([(-100.0, 2.0), (100.0, 2.0)])
    base = baseline.Baseline("tin:x", "Survey", {10.0: [line]}, shapely.box(-50, -50, 50, 50))
    mesh = np.array([[[-80.0, 2.4], [-60.0, 2.4]], [[-20.0, 2.4], [20.0, 2.4]]])  # (the second inside the cover)
    segs, levels = baseline.existing(base, mesh, np.array([10.0, 10.0]))
    got = {tuple(map(tuple, np.round(seg, 3))) for seg in segs}
    assert ((-80.0, 2.4), (-60.0, 2.4)) in got and ((-20.0, 2.4), (20.0, 2.4)) not in got
    assert ((-100.0, 2.0), (100.0, 2.0)) in got


def test_a_new_contour_is_cut_to_the_grading_and_ends_on_the_surveys_line():
    """The ground the design left alone is not ON the survey's line (its mesh is 0.3 off it here), so against the
    survey's own lines a new contour would run on over it. It is cut to where the ground changed, and each end is
    brought onto the survey's line of its level: it meets the engineer's line whatever the mesh."""
    line = shapely.LineString([(-100.0, 2.0), (100.0, 2.0)])
    base = baseline.Baseline("tin:x", "Survey", {10.0: [line]}, shapely.box(-90, -50, 90, 50))
    to = np.array([[-20.0, 2.3], [10.0, 2.3], [15.0, -5.0], [35.0, -5.0], [40.0, 2.3], [70.0, 2.3]])
    to_segs = np.stack([np.column_stack([to[:-1], np.full(5, 10.0)]), np.column_stack([to[1:], np.full(5, 10.0)])], 1)
    region = shapely.box(10.0, -10.0, 40.0, 10.0)
    old_s, old_l = base.segments()
    segs, levels = newcontours.finish(to_segs, np.full(5, 10.0), region, old_s, old_l, 0.0, 1.0, base)
    [piece] = newcontours.joined(segs)
    xy = np.asarray(piece.coords)[:, :2]
    assert (
        shapely.distance(line, shapely.Point(xy[0])) < 1e-9 and shapely.distance(line, shapely.Point(xy[-1])) < 1e-9
    )
    assert xy[:, 0].min() >= 10.0 - 1e-6 and xy[:, 0].max() <= 40.0 + 1e-6  # (nothing of it over untouched ground)
    assert any(np.allclose(q, [15.0, -5.0]) for q in xy) and any(np.allclose(q, [35.0, -5.0]) for q in xy)
    # an end further from the survey's line than the tie's reach is left where it is
    far = baseline.tie(base, np.array([[0.0, 30.0], [5.0, 31.0]]), 10.0, 15.0)
    assert len(far) == 2
    near = baseline.tie(base, np.array([[0.0, 3.0], [5.0, 12.0]]), 10.0, 15.0)
    assert np.allclose(near[0], [0.0, 2.0]) and np.allclose(near[-1], [5.0, 2.0]) and len(near) == 4


def test_the_dxfs_existing_contours_inside_the_survey_are_its_own_lines(s):  # noqa: F811
    """The DXF goes back to the engineer: its existing contours inside the survey are the survey's lines as drawn,
    point for point, not cut again from Ridge's mesh; and the export's notes say so."""
    from test_cadexport import _site
    from test_grading import z_at

    from ridge_core import cadexport

    _site(s)
    p = s.project
    oh = p.origin[2]
    z0 = round(float(z_at(p, [[60.0, 60.0]])[0]) + oh)  # (a true elevation that is a whole number)
    op = tin.add_operation(p, "Survey contours", sid=states.BASE)
    drawn = []
    for k in range(4):
        y = 40.0 + 12.0 * k
        pts = [[20.0, y, z0 + k - oh], [70.0, y + 1.5, z0 + k - oh], [120.0, y, z0 + k - oh]]
        tin.add_break(p, op, pts)
        drawn.append(np.round(p.map_points(np.array(pts)[:, :2]), 3))  # (the DXF is in map coordinates)
    baseline.choose(p, baseline.TIN + op.GlobalId)
    path = s.dxf.cad_export_default()
    result = s.dxf.cad_export(path)
    assert any("its own lines" in n for n in result.notes)
    ents = [e for e in cadexport.read_dxf(path)["entities"] if e["type"] == "POLYLINE" and "TOPO" in e["layer"]]
    got = [np.round(np.array(e["points"])[:, :2], 3) for e in ents]
    for line in drawn:
        assert any(len(g) == len(line) and np.allclose(g, line, atol=2e-3) for g in got)


def test_coarser_ground_meets_every_point_of_a_graded_tiles_edge():
    """Fen 261217 (0.86, Meshed once, quality): "there is a triangle out to the side that missing from the terrain
    ... you can tell its missing because of the shadow", on the line where the graded tiles meet the ground beside
    them. The coarser ground's edge along that line was given a point every typical triangle of the finer side;
    Meshed once makes those triangles large while the tiles' outline keeps all its points, so the coarse edge
    stepped over some of them and a slit opened. It takes every point the finer edge has."""
    from ridge_core.background import MeshHeights, around

    # a graded tile 40 square: big triangles (a fan from its middle), its edge with points at uneven steps and
    # heights that go up and down along it
    xs = np.array([0.0, 3.0, 4.0, 11.0, 12.5, 26.0, 40.0])
    ring = [(x, 0.0) for x in xs] + [(40.0, y) for y in xs[1:]] + [(x, 40.0) for x in xs[::-1][1:]] \
        + [(0.0, y) for y in xs[::-1][1:-1]]  # fmt: skip
    ring = np.array(ring)
    z = 10.0 + 0.8 * np.sin(np.arange(len(ring)) * 1.7)
    fine_v = np.vstack([np.column_stack([ring, z]), [[20.0, 20.0, 10.0]]])
    c = len(ring)
    fine_t = np.array([[i, (i + 1) % c, c] for i in range(c)])
    # the coarser ground round it: two big triangles, flat at 9
    coarse_v = np.array([[-100.0, -100.0, 9.0], [140.0, -100.0, 9.0], [140.0, 140.0, 9.0], [-100.0, 140.0, 9.0]])
    coarse_t = np.array([[0, 1, 2], [0, 2, 3]])
    tile = shapely.box(0, 0, 40, 40)
    heights = MeshHeights(fine_v, fine_t, tile.boundary, 1.0)
    v, t = around(coarse_v, coarse_t, tile, 0.5, heights)
    on = shapely.distance(shapely.points(v[:, :2]), tile.boundary) < 1e-6
    top = {}
    for x, y, zz in v[on]:
        key = (round(x, 3), round(y, 3))
        top[key] = max(zz, top.get(key, -np.inf))  # (the skirt's point hangs under each)
    for (x, y), zz in zip(ring, z):
        assert (round(x, 3), round(y, 3)) in top, (x, y)  # every point of the tile's edge is one of the coarse edge's
        assert abs(top[(round(x, 3), round(y, 3))] - zz) < 1e-6  # at its height: no slit


def test_the_grounds_underside_never_shows_through_steep_ground():
    """Fen 261217: "those other grey areas showing through ... it looks like the bottom cap terrain comes through
    the terrain in places ... it happens where the terrain is steep". The underside is a wide grid of points, each
    under the ground; it was held under the ground between them at four places a triangle (its middle and its
    sides' middles), and a steep bank or a narrow gully between those came up through it."""
    from test_ground_solid import site as _site_fixture  # noqa: F401

    from ridge_core import ground_solid, soils
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT

    p = RidgeProject.create("Steep", 6590, 0.0, 0.0, 0.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    soils.set_blend_width(p, 0.0)
    loam = soils.Column("Loam", [soils.Horizon("A", 0.0, 1.0, "loam"), soils.Horizon("C", 1.0, 4.0, "sandy loam")])
    soils.add_unit(p, "Loam", shapely.box(-300, -300, 300, 300), loam, "1", "L", "test")

    def ground(xy):  # a slope with gullies 14 ft deep and a few feet wide, askew to the underside's grid
        xy = np.asarray(xy, float)
        u = 0.83 * xy[:, 0] + 0.56 * xy[:, 1]
        return 100.0 + 0.15 * xy[:, 0] - 14.0 * np.exp(-(((((u + 7.0) % 37.0) - 18.5) / 2.5) ** 2))

    region = shapely.box(-90, -90, 90, 90)
    s = ground_solid.build(p, region, ground, ground, soils.ground(p), cap_points=150)
    assert ground_solid.edges_open(s) == 0 and ground_solid.upright_gaps(s) == 0
    under = np.array([s.verts[list(f)] for f, n in zip(s.faces, s.names) if n == "Underside"])
    w = np.random.default_rng(3).dirichlet([1, 1, 1], 300)
    pts = np.einsum("kj,tjc->tkc", w, under).reshape(-1, 3)
    above = pts[:, 2] - ground(pts[:, :2])
    assert (above < 0).all(), (
        f"the underside is above the ground at {int((above >= 0).sum())} places, by {above.max():.2f}"
    )
