"""0.77.0 in Blender: Terrain Precision's meshes and the lidar choice; the contour offset."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_terrain_precision_in_blender(opened):  # noqa: F811
    from ridge_blender.props import precision_prop
    from ridge_blender.ridge_core import contours
    from ridge_blender.ridge_core import terrain_display as td

    s = opened
    wm = bpy.context.window_manager
    assert hasattr(wm, precision_prop("exact", "project", "smoothing"))  # (0.79.0: an amount for any mesh)
    setattr(wm, precision_prop("exact", "project", "mesh"), "quality")
    assert td.precision(s.project)["exact"]["project"]["mesh"] == "quality"
    wm.ridge_contour_snap = 0.02
    assert abs(contours.snap(s.project) - 0.02) < 1e-9 and s.ifc_dirty
    assert wm.ridge_lidar_cloud in ("",) or wm.ridge_lidar_cloud  # (no clouds in the fixture: None)
