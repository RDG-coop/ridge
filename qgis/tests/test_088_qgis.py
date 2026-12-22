"""0.88.0 in QGIS: Baseline contours, in New Contours; the DXF's existing contours are the survey's own lines."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_baseline_contours_in_qgis(session):  # noqa: F811
    from ridge_qgis.ridge_core import baseline, tin

    s = session
    op = tin.add_operation(s.project, "Survey contours", sid=s.sid)
    for k in range(4):
        tin.add_break(s.project, op, [[0.0, 10.0 * k, 5.0 + k], [40.0, 10.0 * k + 1.0, 5.0 + k]], sid=s.sid)
    d = _panel(s)
    d.refresh_new_contours()
    combo = d.nc_base
    # (0.92.0: the DEM's own contours offered too)
    assert [combo.itemData(i) for i in range(combo.count())] == ["", baseline.DEM, baseline.TIN + op.GlobalId]
    assert combo.currentData() == ""
    combo.setCurrentIndex(2)
    combo.activated.emit(2)
    assert s.contours.baseline_contours() == baseline.TIN + op.GlobalId
    d.refresh_new_contours()
    assert d.nc_base.currentData() == baseline.TIN + op.GlobalId
    d.nc_base.setCurrentIndex(0)
    d.nc_base.activated.emit(0)
    assert s.contours.baseline_contours() == ""
