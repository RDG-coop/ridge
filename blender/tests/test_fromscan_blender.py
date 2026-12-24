"""From the Point Cloud Plugin in Blender (0.32, Fen 261206: "a carrot menu under the point clouds menu"): the
plugin's GeoPackage chosen, its trees and buildings brought in; each building drawn in 3D (walls cut by their
windows and doors, the roof's faces), only while it stands; a phase can demolish one."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_trees_and_buildings_from_the_point_cloud_plugin(opened, tmp_path):  # noqa: F811
    from ridge_blender import lists, scan_view, ui
    from ridge_blender.ridge_core import fromscan, panel, phases
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_pcc.gpkg", oe - 150, on - 150, oz)
    assert ui.RIDGE_PT_from_scan.bl_label == panel.section("from_scan").title
    assert ui.RIDGE_PT_from_scan.bl_parent_id == ui.panel_id("RIDGE_PT_imports")  # (0.105.18: General › Import)
    assert bpy.ops.ridge.scan_choose(filepath=str(gp)) == {"FINISHED"}
    fromscan.set_settings(s.project, within=fromscan.WITHIN_ALL, buildings_as="ifc")  # (0.100.0's defaults aside)
    assert bpy.context.scene.ridge_scan_file == str(gp) and "2 trees, 1 building" in s.scan.scan_lines()[0]
    assert bpy.ops.ridge.scan_bring(what="trees") == {"FINISHED"}
    assert len(fromscan.scanned(s.project, "tree")) == 2
    assert bpy.ops.ridge.scan_bring(what="buildings") == {"FINISHED"}

    def parts():
        return [o for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART]

    got = parts()
    # (0.102.0, Fen 261220: one object a building, its openings one hidden cutter; the IFC keeps every part)
    assert sorted(o["ridge_part"] for o in got) == ["building", "opening"]
    (body,) = [o for o in got if o["ridge_part"] == "building"]
    walls = [body]
    assert len(body.modifiers) == 1 and len(str(body["ridge_parts"]).split(",")) == 8
    dg = bpy.context.evaluated_depsgraph_get()
    assert len(body.evaluated_get(dg).data.vertices) > len(body.data.vertices)  # (really holed)
    assert {m.name.split(" ")[-1] for m in body.data.materials} >= {"wall", "roof"} or len(body.data.materials) >= 3
    # (0.71.0, Fen 261215: each building in a collection of its own, under Buildings)
    assert all(any(o.users_collection[0].name in [c.name for c in b.children] for b in bpy.data.collections
                   if b.name.startswith("Buildings")) for o in got)  # fmt: skip
    # the outside faces stay where the scan found them: the walls' bounds are the house's 30 x 20 ft
    (b,) = fromscan.scanned(s.project, "building")
    import numpy as np

    wx = np.vstack([p["verts"] for p in fromscan.shapes(s.project, b) if p["kind"] == "wall"])[:, 0]
    assert abs((wx.max() - wx.min()) - 30.0) < 0.05
    every = np.vstack([p["verts"] for p in fromscan.shapes(s.project, b) if p["kind"] != "opening"])[:, 0]
    xs = [(w.matrix_world @ v.co).x / s.scale for w in walls for v in w.data.vertices]
    assert abs((max(xs) - min(xs)) - (every.max() - every.min())) < 0.05  # (drawn where its parts are)
    (it,) = lists.items("buildings")
    first = phases.phases(s.project)[0]["id"]
    # (0.105.55: demolished in the phase shown, it is gone from it)
    lists.set_option("buildings", it.id, "BuildingDemolished", phases.phase_of_state(s.project, s.sid))
    if phases.phase_of_state(s.project, s.sid) != first:
        assert parts() == []
    lists.set_option("buildings", it.id, "BuildingDemolished", panel.KEEP_BUILDING)
    assert len(parts()) == 2
    lists.select("buildings", it.id)
    assert bpy.ops.ridge.list_remove(key="buildings") == {"FINISHED"}
    # (0.105.55: removed in a phase after the one it was built in, it is demolished there: not drawn, its row
    # saying so; in the phase it was built in it is gone from the project)
    assert parts() == []
    if phases.phase_of_state(s.project, s.sid) != first:
        assert len(lists.items("buildings")) == 1
    else:
        assert lists.items("buildings") == []


def test_in_bonsai_mode_bonsai_draws_the_buildings(tmp_path):
    """Bonsai mode: the buildings are Bonsai's own (real, editable IfcWall, IfcRoof...); Ridge draws no copies,
    and hides Bonsai's objects of a building demolished before this phase."""
    import shutil

    import fake_bonsai
    from test_blender import FIXTURE

    from ridge_blender import scan_view
    from ridge_blender.ridge_core import fromscan, panel, phases
    from ridge_blender.ridge_core.fromscan_sample import sample
    from ridge_blender.session import SESSION, open_in_bonsai_without_terrain

    fake_bonsai.install()
    try:
        path = tmp_path / "site.ifc"
        shutil.copyfile(FIXTURE, path)
        open_in_bonsai_without_terrain(str(path))
        s = SESSION
        assert s.mode == "bonsai"
        oe, on, oz = s.project.origin
        s.scan.set_scan_file(sample(tmp_path / "site_pcc.gpkg", oe - 150, on - 150, oz))
        fromscan.set_settings(s.project, within=fromscan.WITHIN_ALL, buildings_as="ifc")
        s.scan.bring_in_scan_buildings()
        assert scan_view.show(s) == 0
        assert not [o for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART]
        (b,) = fromscan.scanned(s.project, "building")
        mine = []
        for p in fromscan.shapes(s.project, b):  # (as Bonsai would make them once it loads the file again)
            el = s.project.model.by_guid(p["guid"])
            obj = bpy.data.objects.new(f"{el.is_a()}/{el.Name}", None)
            bpy.context.scene.collection.objects.link(obj)
            fake_bonsai.STATE["objects"][el.id()] = obj.name
            if p["kind"] != "opening":
                mine.append(obj)
        first = phases.phases(s.project)[0]["id"]
        s.structures.set_building_option(b.GlobalId, "BuildingDemolished", s.phase_id())  # (0.105.55)
        scan_view.show(s)
        gone = phases.phase_of_state(s.project, s.sid) != first
        assert all(o.hide_render == gone for o in mine)
        s.structures.set_building_option(b.GlobalId, "BuildingDemolished", panel.KEEP_BUILDING)
        scan_view.show(s)
        assert not any(o.hide_render for o in mine)
    finally:
        SESSION.close()
        fake_bonsai.uninstall()


def _labelled_cloud(path, trees):
    """A small Ridge Points labelled cloud: points round each (TreeID, x, y, z), and ground (TreeID 0)."""
    import laspy
    import numpy as np

    rng = np.random.default_rng(1)
    xs, ys, zs, ids = [], [], [], []
    for tid, x, y, z in trees:
        n = 400
        xs.append(x + rng.normal(0, 3, n))
        ys.append(y + rng.normal(0, 3, n))
        zs.append(z + rng.uniform(0, 40, n))
        ids.append(np.full(n, tid))
    gx, gy = trees[0][1] + rng.uniform(-60, 60, 500), trees[0][2] + rng.uniform(-60, 60, 500)
    xs.append(gx), ys.append(gy), zs.append(np.full(500, trees[0][3])), ids.append(np.zeros(500, int))
    h = laspy.LasHeader(point_format=3, version="1.4")
    h.add_extra_dim(laspy.ExtraBytesParams(name="TreeID", type=np.uint32))
    h.offsets, h.scales = [float(trees[0][1]), float(trees[0][2]), 0.0], [0.01, 0.01, 0.01]
    las = laspy.LasData(h)
    las.x, las.y, las.z = np.concatenate(xs), np.concatenate(ys), np.concatenate(zs)
    las.TreeID = np.concatenate(ids).astype(np.uint32)
    las.write(str(path))
    return path


def test_ridge_points_trees_in_blender(opened, tmp_path):  # noqa: F811
    """Ridge Points 0.7 (contract 5, Fen 261206): which trees are brought in (the project's settings, both apps
    agree); each tree's points an object of its own (selecting it selects the whole tree); Show scanned trees as
    Plants hides the points of those brought in, Points hides their plants; the traced trunks drawn as lines."""
    from ridge_blender import display, scan_view, ui
    from ridge_blender.ridge_core import fromscan, panel
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    assert ui.RIDGE_PT_from_scan.bl_label == "Ridge Points"
    assert bpy.ops.ridge.scan_choose(filepath=str(gp)) == {"FINISHED"}
    sc = bpy.context.scene
    sc.ridge_scan_min_height = 10.0  # (written in the IFC: tree 3, 8 ft, left out)
    assert fromscan.settings(s.project)["min_height"] == 10.0 and sc.ridge_scan_min_height == 10.0
    assert sc.ridge_scan_within == fromscan.WITHIN_GROUND  # (0.102.0: all the ground Ridge uses by default)
    sc.ridge_scan_within = fromscan.WITHIN_ALL
    fromscan.set_settings(s.project, trunks=True)  # (0.105.39: the traced trunks only when the project asks)
    assert bpy.ops.ridge.scan_bring(what="trees") == {"FINISHED"}
    assert len(fromscan.scanned(s.project, "tree")) == 2
    s.point_budget = 100_000
    s.add_point_cloud(str(_labelled_cloud(tmp_path / "scan_points.las",
                                          [(1, oe - 130, on - 120, oz), (2, oe - 90, on - 120, oz),
                                           (7, oe - 40, on - 40, oz)])))  # fmt: skip

    def trees():
        return sorted(o[display.TREE_ID] for o in bpy.data.objects if o.get("ridge_kind") == display.TREE_CLOUD)

    assert trees() == [1, 2, 7]  # (Both: every tree's points, an object each)
    (rest,) = [o for o in bpy.data.objects if o.get("ridge_kind") == "pointcloud"]
    assert len(rest.data.attributes["position"].data) == 500  # (the ground: no tree)
    trunk = next(o for o in bpy.data.objects if o.get("ridge_kind") == scan_view.TRUNKS)
    assert trunk.type in ("MESH", "GREASEPENCIL")
    fromscan.set_settings(s.project, trunks=False)  # (0.105.39, Fen 261223: "We dont need this trunk data")
    assert scan_view.show_trunks(s) is None  # (those the trees have from before: not drawn)
    assert not any(o.get("ridge_kind") == scan_view.TRUNKS for o in bpy.data.objects)
    fromscan.set_settings(s.project, trunks=True)
    assert scan_view.show_trunks(s) is not None
    sc.ridge_scan_show = "plants"  # (the points of trees 1 and 2 hidden: they are plants now)
    assert trees() == [7] and not any(o.get("ridge_kind") == scan_view.TRUNKS for o in bpy.data.objects)
    plants = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    scanned = {e.GlobalId for e in fromscan.scanned(s.project, "tree")}
    assert scanned <= {o.get("ridge_guid") for o in plants}
    sc.ridge_scan_show = "points"  # (their plants hidden; every tree's points back)
    assert trees() == [1, 2, 7]
    assert not scanned & {o.get("ridge_guid") for o in bpy.data.objects if o.get("ridge_kind") == "plant"}
    assert panel.LABELS["scan_show"] == "Show scanned trees as"


def test_structures_in_blender(opened, tmp_path):  # noqa: F811
    """Structures (0.33, Fen 261206): every building listed; + makes an empty one in the IFC; Add selected puts the
    selected parts in the one picked (moved from another, said); the eye hides one in both apps (the IFC)."""
    from ridge_blender import lists, scan_view, ui
    from ridge_blender.ridge_core import fromscan as structures_fromscan
    from ridge_blender.ridge_core import structures
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    oe, on, oz = s.project.origin
    s.scan.set_scan_file(sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5))
    structures_fromscan.set_settings(s.project, within=structures_fromscan.WITHIN_ALL, buildings_as="ifc")
    assert bpy.ops.ridge.scan_bring(what="buildings") == {"FINISHED"}
    assert ui.RIDGE_PT_structures.bl_label == "Structures"
    (scan,) = lists.items("buildings")
    assert scan.note == "Ridge Points"
    assert bpy.ops.ridge.new_building() == {"FINISHED"}
    new = lists.current("buildings")
    assert {i.note for i in lists.items("buildings")} == {"Ridge Points", "made here"}
    wall = next(
        o for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART and o["ridge_part"] == "building"
    )
    bpy.ops.object.select_all(action="DESELECT")
    wall.select_set(True)
    first = str(wall["ridge_parts"]).split(",")[0]
    assert bpy.ops.ridge.structure_add() == {"FINISHED"}  # (a Ridge Points building drawn as one: all its parts)
    el = s.project.model.by_guid(first)
    assert structures.building_of(el).GlobalId == new
    drawn = {o.get("ridge_building") for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART}
    assert new in drawn
    lists.set_shown("buildings", new, False)
    assert lists.shown("buildings", new) is False and structures.hidden(s.project.model.by_guid(new))
    assert new not in {o.get("ridge_building") for o in bpy.data.objects if o.get("ridge_kind") == scan_view.PART}
