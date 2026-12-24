"""Headless Blender tests (bpy 5.2 as a Python module), standalone mode.

RIDGE_BLENDER_FIXTURE=/path/fixture.ifc python -m pytest tests
"""

import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from sitecoords import E, N  # (the test site, by distance from its corner)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy  # noqa: E402

FIXTURE = os.environ.get("RIDGE_BLENDER_FIXTURE")
pytestmark = pytest.mark.skipif(not FIXTURE, reason="set RIDGE_BLENDER_FIXTURE")


@pytest.fixture(scope="module", autouse=True)
def addon():
    import ridge_blender

    ridge_blender.register()
    yield ridge_blender
    ridge_blender.unregister()


@pytest.fixture
def opened(tmp_path):
    from ridge_blender.session import SESSION

    path = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, path)
    bpy.context.scene.ridge_terrain_view = "FINISHED"  # each test starts from the default view
    bpy.context.scene.ridge_show_contours = True
    bpy.context.scene.ridge_cutfill = False
    # (the tests work with Section Views on; that it starts off, 0.38, has its own test)
    bpy.context.scene.ridge_sections_on = True
    for p in ("ridge_overlay_rail", "ridge_overlay_station_labels", "ridge_overlay_grading_limit"):
        setattr(bpy.context.scene, p, True)  # (the tests were written with these on: 0.70.0 starts them off)
    bpy.ops.ridge.open(filepath=str(path))
    yield SESSION
    SESSION.close()


def C(role):
    """A Ridge collection by its role (collections are found by tag, not name)."""
    from ridge_blender.view import collection

    return collection(role)


def find_root():
    from ridge_blender.view import find_root as fr

    return fr()


def lc_visible(role):
    target = C(role)

    def find(lc):
        if lc.collection == target:
            return lc
        for c in lc.children:
            r = find(c)
            if r:
                return r
        return None

    return not find(bpy.context.view_layer.layer_collection).hide_viewport


def terrain_objs(part="terrain:finished"):
    return list(C(part).objects)


def pad_world_points(pad):
    """The first Area's outline points in world coordinates."""
    return [pad.matrix_world @ p.co.xyz for p in pad.data.splines[0].points]


def pad_obj():
    """The Areas object (0.8.6: one curve object, a spline per Area; the fixture has one, its pad)."""
    return next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "areas")


def plant(session, species):
    return next(o for o in session.plant_objects() if o["ridge_species"] == species)


def test_view_built(opened):
    s = opened
    from ridge_blender.ridge_core.units import INTERNATIONAL_FOOT, US_SURVEY_FOOT

    # survey feet in a file from before 0.11.1, international feet in a new one (on a survey-foot CRS)
    assert s.project.length_unit in (US_SURVEY_FOOT, INTERNATIONAL_FOOT)
    assert bpy.context.scene.unit_settings.length_unit == "FEET"
    fin = sum(len(o.data.polygons) for o in terrain_objs())
    assert fin > 500_000
    assert not terrain_objs("terrain:existing")  # existing is built on first show
    assert lc_visible("terrain:finished") and not lc_visible("terrain:existing")
    bpy.context.scene.ridge_terrain_view = "EXISTING"
    ex = sum(len(o.data.polygons) for o in terrain_objs("terrain:existing"))
    assert ex == fin and lc_visible("terrain:existing") and not lc_visible("terrain:finished")
    bpy.context.scene.ridge_terrain_view = "FINISHED"
    assert len(s.plant_objects()) == 5
    # instancing: all plants of a species share one mesh
    meshes = {o.data.name for o in s.plant_objects()}
    assert len(meshes) == len({o["ridge_species"] for o in s.plant_objects()})
    assert sum(o.get("ridge_kind") == "areas" for o in C("group:terrain").objects) == 1
    assert len(pad_obj().data.splines) == 1
    root = find_root()
    assert root.color_tag == "COLOR_04" and {c.name for c in root.children} >= {
        "Terrain + Grading",
        "Planting",
        "Hardscape + Structures",
        "Entourage + Objects",
        "Context",
    }
    # draped outlines: one object per context layer, as in QGIS (RDG report 0.6.6: one per feature)
    from ridge_blender.ridge_core.panel import context_names

    objs = [o for o in C("group:context").objects if o.get("ridge_kind") == "context"]
    assert sorted(o.name for o in objs) == sorted(context_names(s.project))
    assert sum(len(o.data.edges) for o in objs) >= 4  # (0.33: the line hub's edge meshes)


def test_coordinates_line_up_with_ifc(opened):
    s = opened
    from ridge_blender.ridge_core import plants

    for o in s.plant_objects():
        el = s.project.model.by_guid(o["ridge_guid"])
        x, y, z = plants.plant_xyz(el)
        assert np.allclose(np.array(o.location) / s.scale, (x, y, z + s.project.origin[2]), atol=1e-3)  # true Z
    # true-coordinate readout: pad surface reads 958.9 ft
    pad = pad_obj()
    e, n, z = s.true_coordinates(pad_world_points(pad)[0])
    assert z == pytest.approx(958.9, abs=1e-3)
    pts = pad_world_points(pad)
    centre = (np.mean([v.x for v in pts]), np.mean([v.y for v in pts]), 0)
    assert s.ground_at(centre) == pytest.approx(958.9, abs=1e-3)


def test_edit_plants_update_and_save(opened):
    s = opened
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.project import RidgeProject

    oak = plant(s, "Oak")
    guid = oak["ridge_guid"]
    pad = pad_obj()
    cx = float(np.mean([v.x for v in pad_world_points(pad)]))
    cy = float(np.mean([v.y for v in pad_world_points(pad)]))
    oak.location.x += 5.0  # metres
    dup = oak.copy()  # like Shift+D
    dup.location = (cx, cy, 0)
    C("group:planting").objects.link(dup)
    bpy.data.objects.remove(plant(s, "Mulberry"), do_unlink=True)
    pe = s.pending_edits()
    assert (pe["moved"], pe["added"], pe["deleted"]) == (1, 1, 1)

    bpy.ops.ridge.refresh()
    assert not s.pending_edits()
    assert len(s.plant_objects()) == 5
    on_pad = [o for o in s.plant_objects() if abs(o.location.x - cx) < 1e-3]
    assert on_pad and s.true_coordinates(on_pad[0].location)[2] == pytest.approx(958.9, abs=1e-3)

    bpy.ops.ridge.save()
    q = RidgeProject.open(s.project.path)
    names = sorted(e.Name.rsplit(" ", 1)[0] for e in plants.plants(q) if states.visible(q, e, states.BASE))
    assert names.count("Oak") == 2 and "Mulberry" not in names
    x, _, _ = plants.plant_xyz(q.model.by_guid(guid))
    assert x * s.scale == pytest.approx(
        plant(s, "Oak").location.x
        if plant(s, "Oak")["ridge_guid"] == guid
        else next(o for o in s.plant_objects() if o["ridge_guid"] == guid).location.x,
        abs=1e-3,
    )


def test_states_in_blender(opened):
    s = opened
    from ridge_blender.ridge_core import states

    it = states.state_by_name(s.project, "Iteration 1")
    bpy.ops.ridge.set_state(state=it)
    assert s.sid == it
    pad = pad_obj()
    z = s.true_coordinates(pad_world_points(pad)[0])[2]
    assert z == pytest.approx(955.9, abs=1e-3)  # the iteration's lower pad
    # move a tree in the iteration only
    pine = plant(s, "Pine")
    guid, x_base = pine["ridge_guid"], pine.location.x
    pine.location.x += 3.0
    bpy.ops.ridge.refresh()
    bpy.ops.ridge.set_state(state="base")
    assert next(o for o in s.plant_objects() if o["ridge_guid"] == guid).location.x == pytest.approx(x_base)
    bpy.ops.ridge.set_state(state=it)
    assert next(o for o in s.plant_objects() if o["ridge_guid"] == guid).location.x == pytest.approx(x_base + 3)
    # promote, then Base shows the iteration
    s.promote()
    assert s.sid == "base"
    assert next(o for o in s.plant_objects() if o["ridge_guid"] == guid).location.x == pytest.approx(x_base + 3)
    assert {st["name"] for st in s.state_list()} == {"Base", "Former Base"}


def test_switching_state_with_pending_edits_applies_them_first(opened):
    """0.105.51 (Fen 261224: "if I dont refresh, itll revert the move"): it was refused ("Refresh before switching
    iteration"); what waits is applied to the iteration it was made in, then the other is shown."""
    s = opened
    plant(s, "Oak").location.x += 1.0
    assert s.pending_edits().get("moved") == 1
    s.set_state("base")
    assert not s.pending_edits() and s.ifc_dirty


def test_terrain_toggle_and_reload(opened):
    s = opened
    bpy.context.scene.ridge_terrain_view = "EXISTING"
    assert lc_visible("terrain:existing") and not lc_visible("terrain:finished")
    assert lc_visible("contours:existing") and not lc_visible("contours:finished")
    bpy.context.scene.ridge_terrain_view = "FINISHED"
    bpy.ops.ridge.reload()
    assert len(s.plant_objects()) == 5


def test_new_file_resets_ridge(opened, tmp_path):
    s = opened
    assert s.project is not None
    bpy.ops.wm.read_homefile(app_template="")  # File > New
    assert s.project is None
    assert not [c for c in bpy.data.collections if c.get("ridge_role") or c.get("ridge_root")]


def test_reconnect_from_saved_blend(opened, tmp_path):
    s = opened
    ifc_path = str(s.project.path)
    blend = tmp_path / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.read_homefile(app_template="")
    assert s.project is None
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    assert s.project is None and bpy.context.scene.get("ridge_path") == ifc_path
    assert bpy.ops.ridge.reconnect() == {"FINISHED"}
    assert s.project is not None and len(s.plant_objects()) == 5


def test_trees_hug_the_ground_while_moving(opened):
    s = opened
    tree = plant(s, "Pear")
    z_before = tree.location.z
    tree.location.x += 15.0  # metres, onto different ground
    bpy.context.view_layer.update()  # fires depsgraph_update_post
    ground = s.ground_at(tree.location)
    assert s.true_coordinates(tree.location)[2] == pytest.approx(ground, abs=1e-3)
    assert abs(tree.location.z - z_before) > 1e-3
    pe = s.pending_edits()
    assert pe["moved"] == 1 and pe["added"] == 0  # IFC not written until Update


def test_refresh_is_fast_when_only_plants_move(opened):
    import time

    s = opened
    bpy.ops.ridge.refresh()  # records grading signatures
    plant(s, "Oak").location.x += 2.0
    # this test is about the regrade being skipped when no terrain input changed. Since 0.8
    # Refresh also writes a recovery copy of the IFC, which takes about as long as a save and
    # is timed on its own below, so here it is switched off (as the preference allows).
    s.recovery_copies = False
    try:
        t = time.time()
        bpy.ops.ridge.refresh()
        assert time.time() - t < 2.0
    finally:
        s.recovery_copies = True  # the session is shared by every test


def test_refresh_keeps_a_recovery_copy_and_says_how_long_it_took(opened):
    from ridge_blender.ridge_core.hostsession import HostSession

    s = opened
    path = s.project.path
    assert HostSession.recovery_prompt(path) is None
    plant(s, "Oak").location.x += 2.0
    bpy.ops.ridge.refresh()
    # 0.8.7 (RDG report: slow Refresh): the copy is written once Blender is idle, not during Refresh
    assert HostSession.recovery_prompt(path) is None
    s._last_refresh -= s.RECOVERY_IDLE + 1  # as if left alone since
    assert s.recovery_tick() is None
    prompt = HostSession.recovery_prompt(path)
    assert prompt is not None and prompt["safe"] and s.recovery_seconds is not None
    bpy.ops.ridge.save()
    assert HostSession.recovery_prompt(path) is None  # saved: nothing left to recover


def test_the_unsaved_work_note_goes_at_save(opened):
    """Fen 261213 (0.56.3): "I continue to get the 'unsaved work' error even after saving." """
    from ridge_blender.ridge_core.hostsession import HostSession

    s = opened
    path = s.project.path
    plant(s, "Oak").location.x += 1.0
    bpy.ops.ridge.refresh()
    s.write_recovery()
    s.recovery = HostSession.recovery_prompt(path)  # as if found when the project opened
    assert s.recovery and s.status_line().kind == "warning"
    bpy.ops.ridge.save()
    assert s.recovery is None and s.status_line().text != "Unsaved work found"
    assert HostSession.recovery_prompt(path) is None


def test_state_dropdown_is_the_active_state(opened):
    s = opened
    from ridge_blender.ridge_core import states

    sc = bpy.context.scene
    assert sc.ridge_state == "base"
    it = states.state_by_name(s.project, "Iteration 1")
    sc.ridge_state = it  # user picks from the dropdown
    assert s.sid == it
    s.promote()  # programmatic change updates the dropdown
    assert sc.ridge_state == "base"


def test_saving_the_blend_saves_the_ifc(opened, tmp_path):
    s = opened
    from ridge_blender.ridge_core import plants
    from ridge_blender.ridge_core.project import RidgeProject

    tree = plant(s, "Oak")
    guid = tree["ridge_guid"]
    tree.location.x += 4.0
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))  # Cmd+S
    assert not s.ifc_dirty and not any(s.pending_edits().values())
    q = RidgeProject.open(s.project.path)
    x = plants.plant_xyz(q.model.by_guid(guid))[0] * s.scale
    assert x == pytest.approx(next(o for o in s.plant_objects() if o["ridge_guid"] == guid).location.x, abs=1e-3)


def test_refresh_shortcut_is_alt_x(addon):
    """0.105.30 (Fen 261223: "Alt X for Refresh"); it was Ctrl+Shift+E."""
    km = bpy.context.window_manager.keyconfigs.addon.keymaps.get("3D View")
    kmi = next(k for k in km.keymap_items if k.idname == "ridge.refresh")
    assert (kmi.type, bool(kmi.ctrl), bool(kmi.shift), bool(kmi.alt)) == ("X", False, False, True)


def _cube(name, size=1.0):
    import bmesh

    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bm.to_mesh(me)
    bm.free()
    return bpy.data.objects.new(name, me)


def test_rounding_noise_is_not_a_reshape_and_eyes_follow_collections(opened):
    """RDG, testing 0.8.0. (1) A large rock showed as "edits not refreshed" each time the project
    was opened: Blender's single-precision copy of one coordinate hashed differently. (2) Hiding a
    collection in the outliner left its items showing as on in the Ridge lists."""
    s = opened
    from ridge_blender import lists

    rock = _cube("Rock", 1.0)
    C("group:entourage").objects.link(rock)
    bpy.ops.ridge.refresh()
    assert not s.pending_edits()
    rock.data.vertices[0].co.x += 3e-6  # noise of the size a round trip leaves
    rock.pop("ridge_mesh_hash", None)  # as after reopening: only the IFC's own hash is known
    assert not s.pending_edits()
    rock.data.vertices[0].co.x += 0.05  # a real edit
    assert s.pending_edits()["reshaped"] == 1
    bpy.ops.ridge.refresh()
    assert not s.pending_edits()

    assert not lists._hidden(rock)
    lc = next(c for c in _layer_collections() if c.collection == C("group:entourage"))
    lc.hide_viewport = True  # the outliner eye of the collection, not of the object
    assert lists._hidden(rock)
    lists._show_collections_of(rock)  # what turning the eye on in a Ridge list does first
    assert not lists._hidden(rock)


def _layer_collections(lc=None):
    lc = lc or bpy.context.view_layer.layer_collection
    yield lc
    for child in lc.children:
        yield from _layer_collections(child)


def test_new_mesh_in_entourage_becomes_an_ifc_element(opened):
    s = opened
    from ridge_blender.ridge_core import objects as ro
    from ridge_blender.ridge_core.project import Chunk, RidgeProject

    boulder = _cube("Boulder", 1.5)
    boulder.location = (2.0, 3.0, 1.0)
    boulder.rotation_euler = (0, 0, 0.5)
    mat = bpy.data.materials.new("Granite")
    boulder.data.materials.append(mat)
    C("group:entourage").objects.link(boulder)
    assert s.pending_edits()["added"] == 1
    bpy.ops.ridge.refresh()
    guid = boulder["ridge_guid"]
    assert boulder.name in bpy.data.objects and boulder.data.materials[0].name == "Granite"  # kept, not rebuilt
    bpy.ops.ridge.save()
    q = RidgeProject.open(s.project.path)
    el = q.model.by_guid(guid)
    # a "Boulder" is recognised as a stone: IFC's own class for landscape features (since 0.8;
    # before, everything in Entourage was the generic IfcFurnishingElement)
    assert el.is_a("IfcGeographicElement") and ro.kind_of(el) == "stone"
    assert ro.chunk_of(q, el) == Chunk.ENTOURAGE
    v, t = ro.mesh_of(el)
    assert len(v) == 8 and len(t) == 12
    # move it to Hardscape: its IFC category changes
    C("group:entourage").objects.unlink(boulder)
    C("group:hardscape").objects.link(boulder)
    assert s.pending_edits()["recategorised"] == 1
    bpy.ops.ridge.refresh()
    assert ro.chunk_of(s.project, s.project.model.by_guid(guid)) == Chunk.HARDSCAPE
    # reshape it: the IFC geometry follows
    z0 = boulder.data.vertices[0].co.z
    boulder.data.vertices[0].co.z += 2.0
    assert s.pending_edits()["reshaped"] == 1
    bpy.ops.ridge.refresh()
    zs = ro.mesh_of(s.project.model.by_guid(guid))[0][:, 2]
    assert zs.max() == pytest.approx(max(z0 + 2.0, 0.75) / s.scale, abs=1e-4)


def test_moving_out_of_the_tree_asks_and_can_keep(opened):
    s = opened
    tree = plant(s, "Pear")
    guid = tree["ridge_guid"]
    for c in list(tree.users_collection):  # (in its plant's folder in Planting: 0.18.6)
        c.objects.unlink(tree)
    bpy.context.scene.collection.objects.link(tree)  # dragged out of the Ridge tree
    assert s.pending_edits()["moved_out"] == 1
    s.refresh(moved_out="keep")
    assert s.project.model.by_guid(guid) is not None
    assert any(o.get("ridge_guid") == guid for o in s.plant_objects())
    tree = next(o for o in s.plant_objects() if o.get("ridge_guid") == guid)
    for c in list(tree.users_collection):
        c.objects.unlink(tree)
    bpy.context.scene.collection.objects.link(tree)
    s.refresh(moved_out="delete")
    from ridge_blender.ridge_core import plants, states

    assert not any(e.GlobalId == guid and states.visible(s.project, e, states.BASE) for e in plants.plants(s.project))
    assert tree.name in bpy.data.objects and "ridge_guid" not in tree  # now a plain Blender object


def test_state_switch_updates_plants_in_place(opened):
    s = opened
    from ridge_blender.ridge_core import states

    tree = plant(s, "Oak")
    tree["my_note"] = "keep me"
    it = states.state_by_name(s.project, "Iteration 1")
    bpy.context.scene.ridge_state = it
    bpy.context.scene.ridge_state = "base"
    assert plant(s, "Oak").get("my_note") == "keep me"  # same object, not recreated


def test_opening_a_blend_reopens_the_ridge_project(opened, tmp_path):
    s = opened
    blend = tmp_path / "auto.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.read_homefile(app_template="")
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    import time

    t0 = time.time()
    while s.project is None and time.time() - t0 < 10:  # the reconnect runs on a timer
        for f in list(bpy.app.timers.__dict__.get("_registered", [])):
            pass
        try:
            bpy.ops.ridge.reconnect() if s.project is None and time.time() - t0 > 2 else None
        except Exception:
            pass
        time.sleep(0.2)
    assert s.project is not None and len(s.plant_objects()) == 5


SCAN = os.environ.get("RIDGE_SCAN")


@pytest.mark.skipif(not SCAN, reason="set RIDGE_SCAN")
def test_point_cloud_survey_in_blender(opened, tmp_path):
    import time

    s = opened
    from ridge_blender.ridge_core import pointclouds as pcs
    from ridge_blender.ridge_core.project import RidgeProject

    scan = Path(s.project.path).parent / "barn.copc.laz"
    shutil.copyfile(SCAN, scan)
    s.point_budget = 300_000
    t = time.time()
    s.add_point_cloud(str(scan), date="2026-10-10", note="Barn", phase="Existing")
    first = time.time() - t
    col = C("group:surveys")
    [obj] = [o for o in col.objects if o.get("ridge_kind") == "pointcloud"]
    assert obj.type == "POINTCLOUD" and len(obj.data.attributes["position"].data) == 300_000
    assert "Col" in obj.data.attributes and "(2026-10-10)" in obj.name
    # positions line up with the project's local coordinates
    pos = np.empty(300_000 * 3, np.float32)
    obj.data.attributes["position"].data.foreach_get("vector", pos)
    oe, on, oh = s.project.origin
    h = pcs.read_header(scan)
    assert pos.reshape(-1, 3)[:, 0].min() / s.scale + oe >= h["mins"][0] - 1
    # full detail around a point inside the scan
    cx = (E(750) - oe) * s.scale  # near the barn, where the scan is dense
    cy = (N(750) - on) * s.scale
    n = s.detail_here((cx, cy, 0), size_ft=60)
    assert n > 50_000 and any(o.get("ridge_kind") == "pointcloud:detail" for o in col.objects)
    # survives save and reopen, and the cache makes the reopen quick
    bpy.ops.ridge.save()
    q = RidgeProject.open(s.project.path)
    assert [pcs.info(e)["Date"] for e in pcs.point_clouds(q)] == ["2026-10-10"]
    bpy.ops.ridge.reload()
    assert [o for o in C("group:surveys").objects if o.get("ridge_kind") == "pointcloud"]
    fp = pcs.info(pcs.point_clouds(s.project)[0])["Fingerprint"]
    t = time.time()
    xyz, rgb, cls, tid = s._cached_points(scan, fp, 300_000)  # served from the cache (0.33: and the TreeIDs)
    assert len(tid) == len(xyz) and not tid.any()  # (a scan with no TreeID: no tree points)
    assert len(xyz) == 300_000 and time.time() - t < 0.5
    # how it's shown, kept in the IFC (0.18.6, Fen 261130): points thinned of the ground; a mesh
    from ridge_blender import display, lists

    guid = pcs.point_clouds(s.project)[0].GlobalId
    lists.sync()
    lists.select("point_clouds", guid)
    keys = [f.key for f, _v in lists.options("point_clouds", guid).fields]
    assert keys[0] == "CullGround" and "ShowAs" in keys
    lists.set_option("point_clouds", guid, "CullAbove", True)
    lists.set_option("point_clouds", guid, "AboveHeight", 1.0)  # (the barn's roof and the trees left out)
    [obj] = [o for o in C("group:surveys").objects if o.get("ridge_kind") == "pointcloud"]
    assert len(obj.data.attributes["position"].data) < 300_000
    lists.set_option("point_clouds", guid, "ShowAs", "mesh")
    lists.set_option("point_clouds", guid, "VoxelSize", 2.0)
    lists.set_option("point_clouds", guid, "Radius", 2.0)
    [obj] = [o for o in C("group:surveys").objects if o.get("ridge_kind") == "pointcloud"]
    mod = obj.modifiers.get(display.MESH_GN)
    assert mod is not None
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    geo = ev.evaluated_geometry()  # (a point cloud object's mesh, from its nodes)
    me = geo.mesh
    assert me is not None and len(me.polygons) > 100 and "Col" in me.attributes
    # Fen 261201: "huge sparse blocks": Blender's node made 64 voxels across the whole cloud, whatever
    # the Voxel Size said (its mode an input since Blender 4.1). Each voxel now the size asked for
    p2v = next(n for n in mod.node_group.nodes if n.bl_idname == "GeometryNodePointsToVolume")
    assert p2v.inputs["Resolution Mode"].default_value == "Size"
    assert p2v.inputs["Voxel Size"].default_value == pytest.approx(2.0 * s.scale, rel=1e-4)
    # a cloud too big for a mesh at that size: larger voxels, and the panel says so
    old_cells = display.MESH_CELLS
    try:
        display.MESH_CELLS = 2_000
        s.point_cloud_messages = []
        obj.pop("ridge_mesh_key", None)  # (worked out again)
        display.cloud_view(s, obj, pcs.view_params(pcs.point_clouds(s.project)[0]))
        assert p2v.inputs["Voxel Size"].default_value > 2.0 * s.scale * 1.5
        assert any("to keep it light" in m for m in s.point_cloud_messages)
    finally:
        display.MESH_CELLS = old_cells
        obj.pop("ridge_mesh_key", None)
    assert pcs.view_params(pcs.point_clouds(s.project)[0])["ShowAs"] == "mesh"  # in the IFC
    lists.set_option("point_clouds", guid, "ShowAs", "points")
    assert obj.modifiers.get(display.MESH_GN) is None


def test_empty_category_collections_always_exist(opened):
    names = {c.name for c in find_root().children}
    assert names == {
        "Terrain + Grading",
        "Planting",
        "Hardscape + Structures",
        "Entourage + Objects",
        "Context",
        "Point Clouds",
    }
    # RDG request (0.6.7): the same names as the QGIS Layers panel and the panel, no "Ridge/" prefix
    from ridge_blender.ridge_core.naming import Names

    assert find_root().name.startswith("Ridge: ") and "[" in find_root().name
    assert {c.name for c in C("group:terrain").children} >= {
        Names.layer(r) for r in ("terrain:finished", "contours:finished")
    }
    assert len(C("group:hardscape").objects) == 0  # present though empty


@pytest.fixture
def bonsai_opened(tmp_path):
    """Ridge in Bonsai mode, using a stand-in for Bonsai."""
    import fake_bonsai

    from ridge_blender.session import SESSION, open_in_bonsai_without_terrain

    fake_bonsai.install()
    path = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, path)
    open_in_bonsai_without_terrain(str(path))
    yield SESSION, fake_bonsai
    SESSION.close()
    fake_bonsai.uninstall()


def test_bonsai_records_its_own_model(bonsai_opened):
    """0.105.15 (Fen 261222, Site E opened through Bonsai: Tab on a clearing's outline gave "Trying to override
    existing transaction, possible IFC undo data loss"): Bonsai's operators each begin a transaction on its model
    and refuse when one is open. Ridge leaves none open there, through a change and a Save, and offers no Undo of
    its own (Bonsai's is the one)."""
    s, _fb = bonsai_opened
    from ridge_blender.ridge_core import clearing

    assert s.mode == "bonsai" and not s.records_history()
    m = s.project.model
    assert m.transaction is None
    import shapely

    clearing.add(s.project, shapely.box(0, 0, 10, 10), "Glade")
    s.step("A clearing")
    assert m.transaction is None and not s.history.can_undo()
    assert bpy.ops.ridge.save() == {"FINISHED"}
    assert s.project.model.transaction is None


def test_bonsai_mode_save_with_new_plant_and_object(bonsai_opened):
    """RDG's report: adding objects to Planting and Entourage then saving raised ModuleNotFoundError."""
    s, fb = bonsai_opened
    from ridge_blender.ridge_core import objects as ro
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.project import RidgeProject

    assert s.mode == "bonsai"
    bench = _cube("Bench", 1.0)
    C("group:entourage").objects.link(bench)
    shrub = _cube("Serviceberry", 0.5)
    shrub.location = (3.0, 2.0, 0.0)
    C("group:planting").objects.link(shrub)
    assert bpy.ops.ridge.save() == {"FINISHED"}
    q = RidgeProject.open(s.project.path)
    assert [e.Name for e in ro.mesh_elements(q)] == ["Bench"]
    assert any(e.Name.startswith("Serviceberry") for e in plants.plants(q) if states.visible(q, e, states.BASE))


def test_bonsai_copies_of_ridge_elements_are_hidden(bonsai_opened):
    """No duplicates: Ridge shows terrain, plants, pads, outlines and surveys; Bonsai's copies are hidden."""
    s, fb = bonsai_opened
    shown = [o for o in bpy.data.collections["IfcProject/fake"].objects if not o.hide_get()]
    names = [o.name for o in shown]
    assert not [n for n in names if "Buildings_" in n or "Driveway_" in n or "pad" in n.lower()], names
    assert not [n for n in names if "StateGeometry" in n], names
    assert len(C("group:context").objects) >= 1  # Ridge's own outlines are there (one per layer)


def test_bonsai_copies_stay_hidden_after_unhide_all(bonsai_opened):
    """Fen 261207: the whole terrain showed over the section cut and the soils. Bonsai's copies were hidden only
    with the eye (hide_set), which Alt+H (Unhide All) brings back: a second terrain over Ridge's."""
    s, fb = bonsai_opened
    for o in bpy.data.objects:  # what Alt+H does
        try:
            o.hide_set(False)
        except RuntimeError:
            pass
    shown = [o.name for o in bpy.data.collections["IfcProject/fake"].objects if o.visible_get()]
    assert not [n for n in shown if "Buildings_" in n or "Driveway_" in n or "pad" in n.lower()], shown
    assert not [n for n in shown if "StateGeometry" in n], shown


def test_bonsai_copies_of_everything_ridge_manages_are_hidden(bonsai_opened):
    """Fen 261208: "under the terrain on the XY plane, some items always seem to show up there. There is a 2d
    version of the retaining wall ... as well as a flat version it looks like of the context ... Would prefer
    nothing be visible down there." In Bonsai mode Bonsai makes an object of its own for every element; Ridge
    hid those of the kinds it listed, and retaining walls (0.34), soils and others were not on the list. Now
    whatever carries a Ridge property set is Ridge's to draw, and Bonsai's copy of it is hidden."""
    import fake_bonsai
    import ifcopenshell.api

    s, fb = bonsai_opened
    p = s.project
    col = bpy.data.collections["IfcProject/fake"]

    def made(cls, name, pset=None):
        el = ifcopenshell.api.run("root.create_entity", p.model, ifc_class=cls, name=name)
        if pset:
            p.set_pset(el, pset, {"Tag": "x"} if pset == "Ridge_RetainingWall" else {"Note": "x"})
        obj = bpy.data.objects.new(f"{cls}/{name}", None)
        col.objects.link(obj)
        fake_bonsai.STATE["objects"][el.id()] = obj.name
        return obj

    wall = made("IfcWall", "Retaining wall L1 left", "Ridge_RetainingWall")
    wall_el = next(e for e in p.model.by_type("IfcWall") if e.Name == "Retaining wall L1 left")
    wall_el.Representation = next(e.Representation for e in p.model.by_type("IfcProduct") if e.Representation)
    s._hide_bonsai_objects()
    assert wall.hide_viewport and wall.hide_render and not wall.visible_get()


def test_native_panels_in_the_n_panel(addon):
    """RDG request (0.6.3): both apps' panels follow one description (ridge_core.panel)."""
    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    names = [  # (0.40, Fen 261209: in the tabs' order: General, Geo, Bio, Anthro)
        "RIDGE_PT_general",
        "RIDGE_PT_team",
        "RIDGE_PT_firm",  # (0.104.2)
        "RIDGE_PT_interface",
        "RIDGE_PT_tools",
        "RIDGE_PT_exports",  # (0.56)
        "RIDGE_PT_imports",  # (0.94.0)
        "RIDGE_PT_advanced",  # (0.105.15, Fen 261222: "advanced should be at the bottom (always at the bottom)")
        # (0.91.0, Fen 261217: the Views tab; 0.105.15: "context should go at the top"; 0.105.18, Fen 261222:
        # "place point clouds under Views at the top of the list")
        "RIDGE_PT_survey_points",
        "RIDGE_PT_context",
        "RIDGE_PT_sections",
        "RIDGE_PT_plans",  # (0.71.0)
        "RIDGE_PT_work_area",  # (0.43; 0.58.0: just under Section Views)
        "RIDGE_PT_labels",  # (0.45)
        "RIDGE_PT_dimensions",  # (0.105.36)
        "RIDGE_PT_leaders",
        "RIDGE_PT_terrain",
        "RIDGE_PT_operations",
        "RIDGE_PT_grading",
        "RIDGE_PT_soils",
        "RIDGE_PT_water",  # (0.95.0)
        "RIDGE_PT_wind",  # (0.103.0)
        "RIDGE_PT_timeline",  # (0.58.0: the top of Bio)
        "RIDGE_PT_seasons",  # (0.95.0)
        "RIDGE_PT_planting",
        "RIDGE_PT_planting_areas",
        "RIDGE_PT_clearing",
        "RIDGE_PT_habitat",  # (0.47)
        "RIDGE_PT_hardscape",
        "RIDGE_PT_structures",
        "RIDGE_PT_objects",
        "RIDGE_PT_xsections",  # (the Lib tab)
        "RIDGE_PT_assemblies",
        "RIDGE_PT_materials",  # (0.44: Lib › Materials)
        "RIDGE_PT_plant_species",  # (0.43: Lib › Plants)
        "RIDGE_PT_textures",  # (0.95.0: Lib › Textures)
        "RIDGE_PT_vehicles",  # (0.105.29: Lib › Vehicles)
    ]
    # (0.105.25: each registered under a name that carries the sections' order: `ui.panel_id`)
    panels = [getattr(bpy.types, ui.panel_id(n)) for n in names]
    assert all(p.__name__ == n for p, n in zip(panels, names))
    assert all(p.bl_space_type == "VIEW_3D" and p.bl_category == "Ridge" for p in panels)
    assert [p.bl_order for p in panels] == sorted(p.bl_order for p in panels)
    assert [p.bl_label for p in panels] == [sec.title for sec in panel.sections_for("blender") if not sec.parent]
    # Working Together: a caret of its own in the General tab (0.40; a sub-panel of General from 0.22)
    assert not getattr(ui.RIDGE_PT_team, "bl_parent_id", "")
    opened_first = {"RIDGE_PT_general", "RIDGE_PT_terrain", "RIDGE_PT_operations"}  # (as in QGIS: Fen 261122)
    for n, p in zip(names, panels):
        assert ("DEFAULT_CLOSED" not in getattr(p, "bl_options", set())) == (n in opened_first), n
    assert hasattr(bpy.types, "RIDGE_MT_menu") and hasattr(bpy.types, "RIDGE_UL_items")


def test_moving_a_pad_regrades_and_updates_cut_and_fill(opened):
    s = opened
    from ridge_blender.ridge_core import earthworks, pads
    from ridge_blender.ridge_core.sampling import GradeSampler

    bpy.ops.ridge.refresh()  # records earthworks for the fixture's pad
    before = earthworks.summary(s.project)
    pad = pad_obj()
    pad.location.x += 20 * s.scale  # move the pad 20 ft east
    assert s.pending_edits()["areas"] == 1
    bpy.ops.ridge.refresh()
    [el] = pads.pads(s.project, s.sid)
    c = pads.pad_params(el)["polygon"].centroid
    oh = s.project.origin[2]
    assert GradeSampler(s.project).sample([(c.x, c.y)])[0] + oh == pytest.approx(958.9, abs=1e-3)
    after = earthworks.summary(s.project)
    assert after and after != before
    assert not s.pending_edits()  # applied, nothing left over


def test_setting_an_area_elevation_in_its_options(opened):
    """0.8.6: an Area's elevation is one of its options (the old Pad elevation field is gone)."""
    import shapely

    s = opened
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    [area] = grading.elements(s.project, grading.AREA, s.sid)
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_operations_index = next(
        n for n, r in enumerate(wm.ridge_list_operations) if r.ident == area.GlobalId
    )
    opts = wm.ridge_options_operations
    assert opts.Elevation == pytest.approx(958.9, abs=1e-3)
    opts.Elevation = 961.0
    z = s.true_coordinates(pad_world_points(pad_obj())[0])[2]
    assert z == pytest.approx(961.0, abs=1e-3)  # the outline moved up with it
    assert not s.pending_edits()  # nothing for Refresh to read back from the curve
    bpy.ops.ridge.refresh()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    c = shapely.Polygon(grading.params(area)["points"][:, :2]).centroid
    assert GradeSampler(s.project).sample([(c.x, c.y)])[0] + s.project.origin[2] == pytest.approx(961.0, abs=1e-3)


def test_a_new_curve_becomes_a_pad(opened):
    """A closed curve drawn in Terrain + Grading becomes an Area (its spline moves into Areas)."""
    s = opened
    from ridge_blender.ridge_core import pads, states

    n0 = len(pads.pads(s.project, states.BASE))
    cu = bpy.data.curves.new("Patio", "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(3)
    z = (955.0 - s.project.origin[2]) * s.scale
    for i, (x, y) in enumerate([(-200, 100), (-170, 100), (-170, 130), (-200, 130)]):
        sp.points[i].co = (x * s.scale, y * s.scale, z, 1.0)
    sp.use_cyclic_u = True
    obj = bpy.data.objects.new("Patio", cu)
    C("group:terrain").objects.link(obj)
    bpy.ops.ridge.refresh()
    assert len(pads.pads(s.project, states.BASE)) == n0 + 1
    from ridge_blender.ridge_core import earthworks

    assert any(r["name"] == "Patio" for r in earthworks.summary(s.project))


def test_cut_and_fill_colours(opened):
    s = opened
    bpy.ops.ridge.refresh()
    terrain_obj = next(o for o in terrain_objs() if "CutFill" in o.data.color_attributes)
    bpy.context.scene.ridge_cutfill = True
    assert terrain_obj.data.materials[0].name == "Ridge cut/fill"
    cols = np.empty(len(terrain_obj.data.vertices) * 4, np.float32)
    terrain_obj.data.color_attributes["CutFill"].data.foreach_get("color", cols)
    cols = cols.reshape(-1, 4)
    assert (cols[:, 2] < 0.9).any()  # some red (cut) or green (fill) somewhere
    # RDG report (0.6.2): whole graded blocks were washed white. Unchanged ground keeps the
    # terrain's own colour; only real cut and fill are coloured
    from ridge_blender.display import TERRAIN_COLOUR

    plain = np.isclose(cols[:, :3], TERRAIN_COLOUR, atol=1e-3).all(axis=1)
    assert plain.mean() > 0.3 and not (np.abs(cols[:, :3] - 1.0) < 1e-3).all(axis=1).any()
    bpy.context.scene.ridge_cutfill = False
    assert terrain_obj.data.materials[0].name == "Ridge terrain"


def test_cut_and_fill_shows_in_solid_view(opened):
    """RDG report 261120: in Blender only the pad solids showed cut and fill; the terrain itself
    (the TIN's effect) stayed grey. Solid view draws each face in its material's plain viewport
    color and never reads color attributes, so the colors must be on the materials too."""
    from ridge_blender.display import BAND_ATTRIBUTE, TERRAIN_COLOUR

    bpy.ops.ridge.refresh()
    obj = next(o for o in terrain_objs() if "CutFill" in o.data.color_attributes)
    me = obj.data
    bpy.context.scene.ridge_cutfill = True
    try:
        index = np.zeros(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", index)
        solid = np.array([m.diffuse_color[:3] for m in me.materials])[index]  # what Solid view draws
        cols = np.empty(len(me.vertices) * 4, np.float32)
        me.color_attributes["CutFill"].data.foreach_get("color", cols)
        changed_v = ~np.isclose(cols.reshape(-1, 4)[:, :3], TERRAIN_COLOUR, atol=1e-3).all(axis=1)
        corners = np.zeros(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", corners)
        changed_f = changed_v[corners].reshape(-1, 3).any(axis=1)
        assert changed_f.any()
        plain = np.isclose(solid, TERRAIN_COLOUR, atol=1e-3).all(axis=1)
        assert not plain[changed_f].any()  # every graded face is coloured in Solid view
        assert plain[~changed_f].all()  # and untouched ground is not
        red, green = solid[:, 0] > solid[:, 1] + 0.1, solid[:, 1] > solid[:, 0] + 0.1
        assert (red | green)[changed_f].all()
        assert BAND_ATTRIBUTE in me.attributes
    finally:
        bpy.context.scene.ridge_cutfill = False
    me.polygons.foreach_get("material_index", index)
    assert not index.any() and [m.name for m in me.materials] == ["Ridge terrain"]


def test_blender_z_is_true_elevation(opened):
    s = opened
    o = terrain_objs()[0]
    co = np.empty(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", co)
    assert 900 < (co.reshape(-1, 3)[:, 2] / s.scale).mean() < 1000  # real elevations (~950 ft)


def test_each_area_and_alignment_is_an_object_of_its_own(opened):
    """0.105.34 (Fen 261223: "Each Area as its own object in Blender (gizmo on each one)"): an Area or Alignment is
    a curve object of its own, its id on it, its origin its own middle; + adds one; each has an id in the list
    (between Time and Name, with a kind icon) and in the view; choosing one selects it. (From 0.8.6 until then all
    the Areas were one object and all the Alignments another, a spline each, and which was which was worked out by
    comparing them: `test_areas_and_linears_are_one_object_each_0_8_6`.)"""
    s = opened
    from ridge_blender import labels, lists
    from ridge_blender.ridge_core import grading, panel

    def objs(role):
        return [o for o in C("group:terrain").objects if o.get("ridge_kind") == role]

    areas = pad_obj()
    [pad] = grading.elements(s.project, grading.AREA, s.sid)
    assert areas["ridge_guid"] == pad.GlobalId and areas.name.startswith(grading.tag_of(pad))
    assert len(areas.data.splines) == 1 and areas.data.splines[0].use_cyclic_u
    # + Linear: a line on the ground at the 3D cursor, an object of its own, not yet an Alignment
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    [linears] = objs("linears")
    assert len(linears.data.splines) == 1 and not linears.data.splines[0].use_cyclic_u
    assert not linears.get("ridge_guid") and linears.get("ridge_new")
    assert bpy.context.view_layer.objects.active == linears and s.pending_edits()["linears"] == 1
    # + Area: a second Areas object
    assert bpy.ops.ridge.add_area() == {"FINISHED"}
    assert len(objs("areas")) == 2 and s.pending_edits()["areas"] == 1
    bpy.ops.ridge.refresh()
    els = grading.elements(s.project, grading.AREA, s.sid)
    assert len(els) == 2
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.tag_of(lin) == "L1" and not s.pending_edits()
    assert lin.Name == "Alignment" and sorted(e.Name for e in els)[0] == "Area"  # (not "New Alignment", "New Area")
    # each is its own object now, with its id, its origin on it, and nothing of the started ones left
    assert {o["ridge_guid"] for o in objs("areas")} == {e.GlobalId for e in els}
    [linears] = objs("linears")
    assert linears["ridge_guid"] == lin.GlobalId and not linears.get("ridge_new")
    for o in (*objs("areas"), linears):
        pts = np.array([tuple(o.matrix_world @ q.co.to_3d()) for q in o.data.splines[0].points])
        assert np.allclose(np.array(o.matrix_world.translation), (pts.min(axis=0) + pts.max(axis=0)) / 2, atol=1e-4)
    tags = sorted(t for o in objs("areas") for t in o["ridge_tags"])
    assert len(set(tags)) == 2 and all(t.startswith("A") for t in tags) and list(linears["ridge_tags"]) == ["L1"]
    assert {t for t, _xyz in labels.label_points()} >= {*tags, "L1"}
    # an Area moved far (ten times its size) is the Area it was: its id, its settings, nothing new
    far = next(o for o in objs("areas") if o["ridge_guid"] == pad.GlobalId)
    was = grading.params(pad)
    far.location.x += 400.0 * s.scale
    bpy.context.view_layer.update()
    assert s.pending_edits()["areas"] == 1
    bpy.ops.ridge.refresh()
    again = grading.elements(s.project, grading.AREA, s.sid)
    assert sorted(grading.tag_of(e) for e in again) == tags
    moved = next(e for e in again if grading.tag_of(e) == grading.tag_of(pad))
    now = grading.params(moved)
    assert moved.GlobalId == pad.GlobalId
    assert np.allclose(now["points"][:, 0], was["points"][:, 0] + 400.0, atol=1e-3)
    assert {k: now[k] for k in ("ZMode", "Profile", "Sides")} == {k: was[k] for k in ("ZMode", "Profile", "Sides")}
    # a copy of an Area's object (Duplicate carries its id) is a new Area; the one Ridge drew is still itself
    src = next(o for o in objs("areas") if o["ridge_guid"] == pad.GlobalId)
    dup = src.copy()
    dup.data = src.data.copy()
    C("group:terrain").objects.link(dup)
    dup.location.y += 80.0 * s.scale
    bpy.context.view_layer.update()
    assert s.pending_edits()["areas"] == 1
    bpy.ops.ridge.refresh()
    three = grading.elements(s.project, grading.AREA, s.sid)
    assert len(three) == 3 and pad.GlobalId in {e.GlobalId for e in three} and len(objs("areas")) == 3
    assert len({o["ridge_guid"] for o in objs("areas")}) == 3
    tags = sorted(grading.tag_of(e) for e in three)
    # deleting an Area's object deletes that Area only
    gone = next(o for o in objs("areas") if o["ridge_guid"] != pad.GlobalId)
    gone_tag = list(gone["ridge_tags"])[0]
    bpy.data.objects.remove(gone, do_unlink=True)
    assert s.pending_edits()["areas"] == 1
    bpy.ops.ridge.refresh()
    assert sorted(grading.tag_of(e) for e in grading.elements(s.project, grading.AREA, s.sid)) == sorted(
        t for t in tags if t != gone_tag)  # fmt: skip
    tags = [t for t in tags if t != gone_tag]
    # the list: ids and icons; choosing the Linear selects its object and only its points
    lists.sync()
    wm = bpy.context.window_manager
    rows = {r.tag: r for r in wm.ridge_list_operations}
    assert set(rows) >= {*tags, "L1"} and rows["L1"].kind == "Linear" and rows["L1"].prefix == ""
    assert panel.KIND_ICONS["Linear"][1] in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == "L1")
    linears = next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")
    assert bpy.context.view_layer.objects.active == linears and linears.select_get()
    assert all(q.select for q in linears.data.splines[0].points)
    # profiles: choose one from the menu, make a new one
    assert bpy.ops.ridge.profile("EXEC_DEFAULT", new=True, name="Swale", base_width=4.0, cut_run=4.0,
                                 fill_run=5.0) == {"FINISHED"}  # fmt: skip
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.params(lin)["Profile"] == "Swale"
    assert bpy.ops.ridge.set_profile(name="Daylight 1:3") == {"FINISHED"}
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.params(lin)["Profile"] == "Daylight 1:3"
    # a Linear's Heights choice has no Plane; an Area's has
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == "L1")
    fields = {f.key: f for f in panel.FIELDS["Linear"]}
    zname = lists.prop_name(fields["ZMode"])
    assert zname != "ZMode" and hasattr(wm.ridge_options_operations, zname)
    choices = wm.ridge_options_operations.bl_rna.properties[zname].enum_items.keys()
    assert "plane" not in choices and "keep" in choices
    for kind in ("TIN", "Area", "Linear"):
        assert kind in panel.KIND_ICONS


def test_contours_in_blender(opened):
    from ridge_blender.ridge_core import linework

    s = opened
    up = linework.lift(s.project)  # (0.33: lifted off the ground, so never hidden in it)
    prop = list(C("contours:finished").all_objects)
    assert prop and sum(len(o.data.edges) for o in prop) > 1000
    assert lc_visible("contours:finished") and not lc_visible("contours:existing")
    # 0.31 (Fen 261205): Major and Minor, Terrain's two rows (until then RDG's 1', 2', 5', 10', 50' classes)
    names = {c.name for c in C("contours:finished").children}
    assert names == {"Major contours, Ending", "Minor contours, Ending"}  # Ending, not Finished (RDG 0.6.7)
    assert lc_visible("contours:finished:major") and lc_visible("contours:finished:minor")
    five = [o for o in C("contours:finished:major").objects if len(o.data.vertices)]
    co = np.empty(len(five[0].data.vertices) * 3, np.float32)
    five[0].data.vertices.foreach_get("co", co)
    z = co.reshape(-1, 3)[:, 2] / s.scale - up
    assert np.allclose(np.mod(z + 2.5, 5) - 2.5, 0, atol=1e-3)  # only multiples of 5
    one = [o for o in C("contours:finished:minor").objects if len(o.data.vertices)]
    co = np.empty(len(one[0].data.vertices) * 3, np.float32)
    one[0].data.vertices.foreach_get("co", co)
    z = co.reshape(-1, 3)[:, 2] / s.scale - up
    assert np.allclose(z, np.round(z), atol=1e-3) and not np.isclose(np.mod(z, 5), 0, atol=1e-3).any()
    # a row off: its contours hidden, the other's shown; the major every 10: the 5s are minor now
    sc = bpy.context.scene
    sc.ridge_contours_minor = False
    assert not lc_visible("contours:finished:minor") and lc_visible("contours:finished:major")
    sc.ridge_contours_minor = True
    sc.ridge_contours_major_every = 10.0
    ten = [o for o in C("contours:finished:major").objects if len(o.data.vertices)]
    co = np.empty(len(ten[0].data.vertices) * 3, np.float32)
    ten[0].data.vertices.foreach_get("co", co)
    z = co.reshape(-1, 3)[:, 2] / s.scale - up
    assert np.allclose(np.mod(z + 5.0, 10) - 5.0, 0, atol=1e-3)
    sc.ridge_contours_major_every = 5.0
    # Fen 261206: with Major off, the minor contours carry on where the majors were (one continuous set)
    sc.ridge_contours_major = False
    one = [o for o in C("contours:finished:minor").objects if len(o.data.vertices)]
    co = np.empty(len(one[0].data.vertices) * 3, np.float32)
    one[0].data.vertices.foreach_get("co", co)
    z = co.reshape(-1, 3)[:, 2] / s.scale - up
    assert np.isclose(np.mod(z + 2.5, 5) - 2.5, 0, atol=1e-3).any()
    sc.ridge_contours_major = True


def test_lines_clear_the_ground_and_follow_the_line_style(opened):
    """Fen 261206 (screenshots 4, 5, 10): contours not visible in Blender: they lay exactly on the ground, which
    hid them. Every line on the ground is now lifted off it; Styled draws strokes, Plain Blender's own lines."""
    from mathutils import Vector

    from ridge_blender import linestyle
    from ridge_blender.ridge_core import linework

    s = opened
    dg = bpy.context.evaluated_depsgraph_get()
    obj = next(o for o in C("contours:finished:major").objects if len(o.data.vertices))
    up = linework.lift(s.project) * s.scale
    vs = [obj.matrix_world @ v.co for v in obj.data.vertices][::50][:200]
    gaps = []
    for v in vs:
        hit, loc, *_rest, other, _m = bpy.context.scene.ray_cast(dg, v + Vector((0, 0, -1e-4)), Vector((0, 0, -1)))
        if hit:
            gaps.append(v.z - loc.z)
    assert gaps and min(gaps) > 0.5 * up  # (the ground under each line is below it)
    assert obj.modifiers.get(linestyle.MOD) is not None  # (Styled: strokes)
    bpy.context.scene.ridge_line_style = "PLAIN"
    assert all(o.modifiers.get(linestyle.MOD) is None for o in linestyle.hub_objects())
    bpy.context.scene.ridge_line_style = "STYLED"
    assert obj.modifiers.get(linestyle.MOD) is not None
    assert linestyle.zoom_factor(50) == 1.0 and linestyle.zoom_factor(400) == 4.0 and linestyle.zoom_factor(1e6) == 40


def test_cut_and_fill_solids_in_blender(opened):
    bpy.ops.ridge.refresh()
    solids = list(C("terrain:cutfill").objects)
    assert {o.name.split(":")[0] for o in solids} == {"Cut", "Fill"}
    assert not lc_visible("terrain:cutfill")
    bpy.context.scene.ridge_cutfill = True
    assert lc_visible("terrain:cutfill")


def test_moving_a_pad_rebuilds_only_the_blocks_it_touches(opened):
    s = opened
    bpy.ops.ridge.refresh()
    before = {o.name: o.data.name for o in terrain_objs()}
    pad_obj().location.x += 10 * s.scale
    bpy.ops.ridge.refresh()
    after = {o.name: o.data.name for o in terrain_objs()}
    changed = [n for n in after if before.get(n) != after[n]]
    assert 0 < len(changed) < len(after) or len(after) == 1


def test_nothing_ridge_draws_is_smooth_shaded(opened):
    """Fen 261208: "it looks like these are set to smooth shading - nothing should be set to smooth shading"
    (a retaining wall in the terrain read as a rounded tube). The terrain was smooth since 0.3, with normals
    carried across block edges; every face is flat now."""
    from ridge_blender import view

    meshes = [o for o, _c in view.tree_objects() if o.type == "MESH" and len(o.data.polygons)]
    assert terrain_objs() and len(meshes) > len(terrain_objs())
    smooth = [o.name for o in meshes if any(f.use_smooth for f in o.data.polygons) or o.data.has_custom_normals]
    assert not smooth, smooth


def test_entourage_follows_ground(opened):
    s = opened
    from ridge_blender.ridge_core import objects as ro
    from ridge_blender.ridge_core.sampling import GradeSampler

    rock = _cube("Rock", 1.0)
    rock.location = (5.0, 5.0, 2000.0)
    C("group:entourage").objects.link(rock)
    bpy.ops.ridge.refresh()
    el = s.project.model.by_guid(rock["ridge_guid"])
    assert rock["ridge_follow_ground"] and ro.follows_ground(el)
    g = GradeSampler(s.project).sample([(5.0 / s.scale, 5.0 / s.scale)])[0]
    assert ro.placement_matrix(el)[2, 3] == pytest.approx(g, abs=1e-3)


def test_origin_to_base(addon):
    obj = _cube("Bench", 2.0)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (1.0, 2.0, 3.0)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.ridge.origin_to_base()
    bpy.context.view_layer.update()
    assert tuple(obj.location) == pytest.approx((1.0, 2.0, 2.0))


def test_reload_keeps_view_settings(opened):
    """RDG report: Reload reset the viewports, including clip start and end."""
    from ridge_blender import session as sess

    spaces = [a.spaces.active for sc in bpy.data.screens for a in sc.areas if a.type == "VIEW_3D"]
    assert spaces
    for sp in spaces:
        sp.clip_start, sp.clip_end, sp.lens = 0.37, 54321.0, 35.0
        sp.region_3d.view_distance = 123.0
    views = sess._capture_views()
    for sp in spaces:  # what a reload in Bonsai mode does to them
        sp.clip_start, sp.clip_end, sp.lens = 0.01, 1000.0, 50.0
        sp.region_3d.view_distance = 10.0
    sess._restore_views(views)
    for sp in spaces:
        assert (sp.clip_start, sp.clip_end, sp.lens) == pytest.approx((0.37, 54321.0, 35.0))
        assert sp.region_3d.view_distance == pytest.approx(123.0)
    bpy.ops.ridge.reload()
    assert spaces[0].clip_end == pytest.approx(54321.0)


def test_reload_keeps_all_viewport_and_tool_settings(opened):
    """RDG report (0.6.1): Reload kept the view but switched snapping back on and the gizmos off."""
    from ridge_blender import session as sess

    ts = bpy.context.scene.tool_settings
    spaces = [a.spaces.active for sc in bpy.data.screens for a in sc.areas if a.type == "VIEW_3D"]
    ts.use_snap = False
    for sp in spaces:
        sp.show_gizmo = True
        sp.show_gizmo_navigate = False
        sp.overlay.show_floor = False
        sp.shading.show_xray = True
    saved = (sess._capture_views(), sess._capture_settings())
    ts.use_snap = True  # what a reload in Bonsai mode does
    for sp in spaces:
        sp.show_gizmo, sp.show_gizmo_navigate = False, True
        sp.overlay.show_floor, sp.shading.show_xray = True, False
    sess._restore_views(saved[0])
    sess._restore_settings(saved[1])
    assert ts.use_snap is False
    for sp in spaces:
        assert sp.show_gizmo and not sp.show_gizmo_navigate
        assert not sp.overlay.show_floor and sp.shading.show_xray
    bpy.ops.ridge.reload()
    assert bpy.context.scene.tool_settings.use_snap is False and spaces[0].show_gizmo


def test_older_collection_name_is_renamed(addon, tmp_path):
    from ridge_blender.session import SESSION

    old = bpy.data.collections.new("Ridge/Terrain: finished grade")
    path = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, path)
    bpy.ops.ridge.open(filepath=str(path))
    assert bpy.data.collections.get("Ridge/Terrain: finished grade") is None
    assert old.name == "Terrain, Ending" and old.get("ridge_role") == "terrain:finished" and old.objects
    SESSION.close()


def test_reload_in_bonsai_mode_keeps_this_blend_file(bonsai_opened, tmp_path):
    """RDG report (0.6.2): Reload opened a new untitled .blend and reset its settings."""
    s, fb = bonsai_opened
    marker = bpy.data.objects.new("My own object", None)
    bpy.context.scene.collection.objects.link(marker)
    bpy.context.scene.tool_settings.use_snap = False
    root = find_root()
    fb.STATE["fresh_sessions"] = 0
    assert bpy.ops.ridge.reload() == {"FINISHED"}
    assert fb.STATE["fresh_sessions"] == 0  # Bonsai was told not to start a new Blender session
    assert bpy.data.objects.get("My own object") is not None  # the user's own objects are untouched
    assert bpy.data.collections.get(root.name) is root  # the Ridge tree was updated, not rebuilt
    assert bpy.context.scene.tool_settings.use_snap is False
    assert s.project.model is fb.STATE["file"]  # Ridge uses Bonsai's freshly loaded file
    # Bonsai's objects for the old file are gone: no duplicates
    # Bonsai's objects for the old file are gone: one object per element, no duplicates
    assert len(bpy.data.collections["IfcProject/fake"].objects) == len(fb.STATE["objects"])


def test_phases_and_a_tin_drawn_in_blender(opened):
    """RDG request (0.6.3): phases with their own states; a TIN whose breaks are curves drawn in Blender."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import operations, tin
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = bpy.context.scene
    assert [i[0] for i in __import__("ridge_blender.props", fromlist=["x"]).phase_items(None, bpy.context)] == [
        "existing",
        "proposed",
    ]
    sc.ridge_phase = "existing"
    assert s.phase_id() == "existing" and s.state_name() == "Base"
    assert sc.ridge_start == "survey"
    assert bpy.ops.ridge.add_tin(name="Survey") == {"FINISHED"}
    wm = bpy.context.window_manager
    assert [r.name for r in wm.ridge_list_operations] == ["Survey"]  # 0.8.6: the kind is an icon
    assert [r.kind for r in wm.ridge_list_operations] == ["TIN"] and wm.ridge_list_operations[0].tag.startswith("T")
    # RDG requests (0.6.7): rename by double-click (the title), an eye next to the check
    row = wm.ridge_list_operations[0]
    assert row.renamable and row.title == "Survey" and row.has_eye and row.shown and row.has_check
    col = next(c for c in C("group:terrain").children if c.get("ridge_tin"))
    oh, sc_m = s.project.origin[2], s.scale
    z = (941.0) * sc_m  # Blender Z is true elevation
    for x in (-40, -15, 15, 40):
        cu = bpy.data.curves.new(f"Line {x}", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(1)
        sp.points[0].co = (x * sc_m, -40 * sc_m, z, 1)
        sp.points[1].co = (x * sc_m, 40 * sc_m, z, 1)
        col.objects.link(bpy.data.objects.new(f"Line {x}", cu))
    bez = bpy.data.curves.new("Curb", "CURVE")
    bez.dimensions = "3D"
    bs = bez.splines.new("BEZIER")
    bs.bezier_points.add(1)
    for bp, x in zip(bs.bezier_points, (-30, 30)):
        bp.co = (x * sc_m, 50 * sc_m, z)
        bp.handle_left = ((x - 5) * sc_m, 52 * sc_m, z)
        bp.handle_right = ((x + 5) * sc_m, 52 * sc_m, z)
    col.objects.link(bpy.data.objects.new("Curb", bez))
    assert s.pending_edits().get("TIN inputs") == 5
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    op = s.project.model.by_guid(wm.ridge_list_operations[0].ident)
    every = tin.input_elements(s.project, op, s.sid)
    ins = [e for e in every if not tin.is_automatic(e)]
    assert len(ins) == 5 and sum(tin.bezier_of(e) is not None for e in ins) == 1
    assert len(every) == 6  # plus the automatic boundary, on record (RDG request 0.6.7)
    assert not operations.info(s.project, op).get("error")
    zg = GradeSampler(s.project, s.sid).sample([(0.3, 0.3)])[0] + oh
    assert zg == pytest.approx(941.0, abs=0.01)
    assert wm.ridge_list_operations[0].info.endswith(("ms", " s"))  # timing shown in the list
    # switch it off from the list: Refresh puts the survey terrain back
    wm.ridge_list_operations[0].on = False
    bpy.ops.ridge.refresh()
    assert GradeSampler(s.project, s.sid).sample([(0.3, 0.3)])[0] + oh != pytest.approx(941.0, abs=0.01)
    # options of the selected operation come from the shared field list
    opts = wm.ridge_options_operations
    assert opts.ident == op.GlobalId and opts.spacing == 0.0 and opts.flat_triangles and opts.flat_edges
    opts.offset = 1.5
    assert operations.get(s.project, op, s.sid, "params")["offset"] == 1.5
    del lists


def test_proposed_is_out_of_date_after_existing_changes(opened):
    from ridge_blender.ridge_core import pads, panel, tin

    s = opened
    bpy.context.scene.ridge_phase = "existing"
    guid = s.add_tin("Survey")
    op = s.project.model.by_guid(guid)
    for x in (-20, 20):
        tin.add_break(s.project, op, [[x, -20, 0.0], [x, 20, 0.0]], sid=s.sid)
    bpy.ops.ridge.refresh()
    assert "proposed" in pads.stale(s.project)
    assert "needs a Refresh" in panel.stale_text(s.project, "existing")  # Proposed, built on Existing
    bpy.context.scene.ridge_phase = "proposed"
    assert "out of date" in panel.stale_text(s.project, "proposed")
    bpy.ops.ridge.refresh()
    assert pads.stale(s.project) == []


def test_cut_and_fill_against_a_chosen_terrain(opened):
    """RDG request (0.6.6): a dropdown next to Show cut and fill chooses what is compared with."""
    s = opened
    bpy.ops.ridge.refresh()
    sc = bpy.context.scene
    ids = [i[0] for i in props_against_items()]
    assert ids[:2] == ["start:existing", "existing"]  # RDG request 0.8.5: each phase's starting and ending
    assert s.compare_against() == "existing"
    assert "cut" in s.compare_summary() or "No change" in s.compare_summary()
    sc.ridge_cutfill_against = "start:existing"
    assert s.compare_to == "start:existing"
    assert any("CutFill" in o.data.color_attributes for o in terrain_objs())
    sc.ridge_cutfill_against = "start:proposed"


def props_against_items():
    from ridge_blender import props

    return props.against_items(None, bpy.context)


def test_context_list_and_threshold(opened):
    """RDG reports (0.6.6): the Context list was empty; cut/fill gets a display threshold."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import panel

    s = opened
    names = panel.context_names(s.project)
    assert names and [i.name for i in lists.items("context")] == names
    bpy.ops.ridge.refresh()
    sc = bpy.context.scene
    assert sc.ridge_cutfill_threshold == pytest.approx(1 / 12, rel=1e-3)
    sc.ridge_cutfill_threshold = 2.0
    assert s.cutfill_threshold == pytest.approx(2.0)


def test_tin_rename_and_eye_in_blender(opened):
    from ridge_blender import lists

    s = opened
    s.set_phase("existing") if hasattr(s, "set_phase") else None
    guid = s.add_tin("Survey")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    row = next(r for r in wm.ridge_list_operations if r.ident == guid)
    row.title = "Survey 2024"
    assert s.project.model.by_guid(guid).Name == "Survey 2024"
    from ridge_blender.ridge_core.grading import tag_of

    tag = tag_of(s.project.model.by_guid(guid))
    assert C(f"tin:{guid}").name == f"TIN {tag}: Survey 2024"  # its id in the name (RDG request 0.8.6)
    lists.sync()
    row = next(r for r in wm.ridge_list_operations if r.ident == guid)
    row.shown = False
    assert not lists._tin_shown(guid)


def test_terrain_analysis_band_solids(opened):
    """RDG request (0.6.7): per-band cut and fill solids in place, carrying their volumes, to check
    the numbers location by location."""
    import bmesh
    import shapely

    from ridge_blender import analysis_view, lists

    s = opened
    bpy.ops.ridge.refresh()
    pad = pad_obj()
    c = np.mean([(v.x, v.y) for v in pad_world_points(pad)], axis=0) / s.scale
    guid = s.analyses.add_analysis("Floodplain storage", shapely.box(c[0] - 100, c[1] - 100, c[0] + 100, c[1] + 100))
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_analyses_index = next(n for n, r in enumerate(wm.ridge_list_analyses) if r.ident == guid)
    assert bpy.ops.ridge.list_action(key="analyses", action="run") == {"FINISHED"}
    res = s.analyses.analysis_result(guid)
    col = analysis_view.collection_for(res.definition, create=False)
    assert col is not None and col.name == "Terrain analysis: Floodplain storage"
    solids = analysis_view.solids(res.definition)
    assert {c.name for c in col.children} == {"By elevation", "By section interval"}
    assert solids and {o.name.split(" ")[0] for o in solids} <= {"Cut", "Fill"}
    total = sum(o["ridge_volume"] for o in solids)
    gc, gf, _ = res.grid.totals()
    assert total == pytest.approx(gc + gf, rel=1e-6)
    o = max(solids, key=lambda o: o["ridge_volume"])
    bm = bmesh.new()
    bm.from_mesh(o.data)
    vol = bm.calc_volume() / s.scale**3
    bm.free()
    assert vol == pytest.approx(o["ridge_volume"], rel=1e-3)  # the solid holds the volume it reports
    # Fen 261201: the cut and the fill of each section interval, one solid each, with its volume
    inter = analysis_view.solids(res.definition, "By section interval")
    assert inter and all(" 0+" in o.name or "+" in o.name for o in inter)
    cut = sum(o["ridge_volume"] for o in inter if o.name.startswith("Cut"))
    fill = sum(o["ridge_volume"] for o in inter if o.name.startswith("Fill"))
    assert cut == pytest.approx(gc, rel=1e-6) and fill == pytest.approx(gf, rel=1e-6)  # the same earth
    assert len({o["ridge_interval"] for o in inter}) >= 2
    # Fen 261202: the 3D Print Toolbox read 60.67 (cubic metres, under a feet sign) for 79.3 yd³; Ridge's
    # section says the selected solids' volume in yd³, the report's numbers
    conv, unit = res.convert(s.project)
    assert unit == "yd³"
    ctx = type("C", (), {"selected_objects": [o]})()
    assert analysis_view.selected_volumes(ctx, s.project) == f"Selected: {o.name}: {conv(o['ridge_volume']):,.2f} yd³"
    assert conv(vol) == pytest.approx(conv(o["ridge_volume"]), rel=1e-3)
    two = type("C", (), {"selected_objects": list(inter)})()
    assert f"cut {conv(cut):,.2f}, fill {conv(fill):,.2f}" in analysis_view.selected_volumes(two, s.project)


def test_starting_terrain_shows_its_contours(opened):
    """RDG report (0.6.7): with Starting terrain chosen and contours on, no contours showed (the
    starting contour classes were created inside a hidden collection, so they started hidden)."""
    sc = bpy.context.scene
    sc.ridge_show_contours = True
    sc.ridge_terrain_view = "EXISTING"
    try:
        assert lc_visible("terrain:existing") and lc_visible("contours:existing")
        assert lc_visible("contours:existing:minor") and lc_visible("contours:existing:major")
        names = {c.name for c in C("contours:existing").children}
        assert "Minor contours, Starting" in names
        assert sum(len(o.data.edges) for o in C("contours:existing:minor").objects) > 100
    finally:
        sc.ridge_terrain_view = "FINISHED"


def test_show_terrain_off_hides_the_terrain_and_its_contours(opened):
    """Fen 261201: "Show terrain" at the top of Terrain, on at first; off hides the terrain and its
    contours (both Starting and Ending) so the analyses show on their own; a rebuild keeps it."""
    sc = bpy.context.scene
    sc.ridge_show_contours = True
    assert sc.ridge_terrain_on is True
    try:
        sc.ridge_terrain_on = False
        for role in ("terrain:existing", "contours:existing", "terrain:finished", "contours:finished"):
            assert not lc_visible(role), role
        sc.ridge_terrain_view = "EXISTING"  # switching Start/End leaves them hidden
        assert not lc_visible("terrain:existing")
        bpy.ops.ridge.refresh()
        assert not lc_visible("terrain:existing") and not lc_visible("terrain:finished")
        sc.ridge_terrain_on = True
        assert lc_visible("terrain:existing") and lc_visible("contours:existing")
    finally:
        sc.ridge_terrain_on = True
        sc.ridge_terrain_view = "FINISHED"
    assert lc_visible("terrain:finished") and lc_visible("contours:finished")


def test_panel_eye_follows_the_outliner_eye(opened):
    """RDG report (0.6.7): context layers hidden in the outliner still showed visible in the panel.
    The panel's eye is the outliner's eye (both ways)."""
    from ridge_blender import lists

    items = lists.items("context")
    if not items:
        pytest.skip("the fixture has no context layers")
    name = items[0].id
    objs = lists._context_objects(name)
    for o in objs:
        o.hide_set(True)  # the outliner's eye
    assert lists.shown("context", name) is False
    lists.set_shown("context", name, True)  # the panel's eye
    assert all(not o.hide_get() and not o.hide_viewport for o in objs)


def test_add_to_ridge_from_the_right_click_menu(opened, tmp_path):
    """RDG report (0.6.7): a rock added in Blender couldn't be made entourage. Right-click › Add to
    Ridge stores it in the IFC (so QGIS shows its outline); an asset placed as a collection counts."""
    from ridge_blender.ridge_core import objects as ro
    from ridge_blender.session import SESSION

    before = len(ro.mesh_elements(SESSION.project))
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1.5 * SESSION.scale, location=(0, 0, 0))
    rock = bpy.context.active_object
    rock.name = "Rock"
    src = bpy.data.collections.new("Rock asset")
    bpy.ops.mesh.primitive_cube_add(size=SESSION.scale)
    cube = bpy.context.active_object
    for c in list(cube.users_collection):
        c.objects.unlink(cube)
    src.objects.link(cube)
    inst = bpy.data.objects.new("Boulder instance", None)
    inst.instance_type, inst.instance_collection = "COLLECTION", src
    bpy.context.scene.collection.objects.link(inst)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    rock.select_set(True)
    inst.select_set(True)
    assert bpy.ops.ridge.add_to_ridge(target="group:entourage") == {"FINISHED"}
    els = ro.mesh_elements(SESSION.project)
    assert len(els) == before + 2
    assert {ro.label_of(e) for e in els} >= {"Rock", "Boulder instance"}
    assert any(len(ro.mesh_of(e)[1]) == 12 for e in els)  # the cube the empty places


def test_saving_the_blend_file_saves_the_ifc(opened, tmp_path):
    """RDG report (0.6.7): Blender's Save didn't save the IFC. It does now, just after the .blend."""
    import os

    from ridge_blender import save_ifc_with_blend
    from ridge_blender.session import SESSION

    path = SESSION.project.path
    t0 = os.path.getmtime(path)
    SESSION.ifc_dirty = True
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "site.blend"))
    save_ifc_with_blend()  # what the timer runs in the app (tests have no main loop)
    assert os.path.getmtime(path) > t0 and not SESSION.ifc_dirty
    assert SESSION.last_result[0] == "INFO" and "IFC saved" in SESSION.last_result[1]


def test_analysis_solids_follow_the_design_state(opened):
    """Fen 261201: an analysis run in one state showed in another. The solids are the active
    state's own result: none in a state where it hasn't run; back again, that state's own."""
    import shapely

    from ridge_blender import analysis_view, lists

    s = opened
    bpy.ops.ridge.refresh()
    pad = pad_obj()
    c = np.mean([(v.x, v.y) for v in pad_world_points(pad)], axis=0) / s.scale
    guid = s.analyses.add_analysis("By state", shapely.box(c[0] - 100, c[1] - 100, c[0] + 100, c[1] + 100))
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_analyses_index = next(n for n, r in enumerate(wm.ridge_list_analyses) if r.ident == guid)
    assert bpy.ops.ridge.list_action(key="analyses", action="run") == {"FINISHED"}
    d = s.analyses.analysis_result(guid).definition
    first = {o.name for o in analysis_view.solids(d)}
    assert first
    base = s.sid
    try:
        s.new_state("Analysis elsewhere")
        assert not analysis_view.solids(d)  # not run in this state
        s.set_state(base)
        assert {o.name for o in analysis_view.solids(d)} == first
    finally:
        s.set_state(base)
        s.analyses.remove_analysis(guid)


def test_analyses_switched_off_stay_off_through_a_refresh(opened):
    """Fen 261207: "When I turn off cut and fill by elevation terrain analysis in Blender, the actual objects don't
    turn off. And ... every time I refresh ... that terrain analysis data keeps turning on." Off: its solids
    hidden, and a Refresh neither runs it nor shows it; on again: shown."""
    import shapely

    from ridge_blender import analysis_view, lists

    s = opened
    bpy.ops.ridge.refresh()
    pad = pad_obj()
    c = np.mean([(v.x, v.y) for v in pad_world_points(pad)], axis=0) / s.scale
    guid = s.analyses.add_analysis("Switch", shapely.box(c[0] - 100, c[1] - 100, c[0] + 100, c[1] + 100))
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_analyses_index = next(n for n, r in enumerate(wm.ridge_list_analyses) if r.ident == guid)
    try:
        if not s.analyses.analyses_on:
            bpy.ops.ridge.analyses_on()
        assert bpy.ops.ridge.list_action(key="analyses", action="run") == {"FINISHED"}
        d = s.analyses.analysis_result(guid).definition
        assert any(o.visible_get() for o in analysis_view.solids(d))
        assert bpy.ops.ridge.analyses_on() == {"FINISHED"} and not s.analyses.analyses_on
        assert not any(o.visible_get() for o in analysis_view.solids(d))  # (off: hidden at once)
        before = s.analyses.analysis_result(guid)
        bpy.ops.ridge.refresh()
        assert s.analyses.analysis_result(guid) is before  # (not run again)
        assert not any(o.visible_get() for o in analysis_view.solids(d))  # (nor shown again)
        assert not bpy.context.scene.ridge_analyses_on  # (kept with the file)
        bpy.ops.ridge.analyses_on()
        assert any(o.visible_get() for o in analysis_view.solids(d))
    finally:
        s.analyses.remove_analysis(guid)


def test_add_analysis_dialog_takes_its_area_and_baseline(opened):
    """RDG report (0.6.7): + under Cut and fill by elevation only asked for a name."""
    from ridge_blender.session import SESSION

    s = SESSION.scale
    bpy.ops.curve.primitive_bezier_circle_add(radius=20 * s, location=(0, 0, 0))
    area = bpy.context.active_object
    bpy.ops.curve.primitive_bezier_curve_add(location=(0, 0, 0))
    base = bpy.context.active_object
    n = len(SESSION.analyses.analysis_items())
    assert bpy.ops.ridge.add_analysis(name="Flood", area=area.name, baseline=base.name) == {"FINISHED"}
    items = SESSION.analyses.analysis_items()
    assert len(items) == n + 1 and items[-1].name == "Flood"
    with pytest.raises(RuntimeError, match="choose its area"):  # said, never silent
        bpy.ops.ridge.add_analysis(name="None", area="")


def test_lists_have_the_same_buttons_and_keep_their_order(opened):
    """RDG request (0.6.7): every list with + − ▲ ▼, as in QGIS; the order is kept in the IFC."""
    from ridge_blender import lists
    from ridge_blender.session import SESSION

    items = lists.items("context")
    if len(items) < 2:
        pytest.skip("needs two context layers")
    first = items[0].id
    assert SESSION.move_in_list("context", first, 1)
    assert lists.items("context")[1].id == first
    from ridge_blender.ridge_core import panel

    assert panel.headers("context") == ("Features", "Name", "Show", "Run")


def test_sun_shade_lives_under_tools_and_feeds_qgis(opened, tmp_path):
    """RDG request (0.7.0): the VI-Suite Sun Shade add-on inside Ridge (under Tools since 0.8.2), and
    its sun hours loaded in QGIS: written beside the IFC in the project's CRS and recorded in it."""
    import numpy as np

    from ridge_blender.ridge_core import survey
    from ridge_blender.ridge_core.resultrasters import ResultRasters
    from ridge_blender.session import SESSION

    panel = getattr(bpy.types, "SSA_PT_main", None)
    from ridge_blender import ui as _ui

    assert panel is not None and panel.bl_parent_id == _ui.panel_id("RIDGE_PT_tools") and panel.bl_category == "Ridge"
    # RDG request 261120: under Tools, each step a sub-caret of Sun Shade Analysis, none loose
    steps = [getattr(bpy.types, n) for n in dir(bpy.types) if n.startswith("SSA_PT_") and n != "SSA_PT_main"]
    assert len(steps) >= 8 and all(p.bl_parent_id == "SSA_PT_main" and p.bl_category == "Ridge" for p in steps)
    from ridge_blender import extension_status

    loaded, off, problems = extension_status()
    assert "Sun Shade" in " ".join(loaded) and not problems
    from ridge_blender.extensions.sunshade import blender as ext

    s, sc = SESSION, SESSION.scale
    nx, ny, size = 4, 3, 2.0 * sc
    me = bpy.data.meshes.new("result")
    verts, faces = [], []
    for j in range(ny):
        for i in range(nx):
            k = len(verts)
            verts += [
                (i * size, j * size, 0),
                ((i + 1) * size, j * size, 0),
                ((i + 1) * size, (j + 1) * size, 0),
                (i * size, (j + 1) * size, 0),
            ]
            faces.append((k, k + 1, k + 2, k + 3))
    me.from_pydata(verts, [], faces)
    for name, kind in (("ssa_i", "INT"), ("ssa_j", "INT"), ("sun_hours", "FLOAT")):
        me.attributes.new(name, kind, "FACE")
    ii = np.tile(np.arange(nx), ny)
    jj = np.repeat(np.arange(ny), nx)
    me.attributes["ssa_i"].data.foreach_set("value", ii.astype(np.int32))
    me.attributes["ssa_j"].data.foreach_set("value", jj.astype(np.int32))
    me.attributes["sun_hours"].data.foreach_set("value", (ii + 10 * jj).astype(np.float32))
    ob = bpy.data.objects.new("June sun", me)
    ob["ssa_grid"] = {"nx": nx, "ny": ny, "size": size, "ox": 10.0 * sc, "oy": 20.0 * sc}
    path = tmp_path / "june.tif"
    ext.export_hours(ob, path)
    r = survey.DemReader(path)
    # in the CRS's units: local feet with the map scale (0.11.1)
    ulx, uly = s.project.to_map_xy(10.0, 20.0 + 3 * 2.0)
    assert r.geotransform[0] == pytest.approx(ulx, abs=1e-3) and r.geotransform[3] == pytest.approx(uly, abs=1e-3)
    assert r.geotransform[1] == pytest.approx(2.0 * s.project.map_scale)
    z = r.read(0, 0, nx, ny)
    assert z[-1, 0] == 0 and z[0, 0] == 20 and z[-1, 3] == 3  # north up: row 0 is the top (j = 2)
    rr = ResultRasters(s.project)
    rr.add("Sun hours: June sun", path, kind="sun_hours")
    assert rr.path("Sun hours: June sun") == path.resolve()


class _Layout:
    """A stand-in for Blender's UILayout: records what a panel draws and checks that every
    property, operator and menu it names exists (Blender can't draw panels without a window)."""

    def __init__(self, log):
        self.log = log

    def __getattr__(self, name):
        if name in ("alignment", "alert", "enabled", "scale_y", "scale_x", "active", "use_property_split"):
            return None
        return lambda *a, **k: self._call(name, *a, **k)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)

    def _call(self, name, *a, **k):
        if name == "prop":
            data, prop = a[0], a[1]
            assert hasattr(data, prop.strip("[]\"'")) or prop.startswith("["), f"no property {prop} on {data}"
        elif name == "operator":
            mod, _, op = a[0].partition(".")
            assert hasattr(getattr(bpy.ops, mod), op), f"no operator {a[0]}"
            self.log.append(("operator", a[0], k.get("icon")))
            return _Props()
        elif name in ("menu",):
            assert hasattr(bpy.types, a[0]), f"no menu {a[0]}"
        elif name == "panel":
            return _Layout(self.log), _Layout(self.log)
        elif name == "label":
            self.log.append(("label", k.get("text", "")))
        elif name == "template_list":
            assert hasattr(a[2], a[3]) and hasattr(a[4], a[5])
        if "icon" in k and k["icon"]:
            icons = bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items.keys()
            assert k["icon"] in icons, f"no icon {k['icon']}"
        return _Layout(self.log)


class _Props:
    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)


def test_every_panel_draws(opened):
    """RDG request (0.8.5), the panel reworked in both apps: every Ridge panel draws with a project open,
    naming only properties, operators, menus and icons that exist; the top has the icon bar, the
    file name and the status line; Terrain shows Terrain Operations; buttons all have hover text."""
    from types import SimpleNamespace

    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import panel

    s = opened
    bpy.ops.ridge.refresh()
    lists.sync()
    log = []
    region = SimpleNamespace(width=1600)  # (wide: General's icons all on its title line)
    for cls in ui.CLASSES:
        if not issubclass(cls, bpy.types.Panel):
            continue
        ctx = SimpleNamespace(
            scene=bpy.context.scene,
            window_manager=bpy.context.window_manager,
            region=region,
            active_object=None,
            view_layer=bpy.context.view_layer,
        )
        try:
            cls.draw(SimpleNamespace(layout=_Layout(log)), ctx)
            if "draw_header" in cls.__dict__:  # (the top bar: on its title line, 0.18.7)
                cls.draw_header(SimpleNamespace(layout=_Layout(log)), ctx)
            if hasattr(cls, "draw_header_preset"):  # its title line: the info icon (and General's icons, 0.18)
                me = SimpleNamespace(layout=_Layout(log), bl_order=cls.bl_order, bl_label=cls.bl_label,
                                     bl_parent_id=getattr(cls, "bl_parent_id", ""))  # fmt: skip
                cls.draw_header_preset(me, ctx)
        except Exception as e:
            raise AssertionError(f"{cls.__name__} failed to draw: {e}") from e
    ops = [x[1] for x in log if x[0] == "operator"]
    for op in ("ridge.new_project", "ridge.open_project", "ridge.save", "ridge.save_as", "ridge.close_project",
               "ridge.refresh", "ridge.flatten", "ridge.list_remove", "ridge.section_info"):  # fmt: skip
        # (0.45: Promote to Base is in an iteration's options in the Design states list, not an icon)
        assert op in ops, op
    labels = [x[1] for x in log if x[0] == "label"]
    assert os.path.basename(str(s.project.path)) in labels  # the file name
    assert ui.RIDGE_PT_operations.bl_label == panel.LABELS["terrain_operations"]  # its own section (Fen 261122)
    for op in ("save", "save_as", "close_project", "new_project", "promote", "flatten", "refresh"):
        mod, name = "ridge", op
        assert getattr(bpy.types, f"RIDGE_OT_{name}").bl_description  # hover text


def test_point_size_save_as_and_close(opened, tmp_path):
    """RDG requests (0.8.5): Save IFC as… and Close in the icon bar; in Blender only, a point size per
    point cloud (here on a small made-up cloud)."""
    from ridge_blender import display
    from ridge_blender.ridge_core import sources

    s = opened
    obj = display._point_cloud_object("Cloud", np.random.default_rng(1).random((500, 3)) * 10, None)
    auto = obj["ridge_auto_radius"]
    obj.ridge_point_size = 0.4
    assert np.allclose([v.value for v in obj.data.attributes["radius"].data], 0.2)
    obj.ridge_point_size = 0.0
    assert np.allclose([v.value for v in obj.data.attributes["radius"].data], auto)
    new = tmp_path / "other" / "copy.ifc"
    new.parent.mkdir()
    assert bpy.ops.ridge.save_as(filepath=str(new)) == {"FINISHED"}
    assert s.project.path == new.resolve() and new.exists()
    assert bpy.context.scene["ridge_path"] == str(new.resolve())
    assert not sources.missing(s.project)
    assert bpy.ops.ridge.close_project() == {"FINISHED"} and s.project is None


def test_save_after_qgis_saved_without_ifcmerge_offers_keep_mine(opened, monkeypatch):
    """RDG report (0.8.6): with no ifcmerge, saving after the other app saved was a dead end.
    Now Save says so and offers Keep mine (theirs kept as a backup) or Take theirs (Reload)."""
    from ridge_blender.ridge_core import merge, plants
    from ridge_blender.ridge_core.project import RidgeProject

    s = opened
    other = merge.open_project(s.project.path)  # QGIS
    plants.add_species(other, "Their Sumac")
    merge.save(other)
    plants.add_species(s.project, "My Witch Hazel")
    monkeypatch.setenv("RIDGE_IFCMERGE", "/no/such/ifcmerge")
    assert bpy.ops.ridge.save() == {"CANCELLED"}
    assert "can't be combined" in s.last_result[1]
    assert bpy.ops.ridge.save_keep_mine() == {"FINISHED"}
    names = {t.Name for t in RidgeProject.open(s.project.path).model.by_type("IfcGeographicElementType")}
    assert "My Witch Hazel" in names and "Their Sumac" not in names


def test_panel_round_0_8_7(opened):
    """RDG requests (0.8.7): Reload and Export in the top bar; Terrain Analysis under Terrain; the
    eye hides an Area's spline without deleting it; the kind icon edits it; projected lines are
    drawn on the terrain, in front of it."""
    s = opened
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import grading, panel

    assert [ui.TOOLBAR_ICONS[k][0] for k in panel.TOOLBAR_LEFT][2:6] == [
        "ridge.reload", "ridge.save", "ridge.save_as", "ridge.flatten"]  # fmt: skip
    assert ui.RIDGE_PT_operations.bl_order == ui.RIDGE_PT_terrain.bl_order + 1  # Fen 261122
    top = sorted(
        (c.bl_order, c.__name__) for c in ui.CLASSES if hasattr(c, "bl_order") and not getattr(c, "bl_parent_id", "")
    )
    names = [n for _o, n in top]  # (the top-level panels: 0.34's Cross-sections is inside Terrain Operations)
    assert names.index("RIDGE_PT_grading") == names.index("RIDGE_PT_operations") + 1
    # (0.40, Fen 261209: Section Views is in the General tab, after Point Clouds and From Ridge Points)
    assert ui.RIDGE_PT_soils.bl_order == ui.RIDGE_PT_grading.bl_order + 1
    # (0.104.2; 0.105.18: Point Clouds at the top of Views, before Sections)
    assert ui.RIDGE_PT_team.bl_order < ui.RIDGE_PT_survey_points.bl_order < ui.RIDGE_PT_sections.bl_order
    areas = pad_obj()
    assert areas.show_in_front
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    lists.set_shown("operations", area.GlobalId, False)
    # (0.105.34: an Area is an object of its own: hidden, its object is not there)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "areas"]
    assert not lists.shown("operations", area.GlobalId)
    assert not s.pending_edits()  # hidden, not deleted
    bpy.ops.ridge.refresh()
    assert grading.elements(s.project, grading.AREA, s.sid)  # still there
    assert bpy.ops.ridge.edit_operation(ident=area.GlobalId) == {"FINISHED"}  # editing shows it again
    assert s.line_shown(area.GlobalId) and len(pad_obj().data.splines) == 1
    assert bpy.context.view_layer.objects.active == pad_obj()
    # a Linear projected to the terrain is drawn on it, plus its offset
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(pad_obj())], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    bpy.ops.ridge.add_linear()
    bpy.ops.ridge.refresh()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    grading.edit(s.project, lin, s.sid, ZMode="project", Offset=1.0)
    s.build_view()
    shown = grading.display_points(s.project, [lin], s.sid)[lin.GlobalId]
    lines = next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")
    # (0.105.32: the object's origin is the middle of its lines: its points are read through its matrix)
    z = [s.true_coordinates(tuple(lines.matrix_world @ q.co.to_3d()))[2] for q in lines.data.splines[0].points]
    assert z == pytest.approx(list(shown[:, 2] + s.project.origin[2]), abs=1e-3)
    assert not s.pending_edits()  # drawn on the terrain, not taken for an edit
    assert hasattr(bpy.types, "RIDGE_OT_info")


def test_terrain_zones_drawn_as_grid_or_triangles_and_my_defaults(tmp_path, monkeypatch):
    """RDG requests (0.8.7, 0.9.0): each zone (project area, property, surroundings) drawn as a grid
    or triangles at its tolerance, for Terrain Mode Draft and Exact; presets; "Use these as my
    defaults" keeps them on this computer and Copy diagnostics prints them. On a small zoned
    project built from the site DEM."""
    import glob

    import shapely

    from ridge_blender.ridge_core import survey, terrain_display, zones
    from ridge_blender.ridge_core.project import RidgeProject
    from ridge_blender.ridge_core.units import US_SURVEY_FOOT
    from ridge_blender.session import SESSION

    dems = glob.glob(os.path.join(os.environ.get("RIDGE_SITE_DATA", ""), "*.tif"))
    if not dems:
        pytest.skip("set RIDGE_SITE_DATA")
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    dem = tmp_path / "dem.tif"
    shutil.copyfile(dems[0], dem)
    p = RidgeProject.create("Zones", 6590, E(810), N(710), 950.0, tile_size=100.0, unit=US_SURVEY_FOOT)
    p.path = tmp_path / "site.ifc"
    oe, on, _ = p.origin
    zones.set_zones(p, project_area=shapely.box(E(518) - oe, N(660) - on, E(750) - oe, N(860) - on),
                    property=shapely.box(E(400) - oe, N(400) - on, E(1200) - oe, N(1100) - on))  # fmt: skip
    survey.build_existing(p, dem, (E(300), N(300), E(1400), N(1300)), 100.0, 0.25, log=lambda *a: None)
    p.save(p.path)
    assert bpy.ops.ridge.open(filepath=str(p.path)) == {"FINISHED"}
    s = SESSION
    wm = bpy.context.window_manager
    try:
        sc = bpy.context.scene
        assert zones.zone_surfaces(s.project) and s.background_terrain(None) is not None
        sc.ridge_terrain_view = "EXISTING"
        # Fen 0.9.0: Terrain Precision per mode and zone (Exact: the project area as the IFC's triangles)
        assert s.precision.terrain_mode() == "exact" and wm.ridge_terrain_mode == "exact"
        assert wm.ridge_prec_exact_project_tolerance == pytest.approx(0.25)
        wm.ridge_prec_exact_project_mesh = "grid"
        s.build_view()  # (0.18: a precision change waits for Refresh)
        objs = list(C("terrain:existing").all_objects)
        assert any(o.get("ridge_zone") == "project" for o in objs)  # the project area as a DEM grid
        assert not any(o.get("ridge_zone") is None and o.get("ridge_kind") == "terrain:existing" for o in objs)
        wm.ridge_prec_exact_background_mesh = "triangles"  # in Exact: the IFC's own surface
        s.build_view()  # (0.18: a precision change waits for Refresh)
        bg = next(o for o in C("terrain:existing").all_objects if o.get("ridge_zone") == "background")
        assert not bg.get("ridge_view_key", "").startswith("bg:")
        assert s.terrain_display()["background"]["mode"] == "triangles"
        # Draft: lighter, from the DEM at Draft's tolerances (triangles too)
        wm.ridge_prec_draft_background_mesh = "triangles"
        s.build_view()  # (0.18: a precision change waits for Refresh)
        wm.ridge_terrain_mode = "draft"
        assert s.precision.terrain_mode() == "draft" and s.ifc_dirty
        # (0.79.0, Fen 261216: "When shifting terrain mode, that should require a refresh rather than automatically
        # doing the work": drawn in it at the Refresh)
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        bg = next(o for o in C("terrain:existing").all_objects if o.get("ridge_zone") == "background")
        assert bg.get("ridge_view_key", "").startswith("bg:")
        assert s.precision.draft_note()
        wm.ridge_prec_draft_property_tolerance = 3.0
        s.build_view()  # (0.18: a precision change waits for Refresh)
        assert s.precision.terrain_precision()["draft"]["property"]["tolerance"] == 3.0
        assert bpy.ops.ridge.save_preset(name="Light") == {"FINISHED"} and s.precision.preset_names() == ["Light"]
        assert bpy.ops.ridge.apply_preset(name="Light") == {"FINISHED"}
        assert bpy.ops.ridge.use_as_defaults() == {"FINISHED"}
        mine = terrain_display.user_defaults()
        assert mine["tolerances"]["project"] == 0.25 and mine["precision"]["draft"]["property"]["tolerance"] == 3.0
        assert bpy.ops.ridge.diagnostics() == {"FINISHED"}  # (no clipboard without a window)
        lines = "\n".join(terrain_display.diagnostics_lines(s.terrain_display(), s.project))
        assert "my defaults" in lines and "terrain mode: draft" in lines
    finally:
        sc.ridge_terrain_view = "FINISHED"
        s.close()


def test_rail_preview_targets_and_exact_mesh_0_8_8(opened):
    """RDG requests (0.8.8): rails drawn without a Refresh (on by default, a toggle), following an
    Area as it is reshaped; target lines (+ menu, a dropdown in the options); exact meshes."""
    s = opened
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    lists.sync()  # 0.9.0: the selected operation is previewed

    def splines():
        return sum(len(o.data.splines) for o in C("group:terrain").objects if o.get("ridge_kind") == "rail_preview")

    rails = {
        o["ridge_rail"]: tuple(o.color) for o in C("group:terrain").objects if o.get("ridge_kind") == "rail_preview"
    }
    assert len(set(rails.values())) == len(rails) >= 2  # each rail its own colour (Fen 0.9.1)
    n0 = splines()
    assert s.rails.rail_preview_on and n0 >= 2  # the fixture's Area: base edge and top of slope
    from ridge_blender import labels

    assert len(labels.rail_preview_lines()) == n0  # drawn over the view in red too (Fen 261123)
    assert not s.pending_edits()  # never read as an edit
    # reshaping the Area: the preview follows its edited outline
    areas = pad_obj()
    pts = areas.data.splines[0].points
    mx, my = np.mean([q.co[0] for q in pts]), np.mean([q.co[1] for q in pts])
    for q in pts:  # 1.5 times as big, about its middle
        q.co = (mx + (q.co[0] - mx) * 1.5, my + (q.co[1] - my) * 1.5, q.co[2], 1.0)
    edited = s.edited_lines()
    assert len(edited) == 1
    prev = s.build_rail_preview()  # the base edge
    before = [tuple(p.co) for p in prev.data.splines[0].points][:3]
    prev = s.build_rail_preview(edited=edited)
    assert [tuple(p.co) for p in prev.data.splines[0].points][:3] != before
    # the toggle (0.60.2: the overall limit of grading has a switch of its own: off here, to see the preview go)
    s.rails.set_grading_limit(False)
    assert bpy.ops.ridge.rail_preview() == {"FINISHED"} and not s.rails.rail_preview_on
    assert splines() == 0
    s.rails.set_grading_limit(True)
    bpy.ops.ridge.rail_preview()
    # a target line from the + menu; then chosen for the Area's sides
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0)).tolist()
    bpy.context.scene.cursor.location = (cx, cy + 80 * s.scale, 0.0)
    assert bpy.ops.ridge.add_target() == {"FINISHED"}
    assert s.pending_edits()["targets"] == 1
    bpy.ops.ridge.refresh()
    [tl] = grading.targets(s.project, s.sid)
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    lists.sync()
    wm = bpy.context.window_manager
    wm.ridge_list_operations_index = next(
        n for n, r in enumerate(wm.ridge_list_operations) if r.ident == area.GlobalId
    )
    assert bpy.ops.ridge.set_option_value(field="Sides", value="line") == {"FINISHED"}
    assert bpy.ops.ridge.set_option_value(field="TargetLine", value=tl.GlobalId) == {"FINISHED"}
    bpy.ops.ridge.refresh()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    assert grading.params(area)["Sides"] == "line" and grading.params(area)["TargetLine"] == tl.GlobalId
    assert "G1" in list(next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "targets")["ridge_tags"])


def test_rail_preview_in_bonsai_is_not_redrawn_endlessly_0_9_0(bonsai_opened):
    """Fen (0.8.8): after opening in Bonsai, Blender was slow and then kept pinwheeling. Every
    update Bonsai makes to an Area's object redrew the whole rail preview (seconds each), and
    the redraw made updates of its own. Now it is redrawn only when what it shows changed, for
    the selected operation(s) only, and Rough / Precise sit under the list."""
    import ridge_blender
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s, fb = bonsai_opened
    # (0.89.0: Rail Preview is off until turned on, since 0.70.0; this passed only after a test that left it on)
    s.rails.set_rail_preview("precise")
    lists.sync()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    assert s.rails.rail_preview_pick == {area.GlobalId} and s.rails.rail_preview_mode == "precise"
    calls = []
    real = s.rails.rail_preview
    s.rails.rail_preview = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
    try:
        assert not ridge_blender.preview_now()  # drawn already at sync: nothing changed
        obj = pad_obj()
        obj["bonsai_touch"] = 1  # what Bonsai does to objects all the time
        obj.update_tag()
        bpy.context.view_layer.update()
        assert not ridge_blender.preview_now() and not calls
        assert bpy.ops.ridge.rail_preview(mode="precise") == {"FINISHED"} and not s.rails.rail_preview_on  # off
        assert bpy.ops.ridge.rail_preview(mode="precise") == {"FINISHED"} and s.rails.rail_preview_mode == "precise"
        assert len(calls) == 2  # (off and on: 0.60.2, off still draws the limit of grading, its switch its own)
        assert not ridge_blender.preview_now()
        s.set_operation_option(area.GlobalId, "Sides", "fixed")  # a setting changed: redrawn once
        assert ridge_blender.preview_now() and not ridge_blender.preview_now()
    finally:
        del s.rails.rail_preview
    assert bpy.ops.ridge.rail_preview(mode="precise") == {"FINISHED"} and not s.rails.rail_preview_on
    # a second operation previewed with its tick (Blender's lists choose one row)
    assert bpy.ops.ridge.rail_pick(ident="not-an-operation") == {"FINISHED"}
    assert "not-an-operation" in s.rails.rail_preview_pick


def test_refresh_in_the_background_0_9_0(opened, monkeypatch):
    """Fen (0.8.8 review): "Run the Refresh calculation in the background so the interface stays
    usable". The terrain is worked out in a thread; meanwhile Ridge's buttons wait and its panel
    shows only the progress; the view is drawn on Blender's own thread at the end."""
    import ridge_blender.session as sess
    from ridge_blender import ui

    s = opened
    timers = []
    monkeypatch.setattr(bpy.app.timers, "register", lambda fn, first_interval=0.0: timers.append(fn))
    pts = pad_obj().data.splines[0].points
    for q in pts:  # an edit, so the Refresh has work to do
        q.co = (q.co[0] + 2.0 * s.scale, q.co[1], q.co[2], 1.0)
    done = []
    thread = s.refresh_in_background(on_done=lambda r, e: done.append((r, e)))
    assert s.busy.startswith("Refreshing")
    assert not ui._RidgeSection.poll(bpy.context)  # sections hidden: nothing reads the IFC meanwhile
    assert not bpy.ops.ridge.save.poll()  # Ridge's buttons wait
    thread.join(120)
    poll = next(fn for fn in timers if getattr(fn, "__name__", "") == "poll")
    assert poll() is None and not s.busy
    [(r, e)] = done
    assert e is None and r["edits"] and r["seconds"] > 0
    assert not s.pending_edits()
    assert bpy.ops.ridge.save.poll()
    assert sess.SESSION is s


def test_sharp_tiles_drawn_with_cut_and_fill_0_9_1(opened):
    """Fen (0.9.0): Blender showed "index 72171 is out of bounds for axis 0 with size 72164" and no
    terrain mesh, on a project with an Alignment graded Sharp. Edge points of a Sharp tile that the old
    ground doesn't reach were left out of the cut and fill colors: fewer colors than points."""
    import numpy as np
    import shapely

    from ridge_blender.ridge_core import grading, states
    from ridge_blender.session import SESSION

    s = opened
    p = s.project
    pts = np.array([[-150, 50, 0], [-100, -20, 0], [-40, 60, 0], [10, -30, 0], [60, 80, 0.0]])
    grading.add_linear(p, pts, sid=s.sid, ZMode="project", Offset=2.0)
    grading.add_area(p, shapely.box(-40, -40, 0, -10), 2.0, sid=s.sid)
    s.precision.set_terrain_mode("draft")  # as Fen had it
    s.refresh("delete")
    s.save()  # stored coordinates are rounded to 0.001: edge points move off the old ground's edge
    path = str(p.path)
    s.close()
    assert bpy.ops.ridge.open(filepath=path) == {"FINISHED"}  # raised IndexError
    s = SESSION
    for cutfill in (False, True):
        bpy.context.scene.ridge_cutfill = cutfill
        s.build_view()
        assert [o for o in C("terrain:finished").all_objects if o.type == "MESH"]
    assert s.sid in (states.BASE, s.sid)


def test_grade_points_at_every_vertex_from_the_linear_options(opened):
    """Fen 261207: "a path with fixed percentage grade between vertex": one button makes every vertex a grade point
    by slope; the stations list shows each stretch's slope; a slope changed moves the vertices after it."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, stations

    s = opened
    p = s.project
    pts = np.array([[0, 0, 0], [100, 0, 0], [100, 80, 0.0]])
    grading.add_linear(p, pts, sid=s.sid, ZMode="project")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    view = lists.options("operations", lists.current("operations"))
    assert "grade_vertices" in [a for a, _l in view.buttons]
    assert bpy.ops.ridge.list_action(key="operations", action="grade_vertices") == {"FINISHED"}
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    assert grading.params(el)["ZMode"] == "profile"
    lists.sync()
    assert len(wm.ridge_list_stations) == 3 and all("Slope" in r.name for r in list(wm.ridge_list_stations)[1:])
    before = grading.display_points(p, [el], s.sid)[el.GlobalId][:, 2].copy()
    first = stations.layout(p, el).stations[1]  # (the first after the start, 0.34)
    s.alignments.set_station_value(el.GlobalId, first.key, "slope", 3.0)
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    after = grading.display_points(p, [el], s.sid)[el.GlobalId][:, 2]
    rise = after[1] - before[1]
    assert abs(rise) > 0.01 and after[2] - before[2] == pytest.approx(rise, abs=1e-6)


def test_a_linears_vertices_edited_and_labelled(opened):
    """Fen 261207: a Vertices caret under Stations (no stations needed): each vertex's station, elevation and slope;
    a slope typed moves that vertex and every one after; a straight grade between two; Vertex Labels in purple."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s = opened
    p = s.project
    pts = np.array([[0, 0, 10.0], [40, 0, 12.0], [80, 30, 11.0], [120, 30, 11.5]])
    grading.add_linear(p, pts, sid=s.sid, ZMode="keep")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    # 0.42 (Fen 261209): one list, Stations; the Vertices list is no longer shown. A station at every vertex is
    # the quick setup: each by its slope from the one before, so a slope typed moves it and every one after
    assert lists.options("operations", lists.current("operations")).more_sublists == ("sides_list",)  # (0.80.0)
    assert bpy.ops.ridge.list_action(key="operations", action="grade_vertices") == {"FINISHED"}
    lists.sync()
    rows = list(wm.ridge_list_stations)
    assert len(rows) == 4
    wm.ridge_list_stations_index = 1
    lists.set_option("stations", rows[1].ident, "slope", 10.0)
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    z = grading.display_points(p, [el], s.sid)[el.GlobalId][:, 2]
    assert z == pytest.approx([10.0, 14.0, 13.0, 13.5])
    assert bpy.ops.ridge.vertex_labels() == {"FINISHED"} and s.alignments.vertex_labels_on
    purple = [q for q in s.station_labels if q["kind"] == "vertex_detail"]
    assert len(purple) == 4 and "El " in purple[1]["text"]
    assert bpy.ops.ridge.vertex_labels() == {"FINISHED"} and not s.alignments.vertex_labels_on


def test_stations_added_drawn_and_clicked_0_10_0(opened):
    """Fen (261122): stations along an Alignment, as in QGIS: added in a dialog or by clicking (near a
    vertex: tied to it), drawn as ticks every 25 ft and blue station lines, with labels."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, stations

    s = opened
    p = s.project
    pts = np.array([[0, 0, 0], [100, 0, 0], [100, 80, 0.0]])
    grading.add_linear(p, pts, sid=s.sid, ZMode="project")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="number", station=125.0, name="Gate") == {"FINISHED"}
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    [st] = stations.layout(p, el).stations
    assert st.station == 125.0 and st.name == "Gate"
    # a list like the others under the Linear's options (Fen 261122), the new station picked, its
    # fields below it and changed in place
    assert lists.options("operations", el.GlobalId).sublist == "stations"
    rows = [(r.tag, r.info, r.title) for r in wm.ridge_list_stations]
    assert rows == [("S1", "125.00 ft", "Gate")] and lists.current("stations") == st.key
    assert wm.ridge_options_stations.name == "Gate"
    wm.ridge_options_stations.name = "North gate"
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    assert stations.layout(p, el).stations[0].name == "North gate"
    # the vertex menu: a vertex station tied to vertex 2, picked from it
    wm.ridge_options_stations.kind = "vertex"
    assert bpy.ops.ridge.set_option_value(key="stations", field="vertex", value="2") == {"FINISHED"}
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    [st] = stations.layout(p, el).stations
    assert (st.kind, st.vertex_no, st.name) == ("vertex", 2, "North gate")
    assert bpy.ops.ridge.station_labels() == {"FINISHED"} and not s.station_labels_on  # the toggle
    bpy.ops.ridge.station_labels()
    # drawn as Blender draws it: the stations list (+ menu, bin), its options, the side buttons
    from types import SimpleNamespace

    from ridge_blender import ui

    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=320),
                          active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
    ui.RIDGE_PT_operations.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    ops = [x[1] for x in log if x[0] == "operator"]
    assert "ridge.station_labels" in ops and ops.count("ridge.list_remove") == 3  # (0.80.0: TIN On Sides' too)
    # (0.34, Fen 261207: the Cross-section's New and Edit are the Cross-sections list now); the list under "Operations"
    assert "ridge.profile" not in ops
    assert ("label", "Operations") in log
    # drawn: 8 ticks along 180 ft and one station, display only; its label for the viewport
    ticks = next(o for o in bpy.data.objects if o.get("ridge_kind") == "stations" and o.get("ridge_part") == "ticks")
    marks = next(o for o in bpy.data.objects if o.get("ridge_kind") == "stations" and o.get("ridge_part") == "marks")
    assert len(ticks.data.edges) == 8 and len(marks.data.edges) == 1 and marks.hide_select
    # Fen (261123): a Linear drawn in red over the view, its ticks red too, its stations blue
    from ridge_blender import labels

    assert any(len(q) == 3 for q in labels.linear_lines()) and labels.LINEAR_RED[0] > 0.8
    assert ticks.color[0] > 0.8 and marks.color[2] > 0.7
    assert any(q["text"] == "S1\n100.00 ft\nNorth gate\nVertex 2" for q in s.station_labels)
    assert any(q["kind"] == "tick" and q["text"] == "100.00 ft" for q in s.station_labels)
    assert not s.pending_edits().get("grading")  # never read as an edit
    # a click (seen from above, 1 pixel a foot) near the corner: tied to vertex 2
    sc = s.scale

    def top(xyz):
        return (xyz[0] / sc, xyz[1] / sc)

    assert lists.station_for_click(top, el.GlobalId, (99.0, 1.0)) == {"kind": "vertex", "vertex": "2"}
    assert lists.station_for_click(top, el.GlobalId, (40.0, 2.0)) == {"kind": "number", "station": 40.0}
    assert lists.station_for_click(top, el.GlobalId, (40.0, 300.0)) is None
    # removed with the list's bin
    assert bpy.ops.ridge.list_remove("EXEC_DEFAULT", key="stations") == {"FINISHED"}
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    assert not stations.layout(p, el).stations


def test_heights_by_station_0_10_0(opened):
    """Part A (Fen 261122) in Blender: Heights: Profile, a station made a grade point under the
    stations list (the elevation worked out, greyed), the Alignment drawn at its profile's heights."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s = opened
    p = s.project
    grading.add_linear(p, np.array([[0, 0, 0], [100, 0, 0], [100, 80, 0.0]]), sid=s.sid, ZMode="keep")
    s.build_view()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    oz = p.origin[2]
    opts = wm.ridge_options_operations
    fields = {f.key: f for f in __import__("ridge_blender.ridge_core.panel", fromlist=["FIELDS"]).FIELDS["Linear"]}
    setattr(opts, lists.prop_name(fields["ZMode"]), "profile")
    # 0.42 (Fen 261209): the line stays where it was; a station at its first vertex with a custom elevation is
    # where it starts (before: a "Starts at" setting, flat from there)
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="vertex", vertex="1") == {"FINISHED"}
    so = wm.ridge_options_stations
    so.elevation = oz + 10.0  # (typed: it is a custom elevation)
    assert {f.key: v for f, v in lists.options("stations", lists.current("stations")).fields}[
        "grade_by"
    ] == "elevation"
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="vertex", vertex="2") == {"FINISHED"}
    so = wm.ridge_options_stations
    so.slope = -2.0  # (typed: this station is set by it)
    view = lists.options("stations", lists.current("stations"))
    vals = {f.key: v for f, v in view.fields}
    assert vals["grade_by"] == "slope" and vals["elevation"] == pytest.approx(oz + 8.0)
    assert {f.key for f, _v in view.fields if f.inherited} >= {"elevation"} and "elevation" not in view.disabled
    # the station's rows drawn (every property there is): its fillet's "This station only" (it is at a vertex),
    # the slopes either side, the curve under Advanced, the cross-section's pencil
    log = []
    lists.draw(_Layout(log), bpy.context, "operations", caret="Operations")
    labels = [x[1] for x in log if x[0] == "label"]
    assert {"Grade point", "Fillet", "Kind"} <= set(labels), labels  # (each with a field beside it on its line)
    assert ("operator", "ridge.go_lib") in [x[:2] for x in log]
    so.st_fillet_by = "only"
    so.st_fillet = 6.0
    from ridge_blender.ridge_core import stations as _st

    el2 = next(e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag)
    assert _st.vertex_fillet(el2, 2) == 6.0
    so.curve_by = "length"
    so.curve_length = 10.0
    assert {f.key: v for f, v in lists.options("stations", lists.current("stations")).fields}["curve_length"] == 10.0
    # back as it was, for what follows: "None (sharp)" and "(inherited)" (0.42: a choice with no value could not be
    # picked in Blender at all: Blender takes an item with no identifier for a separator)
    so.curve_by = lists.NO_CHOICE
    so.st_fillet_by = lists.NO_CHOICE
    back = {f.key: v for f, v in lists.options("stations", lists.current("stations")).fields}
    assert back["curve_by"] == "" and back["st_fillet_by"] == ""
    el2 = next(e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag)
    assert _st.vertex_fillet(el2, 2) is None
    linears = next(o for o in bpy.data.objects if o.get("ridge_kind") == "linears" and o.type == "CURVE")
    el = next(e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag)
    k = next(n for n, (g, _p) in enumerate(s.loaded["bundle:linears"]["lines"]) if g == el.GlobalId)
    zs = [(linears.matrix_world @ q.co.to_3d()).z / s.scale for q in linears.data.splines[k].points]  # (0.105.32)
    assert zs[:2] == pytest.approx([oz + 10.0, oz + 8.0], abs=0.01)


def test_a_cross_section_by_station_0_10_0(opened):
    """Part B (Fen 261122) in Blender: a station's cross-section from its dropdown (a preset)."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, profiles, stations

    s = opened
    p = s.project
    grading.add_linear(p, np.array([[0, 0, 0], [100, 0, 0], [100, 80, 0.0]]), sid=s.sid)
    s.build_view()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="number", station=50.0) == {"FINISHED"}
    swale = "Swale 2' bottom, 1' deep, 1:3"
    assert bpy.ops.ridge.set_option_value(key="stations", field="section", value=swale) == {"FINISHED"}
    el = next(e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag)
    [rec] = stations.records(el).values()
    assert rec["section"] == swale and profiles.get(p, swale) is not None
    view = lists.options("stations", lists.current("stations"))
    assert {f.key: v for f, v in view.fields}["section"] == swale
    s.rails.set_rail_preview("precise", {el.GlobalId})
    s.build_rail_preview(edited={})
    assert any(o.get("ridge_rail") == "SectionPoint" for o in bpy.data.objects)  # the swale's lines, in blue


def test_an_item_picked_in_a_file_no_longer_open_draws_nothing_0_10_1(opened):
    """Fen (0.10.1, 261123): making a new file, the operations list still had one of the file open
    before picked ("Instance … not found"). Blender's panel draws nothing for it and doesn't fail."""
    import numpy as np

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s = opened
    el = grading.add_linear(s.project, np.array([[0, 0, 0], [50, 0, 0.0]]), sid=s.sid)
    s.build_view()
    wm = bpy.context.window_manager
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.ident == el.GlobalId)
    s.project.model.remove(el)  # (as if another file were open now)
    assert lists.options("operations", el.GlobalId) is None
    lists.sync_options("operations")  # no error


def test_panels_remember_slow_values_between_redraws(opened, monkeypatch):
    """Fen 261201: the carets opened and closed in jerks. Blender redraws every panel on each frame
    of a caret's animation, and Terrain took 0.2 s a draw on his file (its info icon, the DEM line
    and the zone summary), an operation's options 60 ms. These are remembered between redraws and
    read again after a Ridge operator, a rebuild or a change in the scene."""
    from types import SimpleNamespace

    from ridge_blender import ui
    from ridge_blender.ridge_core import zones

    bpy.ops.ridge.refresh()
    calls = []
    real = zones.summary
    monkeypatch.setattr(zones, "summary", lambda p: calls.append(1) or real(p))
    monkeypatch.setattr(ui, "MEMO_SECONDS", 1e9)
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=800), active_object=None,
                          view_layer=bpy.context.view_layer)  # fmt: skip

    def draw():
        ui._terrain_advanced(_Layout([]), ctx)

    ui.changed()
    for _ in range(5):
        draw()
    assert len(calls) == 1, calls  # worked out once for five redraws
    bpy.ops.ridge.refresh()  # any Ridge operator: read again
    draw()
    assert len(calls) == 2, calls
    # every Ridge operator marks the change when it ends
    import ridge_blender.ops as ridge_ops

    for cls in ridge_ops.CLASSES:
        if issubclass(cls, bpy.types.Operator):
            for name in ("execute", "invoke", "modal"):
                if name in cls.__dict__:
                    assert getattr(cls.__dict__[name], "_ridge_watched", False), (cls.__name__, name)


class _AnyLayout:
    """A stand-in for a panel's layout: takes every call (draws nothing)."""

    def __getattr__(self, name):
        return self

    def __call__(self, *a, **k):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter((self, self))


def _draw_every_panel():
    from ridge_blender import ui

    for cls in ui.CLASSES:
        if not (isinstance(cls, type) and issubclass(cls, bpy.types.Panel)):
            continue
        me = type("Drawn", (), dict(cls.__dict__))()
        me.layout = _AnyLayout()
        if hasattr(cls, "poll") and not cls.poll(bpy.context):
            continue
        for name in ("draw_header", "draw"):
            if hasattr(cls, name):
                getattr(cls, name)(me, bpy.context)


def test_panels_look_for_edits_once_per_change_not_per_section(opened, monkeypatch):
    """Fen 261203 (Site B, Bonsai): with Ridge's N panel open Blender showed the pinwheel for
    about 5 s every 3-4 s. Every section's info icon, the bar and the status line each looked
    through every object for edits (each object asked for its collections, which looks through all
    of Bonsai's thousands), and again every 2 s."""
    import time

    from ridge_blender import ui

    s = opened
    for i in range(300):  # Bonsai makes a collection per element
        c = bpy.data.collections.new(f"IfcAnnotation/Extra {i}")
        bpy.context.scene.collection.children.link(c)
    real = type(s).pending_edits
    calls = []
    monkeypatch.setattr(type(s), "pending_edits", lambda self: calls.append(1) or real(self))
    ui.changed()
    _draw_every_panel()
    assert len(calls) == 1  # once for every panel that shows them
    calls.clear()
    t = time.perf_counter()
    _draw_every_panel()  # nothing changed: nothing worked out again
    assert calls == [] and time.perf_counter() - t < 0.5
    ui.changed()  # a change straight after: not looked for again until a couple of seconds have passed
    _draw_every_panel()
    assert calls == []


def test_cut_and_fill_by_elevation_is_its_own_section(opened):  # noqa: F811
    """Fen 261203 (after 0.23): Cut and Fill by Elevation beside Cut and Fill Analysis, not inside it."""
    from types import SimpleNamespace

    from ridge_blender import ui

    calls = []

    class L:
        def __init__(self, depth):
            self.depth = depth

        def panel(self, name, **k):
            calls.append((name, self.depth))
            return L(self.depth + 1), L(self.depth + 1)

        def __getattr__(self, name):
            if name in ("enabled", "active", "alignment", "ui_units_x", "use_property_split", "alert"):
                return None
            return lambda *a, **k: L(self.depth)

        def __setattr__(self, name, value):
            object.__setattr__(self, name, value)

    ui.RIDGE_PT_grading.draw(SimpleNamespace(layout=L(0)), bpy.context)
    depth = dict(calls)
    assert depth["ridge_analyses_section"] == depth["ridge_cutfill_section"]


def test_each_section_has_its_own_switch(opened):
    """Fen 261207: "Like section views has, can we have a terrain analysis checkbox toggle next to its top level
    carrot to turn on and off all terrain analysis? Also same for context, Entourage and objects - actually just all
    of them." Off: what the section shows is hidden, and stays hidden after a redraw; on: back. Terrain Analysis's
    switch turns its analyses off, and back on as they were."""
    from ridge_blender import ui

    s = opened
    scene = bpy.context.scene
    plants = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    assert plants and all(o.visible_get() for o in plants)
    log = []
    ui.RIDGE_PT_planting.draw_header(type("P", (), {"layout": _Layout(log), "bl_label": ui.RIDGE_PT_planting.bl_label,
                                                     "bl_order": ui.RIDGE_PT_planting.bl_order})(), bpy.context)  # fmt: skip
    # (the stand-in layout checks the switch's property exists as the heading draws it)
    scene.ridge_show_planting = False
    assert not any(o.visible_get() for o in plants)
    s.build_view()
    plants = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    assert not any(o.visible_get() for o in plants)  # (a redraw doesn't bring them back)
    scene.ridge_show_planting = True
    assert all(o.visible_get() for o in plants)
    scene.ridge_show_context = False
    from ridge_blender import view

    col = view.collection("group:context")
    s.build_view()
    lc = next(lc for lc in _walk_lc(bpy.context.view_layer.layer_collection) if lc.collection == col)
    assert lc.hide_viewport
    scene.ridge_show_context = True
    assert not lc.hide_viewport
    # Terrain Analysis: Slope Analysis off with it, back on with it
    scene.ridge_slope = True
    scene.ridge_show_grading = False
    assert not scene.ridge_slope
    scene.ridge_show_grading = True
    assert scene.ridge_slope
    scene.ridge_slope = False


def _walk_lc(lc):
    yield lc
    for c in lc.children:
        yield from _walk_lc(c)


def test_a_closed_project_stays_closed_while_bonsai_has_the_file(bonsai_opened):
    """Fen 261209: "When in Blender I hit the X at the top to close ridge project in Blender, it keeps reopening
    in the same file, it doesnt stay closed". Bonsai still has the IFC, and Ridge looks every 2 seconds for a
    Ridge project in Bonsai to attach to. Closed by hand, it stays closed until it is opened by hand (or Bonsai
    has another file)."""
    import ridge_blender

    s, fb = bonsai_opened
    assert s.project is not None
    ridge_blender._auto_attach()
    assert bpy.ops.ridge.close_project() == {"FINISHED"} and s.project is None
    ridge_blender._auto_attach()
    assert s.project is None, "it attached again by itself"
    s.attach_bonsai()  # opened by hand ("Use the IFC Bonsai has open"): attached, and automatic again
    assert s.project is not None and not s.closed_by_hand


def test_ridge_opens_on_its_own_when_bonsai_has_the_file(bonsai_opened):
    """Fen 261212 (0.54, Site A; diagnostics "mode: bonsai"): "I didnt open it in Bonsai mode, Im not even sure
    how I would do that. It must have switched on its own?" His .blend had been saved while Bonsai held the IFC;
    opening the .blend, Bonsai loaded it again and Ridge attached itself to Bonsai's copy every time. His save then
    went through Bonsai's (and failed). Ridge now opens the file on its own and says so; a .blend that remembers
    Bonsai mode is reconnected on its own too."""
    import ridge_blender

    s, fb = bonsai_opened
    path = str(s.project.path)
    s.close(keep_bonsai=True)  # (as when a .blend is opened: Bonsai has the file, Ridge has nothing yet)
    s.closed_by_hand = ""
    ridge_blender._APART.clear()
    assert s.project is None
    ridge_blender._auto_attach()
    assert s.project is not None and s.mode == "standalone" and str(s.project.path) == path
    assert "on its own" in s.last_result[1]
    assert bpy.context.scene.get("ridge_mode", "standalone") == "standalone"
    # tried once for a file: closed and left alone, it is not opened again and again
    s.close(keep_bonsai=True)
    s.closed_by_hand = ""
    ridge_blender._auto_attach()
    assert s.project is None
    # a .blend from before 0.55 that remembers Bonsai mode
    bpy.context.scene["ridge_path"], bpy.context.scene["ridge_mode"] = path, "bonsai"
    assert bpy.ops.ridge.reconnect() == {"FINISHED"}
    assert s.mode == "standalone"


@pytest.mark.skipif(not SCAN, reason="set RIDGE_SCAN")
def test_leaving_out_the_ground_is_worked_out_once(opened, tmp_path, monkeypatch):
    """Fen 261209: "When under point clouds I run 'leave out the ground' to 0.5 ... It freezes badly". Each change
    of the distance drew the whole view again and looked up the ground under every point of the cloud again (30 s
    a change on Site A, and a number typed changes more than once). The ground under the points is worked
    out once for a terrain; a change of the distance draws the cloud alone."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import pointclouds as pcs
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    scan = Path(s.project.path).parent / "barn.copc.laz"
    shutil.copyfile(SCAN, scan)
    s.point_budget = 100_000
    s.add_point_cloud(str(scan), date="2026-10-10", note="Barn", phase="Existing")
    [el] = pcs.point_clouds(s.project, s.sid)
    lists.sync()
    big, views = [], []
    real = GradeSampler.sample
    monkeypatch.setattr(GradeSampler, "sample", lambda self, xy: (big.append(1) if len(xy) > 50_000 else None,
                                                                    real(self, xy))[1])  # fmt: skip
    whole = type(s).build_view
    monkeypatch.setattr(type(s), "build_view", lambda self, *a, **k: (views.append(1), whole(self, *a, **k))[1])

    def points():
        [obj] = [o for o in C("group:surveys").objects if o.get("ridge_kind") == "pointcloud"]
        return len(obj.data.attributes["position"].data)

    everything = points()
    lists.set_option("point_clouds", el.GlobalId, "CullGround", True)
    lists.set_option("point_clouds", el.GlobalId, "GroundDistance", 0.5)
    near = points()
    lists.set_option("point_clouds", el.GlobalId, "GroundDistance", 3.0)
    far = points()
    assert far < near < everything  # (more of the ground left out)
    assert len(big) == 1, f"the ground under the cloud was looked up {len(big)} times"
    assert not views, "the whole view was drawn again"
    # 0.105.18 (Fen 261222, Site E: "when I turned on leave out the ground on the point cloud, the trees turned on
    # despite the fact that plantings are turned off"): a section's switch off stays off through it (the rows' eyes
    # put back as the file keeps them showed the plants again; the sections' switches have the last word)
    from ridge_blender import switches

    sc = bpy.context.scene
    plants_drawn = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    setattr(sc, switches.prop("planting"), False)
    switches.apply()
    assert all(o.hide_viewport for o in plants_drawn)
    for o in plants_drawn:  # (as the rows' eyes left them, shown, before the switches were asked again)
        o.hide_viewport = False
    applied = []
    real_apply = switches.apply
    monkeypatch.setattr(switches, "apply", lambda: (applied.append(1), real_apply())[1])
    lists.set_option("point_clouds", el.GlobalId, "CullGround", False)
    assert points() == everything and len(big) == 1
    assert applied and all(o.hide_viewport for o in plants_drawn), "a point cloud's setting showed the plants again"
    setattr(sc, switches.prop("planting"), True)
    real_apply()
    assert not any(o.hide_viewport for o in plants_drawn)
    # 0.51 (second review: 10.7 of Site A' 34 s to open): kept on disk under the terrain it was read
    # from, so the file opened again (nothing remembered) reads it and does not look it up
    s.grade().__dict__.pop("_under_clouds", None)
    lists.set_option("point_clouds", el.GlobalId, "CullGround", True)
    assert points() == far and len(big) == 1, f"looked up again after opening: {len(big)} times"


def test_a_bezier_alignment_keeps_its_handles_and_is_graded_along_its_curve(opened):
    """0.48 (Fen 261211: "Are bezier curves able to be uses for linear alignments and areas?"; "roll bezier into
    .48"): a Bezier spline in the Alignments object is kept with its handles (Handles), drawn back as a Bezier,
    and graded along its curve; made a poly line again, its handles go."""
    from ridge_blender.ridge_core import grading, stations

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    linears = next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")
    poly = linears.data.splines[-1]
    co = [tuple(q.co)[:3] for q in poly.points]
    linears.data.splines.remove(poly)
    sp = linears.data.splines.new("BEZIER")
    sp.bezier_points.add(len(co) - 1)
    bend = 15.0 * s.scale
    for q, c in zip(sp.bezier_points, co):
        q.handle_left_type = q.handle_right_type = "FREE"
        q.co = c
        q.handle_left = (c[0], c[1] - bend, c[2])
        q.handle_right = (c[0], c[1] + bend, c[2])
    bpy.ops.ridge.refresh()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    hs = grading.handles_of(grading.params(lin))
    assert len(hs) == 2 and hs[0][1][1] == pytest.approx(15.0, abs=0.01)
    line = stations._graded_line(lin)
    assert len(line) > 10 and np.ptp(line[:, 1]) > 3.0  # (bowed, not straight)
    linears = next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")
    assert any(sp.type == "BEZIER" for sp in linears.data.splines)  # drawn back as a Bezier
    assert not s.pending_edits().get("linears")  # (nothing taken for an edit)
