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
        assert d.hud_btn.isChecked() and canvas.mapTool() is d.hud_tool and d.all_key.isEnabled()
        d.all_key.activated.emit()  # (Esc, wherever the keyboard is)
        assert not d.hud_btn.isChecked() and canvas.mapTool() is not d.hud_tool and not d.all_key.isEnabled()
    finally:
        d.set_hud(False)
        d.iface = None


def test_a_part_cut_as_a_ring_is_filled_round_its_rooms_not_over_them(session):  # noqa: F811
    """Fen 261224: "In QGIS, turning on the plan no longer shows the floor plan of the building". What a plan cuts
    through is filled since 0.105.39, each closed line by itself: a ring of walls built as one part (a scanned
    building's walls, a foundation, a slab with an opening) is cut as two closed lines, its outside and its inside,
    and both were filled: the rooms under a dark slab. The inside line is a hole."""
    import numpy as np
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils
    from test_session import CX, CY

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import plans, structures
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z0 = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    house = structures.new_building(p, "House")
    # the walls round a room 20 by 14, half a foot thick, as ONE part: a ring
    x0, y0, x1, y1, t, lo, hi = cx - 10, cy - 7, cx + 10, cy + 7, 0.5, z0 - 1, z0 + 9
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    inner = [(x0 + t, y0 + t), (x1 - t, y0 + t), (x1 - t, y1 - t), (x0 + t, y1 - t)]
    verts = [(x, y, z) for z in (lo, hi) for x, y in (*ring, *inner)]
    faces = []
    for k in range(4):
        n = (k + 1) % 4
        faces += [[k, n, 8 + n, 8 + k], [4 + n, 4 + k, 12 + k, 12 + n]]  # (the outside, the inside)
        faces += [[k, 4 + k, 4 + n, n], [8 + k, 8 + n, 12 + n, 12 + k]]  # (the bottom, the top)
    structures.make_part(p, house, "WALL", "Walls", np.array(verts, float), faces)
    s.load_layers()
    corners = [p.to_map_xy(cx - 30, cy - 20), p.to_map_xy(cx + 30, cy - 20), p.to_map_xy(cx + 30, cy + 20),
               p.to_map_xy(cx - 30, cy + 20)]  # fmt: skip
    ident = d._kept_drawn("plans", "plan_draw", corners)
    d.lists["plans"].provider.set_option(ident, "Elevation", float(p.origin[2] + z0 + 4.0))
    # the core: one area, its outline and its hole
    (g,) = [g for kind, g in plans.cut_lines(p, s.sid, plans.active(p), s) if kind == "building"]
    assert g.geom_type == "MultiLineString" and len(g.geoms) == 2
    assert g.geoms[0].length > g.geoms[1].length  # (the outline first)
    # the layer: one feature of two lines, filled between them only
    cut = s.layer("plan_cut")
    (f,) = [f for f in cut.getFeatures() if f["kind"] == "building"]
    assert f["rings"] == 2 and len(f.geometry().asMultiPolyline()) == 2
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(cut))
    ctx.setFeature(f)
    e = QgsExpression(styles.PLAN_FILL)
    filled = e.evaluate(ctx)
    assert not e.hasEvalError(), e.evalErrorString()
    walls = 20.0 * 14.0 - 19.0 * 13.0
    assert abs(filled.area() - walls) < 0.5  # (the walls: not the 280 of the whole house)
    kept = cut.renderer().categories()
    assert {c.value(): c.symbol() for c in kept}["building"].symbolLayer(0).layerType() == "GeometryGenerator"
