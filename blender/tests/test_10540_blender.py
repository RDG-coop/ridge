"""0.105.40 in Blender (Fen 261223): Esc shows every section again, click for options shows the clicked thing's
section alone in the Ridge panel."""

from types import SimpleNamespace

import bpy
import numpy as np
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_esc_shows_every_section_again_only_while_one_is_shown_alone(opened):  # noqa: F811
    """Fen 261223: "I love this thing you did in blender ... shows only that panel in the NPanel, with the 'all
    sections' button ... Could hitting 'Esc' do the same as the All Section button?" Esc is bound to that button's
    operator, which can only run while a section is shown alone: at any other time Esc is Blender's own."""
    import ridge_blender
    from ridge_blender import ui
    from ridge_blender.ridge_core import panel

    assert panel.ALL_SECTIONS_KEY == "Esc" and ridge_blender.blender_key("Esc") == ("ESC", {})
    km = bpy.context.window_manager.keyconfigs.addon.keymaps.get("3D View Generic")  # (over the Ridge panel too)
    [kmi] = [k for k in km.keymap_items if k.idname == "ridge.focus_clear"]
    assert kmi.type == "ESC" and not (kmi.alt or kmi.ctrl or kmi.shift)
    wm = bpy.context.window_manager
    wm.ridge_focus = ""
    assert not ui.RIDGE_OT_focus_clear.poll(bpy.context)  # (nothing shown alone: Esc passes to Blender)
    pid = dict(ui.section_panels())["Hardscape"]
    ui.show_alone(bpy.context, "anthro", pid)
    assert wm.ridge_focus == pid and ui.RIDGE_OT_focus_clear.poll(bpy.context)
    assert bpy.ops.ridge.focus_clear() == {"FINISHED"}
    assert wm.ridge_focus == "" and not ui.RIDGE_OT_focus_clear.poll(bpy.context)


def test_click_for_options_shows_the_things_section_alone_in_the_panel(opened, monkeypatch):  # noqa: F811
    """Fen 261223: "Also when you use the 'click for options' mode could it also do the same thing?" What is
    clicked is picked in its list and its section shown alone in the Ridge panel; no popup by the cursor. A
    vertex's height (one number) is still the small popup."""
    from ridge_blender import hud_view, lists, ui
    from ridge_blender.ridge_core import grading, hardscape, hud

    s = opened
    lin = grading.add_linear(s.project, np.array([[-40.0, -40.0, 1.0], [0.0, -40.0, 2.0], [0.0, 0.0, 3.0]]), "Swale",
                             ZMode="keep")  # fmt: skip
    hid = s.hardscape.add_hardscape(
        hardscape.AREA, "Patio", coords=[(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
    )
    s.build_view()
    for key in ("operations", "hardscape"):
        lists.sync_list(key)
    popped = []
    monkeypatch.setattr(hud_view, "_popup", lambda: popped.append(1))
    wm = bpy.context.window_manager
    panels = dict(ui.section_panels())
    ctx = SimpleNamespace(window_manager=wm, screen=bpy.context.screen)
    for ident, title, tab in ((lin.GlobalId, "Terrain Operations", "geo"), (hid, "Hardscape", "anthro")):
        wm.ridge_focus = ""
        assert hud_view.show(ctx, s.hud.hud_target(ident))
        assert wm.ridge_focus == panels[title] and wm.ridge_tab == tab and not popped
    assert lists.current("hardscape") == hid
    # a vertex: its height in the popup, as before
    wm.ridge_focus = ""
    hud_view.show(ctx, s.hud.hud_target(lin.GlobalId, (0.0, -40.0), 1.0))
    assert hud_view.STATE["target"].key == hud.VERTEX and wm.ridge_focus == "" and len(popped) == 1
