"""The plant browser in QGIS (0.23, Fen 261203): Find / Type / Show above the plants list, Type ▸ Species
▸ Plant in it, a plant's own options, and the office plant library under the Plant library."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QApplication
from test_session import _panel, _pump, session, site_layers  # noqa: F401 (the fixtures)


def _texts(lst):
    return [lst.tree.topLevelItem(k).text(1).strip() for k in range(lst.tree.topLevelItemCount())]


def test_the_browser_and_the_office_library(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import plantlibrary, plants
    from ridge_qgis.ridge_core.sampling import GradeSampler

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office library"))
    s = session
    grade = GradeSampler(s.project, s.sid)
    oak = s.project.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    fern = s.project.model.by_guid(s.plants.add_plant_kind("Athyrium filix-femina", "Forb"))
    els = [plants.place_plant(s.project, oak, 10.0 * k, 0.0, grade, sid=s.sid) for k in range(3)]
    plants.place_plant(s.project, fern, 0.0, 10.0, grade, sid=s.sid)
    s.load_layers()
    d = _panel(s)
    lst = d.lists["plants"]
    assert d.plant_filter_form is not None and "up" not in lst.buttons  # (no ▲ ▼: the tree's order)
    t0 = _texts(lst)
    assert t0 and all(x.startswith("▸ ") for x in t0)  # 0.29 (Fen 261205): only the types to begin with
    s.plants.toggle_plant_row("type:Tree")
    lst.refresh()
    t0 = _texts(lst)
    assert t0[0].startswith("▾ Trees (") and "▸ Quercus alba" in t0 and "▸ Athyrium filix-femina" not in t0
    # 0.24.1 (Fen 261204: "the arrows feel janky"): picking a species only selects it (the map selects its
    # plants); its caret, with the indent before it, is what opens it
    lst.select_id(oak.GlobalId)
    _pump(0.2)
    assert _texts(lst) == t0 and len(s.layer("plants").selectedFeatureIds()) == 3
    row = next(lst.tree.topLevelItem(i) for i in range(lst.tree.topLevelItemCount())
               if lst.tree.topLevelItem(i).data(1, Qt.ItemDataRole.UserRole) == oak.GlobalId)  # fmt: skip
    lo, hi = lst.caret_zone(row)
    assert hi - lo >= 20  # a target you can hit: the indent and the caret
    from ridge_qgis.ridge_core import panel as core_panel

    assert row.foreground(1).color().name() == core_panel.LEVEL_COLOURS[1]  # each level its own colour
    assert lst.tree.topLevelItem(0).font(1).bold() and not row.font(1).bold()  # a type's row is bold
    assert lst.click_caret(row)
    _pump(0.2)
    assert lst.current_id() == oak.GlobalId  # still the picked row
    k = _texts(lst).index("▾ Quercus alba")
    assert _texts(lst)[k + 1 : k + 4] == ["Quercus alba 1", "Quercus alba 2", "Quercus alba 3"]
    assert len(s.layer("plants").selectedFeatureIds()) == 3
    assert d.library_form is not None  # (its species in the Plant library)
    # a plant's own options: its planted date
    lst.select_id(els[0].GlobalId)
    _pump(0.2)
    assert len(s.layer("plants").selectedFeatureIds()) == 1
    lst.provider.set_option(els[0].GlobalId, "PlantedDate", "2029-05-01")
    _pump(0.2)
    assert "✎ Quercus alba 1" in _texts(lst)
    # the filter: words
    s.plants.set_plant_filter("PlantFind", "athyr")
    lst.refresh()
    assert _texts(lst) == ["▾ Forbs (1 species)", "▸ Athyrium filix-femina"]  # (the site's own plants: none match)
    s.plants.set_plant_filter("PlantFind", "")
    lst.refresh()
    # a type's caret closes it; the open species' caret closes that
    lst.click_caret(lst.tree.topLevelItem(0))
    _pump(0.2)
    assert _texts(lst)[0].startswith("▸ Trees (") and _texts(lst)[1].startswith("▸ ")  # (one open at a time)
    lst.click_caret(lst.tree.topLevelItem(0))
    _pump(0.2)
    # (0.29: a type closed takes its open species with it)
    assert "▸ Quercus alba" in _texts(lst) and "Quercus alba 1" not in _texts(lst)
    lst.click_caret(lst.tree.topLevelItem(0))
    _pump(0.2)
    # the office library: this project's species saved into it, then shown
    d.office_action("library_save")
    _pump(0.2)
    lib = plantlibrary.PlantLibrary.open(tmp_path / "Office library")
    assert lib.find("Quercus alba") and lib.find("Athyrium filix-femina")
    assert "added" in d.logview.toPlainText()
    assert d.office_form is not None
    QApplication.processEvents()
    out = tmp_path / "species.csv"
    d.office_action("library_export", path=str(out), which="species")
    _pump(0.2)  # (nothing left waiting for the next test)
    assert out.exists()


def test_a_plant_selected_on_the_map_is_picked_in_the_list(session):  # noqa: F811
    """Fen 261204: "especially in blender but both, can selecting a plant in the viewport select it
    in the plant list?" One plant selected on the map: its type and species open, its row is
    picked, and the map keeps the selection the user made."""
    from ridge_qgis.layers import GUID
    from ridge_qgis.ridge_core import plants
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    grade = GradeSampler(s.project, s.sid)
    elm = s.project.model.by_guid(s.plants.add_plant_kind("Ulmus americana", "Tree"))
    els = [plants.place_plant(s.project, elm, 12.0 * k, 5.0, grade, sid=s.sid) for k in range(3)]
    s.load_layers()
    d = _panel(s)
    lst = d.lists["plants"]
    prov = lst.provider
    s.plants.plant_browser.open_type = s.plants.plant_browser.open_species = None
    lst.refresh()
    assert els[1].GlobalId not in [lst.tree.topLevelItem(k).data(1, 256) for k in range(lst.tree.topLevelItemCount())]
    lyr = s.layer("plants")
    fid = next(f.id() for f in lyr.getFeatures() if f[GUID] == els[1].GlobalId)
    lyr.selectByIds([fid])
    _pump()
    assert s.plants.plant_browser.open_type == "Tree" and s.plants.plant_browser.open_species == elm.GlobalId
    assert lst.current_id() == els[1].GlobalId if hasattr(lst, "current_id") else prov.follow_map_selection() is False
    assert [f[GUID] for f in lyr.selectedFeatures()] == [els[1].GlobalId]  # the map's selection is the user's
    two = [f.id() for f in lyr.getFeatures() if f[GUID] in (els[0].GlobalId, els[2].GlobalId)]
    lyr.selectByIds(two)
    _pump()
    assert len(lyr.selectedFeatures()) == 2  # (several at once: the list keeps its pick, nothing selects back)
