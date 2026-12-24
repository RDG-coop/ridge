"""0.99.0 (Fen 261220) in QGIS."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_bin_removes_a_point_cloud_qgis_could_not_open(session, monkeypatch, tmp_path):  # noqa: F811
    """Fen 261220: "When I have a point cloud in the list and hit the bucket to delete, it doesnt delete". A
    cloud with no layer (its file gone, or one QGIS couldn't open) was left in the list, and nothing was said."""
    from qgis.PyQt.QtWidgets import QMessageBox

    from ridge_qgis.ridge_core import pointclouds as pcs

    s = session
    oe, on, oh = s.project.origin
    path = tmp_path / "gone.laz"
    path.write_bytes(b"")
    hdr = {"version": "1.4", "point_format": 3, "point_count": 10, "scale": (0.01,) * 3, "offset": (0,) * 3,
           "mins": (oe, on, oh), "maxs": (oe + 10, on + 10, oh + 5), "wkt": None, "epsg": s.project.epsg,
           "copc": False, "has_rgb": False, "size_bytes": 0}  # fmt: skip
    monkeypatch.setattr(pcs, "read_header", lambda p: hdr)
    el = pcs.register(s.project, path, "2026-12-20", "", "", sid=s.sid, name="Scan")
    path.unlink()
    s.load_layers()
    assert s.layer(f"survey:{el.GlobalId}") is None
    d = _panel(s)
    prov = d.lists["point_clouds"].provider
    assert [it.id for it in prov.items()] == [el.GlobalId]
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)  # fmt: skip
    prov.remove(el.GlobalId)
    assert asked and "Scan" in asked[0]
    assert prov.items() == [] and not pcs.point_clouds(s.project, s.sid)


def test_crop_project_and_the_area_for_ridge_points(session, monkeypatch, tmp_path):  # noqa: F811
    """0.100.0 (Fen 261220): Crop project: a rectangle from its centre on the map, a new file, the cropped project
    written there (this one as it is); and Ridge Points' Boundary from the project area, a GeoPackage QGIS opens."""
    from qgis.core import QgsVectorLayer
    from qgis.PyQt.QtWidgets import QFileDialog

    from ridge_qgis import rect_tool
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    d = _panel(s)
    s.ifc_dirty = True  # (changes not saved: the cropped one isn't opened over them)
    oe, on = s.project.to_map_xy(0.0, 0.0)
    drawn = []
    monkeypatch.setattr(rect_tool.CentredRectTool, "start", classmethod(lambda cls, dock, done: drawn.append(done)))
    d.crop_project()
    out = tmp_path / "cropped.ifc"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    from ridge_qgis.ridge_core import dimensions as dims

    dim = dims.DimInput(dims.CENTRED)
    dim.cursor = (oe, on)
    dim.click()
    dim.cursor = (oe + 40.0, on + 30.0)
    assert dim.click()
    corners = dim.finished_points()
    assert abs(corners[2][0] - corners[0][0] - 80.0) < 1e-6 and abs(corners[2][1] - corners[0][1] - 60.0) < 1e-6
    drawn[0](corners)
    assert out.exists() and RidgeProject.open(out).path == out
    area = tmp_path / "area.gpkg"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(area), "")))
    d.export_scan_area()
    lyr = QgsVectorLayer(f"{area}|layername=area", "area", "ogr")
    assert lyr.isValid() and lyr.featureCount() == 1 and lyr.crs().authid() == f"EPSG:{s.project.epsg}"
