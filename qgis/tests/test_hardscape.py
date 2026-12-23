"""Hardscape in QGIS (0.12, Fen 261123): the list, adding one that follows a Linear, its options
(layers, width, offset), its outline layer colored by its top layer, and an iteration's copy."""

from qgis.PyQt.QtWidgets import QApplication
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)
from test_stations import _draw_linear
from sitecoords import E, N  # (the test site, by distance from its corner)


def test_hardscape_follows_a_linear_and_shows_its_layers(session):  # noqa: F811
    from ridge_qgis.ridge_core import hardscape, states

    s = session
    _draw_linear(s)
    d = _panel(s)
    assert "hardscape" in d.sections and d.sections["hardscape"].title() == "Hardscape"
    prov = d.lists["hardscape"].provider
    guid = prov._add("Linear", "L1", "Path")
    QApplication.processEvents()
    lst = d.lists["hardscape"]
    assert lst.tree.topLevelItemCount() == 1 and lst.tree.topLevelItem(0).text(4) == "H1"
    el = s.project.model.by_guid(guid)
    assert hardscape.params(el)["Follows"] == "L1" and el.Name == "Path paving"
    view = s.hardscape.hardscape_options(guid)
    vals = {f.key: v for f, v in view.fields}
    assert vals["Follows"] == "L1" and "Layer1" not in vals  # (0.43: layers in Lib > Assemblies only)
    assert any(x.startswith("Its own layers: Stone dust") and "4 in" in x for x in view.lines)
    assert ("assembly_from_own", "Make an assembly of its layers") in view.buttons
    follows = next(f for f, _v in view.fields if f.key == "Follows")
    assert ("L1", "L1  Path") in follows.choices and follows.choices[0][0] == ""
    assert any("sq ft" in x for x in view.lines)
    # the outline layer, coloured by the top layer
    lyr = s.layer("hardscape")
    assert lyr is not None and lyr.featureCount() == 1 and lyr.readOnly()
    f = next(lyr.getFeatures())
    assert f["id"] == "H1" and f["material"] == "Stone dust" and f["colour"].count(",") == 3
    area0 = f.geometry().area()
    assert area0 > 100  # 180 ft of a 6 ft path's base
    # its options: a layer changed, a width of its own
    prov.set_option(guid, "Layer1", "Concrete")
    prov.set_option(guid, "Width", 3.0)
    assert hardscape.layers(s.project, el)[0][0] == "Concrete"
    f = next(s.layer("hardscape").getFeatures())
    assert f["material"] == "Concrete" and f.geometry().area() < area0
    # in an iteration: a change is a copy with the same id
    it = s.new_state("Iteration 1")
    s.set_state(it)
    d.refresh_ui()
    prov.set_option(guid, "Offset", 1.0)
    [copy] = hardscape.elements(s.project, s.sid)
    assert copy.GlobalId != guid and hardscape.tag_of(copy) == "H1" and hardscape.params(copy)["Offset"] == 1.0
    assert hardscape.params(el)["Offset"] == 0.0 and hardscape.elements(s.project, states.BASE) == [el]


def test_landfx_drawing_plants_type_and_status(session, monkeypatch):  # noqa: F811
    """0.13 (Fen 261123): a LandFX drawing's plants come in with their kinds; each kind's Type is a
    column; status is set from this phase on for the selected plants (a Remove: gone later)."""
    from ridge_qgis.ridge_core import landfx_dwg, plants

    s = session
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    pls = [landfx_dwg.DwgPlant("Fagus sylvatica", "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.",
                               "", "TREES", 25.0, x0 + dx, y0, 0.0, "LP-TREE") for dx in (0.0, 30.0)]  # fmt: skip
    pls.append(landfx_dwg.DwgPlant("Athyrium", "ATH FI2", "Ferns/Grasses", "Athyrium", "Lady Fern",
                                   "1 gal.", "", "SHRUBS", 2.0, x0 + 5, y0 + 5, 0.0, "LP-SHRB"))  # fmt: skip
    monkeypatch.setattr(landfx_dwg, "read", lambda path: (pls, {"origin": 0, "unit": 1.0}))
    msg = s.plants.import_landfx_dwg("plan.dwg")
    assert msg.startswith("3 plants of 2 kinds placed")
    s.load_layers()
    s.plants.plant_browser.open_all = True  # (0.29: the list starts with only the types; here, every species)
    d = _panel(s)
    lst = d.lists["plants"]
    rows = {
        lst.tree.topLevelItem(k).text(1).strip(" ▾▸"): lst.tree.topLevelItem(k).text(4)
        for k in range(lst.tree.topLevelItemCount())
    }
    assert rows["Fagus sylvatica"] == "Tree" and rows["Athyrium"] == "Forb"
    assert lst.tree.headerItem().text(4) == "Type"
    lyr = s.layer("plants")
    beech = [f for f in lyr.getFeatures() if f["species"] == "Fagus sylvatica"]
    assert {f["type"] for f in beech} == {"Tree"} and {f["status"] for f in beech} == {"New"}
    lyr.selectByIds([beech[0].id()])
    t = plants.species_types(s.project)["Fagus sylvatica"]
    # status: the Status dropdown (Fen 261125: not four buttons), for the selected plants
    lst.provider.set_option(t.GlobalId, "PlantStatus", "Remove")
    lyr = s.layer("plants")
    # (0.102.0, Fen 261220: a plant removed in a phase is gone in that phase: not drawn, its Remove kept)
    assert sorted(f["status"] for f in lyr.getFeatures() if f["species"] == "Fagus sylvatica") == ["New"]
    pid = s.phase_id()
    assert sorted(plants.status_in(s.project, e, pid) for e in plants.plants_of(s.project, t)) == ["New", "Remove"]
    lst.provider.set_option(t.GlobalId, "RidgeType", "Shrub")
    assert plants.plant_type(t) == "Shrub"


def test_the_plants_table_status_eye_picking_labels_and_plan_symbols(session, monkeypatch):  # noqa: F811
    """Fen 261125: the plants' table with an eye, show all at the top and a Status column; the four
    status buttons a Status dropdown just under the list; picking a plant selects its plants; Plant
    Labels at the top; on the plan an empty circle for Existing and a plus for New, inside the
    plant's outline (its Complex model's, when it has one)."""
    import numpy as np

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import landfx_dwg, panel, plantmodels, plants

    s = session
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    pls = [landfx_dwg.DwgPlant("Fagus sylvatica", "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.",
                               "", "TREES", 25.0, x0 + dx, y0, 0.0, "LP-TREE") for dx in (0.0, 30.0, 60.0)]  # fmt: skip
    pls.append(landfx_dwg.DwgPlant("Athyrium", "ATH FI2", "Ferns/Grasses", "Athyrium", "Lady Fern",
                                   "1 gal.", "", "SHRUBS", 2.0, x0 + 5, y0 + 5, 0.0, "LP-SHRB"))  # fmt: skip
    monkeypatch.setattr(landfx_dwg, "read", lambda path: (pls, {"origin": 0, "unit": 1.0}))
    s.plants.import_landfx_dwg("plan.dwg")
    s.load_layers()
    s.plants.plant_browser.open_all = True  # (0.29: the list starts with only the types; here, every species)
    d = _panel(s)
    lst = d.lists["plants"]
    t = plants.species_types(s.project)["Fagus sylvatica"]
    fern = plants.species_types(s.project)["Athyrium"]
    hd = lst.tree.header()
    assert lst.tree.headerItem().text(5) == "Status" and not lst.tree.isColumnHidden(5)
    assert hd.visualIndex(5) == hd.visualIndex(1) + 1  # just after the name
    assert "show_all" in lst.buttons and not lst.tree.isColumnHidden(2)

    def row(guid):
        return next(lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())
                    if lst.tree.topLevelItem(k).data(1, 256) == guid)  # fmt: skip

    assert row(t.GlobalId).text(5) == "New"
    # picking it selects its three plants on the map
    lst.select_id(t.GlobalId)
    lst._selected()
    lyr = s.layer("plants")
    assert sorted(f["species"] for f in lyr.selectedFeatures()) == ["Fagus sylvatica"] * 3
    # its Status just under the list: Existing for all three (they're all selected)
    lst.provider.set_option(t.GlobalId, "PlantStatus", "Existing")
    assert row(t.GlobalId).text(5) == "Existing"
    lyr = s.layer("plants")
    lyr.selectByIds([next(f.id() for f in lyr.getFeatures() if f["species"] == "Fagus sylvatica")])
    lst.provider.set_option(t.GlobalId, "PlantStatus", "Kill")
    assert row(t.GlobalId).text(5) == "Mixed" and "2 Existing, 1 Kill" in row(t.GlobalId).toolTip(5)
    assert s.plants.plant_options(t.GlobalId).fields[1][1] == panel.MIXED  # (0.105.21: under its Species)
    # the plan: a plus (Existing: Fen 261203), a small circle (New), an x (Kill), inside the outline; the outline
    # and its lines shapes in their own layers (0.104.1, the outside review of 0.102.0: ten times quicker to draw)
    from qgis.core import QgsGeometry

    def outline_of(species):
        guids = {f["ridge_guid"] for f in s.layer("plants").getFeatures() if f["species"] == species}
        return next(f.geometry() for f in s.layer("plant_outlines").getFeatures() if f["ridge_guid"] in guids)

    marks = {f["status"]: f["ridge_guid"] for f in s.layer("plants").getFeatures()}
    shapes = {f["ridge_guid"]: f.geometry() for f in s.layer("plant_outlines").getFeatures()}
    assert set(marks) == {"Existing", "Kill", "New"} and all(shapes[g].area() > 0 for g in marks.values())
    assert s.layer("plant_outlines").featureCount() == s.layer("plants").featureCount()
    assert s.layer("plant_outlines").readOnly() and s.layer("plant_lines").readOnly()
    assert styles.STATUS_MARKS["Existing"] == "cross" and styles.STATUS_MARKS["New"] == "circle"
    sym = s.layer("plants").renderer().symbol()
    assert sym.symbolLayerCount() == 1 and sym.symbolLayer(0).layerType() == "SimpleMarker"  # (no text read)
    # in map units: it stays the canopy's size as you zoom (Fen 261203)
    # 0.29 (Fen 261205): "the trunks are far too big": the canopy's width over 60, with a small least size
    from qgis.core import QgsExpression, QgsExpressionContext, QgsExpressionContextUtils

    expr = sym.symbolLayer(0).dataDefinedProperties().property(styles.symbol_property("Size")).expressionString()
    assert expr == styles.MARK_SIZE_EXPRESSION
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(lyr))
    sizes = set()
    for f in lyr.getFeatures():
        ctx.setFeature(f)
        sizes.add(round(float(QgsExpression(expr).evaluate(ctx)), 4))
    assert sizes and all(styles.MARK_MIN <= x < styles.MARK_SIZE for x in sizes)
    assert styles.mark_size(30.0) == 0.5 and styles.mark_size(3.0) == styles.MARK_MIN
    assert sym.symbolLayer(0).sizeUnit() == __import__("qgis.core", fromlist=["Qgis"]).Qgis.RenderUnit.MapUnits
    # with a Complex model, its outline is the plan
    ring = np.array([[-4.0, -3.0], [5.0, -3.0], [5.0, 4.0], [-4.0, 4.0]])
    plantmodels.set_footprint(s.project, t, ring)
    s.project._set_pset(t, "Ridge_PlantType", {"HasComplexModel": True})
    s.load_plants()
    g = outline_of("Fagus sylvatica")
    assert abs(g.area() - 63.0 * s.project.map_scale**2) < 0.5
    # its plan symbol (Fen 261202): spokes from the trunk to the outline, chosen in its options
    s.plants.set_plant_option(t.GlobalId, "PlanSymbol", "spokes")
    s.load_plants()
    beech = {f["ridge_guid"] for f in s.layer("plants").getFeatures() if f["species"] == "Fagus sylvatica"}
    lines = next(f.geometry() for f in s.layer("plant_lines").getFeatures() if f["ridge_guid"] in beech)
    assert lines.constGet().numGeometries() == 8
    # the eye: a plant's plants hidden, kept in the IFC; show all
    lst.show_item(fern.GlobalId, False)
    assert s.item_hidden("plants", fern.GlobalId)
    assert not [f for f in s.layer("plants").getFeatures() if f["species"] == "Athyrium"]
    assert s.layer("plant_outlines").featureCount() == s.layer("plants").featureCount()  # (its outline gone too)
    lst.show_all()  # (something shows: all hidden)
    lst.show_all()  # (nothing shows: all shown)
    assert not s.item_hidden("plants", fern.GlobalId)
    assert [f for f in s.layer("plants").getFeatures() if f["species"] == "Athyrium"]
    # Plant Labels, at the top of Planting
    btn = d.plant_labels_button
    assert not btn.isChecked() and not s.layer("plants").labelsEnabled()  # off at first (Fen 261203)
    btn.setChecked(True)
    assert s.plants.plant_labels_on and s.layer("plants").labelsEnabled()
    btn.setChecked(False)
    assert not s.plants.plant_labels_on and not s.layer("plants").labelsEnabled()
    s.load_plants()
    assert not s.layer("plants").labelsEnabled()


def test_planting_area_from_a_selected_polygon(session):  # noqa: F811
    """0.14 (Fen 261123): a Planting Area from the selected polygon, its outline and (Simple, with a
    mix) its plants as points, changed from its options; a Remove takes it out of later phases."""
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

    from ridge_qgis.ridge_core import plantareas, plants

    s = session
    d = _panel(s)
    lst = d.lists["planting_areas"]
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    poly = QgsVectorLayer("Polygon", "beds", "memory")
    f = QgsFeature()
    f.setGeometry(
        QgsGeometry.fromWkt(f"POLYGON(({x0} {y0},{x0 + 30} {y0},{x0 + 30} {y0 + 20},{x0} {y0 + 20},{x0} {y0}))")
    )
    poly.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(poly)
    poly.selectAll()

    class Iface:
        def activeLayer(self):
            return poly

        def layerTreeView(self):  # (0.104.0, strict mode: the new area's layer made current in the Layers panel)
            class View:
                def setCurrentLayer(self, layer):
                    pass

            return View()

    d.iface = Iface()
    guid = lst.provider._add_selected("outline")
    d.iface = None
    QApplication.processEvents()
    assert lst.tree.topLevelItemCount() == 1 and lst.tree.topLevelItem(0).text(4) == "P1"
    out = s.layer("planting_areas")
    assert out is not None and out.featureCount() == 1 and out.readOnly()
    assert abs(next(out.getFeatures()).geometry().area() - 600) < 1
    assert s.layer("planting_area_plants").featureCount() == 0  # Draft: grass, the outline only
    t = plants.add_species(s.project, "Carex", botanical_name="Carex pensylvanica", height=1.0, spread=1.0)
    lst.provider.set_option(guid, "Level", "simple")
    lst.provider.set_option(guid, "Plant1", t.GlobalId)
    lst.provider.set_option(guid, "Density", 1.0)
    n = s.layer("planting_area_plants").featureCount()
    assert abs(n - 600) < 25
    assert next(s.layer("planting_area_plants").getFeatures())["plant"] == "Carex pensylvanica"
    view = s.planting.planting_area_options(guid)
    assert any("Carex pensylvanica" in line for line in view.lines)
    # its mix, a list of its own under its options (Fen 261130): any length, weighted
    guid = lst.provider.s.planting.planting_area_items()[0].id
    lst.select_id(guid)
    QApplication.processEvents()
    sub = lst.sub
    assert sub.key == "area_mix" and sub.tree.topLevelItemCount() == 1
    f2 = plants.add_species(s.project, "Fescue", botanical_name="Festuca rubra", height=1.0, spread=1.0)
    sub.provider.add()
    sub = lst.sub
    assert sub.tree.topLevelItemCount() == 2
    sub.provider.set_option("1", "plant", f2.GlobalId)
    sub = lst.sub
    sub.provider.set_option("0", "share", 300.0)
    sub = lst.sub
    texts = [(sub.tree.topLevelItem(k).text(1), sub.tree.topLevelItem(k).text(5)) for k in range(2)]
    assert texts == [("Carex pensylvanica", "75%"), ("Festuca rubra", "25%")]
    guid = lst.provider.s.planting.planting_area_items()[0].id
    lst.provider.set_option(guid, "AreaStatus", "Remove")  # (a dropdown: Fen 261130)
    from ridge_qgis.ridge_core import phases

    later = phases.add_phase(s.project, "Phase 2")
    assert plantareas.status_in(s.project, s.project.model.by_guid(guid), later) == plants.GONE
    QgsProject.instance().removeMapLayer(poly.id())


def test_edit_phase_name_and_date(session):  # noqa: F811
    """Fen 261130: an edit button right of Phase's + for the phase's name and date."""
    from ridge_qgis.dialogs import PhaseDialog

    s = session
    d = _panel(s)
    assert d.edit_phase_btn.parent() is not None
    pid = s.phase_id()
    dlg = PhaseDialog(s.phase_name(pid), s.phase_date(pid), d)
    assert not dlg.has_date.isChecked()
    dlg.name.setText("Phase 2 planting")
    dlg.has_date.setChecked(True)
    from qgis.PyQt.QtCore import QDate

    dlg.date.setDate(QDate(2027, 4, 15))
    d.edit_phase(dialog=dlg)
    assert s.phase_name(pid) == "Phase 2 planting" and s.phase_date(pid) == "20270415"
    assert d.phase_combo.currentText().startswith("Phase 2 planting")


def test_its_own_layers_made_an_assembly_opened_in_lib(session):  # noqa: F811
    """0.43 (Fen 261209: hardscape layer info to Lib): a hardscape's layers are edited in Lib > Assemblies only; one
    with layers of its own (from before) has a button that makes them an assembly, opened there."""
    from ridge_qgis.ridge_core import assemblies

    s = session
    d = _panel(s)
    d.show()
    prov = d.lists["hardscape"].provider
    guid = prov._add("Linear", "L1", "Path")
    prov.action(guid, "assembly_from_own")
    t = assemblies.find(s.project, "Path paving layers")
    assert t is not None and d.tab() == "lib"
    assert d.lists["assemblies_hardscape"].current_id() == t.GlobalId


def test_a_refresh_with_nothing_changed_draws_nothing_again_with_hardscape_in_the_project(session):  # noqa: F811
    """0.51 (second review). Two faults, both "done again though nothing changed" (principle 15):
    the Refresh's report said how many hardscapes there ARE, which was read as "hardscape changed" (Site
    A: every layer loaded again at every Refresh); and an automatic project area whose operations reach
    past the survey's edge "grew" to the same area at every Refresh, the existing terrain's zones made again
    and their properties written again each time (the sample site: the view's key never the same twice)."""
    from ridge_qgis.ridge_core import pset_cache

    s = session
    _draw_linear(s)
    d = _panel(s)
    d.lists["hardscape"].provider._add("Linear", "L1", "Path")
    import numpy as np
    import shapely
    from ridge_qgis.ridge_core import areatin, grading

    c = s.project.local_points(np.array([[E(800), N(700), 0.0]]))[0]  # (0.59.0: a spot inside an Area)
    pad = grading.add_area(s.project, shapely.box(c[0] - 10, c[1] - 10, c[0] + 10, c[1] + 10), 0.0, sid=s.sid)
    areatin.add_spot(s.project, pad, (c[0], c[1], 0.5), sid=s.sid)
    s.ifc_dirty = True
    QApplication.processEvents()
    s.refresh()
    s.refresh()
    assert s.layer(f"inside:{pad.GlobalId}:spot").featureCount() == 1
    loads = []
    ids, writes = {e.id() for e in s.project.model}, pset_cache.writes(s.project.model)
    s.load_layers = lambda *a, **k: loads.append(1)
    try:
        s.refresh()
    finally:
        del s.load_layers
    assert pset_cache.writes(s.project.model) == writes and {e.id() for e in s.project.model} == ids
    assert not loads
    assert "othing changed" in s.last_refresh_said or "untouched" in s.last_refresh_said


def test_a_lists_options_are_built_again_only_when_what_they_show_changed(session):  # noqa: F811
    """0.52 (the review of 0.48, C5; principle 15): every refresh of the panel took out and rebuilt every list's
    options form. The same item showing the same fields, values, choices, lines and buttons keeps its widgets (a
    caret opened inside stays open, a field being typed in is not lost); a changed value builds them again. A
    form that holds lists or a preview of its own (a Linear's stations) is built again as before."""
    import pytest

    s = session
    _draw_linear(s)
    d = _panel(s)
    d.lists["hardscape"].provider._add("Linear", "L1", "Path")
    d.refresh_ui()
    QApplication.processEvents()
    kept = {}
    for key, lst in d.lists.items():
        if lst.current_id() is None and lst.tree.topLevelItemCount():
            lst.tree.setCurrentItem(lst.tree.topLevelItem(0))
        QApplication.processEvents()
        if lst.current_id() is not None and lst._options_shown is not None:
            lay = lst.in_caret if lst.in_caret is not None else lst.options_lay
            kept[key] = (lst, lay, [lay.itemAt(k).widget() for k in range(lay.count())])
    assert kept, sorted(d.lists)
    d.refresh_ui()
    QApplication.processEvents()
    for key, (lst, lay, first) in kept.items():
        lst.refresh()
        assert [lay.itemAt(k).widget() for k in range(lay.count())] == first, key  # the very same widgets
    # a value changed: that list's form is built again, and shows it
    changed = 0
    for key, (lst, lay, first) in kept.items():
        if key == "context":  # (its numbers are refused until the layer's look is its Own: said, not changed)
            continue
        guid = lst.current_id()
        view = lst.provider.options(guid)
        for f, value in [(f, v) for f, v in view.fields if f.type == "float" and f.key not in view.disabled]:
            if value is None or changed:
                continue
            new = min(float(value) + 1.0, f.max)
            try:
                lst.provider.set_option(guid, f.key, new)
            except Exception:  # (not a value this field takes: another)
                continue
            if dict((fl.key, v) for fl, v in lst.provider.options(guid).fields).get(f.key) != pytest.approx(new):
                continue
            lst.refresh()
            QApplication.processEvents()
            again = [lay.itemAt(k).widget() for k in range(lay.count())]
            assert again and again != first, key
            changed += 1
        if changed:
            break
    assert changed, f"no list with a number to change among {sorted(kept)}"
    assert d.lists["hardscape"]._options_shown is None  # (it holds lists of its own: built again each time)


def test_undo_and_redo_of_ridges_last_change_in_qgis(session):  # noqa: F811
    """0.53 (Fen 261212): the arrows left of Refresh, and Ctrl+Alt+Z. Each action is one step, named by what it
    did; a step back leaves the file exactly as it was and the layers drawn from it; Redo brings it back; with
    edits not yet applied by Refresh it does nothing and says so."""
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    assert panel.BAR_RIGHT == ("undo", "redo", "refresh")
    assert d.undo_btn.shortcut().toString() == panel.UNDO_KEY and d.redo_btn.shortcut().toString() == panel.REDO_KEY
    d.refresh_ui()

    def file():
        return sorted(str(e) for e in s.project.model)

    file0 = file()
    assert not d.redo_btn.isEnabled()
    _draw_linear(s)  # (drawn and applied: test_stations' own way)
    d.refresh_ui()
    file1 = file()
    assert file1 != file0 and d.undo_btn.isEnabled() and d.undo_btn.toolTip().startswith("Undo: ")
    n_layers = len(s.layers)
    d.lists["hardscape"].provider._add("Linear", "L1", "Path")
    d.refresh_ui()
    file2 = file()
    assert file2 != file1
    assert d.undo_last(True).startswith("Undone")
    assert file() == file1 and d.redo_btn.isEnabled() and d.redo_btn.toolTip().startswith("Redo: ")
    assert not [it for it in d.lists["hardscape"].provider.items()]  # the list shows it gone
    assert d.undo_last(True).startswith("Undone") and file() == file0
    assert d.undo_last(False).startswith("Done again") and file() == file1
    assert d.undo_last(False).startswith("Done again") and file() == file2
    assert len(s.layers) >= n_layers
    assert d.undo_last(False) == "Nothing to redo"
    # a Refresh now changes nothing more, twice over
    s.refresh()
    d.refresh_ui()
    settled = file()
    s.refresh()
    assert file() == settled
    # an edit drawn and not yet applied: Undo does nothing to the file and says why (QGIS's own Ctrl+Z undoes
    # the drawing; stepping the file back under it would lose it or apply it to the wrong thing)
    from qgis.core import QgsFeature, QgsGeometry

    ll = s.layer("linears")
    ll.startEditing()
    lf = QgsFeature(ll.fields())
    lf.setGeometry(QgsGeometry.fromWkt("LINESTRINGZ(0 0 0, 30 0 0, 30 30 0)"))
    lf["name"] = "Not yet applied"
    ll.addFeature(lf)
    assert s.edits_waiting()
    said = d.undo_last(True)
    assert said.startswith("Not undone") and "Refresh" in said and file() == settled
    ll.rollBack()
    assert not s.edits_waiting()
    # through the button itself
    d.undo_btn.click()
    QApplication.processEvents()
    assert file() != settled


def test_plants_are_drawn_with_the_offices_plan_symbols_sized_to_their_crowns(session, monkeypatch, tmp_path):  # noqa: F811
    """0.105.26 (Fen 261222: "Our firm has a styles database, and in the attached there are a lot of great
    parametric tree styles. Ideally in QGIS, Id love for the way trees and plants are made visibile to use these ...
    these should be able to be scaled so their diameter is set by the correct diameter of the tree"). With a style
    database in the office library's folder a tree is drawn with the office's symbol for its kind, as wide as its
    crown in map units (its inner parts in proportion), Ridge's status mark over it, and Ridge's own outline is not
    drawn under it; a plant of a kind with no default keeps Ridge's symbol; with no database, all as before."""
    from qgis.core import Qgis, QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer, QgsStyle

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import landfx_dwg, plansymbols, plantlibrary

    lib = tmp_path / "Office library"
    lib.mkdir()
    monkeypatch.setenv(plantlibrary.ENV, str(lib))
    plansymbols.forget()
    s = session
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    pls = [landfx_dwg.DwgPlant("Fagus sylvatica", "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.",
                               "", "TREES", 25.0, x0 + dx, y0, 0.0, "LP-TREE") for dx in (0.0, 30.0)]  # fmt: skip
    pls.append(landfx_dwg.DwgPlant("Athyrium", "ATH FI2", "Ferns/Grasses", "Athyrium", "Lady Fern",
                                   "1 gal.", "", "SHRUBS", 2.0, x0 + 5, y0 + 5, 0.0, "LP-SHRB"))  # fmt: skip
    monkeypatch.setattr(landfx_dwg, "read", lambda path: (pls, {"origin": 0, "unit": 1.0}))
    s.plants.import_landfx_dwg("plan.dwg")
    s.load_layers()
    lyr, outlines = s.layer("plants"), s.layer("plant_outlines")
    every = outlines.featureCount()
    assert lyr.renderer().type() == "singleSymbol" and every >= 3
    assert {f["office_symbol"] for f in lyr.getFeatures()} == {""}

    # the office's database, as QGIS's Style Manager saves one: a symbol of two parts (20 and 5 across), tagged
    style = QgsStyle()
    assert style.createDatabase(str(lib / "Office styles.db")) and style.load(str(lib / "Office styles.db"))
    for name in ("Deciduous-07", "Evergreen-03"):
        sym = QgsMarkerSymbol([QgsSimpleMarkerSymbolLayer.create({"name": "circle", "size": "20"}),
                               QgsSimpleMarkerSymbolLayer.create({"name": "circle", "size": "5"})])  # fmt: skip
        assert style.addSymbol(name, sym, True) and style.tagSymbol(QgsStyle.StyleEntity.SymbolEntity, name, ["Tree"])
    plansymbols.forget()
    assert plansymbols.names(lib) == ["Deciduous-07", "Evergreen-03"]
    s.load_plants()
    lyr, outlines = s.layer("plants"), s.layer("plant_outlines")
    got = {f["species"]: (f["office_symbol"], f["canopy"]) for f in lyr.getFeatures()}
    assert (
        got["Fagus sylvatica"][0] == "Deciduous-07" and got["Fagus sylvatica"][1] >= 5.0
    )  # (its crown on the timeline's date)
    assert got["Athyrium"][0] == ""  # (a fern: no default for its kind)
    office = sum(1 for f in lyr.getFeatures() if f["office_symbol"])
    assert office >= 2 and outlines.featureCount() == every - office  # (their outline is the office's symbol now)
    r = lyr.renderer()
    assert r.type() == "categorizedSymbol" and r.classAttribute() == "office_symbol"
    cats = r.categories()  # (kept: a symbol read from a list already let go crashes QGIS's Python)
    values = [c.value() for c in cats]
    assert values[-1] == "" and "Deciduous-07" in values and set(values) <= {"Deciduous-07", "Evergreen-03", ""}
    sym = cats[values.index("Deciduous-07")].symbol().clone()
    assert sym.symbolLayerCount() == 3  # (its two parts, and Ridge's status mark over them)
    sizes = [sym.symbolLayer(i).dataDefinedProperties().property(styles.symbol_property("Size")).expressionString()
             for i in range(2)]  # fmt: skip
    assert sizes == ['1.000000 * coalesce("canopy", 0)', '0.250000 * coalesce("canopy", 0)']
    assert all(sym.symbolLayer(i).sizeUnit() == Qgis.RenderUnit.MapUnits for i in range(3))
    tag = lyr.customProperty(styles.OFFICE_TAG)
    s.load_plants()  # (again: nothing restyled)
    assert s.layer("plants").customProperty(styles.OFFICE_TAG) == tag
    assert not styles.office_plant_symbols(s.layer("plants"), str(lib / "Office styles.db"), values[:-1])

    # a species set to Ridge's own symbol: as before
    from ridge_qgis.ridge_core import plants

    t = plants.species_types(s.project)["Fagus sylvatica"]
    plansymbols.set_own(s.project, t, plansymbols.NONE)
    s.load_plants()
    assert {f["office_symbol"] for f in s.layer("plants").getFeatures() if f["species"] == "Fagus sylvatica"} == {""}
    assert s.layer("plant_outlines").featureCount() > every - office
    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "No library"))  # (no database: all as before)
    plansymbols.forget()
    s.load_plants()
    assert s.layer("plants").renderer().type() == "singleSymbol"
    assert s.layer("plant_outlines").featureCount() == every
    plansymbols.forget()


def test_the_canopy_outline_is_the_trees_crowns_as_one_shape(session, monkeypatch):  # noqa: F811
    """0.105.26 (Fen 261222: "in the 2D representation in QGIS could there be a canopy outline. That would basically
    'dissolve' all the trees and just show an outline where there are clearings ... the whole canopy would become a
    larger polygon with clearings outside the polygon"). Planting's Canopy outline: the trees' crowns in a layer of
    their own as one shape (two that touch one part, one standing apart another), the trees' own outlines not drawn,
    a fern's kept; off again, as before."""
    from ridge_qgis.ridge_core import landfx_dwg, plantlibrary, plansymbols

    monkeypatch.setenv(plantlibrary.ENV, "")
    plansymbols.forget()
    s = session
    x0, y0 = s.project.to_map_xy(200.0, 200.0)
    pls = [landfx_dwg.DwgPlant("Fagus sylvatica", "FAG SYL", "Trees", "Fagus sylvatica", "European Beech", "5 gal.",
                               "", "TREES", 25.0, x0 + dx, y0, 0.0, "LP-TREE") for dx in (0.0, 3.0, 60.0)]  # fmt: skip
    pls.append(landfx_dwg.DwgPlant("Athyrium", "ATH FI2", "Ferns/Grasses", "Athyrium", "Lady Fern",
                                   "1 gal.", "", "SHRUBS", 2.0, x0 + 30, y0 + 30, 0.0, "LP-SHRB"))  # fmt: skip
    monkeypatch.setattr(landfx_dwg, "read", lambda path: (pls, {"origin": 0, "unit": 1.0}))
    s.plants.import_landfx_dwg("plan.dwg")
    s.load_layers()
    d = _panel(s)
    every = s.layer("plant_outlines").featureCount()
    assert s.layer("plant_canopy") is not None and s.layer("plant_canopy").featureCount() == 0
    assert not d.canopy_outline_button.isChecked()
    d.canopy_outline_button.setChecked(True)
    assert s.plants.canopy_outline_on
    can = s.layer("plant_canopy")
    assert can.featureCount() == 1
    f = next(can.getFeatures())
    trees = f["trees"]
    assert trees >= 3 and s.layer("plant_outlines").featureCount() == every - trees
    g = f.geometry()
    parts = g.asMultiPolygon()
    assert len(parts) >= 2  # (the two beeches that touch are one part; the one 60 away another)
    from qgis.core import QgsGeometry, QgsPointXY

    def part_at(x, y):
        return next((k for k, p in enumerate(parts)
                     if QgsGeometry.fromPolygonXY(p).contains(QgsPointXY(x, y))), None)  # fmt: skip

    assert part_at(x0, y0) is not None and part_at(x0, y0) == part_at(x0 + 3.0, y0)
    assert part_at(x0 + 60.0, y0) not in (None, part_at(x0, y0))
    assert part_at(x0 + 30.0, y0 + 30.0) is None  # (the fern is no part of the canopy)
    assert s.layer("plants").featureCount() >= 4  # (every plant's mark still there)
    d.canopy_outline_button.setChecked(False)
    assert s.layer("plant_canopy").featureCount() == 0 and s.layer("plant_outlines").featureCount() == every
