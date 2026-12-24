"""0.105.43 in QGIS (Fen 261223): a solar clearing's Measure: Hours of sun (the default) or Solar access."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_solar_clearings_measure_is_a_pulldown_and_shows_its_own_fields(session):  # noqa: F811
    """Fen 261223: "a pull down before the options with the way it's done now, and then also your alternative
    versions ... the options as they exist now are available by default". In the clearing's form: Measure, then the
    hours' fields (the default) or the energy's; worked out at Refresh, its lines in percent."""
    import shapely
    from qgis.PyQt.QtWidgets import QComboBox, QLabel

    from ridge_qgis.ridge_core import clearing, solarclearing

    s = session
    p = s.project
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Panels")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    d = _panel(s)
    d.refresh_ui()
    d.lists["clearing"].select_id(guid)

    def labels():
        return [w.text() for w in d.findChildren(QLabel) if not w.isHidden() and w.text()]

    def pulldowns():
        return [[c.itemText(i) for i in range(c.count())] for c in d.findChildren(QComboBox)]

    assert ["Hours of sun", "Solar access (the sun's energy)"] in pulldowns()
    assert clearing.measure_of(p.model.by_guid(guid)) == "hours"
    s.kept_set_option("clearing", guid, "Measure", "access")
    s.kept_set_option("clearing", guid, "AccessSurface", "flat")
    d.refresh_ui()
    d.lists["clearing"].select_id(guid)
    assert [
        "Clear sky",
        "The site's weather (NASA POWER)",
        "The site's typical year (NREL; needs a key)",
    ] in pulldowns()
    assert any("Solar access wanted" in t for t in labels())
    s.refresh()
    el = p.model.by_guid(guid)
    assert solarclearing.said_measure(el) == "access"
    assert solarclearing.lines(p, el)[0].startswith("Solar access")
