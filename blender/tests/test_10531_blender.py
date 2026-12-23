"""0.105.31 in Blender (Fen 261223: "when terrain operations are toggled off, the alignment is still visible.
Shouldnt be"): its curve was hidden; the thick line Ridge draws over the view for it was not."""

import bpy
import numpy as np
from test_blender import C, addon, opened, pad_obj, pad_world_points  # noqa: F401 (the fixtures)


def _drawn(kinds):
    return [o for o in bpy.data.objects if o.get("ridge_kind") in kinds]


def _seen(o) -> bool:
    return o.visible_get() and not o.hide_viewport


def test_terrain_operations_off_hides_its_lines_and_keeps_them_hidden(opened):  # noqa: F811
    import inspect

    from ridge_blender import labels, switches

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    kinds = ("areas", "linears", "targets", "stations", "rail_preview")
    lines = _drawn(("areas", "linears"))
    assert lines and all(_seen(o) for o in lines)
    assert labels.linear_lines() and [t for t, _xyz in labels.label_points() if t.startswith("L")]
    scene = bpy.context.scene
    setattr(scene, switches.prop("operations"), False)
    assert not any(_seen(o) for o in _drawn(kinds))
    # what is drawn over the view for them: the Alignment's thick line, its dotted graded line, its id
    assert labels.linear_lines() == [] and labels.rail_preview_lines() == []
    assert not [t for t, _xyz in labels.label_points() if t.startswith(("L", "A"))]
    assert "graded = " in inspect.getsource(labels._draw_lines) and 'is_on("operations")' in inspect.getsource(
        labels._draw_lines)  # fmt: skip
    bpy.ops.ridge.refresh()
    assert not any(_seen(o) for o in _drawn(kinds))
    s.build_view()
    assert not any(_seen(o) for o in _drawn(kinds))
    setattr(scene, switches.prop("operations"), True)
    assert all(_seen(o) for o in _drawn(("areas", "linears"))) and labels.linear_lines()
