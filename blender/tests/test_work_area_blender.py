"""The work area in Blender (0.43, Fen 261209: "Work area ... under the General tab, below section views, with a
toggle ... Please be very careful building, we had so many issues with the Sections"): display only, through the
stage, its modifier first, everything put back when it is switched off or cleared."""

from types import SimpleNamespace

import bpy
import numpy as np
import pytest
import shapely
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def _terrain(kind_prefix="terrain:"):
    return [o for o in bpy.data.objects if o.type == "MESH" and str(o.get("ridge_kind") or "").startswith(kind_prefix)
            and len(o.data.vertices) > 100]  # fmt: skip


def _evaluated_xy(o):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        mw = o.matrix_world
        return np.array([(mw @ v.co)[:2] for v in me.vertices], float).reshape(-1, 2)
    finally:
        ev.to_mesh_clear()


def test_the_work_area_draws_only_inside_it_and_goes_away_cleanly(opened):  # noqa: F811
    from ridge_blender import stage, ui, work_area
    from ridge_blender.ridge_core import panel
    from ridge_blender.session import SESSION

    scene = bpy.context.scene
    assert "work_area" in panel.TAB_SECTIONS["views"]
    # (0.71.0: Plans beneath Sections, then Work Area)
    assert panel.TAB_SECTIONS["views"].index("work_area") == panel.TAB_SECTIONS["views"].index("sections") + 2
    ters = _terrain()
    assert ters
    t = ters[0]
    before = _evaluated_xy(t)
    sc = SESSION.scale
    lo, hi = before.min(axis=0) / sc, before.max(axis=0) / sc
    mid = (lo + hi) / 2.0
    box = shapely.box(mid[0] - (hi[0] - lo[0]) / 4, mid[1] - (hi[1] - lo[1]) / 4,
                      mid[0] + (hi[0] - lo[0]) / 4, mid[1] + (hi[1] - lo[1]) / 4)  # fmt: skip
    # (an outline drawn in Blender, selected, Set from selected)
    me = bpy.data.meshes.new("Property line")
    me.from_pydata([(x * sc, y * sc, 0.0) for x, y in list(box.exterior.coords)[:-1]], [], [(0, 1, 2, 3)])
    line = bpy.data.objects.new("Property line", me)
    scene.collection.objects.link(line)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    line.select_set(True)
    bpy.context.view_layer.objects.active = line
    assert not scene.ridge_work_area_on
    assert bpy.ops.ridge.work_area_set() == {"FINISHED"}
    assert scene.ridge_work_area_on  # (setting it switches it on)
    assert SESSION.workareas.work_area().area == pytest.approx(box.area, rel=1e-6)
    # 0.44 (Fen 261210: "work area also messes up the geometry of the sides. The side should be a clean cut with soils
    # just like the sections"): the terrain is cut as the section cuts it: a copy sliced on the outline (its points
    # exactly on the edge), the original switched off; the ground's walls stand along the outline
    from ridge_blender import ground_view, section_solid

    assert not [o for o in ters if o.modifiers.get(work_area.GROUP) is not None]
    copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY and o.get(section_solid.SOURCE)
              in {x.name for x in ters}]  # fmt: skip
    assert copies
    for o in ters:  # each tile cut (its copy shown), wholly outside (switched off), or wholly inside (as it is)
        own = _evaluated_xy(o) / sc
        assert o.hide_viewport or shapely.contains_xy(box.buffer(1e-4), own[:, 0], own[:, 1]).all(), o.name
    after = np.vstack([_evaluated_xy(c) for c in copies]) / sc
    assert len(after) and shapely.contains_xy(box.buffer(1e-4), after[:, 0], after[:, 1]).all()
    on_edge = shapely.distance(shapely.points(after), box.exterior) < 1e-4
    assert on_edge.sum() > 4  # (a clean cut: points made on the outline, not the grid's own stepping back from it)
    reg = ground_view.region(SESSION)
    assert reg is not None and reg.symmetric_difference(box.intersection(reg.envelope)).area < 0.01 * box.area
    assert t.data.vertices.__len__() == len(before)  # (the mesh itself unchanged)
    edge = work_area._objects(work_area.EDGE)
    fill = work_area._objects(work_area.FILL)
    assert len(edge) == 1 and len(fill) == 1 and fill[0].hide_viewport
    # (0.58.0, Fen 261213: "the work area shape is down at the XY plane and always shows through the terrain ...
    # would prefer these 2D items down on the XY plan to be not visible")
    assert edge[0].hide_viewport and not edge[0].show_in_front
    # the panel: its switch in the title, the list (0.44), a line saying it; its + offers the three ways
    log = []
    ctx = SimpleNamespace(scene=scene, window_manager=bpy.context.window_manager, region=SimpleNamespace(width=320))
    ui.RIDGE_PT_work_area.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    menu = []
    ui.RIDGE_MT_add_work_area.draw(SimpleNamespace(layout=_Layout(menu)), ctx)
    ops = [x[1] for x in menu if x[0] == "operator"]
    assert ops == ["ridge.work_area_set", "ridge.work_area_draw", "ridge.work_area_property"]
    assert "drawn only inside it" in SESSION.workareas.work_area_said(True)
    # a second pass changes nothing (no outline made again)
    key = edge[0].get(work_area.KEY)
    stage.update(SESSION)
    assert work_area._objects(work_area.EDGE)[0].get(work_area.KEY) == key
    # switched off: everything drawn again, nothing of it left
    scene.ridge_work_area_on = False
    assert not [o for o in ters if o.hide_viewport]
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
    assert not work_area._objects(work_area.EDGE) and not work_area._objects(work_area.FILL)
    assert "off: everything is drawn" in SESSION.workareas.work_area_said(False)
    scene.ridge_work_area_on = True
    assert [o for o in ters if o.hide_viewport]
    assert bpy.ops.ridge.work_area_clear() == {"FINISHED"}
    assert SESSION.workareas.work_area() is None and not [o for o in ters if o.hide_viewport]
    scene.ridge_work_area_on = False


def test_the_work_area_and_a_section_together(opened):  # noqa: F811
    """Fen 261210 (screenshots: "Some odd stuff happens when both section and work area are selected. I think work
    area should process first, then section should process on the work area, to keep it simple. Try those toggles a
    few different ways"): the section cuts within the work area; each switch on and off, in either order, leaves the
    view as the other alone would."""
    from ridge_blender import ground_view, section_solid, stage
    from ridge_blender.session import SESSION

    scene = bpy.context.scene
    xy = np.vstack([_evaluated_xy(t) for t in _terrain()]) / SESSION.scale
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    w, h = hi - lo
    wa = shapely.box(lo[0] + 0.2 * w, lo[1] + 0.2 * h, lo[0] + 0.8 * w, lo[1] + 0.8 * h)
    SESSION.workareas.add_work_area(wa, "Middle")
    guid = SESSION.sections.add_middle_section()
    from ridge_blender import section_view

    section_view.build(SESSION)  # (its line drawn, as the list does)
    stage.settings(SESSION)

    def region():
        stage.update(SESSION)
        return ground_view.region(SESSION)

    def states():
        return (bool(scene.ridge_work_area_on), bool(SESSION.sections.section_cutting))

    whole = region()
    seen = {}
    for order in (("wa", "sec", "wa", "sec"), ("sec", "wa", "sec", "wa"), ("wa", "wa", "sec", "sec")):
        for step in order:
            if step == "wa":
                scene.ridge_work_area_on = not scene.ridge_work_area_on
            else:
                SESSION.sections.section_cutting = "" if SESSION.sections.section_cutting else guid
                SESSION.sections.section_exact = True
            reg = region()
            key = states()
            assert reg is not None and not reg.is_empty, key
            if key[0]:
                assert wa.buffer(0.5).contains(reg), key  # (the section within the work area)
            if key in seen:
                assert reg.symmetric_difference(seen[key]).area < 1e-3 * whole.area, key  # (the same each time)
            seen[key] = reg
            copies = [o for o in bpy.data.objects if o.get("ridge_kind") == section_solid.COPY]
            assert bool(copies) == any(key), key
    assert set(seen) >= {(True, True), (True, False), (False, True)}
    assert seen[(True, True)].area < seen[(True, False)].area and seen[(True, True)].area < seen[(False, True)].area
    scene.ridge_work_area_on = False
    SESSION.sections.section_cutting = ""
    stage.update(SESSION)


def test_nothing_to_make_it_from_is_said(opened):  # noqa: F811
    from ridge_blender.session import SESSION

    me = bpy.data.meshes.new("A line")
    me.from_pydata([(0, 0, 0), (10, 0, 0)], [(0, 1)], [])
    o = bpy.data.objects.new("A line", me)
    bpy.context.scene.collection.objects.link(o)
    for x in bpy.context.view_layer.objects:
        x.select_set(False)
    o.select_set(True)
    with pytest.raises(RuntimeError, match="closed shape"):  # (said, in plain words)
        bpy.ops.ridge.work_area_set()
    assert SESSION.workareas.work_area() is None


def test_draw_new_makes_the_work_area_at_once_and_its_rectangle_reshapes_it(opened):  # noqa: F811
    """0.43.1 (Fen 261210: "Under work area, can we have an option to make a new one from drawing it too?").
    0.79.0 (Fen 261216: "when I make a new work area in Blender, thats still not working"): Draw new made only a
    rectangle; the list stayed empty until a second step. Now the work area is made and used at once, as Plans'
    Draw new; its rectangle, reshaped, is taken at Refresh; removed, it goes with the work area."""
    from ridge_blender import lists, work_area
    from ridge_blender.session import SESSION

    scene = bpy.context.scene
    before = len(lists.items("work_areas"))
    assert bpy.ops.ridge.work_area_draw() == {"FINISHED"}
    assert len(lists.items("work_areas")) == before + 1  # (in the list at once)
    ident = SESSION.workareas.work_area_used()
    assert (
        ident
        and SESSION.workareas.work_area() is not None
        and SESSION.workareas.work_area().area > 0
        and scene.ridge_work_area_on
    )
    obj = bpy.context.view_layer.objects.active
    assert obj is not None and obj.get("ridge_kind") == work_area.OUTLINE and obj.get(work_area.AREA) == ident
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    area0 = SESSION.workareas.work_area().area
    for v in obj.data.vertices:  # (reshaped: twice as wide)
        v.co.x *= 2.0
    assert SESSION.pending_edits().get("work areas reshaped") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert SESSION.workareas.work_area().area == pytest.approx(area0 * 2.0, rel=0.05)
    assert not SESSION.pending_edits().get("work areas reshaped")
    lists.select("work_areas", ident)
    assert bpy.ops.ridge.list_remove(key="work_areas") == {"FINISHED"}
    assert not work_area._objects(work_area.OUTLINE)
    scene.ridge_work_area_on = False


def test_work_areas_a_list_one_used_at_a_time_in_blender(opened):  # noqa: F811
    """0.44 (Fen 261210): work areas a list with a tick each, only one used; + from what is selected, drawn, or the
    property boundary; the bin removes one."""
    import shapely

    from ridge_blender import lists
    from ridge_blender.session import SESSION

    scene = bpy.context.scene
    a = SESSION.workareas.add_work_area(shapely.box(-30, -30, 30, 30), "Court")
    b = SESSION.workareas.add_work_area(shapely.box(-10, -10, 10, 10), "Bench")
    assert [(it.name, it.on) for it in lists.items("work_areas")] == [("Court", False), ("Bench", True)]
    lists.set_on("work_areas", a, True)  # the first one's tick
    assert scene.ridge_work_area_on and SESSION.workareas.work_area().area == pytest.approx(3600.0)
    assert [it.on for it in lists.items("work_areas")] == [True, False]
    lists.set_on("work_areas", a, False)
    assert SESSION.workareas.work_area() is None
    assert SESSION.workareas.rename_work_area(b, "Pickleball") and SESSION.workareas.remove_work_area(a)
    assert [it.name for it in lists.items("work_areas")] == ["Pickleball"]
    scene.ridge_work_area_on = False
