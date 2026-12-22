"""0.87.0 in QGIS: the Graded ground tolerance, a field in Terrain Precision."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_graded_ground_tolerance_in_qgis(session):  # noqa: F811
    s = session
    d = _panel(s)
    d._show_precision()
    spin = d.graded_tolerance_spin
    assert spin.value() == 0.0 and spin.specialValueText() == "as the project area"
    spin.setValue(0.05)
    assert abs(s.precision.graded_tolerance() - 0.05) < 1e-9
    s.save()
    d.refresh_ui()
    d._show_precision()
    assert abs(d.graded_tolerance_spin.value() - 0.05) < 1e-9
    d.graded_tolerance_spin.setValue(0.0)
    assert s.precision.graded_tolerance() == 0.0
    # 0.87.0: a new project's zones are Quality TIN, never a grid (this one was made as a new project)
    prec = s.precision.terrain_precision()
    assert {z["mesh"] for mode in prec.values() for z in mode.values()} == {"quality"}
