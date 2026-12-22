"""0.84.0 in Blender (#48; Fen 261217: "a system that allows arc in QGIS and then Bezier in Blender"): an arc drawn in
QGIS is a Bezier here, its handles following the circle, and stays one."""

import bpy
import numpy as np
from test_blender import C, addon, opened, pad_obj, pad_world_points  # noqa: F401 (the fixtures)


def test_an_arc_from_qgis_is_a_bezier_in_blender(opened):  # noqa: F811
    from ridge_blender.ridge_core import arcs, grading, states

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    p0 = grading.params(lin)["points"]
    z = float(np.nanmean(p0[:, 2]))
    c = p0[0, :2] + (30.0, 0.0)
    half = np.array([[c[0] + 20, c[1], z], [c[0], c[1] + 20, z], [c[0] - 20, c[1], z]])
    coords, handles = arcs.from_parts([("arc", half)])  # (as QGIS reads an arc drawn there)
    grading.edit(s.project, lin, states.BASE if s.sid is None else s.sid, coords=coords,
                 Handles=grading.handles_text(handles))  # fmt: skip
    bpy.ops.ridge.refresh()
    linears = next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")
    [sp] = [q for q in linears.data.splines if q.type == "BEZIER"]
    assert len(sp.bezier_points) == 3  # (its ends and its middle: never hundreds of points)
    mid = np.array(tuple(linears.matrix_world @ sp.bezier_points[1].co))[:2] / s.scale
    assert np.allclose(mid, c + (0.0, 20.0), atol=1e-3)  # (the arc's middle, where QGIS put it)
    assert not s.pending_edits().get("linears")  # (nothing taken for an edit)
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert len(grading.params(lin)["points"]) == 3 and grading.handles_of(grading.params(lin))
