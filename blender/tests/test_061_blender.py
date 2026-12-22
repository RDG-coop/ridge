"""0.61.0 in Blender."""

import json

import bpy
import numpy as np
import pytest
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _area(s):
    from ridge_blender.ridge_core import grading

    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    el = grading.add_area(s.project, shapely.box(-20, -20, 20, 20), z, sid=s.sid)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    return el.GlobalId, z


def test_add_a_spot_and_draw_a_break_line_go_straight_into_the_area(opened):  # noqa: F811
    """0.61.0 (Fen 261214: "When I hit the button in Blender is says I can draw, but nothing is setup to draw"): the
    Area's Add a spot and Draw a break line ask how high above the Area, then place what is clicked or drawn straight
    into it; Refresh grades it, a foot above the Area where asked."""
    from ridge_blender import draw_tool
    from ridge_blender.ridge_core import areatin

    s = opened
    guid, z = _area(s)
    pts = json.dumps([[0.0, 0.0]])
    assert bpy.ops.ridge.area_inside_draw(area=guid, what="SPOT", above=1.0, points=pts) == {"FINISHED"}
    # a break line, as the drawing tool finishes it
    draw_tool.INSIDE.update(area=guid, above=0.5)
    said = draw_tool.commit(bpy.context, "AREA_BREAK", [(-10.0, 10.0), (10.0, 10.0)], False)
    assert "Break line drawn inside the Area" in said
    ins = areatin.inputs(s.project, s.project.model.by_guid(guid), s.sid)
    assert sorted(e.ObjectType for e in ins) == ["Ridge break", "Ridge spot elevation"]
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    at = s.grade().sample(np.array([[0.0, 0.0], [0.0, 10.0]]))
    assert at == pytest.approx([z + 1.0, z + 0.5], abs=0.05)
    # its Inside collection shows them, nothing counted as an edit
    col = next(c for c in bpy.data.collections if c.get("ridge_tin") == guid)
    kinds = sorted(o.get("ridge_kind") for o in col.objects)
    assert kinds == ["tin_break", "tin_spots"]
    assert not s.pending_edits()


def test_the_areas_buttons_are_add_a_spot_and_draw_a_break_line(opened):  # noqa: F811
    """0.61.0: the Area's options show the two buttons (each its own drawing), not 0.59.0's one."""
    from ridge_blender.ridge_core import kinds, states

    s = opened
    guid, _z = _area(s)
    el = s.project.model.by_guid(guid)
    v = type("V", (), {"fields": [], "lines": [], "buttons": [], "sublist": None})()
    kinds.REGISTRY.operation(el).options(s.project, el, states.BASE, v)
    keys = [k for k, _label in v.buttons]
    # (0.68.0, Fen 261215: in a list of their own under the Area, its + adding a spot or drawing a break line)
    assert v.sublist == "inside_list" and "area_inside" not in keys and "area_spot" not in keys


def test_a_save_elsewhere_shows_the_bar_with_reload(opened, tmp_path):  # noqa: F811
    """0.61.0 (Fen 261214: "In QGIS, when Ive saved in another file, it automatically throws a nice warning at the top
    ... giving me the option to reload. It would be nice if there was something comparable in Blender"): the IFC
    saved by something else is noticed within seconds; the bar offers Reload and Keep working; Keep working puts it
    away until the file changes again; Ridge's own Save never shows it."""
    import ifcopenshell
    import ridge_blender
    from ridge_blender import ui

    s = opened
    s.ifc_dirty = True
    bpy.ops.ridge.save()
    ridge_blender._disk_loop()
    assert ui.DISK_CHANGED[0] is False  # (its own save)
    path = str(s.project.path)
    other = ifcopenshell.open(path)  # (QGIS's save, as far as the file can tell)
    other.by_type("IfcProject")[0].Description = "saved in QGIS"
    other.write(path)
    ridge_blender._disk_loop()
    assert ui.DISK_CHANGED[0] is True
    assert bpy.ops.ridge.disk_keep() == {"FINISHED"}
    ridge_blender._disk_loop()
    assert ui.DISK_CHANGED[0] is False
    other.by_type("IfcProject")[0].Description = "saved in QGIS again"
    other.write(path)
    ridge_blender._disk_loop()
    assert ui.DISK_CHANGED[0] is True
    assert bpy.ops.ridge.reload("EXEC_DEFAULT") == {"FINISHED"}
    ridge_blender._disk_loop()
    assert ui.DISK_CHANGED[0] is False
    assert s.project.ifc_project.Description == "saved in QGIS again"


def test_the_section_outline_steps_down_at_the_pavings_edge(addon):  # noqa: F811
    """0.61.0 (Fen 261214: "when the sections cut, the lines dont hug the actual features properly, see how the
    section cut from the pickleball court goes out at a strange angle"): the ground's edge at the paving and the
    paving's bottom corner lie one over the other along the cut; both are kept, a step straight down, instead of
    one line from the ground to the bottom corner."""
    from ridge_blender import section_solid

    along = np.array([1.0, 0.0, 0.0])
    ground = [(0.0, 0.0, 10.0), (1.0, 0.0, 10.0), (1.0, 0.0, 10.0), (2.0, 0.0, 10.0)]  # (the ground to the edge)
    under = [(2.0, 0.0, 9.5), (3.0, 0.0, 9.5)]  # (under the paving: its bottom)
    got = section_solid._stepped(np.array(ground + under), along, 1e-6)
    assert got[:, [0, 2]].tolist() == [[0, 10], [1, 10], [2, 10], [2, 9.5], [3, 9.5]]


def test_the_terrains_edge_along_paving_never_stands_above_its_top(opened):  # noqa: F811
    """0.62.0 (Fen 261214: "we have some weird grading residue showing up", by the court beside the wall): along the
    paving the terrain's edge took the nearest ground outside it, and beside a wall that was the wall's high side:
    on Site A the edge stood up to 0.55 ft above the court's top. Now it never rises above the paving's top."""
    import numpy as np
    from ridge_blender import hardscape_view
    from ridge_blender.ridge_core.background import MeshHeights

    pts = np.array([[0, 0, 10.0], [10, 0, 10.0], [0, 10, 10.0], [10, 10, 10.0], [5, 5, 10.0],
                    [12, 5, 12.0], [-2, 5, 9.0]])  # fmt: skip
    cut = shapely.box(2, 2, 8, 8)
    # the paving's top a foot under the ground at x = 12 (a wall's high side just past it)
    top = MeshHeights(
        np.array([[2, 2, 10.5], [8, 2, 10.5], [8, 8, 10.5], [2, 8, 10.5]]), np.array([[0, 1, 2], [0, 2, 3]])
    )
    edge = hardscape_view._Outside(pts, cut, top)(np.array([[8.0, 5.0], [2.0, 5.0]]))
    assert edge[0] <= 10.5 and edge[0] == pytest.approx(10.49)  # (held under the paving's top)
    assert edge[1] == pytest.approx(9.0)  # (lower ground outside: taken as it is)
