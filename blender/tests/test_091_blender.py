"""0.91.0 in Blender: the Views tab, the tab that needs attention, the search, the pop-up menu's second tier, Click
for options on Ctrl+Shift+T and ended by any key, Interface's carets."""

import inspect
from types import SimpleNamespace

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_views_tab_and_the_search(opened):  # noqa: F811
    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    wm = bpy.context.window_manager
    items = [i.identifier for i in wm.bl_rna.properties["ridge_tab"].enum_items]
    assert items[:2] == ["general", "views"]
    assert "prop_enum" in inspect.getsource(ui._draw_tabs) and "alert" in inspect.getsource(ui._draw_tabs)
    wm.ridge_search = "smoothing"
    found = panel.search(wm.ridge_search, "blender")
    assert found and found[0].text == "Smoothing"
    res = bpy.ops.ridge.go_to_found(section=found[0].section, row=found[0].row)
    assert res == {"FINISHED"} and wm.ridge_tab == "geo" and wm.ridge_search == ""
    bpy.ops.ridge.go_to_found(section="work_area", row="")
    assert wm.ridge_tab == "views"


def test_the_pop_up_menu_lists_a_tabs_sections(opened):  # noqa: F811
    from ridge_blender import ridge_menu

    for k in ("general", "views", "geo", "bio", "anthro", "lib"):
        assert hasattr(bpy.types, f"RIDGE_MT_tab_{k}")
    wm = bpy.context.window_manager
    assert bpy.ops.ridge.show_tab(tab="views") == {"FINISHED"} and wm.ridge_tab == "views"
    # (0.105.30: a plain menu, each tab with its sections as a menu beside it; it was a pie)
    assert "RIDGE_MT_tab_" in inspect.getsource(ridge_menu.RIDGE_MT_tabs.draw)


def test_click_for_options_its_key_and_what_ends_it(opened):  # noqa: F811
    from ridge_blender import hud_view

    kc = bpy.context.window_manager.keyconfigs.addon
    km = kc.keymaps.get("3D View") if kc else None
    if km is not None:
        kmi = [k for k in km.keymap_items if k.idname == "ridge.hud_toggle"]
        # (0.105.30, Fen 261223: "Alt ~ for the info menu"; it was Ctrl+Shift+T)
        assert kmi and kmi[0].type == "ACCENT_GRAVE" and kmi[0].alt and not kmi[0].ctrl and not kmi[0].shift
    ev = SimpleNamespace
    assert hud_view.ends(ev(type="RIGHTMOUSE", value="PRESS"))
    assert hud_view.ends(ev(type="ESC", value="PRESS")) and hud_view.ends(ev(type="A", value="PRESS"))
    assert not hud_view.ends(ev(type="LEFTMOUSE", value="PRESS"))  # (a click picks)
    assert not hud_view.ends(ev(type="MOUSEMOVE", value="NOTHING")) and not hud_view.ends(ev(type="LEFT_SHIFT",
                                                                                             value="PRESS"))  # fmt: skip
    wm = bpy.context.window_manager
    wm.ridge_hud_on = True
    res = hud_view.RIDGE_OT_hud_watch.modal(SimpleNamespace(), SimpleNamespace(window_manager=wm), ev(type="B",
                                                                                                       value="PRESS"))  # fmt: skip
    assert res == {"FINISHED"} and not wm.ridge_hud_on


def test_interface_has_a_caret_and_a_sentence_for_each(opened):  # noqa: F811
    from ridge_blender import ui

    for name in ("RIDGE_PT_popup_menu", "RIDGE_PT_click_options", "RIDGE_PT_readout", "RIDGE_PT_lines"):
        cls = getattr(bpy.types, ui.panel_id(name))
        assert cls.bl_parent_id == ui.panel_id("RIDGE_PT_interface")
        assert "about" in inspect.getsource(getattr(ui, name).draw)
    assert "hud_toggle" not in inspect.getsource(ui.RIDGE_PT_interface.draw)  # (no switch)


def test_a_scanned_building_moved_in_the_view_moves(opened, tmp_path):  # noqa: F811
    """0.91.0 (Fen 261217, moving buildings): until now only a linked architect's building could be moved with G and
    R; any building can, as in QGIS."""
    import numpy as np
    from mathutils import Matrix
    from ridge_blender import scan_view
    from ridge_blender.ridge_core import fromscan
    from ridge_blender.ridge_core.fromscan_sample import house, write_gpkg

    s = opened
    oe, on, oh = s.project.origin
    gp = tmp_path / "pcc.gpkg"
    write_gpkg(gp, [], *house(oe + 20, on + 20, oh))
    fromscan.bring_in_buildings(s.project, fromscan.open_run(gp), as_="ifc")
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    b = fromscan.scanned(s.project, "building")[0]
    parts = [o for o in bpy.data.objects if o.get(scan_view.BUILDING) == b.GlobalId]
    assert parts
    before = fromscan.footprint(s.project, b)
    m = Matrix.Identity(4)
    m.translation = (6.0 * s.scale, -2.0 * s.scale, 0.0)
    for o in parts:  # (0.105.35: its origin is under the building: the move is put on top of where it is)
        o.matrix_world = m @ o.matrix_world
    assert s.pending_edits().get("buildings moved") == 1
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    after = fromscan.footprint(s.project, b)
    c0, c1 = np.array(before.centroid.coords[0]), np.array(after.centroid.coords[0])
    assert np.allclose(c1 - c0, (6.0, -2.0), atol=1e-2)
    assert not s.pending_edits().get("buildings moved")
