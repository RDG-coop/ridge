"""0.100.0 (Fen 261220) in the core."""

import numpy as np


def _branch(x0, z0, length, radius, sides=8, rings=10):
    """A level branch along x: a cylinder of `sides` faces, `rings` long."""
    verts, tris = [], []
    for k in range(rings + 1):
        for j in range(sides):
            a = 2 * np.pi * j / sides
            verts.append((x0 + length * k / rings, radius * np.cos(a), z0 + radius * np.sin(a)))
    for k in range(rings):
        for j in range(sides):
            p, q = k * sides + j, k * sides + (j + 1) % sides
            tris += [(p, q, q + sides), (p, q + sides, p + sides)]
    return np.array(verts), np.array(tris)


def test_snow_on_a_bare_branch_lies_on_its_top():
    """Fen 261220: "the snow spots are too large and oval shaped" (they floated by the bare trees: they had been put
    on the leaves the winter hides). On the wood: a coat along the top of the branch, no thicker than it allows, its
    edges on the bark; nothing underneath."""
    from ridge_core import plantsnow

    v, t = _branch(0.0, 10.0, 4.0, 0.1)
    root = np.array([[0.0, -0.1, 0.0], [0.0, 0.1, 0.0], [0.0, 0.0, 0.2]])  # (a stub on the ground: 10 ft high)
    verts = np.concatenate([v, root])
    tris = np.concatenate([t, [[len(v), len(v) + 1, len(v) + 2]]])
    sv, st = plantsnow.on_model(verts, tris, np.array(["wood"] * len(tris), dtype=object))
    assert len(st)
    assert sv[:, 2].min() >= 10.0 - 1e-9  # (only on the top half of the branch)
    lift = sv[:, 2] - (10.0 + np.sqrt(np.maximum(0.1**2 - sv[:, 1] ** 2, 0)))
    assert lift.max() <= plantsnow.COAT * 10.1 + 1e-9 and lift.max() > 0.01
    assert np.abs(sv[:, 1]).max() <= 0.1 + 1e-9  # (along the top, within the branch's width)


def test_lumps_on_leaves_are_small_and_round():
    """The lumps on leaves: a few hundredths of the tree's height across, nearly as high as half their width."""
    from ridge_core import plantsnow

    rng = np.random.default_rng(2)
    verts, tris, roles = [], [], []
    for _ in range(300):
        x, y = rng.uniform(-3, 3, 2)
        z = rng.uniform(8, 20)
        i = len(verts)
        verts += [(x, y, z), (x + 0.5, y, z), (x, y + 0.5, z)]
        tris.append((i, i + 1, i + 2))
        roles.append("leaves")
    i = len(verts)
    verts += [(-0.5, 0, 0), (0.5, 0, 0), (0.5, 0, 8), (-0.5, 0, 8)]
    tris += [(i, i + 1, i + 2), (i, i + 2, i + 3)]
    roles += ["wood", "wood"]
    sv, st = plantsnow.on_model(np.array(verts), np.array(tris), np.array(roles, dtype=object), seed=1)
    per = 2 * plantsnow.SIDES + 2
    assert len(sv) % per == 0 and len(sv)  # (the trunk's sides hold no coat: lumps only)
    lumps = sv.reshape(-1, per, 3)
    width = np.ptp(lumps[:, : plantsnow.SIDES, 0], axis=1)
    high = lumps[:, 2 * plantsnow.SIDES, 2] - lumps[:, 0, 2]
    assert width.max() < 0.07 * 20  # (0.99.0: up to a quarter of the height)
    assert (high / width).min() > 0.25


def _scan_site(tmp_path, n=3):
    tmp_path.mkdir(parents=True, exist_ok=True)
    """A project with ground over a 200 ft square, and a Ridge Points file with n houses in a row: the first inside
    the project area, the others ever further out."""
    import shapely
    from ridge_core import terrain
    from ridge_core.fromscan_sample import house, write_gpkg
    from ridge_core.project import RidgeProject
    from ridge_core.units import US_SURVEY_FOOT
    from sitecoords import E, N

    e0, n0, h0 = E(810), N(950), 900.0
    p = RidgeProject.create("Scan", 6590, e0, n0, h0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    gt = (e0 - 100.0, 5.0, 0.0, n0 + 100.0, 0.0, -5.0)
    z = np.full((40, 40), h0, float)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 100.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 100.0)
    B, W, R, O = [], [], [], []
    for i in range(n):
        b, w, r, o = house(e0 - 50 + i * 150, n0 - 20, h0)
        B += [(t[0], i + 1, *t[2:]) for t in b]
        W += [(t[0], i + 1, *t[2:]) for t in w]
        R += [(t[0], i + 1, *t[2:]) for t in r]
        O += [(t[0], i + 1, *t[2:]) for t in o]
    trees = [(shapely.Point(e0 + i * 150, n0 + 40), i + 1, h0, 40.0, 20.0, 10.0, 1.0, 0.9, "stem") for i in range(n)]
    gp = tmp_path / "site_points.gpkg"
    write_gpkg(gp, trees, B, W, R, O)
    return p, gp


def test_buildings_come_in_light_and_only_inside_the_project_area(tmp_path):
    """Fen 261220: "Can you also have the buildings have a toggle to just be a simple mesh vs IFC as the default";
    "limit it to just the main project DEM area as one of the options". By default each building is its walls and
    its roof, one closed mesh each, and only what is inside the project area comes in; what was left out is said."""
    import ifcopenshell.util.element
    from ridge_core import fromscan, structures

    p, gp = _scan_site(tmp_path)
    assert fromscan.settings(p)["within"] == fromscan.WITHIN_GROUND  # (0.102.0, Fen 261220: the default)
    assert fromscan.settings(p)["buildings_as"] == "light"
    fromscan.set_settings(p, within=fromscan.WITHIN_PROJECT)
    run = fromscan.open_run(gp)
    seen = []
    got = fromscan.bring_in_buildings(p, run, progress=seen.append)
    assert got.added == 1 and got.left_out == 2 and "2 outside the project area" in "; ".join(got.said())
    assert seen and seen[-1] == 1.0
    (b,) = structures.buildings(p)
    assert fromscan.is_light(b)
    parts = [e for e in ifcopenshell.util.element.get_decomposition(b) if e.is_a("IfcElement")]
    # 0.105.42 (Fen 261223: "In the 'simple' setting, it can just be one simple exterior mesh with no thickness, and
    # the walls and roofs merged at a clean edge"): one element, its outside alone; it was two (walls as prisms, a
    # roof of slabs) in two colors
    assert [e.ObjectType for e in parts] == [fromscan.LIGHT_SHELL]
    (shell,) = fromscan.shapes(p, b)
    assert shell["kind"] == "shell" and len(shell["faces"]) == 4 + 2  # (4 wall faces, 2 roof faces: nothing else)
    v = np.asarray(shell["verts"], float)
    walls, roofs = shell["faces"][:4], shell["faces"][4:]
    for f in walls:  # (a wall: one upright polygon, no thickness)
        q = v[f]
        d = q[:, :2] - q[0, :2]
        along = d[np.argmax(np.hypot(*d.T))]
        assert np.allclose(d[:, 0] * along[1] - d[:, 1] * along[0], 0.0, atol=1e-6)
    roof_xyz = np.vstack([v[f] for f in roofs])
    for f in walls:  # (its top on the roof's surface where the roof passes over it: one edge, no gap)
        top = v[f][v[f][:, 2] > v[f][:, 2].min() + 1e-6]
        for q in top:
            near = roof_xyz[np.argmin(np.hypot(*(roof_xyz[:, :2] - q[:2]).T))]
            assert np.hypot(*(near[:2] - q[:2])) > 1e-6 or abs(near[2] - q[2]) < 1e-3
    assert max(v[f][:, 2].max() for f in walls) <= roof_xyz[:, 2].max() + 1e-6
    fp = fromscan.footprint(p, b)
    assert abs(fp.area - 600.0) < 1.0  # (the 30 x 20 ft house's outside)
    assert fromscan.building_lines(p, b)[0].startswith("Light: 4 walls, 2 roof faces")
    trees = fromscan.bring_in_trees(p, run)
    assert trees.added == 1 and trees.left_out == 2
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    again = fromscan.bring_in_buildings(p, fromscan.open_run(gp))
    assert again.added == 2 and again.updated == 1 and len(structures.buildings(p)) == 3


def test_make_ifc_builds_a_light_building_whole(tmp_path):
    """Fen 261220: "would there be a way to convert specific buildings to IFC after at my discretion?": its walls,
    roof faces, window and door each their own element; its name, source and demolition kept."""
    import ifcopenshell.util.element
    from ridge_core import fromscan, phases
    from ridge_core.hostsession import HostSession

    p, gp = _scan_site(tmp_path, n=1)
    fromscan.bring_in_buildings(p, fromscan.open_run(gp))
    (b,) = fromscan.scanned(p, "building")
    pid = phases.phases(p)[-1]["id"]
    fromscan.set_demolished(p, b, pid)
    s = HostSession()
    s.project, s.sid = p, "base-existing"
    (new,), said = s.structures.make_ifc([b.GlobalId])
    assert "1 building made full IFC" in said
    nb = p.model.by_guid(new)
    assert not fromscan.is_light(nb) and nb.Name == "Building 1 (scan)"
    parts = ifcopenshell.util.element.get_decomposition(nb)
    assert len([e for e in parts if e.is_a("IfcWall")]) == 4
    assert len([e for e in parts if e.is_a("IfcSlab")]) == 2
    assert fromscan.demolished_in(p, nb) == pid
    assert fromscan.scanned(p, "building") == [nb]
    # (brought in again: unchanged, so updated, and it stays full IFC)
    got = fromscan.bring_in_buildings(p, fromscan.open_run(gp))
    assert got.updated == 1 and not fromscan.is_light(fromscan.scanned(p, "building")[0])


def test_another_ridge_points_file_picked_leads_to_its_run_file(tmp_path):
    """Site D: the scan paths (<code>_scan_paths.gpkg, in Lidar Scan_<code>/) were picked and refused. Ridge Points'
    run file is found beside it (in Lidar_<code>/) and taken, and that is said."""
    import sqlite3

    import pytest
    from ridge_core import fromscan
    from ridge_core.fromscan_sample import sample
    from ridge_core.hostsession import HostSession

    (tmp_path / "Lidar_X").mkdir()
    (tmp_path / "Lidar Scan_X").mkdir()
    run = sample(tmp_path / "Lidar_X" / "X_points.gpkg", 1000.0, 1000.0, 100.0, version=5)
    paths = tmp_path / "Lidar Scan_X" / "X_scan_paths.gpkg"
    sqlite3.connect(paths).execute("CREATE TABLE walked (id INTEGER)").connection.commit()
    s = HostSession()
    s.scan.set_scan_file(paths)
    assert s.scan.scan_path == str(run) and "X_points.gpkg was taken instead" in s.scan.scan_last[0]
    lonely = tmp_path / "other job" / "elsewhere"
    lonely.mkdir(parents=True)
    other = lonely / "notes.gpkg"
    sqlite3.connect(other).execute("CREATE TABLE t (id INTEGER)").connection.commit()
    with pytest.raises(fromscan.ScanFileError, match="Ridge Points to Ridge_<site>"):
        s.scan.set_scan_file(other)


def test_crop_project_into_a_new_file(tmp_path):
    """Fen 261220: "an option to draw a rectangle from a center point and crop everything in the project down (DEM,
    points, plants, ridge points buildings and plants, etc)"; "crop into a new file". The open project stays as it
    is; the new one keeps what is inside (tiles across the edge whole); a cloud is cropped into a copy beside it;
    design work outside is kept and listed."""
    import json

    import laspy
    import shapely
    from ridge_core import crop, fromscan, pointclouds, structures, terrain
    from ridge_core.project import RidgeProject

    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    run = fromscan.open_run(gp)
    fromscan.bring_in_buildings(p, run)
    fromscan.bring_in_trees(p, run)
    # a cloud over the whole ground, in the project's system
    oe, on, oh = p.origin
    hdr = laspy.LasHeader(point_format=3, version="1.4")
    hdr.offsets, hdr.scales = [oe, on, oh], [0.01, 0.01, 0.01]
    las = laspy.LasData(hdr)
    g = np.linspace(-95, 95, 40)
    xx, yy = np.meshgrid(g, g)
    las.x, las.y, las.z = oe + xx.ravel(), on + yy.ravel(), np.full(xx.size, oh)
    cloud = tmp_path / "scan.laz"
    las.write(cloud)
    monkey = {}
    real = pointclouds.read_header  # (laspy wrote no system: the project's taken as the cloud's)
    pointclouds.read_header = lambda path: {**real(path), "epsg": p.epsg}
    try:
        pointclouds.register(p, cloud, "2026-12-20", "", "", name="Scan")
        tiles = len([e for e in terrain.surfaces(p) if terrain.tile_key(e) is not None])
        before = (len(structures.buildings(p)), len(fromscan.scanned(p, "tree")))

        class FakePdal:  # (crops as PDAL's filters.crop would, with laspy)
            available = True

            def run(self, stages, label=""):
                src = laspy.read(stages[0]["filename"])
                (x0, x1), (y0, y1) = (json.loads(b) for b in stages[1]["bounds"].strip("()").replace("],[", "]|[")
                                      .split("|"))  # fmt: skip
                keep = (src.x >= x0) & (src.x <= x1) & (src.y >= y0) & (src.y <= y1)
                out = laspy.LasData(src.header)
                out.points = src.points[keep]
                out.write(stages[2]["filename"])
                monkey["n"] = int(keep.sum())
                return int(keep.sum())

        corners = [(-90.0, -60.0), (40.0, -60.0), (40.0, 60.0), (-90.0, 60.0)]
        got = crop.crop(p, corners, tmp_path / "cropped.ifc", pdal=FakePdal())
        said = "\n".join(got.said())
        new = RidgeProject.open(tmp_path / "cropped.ifc")
        assert len(structures.buildings(p)) == before[0]  # (the open project as it was)
        assert len([e for e in terrain.surfaces(p) if terrain.tile_key(e) is not None]) == tiles
        assert len(structures.buildings(new)) == 1 and len(fromscan.scanned(new, "tree")) == 1
        assert "2 buildings" in said and "2 plants" in said
        kept = [e for e in terrain.surfaces(new) if terrain.tile_key(e) is not None]
        assert 0 < len(kept) <= tiles
        (c,) = pointclouds.point_clouds(new)
        info = pointclouds.info(c)
        assert info["FileName"] == "scan_cropped.copc.laz" and info["PointCount"] == monkey["n"] < 1600
        assert cloud.exists() and laspy.read(cloud).header.point_count == 1600  # (the original as it was)
        assert "cropped into scan_cropped.copc.laz" in said
        rect = shapely.Polygon(corners)
        for e in kept:
            pts = terrain.read_surface(e).points
            assert shapely.box(*pts[:, :2].min(axis=0), *pts[:, :2].max(axis=0)).intersects(rect)
        with __import__("pytest").raises(crop.CropError):
            crop.crop(p, corners, p.path if p.path else tmp_path / "site.ifc")
    finally:
        pointclouds.read_header = real


def test_ridge_points_categories_file_found_and_the_area_exported(tmp_path):
    """Ridge Points' reply of 261220: its file is now "Ridge Points Categories_<code>_<YYMMDD>.gpkg" in the project
    folder (the latest date), before Lidar_<code>/<code>_<from>_trees_and_buildings.gpkg and <code>_points.gpkg; and
    "Ridge can add its Export project area now: <project>_area.gpkg, layer area"."""
    import os
    import sqlite3
    import struct

    import shapely
    from ridge_core import fromscan
    from ridge_core.fromscan_sample import sample

    (tmp_path / "Lidar_X").mkdir()
    old = sample(tmp_path / "Lidar_X" / "X_points.gpkg", 1000.0, 1000.0, 100.0, version=5)
    assert fromscan.find_file(tmp_path) == old
    mid = sample(tmp_path / "Lidar_X" / "X_airborne_trees_and_buildings.gpkg", 1000.0, 1000.0, 100.0, version=5)
    assert fromscan.find_file(tmp_path) == mid
    a = sample(tmp_path / "Ridge Points Categories_X_261219.gpkg", 1000.0, 1000.0, 100.0, version=5)
    b = sample(tmp_path / "Ridge Points Categories_X_261220.gpkg", 1000.0, 1000.0, 100.0, version=5)
    os.utime(a, (2e9, 2e9))  # (written later, but the older date: the name's date is what counts)
    assert fromscan.find_file(tmp_path) == b
    (tmp_path / "Lidar Scan_X").mkdir()
    paths = tmp_path / "Lidar Scan_X" / "X_scan_paths.gpkg"
    sqlite3.connect(paths).execute("CREATE TABLE walked (id INTEGER)").connection.commit()
    assert fromscan.find_run_beside(paths) == b

    p, _gp = _scan_site(tmp_path / "site")
    out, acres = fromscan.export_area(p, tmp_path / "Site_area.gpkg")
    con = sqlite3.connect(out)
    assert con.execute("PRAGMA application_id").fetchone()[0] == 1196444487
    (blob, n) = con.execute("SELECT geom, acres FROM area").fetchone()
    srs = struct.unpack("<i", blob[4:8])[0]
    g = shapely.from_wkb(blob[8 + 32 :])
    assert srs == p.epsg and abs(n - acres) < 1e-3 and acres > 0
    e, nn = p.to_map_xy(0.0, 0.0)
    assert g.covers(shapely.Point(e, nn))  # (in map coordinates, round the project's origin)
    assert con.execute("SELECT srs_id FROM gpkg_geometry_columns WHERE table_name='area'").fetchone()[0] == p.epsg


def test_a_forest_is_trees_drawn_as_a_mix_of_species(tmp_path):
    """Fen 261220: "a plant type 'forest' which would enable me to apply multiple different species under it, which
    are randomized ... for vast forests where I dont know the species". A Forest is trees to everything else; each of
    its plants is drawn as one of its species, by the shares, the same one each time."""
    import pytest
    from ridge_core import plants

    p, _gp = _scan_site(tmp_path)
    maple = plants.add_species(p, "Red maple", "Acer rubrum")
    pine = plants.add_species(p, "White pine", "Pinus strobus")
    woods = plants.add_species(p, "Unknown tree")
    plants.set_plant_type(p, woods, "Forest")
    assert plants.is_forest(woods) and plants.plant_type(woods) == "Tree"
    with pytest.raises(ValueError, match="No species called 'Sugar maple'"):
        plants.set_forest_mix(p, woods, "Sugar maple 50, Red maple 50")
    assert plants.set_forest_mix(p, woods, "Red maple 75, pinus strobus 25") == "Red maple 75, White pine 25"
    picks = [plants.forest_pick(p, woods, f"plant-{i}") for i in range(2000)]
    share = sum(1 for m in picks if m == maple) / len(picks)
    assert 0.7 < share < 0.8 and all(m in (maple, pine) for m in picks)
    assert [plants.forest_pick(p, woods, f"plant-{i}") for i in range(50)] == picks[:50]  # (the same each time)
    from ridge_core import panel, plantbrowser
    from ridge_core.hostsession import HostSession

    v = panel.plant_library_options(p, woods.GlobalId)
    keys = {f.key: val for f, val in v.fields}
    assert keys["RidgeType"] == "Forest" and v.sublist == "forest_mix"
    # 0.102.0 (Fen 261220: "the settings below can be a list which allows you to select a species and a % of the
    # total mix"): the mix a list; Forests a type row of their own, first
    s = HostSession()
    s.project, s.sid = p, "base-existing"
    rows = s.planting.forest_mix_items(woods.GlobalId)
    assert [(r.name, r.info) for r in rows] == [("Acer rubrum", "75%"), ("Pinus strobus", "25%")]
    oak = plants.add_species(p, "Red oak", "Quercus rubra")
    plants.set_plant_type(p, oak, "Tree")
    k = s.planting.add_forest_mix(woods.GlobalId)
    assert s.planting.forest_mix_items(woods.GlobalId)[k].name == "Quercus rubra"
    s.planting.set_forest_mix(woods.GlobalId, k, "share", 50.0)
    assert [r.info for r in s.planting.forest_mix_items(woods.GlobalId)] == ["50%", "17%", "33%"]
    assert "33%" in s.planting.even_forest_mix(woods.GlobalId)
    s.planting.remove_forest_mix(woods.GlobalId, 0)
    assert [r.name for r in s.planting.forest_mix_items(woods.GlobalId)] == ["Pinus strobus", "Quercus rubra"]
    heads = [it.name for it in panel.species_items(p) if it.id.startswith(plantbrowser.TYPE_ROW)]
    assert heads[0].startswith("Forests") and heads[1].startswith("Trees")


def test_a_cropped_project_uses_only_its_part_of_the_dem(tmp_path):
    """0.105.15 (Fen 261222, Site E in QGIS: "tried to crop it, but cropping doesn't seem to do anything"): the
    ground a project shows and grades is made from the DEM again, from all of the part the project uses (its
    window), so a cropped project looked as it did. The crop makes that part the rectangle's, with every tile kept
    whole; whole cells, never more than it had; the DEM's file is not touched."""
    import json

    from ridge_core import crop, survey, terrain
    from ridge_core.project import RidgeProject

    # the window's part over some bounds: whole cells, clamped to the window it had
    gt = (1000.0, 5.0, 0.0, 2000.0, 0.0, -5.0)
    assert crop.dem_window([0, 0, 40, 40], gt, (1012.0, 1898.0, 1101.0, 1951.0)) == [2, 9, 19, 12]
    assert crop.dem_window([10, 10, 20, 20], gt, (900.0, 1700.0, 1300.0, 2100.0)) == [10, 10, 20, 20]
    assert crop.dem_window([0, 0, 40, 40], gt, (5000.0, 5000.0, 5100.0, 5100.0)) is None
    p, _gp = _scan_site(tmp_path)
    oe, on, _oh = p.origin
    gt = (oe - 100.0, 5.0, 0.0, on + 100.0, 0.0, -5.0)  # (the 200 ft square the ground was made from: 40 x 40 cells)
    p._set_pset(p.ifc_project, "Ridge_Survey", {"FileName": "dem.tif", "SHA256": "x", "RelativePath": "dem.tif",
                "Window": json.dumps([0, 0, 40, 40]), "GeoTransform": json.dumps(gt), "Tolerance": 0.1,
                "TileSize": 100.0, "Date": ""})  # fmt: skip
    corners = [(-90.0, -60.0), (-20.0, -60.0), (-20.0, -10.0), (-90.0, -10.0)]  # (inside the south-west tile)
    got = crop.crop(p, corners, tmp_path / "small.ifc")
    new = RidgeProject.open(tmp_path / "small.ifc")
    kept = [e for e in terrain.surfaces(new) if terrain.tile_key(e) is not None]
    assert len(kept) == 1 and got.tiles == 3
    assert json.loads(survey.reference(new)["Window"]) == [0, 20, 20, 20]  # (that tile's quarter of the DEM, whole)
    assert json.loads(survey.reference(p)["Window"]) == [0, 0, 40, 40]  # (the open project as it was)
    assert any(line.startswith("The DEM: 25% of the part") for line in got.said())
    # a cloud whose extent was never read (all zeros) is not taken for one wholly outside: kept, and said
    from ridge_core import pointclouds

    import laspy

    hdr = laspy.LasHeader(point_format=3, version="1.4")
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = np.array([oe - 50.0, oe - 40.0]), np.array([on - 40.0, on - 30.0]), np.array([900.0, 900.0])
    cloud = tmp_path / "unread.laz"
    las.write(cloud)
    real = pointclouds.read_header
    pointclouds.read_header = lambda path: {**real(path), "epsg": p.epsg, "mins": [0.0] * 3, "maxs": [0.0] * 3}
    try:
        pointclouds.register(p, cloud, "2026-12-20", "", "", name="Unread")

        class NoPdal:
            available = False

        got = crop.crop(p, corners, tmp_path / "small2.ifc", pdal=NoPdal())
    finally:
        pointclouds.read_header = real
    assert len(pointclouds.point_clouds(RidgeProject.open(tmp_path / "small2.ifc"))) == 1
    assert any("Unread: kept whole" in line for line in got.said())


def test_a_crop_takes_many_plants_out_at_once_and_leaves_nothing_of_them(tmp_path):
    """0.105.17 (Fen 261222, Site E: a crop with thousands of trees took minutes; measured there 122 s, 8 s now):
    the plants outside go together, each list they were in rewritten once; nothing of them is left behind (no
    relationship with nothing in it, no property set or placement of no one's), and it was not the slow way."""
    from ridge_core import crop, fromscan, log
    from ridge_core.project import RidgeProject

    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    fromscan.bring_in_trees(p, fromscan.open_run(gp))
    trees = len(fromscan.scanned(p, "tree"))
    assert trees >= 3
    said = []
    real = log.caught
    log.caught = lambda e, what="": said.append(what)
    try:
        got = crop.crop(p, [(-90.0, -60.0), (40.0, -60.0), (40.0, 60.0), (-90.0, 60.0)], tmp_path / "few.ifc")
    finally:
        log.caught = real
    assert not said, said
    new = RidgeProject.open(tmp_path / "few.ifc")
    left = len(fromscan.scanned(new, "tree"))
    assert 0 < left < trees and f"{trees - left} plants" in "\n".join(got.said())
    m = new.model
    for r in m.by_type("IfcRelationship"):
        for attr in ("RelatedElements", "RelatedObjects"):
            v = getattr(r, attr, None)
            assert v is None or len(v) > 0, r
    assert all(m.get_inverse(ps) for ps in m.by_type("IfcPropertySet"))
    assert all(m.get_inverse(pl) for pl in m.by_type("IfcLocalPlacement"))
    assert len(fromscan.scanned(p, "tree")) == trees  # (the open project as it was)
