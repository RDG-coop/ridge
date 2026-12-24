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
    km = bpy.context.window_manager.keyconfigs.addon.keymaps.get("Window")  # (0.105.45: wherever the mouse is)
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


def test_a_solar_clearings_secondary_sun_is_a_second_set_of_lines(opened):  # noqa: F811
    """Fen 261223: "under can there be a 'Secondary' Carrot, that has those same five features... and they dont
    impact the clearing or the solar banana, but they draw a separate second preview line"; and "the 'hours of the
    sun' and then ... the sun from and to. Are these two separate options that need a toggle between them?" """
    import shapely
    from test_blender import _Layout

    from ridge_blender import linestyle, lists, solar_view, view
    from ridge_blender.ridge_core import panel

    s = opened
    if s.project.site_latlon() is None:
        s.project.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.build_view()
    lists.sync_list("clearing")
    lists.select("clearing", guid)
    lists.set_option("clearing", guid, "Kind", "solar")
    lists.set_option("clearing", guid, "ShowBanana", True)
    (lines,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA_LINES]
    before = (lines.data.name, len(lines.data.vertices) if hasattr(lines.data, "vertices") else 0)

    def second():
        return [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.SECOND_LINES]

    assert not second()
    s.clearings.clearings_pending = False  # (what was asked so far is not the Secondary's)
    # the Secondary: its line drawn, of a kind and color of its own; the banana and its lines as they were
    lists.set_option("clearing", guid, "ShowSecondaryBanana", True)
    (sec,) = second()
    assert sec.get("ridge_guid") == guid and sec.get(linestyle.LINE_KIND) == "solar_secondary" and sec.show_in_front
    assert solar_view.SECOND_LINES not in view.ELEMENT_KINDS and not s.clearings.clearings_pending
    (lines,) = [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA_LINES]
    assert (lines.data.name, len(lines.data.vertices) if hasattr(lines.data, "vertices") else 0) == before

    def size(o):
        dg = bpy.context.evaluated_depsgraph_get()
        me = o.evaluated_get(dg).to_mesh()
        n = len(me.vertices) if me is not None else 0
        o.evaluated_get(dg).to_mesh_clear()
        return n or len(getattr(o.data, "splines", ())) or len(getattr(o.data, "vertices", ()))

    five = size(sec)
    lists.set_option("clearing", guid, "SecFromMonth", "6")
    lists.set_option("clearing", guid, "SecToMonth", "6")  # (one month of the five: fewer lines, drawn at once)
    (sec,) = second()
    assert 0 < size(sec) < five, (size(sec), five)
    # without the banana: the Secondary's line alone; switched off: gone
    lists.set_option("clearing", guid, "ShowBanana", False)
    assert len(second()) == 1 and not [o for o in bpy.data.objects if o.get("ridge_kind") == solar_view.BANANA]
    lists.set_option("clearing", guid, "ShowSecondaryBanana", False)
    assert not second()
    # the panel: the Secondary's rows in a caret of their own (which rows are shown: the core's test, and seen in
    # a real window); Sun by is set as any other choice
    log = []
    lists._draw_options(_Layout(log), bpy.context, "clearing")
    assert ("label", panel.SECONDARY_GROUP) in log
    lists.set_option("clearing", guid, "SunBy", "window")
    assert dict((f.key, v) for f, v in lists.options("clearing", guid).fields)["SunBy"] == "window"
    assert s.clearings.clearings_pending  # (what is cleared changes: Refresh)


def test_the_next_project_does_not_take_the_last_ones_way_of_cutting(tmp_path):
    """A project closed with the draft cut chosen left the next project opened in the same Blender on the draft cut
    (two test files failed when run in one Blender, each passing alone): what the views did with the last file is
    not the next file's."""
    import shutil

    from ridge_blender.session import SESSION

    ifc = tmp_path / "site.ifc"
    shutil.copyfile(FIXTURE, ifc)
    SESSION.open_standalone(str(ifc))
    assert SESSION.sections.section_exact
    SESSION.sections.section_exact = False
    SESSION.close()
    other = tmp_path / "other.ifc"
    shutil.copyfile(FIXTURE, other)
    SESSION.open_standalone(str(other))
    try:
        assert SESSION.sections.section_exact and not SESSION.sections.section_cutting
    finally:
        SESSION.close()
