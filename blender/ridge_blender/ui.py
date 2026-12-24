"""Ridge's interface: native panels in the 3D viewport's N-panel ("Ridge" tab).

Each section is its own panel, like Blender's View tab: a box with the arrow at the
left of its title. Ctrl+click a panel's title to open it and close all the others
(a built-in Blender shortcut). The same sections, in the same order, are used in
Ridge for QGIS.
"""

import os

import bpy

from . import analysis_view, lists
from .ridge_core import log as ridge_log
from .ridge_core import panel, plantlife
from .session import SESSION, bonsai_tool

# (0.105.30: Blender 5.3 has no MOD_BOUNDARY; the first of these it has)
BOUNDARY_ICON = lists._icon("MOD_BOUNDARY", "PIVOT_BOUNDBOX", "SELECT_SET")


def focus_of(ctx) -> str:
    """The one section shown alone in the panel (its panel's id), "" for every section of the tab (0.105.30)."""
    pid = str(getattr(ctx.window_manager, "ridge_focus", "") or "")
    return pid if pid and hasattr(bpy.types, pid) else ""


def focused_away(cls, ctx) -> bool:
    """Whether a section is left out because one is shown alone (in the Ridge caret, which stays: draw_alone)."""
    return bool(focus_of(ctx)) and cls.__name__ != "RIDGE_PT_bar"


class _Ridge:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Ridge"

    @classmethod
    def in_tab(cls, ctx) -> bool:
        """Whether this section is in the tab picked above the sections (0.40, Fen 261209); a sub-panel goes
        with its parent."""
        if getattr(cls, "bl_parent_id", "") or cls.__name__ == "RIDGE_PT_bar":
            return True
        try:
            key = panel.SECTION_KEYS[cls.bl_order]
        except IndexError:
            return True
        tab = getattr(ctx.window_manager, "ridge_tab", "general")
        if SESSION.project is None:  # (nothing open: General, with its Open buttons, whatever the tab)
            tab = "general"
        return panel.tab_of(key) == tab

    @classmethod
    def poll(cls, ctx):
        return cls.in_tab(ctx) and not focused_away(cls, ctx)

    def draw_header(self, ctx):
        """A section's own switch before its title (0.34, Fen 261207), where it has one."""
        if getattr(self, "bl_parent_id", ""):
            return
        try:
            key = panel.SECTION_KEYS[self.bl_order]
        except IndexError:
            return
        if key in panel.SHOW_SWITCHES and panel.section(key).title == self.bl_label:
            from . import switches

            self.layout.prop(ctx.scene, switches.prop(key), text="")
        elif key in panel.HEADER_CHECKS and panel.section(key).title == self.bl_label:
            self.layout.prop(ctx.scene, f"ridge_{panel.HEADER_CHECKS[key]}", text="")  # (0.35: Show terrain)

    def draw_header_preset(self, ctx):
        """The section's info icon at the right of its title (0.18, Fen 261125): hover for its status,
        a warning sign and a few words when something needs doing; click for the details."""
        if (
            getattr(self, "bl_parent_id", "")
            or panel.section(panel.SECTION_KEYS[self.bl_order]).title != self.bl_label
        ):
            return  # (a sub-panel: no icon of its own)
        try:
            key = panel.SECTION_KEYS[self.bl_order]
            n = section_notice(key)
            row = self.layout.row(align=True)
            text = n.short if n.kind in ("warning", "note") else ""
            sub = row.row(align=True)
            sub.alert = n.kind == "warning"
            op = sub.operator("ridge.section_info", text=text, icon="ERROR" if n.kind == "warning" else "INFO",
                              emboss=False)  # fmt: skip
            op.key = key
        except Exception as e:  # never silently (and never without the panel)
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "a section's info icon")


# What the panels show that takes reading the model (Fen 261201: the carets opened and closed in
# jerks: Blender redraws every panel on each frame of the animation, and Terrain alone took 0.2 s
# on his file, mostly its info icon and zone summary). Kept until something changes: a Ridge
# operator, a rebuild, or any change in the scene (depsgraph), and at most a couple of seconds.
_MEMO = {}
GENERATION = [0]
MEMO_SECONDS = 10.0  # (was 2: on a big project the panel was worked out again all the time)


def changed() -> None:
    """Something changed: what the panels show is worked out again."""
    GENERATION[0] += 1


def memo(key, build, at_most=0.0):
    """What a panel shows, worked out once and remembered until something changes (or MEMO_SECONDS
    pass). at_most: worked out again no more often than every at_most seconds even while things keep
    changing (the panel is redrawn once that time is up), for what takes a while on a big project
    (Fen 261203: with the N panel open Blender froze for seconds every few seconds)."""
    import time

    now = time.monotonic()
    hit = _MEMO.get(key)
    if hit is not None and hit[0] == GENERATION[0] and now - hit[1] < MEMO_SECONDS:
        return hit[2]
    if hit is not None and now - hit[1] < at_most:
        _redraw_later(at_most - (now - hit[1]))
        return hit[2]
    from .ridge_core import log as ridge_log

    with ridge_log.timed(f"working out the panel's {key}", slow=SLOW_DRAW):
        value = build()
    _MEMO[key] = (GENERATION[0], time.monotonic(), value)
    return value


SLOW_DRAW = 0.25  # seconds: a panel's part slower than this to work out is noted in Copy diagnostics


def _redraw_later(seconds):
    if bpy.app.timers.is_registered(_redraw_now):
        return
    bpy.app.timers.register(_redraw_now, first_interval=max(seconds, 0.05))


def _redraw_now():
    for win in getattr(bpy.context.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return None


def watch(classes) -> None:
    """Ridge's operators mark a change when they finish, so the panels' remembered values are
    read again at once (and not only after a couple of seconds). A panel that takes long to draw
    says so in Copy diagnostics (Fen 261203: "a refresh pinwheel every 3-4 seconds")."""
    for cls in classes:
        if isinstance(cls, type) and issubclass(cls, bpy.types.Panel):
            for name in ("draw", "draw_header"):
                fn = cls.__dict__.get(name)
                if fn is not None and not getattr(fn, "_ridge_timed", False):
                    timed = _timed_draw(fn, f"drawing {cls.__name__}.{name}")
                    timed._ridge_timed = True
                    setattr(cls, name, timed)
            continue
        if not (isinstance(cls, type) and issubclass(cls, bpy.types.Operator)):
            continue
        for name in ("execute", "invoke", "modal"):
            fn = cls.__dict__.get(name)
            if fn is None or getattr(fn, "_ridge_watched", False):
                continue
            wrapped = _watched(fn, name)
            wrapped._ridge_watched = True
            setattr(cls, name, wrapped)


def _timed_draw(fn, doing):
    import functools

    from .ridge_core import log as ridge_log

    def wrapped(self, context):
        with ridge_log.timed(doing, slow=SLOW_DRAW):
            try:
                return fn(self, context)
            except Exception as e:
                # (0.105.39: an error while a panel is drawn went to Blender's console alone; the same error at
                # every redraw is counted in the file, not repeated)
                ridge_log.uncaught(type(e), e, e.__traceback__, "ridge")
                raise

    return functools.wraps(fn)(wrapped)


def _watched(fn, name):
    """fn, then changed(); with the same arguments, as Blender checks how many there are."""
    import functools

    if name == "execute":

        def wrapped(self, context):
            try:
                return fn(self, context)
            finally:
                changed()
    else:

        def wrapped(self, context, event):
            try:
                return fn(self, context, event)
            finally:
                changed()

    return functools.wraps(fn)(wrapped)


def pending_edits() -> dict:
    """The edits waiting for a Refresh, worked out once for every panel that shows them (each
    section's info icon, the bar, the status line: Fen 261203, the freeze was each of them looking
    through every object on every redraw) and at most every couple of seconds."""
    if SESSION.project is None:
        return {}
    return memo(("pending_edits", id(SESSION.project)), lambda: dict(SESSION.pending_edits()), at_most=2.0)


def section_notice(key):
    """ridge_core.panel.section_notice for Blender's session (its own notes added)."""
    return memo(("notice", key, id(SESSION.project)), lambda: _section_notice(key))


def _section_notice(key):
    pend = {}
    if SESSION.project is not None:
        try:
            for k, v in pending_edits().items():
                n = sum(v) if isinstance(v, (tuple, list)) else int(v or 0)
                if n:
                    pend[k.replace("_", " ")] = n
        except Exception as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "reading edits for the info icons")
    n = panel.section_notice(SESSION if SESSION.project is not None else None, key, "blender", pend)
    if key == "terrain" and getattr(SESSION, "background_note", ""):
        n.details.append(SESSION.background_note)
    if key == "planting" and SESSION.project is not None:
        n.details.append("+ adds a plant at the 3D cursor; a mesh put in Planting is a plant too (its name the kind)")
    return n


DISK_CHANGED = [False]  # (0.61.0) what the last look at the file on disk found: ui's to draw, never worked out here


class RIDGE_PT_bar(_Ridge, bpy.types.Panel):
    """The Ridge caret at the very top, with the tabs as its last rows (0.40, Fen 261209: "one carrot at the
    absolute top ... when minimized it just says Ridge"): the icons and the IFC's saved status in a few words (the
    bar of 0.18); Phase and State side by side; the Timeline's Year and Section Views' switch."""

    bl_label = panel.top_title()  # (0.105.24: "Ridge 0.105.24", the version always in sight)
    bl_order = 0  # (registered before General, which shares the order)
    bl_options = set()

    def draw_header(self, ctx):
        pass

    def draw_header_preset(self, ctx):
        pass

    def draw(self, ctx):
        col = self.layout.column(align=True)
        row = col.row(align=True)
        if SESSION.busy:
            row.label(text=SESSION.busy, icon="TIME")
            return
        left = row.row(align=True)
        _draw_toolbar(left, ctx, panel.BAR_LEFT)
        if SESSION.project is not None:
            try:

                def status():
                    pend = {k.replace("_", " "): v for k, v in pending_edits().items() if v}
                    line = SESSION.status_line(getattr(SESSION, "saving", False), pend)
                    ATTENTION[0] = panel.attention_tab(line)  # (0.91.0: the tab that needs attention)
                    return panel.bar_status(line)

                words = memo("bar_status", status, at_most=2.0)
            except Exception as e:  # never silently: the bar still draws
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, "the top bar's status")
                words = ""
            tail = row.row(align=True)
            tail.alert = words in ("Refresh needed", "Error", "Needs attention")
            tail.label(text=words)
        right = row.row(align=True)
        right.alignment = "RIGHT"
        _draw_toolbar(right, ctx, panel.BAR_RIGHT)
        try:  # 0.105.24 (Fen 261222: updates "right in Ridge"): a newer version in RDG's repository, with Update
            from .ridge_core import __version__, updates

            newer = memo("update_said", lambda: updates.said("blender", __version__), at_most=60.0)
        except Exception as e:  # never in the way of the bar
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the update check")
            newer = ""
        if newer:
            up = col.row(align=True)
            up.label(text=newer, icon="IMPORT")
            up.operator("ridge.update_plugin", text=panel.LABELS["update_plugin"])
        if getattr(SESSION, "undo_said", ""):  # an Undo Ridge could not follow: said, never silently (0.53)
            warn = col.column(align=True)
            warn.alert = True
            lists.info_line(warn, SESSION.undo_said)
        if SESSION.project is None:
            _draw_tabs(self.layout, ctx)
            draw_alone(self.layout, ctx)
            return
        if DISK_CHANGED[0]:  # 0.61.0 (Fen 261214): saved elsewhere since it was opened, as QGIS's bar says
            box = col.box()
            box.alert = True
            box.label(text=panel.LABELS["disk_changed"], icon="ERROR")
            btns = box.row(align=True)
            btns.operator("ridge.reload", text=panel.LABELS["disk_reload"], icon="FILE_REFRESH")
            btns.operator("ridge.disk_keep", text=panel.LABELS["disk_keep"])
        col.separator(factor=0.5)
        pair = col.row(align=True)  # Phase at the left, State at the right (their bin: General)
        # 0.105.39 (Fen 261223: "on the right of design states / iterations, can you add little plus mark to add a
        # new iteration right from there? Same for phases")
        pair.prop(ctx.scene, "ridge_phase", text="")
        pair.operator("ridge.new_phase", text="", icon="ADD")
        pair.prop(ctx.scene, "ridge_state", text="")
        pair.operator("ridge.new_state", text="", icon="ADD")
        last = col.row(align=True)
        split = last.split(factor=0.5, align=True)
        split.prop(ctx.scene, "ridge_tl_years", text=panel.LABELS["top_year"])
        # 0.96.0 (Fen 261219): the season beside the Year; 0.97.0 (Fen 261219: "could season be a slider like the
        # years slide? Each taking half the alloted space?"): its slider, the day it is on its face
        try:
            day = plantlife.day_text(int(ctx.scene.ridge_season))
        except Exception:  # (drawn often: never failing the panel)
            day = ""
        split.prop(ctx.scene, "ridge_season", text=f"{panel.LABELS['top_season']}: {day}", slider=True)
        ticks = col.row(align=True)
        ticks.prop(ctx.scene, "ridge_sections_on", text=panel.LABELS["top_section"])
        ticks.prop(ctx.scene, "ridge_work_area_on", text=panel.LABELS["top_work_area"])
        ticks.prop(ctx.scene, "ridge_plans_on", text=panel.LABELS["top_plan"])
        _draw_search(col, ctx)
        _draw_tabs(self.layout, ctx)
        draw_alone(self.layout, ctx)


ATTENTION = [""]  # the tab that needs attention (0.91.0), worked out with the top bar's status
SEARCH_MOST = 10


def _draw_search(col, ctx):
    """The search (0.91.0, Fen 261217: "a search bar in the top most panel below the year/section/work area that could
    search for features and bring up a list below if found, and then clicking the items brings you to it"): what it
    finds listed under it; a click shows that section's tab and opens the section by the mouse."""
    col.separator(factor=0.5)
    col.prop(ctx.window_manager, "ridge_search", text="", icon="VIEWZOOM", placeholder="Search Ridge…")
    text = ctx.window_manager.ridge_search.strip()
    if not text:
        return
    found = memo(f"search:{text}", lambda: panel.search(text, "blender", most=SEARCH_MOST))
    box = col.box().column(align=True)
    if not found:
        box.label(text="Nothing found")
        return
    for f in found:
        # (0.105.30, Fen 261223: "if the search results can be left aligned instead of center")
        row = box.row()
        row.alignment = "LEFT"
        op = row.operator("ridge.go_to_found", text=f"{f.text}  —  {f.where}", emboss=False)
        op.section, op.row = f.section, f.row


class RIDGE_OT_go_to_found(bpy.types.Operator):
    """Go to what the search found: its tab shown, and its section alone and open in the panel"""

    bl_idname = "ridge.go_to_found"
    bl_label = "Go to"
    bl_options = {"INTERNAL"}

    section: bpy.props.StringProperty()
    row: bpy.props.StringProperty()

    def execute(self, ctx):
        top = panel.section(self.section)
        while top.parent:
            top = panel.section(top.parent)
        by_title = dict(section_panels())
        pid = by_title.get(top.title)
        # 0.105.30 (Fen 261223: "when you select something from that list after searching, it just opens only the
        # correct carrot in the NPanel interface"): no floating panel by the mouse
        show_alone(ctx, panel.tab_of(top.key), pid or "", sub=by_title.get(panel.section(self.section).title, ""))
        ctx.window_manager.ridge_search = ""
        return {"FINISHED"}


def show_alone(ctx, tab: str, pid: str, sub: str = "") -> None:
    """The Ridge panel on `tab`, with the section `pid` (a panel's id) shown alone and open ("" : every section of
    the tab); `sub`: a section inside it to open too. The sidebar is opened if it was hidden, and its Ridge tab
    brought in front where Blender lets a script do so (5.3 does)."""
    wm = ctx.window_manager
    wm.ridge_tab = tab  # (its update lets go of the section shown alone before)
    wm.ridge_focus = pid if pid and hasattr(bpy.types, pid) else ""
    wm.ridge_focus_sub = sub if sub and sub != pid else ""
    for area in ctx.screen.areas if getattr(ctx, "screen", None) else []:
        if area.type == "VIEW_3D":
            for sp in area.spaces:
                if sp.type == "VIEW_3D" and not sp.show_region_ui:
                    sp.show_region_ui = True
            for region in area.regions:  # (the sidebar's Ridge tab in front: Blender 5.3 lets a script say so;
                # seen in a real window, where another tab, Item, was in front)
                if region.type == "UI":
                    try:
                        region.active_panel_category = "Ridge"
                    except (AttributeError, TypeError, RuntimeError):  # (an older Blender: the tab is clicked)
                        pass
            area.tag_redraw()


class _As:
    """A section's panel class drawn into another layout: what its draw reads of `self` (its layout, and the
    class's own values and functions)."""

    def __init__(self, cls, layout):
        self._cls, self.layout = cls, layout

    def __getattr__(self, name):
        import inspect

        v = inspect.getattr_static(self._cls, name)
        if isinstance(v, (classmethod, staticmethod)) or inspect.isfunction(v):
            return v.__get__(self, self._cls)
        return getattr(self._cls, name)


def draw_alone(lay, ctx) -> None:
    """One section shown alone, open, under the tabs (0.105.30, Fen 261223: "once you click the second tier,
    ideally this would just show that second tier menu as the only carrot open in the NPanel, no need for a pop
    up"; the same from the search). Blender has no call that opens a panel's caret, so the section picked is drawn
    here, whole (the sections inside it as carets), as the last rows of the Ridge caret, and the tab's other
    sections are left out until All sections, or a tab, is clicked. (Drawn in the Ridge caret, not a panel of its
    own: seen in a real window, Blender puts a panel with no title line above every other, the Ridge caret too.)"""
    if not focus_of(ctx) or SESSION.busy:
        return
    cls = getattr(bpy.types, focus_of(ctx))
    lay.separator(factor=0.6)
    head = lay.row(align=True)
    left = head.row(align=True)
    left.alignment = "LEFT"
    try:
        cls.draw_header(_As(cls, left), ctx)
    except Exception as e:  # never silently, never in the way of the section
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, f"the switch of the section shown alone ({cls.__name__})")
    left.label(text=cls.bl_label)
    right = head.row(align=True)
    right.alignment = "RIGHT"
    right.operator("ridge.focus_clear", text="All sections", icon="X")
    if SESSION.project is None and cls.__name__ != "RIDGE_PT_general":
        lay.label(text="Open a project to see this section", icon="INFO")
        return
    try:
        cls.draw(_As(cls, lay.column()), ctx)
    except Exception as e:  # never silently: the Ridge caret's own rows above stay drawn
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, f"drawing {cls.__name__} as the section shown alone")
        lay.label(text=f"Problem: {e}", icon="ERROR")
        return
    for child in _children_of(cls):
        want = getattr(ctx.window_manager, "ridge_focus_sub", "") == child.bl_idname
        header, body = lay.panel(f"ridge_focus_{child.__name__}", default_closed=not want)
        header.label(text=child.bl_label)
        if body is not None:
            try:
                child.draw(_As(child, body), ctx)
                for grand in _children_of(child):
                    h2, b2 = body.panel(f"ridge_focus_{grand.__name__}", default_closed=True)
                    h2.label(text=grand.bl_label)
                    if b2 is not None:
                        grand.draw(_As(grand, b2), ctx)
            except Exception as e:  # never silently
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, f"drawing {child.__name__} in the section shown alone")
                body.label(text=f"Problem: {e}", icon="ERROR")


def _children_of(cls) -> list:
    """The sections inside a section (the panels whose parent it is), in Ridge's order."""
    pid = getattr(cls, "bl_idname", "") or cls.__name__
    return [c for c in CLASSES if isinstance(c, type) and issubclass(c, bpy.types.Panel)
            and getattr(c, "bl_parent_id", "") == pid]  # fmt: skip


def redraw_panels(ctx) -> None:
    """Every sidebar of every window drawn again now (not when the mouse next moves over it)."""
    wm = getattr(ctx, "window_manager", None)
    for win in getattr(wm, "windows", None) or ():
        for area in win.screen.areas:
            for region in area.regions:
                if region.type == "UI":
                    region.tag_redraw()


class RIDGE_OT_focus_clear(bpy.types.Operator):
    """Show every section of this tab again"""

    bl_idname = "ridge.focus_clear"
    bl_label = "All sections"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, ctx):
        # (0.105.40, Fen 261223: "Could hitting 'Esc' do the same as the All Section button?": Esc is bound to this,
        # and is Blender's own again whenever no section is shown alone)
        return bool(getattr(ctx.window_manager, "ridge_focus", ""))

    def execute(self, ctx):
        ctx.window_manager.ridge_focus = ""
        ctx.window_manager.ridge_focus_sub = ""
        # 0.105.45 (Fen 261224: "hitting ESC doesnt reliably take the action the 'All Sections' does ... very
        # non-responsive and sometimes only works after hitting it a few times ... should work in both apps no
        # matter where the mouse/cursor is, quickly and immediately"): the key did its work at once, but Blender
        # draws a panel again only when something tells it to, so nothing was seen until the mouse moved over it
        redraw_panels(ctx)
        return {"FINISHED"}


def _draw_tabs(layout, ctx):
    """The tabs, the last rows of the Ridge caret (0.40; 0.43, Fen 261209, a screenshot: "the tabs at top and a
    different width ... the same width and below the top ridge carrot"): General, Geo, Bio, Anthro, Lib, in words;
    the sections below are the picked tab's only. Drawn inside the caret, so they are as wide as its rows and can
    never be put above it (a panel of their own was ordered by Blender, which can keep an older order)."""
    layout.separator(factor=0.6)
    row = layout.row(align=True)
    # 0.91.0 (Fen 261217: the tab that needs attention "be bold"): Blender draws no bold words, so that tab is drawn
    # in its alert color
    for key, label in panel.TABS:
        cell = row.row(align=True)
        cell.alert = key == ATTENTION[0]
        cell.prop_enum(ctx.window_manager, "ridge_tab", key, text=label)
    back = lists.LIB_BACK.get("tab")
    if back and ctx.window_manager.ridge_tab == "lib":  # (came by a pencil: the way back)
        label = dict(panel.TABS)[back]
        layout.operator("ridge.lib_back", text=f"{panel.LABELS['lib_back']} to {label}", icon="BACK")


def _draw_toolbar(row, ctx, keys, text=False):
    icons = dict(TOOLBAR_ICONS)
    for key in keys:
        label = panel.LABELS.get(key, key) if text else ""
        if key == "hud":
            row.operator("ridge.hud_toggle", text=label, icon="EYEDROPPER", depress=ctx.window_manager.ridge_hud_on,
                         emboss=ctx.window_manager.ridge_hud_on or text)  # fmt: skip
        elif key == "refresh":
            row.operator("ridge.refresh", text=label, icon="FILE_REFRESH", emboss=text)
        elif key in ("undo", "redo"):  # 0.53: Blender's own Undo and Redo, which take Ridge's file with them
            row.operator(f"ridge.{key}", text=label, icon="LOOP_BACK" if key == "undo" else "LOOP_FORWARDS",
                         emboss=text)  # fmt: skip
        else:
            op, icon = icons[key]
            row.operator(op, text=label, icon=icon, emboss=text)


class RIDGE_OT_section_info(bpy.types.Operator):
    """A section's status"""

    bl_idname = "ridge.section_info"
    bl_label = "Ridge"
    bl_options = {"INTERNAL"}
    key: bpy.props.StringProperty()

    @classmethod
    def description(cls, ctx, props):
        try:
            return "\n".join(str(x) for x in section_notice(props.key).details)
        except Exception as e:  # never silently
            return f"Its status couldn't be worked out: {e}"

    def invoke(self, ctx, event):
        return ctx.window_manager.invoke_popup(self, width=420)

    def execute(self, ctx):
        return {"FINISHED"}

    def draw(self, ctx):
        n = section_notice(self.key)
        col = self.layout.column(align=True)
        for line in n.details:
            for piece in _wrap(str(line), ctx, limit=12) if line else [""]:
                col.label(text=piece)
        if n.actions:
            row = self.layout.row(align=True)
            for action, label in n.actions:
                if action.startswith("copy:"):
                    row.operator("ridge.copy_text", text=label, icon="COPYDOWN").text = action[len("copy:") :]
                elif action.startswith("url:"):  # (0.103.0: a download page, in the browser)
                    row.operator("wm.url_open", text=label, icon="URL").url = action[len("url:") :]
                else:
                    row.operator("ridge.status_action", text=label).action = action


class RIDGE_OT_copy_text(bpy.types.Operator):
    """Copy this to the clipboard"""

    bl_idname = "ridge.copy_text"
    bl_label = "Copy"
    bl_options = {"INTERNAL"}
    text: bpy.props.StringProperty()

    def execute(self, ctx):
        ctx.window_manager.clipboard = self.text
        self.report({"INFO"}, f"Copied: {self.text}")
        return {"FINISHED"}


class _RidgeSection(_Ridge):
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, ctx):
        # hidden while a Refresh runs (0.9.0); only its tab's sections (0.40)
        return (SESSION.project is not None and not SESSION.busy and cls.in_tab(ctx)
                and not focused_away(cls, ctx))  # fmt: skip


def _wrap(text, ctx, limit=6):
    """Split a message into panel-width lines."""
    import textwrap

    width = max(20, int((ctx.region.width if ctx.region else 300) / 7))
    lines = textwrap.wrap(text, width) or [""]
    return lines[:limit]


def _status_line(col, ctx):
    """The one status line (ridge_core.panel.status_line, as in QGIS): click it for the details and
    any choices (RDG request 0.8.5)."""
    pend = {k.replace("_", " "): v for k, v in pending_edits().items() if v}
    line = SESSION.status_line(getattr(SESSION, "saving", False), pend)
    icon = {"ok": "CHECKMARK", "dirty": "FILE_TICK", "warning": "ERROR", "error": "ERROR", "busy": "TIME"}[line.kind]
    wm = ctx.window_manager
    row = col.row(align=True)
    row.alert = line.kind in ("warning", "error")
    # a caret in front, like every other section, and the state's icon at the end (RDG request 0.8.7)
    caret = "DISCLOSURE_TRI_DOWN" if wm.ridge_status_open else "DISCLOSURE_TRI_RIGHT"
    row.prop(wm, "ridge_status_open", text=line.text, icon=caret, emboss=False, toggle=True)
    end = row.row(align=True)
    end.alignment = "RIGHT"
    end.label(text="", icon=icon)
    if wm.ridge_status_open:
        box = col.box().column(align=True)
        for text in line.details:
            for i, piece in enumerate(_wrap(text, ctx)):
                box.label(text=piece, icon="BLANK1" if i else "INFO")
        if line.actions:
            r = box.row(align=True)
            for action, label, _tip in line.actions:
                r.operator(
                    "ridge.status_action", text=label, icon="RECOVER_LAST" if action == "recover" else "TRASH"
                ).action = action


# Blender's icon for each toolbar entry of ridge_core.panel.TOOLBAR_LEFT
TOOLBAR_ICONS = {
    "new": ("ridge.new_project", "FILE_NEW"),
    "open": ("ridge.open_project", "FILE_FOLDER"),
    "reload": ("ridge.reload", "IMPORT"),
    "save": ("ridge.save", "FILE_TICK"),
    "save_as": ("ridge.save_as", "DUPLICATE"),
    "flatten": ("ridge.flatten", "EXPORT"),
    "close": ("ridge.close_project", "PANEL_CLOSE"),
}


class RIDGE_PT_general(_Ridge, bpy.types.Panel):
    """The rows of ridge_core.panel's "general" section, in the same order as QGIS: a standard
    N-panel with a caret (Fen 0.9.0: "lets just make it back to having a carrot")."""

    bl_label = panel.section("general").title  # "General" in both apps (Fen 261123)
    bl_order = panel.SECTION_KEYS.index("general")

    def draw(self, ctx):
        from .ridge_core import panel

        col = self.layout.column(align=True)
        if SESSION.busy:  # a Refresh in the background (Fen 0.9.0): only its progress, nothing read from the IFC
            col.label(text=SESSION.busy, icon="TIME")
            col.label(text="Keep working: the rest of Ridge's panel is back when it is done", icon="BLANK1")
            return
        p = SESSION.project
        if p is None:
            path = ctx.scene.get("ridge_path")
            if path:
                from .ridge_core import util

                col.label(text=f"This file used {util.file_name(path)}", icon="FILE_REFRESH")
                if not os.path.exists(str(path)):  # (0.105.37: made on another computer: looked for from here)
                    col.operator("ridge.reconnect", text="Find it from this Blender file's folder", icon="VIEWZOOM")
            row = col.row()
            row.scale_y = 1.4
            row.operator("ridge.open_project", icon="FILE_FOLDER")
            if bonsai_tool() is None:
                col.label(text="Bonsai not found: Ridge opens without it", icon="INFO")
            col.operator("ridge.open", text="Open without Bonsai (lightweight)")
            return
        for key in panel.section("general").rows:
            if key in ("toolbar", "status"):  # on the title line (0.18, Fen 261125)
                continue
            elif key == "project":
                col.label(text=os.path.basename(str(p.path)), icon="FILE")
                col.label(text=panel.units_line(p), icon="ORIENTATION_GLOBAL")  # (0.104.2: as QGIS shows them)
                # its centre (0.42, Fen 261209: "list under general under the filename too so I can see whats being
                # used, display as one line that I can copy into Google Maps"); the button copies it
                at = p.latlon_text()
                row = col.row(align=True)
                row.label(text=at or "Latitude and longitude: save once in QGIS", icon="WORLD")
                if at:
                    row.operator("ridge.copy_latlon", text="", icon="COPYDOWN")
                from .session import bonsai_other_file

                other = bonsai_other_file()
                if other:  # (0.105.39: an older project left in this .blend by Bonsai: said, and let go by a button)
                    box = col.box()
                    for line in _wrap(f"Bonsai also loads {other} with this Blender file (an older project left "
                                      "in it). It is not Ridge's project", ctx):  # fmt: skip
                        box.label(text=line, icon="INFO" if line.startswith("Bonsai") else "BLANK1")
                    box.operator("ridge.bonsai_let_go", icon="UNLINKED")
            elif key == "status":
                _status_line(col, ctx)
            elif key in ("phases", "states"):  # 0.45 (Fen 261210): lists; the pulldowns stay above the tabs
                # 0.56 (Fen 261212: "carrot menus so they can be minimized"): each a caret, open at first
                # 0.105.31 (Fen 261223: "Can the phases and design states carrot menus also both be closed by
                # default when you open the general panel?"): closed at first. (Blender keeps a caret's state by
                # its name, so they have new names: one left open under the old name would stay open.)
                header, body = self.layout.panel(f"ridge_general_{key}_caret", default_closed=True)
                header.label(text=panel.GENERAL_CARETS[key])
                if body is not None:
                    lists.draw(body.column(align=True), ctx, key, add_operator=f"ridge.new_{key[:-1]}", rows=4)
            elif key in ("phase", "state"):
                row = col.row(align=True)
                split = row.split(factor=0.22, align=True)
                split.label(text=panel.LABELS[key])
                r = split.row(align=True)
                r.prop(ctx.scene, f"ridge_{key}", text="")
                r.operator(f"ridge.new_{key}", text="", icon="ADD")
                if key == "phase":  # its name and date (Fen 261130)
                    r.operator("ridge.edit_phase", text="", icon="GREASEPENCIL")
                if key == "state":
                    r.operator("ridge.promote", text="", icon="TRIA_UP_BAR")
                r.operator(f"ridge.delete_{key}", text="", icon="TRASH")  # (Fen 261201: a trash can, last)


class RIDGE_PT_terrain(_RidgeSection, bpy.types.Panel):
    """Starting terrain, what is shown, Advanced (Terrain), then the Terrain Operations list (RDG
    request 0.8.5: the same order as QGIS)."""

    bl_label = panel.section("terrain").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("terrain")
    bl_options = set()  # open by default, like QGIS

    def draw(self, ctx):
        from .ridge_core import panel

        col = self.layout.column()
        for key in panel.section("terrain").rows:
            if key == "terrain_mode":  # Fen 0.9.0: at the top of Terrain (split layout, Fen 261123)
                lists.split_row(col, panel.LABELS["terrain_mode"]).prop(
                    ctx.window_manager, "ridge_terrain_mode", expand=True
                )
            elif key == "terrain_texture":  # 0.95.0 (Fen 261218): the terrain's photo-real texture
                row = lists.split_row(col, panel.LABELS["terrain_texture"])
                row.prop(ctx.scene, "ridge_terrain_texture", text="")
                _draw_terrain_looks(col, ctx)
            elif key == "terrain_on":  # Show terrain, at the top (0.18.11, Fen 261201)
                col.prop(ctx.scene, "ridge_terrain_on", text=panel.LABELS["terrain_on"])
            elif key == "start":
                row = lists.split_row(col, panel.LABELS["start"])
                row.prop(ctx.scene, "ridge_start", text="")
                row.menu("RIDGE_MT_update_start", text="", icon="FILE_REFRESH")  # Update (its hover)
            elif key in ("contours_major", "contours_minor"):
                # 0.31 (Fen 261205): a row each: shown, its interval, its labels, beyond the property
                name = key.split("_")[1]
                row = lists.split_row(col, panel.LABELS[key])
                row.prop(ctx.scene, f"ridge_contours_{name}", text="")
                sub = row.row(align=True)
                sub.active = bool(getattr(ctx.scene, f"ridge_contours_{name}"))
                if name == "major":
                    sub.prop(ctx.scene, "ridge_contours_major_every", text="")
                else:
                    prefs = _prefs()
                    if prefs is not None:
                        sub.prop(prefs, "contour_interval", text="")
                sub.prop(ctx.scene, f"ridge_contour_labels_{name}", text="", icon="SYNTAX_OFF")
                sub.prop(ctx.scene, f"ridge_contours_{name}_outside", text="", icon="WORLD")
            elif key == "display":
                # 0.29 (Fen 261205): a row like the others: "Show", Ending or Starting
                lists.split_row(col, panel.LABELS["terrain_show"]).prop(ctx.scene, "ridge_terrain_view", text="")
            elif key == "contour_labels":  # the major (5') and minor (1') contours' labels (0.18.8, Fen 261201)
                # 0.29 (Fen 261205): Major on its row, Minor on the next: a checkbox, then how often
                for name in ("major", "minor"):
                    row = lists.split_row(col, panel.LABELS[f"contour_labels_{name}"])
                    row.prop(ctx.scene, f"ridge_contour_labels_{name}", text="")
                    sub = row.row(align=True)
                    sub.active = getattr(ctx.scene, f"ridge_contour_labels_{name}")
                    sub.prop(ctx.scene, f"ridge_contour_labels_{name}_every", text="")
            elif key == "contours_overlay":  # another terrain's contours, plain black (0.18.8, Fen 261201)
                lists.split_row(col, panel.LABELS["contours_overlay"]).prop(ctx.scene, "ridge_contours_overlay",
                                                                             text="")  # fmt: skip
            elif key == "elevation_colours":  # 0.26 (Fen 261204): the terrain coloured by its elevation
                lists.split_row(col, panel.LABELS["elevation_colours"]).prop(ctx.scene, "ridge_elevation", text="")
                if ctx.scene.ridge_elevation:
                    lists.info_line(col, "Seen in Material Preview or Rendered view")
                    header, body = col.panel("ridge_elevation_advanced", default_closed=True)
                    header.label(text=panel.LABELS["elevation_advanced"])
                    if body is not None:
                        lists._draw_options(body, ctx, "elevation_colours")
                        body.operator("ridge.elevation_reset", text=panel.LABELS["elevation_reset"])
            elif key == "terrain_precision":  # 0.77.0 (Fen 261216: its own caret, just above Advanced)
                header, body = col.panel("ridge_terrain_precision", default_closed=True)
                header.label(text=panel.LABELS["terrain_precision"])
                if body is not None:
                    _terrain_precision(body, ctx)
            elif key == "terrain_advanced":
                header, body = col.panel("ridge_terrain_advanced", default_closed=True)
                header.label(text=panel.LABELS["terrain_advanced"])
                if body is not None:
                    _terrain_advanced(body, ctx)


def _separator_lines() -> bool:
    """Blender 4.2+ draws a line as a separator."""
    return bpy.app.version >= (4, 2, 0)


def _terrain_advanced(layout, ctx):
    """The DEM, zones (changed in QGIS) and the terrain display settings, in the split layout
    (Fen 261123): labels at the left, controls in one column at the right; the contour offset (0.77.0). Terrain
    Precision has its own caret above it since 0.77.0."""
    from .ridge_core import zones

    col = layout.column(align=True)
    text, dem_missing = memo(("dem_status", id(SESSION.project)), SESSION.dem_status)  # the same words as in QGIS
    lists.info_line(col, text, icon="ERROR" if dem_missing else "MESH_GRID")
    row = col.row(align=True)
    offered = SESSION.dem_offer()
    if offered:  # (0.105.24: the file chosen with Locate DEM…, its content different: a button, here until pressed)
        col.operator("ridge.use_dem_anyway", text=f"Use {offered} anyway", icon="CHECKMARK")
        row = col.row(align=True)
    elif dem_missing and memo(("dem_trouble", id(SESSION.project)), SESSION.dem_trouble) == "changed":
        row.operator("ridge.use_dem_anyway", icon="CHECKMARK")  # (0.105.23: there, but written into)
    row.operator("ridge.locate_dem", icon="FILEBROWSER")  # (0.105.23: always there, not only when it is missing)
    row.operator("ridge.collect_sources", icon="PACKAGE")
    # 0.105.25 (Fen 261222: "can we refresh with a new DEM"): another survey of the same ground: chosen, compared
    # (said here), then replaced or let go
    if SESSION.dem_to_replace:
        box = col.box().column(align=True)
        for line in SESSION.dem_replace_said.splitlines():
            lists.info_line(box, line)
        go = box.row(align=True)
        go.operator("ridge.replace_dem", text="Replace the DEM", icon="CHECKMARK").step = "go"
        go.operator("ridge.replace_dem", text="Cancel", icon="X").step = "no"
    else:
        col.operator("ridge.replace_dem", icon="FILE_REFRESH")
    lists.info_line(col, memo(("zones", id(SESSION.project)), lambda: zones.summary(SESSION.project)))
    prefs = _prefs()
    unit = panel.unit_text(SESSION.project)
    split = layout.column(align=True)
    split.use_property_split = True
    split.use_property_decorate = False
    split.prop(ctx.scene, "ridge_earth_depth", text=panel.with_unit(panel.LABELS["earth_depth"], "L", unit))  # 0.33
    if prefs is not None:  # RDG request 0.8.5: the terrain's display settings live here
        # (0.105.24, Fen 261222: "what is the 'contour interval' setting? Arent those set up top at the major and
        # minor inputs": it was Minor contours' own number, a second time: only there now)
        split.separator()
        split.prop(prefs, "block_tiles", text="Display block (tiles)")
    split.prop(
        ctx.window_manager, "ridge_contour_snap", text=panel.with_unit(panel.LABELS["contour_snap"], "L", unit)
    )
    layout.operator("ridge.use_as_defaults", icon="BOOKMARKS")


def _terrain_precision(layout, ctx):
    """Terrain Precision (Fen 0.9.0; its own caret since 0.77.0; 0.79.0, Fen 261216: "it doesnt give a title for
    each section"): presets and the lidar points, then each zone under its own caret and title: the project area
    with Draft and Exact (what is graded and drawn in each mode), the property and the surroundings with one setting
    each (never regraded: Draft would only draw them lighter); under each, what its stored ground was built as."""
    from .props import precision_prop
    from .ridge_core import terrain_display as td

    wm = ctx.window_manager
    unit = panel.unit_text(SESSION.project)
    layout.prop(ctx.scene, "ridge_show_boundaries", text=panel.LABELS["show_boundaries"])  # (0.81.0, at the top)
    row = layout.row(align=True)
    row.menu("RIDGE_MT_presets", text=panel.LABELS["preset_choose"])
    row.operator("ridge.save_preset", text="", icon="ADD")  # Save as preset… (its hover)
    lists.split_row(layout, panel.LABELS["lidar_cloud"]).prop(wm, "ridge_lidar_cloud", text="")
    lists.split_row(layout, panel.LABELS["zone_property"]).prop(wm, "ridge_zone_property", text="")  # (0.80.0)
    lists.split_row(layout, panel.LABELS["zone_area"]).prop(wm, "ridge_zone_area", text="")
    # 0.85.0 (Fen 261217: options as pulldowns, to trial side by side): how the graded ground is meshed in the end
    lists.split_row(layout, panel.LABELS["graded_ground"]).prop(wm, "ridge_graded_ground", text="")
    lists.split_row(layout, panel.with_unit(panel.LABELS["graded_tolerance"], unit)).prop(
        wm, "ridge_graded_tolerance", text=""
    )  # (0.87.0)
    lists.split_row(layout, panel.with_unit(panel.LABELS["graded_band"], unit)).prop(
        wm, "ridge_graded_band", text=""
    )  # (0.92.0)
    if wm.ridge_graded_ground == "quality":  # (0.86.0)
        lists.split_row(layout, panel.with_unit(panel.LABELS["graded_longest"], unit)).prop(
            wm, "ridge_graded_longest", text=""
        )
    said = SESSION.precision.graded_ground_note()
    if said:
        lists.info_line(layout, said)
    in_use = SESSION.precision.terrain_mode()
    for zone in td.ZONES:
        head, box = layout.panel(f"ridge_precision_{zone}", default_closed=zone != "project")
        head.label(text=td.ZONE_LABELS[zone])
        if box is None:
            continue
        box.use_property_split = True
        box.use_property_decorate = False
        modes = td.TERRAIN_MODES if zone == "project" else (("exact", ""),)
        for mode, mode_label in modes:
            col = box.column(align=True)
            if mode_label:
                sub = col.row()
                sub.use_property_split = False
                sub.label(text=mode_label + ("  (in use)" if mode == in_use else ""))
            for f in panel.precision_fields(zone):
                col.prop(wm, precision_prop(mode, zone, f.key), text=panel.field_label(f, unit))
            box.separator(factor=0.5)
        line = memo(("built", zone, id(SESSION.project)), lambda z=zone: SESSION.precision.built_line(z))
        if line:
            lists.info_line(box, line)
        due = SESSION.precision.rebuild_note(zone)  # (0.82.0: no Apply and rebuild terrain; Refresh builds it)
        if due:
            box.label(text=due, icon="INFO")
    # 0.82.0 (Fen 261216): Run performance test, at the bottom; the table under it once run
    row = layout.row(align=True)
    row.operator("ridge.perf_test", text=panel.LABELS["perf_test"], icon="TIME")
    row.prop(wm, "ridge_perf_lidar", text=panel.LABELS["perf_lidar"], toggle=True)
    rows = getattr(getattr(SESSION, "precision", None), "perf_rows", None) or []
    if rows:
        box = layout.box()
        grid = box.grid_flow(row_major=True, columns=6, even_columns=False, align=True)
        for head in ("Mode", "Mesh", "Refresh (s)", "Triangles", "95% of DEM within", "Zig-zags"):
            grid.label(text=head.replace(" of DEM within", " within"))
        for r in rows:
            for c in ("Mode", "Mesh", "Refresh (s)", "Triangles", "95% of DEM within", "Zig-zags"):
                grid.label(text=str(r.get(c, "")))
        box.operator("ridge.perf_csv", text=panel.LABELS["perf_csv"], icon="EXPORT")


class RIDGE_MT_update_start(bpy.types.Menu):
    bl_idname = "RIDGE_MT_update_start"
    bl_label = "Update the starting terrain"

    def draw(self, ctx):
        from .ridge_core import panel

        self.layout.operator("ridge.refresh", text=panel.LABELS["update_previous"]).upstream = "previous"
        self.layout.operator("ridge.refresh", text=panel.LABELS["update_all"]).upstream = "all"
        self.layout.separator()
        self.layout.operator("ridge.refresh", text=panel.LABELS["update_later"]).upstream = "later"


class RIDGE_PT_operations(_RidgeSection, bpy.types.Panel):
    """Terrain Operations: its own section below Terrain (Fen 261122), as in QGIS."""

    bl_label = panel.section("operations").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("operations")
    bl_options = set()  # open by default, like QGIS

    def draw(self, ctx):
        # the list under its own caret, "Operations" (Fen 261123), the picked item's options below
        lists.operation_tools(self.layout.column())  # (0.42: above the caret, always there)
        lists.draw(self.layout.column(), ctx, "operations", add_menu="RIDGE_MT_add_operation",
                   caret=panel.LABELS["operations_list"])  # fmt: skip


class RIDGE_PT_xsections(_RidgeSection, bpy.types.Panel):
    """Cross-sections (0.34, Fen 261207): the project's cross-sections, a sub-panel of Terrain Operations; the
    selected one's base and slopes, then its pieces (a list of their own)."""

    bl_label = panel.section("xsections").title
    bl_order = panel.SECTION_KEYS.index("xsections")  # (0.40: a caret of its own in Geo)

    def draw(self, ctx):
        lists.draw(self.layout.column(), ctx, "xsections", add_operator="ridge.add_xsection", move=False)


class RIDGE_PT_assemblies(_RidgeSection, bpy.types.Panel):
    """Assemblies (0.26), in the Lib tab (0.40, Fen 261209): the project's and the office library's, with the
    filter by use; chosen from a pulldown wherever one is used, with a pencil that comes here."""

    bl_label = panel.section("assemblies").title
    bl_order = panel.SECTION_KEYS.index("assemblies")

    def draw(self, ctx):
        lists.draw_assemblies(self.layout.column(), ctx, use="")


class RIDGE_PT_materials(_RidgeSection, bpy.types.Panel):
    """Lib › Materials (0.44, Fen 261210): what assemblies' layers are made of, each one's look and scale, with a
    preview; the project's, Ridge's own and the office library's."""

    bl_label = panel.section("materials").title
    bl_order = panel.SECTION_KEYS.index("materials")

    def draw(self, ctx):
        lists.draw(self.layout.column(), ctx, "materials", add_operator="ridge.add_material", move=False)


class RIDGE_PT_plant_species(_RidgeSection, bpy.types.Panel):
    """Lib › Plants (0.43, Fen 261209): every species of the project, what it is; its plants are in Bio."""

    bl_label = panel.section("plant_species").title
    bl_order = panel.SECTION_KEYS.index("plant_species")

    def draw(self, ctx):
        # 0.83.0 (Fen 261217: "the library assignment should just be at the top of the Plants panel in Lib > Plants")
        _office_library(self.layout, ctx)
        col = self.layout.column()
        col.prop(ctx.window_manager, "ridge_species_changed_only")
        # (0.83.0: Type ▸ Species, each type its defaults; 0.105.21: + adds a species)
        lists.draw(col, ctx, "plant_species", move=False, add_operator="ridge.add_species")
        # (0.105.23, Fen 261222: "the name and type should be at the top of the options under the list, and not
        # inside 'plant visualization'")
        if _picked_species() is not None:
            lists._draw_options(self.layout, ctx, "plant_library", keys=panel.SPECIES_TOP)
        # 0.81.0 (Fen 261217: "Plant visualization should be under the plants in Lib"; the model library and
        # the defaults "under an advanced tab")
        _plant_library(self.layout, ctx)
        _plants_lib_advanced(self.layout, ctx)


class RIDGE_PT_soils(_RidgeSection, bpy.types.Panel):
    """Soils (0.27), a caret of its own in Geo with the soil carbon study (0.40, Fen 261209: "its own carrot
    with socma"). The checkbox by its title: the whole of soils off (its cake, labels and linework)."""

    bl_label = panel.section("soils").title
    bl_order = panel.SECTION_KEYS.index("soils")

    def draw_header(self, ctx):
        self.layout.prop(ctx.scene, "ridge_soils_on", text="")

    def draw(self, ctx):
        col = self.layout.column()
        col.active = bool(ctx.scene.ridge_soils_on)
        lists.draw_soils(col, ctx)


class RIDGE_PT_sections(_RidgeSection, bpy.types.Panel):
    """Section Views (0.26, Fen 261204): section lines; each one's drawing, the view cut at it, its camera."""

    bl_label = panel.section("sections").title
    bl_order = panel.SECTION_KEYS.index("sections")

    def draw_header(self, ctx):  # 0.33 (Fen 261206): "a main toggle at the top of the section panel"
        self.layout.prop(ctx.scene, "ridge_sections_on", text="")

    def draw(self, ctx):
        col = self.layout.column()
        col.active = bool(ctx.scene.ridge_sections_on)
        # 0.81.0 (Fen 261217: "the actual cutting plane and line shows in black cutting the tree optionally?")
        lists.split_row(col.column(align=True), panel.LABELS["section_cut_plants"]).prop(
            ctx.scene, "ridge_section_cut_plants", text=""
        )
        # 0.105.18 (Fen 261222: "ideally tree trunks would be filled ... optionally")
        lists.split_row(col.column(align=True), panel.LABELS["section_fill_plants"]).prop(
            ctx.scene, "ridge_section_fill_plants", text=""
        )
        lists.draw(col, ctx, "sections", add_menu="RIDGE_MT_add_section", move=False)


class RIDGE_PT_labels(_RidgeSection, bpy.types.Panel):
    """Labels (0.45, Fen 261210): Spot elevations, below Section Views."""

    bl_label = panel.section("labels").title
    bl_order = panel.SECTION_KEYS.index("labels")

    def draw(self, ctx):
        col = self.layout.column()  # (0.105.36: the section itself is named Spot elevations now)
        lists.draw(col, ctx, "spots", add_menu="RIDGE_MT_add_spot", move=False, rows=3)


class RIDGE_PT_dimensions(_RidgeSection, bpy.types.Panel):
    """Dimensions (0.105.36, Fen 261223): two points and where the line goes, clicked on the terrain."""

    bl_label = panel.section("dimensions").title
    bl_order = panel.SECTION_KEYS.index("dimensions")

    def draw(self, ctx):
        lists.draw(self.layout.column(), ctx, "dimensions", add_menu="RIDGE_MT_add_dimension", move=False, rows=3)


class RIDGE_PT_leaders(_RidgeSection, bpy.types.Panel):
    """Leaders (0.105.36, Fen 261223): a text, a line and an arrow to what it is about."""

    bl_label = panel.section("leaders").title
    bl_order = panel.SECTION_KEYS.index("leaders")

    def draw(self, ctx):
        lists.draw(self.layout.column(), ctx, "leaders", add_menu="RIDGE_MT_add_leader", move=False, rows=3)


class RIDGE_PT_work_area(_RidgeSection, bpy.types.Panel):
    """The work area (0.43, Fen 261209): its switch in the title, Set from selected and Clear, a line saying it."""

    bl_label = panel.section("work_area").title
    bl_order = panel.SECTION_KEYS.index("work_area")

    def draw_header(self, ctx):
        self.layout.prop(ctx.scene, "ridge_work_area_on", text="")

    def draw(self, ctx):
        # 0.44 (Fen 261210): a list, one used at a time (its tick); + makes one, the bin removes it
        col = self.layout.column()
        lists.draw(col, ctx, "work_areas", add_menu="RIDGE_MT_add_work_area", move=False, rows=3)
        lists.info_line(col, SESSION.workareas.work_area_said(bool(ctx.scene.ridge_work_area_on)))


class RIDGE_PT_plans(_RidgeSection, bpy.types.Panel):
    """Plans (0.71.0, Fen 261215): the standard list; its switch in the title; the plan whose dot is on cuts."""

    bl_label = panel.section("plans").title
    bl_order = panel.SECTION_KEYS.index("plans")

    def draw_header(self, ctx):
        self.layout.prop(ctx.scene, "ridge_plans_on", text="")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "plans", add_menu="RIDGE_MT_add_plans", move=False, rows=3)


class RIDGE_PT_seasons(_RidgeSection, bpy.types.Panel):
    """Seasons (0.95.0, Fen 261218): what the season's day does to the ground (snow, and its piles)."""

    bl_label = panel.section("seasons").title
    bl_order = panel.SECTION_KEYS.index("seasons")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "seasons", add_menu="RIDGE_MT_add_snow_piles", move=False, remove=False, rows=2)


class RIDGE_MT_add_snow_piles(bpy.types.Menu):
    """The + of Seasons: a pile area for the cleared snow, drawn or from what is selected"""

    bl_label = "Add a pile area"

    def draw(self, ctx):
        lay = self.layout
        for how, icon in (("snow_pile_draw", "GREASEPENCIL"), ("snow_pile_selected", "SELECT_SET")):
            op = lay.operator("ridge.kept_add", text=panel.LABELS[how], icon=icon)
            op.key, op.how = "seasons", how


def _draw_terrain_looks(col, ctx):
    """Terrain › Texture's material (0.96.0, Fen 261219), and its repeats broken up. By the season's materials are in
    Bio › Seasons › The ground through the year (0.97.0, Fen 261219: "They should stay in the bio > seasons")."""
    mode = ctx.scene.ridge_terrain_texture
    if mode == "material":
        lists.split_row(col, panel.LABELS["terrain_material"]).prop(ctx.scene, "ridge_terrain_look", text="")
    elif mode == "season":
        lists.info_line(col, panel.LABELS["season_looks_where"])
    if mode != "NONE":
        lists.split_row(col, "").prop(ctx.scene, "ridge_anti_tiling", text=panel.LABELS["anti_tiling"])


class RIDGE_PT_vehicles(_RidgeSection, bpy.types.Panel):
    """Lib › Vehicles (0.105.29, Fen 261222): the vehicles an Alignment can be checked for."""

    bl_label = panel.section("vehicles").title
    bl_order = panel.SECTION_KEYS.index("vehicles")
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "vehicles", move=False, rows=3)


class RIDGE_PT_textures(_RidgeSection, bpy.types.Panel):
    """Lib › Textures (0.95.0, Fen 261218): Ridge's catalogue of photo-real textures, each downloaded once."""

    bl_label = panel.section("textures").title
    bl_order = panel.SECTION_KEYS.index("textures")

    def draw(self, ctx):
        col = self.layout.column()
        col.prop(ctx.scene, "ridge_anti_tiling", text=panel.LABELS["anti_tiling"])  # (0.96.0)
        lists.draw(col, ctx, "textures", move=False, remove=False, rows=6)


class RIDGE_PT_water(_RidgeSection, bpy.types.Panel):
    """Water (0.95.0, Fen 261218: "Water can be under Geo as a new carrot"): the ponds, the standard list."""

    bl_label = panel.section("water").title
    bl_order = panel.SECTION_KEYS.index("water")

    def draw(self, ctx):
        col = self.layout.column()
        # 0.97.0 (Fen 261219: "more like a pulldown for the whole site or drawn, and only drawn has a list")
        lists.split_row(col, panel.LABELS["water_show"]).prop(ctx.scene, "ridge_water_show", text="")
        if ctx.scene.ridge_water_show == "site":
            from .ridge_core import panel as _p
            from .ridge_core import water

            if SESSION.project is not None:
                site = SESSION.water.water_site()
                for line in water.site_lines(SESSION.project, site, _p.unit_text(SESSION.project)):
                    lists.info_line(col, line)
            op = col.operator("ridge.list_action", text=panel.LABELS["water_site"], icon="MOD_FLUIDSIM")
            op.key, op.action = "ponds", "water_site"
            return
        lists.draw(col, ctx, "ponds", add_menu="RIDGE_MT_add_ponds", move=False, rows=3)


class RIDGE_PT_wind(_RidgeSection, bpy.types.Panel):
    """Wind (0.103.0, Fen 261220: "a Wind carrot menu under water"): the studies, the standard list."""

    bl_label = panel.section("wind").title
    bl_order = panel.SECTION_KEYS.index("wind")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "wind_studies", add_menu="RIDGE_MT_add_wind_studies", move=False, rows=3)


class RIDGE_MT_add_wind_studies(bpy.types.Menu):
    """The + of the Wind studies list: summer, winter or the whole year"""

    bl_label = "Add a wind study"

    def draw(self, ctx):
        lay = self.layout
        for how, icon in (("wind_summer", "LIGHT_SUN"), ("wind_winter", "FREEZE"), ("wind_year", "TIME")):
            op = lay.operator("ridge.kept_add", text=panel.LABELS[how], icon=icon)
            op.key, op.how = "wind_studies", how


class RIDGE_MT_add_ponds(bpy.types.Menu):
    """The + of the Ponds list: drawn round it, or from what is selected"""

    bl_label = "Add a pond"

    def draw(self, ctx):
        lay = self.layout
        for how, icon in (("pond_draw", "GREASEPENCIL"), ("pond_selected", "SELECT_SET")):
            op = lay.operator("ridge.kept_add", text=panel.LABELS[how], icon=icon)
            op.key, op.how = "ponds", how


class RIDGE_MT_add_plans(bpy.types.Menu):
    """The + of the Plans list: drawn, from the work area, or from what is selected"""

    bl_label = "Add a plan"

    def draw(self, ctx):
        lay = self.layout
        for how, icon in (("plan_draw", "GREASEPENCIL"), ("plan_work_area", BOUNDARY_ICON),
                          ("plan_selected", "SELECT_SET")):  # fmt: skip
            op = lay.operator("ridge.kept_add", text=panel.LABELS[how], icon=icon)
            op.key, op.how = "plans", how


class RIDGE_MT_add_work_area(bpy.types.Menu):
    """The + of the Work Area list: from what is selected, drawn, or the property boundary"""

    bl_label = "Add a work area"

    def draw(self, ctx):
        lay = self.layout
        lay.operator("ridge.work_area_set", text=panel.LABELS["work_area_set_new"], icon="SELECT_SET")
        lay.operator("ridge.work_area_draw", text=panel.LABELS["work_area_draw"], icon="GREASEPENCIL")
        lay.operator("ridge.work_area_property", text=panel.LABELS["work_area_property"], icon=BOUNDARY_ICON)


class RIDGE_PT_survey_points(_RidgeSection, bpy.types.Panel):
    """Point clouds: the shared list; the checkbox shows or hides each."""

    bl_label = panel.section("point_clouds").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("point_clouds")

    def draw(self, ctx):

        col = self.layout.column()
        lists.draw(col, ctx, "point_clouds")
        for msg in getattr(SESSION, "point_cloud_messages", [])[:3]:
            lists.info_line(col, msg, icon="ERROR")


class RIDGE_PT_hardscape(_RidgeSection, bpy.types.Panel):
    """Hardscape (0.12, Fen 261123): the shared list; the picked one's settings and IFC layers."""

    bl_label = panel.section("hardscape").title
    bl_order = panel.SECTION_KEYS.index("hardscape")

    def draw(self, ctx):
        col = self.layout.column()
        if SESSION.project is not None:  # 0.46 (Fen 261210): Merge where they meet, within a distance
            row = col.row(align=True)
            row.prop(ctx.window_manager, "ridge_hardscape_merge")
            sub = row.row(align=True)
            sub.active = ctx.window_manager.ridge_hardscape_merge
            sub.prop(ctx.window_manager, "ridge_hardscape_merge_distance", text="ft")
            # 0.78.0: flat faces or triangles, and how closely paving follows the design
            lists.split_row(col, panel.LABELS["hardscape_faces"]).prop(
                ctx.window_manager, "ridge_hardscape_faces", text=""
            )
            lists.split_row(col, panel.LABELS["panel_tolerance"] + " (in)").prop(
                ctx.window_manager, "ridge_panel_tolerance", text=""
            )
        lists.draw(col, ctx, "hardscape", add_menu="RIDGE_MT_add_hardscape")
        for el, msg in (getattr(SESSION, "hardscape_problems", None) or [])[:3]:
            lists.info_line(col, f"{el.Name}: {msg}", icon="ERROR")
        # 0.31 (Fen 261205: "Advanced below the assemblies in Hardscape"): the picked hardscape's Advanced last
        if lists.current("hardscape") and SESSION.project is not None:
            header, body = self.layout.panel("ridge_hardscape_advanced", default_closed=True)
            header.label(text="Advanced")
            if body is not None:
                lists._draw_options(body, ctx, "hardscape", only="Advanced")


class RIDGE_PT_grading(_RidgeSection, bpy.types.Panel):
    """Terrain Analysis: two sub-sections with their own carets (RDG request 0.8.5)."""

    bl_label = panel.section("grading").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("grading")

    def draw(self, ctx):
        from .ridge_core import panel

        col = self.layout.column(align=True)
        scene = ctx.scene
        # 0.22 (Fen 261203): each sub-section's checkbox between its caret and its name; Cut and Fill by
        # Elevation and Balance Cut and Fill Volumes each its own sub-section (0.23.1)
        header, body = col.panel("ridge_cutfill_section", default_closed=True)  # (0.67.0: closed, as the others)
        header.prop(scene, "ridge_cutfill", text="")
        header.label(text=panel.LABELS["cutfill_section"])
        if body is not None:
            b = body.column(align=True)
            lists.split_row(b, panel.LABELS["cutfill_against"]).prop(scene, "ridge_cutfill_against", text="")
            # the split layout (Fen 261123): the label as normal text at the left, the value right
            # aligned, the units a narrow dropdown beside it
            row = lists.split_row(b, panel.LABELS["cutfill_threshold"])
            row.prop(scene, "ridge_cutfill_shown", text="")
            units = row.row(align=True)
            units.ui_units_x = 3.2
            units.prop(scene, "ridge_cutfill_units", text="")
            t = panel.earthworks_table(SESSION.project, SESSION.sid)
            if not t["rows"]:
                lists.info_line(b, "No grading yet: add an Area or an Alignment to see cut and fill")
            else:
                box = b.box().column(align=True)
                _table_row(box, t["header"], header=True)
                for r in t["rows"]:
                    _table_row(box, r)
                box.separator()
                _table_row(box, t["total"], header=True)
        # Cut and Fill by Elevation: its own sub-section, beside the others (0.23.1, Fen 261203)
        head, sub = col.panel("ridge_analyses_section", default_closed=True)
        head.prop(scene, "ridge_analyses_on", text="")  # (0.70.0: the same checkbox as the others)
        head.label(text=panel.LABELS["analyses_section"])
        if sub is not None:  # on: shown, and run again at each Refresh (0.18.7, Fen 261201)
            text = analysis_view.selected_volumes(ctx, SESSION.project)
            if text:  # the selected solids' volume, in yd³ (Fen 261202: the 3D Print Toolbox shows m³)
                lists.info_line(sub.column(), text)
            lists.draw(sub.column(), ctx, "analyses", add_menu="RIDGE_MT_add_analysis")  # (0.25: two ways)
        header, body = col.panel("ridge_balance_section", default_closed=True)
        header.label(text=panel.LABELS["balance_section"])
        if body is not None:
            guid = lists.current("analyses")
            if not guid:
                lists.info_line(body.column(), "Pick (or add) a cut and fill by elevation above")
            else:
                name = SESSION.project.model.by_guid(guid).Name or "Analysis"
                lists.info_line(body.column(), f"{panel.LABELS['balance_uses']}: {name}")
                lists.draw_options(body, ctx, "analyses", only=panel.BALANCE_GROUP)
        # New Contours (0.18.6, Fen 261130): after cut and fill, as in QGIS
        header, body = col.panel("ridge_new_contours", default_closed=True)
        header.prop(scene, "ridge_nc_on", text="")
        header.label(text=panel.LABELS["new_contours"])
        if body is not None:
            b = body.column(align=True)
            for key in ("new_contours_start", "new_contours_end"):
                lists.split_row(b, panel.LABELS[key]).prop(scene, "ridge_" + key.replace("new_contours", "nc"),
                                                          text="")  # fmt: skip
            lists.split_row(b, panel.LABELS["new_contours_baseline"]).prop(scene, "ridge_nc_baseline", text="")
            unit = "cm" if SESSION.project is not None and SESSION.project.length_unit.is_metric else "in"
            lists.split_row(b, f"{panel.LABELS['new_contours_variance']} ({unit})").prop(
                scene, "ridge_nc_variance", text=""
            )
            far = "m" if unit == "cm" else "ft"
            lists.split_row(b, f"{panel.LABELS['new_contours_moved']} ({far})").prop(scene, "ridge_nc_moved", text="")
            # 0.82.0 (Fen 261217: "an option to show the extent of grading in that view, it can just be a toggle")
            b.operator("ridge.grading_limit", text=panel.LABELS["new_contours_extent"],
                       depress=SESSION.rails.grading_limit_on, icon="SELECT_SET")  # fmt: skip
        # Slope Analysis (0.18.7, Fen 261201): the terrain by slope class, hard breaks
        header, body = col.panel("ridge_slope", default_closed=True)
        header.prop(scene, "ridge_slope", text="")
        header.label(text=panel.LABELS["slope"])
        if body is not None:
            lists.draw(body.column(), ctx, "slope_breaks", add_operator="ridge.add_slope_break", move=False, rows=6)
            lists.info_line(body.column(), "Seen in Material Preview or Rendered view")
        # Wetness Index (0.66.0, Fen 261215): worked out in QGIS (SAGA), the saved result shown here
        header, body = col.panel("ridge_wetness", default_closed=True)
        header.prop(scene, "ridge_wetness", text="")
        header.label(text=panel.LABELS["wetness"])
        if body is not None:
            b = body.column()
            lists.split_row(b, panel.LABELS["wetness_storm"]).prop(scene, "ridge_wetness_storm", text="")
            lists.split_row(b, panel.LABELS["wetness_show"]).prop(scene, "ridge_wetness_show", text="")
            lists.info_line(b, SESSION.wetness.wetness_status() if SESSION.project is not None else "")
            lists.info_line(b, "Worked out in QGIS (Work it out); seen in Material Preview or Rendered view")


def _table_row(layout, cells, header=False):
    """One table row: the name, then three numbers right aligned in equal columns."""

    def cell(where, text):
        r = where.row(align=True)
        r.alignment = "RIGHT"
        r.label(text=text)

    split = layout.split(factor=0.34, align=True)
    split.label(text=cells[0])
    rest = split.split(factor=1 / 3, align=True)
    cell(rest, cells[1])
    last = rest.split(factor=0.5, align=True)
    cell(last, cells[2])
    cell(last, cells[3])


class RIDGE_PT_planting(_RidgeSection, bpy.types.Panel):
    """Plants."""

    bl_label = panel.section("planting").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("planting")

    def draw(self, ctx):
        # for every plant, so above the list (Fen 261125): how they're drawn, and their labels
        top = self.layout.column()
        lists.split_row(top, panel.LABELS["plant_opacity"]).prop(
            ctx.scene, "ridge_plant_opacity", text=""
        )  # 0.105.22
        row = lists.split_row(top, "Plants show")
        row.prop(ctx.scene, "ridge_plant_level", text="")
        sc = ctx.scene
        if sc.ridge_plant_level == "BY_DISTANCE":  # each distance and what shows (0.22, Fen 261203)
            # (0.25, Fen 261204: "could those options be under a closed carrot by default?")
            # (0.105.23, Fen 261222: "the by distance carrot is offset to the left, can it go in a row under the
            # inputs?": its caret in the inputs' own column, its rows under it)
            row = lists.split_row(top, "")
            row.prop(sc, "ridge_plant_by_distance_open", text=panel.LABELS["plant_by_distance"], emboss=False,
                     icon="DOWNARROW_HLT" if sc.ridge_plant_by_distance_open else "RIGHTARROW")  # fmt: skip
            body = top if sc.ridge_plant_by_distance_open else None
            if body is not None:
                row = lists.split_row(body, "Close by within")
                row.prop(sc, "ridge_lod_near", text="")
                row.prop(sc, "ridge_lod_near_level", text="")
                row = lists.split_row(body, "Middle out to")
                row.prop(sc, "ridge_lod_far", text="")
                row.prop(sc, "ridge_lod_mid_level", text="")
                lists.split_row(body, "Beyond").prop(sc, "ridge_lod_far_level", text="")
        if sc.ridge_plant_level in ("BILLBOARD", "BILLBOARD_OUTLINE", "BILLBOARD_360", "BY_DISTANCE"):
            lists.split_row(top, "Billboards face").prop(ctx.scene, "ridge_billboard_follow", text="")
        # Show plant labels: a checkbox above the list (Fen 261201: the icon wasn't seen); 0.83.0 (Fen 261217: "would
        # prefer its text/title to stay where it is and the box just be next to it"): its label where the labels
        # above are, the box beside it
        lists.split_row(top, panel.LABELS["plant_labels"]).operator(
            "ridge.plant_labels", text="", emboss=False,
            icon="CHECKBOX_HLT" if SESSION.plants.plant_labels_on else "CHECKBOX_DEHLT")  # fmt: skip
        lists._draw_options(self.layout, ctx, "plant_filter")  # Find, Type, Show (0.23, Fen 261203)

        def place(layout):  # 0.81.0: the picked species placed where you click; 0.83.0: just under the list
            layout.operator("ridge.plant_click", text="Place by clicking on the terrain", icon="RESTRICT_SELECT_OFF")

        lists.draw(self.layout.column(), ctx, "plants", move=False, after_list=place)  # (Type ▸ Species ▸ Plant)
        _plants_advanced(self.layout, "planting", ctx)


def _plant_looks_advanced(layout, ctx):
    """Planting › Advanced (0.83.0, Fen 261217: "the no two alike and complex models carrots can also go under
    advanced"): each plant's own turn and size (0.25, Fen 261204), and lighter Complex models."""
    sc = ctx.scene
    header, body = layout.panel("ridge_plant_variety", default_closed=True)
    header.label(text=panel.LABELS["plant_variety"])
    if body is not None:
        lists.split_row(body, "Turn each plant").prop(sc, "ridge_plant_random_turn", text="")
        lists.split_row(body, "Size variation").prop(sc, "ridge_plant_size_variation", text="")
        lists.info_line(body, "For looks only: schedules and QGIS keep each kind's size")
    header, body = layout.panel("ridge_plant_models_light", default_closed=True)
    header.label(text=panel.LABELS["plant_models_light"])
    if body is not None:
        lists.split_row(body, "Lighter in the view").prop(sc, "ridge_complex_light", text="")
        if sc.ridge_complex_light:
            lists.split_row(body, "Keep").prop(sc, "ridge_complex_light_keep", text="")
            lists.info_line(body, "Renders use the full models")
        lists.split_row(body, "Seasons by material").prop(sc, "ridge_season_materials", text="")
        if sc.ridge_season_materials:
            lists.info_line(body, "Experimental: seen in Material Preview or Rendered view")
    # 0.100.0 (Fen 261220: "under advanced could there also be a button to test the performance of all the different
    # plant model types under 'plant show' and throw a spreadsheet"; it was only in Lib › Plants › Advanced)
    layout.operator("ridge.time_plant_levels", icon="TIME")


def _office_library(layout, ctx):
    """RDG's plant library on the shared drive (0.23, Fen 261203), under the Plant library."""
    header, body = layout.panel("ridge_office_library", default_closed=True)
    header.label(text=panel.LABELS["office_library"])
    if body is not None:
        lists._draw_options(body, ctx, "office_library")


def _marks(layout, marks, op_for):
    """A row of marks under a slider, each at its place (Blender can't write them upright, so
    each name runs to the next mark; clicking one moves the slider to it)."""
    marks = sorted((min(max(p, 0.0), 1.0), label, k) for k, (p, label) in enumerate(marks))
    cur, prev = layout.row(align=True), 0.0
    if not marks:
        return
    first = marks[0][0]
    if first > 0.01:
        sp = cur.split(factor=first, align=True)
        sp.label(text="")
        cur, prev = sp.row(align=True), first
    for n, (p, label, k) in enumerate(marks):
        nxt = marks[n + 1][0] if n + 1 < len(marks) else 1.0
        room = 1.0 - prev
        f = (nxt - p) / room if room > 1e-6 else 1.0
        if n + 1 < len(marks) and 0.0 < f < 1.0:
            sp = cur.split(factor=f, align=True)
            op_for(sp, label, k)
            cur, prev = sp.row(align=True), nxt
        else:
            op_for(cur, label, k)


class RIDGE_PT_timeline(_RidgeSection, bpy.types.Panel):
    """The plants over the years and the seasons: its own section, just above Planting (Fen 261201)."""

    bl_label = panel.section("timeline").title
    bl_order = panel.SECTION_KEYS.index("timeline")

    def draw(self, ctx):
        _timeline(self.layout, ctx)


def _timeline(layout, ctx):
    """The timeline and the season (0.18.6, Fen 261130): the plants on a date, in real time."""
    if SESSION.project is None:
        return
    body = layout
    try:
        v = SESSION.timeline.timeline_view()
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "the timeline")
        return
    col = body.column()
    row = col.row(align=True)
    row.prop(ctx.scene, "ridge_timeline_on", text=panel.LABELS["timeline_on"])
    row.prop(ctx.scene, "ridge_timeline_max", text=panel.LABELS["timeline_max"])
    sub = col.column(align=True)
    sub.active = v["on"]
    row = sub.row(align=True)  # typed in, over the slider (0.22, Fen 261203)
    row.prop(ctx.scene, "ridge_tl_years", text="Years")
    row.prop(ctx.scene, "ridge_tl_after", text="")
    row = sub.row(align=True)
    row.prop(ctx.scene, "ridge_timeline", text=v["text"], slider=True)
    row.operator("ridge.timeline_to", text="", icon="LOOP_BACK").pos = -1.0
    marks = v["marks"]

    def to_mark(lay, label, k):
        lay.operator("ridge.timeline_to", text=label, emboss=False).pos = marks[k][0]

    _marks(sub, marks, to_mark)
    sub.separator()
    row = sub.row(align=True)  # the season by its date, over its slider (0.22)
    row.label(text=panel.LABELS["season"])
    row.prop(ctx.scene, "ridge_season_month", text="")
    row.prop(ctx.scene, "ridge_season_day", text="")
    sub.prop(ctx.scene, "ridge_season", text=f"{panel.LABELS['season']}: {v['season_text']}", slider=True)
    smarks = v["season_marks"]
    days = [79, 172, 265, 355]

    def to_day(lay, label, k):
        lay.operator("ridge.timeline_to", text=label.split()[0] + " " + label.split()[1][:3] + ".",
                     emboss=False).season = days[k]  # fmt: skip

    _marks(sub, smarks, to_day)


def _picked_species():
    """The species picked in Lib › Plants (its IfcTypeObject), or None (nothing picked, or a type's row)."""
    ident = lists.current("plant_library")
    if not ident or SESSION.project is None:
        return None
    try:
        return SESSION.project.model.by_guid(ident)
    except (RuntimeError, TypeError):
        return None


def _plant_library(layout, ctx):
    """Plant Visualization (Fen 261130; in Lib › Plants under the species since 0.81.0): the picked species'
    name, type and plan symbol, its models (with leaves, without, dead) just under them, and a picture of its
    Billboard and Simple models. The model library's thumbnails are in Lib › Plants › Advanced."""
    header, body = layout.panel("ridge_plant_library", default_closed=True)
    header.label(text=panel.LABELS["plant_library"])
    if body is None:
        return
    ident = lists.current("plant_library")  # (the picked row's species: a plant's own, 0.23)
    t = None
    if ident and SESSION.project is not None:
        try:
            t = SESSION.project.model.by_guid(ident)
        except RuntimeError:
            t = None
    kind = lists.picked_plant_type()
    if t is None and kind and SESSION.project is not None:
        # a type's row (0.24.1, Fen 261204): one model for every species of the type without its own
        from . import plant_models
        from .ridge_core import plantbrowser

        species = plant_models.species_of_type(SESSION, kind)
        own = sum(1 for sp in species if plant_models.has_own_model(sp))
        name = plantbrowser.TYPE_NAMES.get(kind, kind)
        col = body.column(align=True)
        lists.info_line(col, f"{name}: {len(species)} species, {own} with a model of their own")
        row = lists.split_row(col, f"All {name.lower()}")
        row.operator("ridge.use_selected_model", text="Use selected", icon="ADD")
        row.operator("ridge.pick_plant_model", text="", icon="VIEWZOOM")
        lists.info_line(col, "Given to every one without its own; pick a species to give it its own")
        return
    if t is None:
        lists.info_line(body.column(), "Pick a species in the list above")
        return
    lists._draw_options(body, ctx, "plant_library", skip=panel.SPECIES_TOP)  # (0.105.23: those above the caret)
    from . import plant_looks, plant_models
    from .ridge_core import plantmodels, plants

    if plants.is_forest(t):  # (0.105.21, Fen 261222: "under the forest pulldown, there's no need for the model ...")
        lists.info_line(body.column(), panel.FOREST_LOOK)
        return

    col = body.column(align=True)
    row = lists.split_row(col, "With leaves")
    row.operator("ridge.use_selected_model", text="Use selected", icon="ADD")
    row.operator("ridge.pick_plant_model", text="", icon="VIEWZOOM")
    row.operator("ridge.pick_library_model", text="", icon="ASSET_MANAGER")  # (Botaniq's, or a folder: Fen 261130)
    for variant, label in (("bare", "Without leaves"), ("dead", "Dead"), ("snow", "With snow")):
        row = lists.split_row(col, label)
        row.enabled = plant_models.model_mesh(t) is not None
        has = plant_models.has_variant(t, variant)
        # 0.100.0 (Fen 261220): which it is, Ridge's (made from the model with leaves) or the one set
        row.label(text=plant_models.variant_from(t, variant) if has else "Made by Ridge")
        row.operator("ridge.use_model_variant", text="Use selected" if not has else "Replace",
                     icon="ADD" if not has else "FILE_REFRESH").variant = variant  # fmt: skip
        if has:
            row.operator("ridge.clear_model_variant", text="", icon="X").variant = variant
    # (Fen 261130: Complex showed the Simple models: the models were not in this Blender file)
    if plantmodels.has_model(t) and plant_models.model_mesh(t) is None:
        lists.info_line(body.column(), panel.COMPLEX_MISSING, icon="ERROR")
    img = bpy.data.images.get(plant_looks.preview_name(t.Name))
    if img is not None:
        img.preview_ensure()
        body.template_icon(icon_value=img.preview.icon_id, scale=8.0)
    if plant_models.model_mesh(t) is not None:
        body.operator("ridge.plant_pictures", icon="RENDER_STILL")


def _library_picker(body, ctx):
    """The plant model library's models as thumbnails (0.25, Fen 261204: "Could the pulldown show
    reference images for each? Or some other interface so we could actually see them?"), and the
    button that gives the chosen one to the picked species. In Lib › Plants › Advanced, under the library's
    folder (0.81.0: no caret of its own)."""
    from . import model_library

    if model_library.folder() is None:
        lists.info_line(body, "Set its folder just above")
        return
    if not model_library.entries():
        lists.info_line(body, "Empty so far: a model given to a plant is kept here from then on")
        return
    wm = ctx.window_manager
    body.template_icon_view(wm, "ridge_library_model", show_labels=True, scale=6.0, scale_popup=5.0)
    body.label(text=wm.ridge_library_model or "")
    body.operator("ridge.use_library_entry", icon="CHECKMARK")


class RIDGE_PT_clearing(_RidgeSection, bpy.types.Panel):
    """Clearing (0.31, Fen 261205): areas cleared at a phase, a section of its own under Planting Areas."""

    bl_label = panel.section("clearing").title
    bl_order = panel.SECTION_KEYS.index("clearing")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "clearing", add_operator="ridge.add_clearing", move=True)  # (0.105.17: their order)


class RIDGE_PT_habitat(_RidgeSection, bpy.types.Panel):
    """Habitat Pattern (0.47): woodland patches and their interior, vernal pools and their checks."""

    bl_label = panel.section("habitat").title
    bl_order = panel.SECTION_KEYS.index("habitat")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "habitat", move=False, remove=False, rows=4, add_operator="")


class RIDGE_PT_planting_areas(_RidgeSection, bpy.types.Panel):
    """Planting Areas: their own section (Fen 261125); a painted one is painted here."""

    bl_label = panel.section("planting_areas").title
    bl_order = panel.SECTION_KEYS.index("planting_areas")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "planting_areas", add_menu="RIDGE_MT_add_planting_area")
        ident = lists.current("planting_areas")
        try:
            el = SESSION.project.model.by_guid(ident) if ident and SESSION.project is not None else None
        except RuntimeError:  # (an item no longer in the file)
            el = None
        if el is not None:
            from .ridge_core import plantareas

            if plantareas.params(el)["Mode"] == plantareas.PAINTED:
                row = col.row(align=True)
                op = row.operator("ridge.list_action", text="Paint", icon="BRUSH_DATA")
                op.key, op.action = "planting_areas", "paint"
                op = row.operator("ridge.list_action", text="Keep the paint", icon="CHECKMARK")
                op.key, op.action = "planting_areas", "keep_paint"
        for el, msg in (getattr(SESSION, "planting_area_problems", None) or [])[:3]:
            lists.info_line(col, f"{el.Name}: {msg}", icon="ERROR")
        _plants_advanced(self.layout, "planting_areas", ctx)


def _plants_advanced(layout, key, ctx=None):
    """Planting's and Planting Areas' own Advanced, last (Fen 261130): Update as you change them (the types'
    defaults moved to Lib › Plants › Advanced in 0.81.0)."""
    if SESSION.plants.plants_pending:
        lists.info_line(layout.column(), panel.PLANTS_WAIT, icon="INFO")
    header, body = layout.panel(f"ridge_{key}_advanced", default_closed=True)
    header.label(text=panel.LABELS["plants_advanced"])
    if body is not None:
        live = SESSION.plants.plants_live
        body.operator("ridge.plants_live", text=panel.LABELS["plants_live"],
                      icon="CHECKBOX_HLT" if live else "CHECKBOX_DEHLT", emboss=False)  # fmt: skip
        if key == "planting" and ctx is not None:  # 0.83.0 (Fen 261217): these under Advanced
            _plant_looks_advanced(body, ctx)
            row = body.row(align=True)  # ("The land fx import and export buttons should be under advanced")
            row.operator("ridge.import_landfx", text=panel.LABELS["landfx_import"], icon="IMPORT")
            row.operator("ridge.export_landfx", text=panel.LABELS["landfx_export"], icon="EXPORT")


def _plants_lib_advanced(layout, ctx):
    """Lib › Plants' Advanced, last (0.81.0, Fen 261217: "Plant model library should be set under Lib > Plants
    under an advanced tab ... and the defaults under advanced"): the model library (its folder and thumbnails),
    the pictures' resolution, how each level performs, each plant type's defaults (0.18.6)."""
    header, body = layout.panel("ridge_plants_lib_advanced", default_closed=True)
    header.label(text=panel.LABELS["plants_lib_advanced"])
    if body is None or SESSION.project is None:
        return
    addon = bpy.context.preferences.addons.get(__package__)
    if addon is not None and hasattr(addon.preferences, "model_library"):  # (Fen 261130)
        body.prop(addon.preferences, "model_library")
    _library_picker(body, ctx)
    # the plants' pictures (Fen 261201: "set the resolution of the texture mapping")
    row = lists.split_row(body, "Picture resolution")
    row.prop(ctx.scene, "ridge_plant_px", text="")
    row.operator("ridge.plant_pictures_all", text="", icon="RENDER_STILL")
    body.operator("ridge.time_plant_levels", icon="TIME")  # (Fen 261202: how each level performs)
    result = getattr(SESSION, "plant_speed", None)
    if result:  # the last measurement, a line a style (0.25)
        from . import speed

        for line in speed.report(result).splitlines()[1:]:
            lists.info_line(body, line.strip(), icon="NONE")
    lists._draw_options(body, ctx, "plant_defaults")
    body.operator("ridge.vary_values", text=panel.LABELS["vary_values"], icon="EXPERIMENTAL")  # (0.25)


class RIDGE_PT_objects(_RidgeSection, bpy.types.Panel):
    """Entourage and other objects: the shared list."""

    bl_label = panel.section("objects").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("objects")

    def draw(self, ctx):

        col = self.layout.column()
        # 0.58.0 (Fen 261213): "Above the list under Entourage, there should be a check box toggle defaulting off
        # called 'Show labels'"
        lists.split_row(col.column(align=True), panel.LABELS["objects_labels"]).prop(
            ctx.scene, "ridge_objects_labels", text=""
        )
        lists.draw(col, ctx, "objects")
        col.operator("ridge.origin_to_base", icon="OBJECT_ORIGIN")
        lists.info_line(col, "Add: put meshes in the Hardscape or Entourage collections")


_SCAN_TRIED = [""]  # the remembered file last read again (once, not at every redraw)


def _restore_scan(ctx) -> None:
    """The point cloud plugin's file chosen before (kept in the .blend), read again once."""
    import os

    path = bpy.path.abspath(getattr(ctx.scene, "ridge_scan_file", "") or "")
    if not path or SESSION.scan.scan_run is not None or _SCAN_TRIED[0] == path or SESSION.project is None:
        return
    _SCAN_TRIED[0] = path
    if os.path.exists(path):
        try:
            SESSION.scan.set_scan_file(path)
        except Exception as e:  # (said in the log; the panel says no file)
            ridge_log.caught(e, "reading the point cloud plugin's file again")


class RIDGE_PT_from_scan(_RidgeSection, bpy.types.Panel):
    """From Ridge Points (0.32, Fen 261206: "a carrot menu under the point clouds menu"; renamed 0.33): the
    plugin's GeoPackage, which trees and how they are shown, its trees and buildings brought in, what to check.
    The buildings are listed in Structures (0.33)."""

    bl_label = panel.section("from_scan").title
    bl_parent_id = "RIDGE_PT_imports"  # (0.105.18: General › Import, a caret of its own beside IFC's)
    bl_order = 1
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        _restore_scan(ctx)
        col = self.layout.column()
        run = SESSION.scan.scan_run
        row = lists.split_row(col, panel.LABELS["scan_file"]).row(align=True)
        row.label(text=run.path.name if run is not None else panel.LABELS["scan_none"])
        row.operator("ridge.scan_choose", text=panel.LABELS["scan_choose"], icon="FILEBROWSER")
        lines = SESSION.scan.scan_lines() if SESSION.project is not None else []
        for line in lines if run is not None else lines[1:]:
            lists.info_line(col, line)
        if SESSION.project is not None:  # 0.33 (Fen 261206): which trees, and how scanned trees are shown
            unit = panel.unit_text(SESSION.project)
            for key, label in (("scan_within", panel.LABELS["scan_within"]),
                               ("scan_trees_as", panel.LABELS["scan_trees_as"]),  # (0.105.23)
                               ("scan_buildings_as", panel.LABELS["scan_buildings_as"]),
                               ("scan_min_height", panel.with_unit(panel.LABELS["scan_min_height"], "L", unit)),
                               ("scan_min_confidence", panel.LABELS["scan_min_confidence"]),
                               ("scan_show", panel.LABELS["scan_show"])):  # fmt: skip
                lists.split_row(col, label).prop(ctx.scene, f"ridge_{key}", text="")
        row = col.row(align=True)
        row.enabled = run is not None
        # (0.105.39, Fen 261223: "before the bring in trees and buildings, can you add a bring in all button")
        row.operator("ridge.scan_bring", text=panel.LABELS["scan_all"]).what = "all"
        row = col.row(align=True)
        row.enabled = run is not None
        row.operator("ridge.scan_bring", text=panel.LABELS["scan_trees"]).what = "trees"
        row.operator("ridge.scan_bring", text=panel.LABELS["scan_buildings_bring"]).what = "buildings"
        row = col.row(align=True)  # 0.102.0 (Fen 261220): again, remove what came in, let go of the file
        sub = row.row(align=True)
        sub.enabled = run is not None
        sub.operator("ridge.scan_again", text=panel.LABELS["scan_again"], icon="FILE_REFRESH")
        row.operator("ridge.scan_remove", text=panel.LABELS["scan_remove"], icon="TRASH")
        sub = row.row(align=True)
        sub.enabled = run is not None
        sub.operator("ridge.scan_forget", text=panel.LABELS["scan_forget"], icon="X")
        if SESSION.project is not None:  # 0.100.0 (Ridge Points' reply, 261220): its Boundary, from the project area
            col.operator("ridge.scan_area", text=panel.LABELS["scan_area"], icon="EXPORT")
        header, body = self.layout.panel("ridge_scan_check", default_closed=True)
        header.label(text=panel.LABELS["scan_check"])
        if body is not None:
            check = SESSION.check_lines() if SESSION.project is not None else []
            for line in check or [panel.LABELS["scan_none_to_check"]]:
                lists.info_line(body, line)


class RIDGE_PT_structures(_RidgeSection, bpy.types.Panel):
    """Structures (0.33, Fen 261206): every building, whatever made it; + makes an empty one in the IFC; Add
    selected puts the selected walls and roofs in the one picked."""

    bl_label = panel.section("structures").title
    bl_order = panel.SECTION_KEYS.index("structures")

    def draw(self, ctx):
        col = self.layout.column()
        col.prop(ctx.scene, "ridge_structure_labels", text=panel.LABELS["structure_labels"])  # (0.71.0)
        # (0.71.0: Add selected to building and Select its objects are the building's buttons, its Layers last)
        lists.draw(col, ctx, "buildings", add_menu="RIDGE_MT_add_building", move=False)  # (0.46: or link an IFC)


class RIDGE_PT_team(_RidgeSection, bpy.types.Panel):
    """Working Together (0.21, Fen 261202): who else has the IFC open, what people did, your name,
    and the conflicts list."""

    bl_label = panel.section("team").title
    bl_order = panel.SECTION_KEYS.index("team")  # (0.40: a caret of its own in the General tab)

    def draw(self, ctx):
        col = self.layout.column()
        for line in panel.team_lines(SESSION):
            lists.info_line(col, line)
        lists.split_row(col, panel.LABELS["your_name"]).prop(ctx.window_manager, "ridge_your_name", text="")
        lists.draw(col, ctx, "conflicts", caret=panel.LABELS["conflicts"], move=False)


class RIDGE_PT_firm(_RidgeSection, bpy.types.Panel):
    """Firm (0.104.2, Fen 261220: "please make the address and other info a setting in General"): the firm and its
    contact details, and the author's name, written into every IFC Ridge saves."""

    bl_label = panel.section("firm").title
    bl_order = panel.SECTION_KEYS.index("firm")

    def draw(self, ctx):
        col = self.layout.column()
        lists.info_line(col, panel.about("about:firm"))
        for key, label, _tip in panel.FIRM_ROWS:
            lists.split_row(col, label).prop(ctx.window_manager, f"ridge_firm_{key}", text="")


class RIDGE_PT_interface(_RidgeSection, bpy.types.Panel):
    """Interface (0.31, Fen 261205): at the bottom of General, the pop-up menu and, under its own caret,
    the HUD."""

    bl_label = panel.section("interface").title
    bl_order = panel.SECTION_KEYS.index("interface")  # (0.40: a caret of its own in the General tab)

    def draw(self, ctx):
        lists.info_line(self.layout.column(), panel.section("interface").hint)


class RIDGE_PT_popup_menu(_RidgeSection, bpy.types.Panel):
    """Pop-up menu (0.91.0, Fen 261217): what it does and its key; no switch."""

    bl_label = panel.section("popup_menu").title
    bl_parent_id = "RIDGE_PT_interface"
    bl_order = 0

    def draw(self, ctx):
        lists.info_line(self.layout.column(), panel.about("about:popup_menu"))


class RIDGE_PT_click_options(_RidgeSection, bpy.types.Panel):
    """Click for options (0.91.0, Fen 261217): what it does and its key; no switch."""

    bl_label = panel.section("click_options").title
    bl_parent_id = "RIDGE_PT_interface"
    bl_order = 1

    def draw(self, ctx):
        lists.info_line(self.layout.column(), panel.about("about:click_options"))


class RIDGE_PT_lines(_RidgeSection, bpy.types.Panel):
    """Lines (0.33, Fen 261206: "a toggle to just display all lines with grease pencil or just standard lines
    without formatting"; weights to "set them and tweek them"): the Line style, Line widths, each kind's weight."""

    bl_label = panel.section("lines").title
    bl_parent_id = "RIDGE_PT_interface"
    bl_order = 3

    def draw(self, ctx):
        col = self.layout.column()
        lists.info_line(col, panel.about("about:lines"))
        lists.split_row(col, panel.LABELS["line_style"]).row().prop(ctx.scene, "ridge_line_style", expand=True)
        lists.split_row(col, panel.LABELS["line_widths"]).prop(ctx.scene, "ridge_line_scale", text="")
        styled = ctx.scene.ridge_line_style == "STYLED"
        sub = col.column()
        sub.active = styled
        for it in ctx.window_manager.ridge_line_weights:
            lists.split_row(sub, it.label).prop(it, "weight", text="")
        if not len(ctx.window_manager.ridge_line_weights):
            lists.info_line(col, panel.TIPS["line_weights"])


class RIDGE_PT_draw_order(_RidgeSection, bpy.types.Panel):
    """Draw order (0.105.26, Fen 261222: "a draw order list for major elements where the order matters"): the top of
    the list over everything below it; each row moved up or down."""

    bl_label = panel.section("draw_order").title
    bl_parent_id = "RIDGE_PT_interface"
    bl_order = 4
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        col = self.layout.column(align=True)
        lists.info_line(col, panel.about("about:draw_order"))
        rows = SESSION.draw_order_rows() if SESSION.project is not None else []
        for k, (key, label) in enumerate(rows):
            row = col.row(align=True)
            row.label(text=label)
            up = row.row(align=True)
            up.enabled = k > 0
            op = up.operator("ridge.draw_order_move", text="", icon="TRIA_UP")
            op.kind, op.up = key, True
            down = row.row(align=True)
            down.enabled = k < len(rows) - 1
            op = down.operator("ridge.draw_order_move", text="", icon="TRIA_DOWN")
            op.kind, op.up = key, False


class RIDGE_PT_readout(_RidgeSection, bpy.types.Panel):
    """HUD (0.28, Fen 261205): a checkbox with a caret, under Interface (0.31); on, the volumes and carbon
    of the selected object and the whole project are written in the bottom left of the view."""

    bl_label = panel.section("readout").title
    bl_parent_id = "RIDGE_PT_interface"
    bl_order = 2

    def draw_header(self, ctx):
        self.layout.prop(ctx.scene, "ridge_readout", text="")

    def draw(self, ctx):
        lists.info_line(self.layout.column(), panel.about("about:readout"))
        col = self.layout.column()
        col.active = bool(ctx.scene.ridge_readout)
        for key in panel.READOUT_SWITCHES:
            col.prop(ctx.scene, f"ridge_{key}")
        for key in ("readout_level", "readout_text_size", "readout_background", "readout_opacity"):
            lists.split_row(col, panel.LABELS[key]).prop(ctx.scene, f"ridge_{key}", text="")
        for note in SESSION.readout.readout_notes if ctx.scene.ridge_readout else ():  # what the table leaves out
            lists.info_line(col, note)
        lists.info_line(col, panel.readout_source())


class RIDGE_PT_context(_RidgeSection, bpy.types.Panel):
    """GIS context layers: the shared list."""

    bl_label = panel.section("context").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("context")

    def draw(self, ctx):
        col = self.layout.column()
        lists.draw(col, ctx, "context", caret=panel.LABELS["context_list"])  # its own caret, "QGIS" (Fen 261202)
        # 0.105.28 (Fen 261222: "another carrot menu after QGIS called QGIS Rasters"): the QGIS project's raster
        # layers ticked there, draped on the ground here: each with its eye and its bin
        rows = SESSION.raster_rows() if SESSION.project is not None else []
        # (0.105.39, Fen 261223: "QGIS Rasters should be its own carrot, could this also just be rasters")
        header, box = col.panel("ridge_context_rasters_caret", default_closed=False)
        header.label(text=panel.LABELS["rasters"])
        for r in rows if box is not None else ():
            row = box.row(align=True)
            row.label(text=r["name"] if r["found"] else f"{r['name']} (its picture is missing)",
                      icon="BLANK1" if r["found"] else "ERROR")  # fmt: skip
            op = row.operator("ridge.raster", text="", emboss=False,
                              icon="HIDE_ON" if r["hidden"] else "HIDE_OFF")  # fmt: skip
            op.ident, op.what = r["id"], "eye"
            # (0.105.42, Fen 261223: "could this have transparency": its opacity, asked for in a small box)
            op = row.operator("ridge.raster", text="" if r.get("opacity", 1.0) >= 0.999 else
                              f"{round(r['opacity'] * 100)}%", emboss=False,
                              icon=lists._icon("MOD_OPACITY", "IMAGE_ALPHA"))  # fmt: skip
            op.ident, op.what = r["id"], "opacity"
            op = row.operator("ridge.raster", text="", emboss=False, icon="TRASH")
            op.ident, op.what = r["id"], "remove"
        if not rows and box is not None:
            lists.info_line(box, "None yet: add a GeoTIFF below, or tick a raster layer in QGIS (Context › Rasters)",
                            icon="BLANK1")  # fmt: skip
        if box is not None:  # (0.105.42: a GeoTIFF, or a picture with a world file, from its own file)
            box.operator("ridge.raster_add", icon="ADD")
        # linked CAD drawings, under their own caret (0.19, Fen 261201)
        lists.draw(col, ctx, "cad", caret=panel.LABELS["cad"], move=True)
        for msg in [m for m in getattr(getattr(SESSION, "cad", None), "cad_messages", ()) if m][:3]:
            lists.info_line(col, msg)


class RIDGE_PT_tools(_Ridge, bpy.types.Panel):
    """RDG's own scripts and add-ons (Ridge extensions). Each draws itself as a sub-panel here
    (bl_parent_id = TOOLS_PANEL), with its own steps as sub-panels of that."""

    bl_label = panel.section("tools").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("tools")
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        from . import extension_status

        col = self.layout.column(align=True)
        loaded, off, problems = extension_status()
        for name, why in problems:
            col.label(text=f"{name} couldn't load:", icon="ERROR")
            lists.info_line(col, why, icon="BLANK1")
        for name in off:
            col.label(text=f"{name} is switched off", icon="CHECKBOX_DEHLT")
        if not loaded and not problems and not off:
            col.label(text="No tools for Blender yet")
        if off or problems:
            col.operator("preferences.addon_show", text="Extensions in Ridge's preferences…").module = __package__


TOOLS_PANEL = "RIDGE_PT_tools"  # (its class; registered as `panel_id(TOOLS_PANEL)`)


class RIDGE_PT_exports(_RidgeSection, bpy.types.Panel):
    """Exports (0.56, Fen 261212: "at the bottom just above Advanced ... a carrot menu panel called "Exports" and
    move the DXF export ... and the AR exports to their own carrot submenus under that"): closed at first, as its
    two carets are."""

    bl_label = panel.section("exports").title
    bl_order = panel.SECTION_KEYS.index("exports")
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        if SESSION.project is None:
            lists.info_line(self.layout, "Open a project to export from it")
            return
        for key in panel.section("exports").rows:
            header, body = self.layout.panel(f"ridge_export_{key}", default_closed=True)
            header.label(text=panel.EXPORT_CARETS[key])
            if body is None:
                continue
            if key == "cad_export":  # 0.41 (Fen 261209): the phase's linework as a DXF, and Refresh
                col = body.column(align=True)
                row = col.row(align=True)
                row.operator("ridge.cad_export", text=panel.LABELS["cad_export"], icon="EXPORT")
                row.operator("ridge.cad_refresh", text=panel.LABELS["cad_refresh"], icon="FILE_REFRESH")
                col.label(text=SESSION.dxf.cad_export_status(), icon="BLANK1")
                # 0.43 (Fen 261209): the office's coordinate system: CAD in and out in it
                lists.split_row(col, panel.LABELS["office_crs"]).prop(ctx.window_manager, "ridge_office_crs", text="")
                col.label(text=SESSION.office_crs_said(), icon="BLANK1")
                res = SESSION.dxf.last_cad_export
                if res is not None and res.path == SESSION.dxf.cad_export_path():
                    for note in res.notes[:6]:  # never silently: what was left out and why
                        col.label(text=note, icon="INFO")
            elif key == "ar":  # Augmented Reality (0.26, Fen 261204)
                lists.split_row(body, panel.LABELS["ar_size"]).prop(ctx.scene, "ridge_ar_size", text="")
                body.operator("ridge.ar_usdz", text=panel.LABELS["ar_usdz"], icon="VIEW_CAMERA")
                body.operator("ridge.ar_ifc", text=panel.LABELS["ar_ifc"], icon="EXPORT")
                lists.info_line(body, panel.LABELS["ar_apps"])


class RIDGE_PT_imports(_RidgeSection, bpy.types.Panel):
    """Import (0.94.0, Fen 261218: "under General under export at the bottom we can have Import, and for now just
    import IFCs"): closed at first, its caret too; the last import's report under its button."""

    bl_label = panel.section("imports").title
    bl_order = panel.SECTION_KEYS.index("imports")
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        for key in panel.section("imports").rows:
            header, body = self.layout.panel(f"ridge_import_{key}", default_closed=True)
            header.label(text=panel.IMPORT_CARETS[key])
            if body is None:
                continue
            if key == "ifc_import":
                body.operator_context = "INVOKE_DEFAULT"
                body.operator("ridge.import_ifc", text=panel.LABELS["ifc_import"], icon="IMPORT")
                for line in SESSION.last_import or ():
                    for k, part in enumerate(_wrap(line, ctx, limit=4)):
                        body.label(text=part, icon="INFO" if k == 0 else "BLANK1")


class RIDGE_PT_advanced(_Ridge, bpy.types.Panel):
    """Advanced settings."""

    bl_label = panel.section("advanced").title  # the shared panel's title
    bl_order = panel.SECTION_KEYS.index("advanced")
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, ctx):
        return not SESSION.busy and cls.in_tab(ctx) and not focused_away(cls, ctx)

    def draw(self, ctx):
        col = self.layout.column(align=True)
        col.label(text=panel.version_text())  # (Fen 261130: the version, first)
        col.prop(ctx.window_manager, "ridge_check_updates")  # (0.105.24)
        prefs = _prefs()
        if prefs is not None:
            col.prop(prefs, "point_budget")  # (contour interval and display blocks: Advanced (Terrain))
        col.label(text="Labels in the view:")  # (Fen 261125: here, not in Ridge's preferences)
        col.prop(ctx.scene, "ridge_label_size")
        col.prop(ctx.scene, "ridge_label_zoom")
        col.separator()
        if SESSION.project is not None:
            col.operator("ridge.reload", icon="LOOP_BACK")
        # (0.44, Fen 261210: "remove the option under advanced 'use the IFC bonsai has open', dont need that anymore":
        # Ridge still follows an IFC Bonsai has open on its own, as before)
        if SESSION.project is None and bpy.context.scene.get("ridge_path"):
            col.operator("ridge.reconnect", icon="LINKED")
        if SESSION.project is not None:
            col.operator("ridge.emergency_export", icon="EXPORT")
            if prefs is not None:
                col.prop(prefs, "eject_on_save")
        col.operator("ridge.update_addon", icon="IMPORT")
        col.operator("ridge.clear_cache", icon="TRASH")
        # the plant model library's upkeep (0.25, Fen 261204: "under the top level advanced, there
        # could be a carrot menu for plant model folder maintenance")
        header, body = self.layout.panel("ridge_model_library", default_closed=True)
        header.label(text=panel.LABELS["model_library"])
        if body is not None:
            from . import model_library

            if prefs is not None:
                body.prop(prefs, "processed_library")
            lists.info_line(body, model_library.summary())
            row = body.row(align=True)
            row.operator("ridge.library_refresh", icon="FILE_REFRESH")
            row.operator("ridge.library_open", icon="FILE_FOLDER")
            lists.info_line(body, "A model is kept here the first time it is given to a plant")
        if SESSION.project is not None:  # 0.33.1 (Fen 261206): where this file's plant models are kept
            from . import model_share

            header, body = self.layout.panel("ridge_models_kept", default_closed=True)
            header.label(text=panel.LABELS["models_kept"])
            if body is not None:
                lists.split_row(body, panel.LABELS["models_offload"]).prop(
                    bpy.context.scene, "ridge_models_offload", text=""
                )
                for line in model_share.kept_lines(SESSION):
                    lists.info_line(body, line)
                if model_share.old_copies(SESSION) or model_share.old_pictures(SESSION):
                    body.operator("ridge.models_clean", icon="TRASH")
        if SESSION.project is not None:  # 0.100.0 (Fen 261220): Crop project, into a new file
            self.layout.operator("ridge.crop_project", text=panel.LABELS["crop_project"], icon="FULLSCREEN_EXIT")
        if SESSION.project is not None:  # Testing (0.22, Fen 261203): believable plant values
            header, body = self.layout.panel("ridge_testing", default_closed=True)
            header.label(text=panel.LABELS["testing"])
            if body is not None:
                body.operator("ridge.test_values", text=panel.LABELS["test_values"], icon="EXPERIMENTAL")
                body.prop(ctx.scene, "ridge_undo_on", text=panel.LABELS["undo_on"])  # 0.53 (undo.py)
                # 0.50: the view's self-check, run here in the real window (selfcheck.py)
                body.operator("ridge.view_check", text="Check the view", icon="CHECKMARK")
                found = getattr(SESSION, "view_check", None)
                if found is not None:
                    from . import selfcheck

                    lists.info_line(body, selfcheck.said(found))
        col = self.layout.column(align=True)
        col.separator()
        col.operator("ridge.diagnostics", icon="COPYDOWN")  # at the bottom, as in QGIS (RDG request 0.8.5)


def _prefs():
    for name, addon in bpy.context.preferences.addons.items():
        if name.split(".")[-1] in ("ridge", "ridge_blender"):
            return addon.preferences
    return None


def section_panels() -> list:
    """[(title, panel id)]: the Ridge sections Blender draws, in the panel's order (General first)."""
    by_label = {c.bl_label: getattr(c, "bl_idname", "") or c.__name__ for c in CLASSES
                if isinstance(c, type) and issubclass(c, bpy.types.Panel)
                and c is not RIDGE_PT_bar}  # fmt: skip
    secs = [s for s in panel.SECTIONS if "blender" in s.apps and s.title in by_label]
    return [(s.title, by_label[s.title]) for s in secs]


class RIDGE_MT_sections(bpy.types.Menu):
    """Fen 261202: "a short list of the carrot panels pops up right next to the cursor with a
    number next to them. Either clicking them or typing the number ... pulls up a floating version of
    that menu next to the mouse". Blender's menus take the number keys (1 the first item ...)."""

    bl_idname = "RIDGE_MT_sections"
    bl_label = "Ridge sections"

    def draw(self, ctx):
        col = self.layout
        if SESSION.project is None:
            col.label(text="Open a Ridge project first")
            return
        for n, (title, pid) in enumerate(section_panels(), 1):
            col.operator("ridge.open_section", text=f"{n}  {title}").panel = pid


class RIDGE_OT_open_section(bpy.types.Operator):
    """Show this Ridge section alone, open, in the Ridge panel"""

    bl_idname = "ridge.open_section"
    bl_label = "Open Ridge section"
    bl_options = {"INTERNAL"}

    panel: bpy.props.StringProperty()

    def execute(self, ctx):
        if not hasattr(bpy.types, self.panel):
            self.report({"WARNING"}, f"No Ridge section {self.panel}")
            return {"CANCELLED"}
        cls = getattr(bpy.types, self.panel)
        try:
            tab = panel.tab_of(panel.SECTION_KEYS[cls.bl_order])
        except (IndexError, TypeError, StopIteration):
            tab = ctx.window_manager.ridge_tab
        # 0.105.30 (Fen 261223: "no need for a pop up"): in the panel, alone; it was a floating panel by the mouse
        show_alone(ctx, tab, self.panel)
        return {"FINISHED"}


CLASSES = [
    RIDGE_MT_update_start,
    RIDGE_PT_bar,
    RIDGE_PT_general,
    RIDGE_PT_team,  # (registered in the order the sections come: Working Together after General)
    RIDGE_PT_firm,  # (0.104.2)
    RIDGE_PT_interface,
    RIDGE_PT_popup_menu,
    RIDGE_PT_click_options,
    RIDGE_PT_readout,
    RIDGE_PT_draw_order,
    RIDGE_PT_lines,
    RIDGE_PT_clearing,
    RIDGE_PT_terrain,
    RIDGE_PT_operations,
    RIDGE_PT_xsections,  # (0.34: a sub-panel at the bottom of Terrain Operations)
    RIDGE_PT_grading,
    RIDGE_PT_soils,
    RIDGE_PT_assemblies,
    RIDGE_PT_plant_species,
    RIDGE_PT_sections,
    RIDGE_PT_labels,  # (0.45)
    RIDGE_PT_dimensions,  # (0.105.36)
    RIDGE_PT_leaders,
    RIDGE_PT_habitat,  # (0.47)
    RIDGE_PT_plans,
    RIDGE_PT_water,
    RIDGE_PT_wind,
    RIDGE_PT_seasons,
    RIDGE_PT_textures,
    RIDGE_PT_vehicles,
    RIDGE_MT_add_plans,
    RIDGE_MT_add_ponds,
    RIDGE_MT_add_wind_studies,
    RIDGE_MT_add_snow_piles,
    RIDGE_PT_work_area,
    RIDGE_MT_add_work_area,
    RIDGE_PT_materials,
    RIDGE_PT_survey_points,
    RIDGE_PT_hardscape,
    RIDGE_PT_structures,
    RIDGE_PT_timeline,
    RIDGE_PT_planting,
    RIDGE_PT_planting_areas,
    RIDGE_OT_section_info,
    RIDGE_OT_copy_text,
    RIDGE_PT_objects,
    RIDGE_PT_context,
    RIDGE_PT_tools,
    RIDGE_PT_exports,
    RIDGE_PT_imports,
    RIDGE_PT_from_scan,  # (after its parent: 0.105.18, General › Import)
    RIDGE_PT_advanced,
    RIDGE_MT_sections,
    RIDGE_OT_open_section,
    RIDGE_OT_focus_clear,
    RIDGE_OT_go_to_found,
]


def _order_tag() -> str:
    """A few letters that change whenever the sections' order does."""
    import hashlib

    text = repr([(tab, panel.TAB_SECTIONS.get(tab, ())) for tab, _label in panel.TABS])
    return hashlib.sha1(text.encode()).hexdigest()[:4]


ORDER_TAG = _order_tag()


def panel_id(name: str) -> str:
    """A Ridge panel's registered name in Blender, from its class's name."""
    return f"{name}_{ORDER_TAG}"


def _name_panels() -> None:
    """Every panel registered under a name that carries the sections' order (0.105.25, Fen 261222, pictures: Advanced
    above Import in General; in Views "context used to be at the top ... Now its showing randomly down ... make sure
    theres not some issue rearranging those"). Blender keeps each panel's place in the .blend by its name, as it was
    when the file was saved, and takes no notice of the order here afterwards: a file saved under an older Ridge
    showed that Ridge's order for ever. With the order in the name, a changed order is new panels to Blender, laid
    out afresh as Ridge has them. (Which carets were open is kept by name too: it starts again when the order
    changes, and only then.)"""
    mine = {c.__name__ for c in CLASSES if isinstance(c, type) and issubclass(c, bpy.types.Panel)}
    for c in CLASSES:
        if not (isinstance(c, type) and issubclass(c, bpy.types.Panel)):
            continue
        c.bl_idname = panel_id(c.__name__)
        parent = c.__dict__.get("bl_parent_id", "")
        if parent in mine:
            c.bl_parent_id = panel_id(parent)


_name_panels()
