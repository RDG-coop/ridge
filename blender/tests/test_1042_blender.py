"""0.104.2 in Blender (the outside review of 0.102.0, Fen 261220): the Firm in General, Help and Check project in the
Ridge menu."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_firm_help_and_check_project(opened, tmp_path, monkeypatch):  # noqa: F811
    from ridge_blender import ridge_menu
    from ridge_blender.ridge_core import firm, panel, plantlibrary

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(plantlibrary, "folder_setting", lambda: "")
    wm = bpy.context.window_manager
    wm.ridge_firm_Name = "Example Landscape Studio"
    wm.ridge_firm_Email = "office@example.com"
    assert firm.get()["Name"] == "Example Landscape Studio" and wm.ridge_firm_Email == "office@example.com"
    from ridge_blender import ui as _ui

    assert getattr(bpy.types, _ui.panel_id("RIDGE_PT_firm")).bl_label == panel.section("firm").title
    opened = []
    monkeypatch.setattr(ridge_menu, "open_url", opened.append)
    for e in ("help_manual", "help_whats_new", "help_shortcuts", "help_report"):
        assert ridge_menu.OPS[e][0] == "ridge.help"
        assert bpy.ops.ridge.help(entry=e) == {"FINISHED"}
    assert opened[0].startswith("file:") and opened[-1].startswith("https://github.com/")
    assert bpy.ops.ridge.check_project() == {"FINISHED"} and "check-project" in opened[-1]
    assert bpy.ops.ridge.check_fix() == {"FINISHED"}
