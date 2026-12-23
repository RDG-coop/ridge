"""Clearing in Blender (0.31, Fen 261205: "make it a new main panel under planting areas"): a closed curve
drawn round the area, then +; the plants of the types ticked inside are removed from its phase on."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_clearing_from_a_curve_removes_the_trees_inside(opened):  # noqa: F811
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import panel, phases, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = s.scale
    oak = plants.add_species(s.project, "Quercus alba", "White oak")
    plants.set_plant_type(s.project, oak, "Tree")
    g = GradeSampler(s.project, s.sid)
    inside = plants.place_plant(s.project, oak, -40.0, -40.0, g, sid=states.BASE)
    outside = plants.place_plant(s.project, oak, 60.0, 60.0, g, sid=states.BASE)
    s.build_view()
    assert ui.RIDGE_PT_clearing.bl_label == panel.section("clearing").title
    cu = bpy.data.curves.new("Woods", "CURVE")
    sp = cu.splines.new("POLY")
    sp.points.add(3)
    for k, (x, y) in enumerate([(-60, -60), (-20, -60), (-20, -20), (-60, -20)]):
        sp.points[k].co = (x * sc, y * sc, 0.0, 1.0)
    sp.use_cyclic_u = True
    obj = bpy.data.objects.new("Woods", cu)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.ridge.add_clearing() == {"FINISHED"}
    guid = lists.current("clearing")
    assert [it.name for it in lists.items("clearing")] == ["Woods"]
    pid = phases.phase_of_state(s.project, s.sid)
    # (0.105.15, Fen 261222: "it shouldn't do any actual clearing operations until I hit refresh")
    assert plants.status_in(s.project, inside, pid) != "Remove"
    assert inside.GlobalId in {o.get("ridge_guid") for o in s.plant_objects()}
    s.refresh()
    assert plants.status_in(s.project, inside, pid) == "Remove"
    assert plants.status_in(s.project, outside, pid) != "Remove"
    drawn = {o.get("ridge_guid") for o in s.plant_objects()}  # (0.102.0: cleared in this phase, gone in it)
    assert inside.GlobalId not in drawn and outside.GlobalId in drawn
    assert [o for o in bpy.data.objects if o.get("ridge_kind") == "clearing_outline"]
    assert not s.pending_edits()  # (its outline is display only)
    lists.set_option("clearing", guid, "ClearTree", False)
    s.refresh()
    assert plants.status_in(s.project, inside, pid) != "Remove"
    assert inside.GlobalId in {o.get("ridge_guid") for o in s.plant_objects()}
    lists.select("clearing", guid)
    assert bpy.ops.ridge.list_remove(key="clearing") == {"FINISHED"}
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == "clearing_outline"]


def test_the_plus_offers_the_two_ways_qgis_does(opened):  # noqa: F811
    """0.105.15 (Fen 261222: "clearings should be able to be drawn (point by point for irregular polygon, not
    square), and also be able to select a layer existing"; "all programs should have the exact same features"):
    Draw its outline (corner by corner) and Over the selected shape, as the list's own two ways; a solar clearing's
    limit of clearing is drawn round it and the trees it cuts, never an edit."""
    import json

    import pytest
    import shapely

    from ridge_blender import display, draw_tool, view
    from ridge_blender.ridge_core import clearing, listkinds, panel

    s = opened
    # (0.105.23: and from the faces selected, a roof's; QGIS has no faces to pick)
    assert listkinds.Clearings.adds == ("clearing_draw", "clearing_outline", "clearing_from_faces",
                                        "clearing_hardscape")  # fmt: skip
    assert all(panel.LABELS[how] for how in listkinds.Clearings.adds)
    bpy.context.view_layer.objects.active = None
    before = len(clearing.all_clearings(s.project))
    with pytest.raises(RuntimeError, match="Select a closed curve"):
        bpy.ops.ridge.add_clearing(how="clearing_outline")
    assert len(clearing.all_clearings(s.project)) == before
    # drawn corner by corner: five corners, as drawn
    draw_tool.commit(bpy.context, "CLEARING", [(-80.0, -90.0), (-20.0, -90.0), (-10.0, -60.0), (-20.0, -30.0),
                                               (-80.0, -30.0)], True)  # fmt: skip
    el = clearing.all_clearings(s.project)[-1]
    assert len(clearing.outline(el).exterior.coords) - 1 == 5
    # its limit of clearing, once it is Solar and cuts a tree outside itself
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT]
    clearing.set_kind(s.project, el, clearing.KIND_SOLAR)
    found = [{"key": "cloud:C:7", "name": "Tree 7", "hours": 1.0, "xy": [-50.0, -130.0]}]
    s.project.set_pset(el, clearing.PSET, {"Found": json.dumps(found), "Cut": json.dumps(["cloud:C:7"])})
    clearing._CACHE.clear()
    s.build_view()
    (lim,) = [o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT]
    assert (
        lim.hide_select and lim.get("ridge_guid") == el.GlobalId and display.CLEARING_LIMIT not in view.ELEMENT_KINDS
    )
    # 0.105.19 (Fen 261222: "make the rails grease pencils and put their settings under the interface line settings ...
    # about 5x as big line weight"): its weight is Interface › Lines', in front of the trees
    from ridge_blender import linestyle

    assert lim.show_in_front and linestyle._SOURCE[lim.name][4] == 5.0
    row = next(r for r in bpy.context.window_manager.ridge_line_weights if r.key == "clearing_limit")
    row.weight = 2.0
    assert linestyle._SOURCE[lim.name][4] == 2.0
    row.weight = 5.0
    ys = [v.co.y / s.scale for v in lim.data.vertices]
    assert min(ys) < -130.0 and shapely.box(-80, -90, -20, -30).area > 0
    assert not s.pending_edits()
    s.clearings.remove_clearing(el.GlobalId)
    s.build_view()
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LIMIT]


def test_a_clearings_switch_eye_and_arrows_by_design_state(opened):  # noqa: F811
    """0.105.17 (Fen 261222: "turn their process on and off and their eye on and off independently, like terrain
    operations"; "up and down arrows"; "design state specific"): the row's eye hides what is drawn for it, the arrows
    move it, its switch stops it clearing (at Refresh), and an iteration has its own."""
    import shapely

    from ridge_blender import display, lists, view
    from ridge_blender.ridge_core import clearing, states

    s = opened
    a = s.clearings.add_clearing(shapely.box(-60, -50, -40, -30), "First")
    b = s.clearings.add_clearing(shapely.box(40, 30, 60, 50), "Second")
    s.build_view()
    lists.sync_list("clearing")
    assert [it.name for it in lists.items("clearing")] == ["First", "Second"]
    assert display.clearing_object(a) is not None and display.clearing_object(b) is not None
    # (0.105.17: each outline also a styled line, as the rail preview's are; drawn, never an edit)
    styled = {o.get("ridge_guid") for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LINE}
    assert styled == {a, b} and display.CLEARING_LINE not in view.ELEMENT_KINDS
    lists.set_shown("clearing", a, False)  # (its eye: its outline gone from the view, the clearing itself kept)
    assert display.clearing_object(a) is None and display.clearing_object(b) is not None
    assert {o.get("ridge_guid") for o in bpy.data.objects if o.get("ridge_kind") == display.CLEARING_LINE} == {b}
    assert not lists.shown("clearing", a) and lists.shown("clearing", b)
    lists.set_shown("clearing", a, True)
    assert display.clearing_object(a) is not None
    lists.select("clearing", b)
    assert bpy.ops.ridge.list_move(key="clearing", step=-1) == {"FINISHED"}
    assert [it.name for it in lists.items("clearing")] == ["Second", "First"]
    lists.set_option("clearing", a, "SwitchedOn", False)
    assert not clearing.enabled(s.project, s.project.model.by_guid(a))
    # (0.105.18, Fen 261222: "Switch as checkbox in the row"): the row's own checkbox is the same switch
    lists.sync_list("clearing")
    row = next(r for r in bpy.context.window_manager.ridge_list_clearing if r.ident == a)
    assert row.has_check and not row.on
    row.on = True
    assert clearing.enabled(s.project, s.project.model.by_guid(a))
    row.on = False
    assert not clearing.enabled(s.project, s.project.model.by_guid(a))
    assert next(it for it in lists.items("clearing") if it.id == a).note.startswith("Off")
    it1 = states.create_state(s.project, "Iteration 1", s.sid)
    base = s.sid
    s.sid = it1
    lists.sync_list("clearing")
    assert [it.name for it in lists.items("clearing")] == ["Second", "First"]
    s.clearings.remove_clearing(b)
    lists.sync_list("clearing")
    assert [it.name for it in lists.items("clearing")] == ["First"]
    s.sid = base
    lists.sync_list("clearing")
    assert [it.name for it in lists.items("clearing")] == ["Second", "First"]
    for g in (a, b):
        s.clearings.remove_clearing(g)
    s.build_view()
