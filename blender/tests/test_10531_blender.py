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


def test_a_hardscapes_assembly_is_chosen_in_its_settings(opened):  # noqa: F811
    """Fen 261223: "Under hardscape, where do I select an assembly for the hardscape?" The Assembly pulldown is the
    first row of a hardscape's settings (QGIS drew it); Blender left it out without a word, because its choices
    are the project's own and so had neither a property made when Ridge loads nor a menu written for it. Any choice
    like that is now a pulldown of its choices as they are."""
    from types import SimpleNamespace

    from ridge_blender import list_ops, lists
    from ridge_blender.ridge_core import assemblies, hardscape

    s = opened
    hid = s.hardscape.add_hardscape(hardscape.LINEAR, "Path", coords=[(0.0, 0.0, 0.0), (30.0, 0.0, 0.0)])
    walk = assemblies.create(s.project, assemblies.HARDSCAPE, "Test walk", [("Concrete", 4.0)])
    lists.sync_list("hardscape")
    lists.select("hardscape", hid)
    view = lists.options("hardscape", hid)
    f = next(f for f, _v in view.fields if f.key == "Assembly")
    assert (walk.GlobalId, "Test walk") in f.choices
    # drawn: a pulldown for it, with its choices as they are now
    drawn = []

    class Lay:
        def __init__(self):
            self.use_property_split = self.use_property_decorate = self.enabled = self.active = self.alignment = None

        def operator(self, idname, text="", icon="NONE", **_more):
            op = SimpleNamespace(idname=idname, text=text)
            drawn.append(op)
            return op

        def __getattr__(self, name):
            if name == "panel":
                return lambda *a, **k: (Lay(), Lay())
            return lambda *a, **k: Lay()

    lists._draw_options(Lay(), bpy.context, "hardscape")
    [op] = [d for d in drawn if getattr(d, "field", "") == "Assembly"]
    assert (op.idname, op.key, op.value) == ("ridge.pick_choice", "hardscape", list_ops.PICK_ASK)
    # 0.105.39 (Fen 261223: the pulldown showed a dash and no assembly): its menu is drawn from the list and field
    # the button carries, each row a button with its value
    rows = list_ops.choice_rows("hardscape", "Assembly")
    assert (walk.GlobalId, "Test walk", False) in rows and rows[0] == (lists.NO_CHOICE, rows[0][1], True)
    drawn.clear()
    assert list_ops.draw_choices(Lay(), "hardscape", "Assembly") == len(rows)
    assert [(d.key, d.field, d.value, d.text) for d in drawn if d.text == "Test walk"] == [
        ("hardscape", "Assembly", walk.GlobalId, "Test walk")]  # fmt: skip
    assert bpy.ops.ridge.pick_choice(key="hardscape", field="Assembly") == {"CANCELLED"}  # (no window: not chosen)
    # chosen, and its own layers again
    assert bpy.ops.ridge.pick_choice(key="hardscape", field="Assembly", value=walk.GlobalId) == {"FINISHED"}
    hid = lists.current("hardscape")
    assert assemblies.of(s.project.model.by_guid(hid)).GlobalId == walk.GlobalId
    assert bpy.ops.ridge.pick_choice(key="hardscape", field="Assembly", value=lists.NO_CHOICE) == {"FINISHED"}
    assert assemblies.of(s.project.model.by_guid(lists.current("hardscape"))) is None
