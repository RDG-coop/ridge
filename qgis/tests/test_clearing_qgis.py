"""Clearing in QGIS (0.31, Fen 261205): a polygon selected in any layer, then +; the plants of the types
ticked inside are removed from its phase on; its outline drawn in a layer of its own."""

from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsRectangle, QgsVectorLayer
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_clearing_over_a_selected_polygon(session, monkeypatch):  # noqa: F811
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel, phases, plants, states
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    oe, on, _ = p.origin
    oak = plants.add_species(p, "Quercus alba", "White oak")
    plants.set_plant_type(p, oak, "Tree")
    g = GradeSampler(p, s.sid)
    inside = plants.place_plant(p, oak, -40.0, -40.0, g, sid=states.BASE)
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["clearing"].title() == panel.section("clearing").title
    lyr = QgsVectorLayer("Polygon?crs=EPSG:6590", "Woods", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(oe - 60, on - 60, oe - 20, on - 20)))
    lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    lyr.selectAll()

    class Iface:
        def activeLayer(self):
            return lyr

    d.iface = Iface()
    lst = d.lists["clearing"]
    guid = lst.provider.add()
    d.iface = None  # (the stand-in has no map: Refresh below asks for none)
    assert guid and [it.name for it in lst.provider.items()] == ["Woods"]
    pid = phases.phase_of_state(p, s.sid)
    # (0.105.15, Fen 261222: "it shouldn't do any actual clearing operations until I hit refresh")
    assert plants.status_in(p, inside, pid) != "Remove"
    assert s.layer("clearings") is not None and s.layer("clearings").featureCount() == 1  # (its outline at once)
    s.refresh()
    assert plants.status_in(p, inside, pid) == "Remove"
    lst.provider.set_option(guid, "ClearTree", False)
    assert plants.status_in(p, inside, pid) == "Remove"
    s.refresh()
    assert plants.status_in(p, inside, pid) != "Remove"
    # 0.105.15 (Fen 261222: clearings "should be able to be drawn (point by point for irregular polygon, not
    # square) ... and these should always be editable, adding, removing points"): drawn corner by corner from the +,
    # and its layer edited as any other: an outline reshaped, a new polygon a new clearing, at Refresh
    from ridge_qgis.ridge_core import clearing

    five = [(oe - 10, on - 10), (oe + 20, on - 12), (oe + 30, on + 5), (oe + 5, on + 25), (oe - 12, on + 8)]
    drawn = lst.provider.add_corners(five)
    assert drawn and len(clearing.outline(p.model.by_guid(drawn)).exterior.coords) == 6  # (five corners, closed)
    cl = s.layer("clearings")
    assert not cl.readOnly() and cl.featureCount() == 2
    fid = next(f.id() for f in cl.getFeatures() if f["ridge_guid"] == guid)
    cl.startEditing()
    cl.changeGeometry(fid, QgsGeometry.fromRect(QgsRectangle(oe - 60, on - 60, oe - 50, on - 50)))  # (off the oak)
    new = QgsFeature(cl.fields())
    new.setGeometry(QgsGeometry.fromRect(QgsRectangle(oe + 40, on + 40, oe + 60, on + 60)))
    new.setAttributes(["By the brook", None, None])
    cl.addFeature(new)
    s.apply_edits()
    assert round(clearing.outline(p.model.by_guid(guid)).area) == 100
    assert (
        sorted(it.name for it in s.kept_items("clearing"))[0] == "By the brook" and len(s.kept_items("clearing")) == 3
    )
    for it in list(s.kept_items("clearing")):
        if it.id != guid:
            s.kept_remove("clearing", it.id)
    s.load_clearings()
    lst.provider.set_option(guid, "ClearTree", True)
    monkeypatch.setattr(panel_qt, "ask", lambda *a: True)
    lst.provider.remove(guid)
    assert lst.provider.items() == [] and s.layer("clearings").featureCount() == 0


def test_a_solar_clearings_lines_on_the_map(session):  # noqa: F811
    """0.105.15 (Fen 261222: "in QGIS some kind of flat approximation ... like my 'rail preview' style"; "an outline
    where the solar banana 'daylights' the last bit of canopy"; "one for when it clears point clouds too"): the solar
    banana flat on the map when asked for, and the limits of clearing (the trees', the point cloud's), each a
    display layer of its own; gone when not wanted."""
    import json

    import shapely
    from ridge_qgis.ridge_core import clearing

    s = session
    p = s.project
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.load_clearings()
    assert s.layer("solar_banana") is None and s.layer("clearing_limits") is None
    s.kept_set_option("clearing", guid, "ShowBanana", True)
    found = [{"key": "cloud:C:7", "name": "Tree 7", "hours": 1.0, "xy": [10.0, -60.0]}]
    p.set_pset(el, clearing.PSET, {"Found": json.dumps(found), "Cut": json.dumps(["cloud:C:7"]),
                                   "CloudLimit": shapely.box(-5, -40, 25, 30).wkt})  # fmt: skip
    clearing._CACHE.clear()
    s.load_clearings()
    banana = s.layer("solar_banana")
    labels = {f["label"] for f in banana.getFeatures()}
    assert {"Apr", "Sep", "noon"} <= labels and any(f["kind"] == "sweep" for f in banana.getFeatures())
    # 0.105.20 (Fen 261222): each month's line its color, summer to winter, as Blender's; its labels' size
    months = {f["label"]: f["colour"] for f in banana.getFeatures() if f["kind"] == "month"}
    assert months["Jun"] == "#FFD126" and len(set(months.values())) == 6
    s.kept_set_option("clearing", guid, "LabelSize", 200)
    s.load_clearings()
    assert {f["size"] for f in s.layer("solar_banana").getFeatures()} == {2.0}
    from qgis.core import Qgis, QgsPalLayerSettings

    try:  # (its months and hours along the lines: round a point, QGIS drew none of them on a line)
        along = Qgis.LabelPlacement.Line
    except AttributeError:  # QGIS 3.34
        along = QgsPalLayerSettings.Line
    assert s.layer("solar_banana").labeling().settings().placement == along
    # 0.105.48 (Fen 261224: "a toggle for clearing labels ... at the top of the clearing panel above the list"):
    # off, the banana's lines stay and none of them is labelled, however often it is drawn again
    from test_session import _panel

    d = _panel(s)
    d.refresh_ui()
    assert d.clearing_labels.isChecked() and s.layer("solar_banana").labelsEnabled()
    d.clearing_labels.setChecked(False)
    assert not s.clearings.labels_shown() and not s.layer("solar_banana").labelsEnabled()
    s.load_clearings()
    assert not s.layer("solar_banana").labelsEnabled() and s.layer("solar_banana").featureCount() > 0
    d.refresh_ui()
    assert not d.clearing_labels.isChecked()
    d.clearing_labels.setChecked(True)
    assert s.clearings.labels_shown() and s.layer("solar_banana").labelsEnabled()
    limits = s.layer("clearing_limits")
    # 0.105.19: each limit in its own color, as wide as Interface › Lines says
    from ridge_qgis.ridge_core import linework

    def widths():
        return [c.symbol().symbolLayer(0).strokeWidth() for c in limits.renderer().categories()]

    # (0.105.45: and the Secondary's limit and the four steps of solar access, each a kind of line of its own)
    assert widths() == [1.75, 1.75, 1.75, 1.25, 1.25, 1.25, 1.25]
    linework.set_weight(s.project, "clearing_limit_cloud", "mm", 0.8)
    s.load_clearings()
    assert widths()[:2] == [1.75, 0.8]
    # (0.105.25: the trees' limit is a ring round the clearing and one round each cut tree standing apart: a feature
    # each, of the one label)
    assert sorted({f["label"] for f in limits.getFeatures()}) == ["Limit of clearing: point cloud",
                                                                  "Limit of clearing: trees"]  # fmt: skip
    s.kept_set_option("clearing", guid, "ShowBanana", False)
    s.load_clearings()
    assert s.layer("solar_banana").featureCount() == 0
    s.kept_remove("clearing", guid)
    s.load_clearings()
    assert s.layer("clearing_limits").featureCount() == 0


def test_the_hours_of_sun_map_on_the_map(session):  # noqa: F811
    """0.105.17 (Fen 261222: "Hours-of-sun heat map on the ground for a solar clearing"; "all programs should have
    the exact same features"): squares over the clearing, each its hours and their color; gone when switched off."""
    import shapely

    s = session
    p = s.project
    if p.site_latlon() is None:
        p.set_site_latlon(42.4, -72.6)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.load_clearings()
    assert s.layer("solar_sun") is None
    s.kept_set_option("clearing", guid, "SunMap", "period")
    s.load_clearings()
    lyr = s.layer("solar_sun")
    feats = list(lyr.getFeatures())
    assert len(feats) > 20 and all(0.0 <= f["hours"] <= 24.0 and f["colour"].count(",") == 3 for f in feats)
    s.kept_set_option("clearing", guid, "SunMap", "")
    s.load_clearings()
    assert s.layer("solar_sun").featureCount() == 0
    s.kept_remove("clearing", guid)


def test_a_clearings_switch_eye_and_arrows_in_qgis(session):  # noqa: F811
    """0.105.17 (Fen 261222: "turn their process on and off and their eye on and off independently ... up and down
    arrows ... design state specific"; "all programs should have the exact same features")."""
    import shapely
    from ridge_qgis.ridge_core import clearing, states

    s = session
    p = s.project
    d = _panel(s)
    d.refresh_ui()
    lst = d.lists["clearing"]
    assert lst.can_move
    a = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "First")
    b = s.clearings.add_clearing(shapely.box(40, 40, 60, 60), "Second")
    assert [it.name for it in lst.provider.items()] == ["First", "Second"]
    lst.provider.move(b, -1)
    assert [it.name for it in lst.provider.items()] == ["Second", "First"]
    assert all(it.shown for it in lst.provider.items())
    lst.provider.set_shown(a, False)
    assert [it.shown for it in lst.provider.items()] == [True, False] and not s.clearings.shown(p.model.by_guid(a))
    lst.provider.set_option(a, "SwitchedOn", False)
    assert not clearing.enabled(p, p.model.by_guid(a))
    # (0.105.18, Fen 261222: "Switch as checkbox in the row"): the row's own checkbox is the same switch
    assert lst.checks and [it.on for it in lst.provider.items()] == [True, False]
    lst.provider.set_on(a, True)
    assert clearing.enabled(p, p.model.by_guid(a)) and all(it.on for it in lst.provider.items())
    lst.provider.set_on(a, False)
    assert not clearing.enabled(p, p.model.by_guid(a))
    it1 = states.create_state(p, "Iteration 1", s.sid)
    base = s.sid
    s.sid = it1
    assert [it.name for it in lst.provider.items()] == ["Second", "First"]
    s.kept_remove("clearing", b)
    assert [it.name for it in lst.provider.items()] == ["First"]
    s.sid = base
    assert [it.name for it in lst.provider.items()] == ["Second", "First"]
    for g in (a, b):
        s.kept_remove("clearing", g)
