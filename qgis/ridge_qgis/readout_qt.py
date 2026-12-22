"""The HUD's readout on the map (0.28, Fen 261205): volumes and carbon of the selected object and of
the whole project, written in the bottom left of the map, kept up to date as you work. What it says
is Ridge Core's (`session.readout.readout_lines`); this is only the label that shows it."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject
from qgis.PyQt.QtWidgets import QLabel

HEAD = "#ffd973"


def style(size=12.0, background=(0.08, 0.08, 0.08), opacity=0.72) -> str:
    """The label's look, from the HUD's settings (0.29, Fen 261205: text size, background, how solid)."""
    r, g, b = (int(round(255 * float(c))) for c in background)
    return (f"QLabel {{ background: rgba({r}, {g}, {b}, {int(round(255 * float(opacity)))}); color: #f2f2f2; "
            f"padding: 6px 9px; border-radius: 4px; font-size: {float(size):.0f}pt; }}")  # fmt: skip


def html(rows) -> str:
    """The HUD's table (0.29, Fen 261205): its heading row colored, names on the left, figures on the
    right, Total in bold. A row of one cell is a line of text."""
    from html import escape

    if not rows:
        return ""
    if all(len(r) == 1 for r in rows):
        return "<br>".join(escape(str(r[0])) for r in rows)
    out = ['<table cellspacing="0" cellpadding="2">']
    for i, row in enumerate(rows):
        tag = "b" if i == 0 or str(row[0]) == "Total" else "span"
        colour = f' style="color:{HEAD}"' if i == 0 else ""
        cells = "".join(
            f'<td align="left" style="padding-left:{0 if k == 0 else 14}px">'
            f"<{tag}{colour}>{escape(str(c))}</{tag}></td>"
            for k, c in enumerate(row)
        )
        out.append(f"<tr>{cells}</tr>")
    return "".join(out) + "</table>"


class Readout(QObject):
    """A label in the bottom left corner of a map canvas; it stays there as the map is resized."""

    MARGIN = 14

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas, self.lines = canvas, []
        self.label = QLabel(canvas)
        self.label.setObjectName("ridge_readout")
        self.look = style()
        self.label.setStyleSheet(self.look)
        self.label.hide()
        canvas.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.canvas and event.type() == QEvent.Type.Resize:
            self.place()
        return False

    def place(self):
        self.label.adjustSize()
        self.label.move(self.MARGIN, max(0, self.canvas.height() - self.label.height() - self.MARGIN))

    def show(self, lines, look=None):
        """Write this table (none: the label goes). look: its style, when the settings changed."""
        lines = [list(r) if isinstance(r, (list, tuple)) else [r] for r in lines]
        look = look or self.look
        if lines == self.lines and self.label.isVisible() == bool(lines) and look == self.look:
            return
        if look != self.look:
            self.look = look
            self.label.setStyleSheet(look)
        self.lines = lines
        self.label.setText(html(lines))
        self.label.setVisible(bool(lines))
        if lines:
            self.place()
            self.label.raise_()

    def remove(self):
        try:
            self.canvas.removeEventFilter(self)
            self.label.hide()
            self.label.deleteLater()
        except RuntimeError:  # (the canvas went first)
            pass
