"""0.82.0 in Blender (Fen 261216-17): the cloud-as-mesh crash, Show boundaries as strokes, the extent of grading with
New Contours, no Apply and rebuild terrain, Run performance test."""

import bpy
from test_081_blender import _cloud
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_cloud_shown_as_a_mesh_samples_its_own_vertices(opened):  # noqa: F811
    """Fen 261216: Blender 5.3 crashed toggling Sections and the Work Area with a cloud shown as Mesh, in Sample
    Nearest's search of the cloud's points (points already freed). The colours are sampled from the points made a
    mesh's vertices in the same evaluation; a group made before is made again; the mesh still takes their colours."""
    import numpy as np

    from ridge_blender import display

    s = opened
    obj = _cloud(s)
    old = bpy.data.node_groups.new(f"{display.MESH_GN}: {obj.name}", "GeometryNodeTree")  # (as 0.81 made one)
    assert old.get("ridge_version") is None
    ng = display._cloud_mesh_group(obj.name)
    assert ng.get("ridge_version") == display.MESH_GN_VERSION
    near = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeSampleNearest")
    src = near.inputs["Geometry"].links[0].from_node
    assert src.bl_idname == "GeometryNodePointsToVertices"
    prm = {"PointSize": 0.0, "ShowAs": "mesh", "VoxelSize": 1.0, "Radius": 1.0, "Threshold": 0.1, "MeshMaterial": ""}
    display.cloud_view(s, obj, prm)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    gs = obj.evaluated_get(dg).evaluated_geometry()  # (kept: its mesh lives as long as it does)
    me = gs.mesh
    assert me is not None and len(me.vertices) > 10 and "Col" in me.attributes
    c = np.empty(len(me.vertices) * 4, np.float32)
    me.attributes["Col"].data.foreach_get("color", c)
    assert c.reshape(-1, 4)[:, :3].max() > 0.05  # (coloured from the points, not black)


def test_show_boundaries_are_strokes_of_their_colours(opened):  # noqa: F811
    """Fen 261217: "can you make these grease pencil, different colors and larger so I can see them better?"."""
    from ridge_blender import linestyle, zone_view

    scene = bpy.context.scene
    scene.ridge_show_boundaries = True
    objs = zone_view._objects()
    assert objs
    for o in objs:
        if linestyle.style() == linestyle.STYLED:
            assert o.modifiers.get(linestyle.MOD) is not None
        assert tuple(round(x, 2) for x in o.color[:3]) == tuple(
            round(x, 2) for x in zone_view.COLOURS[o["ridge_role"]][:3]
        )
    assert len({tuple(o.color) for o in objs}) == len(objs)  # (each its own colour)
    scene.ridge_show_boundaries = False
    assert not zone_view._objects()


def test_no_apply_button_refresh_rebuilds_and_the_extent_of_grading_toggle(opened):  # noqa: F811
    """Fen 261216: "can we do away with the Apply terrain precision button, and just have that as a refresh"; Fen
    261217: New Contours, "an option to show the extent of grading in that view, it can just be a toggle"."""
    from ridge_blender.session import SESSION

    assert not hasattr(bpy.ops.ridge, "zone_settings") or "zone_settings" not in dir(bpy.ops.ridge)
    wm = bpy.context.window_manager
    SESSION.precision.set_terrain_precision("exact", "property", "tolerance", 2.5)
    if SESSION.precision.terrain_rebuild_due():  # (a fixture built before 0.82 has nothing to compare with)
        assert SESSION.precision.rebuild_note("property")
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert SESSION.precision.terrain_rebuild_due() == []
    assert hasattr(wm, "ridge_perf_lidar")
    on = SESSION.rails.grading_limit_on
    assert bpy.ops.ridge.grading_limit() == {"FINISHED"}
    assert SESSION.rails.grading_limit_on is (not on)
    bpy.ops.ridge.grading_limit()
