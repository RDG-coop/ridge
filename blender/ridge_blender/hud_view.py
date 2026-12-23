"""The HUD in Blender (0.16, Fen 261124): with it on (Alt+`, or its button by Refresh), a click
in the 3D View on a plant, a Pad, a Linear (or one of its stations or vertices), a hardscape item or
a Planting Area brings its basic settings up in a small popup by the cursor. What a click picked
and its settings come from Ridge Core (ridge_core.hud); its fields are the panel's own (the item is
picked in its list), without anything Advanced.

Plants, hardscape and Planting Areas are found by Blender's own click selection; the Pads and
Linears share one curve object each, so they are found by how near the click is, on the screen, to
each line (and to its stations and vertices)."""

from __future__ import annotations

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty

from . import undo
from .ridge_core import log as ridge_log
from .session import SESSION

PICK_PX = 12  # how near (pixels) a click must be to a line, a station or a vertex
STATE = {"target": None}


def _to_screen(region, rv3d, pts_blender):
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    out = []
    for p in pts_blender:
        q = location_3d_to_region_2d(region, rv3d, p)
        out.append((np.nan, np.nan) if q is None else (q.x, q.y))
    return np.array(out, float).reshape(-1, 2)


def _seg_dist(p, a, b):
    """Distance from p to segment ab (2D) and the fraction along it."""
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-12), 0.0, 1.0))
    return float(np.hypot(*(a + t * ab - p))), t


def pick_line(region, rv3d, mouse):
    """(GlobalId, local xy of the nearest point on it, local units per pixel there) of the Pad or
    Alignment drawn nearest the mouse (within PICK_PX), else None."""
    sc, oh = SESSION.scale, SESSION.project.origin[2]
    m = np.array(mouse, float)
    best = None
    for role in ("linears", "areas"):
        for guid, pts in SESSION.loaded.get(f"bundle:{role}", {}).get("lines", []):
            pts = np.asarray(pts, float)
            if len(pts) < 2:
                continue
            ring = np.vstack([pts, pts[:1]]) if role == "areas" else pts
            scr = _to_screen(region, rv3d, (ring + [0.0, 0.0, oh]) * sc)
            for k in range(len(ring) - 1):
                a, b = scr[k], scr[k + 1]
                if not (np.isfinite(a).all() and np.isfinite(b).all()):
                    continue
                d, t = _seg_dist(m, a, b)
                if d <= PICK_PX and (best is None or d < best[0]):
                    world = float(np.hypot(*(ring[k + 1, :2] - ring[k, :2])))
                    px = max(float(np.hypot(*(b - a))), 1e-6)
                    xy = ring[k, :2] + t * (ring[k + 1, :2] - ring[k, :2])
                    best = (d, guid, xy, world / px)
    return None if best is None else best[1:]


def target_at(ctx, mouse):
    """What a click at mouse (region pixels) picked, as a ridge_core.hud.Target, or None."""
    if SESSION.project is None:
        return None
    region, rv3d = ctx.region, ctx.region_data
    if region is not None and rv3d is not None:  # 0.43.1 (Fen 261210): a station anywhere along its line first
        from . import station_hover

        found = station_hover.nearest(region, rv3d, mouse, getattr(SESSION, "station_labels", None))
        if found is not None:
            t = SESSION.hud.hud_station_target(*found)
            if t is not None:
                return t
    hit = pick_line(region, rv3d, mouse) if region is not None and rv3d is not None else None
    if hit is not None:
        guid, xy, per_px = hit
        return SESSION.hud.hud_target(guid, xy, PICK_PX * per_px)
    obj = ctx.active_object
    if obj is None or not obj.select_get():
        return None
    guid = obj.get("ridge_guid")
    return SESSION.hud.hud_target(guid) if guid else None


def _pick_in_lists(t):
    """The target picked in its list, so the panel's own fields are drawn for it."""
    from . import lists

    if t.key == "stations":
        lists.select("operations", t.guid)
        lists.select("stations", t.part)
    elif t.key in ("plants", "operations", "hardscape", "planting_areas"):
        lists.select(t.key, t.ident)


def _z_changed(self, ctx):
    t = STATE["target"]
    if t is None or t.key != "vertex" or STATE.get("syncing"):
        return
    try:
        STATE["target"] = SESSION.hud.hud_set(t, "Z", float(self.ridge_hud_z))
        SESSION.build_view()
    except Exception as e:  # said, not silent
        ridge_log.caught(e, "the HUD's height")


def _popup():
    """The small panel by the cursor."""
    bpy.ops.wm.call_panel(name="RIDGE_PT_hud", keep_open=True)


# the panel section that holds each kind of thing a click picks
SECTION_OF = {"plants": "planting", "operations": "operations", "stations": "operations", "hardscape": "hardscape",
              "planting_areas": "planting_areas"}  # fmt: skip


def _alone(ctx, target) -> bool:
    """The clicked thing's section shown alone in the Ridge panel, the thing picked in its list (0.105.40, Fen
    261223, of the search's way of showing one section: "when you use the 'click for options' mode could it also do
    the same thing?"). False: no section for it here, and the popup by the cursor is shown as before."""
    from . import ui
    from .ridge_core import panel

    try:
        top = panel.section(SECTION_OF[target.key])
        while top.parent:
            top = panel.section(top.parent)
        pid = dict(ui.section_panels()).get(top.title)
        if not pid:
            return False
        ui.show_alone(ctx if getattr(ctx, "window_manager", None) else bpy.context, panel.tab_of(top.key), pid)
        return bool(bpy.context.window_manager.ridge_focus)
    except Exception as e:  # never silently; the popup is still there
        ridge_log.caught(e, "showing what was clicked alone in the panel")
        return False


def show(ctx, target, mouse=None):
    """What was clicked: its section alone in the Ridge panel (0.105.40); a vertex's height, and anything with no
    section, in the popup at the cursor."""
    STATE["target"] = target
    if target is None:
        return False
    if target.key == "vertex":
        view = SESSION.hud.hud_options(target)
        if view and view.fields:
            STATE["syncing"] = True
            ctx.window_manager.ridge_hud_z = float(view.fields[0][1])
            STATE["syncing"] = False
    else:
        _pick_in_lists(target)
        if _alone(ctx, target):
            return True
    try:
        _popup()
    except RuntimeError as e:  # (no window to show it in: headless)
        ridge_log.caught(e, "the HUD popup")
        return False
    return True


class RIDGE_PT_hud(bpy.types.Panel):
    """The HUD's popup: compact (Fen 261124), the item's basic settings."""

    bl_idname = "RIDGE_PT_hud"
    bl_label = "Ridge HUD"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_ui_units_x = 24  # (0.105.30: all its options, so as wide as their labels need; it was 13)

    def draw(self, ctx):
        from . import lists

        lay = self.layout
        lay.scale_y = 0.85  # (compact: Blender draws one text size, so the rows are tighter instead)
        t = STATE["target"]
        if t is None or SESSION.project is None:
            lay.label(text="Nothing picked")
            return
        lay.label(text=t.title, icon="INFO")
        if t.key == "vertex":
            view = SESSION.hud.hud_options(t)
            col = lay.column()
            col.use_property_split = True
            col.use_property_decorate = False
            if view and view.fields:
                col.prop(ctx.window_manager, "ridge_hud_z", text=f"Height ({view.length})")
            for line in view.lines if view else ():
                lists.info_line(col, line)
            return
        try:
            # 0.105.30 (Fen 261223: "For info mode, Id always like to see all the options"; it showed a short form, a
            # plant's Status alone): what the panel shows under its list, all of it
            lists._draw_options(lay, ctx, t.key)
        except Exception as e:  # never silently
            ridge_log.caught(e, "the HUD")
            lay.label(text=f"Problem: {e}", icon="ERROR")


class RIDGE_OT_hud_watch(bpy.types.Operator):
    """While the HUD is on: a left click in the 3D View brings up what it picked"""

    bl_idname = "ridge.hud_watch"
    bl_label = "Ridge HUD"

    def invoke(self, ctx, event):
        if _WATCHING[0]:  # (one watcher is enough)
            return {"CANCELLED"}
        _WATCHING[0] = True
        try:  # 0.91.0 (Fen 261217: "It makes the cursor a questions mark"; Blender has none: its eyedropper)
            ctx.window.cursor_modal_set("EYEDROPPER")
        except (AttributeError, TypeError, RuntimeError):
            pass
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, ctx, event):
        wm = ctx.window_manager
        if not wm.ridge_hud_on:
            _end(ctx)
            return {"FINISHED"}
        # 0.91.0 (Fen 261217: "Right clicking or any other key or esc stops it, so it goes back to the normal cursor")
        if ends(event):
            _end(ctx)
            return {"FINISHED"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE" and ctx.area and ctx.area.type == "VIEW_3D":
            area, win = ctx.area, ctx.window
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            if region is None:
                return {"PASS_THROUGH"}
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            if not (0 <= mouse[0] <= region.width and 0 <= mouse[1] <= region.height):
                return {"PASS_THROUGH"}

            def later():  # (after Blender's own click has selected)
                try:
                    with bpy.context.temp_override(window=win, area=area, region=region):
                        show(bpy.context, target_at(bpy.context, mouse), mouse)
                except Exception as e:  # never silently
                    ridge_log.caught(e, "the HUD click")
                return None

            bpy.app.timers.register(later, first_interval=0.05)
        return {"PASS_THROUGH"}


def _end(ctx):
    """Click for options ended: its cursor back to Blender's own."""
    ctx.window_manager.ridge_hud_on = False
    _WATCHING[0] = False
    try:
        ctx.window.cursor_modal_restore()
    except (AttributeError, RuntimeError):
        pass


MOUSE_MOVES = {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "TIMER", "TIMER_REPORT", "TIMERREGION", "WINDOW_DEACTIVATE",
               "TRACKPADPAN", "TRACKPADZOOM", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "MIDDLEMOUSE", "NONE"}  # fmt: skip
MODIFIERS = {"LEFT_SHIFT", "RIGHT_SHIFT", "LEFT_CTRL", "RIGHT_CTRL", "LEFT_ALT", "RIGHT_ALT", "OSKEY"}


def ends(event) -> bool:
    """Whether this event ends Click for options: a right click, Esc, or any other key (not a modifier alone, not
    the mouse moving or the view being turned)."""
    if event.value != "PRESS" or event.type in MOUSE_MOVES or event.type in MODIFIERS:
        return False
    return event.type != "LEFTMOUSE"


class RIDGE_OT_hud_toggle(bpy.types.Operator):
    """Click for options (Alt+`): click a plant, Area, Alignment, station, vertex, hardscape or Planting Area and its settings come up by the cursor; a right click, Esc or any other key ends it"""  # noqa: E501

    bl_idname = "ridge.hud_toggle"
    bl_label = "Click for options"

    def execute(self, ctx):
        wm = ctx.window_manager
        if wm.ridge_hud_on and _WATCHING[0]:  # (pressed again: ended)
            wm.ridge_hud_on = False
            return {"FINISHED"}
        wm.ridge_hud_on = True
        if not _WATCHING[0]:
            bpy.ops.ridge.hud_watch("INVOKE_DEFAULT")
        self.report({"INFO"}, "Click something Ridge drew for its settings (right click, Esc or any key ends it)")
        return {"FINISHED"}


CLASSES = (RIDGE_PT_hud, RIDGE_OT_hud_watch, RIDGE_OT_hud_toggle)
_WATCHING = [False]  # whether the click watcher runs (not a project's: Blender's own window)


def _ensure_watching():
    """The HUD on by default (0.79.0, Fen 261216: "Can we also have the HUD on by default?"): its click watcher
    started in a 3D View once Blender has one, and again if it stopped while the HUD is on. Every 2 s, cheaply."""
    try:
        wm = bpy.context.window_manager
        if wm is None or not getattr(wm, "ridge_hud_on", False) or _WATCHING[0]:
            return 2.0
        for win in wm.windows:
            for area in win.screen.areas if win.screen else ():
                if area.type == "VIEW_3D":
                    region = next((r for r in area.regions if r.type == "WINDOW"), None)
                    with bpy.context.temp_override(window=win, area=area, region=region):
                        bpy.ops.ridge.hud_watch("INVOKE_DEFAULT")
                    return 2.0
    except Exception as e:  # (said; tried again in 2 s)
        ridge_log.caught(e, "starting the HUD")
    return 2.0


def register():
    bpy.types.WindowManager.ridge_hud_on = BoolProperty(
        name="Click for options",
        default=False,  # (0.91.0, Fen 261217: "Doesnt need a toggle": its key starts it, until 0.91 on all the time)
        description="On: clicking something Ridge drew shows its name and main setting by the mouse. Off: nothing",
    )
    bpy.types.WindowManager.ridge_hud_z = FloatProperty(
        name="Height",
        precision=2,
        step=10,
        update=undo.marks(_z_changed),
        description="The height of what was clicked (an Area's elevation, a spot's); type a new one to change it",
    )
    for c in CLASSES:
        bpy.utils.register_class(c)
    if not bpy.app.background and not bpy.app.timers.is_registered(_ensure_watching):
        bpy.app.timers.register(_ensure_watching, first_interval=2.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_ensure_watching):
        bpy.app.timers.unregister(_ensure_watching)
    _WATCHING[0] = False
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    del bpy.types.WindowManager.ridge_hud_z
    del bpy.types.WindowManager.ridge_hud_on
