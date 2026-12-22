"""A station under the mouse (0.43, Fen 261209): "turn the station labels off but if I hover over a station i get
the label for just that station ... if I click that station its settings come up in the Station side panel".

One watcher (a modal operator that only looks, every event passed on to Blender): on a mouse move it finds the
station nearest the mouse on the screen (within PICK_PX), and the labels' drawing shows that one's label when
Station Labels is off; on a click there (a press and release without a drag), the station is picked in the
Stations list, its Alignment in Operations, so its rows are in the panel. Started when the add-on starts and
after every file is opened (Blender drops modal operators when it opens a file)."""

from __future__ import annotations

import bpy

from . import ridge_log

PICK_PX = 14  # how near (pixels) the mouse must be to a station
HOVER = {"guid": None, "station": None}
STATE = {"running": False, "press": None}


def is_hovered(q) -> bool:
    return bool(q.get("station")) and q.get("station") == HOVER["station"] and q.get("guid") == HOVER["guid"]


def nearest(region, rv3d, mouse, labels):
    """(guid, station key) of the station drawn nearest mouse (region pixels), within PICK_PX, else None."""
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    best = None
    for q in labels or []:
        if not q.get("station") or q.get("point") is None:
            continue
        at = location_3d_to_region_2d(region, rv3d, q["point"])
        if at is None:
            continue
        d = ((at.x - mouse[0]) ** 2 + (at.y - mouse[1]) ** 2) ** 0.5
        if q.get("ends"):  # (0.43.1, Fen 261210: anywhere along its line)
            a, b = (location_3d_to_region_2d(region, rv3d, e) for e in q["ends"])
            if a is not None and b is not None:
                d = min(d, _to_segment(mouse, (a.x, a.y), (b.x, b.y)))
        if d <= PICK_PX and (best is None or d < best[0]):
            best = (d, q["guid"], q["station"])
    return None if best is None else best[1:]


def _to_segment(m, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    ll = dx * dx + dy * dy
    t = 0.0 if ll <= 0 else max(0.0, min(1.0, ((m[0] - a[0]) * dx + (m[1] - a[1]) * dy) / ll))
    return ((a[0] + t * dx - m[0]) ** 2 + (a[1] + t * dy - m[1]) ** 2) ** 0.5


def set_hover(found) -> bool:
    """Remember what is under the mouse; True when it changed (the view is to be drawn again)."""
    guid, key = found if found else (None, None)
    if HOVER["guid"] == guid and HOVER["station"] == key:
        return False
    HOVER.update(guid=guid, station=key)
    return True


def pick(found) -> bool:
    """The station picked in its list (its Alignment in Operations first). True when it was."""
    from . import lists

    if not found:
        return False
    guid, key = found
    lists.select("operations", guid)
    return bool(lists.select("stations", key))


class RIDGE_OT_station_watch(bpy.types.Operator):
    """Follows the mouse over the stations: a station's label on hover, its settings on a click"""

    bl_idname = "ridge.station_watch"
    bl_label = "Ridge stations under the mouse"
    bl_options = {"INTERNAL"}

    def invoke(self, ctx, event):
        if STATE["running"]:
            return {"CANCELLED"}
        STATE["running"] = True
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, ctx, event):
        from .session import SESSION

        try:
            if event.type == "LEFTMOUSE" and event.value == "PRESS":  # (0.102.0: the keys held, for the lists)
                from . import lists

                lists.clicked_with(event.shift, event.ctrl or event.oskey)
            if event.type not in ("MOUSEMOVE", "LEFTMOUSE") or SESSION.project is None:
                return {"PASS_THROUGH"}
            labels = getattr(SESSION, "station_labels", None)
            area = ctx.area
            if not labels or area is None or area.type != "VIEW_3D":
                if event.type == "MOUSEMOVE" and set_hover(None) and area is not None:
                    area.tag_redraw()
                return {"PASS_THROUGH"}
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            rv3d = area.spaces.active.region_3d if area.spaces.active else None
            if region is None or rv3d is None:
                return {"PASS_THROUGH"}
            mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            if not (0 <= mouse[0] <= region.width and 0 <= mouse[1] <= region.height):
                return {"PASS_THROUGH"}
            found = nearest(region, rv3d, mouse, labels)
            if event.type == "MOUSEMOVE":
                if set_hover(found):
                    area.tag_redraw()
            elif event.value == "PRESS":
                STATE["press"] = (mouse, found)
            elif event.value == "RELEASE":
                press, STATE["press"] = STATE["press"], None
                moved = press is None or abs(press[0][0] - mouse[0]) + abs(press[0][1] - mouse[1]) > 4
                if found and not moved and press[1] == found:
                    bpy.app.timers.register(lambda f=found: (pick(f), None)[1], first_interval=0.05)
        except Exception as e:  # never silently, never in Blender's way
            ridge_log.caught(e, "the station under the mouse")
        return {"PASS_THROUGH"}

    def cancel(self, ctx):
        STATE["running"] = False


def start() -> None:
    """Start the watcher (once) where there is a window; tried again shortly when there isn't one yet."""
    if bpy.app.background or STATE["running"]:
        return

    def attempt():
        if STATE["running"]:
            return None
        wm = bpy.context.window_manager
        win = wm.windows[0] if wm and wm.windows else None
        if win is None:
            return 1.0
        try:
            with bpy.context.temp_override(window=win):
                bpy.ops.ridge.station_watch("INVOKE_DEFAULT")
        except Exception as e:  # noqa: BLE001 (tried again later)
            ridge_log.caught(e, "starting the station watcher")
            return 2.0
        return None

    bpy.app.timers.register(attempt, first_interval=0.5)


def after_open() -> None:
    """A file was opened: Blender dropped the watcher with the old window manager."""
    STATE["running"] = False
    set_hover(None)
    start()


CLASSES = (RIDGE_OT_station_watch,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    start()


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    STATE["running"] = False
