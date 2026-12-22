"""0.61.0 in QGIS."""

from unittest import mock

import numpy as np
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def _area(s):
    from ridge_qgis.ridge_core import grading
    from ridge_qgis.ridge_core.sampling import GradeSampler

    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    el = grading.add_area(p, shapely.box(cx - 20, cy - 20, cx + 20, cy + 20), z, sid=s.sid)
    s.refresh()
    s.load_layers()
    return el.GlobalId


def test_add_a_spot_and_draw_a_break_line_go_straight_into_drawing(session):  # noqa: F811
    """0.61.0 (Fen 261214: "Spots and break lines inside area didnt allow me to draw ... in QGIS it changes the layer in
    the Layers to Hardscape, but nothing is editable"): the Area's Add a spot and Draw a break line each make its
    Inside layer the current one (last: nothing the panel redraws puts another back), editing, with QGIS's add tool
    started."""
    s = session
    guid = _area(s)
    d = _panel(s)
    d.iface = mock.MagicMock()
    for action, part in (("area_spot", "spot"), ("area_break", "break")):
        d.iface.reset_mock()
        d.lists["operations"].provider.action(guid, action)
        lyr = s.layer(f"inside:{guid}:{part}")
        assert lyr is not None and lyr.isEditable()
        d.iface.setActiveLayer.assert_called_with(lyr)
        assert d.iface.layerTreeView().setCurrentLayer.call_args_list[-1] == mock.call(lyr)
        d.iface.actionAddFeature().trigger.assert_called()
        lyr.rollBack()


def test_the_areas_buttons_are_add_a_spot_and_draw_a_break_line(session):  # noqa: F811
    """0.61.0: the one "Spots and break lines inside" button is two, each its own drawing."""
    from ridge_qgis.ridge_core import kinds, states

    s = session
    guid = _area(s)
    el = s.project.model.by_guid(guid)
    v = type("V", (), {"fields": [], "lines": [], "buttons": [], "sublist": None})()
    kinds.REGISTRY.operation(el).options(s.project, el, states.BASE, v)
    keys = [k for k, _label in v.buttons]
    # (0.68.0, Fen 261215: in a list of their own under the Area, its + adding a spot or drawing a break line)
    assert v.sublist == "inside_list" and "area_inside" not in keys and "area_spot" not in keys


def test_vertex_labels_of_the_picked_area_in_qgis(session):  # noqa: F811
    """0.61.0 (Fen 261214: "I dont see vertex labels on areas in QGIS, I do in blender"): picking an Area in the
    Operations list labels its vertices (number and height) in a Vertex labels layer, shown with Station Labels on,
    as in Blender; picking nothing leaves it empty."""
    from ridge_qgis.ridge_core import grading

    s = session
    guid = _area(s)
    d = _panel(s)
    s.alignments.set_station_labels(True)
    d.lists["operations"].provider.select(guid)
    lyr = s.layer("vertex_labels")
    assert lyr is not None and lyr.readOnly()
    feats = list(lyr.getFeatures())
    assert sorted(f["id"] for f in feats) == ["V1", "V2", "V3", "V4"]
    z = float(grading.params(s.project.model.by_guid(guid))["Elevation"]) + s.project.origin[2]
    assert all(f["label"].endswith(f"{z:,.2f}") for f in feats)
    from qgis.core import QgsProject

    assert QgsProject.instance().layerTreeRoot().findLayer(lyr.id()).isVisible()
    s.picked_operation = None
    s.load_vertex_labels()
    assert lyr.featureCount() == 0


def test_contours_are_drawn_above_the_hardscape(session):  # noqa: F811
    """0.61.0 (Fen 261214: "I want the contours to show above hardscape"): in the map's drawing order the contours
    come before (above) the hardscape, under the grading lines."""
    from qgis.core import QgsProject

    from ridge_qgis.ridge_core import hardscape, states

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    hardscape.add(p, "Area", "Patio", "", [(cx, cy), (cx + 20, cy), (cx + 20, cy + 20), (cx, cy + 20)], states.BASE)
    s.refresh()
    s.load_layers()
    order = [lyr.id() for lyr in QgsProject.instance().layerTreeRoot().customLayerOrder()]
    contours, hard = s.layer("contours:finished"), s.layer("hardscape")
    assert contours is not None and hard is not None
    assert order.index(contours.id()) < order.index(hard.id())
    linears = s.layer("linears")
    if linears is not None:
        assert order.index(linears.id()) < order.index(contours.id())
    # 0.82.0 (Fen 261217: "in QGIS also entourage and objects should always be drawn over hardscape too"): every other
    # layer of Ridge's over the paving, but the terrain (and context kept beneath the design)
    from ridge_qgis.layers import ROLE

    roles = {i: str(QgsProject.instance().mapLayer(i).customProperty(ROLE) or "") for i in order}
    for i in order[: order.index(hard.id())]:
        assert not roles[i].startswith("terrain:") or roles[i] == "terrain:new_contours", roles[i]
    for i in order[order.index(hard.id()) + 1 :]:
        assert not roles[i] or roles[i].startswith(("terrain:", "context:", "cad:")) or roles[i] in s.PAVING, roles[i]
