"""0.105.40 in QGIS (Fen 261223): one section shown alone in the side panel, as Blender shows it: after the search,
the pop-up menu and a click for options; All sections, Esc or a click on a tab shows the rest again."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _shown(d):
    """The top sections not hidden (a section is hidden by the panel, whether or not its window is on screen)."""
    from ridge_qgis.ridge_core import panel

    return sorted(k for k, b in d.sections.items() if not panel.section(k).parent and not b.isHidden())


def test_the_search_and_the_pop_up_menu_show_one_section_alone(session):  # noqa: F811
    """Fen 261223: "I love this thing you did in blender ... shows only that panel in the NPanel, with the 'all
    sections' button ... Right now this doesnt do this in QGIS, would it be possible to use that same feature in
    QGIS?" """
    from ridge_qgis import ridge_menu
    from ridge_qgis.ridge_core import panel

    d = _panel(session)
    d.show_tab("geo")
    every = _shown(d)
    assert len(every) > 2 and d.all_btn.isHidden() and not d.all_key.isEnabled()
    d.search("smoothing")
    d.go_to_found(0)  # (the search: Terrain alone, open)
    assert d.tab() == "geo" and _shown(d) == ["terrain"] and not d.sections["terrain"].isCollapsed()
    assert not d.all_btn.isHidden() and d.all_btn.text() == panel.LABELS["all_sections"] and d.all_key.isEnabled()
    d.all_btn.click()  # (All sections: the rest again; Esc is its own key only while one is alone)
    assert _shown(d) == every and d.all_btn.isHidden() and not d.all_key.isEnabled()
    # the pop-up menu: a section of another tab, alone there
    m = ridge_menu.tabs_by_mouse(d, at=False)
    views = [a.menu() for a in m.actions() if a.menu() is not None][1]
    next(a for a in views.actions() if a.text() == "Work Area").trigger()
    assert d.tab() == "views" and _shown(d) == ["work_area"] and not d.all_btn.isHidden()
    d.all_key.activated.emit()  # (Esc)
    assert len(_shown(d)) > 1 and d.all_btn.isHidden()
    # a click on a tab (the same one too) shows all of it; another tab is shown whole
    d.show_alone("work_area")
    d.tabs.tabBarClicked.emit(d.tabs.currentIndex())
    assert len(_shown(d)) > 1
    d.show_alone("work_area")
    d.show_tab("geo")
    assert _shown(d) == every and d.all_btn.isHidden()


def test_click_for_options_shows_the_things_section_alone_in_the_panel(session):  # noqa: F811
    """Fen 261223: "in QGIS the click for options mode does a pop up, would prefer it do what blender does,
    isolated it in the side panel." What is clicked is picked in its list, its section alone; no box by the cursor.
    A station keeps its small box."""
    import numpy as np

    from ridge_qgis import hud_qt
    from ridge_qgis.ridge_core import grading, hardscape

    s = session
    d = _panel(s)
    lin = grading.add_linear(s.project, np.array([[-40.0, -40.0, 1.0], [0.0, -40.0, 2.0], [0.0, 0.0, 3.0]]), "Swale",
                             ZMode="keep")  # fmt: skip
    hid = s.hardscape.add_hardscape(
        hardscape.AREA, "Patio", coords=[(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
    )
    d.refresh_ui()
    box = hud_qt.HudBox(d)
    for ident, key, section, tab in ((lin.GlobalId, "operations", "operations", "geo"),
                                     (hid, "hardscape", "hardscape", "anthro")):  # fmt: skip
        target = s.hud.hud_target(ident)
        assert target.key == key and d.show_alone_for(target)
        assert d.tab() == tab and _shown(d) == [section] and not d.sections[section].isCollapsed()
        assert d.lists[key].current_id() == ident and box.isHidden()
    station = s.hud.hud_station_target(lin.GlobalId, "0") if hasattr(s.hud, "hud_station_target") else None
    if station is not None:
        assert not d.show_alone_for(station)  # (its own small box, as before)


def test_a_solar_clearings_secondary_sun_is_drawn_in_its_own_color(session):  # noqa: F811
    """Fen 261223: a 'Secondary' caret with the same five inputs, that "dont impact the clearing or the solar
    banana, but they draw a separate second preview line". In QGIS its lines are in the banana's layer, each said
    to be the Secondary's and in one color of its own; with the banana off, they are there alone."""
    import shapely

    from ridge_qgis.ridge_core import clearing, solarclearing

    s = session
    p = s.project
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "ShowBanana", True)
    s.load_clearings()
    own = sorted((f["kind"], f["label"], f["colour"]) for f in s.layer("solar_banana").getFeatures())
    assert own and not any(k.startswith("second_") for k, _l, _c in own)
    s.kept_set_option("clearing", guid, "ShowSecondaryBanana", True)
    s.kept_set_option("clearing", guid, "SecFromMonth", "6")
    s.kept_set_option("clearing", guid, "SecToMonth", "7")
    s.load_clearings()
    rows = sorted((f["kind"], f["label"], f["colour"]) for f in s.layer("solar_banana").getFeatures())
    second = [r for r in rows if r[0].startswith("second_")]
    assert [r for r in rows if not r[0].startswith("second_")] == own  # (the banana's own lines as they were)
    assert sorted(lab for k, lab, _c in second if k == "second_month") == ["Jul", "Jun"]
    assert {c for _k, _l, c in second} == {solarclearing.SECOND_COLOUR}
    s.kept_set_option("clearing", guid, "ShowBanana", False)
    s.load_clearings()
    assert {f["kind"].split("_")[0] for f in s.layer("solar_banana").getFeatures()} == {"second"}
    assert clearing.solar_settings(p.model.by_guid(guid))["FromMonth"] == 4  # (the clearing's own: untouched)
    # the panel's form: Sun by, and the Secondary's rows under a caret of their own
    d = _panel(s)
    d.refresh_ui()
    d.lists["clearing"].select_id(guid)
    from qgis.gui import QgsCollapsibleGroupBox

    titles = [b.title() for b in d.findChildren(QgsCollapsibleGroupBox)]
    assert "Secondary" in titles


def test_what_ridge_hid_in_a_closed_section_is_shown_once_it_is_open(session):  # noqa: F811
    """0.105.40's own fix, found by the suite: something added to a closed section is hidden (so it is not drawn
    over the title), and must be there when the section is open, however it was opened: by the person, or by
    Ridge with the section's signals held."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

    from ridge_qgis.panel_qt import add_to_box

    outer = QWidget()
    QVBoxLayout(outer).addWidget(box := QgsCollapsibleGroupBox("Balance"))
    lay = QVBoxLayout(box)
    box.setCollapsed(True)
    outer.show()
    QApplication.processEvents()
    for how in ("person", "held"):
        hint = QLabel("Pick one")
        add_to_box(lay, hint)
        QApplication.processEvents()
        assert not hint.isVisible()
        if how == "held":
            box.blockSignals(True)
        box.setCollapsed(False)
        box.blockSignals(False)
        QApplication.processEvents()
        assert hint.isVisible(), how
        box.setCollapsed(True)
        QApplication.processEvents()
        assert not hint.isVisible(), how
