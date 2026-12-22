"""0.89.1 in QGIS: every input of the panel says what it does when hovered."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _untipped(root):
    from qgis.PyQt.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit,
                                     QTabBar, QTreeWidget)  # fmt: skip

    out = []
    for w in root.findChildren(
        (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QAbstractSlider, QTreeWidget)
    ):
        if type(w).__name__ == "QScrollBar" or isinstance(w, QTreeWidget) or w.objectName() == "collapseButton":
            continue  # (no input: a scroll bar, a list (its rows have their own), a caret's own arrow)
        p, inner = w.parent(), False
        # (Qt shows the hover text of the nearest parent that has one: a slider inside its own widget)
        tipped = bool(w.toolTip().strip()) or bool(p is not None and p.toolTip().strip())
        while p is not None and p is not root.parent():
            # (a part of another input: a spin box's or a combo's own line edit, a line edit's clear button, a file
            # or projection widget's own parts, a tab bar's arrows)
            if isinstance(p, (QAbstractSpinBox, QComboBox, QLineEdit, QTreeWidget, QTabBar)) or type(p).__name__ in (
                "QgsFileWidget", "QgsColorButton", "QgsProjectionSelectionWidget", "QTabBar"):  # fmt: skip
                inner = True
            p = p.parent()
        if inner or tipped or w.objectName().startswith("qt_"):
            continue
        text = w.text() if hasattr(w, "text") and not isinstance(w, (QAbstractSpinBox, QLineEdit)) else ""
        out.append(f"{type(w).__name__} {w.objectName()!r} {text!r} in {type(w.parent()).__name__} "
                   f"{w.parent().objectName()!r}")  # fmt: skip
    return out


def test_every_input_of_the_panel_has_a_hover_text(session):  # noqa: F811
    """Fen 261217: "check all existing hover info tool tips to every single input, and add tool tips for anything
    that doesnt have"."""
    d = _panel(session)
    missing = _untipped(d)
    assert not missing, f"{len(missing)} without a hover text:\n" + "\n".join(sorted(missing))
