"""0.105.56 in Blender (Fen 261224): a point cloud's hidden areas as a list, each one's outline reshaped in the view."""

import shutil

import bpy
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_a_point_clouds_hidden_areas_are_a_list_and_can_be_reshaped(tmp_path):
    """Fen 261224: "For point clouds, can you expand the hide features. Can this be under a carrot menu 'Hide
    Areas', and have this be a list with our standard list functions that you can add and subtract items from
    either by drawing, or by selecting a polygon. And they should be editable." Each hidden area is a row under
    the picked cloud's options; its bin shows it again; its Edit gives it an outline in the view, which is
    reshaped in Edit Mode and taken at Refresh; that outline deleted by hand shows the area again."""
    import shapely
    from test_fromscan_blender import _labelled_cloud

    from ridge_blender import cloud_hide_view, lists
    from ridge_blender.ridge_core import panel, pointclouds
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        oe, on, oz = p.origin
        las = _labelled_cloud(tmp_path / "scan_points.las", [(1, oe - 130, on - 120, oz), (2, oe - 60, on - 120, oz)])
        s.point_budget = 50_000
        s.add_point_cloud(str(las))
        s.refresh("delete")
        lists.sync()
        (el,) = pointclouds.point_clouds(p, s.sid)
        guid = el.GlobalId
        lists.select("point_clouds", guid)
        assert lists.options("point_clouds", guid).sublist == "cloud_hidden" and "cloud_hidden" in panel.EDIT_LISTS
        assert lists.items("cloud_hidden") == []
        lists.cloud_hide(guid, shapely.box(-140, -130, -120, -110))
        lists.cloud_hide(guid, shapely.box(-70, -130, -50, -110))
        rows = lists.items("cloud_hidden")
        assert [(r.id, r.name) for r in rows] == [(f"{guid}:0", "Area 1"), (f"{guid}:1", "Area 2")]
        # Edit: an outline of its own in the view, in Edit Mode
        lists.sync_list("cloud_hidden")
        lists.select("cloud_hidden", f"{guid}:1")
        assert bpy.ops.ridge.list_edit(key="cloud_hidden") == {"FINISHED"}
        obj = bpy.context.view_layer.objects.active
        assert obj.get("ridge_kind") == cloud_hide_view.OUTLINE and bpy.context.mode == "EDIT_MESH"
        bpy.ops.object.mode_set(mode="OBJECT")
        assert not s.pending_edits().get("hidden areas changed")
        # reshaped (moved 30 east): taken at Refresh
        for v in obj.data.vertices:
            v.co.x += 30.0 * s.scale
        assert s.pending_edits().get("hidden areas changed") == 1
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        a, b = pointclouds.hidden_areas(el)
        assert round(a.bounds[0], 2) == -140.0 and round(b.bounds[0], 2) == -40.0 and round(b.area, 1) == 400.0
        assert not s.pending_edits().get("hidden areas changed")
        # its outline deleted by hand: the area shown again at Refresh
        obj = cloud_hide_view.outline_object(s, f"{guid}:1")
        bpy.data.objects.remove(obj, do_unlink=True)
        assert s.pending_edits().get("hidden areas changed") == 1
        assert bpy.ops.ridge.refresh() == {"FINISHED"}
        assert len(pointclouds.hidden_areas(el)) == 1 and [r.name for r in lists.items("cloud_hidden")] == ["Area 1"]
        # the row's bin: shown again, nothing hidden, no outline left
        cloud_hide_view.outline_object(s, f"{guid}:0")
        lists.sync_list("cloud_hidden")
        lists.select("cloud_hidden", f"{guid}:0")
        assert bpy.ops.ridge.list_remove(key="cloud_hidden") == {"FINISHED"}
        assert pointclouds.hidden_areas(el) == [] and lists.items("cloud_hidden") == []
        assert not [o for o in bpy.data.objects if o.get("ridge_kind") == cloud_hide_view.OUTLINE]
    finally:
        SESSION.close()
