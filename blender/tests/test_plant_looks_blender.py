"""How plants look (0.18.6, Fen 261130): textured Simple and Billboard models from the Complex
model, a Billboard facing the view or the camera, the timeline and the season, the Plant library
and each type's defaults."""

import time
from types import SimpleNamespace

import bpy
import numpy as np
from mathutils import Vector
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _tree(name="Botanique maple"):
    bark, leaf = bpy.data.materials.new("Maple bark"), bpy.data.materials.new("Maple leaves")
    leaf.diffuse_color = (0.2, 0.6, 0.2, 1.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=4.0, location=(40.0, 40.0, 2.0))
    trunk = bpy.context.active_object
    trunk.data.materials.append(bark)
    bpy.ops.mesh.primitive_ico_sphere_add(radius=3.0, location=(40.0, 40.0, 6.0))
    crown = bpy.context.active_object
    crown.data.materials.append(leaf)
    crown.parent = trunk
    crown.matrix_parent_inverse = trunk.matrix_world.inverted()
    trunk.name = name
    return trunk


def test_textured_billboard_timeline_season_library_and_defaults(opened, tmp_path):  # noqa: F811
    from test_blender import _Layout

    from ridge_blender import lists, plant_looks, plant_models, ui
    from ridge_blender.ridge_core import panel, phases, plantlife, plantmodels, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    s.project.path = tmp_path / "Site.ifc"  # (its pictures go beside it)
    scene = bpy.context.scene
    scene.ridge_plant_size_variation = 0.0  # (each plant's own size, 0.25: off here, the sizes below are its kind's)
    scene.ridge_timeline_on = True  # (as a new scene has it: a test before this one may have switched it off)
    s.timeline.set_season_date(7, 20)  # (in leaf: a test before this one may have left it in winter)
    t = plants.add_species(s.project, "Maple", botanical_name="Acer saccharum")
    plants.set_plant_type(s.project, t, "Tree")
    g = GradeSampler(s.project, s.sid)
    el = plants.place_plant(s.project, t, -50.0, -60.0, g, sid=states.BASE)
    s.build_view()
    lists.sync()
    lists.select("plants", t.GlobalId)
    trunk = _tree()
    t0 = time.time()
    r = plant_models.use_selected(s, t.GlobalId, [trunk, *trunk.children])
    took = time.time() - t0
    assert r["images"] == 3 and took < 90, took  # leaves out, in their fall colour, and bare (its wood), quickly
    png = tmp_path / "Ridge Files" / "Plant images" / "Maple.png"
    assert png.exists() and (tmp_path / "Ridge Files" / "Plant images" / "Maple bare.png").exists()
    assert plantmodels.texture_of(t) == "Ridge Files/Plant images/Maple.png"  # named in the IFC, beside it
    img = bpy.data.images[plant_looks.image_name("Maple", "leaves")]
    px = np.asarray(img.pixels[:]).reshape(img.size[1], img.size[0], 4)
    assert img.size[0] == 4 * img.size[1]
    assert 0.05 < (px[..., 3] > 0.5).mean() < 0.9  # transparent round the tree
    assert (px[..., 3] > 0.5)[:, : img.size[1]].any() and (px[..., 3] > 0.5)[:, 3 * img.size[1] :].any()
    assert bpy.data.images.get(plant_looks.preview_name("Maple")) is not None  # the Plant library's preview
    # Picture resolution (Fen 261201), in Planting's Advanced
    scene.ridge_plant_px = "128"
    plant_looks.render_image(s, t, "leaves")
    assert bpy.data.images[plant_looks.image_name("Maple", "leaves")].size[1] == 128
    scene.ridge_plant_px = "256"
    plant_looks.render_image(s, t, "leaves")

    # Simple: textured; Billboard: one plane facing the view's eye, or the camera
    scene.ridge_plant_level = "SIMPLE"
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert obj.data.uv_layers and obj.data.materials[0].name == "Ridge plant: Maple"
    scene.ridge_plant_level = "BILLBOARD"
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert len(obj.data.polygons) == 2 and obj.data.name.startswith("Ridge billboard: Maple")
    # (0.25: Ridge turns it itself, no constraint, so no relationship lines and nothing worked out per move)
    assert obj[plant_looks.FACES] and not obj.constraints
    eye = obj.location.copy() + Vector((30.0, 40.0, 5.0))
    assert plant_looks.turn_billboards(eye, everything=True) == 0
    bpy.context.view_layer.update()
    front = obj.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))  # (its -Y: the side its picture is on)
    assert front.xy.normalized().dot((eye - obj.location).xy.normalized()) > 0.999
    scene.ridge_plant_level = "SIMPLE"
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert not obj.constraints and not obj[plant_looks.FACES]

    # the timeline: planted New in Proposed on its date, it grows; leaves by the season
    phases.set_phase_date(s.project, "existing", "20260101")
    phases.set_phase_date(s.project, "proposed", "20270415")
    plants.set_status(s.project, [el], "proposed", "New")
    s.timeline.forget_life()
    s.set_phase("proposed")
    lists.sync()
    from ridge_blender import props

    props.sync_timeline()
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    small = obj.scale[2]
    h = plantmodels.target_height(s.project, t)
    assert abs(small * h - plantlife.value(s.project, t, "PlantedHeight")[0]) < 0.5  # planted: 5 ft
    scene.ridge_timeline = 1.0  # 50 years on
    assert obj.scale[2] > 3 * small
    scene.ridge_plant_level = "COMPLEX"
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert obj.data.name == plant_models.mesh_names("Maple")[0]
    scene.ridge_season = 20  # January: no leaves
    assert obj.data.name == plant_models.mesh_names("Maple")[1]  # (its wood)
    scene.ridge_season = 172
    assert obj.data.name == plant_models.mesh_names("Maple")[0]
    scene.ridge_timeline_on = False
    assert tuple(obj.scale) == (1.0, 1.0, 1.0)
    scene.ridge_timeline_on = True
    v = s.timeline.timeline_view()
    assert [m[1] for m in v["marks"]][:2] == ["Existing", "Proposed"] and len(v["season_marks"]) == 4

    # the Plant library: a model without leaves; its name
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=5.0, location=(60.0, 60.0, 2.5))
    bare = bpy.context.active_object
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bare.select_set(True)
    bpy.context.view_layer.objects.active = bare
    assert bpy.ops.ridge.use_model_variant(variant="bare") == {"FINISHED"}
    assert plant_models.has_variant(t, "bare")
    scene.ridge_season = 20
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert obj.data.name == plant_models.variant_name("Maple", "bare")
    lists.set_option("plant_library", t.GlobalId, "Name", "Sugar maple")
    assert t.Name == "Sugar maple" and plant_models.model_mesh(t) is not None
    assert plant_models.has_variant(t, "bare")
    scene.ridge_season = 172

    # each type's defaults, in Planting's Advanced
    lists.set_option("plant_defaults", "Tree", "MatureAge", 80.0)
    assert plantlife.value(s.project, t, "MatureAge") == (80.0, True)
    lists.set_option("plant_defaults", "Tree", "DefaultsType", "Shrub")
    assert lists.current("plant_defaults") == "Shrub"
    assert any(f.key == "MatureAge" and v == 30.0 for f, v in lists.options("plant_defaults", "Shrub").fields)
    labels = {f.key: f.label for f, _v in lists.options("plant_species", t.GlobalId).fields}  # (0.43: Lib › Plants)
    assert labels["MatureAge"].endswith(" (type default)") and labels["LeafOut"].endswith(" (type default)")
    lists.set_option("plants", t.GlobalId, "LeafOut", "May 1")
    labels = {f.key: (f.label, v) for f, v in lists.options("plant_species", t.GlobalId).fields}
    assert labels["LeafOut"] == ("Leaf out (set here)", "May 1")  # (0.23: where each value comes from)

    # the panel: Billboards face, the timeline, the Plant library and the defaults all drawn
    log = []
    wm = bpy.context.window_manager
    scene.ridge_plant_level = "BILLBOARD"
    ctx = SimpleNamespace(scene=scene, window_manager=wm, region=SimpleNamespace(width=400))
    ui.RIDGE_PT_planting.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    ui.RIDGE_PT_timeline.draw(SimpleNamespace(layout=_Layout(log)), ctx)  # (its own section: Fen 261201)
    ui.RIDGE_PT_plant_species.draw(SimpleNamespace(layout=_Layout(log)), ctx)  # (0.81.0: Plant Visualization)
    # (0.58.0, Fen 261213: the top of the Bio tab, above Planting)
    assert ui.RIDGE_PT_timeline.bl_order == ui.RIDGE_PT_planting.bl_order - 2  # (0.95.0: Seasons between)
    ops = [x[1] for x in log if x[0] == "operator"]  # (every property drawn exists: _Layout checks)
    assert "ridge.timeline_to" in ops and "ridge.use_model_variant" in ops and "ridge.plant_pictures" in ops
    scene.ridge_plant_level = "SIMPLE"


def test_a_planting_area_of_billboards_faces_the_view(opened):  # noqa: F811
    import shapely

    from ridge_blender import plant_looks
    from ridge_blender.ridge_core import plantareas, plants

    s = opened
    bpy.context.scene.ridge_billboard_follow = "VIEW"
    k = plants.add_species(s.project, "Aster", botanical_name="Aster", height=1.0, spread=1.0)
    guid = s.planting.add_planting_area(
        shapely.box(-60, -60, -50, -50), "Asters", Level=plantareas.BILLBOARD, Density=0.2
    )
    s.planting.set_area_mix(guid, "0", "plant", k.GlobalId) if s.planting.area_mix_items(
        guid
    ) else s.planting.add_area_mix(guid, k.GlobalId)
    s.build_view()
    ng = next(
        n for n in bpy.data.node_groups if n.name.startswith("Ridge planting area") and n.get("ridge_billboard")
    )
    oi = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeObjectInfo")
    assert oi.inputs["Object"].default_value.name == plant_looks.EYE
    assert s.planting_area_billboards


def test_new_contours_thick_and_red_where_the_ground_moved(opened):  # noqa: F811
    """Fen 261130: New Contours (as in QGIS): From and To terrains, a variance; drawn thick and red."""
    from ridge_blender import display, props

    s = opened
    bpy.ops.ridge.refresh()
    props.sync_new_contours()
    scene = bpy.context.scene
    scene.ridge_nc_on = True
    obj = next((o for o in bpy.data.objects if o.get("ridge_kind") == "new_contours"), None)
    assert obj is not None and obj.name.startswith(display.NEW_CONTOURS) and obj.data.bevel_depth > 0
    n = len(obj.data.splines)
    assert n > 0 and s.contours.new_contours_terrains()[1] == scene.ridge_nc_end
    scene.ridge_nc_variance = 1000.0
    assert not any(o.get("ridge_kind") == "new_contours" for o in bpy.data.objects)
    scene.ridge_nc_variance = 1.0
    scene.ridge_nc_on = False
    assert not any(o.get("ridge_kind") == "new_contours" for o in bpy.data.objects)


def test_a_plants_model_from_the_model_library(opened, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261130: a model pulldown, from a library folder (Botaniq's by default; another set in
    Planting's Advanced)."""
    from ridge_blender import lists, plant_models
    from ridge_blender.ridge_core import plantmodels, plants

    s = opened
    folder = tmp_path / "models" / "trees"
    folder.mkdir(parents=True)
    col = bpy.data.collections.new("bq_Tree_Fagus-sylvatica_A_summer")
    bpy.ops.mesh.primitive_cone_add(radius1=2.0, depth=6.0)
    cone = bpy.context.active_object
    for c in list(cone.users_collection):
        c.objects.unlink(cone)
    col.objects.link(cone)
    path = folder / "bq_Tree_Fagus-sylvatica_A_summer.blend"
    bpy.data.libraries.write(str(path), {col})
    bpy.data.objects.remove(cone)
    bpy.data.collections.remove(col)
    monkeypatch.setattr(plant_models, "chosen_folder", lambda: str(tmp_path / "models"))
    found = plant_models.library_models()
    assert [n for _p, n in found] == ["bq_Tree_Fagus-sylvatica_A_summer"]
    t = plants.add_species(s.project, "Beech", botanical_name="Fagus sylvatica")
    s.build_view()
    lists.sync()
    lists.select("plants", t.GlobalId)
    n0 = len(bpy.context.scene.objects)
    assert bpy.ops.ridge.pick_library_model(model=str(path)) == {"FINISHED"}
    assert plantmodels.has_model(t) and plant_models.model_mesh(t) is not None
    assert len(bpy.context.scene.objects) <= n0 + 1  # (the library's model brought in only for a moment)


def test_slope_analysis_colours_the_terrain_with_hard_breaks(opened):  # noqa: F811
    """Fen 261201: Slope Analysis, a list of breaks and colors, hard breaks (not a fade)."""
    from ridge_blender import display, lists
    from ridge_blender.ridge_core import slope

    s = opened
    scene = bpy.context.scene
    scene.ridge_slope = True
    terr = [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH"]
    assert terr and all(o.data.materials[0].name == display.SLOPE_MAT for o in terr)
    ramp = next(n for n in bpy.data.materials[display.SLOPE_MAT].node_tree.nodes if n.type == "VALTORGB")
    assert ramp.color_ramp.interpolation == "CONSTANT" and len(ramp.color_ramp.elements) == 9
    lists.sync()
    assert [i.name for i in lists.items("slope_breaks")][:2] == ["< 2%", "2–5%"]
    lists.select("slope_breaks", "1")
    lists.set_option("slope_breaks", "1", "colour", (1.0, 0.0, 0.0))
    assert slope.breaks(s.project)[1][1] == "#ff0000"
    ramp = next(n for n in bpy.data.materials[display.SLOPE_MAT].node_tree.nodes if n.type == "VALTORGB")
    assert tuple(round(c, 3) for c in ramp.color_ramp.elements[1].color[:3]) == (1.0, 0.0, 0.0)
    # its swatch in the list, and its eye (Fen 261201)
    it = next(i for i in bpy.context.window_manager.ridge_list_slope_breaks if i.ident == "1")
    assert tuple(round(c, 3) for c in it.colour) == (1.0, 0.0, 0.0) and it.has_eye
    it.colour = (0.0, 0.0, 1.0)
    assert slope.breaks(s.project)[1][1] == "#0000ff"
    assert bpy.ops.ridge.list_eye(key="slope_breaks", ident="1") == {"FINISHED"}
    assert s.slope.slope_hidden() == {1}
    ramp = next(n for n in bpy.data.materials[display.SLOPE_MAT].node_tree.nodes if n.type == "VALTORGB")
    assert ramp.color_ramp.elements[1].color[2] < 0.5  # (the plain terrain, not blue)
    assert bpy.ops.ridge.list_eye(key="slope_breaks", ident="1") == {"FINISHED"}
    assert bpy.ops.ridge.add_slope_break() == {"FINISHED"}
    assert len(slope.breaks(s.project)) == 10
    scene.ridge_slope = False
    assert all(o.data.materials[0].name != display.SLOPE_MAT for o in terr)


def test_opening_a_project_keeps_this_blender_file(tmp_path):
    """Fen 261201: a template .blend with its sun, world and shading; opening a Ridge project
    started a new Blender file. It opens into this one (Bonsai told not to start fresh) unless an
    IFC is already open in Bonsai here."""
    import shutil

    import fake_bonsai
    from test_blender import FIXTURE

    from ridge_blender.session import SESSION, open_in_bonsai_without_terrain

    sun = bpy.data.objects.new("Template sun", bpy.data.lights.new("Template sun", "SUN"))
    bpy.context.scene.collection.objects.link(sun)
    fake_bonsai.install()
    try:
        fake_bonsai.STATE["file"] = None
        fake_bonsai.STATE["fresh_sessions"] = 0
        # Fen 261201 (0.18.10): into his file, Bonsai's framing of the view at the end of its load
        # failed ("select_all.poll() failed, context is incorrect") and the project didn't open
        fake_bonsai.STATE["camera_fails"] = True
        path = tmp_path / "site.ifc"
        shutil.copyfile(FIXTURE, path)
        open_in_bonsai_without_terrain(str(path))
        assert fake_bonsai.STATE["fresh_sessions"] == 0  # into this file
        assert fake_bonsai.IfcImportSettings.factory().should_setup_viewport_camera  # (Bonsai's own, put back)
        fake_bonsai.STATE["camera_fails"] = False
        assert "Template sun" in bpy.context.scene.objects and SESSION.project is not None
        open_in_bonsai_without_terrain(str(path))  # (an IFC already open in Bonsai: Bonsai starts afresh)
        assert fake_bonsai.STATE["fresh_sessions"] == 1
    finally:
        SESSION.close()
        fake_bonsai.uninstall()
        bpy.data.objects.remove(sun)


def test_trash_cans_delete_a_phase_and_a_state(opened):  # noqa: F811
    """Fen 261201: a trash can right of the phase's edit icon, and one for the states."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui

    s = opened
    log = []
    ctx = SimpleNamespace(
        scene=bpy.context.scene,
        window_manager=bpy.context.window_manager,
        region=SimpleNamespace(width=400),
        active_object=None,
        view_layer=bpy.context.view_layer,
    )
    ui.RIDGE_PT_general.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    ops = [x[1] for x in log if x[0] == "operator"]
    # 0.45 (Fen 261210): Phases and Design states are lists, their + the New phase / New iteration
    assert "ridge.new_phase" in ops and "ridge.new_state" in ops
    n = len(s.phase_list())
    s.new_phase("Phase 9")
    s.new_state("Try")
    assert bpy.ops.ridge.delete_state() == {"FINISHED"}
    assert "Try" not in [x["name"] for x in s.state_list()]
    assert bpy.ops.ridge.delete_phase() == {"FINISHED"}
    assert len(s.phase_list()) == n


def test_contours_overlay_in_blender(opened):  # noqa: F811
    """Fen 261201: Contours Overlay under Terrain: another terrain's contours, black."""
    s = opened
    bpy.ops.ridge.refresh()
    scene = bpy.context.scene
    scene.ridge_contours_overlay = "start:" + s.phase_id()
    obj = next((o for o in bpy.data.objects if o.get("ridge_kind") == "contours_overlay"), None)
    assert obj is not None and len(obj.data.edges) > 0 and tuple(obj.color)[:3] == (0.0, 0.0, 0.0)
    scene.ridge_contours_overlay = "NONE"
    assert not any(o.get("ridge_kind") == "contours_overlay" for o in bpy.data.objects)


def test_contour_labels_in_blender(opened):  # noqa: F811
    """Fen 261201: the major (5') contours labelled by default, the minor (1') when asked."""
    from ridge_blender import labels

    s = opened
    bpy.ops.ridge.refresh()
    scene = bpy.context.scene
    scene.ridge_contour_labels_major, scene.ridge_contour_labels_minor = True, False
    pts = labels.contour_label_points()
    assert pts and all(int(t) % 5 == 0 for t, _xyz in pts)
    scene.ridge_contour_labels_minor = True
    more = labels.contour_label_points()
    assert len(more) > len(pts) and any(int(t) % 5 for t, _xyz in more)
    scene.ridge_contour_labels_major = scene.ridge_contour_labels_minor = False
    assert labels.contour_label_points() == []
    scene.ridge_contour_labels_major = True
    assert s.contours.contour_labels_major


def test_a_models_parts_seasons_colours_and_dead_stages(opened, tmp_path):  # noqa: F811
    """Fen 261202: one detailed model gives the plant with leaves and without, its flowers and fruit
    (in their colors, in their dates), its leaves in their fall color, and dead stages made by
    dropping the smallest branches; the simpler levels outlined as well as textured."""
    import datetime

    from ridge_blender import plant_looks, plant_models
    from ridge_blender.display import plant_mesh
    from ridge_blender.ridge_core import plantlife, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    t = plants.add_species(s.project, "Cherry", botanical_name="Prunus serrulata")
    plants.set_plant_type(s.project, t, "Tree")
    el = plants.place_plant(s.project, t, -50.0, -60.0, GradeSampler(s.project, s.sid), sid=states.BASE)
    made = []
    for name, mat, loc, size in (("trunk", "bq_Bark_Prunus", (0, 0, 2), (0.3, 4.0)),
                                 ("crown", "bq_Leaf_Prunus", (0, 0, 5), (2.0, None)),
                                 ("bloom", "bq_Flower_Prunus", (1.5, 0, 5.5), (0.5, None)),
                                 ("cherries", "bq_Fruit_Prunus", (-1.5, 0, 4.5), (0.3, None))):  # fmt: skip
        if size[1]:
            bpy.ops.mesh.primitive_cylinder_add(radius=size[0], depth=size[1], location=loc)
        else:
            bpy.ops.mesh.primitive_ico_sphere_add(radius=size[0], location=loc)
        o = bpy.context.active_object
        o.data.materials.append(bpy.data.materials.new(mat))
        made.append(o)
    for k in range(12):  # twigs: small separate pieces of bark
        bpy.ops.mesh.primitive_cylinder_add(
            radius=0.02, depth=0.3, location=(0.5 * (k % 4) - 0.75, 0.3, 3.5 + k * 0.1)
        )
        tw = bpy.context.active_object
        tw.data.materials.append(bpy.data.materials["bq_Bark_Prunus"])
        made.append(tw)
    plantlife.set_value(s.project, t, "BloomColour", "#ff66aa")
    plant_models.use_selected(s, t.GlobalId, made, render=False)
    assert plant_models.has_part(t, "flowers") and plant_models.has_part(t, "fruit")
    roles = {n: plant_models.role_of(bpy.data.materials.new(n)) for n in
             ("bq_Grass_Allium", "bq_Stem_Senecio", "deepTree_Y_lt4", "bq_Snow", "Material")}  # fmt: skip
    assert roles == {"bq_Grass_Allium": "leaves", "bq_Stem_Senecio": "wood", "deepTree_Y_lt4": "leaves",
                     "bq_Snow": "snow", "Material": "wood"}  # fmt: skip
    # (0.33.1: a look's parts in the mesh, shared; the species' colours given to its plants' slots)
    from ridge_blender import model_share

    both = plant_models.model_mesh(t, variant="foliage+flowers")
    assert not any("Fruit" in m.name for m in both.materials)
    names = [m.name for m in model_share.look_slots(s, t, both, "foliage+flowers")]
    assert any("Flower" in n and "#ff66aa" in n for n in names)
    fall = plant_models.model_mesh(t, variant="fall")
    names = [m.name for m in model_share.look_slots(s, t, fall, "fall")]
    assert any("Leaf" in n and plantlife.BROWN in n for n in names)
    assert not any(plantlife.BROWN in m.name for m in fall.materials)  # (the mesh's own untouched)
    wood = bpy.data.meshes[plant_models.mesh_names("Cherry")[1]]
    snag = plant_models.model_mesh(t, variant="dead3")
    assert len(snag.polygons) < len(wood.polygons) and len(snag.polygons) >= 32  # twigs gone, trunk kept
    # in their dates: flowers from mid May to mid June; the leaves brown in early October (leaf fall Oct 15)
    plantlife.set_value(s.project, t, "BloomStart", "0515")
    plantlife.set_value(s.project, t, "BloomEnd", "0615")
    may = plantlife.state(s.project, el, datetime.date(2030, 5, 10), day=145)
    oct_ = plantlife.state(s.project, el, datetime.date(2030, 5, 10), day=280)
    jan = plantlife.state(s.project, el, datetime.date(2030, 5, 10), day=10)
    assert plant_looks.season_variant(t, may) == "leaves"  # (everything: the whole model)
    assert plant_looks.season_variant(t, oct_) == "fall+fruit"
    assert plant_looks.season_variant(t, jan) == "bare+fruit"
    # the outlined levels: no picture, one flat matte colour
    sc = s.scale
    for level in ("SIMPLE_OUTLINE",):  # (an outlined Billboard needs its kind's picture: none rendered here)
        me = plant_mesh(t, sc, "", None, level, "leaves")
        [mat] = list(me.materials)
        assert mat.name.startswith("Ridge plant outline") and mat.roughness == 1.0
        assert not [n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeTexImage"]
    # 0.33.1 (Fen 261206: "keep the models in the blender file"): no copy in the project's folder any more
    assert not (tmp_path / "Ridge Files" / "Plant models" / "Cherry.blend").exists()


def test_a_model_whose_leaves_hang_below_its_wood(opened, tmp_path):  # noqa: F811
    """0.21 (Fen's Botaniq file, a shrub): the trunk was looked for at the model's lowest point; its
    leaves hung below its wood, so no trunk was found and the model couldn't be used."""
    from ridge_blender import plant_models
    from ridge_blender.ridge_core import plants

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    t = plants.add_species(s.project, "Senecio", botanical_name="Senecio flaccidus")
    plants.set_plant_type(s.project, t, "Shrub")
    bpy.ops.mesh.primitive_cylinder_add(radius=0.05, depth=1.0, location=(0, 0, 1.0))
    stem = bpy.context.active_object
    stem.data.materials.append(bpy.data.materials.new("bq_Stem_Senecio"))
    bpy.ops.mesh.primitive_ico_sphere_add(radius=0.6, location=(0, 0, 0.6))  # (lower than the stem)
    leaves = bpy.context.active_object
    leaves.data.materials.append(bpy.data.materials.new("bq_Leaf_Senecio"))
    r = plant_models.use_selected(s, t.GlobalId, [stem, leaves], render=False)
    assert r["wood"] > 0 and r["leaves"] > 0


def test_billboard_360_shows_the_side_it_is_seen_from(opened, tmp_path):  # noqa: F811
    """Fen 261202 (Deep Tree's trees: real-looking, light): the model rendered from eight sides into
    one picture; a Billboard 360 faces the eye and its material picks the side it's seen from."""
    from ridge_blender import plant_looks, plant_models
    from ridge_blender.display import plant_mesh
    from ridge_blender.ridge_core import plants

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    t = plants.add_species(s.project, "Lopsided", botanical_name="Acer rubrum")
    plants.set_plant_type(s.project, t, "Tree")
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=4.0, location=(0, 0, 2))
    trunk = bpy.context.active_object
    trunk.data.materials.append(bpy.data.materials.new("Bark"))
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1.5, location=(2.0, 0, 4))  # (all to the east)
    crown = bpy.context.active_object
    crown.data.materials.append(bpy.data.materials.new("Leaves"))
    plant_models.use_selected(s, t.GlobalId, [trunk, crown], render=False)
    bpy.context.scene.ridge_plant_px = "128"
    me = plant_mesh(t, s.scale, "", None, "BILLBOARD_360", "leaves")
    img = bpy.data.images[plant_looks.views_name("Lopsided")]
    assert img.size[0] == plant_looks.VIEWS * img.size[1]
    px = np.asarray(img.pixels[:]).reshape(img.size[1], img.size[0], 4)
    cell = img.size[1]
    solid = [(px[:, k * cell : (k + 1) * cell, 3] > 0.5) for k in range(plant_looks.VIEWS)]
    cols = [np.nonzero(m.any(axis=0))[0] for m in solid]
    # seen from the east (side 0) the crown is in front: centred; from the south (side 6) it's to the right
    assert abs(cols[0].mean() - cell / 2) < 0.12 * cell and cols[6].mean() > cell / 2 + 0.1 * cell
    [mat] = list(me.materials)
    kinds = {n.bl_idname for n in mat.node_tree.nodes}
    assert "ShaderNodeNewGeometry" in kinds and "ShaderNodeTexImage" in kinds
    # rendered: seen from the east the crown is in the middle, from the south it's to the right
    import math

    def shot(az):
        scene = bpy.data.scenes.new("_t360")
        o = bpy.data.objects.new("_bb", me)
        scene.collection.objects.link(o)
        o.rotation_euler = (0, 0, az + math.pi / 2)  # (its -Y toward the eye)
        h = max(v.co.z for v in me.vertices)
        cam = bpy.data.objects.new("_cam", bpy.data.cameras.new("_cam"))
        cam.data.type, cam.data.ortho_scale = "ORTHO", h * 1.1
        cam.location = (math.cos(az) * 50 * h, math.sin(az) * 50 * h, h / 2)
        cam.rotation_euler = (math.pi / 2, 0, az + math.pi / 2)
        cam.data.clip_end = 200 * h
        scene.collection.objects.link(cam)
        scene.camera = cam
        r = scene.render
        r.engine, r.resolution_x, r.resolution_y, r.film_transparent = "CYCLES", 64, 64, True
        scene.cycles.samples, scene.cycles.device = 4, "CPU"
        f = str(tmp_path / f"shot{az:.2f}.png")
        r.filepath = f
        bpy.ops.render.render(write_still=True, scene=scene.name)
        im = bpy.data.images.load(f)
        a = np.asarray(im.pixels[:]).reshape(64, 64, 4)[..., 3] > 0.5
        bpy.data.scenes.remove(scene)
        return np.nonzero(a.any(axis=0))[0].mean()

    assert abs(shot(0.0) - 32) < 8 and shot(-math.pi / 2) > 32 + 6


def test_plants_by_distance_from_the_view_or_camera(opened):  # noqa: F811
    """Fen 261203: "Can we have the tree complexity be driven by the distance away from the viewport
    camera or camera?": By distance, with its two distances and three levels; only plants whose level
    changed take a new mesh; a billboard among them faces the eye, the others don't turn."""
    import numpy as np

    from ridge_blender import plant_looks

    s = opened
    sc = bpy.context.scene
    sc.ridge_lod_near_level, sc.ridge_lod_mid_level, sc.ridge_lod_far_level = "SIMPLE", "SIMPLE_OUTLINE", "BILLBOARD"
    sc.ridge_plant_level = "BY_DISTANCE"  # (builds the plants again)
    plantobjs = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    assert len(plantobjs) >= 3
    first = plantobjs[0]
    eye = first.location.copy() + __import__("mathutils").Vector((0.0, -0.5, 0.0))
    d = np.array([(o.location - eye).length for o in plantobjs])
    order = np.argsort(d)
    near, mid, far = (plantobjs[k] for k in (order[0], order[len(order) // 2], order[-1]))
    sc.ridge_lod_near = float(d[order[0]] + 0.1)
    sc.ridge_lod_far = float((d[order[len(order) // 2]] + d[order[-1]]) / 2)
    plant_looks.update_lod(s, eye=eye)
    assert (near["ridge_lod"], mid["ridge_lod"], far["ridge_lod"]) == ("SIMPLE", "SIMPLE_OUTLINE", "BILLBOARD")
    assert [bool(o.get(plant_looks.FACES)) for o in (near, mid, far)] == [False, False, True]
    assert plant_looks.update_lod(s, eye=eye) == 0  # nothing moved: nothing changed
    plant_looks.update_lod(s, eye=far.location.copy())  # the eye beside the far one now
    assert far["ridge_lod"] == "SIMPLE" and not far.get(plant_looks.FACES)


def test_timeline_typed_in_over_the_sliders(opened):  # noqa: F811
    """Fen 261203: "over each slider, can there be a manual input ... years and then a pulldown for which
    phase its relative to. For season, just a date selector"."""
    s = opened
    sc = bpy.context.scene
    sc.ridge_tl_after = s.timeline.timeline_view()["phases"][1][0]  # after Proposed
    sc.ridge_tl_years = 12.0
    v = s.timeline.timeline_view()
    assert v["after"] == v["phases"][1][0] and abs(v["years"] - 12.0) < 0.1
    assert abs(sc.ridge_timeline - v["pos"]) < 1e-6  # (the slider followed)
    sc.ridge_season_month = "10"
    sc.ridge_season_day = 20
    assert s.timeline.timeline_view()["season_text"] == "Oct 20" and sc.ridge_season == s.timeline.season_day


def test_turning_billboards_does_not_resample_the_ground_or_draw_lines(opened, monkeypatch):  # noqa: F811
    """Fen 261203, measured on Site B (review 261204): with Billboards on, each view move
    took half a second and the view filled with blue lines: a Locked Track constraint on every
    plant, which Blender worked out again on every move (and drew a line for), and Ridge took each
    turned plant for a moved one and looked up the ground under it. 0.25: Ridge turns the plants
    itself (no constraints, so no lines), only those whose direction to the eye changed, a bounded
    number at a time; a plant an older Ridge gave a constraint loses it; a turn never asks the ground."""
    import ridge_blender
    from ridge_blender import plant_looks
    from ridge_blender.session import SESSION as s

    scene = bpy.context.scene
    scene.ridge_plant_level = "SIMPLE"
    old = s.plant_objects()[0]
    con = old.constraints.new("LOCKED_TRACK")  # as a file saved by 0.24 has it
    con.name = plant_looks.TRACK
    scene.ridge_plant_level = "BILLBOARD"
    try:
        objs = s.plant_objects()
        assert len(objs) >= 2 and all(o[plant_looks.FACES] and not o.constraints for o in objs)
        asked = []
        grade = s.grade()
        real = grade.sample
        monkeypatch.setattr(grade, "sample", lambda pts: (asked.append(len(pts)), real(pts))[1])
        s._snapped_at = None  # (as on new ground)
        assert s.snap_to_ground(objs) == len(objs) and asked == [len(objs)]  # first time: all, in one call
        asked.clear()
        centre = sum((o.location for o in objs), Vector()) / len(objs)
        eye = centre + Vector((500.0, 0.0, 20.0))
        plant_looks.turn_billboards(eye, everything=True)
        bpy.context.view_layer.update()
        before = [o.rotation_euler.z for o in objs]
        # the eye moves a little: nobody is more than two degrees off, nobody turns
        assert plant_looks.turn_billboards(eye + Vector((0.0, 3.0, 0.0))) == 0
        assert [o.rotation_euler.z for o in objs] == before and not plant_looks.turned_by_ridge()
        # round to the other side: everybody is off, at most `budget` turn now, the rest wait
        far = centre + Vector((-500.0, 0.0, 20.0))
        left = plant_looks.turn_billboards(far, budget=1)
        assert left == len(objs) - 1 and sum(a != b for a, b in zip(before, [o.rotation_euler.z for o in objs])) == 1
        while plant_looks.turn_billboards(far, budget=1):
            pass
        assert all(a != b for a, b in zip(before, [o.rotation_euler.z for o in objs]))
        # Blender says every turned plant "moved": Ridge knows it did that itself, and asks no ground
        ridge_blender._on_depsgraph(scene, bpy.context.evaluated_depsgraph_get())
        bpy.context.view_layer.update()
        assert asked == [] and not plant_looks.turned_by_ridge()
        z_before = objs[0].location.z
        objs[0].location.x += 2.0  # one plant really moved
        assert s.snap_to_ground(objs) == 1 and asked == [1]
        objs[0].location.z = z_before + 50.0  # lifted off the ground
        # (0.58.0: put back on it at once, as at the end of a move, where Blender's move tool had put back the height
        # it began with: Fen 261213, "the man only follows the surface after a refresh". Until then a plant moved
        # only up or down was left where it was, and so was one whose move ended where Ridge had last seen it)
        assert s.snap_to_ground(objs[:1]) == 1 and abs(objs[0].location.z - z_before) < 5.0
        assert s.snap_to_ground(objs[:1]) == 0  # (on the ground where Ridge put it: nothing to do)
        assert s.snap_to_ground(objs[:1], force=True) == 1 and abs(objs[0].location.z - z_before) < 5.0
        # (it stands somewhere else now: its turn is worked out from there)
        plant_looks.turn_billboards(far, everything=True)
        want = np.arctan2(far.y - objs[0].location.y, far.x - objs[0].location.x) + np.pi / 2
        assert abs((objs[0].rotation_euler.z - want + np.pi) % (2 * np.pi) - np.pi) < 1e-5
    finally:
        scene.ridge_plant_level = "SIMPLE"


def test_save_draws_the_view_once(opened, monkeypatch):  # noqa: F811
    """Review of 0.23.1 (261204): Save took 41 s on Site B against 22 for a Refresh, because
    it drew the whole view twice: in its Refresh, and again after writing the same model."""
    from ridge_blender import lists
    from ridge_blender.session import SESSION as s

    drawn, rows = [], []
    real = type(s)._build_view
    monkeypatch.setattr(type(s), "_build_view", lambda self: (drawn.append(1), real(self))[1])
    real_items = lists.items
    monkeypatch.setattr(lists, "items", lambda key: (rows.append(key), real_items(key))[1])
    s.ifc_dirty = True
    bpy.ops.ridge.save()
    assert drawn == [1]
    assert rows.count("plants") == 1  # and each list's rows worked out once in that redraw


def test_refresh_redraws_only_when_something_changed(opened, monkeypatch):  # noqa: F811
    """Review of 0.23.1 (261204): on Site B a Refresh with nothing changed took 22 s, all
    of it drawing the same view again. Now it draws nothing and says so; a moved plant still
    redraws."""
    from ridge_blender.session import SESSION as s

    assert isinstance(type(s).ifc_dirty, property)  # (the edit counter, not hidden by a class attribute)
    bpy.ops.ridge.refresh()  # (whatever the fixture left to do)
    drawn = []
    real = type(s)._build_view
    monkeypatch.setattr(type(s), "_build_view", lambda self: (drawn.append(1), real(self))[1])
    bpy.ops.ridge.refresh()
    assert drawn == [] and s.last_refresh_said.startswith("Nothing changed (")
    bpy.ops.ridge.refresh()
    assert drawn == []
    tree = s.plant_objects()[0]
    tree.location.x += 2.0
    bpy.ops.ridge.refresh()
    assert drawn == [1] and "1 edit applied" in s.last_refresh_said and "view redrawn" in s.last_refresh_said
    bpy.context.scene.ridge_plant_level = "SIMPLE"  # a display choice redraws by itself, as before
    bpy.ops.ridge.refresh()
    assert len(drawn) <= 2 and s.last_refresh_said.startswith("Nothing changed (")


def test_bloom_shows_on_bare_branches_and_in_the_outlined_styles(opened, tmp_path):  # noqa: F811
    """Fen 261204: "it doesn't seem like the bloom times are working". Probed: only a Complex model
    with flowers showed bloom, and only while it had leaves (a cherry blooms before its Leaf out);
    the outlined styles never showed it. Now a model's flowers show on its bare branches too, an
    outlined plant with a Bloom color is drawn in it in its bloom dates (with or without a model),
    and its options say what it is doing on the season's day."""
    from test_plant_speed_blender import _kind, _model, _objs

    from ridge_blender import plant_models
    from ridge_blender.ridge_core import phases, plantlife, plants

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    scene = bpy.context.scene
    scene.ridge_season_materials = False
    plain, pe = _kind(s, "Plainbush", n=1)
    fancy, fe = _kind(s, "Fancytree", n=1, at=(-50.0, -40.0))
    phases.set_phase_date(s.project, "existing", "20200101")
    for t in (plain, fancy):
        plantlife.set_value(s.project, t, "BloomStart", "0501")
        plantlife.set_value(s.project, t, "BloomEnd", "0520")
        plantlife.set_value(s.project, t, "BloomColour", "#ff00ff")
    for el in (*pe, *fe):
        plants.set_status(s.project, [el], "existing", "Existing")
    s.timeline.forget_life()
    s.build_view()
    trunk = _model("bq_fancy")
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1.0, subdivisions=2, location=(40.0, 40.0, 8.0))
    flowers = bpy.context.active_object
    flowers.data.materials.append(bpy.data.materials.new("bq_Flower_fancy"))
    plant_models.use_selected(s, fancy.GlobalId, [trunk, *trunk.children, flowers], render=False)
    scene.ridge_timeline_on = True
    scene.ridge_timeline = 0.9
    whole, wood, _leaves = plant_models.mesh_names("Fancytree")

    def look(el):
        o = _objs(s, [el])[0]
        m = o.data.materials[0] if o.data.materials else None
        return o.data.name, (tuple(round(c, 2) for c in m.diffuse_color[:3]) if m else None)

    scene.ridge_plant_level = "COMPLEX"
    scene.ridge_season = 100  # before its bloom and its leaves: its wood
    assert look(fe[0])[0] == wood
    scene.ridge_season = 125  # in bloom, ten days before its Leaf out: flowers on bare branches
    name = look(fe[0])[0]
    assert name not in (wood, whole) and "flowers" in name and "bare" in name
    assert any(m.name == "bq_Flower_fancy" or "Flower" in m.name for m in _objs(s, fe)[0].data.materials)
    scene.ridge_season = 137  # leaves and flowers: the whole model
    assert look(fe[0])[0] == whole
    scene.ridge_season = 150  # after its bloom: leaves alone
    assert look(fe[0])[0] not in (whole, wood)
    for level in ("SIMPLE_OUTLINE",):  # (an outlined Billboard needs its kind's picture: none rendered here)
        scene.ridge_plant_level = level
        scene.ridge_season = 150
        green = look(pe[0])[1]
        scene.ridge_season = 125
        for el in (pe[0], fe[0]):  # with a model or without: its Bloom colour
            assert look(el)[1] == (1.0, 0.0, 1.0) != green, level
        scene.ridge_season = 150
        assert look(pe[0])[1] == green
    plantlife.set_value(s.project, plain, "BloomColour", "")  # no colour to draw it in: as its leaves
    s.timeline.forget_life()
    scene.ridge_plant_level = "SIMPLE_OUTLINE"
    scene.ridge_season = 125
    assert look(pe[0])[1] == green
    said = s.plants.plant_options(fancy.GlobalId).lines[-1]
    assert said.startswith("On May 5:") and "in bloom (May 1 to May 20)" in said and "no leaves (out May 15)" in said
    assert s.plants.plant_options(pe[0].GlobalId).lines[-1].startswith("On May 5:")
    scene.ridge_timeline_on = False
    scene.ridge_plant_level = "SIMPLE"


def test_phases_and_states_lists_in_blender(opened):  # noqa: F811
    """Fen 261210: under General, Phases and Design states as lists: one ticked, renamed in place, reordered."""
    from ridge_blender import lists

    s = opened
    p2 = s.new_phase("Phase 9")
    assert p2 in [it.id for it in lists._items_raw("phases")]
    ticks = [it.on for it in lists._items_raw("phases")]
    assert ticks.count(True) == 1
    one = s.new_state("Try A")
    two = s.new_state("Try B")
    rows = lists._items_raw("states")
    assert [r.name for r in rows][-2:] == ["Try A", "Try B"] and rows[-1].prefix.endswith("↳ ")
    lists.set_on("states", one, True)
    assert s.sid == one and bpy.context.scene.ridge_state == one
    assert s.rename_state(two, "Try B2")
    assert "Try B2" in [r.name for r in lists._items_raw("states")]
    first = [it.id for it in lists._items_raw("phases")][0]
    lists.set_on("phases", first, True)
    assert s.phase_id() == first
    assert lists.options("phases", p2).fields and lists.options("states", two).buttons


def test_every_list_has_a_type_pulldown_and_a_search_in_blender(opened):  # noqa: F811
    """Fen 261210: over every list, a type pulldown (the types in the list) and a search."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import lists

    s = opened
    s.new_state("Try A")
    s.new_state("Other idea")
    lists.sync_list("states")
    wm = bpy.context.window_manager
    lists.draw(_Layout([]), SimpleNamespace(window_manager=wm, scene=bpy.context.scene), "states")  # (draws them)
    assert hasattr(wm, "ridge_kind_states") and hasattr(wm, "ridge_find_states")
    kinds = [v for v, _l, _d in lists._kinds_of("states")(None, bpy.context)]
    assert kinds == ["ALL", "state"]
    me = SimpleNamespace(bitflag_filter_item=1 << 30)
    wm.ridge_find_states = "idea"
    flags, _ = lists.RIDGE_UL_items.filter_items(me, bpy.context, wm, "ridge_list_states")
    names = [r.title for r, f in zip(wm.ridge_list_states, flags) if f]
    assert names == ["Other idea"]
    wm.ridge_find_states = ""
    flags, _ = lists.RIDGE_UL_items.filter_items(me, bpy.context, wm, "ridge_list_states")
    assert all(flags)


def test_spot_elevations_in_blender(opened):  # noqa: F811
    """Fen 261210: Labels › Spot elevations: one at the 3D cursor shows a circle with a cross and its elevation over
    the view, and its row says the number."""
    from ridge_blender import lists

    s = opened
    sc = s.scale
    bpy.context.scene.cursor.location = (5.0 * sc, 5.0 * sc, 0.0)
    assert bpy.ops.ridge.spot_at_cursor() == {"FINISHED"}
    [it] = lists._items_raw("spots")
    assert it.info and it.info != "–" and not it.error
    assert len(s.spot_lines) == 3 and s.spot_texts[0][0] == it.info
    assert bpy.ops.ridge.spot_on_selected() == {"CANCELLED"}  # (nothing selected: said, nothing made)


def test_the_options_of_a_phase_a_spot_and_stairs_draw_in_blender(opened):  # noqa: F811
    """0.45/0.46: every option field has its Blender property or its menu (a phase's Starts from, a spot's operation
    and vertex, stairs' stations): drawing them names nothing that isn't there."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import lists

    s = opened
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=400), active_object=None,
                          view_layer=bpy.context.view_layer)  # fmt: skip
    p2 = s.new_phase("Phase 9")
    lists.sync_list("phases")
    lists.select("phases", p2)
    lists._draw_options(_Layout([]), ctx, "phases")
    g = s.spots.add_spot(xy=(5.0, 5.0))
    lists.sync_list("spots")
    lists.select("spots", g)
    lists._draw_options(_Layout([]), ctx, "spots")
    h = s.hardscape.add_hardscape("Stairs", "Steps", "", [(0.0, 0.0), (8.0, 0.0)], Width=3.0)
    lists.sync_list("hardscape")
    lists.select("hardscape", h)
    lists._draw_options(_Layout([]), ctx, "hardscape")


def test_habitat_pattern_in_blender(opened):  # noqa: F811
    """0.47: the Habitat Pattern list (Settings first, worked out on asking) and its lines over the view."""
    from ridge_blender import lists

    s = opened
    lists.sync_list("habitat")
    assert [it.id for it in lists._items_raw("habitat")] == ["settings"]
    lists.select("habitat", "settings")
    assert bpy.ops.ridge.list_action(key="habitat", action="habitat_work_out") == {"FINISHED"}
    assert s.habitat.habitat_view() is not None
    lists.set_option("habitat", "settings", "EdgeDepth", 50.0)
    from ridge_blender.ridge_core import habitat

    assert habitat.settings(s.project)["EdgeDepth"] == 50.0
    # Fen 261210: translucent volumes in 3D, in Planting's "Habitat pattern" folder, on the ground
    import shapely

    from ridge_blender import habitat_view, view

    wood = shapely.box(-100.0, -100.0, 100.0, 100.0)
    hv = {"patches": [habitat.Patch("W1", wood, wood.buffer(-50), 1.0, 0.2, 0.8, 1.0)], "pools": []}
    made = habitat_view.build(s, hv)
    assert {o["ridge_habitat_kind"] for o in made} == {"woodland", "interior"}
    folder = view.collection("sub:habitat")
    assert folder is not None and all(o.name in folder.objects for o in made)
    assert all(o.active_material.diffuse_color[3] < 0.5 for o in made)  # see-through
    habitat_view.build(s, None)
    assert not habitat_view.objects()


def test_stairs_seams_and_a_linked_building_in_blender(opened, tmp_path):  # noqa: F811
    """0.46: Merge's switch draws seams over the view; an architect's IFC linked from Structures; its layers."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("architects_ifc", Path(__file__).parents[2] / "core" / "tests"
                                                  / "architects_ifc.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _architects_ifc = mod._architects_ifc

    from ridge_blender import lists

    s = opened
    s.hardscape.add_hardscape("Area", "Patio", "", [(30.0, 0.0), (50.0, 0.0), (50.0, 10.0), (30.0, 10.0)])
    s.hardscape.add_hardscape("Area", "Path", "", [(50.3, 2.0), (70.0, 2.0), (70.0, 8.0), (50.3, 8.0)])
    wm = bpy.context.window_manager
    assert wm.ridge_hardscape_merge is False
    wm.ridge_hardscape_merge = True
    assert s.hardscape.hardscape_merge()[0] and s.seam_lines_world
    wm.ridge_hardscape_merge_distance = 0.1
    assert abs(s.hardscape.hardscape_merge()[1] - 0.1) < 1e-6 and not s.seam_lines_world
    oe, on, oh = s.project.origin
    mm = s.project.length_unit.metres * 1000.0
    (tmp_path / "arch").mkdir()
    path = _architects_ifc(tmp_path / "arch" / "House.ifc", (oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)
    assert bpy.ops.ridge.link_model(filepath=str(path)) == {"FINISHED"}
    b = lists.current("buildings")
    lists.sync_list("linked_layers")
    assert {it.id for it in lists._items_raw("linked_layers")} == {"A-WALL", "A-FURN"}
    lists.set_shown("linked_layers", "A-FURN", True)
    assert {it.id: it.shown for it in s.structures.linked_layer_items(b)}["A-FURN"] is True


def test_retaining_wall_in_the_add_menu_in_blender(opened):  # noqa: F811
    """0.48 (Fen 261211): Retaining wall in the + menu: a line started at the cursor that becomes a wall."""
    s = opened
    bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)
    assert bpy.ops.ridge.add_wall() == {"FINISHED"}
    assert s.alignments.pending_walls == 1
