"""The Ridge menu in Blender (0.43, Fen 261209): the top bar, the right-click menu, the tabs' pie (Ctrl+Shift+R),
the same entries as QGIS (ridge_core.panel.MENU)."""

from types import SimpleNamespace

import bpy
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def test_the_ridge_menu_and_the_tabs_pie(opened):  # noqa: F811
    from ridge_blender import ridge_menu
    from ridge_blender.ridge_core import panel

    # every entry has its operator in Blender, and each operator is there
    for e in (*panel.MENU_TOP, *panel.CONTEXT_MENU, *(x for _h, es in panel.MENU for x in es)):
        if e == "-" or e.startswith("tab:"):
            continue
        op = ridge_menu.OPS[e][0]
        mod, _, name = op.partition(".")
        assert hasattr(getattr(bpy.ops, mod), name), op
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=bpy.context.window_manager)
    ridge_menu.RIDGE_MT_menu.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ("operator", "ridge.refresh") in [x[:2] for x in log]
    for cls in ridge_menu.SUBS:
        cls.draw(SimpleNamespace(layout=_Layout(log)), ctx)
    ops = [x[1] for x in log if x[0] == "operator"]
    assert {"ridge.save", "ridge.cad_export", "ridge.show_tab", "ridge.diagnostics", "wm.call_menu"} <= set(ops)
    log.clear()
    ridge_menu.draw_context(SimpleNamespace(layout=_Layout(log)), ctx)
    assert ops.count("ridge.show_tab") == 6 and ("label", "Ridge") in log
    # a tab chosen from the menu or the pie
    wm = bpy.context.window_manager
    wm.ridge_tab = "general"
    assert bpy.ops.ridge.show_tab(tab="bio") == {"FINISHED"} and wm.ridge_tab == "bio"
    assert hasattr(bpy.types, "RIDGE_MT_tabs") and hasattr(bpy.types, "RIDGE_MT_menu")  # (0.105.30: a menu)
    wm.ridge_tab = "general"
    # its contents as plain text, for Fen to edit
    text = panel.menu_outline()
    assert text.startswith("- Ridge\n  - Refresh\n  - Undo\n  - Redo\n  - Project\n    - New project…")
