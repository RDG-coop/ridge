"""0.78.0 in QGIS: Hardscape's Faces and Panel tolerance."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_hardscape_faces_in_qgis(session):  # noqa: F811
    from ridge_qgis.ridge_core import hardscape

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.faces_combo.currentData() == "ngons"
    d.faces_combo.setCurrentIndex(d.faces_combo.findData("triangles"))
    d._hardscape_setting("faces")
    assert hardscape.faces_mode(s.project) == "triangles"
    d.panel_tol_spin.setValue(0.5)
    assert abs(hardscape.panel_tolerance_in(s.project) - 0.5) < 1e-9 and s.ifc_dirty
