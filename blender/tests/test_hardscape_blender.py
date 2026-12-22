"""Hardscape in Blender (0.12, Fen 261123): its layers as solids with true-scale materials in the
Hardscape collection, the terrain cut out exactly under it (nothing sits on the ground to
flicker), its options in the list, and its eye."""

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _terrain_points(sc, oh):
    out = []
    for o in bpy.data.objects:
        if str(o.get("ridge_kind", "")).startswith("terrain:") and o.type == "MESH" and o.visible_get():
            v = np.empty(len(o.data.vertices) * 3, np.float32)
            o.data.vertices.foreach_get("co", v)
            out.append(v.reshape(-1, 3) / sc)
    return np.vstack(out) if out else np.zeros((0, 3))


def test_hardscape_solids_materials_and_the_terrain_cut(opened):  # noqa: F811
    import shapely

    from ridge_blender import lists
    from ridge_blender.ridge_core import hardscape, panel

    s = opened
    sc, oh = s.scale, s.project.origin[2]
    patio = [(-30.0, -20.0), (10.0, -20.0), (10.0, 5.0), (-30.0, 5.0)]
    guid = s.hardscape.add_hardscape("Area", "Patio", "", patio)
    s.build_view()
    objs = [o for o in bpy.data.objects if o.get("ridge_kind") == "hardscape"]
    assert len(objs) == 3  # pavers, bedding sand, gravel base
    assert {o.data.materials[0].name for o in objs} == {f"Ridge hardscape: {m}" for m in ("Pavers", "Bedding sand",
                                                                                          "Gravel base")}  # fmt: skip
    mat = bpy.data.materials["Ridge hardscape: Pavers"]
    assert mat.use_nodes and any(n.type == "TEX_BRICK" for n in mat.node_tree.nodes)  # a pattern at true scale
    assert all(c.name.startswith("Hardscape") for o in objs for c in o.users_collection)
    # no terrain inside the patio (cut out exactly); all around it still there
    pts = _terrain_points(sc, oh)
    poly = shapely.Polygon(patio)
    inside = shapely.contains_xy(poly.buffer(-0.05), pts[:, 0], pts[:, 1])
    assert not inside.any()
    near = shapely.contains_xy(poly.buffer(5.0).difference(poly.buffer(0.05)), pts[:, 0], pts[:, 1])
    assert near.sum() > 20
    # the list: its row, options, a layer changed redraws it; the eye
    lists.sync()
    rows = [it for it in lists.items("hardscape")]
    assert [(it.name, it.tag) for it in rows] == [("Patio", "H1")]
    view = lists.options("hardscape", guid)
    assert {f.key for f, _v in view.fields} >= {"Follows", "Offset", "Assembly"}
    assert not any(f.key.startswith("Layer") for f, _v in view.fields)  # (0.43: in Lib > Assemblies only)
    lists.set_option("hardscape", guid, "Layer2", panel.NO_LAYER)
    assert s.hardscape.hardscape_pending  # (0.18, Fen 261125: it waits for Refresh)
    s.build_view()
    objs = [o for o in bpy.data.objects if o.get("ridge_kind") == "hardscape"]
    assert len(objs) == 2 and [m for m, _t in hardscape.layers(s.project, s.project.model.by_guid(guid))] == [
        "Pavers", "Gravel base"]  # fmt: skip
    lists.set_shown("hardscape", guid, False)
    assert lists.shown("hardscape", guid) is False
    s.hardscape.remove_hardscape(guid)
    s.build_view()
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "hardscape"]
    pts = _terrain_points(sc, oh)
    assert shapely.contains_xy(poly.buffer(-0.05), pts[:, 0], pts[:, 1]).any()  # the terrain whole again


def test_plant_status_from_the_selected_plants(opened):  # noqa: F811
    """0.13: Kill draws grey, Remove red; a Remove is gone in the phases after (status as events)."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants

    s = opened
    objs = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    if not objs:
        return  # (a site with no plants)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    objs[0].select_set(True)
    t = plants.ifcopenshell.util.element.get_type(s.project.model.by_guid(objs[0]["ridge_guid"]))

    lists.set_option("plants", t.GlobalId, "PlantStatus", "Kill")  # (Fen 261125: a dropdown, not buttons)
    obj = next(o for o in bpy.data.objects if o.get("ridge_guid") == objs[0]["ridge_guid"])
    assert obj["ridge_status"] == "Kill" and tuple(obj.color)[:3] != (1.0, 1.0, 1.0)
    assert plants.plant_type(t) in plants.PLANT_TYPES


def test_planting_area_instances_its_plants_with_geometry_nodes(opened):  # noqa: F811
    """0.14 (Fen 261123): a Planting Area from a closed curve, its plants (Draft blades, then a
    mix) instanced with Geometry Nodes on the points Ridge Core chose; painting its grid keeps the
    paint in the file and the plants follow it."""
    from ridge_blender import lists, planting_view
    from ridge_blender.ridge_core import plantareas, plants

    s = opened
    sc = s.scale
    cu = bpy.data.curves.new("Meadow", "CURVE")
    sp = cu.splines.new("POLY")
    sp.points.add(3)
    for p, (x, y) in zip(sp.points, [(-60, -60), (-30, -60), (-30, -40), (-60, -40)]):
        p.co = (x * sc, y * sc, 0.0, 1.0)
    sp.use_cyclic_u = True
    obj = bpy.data.objects.new("Meadow", cu)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.ridge.add_planting_area(mode="outline") == {"FINISHED"}
    bpy.data.objects.remove(obj)
    [it] = lists.items("planting_areas")
    assert it.tag == "P1" and it.info == "Draft"
    [pa] = [o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area"]
    n = len(pa.data.vertices)
    assert abs(n - 1200) < 40  # 600 sq ft at 2 per sq ft
    mod = pa.modifiers[planting_view.GN]
    assert mod.type == "NODES" and mod.node_group.name == f"{planting_view.GN}: P1"
    dg = bpy.context.evaluated_depsgraph_get()
    inst = sum(1 for d in dg.object_instances if d.is_instance and d.parent and d.parent.original == pa)
    assert inst == n
    # a mix: two plants, each instanced
    a = plants.add_species(s.project, "Carex", botanical_name="Carex pensylvanica", height=1.0, spread=1.0)
    b = plants.add_species(s.project, "Fescue", botanical_name="Festuca rubra", height=1.0, spread=1.0)
    lists.set_option("planting_areas", it.id, "Level", "simple")
    lists.set_option("planting_areas", it.id, "Plant1", a.GlobalId)
    lists.set_option("planting_areas", it.id, "Plant2", b.GlobalId)
    lists.set_option("planting_areas", it.id, "Density", 1.0)
    [pa] = [o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area"]
    kinds = np.empty(len(pa.data.vertices), np.int32)
    pa.data.attributes["ridge_kind"].data.foreach_get("value", kinds)
    assert set(kinds.tolist()) == {0, 1} and abs(len(kinds) - 600) < 25
    mod = pa.modifiers[planting_view.GN]
    ci = next(n for n in mod.node_group.nodes if n.bl_idname == "GeometryNodeCollectionInfo")
    mix_col = ci.inputs["Collection"].default_value
    assert [o.name[:2] for o in mix_col.objects] == ["00", "01"]
    # painting: the grid (fully on inside the outline), half of it wiped
    lists.set_option("planting_areas", it.id, "Mode", "painted")
    el = s.project.model.by_guid(lists.current("planting_areas"))
    from ridge_blender import view

    grid = planting_view.paint(s, el.GlobalId, view.collection("group:planting"))
    g = plantareas.grid(el)
    xy = plantareas.grid_points(el)
    vg = grid.vertex_groups[planting_view.VGROUP]
    vg.add([int(i) for i in np.nonzero(xy[:, 0] > -45.0)[0]], 0.0, "REPLACE")
    new = planting_view.keep_paint(s, grid)
    s.build_view()
    assert plantareas.grid(s.project.model.by_guid(new))["weights"].shape == g["weights"].shape
    [pa] = [o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area"]
    v = np.empty(len(pa.data.vertices) * 3, np.float32)
    pa.data.vertices.foreach_get("co", v)
    assert (v.reshape(-1, 3)[:, 0] / sc).max() < -44.0 and 200 < len(pa.data.vertices) < 400
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "planting_paint"]
    s.planting.remove_planting_area(new)
    s.build_view()
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area"]


def test_a_complex_model_from_the_scene_botanique_style(opened):  # noqa: F811
    """0.15 (Fen 261123): + Use selected on a model like Botanique's (a collection instance, its
    trunk and leaves separate objects with their own materials, at another scale and off the
    origin): a copy made real and single user, wood and leaves kept apart, origin at the trunk's
    base, scaled to the plant's height; the plants show it at Complex (the wood alone for Kill); the
    IFC gets the Simple model; the selection is left as it was."""
    from ridge_blender import plant_models
    from ridge_blender.ridge_core import plantmodels, plants, states

    s = opened
    sc = s.scale
    t = plants.add_species(s.project, "Acer", botanical_name="Acer rubrum")
    plants.set_plant_type(s.project, t, "Tree")
    from ridge_blender.ridge_core.sampling import GradeSampler

    plants.place_plant(s.project, t, -50.0, -50.0, GradeSampler(s.project, s.sid), sid=states.BASE)
    pl2 = plants.place_plant(s.project, t, -40.0, -50.0, GradeSampler(s.project, s.sid), sid=states.BASE)
    s.build_view()
    bark, leaf = bpy.data.materials.new("Acer bark"), bpy.data.materials.new("Acer leaves")
    src = bpy.data.collections.new("Botanique Acer")
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=4.0, location=(10.0, 5.0, 2.0))
    trunk = bpy.context.active_object
    trunk.data.materials.append(bark)
    bpy.ops.mesh.primitive_ico_sphere_add(radius=2.0, location=(10.0, 5.0, 5.0))
    crown = bpy.context.active_object
    crown.data.materials.append(leaf)
    for o in (trunk, crown):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        src.objects.link(o)
    src.instance_offset = (0.0, 0.0, 0.0)
    inst = bpy.data.objects.new("Acer instance", None)
    inst.instance_type, inst.instance_collection = "COLLECTION", src
    inst.location = (100.0, 100.0, 0.0)
    bpy.context.scene.collection.objects.link(inst)
    r = plant_models.use_selected(s, t.GlobalId, [inst])
    assert np.isclose(r["height"], 50.0) and r["wood"] > 0 and r["leaves"] > 0  # (a tree's default: 0.18.6)
    whole, wood, leaves = (bpy.data.meshes[n] for n in plant_models.mesh_names("Acer"))
    v = np.array([q.co[:] for q in whole.vertices])
    assert np.isclose(v[:, 2].min(), 0.0, atol=1e-4) and np.isclose(v[:, 2].max() / sc, 50.0, atol=1e-3)
    assert np.abs(v[:, :2].max(axis=0) + v[:, :2].min(axis=0)).max() < 0.05 * np.ptp(v[:, 2])  # centred on the trunk
    assert [m.name for m in wood.materials] == ["Acer bark"] and [m.name for m in leaves.materials] == ["Acer leaves"]
    assert inst.instance_collection is src and len(src.objects) == 2  # left as it was
    assert plantmodels.has_model(t)
    bpy.context.scene.ridge_plant_level = "COMPLEX"
    s.build_view()
    objs = [o for o in s.plant_objects() if o.get("ridge_species") == "Acer"]
    assert len(objs) == 2 and all(o.data == whole for o in objs)
    s.plants.set_plant_status([pl2.GlobalId], "Kill")
    s.build_view()
    dead = next(o for o in s.plant_objects() if o.get("ridge_guid") == pl2.GlobalId)
    # (0.21: its wood with the smallest pieces dropped, the bark greyed; Fen 261202: "deteriorate the smaller branches")
    assert dead.data.name.endswith("[dead1]") and 0 < len(dead.data.polygons) <= len(wood.polygons)
    assert all("Ridge saturation" in m.name for m in dead.data.materials)
    bpy.context.scene.ridge_plant_level = "SIMPLE"
    s.build_view()
    simple = next(o for o in s.plant_objects() if o.get("ridge_species") == "Acer").data
    vs = np.array([q.co[:] for q in simple.vertices]) / sc
    # traced from the model (Fen 261125: not full rectangles; the plan a third of the way up)
    assert np.isclose(vs[:, 2].max(), 50.0, atol=0.5) and vs[:, 2].min() > -1e-6
    low = vs[vs[:, 2] < 0.5]
    assert len(low) and np.abs(low[:, :2]).max() < 0.25 * np.abs(vs[:, :2]).max()  # the trunk, narrow
    assert (np.abs(vs[:, 2] - 50.0 / 3) < 0.5).sum() >= 3  # the plan shape, a third up
    ring = plantmodels.footprint(t)
    assert ring is not None and np.abs(ring).max() > 5.0  # the plan outline: the crown's


def test_the_plants_table_picking_status_labels_and_choosing_a_model(opened):  # noqa: F811
    """Fen 261125: the plants' table with an eye, show all and a Status column; picking a plant
    selects its plants in the view; Status a dropdown under the list; Plants show and Plant Labels
    above the list; the Complex model chosen from a search of the scene's objects too."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import labels, lists, ui
    from ridge_blender.ridge_core import panel, plantmodels, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    t = plants.add_species(s.project, "Oak", botanical_name="Quercus alba")
    g = GradeSampler(s.project, s.sid)
    mine = [plants.place_plant(s.project, t, -50.0 + 6 * k, -60.0, g, sid=states.BASE) for k in range(3)]
    s.build_view()
    s.plants.plant_browser.open_all = True  # (0.29: the list starts with only the types; here, every species)
    lists.sync()
    wm = bpy.context.window_manager
    rows = {r.ident: r for r in wm.ridge_list_plants}
    assert rows[t.GlobalId].has_eye and rows[t.GlobalId].note in plants.STATUSES
    assert "plants" in lists.EYES
    # picking it selects its plants in the view
    assert lists.select("plants", t.GlobalId)
    sel = {o.get("ridge_guid") for o in bpy.context.selected_objects}
    assert sel == {p.GlobalId for p in mine}
    # Status, under the list: the selected plants (all three: just picked)
    lists.set_option("plants", t.GlobalId, "PlantStatus", "Existing")
    assert {plants.status_in(s.project, p, s.phase_id()) for p in mine} == {"Existing"}
    objs = [o for o in s.plant_objects() if o.get("ridge_guid") == mine[0].GlobalId]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    objs[0].select_set(True)
    lists.set_option("plants", t.GlobalId, "PlantStatus", "Kill")
    assert plants.status_in(s.project, mine[0], s.phase_id()) == "Kill"
    assert plants.status_in(s.project, mine[1], s.phase_id()) == "Existing"
    assert {r.ident: r for r in wm.ridge_list_plants}[t.GlobalId].note == "Mixed"
    # the eye: its plants hidden, kept in the IFC, and back after a rebuild as the IFC says
    lists.show_item("plants", t.GlobalId, False)
    assert s.item_hidden("plants", t.GlobalId) and not lists.shown("plants", t.GlobalId)
    s.build_view()
    lists.apply_saved()
    ours = {p.GlobalId for p in mine}
    assert all(o.hide_get() for o in s.plant_objects() if o.get("ridge_guid") in ours)
    lists.show_item("plants", t.GlobalId, True)
    assert lists.shown("plants", t.GlobalId)
    # Plant Labels: each shown plant's name above it
    s.plants.set_plant_labels(True)
    names = [txt for txt, _xyz in labels.plant_label_points()]
    assert names.count("Oak") >= 3
    s.plants.set_plant_labels(False)
    assert not labels.plant_label_points()
    # the panel: Plants show and Plant Labels above the list, the model picker beside Use selected
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=400))
    ui.RIDGE_PT_planting.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    ops = [x[1] for x in log if x[0] == "operator"]
    assert ops.index("ridge.plant_labels") < ops.index("ridge.list_show_all")
    ui.RIDGE_PT_plant_species.draw(SimpleNamespace(layout=_Layout(log)), ctx)  # (0.81.0: Plant Visualization in Lib)
    ops = [x[1] for x in log if x[0] == "operator"]
    assert "ridge.pick_plant_model" in ops and "ridge.use_selected_model" in ops
    # choosing a model by name (a search of the scene's objects)
    bpy.ops.mesh.primitive_cone_add(radius1=2.0, depth=6.0, location=(30.0, 30.0, 3.0))
    cone = bpy.context.active_object
    cone.name = "Botanique pine"
    assert cone in lists.model_candidates()
    assert not [o for o in lists.model_candidates() if o.get("ridge_kind")]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    assert bpy.ops.ridge.pick_plant_model(model="Botanique pine") == {"FINISHED"}
    assert plantmodels.has_model(t) and plantmodels.footprint(t) is not None
    assert panel.NOTE_HEADERS["plants"] == "Status"


def test_planting_area_outline_folders_complex_level_and_waiting(opened):  # noqa: F811
    """Fen 261130: picking a Planting Area selects its boundary (Tab to reshape it), its own object,
    apart from the plants; reshaped, the area follows. Plants in a folder each, the areas in theirs.
    An area set to Complex shows the Complex models. Update as you change them: off, it waits."""
    import shapely

    from ridge_blender import lists, planting_view, view
    from ridge_blender.ridge_core import plantareas, plants

    s = opened
    sc = s.scale
    guid = s.planting.add_planting_area(shapely.box(-60, -60, -30, -40), "Bed")
    s.build_view()
    lists.sync()
    pa = next(o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area" and o.get("ridge_guid") == guid)
    ol = next(
        o for o in bpy.data.objects if o.get("ridge_kind") == planting_view.OUTLINE and o.get("ridge_guid") == guid
    )
    assert ol is not pa and len(ol.data.edges) == 4 and ol.type == "MESH"
    areas = view.collection("sub:planting_areas")
    assert areas is not None and pa.name in areas.objects and ol.name in areas.objects
    lists.select("planting_areas", guid)
    assert bpy.context.selected_objects == [ol]
    # reshaped (as in Edit Mode): the area's outline follows
    for v in ol.data.vertices:
        if v.co.x / sc > -40:
            v.co.x = -20.0 * sc
    assert planting_view.take_outline_edits(s) == 1
    new = next(o.get("ridge_guid") for o in bpy.data.objects if o.get("ridge_kind") == planting_view.OUTLINE)
    assert plantareas.outline(s.project.model.by_guid(new)).area == pytest.approx(40 * 20, rel=0.01)
    assert planting_view.take_outline_edits(s) == 0  # (nothing more)
    s.build_view()
    # plants in a folder each
    t = plants.add_species(s.project, "Oak", botanical_name="Quercus alba")
    from ridge_blender.ridge_core import states
    from ridge_blender.ridge_core.sampling import GradeSampler

    plants.place_plant(s.project, t, -10.0, -70.0, GradeSampler(s.project, s.sid), sid=states.BASE)
    s.build_view()
    folder = view.collection(f"sub:plant:{t.GlobalId}")
    assert folder is not None and folder.name.startswith("Oak") and len(folder.objects) == 1
    assert folder.name in [c.name for c in view.collection("group:planting").children]
    # Complex on the area: the plants' Complex model
    bpy.ops.mesh.primitive_cone_add(radius1=1.0, depth=3.0, location=(200.0, 200.0, 1.5))
    from ridge_blender import plant_models

    carex = plants.add_species(s.project, "Carex", botanical_name="Carex pensylvanica", height=1.0, spread=1.0)
    plant_models.use_selected(s, carex.GlobalId, [bpy.context.active_object])
    lists.set_option("planting_areas", new, "Level", "complex")
    new = lists.current("planting_areas") or new
    lists.set_option("planting_areas", new, "Plant1", carex.GlobalId)
    new = lists.current("planting_areas") or new
    mix_col = bpy.data.collections[f"{planting_view.LIBRARY}: P{plantareas.tag_of(s.project.model.by_guid(new))[1:]}"]
    assert mix_col.objects[0].data is plant_models.model_mesh(carex)
    # waiting for Refresh
    s.plants.set_plants_live(False)
    before = len(next(o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area").data.vertices)
    lists.set_option("planting_areas", new, "Density", 0.5)
    after = len(next(o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area").data.vertices)
    assert after == before and s.plants.plants_pending
    bpy.ops.ridge.plants_live()
    assert s.plants.plants_live and not s.plants.plants_pending
    assert len(next(o for o in bpy.data.objects if o.get("ridge_kind") == "planting_area").data.vertices) < before


def test_a_planting_areas_mix_is_a_list(opened):  # noqa: F811
    """Fen 261130: the mix as a list (any length, weights), in the standard list format."""
    from types import SimpleNamespace

    import shapely
    from test_blender import _Layout

    from ridge_blender import lists
    from ridge_blender.ridge_core import plantareas, plants

    s = opened
    guid = s.planting.add_planting_area(
        shapely.box(-60, -60, -40, -40), "Mix bed", Level=plantareas.SIMPLE, Density=0.5
    )
    kinds = [plants.add_species(s.project, n, botanical_name=n, height=1.0, spread=1.0)
             for n in ("Carex", "Festuca", "Aster", "Phlox", "Viola")]  # fmt: skip
    s.build_view()
    lists.sync()
    lists.select("planting_areas", guid)
    for _ in kinds:
        assert bpy.ops.ridge.add_area_mix() == {"FINISHED"}
    rows = bpy.context.window_manager.ridge_list_area_mix
    assert len(rows) == 5 and rows[0].note == "20%"
    lists.set_option("area_mix", "0", "share", 400.0)
    assert bpy.context.window_manager.ridge_list_area_mix[0].note == "50%"
    lists.select("area_mix", "4")
    assert bpy.ops.ridge.list_remove(key="area_mix") == {"FINISHED"}
    area = s.project.model.by_guid(lists.current("planting_areas"))
    assert len(plantareas.mix(area)) == 4
    menu = next(m for m in lists.CHOICE_MENUS if m.bl_idname == "RIDGE_MT_choice_area_mix_plant")
    mlog = []
    lists.select("area_mix", "0")
    menu.draw(SimpleNamespace(layout=_Layout(mlog)), bpy.context)
    assert sum(1 for x in mlog if x[0] == "operator") >= 5


def test_add_as_plant_from_a_model_in_the_scene(opened):  # noqa: F811
    """Fen 261130: a Botaniq model added to the scene; right-click only offered entourage and
    context. Add to Ridge → Plant makes a plant named from it, with it as the Complex model, and
    it can be picked in a Planting Area's mix."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import entourage, lists, plant_models
    from ridge_blender.ridge_core import plantmodels, plants

    s = opened
    bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1.5, location=(20.0, 20.0, 0.75))
    cone = bpy.context.active_object
    cone.name = "bq_Flower_Bunias-orientalis_A_summer"
    bpy.context.view_layer.objects.active = cone
    assert bpy.ops.ridge.add_as_plant() == {"FINISHED"}
    t = plants.species_types(s.project)["Bunias orientalis"]
    assert plants.plant_type(t) == "Forb" and plantmodels.has_model(t)
    assert lists.current("plants") == t.GlobalId
    assert plant_models.mesh_names("Bunias orientalis")[0] in bpy.data.meshes
    log = []
    entourage.RIDGE_MT_add_to_ridge.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    assert any(x[0] == "operator" and "ridge.add_as_plant" in str(x) for x in log)
    from ridge_blender.ridge_core import panel

    assert t.GlobalId in [c[0] for c in panel.planting_area_plant_choices(s.project)]  # in the mix's choices


def test_its_own_layers_made_an_assembly_opened_in_lib(opened):  # noqa: F811
    """0.43 (Fen 261209: hardscape layer info to Lib): one with layers of its own has a button that makes them an
    assembly, which it then follows, opened in Lib > Assemblies."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import assemblies, hardscape

    s = opened
    el = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)], sid=s.sid)
    lists.sync()
    assert lists.select("hardscape", el.GlobalId)
    view = lists.options("hardscape", el.GlobalId)
    assert ("assembly_from_own", "Make an assembly of its layers") in view.buttons
    assert bpy.ops.ridge.list_action(key="hardscape", action="assembly_from_own") == {"FINISHED"}
    t = assemblies.find(s.project, "Patio layers")
    assert t is not None and bpy.context.window_manager.ridge_tab == "lib"
    assert lists.current("assemblies") == t.GlobalId


def test_lib_materials_in_blender_the_look_reaches_the_hardscape(opened, tmp_path):  # noqa: F811
    """0.44 (Fen 261210: "Would like to display different materials for the hardscapes - right now they are preset by
    you ... a 'materials' carrot ... a little material preview too with scale ... the material should be able to set
    the scale of the material"): Lib › Materials lists them; a look changed is the hardscape's material at once; a
    picture is repeated at the material's scale; the preview is painted."""
    import numpy as np

    from ridge_blender import hardscape_view, lists, material_preview
    from ridge_blender.ridge_core import panel

    s = opened
    assert panel.tab_of("materials") == "lib"
    names = [it.name for it in lists.items("materials")]
    assert "Pavers" in names and "Concrete" in names
    mat = hardscape_view._material("Pavers", s)
    s.assemblies.set_material_option("Pavers", "color", "#224466")
    s.assemblies.set_material_option("Pavers", "size", 2.0)
    hardscape_view.forget_materials(s)
    assert tuple(round(c, 3) for c in mat.diffuse_color[:3]) == (round(0x22 / 255, 3), round(0x44 / 255, 3),
                                                                 round(0x66 / 255, 3))  # fmt: skip
    mapping = next(n for n in mat.node_tree.nodes if n.type == "MAPPING")
    ft = 0.3048 / s.project.length_unit.metres  # (2 ft a repeat, in the project's units)
    assert mapping.inputs["Scale"].default_value[0] == pytest.approx(1.0 / (2.0 * ft * s.scale), rel=1e-5)
    # a picture of it
    img = bpy.data.images.new("bluestone", 8, 8)
    img.pixels.foreach_set(np.tile([0.2, 0.3, 0.4, 1.0], 64).astype(np.float32))
    path = tmp_path / "bluestone.png"
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    s.assemblies.set_material_option("Pavers", "picture", str(path))
    s.assemblies.set_material_option("Pavers", "pattern", "picture")
    hardscape_view.forget_materials(s)
    tex = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"]
    assert tex and tex[0].image is not None and tex[0].extension == "REPEAT"
    p = material_preview.update(s, "Pavers")
    assert p is not None and tuple(p.image_size)[0] > 0 and "one repeat 2 ft" in material_preview._STATE["caption"]
