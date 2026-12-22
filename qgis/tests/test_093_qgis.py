"""0.93.0 (Fen 261217): Solar Clearing in QGIS: a clearing of the Solar kind, Work out, each tree's button; a point
cloud's trees cut by their TreeID (a filter on the layer, as Show scanned trees as Plants does)."""

import json

from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsRectangle, QgsVectorLayer
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_solar_clearing_in_qgis(session):  # noqa: F811
    from ridge_qgis.ridge_core import clearing, panel, phases, plants, states
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    p.set_site_latlon(42.0, -72.0)
    oe, on, _ = p.origin
    oak = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    g = GradeSampler(p, s.sid)
    south = plants.place_plant(p, oak, -50.0, -72.0, g, sid=states.BASE)
    p.set_pset(south, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    d = _panel(s)
    d.refresh_ui()
    lyr = QgsVectorLayer("Polygon?crs=EPSG:6590", "Garden", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(oe - 60, on - 50, oe - 40, on - 30)))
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
    lst.provider.set_option(guid, "Kind", "solar")
    lst.provider.set_option(guid, "SunHours", 12.0)
    v = lst.provider.options(guid)
    assert {f.key for f, _v in v.fields} >= {"Kind", "FromMonth", "ToMonth", "SunHours"}
    pid = phases.phase_of_state(p, s.sid)
    # (0.105.15, Fen 261222: worked out by itself, "until I hit refresh": nothing cut, nothing cleared before it)
    # (0.105.21, Fen 261222: "isn't automatically doing the cutting prior to refresh": its trees at Refresh too)
    assert clearing.cuts(p.model.by_guid(guid)) == [] and clearing.stale(p.model.by_guid(guid))
    s.clearings.work_out_stale()  # (what Refresh does)
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"] and clearing.held(p)
    assert plants.status_in(p, south, pid) != "Remove"
    s.refresh()
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"] and not clearing.held(p)
    assert plants.status_in(p, south, pid) == "Remove"
    lst.provider.action(guid, "solar_work_out")  # (and again by its button)
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"]
    v = lst.provider.options(guid)
    assert [a for a, _l in v.buttons if a.startswith("solar_")] == []  # (0.105.16: no button at all)
    lst.provider.action(guid, f"solar_cut:plant:{south.GlobalId}")  # (a tree kept after all, by its key)
    assert plants.status_in(p, south, pid) == "Remove"  # (still: kept from the next Refresh on)
    s.refresh()
    assert plants.status_in(p, south, pid) != "Remove"
    assert panel.TIPS["solar_work_out"] and "Solar: 0 trees cut" in [it.note for it in lst.provider.items()]


def test_a_clouds_cut_trees_left_out_by_a_filter(session, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import clearing, phases

    s = session
    p = s.project
    pid = phases.phase_of_state(p, s.sid)
    import shapely

    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    p.set_pset(el, clearing.PSET, {"Cut": json.dumps(["cloud:CLOUD:7", "cloud:CLOUD:9"])})
    clearing._CACHE.clear()

    class Attr:
        def __init__(self, n):
            self.n = n

        def name(self):
            return self.n

    class Layer:
        sub = ""

        def attributes(self):
            class A:
                def attributes(_self):
                    return [Attr("TreeID"), Attr("X")]

            return A()

        def subsetString(self):
            return self.sub

        def setSubsetString(self, v):
            self.sub = v
            return True

        def name(self):
            return "Scan"

    lyr = Layer()
    monkeypatch.setattr(s.scan, "scan_hidden_trees", lambda: {})
    s._tree_points(lyr, "CLOUD")
    assert lyr.sub == "TreeID NOT IN (7,9)"
    s._tree_points(lyr, "OTHER")
    assert lyr.sub == ""
