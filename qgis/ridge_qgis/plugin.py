"""Plugin entry: a toolbar/menu action that shows the Ridge panel, and the
Update shortcut."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QAction, QKeySequence

from .ridge_core import log as ridge_log

REFRESH_KEY = "Alt+X"  # Refresh's key (0.105.30); the same as ridge_core.panel.REFRESH_KEY


class RidgePlugin:
    """The QGIS plugin: the Ridge panel, toolbar button and Refresh shortcut."""

    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.actions = []

    def initGui(self):
        from .dock import RidgeDock

        # 0.90.0 (Fen 261217: "lets have ridge catch python errors too just in case"): an error in Ridge's code that
        # QGIS shows is also written, with its traceback, to the diagnostics file and Copy diagnostics
        self._unhook = ridge_log.install_hook("ridge_qgis")

        self.dock = RidgeDock(self.iface, self.iface.mainWindow())
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.hide()
        from qgis.PyQt.QtCore import QTimer

        QTimer.singleShot(1000, self.dock.reconnect_after_update)  # (0.68.0: after Update from zip, opened again)

        import os

        from qgis.PyQt.QtGui import QIcon

        show = QAction(
            QIcon(os.path.join(os.path.dirname(__file__), "icons", "ridge32.png")), "Ridge", self.iface.mainWindow()
        )
        show.setToolTip("Show the Ridge panel")
        show.triggered.connect(lambda: (self.dock.show(), self.dock.raise_()))
        self.iface.addToolBarIcon(show)
        self.iface.addPluginToMenu("Ridge", show)

        # 0.105.30 (Fen 261223: "Alt X for Refresh ... changable in the settings"): Alt+X (Option+X on a Mac), the
        # left hand's; it was Control+Shift+E. Registered with QGIS, so Settings > Keyboard Shortcuts (search
        # "Ridge") changes it and QGIS keeps the change
        # (the plugin loads before its dependencies are installed: the panel's texts, which name the same key,
        # need IfcOpenShell; qgis/tests/test_091_qgis.py holds the two to be one)
        seq = REFRESH_KEY
        upd = QAction("Ridge: Refresh", self.iface.mainWindow())
        upd.setShortcut(QKeySequence(seq))
        upd.triggered.connect(lambda: self.dock.session and self.dock.refresh_project())
        self.iface.registerMainWindowAction(upd, seq)
        self.iface.addPluginToMenu("Ridge", upd)
        self.actions = [show, upd]
        # (Ridge no longer adds tools to the Processing Toolbox: RDG's scripts and models stay in
        # QGIS's own Scripts and Models folders, Fen 261123)

    def unload(self):
        unhook = getattr(self, "_unhook", None)
        if unhook is not None:
            unhook()
            self._unhook = None
        for a in self.actions:
            self.iface.removePluginMenu("Ridge", a)
            self.iface.removeToolBarIcon(a)
            try:
                self.iface.unregisterMainWindowAction(a)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "plugin.unload")
        if self.dock is not None:
            self.dock.close_down()
            if self.dock.session:
                self.dock.session.close()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
