"""Qt widgets for the shared Ridge panel (see ridge_core.panel): the list-and-options
widget used by Terrain, Point Clouds, Entourage and Context, and option forms.

A list shows items (time or date, name, an eye to show or hide it, a check to switch it on
or off) with a toolbar attached above it (add, open a file, move up, move down; the bin at the
right), a grip below it to make it
taller, and the selected item's options underneath. What it lists and what the buttons do
come from a provider object:

    items() -> [panel.Item]
    add(button)               (optional) the + button was pressed
    open_file(button)         (optional) the Open button was pressed: pick a file to add
    move(id, step)            (optional) up -1 / down +1
    reorder(ids)              (optional) rows dragged into a new order
    remove(id)                (optional)
    set_on(id, on)            (optional) the check: does it run
    set_shown(id, shown)      (optional) the eye: is it visible
    rename(id, name)          (optional) a renamable row was renamed (double-click)
    options(id) -> panel.OptionsView
    set_option(id, key, value)
    action(id, action_id)     an options button was pressed
"""

from __future__ import annotations

from functools import partial

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .ridge_core import log as ridge_log


def small_button(text, slot, tip="", height=None):
    """A compact button (the height of a dropdown when given)."""
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    if height:
        b.setFixedHeight(height)
    b.clicked.connect(slot)
    return b


LIB_HOOK = [None]  # the dock's go_lib(section, value): set when the dock is built (0.40)


def _slot(fn, *args):
    """A button's slot: fn(*args) with what the signal passes (checked) left out; nothing when a widget it was
    given has been deleted (a form drawn again: its old buttons wait to be deleted; reading one crashed QGIS)."""
    from qgis.PyQt import sip

    if any(isinstance(a, sip.simplewrapper) and sip.isdeleted(a) for a in args):
        return None
    n = getattr(fn, "__code__", None)
    want = n.co_argcount if n is not None else len(args)
    return fn(*args[:want]) if want < len(args) else fn(*args)


def _to_lib(action, editor):
    from .ridge_core import panel

    value = editor.currentData() if hasattr(editor, "currentData") else ""
    if value in (None, "") and hasattr(editor, "currentText"):
        value = editor.currentText()
    if LIB_HOOK[0] is not None:
        _later(lambda: LIB_HOOK[0](panel.LIB_OF[action], str(value or "")))


def theme_icon(name):
    """A QGIS theme icon (the ones QGIS's own lists use), or None outside QGIS."""
    try:
        from qgis.core import QgsApplication

        icon = QgsApplication.getThemeIcon(name)
        return icon if not icon.isNull() else None
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "panel_qt.theme_icon")
        return None


class keep_place:
    """While a list or its options are built again, the panel stays where it was scrolled to (0.42, Fen 261209:
    "when I change the grade from point before, the whole system refreshes ... and it shoots back up to the top,
    that is very frustrating"). The rows are taken out before they are put back, the panel is shorter for a
    moment, and its scroll bar was left at the top. Put back at once, and again when Qt has laid the rows out."""

    def __init__(self, widget):
        from qgis.PyQt.QtWidgets import QScrollArea

        w = widget
        while w is not None and not isinstance(w, QScrollArea):
            w = w.parentWidget()
        self.bar = w.verticalScrollBar() if w is not None else None

    def __enter__(self):
        self.at = self.bar.value() if self.bar is not None else 0
        return self

    def _back(self):
        try:
            if self.bar is not None and self.bar.value() != self.at:
                self.bar.setValue(min(self.at, self.bar.maximum()))
        except RuntimeError:  # (the panel closed meanwhile)
            pass

    def __exit__(self, *exc):
        from qgis.PyQt.QtCore import QTimer

        self._back()
        if self.bar is not None:
            QTimer.singleShot(0, self._back)
        return False


class OneLine(QLabel):
    """An info line (Fen's principle 14, 0.8.7): one line, never wrapped; when the text is longer
    than the panel is wide it ends in "…", and the whole text is in the hover text (with any
    extra detail given)."""

    def __init__(self, text="", detail="", parent=None):
        super().__init__(parent)
        self._full, self._detail = "", detail
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(10)
        self.setText(text)

    def setText(self, text, detail=None):  # noqa: N802 (Qt's name)
        self._full = str(text or "")
        if detail is not None:
            self._detail = detail
        self.setToolTip("\n\n".join(t for t in (self._full, self._detail) if t))
        self._elide()

    def text(self):
        return self._full

    def setWordWrap(self, on):  # noqa: N802 -- never wraps (kept so older calls do no harm)
        super().setWordWrap(False)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        plain = self._full.replace("\n", "  ")
        w = max(10, self.width() - 4)
        super().setText(self.fontMetrics().elidedText(plain, Qt.TextElideMode.ElideRight, w))


class _Tree(QTreeWidget):
    """The list itself: rows can be dragged to a new place (like QGIS's own lists)."""

    def __init__(self, on_drop):
        super().__init__()
        self._on_drop = on_drop
        self.dropping = False
        self.on_icon_double_click = None  # (item) -> None: double-click on a row's kind icon

    def mouseDoubleClickEvent(self, event):
        """Double-clicking the kind icon (not the name) edits the item (RDG request 0.8.7); the
        name still renames on double-click."""
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        index = self.indexAt(pos)
        item = self.itemFromIndex(index) if index.isValid() else None
        if item is not None and index.column() == 1 and not item.icon(1).isNull() and self.on_icon_double_click:
            rect = self.visualRect(index)
            if pos.x() - rect.left() <= self.iconSize().width() + 6:
                self.on_icon_double_click(item)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def dropEvent(self, event):
        self.dropping = True
        try:
            super().dropEvent(event)
        finally:
            self.dropping = False
        self._on_drop()


class _ColumnLines:
    """Draws each cell as usual, then a very light line on its right (QGIS lists' column look)."""

    def __new__(cls, parent):
        from qgis.PyQt.QtGui import QColor, QPen
        from qgis.PyQt.QtWidgets import QStyledItemDelegate

        class Delegate(QStyledItemDelegate):
            def paint(self, painter, option, index):
                super().paint(painter, option, index)
                c = QColor(option.palette.mid().color())
                c.setAlpha(70)
                painter.save()
                painter.setPen(QPen(c, 1))
                r = option.rect
                painter.drawLine(r.right(), r.top(), r.right(), r.bottom())
                painter.restore()

        return Delegate(parent)


class _Grip(QWidget):
    """A thin handle under the list: drag it to make the list taller or shorter."""

    def __init__(self, target):
        super().__init__()
        self.target = target
        self.setFixedHeight(8)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip("Drag to make the list taller")
        self._y = None

    def paintEvent(self, _event):
        from qgis.PyQt.QtGui import QPainter

        p = QPainter(self)
        p.setPen(self.palette().mid().color())
        cx, cy = self.width() // 2, self.height() // 2
        for dx in (-6, -2, 2, 6):
            p.drawPoint(cx + dx, cy - 1)
            p.drawPoint(cx + dx, cy + 1)

    def mousePressEvent(self, e):
        self._y = e.globalPosition().y() if hasattr(e, "globalPosition") else e.globalY()
        self._h = self.target.height()

    def mouseMoveEvent(self, e):
        if self._y is None:
            return
        y = e.globalPosition().y() if hasattr(e, "globalPosition") else e.globalY()
        self.target.user_height = max(48, int(self._h + y - self._y))
        self.target.setFixedHeight(self.target.user_height)

    def mouseReleaseEvent(self, _e):
        self._y = None


class MarkedSlider(QWidget):
    """A horizontal slider with marks under it, each mark's name written upright below its tick
    (Fen 261130: the timeline's phases, the season's equinoxes and solstices; "placing the text
    vertically below the tick labels so it saves space"). Clicking a name moves the slider to it.
    moved(position 0..1) is called as it moves."""

    STEPS = 1000

    def __init__(self, moved, parent=None):
        from qgis.PyQt.QtWidgets import QSlider

        super().__init__(parent)
        self.moved = moved
        self.marks = []  # [(position 0..1, label)]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, self.STEPS)
        self.slider.valueChanged.connect(self._changed)
        lay.addWidget(self.slider)
        self.ticks = _Marks(self)
        lay.addWidget(self.ticks)
        self._quiet = False

    def set_marks(self, marks):
        self.marks = [(min(max(float(p), 0.0), 1.0), str(label)) for p, label in marks]
        self.ticks.update_height()
        self.ticks.update()

    def set_position(self, pos):
        self._quiet = True
        try:
            self.slider.setValue(round(min(max(float(pos), 0.0), 1.0) * self.STEPS))
        finally:
            self._quiet = False

    def position(self) -> float:
        return self.slider.value() / self.STEPS

    def _changed(self, _v):
        if not self._quiet:
            self.moved(self.position())

    def x_of(self, pos) -> float:
        """Where a position is across the widget (the slider's groove, its handle's center)."""
        from qgis.PyQt.QtWidgets import QStyle, QStyleOptionSlider

        opt = QStyleOptionSlider()
        self.slider.initStyleOption(opt)
        handle = self.slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self.slider
        )
        span = max(self.slider.width() - handle.width(), 1)
        return handle.width() / 2 + pos * span


class _Marks(QWidget):
    """The ticks and the upright names under a MarkedSlider."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.update_height()

    def update_height(self):
        fm = self.fontMetrics()
        longest = max((fm.horizontalAdvance(label) for _p, label in self.owner.marks), default=0)
        self.setFixedHeight(6 + min(longest, 140) + 4)

    def paintEvent(self, _event):  # noqa: N802
        from qgis.PyQt.QtGui import QPainter

        p = QPainter(self)
        p.setPen(self.palette().text().color())
        fm = self.fontMetrics()
        for pos, label in self.owner.marks:
            x = self.owner.x_of(pos)
            p.drawLine(int(x), 0, int(x), 5)
            p.save()
            tx = x - (fm.ascent() - fm.descent()) / 2  # (centred on its tick, kept inside the widget)
            tx = min(max(tx, fm.descent()), self.width() - fm.ascent())
            p.translate(tx, 7)
            p.rotate(90)  # upright, read top to bottom
            p.drawText(0, 0, fm.elidedText(label, Qt.TextElideMode.ElideRight, 140))
            p.restore()

    def mousePressEvent(self, e):  # noqa: N802
        x = e.position().x() if hasattr(e, "position") else e.x()
        best = min(self.owner.marks, key=lambda m: abs(self.owner.x_of(m[0]) - x), default=None)
        if best is not None and abs(self.owner.x_of(best[0]) - x) < 12:
            self.owner.slider.setValue(round(best[0] * self.owner.STEPS))


class RidgeList(QWidget):
    """The shared list: toolbar, resizable list with checkboxes, options of the selection."""

    ROWS_MIN, ROWS_MAX = 3, 6  # automatic height in rows, until the user drags the grip

    def __init__(
        self, provider, add=True, move=True, remove=True, checks=True, add_tip="Add", parent=None, key="", caret=""
    ):
        super().__init__(parent)
        self.provider = provider
        self.key = key
        self.checks = checks
        self.can_move = move
        self._filling = False
        outer = lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        from .ridge_core import panel

        self.caret_box = None
        if caret:  # the list under a caret of its own, the options below it (Fen 261123: "Operations")
            from qgis.gui import QgsCollapsibleGroupBox

            self.caret_box = QgsCollapsibleGroupBox(caret)
            self.caret_box.setObjectName(f"ridge_caret_{key}")
            lay = QVBoxLayout(self.caret_box)
            lay.setContentsMargins(2, 2, 2, 2)
            lay.setSpacing(0)
            outer.addWidget(self.caret_box)

        # one toolbar for every list, attached to its top (RDG request 0.8.5): + and Open at the left,
        # then ▲ ▼, the bin at the right; QGIS's own icons; every button says what it does
        tools = panel.LIST_TOOLS.get(key, {})
        add_tip = tools.get("add", add_tip) if tools else add_tip
        open_tip = tools.get("open")
        bar_frame = QFrame()
        bar_frame.setFrameShape(QFrame.Shape.StyledPanel)
        bar_frame.setObjectName("ridge_list_bar")
        bar = QHBoxLayout(bar_frame)
        bar.setContentsMargins(2, 0, 2, 0)
        bar.setSpacing(1)
        self.buttons = {}
        add = add and bool(add_tip) and hasattr(provider, "add")
        can_open = bool(open_tip) and hasattr(provider, "open_file")
        for bkey, icon, text, tip, on in (
            ("add", "/symbologyAdd.svg", "+", add_tip, add),
            ("open", "/mActionFileOpen.svg", "Open", open_tip, can_open),
            ("up", "/mActionArrowUp.svg", "▲", panel.TIPS["list_up"], move),
            ("down", "/mActionArrowDown.svg", "▼", panel.TIPS["list_down"], move),
            # show all / none (Fen 261125), at the end of the icons, on lists with eyes
            (
                "show_all",
                "/mActionShowAllLayers.svg",
                "👁",
                panel.TIPS["list_show_all"],
                hasattr(provider, "set_shown"),
            ),
            # 0.59.0: the selected one into edit mode (its feature selected, its layer editing, zoomed to)
            ("edit", "/mActionToggleEditing.svg", "✎", panel.TIPS["list_edit"], key in EDIT_ROLES),
            ("stretch", "", "", "", True),
            ("remove", "/mActionDeleteSelected.svg", "🗑", panel.TIPS["list_remove"], remove),
        ):
            if bkey == "stretch":
                bar.addStretch(1)
                continue
            if not on:
                continue
            b = QToolButton()
            ic = theme_icon(icon)
            if ic is not None:
                b.setIcon(ic)
            else:
                b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            self.buttons[bkey] = b
            bar.addWidget(b)
        if add:
            self.buttons["add"].clicked.connect(lambda: provider.add(self.buttons["add"]))
        if can_open:
            self.buttons["open"].clicked.connect(lambda: provider.open_file(self.buttons["open"]))
        if move:
            self.buttons["up"].clicked.connect(lambda: self._move(-1))
            self.buttons["down"].clicked.connect(lambda: self._move(1))
        if remove:
            self.buttons["remove"].clicked.connect(self._remove)
        if "show_all" in self.buttons:
            self.buttons["show_all"].clicked.connect(self.show_all)
        if "edit" in self.buttons:
            self.buttons["edit"].clicked.connect(lambda: self.edit_current())
        if self.buttons:
            lay.addWidget(bar_frame)

        self.tree = _Tree(self._dropped)
        self.tree.user_height = None
        # info, name, eye, check, id (the id is shown second: see below), note (just after the name)
        self.tree.setColumnCount(7)  # (0.31: and the row's own icons, last)
        # column headers like QGIS's own lists (Layer Styling); drag a header to move its column
        self.tree.setHeaderLabels([*panel.headers(self.key), panel.tag_header(self.key),
                                   panel.NOTE_HEADERS.get(self.key, ""), ""])  # fmt: skip
        self.tree.setColumnHidden(6, True)
        self.tagged = key in panel.TAGGED_LISTS
        if self.tagged:  # RDG request 0.8.6: the id between Time and Name
            self.tree.header().moveSection(4, 1)
        else:
            self.tree.setColumnHidden(4, True)
        if key in panel.NOTE_HEADERS:  # a plant's Status (Fen 261125), after its name
            hd = self.tree.header()
            hd.moveSection(hd.visualIndex(5), hd.visualIndex(1) + 1)
        else:
            self.tree.setColumnHidden(5, True)
        self.tree.setHeaderHidden(False)
        self.tree.header().setSectionsMovable(True)
        self.tree.header().setFirstSectionMovable(True)
        self.tree.header().setHighlightSections(False)
        if not checks:
            self.tree.setColumnHidden(3, True)
        if key in ("stations", "assemblies", "assembly_layers"):  # nothing to show or hide (0.31: assemblies)
            self.tree.setColumnHidden(2, True)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setItemDelegate(_ColumnLines(self.tree))  # a very light line between columns
        if move and hasattr(provider, "reorder"):
            from qgis.PyQt.QtWidgets import QAbstractItemView

            self.tree.setDragEnabled(True)
            self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
            self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
            self.tree.setDropIndicatorShown(True)
        self.tree.itemSelectionChanged.connect(self._selected)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemDoubleClicked.connect(self._double_clicked)
        self.tree.on_icon_double_click = self._edit
        from qgis.PyQt.QtWidgets import QAbstractItemView as _V

        self.tree.setEditTriggers(_V.EditTrigger.DoubleClicked | _V.EditTrigger.EditKeyPressed)
        self._eye = (theme_icon("/mActionShowAllLayers.svg"), theme_icon("/mActionHideAllLayers.svg"))
        # Shift/Ctrl-click several, in every list (Fen 0.9.0: the rail preview; Fen 261202: "everything
        # should work with multiple select in the lists": the eye, Run and the bin act on all of them)
        self.tree.setSelectionMode(_V.SelectionMode.ExtendedSelection)
        # 0.45 (Fen 261210: "Directly above all lists ... on the left half of the row ... a type filter pulldown
        # and on the right half ... a search"): every list; the types are those in the list
        from qgis.PyQt.QtWidgets import QComboBox, QLineEdit

        frow = QWidget()
        frow.setObjectName(f"ridge_filter_{key}")
        fl = QHBoxLayout(frow)
        fl.setContentsMargins(0, 1, 0, 1)
        fl.setSpacing(2)
        self.kind_filter = QComboBox()
        self.kind_filter.setObjectName(f"ridge_kind_{key}")
        self.kind_filter.setToolTip("Show only the rows of this type")
        self.kind_filter.addItem("All types", "")
        self.kind_filter.activated.connect(lambda _i: self._apply_search())
        self.search = QLineEdit()
        self.search.setObjectName(f"ridge_search_{key}")
        self.search.setPlaceholderText("Search…")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Show only the rows with these words in them (name, id, info)")
        self.search.textChanged.connect(lambda _t: self._apply_search())
        fl.addWidget(self.kind_filter, 1)
        fl.addWidget(self.search, 1)
        lay.addWidget(frow)
        lay.addWidget(self.tree)
        lay.addWidget(_Grip(self.tree))
        below = provider.below_list() if hasattr(provider, "below_list") else None
        if below is not None and getattr(provider, "tools_above_caret", False) and self.caret_box is not None:
            # 0.42 (Fen 261209: "could the rail preview / station labels / vertex buttons be above the
            # operations carrot menu so theyre always visible?")
            outer.insertWidget(0, below)
        elif below is not None:  # the provider's own row under the list (Rail Preview Rough / Precise)
            lay.addWidget(below)
        self.in_caret = None
        if self.caret_box is not None and key in panel.CARET_HOLDS_OPTIONS:
            # 0.35 (Fen 261207): the picked item's settings, buttons and Advanced inside the list's own caret
            self.in_caret = QVBoxLayout()
            self.in_caret.setContentsMargins(0, 4, 0, 0)
            self.in_caret.setSpacing(4)
            lay.addLayout(self.in_caret)
        self.options = QWidget()
        self.options_lay = QVBoxLayout(self.options)
        self.options_lay.setContentsMargins(0, 2, 0, 0)
        self.options_lay.setSpacing(4)
        self.options_box = None
        own = panel.OPTIONS_CARETS.get(key)
        if own:  # its options under a caret of their own (0.25, Fen 261204)
            from qgis.gui import QgsCollapsibleGroupBox

            self.options_box = QgsCollapsibleGroupBox(panel.LABELS[own])
            self.options_box.setObjectName(f"ridge_options_{key}")
            inner = QVBoxLayout(self.options_box)
            inner.setContentsMargins(2, 2, 2, 2)
            inner.setSpacing(0)
            inner.addWidget(self.options)
            outer.addWidget(self.options_box)
        else:
            outer.addWidget(self.options)
        self._fit()

    def _fit(self):
        """The list's height: what the user dragged it to, else 3 to 6 rows."""
        if self.tree.user_height:
            self.tree.setFixedHeight(self.tree.user_height)
            return
        n = min(max(self.tree.topLevelItemCount(), self.ROWS_MIN), self.ROWS_MAX)
        row = self.tree.sizeHintForRow(0) if self.tree.topLevelItemCount() else 0
        row = row if row > 0 else self.tree.fontMetrics().height() + 6
        head = self.tree.header().sizeHint().height() if not self.tree.isHeaderHidden() else 0
        self.tree.setFixedHeight(n * row + head + 2 * self.tree.frameWidth() + 4)

    def _dropped(self):
        rows = [self.tree.topLevelItem(k) for k in range(self.tree.topLevelItemCount())]
        ids = [r.data(1, Qt.ItemDataRole.UserRole) for r in rows]
        self.provider.reorder([i for i in ids if i is not None])
        self.refresh()

    # ---- items

    def select_id(self, ident) -> bool:
        """Make this item the chosen one (its options shown), as a click would."""
        if hasattr(self.provider, "reveal") and self.provider.reveal(ident):
            self.refresh()  # (the plants list: its type opened, so a row the app picks itself is there)
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if row.data(1, Qt.ItemDataRole.UserRole) == ident:
                self.tree.clearSelection()
                self.tree.setCurrentItem(row)
                return True
        return False

    def _life_session(self):
        return getattr(self.provider, "s", None) or getattr(getattr(self.provider, "dock", None), "session", None)

    def _with_life(self, i, view):
        """A row's options with its Name, Created in and Demolished in first, where its list has them (0.105.55:
        asked of the session, once for every list)."""
        s = self._life_session()
        return s.list_life(self.key, i, view) if s is not None and hasattr(s, "list_life") else view

    def _set_option(self, i, k, v):
        """One option set: one of the first three (the session's), or the list's own."""
        s = self._life_session()
        if s is not None and hasattr(s, "set_list_life") and s.set_list_life(self.key, i, k, v):
            dock = getattr(self.provider, "dock", None)
            said = getattr(s, "last_life_said", "")
            if dock is not None:
                if said:
                    dock.result("INFO", said)
                dock.refresh_ui()
            return None
        return self.provider.set_option(i, k, v)

    def edit_current(self):
        """The selected item into edit mode (0.59.0): its feature selected in its layer, that layer the active one
        with editing on, the map zoomed to it. Said when there is nothing to edit."""
        ident = self.current_id()
        if not ident:
            return _say_edit("Select one first")
        s = getattr(self.provider, "s", None) or getattr(getattr(self.provider, "dock", None), "session", None)
        if s is None:
            return None
        LAST_EDITABLE[0] = self
        target, said = s.edit_target(self.key, ident) if hasattr(s, "edit_target") else (ident, "")
        if said:
            _say_edit(said)
        if not target:
            return None
        return edit_feature(s, EDIT_ROLES.get(self.key, ()), target)

    def current_id(self):
        it = self.tree.currentItem()
        return it.data(1, Qt.ItemDataRole.UserRole) if it is not None else None

    def selected_ids(self) -> list:
        """The selected rows' ids (several with Shift/Ctrl-click where the list allows it)."""
        ids = [r.data(1, Qt.ItemDataRole.UserRole) for r in self.tree.selectedItems()]
        cur = self.current_id()
        return ids or ([cur] if cur is not None else [])

    def refresh(self, options=True):
        """Fill the list from the provider, keeping the selection; options: the selected item's
        options below rebuilt too (not after an eye: Fen 261202, the list should feel snappy)."""

        from qgis.PyQt import sip

        if sip.isdeleted(self):  # (0.105.38: a list whose form was built again: nothing to fill, never an error)
            return
        with keep_place(self):
            self._refresh(options)
        self._fill_kinds()
        self._apply_search()  # (the rows are new: filtered again)

    def _fill_kinds(self):
        """The type pulldown: All types and the kinds there are in the list now (the one chosen kept)."""
        from .ridge_core import panel

        box = getattr(self, "kind_filter", None)
        if box is None:
            return
        want = box.currentData() or ""
        choices = panel.filter_kinds(list(getattr(self, "_items", {}).values()))
        box.blockSignals(True)
        box.clear()
        for value, label in choices:
            box.addItem(label, value)
        i = box.findData(want)
        box.setCurrentIndex(i if i >= 0 else 0)
        box.blockSignals(False)

    def _apply_search(self) -> int:
        """Rows not of the type chosen, or without the searched words, hidden (a row with a child that is shown
        stays). Returns how many rows are shown."""
        from .ridge_core import panel

        kind = self.kind_filter.currentData() or "" if getattr(self, "kind_filter", None) is not None else ""
        want = self.search.text().strip() if self.search is not None else ""
        items = getattr(self, "_items", {})

        def visit(row) -> bool:
            it = items.get(row.data(1, Qt.ItemDataRole.UserRole))
            if it is not None:
                own = panel.matches(it, kind, want)
            else:
                own = (not kind) and (not want or all(w in " ".join(row.text(c) for c in range(row.columnCount()))
                                                    .lower() for w in want.lower().split()))  # fmt: skip
            kids = [visit(row.child(i)) for i in range(row.childCount())]
            keep = own or any(kids)
            row.setHidden(not keep)
            return keep

        root = self.tree.invisibleRootItem()
        return sum(visit(root.child(i)) for i in range(root.childCount()))

    def _refresh(self, options=True):
        from .ridge_core import panel

        keep = self.current_id()
        keep_all = set(self.selected_ids())
        self._filling = True
        self.tree.clear()
        items = self.provider.items()
        self._items = {it.id: it for it in items}
        for it in items:
            row = QTreeWidgetItem([it.info, ("⚠ " if it.error else "") + it.label, "", "", it.tag, it.note])
            if self.key in panel.TREE_LISTS:  # a tree in a list (0.24.1): each level its own colour, types bold
                from qgis.PyQt.QtGui import QBrush, QColor

                row.setForeground(1, QBrush(QColor(panel.LEVEL_COLOURS[min(it.level, 2)])))
                if getattr(it, "own", False):  # 0.83.0 (Fen 261217): a plant with values of its own, green
                    row.setForeground(1, QBrush(QColor(panel.OWN_COLOUR)))
                if it.level == 0:
                    f = row.font(1)
                    f.setBold(True)
                    row.setFont(1, f)
            if it.note_tip:
                row.setToolTip(5, it.note_tip)
            row.setData(1, Qt.ItemDataRole.UserRole, it.id)
            if it.note.startswith("#") and len(it.note) == 7:  # a swatch (Fen 261201)
                from qgis.PyQt.QtGui import QBrush, QColor

                row.setText(5, "")
                row.setBackground(5, QBrush(QColor(it.note)))
                editable = hasattr(self.provider, "set_colour")
                row.setToolTip(5, f"{it.note}" + (": double-click to choose another color" if editable else ""))
            icons = panel.KIND_ICONS.get(it.kind)
            kind_icon = theme_icon(icons[0]) if icons else None
            if kind_icon is not None:  # RDG request 0.8.6: a small icon for each kind
                row.setIcon(1, kind_icon)
            if it.tag:
                row.setToolTip(4, f"{panel.KIND_NAMES.get(it.kind, it.kind)} {it.tag}: its id, also on the map")
            row.setToolTip(1, it.error or (it.label + ("  (double-click to rename)" if it.renamable else "")))
            row.setTextAlignment(0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            flags = row.flags() & ~Qt.ItemFlag.ItemIsDropEnabled  # dropped between rows, never onto one
            if it.renamable and hasattr(self.provider, "rename"):
                flags |= Qt.ItemFlag.ItemIsEditable
            row.setFlags(flags)
            if it.shown is not None:
                icon = self._eye[0 if it.shown else 1]
                if icon is not None:
                    row.setIcon(2, icon)
                else:
                    row.setText(2, "👁" if it.shown else "–")
                row.setToolTip(2, "Shown: click to hide" if it.shown else "Hidden: click to show")
            if self.checks and it.on is not None:
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(3, Qt.CheckState.Checked if it.on else Qt.CheckState.Unchecked)
                row.setToolTip(3, "Runs: untick to switch it off" if it.on else "Switched off: tick to run it")
            self.tree.addTopLevelItem(row)
            if it.actions:  # 0.31 (Fen 261205): the row's own icons, at its end
                self._row_actions(row, it)
        self.tree.setColumnHidden(6, not any(it.actions for it in items))
        for c in (0, 2, 3, 4, 5, 6):
            self.tree.resizeColumnToContents(c)
        self.tree.header().setStretchLastSection(False)
        from qgis.PyQt.QtWidgets import QHeaderView

        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._filling = False
        target = keep if keep in {i.id for i in items} else (items[0].id if items else None)
        self.tree.blockSignals(True)  # build the options once, below
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if row.data(1, Qt.ItemDataRole.UserRole) == target:
                self.tree.setCurrentItem(row)
                break
        for i in range(self.tree.topLevelItemCount()):  # several selected (Shift/Ctrl-click) stay so
            row = self.tree.topLevelItem(i)
            if row.data(1, Qt.ItemDataRole.UserRole) in keep_all:
                row.setSelected(True)
        self.tree.blockSignals(False)
        self._fit()
        if options:
            with ridge_log.timed(f"{self.key or 'list'}: options rebuilt"):
                self._selected(sync=False)  # a refresh never moves the map's selection

    def _row_actions(self, row, it):
        """A row's icons (0.31): each does its action on that row (the row picked first)."""
        from .ridge_core import panel

        holder = QWidget()
        lay = QHBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        for action, look, tip in it.actions:
            b = QToolButton()
            b.setAutoRaise(True)
            icon = theme_icon(panel.ROW_ICONS.get(look, ("",))[0])
            if icon is not None:
                b.setIcon(icon)
            else:
                b.setText(panel.LABELS.get(action, action)[:1])
            b.setToolTip(tip or panel.LABELS.get(action, action))
            b.setObjectName(f"ridge_row_{action}")
            b.clicked.connect(lambda _=False, i=it.id, a=action: self._row_action(i, a))
            lay.addWidget(b)
        self.tree.setItemWidget(row, 6, holder)

    def _row_action(self, i, action):
        self.select_id(i)
        if hasattr(self.provider, "action"):
            self.provider.action(i, action)

    def _move(self, step):
        i = self.current_id()
        if i is not None:
            self.provider.move(i, step)
            self.refresh()

    def _remove(self):
        """The bin: the selected items, all of them (one question for several, Fen 261202)."""
        ids = [i for i in self.selected_ids() if i is not None]
        if not ids:
            return
        if len(ids) == 1:
            self.provider.remove(ids[0])
            self.refresh()
            return
        if not ask(self, f"Remove these {len(ids)} items?"):
            return
        _CONFIRMED[0] = True
        try:
            for i in ids:
                try:
                    self.provider.remove(i)
                except Exception as ridge_error:  # (one that can't go doesn't stop the rest; said)
                    ridge_log.caught(ridge_error, "removing one of several selected items")
        finally:
            _CONFIRMED[0] = False
        self.refresh()

    def _together(self, ident) -> list:
        """The items an eye or a Run tick on ident acts on: all the selected ones when it is one of
        them, else just it."""
        sel = self.selected_ids()
        return sel if ident in sel and len(sel) > 1 else [ident]

    def _changed(self, row, col):
        if self._filling or self.tree.dropping:
            return
        ident = row.data(1, Qt.ItemDataRole.UserRole)
        if col == 3:
            on = row.checkState(3) == Qt.CheckState.Checked
            together = self._together(ident)
            with ridge_log.timed(f"{self.key or 'list'}: Run for {len(together)} item(s)"):
                for i in together:
                    self.provider.set_on(i, on)
            if len(together) > 1:
                from qgis.PyQt.QtCore import QTimer

                QTimer.singleShot(0, lambda: self.refresh(options=False))  # (the other rows' ticks)
        elif col == 1 and hasattr(self.provider, "rename"):
            it = self._items.get(ident)
            text = row.text(1).removeprefix("⚠ ")
            if it is not None:
                text = text.removeprefix(it.prefix)
                if it.suffix and text.endswith(it.suffix):  # (0.33: an assembly's layers after its name)
                    text = text[: -len(it.suffix)]
            if it is not None and text.strip() and text.strip() != it.name:
                self.provider.rename(ident, text.strip())
            from qgis.PyQt.QtCore import QTimer

            QTimer.singleShot(0, self.refresh)  # show the stored name (with its prefix)

    def _edit(self, row):
        """Edit the item where it is drawn (its layer in editing, its feature selected)."""
        ident = row.data(1, Qt.ItemDataRole.UserRole)
        if hasattr(self.provider, "edit"):
            try:
                self.provider.edit(ident)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "RidgeList.edit")

    def _double_clicked(self, row, col):
        """A color swatch double-clicked: the color picker (Fen 261201, Slope Analysis)."""
        if col != 5 or not hasattr(self.provider, "set_colour"):
            return
        from qgis.PyQt.QtGui import QColor
        from qgis.PyQt.QtWidgets import QColorDialog

        it = self._items.get(row.data(1, Qt.ItemDataRole.UserRole))
        if it is None:
            return
        c = QColorDialog.getColor(QColor(it.note or "#808080"), self, "Color")
        if c.isValid():
            self.provider.set_colour(it.id, c.name())
            self.refresh()

    def caret_zone(self, row) -> tuple:
        """(left, right) of a tree row's caret in the name column, in the list's own pixels:
        from the column's edge to just past the caret, so its indent is part of the target."""
        from .ridge_core import panel

        it = self._items.get(row.data(1, Qt.ItemDataRole.UserRole))
        if it is None or not it.caret:
            return (0, 0)
        left = self.tree.columnViewportPosition(1)
        text = panel.TREE_INDENT * it.level + panel.CARETS[it.caret]
        return (left, left + self.tree.fontMetrics().horizontalAdvance(text) + 6)

    def click_caret(self, row) -> bool:
        """A tree row's caret clicked: the row opens or closes, and the list is filled again."""
        ident = row.data(1, Qt.ItemDataRole.UserRole)
        if not hasattr(self.provider, "toggle") or not self.provider.toggle(ident):
            return False
        self.refresh()
        return True

    def _clicked(self, row, col):
        """The eye: show or hide the item. A tree row's caret: open or close it (0.24.1; a click
        on the name only selects)."""
        from .ridge_core import panel

        if col == 1 and self.key in panel.TREE_LISTS:
            from qgis.PyQt.QtGui import QCursor

            x = self.tree.viewport().mapFromGlobal(QCursor.pos()).x()
            lo, hi = self.caret_zone(row)
            if lo <= x < hi:
                self.click_caret(row)
            return
        if col != 2 or not hasattr(self.provider, "set_shown"):
            return
        it = self._items.get(row.data(1, Qt.ItemDataRole.UserRole))
        if it is not None and it.shown is not None:
            together = self._together(it.id)
            with ridge_log.timed(f"{self.key or 'list'}: eye for {len(together)} item(s)"):
                for i in together:
                    other = self._items.get(i)
                    if other is not None and other.shown is not None:
                        self.show_item(i, not it.shown)
            with ridge_log.timed(f"{self.key or 'list'}: list redrawn after the eye"):
                self.refresh(options=False)  # (the options below don't change: not rebuilt)

    def show_item(self, ident, on: bool):
        """Show or hide one item, and remember it in the IFC (both apps the same: 0.18)."""
        s = getattr(self.provider, "s", None)
        if s is not None and getattr(s, "project", None) is not None and self.key:
            s.set_item_hidden(self.key, ident, not on)
        self.provider.set_shown(ident, on)  # (after: a slope class's look reads it)

    def show_all(self):
        """The show all / none button (Fen 261125): everything hidden if anything shows, else all shown."""
        # (a provider's eye_items: everything with an eye, in the list now or not: the plants' species, 0.29)
        items = [it for it in getattr(self.provider, "eye_items", self.provider.items)() if it.shown is not None]
        on = not any(it.shown for it in items)
        todo = [it.id for it in items if it.shown != on]
        s = getattr(self.provider, "s", None)
        if s is not None and getattr(s, "project", None) is not None and self.key:
            s.set_items_hidden(self.key, todo, not on)  # (0.26: one write to the IFC for all of them)
        for ident in todo:
            self.provider.set_shown(ident, on)
        self.refresh()

    def apply_saved(self):
        """Show and hide the items as the IFC says (on opening a project: the same in both apps)."""
        s = getattr(self.provider, "s", None)
        if s is None or getattr(s, "project", None) is None or not hasattr(self.provider, "set_shown"):
            return
        hidden = s.view_hidden()
        for it in self.provider.items():
            if it.shown is not None and it.shown == (f"{self.key}:{it.id}" in hidden):
                self.provider.set_shown(it.id, not it.shown)
        self.refresh()

    # ---- options of the selection

    advanced_holder = None  # 0.31: a layout elsewhere that takes the options' Advanced (Hardscape: below Assemblies)

    def _selected(self, sync=True):
        """A row picked: its options built again below. 0.43.1 (Fen 261210: "When I change selections under
        Stations, its still refreshing and scrolling the panel up to operations"): the panel keeps its place
        while the options are taken out and put back, and the list keeps the keyboard."""
        had_focus = self.tree.hasFocus()
        with keep_place(self):
            self._selected_now(sync)
        if had_focus:
            self.tree.setFocus()

    _options_shown = None  # (0.52) what the options below were built from, when they can be kept: see _same_options

    def _clear_options(self):
        self._options_shown = None
        for lay in (self.options_lay, self.advanced_holder, self.in_caret):
            while lay is not None and lay.count():
                w = lay.takeAt(0).widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()

    @staticmethod
    def _options_key(i, view):
        """Everything a plain options form is built from, as text: the item and the view's every field, value,
        choice, line and button. None: not a form that can be kept (it holds lists or a preview of its own, which
        show more than the view says)."""
        if isinstance(view, QWidget) or view is None:
            return None
        if getattr(view, "sublist", "") or getattr(view, "more_sublists", ()):
            return None
        try:
            return repr((i, sorted(vars(view).items(), key=lambda kv: kv[0])))
        except TypeError:
            return None

    def _options_there(self) -> bool:
        return any(lay is not None and lay.count() for lay in (self.options_lay, self.in_caret))

    def _selected_now(self, sync=True):
        i = self.current_id()
        if i is None:
            self._clear_options()
        elif self.key in EDIT_ROLES and not self._filling:
            LAST_EDITABLE[0] = self
        if hasattr(self.provider, "picked") and not self._filling:
            try:  # the selected rows (the rail preview shows these)
                self.provider.picked(self.selected_ids() if i is not None else [])
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "RidgeList.picked")
        if i is None:
            return
        if sync and hasattr(self.provider, "select") and not self._filling:
            try:  # RDG request 0.8.6: the item is selected on the map and in the Layers panel too
                with ridge_log.timed(f"{self.key or 'list'}: selected on the map"):
                    self.provider.select(i)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "RidgeList.select")
        try:
            with ridge_log.timed(f"{self.key or 'list'}: its options worked out"):
                view = self.provider.options(i)
                view = self._with_life(i, view)  # (0.105.55: its Name, Created in and Demolished in first)
        except RuntimeError as ridge_error:  # an item no longer in the file (picked in the one open before)
            if "not found" not in str(ridge_error):
                raise
            ridge_log.caught(ridge_error, "RidgeList options: the item is gone")
            view = None
        # 0.52 (the review of 0.48's C5; principle 15): the options are built again only when what they show
        # changed. Every refresh of the panel took out and rebuilt all 41 forms (0.6 s on Site A, and a
        # caret opened inside a form shut again). The same item, the same fields, values, choices, lines and
        # buttons: the widgets there are the ones that would be built, so they stay.
        key = self._options_key(i, view) if getattr(self, "key", "") != "materials" else None
        if key is not None and key == self._options_shown and self._options_there():
            return
        self._clear_options()
        if view is None:  # nothing to show (the list refills with this file's items)
            return
        if isinstance(view, QWidget):
            self.options_lay.addWidget(view)
            return
        self._options_shown = key
        from .ridge_core import panel

        own = self.in_caret if self.in_caret is not None else self.options_lay  # (0.35: inside the list's caret)
        top = getattr(view, "buttons_top", [])
        if top:  # 0.33 (Fen 261206): Edit, Save (local), Save (office) … between the list and the rest
            bar = QWidget()
            bar.setObjectName("ridge_buttons_top")
            hl = QHBoxLayout(bar)
            hl.setContentsMargins(0, 0, 0, 0)
            for action, label in top:
                b = QPushButton(label)
                b.setObjectName(f"ridge_{action}")
                b.setToolTip(panel.TIPS.get(action, label))
                b.clicked.connect(lambda _=False, a=action: self.provider.action(i, a))
                hl.addWidget(b)
            own.addWidget(bar)
        form = options_form(
            view, lambda k, v: self._set_option(i, k, v), lambda a: self.provider.action(i, a), keep_last=True
        )
        own.addWidget(form)

        for action, label in view.buttons:
            b = QPushButton(label)
            b.setToolTip(panel.TIPS.get(action, label))
            b.clicked.connect(lambda _=False, a=action: self.provider.action(i, a))
            own.addWidget(b)
        subs = [x for x in (getattr(view, "sublist", ""), *getattr(view, "more_sublists", ())) if x]
        for n_sub, sub in enumerate(subs if hasattr(self.provider, "sublist") else []):
            # a Linear's stations, and its vertices (0.33.4): each a list of their own
            from qgis.gui import QgsCollapsibleGroupBox

            from .ridge_core import panel

            title = (getattr(view, "sublist_titles", None) or {}).get(sub) or panel.LABELS.get(sub, sub.title())
            box = QgsCollapsibleGroupBox(title)  # its own caret (Fen 261122)
            box.setObjectName(f"ridge_section_{sub}")
            if n_sub:  # (the second, the vertices, closed until opened)
                box.setCollapsed(True)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(2, 2, 2, 2)
            lst = RidgeList(self.provider.sublist(i, sub), move=sub in panel.MOVABLE_SUBLISTS, checks=False, key=sub)
            lst.setObjectName(f"ridge_list_{sub}")
            bl.addWidget(lst)
            if sub == "stations" and hasattr(self.provider, "dock"):  # 0.43 (Fen 261209): every station at once
                tb = QPushButton(panel.LABELS["station_table"])
                tb.setObjectName("ridge_station_table")
                tb.setToolTip(panel.TIPS["station_table"])

                def table(_c=False, guid=i, prov=self.provider):
                    from .station_table import open_for

                    open_for(prov.dock, guid, prov)

                tb.clicked.connect(table)
                bl.addWidget(tb)
            self.options_lay.addWidget(box)
            if not n_sub:
                self.sub = lst
            # (read before the list is filled: filling it picks its first row, which became the one kept, so a
            # station changed lost its place to the first: Fen 261207)
            keep = getattr(self.provider.s, "vertex_pick" if sub == "vertices" else "station_pick", "")
            lst.refresh()
            if keep:
                lst.select_id(keep)
        if getattr(self, "key", "") == "materials" and i is not None:  # 0.44: the material's preview, to scale
            try:
                self.options_lay.addWidget(material_preview_box(self.provider.s, i))
            except Exception as e:  # never silently, never in the way of the options
                ridge_log.caught(e, "drawing the material's preview")
        if "xsection_pieces" in subs:  # 0.37 (Fen 261207/08): the cross-section drawn in 2D, under its Pieces
            try:
                self.options_lay.addWidget(xsection_preview_box(self.provider.s, i))
            except Exception as e:  # never silently, never in the way of the options
                ridge_log.caught(e, "drawing the profile preview")
        for w in form.last:  # Advanced at the very bottom (Fen 261123)
            (self.advanced_holder or own).addWidget(w)


def material_preview_box(session, name):
    """A material's preview (0.44, Fen 261210: "a little material preview too with scale"): its pattern or picture
    at its scale (ridge_core.materials.swatch, the same Blender shows) with a scale bar, and a line saying it."""
    import numpy as np
    from qgis.PyQt.QtGui import QImage, QPixmap

    from .ridge_core import materials, panel

    box = QWidget()
    box.setObjectName("ridge_material_preview")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(2, 2, 2, 2)
    picture = None
    path = materials.picture_path(session.project, name)
    if path is not None:
        qi = QImage(str(path))
        if not qi.isNull():
            fmt = getattr(QImage, "Format_RGBA8888", None) or QImage.Format.Format_RGBA8888
            qi = qi.convertToFormat(fmt).scaled(256, 256)
            ptr = qi.constBits()
            if hasattr(ptr, "setsize"):
                ptr.setsize(qi.sizeInBytes() if hasattr(qi, "sizeInBytes") else qi.byteCount())
            picture = np.frombuffer(bytes(ptr), np.uint8).reshape(qi.height(), qi.bytesPerLine() // 4, 4)[:, :256]
    img, caption = session.assemblies.material_swatch(name, picture=picture)
    n = img.shape[0]
    fmt = getattr(QImage, "Format_RGBA8888", None) or QImage.Format.Format_RGBA8888
    pix = QPixmap.fromImage(QImage(np.ascontiguousarray(img).tobytes(), n, n, 4 * n, fmt).copy()).scaled(160, 160)
    label = QLabel()
    label.setObjectName("ridge_material_swatch")
    label.setPixmap(pix)
    label.setToolTip(panel.LABELS["material_preview"])
    lay.addWidget(label)
    words = QLabel(caption)
    words.setObjectName("ridge_material_caption")
    lay.addWidget(words)
    return box


PREVIEW_SIZE = "ridge/xsection_preview_size"  # QSettings: the profile preview's size, small or large
PREVIEW_PX = {"small": 200, "large": 380}  # the picture's side in the panel


def xsection_preview_box(session, name):
    """The "Profile preview" caret: the selected cross-section drawn across on a grid (the same drawing
    Blender shows, ridge_core.xsection_picture), its size (small or large) and a line saying what it shows."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtCore import QSettings
    from qgis.PyQt.QtGui import QImage, QPixmap

    from .ridge_core import panel, xsection_picture

    box = QgsCollapsibleGroupBox(panel.LABELS["xsection_preview"])
    box.setObjectName("ridge_section_xsection_preview")
    box.setToolTip(panel.TIPS["xsection_preview"])
    lay = QVBoxLayout(box)
    lay.setContentsMargins(2, 2, 2, 2)
    pic = session.xsections.xsection_picture(name)
    img = xsection_picture.raster(pic)
    n = img.shape[0]
    fmt = getattr(QImage, "Format_RGBA8888", None) or QImage.Format.Format_RGBA8888
    full = QPixmap.fromImage(QImage(img.tobytes(), n, n, 4 * n, fmt).copy())
    picture = QLabel()
    picture.setObjectName("ridge_xsection_preview")
    picture.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    lay.addWidget(picture)
    size = QComboBox()
    size.setObjectName("ridge_xsection_preview_size")
    size.setToolTip(panel.TIPS["xsection_preview_size"])
    for key, label in xsection_picture.SIZES:
        size.addItem(label, key)
    row = QHBoxLayout()
    row.addWidget(QLabel(panel.LABELS["xsection_preview_size"]))
    row.addWidget(size, 1)
    lay.addLayout(row)

    def show(key):
        key = key if key in PREVIEW_PX else "small"
        session.xsections.xsection_preview_size = key
        px = PREVIEW_PX[key]
        picture.setPixmap(full.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))  # fmt: skip
        picture.setFixedHeight(px)

    kept = str(QSettings().value(PREVIEW_SIZE, session.xsections.xsection_preview_size) or "small")
    size.setCurrentIndex(max(0, size.findData(kept)))
    show(size.currentData())
    size.activated.connect(
        lambda _i: (QSettings().setValue(PREVIEW_SIZE, size.currentData()), show(size.currentData()))
    )
    words = QLabel("\n".join(xsection_picture.caption_lines(pic)))  # (0.38: all of it; one line was cut off)
    words.setObjectName("ridge_xsection_preview_words")
    words.setWordWrap(True)
    lay.addWidget(words)
    return box


_CONFIRMED = [False]  # a question already answered for several items at once (RidgeList._remove)


def ask(parent, question) -> bool:
    """Yes or no (a list's "Remove this …?"); yes without asking when the person has just said yes
    to removing several selected items at once (Fen 261202: "it should delete all three")."""
    if _CONFIRMED[0]:
        return True
    from qgis.PyQt.QtWidgets import QMessageBox

    return QMessageBox.question(parent, "Ridge", question) == QMessageBox.StandardButton.Yes


def _later(call, *_signal):
    """call once the current click is over (an action that redraws the form it was clicked in)."""
    from qgis.PyQt.QtCore import QTimer

    QTimer.singleShot(0, call)


# 0.56.5 (Fen 261213): feet or inches beside each length. The dock gives the session's two functions here
# ({"get": key -> unit, "set": (key, unit) -> None, "units": () -> (big, small)}); without them no pulldown is drawn
LENGTH_UNITS: dict = {}


def _is_length(f) -> bool:
    """A number in the project's length unit, with the dock's feet-or-inches functions there to draw its pulldown."""
    return bool(LENGTH_UNITS) and f.type == "float" and (f.unit == "L")


def options_form(view, set_value, act=None, keep_last=False) -> QWidget:
    """A form for panel.OptionsView: fields (spin boxes, checkboxes; grouped fields in a
    collapsed QGIS group box such as "Advanced (TIN)"), then info lines. The Advanced sections
    come last; with keep_last the caller places them (in .last), below its buttons and lists."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtCore import QTimer

    from .ridge_core import panel

    outer = QWidget()
    ol = QVBoxLayout(outer)
    ol.setContentsMargins(0, 0, 0, 0)
    outer.last = []  # the Advanced sections, drawn last (panel.drawn_last)
    widgets, rows, boxes = {}, {}, {}

    def text_line(lines):
        text, hover = panel.one_line(lines)  # one line, the rest on hover (principle 14; Fen 0.9.0)
        if text:
            w = OneLine(text)
            w.setToolTip(hover)
            ol.addWidget(w)

    text_line(getattr(view, "summary", []))  # above the fields (a TIN's inputs, RDG request 0.8.5)

    def form_for(parent):
        form = QFormLayout(parent)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(4)
        return form

    def current():
        out = {}
        for k, w in widgets.items():
            if isinstance(w, QCheckBox):
                out[k] = w.isChecked()
            elif hasattr(w, "currentData"):
                out[k] = w.currentData()
        return out

    headings: dict = {}  # a field's key -> its heading's label and the form it is in (0.58.0)

    def _deps():
        now = current()
        for key, (label, ed, dep, form) in rows.items():
            if dep:
                on = panel.depends_met(next(f for f, _v in view.fields if f.key == key), now)
                box = boxes.get(key)
                if box is not None and box.isCollapsed():  # (shown when it opens: see below)
                    on = False
                if hasattr(form, "setRowVisible"):  # Qt 6: no gap left by hidden rows
                    form.setRowVisible(ed, on)
                else:
                    label.setVisible(on)
                    ed.setVisible(on)
                if key in headings:
                    head, hform = headings[key]
                    if hasattr(hform, "setRowVisible"):
                        hform.setRowVisible(head, on)
                    else:
                        head.setVisible(on)
        for f, _v in view.fields:  # a field drawn beside another: its own condition (0.42: a station's vertex
            if f.beside and f.depends and f.key in widgets:  # or its number, beside its Kind)
                widgets[f.key].setVisible(panel.depends_met(f, now))

    for group, fields in panel.grouped(view.fields):
        if group:
            box = QgsCollapsibleGroupBox(group)
            box.setObjectName("ridge_group_" + "".join(c for c in group if c.isalnum()))
            box.setCollapsed(True)
            # opened or closed: its dependent rows again (once the box has finished changing)
            box.collapsedStateChanged.connect(lambda _c: QTimer.singleShot(0, _deps))
            form = form_for(box)
            holder = box
        else:
            holder = QWidget()
            form = form_for(holder)
        besides = {}  # host key: [(field, value)] drawn on its line (Fen 261130: feather and its side)
        for f, value in fields:
            if f.beside:
                besides.setdefault(f.beside, []).append((f, value))

        def editor(f, value):
            if f.type == "bool":
                ed = QCheckBox(panel.box_text(f))  # (0.105.23: its name beside it, in a row of checkboxes)
                ed.setChecked(bool(value))
                ed.toggled.connect(lambda on, k=f.key: (set_value(k, bool(on)), _deps()))
            elif f.type == "choice":
                ed = choice_box(f.choices, value)
                ed.activated.connect(lambda _n, k=f.key, cb=ed: (set_value(k, cb.currentData()), _deps()))
            elif f.type == "str":
                from qgis.PyQt.QtWidgets import QLineEdit

                ed = QLineEdit(str(value or ""))
                ed.editingFinished.connect(lambda k=f.key, le=ed: set_value(k, le.text().strip()))
            elif f.type == "date":  # a month and day picker, no year (0.22, Fen 261203)
                ed = date_edit(value, lambda v, k=f.key: set_value(k, v))
            elif f.type == "color":  # a colour button (0.18.7: Slope Analysis's classes)
                from qgis.gui import QgsColorButton
                from qgis.PyQt.QtGui import QColor

                ed = QgsColorButton()
                ed.setAllowOpacity(False)
                if str(value or "").strip():
                    ed.setColor(QColor(str(value)))
                else:  # (none picked yet, e.g. a plant's bloom colour: shown as none, not as grey)
                    ed.setShowNull(True)
                    ed.setToNull()
                ed.colorChanged.connect(
                    lambda colour, k=f.key: set_value(k, colour.name() if colour.isValid() else "")
                )
                # as wide as the other fields (Fen 261203)
                ed.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            else:
                from qgis.gui import QgsDoubleSpinBox

                k_ = 1.0
                if _is_length(f):  # (0.56.5: typed in inches, stored in feet)
                    big, small = LENGTH_UNITS["units"]()
                    k_ = (100.0 if small == "cm" else 12.0) if LENGTH_UNITS["get"](f.key) == small else 1.0
                ed = QgsDoubleSpinBox()
                ed.setShowClearButton(False)
                ed.setDecimals(f.decimals)
                ed.setRange(f.min * k_, f.max * k_)
                if f.min == -360 and f.max == 360:
                    ed.setWrapping(True)
                ed.setSingleStep(f.step if k_ == 1.0 else 0.25)  # (a quarter inch at a time)
                ed.setValue(float(value if value is not None else 0.0) * k_)
                ed.setKeyboardTracking(False)
                ed.valueChanged.connect(lambda v, k=f.key, kk=k_: set_value(k, float(v) / kk))
            ed.setToolTip(f.tip)
            return ed

        def unit_box(f):
            """The pulldown to the right of a length: the project's unit or the small one (kept with the project)."""
            big, small = LENGTH_UNITS["units"]()
            box = QComboBox()
            box.setObjectName(f"ridge_unit_{f.key}")
            box.addItems([big, small])
            box.setCurrentIndex(1 if LENGTH_UNITS["get"](f.key) == small else 0)
            box.setToolTip(f"Type this in {big} or {small} (kept with the project)")
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            box.activated.connect(lambda i, k=f.key: LENGTH_UNITS["set"](k, (big, small)[i]))  # (the dock redraws)
            return box

        for f, value in fields:
            if f.beside:
                continue
            if f.type == "button":  # an action inside its section (Fen 261202: "everything related to each action
                # should be under its carrot interface")
                b = QPushButton(panel.LABELS.get(f.key, f.label))
                b.setObjectName(f"ridge_button_{f.key}")
                b.setToolTip(panel.TIPS.get(f.key, f.tip))
                if act is not None:  # once the click is over: the action redraws this form, button and all
                    b.clicked.connect(partial(_later, partial(act, f.key)))
                else:
                    b.setEnabled(False)
                form.addRow(b)
                continue
            if f.type == "note":  # a line of status text inside its section
                lab = QLabel(str(value or ""))
                lab.setObjectName(f"ridge_note_{f.key}")
                lab.setWordWrap(True)
                form.addRow(lab)
                continue
            ed = editor(f, value)
            if f.key in getattr(view, "disabled", ()):  # worked out from the others: greyed (Fen 261122)
                ed.setEnabled(False)
            # with its unit (0.9.0); a length with its pulldown to the right shows it there instead (0.56.5)
            label = QLabel(f.label if _is_length(f) else panel.field_label(f, getattr(view, "length", "ft")))
            label.setToolTip(f.tip)
            if f.inherited:  # the level above's value: grey, and still editable (0.29, Fen 261205)
                grey = "color: palette(mid);"
                label.setStyleSheet(grey)
                ed.setStyleSheet(grey)
                ed.setProperty("ridge_inherited", True)
            if f.own:  # 0.83.0 (Fen 261217): set for this one, green ("so its easy to see")
                label.setStyleSheet(f"color: {panel.OWN_COLOUR};")
                ed.setProperty("ridge_own", True)
            if f.heading:  # a heading inside the group ("Rails")
                head = QLabel(f"<b>{f.heading}</b>")
                form.addRow(head)
                # (0.58.0, Fen 261213, a screenshot: a wall's "Freestanding", "Behind the wall" and "In front of the
                # wall" headings shown with To neighboring operations: a heading goes with its field)
                headings[f.key] = (head, form)
            shown = ed
            # small buttons beside it; a pencil to the Lib tab needs nothing of the list it is in (0.42: the
            # Cross-section pulldowns had lost theirs)
            if f.buttons and (act is not None or all(a in panel.LIB_OF for a, _t in f.buttons)):
                shown = QWidget()
                hl = QHBoxLayout(shown)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setSpacing(2)
                hl.addWidget(ed, 1)
                for action, text in f.buttons:
                    icon = theme_icon(panel.FIELD_ICONS.get(action, {}).get("qgis", ""))
                    if icon is not None:  # a plus and a pencil, not words (Fen 261123)
                        b = QToolButton()
                        b.setIcon(icon)
                        b.setAutoRaise(True)
                    else:
                        b = QPushButton(panel.LABELS.get(action, text))
                    b.setObjectName(f"ridge_field_{action}")
                    b.setToolTip(panel.TIPS.get(action, text))
                    # (0.59.0: partials, not lambdas with default arguments: under load one such slot was called
                    # without them, "() missing 2 required positional arguments: 'a' and 'e'", and QGIS aborted)
                    if action in panel.LIB_OF:  # (0.40) the pencil: to the Lib tab, this one selected
                        b.clicked.connect(partial(_slot, _to_lib, action, ed))
                    else:
                        b.clicked.connect(partial(_slot, act, action))
                    hl.addWidget(b)
            if _is_length(f) and not besides.get(f.key):
                host = QWidget()
                hl = QHBoxLayout(host)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setSpacing(2)
                hl.addWidget(shown, 1)
                hl.addWidget(unit_box(f))
                shown = host
            if besides.get(f.key):
                host = QWidget()
                hl = QHBoxLayout(host)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setSpacing(4)
                hl.addWidget(shown, 1)
                for g, gv in besides[f.key]:
                    ged = editor(g, gv)
                    unit = panel.field_unit(g, getattr(view, "length", "ft"))
                    if unit and hasattr(ged, "setSuffix"):  # (0.42: a number beside another had no unit)
                        ged.setSuffix(f" {unit}")
                    widgets[g.key] = ged
                    hl.addWidget(ged, 1)
                shown = host
            form.addRow(label, shown)
            widgets[f.key] = ed
            rows[f.key] = (label, shown, f.depends, form)
            if group:
                boxes[f.key] = box
        if fields:
            if group and panel.drawn_last(group):  # placed by the caller, below buttons and lists
                outer.last.append(holder)
            else:
                ol.addWidget(holder)
    _deps()
    text_line(view.lines)
    outer.widgets = widgets  # (0.105.23: each field's own widget by its key, for whoever asks which are drawn)
    if not keep_last:  # nobody else places them: at the end here
        for w in outer.last:
            ol.addWidget(w)
    return outer


def choice_box(choices, value=None):
    """A dropdown for a "choice" field: ((value, label), ...). Typing filters the list (any
    part of a label), so a long list stays quick to use; nothing new can be typed in."""
    from qgis.PyQt.QtWidgets import QComboBox, QCompleter

    box = QComboBox()
    for key, label in choices:
        box.addItem(label, key)
    box.setEditable(True)
    box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    box.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    box.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    box.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    index = box.findData(value)
    box.setCurrentIndex(index if index >= 0 else 0)
    return box


def narrow(widget):
    """Let every dropdown and label under widget shrink with the panel (no sideways overflow)."""
    from qgis.PyQt.QtWidgets import QComboBox

    for c in widget.findChildren(QComboBox):
        c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        c.setMinimumContentsLength(6)
        c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    for lab in widget.findChildren(QLabel):
        if lab.wordWrap():
            lab.setMinimumWidth(10)
            lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)


_GUARD = []  # the one watcher of closed caret boxes (0.31)


def _guard():
    """The watcher (made once): anything shown inside a closed caret box is hidden again at once, the way QGIS
    hides a closing box's contents (0.31, Fen 261205, with screenshots, the third time: text drawn over a
    caret's title, and the extra space under Planting, the same fault). Until 0.31 the panel tidied up after
    each redraw, so a widget shown between redraws (a picked plant's options) still got through."""
    if _GUARD:
        return _GUARD[0]
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtCore import QEvent, QObject, QTimer

    class Watcher(QObject):
        def eventFilter(self, obj, ev):  # noqa: N802 (Qt's name)
            try:
                t = ev.type()
                if t == QEvent.Type.ChildAdded and isinstance(obj, QgsCollapsibleGroupBox):
                    child = ev.child()
                    if isinstance(child, QWidget) and not child.property("ridge_watched"):
                        child.setProperty("ridge_watched", True)
                        child.installEventFilter(self)
                elif t == QEvent.Type.Show and isinstance(obj, QWidget) and not isinstance(obj, QToolButton):
                    box = obj.parentWidget()
                    if isinstance(box, QgsCollapsibleGroupBox) and box.isCollapsed():
                        QTimer.singleShot(0, lambda o=obj, b=box: _hide_in_closed(o, b))
            except RuntimeError:  # (a widget already gone: nothing to hide)
                pass
            return False

    _GUARD.append(Watcher())
    return _GUARD[0]


def _hide_in_closed(widget, box) -> None:
    try:
        if box.isCollapsed() and widget.isVisible():
            widget.setProperty("CollGrpBxHide", True)  # (as QGIS marks what it hid: opening shows it again)
            widget.hide()
    except RuntimeError:  # (gone meanwhile)
        pass


def watch_boxes(root) -> int:
    """Every caret box under root (and root itself) watched: see _guard. Returns how many were new."""
    from qgis.gui import QgsCollapsibleGroupBox

    g = _guard()
    boxes = list(root.findChildren(QgsCollapsibleGroupBox))
    if isinstance(root, QgsCollapsibleGroupBox):
        boxes.append(root)
    n = 0
    for box in boxes:
        if box.property("ridge_watched_box"):
            continue
        box.setProperty("ridge_watched_box", True)
        box.installEventFilter(g)
        for w in box.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not w.property("ridge_watched"):
                w.setProperty("ridge_watched", True)
                w.installEventFilter(g)
        n += 1
    return n


def add_to_box(layout, widget):
    """Add a widget to a layout, laid out properly even when its caret section is closed (Fen 261203:
    "sometimes the carrot panels render text behind them": a widget added to a closed QGIS group box
    was drawn over its title). The box is opened, the widget added, and the box closed again."""
    from qgis.gui import QgsCollapsibleGroupBox

    box = layout.parentWidget()
    closed = isinstance(box, QgsCollapsibleGroupBox) and box.isCollapsed()
    if isinstance(box, QgsCollapsibleGroupBox):
        watch_boxes(box)
    if closed:
        box.blockSignals(True)
        box.setCollapsed(False)
    layout.addWidget(widget)
    if closed:
        box.setCollapsed(True)
        box.blockSignals(False)
        # 0.105.40 (failing since 0.105.19's first run on QGIS 4): the box, closing, hides what it shows; a widget
        # just added is not shown yet, so it was left alone, and Qt showed it a moment later, over the title. It is
        # hidden here by name, with the mark QGIS puts on what it hides, so opening the section shows it. Only in
        # a box that is on screen: QGIS neither hides nor shows a box's contents while it is not, so one hidden
        # then would stay hidden when its section is opened
        if box.isVisible():
            widget.setProperty("CollGrpBxHide", True)
            widget.hide()


def tidy_closed_boxes(root) -> int:
    """Hide whatever is showing inside a closed caret section under root (Fen 261203 and again
    261204: text from inside a closed section drawn over its title). QGIS's group box hides its
    contents once, when it closes; anything added or shown inside it afterwards is drawn on top
    of the title. add_to_box guards one way in; this guards them all, after every redraw of the
    panel. Hidden the way QGIS hides them, so opening the section shows them again. Returns how
    many widgets it hid."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtCore import Qt as _Qt
    from qgis.PyQt.QtWidgets import QToolButton

    watch_boxes(root)  # (0.31: and from now on, at the moment anything is shown)
    n = 0
    for box in root.findChildren(QgsCollapsibleGroupBox):
        if not box.isCollapsed():
            continue
        for w in box.findChildren(QWidget, options=_Qt.FindChildOption.FindDirectChildrenOnly):
            if isinstance(w, QToolButton) or w.isHidden():  # (its own caret button stays)
                continue
            w.setProperty("CollGrpBxHide", True)
            w.hide()
            n += 1
    return n


def date_edit(value, changed):
    """A date picker showing the month and day only (its calendar pops up), "—" for none: the first
    day it allows stands for none. changed("MMDD" or "")."""
    from qgis.PyQt.QtCore import QDate
    from qgis.PyQt.QtWidgets import QDateEdit

    from .ridge_core import panel

    ed = QDateEdit()
    none = QDate(2000, 12, 31)  # (2001 has no Feb 29: the pickable days are a common year's)
    ed.setDateRange(none, QDate(2001, 12, 31))
    ed.setSpecialValueText("—")
    ed.setDisplayFormat("MMM d")
    ed.setCalendarPopup(True)
    month, day = panel.date_parts(value)
    ed.setDate(QDate(2001, month, day) if month else none)

    def picked(d):
        changed("" if d == none else panel.date_value(d.month(), d.day()))

    ed.dateChanged.connect(picked)
    return ed


# 0.59.0: which layers hold a list's items (the toolbar's Edit button)
EDIT_ROLES = {
    "operations": ("areas", "linears"),
    "sections": ("section_lines",),
    "spots": ("spot_elevations",),
    # (0.105.53: a hardscape's is its Area's or Alignment's when it follows one, `edit_target`)
    "hardscape": ("areas", "linears", "hardscape"),
    "clearing": ("clearings",),
    "buildings": ("buildings",),
    "planting_areas": ("planting_areas",),
    "cloud_hidden": ("cloud_hidden",),
}  # fmt: skip (0.105.56: a point cloud's hidden area's outline)
LAST_EDITABLE = [None]  # the list with an Edit button a row was last picked in (Tab on the map edits its item)


def _say_edit(text):
    from .ridge_core import log as ridge_log

    ridge_log.note(f"Edit: {text}")
    try:
        from qgis.utils import iface

        if iface is not None:
            iface.messageBar().pushInfo("Ridge", text)
    except Exception as e:  # noqa: BLE001 (no message bar: in the log above)
        ridge_log.caught(e, "saying why there is nothing to edit")
    return None


def edit_feature(session, roles, guid):
    """The feature with this id, in the first of these layers that has it: selected, its layer active and editing,
    the map zoomed to it (0.59.0). Returns the layer, or None (said)."""
    from qgis.core import QgsFeatureRequest

    for role in roles:
        lyr = session.layer(role)
        if lyr is None or lyr.fields().indexOf("ridge_guid") < 0:
            continue
        req = QgsFeatureRequest().setFilterExpression(f"\"ridge_guid\" = '{guid}'")
        fids = [f.id() for f in lyr.getFeatures(req)]
        if not fids:
            continue
        lyr.selectByIds(fids)
        if lyr.readOnly():
            return _say_edit(f"“{lyr.name()}” can't be edited here")
        lyr.startEditing()
        from . import layers as _layers

        _layers.show_for_editing(lyr)  # (0.105.57: one that is out of sight unless edited: seen while it is)
        try:
            from qgis.utils import iface

            if iface is not None:
                iface.setActiveLayer(lyr)
                iface.mapCanvas().zoomToSelected(lyr)
                # (0.105.53, Fen 261224: "Nothing should ever open the vertex editor by default": the tool is the
                # person's to choose)
        except Exception as e:  # noqa: BLE001 (never in the way: said)
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "zooming to the feature to edit")
        return lyr
    return _say_edit("It has nothing on the map to edit")


class AttentionTabBar:
    """Made by attention_tab_bar(): a QTabBar whose one tab's name can be bold (0.91.0, Fen 261217: "If the 'needs
    attention' warning is up at the top, can the text of the tab that the attention is needed under be bold?")."""


def attention_tab_bar():
    """A QTabBar with set_bold(tab key): that tab's name drawn bold (Qt draws every tab in one font)."""
    from qgis.PyQt.QtWidgets import QStyle, QStyleOptionTab, QStylePainter, QTabBar

    class _Bar(QTabBar):
        bold = ""

        def set_bold(self, key: str) -> None:
            if key != self.bold:
                self.bold = key or ""
                self.updateGeometry()
                self.update()

        def tabSizeHint(self, i):  # noqa: N802 (Qt's name): room for the bold name
            size = super().tabSizeHint(i)
            if self.bold and self.tabData(i) == self.bold:
                f = self.font()
                f.setBold(True)
                from qgis.PyQt.QtGui import QFontMetrics

                extra = QFontMetrics(f).horizontalAdvance(self.tabText(i)) - self.fontMetrics().horizontalAdvance(
                    self.tabText(i))  # fmt: skip
                size.setWidth(size.width() + max(extra, 0))
            return size

        def paintEvent(self, e):  # noqa: N802 (Qt's name)
            p = QStylePainter(self)
            for i in range(self.count()):
                opt = QStyleOptionTab()
                self.initStyleOption(opt, i)
                p.drawControl(QStyle.ControlElement.CE_TabBarTabShape, opt)
                f = self.font()
                f.setBold(bool(self.bold) and self.tabData(i) == self.bold)
                p.setFont(f)
                p.drawControl(QStyle.ControlElement.CE_TabBarTabLabel, opt)

    return _Bar()
