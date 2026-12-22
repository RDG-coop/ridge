"""0.92.0 in QGIS: Terrain Precision's Band beside the design; New Contours' baseline from the DEM."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_band_beside_the_design_in_terrain_precision(session):  # noqa: F811
    from ridge_qgis.ridge_core import baseline
    from ridge_qgis.ridge_core import terrain_display as td

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert s.precision.graded_band() == 15.0 * 0.3048 / s.project.length_unit.metres  # (a new project's: Fen 261217)
    assert d.graded_band_spin.value() == s.precision.graded_band()
    before = td.grading_key(s.project)
    d.graded_band_spin.setValue(5.0)
    assert s.precision.graded_band() == 5.0 and td.grading_key(s.project) != before
    d.graded_band_spin.setValue(0.0)
    assert s.precision.graded_band() == 0.0 and d.graded_band_spin.text() == "off"
    keys = [k for k, _l in s.contours.baseline_choices()]
    assert baseline.DEM in keys
