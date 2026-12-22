"""The Ridge menu in Blender (0.43, Fen 261209): in the top bar beside Help, on the 3D View's right-click menu, and
the tabs as a pie by the mouse (Ctrl+Shift+R). What is in each is ridge_core.panel's MENU, MENU_TOP and
CONTEXT_MENU, the same as QGIS's; this draws it with Blender's own operators."""

from __future__ import annotations

import bpy

from .ridge_core import panel

# an entry's operator in Blender: (operator, icon, properties); a switch is (None, icon, data path)
OPS = {
    "refresh": ("ridge.refresh", "FILE_REFRESH", {}),
    "undo": ("ridge.undo", "LOOP_BACK", {}),
    "redo": ("ridge.redo", "LOOP_FORWARDS", {}),
    "new": ("ridge.new_project", "FILE_NEW", {}),
    "open": ("ridge.open_project", "FILE_FOLDER", {}),
    "reload": ("ridge.reload", "IMPORT", {}),
    "save": ("ridge.save", "FILE_TICK", {}),
    "save_as": ("ridge.save_as", "DUPLICATE", {}),
    "flatten": ("ridge.flatten", "EXPORT", {}),
    "close": ("ridge.close_project", "PANEL_CLOSE", {}),
    "hud": ("ridge.hud_toggle", "EYEDROPPER", {}),
    "station_labels": ("ridge.station_labels", "SMALL_CAPS", {}),
    "work_area_on": ("wm.context_toggle", "SELECT_SET", {"data_path": "scene.ridge_work_area_on"}),
    "sections_on": ("wm.context_toggle", "MOD_BOOLEAN", {"data_path": "scene.ridge_sections_on"}),
    "cad_export": ("ridge.cad_export", "EXPORT", {}),
    "cad_refresh": ("ridge.cad_refresh", "FILE_REFRESH", {}),
    "sections_menu": ("wm.call_menu", "MENU_PANEL", {"name": "RIDGE_MT_sections"}),
    "tabs_pie": ("wm.call_menu_pie", "MENU_PANEL", {"name": "RIDGE_MT_tabs_pie"}),
    "copy_diagnostics": ("ridge.diagnostics", "COPYDOWN", {}),
    "check_project": ("ridge.check_project", "CHECKMARK", {}),  # (0.104.2)
    "check_fix": ("ridge.check_fix", "TOOL_SETTINGS", {}),
    # (0.104.2) Manual, What's new, Shortcuts, Report a problem: a page in the browser
    "help_manual": ("ridge.help", "HELP", {"entry": "help_manual"}),
    "help_whats_new": ("ridge.help", "INFO", {"entry": "help_whats_new"}),
    "help_shortcuts": ("ridge.help", "EVENT_K", {"entry": "help_shortcuts"}),
    "help_report": ("ridge.help", "URL", {"entry": "help_report"}),
}


def entry(layout, e) -> None:
    """One entry of the menu, drawn as its operator."""
    if e == "-":
        layout.separator()
        return
    if e.startswith("tab:"):
        op = layout.operator("ridge.show_tab", text=panel.menu_label(e))
        op.tab = e[4:]
        return
    op_id, icon, props = OPS[e]
    op = layout.operator(op_id, text=panel.menu_label(e), icon=icon)
    for k, v in props.items():
        setattr(op, k, v)


def open_url(url: str) -> None:
    """A page in the browser (one place, so a test can stand in for it)."""
    bpy.ops.wm.url_open(url=url)


class RIDGE_OT_help(bpy.types.Operator):
    """Open one of Ridge's help pages in the browser"""

    bl_idname = "ridge.help"
    bl_label = "Ridge help"
    bl_options = {"INTERNAL"}
    entry: bpy.props.StringProperty()

    @classmethod
    def description(cls, ctx, props):
        return panel.TIPS.get(props.entry, "")

    def execute(self, ctx):
        from .ridge_core import helpdocs

        try:
            open_url(helpdocs.url(self.entry, "blender"))
        except Exception as e:  # never silently
            self.report({"ERROR"}, f"Couldn't open Ridge's help: {e}")
            return {"CANCELLED"}
        return {"FINISHED"}


class RIDGE_OT_check_project(bpy.types.Operator):
    """Is the file healthy? A report in your browser"""

    bl_idname = "ridge.check_project"
    bl_label = "Check project"
    bl_options = {"INTERNAL"}

    def execute(self, ctx):
        from .session import SESSION

        said, page = SESSION.check_project("blender")
        self.report({"INFO"}, said)
        if page:
            open_url(page)
        return {"FINISHED"}


class RIDGE_OT_check_fix(bpy.types.Operator):
    """Do now what every Save does to keep the file valid"""

    bl_idname = "ridge.check_fix"
    bl_label = "Fix what Check project found"

    def execute(self, ctx):
        from .session import SESSION

        self.report({"INFO"}, SESSION.check_fix())  # (its own step of Undo: HostSession.check_fix)
        return {"FINISHED"}


class RIDGE_OT_show_tab(bpy.types.Operator):
    """Show this tab of the Ridge panel"""

    bl_idname = "ridge.show_tab"
    bl_label = "Ridge tab"
    bl_options = {"INTERNAL"}
    tab: bpy.props.StringProperty()
    sections: bpy.props.BoolProperty(default=False)  # (0.91.0: from the pop-up menu: its sections listed next)

    def execute(self, ctx):
        if self.tab not in dict(panel.TABS):
            self.report({"ERROR"}, f"No tab called “{self.tab}”")
            return {"CANCELLED"}
        ctx.window_manager.ridge_tab = self.tab
        if self.sections and not bpy.app.background and ctx.window is not None:
            try:
                bpy.ops.wm.call_menu(name=f"RIDGE_MT_tab_{self.tab}")
            except RuntimeError as e:  # (no window to show it in, as in the tests: the tab is shown)
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, "the pop-up menu's sections")
        for area in ctx.screen.areas if ctx.screen else []:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D" and not sp.show_region_ui:
                        sp.show_region_ui = True  # (the N-panel open, so the tab is seen)
                area.tag_redraw()
        return {"FINISHED"}


def _sub_class(heading):
    name = "RIDGE_MT_menu_" + "".join(c for c in heading.lower() if c.isalnum())

    def draw(self, ctx):
        for e in dict(panel.MENU)[heading]:
            entry(self.layout, e)

    return type(name, (bpy.types.Menu,), {"bl_idname": name, "bl_label": heading, "draw": draw})


SUBS = [_sub_class(h) for h, _e in panel.MENU]


class RIDGE_MT_menu(bpy.types.Menu):
    """The Ridge menu in the top bar."""

    bl_idname = "RIDGE_MT_menu"
    bl_label = "Ridge"

    def draw(self, ctx):
        for e in panel.MENU_TOP:
            entry(self.layout, e)
        self.layout.separator()
        for cls in SUBS:
            self.layout.menu(cls.bl_idname)
        from .session import SESSION

        if SESSION.project is not None:  # (Blender's own, from before 0.43: the project written out whatever happens)
            self.layout.separator()
            self.layout.operator("ridge.emergency_export", icon="EXPORT")


class RIDGE_MT_tabs_pie(bpy.types.Menu):
    """The pop-up menu (Ctrl+Shift+R): the Ridge panel's tabs as a pie by the mouse; choosing one shows it and lists
    its sections (0.91.0, Fen 261217: "when you click on one of them, a second tier menu comes up of all the carrot
    panels under that tab")."""

    bl_idname = "RIDGE_MT_tabs_pie"
    bl_label = "Ridge tabs"

    def draw(self, ctx):
        pie = self.layout.menu_pie()
        for k, label in panel.TABS:
            op = pie.operator("ridge.show_tab", text=label)
            op.tab = k
            op.sections = True


def _tab_menu(tab, label):
    def draw(self, ctx):
        from . import ui

        by_title = dict(ui.section_panels())
        col = self.layout
        for _key, title in dict((t, s) for t, _l, s in panel.popup_tabs("blender"))[tab]:
            pid = by_title.get(title)
            if pid is not None:
                col.operator("ridge.open_section", text=title).panel = pid

    return type(f"RIDGE_MT_tab_{tab}", (bpy.types.Menu,), {"bl_idname": f"RIDGE_MT_tab_{tab}", "bl_label": label,
                                                          "draw": draw})  # fmt: skip


TAB_MENUS = tuple(_tab_menu(k, label) for k, label in panel.TABS)


def draw_topbar(self, ctx):
    self.layout.menu(RIDGE_MT_menu.bl_idname)


def draw_context(self, ctx):
    """Ridge's entries at the end of the 3D View's right-click menu."""
    lay = self.layout
    lay.separator()
    col = lay.column()
    col.label(text="Ridge")
    for e in panel.CONTEXT_MENU:
        entry(col, e)


CLASSES = (RIDGE_OT_show_tab, RIDGE_OT_help, RIDGE_OT_check_project, RIDGE_OT_check_fix, *SUBS, RIDGE_MT_menu,
           RIDGE_MT_tabs_pie, *TAB_MENUS)  # fmt: skip
_KEYMAPS = []


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_editor_menus.append(draw_topbar)
    bpy.types.VIEW3D_MT_object_context_menu.append(draw_context)
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm else None
    if kc:
        km = kc.keymaps.new(name="3D View", space_type="VIEW_3D")
        kmi = km.keymap_items.new("wm.call_menu_pie", "R", "PRESS", ctrl=True, shift=True)
        kmi.properties.name = RIDGE_MT_tabs_pie.bl_idname
        _KEYMAPS.append((km, kmi))


def unregister():
    for km, kmi in _KEYMAPS:
        try:
            km.keymap_items.remove(kmi)
        except Exception:  # noqa: BLE001,S110 (gone with its keyconfig)
            pass
    _KEYMAPS.clear()
    bpy.types.TOPBAR_MT_editor_menus.remove(draw_topbar)
    bpy.types.VIEW3D_MT_object_context_menu.remove(draw_context)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
