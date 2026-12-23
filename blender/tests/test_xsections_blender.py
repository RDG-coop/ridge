"""The Cross-sections list and its retaining walls in Blender (0.34, Fen 261207)."""

import bpy


def panel_top():
    from ridge_blender.ridge_core import panel

    return panel.top_title()


import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_cross_sections_list_and_its_walls_in_blender(opened):  # noqa: F811
    from ridge_blender import lists, walls_view
    from ridge_blender.ridge_core import grading, profiles, retaining
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    p = s.project
    lists.sync()
    wm = bpy.context.window_manager
    assert "Crown 6', 2%" in {r.ident for r in wm.ridge_list_xsections}
    lists.select("xsections", "Crown 6', 2%")
    assert bpy.ops.ridge.add_xsection() == {"FINISHED"}
    assert lists.current("xsections") == "Crown 6', 2% copy"
    lists.rename("xsections", "Crown 6', 2% copy", "Walled path")
    assert lists.current("xsections") == "Walled path"
    for kind in ("shoulder", "wall"):
        assert bpy.ops.ridge.add_xsection_piece(kind=kind) == {"FINISHED"}
    assert [r.title for r in wm.ridge_list_xsection_pieces] == ["Shoulder", "Retaining wall"]
    assert bpy.ops.ridge.list_move(key="xsection_pieces", step=-1) == {"FINISHED"}
    assert [r.title for r in wm.ridge_list_xsection_pieces] == ["Retaining wall", "Shoulder"]
    lists.set_option("xsection_pieces", "0", "side", "left")
    lists.set_option("xsection_pieces", "0", "where", "cut")
    xy = np.array([[-60.0, 0.0], [40.0, 0.0]])
    z = GradeSampler(p, s.sid).sample(xy)
    lin = grading.add_linear(p, np.column_stack([xy, z - 4.0]), "Cut path", ZMode="keep",
                             profile=profiles.get(p, "Walled path"), sid=s.sid)  # fmt: skip
    s.refresh("delete")
    walls = [o for o in bpy.data.objects if o.get("ridge_kind") == walls_view.WALL]
    assert len(walls) == 1 and len(walls[0].data.polygons) > 10  # a solid
    assert walls[0]["ridge_linear"] == lin.GlobalId
    [w] = retaining.walls(p, lin, s.sid)
    assert w.height > 2.5
    # the bin: the piece goes; the cross-section asks (it is used), then goes; the wall with it at Refresh
    lists.select("xsection_pieces", "0")
    assert bpy.ops.ridge.list_remove(key="xsection_pieces") == {"FINISHED"}
    assert [r.title for r in wm.ridge_list_xsection_pieces] == ["Shoulder"]
    assert bpy.ops.ridge.list_remove(key="xsections") == {"FINISHED"}  # (EXEC: no question in a test)
    assert "Walled path" not in profiles.names(p)
    s.refresh("delete")
    assert not [o for o in bpy.data.objects if o.get("ridge_kind") == walls_view.WALL]


def test_an_operations_settings_and_advanced_are_inside_the_operations_caret(opened):  # noqa: F811
    """0.35 (Fen 261207, screenshot 6: "when the Operations carrot under terrain operations is closed, it should
    include the inputs and butts thatre ... between operations and stations ... advances is a submenu of
    operations"): closed, only Stations and Vertices are left; open, Advanced comes before Stations."""
    from test_blender import _Layout

    from ridge_blender import lists
    from ridge_blender.ridge_core import grading
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    xy = np.array([[-60.0, 0.0], [40.0, 0.0]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    lin = grading.add_linear(s.project, np.column_stack([xy, z]), "Path", sid=s.sid)
    s.refresh("delete")
    lists.sync()
    lists.select("operations", lin.GlobalId)

    class Layout(_Layout):
        closed = ()

        def _call(self, name, *a, **k):
            if name == "panel":
                self.log.append(("panel", a[0]))
                body = None if a[0] in self.closed else type(self)(self.log)
                return type(self)(self.log), body
            out = super()._call(name, *a, **k)
            return type(self)(self.log) if isinstance(out, _Layout) else out

    log = []
    lists.draw(Layout(log), bpy.context, "operations", caret="Operations")
    panels = [x[1] for x in log if x[0] == "panel"]
    assert panels[0] == "ridge_list_operations_caret"
    adv = next(i for i, p in enumerate(panels) if "advanced" in p)
    assert adv < panels.index("ridge_stations") and "ridge_vertices" not in panels  # (0.42: one list, Stations)

    class Closed(Layout):
        closed = ("ridge_list_operations_caret",)

    log = []
    lists.draw(Closed(log), bpy.context, "operations", caret="Operations")
    panels = [x[1] for x in log if x[0] == "panel"]
    assert panels[:2] == ["ridge_list_operations_caret", "ridge_stations"]
    assert not [p for p in panels if "advanced" in p]


def test_the_profile_preview_is_a_picture_in_the_panel(opened):  # noqa: F811
    """Fen 261207: a "profile preview" caret under Pieces; 261208: in Blender "a picture would be best, dont
    want in the viewport. If it were possible to select a size for this too, maybe small and large"."""
    from test_blender import _Layout

    from ridge_blender import lists, xsection_preview
    from ridge_blender.ridge_core import xsection_picture

    s = opened
    scene = bpy.context.scene
    lists.sync()
    lists.select("xsections", "Crown 6', 2%")
    assert bpy.ops.ridge.add_xsection() == {"FINISHED"}
    name = lists.current("xsections")
    p = xsection_preview.update(s, name)
    n = xsection_picture.PIXELS
    assert p is not None and tuple(p.image_size) == (n, n)
    before = np.array(p.image_pixels_float[:], np.float32)
    assert before.min() >= 0.0 and before.max() <= 1.0 and len(np.unique(np.round(before, 2))) > 6
    assert "Grid 1 ft" in xsection_preview.caption()
    key = xsection_preview._STATE["key"]
    assert xsection_preview.update(s, name) == p and xsection_preview._STATE["key"] is key  # (not painted again)
    assert bpy.ops.ridge.add_xsection_piece(kind="swale") == {"FINISHED"}
    assert xsection_preview.update(s, name) == p  # the same picture, painted again
    after = np.array(p.image_pixels_float[:], np.float32)
    assert np.abs(after - before).max() > 0.2
    # nothing of it is kept in the file
    assert not [i for i in bpy.data.images if "xsection" in i.name.lower()]
    # its caret, the picture and its size in the panel
    assert scene.ridge_xsection_preview_size == "SMALL" and xsection_preview.size() == "small"
    calls = []

    class Layout(_Layout):
        def _call(self, fn, *a, **k):
            if fn == "template_icon":
                calls.append(k)
            out = super()._call(fn, *a, **k)
            return (Layout(self.log), Layout(self.log)) if fn == "panel" else Layout(self.log)

    log = []
    lists._draw_options(Layout(log), bpy.context, "xsections")  # (the list's own options: Pieces, then the preview)
    assert calls and calls[-1]["icon_value"] == p.icon_id and calls[-1]["scale"] == xsection_preview.SCALES["small"]
    scene.ridge_xsection_preview_size = "LARGE"
    xsection_preview.draw(Layout(log), bpy.context, s, name)
    assert calls[-1]["scale"] == xsection_preview.SCALES["large"] > xsection_preview.SCALES["small"]
    scene.ridge_xsection_preview_size = "SMALL"


def _picked_linear(s, pts, **settings):
    """An Alignment added and picked in the Terrain list; returns its tag."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    grading.add_linear(s.project, pts, sid=s.sid, **settings)
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    n, row = [(n, r) for n, r in enumerate(wm.ridge_list_operations) if r.kind == "Linear"][-1]
    wm.ridge_list_operations_index = n
    return row.tag


def test_a_fillet_by_vertex_and_by_station_and_a_taper_distance_in_blender(opened):  # noqa: F811
    """0.39 (Fen 261208): "fillet by station and by vertex ... under the vertex and station settings"; a piece
    tapering over "a X distance buffer" from one end or the other: fields of the lists Blender already draws."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, profiles, stations

    s = opened
    p = s.project
    zig = np.array([[0, 0, 5.0], [40, 0, 5.0], [40, 40, 5.0], [80, 40, 5.0], [80, 80, 5.0]])
    tag = _picked_linear(s, zig, ZMode="keep", Fillet=4.0)

    def el():
        return next(e for e in grading.elements(p, grading.LINEAR, s.sid) if grading.tag_of(e) == tag)

    wm = bpy.context.window_manager
    lists.select("vertices", "2")
    keys = [f.key for f, _v in lists.options("vertices", "2").fields]
    assert "v_fillet_by" in keys and "v_fillet" not in keys
    lists.set_option("vertices", "2", "v_fillet_by", "own")
    lists.set_option("vertices", "2", "v_fillet", 9.0)
    assert stations.vertex_fillet(el(), 2) == 9.0
    assert wm.ridge_options_vertices.v_fillet == 9.0  # (its field, drawn from the panel's own description)
    line = np.asarray(s.alignments.station_marks([el().GlobalId])[0]["layout"].line)
    near = float(np.hypot(*(line[:, :2] - (40.0, 0.0)).T).min())
    assert near / (np.sqrt(2.0) - 1.0) == pytest.approx(9.0, abs=0.4)  # the line Blender draws: that corner rounder
    # a station: from here on
    assert bpy.ops.ridge.station("EXEC_DEFAULT", kind="vertex", vertex="3") == {"FINISHED"}
    key = lists.current("stations")
    lists.set_option("stations", key, "st_fillet_by", "from")
    lists.set_option("stations", key, "st_fillet", 12.0)
    assert stations.corner_radii(el()) == (None, 9.0, 12.0, 12.0, 12.0)
    assert wm.ridge_options_stations.st_fillet == 12.0
    # a piece's taper: over a distance, from one end
    lists.select("xsections", "Crown 6', 2%")
    assert bpy.ops.ridge.add_xsection() == {"FINISHED"}
    name = lists.current("xsections")
    assert bpy.ops.ridge.add_xsection_piece(kind="wall") == {"FINISHED"}
    lists.set_option("xsection_pieces", "0", "at_next", "taper")
    assert "taper_over" in [f.key for f, _v in lists.options("xsection_pieces", "0").fields]
    lists.set_option("xsection_pieces", "0", "taper_over", 20.0)
    lists.set_option("xsection_pieces", "0", "taper_at", "start")
    assert profiles.get(p, name).tapers[0][2:] == (20.0, "start")
    assert "tapers over 20" in wm.ridge_list_xsection_pieces[0].note


def test_retaining_walls_are_rows_of_blenders_hardscape_list(opened):  # noqa: F811
    """0.39 (Fen 261208: "the retaining walls under hardscape"): a row each, with its eye; its height changed
    there changes its cross-section's piece; the bin says where a wall is taken out."""
    from ridge_blender import lists, walls_view
    from ridge_blender.ridge_core import grading, profiles, xsections
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    p = s.project
    r = xsections.default(p)
    r.pieces = [dict(xsections.new_piece("wall", p), where="cut", side="left")]
    profiles.save(p, xsections.profile_of(p, "Walled", r))
    xy = np.array([[-60.0, 0.0], [40.0, 0.0]])
    z = GradeSampler(p, s.sid).sample(xy)
    lin = grading.add_linear(p, np.column_stack([xy, z - 4.0]), "Cut path", ZMode="keep",
                             profile=profiles.get(p, "Walled"), sid=s.sid)  # fmt: skip
    s.refresh("delete")
    lists.sync()
    wm = bpy.context.window_manager
    [row] = [x for x in wm.ridge_list_hardscape if x.kind == "Wall"]
    assert row.title == f"{grading.tag_of(lin)} Retaining wall 1 (left)" and row.has_eye and not row.renamable
    [obj] = walls_view.objects_of(row.ident)
    assert lists.shown("hardscape", row.ident) is True
    assert bpy.ops.ridge.list_eye(key="hardscape", ident=row.ident) == {"FINISHED"}
    assert obj.hide_get() and s.item_hidden("hardscape", row.ident)
    assert bpy.ops.ridge.list_eye(key="hardscape", ident=row.ident) == {"FINISHED"}
    assert not obj.hide_get()
    lists.select("hardscape", row.ident)
    v = lists.options("hardscape", row.ident)
    assert [f.key for f, _x in v.fields][:2] == ["height", "thickness"] and any("“Walled”" in t for t in v.lines)
    top = max(q.co.z for q in obj.data.vertices)
    lists.set_option("hardscape", row.ident, "height", 6.0)
    assert xsections.recipe(p, profiles.get(p, "Walled")).pieces[0]["height"] == 6.0
    [obj] = walls_view.objects_of(row.ident)
    assert max(q.co.z for q in obj.data.vertices) > top + 1.0 * s.scale  # its solid as it will be
    assert "Refresh to regrade" in s.last_result[1]
    with pytest.raises(RuntimeError, match="Cross-sections"):  # (an operator's error, said in the status bar)
        bpy.ops.ridge.list_remove(key="hardscape")
    assert walls_view.objects_of(row.ident)


def test_several_rows_selected_in_a_blender_list(opened):  # noqa: F811
    """Fen 261207/261208: "the Blender list multi-select": a dot at the start of each row adds it to the
    selection (Shift: every row from the picked one to it); the eye, Run and the bin act on all of them."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading

    s = opened
    p = s.project
    for k in range(4):
        grading.add_linear(p, np.array([[0, 20.0 * k, 5.0], [60, 20.0 * k, 5.0]]), f"Path {k + 1}", sid=s.sid,
                           ZMode="keep")  # fmt: skip
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager
    rows = [r.ident for r in wm.ridge_list_operations if r.title.startswith("Path ")]
    assert len(rows) == 4
    lists.select("operations", rows[0])
    assert lists.picked("operations") == [rows[0]] and lists.together("operations", rows[0]) == [rows[0]]
    assert bpy.ops.ridge.list_pick(key="operations", ident=rows[2]) == {"FINISHED"}
    assert lists.picked("operations") == [rows[0], rows[2]]
    assert bpy.ops.ridge.list_pick(key="operations", ident=rows[2]) == {"FINISHED"}  # again: taken out
    assert lists.picked("operations") == [rows[0]]
    assert bpy.ops.ridge.list_pick(key="operations", ident=rows[2], extend=True) == {"FINISHED"}  # Shift
    assert lists.picked("operations") == rows[:3]
    # drawn: the dots on the rows (filled on the selected ones), and the line under the list
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui

    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=320),
                          active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
    ui.RIDGE_PT_operations.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ("label", "3 selected: the eye, Run and the bin act on all of them") in log
    for n, r in enumerate(wm.ridge_list_operations):
        log.clear()
        lists.RIDGE_UL_items.draw_item(None, ctx, _Layout(log), wm, r, 0, wm, "ridge_list_operations_index", n)
        dot = next(x for x in log if x[:2] == ("operator", "ridge.list_pick"))
        assert dot[2] == ("RADIOBUT_ON" if r.ident in rows[:3] else "RADIOBUT_OFF")
    # Run: one tick switches all three (the fourth as it was)
    row = next(r for r in wm.ridge_list_operations if r.ident == rows[1])
    row.on = False
    by = {r.ident: r.on for r in wm.ridge_list_operations}
    assert [by[i] for i in rows] == [False, False, False, True]
    assert [x.on for x in s.operation_items() if x.id in rows] == [False, False, False, True]
    assert "3 switched off" in s.last_result[1]
    # a row outside the selection: it alone
    assert lists.together("operations", rows[3]) == [rows[3]]
    # the eye: all three
    assert bpy.ops.ridge.list_eye(key="operations", ident=rows[0]) == {"FINISHED"}
    assert [s.item_hidden("operations", i) for i in rows] == [True, True, True, False]
    # the bin: all three, one after the other; the selection is forgotten
    assert bpy.ops.ridge.list_remove(key="operations") == {"FINISHED"}
    left = [r.ident for r in wm.ridge_list_operations if r.title.startswith("Path ")]
    assert left == [rows[3]] and "3 of 3 removed" in s.last_result[1]
    assert lists.MORE.get("operations") is None
    # picking a row by its name: that row alone again
    lists.pick_more("operations", rows[3])
    wm.ridge_list_operations_index = 0
    assert not lists.MORE.get("operations")
    # the line under the list
    from ridge_blender.ridge_core import panel

    assert panel.several_selected(3, True, True, True) == "3 selected: the eye, Run and the bin act on all of them"


def test_the_ridge_caret_and_the_tabs_in_blender(opened, monkeypatch):  # noqa: F811
    """0.40 (Fen 261209): four tabs in words (General, Geo, Bio, Anthro), each showing only its sections, in
    the order he gave; above them one "Ridge" caret: the icons and status, Phase and State side by side, the
    Year and Section Views' switch. Soils, Cross-sections, Working Together and Interface are carets of their own."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    drawn = _Layout._call

    def noted(self, name, *a, **k):  # (the stand-in layout checks props and lists; here they are noted too)
        if name == "prop":
            self.log.append(("prop", a[1]))
        elif name == "template_list":
            self.log.append(("list", a[3]))
        return drawn(self, name, *a, **k)

    monkeypatch.setattr(_Layout, "_call", noted)
    wm = bpy.context.window_manager
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=320),
                          active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
    assert [label for _k, label in panel.TABS] == ["General", "Views", "Geo", "Bio", "Anthro", "Lib"]  # (0.91.0)
    assert ui.CLASSES.index(ui.RIDGE_PT_bar) < ui.CLASSES.index(ui.RIDGE_PT_general)
    assert ui.RIDGE_PT_bar.bl_label == panel_top() and not hasattr(ui, "RIDGE_PT_tabs")
    log = []
    ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    props = [x[1] for x in log if x[0] == "prop"]
    # 0.105.24 (Fen 261222: updates "right in Ridge"): nothing said when no newer version is known; a newer one in
    # RDG's listing said under the bar with its Update button; the switch is under Advanced
    from ridge_blender.ridge_core import updates

    assert ("operator", "ridge.update_plugin", None) not in log
    monkeypatch.setattr(updates, "said", lambda app, mine, **k: "Ridge 9.9.9 is available")
    ui._MEMO.clear()
    again = []
    ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(again)), ctx)
    assert ("label", "Ridge 9.9.9 is available") in again and ("operator", "ridge.update_plugin", None) in again
    assert hasattr(bpy.types.WindowManager, "ridge_check_updates")
    # 0.43 (Fen 261209): the tabs are the caret's last row, below Phase and State, as wide as its rows
    # 0.56.3 (Fen 261213: "add one to toggle work area just to the right of the section one")
    # (0.91.0: the search under them; the tabs drawn one by one, the one that needs attention in its alert color)
    # (0.96.0, Fen 261219: the season beside the Year; Section, Work Area and Plan on their own row)
    assert props[-8:] == ["ridge_phase", "ridge_state", "ridge_tl_years", "ridge_season", "ridge_sections_on",
                          "ridge_work_area_on", "ridge_plans_on", "ridge_search"]  # fmt: skip
    assert ("operator", "ridge.save") in [x[:2] for x in log]
    sections = [c for c in ui.CLASSES if isinstance(c, type) and issubclass(c, bpy.types.Panel)
                and not getattr(c, "bl_parent_id", "") and c is not ui.RIDGE_PT_bar]  # fmt: skip
    try:
        for tab, _label in panel.TABS:
            wm.ridge_tab = tab
            assert ui.RIDGE_PT_bar.poll(ctx)  # (always there, the tabs in it)
            shown = sorted((c for c in sections if c.poll(ctx)), key=lambda c: c.bl_order)
            assert [panel.SECTION_KEYS[c.bl_order] for c in shown] == [
                x.key for x in panel.tab_sections(tab, "blender")
            ], tab
        assert [x.key for x in panel.tab_sections("general", "blender")] == [
            "general",
            "team",
            "firm",
            "interface",
            "tools",
            "exports",
            "imports",
            "advanced",
        ]  # fmt: skip  (0.104.2: Point Clouds in Geo; 0.105.15, Fen 261222: Advanced always at the bottom)
        # (0.91.0, Fen 261217: the Views tab; 0.58.0: Work Area just under Section Views; 0.71.0: Plans)
        assert [x.key for x in panel.tab_sections("views", "blender")] == [
            "point_clouds",  # (0.105.18, Fen 261222: "place point clouds under Views at the top of the list")
            "context",
            "sections",
            "plans",
            "work_area",
            "labels",
            "dimensions",  # (0.105.36)
            "leaders",
        ]  # fmt: skip  (0.105.15: Context at the top)
        assert [x.key for x in panel.tab_sections("geo", "blender")] == [
            "terrain", "operations", "grading", "soils", "water", "wind"]  # fmt: skip
        assert [x.key for x in panel.tab_sections("lib", "blender")] == [
            "xsections", "assemblies", "materials", "plant_species", "textures", "vehicles"]  # fmt: skip
        # Soils draws its list and the soil carbon study, in its own panel
        wm.ridge_tab = "geo"
        log.clear()
        ui.RIDGE_PT_soils.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert any("ridge_list_soils" in str(x) for x in log)
        log.clear()
        ui.RIDGE_PT_terrain.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert not any("ridge_list_soils" in str(x) for x in log)
        # the sections popup picks a section's tab with it
        ui.RIDGE_OT_open_section  # noqa: B018 (registered)
        titles = [t for t, _pid in ui.section_panels()]
        assert titles[0] == "General" and "Soils" in titles and "Cross-sections" in titles
        # Lib (Fen 261209): the pencil beside a pulldown comes here with that one selected; Back returns
        from ridge_blender import lists
        from ridge_blender.ridge_core import assemblies, profiles, xsections

        p = opened.project
        profiles.save(p, xsections.profile_of(p, "Walled", xsections.default(p)))
        t = assemblies.create(p, assemblies.HARDSCAPE, "Test paving", [("Concrete", 4.0)])
        lists.sync()
        wm.ridge_tab = "geo"
        assert bpy.ops.ridge.go_lib(section="xsections", value="Walled") == {"FINISHED"}
        assert wm.ridge_tab == "lib" and lists.current("xsections") == "Walled" and lists.LIB_BACK == {"tab": "geo"}
        log.clear()
        ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert ("operator", "ridge.lib_back") in [x[:2] for x in log]
        assert bpy.ops.ridge.go_lib(section="assemblies", value=t.GlobalId) == {"FINISHED"}
        assert lists.current("assemblies") == t.GlobalId and lists.LIB_BACK == {"tab": "geo"}  # (still Geo)
        assert bpy.ops.ridge.lib_back() == {"FINISHED"}
        assert wm.ridge_tab == "geo" and not lists.LIB_BACK
        log.clear()
        ui.RIDGE_PT_bar.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert ("operator", "ridge.lib_back") not in [x[:2] for x in log]
        # the assemblies are drawn in Lib, not under Hardscape
        log.clear()
        ui.RIDGE_PT_hardscape.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert not any("ridge_list_assemblies" in str(x) for x in log)
        log.clear()
        ui.RIDGE_PT_assemblies.draw(SimpleNamespace(layout=_Layout(log)), ctx)
        assert any("ridge_list_assemblies" in str(x) for x in log)
    finally:
        wm.ridge_tab = "general"
        from ridge_blender import lists as _lists

        _lists.LIB_BACK.clear()


def test_the_dxf_export_and_its_refresh_in_blender(opened, tmp_path):  # noqa: F811
    """0.41 (Fen 261209): the phase's finished linework as a DXF from General, and Refresh export to the same file."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ops, ui
    from ridge_blender.ridge_core import cadexport, panel
    from ridge_blender.session import SESSION

    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=320), active_object=None)  # fmt: skip
    assert "cad_export" in panel.section("exports").rows  # (0.56: General › Exports › Linework (DXF))
    log = []
    ui.RIDGE_PT_exports.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ("operator", "ridge.cad_export") in [x[:2] for x in log]
    assert ("operator", "ridge.cad_refresh") in [x[:2] for x in log]
    assert ("label", "Not exported yet for this phase") in [x[:2] for x in log]
    assert not ops.RIDGE_OT_cad_refresh.poll(bpy.context)  # nothing to refresh yet
    out = tmp_path / "site.dxf"
    assert bpy.ops.ridge.cad_export(filepath=str(out)) == {"FINISHED"}
    got = cadexport.read_dxf(out)
    assert got["entities"] and any(name.startswith("L-TOPO-") for name in got["layers"])
    assert ops.RIDGE_OT_cad_refresh.poll(bpy.context) and SESSION.dxf.cad_export_path() == out
    out.unlink()
    assert bpy.ops.ridge.cad_refresh() == {"FINISHED"} and out.exists()
    log.clear()
    ui.RIDGE_PT_exports.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    labels = [x[1] for x in log if x[0] == "label"]
    assert any("site.dxf" in t for t in labels) and any("Not drawn by this version yet" in t for t in labels)


def test_cross_sections_in_the_office_library_in_blender(opened, tmp_path, monkeypatch):  # noqa: F811
    """0.43 (Fen 261209): Save to office, Bring into project, Update from office, in Lib > Cross-sections."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import panel, plantlibrary, profiles, xsectionlib, xsections

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    p = opened.project
    profiles.save(p, xsections.profile_of(p, "Path 6", xsections.default(p)))
    lists.sync()
    assert lists.select("xsections", "Path 6")
    assert bpy.ops.ridge.list_action(key="xsections", action="xsection_push") == {"FINISHED"}
    lib = xsectionlib.library()
    assert "Path 6" in lib.rows
    lib.rows["Trail 4"] = dict(lib.rows["Path 6"])
    lib.write()
    lists.sync()
    assert lists.select("xsections", panel.OFFICE_ROW + "Trail 4")
    assert bpy.ops.ridge.list_action(key="xsections", action="xsection_pull") == {"FINISHED"}
    assert profiles.get(p, "Trail 4") is not None and lists.current("xsections") == "Trail 4"
