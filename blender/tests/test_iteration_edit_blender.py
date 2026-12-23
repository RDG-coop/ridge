"""An Alignment or Area moved in an iteration stays where it was put (Fen 261223: "sometimes when I move alignemnts
or area in a new state, they end up reverting back to their original locations")."""

import bpy
import numpy as np
from test_blender import C, addon, opened, pad_obj, pad_world_points  # noqa: F401 (the fixtures)


def _obj(kind):
    return next(o for o in C("group:terrain").objects if o.get("ridge_kind") == kind)


def _pts(obj):
    """Its first line's points, in the world (the object's origin is the middle of its lines: 0.105.32)."""
    sp = obj.data.splines[0]
    q = sp.bezier_points if sp.type == "BEZIER" else sp.points
    return np.array([tuple(obj.matrix_world @ p.co.to_3d()) for p in q], float)


def test_a_line_moved_in_an_iteration_stays_moved(opened):  # noqa: F811
    from ridge_blender.ridge_core import grading, states

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    it = states.create_state(s.project, "Iteration 1", parent=s.sid)
    s.set_state(it)
    s.build_view()
    ids0 = sorted(grading.tag_of(e) for e in grading.elements(s.project, sid=s.sid))
    for kind, shift in (("linears", (0.0, 25.0)), ("areas", (30.0, 0.0))):
        for step in (1, 2, 3):  # (moved, refreshed, and again: each time it stays)
            obj = _obj(kind)
            sp = obj.data.splines[0]
            before = _pts(obj)[:, :2]
            for p in sp.bezier_points if sp.type == "BEZIER" else sp.points:
                p.co.x += shift[0] * s.scale
                p.co.y += shift[1] * s.scale
            want = before + np.array(shift) * s.scale
            bpy.ops.ridge.refresh()
            assert np.allclose(_pts(_obj(kind))[:, :2], want, atol=1e-3), (kind, step)
            bpy.ops.ridge.refresh()
            assert np.allclose(_pts(_obj(kind))[:, :2], want, atol=1e-3), (kind, step, "second")
            ids = sorted(grading.tag_of(e) for e in grading.elements(s.project, sid=s.sid))
            assert ids == ids0, (kind, step, ids)  # (the same operations, by their ids: none made new)
    # the Base has them where they were
    s.set_state(states.BASE)
    s.build_view()
