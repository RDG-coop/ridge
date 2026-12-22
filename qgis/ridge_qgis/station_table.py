"""Every station of an Alignment at once, as a table (0.43, Fen 261209: "a 'spreadsheet' style editor where you have
each station, its elevation, slope before, slope after cross section, fillet etc in a pop up window in QGIS so I can
edit them all at once more quickly").

A row a station along the line, a column a field (panel.station_table): the same rows as the panel, so a cell typed
in is a value typed in the panel (session.alignments.set_station_value) and the same rules hold. Gray: worked out
(from the stations either side, or the line's own); typing sets it. Locked: can't be set here, with why in its hover
text. A cell that doesn't apply to that station (a vertex on a station-number station) is empty and locked. After
each change the table is filled again, since one value can change others (a slope sets the next station's height)."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .ridge_core import log as ridge_log

GREY = QColor(130, 130, 130)
KEY = Qt.ItemDataRole.UserRole


class StationTable(QDialog):
    def __init__(self, dock, guid, parent=None):
        super().__init__(parent or dock)
        self.dock, self.s, self.guid = dock, dock.session, guid
        self.changed = 0
        self.setWindowTitle("Stations")
        self.resize(980, 380)
        lay = QVBoxLayout(self)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.table = QTableWidget(self)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        lay.addWidget(self.table, 1)
        self.said = QLabel("")
        self.said.setWordWrap(True)
        lay.addWidget(self.said)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        box.accepted.connect(self.accept)
        lay.addWidget(box)
        self.fill()
        self.table.itemChanged.connect(self._typed)

    # ---- filling
    def fill(self):
        from .ridge_core import panel

        cols, rows, notes = self.s.alignments.station_table(self.guid)
        self.cols, self.rows = cols, rows
        length = panel.unit_text(self.s.project)
        self.table.blockSignals(True)
        try:
            self.table.clear()
            self.table.setColumnCount(len(cols))
            self.table.setRowCount(len(rows))
            self.table.setHorizontalHeaderLabels([panel.field_label(c, length) for c in cols])
            for c, f in enumerate(cols):
                self.table.horizontalHeaderItem(c).setToolTip(f.tip)
            self.table.setVerticalHeaderLabels([r[1].split(" ")[0] for r in rows])
            for r, (key, summary, cells) in enumerate(rows):
                self.table.verticalHeaderItem(r).setToolTip(summary)
                for c, f in enumerate(cols):
                    self._cell(r, c, key, f, cells.get(f.key))
        finally:
            self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.note.setText("\n".join(notes) or "Gray: worked out from the stations either side (type to set it). "
                          "Each change is made at once, as in the panel.")  # fmt: skip

    def _cell(self, r, c, key, f, cell):
        locked = cell is None or cell.locked or not cell.shown
        if f.type == "choice" and not locked:
            combo = QComboBox()
            for value, label in f.choices:
                combo.addItem(label, value)
            k = combo.findData(cell.value)
            combo.setCurrentIndex(max(k, 0))
            combo.setProperty("ridge_key", key)
            combo.setProperty("ridge_field", f.key)
            if cell.grey:
                combo.setStyleSheet("color: gray")
            combo.currentIndexChanged.connect(lambda _i, w=combo: self._picked(w))
            self.table.setCellWidget(r, c, combo)
            return
        text = "" if (cell is None or not cell.shown) else _text(f, cell.value)
        it = QTableWidgetItem(text)
        it.setData(KEY, (key, f.key))
        if locked:
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it.setForeground(QBrush(GREY))
            it.setBackground(QBrush(QColor(0, 0, 0, 18)))
            it.setToolTip("Can't be set here: " + _why(f.key) if cell is not None and cell.shown else "")
        elif cell.grey:
            it.setForeground(QBrush(GREY))
            it.setToolTip("Worked out: type a value to set it here")
        self.table.setItem(r, c, it)

    # ---- typing
    def _typed(self, it):
        key, field = it.data(KEY)
        f = next(x for x in self.cols if x.key == field)
        raw = it.text().strip()
        try:
            value = _value(f, raw)
        except ValueError:
            self.said.setText(f"“{raw}” isn't a number: {f.label} left as it was")
            self.fill()
            return
        self._set(key, field, value)

    def _picked(self, combo):
        self._set(combo.property("ridge_key"), combo.property("ridge_field"), combo.currentData())

    def _set(self, key, field, value):
        try:
            self.guid = self.s.alignments.set_station_value(self.guid, key, field, value)
        except Exception as e:  # said in the table and the panel, the cell back as it was
            ridge_log.caught(e, "the stations table")
            self.said.setText(str(e))
            self.fill()
            return False
        self.changed += 1
        self.said.setText(f"Changed: {field.replace('_', ' ')} of {key}")
        self.fill()
        return True


def _text(f, value):
    if value is None or value == "":
        return ""
    if f.type in ("float", "int"):
        try:
            return f"{float(value):.{f.decimals}f}"
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def _value(f, raw):
    if f.type == "float":
        return float(raw) if raw else 0.0
    if f.type == "int":
        return int(float(raw)) if raw else 0
    return raw


def _why(field):
    from .ridge_core import panel

    if field in ("grade_by", "ground_offset", "elevation", "slope", "slope_after", "curve_by", "curve_length",
                 "curve_k"):  # fmt: skip
        return f"{panel.PROFILE_NOTE}, or the station next to it sets it"
    return "it follows from the station's kind"


def open_for(dock, guid, operations=None):
    """Show the table (modal); after it, the map and the panel as they are now."""
    d = StationTable(dock, guid)
    d.exec()
    if d.changed and operations is not None:
        operations.stations_changed(guid, d.guid, f"{d.changed} station value(s) changed")
    return d
