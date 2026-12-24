"""0.105.49 in Blender (Fen 261224): areas of a point cloud hidden by outlines kept with it."""

import shutil

import bpy
import numpy as np
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_an_area_of_a_point_cloud_is_hidden_by_a_drawn_outline_or_the_selected_shape(tmp_path):
    """Fen 261224: "Could there also be an option under point clouds to add polygon(s) that hide areas of the point
    cloud?" The picked cloud's options have Hide an area (drawn, or the selected shape's outline): its points
    inside are not drawn, its trees' points too; the last, or all, can be shown again. The file is never changed."""
    import shapely
    from test_fromscan_blender import _labelled_cloud

    from ridge_blender import display, lists
    from ridge_blender.ridge_core import pointclouds
    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    s = SESSION
    try:
        p = s.project
        oe, on, oz = p.origin
        las = _labelled_cloud(tmp_path / "scan_points.las", [(1, oe - 130, on - 120, oz), (2, oe - 60, on - 120, oz)])
        size = las.stat().st_size
        s.point_budget = 50_000
        s.add_point_cloud(str(las))
        s.refresh("delete")
        lists.sync()
        (el,) = pointclouds.point_clouds(p, s.sid)
        guid = el.GlobalId
        lists.select("point_clouds", guid)

        def points():
            out = []
            for o in bpy.data.objects:
                if o.get("ridge_guid") == guid and o.get("ridge_kind") in ("pointcloud", display.TREE_CLOUD):
                    v = np.empty(len(o.data.points) * 3, np.float32)
                    o.data.attributes["position"].data.foreach_get("vector", v)
                    out.append(v.reshape(-1, 3) / s.scale)
            return np.vstack(out)

        every = points()
        box = shapely.box(-150, -140, -110, -100)  # (round the first tree)
        inside = shapely.contains_xy(box, every[:, 0], every[:, 1])
        assert 300 < int(inside.sum()) < len(every)
        acts = [a for a, _l in lists.options("point_clouds", guid).buttons]
        assert acts[:3] == ["detail_here", "cloud_hide_draw", "cloud_hide_selected"] and "cloud_show_all" not in acts
        # drawn: as the draw tool hands it over
        said = lists.cloud_hide(guid, box)
        assert "1 area" in said and s.ifc_dirty
        now = points()
        assert len(now) == len(every) - int(inside.sum())
        assert not shapely.contains_xy(box, now[:, 0], now[:, 1]).any()
        # the selected shape: a curve of the person's own round the second tree
        cu = bpy.data.curves.new("Outline", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        corners = [(-80, -140), (-40, -140), (-40, -100), (-80, -100)]
        sp.points.add(len(corners) - 1)
        for q, (x, y) in zip(sp.points, corners, strict=True):
            q.co = (x * s.scale, y * s.scale, 0.0, 1.0)
        sp.use_cyclic_u = True
        ob = bpy.data.objects.new("Outline", cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.objects.active = ob
        assert bpy.ops.ridge.list_action(key="point_clouds", action="cloud_hide_selected") == {"FINISHED"}
        assert len(pointclouds.hidden_areas(el)) == 2
        two = points()
        assert len(two) < len(now)
        assert not shapely.contains_xy(shapely.box(-80, -140, -40, -100), two[:, 0], two[:, 1]).any()
        assert "cloud_show_all" in [a for a, _l in lists.options("point_clouds", guid).buttons]
        # drawn again, as a Refresh does: still hidden; nothing waiting; the file as it was
        s.refresh("delete")
        assert len(points()) == len(two) and las.stat().st_size == size
        # the last shown again, then all
        assert bpy.ops.ridge.list_action(key="point_clouds", action="cloud_show_last") == {"FINISHED"}
        assert len(points()) == len(now)
        assert bpy.ops.ridge.list_action(key="point_clouds", action="cloud_show_all") == {"FINISHED"}
        assert len(points()) == len(every) and pointclouds.hidden_areas(el) == []
        # with none hidden, Show all again says so (and nothing changes)
        import pytest

        with pytest.raises(RuntimeError, match="No area of this point cloud is hidden"):
            bpy.ops.ridge.list_action(key="point_clouds", action="cloud_show_all")
    finally:
        SESSION.close()
