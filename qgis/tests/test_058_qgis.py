"""0.58.0 in QGIS (Fen 261213, his notes on 0.56.5): the panel."""

from qgis.PyQt.QtWidgets import QApplication, QWidget
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_no_ghost_box_when_switching_tabs(session):  # noqa: F811
    """Fen 261213, a screenshot (General and Labels open, each an empty box): "sometimes when a carrot menu is open
    or closed, and I switch back and forth to it, it'll show a little ghost menu box underneath it. It should either
    just be open or closed." Opening a section closes only the others of its own tab; a tab shown again has each of
    its sections either open with its contents or closed."""
    d = _panel(session)
    d.show()
    QApplication.processEvents()
    d.show_tab("general")
    d.sections["labels"].setCollapsed(False)
    QApplication.processEvents()
    d.show_tab("geo")
    d.sections["terrain"].setCollapsed(False)  # (another tab's: General's Labels left as it was)
    QApplication.processEvents()
    assert not d.sections["labels"].isCollapsed()
    d.show_tab("general")
    QApplication.processEvents()
    from ridge_qgis.ridge_core import panel

    for k in panel.TAB_SECTIONS["general"]:
        box = d.sections.get(k)
        if box is None or not hasattr(box, "isCollapsed"):
            continue
        kids = [w for w in box.findChildren(QWidget) if w.parent() is box]
        if box.isCollapsed():
            assert box.height() < 60, (k, box.height())
        else:
            assert any(w.isVisible() for w in kids) or not kids, k
    d.hide()


def test_entourage_show_labels_is_off_until_asked_for(session):  # noqa: F811
    """Fen 261213: "Above the list under Entourage, there should be a check box toggle defaulting off called 'Show
    labels' which would toggle the Entourage labels"."""
    from ridge_qgis.ridge_core import panel

    d = _panel(session)
    box = d.objects_labels_box
    assert box.text() == panel.LABELS["objects_labels"] == "Show labels" and not box.isChecked()
    lay = d.lists["objects"].parent().layout() if d.lists["objects"].parent() else None
    if lay is not None:  # (just above the list)
        assert lay.indexOf(box) == lay.indexOf(d.lists["objects"]) - 1
    box.setChecked(True)
    assert session.objects_labels is True
    box.setChecked(False)
    assert session.objects_labels is False
