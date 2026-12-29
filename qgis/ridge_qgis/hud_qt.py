"""The HUD in QGIS (0.16, Fen 261124): with it on, a click on the map picks what Ridge drew there
and its basic settings come up in a small box by the cursor (a smaller font than the panel; Enter
applies, Esc closes). What a click picked and its settings come from Ridge Core (ridge_core.hud);
this only finds the feature under the cursor and draws the box.

While it's on the HUD is QGIS's map tool; the tool that was in use comes back when it's off."""

from __future__ import annotations

from qgis.core import QgsFeatureRequest, QgsRectangle
from qgis.gui import QgsMapTool
from qgis.PyQt.QtCore import QPoint, Qt
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout

from .ridge_core import log as ridge_log

# the layers a click looks in, first found wins (points and stations before the lines and areas)
ROLES = ("plants", "stations", "linears", "areas", "hardscape", "planting_areas")
PICK_PX = 8  # how near (screen pixels) a click must be to a feature, a station or a vertex


def pick(session, canvas, map_point, px=PICK_PX):
    """(role, element GlobalId) of the first Ridge feature under map_point, else (None, None)."""
    upp = canvas.mapUnitsPerPixel()
    r = px * upp
    rect = QgsRectangle(map_point.x() - r, map_point.y() - r, map_point.x() + r, map_point.y() + r)
    from qgis.core import QgsGeometry, QgsPointXY

    here = QgsGeometry.fromPointXY(QgsPointXY(map_point.x(), map_point.y()))
    for role in ROLES:
        lyr = session.layer(role)
        if lyr is None:
            continue
        try:
            node = canvas.layers()
            if node and lyr not in node:
                continue  # (a hidden layer isn't clicked)
        except Exception as e:  # never silently
            ridge_log.caught(e, "hud layers")
        best, dist = None, None
        for f in lyr.getFeatures(QgsFeatureRequest().setFilterRect(rect)):
            d = f.geometry().distance(here)
            if d <= r and (dist is None or d < dist):
                best, dist = f, d
        if best is not None:
            if best.fields().indexOf("ridge_guid") < 0:
                continue
            return role, str(best["ridge_guid"])
    return None, None


class HudBox(QFrame):
    """The small floating box: its title, the basic settings, the status buttons."""

    def __init__(self, dock):
        super().__init__(dock.iface.mapCanvas() if dock.iface else None, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint)  # fmt: skip
        self.dock, self.target = dock, None
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("RidgeHud")
        f = self.font()
        f.setPointSizeF(max(f.pointSizeF() - 1.5, 7.0))  # (Fen 261124: a bit smaller than the panel)
        self.setFont(f)
        self.setStyleSheet("#RidgeHud { border: 1px solid palette(mid); border-radius: 4px; }")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(6, 3, 6, 4)
        self.lay.setSpacing(2)
        top = QHBoxLayout()
        self.title = QLabel("")
        tf = self.title.font()
        tf.setBold(True)
        self.title.setFont(tf)
        close = QToolButton()
        close.setText("×")
        close.setAutoRaise(True)
        close.clicked.connect(self.hide)
        top.addWidget(self.title, 1)
        top.addWidget(close)
        self.lay.addLayout(top)
        self.body = None
        self.setMaximumWidth(300)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(e)

    def show_for(self, target, global_pos: QPoint | None = None):
        from .panel_qt import options_form

        s = self.dock.session
        self.target = target
        view = s.hud.hud_options(target)
        if view is None:
            self.hide()
            return
        self.title.setText(target.title)
        if self.body is not None:
            self.lay.removeWidget(self.body)
            self.body.deleteLater()
        self.body = QFrame()
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(2)
        form = options_form(view, self._set)
        form.setFont(self.font())
        bl.addWidget(form)
        if view.buttons:
            row = QHBoxLayout()
            row.setSpacing(1)
            for action, label in view.buttons:
                b = QPushButton(label.replace("Status: ", ""))
                b.setFont(self.font())
                b.setToolTip(label)
                b.clicked.connect(lambda _c=False, a=action: self._act(a))
                row.addWidget(b)
            bl.addLayout(row)
        self.lay.addWidget(self.body)
        self.adjustSize()
        if global_pos is not None:
            self.move(global_pos + QPoint(14, 10))  # next to the cursor, not under it
        self.show()
        self.raise_()

    def _after(self):
        s = self.dock.session
        s.load_layers()
        self.dock.refresh_ui()

    def _set(self, key, value):
        if getattr(self.dock, "_busy_now", False):
            return
        try:
            self.target = self.dock.session.hud.hud_set(self.target, key, value)
        except Exception as e:  # said, not silent
            self.dock.result("WARNING", f"That couldn't be changed: {e}")
            return
        self._after()
        self.show_for(self.target)

    def _act(self, action):
        if getattr(self.dock, "_busy_now", False):
            return
        try:
            msg = self.dock.session.hud.hud_action(self.target, action)
        except Exception as e:
            self.dock.result("WARNING", f"That couldn't be done: {e}")
            return
        self._after()
        self.dock.result("INFO", msg)
        self.show_for(self.target)


class HudTool(QgsMapTool):
    """The HUD's map tool: a click picks; nothing is drawn or moved."""

    def __init__(self, dock):
        super().__init__(dock.iface.mapCanvas())
        self.dock = dock
        self.box = HudBox(dock)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)

    def canvasReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:  # 0.43.1 (Fen 261210: "stuck in it"): a right-click leaves it
            self.leave()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.click(e.mapPoint(), e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos())

    def keyPressEvent(self, e):  # noqa: N802 (Qt's name)
        # 0.91.0 (Fen 261217: "Right clicking or any other key or esc stops it"): any key but a modifier alone
        lone = (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Meta, Qt.Key.Key_Alt, Qt.Key.Key_AltGr)
        if e.key() not in lone:
            self.leave()
            e.accept()
            return
        super().keyPressEvent(e)

    def leave(self):
        """The pop-up menu switched off: its box hidden, the map tool from before back (Esc, a right-click)."""
        try:
            self.box.hide()
        except RuntimeError:
            pass
        try:
            if self.dock is None:
                raise RuntimeError("its panel is gone")
            self.dock.set_hud(False)
        except RuntimeError as e:  # 0.90.0: a tool whose panel went away (Update from zip) steps aside, and says so
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the click tool's panel is gone: the tool taken off the map")
            canvas = self.canvas()
            if canvas is not None and canvas.mapTool() is self:
                canvas.unsetMapTool(self)

    def click(self, map_point, global_pos=None):
        """Pick at map_point and show its settings (also called by the tests)."""
        if self.dock is None:  # (0.90.0: its panel went away)
            self.leave()
            return None
        if getattr(self.dock, "_busy_now", False):
            return None
        s = self.dock.session
        if s is None or s.project is None:
            return None
        # 0.43.1 (Fen 261210: "if the '?' pop up menu could select the station along the whole station line"): a
        # station's line first, anywhere along it
        from .station_hover import nearest

        units = self.canvas().mapUnitsPerPixel()
        found = nearest(getattr(s, "station_points", None), map_point.x(), map_point.y(), PICK_PX * units)
        if found is not None:
            target = s.hud.hud_station_target(found[0], found[1])
            if target is not None:
                self.box.show_for(target, global_pos)
                return target
        role, guid = pick(s, self.canvas(), map_point)
        if guid is None:
            self.box.hide()
            return None
        xy = s.project.to_local_xy(map_point.x(), map_point.y())
        tol = PICK_PX * self.canvas().mapUnitsPerPixel() / s.project.map_scale
        target = s.hud.hud_target(guid, xy, tol)
        if target is None:
            self.box.hide()
            return None
        if self.dock.show_alone_for(target):  # (0.105.40: its section alone in the side panel, no box)
            self.box.hide()
            return target
        self.box.show_for(target, global_pos)
        return target

    def deactivated(self):
        self.box.hide()
        super().deactivated()
