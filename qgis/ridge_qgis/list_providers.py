"""The lists of Ridge's panel in QGIS (0.105.11, out of dock.py: the outside review of 0.102.0's R5, "dock.py split
along the same providers"): what each shared list shows and what its buttons do (see panel_qt.RidgeList). A provider
is given the dock; the standard lists are `_Kept` (ridge_core.listkinds), a list's own exceptions a subclass of it.
"""

from __future__ import annotations

import os

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QWidget,
)

from . import deps, panel_qt
from .ridge_core import log as ridge_log

# ---------------------------------------------------------------------- list providers
# What each shared list shows and what its buttons do (see panel_qt.RidgeList).


class _Provider:
    key = ""  # the list (ridge_core.panel.LIST_HEADERS); its order is kept in the IFC

    def _draw_in(self, role, what):
        lyr = self.s.layer(role)
        if lyr is not None and self.dock.iface is not None:
            self.dock.iface.setActiveLayer(lyr)
            lyr.startEditing()
            self.dock.iface.actionAddFeature().trigger()
            # (0.42, Fen 261209: "The way the system turns on advanced digitizing by default is annoying ... I
            # can turn it on and off manually as needed": no longer switched on here)
        self.dock.result("INFO", what)

    def __init__(self, dock):
        self.dock = dock

    @property
    def s(self):
        return self.dock.session

    def _ok(self):
        return self.s is not None and self.s.project is not None

    def move(self, i, step):
        if self.s.move_in_list(self.key, i, step):
            self.dock.refresh_ui()

    def reorder(self, ids):
        self.s.reorder_list(self.key, ids)

    def remove(self, i):
        pass

    def set_on(self, i, on):
        pass

    def set_option(self, i, key, value):
        pass

    def action(self, i, a):
        pass

    # ---- selecting the list's item on the map and in the Layers panel (RDG request 0.8.6)

    def _draw_inside(self, guid, part, where="inside"):
        """The Area's Inside layer (its Spot elevations or Breaks) made current, editing, with QGIS's add-feature tool
        on: each one drawn asks its height above the Area (0.61.0, Fen 261214: "in QGIS it changes the layer in the
        Layers to Hardscape, but nothing is editable": the panel's redraw after it put the list's row's layer back
        as current, and the add tool was never started). The panel is redrawn first, the layer made current last."""
        try:
            self.s.start_area_inside(guid, where)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.refresh_ui()
        lyr = self.s.layer(f"{where}:{guid}:{part}")
        if lyr is None:
            return self.dock.result("WARNING", "Its layers for spots and break lines couldn't be made: see the "
                                    "diagnostics")  # fmt: skip
        self._select_node(lyr)
        unit = "m" if self.s.project.length_unit.is_metric else "ft"
        if where == "sides":  # (0.80.0) on its sides, between its base edge and its daylight line
            what = (f"Click on its sides to place a spot; type its Height ({unit}, above its slopes; negative: below)"
                    if part == "spot" else
                    f"Draw the break line on its sides, right click to finish; type its Height ({unit}, above its "
                    "slopes; negative: below)")  # fmt: skip
        else:
            what = (f"Click inside the Area to place a spot; type its Height ({unit}, negative: below the Area)"
                    if part == "spot" else
                    f"Draw the break line inside the Area, right click to finish; type its Height ({unit}, negative: "
                    "below the Area)")  # fmt: skip
        self._draw_in(f"{where}:{guid}:{part}", what + ". Then Refresh")
        return None

    def _select_node(self, node_or_layer):
        """Make a layer (or a group) the current one in the Layers panel."""
        iface = self.dock.iface
        if iface is None or node_or_layer is None:
            return
        from qgis.core import QgsMapLayer

        view = iface.layerTreeView()
        if isinstance(node_or_layer, QgsMapLayer):  # (a layer is a QObject: it has children() too)
            view.setCurrentLayer(node_or_layer)
            return
        index = view.layerTreeModel().node2index(node_or_layer)
        if hasattr(view, "proxyModel"):  # QGIS 3.18+: the view shows a filtered model
            index = view.proxyModel().mapFromSource(index)
        view.setCurrentIndex(index)

    def _select_features(self, role, guid, select=False) -> bool:
        """Make the Ridge layer that holds guid current. Returns whether it holds it. select: its feature
        selected too, only for the edit icon (an edit asked for by hand)."""
        from .layers import GUID

        lyr = self.s.layer(role)
        if lyr is None:
            return False
        # 0.42 (Fen 261209: "can you stop the system from automatically selecting the actual geometry in QGIS
        # ever? All I want it to do is go to the layer in the layers"): the layer is made current; nothing is
        # selected on the map (it turned yellow at every refresh, the hardscape's at every save)
        ids = [f.id() for f in lyr.getFeatures() if f.fields().indexOf(GUID) >= 0 and f[GUID] == guid]
        if select:
            lyr.selectByIds(ids)
        self._select_node(lyr)
        return bool(ids)


class _Operations(_Provider):
    """Terrain: the active state's operations (TINs, Areas, Alignments), in the order they run."""

    key = "operations"
    multi_select = True  # several for the rail preview (Fen 0.9.0)
    tools_above_caret = True  # (0.42: Rail Preview and Station Labels above the Operations caret, always there)

    def below_list(self):
        """Rail Preview, for the selected operations (Fen 0.9.0)."""
        from qgis.PyQt.QtWidgets import QWidget

        from .ridge_core import panel

        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(2)
        self.dock.rail_buttons = {}
        b = QPushButton(panel.LABELS["rail_toggle"])
        b.setCheckable(True)
        b.setToolTip(panel.TIPS["rail_toggle"])
        b.clicked.connect(lambda _on=False: self.dock.set_rail_preview("precise"))
        row.addWidget(b)
        self.dock.rail_buttons["precise"] = b
        self.dock._sync_rail_buttons()
        scope = QComboBox()  # (0.34, Fen 261207: the selected operations, or every one shown)
        scope.setObjectName("ridge_rail_scope")
        for k, label in (("selected", "Selected"), ("all", "All shown")):
            scope.addItem(label, k)
        scope.setToolTip(panel.TIPS["rail_scope"])
        scope.activated.connect(lambda _i, c=scope: self.set_rail_scope(c.currentData()))
        row.addWidget(scope)
        self.dock.rail_scope_combo = scope
        lab = QPushButton(panel.LABELS["station_labels"])  # Fen 261122: the stations' labels on and off
        lab.setObjectName("ridge_station_labels")
        lab.setCheckable(True)
        lab.setChecked(bool(self.s.station_labels_on) if self.s else False)
        lab.setToolTip(panel.TIPS["station_labels"])
        lab.toggled.connect(self.set_station_labels)
        row.addWidget(lab)
        self.dock.station_labels_button = lab
        lim = QPushButton(panel.LABELS["grading_limit"])  # 0.60.2 (Fen 261214): the overall limit of grading
        lim.setObjectName("ridge_grading_limit")
        lim.setCheckable(True)
        lim.setChecked(bool(self.s.rails.grading_limit_on) if self.s else False)
        lim.setToolTip(panel.TIPS["grading_limit"])
        lim.toggled.connect(self.set_grading_limit)
        row.addWidget(lim)
        self.dock.grading_limit_button = lim
        # (0.42, Fen 261209: one Stations list, the vertices folded in: no Vertex Labels button; the row is above
        # the Operations caret and always there)
        self.dock.vertex_labels_button = None
        return w

    def set_vertex_labels(self, on):
        if not self._ok():
            return
        self.s.alignments.set_vertex_labels(on)
        self.s.load_stations()  # (the labels are worked out with the stations')

    def set_rail_scope(self, scope):
        """The rail preview for the selected operations or every one shown (0.34)."""
        if not self._ok():
            return
        self.s.rails.set_rail_preview_scope(scope)
        self.dock._update_rail_preview()

    def set_grading_limit(self, on):
        if not self._ok():
            return
        self.s.rails.set_grading_limit(on)
        self.dock._keep_overlay("grading_limit", on)
        self.dock._preview_key = None  # (drawn again now)
        self.dock._update_rail_preview()

    def set_station_labels(self, on):
        if not self._ok():
            return
        self.s.alignments.set_station_labels(on)
        self.dock._keep_overlay("station_labels", on)
        self.s.show_station_labels()

    def sublist(self, i, key):
        """An Alignment's stations, a list of their own under its options (Fen 261122); its vertices under them
        (0.33.4)."""
        if key == "vertices":
            return _Vertices(self.dock, i, self)
        if key == "inside_list":  # (0.68.0) an Area's spots and break lines
            return _InsideList(self.dock, i, self)
        if key == "sides_list":  # (0.80.0) a design's on its sides
            return _SidesList(self.dock, i, self)
        return _Stations(self.dock, i, self)

    def picked(self, ids):
        """The selected rows: the operations the rail preview shows."""
        if not self._ok():
            return
        self.s.rails.set_rail_preview(pick=ids)
        self.dock._update_rail_preview()
        self.show_tools(ids)

    def show_tools(self, ids):
        """Rail preview and Station Labels only for the operations that use them (Fen 261203)."""

        del ids  # (0.42: the row is always there, above the Operations caret)

    def items(self):
        if not self._ok():
            return []
        from .tin_layers import TinLayers

        out = self.s.operation_items()
        for it in out:
            if it.kind == "TIN":
                it.shown = TinLayers(self.s, self.s.project.model.by_guid(it.id)).shown()
            elif it.kind == "balance":  # a Balance try: no layers of its own (its result is the terrain)
                it.shown = None
            else:  # an Area or a Linear: its line on the map (RDG request 0.8.7)
                it.shown = self.s.line_shown(it.id)
        return out

    def set_shown(self, i, on):
        from . import styles
        from .ridge_core import grading
        from .tin_layers import TinLayers

        el = self.s.project.model.by_guid(i)
        if grading.kind_of(el) is None:
            TinLayers(self.s, el).set_shown(on)
            return
        self.s.set_line_shown(i, on)
        for role in ("areas", "linears"):
            lyr = self.s.layer(role)
            if lyr is not None:
                styles.set_hidden(lyr, self.s.hidden_lines)
        if self.s.layer("stations") is not None:  # a hidden Linear's stations hidden too
            self.s.load_stations()

    def edit(self, i):
        """Double-click on the kind icon (RDG request 0.8.7): the Area's or Alignment's layer in
        editing with it selected and the vertex tool on; a TIN's breaks layer in editing."""
        from .ridge_core import grading

        el = self.s.project.model.by_guid(i)
        kind = grading.kind_of(el)
        if kind is not None:
            role = "areas" if kind == grading.AREA else "linears"
            self._select_features(role, i, select=True)  # (asked for by hand: the one place it is selected)
            lyr = self.s.layer(role)
        else:
            lyr = self.s.layer(f"tin:{i}:break")
            self._select_node(lyr)
        if lyr is None:
            return
        lyr.startEditing()
        iface = self.dock.iface
        if iface is not None:
            iface.setActiveLayer(lyr)  # (0.105.53: the vertex tool is no longer switched on: the tool is yours)
        self.dock.result("INFO", f"Editing {lyr.name()}: change it, then Refresh")

    def select(self, i):
        from .ridge_core import grading
        from .tin_layers import TinLayers

        el = self.s.project.model.by_guid(i)
        kind = grading.kind_of(el)
        if self.s.picked_operation != i:  # (0.61.0) its vertices labelled, as in Blender
            self.s.picked_operation = i
            try:
                self.s.load_vertex_labels()
            except Exception as e:  # never in the way of picking it
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, "the picked operation's vertex labels")
        if kind is not None:  # Fen (0.8.8): go to its layer in the Layers panel; the map's selection stays
            self._select_node(self.s.layer("areas" if kind == grading.AREA else "linears"))
            return True
        self._select_node(TinLayers(self.s, el).find_group())
        return True

    def rename(self, i, name):
        if self.s.rename_operation(i, name):
            self.s.load_layers()  # the TIN's group takes the new name
            self.dock.result("INFO", f"Renamed to “{name}”")

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .panel_qt import theme_icon
        from .ridge_core import panel

        # RDG request 0.8.6: TIN (from one or more layers, or none to draw), Area, Linear
        m = QMenu(button)
        for kind, label, fn in (
            ("TIN", panel.LABELS["add_tin"], self._add_tin_from_layers),
            ("Area", panel.LABELS["add_area"], self._add_area),
            ("Linear", panel.LABELS["add_linear"], self._add_linear),
            ("Wall", panel.LABELS["add_wall"], self._add_wall),
            ("Target", panel.LABELS["add_target"], self._add_target),
        ):
            act = m.addAction(label, fn)
            ic = theme_icon(panel.KIND_ICONS.get(kind, ("/mActionAddPolyline.svg",))[0])
            if ic is not None:
                act.setIcon(ic)
            act.setToolTip(panel.TIPS[f"add_{kind.lower()}"])
        m.setToolTipsVisible(True)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_tin_from_layers(self, guid=None):
        from .dialogs import TinInputsDialog

        d = TinInputsDialog(self.dock, name=None if guid else "")
        if not d.exec():
            return
        if guid is None and not d.sources():  # no layer ticked: an empty TIN to draw in
            self.s.add_tin(d.name_edit.text().strip() if d.name_edit and d.name_edit.text().strip() else "Drawn")
            self.s.load_layers()
            self.dock.result("INFO", "TIN added: draw breaks and spot elevations in its layers, then Refresh")
            self.dock.refresh_ui()
            return
        try:
            if guid is None:
                guid = self.s.add_tin(d.name())
            counts = self.s.add_tin_inputs(guid, d.sources())
        except Exception as e:
            return self.dock._report(e)
        self.dock.remove_pulled_in(
            [lyr for lyr, _z in d.sources() if not lyr.customProperty("ridge/role")]
        )  # (no duplicates: Fen 261203; Ridge's own context layers stay)
        self.s.load_layers()
        self.dock.result("WARNING" if counts.get("far") else "INFO", self.s.tin_inputs_message(counts))
        self.dock.refresh_ui()

    def _add_area(self):
        self._draw_in("areas", "Draw the Area in the Areas layer (type its elevation, or leave it empty for the "
                      "ground's), then Refresh")  # fmt: skip

    def _add_target(self):
        self._draw_in("targets", "Draw the target line in the Targets layer; then choose it in an Area's or a "
                      "Alignment's options (Sides: Target line)")  # fmt: skip

    def _add_wall(self):
        """0.48 (Fen 261211: "add 'Retaining wall' along side Alignment, Area, etc in the main add menu")."""
        self.s.alignments.pending_walls += 1
        self._draw_in("linears", "Draw the retaining wall in the Alignments layer, between the operations it "
                      "divides (below them in the list), then Refresh")  # fmt: skip

    def _add_linear(self):
        self.s.alignments.pending_walls = 0  # (an Alignment asked for: not a wall)
        self._draw_in("linears", "Draw the Alignment in the Alignments layer (it takes the terrain's heights, or the "
                      "heights you type on its vertices), then Refresh")  # fmt: skip

    def move(self, i, step):
        self.s.move_operation(i, step)

    def reorder(self, ids):
        if self.s.reorder_operations(ids):
            self.dock.result("INFO", "Order changed: Refresh to rebuild the terrain")

    def remove(self, i):
        if panel_qt.ask(self.dock, f"Remove this operation from “{self.s.state_name()}”?"):
            self.s.remove_operation(i)
            self.s.load_layers()
            self.dock.refresh_ui()

    def set_on(self, i, on):
        self.s.set_operation_enabled(i, on)
        self.dock.result("INFO", ("Switched on" if on else "Switched off") + ": Refresh to rebuild the terrain")

    def options(self, i):
        return self.s.operation_options(i)

    def set_option(self, i, key, value):
        from .ridge_core import tin

        if key == "boundary":  # the TIN's Boundary dropdown (RDG request 0.8.5)
            if value == tin.BOUNDARY_ADD:
                return self._add_tin_boundary(i)
            if value == tin.BOUNDARY_DRAW:  # its Boundary layer in editing, the add tool on
                self._draw_in(f"tin:{i}:boundary", "Draw the TIN's outline in its Boundary layer, then Refresh")
                self.dock.refresh_ui()  # the dropdown goes back to what is in use
                return None
            if value == tin.BOUNDARY_AUTO:
                self.s.set_operation_option(i, key, value)
                self.s.ifc_dirty = True
                self.s.load_layers()
                self.dock.result("INFO", "Automatic boundary: Refresh to rebuild the TIN with it")
                self.dock.refresh_ui()
            return None
        new = self.s.set_operation_option(i, key, value)
        if new != i:  # an iteration made its own copy (Base keeps the original)
            self.s.load_layers()
            self.dock.refresh_ui()
        elif key in ("ZMode", "StartFrom", "StartElevation", "Offset", "Fillet", "Resample", "StartStation"):
            from qgis.PyQt.QtCore import QTimer

            def redraw():  # the line's heights, its stations and their options (a profile's fields)
                self.s.load_layers()
                self.dock.lists[self.key]._selected(sync=False)

            QTimer.singleShot(0, redraw)
        self.dock._update_rail_preview()  # Fen (0.8.8): the preview follows a change of settings

    def _profile(self, guid, new):
        from .dialogs import ProfileDialog
        from .ridge_core import panel

        values = self.s.alignments.profile_of(guid)
        d = ProfileDialog(values, new, self.dock, panel.unit_text(self.s.project))
        if not d.exec():
            return None
        try:
            self.s.alignments.save_profile(guid, d.values(), new)
        except Exception as e:
            return self.dock._report(e)
        name = d.values()["name"]
        what = f"Cross-section “{name}” made and chosen" if new else f"Cross-section “{name}” changed"
        self.dock.result("INFO", what + ": Refresh to regrade")
        self.s.load_layers()
        self.dock.refresh_ui()
        self.dock._update_rail_preview()
        return None

    def _add_tin_boundary(self, guid):
        from .dialogs import TinInputsDialog

        d = TinInputsDialog(self.dock, name=None, boundary_only=True)
        if not d.exec() or not d.sources():
            return
        try:
            counts = self.s.add_tin_boundary(guid, [lyr for lyr, _field in d.sources()])
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        left = f" {counts['skipped']} lines that aren't closed were left out." if counts["skipped"] else ""
        if counts["boundary"]:
            self.dock.result(
                "INFO", f"TIN boundary added ({counts['boundary']}).{left} Refresh to regrade inside it."
            )
        else:
            self.dock.result("WARNING", f"No boundary added: the layer has no polygons or closed lines.{left}")
        self.dock.refresh_ui()

    # ---- a Linear's stations (0.10.0)

    def stations_changed(self, old, new, what):
        """After a station change: the map and the list (an iteration's edit made a copy: its row
        is picked instead). 0.33.4 (Fen 261207: "Each refresh seems to take about 5 seconds"): only the
        grading lines and the stations drawn again, unless an iteration made a copy."""
        self.dock.result("INFO", what)
        if new != old:
            self.s.load_layers()
        else:
            self.s.reload_grading_lines()
        self.dock.refresh_ui()
        lst = self.dock.lists.get(self.key)
        if lst is not None:
            if new != old:
                lst.select_id(new)
            lst._selected(sync=False)  # the table and the picked station's options, as they are now
        return new

    def action(self, i, a):
        if a in ("profile_new", "profile_edit"):
            return self._profile(i, a == "profile_new")
        if a in ("grade_vertices", "grade_new_vertices"):  # (0.33.3; 0.44 the new vertices only, and asked first)
            ask = self.s.alignments.vertex_stations_warning(i) if a == "grade_vertices" else ""
            if (
                ask
                and QMessageBox.question(self.dock, "Stations at every vertex", ask) != QMessageBox.StandardButton.Yes
            ):
                return None
            try:
                new, said = self.s.alignments.grade_at_vertices(i, only_new=a == "grade_new_vertices")
            except Exception as e:
                return self.dock._report(e)
            self.s.load_stations()
            return self.stations_changed(i, new, said)
        if a == "reverse_alignment":  # (0.64.0, Fen 261215)
            try:
                new, said = self.s.alignments.reverse_alignment(i)
            except Exception as e:
                return self.dock._report(e)
            self.s.load_stations()
            return self.stations_changed(i, new, said)
        if a == "profile_view":  # QGIS's own elevation profile along the Linear (0.10.0)
            from .profile_view import open_for

            self.s.load_stations()  # (its designed line up to date)
            return open_for(self.dock, i)
        if a == "area_inside":  # 0.59.0: an Area's spots and break lines inside it, drawn in its Inside layers
            try:
                said = self.s.start_area_inside(i)
            except Exception as e:
                return self.dock._report(e)
            self.s.load_layers()
            lyr = self.s.layer(f"inside:{i}:spot")
            if lyr is not None:
                from qgis.utils import iface

                if iface is not None:
                    iface.setActiveLayer(lyr)
                lyr.startEditing()
            self.dock.result("INFO", said)
            self.dock.refresh_ui()
            return None
        if a in ("area_spot", "area_break"):  # 0.61.0: straight into drawing in the Area's Inside layer
            return self._draw_inside(i, "spot" if a == "area_spot" else "break")
        if a in ("sides_spot", "sides_break"):  # 0.80.0: on a design's sides
            return self._draw_inside(i, "spot" if a == "sides_spot" else "break", "sides")
        if a == "tin_boundary":
            return self._add_tin_boundary(i)
        if a == "tin_inputs":
            return self._add_tin_from_layers(i)
        if a == "tin_check":
            try:
                self.dock.result("INFO", self.s.check_tin(i))
            except Exception as e:
                self.dock._report(e)
            return None
        if a == "tin_downsample":
            if (
                QMessageBox.question(
                    self.dock,
                    "Ridge",
                    "Convert this TIN's curves (drawn in Blender) into polylines? They become editable "
                    "here, but lose their curve handles: in Blender they come back as straight segments.",
                )
                == QMessageBox.StandardButton.Yes
            ):
                n = self.s.downsample_curves(i)
                self.s.load_layers()
                self.dock.result("INFO", f"{n} curves converted to polylines")
                self.dock.refresh_ui()
        return None


class _Stations(_Provider):
    """An Alignment's stations (Fen 261122: a list like the others, under the Alignment's options): the
    station, its id and name; its options below. In order along the line, so no ▲ ▼."""

    key = "stations"

    def __init__(self, dock, guid, operations):
        super().__init__(dock)
        self.guid, self.operations = guid, operations

    def items(self):
        return self.s.alignments.station_items(self.guid) if self._ok() else []

    def picked(self, ids):
        if ids:
            self.s.station_pick = ids[0]

    def options(self, i):
        return self.s.alignments.station_options(self.guid, i)

    def set_option(self, i, key, value):

        try:
            new = self.s.alignments.set_station_value(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        QTimer.singleShot(0, lambda: self.operations.stations_changed(self.guid, new, "Station changed"))
        return new

    def add(self, button=None):
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["station_add"], self.add_typed)
        m.addAction(panel.LABELS["station_click"], self.add_by_clicking)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()) if button is not None else QCursor.pos())

    def action(self, i, a):
        """+ and the pencil beside a station's Cross-section (Fen 261125)."""
        if a not in ("profile_new", "profile_edit"):
            return None
        from .dialogs import ProfileDialog
        from .ridge_core import panel

        new = a == "profile_new"
        d = ProfileDialog(
            self.s.alignments.station_profile_of(self.guid, i), new, self.dock, panel.unit_text(self.s.project)
        )
        if not d.exec():
            return None
        try:
            guid = self.s.alignments.save_station_profile(self.guid, i, d.values(), new)
        except Exception as e:
            return self.dock._report(e)
        name = d.values()["name"]
        what = f"Cross-section “{name}” made and chosen here" if new else f"Cross-section “{name}” changed"
        return self.operations.stations_changed(self.guid, guid, what + ": Refresh to regrade")

    def add_typed(self):
        from .dialogs import StationDialog
        from .ridge_core import panel

        d = StationDialog(
            self.s.alignments.station_dialog(self.guid), True, self.dock, panel.unit_text(self.s.project)
        )
        if not d.exec():
            return None
        try:
            new = self.s.alignments.add_station(self.guid, d.values())
        except Exception as e:
            return self.dock._report(e)
        return self.operations.stations_changed(self.guid, new, "Station added")

    def add_by_clicking(self):
        from .station_tool import StationTool

        return StationTool.start(self.dock, self.guid)

    def remove(self, i):
        try:
            new = self.s.alignments.remove_station(self.guid, i)
        except Exception as e:
            return self.dock._report(e)

        QTimer.singleShot(0, lambda: self.operations.stations_changed(self.guid, new, "Station removed"))
        return new


class _Vertices(_Provider):
    """An Alignment's vertices (0.33.4, Fen 261207), under its stations: each vertex's station, elevation and
    slope from the one before; its Elevation and Slope below; a straight grade between two of them. No + or
    delete: the vertices are drawn on the map."""

    key = "vertices"

    def __init__(self, dock, guid, operations):
        super().__init__(dock)
        self.guid, self.operations = guid, operations

    def items(self):
        return self.s.alignments.vertex_items(self.guid) if self._ok() else []

    def picked(self, ids):
        if ids:
            self.s.vertex_pick = ids[0]

    def options(self, i):
        return self.s.alignments.vertex_options(self.guid, i)

    def _changed(self, new, what):

        def later():
            try:  # (never an error out of a Qt timer: it stops QGIS)
                self.dock.result("INFO", what)
                if new != self.guid:
                    self.s.load_layers()
                else:
                    self.s.reload_grading_lines()
                self.dock.refresh_ui()
                lst = self.dock.lists.get(self.operations.key)
                if lst is not None and new != self.guid:
                    lst.select_id(new)
            except Exception as e:  # never silently
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, "redrawing after a vertex changed")

        QTimer.singleShot(0, later)
        return new

    def set_option(self, i, key, value):
        try:
            new = self.s.alignments.set_vertex_value(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        if key in ("even_from", "even_to"):
            return new
        return self._changed(new, f"Vertex V{i} changed: Refresh to regrade")

    def action(self, i, a):
        if a != "vertex_even":
            return None
        try:
            new, said = self.s.alignments.even_grade(self.guid, i)
        except Exception as e:
            return self.dock._report(e)
        return self._changed(new, said)


class _PointClouds(_Provider):
    """Point Clouds: one row per survey; the eye shows or hides its layer."""

    key = "point_clouds"

    def items(self):
        from .ridge_core import panel

        if not self._ok():
            return []
        out = panel.point_cloud_items(self.s.project, self.s.sid)
        for it in out:
            it.shown = self.dock._layer_visible(f"survey:{it.id}")
        return out

    def add(self, button):
        """+: a point cloud layer already open in QGIS (RDG request 0.8.5); Open picks a file."""
        from qgis.PyQt.QtWidgets import QMenu

        from .compat import is_point_cloud

        clouds = [
            lyr
            for lyr in QgsProject.instance().mapLayers().values()
            if is_point_cloud(lyr) and not lyr.customProperty("ridge/role")
        ]
        if not clouds:  # (Fen 261130: "nothing happens": straight to choosing a file)
            self.dock.result("INFO", "No point cloud layer is open in QGIS: choose a file")
            return self.open_file(button)
        m = QMenu(button)
        for lyr in sorted(clouds, key=lambda x: x.name().lower()):
            m.addAction(lyr.name(), lambda lyr=lyr: self.dock._ask_survey_and_add(lyr.source()))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def open_file(self, button):
        self.dock.add_point_cloud()

    def remove(self, i):
        name = next((it.name for it in self.items() if it.id == i), None)
        self.dock._remove_from_project(self.s.layer(f"survey:{i}"), f"survey:{i}", name)

    def set_shown(self, i, on):
        self.dock._show_layers((f"survey:{i}",), on)

    def options(self, i):
        """How it's shown, kept in the IFC (0.18.6, Fen 261130): drawn so in Blender; QGIS shows
        its points as QGIS's own point cloud layer."""
        return self.s.plants.point_cloud_options(i)  # (0.42: no settings here; a line says they are Blender's)

    def set_option(self, i, key, value):
        self.s.plants.set_point_cloud_option(i, key, value)

    def sublist(self, i, key):
        return _CloudHidden(self.dock, i, self)  # (0.105.56: its hidden areas, a list of their own)

    def picked(self, ids):
        if ids:  # (a polygon drawn in the Hidden areas layer hides an area of the cloud picked here)
            self.s.cloud_hidden_for = ids[0]

    # 0.105.49 (Fen 261224: "an option under point clouds to add polygon(s) that hide areas of the point cloud"):
    # drawn on the map, or the selected polygon; the last or all shown again. The cloud's layer is a copy without
    # them, made by PDAL (`layers._cleared`)
    def action(self, i, a):
        if a == "cloud_hide_draw":
            from .rect_tool import PolygonTool

            class Outline(PolygonTool):
                HINT = "Click the corners of the area to hide; double-click, right-click or Enter ends. Esc cancels"

            return Outline.start(self.dock, lambda corners: self.hide_corners(i, corners))
        if a == "cloud_hide_selected":
            return self.hide_selected(i)
        if a in ("cloud_show_last", "cloud_show_all"):
            return self._hidden(i, lambda: self.s.plants.show_cloud_areas(i, every=a == "cloud_show_all"))
        return super().action(i, a)

    def hide_corners(self, i, corners):
        """An area drawn on the map (its corners in the map's coordinates) hidden."""
        import shapely

        p = self.s.project
        return self._hidden(
            i, lambda: self.s.plants.hide_cloud_area(i, shapely.Polygon([p.to_local_xy(x, y) for x, y in corners]))
        )

    def hide_selected(self, i):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        gs = [shapely.force_2d(shapely.from_wkt(f.geometry().asWkt())) for f in feats]
        gs = [g for g in gs if g.geom_type in ("Polygon", "MultiPolygon")]
        if not gs:
            self.dock.result("WARNING", "Select a polygon first (in any layer): the points inside it are hidden")
            return None
        outline = self.s.project.geom_to_local(shapely.union_all(gs))
        return self._hidden(i, lambda: self.s.plants.hide_cloud_area(i, outline))

    def _hidden(self, i, change):
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QApplication

        try:
            said = change()
        except ValueError as e:
            self.dock.result("WARNING", str(e))
            return None
        except Exception as e:
            return self.dock._report(e)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)  # (PDAL writes the copy: a while on a large scan)
        try:
            self.s.refresh_point_clouds()
        except Exception as e:
            self.dock._report(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.dock.result("INFO", said)
        lst = self.dock.lists.get("point_clouds")
        if lst is not None:
            lst.refresh()
            lst.select_id(i)
        self.dock._update_status()
        return said


class _Objects(_Provider):
    """Entourage and Objects: elements made in Blender; follow ground here, delete here."""

    key = "objects"

    def items(self):
        from .ridge_core import panel

        return panel.object_items(self.s.project, self.s.sid) if self._ok() else []

    def dialog(self):
        from .dialogs import EntourageDialog

        return EntourageDialog(
            self.dock,
            self.dock.iface.activeLayer() if self.dock.iface else None,
            metric=self.s.project.length_unit.is_metric,
        )

    def add(self, button, dialog=None):
        """+: a placeholder block (RDG request 0.6.7: entourage could only be added in Blender)."""

        from .ridge_core import objects
        from .ridge_core.project import Chunk
        from .ridge_core.sampling import GradeSampler

        if not self._ok():
            return
        d = dialog or self.dialog()
        if dialog is None and not d.exec():
            return
        g = d.outline()
        if g is None:
            self.dock.result("WARNING", "No entourage added: choose a polygon or a point for its outline")
            return
        local = self.s.project.geom_to_local(g)  # (with the map scale: 0.11.1)
        name = d.name.text().strip() or "Placeholder"
        objects.add_block(
            self.s.project, Chunk.ENTOURAGE, name, local, d.height.value(), GradeSampler(self.s.project, self.s.sid),
            self.s.sid, kind=d.kind_key(),
        )  # fmt: skip
        self.s.ifc_dirty = True
        self.s.load_layers()
        self.dock.result("INFO", f"Placeholder “{name}” added: swap it for a model in Blender")
        self.dock.refresh_ui()

    def remove(self, i):
        from .ridge_core import edits

        if panel_qt.ask(self.dock, f"Delete this object in “{self.s.state_name()}”?"):
            edits.delete(self.s.project, self.s.project.model.by_guid(i), self.s.sid)
            self.s.ifc_dirty = True
            self.s.load_layers()
            self.dock.refresh_ui()

    def options(self, i):
        from .ridge_core import panel

        return panel.object_options(self.s.project, i, self.s.sid)  # described once for both apps

    def set_option(self, i, key, value):
        from .ridge_core import panel

        panel.set_object_option(self.s.project, i, key, value, self.s.sid)
        self.s.ifc_dirty = True
        if key == "kind":  # its IFC class changed: show the new description
            self.dock.refresh_ui()


class _Context(_Provider):
    """Context: GIS layers stored in the IFC; the eye shows or hides each."""

    key = "context"

    def items(self):
        from .ridge_core import panel

        if not self._ok():
            return []
        out = panel.context_items(self.s.project)
        for it in out:
            it.shown = self.dock._layer_visible(f"context:{it.id}")
            lyr = self.s.layer(f"context:{it.id}")
            it.info = f"{lyr.featureCount()}" if lyr is not None else ""
        return out

    def add(self, button):
        """+: the layer selected in the Layers panel, or a new context layer to draw in (0.90.0, Fen 261217: "under
        context qgis add, there could be an option to just make a new context layer directly in ridge")."""
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        menu = QMenu(self.dock)
        sel = menu.addAction(panel.LABELS["context_add_selected"])
        sel.setToolTip(panel.TIPS["context_add_selected"])
        new = menu.addAction(panel.LABELS["context_new"])
        new.setToolTip(panel.TIPS["context_new"])
        menu.setToolTipsVisible(True)
        self._menu = menu
        at = button.mapToGlobal(button.rect().bottomLeft()) if button is not None else QCursor.pos()
        chosen = menu.exec(at) if not getattr(self, "_choose", None) else self._choose(menu, sel, new)
        if chosen is new:
            return self.new_layer()
        if chosen is not sel:
            return
        view = self.dock.iface.layerTreeView() if self.dock.iface else None
        lyr = view.currentLayer() if view is not None else None
        if lyr is None or lyr.customProperty("ridge/role"):
            QMessageBox.information(
                self.dock, "Ridge", "Select a vector layer that isn't part of Ridge in the Layers panel first."
            )
            return
        self.dock._offer_import(lyr)

    KINDS = (("Polygon", "Polygons"), ("LineString", "Lines"), ("Point", "Points"))

    def new_layer(self, name=None, kind=None):
        """A new context layer: named, of a kind, empty and being edited in the Ridge group. Its first saved edits
        make it a context layer of the project (a context layer is its shapes: there is none with nothing in it)."""
        from qgis.core import QgsProject, QgsVectorLayer
        from qgis.PyQt.QtWidgets import QInputDialog

        if name is None:
            name, ok = QInputDialog.getText(self.dock, "Ridge", "The new context layer's name:", text="Context")
            if not ok or not name.strip():
                return None
            labels = [lab for _k, lab in self.KINDS]
            pick, ok = QInputDialog.getItem(self.dock, "Ridge", f"“{name}” holds:", labels, 0, False)
            if not ok:
                return None
            kind = self.KINDS[labels.index(pick)][0]
        name = name.strip()
        lyr = QgsVectorLayer(f"{kind}?crs=EPSG:{self.s.project.epsg}&field=name:string", name, "memory")
        lyr.setCustomProperty("ridge/asked_empty", True)
        lyr.setCustomProperty("ridge/new_context", True)  # (its first saved edits: added as context, unasked)
        self.dock._importing = True  # (made here: not offered as a layer dropped in)
        try:
            QgsProject.instance().addMapLayer(lyr, False)
            group = self.dock._ridge_group()
            (group or QgsProject.instance().layerTreeRoot()).insertLayer(0, lyr)
        finally:
            self.dock._importing = False
        lyr.editingStopped.connect(lambda lyr=lyr: self.dock._offer_when_drawn(lyr))
        lyr.startEditing()
        if self.dock.iface is not None:
            self.dock.iface.setActiveLayer(lyr)
        self.dock.result("INFO", f"“{name}” is ready to draw in: save its edits and it becomes a context layer")
        return lyr

    def open_file(self, button):
        """Open: a GIS file added as context (RDG request 0.8.5)."""
        from qgis.core import QgsVectorLayer

        path, _ = QFileDialog.getOpenFileName(
            self.dock,
            "Add context",
            "",
            "GIS files (*.shp *.gpkg *.geojson *.json *.kml *.gml *.tab *.csv);;All files (*)",
        )
        if not path:
            return
        lyr = QgsVectorLayer(path, os.path.splitext(os.path.basename(path))[0], "ogr")
        if not lyr.isValid():
            self.dock.result("ERROR", f"{os.path.basename(path)} couldn't be read as a GIS layer")
            return
        try:
            n = self.s.import_layer_as_context(lyr)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.result("INFO", f"Added {lyr.name()} as context ({n} features; unsaved until you Save)")
        self.dock.refresh_ui()

    def remove(self, i):
        name = next((it.name for it in self.items() if it.id == i), None)
        self.dock._remove_from_project(self.s.layer(f"context:{i}"), f"context:{i}", name)

    def set_shown(self, i, on):
        self.dock._show_layers((f"context:{i}",), on)

    def options(self, i):
        from .layers import QgsWkbTypes_name

        lyr = self.s.layer(f"context:{i}")
        v = self.s.context_options(i)  # how Blender draws it (0.19)
        if lyr is not None:
            v.lines = [f"{lyr.featureCount()} features", f"Geometry: {QgsWkbTypes_name(lyr)}"] + v.lines
        return v

    def set_option(self, i, key, value):
        try:
            self.s.set_context_option(i, key, value)
        except Exception as e:
            return self.dock._report(e)
        if key in ("KeepBelow", "AlwaysAbove"):  # (0.45, 0.105.23: the layer order again)
            self.s.lines_on_top()
        self.dock.refresh_ui()
        return None


class _Conflicts(_Provider):
    """Working Together's Conflicts (0.21, Fen 261202): what both versions changed; theirs kept,
    yours set aside. Use mine puts yours back; Keep theirs (or the bin) takes it off the list."""

    key = "conflicts"

    def items(self):
        return self.s.together.conflict_items() if self._ok() else []

    def options(self, i):
        return self.s.together.conflict_options(i)

    def action(self, i, a):
        if a not in ("conflict_mine", "conflict_theirs"):
            return None
        try:
            msg = self.s.together.settle_conflict(i, a == "conflict_mine")
        except Exception as e:
            return self.dock._report(e)
        if a == "conflict_mine":
            self.s.load_layers()
        self.dock.result("INFO", msg)
        self.dock.refresh_ui()
        return None

    def remove(self, i):
        return self.action(i, "conflict_theirs")


class _Cad(_Provider):
    """Linked CAD drawings (0.19, Fen 261201): read only, shown as context, read again when they change."""

    key = "cad"

    def items(self):
        if not self._ok():
            return []
        msgs = [m for m in getattr(getattr(self.s, "cad", None), "cad_messages", ()) if m]
        if hasattr(self.dock, "cad_note"):
            self.dock.cad_note.setText("\n".join(msgs[:3]))
            self.dock.cad_note.setVisible(bool(msgs))
        return self.s.kept_items(self.key)

    def sublist(self, i, key):
        return _CadLayers(self.dock, i)

    def open_file(self, button):
        path, _ = QFileDialog.getOpenFileName(self.dock, "Link a CAD drawing", "", "AutoCAD drawings (*.dwg)")
        if not path:
            return
        try:
            guid = self.s.kept_add(self.key, "cad_link", path)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.result("INFO", "; ".join(m for m in self.s.cad.cad_messages if m) or "Drawing linked")
        self.dock.refresh_ui()
        self.dock.lists["cad"].select_id(guid)

    def remove(self, i):
        self.s.kept_remove(self.key, i)
        self.s.load_layers()
        self.dock.result("INFO", "Drawing unlinked (the drawing itself is untouched)")
        self.dock.refresh_ui()

    def set_shown(self, i, on):
        from . import cad_layers

        self.s.set_item_hidden("cad", i, not on)
        g = cad_layers.find_group(i)
        if g is not None:
            g.setItemVisibilityChecked(bool(on))

    def options(self, i):
        return self.s.kept_options(self.key, i)

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.refresh_ui()
        return None

    def action(self, i, a):
        if a == "cad_reread":
            try:
                said = self.s.kept_action(self.key, i, a)
            except Exception as e:
                return self.dock._report(e)
            self.s.load_layers()
            self.dock.result("INFO", said or "The drawing was read again")
            self.dock.refresh_ui()
        return None


class _CadLayers(_Provider):
    """A linked drawing's own layers (Fen 261201: "the DWGs own layer ... an option to turn layers
    on and off"), each with what it has and its color; Blender's look for each in its options."""

    key = "cad_layers"

    def __init__(self, dock, guid):
        super().__init__(dock)
        self.guid = guid

    def items(self):
        return self.s.cad.cad_layer_items(self.guid) if self._ok() else []

    def set_shown(self, i, on):
        self.s.cad.set_cad_layer_shown(self.guid, i, on)
        self.s.load_layers()

    def options(self, i):
        return self.s.cad.cad_layer_options(self.guid, i)

    def set_option(self, i, key, value):
        try:
            self.s.cad.set_cad_layer_option(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        return None


class _CloudHidden(_Provider):
    """A point cloud's hidden areas (0.105.56, Fen 261224: "under a carrot menu 'Hide Areas', and have this be a
    list with our standard list functions that you can add and subtract items from either by drawing, or by
    selecting a polygon. And they should be editable"): its + draws one or takes the polygon selected, its bin
    shows one again, its Edit puts its outline into editing in the Hidden areas layer."""

    key = "cloud_hidden"

    def __init__(self, dock, guid, clouds):
        super().__init__(dock)
        self.guid, self.clouds = guid, clouds

    def items(self):
        return self.s.plants.cloud_hidden_items(self.guid) if self._ok() else []

    def options(self, i):
        return None

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["cloud_hide_draw"], lambda: self.clouds.action(self.guid, "cloud_hide_draw"))
        m.addAction(panel.LABELS["cloud_hide_selected"], lambda: self.clouds.action(self.guid, "cloud_hide_selected"))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def remove(self, i):
        return self.clouds._hidden(self.guid, lambda: self.s.plants.remove_cloud_hidden(i))


class _XSections(_Provider):
    """The project's cross-sections (0.34, Fen 261207): + copies the selected one under a new name, the bin asks
    first when something uses it; its settings, then its pieces (a list of their own) in its options."""

    key = "xsections"

    def items(self):
        return self.s.kept_items(self.key) if self._ok() else []

    def options(self, i):
        return self.s.kept_options(self.key, i)

    def sublist(self, i, key):
        return _XSectionPieces(self.dock, i, self)

    def action(self, i, a):
        """Save to office, Bring into project, Update from office (0.43: the office library standard)."""
        if not str(a).startswith("xsection_"):
            return None
        if a == "xsection_push":
            from .panel_qt import ask

            if not ask(self.dock, f"Write “{i}” to the office library? Other projects then use this version."):
                return None
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        from .ridge_core import panel

        name = str(i)[len(panel.OFFICE_ROW) :] if str(i).startswith(panel.OFFICE_ROW) else str(i)
        self._changed(name, said)
        return None

    def _changed(self, name, what):
        self.s.load_layers()
        self.dock.result("INFO", what)
        self.dock.refresh_ui()
        self.dock.lists["xsections"].select_id(name)
        self.dock._update_rail_preview()

    def add(self, button=None):
        try:
            name = self.s.kept_add(self.key, "xsection_add", self.dock.lists["xsections"].current_id())
        except Exception as e:
            return self.dock._report(e)
        self._changed(name, f"Cross-section “{name}” added: its base, pieces and slopes in its options")
        return name

    def rename(self, i, name):
        return self.set_option(i, "name", name)

    def set_option(self, i, key, value):
        try:
            name = self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        n = self.s.xsections.xsection_users(name)
        self._changed(name, f"Cross-section “{name}” changed" + (": Refresh to regrade" if n else ""))
        return None

    def remove(self, i):
        from .panel_qt import ask
        from .ridge_core import panel

        if str(i).startswith(panel.OFFICE_ROW):  # (only in the office library: nothing of the project's to delete)
            self.dock.result("WARNING", "That one is only in the office library: nothing in this project to delete")
            return None
        n = self.s.xsections.xsection_users(i)
        if n and not ask(
            self.dock,
            f"{n} Area{'' if n == 1 else 's'} and Alignment{'' if n == 1 else 's'} use “{i}”: "
            "delete it anyway? They get the default cross-section, its stations none.",
        ):
            return None
        try:
            self.s.kept_remove(self.key, i)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.result("INFO", f"Cross-section “{i}” deleted" + (": Refresh to regrade" if n else ""))
        self.dock.refresh_ui()
        return None


class _XSectionPieces(_Provider):
    """A cross-section's pieces outward from its base, in order (0.34): + offers a swale, a retaining wall, a
    curb or a shoulder; ▲ ▼ move one across."""

    key = "xsection_pieces"

    def __init__(self, dock, name, parent):
        super().__init__(dock)
        self.name, self.parent = name, parent

    def items(self):
        return self.s.xsections.xsection_piece_items(self.name) if self._ok() else []

    def options(self, i):
        return self.s.xsections.xsection_piece_options(self.name, i)

    def _changed(self, k, what):
        self.s.load_layers()
        n = self.s.xsections.xsection_users(self.name)
        self.dock.result("INFO", what + (": Refresh to regrade" if n else ""))
        self.dock.refresh_ui()
        self.dock.lists["xsections"].select_id(self.name)
        sub = getattr(self.dock.lists["xsections"], "sub", None)
        if sub is not None and k is not None:
            sub.select_id(str(k))
        self.dock._update_rail_preview()

    def add(self, button=None):
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import xsections

        m = QMenu(button)
        for kind in xsections.KINDS:
            m.addAction(xsections.KIND_NAMES[kind], lambda kind=kind: self._add(kind))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()) if button is not None else QCursor.pos())
        return None

    def _add(self, kind):
        from .ridge_core import xsections

        try:
            k = self.s.xsections.add_xsection_piece(self.name, kind)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k, f"{xsections.KIND_NAMES[kind]} added to “{self.name}”")
        return str(k)

    def move(self, i, step):
        try:
            k = self.s.xsections.move_xsection_piece(self.name, i, step)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k, "Piece moved")
        return None

    def set_option(self, i, key, value):
        try:
            k = self.s.xsections.set_xsection_piece_option(self.name, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k, "Piece changed")
        return None

    def remove(self, i):
        try:
            k = self.s.xsections.remove_xsection_piece(self.name, i)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k, "Piece removed")


class _Hardscape(_Provider):
    """Hardscape (0.12, Fen 261123): Linear and Area paving with IFC material layers, following a
    Linear or Area of the grading (by its id) or a line or polygon of its own."""

    key = "hardscape"

    def action(self, i, a):
        if a != "assembly_from_own":
            return None
        try:
            said = self.s.assemblies.assembly_action(i, a)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_layers()
        self.dock.refresh_ui()
        self.dock.result("INFO", said)
        self.dock.go_lib("assemblies", getattr(self.s, "last_assembly", ""))  # (its layers are edited there)
        return None

    def sublist(self, i, key):
        """Its own stations (0.18, Fen 261125), a list under its options."""
        return _HardscapeStations(self.dock, i, self)

    def items(self):
        if not self._ok():
            return []
        out = self.s.hardscape.hardscape_items()
        for it in out:  # the eye (Fen 261125: it wasn't there): shown unless hidden, as the IFC keeps it
            it.shown = not self.s.item_hidden(self.key, it.id)
        return out

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        if self.s.hardscape.wall_row(i) is not None:  # (0.39) a retaining wall's row: its outline
            self.s.load_retaining_walls()
        else:
            self.s.load_hardscape()

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .panel_qt import theme_icon
        from .ridge_core import grading, panel

        m = QMenu(button)
        for shape, kind in (("Linear", grading.LINEAR), ("Area", grading.AREA)):
            sub = m.addMenu(f"{shape} hardscape following…")
            ic = theme_icon(panel.KIND_ICONS[shape][0])
            if ic is not None:
                sub.setIcon(ic)
            arms = grading.elements(self.s.project, kind, self.s.sid)
            for el in arms:
                tag = grading.tag_of(el)
                sub.addAction(
                    f"{tag}  {el.Name or ''}", lambda _=False, t=tag, sh=shape, n=el.Name: self._add(sh, t, n)
                )
            if not arms:
                sub.addAction(f"(no {shape}s yet)").setEnabled(False)
        m.addSeparator()
        m.addAction("Linear hardscape from the selected line", lambda: self._add_selected("Linear"))
        m.addAction("Area hardscape from the selected polygon", lambda: self._add_selected("Area"))
        m.addSeparator()  # 0.46 (Fen 261210): stairs, free-standing or in an Alignment
        m.addAction("Stairs from the selected line (walking up or down it)", lambda: self._add_selected("Stairs"))
        m.addAction("Stairs in the selected Alignment, between its two selected stations", self._add_stairs_between)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_stairs_between(self):
        op = self.dock.lists["operations"].current_id() if "operations" in self.dock.lists else None
        lst = self.dock.lists.get("stations")
        picked = list(lst.selected_ids()) if lst is not None else []
        try:
            guid = self.s.hardscape.add_stairs_between(op, *(picked + ["", ""])[:2])
        except Exception as e:
            self.dock.result("WARNING", str(e))
            return None
        self.s.load_hardscape()
        self.dock.refresh_ui()
        self.dock.lists["hardscape"].select_id(guid)
        self.dock.result("INFO", "Stairs added between the two stations: Refresh to build them")
        return guid

    def _add(self, shape, follows="", name="", coords=None, **settings):
        named = f"{name or shape} paving" if follows else (name or "")
        guid = self.s.hardscape.add_hardscape(shape, named, follows, coords, **settings)
        self.s.load_hardscape()
        self.dock.refresh_ui()
        self.dock.lists["hardscape"].select_id(guid)
        self.dock.result("INFO", "Hardscape added: its layers and width are in its options")
        return guid

    def _add_selected(self, shape):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        if not feats:
            self.dock.result("WARNING", "Select a line or polygon first (in any layer), then try again")
            return None
        g = self.s.project.geom_to_local(shapely.force_2d(shapely.from_wkt(feats[0].geometry().asWkt())))
        if g.geom_type.startswith("Multi"):
            g = max(g.geoms, key=lambda q: q.length)
        if shape == "Area":
            if g.geom_type != "Polygon":
                self.dock.result("WARNING", f"The selected feature is a {g.geom_type}; an Area needs a polygon")
                return None
            coords = list(g.exterior.coords)[:-1]
            return self._add("Area", coords=coords, name=_feature_name(feats[0]) or "Area hardscape")
        if g.geom_type != "LineString":
            self.dock.result("WARNING", f"The selected feature is a {g.geom_type}; an Alignment needs a line")
            return None
        if shape == "Stairs":  # (0.46)
            return self._add("Stairs", coords=list(g.coords), name=_feature_name(feats[0]) or "Stairs", Width=4.0)
        return self._add("Linear", coords=list(g.coords), name=_feature_name(feats[0]) or "Linear hardscape",
                         Width=4.0)  # fmt: skip

    def remove(self, i):
        if self.s.hardscape.wall_row(i) is not None:  # (0.39) a retaining wall: taken out where it is made, said why
            try:
                self.s.hardscape.remove_hardscape(i)
            except ValueError as e:
                self.dock.result("WARNING", str(e))
            return
        if panel_qt.ask(self.dock, "Remove this hardscape?"):
            self.s.hardscape.remove_hardscape(i)
            self.s.load_hardscape()
            self.dock.refresh_ui()

    def rename(self, i, name):
        if self.s.hardscape.rename_hardscape(i, name):
            self.s.load_hardscape()

    def options(self, i):
        return self.s.hardscape.hardscape_options(i)

    def set_option(self, i, key, value):
        if self.s.hardscape.wall_row(i) is not None:  # (0.39) a retaining wall's row: its cross-section's piece
            try:
                self.s.hardscape.set_hardscape_option(i, key, value)
            except Exception as e:
                return self.dock._report(e)
            self.s.load_retaining_walls()
            self.dock.result("INFO", "Wall changed (its cross-section's piece): Refresh to regrade the ground "
                                     "beside it")  # fmt: skip
            self.dock.refresh_ui()
            return None
        new = self.s.hardscape.set_hardscape_option(i, key, value)
        self.s.load_hardscape()
        if new != i:  # an iteration's copy
            self.dock.refresh_ui()
            self.dock.lists["hardscape"].select_id(new)

    def picked(self, ids):
        if ids:
            if not self._select_features("hardscape", ids[0]):
                self._select_features("retaining_walls", ids[0])  # (0.39: a retaining wall's row)
            # 0.30 (Fen 261205): the assembly it is built with is the one picked in the assemblies list
            aid = self.s.assemblies.assembly_of_selected(ids[0])
            lst = self.dock.lists.get("assemblies_hardscape")
            if aid and lst is not None and lst.current_id() != aid:
                lst.select_id(aid)


class _Soils(_Provider):
    """Soils (0.27, Fen 261204): the soil survey's units over the site, and the test pits dug on it. The standard
    list (0.105.11): all through `kept_*`."""

    key = "soils"

    def items(self):
        if not self._ok():
            return []
        out = self.s.kept_items(self.key)
        for it in out:
            it.shown = not self.s.item_hidden(self.key, it.id)
        return out

    def options(self, i):
        v = self.s.kept_options(self.key, i)
        if hasattr(self.dock, "soil_said"):  # (0.31: what the picked soil says is in Info, at the bottom)
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, self.dock.show_soils)
        return v

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        self.s.load_soils()

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        m = QMenu(button)
        from .ridge_core import panel

        for how, fn in (("soil_pit_selected", self.add_selected), ("soil_pit_click", self.add_by_click)):
            m.addAction(panel.LABELS[how], fn).setToolTip(panel.TIPS[how])
        m.setToolTipsVisible(True)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def add_at(self, x, y):
        """A test pit at a place (local x, y)."""
        guid = self.s.kept_add(self.key, "soil_pit_click", (x, y))
        self._changed(guid)
        self.dock.result("INFO", "Test pit added with the soil survey's horizons there: type over them below")
        return guid

    def add_selected(self):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        if not feats:
            self.dock.result("WARNING", "Select a point first (in any layer), then try again")
            return None
        g = self.s.project.geom_to_local(shapely.force_2d(shapely.from_wkt(feats[0].geometry().asWkt())))
        c = g.centroid
        return self.add_at(c.x, c.y)

    def add_by_click(self):
        from .rect_tool import Line2Tool

        class OneClick(Line2Tool):
            HINT = "Click where the test pit was dug. Esc to cancel"

            def click_at(tool, x, y) -> bool:  # noqa: N805 (the tool; self is the list's provider)
                tool.stop()
                tool.done([(float(x), float(y))])
                return True

        def done(pts):
            a, _b = _Sections._to_local(self, [pts[0], pts[0]])
            self.add_at(*a)

        return OneClick.start(self.dock, done)

    def _changed(self, guid=None):
        self.s.load_soils()
        self.dock.refresh_ui()
        if guid:
            self.dock.lists["soils"].select_id(guid)

    def remove(self, i):
        if panel_qt.ask(self.dock, "Remove this from the project's soils?"):
            self.dock.result("INFO", self.s.kept_remove(self.key, i))
            self._changed()

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.s.load_soils()

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            self.dock.result("WARNING", str(e))
        self.s.load_soil_results()
        self.dock.show_soils()
        _refresh_later(self.dock.lists["soils"])

    def picked(self, ids):
        if ids:
            self._select_features("soil_units", ids[0]) or self._select_features("test_pits", ids[0])


class _Materials(_Provider):
    """Lib › Materials (0.44, Fen 261210): what assemblies' layers are made of; each one's color, pattern or picture
    and scale, with a preview; the office library's too. The standard list (0.105.11): all through `kept_*`."""

    key = "materials"

    def items(self):
        return self.s.kept_items(self.key) if self._ok() else []

    def options(self, i):
        return self.s.kept_options(self.key, i) if self._ok() else None

    def add(self, button=None):
        lst = self.dock.lists.get("materials")
        like = lst.selected_ids()[0] if lst is not None and lst.selected_ids() else ""
        try:
            name = self.s.kept_add(self.key, "material_add", like)
        except Exception as e:
            return self.dock._report(e)
        self._after(name, f"“{name}” added: its color, pattern and scale are below")
        return name

    def remove(self, i):
        try:
            said = self.s.kept_remove(self.key, i)
        except ValueError as e:
            self.dock.result("WARNING", str(e))
            return
        self._after(None, said)

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self._after(name, f"Renamed to “{name}”")

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except ValueError as e:
            self.dock.result("WARNING", str(e))
            return
        self._redraw_hardscape()
        lst = self.dock.lists.get("materials")
        if lst is not None:
            from qgis.PyQt.QtCore import QTimer

            # (the preview and the picture's line; nothing if the project closed meanwhile: 0.47, an error raised
            # in Qt's event loop aborts the process)
            QTimer.singleShot(0, lambda: lst._selected(sync=False) if self._ok() else None)

    def action(self, i, a):
        if a == "material_picture":
            from qgis.PyQt.QtWidgets import QFileDialog

            path, _f = QFileDialog.getOpenFileName(self.dock, "A picture of the material", "",
                                                   "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp)")  # fmt: skip
            if path:
                self.set_option(i, "picture", path)
            return None
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        self._redraw_hardscape()
        self._after(i, said)
        return None

    def _redraw_hardscape(self):
        try:
            if hasattr(self.s, "load_hardscape"):
                self.s.load_hardscape()
        except Exception as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "redrawing the hardscape in its materials' colors")

    def _after(self, name, said):
        self.dock.refresh_ui()
        if name and "materials" in self.dock.lists:
            self.dock.lists["materials"].select_id(name)
        if said:
            self.dock.result("INFO", said)


class _Phases(_Provider):
    """Phases as a list in General (0.45, Fen 261210: "Standard lists with their options below, which can be
    reordered, and have a check mark that only allows one to be selected at a time")."""

    key = "phases"

    def items(self):
        return self.s.phase_items() if self._ok() else []

    def options(self, i):
        return self.s.phase_options(i) if self._ok() else None

    def add(self, button):
        self.dock.new_phase()

    def remove(self, i):
        if i != self.s.phase_id():
            self.dock._switch_phase(i)
        self.dock.delete_phase()

    def rename(self, i, name):
        if self.s.rename_phase(i, name):
            self.dock.result("INFO", f"Renamed to “{name}” (unsaved until you Save)")
            self.dock.refresh_ui()

    def set_on(self, i, on):
        if on:
            self.dock._switch_phase(i)
        else:  # (one is always shown: its tick stays)
            self.dock.refresh_ui()

    def set_option(self, i, key, value):
        try:
            self.s.set_phase_option(i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self.dock.result("INFO", "Phase changed (unsaved until you Save)")

    def move(self, i, step):
        try:
            if self.s.move_in_list(self.key, i, step):
                self.dock.refresh_ui()
        except ValueError as e:
            self.dock.result("ERROR", str(e))


class _States(_Provider):
    """The shown phase's Design states as a list in General (0.45): Base, then each iteration with those made
    from it indented under it."""

    key = "states"

    def items(self):
        return self.s.state_items() if self._ok() else []

    def options(self, i):
        return self.s.state_options(i) if self._ok() else None

    def add(self, button):
        self.dock.new_state()

    def remove(self, i):
        if i != self.s.sid:
            self.dock._switch_state(i)
        self.dock.delete_state()

    def rename(self, i, name):
        if self.s.rename_state(i, name):
            self.dock.result("INFO", f"Renamed to “{name}” (unsaved until you Save)")
            self.dock.refresh_ui()

    def set_on(self, i, on):
        if on:
            self.dock._switch_state(i)
        else:
            self.dock.refresh_ui()

    def action(self, i, a):
        if a == "promote":
            if i != self.s.sid:
                self.dock._switch_state(i)
            self.dock.promote()


class _Spots(_Provider):
    """Labels › Spot elevations (0.45, Fen 261210): points labelled with the elevation of what is on top there. The
    standard list (0.105.10: listkinds.Spots, through the session's kept_*); QGIS's own: its + (a click on the map,
    or the vertex or station selected) and its layer drawn again after a change."""

    key = "spots"

    def items(self):
        return self.s.kept_items("spots") if self._ok() else []

    def options(self, i):
        return self.s.kept_options("spots", i) if self._ok() else None

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["spot_click"], self.click_on_map).setToolTip(panel.TIPS["spot_click"])
        m.addAction(panel.LABELS["spot_on_selected"], self.on_selected).setToolTip(panel.TIPS["spot_on_selected"])
        m.setToolTipsVisible(True)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def click_on_map(self):
        from .rect_tool import PointTool

        return PointTool.start(self.dock, self.add_at)

    def add_at(self, xy):
        """A click on the map (map coordinates) as a new free spot."""
        import shapely
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject

        canvas = self.dock.iface.mapCanvas() if self.dock.iface else None
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.s.project.epsg}")
        if canvas is not None and canvas.mapSettings().destinationCrs() != crs:
            tr = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(), crs, QgsProject.instance())
            q = tr.transform(QgsPointXY(*xy))
            xy = (q.x(), q.y())
        g = self.s.project.geom_to_local(shapely.Point(xy))
        return self._added(self.s.kept_add("spots", "spot_click", g))

    def on_selected(self):
        """On the vertex or station selected in Terrain Operations (the operation's own lists)."""
        op = self.dock.lists["operations"].current_id() if "operations" in self.dock.lists else None
        at = None
        for key in ("vertices", "stations"):
            lst = self.dock.lists.get(key)
            if lst is not None and lst.current_id():
                at = lst.current_id()
                break
        if not op or not at:
            self.dock.result("WARNING", "Select a terrain operation's vertex or station first (Geo › Terrain "
                                        "Operations), then add the spot on it")  # fmt: skip
            return None
        try:
            return self._added(self.s.kept_add("spots", "spot_on_selected", (op, at)))
        except ValueError as e:
            self.dock.result("WARNING", str(e))
            return None

    def _added(self, guid):
        self.s.load_spot_elevations()
        self.dock.refresh_ui()
        self.dock.lists["spots"].select_id(guid)
        self.dock.result("INFO", "Spot elevation added: it follows the design (unsaved until you Save)")
        return guid

    def remove(self, i):
        self.s.kept_remove("spots", i)
        self.s.load_spot_elevations()
        self.dock.refresh_ui()
        self.dock.result("INFO", "Spot elevation removed")

    def rename(self, i, name):
        if self.s.kept_rename("spots", i, name):
            self.s.load_spot_elevations()
            self.dock.result("INFO", f"Renamed to “{name}”")

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option("spots", i, key, value)
        except (ValueError, KeyError) as e:
            return self.dock.result("WARNING", str(e))
        self.s.load_spot_elevations()
        self.dock.lists["spots"].refresh()


class _Notes(_Provider):
    """Views › Dimensions and Leaders (0.105.36, Fen 261223). The standard list (listkinds.Dimensions, Leaders,
    through the session's kept_*); QGIS's own: its + (clicks on the map), Place again, and its layer drawn again
    after a change."""

    key = ""
    kind = ""
    word = ""

    def items(self):
        return self.s.kept_items(self.key) if self._ok() else []

    def options(self, i):
        return self.s.kept_options(self.key, i) if self._ok() else None

    def _tool(self):
        from .rect_tool import DimensionTool, LeaderTool

        return DimensionTool if self.kind == "dimension" else LeaderTool

    def add(self, button):
        return self._tool().start(self.dock, self.add_at)

    def _local(self, pts):
        """Map clicks as local points, and how near a click snaps (about ten pixels of the map)."""
        import shapely
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject

        canvas = self.dock.iface.mapCanvas() if self.dock.iface else None
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.s.project.epsg}")
        tol = None
        out = []
        tr = None
        if canvas is not None:
            if canvas.mapSettings().destinationCrs() != crs:
                tr = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(), crs, QgsProject.instance())
            else:
                tol = 10.0 * float(canvas.mapUnitsPerPixel())
        for xy in pts:
            if tr is not None:
                q = tr.transform(QgsPointXY(*xy))
                xy = (q.x(), q.y())
            g = self.s.project.geom_to_local(shapely.Point(xy))
            out.append((float(g.x), float(g.y)))
        return out, tol

    def add_at(self, pts, text=None):
        """Clicks on the map (map coordinates) as a new dimension or leader."""
        pts, tol = self._local(pts)
        try:
            guid = self.s.kept_add(self.key, f"{self.kind}_click", {"points": pts, "tol": tol})
        except ValueError as e:
            self.dock.result("WARNING", str(e))
            return None
        if self.kind == "leader":
            if text is None:
                text = self._ask_text()
            if text:
                self.s.kept_set_option(self.key, guid, "LeaderText", text)
        self._redraw()
        self.dock.refresh_ui()
        self.dock.lists[self.key].select_id(guid)
        self.dock.result("INFO", f"{self.word} added (unsaved until you Save)")
        return guid

    def _ask_text(self) -> str:
        from qgis.PyQt.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(self.dock, "Leader", "Its text:")
        return text.strip() if ok else ""

    def again_at(self, i, pts):
        pts, tol = self._local(pts)
        try:
            self.s.annotations.place_again(i, pts, tol)
        except ValueError as e:
            return self.dock.result("WARNING", str(e))
        self._redraw()
        self.dock.lists[self.key].refresh()
        self.dock.result("INFO", f"{self.word} placed again (unsaved until you Save)")
        return None

    def action(self, i, a):
        if a in ("dimension_again", "leader_again"):
            return self._tool().start(self.dock, lambda pts: self.again_at(i, pts))
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        self._redraw()
        self.dock.lists[self.key].refresh()
        self.dock.result("INFO", said)
        return None

    def _redraw(self):
        self.s.load_notes(kinds=(self.kind,))

    def remove(self, i):
        self.s.kept_remove(self.key, i)
        self._redraw()
        self.dock.refresh_ui()
        self.dock.result("INFO", f"{self.word} removed")

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self._redraw()
            self.dock.result("INFO", f"Renamed to “{name}”")

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except (ValueError, KeyError) as e:
            return self.dock.result("WARNING", str(e))
        self._redraw()
        self.dock.lists[self.key].refresh()
        return None


class _Dimensions(_Notes):
    key, kind, word = "dimensions", "dimension", "Dimension"


class _Leaders(_Notes):
    key, kind, word = "leaders", "leader", "Leader"


class _Habitat(_Provider):
    """Habitat Pattern (0.47; ridge_core.habitat): Settings and summary, the woodland patches, the vernal pools. The
    standard list (0.105.10: listkinds.Habitat); QGIS's own: its layer drawn again after a change."""

    key = "habitat"

    def items(self):
        return self.s.kept_items("habitat") if self._ok() else []

    def options(self, i):
        return self.s.kept_options("habitat", i) if self._ok() else None

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option("habitat", i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self.s.load_habitat()
        self.dock.lists["habitat"].refresh()
        return None

    def action(self, i, a):
        if a != "habitat_work_out":
            return None

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            said = self.s.kept_action("habitat", i, a)
        except Exception as e:
            return self.dock._report(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.s.load_habitat()
        self.dock.lists["habitat"].refresh()
        self.dock.result("INFO", said)
        return None


class _Kept(_Provider):
    """The standard list (0.71.0, Fen 261215: "a standard list that has all the standard features, that each list
    calls"): every list of ridge_core.listkinds, drawn and worked the one same way; a list's exceptions are a
    subclass's few overrides (Work Areas: how its + asks and its dot switches the mask)."""

    APP_ONLY = {"plan_camera"}  # (buttons that are Blender's own: not shown here)

    def __init__(self, dock, key):
        super().__init__(dock)
        self.key = key

    def items(self):
        from .ridge_core import listkinds

        out = self.s.kept_items(self.key) if self._ok() else []
        if listkinds.get(self.key).eyes:  # (0.74.0: each row's eye, as the project keeps it)
            for it in out:
                it.shown = not self.s.item_hidden(self.key, it.id)
        return out

    def options(self, i):
        v = self.s.kept_options(self.key, i)
        if v is not None:
            v.buttons = [(a, label) for a, label in v.buttons if a not in self.APP_ONLY]
        return v

    def _changed(self, said=None):

        self.dock.kept_shown(self.key)
        QTimer.singleShot(0, lambda: self.dock.lists[self.key].refresh() if self.key in self.dock.lists else None)
        if said:
            self.dock.result("INFO", said)
        self.dock._update_status()

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed()
        return None

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.dock.result("INFO", f"Renamed to “{name}”")

    def remove(self, i):
        try:
            said = self.s.kept_remove(self.key, i)
        except ValueError as e:  # (0.105.11: a list that says why it can't)
            self.dock.result("WARNING", str(e))
            return
        if said:
            self._changed(said if isinstance(said, str) else "Removed")

    def set_on(self, i, on):
        """The dot: this one used, and the list's switch on; taken off: none used."""
        self.s.kept_use(self.key, i if on else "")
        box = self.dock.sections.get(self.dock.KEPT_SECTION.get(self.key, ""))
        if on and box is not None and box.isCheckable() and not box.isChecked():
            box.setChecked(True)  # (which draws it)
        self._changed(self.s.kept_used_said(self.key, box.isChecked() if box is not None else True))

    def action(self, i, a):
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        self._changed(said)
        return None

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import listkinds, panel

        m = QMenu(button)
        for how in listkinds.get(self.key).adds:
            act = m.addAction(panel.LABELS[how], lambda h=how: self.dock.kept_add(self.key, h))
            act.setToolTip(panel.TIPS.get(how, ""))
        m.setToolTipsVisible(True)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))


class _Ponds(_Kept):
    """Geo › Water (0.95.0): the standard list; Run SWMM installs SWMM (pyswmm) first when it isn't, and both of its
    buttons wait with the busy cursor."""

    def __init__(self, dock, key="ponds"):
        _Kept.__init__(self, dock, key)  # (0.95.0: Lib › Textures too: its Download waits the same way)

    def set_shown(self, i, on):
        """A pond's eye (0.97.0, Fen 261219: "each 'type' of water needs to have an eye"): kept in the IFC; the
        water drawn again."""
        self.s.set_item_hidden(self.key, i, not on)
        self._changed()

    def action(self, i, a):

        from .ridge_core import swmm

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if a == "water_swmm" and not swmm.available():
                self.dock.result("INFO", "Installing SWMM (pyswmm) into Ridge's dependencies…")
                deps.install_optional(self.dock.log if hasattr(self.dock, "log") else print)
            return _Kept.action(self, i, a)
        finally:
            QApplication.restoreOverrideCursor()


class _WindStudies(_Kept):
    """Geo › Wind (0.103.0): the studies; each one's eye its heat map; Run the study in the background (overnight:
    QGIS stays usable), its progress in its options; run again while it runs to stop it."""

    def __init__(self, dock):
        _Kept.__init__(self, dock, "wind_studies")

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        self._changed()

    def action(self, i, a):
        if a != "wind_run":
            from qgis.PyQt.QtCore import Qt
            from qgis.PyQt.QtWidgets import QApplication

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                return _Kept.action(self, i, a)
            finally:
                QApplication.restoreOverrideCursor()
        from . import wind_qgis

        try:
            said = wind_qgis.start(self.dock, i)
        except Exception as e:
            return self.dock._report(e)
        self._changed(said)
        return None


class _WorkAreas(_Kept):
    """Work areas (0.44, Fen 261210: "make them a list, where you can save multiple work areas, using our standard
    list features ... only one would be on at a time, so there would be a checkbox next to each that would only
    allow one selection ... a plus sign (giving the options for how to draw (set from selected, draw new, property
    line) and a delete trash can")."""

    key = "work_areas"

    def __init__(self, dock):
        _Kept.__init__(self, dock, "work_areas")  # (0.71.0: the standard list; its + and dot its own)

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        for label, tip, act in (
            ("work_area_set_new", "work_area_set_new", self.dock.work_area_set),
            ("work_area_draw", "work_area_draw", self.dock.work_area_draw),
            ("work_area_property", "work_area_property", self.dock.work_area_from_property),
        ):
            a = m.addAction(panel.LABELS[label], act)
            a.setToolTip(panel.TIPS[tip])
        m.setToolTipsVisible(True)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def remove(self, i):
        if self.s.workareas.remove_work_area(i):
            self._after("Work area removed")

    def rename(self, i, name):
        if self.s.workareas.rename_work_area(i, name):
            self.dock.result("INFO", f"Renamed to “{name}”")
            self.dock._update_work_area()

    def set_on(self, i, on):
        """The tick: this one used (and the Work Area on), the others not; its tick taken off: none used."""
        self.s.workareas.use_work_area(i if on else "")
        if on:
            self._after(None, switch=True)
        else:
            self._after(None)

    def _after(self, said, switch=False):

        box = self.dock.sections.get("work_area")
        if switch and box is not None and not box.isChecked():
            box.setChecked(True)  # (which draws it)
        else:
            self.dock.set_work_area_on(box.isChecked() if box is not None else False)
        QTimer.singleShot(
            0, lambda: self.dock.lists["work_areas"].refresh() if "work_areas" in self.dock.lists else None
        )  # fmt: skip  (the other rows' ticks)
        if said:
            self.dock.result("INFO", said)
        self.dock._update_status()


class _Sections(_Kept):
    """Sections (0.26, Fen 261204; the standard list 0.74.0): section lines drawn on the map; each one's drawing as a
    PDF, and its line in QGIS's own Elevation Profile. Its rows and options are the standard list's; what follows is
    QGIS's own: its + (drawn on the map), its line layer redrawn, its bin asking first, its buttons."""

    key = "sections"

    def __init__(self, dock):
        _Kept.__init__(self, dock, "sections")

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        self.s.load_section_lines()

    def _to_local(self, ends):
        """Two map points as local (x, y)."""
        import shapely
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject

        canvas = self.dock.iface.mapCanvas() if self.dock.iface else None
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.s.project.epsg}")
        if canvas is not None and canvas.mapSettings().destinationCrs() != crs:  # (the map in another CRS)
            tr = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(), crs, QgsProject.instance())
            ends = [(q.x(), q.y()) for q in (tr.transform(QgsPointXY(x, y)) for x, y in ends)]
        g = self.s.project.geom_to_local(shapely.LineString(ends))
        return list(g.coords)[0][:2], list(g.coords)[-1][:2]

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["section_new_middle"], self.add_middle)  # (0.36: the same choices as Blender)
        m.addAction(panel.LABELS["section_new_draw"], self.draw_on_map)
        m.addAction(panel.LABELS["section_new_selected"], self.add_selected)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _switch_on(self):
        """Section Views starts switched off (0.38); a section added turns it on, so its line is seen."""
        box = self.dock.sections.get("sections")
        if box is not None and not box.isChecked():
            box.setChecked(True)
        self.s.sections.sections_on = True

    def add_middle(self):
        """A section through the middle of the model (0.36, Fen 261208), to move or draw again."""
        try:
            guid = self.s.sections.add_middle_section()
        except Exception as e:
            return self.dock._report(e)
        self._switch_on()
        self.s.load_section_lines()
        self.dock.refresh_ui()
        self.dock.lists["sections"].select_id(guid)
        self.dock.result("INFO", "Section line added through the middle of the model: move its ends in its "
                         "layer, or draw it again; the side it faces and its depth are in its options")  # fmt: skip
        return guid

    def draw_on_map(self, again=None):
        """Two clicks on the map: a new section, or (again: a GlobalId) that one's line drawn again."""
        from .rect_tool import Line2Tool

        return Line2Tool.start(self.dock, lambda ends: self.add_ends(ends, again))

    def add_ends(self, ends, again=None):
        from .ridge_core.sectionviews import SectionError

        try:
            a, b = self._to_local(ends)
            if again:
                self.s.sections.set_section_line(again, a, b)
                guid = again
            else:
                guid = self.s.sections.add_section(a, b)
                self._switch_on()
        except SectionError as e:
            self.dock.result("WARNING", str(e))
            return None
        self.s.load_section_lines()
        self.dock.refresh_ui()
        self.dock.lists["sections"].select_id(guid)
        self.dock.result("INFO", "Section line drawn: the side it faces and its depth are in its options")
        return guid

    def add_selected(self):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        g = shapely.force_2d(shapely.from_wkt(feats[0].geometry().asWkt())) if feats else None
        if g is not None and g.geom_type.startswith("Multi"):
            g = max(g.geoms, key=lambda q: q.length)
        if g is None or g.geom_type != "LineString":
            self.dock.result("WARNING", "Select a line first (in any layer), then try again: the section "
                             "follows it, bends and all")  # fmt: skip
            return None
        g = self.s.project.geom_to_local(g)
        guid = self.s.sections.add_section(
            [q[:2] for q in g.coords], None, _feature_name(feats[0]) or None
        )  # (0.31: bends kept)
        self._switch_on()
        self.s.load_section_lines()
        self.dock.refresh_ui()
        self.dock.lists["sections"].select_id(guid)
        return guid

    def remove(self, i):
        if panel_qt.ask(self.dock, "Remove this section line?"):
            self.s.kept_remove(self.key, i)
            self.s.load_section_lines()
            self.dock.refresh_ui()

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.s.load_section_lines()

    def set_on(self, i, on):
        pass  # (QGIS draws no cut: its lines are on the map, each with its eye)

    def set_option(self, i, key, value):
        from .ridge_core.sectionviews import SectionError

        try:
            self.s.kept_set_option(self.key, i, key, value)
        except SectionError as e:
            self.dock.result("WARNING", str(e))
        self.s.load_section_lines()

    def picked(self, ids):
        if ids:
            self._select_features("section_lines", ids[0])

    def action(self, i, a):
        from .ridge_core.sectionviews import SectionError

        try:
            if a == "section_flip":
                self.dock.result("INFO", self.s.sections.flip_section(i))
                self.s.load_section_lines()
                _refresh_later(self.dock.lists["sections"])
            elif a == "section_redraw":
                self.draw_on_map(again=i)
            elif a == "section_pdf":
                self.open_pdf(i)
            elif a == "section_dxf":
                self.export_dxf(i)
            elif a == "section_profile":
                self.dock.result(*self.open_profile(i))
        except SectionError as e:
            self.dock.result("WARNING", str(e))

    def _ask_where(self, i, kind, what):
        """Where to save a section's drawing: asked with QGIS's own Save dialog, starting at the project's Ridge
        Files › Drawings. None when it was cancelled. With no window (a test, a script): that place itself."""
        start = self.s.sections.drawing_path(i, kind)
        if self.dock.iface is None:
            return start
        from qgis.PyQt.QtWidgets import QFileDialog

        start.parent.mkdir(parents=True, exist_ok=True)
        got, _f = QFileDialog.getSaveFileName(self.dock, what, str(start), f"{kind.upper()} (*.{kind})")
        return got or None

    def open_pdf(self, i, path=None):
        """Export PDF (0.105.54, Fen 261224: "Can you make the PDF export actually work"): saved where it is
        chosen, on the section's paper, then opened. It was written to a temporary folder and handed to the system
        to open, to be saved again from the viewer."""
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtGui import QDesktopServices

        path = path or self._ask_where(i, "pdf", "Export the section as a PDF")
        if not path:
            return None
        with ridge_log.timed("section drawing"):
            pdf = self.s.sections.section_pdf(i, path=path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf)))
        self.dock.result("INFO", f"Section drawing saved: {pdf}")
        return pdf

    def export_dxf(self, i, path=None):
        """Export DXF (0.105.54): the section's lines at their true size, saved where it is chosen."""
        path = path or self._ask_where(i, "dxf", "Export the section as a DXF")
        if not path:
            return None
        with ridge_log.timed("section DXF"):
            dxf = self.s.sections.section_dxf(i, path)
        self.dock.result("INFO", f"Section DXF saved: {dxf}")
        return dxf

    def open_profile(self, i) -> tuple:
        """The section's line in QGIS's own elevation profile canvas, docked under the map (the one
        an Alignment's Profile view uses): both terrains and the plants within the section's depth.
        Returns (level, what to say)."""
        from .profile_view import SectionProfileView, open_for

        open_for(self.dock, i, SectionProfileView)
        return ("INFO", "The section is in the profile panel under the map: QGIS's own elevation profile, "
                "with the section's depth as how far from the line it looks")  # fmt: skip


class _Assemblies(_Provider):
    """Assemblies (0.26, Fen 261204): the project's named build-ups and the office library's, of one
    use (the caret under Hardscape lists hardscape's, the one under Planting Areas planting's); the
    picked one's cross-section is drawn under the list."""

    key = "assemblies"

    def __init__(self, dock, use):
        super().__init__(dock)
        self.use = use
        self.search = ""
        self.picture = None  # the QLabel the cross-section is drawn in
        self.said = None  # the QLabel under it: each layer and its thickness, then what the rings come to

    def _mine(self):
        self.s.assemblies.assembly_use, self.s.assemblies.assembly_search = self.use, self.search

    def items(self):
        if not self._ok():
            return []
        self._mine()
        return self.s.assemblies.assembly_items()

    def options(self, i):
        show, said = self.s.assemblies.assembly_may_show(i)
        if show != i:  # 0.33 (Fen 261206): the edited one has changes not saved: it stays picked, and that's said
            from qgis.PyQt.QtCore import QTimer

            self.dock.result("WARNING", said)
            QTimer.singleShot(0, lambda: self.list().select_id(show))
        return self.s.assemblies.assembly_options(show)

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS[f"assembly_new_{self.use}"], self.add_new)
        m.addAction(panel.LABELS["assembly_starter"], self.add_starter)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def add_new(self):
        guid = self.s.assemblies.add_assembly(self.use)
        self.dock.refresh_ui()
        self.list().select_id(guid)
        self.dock.result("INFO", "Assembly added: its name and layers are in its options")
        return guid

    def add_starter(self):
        self.dock.result("INFO", self.s.assemblies.add_starter_assemblies())
        self.dock.refresh_ui()

    def list(self):
        return self.dock.lists[f"assemblies_{self.use}"]

    def rename(self, i, name):
        self.set_option(i, "Name", name)

    def set_option(self, i, key, value):
        from .ridge_core import assemblies

        try:
            self.s.assemblies.set_assembly_option(i, key, value)
        except assemblies.AssemblyError as e:
            self.dock.result("WARNING", str(e))
        self._after(i)

    def _after(self, i=None):
        """What uses an assembly follows it: drawn again, the lists told, the same row picked."""
        self.s.load_hardscape()
        self.s.load_planting_areas()
        self.dock.show_ground_rings()
        self.dock.refresh_ui()
        if i is not None:
            self.list().select_id(i)

    def remove(self, i):
        self.action(i, "assembly_remove")

    def action(self, i, a):
        """A button of the picked assembly. Pushing to the office library asks twice (Fen 261204);
        removing asks once."""
        from .ridge_core import assemblies, panel

        if str(i).startswith(panel.OFFICE_ROW) and a == "assembly_remove":
            self.dock.result("INFO", "That one is the office library's: there is nothing of it in this project")
            return
        name = next((it.name for it in self.items() if it.id == i), "this assembly")
        if a == "assembly_push":
            if not panel_qt.ask(self.dock, f"Write “{name}” to the office library, for everyone in the office?"):
                return
            if not panel_qt.ask(self.dock, f"Sure? The office library's “{name}” (if it has one) is replaced."):
                return
        elif a in ("assembly_remove", "assembly_delete") and not panel_qt.ask(
            self.dock, f"Delete “{name}” from this project? What uses it keeps its layers as its own."
        ):
            return
        try:
            said = self.s.assemblies.assembly_action(i, a)
        except (assemblies.AssemblyError, OSError) as e:
            self.dock.result("WARNING", f"{name}: {e}")
            return
        self.dock.result("INFO", said)
        made = self.s.assemblies.assembly_made if a == "assembly_duplicate" else i  # (the new one picked: 0.30)
        self._after(None if a in ("assembly_remove", "assembly_delete", "assembly_pull") else made)

    def sublist(self, i, key):
        """The assembly being edited: its layers, a list of their own (0.31)."""
        return _AssemblyLayers(self.dock, i, self)

    def picked(self, ids):
        if ids:
            self.s.assemblies.assembly_picked(ids[0])  # (0.33: a clean edit closed when another is clicked)
        self.show_section(ids[0] if ids else None)

    def show_section(self, ident):
        """The picked assembly drawn as a cross-section, each layer and its thickness named below."""
        from qgis.PyQt.QtGui import QImage, QPixmap

        from .ridge_core import assemblies

        if self.picture is None:
            return
        rows = self.s.assemblies.assembly_section(ident) if self._ok() and ident else []
        lines = []  # (0.30, Fen 261205: no text under it: the list's own row names its layers now)
        if self._ok() and self.use == assemblies.PLANTING:
            lines += self.s.hardscape.ground_said()
        self.said.setText("\n".join(lines))
        self.said.setVisible(bool(lines))
        self.picture.setVisible(bool(rows))
        if not rows:
            return
        w, h = 256, 96
        raw = assemblies.section_pixels(rows, w, h).tobytes()  # (height, width, 4) of 0 to 255, the top first
        img = QImage(raw, w, h, 4 * w, QImage.Format.Format_RGBA8888)
        self.picture.setPixmap(QPixmap.fromImage(img.copy()))


class _InsideList(_Provider):
    """An Area's spots and break lines (0.68.0, Fen 261215: "a carrot menu above advanced under the areas options
    with a list that I can add, edit, delete"): + asks a spot or a break line and goes straight into drawing."""

    key = "inside_list"

    def __init__(self, dock, guid, parent):
        super().__init__(dock)
        self.guid, self.parent = guid, parent

    def items(self):
        return self.s.area_inside_items(self.guid) if self._ok() else []

    def options(self, i):
        return self.s.area_inside_options(self.guid, i)

    def _changed(self, what, key=None):
        self.s.load_layers()
        self.dock.result("INFO", what + ": Refresh to grade it")
        self.dock.refresh_ui()
        sub = getattr(self.dock.lists.get("operations"), "sub", None)
        if sub is not None and key:
            sub.select_id(key)

    def set_option(self, i, key, value):
        try:
            new = self.s.set_area_inside(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed("Changed inside the Area", new)
        return None

    def add(self, button=None):
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["area_spot"], lambda: self.parent.action(self.guid, "area_spot"))
        m.addAction(panel.LABELS["area_break"], lambda: self.parent.action(self.guid, "area_break"))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()) if button is not None else QCursor.pos())
        return None

    def remove(self, i):
        try:
            self.s.remove_area_inside(self.guid, i)
        except Exception as e:
            return self.dock._report(e)
        self._changed("Removed from inside the Area")
        return None


class _SidesList(_InsideList):
    """A design's spots and break lines on its sides (0.80.0, Fen 261216: "TIN Outside Area", "TIN On Sides")."""

    key = "sides_list"

    def items(self):
        return self.s.area_inside_items(self.guid, "sides") if self._ok() else []

    def options(self, i):
        return self.s.area_inside_options(self.guid, i, "sides")

    def set_option(self, i, key, value):
        try:
            new = self.s.set_area_inside(self.guid, i, key, value, "sides")
        except Exception as e:
            return self.dock._report(e)
        self._changed("Changed on its sides", new)
        return None

    def add(self, button=None):
        from qgis.PyQt.QtGui import QCursor
        from qgis.PyQt.QtWidgets import QMenu

        from .ridge_core import panel

        m = QMenu(button)
        m.addAction(panel.LABELS["area_spot"], lambda: self.parent.action(self.guid, "sides_spot"))
        m.addAction(panel.LABELS["area_break"], lambda: self.parent.action(self.guid, "sides_break"))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()) if button is not None else QCursor.pos())
        return None

    def remove(self, i):
        try:
            self.s.remove_area_inside(self.guid, i, "sides")
        except Exception as e:
            return self.dock._report(e)
        self._changed("Removed from its sides")
        return None


class _HardscapeStations(_Provider):
    """A Linear hardscape's own stations (0.18, Fen 261125): where its width and height change."""

    key = "hardscape_stations"

    def __init__(self, dock, guid, parent):
        super().__init__(dock)
        self.guid, self.parent = guid, parent

    def items(self):
        return self.s.hardscape.hardscape_station_items(self.guid) if self._ok() else []

    def options(self, i):
        return self.s.hardscape.hardscape_station_options(self.guid, i)

    def _changed(self, new, what, key=None):
        self.s.load_hardscape()
        self.dock.result("INFO", what + ": Refresh to rebuild it")
        self.dock.refresh_ui()
        self.dock.lists["hardscape"].select_id(new)
        sub = getattr(self.dock.lists["hardscape"], "sub", None)
        if sub is not None and key:
            sub.select_id(key)

    def set_option(self, i, key, value):
        try:
            new = self.s.hardscape.set_hardscape_station(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self.guid = new
        self._changed(new, "Station changed", i)
        return None

    def add(self, button=None):
        try:
            new, key = self.s.hardscape.add_hardscape_station(self.guid)
        except Exception as e:
            return self.dock._report(e)
        self.guid = new
        self._changed(new, "Station added (its width and offset in its options)", key)
        return key

    def remove(self, i):
        new = self.s.hardscape.remove_hardscape_station(self.guid, i)
        self.guid = new
        self._changed(new, "Station removed")


class _AreaMix(_Provider):
    """A Planting Area's plants and their weights, a list of their own (0.18.6, Fen 261130)."""

    key = "area_mix"

    def __init__(self, dock, guid, parent):
        super().__init__(dock)
        self.guid, self.parent = guid, parent

    def items(self):
        return self.s.planting.area_mix_items(self.guid) if self._ok() else []

    def options(self, i):
        return self.s.planting.area_mix_options(self.guid, i)

    def _changed(self, new, k=None):
        from .ridge_core import panel

        self.guid = new
        if self.s.plants.plants_changed():
            self.s.load_planting_areas()
        else:
            self.dock.result("INFO", panel.PLANTS_WAIT)
        self.dock.refresh_ui()
        self.dock.lists["planting_areas"].select_id(new)
        sub = getattr(self.dock.lists["planting_areas"], "sub", None)
        if sub is not None and k is not None:
            sub.select_id(str(k))

    def set_option(self, i, key, value):
        try:
            new = self.s.planting.set_area_mix(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed(new, i)
        return None

    def add(self, button=None):
        try:
            new, k = self.s.planting.add_area_mix(self.guid)
        except Exception as e:
            return self.dock._report(e)
        self._changed(new, k)
        return str(k)

    def remove(self, i):
        self._changed(self.s.planting.remove_area_mix(self.guid, i))


class _ForestMix(_Provider):
    """A Forest's species and their shares (0.102.0, Fen 261220: "a list which allows you to select a species and a %
    of the total mix")."""

    key = "forest_mix"

    def __init__(self, dock, guid):
        super().__init__(dock)
        self.guid = guid

    def items(self):
        return self.s.planting.forest_mix_items(self.guid) if self._ok() else []

    def options(self, i):
        return self.s.planting.forest_mix_options(self.guid, i)

    def _changed(self, k=None):
        self.dock.show_plant_library(self.guid)
        sub = self.dock.lists.get("forest_mix")
        if sub is not None and k is not None:
            sub.select_id(str(k))

    def set_option(self, i, key, value):
        try:
            self.s.planting.set_forest_mix(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed(i)
        return None

    def add(self, button=None):
        try:
            k = self.s.planting.add_forest_mix(self.guid)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k)
        return str(k)

    def remove(self, i):
        try:
            self.s.planting.remove_forest_mix(self.guid, i)
        except Exception as e:
            return self.dock._report(e)
        self._changed()


class _DrawOrder(_Kept):
    """Interface › Draw order (the standard list, 0.105.48): a row moved, and the layers are in the new order."""

    def __init__(self, dock):
        super().__init__(dock, "draw_order")

    def move(self, i, step):
        try:
            if self.s.kept_move(self.key, i, step):
                self.s.lines_on_top()
                self._changed()
        except Exception as e:
            return self.dock._report(e)
        return None


class _Clearings(_Kept):
    """Clearing (0.31, Fen 261205; the standard list 0.105.9): areas cleared at a phase. + makes one over the
    selected polygon (any layer); its phase and the plant types it clears in its options. QGIS's own: its +, and
    the plants and point clouds drawn again after a change."""

    key = "clearing"

    def __init__(self, dock):
        _Kept.__init__(self, dock, "clearing")

    def action(self, i, a):

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)  # (Solar Clearing and the habitat effect: a while)
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.dock.result("INFO", said)
        self._after(i)
        return None

    def _after(self, i=None):
        try:
            # 0.105.15 (Fen 261222: "it shouldn't do any actual clearing operations until I hit refresh"): its
            # outline, limit and banana now; the plants and point clouds it clears at Refresh
            self.s.load_clearings()
            if self.s.clearings.clearings_pending:
                self.dock.result("INFO", "Clearing changed: Refresh to clear")
        except Exception as e:  # never silently
            self.dock._report(e)
        self.dock.refresh_ui()
        if i is not None:  # (0.105.17: its copy in this design state, when a change here made one)
            self.dock.lists["clearing"].select_id(self.s.clearings.now(i))

    def add(self, button=None):
        """The +: Draw its outline, or Over the selected shape (0.105.15, Fen 261222: "clicking the plus under Bio ›
        Clearing in QGIS does nothing": it took the selected polygon, and with none selected only said so in the
        status line). Called with no button (a test, a shortcut): over the selected shape."""
        if button is not None:
            from qgis.PyQt.QtWidgets import QMenu

            from .ridge_core import panel

            m = QMenu(button)
            for how, fn in (("clearing_draw", self.draw_on_map), ("clearing_outline", self.add_selected),
                            ("clearing_hardscape", self.add_over_hardscape)):  # fmt: skip
                m.addAction(panel.LABELS[how], fn).setToolTip(panel.TIPS[how])
            m.setToolTipsVisible(True)
            m.exec(button.mapToGlobal(button.rect().bottomLeft()))
            return None
        return self.add_selected()

    def add_over_hardscape(self):
        """+ › Over hardscape (0.105.28, experimental): a clearing for each hardscape, following it."""
        try:
            guid = self.s.kept_add(self.key, "clearing_hardscape", None, "")
        except Exception as e:
            return self.dock._report(e)
        self.dock.refresh_ui()
        return guid

    def draw_on_map(self):
        """Point by point (0.105.15, Fen 261222: "clearings should be able to be drawn (point by point for irregular
        polygon, not square)"): a click a corner; a double-click, a right click or Enter closes it."""
        from .rect_tool import PolygonTool

        class Outline(PolygonTool):
            HINT = "Click the clearing's corners; double-click, right-click or Enter to finish. Esc to cancel"

        return Outline.start(self.dock, self.add_corners)

    def add_corners(self, corners):
        """A clearing over an outline drawn on the map (its corners in the map's coordinates)."""
        import shapely

        p = self.s.project
        try:
            local = shapely.Polygon([p.to_local_xy(x, y) for x, y in corners])
            guid = self.s.kept_add(self.key, "clearing_draw", local, "")
        except Exception as e:
            return self.dock._report(e)
        self.dock.result("INFO", "Clearing added: the plant types it clears, and its phase, are in its options")
        self._after(guid)
        return guid

    def add_selected(self):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        g = shapely.force_2d(shapely.from_wkt(feats[0].geometry().asWkt())) if feats else None
        if g is None or g.geom_type not in ("Polygon", "MultiPolygon"):
            self.dock.result(
                "WARNING", "Select a polygon first (in any layer), then +: the clearing takes its outline"
            )
            return None
        try:
            name = _feature_name(feats[0]) or lyr.name()
            guid = self.s.kept_add(self.key, "clearing_outline", self.s.project.geom_to_local(g), name)
        except Exception as e:
            return self.dock._report(e)
        self.dock.result("INFO", "Clearing added: the plant types it clears, and its phase, are in its options")
        self._after(guid)
        return guid

    def set_option(self, i, key, value):
        try:
            new = self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._after(new or i)  # (0.105.17: its copy in this design state, when it came from the one it grew from)
        return None

    def set_on(self, i, on):
        """The row's checkbox (0.105.18, Fen 261222: "Switch as checkbox in the row"): whether it clears, in this
        design state, from the next Refresh."""
        try:
            said = self.s.kept_check(self.key, i, on)
        except Exception as e:
            return self.dock._report(e)
        self.dock.result("INFO", said)
        self._after(i)
        return None

    def move(self, i, step):
        """Up or down in this state's list (0.105.17, Fen 261222: "the clearing list order should matter"): the
        order they clear in, from the next Refresh."""
        if self.s.kept_move(self.key, i, step):
            self._after(i)

    def set_shown(self, i, on):
        """A clearing's eye (0.105.17): what is drawn for it (its limits, banana, crowns and hours-of-sun map);
        what it clears is its switch's."""
        self.s.set_item_hidden(self.key, i, not on)
        self._after(i)

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.s.load_clearings()

    def remove(self, i):
        if panel_qt.ask(self.dock, "Remove this clearing? What it cleared comes back."):
            self.s.kept_remove(self.key, i)
            self._after()


def _kinds():
    from .ridge_core import linework

    return list(linework.KINDS.values())


class _LinkedLayers(_Provider):
    """A linked architect's model's layers (0.46): an eye each; one hidden in their file starts hidden."""

    key = "linked_layers"

    def __init__(self, dock, guid, parent=None):
        super().__init__(dock)
        self.guid, self.parent = guid, parent

    def items(self):
        return self.s.structures.linked_layer_items(self.guid) if self._ok() else []

    def set_shown(self, i, on):
        self.s.structures.set_linked_layer_shown(self.guid, i, on)
        self.s.load_buildings()

    def options(self, i):
        return None

    def remove(self, i):
        self.dock.result("INFO", "A linked model's layer is hidden with its eye; it stays in the architect's file")


class _Buildings(_Provider):
    """Structures (0.33, Fen 261206; the buildings brought in from a scan in 0.32): every building, the phase
    that demolishes each in its options; + makes an empty one in the IFC; the eye kept in the IFC. The standard list
    (0.105.11): all through `kept_*`."""

    key = "buildings"

    def items(self):
        return self.s.kept_items(self.key) if self._ok() else []

    def options(self, i):
        return self.s.kept_options(self.key, i)

    def _after(self, i=None):
        try:
            self.s.load_buildings()
        except Exception as e:  # never silently
            self.dock._report(e)
        self.dock.refresh_ui()
        if i is not None:
            self.dock.lists["buildings"].select_id(i)

    def add(self, button=None):
        if button is not None:  # 0.46 (Fen 261210): New building, or link an architect's IFC
            from qgis.PyQt.QtWidgets import QMenu

            from .ridge_core import panel

            m = QMenu(button)
            m.addAction(panel.LABELS["building_new"], lambda: self.add(None)).setToolTip(panel.TIPS["building_new"])
            m.addAction(panel.LABELS["link_model"], self.link_model).setToolTip(panel.TIPS["link_model"])
            m.setToolTipsVisible(True)
            m.exec(button.mapToGlobal(button.rect().bottomLeft()))
            return None
        try:
            guid = self.s.kept_add(self.key, "building_new")
        except Exception as e:
            return self.dock._report(e)
        self._after(guid)
        self.dock.result("INFO", f"{self.s.project.model.by_guid(guid).Name} made: draw its walls and roofs with "
                         "Bonsai in Blender, or select them and Add selected to building")  # fmt: skip
        return None

    def link_model(self, path=None):
        """An architect's IFC linked as a building (0.46)."""
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self.dock, "Link an architect's IFC", "", "IFC files (*.ifc)")
        if not path:
            return None
        try:
            guid = self.s.kept_add(self.key, "link_model", path)
        except Exception as e:
            return self.dock._report(e)
        self._after(guid)
        self.dock.result("INFO", "Linked: read from their file, never changed; its layers and position in its "
                                 "options (unsaved until you Save)")  # fmt: skip
        return guid

    def sublist(self, i, key):
        return _LinkedLayers(self.dock, i, self) if key == "linked_layers" else None

    def picked(self, ids):
        """A building picked in the list: its layer made the current one (0.105.15, Fen 261222; as every list's
        row does here: nothing is selected on the map, 0.42)."""
        if ids and self._ok():
            self._select_features("buildings", ids[0])

    def action(self, i, a):
        if a == "structure_add":  # (0.71.0: the building's own button)
            return self.dock.add_selected_to_building()
        if a == "building_select":  # (0.71.0, Fen 261215) its outline selected on the map
            return self.dock.select_building(i)
        if a == "building_make_ifc":  # (0.100.0, Fen 261220) the picked light buildings built whole
            lst = self.dock.lists.get("buildings")
            ids = (lst.selected_ids() if lst is not None else []) or [i]
            try:
                new, said = self.s.structures.make_ifc(ids)
            except Exception as e:
                return self.dock._report(e)
            self._after(new[0] if new else i)
            self.dock.result("INFO", said)
            return None
        if a == "building_remove_part":  # (0.105.35: a part is picked in Blender's view; QGIS draws outlines only)
            self.dock.result("INFO", "A building's parts are picked in Blender's view: select the part there and "
                             "use this button, or delete its object and Refresh. QGIS shows the result")  # fmt: skip
            return None
        if a == "building_restore_parts":
            try:
                said = self.s.structures.restore_parts(i)
            except Exception as e:
                return self.dock._report(e)
            self._after(i)
            self.dock.result("INFO", said + " (unsaved until you Save)")
            return None
        if a != "linked_centre":  # (0.70.0, Fen 261215) a linked building put at the property's centre
            return None
        try:
            said = self.s.kept_action(self.key, i, a)
        except Exception as e:
            return self.dock._report(e)
        self._after(i)
        self.dock.result("INFO", said + " (unsaved until you Save)")
        return None

    def set_shown(self, i, on):
        try:
            self.s.structures.set_building_shown(i, on)
        except Exception as e:
            return self.dock._report(e)
        self._after(i)
        return None

    def set_option(self, i, key, value):
        try:
            self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._after(i)
        return None

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.s.load_buildings()

    def remove(self, i):
        if panel_qt.ask(
            self.dock,
            "Remove this building from the project, with its parts? (One from Ridge Points comes back "
            "when buildings are brought in again.)",
        ):
            self.s.kept_remove(self.key, i)
            self._after()


class _AssemblyLayers(_Provider):
    """An assembly's layers, a list of their own while it is edited (0.31, Fen 261205: "layers as a real
    list"): add one, delete one, move one up or down; its material and thickness below it."""

    key = "assembly_layers"

    def __init__(self, dock, guid, parent):
        super().__init__(dock)
        self.guid, self.parent = guid, parent

    def items(self):
        return self.s.assemblies.assembly_layer_items(self.guid) if self._ok() else []

    def options(self, i):
        return self.s.assemblies.assembly_layer_options(self.guid, i)

    def _changed(self, k=None):
        self.parent._after(self.guid)
        sub = getattr(self.parent.list(), "sub", None)
        if sub is not None and k is not None:
            sub.select_id(str(k))

    def set_option(self, i, key, value):
        try:
            self.s.assemblies.set_assembly_layer(self.guid, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed(i)
        return None

    def add(self, button=None):
        try:
            k = self.s.assemblies.add_assembly_layer(self.guid)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k)
        return str(k)

    def remove(self, i):
        try:
            self.dock.result("INFO", self.s.assemblies.remove_assembly_layer(self.guid, i))
        except Exception as e:
            return self.dock._report(e)
        self._changed()
        return None

    def move(self, i, step):
        try:
            k = self.s.assemblies.move_assembly_layer(self.guid, i, step)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k)
        return None


class _SlopeBreaks(_Provider):
    """Slope Analysis's classes: each break and its color (0.18.7, Fen 261201), kept in the IFC."""

    key = "slope_breaks"

    def items(self):
        return self.s.kept_items(self.key) if self._ok() else []

    def options(self, i):
        return self.s.kept_options(self.key, i)

    def _changed(self, k=None):
        self.s.load_slope()
        lst = self.dock.lists.get("slope_breaks")
        if lst is not None:
            lst.refresh()
            if k is not None:
                lst.select_id(str(k))

    def set_option(self, i, key, value):
        try:
            k = self.s.kept_set_option(self.key, i, key, value)
        except Exception as e:
            return self.dock._report(e)
        self._changed(k)
        return None

    def add(self, button=None):
        try:
            k = self.s.kept_add(self.key, "slope_break_add")
        except Exception as e:
            return self.dock._report(e)
        self._changed(k)
        return str(k)

    def set_colour(self, i, colour):
        """Its swatch double-clicked (Fen 261201)."""
        return self.set_option(i, "colour", colour)

    def set_shown(self, i, on):
        """Its eye (Fen 261201): its color, or see-through."""
        self.s.load_slope()

    def remove(self, i):
        try:
            self.s.kept_remove(self.key, i)
        except Exception as e:
            return self.dock._report(e)
        self._changed(max(int(i) - 1, 0))
        return None


class _PlantingAreas(_Provider):
    """Planting Areas (0.14, Fen 261123): grass, groundcover or a mix over an outline (drawn here)
    or a painted grid (painted in Blender, shown here as its plants)."""

    key = "planting_areas"

    def sublist(self, i, key):
        """Its plants and their weights (0.18.6, Fen 261130), a list under its options."""
        return _AreaMix(self.dock, i, self)

    def items(self):
        if not self._ok():
            return []
        out = self.s.planting.planting_area_items()
        for it in out:  # the eye (Fen 261125: it wasn't there): shown unless hidden, as the IFC keeps it
            it.shown = not self.s.item_hidden(self.key, it.id)
        return out

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        self.s.load_planting_areas()

    def add(self, button):
        from qgis.PyQt.QtWidgets import QMenu

        m = QMenu(button)
        m.addAction("Planting Area from the selected polygon", lambda: self._add_selected("outline"))
        m.addAction("Painted Planting Area from the selected polygon (paint it in Blender)",
                    lambda: self._add_selected("painted"))  # fmt: skip
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_selected(self, mode):
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        if not feats:
            self.dock.result("WARNING", "Select a polygon first (in any layer), then try again")
            return None
        g = self.s.project.geom_to_local(shapely.force_2d(shapely.from_wkt(feats[0].geometry().asWkt())))
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda q: q.area)
        if g.geom_type != "Polygon":
            self.dock.result("WARNING", f"The selected feature is a {g.geom_type}; a Planting Area needs a polygon")
            return None
        guid = self.s.planting.add_planting_area(g, _feature_name(feats[0]) or "Planting area", mode)
        self._reload()
        self.dock.lists["planting_areas"].select_id(guid)
        self.dock.result("INFO", "Planting Area added: its level, density and mix are in its options")
        return guid

    def _reload(self):
        from .ridge_core import panel

        if self.s.plants.plants_changed():
            self.s.load_planting_areas()
        else:
            self.dock.result("INFO", panel.PLANTS_WAIT)
        self.dock.refresh_ui()

    def remove(self, i):
        if panel_qt.ask(self.dock, "Remove this Planting Area?"):
            self.s.planting.remove_planting_area(i)
            self._reload()

    def rename(self, i, name):
        if self.s.planting.rename_planting_area(i, name):
            self.s.load_planting_areas()

    def options(self, i):
        return self.s.planting.planting_area_options(i)

    def set_option(self, i, key, value):
        new = self.s.planting.set_planting_area_option(i, key, value)
        self._reload()
        self.dock.lists["planting_areas"].select_id(new)

    def action(self, i, a):
        from .ridge_core import plants

        if a == "reseed":
            new = self.s.planting.reseed_planting_area(i)
            self._reload()
            self.dock.lists["planting_areas"].select_id(new)
        elif a.startswith("status_"):
            status = next(s for s in plants.STATUSES if s.lower() == a[len("status_") :])
            self.s.planting.set_planting_area_status(i, status)
            self._reload()
            self.dock.lists["planting_areas"].select_id(i)
            self.dock.result("INFO", f"{status} from this phase on")

    def picked(self, ids):
        if ids:
            self._select_features("planting_areas", ids[0])


NO_PROJECT_SECTIONS = ("general", "advanced")  # usable with no Ridge project open


def qt_title(text: str) -> str:
    """A title as written: Qt takes a single & as a shortcut marker ("Scripts & Models" showed as
    "Scripts_Models", Fen 261125), so it is doubled."""
    return text.replace("&", "&&")


def cad_floater_on(iface) -> bool:
    """QGIS's own CAD-style dimensions while drawing (0.16, Fen 261124: "the dimensions of each side
    visible and pressing tab cycles through them … as well as the angle"): the Advanced Digitizing
    tools on, with their floating box by the cursor (distance, angle; Tab moves between them, type a
    value to lock it). QGIS has it; Ridge only switches it on. Returns whether it is on."""
    from qgis.PyQt.QtGui import QAction

    from .ridge_core import log as ridge_log

    try:
        cad = iface.cadDockWidget()
        if cad is None:
            return False
        cad.show()
        floater = cad.findChild(QAction, "mFloaterAction")
        if floater is not None and floater.isCheckable() and not floater.isChecked():
            floater.trigger()
        enable = cad.enableAction() if hasattr(cad, "enableAction") else None
        if enable is not None and enable.isEnabled() and not enable.isChecked():
            enable.trigger()
        return bool(cad.cadEnabled()) if hasattr(cad, "cadEnabled") else True
    except Exception as e:  # never silently: drawing still works without it
        ridge_log.caught(e, "the Advanced Digitizing floater")
        return False


def _feature_name(feature) -> str:
    for key in ("name", "Name", "NAME", "label"):
        try:
            v = feature[key]
        except (KeyError, IndexError):
            continue
        if v:
            return str(v)
    return ""


def _usable(box):
    """A checkable group box's contents usable whether it is on or off (Qt grays them when it is off;
    only its own children: anything grayed on purpose further in stays so)."""

    for w in box.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
        w.setEnabled(True)


class _Analyses(_Provider):
    """Terrain Analysis: cut and fill per elevation band for a drawn area (floodplain storage)."""

    key = "analyses"

    def items(self):
        if not self._ok():
            return []
        from .analysis_layers import AnalysisLayers
        from .ridge_core.analysis import AnalysisDefinition

        out = self.s.kept_items(self.key)  # (0.105.12: the standard list; its bands said there)
        for it in out:
            layers = AnalysisLayers(self.s, AnalysisDefinition.get(self.s.project, it.id))
            # not run yet (no layers): as the eye was last set (it read "shown" whatever was clicked)
            it.shown = layers.shown() if layers.find_group() is not None else not self.s.item_hidden(self.key, it.id)
        return out

    def _selected_geometry(self, kinds):
        """The selected feature of the active layer, in local coordinates (or None, said why)."""
        import shapely

        lyr = self.dock.iface.activeLayer() if self.dock.iface else None
        feats = list(lyr.selectedFeatures()) if lyr is not None and hasattr(lyr, "selectedFeatures") else []
        if not feats:
            self.dock.result("WARNING", "Select a feature first (in any layer), then try again")
            return None
        g = shapely.from_wkt(feats[0].geometry().asWkt())
        g = shapely.force_2d(g)
        if g.geom_type not in kinds:
            self.dock.result("WARNING", f"The selected feature is a {g.geom_type}; this needs a {kinds[0]}")
            return None
        return self.s.project.geom_to_local(g)  # (with the map scale: 0.11.1)

    def dialog(self):
        from .dialogs import AnalysisDialog

        return AnalysisDialog(self.dock, self.dock.iface.activeLayer() if self.dock.iface else None)

    def add(self, button, dialog=None):
        """The +: Select a layer… or Draw on map (0.25, Fen 261204: two choices; drawing was a button
        inside the first one's dialog)."""
        if dialog is None and button is not None:
            from qgis.PyQt.QtWidgets import QMenu

            from .ridge_core import panel

            m = QMenu(button)
            a = m.addAction(panel.LABELS["analysis_from_layer"], self.add_from_layer)
            a.setToolTip(panel.TIPS["analysis_from_layer"])
            a = m.addAction(panel.LABELS["analysis_draw"], self.draw_on_map)
            a.setToolTip(panel.TIPS["analysis_draw"])
            m.setToolTipsVisible(True)
            m.exec(button.mapToGlobal(button.rect().bottomLeft()))
            return
        self.add_from_layer(dialog)

    def add_from_layer(self, dialog=None):
        d = dialog or self.dialog()
        code = d.exec() if dialog is None else d.result()
        if dialog is None and not code:
            return
        area, base = d.area(), d.baseline()
        if area is None:
            self.dock.result("WARNING", "No analysis added: it needs an area (a polygon)")
            return
        local = [None if g is None else self.s.project.geom_to_local(g) for g in (area, base)]
        self.s.kept_add(self.key, "analysis_from_layer", (local[0], local[1]), d.name.text().strip())
        self.s.load_layers()
        self.dock.result("INFO", f"Analysis “{d.name.text().strip()}” added: Run analysis")
        self.dock.refresh_ui()

    def draw_on_map(self, name="Floodplain storage"):
        """A rectangle from three points on the map becomes the analysis's area (at any angle)."""
        from .rect_tool import Rect3Tool

        return Rect3Tool.start(self.dock, lambda corners: self.add_corners(name, corners))

    def add_corners(self, name, corners):
        """The drawn rectangle (its corners in the map's coordinates) as a new analysis."""
        import shapely
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject

        canvas = self.dock.iface.mapCanvas() if self.dock.iface else None
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.s.project.epsg}")
        if canvas is not None and canvas.mapSettings().destinationCrs() != crs:  # (the map in another CRS)
            tr = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(), crs, QgsProject.instance())
            corners = [(q.x(), q.y()) for q in (tr.transform(QgsPointXY(x, y)) for x, y in corners)]
        area = shapely.make_valid(shapely.Polygon(corners))
        if area.is_empty or area.area < 1e-9:
            self.dock.result("WARNING", "No analysis added: the box had no size")
            return
        self.s.kept_add(self.key, "analysis_draw", self.s.project.geom_to_local(area), name)
        self.s.load_layers()
        self.dock.result("INFO", f"Analysis “{name}” added: Run analysis")
        self.dock.refresh_ui()

    def remove(self, i):
        if panel_qt.ask(self.dock, "Remove this analysis?"):
            self.s.kept_remove(self.key, i)
            self.s.load_layers()
            self.dock.refresh_ui()

    def rename(self, i, name):
        if self.s.kept_rename(self.key, i, name):
            self.s.load_layers()

    def set_shown(self, i, on):
        from .analysis_layers import AnalysisLayers
        from .ridge_core.analysis import AnalysisDefinition

        AnalysisLayers(self.s, AnalysisDefinition.get(self.s.project, i)).set_shown(on)

    def options(self, i):
        from .ridge_core import panel

        return panel.without_group(self.s.kept_options(self.key, i), panel.BALANCE_GROUP)  # (its own section)

    def picked(self, ids):
        self.dock._fill_balance(ids[0] if ids else None)

    def set_option(self, i, key, value):
        from .ridge_core import panel

        if key in panel.FROM_CHOICES:  # the Area / Baseline / Box pulldowns (0.22, Fen 261203)
            if value == panel.FROM_SELECTION:
                self.action(i, {"area_from": "set_area", "baseline_from": "set_baseline"}.get(key, "set_balance_box"))
                return
            if value:
                try:
                    self.s.kept_set_option(self.key, i, key, value)
                except ValueError as e:
                    self.dock.result("WARNING", str(e))
                else:
                    what = {"area_from": "Area", "baseline_from": "Baseline"}.get(key, "Balance box")
                    self.dock.result("INFO", f"{what} set from {value[len(panel.FROM_LAYER) :]}")
                self.s.load_layers()
                self.dock.refresh_ui()
                self.dock._fill_balance(i)
            return
        self.s.kept_set_option(self.key, i, key, value)

    def action(self, i, a):
        from .ridge_core.analysis import AnalysisError

        if a == "set_area":
            g = self._selected_geometry(("Polygon", "MultiPolygon"))
            if g is not None:
                self.s.analyses.set_analysis_geometry(i, area=g)
                self.dock.result("INFO", "Area set: Run analysis")
        elif a == "set_baseline":
            g = self._selected_geometry(("LineString", "MultiLineString"))
            if g is not None:
                import shapely

                if g.geom_type == "MultiLineString":
                    g = shapely.line_merge(g)
                    g = max(shapely.get_parts(g), key=lambda x: x.length)
                self.s.analyses.set_analysis_geometry(i, baseline=g)
                self.dock.result("INFO", "Baseline set: sections are cut across it. Run analysis")
        elif a == "run":
            from qgis.PyQt.QtCore import Qt
            from qgis.PyQt.QtWidgets import QApplication

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                res = self.s.analyses.run_analysis(i)
            except AnalysisError as e:
                self.dock.result("WARNING", str(e))
            except Exception as e:
                self.dock._report(e)
            else:
                c, f, n = (res.convert(self.s.project)[0](v) for v in res.sections.totals())
                unit = res.convert(self.s.project)[1]
                self.dock.result(
                    "INFO", f"Analysis: {len(res.bands)} bands; cut {c:,.1f}, fill {f:,.1f}, net {n:+,.1f} {unit}"
                )
            finally:
                QApplication.restoreOverrideCursor()
        elif a == "export":
            self.export(i)
        elif a == "preview":
            self.preview(i)
        elif a == "set_balance_box":  # (0.19.2)
            g = self._selected_geometry(("Polygon", "MultiPolygon"))
            if g is not None:
                self.s.analyses.set_balance_box(i, g)
                self.dock.result("INFO", "Balance box set: Balance within box")
        elif a == "balance_preview":  # the four tries side by side (Fen 261202)
            from qgis.PyQt.QtCore import Qt, QUrl
            from qgis.PyQt.QtGui import QDesktopServices
            from qgis.PyQt.QtWidgets import QApplication

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                page = self.s.analyses.balance_preview(i)
            except Exception as e:  # (said in words: no box, Refresh first …)
                self.dock.result("WARNING", f"Preview the four tries: {e}")
                return
            finally:
                QApplication.restoreOverrideCursor()
            if not getattr(self.dock, "inline_tasks", False):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
            self.dock.result("INFO", f"The four tries: a PDF ({page})")
            return
        elif a == "balance_within":  # (0.19.3; 0.20.1: four Balance operations, worked out at Refresh)
            from qgis.PyQt.QtCore import Qt
            from qgis.PyQt.QtWidgets import QApplication

            from .ridge_core import panel

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                said = self.s.analyses.balance_within_box(i)
            except Exception as e:  # (said in words: no box, nothing to balance …)
                self.dock.result("WARNING", str(e))
            else:
                self.dock.result("INFO", f"{panel.LABELS[a]}: " + "\n".join(said))
            finally:
                QApplication.restoreOverrideCursor()
        self.s.load_layers()
        self.dock.refresh_ui()
        self.dock._fill_balance(i)  # (its box's status, under Balance Cut and Fill Volumes)

    def preview(self, i, open_it=True):
        """The report's PDF in a temporary folder, opened in the system's viewer (Fen 261130)."""
        from pathlib import Path

        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtGui import QDesktopServices

        from .analysis_layers import PdfBinder

        try:
            files, _page = self.s.analyses.preview_analysis(i)
            svgs = [f for f in files if Path(f).suffix == ".svg"]
            pdf = PdfBinder(Path(svgs[0]).parent / f"{Path(svgs[0]).stem.rsplit(' ', 1)[0]}.pdf").bind(svgs)
        except Exception as e:
            return self.dock._report(e)
        if open_it:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf)))
        self.dock.result(
            "INFO", f"Report preview: {pdf.name} ({len(svgs)} pages), not saved (Export report… keeps it)"
        )  # noqa: E501
        return pdf

    def export(self, i, folder=None):
        """SVG pages, a CSV table and one PDF of all pages into a folder."""
        from pathlib import Path

        from .analysis_layers import PdfBinder

        if folder is None:
            folder = QFileDialog.getExistingDirectory(self.dock, "Export the analysis report to…")
            if not folder:
                return None
        try:
            files = self.s.analyses.export_analysis(i, folder)
            svgs = [f for f in files if f.suffix == ".svg"]
            pdf = PdfBinder(Path(folder) / f"{svgs[0].stem.rsplit(' ', 1)[0]}.pdf").bind(svgs)
        except Exception as e:
            return self.dock._report(e)
        self.dock.result("INFO", f"Report: {pdf.name} ({len(svgs)} pages), SVG pages and a CSV table in {folder}")
        return [pdf, *files]


def _refresh_later(lst):
    """A list refilled once the current click is over (a picked row opens or closes the plants tree:
    0.23), unless it is gone by then (a closed panel)."""
    from qgis.PyQt import sip

    def go():
        if sip.isdeleted(lst) or sip.isdeleted(lst.tree):
            return
        s = getattr(lst.provider, "s", None)
        dock = getattr(lst.provider, "dock", None)
        if s is None or s.project is None or (dock is not None and dock.session is not s):
            return  # (another project open by now)
        lyr = s.layer("plants")
        if lyr is not None and sip.isdeleted(lyr):
            return
        lst.refresh()

    QTimer.singleShot(0, go)


class _Species(_Provider):
    """Lib › Plants (0.43, Fen 261209): every species of the project, what it is (sizes, ages, dates, colors,
    ground, model); its plants are in Bio › Planting, whose pencil comes here."""

    key = "plant_species"

    def items(self):
        return self.s.plants.species_items() if self._ok() else []

    def toggle(self, i) -> bool:
        """A type's caret (0.83.0: Type ▸ Species, one type open at a time)."""
        return bool(self._ok() and self.s.plants.toggle_species_row(i))

    def options(self, i):
        return self.s.plants.species_options(i)

    def set_option(self, i, key, value):
        try:
            self.s.plants.set_species_option(i, key, value)
        except Exception as e:
            return self.dock._report(e)
        if str(key).startswith("Ground"):
            self.dock.show_ground_rings()
        elif self.s.plants.plants_changed():
            self.s.load_plants()
        _refresh_later(self.dock.lists["plant_species"])
        return None

    def picked(self, ids):
        """Plant Visualization under the list shows the picked species (0.81.0, Fen 261217)."""
        self.dock.show_plant_library(ids[0] if ids else None)

    def add(self, button=None):
        """+ (0.105.21, Fen 261222: "there is no plus sign to add a species"): a species with no plants yet, of the
        picked row's type, picked in Lib › Plants for its look."""
        lst = self.dock.lists.get(self.key)
        try:
            guid = self.s.plants.add_new_species(lst.current_id() if lst is not None else None)
        except Exception as e:
            return self.dock._report(e)
        self.dock.show_plant_library(guid)
        self.dock.result("INFO", f"Added {self.s.project.model.by_guid(guid).Name}: give it its look in Lib › Plants")
        self.dock.refresh_ui()
        return guid

    def remove(self, i):
        """The bin: the species and its plants in this state, as the plants list's bin (it asks first)."""
        from . import panel_qt

        q = self.s.plants.remove_plant_kind_question(i)
        if q and not panel_qt.ask(self.dock, q):
            return None
        said = self.s.plants.remove_plant_kind(i)
        self.s.load_plants()
        self.dock.result("INFO", said)
        self.dock.refresh_ui()
        return None

    def action(self, i, a):
        if a == "species_push":
            from . import panel_qt

            if not panel_qt.ask(self.dock, "Write this species' values to the office plant library? Other "
                                "projects are offered them."):  # fmt: skip
                return None
        try:
            said = self.s.plants.species_action(i, a)
        except Exception as e:
            return self.dock._report(e)
        if self.s.plants.plants_changed():
            self.s.load_plants()
        self.dock.result("INFO", said or "Done")
        _refresh_later(self.dock.lists["plant_species"])
        return None


class _Plants(_Provider):
    """Planting: the plants by LandFX type and botanical name, with their sizes and ages
    (RDG's LandFX Points Processor browser, the same in both apps)."""

    key = "plants"

    def items(self):
        if not self._ok():
            return []
        if self.s.plants.plant_browser.show == "selected":  # (Show: Selected: the map's selection now)
            self.s.plants.set_selected_plants(self._selected_plants())
        self._watch_map_selection()
        out = self.s.plants.plant_items()
        for it in out:  # the eye (Fen 261125): a species' plants shown unless hidden, as the IFC keeps it
            if it.kind == "plant":  # (a type's row and a plant's have none: 0.23)
                it.shown = not self.s.item_hidden(self.key, it.id)
        return out

    def eye_items(self):
        """Every species, in the list now or not (0.29): what the list's main eye hides and shows."""
        from .ridge_core.panel import Item

        out = []
        for g in self.s.plants.all_species_ids() if self._ok() else []:
            it = Item(g, "", None, "", "plant")
            it.shown = not self.s.item_hidden(self.key, g)
            out.append(it)
        return out

    def reveal(self, i) -> bool:
        return self._ok() and self.s.plants.reveal_plant_row(i)

    def set_shown(self, i, on):
        self.s.set_item_hidden(self.key, i, not on)
        self.s.load_plants()

    def select(self, i):
        """Picking a plant in the list selects its plants on the map (Fen 261125: no "Select these
        plants" button)."""
        from .layers import GUID

        if self._following:  # (the list is following the map: the map keeps its selection)
            return
        lst = self.dock.lists.get("plants")
        picked = lst is None or bool(lst.tree.selectedItems())  # (a selection being cleared picks nothing)
        # (0.24.1, Fen 261204: a row picked is only selected; its caret opens or closes it: toggle)
        del picked
        lyr = self.s.layer("plants")
        if lyr is None:
            return
        want = set(self.s.plants.plants_of_type(i))
        self.s.plants.list_selected_plants(want)  # (the list never follows its own selection: 0.29)
        lyr.selectByIds([f.id() for f in lyr.getFeatures() if f[GUID] in want])
        self._select_node(lyr)

    def toggle(self, i) -> bool:
        """A row's caret clicked (0.24.1): a type or a species opens or closes."""
        return self.s.plants.toggle_plant_row(i)

    _watched = None  # the Plants layer whose selection is followed
    _following = False  # the list is following the map's selection (it must not select back)

    def _watch_map_selection(self):
        lyr = self.s.layer("plants")
        if lyr is None or lyr is self._watched:
            return
        try:
            lyr.selectionChanged.connect(self.follow_map_selection)
            self._watched = lyr
        except (RuntimeError, AttributeError, TypeError):  # (the layer went: connected to the next one)
            self._watched = None

    def follow_map_selection(self, *_):
        """The one plant selected on the map picked in the list, its type and species opened (0.26,
        Fen 261204: "can selecting a plant in the viewport select it in the plant list?"). Several
        selected at once pick none: the list has one current row."""
        if self._following or getattr(self.dock, "_busy_now", False) or not self._ok():
            return False
        lst = self.dock.lists.get("plants")
        guid = self.s.plants.plant_to_follow(self._selected_plants())
        if guid is None or lst is None:
            return False
        self._following = True
        try:
            if self.s.plants.reveal_plant(guid):
                lst.refresh()
            return bool(lst.select_id(guid))
        finally:
            self._following = False

    def picked(self, ids):
        """Plant Visualization (in Lib › Plants since 0.81.0) shows the picked plant's species when Lib has none
        picked (0.18.6; a plant's: 0.23)."""
        if not self.dock._lib_species():
            self.dock.show_plant_library(self.s.plants.species_of_row(ids[0]) if ids else None)

    def _selected_plants(self) -> list:
        from .layers import GUID

        lyr = self.s.layer("plants")
        return [f[GUID] for f in lyr.selectedFeatures()] if lyr is not None else []

    def add(self, button):
        """+: a new plant kind (its name and type), then its plants placed by clicking in the Plants
        layer (Fen 261125: "a normal + sign to add a normal plant")."""
        from qgis.PyQt.QtWidgets import QInputDialog

        if not self._ok():
            return None
        name, ok = QInputDialog.getText(self.dock, "Add a plant", "The plant's name (its species, or a kind):")
        if not ok or not name.strip():
            return None
        from .ridge_core import plants as ridge_plants

        ptype, ok = QInputDialog.getItem(self.dock, "Add a plant", "Its type:", list(ridge_plants.PLANT_TYPES), 0,
                                         False)  # fmt: skip
        if not ok:
            return None
        guid = self.s.plants.add_plant_kind(name.strip(), ptype)
        self.dock.refresh_ui()
        self.dock.lists["plants"].select_id(guid)
        lyr = self.s.layer("plants")
        if lyr is not None:
            from qgis.core import QgsDefaultValue

            k = lyr.fields().indexOf("species")
            if k >= 0:
                lyr.setDefaultValueDefinition(k, QgsDefaultValue(f"'{name.strip().replace(chr(39), chr(39) * 2)}'"))
        self._draw_in("plants", f"Click to place {name.strip()} (its plants, one click each); Esc to stop")
        return guid

    def open_file(self, button, path=None):
        """Open: a LandFX Processed Template, a folder with LandFX's four exports, or a LandFX
        planting plan (.dwg, or .dxf: nothing to install) (Fen 261123, 261125)."""
        if not self._ok():
            return
        if path is None:
            from qgis.PyQt.QtWidgets import QMenu

            from .ridge_core import panel

            menu = QMenu(self.dock)  # the plan first (Fen 261203)
            dwg = menu.addAction(panel.LABELS["landfx_plan"])
            one = menu.addAction(panel.LABELS["landfx_template"])
            four = menu.addAction(panel.LABELS["landfx_exports"])
            pos = button.mapToGlobal(button.rect().bottomLeft()) if button is not None else None
            picked = menu.exec(pos) if pos is not None else one
            if picked is one:
                path, _ = QFileDialog.getOpenFileName(
                    self.dock, "LandFX Processed Template", "", "Spreadsheets (*.csv *.xls *.xlsx)"
                )
            elif picked is four:
                path = QFileDialog.getExistingDirectory(
                    self.dock, "Folder with Plant Schedule, As Planted Sizes, Growth Rates and Height/Width exports"
                )
            elif picked is dwg:  # 0.13 (Fen 261123): only the plants, with their ids
                path, _ = QFileDialog.getOpenFileName(self.dock, "LandFX planting plan", "",
                                                      "Drawings (*.dwg *.dxf)")  # fmt: skip
        if not path:
            return
        try:
            if str(path).lower().endswith((".dwg", ".dxf")):  # a LandFX planting plan (0.13; .dxf 0.18)
                msg = self.s.plants.import_landfx_dwg(path)
            else:
                msg = self.s.library.import_plant_template(path)
        except Exception as e:
            self.dock.result("ERROR", f"The LandFX file couldn't be read: {e}")
            return
        self.s.load_layers()
        self.dock.result("INFO", msg)
        self.dock.refresh_ui()

    def remove(self, i):
        """The bin (Fen 261202: it didn't delete): the plant's plants in this state, and the plant
        when nothing else uses it."""
        q = self.s.plants.remove_plant_kind_question(i)
        if q and not panel_qt.ask(self.dock, q):  # (a type's row: nothing asked, said why: 0.23)
            return
        said = self.s.plants.remove_plant_kind(i)
        self.s.load_plants()
        self.dock.result("INFO", said)
        self.dock.refresh_ui()

    def options(self, i):
        return self.s.plants.plant_options(i)

    def set_option(self, i, key, value):
        if key == "PlantStatus":  # for the selected plants (picking the plant selects all of them)
            from .ridge_core import panel as ridge_panel

            if value == ridge_panel.MIXED:
                return
            mine = set(self.s.plants.plants_of_type(i))
            chosen = [g for g in self._selected_plants() if g in mine]
            self.s.plants.set_plant_option(i, key, value, chosen or None)
            if self.s.plants.plants_changed():
                self.s.load_plants()
            n = len(chosen or mine)
            self.dock.result("INFO", f"{n} plant{'s' if n != 1 else ''}: {value} from this phase on")
            self.dock.lists["plants"].refresh()
            return
        # (0.102.0) with the other plants selected
        if key == "Species" and self.s.plants.plant_row_level(i) == "plant":
            try:
                n = self.s.plants.move_to_species(sorted(set(self._selected_plants()) | {i}), value)
            except Exception as e:
                return self.dock._report(e)
            self.s.load_plants()
            self.dock.result("INFO", f"{n} plant{'s' if n != 1 else ''} moved to another species")
            _refresh_later(self.dock.lists["plants"])
            return
        self.s.plants.set_plant_option(i, key, value)
        if str(key).startswith("Ground"):  # 0.26: the ground round it, drawn again
            self.dock.show_ground_rings()
            _refresh_later(self.dock.lists["plants"])
            return
        if self.s.plants.plant_row_level(i) == "plant":  # its own size or date: drawn again, its ✎ shown (0.23)
            if self.s.plants.plants_changed():
                self.s.load_plants()
            _refresh_later(self.dock.lists["plants"])

    def action(self, i, a):
        if a == "import_template":
            self.open_file(None)
        elif a == "export_landfx":  # 0.15: the plants back to the LandFX drawing, as a DXF to Insert
            from qgis.PyQt.QtWidgets import QFileDialog

            here = getattr(self.s.project, "path", None)
            start = str(here.with_name(f"{here.stem} plants for LandFX.dxf")) if here else "plants for LandFX.dxf"
            path, _f = QFileDialog.getSaveFileName(self.dock, "Export plants for LandFX", start, "DXF (*.dxf)")
            if path:
                self.dock.result("INFO", self.s.plants.export_landfx_dxf(path))
        elif a == "unlock" or a.startswith("clear:"):  # × takes a value set here back (0.23)
            said = self.s.plants.plant_action(i, a)
            if said:
                self.dock.result("INFO", said)
            if self.s.plants.plants_changed():
                self.s.load_plants()
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, self.dock.refresh_ui)


def panel_keys() -> tuple:
    from .ridge_core import panel

    return panel.UNDO_KEY, panel.REDO_KEY
