"""0.105.56 (Fen 261224): a point cloud's hidden areas as a list: each a row, removed and reshaped one by one."""

import pytest
import shapely
from test_10549 import _cloud
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import panel, pointclouds, states
from ridge_core.hostsession import HostSession


def test_a_point_clouds_hidden_areas_are_rows_removed_and_reshaped_one_by_one(flat, tmp_path):  # noqa: F811
    """Fen 261224: "For point clouds, can you expand the hide features. Can this be under a carrot menu 'Hide
    Areas', and have this be a list with our standard list functions that you can add and subtract items from
    either by drawing, or by selecting a polygon. And they should be editable." The cloud's options have the list
    under them; each area is a row with its size; one is removed, or takes another outline, and the rest are as
    they were."""
    p = flat
    s = HostSession()
    s.project, s.sid = p, states.BASE
    el = _cloud(p, tmp_path)
    guid = el.GlobalId
    v = s.plants.point_cloud_options(guid)
    assert v.sublist == "cloud_hidden" and panel.LABELS["cloud_hidden"] == "Hide Areas"
    assert panel.LIST_TOOLS["cloud_hidden"]["add"] and "cloud_hidden" in panel.EDIT_LISTS
    assert s.plants.cloud_hidden_items(guid) == []
    for box in ((0, 0, 4, 4), (10, 10, 13, 13), (20, 0, 22, 5)):
        s.plants.hide_cloud_area(guid, shapely.box(*box))
    rows = s.plants.cloud_hidden_items(guid)
    assert [(r.id, r.name) for r in rows] == [(f"{guid}:{k}", f"Area {k + 1}") for k in range(3)]
    assert all(r.info for r in rows) and rows[0].info != rows[2].info  # (how large each is)
    assert s.plants.cloud_hidden_outline(f"{guid}:1").bounds == (10.0, 10.0, 13.0, 13.0)
    assert s.plants.cloud_hidden_outline(f"{guid}:7") is None and s.plants.cloud_hidden_outline("nothing") is None
    # one reshaped: that one alone
    s.ifc_dirty = False
    assert s.plants.reshape_cloud_hidden(f"{guid}:1", shapely.box(30, 30, 36, 36)) and s.ifc_dirty
    assert not s.plants.reshape_cloud_hidden(f"{guid}:1", shapely.box(30, 30, 36, 36))  # (as it is: nothing)
    assert [q.bounds[0] for q in pointclouds.hidden_areas(el)] == [0.0, 30.0, 20.0]
    with pytest.raises(ValueError, match="no size"):
        s.plants.reshape_cloud_hidden(f"{guid}:1", shapely.LineString([(0, 0), (1, 1)]))
    # one removed: shown again, the others as they were (and numbered again)
    assert "2 still hidden" in s.plants.remove_cloud_hidden(f"{guid}:0")
    assert [q.bounds[0] for q in pointclouds.hidden_areas(el)] == [30.0, 20.0]
    assert [r.name for r in s.plants.cloud_hidden_items(guid)] == ["Area 1", "Area 2"]
    with pytest.raises(ValueError, match="not there"):
        s.plants.remove_cloud_hidden(f"{guid}:5")
    s.plants.remove_cloud_hidden(f"{guid}:1")
    assert "none hidden" in s.plants.remove_cloud_hidden(f"{guid}:0") and pointclouds.hidden_areas(el) == []
