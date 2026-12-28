"""The Ridge panel."""

from __future__ import annotations

import collections
import os
import platform
from functools import partial

from qgis.core import Qgis, QgsApplication, QgsMessageLog, QgsProject
from qgis.PyQt.QtCore import QFileSystemWatcher, QSettings, Qt, QThread, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import deps, panel_qt
from .panel_qt import OneLine, RidgeList
from .project_events import ProjectEventsMixin
from .ridge_core import log as ridge_log
from .tasks import TasksMixin

SETTING_IFCMERGE = "ridge/ifcmerge_path"
SETTING_RECOVERY = "ridge/recovery_copy"  # keep a recovery copy after each Refresh (default on)
SETTING_EJECT_ON_SAVE = "ridge/eject_on_save"  # also write the emergency export at every Save (default off)


def _no_click_value(slot):
    """A button's click hands its slot Qt's "checked" (False). A method whose first setting is a path
    took that False for the path and quietly did nothing (Save IFC as…, Fen 261210; before it the soils
    and AR exports, 261204). Ridge's buttons call their method with nothing."""

    def clicked(*_ignored):
        return slot()

    return clicked


def _settle_box(box) -> None:
    """A section shown again with its arrow and its contents in step (0.58.0: the ghost box): its state set again,
    quietly (no other section closed by it)."""
    if not hasattr(box, "setCollapsed"):
        return
    was = box.isCollapsed()
    box.blockSignals(True)
    try:
        box.setCollapsed(not was)
        box.setCollapsed(was)
    finally:
        box.blockSignals(False)


PENDING_SOON_MS = 250  # an edit in a Ridge layer: the panel brought up to date this long after the edits pause
PENDING_FALLBACK_MS = 10000  # ... and a slow tick for what no layer says (0.60.0; every 1.5 s until then)


RECONNECT_AFTER_UPDATE = "ridge/reconnect_after_update"  # (0.68.0) set by Update from zip, read once after it


MIN_WIDTH = 60  # (0.97.0) the narrowest the panel can be made: its contents scroll sideways past it


class RidgeDock(TasksMixin, ProjectEventsMixin, QDockWidget):
    # Background tasks must never touch widgets. Log messages from any thread go
    # through this signal, which Qt delivers on the main thread.
    """The Ridge panel: project, state, terrain, surveys, edits and settings."""

    _log_signal = pyqtSignal(str, int)

    def __init__(self, iface, parent=None):
        super().__init__("Ridge", parent)
        self.iface = iface
        self.session = None
        self.logbuf = collections.deque(maxlen=300)
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self._file_changed)
        self._saving = False
        self.setObjectName("RidgeDock")
        self._log_signal.connect(self._log_main, Qt.ConnectionType.QueuedConnection)
        from qgis.PyQt.QtWidgets import QScrollArea

        body = QWidget()
        self.lay = QVBoxLayout(body)
        scroll = QScrollArea()  # the panel scrolls inside itself rather than stretching the window
        scroll.setWidgetResizable(True)
        # 0.97.0 (Fen 261219, QGIS 4.4: "the Ridge menu cannot be resized smaller than this, it needs to be fully
        # resizable"): the panel's width is the person's; what doesn't fit scrolls sideways, and neither the scroll
        # area nor the dock asks for its contents' width (an explicit minimum: Qt 6 lays out by it, not the hint)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setMinimumWidth(MIN_WIDTH)
        scroll.setWidget(body)
        self.setWidget(scroll)
        self.setMinimumWidth(MIN_WIDTH)
        if deps.missing():
            # IfcOpenShell (or another library) isn't installed yet: the full panel can't be built
            # without it, so show only the Install button and the log; the panel builds itself
            # once the install works (issue #2: the plugin failed to load instead).
            self._build_setup()
            return
        self._start()

    def _start(self):
        """Build the full panel and start listening to the QGIS project."""
        iface = self.iface
        self._length_units()  # (0.56.5: feet or inches beside each length, in every options form)
        self._build()
        qp = QgsProject.instance()
        qp.aboutToBeCleared.connect(self._project_about_to_clear)
        qp.cleared.connect(self._project_cleared)
        qp.readProject.connect(self._project_read)
        qp.layerTreeRoot().addedChildren.connect(self._tree_added)
        view = iface.layerTreeView() if iface else None
        if view is not None and hasattr(view, "contextMenuAboutToShow"):  # QGIS 3.32+
            view.contextMenuAboutToShow.connect(self._layer_menu)
        qp.projectSaved.connect(self._qgis_project_saved)
        self._time_map()
        self._install_tab()
        self._install_sections_menu()
        try:  # 0.43: a station's label on hover, its rows on a click
            from . import station_hover

            station_hover.install(self)
        except Exception as e:  # never silently, never in the way of the panel
            ridge_log.caught(e, "watching the map for stations")
        try:
            from . import phase_layers

            phase_layers.install_designer_hooks(self)
        except Exception as e:  # never silently, never in the way of the panel
            ridge_log.caught(e, "watching print layouts for stale phases")
        try:  # 0.43: the Ridge menu in the menu bar, the map's right-click menu, the tabs by the mouse
            from . import ridge_menu

            ridge_menu.install(self)
        except Exception as e:  # never silently, never in the way of the panel
            ridge_log.caught(e, "the Ridge menu")
        self.refresh_ui()

    def _hardscape_merge_row(self):
        """Merge where they meet [x] within [0.5] ft (0.46), above the Hardscape list."""
        from qgis.PyQt.QtWidgets import QDoubleSpinBox, QWidget

        from .ridge_core import panel

        w = QWidget()
        w.setObjectName("ridge_hardscape_merge")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        self.merge_box = QCheckBox(panel.LABELS["hardscape_merge"])
        self.merge_box.setToolTip(panel.TIPS["hardscape_merge"])
        self.merge_dist = QDoubleSpinBox()
        self.merge_dist.setRange(0.0, 20.0)
        self.merge_dist.setSingleStep(0.25)
        self.merge_dist.setDecimals(2)
        self.merge_dist.setSuffix(" ft")
        self.merge_dist.setToolTip(panel.TIPS["hardscape_merge_distance"])
        self.merge_dist.setKeyboardTracking(False)
        lay.addWidget(self.merge_box)
        lay.addWidget(QLabel(panel.LABELS["hardscape_merge_distance"]))
        lay.addWidget(self.merge_dist)
        lay.addStretch(1)
        self.merge_box.toggled.connect(lambda on: self._merge_changed(on=on))
        self.merge_dist.valueChanged.connect(lambda v: self._merge_changed(distance=v))
        return w

    def _hardscape_setting(self, which):
        """Faces or the panel tolerance changed (0.78.0): kept in the project, built at the next Refresh."""
        s = self.session
        if s is None or s.project is None or getattr(self, "_filling_hardscape", False):
            return
        try:
            if which == "faces":
                said = s.precision.set_hardscape_faces(self.faces_combo.currentData())
            else:
                said = s.precision.set_panel_tolerance(self.panel_tol_spin.value())
        except Exception as e:
            return self._report(e)
        if said:
            self.result("INFO", said)

    def _show_hardscape_settings(self):
        s = self.session
        if s is None or s.project is None or getattr(self, "faces_combo", None) is None:
            return
        self._filling_hardscape = True
        try:
            self.faces_combo.setCurrentIndex(max(0, self.faces_combo.findData(s.precision.hardscape_faces())))
            self.panel_tol_spin.setValue(s.precision.panel_tolerance_in())
        finally:
            self._filling_hardscape = False

    def _show_merge(self):
        self._show_hardscape_settings()
        s = self.session
        if getattr(self, "merge_box", None) is None or s is None or s.project is None:
            return
        on, d = s.hardscape.hardscape_merge()
        for w, set_ in ((self.merge_box, lambda: self.merge_box.setChecked(on)),
                        (self.merge_dist, lambda: self.merge_dist.setValue(d))):  # fmt: skip
            w.blockSignals(True)
            set_()
            w.blockSignals(False)

    def _merge_changed(self, on=None, distance=None):
        s = self.session
        if s is None or s.project is None:
            return
        s.hardscape.set_hardscape_merge(on, distance)
        s.load_hardscape()
        from .ridge_core import seams

        self.result("INFO", seams.said(s.project) + " (unsaved until you Save)")

    def _phases_list(self):
        self.lists = getattr(self, "lists", {})
        self.lists["phases"] = RidgeList(_Phases(self), checks=True, move=True, key="phases")
        return self.lists["phases"]

    def _states_list(self):
        self.lists = getattr(self, "lists", {})
        self.lists["states"] = RidgeList(_States(self), checks=True, move=True, key="states")
        return self.lists["states"]

    def _time_map(self):
        """A slow map drawing noted for Copy diagnostics, with how many layers it drew (Fen 261202:
        an eye "lags for like 5-10 seconds"; where the time goes shows in his next report).
        0.44 (issue #28, QGIS crashed at its start screen): the two listeners are the panel's own
        methods, not functions made here and dropped, and they are taken off at close-down."""
        canvas = self.iface.mapCanvas() if self.iface is not None else None
        if canvas is None:
            return
        self._map_started = 0.0
        self._timed_canvas = canvas
        canvas.renderStarting.connect(self._map_render_starting)
        canvas.mapCanvasRefreshed.connect(self._map_refreshed)

    def _map_render_starting(self):
        import time

        self._map_started = time.perf_counter()

    def _map_refreshed(self):
        import time

        started, self._map_started = getattr(self, "_map_started", 0.0), 0.0
        took = time.perf_counter() - started if started else 0.0
        canvas = getattr(self, "_timed_canvas", None)
        if took > 1.5 and canvas is not None:
            names = [lyr.name() for lyr in canvas.layers()]
            ridge_log.note(f"Slow: the map took {took:.1f} s to draw ({len(names)} layers: "
                           + ", ".join(names[:12]) + (" …" if len(names) > 12 else "") + ")")  # fmt: skip

    def _install_tab(self):
        """Tab on the map toggles editing of the current Ridge layer, as Tab toggles Edit Mode in
        Blender (Fen 0.8.8). Only on the map: Tab still moves between fields everywhere else."""
        canvas = self.iface.mapCanvas() if self.iface is not None else None
        if canvas is None:
            return
        from qgis.PyQt.QtGui import QKeySequence

        try:
            from qgis.PyQt.QtGui import QShortcut  # Qt 6
        except ImportError:  # Qt 5
            from qgis.PyQt.QtWidgets import QShortcut
        # 0.105.53 (Fen 261224: "if the 'Tab' in QGIS could toggle edit mode more reliably"): it was the map's own
        # shortcut, so it worked only while the map had the keyboard: after a click in Ridge's panel or the Layers
        # panel Tab moved between fields. Now the window's: wherever the keyboard is, Tab with the mouse over the
        # map toggles editing; anywhere else, and while a field is being typed in, Tab is passed on as it was.
        self.tab_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Tab), canvas.window())
        self.tab_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.tab_shortcut.activated.connect(self._tab_pressed)

    def _tab_is_for_editing(self) -> bool:
        """Whether Tab means "toggle editing" now: the mouse is over the map, and nothing is being typed."""
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import (
            QAbstractSpinBox,
            QApplication,
            QComboBox,
            QLineEdit,
            QPlainTextEdit,
            QTextEdit,
        )

        canvas = self.iface.mapCanvas() if self.iface is not None else None
        if canvas is None:
            return False
        under = QApplication.widgetAt(QCursor.pos())
        over_map = under is not None and (under is canvas or canvas.isAncestorOf(under))
        typing = isinstance(QApplication.focusWidget(), (QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit,
                                                         QTextEdit))  # fmt: skip
        return bool(over_map and not typing)

    def _tab_pressed(self):
        if self._tab_is_for_editing():
            return self.toggle_editing()
        # Not for the map: Tab as it would have been, the keyboard to the next field. The key itself is never sent
        # on: a Tab sent to a widget comes back to this shortcut (seen in a real window: it never ended).
        from qgis.PyQt.QtWidgets import QApplication

        w = QApplication.focusWidget()
        nxt = w.nextInFocusChain() if w is not None else None
        for _ in range(5000):  # (the chain is a ring: once round at most)
            if nxt is None or nxt is w:
                break
            inside = w.isAncestorOf(nxt) or nxt.focusProxy() is w  # (a part of the widget that has the keyboard)
            if (
                not inside
                and nxt.isEnabled()
                and nxt.isVisibleTo(nxt.window())
                and (nxt.focusPolicy() & Qt.FocusPolicy.TabFocus)
            ):
                nxt.setFocus(Qt.FocusReason.TabFocusReason)
                break
            nxt = nxt.nextInFocusChain()
        return None

    def _install_sections_menu(self):
        """Ridge's sections in a numbered menu by the mouse (Fen 261203: "Could we do one in QGIS too?"). No key of
        its own since 0.105.30 (it was Ctrl+Alt+R): the pop-up menu lists the sections under their tabs; this one is
        still in the Ridge menu's Help."""

    def sections_menu(self, at=None):
        """The numbered menu of sections at the mouse; typing a number or clicking opens that section."""
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        menu = QMenu(self)
        for n, sec in enumerate(
            [s for s in panel.sections_for("qgis") if not s.parent and s.key in self.sections], 1
        ):
            act = menu.addAction(f"&{n}  {sec.title}" if n < 10 else f"{n}  {sec.title}")
            act.triggered.connect(lambda _on=False, k=sec.key: self.show_alone(k))
        self._sections_menu = menu
        if at is not False:
            menu.popup(at or QCursor.pos())
        return menu

    def search(self, text=None):
        """The search's list (0.91.0): what panel.search finds, under the box; nothing typed, no list."""
        from .ridge_core import panel

        text = self.search_edit.text() if text is None else text
        self._found = panel.search(text, "qgis", most=12)
        self.search_list.clear()
        for f in self._found:
            self.search_list.addItem(f"{f.text}   —   {f.where}")
            self.search_list.item(self.search_list.count() - 1).setToolTip(f.tip or f.where)
        if text.strip() and not self._found:
            self.search_list.addItem("Nothing found")
        self.search_list.setVisible(bool(text.strip()))
        rows = max(min(self.search_list.count(), 8), 1)
        self.search_list.setFixedHeight(rows * (self.search_list.sizeHintForRow(0) or 18) + 6)
        return self._found

    def go_to_found(self, n):
        """Go to what the search found: its tab and caret open, scrolled to it, the setting marked a moment."""
        if not 0 <= n < len(self._found):
            return None
        from .ridge_core import panel

        f = self._found[n]
        sec = panel.section(f.section)
        top = sec
        while top.parent:
            top = panel.section(top.parent)
        self.show_alone(top.key)  # (0.105.40: alone in the panel, as Blender shows it)
        if top.key != sec.key and sec.key in self.sections:
            self.sections[sec.key].setCollapsed(False)
        box = self.sections.get(sec.key)
        target = box
        if box is not None and f.row:
            from qgis.PyQt.QtWidgets import QWidget

            for w in box.findChildren(QWidget):
                said = (w.toolTip() or "") + "|" + (getattr(w, "text", lambda: "")() if hasattr(w, "text") else "")
                if (f.tip and f.tip[:40] in said) or (f.text and f.text in said):
                    target = w
                    break
        if target is not None:
            w = target.parentWidget()
            while w is not None and not hasattr(w, "ensureWidgetVisible"):
                w = w.parentWidget()
            if w is not None:
                w.ensureWidgetVisible(target)
            self._mark(target)
        self.search_list.hide()
        return target

    def _mark(self, w):
        """A setting found by the search, marked for a moment."""
        from qgis.PyQt.QtCore import QTimer

        before = w.styleSheet()
        w.setStyleSheet(before + "; background-color: rgba(255, 200, 0, 90);")
        QTimer.singleShot(1500, lambda: w.setStyleSheet(before))

    def show_alone(self, key):
        """The panel on this section's tab with this section alone, open (0.105.40, Fen 261223, of Blender's way: "it
        shows only that panel in the NPanel, with the 'all sections' button ... would it be possible to use that same
        feature in QGIS?"): what the search, the pop-up menu and a click for options go to. All sections, Esc, or a
        click on a tab shows the rest again. Returns whether there is such a section here."""
        if key not in self.sections:
            return False
        self._alone = key
        self.open_section(key)
        self._show_alone()
        return True

    def _escape(self):
        """Esc, wherever the keyboard is (0.105.45): click for options ended, and every section shown again."""
        if getattr(self, "hud_btn", None) is not None and self.hud_btn.isChecked():
            self.set_hud(False)
        self.show_all_sections()
        self._esc_update()

    def _esc_update(self):
        """Esc is Ridge's only while it has something to end: a section shown alone, or click for options."""
        key = getattr(self, "all_key", None)
        if key is not None:
            hud = getattr(self, "hud_btn", None)
            key.setEnabled(getattr(self, "_alone", None) is not None or bool(hud is not None and hud.isChecked()))

    def show_all_sections(self):
        """Every section of the tab again."""
        if getattr(self, "_alone", None) is None:
            return
        self._alone = None
        self.show_tab()

    def _show_alone(self):
        """The sections of the tab shown as `_alone` says, and the All sections button with them."""
        from .ridge_core import panel

        alone = getattr(self, "_alone", None)
        if alone is not None and panel.tab_of(alone) != self.tab():
            alone = self._alone = None  # (another tab was picked: all of its sections)
        tab = self.tab()
        for k, box in getattr(self, "sections", {}).items():
            if not panel.section(k).parent:
                box.setVisible(panel.tab_of(k) == tab and alone in (None, k))
        if getattr(self, "all_btn", None) is not None:
            self.all_btn.setVisible(alone is not None)
        self._esc_update()

    def show_alone_for(self, target) -> bool:
        """What a click for options picked: picked in its list, its section alone in the panel (0.105.40, Fen
        261223: "in QGIS the click for options mode does a pop up, would prefer it do what blender does, isolated
        it in the side panel"). False: it has no section or list here (a station, a vertex), and the small box by
        the cursor is shown as before."""
        from qgis.PyQt import sip

        from .ridge_core import hud

        key = hud.SECTION_OF.get(target.key)
        lst = self.lists.get(target.key)
        if target.key == "stations" or key is None or lst is None or sip.isdeleted(lst):
            return False
        if not self.show_alone(key):
            return False
        try:
            lst.refresh()
            lst.select_id(target.ident)
        except Exception as e:  # never silently: the section is shown, the row said
            self._report(e)
        return True

    def open_section(self, key):
        """Show the panel with this section open (the others closed), scrolled to it."""
        if self.iface is not None:  # (docked in QGIS's window: never shown as a window of its own)
            self.show()
            self.raise_()
        box = self.sections.get(key)
        if box is None:
            return
        from .ridge_core import panel

        self.show_tab(panel.tab_of(key))  # (0.40: its tab first)
        box.setCollapsed(False)
        self._accordion(key, False)
        w = box.parentWidget()
        while w is not None and not hasattr(w, "ensureWidgetVisible"):
            w = w.parentWidget()
        if w is not None:
            w.ensureWidgetVisible(box)

    def toggle_editing(self, layer=None):
        """Editing on (with the vertex tool) or off (the edits kept, as Blender keeps them) for the
        current layer, if it is one of Ridge's editable layers. Returns whether it is editing now."""
        lyr = layer or (self.iface.activeLayer() if self.iface is not None else None)
        ridge = lyr is not None and lyr.customProperty("ridge/role") and hasattr(lyr, "startEditing")
        if layer is None and (not ridge or lyr.readOnly()):
            # 0.105.53: the current layer is not one to edit (one Ridge works out, or none of Ridge's): the item
            # picked in a Ridge list is edited, through its Edit button's own rule (a paving's Alignment)
            from . import panel_qt

            lst = panel_qt.LAST_EDITABLE[0]
            if lst is not None and lst.current_id():
                try:
                    got = lst.edit_current()
                except RuntimeError:  # (a list of a panel that is gone)
                    panel_qt.LAST_EDITABLE[0], got = None, None
                if got is not None:
                    self.result("INFO", f"Editing {got.name()}: change it, then Refresh")
                    return True
        if not ridge:
            if layer is None:
                self.result(
                    "INFO", "Tab edits a Ridge layer: pick one in the Layers panel, or an item in a Ridge list"
                )
            return False
        if lyr.readOnly():
            self.result(
                "INFO",
                f"{lyr.name()} is worked out by Ridge and can't be edited: edit what it is made from (an Area, an "
                "Alignment), or pick the item in its Ridge list and press Tab",
            )
            return False
        if lyr.isEditable():
            if not lyr.commitChanges():
                self.result("WARNING", f"{lyr.name()}: " + "; ".join(lyr.commitErrors()))
                return True
            self.result("INFO", f"Stopped editing {lyr.name()} (your changes are kept: Refresh to apply them)")
            return False
        lyr.startEditing()  # (0.105.53: the vertex tool is no longer switched on)
        from . import layers as _layers

        _layers.show_for_editing(lyr)  # (0.105.57: one that is out of sight unless edited)
        self.result("INFO", f"Editing {lyr.name()}: Tab on the map again to stop")
        return True

    def close_down(self):
        try:  # 0.43: the Ridge menu taken out of QGIS's menu bar
            from . import ridge_menu

            ridge_menu.remove(self)
        except Exception as e:  # never silently
            ridge_log.caught(e, "removing the Ridge menu")
        self._close_down()

    def _close_down(self):
        """The panel is going away (plugin unloaded or updated): stop listening to the QGIS
        project, so nothing queued (an automatic reconnect) runs on a panel that is gone."""
        self._closed = True
        qp = QgsProject.instance()
        for sig, slot in (
            (qp.aboutToBeCleared, self._project_about_to_clear),
            (qp.cleared, self._project_cleared),
            (qp.readProject, self._project_read),
            (qp.layerTreeRoot().addedChildren, self._tree_added),
            (qp.projectSaved, self._qgis_project_saved),
        ):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        canvas = getattr(self, "_timed_canvas", None)  # (the map's timing listeners, issue #28)
        if canvas is not None:
            for sig, slot in (
                (canvas.renderStarting, self._map_render_starting),
                (canvas.mapCanvasRefreshed, self._map_refreshed),
            ):
                try:
                    sig.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
            self._timed_canvas = None
        if self.readout is not None:  # (the HUD's label leaves the map with the panel)
            self.readout.remove()
            self.readout = None
        # 0.90.0 (Fen 261217, after Update from zip: Esc on the map raised "wrapped C/C++ object of type QToolButton
        # has been deleted"): the click tool leaves the map with the panel, the tool from before put back
        tool = getattr(self, "hud_tool", None)
        if tool is not None:
            tool.dock = None
            try:
                canvas = self.iface.mapCanvas() if self.iface else None
                if canvas is not None and canvas.mapTool() is tool:
                    canvas.unsetMapTool(tool)
                    before = getattr(self, "_tool_before_hud", None)
                    if before is not None:
                        canvas.setMapTool(before)
                tool.box.hide()
            except RuntimeError:  # (the map or the tool before is gone: nothing to put back)
                pass
            self.hud_tool = None
        for name in ("team_timer", "pending_timer", "readout_timer"):  # (nothing ticks on a panel that's gone)
            timer = getattr(self, name, None)
            if timer is not None:
                timer.stop()

    # ------------------------------------------------------------------ UI

    def _build_setup(self):
        """The panel before Ridge's libraries are installed: what is missing, an Install button
        and the log. Nothing here imports Ridge Core, which needs IfcOpenShell."""
        self._setup_only = True
        box = self.deps_box = QGroupBox("Setup")
        dl = QVBoxLayout(box)
        self.deps_label = OneLine()
        self.deps_label.setText("Ridge needs: " + ", ".join(deps.missing()) + ". Install once per QGIS profile.")
        dl.addWidget(self.deps_label)
        dl.addWidget(
            self._button(
                "Install Ridge dependencies",
                self.install_deps,
                "Installs IfcOpenShell into a Ridge folder in your QGIS profile",
            )
        )
        self.logview = QPlainTextEdit()
        self.logview.setReadOnly(True)
        self.logview.setMinimumHeight(70)
        self.logview.setPlaceholderText("Messages and results appear here")
        dl.addWidget(self.logview)
        self.lay.addWidget(box)
        self.lay.addStretch(1)

    def _project_rows(self):
        """The file's name, and under it the project's center as one line that can be selected and copied."""
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QLabel, QVBoxLayout, QWidget

        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.project_label)
        self.latlon_label = QLabel("")
        self.latlon_label.setObjectName("ridge_latlon")
        self.latlon_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.latlon_label)
        return w

    def _button(self, text, slot, tip=""):
        b = QPushButton(text)
        b.clicked.connect(lambda *_a, _t=text: ridge_log.did(_t))  # (0.105.39: the trail of what was done)
        b.clicked.connect(_no_click_value(slot))
        b.setToolTip(tip)
        return b

    def _build(self):
        from qgis.PyQt.QtWidgets import QComboBox as _Combo

        from .panel_qt import theme_icon
        from .ridge_core import panel

        lay = self.lay
        self.deps_box = QGroupBox("Setup")
        dl = QVBoxLayout(self.deps_box)
        self.deps_label = OneLine()
        dl.addWidget(self.deps_label)
        dl.addWidget(
            self._button(
                "Install Ridge dependencies",
                self.install_deps,
                "Installs IfcOpenShell into a Ridge folder in your QGIS profile",
            )
        )
        lay.addWidget(self.deps_box)

        # ---- General: the rows of panel.section("general"), in order; a caret like every other
        # section, and part of the accordion (Fen 261123)
        from qgis.gui import QgsCollapsibleGroupBox

        general = self.project_box = QgsCollapsibleGroupBox(qt_title(panel.section("general").title))
        gl = QVBoxLayout(general)
        gl.setSpacing(3)
        gl.setContentsMargins(6, 4, 6, 4)

        def tool(key, slot, icon):
            b = QToolButton()
            ic = theme_icon(icon)
            if ic is not None:
                b.setIcon(ic)
            else:
                b.setText(panel.LABELS[key])
            b.setToolTip(panel.TIPS.get(key, panel.LABELS[key]))
            b.setAutoRaise(True)
            b.clicked.connect(_no_click_value(slot))
            return b

        # the icon bar (RDG request 0.8.5): New, Open, Save, Save as, Close at the left; Refresh at the right
        self.new_btn = tool("new", self.new_project, "/mActionFileNew.svg")
        self.open_btn = tool("open", self.open_project, "/mActionFileOpen.svg")
        self.reload_btn = tool("reload", self.reload, "/mActionReload.svg")
        self.save_btn = tool("save", self.save, "/mActionFileSave.svg")
        self.save_as_btn = tool("save_as", self.save_as, "/mActionFileSaveAs.svg")
        self.flatten_btn = tool("flatten", self.flatten, "/mActionSharingExport.svg")  # Export (RDG 0.8.7)
        self.close_btn = tool("close", self.close_project, "/mIconClose.svg")
        self.refresh_btn = tool("refresh", self.refresh_project, "/mActionRefresh.svg")
        # (0.105.30: its key is the registered action's, plugin.py: one place, changed in QGIS's own settings)
        # 0.53 (Fen 261212): Ridge's last change to the file stepped back, and done again (ridge_core.history)
        self.undo_btn = tool("undo", lambda: self.undo_last(True), "/mActionUndo.svg")
        self.undo_btn.setShortcut(panel.UNDO_KEY)
        self.redo_btn = tool("redo", lambda: self.undo_last(False), "/mActionRedo.svg")
        self.redo_btn.setShortcut(panel.REDO_KEY)
        # the HUD (0.16, Fen 261124): click for an item's basic settings by the cursor
        self.hud_btn = tool("hud", lambda: self.set_hud(self.hud_btn.isChecked()), "/mActionIdentify.svg")
        self.hud_btn.setCheckable(True)
        # (0.105.30: its key is a registered action's, ridge_menu.install: changed in QGIS's own settings)
        self.hud_tool, self._tool_before_hud = None, None
        by_key = {
            "new": self.new_btn,
            "open": self.open_btn,
            "reload": self.reload_btn,
            "save": self.save_btn,
            "save_as": self.save_as_btn,
            "flatten": self.flatten_btn,
            "close": self.close_btn,
            "hud": self.hud_btn,
            "refresh": self.refresh_btn,
            "undo": self.undo_btn,
            "redo": self.redo_btn,
        }
        from .badges import SectionBadge, TitleLine, top_bar

        # a bar of its own above General (Fen 261130: the title line cut them off): the icons at the
        # left, the saved status after them, Refresh at the right
        self.bar_status = QLabel("")
        self.bar_status.setObjectName("ridge_bar_status")
        self.bar_status.setStyleSheet("QLabel { color: palette(mid); }")
        self.toolbar_widget = top_bar([by_key[k] for k in panel.BAR_LEFT], self.bar_status,
                                      [by_key[k] for k in panel.BAR_RIGHT])  # fmt: skip
        # 0.40 (Fen 261209): the Ridge caret at the very top, above the tabs: the bar; Phase and State side by
        # side; the Timeline's Year and Section Views' switch. Never part of the accordion (it stays open).
        top = self.top_box = QgsCollapsibleGroupBox(panel.top_title())
        top.setObjectName("ridge_top")
        self.top_lay = QVBoxLayout(top)
        self.top_lay.setSpacing(3)
        self.top_lay.setContentsMargins(4, 8, 4, 4)
        self.top_lay.addWidget(self.toolbar_widget)
        # 0.105.24 (Fen 261222: updates "right in Ridge"): a newer version in RDG's repository, said, with Update
        self.update_row = QWidget()
        ur = QHBoxLayout(self.update_row)
        ur.setContentsMargins(0, 0, 0, 0)
        self.update_label = QLabel("")
        self.update_label.setObjectName("ridge_update_said")
        ur.addWidget(self.update_label, 1)
        ur.addWidget(
            self._button(panel.LABELS["update_plugin"], self.update_from_repository, panel.TIPS["update_plugin"])
        )
        self.update_row.setVisible(False)
        self.top_lay.addWidget(self.update_row)
        lay.addWidget(top)
        from .panel_qt import attention_tab_bar

        self.tabs = attention_tab_bar()  # (0.91.0: the tab that needs attention drawn bold)
        self.tabs.setObjectName("ridge_tabs")
        self.tabs.setExpanding(True)
        self.tabs.setDrawBase(False)
        for key, label in panel.TABS:
            n = self.tabs.addTab(label)
            self.tabs.setTabData(n, key)
            self.tabs.setTabToolTip(n, panel.TAB_TIPS[key])
        self.tabs.currentChanged.connect(lambda _n: self.show_tab())
        lay.addWidget(self.tabs)
        # Back: from the Lib tab to where a pencil was clicked (0.40)
        self._lib_back = None
        self.back_btn = self._button(panel.LABELS["lib_back"], self.lib_back, panel.TIPS["lib_back"])
        self.back_btn.setObjectName("ridge_lib_back")
        self.back_btn.setVisible(False)
        lay.addWidget(self.back_btn)
        # All sections: back from one section shown alone (0.105.40); a click on any tab does the same, and Esc
        self._alone = None
        self.all_btn = self._button(panel.LABELS["all_sections"], self.show_all_sections, panel.TIPS["all_sections"])
        self.all_btn.setObjectName("ridge_all_sections")
        self.all_btn.setVisible(False)
        lay.addWidget(self.all_btn)
        self.tabs.tabBarClicked.connect(lambda _n: self.show_all_sections())
        try:
            from qgis.PyQt.QtGui import QShortcut as _Key  # Qt 6
        except ImportError:
            from qgis.PyQt.QtWidgets import QShortcut as _Key
        from qgis.PyQt.QtGui import QKeySequence as _Seq

        # 0.105.45 (Fen 261223: Esc "seems to only wok when the mouse is over the viewport, not when the mouse is over
        # the panel. It should work in both apps no matter where the mouse/cursor is, quickly and immediately"): one
        # Esc for all of QGIS's window, whatever has the keyboard (0.105.40's was the panel's alone, and heard only
        # while the panel had it). On only while a section is shown alone or click for options is on (`_esc_update`):
        # Esc is QGIS's own otherwise
        win = self.iface.mainWindow() if self.iface is not None and hasattr(self.iface, "mainWindow") else None
        self.all_key = _Key(_Seq(Qt.Key.Key_Escape), win if win is not None else self)
        self.all_key.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self.all_key.activated.connect(self._escape)
        self.all_key.setEnabled(False)
        from . import panel_qt as _pq

        _pq.LIB_HOOK[0] = self.go_lib
        self.badges = {"general": SectionBadge(general, self._badge_action)}
        self._title_lines = [TitleLine(general, [self.badges["general"]])]
        toolbar = None
        self.project_label = OneLine("No Ridge project open")
        # the one status line: click it for the details and any choices (RDG request 0.8.5)
        self.ifc_status = QPushButton()
        self.ifc_status.setFlat(True)
        self.ifc_status.setCheckable(True)
        self.ifc_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.ifc_status.setStyleSheet("QPushButton { text-align: left; padding: 1px 2px; border: none; }")
        self.ifc_status.setToolTip(panel.TIPS["status"])
        self.ifc_status.toggled.connect(lambda on: (self.status_details.setVisible(on), self._update_status()))
        self.status_details = QFrame()
        self.status_details.setFrameShape(QFrame.Shape.StyledPanel)
        sd = QVBoxLayout(self.status_details)
        sd.setContentsMargins(4, 2, 4, 2)
        self.status_text = QLabel("")
        self.status_text.setWordWrap(True)
        self.status_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sd.addWidget(self.status_text)
        self.status_actions = QHBoxLayout()
        sd.addLayout(self.status_actions)
        self.status_details.setVisible(False)
        self.result_label = self.status_text  # (0.8.4 name, kept for older code paths)
        self.reconnect_btn = self._button(
            "Reconnect", self.reconnect, "Reopen the Ridge project this QGIS project was using"
        )
        self.reconnect_btn.setVisible(False)

        def picker_row(label, combo, tools):
            # 0.43.1 (Fen 261210, QGIS 4.4: only the icons showed): the row is a widget of its own, its label, its
            # pulldown stretching, then its icons, so no layout of QGIS's can lose the label and the pulldown
            host = QWidget()
            host.setObjectName(f"ridge_row_{label.lower().replace(' ', '_')}")
            row = QHBoxLayout(host)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            lab = QLabel(f"<b>{label}</b>")
            lab.setMinimumWidth(40)
            row.addWidget(lab)
            if combo is not None:
                row.addWidget(combo, 1)
            for b in tools:
                row.addWidget(b)
            if combo is None:  # (0.40: its dropdown is in the Ridge caret above; its buttons here)
                row.addStretch(1)
            else:
                from qgis.PyQt.QtWidgets import QSizePolicy

                combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                combo.setMinimumWidth(80)
            return host

        self.phase_combo = _Combo()
        self.phase_combo.setToolTip(panel.TIPS["phase"])
        self.phase_combo.activated.connect(self._phase_chosen)
        self.state_combo = _Combo()
        self.state_combo.setToolTip(panel.TIPS["state"])
        self.state_combo.activated.connect(self._state_chosen)
        # 0.42 (Fen 261209: "Please leave the phase and state pulldowns under general next to the icons as before,
        # it looks weird without it"): in General too, the same choices as the Ridge caret's, the two kept alike
        self.phase_combo_general = _Combo()
        self.phase_combo_general.setObjectName("ridge_phase_general")
        self.phase_combo_general.setToolTip(panel.TIPS["phase"])
        self.phase_combo_general.activated.connect(self._phase_chosen)
        self.state_combo_general = _Combo()
        self.state_combo_general.setObjectName("ridge_state_general")
        self.state_combo_general.setToolTip(panel.TIPS["state"])
        self.state_combo_general.activated.connect(self._state_chosen)
        self.new_phase_btn = tool("new_phase", self.new_phase, "/symbologyAdd.svg")
        self.edit_phase_btn = tool("edit_phase", self.edit_phase, "/mActionToggleEditing.svg")
        self.delete_phase_btn = tool("delete_phase", self.delete_phase, "/mActionDeleteSelected.svg")  # (Fen 261201)
        self.delete_state_btn = tool("delete_state", self.delete_state, "/mActionDeleteSelected.svg")
        self.new_state_btn = tool("new_state", self.new_state, "/symbologyAdd.svg")
        self.promote_btn = tool("promote", self.promote, "/mActionMoveItemsToTop.svg")
        rows = {
            "toolbar": toolbar,
            "project": self._project_rows(),
            "status": self.ifc_status,
            # 0.45 (Fen 261210): Phases and Design states as lists under General; the pulldowns above the tabs stay
            "phases": self._phases_list(),
            "slot:phase_layouts": self._phase_layouts_widget(),
            "states": self._states_list(),
            "phase": picker_row(
                panel.LABELS["phase"],  # (Fen 261210: "Phase", then "Design state")
                self.phase_combo_general,
                (self.new_phase_btn, self.edit_phase_btn, self.delete_phase_btn),
            ),
            "state": picker_row(
                "Iteration",
                self.state_combo_general,
                (self.new_state_btn, self.promote_btn, self.delete_state_btn),
            ),
        }
        pair = QHBoxLayout()  # (0.40) Phase at the left, State at the right, in the Ridge caret
        pair.setSpacing(4)
        # 0.105.39 (Fen 261223: "on the right of design states / iterations, can you add little plus mark to add a
        # new iteration right from there? Same for phases")
        from qgis.PyQt.QtWidgets import QToolButton as _Plus  # (its own name: QToolButton is taken again below)

        def plus(key, slot):
            b = _Plus()
            b.setText("+")
            b.setObjectName(f"ridge_{key}")
            b.setToolTip(panel.TIPS[key])
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False: slot())
            return b

        self.top_new_phase, self.top_new_state = (
            plus("top_new_phase", self.new_phase),
            plus("top_new_state", self.new_state),
        )
        pair.addWidget(self.phase_combo, 1)
        pair.addWidget(self.top_new_phase)
        pair.addWidget(self.state_combo, 1)
        pair.addWidget(self.top_new_state)
        self.top_lay.addLayout(pair)
        from qgis.PyQt.QtWidgets import QDoubleSpinBox as _Spin

        last = QHBoxLayout()
        last.addWidget(QLabel(f"{panel.LABELS['top_year']}:"))
        self.top_year = _Spin()
        self.top_year.setObjectName("ridge_top_year")
        self.top_year.setDecimals(1)
        self.top_year.setRange(0.0, 500.0)
        self.top_year.setKeyboardTracking(False)
        self.top_year.setToolTip("The plants this many years after the phase the Timeline counts from")
        self.top_year.valueChanged.connect(lambda v: self._timeline_typed(years=v))
        last.addWidget(self.top_year, 1)
        # 0.96.0 (Fen 261219: "move section and work area to the next line, and add plan. And where they were, on
        # the other half of the years row, add a seasons row"): the season's day beside the Year
        # 0.97.0 (Fen 261219: "could season be a slider like the years slide? Each taking half the alloted space?"):
        # the season's slider, its day beside it
        from qgis.PyQt.QtCore import Qt as _Qt
        from qgis.PyQt.QtWidgets import QSlider

        self.top_season_text = QLabel(f"{panel.LABELS['top_season']}:")
        last.addWidget(self.top_season_text)
        self.top_season = QSlider(_Qt.Orientation.Horizontal)
        self.top_season.setObjectName("ridge_top_season")
        self.top_season.setRange(1, 365)
        self.top_season.setToolTip(panel.TIPS["season"])
        self.top_season.valueChanged.connect(self._top_season_moved)
        last.addWidget(self.top_season, 1)
        self.top_lay.addLayout(last)
        last = QHBoxLayout()  # Section, Work Area and Plan on their own row
        self.top_section = QCheckBox(panel.LABELS["top_section"])
        self.top_section.setObjectName("ridge_top_section")
        self.top_section.setToolTip(panel.TIPS["sections_on"])
        self.top_section.toggled.connect(self._top_section_toggled)
        last.addWidget(self.top_section)
        # 0.56.3 (Fen 261213: "add one to toggle work area just to the right of the section one"): the Work Area's
        # own switch (its caret's checkbox follows, and this follows it)
        self.top_work_area = QCheckBox(panel.LABELS["top_work_area"])
        self.top_work_area.setObjectName("ridge_top_work_area")
        self.top_work_area.setToolTip(panel.TIPS["work_area_on"])
        self.top_work_area.toggled.connect(self._top_work_area_toggled)
        last.addWidget(self.top_work_area)
        self.top_plan = QCheckBox(panel.LABELS["top_plan"])
        self.top_plan.setObjectName("ridge_top_plan")
        self.top_plan.setToolTip(panel.TIPS["plans_on"])
        self.top_plan.toggled.connect(self._top_plan_toggled)
        last.addWidget(self.top_plan)
        last.addStretch(1)
        self.top_lay.addLayout(last)
        # 0.91.0 (Fen 261217: "a search bar in the top most panel below the year/section/work area that could search
        # for features and bring up a list below if found, and then clicking the items brings you to it")
        from qgis.PyQt.QtWidgets import QLineEdit, QListWidget

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("ridge_search")
        self.search_edit.setPlaceholderText("Search Ridge…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setToolTip(panel.TIPS["search"])
        self.search_edit.textChanged.connect(self.search)
        self.search_edit.returnPressed.connect(lambda: self.go_to_found(0))
        self.top_lay.addWidget(self.search_edit)
        self.search_list = QListWidget()
        self.search_list.setObjectName("ridge_search_results")
        self.search_list.setToolTip(panel.TIPS["search"])
        self.search_list.itemClicked.connect(lambda it: self.go_to_found(self.search_list.row(it)))
        self.search_list.hide()
        self.top_lay.addWidget(self.search_list)
        self._found = []
        gl.setContentsMargins(6, 8, 6, 4)
        for key in panel.section("general").rows:
            if key in ("toolbar", "status", "cad_export", "slot:phase_layouts"):
                continue
            w = rows[key]
            if key in panel.GENERAL_CARETS:
                # 0.56 (Fen 261212: "can phases and design states under General have carrot menus so they can be
                # minimized?"): each list under a caret of its own, open at first; QGIS remembers how it was left
                from qgis.gui import QgsCollapsibleGroupBox

                caret = QgsCollapsibleGroupBox(panel.GENERAL_CARETS[key])
                caret.setObjectName(f"ridge_general_{key}")
                # 0.105.31 (Fen 261223): closed at first (they were open); QGIS remembers how each is left, by its
                # settings group, so a new group: one left open under the old would stay open
                caret.setCollapsed(True)
                caret.setSettingGroup("ridge/0.105.31")
                cl = QVBoxLayout(caret)
                cl.setContentsMargins(2, 2, 2, 2)
                cl.addWidget(w)
                if key == "phases":
                    cl.addWidget(rows["slot:phase_layouts"])
                gl.addWidget(caret)
                continue
            (gl.addLayout if isinstance(w, (QHBoxLayout, QVBoxLayout)) else gl.addWidget)(w)
        # (0.45: General's old Phase and Design state pulldown rows, kept in the panel but not shown: their
        # buttons are what the lists' +, bin and options do)
        self.old_picker_rows = QWidget()
        self.old_picker_rows.setObjectName("ridge_old_picker_rows")
        keep = QVBoxLayout(self.old_picker_rows)
        for key in ("phase", "state"):
            w = rows[key]
            (keep.addLayout if isinstance(w, (QHBoxLayout, QVBoxLayout)) else keep.addWidget)(w)
        self.old_picker_rows.setVisible(False)
        gl.addWidget(self.old_picker_rows)
        gl.addWidget(self.reconnect_btn)
        # (the status line itself is General's info icon since 0.18; these stay in General, hidden, so
        # they are never loose windows of their own: 0.21, QGIS crashed on quitting after they showed)
        gl.addWidget(self.ifc_status)
        gl.addWidget(self.status_details)
        self.ifc_status.setVisible(False)
        # 0.41 (Fen 261209): the phase's finished linework as a DXF on the office's CAD layers, and Refresh.
        # 0.56 (Fen 261212): under Exports, in a caret of its own (made here, put there with the "cad_export" row)
        from qgis.gui import QgsCollapsibleGroupBox

        self.cad_export_box = QgsCollapsibleGroupBox(panel.EXPORT_CARETS["cad_export"])
        self.cad_export_box.setObjectName("ridge_export_cad")
        self.cad_export_box.setSaveCollapsedState(False)
        gl_general, gl = gl, QVBoxLayout(self.cad_export_box)
        cad_host = QWidget()  # (0.43.1: a widget of its own, as the picker rows)
        cad_host.setObjectName("ridge_row_cad_export")
        row = QHBoxLayout(cad_host)
        row.setContentsMargins(0, 0, 0, 0)
        self.cad_export_btn = self._button(panel.LABELS["cad_export"], self.cad_export, panel.TIPS["cad_export"])
        self.cad_export_btn.setObjectName("ridge_cad_export")
        self.cad_refresh_btn = self._button(panel.LABELS["cad_refresh"], lambda: self.cad_export(refresh=True),
                                            panel.TIPS["cad_refresh"])  # fmt: skip
        self.cad_refresh_btn.setObjectName("ridge_cad_refresh")
        row.addWidget(self.cad_export_btn)
        row.addWidget(self.cad_refresh_btn)
        gl.addWidget(cad_host)
        self.cad_export_label = OneLine()
        self.cad_export_label.setObjectName("ridge_cad_export_status")
        gl.addWidget(self.cad_export_label)
        # 0.43 (Fen 261209): the office's coordinate system: CAD in and out in it, exact. 0.44 (Fen 261210: "CAD
        # Coordinate system should have pulldown from the QGIS options"): QGIS's own coordinate system picker
        from qgis.gui import QgsProjectionSelectionWidget

        crs_host = QWidget()
        crs_host.setObjectName("ridge_row_office_crs")
        row = QHBoxLayout(crs_host)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(panel.LABELS["office_crs"]))
        self.office_crs_edit = QgsProjectionSelectionWidget()
        self.office_crs_edit.setObjectName("ridge_office_crs")
        self.office_crs_edit.setOptionVisible(QgsProjectionSelectionWidget.CrsOption.CrsNotSet, True)
        self.office_crs_edit.setNotSetText("The project's own")
        self.office_crs_edit.setToolTip(panel.TIPS["office_crs"])
        self.office_crs_edit.crsChanged.connect(lambda _crs: self._office_crs_typed())
        row.addWidget(self.office_crs_edit, 1)
        gl.addWidget(crs_host)
        self.office_crs_label = OneLine()
        self.office_crs_label.setObjectName("ridge_office_crs_said")
        gl.addWidget(self.office_crs_label)
        self.cad_export_box.setCollapsed(True)
        gl = gl_general
        self.state_box = QWidget()  # enabled together with the project (kept for older code paths)
        lay.addWidget(general)

        sbox = self.settings_box = QWidget()
        sl2 = QVBoxLayout(sbox)
        sl2.setContentsMargins(0, 0, 0, 0)
        self.ifcmerge_label = OneLine()
        sl2.addWidget(self.ifcmerge_label)
        row = QHBoxLayout()
        row.addWidget(
            self._button(
                "Set ifcmerge…",
                self.set_ifcmerge,
                "Point Ridge at the ifcmerge program, which merges two people's saves of the same IFC",
            )
        )
        sl2.addLayout(row)
        self.recovery_check = QCheckBox("Keep a recovery copy when you pause")
        self.recovery_check.setToolTip(
            "When you pause after a Refresh (20 seconds), Ridge writes a recovery copy of the unsaved IFC to its "
            "cache in the background (at most every 5 minutes), so work up to then can be recovered if QGIS "
            "closes without saving. It is no longer part of each Refresh."
        )
        self.recovery_check.setChecked(QSettings().value(SETTING_RECOVERY, True, type=bool))
        self.recovery_check.toggled.connect(self._set_recovery_copies)
        sl2.addWidget(self.recovery_check)
        row = QHBoxLayout()
        row.addWidget(
            self._button(
                "Emergency export…",
                self.emergency_export,
                "Write everything in the project as plain files that need no Ridge (GeoJSON, a terrain raster, "
                "OBJ meshes, a clean IFC per iteration), in a folder you choose. The IFC is not changed.",
            )
        )
        self.eject_check = QCheckBox("also at every Save")
        self.eject_check.setToolTip(
            "Keep the emergency export beside the IFC up to date at every Save. It takes roughly as long as "
            "ten saves on a large project, so it is off unless you switch it on."
        )
        self.eject_check.setChecked(QSettings().value(SETTING_EJECT_ON_SAVE, False, type=bool))
        self.eject_check.toggled.connect(self._set_eject_on_save)
        row.addWidget(self.eject_check)
        row.addStretch(1)
        sl2.addLayout(row)
        sl2.addWidget(
            self._button(
                "Update Ridge plugin from zip…", self.update_plugin, "Install a newer ridge_qgis zip over this one"
            )
        )
        self.clear_cache_btn = self._button(
            "Clear Ridge cache",
            self.clear_cache,
            "Delete Ridge's display and snapshot cache (close the project first)",
        )
        sl2.addWidget(self.clear_cache_btn)
        # (0.45, Fen 261210: "do we still need to set the PDAL location under General > Advanced? If not, please
        # delete that": Ridge finds PDAL by itself; where is in Copy diagnostics, and Point Clouds say when it isn't)
        self.pending = QLabel("")  # unsaved layer edits, shown in the status line
        self.earthworks_label = QLabel("")
        self.earthworks_label.setWordWrap(True)
        self.earthworks_label.setTextFormat(Qt.TextFormat.RichText)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress_label = QLabel("")
        self.progress_label.setVisible(False)
        # the log: in Advanced, under Copy diagnostics (RDG request 0.8.5); the status line says the latest
        self.logview = QPlainTextEdit()
        self.logview.setReadOnly(True)
        self.logview.setMinimumHeight(70)
        self.logview.setMaximumHeight(160)
        self.logview.setPlaceholderText("Messages and results appear here")
        self._arrange_sections(lay)
        self._sections_switch()  # (0.33: Section Views' main switch)
        self._work_area_switch()  # (0.43)
        self._plans_switch()  # (0.71.0)
        self._show_switches()  # (0.34: every section's own)
        self._keep_checks()  # (0.35: every checkbox kept with the QGIS project)
        lay.addWidget(self.progress_label)
        lay.addWidget(self.progress)
        lay.addStretch(1)

        # 0.60.0 (Fen 261213: "QGIS follows edits through the layers' own signals instead of polling every 1.5 s"):
        # each Ridge layer's edits ask for one check a moment later (coalesced); a slow tick stays for what no layer
        # says (a layer removed by hand, the status line's clock)
        self.pending_timer = QTimer(self)
        self.pending_timer.timeout.connect(self._update_pending)
        self.pending_timer.start(PENDING_FALLBACK_MS)
        self._pending_soon = QTimer(self)
        self._pending_soon.setSingleShot(True)
        self._pending_soon.setInterval(PENDING_SOON_MS)
        self._pending_soon.timeout.connect(self._update_pending)
        self._watched_layers = set()
        from .ridge_core import team as _team

        self.team_timer = QTimer(self)  # who else has it open, their saves (0.21, Fen 261202)
        self.team_timer.timeout.connect(self._team_tick)
        self.team_timer.start(int(_team.BEAT_S * 1000))
        from .panel_qt import narrow

        narrow(self.lay.parentWidget())

    # ------------------------------------------------------------------ helpers

    def log(self, msg, level=Qgis.MessageLevel.Info):
        """Thread-safe: may be called from background tasks."""
        QgsMessageLog.logMessage(str(msg), "Ridge", level)  # thread-safe in QGIS
        if QThread.currentThread() is self.thread():
            self._log_main(str(msg), int(level))
        else:
            self._log_signal.emit(str(msg), int(level))

    def _log_main(self, msg, level=0):
        self.logbuf.append(msg)
        if msg.startswith("⚠") or level == int(Qgis.MessageLevel.Critical):
            import html

            self.logview.appendHtml(f'<span style="color:#c0392b">{html.escape(msg)}</span>')
        else:
            self.logview.appendPlainText(msg)

    def _apply_ifcmerge_setting(self):
        path = QSettings().value(SETTING_IFCMERGE, "")
        if path:
            os.environ["RIDGE_IFCMERGE"] = path

    def _assemblies_box(self, use):
        """The Assemblies caret (0.26, Fen 261204) under Hardscape and under Planting Areas: a box to
        type a filter in, the list, the picked one's cross-section and layers."""
        from qgis.gui import QgsCollapsibleGroupBox
        from qgis.PyQt.QtWidgets import QLabel, QLineEdit, QVBoxLayout

        from .panel_qt import RidgeList
        from .ridge_core import panel

        box = QgsCollapsibleGroupBox(panel.LABELS["assemblies"])
        box.setObjectName(f"ridge_caret_assemblies_{use}")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 2)
        prov = _Assemblies(self, use)
        find = QLineEdit()
        find.setPlaceholderText("Filter by name or material")
        find.setToolTip(panel.TIPS["assemblies_filter"])
        find.setClearButtonEnabled(True)
        lay.addWidget(find)
        lst = self.lists[f"assemblies_{use}"] = RidgeList(prov, checks=False, move=False, key="assemblies")
        lay.addWidget(lst)
        prov.picture, prov.said = QLabel(), QLabel()
        prov.said.setWordWrap(True)
        for w in (prov.picture, prov.said):
            w.setVisible(False)
            lay.addWidget(w)

        def filtered(text):
            prov.search = text
            lst.refresh()

        find.textChanged.connect(filtered)
        box.setCollapsed(True)
        return box

    def _soils_box(self):
        """Terrain › Soils: bring in the survey, the soil units and test pits, the switches, and what
        the grading cuts by horizon."""
        from qgis.gui import QgsCollapsibleGroupBox
        from qgis.PyQt.QtWidgets import QCheckBox, QLabel, QVBoxLayout

        from .panel_qt import RidgeList
        from .ridge_core import panel

        box = QgsCollapsibleGroupBox(panel.LABELS["soils"])
        box.setObjectName("ridge_caret_soils")
        # 0.29 (Fen 261205): a checkbox by its caret: the whole of soils off, or back
        self.soils_box = box  # (0.42: the switch for all soils is on the Soils section's own caret)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 2)
        self.soil_show = {}  # 0.31 (Fen 261205): Show soil lines and labels, just under Soils' own checkbox
        for key in panel.SOIL_SHOW:
            cb = QCheckBox(panel.LABELS[key])
            cb.setToolTip(panel.TIPS[key])
            cb.setChecked(True)
            cb.toggled.connect(lambda on, k=key: self.set_soil_show(k, on))
            lay.addWidget(cb)
            self.soil_show[key] = cb
        lay.addWidget(self._button(panel.LABELS["soils_import"], self.import_soils, panel.TIPS["soils_import"]))
        self.lists["soils"] = RidgeList(_Soils(self), checks=False, move=False, key="soils")
        lay.addWidget(self.lists["soils"])
        from qgis.PyQt.QtWidgets import QDoubleSpinBox, QHBoxLayout

        row = QHBoxLayout()
        row.addWidget(QLabel(panel.LABELS["soil_blend"]))
        self.soil_blend = QDoubleSpinBox()
        self.soil_blend.setRange(0.0, 1000.0)
        self.soil_blend.setSingleStep(5.0)
        self.soil_blend.setDecimals(0)
        self.soil_blend.setKeyboardTracking(False)  # (when the number is finished, not at every digit)
        self.soil_blend.setToolTip(panel.TIPS["soil_blend"])
        self.soil_blend.valueChanged.connect(self.set_soil_blend)
        row.addWidget(self.soil_blend, 1)
        lay.addLayout(row)
        self.soil_switches = {}
        for key in panel.SOIL_SWITCHES:
            cb = QCheckBox(panel.LABELS[key])
            cb.setToolTip(panel.TIPS[key])
            cb.toggled.connect(lambda on, k=key: self.set_soil_switch(k, on))
            lay.addWidget(cb)
            self.soil_switches[key] = cb
        # 0.31: the Key (every colour the soils use, each a colour button) and Info (all of Soils' text) last
        key_box = QgsCollapsibleGroupBox(panel.LABELS["soils_key"])
        key_box.setObjectName("ridge_caret_soils_key")
        key_box.setToolTip(panel.TIPS["soils_key"])
        from qgis.PyQt.QtWidgets import QFormLayout, QWidget

        self.soil_key_body = QWidget()
        self.soil_key_form = QFormLayout(self.soil_key_body)
        self.soil_key_form.setContentsMargins(2, 2, 2, 2)
        QVBoxLayout(key_box).addWidget(self.soil_key_body)
        key_box.setCollapsed(True)
        lay.addWidget(key_box)
        self.soil_key_shown = None
        info_box = QgsCollapsibleGroupBox(panel.LABELS["soils_info"])
        info_box.setObjectName("ridge_caret_soils_info")
        info_box.setToolTip(panel.TIPS["soils_info"])
        self.soil_said = QLabel("")
        self.soil_said.setWordWrap(True)
        QVBoxLayout(info_box).addWidget(self.soil_said)
        info_box.setCollapsed(True)
        # 0.33 (Fen 261206): Soil carbon (SOCMA), a caret of its own above Info
        from qgis.PyQt.QtWidgets import QComboBox as _Combo

        sc = QgsCollapsibleGroupBox(panel.LABELS["soil_carbon"])
        sc.setObjectName("ridge_caret_soil_carbon")
        sl = QVBoxLayout(sc)
        self.soil_carbon_on = QCheckBox(panel.LABELS["soil_carbon_on"])
        self.soil_carbon_on.setObjectName("ridge_soil_carbon_on")
        self.soil_carbon_on.setToolTip(panel.TIPS["soil_carbon_on"])
        self.soil_carbon_on.toggled.connect(lambda on: self.set_soil_carbon(on=on))
        sl.addWidget(self.soil_carbon_on)
        fr = QHBoxLayout()
        cap = QLabel(panel.LABELS["soil_carbon_fallback"])
        cap.setToolTip(panel.TIPS["soil_carbon_fallback"])
        fr.addWidget(cap)
        self.soil_carbon_fallback = _Combo()
        self.soil_carbon_fallback.setObjectName("ridge_soil_carbon_fallback")
        self.soil_carbon_fallback.setToolTip(panel.TIPS["soil_carbon_fallback"])
        self.soil_carbon_fallback.activated.connect(
            lambda _i: self.set_soil_carbon(fallback=self.soil_carbon_fallback.currentData() or "")
        )
        fr.addWidget(self.soil_carbon_fallback, 1)
        sl.addLayout(fr)
        br = QHBoxLayout()
        br.addWidget(self._button(panel.LABELS["soil_carbon_table"], self.import_soil_carbon_table,
                                  panel.TIPS["soil_carbon_table"]))  # fmt: skip
        br.addWidget(self._button(panel.LABELS["soil_carbon_read"], self.read_soil_carbon_map,
                                  panel.TIPS["soil_carbon_read"]))  # fmt: skip
        sl.addLayout(br)
        self.soil_carbon_said = QLabel("")
        self.soil_carbon_said.setObjectName("ridge_soil_carbon_said")
        self.soil_carbon_said.setWordWrap(True)
        self.soil_carbon_said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sl.addWidget(self.soil_carbon_said)
        sc.setCollapsed(True)
        sc.setToolTip("RDG's soil carbon study (SOCMA)")
        self.soil_carbon_box = sc  # (0.42: a caret of its own in the Soils section, beside Soils (SSURGO))
        lay.addWidget(info_box)
        box.setCollapsed(True)
        return box

    def show_soil_carbon(self):
        """Soils › Soil carbon, drawn from the shared view (both apps the same)."""
        s = self.session
        if getattr(self, "soil_carbon_on", None) is None:
            return
        open_ = s is not None and s.project is not None
        none = {"on": False, "fallback": "", "choices": (), "table": "", "lines": []}
        v = s.soilcarbon.soil_carbon_view() if open_ else none
        self.soil_carbon_on.blockSignals(True)
        self.soil_carbon_on.setChecked(bool(v["on"]))
        self.soil_carbon_on.blockSignals(False)
        self.soil_carbon_fallback.blockSignals(True)
        self.soil_carbon_fallback.clear()
        for key, label in v["choices"]:
            self.soil_carbon_fallback.addItem(label, key)
        self.soil_carbon_fallback.setCurrentIndex(max(0, self.soil_carbon_fallback.findData(v["fallback"])))
        self.soil_carbon_fallback.blockSignals(False)
        for w in (self.soil_carbon_on, self.soil_carbon_fallback):
            w.setEnabled(open_)
        self.soil_carbon_said.setText("\n".join([v["table"], *v["lines"]]) if open_ else "")

    def set_soil_carbon(self, on=None, fallback=None):
        s = self.session
        if s is None or s.project is None:
            return None
        try:
            s.soilcarbon.set_soil_carbon(on=on, fallback=fallback)
            if on:
                self._soil_carbon_map_if_needed()
        except Exception as e:
            return self._report(e)
        self.show_soil_carbon()
        return None

    def import_soil_carbon_table(self, path=None):
        """The study's GeoPackage into the office library (SoilCarbon.csv)."""
        from .ridge_core import panel

        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, panel.LABELS["soil_carbon_table"], "", "GeoPackage (*.gpkg)")
        if not path:
            return None
        try:
            said = s.soilcarbon.import_soil_carbon_table(path)
        except Exception as e:
            return self._report(e)
        self.result("INFO", said)
        self.show_soil_carbon()
        return said

    def read_soil_carbon_map(self, source=None):
        """Each soil unit's existing land cover from the study's map (streamed; GDAL)."""
        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        from .ridge_core import soilcarbon
        from .ridge_core.intake import socma

        try:
            said = socma.read_map(s.project, source=source or soilcarbon.COG_100)
        except Exception as e:
            return self._report(e)
        s.ifc_dirty = True
        self.result("WARNING" if len(said) > 1 or "couldn't" in said[0] else "INFO", "; ".join(said))
        self.show_soil_carbon()
        return said

    def _soil_carbon_map_if_needed(self):
        """At Refresh, or when switched on: the map read for soil units that have no existing cover yet."""
        from .ridge_core import soilcarbon, soils

        s = self.session
        if s is None or s.project is None or not soilcarbon.settings(s.project)["on"]:
            return None
        if not soilcarbon.table(s.project):
            return None
        if all(soilcarbon.existing_cover(u) for u in soils.units(s.project)):
            return None
        return self.read_soil_carbon_map()

    def set_objects_labels(self, on):
        """Entourage's Show labels (0.58.0): the objects' layers labeled with their names, or not."""
        s = self.session
        if s is None:
            return
        s.objects_labels = bool(on)
        try:
            s.objects_labels_shown()
        except Exception as e:  # (never silently)
            self._report(e)

    def set_soil_show(self, key, on):
        """Show soil lines or labels (0.31): the soil layers shown or not, labeled or not."""
        s = self.session
        if s is None or s.project is None or bool(getattr(s.soils, key)) == bool(on):
            return
        setattr(s.soils, key, bool(on))
        try:
            s.load_soils()
        except Exception as e:
            self._report(e)

    def set_soil_colour(self, name, colour):
        """A color of the Soils key changed (0.31): kept in the project, the soils drawn in it."""
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.soils.set_soil_colour(name, colour)
            s.load_soils()
        except Exception as e:
            return self._report(e)
        self.show_soils()

    def _show_soil_key(self):
        """The Key's rows, as the project's soils have them (made again only when they change)."""
        from qgis.gui import QgsColorButton
        from qgis.PyQt.QtGui import QColor
        from qgis.PyQt.QtWidgets import QLabel

        from .ridge_core import panel

        s = self.session
        rows = panel.soil_key_fields(s.project) if s is not None and s.project is not None else []
        shown = [(f.label, v) for f, v in rows]
        if shown == self.soil_key_shown:
            return
        self.soil_key_shown = shown
        while self.soil_key_form.rowCount():
            self.soil_key_form.removeRow(0)
        if not rows:
            self.soil_key_form.addRow(QLabel("No soils yet"))
        detailed = False
        for f, value in rows:
            if f.key.startswith("keyd:") and not detailed:  # 0.33: each horizon's own colour, under Detailed
                detailed = True
                head = QLabel(f"<b>{panel.LABELS['soils_key_detailed']}</b>")
                head.setObjectName("ridge_soil_key_detailed")
                self.soil_key_form.addRow(head)
            btn = QgsColorButton()
            btn.setColor(QColor(value))
            btn.setShowNoColor(False)
            btn.setToolTip(f.tip)
            btn.colorChanged.connect(lambda c, n=f.label: self.set_soil_colour(n, c.name()))
            self.soil_key_form.addRow(QLabel(f.label), btn)

    def import_soils(self, path=None):
        """Bring in the soil survey over the site from a SSURGO geodatabase (a folder ending .gdb)."""
        from .ridge_core import panel

        s = self.session
        if s is None or s.project is None:
            return None
        if not isinstance(path, str):  # (the button's click passes False, not a path: Fen 261204)
            path = QFileDialog.getExistingDirectory(self, panel.LABELS["soils_import"])
            if not path:
                return None
        try:
            msg = s.soils.bring_in_soils(path)
            s.load_soils()
        except Exception as e:
            return self._report(e)
        self.result("INFO", msg)
        self.refresh_ui()
        return msg

    # ---------- the HUD's readout (0.28, Fen 261205) ----------

    readout = None  # the label on the map
    readout_timer = None

    def set_readout(self, on):
        """HUD ticked or unticked: the volumes and carbon written in the bottom left of the map."""
        from qgis.PyQt.QtCore import QTimer

        s = self.session
        if s is not None:
            s.readout.readout_on = bool(on)
        canvas = self.iface.mapCanvas() if self.iface is not None else None
        if on and canvas is not None and self.readout is None:
            from .readout_qt import Readout

            self.readout = Readout(canvas)
            try:
                canvas.selectionChanged.connect(self.show_readout)
            except (AttributeError, TypeError) as e:
                ridge_log.caught(e, "the HUD following the map's selection")
        if on and self.readout_timer is None:  # (looked at again each second: worked out only when changed)
            self.readout_timer = QTimer(self)
            self.readout_timer.timeout.connect(self.show_readout)
        if self.readout_timer is not None:
            self.readout_timer.start(1000) if on else self.readout_timer.stop()
        self.show_readout()

    def set_readout_option(self, key, value):
        s = self.session
        if s is None:
            return
        setattr(s.readout, key, value)  # (0.105.1: the readout's settings are its service's)
        self.show_readout()

    def selected_guid(self) -> str:
        """The element of the one feature selected in the active layer ("" none)."""
        from .layers import GUID

        lyr = self.iface.activeLayer() if self.iface is not None else None
        try:
            if lyr is None or lyr.fields().indexOf(GUID) < 0 or lyr.selectedFeatureCount() != 1:
                return ""
            return str(lyr.selectedFeatures()[0][GUID] or "")
        except (AttributeError, RuntimeError):  # (a raster, or a layer that just went)
            return ""

    def show_readout(self, *_):
        """What the HUD says now (its lines; none when it is off)."""
        s = self.session
        lines = []
        if s is not None and s.project is not None and s.readout.readout_on:
            try:
                lines = s.readout.readout_lines(self.selected_guid())
            except Exception as e:  # (never fail silently; never stop the timer over it)
                ridge_log.caught(e, "the HUD's readout")
                lines = [["The HUD could not work this out: see Advanced, Copy diagnostics"]]
        if self.readout is not None:
            from .readout_qt import style

            look = (
                style(s.readout.readout_text_size, s.readout.readout_background, s.readout.readout_opacity)
                if s is not None
                else None
            )
            self.readout.show(lines, look)
        note = getattr(self, "readout_notes", None)
        if note is not None:
            said = (
                "\n".join(getattr(getattr(s, "readout", None), "readout_notes", ()) or ())
                if s is not None and s.readout.readout_on
                else ""
            )
            if note.text() != said:
                note.setText(said)
                note.setVisible(bool(said))
        return lines

    def _popup_toggled(self, on):
        """General › HUD › Pop-up menu's checkbox: the same switch as the toolbar's button."""
        if self.hud_btn.isChecked() != bool(on):
            self.hud_btn.setChecked(bool(on))
            self.set_hud(bool(on))
            if self.popup_check.isChecked() != self.hud_btn.isChecked():  # (no project open: it stays off)
                self.popup_check.setChecked(self.hud_btn.isChecked())

    def _sections_switch(self):
        """Section Views' header checkbox (0.33, Fen 261206: "a main toggle at the top of the section panel"):
        off, the section lines hidden and the list put by."""
        from .ridge_core import panel

        box = self.sections.get("sections")
        if box is None:
            return
        box.setCheckable(True)
        # 0.38 (Fen 261208: "Can the Section view be turned totally off by default"): off until asked for, or
        # until a section line is added
        box.setChecked(bool(getattr(getattr(self.session, "sections", None), "sections_on", False)))
        box.setToolTip(panel.TIPS["sections_on"])
        box.toggled.connect(self.set_sections_on)
        self.top_section.blockSignals(True)
        self.top_section.setChecked(box.isChecked())
        self.top_section.blockSignals(False)

    def _species_changed_only(self, on):
        if self.session is not None:
            self.session.plants.set_species_filter("changed_only", bool(on))
        lst = self.lists.get("plant_species")
        if lst is not None:
            lst.refresh()

    def _work_area_switch(self):
        """The Work Area's checkbox on its caret (0.43): kept with the QGIS project; the mask drawn or taken away."""
        from . import work_area
        from .ridge_core import panel

        box = self.sections.get("work_area")
        if box is None:
            return
        box.setCheckable(True)
        box.setChecked(work_area.is_on())
        box.setToolTip(panel.TIPS["work_area_on"])
        _usable(box)
        box.toggled.connect(lambda on, b=box: (_usable(b), self.set_work_area_on(on)))
        self.top_work_area.blockSignals(True)
        self.top_work_area.setChecked(box.isChecked())
        self.top_work_area.blockSignals(False)

    # ---- the standard lists (0.71.0): which section's switch is each one's, what is drawn when it changes, + choices
    KEPT_SECTION = {"work_areas": "work_area", "plans": "plans"}
    PLANS_ENTRY = "plans_on"

    def _plans_switch(self):
        """Plans' checkbox on its caret (0.71.0): kept with the QGIS project; the plan's cut drawn or taken away."""
        from qgis.core import QgsProject

        from .ridge_core import panel

        box = self.sections.get("plans")
        if box is None:
            return
        box.setCheckable(True)
        box.setChecked(bool(QgsProject.instance().readBoolEntry("ridge", self.PLANS_ENTRY, False)[0]))
        box.setToolTip(panel.TIPS["plans_on"])
        _usable(box)

        def toggled(on, b=box):
            _usable(b)
            QgsProject.instance().writeEntryBool("ridge", self.PLANS_ENTRY, bool(on))
            self._follow(getattr(self, "top_plan", None), on)
            self.kept_shown("plans")

        box.toggled.connect(toggled)
        self._follow(getattr(self, "top_plan", None), box.isChecked())

    @staticmethod
    def _follow(tick, on):
        """A tick in the Ridge caret set to its section's switch, without calling back (0.96.0)."""
        if tick is not None and tick.isChecked() != bool(on):
            tick.blockSignals(True)
            tick.setChecked(bool(on))
            tick.blockSignals(False)

    def _top_plan_toggled(self, on):
        """The Ridge caret's Plan tick (0.96.0): Plans' own switch (its caret's checkbox follows)."""
        box = self.sections.get("plans")
        if box is not None and box.isCheckable() and box.isChecked() != bool(on):
            box.setChecked(bool(on))

    def plans_on(self) -> bool:
        box = self.sections.get("plans")
        return bool(box is not None and box.isChecked())

    def kept_shown(self, key):
        """What a standard list draws, as it is now."""
        s = self.session
        if s is None or s.project is None:
            return
        try:
            if key == "work_areas":
                box = self.sections.get("work_area")
                self.set_work_area_on(box.isChecked() if box is not None else False)
            elif key == "plans":
                s.load_plan_cut(self.plans_on())
            elif key == "ponds":  # (0.95.0) the water as worked out last
                s.load_water()
            elif key == "seasons":  # (0.95.0) the snow on the season's day
                s.load_snow()
            elif key == "wind_studies":  # (0.103.0) the studies' heat maps
                s.load_wind()
        except Exception as e:  # never silently
            self._report(e)

    def _water_show_now(self) -> str:
        from .ridge_core import water

        s = self.session
        return water.show(s.project) if s is not None and s.project is not None else "drawn"

    def _water_show_row(self, bl):
        """Geo › Water's Water from (0.97.0, Fen 261219: "more like a pulldown for the whole site or drawn, and only
        drawn has a list"): the whole site's lines and its Work out under it; the ponds' list for the drawn."""
        from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QPushButton

        from .ridge_core import panel, water

        r = QHBoxLayout()
        r.addWidget(QLabel(panel.LABELS["water_show"]))
        self.water_show_combo = QComboBox()
        self.water_show_combo.setObjectName("ridge_water_show")
        self.water_show_combo.setToolTip(panel.TIPS["water_show"])
        for k, label in water.SHOW:
            self.water_show_combo.addItem(label, k)
        self.water_show_combo.activated.connect(lambda _i: self.set_water_show(self.water_show_combo.currentData()))
        r.addWidget(self.water_show_combo, 1)
        bl.addLayout(r)
        self.water_site_lines = QLabel("")
        self.water_site_lines.setWordWrap(True)
        bl.addWidget(self.water_site_lines)
        self.water_site_btn = QPushButton(panel.LABELS["water_site"])
        self.water_site_btn.setToolTip(panel.TIPS["water_site"])
        self.water_site_btn.clicked.connect(self.work_out_site_water)
        bl.addWidget(self.water_site_btn)
        self.refresh_water_show()

    def refresh_water_show(self):
        from .ridge_core import panel, water

        combo = getattr(self, "water_show_combo", None)
        s = self.session
        if combo is None:
            return
        mode = self._water_show_now()
        combo.blockSignals(True)
        combo.setCurrentIndex(max(combo.findData(mode), 0))
        combo.blockSignals(False)
        site = mode == "site"
        lines = water.site_lines(s.project, s.water.water_site(), panel.unit_text(s.project)) if (
            site and s is not None and s.project is not None) else []  # fmt: skip
        self.water_site_lines.setText("\n".join(lines))
        for w in (self.water_site_lines, self.water_site_btn):
            w.setVisible(site)
        lst = self.lists.get("ponds")
        if lst is not None:
            lst.setVisible(not site)

    def set_water_show(self, mode):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.water.set_water_show(mode)
            s.load_water()
        except Exception as e:  # never silently
            self._report(e)
        self.refresh_water_show()
        self._update_status()

    def work_out_site_water(self):
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication

        s = self.session
        if s is None or s.project is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            said = s.water.work_out_site_water()
            s.load_water()
            self.result("INFO", said)
        except Exception as e:  # never silently
            self._report(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh_water_show()

    def kept_add(self, key, how):
        """A standard list's + choice: what it needs asked for here (drawn on the map, what is selected), then added
        and used."""
        from . import work_area

        s = self.session
        if not (s and s.project):
            return None
        if key == "work_areas":  # (its own, as before)
            return {"work_area_set_new": self.work_area_set, "work_area_draw": self.work_area_draw,
                    "work_area_property": self.work_area_from_property}[how]()  # fmt: skip
        if how.endswith("_draw"):
            from .rect_tool import Rect3Tool

            return Rect3Tool.start(self, lambda corners: self._kept_drawn(key, how, corners))
        try:
            geom, name = work_area.outline_of(s, self.iface) if how.endswith("_selected") else (None, "")
            ident = s.kept_add(key, how, geom, name)
        except ValueError as e:
            return self.result("WARNING", str(e))
        return self._kept_made(key, ident)

    def _kept_drawn(self, key, how, corners):
        import shapely

        s = self.session
        local = shapely.Polygon([s.project.to_local_xy(x, y) for x, y in corners])
        try:
            ident = s.kept_add(key, how, local, "Drawn")
        except ValueError as e:
            return self.result("WARNING", str(e))
        return self._kept_made(key, ident)

    def _kept_made(self, key, ident):
        lst = self.lists.get(key)
        if lst is not None:
            lst.refresh()
            lst.select_id(ident)
            lst.provider.set_on(ident, True)
        return ident

    def _top_work_area_toggled(self, on):
        """The Ridge caret's Work Area tick: the Work Area's own switch (its caret's checkbox follows)."""
        box = self.sections.get("work_area")
        if box is not None and box.isCheckable() and box.isChecked() != bool(on):
            box.setChecked(bool(on))  # (which calls set_work_area_on)
        else:
            self.set_work_area_on(on)

    def set_work_area_on(self, on):
        from . import work_area

        top = getattr(self, "top_work_area", None)
        if top is not None and top.isChecked() != bool(on):
            top.blockSignals(True)
            top.setChecked(bool(on))
            top.blockSignals(False)
        work_area.set_on(bool(on))
        s = self.session
        if s is not None and s.project is not None:
            try:
                work_area.apply(s)
            except Exception as e:
                self._report(e)
        self._update_work_area()

    def work_area_set(self):
        """+ › From what is selected (0.44: a new work area in the list, used now)."""
        from . import work_area

        s = self.session
        if not (s and s.project):
            return
        try:
            said = work_area.set_from_selected(s, self.iface)
        except ValueError as e:
            self.result("WARNING", str(e))
            return
        except Exception as e:
            self._report(e)
            return
        self._work_area_made(said)

    def work_area_from_property(self):
        """+ › From the property boundary (0.44, Fen 261210)."""
        s = self.session
        if not (s and s.project):
            return
        try:
            s.workareas.add_work_area_from_property()
        except ValueError as e:
            self.result("WARNING", str(e))
            return
        except Exception as e:
            self._report(e)
            return
        self._work_area_made(s.workareas.work_area_said(True))

    def _work_area_made(self, said):
        box = self.sections.get("work_area")
        if box is not None and not box.isChecked():
            box.setChecked(True)  # (which draws it)
        else:
            self.set_work_area_on(True)
        lst = self.lists.get("work_areas")
        if lst is not None:
            lst.refresh()
            lst.select_id(self.session.workareas.work_area_used())
        self.result("INFO", said)
        self._update_status()

    def work_area_draw(self):
        """The work area drawn on the map, corner by corner (0.43.1, Fen 261210)."""
        from .rect_tool import PolygonTool

        s = self.session
        if not (s and s.project):
            return None
        return PolygonTool.start(self, self._work_area_drawn)

    def _work_area_drawn(self, corners):
        import shapely

        s = self.session
        p = s.project
        local = shapely.Polygon([p.to_local_xy(x, y) for x, y in corners])
        try:
            said = s.workareas.set_work_area(local, "Drawn")
        except ValueError as e:
            self.result("WARNING", str(e))
            return
        self._work_area_made(said)

    def work_area_clear(self):
        s = self.session
        if not (s and s.project):
            return
        s.workareas.clear_work_area()
        self.set_work_area_on(self.sections["work_area"].isChecked() if "work_area" in self.sections else False)
        lst = self.lists.get("work_areas")
        if lst is not None:
            lst.refresh()
        self.result("INFO", "No work area: everything is drawn")
        self._update_status()

    def _update_work_area(self):
        from . import work_area

        s = self.session
        lab = getattr(self, "work_area_label", None)
        if lab is None:
            return
        on = bool(s and s.project)
        lab.setText(s.workareas.work_area_said(work_area.is_on()) if on else "", "")

    def _show_switches(self):
        """Each section's own switch on its heading (0.34, Fen 261207: "A master on and off switch for each"):
        what it shows (panel.SHOW_SWITCHES) on or off in the Layers panel; Terrain Analysis's analyses off and back on
        as they were. Its contents stay usable while it is off; kept with the QGIS project."""
        from qgis.core import QgsProject

        from .ridge_core import panel

        # Show terrain (0.18.11) is the checkbox on Terrain's own caret (0.35, Fen 261207); terrain_on_box is that
        # box, so everything that asked the old checkbox asks it
        tbox = self.sections.get("terrain")
        if tbox is not None and not tbox.isCheckable():
            tbox.setCheckable(True)
            tbox.setChecked(True)
            tbox.setToolTip(panel.TIPS["terrain_on"])
            _usable(tbox)

            def show_terrain(_on, b=tbox):
                _usable(b)
                self._terrain(self.show_combo.currentData() if hasattr(self, "show_combo") else "finished")

            tbox.toggled.connect(show_terrain)
            self.terrain_on_box = tbox
        self._switch_boxes = {}
        for key in panel.SHOW_SWITCHES:
            box = self.sections.get(key)
            if box is None:
                continue
            box.setCheckable(True)
            on, _ok = QgsProject.instance().readBoolEntry(
                "ridge", f"show_{key}", key not in panel.SWITCH_OFF_AT_FIRST
            )
            box.setChecked(bool(on))
            _usable(box)
            box.setToolTip(panel.TIPS["show_section"])
            box.toggled.connect(lambda on, k=key, b=box: (_usable(b), self.set_section_shown(k, on)))
            self._switch_boxes[key] = box

    # ---- every checkbox of the panel kept with the QGIS project (0.35)
    # Fen 261207: "each time I open the file, certain things turn on every time even after I turned them off ...
    # Id really like to make sure ALL visibility settings get saved with the file". The sections' switches were
    # read once, when the panel was made (before any project was open), and the panel's other checkboxes were
    # never kept at all. Now each is written to the .qgz as it is ticked, and read when the project is opened.
    NOT_KEPT = ("recovery_check", "eject_check", "popup_check")  # (preferences of this computer, not of the project)

    def _kept_checks(self) -> dict:
        from qgis.PyQt.QtWidgets import QCheckBox

        out = {}
        skip = {getattr(self, n, None) for n in self.NOT_KEPT}
        for box in self.findChildren(QCheckBox):
            if box in skip or not box.text():
                continue
            key = "".join(c if c.isalnum() else "_" for c in box.text()).strip("_").lower()
            if key and key not in out:
                out[key] = box
        if getattr(self, "terrain_on_box", None) is not None:  # (Show terrain: the checkbox on Terrain's caret)
            out["terrain_on"] = self.terrain_on_box
        return out

    def _keep_checks(self):
        from qgis.core import QgsProject

        for key, box in self._kept_checks().items():
            if box.property("ridge_kept"):
                continue
            box.setProperty("ridge_kept", True)
            box.toggled.connect(
                lambda on, k=key: QgsProject.instance().writeEntryBool("ridge", f"check/{k}", bool(on)))  # fmt: skip

    def restore_switches(self):
        """The sections' switches as the QGIS project just opened has them (their layers follow in _repaint)."""
        from qgis.core import QgsProject

        from .ridge_core import panel

        for key, box in getattr(self, "_switch_boxes", {}).items():
            # (0.42: Terrain Analysis off in a project that has never kept it; one saved with it on keeps it on)
            first = key not in panel.SWITCH_OFF_AT_FIRST
            on, _ok = QgsProject.instance().readBoolEntry("ridge", f"show_{key}", first)
            if box.isChecked() != bool(on):
                box.blockSignals(True)
                box.setChecked(bool(on))
                box.blockSignals(False)
                _usable(box)

    def restore_checks(self) -> int:
        """The panel's checkboxes as the QGIS project keeps them (once its IFC is open: each does its work as it is
        set). Returns how many were changed."""
        from qgis.core import QgsProject

        n = 0
        for key, box in self._kept_checks().items():
            on, ok = QgsProject.instance().readBoolEntry("ridge", f"check/{key}", box.isChecked())
            if ok and box.isEnabled() and box.isChecked() != bool(on):
                box.setChecked(bool(on))
                n += 1
        return n

    _ANALYSIS_WERE: dict = {}

    def set_section_shown(self, key, on):
        """A section's own switch turned (0.34)."""
        from qgis.core import QgsProject

        QgsProject.instance().writeEntryBool("ridge", f"show_{key}", bool(on))
        s = self.session
        if s is None or s.project is None:
            return
        self._tell_sections_off()
        if key == "clearing":  # (0.105.23: off, no clearing clears from the next Refresh)
            try:
                if s.clearings.set_all_on(bool(on)):
                    self.result("INFO", "Clearing switched " + ("on" if on else "off") + ": Refresh to apply")
            except Exception as e:  # never silently
                self._report(e)
        try:
            if key == "operations":
                self._operations_switched(bool(on))
            if key == "grading":
                names = {"cutfill": "cutfill_check", "analyses": "analyses_on_box", "new_contours": "nc_on",
                         "slope": "slope_box", "wetness": "wetness_box"}  # fmt: skip
                boxes = {k: getattr(self, n, None) for k, n in names.items()}
                if not on:
                    self._ANALYSIS_WERE = {k: b.isChecked() for k, b in boxes.items() if b is not None}
                    for b in boxes.values():
                        if b is not None and b.isChecked():
                            b.setChecked(False)
                else:
                    for k, b in boxes.items():
                        if b is not None and self._ANALYSIS_WERE.get(k) and not b.isChecked():
                            b.setChecked(True)
                    self._ANALYSIS_WERE = {}
                return
            self.apply_section_switches(only=key)
        except Exception as e:
            self._report(e)

    # ---- a section switched off is off altogether (0.37, Fen 261208: "Kill switch, should totally turn it off, so
    # it wouldnt appear in the hud numbers. Yes terrain operations off should show the ungraded ground")
    TERRAIN_BEFORE_OFF = "terrain_before_operations_off"

    def _tell_sections_off(self) -> None:
        """The session told which sections are switched off (the HUD leaves them out)."""
        s = self.session
        if s is not None:
            s.readout.set_sections_off(k for k, b in getattr(self, "_switch_boxes", {}).items() if not b.isChecked())

    def _operations_switched(self, on: bool) -> None:
        """Terrain Operations off: the terrain this phase starts from is shown (the ground before the
        operations); on again: the terrain that was shown before."""
        from qgis.core import QgsProject

        if not hasattr(self, "show_combo"):
            return
        qp = QgsProject.instance()
        if not on:
            if self.show_combo.currentData() != "existing":
                qp.writeEntry("ridge", self.TERRAIN_BEFORE_OFF, str(self.show_combo.currentData() or "finished"))
                self._terrain("existing")
        else:
            was, ok = qp.readEntry("ridge", self.TERRAIN_BEFORE_OFF, "")
            if ok and was:
                qp.removeEntry("ridge", self.TERRAIN_BEFORE_OFF)
                self._terrain(was)

    def apply_section_switches(self, only=None):
        """Every section's switch (or one) on the Layers panel as it stands (after layers are loaded again)."""
        from qgis.core import QgsLayerTreeGroup, QgsProject

        from .ridge_core import panel

        s = self.session
        if s is None or s.project is None:
            return
        mark = getattr(s, "SUBGROUP_MARK", "ridge/subgroup")
        root = QgsProject.instance().layerTreeRoot()
        self._tell_sections_off()
        on = getattr(getattr(s, "sections", None), "sections_on", False)
        if only is None and not on and self._layer_visible("section_lines"):
            self.set_sections_on(False)  # (Section Views off: its lines not shown, after a load too)
        ops = getattr(self, "_switch_boxes", {}).get("operations")
        if only is None and ops is not None and not ops.isChecked() and self._layer_visible("terrain:finished"):
            self._operations_switched(False)  # (after a load: still the starting terrain)
        for key, roles in panel.SHOW_SWITCHES.items():
            if only is not None and key != only:
                continue
            box = getattr(self, "_switch_boxes", {}).get(key)
            if box is None or (only is None and box.isChecked()):
                continue  # (after a load: only the ones switched off need saying again)
            on = box.isChecked()
            for role in roles:
                if role.startswith("group:"):
                    for node in root.findGroups(True):
                        if isinstance(node, QgsLayerTreeGroup) and node.customProperty(mark) == role:
                            node.setItemVisibilityChecked(on)
                    continue
                lyr = s.layer(role)
                node = root.findLayer(lyr.id()) if lyr is not None else None
                if node is not None:
                    node.setItemVisibilityChecked(on)

    def _top_section_toggled(self, on):
        """The Ridge caret's Section tick: Section Views' own switch (its caret's checkbox follows)."""
        box = self.sections.get("sections")
        if box is not None and box.isCheckable() and box.isChecked() != bool(on):
            box.setChecked(bool(on))  # (which calls set_sections_on)
        else:
            self.set_sections_on(on)

    def go_lib(self, section, value="") -> bool:
        """To the Lib tab with this cross-section or assembly selected (by id or name); the tab and the open
        section we came from are remembered for Back. Returns whether it was found."""
        from .ridge_core import panel

        if self.tab() != "lib":
            was = next((k for k, b in self.sections.items()
                        if not panel.section(k).parent and b.isVisible() and not b.isCollapsed()), None)  # fmt: skip
            self._lib_back = (self.tab(), was)
        self.open_section(section)
        if section == "plant_species" and self.session is not None:  # (0.83.0: its type opened, its row there)
            self.session.plants.reveal_species(value)
            if "plant_species" in self.lists:
                self.lists["plant_species"].refresh()
        found = False
        for key, lst in self.lists.items():
            if key == section or key.startswith(f"{section}_"):
                ids = {it.id: it.name for it in lst.provider.items()}
                hit = next((i for i, name in ids.items() if value and value in (i, name)), None)
                if hit is not None:
                    box = lst.parentWidget()
                    if hasattr(box, "setCollapsed"):
                        box.setCollapsed(False)
                    found = bool(lst.select_id(hit)) or True
                    break
        self._show_back()
        return found

    def lib_back(self):
        """Back from the Lib tab to the tab and section a pencil was clicked in."""
        tab, was = self._lib_back or ("general", None)
        self._lib_back = None
        self.show_tab(tab)
        if was in self.sections:
            self.open_section(was)
        self._show_back()

    def _show_back(self):
        from .ridge_core import panel

        on = self._lib_back is not None and self.tab() == "lib"
        if on:
            self.back_btn.setText(f"◂ {panel.LABELS['lib_back']} to {dict(panel.TABS)[self._lib_back[0]]}")
        self.back_btn.setVisible(on)

    def tab(self) -> str:
        return self.tabs.tabData(self.tabs.currentIndex()) or "general"

    def show_tab(self, key=None):
        """Only the picked tab's sections are shown (0.40, Fen 261209); a sub-section goes with its parent."""
        from .ridge_core import panel

        if key is not None and key != self.tab():
            n = next(i for i in range(self.tabs.count()) if self.tabs.tabData(i) == key)
            self.tabs.setCurrentIndex(n)  # (which comes back here)
            return
        tab = self.tab()
        for k, box in getattr(self, "sections", {}).items():
            if not panel.section(k).parent:
                box.setVisible(panel.tab_of(k) == tab)
                if panel.tab_of(k) == tab:
                    _settle_box(box)
        self._show_alone()  # (0.105.40: one section alone, when the search or a click went to it)
        if getattr(self, "back_btn", None) is not None:
            self._show_back()

    def set_sections_on(self, on):
        s = self.session
        top = getattr(self, "top_section", None)
        if top is not None and top.isChecked() != bool(on):
            top.blockSignals(True)
            top.setChecked(bool(on))
            top.blockSignals(False)
        if s is None or s.project is None:
            return
        s.sections.sections_on = bool(on)
        try:
            lyr = s.layer("section_lines")
            if lyr is not None:
                node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id())
                if node is not None:
                    node.setItemVisibilityChecked(bool(on))
        except Exception as e:
            self._report(e)

    def set_soils_on(self, on):
        """Soils' own checkbox (0.29): its layers shown or not, and what is worked out from it."""
        s = self.session
        if s is None or s.project is None or s.soils.soils_on == bool(on):
            return
        s.soils.soils_on = bool(on)
        try:
            s.load_soils()
            _usable(self.soils_box)
        except Exception as e:
            self._report(e)

    def set_soil_switch(self, key, on):
        s = self.session
        if s is None or s.project is None or bool(getattr(s.soils, key)) == bool(on):
            return
        setattr(s.soils, key, bool(on))
        try:
            with ridge_log.timed(f"soils: {key}"):
                s.load_soil_results()
                if key == "soil_crossings":
                    self._update_rail_preview()
        except Exception as e:
            self._report(e)

    def set_soil_blend(self, value):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.soils.set_soil_blend(value)
            s.load_soil_results()
        except Exception as e:
            return self._report(e)
        self.show_soils()

    def show_soils(self):
        """The Soils caret brought up to date: its switches as the session has them, its lines."""
        from .ridge_core import panel

        s = self.session
        if not hasattr(self, "soil_said"):
            return
        ok = s is not None and s.project is not None
        self.soil_blend.blockSignals(True)
        self.soil_blend.setValue(float(s.soils.soil_blend()) if ok else 0.0)
        self.soil_blend.setSuffix(f" {panel.unit_text(s.project)}" if ok else "")
        self.soil_blend.blockSignals(False)
        for key, cb in [*self.soil_switches.items(), *self.soil_show.items()]:
            cb.blockSignals(True)
            cb.setChecked(bool(ok and getattr(s.soils, key)))
            cb.blockSignals(False)
        try:
            lines = (s.soils.soil_said() or [panel.LABELS["soils_none"]]) if ok else []
        except Exception as e:  # never silently: said where the figures would be
            ridge_log.caught(e, "working out the cut by horizon")
            lines = [f"The cut by horizon could not be worked out: {e}"]
        if ok:  # 0.31: Info holds the picked soil's lines too (they left its options)
            lines = panel.soil_info(s.project, self.lists["soils"].current_id(), lines)
        self.soil_said.setText("\n".join(lines))
        try:
            self._show_soil_key()
        except Exception as e:  # never silently
            ridge_log.caught(e, "listing the soils' colors")

    def show_ground_rings(self):
        """The ground treated round plants, drawn again (0.26): the session's layer of rings."""
        s = self.session
        if s is None or s.project is None or not hasattr(s, "load_ground_rings"):
            return
        try:
            s.load_ground_rings()
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the ground treated round plants")
            self.result("WARNING", f"The ground round plants could not be drawn: {e}")

    def refresh_ui(self):
        """Bring the panel up to date with the session (labels, buttons, lists); reading only, so
        each state's terrain is resolved once (terrain.viewing)."""
        self._step_when_idle()
        self.watch_layer_edits()  # (0.60.0: the layers as loaded now, followed by their signals)
        self._hud_by_default()
        try:
            from .ridge_core import terrain
        except ImportError:  # (the panel still shows, saying what to install: deps)
            return self._refresh_ui()
        with terrain.viewing():
            out = self._refresh_ui()
            try:
                self._show_line_weights()  # (0.33)
                self._show_scan()  # (0.32)
                self.show_soil_carbon()  # (0.33)
                self._fill_wetness()  # (0.66.0)
                self.refresh_water_show()  # (0.97.0)
            except Exception as e:  # never silently
                ridge_log.caught(e, "showing the point cloud plugin's file")
        from .panel_qt import tidy_closed_boxes

        tidy_closed_boxes(self)  # nothing from inside a closed section over its title
        return out

    def live_lists(self) -> list:
        """The panel's lists that are still widgets. 0.105.38 (Fen 261223, QGIS on a Mac: "RuntimeError: wrapped
        C/C++ object of type RidgeList has been deleted" at a click on a status badge): a list made inside a form
        (a Forest's mix, in the plant library's settings) goes when its form is built again, and stayed on the
        panel's roll; the next time the panel was brought up to date it was asked to fill itself. One that is gone
        is taken off the roll here, never refreshed."""
        from qgis.PyQt import sip

        out = []
        for key, lst in list(self.lists.items()):
            if sip.isdeleted(lst):
                if self.lists.get(key) is lst:
                    del self.lists[key]
                continue
            out.append(lst)
        return out

    def _refresh_ui(self):
        self._show_merge()  # (0.46)
        missing = deps.missing()
        self.deps_box.setVisible(bool(missing))
        self.deps_label.setText(
            "Ridge needs: " + ", ".join(missing) + ". Install once per QGIS profile." if missing else ""
        )
        open_ = self.session is not None and self.session.project is not None
        self.clear_cache_btn.setEnabled(not open_)
        for w in (
            self.refresh_btn,
            self.reload_btn,
            self.close_btn,
            self.save_btn,
            self.save_as_btn,
            self.phase_combo,
            self.state_combo,
            self.phase_combo_general,
            self.state_combo_general,
            self.new_phase_btn,
            self.new_state_btn,
            self.delete_phase_btn,
            self.delete_state_btn,
            self.promote_btn,
            self.flatten_btn,
            # (General, Scripts & Models and Advanced work with no project open: Fen 261125)
            *[box for key, box in self.sections.items() if key not in NO_PROJECT_SECTIONS],
        ):
            w.setEnabled(open_)
        path, ok = QgsProject.instance().readEntry("ridge", "project_path", "")
        self.reconnect_btn.setVisible(not open_ and bool(ok and path))
        if not open_ and ok and path:
            self.reconnect_btn.setText(f"Reconnect to {os.path.basename(path)}")
        self._update_status()
        self._apply_ifcmerge_setting()
        self.ifcmerge_label.setText("ifcmerge: " + _ifcmerge_found())
        self._refresh_phase_layouts()
        if not open_:
            self.project_label.setText("No Ridge project open")
            self.latlon_label.setText("")
            for c in (self.state_combo, self.phase_combo, self.state_combo_general, self.phase_combo_general):
                c.clear()
            return
        s = self.session
        # the file name (RDG request 0.8.5); the folder, project name and CRS on hover
        # (0.104.2: its coordinate system and unit beside it, as Blender shows them)
        from .ridge_core import panel as _panel

        self.project_label.setText(f"<b>{os.path.basename(str(s.path))}</b>  {_panel.units_line(s.project)}")
        self.project_label.setToolTip(
            f"{s.project.ifc_project.Name}\n{s.path}\nEPSG:{s.project.epsg}, {s.project.length_unit.name}"
        )
        # its centre, to paste into a map (0.42, Fen 261209: "one line that I can copy into Google Maps to verify")
        if s._latlon is None:
            s.note_site_latlon()  # (worked out here; written into the IFC with the next Save, for Blender)
        at = f"{s._latlon[0]:.6f}, {s._latlon[1]:.6f}" if s._latlon else s.project.latlon_text()
        self.latlon_label.setText(at or "Latitude and longitude could not be worked out")
        self.latlon_label.setToolTip("The project's center (latitude, longitude): what Sun Position uses in Blender. "
                                     "Select it and copy it into a map to check")  # fmt: skip
        for combo in (self.phase_combo, self.phase_combo_general):  # (the Ridge caret's and General's: alike)
            combo.clear()
            for pid, label in s.phase_list():
                combo.addItem(label, pid)
            combo.setCurrentIndex(combo.findData(s.phase_id()))
        for combo in (self.state_combo, self.state_combo_general):
            combo.clear()
            for st in s.state_list():
                combo.addItem(st["name"], st["id"])
            combo.setCurrentIndex(combo.findData(s.sid))
        self._show_terrain_section()
        self._show_team()
        self._show_earthworks()
        if getattr(self, "dem_info", None) is not None:
            self._show_surveys()
        for lst in self.live_lists():  # (a list shown may add another: a Forest's mix, 0.105.21)
            lst.refresh()
        try:  # the timeline, the Plant library, the plant defaults, New Contours (0.18.6)
            self.refresh_new_contours()
            self.refresh_contours_overlay()
            # (the layers were loaded again: coloured again)
            if getattr(getattr(self.session, "elevation", None), "elevation_on", False):
                self.apply_elevation()
            self.show_soils()
            self.refresh_timeline()
            cur = self.lists["plants"].current_id() if "plants" in self.lists else None
            self.show_plant_library(
                self._lib_species() or (s.plants.species_of_row(cur) if s is not None and cur else None)
            )
            self.show_plant_defaults()
            self.show_plant_filter()
            self.show_office_library()
        except Exception as e:  # never silently
            ridge_log.caught(e, "the timeline and the plant defaults")
        if s and s.project is not None and getattr(self, "_visibility_for", None) is not s.project:
            self._visibility_for = s.project  # (once per opened file: what the IFC keeps hidden, hidden: 0.18)
            for lst in self.live_lists():
                try:
                    lst.apply_saved()
                except Exception as e:  # never silently
                    ridge_log.caught(e, "showing items as the IFC keeps them")
        self._watch()
        try:
            self._add_indicators()
        except Exception as e:  # cosmetic: never let the indicator break the panel
            self.log(f"Layer indicator unavailable: {e}")

    def _arrange_sections(self, lay):
        """The sections after General, from the shared description (ridge_core.panel), as
        collapsible boxes that work as an accordion, in the same order as Ridge for Blender."""
        from qgis.gui import QgsCollapsibleGroupBox
        from qgis.PyQt.QtWidgets import (  # (0.40: every one up front: the sections' order changed)
            QDoubleSpinBox,
            QFormLayout,
            QGridLayout,
            QLineEdit,
            QMenu,
        )

        from .panel_qt import RidgeList
        from .ridge_core import panel

        self.sections = {"general": self.project_box}
        self.lists = getattr(self, "lists", {})  # (0.45: General's Phases and Design states made first)
        self.project_box.collapsedStateChanged.connect(lambda collapsed: self._accordion("general", collapsed))
        self._terrain_labels = []
        for sec in panel.sections_for("qgis"):
            if sec.key == "general":  # built first, in _build
                continue
            box = QgsCollapsibleGroupBox(qt_title(sec.title) if not sec.parent else sec.title)
            bl = QVBoxLayout(box)
            if not sec.parent:  # its info icon after the title (0.18, Fen 261125: hints and notices move there)
                from .badges import SectionBadge, TitleLine

                self.badges[sec.key] = SectionBadge(box, self._badge_action)
                self._title_lines.append(TitleLine(box, [self.badges[sec.key]]))
            for row in sec.rows:
                if row == "start":
                    r = QHBoxLayout()
                    self.start_label = QLabel(panel.LABELS["start"])
                    self._terrain_labels.append(self.start_label)
                    r.addWidget(self.start_label)
                    self.start_combo = QComboBox()
                    self.start_combo.setToolTip(panel.TIPS["start"])
                    self.start_combo.activated.connect(self._start_chosen)
                    r.addWidget(self.start_combo, 1)
                    upd = QToolButton()
                    upd.setText(panel.LABELS["update_start"] + " ▾")
                    upd.setToolTip(panel.TIPS["update_start"])
                    upd.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
                    from qgis.PyQt.QtWidgets import QMenu

                    m = QMenu(upd)
                    m.addAction(panel.LABELS["update_previous"], lambda: self.refresh_project("previous"))
                    m.addAction(panel.LABELS["update_all"], lambda: self.refresh_project("all"))
                    m.addSeparator()
                    m.addAction(panel.LABELS["update_later"], lambda: self.refresh_project("later"))
                    upd.setMenu(m)
                    r.addWidget(upd)
                    bl.addLayout(r)
                elif row == "terrain_mode":  # Fen 0.9.0: at the top of Terrain
                    r = QHBoxLayout()
                    lab = self.mode_label = QLabel(panel.LABELS["terrain_mode"])  # not bold (Fen 0.9.0)
                    lab.setToolTip(panel.TIPS["terrain_mode"])
                    self._terrain_labels.append(lab)
                    r.addWidget(lab)
                    self.mode_combo = QComboBox()
                    from .ridge_core.terrain_display import TERRAIN_MODES

                    for key, label in TERRAIN_MODES:
                        self.mode_combo.addItem(label, key)
                    self.mode_combo.setToolTip(panel.TIPS["terrain_mode"])
                    self.mode_combo.activated.connect(lambda _i: self.set_terrain_mode(self.mode_combo.currentData()))
                    r.addWidget(self.mode_combo, 1)
                    bl.addLayout(r)
                elif row == "operations":
                    self.lists["operations"] = RidgeList(
                        _Operations(self), key="operations", caret=panel.LABELS["operations_list"]
                    )
                    bl.addWidget(self.lists["operations"])  # its own section (Fen 261122)
                elif row == "display":
                    # 0.29 (Fen 261205): a row like the others: "Show" and Ending or Starting
                    r = QHBoxLayout()
                    lab = QLabel(panel.LABELS["terrain_show"])
                    lab.setToolTip(panel.TIPS["show_terrain"])
                    self._terrain_labels.append(lab)
                    r.addWidget(lab)
                    self.show_combo = QComboBox()
                    self.show_combo.addItem(panel.LABELS["terrain_show_end"], "finished")
                    self.show_combo.addItem(panel.LABELS["terrain_show_start"], "existing")
                    self.show_combo.setToolTip(panel.TIPS["show_terrain"])
                    self.show_combo.activated.connect(lambda _i: self._terrain(self.show_combo.currentData()))
                    r.addWidget(self.show_combo, 1)
                    bl.addLayout(r)
                elif row in ("contours_major", "contours_minor"):
                    # 0.31 (Fen 261205): a row each: shown, its interval, its labels, beyond the property
                    from qgis.PyQt.QtWidgets import QDoubleSpinBox

                    from . import contours as _contours

                    name = row.split("_")[1]
                    r = QHBoxLayout()
                    cb = QCheckBox(panel.LABELS[row])
                    cb.setObjectName(f"ridge_{row}")
                    cb.setToolTip(panel.TIPS[row])
                    cb.setChecked(True)
                    self._terrain_labels.append(cb)
                    r.addWidget(cb)
                    spin = QDoubleSpinBox()
                    spin.setObjectName(f"ridge_{row}_every")
                    spin.setRange(0.1, 1000.0)
                    spin.setDecimals(1)
                    spin.setKeyboardTracking(False)
                    spin.setToolTip(panel.TIPS[row])
                    spin.setValue(5.0 if name == "major" else float(_contours.interval()))
                    r.addWidget(spin, 1)
                    lab = QToolButton()
                    lab.setObjectName(f"ridge_{row}_labels")
                    lab.setText("Aa")
                    lab.setCheckable(True)
                    lab.setChecked(name == "major")
                    lab.setToolTip(panel.TIPS["contours_labels_icon"])
                    r.addWidget(lab)
                    out = QToolButton()
                    out.setObjectName(f"ridge_{row}_outside")
                    out.setIcon(QgsApplication.getThemeIcon("/mActionZoomFullExtent.svg"))
                    out.setCheckable(True)
                    out.setChecked(True)
                    out.setToolTip(panel.TIPS["contours_outside_icon"])
                    r.addWidget(out)
                    cb.toggled.connect(lambda v, n=name: self.set_contour_row(n, shown=v))
                    spin.valueChanged.connect(lambda v, n=name: self.set_contour_row(n, every=v))
                    lab.toggled.connect(lambda v, n=name: self.set_contour_row(n, labels=v))
                    out.toggled.connect(lambda v, n=name: self.set_contour_row(n, outside=v))
                    bl.addLayout(r)
                    self.contour_rows = getattr(self, "contour_rows", {})
                    self.contour_rows[name] = (cb, spin, lab, out)
                elif row == "contours_overlay":  # another terrain's contours, plain black (0.18.8, Fen 261201)
                    r = QHBoxLayout()
                    lab = QLabel(panel.LABELS["contours_overlay"])
                    lab.setToolTip(panel.TIPS["contours_overlay"])
                    self._terrain_labels.append(lab)
                    r.addWidget(lab)
                    self.overlay_combo = QComboBox()
                    self.overlay_combo.setToolTip(panel.TIPS["contours_overlay"])
                    self.overlay_combo.activated.connect(
                        lambda _i: self.set_contours_overlay(self.overlay_combo.currentData())
                    )
                    r.addWidget(self.overlay_combo, 1)
                    bl.addLayout(r)
                elif row == "terrain_texture":  # 0.95.0: Blender's (a map has no photo-real texture)
                    pass
                elif row == "elevation_colours":  # 0.26 (Fen 261204): the terrain coloured by its elevation
                    self.elevation_btn = QCheckBox(panel.LABELS["elevation_colours"])
                    self.elevation_btn.setToolTip(panel.TIPS["elevation_colours"])
                    self.elevation_btn.toggled.connect(self.set_elevation)
                    bl.addWidget(self.elevation_btn)
                    self.elevation_box = QgsCollapsibleGroupBox(panel.LABELS["elevation_advanced"])
                    self.elevation_box.setToolTip(panel.TIPS["elevation_advanced"])
                    self.elevation_layout = QVBoxLayout(self.elevation_box)
                    self.elevation_form = None
                    self.elevation_box.setCollapsed(True)
                    self.elevation_box.setVisible(False)
                    bl.addWidget(self.elevation_box)
                elif row == "plant_species":  # 0.43 (Fen 261209): Lib › Plants, what each species is
                    self.species_changed_only = QCheckBox(panel.LABELS["species_changed_only"])
                    self.species_changed_only.setToolTip(panel.TIPS["species_changed_only"])
                    self.species_changed_only.toggled.connect(self._species_changed_only)
                    bl.addWidget(self.species_changed_only)
                    self.lists["plant_species"] = RidgeList(_Species(self), checks=False, move=False,
                                                            key="plant_species")  # fmt: skip
                    bl.addWidget(self.lists["plant_species"])
                elif row == "materials":  # 0.44 (Fen 261210): Lib › Materials
                    self.lists["materials"] = RidgeList(_Materials(self), checks=False, move=False, key="materials")
                    bl.addWidget(self.lists["materials"])
                elif row == "assemblies":  # (0.40, Fen 261209) in the Lib tab: by what they are used for
                    for use, title in (("hardscape", "Hardscape and walls"), ("planting", "Planting and ground")):
                        inner = self._assemblies_box(use)
                        inner.setTitle(title)
                        inner.setCollapsed(use != "hardscape")
                        bl.addWidget(inner)
                elif row == "soils":  # 0.27 (Fen 261204): the ground as a layer cake, just above Advanced
                    # 0.42 (Fen 261209): the checkbox for all soils is on the Soils caret itself; inside it, two
                    # carets: Soils (SSURGO) and SOCMA
                    inner = self._soils_box()
                    inner.setTitle(panel.LABELS["soils_ssurgo"])
                    inner.setCheckable(False)
                    inner.setCollapsed(False)
                    bl.addWidget(inner)
                    bl.addWidget(self.soil_carbon_box)
                    box.setCheckable(True)
                    box.setChecked(True)
                    box.setToolTip(panel.TIPS["soils_on"])
                    box.toggled.connect(self.set_soils_on)
                    box.toggled.connect(lambda _on, b=box: _usable(b))
                    self.soils_section_box = box
                elif row == "terrain_precision":  # 0.77.0 (Fen 261216: its own caret, just above Advanced)
                    bl.addWidget(self._zone_advanced(collapsible=True))
                elif row == "terrain_advanced":
                    adv = QgsCollapsibleGroupBox(panel.LABELS["terrain_advanced"])
                    al = QVBoxLayout(adv)
                    self.dem_info = OneLine("")
                    al.addWidget(self.dem_info)
                    files = QHBoxLayout()
                    self.locate_dem_button = self._button(
                        "Locate DEM…", self.locate_dem, "Point Ridge at the DEM when it has moved on this computer"
                    )
                    files.addWidget(self.locate_dem_button)  # (0.105.23: always there)
                    self.use_dem_button = self._button(
                        "Use this DEM anyway",
                        self.use_dem_anyway,
                        "Use the DEM that is where the project expects "
                        "it, though its content is not what the project was built from (another program may have "
                        "written into it). Its grid is compared first",
                    )
                    self.use_dem_button.setVisible(False)  # (only for a DEM that is there but changed)
                    files.addWidget(self.use_dem_button)
                    files.addWidget(
                        self._button(panel.LABELS["replace_dem"], self.replace_dem, panel.TIPS["replace_dem"])
                    )  # fmt: skip (0.105.25)
                    files.addWidget(
                        self._button(
                            "Collect files",
                            self.collect_sources,
                            "Copy the DEM and point clouds into a Sources folder beside the IFC, so the "
                            "project folder can be moved or handed over whole",
                        )
                    )
                    files.addStretch(1)
                    al.addLayout(files)
                    self.zone_info = OneLine("")
                    al.addWidget(self.zone_info)
                    form = QFormLayout()
                    self.detail_combo = QComboBox()
                    self.detail_combo.addItem("Zoned (fine in the project area, lighter beyond)", "zoned")
                    self.detail_combo.addItem("Survey accuracy (all terrain at 0.25)", "survey")
                    self.detail_combo.setToolTip("Rebuilt from the DEM when changed; nothing is ever lost")
                    self.detail_combo.activated.connect(self._detail_chosen)
                    form.addRow("Terrain detail", self.detail_combo)
                    # (0.80.0, Fen 261217: Property boundary and Project area moved to Terrain Precision)
                    from qgis.PyQt.QtWidgets import QDoubleSpinBox

                    from . import contours

                    self.contour_step = QDoubleSpinBox()
                    self.contour_step.setRange(0.1, 100.0)
                    self.contour_step.setDecimals(2)
                    self.contour_step.setValue(contours.interval())
                    self.contour_step.setToolTip(panel.TIPS["contour_interval"])
                    self.contour_step.valueChanged.connect(lambda v: QSettings().setValue(contours.SETTING, float(v)))
                    self.contour_label = QLabel(panel.with_unit(panel.LABELS["contour_interval"], "L"))
                    self.contour_label.setToolTip(panel.TIPS["contour_interval"])
                    form.addRow(self.contour_label, self.contour_step)
                    # (0.105.24, Fen 261222: it is Minor contours' own number at the top of Terrain, a second time:
                    # kept for what reads it, not shown)
                    self.contour_label.setVisible(False)
                    self.contour_step.setVisible(False)
                    self.contour_snap_spin = QDoubleSpinBox()  # 0.77.0 (Fen 261216), kept in the project
                    self.contour_snap_spin.setRange(0.0, 1.0)
                    self.contour_snap_spin.setDecimals(3)
                    self.contour_snap_spin.setSingleStep(0.005)
                    self.contour_snap_spin.setKeyboardTracking(False)
                    self.contour_snap_spin.setObjectName("ridge_contour_snap")
                    self.contour_snap_spin.setToolTip(panel.TIPS["contour_snap"])
                    self.contour_snap_spin.valueChanged.connect(self.set_contour_snap)
                    self.contour_snap_label = QLabel(panel.with_unit(panel.LABELS["contour_snap"], "L"))
                    self.contour_snap_label.setToolTip(panel.TIPS["contour_snap"])
                    form.addRow(self.contour_snap_label, self.contour_snap_spin)
                    al.addLayout(form)
                    adv.setCollapsed(True)
                    bl.addWidget(adv)
                elif row == "point_clouds":
                    self.lists["point_clouds"] = RidgeList(_PointClouds(self), key="point_clouds")
                    bl.addWidget(self.lists["point_clouds"])
                elif row == "scan_file":  # 0.32 (Fen 261206): the point cloud plugin's GeoPackage
                    fl = QHBoxLayout()
                    cap = QLabel(panel.LABELS["scan_file"])
                    cap.setToolTip(panel.TIPS["scan_file"])
                    fl.addWidget(cap)
                    self.scan_file_label = QLabel(panel.LABELS["scan_none"])
                    self.scan_file_label.setObjectName("ridge_scan_file")
                    fl.addWidget(self.scan_file_label, 1)
                    self.scan_choose_btn = QPushButton(panel.LABELS["scan_choose"])
                    self.scan_choose_btn.setObjectName("ridge_scan_choose")
                    self.scan_choose_btn.setToolTip(panel.TIPS["scan_file"])
                    self.scan_choose_btn.clicked.connect(self._choose_scan)
                    fl.addWidget(self.scan_choose_btn)
                    bl.addLayout(fl)
                    self.scan_info = QLabel("")
                    self.scan_info.setObjectName("ridge_scan_info")
                    self.scan_info.setWordWrap(True)
                    self.scan_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    bl.addWidget(self.scan_info)
                elif row == "scan_trees_settings":  # 0.33 (Fen 261206): which trees, and how they are shown
                    from qgis.PyQt.QtWidgets import QFormLayout

                    form = QFormLayout()
                    self.scan_within = QComboBox()
                    self.scan_within.setObjectName("ridge_scan_within")
                    self.scan_min_height = QDoubleSpinBox()
                    self.scan_min_height.setObjectName("ridge_scan_min_height")
                    self.scan_min_height.setRange(0.0, 500.0)
                    self.scan_min_height.setDecimals(1)
                    self.scan_min_confidence = QDoubleSpinBox()
                    self.scan_min_confidence.setObjectName("ridge_scan_min_confidence")
                    self.scan_min_confidence.setRange(0.0, 1.0)
                    self.scan_min_confidence.setSingleStep(0.05)
                    self.scan_trees_as = QComboBox()  # 0.105.23 (Fen 261222: "a default that can be changed")
                    self.scan_trees_as.setObjectName("ridge_scan_trees_as")
                    self.scan_buildings_as = QComboBox()  # 0.100.0 (Fen 261220)
                    self.scan_buildings_as.setObjectName("ridge_scan_buildings_as")
                    for key, label in panel.SCAN_BUILDINGS_AS:
                        self.scan_buildings_as.addItem(panel.LABELS[label], key)
                    self.scan_show = QComboBox()
                    self.scan_show.setObjectName("ridge_scan_show")
                    for key, label in panel.SCAN_SHOW:
                        self.scan_show.addItem(panel.LABELS[label], key)
                    widgets = {
                        "scan_within": self.scan_within,
                        "scan_trees_as": self.scan_trees_as,
                        "scan_buildings_as": self.scan_buildings_as,
                        "scan_min_height": self.scan_min_height,
                        "scan_min_confidence": self.scan_min_confidence,
                        "scan_show": self.scan_show,
                    }
                    for key, w in widgets.items():
                        w.setToolTip(panel.TIPS[key])
                        cap = QLabel(panel.LABELS[key])
                        cap.setToolTip(panel.TIPS[key])
                        form.addRow(cap, w)
                    self.scan_within.activated.connect(
                        lambda _i: self.set_scan_setting("within", self.scan_within.currentData() or "")
                    )
                    self.scan_trees_as.activated.connect(
                        lambda _i: (
                            self.scan_trees_as.currentData()
                            and self.set_scan_setting("trees_as", self.scan_trees_as.currentData())
                        )
                    )
                    self.scan_min_height.editingFinished.connect(
                        lambda: self.set_scan_setting("min_height", self.scan_min_height.value())
                    )
                    self.scan_min_confidence.editingFinished.connect(
                        lambda: self.set_scan_setting("min_confidence", self.scan_min_confidence.value())
                    )
                    self.scan_show.activated.connect(
                        lambda _i: self.set_scan_setting("show", self.scan_show.currentData())
                    )
                    self.scan_buildings_as.activated.connect(
                        lambda _i: self.set_scan_setting("buildings_as", self.scan_buildings_as.currentData())
                    )
                    bl.addLayout(form)
                elif row.startswith("about:"):  # 0.91.0 (Fen 261217): what each of Interface's carets does
                    about = QLabel(panel.about(row))
                    about.setWordWrap(True)
                    about.setObjectName(f"ridge_{row.replace(':', '_')}")
                    bl.addWidget(about)
                elif row == "structure_outline":  # 0.91.0 (Fen 261217): on by default, kept with the project
                    out = QCheckBox(panel.LABELS["structure_outline"])
                    out.setObjectName("ridge_structure_outline")
                    out.setChecked(True)
                    out.setToolTip(panel.TIPS["structure_outline"])
                    out.toggled.connect(self.set_structure_outline)
                    self.structure_outline_box = out
                    bl.addWidget(out)
                elif row == "structure_labels":  # 0.71.0 (Fen 261215): above the list, kept with the project
                    lab = QCheckBox(panel.LABELS["structure_labels"])
                    lab.setObjectName("ridge_structure_labels")
                    lab.setChecked(False)
                    lab.setToolTip(panel.TIPS["structure_labels"])
                    lab.toggled.connect(self.set_structure_labels)
                    self.structure_labels_box = lab
                    bl.addWidget(lab)
                elif row == "buildings":
                    self.lists["buildings"] = RidgeList(_Buildings(self), checks=False, move=False, key="buildings")
                    bl.addWidget(self.lists["buildings"])
                elif row == "scan_bring":
                    hl = QHBoxLayout()
                    self.scan_btns = {}
                    # (0.105.39, Fen 261223: "before the bring in trees and buildings ... a bring in all button")
                    for what, key in (("all", "scan_all"), ("trees", "scan_trees"),
                                      ("buildings", "scan_buildings_bring")):  # fmt: skip
                        b = QPushButton(panel.LABELS[key])
                        b.setObjectName(f"ridge_{key}")
                        b.setToolTip(panel.TIPS[key])
                        b.clicked.connect(lambda _=False, w=what: self.bring_in_scan(w))
                        self.scan_btns[what] = b
                        hl.addWidget(b)
                    bl.addLayout(hl)
                elif row == "scan_manage":  # 0.102.0 (Fen 261220): again, remove what came in, let go of the file
                    hl = QHBoxLayout()
                    for key, fn in (("scan_again", self.bring_in_scan_again), ("scan_remove", self.remove_scan_all),
                                    ("scan_forget", self.forget_scan_file)):  # fmt: skip
                        b = QPushButton(panel.LABELS[key])
                        b.setObjectName(f"ridge_{key}")
                        b.setToolTip(panel.TIPS[key])
                        b.clicked.connect(lambda _=False, f=fn: f())
                        self.scan_btns[key] = b
                        hl.addWidget(b)
                    bl.addLayout(hl)
                elif row == "scan_check":
                    from qgis.gui import QgsCollapsibleGroupBox

                    cb = QgsCollapsibleGroupBox(panel.LABELS["scan_check"])
                    cb.setObjectName("ridge_scan_check_box")
                    cb.setToolTip(panel.TIPS["scan_check"])
                    cl = QVBoxLayout(cb)
                    self.scan_check = QLabel(panel.LABELS["scan_none_to_check"])
                    self.scan_check.setObjectName("ridge_scan_check")
                    self.scan_check.setWordWrap(True)
                    self.scan_check.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    cl.addWidget(self.scan_check)
                    cb.setCollapsed(True)
                    bl.addWidget(cb)
                elif row == "habitat":  # 0.47 (Fen 261210): the habitat pattern, worked out on asking
                    self.lists["habitat"] = RidgeList(_Habitat(self), checks=False, move=False, add=False,
                                                      remove=False, key="habitat")  # fmt: skip
                    bl.addWidget(self.lists["habitat"])
                elif row == "slot:clearing_labels":
                    # 0.105.48 (Fen 261224: "a toggle for clearing labels ... at the top of the clearing panel")
                    chk = QCheckBox(panel.LABELS["clearing_labels"])
                    chk.setObjectName("ridge_clearing_labels")
                    chk.setToolTip(panel.TIPS["clearing_labels"])
                    chk.setChecked(True)
                    chk.toggled.connect(self.set_clearing_labels)
                    self.clearing_labels = chk
                    bl.addWidget(chk)
                elif row == "clearing":  # 0.31 (Fen 261205): areas cleared at a phase
                    # (0.105.17: its arrows, the order they clear in; each row's eye)
                    self.lists["clearing"] = RidgeList(_Clearings(self), checks=True, move=True, key="clearing")
                    bl.addWidget(self.lists["clearing"])
                elif row == "hardscape_merge":  # 0.46 (Fen 261210): Merge where they meet, within a distance
                    bl.addWidget(self._hardscape_merge_row())
                elif row == "hardscape_faces":  # 0.78.0: flat faces or triangles
                    from .panel_qt import choice_box
                    from .ridge_core import hardscape as _hs

                    self.faces_combo = choice_box(_hs.FACES)
                    self.faces_combo.setObjectName("ridge_hardscape_faces")
                    self.faces_combo.setToolTip(panel.TIPS["hardscape_faces"])
                    self.faces_combo.activated.connect(lambda _i: self._hardscape_setting("faces"))
                    form = QFormLayout()
                    lab = QLabel(panel.LABELS["hardscape_faces"])
                    lab.setToolTip(panel.TIPS["hardscape_faces"])
                    form.addRow(lab, self.faces_combo)
                    bl.addLayout(form)
                elif row == "panel_tolerance":  # 0.78.0, in inches
                    from qgis.PyQt.QtWidgets import QDoubleSpinBox

                    self.panel_tol_spin = QDoubleSpinBox()
                    self.panel_tol_spin.setObjectName("ridge_panel_tolerance")
                    self.panel_tol_spin.setRange(0.01, 12.0)
                    self.panel_tol_spin.setDecimals(2)
                    self.panel_tol_spin.setSingleStep(0.05)
                    self.panel_tol_spin.setSuffix(" in")
                    self.panel_tol_spin.setKeyboardTracking(False)
                    self.panel_tol_spin.setToolTip(panel.TIPS["panel_tolerance"])
                    self.panel_tol_spin.valueChanged.connect(lambda _v: self._hardscape_setting("tolerance"))
                    form = QFormLayout()
                    lab = QLabel(panel.LABELS["panel_tolerance"])
                    lab.setToolTip(panel.TIPS["panel_tolerance"])
                    form.addRow(lab, self.panel_tol_spin)
                    bl.addLayout(form)
                elif row == "hardscape":  # 0.12 (Fen 261123)
                    self.lists["hardscape"] = RidgeList(_Hardscape(self), checks=False, key="hardscape")
                    bl.addWidget(self.lists["hardscape"])
                    # 0.31 (Fen 261205: "Advanced below the assemblies"): the picked hardscape's Advanced last
                    from qgis.PyQt.QtWidgets import QWidget as _QW

                    holder = _QW()
                    self.lists["hardscape"].advanced_holder = QVBoxLayout(holder)
                    self.lists["hardscape"].advanced_holder.setContentsMargins(0, 0, 0, 0)
                    bl.addWidget(holder)
                elif row == "cutfill":
                    # RDG request 0.8.5: sub-sections, each with a caret; 0.22 (Fen 261203): each one's
                    # checkbox between its caret and its name
                    sub = self._checked_box(
                        "cutfill_section",
                        "cutfill",
                        lambda on: self._show_layers(("terrain:cutfill", "terrain:cutfill_outline"), on),
                        collapsed=False,
                    )
                    sub.setChecked(False)
                    self.cutfill_check = sub  # (a group box checks and unchecks like a checkbox)
                    sl = QVBoxLayout(sub)
                    r = QHBoxLayout()
                    lab = QLabel(panel.LABELS["cutfill_against"])
                    lab.setToolTip(panel.TIPS["cutfill_against"])
                    r.addWidget(lab)
                    self.against_combo = QComboBox()
                    self.against_combo.setToolTip(panel.TIPS["cutfill_against"])
                    self.against_combo.activated.connect(self._against_chosen)
                    r.addWidget(self.against_combo, 1)
                    sl.addLayout(r)
                    t = QHBoxLayout()
                    tl = QLabel(panel.LABELS["cutfill_threshold"])
                    tl.setToolTip(panel.TIPS["cutfill_threshold"])
                    t.addWidget(tl)
                    self.threshold_spin = QDoubleSpinBox()
                    self.threshold_spin.setDecimals(2)
                    self.threshold_spin.setRange(0.01, 1000.0)
                    self.threshold_spin.setSingleStep(0.25)
                    self.threshold_spin.setKeyboardTracking(False)
                    self.threshold_spin.setToolTip(panel.TIPS["cutfill_threshold"])
                    self.threshold_spin.valueChanged.connect(self._threshold_changed)
                    t.addWidget(self.threshold_spin, 1)
                    self.threshold_units = QComboBox()
                    self.threshold_units.setToolTip(panel.TIPS["cutfill_units"])
                    self.threshold_units.activated.connect(lambda _i: self._show_threshold())
                    t.addWidget(self.threshold_units)
                    sl.addLayout(t)
                    sl.addWidget(self.earthworks_label)
                    sub.setCollapsed(True)  # (0.67.0, Fen 261215: closed until opened, as the others)
                    bl.addWidget(sub)
                    self.cutfill_box = sub
                elif row == "new_contours":  # the contours that changed (0.18.6, Fen 261130)
                    bl.addWidget(self._new_contours_box())
                elif row == "balance":  # Balance Cut and Fill Volumes, its own sub-section (0.22, Fen 261203)
                    sub = QgsCollapsibleGroupBox(panel.LABELS["balance_section"])
                    sub.setObjectName("ridge_section_balance")
                    sub.setSaveCollapsedState(False)  # (QGIS would restore it from its settings)
                    sub.setToolTip(panel.TIPS["balance_within"])
                    sub.setCollapsed(True)
                    self.balance_lay = QVBoxLayout(sub)
                    self.balance_box = sub
                    bl.addWidget(sub)
                    self._fill_balance(None)
                elif row == "slope":  # Slope Analysis (0.18.7, Fen 261201)
                    sub = self._checked_box("slope", "slope_on", self.set_slope)
                    sub.setChecked(False)
                    sl = QVBoxLayout(sub)
                    self.slope_box = sub
                    self.lists["slope_breaks"] = RidgeList(_SlopeBreaks(self), checks=False, key="slope_breaks")
                    sl.addWidget(self.lists["slope_breaks"])
                    bl.addWidget(sub)
                elif row == "wetness":  # Wetness Index (0.66.0, Fen 261215)
                    bl.addWidget(self._wetness_box())
                elif row == "xsections":  # 0.34 (Fen 261207): the project's cross-sections, in Terrain Operations
                    self.lists["xsections"] = RidgeList(_XSections(self), checks=False, move=False, key="xsections")
                    bl.addWidget(self.lists["xsections"])
                elif row == "seasons":  # 0.95.0 (Fen 261218): Bio › Seasons (snow), the standard list
                    self.lists["seasons"] = RidgeList(_Kept(self, "seasons"), checks=False, move=False,
                                                      key="seasons")  # fmt: skip
                    bl.addWidget(self.lists["seasons"])
                elif row == "vehicles":  # 0.105.29 (Fen 261222): Lib › Vehicles, the standard list
                    self.lists["vehicles"] = RidgeList(_Kept(self, "vehicles"), checks=False, move=False,
                                                       key="vehicles")  # fmt: skip
                    bl.addWidget(self.lists["vehicles"])
                elif row == "textures":  # 0.95.0 (Fen 261218): Lib › Textures, the standard list
                    self.lists["textures"] = RidgeList(_Ponds(self, "textures"), checks=False, move=False,
                                                       key="textures")  # fmt: skip
                    bl.addWidget(self.lists["textures"])
                elif row == "water_show":  # 0.97.0 (Fen 261219): Water from: the whole site, or the drawn ponds
                    self._water_show_row(bl)
                elif row == "wind_studies":  # 0.103.0 (Fen 261220): Geo › Wind, the standard list
                    self.lists["wind_studies"] = RidgeList(_WindStudies(self), checks=False, move=False,
                                                           key="wind_studies")  # fmt: skip
                    bl.addWidget(self.lists["wind_studies"])
                elif row == "ponds":  # 0.95.0 (Fen 261218): Geo › Water, the standard list
                    self.lists["ponds"] = RidgeList(_Ponds(self), checks=False, move=False, key="ponds")
                    bl.addWidget(self.lists["ponds"])
                    self.lists["ponds"].setVisible(self._water_show_now() == "drawn")
                elif row == "plans":  # 0.71.0 (Fen 261215): Plans, the standard list
                    self.lists["plans"] = RidgeList(_Kept(self, "plans"), checks=True, move=False, key="plans")
                    bl.addWidget(self.lists["plans"])
                elif row == "work_areas":  # 0.43 (Fen 261209); 0.44 (Fen 261210): a list, one used at a time
                    self.lists["work_areas"] = RidgeList(_WorkAreas(self), checks=True, move=False, key="work_areas")
                    bl.addWidget(self.lists["work_areas"])
                    self.work_area_label = OneLine("")
                    self.work_area_label.setObjectName("ridge_work_area_said")
                    bl.addWidget(self.work_area_label)
                elif row == "spots":  # 0.45 (Fen 261210): Labels › Spot elevations
                    self.lists["spots"] = RidgeList(_Spots(self), checks=False, move=False, key="spots")
                    bl.addWidget(self.lists["spots"])
                elif row in ("dimensions", "leaders"):  # 0.105.36 (Fen 261223): Views › Dimensions, Leaders
                    prov = _Dimensions(self) if row == "dimensions" else _Leaders(self)
                    self.lists[row] = RidgeList(prov, checks=False, move=False, key=row)
                    bl.addWidget(self.lists[row])
                elif row == "sections":  # 0.26 (Fen 261204): section lines
                    self.lists["sections"] = RidgeList(_Sections(self), checks=False, move=False, key="sections")
                    bl.addWidget(self.lists["sections"])
                elif row == "analyses":  # Cut and Fill by Elevation: its own, beside the others (0.23.1, Fen 261203)
                    sub = self._checked_box("analyses_section", "analyses_on", self.set_analyses_on)
                    sub.setChecked(False)  # (0.38, Fen 261208: off until asked for, as in Blender)
                    _usable(sub)
                    self.analyses_on_box = sub  # (0.18.7, Fen 261201)
                    sl = QVBoxLayout(sub)
                    self.lists["analyses"] = RidgeList(_Analyses(self), checks=False, key="analyses")
                    sl.addWidget(self.lists["analyses"])
                    bl.addWidget(sub)
                    self.analyses_box = sub
                elif row == "plant_view":  # Show plant labels, above the list (Fen 261125; a checkbox 261201)
                    lab = QCheckBox(panel.LABELS["plant_labels"])
                    lab.setObjectName("ridge_plant_labels")
                    lab.setChecked(False)  # off at first (Fen 261203)
                    lab.setToolTip(panel.TIPS["plant_labels"])
                    lab.toggled.connect(self.set_plant_labels)
                    self.plant_labels_button = lab
                    bl.addWidget(lab)
                    can = QCheckBox(panel.LABELS["canopy_outline"])  # (0.105.26, Fen 261222)
                    can.setObjectName("ridge_canopy_outline")
                    can.setChecked(False)
                    can.setToolTip(panel.TIPS["canopy_outline"])
                    can.toggled.connect(self.set_canopy_outline)
                    self.canopy_outline_button = can
                    bl.addWidget(can)
                    # 0.105.22 (Fen 261222: "a universal opacity setting ... from 0 to 100"): the plant layers' own
                    from qgis.PyQt.QtWidgets import QSpinBox

                    op_row = QHBoxLayout()
                    op_row.addWidget(QLabel(panel.LABELS["plant_opacity"]))
                    op = QSpinBox()
                    op.setObjectName("ridge_plant_opacity")
                    op.setRange(0, 100)
                    op.setSuffix(" %")
                    op.setValue(100)
                    op.setToolTip(panel.TIPS["plant_opacity"])
                    op.valueChanged.connect(self.set_plant_opacity)
                    self.plant_opacity_box = op
                    op_row.addWidget(op)
                    bl.addLayout(op_row)
                elif row == "plant_filter":  # Find, Type, Show: above the list (0.23, Fen 261203)
                    self.plant_filter_layout = QVBoxLayout()
                    self.plant_filter_layout.setContentsMargins(0, 0, 0, 0)
                    self.plant_filter_form = None
                    bl.addLayout(self.plant_filter_layout)
                elif row == "plants":  # Type ▸ Species ▸ Plant (0.23): no ▲ ▼, its order is the tree's
                    self.lists["plants"] = RidgeList(_Plants(self), move=False, checks=False, key="plants")
                    bl.addWidget(self.lists["plants"])
                elif row == "office_library":  # RDG's plant library on the shared drive (0.23, Fen 261203)
                    from qgis.gui import QgsCollapsibleGroupBox

                    ol = QgsCollapsibleGroupBox(panel.LABELS["office_library"])
                    ol.setObjectName("ridge_office_library")
                    ol.setSaveCollapsedState(False)
                    ol.setToolTip(panel.TIPS["office_library"])
                    ol.setCollapsed(True)
                    self.office_layout = QVBoxLayout(ol)
                    self.office_form = None
                    bl.addWidget(ol)
                elif row == "timeline":  # the plants over the years and the seasons (0.18.6; its own section 0.18.7)
                    bl.addWidget(self._timeline_box(section=True))
                elif row == "plant_library":  # the picked plant's name and type (0.18.6, Fen 261130)
                    from qgis.gui import QgsCollapsibleGroupBox

                    # (0.105.23, Fen 261222: "the name and type should be at the top of the options under the list,
                    # and not inside 'plant visualization'": a form of their own above its caret)
                    self.library_top_layout = QVBoxLayout()
                    self.library_top_form = None
                    bl.addLayout(self.library_top_layout)
                    lib = QgsCollapsibleGroupBox(panel.LABELS["plant_library"])
                    lib.setToolTip(panel.TIPS["plant_library"])
                    lib.setCollapsed(True)
                    self.library_layout = QVBoxLayout(lib)
                    self.library_form = None
                    bl.addWidget(lib)
                elif row == "plants_advanced":  # Update as you change them (Fen 261130), one setting for both
                    from qgis.gui import QgsCollapsibleGroupBox

                    adv = QgsCollapsibleGroupBox(panel.LABELS["plants_advanced"])
                    adv.setCollapsed(True)
                    al = QVBoxLayout(adv)
                    live = QCheckBox(panel.LABELS["plants_live"])
                    live.setToolTip(panel.TIPS["plants_live"])
                    live.setChecked(True)
                    live.toggled.connect(self.set_plants_live)
                    al.addWidget(live)
                    if sec.key == "planting":  # 0.83.0 (Fen 261217: "The land fx import and export buttons should be
                        # under advanced")
                        lfx = QHBoxLayout()
                        for lk, act in (("landfx_import", "import_template"), ("landfx_export", "export_landfx")):
                            lfx.addWidget(self._button(panel.LABELS[lk],
                                                       lambda _c=False, a=act: self.lists["plants"].provider.action(
                                                           None, a), panel.TIPS[lk]))  # fmt: skip
                        al.addLayout(lfx)
                    self.plants_live_boxes = [*getattr(self, "plants_live_boxes", []), live]
                    bl.addWidget(adv)
                elif row == "plants_lib_advanced":  # 0.81.0 (Fen 261217): Lib › Plants' Advanced, the defaults
                    from qgis.gui import QgsCollapsibleGroupBox

                    adv = QgsCollapsibleGroupBox(panel.LABELS["plants_lib_advanced"])
                    adv.setObjectName("ridge_plants_lib_advanced")
                    adv.setToolTip(panel.TIPS["plants_lib_advanced"])
                    adv.setCollapsed(True)
                    al = QVBoxLayout(adv)
                    self.defaults_layout = al  # each plant type's defaults (0.18.6, Fen 261130)
                    self.defaults_form = None
                    self.defaults_kind = "Tree"
                    # 0.25 (Fen 261204): every species its own values near these defaults, for testing
                    al.addWidget(self._button(panel.LABELS["vary_values"], self.vary_plant_values,
                                              panel.TIPS["vary_values"]))  # fmt: skip
                    bl.addWidget(adv)
                elif row == "planting_areas":  # 0.14 (Fen 261123)
                    self.lists["planting_areas"] = RidgeList(_PlantingAreas(self), checks=False, key="planting_areas")
                    bl.addWidget(self.lists["planting_areas"])
                elif row == "objects":
                    # 0.58.0 (Fen 261213): "Above the list under Entourage, there should be a check box toggle
                    # defaulting off called 'Show labels'"
                    self.objects_labels_box = QCheckBox(panel.LABELS["objects_labels"])
                    self.objects_labels_box.setToolTip(panel.TIPS["objects_labels"])
                    self.objects_labels_box.toggled.connect(self.set_objects_labels)
                    bl.addWidget(self.objects_labels_box)
                    self.lists["objects"] = RidgeList(_Objects(self), checks=False, key="objects")
                    bl.addWidget(self.lists["objects"])
                elif row == "context":  # under its own caret, "QGIS", as the drawings under "CAD" (Fen 261202)
                    box1 = QgsCollapsibleGroupBox(panel.LABELS["context_list"])
                    box1.setObjectName("ridge_section_context")
                    b1 = QVBoxLayout(box1)
                    b1.setContentsMargins(2, 2, 2, 2)
                    self.lists["context"] = RidgeList(_Context(self), key="context")
                    b1.addWidget(self.lists["context"])
                    bl.addWidget(box1)
                elif row == "slot:rasters":  # 0.105.28 (Fen 261222): QGIS's raster layers, draped on the ground
                    box3 = QgsCollapsibleGroupBox(panel.LABELS["rasters"])
                    box3.setObjectName("ridge_section_rasters")
                    box3.setToolTip(panel.TIPS["rasters"])
                    box3.setCollapsed(True)
                    b3 = QVBoxLayout(box3)
                    b3.setContentsMargins(2, 2, 2, 2)
                    self.rasters_box = QWidget()
                    self.rasters_box.setObjectName("ridge_rasters")
                    QVBoxLayout(self.rasters_box).setContentsMargins(0, 0, 0, 0)
                    b3.addWidget(self.rasters_box)
                    up = QPushButton(panel.LABELS["rasters_update"])
                    up.setObjectName("ridge_rasters_update")
                    up.setToolTip(panel.TIPS["rasters_update"])
                    up.clicked.connect(lambda *_a: self.update_rasters())
                    b3.addWidget(up)
                    bl.addWidget(box3)
                elif row == "cad":  # linked drawings, under their own caret (0.19, Fen 261201)
                    box2 = QgsCollapsibleGroupBox(panel.LABELS["cad"])
                    box2.setObjectName("ridge_section_cad")
                    b2 = QVBoxLayout(box2)
                    b2.setContentsMargins(2, 2, 2, 2)
                    self.lists["cad"] = RidgeList(_Cad(self), checks=False, key="cad")
                    b2.addWidget(self.lists["cad"])
                    self.cad_note = QLabel("")
                    self.cad_note.setWordWrap(True)
                    b2.addWidget(self.cad_note)
                    bl.addWidget(box2)
                elif row in panel.READOUT_SWITCHES:  # the HUD (0.28, Fen 261205): what it writes
                    cb = QCheckBox(panel.LABELS[row])
                    cb.setObjectName(f"ridge_{row}")
                    cb.setToolTip(panel.TIPS[row])
                    cb.setChecked(True)
                    cb.toggled.connect(lambda on, k=row: self.set_readout_option(k, on))
                    bl.addWidget(cb)
                elif row == "readout_level":
                    self.readout_level = QComboBox()
                    self.readout_level.setObjectName("ridge_readout_level")
                    self.readout_level.setToolTip(panel.TIPS[row])
                    for k, label in panel.readout_levels():
                        self.readout_level.addItem(label, k)
                    self.readout_level.setCurrentIndex(1)  # typical
                    self.readout_level.currentIndexChanged.connect(
                        lambda _i: self.set_readout_option("readout_level", self.readout_level.currentData())
                    )
                    rf = QFormLayout()
                    rf.addRow(panel.LABELS[row], self.readout_level)
                    bl.addLayout(rf)
                elif row in ("readout_text_size", "readout_opacity"):  # 0.29 (Fen 261205): to play with
                    from qgis.PyQt.QtWidgets import QDoubleSpinBox

                    sp = QDoubleSpinBox()
                    sp.setObjectName(f"ridge_{row}")
                    sp.setToolTip(panel.TIPS[row])
                    if row == "readout_text_size":
                        sp.setRange(6.0, 48.0)
                        sp.setDecimals(0)
                        sp.setValue(12.0)
                    else:
                        sp.setRange(0.0, 1.0)
                        sp.setSingleStep(0.05)
                        sp.setValue(0.72)
                    sp.valueChanged.connect(lambda v, k=row: self.set_readout_option(k, float(v)))
                    setattr(self, row, sp)
                    rf = QFormLayout()
                    rf.addRow(panel.LABELS[row], sp)
                    bl.addLayout(rf)
                elif row == "readout_background":
                    from qgis.gui import QgsColorButton
                    from qgis.PyQt.QtGui import QColor

                    cbn = QgsColorButton()
                    cbn.setObjectName("ridge_readout_background")
                    cbn.setToolTip(panel.TIPS[row])
                    cbn.setColor(QColor(20, 20, 20))
                    cbn.colorChanged.connect(
                        lambda c: self.set_readout_option("readout_background", (c.redF(), c.greenF(), c.blueF()))
                    )
                    self.readout_background = cbn
                    rf = QFormLayout()
                    rf.addRow(panel.LABELS[row], cbn)
                    bl.addLayout(rf)
                elif row == "readout_notes":  # what the table leaves out (said here, not in the view)
                    self.readout_notes = QLabel("")
                    self.readout_notes.setWordWrap(True)
                    self.readout_notes.setObjectName("ridge_readout_notes")
                    self.readout_notes.hide()
                    bl.addWidget(self.readout_notes)
                elif row == "popup":  # the pop-up menu (the click tool): its switch and its hotkey
                    from qgis.gui import QgsCollapsibleGroupBox

                    pb = QgsCollapsibleGroupBox(panel.LABELS["popup"])
                    pb.setObjectName("ridge_popup")
                    pb.setSaveCollapsedState(False)
                    pb.setToolTip(panel.TIPS["popup"])
                    pl = QVBoxLayout(pb)
                    self.popup_check = QCheckBox(panel.LABELS["popup_on"])
                    self.popup_check.setObjectName("ridge_popup_on")
                    self.popup_check.setToolTip(panel.TIPS["popup_on"])
                    self.popup_check.toggled.connect(self._popup_toggled)
                    if getattr(self, "hud_btn", None) is not None:  # (the toolbar's button and this: one switch)
                        self.hud_btn.toggled.connect(self.popup_check.setChecked)
                    pl.addWidget(self.popup_check)
                    pl.addWidget(QLabel(panel.popup_key_text()))
                    pb.setCollapsed(True)
                    bl.addWidget(pb)
                elif row == "readout_source":
                    src = QLabel(panel.readout_source())
                    src.setWordWrap(True)
                    src.setObjectName("ridge_readout_source")
                    bl.addWidget(src)
                elif row == "team_people":  # who else has it open, what people did (0.21, Fen 261202)
                    self.team_label = QLabel("")
                    self.team_label.setObjectName("ridge_team_people")
                    self.team_label.setWordWrap(True)
                    bl.addWidget(self.team_label)
                elif row == "your_name":
                    from qgis.PyQt.QtWidgets import QLineEdit

                    from .ridge_core import team as _team

                    self.name_edit = QLineEdit(_team.my_name())
                    self.name_edit.setObjectName("ridge_your_name")
                    self.name_edit.setToolTip(panel.TIPS["your_name"])
                    self.name_edit.editingFinished.connect(self._name_changed)
                    nf = QFormLayout()
                    nf.addRow(panel.LABELS["your_name"], self.name_edit)
                    bl.addLayout(nf)
                elif row == "firm_fields":  # 0.104.2 (Fen 261220): the firm and the author, into every IFC saved
                    from .ridge_core import firm as _firm

                    ff = QFormLayout()
                    now = _firm.get()
                    self.firm_edits = {}
                    for key, label, tip in panel.FIRM_ROWS:
                        ed = QLineEdit(now.get(key, ""))
                        ed.setObjectName(f"ridge_firm_{key}")
                        ed.setToolTip(tip)
                        if key == "Author":
                            ed.setPlaceholderText(_firm.author())
                        ed.editingFinished.connect(lambda k=key: self._firm_changed(k))
                        self.firm_edits[key] = ed
                        ff.addRow(label, ed)
                    bl.addLayout(ff)
                elif row == "conflicts":
                    box3 = QgsCollapsibleGroupBox(panel.LABELS["conflicts"])
                    box3.setObjectName("ridge_section_conflicts")
                    b3 = QVBoxLayout(box3)
                    b3.setContentsMargins(2, 2, 2, 2)
                    self.lists["conflicts"] = RidgeList(_Conflicts(self), checks=False, key="conflicts")
                    b3.addWidget(self.lists["conflicts"])
                    bl.addWidget(box3)
                elif row == "version":
                    ver = QLabel(panel.version_text())
                    ver.setObjectName("ridge_version")
                    bl.addWidget(ver)
                    from .ridge_core import updates

                    chk = QCheckBox(panel.LABELS["check_updates"])  # (0.105.24: kept on this computer)
                    chk.setObjectName("ridge_check_updates")
                    chk.setToolTip(panel.TIPS["check_updates"])
                    chk.setChecked(updates.enabled())
                    chk.toggled.connect(lambda on: (updates.set_enabled(bool(on)), self.show_update()))
                    bl.addWidget(chk)
                elif row == "slot:draw_order_follow":
                    # 0.105.48 (Fen 261224: "in QGIS, could there be a toggle to just have the QGIS layer order
                    # drive the draw order"): kept with the QGIS project
                    chk = QCheckBox(panel.LABELS["draw_order_follow"])
                    chk.setObjectName("ridge_draw_order_follow")
                    chk.setToolTip(panel.TIPS["draw_order_follow"])
                    chk.toggled.connect(self.set_draw_order_follow)
                    self.draw_order_follow = chk
                    bl.addWidget(chk)
                elif row == "draw_order":  # 0.105.26 (Fen 261222); 0.105.48: the standard list, its arrows only
                    self.lists["draw_order"] = RidgeList(_DrawOrder(self), add=False, remove=False, checks=False,
                                                         move=True, key="draw_order")  # fmt: skip
                    bl.addWidget(self.lists["draw_order"])
                elif row == "slot:settings":
                    bl.addWidget(self.settings_box)
                elif row in ("slot:line_style", "slot:section_cut_plants", "slot:section_fill_plants"):
                    pass  # (Blender's: QGIS draws each layer as styled, and no plants in a section)
                elif row == "line_weights":  # 0.33 (Fen 261206): each kind of line's weight, mm (the linework hub)
                    from qgis.PyQt.QtWidgets import QDoubleSpinBox, QGridLayout

                    grid = QGridLayout()
                    self.line_weight_boxes = {}
                    for r_, (key, label, mm) in enumerate(panel.line_weight_rows(self.session.project
                                                                                 if self.session else None, "mm")
                                                          or [(k.key, k.label, k.mm) for k in _kinds()]):  # fmt: skip
                        cap = QLabel(label)
                        grid.addWidget(cap, r_, 0)
                        spin = QDoubleSpinBox()
                        spin.setObjectName(f"ridge_line_weight_{key}")
                        spin.setDecimals(2)
                        spin.setRange(0.05, 5.0)
                        spin.setSingleStep(0.05)
                        spin.setSuffix(" mm")
                        spin.setValue(float(mm))
                        spin.setToolTip(panel.TIPS["line_weights"])
                        spin.editingFinished.connect(lambda k=key, b=spin: self.set_line_weight(k, b.value()))
                        grid.addWidget(spin, r_, 1)
                        self.line_weight_boxes[key] = spin
                    bl.addLayout(grid)
                elif row == "cad_export":  # 0.56: Exports' first caret (its rows were made with General's)
                    bl.addWidget(self.cad_export_box)
                elif row == "ar":  # 0.26 (Fen 261204): the design for augmented reality on site; 0.56: in Exports
                    ar = QgsCollapsibleGroupBox(panel.EXPORT_CARETS["ar"])
                    ar.setToolTip(panel.LABELS["ar"])
                    ar.setObjectName("ridge_section_ar")
                    ar.setSaveCollapsedState(False)
                    al = QVBoxLayout(ar)
                    al.addWidget(self._button(panel.LABELS["ar_ifc"], self.export_ar_ifc, panel.TIPS["ar_ifc"]))
                    for text in (panel.LABELS["ar_apps"], panel.LABELS["ar_usdz_from_blender"]):
                        note = QLabel(text)
                        note.setWordWrap(True)
                        al.addWidget(note)
                    ar.setCollapsed(True)
                    bl.addWidget(ar)
                elif row == "ifc_import":  # 0.94.0 (Fen 261218): General › Import › IFC, closed at first
                    ifc_box = QgsCollapsibleGroupBox(panel.IMPORT_CARETS["ifc_import"])
                    ifc_box.setObjectName("ridge_section_ifc_import")
                    ifc_box.setSaveCollapsedState(False)
                    il = QVBoxLayout(ifc_box)
                    self.ifc_import_btn = self._button(panel.LABELS["ifc_import"], self.import_ifc,
                                                       panel.TIPS["ifc_import"])  # fmt: skip
                    il.addWidget(self.ifc_import_btn)
                    self.ifc_import_said = QLabel("")
                    self.ifc_import_said.setWordWrap(True)
                    self.ifc_import_said.setObjectName("ridge_ifc_import_said")
                    il.addWidget(self.ifc_import_said)
                    ifc_box.setCollapsed(True)
                    bl.addWidget(ifc_box)
                elif row == "crop_project":  # 0.100.0 (Fen 261220): the project cropped into a new file
                    bl.addWidget(self._button(panel.LABELS["crop_project"], self.crop_project,
                                              panel.TIPS["crop_project"]))  # fmt: skip
                elif row == "scan_area":  # 0.100.0 (Ridge Points' reply, 261220): its Boundary
                    bl.addWidget(self._button(panel.LABELS["scan_area"], self.export_scan_area,
                                              panel.TIPS["scan_area"]))  # fmt: skip
                elif row == "testing":  # believable plant values, for testing (0.22, Fen 261203)
                    test = QgsCollapsibleGroupBox(panel.LABELS["testing"])
                    test.setObjectName("ridge_section_testing")
                    test.setSaveCollapsedState(False)  # (QGIS would restore it from its settings)
                    tl = QVBoxLayout(test)
                    tl.addWidget(self._button(panel.LABELS["test_values"], self.assign_test_values,
                                              panel.TIPS["test_values"]))  # fmt: skip
                    test.setCollapsed(True)
                    bl.addWidget(test)
                elif row == "diagnostics":
                    bl.addWidget(
                        self._button(
                            panel.LABELS["copy_diagnostics"], self.copy_diagnostics, panel.TIPS["copy_diagnostics"]
                        )
                    )
                    bl.addWidget(self.logview)
            box.setCollapsed(sec.key not in ("terrain", "operations"))  # both open at first
            if sec.parent:  # a sub-section at the bottom of its section (Working Together in General: 0.22)
                self.sections[sec.parent].layout().addWidget(box)
                if sec.key == "readout":  # its checkbox on the title line, with the caret (0.28, Fen 261205)
                    box.setObjectName("ridge_section_readout")
                    box.setToolTip(panel.TIPS["readout_on"])
                    box.setCheckable(True)
                    box.setChecked(False)
                    box.toggled.connect(self.set_readout)
                self.sections[sec.key] = box
                continue
            box.collapsedStateChanged.connect(lambda collapsed, k=sec.key: self._accordion(k, collapsed))
            lay.addWidget(box)
            if sec.key == "terrain":  # its rows' labels one width, their inputs in a row (0.29, Fen 261205)
                self.align_terrain_labels()
            self.sections[sec.key] = box
        for b in getattr(self, "_checked_boxes", []):  # (contents added while it was off: usable too)
            _usable(b)
        self.show_tab()

    # ---------- New Contours (0.18.6, Fen 261130)

    _terrain_labels: list = []  # Terrain's row labels, made one width (0.29, Fen 261205)

    def align_terrain_labels(self):
        """Terrain's rows from the contour labels to Contours Overlay: labels one width, inputs in a row."""
        labels = [x for x in self._terrain_labels if x is not None]
        if labels:
            w = max(x.sizeHint().width() for x in labels)
            for x in labels:
                x.setFixedWidth(w)

    def set_contour_row(self, name, shown=None, every=None, labels=None, outside=None):
        """A Major or Minor contour row changed (0.31). The minor's interval is the contours' own: it
        applies when terrain is next shown (Refresh)."""
        from qgis.PyQt.QtCore import QSettings

        from . import contours

        s = self.session
        if name == "minor" and every is not None:
            QSettings().setValue(contours.SETTING, float(every))
            if hasattr(self, "contour_step"):
                self.contour_step.blockSignals(True)
                self.contour_step.setValue(float(every))
                self.contour_step.blockSignals(False)
            self.result("INFO", "The new contour interval applies the next time terrain is shown: Refresh")
            every = None
        if s is None or s.project is None:
            return
        s.contours.set_contours(name, shown=shown, every=every, labels=labels, outside=outside)
        if shown is not None:
            which = self.show_combo.currentData() if hasattr(self, "show_combo") else "finished"
            self._show_layers((f"contours:{which}",), bool(s.contours.contours_major or s.contours.contours_minor))
        s.apply_contour_extent()

    def set_contour_labels(self, major=None, minor=None, major_every=None, minor_every=None):
        """Terrain's Contour labels (0.18.8): the major and minor contours' labels, and how often (0.29)."""
        s = self.session
        if s is None or s.project is None:
            return
        s.contours.set_contour_labels(major=major, minor=minor, major_every=major_every, minor_every=minor_every)
        s.apply_contour_labels()

    def set_contours_overlay(self, which):
        """Contours Overlay (0.18.8): another terrain's contours over this one."""
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.contours.set_contours_overlay(which)
            s.load_contours_overlay()
        except Exception as e:
            self.result("ERROR", f"Contours Overlay: {e}")

    TERRAIN_ROLES = ("terrain:finished", "terrain:existing")

    def set_elevation(self, on):
        """Color by elevation on or off: the terrain layers at once (0.26)."""
        s = self.session
        if s is None or s.project is None:
            return
        s.elevation.elevation_on = bool(on)
        self.apply_elevation()
        if hasattr(self, "elevation_box"):
            self.elevation_box.setVisible(bool(on))
            if on:
                self.show_elevation_colours()

    def apply_elevation(self) -> bool:
        """The terrain layers as Color by elevation says: from the lowest ground among them to the
        highest (after they are loaded again too). Returns whether they are colored."""
        from . import styles
        from .ridge_core import elevation

        s = self.session
        layers = [lyr for lyr in (s.layer(r) for r in self.TERRAIN_ROLES) if lyr is not None]
        if not s.elevation.elevation_on:
            for lyr in layers:
                styles.style_terrain_plain(lyr)
            return False
        # 0.81.0 (Fen 261217: "color by elevation doesnt seem to be working"): from the ground on the property (with
        # the project area), not the surroundings: on Site A they ran from 300 to 405 m, the site 315 to 333,
        # all of it one color; beyond, the colors at the ends
        zr = styles.elevation_range(layers, self._site_extent()) or styles.elevation_range(layers)
        if zr is None:
            return False
        ramp = elevation.ramp(zr[0], zr[1], s.elevation.elevation_stops())
        for lyr in layers:
            styles.style_elevation(lyr, ramp)
        return True

    def set_show_boundaries(self, on):
        """Show boundaries (0.81.0): the outlines drawn, or taken away."""
        from . import zone_bounds

        zone_bounds.set_on(bool(on))
        s = self.session
        if s is not None and s.project is not None:
            try:
                zone_bounds.apply(s)
            except Exception as e:
                self._report(e)

    def _site_extent(self):
        """The property's (and the project area's) box in map coordinates, or None (0.81.0)."""
        from qgis.core import QgsRectangle

        from .ridge_core import zones

        s = self.session
        try:
            z = zones.get(s.project)
            parts = [g for g in (zones.property_area(z), z.get("project_area"), zones.fine_region(s.project))
                     if g is not None and not g.is_empty]  # fmt: skip
            if not parts:
                return None
            x0 = min(g.bounds[0] for g in parts)
            y0 = min(g.bounds[1] for g in parts)
            x1 = max(g.bounds[2] for g in parts)
            y1 = max(g.bounds[3] for g in parts)
            ax, ay = s.project.to_map_xy(x0, y0)
            bx, by = s.project.to_map_xy(x1, y1)
            return QgsRectangle(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        except Exception as e:  # never silently: the whole terrain's range
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the site's extent for Color by elevation")
            return None

    def show_elevation_colours(self):
        """The five colors as a form under Elevation colors, and Ridge's colors again."""
        from .panel_qt import add_to_box, options_form
        from .ridge_core import panel

        s = self.session
        lay = self.elevation_layout
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()

        def set_value(key, value):
            try:
                s.elevation.set_elevation_stop(int(key), value)
            except Exception as e:
                self.result("ERROR", str(e))
                return
            self.apply_elevation()

        self.elevation_form = options_form(panel.elevation_options(s.project), set_value)
        add_to_box(lay, self.elevation_form)

        def again():
            s.elevation.reset_elevation_stops()
            self.apply_elevation()
            self.show_elevation_colours()

        lay.addWidget(self._button(panel.LABELS["elevation_reset"], again, panel.TIPS["elevation_advanced"]))

    def refresh_contours_overlay(self):
        s = self.session
        if s is None or s.project is None or not hasattr(self, "overlay_combo"):
            return
        c = self.overlay_combo
        c.blockSignals(True)
        c.clear()
        for i, label in s.contours.contours_overlay_choices():
            c.addItem(label, i)
        c.setCurrentIndex(max(c.findData(s.contours.contours_overlay), 0))
        c.blockSignals(False)

    def set_analyses_on(self, on):
        """Cut and Fill Analysis By Elevation on or off (0.18.7, Fen 261201): its analyses shown and
        run again at each Refresh, or hidden."""
        from .analysis_layers import AnalysisLayers
        from .ridge_core.analysis import AnalysisDefinition

        s = self.session
        if s is None or s.project is None:
            return
        s.analyses.set_analyses_on(on)
        for d in AnalysisDefinition.all(s.project):
            AnalysisLayers(s, d).set_shown(bool(on) and not s.item_hidden("analyses", d.guid))

    def _wetness_box(self):
        """Wetness Index (0.66.0): on and off, the design storm, which index, Work it out, Export GeoTIFF…"""
        from qgis.PyQt.QtWidgets import QFormLayout

        from .ridge_core import panel, wetness

        box = self._checked_box("wetness", "wetness_on", self.set_wetness)
        box.setChecked(False)
        self.wetness_box = box
        form = QFormLayout(box)
        self.wet_storm = QComboBox()
        self.wet_storm.setObjectName("ridge_wetness_storm")
        for k, label, _d in wetness.STORMS:
            self.wet_storm.addItem(label, k)
        self.wet_storm.setToolTip(panel.TIPS["wetness_storm"])
        form.addRow(QLabel(panel.LABELS["wetness_storm"]), self.wet_storm)
        self.wet_depth = QDoubleSpinBox()
        self.wet_depth.setRange(0.1, 30.0)
        self.wet_depth.setDecimals(2)
        self.wet_depth.setSingleStep(0.25)
        self.wet_depth.setKeyboardTracking(False)
        self.wet_depth.setToolTip(panel.TIPS["wetness_depth"])
        form.addRow(QLabel(panel.LABELS["wetness_depth"] + " (in)"), self.wet_depth)
        self.wet_show = QComboBox()
        self.wet_show.setObjectName("ridge_wetness_show")
        for k, label in wetness.SHOW:
            self.wet_show.addItem(label, k)
        self.wet_show.setToolTip(panel.TIPS["wetness_show"])
        form.addRow(QLabel(panel.LABELS["wetness_show"]), self.wet_show)
        row = QHBoxLayout()
        self.wet_run = QPushButton(panel.LABELS["wetness_run"])
        self.wet_run.setObjectName("ridge_wetness_run")
        self.wet_run.setToolTip(panel.TIPS["wetness_run"])
        self.wet_run.clicked.connect(self.run_wetness)
        self.wet_export = QPushButton(panel.LABELS["wetness_export"])
        self.wet_export.setToolTip(panel.TIPS["wetness_export"])
        self.wet_export.clicked.connect(self.export_wetness)
        row.addWidget(self.wet_run)
        row.addWidget(self.wet_export)
        form.addRow(row)
        self.wet_said = OneLine("")
        self.wet_said.setObjectName("ridge_wetness_said")
        form.addRow(self.wet_said)
        self.wet_storm.currentIndexChanged.connect(lambda _i: self._wetness_set(storm=self.wet_storm.currentData()))
        self.wet_depth.valueChanged.connect(lambda v: self._wetness_set(depth_in=v))
        self.wet_show.currentIndexChanged.connect(lambda _i: self._wetness_set(show=self.wet_show.currentData()))
        self._fill_wetness()
        return box

    def _fill_wetness(self):
        """Its fields as the project has them, and what the last result says."""
        from .ridge_core import wetness

        s = self.session
        if getattr(self, "wet_storm", None) is None:
            return
        if s is None or s.project is None:
            self.wet_said.setText("")
            return
        st = wetness.settings(s.project)
        for w, v in ((self.wet_storm, st["storm"]), (self.wet_show, st["show"])):
            w.blockSignals(True)
            w.setCurrentIndex(max(w.findData(v), 0))
            w.blockSignals(False)
        self.wet_depth.blockSignals(True)
        self.wet_depth.setValue(float(wetness.storm_depth_in(s.project)))
        self.wet_depth.blockSignals(False)
        self.wet_depth.setEnabled(st["storm"] == "custom")
        self.wet_said.setText(s.wetness.wetness_status())

    def _wetness_set(self, **values):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.wetness.set_wetness(**values)
            s.step("Wetness Index")
            s.load_wetness()
        except Exception as e:
            self._report(e)
        self._fill_wetness()

    def set_wetness(self, on):
        """Wetness Index shown or not (0.66.0)."""
        s = self.session
        if s is None or s.project is None:
            return
        s.wetness.set_wetness(on=on)
        try:
            s.load_wetness()
        except Exception as e:
            self.result("ERROR", f"Wetness Index: {e}")
        self._fill_wetness()

    def run_wetness(self):
        """Work it out: SAGA's Wetness Index with Ridge's weights (0.66.0), in the background with the progress bar
        (0.68.0, Fen 261215: "I get the working pinwheel but no QGIS native status bar")."""
        from . import wetness_qgis

        s = self.session
        if s is None or s.project is None:
            return
        project, sid = s.project, s.sid

        def done(got):
            s.wetness.set_wetness(on=True)
            if not self.wetness_box.isChecked():
                self.wetness_box.setChecked(True)
            s.load_wetness()
            self.result("OK", "Wetness Index worked out" + (": " + "; ".join(got["notes"]) if got["notes"] else ""))
            self._fill_wetness()

        def failed(e):
            self.result("ERROR", f"Wetness Index: {e}")
            self._fill_wetness()

        def worker(progress):
            try:
                return wetness_qgis.run(project, sid, progress)
            except Exception as e:  # (said by done, on the main thread, in plain words)
                return {"error": e}

        def finish(got):
            return failed(got["error"]) if "error" in got else done(got)

        self._run("Wetness Index", worker, finish)

    def export_wetness(self):
        from . import wetness_qgis

        s = self.session
        if s is None or s.project is None:
            return
        path, _f = QFileDialog.getSaveFileName(self, "Export the Wetness Index", "", "GeoTIFF (*.tif)")
        if not path:
            return
        try:
            out = wetness_qgis.export(s.project, s.sid, path)
            self.result("OK", f"Wetness Index written: {out}")
        except Exception as e:
            self.result("ERROR", f"Wetness Index: {e}")

    def set_slope(self, on):
        """Slope Analysis on or off (0.18.7)."""
        s = self.session
        if s is None or s.project is None:
            return
        s.slope.set_slope(on)
        try:
            s.load_slope()
        except Exception as e:
            self.result("ERROR", f"Slope Analysis: {e}")

    def export_ar_ifc(self, path=None):
        """Advanced › Augmented Reality: the trimmed IFC for a site app, where you choose."""
        s = self.session
        if s is None or s.project is None:
            return None
        if not isinstance(path, str):  # (the button's click passes False, not a path: Fen 261204)
            from pathlib import Path

            from .ridge_core import panel

            here = Path(s.project.path) if s.project.path else None
            start = str(here.with_name(f"{here.stem} - site AR.ifc")) if here else ""
            path, _ = QFileDialog.getSaveFileName(self, panel.LABELS["ar_ifc"], start, "IFC files (*.ifc)")
            if not path:
                return None
        try:
            msg = s.ar_site_ifc(path)
        except Exception as e:
            return self._report(e)
        self.result("INFO", msg)
        return path

    def assign_test_values(self):
        """Advanced › Testing: every plant species its own believable values."""
        s = self.session
        if s is None or s.project is None:
            return
        try:
            msg = s.plants.assign_test_values()
            s.load_plants()
        except Exception as e:
            return self._report(e)
        self.result("INFO", msg)
        self.refresh_ui()

    def vary_plant_values(self):
        """Planting's Advanced: every plant species its own values near its type's defaults."""
        s = self.session
        if s is None or s.project is None:
            return
        try:
            msg = s.plants.vary_plant_values()
            s.load_plants()
        except Exception as e:
            return self._report(e)
        self.result("INFO", msg)
        self.refresh_ui()

    def _checked_box(self, title_key, tip_key, on_toggled, collapsed=True):
        """A sub-section whose checkbox sits between its caret and its name, so it switches on and off
        without opening it (Fen 261203). Its contents stay usable while it is off."""
        from qgis.gui import QgsCollapsibleGroupBox

        from .ridge_core import panel

        box = QgsCollapsibleGroupBox(panel.LABELS[title_key])
        box.setObjectName(f"ridge_section_{title_key}")
        box.setSaveCollapsedState(False)  # (QGIS would restore it from its settings)
        box.setToolTip(panel.TIPS.get(tip_key, panel.TIPS.get(title_key, "")))
        box.setCheckable(True)
        box.setCollapsed(collapsed)

        def toggled(on):
            _usable(box)
            on_toggled(on)

        box.toggled.connect(toggled)
        self.__dict__.setdefault("_checked_boxes", []).append(box)
        return box

    def _fill_balance(self, guid):
        """Balance Cut and Fill Volumes: the settings and buttons of the cut and fill by elevation
        picked above (its own sub-section since 0.22, Fen 261203)."""
        from .panel_qt import options_form
        from .ridge_core import panel

        lay = getattr(self, "balance_lay", None)
        if lay is None:
            return
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        s = self.session
        from .panel_qt import add_to_box

        if guid is None or s is None or s.project is None:
            add_to_box(lay, QLabel("Pick (or add) a cut and fill by elevation above"))
            return
        prov = self.lists["analyses"].provider
        try:
            view = panel.only_group(s.analyses.analysis_options(guid), panel.BALANCE_GROUP)
        except RuntimeError:  # (an analysis no longer in the file)
            add_to_box(lay, QLabel("Pick (or add) a cut and fill by elevation above"))
            return
        name = s.project.model.by_guid(guid).Name or "Analysis"
        uses = QLabel(f"{panel.LABELS['balance_uses']}: {name}")
        uses.setObjectName("ridge_balance_uses")
        add_to_box(lay, uses)
        add_to_box(lay, options_form(view, lambda k, v: prov.set_option(guid, k, v), lambda a: prov.action(guid, a)))

    def _new_contours_box(self):
        from qgis.PyQt.QtWidgets import QFormLayout

        from .ridge_core import panel

        box = self._checked_box("new_contours", "new_contours_on", lambda on: self._new_contours_set(on=on))
        box.setChecked(False)
        self.nc_on = box  # (the checkbox between its caret and its name: 0.22, Fen 261203)
        form = QFormLayout(box)
        self.nc_start, self.nc_end = QComboBox(), QComboBox()
        for key, combo in (("new_contours_start", self.nc_start), ("new_contours_end", self.nc_end)):
            combo.setToolTip(panel.TIPS[key])
            form.addRow(panel.LABELS[key], combo)
        self.nc_base = QComboBox()  # (0.88.0: Baseline contours)
        self.nc_base.setObjectName("ridge_nc_baseline")
        self.nc_base.setToolTip(panel.TIPS["new_contours_baseline"])
        self.nc_base.activated.connect(lambda _i: self._new_contours_set(baseline=self.nc_base.currentData() or ""))
        form.addRow(panel.LABELS["new_contours_baseline"], self.nc_base)
        self.nc_start.activated.connect(lambda _i: self._new_contours_set(start=self.nc_start.currentData()))
        self.nc_end.activated.connect(lambda _i: self._new_contours_set(end=self.nc_end.currentData()))
        self.nc_variance = QDoubleSpinBox()
        self.nc_variance.setDecimals(2)
        self.nc_variance.setRange(0.0, 1000.0)
        self.nc_variance.setSingleStep(0.5)
        self.nc_variance.setKeyboardTracking(False)
        self.nc_variance.setToolTip(panel.TIPS["new_contours_variance"])
        self.nc_variance.valueChanged.connect(lambda v: self._new_contours_set(variance=v))
        self.nc_variance_label = QLabel(panel.LABELS["new_contours_variance"] + " (in)")
        form.addRow(self.nc_variance_label, self.nc_variance)
        self.nc_moved = QDoubleSpinBox()  # (0.18.7, Fen 261201)
        self.nc_moved.setDecimals(1)
        self.nc_moved.setRange(0.0, 1000.0)
        self.nc_moved.setSingleStep(0.5)
        self.nc_moved.setValue(0.0)
        self.nc_moved.setSpecialValueText("Off")  # (0.64.0: an option; the old contour's band decides)
        self.nc_moved.setKeyboardTracking(False)
        self.nc_moved.setToolTip(panel.TIPS["new_contours_moved"])
        self.nc_moved.valueChanged.connect(lambda v: self._new_contours_set(moved=v))
        self.nc_moved_label = QLabel(panel.LABELS["new_contours_moved"] + " (ft)")
        form.addRow(self.nc_moved_label, self.nc_moved)
        # 0.82.0 (Fen 261217: "an option to show the extent of grading in that view, it can just be a toggle"): the
        # Limit of Grading switch, here too
        self.nc_extent = QCheckBox(panel.LABELS["new_contours_extent"])
        self.nc_extent.setObjectName("ridge_nc_extent")
        self.nc_extent.setToolTip(panel.TIPS["new_contours_extent"])
        self.nc_extent.toggled.connect(self._nc_extent)
        form.addRow(self.nc_extent)
        return box

    def _nc_extent(self, on):
        s = self.session
        if s is None or s.project is None:
            return
        s.rails.set_grading_limit(on)
        self._keep_overlay("grading_limit", on)
        self._preview_key = None  # (drawn again now)
        self._update_rail_preview()
        btn = getattr(self, "grading_limit_button", None)
        if btn is not None and btn.isChecked() != bool(on):
            btn.blockSignals(True)
            btn.setChecked(bool(on))
            btn.blockSignals(False)

    def _new_contours_set(self, **kw):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.contours.set_new_contours(**kw)
            s.load_new_contours()
        except Exception as e:
            self.result("ERROR", f"New Contours: {e}")
        self.refresh_new_contours()

    def refresh_new_contours(self):
        s = self.session
        if s is None or s.project is None or not hasattr(self, "nc_on"):
            return
        start, end = s.contours.new_contours_terrains()
        for combo, val in ((self.nc_start, start), (self.nc_end, end)):
            combo.blockSignals(True)
            combo.clear()
            for i, label in s.compare_choices():
                combo.addItem(label, i)
            combo.setCurrentIndex(max(combo.findData(val), 0))
            combo.blockSignals(False)
        self.nc_base.blockSignals(True)
        self.nc_base.clear()
        for i, label in s.contours.baseline_choices():
            self.nc_base.addItem(label, i)
        self.nc_base.setCurrentIndex(max(self.nc_base.findData(s.contours.baseline_contours()), 0))
        self.nc_base.blockSignals(False)
        c = s.contours
        for w, v in ((self.nc_on, c.new_contours_on), (self.nc_variance, c.new_contours_variance),
                     (self.nc_moved, c.new_contours_moved),
                     (self.nc_extent, bool(s.rails.grading_limit_on))):  # fmt: skip
            w.blockSignals(True)
            w.setChecked(v) if hasattr(w, "setChecked") else w.setValue(v)
            w.blockSignals(False)
        self.nc_variance_label.setText("Variance (" + ("cm" if s.project.length_unit.is_metric else "in") + ")")

    # ---------- the timeline, the Plant library, the plant defaults (0.18.6, Fen 261130)

    def _timeline_box(self, section=False):
        from qgis.gui import QgsCollapsibleGroupBox
        from qgis.PyQt.QtCore import QTimer

        from .panel_qt import MarkedSlider
        from .ridge_core import panel

        if section:  # (its own section, just above Planting: no caret of its own inside it)
            box = QWidget()
        else:
            box = QgsCollapsibleGroupBox(panel.LABELS["timeline"])
            box.setCollapsed(True)
        box.setToolTip(panel.TIPS["timeline"])
        tl = QVBoxLayout(box)
        if section:
            tl.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.growth_box = QCheckBox(panel.LABELS["timeline_on"])
        self.growth_box.setToolTip(panel.TIPS["timeline_on"])
        self.growth_box.setChecked(True)
        self.growth_box.toggled.connect(lambda on: self._timeline_set(on=on))
        top.addWidget(self.growth_box)
        top.addStretch(1)
        yl = QLabel(panel.LABELS["timeline_max"])
        yl.setToolTip(panel.TIPS["timeline_max"])
        top.addWidget(yl)
        self.years_spin = QDoubleSpinBox()
        self.years_spin.setDecimals(0)
        self.years_spin.setRange(1, 500)
        self.years_spin.setValue(50)
        self.years_spin.setKeyboardTracking(False)
        self.years_spin.setToolTip(panel.TIPS["timeline_max"])
        self.years_spin.valueChanged.connect(lambda v: self._timeline_set(max_years=v))
        top.addWidget(self.years_spin)
        back = QToolButton()
        back.setText("Phase date")
        back.setToolTip("Back to the current phase's date")
        back.clicked.connect(lambda: self._timeline_set(reset=True))
        top.addWidget(back)
        tl.addLayout(top)
        self.timeline_text = QLabel("")
        tl.addWidget(self.timeline_text)
        typed = QHBoxLayout()  # typed in, over the slider (0.22, Fen 261203)
        typed.addWidget(QLabel("Years"))
        self.tl_years = QDoubleSpinBox()
        self.tl_years.setDecimals(1)
        self.tl_years.setRange(0.0, 500.0)
        self.tl_years.setKeyboardTracking(False)
        self.tl_years.setToolTip("The plants this many years after the phase picked beside it")
        self.tl_years.valueChanged.connect(lambda v: self._timeline_typed(years=v))
        typed.addWidget(self.tl_years)
        self.tl_after = QComboBox()
        self.tl_after.setToolTip("The phase the years count from")
        self.tl_after.activated.connect(lambda _i: self._timeline_typed(after=self.tl_after.currentData()))
        typed.addWidget(self.tl_after, 1)
        tl.addLayout(typed)
        self.timeline_slider = MarkedSlider(lambda pos: self._timeline_set(pos=pos))
        self.timeline_slider.setToolTip(panel.TIPS["timeline"])
        tl.addWidget(self.timeline_slider)
        self.season_text = QLabel("")
        season_row = QHBoxLayout()
        season_row.addWidget(self.season_text, 1)
        from .panel_qt import date_edit

        self.season_date = date_edit("", self._season_typed)  # the season by its date (0.22)
        self.season_date.setSpecialValueText("")
        self.season_date.setToolTip(panel.TIPS["season_date"])
        season_row.addWidget(self.season_date)
        tl.addLayout(season_row)
        self.season_slider = MarkedSlider(lambda pos: self._timeline_set(season=1 + round(pos * 364)))
        self.season_slider.setToolTip(panel.TIPS["season"])
        tl.addWidget(self.season_slider)
        self._plants_soon = QTimer(self)  # (the plants redrawn once the slider rests a moment)
        self._plants_soon.setSingleShot(True)
        self._plants_soon.setInterval(150)
        self._plants_soon.timeout.connect(self._timeline_redraw)
        return box

    def _fill_after(self, v):
        self.tl_after.clear()
        for pid, name in v["phases"]:
            self.tl_after.addItem(f"after {name}", pid)
        self.tl_after.setCurrentIndex(max(self.tl_after.findData(v["after"]), 0))

    def _timeline_typed(self, years=None, after=None):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            s.timeline.set_timeline_years(self.tl_years.value() if years is None else years, after=after)
        except Exception as e:
            self.result("ERROR", str(e))
            return
        self.refresh_timeline()
        self._plants_soon.start()

    def _top_season_moved(self, day):
        """The Ridge caret's season slider (0.97.0): the season everywhere, as the Timeline's slider does."""
        from .ridge_core import panel, plantlife

        self.top_season_text.setText(f"{panel.LABELS['top_season']}: {plantlife.day_text(int(day))}")
        self._timeline_set(season=int(day))

    def _season_typed(self, mmdd):
        s = self.session
        if s is None or s.project is None or not mmdd:
            return
        s.timeline.set_season_date(int(mmdd[:2]), int(mmdd[2:]))
        self.refresh_timeline()
        self._plants_soon.start()

    def _timeline_set(self, pos=None, max_years=None, on=None, season=None, reset=False):
        s = self.session
        if s is None or s.project is None:
            return
        try:
            if reset:
                s.timeline.set_timeline()
            else:
                s.timeline.set_timeline(pos=pos, max_years=max_years, on=on, season=season)
        except Exception as e:
            self.result("ERROR", str(e))
            return
        self.refresh_timeline()
        self._plants_soon.start()

    def _timeline_redraw(self):
        s = self.session
        if s is not None and s.project is not None:
            s.load_plants()
            try:  # (0.95.0: the snow on the new season's day)
                s.load_snow()
            except Exception as e:  # never silently
                self._report(e)

    def refresh_timeline(self):
        """The timeline's sliders, marks and texts as the session has them."""
        from .ridge_core import panel

        s = self.session
        if s is None or s.project is None or not hasattr(self, "timeline_slider"):
            return
        try:
            v = s.timeline.timeline_view()
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "the timeline")
            return
        self.timeline_slider.set_marks(v["marks"])
        self.timeline_slider.set_position(v["pos"])
        self.timeline_text.setText(v["text"])
        self.season_slider.set_marks(v["season_marks"])
        self.season_slider.set_position((v["season"] - 1) / 364.0)
        self.season_text.setText(f"{panel.LABELS['season']}: {v['season_text']}")
        from qgis.PyQt.QtCore import QDate

        month, day = panel.date_parts(v["season_text"])
        for w, set_it in ((self.tl_years, lambda: self.tl_years.setValue(v["years"])),
                          (self.top_year, lambda: self.top_year.setValue(v["years"])),
                          (self.season_date, lambda: self.season_date.setDate(QDate(2001, month, day))),
                          (self.top_season, lambda: self.top_season.setValue(int(v["season"]))),
                          (self.tl_after, lambda: self._fill_after(v))):  # fmt: skip
            w.blockSignals(True)
            set_it()
            w.blockSignals(False)
        self.top_season_text.setText(f"{panel.LABELS['top_season']}: {v['season_text']}")
        for w, val in ((self.growth_box, v["on"]), (self.years_spin, v["max"])):
            w.blockSignals(True)
            w.setChecked(val) if isinstance(w, QCheckBox) else w.setValue(val)
            w.blockSignals(False)
        self.timeline_slider.setEnabled(v["on"])

    def _lib_species(self):
        """The species picked in Lib › Plants (0.81.0), or None."""
        lst = getattr(self, "lists", {}).get("plant_species")
        try:
            return lst.current_id() if lst is not None else None
        except RuntimeError:  # (its widget gone)
            return None

    def show_plant_library(self, guid):
        """The Plant library: the picked plant's name and type (its models: Blender's)."""
        from .panel_qt import OneLine, options_form
        from .ridge_core import panel

        s = self.session
        lay = getattr(self, "library_layout", None)
        if lay is None or s is None or s.project is None:
            return
        if self.library_form is not None:
            lay.removeWidget(self.library_form)
            self.library_form.deleteLater()
            self.library_form = None
            self.lists.pop("forest_mix", None)  # (0.105.38: a Forest's mix was in that form: gone with it)
        view = panel.plant_library_options(s.project, guid)

        def set_value(key, value):
            try:
                s.plants.set_plant_option(guid, key, value)
            except Exception as e:
                self.result("ERROR", str(e))
                return
            self.lists["plants"].refresh()
            if s.plants.plants_changed():
                s.load_plants()
            if str(key).startswith("Ground"):
                self.show_ground_rings()

        top_lay = getattr(self, "library_top_layout", None)
        if top_lay is not None:  # (0.105.23: its Name and Type, above the caret)
            if self.library_top_form is not None:
                top_lay.removeWidget(self.library_top_form)
                self.library_top_form.deleteLater()
                self.library_top_form = None
            top = panel.only_keys(view, panel.SPECIES_TOP)
            if top.fields:
                self.library_top_form = options_form(top, set_value)
                self.library_top_form.setObjectName("ridge_species_top")
                top_lay.addWidget(self.library_top_form)
            view = panel.without_keys(view, panel.SPECIES_TOP)
        w = options_form(view, set_value)
        if getattr(view, "sublist", "") == "forest_mix" and guid:  # 0.102.0 (Fen 261220): a Forest's mix, a list
            from qgis.PyQt.QtWidgets import QPushButton

            from .panel_qt import RidgeList

            mix = RidgeList(_ForestMix(self, guid), checks=False, move=False, key="forest_mix")
            self.lists["forest_mix"] = mix
            w.layout().addWidget(OneLine(panel.LABELS["forest_mix"]))
            w.layout().addWidget(mix)
            for action, label in getattr(view, "buttons", ()):
                if action == "forest_even":
                    b = QPushButton(label)
                    b.setToolTip(panel.TIPS["forest_even"])
                    b.clicked.connect(lambda _=False, g=guid: self._forest_even(g))
                    w.layout().addWidget(b)
            mix.refresh()
        if guid:
            w.layout().addWidget(
                OneLine("Its models (with leaves, without, dead) are set in Blender's Plant Visualization")
            )
        self.library_form = w
        from .panel_qt import add_to_box

        add_to_box(lay, w)  # (never drawn over its caret's title: Fen 261203)

    def _forest_even(self, guid):
        try:
            said = self.session.planting.even_forest_mix(guid)
        except Exception as e:
            return self._report(e)
        self.show_plant_library(guid)
        return self.result("INFO", said)

    def show_plant_filter(self):
        """Above the plants list (0.23, Fen 261203): Find, Type, Show."""
        from .panel_qt import options_form

        s = self.session
        lay = getattr(self, "plant_filter_layout", None)
        if lay is None or s is None or s.project is None:
            return
        if self.plant_filter_form is not None:
            lay.removeWidget(self.plant_filter_form)
            self.plant_filter_form.deleteLater()
            self.plant_filter_form = None

        def set_value(key, value):
            try:
                s.plants.set_plant_filter(key, value)
            except Exception as e:
                self.result("ERROR", str(e))
                return
            self.lists["plants"].refresh()

        self.plant_filter_form = options_form(s.plants.plant_filter_options(), set_value)
        lay.addWidget(self.plant_filter_form)

    def show_office_library(self):
        """Planting › Office plant library (0.23, Fen 261203): its folder, what this project's species
        need, its imports and exports."""
        from .panel_qt import options_form

        s = self.session
        lay = getattr(self, "office_layout", None)
        if lay is None or s is None:
            return
        if self.office_form is not None:
            lay.removeWidget(self.office_form)
            self.office_form.deleteLater()
            self.office_form = None
        try:
            view = s.library.library_view()
        except Exception as e:
            ridge_log.caught(e, "the office plant library")
            return

        def set_value(key, value):
            self._office_do(lambda: s.library.set_library_option(key, value))

        w = options_form(view, set_value, self.office_action)
        from qgis.PyQt.QtWidgets import QPushButton

        from .ridge_core import panel as _panel

        for action, label in view.buttons:
            b = QPushButton(label)
            b.setObjectName(f"ridge_{action}")
            b.setToolTip(_panel.TIPS.get(action, label))
            b.clicked.connect(lambda _=False, a=action: self.office_action(a))
            w.layout().addWidget(b)
        self.office_form = w
        from .panel_qt import add_to_box

        add_to_box(lay, w)

    def _office_do(self, call):
        """An office library step: its words in the message bar, an error said, the plants redrawn."""
        try:
            said = call()
        except Exception as e:
            self.result("ERROR", f"The office plant library: {e}")
            return
        if said:
            self.result("INFO", said)
        from qgis.PyQt.QtCore import QTimer

        QTimer.singleShot(0, self.refresh_ui)  # (the form clicked in is drawn again)

    def office_action(self, action, path=None, which=None):
        """The office library's buttons (path, which: given by tests; else asked)."""
        from qgis.PyQt.QtWidgets import QFileDialog, QInputDialog

        from .ridge_core import plantlibrary

        s = self.session
        if s is None:
            return
        if action == "library_choose":
            path = path or QFileDialog.getExistingDirectory(self, "The office plant library's folder",
                                                            s.library.library_folder())  # fmt: skip
            if path:
                self._office_do(lambda: s.library.set_library_folder(path))
        elif action == "symbols_choose":  # (0.105.30: the office's plan symbols from a file chosen here)
            path = path or QFileDialog.getOpenFileName(self, "The style database with the office's plan symbols",
                                                       s.library.symbols_file() or s.library.library_folder(),
                                                       "QGIS style databases (*.db)")[0]  # fmt: skip
            if path:
                self._office_do(lambda: s.library.set_symbols_file(path))
        elif action == "library_schedule":
            path = path or QFileDialog.getOpenFileName(self, "LandFX Plant Schedule", "",
                                                       "Spreadsheets (*.xls *.xlsx *.csv)")[0]  # fmt: skip
            if path:
                self._office_do(lambda: s.library.import_plant_schedule(path))
        elif action == "library_landfx_tables":
            path = path or QFileDialog.getExistingDirectory(
                self, "Folder with LandFX's As Planted Sizes, Growth Rates and Height/Width exports"
            )
            if path:
                self._office_do(lambda: s.library.import_library_landfx_tables(path))
        elif action == "library_save":
            self._office_do(s.library.save_species_to_library)
        elif action == "library_take_newer":
            self._office_do(s.library.take_newer_library_values)
        elif action in ("library_export", "library_import"):
            if which is None:
                labels = list(plantlibrary.TABLE_LABELS.values())
                label, ok = QInputDialog.getItem(self, "Office plant library", "Which table:", labels, 0, False)
                if not ok:
                    return
                which = next(k for k, v in plantlibrary.TABLE_LABELS.items() if v == label)
            name = plantlibrary.TABLES[which]
            if action == "library_export":
                path = path or QFileDialog.getSaveFileName(self, "Export a table", name, "CSV (*.csv)")[0]
                if path:
                    self._office_do(lambda: s.library.export_library_table(which, path))
            else:
                path = path or QFileDialog.getOpenFileName(self, "Import a table", "", "CSV (*.csv)")[0]
                if path:
                    self._office_do(lambda: s.library.import_library_table(which, path))
        elif action == "library_open":
            from qgis.PyQt.QtCore import QUrl
            from qgis.PyQt.QtGui import QDesktopServices

            if s.library.library_folder():
                QDesktopServices.openUrl(QUrl.fromLocalFile(s.library.library_folder()))

    def show_plant_defaults(self, kind=None):
        """Planting's Advanced: a plant type's defaults (Fen 261130), editable."""
        from .panel_qt import options_form

        s = self.session
        lay = getattr(self, "defaults_layout", None)
        if lay is None or s is None or s.project is None:
            return
        self.defaults_kind = kind or getattr(self, "defaults_kind", "Tree")
        if self.defaults_form is not None:
            lay.removeWidget(self.defaults_form)
            self.defaults_form.deleteLater()
            self.defaults_form = None

        def set_value(key, value):
            if key == "DefaultsType":
                from qgis.PyQt.QtCore import QTimer

                QTimer.singleShot(0, lambda: self.show_plant_defaults(str(value)))
                return
            try:
                what = s.timeline.set_type_default(self.defaults_kind, key, value)
            except Exception as e:
                self.result("ERROR", str(e))
                return
            # 0.26 (Fen 261204: the pickers were "very very slow"): the Plants layer is only loaded
            # again for what it draws: a mature size, or anything else while the timeline is on
            if (what == "shape" or s.timeline.timeline_on) and s.plants.plants_changed():
                s.load_plants()
            if what == "ground":  # (its rings: drawn again, and what they come to said again)
                self.show_ground_rings()
                self.lists["assemblies_planting"].provider.show_section(
                    self.lists["assemblies_planting"].current_id()
                )

        self.defaults_form = options_form(s.timeline.type_defaults_options(self.defaults_kind), set_value)
        from .panel_qt import add_to_box

        add_to_box(lay, self.defaults_form)

    def set_plants_live(self, on):
        """Update as you change them (Fen 261130): one setting, its box in both sections."""
        s = self.session
        for b in getattr(self, "plants_live_boxes", []):
            if b.isChecked() != bool(on):
                b.blockSignals(True)
                b.setChecked(bool(on))
                b.blockSignals(False)
        if s is None or s.project is None:
            return
        s.plants.set_plants_live(on)
        if on and s.plants.plants_pending:
            s.plants.plants_pending = False
            s.load_plants()
            s.load_planting_areas()

    PLANT_LAYERS = ("plants", "plant_outlines", "plant_lines", "plant_canopy", "planting_area_plants")

    def set_plant_opacity(self, value=None) -> int:
        """Planting's Opacity (0.105.22): every plant layer drawn so; kept with the QGIS project, and given again to a
        plant layer made later (`_repaint`). Returns how many layers it reached."""
        from qgis.core import QgsProject

        if value is None:
            value, ok = QgsProject.instance().readNumEntry("ridge", "plant_opacity", 100)
            value = value if ok else 100
            box = getattr(self, "plant_opacity_box", None)
            if box is not None and box.value() != value:
                box.blockSignals(True)
                box.setValue(int(value))
                box.blockSignals(False)
        else:
            QgsProject.instance().writeEntry("ridge", "plant_opacity", int(value))
        n = 0
        s = self.session
        for role in self.PLANT_LAYERS:
            lyr = s.layer(role) if s is not None else None
            if lyr is not None and abs(lyr.opacity() - value / 100.0) > 1e-6:
                lyr.setOpacity(value / 100.0)
                lyr.triggerRepaint()
                n += 1
        return n

    def set_plant_labels(self, on):
        """Plant Labels (Fen 261125): the plants' labels on the map on and off."""
        s = self.session
        if s is None or s.project is None:
            return
        s.plants.set_plant_labels(on)
        lyr = s.layer("plants")
        if lyr is not None:
            lyr.setLabelsEnabled(bool(on))
            lyr.triggerRepaint()

    def set_canopy_outline(self, on):
        """Canopy outline (0.105.26, Fen 261222: "'dissolve' all the trees and just show an outline where there are
        clearings"): the trees' crowns on the map as one shape, in place of each tree's own outline."""
        s = self.session
        if s is None or s.project is None:
            return
        s.plants.set_canopy_outline(on)
        s.load_plants()

    def _show_layers(self, roles, on):
        s = self.session
        if not (s and s.project):
            return
        root = QgsProject.instance().layerTreeRoot()
        for role in roles:
            lyr = s.layer(role)
            node = root.findLayer(lyr.id()) if lyr is not None else None
            if node is not None:
                node.setItemVisibilityChecked(on)
                parent = node.parent()
                if on and parent is not None and parent.customProperty(s.PART_GROUP_MARK):
                    parent.setItemVisibilityChecked(True)  # the layers' own group must be on too

    def _layer_visible(self, role):
        s = self.session
        lyr = s.layer(role) if s else None
        node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
        return bool(node and node.itemVisibilityChecked())

    def _show_terrain_section(self):
        from .ridge_core import panel

        s = self.session
        pid = s.phase_id()
        self.start_combo.clear()
        for value, label in panel.start_choices(s.project, pid):
            self.start_combo.addItem(label, value)
        from .ridge_core import phases

        self.start_combo.setCurrentIndex(max(0, self.start_combo.findData(phases.phase(s.project, pid)["start"])))
        # Fen (0.9.0): no text under Starting terrain (the Phase dropdown says "out of date"; its
        # hover says why)
        self.phase_combo.setToolTip(panel.stale_text(s.project, pid) or panel.TIPS.get("phase", ""))
        if hasattr(self, "mode_combo"):
            # the Draft note on the Terrain Mode's hover text (a line under Show ending until 0.11)
            self.mode_combo.setToolTip(
                "\n\n".join(t for t in (panel.TIPS["terrain_mode"], s.precision.draft_note()) if t)
            )
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(s.precision.terrain_mode())))
            self.mode_combo.blockSignals(False)
        if hasattr(self, "contour_label"):
            self.contour_label.setText(
                panel.with_unit(panel.LABELS["contour_interval"], "L", panel.unit_text(s.project))
            )
        terrain_on = self.terrain_on_box.isChecked() if hasattr(self, "terrain_on_box") else True
        buttons = []
        for name, (cb, spin, lab, out) in getattr(self, "contour_rows", {}).items():  # (0.31: the two rows)
            c = s.contours
            buttons += [(cb, bool(getattr(c, f"contours_{name}"))), (lab, bool(getattr(c, f"contour_labels_{name}"))),
                        (out, bool(getattr(c, f"contours_{name}_outside")))]  # fmt: skip
            spin.blockSignals(True)
            if name == "major":
                spin.setValue(float(s.contours.contour_labels_major_every))
            else:
                from . import contours as _contours

                spin.setValue(float(_contours.interval()))
            spin.setSuffix(f" {panel.unit_text(s.project)}")
            spin.blockSignals(False)
        if terrain_on:  # (with Show terrain off all are hidden: Start/End and contours stay as chosen)
            start_shown = self._layer_visible("terrain:existing") and not self._layer_visible("terrain:finished")
            self.show_combo.setCurrentIndex(self.show_combo.findData("existing" if start_shown else "finished"))
        for b, on in buttons:
            b.blockSignals(True)
            b.setChecked(on)
            b.blockSignals(False)
        self._sync_rail_buttons()
        self.cutfill_check.blockSignals(True)
        self.cutfill_check.setChecked(self._layer_visible("terrain:cutfill"))
        self.cutfill_check.blockSignals(False)
        s = self.session
        self.against_combo.clear()
        for value, label in s.compare_choices():
            self.against_combo.addItem(label, value)
        self.against_combo.setCurrentIndex(max(0, self.against_combo.findData(s.compare_against())))
        self._show_threshold()
        from .ridge_core import panel as _panel

        try:  # the comparison's volumes, on hover (RDG request 0.8.5: no text under the dropdowns)
            self.against_combo.setToolTip(_panel.TIPS["cutfill_against"] + "\n\n" + s.compare_summary())
        except Exception as e:  # a summary must never break the panel
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the cut and fill summary")
            self.against_combo.setToolTip(f"{_panel.TIPS['cutfill_against']}\n\nCut and fill unavailable: {e}")

    def _threshold_changed(self, value):
        from .ridge_core import panel

        s = self.session
        if s.project is None:
            return
        units = panel.threshold_units(s.project)
        size = next((sz for k, _l, sz in units if k == self.threshold_units.currentData()), units[0][2])
        value = float(value) * size  # in project units
        if abs(value - s.cutfill_threshold_value()) < 1e-9:
            return
        s.cutfill_threshold = value
        try:
            s.load_layers()
        except Exception as e:
            return self._report(e)
        self.refresh_ui()

    def _against_chosen(self, _index):
        s = self.session
        s.compare_to = self.against_combo.currentData()
        try:
            s.load_layers()  # the cut and fill layer, against the new choice
        except Exception as e:
            return self._report(e)
        self._show_layers(("terrain:cutfill", "terrain:cutfill_outline"), True)
        self.refresh_ui()

    def _start_chosen(self, _index):
        s = self.session
        value = self.start_combo.currentData()
        try:
            s.set_start(value)
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Starting terrain changed: Refresh to rebuild this phase")
        self.refresh_ui()

    def _phase_layouts_widget(self):
        """Controls inside General › Phases to opt phases in for read-only Print Layout groups and Map Themes."""
        from qgis.PyQt.QtWidgets import QLabel, QPushButton

        from .ridge_core import panel

        box = QWidget()
        box.setObjectName("ridge_phase_layouts")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 4, 2, 2)
        lay.setSpacing(3)
        head = QLabel(panel.LABELS["phase_layouts"])
        head.setToolTip(panel.TIPS["phase_layouts"])
        lay.addWidget(head)
        self._phase_layout_checks_lay = QVBoxLayout()
        self._phase_layout_checks_lay.setContentsMargins(6, 0, 0, 0)
        self._phase_layout_checks_lay.setSpacing(2)
        lay.addLayout(self._phase_layout_checks_lay)
        btns = QHBoxLayout()
        btns.setContentsMargins(0, 0, 0, 0)
        self.phase_layouts_update_btn = QPushButton(panel.LABELS["phase_layouts_update"])
        self.phase_layouts_update_btn.setObjectName("ridge_phase_layouts_update")
        self.phase_layouts_update_btn.setToolTip(panel.TIPS["phase_layouts_update"])
        self.phase_layouts_update_btn.clicked.connect(self.update_layout_phases)
        self.phase_layouts_rebuild_btn = QPushButton(panel.LABELS["phase_layouts_rebuild"])
        self.phase_layouts_rebuild_btn.setObjectName("ridge_phase_layouts_rebuild")
        self.phase_layouts_rebuild_btn.setToolTip(panel.TIPS["phase_layouts_rebuild"])
        self.phase_layouts_rebuild_btn.clicked.connect(self.rebuild_stale_layout_phases)
        btns.addWidget(self.phase_layouts_update_btn)
        btns.addWidget(self.phase_layouts_rebuild_btn)
        lay.addLayout(btns)
        self.phase_layouts_box = box
        self._phase_layout_checks = {}
        return box

    def _refresh_phase_layouts(self):
        if not hasattr(self, "_phase_layout_checks_lay"):
            return
        from qgis.PyQt.QtWidgets import QCheckBox

        from . import phase_layers
        from .ridge_core import phases, regrade

        s = self.session
        open_ = s is not None and s.project is not None
        if not open_:
            while self._phase_layout_checks_lay.count():
                w = self._phase_layout_checks_lay.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self._phase_layout_checks = {}
            self.phase_layouts_update_btn.setEnabled(False)
            self.phase_layouts_rebuild_btn.setEnabled(False)
            self.phase_layouts_rebuild_btn.setVisible(False)
            return
        targets = phase_layers.layout_targets(s.project)
        want_ids = [t["key"] for t in targets]
        enabled = set(phase_layers.enabled_phases(s.project))
        stale_sids = set(regrade.stale_states(s.project))
        any_stale = any(t["key"] in enabled and t["sid"] in stale_sids for t in targets)
        if list(self._phase_layout_checks) != want_ids:
            while self._phase_layout_checks_lay.count():
                w = self._phase_layout_checks_lay.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self._phase_layout_checks = {}
            for t in targets:
                key = t["key"]
                chk = QCheckBox()
                chk.setObjectName(f"ridge_layout_phase_{key}")
                chk.toggled.connect(lambda on, k=key: self._toggle_layout_phase(k, on))
                self._phase_layout_checks_lay.addWidget(chk)
                self._phase_layout_checks[key] = chk
        for t in targets:
            key = t["key"]
            chk = self._phase_layout_checks[key]
            base_label = (
                f"{'  ' * t['depth']}↳ {t['state_name']}" if t["state_name"] else t["phase_name"]
            )
            label = f"{base_label} (stale)" if t["sid"] in stale_sids else base_label
            chk.blockSignals(True)
            if chk.text() != label:
                chk.setText(label)
            if chk.isChecked() != (key in enabled):
                chk.setChecked(key in enabled)
            chk.blockSignals(False)
        self.phase_layouts_update_btn.setEnabled(bool(enabled))
        self.phase_layouts_rebuild_btn.setVisible(any_stale)
        self.phase_layouts_rebuild_btn.setEnabled(any_stale)

    def _toggle_layout_phase(self, pid: str, on: bool):
        s = self.session
        if s is None or s.project is None:
            return
        from . import phase_layers

        phase_layers.set_phase_enabled(pid, bool(on), s.project)
        s.sync_phase_layers(force=bool(on))
        self.refresh_ui()

    def update_layout_phases(self):
        s = self.session
        if s is None or s.project is None:
            return
        done = s.sync_phase_layers(force=True)
        self.result("INFO", f"Updated {len(done)} layout phase group(s)")
        self.refresh_ui()

    def rebuild_stale_layout_phases(self):
        s = self.session
        if s is None or s.project is None:
            return
        rebuilt = s.rebuild_stale_layout_phases()
        if rebuilt:
            self.result("INFO", f"Rebuilt {len(rebuilt)} stale layout phase(s) (unsaved until you Save)")
        else:
            self.result("INFO", "All layout phases are up to date")
        self.refresh_ui()

    def _switch_phase(self, pid):
        """Show a phase, as choosing it in the pulldown does (the Phases list's tick, 0.45)."""
        i = self.phase_combo.findData(pid)
        if i >= 0:
            self.phase_combo.setCurrentIndex(i)
            self._phase_chosen(i)

    def _switch_state(self, sid):
        """Show a design state, as choosing it in the pulldown does (the Design states list's tick, 0.45)."""
        i = self.state_combo.findData(sid)
        if i >= 0:
            self.state_combo.setCurrentIndex(i)
            self._state_chosen(i)

    def _phase_chosen(self, index):
        s = self.session
        pid = self.phase_combo.itemData(index)
        if not s or pid == s.phase_id():
            return
        if not self._keep_edits_before("phase"):
            for combo in (self.phase_combo, self.phase_combo_general):
                combo.setCurrentIndex(combo.findData(s.phase_id()))
            return
        from .ridge_core import phases

        sid = phases.base_of(s.project, pid)

        def work(progress):
            s.sid = sid
            s.prepared = s.prepare_display(progress)

        self._run("Switching phase", work, done=lambda _: s.load_layers(), success=f"Showing {s.phase_name(pid)}")

    def new_phase(self):
        """Add a phase after the others (or before the first)."""
        from .dialogs import NameDialog

        s = self.session
        if not (s and s.project):
            return
        choices = [("__end__", "After the last phase")] + [(pid, f"Before {lab}") for pid, lab in s.phase_list()]
        d = NameDialog("New phase", "Name", f"Phase {len(s.phase_list()) + 1}", choices, self, choice_label="Where")
        if d.exec() and d.text.text().strip():
            where = d.choice.currentData()
            try:
                s.new_phase(d.text.text().strip(), before=None if where == "__end__" else where)
            except Exception as e:
                return self._report(e)
            self.result("INFO", "Phase added (unsaved until you Save)")
            self.refresh_ui()

    def delete_phase(self, _checked=False, ask=True):
        """The trash can right of the phase's edit icon (Fen 261201): asks, saying what goes."""
        s = self.session
        if not (s and s.project):
            return
        if s.pending_edits():
            QMessageBox.information(self, "Ridge", "Refresh or Save your edits before deleting a phase.")
            return
        if ask and QMessageBox.question(self, "Ridge", s.delete_phase_question()) != QMessageBox.StandardButton.Yes:
            return
        name = s.phase_name()
        try:
            s.delete_phase()
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Phase “{name}” deleted (unsaved until you Save)")
        self.refresh_ui()

    def delete_state(self, _checked=False, ask=True):
        """The trash can right of the state's icons (Fen 261201): an iteration, asked first."""
        from .ridge_core import states as _states

        s = self.session
        if not (s and s.project):
            return
        if _states.is_base(s.project, s.sid):
            QMessageBox.information(self, "Ridge", s.delete_state_question())
            return
        if s.pending_edits():
            QMessageBox.information(self, "Ridge", "Refresh or Save your edits before deleting an iteration.")
            return
        if ask and QMessageBox.question(self, "Ridge", s.delete_state_question()) != QMessageBox.StandardButton.Yes:
            return
        name = s.state_name()
        try:
            s.delete_state()
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Iteration “{name}” deleted (unsaved until you Save)")
        self.refresh_ui()

    def edit_phase(self, _checked=False, dialog=None):
        """This phase's name and date (Fen 261130)."""
        from .dialogs import PhaseDialog

        s = self.session
        if not (s and s.project):
            return
        pid = s.phase_id()
        d = dialog or PhaseDialog(s.phase_name(pid), s.phase_date(pid), self)
        if dialog is None and not d.exec():
            return
        try:
            s.edit_phase(pid, d.name.text(), d.date_text())
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Phase changed (unsaved until you Save)")
        self.refresh_ui()

    def result(self, kind, msg):
        """The last task's result, at the end of the log (Blender keeps it in a box)."""
        # the status line says it (an error until the next save); the log in Advanced keeps every one
        import time

        from .ridge_core import panel

        if self.session is not None:
            self.session.last_result = (kind, msg, time.time())
        self._log_main(("⚠ " if kind == "ERROR" else "") + panel.result_line(kind, msg))
        self._update_status()

    def _zone_advanced(self, collapsible=True):
        """Terrain Precision (Fen 0.9.0): for Draft and for Exact, each zone's tolerance and mesh
        type, and the buffer around the property line; presets. Exact's tolerances and buffer are
        what the stored terrain is built with (rebuilt at the next Refresh when they change: 0.82.0)."""
        from qgis.gui import QgsCollapsibleGroupBox
        from qgis.PyQt.QtWidgets import QFormLayout

        from .panel_qt import choice_box
        from .ridge_core import panel
        from .ridge_core import terrain_display as td

        box = QgsCollapsibleGroupBox(panel.LABELS["terrain_precision"]) if collapsible else QWidget()
        box.setToolTip(panel.TIPS["terrain_precision"])
        lay = QVBoxLayout(box)
        if not collapsible:
            lay.setContentsMargins(0, 0, 0, 0)
            head = QLabel(f"<b>{panel.LABELS['terrain_precision']}</b>")
            head.setToolTip(panel.TIPS["terrain_precision"])
            lay.addWidget(head)
        # 0.81.0 (Fen 261217): Show boundaries, at the top, off to start (kept with the QGIS project)
        from . import zone_bounds

        self.boundaries_check = QCheckBox(panel.LABELS["show_boundaries"])
        self.boundaries_check.setObjectName("ridge_show_boundaries")
        self.boundaries_check.setToolTip(panel.TIPS["show_boundaries"])
        self.boundaries_check.setChecked(zone_bounds.is_on())
        self.boundaries_check.toggled.connect(self.set_show_boundaries)
        lay.addWidget(self.boundaries_check)
        presets = QHBoxLayout()
        self.preset_combo = QComboBox()
        self.preset_combo.setToolTip(panel.TIPS["preset_apply"])
        self.preset_combo.activated.connect(self._preset_chosen)
        presets.addWidget(self.preset_combo, 1)
        presets.addWidget(self._button(panel.LABELS["preset_save"], self.save_preset, panel.TIPS["preset_save"]))
        lay.addLayout(presets)
        lidar = QFormLayout()  # (0.77.0) the point cloud a TIN from lidar points is built from
        self.lidar_combo = QComboBox()
        self.lidar_combo.setObjectName("ridge_lidar_cloud")
        self.lidar_combo.setToolTip(panel.TIPS["lidar_cloud"])
        self.lidar_combo.activated.connect(lambda _i: self.set_lidar_cloud(self.lidar_combo.currentData()))
        lidar_label = QLabel(panel.LABELS["lidar_cloud"])
        lidar_label.setToolTip(panel.TIPS["lidar_cloud"])
        lidar.addRow(lidar_label, self.lidar_combo)
        # 0.80.0 (Fen 261217: "just add the property boundary and project area at the top under Lidar Points"); 0.82.0
        # (no Apply and rebuild terrain): kept when picked, the ground rebuilt with them at the next Refresh
        self.property_combo = QComboBox()
        self.property_combo.setObjectName("ridge_zone_property")
        self.property_combo.setToolTip(panel.TIPS["zone_property"])
        self.property_combo.activated.connect(
            lambda _i: self._zone_pick("property", self.property_combo.currentData())
        )
        lidar.addRow(QLabel(panel.LABELS["zone_property"]), self.property_combo)
        self.area_combo = QComboBox()
        self.area_combo.setObjectName("ridge_zone_area")
        self.area_combo.setToolTip(panel.TIPS["zone_area"])
        self.area_combo.activated.connect(lambda _i: self._zone_pick("area", self.area_combo.currentData()))
        lidar.addRow(QLabel(panel.LABELS["zone_area"]), self.area_combo)
        # 0.85.0 (Fen 261217: options as pulldowns, to trial side by side): how the graded ground is meshed in the end
        self.graded_combo = QComboBox()
        self.graded_combo.setObjectName("ridge_graded_ground")
        self.graded_combo.setToolTip(panel.TIPS["graded_ground"])
        for key, label in td.GRADED_GROUND:
            self.graded_combo.addItem(label, key)
        self.graded_combo.activated.connect(lambda _i: self.set_graded_ground(self.graded_combo.currentData()))
        graded_label = QLabel(panel.LABELS["graded_ground"])
        graded_label.setToolTip(panel.TIPS["graded_ground"])
        lidar.addRow(graded_label, self.graded_combo)
        self.graded_tolerance_spin = QDoubleSpinBox()  # (0.87.0; 0: as the project area)
        self.graded_tolerance_spin.setObjectName("ridge_graded_tolerance")
        self.graded_tolerance_spin.setRange(0.0, 100.0)
        self.graded_tolerance_spin.setDecimals(2)
        self.graded_tolerance_spin.setSingleStep(0.01)
        self.graded_tolerance_spin.setSpecialValueText("as the project area")
        self.graded_tolerance_spin.setToolTip(panel.TIPS["graded_tolerance"])
        self.graded_tolerance_spin.setKeyboardTracking(False)
        self.graded_tolerance_spin.valueChanged.connect(self.set_graded_tolerance)
        self.graded_tolerance_label = QLabel(panel.LABELS["graded_tolerance"])
        self.graded_tolerance_label.setToolTip(panel.TIPS["graded_tolerance"])
        lidar.addRow(self.graded_tolerance_label, self.graded_tolerance_spin)
        self.graded_band_spin = QDoubleSpinBox()  # (0.92.0; 0: off)
        self.graded_band_spin.setObjectName("ridge_graded_band")
        self.graded_band_spin.setRange(0.0, 1000.0)
        self.graded_band_spin.setDecimals(1)
        self.graded_band_spin.setSingleStep(1.0)
        self.graded_band_spin.setSpecialValueText("off")
        self.graded_band_spin.setToolTip(panel.TIPS["graded_band"])
        self.graded_band_spin.setKeyboardTracking(False)
        self.graded_band_spin.valueChanged.connect(self.set_graded_band)
        self.graded_band_label = QLabel(panel.LABELS["graded_band"])
        self.graded_band_label.setToolTip(panel.TIPS["graded_band"])
        lidar.addRow(self.graded_band_label, self.graded_band_spin)
        self.graded_longest_spin = QDoubleSpinBox()  # (0.86.0: with Meshed once, quality)
        self.graded_longest_spin.setObjectName("ridge_graded_longest")
        self.graded_longest_spin.setRange(0.5, 1000.0)
        self.graded_longest_spin.setDecimals(1)
        self.graded_longest_spin.setToolTip(panel.TIPS["graded_longest"])
        self.graded_longest_spin.setKeyboardTracking(False)
        self.graded_longest_spin.valueChanged.connect(self.set_graded_longest)
        self.graded_longest_label = QLabel(panel.LABELS["graded_longest"])
        self.graded_longest_label.setToolTip(panel.TIPS["graded_longest"])
        lidar.addRow(self.graded_longest_label, self.graded_longest_spin)
        lay.addLayout(lidar)
        self.graded_note = QLabel("")
        self.graded_note.setObjectName("ridge_graded_ground_note")
        self.graded_note.setWordWrap(True)
        self.graded_note.setVisible(False)
        lay.addWidget(self.graded_note)
        self.prec_widgets, self.prec_labels, self.prec_built, self.prec_due = {}, {}, {}, {}
        in_use = self.session.precision.terrain_mode() if self.session and self.session.project else "exact"
        # (0.79.0, Fen 261216) each zone under its own title: the project area with Draft and Exact, the property and
        # the surroundings one setting each (never regraded: Draft would only draw them lighter)
        for zone in td.ZONES:
            lay.addWidget(QLabel(f"<b>{td.ZONE_LABELS[zone]}</b>"))
            modes = td.TERRAIN_MODES if zone == "project" else (("exact", ""),)
            for mode, mode_label in modes:
                form = QFormLayout()
                form.setContentsMargins(8, 0, 0, 0)
                if mode_label:
                    head = QLabel(f"<i>{mode_label}</i>" + ("  (in use)" if mode == in_use else ""))
                    form.addRow(head)
                    self.prec_labels[(mode, zone, "_head")] = (head, mode_label)
                for f in panel.precision_fields(zone):
                    if f.type == "choice":
                        w = choice_box(f.choices)
                        w.activated.connect(
                            lambda _i, m=mode, z=zone, k=f.key, b=w: self._precision(m, z, k, b.currentData())
                        )
                    else:
                        w = QDoubleSpinBox()
                        w.setDecimals(f.decimals)
                        w.setRange(f.min, f.max)
                        w.setSingleStep(f.step)
                        w.setKeyboardTracking(False)
                        # every one kept at once (0.82.0: Exact's tolerances and buffer too; Refresh rebuilds)
                        w.valueChanged.connect(lambda v, m=mode, z=zone, k=f.key: self._precision(m, z, k, v))
                    w.setToolTip(f.tip)
                    label = QLabel(panel.field_label(f))
                    label.setToolTip(f.tip)
                    form.addRow(label, w)
                    self.prec_widgets[(mode, zone, f.key)] = w
                    self.prec_labels[(mode, zone, f.key)] = (label, f)
                lay.addLayout(form)
            built = OneLine("")
            lay.addWidget(built)
            self.prec_built[zone] = built
            due = OneLine("")  # (0.82.0: what waits for Refresh)
            lay.addWidget(due)
            self.prec_due[zone] = due
        # (0.8.7 names, kept: Exact's tolerances and buffer)
        self.zone_spins = {z: self.prec_widgets[("exact", z, "tolerance")] for z in td.ZONES}
        self.zone_spins["buffer"] = self.prec_widgets[("exact", "property", "buffer")]
        lay.addWidget(
            self._button(panel_label("use_as_defaults"), self.use_as_my_defaults, panel_tip("use_as_defaults"))
        )
        # 0.82.0 (Fen 261216): Run performance test, at the bottom of Terrain Precision
        perf = QHBoxLayout()
        perf.addWidget(self._button(panel.LABELS["perf_test"], self.run_performance_test, panel.TIPS["perf_test"]), 1)
        self.perf_lidar = QCheckBox(panel.LABELS["perf_lidar"])
        self.perf_lidar.setToolTip(panel.TIPS["perf_lidar"])
        perf.addWidget(self.perf_lidar)
        lay.addLayout(perf)
        self.perf_stop = self._button(panel.LABELS["perf_stop"], self._stop_performance_test, panel.TIPS["perf_stop"])
        self.perf_stop.setVisible(False)
        lay.addWidget(self.perf_stop)
        if collapsible:
            box.setCollapsed(True)
        return box

    def _precision(self, mode, zone, key, value):
        """A Terrain Precision setting changed (Draft's at once; Exact's mesh type at once)."""
        s = self.session
        if not (s and s.project) or getattr(self, "_filling_precision", False):
            return
        try:
            rebuild = s.precision.set_terrain_precision(mode, zone, key, value)
        except Exception as e:
            self._report(e)
            return self._show_precision()
        if rebuild:  # (0.77.0: the ground's heights come from elsewhere now)
            self.result("INFO", "Terrain Precision changed: Refresh to rebuild the ground with it")
        elif mode == s.precision.terrain_mode():
            self.result("INFO", "Terrain Precision changed: Refresh to apply it")
        self.refresh_ui()

    def set_lidar_cloud(self, guid):
        """Terrain Precision's lidar points (0.77.0)."""
        s = self.session
        if not (s and s.project) or getattr(self, "_filling_precision", False) or not guid:
            return
        try:
            if s.precision.set_lidar_cloud(guid):
                self.result("INFO", "Lidar points chosen: Refresh to rebuild the ground with them")
        except Exception as e:
            self._report(e)
        self.refresh_ui()

    def set_contour_snap(self, value):
        """The contour offset below each level (0.77.0, Advanced (Terrain))."""
        s = self.session
        if not (s and s.project) or getattr(self, "_filling_precision", False):
            return
        try:
            said = s.precision.set_contour_snap(value)
        except Exception as e:
            return self._report(e)
        if said:
            self.result("INFO", said)

    def _show_precision(self):
        from .ridge_core import panel

        s = self.session
        if not (s and s.project) or not hasattr(self, "prec_widgets"):
            return
        prec = s.precision.terrain_precision()
        unit = panel.unit_text(s.project)
        self._filling_precision = True
        try:
            for (mode, zone, key), w in self.prec_widgets.items():
                v = prec[mode][zone].get(key)
                w.blockSignals(True)
                if hasattr(w, "findData"):
                    w.setCurrentIndex(max(0, w.findData(v)))
                else:
                    w.setValue(float(v or 0.0))
                w.blockSignals(False)
                label, f = self.prec_labels[(mode, zone, key)]
                label.setText(panel.field_label(f, unit))
            self.lidar_combo.clear()
            choices = s.precision.lidar_choices()
            if not choices:
                self.lidar_combo.addItem("None (add one under Point Clouds)", None)
            for guid, name in choices:
                self.lidar_combo.addItem(name, guid)
            self.lidar_combo.setCurrentIndex(max(0, self.lidar_combo.findData(s.precision.lidar_cloud_id())))
            if hasattr(self, "graded_combo"):  # (0.85.0)
                self.graded_combo.setCurrentIndex(max(0, self.graded_combo.findData(s.precision.graded_ground())))
                self.graded_tolerance_label.setText(panel.with_unit(panel.LABELS["graded_tolerance"], unit))
                self.graded_tolerance_spin.blockSignals(True)
                self.graded_tolerance_spin.setValue(s.precision.graded_tolerance())
                self.graded_tolerance_spin.blockSignals(False)
                self.graded_band_label.setText(panel.with_unit(panel.LABELS["graded_band"], unit))
                self.graded_band_spin.blockSignals(True)
                self.graded_band_spin.setValue(s.precision.graded_band())
                self.graded_band_spin.blockSignals(False)
                self.graded_longest_label.setText(panel.with_unit(panel.LABELS["graded_longest"], unit))
                self.graded_longest_spin.blockSignals(True)
                self.graded_longest_spin.setValue(s.precision.graded_longest())
                self.graded_longest_spin.blockSignals(False)
                for w in (self.graded_longest_label, self.graded_longest_spin):
                    w.setVisible(s.precision.graded_ground() == "quality")
                said = s.precision.graded_ground_note()
                self.graded_note.setText(said)
                self.graded_note.setVisible(bool(said))
            for (mode, _z, key), (head, mode_label) in self.prec_labels.items():
                if key == "_head":
                    head.setText(
                        f"<i>{mode_label}</i>" + ("  (in use)" if mode == s.precision.terrain_mode() else "")
                    )
            for zone, w in self.prec_built.items():
                line = s.precision.built_line(zone)
                w.setText(line)
                w.setVisible(bool(line))
                note = s.precision.rebuild_note(zone)
                self.prec_due[zone].setText(note)
                self.prec_due[zone].setVisible(bool(note))
            if hasattr(self, "contour_snap_spin"):
                self.contour_snap_spin.blockSignals(True)
                self.contour_snap_spin.setValue(s.precision.contour_snap())
                self.contour_snap_spin.blockSignals(False)
                self.contour_snap_label.setText(panel.with_unit(panel.LABELS["contour_snap"], "L", unit))
            self.preset_combo.clear()
            self.preset_combo.addItem(panel.LABELS["preset_choose"], None)
            for name in s.precision.preset_names():
                self.preset_combo.addItem(name, name)
            if hasattr(self, "mode_combo"):
                self.mode_combo.blockSignals(True)
                self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(s.precision.terrain_mode())))
                self.mode_combo.blockSignals(False)
        finally:
            self._filling_precision = False

    def save_preset(self):
        from qgis.PyQt.QtWidgets import QInputDialog

        s = self.session
        if not (s and s.project):
            return
        name, ok = QInputDialog.getText(self, "Ridge", "Name of the preset:")
        if ok and name.strip():
            self._save_preset_named(name.strip())

    def _save_preset_named(self, name):
        try:
            path = self.session.precision.save_preset(name)
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Preset “{name}” saved on this computer ({path})")
        self.refresh_ui()

    def _preset_chosen(self, _index):
        name = self.preset_combo.currentData()
        s = self.session
        if not name or not (s and s.project):
            return
        try:
            rebuild = s.precision.apply_preset(name)
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Preset “{name}”" + (": Refresh to rebuild the ground with Exact's tolerances"
                                                  if rebuild else ""))  # fmt: skip
        self.refresh_ui()

    def set_graded_ground(self, value):
        """Graded ground (0.85.0): kept when picked; Refresh meshes the graded ground that way."""
        s = self.session
        if not (s and s.project) or value == s.precision.graded_ground():
            return
        try:
            s.precision.set_graded_ground(value)
            s.step("Graded ground")
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Graded ground: Refresh to mesh it this way")
        self.refresh_ui()
        self._show_precision()  # (Longest edge shown or hidden with the choice, at once)

    def set_graded_tolerance(self, value):
        """Graded ground tolerance (0.87.0)."""
        s = self.session
        if not (s and s.project) or abs(float(value) - s.precision.graded_tolerance()) < 1e-9:
            return
        try:
            s.precision.set_graded_tolerance(float(value))
            s.step("Graded ground tolerance")
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Graded ground tolerance: Refresh to grade with it")
        self.refresh_ui()

    def set_graded_band(self, value):
        """Band beside the design (0.92.0)."""
        s = self.session
        if not (s and s.project) or abs(float(value) - s.precision.graded_band()) < 1e-9:
            return
        try:
            s.precision.set_graded_band(float(value))
            s.step("Band beside the design")
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Band beside the design: Refresh to grade with it")
        self.refresh_ui()

    def set_graded_longest(self, value):
        """Longest edge (0.86.0)."""
        s = self.session
        if not (s and s.project) or abs(float(value) - s.precision.graded_longest()) < 1e-9:
            return
        try:
            s.precision.set_graded_longest(float(value))
            s.step("Longest edge")
        except Exception as e:
            return self._report(e)
        self.result("INFO", "Longest edge: Refresh to mesh the graded ground with it")
        self.refresh_ui()

    def set_terrain_mode(self, mode):
        """Terrain Mode: Draft or Exact (Fen 0.9.0)."""
        s = self.session
        if not (s and s.project) or mode == s.precision.terrain_mode():
            return
        s.precision.set_terrain_mode(mode)
        word = "Draft" if mode == "draft" else "Exact"
        self.result("INFO", f"{word} terrain: Refresh to work the graded terrain out in it")
        self.refresh_ui()

    def use_as_my_defaults(self):
        """RDG request (0.8.7): these tolerances (and buffer) for new projects on this computer."""
        s = self.session
        if s is None or s.project is None:
            return
        tol = {k: self.zone_spins[k].value() for k in ("project", "property", "background")}
        s.precision.set_zone_settings(tolerances=tol, buffer=self.zone_spins["buffer"].value())
        path = s.precision.use_as_my_defaults()
        self.result("INFO", f"Saved as your defaults for new projects ({path}); Copy diagnostics shows them")

    _perf_stop = False

    def run_performance_test(self):
        """Every mesh in Draft and Exact on a copy of the project as saved; then the table (0.82.0)."""
        s = self.session
        if not (s and s.project):
            return
        if s.ifc_dirty:
            self.result(
                "INFO", "The performance test runs on the project as saved: save first to include your changes"
            )
        self._perf_stop = False
        self.perf_stop.setVisible(True)
        lidar = self.perf_lidar.isChecked()

        def done(rows):
            self.perf_stop.setVisible(False)
            self.show_performance_table()
            return rows

        self._run(
            panel_label("perf_test"),
            lambda pr: s.precision.performance_test(lidar, pr, lambda: self._perf_stop),
            done=done,
            success=lambda rows: f"Performance test: {len(rows)} meshes measured (also in Copy diagnostics)",
        )

    def _stop_performance_test(self):
        self._perf_stop = True  # (between two meshes: the one being measured finishes first)
        self.result("INFO", "Stopping the performance test after the mesh being measured")

    def show_performance_table(self):
        """The rows in a table, with Save as spreadsheet."""
        from qgis.PyQt.QtWidgets import QDialog, QTableWidget, QTableWidgetItem, QVBoxLayout

        from .ridge_core import panel, perftest

        s = self.session
        rows = s.precision.perf_rows if s else []
        dlg = QDialog(self)
        dlg.setWindowTitle(panel.LABELS["perf_test"])
        lay = QVBoxLayout(dlg)
        table = QTableWidget(len(rows), len(perftest.COLUMNS))
        table.setObjectName("ridge_perf_table")
        table.setHorizontalHeaderLabels(list(perftest.COLUMNS))
        for i, r in enumerate(rows):
            for j, c in enumerate(perftest.COLUMNS):
                table.setItem(i, j, QTableWidgetItem(str(r.get(c, ""))))
        table.resizeColumnsToContents()
        lay.addWidget(table)
        lay.addWidget(
            self._button(panel.LABELS["perf_csv"], lambda: self.save_performance_csv(dlg), panel.TIPS["perf_csv"])
        )
        dlg.resize(900, 420)
        self._perf_dialog = dlg  # (kept: Qt would close it)
        dlg.show()
        return dlg

    def save_performance_csv(self, parent=None, path=None):
        s = self.session
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                parent or self, panel_label("perf_csv"), "Ridge performance test.csv", "Spreadsheet (*.csv)"
            )
        if not path:
            return None
        try:
            out = s.precision.save_perf_csv(path)
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Performance test saved: {out}")
        return out

    def _zone_pick(self, kind, choice):
        """The property boundary or project area picked in Terrain Precision: kept at once (0.82.0)."""
        s = self.session
        if not (s and s.project) or getattr(self, "_filling_precision", False) or not choice:
            return
        try:
            changed = (
                s.precision.set_zone_property_layer(choice)
                if kind == "property"
                else s.precision.set_zone_area_layer(choice)
            )
        except Exception as e:
            return self._report(e)
        if changed:
            self.result("INFO", "Kept: Refresh to rebuild the ground with it")
        self.refresh_ui()

    def apply_zone_settings(self):
        """Store the Advanced values and rebuild existing terrain with them."""
        from .ridge_core import zones

        s = self.session
        if s is None or s.project is None:
            return
        tol = {k: self.zone_spins[k].value() for k in ("project", "property", "background")}
        s.precision.set_zone_settings(tolerances=tol, buffer=self.zone_spins["buffer"].value())
        if zones.get(s.project)["all_fine"]:
            self._rebuild_terrain(
                "Rebuilding terrain at survey accuracy",
                lambda pr: s.precision.survey_accuracy(True, pr),
                then_refresh=True,
            )
        else:
            self.apply_zones(then_refresh=True)

    def _zone_args(self):
        """apply_zones keyword arguments from the property and project area pickers."""
        area = self.area_combo.currentData()
        return {
            "area_layer": area if area not in (None, "__none__") else None,
            "clear_area": area == "__none__",
        }

    def _detail_chosen(self, _index):
        """Terrain detail dropdown: Zoned or Survey accuracy (rebuilds from the DEM)."""
        from .ridge_core import zones

        s = self.session
        current = "survey" if zones.get(s.project)["all_fine"] or not zones.zone_surfaces(s.project) else "zoned"
        want = self.detail_combo.currentData()
        if want == current:
            return  # already in that mode
        if want == "survey":
            self._rebuild_terrain(
                "Rebuilding terrain at survey accuracy", lambda pr: s.precision.survey_accuracy(True, pr)
            )
        else:
            self.apply_zones()

    def _rebuild_terrain(self, title, worker, then_refresh=False):
        s = self.session

        def done(_):
            s.load_layers()
            if then_refresh:  # (0.80.0, Fen 261217: "I assume that also refreshes"; once this task has ended)
                from qgis.PyQt.QtCore import QTimer

                project = s.project

                def later():  # (0.81.0: only while that project is still open: it may close in between)
                    if self.session is s and s.project is not None and s.project is project:
                        self.refresh_project()

                QTimer.singleShot(0, later)

        self._run(
            title,
            worker,
            done=done,
            success=lambda st: f"Terrain rebuilt. {st.get('summary', '')} ({st.get('triangles', 0):,} triangles)",
        )

    def apply_zones(self, then_refresh=False):
        """Rebuild existing terrain in accuracy zones with the chosen property layer (then_refresh: and Refresh, so
        the design is graded on it at once: 0.80.0, Fen 261217)."""
        s = self.session
        layer, args = self.property_combo.currentData(), self._zone_args()
        self._rebuild_terrain("Applying zones", lambda pr: s.precision.apply_zones(layer, pr, **args), then_refresh)

    def toggle_survey_accuracy(self):
        """Everything at survey accuracy, or back to zones."""
        from .ridge_core import zones

        s = self.session
        on = not zones.get(s.project)["all_fine"]
        if on:
            self._rebuild_terrain(
                "Rebuilding terrain at survey accuracy", lambda pr: s.precision.survey_accuracy(True, pr)
            )
        else:
            self.apply_zones()

    def _show_surveys(self):
        """Terrain > Advanced: the DEM, the zones and their settings."""
        s = self.session
        if not (s and s.project):
            self.dem_info.setText("")
            return
        self.zone_info.setText(s.precision.zone_summary())
        from .ridge_core import zones

        zs = zones.get(s.project)
        self.detail_combo.setCurrentIndex(1 if zs["all_fine"] or not zones.zone_surfaces(s.project) else 0)
        current = self.property_combo.currentData()
        self.property_combo.clear()
        self.property_combo.addItem("(stored outline)" if zs["property"] is not None else "(none)", None)
        for name in zones.property_layer_candidates(s.project):
            self.property_combo.addItem(name, name)
        if current:
            self.property_combo.setCurrentIndex(max(0, self.property_combo.findData(current)))
        current = self.area_combo.currentData()
        self.area_combo.clear()
        if zs["project_area"] is not None:
            self.area_combo.addItem("(current project area)", None)
        self.area_combo.addItem("(none: round the terrain operations)", "__none__")
        for name in zones.property_layer_candidates(s.project):
            self.area_combo.addItem(name, name)
        if current:
            self.area_combo.setCurrentIndex(max(0, self.area_combo.findData(current)))
        self._show_precision()
        self.show_update()  # (0.105.24)
        self.show_draw_order()  # (0.105.26)
        self.show_clearing_labels()  # (0.105.48)
        self.show_rasters()  # (0.105.28)
        text, dem_missing = s.dem_status()  # the same words as in Blender
        self.dem_info.setText(text)
        offered = s.dem_offer()  # (0.105.24: the file chosen with Locate DEM…, its content different)
        self.use_dem_button.setVisible(bool(offered) or (dem_missing and s.dem_trouble() == "changed"))
        self.use_dem_button.setText(f"Use {offered} anyway" if offered else "Use this DEM anyway")

    def _accordion(self, key, collapsed):
        """Opening one section closes the others of its tab. 0.58.0 (Fen 261213, a screenshot: "sometimes when a
        carrot menu is open or closed, and I switch back and forth to it, it'll show a little ghost menu box
        underneath it"): the sections of the other tabs were closed too, while hidden, and a box closed while
        hidden came back with its arrow open and nothing in it. Only those of the tab shown now."""
        if collapsed:
            return
        from .ridge_core import panel

        tab = panel.tab_of(key)
        for k, box in self.sections.items():
            if k != key and panel.tab_of(k) == tab and not box.isCollapsed():
                box.setCollapsed(True)

    def _show_earthworks(self):
        """Cut and fill of each grading source, as a table with a Total row (RDG request 0.8.5)."""
        s = self.session
        if not (s and s.project):
            self.earthworks_label.setText("")
            return
        from .ridge_core import panel

        t = panel.earthworks_table(s.project, s.sid)
        if not t["rows"]:
            self.earthworks_label.setText("<i>No grading yet: add an Area or an Alignment to see cut and fill.</i>")
            return
        style = "border:1px solid palette(mid); padding:2px 6px;"

        def tr(cells, bold=False):
            tag = "th" if bold else "td"
            first = f"<{tag} align=left style='{style}'>{cells[0]}</{tag}>"
            rest = "".join(f"<{tag} align=right style='{style}'>{c}</{tag}>" for c in cells[1:])
            return f"<tr>{first}{rest}</tr>"

        body = "".join(tr(r) for r in t["rows"])
        self.earthworks_label.setText(
            "<table width=100% cellspacing=0 style='border-collapse:collapse'>"
            f"{tr(t['header'], True)}{body}{tr(t['total'], True)}</table>"
        )

    def set_rail_preview(self, mode):
        """Rail Preview Rough / Precise under the operations list (Fen 0.9.0); the button that is
        on, clicked again, turns it off."""
        s = self.session
        if not (s and s.project):
            return
        mode = "off" if mode == s.rails.rail_preview_mode else mode
        s.rails.set_rail_preview(mode)
        self._keep_overlay("rail_preview", mode != "off")
        self._preview_key = None
        self._update_rail_preview()
        self._sync_rail_buttons()
        self.result("INFO", "Rail preview off" if mode == "off" else "Rail preview on")

    # 0.70.0 (Fen 261215: "the limit of grading overlay seems to come on automatically, prefer it to default to off,
    # or what it was last saved as. As for rail preview and station labels"): each kept with the QGIS project
    @staticmethod
    def _keep_overlay(key, on) -> None:
        from qgis.core import QgsProject

        QgsProject.instance().writeEntryBool("ridge", f"overlay/{key}", bool(on))

    def restore_overlays(self) -> None:
        """Rail Preview, Station Labels and Limit of Grading as the QGIS project was saved with them (off in one that
        never kept them)."""
        from qgis.core import QgsProject

        s = self.session
        if not (s and s.project):
            return
        on = {k: bool(QgsProject.instance().readBoolEntry("ridge", f"overlay/{k}", False)[0])
              for k in ("rail_preview", "station_labels", "grading_limit")}  # fmt: skip
        if on["rail_preview"] != s.rails.rail_preview_on:
            self.set_rail_preview("precise")  # (turns it over)
        for key, attr in (("station_labels", "station_labels_button"), ("grading_limit", "grading_limit_button")):
            b = getattr(self, attr, None)
            if b is not None and b.isChecked() != on[key]:
                b.setChecked(on[key])  # (its own toggled does the rest, and keeps it)
            elif b is None:
                (s.alignments.set_station_labels if key == "station_labels" else s.rails.set_grading_limit)(on[key])

    def _sync_rail_buttons(self):
        s = self.session
        for mode, b in getattr(self, "rail_buttons", {}).items():
            b.blockSignals(True)
            b.setChecked(bool(s and s.rails.rail_preview_mode == mode))
            b.blockSignals(False)
        # (0.70.0: Station Labels and Limit of Grading as the session has them, not as they were when the panel was
        # made: they start off now, and a project kept with them on turns them on after the panel exists)
        for attr, on in (
            ("station_labels_button", "station_labels_on"),
            ("grading_limit_button", "grading_limit_on"),
        ):
            b = getattr(self, attr, None)
            if b is not None and s is not None:
                b.blockSignals(True)
                b.setChecked(bool(getattr(s, on, False)))
                b.blockSignals(False)

    def _toggle(self, key, icon, slot):
        """A small checkable icon button with its hover text (contours, property only)."""
        from .panel_qt import theme_icon
        from .ridge_core import panel

        b = QToolButton()
        ic = theme_icon(icon)
        if ic is not None:
            b.setIcon(ic)
        else:
            b.setText(panel.LABELS[key])
        b.setCheckable(True)
        b.setAutoRaise(True)
        b.setToolTip(panel.TIPS[key])
        b.toggled.connect(slot)
        return b

    def _contours_toggled(self, on):
        which = self.show_combo.currentData() if hasattr(self, "show_combo") else "finished"
        self._show_layers((f"contours:{which}",), on)

    def _property_only_toggled(self, on):
        s = self.session
        if s and s.project:
            s.contours_property_only = bool(on)
            s.apply_contour_extent()

    def _show_threshold(self):
        """The smallest change shown, in the unit chosen beside it (inches by default)."""
        from .ridge_core import panel

        s = self.session
        units = panel.threshold_units(s.project)
        if self.threshold_units.count() != len(units) or self.threshold_units.itemData(0) != units[0][0]:
            self.threshold_units.clear()
            for key, label, _size in units:
                self.threshold_units.addItem(label, key)
        size = next((sz for k, _l, sz in units if k == self.threshold_units.currentData()), units[0][2])
        self.threshold_spin.blockSignals(True)
        self.threshold_spin.setValue(s.cutfill_threshold_value() / size)
        self.threshold_spin.blockSignals(False)

    def _pending_counts(self) -> dict:
        s = self.session
        try:
            pending = s.pending_edits() if s and s.project else {}
        except Exception as e:
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "reading edits not refreshed for the status line")
            pending = {}
        counts = {}
        for role, (a, c, d) in pending.items():
            label = (
                role.split(":")[-1]
                if not role.startswith(("tin:", "inside:", "sides:"))
                else role.split(":")[-1] + "s"
            )
            counts[label] = counts.get(label, 0) + a + c + d
        return counts

    def update_badges(self):
        """Every section's info icon (0.18, Fen 261125): ridge_core.panel.section_notice."""
        from .ridge_core import panel

        badges = getattr(self, "badges", None)
        if not badges:
            return
        counts = self._pending_counts()
        for key, b in badges.items():
            b.set_notice(panel.section_notice(self.session, key, "qgis", counts))
        for t in getattr(self, "_title_lines", ()):
            t.place()

    def _badge_action(self, action):
        """A choice in an info icon's box: recover or discard unsaved work (General); the team's."""
        if action in ("recover", "discard", "edit_anyway", "get_changes", "merge_copy"):
            self._status_action(action)

    def _update_status(self):
        """The one status line and its details (ridge_core.panel.status_line, as in Blender); since
        0.18 shown by General's info icon."""
        self.update_badges()
        self._update_cad_export()
        s = self.session
        if not (s and s.project):
            self.ifc_status.setText("")
            self.ifc_status.setChecked(False)
            self.bar_status.setText("")
            return
        try:
            pending = s.pending_edits()
        except Exception as e:
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "reading edits not refreshed for the status line")
            pending = {}
        counts = {}
        for role, (a, c, d) in pending.items():
            label = (
                role.split(":")[-1]
                if not role.startswith(("tin:", "inside:", "sides:"))
                else role.split(":")[-1] + "s"
            )
            counts[label] = counts.get(label, 0) + a + c + d
        line = s.status_line(False, counts)
        from .ridge_core import panel as ridge_panel

        self.bar_status.setText(ridge_panel.bar_status(line))
        self.bar_status.setToolTip(line.text)
        if hasattr(self.tabs, "set_bold"):  # (0.91.0, Fen 261217: the tab that needs attention, bold)
            self.tabs.set_bold(ridge_panel.attention_tab(line))
        icon = {"ok": "✓", "dirty": "●", "warning": "⚠", "error": "⚠", "busy": "…"}[line.kind]
        # a caret in front, like every other section, and the state's mark at the end (RDG request 0.8.7)
        caret = "▾" if self.ifc_status.isChecked() else "▸"
        self.ifc_status.setText(f"{caret} {line.text}  {icon}")
        colour = {"warning": "#b36b00", "error": "#c0392b"}.get(line.kind, "")
        self.ifc_status.setStyleSheet(
            "QPushButton { text-align: left; padding: 1px 2px; border: none; %s}"
            % (f"color: {colour}; " if colour else "")
        )
        self.status_text.setText("\n".join(line.details))
        key = tuple(a for a, _l, _t in line.actions)
        if key != getattr(self, "_status_action_keys", ()):
            self._status_action_keys = key
            while self.status_actions.count():
                w = self.status_actions.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            for action, label, tip in line.actions:
                self.status_actions.addWidget(
                    self._button(label, lambda _=False, a=action: self._status_action(a), tip)
                )
            # (0.21: a choice used to open these details, which since 0.18 sit in no layout, so they
            # opened as a loose window of their own and QGIS crashed on quitting; General's info icon
            # shows the choice)

    def _team_tick(self):
        """Every minute or so: still here, and what the others did (0.21)."""
        s = self.session
        if s is None or s.project is None:
            return
        if s.together.team_tick():
            self._update_status()
            self._show_team()
            if "conflicts" in getattr(self, "lists", {}):
                self.lists["conflicts"].refresh()

    # ---- Lines (0.33, Fen 261206): the linework hub's weights, mm in QGIS

    def set_line_weight(self, key, mm):
        s = self.session
        if s is None or s.project is None:
            return None
        try:
            s.set_line_weight(key, "mm", float(mm))
            s.apply_contour_extent()
            s.load_soil_results()
            s.load_clearings()  # (0.105.19: a clearing's rails)
        except Exception as e:
            return self._report(e)
        self.result("INFO", f"Line weight set: {mm:.2f} mm")
        return None

    def _show_line_weights(self):
        from .ridge_core import panel

        s = self.session
        boxes = getattr(self, "line_weight_boxes", {})
        if s is None or s.project is None:
            return
        for key, _label, mm in panel.line_weight_rows(s.project, "mm"):
            b = boxes.get(key)
            if b is not None and not b.hasFocus() and abs(b.value() - mm) > 1e-9:
                b.blockSignals(True)
                b.setValue(mm)
                b.blockSignals(False)

    # ---- From the point cloud plugin (0.32, Fen 261206)

    SCAN_SETTING = "ridge/scan_file/"  # + the IFC's path: the GeoPackage chosen for it (this computer only)

    def _choose_scan(self):
        from .ridge_core import panel

        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        start = str(s.project.path.parent) if getattr(s.project, "path", None) else ""
        path, _ = QFileDialog.getOpenFileName(self, panel.LABELS["scan_file"], start,
                                              "Ridge Points (*_points.gpkg *_pcc.gpkg *.gpkg)")  # fmt: skip
        if path:
            self.use_scan_file(path)
        return None

    def use_scan_file(self, path):
        """The GeoPackage chosen (or remembered): read, and said."""
        s = self.session
        try:
            s.scan.set_scan_file(path)
        except Exception as e:
            self._report(e)
            return False
        if getattr(s.project, "path", None):
            QSettings().setValue(self.SCAN_SETTING + str(s.project.path), str(s.scan.scan_path or path))
        self.result("INFO", f"Ridge Points: {s.scan.scan_run.label}: {s.scan.scan_run.contents}")
        self._show_scan()
        return True

    def bring_in_scan_again(self):
        """Bring in again (0.102.0): trees then buildings from the file, one report."""
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication, QProgressDialog

        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        bar = QProgressDialog("Bringing in Ridge Points' trees and buildings again…", None, 0, 100, self)
        bar.setWindowTitle("Ridge")
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(0)

        def told(f):
            bar.setValue(int(round(100 * float(f))))
            QApplication.processEvents()

        try:
            got, said = s.scan.bring_in_scan_again(progress=told)
        except Exception as e:
            return self._report(e)
        finally:
            bar.close()
        self._after_scan()
        self.result("WARNING" if any(g.kept or g.missing for g in got) else "INFO", said)
        return got

    def _after_scan(self):
        s = self.session
        try:
            s.load_plants() if hasattr(s, "load_plants") else None
            s.load_buildings()
        except Exception as e:  # never silently
            self._report(e)
        self.refresh_ui()

    def remove_scan_all(self):
        """Remove what was brought in (0.102.0): asks with the counts; those changed here can be kept."""
        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        came = s.scan.scan_came_in()
        if not came["trees"] and not came["buildings"]:
            return self.result("INFO", "Nothing from Ridge Points is in the project")
        choice = self._ask_scan_remove(came)
        if choice is None:
            return self.result("INFO", "Nothing taken out")
        try:
            said = s.scan.remove_scan_all(keep_changed=choice == "keep")
        except Exception as e:
            return self._report(e)
        self._after_scan()
        return self.result("INFO", said + " (unsaved until you Save)")

    def _ask_scan_remove(self, came):
        """Asks before taking out what came from Ridge Points: "keep" (all but those changed here), "all", or None."""
        from qgis.PyQt.QtWidgets import QMessageBox

        box = QMessageBox(self)
        box.setWindowTitle("Ridge")
        box.setText(f"Take out the {came['trees']:,} trees and {came['buildings']:,} buildings that came from Ridge "
                    "Points? Undo brings them back.")  # fmt: skip
        keep = None
        if came["changed"]:
            box.setInformativeText(f"{len(came['changed'])} were changed here: " + ", ".join(came["changed"][:6])
                                   + ("…" if len(came["changed"]) > 6 else ""))  # fmt: skip
            keep = box.addButton("Remove all but those", QMessageBox.ButtonRole.AcceptRole)
        everything = box.addButton("Remove all", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        hit = box.clickedButton()
        return "keep" if hit is not None and hit is keep else "all" if hit is everything else None

    def forget_scan_file(self):
        """Let go of the file (0.102.0)."""
        from qgis.PyQt.QtCore import QSettings

        s = self.session
        if s is None or s.project is None:
            return None
        s.scan.forget_scan_file()
        QSettings().remove(self.SCAN_SETTING + str(s.project.path))
        self.refresh_ui()
        return self.result("INFO", "No Ridge Points file chosen now (what was brought in stays)")

    def crop_project(self):
        """Crop project (0.100.0, Fen 261220): a rectangle from its centre on the map, then a new file; written there
        and opened (this project and its files as they are)."""
        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        from .rect_tool import CentredRectTool

        return CentredRectTool.start(self, self._crop_drawn)

    def _crop_drawn(self, corners):
        import os

        s = self.session
        local = [tuple(map(float, s.project.to_local_xy(x, y))) for x, y in corners]
        base = os.path.splitext(str(s.project.path))[0] if s.project.path else "Ridge"
        path, _ = QFileDialog.getSaveFileName(self, "Crop into a new file", base + " cropped.ifc", "IFC (*.ifc)")
        if not path:
            return self.result("INFO", "Nothing cropped")
        from .ridge_core import crop

        try:
            said = s.crop_project(local, path)
        except crop.CropError as e:  # (something to put right, said plainly: the open project's own file chosen)
            return self.result("WARNING", str(e))
        except Exception as e:
            return self._report(e)
        self.result("INFO", "; ".join(said))
        if s.ifc_dirty:  # (never what isn't saved let go)
            return self.result("INFO", "This project has changes not saved: Save it, then open the cropped one")
        return self.open_project(path if path.lower().endswith(".ifc") else os.path.splitext(path)[0] + ".ifc")

    def export_scan_area(self):
        """The project area for Ridge Points' Boundary (0.100.0)."""
        import os

        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        base = os.path.splitext(str(s.project.path))[0] if s.project.path else "Ridge"
        path, _ = QFileDialog.getSaveFileName(self, "Export project area for Ridge Points", base + "_area.gpkg",
                                              "GeoPackage (*.gpkg)")  # fmt: skip
        if not path:
            return None
        try:
            return self.result("INFO", s.scan.export_scan_area(path))
        except Exception as e:
            return self._report(e)

    def bring_in_scan(self, what):
        """Bring in trees or buildings from the chosen GeoPackage; what changed drawn and said."""
        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        bar = None
        # 0.99.0 (Fen 261220: 6,500 trees "on a pinwheel for a few minutes"): its progress; 0.100.0: buildings too
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication, QProgressDialog

        whats = ("buildings", "trees") if what == "all" else (what,)  # (0.105.39: Bring in all)
        words = "buildings and trees" if what == "all" else what
        bar = QProgressDialog(f"Bringing in the scan's {words}…", None, 0, 100, self)
        bar.setWindowTitle("Ridge")
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(0)
        bar.setValue(0)

        gots = []
        try:
            sc = s.scan
            for n, word in enumerate(whats):

                def told(f, bar=bar, n=n):
                    bar.setValue(int(round(100 * (n + float(f)) / len(whats))))
                    QApplication.processEvents()

                gots.append(sc.bring_in_scan_trees(progress=told) if word == "trees"
                            else sc.bring_in_scan_buildings(progress=told))  # fmt: skip
        except Exception as e:
            return self._report(e)
        finally:
            if bar is not None:
                bar.close()
        try:
            if "trees" in whats:
                s.load_plants() if hasattr(s, "load_plants") else None
            if "buildings" in whats:
                s.load_buildings()
        except Exception as e:  # never silently
            self._report(e)
        warn = any(got.kept or got.missing or got.skipped for got in gots)
        self.result("WARNING" if warn else "INFO", "; ".join(x for got in gots for x in got.said()))
        self.refresh_ui()
        return gots[0] if len(gots) == 1 else gots

    def set_scan_setting(self, key, value):
        """A From Ridge Points tree setting (0.33), kept in the IFC; Show as redraws the plants and points."""
        s = self.session
        if s is None or s.project is None:
            return None
        try:
            if s.scan.scan_settings().get(key) == value:
                return None
            said = s.scan.set_scan_setting(key, value)
            if key == "show":
                s.load_plants()
                s.refresh_point_clouds()
        except Exception as e:
            return self._report(e)
        self._show_scan()
        if said:  # (0.105.15: Points with no cloud to show them from)
            self.result("WARNING", said)
        return None

    def set_structure_labels(self, on):
        """Label structures (0.71.0): each building's name on the map."""
        s = self.session
        if s is None:
            return
        s.structures.structure_labels_on = bool(on)
        lyr = s.layer("buildings") if s.project is not None else None
        if lyr is not None:
            lyr.setLabelsEnabled(bool(on))
            lyr.triggerRepaint()

    def set_structure_outline(self, on):
        """Show IFC outline (0.91.0, Fen 261217: "I can turn it off and still keep the building on so I can see its
        plan"): the Buildings layer drawn, or not drawn while its labels and its selection stay."""
        s = self.session
        if s is None:
            return
        s.structures.structure_outline_on = bool(on)
        lyr = s.layer("buildings") if s.project is not None else None
        if lyr is not None:
            lyr.setOpacity(1.0 if on else 0.0)
            lyr.triggerRepaint()

    def select_building(self, guid):
        """A building's outline selected on the map, its layer the active one (0.71.0)."""
        s = self.session
        lyr = s.layer("buildings") if s is not None and s.project is not None else None
        if lyr is None:
            return self.result("INFO", "No buildings drawn in this iteration")
        ids = [f.id() for f in lyr.getFeatures() if f["ridge_guid"] == guid]
        lyr.selectByIds(ids)
        if self.iface is not None and ids:
            self.iface.setActiveLayer(lyr)
        return self.result("INFO", f"{len(ids)} selected" if ids else "It isn't drawn in this iteration")

    def add_selected_to_building(self):
        """Structures' Add selected (0.33): the selected features carrying a Ridge GlobalId, put in the building
        picked in the list. QGIS draws buildings as outlines: their walls are picked in Blender."""
        s = self.session
        if s is None or s.project is None:
            return self.result("WARNING", "Open a project first")
        from qgis.core import QgsProject

        from .layers import GUID

        guids = []
        for lyr in QgsProject.instance().mapLayers().values():
            if not hasattr(lyr, "selectedFeatures") or lyr.fields().indexOf(GUID) < 0:
                continue
            guids += [str(f[GUID]) for f in lyr.selectedFeatures() if f[GUID]]
        if not guids:
            return self.result(
                "WARNING",
                "Nothing selected that is in the IFC: QGIS draws buildings as outlines, so select their walls and "
                "roofs in Blender (or select features of Ridge's layers)",
            )
        try:
            said = s.structures.add_to_building(self.lists["buildings"].current_id(), guids)
        except Exception as e:
            return self._report(e)
        try:
            s.load_buildings()
        except Exception as e:  # never silently
            self._report(e)
        self.result("WARNING" if len(said) > 1 else "INFO", "; ".join(said))
        self.refresh_ui()
        return said

    def _show_scan(self):
        from .ridge_core import panel

        s = self.session
        lab = getattr(self, "scan_info", None)
        if lab is None:
            return
        open_ = s is not None and s.project is not None
        if open_ and s.scan.scan_run is None and getattr(s.project, "path", None):
            remembered = QSettings().value(self.SCAN_SETTING + str(s.project.path), "")
            if remembered and os.path.exists(str(remembered)):
                try:
                    s.scan.set_scan_file(remembered)
                except Exception as e:  # (said in the log; the panel says no file)
                    ridge_log.caught(e, "reading Ridge Points' file again")
        run = s.scan.scan_run if open_ else None
        if getattr(self, "scan_within", None) is not None:  # 0.33: the tree settings, from the IFC
            st = s.scan.scan_settings() if open_ else {"within": "", "min_height": 0.0, "min_confidence": 0.0,
                                                    "show": "both"}  # fmt: skip
            self.scan_within.blockSignals(True)
            self.scan_within.clear()
            for key, label in (
                panel.scan_within_choices(s.project) if open_ else [("", panel.LABELS["scan_within_all"])]
            ):
                self.scan_within.addItem(label, key)
            self.scan_within.setCurrentIndex(max(0, self.scan_within.findData(st["within"])))
            self.scan_within.blockSignals(False)
            self.scan_trees_as.blockSignals(True)  # (0.105.23: every species, the one in use first)
            self.scan_trees_as.clear()
            for key, label in panel.scan_trees_as_choices(s.project) if open_ else []:
                self.scan_trees_as.addItem(label, key)
            self.scan_trees_as.setCurrentIndex(0)
            self.scan_trees_as.setEnabled(open_)
            self.scan_trees_as.blockSignals(False)
            for w, v in ((self.scan_min_height, st["min_height"]), (self.scan_min_confidence, st["min_confidence"])):
                if not w.hasFocus():
                    w.blockSignals(True)
                    w.setValue(float(v))
                    w.blockSignals(False)
            self.scan_show.setCurrentIndex(max(0, self.scan_show.findData(st["show"])))
            self.scan_buildings_as.setCurrentIndex(
                max(0, self.scan_buildings_as.findData(st.get("buildings_as", "light")))
            )
            for w in (self.scan_within, self.scan_min_height, self.scan_min_confidence, self.scan_show,
                      self.scan_buildings_as):  # fmt: skip
                w.setEnabled(open_)
        if getattr(self, "structure_add_btn", None) is not None:
            self.structure_add_btn.setEnabled(open_)
        self.scan_file_label.setText(run.path.name if run is not None else panel.LABELS["scan_none"])
        self.scan_file_label.setToolTip(str(run.path) if run is not None else "")
        lines = s.scan.scan_lines() if open_ else []
        lab.setText("\n".join(lines[1:] if run is None else lines))
        lab.setVisible(bool(lab.text()))
        for key, b in getattr(self, "scan_btns", {}).items():
            b.setEnabled(open_ if key == "scan_remove" else run is not None)  # (0.102.0: Remove needs no file)
        self.scan_choose_btn.setEnabled(open_)
        check = s.check_lines() if open_ else []
        self.scan_check.setText("\n".join(check) if check else panel.LABELS["scan_none_to_check"])

    def _show_team(self):
        lab = getattr(self, "team_label", None)
        if lab is not None:
            from .ridge_core import panel as ridge_panel

            lab.setText("\n".join(ridge_panel.team_lines(self.session)))

    def _firm_changed(self, key):
        """One of the firm's details typed (0.104.2): kept, and said where."""
        from .ridge_core import firm as _firm

        value = self.firm_edits[key].text().strip()
        if value != _firm.get().get(key, ""):
            self.result("INFO", _firm.set_value(key, value) + " (written into the IFC at the next Save)")

    def _name_changed(self):
        from .ridge_core import team as _team

        name = self.name_edit.text().strip()
        if name and name != _team.my_name():
            _team.set_my_name(name)
            self.result("INFO", f"You're {name} to the others (from the next time a project opens)")

    def _team_action(self, action) -> bool:
        """Edit anyway, Get their changes, Merge it in (a Drive copy): the status line's choices."""
        s = self.session
        if action not in ("edit_anyway", "get_changes", "merge_copy") or not (s and s.project):
            return False
        try:
            if action == "edit_anyway":
                msg = s.together.edit_anyway()
            else:
                msg = s.together.get_their_changes() if action == "get_changes" else s.together.merge_copy()
                s.load_layers()
        except Exception as e:
            self._report(e)
            return True
        self.result("INFO", msg)
        conflicts = getattr(s.project, "last_conflicts", None) or []
        if conflicts and action != "edit_anyway":  # flagged in the moment (Fen 261202), and listed
            QMessageBox.information(self, "Ridge", "Some things were changed in both versions. Theirs was kept and "
                                    "yours set aside:\n\n" + "\n".join(c["text"] for c in conflicts[:12])
                                    + "\n\nWorking Together › Conflicts: Use mine puts yours back.")  # fmt: skip
        self.refresh_ui()
        return True

    def _status_action(self, action):
        """A choice offered under the status line: recover or discard unsaved work; the team's."""
        from .ridge_core.hostsession import HostSession

        if self._team_action(action):
            return
        s = self.session
        if not (s and s.project and getattr(s, "recovery", None)):
            return
        path, when = s.path, s.recovery["when"]
        if action == "recover":
            if (
                QMessageBox.question(
                    self, "Ridge", "Recover the unsaved work? The project file as it is now is kept as a backup."
                )  # fmt: skip
                != QMessageBox.StandardButton.Yes
            ):
                return
            HostSession.recover(path)
            s.recovery = None
            self.reload()
            self.result("INFO", f"Recovered your work from {when} (not saved until you Save)")
        elif action == "discard":
            if (
                QMessageBox.question(self, "Ridge", "Delete the unsaved work for good?")
                != QMessageBox.StandardButton.Yes
            ):
                return
            HostSession.discard_recovery(path)
            s.recovery = None
            self.result("INFO", "Unsaved work discarded")
        self.ifc_status.setChecked(False)
        self.refresh_ui()

    def _update_rail_preview(self):
        """The rail preview of the selected operations follows their lines as they are reshaped
        and their settings (RDG request 0.8.8; 0.9.0: settings too, and redrawn only when what
        it shows changed)."""
        s = self.session
        if not (s and s.project):
            return
        try:
            edited = s.edited_lines()  # (0.44, Fen 261210: the stations follow a line being edited, before Refresh)
            import numpy as np

            sig = tuple(sorted((g, np.round(np.asarray(v, float), 3).tobytes()) for g, v in edited.items()))
            moved = sig != getattr(self, "_pending_sig", ())
            self._pending_sig = sig
            s.alignments.pending_lines = edited
            key = s.rails.rail_preview_key(edited=edited if s.rails.rail_preview_on else {})
            if key != getattr(self, "_preview_key", None):
                self._preview_key = key
                s.load_rail_preview(edited=edited if s.rails.rail_preview_on else {})  # (and the stations)
            elif moved:
                s.load_stations()
        except Exception as e:
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "rail preview while editing")

    def watch_layer_edits(self) -> int:
        """Each Ridge layer's edit signals to the coalesced check (0.60.0); a layer once. Returns how many newly."""
        s = self.session
        n = 0
        from qgis.core import QgsProject

        self._watched_layers &= set(QgsProject.instance().mapLayers())  # (those since gone)
        for lid in list(getattr(s, "layers", {}).values()) if s else ():
            lyr = QgsProject.instance().mapLayer(lid) if lid else None
            if lyr is None or lid in self._watched_layers or not hasattr(lyr, "featureAdded"):  # (vectors only)
                continue
            for sig in ("editingStarted", "editingStopped", "featureAdded", "featuresDeleted", "geometryChanged",
                        "attributeValueChanged", "afterRollBack", "afterCommitChanges"):  # fmt: skip
                getattr(lyr, sig).connect(self._edits_moved)
            # (0.105.25: nothing is hooked to the layer's own end any more: Qt called that hook without its argument,
            # "() missing 1 required positional argument: 'lid'", in the full run since 0.105.19. An id is never used
            # twice, and those of layers gone are dropped at the top of this, below)
            self._watched_layers.add(lid)
            n += 1
        return n

    def _edits_moved(self, *_args):
        self._pending_soon.start()  # (restarted by each: one check once the edits pause)

    def _update_pending(self):
        self.watch_layer_edits()
        s = self.session
        if s and s.project and not getattr(self, "_busy_now", False):
            try:
                new = s.adopt_new_grading()  # an Area or Linear just drawn: listed at once (RDG 0.8.7)
            except Exception as e:
                new = []
                said = str(e)
                if said != getattr(self, "_pending_failed", None):  # (0.33.3: once, not at every check)
                    self._pending_failed = said
                    self._report(e)
            if new:
                self.refresh_ui()
                lst = getattr(self, "lists", {}).get("operations")
                if lst is not None:
                    lst.select_id(new[-1])
                self.result("INFO", "Added to Terrain Operations; its settings are below the list. Refresh to grade")
            waiting = s.grading_waiting() if hasattr(s, "grading_waiting") else []
            if waiting != getattr(self, "_waiting_said", []):  # (said once, not at every check: Fen 261207)
                self._waiting_said = waiting
                if waiting:
                    self.result("WARNING", "; ".join(waiting))
            self._update_rail_preview()
        self._update_status()

    def _watch(self):
        for f in self.watcher.files():
            self.watcher.removePath(f)
        if self.session and self.session.path:
            self.watcher.addPath(self.session.path)

    def _file_changed(self, _path):
        if self._saving or not self.session or not self.session.changed_on_disk():
            self._watch()
            return
        bar = self.iface.messageBar() if self.iface else None
        if bar is not None:
            from qgis.PyQt.QtWidgets import QPushButton as _B

            w = bar.createMessage("Ridge", "The IFC file was changed by another app.")
            b = _B("Reload")
            b.clicked.connect(self.reload)
            w.layout().addWidget(b)
            bar.pushWidget(w, Qgis.MessageLevel.Warning, 0)
        self.log("IFC changed on disk. Reload to see the changes, or Save to merge yours with them.")
        self._watch()

    # ------------------------------------------------------------------ actions

    def _session(self):
        if self.session is None:
            from .session import RidgeSession

            self.session = RidgeSession(log=self.log)
            self.session.on_layers_changed = self._repaint
            self.session.recovery_copies = QSettings().value(SETTING_RECOVERY, True, type=bool)
            self.session.eject_on_save = QSettings().value(SETTING_EJECT_ON_SAVE, False, type=bool)
        return self.session

    def _set_eject_on_save(self, on):
        QSettings().setValue(SETTING_EJECT_ON_SAVE, bool(on))
        if self.session is not None:
            self.session.eject_on_save = bool(on)

    def emergency_export(self):
        """Tools and Advanced: write the project as plain files that need no Ridge."""
        from . import contours
        from .ridge_core import eject

        s = self.session
        if not (s and s.project):
            return
        start = str(eject.default_folder(s.project).parent)
        parent = QFileDialog.getExistingDirectory(self, "Emergency export: choose where to put its folder", start)
        if not parent:
            return
        folder = os.path.join(parent, eject.default_folder(s.project).name)
        self._run(
            "Emergency export",
            lambda progress: s.emergency_export(folder, progress, contours.interval()),
            success=lambda message: message,
        )

    def cad_export(self, checked=False, refresh=False, path=None):
        """General: write this phase's linework to a DXF (refresh: to the file it was last written to)."""
        s = self.session
        if not (s and s.project):
            return
        if not refresh and path is None:
            start = s.dxf.cad_export_path() or s.dxf.cad_export_default()
            path, _f = QFileDialog.getSaveFileName(
                self, "Export linework (DXF)", str(start or ""), "DXF drawing (*.dxf)"
            )
            if not path:
                return
        try:
            res = s.dxf.cad_export(None if refresh else path)
        except Exception as e:  # said, never silently
            ridge_log.caught(e, "DXF export")
            self._update_cad_export(str(e))
            bar = self.iface.messageBar() if self.iface else None
            if bar is not None:
                bar.pushWarning("Ridge", str(e))
            return
        self._update_cad_export()
        bar = self.iface.messageBar() if self.iface else None
        if bar is not None:
            bar.pushSuccess("Ridge", res.summary())
        self._update_status()

    def _show_office_crs(self, code) -> None:
        """The picker showing the office's system (code "": the project's own), without it counting as a choice."""
        from qgis.core import QgsCoordinateReferenceSystem

        want = QgsCoordinateReferenceSystem(f"EPSG:{code}") if code else QgsCoordinateReferenceSystem()
        if self.office_crs_edit.crs() == want:
            return
        self._office_crs_filling = True
        try:
            self.office_crs_edit.setCrs(want)
        finally:
            self._office_crs_filling = False

    def _office_crs_typed(self):
        s = self.session
        if not (s and s.project):
            return
        if getattr(self, "_office_crs_filling", False):
            return
        crs = self.office_crs_edit.crs()
        auth = crs.authid() if crs.isValid() else ""
        if crs.isValid() and not auth.upper().startswith("EPSG:"):
            value = "not an EPSG code"  # (a custom system: said in plain words)
        else:
            value = auth
        if value.upper().replace("EPSG:", "") == s.office_crs():
            return
        try:
            s.set_office_crs(value)
        except ValueError as e:  # (not a code: said in plain words; the box back as it was)
            bar = self.iface.messageBar() if self.iface else None
            if bar is not None:
                bar.pushWarning("Ridge", str(e))
            self.office_crs_label.setText(str(e), "")
            self._show_office_crs(s.office_crs())
            return
        except Exception as e:  # said; the box back as it was
            self._report(e)
        self._update_cad_export()
        self._update_status()

    def _update_cad_export(self, problem=""):
        """The export's line under its buttons: where the drawing goes; its notes in the hover text."""
        s = self.session
        on = bool(s and s.project)
        self.cad_export_btn.setEnabled(on)
        self.cad_refresh_btn.setEnabled(on and s.dxf.cad_export_path() is not None)
        self.office_crs_edit.setEnabled(on)
        self._show_office_crs(s.office_crs() if on else "")
        self.office_crs_label.setText(s.office_crs_said() if on else "", "")
        self._update_work_area()
        if not on:
            self.cad_export_label.setText("", "")
            return
        res = s.dxf.last_cad_export
        notes = list(res.notes) if res is not None and res.path == s.dxf.cad_export_path() else []
        self.cad_export_label.setText(problem or s.dxf.cad_export_status(), "\n".join(notes))

    def _set_recovery_copies(self, on):
        QSettings().setValue(SETTING_RECOVERY, bool(on))
        if self.session is not None:
            self.session.recovery_copies = bool(on)

    # ------------------------------------------------------------------ drop a layer into the Ridge group

    # ------------------------------------------------------------------ Ridge indicator in the Layers panel

    def _length_units(self):
        """0.56.5 (Fen 261213): feet or inches beside each length in the options forms (panel_qt.LENGTH_UNITS)."""
        from .ridge_core import inputunits

        def get(key):
            s = self.session
            return inputunits.unit_of(s.project if s else None, key)

        def units():
            s = self.session
            return inputunits.units(s.project if s else None)

        def set_(key, unit):
            s = self.session
            if s is None or s.project is None:
                return
            s.hardscape.set_input_unit(key, unit)

            def redraw():  # every list's options drawn again in the unit chosen (a form is kept while unchanged)
                # (0.58.0: this called a list's _ok, which the dock has not: the redraw failed every time)
                from qgis.PyQt import sip

                if sip.isdeleted(self) or self.session is None or self.session.project is None:
                    return
                for lst in self.live_lists():
                    lst._options_shown = None
                    if lst.current_id() is not None:
                        lst._selected(sync=False)

            QTimer.singleShot(0, redraw)

        panel_qt.LENGTH_UNITS.update(get=get, set=set_, units=units)

    def update_plugin(self):
        """Install a newer plugin zip over this one (saving Ridge changes first)."""
        import os

        from .ridge_core import pluginzip

        # 0.56.4 (Fen 261213: "it doesnt seem zip files ... in both apps"): it opens on the newest ridge_qgis zip in
        # Downloads, and takes the folder a download was opened into as well (its metadata.txt chosen)
        start = pluginzip.newest("ridge_qgis") or os.path.expanduser("~/Downloads")
        path, _ = QFileDialog.getOpenFileName(self, "Choose the new Ridge for QGIS zip", start,
                                              "Ridge for QGIS (*.zip metadata.txt);;All files (*)")  # fmt: skip
        if not path:
            return
        try:
            path = pluginzip.as_zip(path, "metadata.txt", top="ridge_qgis")
        except ValueError as e:
            self.result("WARNING", str(e))
            return
        if self.session and self.session.project and (self.session.ifc_dirty or self.session.pending_edits()):
            if (
                QMessageBox.question(self, "Ridge", "Save Ridge changes before updating the plugin?")
                == QMessageBox.StandardButton.Yes
            ):
                self.session.save()
        if self.session and self.session.project:  # (0.68.0: the new plugin opens it again by itself)
            QSettings().setValue(RECONNECT_AFTER_UPDATE, True)
        QTimer.singleShot(0, lambda: install_plugin_zip(path))

    def reconnect_after_update(self):
        """After Update from zip (0.68.0, Fen 261215: "when I upgrade the plugin, it disconnects the IFC in QGIS, can
        it automatically reconnect?"): the IFC this QGIS project uses opened again, once, if it was open before."""
        if not QSettings().value(RECONNECT_AFTER_UPDATE, False, type=bool):
            return False
        QSettings().remove(RECONNECT_AFTER_UPDATE)
        path, ok = QgsProject.instance().readEntry("ridge", "project_path", "")
        if not (ok and path and os.path.exists(path)) or (self.session and self.session.project):
            return False
        self.show()
        self.raise_()
        self.reconnect()
        return True

    def install_deps(self):
        """Install IfcOpenShell and pydelatin into the Ridge dependency folder."""
        if getattr(self, "_setup_only", False):
            return self._install_then_start()
        self._busy(
            deps.install,
            self.log,
            success=lambda ok: "Dependencies installed." if ok else "Install did not complete; see the log.",
        )

    def _install_then_start(self):
        """Install from the setup-only panel; when everything imports, build the full panel."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok = deps.install(self.log)
        except Exception as e:
            ok = False
            self.log(f"Install failed: {e}", Qgis.MessageLevel.Critical)
        finally:
            QApplication.restoreOverrideCursor()
        missing = deps.missing()
        if not ok or missing:
            self.deps_label.setText(
                "Install did not complete (still missing: " + (", ".join(missing) or "see the log") + ")."
            )
            self.log("Install did not complete; see the messages above.", Qgis.MessageLevel.Critical)
            return False
        while self.lay.count():  # the setup panel goes; the full panel takes its place
            w = self.lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self._setup_only = False
        kept = list(self.logbuf)
        self._start()
        for msg in kept:
            self.logview.appendPlainText(msg)
        self.log("Dependencies installed.")
        return True

    def new_project(self):
        """Create a Ridge project from the New Project dialog, in the background."""
        if deps.missing():
            return self.install_deps()
        from .dialogs import NewProjectDialog

        d = NewProjectDialog(self.iface, self)
        if not d.exec():
            return
        prm = d.params()
        if not prm.path:
            QMessageBox.warning(self, "Ridge", "Choose where to save the .ifc file.")
            return
        if prm.extent is None:
            QMessageBox.warning(self, "Ridge", "Could not determine the working area.")
            return
        if (
            d.triangle_estimate > 2_000_000
            and QMessageBox.question(
                self,
                "Ridge",
                f"This working area is about {d.triangle_estimate:,} terrain triangles. Large "
                "areas make big files (about 50 MB per million triangles) and slower loading. "
                "Continue anyway?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self._pending_point_cloud = d.point_cloud_path  # added as a survey once the project exists
        self._pending_soils = d.soils.filePath().strip()  # (0.27) read over the site once the project exists
        pulled_in = [*prm.context_layers, *([prm.plant_layer] if getattr(prm, "plant_layer", None) else [])]
        s = self._session()
        s.close()
        try:
            inputs = s.collect_inputs(prm)
        except Exception as e:
            return self._report(e)

        def work(progress):
            path = s.build_file(inputs, progress)
            s.load_file(path, progress)
            return path

        def done(path):
            cloud = getattr(self, "_pending_point_cloud", "")
            if cloud:  # the point cloud the DEM came from, as a survey
                try:
                    s.add_point_cloud(cloud, note="The project's ground DEM was made from it")
                except Exception as e:
                    self.result("WARNING", f"The point cloud wasn't added as a survey: {e}")
            gdb = getattr(self, "_pending_soils", "")
            if gdb:  # the soil survey over the new site (never silently left out)
                try:
                    self.result("INFO", s.soils.bring_in_soils(gdb))
                    s.save()
                except Exception as e:
                    self.result("WARNING", f"The soil survey wasn't brought in: {e}")
            self.remove_pulled_in(pulled_in)  # Ridge's own layers replace them (Fen 261203)
            s.load_layers()

        self._run("Creating Ridge project", work, done=done, success=f"Created {prm.path}")

    # ---------------------------------------------------------------- PDAL (point clouds)

    def pdal_said(self) -> str:
        """Where PDAL was found (for Copy diagnostics; 0.45: no longer a row in Advanced)."""
        from . import pdal

        try:
            t = pdal.tools()
            return t.describe() + ("" if t.available else " (not found: Point Clouds say how to install it)")
        except Exception as e:  # never silently
            return f"could not look: {e}"

    def import_ifc(self, path=None):
        """General › Import › IFC (0.94.0): an outside IFC brought into the project; the report under the button."""
        s = self.session
        if not (s and s.project):
            self.result("WARNING", "Open or start a Ridge project first: the IFC is brought into it")
            return None
        from .ridge_core import panel

        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, panel.LABELS["ifc_import"], "", "IFC files (*.ifc)")
        if not path:
            return None
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            lines = s.import_ifc(path)
            s.load_plants()
            s.load_buildings()
        except Exception as e:
            return self._report(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.ifc_import_said.setText("\n".join(lines))
        self.result("INFO", f"Imported {lines[0]}: {lines[1]}. Where each category went: General › Import › IFC")
        self.refresh_ui()
        return lines

    def open_project(self, path=None):
        """Open a Ridge IFC, in the background (path: one already chosen, 0.100.0's Crop project)."""
        if deps.missing():
            return self.install_deps()
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open Ridge project", "", "IFC files (*.ifc)")
        if path:
            s = self._session()
            s.close()
            self.offer_recovery(path)
            self._run(
                "Opening Ridge project",
                lambda progress: s.load_file(path, progress),
                done=lambda _: s.load_layers(),
                success=f"Opened {path}",
            )

    def reload(self):
        """Re-read the IFC from disk, keeping layers in place."""
        if self.session and self.session.pending_edits():
            if (
                QMessageBox.question(self, "Ridge", "Reloading discards unsaved layer edits. Continue?")
                != QMessageBox.StandardButton.Yes
            ):
                return
        s = self.session
        sid, path = s.sid, s.path

        def work(progress):
            from .ridge_core import merge as _m

            _m.close(s.project)
            s.load_file(path, progress)
            if sid in {st["id"] for st in s.state_list()}:
                s.sid = sid
                s.prepared = s.prepare_display(progress)

        self._run("Reloading", work, done=lambda _: s.load_layers(), success="Reloaded from disk")
        bar = self.iface.messageBar() if self.iface else None
        if bar is not None:
            bar.clearWidgets()

    def close_project(self):
        """Close the Ridge project and remove its layers."""
        if self.hud_btn.isChecked():
            self.set_hud(False)
        if self.session:
            self.session.close()
        self.refresh_ui()

    def _state_chosen(self, index):
        sid = self.state_combo.itemData(index)
        if not self.session or sid == self.session.sid:
            return
        if not self._keep_edits_before("iteration"):
            for combo in (self.state_combo, self.state_combo_general):
                combo.setCurrentIndex(combo.findData(self.session.sid))
            return
        s = self.session

        def work(progress):
            s.sid = sid
            s.prepared = s.prepare_display(progress)

        self._run("Switching iteration", work, done=lambda _: s.load_layers(), success=f"Showing {s.state_name(sid)}")

    def _keep_edits_before(self, what) -> bool:
        """Edits in the layers that Refresh has not applied, applied to the iteration shown before another phase
        or iteration is (0.105.51, Fen 261224: "if I dont refresh, itll revert the move"; it was refused: "Save or
        discard your edits before switching iteration"). False when they could not be: the switch is not made, and
        why is said."""
        s = self.session
        try:
            if s.keep_edits():
                self.result("INFO", f"Your edits were applied to {s.state_name()} before switching {what}")
            return True
        except Exception as e:
            self._report(e)
            return False

    def new_state(self):
        """Create an iteration."""
        from .dialogs import NameDialog
        from .ridge_core import panel

        choices = panel.state_base_choices(self.session.state_list())  # (… and [Empty]: Fen 261201)
        d = NameDialog("New iteration", "Name", f"Iteration {len(choices) - 1}", choices, self)
        # (0.105.39, Fen 261223: based on the Base unless another is chosen; it was the iteration shown)
        from .ridge_core import phases

        base = phases.base_of(self.session.project, self.session.phase_id())
        at = d.choice.findData(base)
        d.choice.setCurrentIndex(at if at >= 0 else d.choice.findData(self.session.sid))
        if d.exec() and d.text.text().strip():
            self._busy(
                self.session.new_state,
                d.text.text().strip(),
                d.choice.currentData(),
                success="Created iteration (unsaved until you Save)",
            )

    def promote(self):
        """Make the active iteration the Base."""
        s = self.session
        from .ridge_core import states as _states

        if _states.is_base(s.project, s.sid):
            QMessageBox.information(self, "Ridge", "Choose an iteration to promote.")
            return
        if (
            QMessageBox.question(
                self,
                "Ridge",
                f"Make “{s.state_name()}” the new Base? The current Base is "
                "kept as an iteration named “Former Base”.",
            )
            == QMessageBox.StandardButton.Yes
        ):

            def work(progress):
                s.promote(show=False)  # the same promote as Blender's; layers are redrawn in done()
                s.prepared = s.prepare_display(progress)

            self._run("Promoting", work, done=lambda _: s.load_layers(), success="Promoted (unsaved until you Save)")

    def flatten(self):
        """Export the active state as a standalone IFC (warned first if graded terrain is Draft)."""
        warn = self.session.export_warning() if self.session and self.session.project else ""
        if warn and (
            QMessageBox.question(self, "Ridge", warn + ".\n\nExport the Draft anyway?")
            != QMessageBox.StandardButton.Yes
        ):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export flattened IFC", "", "IFC files (*.ifc)")
        if path:
            self._busy(self.session.flatten_to, path, success=f"Exported {path}")

    def _terrain(self, which):
        """Show starting / Show ending (the contours follow, when they are switched on)."""
        s = self.session
        root = QgsProject.instance().layerTreeRoot()
        # (0.31: either contour row on)
        contours = bool(s is None or s.contours.contours_major or s.contours.contours_minor)
        on = self.terrain_on_box.isChecked() if hasattr(self, "terrain_on_box") else True  # Show terrain
        if hasattr(self, "show_combo"):
            self.show_combo.setCurrentIndex(self.show_combo.findData(which))
        for role, vis in (
            ("terrain:existing", which == "existing" and on),
            ("contours:existing", which == "existing" and contours and on),
            ("terrain:finished", which == "finished" and on),
            ("contours:finished", which == "finished" and contours and on),
        ):
            lyr = s.layer(role)
            node = root.findLayer(lyr.id()) if lyr is not None else None
            if node is not None:
                node.setItemVisibilityChecked(vis)
        self.refresh_ui()

    def _hud_by_default(self):
        """The HUD on by default (0.79.0, Fen 261216: "Can we also have the HUD on by default?"): turned on once
        for each project opened; turned off by hand, it stays off until another project is opened."""
        project = self.session.project if self.session is not None else None
        if project is None or getattr(self, "_hud_defaulted", None) is project:
            return
        self._hud_defaulted = project
        # 0.105.45 (Fen 261223: "when QGIS starts, it over starts with the '?' instead of the cursor, and hitting
        # escape doesnt get rid of it"): no longer switched on when a project opens (0.79.0 did, as he asked then:
        # the map then started on a tool that is not QGIS's own). It is on when its button or its key says so

    def set_hud(self, on: bool, quiet: bool = False):
        """The HUD on (its map tool in use) or off (the tool before it back)."""
        canvas = self.iface.mapCanvas() if self.iface else None
        if canvas is None:
            return
        if on:
            if self.session is None or self.session.project is None:
                self.hud_btn.setChecked(False)
                self.result("WARNING", "Open a Ridge project first")
                return
            from .hud_qt import HudTool

            if self.hud_tool is None:
                self.hud_tool = HudTool(self)
            if canvas.mapTool() is not self.hud_tool:
                self._tool_before_hud = canvas.mapTool()
                canvas.setMapTool(self.hud_tool)
            if not quiet:
                self.result("INFO", "HUD on: click something Ridge drew for its settings (Esc closes the box)")
        else:
            if self.hud_tool is not None and canvas.mapTool() is self.hud_tool:
                canvas.unsetMapTool(self.hud_tool)
                if self._tool_before_hud is not None:
                    try:
                        canvas.setMapTool(self._tool_before_hud)
                    except RuntimeError:  # (that tool is gone)
                        pass
            if self.hud_tool is not None:
                self.hud_tool.box.hide()
        self.hud_btn.blockSignals(True)
        self.hud_btn.setChecked(on)
        self.hud_btn.blockSignals(False)
        self._esc_update()  # (0.105.45: Esc ends it, wherever the keyboard is)

    def _step_when_idle(self):
        """A step of Undo is marked once the action that is bringing the panel up to date has finished (back in
        QGIS's own loop), so one action is one step however many times it refreshes the panel on the way."""
        if getattr(self, "inline_tasks", False):  # (the tests: no loop to come back to)
            return self._mark_step()
        if not getattr(self, "_step_waiting", False):
            self._step_waiting = True

            def later():
                self._step_waiting = False
                self._mark_step()

            QTimer.singleShot(0, later)
        self._show_undo()  # (the arrows say what can be undone now, marked or not yet)

    def undo_last(self, back=True):
        """Undo (or Redo) of Ridge's last change to the file: the IFC stepped, every layer drawn from it again,
        the panel brought up to date; what it did said in the status line. Nothing while a task runs or with
        edits not yet applied (said)."""
        s = self.session
        if getattr(self, "_busy_now", False):
            self.log("Ridge is still busy with the previous task; try again in a moment")
            return None
        try:
            said = s.undo_last(back)
        except Exception as e:  # never silently
            self.result("ERROR", f"{'Undo' if back else 'Redo'} failed: {e}")
            return None
        if said.startswith(("Undone", "Done again")):
            try:
                s.load_layers()
            except Exception as e:  # never silently
                self.result("ERROR", f"{said}, but the layers could not be drawn again: {e}. Refresh")
                self.refresh_ui()
                return said
        self.result("OK", said)
        self.refresh_ui()
        return said

    def _mark_step(self):
        """The panel has come to rest after an action: what the file changed by is one step of Undo."""
        s = self.session
        if s is None or getattr(self, "_busy_now", False) or getattr(s, "project", None) is None:
            return
        try:
            s.step()
        except Exception as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "marking a step for Undo")
        self._show_undo()

    def _show_undo(self):
        s = self.session
        for btn, back in ((getattr(self, "undo_btn", None), True), (getattr(self, "redo_btn", None), False)):
            if btn is None:
                continue
            can = bool(s is not None and getattr(s, "project", None) is not None
                       and (s.can_undo() if back else s.can_redo()))  # fmt: skip
            btn.setEnabled(can)
            key = panel_keys()[0 if back else 1]
            btn.setToolTip(f"{s.undo_tip(back)} ({key})" if s is not None and getattr(s, "project", None) else key)

    def refresh_project(self, upstream=None):
        """Apply layer edits, rebuild this phase's terrain and re-drape (Refresh). upstream
        "previous" or "all" rebuilds the starting terrain first."""
        if getattr(self, "_busy_now", False):
            self.log("Ridge is still busy with the previous task; try again in a moment")
            return None
        from .ridge_core import panel

        s = self.session
        import time

        t0 = time.perf_counter()
        try:
            s.last_edits = s.apply_edits()
        except Exception as e:
            return self._report(e)

        def done(_):
            t = time.perf_counter()
            redrawn = not getattr(s, "skip_redraw", False)
            if redrawn:
                s.load_layers()
            if (getattr(s, "last_report", None) or {}).get("water"):  # (0.98.0: worked out at Refresh)
                try:
                    s.load_water()
                except Exception as e:  # never silently
                    ridge_log.caught(e, "drawing the water after Refresh")
            s.last_refresh_timings = {**s.last_refresh_timings, "QGIS layers": round(time.perf_counter() - t, 2)}
            s.refresh_sentence(s.last_edits, getattr(s, "last_report", None) or {}, time.perf_counter() - t0, redrawn)
            self.recovery_when_idle()
            try:  # 0.33: soil carbon's existing land cover, read from the study's map where a unit has none
                self._soil_carbon_map_if_needed()
            except Exception as e:  # never silently, never in the way of the Refresh
                ridge_log.caught(e, "reading the study's soil carbon map")
            from .ridge_core import operations

            failed = operations.errors(s.project, s.sid)
            if failed:  # shown like any Refresh error (Fen 261203)
                raise operations.OperationsFailed(failed)

        self._run(
            "Updating and refreshing" if upstream else "Refreshing",
            lambda progress: s.recompute(progress, upstream=upstream),
            done=done,
            success=lambda r: (
                s.last_refresh_said
                if s.last_refresh_said.startswith("Nothing changed")
                else f"{panel.refresh_message(s.project, r, s.sid, upstream)} {s.last_refresh_said}"
            ),
        )

    RECOVERY_IDLE_MS = 20_000  # a recovery copy once you've paused this long after a Refresh

    def recovery_when_idle(self):
        """Fen (0.9.0): writing the recovery copy is no longer part of every Refresh. After one,
        once you've paused for RECOVERY_IDLE_MS, it is written in the background (as in Blender)."""
        if not hasattr(self, "_recovery_timer"):
            self._recovery_timer = QTimer(self)
            self._recovery_timer.setSingleShot(True)
            self._recovery_timer.timeout.connect(self._recovery_tick)
        self._recovery_timer.start(self.RECOVERY_IDLE_MS)

    def _recovery_tick(self):
        s = self.session
        if not (s and s.project) or not s.recovery_due():
            return
        if getattr(self, "_busy_now", False) or s.pending_edits():  # busy or editing: later
            self._recovery_timer.start(self.RECOVERY_IDLE_MS)
            return
        self._run("Keeping a recovery copy", lambda progress: s.write_recovery())

    def save(self, keep_mine: bool = False, then=None):
        """Refresh and save the IFC, merging with changes on disk (keep_mine: over them, see
        _conflict). then: called once the IFC is written and the layers are up to date."""
        if getattr(self, "_busy_now", False):
            self.log("Ridge is still busy with the previous task; try again in a moment")
            return None
        s = self.session
        try:
            s.apply_edits()
        except Exception as e:
            return self._report(e)
        self._saving = True

        def done(result):
            s.load_layers()
            s.view_dirty = False
            QTimer.singleShot(1500, lambda: setattr(self, "_saving", False))
            if then is not None:
                then()
            return result

        said = {
            "merged": "Saved (merged with changes on disk)",
            "kept": "Saved your version; the other one is kept as a backup (Advanced › backups)",
        }
        self._run(
            "Saving",
            lambda progress: s.persist(progress, keep_mine=keep_mine),
            done=done,
            success=lambda r: said.get(r, "Saved") + getattr(s, "eject_note", ""),
        )

    def save_as(self, path=None):
        """Save IFC as… (RDG request 0.8.5): write the project to a new file and carry on in it."""
        if getattr(self, "_busy_now", False):
            self.log("Ridge is still busy with the previous task; try again in a moment")
            return None
        s = self.session
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, panel_label("save_as"), str(s.path), "IFC files (*.ifc)")
        if not path:
            return None
        if not path.lower().endswith(".ifc"):
            path += ".ifc"
        try:
            s.apply_edits()
        except Exception as e:
            return self._report(e)
        self._run(
            "Saving as",
            lambda progress: s.write_as(path, progress),
            done=lambda _: s.load_layers(),
            success=lambda p: f"Saved as {p}; you are now working in it",
        )

    def _conflict(self, e):
        from .ridge_core.merge import MergeUnavailable

        if isinstance(e, MergeUnavailable):  # RDG report 0.8.6: a choice, not a dead end
            self.log(str(e))
            self.result("ERROR", f"{e} Nothing was saved.")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Ridge: save")
            box.setText("The file was saved elsewhere (for example in Blender) since you opened it, and the two "
                        "versions can't be combined on this computer. Nothing was saved.")  # fmt: skip
            box.setInformativeText(
                "Keep mine: save your version; the other one is kept as a backup (Advanced › backups).\n"
                "Take theirs: reload the file; your unsaved edits are lost.\n"
                "Cancel: keep working; Save as… writes your version to a new file."
            )
            mine = box.addButton("Keep mine", QMessageBox.ButtonRole.AcceptRole)
            theirs = box.addButton("Take theirs", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is mine:
                QTimer.singleShot(0, lambda: self.save(keep_mine=True))
            elif box.clickedButton() is theirs:
                QTimer.singleShot(0, self.reload)
            return
        lines = [
            f"• {c.get('entity_class', '')} #{c.get('entity_id', '')}: {c.get('message', '')}"
            for c in e.report.get("conflicts", [])[:12]
        ]
        QMessageBox.warning(
            self,
            "Ridge: merge conflict",
            "Someone else changed the same things since you opened the file, so nothing "
            "was saved.\n\n"
            + ("\n".join(lines) or e.report.get("message", ""))
            + "\n\nReload to take their version (your unsaved edits are lost), or keep "
            "editing and coordinate before saving again.",
        )
        self.log(f"Merge conflict: {e.report}")

    def clear_cache(self):
        """Delete Ridge's disposable cache (when no project is open). Backups of earlier saves,
        recovery copies and remembered file locations are kept (ridge_core.merge.clear_cache)."""
        from .ridge_core.merge import clear_cache, user_cache_root

        if (
            QMessageBox.question(
                self,
                "Ridge",
                f"Delete Ridge's display cache at {user_cache_root()}? It is rebuilt automatically when "
                "needed. Backups of earlier saves and unsaved work waiting to be recovered are kept.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.log(f"Cleared {clear_cache() / 1e6:,.0f} MB of cache")

    def offer_recovery(self, path) -> None:
        """Before opening: if Ridge closed without saving this project, the status line says so and
        offers the work up to the last Refresh back, as in Blender (HostSession.recovery_prompt).
        RDG request 0.8.5: on the status line, not a dialog in the way."""
        from .ridge_core.hostsession import HostSession

        self._session().recovery = HostSession.recovery_prompt(path)

    def locate_dem(self):
        """Advanced (Terrain): point Ridge at the DEM when it isn't found on this computer."""
        s = self.session
        if not (s and s.project):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, f"Locate the project's DEM ({self._dem_name()})", "", "Rasters (*.tif *.tiff);;All files (*)"
        )
        if not path:
            return
        from .ridge_core import sources

        try:
            self.result("INFO", s.locate_dem(path))
        except sources.ContentDiffers as e:  # (0.105.23: the same ground made again: offered, its grid compared)
            words = f"{e}\n\nUse this DEM anyway? Its grid is compared with the project's first."
            if QMessageBox.question(self, "Ridge", words) == QMessageBox.StandardButton.Yes:
                try:
                    self.result("INFO", s.locate_dem(path, anyway=True))
                except (ValueError, OSError) as e2:
                    self.result("WARNING", str(e2))
            else:
                self.result("WARNING", str(e))
        except (ValueError, OSError) as e:
            self.result("WARNING", str(e))
        self.refresh_ui()

    # ---- QGIS Rasters (0.105.28, Fen 261222: "raster context ... draped on the terrain")

    def _raster_layers(self) -> list:
        """The QGIS project's raster layers that are not Ridge's own (its terrain, its analyses)."""
        from qgis.core import QgsProject, QgsRasterLayer

        every = QgsProject.instance().mapLayers().values()
        return [
            x for x in every if isinstance(x, QgsRasterLayer) and x.isValid() and not x.customProperty("ridge/role")
        ]

    def show_rasters(self):
        """Context › QGIS Rasters: a checkbox for each raster layer of the QGIS project (ticked: draped on Ridge's
        ground), and each one draped whose layer is no longer in the QGIS project."""
        from .ridge_core import panel

        box = getattr(self, "rasters_box", None)
        s = self.session
        if box is None:
            return
        lay = box.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.setParent(None)  # (out of the panel now: it is found by name no longer)
                w.deleteLater()
        if not (s and s.project):
            return
        kept = {r["name"]: r for r in s.raster_rows()}
        names = [lyr.name() for lyr in self._raster_layers()]
        for name in [*names, *[n for n in kept if n not in names]]:
            # (0.105.42: one draped from its own file, in Blender, has no layer here and needs none)
            from_file = name not in names and kept[name].get("source") == "file"
            cb = QCheckBox(name if name in names else f"{name} (draped from its own file)" if from_file
                           else f"{name} (its layer is not in this QGIS project)")  # fmt: skip
            cb.setObjectName(f"ridge_raster_{name}")
            cb.setToolTip(panel.TIPS["rasters"])
            cb.setChecked(name in kept)
            cb.toggled.connect(partial(self.drape_raster, name))
            lay.addWidget(cb)
        if not names and not kept:
            lay.addWidget(QLabel("No raster layers in this QGIS project"))

    def _render_raster(self, layer):
        """A raster layer as it is styled, over the part of the site it covers, written as a picture in Ridge
        Files › Rasters. Returns (the picture's file, its rectangle in local coordinates)."""
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsMapRendererSequentialJob,
            QgsMapSettings,
            QgsProject,
        )
        from qgis.PyQt.QtCore import QSize
        from qgis.PyQt.QtGui import QColor

        from .ridge_core import ctxrasters

        p = self.session.project
        crs = QgsCoordinateReferenceSystem(f"EPSG:{p.epsg}")
        site = self._site_extent()
        to_site = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance())
        box = to_site.transformBoundingBox(layer.extent())
        if site is not None:
            box = box.intersect(site)
        if box.isEmpty() or box.width() <= 0 or box.height() <= 0:
            raise ValueError(f"{layer.name()} does not cover the site")
        ms = QgsMapSettings()
        ms.setLayers([layer])
        ms.setDestinationCrs(crs)
        ms.setExtent(box)
        w, h = ctxrasters.picture_size((0.0, 0.0, box.width(), box.height()))
        ms.setOutputSize(QSize(w, h))
        ms.setBackgroundColor(QColor(0, 0, 0, 0))
        job = QgsMapRendererSequentialJob(ms)
        job.start()
        job.waitForFinished()
        path = ctxrasters.file_for(p, layer.name())
        if not job.renderedImage().save(str(path), "PNG"):
            raise ValueError(f"The picture of {layer.name()} could not be written to {path.name}")
        x0, y0 = p.to_local_xy(box.xMinimum(), box.yMinimum())
        x1, y1 = p.to_local_xy(box.xMaximum(), box.yMaximum())
        return path, (float(x0), float(y0), float(x1), float(y1))

    def drape_raster(self, name, on, *_a):
        """A raster layer ticked: its picture made and kept; unticked: taken off the ground."""
        s = self.session
        if not (s and s.project):
            return None
        try:
            if on:
                layer = next((lyr for lyr in self._raster_layers() if lyr.name() == name), None)
                if layer is None:
                    raise ValueError(f"{name} is not a raster layer of this QGIS project")
                path, bounds = self._render_raster(layer)
                s.keep_raster(name, path, bounds)
                self.log(f"{name}: draped on the ground (its picture: Ridge Files › Rasters › {path.name})")
            else:
                r = next((r for r in s.raster_rows() if r["name"] == name), None)
                if r is not None:
                    self.log(s.remove_raster(r["id"]))
        except Exception as e:
            self._report(e)
        self.show_rasters()
        return None

    def update_rasters(self) -> int:
        """Every draped raster's picture made again from its layer as it is styled now. Returns how many."""
        s = self.session
        if not (s and s.project):
            return 0
        layers = {lyr.name(): lyr for lyr in self._raster_layers()}
        n = 0
        for r in s.raster_rows():
            layer = layers.get(r["name"])
            if layer is None and r.get("source") == "file":
                continue  # (0.105.42: draped from its own file: nothing of QGIS's to make again)
            if layer is None:
                self.log(f"{r['name']}: its layer is not in this QGIS project; its picture is as it was")
                continue
            try:
                path, bounds = self._render_raster(layer)
                s.keep_raster(r["name"], path, bounds)
                n += 1
            except Exception as e:
                self._report(e)
        self.show_rasters()
        self.log(f"{n} raster pictures made again")
        return n

    def show_clearing_labels(self):
        """Clearing's Labels as the project has it (0.105.48), and the banana's layer labelled or not."""
        chk = getattr(self, "clearing_labels", None)
        s = self.session
        if chk is None or not (s and s.project):
            return
        on = s.clearings.labels_shown()
        chk.blockSignals(True)
        chk.setChecked(on)
        chk.blockSignals(False)
        s.clearing_labels_now()

    def set_clearing_labels(self, on, *_a):
        s = self.session
        if not (s and s.project):
            return None
        try:
            s.clearings.set_labels_shown(bool(on))
            s.clearing_labels_now()
        except Exception as e:
            return self._report(e)
        self._update_status()
        return None

    def show_draw_order(self):
        """Interface › Draw order: QGIS's own switch as the QGIS project keeps it, and the list greyed while the
        Layers panel's order is followed (0.105.48)."""
        from .layers import follows_layers_panel

        chk = getattr(self, "draw_order_follow", None)
        if chk is None:
            return
        on = follows_layers_panel()
        chk.blockSignals(True)
        chk.setChecked(on)
        chk.blockSignals(False)
        lst = self.lists.get("draw_order")
        if lst is not None:
            lst.setEnabled(not on)

    def set_draw_order_follow(self, on, *_a):
        from .layers import set_follows_layers_panel

        set_follows_layers_panel(bool(on))
        s = self.session
        try:
            if s and s.project:
                s.lines_on_top()
        except Exception as e:
            return self._report(e)
        self.show_draw_order()
        self.result("INFO", "QGIS draws in its Layers panel's order" if on else "Ridge's draw order is back")
        return None

    def _dem_name(self) -> str:
        """The DEM's file name as the project has it, for the file picker's title (0.105.24)."""
        from .ridge_core import sources

        src = sources.dem_source(self.session.project) if self.session and self.session.project else None
        return src.name if src is not None and src.name else "its file"

    def show_update(self):
        """The line under the bar when a newer Ridge is in RDG's repository (0.105.24); never waits for the
        network."""
        from .ridge_core import __version__, updates

        try:
            said = updates.said("qgis", __version__)
        except Exception as e:  # never in the way of the panel
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the update check")
            said = ""
        self.update_label.setText(said)
        self.update_row.setVisible(bool(said))

    def update_from_repository(self):
        """QGIS's own plugin manager, on its Upgradeable tab (0.105.24): Ridge is upgraded there."""
        from qgis.utils import iface

        try:
            iface.pluginManagerInterface().showPluginManager(3)
            self.result("INFO", "Upgrade Ridge in the plugin manager, then restart QGIS")
        except Exception as e:
            self._report(e)

    def replace_dem(self):
        """Advanced (Terrain), 0.105.25: another survey of the same ground in place of the project's DEM: compared
        with the ground now, asked, then the starting terrain rebuilt from it and every phase regraded."""
        s = self.session
        if not (s and s.project):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "The DEM to replace the project's with", "", "Rasters (*.tif *.tiff);;All files (*)"
        )
        if not path:
            return
        try:
            words = s.replace_dem_question(path)
        except Exception as e:
            return self._report(e)
        if QMessageBox.question(self, "Ridge", words + "\n\nReplace the project's DEM with it?") \
                != QMessageBox.StandardButton.Yes:  # fmt: skip
            return None

        def done(_):
            s.load_layers()

        self._run("Replacing the DEM", lambda pr: s.replace_dem(path, pr), done=done, success=lambda said: said)
        return None

    def use_dem_anyway(self):
        """Advanced (Terrain), 0.105.23: the DEM is there but its content changed: use it, its grid compared."""
        s = self.session
        if not (s and s.project):
            return
        try:
            self.result("INFO", s.use_dem_anyway())
        except (ValueError, OSError) as e:
            self.result("WARNING", str(e))
        self.refresh_ui()

    def collect_sources(self):
        """Advanced (Terrain): copy the DEM and point clouds into a Sources folder beside the IFC."""
        s = self.session
        if not (s and s.project):
            return
        try:
            self.result("INFO", s.collect_sources())
        except (ValueError, OSError) as e:
            self.result("WARNING", str(e))
        self.refresh_ui()

    def set_ifcmerge(self):
        """Choose the ifcmerge program."""
        path, _ = QFileDialog.getOpenFileName(self, "Locate the ifcmerge program")
        if path:
            QSettings().setValue(SETTING_IFCMERGE, path)
            self.refresh_ui()

    def general_rows_said(self) -> str:
        """Whether General's pulldowns and DXF buttons are shown, and how wide (for Copy diagnostics)."""
        out = []
        for name in ("phases_list", "states_list", "cad_export_btn", "office_crs_edit"):  # (0.45: the lists)
            w = self.lists.get(name[:-5]) if name.endswith("_list") else getattr(self, name, None)
            if w is None:
                out.append(f"{name} missing")
                continue
            # (0.56: the DXF rows are in Exports › Linework (DXF), closed at first: shown once both are opened)
            box = self.sections.get("general" if name.endswith("_list") else "exports")
            shown = w.isVisibleTo(box) if box is not None else w.isVisible()
            out.append(f"{name} {'shown' if shown else 'hidden'} {w.width()}x{w.height()}")
        return "; ".join(out)

    def copy_diagnostics(self):
        """Copy versions, settings and recent log to the clipboard."""
        info = {
            "ridge_qgis": _plugin_version(),
            "qgis": Qgis.version(),
            "platform": platform.platform(),
            **deps.versions(),
            "ifcmerge": _ifcmerge_found(),
        }
        if self.session and self.session.project:
            s = self.session
            info.update(
                {
                    "project": s.path,
                    "state": s.state_name(),
                    "epsg": s.project.epsg,
                    "pending_edits": s.pending_edits(),
                    "last refresh (s)": s.last_refresh_timings or "none yet",  # where the time goes (0.9.1)
                }
            )
        info["pdal"] = self.pdal_said()  # (0.45: where Ridge found PDAL by itself)
        info["general rows"] = self.general_rows_said()  # (0.43.1, Fen 261210: QGIS 4.4 showed only the icons)
        text = "Ridge diagnostics\n" + "\n".join(f"{k}: {v}" for k, v in info.items())
        from .ridge_core import terrain_display

        text += "\n" + "\n".join(  # the settings to write into Ridge's defaults (RDG request 0.8.7)
            terrain_display.diagnostics_lines(None, self.session.project if self.session else None)
        )
        text += "\n\nRecent log:\n" + "\n".join(list(self.logbuf)[-60:])
        from .ridge_core import log as ridge_log

        handled = ridge_log.recent()  # errors Ridge carried on from (never silent: principle 6)
        text += "\n\nHandled problems:\n" + ("\n".join(handled) if handled else "none")
        errors = ridge_log.errors()  # (0.90.0: Python errors in Ridge's code that QGIS showed, newest first)
        text += "\n\nPython errors:\n" + ("\n".join(errors) if errors else "none")
        QApplication.clipboard().setText(text)
        from .ridge_core import log as _log

        _log.write_block("Copy diagnostics", text)  # (0.35: kept in the rolling file as well)
        self.log("Diagnostics copied to the clipboard.")


def panel_label(key) -> str:
    from .ridge_core import panel

    return panel.LABELS[key]


def _ifcmerge_found() -> str:
    """Where ifcmerge is (bundled since 0.8.7), or what happens without it."""
    from .ridge_core import merge

    try:
        return " ".join(merge.find_ifcmerge())
    except FileNotFoundError:
        return "not found (a save after another app's save offers Keep mine / Take theirs)"


def panel_tip(key) -> str:
    from .ridge_core import panel

    return panel.TIPS[key]


def _plugin_version():
    import configparser

    cp = configparser.ConfigParser()
    cp.read(os.path.join(os.path.dirname(__file__), "metadata.txt"))
    return cp.get("general", "version", fallback="?")


def install_plugin_zip(path):
    """Install a Ridge for QGIS zip over the running plugin, using QGIS's own installer
    (which unloads and reloads the plugin). Runs after the panel's slot returns."""
    try:
        import pyplugin_installer

        pyplugin_installer.instance().installFromZipFile(path)
    except Exception as e:
        import shutil
        import zipfile

        from qgis.core import QgsApplication

        target = os.path.join(QgsApplication.qgisSettingsDirPath(), "python", "plugins")
        try:
            shutil.rmtree(os.path.join(target, "ridge_qgis"), ignore_errors=True)
            zipfile.ZipFile(path).extractall(target)
            QMessageBox.information(None, "Ridge", "Ridge was updated. Please restart QGIS to finish.")
        except Exception as e2:
            QMessageBox.critical(None, "Ridge", f"Could not install {path}: {e} / {e2}")


def _ago(t) -> str:
    """' 3 min ago' style text for a timestamp (empty if unknown)."""
    if not t:
        return ""
    import time

    d = max(0, time.time() - t)
    if d < 60:
        return " just now"
    if d < 3600:
        return f" {int(d // 60)} min ago"
    if d < 86400:
        h = int(d // 3600)
        return f" {h} hour{'s' if h > 1 else ''} ago"
    return " " + time.strftime("%b %d, %H:%M", time.localtime(t))


from .list_providers import (  # noqa: E402, F401 (0.105.11: the lists, their own module; reached here as before)
    NO_PROJECT_SECTIONS,
    _Analyses,
    _AreaMix,
    _Assemblies,
    _AssemblyLayers,
    _Buildings,
    _Cad,
    _CadLayers,
    _Clearings,
    _Conflicts,
    _Context,
    _Dimensions,
    _DrawOrder,
    _feature_name,
    _ForestMix,
    _Habitat,
    _Hardscape,
    _HardscapeStations,
    _InsideList,
    _Kept,
    _kinds,
    _Leaders,
    _LinkedLayers,
    _Materials,
    _Objects,
    _Operations,
    _Phases,
    _PlantingAreas,
    _Plants,
    _PointClouds,
    _Ponds,
    _Provider,
    _refresh_later,
    _Sections,
    _SidesList,
    _SlopeBreaks,
    _Soils,
    _Species,
    _Spots,
    _States,
    _Stations,
    _usable,
    _Vertices,
    _WindStudies,
    _WorkAreas,
    _XSectionPieces,
    _XSections,
    cad_floater_on,
    panel_keys,
    qt_title,
)
