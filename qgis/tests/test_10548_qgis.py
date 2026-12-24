"""0.105.48 in QGIS (Fen 261224): point clouds in the draw order; the draw order a standard list; a switch to let
the Layers panel's order be the draw order."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _order():
    from qgis.core import QgsProject

    root = QgsProject.instance().layerTreeRoot()
    return [str(lyr.customProperty("ridge/role") or "") for lyr in root.customLayerOrder()]


def test_a_point_cloud_is_drawn_over_the_terrain_and_under_the_hardscape(session):  # noqa: F811
    """Fen 261224: "add the point clouds to the draw order, and put them between hardscape and terrain". A point
    cloud's layer was of no kind and drawn over everything. It is where Point clouds is in the draw order, and
    moves with its row."""
    from qgis.core import QgsProject, QgsVectorLayer

    from ridge_qgis.ridge_core import draworder, hardscape

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    s.hardscape.add_hardscape(hardscape.AREA, "Patio", coords=[(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)])
    s.load_layers()
    # (a layer with a point cloud's role stands for one: the order goes by the role, and a real cloud's layer
    # needs QGIS's indexing, which this run without a window does not wait for)
    cloud_layer = QgsVectorLayer("Point?crs=EPSG:4326", "scan_points", "memory")
    cloud_layer.setCustomProperty("ridge/role", "survey:made-up")
    QgsProject.instance().addMapLayer(cloud_layer)  # (at the top of the Layers panel: where it was drawn before)
    s.lines_on_top()
    now = _order()
    cloud = [k for k, r in enumerate(now) if r.startswith("survey:")]
    paving = [k for k, r in enumerate(now) if r == "hardscape"]
    ground = [k for k, r in enumerate(now) if r.startswith("terrain:") and not r.endswith("contours")]
    assert cloud and paving and ground, now
    # (the first is drawn on top) hardscape, then the cloud, then the terrain
    assert max(paving) < min(cloud) and max(cloud) < min(ground), now
    # its row is in the list, and moved up it is over the hardscape
    lst = d.lists["draw_order"]
    assert [it.id for it in lst.provider.items()] == list(reversed(draworder.DEFAULT))
    lst.provider.move("pointclouds", -1)
    now = _order()
    assert max(k for k, r in enumerate(now) if r.startswith("survey:")) < min(
        k for k, r in enumerate(now) if r == "hardscape"
    )
    lst.provider.move("pointclouds", 1)
    assert draworder.order(p) == list(draworder.DEFAULT)


def test_the_layers_panels_order_can_be_the_draw_order(session):  # noqa: F811
    """Fen 261224: "in QGIS, could there be a toggle to just have the QGIS layer order drive the draw order". On,
    Ridge sets no order of its own (QGIS draws as its Layers panel lists them) and the list is greyed; off, Ridge's
    order is back. Kept with the QGIS project."""
    from qgis.core import QgsProject

    from ridge_qgis import layers

    s = session
    d = _panel(s)
    d.refresh_ui()
    s.load_layers()
    root = QgsProject.instance().layerTreeRoot()
    assert root.hasCustomLayerOrder() and not layers.follows_layers_panel()
    assert not d.draw_order_follow.isChecked() and d.lists["draw_order"].isEnabled()
    d.draw_order_follow.setChecked(True)
    assert layers.follows_layers_panel() and not root.hasCustomLayerOrder()
    assert not d.lists["draw_order"].isEnabled()
    s.load_layers()  # (drawn again: still no order of Ridge's)
    s.lines_on_top()
    assert not root.hasCustomLayerOrder()
    d.refresh_ui()
    assert d.draw_order_follow.isChecked()
    d.draw_order_follow.setChecked(False)
    assert root.hasCustomLayerOrder() and d.lists["draw_order"].isEnabled()
    assert not layers.follows_layers_panel()
