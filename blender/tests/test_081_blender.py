"""0.81.0 in Blender (Fen 261217): sections and plans cut point clouds (points and Mesh); everything shown is cut."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _cloud(s):
    """A point cloud as Ridge draws one: 20,000 points over the site, a foot over the ground."""
    from ridge_blender import display, view

    rng = np.random.default_rng(1)
    xy = rng.uniform(-150.0, 150.0, (20_000, 2))
    z = np.asarray(s.grade().sample(xy), float)
    z = np.where(np.isfinite(z), z, 0.0) + 1.0
    xyz = np.column_stack([xy, z + s.project.origin[2]]) * s.scale
    obj = display._point_cloud_object("Scan (2026-12-17)", xyz, None)
    obj["ridge_kind"] = "pointcloud"
    (view.collection("group:surveys") or bpy.context.scene.collection).objects.link(obj)
    return obj


def _outside(s, guid=None) -> dict:
    """{name: how many of its points lie outside the cut} of every visible mesh or point cloud of Ridge's."""
    from ridge_blender import section_solid

    blks = section_solid.blocks(s, guid if guid is not None else s.sections.section_cutting)
    out = {}
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.data.objects:
        kind = str(o.get("ridge_kind") or "")
        if not kind or o.hide_viewport or not o.visible_get() or o.type not in ("MESH", "POINTCLOUD"):
            continue
        if kind in (
            "section",
            "section_camera",
            "section_view_bar",
            "view_eye",
            "plan_outline",
            "work_area_fill",
            "work_area_edge",
        ):  # (drawn beside the cut on purpose: its line, camera, scale bar)
            continue
        ev = o.evaluated_get(dg)
        if o.type == "POINTCLOUD":
            n = len(ev.data.points)
            co = np.empty(n * 3, np.float32)
            ev.data.attributes["position"].data.foreach_get("vector", co)
        else:
            me = ev.to_mesh()
            n = len(me.vertices)
            co = np.empty(n * 3, np.float32)
            me.vertices.foreach_get("co", co)
            ev.to_mesh_clear()
        if not n:
            continue
        m = np.array(o.matrix_world)
        w = co.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]
        keep = np.zeros(n, bool)
        for blk in blks:
            ins = np.ones(n, bool)
            for _s, pl in blk:
                ins &= w @ np.asarray(pl[:3], float) + float(pl[3]) >= -0.05 * s.scale
            keep |= ins
        if (~keep).sum():
            out[f"{o.name} [{kind}]"] = int((~keep).sum())
    return out


def test_a_section_cuts_point_clouds_and_everything_else(opened):  # noqa: F811
    """Fen 261217: "section cuts arent cutting point clouds in either mesh or point mode, it should. Might be worth
    checking section cuts against all features to make sure they are cutting everything"."""
    from ridge_blender import lists, section_solid

    s = opened
    # (Fen 261217: "Would it be possible to slice plants?"): a tree standing on the section's line
    from ridge_blender.ridge_core import plants

    oak = plants.add_species(s.project, "Cut Oak", botanical_name="Quercus alba")
    plants.set_plant_type(s.project, oak, "Tree")
    c = bpy.context.scene.cursor.location
    z = float(s.grade().sample(np.array([[c.x / s.scale, c.y / s.scale]]))[0])
    lists.place_plant_at(oak.GlobalId, (c.x, c.y, (z + s.project.origin[2]) * s.scale))
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    cloud = _cloud(s)
    assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
    guid = lists.current("sections")
    lists.set_option("sections", guid, "cut", True)
    tree = [o for o in bpy.data.objects if o.get("ridge_species") == "Cut Oak"]
    assert tree and tree[0].modifiers.get("Ridge plant cut") is not None
    # (Fen 261217: "the actual cutting plane and line shows in black cutting the tree optionally? Defaulted to off";
    # 0.82.0, Fen 261217: "Sections and plans cut trees but they dont draw the grease pencil section cut edge": on)
    assert bpy.context.scene.ridge_section_cut_plants
    [line] = [o for o in bpy.data.objects if o.get("ridge_kind") == "section_plant_cut"]
    assert len(line.data.edges) > 3 and line.get("ridge_segments", 0) > 3
    me = line.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3) @ np.array(line.matrix_world)[:3, :3].T + np.array(line.matrix_world)[:3, 3]
    within = np.zeros(len(co), bool)
    for o in [o for o in bpy.data.objects if o.modifiers.get("Ridge plant cut") is not None]:
        m = np.array(o.matrix_world)
        v = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", v)  # (its whole model: the object's box is the trimmed one)
        w = v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        within |= ((co >= w.min(0) - 0.01) & (co <= w.max(0) + 0.01)).all(axis=1)
    assert within.all()  # (each line within a plant the cut passes through)
    from ridge_blender import section_view

    key = line["ridge_key"]
    assert section_view.trim_plants(s) >= 1 and line["ridge_key"] == key  # (again: the same line, kept)
    bpy.context.scene.ridge_section_cut_plants = False
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "section_plant_cut"]
    copies = [o for o in bpy.data.objects if o.get("ridge_section_kind") == "pointcloud"]
    assert cloud.hide_viewport and copies and 0 < len(copies[0].data.points) < 20_000
    assert not _outside(s, guid), _outside(s, guid)
    # the draft cut too
    s.sections.section_exact = False
    section_solid.LAST["key"] = None
    from ridge_blender import stage

    stage.update(s, force=True)
    assert cloud.hide_viewport and [o for o in bpy.data.objects if o.get("ridge_section_kind") == "pointcloud"]
    lists.set_option("sections", guid, "cut", False)
    assert not cloud.hide_viewport and not [o for o in bpy.data.objects
                                            if o.get("ridge_section_kind") == "pointcloud"]  # fmt: skip
    assert tree[0].modifiers.get("Ridge plant cut") is None


def test_a_plan_cuts_point_clouds(opened):  # noqa: F811
    """Fen 261217: "Plans should also cut point clouds too, they are not"."""
    s = opened
    cloud = _cloud(s)
    assert bpy.ops.ridge.kept_add(key="plans", how="plan_draw") == {"FINISHED"}
    copies = [o for o in bpy.data.objects if o.get("ridge_section_kind") == "pointcloud"]
    assert cloud.hide_viewport and copies and len(copies[0].data.points) < 20_000


def test_color_by_elevation_spans_the_site_not_the_surroundings(opened):  # noqa: F811
    """Fen 261217: "color by elevation doesnt seem to be working". On Site A the surroundings ran from 300 to
    405 m and the site from 315 to 333: the scale took in the surroundings and the site was all one color."""
    from ridge_blender import display

    s = opened
    site = display.terrain_z_range()
    assert site is not None
    me = bpy.data.meshes.new("far hills")
    me.from_pydata([(0, 0, site[0] - 500.0), (1, 0, site[1] + 500.0), (0, 1, site[1] + 500.0)], [], [(0, 1, 2)])
    hills = bpy.data.objects.new("Terrain (background)", me)
    hills["ridge_kind"], hills["ridge_zone"] = "terrain:finished", "background"
    bpy.context.scene.collection.objects.link(hills)
    assert display.terrain_z_range() == site  # (the surroundings take the colors at the ends)
    assert display.terrain_z_range(surroundings=True)[0] < site[0] - 400.0
    bpy.context.scene.ridge_elevation = True
    mat = display.elevation_material()
    rng = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeMapRange")
    assert abs(rng.inputs["From Min"].default_value - site[0]) < 1e-3
    bpy.context.scene.ridge_elevation = False
    bpy.data.objects.remove(hills)


def test_show_boundaries_outlines_the_project_area_and_property(opened):  # noqa: F811
    """Fen 261217: "an overlay that shows the bounds of the project area and property that are being used ... a toggle
    at the top of the terrain precision carrot menu "show boundaries"? Defaulted to off"."""
    from ridge_blender import zone_view

    s = opened
    scene = bpy.context.scene
    assert not scene.ridge_show_boundaries and not zone_view._objects()  # (off to start)
    scene.ridge_show_boundaries = True
    drawn = zone_view._objects()
    assert drawn and {o["ridge_role"] for o in drawn} <= {"project", "property"} and "project" in {
        o["ridge_role"] for o in drawn}  # fmt: skip
    names = sorted(o.name for o in drawn)
    s.build_view()  # (drawn again only when what it shows changed)
    assert sorted(o.name for o in zone_view._objects()) == names
    assert not s.pending_edits()
    scene.ridge_show_boundaries = False
    assert not zone_view._objects()


def test_a_plant_is_where_its_model_stands_and_clicks_place_plants_on_the_ground(opened):  # noqa: F811
    """Fen 261217: "when I add a new plant in Blender, it drops it on the origin. And if I move it, its "location" as
    the leave out plants is concerned doesnt move ... if I apply location, the origin goes back to the 0,0,0 and the
    plant ends up in the sky ... ideally in blender to add a plant I would just click ... on the terrain"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants, pointclouds, states

    s = opened
    sc = s.scale
    species = plants.add_species(s.project, "Red Oak", botanical_name="Quercus rubra")
    plants.set_plant_type(s.project, species, "Tree")
    # placed where clicked: on the ground there, written at Refresh
    z = float(s.grade().sample(np.array([[12.0, -8.0]]))[0])
    obj = lists.place_plant_at(species.GlobalId, ((12.0) * sc, (-8.0) * sc, (z + s.project.origin[2]) * sc))
    assert s.pending_edits()
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    [el] = [e for e in plants.plants(s.project) if plants.ifcopenshell.util.element.get_type(e) == species]
    x, y, _z = states.position(s.project, el, s.sid)
    assert abs(x - 12.0) < 0.01 and abs(y + 8.0) < 0.01
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    # its location "applied": the model's geometry carried off its origin, the origin back at 0, 0, 0
    obj.data = obj.data.copy()  # (its own model: Blender won't apply to one shared)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    with bpy.context.temp_override(active_object=obj, selected_editable_objects=[obj], selected_objects=[obj]):
        assert bpy.ops.object.transform_apply(location=True, rotation=False, scale=False) == {"FINISHED"}
    assert obj.location.xy.length < 1e-6  # (its height: Ridge keeps a plant on the ground)
    assert not s.pending_edits()  # (it stands where it stood: nothing moved)
    s.build_view()  # (drawn again: its own model, at its place)
    x, y, _z = states.position(s.project, el, s.sid)
    assert abs(x - 12.0) < 0.05 and abs(y + 8.0) < 0.05  # (where its model stands, not the origin)
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == el.GlobalId)
    assert abs(obj.location.x / sc - 12.0) < 0.05 and not s.pending_edits()  # (its own model again, not in the sky)
    # moved: Leave out plants follows it
    obj.location.x += 20.0 * sc
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    shapes = pointclouds.left_out_shapes(s.project, s.sid, {"CullPlants": True, "PlantDistance": 1.0})
    import shapely

    assert shapely.union_all(shapes).contains(shapely.Point(32.0, -8.0))
    assert "plant_click" in dir(bpy.ops.ridge)


def test_switching_phase_refreshes_first(opened):  # noqa: F811
    """Fen 261217: "Refresh happens automatically when you switch phase (right now in blender it doesnt let you switch
    phase without refresh)"."""
    from ridge_blender.ridge_core import plants

    s = opened
    species = plants.add_species(s.project, "Phase Oak", botanical_name="Quercus")
    plants.set_plant_type(s.project, species, "Tree")
    from ridge_blender import lists

    z = float(s.grade().sample(np.array([[5.0, 5.0]]))[0])
    lists.place_plant_at(species.GlobalId, (5.0 * s.scale, 5.0 * s.scale, (z + s.project.origin[2]) * s.scale))
    assert s.pending_edits()
    sc = bpy.context.scene
    from ridge_blender.ridge_core import phases

    others = [ph["id"] for ph in phases.phases(s.project) if ph["id"] != s.phase_id()]
    assert others
    sc.ridge_phase = others[0]
    assert not s.pending_edits() and s.phase_id() == others[0]
    assert [e for e in plants.plants(s.project) if plants.ifcopenshell.util.element.get_type(e) == species]


def test_plant_visualization_and_the_model_library_are_in_lib_plants(opened):  # noqa: F811
    """Fen 261217: "Plant visualization should be under the plants in Lib ... Plant model library should be set under
    Lib > Plants under an advanced tab ... and the defaults under advanced"."""
    import inspect

    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import panel, plants

    rows = ("office_library", "plant_species", "plant_library", "plants_lib_advanced")  # (0.83.0: office first)
    assert panel.section("plant_species").rows == rows
    assert "plant_library" not in panel.section("planting").rows
    src = inspect.getsource(ui.RIDGE_PT_plant_species.draw)
    assert "_plant_library" in src and "_plants_lib_advanced" in src
    assert "_plant_library" not in inspect.getsource(ui.RIDGE_PT_planting.draw)
    assert "plant_defaults" not in inspect.getsource(ui._plants_advanced)
    assert "plant_defaults" in inspect.getsource(ui._plants_lib_advanced)
    s = opened
    t = plants.add_species(s.project, "Lib Oak", botanical_name="Quercus")
    s.plants.reveal_species(t.GlobalId)  # (0.83.0: Lib's list is Type ▸ Species: its type opened)
    lists.sync_list("plant_species")
    assert lists.select("plant_species", t.GlobalId)
    assert lists.current("plant_library") == t.GlobalId  # (Plant Visualization shows Lib's pick)


def test_fill_cut_trunks_is_a_switch_off_to_start(opened):  # noqa: F811
    """0.105.18 (Fen 261222: "ideally tree trunks would be filled ... ideally would be there optionally"): Sections ›
    Fill cut trunks: off to start (nothing drawn); on, one mesh of the faces in the cut's plane, made once and kept;
    off again, gone."""
    from ridge_blender import lists, section_view

    s = opened
    sc = bpy.context.scene
    assert not sc.ridge_section_fill_plants
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.PLANT_FILL]
    mine = ""
    if not s.sections.section_cutting:
        assert bpy.ops.ridge.add_section(how="CURSOR", length=200.0) == {"FINISHED"}
        mine = lists.current("sections")
        lists.set_option("sections", mine, "cut", True)
    sc.ridge_section_fill_plants = True
    n = section_view.trim_plants(s)
    got = [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.PLANT_FILL]
    if n and got:  # (a plant with a closed trunk in the cut: its face, kept as it is when nothing moved)
        key = got[0]["ridge_key"]
        assert got[0].hide_select and len(got[0].data.polygons) == got[0]["ridge_triangles"] > 0
        section_view.trim_plants(s)
        again = [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.PLANT_FILL]
        assert len(again) == 1 and again[0]["ridge_key"] == key
    sc.ridge_section_fill_plants = False
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_view.PLANT_FILL]
    if mine:  # (left as it was found: no section of this test's cutting the next one's view)
        lists.set_option("sections", mine, "cut", False)
        s.kept_remove("sections", mine)
        s.build_view()
