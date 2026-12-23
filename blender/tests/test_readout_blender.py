"""The HUD's readout in Blender (0.28, Fen 261205): a checkbox with a caret at the bottom of General;
on, the volumes and carbon of the selected object and of the whole project are what is written in
the bottom left of the view, kept up to date."""

import bpy
import pytest
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def test_the_hud_sub_panel_and_what_it_writes(opened):  # noqa: F811
    from types import SimpleNamespace

    from ridge_blender import lists, readout_view, ui
    from ridge_blender.ridge_core import assemblies, hardscape, panel

    s = opened
    scene = bpy.context.scene
    # the sub-panel: under Interface (0.31, Fen 261205), at the bottom of General; its checkbox on its title line
    cls = ui.RIDGE_PT_readout
    assert cls.bl_label == "HUD" and cls.bl_parent_id == ui.panel_id("RIDGE_PT_interface")
    # (0.40, Fen 261209: Interface is a caret of its own in the General tab, after Working Together)
    assert not getattr(ui.RIDGE_PT_interface, "bl_parent_id", "")
    assert ui.RIDGE_PT_interface.bl_order > ui.RIDGE_PT_team.bl_order
    assert panel.section("readout").parent == "interface" and panel.tab_of("readout") == "general"
    log = []
    cls.draw_header(SimpleNamespace(layout=_Layout(log)), bpy.context)
    cls.draw(SimpleNamespace(layout=_Layout(log)), bpy.context)  # (the stand-in checks every property is there)
    assert ("operator", "ridge.info", "INFO") in log  # the line saying where the figures are from
    assert all(hasattr(scene, f"ridge_{k}") for k in ("readout", "readout_level", *panel.READOUT_SWITCHES))

    # off: nothing written; on: the project (nothing built of layers yet)
    assert not scene.ridge_readout and readout_view.refresh() == []
    scene.ridge_readout = True
    assert s.readout.readout_on and readout_view.STATE["lines"]  # (this site has grading: its row; no assembly's yet)
    assert not [r for r in readout_view.STATE["lines"] if r[0] == "Concrete walk"]

    def walk(rows):
        return next(r for r in rows if r[0] == "Concrete walk")

    # a concrete terrace: its row follows at the next look, with no refresh asked for
    assemblies.add_starter(s.project)
    hid = s.hardscape.add_hardscape(
        hardscape.AREA, "Terrace", coords=[(0, 0, 0), (20, 0, 0), (20, 10, 0), (0, 10, 0), (0, 0, 0)]
    )
    lists.sync_list("hardscape")
    hid = s.hardscape.set_hardscape_option(hid, "Assembly", assemblies.find(s.project, "Concrete walk").GlobalId)
    # 0.29 (Fen 261205): a small table: the assembly, the selected one's volume and carbon, the project's
    lines = readout_view.refresh()
    assert lines[0][0] == "Assembly" and walk(lines) == ["Concrete walk", "-", "-", "4.9", "1.0 t"]

    bpy.ops.ridge.refresh()
    bpy.ops.object.select_all(action="DESELECT")
    obj = next(o for o in bpy.data.objects if o.get("ridge_guid") == hid)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    assert readout_view.selected_guid() == hid
    lines = readout_view.refresh()
    assert walk(lines) == ["Concrete walk", "4.9", "1.0 t", "4.9", "1.0 t"]
    assert "Total" in [r[0] for r in lines] and "Grading" in [r[0] for r in lines]
    scene.ridge_readout_selected = False
    assert readout_view.STATE["lines"][0] == ["Assembly", "Project yd³", "Project CO2e"]
    scene.ridge_readout_selected = True
    scene.ridge_readout_level = "high"
    assert walk(readout_view.STATE["lines"])[-1] == "1.5 t"
    # its text size and background, to play with; the pop-up menu's caret under it
    scene.ridge_readout_text_size = 18
    scene.ridge_readout_opacity = 0.5
    scene.ridge_readout_background = (0.2, 0.1, 0.0)
    assert (
        s.readout.readout_text_size == 18
        and s.readout.readout_opacity == 0.5
        and s.readout.readout_background[0] == pytest.approx(0.2)
    )
    # (0.91.0, Fen 261217: Click for options under its own caret, no switch: its key starts it)
    assert ui.RIDGE_PT_click_options.bl_parent_id == ui.panel_id("RIDGE_PT_interface")
    assert panel.LABELS["hud"] == "Click for options"
    scene.ridge_readout_level = "typical"
    scene.ridge_readout = False
    assert not s.readout.readout_on and readout_view.STATE["lines"] == [] and readout_view.STATE["handle"] is None
