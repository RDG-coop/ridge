"""0.96.0 (Fen 261219) in QGIS: the Ridge caret's rows (Year and Season; Section, Work Area and Plan) and Geo › Water's
The whole site."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_top_rows_season_and_plan(session):  # noqa: F811
    """The season typed beside the Year moves the season everywhere; the Plan tick is Plans' own switch, both ways."""
    from ridge_qgis.ridge_core import plantlife

    s = session
    d = _panel(s)
    d.refresh_ui()
    d.top_season.setValue(plantlife.day_of_year("0120"))  # (0.97.0: a slider, half the row)
    assert s.timeline.season_day == plantlife.day_of_year("0120") and d.top_season_text.text().endswith("Jan 20")
    s.timeline.set_season_date(7, 4)
    d.refresh_timeline()
    assert d.top_season.value() == plantlife.day_of_year("0704")
    box = d.sections["plans"]
    assert not d.top_plan.isChecked() and not box.isChecked()
    d.top_plan.setChecked(True)
    assert box.isChecked() and d.plans_on()
    box.setChecked(False)
    assert not d.top_plan.isChecked()
    # Section, Work Area and Plan share one row; Year and Season the row above
    lay_with = [d.top_lay.itemAt(i).layout() for i in range(d.top_lay.count())]
    lay_with = [lay for lay in lay_with if lay is not None]

    def holder(w):
        return next(i for i, lay in enumerate(lay_with) if lay.indexOf(w) >= 0)

    assert holder(d.top_year) == holder(d.top_season)
    assert holder(d.top_section) == holder(d.top_work_area) == holder(d.top_plan) == holder(d.top_year) + 1


def test_the_whole_site_in_the_water_list(session):  # noqa: F811
    """0.97.0 (Fen 261219: "more like a pulldown for the whole site or drawn, and only drawn has a list"): Water from;
    the whole site's lines and button, the list hidden."""
    from ridge_qgis.ridge_core import water

    s = session
    d = _panel(s)
    d.refresh_ui()
    for k in water.ponds(s.project):
        water.remove(s.project, k["id"])
    d.refresh_water_show()
    assert d.water_show_combo.currentData() == "site"
    assert not d.water_site_btn.isHidden() and d.lists["ponds"].isHidden()
    d.work_out_site_water()  # (said, never an error, whatever the made-up site holds)
    assert s.water.water_site() is not None
    d.set_water_show("drawn")
    assert water.show(s.project) == "drawn" and d.water_site_btn.isHidden() and not d.lists["ponds"].isHidden()
    ident = s.kept_add("ponds", "pond_draw", __import__("shapely").Point(0, 0).buffer(30), "P")
    prov = d.lists["ponds"].provider
    assert [it.shown for it in prov.items()] == [True]
    prov.set_shown(ident, False)
    assert s.item_hidden("ponds", ident) and [it.shown for it in prov.items()] == [False]
    assert prov.remove(ident) is not False and prov.items() == []
