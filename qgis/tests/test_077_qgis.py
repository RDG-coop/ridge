"""0.77.0 in QGIS: Terrain Precision its own caret, its meshes, the lidar choice; the contour offset."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_terrain_precision_in_qgis(session):  # noqa: F811
    from qgis.gui import QgsCollapsibleGroupBox

    from ridge_qgis.ridge_core import contours, panel
    from ridge_qgis.ridge_core import terrain_display as td

    s = session
    d = _panel(s)
    d.refresh_ui()
    titles = [b.title() for b in d.findChildren(QgsCollapsibleGroupBox)]
    assert panel.LABELS["terrain_precision"] in titles  # (its own caret, 0.77.0)
    mesh = d.prec_widgets[("exact", "project", "mesh")]
    assert [mesh.itemData(i) for i in range(mesh.count())] == [k for k, _l in td.MODES]
    assert ("exact", "project", "smoothing") in d.prec_widgets  # (0.79.0: an amount for any mesh)
    assert d.lidar_combo.count() >= 1
    d.contour_snap_spin.setValue(0.02)
    assert contours.snap(s.project) == 0.02 and s.ifc_dirty
    d._precision("exact", "project", "mesh", "quality")
    assert td.precision(s.project)["exact"]["project"]["mesh"] == "quality"
