"""The HUD in Blender (0.16, Fen 261124): a click near an Alignment, its vertex or a plant picks it, and
the popup draws its settings (the panel's own fields; all of them since 0.105.30)."""

from types import SimpleNamespace

import bpy


def panel_top():
    from ridge_blender.ridge_core import panel

    return panel.top_title()


import numpy as np
import pytest
from mathutils import Matrix
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def _top_view(sc, cx, cy, half, size=1000):
    """A region looking straight down at (cx, cy) (Blender units), half wide each way."""
    m = Matrix(((1 / half, 0, 0, -cx / half), (0, 1 / half, 0, -cy / half), (0, 0, 0.001, 0), (0, 0, 0, 1)))
    return SimpleNamespace(width=size, height=size), SimpleNamespace(perspective_matrix=m)


def _px(region, sc, cx, cy, half, x, y):
    return ((x * sc - cx) / half + 1) / 2 * region.width, ((y * sc - cy) / half + 1) / 2 * region.height


def test_a_click_picks_a_linear_its_vertex_and_a_plant_and_the_popup_draws(opened):  # noqa: F811
    from ridge_blender import hud_view
    from ridge_blender.ridge_core import grading, hud, plants
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc = s.scale
    lin = grading.add_linear(s.project, np.array([[-40.0, -40.0, 1.0], [0.0, -40.0, 2.0], [0.0, 0.0, 3.0]]), "Swale",
                             ZMode="keep")  # fmt: skip
    t = plants.add_species(s.project, "Acer", botanical_name="Acer rubrum")
    pl = plants.place_plant(s.project, t, 20.0, 20.0, GradeSampler(s.project, s.sid))
    s.build_view()
    region, rv3d = _top_view(sc, 0.0, 0.0, 60 * sc)
    ctx = SimpleNamespace(region=region, region_data=rv3d, active_object=None)
    # mid-way along the first stretch: the Linear
    tg = hud_view.target_at(ctx, _px(region, sc, 0, 0, 60 * sc, -20.0, -40.0))
    assert tg.key == "operations" and tg.ident == lin.GlobalId and "Swale" in tg.title
    # on its corner: the vertex
    tg = hud_view.target_at(ctx, _px(region, sc, 0, 0, 60 * sc, 0.2, -39.8))
    assert tg.key == hud.VERTEX and tg.part == "1"
    # the plant, selected by Blender's own click
    obj = next(o for o in s.plant_objects() if o.get("ridge_guid") == pl.GlobalId)
    obj.select_set(True)
    ctx.active_object = obj
    tg = hud_view.target_at(ctx, _px(region, sc, 0, 0, 60 * sc, 20.0, 20.0))
    assert tg.key == "plants" and tg.ident == t.GlobalId
    # the popup draws each (headless: drawn into a stand-in layout)
    for target in (tg, s.hud.hud_target(lin.GlobalId), s.hud.hud_target(lin.GlobalId, (0.0, -40.0), 1.0)):
        hud_view.STATE["target"] = target
        hud_view._pick_in_lists(target) if target.key != hud.VERTEX else None
        log = []
        dctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                               region=SimpleNamespace(width=300), active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
        hud_view.RIDGE_PT_hud.draw(SimpleNamespace(layout=_Layout(log)), dctx)
        assert ("label", target.title) in log
        # (0.105.30, Fen 261223: "For info mode, Id always like to see all the options": no longer the short form)
        assert len(log) > 1
    # the vertex's height, typed
    wm = bpy.context.window_manager
    hud_view.STATE["target"] = s.hud.hud_target(lin.GlobalId, (0.0, -40.0), 1.0)
    wm.ridge_hud_z = 310.0
    el = s.project.model.by_guid(hud_view.STATE["target"].guid)
    assert np.isclose(grading.params(el)["points"][1][2], 310.0 - s.project.origin[2])
    assert hasattr(bpy.ops.ridge, "hud_toggle")


def test_visibility_kept_in_the_ifc_show_all_and_hidden_hardscape_leaves_no_hole(opened):  # noqa: F811
    """Fen 261125: visibility saved with the IFC and kept (Blender turned context layers back on by
    itself); a show all / none icon on every list with eyes; a hidden hardscape left a hole in the
    terrain."""
    from ridge_blender import display, lists
    from ridge_blender.ridge_core import hardscape

    s = opened
    hs = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    s.build_view()
    assert display.HS_CUT["geom"] is not None
    lists.show_item("hardscape", hs.GlobalId, False)
    assert s.item_hidden("hardscape", hs.GlobalId) and display.HS_CUT["geom"] is None  # the terrain whole
    s.build_view()
    assert lists.shown("hardscape", hs.GlobalId) is False  # stays hidden through a rebuild
    ctx_items = lists.items("context")
    if ctx_items:
        c = ctx_items[0].id
        lists.show_item("context", c, False)
        s.build_view()
        assert lists.shown("context", c) is False  # (not switched back on by itself)
    bpy.ops.ridge.list_show_all(key="hardscape")
    assert lists.shown("hardscape", hs.GlobalId) is True and not s.item_hidden("hardscape", hs.GlobalId)


def test_hardscape_switched_off_leaves_the_terrain_whole(opened):  # noqa: F811
    """Fen 261208: "I think the main panel toggles should be like a hard kill switch ... if hardscape is
    toggled off, it doesnt just stop rendering hardscape, but anywhere hardscape is cutting into terrain".
    With Hardscape off the terrain still had its hole under the paving, and the ground's dark solid showed
    through it (the "dark grey" of 261207). Off: the terrain is drawn whole; on again: cut out again. Only
    the terrain the paving lies on is drawn again."""
    from ridge_blender import display
    from ridge_blender.ridge_core import hardscape

    s = opened
    scene = bpy.context.scene
    hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(60, 60), (75, 60), (75, 70), (60, 70)])
    s.build_view()
    assert display.HS_CUT["geom"] is not None

    def covered():
        """Whether the terrain drawn has a face over the middle of the patio."""
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree

        sc = s.scale
        for o in bpy.data.objects:
            if not str(o.get("ridge_kind") or "").startswith("terrain") or o.type != "MESH" or o.hide_viewport:
                continue
            m = o.matrix_world
            tree = BVHTree.FromPolygons([tuple(m @ v.co) for v in o.data.vertices],
                                        [tuple(f.vertices) for f in o.data.polygons])  # fmt: skip
            if tree.ray_cast(Vector((67.0 * sc, 65.0 * sc, 1.0e6)), Vector((0.0, 0.0, -1.0)))[0] is not None:
                return True
        return False

    assert not covered()
    keys = {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_view_key")}
    scene.ridge_show_hardscape = False
    try:
        assert display.HS_CUT["geom"] is None and covered()
        after = {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_view_key")}
        terrains = [n for n in keys if n.startswith("Terrain")]
        changed = [n for n in terrains if after.get(n) != keys[n]]
        assert changed and len(terrains) >= 2 and len(changed) < len(terrains)  # (not every block)
        s.build_view()
        assert covered()  # (stays whole through a redraw)
    finally:
        scene.ridge_show_hardscape = True
    assert display.HS_CUT["geom"] is not None and not covered()


def test_a_section_off_is_not_counted_and_operations_off_shows_the_starting_ground(opened):  # noqa: F811
    """Fen 261208: "Kill switch, should totally turn it off, so it wouldnt appear in the hud numbers. Yes
    terrain operations off should show the ungraded ground"."""
    from ridge_blender import view
    from ridge_blender.ridge_core import assemblies as asm
    from ridge_blender.ridge_core import hardscape

    s = opened
    scene = bpy.context.scene
    hs = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(60, 60), (75, 60), (75, 70), (60, 70)])
    asm.add_starter(s.project)
    asm.assign(s.project, hs, asm.find(s.project, "Concrete walk"))
    s.build_view()
    assert any(r[0] == "Concrete walk" for r in s.readout.readout_lines())
    scene.ridge_show_hardscape = False
    try:
        assert s.readout.section_off("hardscape") and not any(
            r[0] == "Concrete walk" for r in s.readout.readout_lines()
        )
        assert any("Hardscape" in n for n in s.readout.readout_notes)
    finally:
        scene.ridge_show_hardscape = True
    # (0.42: Terrain Analysis is off in a file's first project; nothing else is)
    assert s.readout.sections_off <= {"grading"} and any(r[0] == "Concrete walk" for r in s.readout.readout_lines())

    def shown(role):
        col = view.collection(role)
        return col is not None and any(o.visible_get() for o in col.all_objects)

    assert scene.ridge_terrain_view == "FINISHED" and shown("terrain:finished")
    scene.ridge_show_operations = False
    try:
        assert scene.ridge_terrain_view == "EXISTING"
        assert shown("terrain:existing") and not shown("terrain:finished")
        assert not any(r[0] == "Grading" for r in s.readout.readout_lines())
        s.build_view()
        assert shown("terrain:existing") and not shown("terrain:finished")  # (through a redraw)
    finally:
        scene.ridge_show_operations = True
    assert scene.ridge_terrain_view == "FINISHED" and shown("terrain:finished") and not shown("terrain:existing")


def test_a_precision_change_waits_for_refresh(opened):  # noqa: F811
    """Fen 261125: "changing the terrain precision under terrain advanced should require a refresh
    too": the Terrain info icon says so, and nothing redraws until Refresh."""
    from ridge_blender import props, ui

    s = opened
    wm = bpy.context.window_manager
    mode = s.precision.terrain_mode()
    before = {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_view_key")}
    name = props.precision_prop(mode, "background", "tolerance")
    setattr(wm, name, getattr(wm, name) + 2.0)
    assert s.precision.precision_pending
    n = ui.section_notice("terrain")
    assert n.kind == "warning" and n.short == "Refresh needed"
    after = {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_view_key")}
    assert after == before  # nothing redrawn yet
    bpy.ops.ridge.refresh()
    assert not s.precision.precision_pending


def test_a_vertex_station_lists_every_vertex(opened):  # noqa: F811
    """Fen 261125: "I had added a station at a station number then changed it to a vertex station…
    the vertex drop down only had one vertex, not all of them"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s = opened
    lin = grading.add_linear(s.project, np.array([[-40.0, -40.0, 1.0], [0.0, -40.0, 2.0], [0.0, 0.0, 3.0],
                                                   [30.0, 0.0, 3.0]]), "Swale")  # fmt: skip
    s.build_view()
    lists.select("operations", lin.GlobalId)
    key = (
        s.alignments.add_station(lin.GlobalId, {"kind": "number", "station": 20.0})
        if hasattr(s.alignments, "add_station")
        else None
    )
    lists.sync()
    st = lists.items("stations")
    assert st, "a station"
    lists.select("stations", st[0].id)
    lists.set_option("stations", st[0].id, "kind", "vertex")
    vals = lists._vertex_items(None, bpy.context)
    assert [v for v, _l, _d in vals if v != lists.DELETED] == ["1", "2", "3", "4"], vals


def test_a_hardscape_change_waits_for_refresh_with_a_red_outline(opened):  # noqa: F811
    """Fen 261125: hardscape changes "should also require a refresh, and ideally a red preview line
    like the rail previews"."""
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import hardscape

    s = opened
    hs = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    s.build_view()
    keys = {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_guid") == hs.GlobalId}
    lists.set_option("hardscape", hs.GlobalId, "Offset", 4.0)
    assert s.hardscape.hardscape_pending and s.hardscape_preview_lines
    assert {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_guid") == hs.GlobalId} == keys
    assert ui.section_notice("hardscape").short == "Refresh needed"
    bpy.ops.ridge.refresh()
    assert not s.hardscape.hardscape_pending
    assert {o.name: o.get("ridge_view_key") for o in bpy.data.objects if o.get("ridge_guid") == hs.GlobalId} != keys


def test_the_terrain_material_can_be_chosen(opened):  # noqa: F811
    """Fen 261125: "an option to select a different material for the terrain, so its visually
    distinct from other geometry"."""
    s = opened
    terr = [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:") and o.type == "MESH"]
    assert terr
    earth = bpy.data.materials["Ridge terrain: earth"]
    bpy.context.scene.ridge_terrain_material = earth
    assert all(o.data.materials[0] == earth for o in terr)
    s.build_view()
    terr = [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:") and o.type == "MESH"]
    assert all(o.data.materials[0] == earth for o in terr)
    bpy.context.scene.ridge_terrain_material = None


def test_a_linear_hardscape_has_its_own_stations(opened):  # noqa: F811
    """Fen 261125: stations for hardscape, in Blender too."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import hardscape

    s = opened
    hs = hardscape.add(s.project, hardscape.LINEAR, "Path", coords=[(0, 0, 0), (60, 0, 0)], Width=4.0)
    s.build_view()
    lists.select("hardscape", hs.GlobalId)
    assert lists.options("hardscape", hs.GlobalId).sublist == "hardscape_stations"
    assert bpy.ops.ridge.add_hardscape_station() == {"FINISHED"}
    [it] = lists.items("hardscape_stations")
    lists.set_option("hardscape_stations", it.id, "width", 9.0)
    el = s.project.model.by_guid(lists.current("hardscape"))
    assert hardscape.stations(el)[0]["width"] == 9.0 and s.hardscape.hardscape_pending


def test_labels_are_their_old_size_with_size_and_zoom_settings():
    """Fen 261125: "the text labels are now far too big ... lets go back to what they were by
    default", with a font size setting and a slider for how much zooming changes the size
    (smaller zoomed out, larger zoomed in), where he can find them (Advanced, not preferences)."""
    from ridge_blender import labels

    scene = bpy.context.scene
    scene.ridge_label_size, scene.ridge_label_zoom = 1.0, 0.0
    ui = labels.ui_scale()
    assert labels.label_size(labels.OP_SIZE) == pytest.approx(13 * ui)
    # (0.44, Fen 261210: "too big": 12 before; 0.58.0, Fen 261213: half that, 5)
    base = labels.STATION_SIZE
    assert base == 5.0 and labels.label_size() == pytest.approx(base * ui)

    class View:
        view_distance = 400.0

    far = labels.label_size(rv3d=View())
    assert far == pytest.approx(base * ui)  # zoom 0: one size
    scene.ridge_label_zoom = 0.5
    far = labels.label_size(rv3d=View())
    View.view_distance = 25.0
    near = labels.label_size(rv3d=View())
    assert far < base * ui < near
    scene.ridge_label_size = 2.0
    assert labels.label_size(rv3d=View()) == pytest.approx(2 * near)
    assert labels.zoom_factor(1e-6, 1.0) == labels.ZOOM_RANGE[1]
    assert labels.zoom_factor(1e9, 1.0) == labels.ZOOM_RANGE[0]


def test_the_icons_have_a_bar_of_their_own_above_general(opened):  # noqa: F811
    """Fen 261130: a bar above General, always there: the icons at the left, the saved status after
    them, Refresh at the right (they were cut off on General's title line)."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui

    # (the tab a test before this one left open: on Lib, reached by a pencil, the bar ends with "Back to …")
    bpy.context.window_manager.ridge_tab = "general"
    assert ui.CLASSES.index(ui.RIDGE_PT_bar) < ui.CLASSES.index(ui.RIDGE_PT_general)
    assert ui.RIDGE_PT_bar.bl_order <= ui.RIDGE_PT_general.bl_order
    # (0.40, Fen 261209: the bar is the first row under the "Ridge" caret above the tabs; a panel with a title)
    assert "HIDE_HEADER" not in ui.RIDGE_PT_bar.bl_options and ui.RIDGE_PT_bar.bl_label == panel_top()
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=300))  # fmt: skip
    ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert not [x for x in log if x[0] == "box"]
    ops = [x[1] for x in log if x[0] == "operator"]
    assert ops[0] == "ridge.hud_toggle" and "ridge.close_project" in ops
    # (0.105.39: a + beside the Phase and the Iteration pulldowns, on the row under the icons)
    assert ops[-3:] == ["ridge.refresh", "ridge.new_phase", "ridge.new_state"]
    words = [x for x in log if x[0] == "label"]
    assert words  # the saved status
    # General's title line has only its info icon now
    log = []
    me = SimpleNamespace(layout=_Layout(log), bl_order=ui.RIDGE_PT_general.bl_order,
                         bl_label=ui.RIDGE_PT_general.bl_label, bl_parent_id="")  # fmt: skip
    ui.RIDGE_PT_general.draw_header_preset(me, ctx)
    assert [x[1] for x in log if x[0] == "operator"] == ["ridge.section_info"]


def test_advanced_shows_the_version_first(opened):  # noqa: F811
    """Fen 261130: "under Advanced panel could it list the current version of ridge on the top"."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui
    from ridge_blender.ridge_core import __version__

    log = []
    ui.RIDGE_PT_advanced.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    labels = [x for x in log if x[0] == "label"]
    assert f"Ridge {__version__}" in str(labels[0])


def test_opening_the_same_file_again_takes_a_fresh_dem_grid(opened):  # noqa: F811
    """Fen 261125 (Bonsai, Reconnect): "'NoneType' object has no attribute 'by_type'" and no terrain.
    The DEM grid was kept by the file's path, so after the project was closed and the same file
    opened again it still held the closed project, whose model had been let go."""
    s = opened
    path = str(s.project.path)
    s.build_view()
    old = s._survey_grid()
    s.close()
    assert old.project.model is None  # (the closed project let go of its model)
    s.open_standalone(path)
    assert s._survey_grid() is not old and s._survey_grid().project is s.project
    s.build_view()  # (raised before)
    assert [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain:")]


def test_edit_phase_name_and_date(opened):  # noqa: F811
    """Fen 261130: an edit button right of Phase's + for the phase's name and date."""
    s = opened
    pid = s.phase_id()
    assert bpy.ops.ridge.edit_phase(name="Phase 2 planting", date="20270415") == {"FINISHED"}
    assert s.phase_name(pid) == "Phase 2 planting" and s.phase_date(pid) == "20270415"
    with pytest.raises(RuntimeError, match="YYYYMMDD"):  # (said: an error report)
        bpy.ops.ridge.edit_phase(name="Phase 2 planting", date="April")
    assert s.phase_date(pid) == "20270415"
