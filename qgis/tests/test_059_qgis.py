"""0.59.0 in QGIS: an Area's spots and break lines inside it."""

import numpy as np
import pytest
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_spots_and_breaks_inside_an_area_drawn_in_its_inside_layers(session):  # noqa: F811
    """0.59.0 (Fen 261213: "TIN inside an Area: spot elevations and break lines", "relative to the area's height by
    default"): Spots and break lines inside an Area, in its Inside layers: a spot drawn on the plan with 1 typed in
    "above" raises the Area there by a foot; a break line drawn at its true height is kept above the Area, and moves
    with it."""
    from qgis.core import QgsFeature, QgsGeometry, QgsProject
    from ridge_qgis.ridge_core import areatin, grading
    from ridge_qgis.ridge_core.naming import Names
    from ridge_qgis.ridge_core.sampling import GradeSampler
    from ridge_qgis.tin_layers import GROUP_MARK

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    el = grading.add_area(p, shapely.box(cx - 20, cy - 20, cx + 20, cy + 20), z, sid=s.sid)
    s.refresh()
    s.load_layers()
    guid = el.GlobalId
    d = _panel(s)
    d.lists["operations"].provider.action(guid, "area_inside")
    g = next(
        g for g in QgsProject.instance().layerTreeRoot().findGroups(True) if g.customProperty(GROUP_MARK) == guid
    )
    assert g.name() == Names.area_inside(el.Name, grading.tag_of(el))
    spots = s.layer(f"inside:{guid}:spot")
    assert spots is not None and spots.isEditable() and spots.featureCount() == 0
    f = QgsFeature(spots.fields())
    f.setGeometry(QgsGeometry.fromWkt(f"Point ({CX} {CY})"))  # (on the plan: no height)
    f.setAttribute("above", "1")
    spots.addFeature(f)
    s.refresh()
    assert float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0]) == pytest.approx(z + 1.0, abs=0.05)
    s.load_layers()
    shown = next(s.layer(f"inside:{guid}:spot").getFeatures())
    assert (
        shown["above"] == "1"
        and shown["relative"]
        and shown.geometry().constGet().z() == pytest.approx(z + 1.0 + p.origin[2], abs=0.01)
    )
    # a break line drawn at its true height, half a foot under the Area: kept so, and moved with the Area
    breaks = s.layer(f"inside:{guid}:break")
    breaks.startEditing()
    f = QgsFeature(breaks.fields())
    zt = z - 0.5 + p.origin[2]
    f.setGeometry(QgsGeometry.fromWkt(f"LineStringZ ({CX - 10} {CY - 15} {zt}, {CX - 10} {CY + 15} {zt})"))
    breaks.addFeature(f)
    s.refresh()
    el = s.project.model.by_guid(guid)
    brk = next(e for e in areatin.inputs(p, el, s.sid) if areatin.tin.role(e) == "break")
    assert areatin.above(p, brk, s.sid) == pytest.approx(-0.5, abs=0.01)
    grading.edit(p, el, s.sid, Elevation=z + 2.0)
    s.refresh()
    assert float(GradeSampler(p, s.sid).sample(np.array([[cx - 10, cy + 5]]))[0]) == pytest.approx(z + 1.5, abs=0.05)


def test_a_walls_profile_view_shows_top_and_bottom_of_wall(session):  # noqa: F811
    """0.59.0 (Fen 261213: "Top and Bottom of wall in a profile view sounds amazing ... QGIS first"): a retaining
    wall's Profile view… opens QGIS's elevation profile along it with its Top of Wall, Bottom of Wall and footing."""
    from ridge_qgis import profile_view
    from ridge_qgis.ridge_core import grading
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    g = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    grading.add_area(p, shapely.box(cx - 30, cy - 40, cx - 3, cy + 40), g + 4.0, sid=s.sid, name="High")
    grading.add_area(p, shapely.box(cx + 3, cy - 40, cx + 30, cy + 40), g - 4.0, sid=s.sid, name="Low")
    wall = grading.add_linear(p, np.array([[cx, cy - 20, g], [cx, cy + 20, g]]), name="Wall", sid=s.sid)
    wall = grading.edit(p, wall, s.sid, Role="wall")
    s.refresh()
    d = _panel(s)
    view = d.lists["operations"].provider.action(wall.GlobalId, "profile_view")
    assert isinstance(view, profile_view.WallProfileView)
    names = {f["line"] for f in view._wall.getFeatures()}
    assert names == {"Top of Wall", "Bottom of Wall", "Footing"}
    top = max(v.z() for f in view._wall.getFeatures() if f["line"] == "Top of Wall" for v in f.geometry().vertices())
    assert top == pytest.approx(g + 4.0 + 0.5 + p.origin[2], abs=0.1)
    view.close()


def test_section_lines_and_spot_elevations_are_edited_in_their_layers(session):  # noqa: F811
    """0.59.0 (Fen 261213: section lines and spot elevations: "there's no way to edit" them in QGIS): reshaped,
    moved, drawn new, renamed or deleted in their layers, as in their lists."""
    from qgis.core import QgsFeature, QgsGeometry
    from ridge_qgis.ridge_core import spots
    from ridge_qgis.ridge_core.sectionviews import SectionLine

    s = session
    p = s.project
    c = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    guid = s.sections.add_section((c[0] - 30, c[1]), (c[0] + 30, c[1]), name="A")
    sg = s.spots.add_spot((c[0], c[1] + 10), name="S1")
    s.load_layers()
    lyr = s.layer("section_lines")
    assert not lyr.readOnly()
    lyr.startEditing()
    f = next(lyr.getFeatures())
    lyr.changeGeometry(f.id(), QgsGeometry.fromWkt(f"MultiLineString(({CX - 30} {CY + 5}, {CX + 30} {CY + 5}))"))
    lyr.changeAttributeValue(f.id(), lyr.fields().indexOf("name"), "A moved")
    g = QgsFeature(lyr.fields())
    g.setGeometry(QgsGeometry.fromWkt(f"MultiLineString(({CX} {CY - 30}, {CX} {CY + 30}))"))
    lyr.addFeature(g)
    sp = s.layer("spot_elevations")
    sp.startEditing()
    h = next(sp.getFeatures())
    sp.changeGeometry(h.id(), QgsGeometry.fromWkt(f"Point ({CX + 4} {CY + 12})"))
    n = QgsFeature(sp.fields())
    n.setGeometry(QgsGeometry.fromWkt(f"Point ({CX - 4} {CY - 12})"))
    sp.addFeature(n)
    s.apply_edits()
    sec = SectionLine.get(p, guid)
    assert sec.name == "A moved" and sec.points[:, 1] == pytest.approx(c[1] + 5, abs=0.01)
    assert len(SectionLine.all(p)) == 2
    moved = spots.Spot.get(p, sg)
    assert moved.params["tied"] == spots.FREE and float(moved.params["x"]) == pytest.approx(c[0] + 4, abs=0.01)
    assert len(spots.Spot.all(p)) == 2
    # deleted in the layer: gone
    s.load_layers()
    lyr = s.layer("section_lines")
    lyr.startEditing()
    lyr.deleteFeature(next(f for f in lyr.getFeatures() if f["ridge_guid"] == guid).id())
    s.apply_edits()
    assert len(SectionLine.all(p)) == 1


def test_the_lists_edit_button_selects_its_feature_with_editing_on(session):  # noqa: F811
    """0.59.0 (Fen 261213: "an 'edit' button at the top of the list ... that put the selected item into edit mode"):
    QGIS selects its feature, turns its layer's editing on."""
    s = session
    p = s.project
    c = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    guid = s.sections.add_section((c[0] - 30, c[1]), (c[0] + 30, c[1]), name="A")
    s.load_layers()
    d = _panel(s)
    d.refresh_ui()
    lst = d.lists["sections"]
    assert "edit" in lst.buttons
    lst.select_id(guid)
    b = lst.buttons["edit"]
    w = b  # (Section Views on: a box switched off disables what is in it)
    while w is not None:
        if hasattr(w, "isCheckable") and w.isCheckable() and not w.isChecked():
            w.setChecked(True)
        w = w.parentWidget()
    assert b.isEnabled()
    b.click()
    lyr = s.layer("section_lines")
    assert lyr.isEditable() and [f["ridge_guid"] for f in lyr.selectedFeatures()] == [guid]
    lyr.rollBack()


def test_an_edit_in_a_ridge_layer_is_seen_by_its_signals_not_a_clock(session):  # noqa: F811
    """0.60.0 (Fen 261213, the speed build: "QGIS follows edits through the layers' own signals instead of polling
    every 1.5 s"): an Area drawn in the Areas layer is listed a quarter second after the edit, with no tick of the
    slow clock (now every 10 s, for what no layer says)."""
    from qgis.core import QgsFeature, QgsGeometry, QgsRectangle
    from ridge_qgis import dock as dock_mod
    from ridge_qgis.ridge_core import grading
    from test_session import PAD, _pump

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert dock_mod.PENDING_FALLBACK_MS >= 10000 and d.pending_timer.interval() == dock_mod.PENDING_FALLBACK_MS
    lyr = s.layer("areas")
    assert lyr.id() in d._watched_layers
    lyr.startEditing()
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(PAD[0], PAD[1], PAD[0] + 20, PAD[1] + 20)))
    f["name"] = "Terrace"
    lyr.addFeature(f)
    _pump(0.6)
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    assert d.lists["operations"].current_id() == area.GlobalId


def test_a_layer_whose_features_are_the_same_is_not_filled_again(session):  # noqa: F811
    """0.60.0 (Fen 261213, the speed build: "Redraw only what changed, in both apps"): after a Refresh that changed
    one Area, a layer whose features are as they were is left as it is (its features' ids kept; nothing repainted);
    the Areas layer is drawn again."""
    from ridge_qgis.ridge_core import grading
    from test_stations import _draw_linear

    s = session
    p = s.project
    c = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    el = grading.add_area(p, shapely.box(c[0] - 10, c[1] - 10, c[0] + 10, c[1] + 10), 0.0, sid=s.sid)
    _draw_linear(s)
    s.ifc_dirty = True
    s.refresh()
    s.load_layers()
    lin = s.layer("linears")
    ids = sorted(f.id() for f in lin.getFeatures())
    assert ids
    grading.edit(p, p.model.by_guid(el.GlobalId), s.sid, Elevation=1.0)
    s.ifc_dirty = True
    s._layers_kept_same = []
    s.refresh()
    s.load_layers()
    assert sorted(f.id() for f in s.layer("linears").getFeatures()) == ids and "linears" in s._layers_kept_same
