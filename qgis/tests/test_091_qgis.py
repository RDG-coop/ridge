"""0.91.0 in QGIS: the Views tab, the bold tab, the search, the pop-up menu, Click for options, Interface's
sentences, Show IFC outline."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_views_tab_and_the_tab_that_needs_attention(session):  # noqa: F811
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    keys = [d.tabs.tabData(i) for i in range(d.tabs.count())]
    assert keys[:2] == ["general", "views"]
    d.show_tab("views")
    for k in panel.TAB_SECTIONS["views"]:
        if k in d.sections:
            assert d.sections[k].isVisibleTo(d) or not d.isVisible()
    assert d.tabs.bold == ""
    d.tabs.set_bold(panel.attention_tab(panel.status_line(team={"kind": "warning", "text": "x", "details": []})))
    assert d.tabs.bold == "general"
    d.tabs.repaint()  # (draws without failing)


def test_the_search_goes_to_what_it_found(session):  # noqa: F811
    s = session
    d = _panel(s)
    found = d.search("smoothing")
    assert found and d.search_list.count() == len(found) and not d.search_list.isHidden()
    target = d.go_to_found(0)
    assert d.tab() == "geo" and not d.sections["terrain"].isCollapsed() and target is not None
    assert d.search_list.isHidden()
    d.search("zzzz")
    assert d.search_list.count() == 1 and d.search_list.item(0).text() == "Nothing found"
    d.search("")
    assert d.search_list.isHidden()


def test_the_pop_up_menu_has_each_tabs_sections(session):  # noqa: F811
    from ridge_qgis import ridge_menu

    d = _panel(session)
    m = ridge_menu.tabs_by_mouse(d, at=False)
    subs = [a.menu() for a in m.actions() if a.menu() is not None]
    assert [x.title() for x in subs][:2] == ["General", "Views"]
    views = subs[1]
    names = [a.text() for a in views.actions() if a.text()]
    assert names[0] == "Show Views" and "Work Area" in names and "Context" in names
    work = next(a for a in views.actions() if a.text() == "Work Area")
    work.trigger()
    assert d.tab() == "views" and not d.sections["work_area"].isCollapsed()


def test_click_for_options_any_key_ends_it_and_interface_says_what_each_does(session):  # noqa: F811
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtCore import QEvent, Qt
    from qgis.PyQt.QtGui import QKeyEvent
    from qgis.PyQt.QtWidgets import QLabel
    from ridge_qgis.ridge_core import panel
    from test_090_qgis import _Iface

    s = session
    d = _panel(s)
    canvas = QgsMapCanvas()
    d.iface = _Iface(canvas)
    d.set_hud(True)
    tool = d.hud_tool
    tool.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier))
    assert canvas.mapTool() is tool  # (a modifier alone: still on)
    tool.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier))
    assert canvas.mapTool() is not tool and not d.hud_btn.isChecked()
    assert d.hud_btn.shortcut().toString() in ("Ctrl+Shift+T", "Meta+Shift+T")
    texts = {w.objectName(): w.text() for w in d.findChildren(QLabel) if w.objectName().startswith("ridge_about_")}
    for key in ("popup_menu", "click_options", "readout", "lines"):
        assert texts.get(f"ridge_about_{key}") == panel.about(f"about:{key}"), key
    assert d.findChild(type(d.hud_btn), "ridge_popup_on") is None  # (no switch: the key starts it)


def test_show_ifc_outline(session):  # noqa: F811
    s = session
    d = _panel(s)
    box = d.structure_outline_box
    assert box.isChecked() and s.structures.structure_outline_on
    box.setChecked(False)
    assert s.structures.structure_outline_on is False
    lyr = s.layer("buildings")
    if lyr is not None:
        assert lyr.opacity() == 0.0


def test_a_building_moved_in_its_layer_moves_the_building(session, tmp_path):  # noqa: F811
    """Fen 261217: "I also cant move a building in QGIS, the layer is locked"."""
    import shapely
    from qgis.core import QgsGeometry
    from ridge_qgis.ridge_core import fromscan
    from ridge_qgis.ridge_core.fromscan_sample import house, write_gpkg

    s = session
    oe, on, oh = s.project.origin
    gp = tmp_path / "pcc.gpkg"
    write_gpkg(gp, [], *house(oe + 30, on + 30, oh))
    fromscan.bring_in_buildings(s.project, fromscan.open_run(gp), as_="ifc")
    s.load_layers()
    lyr = s.layer("buildings")
    assert lyr is not None and not lyr.readOnly()
    b = fromscan.scanned(s.project, "building")[0]
    before = fromscan.footprint(s.project, b)
    f = next(lyr.getFeatures())
    lyr.startEditing()
    g = QgsGeometry(f.geometry())
    g.translate(8.0, 3.0)
    assert lyr.changeGeometry(f.id(), g) and lyr.commitChanges()
    assert s.pending_edits().get("buildings")
    s.refresh()
    after = fromscan.footprint(s.project, b)
    dx, dy = 8.0 / s.project.map_scale, 3.0 / s.project.map_scale
    want = shapely.affinity.translate(before, dx, dy)
    assert after.symmetric_difference(want).area < 1e-2 * before.area
