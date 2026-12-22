"""0.90.0 in QGIS."""

from qgis.gui import QgsMapCanvas
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


class _Iface:
    def __init__(self, canvas):
        self.canvas = canvas

    def mapCanvas(self):
        return self.canvas

    def cadDockWidget(self):
        return None


def test_the_click_tool_leaves_the_map_with_the_panel(session):  # noqa: F811
    """Fen 261217 (0.89.1, after Update from zip and its reconnect): Esc on the map gave "wrapped C/C++ object of
    type QToolButton has been deleted": the old panel's click tool was still the map's tool, and it reached for
    the button of a panel that was gone."""
    from qgis.PyQt.QtCore import QEvent, Qt
    from qgis.PyQt.QtGui import QKeyEvent

    s = session
    d = _panel(s)
    canvas = QgsMapCanvas()
    d.iface = _Iface(canvas)
    d.set_hud(True)
    tool = d.hud_tool
    assert canvas.mapTool() is tool
    d.close_down()  # (the plugin unloaded: Update from zip)
    assert canvas.mapTool() is not tool  # (taken off the map with the panel)
    # a tool some other path left behind, whose panel's button is gone, steps aside instead of failing
    d2 = _panel(s)
    d2.iface = _Iface(canvas)
    d2.set_hud(True)
    tool2 = d2.hud_tool
    d2.hud_btn.deleteLater()
    from qgis.PyQt.QtWidgets import QApplication

    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value if hasattr(QEvent.Type.DeferredDelete,
                                                                                   "value") else 52)  # fmt: skip
    tool2.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert canvas.mapTool() is not tool2


def _scratch(s, kind="Polygon", empty=False):
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

    lyr = QgsVectorLayer(f"{kind}?crs=EPSG:{s.project.epsg}&field=name:string", "Scratch", "memory")
    if not empty:
        oe, on, _ = s.project.origin
        f = QgsFeature(lyr.fields())
        wkt = {"Polygon": f"POLYGON(({oe} {on}, {oe + 20} {on}, {oe + 20} {on + 10}, {oe} {on}))",
               "LineString": f"LINESTRING({oe} {on}, {oe + 20} {on + 10})", "Point": f"POINT({oe} {on})"}[kind]  # fmt: skip
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        f.setAttributes(["a"])
        lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def test_a_scratch_layer_added_to_ridge_comes_through(session, monkeypatch):  # noqa: F811
    """Fen 261217: "When I add a Scratch layer in QGIS and then add it to ridge, it never comes through, it
    disappears"."""
    from qgis.PyQt.QtWidgets import QInputDialog
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: (a[3][0], True)))
    for kind in ("Polygon", "LineString", "Point"):
        lyr = _scratch(s, kind)
        d._offer_import(lyr)
        names = [it.name for it in panel.context_items(s.project)]
        assert "Scratch" in names, (kind, names)
        assert s.layer("context:Scratch") is not None and s.layer("context:Scratch").featureCount() >= 1


def test_an_empty_scratch_layer_comes_through_once_drawn_in(session, monkeypatch):  # noqa: F811
    """The scratch layer as QGIS makes it (New Temporary Scratch Layer): empty, in editing, added to Ridge, then
    drawn in, and its edits saved."""
    from qgis.core import QgsFeature, QgsGeometry
    from qgis.PyQt.QtWidgets import QApplication, QInputDialog
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: (a[3][0], True)))
    lyr = _scratch(s, "Polygon", empty=True)
    lyr.startEditing()
    d._offer_import(lyr)
    assert "Scratch" not in [it.name for it in panel.context_items(s.project)]  # (empty: asked once drawn in)
    oe, on, _ = s.project.origin
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({oe} {on}, {oe + 20} {on}, {oe + 20} {on + 10}, {oe} {on}))"))
    f.setAttributes(["a"])
    assert lyr.addFeature(f)
    assert lyr.commitChanges()
    for _ in range(5):
        QApplication.processEvents()
    names = [it.name for it in panel.context_items(s.project)]
    assert "Scratch" in names, names


def test_a_layer_nothing_can_be_read_from_is_kept_and_said(session, monkeypatch):  # noqa: F811
    """Never gone silently: a layer whose features have no shape is left where it was, and why is said."""
    from qgis.core import QgsFeature, QgsProject
    from qgis.PyQt.QtWidgets import QInputDialog, QMessageBox
    from ridge_qgis.ridge_core import log, panel

    s = session
    d = _panel(s)
    said = []
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: (a[3][0], True)))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: said.append(a[2])))
    lyr = _scratch(s, "Polygon", empty=True)
    f = QgsFeature(lyr.fields())
    f.setAttributes(["no shape"])
    lyr.dataProvider().addFeatures([f])
    d._offer_import(lyr)
    assert "Scratch" not in [it.name for it in panel.context_items(s.project)]
    assert QgsProject.instance().mapLayer(lyr.id()) is not None  # (still there)
    assert said and "Nothing could be read" in said[0] and "memory" in said[0]
    assert any("Added as context" in line and "0 read" in line for line in log.recent())


def test_a_new_context_layer_made_from_the_list(session):  # noqa: F811
    """Fen 261217: "under context qgis add, there could be an option to just make a new context layer directly in
    ridge"."""
    from qgis.core import QgsFeature, QgsGeometry
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    prov = d.lists["context"].provider
    prov._choose = lambda menu, sel, new: new  # (the + menu's second item)
    made = []
    real = prov.new_layer
    prov.new_layer = lambda: made.append(real(name="Swale sketch", kind="LineString")) or made[-1]
    prov.add(None)
    lyr = made[0]
    assert lyr.isEditable() and lyr.featureCount() == 0
    assert "Swale sketch" not in [it.name for it in panel.context_items(s.project)]
    oe, on, _ = s.project.origin
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromWkt(f"LINESTRING({oe} {on}, {oe + 30} {on + 5})"))
    assert lyr.addFeature(f) and lyr.commitChanges()
    for _ in range(5):
        QApplication.processEvents()
    assert "Swale sketch" in [it.name for it in panel.context_items(s.project)]  # (no question asked)
    assert s.layer("context:Swale sketch") is not None
