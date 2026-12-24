"""0.105.45 in QGIS (Fen 261224): an aerial photo under Ridge in the Layers panel is drawn under Ridge; click for
options is not on at start, and Esc ends it."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_layer_put_under_ridge_in_the_panel_is_drawn_under_all_of_ridge(session, tmp_path):  # noqa: F811
    """Fen 261224: "I added an ortho image below the full layer stack in QGIS, but for some reason all of ridge
    draws below it, even with the ortho being at the bottom ... Id like to be able to work over the ortho". A layer
    that is not Ridge's, under all of Ridge's in the panel, was taken with the terrain's layers and went wherever
    Terrain is in the draw order. It is drawn last, under all of Ridge, whatever that order."""
    import numpy as np
    import rasterio
    from qgis.core import QgsProject, QgsRasterLayer
    from rasterio.transform import from_origin

    from ridge_qgis.ridge_core import draworder

    s = session
    p = s.project
    e, n = p.to_map_xy(np.array([-200.0]), np.array([200.0]))
    f = tmp_path / "ortho.tif"
    with rasterio.open(f, "w", driver="GTiff", width=40, height=40, count=3, dtype="uint8", crs=f"EPSG:{p.epsg}",
                       transform=from_origin(float(e[0]), float(n[0]), 10, 10)) as dst:  # fmt: skip
        dst.write(np.full((3, 40, 40), 120, np.uint8))
    lyr = QgsRasterLayer(str(f), "Ortho")
    QgsProject.instance().addMapLayer(lyr, False)
    root = QgsProject.instance().layerTreeRoot()
    root.addLayer(lyr)  # (at the bottom of the panel, under Ridge's group)

    def drawn():
        s.lines_on_top()
        return [x.name() for x in root.customLayerOrder()]

    assert drawn()[-1] == "Ortho"
    # Terrain moved to the top of the draw order (Interface › Draw order): the photo is still under everything
    while s.move_draw_order("terrain", True):
        pass
    assert draworder.order(p)[-1] == "terrain"
    order = drawn()
    assert order[-1] == "Ortho" and order.index("Terrain, Ending") < order.index("Plants")


def test_click_for_options_is_off_at_start_and_esc_ends_it(session):  # noqa: F811
    """Fen 261224: "when QGIS starts, it over starts with the '?' instead of the cursor, and hitting escape doesnt
    get rid of it." Click for options was switched on whenever a project opened (0.79.0), and its tool heard a key
    only while the map had the keyboard. It is off until its button or key; Esc ends it from anywhere."""
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtWidgets import QMainWindow

    s = session
    d = _panel(s)
    win = QMainWindow()
    canvas = QgsMapCanvas(win)

    class Iface:
        def mapCanvas(self):
            return canvas

        def cadDockWidget(self):
            return None

        def mainWindow(self):
            return win

    d.iface = Iface()
    try:
        d._hud_defaulted = None
        d.refresh_ui()  # (a project opened: the panel brought up to date)
        assert not d.hud_btn.isChecked() and (d.hud_tool is None or canvas.mapTool() is not d.hud_tool)
        d.set_hud(True, quiet=True)
        assert d.hud_btn.isChecked() and canvas.mapTool() is d.hud_tool and d._hud_key.isEnabled()
        d._hud_key.activated.emit()  # (Esc, wherever the keyboard is)
        assert not d.hud_btn.isChecked() and canvas.mapTool() is not d.hud_tool and not d._hud_key.isEnabled()
    finally:
        d.set_hud(False)
        d.iface = None
