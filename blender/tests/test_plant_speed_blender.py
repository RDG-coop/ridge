"""Plants in large numbers (0.25, Fen 261204, after measuring every style on Site B with
Botaniq's models): a change of style and a slider step do only what changed; no two plants quite
alike; lighter Complex models for the 3D view; seasons by material."""

import math

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _model(name, leaf_name="Oak leaves", detail=3):
    """A trunk and a crown, the crown with enough faces to be worth making lighter."""
    bark, leaf = bpy.data.materials.new(f"{name} bark"), bpy.data.materials.new(leaf_name)
    leaf.use_nodes = True
    leaf.diffuse_color = (0.2, 0.6, 0.2, 1.0)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=4.0, location=(40.0, 40.0, 2.0))
    trunk = bpy.context.active_object
    trunk.data.materials.append(bark)
    bpy.ops.mesh.primitive_ico_sphere_add(radius=3.0, subdivisions=detail, location=(40.0, 40.0, 6.0))
    crown = bpy.context.active_object
    crown.data.materials.append(leaf)
    crown.parent = trunk
    crown.matrix_parent_inverse = trunk.matrix_world.inverted()
    trunk.name = name
    return trunk


def _kind(s, name, n=3, at=(-50.0, -60.0)):
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    t = plants.add_species(s.project, name, botanical_name=f"{name} testii")
    plants.set_plant_type(s.project, t, "Tree")
    g = GradeSampler(s.project, s.sid)
    els = [plants.place_plant(s.project, t, at[0] + 4.0 * k, at[1], g, sid=states.BASE) for k in range(n)]
    return t, els


def _objs(s, els):
    by = {o.get("ridge_guid"): o for o in s.plant_objects()}
    return [by[el.GlobalId] for el in els]


def _tris(me):
    return sum(len(p.vertices) - 2 for p in me.polygons)


def test_a_change_of_style_and_a_slider_step_do_only_what_changed(opened, monkeypatch):  # noqa: F811
    """Measured 261204: a change of style rebuilt the whole view (6 s on Site B, 50 s with five
    times its plants), and every slider step asked the IFC each plant's kind again (a second a step
    with 10,800 plants). Now a style change gives each plant its mesh and draws nothing else, and a
    step reads nothing from the IFC."""
    import ifcopenshell.util.element

    from ridge_blender import plant_looks

    s = opened
    scene = bpy.context.scene
    scene.ridge_timeline_on = False
    _t, els = _kind(s, "Elm")
    s.build_view()
    objs = _objs(s, els)
    monkeypatch.setattr(s, "build_view", lambda *a, **k: (_ for _ in ()).throw(AssertionError("view rebuilt")))
    for level in ("SIMPLE_OUTLINE", "BILLBOARD_OUTLINE", "BY_DISTANCE", "COMPLEX", "SIMPLE"):
        scene.ridge_plant_level = level
        assert [o.name for o in _objs(s, els)] == [o.name for o in objs]  # the same objects, restyled
    scene.ridge_plant_level = "BILLBOARD_OUTLINE"
    assert all(o[plant_looks.FACES] for o in objs)
    scene.ridge_plant_level = "SIMPLE"
    assert not any(o[plant_looks.FACES] for o in objs) and objs[0].data.name.startswith("Ridge species")

    scene.ridge_timeline_on = True
    scene.ridge_timeline = 0.3
    asked = []
    real = ifcopenshell.util.element.get_type
    monkeypatch.setattr(ifcopenshell.util.element, "get_type", lambda el: (asked.append(el), real(el))[1])
    before = [tuple(o.scale) for o in objs]
    scene.ridge_timeline = 0.9
    scene.ridge_season = 20
    scene.ridge_season = 200
    assert asked == []  # nothing asked of the IFC while the sliders move
    assert [tuple(o.scale) for o in objs] != before  # (and they did grow)
    # ... until something in the IFC changes: then it is read again
    s.timeline.forget_life()
    scene.ridge_timeline = 0.5
    assert asked
    scene.ridge_timeline_on = False


def test_an_outlined_plants_colour_is_read_from_its_picture_once():
    """Measured 261204: the outlined styles were four to five times slower on the sliders than the
    textured ones: each step read every pixel of every kind's picture to find its color."""
    from ridge_blender import plant_looks

    img = bpy.data.images.new("Ridge test picture", 8, 8, alpha=True)
    px = np.zeros((64, 4), np.float32)
    px[:32] = (0.2, 0.6, 0.1, 1.0)  # half of it a green plant, the rest see-through
    img.pixels.foreach_set(px.ravel())
    assert np.allclose(plant_looks.mean_colour(img), (0.2, 0.6, 0.1), atol=0.01)
    px[:32] = (0.9, 0.1, 0.1, 1.0)
    img.pixels.foreach_set(px.ravel())  # (never done to a plant's picture: a new render is a new picture)
    assert np.allclose(plant_looks.mean_colour(img), (0.2, 0.6, 0.1), atol=0.01)  # kept, not read again
    clear = bpy.data.images.new("Ridge test clear picture", 4, 4, alpha=True)
    clear.pixels.foreach_set(np.zeros(64, np.float32))
    assert plant_looks.mean_colour(clear) is None and plant_looks.mean_colour(clear) is None


def test_no_two_plants_of_a_kind_look_like_copies(opened):  # noqa: F811
    """Fen 261204: "by default would like to have a random rotation about the Z axis, so the trees
    don't look like copies. Also would like an inputable variance in scale, defaulting to say 15%"
    ... "each plant would be assigned its random rotation and scale, and then it would stay with
    the plant." For looks only: the IFC is not touched."""
    from ridge_blender import plant_looks
    from ridge_blender.ridge_core import plantlife

    s = opened
    scene = bpy.context.scene
    rna = bpy.types.Scene.bl_rna.properties
    assert rna["ridge_plant_random_turn"].default and rna["ridge_plant_size_variation"].default == 15.0
    scene.ridge_plant_random_turn, scene.ridge_plant_size_variation = True, 15.0
    scene.ridge_timeline_on = False
    _t, els = _kind(s, "Ash", n=6)
    edits = s.edit_count
    s.build_view()
    scene.ridge_plant_level = "SIMPLE"
    objs = _objs(s, els)
    turns = [o.rotation_euler.z for o in objs]
    sizes = [o.scale[2] for o in objs]
    assert len({round(v, 4) for v in turns}) == 6 and len({round(v, 4) for v in sizes}) == 6
    assert all(0.85 <= v <= 1.15 for v in sizes) and all(o.scale[0] == o.scale[2] for o in objs)
    for el, o in zip(els, objs):  # each plant's own, from its GlobalId
        turn, size = plantlife.variation(el.GlobalId)
        assert abs(o.rotation_euler.z - turn * 2 * math.pi) < 1e-5 and abs(o.scale[2] - (1 + 0.15 * size)) < 1e-5
    # it stays with the plant: another style and back, the view drawn again
    scene.ridge_plant_level = "COMPLEX"
    assert [o.rotation_euler.z for o in objs] == turns
    scene.ridge_plant_level = "BILLBOARD_OUTLINE"  # a Billboard faces the view (its size is still its own)
    plant_looks.turn_billboards(
        objs[0].location + __import__("mathutils").Vector((0.0, -100.0, 0.0)), everything=True
    )
    assert [round(o.scale[2], 5) for o in objs] == [round(v, 5) for v in sizes]
    scene.ridge_plant_level = "SIMPLE"
    s.build_view()
    objs = _objs(s, els)
    assert [round(o.rotation_euler.z, 5) for o in objs] == [round(v, 5) for v in turns]
    assert [round(o.scale[2], 5) for o in objs] == [round(v, 5) for v in sizes]
    # on the timeline: its size on the date, times its own
    scene.ridge_timeline_on = True
    scene.ridge_timeline = 1.0
    grown = [o.scale[2] for o in objs]
    scene.ridge_plant_size_variation = 0.0
    even = [o.scale[2] for o in objs]
    assert len({round(v, 5) for v in even}) == 1
    assert all(abs(g / e - s0) < 1e-4 for g, e, s0 in zip(grown, even, sizes))
    scene.ridge_timeline_on = False
    # both off: every plant as its kind
    scene.ridge_plant_random_turn = False
    assert all(o.rotation_euler.z == 0.0 and tuple(o.scale) == (1.0, 1.0, 1.0) for o in objs)
    scene.ridge_plant_size_variation = 30.0
    assert all(abs(o.scale[2] - (1 + 0.30 * plantlife.variation(el.GlobalId)[1])) < 1e-5 for el, o in zip(els, objs))
    assert s.edit_count == edits  # (the IFC untouched: nothing to save)
    scene.ridge_plant_random_turn, scene.ridge_plant_size_variation = True, 15.0


def test_lighter_complex_models_in_the_view_the_full_one_in_a_render(opened, tmp_path):  # noqa: F811
    """Fen 261204 ("Can we try this as an option? Would it be autogenerated from the complex
    model?"): Botaniq's trees are up to 483,000 triangles; with Lighter Complex models on, the 3D
    view shows a copy Ridge makes from the model, once; a render uses the full model."""
    from ridge_blender import plant_looks, plant_models

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    scene = bpy.context.scene
    scene.ridge_timeline_on = False
    t, els = _kind(s, "Oak", n=2)
    s.build_view()
    trunk = _model("Botaniq oak", detail=6)  # (a crown of 20,480 triangles)
    plant_models.use_selected(s, t.GlobalId, [trunk, *trunk.children], render=False)
    scene.ridge_plant_level = "COMPLEX"
    objs = _objs(s, els)
    full = objs[0].data
    assert full.name == plant_models.mesh_names("Oak")[0] and _tris(full) > 20000
    scene.ridge_complex_light = True
    light = objs[0].data
    assert light is not full and light is objs[1].data and light.name == f"{full.name} [light]"
    assert 0.10 * _tris(full) < _tris(light) < 0.22 * _tris(full)  # Keep: 15%
    assert [m.name for m in light.materials] == [m.name for m in full.materials]
    assert plant_models.light_mesh(full, 15.0) is light  # made once
    scene.ridge_complex_light_keep = 50.0
    assert 0.4 * _tris(full) < _tris(objs[0].data) < 0.6 * _tris(full)
    # a render: the full model, and the lighter one back after
    plant_looks.for_render(s, scene, True)
    assert objs[0].data is full
    plant_looks.for_render(s, scene, False)
    assert objs[0].data.name == f"{full.name} [light]"
    # a model that is light already is shown as it is (the Simple model, a small shrub)
    small = bpy.data.meshes.new("small")
    small.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    assert plant_models.light_mesh(small, 15.0) is small
    scene.ridge_complex_light = False
    assert objs[0].data is full
    scene.ridge_complex_light_keep = 15.0


def test_seasons_by_material(opened, tmp_path):  # noqa: F811
    """Fen 261204: "So the leaves falling, bloom color, etc would be just by making the leaf
    material transparent? ... It could fade by unevenly removing small splotches rather than a
    straight transparency to mimic leaf fall" ... "can we make this an option that we can toggle so
    I can feel it out in real time?" With it on, a kind shows one mesh all year; its leaf material
    is told how much is on and how much has turned, and hides and turns patch by patch."""
    from ridge_blender import plant_models
    from ridge_blender.ridge_core import phases, plantlife, plants

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    scene = bpy.context.scene
    t, els = _kind(s, "Beech", n=2)
    phases.set_phase_date(s.project, "existing", "20260101")
    plantlife.set_value(s.project, t, "FallColour", "#cc6600")
    for el in els:
        plants.set_status(s.project, [el], "existing", "Existing")
    s.timeline.forget_life()
    s.build_view()
    trunk = _model("Botaniq beech", leaf_name="bq_Leaf_Beech")
    plant_models.use_selected(s, t.GlobalId, [trunk, *trunk.children], render=False)
    scene.ridge_plant_level = "COMPLEX"
    scene.ridge_timeline_on = True
    scene.ridge_season = 200  # high summer
    objs = _objs(s, els)
    whole, wood, _leaves = plant_models.mesh_names("Beech")
    assert objs[0].data.name == whole
    scene.ridge_season_materials = True
    me = objs[0].data
    # (0.33.1: the model itself, its species' season materials on its plants' slots: no mesh made)
    assert me.name == whole and objs[1].data is me
    leaf = next(sl.material for sl in objs[0].material_slots
                if sl.link == "OBJECT" and sl.material and sl.material.get("ridge_season_role") == "leaves")  # fmt: skip
    assert objs[1].material_slots[[sl.material for sl in objs[0].material_slots].index(leaf)].material is leaf
    assert leaf.name != "bq_Leaf_Beech" and bpy.data.materials["bq_Leaf_Beech"].get("ridge_season_role") is None
    nodes = leaf.node_tree.nodes

    def now():
        return (round(nodes[plant_models.AMOUNT].outputs[0].default_value, 3),
                round(nodes[plant_models.TURN].outputs[0].default_value, 3))  # fmt: skip

    assert now() == (1.0, 0.0)
    made = len(bpy.data.meshes)
    fall = plantlife.day_of_year(plantlife.value(s.project, t, "LeafFall")[0])
    scene.ridge_season = fall - 15  # turning, all still on
    assert now()[0] == 1.0 and 0.0 < now()[1] < 1.0 and objs[0].data is me
    assert np.allclose(nodes[plant_models.FALL_RGB].outputs[0].default_value[:3], (0.8, 0.4, 0.0), atol=0.21)
    scene.ridge_season = fall - 3  # dropping
    assert 0.0 < now()[0] < 1.0 and now()[1] == 1.0 and objs[0].data is me
    assert len(bpy.data.meshes) == made  # one mesh for all of it: no model made per look
    assert (
        leaf.diffuse_color[3] < 1.0 and leaf.diffuse_color[0] > leaf.diffuse_color[2]
    )  # (Solid view: thinned, turned)
    scene.ridge_season = 20  # winter: nothing on it, its wood alone (lighter to draw)
    assert objs[0].data.name == wood and now()[0] == 0.0
    scene.ridge_season = plantlife.day_of_year(plantlife.value(s.project, t, "LeafOut")[0]) + 3  # opening
    assert objs[0].data is me and 0.0 < now()[0] < 1.0 and now()[1] == 0.0
    # the timeline off: its model as it came
    scene.ridge_timeline_on = False
    assert objs[0].data is me and now() == (1.0, 0.0)
    # a Cycles render is let through more hidden leaves (8 of them painted a half-bare tree black)
    from ridge_blender import plant_looks

    scene.render.engine = "CYCLES"
    was = scene.cycles.transparent_max_bounces = 8
    plant_looks.for_render(s, scene, True)
    assert scene.cycles.transparent_max_bounces == plant_looks.SEE_THROUGH
    plant_looks.for_render(s, scene, False)
    assert scene.cycles.transparent_max_bounces == was  # the user's own setting back
    # the old way is still there, beside it
    scene.ridge_season_materials = False
    assert objs[0].data.name == whole
    scene.ridge_timeline_on = True
    scene.ridge_season = 20
    assert objs[0].data.name == wood
    scene.ridge_timeline_on = False


def test_a_season_material_hides_and_turns_patch_by_patch(tmp_path):
    """What the material itself does, rendered: half its amount hides about half of the leaves in
    patches (not an even fade), none of it hides them all, and turned leaves take the fall color."""
    from ridge_blender import plant_models

    class T:
        Name = "Render oak"

    mat = bpy.data.materials.new("bq_Leaf_Render-oak")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.1, 0.6, 0.1, 1.0)
    season = plant_models.season_material(mat, T, "leaves", height=4.0)
    assert plant_models.season_material(mat, T, "leaves", height=4.0) is season  # made once

    def shot(amount, turned):
        nodes = season.node_tree.nodes
        nodes[plant_models.AMOUNT].outputs[0].default_value = amount
        nodes[plant_models.TURN].outputs[0].default_value = turned
        nodes[plant_models.FALL_RGB].outputs[0].default_value = (0.9, 0.3, 0.0, 1.0)
        scene = bpy.data.scenes.new("shot")
        me = bpy.data.meshes.new("wall")
        me.from_pydata([(-2, 0, 0), (2, 0, 0), (2, 0, 4), (-2, 0, 4)], [], [(0, 1, 2, 3)])
        me.materials.append(season)
        scene.collection.objects.link(bpy.data.objects.new("wall", me))
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        cam.data.type, cam.data.ortho_scale = "ORTHO", 4.0
        cam.location, cam.rotation_euler = (0.0, -10.0, 2.0), (math.pi / 2, 0.0, 0.0)
        scene.collection.objects.link(cam)
        scene.camera = cam
        scene.world = bpy.data.worlds.new("w")
        scene.world.color = (1.0, 1.0, 1.0)
        r = scene.render
        r.engine, r.film_transparent, r.resolution_x, r.resolution_y = "CYCLES", True, 48, 48
        r.resolution_percentage = 100
        scene.cycles.samples, scene.cycles.device = 8, "CPU"
        scene.view_settings.view_transform = "Standard"
        r.filepath = str(tmp_path / f"s{amount}{turned}.png")
        bpy.ops.render.render(write_still=True, scene=scene.name)
        im = bpy.data.images.load(r.filepath)
        px = np.asarray(im.pixels[:]).reshape(48, 48, 4)
        bpy.data.scenes.remove(scene)
        return px

    full, half, none = shot(1.0, 0.0), shot(0.5, 0.0), shot(0.0, 0.0)
    assert (full[..., 3] > 0.5).mean() > 0.97 and (none[..., 3] > 0.5).mean() < 0.03
    there = half[..., 3] > 0.5
    assert 0.2 < there.mean() < 0.8  # about half
    assert ((half[..., 3] > 0.9) | (half[..., 3] < 0.1)).mean() > 0.6  # in patches: mostly there or not, not a veil
    green = full[..., :3][full[..., 3] > 0.5].mean(axis=0)
    turned = shot(1.0, 1.0)
    rust = turned[..., :3][turned[..., 3] > 0.5].mean(axis=0)
    assert green[1] > green[0] and rust[0] > rust[1] > rust[2]  # green, then the fall colour
    part = shot(1.0, 0.5)[..., :3].reshape(-1, 3)
    reddish = (part[:, 0] > part[:, 1]).mean()
    assert 0.2 < reddish < 0.8  # some patches turned, some not yet


def test_a_turned_or_grown_plant_is_not_an_edit(opened):  # noqa: F811
    """0.25: Ridge turns Billboards to the eye, gives each plant its own turn and size and scales
    it on the timeline. None of that is the user moving a plant: nothing to Refresh, the phase can
    be switched. A plant dragged somewhere else still is."""
    from mathutils import Vector

    from ridge_blender import plant_looks

    s = opened
    scene = bpy.context.scene
    _t, els = _kind(s, "Larch")
    s.refresh()
    objs = _objs(s, els)
    assert not s._diff()["moved"]
    scene.ridge_plant_level = "BILLBOARD_OUTLINE"
    plant_looks.turn_billboards(objs[0].location + Vector((80.0, 30.0, 0.0)), everything=True)
    scene.ridge_plant_size_variation = 40.0
    scene.ridge_timeline_on = True
    scene.ridge_timeline = 0.8
    bpy.context.view_layer.update()
    assert not s._diff()["moved"]
    objs[1].location.x += 3.0
    assert s._diff()["moved"] == [objs[1]]
    objs[1].location.x -= 3.0
    scene.ridge_timeline_on = False
    scene.ridge_plant_size_variation = 15.0
    scene.ridge_plant_level = "SIMPLE"


def test_measure_plant_display_speed(opened, tmp_path):  # noqa: F811
    """Fen 261204 ("that sounds perfect"): a button that turns the view once round in every style
    and steps the sliders, and says frames a second for each on this computer. Everything is put
    back; without a window it says so plainly instead of measuring nothing."""
    from types import SimpleNamespace

    from mathutils import Quaternion

    from ridge_blender import speed
    from ridge_blender.lists import plant_level_items

    s = opened
    scene = bpy.context.scene
    scene.ridge_plant_level = "SIMPLE"
    scene.ridge_timeline_on = False
    with pytest.raises(RuntimeError, match="needs a 3D view on screen"):  # no window here: said, nothing measured
        bpy.ops.ridge.time_plant_levels()
    view = SimpleNamespace(view_rotation=Quaternion())
    drawn, seen = [], []

    def draw():
        drawn.append(scene.ridge_plant_level)
        seen.append(tuple(round(v, 4) for v in view.view_rotation))

    result = speed.measure(s, bpy.context, view=view, draw=draw, frames=8, steps=3)
    labels = [label for _id, label, _tip in plant_level_items()]
    # 0.102.0: the styles that show snow, again with it
    snowy = [f"{label}, with snow" for i, label, _t in plant_level_items() if i in speed.SNOWY]
    assert [r[0] for r in result["rows"]] == labels + snowy and all(r[1] > 0 for r in result["rows"])
    from ridge_blender import plant_looks

    assert not plant_looks.SNOW_NOW[0]  # (put back)
    assert result["plants"] == len(s.plant_objects()) and result["rows"][0][2] > 0
    assert set(drawn) == {i for i, _l, _t in plant_level_items()}  # every style was drawn
    assert len(set(seen)) >= 8  # the view turned between frames
    assert set(result["sliders"]) == {"years", "season"}
    # put back as it was
    assert scene.ridge_plant_level == "SIMPLE" and not scene.ridge_timeline_on
    assert tuple(view.view_rotation) == tuple(Quaternion())
    text = speed.report(result)
    assert text.startswith(f"Plant display speed: {result['plants']:,} plants (Blender ")
    assert all(f"  {label}: " in text for label in labels) and "Season slider" in text
    assert "frames a second" in text and "triangles" in text and "s to change to" in text
    # 0.100.0 (Fen 261220: "throw a spreadsheet to show the performance difference")
    import csv

    path = tmp_path / "speed.csv"
    speed.write_csv(result, path)
    rows = list(csv.reader(open(path, encoding="utf-8")))
    assert rows[0][:5] == ["Plants show", "Frames a second", "Rated", "Triangles", "Seconds to change to it"]
    assert [r[0] for r in rows[1 : 1 + len(labels) + len(snowy)]] == labels + snowy
    assert ["Season", rows[-1][1]] == rows[-1]


def test_a_plant_wears_what_its_models_materials_read_from_the_object(opened, tmp_path):  # noqa: F811
    """Found 261204 rendering Fen's Botaniq beech: its leaves came out black. Botaniq's leaf
    material reads its brightness from a property on the object ("bq_brightness"); Ridge's plant
    objects had none, so it read 0. The model keeps those numbers and every plant showing it has them."""
    from ridge_blender import plant_models

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    scene = bpy.context.scene
    scene.ridge_timeline_on = False
    t, els = _kind(s, "Hornbeam", n=2)
    s.build_view()
    trunk = _model("bq_Tree_Carpinus")
    crown = trunk.children[0]
    crown["bq_brightness"], crown["bq_random_per_leaf"], crown["copyright"] = 1.0, 0.7, "someone"
    plant_models.use_selected(s, t.GlobalId, [trunk, crown], render=False)
    whole = plant_models.model_mesh(t)
    assert dict(whole[plant_models.OBJECT_PROPS]) == {"bq_brightness": 1.0, "bq_random_per_leaf": 0.7}
    scene.ridge_plant_level = "SIMPLE"
    scene.ridge_plant_level = "COMPLEX"
    for o in _objs(s, els):
        assert o["bq_brightness"] == 1.0 and o["bq_random_per_leaf"] == 0.7 and "copyright" not in o
    probe = bpy.data.objects.new("probe", whole)
    assert plant_models.wear(probe, "Hornbeam") and not plant_models.wear(probe, "Hornbeam")  # (once is enough)
    assert not plant_models.wear(probe, "No such plant")


def test_the_plants_main_eye_hides_and_shows_them_all_at_once(opened, monkeypatch):  # noqa: F811
    """Fen 261204: on Site B "when all the plants are visible and I click the main eye to turn
    them all off, it took quite a while, like 20-30 seconds". Each species looked through every
    plant object and wrote to the IFC alone; showing them again walked every collection and
    switched it on again once a plant. Now: one write, the plant objects looked up once, the
    collections walked once a species and only switched when they are off."""
    from ridge_blender import lists

    s = opened
    for name in ("Alder", "Birch", "Cherry"):
        _kind(s, name, n=3)
    s.build_view()
    lists.sync()
    objs = s.plant_objects()
    assert len(objs) >= 9 and not any(o.hide_get() for o in objs)
    writes, looks = [], []
    real_set, real_objs = s.project.set_pset, s.plant_objects
    monkeypatch.setattr(
        s.project, "set_pset", lambda el, name, props, **k: (writes.append(name), real_set(el, name, props, **k))[1]
    )
    monkeypatch.setattr(s, "plant_objects", lambda: (looks.append(1), real_objs())[1])
    flips = []
    real_flip = lists._show_collections_of
    monkeypatch.setattr(lists, "_show_collections_of", lambda o: (flips.append(len(o)), real_flip(o))[1])
    bpy.ops.ridge.list_show_all(key="plants")
    assert all(o.hide_get() for o in objs)
    assert writes.count(s.HIDDEN_PSET) == 1 and len(looks) == 1  # one write, one look
    hidden = s.view_hidden()
    assert sum(1 for k in hidden if k.startswith("plants:")) >= 3
    writes.clear(), looks.clear()
    bpy.ops.ridge.list_show_all(key="plants")
    assert not any(o.hide_get() for o in objs)
    assert writes.count(s.HIDDEN_PSET) == 1 and len(looks) == 1
    assert sum(flips) == len(objs) and len(flips) < len(objs) and max(flips) == 3  # a species at a time, not a plant
    assert not any(k.startswith("plants:") for k in s.view_hidden())
    assert s.set_items_hidden("plants", [], True) == 0


def test_a_plant_types_default_draws_again_only_what_it_changes(opened, monkeypatch):  # noqa: F811
    """Fen 261204: "setting the defaults under the plant advanced, especially the color and date
    pickers is very very slow". Every change drew the whole view again (5 s on Site B; a color
    picker sends one for every step of a drag). A date, an age or a color changes no model."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plantlife

    s = opened
    _t, els = _kind(s, "Sorrel")
    s.build_view()
    built = []
    real = s.build_view
    monkeypatch.setattr(s, "build_view", lambda *a, **k: (built.append(1), real(*a, **k))[1])
    for field, value in (
        ("FallColour", "#aa5500"),
        ("BloomStart", "0501"),
        ("BloomEnd", "0520"),
        ("MatureAge", 30.0),
    ):
        lists.set_option("plant_defaults", "Tree", field, value)
    assert built == [] and plantlife.type_defaults(s.project, "Tree")["FallColour"] == "#aa5500"
    scene = bpy.context.scene
    scene.ridge_timeline_on = True
    scene.ridge_timeline = 0.5
    before = [tuple(o.scale) for o in _objs(s, els)]
    lists.set_option("plant_defaults", "Tree", "MatureAge", 5.0)  # (full grown sooner: seen at once, no rebuild)
    assert built == [] and [tuple(o.scale) for o in _objs(s, els)] != before
    scene.ridge_timeline_on = False
    lists.set_option(
        "plant_defaults", "Tree", "MatureHeight", plantlife.type_defaults(s.project, "Tree")["MatureHeight"] * 1.5
    )
    assert built == [1]  # a mature size is the species' model: drawn again


def test_the_terrain_coloured_by_its_elevation(opened):  # noqa: F811
    """Fen 261204: "a toggle to visualize the terrain by elevation ... Colors would be continuous,
    blending cleanly"; the site's own lowest to highest; its colors changed under an Advanced caret."""
    from ridge_blender import display, lists
    from ridge_blender.ridge_core import elevation

    s = opened
    scene = bpy.context.scene
    terrain = [
        o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH"
    ]
    assert terrain and all(display.ELEVATION_MAT not in [m.name for m in o.data.materials] for o in terrain)
    scene.ridge_elevation = True
    assert s.elevation.elevation_on
    mat = bpy.data.materials[display.ELEVATION_MAT]
    assert all([m.name for m in o.data.materials] == [mat.name] for o in terrain)
    low, high = display.terrain_z_range()
    rng = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeMapRange")
    assert rng.inputs["From Min"].default_value == pytest.approx(low) and rng.inputs[
        "From Max"
    ].default_value == pytest.approx(high)
    ramp = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeValToRGB").color_ramp
    assert ramp.interpolation == "LINEAR" and [round(e.position, 2) for e in ramp.elements] == [
        0.0,
        0.25,
        0.5,
        0.75,
        1.0,
    ]
    assert tuple(ramp.elements[0].color)[:3] == pytest.approx(elevation.rgb(elevation.DEFAULT[0]), abs=1e-4)
    lists.set_option("elevation_colours", "elevation", "4", "#ff0000")  # the highest ground red
    ramp = next(
        n for n in bpy.data.materials[display.ELEVATION_MAT].node_tree.nodes if n.bl_idname == "ShaderNodeValToRGB"
    ).color_ramp
    assert (
        tuple(ramp.elements[4].color)[:3] == pytest.approx((1.0, 0.0, 0.0))
        and s.elevation.elevation_stops()[4] == "#ff0000"
    )
    bpy.ops.ridge.elevation_reset()
    assert s.elevation.elevation_stops() == list(elevation.DEFAULT)
    scene.ridge_elevation = False
    assert all(display.ELEVATION_MAT not in [m.name for m in o.data.materials] for o in terrain)
