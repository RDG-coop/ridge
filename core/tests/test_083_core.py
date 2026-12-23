"""0.83.0 (Fen 261217, three screenshots): the plants' panels. Bio › Planting shows a plant's status and how it was
planted (its species' values grey until set for it, then green); Show: Edited plants; Lib › Plants lists Type ▸
Species, each type its defaults; the office library at the top of Lib › Plants; LandFX in Planting › Advanced."""

from test_plantbrowser import site  # noqa: F401 (the fixture)

from ridge_core import panel, plantbrowser


def test_a_plants_options_are_its_status_and_how_it_was_planted(site):  # noqa: F811
    """Fen 261217: "I think only the status, and as planted settings should ever be in the Bio > Planting panel, and
    by default the individual plants inherit the settings of their Species (ie. they appear greyed out), unless
    something is edited and then that setting becomes localized. We should have any individual plant with its
    settings localized have its text maybe be a color like green"."""
    s, _t, els = site
    oak1 = els[0]
    keys = [f.key for f, _v in s.plants.plant_options(oak1.GlobalId).fields]
    assert keys[:3] == ["PlantIn", "Species", "PlantStatus"]  # (0.105.21, 0.105.23: Type, its species, its status)
    assert {"PlantedSize", "PlantedHeight", "PlantedWidth", "PlantedAge", "PlantedDate"} <= set(keys)
    assert "MatureHeight" not in keys and "LeafOut" not in keys  # (the species' own, in Lib › Plants)
    fields = dict((f.key, f) for f, _v in s.plants.plant_options(oak1.GlobalId).fields)
    assert fields["PlantedHeight"].inherited and not fields["PlantedHeight"].own  # (its species': grey)
    s.plants.set_plant_option(oak1.GlobalId, "PlantedHeight", 7.5)
    f = dict((f.key, f) for f, _v in s.plants.plant_options(oak1.GlobalId).fields)["PlantedHeight"]
    assert f.own and not f.inherited and f.buttons  # (its own: green, with its ×)
    # a value of the species' set for this plant before 0.83 is still shown, green
    plantbrowser.set_plant_value(s.project, oak1, "MatureHeight", 44.0)
    f = dict((f.key, f) for f, _v in s.plants.plant_options(oak1.GlobalId).fields).get("MatureHeight")
    assert f is not None and f.own


def test_show_edited_plants_and_their_rows_green(site):  # noqa: F811
    """Fen 261217: "under "show" we should be able to filter by only plants that have been edited like this"."""
    s, t, els = site
    assert "edited" in dict(plantbrowser.SHOW)
    assert ("edited", "Edited plants") in panel.FIELDS["PlantFilter"][2].choices
    s.plants.set_plant_filter("PlantShow", "edited")
    assert not [it for it in s.plants.plant_items() if it.level == 2]  # (none edited yet)
    s.plants.set_plant_option(els[1].GlobalId, "PlantedWidth", 3.0)
    s.plants.toggle_plant_row(t["oak"].GlobalId)
    rows = s.plants.plant_items()
    plants_shown = [it for it in rows if it.level == 2]
    assert [it.id for it in plants_shown] == [els[1].GlobalId] and plants_shown[0].own
    assert not any(it.id == t["fern"].GlobalId for it in rows)  # (a species with no edited plant: left out)


def test_a_type_row_in_planting_is_its_plants_status(site):  # noqa: F811
    """Fen 261217 (screenshot 1): selecting a Type showed all its settings in Planting; its defaults belong in Lib ›
    Plants' list."""
    s, _t, _els = site
    view = s.plants.plant_options(plantbrowser.TYPE_ROW + "Tree")
    assert [f.key for f, _v in view.fields] == ["PlantStatus"] and "Lib › Plants" in view.lines[0]
    lib = s.plants.species_options(plantbrowser.TYPE_ROW + "Tree")  # (Lib › Plants: its defaults)
    assert "MatureHeight" in [f.key for f, _v in lib.fields]


def test_lib_plants_lists_types_then_species(site):  # noqa: F811
    """Fen 261217: "Can These Type settings also be in the List in Lib > Plants (make the list like the Plantings
    list)?": Type ▸ Species, one type open at a time; a search opens every type."""
    s, t, _els = site
    rows = s.plants.species_items()
    assert [r.id for r in rows if r.level == 0][:2] == ["type:Tree", "type:Shrub"] and all(r.level == 0 for r in rows)
    assert s.plants.toggle_species_row("type:Tree") and not s.plants.toggle_species_row(t["oak"].GlobalId)
    rows = s.plants.species_items()
    assert {r.id for r in rows if r.level == 1} == {t["oak"].GlobalId, t["maple"].GlobalId}
    s.plants.set_species_filter("search", "filix")
    assert [r.id for r in s.plants.species_items() if r.level == 1] == [t["fern"].GlobalId]
    assert "plant_species" in panel.TREE_LISTS


def test_the_office_library_and_landfx_moved(site):  # noqa: F811
    """Fen 261217: "As noted before the office plant library section should go under Lib > Plants, and removed from
    the Bio > Plantings menu"; "The land fx import and export buttons should be under advanced"."""
    s, t, _els = site
    assert "office_library" not in panel.section("planting").rows
    assert panel.section("plant_species").rows[0] == "office_library"
    assert not s.plants.plant_options(t["oak"].GlobalId).buttons  # (no LandFX buttons in a species' options)
    assert "landfx_import" in panel.LABELS and "landfx_export" in panel.LABELS


def test_a_type_row_picked_in_lib_plants_is_no_plant_for_the_plant_library(site):  # noqa: F811
    """Found by the 0.83 full run (QGIS): Lib › Plants' first row is now a type's ("type:Tree"), and the Plant library
    looked it up as a plant: an error at every refresh of the panel, and the plants' Find and Show never drawn."""
    p = site[0].project
    view = panel.plant_library_options(p, "type:Tree")
    assert view.lines == ["Pick a plant in the list above"]
    assert panel.plant_library_options(p, "no such id").lines == ["Pick a plant in the list above"]
