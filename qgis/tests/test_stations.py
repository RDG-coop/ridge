"""Stations along an Alignment in QGIS (0.10.0; Fen 261122): a list of their own under the Alignment's
options (the picked station's fields below it), adding by typing and by clicking on the map, the
ticks and labels drawn and their toggle, and an edit carrying them."""

import numpy as np
import pytest
from qgis.core import QgsFeature, QgsGeometry, QgsPointXY
from qgis.PyQt.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton
from test_session import PAD, _panel, session, site_layers  # noqa: F401 (the fixtures)
from sitecoords import E, N  # (the test site, by distance from its corner)


def _draw_linear(s):
    ll = s.layer("linears")
    ll.startEditing()
    lf = QgsFeature(ll.fields())
    x0, y0 = PAD[0] - 10, PAD[1] - 15
    lf.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 100} {y0} 0, {x0 + 100} {y0 + 80} 0)"))
    lf["name"] = "Path"
    ll.addFeature(lf)
    s.save()
    return x0, y0


def _pick_l1(d):
    lst = d.lists["operations"]
    rows = {lst.tree.topLevelItem(k).text(4): lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())}
    lst.tree.setCurrentItem(rows["L1"])
    return lst


def _stations(d):
    """The Stations list under L1's options (the one shown now)."""
    from ridge_qgis.panel_qt import RidgeList

    QApplication.processEvents()
    lst = d.lists["operations"]
    return next(w for w in lst.findChildren(RidgeList) if w.key == "stations" and w.isVisibleTo(lst))


def _rows(sub):
    t = sub.tree
    return [(t.topLevelItem(k).text(4), t.topLevelItem(k).text(0), t.topLevelItem(k).text(1))
            for k in range(t.topLevelItemCount())]  # fmt: skip


def test_stations_added_by_typing_and_clicking_drawn_and_carried_through_an_edit(session, monkeypatch):  # noqa: F811
    from ridge_qgis import dialogs
    from ridge_qgis.ridge_core import grading, stations
    from ridge_qgis.station_tool import StationTool

    s = session
    x0, y0 = _draw_linear(s)
    d = _panel(s)
    _pick_l1(d)
    sub = _stations(d)
    assert sub.buttons["add"].isVisibleTo(sub) and sub.buttons["remove"].isVisibleTo(sub)  # a list like the others
    from qgis.gui import QgsCollapsibleGroupBox

    assert isinstance(sub.parent(), QgsCollapsibleGroupBox) and sub.parent().title() == "Stations"  # its own caret
    # Add station… (from +): at a station number
    monkeypatch.setattr(dialogs.StationDialog, "exec", lambda self: True)
    monkeypatch.setattr(
        dialogs.StationDialog, "values", lambda self: {"kind": "number", "station": 125.0, "name": "Gate"}
    )
    sub.provider.add_typed()
    sub = _stations(d)
    assert _rows(sub) == [("S1", "125.00 ft", "Gate")]
    # the new station is picked: its own fields below the list, only its kind's (no vertex, offset)
    shown = {w.text() for w in sub.findChildren(QLabel) if w.isVisibleTo(sub)}
    # (0.42: the station number is beside its Kind, its unit in its box; no vertex, no offset along the line)
    assert "Kind" in shown and "Offset along the line (ft)" not in shown
    from qgis.PyQt.QtWidgets import QDoubleSpinBox as _Spin

    assert [w.value() for w in sub.findChildren(_Spin) if w.isVisibleTo(sub) and w.suffix() == " ft"][:1] == [125.0]
    # a click near the corner: tied to that vertex (the tool, as the map would call it)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    tool = StationTool.__new__(StationTool)
    tool.dock, tool.guid = d, el.GlobalId
    tool._local = lambda p: (p.x() - s.project.origin[0], p.y() - s.project.origin[1])
    tool.add_at(QgsPointXY(x0 + 99.5, y0 + 0.5), units_per_pixel=0.2)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    lay = stations.layout(s.project, el)
    assert [(st.kind, st.vertex_no) for st in lay.stations] == [("vertex", 2), ("number", None)]
    # drawn: ticks every 25 ft (8 on a 180 ft line), two labelled, and both stations
    kinds = [f["kind"] for f in s.layer("stations").getFeatures()]
    assert kinds.count("tick") + kinds.count("major") == 8 and kinds.count("major") == 2
    assert kinds.count("station") == 2 and s.layer("stations").readOnly()
    # the labels off the line (Fen 261122): one item a line for stations, ticks along the tick
    labels = {f["label"]: f for f in s.layer("station_labels").getFeatures()}
    # (0.44, Fen 261210: S1, S2 … in order along the line: the vertex station at 100 ft is S1 now)
    assert "S2\n125.00 ft\nGate\nStation number" in labels and "S1\n100.00 ft\nVertex 2" in labels
    assert labels["0.00 ft"]["quad"] in (3, 5) and labels["S2\n125.00 ft\nGate\nStation number"]["quad"] == 1
    assert labels["0.00 ft"]["angle"] == pytest.approx(-90.0)  # along a tick across an east-west line
    # Station Labels: off and on (Fen 261122)
    from qgis.core import QgsProject

    node = QgsProject.instance().layerTreeRoot().findLayer(s.layer("station_labels").id())
    d.station_labels_button.setChecked(False)
    assert not node.itemVisibilityChecked()
    d.station_labels_button.setChecked(True)
    assert node.itemVisibilityChecked()
    # a vertex added before the corner in the layer: the station stays at the corner
    ll = s.layer("linears")
    f = next(ll.getFeatures())
    ll.startEditing()
    ll.changeGeometry(f.id(), QgsGeometry.fromWkt(
        f"LINESTRINGZ({x0} {y0} 0, {x0 + 50} {y0 - 10} 0, {x0 + 100} {y0} 0, {x0 + 100} {y0 + 80} 0)"))  # fmt: skip
    s.save()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    st = next(x for x in stations.layout(s.project, el).stations if x.kind == "vertex")
    assert st.vertex_no == 3 and st.xy == pytest.approx(s.project.to_local_xy(x0 + 100, y0))
    # picked in the list, changed in place: its name
    _pick_l1(d)
    sub = _stations(d)
    sub.select_id(next(x.key for x in stations.layout(s.project, el).stations if x.name == "Gate"))
    name = next(w for w in sub.findChildren(QLineEdit) if w.isVisibleTo(sub) and w.text() == "Gate")
    name.setText("North gate")
    name.editingFinished.emit()
    QApplication.processEvents()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert {x.name for x in stations.layout(s.project, el).stations} == {"North gate", ""}
    # removed with the bin
    sub = _stations(d)
    sub.select_id(next(x.key for x in stations.layout(s.project, el).stations if x.name == "North gate"))
    sub.buttons["remove"].click()
    QApplication.processEvents()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert [x.name for x in stations.layout(s.project, el).stations] == [""]


def test_options_that_appear_inside_a_closed_section_stay_hidden(session):  # noqa: F811
    """Fen (261122, screenshot): choosing Fixed width sides drew Corners over the closed Advanced
    section. A dependent option inside a closed section stays hidden until it is opened; the
    Cross-section's New… and Edit… sit beside its dropdown; one Advanced section, Rails a heading."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QComboBox, QPushButton

    from ridge_qgis.ridge_core import panel

    s = session
    _draw_linear(s)
    d = _panel(s)
    d.show()  # (a group box only opens and closes when it is on screen)
    d.show_tab("geo")  # (0.40: Terrain Operations' tab)
    d.sections["operations"].setCollapsed(False)
    lst = _pick_l1(d)
    QApplication.processEvents()
    boxes = [b for b in lst.options.findChildren(QgsCollapsibleGroupBox) if b.isVisibleTo(lst)]
    # Stations its own, then Vertices (0.33.4); 0.35 (Fen 261207): Advanced is inside the Operations caret, the last
    # thing in it ("advanced should always be at the bottom", Fen 261123: of the operation's own settings)
    # (0.42, Fen 261209: one list; the Vertices list is gone. 0.80.0: TIN On Sides after it)
    assert [b.title() for b in boxes] == ["Stations", "TIN On Sides"]
    adv = [b for b in lst.caret_box.findChildren(QgsCollapsibleGroupBox)
           if b.title() == panel.ADVANCED_OPERATION and b.isVisibleTo(lst)]  # fmt: skip
    assert len(adv) == 1 and lst.in_caret.indexOf(adv[0]) == lst.in_caret.count() - 1
    boxes = adv
    boxes[0].setCollapsed(True)  # closed (QGIS remembers each section's state between sessions)
    QApplication.processEvents()
    sides = next(c for c in lst.findChildren(QComboBox) if c.isVisibleTo(lst) and c.findData("fixed") >= 0)
    sides.setCurrentIndex(sides.findData("fixed"))
    sides.activated.emit(sides.currentIndex())
    QApplication.processEvents()
    lst = d.lists["operations"]
    boxes = [b for b in lst.findChildren(QgsCollapsibleGroupBox) if b.isVisibleTo(lst)]
    boxes = [b for b in boxes if b.title() == panel.ADVANCED_OPERATION]
    corners = next(w for w in lst.findChildren(QLabel) if w.text() == "Corners" and w.parent() is boxes[0])
    if not boxes[0].isCollapsed():
        boxes[0].setCollapsed(True)
        QApplication.processEvents()
    assert not corners.isVisibleTo(lst)
    boxes[0].setCollapsed(False)
    QApplication.processEvents()
    assert corners.isVisibleTo(lst)
    assert any(w.text() == "<b>Rails</b>" for w in boxes[0].findChildren(QLabel))
    from qgis.PyQt.QtWidgets import QToolButton

    icons = {b.objectName(): b for b in lst.findChildren(QToolButton) if b.isVisibleTo(lst)}
    # (0.34: made and changed in Cross-sections; 0.40/0.42: the pencil goes to them in Lib, no New here)
    assert "ridge_field_profile_new" not in icons and "ridge_field_profile_edit" in icons
    assert not any(b.objectName().startswith("ridge_field_") for b in lst.findChildren(QPushButton))
    d.hide()


def test_heights_by_station_and_the_profile_view(session):  # noqa: F811
    """Part A (Fen 261122): Heights: Profile, a station made a grade point in place (the value
    worked out greyed), the designed line in 3D, and QGIS's own elevation profile along the Alignment."""
    from qgis.PyQt.QtWidgets import QDoubleSpinBox

    from ridge_qgis import profile_view
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    oz = s.project.origin[2]
    g = s.set_operation_option(el.GlobalId, "ZMode", "profile")
    # 0.42 (Fen 261209): switched to Profile the line stays where it was; a station at its first vertex with a
    # custom elevation is where it starts (before, a "Starts at" setting, and flat from there)
    assert grading.params(s.project.model.by_guid(g))["ProfileBase"] in ("keep", "project")
    g = s.alignments.add_station(g, {"kind": "vertex", "vertex": "1"})
    g = s.alignments.set_station_value(g, s.station_pick, "elevation", oz + 10.0)
    g = s.alignments.add_station(g, {"kind": "vertex", "vertex": "2", "name": "Corner"})
    key = s.station_pick
    g = s.alignments.set_station_value(g, key, "grade_by", "slope")
    g = s.alignments.set_station_value(g, key, "slope", -2.0)
    s.load_layers()
    d = _panel(s)
    _pick_l1(d)
    sub = _stations(d)
    sub.select_id(key)
    QApplication.processEvents()
    spins = {w.toolTip()[:20]: w for w in sub.findChildren(QDoubleSpinBox) if w.isVisibleTo(sub)}
    elev = next(w for t, w in spins.items() if t.startswith("The line's height"))
    # 10 ft − 2% of 100 ft: worked out, so grey; 0.42: it can still be typed in (that makes it a custom elevation)
    assert elev.isEnabled() and elev.property("ridge_inherited") and elev.value() == pytest.approx(oz + 8.0)
    [prof] = list(s.layer("profiles").getFeatures())  # the designed line in 3D, at the profile's heights
    zs = [v.z() for v in prof.geometry().vertices()]
    # (0.42: after the last station the line goes back, straight, to its own height at its end)
    assert zs[0] == pytest.approx(oz + 10.0) and any(abs(z - (oz + 8.0)) < 0.05 for z in zs)
    view = profile_view.open_for(d, g)
    assert view.canvas.profileCurve() is not None and s.layer("profiles") in view.canvas.layers()
    view.close()


def test_a_cross_section_by_station_from_the_presets(session):  # noqa: F811
    """Part B (Fen 261122): a station's cross-section, chosen from the dropdown (the presets there
    too); a preset chosen is stored; the rail preview shows its inner points."""
    from qgis.PyQt.QtWidgets import QComboBox

    from ridge_qgis.ridge_core import grading, profiles, stations

    s = session
    _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    g = s.alignments.add_station(el.GlobalId, {"kind": "number", "station": 100.0})
    key = s.station_pick
    d = _panel(s)
    _pick_l1(d)
    sub = _stations(d)
    sub.select_id(key)
    QApplication.processEvents()
    box = next(c for c in sub.findChildren(QComboBox) if c.isVisibleTo(sub) and c.findData("Crown 6', 2%") >= 0)
    box.setCurrentIndex(box.findData("Crown 6', 2%"))
    box.activated.emit(box.currentIndex())
    QApplication.processEvents()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert stations.records(el)[key]["section"] == "Crown 6', 2%"
    assert profiles.get(s.project, "Crown 6', 2%") is not None  # stored once chosen
    s.rails.set_rail_preview("precise", {g})
    s.load_rail_preview()
    assert "SectionPoint" not in {f["rail"] for f in s.layer("rail_preview").getFeatures()}  # (a crown: none inside)


def test_a_linear_emptied_or_drawn_without_a_line_is_no_error(session):  # noqa: F811
    """Fen (0.10.0, 261123): deleting an Alignment's line and adding a new one showed "ParseException:
    Unexpected EOF parsing WKB" over and over: a feature with an empty geometry (its only part
    deleted, or one not yet drawn) was read as a line. An emptied Alignment is deleted; one with no
    line yet waits; the new one is adopted."""
    from ridge_qgis.ridge_core import grading

    s = session
    x0, y0 = _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    ll = s.layer("linears")
    ll.startEditing()
    f = next(ll.getFeatures())
    ll.changeGeometry(f.id(), QgsGeometry())  # its line deleted (Delete Part on its only part)
    blank = QgsFeature(ll.fields())  # a feature with no line yet
    ll.addFeature(blank)
    nf = QgsFeature(ll.fields())
    nf.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0 + 40} 0, {x0 + 80} {y0 + 40} 0)"))
    ll.addFeature(nf)
    s.adopt_new_grading()  # (what the panel does while you edit: no error)
    s.edited_lines()
    s.save()
    left = grading.elements(s.project, grading.LINEAR, s.sid)
    assert el.GlobalId not in {e.GlobalId for e in left} and len(left) == 1  # the emptied one gone, the new one in


def test_an_item_picked_in_a_file_no_longer_open_is_no_error(session):  # noqa: F811
    """Fen (0.10.1, 261123): making a new file, "RuntimeError: Instance with GlobalId … not found":
    the Terrain Operations list still had an operation of the file open before picked, and drew its
    options from the new file. An item that is gone now shows nothing (the list refills)."""
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_linear(s)
    d = _panel(s)
    lst = _pick_l1(d)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.project.model.remove(el)  # (as if another file were open now: that operation isn't in it)
    lst._selected(sync=False)  # no error
    assert s.operation_options(el.GlobalId) is None


def test_a_linear_drawn_without_heights_or_off_the_terrain_is_said_once(session):  # noqa: F811
    """Fen 261207: drawing an Alignment, "ValueError: This Alignment is off the terrain: draw it over the site", again and
    again until QGIS had to be force-quit. A new vertex's height can come as "no number" (NaN), not 0: read as a
    height, every point was "off the terrain" though the line lay over the site. And one that really is off the
    terrain stopped every check while you drew, said at each. Now: no number is no height (the ground's taken);
    an Alignment wholly off the terrain isn't added, said once (draw it again over the site), and the rest goes on."""
    from ridge_qgis.ridge_core import grading

    s = session
    x0, y0 = _draw_linear(s)
    n0 = len(grading.elements(s.project, grading.LINEAR, s.sid))
    ll = s.layer("linears")
    ll.startEditing()
    nf = QgsFeature(ll.fields())
    from qgis.core import QgsLineString, QgsPoint

    line = QgsLineString([QgsPoint(x0, y0 + 40, float("nan")), QgsPoint(x0 + 80, y0 + 40, float("nan"))])
    nf.setGeometry(QgsGeometry(line))
    assert not nf.geometry().isNull()
    ll.addFeature(nf)
    s.adopt_new_grading()
    lins = grading.elements(s.project, grading.LINEAR, s.sid)
    assert len(lins) == n0 + 1
    assert all(np.isfinite(grading.params(e)["points"][:, 2]).all() for e in lins)
    far = QgsFeature(ll.fields())  # wholly off the terrain: 50 km away
    far.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({x0 + 50000} {y0} 0, {x0 + 50080} {y0} 0)"))
    ll.addFeature(far)
    said = s.adopt_new_grading()  # no error raised
    assert len(grading.elements(s.project, grading.LINEAR, s.sid)) == n0 + 1  # (not added)
    assert any("off the terrain" in w for w in s.grading_waiting())
    s.adopt_new_grading()  # asked again: still no error
    del said


def test_a_station_changed_stays_picked_and_only_the_lines_are_redrawn(session, monkeypatch):  # noqa: F811
    """Fen 261207: "when I change an item under the station editing, it refreshes each time, and ... it is no
    longer selecting the station I was working [on], it goes back to selecting the first in the list ... Each
    refresh seems to take about 5 seconds". The list, drawn again, picked its first row (which became the one to
    keep) before the station changed was picked; and every layer was loaded again. Now the station changed stays
    picked, and only the grading lines and stations are drawn again."""
    from ridge_qgis.ridge_core import grading, stations

    s = session
    _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    g = s.alignments.add_station(el.GlobalId, {"kind": "number", "station": 20.0, "name": "A"})
    g = s.alignments.add_station(g, {"kind": "number", "station": 60.0, "name": "B"})
    s.load_layers()
    d = _panel(s)
    _pick_l1(d)
    sub = _stations(d)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    second = next(x.key for x in stations.layout(s.project, el).stations if x.name == "B")
    sub.select_id(second)
    QApplication.processEvents()
    loads = []
    monkeypatch.setattr(type(s), "load_layers", lambda self, *a, **k: loads.append(1))
    sub.provider.set_option(second, "name", "B2")
    for _ in range(5):
        QApplication.processEvents()
    assert _stations(d).current_id() == second
    assert not loads  # (not every layer again)


def test_an_operations_settings_and_advanced_are_inside_the_operations_caret_in_qgis(session):
    """0.35 (Fen 261207, screenshot 6): the Cross-section, Heights … rows, the buttons and Advanced are inside the
    Operations caret (closed, they go with it); Stations and Vertices keep their own carets after it."""
    import numpy as np
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QComboBox

    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.ridge_core import grading
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    oe, on, _ = s.project.origin
    xy = np.array([[E(800) - oe, N(700) - on], [E(880) - oe, N(700) - on]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    lin = grading.add_linear(s.project, np.column_stack([xy, z]), "Path", sid=s.sid)
    s.refresh()
    d = RidgeDock(iface=None)
    d.session = s
    d.refresh_ui()
    lst = d.lists["operations"]
    lst.select_id(lin.GlobalId)
    caret = lst.caret_box

    def inside(w):
        while w is not None:
            if w is caret:
                return True
            w = w.parentWidget()
        return False

    boxes = {b.objectName(): b for b in lst.findChildren(QgsCollapsibleGroupBox)}

    # (0.39: a vertex has a dropdown of its own, its Fillet; every Stations and Vertices box, one redrawn too)
    from qgis.PyQt.QtWidgets import QGroupBox

    every = [b for b in lst.findChildren(QGroupBox)
             if b.objectName() in ("ridge_section_stations", "ridge_section_sides_list")]  # fmt: skip

    def in_a_sub(w):
        return any(b.isAncestorOf(w) for b in every)

    # (0.42: the Rail Preview's scope is in the row above the Operations caret, always there)
    combos = [c for c in lst.findChildren(QComboBox) if not in_a_sub(c) and c.objectName() != "ridge_rail_scope"]
    assert not inside(lst.findChild(QComboBox, "ridge_rail_scope")) and lst.findChild(
        QPushButton, "ridge_station_labels"
    )
    assert len(combos) >= 3 and all(inside(c) for c in combos)  # (Cross-section, Heights, Sides …: in the caret)
    assert not inside(boxes["ridge_section_stations"]) and "ridge_section_vertices" not in boxes
    adv = [b for b in lst.findChildren(QgsCollapsibleGroupBox) if b.title().startswith("Advanced")]
    assert adv and all(inside(b) for b in adv)
    d.hide()


def test_fillets_tapers_and_retaining_wall_rows_in_qgis(session, monkeypatch):  # noqa: F811
    """0.39 (Fen 261208): "fillet by station and by vertex ... under the vertex and station settings"; a piece
    tapering over a set distance; "the retaining walls under hardscape": a row each, its height edited there
    and stored on its cross-section's piece, its eye hiding its outline, the bin saying where it is taken out."""
    from ridge_qgis.ridge_core import grading, profiles, stations, xsections
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    _draw_linear(s)
    d = _panel(s)
    ops = _pick_l1(d).provider
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    g = el.GlobalId
    # a vertex's own fillet
    vs = ops.sublist(g, "vertices")
    assert "v_fillet_by" in [f.key for f, _v in vs.options("2").fields]
    vs.set_option("2", "v_fillet_by", "own")
    vs.set_option("2", "v_fillet", 9.0)
    for _ in range(5):
        QApplication.processEvents()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert stations.vertex_fillet(el, 2) == 9.0
    line = np.asarray(stations.layout(s.project, el).line)
    corner = np.asarray(grading.params(el)["points"])[1, :2]
    assert float(np.hypot(*(line[:, :2] - corner).T).min()) / (np.sqrt(2.0) - 1.0) == pytest.approx(9.0, abs=0.4)
    # a station's: from here on
    g = s.alignments.add_station(el.GlobalId, {"kind": "vertex", "vertex": "2"})
    key = s.station_pick
    st = ops.sublist(g, "stations")
    assert "st_fillet_by" in [f.key for f, _v in st.options(key).fields]
    st.set_option(key, "st_fillet_by", "from")
    st.set_option(key, "st_fillet", 12.0)
    for _ in range(5):
        QApplication.processEvents()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert stations.records(el)[key]["fillet"] == 12.0

    # a piece's taper distance, and the wall's row under Hardscape
    r = xsections.default(s.project)
    r.pieces = [dict(xsections.new_piece("wall", s.project), where="cut", side="left")]
    profiles.save(s.project, xsections.profile_of(s.project, "Walled", r))
    pieces = d.lists["xsections"].provider.sublist("Walled", "xsection_pieces")
    pieces.set_option("0", "at_next", "taper")
    assert "taper_over" in [f.key for f, _v in pieces.options("0").fields]
    pieces.set_option("0", "taper_over", 20.0)
    pieces.set_option("0", "taper_at", "start")
    assert profiles.get(s.project, "Walled").tapers[0][2:] == (20.0, "start")
    oe, on, _ = s.project.origin
    xy = np.array([[E(800) - oe, N(700) - on], [E(880) - oe, N(700) - on]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    lin = grading.add_linear(s.project, np.column_stack([xy, z - 4.0]), "Cut path", ZMode="keep",
                             profile=profiles.get(s.project, "Walled"), sid=s.sid)  # fmt: skip
    s.refresh()
    d.refresh_ui()
    hs = d.lists["hardscape"].provider
    [row] = [it for it in hs.items() if it.kind == "Wall"]
    assert row.name == f"{grading.tag_of(lin)} Retaining wall 1 (left)" and row.shown is True
    v = hs.options(row.id)
    assert [f.key for f, _x in v.fields][:2] == ["height", "thickness"] and any("“Walled”" in t for t in v.lines)
    hs.set_option(row.id, "height", 6.0)
    assert xsections.recipe(s.project, profiles.get(s.project, "Walled")).pieces[0]["height"] == 6.0
    lyr = s.layer("retaining_walls")
    assert lyr.featureCount() == 1 and next(lyr.getFeatures())["ridge_guid"] == row.id
    hs.picked([row.id])
    assert lyr.selectedFeatureCount() == 0  # (0.42, Fen 261209: nothing is selected on the map, ever)
    hs.set_shown(row.id, False)  # its eye: its outline gone, and back
    assert s.layer("retaining_walls").featureCount() == 0
    hs.set_shown(row.id, True)
    assert s.layer("retaining_walls").featureCount() == 1
    said = []
    monkeypatch.setattr(type(d), "result", lambda self, level, text, *a, **k: said.append(text))
    hs.remove(row.id)
    assert said and "Cross-sections" in said[-1]
    assert [it for it in hs.items() if it.kind == "Wall"]
    d.hide()


def test_ridge_selects_nothing_on_the_map_and_the_panel_keeps_its_place(session):  # noqa: F811
    """Fen 261209: "When I add a new station, the system selected the associated making it yellow and very
    distracting, can you stop the system from automatically selecting the actual geometry in QGIS ever? All I
    want it to do is go to the layer in the layers"; and changing a station's slope "shoots back up to the top".
    The advanced digitizing tools are left as he has them."""
    from qgis.PyQt.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget
    from ridge_qgis import dock as dock_mod
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_linear(s)
    d = _panel(s)
    lst = _pick_l1(d)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    lst.provider.select(el.GlobalId)  # a row picked: its layer is current, nothing is selected on the map
    s.alignments.add_station(el.GlobalId, {"kind": "vertex", "vertex": "2"})
    lst.refresh()
    for _ in range(5):
        QApplication.processEvents()
    for role in ("areas", "linears", "hardscape", "plants"):
        lyr = s.layer(role)
        assert lyr is None or lyr.selectedFeatureCount() == 0, role
    assert "cad_floater_on(" not in open(dock_mod.__file__).read().split("def cad_floater_on")[0]

    # the panel's place: rows taken out and put back (the panel shorter for a moment) leave it where it was
    sc = QScrollArea()
    body = QWidget()
    lay = QVBoxLayout(body)
    rows = [QLabel(f"row {i}") for i in range(80)]
    for r in rows:
        lay.addWidget(r)
    sc.setWidget(body)
    sc.setWidgetResizable(True)
    sc.resize(300, 300)
    sc.show()
    QApplication.processEvents()
    bar = sc.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    at = bar.value()
    assert at > 100

    def rebuild():  # (rows taken out: the panel is shorter and the bar is pushed up; then put back)
        bar.setValue(0)
        QApplication.processEvents()

    rebuild()
    assert bar.value() < at  # what happened
    bar.setValue(at)
    with panel_qt.keep_place(rows[40]):
        rebuild()
    QApplication.processEvents()
    assert bar.value() == at


def test_the_cross_section_pulldowns_have_their_pencil(session):  # noqa: F811
    """Fen 261209: "the cross-sections dont have the edit icon, can you add that too?": beside an Alignment's
    Cross-section and a station's, a pencil that goes to Lib > Cross-sections with that one selected."""
    from qgis.PyQt.QtWidgets import QToolButton
    from ridge_qgis.ridge_core import grading, panel

    s = session
    _draw_linear(s)
    d = _panel(s)
    lst = _pick_l1(d)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    v = lst.provider.options(el.GlobalId)
    assert dict((f.key, f.buttons) for f, _x in v.fields)["Profile"] == (("profile_edit", "Edit…"),)
    assert panel.STATION_SECTION_FIELDS[0].buttons == (("profile_edit", "Edit…"),)
    lst.refresh()
    QApplication.processEvents()
    from qgis.PyQt import sip

    pencils = [
        b
        for b in lst.findChildren(QToolButton)
        if b.objectName() == "ridge_field_profile_edit" and not sip.isdeleted(b) and b.window() is lst.window()
    ]  # fmt: skip  (the form shown)
    QApplication.sendPostedEvents(None, 0)  # (0.59.0: a form drawn again: its old pencils let go first)
    pencils = [b for b in pencils if not sip.isdeleted(b)]
    assert pencils, "no pencil beside the Cross-section pulldown"
    went = []
    d.go_lib = lambda section, value: went.append((section, value)) or True
    from ridge_qgis import panel_qt

    panel_qt.LIB_HOOK[0] = d.go_lib
    pencils[-1].click()  # (the newest form's: the one shown; an earlier one waits to be deleted)
    for _ in range(5):
        QApplication.processEvents()
    assert went and went[0][0] == "xsections"


def test_a_number_beside_another_field_shows_its_unit(session):  # noqa: F811
    """Fen 261209: "leave out the ground to 0.5 (feet? Please add units everywhere a number is used)": a number
    drawn on another field's line has no label of its own, so its unit is in its box."""
    from qgis.PyQt.QtWidgets import QDoubleSpinBox
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel

    f = panel.FIELDS["PointCloud"]
    by = {x.key: x for x in f}
    assert panel.field_unit(by["GroundDistance"], "ft") == "ft" and by["GroundDistance"].beside == "CullGround"
    v = panel.OptionsView(length="ft")
    v.fields = [(by["CullGround"], True), (by["GroundDistance"], 0.5)]
    box = panel_qt.options_form(v, lambda *a: None)
    spins = box.findChildren(QDoubleSpinBox)
    assert spins and spins[0].suffix() == " ft"


def test_terrain_analysis_is_off_in_a_new_project_and_kept_as_saved(session):  # noqa: F811
    """Fen 261209: "Terrain analysis should be checked off by default ... when a new project is made. If it was
    checked on when a project was saved it should stay on"."""
    from qgis.core import QgsProject

    prj = QgsProject.instance()
    prj.removeEntry("ridge", "show_grading")
    d = _panel(session)
    assert not d.sections["grading"].isChecked() and d.sections["operations"].isChecked()
    prj.writeEntryBool("ridge", "show_grading", True)  # a project saved with it on
    d.restore_switches()
    assert d.sections["grading"].isChecked()
    prj.removeEntry("ridge", "show_grading")


def test_phases_and_states_are_lists_in_general(session):  # noqa: F811
    """Fen 261209: phase and state in General as well as above the tabs. 0.45 (Fen 261210): in General as lists
    ("Standard lists with their options below, which can be reordered, and have a check mark that only allows one
    to be selected at a time"); the pulldowns above the tabs stay, the two always alike."""
    from ridge_qgis.ridge_core import states

    s = session
    d = _panel(s)
    d.refresh_ui()
    general = d.sections["general"]
    assert general.isAncestorOf(d.lists["phases"]) and general.isAncestorOf(d.lists["states"])
    assert d.top_box.isAncestorOf(d.phase_combo) and d.top_box.isAncestorOf(d.state_combo)
    ids = lambda key: [it.id for it in d.lists[key].provider.items()]  # noqa: E731
    texts = lambda c: [c.itemData(i) for i in range(c.count())]  # noqa: E731
    assert ids("phases") == texts(d.phase_combo)
    b = states.create_state(s.project, "Option B")
    d.refresh_ui()
    assert b in ids("states") and b in texts(d.state_combo)
    d.lists["states"].provider.set_on(b, True)  # (its tick)
    for _ in range(5):
        QApplication.processEvents()
    assert s.sid == b and d.state_combo.currentData() == b
    ticks = [it.on for it in d.lists["states"].provider.items()]
    assert ticks.count(True) == 1
    d.lists["states"].provider.rename(b, "Option B2")
    assert "Option B2" in [d.state_combo.itemText(i) for i in range(d.state_combo.count())]


def test_the_projects_centre_is_shown_under_its_name_and_written_at_a_save(session):  # noqa: F811
    """Fen 261209: the project's centre as one line to copy into a map; kept on the IfcSite for Blender (written
    with a Save: by itself it is not a change to save, nor a reason to draw the view again)."""
    s = session
    d = _panel(s)
    s.project.site.RefLatitude = s.project.site.RefLongitude = None
    s._latlon = None
    edits = s.ifc_dirty
    d.refresh_ui()
    lat, lon = s._latlon
    assert 40.0 < lat < 46.0 and -75.0 < lon < -69.0  # (New England: the made-up site at an invented place)
    assert d.latlon_label.text() == f"{lat:.6f}, {lon:.6f}" and d.sections["general"].isAncestorOf(d.latlon_label)
    # 0.105.30 (Fen 261223: "is there any way to force QGIS to write it immediately?"): a file with none is given
    # it at once, and is a change to save; one that has it is not changed by being opened
    assert s.project.site_latlon() == pytest.approx((lat, lon), abs=1e-6) and s.ifc_dirty
    s.persist()
    assert s.project.site_latlon() == pytest.approx((lat, lon), abs=1e-6) and not s.ifc_dirty
    s._latlon = None
    d.refresh_ui()
    assert not s.ifc_dirty  # (it has it: opening or drawing the panel changes nothing)
    del edits


def test_the_long_lists_have_a_search_box(session):  # noqa: F811
    """Fen 261209: "Search list for CAD context drawing layers and Context list - all lists?": a search box over
    the long lists; rows without the letters are hidden, and stay hidden when the list is filled again."""
    from ridge_qgis.ridge_core import panel, profiles

    s = session
    d = _panel(s)
    lst = d.lists["xsections"]
    assert all(x.search is not None and x.kind_filter is not None for x in d.lists.values())  # (0.45: every list)
    lst.refresh()
    names = [i.name for i in lst.provider.items()]
    assert len(names) >= 2
    word = names[0].split()[0].lower()
    lst.search.setText(word)
    root = lst.tree.invisibleRootItem()
    shown = [root.child(i).text(1) for i in range(root.childCount()) if not root.child(i).isHidden()]
    assert shown and all(word in t.lower() for t in shown) and len(shown) <= len(names)
    lst.search.setText("zzzz no such thing")
    assert all(root.child(i).isHidden() for i in range(root.childCount()))
    lst.refresh()  # filled again: still searched
    root = lst.tree.invisibleRootItem()
    assert root.childCount() == len(names) and all(root.child(i).isHidden() for i in range(root.childCount()))
    lst.search.clear()
    assert not any(root.child(i).isHidden() for i in range(root.childCount()))
    del profiles


def test_every_list_has_a_type_pulldown_and_a_search(session):  # noqa: F811
    """Fen 261210: "Directly above all lists ... a type filter pulldown and ... a search": the types are those in
    the list; choosing one hides the others' rows."""
    from test_session import _draw_pad

    s = session
    _draw_pad(s)
    _draw_linear(s)
    s.refresh()
    d = _panel(s)
    lst = d.lists["operations"]
    lst.refresh()
    kinds = [lst.kind_filter.itemData(i) for i in range(lst.kind_filter.count())]
    assert kinds[0] == "" and {"Area", "Linear"} <= set(kinds) and "TIN" not in kinds
    lst.kind_filter.setCurrentIndex(kinds.index("Linear"))
    lst._apply_search()
    root = lst.tree.invisibleRootItem()
    shown = [lst._items[root.child(i).data(1, 0x0100)].kind for i in range(root.childCount())
             if not root.child(i).isHidden()]  # fmt: skip
    assert shown and set(shown) == {"Linear"}
    lst.refresh()  # filled again: the type kept
    assert lst.kind_filter.currentData() == "Linear"


def test_a_stations_label_on_hover_and_its_rows_on_a_click_in_qgis(session):  # noqa: F811
    """0.43 (Fen 261209: "turn the station labels off but if I hover over a station i get the label for just that
    station ... if I click that station its settings come up in the Station side panel")."""
    from qgis.PyQt.QtCore import QPoint
    from ridge_qgis import station_hover
    from ridge_qgis.ridge_core import grading, stations

    s = session
    d = _panel(s)
    d.show()
    x0, y0 = _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    for at, name in ((40.0, "Gate"), (150.0, "Bench")):
        s.alignments.add_station(el.GlobalId, {"kind": "number", "station": at, "name": name})
    s.load_layers()
    s.load_stations()
    d.refresh_ui()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    gate, bench = stations.layout(s.project, el).stations
    pts = s.station_points
    assert {p[3] for p in pts} == {gate.key, bench.key}
    gx, gy = next((p[0], p[1]) for p in pts if p[3] == gate.key)
    assert gx == pytest.approx(x0 + 40.0, abs=0.01) and gy == pytest.approx(y0, abs=0.01)
    found = station_hover.nearest(pts, gx + 1.5, gy - 1.0, 3.0)
    assert found[:2] == (el.GlobalId, gate.key) and "Gate" in found[2]
    assert station_hover.nearest(pts, gx + 20.0, gy + 20.0, 3.0) is None

    class Canvas:  # (a pixel a foot, the map's top left at (x0, y0 + 100))
        def mapUnitsPerPixel(self):
            return 1.0

        def getCoordinateTransform(self):
            from types import SimpleNamespace

            return SimpleNamespace(toMapCoordinates=lambda px, py: QgsPointXY(x0 + px, y0 + 100 - py))

    w = station_hover.Watcher.__new__(station_hover.Watcher)
    w.dock, w.canvas, w.press, w.shown = d, Canvas(), None, None
    at = QPoint(int(round(gx - x0)) + 2, int(round(y0 + 100 - gy)))
    s.alignments.set_station_labels(True)
    assert w.hover(at, None) is None  # (labels on: nothing more shown)
    s.alignments.set_station_labels(False)
    assert w.hover(at, None)[:2] == (el.GlobalId, gate.key)
    # a click there: the station picked under its Alignment, its rows in the panel
    w.press = (at, w._found(at))
    assert w.release(at)
    sub = _stations(d)
    assert sub.current_id() == gate.key
    # a drag is not a click
    w.press = (at, w._found(at))
    assert not w.release(QPoint(at.x() + 30, at.y()))
    s.alignments.set_station_labels(True)


def test_every_station_in_one_table_in_qgis(session, monkeypatch):  # noqa: F811
    """0.43 (Fen 261209: "a 'spreadsheet' style editor where you have each station, its elevation, slope before,
    slope after cross section, fillet etc in a pop up window in QGIS so I can edit them all at once more quickly")."""
    from qgis.PyQt.QtWidgets import QComboBox
    from ridge_qgis import station_table
    from ridge_qgis.ridge_core import grading, stations

    s = session
    d = _panel(s)
    d.show()
    _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.set_operation_option(el.GlobalId, "ZMode", "profile")
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    for at, name in ((40.0, "Gate"), (150.0, "Bench")):
        s.alignments.add_station(el.GlobalId, {"kind": "number", "station": at, "name": name})
    s.load_layers()
    d.refresh_ui()
    _pick_l1(d)
    btn = next(w for w in d.lists["operations"].findChildren(QPushButton) if w.objectName() == "ridge_station_table")
    assert btn.text() == "All stations as a table…" and btn.isVisibleTo(d.lists["operations"])
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    t = station_table.StationTable(d, el.GlobalId)
    keys = [c.key for c in t.cols]
    heads = [t.table.horizontalHeaderItem(c).text() for c in range(t.table.columnCount())]
    assert t.table.rowCount() == 2 and "Name" in heads and any(h.startswith("Elevation") for h in heads)
    assert {"elevation", "slope", "slope_after", "section", "st_fillet"} <= set(keys)
    c_name, c_el = keys.index("name"), keys.index("elevation")
    assert t.table.item(0, c_name).text() == "Gate"
    # a name typed in: changed at once
    t.table.item(1, c_name).setText("Picnic")
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert {x.name for x in stations.layout(s.project, el).stations} == {"Gate", "Picnic"}
    # an elevation typed in: that station's rule, the cell no longer grey
    want = 1050.0
    t.table.item(0, c_el).setText(f"{want}")
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    gate = next(x for x in stations.layout(s.project, el).stations if x.name == "Gate")
    assert stations.records(el)[gate.key].get("grade_by") == "elevation"
    assert float(t.table.item(0, c_el).text()) == pytest.approx(want)
    # a pulldown (the grade point) is a pulldown
    c_by = keys.index("grade_by")
    assert isinstance(t.table.cellWidget(0, c_by), QComboBox)
    # not a number: said, nothing changed
    t.table.item(1, c_el).setText("high")
    assert "isn't a number" in t.said.text()
    assert t.changed == 2
    # closed: the map and the panel brought up to date once
    seen = []
    monkeypatch.setattr(station_table.StationTable, "exec", lambda self: self.__dict__.update(changed=2))
    ops = d.lists["operations"].provider
    monkeypatch.setattr(ops, "stations_changed", lambda old, new, what: seen.append(what))
    station_table.open_for(d, el.GlobalId, ops)
    assert seen == ["2 station value(s) changed"]


@pytest.mark.parametrize("in_state", [False, True])
def test_stations_at_every_vertex_survive_an_edit_and_a_save(session, in_state):  # noqa: F811
    """Fen 261210 (a screenshot: every station "Deleted vertex" after he edited an Alignment and saved): an Alignment
    in Profile with a grade point at every vertex, then its line edited in QGIS (a vertex moved, one added) and
    saved: every station is still at its vertex."""
    from ridge_qgis.ridge_core import grading, stations

    s = session
    x0, y0 = _draw_linear(s)
    if in_state:
        s.set_state(s.new_state("Option A"))
        s.load_layers()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.set_operation_option(el.GlobalId, "LinearFillet", 10.0) if "LinearFillet" in grading.params(el) else None
    s.alignments.grade_at_vertices(el.GlobalId)
    s.load_layers()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    lay = stations.layout(s.project, el)
    assert len(lay.stations) == 3 and not any(st.problem for st in lay.stations)
    edits = [
        f"LINESTRINGZ({x0} {y0} 0, {x0 + 100} {y0} 0, {x0 + 110} {y0 + 80} 0)",  # the last vertex moved
        f"LINESTRINGZ({x0} {y0} 0, {x0 + 50} {y0 - 10} 0, {x0 + 100} {y0} 0, {x0 + 110} {y0 + 80} 0)",  # one added
        f"LINESTRINGZ({x0 - 5} {y0} 0, {x0 + 50} {y0 - 12} 0, {x0 + 100} {y0} 0, {x0 + 110} {y0 + 90} 0)",  # moved
    ]
    for wkt in edits:
        ll = s.layer("linears")
        f = next(ll.getFeatures())
        ll.startEditing()
        ll.changeGeometry(f.id(), QgsGeometry.fromWkt(wkt))
        s.save()
        s.load_layers()
        [el] = grading.elements(s.project, grading.LINEAR, s.sid)
        lay = stations.layout(s.project, el)
        lost = [st.ident for st in lay.stations if st.problem]
        assert not lost, (wkt, lost, stations.vertex_ids(el))


def test_an_edit_that_removes_a_stations_vertex_says_so(session):  # noqa: F811
    """Fen 261210: never silently: a station whose vertex an edit removed is named."""
    from ridge_qgis.ridge_core import grading

    s = session
    x0, y0 = _draw_linear(s)
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.alignments.grade_at_vertices(el.GlobalId)
    s.load_layers()
    ll = s.layer("linears")
    f = next(ll.getFeatures())
    ll.startEditing()
    ll.changeGeometry(f.id(), QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 100} {y0 + 80} 0)"))
    s.save()
    said = " ".join(s.grading_waiting())
    assert "lost their vertex in this edit (S2)" in said


def test_picking_another_station_leaves_the_panel_where_it_was(session):  # noqa: F811
    """Fen 261210: "When I change selections under Stations, its still refreshing and scrolling the panel up to
    operations"."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QScrollArea
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_linear(s)
    d = _panel(s)
    d.resize(480, 520)
    d.show()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.alignments.grade_at_vertices(el.GlobalId)
    d.refresh_ui()
    _pick_l1(d)
    for _ in range(5):
        QApplication.processEvents()
    sub = _stations(d)
    keys = [sub.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) for k in range(sub.tree.topLevelItemCount())]
    assert len(keys) >= 3
    sc = next(w for w in d.findChildren(QScrollArea) if w.isAncestorOf(sub))
    bar = sc.verticalScrollBar()
    d.resize(480, 300)
    QApplication.processEvents()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())  # (scrolled down to the Stations)
    QApplication.processEvents()
    at = bar.value()
    assert at > 0
    for key in (keys[1], keys[2], keys[0]):
        sub.select_id(key)
        for _ in range(5):
            QApplication.processEvents()
        assert bar.value() == at, key


@pytest.mark.parametrize("preview", [True, False])
def test_the_stations_follow_a_line_being_edited_before_refresh(session, preview):  # noqa: F811
    """Fen 261210 (a new iteration, an Alignment with stations): "before refresh the stations dont update". The
    station marks follow the line as it is being edited, as the rail preview does, with the preview on or off."""
    from ridge_qgis.ridge_core import grading

    s = session
    x0, y0 = _draw_linear(s)
    s.set_state(s.new_state("Iteration 3"))
    s.load_layers()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.alignments.grade_at_vertices(el.GlobalId)
    s.load_layers()
    d = _panel(s)
    s.rails.set_rail_preview(mode="rough" if preview else "off", pick={el.GlobalId})

    def marks():
        lyr = s.layer("stations")
        return sorted((round(f.geometry().centroid().asPoint().x(), 1), round(f.geometry().centroid().asPoint().y(), 1))
                      for f in lyr.getFeatures() if f["kind"] == "station")  # fmt: skip

    before = marks()
    ll = s.layer("linears")
    f = next(ll.getFeatures())
    ll.startEditing()
    ll.changeGeometry(
        f.id(), QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 100} {y0} 0, {x0 + 130} {y0 + 80} 0)")
    )
    d._update_rail_preview()  # (what the panel's timer does while you edit)
    after = marks()
    assert len(after) == len(before) == 3
    assert after != before and any(abs(x - (x0 + 130)) < 3 for x, _y in after)  # the last one went with its vertex


def test_spot_elevations_in_qgis(session):  # noqa: F811
    """Fen 261210: Labels › Spot elevations, below Section Views: a point clicked on the map is labelled with the
    elevation there, as a circle with a cross; one on a vertex follows it."""
    from ridge_qgis.rect_tool import PointTool

    s = session
    d = _panel(s)
    d.refresh_ui()
    keys = list(d.sections)
    assert keys.index("labels") > keys.index("sections") and d.sections["labels"].isAncestorOf(d.lists["spots"])
    oe, on, _oh = s.project.origin
    from types import SimpleNamespace

    PointTool.click_at(SimpleNamespace(stop=lambda: None, done=d.lists["spots"].provider.add_at), oe + 5.0, on + 5.0)
    [it] = d.lists["spots"].provider.items()
    assert it.info and it.info != "–" and not it.error
    lyr = s.layer("spot_elevations")
    assert lyr is not None and lyr.featureCount() == 1
    f = next(lyr.getFeatures())
    assert f["elevation"] == it.info and lyr.labelsEnabled()
    assert [sl.layerType() for sl in lyr.renderer().symbol().symbolLayers()] == ["SimpleMarker", "SimpleMarker"]
    _draw_linear(s)
    from ridge_qgis.ridge_core import grading

    lin = next(el for el in grading.elements(s.project) if grading.tag_of(el) == "L1")
    d.refresh_ui()
    g = s.spots.add_spot(op=lin.GlobalId, at="1")
    s.load_spot_elevations()
    assert lyr.featureCount() == 2 and "V1" in next(x for x in s.spots.spot_marks() if x.guid == g).what


def test_habitat_pattern_in_qgis(session):  # noqa: F811
    """0.47: Bio › Habitat Pattern: Settings first; Work out again fills the list and the layer."""
    s = session
    d = _panel(s)
    d.refresh_ui()
    lst = d.lists["habitat"]
    assert [it.id for it in lst.provider.items()] == ["settings"]
    lst.provider.action("settings", "habitat_work_out")
    assert s.habitat.habitat_view() is not None
    lst.provider.set_option("settings", "EdgeDepth", 50.0)
    from ridge_qgis.ridge_core import habitat

    assert habitat.settings(s.project)["EdgeDepth"] == 50.0


def test_stairs_seams_and_a_linked_building_in_qgis(session, tmp_path):  # noqa: F811
    """0.46 (Fen 261210): Stairs from the selected line; Merge where they meet with its seams layer; Link an
    architect's IFC in Structures with its layers' eyes."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("architects_ifc", Path(__file__).parents[2] / "core" / "tests"
                                                  / "architects_ifc.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _architects_ifc = mod._architects_ifc

    s = session
    d = _panel(s)
    d.refresh_ui()
    hs = d.lists["hardscape"].provider
    guid = hs._add("Stairs", coords=[(0.0, 0.0), (12.0, 0.0)], name="Steps", Width=4.0)
    el = s.project.model.by_guid(guid)
    assert el.is_a("IfcStair")
    keys = [f.key for f, _v in hs.options(guid).fields]
    assert "Rise" in keys and "Run" in keys and "Depth" in keys
    a = hs._add("Area", coords=[(30.0, 0.0), (50.0, 0.0), (50.0, 10.0), (30.0, 10.0)], name="Patio")
    hs._add("Area", coords=[(50.3, 2.0), (70.0, 2.0), (70.0, 8.0), (50.3, 8.0)], name="Path")
    assert d.merge_box is not None and not d.merge_box.isChecked()
    d.merge_box.setChecked(True)
    assert s.hardscape.hardscape_merge()[0] and s.layer("hardscape_seams") is not None
    assert s.layer("hardscape_seams").featureCount() >= 1
    del a
    oe, on, oh = s.project.origin
    mm = s.project.length_unit.metres * 1000.0
    (tmp_path / "arch").mkdir()
    path = _architects_ifc(tmp_path / "arch" / "House.ifc", (oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)
    prov = d.lists["buildings"].provider
    b = prov.link_model(str(path))
    assert b in [it.id for it in prov.items()]
    layers = prov.sublist(b, "linked_layers")
    rows = {it.id: it.shown for it in layers.items()}
    assert rows == {"A-WALL": True, "A-FURN": False}
    layers.set_shown("A-FURN", True)
    assert {it.id: it.shown for it in layers.items()}["A-FURN"] is True


def test_retaining_wall_in_the_add_menu_in_qgis(session):  # noqa: F811
    """0.48 (Fen 261211): Retaining wall beside Area and Alignment in Terrain Operations' + menu; the next
    Alignment drawn is a wall."""
    import numpy as np

    from ridge_qgis.ridge_core import grading, wallop

    s = session
    d = _panel(s)
    d.refresh_ui()
    prov = d.lists["operations"].provider
    prov._add_wall()
    assert s.alignments.pending_walls == 1
    el = grading.add_linear(s.project, np.array([[0.0, -20.0, 0.0], [0.0, 20.0, 0.0]]), name="Alignment")
    s.alignments.made_linear(el)
    assert wallop.is_wall(s.project.model.by_guid(el.GlobalId)) and s.alignments.pending_walls == 0
    kinds = {it.id: it.kind for it in prov.items()}
    assert kinds[el.GlobalId] == "Wall"


def test_exports_carets_and_labels_checkbox_in_qgis(session):  # noqa: F811
    """0.56 (Fen 261212): "Under General, at the bottom just above Advanced ... a carrot menu panel called
    "Exports" and move the DXF export ... and the AR exports to their own carrot submenus"; "can phases and design
    states under General have carrot menus so they can be minimized?"; "the "Labels" carrot menu should also have a
    check box toggle Like the rest"."""
    from types import SimpleNamespace

    from qgis.core import QgsProject
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QWidget
    from ridge_qgis.rect_tool import PointTool

    s = session
    d = _panel(s)
    d.refresh_ui()
    keys = list(d.sections)
    # (0.105.15, Fen 261222: Advanced always last; 0.105.18: Import's own Ridge Points between Import and it)
    assert keys.index("exports") == keys.index("advanced") - 3
    exports = d.sections["exports"]
    assert exports.isCollapsed()  # (closed at first)
    dxf = d.findChild(QgsCollapsibleGroupBox, "ridge_export_cad")
    ar = d.findChild(QgsCollapsibleGroupBox, "ridge_section_ar")
    assert dxf.title() == "Linework (DXF)" and ar.title() == "AR" and dxf.isCollapsed() and ar.isCollapsed()
    assert exports.isAncestorOf(dxf) and exports.isAncestorOf(ar)
    for name in ("ridge_row_cad_export", "ridge_cad_export_status", "ridge_row_office_crs", "ridge_office_crs_said"):
        assert dxf.isAncestorOf(d.findChild(QWidget, name)), name
    assert not d.sections["general"].isAncestorOf(dxf)
    # Phases and Design states: each list under a caret of its own in General, closed at first (0.105.31, Fen
    # 261223: "closed by default when you open the general panel"; open until then)
    for key, title in (("phases", "Phases"), ("states", "Iterations")):  # (0.105.40: their name)
        caret = d.findChild(QgsCollapsibleGroupBox, f"ridge_general_{key}")
        assert caret.title() == title and caret.isCollapsed()
        assert caret.isAncestorOf(d.lists[key]) and d.sections["general"].isAncestorOf(caret)
    # Labels' own checkbox: off, the spot elevations' layer is not shown (nothing is removed)
    oe, on, _oh = s.project.origin
    PointTool.click_at(SimpleNamespace(stop=lambda: None, done=d.lists["spots"].provider.add_at), oe + 5.0, on + 5.0)
    lyr = s.layer("spot_elevations")
    node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id())
    box = d.sections["labels"]
    assert box.isCheckable() and box.isChecked() and node.itemVisibilityChecked()
    box.setChecked(False)
    assert not node.itemVisibilityChecked() and lyr.featureCount() == 1
    box.setChecked(True)
    assert node.itemVisibilityChecked()


def test_an_alignments_vehicle_in_qgis_its_path_on_the_map_and_lib_vehicles(session):
    """0.105.29 (Fen 261222: Lib › Vehicles, "a Vehicle setting on each Alignment shown with the rail preview"). Lib
    has the Vehicles list (Ridge's two); an Alignment's options offer Vehicle; with one set, the rail preview layer
    has its path as a rail of its own (styled apart), and what was found is said in its options."""
    from ridge_qgis.ridge_core import grading, vehicles

    s = session
    _draw_linear(s)
    d = _panel(s)
    lst = d.lists["vehicles"]
    names = [lst.tree.topLevelItem(k).text(1) for k in range(lst.tree.topLevelItemCount())]
    assert names == [v["name"] for v in vehicles.defaults()]
    el = next(e for e in grading.elements(s.project, sid=s.sid) if s._takes_vehicle(e))
    g = el.GlobalId
    assert "Vehicle" in [f.key for f, _v in s.operation_options(g).fields]
    s.set_operation_option(g, "Vehicle", "fire")
    s.rails.set_rail_preview("precise", {g})
    s.load_rail_preview()
    rails = {f["rail"] for f in s.layer("rail_preview").getFeatures()}
    assert {"BaseEdge", "VehiclePath"} <= rails
    r = s.layer("rail_preview").renderer()
    assert "VehiclePath" in [c.value() for c in r.categories()] and "VehicleOver" in [
        c.value() for c in r.categories()
    ]
    said = [x for x in s.operation_options(g).lines if x.startswith("Fire apparatus")]
    assert said and ("too tight" in said[0] or "fits" in said[0] or "leaves" in said[0])
    s.set_operation_option(g, "Vehicle", "")
    s.load_rail_preview()
    assert "VehiclePath" not in {f["rail"] for f in s.layer("rail_preview").getFeatures()}
