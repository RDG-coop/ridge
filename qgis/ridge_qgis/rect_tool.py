"""A rectangle from three points, drawn on the map (0.25, Fen 261204: cut and fill by elevation's
+ › Draw on map "would use the 'rectangle from 3 points (distance)' option, so it can be at an
angle"). QGIS has that tool for digitising into a layer, but not for anything else to use, so this
is Ridge's own: click one corner, click the next (one side, at any angle), then move out and click
how far it reaches. Esc or a right click cancels. The shape is ridge_core.dimensions', the same as
Blender's."""

from __future__ import annotations

from qgis.core import QgsGeometry, QgsPointXY, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor

from .ridge_core import dimensions as dims


class Rect3Tool(QgsMapTool):
    _active = None  # the tool in use (kept so it isn't garbage-collected)

    @classmethod
    def start(cls, dock, done):
        """done(corners): called with its corners (map coordinates) when it is drawn."""
        canvas = dock.iface.mapCanvas() if getattr(dock, "iface", None) else None
        if canvas is None:
            dock.result("WARNING", "No map to draw on")
            return None
        tool = cls(canvas, dock, done)
        cls._active = tool
        tool.previous = canvas.mapTool()
        canvas.setMapTool(tool)
        dock.result("INFO", "Click one corner of the area, then the next, then how far it reaches. Esc to cancel")
        return tool

    def __init__(self, canvas, dock, done):
        super().__init__(canvas)
        self.dock, self.done, self.previous = dock, done, None
        self.dim = dims.DimInput(dims.RECT3)
        self.band = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    # ---- the drawing itself (the tests call these with map points)

    def move_to(self, x, y):
        self.dim.cursor = (float(x), float(y))
        self._show()

    def click_at(self, x, y) -> bool:
        """A click at a map point. Returns True when the rectangle is finished."""
        self.dim.cursor = (float(x), float(y))
        if not self.dim.click():
            self._show()
            return False
        corners = self.dim.finished_points()
        self.stop()
        self.done(corners)
        return True

    def _show(self):
        pts = self.dim.preview()
        if self.band is None:
            try:
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.GeometryType.LineGeometry)
            except AttributeError:  # (QGIS 3.34 has the kinds on QgsWkbTypes itself)
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.LineGeometry)
            self.band.setColor(QColor(255, 140, 0))
            self.band.setWidth(2)
        ring = [QgsPointXY(x, y) for x, y in (pts + pts[:1] if len(pts) > 2 else pts)]
        if len(ring) > 1:
            self.band.setToGeometry(QgsGeometry.fromPolylineXY(ring), None)

    def stop(self):
        if self.band is not None:
            try:
                self.canvas().scene().removeItem(self.band)
            except RuntimeError:  # (the canvas went first)
                pass
            self.band = None
        canvas = self.canvas()
        if canvas is not None and canvas.mapTool() is self:
            canvas.unsetMapTool(self)
            if self.previous is not None:
                canvas.setMapTool(self.previous)
        type(self)._active = None

    # ---- Qt's events

    def canvasMoveEvent(self, e):  # noqa: N802 (Qt's name)
        p = self.toMapCoordinates(e.pos())
        self.move_to(p.x(), p.y())

    def canvasReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.RightButton:
            self.stop()
            self.dock.result("INFO", "Nothing drawn")
            return
        p = self.toMapCoordinates(e.pos())
        self.click_at(p.x(), p.y())

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.stop()
            self.dock.result("INFO", "Nothing drawn")


class Line2Tool(Rect3Tool):
    """A straight line by two clicks on the map (0.26: a section line). Esc or a right click cancels."""

    HINT = "Click where the section starts, then where it ends. Esc to cancel"

    @classmethod
    def start(cls, dock, done):
        """done([(x, y), (x, y)]): called with the two ends (map coordinates) when it is drawn."""
        canvas = dock.iface.mapCanvas() if getattr(dock, "iface", None) else None
        if canvas is None:
            dock.result("WARNING", "No map to draw on")
            return None
        tool = cls(canvas, dock, done)
        Rect3Tool._active = tool
        tool.previous = canvas.mapTool()
        canvas.setMapTool(tool)
        dock.result("INFO", cls.HINT)
        return tool

    def __init__(self, canvas, dock, done):
        super().__init__(canvas, dock, done)
        self.first, self.cursor = None, None

    def move_to(self, x, y):
        self.cursor = (float(x), float(y))
        self._show()

    def click_at(self, x, y) -> bool:
        """A click at a map point. Returns True when the line is finished."""
        if self.first is None:
            self.first = (float(x), float(y))
            return False
        ends = [self.first, (float(x), float(y))]
        self.stop()
        if ends[0] != ends[1]:
            self.done(ends)
        return True

    def _show(self):
        if self.first is None or self.cursor is None:
            return
        if self.band is None:
            try:
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.GeometryType.LineGeometry)
            except AttributeError:  # (QGIS 3.34 has the kinds on QgsWkbTypes itself)
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.LineGeometry)
            self.band.setColor(QColor(255, 140, 0))
            self.band.setWidth(2)
        self.band.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*self.first), QgsPointXY(*self.cursor)]), None)


class PolygonTool(Line2Tool):
    """An outline by clicks on the map (0.43.1, Fen 261210: "Under work area, can we have an option to make a new one
    from drawing it too?"): a click a corner; a double-click, a right click or Enter closes it (three corners at
    least); Esc cancels; Backspace takes the last corner back."""

    HINT = "Click the work area's corners; double-click, right-click or Enter to finish. Esc to cancel"

    def __init__(self, canvas, dock, done):
        super().__init__(canvas, dock, done)
        self.corners = []

    def click_at(self, x, y) -> bool:
        p = (float(x), float(y))
        if not self.corners or self.corners[-1] != p:
            self.corners.append(p)
        self._show()
        return False

    def finish(self) -> bool:
        """Closed and handed over (three corners at least). Returns True when it was."""
        pts = list(self.corners)
        self.stop()
        if len(pts) < 3:
            self.dock.result("INFO", "Nothing drawn: a work area needs three corners at least")
            return False
        self.done(pts)
        return True

    def _show(self):
        pts = list(self.corners) + ([self.cursor] if self.cursor is not None and self.corners else [])
        if len(pts) < 2:
            return
        if self.band is None:
            try:
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.GeometryType.LineGeometry)
            except AttributeError:  # (QGIS 3.34 has the kinds on QgsWkbTypes itself)
                self.band = QgsRubberBand(self.canvas(), QgsWkbTypes.LineGeometry)
            self.band.setColor(QColor(240, 140, 25))
            self.band.setWidth(2)
        ring = pts + pts[:1] if len(pts) > 2 else pts
        self.band.setToGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*q) for q in ring]), None)

    def canvasReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.RightButton:
            self.finish()
            return
        p = self.toMapCoordinates(e.pos())
        self.click_at(p.x(), p.y())

    def canvasDoubleClickEvent(self, e):  # noqa: N802
        self.finish()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish()
        elif e.key() == Qt.Key.Key_Backspace and self.corners:
            self.corners.pop()
            self._show()
        elif e.key() == Qt.Key.Key_Escape:
            self.stop()
            self.dock.result("INFO", "Nothing drawn")


class PointTool(Line2Tool):
    """One click on the map (0.45: a spot elevation). Esc or a right click cancels."""

    HINT = "Click where the spot elevation goes. Esc to cancel"

    def click_at(self, x, y) -> bool:
        self.stop()
        self.done((float(x), float(y)))
        return True

    def _show(self):
        pass


class ClicksTool(Line2Tool):
    """A few clicks on the map, one after another (0.105.36: a dimension's first point, its second and where its
    line goes; a leader's point and where its text goes), a line from the clicks so far to the cursor. Enter ends
    it early where the last click is optional; Esc or a right click cancels."""

    HINT = "Click its points. Esc to cancel"
    COUNT = 2  # how many clicks finish it
    LEAST = 2  # how many are enough when Enter is pressed

    def __init__(self, canvas, dock, done):
        super().__init__(canvas, dock, done)
        self.points = []

    def click_at(self, x, y) -> bool:
        self.points.append((float(x), float(y)))
        self.first = self.points[-1]
        if len(self.points) < self.COUNT:
            return False
        return self.finish()

    def finish(self) -> bool:
        pts = list(self.points)
        self.stop()
        if len(pts) >= self.LEAST:
            self.done(pts)
            return True
        self.dock.result("INFO", "Nothing drawn")
        return False

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and len(self.points) >= self.LEAST:
            self.finish()
            return
        super().keyPressEvent(e)


class DimensionTool(ClicksTool):
    HINT = ("Click the dimension's first point, its second, then where its line goes (Enter: the usual offset). "
            "A click on a vertex, a plant or a building's corner snaps to it. Esc to cancel")  # fmt: skip
    COUNT, LEAST = 3, 2


class LeaderTool(ClicksTool):
    HINT = "Click what the leader points at (it snaps to the design), then where its text goes. Esc to cancel"
    COUNT, LEAST = 2, 2


class CentredRectTool(Rect3Tool):
    """A rectangle from its centre (0.100.0, Fen 261220: Crop project, "draw a rectangle from a center point"): click
    the centre, move out and click a corner. Esc or a right click cancels."""

    HINT = "Click the centre of the area to keep, then a corner. Esc to cancel"

    @classmethod
    def start(cls, dock, done):
        """done(corners): called with the four corners (map coordinates) when it is drawn."""
        canvas = dock.iface.mapCanvas() if getattr(dock, "iface", None) else None
        if canvas is None:
            dock.result("WARNING", "No map to draw on")
            return None
        tool = cls(canvas, dock, done)
        Rect3Tool._active = tool
        tool.previous = canvas.mapTool()
        canvas.setMapTool(tool)
        dock.result("INFO", cls.HINT)
        return tool

    def __init__(self, canvas, dock, done):
        super().__init__(canvas, dock, done)
        self.dim = dims.DimInput(dims.CENTRED)
