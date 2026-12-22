"""Ridge joined to Blender's Undo (0.53; Fen 261212). Driven with Blender's REAL Undo and Redo (they run without a
window): one press, one step, the scene and the IFC together; the file compared entity by entity after each."""

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


@pytest.fixture(autouse=True)
def joined(addon):  # noqa: F811
    """The switch on (Advanced, Testing): it starts off in 0.53 until it is proven in a real window."""
    bpy.context.scene.ridge_undo_on = True
    yield
    bpy.context.scene.ridge_undo_on = False


def _graph():
    """What a window does after every step and a test without one does not: Blender's own rebuild of everything
    in the scene (Fen's Blender stopped there after a Ctrl+Z, 261212)."""
    bpy.context.evaluated_depsgraph_get().update()


def _undo():
    """A press of Undo as with a window: Blender's own, then (a moment later there, here at once) Ridge's view
    brought up to date."""
    from ridge_blender import undo

    bpy.ops.ed.undo()
    _graph()
    undo.settle()
    _graph()


def _redo():
    from ridge_blender import undo

    bpy.ops.ed.redo()
    _graph()
    undo.settle()
    _graph()


def _started():
    """Without a window Blender keeps no Undo steps until it is asked for a first one; with a window it has one
    from the start."""
    if not bpy.ops.ed.undo.poll() and not bpy.ops.ed.redo.poll():
        bpy.ops.ed.undo_push(message="Blender's first step")


def _press(op, **kw):
    """An operator of Ridge's as from its button: run, and then Blender records ITS step (the operator's "UNDO"
    option). Ridge never asks for a step from inside the operator (0.53: that step was not sound to come back
    to)."""
    from ridge_blender import undo

    _started()
    result = op("EXEC_DEFAULT", True, **kw)
    assert undo._STATE["depth"] == 0
    return result


def _done(label):
    """A change from a panel field: Ridge marks its step, and Blender then records its own (it does after a
    field's update)."""
    from ridge_blender import undo

    _started()
    key = undo.done(label, push=False)
    bpy.ops.ed.undo_push(message=label)
    return key


def _file(s):
    return sorted(str(e) for e in s.project.model)


def _objects():
    return sorted(o.name for o in bpy.data.objects)


def test_one_press_of_undo_is_one_step_of_the_scene_and_the_file_together(opened):  # noqa: F811
    from ridge_blender import selfcheck, undo
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    scene = bpy.context.scene
    assert scene.ridge_undo_on and s.history is not None
    _press(bpy.ops.ridge.refresh)
    _press(bpy.ops.ridge.refresh)  # (settled)
    file0, key0, objs0 = _file(s), s.history.key, _objects()
    assert scene[undo.KEY] == key0
    # a Ridge action: a graded area, and the Refresh that rebuilds the terrain and draws it
    xy = np.array([[-20.0, -20.0], [20.0, -20.0], [20.0, 20.0], [-20.0, 20.0], [-20.0, -20.0]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    grading.add_area(s.project, xy, float(np.nanmin(z)) - 3.0, "Pit", sid=s.sid)
    s.ifc_dirty = True
    _press(bpy.ops.ridge.refresh)
    file1, key1, objs1 = _file(s), s.history.key, _objects()
    assert file1 != file0 and key1 != key0 and scene[undo.KEY] == key1
    assert s.history.undo_label() == "Refresh"
    # something of Blender's own, after it
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.ed.undo_push(message="a cube")
    assert len(_objects()) == len(objs1) + 1
    # press 1: the cube goes; Ridge's file is where it was
    _undo()
    assert _objects() == objs1 and _file(s) == file1 and s.history.key == key1 and not s.undo_said
    # press 2: the Ridge step goes, scene and file together
    _undo()
    assert _file(s) == file0 and s.history.key == key0 and bpy.context.scene[undo.KEY] == key0
    assert _objects() == objs0
    assert selfcheck.problems(s) == []
    # nothing is seen as an edit that is not one, and a Refresh now changes nothing
    assert not s.has_pending_edits(), s.pending_edits()
    # Redo: both forward again
    _redo()
    assert _file(s) == file1 and s.history.key == key1 and _objects() == objs1
    assert selfcheck.problems(s) == [] and not s.has_pending_edits()
    _redo()
    assert len(_objects()) == len(objs1) + 1 and _file(s) == file1


def _plant(s):
    return next(o for o in bpy.data.objects if o.get("ridge_kind") == "plant")


def test_an_edit_not_yet_refreshed_is_kept_through_undo_of_a_ridge_step(opened):  # noqa: F811
    """A plant moved by hand and not yet applied; then a Ridge action; then Undo. Blender puts the scene back to
    before the action, where the plant is still moved: it must still count as an edit to apply (what Ridge
    remembers each object was loaded as is put back with the step), and the file is back too."""
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    _press(bpy.ops.ridge.refresh)
    file0 = _file(s)
    tree = _plant(s)
    was = tuple(tree.location)
    tree.location.x += 2.0
    bpy.ops.ed.undo_push(message="moved a plant")  # (as Blender does when something is moved)
    assert s.has_pending_edits()
    name = tree.name
    # a Ridge step that does not apply the edit: an option set through the session, then marked as an operator would
    from ridge_blender import undo

    undo.before()
    xy = np.array([[-20.0, -20.0], [20.0, -20.0], [20.0, 20.0], [-20.0, 20.0], [-20.0, -20.0]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    grading.add_area(s.project, xy, float(np.nanmin(z)) - 3.0, "Pit", sid=s.sid)
    assert _done("Add a pit") is not None
    file1 = _file(s)
    assert file1 != file0 and s.history.undo_label() == "Add a pit"
    _undo()
    assert _file(s) == file0
    tree = bpy.data.objects[name]
    assert tree.location.x == pytest.approx(was[0] + 2.0)  # still moved
    assert s.has_pending_edits()  # and still an edit to apply
    _undo()  # the move itself: Blender's own step
    assert bpy.data.objects[name].location.x == pytest.approx(was[0]) and _file(s) == file0
    assert not s.has_pending_edits()


def test_undo_that_cannot_be_followed_touches_nothing_and_says_so(opened):  # noqa: F811
    from ridge_blender import undo
    from ridge_blender.ridge_core import history

    s = opened
    scene = bpy.context.scene
    _press(bpy.ops.ridge.refresh)
    el = next(iter(s.project.model.by_type("IfcAnnotation")), None) or s.project.model.by_type("IfcSite")[0]
    undo.before()
    s.project.set_pset(el, "Ridge_Test", {"A": 1})
    _done("one")
    file1 = _file(s)
    # the model replaced under it (a merge at Save brought in someone else's changes): a new history
    s.project.history = history.History(s.project)
    s.project.history._model = None
    _undo()
    assert _file(s) == file1  # nothing touched
    assert "Ridge's file is unchanged" in s.undo_said
    _redo()
    # switched off (Advanced): Undo is Blender's alone
    scene = bpy.context.scene  # (Blender's Undo makes the scene anew: what was held of it is gone)
    scene.ridge_undo_on = False
    bpy.ops.ed.undo_push(message="switched off")  # (the switch is in the scene: Blender's step holds it)
    undo.before()
    s.project.set_pset(el, "Ridge_Test", {"A": 2})
    assert undo.done("two") is None
    file2 = _file(s)
    bpy.ops.ed.undo_push(message="x")
    _undo()
    assert _file(s) == file2 and not s.undo_said
    bpy.context.scene.ridge_undo_on = True


def test_every_operator_and_every_panel_field_marks_its_step():
    """Nothing Ridge does in Blender can leave Undo out: every operator class is wrapped (its execute, invoke and
    modal), and every `update=` of a property in the code goes through undo.marks. A new one that does not fails
    here."""
    import ast
    from pathlib import Path

    import ridge_blender
    from ridge_blender import undo

    todo, mine = list(bpy.types.Operator.__subclasses__()), []
    while todo:
        c = todo.pop()
        todo += c.__subclasses__()
        if c.__module__.startswith("ridge_blender") and ".extensions." not in c.__module__:
            mine.append(c)
    assert len(mine) > 100
    bare = [f"{c.__name__}.{n}" for c in mine for n in ("execute", "invoke", "modal")
            if n in c.__dict__ and not getattr(c.__dict__[n], "_ridge_step", False)]  # fmt: skip
    assert not bare, bare
    assert undo.watch() == 0  # (all were wrapped before they were registered)
    # Blender records the step itself when the operator has finished ("UNDO"), for all but the ones that change
    # nothing; Ridge never asks for one from inside an operator (that step was not sound to come back to)
    no_step = [c for c in mine if getattr(c, "ridge_no_step", False)]
    plain = [c.bl_idname for c in mine if c not in no_step and "UNDO" not in (getattr(c, "bl_options", None) or ())]
    assert sorted(plain) == sorted(undo.SAVES), plain  # (Save is watched, and is no step of Blender's)
    ids = {getattr(c, "bl_idname", "") for c in mine}
    assert not (undo.NO_STEP - ids), sorted(undo.NO_STEP - ids)  # (each one named there is a real operator)
    import inspect

    assert "undo_push" not in inspect.getsource(undo._wrapped) and "push=False" in inspect.getsource(undo._wrapped)
    left = []
    root = Path(ridge_blender.__file__).parent
    for f in sorted(root.glob("*.py")):
        src = f.read_text()
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            for kw in node.keywords:
                if kw.arg == "update" and name.endswith("Property"):
                    seg = ast.get_source_segment(src, kw.value) or ""
                    if not seg.startswith("undo.marks(") and seg != "None":
                        left.append(f"{f.name}:{node.lineno}")
    assert not left, f"panel fields that mark no step for Undo: {left}"


def test_after_a_save_undo_still_works_and_the_tidy_up_is_no_step_of_its_own(opened):  # noqa: F811
    from ridge_blender import undo

    s = opened
    _press(bpy.ops.ridge.refresh)
    el = s.project.model.by_type("IfcSite")[0]
    file0 = _file(s)
    undo.before()
    s.project.set_pset(el, "Ridge_Test", {"A": 1})
    _done("one")
    n = len(s.history.steps)
    _press(bpy.ops.ridge.save)
    assert len(s.history.steps) == n  # (Save, and what it tidied, made no step)
    _undo()
    assert _file(s) == file0 or len(_file(s)) == len(file0)
    assert s.ifc_dirty  # the file open is no longer what was saved: the panel says Not saved


def test_the_buttons_in_the_top_bar_are_blenders_own_undo_and_redo(opened):  # noqa: F811
    """The arrows left of Refresh (Fen 261212) and the Ridge menu's Undo and Redo: Blender's Undo itself, so a
    press of either is the same step as Ctrl+Z."""
    from ridge_blender import ridge_menu, undo
    from ridge_blender.ridge_core import panel

    s = opened
    assert panel.BAR_RIGHT == ("undo", "redo", "refresh") and panel.MENU_TOP == ("refresh", "undo", "redo")
    assert ridge_menu.OPS["undo"][0] == "ridge.undo" and ridge_menu.OPS["redo"][0] == "ridge.redo"
    _press(bpy.ops.ridge.refresh)
    el = s.project.model.by_type("IfcSite")[0]
    file0 = _file(s)
    undo.before()
    s.project.set_pset(el, "Ridge_Test", {"A": 1})
    _done("one")
    file1 = _file(s)
    bpy.ops.ridge.undo()
    undo.settle()
    assert _file(s) == file0
    bpy.ops.ridge.redo()
    undo.settle()
    assert _file(s) == file1
    assert bpy.context.scene[undo.KEY] == s.history.key


def test_undo_and_redo_at_random_keep_the_scene_and_the_file_in_step(opened):  # noqa: F811
    """Safe and stable (Fen 261212): thirty presses at random among a Ridge action, something of Blender's own,
    Undo and Redo. After every press the file is the one that goes with the step the scene is at (kept by its
    key when the step was made), the view check finds nothing, and nothing is taken for an edit."""
    import random

    from ridge_blender import selfcheck, undo
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    _press(bpy.ops.ridge.refresh)
    _press(bpy.ops.ridge.refresh)
    rng = random.Random(11)
    files = {s.history.key: _file(s)}
    site = s.project.model.by_type("IfcSite")[0].GlobalId
    made = [0]

    def ridge_option():
        undo.before()
        made[0] += 1
        s.project.set_pset(s.project.model.by_guid(site), "Ridge_Test", {"A": made[0]})
        _done(f"option {made[0]}")

    def ridge_grade():
        made[0] += 1
        x = -60.0 + 25.0 * (made[0] % 5)
        xy = np.array([[x, -10.0], [x + 12, -10.0], [x + 12, 10.0], [x, 10.0], [x, -10.0]])
        z = GradeSampler(s.project, s.sid).sample(xy)
        grading.add_area(s.project, xy, float(np.nanmin(z)) - 1.0, f"Pit {made[0]}", sid=s.sid)
        s.ifc_dirty = True
        _press(bpy.ops.ridge.refresh)

    def blender_own():
        bpy.ops.mesh.primitive_cube_add()
        bpy.ops.ed.undo_push(message="a cube")

    acts = {"a Ridge option": ridge_option, "a graded area and Refresh": ridge_grade, "a cube": blender_own,
            "Undo": _undo, "Undo ": _undo,
            "Redo": _redo}  # fmt: skip
    trail = []
    back, ahead = 0, 0  # (this test's own steps that can be stepped back from, and done again)
    bpy.ops.ed.undo_push(message="the test starts here")
    for i in range(30):
        name = rng.choice(list(acts))
        if name == "a graded area and Refresh" and made[0] > 12:
            name = "a Ridge option"
        if name.strip() == "Undo" and not back or name == "Redo" and not ahead:
            name = "a Ridge option"  # (never back into the test before this one, or forward past the last step)
        if name.strip() == "Undo":
            back, ahead = back - 1, ahead + 1
        elif name == "Redo":
            back, ahead = back + 1, ahead - 1
        else:
            back, ahead = back + 1, 0
        trail.append(name.strip())
        open("/tmp/undo_trail.txt", "a").write(f"{i} {name.strip()}\n")
        acts[name]()
        key = s.history.key
        assert bpy.context.scene.get(undo.KEY) == key, (i, trail)
        if name.strip() in ("Undo", "Redo"):
            assert key in files, (i, trail)
            assert _file(s) == files[key], (i, trail)
            assert not s.undo_said, (i, trail, s.undo_said)
        else:
            files[key] = _file(s)
        assert selfcheck.problems(s) == [], (i, trail, selfcheck.problems(s))
        assert not s.has_pending_edits(), (i, trail)
    assert trail.count("Undo") >= 5 and trail.count("Redo") >= 2
