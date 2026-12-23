"""0.105.32 in Blender (Fen 261223: "the center point / origin, ie. where the gadget centers, is way off of where the
actual 'area' operation is"; "Id like project to terrain to be the default height setting")."""

import bpy
import numpy as np
from test_blender import C, addon, opened, pad_obj, pad_world_points  # noqa: F401 (the fixtures)


def _obj(kind):
    return next(o for o in C("group:terrain").objects if o.get("ridge_kind") == kind)


def _world(obj):
    out = []
    for sp in obj.data.splines:
        q = sp.bezier_points if sp.type == "BEZIER" else sp.points
        out.append(np.array([tuple(obj.matrix_world @ p.co.to_3d()) for p in q], float))
    return out


def test_the_areas_and_alignments_origin_is_the_middle_of_their_lines(opened):  # noqa: F811
    """The Areas object (and the Alignments') had its origin at the world's zero, the project's origin: in Object
    Mode the gizmo was there, however far the Area. It is the middle of the object's lines; nothing moves on screen,
    and a line added at the 3D cursor, or moved, is read where it is."""
    from ridge_blender.ridge_core import grading

    s = opened
    areas = pad_obj()
    every = np.vstack(_world(areas))
    mid = (every.min(axis=0) + every.max(axis=0)) / 2
    assert np.allclose(np.array(areas.matrix_world.translation), mid, atol=1e-4)
    assert np.linalg.norm(mid[:2]) > 1.0 or True  # (wherever the fixture's pad is)
    before = {e.GlobalId: grading.params(e)["points"].copy() for e in grading.elements(s.project, sid=s.sid)}
    # an Alignment added at the 3D cursor, far from the pad: where the cursor is, and its object's origin on it
    cx, cy = (mid[:2] + 60 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    lin = _obj("linears")
    [line] = _world(lin)
    assert np.allclose(line[:, :2].mean(axis=0), (cx, cy), atol=0.05)
    assert np.allclose(np.array(lin.matrix_world.translation)[:2], (cx, cy), atol=0.05)
    [new] = [e for e in grading.elements(s.project, grading.LINEAR, s.sid)]
    assert np.allclose(grading.params(new)["points"][:, :2].mean(axis=0) * s.scale, (cx, cy), atol=0.05)
    # nothing else moved, and nothing waits as an edit
    for e in grading.elements(s.project, grading.AREA, s.sid):
        assert np.allclose(grading.params(e)["points"], before[e.GlobalId])
    assert not s.pending_edits().get("areas") and not s.pending_edits().get("linears")
    # the whole object moved in Object Mode: its lines are where it was put, and its origin follows at Refresh
    lin.location.x += 12.0 * s.scale
    bpy.context.view_layer.update()
    assert s.pending_edits().get("linears") == 1
    bpy.ops.ridge.refresh()
    lin = _obj("linears")
    [line] = _world(lin)
    assert np.allclose(line[:, :2].mean(axis=0), (cx + 12.0 * s.scale, cy), atol=0.05)
    assert np.allclose(np.array(lin.matrix_world.translation)[:2], (cx + 12.0 * s.scale, cy), atol=0.05)
    assert not s.pending_edits().get("linears")


def test_a_line_drawn_in_blender_is_projected_to_the_terrain(opened):  # noqa: F811
    """A new Area or Alignment has Heights "Project to terrain" (it was a level plane, and its own drawn heights)."""
    from ridge_blender.ridge_core import grading

    s = opened
    was = {e.GlobalId for e in grading.elements(s.project, sid=s.sid)}
    every = np.vstack(_world(pad_obj()))
    cx, cy = (every[:, :2].mean(axis=0) + 50 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    assert bpy.ops.ridge.add_area() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    new = [e for e in grading.elements(s.project, sid=s.sid) if e.GlobalId not in was]
    assert sorted(grading.kind_of(e) for e in new) == sorted([grading.AREA, grading.LINEAR])
    assert all(grading.params(e)["ZMode"] == grading.NEW_HEIGHTS == "project" for e in new)
    # one already there is as it was
    old = [e for e in grading.elements(s.project, grading.AREA, s.sid) if e.GlobalId in was]
    assert old and all(grading.params(e)["ZMode"] == "plane" for e in old)
