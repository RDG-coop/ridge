"""0.105.44 in QGIS (Fen 261223): a context layer's looks by class kept for Blender: categories, a cased line, marks
along a line."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _outline_layer(s):
    """A context layer of the made-up site with two features or more (its layers are outlines)."""
    return next(lyr for lyr in (s.layer(r) for r in sorted(s.layers) if r.startswith("context:"))
                if lyr is not None and lyr.featureCount() >= 2)  # fmt: skip


def test_a_context_layers_categories_cased_lines_and_marker_lines_are_kept_for_blender(session):  # noqa: F811
    """Fen 261223: "When context is imported with QGIS line styles, are those rendered as grease pencils? ... They
    dont seem to come in looking right in Blender". Blender drew a layer with its first symbol alone. Now each
    feature keeps the class QGIS draws it as, and each class the lines it is drawn with: a category's own color and
    width, a cased road's casing and fill as two lines, marks along a line as dots at their spacing. A layer of one
    plain line is as it was."""
    import pytest
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsFillSymbol,
        QgsLineSymbol,
        QgsMarkerLineSymbolLayer,
        QgsMarkerSymbol,
        QgsRendererCategory,
        QgsSimpleLineSymbolLayer,
        QgsSingleSymbolRenderer,
    )
    from qgis.PyQt.QtGui import QColor

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import layerstyles
    from ridge_qgis.ridge_core.intake import context

    s = session
    p = s.project
    lyr = _outline_layer(s)
    role = next(r for r in s.layers if s.layer(r) is lyr)
    name = role[len("context:") :]
    els = context.features(p, name)
    guids = [str(f["ridge_guid"]) for f in lyr.getFeatures()]

    def plain():
        return QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "20,20,200", "outline_width": "0.5"})

    # one plain outline: the layer's own look, no classes (as before)
    lyr.setRenderer(QgsSingleSymbolRenderer(plain()))
    s.store_layer_styles()
    assert layerstyles.LayerStyles(p).get(role).line[:3] == pytest.approx((20 / 255, 20 / 255, 200 / 255), abs=1e-3)
    assert all(layerstyles.feature_look(e) == "" for e in els)
    # a cased outline: a wide dark line under a narrow light one: one class, two parts, every feature has it
    cased = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "30,30,30", "outline_width": "2.0"})
    cased.appendSymbolLayer(QgsSimpleLineSymbolLayer(QColor(250, 240, 200), 1.2))
    lyr.setRenderer(QgsSingleSymbolRenderer(cased))
    s.store_layer_styles()
    assert {layerstyles.feature_look(e) for e in els} == {"0"}
    parts = layerstyles.class_parts(p, role, "0")
    assert [round(q.width_mm, 2) for q in parts] == [2.0, 1.2]  # (the casing first: under the fill)
    assert parts[0].line[:3] == pytest.approx((30 / 255,) * 3, abs=1e-3) and parts[1].line[0] > 0.9
    # categories: the first feature red and dashed, the second another color; any other has no class
    red = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "220,20,20", "outline_width": "0.8",
                                      "outline_style": "dash"})  # fmt: skip
    green = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "0,140,60", "outline_width": "0.4"})
    lyr.setRenderer(QgsCategorizedSymbolRenderer("ridge_guid", [QgsRendererCategory(guids[0], red, "Main"),
                                                                QgsRendererCategory(guids[1], green, "Other")]))  # fmt: skip
    s.store_layer_styles()
    by = {e.GlobalId: layerstyles.feature_look(e) for e in els}
    assert by[guids[0]] == "0" and by[guids[1]] == "1" and all(v == "" for g, v in by.items() if g not in guids[:2])
    (main,) = layerstyles.class_parts(p, role, "0")
    assert main.line[:3] == pytest.approx((220 / 255, 20 / 255, 20 / 255), abs=1e-3) and main.width_mm == 0.8
    assert main.dash == pytest.approx((3.2, 1.6))  # (Qt's dash: 4 and 2 line widths)
    (other,) = layerstyles.class_parts(p, role, "1")
    assert other.line[:3] == pytest.approx((0.0, 140 / 255, 60 / 255), abs=1e-3) and other.dash is None
    # a line's own symbols: marks set along it are dots of their size at their spacing; a width in points is mm
    dotted = QgsLineSymbol.createSimple({"color": "0,0,0", "width": "0.3"})
    marks = QgsMarkerLineSymbolLayer(True, 3.0)  # (a mark every 3 mm along the line)
    marks.setSubSymbol(QgsMarkerSymbol.createSimple({"color": "0,140,60", "size": "1.0"}))
    dotted.changeSymbolLayer(0, marks)
    ((rgba, width, dash),) = styles._line_parts(dotted)
    assert (
        width == pytest.approx(1.0)
        and dash == pytest.approx((1.0, 2.0))
        and rgba[1] == pytest.approx(140 / 255, abs=1e-3)
    )
    road = QgsLineSymbol.createSimple({"color": "30,30,30", "width": "2.0"})
    road.appendSymbolLayer(QgsSimpleLineSymbolLayer(QColor(250, 240, 200), 1.2))
    assert [round(w, 2) for _c, w, _d in styles._line_parts(road)] == [2.0, 1.2]
    # back to one plain line: no feature keeps a class
    lyr.setRenderer(QgsSingleSymbolRenderer(plain()))
    s.store_layer_styles()
    assert all(layerstyles.feature_look(e) == "" for e in context.features(p, name))


def test_a_protected_tree_is_marked_on_the_map(session):  # noqa: F811
    """Fen 261222: protected trees "easy to spot in both apps". A plant marked Protected (never cut) has a gold
    disc under it in its own layer; unmarked, the disc goes."""
    from ridge_qgis.ridge_core import clearing, plants
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    t = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, t, "Tree")
    tree = plants.place_plant(p, t, 10.0, 12.0, GradeSampler(p, s.sid))
    s.load_layers()
    assert s.layer("protected_trees") is None
    p.set_pset(tree, "Ridge_Plant", {"NeverCut": True})
    clearing._CACHE.clear()
    s.load_layers()
    lyr = s.layer("protected_trees")
    (f,) = list(lyr.getFeatures())
    assert f["is"] == "Protected (never cut)" and lyr.readOnly() and lyr.name() == "Protected trees"
    c = f.geometry().centroid().asPoint()
    x, y = p.to_local_xy(c.x(), c.y())
    assert abs(x - 10.0) < 0.1 and abs(y - 12.0) < 0.1 and f.geometry().area() > 0
    p.set_pset(tree, "Ridge_Plant", {"NeverCut": False})
    clearing._CACHE.clear()
    s.load_layers()
    assert s.layer("protected_trees").featureCount() == 0
