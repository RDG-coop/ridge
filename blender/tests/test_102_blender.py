"""0.102.0 (Fen 261220) in Blender: a Forest's mix as a list (species, %), Even out; From Ridge Points: Bring in
again, Remove what was brought in, Let go of the file."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_forests_mix_is_a_list(opened):  # noqa: F811
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants

    s = opened
    maple = plants.add_species(s.project, "Red maple", "Acer rubrum")
    pine = plants.add_species(s.project, "White pine", "Pinus strobus")
    for t in (maple, pine):
        plants.set_plant_type(s.project, t, "Tree")
    woods = plants.add_species(s.project, "Woods")
    plants.set_plant_type(s.project, woods, plants.FOREST)
    s.plants.reveal_species(woods.GlobalId)
    lists.sync_list("plant_species")
    assert lists.select("plant_species", woods.GlobalId)
    assert lists.current("plant_library") == woods.GlobalId
    assert bpy.ops.ridge.add_forest_mix() == {"FINISHED"}
    assert bpy.ops.ridge.add_forest_mix() == {"FINISHED"}
    rows = bpy.context.window_manager.ridge_list_forest_mix
    assert len(rows) == 2
    lists.set_option("forest_mix", "0", "plant", maple.GlobalId)
    lists.set_option("forest_mix", "1", "plant", pine.GlobalId)
    lists.set_option("forest_mix", "0", "share", 300.0)
    pairs = plants.forest_pairs(s.project, woods)
    assert [g for g, _ in pairs] == [maple.GlobalId, pine.GlobalId]
    assert bpy.context.window_manager.ridge_list_forest_mix[0].info == "75%"
    assert bpy.ops.ridge.list_action(key="forest_mix", action="forest_even") == {"FINISHED"}
    assert len({round(float(sh), 3) for _, sh in plants.forest_pairs(s.project, woods)}) == 1
    lists.select("forest_mix", "1")
    assert bpy.ops.ridge.list_remove(key="forest_mix") == {"FINISHED"}
    assert len(plants.forest_pairs(s.project, woods)) == 1


def test_bring_in_again_remove_and_let_go(opened, tmp_path):  # noqa: F811
    from ridge_blender.ridge_core import fromscan
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    assert bpy.ops.ridge.scan_choose(filepath=str(gp)) == {"FINISHED"}
    sc = bpy.context.scene
    sc.ridge_scan_within = fromscan.WITHIN_ALL
    assert bpy.ops.ridge.scan_again() == {"FINISHED"}
    trees = len(fromscan.scanned(s.project, "tree"))
    assert trees > 0 and fromscan.scanned(s.project, "building")
    gone = {e.GlobalId for e in fromscan.scanned(s.project, "tree")}
    assert bpy.ops.ridge.scan_again() == {"FINISHED"}  # (updated, none added)
    assert len(fromscan.scanned(s.project, "tree")) == trees
    assert bpy.ops.ridge.scan_remove("EXEC_DEFAULT", keep_changed=False) == {"FINISHED"}
    assert not fromscan.scanned(s.project, "tree") and not fromscan.scanned(s.project, "building")
    assert not gone & {o.get("ridge_guid") for o in s.plant_objects()}
    assert bpy.ops.ridge.scan_forget() == {"FINISHED"}
    assert sc.ridge_scan_file == "" and s.scan.scan_run is None


def test_a_forests_tree_moved_to_a_species_of_its_own(opened, tmp_path):  # noqa: F811
    """Fen 261220: "individual trees can be pulled to Tree type": a plant's Species in its options."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import fromscan, plants
    from ridge_blender.ridge_core.fromscan_sample import sample

    s = opened
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    assert bpy.ops.ridge.scan_choose(filepath=str(gp)) == {"FINISHED"}
    bpy.context.scene.ridge_scan_within = fromscan.WITHIN_ALL
    assert bpy.ops.ridge.scan_bring(what="trees") == {"FINISHED"}
    oak = plants.add_species(s.project, "Red oak", "Quercus rubra")
    plants.set_plant_type(s.project, oak, "Tree")
    tree = fromscan.scanned(s.project, "tree")[0]
    lists.set_option("plants", tree.GlobalId, "Species", oak.GlobalId)
    assert plants.ifcopenshell.util.element.get_type(tree) == oak
    assert tree.GlobalId in {o.get("ridge_guid") for o in s.plant_objects()}


def test_every_list_keeps_the_standard(opened):  # noqa: F811
    """ARCHITECTURE §9.4 (0.102.0, Fen 261220: "I cant shift click in the blender structures list to delete ...
    Shift and CTRL click should work in all lists"; "Structures also doesnt have an eye at the top"): every list
    picks several; Shift+click a range, Ctrl/Cmd+click one more or one out; the bin takes them all; the eye at the
    top wherever the rows have eyes."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import panel, structures

    s = opened
    assert all(k in lists.MULTI for k in lists.LISTS if panel.picks_several(k))
    for _ in range(3):
        assert bpy.ops.ridge.new_building() == {"FINISHED"}
    lists.sync_list("buildings")
    a, b, c = [it.ident for it in bpy.context.window_manager.ridge_list_buildings][-3:]
    assert lists.select("buildings", a) and lists.picked("buildings") == [a]
    lists.clicked_with(True, False)  # (Shift held: as the window's watcher notes it)
    lists.select("buildings", c)
    assert lists.picked("buildings") == [a, b, c]
    lists.clicked_with(False, True)  # (Ctrl or Cmd on one picked: taken out)
    lists.select("buildings", b)
    assert lists.picked("buildings") == [a, c] and lists.current("buildings") == c
    lists.select("buildings", b)  # (a plain click: it alone)
    assert lists.picked("buildings") == [b]
    lists.clicked_with(False, True)
    lists.select("buildings", a)
    assert lists.picked("buildings") == [a, b]
    assert bpy.ops.ridge.list_remove(key="buildings") == {"FINISHED"}
    left = {e.GlobalId for e in structures.buildings(s.project)}
    assert a not in left and b not in left and c in left
    # the eye at the top: Structures' rows have eyes
    lists.sync_list("buildings")
    assert lists.has_top_eye(bpy.context.window_manager, "buildings")
    assert bpy.ops.ridge.list_show_all(key="buildings") == {"FINISHED"}
    assert structures.hidden(s.project.model.by_guid(c))
    assert bpy.ops.ridge.list_show_all(key="buildings") == {"FINISHED"}
    assert not structures.hidden(s.project.model.by_guid(c))


def test_snow_falls_from_above_and_shows_on_every_model_type(opened, tmp_path):  # noqa: F811
    """Fen 261220: "it should drop from above, and sit on any exposed branches"; "please build as noted with the snow
    transferring to all model types including simple textured, billboard": the leaves whitened where the sky sees
    them, in winter copies of their own materials (the summer ones untouched), no lumps; Simple textured and Billboard
    drawn from a picture of the snowy model, rendered once."""
    from test_plant_looks_blender import _tree

    from ridge_blender import plant_looks, plant_models
    from ridge_blender.ridge_core import plants, snow, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    s.project.path = tmp_path / "Site.ifc"
    t = plants.add_species(s.project, "Maple", botanical_name="Acer saccharum")
    plants.set_plant_type(s.project, t, "Tree")
    el = plants.place_plant(s.project, t, -50.0, -60.0, GradeSampler(s.project, s.sid), sid=states.BASE)
    s.build_view()
    trunk = _tree()
    leaf = next(m for m in bpy.data.materials if m.name == "Maple leaves")
    leaf.use_nodes = True
    plant_models.use_selected(s, t.GlobalId, [trunk, *trunk.children])
    me = plant_models.model_mesh(t)
    snowy = plant_models.lumped(me)
    white = np.zeros(len(snowy.polygons), np.float32)
    snowy.attributes[plant_models.SNOW_ATTR].data.foreach_get("value", white)
    z = np.array([p.center.z for p in snowy.polygons])
    crown = np.array([plant_models.role_of(snowy.materials[p.material_index]) == "leaves" for p in snowy.polygons])
    top, low = crown & (z > np.percentile(z[crown], 90)), crown & (z < np.percentile(z[crown], 10))
    assert white[top].mean() > 0.5 and white[low].mean() < 0.1  # (the top of the crown white, its underside not)
    winter = [m for m in snowy.materials if m is not None and m.name.endswith(plant_models.WINTER)]
    assert winter and any(n.bl_idname == "ShaderNodeAttribute" for n in winter[0].node_tree.nodes)
    assert not any(n.bl_idname == "ShaderNodeAttribute" for n in leaf.node_tree.nodes)  # (summer's untouched)
    # (0.105.14, Fen 261222: "too thin ... clumping": clumps again, on the boughs and the thick limbs open to the sky,
    # the leaves still whitened between them; each a closed pillow in the snow's own material)
    from ridge_blender.ridge_core import plantsnow

    added = len(snowy.vertices) - len(me.vertices)
    assert 0 < added <= len(me.vertices) + (plantsnow.CLUMP_MOST + plantsnow.WOOD_CLUMP_MOST) * 18
    snow_slot = len(snowy.materials) - 1
    lumps = [p for p in snowy.polygons if p.material_index == snow_slot]
    assert lumps and max(p.center.z for p in lumps) > np.percentile(z[crown], 50)  # (up in the crown, not below it)
    # Simple textured and Billboard: the snowy picture
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    snow.set_setting(s.project, "PlantsFrom", 1.0)
    s.timeline.set_season_date(1, 20)
    try:
        for level in ("SIMPLE", "BILLBOARD"):
            bpy.context.scene.ridge_plant_level = level
            plant_looks.apply_life(s)
            obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
            assert obj.data.materials[0].name.endswith("(snow)"), (level, obj.data.materials[0].name)
        img = bpy.data.images[plant_looks.image_name("Maple", "snow")]
        bare = bpy.data.images[plant_looks.image_name("Maple", "bare")]

        def light(im):
            px = np.asarray(im.pixels[:]).reshape(-1, 4)
            seen = px[:, 3] > 0.5
            return px[seen, :3].mean()

        assert light(img) > light(bare)  # (whiter than without snow)
        s.timeline.set_season_date(7, 20)
        plant_looks.apply_life(s)
        obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
        assert not obj.data.materials[0].name.endswith("(snow)")
    finally:
        snow.set_setting(s.project, "On", False)
        bpy.context.scene.ridge_plant_level = "SIMPLE"
