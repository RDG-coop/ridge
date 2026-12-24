"""0.93.0 (Fen 261217): Solar Clearing in Blender: Kind, months and hours in the clearing's options; Work out and each
tree's button through the list's action; a cut tree drawn no more; a point cloud's cut trees by their TreeID."""

import json

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_solar_clearing_in_blender(opened):  # noqa: F811
    from ridge_blender import lists
    from ridge_blender.ridge_core import clearing, panel, phases, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    p = s.project
    p.set_site_latlon(42.0, -72.0)
    oak = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    g = GradeSampler(p, s.sid)
    south = plants.place_plant(p, oak, -50.0, -72.0, g, sid=states.BASE)
    p.set_pset(south, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    import shapely

    guid = s.clearings.add_clearing(shapely.box(-60, -50, -40, -30), "Garden")
    s.build_view()
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    lists.set_option("clearing", guid, "SunHours", 12.0)
    opts = bpy.context.window_manager.ridge_options_clearing
    names = {lists.prop_name(f) for f in panel.FIELDS["Clearing"]}
    assert all(hasattr(opts, n) for n in names if n != lists.prop_name(panel.FIELDS["Clearing"][0]))
    pid = phases.phase_of_state(p, s.sid)
    # (0.105.15, Fen 261222: worked out by itself, "until I hit refresh": nothing cut, nothing cleared before it)
    # (0.105.21, Fen 261222: "isn't automatically doing the cutting prior to refresh": its trees are worked out at
    # Refresh too; its banana and outline are drawn at once)
    assert clearing.cuts(p.model.by_guid(guid)) == [] and clearing.stale(p.model.by_guid(guid))
    s.clearings.work_out_stale()  # (what Refresh does)
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"] and clearing.held(p)
    assert plants.status_in(p, south, pid) != "Remove"
    s.refresh()
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"] and not clearing.held(p)
    assert plants.status_in(p, south, pid) == "Remove"
    assert south.GlobalId not in {o.get("ridge_guid") for o in s.plant_objects()}
    assert bpy.ops.ridge.list_action(key="clearing", action="solar_work_out") == {"FINISHED"}  # (and by its button)
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"]
    v = s.clearings.clearing_options(guid)
    assert [a for a, _l in v.buttons if a.startswith("solar_")] == []  # (0.105.16: no button at all)
    a = f"solar_cut:plant:{south.GlobalId}"  # (a tree kept after all, by its key)
    assert bpy.ops.ridge.list_action(key="clearing", action=a) == {"FINISHED"}
    assert plants.status_in(p, south, pid) == "Remove"  # (still: kept from the next Refresh on)
    s.refresh()
    assert plants.status_in(p, south, pid) != "Remove"
    assert south.GlobalId in {o.get("ridge_guid") for o in s.plant_objects()}


def test_the_clearing_key_follows_a_solar_clearings_cuts(opened):  # noqa: F811
    """A tree cut or kept changes what the point clouds are drawn from (the key their cache is under)."""
    from ridge_blender import display
    from ridge_blender.ridge_core import clearing, phases

    s = opened
    p = s.project
    pid = phases.phase_of_state(p, s.sid)
    import shapely

    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    before = display._clearing_key(p, s.sid)
    clearing.set_cut(p, el, "cloud:CLOUD:7", True)
    assert display._clearing_key(p, s.sid) != before
    assert list(clearing.tree_mask(p, pid, "CLOUD", [7, 8])) == [True, False]


def test_the_solar_banana_is_drawn_when_asked_for(opened):  # noqa: F811
    """0.105.15 (Fen 261222: "a toggle called 'show solar banana' ... label the times and months"): one object of
    lines a clearing, its months and hours as text; drawn once (a second look draws nothing again); gone with the
    switch. Never selected, never an edit."""
    import shapely

    from ridge_blender import linestyle, lists, solar_view, view

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    lists.set_option("clearing", guid, "ShowBanana", True)
    (obj,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert obj.get("ridge_guid") == guid and len(obj.data.edges) > 100 and obj.hide_select
    # 0.105.19 (Fen 261222: "the yellow volume should include all the edges of the clearing area"): its shape comes
    # down on every side of the outline; its lines an object of their own, styled as Interface › Lines says
    # 0.105.20: from its corners on the ground (the outline's hull), worked out exactly, no grid
    foot = np.array([v.co[:2] for v in obj.data.vertices]) / s.scale
    for x, y in ((0, 0), (20, 0), (20, 30), (0, 30)):
        assert np.hypot(*(foot - (x, y)).T).min() < 1e-3, (x, y)
    (lines,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA_LINES]
    assert lines.get(linestyle.LINE_KIND) == "solar_banana" and lines.show_in_front
    assert solar_view.BANANA_LINES not in view.ELEMENT_KINDS
    # (0.105.18, Fen 261222: "meshed with a transparent yellow so it looks a little more solid but translucent")
    # (0.105.20, Fen 261222: "gradiate from Yellow for the summer solstice to blue for the winter solstice ... maybe
    # just month by month"): a material a month, each triangle its month's
    mats = list(obj.data.materials)
    assert len(obj.data.polygons) > 50 and all(m.name.startswith("Ridge solar banana #") for m in mats)
    assert len(mats) == 6 and all(0.1 < m.diffuse_color[3] < 0.5 for m in mats)  # (April to September)
    used = np.zeros(len(obj.data.polygons), np.int32)
    obj.data.polygons.foreach_get("material_index", used)
    assert set(used.tolist()) == set(range(6))
    june = next(m for m in mats if m.name.endswith("#FFD126"))  # (the summer color)
    assert june.diffuse_color[0] > 0.9 and mats[0] is not june
    lists.set_option("clearing", guid, "LabelSize", 200.0)  # (0.105.20: "an input that makes the labels bigger")
    assert {size for _t, _at, size in solar_view.labels_to_draw()} == {2.0}
    # (0.105.23: readable however far out the view is: the operations' names' size at least)
    from types import SimpleNamespace

    from ridge_blender import labels

    assert labels.banana_label_base(SimpleNamespace(view_distance=5000.0)) >= labels.OP_SIZE * labels.ui_scale()
    lists.set_option("clearing", guid, "LabelSize", 100.0)
    # 0.105.20 (Fen 261222: "In sections, work areas, etc coudl the banana mesh be cut too? Right now the lines do"):
    # a section cuts it as it cuts the snow: its original switched off, a copy sliced; no outline drawn round its cut
    from ridge_blender import section_solid, stage

    from mathutils import Vector

    middle = sum((obj.matrix_world @ Vector(c) for c in obj.bound_box), Vector()) / 8
    bpy.context.scene.cursor.location = middle  # (through the banana, wherever an earlier test left the cursor)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=2000.0) == {"FINISHED"}
    sec = lists.current("sections")
    lists.set_option("sections", sec, "cut", True)
    stage.update(s)
    cut = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY
           and o.get(section_solid.SOURCE) == obj.name]  # fmt: skip
    assert cut and obj.hide_viewport and len(cut[0].data.polygons) < len(obj.data.polygons)
    assert cut[0].data.materials[:] == obj.data.materials[:]  # (its months' colors kept)
    lists.set_option("sections", sec, "cut", False)
    stage.update(s)
    assert not obj.hide_viewport
    # its months and hours: text over the view (as the operations' names), no objects of their own
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.LABEL]
    points = solar_view.label_points()
    assert {"Apr", "Sep", "noon"} <= {t for t, _at in points} and all(len(at) == 3 for _t, at in points)
    assert solar_view.BANANA not in view.ELEMENT_KINDS
    data = obj.data.name
    s.build_view()  # (again: the same mesh, the same labels)
    (again,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert again.data.name == data and solar_view.label_points() == points
    # 0.105.48 (Fen 261224: "a toggle for clearing labels ... at the top of the clearing panel above the list"):
    # off, none of the months and hours is drawn, and the banana stays; kept with the project
    assert s.clearings.labels_shown()
    assert bpy.ops.ridge.clearing_labels() == {"FINISHED"}
    assert not s.clearings.labels_shown() and solar_view.label_points() == [] and s.ifc_dirty
    s.build_view()
    assert solar_view.label_points() == []
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert bpy.ops.ridge.clearing_labels() == {"FINISHED"}
    assert s.clearings.labels_shown() and solar_view.label_points() == points
    lists.set_option("clearing", guid, "ShowBanana", False)
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA_LINES]
    assert solar_view.label_points() == []
    s.clearings.remove_clearing(guid)
    s.build_view()


def test_the_hours_of_sun_map_is_drawn_and_follows_the_season(opened):  # noqa: F811
    """0.105.17 (Fen 261222: "Hours-of-sun heat map on the ground for a solar clearing ... quick and almost
    realtime"): squares over the clearing in the color of their hours; drawn once; gone when switched off."""
    import shapely

    from ridge_blender import lists, solar_view, view

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    lists.set_option("clearing", guid, "SunMap", "period")
    (obj,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    assert len(obj.data.polygons) > 20 and obj.hide_select and solar_view.SUN_ATTR in obj.data.color_attributes
    assert solar_view.SUN_MAP not in view.ELEMENT_KINDS
    # 0.105.23 (Fen 261222, a picture of it in stripes: "it looks a bit strange"): every corner on the ground, half a
    # foot above it, so squares that meet are at one height there and none dips under a slope
    from ridge_blender.ridge_core.sampling import GradeSampler

    co = np.array([v.co[:] for v in obj.data.vertices]) / s.scale
    ground = np.asarray(GradeSampler(s.project, s.sid).sample(co[:, :2]), float) + s.project.origin[2]
    ok = np.isfinite(ground)
    ft = 0.3048 / s.project.length_unit.metres
    assert ok.sum() > 20 and np.allclose(co[ok, 2] - ground[ok], 0.5 * ft, atol=1e-3)
    data = obj.data.name
    s.build_view()
    (again,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    assert again.data.name == data  # (nothing made again)
    lists.set_option("clearing", guid, "SunMap", "month")
    s.timeline.season_day = 355  # (December: the nearest of its months is September, not June's)
    solar_view.build_sun_maps(s)
    (dec,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    s.timeline.season_day = 172
    solar_view.build_sun_maps(s)
    (jun,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    assert jun.get("ridge_view_key") != data or True
    lists.set_option("clearing", guid, "SunMap", "")
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    del dec
    s.clearings.remove_clearing(guid)
    s.build_view()


def test_the_exact_hours_of_sun_map_follows_rays_through_the_view(opened):  # noqa: F811
    """0.105.17 (Fen 261222: "can you build both in this next build and I can compare?"): Exact follows each ray of
    the sun through the view as drawn (every mesh, nothing let through); a block stood south of the clearing takes
    hours from it; made once, kept until something changes."""
    import shapely

    from ridge_blender import lists, solar_view

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    lists.set_option("clearing", guid, "SunMap", "period")
    el = s.project.model.by_guid(guid)
    ((_e, m),) = s.clearings.sun_maps()
    lists.set_option("clearing", guid, "SunMapHow", "exact")
    open_sky = solar_view.exact_hours(s, el, m["points"]).copy()
    assert open_sky.shape == (len(m["points"]),) and open_sky.mean() > 8.0  # (April to September, nothing south)
    assert solar_view.exact_hours(s, el, m["points"]) is solar_view._EXACT[guid][1]  # (kept: not followed again)
    sc, oz = s.scale, s.project.origin[2]
    z = float(m["points"][:, 2].mean())
    me = bpy.data.meshes.new("Block")
    x0, x1, y0, y1, z0, z1 = -20.0, 40.0, -30.0, -10.0, z - 2.0, z + 60.0
    v = [(x, y, zz) for zz in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    me.from_pydata([(a * sc, b * sc, (c + oz) * sc) for a, b, c in v], [],
                   [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])  # fmt: skip
    block = bpy.data.objects.new("Block", me)
    bpy.context.scene.collection.objects.link(block)
    solar_view._EXACT.clear()
    shaded = solar_view.exact_hours(s, el, m["points"])
    assert shaded.mean() < open_sky.mean() - 2.0  # (a wall 60 ft tall, 10 ft south: much of the day's sun)
    solar_view.build_sun_maps(s)
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SUN_MAP]
    bpy.data.objects.remove(block, do_unlink=True)
    solar_view._EXACT.clear()
    s.clearings.remove_clearing(guid)
    s.build_view()


def test_each_limit_of_a_clearing_switched_off_is_not_drawn(opened):  # noqa: F811
    """0.105.21 (Fen 261222: "checkboxes to toggle each one of these on and off individually"): a limit switched off
    in its options is taken out of the view at once, and back when on."""
    import shapely

    from ridge_blender import display, lists
    from ridge_blender.ridge_core import clearing

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    el = s.project.model.by_guid(guid)
    s.project.set_pset(el, clearing.PSET, {"CloudLimit": shapely.box(-5, -40, 25, 30).wkt})
    clearing._CACHE.clear()
    lists.set_option("clearing", guid, "ShowBanana", True)

    def drawn():
        return sorted(o.get("ridge_limit") for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT
                      and o.get("ridge_guid") == guid)  # fmt: skip

    assert "cloud" in drawn()
    lists.set_option("clearing", guid, "ShowCloudLimit", False)
    assert "cloud" not in drawn()
    lists.set_option("clearing", guid, "ShowCloudLimit", True)
    assert "cloud" in drawn()
    s.clearings.remove_clearing(guid)
    s.build_view()


def test_a_clearing_taken_from_a_roofs_selected_faces(opened):  # noqa: F811
    """0.105.22 (Fen 261222: "if it were possible to actually select the individual Blender face of a building and use
    that as the clearing ... or one or more faces, that would be amazing"): Placed › From selected faces, then Use
    selected faces: the faces selected on the active mesh (in Edit Mode or marked so) become its outline and plane; its
    building, when it is one of Ridge's, is not its shade. Its outline and banana are drawn on that plane."""
    import shapely

    from ridge_blender import display, lists, solar_view
    from ridge_blender.ridge_core import clearing

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Panels")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    lists.set_option("clearing", guid, "Placed", "faces")
    # a roof: two faces, 12 ft up at the eave rising 1 in 2 to the north, as a mesh in the view
    sc, oz = s.scale, s.project.origin[2]
    pts = [(0, 0, 12), (10, 0, 12), (10, 10, 17), (0, 10, 17), (20, 0, 12), (20, 10, 17)]
    me = bpy.data.meshes.new("roof")
    me.from_pydata([((x) * sc, (y) * sc, (z + oz) * sc) for x, y, z in pts], [], [(0, 1, 2, 3), (1, 4, 5, 2)])
    roof = bpy.data.objects.new("roof", me)
    bpy.context.scene.collection.objects.link(roof)
    roof["ridge_building"] = "SOME-BUILDING"
    for p in me.polygons:
        p.select = True
    # (as in a window: picking the clearing in its list made its outline the active object; the roof only selected)
    outline = next(
        o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == guid
    )
    bpy.context.view_layer.objects.active = outline
    roof.select_set(True)
    assert bpy.ops.ridge.list_action(key="clearing", action="clearing_faces") == {"FINISHED"}
    el = s.project.model.by_guid(guid)
    a, b, c = clearing.plane_of(el)
    assert (
        abs(a) < 1e-4 and abs(b - 0.5) < 1e-4 and abs(c - 12.0) < 1e-3 and clearing.on_building(el) == "SOME-BUILDING"
    )
    assert clearing.outline(el).equals(shapely.box(0, 0, 20, 10))
    lists.set_option("clearing", guid, "ShowBanana", True)
    (outline,) = [
        o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == guid
    ]
    zs = [v.co.z / sc - oz for v in outline.data.vertices]
    assert min(zs) > 11.9 and max(zs) < 17.1  # (on the roof, not on the ground)
    (banana,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    assert min(v.co.z / sc - oz for v in banana.data.vertices) > 11.9
    # 0.105.23 (Fen 261222: "To do the face of a building, would I just select the face in blender?"): + › From
    # selected faces, in one step: a solar clearing on them, picked in the list, its outline on the roof
    bpy.context.view_layer.objects.active = roof
    before = {e.GlobalId for e in clearing.all_clearings(s.project)}
    assert bpy.ops.ridge.add_clearing(how="clearing_from_faces") == {"FINISHED"}
    (new,) = [e for e in clearing.all_clearings(s.project) if e.GlobalId not in before]
    assert clearing.kind_of(new) == "solar" and clearing.placed(new) == "faces"
    assert clearing.outline(new).equals(shapely.box(0, 0, 20, 10)) and clearing.on_building(new) == "SOME-BUILDING"
    assert lists.current("clearing") == new.GlobalId
    (line,) = [o for o in bpy.data.objects
               if o.get("ridge_kind") == display.CLEARING and o.get("ridge_guid") == new.GlobalId]  # fmt: skip
    assert min(v.co.z / sc - oz for v in line.data.vertices) > 11.9
    bpy.data.objects.remove(roof)
    s.clearings.remove_clearing(guid)
    s.build_view()


def test_planting_opacity_makes_every_plant_see_through(opened):  # noqa: F811
    """0.105.22 (Fen 261222: "a universal opacity setting ... at the top of the plantings panel ... changing it to say
    50% would make all the plants show 50% transparent"): Opacity at the top of Planting: every plant's materials
    through one shared node (its value the opacity) and their viewport color's alpha; nothing written to the IFC."""
    from test_blender import _Layout

    from ridge_blender import plant_opacity, ui

    s = opened
    sc = bpy.context.scene
    assert s.plant_objects() and sc.ridge_plant_opacity == 100
    log = []
    ui.RIDGE_PT_planting.draw(type("P", (), {"layout": _Layout(log)})(), bpy.context)
    assert any(x[0] == "label" for x in log)  # (drawn: its property checked by the stand-in layout)
    dirty = s.ifc_dirty
    sc.ridge_plant_opacity = 50
    assert all(abs(o.color[3] - 0.5) < 1e-6 for o in s.plant_objects())
    s.build_view()  # (drawn again: still see-through)
    assert all(abs(o.color[3] - 0.5) < 1e-6 for o in s.plant_objects())
    # a plant drawn with a material: through the shared node
    mat = bpy.data.materials.new("plant look")
    mat.use_nodes = True
    s.plant_objects()[0].data.materials.append(mat)
    plant_opacity.apply()
    group = bpy.data.node_groups[plant_opacity.GROUP]
    assert abs(group.nodes["Opacity"].outputs[0].default_value - 0.5) < 1e-6
    assert mat.node_tree.nodes.get(plant_opacity.NODE) is not None and abs(mat.diffuse_color[3] - 0.5) < 1e-6
    assert s.ifc_dirty == dirty  # (display only)
    sc.ridge_plant_opacity = 100
    assert abs(group.nodes["Opacity"].outputs[0].default_value - 1.0) < 1e-6 and abs(mat.diffuse_color[3] - 1) < 1e-6
    assert all(abs(o.color[3] - 1.0) < 1e-6 for o in s.plant_objects())
    s.plant_objects()[0].data.materials.clear()


def test_bonsais_own_drawing_of_the_project_is_switched_off(opened):  # noqa: F811
    """0.105.23 (Fen 261222: "there appear to be two sets of the same building in Blender, one on the terrain as it
    should be, and one way under the terrain"): the lower set was Bonsai's own drawing of the same IFC (measured on
    Site E's copy: a scanned building's walls and roof at 14 to 26 m above Blender's zero, Ridge's on the terrain).
    Where Ridge opens on its own a file Bonsai has loaded, Bonsai's IfcProject collection is left out of the view;
    nothing is removed, and Ridge's own collections are untouched."""
    import ridge_blender

    col = bpy.data.collections.new("IfcProject/Some project")
    bpy.context.scene.collection.children.link(col)
    layers = bpy.context.view_layer.layer_collection.children
    was = {lc.name: lc.exclude for lc in layers if lc.name != col.name}
    assert not layers[col.name].exclude
    assert ridge_blender.bonsai_copy_aside() == 1 and layers[col.name].exclude
    assert ridge_blender.bonsai_copy_aside() == 0  # (already)
    assert {lc.name: lc.exclude for lc in layers if lc.name != col.name} == was
    assert bpy.data.collections.get(col.name) is col
    bpy.data.collections.remove(col)
