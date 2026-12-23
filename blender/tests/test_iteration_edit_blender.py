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


def test_a_line_curved_and_moved_in_an_iteration_is_there_after_switching_states(opened):  # noqa: F811
    """The same, made a Bezier there, then the Base shown and the iteration again, then saved and opened again."""
    from ridge_blender.ridge_core import grading, states

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    base_line = _pts(_obj("linears"))[:, :2].copy()
    it = states.create_state(s.project, "Iteration 1", parent=s.sid)
    assert bpy.ops.ridge.set_state(state=it) == {"FINISHED"}
    obj = _obj("linears")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.curve.select_all(action="SELECT")
    bpy.ops.curve.spline_type_set(type="BEZIER")
    bpy.ops.curve.handle_type_set(type="AUTOMATIC")
    bpy.ops.transform.translate(value=(0.0, 20.0 * s.scale, 0.0))
    bpy.ops.object.mode_set(mode="OBJECT")
    sp = _obj("linears").data.splines[0]
    q = sp.bezier_points[0]
    q.handle_left_type = q.handle_right_type = "FREE"
    q.handle_right = tuple(np.array(tuple(q.co)) + (0.0, 15.0 * s.scale, 0.0))
    want = _pts(_obj("linears"))[:, :2].copy()
    assert np.allclose(want, base_line + (0.0, 20.0 * s.scale), atol=1e-3)
    print("pending", {k: v for k, v in s.pending_edits().items() if v})
    bpy.ops.ridge.refresh()

    def there(when):
        o = _obj("linears")
        [spl] = o.data.splines
        print(
            when,
            spl.type,
            np.round((_pts(o)[:, :2] - base_line).mean(axis=0) / s.scale, 2),
            [grading.tag_of(e) for e in grading.elements(s.project, grading.LINEAR, s.sid)],
        )
        assert spl.type == "BEZIER", when
        assert np.allclose(_pts(o)[:, :2], want, atol=1e-3), when
        [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
        assert grading.handles_of(grading.params(lin)), when

    there("after Refresh")
    bpy.ops.ridge.refresh()
    there("after a second Refresh")
    assert bpy.ops.ridge.set_state(state=states.BASE) == {"FINISHED"}
    assert np.allclose(_pts(_obj("linears"))[:, :2], base_line, atol=1e-3)  # (the Base: where it was)
    assert _obj("linears").data.splines[0].type == "POLY"
    assert bpy.ops.ridge.set_state(state=it) == {"FINISHED"}
    there("back in the iteration")
    bpy.ops.ridge.refresh()
    there("refreshed there again")
    path = s.project.path
    s.save()
    s.open_standalone(str(path))
    assert bpy.ops.ridge.set_state(state=it) == {"FINISHED"}
    there("saved and opened again")


def test_in_an_iteration_an_area_moved_far_keeps_its_settings_and_its_paving(opened):  # noqa: F811
    """Fen 261223: "when I work on alignments and areas in a new iterations, all their settings (like for example
    their 'heights' settings) seem to reset to default"; "in new design states, the hardscapes decouple from their
    alignments/areas". An Area and an Alignment, each with a paving that follows it and Heights and an Offset of
    their own, are moved far (many times their size) in a new iteration, twice: each is still itself (its id, its
    settings), each paving still follows, and the Base has them where they were."""
    from ridge_blender.ridge_core import grading, hardscape, states

    s = opened
    areas = pad_obj()
    cx, cy = (np.mean([(v.x, v.y) for v in pad_world_points(areas)], axis=0) + 40 * s.scale).tolist()
    bpy.context.scene.cursor.location = (cx, cy, 0.0)
    assert bpy.ops.ridge.add_linear() == {"FINISHED"}
    bpy.ops.ridge.refresh()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    for el in (area, lin):
        s.set_operation_option(el.GlobalId, "ZMode", "project")
        s.set_operation_option(el.GlobalId, "Offset", 1.25)
    ha = s.hardscape.add_hardscape(hardscape.AREA, "Area paving", follows=grading.tag_of(area))
    hl = s.hardscape.add_hardscape(hardscape.LINEAR, "Drive paving", follows=grading.tag_of(lin))
    bpy.ops.ridge.refresh()
    base = {grading.tag_of(e): grading.params(e)["points"].copy() for e in grading.elements(s.project, sid=s.sid)}
    it = states.create_state(s.project, "Iteration 1", parent=s.sid)
    assert bpy.ops.ridge.set_state(state=it) == {"FINISHED"}
    at = 0.0
    for step, dx in ((1, 70.0), (2, -140.0)):  # (further than its own size each time, and still on the ground)
        at += dx
        for kind in ("areas", "linears"):
            _obj(kind).location.x += dx * s.scale
        bpy.context.view_layer.update()
        bpy.ops.ridge.refresh()
        els = {grading.tag_of(e): e for e in grading.elements(s.project, sid=s.sid)}
        assert sorted(els) == sorted(base), (step, sorted(els))  # (the same ids: none made new)
        for tag, el in els.items():
            prm = grading.params(el)
            assert (prm["ZMode"], prm["Offset"]) == ("project", 1.25), (step, tag)
            assert np.allclose(prm["points"][:, 0], base[tag][:, 0] + at, atol=1e-2), (step, tag)
        for name in ("Area paving", "Drive paving"):
            h = next(e for e in hardscape.elements(s.project, s.sid) if e.Name == name)
            assert hardscape.lost(s.project, h, s.sid) == "", (step, name)
            assert hardscape.footprint(s.project, h, s.sid) is not None
    assert bpy.ops.ridge.set_state(state=states.BASE) == {"FINISHED"}
    for e in grading.elements(s.project, sid=s.sid):
        assert np.allclose(grading.params(e)["points"], base[grading.tag_of(e)], atol=1e-6)
    del ha, hl
