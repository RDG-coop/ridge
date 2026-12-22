"""0.70.0 in QGIS."""

import numpy as np
import shapely  # noqa: F401
from qgis.PyQt.QtCore import Qt
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_an_analysis_area_stays_hidden_while_cut_and_fill_by_elevation_is_off(session):  # noqa: F811
    """Fen 261215 (0.67): "Even when terrain analysis is fully turned off, the Cut and Fill by elevation boundary and
    blue line still show - they should not". An analysis's area and baseline are hidden while its switch is off,
    after the layers are loaded again too."""
    import shapely

    from ridge_qgis.analysis_layers import AnalysisLayers
    from ridge_qgis.ridge_core.analysis import AnalysisDefinition

    s = session
    d = _panel(s)
    guid = s.analyses.add_analysis("Floodplain storage", shapely.box(-50, -50, 50, 50))
    d.set_analyses_on(False)
    s.load_layers()
    g = AnalysisLayers(s, AnalysisDefinition.get(s.project, guid)).find_group()
    assert g is not None and not g.isVisible()
    d.set_analyses_on(True)
    assert g.isVisible()


def test_rail_preview_station_labels_and_limit_of_grading_start_off_and_are_kept(session):  # noqa: F811
    """Fen 261215: "the limit of grading overlay seems to come on automatically, prefer it to default to off, or what
    it was last saved as. As for rail preview and station labels"."""
    from qgis.core import QgsProject

    s = session
    prj = QgsProject.instance()
    for k in ("rail_preview", "station_labels", "grading_limit"):
        prj.removeEntry("ridge", f"overlay/{k}")
    s.rails.set_rail_preview("off")
    s.alignments.set_station_labels(False)
    s.rails.set_grading_limit(False)
    d = _panel(s)
    d.restore_overlays()
    assert not s.rails.rail_preview_on and not s.station_labels_on and not s.rails.grading_limit_on
    for k in ("rail_preview", "station_labels", "grading_limit"):  # a project saved with them on
        prj.writeEntryBool("ridge", f"overlay/{k}", True)
    d.restore_overlays()
    assert s.rails.rail_preview_on and s.station_labels_on and s.rails.grading_limit_on
    d.set_rail_preview("precise")  # turned off: kept so
    assert not prj.readBoolEntry("ridge", "overlay/rail_preview", True)[0]
    for k in ("rail_preview", "station_labels", "grading_limit"):
        prj.removeEntry("ridge", f"overlay/{k}")


def test_several_of_an_areas_spots_selected_and_removed_together(session):  # noqa: F811
    """Fen 261215: "Would be great to have multiple line select in the list of inside area tins, always in lists
    multiselect": the Area's Inside list takes Shift/Ctrl-click like every list, and its bin removes them all."""
    from qgis.PyQt.QtWidgets import QAbstractItemView
    from test_061_qgis import _area

    from ridge_qgis import panel_qt
    from ridge_qgis.dock import _InsideList
    from ridge_qgis.panel_qt import RidgeList
    from ridge_qgis.ridge_core import areatin

    s = session
    guid = _area(s)
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    ids = [s.add_area_inside(guid, "spot", [[cx + dx, cy]], 1.0) for dx in (-5.0, 0.0, 5.0)]
    d = _panel(s)
    lst = RidgeList(_InsideList(d, guid, None), checks=False, move=False, key="inside_list")
    lst.refresh()
    assert lst.tree.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
    for k in range(lst.tree.topLevelItemCount()):
        row = lst.tree.topLevelItem(k)
        row.setSelected(row.data(1, Qt.ItemDataRole.UserRole) in ids[:2])
    assert sorted(lst.selected_ids()) == sorted(ids[:2])
    panel_qt._CONFIRMED[0] = True
    old = panel_qt.ask
    panel_qt.ask = lambda *_a, **_k: True
    try:
        lst._remove()
    finally:
        panel_qt.ask = old
        panel_qt._CONFIRMED[0] = False
    left = [e.GlobalId for e in areatin.inputs(s.project, s.project.model.by_guid(guid), s.sid)]
    assert left == [ids[2]]


def test_paving_panel_lines_are_drawn_over_the_paving(session):  # noqa: F811
    """Fen 261215: "I am not seeing the seam lines in either QGIS or Blender". The panel lines' layer went in at the
    bottom of the Hardscape group, under the paving's fill; it is over it, and one an older Ridge put under it is
    moved over it."""
    from qgis.core import QgsProject
    from test_067_qgis import test_paving_panel_lines_in_plan_with_their_own_switch as made

    from ridge_qgis.ridge_core import hardscape

    s = session
    made(s)
    hs = next(e for e in hardscape.elements(s.project, s.sid) if e.Name == "Ramp paving")
    s.hardscape.set_hardscape_option(hs.GlobalId, "ShowPanels", True)
    s.load_hardscape()
    root = QgsProject.instance().layerTreeRoot()

    def above():
        a, b = root.findLayer(s.layer("hardscape_panels").id()), root.findLayer(s.layer("hardscape").id())
        kids = a.parent().children()
        return a.parent() is b.parent() and kids.index(a) < kids.index(b)

    assert s.layer("hardscape_panels").featureCount() >= 1
    assert above()
    node = root.findLayer(s.layer("hardscape_panels").id())  # (as 0.67 to 0.69 left it: under the fill)
    group = node.parent()
    group.addChildNode(node.clone())
    group.removeChildNode(node)
    assert not above()
    s.load_hardscape()
    assert above()
