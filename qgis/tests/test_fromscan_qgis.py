"""From the Point Cloud Plugin in QGIS (0.32, Fen 261206: "a carrot menu under the point clouds menu"): choose
the plugin's GeoPackage, bring in its trees and buildings; the buildings' outlines in a layer of their own, a
phase that demolishes one, what to check said."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_trees_and_buildings_from_the_point_cloud_plugin(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import fromscan, panel, phases
    from ridge_qgis.ridge_core.fromscan_sample import sample

    s = session
    from qgis.PyQt.QtCore import QSettings

    # (QGIS remembers the file chosen for an IFC by its path; pytest gives a new run the paths of an old one)
    QSettings().remove("ridge/scan_file")
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_pcc.gpkg", oe - 150, on - 150, oz)
    d = _panel(s)
    d.refresh_ui()
    box = d.sections["from_scan"]
    assert box.title() == panel.section("from_scan").title and box.parent() is not None
    assert d.scan_file_label.text() == panel.LABELS["scan_none"] and not d.scan_btns["trees"].isEnabled()
    assert d.use_scan_file(gp)
    assert d.scan_file_label.text() == "site_pcc.gpkg" and "2 trees, 1 building" in d.scan_info.text()
    got = d.bring_in_scan("trees")
    assert got.added == 2 and len(fromscan.scanned(s.project, "tree")) == 2
    fromscan.set_settings(s.project, buildings_as="ifc")  # (0.100.0: light by default; its windows and doors here)
    got = d.bring_in_scan("buildings")
    assert got.added == 1 and "Buildings: 1 added" in d.scan_info.text()
    lyr = s.layer("buildings")
    assert lyr is not None and lyr.featureCount() == 1 and not lyr.readOnly()  # (0.91.0: moved and turned here)
    f = next(lyr.getFeatures())
    assert f["windows"] == 1 and f["doors"] == 1
    assert abs(f.geometry().area() - 600.0) < 6.0  # (30 x 20 ft: the outside faces)
    assert "confidence 0.30" in d.scan_check.text()
    lst = d.lists["buildings"]
    (it,) = lst.provider.items()
    pid = phases.phase_of_state(s.project, s.sid)
    first = phases.phases(s.project)[0]["id"]
    # (0.105.55: demolished in this phase, it is gone from it; it was "demolished in the first: gone after it")
    lst.provider.set_option(it.id, "BuildingDemolished", pid)
    assert lst.provider.items()[0].info == phases.phase(s.project, pid)["name"]
    if pid != first:
        assert s.layer("buildings").featureCount() == 0
    lst.provider.set_option(it.id, "BuildingDemolished", panel.KEEP_BUILDING)
    assert s.layer("buildings").featureCount() == 1
    monkeypatch.setattr(panel_qt, "ask", lambda *a: True)
    lst.provider.remove(it.id)
    # (0.105.55: removed in a phase after the one it was built in, it is demolished there: not drawn, still the
    # earlier phase's, its row saying so; in the phase it was built in it is gone from the project)
    if pid != first:
        assert s.layer("buildings").featureCount() == 0
        assert [x.info for x in lst.provider.items()] == [phases.phase(s.project, pid)["name"]]
    else:
        assert lst.provider.items() == [] and s.layer("buildings").featureCount() == 0


def test_section_views_main_switch_hides_the_section_lines(session):  # noqa: F811
    """Fen 261206: "a main toggle at the top of the section panel" (both apps)."""
    from qgis.core import QgsProject

    s = session
    d = _panel(s)
    oe, on, _oz = s.project.origin
    s.sections.add_section((0.0, 0.0), (50.0, 0.0))
    s.load_layers() if hasattr(s, "load_layers") else None
    d.refresh_ui()
    box = d.sections["sections"]
    assert box.isCheckable() and not box.isChecked() and s.sections.sections_on is False  # 0.38: off at first
    box.setChecked(True)
    assert s.sections.sections_on is True
    box.setChecked(False)
    assert s.sections.sections_on is False
    lyr = s.layer("section_lines")
    if lyr is not None:
        assert not QgsProject.instance().layerTreeRoot().findLayer(lyr.id()).itemVisibilityChecked()
    box.setChecked(True)
    assert s.sections.sections_on is True


def test_ridge_points_and_structures_in_qgis(session, tmp_path):  # noqa: F811
    """0.33 (Fen 261206): From Ridge Points (renamed): which trees are brought in, and Show scanned trees as (the
    project's settings, as Blender has them); Structures lists every building, + makes one in the IFC, the eye
    hides one; Add selected says plainly what QGIS can't pick (walls are picked in Blender)."""
    from ridge_qgis.ridge_core import fromscan, panel, structures
    from ridge_qgis.ridge_core.fromscan_sample import sample

    s = session
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    d = _panel(s)
    d.refresh_ui()
    assert d.sections["from_scan"].title() == "Ridge Points"  # (0.105.18: under General › Import)
    assert d.sections["structures"].title() == "Structures" and "buildings" in d.lists
    assert d.use_scan_file(gp)
    d.scan_min_height.setValue(10.0)
    d.scan_min_height.editingFinished.emit()
    assert fromscan.settings(s.project)["min_height"] == 10.0
    got = d.bring_in_scan("trees")
    assert got.added == 2 and got.left_out == 1 and "1 left out" in d.scan_info.text()
    # 0.105.23 (Fen 261222: "there should just be a default that can be changed"): Trees come in as, the one in use
    # first; another species picked is what the scan's trees come in as from then on
    from ridge_qgis.ridge_core import plants

    forest = fromscan.tree_species(s.project)
    oak = plants.add_species(s.project, "Scan oak")
    d.refresh_ui()
    assert d.scan_trees_as.itemData(0) == forest.GlobalId and d.scan_trees_as.currentIndex() == 0
    d.scan_trees_as.setCurrentIndex(d.scan_trees_as.findData(oak.GlobalId))
    d.scan_trees_as.activated.emit(d.scan_trees_as.currentIndex())
    assert fromscan.tree_species(s.project) == oak and d.scan_trees_as.itemData(0) == oak.GlobalId
    count = s.layer("plants").featureCount()
    d.scan_show.setCurrentIndex(d.scan_show.findData("points"))
    d.scan_show.activated.emit(d.scan_show.currentIndex())
    assert fromscan.settings(s.project)["show"] == "points"
    # (0.105.15, Fen 261222: "it shows nothing": with no point cloud to show them as, said, and the plants stay)
    assert s.layer("plants").featureCount() == count
    assert fromscan.tree_filter({2, 1}) == "TreeID NOT IN (1,2)" and fromscan.tree_filter(()) == ""
    # Structures
    d.bring_in_scan("buildings")
    lst = d.lists["buildings"]
    lst.provider.add()
    notes = sorted(i.note for i in lst.provider.items())
    assert notes == ["Ridge Points", "made here"]
    new = next(i for i in lst.provider.items() if i.note == "made here")
    assert s.project.model.by_guid(new.id).is_a("IfcBuilding")
    scan = next(i for i in lst.provider.items() if i.note == "Ridge Points")
    assert s.layer("buildings").featureCount() == 1
    lst.provider.set_shown(scan.id, False)
    assert structures.hidden(s.project.model.by_guid(scan.id)) and s.layer("buildings").featureCount() == 0
    said = d.add_selected_to_building()
    assert said is None  # (nothing selected: said, and nothing done)
    # (0.71.0: the building's own button, above its Layers)
    assert ("structure_add", panel.LABELS["structure_add"]) in lst.provider.options(new.id).buttons
