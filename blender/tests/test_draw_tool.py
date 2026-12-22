"""Drawing with dimensions in Blender (0.17, Fen 261124): what is drawn goes where it should (a Pad
into the Areas object, an Alignment into the Alignments object, a curve as its own object), its sides as
typed; the menus offer it. (The modal tool needs a window; its logic is ridge_core.dimensions.)"""

from types import SimpleNamespace

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_drawn_shapes_go_where_they_should(opened):  # noqa: F811
    from ridge_blender import draw_tool
    from ridge_blender.ridge_core import dimensions as dims

    s = opened
    sc = s.scale
    d = dims.DimInput(dims.RECT)
    d.cursor = (-40.0, -40.0)
    d.click()
    for ch in "30":
        d.type(ch)
    d.tab()
    for ch in "20":
        d.type(ch)
    d.cursor = (0.0, 0.0)
    d.click()
    from ridge_blender.ridge_core import grading

    n = len(s.operation_items())
    msg = draw_tool.commit(bpy.context, "AREA", d.finished_points(), True)
    assert msg.startswith("Pad drawn (30.00 × 20.00 ft)")
    # in the IFC and the Operations list at once (Fen 261130: only after a Refresh)
    pads = grading.elements(s.project, grading.AREA, s.sid)
    assert len(s.operation_items()) == n + 1
    rows = [r.ident for r in bpy.context.window_manager.ridge_list_operations]
    assert s.operation_items()[-1].id in rows
    co = np.array(shapely_coords(pads, s))
    assert any(np.allclose(sorted(map(tuple, np.round(c, 3))), sorted([(-40, -40), (-10, -40), (-10, -20), (-40, -20)]))
               for c in co)  # fmt: skip
    bpy.ops.ridge.refresh()
    assert len(grading.elements(s.project, grading.AREA, s.sid)) >= 1
    msg = draw_tool.commit(bpy.context, "LINEAR", [(0.0, 0.0), (25.0, 0.0), (25.0, 10.0)], False)
    assert "Alignment drawn" in msg and "in Operations" in msg
    assert len(s.operation_items()) == n + 2
    msg = draw_tool.commit(bpy.context, "CURVE", [(5.0, 5.0), (15.0, 5.0), (15.0, 15.0)], True)
    assert bpy.context.active_object.type == "CURVE" and "Planting Area" in msg
    assert hasattr(bpy.ops.ridge, "draw_dims") and hasattr(bpy.types, "RIDGE_MT_draw_dims")


def test_plus_adds_a_plant_at_the_3d_cursor(opened):  # noqa: F811
    """Fen 261125: + in the plant list: a plant kind (name, type), one placed at the 3D cursor."""
    from ridge_blender.ridge_core import plants

    s = opened
    bpy.context.scene.cursor.location = (10.0 * s.scale, 12.0 * s.scale, 0.0)
    assert bpy.ops.ridge.add_plant_kind(name="Cornus sericea", ptype="Shrub") == {"FINISHED"}
    t = plants.species_types(s.project)["Cornus sericea"]
    assert plants.plant_type(t) == "Shrub"
    obj = bpy.context.active_object
    assert obj.get("ridge_kind") == "plant" and abs(obj.location.x / s.scale - 10.0) < 1e-3


def test_a_drawn_planting_area_and_hardscape_go_into_their_lists(opened):  # noqa: F811
    """Fen 261125: "when I add a planting area by drawing one, it doesnt come up in the list. Also …
    the option of drawing a custom polygon, that would close at the end"."""
    from ridge_blender import draw_tool, lists

    s = opened
    msg = draw_tool.commit(bpy.context, "PLANTING", [(-30.0, -30.0), (-10.0, -30.0), (-15.0, -15.0)], True)
    assert "Planting Area drawn" in msg
    [it] = lists.items("planting_areas")
    assert lists.current("planting_areas") == it.id
    msg = draw_tool.commit(bpy.context, "HARDSCAPE", [(5.0, 5.0), (25.0, 5.0), (25.0, 15.0), (5.0, 15.0)], True)
    assert "hardscape drawn" in msg and len(lists.items("hardscape")) == 1


def shapely_coords(els, s):
    """Each Area's outline corners (local x, y), from the IFC."""
    from ridge_blender.ridge_core import grading

    pts = grading.display_points(s.project, els, s.sid)
    return [np.asarray(v)[:, :2] for v in pts.values()]


def test_cut_and_fill_by_elevations_plus_draws_its_area_from_three_points(opened):  # noqa: F811
    """Fen 261204: "when I hit the + to make a new, can it have two options, select a layer, or draw
    on map ... it would use the 'rectangle from 3 points (distance)' option, so it can be at an angle"."""
    import shapely
    from test_blender import _Layout

    from ridge_blender import draw_tool, lists
    from ridge_blender.ridge_core import dimensions as dims
    from ridge_blender.ridge_core import panel
    from ridge_blender.ridge_core.analysis import AnalysisDefinition

    s = opened
    log = []
    lists.RIDGE_MT_add_analysis.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    assert [x[1] for x in log if x[0] == "operator"] == ["ridge.add_analysis", "ridge.draw_dims"]
    assert (panel.LABELS["analysis_from_layer"], panel.LABELS["analysis_draw"]) == ("Select a layer…", "Draw on map")
    assert "analyses" not in lists.ADD  # (the + is the menu now, not the dialog straight away)
    d = dims.DimInput(draw_tool.SHAPE_OF["RECT3"])  # what the tool's three clicks give
    for cursor in ((0.0, 0.0), (30.0, 40.0), (-32.0, 24.0)):
        d.cursor = cursor
        done = d.click()
    assert done
    n = len(lists.items("analyses"))
    msg = draw_tool.commit(bpy.context, "ANALYSIS", d.finished_points(), True)
    assert "added: Run analysis" in msg and len(lists.items("analyses")) == n + 1
    guid = lists.current("analyses")
    area = AnalysisDefinition.get(s.project, guid).area
    assert area.area == pytest.approx(2000.0, rel=1e-6) and area.envelope.area > 3000  # at an angle
    assert shapely.equals_exact(area.minimum_rotated_rectangle.normalize(), area.normalize(), 1e-6)


def test_a_retaining_wall_is_drawn_in_the_view_where_the_mouse_meets_the_terrain(opened, monkeypatch):  # noqa: F811
    """0.56.4 (Fen 261213: "In blender when I make a new retaining wall, I dont like relying on the 3d cursor, would
    prefer to draw it in the viewport with the location hitting exactly where the cursor hits the terrain"). The +
    menu's Retaining wall (and Area, and Alignment) start the drawing tool in the 3D View; what is drawn is a wall in
    Operations at once. A ray through a plant or anything else on the ground goes on to the terrain under it."""
    from ridge_blender import draw_tool, lists
    from ridge_blender.ridge_core import grading, wallop

    s = opened
    # from the menu (invoked) in a 3D View: the drawing tool, as a wall
    started = []
    monkeypatch.setattr(
        lists, "_start_drawing", lambda into, shape: started.append((into, shape)) or {"RUNNING_MODAL"}
    )
    view3d = SimpleNamespace(type="VIEW_3D")
    for op, into, shape in ((lists.RIDGE_OT_add_wall, "WALL", "LINE"), (lists.RIDGE_OT_add_linear, "LINEAR", "LINE"),
                            (lists.RIDGE_OT_add_area, "AREA", "RECT")):  # fmt: skip
        started.clear()
        assert op.invoke(SimpleNamespace(), SimpleNamespace(area=view3d), None) == {"RUNNING_MODAL"}
        assert started == [(into, shape)]
    assert s.alignments.pending_walls == 0  # (nothing made until it is drawn)
    # what the tool makes when it is finished: a wall, in Operations straight away
    n = len(s.operation_items())
    msg = draw_tool.commit(bpy.context, "WALL", [(-1.0, -20.0), (0.5, 0.0), (-1.0, 20.0)], False)
    assert "Retaining wall drawn" in msg and len(s.operation_items()) == n + 1
    walls = [e for e in grading.elements(s.project, grading.LINEAR, s.sid) if wallop.is_wall(e)]
    assert len(walls) == 1 and s.alignments.pending_walls == 0
    # the ray goes through what stands on the ground to the terrain
    terrain = next(o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:"))
    plant = bpy.data.objects.new("a tree", None)
    plant["ridge_kind"] = "plant"
    try:
        assert draw_tool._is_ground(terrain) and not draw_tool._is_ground(plant)
    finally:
        bpy.data.objects.remove(plant)  # (0.58.0: left behind, a later test took it for a real plant)
