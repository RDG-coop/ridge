"""The plants over the years in QGIS (0.18.6, Fen 261130): the timeline and the season with their
marks written upright, the plants' outlines at their size on that date, the Plant library and each
type's defaults in Planting's Advanced."""

import numpy as np
from qgis.PyQt.QtWidgets import QApplication
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_timeline_grows_the_plants_library_and_defaults(session):  # noqa: F811
    from ridge_qgis.ridge_core import panel, phases, plantlife, plants

    s = session
    d = _panel(s)
    t = plants.add_species(s.project, "Maple", botanical_name="Acer saccharum")
    plants.set_plant_type(s.project, t, "Tree")
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    from ridge_qgis.ridge_core.sampling import GradeSampler

    el = plants.place_plant(s.project, t, 0.0, 0.0, GradeSampler(s.project, s.sid), sid=s.sid)
    phases.set_phase_date(s.project, "existing", "20260101")
    phases.set_phase_date(s.project, "proposed", "20270415")
    plants.set_status(s.project, [el], "proposed", "New")
    s.set_phase("proposed")
    s.load_layers()
    d.refresh_ui()
    # the marks: the phases, written upright under the slider
    sl = d.timeline_slider
    assert [m[1] for m in sl.marks][:2] == ["Existing", "Proposed"]
    assert sl.ticks.height() > 30  # (room for the names, upright)
    assert abs(sl.position() - s.timeline.timeline_position()) < 2e-3
    d.timeline_slider.grab()  # (paints)

    def spread():
        f = next(f for f in s.layer("plants").getFeatures() if f["species"] == "Maple")
        return float(f["spread"])

    ft = 0.3048 / s.project.length_unit.metres
    assert abs(spread() - 5 * ft) < 0.5  # planted: 5 ft wide
    sl.slider.setValue(sl.STEPS)  # 50 years on
    d._timeline_redraw()
    assert spread() > 30 * ft
    assert "years after Existing" in d.timeline_text.text()
    d.growth_box.setChecked(False)  # off: mature
    d._timeline_redraw()
    assert abs(spread() - plantlife.value(s.project, t, "MatureSpread")[0]) < 0.5
    d.growth_box.setChecked(True)
    d.season_slider.slider.setValue(0)
    assert s.timeline.season_day == 1 and "Jan 1" in d.season_text.text()
    assert len(d.season_slider.marks) == 4
    # the Plant library: its name
    d.lists["plants"].select_id(t.GlobalId)
    d.lists["plants"]._selected()
    QApplication.processEvents()
    assert d.library_form is not None
    d.library_form.findChildren(object)  # (built)
    s.plants.set_plant_option(t.GlobalId, "Name", "Sugar maple")
    assert t.Name == "Sugar maple"
    # each type's defaults in Planting's Advanced, shown and editable
    assert d.defaults_form is not None and d.defaults_kind == "Tree"
    s.timeline.set_type_default("Tree", "MatureSpread", 40 * ft)
    d.show_plant_defaults("Shrub")
    assert d.defaults_kind == "Shrub"
    vals = {f.key: v for f, v in s.timeline.type_defaults_options("Tree").fields}
    assert abs(vals["MatureSpread"] - 40 * ft) < 1e-6 and vals["LeafOut"] == "May 15"
    labels = {f.key: f.label for f, _v in s.plants.species_options(t.GlobalId).fields}
    assert labels["MatureSpread"].endswith(" (type default)")
    assert np.isfinite(spread())


def test_new_contours_only_where_the_ground_moved(session):  # noqa: F811
    """Fen 261130: New Contours after Cut and Fill: a From and a To terrain, the To terrain's
    contours only where the ground moved more than the variance (1 inch), thick and red."""
    from test_session import _draw_pad

    s = session
    d = _panel(s)
    _draw_pad(s, 958.0)
    assert s.layer("terrain:new_contours") is None  # (off)
    d.refresh_ui()
    d.nc_on.setChecked(True)
    lyr = s.layer("terrain:new_contours")
    assert lyr is not None and lyr.featureCount() > 0
    assert s.pending_edits() == {}
    from qgis.core import QgsGeometry

    pad_area = QgsGeometry.unaryUnion([f.geometry() for f in lyr.getFeatures()]).boundingBox()
    assert pad_area.width() < 400 and pad_area.height() < 400  # (round the pad, not the whole site)
    levels = {round(f["ELEV"], 3) for f in lyr.getFeatures()}
    assert all(abs(v - round(v)) < 1e-6 for v in levels)  # at whole feet
    assert d.nc_start.count() >= 2 and d.nc_end.currentData() == s.contours.new_contours_terrains()[1]
    # Fen 261201: the red lines lie on the contours QGIS shows (traced the same way, from the same
    # contour file), not a little beside them
    import shapely

    shown = s.layer("contours:finished")
    lines = shapely.union_all([shapely.from_wkb(bytes(f.geometry().asWkb())) for f in shown.getFeatures()])
    # (0.70.0: on the designed ground; outside it the shown contours are smoothed, natural ground)
    designed = s.project.geom_to_map(s.rails.designed_ground().buffer(-0.5))
    for f in list(lyr.getFeatures())[:50]:
        g = shapely.from_wkb(bytes(f.geometry().asWkb()))
        q = shapely.points(shapely.get_coordinates(g))
        q = q[shapely.contains(designed, q)]
        # (drawn as the DXF draws them: the design's lines simplified within newcontours.SIMPLIFY_FT, 0.01 ft)
        assert (shapely.distance(q, lines) < 0.011).all()
    n = lyr.featureCount()
    d.nc_variance.setValue(1000.0)  # nothing moved that much
    assert s.layer("terrain:new_contours").featureCount() < n
    d.nc_on.setChecked(False)
    assert s.layer("terrain:new_contours") is None


def test_slope_analysis_layer_with_hard_breaks(session):  # noqa: F811
    """Fen 261201: Slope Analysis, its classes a list with colors, hard breaks."""
    from qgis.core import QgsColorRampShader
    from qgis.PyQt.QtGui import QColor

    from ridge_qgis.ridge_core import slope

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert s.layer("terrain:slope") is None
    d.slope_box.setChecked(True)
    lyr = s.layer("terrain:slope")
    assert lyr is not None and lyr.isValid()
    shader = lyr.renderer().shader().rasterShaderFunction()
    assert shader.colorRampType() == QgsColorRampShader.Type.Discrete
    items = shader.colorRampItemList()
    assert [round(i.value, 3) for i in items][:3] == [2.0, 5.0, 8.333] and len(items) == 9
    stats = lyr.dataProvider().bandStatistics(1)
    assert 0 <= stats.minimumValue and stats.maximumValue < 10000  # percent
    prov = d.lists["slope_breaks"].provider
    assert [i.name for i in prov.items()][0] == "< 2%"
    prov.set_option("1", "colour", QColor(255, 0, 0).name())
    assert slope.breaks(s.project)[1][1] == "#ff0000"
    assert (
        s.layer("terrain:slope").renderer().shader().rasterShaderFunction().colorRampItemList()[1].color.name()
        == "#ff0000"
    )
    prov.add()
    assert len(slope.breaks(s.project)) == 10
    d.slope_box.setChecked(False)
    assert s.layer("terrain:slope") is None


def test_trash_cans_delete_a_phase_and_a_state(session):  # noqa: F811
    """Fen 261201: a trash can right of the phase's edit icon, and one for the states."""
    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.delete_phase_btn.isEnabled() and d.delete_state_btn.isEnabled()
    n = len(s.phase_list())
    s.new_phase("Phase 9")
    s.new_state("Try")
    d.refresh_ui()
    d.delete_state(ask=False)
    assert "Try" not in [x["name"] for x in s.state_list()]
    d.delete_phase(ask=False)
    assert len(s.phase_list()) == n and "Phase 9" not in [label for _i, label in s.phase_list()]


def test_contours_overlay_in_qgis(session):  # noqa: F811
    """Fen 261201: Contours Overlay under Terrain, the choices of Measured against, black lines."""
    from test_session import _draw_pad

    s = session
    d = _panel(s)
    _draw_pad(s, 958.0)
    d.refresh_ui()
    assert d.overlay_combo.itemData(0) == "" and d.overlay_combo.count() >= 3
    i = d.overlay_combo.findData("start:" + s.phase_id())
    d.overlay_combo.setCurrentIndex(i)
    d.set_contours_overlay(d.overlay_combo.currentData())
    lyr = s.layer("contours:overlay")
    assert lyr is not None and lyr.featureCount() > 0
    assert s.pending_edits() == {}  # (Fen 261201: its lines read as edits waiting for a Refresh)
    assert lyr.renderer().symbol().color().name() == "#000000"
    # Fen 261201: the overlay of the very terrain shown drew every tile, stair-stepped beside the
    # contours shown; the same terrain has nothing to overlay
    d.set_contours_overlay(s.phase_id())
    lyr = s.layer("contours:overlay")
    assert lyr is None or lyr.featureCount() == 0
    d.set_contours_overlay("")
    assert s.layer("contours:overlay") is None


def test_contour_labels_major_and_minor(session):  # noqa: F811
    """Fen 261201: Terrain's contour labels: the major (5'), the minor (1') too if asked. 0.36 (Fen 261208):
    "Lets do contour labels off by default as well"."""
    s = session
    d = _panel(s)
    d.refresh_ui()
    lyr = s.layer("contours:finished") or s.layer("contours:existing")
    major_labels, minor_labels = d.contour_rows["major"][2], d.contour_rows["minor"][2]  # (0.31: icons on the rows)
    assert lyr is not None and not lyr.labelsEnabled() and not major_labels.isChecked()  # (off until asked for)
    major_labels.setChecked(True)
    assert lyr.labelsEnabled() and major_labels.isChecked() and not minor_labels.isChecked()
    assert "round" in lyr.labeling().settings().fieldName  # (only the major)
    minor_labels.setChecked(True)
    assert " OR " in lyr.labeling().settings().fieldName  # (both)
    # 0.31 (Fen 261205): the major's interval is its row's number; its labels follow it
    d.contour_rows["major"][1].setValue(10.0)
    assert s.contours.contour_labels_major_every == 10.0 and '"ELEV" / 10.0' in lyr.labeling().settings().fieldName
    major_labels.setChecked(False)
    assert "NOT" in lyr.labeling().settings().fieldName
    minor_labels.setChecked(False)
    assert not lyr.labelsEnabled()


def test_slope_classes_have_swatches_and_eyes(session):  # noqa: F811
    """Fen 261201: the color column shows the color (double-click: a color picker), and each
    class has an eye."""
    from ridge_qgis.ridge_core import slope

    s = session
    d = _panel(s)
    d.refresh_ui()
    d.slope_box.setChecked(True)
    lst = d.lists["slope_breaks"]
    row = lst.tree.topLevelItem(1)
    assert row.background(5).color().name() == slope.breaks(s.project)[1][1] and row.text(5) == ""
    assert lst.provider.items()[1].shown is True
    lst.provider.set_colour("1", "#123456")
    assert slope.breaks(s.project)[1][1] == "#123456"
    lst.show_item("1", False)
    assert s.slope.slope_hidden() == {1}
    items = s.layer("terrain:slope").renderer().shader().rasterShaderFunction().colorRampItemList()
    assert items[1].color.alpha() == 0 and items[0].color.alpha() == 255
    lst.show_item("1", True)
    d.slope_box.setChecked(False)


def test_timeline_years_after_a_phase_and_the_season_typed_in(session):  # noqa: F811
    """Fen 261203: "over each slider, can there be a manual input. So for years, like an input for the
    years and then a pulldown for which phase its relative to. For season, just a data selector"."""
    from qgis.PyQt.QtCore import QDate

    s = session
    d = _panel(s)
    d.refresh_timeline()
    assert d.tl_after.count() == 2 and d.tl_after.itemText(1) == "after Proposed"
    d.tl_after.setCurrentIndex(1)
    d._timeline_typed(after=d.tl_after.currentData())
    d.tl_years.setValue(12.0)  # (typed: the slider and its text follow)
    v = s.timeline.timeline_view()
    assert v["after"] == d.tl_after.itemData(1) and abs(v["years"] - 12.0) < 0.1
    d.season_date.setDate(QDate(2001, 10, 20))
    assert s.timeline.timeline_view()["season_text"] == "Oct 20" and "Oct 20" in d.season_text.text()
