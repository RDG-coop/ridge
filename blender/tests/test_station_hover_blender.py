"""A station under the mouse (0.43, Fen 261209: "turn the station labels off but if I hover over a station i get the
label for just that station ... if I click that station its settings come up in the Station side panel")."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_stations_label_on_hover_and_its_rows_on_a_click(opened, monkeypatch):  # noqa: F811
    import bpy_extras.view3d_utils as v3d
    from mathutils import Vector

    from ridge_blender import lists, station_hover
    from ridge_blender.ridge_core import grading, stations

    s = opened
    p = s.project
    grading.add_linear(p, np.array([[0, 0, 0], [100, 0, 0], [100, 80, 0.0]]), sid=s.sid, ZMode="project")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    for at, name in ((40.0, "Gate"), (150.0, "Bench")):
        assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="number", station=at, name=name) == {"FINISHED"}
    [el] = [e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag]
    gate, bench = stations.layout(p, el).stations
    s.build_view()
    labs = [q for q in s.station_labels if q.get("station")]
    assert {q["station"] for q in labs} == {gate.key, bench.key} and all(q["guid"] == el.GlobalId for q in labs)
    sc = s.scale
    # seen from straight above, a pixel a foot (the view's projection, as Blender's would give it)
    monkeypatch.setattr(v3d, "location_3d_to_region_2d", lambda _r, _v, xyz: Vector((xyz[0] / sc, xyz[1] / sc)))
    gate_xy = next(q["point"] for q in labs if q["station"] == gate.key)
    mouse = (gate_xy[0] / sc + 5.0, gate_xy[1] / sc - 3.0)
    found = station_hover.nearest(None, None, mouse, s.station_labels)
    assert found == (el.GlobalId, gate.key)
    assert station_hover.nearest(None, None, (mouse[0] + 30, mouse[1] + 30), s.station_labels) is None
    # hovered: with Station Labels off, only its label is drawn
    s.alignments.set_station_labels(False)
    assert station_hover.set_hover(found) and not station_hover.set_hover(found)  # (changed once)
    shown = [q for q in s.station_labels if station_hover.is_hovered(q)]
    assert len(shown) == 1 and "Gate" in shown[0]["text"]
    # clicked: picked in the Stations list, its rows in the panel
    wm.ridge_list_operations_index = -1
    assert station_hover.pick(found)
    assert lists.current("stations") == gate.key and wm.ridge_options_stations.name == "Gate"
    station_hover.set_hover(None)
    assert not [q for q in s.station_labels if station_hover.is_hovered(q)]
    s.alignments.set_station_labels(True)
    # the watcher is an operator of Ridge's own, never in Blender's way
    assert hasattr(bpy.types, "RIDGE_OT_station_watch")


def test_a_station_anywhere_along_its_line_and_esc_leaves_the_pop_up(opened, monkeypatch):  # noqa: F811
    """Fen 261210: hover and the "?" pop-up anywhere along a station's line; Esc leaves the pop-up menu."""
    from types import SimpleNamespace

    import bpy_extras.view3d_utils as v3d
    from mathutils import Vector

    from ridge_blender import hud_view, lists, station_hover
    from ridge_blender.ridge_core import grading

    s = opened
    p = s.project
    grading.add_linear(p, np.array([[0, 0, 0], [100, 0, 0.0]]), sid=s.sid, ZMode="project")
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    tag = next(r.tag for r in wm.ridge_list_operations if r.kind == "Linear")
    wm.ridge_list_operations_index = next(n for n, r in enumerate(wm.ridge_list_operations) if r.tag == tag)
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="number", station=40.0, name="Gate") == {"FINISHED"}
    s.build_view()
    [q] = [q for q in s.station_labels if q.get("station")]
    assert q.get("ends") and len(q["ends"]) == 2
    sc = s.scale
    monkeypatch.setattr(v3d, "location_3d_to_region_2d", lambda _r, _v, xyz: Vector((xyz[0] / sc, xyz[1] / sc)))
    a, b = q["ends"]
    far = ((a[0] + 0.9 * (b[0] - a[0])) / sc, (a[1] + 0.9 * (b[1] - a[1])) / sc)
    assert abs(far[1] - q["point"][1] / sc) > 2.0  # (well off its point on the Alignment)
    found = station_hover.nearest(None, None, far, s.station_labels)
    assert found is not None and found[1] == q["station"]
    ctx = SimpleNamespace(region=object(), region_data=object(), active_object=None)
    t = hud_view.target_at(ctx, far)
    assert t is not None and t.key == "stations" and "Gate" in t.title
    # Esc leaves the pop-up menu
    wm.ridge_hud_on = True
    op = SimpleNamespace(report=lambda *a: None)
    ev = SimpleNamespace(type="ESC", value="PRESS")
    res = hud_view.RIDGE_OT_hud_watch.modal(op, SimpleNamespace(window_manager=wm), ev)
    assert "FINISHED" in res and not wm.ridge_hud_on


def test_the_rail_preview_and_the_alignment_in_fens_colours_in_blender(opened):  # noqa: F811
    """Fen 261210: base rails solid red and heavier, the Alignment black (the same looks QGIS draws:
    ridge_core.linework). 0.44 (Fen 261210): the daylight line solid orange; the rail preview only the base and
    daylight rails; the Alignment as drawn solid black and as graded (corners rounded) dotted black, over the view."""
    from ridge_blender import display, labels
    from ridge_blender.ridge_core import grading

    s = opened
    base, wb, db = labels._look("rail_base")
    day, wd, dd = labels._look("rail_daylight")
    al, wa, da = labels._look("alignment")
    gr, wg, dg = labels._look("alignment_graded")
    assert base[0] > 0.8 and base[1] < 0.2 and db is None and wb > wd
    assert day[0] > 0.9 and 0.4 < day[1] < 0.7 and dd is None
    assert al[:3] == (0.0, 0.0, 0.0) and da is None and gr[:3] == (0.0, 0.0, 0.0) and dg and wg < wa
    assert "Armature" not in display.RAIL_COLOURS
    pieces = labels._dashed([np.array([[0.0, 0, 0], [10.0, 0, 0]])], dg)
    assert len(pieces) > 3  # (dotted)
    el = grading.add_linear(s.project, np.array([[0, 0, 0], [60, 0, 0], [60, 50, 0.0]]), ZMode="project", Fillet=15.0)
    s.ifc_dirty = True
    s.build_view()
    assert len(s.graded_lines) == len(grading.elements(s.project, grading.LINEAR, s.sid))
    line = s.graded_lines[-1] / s.scale
    assert np.hypot(*np.diff(line[:, :2], axis=0).T).sum() < 110.0 - 0.5  # the corner rounded
    assert not [
        o for o in bpy.data.objects if o.get("ridge_kind") == "rail_preview" and o.get("ridge_rail") == "Armature"
    ]
    assert el is not None
