"""Add stations by clicking on an Alignment on the map (0.10.0; Fen 261122). Near one of its vertices
(within 12 pixels) the station is tied to that vertex; anywhere else it stays at the station
number there. Each click adds one; Esc, a right-click or another map tool ends it."""

from __future__ import annotations

from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject
from qgis.gui import QgsMapToolEmitPoint
from qgis.PyQt.QtCore import Qt

SNAP_PIXELS = 12


class StationTool(QgsMapToolEmitPoint):
    _active = None  # the tool in use (kept so it isn't garbage-collected)

    @classmethod
    def start(cls, dock, guid):
        canvas = dock.iface.mapCanvas() if getattr(dock, "iface", None) else None
        if canvas is None:
            dock.result("WARNING", "No map to click on")
            return None
        tool = cls(canvas, dock, guid)
        cls._active = tool
        tool.previous = canvas.mapTool()
        canvas.setMapTool(tool)
        dock.result("INFO", "Click on the Alignment to add a station (near a vertex: tied to it). Esc to stop")
        return tool

    def __init__(self, canvas, dock, guid):
        super().__init__(canvas)
        self.dock, self.guid, self.previous = dock, guid, None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def _local(self, point):
        """A map point in the Alignment's coordinates (the project's CRS, less its origin)."""
        s = self.dock.session
        crs = QgsCoordinateReferenceSystem(f"EPSG:{s.project.epsg}")
        canvas_crs = self.canvas().mapSettings().destinationCrs()
        if canvas_crs != crs:
            point = QgsCoordinateTransform(canvas_crs, crs, QgsProject.instance()).transform(point)
        return s.project.to_local_xy(point.x(), point.y())

    def add_at(self, point, units_per_pixel):
        """Add the station for a click at a map point (tests call this directly)."""
        s = self.dock.session
        try:
            new, what = s.alignments.add_station_at(self.guid, self._local(point), SNAP_PIXELS * units_per_pixel)
        except Exception as e:
            return self.dock._report(e)
        provider = self.dock.lists["operations"].provider
        self.guid = provider.stations_changed(self.guid, new, what)
        return self.guid

    def canvasReleaseEvent(self, e):  # noqa: N802 (Qt's name)
        if e.button() == Qt.MouseButton.RightButton:
            return self.stop()
        self.add_at(self.toMapCoordinates(e.pos()), self.canvas().mapUnitsPerPixel())
        return None

    def keyPressEvent(self, e):  # noqa: N802 (Qt's name)
        if e.key() == Qt.Key.Key_Escape:
            self.stop()

    def stop(self):
        canvas = self.canvas()
        if canvas.mapTool() is self:
            canvas.unsetMapTool(self)
            if self.previous is not None:
                canvas.setMapTool(self.previous)
        StationTool._active = None
        self.dock.result("INFO", "Stations: done")
