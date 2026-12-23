"""Accuracy zones on the real site DEM (skipped unless RIDGE_SITE_DATA is set)."""

import glob
import os
import shutil

import numpy as np
import pytest
import shapely

from ridge_core import pads, survey, terrain, zones
from ridge_core.intake import context
from ridge_core.intake.readers import read_vector
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

DATA = os.environ.get("RIDGE_SITE_DATA")
pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")
EXTENT = (E(300), N(300), E(1400), N(1300))  # ~25 acres around the house: quick, every zone present
HOUSE = (E(518), N(660), E(750), N(860))


def _new(d):
    dem = d / "dem.tif"
    if not dem.exists():
        shutil.copyfile(glob.glob(os.path.join(DATA, "*.tif"))[0], dem)
    p = RidgeProject.create("Zones", 6590, E(810), N(710), 950.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = d / "site.ifc"
    return p, dem


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("zones")
    p, dem = _new(d)
    oe, on, _ = p.origin
    prop = shapely.box(E(400) - oe, N(400) - on, E(1200) - oe, N(1100) - on)
    area = shapely.Polygon(
        [
            (HOUSE[0] - oe, HOUSE[1] - on),
            (HOUSE[2] - oe, HOUSE[1] - on),
            (HOUSE[2] - oe, HOUSE[3] - on),
            (HOUSE[0] + 60 - oe, HOUSE[3] - on),
        ]
    )  # any shape
    zones.set_zones(p, project_area=area, property=prop)
    stats = survey.build_existing(p, dem, EXTENT, 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    return p, dem, stats


def _dem(dem):
    r = survey.DemReader(dem)
    return r, r.read(0, 0, r.width, r.height), (0, 0, r.width, r.height)


def test_zones_are_light_and_within_tolerance(built):
    p, dem, stats = built
    assert set(stats["zones"]) == {"property", "background"}
    r, z, win = _dem(dem)
    for name, el in zones.zone_surfaces(p).items():
        tol = zones.get(p)["tolerances"][name]
        # (the DEM in local coordinates: the map scale, 0.11.1)
        assert (
            zones.max_error(terrain.read_surface(el), z, p.local_gt(r.geotransform), win, p.local_origin)
            <= tol + 1e-6
        )
    tiles = [e for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) is not None]
    assert 0 < len(tiles) < 30
    assert zones.summary(p).startswith("Zoned: project area")


def test_zones_meet_without_gaps(built):
    p, _, _ = built
    fine = zones.fine_region(p)
    zs = zones.zone_surfaces(p)
    tile_pts = np.vstack(
        [terrain.read_surface(e).points for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) is not None]
    )
    on_edge = tile_pts[shapely.distance(fine.boundary, shapely.points(tile_pts[:, :2])) < 1e-6]
    # (not along the DEM's own outer edge: no zone lies beyond the tiles there)
    whole = shapely.box(*tile_pts[:, :2].min(axis=0), *tile_pts[:, :2].max(axis=0))
    for e in zs.values():
        q = terrain.read_surface(e).points
        whole = whole.union(shapely.box(*q[:, :2].min(axis=0), *q[:, :2].max(axis=0)))
    on_edge = on_edge[shapely.distance(whole.exterior, shapely.points(on_edge[:, :2])) > 1e-3]
    have = {tuple(v) for v in np.round(np.vstack([terrain.read_surface(e).points for e in zs.values()])[:, :2], 3)}
    assert len(on_edge) > 100 and all(tuple(v) in have for v in np.round(on_edge[:, :2], 3))


def test_draping_outside_the_project_area(built):
    p, dem, _ = built
    oe, on, _ = p.origin
    xy = np.array([[E(350) - oe, N(350) - on], [E(1100) - oe, N(1000) - on]])
    z = GradeSampler(p).sample(xy)
    r = survey.DemReader(dem)
    dem_z = zones.bilinear(
        r.read(0, 0, r.width, r.height), p.local_gt(r.geotransform), (0, 0, r.width, r.height), p.local_origin, xy
    )
    assert np.isfinite(z).all() and (np.abs(z - dem_z) < 3.5).all()


def test_pad_outside_the_project_area_expands_it(built):
    p, _, _ = built
    oe, on, oh = p.origin
    before = zones.get(p)["project_area"]
    pad = shapely.box(E(1000) - oe, N(950) - on, E(1050) - oe, N(1000) - on)
    pads.add_pad(p, pad, 925.0 - oh, name="Shed pad")
    refresh(p)
    after = zones.get(p)["project_area"]
    assert after.area > before.area and after.covers(pad) and after.covers(before)
    c = pad.centroid
    assert GradeSampler(p).sample([(c.x, c.y)])[0] + oh == pytest.approx(925.0, abs=1e-3)


def test_survey_accuracy_and_back_is_non_destructive(built):
    p, _, _ = built
    graded = {terrain.tile_key(e) for e in terrain.surfaces(p, "NEW")}
    zones.survey_accuracy(p, True)
    assert not zones.zone_surfaces(p) and zones.summary(p).startswith("Survey accuracy")
    assert {terrain.tile_key(e) for e in terrain.surfaces(p, "NEW")} == graded
    zones.survey_accuracy(p, False)
    assert set(zones.zone_surfaces(p)) == {"property", "background"}
    assert {terrain.tile_key(e) for e in terrain.surfaces(p, "NEW")} == graded


def test_apply_zones_on_an_older_project_uses_local_coordinates(tmp_path):
    """RDG report (0.6.0): Apply zones on an existing project stored the property in map
    coordinates, and silently tiled everything when no outline was found."""
    p, dem = _new(tmp_path)
    g, r, s, _ = read_vector(glob.glob(os.path.join(DATA, "*Property*.shp"))[0])
    context.import_layer(p, g, r, "Estimated Property Boundary_260924", s)
    zones.set_zones(p, all_fine=True)  # how a pre-zones project behaves
    survey.build_existing(p, dem, (E(100), N(100), E(1700), N(1700)), 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    n_before = sum(1 for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) is not None)
    st = zones.apply(p)
    prop = zones.get(p)["property"]
    assert abs(prop.centroid.x) < 5000 and abs(prop.centroid.y) < 5000  # local, not ~1.6 million
    assert zones.zone_surfaces(p) and st["summary"].startswith("Zoned")
    assert sum(1 for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) is not None) < n_before


def test_closed_lines_work_as_the_property_outline(tmp_path):
    p, _ = _new(tmp_path)
    oe, on, _ = p.origin
    ring = shapely.LineString(
        [(E(400), N(400)), (E(1200), N(400)), (E(1200), N(1100)), (E(400), N(1100)), (E(400), N(400))]
    )
    context.import_layer(p, [ring], [{"name": "boundary"}], "Parcel lines", {"name": "str"})
    outline = zones.property_from_layer(p, "Parcel lines")
    assert outline.geom_type == "Polygon" and outline.area == pytest.approx(800 * 700, rel=1e-3)
    assert outline.bounds[0] == pytest.approx(E(400) - oe, abs=0.01)


def test_no_outline_is_a_clear_error_not_a_silent_rebuild(tmp_path):
    p, _ = _new(tmp_path)
    with pytest.raises(zones.NoPropertyOutline, match="property boundary layer"):
        zones.apply(p)


def _tiles(p):
    return {terrain.tile_key(e): e.id() for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e) is not None}


def _zoned(d, **kw):
    p, dem = _new(d)
    oe, on, _ = p.origin
    prop = shapely.box(E(400) - oe, N(400) - on, E(1200) - oe, N(1100) - on)
    area = shapely.box(HOUSE[0] - oe, HOUSE[1] - on, HOUSE[2] - oe, HOUSE[3] - on)
    zones.set_zones(p, project_area=area, property=prop, **kw)
    survey.build_existing(p, dem, EXTENT, 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    return p, dem


def test_growing_the_project_area_keeps_existing_tiles(tmp_path):
    """Growth is incremental: tiles already built are kept as they are, only new ones are added."""
    p, _ = _zoned(tmp_path)
    before = _tiles(p)
    oe, on, oh = p.origin
    pads.add_pad(p, shapely.box(E(1000) - oe, N(950) - on, E(1050) - oe, N(1000) - on), 925.0 - oh, name="Shed")
    refresh(p)
    after = _tiles(p)
    assert set(before) < set(after)
    assert all(after[k] == v for k, v in before.items())  # the very same elements
    assert set(zones.zone_surfaces(p)) == {"property", "background"}
    test_zones_meet_without_gaps((p, None, None))


def test_terrain_is_never_lost_when_it_cannot_be_rebuilt(tmp_path, monkeypatch):
    """RDG report (0.6.1, Blender): a pad graded past the property needed a rebuild, the
    simplifier was missing, and the terrain disappeared. Now: a clear error, nothing changed."""
    p, _ = _zoned(tmp_path)
    before = _tiles(p)
    zs_before = {k: e.id() for k, e in zones.zone_surfaces(p).items()}
    area_before = zones.get(p)["project_area"]
    oe, on, oh = p.origin
    pads.add_pad(p, shapely.box(E(1000) - oe, N(950) - on, E(1050) - oe, N(1000) - on), 925.0 - oh, name="Shed")
    monkeypatch.setattr(survey, "_delatin", lambda: None)
    with pytest.raises(RuntimeError, match="pydelatin"):
        refresh(p)
    assert _tiles(p) == before
    assert {k: e.id() for k, e in zones.zone_surfaces(p).items()} == zs_before
    assert zones.get(p)["project_area"].equals(area_before)


def test_a_failure_part_way_through_a_rebuild_restores_the_terrain(tmp_path, monkeypatch):
    p, _ = _zoned(tmp_path)
    before = _tiles(p)
    zs_before = {k: e.id() for k, e in zones.zone_surfaces(p).items()}

    def boom(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(survey, "_build_zones", boom)  # fails after the tiles are built
    with pytest.raises(RuntimeError, match="disk full"):
        zones.rezone(p)
    assert _tiles(p) == before
    assert {k: e.id() for k, e in zones.zone_surfaces(p).items()} == zs_before
    assert len(terrain.surfaces(p)) == len(before) + 2  # nothing left over


def test_buffer_around_the_property(tmp_path):
    p, _ = _zoned(tmp_path, buffer=50.0)
    zs = zones.get(p)
    assert zs["buffer"] == 50.0
    grown = zones.property_area(zs)
    assert grown.area > zs["property"].area and grown.covers(zs["property"])
    prop_surface = terrain.read_surface(zones.zone_surfaces(p)["property"])
    oe, _, _ = p.origin
    assert prop_surface.points[:, 0].min() < E(400) - oe - 40  # reaches into the buffer


def test_project_area_from_a_layer(tmp_path):
    p, dem = _new(tmp_path)
    for name, box in (("Parcel", (E(400), N(400), E(1200), N(1100))), ("Work area", HOUSE)):
        context.import_layer(p, [shapely.box(*box)], [{"n": 1}], name, {"n": "int"})
    zones.set_zones(p, all_fine=True)
    survey.build_existing(p, dem, EXTENT, 100.0, 0.25, log=lambda *a: None)
    zones.apply(p, "Parcel", area_layer="Work area")
    oe, on, _ = p.origin
    assert zones.get(p)["project_area"].bounds[0] == pytest.approx(HOUSE[0] - oe, abs=0.01)
    assert 0 < len(_tiles(p)) < 20
    zones.apply(p, "Parcel", clear_area=True)
    assert zones.get(p)["project_area"] is None


def test_tin_on_the_real_site_feeds_proposed_grading(tmp_path):
    """A survey TIN in Existing (on full-resolution DEM tiles); Proposed grades from it."""
    from ridge_core import phases, states, tin

    p, _ = _zoned(tmp_path)
    oe, on, oh = p.origin
    ex = phases.base_of(p, "existing")
    op = tin.add_operation(p, "Survey", sid=ex)
    cx, cy = E(600) - oe, N(750) - on
    for dx in (-30, -10, 10, 30):
        tin.add_break(p, op, [[cx + dx, cy - 30, 941.0 - oh], [cx + dx, cy + 30, 941.0 - oh]], sid=ex)
    tin.add_boundary(p, op, shapely.box(cx - 40, cy - 40, cx + 40, cy + 40), sid=ex)
    pads.add_pad(p, shapely.box(cx + 50, cy - 10, cx + 70, cy + 10), 941.0 - oh)
    rep = refresh(p)
    assert rep["stale"] == []
    z = GradeSampler(p, states.BASE).sample([(cx + 0.3, cy + 0.3)])[0]
    assert z == pytest.approx(941.0 - oh, abs=0.01)  # Proposed shows the surveyed surface
    test_zones_meet_without_gaps((p, None, None))


def test_background_terrain_comes_from_the_dem_once_and_is_cached(built, tmp_path):
    """RDG report (0.6.7): the terrain and contours outside the property looked jagged in Blender
    (they were drawn from the 3 ft simplified surface). Draw them from the DEM at an even,
    reduced resolution, worked out once and cached beside the IFC; contours follow the DEM."""
    import time

    from ridge_core.background import BackgroundTerrain

    p, dem, _ = built
    b = BackgroundTerrain(p, cache_dir=tmp_path, max_points=200_000)
    assert b.available, b.why
    t0 = time.perf_counter()
    meshes = b.meshes()
    first = time.perf_counter() - t0
    assert set(meshes) == {"project", "property", "background"}  # 0.8.7: the project area too
    fine = zones.fine_region(p)
    r, z, win = _dem(dem)
    v, t = meshes["project"]
    cent = v[t][:, :, :2].mean(axis=1)
    cell = abs(b.reader.geotransform[1])

    def reach(part):  # 0.9.2: zones overlap their neighbours by up to one of their triangles
        return 1.5 * b.stride(part) * cell + 1.0

    assert shapely.contains_xy(fine.buffer(reach("project")), cent[:, 0], cent[:, 1]).all()  # only over the tiles
    for part, (v, t) in ((k, meshes[k]) for k in ("property", "background")):
        assert len(t) > 100
        cent = v[t][:, :, :2].mean(axis=1)
        assert not shapely.contains_xy(
            fine.buffer(-reach(part)), cent[:, 0], cent[:, 1]
        ).any()  # never over the tiles
        vv = _dem_points(b, part, v, t, p)
        zz = zones.bilinear(z, p.local_gt(r.geotransform), win, p.local_origin, vv[:, :2])
        ok = np.isfinite(zz)
        d = np.abs(vv[ok, 2] - zz[ok])  # the DEM itself, not a simplified surface
        assert (d < 0.05).all()
    seg = b.contours(1.0)
    assert all(len(seg[k][0]) > 0 for k in ("property", "background"))
    t0 = time.perf_counter()
    again = BackgroundTerrain(p, cache_dir=tmp_path, max_points=200_000)
    m2, c2 = again.meshes(), again.contours(1.0)
    assert time.perf_counter() - t0 < max(0.5, first)  # read back from the cache
    assert np.array_equal(m2["background"][1], meshes["background"][1])
    assert list(tmp_path.glob("background-*.npz")) and not list(tmp_path.glob("*.ifc"))  # beside, not in, the IFC
    # RDG request (0.8.7): each zone its own grid spacing; normals from the DEM (no seams)
    fine_grid = BackgroundTerrain(p, cache_dir=tmp_path, max_points=200_000, spacing={"background": 1})
    assert fine_grid.stride("background") == 1 and fine_grid.stride("property") == b.stride("property")
    assert len(fine_grid.meshes()["background"][1]) > len(meshes["background"][1])
    v = meshes["background"][0][:50]
    n = b.normals(v)
    assert np.allclose(np.linalg.norm(n, axis=1), 1.0) and (n[:, 2] > 0).all()


def test_each_zone_drawn_within_its_tolerance_as_a_grid_or_triangles(built, tmp_path):
    """Fen (0.9.0): Terrain Precision gives each zone a tolerance and a mesh type. A grid is as coarse
    as the tolerance allows; triangles are the DEM simplified to it. Both stay within it."""
    from ridge_core.background import BackgroundTerrain

    p, dem, _ = built
    r, z, win = _dem(dem)
    loose = {"project": {"tolerance": 0.5, "mesh": "grid"}, "property": {"tolerance": 2.0, "mesh": "grid"},
             "background": {"tolerance": 6.0, "mesh": "triangles"}}  # fmt: skip
    b = BackgroundTerrain(p, cache_dir=tmp_path, precision=loose)
    err = b.stride_errors()
    assert err[1] == 0.0 and all(err[a] <= err[c] + 1e-9 for a, c in zip(sorted(err), sorted(err)[1:]) if c <= 8)
    s_proj, s_prop = b.stride("project"), b.stride("property")
    assert s_prop >= s_proj and err.get(s_prop, 0) <= 2.0
    meshes = b.meshes()
    v, t = meshes["background"]
    vv = _dem_points(b, "background", v, t, p)
    zz = zones.bilinear(z, p.local_gt(r.geotransform), win, p.local_origin, vv[:, :2])
    ok = np.isfinite(zz)
    d = np.abs(vv[ok, 2] - zz[ok])
    assert (d < 0.05).all()  # DEM points
    tight = BackgroundTerrain(
        p, cache_dir=tmp_path, precision=dict(loose, background={"tolerance": 0.1, "mesh": "triangles"})
    )
    assert len(tight.meshes()["background"][1]) > len(t)  # tighter: more triangles
    assert b.key() != tight.key()


def _dem_points(b, part, v, t, p):
    """A zone mesh's own DEM points: its surface's corners, less those cut along a seam (0.10.0)."""
    import shapely

    fine, prop = zones.fine_region(p), zones.property_area(zones.get(p))
    seams = shapely.union_all([g.boundary for g in (fine, prop) if g is not None])
    vv = v[np.unique(t[: b.own_triangles[part]])]
    return vv[~shapely.dwithin(shapely.points(vv[:, :2]), seams, 1e-3)]


def test_zones_drawn_at_very_different_tolerances_leave_no_holes(built, tmp_path):
    """Fen (0.9.1): with Draft tolerances set high, Blender showed "strange angular holes where
    different zones come together". Every point of the site is now covered by some zone."""
    from ridge_core.background import BackgroundTerrain
    from ridge_core.sampling import TinSampler
    from ridge_core.terrain import Tin

    p, dem, _ = built
    prec = {"project": {"tolerance": 5.0, "mesh": "grid"}, "property": {"tolerance": 10.0, "mesh": "grid"},
            "background": {"tolerance": 30.0, "mesh": "grid"}}  # fmt: skip
    b = BackgroundTerrain(p, cache_dir=tmp_path, precision=prec)
    meshes = b.meshes()
    allv = np.vstack([v for v, _t in meshes.values()])
    lo, hi = allv[:, :2].min(axis=0), allv[:, :2].max(axis=0)
    rng = np.random.default_rng(1)
    xy = rng.uniform(lo + (hi - lo) * 0.02, hi - (hi - lo) * 0.02, (20000, 2))
    covered = np.zeros(len(xy), bool)
    for v, t in meshes.values():
        if len(t):
            covered |= np.isfinite(TinSampler(Tin(v, t, None)).sample(xy))
    # (the DEM's own gaps aside: points where the DEM has heights)
    r, z, win = _dem(dem)
    zz = zones.bilinear(z, p.local_gt(r.geotransform), win, p.local_origin, xy)
    on_dem = np.isfinite(zz)
    assert covered[on_dem].mean() > 0.999, f"{(~covered[on_dem]).sum()} points not covered"


def test_zones_drawn_at_very_different_tolerances_do_not_overlap(built, tmp_path):
    """Fen (0.10.0, 261123): in Blender, Draft with high tolerances (5, 10, 30 ft) drew the zones
    over each other where they meet: the coarse triangles reaching across a seam (0.9.2's fix for
    holes) stood above the finer terrain. Zones are now cut exactly at their seams, skirts below."""
    import shapely

    from ridge_core.background import BackgroundTerrain

    p, _dem, _ = built
    prec = {"project": {"tolerance": 5.0, "mesh": "grid"}, "property": {"tolerance": 10.0, "mesh": "grid"},
            "background": {"tolerance": 30.0, "mesh": "grid"}}  # fmt: skip
    b = BackgroundTerrain(p, cache_dir=tmp_path, precision=prec)
    areas = {}
    for part, (v, t) in b.meshes().items():
        surf = t[: b.own_triangles[part]]
        areas[part] = shapely.union_all(shapely.polygons(v[surf][:, :, :2])) if len(surf) else shapely.Polygon()
    parts = list(areas.values())
    for i in range(len(parts)):
        for j in range(i + 1, len(parts)):
            assert parts[i].intersection(parts[j]).area < 1e-3, "two zones drawn over the same ground"
    fine = zones.fine_region(p)
    if fine is not None:
        assert areas["background"].intersection(fine).area < 1e-3


def test_graded_tiles_cut_out_of_a_coarse_project_grid_leave_no_gaps():
    """Fen (0.9.2): Blender still showed big holes where the zones meet, in Draft with high
    tolerances. The project area's coarse grid was cut around the graded tiles by each triangle's
    middle: a big triangle over a tile's edge went, leaving a gap. Edge triangles now stay (lower)."""
    import shapely

    from ridge_core.background import around_tiles

    n, step, size = 13, 12.5, 50.0  # a grid of 12.5 ft cells, tiles of 50 ft (not a multiple of its cells)
    xs = np.arange(n) * step - 3.0
    gx, gy = np.meshgrid(xs, xs)
    verts = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)])
    idx = np.arange(gx.size).reshape(n, n)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    tris = np.vstack([np.column_stack([a, b, c]), np.column_stack([b, d, c])])
    tiles = {(1, 1), (2, 1), (0, 0)}  # (and two only touching at a corner: a diagonal across the third)
    v, t = around_tiles(verts, tris, tiles, size, 1.0)
    flat = t[np.abs(np.ptp(v[t][:, :, :2].reshape(len(t), -1), axis=1)) > 0]  # (the skirts are walls)
    surf = t[shapely.area(shapely.polygons(v[t][:, :, :2])) > 1e-9]
    grid = shapely.union_all(shapely.polygons(v[surf][:, :, :2]))
    tile = shapely.union_all([shapely.box(i * size, j * size, (i + 1) * size, (j + 1) * size) for i, j in tiles])
    whole = shapely.box(xs[0], xs[0], xs[-1], xs[-1])
    gap = whole.difference(grid.union(tile))
    assert gap.area < 1e-6, f"{gap.area:.1f} sq ft not covered"
    over = grid.intersection(tile).area
    assert over < 1e-6, f"{over:.1f} sq ft drawn over the graded tiles"  # (0.10.0: cut exactly)
    assert len(flat)


def test_a_triangle_whose_corners_are_on_graded_tiles_but_crosses_another_is_kept():
    """The Site C case (0.9.2): corners on three graded tiles round a corner, the diagonal across
    the fourth (not graded): the triangle covers part of it, so it stays (drawn lower)."""
    from ridge_core.background import around_tiles

    verts = np.array([[-12.0, -3, 0], [5, 10, 0], [5, -3, 0]])  # tiles (-1,-1), (0,0), (0,-1)
    tris = np.array([[0, 1, 2]])
    import shapely

    v, t = around_tiles(verts, tris, {(-1, -1), (0, 0), (0, -1)}, 100.0, 1.0)
    surf = shapely.union_all(shapely.polygons(v[t][:, :, :2]))
    assert surf.area > 0 and surf.within(shapely.box(-100, 0, 0, 100).buffer(1e-6))  # just its part in (-1, 0)
    v, t = around_tiles(verts, tris, {(-1, -1), (0, 0), (0, -1), (-1, 0)}, 100.0, 1.0)
    assert len(t) == 0


def test_a_triangle_with_every_corner_on_a_tiles_outline_is_cut_out():
    """Checking Fen's 0.10.0 file in Blender: one grid triangle drawn over a graded tile. All three of
    its corners lay exactly on the tiles' outline (in a notch), so it counted as outside them."""
    import shapely

    from ridge_core.background import around

    verts = np.array([[0.0, 0, 0], [10, 0, 0], [0, 10, 0]])
    tris = np.array([[0, 1, 2]])
    cut = shapely.Polygon([(0, 0), (20, 0), (20, 20), (0, 20)]).difference(shapely.Polygon([(10, 0), (20, 0), (0, 20),
                                                                                           (0, 10)]))  # fmt: skip
    assert cut.contains(shapely.Point(3, 3)) and all(
        cut.boundary.distance(shapely.Point(q)) < 1e-9 for q in verts[:, :2]
    )
    v, t = around(verts, tris, cut, 1.0)
    polys = shapely.polygons(v[t][:, :, :2])
    assert not len(t) or shapely.union_all(polys[shapely.area(polys) > 1e-9]).intersection(cut).area < 1e-9


def test_a_coarse_mesh_meets_the_finer_one_along_their_seam():
    """Fen 261123 (screenshot): a dark wedge in Blender where graded tiles met the coarser terrain
    around them: the skirt showing through a step as big as the coarser mesh's tolerance (up to 8 ft
    on Fen's file in Draft). The coarse mesh's edge along the seam now follows the finer one."""
    import shapely

    from ridge_core.background import MeshHeights, around

    def grid(step, lo=0.0, hi=100.0):
        xs = np.arange(lo, hi + 1e-9, step)
        gx, gy = np.meshgrid(xs, xs)
        z = 5 * np.sin(gx / 7.0) + 3 * np.cos(gy / 5.0)  # a bumpy ground
        n = len(xs)
        idx = np.arange(n * n).reshape(n, n)
        a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
        return np.column_stack([gx.ravel(), gy.ravel(), z.ravel()]), np.vstack(
            [np.column_stack([a, b, c]), np.column_stack([b, d, c])]
        )

    fv, ft = grid(1.0, 30.0, 70.0)  # the fine surface (the graded tiles), in the middle
    cut = shapely.box(30, 30, 70, 70)
    cv, ct = grid(12.5)  # coarse, round it

    def worst_step(heights):
        v, t = around(cv, ct, cut, 10.0, heights)
        tri = v[t]
        walls = tri[shapely.area(shapely.polygons(tri[:, :, :2])) < 1e-9]
        zs = np.sort(walls[:, :, 2], axis=1)
        top = walls[(zs[:, 2] - zs[:, 1]) < 1.0]  # the skirts' top edges
        zi = np.argsort(top[:, :, 2], axis=1)[:, 1:]
        mid = np.take_along_axis(top, zi[:, :, None], axis=1).mean(axis=1)
        return np.nanmax(np.abs(MeshHeights(fv, ft)(mid[:, :2]) - mid[:, 2]))

    before = worst_step(None)
    after = worst_step(MeshHeights(fv, ft, near=cut.boundary, reach=10.0))
    assert before > 3.0  # a step the skirt shows through
    assert after < 0.05, f"{after:.2f} ft step left along the seam"


def test_an_automatic_project_area_follows_the_operations(tmp_path):
    """Fen 261202: with no project area picked, the project area is made round the terrain
    operations (their reach plus 25 ft), growing and shrinking with them; a picked one holds."""
    p, dem = _new(tmp_path)
    oe, on, oh = p.origin
    prop = shapely.box(E(400) - oe, N(400) - on, E(1200) - oe, N(1100) - on)
    zones.set_zones(p, property=prop)
    assert zones.get(p)["auto"]
    survey.build_existing(p, dem, EXTENT, 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    house = shapely.box(HOUSE[0] - oe, HOUSE[1] - on, HOUSE[0] + 60 - oe, HOUSE[1] + 60 - on)
    ground = GradeSampler(p).sample([(house.centroid.x, house.centroid.y)])[0]
    pad = pads.add_pad(p, house, ground + 0.5, name="House")  # (a small cut and fill: a small reach)
    refresh(p)
    area = zones.get(p)["project_area"]
    assert area.covers(house.buffer(25.0)) and area.area < prop.area / 4
    first = zones.fine_region(p)
    shed = shapely.box(E(1000) - oe, N(950) - on, E(1050) - oe, N(1000) - on)
    import ifcopenshell.api

    ifcopenshell.api.run("root.remove_product", p.model, product=pad)
    shed_z = GradeSampler(p).sample([(shed.centroid.x, shed.centroid.y)])[0] + 0.5
    pads.add_pad(p, shed, shed_z, name="Shed")
    refresh(p)
    area = zones.get(p)["project_area"]
    assert area.covers(shed) and not area.intersects(house)  # it moved: grew there, shrank here
    refresh(p)  # (the house's graded tile, gone in that Refresh, is under its own tiles until the next)
    assert not zones.fine_region(p).buffer(-1.0).intersects(house) and first.intersects(house)
    c = shed.centroid
    assert GradeSampler(p).sample([(c.x, c.y)])[0] == pytest.approx(shed_z, abs=1e-3)
    zones.set_zones(p, project_area=shapely.box(-50, -50, 50, 50), auto=False)  # picked: holds
    assert not zones.get(p)["auto"]


def test_an_unchanged_refresh_does_not_work_out_reach(tmp_path, monkeypatch):
    """Review of 0.23.1 (261204): on Site B an unchanged Refresh spent 3 of its 3.4 s finding
    how far each TIN reaches (to fit the project area), before the check that found nothing to
    do. The area is fitted only when an operation or the area's settings changed."""
    from ridge_core import operations, regrade

    p, _dem_path = _zoned(tmp_path)
    oe, on, oh = p.origin
    area = zones.get(p)["project_area"]
    c = area.centroid
    pads.add_pad(p, shapely.box(c.x - 10, c.y - 10, c.x + 10, c.y + 10), 925.0 - oh, name="Pad")
    refresh(p)
    regrade.regrade(p)  # (the area grew to the pad's reach: fitted once more, until a fit changes nothing)
    calls = []
    real = regrade._cover_operations
    monkeypatch.setattr(regrade, "_cover_operations", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    report = regrade.regrade(p)
    assert all(r.get("skipped") for r in report.values()) and calls == []  # nothing changed: not fitted
    p.forget()  # as after reopening the file: still up to date, so still not fitted
    regrade.regrade(p)
    assert calls == []
    op = operations.operations(p, "base")[0]
    operations.set_value(p, op, "base", "enabled", False)
    regrade.regrade(p)
    assert calls == [1]  # an operation changed: fitted again


def test_heights_nearby_past_the_meshs_edge():
    """0.58.0 (Fen 261213, "the underside of the soil is jagged"): a seam skirt's point just past the edge of a section's
    ground takes the height at its edge; one far off none, and a point on the mesh its own height."""
    from ridge_core.background import MeshHeights

    verts = np.array([(0.0, 0.0, 10.0), (10.0, 0.0, 20.0), (10.0, 10.0, 20.0), (0.0, 10.0, 10.0)])
    h = MeshHeights(verts, np.array([(0, 1, 2), (0, 2, 3)]))
    z = h.nearby([(5.0, 5.0), (13.0, 5.0), (5.0, -2.0), (40.0, 5.0)], reach=5.0)
    assert z[0] == pytest.approx(15.0)  # on it: its own height
    assert z[1] == pytest.approx(20.0)  # 3 past its east edge: the edge's height
    assert z[2] == pytest.approx(15.0)  # 2 past its south edge, half way along it
    assert np.isnan(z[3])  # beyond reach: none
    assert np.isnan(h([(13.0, 5.0)])[0])  # (the plain lookup still has none past the edge)


def test_the_dem_is_replaced_by_another_survey_of_the_same_ground(tmp_path):
    """0.105.25 (Fen 261222: Ridge Points run again made the ground as a new file on another grid, which Locate DEM
    rightly refused: "can we refresh with a new DEM, like what Im trying to do now? Seems like this is something we
    need to resolve"). Another DEM of the same ground, cut to another corner and half a foot higher, is compared with
    the project's ground (it covers it; half a foot apart), then takes the DEM's place: the starting terrain is
    rebuilt from it and the ground is half a foot higher everywhere. One that covers only part of the site is
    refused and nothing changes."""
    import rasterio
    from rasterio.windows import Window

    from ridge_core.hostsession import HostSession

    p, dem = _new(tmp_path)
    survey.build_existing(p, dem, EXTENT, 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    sid = "base"
    at = np.array([[20.0, 10.0], [-150.0, 120.0], [200.0, -90.0]])
    before = np.asarray(GradeSampler(p, sid).sample(at), float)
    with rasterio.open(dem) as src:
        win = Window(7, 5, src.width - 12, src.height - 9)  # (another corner: 7 cells in, 5 down)
        z = src.read(1, window=win) + 0.5
        meta = {**src.meta, "width": int(win.width), "height": int(win.height),
                "transform": src.window_transform(win)}  # fmt: skip
        small = Window(0, 0, src.width // 3, src.height // 3)
        zs = src.read(1, window=small)
        meta_small = {**src.meta, "width": int(small.width), "height": int(small.height)}
    again = tmp_path / "ground_again.tif"
    with rasterio.open(again, "w", **meta, encoding="utf-8") as dst:
        dst.write(z, 1)
    part = tmp_path / "ground_part.tif"
    with rasterio.open(part, "w", **meta_small, encoding="utf-8") as dst:
        dst.write(zs, 1)
    c = zones.compare_dem(p, again)
    assert c["covers"] > 0.99 and c["n"] > 1000 and c["mean"] == pytest.approx(0.5, abs=0.15)
    assert "covers 100% of the ground" in zones.compare_said(p, c) and "0.5" in zones.compare_said(p, c)
    s = HostSession()
    s.project, s.sid = p, sid
    with pytest.raises(ValueError, match="covers .*% of the ground"):
        s.replace_dem(part)
    assert survey.reference(p)["FileName"] == "dem.tif"
    assert np.allclose(np.asarray(GradeSampler(p, sid).sample(at), float), before)
    said = s.replace_dem(again)
    assert "ground_again.tif" in said and survey.reference(p)["FileName"] == "ground_again.tif"
    after = np.asarray(GradeSampler(p, sid).sample(at), float)
    assert np.allclose(after - before, 0.5, atol=0.3) and survey.locate_dem(p) == again
    assert zones.compare_dem(p, again)["mean"] < 0.2  # (the ground is the new survey's now)
