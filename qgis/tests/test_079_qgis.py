"""0.79.0 in QGIS (Fen 261216): the HUD on by default; Terrain Precision's zones, each with its title."""

from qgis.gui import QgsMapCanvas
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_hud_is_not_on_when_a_project_opens(session):  # noqa: F811
    """Fen 261216: "Can we also have the HUD on by default?"; then, 0.105.45 (Fen 261223: "when QGIS starts, it
    starts with the '?' instead of the cursor, and hitting escape doesnt get rid of it"): not on by itself any
    more; on by its button, and off again by it."""
    s = session
    d = _panel(s)
    canvas = QgsMapCanvas()

    class Iface:
        def mapCanvas(self):
            return canvas

        def cadDockWidget(self):
            return None

    d.iface = Iface()
    d._hud_defaulted = None  # (as when the project was opened with a map)
    d.refresh_ui()
    assert not d.hud_btn.isChecked() and (d.hud_tool is None or canvas.mapTool() is not d.hud_tool)
    d.set_hud(True, quiet=True)
    assert d.hud_btn.isChecked() and canvas.mapTool() is d.hud_tool
    d.set_hud(False)
    d.refresh_ui()
    assert not d.hud_btn.isChecked()
    d.iface = None


def test_each_zone_has_its_title_and_only_the_project_area_has_draft(session):  # noqa: F811
    """Fen 261216: "it doesnt give a title for each section ... if Draft mode only applies to the project area,
    maybe it just needs that one settings"."""
    from qgis.PyQt.QtWidgets import QLabel

    from ridge_qgis.ridge_core import terrain_display as td

    d = _panel(s := session)
    texts = [w.text() for w in d.findChildren(QLabel)]
    for zone in td.ZONES:
        assert any(td.ZONE_LABELS[zone] in t for t in texts), zone
    assert ("draft", "project", "mesh") in d.prec_widgets and ("exact", "project", "mesh") in d.prec_widgets
    assert ("draft", "property", "mesh") not in d.prec_widgets and ("exact", "property", "mesh") in d.prec_widgets
    assert s.project is not None
