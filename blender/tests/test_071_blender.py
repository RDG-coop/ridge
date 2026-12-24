"""0.71.0 in Blender: Structures."""

import importlib.util
from pathlib import Path

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _linked(s, tmp_path):
    spec = importlib.util.spec_from_file_location("architects_ifc", Path(__file__).parents[2] / "core" / "tests"
                                                  / "architects_ifc.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from ridge_blender import lists

    oe, on, oh = s.project.origin
    mm = s.project.length_unit.metres * 1000.0
    (tmp_path / "arch").mkdir()
    path = mod._architects_ifc(tmp_path / "arch" / "House.ifc", (oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)
    assert bpy.ops.ridge.link_model(filepath=str(path)) == {"FINISHED"}
    return lists.current("buildings")


def _parts(guid):
    from ridge_blender import scan_view

    return [o for o in bpy.data.objects if o.get(scan_view.BUILDING) == guid and o.get("ridge_part") != "opening"]


def test_a_linked_building_moved_and_turned_in_the_view_is_kept(opened, tmp_path):  # noqa: F811
    """Fen 261215: "be able to move it in Blender in XYZ"; each building in a sub collection of its own; Select its
    objects; Label structures; its Scale."""
    from mathutils import Matrix
    from ridge_blender import lists
    from ridge_blender.ridge_core import fromscan, linked

    s = opened
    guid = _linked(s, tmp_path)
    b = s.project.model.by_guid(guid)
    parts = _parts(guid)
    assert parts
    # its own sub-collection under Structures' buildings, named after it
    cols = {c.name for o in parts for c in o.users_collection}
    assert cols == {b.Name}
    # Select its objects
    assert bpy.ops.ridge.list_action(key="buildings", action="building_select") == {"FINISHED"}
    assert {o.name for o in bpy.context.selected_objects} == {o.name for o in parts}
    # 0.105.15 (Fen 261222: "selecting a building in the list doesn't select it in the viewport and layers - needs
    # to"): picking its row selects them too
    from ridge_blender import lists

    for o in parts:
        o.select_set(False)
    lists.select_in_view(bpy.context, "buildings", guid)
    assert {o.name for o in bpy.context.selected_objects} == {o.name for o in parts}
    before = np.vstack([q["verts"] for q in fromscan.shapes(s.project, b)])
    sc = s.scale
    # G: 5 east, 2 up; R: 90° about the origin
    m = Matrix.Rotation(np.pi / 2, 4, "Z")
    m.translation = (5.0 * sc, 0.0, 2.0 * sc)
    for o in parts:  # (0.105.35: each part's origin is under the model, so the move is put on top of where it is)
        o.matrix_world = m @ o.matrix_world
    assert s.pending_edits().get("buildings moved") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    p = linked.params(b)
    assert p["Rotation"] == pytest.approx(90.0, abs=1e-3) and p["ShiftZ"] == pytest.approx(2.0, abs=1e-3)
    after = np.vstack([q["verts"] for q in fromscan.shapes(s.project, b)])
    want = np.column_stack([-before[:, 1] + 5.0, before[:, 0], before[:, 2] + 2.0])
    assert np.abs(after - want).max() < 1e-3  # (where it was put)
    # drawn there itself; 0.105.35 (Fen 261223: "when you select them all, their origin is still at the 0,0,0"):
    # every part's origin is one point under the model, at its foot, not the world's zero
    at = {tuple(round(v, 3) for v in o.matrix_world.translation) for o in _parts(guid)}
    lo, hi = after.min(axis=0) * sc, after.max(axis=0) * sc
    assert len(at) == 1 and np.allclose(next(iter(at))[:2], ((lo + hi) / 2)[:2], atol=0.01 * sc + 1e-3)
    assert all(np.allclose(np.array(o.matrix_world)[:3, :3], np.eye(3), atol=1e-6) for o in _parts(guid))
    assert not s.pending_edits()
    # Label structures: its name over it
    bpy.context.scene.ridge_structure_labels = True
    assert any(t == b.Name for t, _xyz in s.building_label_texts)
    # Scale
    s.structures.set_building_option(guid, "Scale", 0.5)
    small = np.vstack([q["verts"] for q in fromscan.shapes(s.project, b)])
    assert np.ptp(small[:, 2]) == pytest.approx(np.ptp(after[:, 2]) * 0.5, rel=1e-6)
    assert "Scale" in [f.key for f, _v in s.structures.building_options(guid).fields]
    assert lists.current("buildings") == guid


def test_a_shape_drawn_in_blender_is_made_a_building_part(opened):  # noqa: F811
    """Fen 261215: "when I draw a cube to act as a floor, i get the following error ... If the object isnt an IFC
    object, could it bring up a pulldown for what it is and convert it to a generic IFC of that type?"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import structures

    s = opened
    guid = s.structures.new_building()
    lists.sync()
    assert lists.select("buildings", guid)
    bpy.ops.mesh.primitive_cube_add(size=2.0 * s.scale, location=(0.0, 0.0, (s.project.origin[2] + 1.0) * s.scale))
    cube = bpy.context.active_object.name
    assert bpy.ops.ridge.structure_add(what="SLAB") == {"FINISHED"}
    b = s.project.model.by_guid(guid)
    slabs = [e for e in structures.parts(b) if e.is_a("IfcSlab")]
    assert len(slabs) == 1 and slabs[0].PredefinedType == "FLOOR"
    assert cube not in bpy.data.objects  # (now in the IFC: drawn by Ridge with the building's parts)
    assert _parts(guid), "the slab isn't drawn"
    # 0.105.24 (Fen 261222: "When I select it theres no outline or gadgets. So I was able to enter edit mode and
    # selected all its points and moved it, changed the shape, made a roof ... Then when I hit refresh, it totally
    # reset the buildings location and scale, undid all the work I did"). Its origin is under its own middle, at its
    # foot; moved and scaled as an object, and reshaped point by point, it is what Refresh keeps: in the IFC and in
    # the view; and a Refresh after that changes nothing more.
    from mathutils import Matrix
    from ridge_blender import scan_view
    from ridge_blender.ridge_core import fromscan

    (part,) = _parts(guid)
    sc, oz = s.scale, s.project.origin[2]
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (0.0, 0.0, oz), atol=1e-4)
    assert not scan_view.reshaped(s) and s.pending_edits().get("buildings moved", 0) == 0
    part.matrix_world = Matrix.Translation((30.0 * sc, 20.0 * sc, 0.0)) @ part.matrix_world @ Matrix.Scale(2.0, 4)
    top = [v for v in part.data.vertices if v.co.z > 1e-6]
    for v in top:  # (a roof: its top pinched to a ridge)
        v.co.y *= 0.1
    part.data.update()
    assert scan_view.reshaped(s) == [part] and s.pending_edits()["buildings moved"] == 1
    want = scan_view._world(part) / sc - (0.0, 0.0, oz)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    (shape,) = fromscan.shapes(s.project, b)
    got = np.asarray(shape["verts"], float)
    assert got.shape == want.shape and np.allclose(np.sort(got, axis=0), np.sort(want, axis=0), atol=1e-3)
    assert np.ptp(got[:, 0]) == pytest.approx(4.0, abs=1e-3) and got[:, 0].mean() == pytest.approx(30.0, abs=1e-3)
    (part,) = _parts(guid)
    assert np.allclose(
        np.sort(scan_view._world(part) / sc - (0.0, 0.0, oz), axis=0), np.sort(want, axis=0), atol=1e-3
    )
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (30.0, 20.0, oz), atol=1e-3)  # (its origin)
    assert not scan_view.reshaped(s)
    data = part.data.name
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    (part,) = _parts(guid)
    assert part.data.name == data and not scan_view.reshaped(s)  # (nothing drawn again, nothing waiting)
    # 0.105.24 (Fen 261222: "create a new design state, and in that new iteration, move that cube. When I then switch
    # back to base, the cube stays where it was in the iteration ... Doesnt seem to respond to the design states"):
    # moved in an iteration it is moved there only; Base has it where it was; back in the iteration, where it was put
    from ridge_blender.ridge_core import states

    base = s.sid
    it = states.create_state(s.project, "Option B", parent=base)
    s.set_state(it)
    (part,) = _parts(guid)
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (30.0, 20.0, oz), atol=1e-3)  # (as Base's)
    part.matrix_world = Matrix.Translation((-50.0 * sc, 0.0, 0.0)) @ part.matrix_world
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    (part,) = _parts(guid)
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (-20.0, 20.0, oz), atol=1e-3)
    s.set_state(base)
    (part,) = _parts(guid)
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (30.0, 20.0, oz), atol=1e-3)
    assert len(fromscan.shapes(s.project, b)) == 1 and len(fromscan.shapes(s.project, b, it)) == 1
    s.set_state(it)
    (part,) = _parts(guid)
    assert np.allclose(np.array(part.matrix_world.translation) / sc, (-20.0, 20.0, oz), atol=1e-3)
    part.matrix_world = Matrix.Translation((0.0, 5.0 * sc, 0.0)) @ part.matrix_world  # (again there: no second copy)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert len(fromscan.shapes(s.project, b, it)) == 1 and len(structures.parts(b)) == 2
    s.set_state(base)


def test_a_plan_cuts_the_model_and_looks_down_on_it(opened):  # noqa: F811
    """Fen 261215: "draw a rectangle and assign it an elevation, it could cut a plan view through the plane looking
    down"; Sections renamed."""
    import shapely
    from ridge_blender import lists, section_solid, ui
    from ridge_blender.ridge_core import plans, structures

    s = opened
    assert ui.RIDGE_PT_plans.bl_label == "Plans" and ui.RIDGE_PT_sections.bl_label == "Sections"
    z0 = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    b = s.project.model.by_guid(s.structures.new_building())
    v = np.array([[0, 0, 0], [10, 0, 0], [10, 8, 0], [0, 8, 0], [0, 0, 9], [10, 0, 9], [10, 8, 9], [0, 8, 9]], float)
    v += (-5.0, -4.0, z0 - 1.0)
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.make_part(s.project, b, "WALL", "Box", v, f)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    bpy.ops.mesh.primitive_plane_add(size=40.0 * s.scale, location=(0.0, 0.0, 0.0))
    assert bpy.ops.ridge.kept_add(key="plans", how="plan_selected") == {"FINISHED"}
    ident = lists.current("plans")
    assert ident and bpy.context.scene.ridge_plans_on and lists.in_use("plans", ident)
    assert section_solid.plan_on(s) and section_solid.blocks(s, None)
    top = plans.plan(s.project, ident)["elevation"] * s.scale
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    assert copies, "nothing cut"
    for o in copies:  # (nothing above the plan's level is left)
        zs = [(o.matrix_world @ vv.co).z for vv in o.data.vertices]
        assert max(zs) <= top + 0.05 * s.scale  # (a capped solid's cut face stands a hair in front: CAP_AHEAD_M)
    assert any(o.get("ridge_section_kind") == "scan_building" for o in copies)  # (the building cut at the level)
    assert bpy.ops.ridge.list_action(key="plans", action="plan_camera") == {"FINISHED"}
    cam = bpy.context.scene.camera
    assert cam is not None and cam.data.type == "ORTHO" and cam.location.z > top
    bpy.context.scene.ridge_plans_on = False
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    del shapely


def test_select_its_objects_with_bonsai_installed_but_not_used(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261215 (0.71.0, Bonsai installed, Ridge on its own): Select its objects on a linked building said
    "RuntimeError: Instance with GlobalId '14621Io7XDMQfyqc4PLqIQ' not found": it asked for the architect's parts in
    Ridge's IFC. It selects Ridge's drawing of them."""
    from ridge_blender import display

    class Tool:
        class Ifc:
            @staticmethod
            def get_object(el):
                return None

            @staticmethod
            def get_entity(obj):
                return None

    monkeypatch.setattr(display, "bonsai_tool", lambda: Tool)
    s = opened
    guid = _linked(s, tmp_path)
    assert bpy.ops.ridge.list_action(key="buildings", action="building_select") == {"FINISHED"}
    assert {o.name for o in bpy.context.selected_objects} == {o.name for o in _parts(guid)}


def test_draw_new_makes_a_plan_at_once_and_its_outline_reshapes_it(opened):  # noqa: F811
    """Fen 261215 (0.71.0): "In plans when I click Draw a new plan, it creates a new shape, but then the shape never
    becomes a plan, the list remains empty"."""
    from ridge_blender import lists, plan_view
    from ridge_blender.ridge_core import plans

    s = opened
    assert bpy.ops.ridge.kept_add(key="plans", how="plan_draw") == {"FINISHED"}
    items = lists.items("plans")
    assert len(items) == 1
    ident = items[0].id
    obj = next(o for o in bpy.data.objects if o.get(plan_view.PLAN) == ident)
    before = plans.plan(s.project, ident)["geom"].area
    for v in obj.data.vertices:  # (reshaped: twice as wide)
        v.co.x *= 2.0
    assert s.pending_edits().get("plans reshaped") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert plans.plan(s.project, ident)["geom"].area == pytest.approx(before * 2.0, rel=0.05)
    assert not s.pending_edits().get("plans reshaped")  # (0.79.0: once taken, as kept to 4 decimals, not again)
    lists.select("plans", ident)
    assert bpy.ops.ridge.list_remove(key="plans") == {"FINISHED"}
    assert not [o for o in bpy.data.objects if o.get(plan_view.PLAN) == ident]


def test_the_rest_is_drawn_faintly_over_the_plan(opened):  # noqa: F811
    """Fen 261215: "if it were possible with the plan to have the full model visible over the plan at say 20% opacity,
    with that opacity able to be selected"."""
    from ridge_blender import lists, section_solid
    from ridge_blender.ridge_core import plans

    s = opened
    bpy.ops.mesh.primitive_plane_add(size=40.0 * s.scale, location=(0.0, 0.0, 0.0))
    assert bpy.ops.ridge.kept_add(key="plans", how="plan_selected") == {"FINISHED"}
    ident = lists.current("plans")
    top = plans.plan(s.project, ident)["elevation"] * s.scale
    ghosts = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]
    assert ghosts, "nothing of the rest drawn"
    for g in ghosts:
        assert min((g.matrix_world @ v.co).z for v in g.data.vertices) >= top - 1e-3
        assert g.material_slots[0].link == "OBJECT" and abs(g.color[3] - 0.2) < 1e-6
    lists.set_option("plans", ident, "GhostOpacity", 50.0)
    from ridge_blender import stage

    stage.update(s)
    assert all(abs(g.color[3] - 0.5) < 1e-6 for g in bpy.data.objects if g.get("ridge_kind") == section_solid.GHOST)
    lists.set_option("plans", ident, "Ghost", False)
    stage.update(s)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.GHOST]


def test_the_soils_show_in_a_project_with_nothing_graded(opened):  # noqa: F811
    """Fen 261215 (Site D, a new project): "the soils arent showing". With nothing graded Blender draws the ground
    once, as Starting; the ground's solid hung only from the ending terrain, so there was none."""
    from ridge_blender import ground_view, stage

    s = opened
    bpy.context.scene.ridge_soils_on = True
    bpy.context.scene.ridge_terrain_view = "EXISTING"  # (the starting terrain drawn)
    s.build_view()
    for o in [o for o in bpy.data.objects if o.get("ridge_kind") == "terrain:finished"]:  # (as with nothing graded)
        bpy.data.objects.remove(o, do_unlink=True)
    assert any(o.get("ridge_kind") == "terrain:existing" for o in bpy.data.objects)
    assert ground_view.terrain_kind() == "terrain:existing"
    stage.update(s, force=True)
    grounds = [o for o in bpy.data.objects if o.get("ridge_kind") == ground_view.GROUND]
    assert grounds and len(grounds[0].data.polygons)
    bpy.context.scene.ridge_terrain_view = "FINISHED"


def test_check_the_view_knows_a_plan_cuts(opened):  # noqa: F811
    """0.72.0: with a plan cutting, Check the view said "cut copies left with nothing cutting": it knew sections and
    the work area only. And the faint rest over a plan goes with the plan."""
    from ridge_blender import section_solid, selfcheck, stage

    s = opened
    bpy.ops.mesh.primitive_plane_add(size=40.0 * s.scale, location=(0.0, 0.0, 0.0))
    assert bpy.ops.ridge.kept_add(key="plans", how="plan_selected") == {"FINISHED"}
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    assert not [p for p in selfcheck.problems(s) if "nothing cutting" in p or "faint copies" in p]
    bpy.context.scene.ridge_plans_on = False
    stage.update(s, force=True)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") in (section_solid.COPY, section_solid.GHOST)]
    assert not [p for p in selfcheck.problems(s) if "nothing cutting" in p or "faint copies" in p]


def test_a_pick_in_the_view_picks_its_row_and_a_plants_row_selects_the_plant(opened):  # noqa: F811
    """0.105.25 (Fen 261222: "thats how Id like all lists to work. IN blender select the geometry ... Right now plants
    dont seem to be working that way"; and "it should go the other way too. Selecting a plant in the viewport in
    blender should open up the plants tab and go to the item in the list so its settings are up. Same with buildings,
    etc"). A single plant's row selects that plant's object (a species' row selected its plants, one plant's own row
    nothing). A building's part made active in the view picks the building in Structures and shows the Anthro tab; a
    plant picked there shows Bio."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    wm = bpy.context.window_manager
    guid = s.structures.new_building()
    lists.sync()
    lists.select("buildings", guid)
    bpy.ops.mesh.primitive_cube_add(size=2.0 * s.scale, location=(0.0, 0.0, (s.project.origin[2] + 1.0) * s.scale))
    assert bpy.ops.ridge.structure_add(what="SLAB") == {"FINISHED"}
    (part,) = _parts(guid)
    oak = plants.add_species(s.project, "Pick oak")
    grade = GradeSampler(s.project, s.sid)
    a = plants.place_plant(s.project, oak, 12.0, 4.0, grade)
    b = plants.place_plant(s.project, oak, 20.0, 4.0, grade)
    s.build_view()
    lists.sync()
    objs = {o.get("ridge_guid"): o for o in s.plant_objects()}
    # the list to the view: one plant's own row selects that plant alone
    s.plants.reveal_plant(a.GlobalId)
    lists.sync_list("plants")
    assert lists.select("plants", a.GlobalId)
    assert [o.get("ridge_guid") for o in bpy.context.selected_objects] == [a.GlobalId]
    # the view to the list: a building's part, then a plant
    wm.ridge_tab = "general"
    lists.select("buildings", "")
    for o in bpy.context.selected_objects:
        o.select_set(False)
    part.select_set(True)
    bpy.context.view_layer.objects.active = part
    lists.follow_view_selection()
    assert lists.current("buildings") == guid and wm.ridge_tab == "anthro"
    part.select_set(False)
    objs[b.GlobalId].select_set(True)
    bpy.context.view_layer.objects.active = objs[b.GlobalId]
    lists.follow_view_selection()
    assert lists.current("plants") == b.GlobalId and wm.ridge_tab == "bio"


def test_contours_are_not_drawn_inside_what_the_draw_order_puts_over_them(opened):  # noqa: F811
    """0.105.26 (Fen 261222: "a draw order list for major elements where the order matters ... buildings would be at
    the top with nothing over them. Right now contours come through buildings and its very confusing"). With
    Structures over Contours (Ridge's own order) a contour is left out where it lies inside a building's outline;
    with Contours moved over Structures in Interface › Draw order it is drawn there again."""
    import shapely
    from ridge_blender import display, ui
    from ridge_blender.ridge_core import draworder

    s = opened
    guid = s.structures.new_building()
    from ridge_blender import lists

    lists.sync()
    lists.select("buildings", guid)
    oz, sc = s.project.origin[2], s.scale
    z0 = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    bpy.ops.mesh.primitive_cube_add(size=30.0 * sc, location=(0.0, 0.0, (oz + z0 + 15.0) * sc))
    assert bpy.ops.ridge.structure_add(what="WALL") == {"FINISHED"}
    cover, key = display._contours_hidden_under(s)
    assert cover is not None and key and cover.contains(shapely.Point(0.0, 0.0)) and cover.area > 500.0

    def inside():
        n = 0
        for o in bpy.data.objects:
            if o.get("ridge_kind") != "contours":
                continue
            co = np.array([v.co[:] for v in o.data.vertices]) / sc
            if len(co):
                n += int(shapely.contains_xy(shapely.box(-13, -13, 13, 13), co[:, 0], co[:, 1]).sum())
        return n

    s.build_view()
    assert inside() == 0
    assert [k for k, _l in s.draw_order_rows()][0] == "structures"
    for _ in range(3):  # (Contours up over Plants, Objects and Structures)
        lists.select("draw_order", "contours")
        assert bpy.ops.ridge.list_move(key="draw_order", step=-1) == {"FINISHED"}
    assert draworder.order(s.project)[-1] == "contours" and display._contours_hidden_under(s) == (None, "")
    assert inside() > 0
    assert hasattr(bpy.types, ui.panel_id("RIDGE_PT_draw_order"))
    for _ in range(3):
        assert bpy.ops.ridge.list_move(key="draw_order", step=1) == {"FINISHED"}
    assert draworder.order(s.project) == list(draworder.DEFAULT)


def test_a_qgis_raster_is_draped_on_the_ground(opened, tmp_path):  # noqa: F811
    """0.105.28 (Fen 261222: "raster context ... draped on the terrain"). A raster kept in the project (QGIS's
    picture of a raster layer) is a mesh on the ground, a little above it, the picture on it, under Context; a
    redraw with nothing changed leaves it as it is; its eye hides it; taken off, it is gone."""
    from ridge_blender import raster_view
    from ridge_blender.ridge_core import ctxrasters

    s = opened
    p = s.project
    if p.path is None:
        p.save(tmp_path / "site.ifc")
    path = ctxrasters.file_for(p, "Aerial")
    img = bpy.data.images.new("ridge_test_aerial", 8, 8)
    img.filepath_raw, img.file_format = str(path), "PNG"
    img.save()
    bpy.data.images.remove(img)
    ident = s.keep_raster("Aerial", path, (-40.0, -30.0, 40.0, 30.0))
    s.build_view()
    obj = raster_view._objects()[ident]
    assert obj.name == "Raster: Aerial" and obj.get("ridge_kind") == "context_raster" and obj.hide_select
    sc, oz = s.scale, p.origin[2]
    co = np.array([v.co[:] for v in obj.data.vertices]) / sc
    assert abs(co[:, 0].min() + 40.0) < 1e-3 and abs(co[:, 0].max() - 40.0) < 1e-3
    z = np.asarray(s.grade().sample(co[:, :2]), float) + oz
    # (a tenth of a foot over the ground, and over the ground round each corner: never under it)
    assert (co[:, 2] - z > 0.1 - 0.02).all() and (co[:, 2] - z < 6.0).all()
    uv = np.array([d.uv[:] for d in obj.data.uv_layers[0].data])
    assert uv.min() >= -1e-6 and uv.max() <= 1 + 1e-6 and len(obj.data.materials) == 1
    tex = obj.data.materials[0].node_tree.nodes["ridge_picture"]
    assert tex.image is not None and bpy.path.abspath(tex.image.filepath).endswith("Aerial.png")
    mesh = obj.data.name
    s.build_view()  # (nothing changed: nothing made again)
    assert raster_view._objects()[ident].data.name == mesh
    assert bpy.ops.ridge.raster(ident=ident, what="eye") == {"FINISHED"}
    assert ident not in raster_view._objects() and s.raster_rows()[0]["hidden"]
    assert bpy.ops.ridge.raster(ident=ident, what="eye") == {"FINISHED"} and ident in raster_view._objects()
    assert bpy.ops.ridge.raster(ident=ident, what="remove") == {"FINISHED"}
    assert s.raster_rows() == [] and raster_view._objects() == {} and path.exists()


def test_an_alignments_vehicle_is_drawn_with_the_rail_preview(opened):  # noqa: F811
    """0.105.29 (Fen 261222: "a Vehicle setting on each Alignment shown with the rail preview"; Lib › Vehicles). Lib's
    list has Ridge's two vehicles and takes a new one; an Alignment given a vehicle has the ground it covers drawn
    as one more rail of the preview, drawn again when the vehicle changes, empty again without one."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, vehicles

    s = opened
    p = s.project
    lists.sync()
    assert [i.name for i in s.kept_items("vehicles")][:2] == [v["name"] for v in vehicles.defaults()]
    new = s.kept_add("vehicles", "vehicle_new")
    assert len(s.kept_items("vehicles")) == 3 and s.kept_options("vehicles", new).fields[0][0].key == "length"
    s.kept_list("vehicles").remove(s, new)
    from ridge_blender.ridge_core import profiles

    # (the fixture has no open Alignment: a drive, with one corner)
    el = grading.add_linear(p, [(-60.0, -40.0, 0.0), (20.0, -40.0, 0.0), (20.0, 40.0, 0.0)], sid=s.sid, Fillet=30.0,
                            profile=profiles.Profile("Drive", 12.0, 12.0, 3.0, 3.0))  # fmt: skip
    assert s._takes_vehicle(el)
    was = s.rails.rail_preview_scope
    s.rails.set_rail_preview("precise")
    s.rails.set_rail_preview_scope("all")  # (every operation shown: the list's own pick is the rows selected)

    def points(rail):
        o = next((o for o in bpy.data.objects if o.get("ridge_kind") == "rail_preview" and o.get("ridge_rail") == rail),
                 None)  # fmt: skip
        return 0 if o is None else sum(len(sp.points) for sp in o.data.splines)

    s.build_view()
    assert points("BaseEdge") > 0 and points("VehiclePath") == 0
    key = s.rails.rail_preview_key()
    assert s.set_operation_option(el.GlobalId, "Vehicle", "car") == el.GlobalId
    assert s.rails.rail_preview_key() != key  # (drawn again: its vehicle's path is part of what is shown)
    s.build_view()
    assert points("VehiclePath") > 20
    said = s.rails.rail_preview()[el.GlobalId]["vehicle"]
    assert said.startswith("Passenger car") and said in s.operation_options(el.GlobalId).lines
    s.set_operation_option(el.GlobalId, "Vehicle", "")
    s.build_view()
    assert points("VehiclePath") == 0
    s.rails.set_rail_preview_scope(was)
