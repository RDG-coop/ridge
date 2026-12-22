"""0.103.0 (Fen 261220) in QGIS: Geo › Wind, its studies as the standard list; a study run by OpenFOAM as a QGIS task
(when it is installed) and its heat map drawn as the Wind layer."""

import time

import pytest
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_wind_studies_list_and_a_study_run(session, tmp_path):  # noqa: F811
    from qgis.core import QgsApplication

    from ridge_qgis import wind_qgis
    from ridge_qgis.ridge_core import windfoam, windstudy
    from ridge_qgis.ridge_core.wind_sample import STATIONS, hourly

    s = session
    s.project.path = tmp_path / "Wind.ifc"
    s.project.save(s.project.path)
    s.project.site_latlon = lambda: (42.35, -71.0)
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["wind"].title() == "Wind" and "wind_studies" in d.lists
    ident = s.kept_add("wind_studies", "wind_winter")
    lst = d.lists["wind_studies"]
    lst.refresh()
    assert [it.id for it in lst.provider.items()] == [ident]
    s.wind.find_stations(fetch=lambda *_a: STATIONS)
    lst.provider.set_option(ident, "FirstYear", 2024)
    lst.provider.set_option(ident, "LastYear", 2024)
    lst.provider.set_option(ident, "Directions", "270")
    s.wind.read_record(fetch=lambda *_a: hourly())
    assert windstudy.study(s.project, ident)["Directions"] == "270"
    if windfoam.find() is None:
        pytest.skip("OpenFOAM isn't installed here")
    windfoam.DETAIL["draft"] = (8.0, 1, 2, 60)
    try:
        lst.provider.action(ident, "wind_run")
        t0 = time.time()
        while wind_qgis.running() and time.time() - t0 < 600:
            QgsApplication.processEvents()
            time.sleep(0.2)
        for _ in range(20):
            QgsApplication.processEvents()
    finally:
        windfoam.DETAIL["draft"] = (6.0, 1, 2, 300)
    assert s.wind.result(ident) is not None
    lyr = s.layer("wind")
    assert lyr is not None and lyr.featureCount() == len(s.wind.result(ident).points)
    lst.provider.set_shown(ident, False)
    assert s.layer("wind") is None or s.layer("wind").featureCount() == 0
