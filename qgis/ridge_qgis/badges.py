"""Each section's info icon in QGIS (0.18, Fen 261125), and widgets on a section's title line.

"Beside each caret menu a small i icon for info. A mouse over will give you lots of hover info
about the status of things in that panel. And if there is a warning, like something needs
refreshed, the i icon turns to a warning symbol with a few words after it." What it says is
ridge_core.panel.section_notice (the same in Blender); this draws it: an ⓘ (or ⚠ and a few words)
just after the section's title, the details on hover, and on a click a small box with the details
(selectable, so they can be copied) and any choices (Recover, Copy the install command …).

General's icons are on a bar of their own above it (top_bar; Fen 261130: on its title line they
were cut off)."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject, QSize, Qt
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

CARET_PX = 24  # the collapse arrow and its gap, before the title text
GAP_PX = 6
WARN_COLOUR = "#b36b00"


class SectionBadge(QToolButton):
    """The ⓘ / ⚠ after a section's title."""

    def __init__(self, parent, on_action=None):
        super().__init__(parent)
        self.setAutoRaise(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        f = self.font()
        f.setPointSizeF(max(f.pointSizeF() - 1.0, 7.0))
        f.setBold(False)
        self.setFont(f)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on_action = on_action
        self.notice = None
        self.clicked.connect(self._popup)
        self.setText("ⓘ")

    def set_notice(self, n):
        self.notice = n
        if n.kind == "warning":
            self.setText(f"⚠ {n.short}" if n.short else "⚠")
            self.setStyleSheet(f"QToolButton {{ color: {WARN_COLOUR}; border: none; padding: 0 2px; }}")
        elif n.kind == "note" and n.short:
            self.setText(f"ⓘ {n.short}")
            self.setStyleSheet("QToolButton { color: gray; border: none; padding: 0 2px; }")
        else:
            self.setText("ⓘ")
            self.setStyleSheet("QToolButton { color: gray; border: none; padding: 0 2px; }")
        self.setToolTip("\n".join(str(x) for x in n.details))
        self._full = self.text()
        self.adjustSize()

    def fit_text(self, width: int):
        """Shorten its words with "…" to fit in width (a narrow panel); the sign always shows."""
        full = getattr(self, "_full", None) or self.text()
        pad = 8
        if self.fontMetrics().horizontalAdvance(full) + pad <= width:
            self.setText(full)
        else:
            sign, _sp, words = full.partition(" ")
            room = width - pad - self.fontMetrics().horizontalAdvance(sign + " ")
            short = self.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, max(room, 0)) if words else ""
            self.setText(f"{sign} {short}" if short and short != "…" else sign)
        self.adjustSize()

    def _popup(self):
        if self.notice is None:
            return
        box = QFrame(self, Qt.WindowType.Popup)
        box.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 6, 8, 6)
        text = QLabel("\n".join(str(x) for x in self.notice.details))
        text.setWordWrap(True)
        text.setMaximumWidth(420)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(text)
        if self.notice.actions:
            row = QHBoxLayout()
            for action, label in self.notice.actions:
                b = QPushButton(label)
                b.clicked.connect(lambda _c=False, a=action: (box.close(), self.act(a)))
                row.addWidget(b)
            lay.addLayout(row)
        box.adjustSize()
        box.move(self.mapToGlobal(self.rect().bottomLeft()))
        box.show()
        self._box = box  # (kept while it shows)

    def act(self, action):
        if action.startswith("copy:"):
            QApplication.clipboard().setText(action[len("copy:") :])
            return
        if action.startswith("url:"):  # (0.103.0: a download page, in the browser)
            from qgis.PyQt.QtCore import QUrl
            from qgis.PyQt.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(action[len("url:") :]))
            return
        if self.on_action is not None:
            self.on_action(action)


class TitleLine(QObject):
    """Widgets on a collapsible box's title line: left ones just after the title, right ones at the
    right edge; kept there as the box resizes, and shown when the box is collapsed (QGIS hides a
    collapsed box's children)."""

    def __init__(self, box, left=(), right=None):
        super().__init__(box)
        self.box, self.left, self.right = box, list(left), right
        for w in [*self.left, *([right] if right is not None else [])]:
            w.setParent(box)
            w.show()
        box.installEventFilter(self)
        box.collapsedStateChanged.connect(lambda _c: self.place())
        self.place()

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.place()
        return False

    def place(self):
        box = self.box
        f = box.font()
        f.setBold(True)
        from qgis.PyQt.QtGui import QFontMetrics

        x = CARET_PX + QFontMetrics(f).horizontalAdvance(box.title().replace("&&", "&")) + GAP_PX
        if box.isCheckable():  # (0.35, Fen 261207: "adding the check boxes threw off the information icons")
            from qgis.PyQt.QtWidgets import QStyle

            st = box.style()
            x += (st.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, box)
                  + st.pixelMetric(QStyle.PixelMetric.PM_CheckBoxLabelSpacing, None, box) + GAP_PX)  # fmt: skip
        h = max(QFontMetrics(f).height() + 6, 20)
        # the right-hand icons keep room for at least two (Refresh and the … menu)
        keep = getattr(self.right, "min_width", lambda: 0)() if self.right is not None else 0
        for w in self.left:
            if hasattr(w, "fit_text"):
                w.fit_text(box.width() - 4 - x - keep - GAP_PX)
            w.adjustSize()
            w.move(x, max((h - w.height()) // 2, 0))
            w.setVisible(True)
            w.raise_()
            x += w.width() + GAP_PX
        if self.right is not None:
            r = self.right
            if hasattr(r, "fit"):  # as many icons as fit; the rest in its … menu
                r.fit(box.width() - 4 - x)
            r.adjustSize()
            r.move(max(box.width() - r.width() - 4, x), max((h - r.height()) // 2, 0))
            r.setVisible(True)
            r.raise_()


ICON_PX = 18  # the top bar's icons


def top_bar(left, status, right) -> QWidget:
    """The bar above General (Fen 261130): left's icons, then the status words, then right's at
    the right; as tall as its buttons, so nothing is cut off."""
    w = QWidget()
    w.setObjectName("ridge_top_bar")
    h = QHBoxLayout(w)
    h.setContentsMargins(2, 0, 2, 0)
    h.setSpacing(1)
    for b in (*left, *right):
        b.setIconSize(QSize(ICON_PX, ICON_PX))
    for b in left:
        h.addWidget(b)
    h.addSpacing(6)
    h.addWidget(status)
    h.addStretch(1)
    for b in right:
        h.addWidget(b)
    w.buttons = [*left, *right]
    return w
