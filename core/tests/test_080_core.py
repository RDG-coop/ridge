"""0.80.0 (Fen 261216): design surfaces taken out, Tiles the only way; what was worth keeping kept: only the points a
flat-faced paving."""

import numpy as np
import pytest
import shapely

from ridge_core import grading, states, terrain
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler


def test_flat_ground_and_paving_are_few_large_faces(synthetic_dem):
    """0.78.0 (Fen 261216: "why a totally flat area plane like the pickleball court has so many triangles ... n-gons,
    where the latter are much more simple planes where they are flat"): the ground has points only where the design
    changes (design surfaces 0.78: 35; taken out in 0.80.0 with the ways tried to keep it in the tiles, which moved the
    ground round a retaining wall, so as 0.79: 136); its top one
    flat face (n-gon), written to the IFC as an IfcPolygonalFaceSet, and still a closed solid."""
    from test_grading import EPSG, ORIGIN, TILE

    from ridge_core import facets, hardscape
    from ridge_core.project import RidgeProject

    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Faces", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    g0 = GradeSampler(p)
    z0 = float(g0.sample(np.array([[0.0, 0.0]]))[0])
    level = float(np.floor(z0 + p.origin[2])) - p.origin[2]
    court = grading.add_area(p, shapely.box(14, -20, 54, 20), level + 0.3, name="Court")
    hs = hardscape.add(p, hardscape.AREA, "Court paving", follows=grading.tag_of(court))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    # the ground over the court: its corners, the links its slope needs and the tile seams crossing it (35), not a
    # fan from every foot of its edge and every cell of the seams (0.77: 105)
    inside = shapely.box(15, -19, 53, 19)
    view = terrain.terrain_view(p, states.BASE)
    pts, tris = terrain.merged_view(view)
    c = pts[tris][:, :, :2].mean(axis=1)
    assert int(shapely.contains_xy(inside, c[:, 0], c[:, 1]).sum()) <= 150  # (as 0.79: 136)
    top = hardscape.solids(p, hs, states.BASE, grade)[0]
    assert top.faces is not None

    def facing(f):  # (Newell's normal: its outline's own area vector)
        q = top.verts[f.outer]
        return np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0)

    up = [f for f in top.faces if facing(f)[2] > 0.5 * np.linalg.norm(facing(f))]
    assert len(up) == 1  # (its top one face)
    assert len(top.faces) < len(top.tris)
    assert sorted(np.concatenate([f.tris for f in top.faces]).tolist()) == list(range(len(top.tris)))
    hardscape.write_bodies(p, grade)
    items = [i for r in hs.Representation.Representations if r.RepresentationIdentifier == "Body" for i in r.Items]
    assert items and all(i.is_a("IfcPolygonalFaceSet") for i in items)
    # Triangles: as until 0.78
    hardscape.set_faces_mode(p, "triangles")
    assert hardscape.solids(p, hs, states.BASE, grade)[0].faces is None
    assert facets.merge(np.zeros((0, 3)), np.zeros((0, 3), int)) == []


def test_every_hardscapes_outline_is_a_break_line_of_the_ground(synthetic_dem):
    """Fen 261216: "when a hardscape is added, its setup now where its edges are break lines right?" (it was not, for
    one drawn on its own); "Yes, ok re 3 please do that". The ground keeps its heights; its triangles' edges run
    along the outline, and no triangle crosses it."""
    from test_grading import EPSG, ORIGIN, TILE

    from ridge_core import hardscape
    from ridge_core.project import RidgeProject
    from ridge_core.sampling import TinSampler

    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Edges", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    g0 = GradeSampler(p)
    level = float(g0.sample(np.array([[-40.0, 0.0]]))[0])
    grading.add_area(p, shapely.box(-60, -20, -20, 20), level, name="Pad")  # (a grading operation, so a regrade)
    ring = [(12.3, -17.1), (47.9, -13.2), (51.4, 22.6), (9.8, 18.4)]  # (a free patio on the slope, on no design)
    hardscape.add(p, hardscape.AREA, "Patio", coords=np.array(ring))
    refresh(p)
    view = terrain.terrain_view(p, states.BASE)
    pts, tris = terrain.merged_view(view)
    outline = shapely.LinearRing(ring)
    edges = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    segs = shapely.linestrings(np.stack([pts[edges[:, 0], :2], pts[edges[:, 1], :2]], axis=1))
    along = shapely.union_all(segs[shapely.covered_by(segs, outline.buffer(1e-3))])
    assert along.length > 0.99 * outline.length  # (its edges along the whole outline)
    # (an edge ending on the outline, a hair past it as stored, is not one crossing it)
    a, b = shapely.points(pts[edges[:, 0], :2]), shapely.points(pts[edges[:, 1], :2])
    ends_off = (shapely.distance(a, outline) > 1e-3) & (shapely.distance(b, outline) > 1e-3)
    crossing = shapely.intersects(segs, outline) & ends_off
    assert not crossing.any(), [list(np.round(np.asarray(g.coords), 3).tolist()) for g in segs[crossing][:4]]
    # the ground where it was (its own triangles' heights), within the tolerance a line's points are kept to (0.82.0:
    # only where the ground under it bends; until then every crossing of the ground's edges, and within 0.001)
    from ridge_core import rails

    q = np.array([[x, y] for x in np.arange(5.0, 56.0, 2.5) for y in np.arange(-22.0, 27.0, 2.5)])
    off = np.abs(TinSampler(terrain.Tin(pts, tris, None)).sample(q) - g0.sample(q))
    assert np.nanmax(off) < rails.DRAPE_TOL + 1e-3
    on = shapely.distance(shapely.points(pts[:, :2]), outline) < 1e-3
    assert on.sum() < 0.5 * outline.length / 2.0, on.sum()  # (the ground's points 2 apart: far fewer than edges)


def test_a_tins_boundary_snaps_to_the_limit_of_grading_above_it(synthetic_dem):
    """Fen 261216: "a feature for TINs which says that it snaps its boundary to a neighboring operations with x
    threshold, maybe 5 feet by default"; "that should be a toggle option, defaulting to on". A TIN below an Area in
    the list, its boundary drawn 3 ft short of the Area's limit of grading: snapped, it meets it; off, the gap stays."""
    from test_grading import EPSG, ORIGIN, TILE

    from ridge_core import operations, phases, regrade, tin
    from ridge_core.project import RidgeProject

    z, gt, nodata = synthetic_dem
    for on in (True, False):
        p = RidgeProject.create("Snap", EPSG, *ORIGIN, tile_size=TILE)
        for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
            terrain.write_tile(p, key, t, "EXISTING", TILE)
        g0 = GradeSampler(p)
        level = float(g0.sample(np.array([[-40.0, 0.0]]))[0]) + 2.0  # (raised: sides out to a limit of grading)
        area = grading.add_area(p, shapely.box(-60, -20, -20, 20), level, name="Pad")
        pid = phases.phase_of_state(p, states.BASE)
        regions = regrade._compute(p, states.BASE, regrade.StartingTerrain(p, pid))[3]
        limit = regions[area]
        x1 = limit.bounds[2]
        op = tin.add_operation(p, "Beside", params={"snap_boundary": on})
        assert tin.params(op)["snap_boundary"] is on and tin.params(op)["snap_distance"] == 5.0
        zt = float(g0.sample(np.array([[x1 + 20.0, 0.0]]))[0])
        for x in (x1 + 8.0, x1 + 20.0, x1 + 32.0):
            tin.add_break(p, op, [[x, -15.0, zt], [x, 15.0, zt]])
        tin.add_boundary(p, op, shapely.box(x1 + 3.0, -18.0, x1 + 40.0, 18.0))
        regrade._compute(p, states.BASE, regrade.StartingTerrain(p, pid))
        domain = shapely.from_wkt(operations.info(p, op)["domain"])
        gap = shapely.distance(domain, limit)
        if on:
            assert gap < 1e-2 and domain.bounds[0] < x1 + 0.5
        else:
            assert gap > 2.5


def test_spots_and_breaks_on_a_designs_sides_shape_its_slopes(synthetic_dem):
    """Fen 261216: "TIN Outside Area", and for Alignments "TIN On Sides": spots and breaks between the last rail and
    the daylight line. A spot 1.5 ft above an Area's fill slope (relative): the ground there 1.5 ft higher, nothing
    changed at the base edge or past the daylight line; the same on an Alignment's side; removed with it."""
    from test_grading import EPSG, ORIGIN, TILE

    from ridge_core import areatin, operations, profiles
    from ridge_core.project import RidgeProject

    z, gt, nodata = synthetic_dem

    def site():
        p = RidgeProject.create("Sides", EPSG, *ORIGIN, tile_size=TILE)
        for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
            terrain.write_tile(p, key, t, "EXISTING", TILE)
        return p

    def ground(p, xy):
        return GradeSampler(p, states.BASE).sample(np.atleast_2d(np.asarray(xy, float)))

    for kind in ("Area", "Linear"):
        out = {}
        for with_spot in (False, True):
            p = site()
            g0 = float(ground(p, [[0.0, 0.0]])[0])
            if kind == "Area":
                op = grading.add_area(p, shapely.box(-20, -20, 20, 20), g0 + 4.0, name="Mound")
                spot, edge, far = [27.0, 0.0], [20.0, 0.0], [60.0, 0.0]
            else:
                line = np.array([[-40.0, 0.0, g0 + 4.0], [40.0, 0.0, g0 + 4.0]])
                op = grading.add_linear(p, line, profile=profiles.Profile("Berm", 6.0, 3.0, 3.0))
                spot, edge, far = [0.0, 9.0], [0.0, 3.0], [0.0, 60.0]
            if with_spot:
                areatin.add_spot(p, op, [*spot, 1.5], where=areatin.SIDES)
                assert (
                    areatin.has_sides(op)
                    and areatin.place_of(p, areatin.inputs(p, op, states.BASE, "sides")[0]) == "sides"
                )
            refresh(p)
            out[with_spot] = (p, op, ground(p, [spot, edge, far]))
        (_p, _o, a), (p, op, b) = out[False], out[True]
        assert b[0] - a[0] == pytest.approx(1.5, abs=0.05), kind
        assert abs(b[1] - a[1]) < 0.01 and abs(b[2] - a[2]) < 0.01, kind
        operations.remove(p, op, states.BASE)
        assert not areatin.inputs(p, op, states.BASE, areatin.SIDES)
