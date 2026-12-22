"""0.88.0 in Blender: Baseline contours, in New Contours."""

import inspect

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_baseline_contours_is_a_pulldown_in_new_contours(opened):  # noqa: F811
    """Fen 261217: "establish like base or existing contours as a baseline ... or point to a specific input layer
    like a survey"."""
    from ridge_blender import props, ui
    from ridge_blender.ridge_core import baseline, tin

    s = opened
    scene = bpy.context.scene
    assert "ridge_nc_baseline" in inspect.getsource(ui)
    op = tin.add_operation(s.project, "Survey contours", sid=s.sid)
    for k in range(4):
        tin.add_break(s.project, op, [[0.0, 10.0 * k, 5.0 + k], [40.0, 10.0 * k + 1.0, 5.0 + k]], sid=s.sid)
    props.sync_new_contours() if hasattr(props, "sync_new_contours") else None
    items = [i[0] for i in props.nc_baseline_items(scene, bpy.context)]
    assert items == [props.NO_BASELINE, baseline.TIN + op.GlobalId]
    scene.ridge_nc_baseline = baseline.TIN + op.GlobalId
    assert s.contours.baseline_contours() == baseline.TIN + op.GlobalId and baseline.read(s.project) is not None
    scene.ridge_nc_baseline = props.NO_BASELINE
    assert s.contours.baseline_contours() == ""
