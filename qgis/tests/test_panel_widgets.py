"""Panel widgets (no project needed)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_text_added_to_a_closed_section_is_not_drawn_over_its_title(qgis_app):
    """Fen 261203: "sometimes the carrot panels render text behind them" (the Plant library's hint
    drawn over its caret heading)."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QLabel, QVBoxLayout, QWidget

    from ridge_qgis.panel_qt import add_to_box

    outer = QWidget()
    QVBoxLayout(outer).addWidget(box := QgsCollapsibleGroupBox("Plant library"))
    lay = QVBoxLayout(box)
    box.setCollapsed(True)
    outer.show()
    qgis_app.processEvents()
    hint = QLabel("Pick one from the list above")
    add_to_box(lay, hint)
    qgis_app.processEvents()
    assert not hint.isVisible()  # (it was drawn inside the closed box's title)
    box.setCollapsed(False)
    qgis_app.processEvents()
    assert hint.isVisible() and hint.geometry().top() > 20


def test_nothing_shows_inside_a_closed_section_however_it_got_there(qgis_app):
    """Fen 261204, with a screenshot: the Plant library's hint over its caret heading again. The
    0.22 fix guarded one way in (add_to_box); a label added plainly, or shown again later, still
    got through. After every redraw the panel now hides whatever shows in a closed section."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QLabel, QVBoxLayout, QWidget

    from ridge_qgis.panel_qt import tidy_closed_boxes

    outer = QWidget()
    QVBoxLayout(outer).addWidget(box := QgsCollapsibleGroupBox("Plant library"))
    lay = QVBoxLayout(box)
    first = QLabel("there from the start")
    lay.addWidget(first)
    box.setCollapsed(True)
    outer.show()
    qgis_app.processEvents()
    late = QLabel("Pick a plant in the list above")
    lay.addWidget(late)  # added plainly while closed
    late.show()
    first.show()  # and one shown again by a redraw
    qgis_app.processEvents()
    assert late.isVisible() and first.isVisible()  # the fault: both drawn over the title
    assert tidy_closed_boxes(outer) == 2
    assert not late.isVisible() and not first.isVisible() and box.isCollapsed()
    box.setCollapsed(False)
    qgis_app.processEvents()
    assert late.isVisible() and first.isVisible()  # opening the section shows them
    assert tidy_closed_boxes(outer) == 0  # an open section is left alone


def test_a_widget_shown_inside_a_closed_section_between_redraws_is_hidden_at_once(qgis_app):
    """Fen 261205, the third time, with screenshots: "we're still getting this visual error where text shows
    overlapping on carrot menus. Have you ever figured out whats doing that?" (and "the planting carrot menu
    has extra space below it"). QGIS's caret box hides its contents once, when it closes; Ridge tidied up after
    each redraw, so a widget shown between redraws (a picked plant's options, a hint) was drawn over the title
    and stretched the box. Now a closed box's contents are watched: shown, they are hidden again at once."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QLabel, QVBoxLayout, QWidget

    from ridge_qgis.panel_qt import watch_boxes

    outer = QWidget()
    QVBoxLayout(outer).addWidget(box := QgsCollapsibleGroupBox("Plant Visualization"))
    lay = QVBoxLayout(box)
    sub = QgsCollapsibleGroupBox("Inner")  # (one nested, made after the watch began)
    lay.addWidget(QLabel("there from the start"))
    box.setCollapsed(True)
    outer.show()
    qgis_app.processEvents()
    closed_height = box.height()
    watch_boxes(outer)
    late = QLabel("Pick a visualization above")
    lay.addWidget(late)  # added and shown while closed, with no redraw of the panel afterwards
    late.show()
    lay.addWidget(sub)
    sub.show()
    qgis_app.processEvents()
    assert not late.isVisible() and not sub.isVisible()
    assert box.height() == closed_height  # (no extra space under it)
    box.setCollapsed(False)
    qgis_app.processEvents()
    assert late.isVisible() and sub.isVisible()  # opening the section shows them


def test_direction_field_accepts_negative_degrees_and_wraps_like_qgis_rotation(qgis_app):
    """Area › Falls toward uses QgsDoubleSpinBox, accepts -360 to 360, wraps, and evaluates math."""
    from qgis.gui import QgsDoubleSpinBox

    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel

    f = next(field for field in panel.FIELDS["Area"] if field.key == "Direction")
    view = panel.OptionsView(fields=[(f, -45.0)])
    got = []
    form = panel_qt.options_form(view, lambda k, v: got.append((k, v)))
    spin = form.findChild(QgsDoubleSpinBox)
    assert spin is not None and spin.expressionsEnabled()
    assert spin.minimum() == -360.0 and spin.maximum() == 360.0 and spin.wrapping()
    assert spin.value() == -45.0
    spin.lineEdit().setText("180-45")
    spin.interpretText()
    assert got[-1] == ("Direction", 135.0)
    spin.setValue(-90.0)
    assert got[-1] == ("Direction", -90.0)
