"""0.105.49 (Fen 261224): areas of a point cloud hidden by outlines kept with it."""

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, panel, phases, pointclouds, profile, states
from ridge_core.hostsession import HostSession


def _cloud(p, tmp_path):
    import laspy

    path = tmp_path / "scan.las"
    h = laspy.LasHeader(point_format=3, version="1.4")
    las = laspy.LasData(h)
    las.x, las.y, las.z = np.array([0.0, 10.0, 20.0]), np.array([0.0, 10.0, 20.0]), np.array([1.0, 1.0, 1.0])
    las.write(str(path))
    return pointclouds.register(p, str(path), name="Scan")


def test_areas_of_a_point_cloud_are_hidden_by_outlines_kept_with_it(flat, tmp_path):  # noqa: F811
    """Fen 261224: "Could there also be an option under point clouds to add polygon(s) that hide areas of the point
    cloud?" Each outline is kept with the cloud; its points inside one are not drawn (`near`, as the buildings' and
    plants' culls are); the last, or all, can be shown again; QGIS's copy made by PDAL leaves them out too."""
    p = flat
    s = HostSession()
    s.project, s.sid = p, states.BASE
    el = _cloud(p, tmp_path)
    guid = el.GlobalId
    assert pointclouds.hidden_areas(el) == [] and pointclouds.hidden_key(el) == ""
    v = s.plants.point_cloud_options(guid)
    assert [a for a, _l in v.buttons] == ["cloud_hide_draw", "cloud_hide_selected"]
    assert all(panel.LABELS[a] and panel.TIPS[a] for a in panel.CLOUD_HIDE_ACTIONS)
    with pytest.raises(ValueError):
        s.plants.hide_cloud_area(guid, shapely.LineString([(0, 0), (5, 5)]))  # (no size)
    with pytest.raises(ValueError):
        s.plants.show_cloud_areas(guid)  # (none hidden)
    s.ifc_dirty = False
    assert "1 area" in s.plants.hide_cloud_area(guid, shapely.box(-2, -2, 2, 2)) and s.ifc_dirty
    k1 = pointclouds.hidden_key(el)
    assert "2 areas" in s.plants.hide_cloud_area(guid, shapely.box(8, 8, 12, 12))
    areas = pointclouds.hidden_areas(el)
    assert len(areas) == 2 and k1 and pointclouds.hidden_key(el) != k1
    # which points are hidden: the first two, not the third
    xy = np.array([[0.0, 0.0], [10.0, 10.0], [20.0, 20.0]])
    assert pointclouds.near(xy, areas).tolist() == [True, True, False]
    v = s.plants.point_cloud_options(guid)
    assert [a for a, _l in v.buttons] == list(panel.CLOUD_HIDE_ACTIONS)
    assert any(line.startswith("Hidden: 2 areas") for line in v.lines)
    # QGIS's copy: a PDAL pipeline with nothing cleared but the hidden areas
    pid = phases.phase_of_state(p, s.sid)
    assert clearing.pdal_pipeline(p, pid, "scan.las", "out.copc.laz", tmp_path) is None
    pipe = clearing.pdal_pipeline(p, pid, "scan.las", "out.copc.laz", tmp_path, hidden=areas)
    assert any(st.get("dimension") == "HiddenByHand" for st in pipe if isinstance(st, dict))
    (expr,) = [st["expression"] for st in pipe if isinstance(st, dict) and st.get("type") == "filters.expression"]
    assert expr == "!((HiddenByHand == 1))"
    (overlay,) = [st for st in pipe if isinstance(st, dict) and st.get("type") == "filters.overlay"]
    import json

    gj = json.loads(open(overlay["datasource"], encoding="utf-8").read())
    assert len(gj["features"]) == 2
    # the last shown again, then all
    assert "1 still hidden" in s.plants.show_cloud_areas(guid, every=False)
    assert pointclouds.near(xy, pointclouds.hidden_areas(el)).tolist() == [True, False, False]
    assert "All of it shown again" in s.plants.show_cloud_areas(guid)
    assert pointclouds.hidden_areas(el) == [] and pointclouds.hidden_key(el) == ""
    assert any(q.name == "Hidden" for ps in profile.PSETS for q in ps.props if ps.name == "Ridge_PointCloudView")
