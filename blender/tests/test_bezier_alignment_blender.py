"""An Alignment made a Bezier in Blender stays one over a Refresh (Fen 261223: "I can edit a curve alignment with
Bezier, but when it refreshes, it fully resets the curve to straight again"). Four ways of doing it, tried to find
what he met; each held. Kept as tests."""

import bpy
import numpy as np
from test_blender import C, addon, opened, pad_obj, pad_world_points  # noqa: F401 (the fixtures)


def _linears():
    return next(o for o in C("group:terrain").objects if o.get("ridge_kind") == "linears")


def test_an_alignment_made_a_bezier_in_blender_stays_curved(opened):  # noqa: F811
    from ridge_blender.ridge_core import grading

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    obj = _linears()
    assert [sp.type for sp in obj.data.splines] == ["POLY"]
    # as Blender's Set Spline Type does, in Edit Mode: the same points, now a Bezier's
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.curve.select_all(action="SELECT")
    bpy.ops.curve.spline_type_set(type="BEZIER")
    bpy.ops.curve.handle_type_set(type="AUTOMATIC")
    bpy.ops.object.mode_set(mode="OBJECT")
    [sp] = obj.data.splines
    assert sp.type == "BEZIER"
    q = sp.bezier_points[0]  # (one handle pulled well to the side: a real curve)
    q.handle_left_type = q.handle_right_type = "FREE"
    q.handle_right = tuple(np.array(tuple(q.co)) + (0.0, 15.0 * s.scale, 0.0))
    assert s.pending_edits().get("linears")
    bpy.ops.ridge.refresh()
    [sp] = _linears().data.splines
    assert sp.type == "BEZIER", "the Alignment went back to a poly line at Refresh"
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.handles_of(grading.params(lin))
    q = sp.bezier_points[0]
    assert abs((q.handle_right - q.co).y) > 5.0 * s.scale  # (its handle is where it was pulled)
    bpy.ops.ridge.refresh()  # (and a second Refresh leaves it)
    assert [x.type for x in _linears().data.splines] == ["BEZIER"]


def test_a_bezier_made_in_edit_mode_survives_a_refresh_from_edit_mode(opened):  # noqa: F811
    from ridge_blender.ridge_core import grading

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    obj = _linears()
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.curve.select_all(action="SELECT")
    bpy.ops.curve.spline_type_set(type="BEZIER")
    bpy.ops.curve.handle_type_set(type="AUTOMATIC")
    bpy.ops.ridge.refresh()  # (still in Edit Mode, as a person is)
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert [x.type for x in _linears().data.splines] == ["BEZIER"]


def test_a_bezier_of_several_vertices_keeps_every_handle(opened):  # noqa: F811
    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    obj = _linears()
    [sp] = obj.data.splines
    a, b = (np.array(tuple(q.co)) for q in sp.points)
    sp.points.add(3)  # (five vertices, with corners)
    for q, t, off in zip(sp.points, (0, 0.25, 0.5, 0.75, 1.0), (0, 6, -4, 8, 0)):
        q.co = tuple(a + (b - a) * t + np.array((0.0, off * s.scale, 0.0, 0.0)))
    bpy.ops.ridge.refresh()
    obj = _linears()
    assert len(obj.data.splines[0].points) == 5
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.curve.select_all(action="SELECT")
    bpy.ops.curve.spline_type_set(type="BEZIER")
    bpy.ops.curve.handle_type_set(type="AUTOMATIC")
    bpy.ops.object.mode_set(mode="OBJECT")
    [sp] = obj.data.splines
    before = [(tuple(q.handle_left - q.co), tuple(q.handle_right - q.co)) for q in sp.bezier_points]
    bpy.ops.ridge.refresh()
    obj = _linears()
    [sp] = obj.data.splines
    assert sp.type == "BEZIER" and len(sp.bezier_points) == 5
    after = [(tuple(q.handle_left - q.co), tuple(q.handle_right - q.co)) for q in sp.bezier_points]
    assert np.allclose(before, after, atol=1e-3)


def test_a_bezier_alignment_projected_to_the_terrain_stays_curved(opened):  # noqa: F811
    from ridge_blender.ridge_core import grading

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.set_operation_option(lin.GlobalId, "ZMode", "project")
    bpy.ops.ridge.refresh()
    obj = _linears()
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.curve.select_all(action="SELECT")
    bpy.ops.curve.spline_type_set(type="BEZIER")
    bpy.ops.curve.handle_type_set(type="AUTOMATIC")
    bpy.ops.object.mode_set(mode="OBJECT")
    [sp] = obj.data.splines
    q = sp.bezier_points[0]
    q.handle_left_type = q.handle_right_type = "FREE"
    q.handle_right = tuple(np.array(tuple(q.co)) + (0.0, 15.0 * s.scale, 0.0))
    bpy.ops.ridge.refresh()
    obj = _linears()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    [sp] = obj.data.splines
    assert sp.type == "BEZIER"
    q = sp.bezier_points[0]
    assert abs((q.handle_right - q.co).y) > 5.0 * s.scale
