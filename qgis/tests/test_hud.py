"""The HUD in QGIS (0.16, Fen 261124): with it on, a click on a plant, an Alignment or its vertex
brings its basic settings up in a small box by the cursor; a change there is made."""

from qgis.core import QgsPointXY
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QApplication
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)
from test_stations import _draw_linear


def _canvas(s):
    c = QgsMapCanvas()
    lyrs = [s.layer(r) for r in ("plants", "stations", "linears", "areas", "hardscape", "planting_areas")]
    lyrs = [x for x in lyrs if x is not None]
    c.setDestinationCrs(lyrs[0].crs())
    c.setLayers(lyrs)
    c.resize(800, 600)
    return c


def test_a_click_brings_up_a_plant_and_a_vertex(session):  # noqa: F811
    from ridge_qgis.ridge_core import grading, hud, plants
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    x0, y0 = _draw_linear(s)
    d = _panel(s)
    s.refresh()
    t = plants.add_species(s.project, "Acer", botanical_name="Acer rubrum")
    lx, ly = s.project.to_local_xy(x0 + 50, y0 + 40)
    plants.place_plant(s.project, t, lx, ly, GradeSampler(s.project, s.sid))
    s.load_layers()
    canvas = _canvas(s)
    from qgis.core import QgsRectangle

    canvas.setExtent(QgsRectangle(x0 - 20, y0 - 20, x0 + 120, y0 + 100))
    canvas.refresh()

    class Iface:
        def mapCanvas(self):
            return canvas

        def cadDockWidget(self):
            return None

        def layerTreeView(self):  # (0.105.40: the thing clicked is picked in its list, which picks its layer)
            from types import SimpleNamespace

            return SimpleNamespace(setCurrentLayer=lambda lyr: None)

    d.iface = Iface()
    d.set_hud(True)
    assert d.hud_btn.isChecked() and canvas.mapTool() is d.hud_tool
    tool = d.hud_tool
    tg = tool.click(QgsPointXY(x0 + 50, y0 + 40))
    assert tg.key == "plants" and tg.title == "Plant: Acer rubrum"
    # 0.105.40 (Fen 261223: "would prefer it do what blender does, isolated it in the side panel"): no box by the
    # cursor; its section alone in the panel, the plant's kind picked in its list
    assert not tool.box.isVisible() and tool.box.font().pointSizeF() < QApplication.font().pointSizeF()
    assert d.tab() == "bio" and not d.sections["planting"].isCollapsed() and not d.all_btn.isHidden()
    v = s.hud.hud_options(tg)
    assert v.fields and not any(hud.is_advanced(f) for f, _ in v.fields)
    # a vertex of the Linear (its corner)
    tg = tool.click(QgsPointXY(x0 + 100.3, y0 + 0.2))
    assert tg is not None and tg.key in (hud.VERTEX, "stations"), tg
    if tg.key == hud.VERTEX:
        el = s.project.model.by_guid(tg.guid)
        assert tg.part == "1" and grading.tag_of(el) == "L1"
    # the Linear itself, mid-way
    tg = tool.click(QgsPointXY(x0 + 30, y0))
    assert tg.key == "operations" and "L1" in tg.title
    assert d.tab() == "geo" and not d.sections["operations"].isCollapsed()
    # nothing there: the box goes
    assert tool.click(QgsPointXY(x0 - 15, y0 + 90)) is None and not tool.box.isVisible()
    d.set_hud(False)
    assert not d.hud_btn.isChecked() and canvas.mapTool() is not tool
    d.iface = None


def test_plus_adds_a_plant_kind_and_starts_placing_it(session, monkeypatch):  # noqa: F811
    """Fen 261125: "Under normal planting list, can there also be just a normal + sign to add a
    normal plant?" (+ asks its name and type; its plants are placed by clicking in the Plants layer)."""
    from qgis.PyQt.QtWidgets import QInputDialog

    from ridge_qgis.ridge_core import plants

    s = session
    d = _panel(s)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Cornus sericea", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Shrub", True))
    lst = d.lists["plants"]
    assert "add" in lst.buttons
    guid = lst.provider.add(lst.buttons["add"])
    t = s.project.model.by_guid(guid)
    assert t.Name == "Cornus sericea" and plants.plant_type(t) == "Shrub"
    lyr = s.layer("plants")
    if lyr is not None:
        k = lyr.fields().indexOf("species")
        assert lyr.defaultValueDefinition(k).expression() == "'Cornus sericea'"
        lyr.rollBack()


def test_eyes_show_all_and_visibility_kept_in_the_ifc(session):  # noqa: F811
    """Fen 261125: the hardscape eye wasn't showing; a show all / none button on every list with eyes;
    visibility kept in the IFC (QGIS and Blender open the same)."""
    from ridge_qgis.ridge_core import hardscape

    s = session
    d = _panel(s)
    hs = hardscape.add(s.project, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    s.load_hardscape()
    lst = d.lists["hardscape"]
    lst.refresh()
    [it] = lst.provider.items()
    assert it.shown is True and "show_all" in lst.buttons
    lst.show_all()  # all hidden
    assert s.item_hidden("hardscape", hs.GlobalId) and s.layer("hardscape").featureCount() == 0
    lst.show_all()  # all shown again
    assert not s.item_hidden("hardscape", hs.GlobalId) and s.layer("hardscape").featureCount() == 1
    assert "show_all" in d.lists["operations"].buttons and "show_all" not in d.lists["conflicts"].buttons


def test_a_linear_hardscape_has_its_own_stations(session):  # noqa: F811
    """Fen 261125: stations for hardscape (its width and height changing along its line)."""
    from ridge_qgis.ridge_core import hardscape

    s = session
    d = _panel(s)
    hs = hardscape.add(s.project, hardscape.LINEAR, "Path", coords=[(0, 0, 0), (100, 0, 0)], Width=4.0)
    s.load_hardscape()
    lst = d.lists["hardscape"]
    lst.refresh()
    lst.select_id(hs.GlobalId)
    from qgis.PyQt.QtWidgets import QApplication

    QApplication.processEvents()
    assert lst.sub is not None and lst.sub.key == "hardscape_stations"
    key = lst.sub.provider.add()
    [st] = hardscape.stations(s.project.model.by_guid(lst.sub.provider.guid))
    assert st["key"] == key and st["station"] == 50.0
    lst.sub.provider.set_option(key, "width", 10.0)
    el = s.project.model.by_guid(lst.sub.provider.guid)
    assert hardscape.footprint(s.project, el, s.sid).area > 100 * 4.0 * 1.3


def test_the_pop_up_picks_a_station_along_its_line_and_esc_or_a_right_click_leaves_it(session):  # noqa: F811
    """Fen 261210: "I right clicked ... selected the pop up menu. Im stuck in it ... hitting esc or right clicking
    should revert out of the popup" and "if the '?' pop up menu could select the station along the whole station
    line"."""
    from qgis.core import QgsRectangle
    from qgis.PyQt.QtCore import QEvent, QPointF, Qt
    from qgis.PyQt.QtGui import QKeyEvent
    from ridge_qgis.ridge_core import grading

    s = session
    x0, y0 = _draw_linear(s)
    d = _panel(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.alignments.add_station(el.GlobalId, {"kind": "number", "station": 40.0, "name": "Gate"})
    s.load_layers()
    canvas = _canvas(s)
    canvas.setExtent(QgsRectangle(x0 - 20, y0 - 20, x0 + 120, y0 + 100))

    class Iface:
        def mapCanvas(self):
            return canvas

        def cadDockWidget(self):
            return None

        def layerTreeView(self):  # (0.105.40: the thing clicked is picked in its list, which picks its layer)
            from types import SimpleNamespace

            return SimpleNamespace(setCurrentLayer=lambda lyr: None)

    d.iface = Iface()
    d.set_hud(True)
    tool = d.hud_tool
    [rec] = [p for p in s.station_points if p[4].split("\n")[0] == "S1"]
    (ax, ay), (bx, by) = rec[5], rec[6]
    far = (ax + 0.85 * (bx - ax), ay + 0.85 * (by - ay))  # (along its line, well off its point on the Alignment)
    assert abs(far[1] - y0) > 2.0
    tg = tool.click(QgsPointXY(*far))
    assert tg is not None and tg.key == "stations" and "Gate" in tg.title
    # Esc leaves it
    tool.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not d.hud_btn.isChecked() and canvas.mapTool() is not tool and not tool.box.isVisible()
    # so does a right-click
    d.set_hud(True)
    from qgis.gui import QgsMapMouseEvent

    e = QgsMapMouseEvent(
        canvas, QEvent.Type.MouseButtonRelease, QPointF(10, 10).toPoint(), Qt.MouseButton.RightButton
    )
    tool.canvasReleaseEvent(e)
    assert not d.hud_btn.isChecked() and canvas.mapTool() is not tool
    d.iface = None
