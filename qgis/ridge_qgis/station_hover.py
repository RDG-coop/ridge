"""A station under the mouse in QGIS (0.43, Fen 261209: "turn the station labels off but if I hover over a station
i get the label for just that station ... if I click that station its settings come up in the Station side panel").

One watcher on the map: it only looks, whatever map tool is in use, and passes every event on. With Station Labels
off, the station nearest the mouse (within PICK_PX) has its label shown by the cursor; a click there (a press and
release without a drag) picks it in the Stations list under its Alignment, so its rows are in the panel. The
stations' points come from the last drawing of the stations' layers (session.station_points)."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject

from .ridge_core import log as ridge_log

PICK_PX = 10


def _to_segment(x, y, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = 0.0 if ll <= 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ll))
    return ((ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2) ** 0.5


def nearest(points, x, y, tolerance):
    """(guid, station key, label) of the station whose line passes nearest (x, y) in map units, within tolerance,
    else None (0.43.1, Fen 261210: anywhere along its line, not only at its point)."""
    best = None
    for rec in points or ():
        px, py, guid, key, text = rec[:5]
        d = ((px - x) ** 2 + (py - y) ** 2) ** 0.5
        if len(rec) >= 7:
            d = min(d, _to_segment(x, y, rec[5], rec[6]))
        if d <= tolerance and (best is None or d < best[0]):
            best = (d, guid, key, text)
    return None if best is None else best[1:]


def pick(dock, guid, key) -> bool:
    """The station picked in the Stations list under its Alignment (that opened first). True when it was."""
    s = dock.session
    if s is None or s.project is None:
        return False
    box = dock.sections.get("operations")
    if box is not None and (box.isCollapsed() or not box.isVisible()):
        dock.open_section("operations")
    s.station_pick = key  # (the Stations list picks it when it is filled)
    ops = dock.lists.get("operations")
    if ops is None:
        return False
    was = ops.current_id()
    if not ops.select_id(guid):
        return False
    from .panel_qt import RidgeList

    if was == guid:  # (already open: its Stations list is there)
        sub = next((w for w in ops.findChildren(RidgeList) if w.key == "stations" and w.isVisibleTo(ops)), None)
        if sub is not None:
            return bool(sub.select_id(key))
    return True


class Watcher(QObject):
    """The map's mouse, watched: a station's label on hover, its rows on a click."""

    def __init__(self, dock, canvas):
        super().__init__(canvas)
        self.dock, self.canvas = dock, canvas
        self.press = None
        self.shown = None
        canvas.viewport().installEventFilter(self)
        canvas.viewport().setMouseTracking(True)

    def _found(self, pos):
        s = self.dock.session
        if s is None or s.project is None:
            return None
        pts = getattr(s, "station_points", None)
        if not pts:
            return None
        pt = self.canvas.getCoordinateTransform().toMapCoordinates(pos.x(), pos.y())
        return nearest(pts, pt.x(), pt.y(), PICK_PX * self.canvas.mapUnitsPerPixel())

    def eventFilter(self, obj, event):  # noqa: N802 (Qt's name)
        try:
            t = event.type()
            if t == QEvent.Type.MouseMove:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                glob = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos()
                self.hover(pos, glob)
            elif t == QEvent.Type.MouseButtonPress:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                self.press = (pos, self._found(pos))
            elif t == QEvent.Type.MouseButtonRelease:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                self.release(pos)
            elif t == QEvent.Type.Leave:
                self._tip(None, None)
        except Exception as e:  # never silently, never in the map's way
            ridge_log.caught(e, "the station under the mouse")
        return False

    def hover(self, pos, global_pos):
        s = self.dock.session
        found = self._found(pos) if (s is not None and not getattr(s, "station_labels_on", True)) else None
        self._tip(found, global_pos)
        return found

    def release(self, pos):
        press, self.press = self.press, None
        if press is None or press[1] is None:
            return False
        moved = abs(press[0].x() - pos.x()) + abs(press[0].y() - pos.y()) > 4
        found = self._found(pos)
        if moved or found is None or found[:2] != press[1][:2]:
            return False
        return pick(self.dock, found[0], found[1])

    def _tip(self, found, global_pos):
        from qgis.PyQt.QtWidgets import QToolTip

        key = found[:2] if found else None
        if key == self.shown:
            return
        self.shown = key
        if found and global_pos is not None:
            QToolTip.showText(global_pos, found[2], self.canvas)
        else:
            QToolTip.hideText()


def install(dock):
    """Watch the map (once)."""
    canvas = dock.iface.mapCanvas() if dock.iface is not None else None
    if canvas is None or getattr(dock, "station_watcher", None) is not None:
        return None
    dock.station_watcher = Watcher(dock, canvas)
    return dock.station_watcher
