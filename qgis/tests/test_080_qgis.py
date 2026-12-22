"""0.80.0 in QGIS (Fen 261216): TIN Outside Area and TIN On Sides: their lists, their layers, their edits."""

import numpy as np
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_spots_on_a_designs_sides_have_their_layers_and_list(session):  # noqa: F811
    from ridge_qgis.ridge_core import areatin, grading
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0]) + 4.0
    el = grading.add_area(p, shapely.box(cx - 20, cy - 20, cx + 20, cy + 20), z, sid=s.sid, name="Mound")
    s.refresh()
    guid = el.GlobalId
    s.add_area_inside(guid, "spot", [[cx + 27.0, cy]], 1.5, "sides")
    s.load_layers()
    lyr = s.layer(f"sides:{guid}:spot")
    assert lyr is not None and lyr.featureCount() == 1
    assert s.layer(f"inside:{guid}:spot") is None  # (nothing inside)
    d = _panel(s)
    sub = d.lists["operations"].provider.sublist(guid, "sides_list")
    assert [it.info for it in sub.items()] and "+1.50" in sub.items()[0].info
    # a second one drawn in the layer: written on Refresh, on its sides
    lyr.startEditing()
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY

    f = QgsFeature(lyr.fields())
    x, y = p.to_map_xy(cx - 27.0, cy)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    f["above"] = "0.5"
    lyr.addFeature(f)
    s.refresh()
    assert len(areatin.inputs(p, el, s.sid, "sides")) == 2 and not areatin.inputs(p, el, s.sid)
