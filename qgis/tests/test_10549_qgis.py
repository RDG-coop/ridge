"""0.105.49 in QGIS (Fen 261224): areas of a point cloud hidden by outlines kept with it."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_point_clouds_hidden_areas_are_left_out_of_the_copy_qgis_draws(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261224: "Could there also be an option under point clouds to add polygon(s) that hide areas of the point
    cloud?" The picked cloud's options have Hide an area (drawn on the map, or the selected polygon) and, once one
    is hidden, Show the last / all again. QGIS draws a copy of the scan without the points inside them, made by
    PDAL once for each set of hidden areas; with none hidden it draws the scan itself. The scan is never changed."""
    import numpy as np
    import shapely
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

    from ridge_qgis import pdal
    from ridge_qgis.ridge_core import pointclouds

    s = session
    d = _panel(s)
    d.refresh_ui()
    p = s.project
    # a scan registered with the project (its header is all that is read here)
    import laspy

    scan = tmp_path / "scan.las"
    las = laspy.LasData(laspy.LasHeader(point_format=3, version="1.4"))
    las.x, las.y, las.z = np.array([0.0, 10.0]), np.array([0.0, 10.0]), np.array([1.0, 1.0])
    las.write(str(scan))
    el = pointclouds.register(p, str(scan), name="Scan")
    guid = el.GlobalId
    ran = []

    class Tools:
        def run(self, pipe, label=""):
            ran.append(pipe)
            out = next(st["filename"] for st in pipe if isinstance(st, dict) and st.get("type") == "writers.copc")
            open(out, "wb").write(b"copy")
            return 0

    monkeypatch.setattr(pdal, "tools", lambda log=None: Tools())
    prov = d.lists["point_clouds"].provider
    assert [a for a, _l in prov.options(guid).buttons] == ["cloud_hide_draw", "cloud_hide_selected"]
    assert s._cleared(scan, el) == scan and not ran  # (nothing cleared, nothing hidden: the scan itself)
    # drawn on the map: its corners in the map's coordinates
    corners = [p.to_map_xy(x, y) for x, y in ((-2, -2), (2, -2), (2, 2), (-2, 2))]
    assert "1 area" in prov.hide_corners(guid, corners)
    (area,) = pointclouds.hidden_areas(el)
    assert abs(area.area - 16.0) < 1e-3 and s.ifc_dirty
    first = s._cleared(scan, el)
    assert first != scan and first.exists() and len(ran) >= 1
    pipe = ran[-1]
    assert any(st.get("dimension") == "HiddenByHand" for st in pipe if isinstance(st, dict))
    n = len(ran)
    assert s._cleared(scan, el) == first and len(ran) == n  # (made once for these areas)
    # the selected polygon, in any layer
    lyr = QgsVectorLayer(f"Polygon?crs=EPSG:{p.epsg}", "mine", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(p.geom_to_map(shapely.box(8, 8, 12, 12)).wkt))
    lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    lyr.selectAll()

    class Iface:
        def activeLayer(self):
            return lyr

    monkeypatch.setattr(d, "iface", Iface(), raising=False)
    assert "2 areas" in prov.action(guid, "cloud_hide_selected")
    second = s._cleared(scan, el)
    assert second not in (scan, first) and len(pointclouds.hidden_areas(el)) == 2
    acts = [a for a, _l in prov.options(guid).buttons]
    assert acts == ["cloud_hide_draw", "cloud_hide_selected", "cloud_show_last", "cloud_show_all"]
    # the last shown again: the first copy is the one drawn again (not made twice); all: the scan itself
    n = len(ran)
    assert "1 still hidden" in prov.action(guid, "cloud_show_last")
    assert s._cleared(scan, el) == first and len(ran) == n
    assert "All of it shown again" in prov.action(guid, "cloud_show_all")
    assert s._cleared(scan, el) == scan and scan.read_bytes()[:4] == b"LASF"
    assert prov.action(guid, "cloud_show_all") is None  # (none hidden: said, nothing changed)
