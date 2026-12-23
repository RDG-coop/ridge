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


def test_a_forests_mix_shows_when_the_forest_is_picked_in_either_list(opened):  # noqa: F811
    """0.105.21 (Fen 261222, Site E, a picture: "I get this error that says all species are already in the mix, but
    the mix list is empty"): picking a Forest did not fill its mix list (it was filled only when the mix changed),
    so a forest of one species at 100% showed an empty mix; and its Forests heading in Bio › Planting stood for no
    species. Now the mix follows the pick in Lib › Plants and in Bio › Planting, a heading with one species standing
    for it; a row of the mix gives its share."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants

    s = opened
    maple = plants.add_species(s.project, "Maple")
    plants.set_plant_type(s.project, maple, "Tree")
    woods = plants.add_species(s.project, "Woods")
    plants.set_plant_type(s.project, woods, plants.FOREST)
    plants.set_forest_pairs(s.project, woods, [[maple.GlobalId, 100.0]])
    s.plants.reveal_species(woods.GlobalId)
    lists.sync_list("plant_species")
    lists.sync_list("forest_mix")
    assert len(bpy.context.window_manager.ridge_list_forest_mix) == 0  # (nothing picked yet)
    assert lists.select("plant_species", woods.GlobalId)
    rows = bpy.context.window_manager.ridge_list_forest_mix
    assert [(r.ident, r.info) for r in rows] == [("0", "100%")]
    shares = {f.key: v for f, v in s.planting.forest_mix_options(woods.GlobalId, 0).fields}
    assert shares["share"] == 100.0 and shares["plant"] == maple.GlobalId
    # (0.105.23, Fen 261222: "there is no setting below ... to change their relative percentages": Blender had no
    # control for the share; it has one, filled with the row's share)
    # (0.105.23: a species' Name and Type are drawn just under the list, the rest inside Plant Visualization)
    from test_blender import _Layout

    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    assert lists.current("plant_library") == woods.GlobalId  # (the species picked in Lib › Plants)

    class Props(_Layout):  # (the stand-in layout, noting which properties are drawn)
        def _call(self, name, *a, **k):
            out = super()._call(name, *a, **k)
            if name == "prop":
                self.log.append(("prop", a[1]))
            return Props(self.log) if isinstance(out, _Layout) else out

    top, rest = [], []
    lists._draw_options(Props(top), bpy.context, "plant_library", keys=panel.SPECIES_TOP)
    lists._draw_options(Props(rest), bpy.context, "plant_library", skip=panel.SPECIES_TOP)
    view = lists.options("plant_library", woods.GlobalId)
    name = {f.key: lists.prop_name(f) for f, _v in view.fields}
    props = lambda log: [x[1] for x in log if x[0] == "prop"]  # noqa: E731
    assert props(top) == [name["Name"], name["RidgeType"]] and ui._picked_species() == woods
    assert not {name["Name"], name["RidgeType"]} & set(props(rest)) and len(props(rest)) >= 1
    lists.select("forest_mix", "0")
    opts = bpy.context.window_manager.ridge_options_forest_mix
    share = next(f for f, _v in s.planting.forest_mix_options(woods.GlobalId, 0).fields if f.key == "share")
    assert hasattr(opts, lists.prop_name(share)) and getattr(opts, lists.prop_name(share)) == 100.0
    lists.sync_list("plants")
    heading = next(it.ident for it in bpy.context.window_manager.ridge_list_plants if it.ident == "type:Forest")
    assert lists.select("plants", heading) and lists.current("plant_library") == woods.GlobalId
    assert [r.info for r in bpy.context.window_manager.ridge_list_forest_mix] == ["100%"]


def test_a_species_added_with_plus_and_a_forest_drawn_from_its_mix(opened):  # noqa: F811
    """0.105.21 (Fen 261222): Lib › Plants has a + that adds a species with no plants; a Forest has no model inputs of
    its own ("under the forest pulldown, there's no need for the model inputs"), its plants drawn as its mix's species;
    Ridge's own messages read as words, not "ValueError: ..."."""
    from test_blender import _Layout

    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import plants

    s = opened
    before = set(plants.species_types(s.project))
    lists.sync_list("plant_species")
    assert bpy.ops.ridge.add_species() == {"FINISHED"}
    added = [t for k, t in plants.species_types(s.project).items() if k not in before]
    assert (
        len(added) == 1 and added[0].Name.startswith("New ") and lists.current("plant_library") == added[0].GlobalId
    )
    log = []
    ui._plant_library(_Layout(log), bpy.context)
    assert ("operator", "ridge.use_selected_model", "ADD") in log  # (a species: its models)
    woods = plants.add_species(s.project, "Woods")
    plants.set_plant_type(s.project, woods, plants.FOREST)
    s.plants.reveal_species(woods.GlobalId)
    lists.sync_list("plant_species")
    lists.select("plant_species", woods.GlobalId)
    log = []
    ui._plant_library(_Layout(log), bpy.context)
    assert not any(
        x[0] == "operator" and x[1] in ("ridge.use_selected_model", "ridge.use_model_variant") for x in log
    )
    # every species already in: said as words
    for t in plants.species_types(s.project).values():
        if t != woods and not plants.is_forest(t):
            plants.set_forest_pairs(s.project, woods, [*plants.forest_pairs(s.project, woods), [t.GlobalId, 10.0]])
    reports = []
    from ridge_blender import ops

    class Op:
        bl_idname = "ridge.add_forest_mix"

        def report(self, kind, text):
            reports.append(text)

    ops._fail(Op(), ValueError("Every species of the project is in this mix already: add a species in Lib › Plants"))
    assert reports and not reports[0].startswith("ValueError")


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
    # 0.105.23 (Fen 261222: "there should just be a default that can be changed"): Trees come in as, the one in use
    # first; another species picked there is what the scan's trees come in as from then on
    from ridge_blender import props
    from ridge_blender.ridge_core import plants

    forest = fromscan.tree_species(s.project)
    oak = plants.add_species(s.project, "Scan oak")
    items = props._scan_trees_as_items(sc, None)
    assert items[0][0] == forest.GlobalId and sc.ridge_scan_trees_as == forest.GlobalId
    sc.ridge_scan_trees_as = oak.GlobalId
    assert fromscan.tree_species(s.project) == oak and sc.ridge_scan_trees_as == oak.GlobalId
    sc.ridge_scan_trees_as = forest.GlobalId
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
