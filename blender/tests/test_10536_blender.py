"""0.105.36 in Blender: Views' Spot elevations (was Labels), Dimensions and Leaders."""

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_dimensions_and_leaders_are_drawn_over_the_view_and_follow_their_switches(opened):  # noqa: F811
    """Fen 261223: "can you make CAD style dimensions ... click a first point and second point (at any angle) and
    it gives you a dimensions line"; "Leaders - CAD style text labels with leader lines"; "allow the text size to
    be changed, and the units"."""
    from ridge_blender import labels, lists, switches, ui
    from ridge_blender.ridge_core import panel

    s = opened
    sc = s.scale
    assert ui.RIDGE_PT_labels.bl_label == "Spot elevations"
    assert ui.RIDGE_PT_dimensions.bl_label == "Dimensions" and ui.RIDGE_PT_leaders.bl_label == "Leaders"
    assert panel.SHOW_SWITCHES["dimensions"] == ("dimensions",) and panel.SHOW_SWITCHES["leaders"] == ("leaders",)
    assert labels.note_marks() == ([], [], [])
    # placed as the click tool does: its points, and how near a click snaps
    tol = lists.note_snap_tolerance(None)
    guid = s.kept_add(
        "dimensions", "dimension_click", {"points": [(10.0, 10.0), (40.0, 50.0), (4.0, 20.0)], "tol": tol}
    )
    lists._notes_redraw("dimensions")
    (row,) = lists.items("dimensions")
    assert row.name == "Dimension 1" and row.info == "50.00'"
    lines, fills, texts = labels.note_marks()
    assert len(lines) == 3 and len(fills) == 2 and len(texts) == 1
    text, xyz, angle, align, height = texts[0]
    assert text == "50.00'" and align == "centre" and angle == pytest.approx(np.arctan2(40.0, 30.0))
    assert height == pytest.approx(1.5 * sc)  # (its text 1.5 ft high on the ground)
    assert np.linalg.norm(lines[0][1] - lines[0][0]) == pytest.approx(50.0 * sc)
    assert all(abs(ln[:, 2] - xyz[2]).max() < 1e-9 for ln in lines)  # (all at the ground's height under it)
    # its options, set through the list as the panel does
    lists.select("dimensions", guid)
    lists._app("dimensions").set_option("dimensions", guid, "DimUnits", "ft_in")
    lists._app("dimensions").set_option("dimensions", guid, "NoteSize", 3.0)
    assert labels.note_marks()[2][0][0] == "50'-0\"" and labels.note_marks()[2][0][4] == pytest.approx(3.0 * sc)
    # a leader
    lead = s.kept_add("leaders", "leader_click", {"points": [(20.0, 20.0), (30.0, 28.0)], "tol": tol})
    lists._app("leaders").set_option("leaders", lead, "LeaderText", "Stone terrace")
    lines, fills, texts = labels.note_marks()
    assert len(texts) == 2 and ("Stone terrace", "left") in {(t[0], t[3]) for t in texts}
    # each section's own switch
    setattr(bpy.context.scene, switches.prop("dimensions"), False)
    assert [t[0] for t in labels.note_marks()[2]] == ["Stone terrace"]
    setattr(bpy.context.scene, switches.prop("leaders"), False)
    assert labels.note_marks() == ([], [], [])
    setattr(bpy.context.scene, switches.prop("dimensions"), True)
    setattr(bpy.context.scene, switches.prop("leaders"), True)
    # Make free and removal through the list's own operators
    lists.select("leaders", lead)
    assert bpy.ops.ridge.list_action(key="leaders", action="note_free") == {"FINISHED"}
    s.kept_remove("dimensions", guid)
    lists._app("dimensions").after_remove("dimensions", guid)
    assert lists.items("dimensions") == [] and len(labels.note_marks()[2]) == 1
    # nothing of it is an object but its line (0.105.45: to be clicked and moved), and nothing is pending
    assert [o.name for o in bpy.data.objects if "imension" in o.name or "eader" in o.name] == ["Leader 1 line"]
    assert not s.pending_edits()
    # saved and opened again: still there
    assert bpy.ops.ridge.save() == {"FINISHED"}
    s.build_view()
    assert [t[0] for t in labels.note_marks()[2]] == ["Stone terrace"]


def _event(kind, value="PRESS", x=50, y=50):
    from types import SimpleNamespace

    return SimpleNamespace(type=kind, value=value, mouse_x=x, mouse_y=y)


def test_a_dimension_and_a_leader_placed_by_clicks_on_the_terrain(opened, monkeypatch):  # noqa: F811
    """The + of each list: a dimension is its first point, its second, then where its line goes (Enter instead of
    the third click: the usual offset); a leader its point, then its text's place. It keeps placing until Esc; a
    click near a vertex of an Area snaps to it; Place again clicks one's points again and ends."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import lists
    from ridge_blender.ridge_core import annotate, grading

    s = opened
    sc = s.scale
    log = []
    lists.RIDGE_MT_add_dimension.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    lists.RIDGE_MT_add_leader.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    assert [x[1] for x in log if x[0] == "operator"] == ["ridge.note_click", "ridge.note_click"]
    pad = next(el for el in grading.elements(s.project, sid=s.sid) if grading.kind_of(el) == grading.AREA)
    corner = [float(v) for v in grading.params(pad)["points"][0][:2]]
    cx, cy = corner
    clicks = [(cx + 0.3, cy - 0.2), (cx + 30.0, cy + 40.0), (cx - 6.0, cy + 10.0), (cx + 5.0, cy + 5.0),
              (cx + 9.0, cy + 12.0)]  # fmt: skip
    where = iter(clicks)
    monkeypatch.setattr(lists, "_spot_ground", lambda ctx, r, rv, mouse: (*(q * sc for q in next(where)), 0.0))
    region = SimpleNamespace(x=0, y=0, width=800, height=600)
    said = []
    area = SimpleNamespace(header_text_set=said.append, tag_redraw=lambda: None)
    ctx = SimpleNamespace(area=area, window=SimpleNamespace(cursor_modal_restore=lambda: None))
    cls = lists.RIDGE_OT_note_click

    def tool(kind, again=""):
        op = SimpleNamespace(_region=region, _rv3d=None, placed=0, points=[], kind=kind, again=again,
                             report=lambda *a: None, STEPS=cls.STEPS)  # fmt: skip
        op._end = lambda c: cls._end(op, c)
        op._say = lambda c: cls._say(op, c)
        op._make = lambda c: cls._make(op, c)
        modal = getattr(cls.modal, "__wrapped__", cls.modal)
        return op, (lambda e: modal(op, ctx, e))

    op, modal = tool("dimension")
    assert modal(_event("MOUSEMOVE", "NOTHING")) == {"PASS_THROUGH"}
    assert "PASS_THROUGH" in modal(_event("LEFTMOUSE", x=900))  # (in the sidebar: Blender's click)
    op, modal = tool("dimension")  # (0.105.39: that click ended the tool: started again)
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"} and "second point" in said[-1]
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"} and "where its line goes" in said[-1]
    assert lists._items_raw("dimensions") == []  # (not yet: its line's place is still to click)
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"} and "first point" in said[-1]  # (it keeps placing)
    (row,) = lists._items_raw("dimensions")
    prm = annotate.Note.get(s.project, row.id).params
    assert prm["a"]["tied"] == "vertex" and prm["b"]["tied"] == "free" and row.info and not row.error
    assert prm["offset"] == pytest.approx(annotate.offset_from(corner, clicks[1], clicks[2]))
    assert modal(_event("ESC")) == {"FINISHED"} and op.placed == 1
    # a leader, then Place again for the dimension with Enter after two clicks
    op, modal = tool("leader")
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"} and "where its text goes" in said[-1]
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"}
    assert len(lists._items_raw("leaders")) == 1 and modal(_event("RIGHTMOUSE")) == {"FINISHED"}
    where = iter([(corner[0] + 50.0, corner[1]), (corner[0] + 50.0, corner[1] + 20.0)])
    monkeypatch.setattr(lists, "_spot_ground", lambda ctx, r, rv, mouse: (*(q * sc for q in next(where)), 0.0))
    op, modal = tool("dimension", again=row.id)
    assert modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"} and modal(_event("LEFTMOUSE")) == {"RUNNING_MODAL"}
    assert modal(_event("RET")) == {"FINISHED"}
    (row2,) = lists._items_raw("dimensions")
    assert row2.id == row.id and row2.info == "20.00'"
    assert len(s.note_texts["dimension"]) == 1 and len(s.note_texts["leader"]) == 1
