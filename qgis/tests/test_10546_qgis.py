"""0.105.46 in QGIS (Fen 261224): the inside of a building a plan cuts is white, under its plan."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_inside_of_a_building_cut_by_a_plan_is_white_under_its_plan(session):  # noqa: F811
    """Fen 261224: "My goal is to have anywhere thats cut by a plan have a white background to block out the
    terrain below". The plan's cut has, first, a feature for the inside of each building; it is filled white, with
    no line of its own, and what is cut is drawn after it."""
    import numpy as np
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
    from test_session import CX, CY

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import structures
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z0 = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    house = structures.new_building(p, "House")
    # four walls with no floor: an upright face each, round a room 20 by 14
    cs = [(cx - 10, cy - 7), (cx + 10, cy - 7), (cx + 10, cy + 7), (cx - 10, cy + 7)]
    for k in range(4):
        (ax, ay), (bx, by) = cs[k], cs[(k + 1) % 4]
        v = np.array([[ax, ay, z0 - 1], [bx, by, z0 - 1], [bx, by, z0 + 9], [ax, ay, z0 + 9]], float)
        structures.make_part(p, house, "WALL", f"Face {k}", v, [[0, 1, 2, 3]])
    s.load_layers()
    corners = [p.to_map_xy(cx - 30, cy - 20), p.to_map_xy(cx + 30, cy - 20), p.to_map_xy(cx + 30, cy + 20),
               p.to_map_xy(cx - 30, cy + 20)]  # fmt: skip
    ident = d._kept_drawn("plans", "plan_draw", corners)
    d.lists["plans"].provider.set_option(ident, "Elevation", float(p.origin[2] + z0 + 4.0))
    cut = s.layer("plan_cut")
    feats = list(cut.getFeatures())
    assert feats[0]["kind"] == "inside"  # (the layer's first: drawn under what is cut)
    (f,) = [f for f in feats if f["kind"] == "inside"]
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(cut))
    ctx.setFeature(f)
    e = QgsExpression(styles.PLAN_FILL)
    filled = e.evaluate(ctx)
    assert not e.hasEvalError(), e.evalErrorString()
    assert abs(filled.area() - 280.0) < 0.5  # (the whole room)
    kept = cut.renderer().categories()  # (kept: a category let go takes its symbol with it)
    sym = {c.value(): c.symbol() for c in kept}["inside"]
    assert sym.symbolLayerCount() == 2 and sym.symbolLayer(0).layerType() == "GeometryGenerator"
    white = sym.symbolLayer(0).subSymbol().color()
    assert (white.red(), white.green(), white.blue(), white.alpha()) == (255, 255, 255, 255)
    assert "NoPen" in str(sym.symbolLayer(1).penStyle())  # (no line of its own)
    # drawn: over a red layer beneath it, the room is white and the ground outside the building is still red
    from qgis.core import QgsFeature, QgsGeometry, QgsMapRendererCustomPainterJob, QgsMapSettings, QgsVectorLayer
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QImage, QPainter

    under = QgsVectorLayer(f"Polygon?crs={cut.crs().authid()}", "under", "memory")
    box = cut.extent()
    box.grow(10.0)
    red = QgsFeature()
    red.setGeometry(QgsGeometry.fromRect(box))
    under.dataProvider().addFeatures([red])
    under.renderer().symbol().setColor(__import__("qgis.PyQt.QtGui", fromlist=["QColor"]).QColor(255, 0, 0))
    ms = QgsMapSettings()
    ms.setLayers([cut, under])  # (the first is drawn on top)
    ms.setDestinationCrs(cut.crs())
    ms.setExtent(box)
    ms.setOutputSize(QSize(400, 400))
    img = QImage(QSize(400, 400), QImage.Format.Format_ARGB32)
    img.fill(0)
    painter = QPainter(img)
    job = QgsMapRendererCustomPainterJob(ms, painter)
    job.start()
    job.waitForFinished()
    painter.end()
    import os

    if os.environ.get("RIDGE_LOOK"):
        img.save(os.environ["RIDGE_LOOK"])
    mid = img.pixelColor(200, 200)
    assert (mid.red(), mid.green(), mid.blue()) == (255, 255, 255), (mid.red(), mid.green(), mid.blue())
    edge = img.pixelColor(20, 200)
    assert (edge.red(), edge.green(), edge.blue()) == (255, 0, 0)
    # Plans switched off: nothing of it left
    d.set_plans_on(False) if hasattr(d, "set_plans_on") else s.load_plan_cut(False)
    assert s.layer("plan_cut").featureCount() == 0
