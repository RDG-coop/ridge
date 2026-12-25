"""0.105.56 in QGIS (Fen 261224): a point cloud's hidden areas as a list, and edited in their own layer."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_point_clouds_hidden_areas_are_a_list_and_are_edited_in_their_layer(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261224: "For point clouds, can you expand the hide features. Can this be under a carrot menu 'Hide
    Areas', and have this be a list with our standard list functions that you can add and subtract items from
    either by drawing, or by selecting a polygon. And they should be editable." Each hidden area is a row under
    the cloud's options; its bin shows it again; its outline is a feature of the Hidden areas layer: reshaped
    there it is the area's outline, deleted there the area is shown again, and a polygon drawn there hides one
    more."""
    import laspy
    import numpy as np
    from qgis.core import QgsFeature, QgsGeometry

    from ridge_qgis import pdal
    from ridge_qgis.ridge_core import panel, pointclouds

    s = session
    d = _panel(s)
    p = s.project
    scan = tmp_path / "scan.las"
    las = laspy.LasData(laspy.LasHeader(point_format=3, version="1.4"))
    las.x, las.y, las.z = np.array([0.0, 10.0]), np.array([0.0, 10.0]), np.array([1.0, 1.0])
    las.write(str(scan))
    el = pointclouds.register(p, str(scan), name="Scan")
    guid = el.GlobalId

    class Tools:
        def run(self, pipe, label=""):
            out = next(st["filename"] for st in pipe if isinstance(st, dict) and st.get("type") == "writers.copc")
            open(out, "wb").write(b"copy")
            return 0

    monkeypatch.setattr(pdal, "tools", lambda log=None: Tools())
    prov = d.lists["point_clouds"].provider
    assert prov.options(guid).sublist == "cloud_hidden" and "cloud_hidden" in panel.EDIT_LISTS
    sub = prov.sublist(guid, "cloud_hidden")
    assert sub.items() == [] and s.layer("cloud_hidden") is None  # (none hidden: no rows, no layer)

    def corners(x0, y0, x1, y1):
        return [p.to_map_xy(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]

    prov.hide_corners(guid, corners(-2, -2, 2, 2))
    prov.hide_corners(guid, corners(6, 6, 9, 9))
    rows = sub.items()
    assert [(r.id, r.name) for r in rows] == [(f"{guid}:0", "Area 1"), (f"{guid}:1", "Area 2")]
    assert all(r.info for r in rows)  # (how large each is)
    lyr = s.layer("cloud_hidden")
    assert lyr is not None and not lyr.readOnly() and lyr.featureCount() == 2
    # 0.105.57 (Fen 261224: "should default to not visibile in QGIS layers, and should only be made visible if
    # editing"): out of sight until its Edit is pressed; hidden again once Refresh has taken the edits
    from qgis.core import QgsProject

    from ridge_qgis import panel_qt

    def seen():
        return QgsProject.instance().layerTreeRoot().findLayer(s.layer("cloud_hidden").id()).itemVisibilityChecked()

    assert not seen()
    assert panel_qt.edit_feature(s, ("cloud_hidden",), f"{guid}:1") is lyr and lyr.isEditable() and seen()
    # reshaped in its layer: that area's outline, at Refresh
    f = next(q for q in lyr.getFeatures() if q["ridge_guid"] == f"{guid}:1")
    g = f.geometry()
    g.translate(20.0, 0.0)
    lyr.changeGeometry(f.id(), g)
    s.refresh()
    assert not seen()  # (its edits taken: out of sight again)
    a, b = pointclouds.hidden_areas(el)
    assert [round(v, 3) for v in a.bounds] == [-2.0, -2.0, 2.0, 2.0]  # (the other as it was)
    assert round(b.bounds[0], 3) == 26.0 and round(b.area, 3) == 9.0
    # a polygon drawn in the layer: one more area of the picked cloud
    prov.picked([guid])
    lyr = s.layer("cloud_hidden")
    lyr.startEditing()
    new = QgsFeature(lyr.fields())
    new.setGeometry(QgsGeometry.fromWkt(p.geom_to_map(__import__("shapely").box(40, 40, 44, 44)).wkt))
    lyr.addFeature(new)
    s.refresh()
    assert len(pointclouds.hidden_areas(el)) == 3 and [r.name for r in sub.items()] == ["Area 1", "Area 2", "Area 3"]
    # deleted in the layer: shown again; the rest keep their outlines
    lyr = s.layer("cloud_hidden")
    lyr.startEditing()
    lyr.deleteFeature(next(q.id() for q in lyr.getFeatures() if q["ridge_guid"] == f"{guid}:0"))
    s.refresh()
    left = pointclouds.hidden_areas(el)
    assert len(left) == 2 and round(left[0].bounds[0], 3) == 26.0 and round(left[1].bounds[0], 3) == 40.0
    # the list's bin: that one shown again
    monkeypatch.setattr(d, "result", lambda *a: None)
    sub.remove(f"{guid}:0")
    assert len(pointclouds.hidden_areas(el)) == 1 and s.layer("cloud_hidden").featureCount() == 1
    assert not any(any(v) for v in s.pending_edits().values())
