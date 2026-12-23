"""0.56 in Blender (Fen 261212): spot elevations by clicking on the terrain, Labels' own checkbox, the Exports
section with its two carets, carets on Phases and Design states, Refresh in the foreground unless asked, and the
project opened once at start."""

from types import SimpleNamespace

import bpy
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def _event(kind, value="PRESS", x=50, y=50):
    return SimpleNamespace(type=kind, value=value, mouse_x=x, mouse_y=y)


def test_spot_elevations_where_you_click_on_the_terrain(opened, monkeypatch):  # noqa: F811
    """Fen 261212: "the only two options to add a spot elevation label are on the 3D cursor or vertex/station. Id
    love to have the option to just click on the terrain, like in QGIS". A third entry in the + menu; each click in
    the view puts a spot on the ground there, until Esc or a right click; a click in the sidebar is Blender's."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import panel

    s = opened
    sc = s.scale
    log = []
    lists.RIDGE_MT_add_spot.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)
    assert [x[1] for x in log if x[0] == "operator"] == [
        "ridge.spot_click", "ridge.spot_at_cursor", "ridge.spot_on_selected"]  # fmt: skip
    assert panel.LABELS["spot_click_terrain"] == "Click on the terrain"
    where = iter([(5.0, 5.0), (12.0, -3.0)])
    monkeypatch.setattr(lists, "_spot_ground", lambda ctx, r, rv, mouse: (*(q * sc for q in next(where)), 0.0))
    region = SimpleNamespace(x=0, y=0, width=800, height=600)
    area = SimpleNamespace(header_text_set=lambda t: None, tag_redraw=lambda: None)
    ctx = SimpleNamespace(area=area, window=SimpleNamespace(cursor_modal_restore=lambda: None))
    op = SimpleNamespace(_region=region, _rv3d=None, placed=0, report=lambda *a: None)
    op._end = lambda c: lists.RIDGE_OT_spot_click._end(op, c)
    modal = lists.RIDGE_OT_spot_click.modal
    modal = getattr(modal, "__wrapped__", modal)  # (the undo watcher's wrapping needs a real operator)
    before = len(lists._items_raw("spots"))
    assert modal(op, ctx, _event("MOUSEMOVE", "NOTHING")) == {"PASS_THROUGH"}  # (the view still turns)
    # (in the sidebar: Blender's click; 0.105.39: and the tool ends there, see test_10539_blender)
    assert "PASS_THROUGH" in modal(op, ctx, _event("LEFTMOUSE", x=900))
    assert modal(op, ctx, _event("LEFTMOUSE")) == {"RUNNING_MODAL"}
    assert modal(op, ctx, _event("LEFTMOUSE", "RELEASE")) == {"RUNNING_MODAL"}
    assert modal(op, ctx, _event("LEFTMOUSE")) == {"RUNNING_MODAL"}  # (it keeps placing)
    items = lists._items_raw("spots")
    assert len(items) == before + 2 and op.placed == 2
    assert all(it.info and it.info != "–" and not it.error for it in items[-2:])  # (each reads the ground there)
    assert len(s.spot_texts) == before + 2
    assert modal(op, ctx, _event("ESC")) == {"FINISHED"}
    assert len(lists._items_raw("spots")) == before + 2


def test_labels_has_a_checkbox_of_its_own(opened):  # noqa: F811
    """Fen 261212: "Under general, the "Labels" carrot menu should also have a check box toggle Like the rest":
    off, the spot elevations are not drawn over the view; on, they are back (nothing is deleted)."""
    from ridge_blender import labels, switches, ui
    from ridge_blender.ridge_core import panel

    s = opened
    assert panel.SHOW_SWITCHES["labels"] == ("spot_elevations",)
    log = []
    me = SimpleNamespace(layout=_Layout(log), bl_order=ui.RIDGE_PT_labels.bl_order,
                         bl_label=ui.RIDGE_PT_labels.bl_label, bl_parent_id="")  # fmt: skip
    ui.RIDGE_PT_labels.draw_header(me, bpy.context)  # (asserts the property exists)
    g = s.spots.add_spot(xy=(5.0, 5.0))
    s.build_spots()
    lines, texts = labels.spot_marks()
    assert len(lines) == 3 and len(texts) == 1
    setattr(bpy.context.scene, switches.prop("labels"), False)
    assert labels.spot_marks() == ([], [])
    assert len(s.spot_lines) == 3 and s.project.model.by_guid(g) is not None  # (kept: only not drawn)
    setattr(bpy.context.scene, switches.prop("labels"), True)
    assert len(labels.spot_marks()[0]) == 3


def test_exports_has_its_own_caret_above_advanced_and_the_lists_have_carets(opened):  # noqa: F811
    """Fen 261212: "Under General, at the bottom just above Advanced ... a carrot menu panel called "Exports" and
    move the DXF export ... and the AR exports to their own carrot submenus under that "exports" menu? Also can
    phases and design states under General have carrot menus so they can be minimized?\""""
    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    tab = panel.TAB_SECTIONS["general"]
    assert tab[-3:] == ("exports", "imports", "advanced")  # (0.105.15, Fen 261222: Advanced always at the bottom)
    assert panel.section("exports").rows == ("cad_export", "ar")
    assert "cad_export" not in panel.section("general").rows and "ar" not in panel.section("advanced").rows
    assert panel.EXPORT_CARETS == {"cad_export": "Linework (DXF)", "ar": "AR"}
    assert ui.RIDGE_PT_exports.bl_label == "Exports" and "DEFAULT_CLOSED" in ui.RIDGE_PT_exports.bl_options
    # (0.105.18: Import's own Ridge Points is described between Import and Advanced; it is drawn inside Import)
    assert ui.RIDGE_PT_exports.bl_order == ui.RIDGE_PT_advanced.bl_order - 3
    assert hasattr(bpy.types, ui.panel_id("RIDGE_PT_exports"))

    class Carets(_Layout):  # (which carets are asked for, and whether closed at first)
        def _call(self, name, *a, **k):
            if name == "panel":
                self.log.append(("panel", a[0], k.get("default_closed")))
            return super()._call(name, *a, **k)

    log = []
    ui.RIDGE_PT_exports.draw(SimpleNamespace(layout=Carets(log)), bpy.context)
    assert [x for x in log if x[0] == "panel"] == [
        ("panel", "ridge_export_cad_export", True), ("panel", "ridge_export_ar", True)]  # fmt: skip
    ops = [x[1] for x in log if x[0] == "operator"]
    assert ops[:2] == ["ridge.cad_export", "ridge.cad_refresh"] and {"ridge.ar_usdz", "ridge.ar_ifc"} <= set(ops)
    said = [x[1] for x in log if x[0] == "label"]
    assert said[0] == "Linework (DXF)" and "AR" in said
    # Advanced no longer draws them
    log = []
    ui.RIDGE_PT_advanced.draw(SimpleNamespace(layout=Carets(log)), bpy.context)
    assert not {"ridge.ar_usdz", "ridge.ar_ifc", "ridge.cad_export"} & {x[1] for x in log if x[0] == "operator"}
    # General: Phases and Design states each under a caret, closed at first (0.105.31; open until then)
    log = []
    ui.RIDGE_PT_general.draw(SimpleNamespace(layout=Carets(log)), bpy.context)
    assert [x for x in log if x[0] == "panel"] == [
        ("panel", "ridge_general_phases_caret", True), ("panel", "ridge_general_states_caret", True)]  # fmt: skip
    assert not {"ridge.cad_export"} & {x[1] for x in log if x[0] == "operator"}


def test_refresh_waits_in_the_foreground(addon):  # noqa: F811
    """Fen 261212: "when I refresh the entire ridge panel goes away and just one little panel shows the refresh
    status ... would prefer the panels to just stay as they were". 0.56 made the background Refresh a preference,
    off as it came. 0.56.3 takes the preference away (the review of 0.56): while its thread writes the IFC,
    Blender's own save and six timers still read and wrote the model on the main thread; hiding the panel covered
    only the panel."""
    import ridge_blender
    from ridge_blender.session import SESSION

    assert "background_refresh" not in ridge_blender.RidgePreferences.__annotations__
    assert "background_refresh_bonsai" not in ridge_blender.RidgePreferences.__annotations__
    assert SESSION.background_allowed() is False


def test_the_project_is_opened_once_at_start(opened, monkeypatch):  # noqa: F811
    """Fen's diagnostics 261212 showed "Opened ..." twice at every start: Ridge opened the file Bonsai had loaded,
    then the .blend's own reconnect opened it again (everything drawn twice). Open already: left as it is."""
    s = opened
    bpy.context.scene["ridge_path"] = str(s.project.path)
    calls = []
    monkeypatch.setattr(type(s), "open_standalone", lambda self, path: calls.append(path))
    assert bpy.ops.ridge.reconnect() == {"FINISHED"}
    assert calls == []


def test_update_from_zip_takes_a_zip_or_the_folder_it_was_opened_into(addon, tmp_path):  # noqa: F811
    """0.56.4 (Fen 261213, a screenshot: "when I hit the button to update ridge from zip, it doesnt seem zip files"):
    only zips, Blender's manifest and folders are shown, the browser opens on the newest ridge_blender zip in
    Downloads, and anything that is neither a zip nor the plugin's folder is refused in words."""
    from ridge_blender import ops  # noqa: F401 (registered with the add-on)

    (tmp_path / "Site A.blend").write_bytes(b"x")
    assert bpy.ops.ridge.update_addon(filepath=str(tmp_path / "Site A.blend")) == {"CANCELLED"}


def test_a_dem_whose_content_differs_is_offered_in_the_panel(opened, tmp_path):  # noqa: F811
    """0.105.24 (Fen 261222, 0.105.23 on a Mac: "When I try to add the new dem, I get these errors and it still wont
    refresh": the choice to use it anyway was a popup that went when the mouse moved, under a red error). Locate
    DEM… pointed at a file whose content differs ends without an error; Advanced (Terrain) then has a button, "Use
    <its name> anyway", until it is pressed; pressed, the file is the project's DEM. And the Contour interval that
    was Minor contours' own number a second time is not drawn there."""
    from types import SimpleNamespace

    from test_blender import _Layout

    from ridge_blender import ui

    s = opened
    again = tmp_path / "ground_again.tif"
    again.write_bytes(b"the same ground, made again")
    s.dem_offered = str(again)  # (as Locate DEM… leaves it for a file whose content differs: the core's own test)
    assert s.dem_offer() == "ground_again.tif"

    class Texts(_Layout):  # (the stand-in layout, noting each operator's text and each property drawn)
        def _call(self, name, *a, **k):
            if name == "operator":
                self.log.append(("text", a[0], k.get("text", "")))
            elif name == "prop":
                self.log.append(("prop", a[1]))
            out = super()._call(name, *a, **k)
            return Texts(self.log) if isinstance(out, _Layout) else out

    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager,
                          region=SimpleNamespace(width=320))  # fmt: skip
    ui._MEMO.clear()
    ui._terrain_advanced(Texts(log), ctx)
    assert ("text", "ridge.use_dem_anyway", "Use ground_again.tif anyway") in log
    assert ("prop", "contour_interval") not in log and "contour_interval" not in str(log)
    s.dem_offered = ""  # (used, or another file chosen)
    log.clear()
    ui._MEMO.clear()
    ui._terrain_advanced(Texts(log), ctx)
    assert not [x for x in log if x[:2] == ("text", "ridge.use_dem_anyway")]
