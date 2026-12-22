"""0.92.0 in Blender: Terrain Precision's Band beside the design; New Contours' baseline from the DEM."""

import inspect

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_band_beside_the_design_in_terrain_precision(opened):  # noqa: F811
    from ridge_blender import props, ui
    from ridge_blender.ridge_core import baseline
    from ridge_blender.ridge_core import terrain_display as td

    s = opened
    wm = bpy.context.window_manager
    assert "ridge_graded_band" in inspect.getsource(ui._terrain_precision)
    before = td.grading_key(s.project)
    wm.ridge_graded_band = 12.0
    assert s.precision.graded_band() == 12.0 and td.grading_key(s.project) != before  # (graded again at Refresh)
    wm.ridge_graded_band = 0.0
    assert s.precision.graded_band() == 0.0
    from ridge_blender.ridge_core import survey

    items = [i[0] for i in props.nc_baseline_items(bpy.context.scene, bpy.context)]
    assert (baseline.DEM in items) == bool(survey.reference(s.project))
