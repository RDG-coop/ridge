"""How the Ridge panel follows QGIS: project open/close/save, drop-to-add, indicators.

* Opening a QGIS project that uses Ridge reopens its IFC (auto-open), or offers Locate.
* Clearing the project offers to save Ridge changes; saving it also saves the IFC.
* Dropping a layer into the Ridge group offers to add it to the project.
* Ridge layers carry the Ridge logo indicator in the Layers panel.
"""

from __future__ import annotations

import os

from qgis.core import Qgis, QgsProject
from qgis.PyQt.QtCore import QSettings, Qt, QTimer
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton


def saved_at(t) -> str:
    """The time as the panel says it ("9:05 am"), the same on every system."""
    import time

    return time.strftime("%I:%M %p", t).lstrip("0").lower()


class ProjectEventsMixin:
    """Follows QGIS project events for the panel (mixed into RidgeDock)."""

    def _repaint(self):
        try:  # each section's own switch kept through a load (0.34)
            if getattr(self, "_checks_to_restore", False) and self.session and self.session.project:
                self._checks_to_restore = False
                self.restore_checks()
                self.restore_overlays()  # (0.70.0)
            self.apply_section_switches()
            self.set_plant_opacity()  # (0.105.22: a plant layer made again keeps Planting's Opacity)
            box = getattr(self, "_switch_boxes", {}).get("clearing")  # (0.105.23: as the file has it, this state)
            if box is not None and self.session and self.session.project:
                if box.isChecked() != self.session.clearings.all_on():
                    box.setChecked(self.session.clearings.all_on())
        except Exception as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the sections' own switches")
        canvas = self.iface.mapCanvas() if self.iface else None
        if canvas is not None:
            canvas.refreshAllLayers()

    def _project_about_to_clear(self):
        """QGIS is closing or replacing its project: offer to save Ridge changes first."""
        s = self.session
        if getattr(self, "_busy_now", False) or not (s and s.project):
            return
        try:
            unsaved = s.ifc_dirty or bool(s.pending_edits())
        except Exception:
            unsaved = s.ifc_dirty
        if (
            unsaved
            and QMessageBox.question(
                self, "Ridge", f"Save Ridge changes to {os.path.basename(s.path)} before closing?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            try:
                s.save()
                self.log("Saved IFC before closing the QGIS project")
            except Exception as e:
                self._report(e)
        s.capture_styles()

    def _project_cleared(self):
        if getattr(self, "_busy_now", False):  # a save or refresh is using the project: after it (0.9.1)
            self._forget_after_task = True
            return
        if self.session is not None:
            self.session.forget()
        self.refresh_ui()

    def _qgis_project_saved(self):
        """Saving the QGIS project also saves the IFC (like Cmd+S in Blender)."""
        s = self.session
        if getattr(self, "_resaving", False) or getattr(self, "_busy_now", False) or not (s and s.project):
            return
        self._in_qgis_save = True  # (QGIS's own Save is still running: it notes the file's time when we return)
        try:
            s.capture_styles()
            if s.ifc_dirty or getattr(s, "view_dirty", False) or s.pending_edits():
                self.save(then=self._write_qgis_project)
            else:
                self._write_qgis_project()
        finally:
            self._in_qgis_save = False

    _resaving = False
    _in_qgis_save = False

    def _write_qgis_project(self):
        """QGIS's own Save (Cmd+S) saves both files for good (Fen 261204: the title kept its
        asterisk until Save was clicked a second time). Saving the IFC and noting the layers'
        styles change the QGIS project after QGIS has written it, so it is written once more;
        _resaving stops that second write from starting another IFC save.

        0.36 (Fen 261208: "The project file on the disk has been modified externally" again and again, on
        a project nobody else had open): the IFC is saved in the background, so this second write came
        after QGIS's Save had finished and noted the file's time, and QGIS took Ridge's write for someone
        else's. A write that comes later is now QGIS's own Save, asked for; only one made while QGIS's
        Save is still running is written here."""
        prj = QgsProject.instance()
        if prj.fileName() and prj.isDirty():
            self._resaving = True
            try:
                action = None
                if not self._in_qgis_save and self.iface is not None:
                    action = self.iface.actionSaveProject()
                if action is not None:
                    action.trigger()
                else:
                    prj.write()
            finally:
                self._resaving = False
        # 0.42 (Fen 261209: "Still when I hit CTRL + S, the Ridge saves, but the QGIS file still shows with a *
        # and I cant tell if it saved?"): what Ridge does just after a save (layers drawn again, the status)
        # can mark the project changed once more; looked at again when that has settled, and the panel says
        # that both files are saved
        self._settle_left = 2
        self._saved_note()
        if self.iface is not None:
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(600, self._settle_qgis_project)

    _settle_left = 0

    def _settle_qgis_project(self):
        """The QGIS project written once more if Ridge's own tidying after a save marked it changed."""
        prj = QgsProject.instance()
        s = self.session
        if self._settle_left <= 0 or not prj.fileName() or not prj.isDirty():
            return
        if getattr(self, "_busy_now", False) or (s and s.project and (s.ifc_dirty or s.pending_edits())):
            return  # (something real changed meanwhile: left for the next Save, the asterisk is true)
        self._settle_left -= 1
        self._resaving = True
        try:
            prj.write()
        finally:
            self._resaving = False
        self._saved_note()
        if self.iface is not None and self._settle_left > 0:
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(600, self._settle_qgis_project)

    def _saved_note(self):
        """Said in the panel's result line: both files are saved, and when."""
        import time

        prj = QgsProject.instance()
        s = self.session
        if not (s and s.project) or s.ifc_dirty or prj.isDirty() or not prj.fileName():
            return
        try:
            # (0.105.35: the hour without its zero was written in a form only Linux and the Mac have: on Windows it
            # is "Invalid format string", and the line was never said there)
            self.result("INFO", f"IFC and QGIS project saved {saved_at(time.localtime())}")
        except Exception as e:  # never in the way of a save
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "saying that both files are saved")

    AUTO_OPEN = "ridge/auto_open"

    def _project_read(self, *_):
        """Opening a QGIS project that uses Ridge reopens its IFC (unless turned off)."""
        self._checks_to_restore = True  # (0.35: the panel's checkboxes as this project keeps them, once it is open)
        try:
            self.restore_switches()
        except Exception as e:  # never silently, never in the way of opening
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "reading the sections' switches from the QGIS project")
        self.refresh_ui()
        if QSettings().value(self.AUTO_OPEN, True, type=bool) is False:
            return
        path, ok = self._project_path()
        if not (ok and path) or (self.session and self.session.project):
            return
        if os.path.exists(path):
            QTimer.singleShot(0, self._reconnect_if_still_needed)
        else:
            self._offer_locate(path)

    def _project_path(self):
        """(the Ridge project this QGIS project uses, whether it names one). 0.105.37 (Fen 261223: a project made
        on a colleague's computer, "relative paths should find them"): the QGIS project keeps the IFC's whole
        path, which is another path on every computer; when it is not there it is looked for from the QGIS
        project's own folder (the path from it kept with it, its name beside it, its last folders under the
        folders above), and what is found is kept."""
        from .ridge_core import log as ridge_log
        from .ridge_core import util

        prj = QgsProject.instance()
        path, ok = prj.readEntry("ridge", "project_path", "")
        if not (ok and path) or os.path.exists(path):
            return path, ok
        here = os.path.dirname(prj.fileName() or "")
        rel, _ok = prj.readEntry("ridge", "project_rel", "")
        found = util.find_moved(path, here, rel) if here else ""
        if found:
            ridge_log.note(f"The Ridge project was found from the QGIS project's folder: {util.file_name(found)}")
            prj.writeEntry("ridge", "project_path", found)
            return found, True
        return path, ok

    def _offer_locate(self, path):
        bar = self.iface.messageBar() if self.iface else None
        msg = f"Ridge project not found: {path}"
        self.log(msg)
        if bar is None:
            return
        w = bar.createMessage("Ridge", msg)
        b = QPushButton("Locate…")

        def locate():
            new, _ = QFileDialog.getOpenFileName(
                self, "Locate the Ridge IFC", os.path.dirname(path), "IFC files (*.ifc)"
            )
            if new:
                QgsProject.instance().writeEntry("ridge", "project_path", new)
                bar.clearWidgets()
                self.reconnect()

        b.clicked.connect(locate)
        w.layout().addWidget(b)
        bar.pushWidget(w, Qgis.MessageLevel.Warning, 0)

    def _ridge_group(self):
        s = self.session
        if not (s and s.project):
            return None
        root = QgsProject.instance().layerTreeRoot()
        return next((g for g in root.findGroups(True) if g.customProperty(s.GROUP_MARK) == str(s.project.path)), None)

    def _tree_added(self, parent, index_from, index_to):
        # a moved layer is a new tree node: give Ridge layers their mark again, wherever they went
        QTimer.singleShot(0, self._add_indicators)
        if getattr(self, "_busy_now", False) or getattr(self, "_importing", False):
            return
        group = self._ridge_group()
        if group is None or not (parent == group or _inside(parent, group)):
            return
        for i in range(index_from, index_to + 1):
            node = parent.children()[i]
            lyr = getattr(node, "layer", lambda: None)()
            if lyr is not None and not lyr.customProperty("ridge/role"):
                QTimer.singleShot(0, lambda lyr=lyr: self._offer_import(lyr))

    def _offer_when_drawn(self, lyr):
        """An empty layer's edits saved: offered now if something is in it (once)."""
        if QgsProject.instance().mapLayer(lyr.id()) is None or lyr.customProperty("ridge/role"):
            return
        if lyr.featureCount() > 0 and not lyr.customProperty("ridge/offered"):
            lyr.setCustomProperty("ridge/offered", True)
            QTimer.singleShot(0, lambda: self._offer_import(lyr))

    def _offer_import(self, lyr):
        from qgis.core import QgsWkbTypes
        from qgis.PyQt.QtWidgets import QInputDialog

        from .compat import is_point_cloud, is_vector

        s = self.session
        if s is None or s.project is None or QgsProject.instance().mapLayer(lyr.id()) is None:
            return
        try:
            if is_vector(lyr) and lyr.featureCount() == 0 and not lyr.customProperty("ridge/asked_empty"):
                # a new, empty layer (Fen 261130: a polyline layer made in the Ridge group came in with
                # nothing, and what he drew in it after never did): Ridge asks once it has something
                lyr.setCustomProperty("ridge/asked_empty", True)
                self.log(f"“{lyr.name()}” is empty: Ridge offers to add it when you save its first edits")
                lyr.editingStopped.connect(lambda lyr=lyr: self._offer_when_drawn(lyr))
                return
            if is_point_cloud(lyr):
                if (
                    QMessageBox.question(self, "Ridge", f"Add “{lyr.name()}” to the Ridge project as a survey?")
                    != QMessageBox.StandardButton.Yes
                ):
                    return self._move_out(lyr)
                self._ask_survey_and_add(lyr.source(), lyr)
                return
            if not is_vector(lyr):
                QMessageBox.information(
                    self,
                    "Ridge",
                    "Only vector layers and point clouds can be added to a "
                    "Ridge project for now. The layer was moved out of the Ridge group.",
                )
                return self._move_out(lyr)
            options = ["Context (GIS layer with its attributes)"]
            if QgsWkbTypes.geometryType(lyr.wkbType()) == Qgis.GeometryType.Point:
                options.append("Plants (one plant per point)")
            if lyr.customProperty("ridge/new_context"):  # (0.90.0: made as a new context layer: not asked again)
                choice, ok = options[0], True
            else:
                ask = f"Add “{lyr.name()}” to the Ridge project as:"
                choice, ok = QInputDialog.getItem(self, "Ridge", ask, options + ["Don't add it"], 0, False)
            if not ok or choice == "Don't add it":
                return self._move_out(lyr)
            self._importing = True
            if choice.startswith("Plants"):
                fields = [f.name() for f in lyr.fields()]
                field, ok = QInputDialog.getItem(self, "Ridge", "Which field holds the species?", fields, 0, False)
                if not ok:
                    return self._move_out(lyr)
                n = s.import_layer_as_plants(lyr, field)
                self.log(f"Added {n} plants from {lyr.name()}")
            else:
                from .ridge_core import log as ridge_log

                # 0.90.0 (Fen 261217: "When I add a Scratch layer in QGIS and then add it to ridge, it never comes
                # through, it disappears"): what was offered is said, and a layer nothing was read from is kept
                what = (f"“{lyr.name()}”: {lyr.providerType()}, {QgsWkbTypes.displayString(lyr.wkbType())}, "
                        f"{lyr.featureCount()} feature(s), {lyr.crs().authid() or 'no coordinate system'}"
                        f"{', being edited' if lyr.isEditable() else ''}")  # fmt: skip
                n = s.import_layer_as_context(lyr)
                ridge_log.note(f"Added as context: {what}: {n} read")
                if n == 0:
                    QMessageBox.warning(
                        self, "Ridge", f"Nothing could be read from {what}, so it was not added and is left as it is "
                        "Ridge reads points, lines and polygons with a shape; Copy diagnostics says more.",
                    )  # fmt: skip
                    return self._move_out(lyr)
                self.log(f"Added {lyr.name()} as context ({n} features)")
            self.remove_pulled_in([lyr])  # Ridge's own layer replaces it (Fen 261203: no duplicates)
            s.load_layers()
        except Exception as e:
            self._report(e)
            self._move_out(lyr)
        finally:
            self._importing = False
            self.refresh_ui()

    def remove_pulled_in(self, layers):
        """Layers now in the Ridge project leave QGIS's Layers panel, so nothing shows twice (Fen 261203:
        "the original layer is deleted from the QGIS layers so there isn't duplicates"). Only from the
        Layers panel: their files stay just where they are."""
        gone = []
        for lyr in layers:
            try:
                lid, name = lyr.id(), lyr.name()
                ours = bool(lyr.customProperty("ridge/role"))
            except RuntimeError:  # (already gone)
                continue
            if ours:  # (Ridge's own layer, a context layer picked as a TIN's input say: it stays)
                continue
            if QgsProject.instance().mapLayer(lid) is not None:
                QgsProject.instance().removeMapLayer(lid)
                gone.append(name)
        if gone:
            self.log(f"Now in the Ridge project, so taken out of the Layers panel (the files are untouched): "
                     f"{', '.join(gone)}")  # fmt: skip
        return gone

    def _move_out(self, lyr):
        """Put a dropped layer back outside the Ridge group (kept in the QGIS project)."""
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(lyr.id())
        group = self._ridge_group()
        if node is None:
            return
        if group is None or not _inside(node, group):
            node.setItemVisibilityChecked(False)  # added by right-click: leave it in place, switched off
            return
        self._importing = True
        try:
            clone = node.clone()
            root.addChildNode(clone)
            node.parent().removeChildNode(node)
            clone.setItemVisibilityChecked(False)
        finally:
            self._importing = False

    # ------------------------------------------------------------------ right-click in the Layers panel

    def _layer_menu(self, menu):
        """Add 'Add to Ridge project' or 'Remove from Ridge project…' to a layer's context menu."""
        s = self.session
        view = self.iface.layerTreeView() if self.iface else None
        lyr = view.currentLayer() if view is not None else None
        if lyr is None or not (s and s.project):
            return
        role = lyr.customProperty("ridge/role")
        menu.addSeparator()
        if role is None:
            act = menu.addAction("Add to Ridge project")
            act.triggered.connect(lambda: self._offer_import(lyr))
        elif str(role).startswith(("context:", "survey:")):
            act = menu.addAction("Remove from Ridge project…")
            act.triggered.connect(lambda: self._remove_from_project(lyr, role))

    def _remove_from_project(self, lyr, role, name=None):
        """Remove a context layer or survey from the IFC (in the active state), after confirming. 0.99.0
        (Fen 261220): with no layer too (a cloud QGIS couldn't open, or whose file is gone): the bin
        removed nothing then, and said nothing."""
        from .ridge_core import edits
        from .ridge_core import pointclouds as pcs
        from .ridge_core.intake import context

        s = self.session
        name = lyr.name() if lyr is not None else (name or role)  # read now: the layer goes at the rebuild
        if (
            QMessageBox.question(
                self,
                "Ridge",
                f"Remove “{name}” from the Ridge project (iteration "
                f"“{s.state_name()}”)? The QGIS layer is removed too; Save writes it to the IFC.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            if role.startswith("context:"):
                els = context.features(s.project, role.split(":", 1)[1])
            else:
                guid = role.split(":", 1)[1]
                els = [e for e in pcs.point_clouds(s.project) if e.GlobalId == guid]
            for el in els:
                edits.delete(s.project, el, s.sid)
            s.ifc_dirty = True
            s.load_layers()
            self.log(f"Removed {name} from the Ridge project ({len(els)} elements)")
        except Exception as e:
            self._report(e)
        self.refresh_ui()

    def add_point_cloud(self):
        """Pick a point cloud file and add it as a survey."""
        path, _ = QFileDialog.getOpenFileName(self, "Add point cloud", "", "Point clouds (*.laz *.las)")
        if path:
            self._ask_survey_and_add(path)

    def _ask_survey_and_add(self, path, dropped_layer=None):
        from .dialogs import SurveyDialog

        d = SurveyDialog(os.path.basename(path), self)
        if not d.exec():
            if dropped_layer is not None:
                self._move_out(dropped_layer)
            return
        s = self.session
        try:
            from .ridge_core.cloudcrs import OtherCrs

            try:
                s.add_point_cloud(path, d.date.text().strip(), d.note.text().strip(), d.phase.text().strip())
            except OtherCrs as other:  # 0.43 (Fen 261209): an offer to convert a copy, not a refusal
                path = self._convert_cloud(other)
                if path is None:
                    if dropped_layer is not None:
                        self._move_out(dropped_layer)
                    return
                s.add_point_cloud(path, d.date.text().strip(), d.note.text().strip(), d.phase.text().strip())
            if dropped_layer is not None:
                self._move_out(dropped_layer)
            s.load_layers()
            self.log(f"Added {os.path.basename(path)} as a survey (unsaved until you Save)")
        except Exception as e:
            self._report(e)
        self.refresh_ui()

    def _convert_cloud(self, other):
        """Ask, then make the converted copy beside the original with PDAL (cloudcrs). Returns its path, or
        None when not wanted or it couldn't be made (said)."""
        from . import pdal
        from .ridge_core import cloudcrs

        s = self.session
        out = cloudcrs.copy_path(other.path, other.project_epsg)
        ask = (f"{other.path.name} is in EPSG:{other.cloud_epsg}; the project is in EPSG:{other.project_epsg}.\n\n"
               f"Make a converted copy beside it ({out.name}) and add that? Heights are converted too. "
               "The original is not changed.")  # fmt: skip
        if QMessageBox.question(self, "Ridge", ask) != QMessageBox.StandardButton.Yes:
            self.log(f"{other.path.name} not added: it is in another coordinate system and wasn't converted")
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            path, said = cloudcrs.convert(s.project, other.path, pdal.tools(self.log))
        except Exception as e:  # PDAL missing or failed: said
            self._report(e)
            return None
        finally:
            QApplication.restoreOverrideCursor()
        for line in said:
            self.log(line)
        bar = self.iface.messageBar() if self.iface else None
        if bar is not None:
            bar.pushInfo("Ridge", said[0] if said else f"Converted {other.path.name}")
        return str(path)

    def _add_indicators(self):
        if not self.iface or not (self.session and self.session.project):
            return
        try:
            from qgis.gui import QgsLayerTreeViewIndicator
            from qgis.PyQt.QtGui import QIcon
        except ImportError:
            return
        view = self.iface.layerTreeView()
        if view is None:
            return
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icons", "ridge16.png"))
        if not hasattr(self, "_indicators"):
            self._indicators = {}
        root = QgsProject.instance().layerTreeRoot()
        lids = list(self.session.layers.values())
        for by_role in getattr(self.session, "phase_layers", {}).values():
            lids.extend(by_role.values())
        for lid in lids:
            node = root.findLayer(lid)
            if node is None:
                continue
            ind = self._indicators.get(lid)
            if ind is None:
                ind = QgsLayerTreeViewIndicator(view)
                ind.setIcon(icon)
                ind.setToolTip(f"Ridge: stored in {os.path.basename(self.session.path)}")
                self._indicators[lid] = ind
            if ind not in view.indicators(node):  # a moved layer is a new node, without it
                view.addIndicator(node, ind)
            if node.layer() is not None and node.layer().providerType() == "memory":
                hide_scratch_indicator(view, node)

    def _reconnect_if_still_needed(self):
        """The automatic reconnect after a QGIS project opens, run a moment later: skipped when
        Reconnect was already pressed (it would load the IFC twice) or the panel was closed."""
        if getattr(self, "_closed", False) or (self.session and self.session.project):
            return
        self.reconnect()

    def reconnect(self):
        """Reopen the IFC this QGIS project uses, re-linking its saved layers."""
        path, ok = self._project_path()
        if not (ok and path and os.path.exists(path)):
            QMessageBox.warning(self, "Ridge", f"Ridge project not found: {path}")
            return
        s = self._session()

        def adopt_existing_layers():
            # re-link layers saved in the QGIS project so they update in place
            from . import phase_layers

            s.layers = {}
            s.phase_layers = {}
            for lyr in QgsProject.instance().mapLayers().values():
                role = lyr.customProperty("ridge/role")
                if role:
                    s.layers[role] = lyr.id()
            phase_layers.adopt_existing(s)
            s.load_layers()

        self.offer_recovery(path)
        self._run(
            "Reconnecting",
            lambda progress: s.load_file(path, progress),
            done=lambda _: adopt_existing_layers(),
            success=f"Reconnected to {path}",
        )


def _inside(node, group) -> bool:
    """Whether a layer-tree node is somewhere inside group."""
    p = node.parent()
    while p is not None:
        if p == group:
            return True
        p = p.parent()
    return False


def hide_scratch_indicator(view, node):
    """Remove QGIS's "temporary scratch layer" icon from a Ridge layer's row.

    QGIS shows it on every in-memory layer; Ridge's are rebuilt from the IFC, so nothing is
    lost on closing (they also carry skipMemoryLayersCheck, which stops the warning)."""
    try:
        from qgis.core import QgsApplication

        key = QgsApplication.getThemeIcon("/mIndicatorMemory.svg").cacheKey()
    except Exception:
        key = None
    for ind in list(view.indicators(node)):
        tip = ind.toolTip() or ""
        if (key is not None and ind.icon().cacheKey() == key) or "scratch" in tip or "Temporary" in tip:
            view.removeIndicator(node, ind)
