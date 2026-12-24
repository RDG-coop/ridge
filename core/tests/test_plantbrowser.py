"""The plant browser (0.23, Fen 261203): Type ▸ Species ▸ Plant, filters, where each value comes from,
a plant's own planted size and date, and the office library through the session."""

import datetime

import pytest
from conftest import EPSG, ORIGIN

from ridge_core import hostsession, phases, plantbrowser, plantlibrary, plantlife, plants, states
from ridge_core.project import RidgeProject


class Flat:
    def sample(self, xy):
        return [300.0] * len(xy)


class S(hostsession.HostSession):
    def __init__(self, p):
        self.project, self.sid, self.ifc_dirty = p, states.BASE, False

    def phase_id(self):
        return phases.phase_of_state(self.project, self.sid)


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office library"))
    p = RidgeProject.create("Browse", EPSG, *ORIGIN, tile_size=50.0)
    phases.ensure(p)
    oak = plants.add_species(p, "Quercus alba", "Quercus alba")
    plants.set_plant_type(p, oak, "Tree")
    maple = plants.add_species(p, "Acer rubrum", "Acer rubrum")
    plants.set_plant_type(p, maple, "Tree")
    fern = plants.add_species(p, "Athyrium filix-femina", "Athyrium filix-femina")
    plants.set_plant_type(p, fern, "Forb")
    els = [plants.place_plant(p, oak, x, 0.0, Flat(), sid=states.BASE) for x in (0.0, 10.0, 20.0)]
    els.append(plants.place_plant(p, maple, 0.0, 10.0, Flat(), sid=states.BASE))
    els.append(plants.place_plant(p, fern, 5.0, 5.0, Flat(), sid=states.BASE))
    return S(p), {"oak": oak, "maple": maple, "fern": fern}, els


def _rows(s):
    return [(it.prefix.strip() + " " + it.name).strip() for it in s.plants.plant_items()]


def test_type_species_plant_with_one_caret_open_at_each_level(site):
    """0.29 (Fen 261205): "It should default to showing only the top level types at first and only expand
    when a carrot is pressed ... Only one carrot level open at a time." """
    s, t, els = site
    first = s.plants.plant_items()
    assert [r.id for r in first] == ["type:Tree", "type:Forb"]  # only the types to begin with
    assert first[0].name == "Trees (2 species)" and first[0].info == "4"
    assert (first[0].level, first[0].caret) == (0, "closed") and first[0].label == "▸ Trees (2 species)"
    # a name clicked only selects: nothing opens (0.24.1, Fen 261204)
    assert not s.plants.pick_plant_row("type:Tree")
    assert [r.id for r in s.plants.plant_items()] == ["type:Tree", "type:Forb"]
    # a type's caret opens it
    assert s.plants.toggle_plant_row("type:Tree")
    rows = s.plants.plant_items()
    assert [r.id for r in rows] == ["type:Tree", t["maple"].GlobalId, t["oak"].GlobalId, "type:Forb"]
    assert rows[0].caret == "open" and (rows[2].level, rows[2].caret) == (1, "closed")
    assert rows[2].label.startswith("    ▸ ") and rows[2].info == "3" and rows[2].tag == "Tree"
    assert not s.plants.pick_plant_row(t["oak"].GlobalId)
    # a species' caret opens it: its plants under it, each with its planting date
    assert s.plants.toggle_plant_row(t["oak"].GlobalId)
    now = s.plants.plant_items()
    assert [r.id for r in now][3:6] == [e.GlobalId for e in els[:3]]
    assert now[3].name == "Quercus alba 1" and (now[3].level, now[3].caret) == (2, "")
    assert now[2].caret == "open" and now[3].label.startswith("        ")
    # another species opened, the first closes; the open one's caret closes it
    assert s.plants.toggle_plant_row(t["maple"].GlobalId)
    assert [r.id for r in s.plants.plant_items()][2] == els[3].GlobalId
    assert s.plants.toggle_plant_row(t["maple"].GlobalId)
    assert [r.id for r in s.plants.plant_items()] == [r.id for r in rows]
    # another type opened, the first closes (and its open species with it)
    s.plants.toggle_plant_row(t["maple"].GlobalId)
    assert s.plants.toggle_plant_row("type:Forb")
    assert [r.id for r in s.plants.plant_items()] == ["type:Tree", "type:Forb", t["fern"].GlobalId]
    assert s.plants.toggle_plant_row("type:Forb")
    assert [r.id for r in s.plants.plant_items()] == ["type:Tree", "type:Forb"]
    assert not s.plants.toggle_plant_row(els[0].GlobalId)  # a plant has nothing under it
    # the rows' plants: a type's, a species', one plant's
    assert len(s.plants.plants_of_type("type:Tree")) == 4 and s.plants.plants_of_type(els[0].GlobalId) == [
        els[0].GlobalId
    ]
    assert (
        s.plants.species_of_row(els[0].GlobalId) == t["oak"].GlobalId and s.plants.species_of_row("type:Tree") is None
    )


def test_the_list_goes_to_a_plant_only_when_the_user_picked_it(site):
    """Fen 261205: "When I select say a species, it automatically drops the carrot and selected one of the
    plants, its not letting me change the settings for that species." Picking a species selects its plants
    in the view; the list then followed the view to one of them. It follows only what the user selected
    there, and a species with one plant is no exception."""
    s, t, els = site
    oaks = s.plants.plants_of_type(t["oak"].GlobalId)
    s.plants.list_selected_plants(oaks)  # (as picking the oak's row does in both apps)
    assert s.plants.plant_to_follow(oaks, active=oaks[0]) is None
    one = s.plants.plants_of_type(t["maple"].GlobalId)
    s.plants.list_selected_plants(one)
    assert len(one) == 1 and s.plants.plant_to_follow(one, active=one[0]) is None
    # the user clicks a plant in the view: its row
    assert s.plants.plant_to_follow([oaks[1]]) == oaks[1]
    assert s.plants.plant_to_follow([oaks[0], oaks[1]], active=oaks[1]) == oaks[1]
    assert s.plants.plant_to_follow([oaks[0], oaks[1]]) is None and s.plants.plant_to_follow([]) is None
    assert s.plants.reveal_plant(oaks[1])
    assert s.plants.plant_browser.open_type == "Tree" and s.plants.plant_browser.open_species == t["oak"].GlobalId


def test_every_level_has_every_option_and_says_whose_it_is(site):
    """Fen 261205: "at each level (type, species, plant) all the options should show below, but if they are
    linked to the higher settings above them, they should just be greyed out. But you click to edit, and if
    you do, it will allow you to edit and make the exception." """
    from ridge_core import plantlife

    s, t, els = site
    # (0.43, Fen 261209: a species' values are in Lib › Plants; its Bio row has its status and the species' pencil)
    bio = [f.key for f, _v in s.plants.plant_options(t["oak"].GlobalId).fields]
    # (0.87.0: and how its plants were planted, set for all of them: "run:" fields)
    assert bio[:2] == ["Species", "PlantStatus"] and "MatureAge" not in bio  # (0.105.21: the species above)
    assert all(k.startswith("run:") for k in bio[2:])
    sp = {f.key: (f, v) for f, v in s.plants.species_options(t["oak"].GlobalId).fields}
    assert sp["MatureAge"][0].inherited  # (its type's default: grey)
    s.plants.set_species_option(t["oak"].GlobalId, "MatureAge", 80)
    f = {f.key: f for f, _v in s.plants.species_options(t["oak"].GlobalId).fields}["MatureAge"]
    assert not f.inherited and f.buttons == (("clear:MatureAge", "×"),)
    # a plant: its status and how it was planted, its species' grey (0.83.0, Fen 261217: "only the status, and as
    # planted settings"); a value of its species set for it is its own (green), and its growth uses it
    one = els[0].GlobalId
    pl = {f.key: (f, v) for f, v in s.plants.plant_options(one).fields}
    assert {"PlantedHeight", "PlantedDate"} <= set(pl) and "MatureAge" not in pl
    assert pl["PlantedHeight"][0].inherited and pl["PlantedDate"][0].inherited
    s.plants.set_plant_option(one, "MatureAge", 120)
    f, v = {f.key: (f, v) for f, v in s.plants.plant_options(one).fields}["MatureAge"]
    assert not f.inherited and f.own and v == 120 and f.label.endswith("(its own)") and f.buttons
    prep = plantlife.prepare(s.project, [els[0], els[1]])
    assert prep[0]["v"]["MatureAge"] == 120 and prep[1]["v"]["MatureAge"] == 80
    s.plants.toggle_plant_row("type:Tree")
    s.plants.toggle_plant_row(t["oak"].GlobalId)
    assert next(r for r in s.plants.plant_items() if r.id == one).prefix.strip() == "✎"
    assert s.plants.plant_action(one, "clear:MatureAge")
    assert "MatureAge" not in {f.key for f, _v in s.plants.plant_options(one).fields}  # (its species' again: in Lib)
    # each plant's row says when it was planted
    assert len(next(r for r in s.plants.plant_items() if r.id == one).info) == 10


def test_filters_by_words_type_and_what_to_show(site):
    s, t, els = site
    s.plants.set_plant_filter("PlantFind", "acer")
    assert [r.id for r in s.plants.plant_items()] == ["type:Tree", t["maple"].GlobalId]
    s.plants.set_plant_filter("PlantFind", "")
    s.plants.set_plant_filter("PlantOfType", "Forb")
    assert [r.id for r in s.plants.plant_items()] == ["type:Forb", t["fern"].GlobalId]
    s.plants.set_plant_filter("PlantOfType", "")
    # new in this phase: status is worked out for the phase looked at
    pid = s.phase_id()
    plants.set_status(s.project, [e for e in els if e is not els[1]], pid, "Existing")
    plants.set_status(s.project, [els[1]], pid, "New")
    s.plants.set_plant_filter("PlantShow", "new")
    rows = s.plants.plant_items()
    assert [r.id for r in rows] == ["type:Tree", t["oak"].GlobalId] and rows[1].info == "1"
    # selected on the map or in the view
    s.plants.set_plant_filter("PlantShow", "selected")
    assert s.plants.set_selected_plants([els[4].GlobalId])
    assert [r.id for r in s.plants.plant_items()] == ["type:Forb", t["fern"].GlobalId]
    # set by hand; needs information (no mature size of its own yet)
    s.plants.set_plant_filter("PlantShow", "hand")
    assert s.plants.plant_items() == []
    s.plants.set_plant_option(t["oak"].GlobalId, "MatureHeight", 60)
    assert [r.id for r in s.plants.plant_items()] == ["type:Tree", t["oak"].GlobalId]
    s.plants.set_plant_filter("PlantShow", "missing")
    assert {r.id for r in s.plants.plant_items()} >= {t["maple"].GlobalId, t["fern"].GlobalId}
    with pytest.raises(ValueError):
        s.plants.set_plant_filter("PlantShow", "everything")


def test_each_value_says_where_it_comes_from_and_a_cross_takes_it_back(site):
    s, t, _els = site
    lib = s.library.plant_library()
    lib.merge([{"Botanical": "Quercus alba", "Type": "Tree", "MatureHeight": "70", "MatureSpread": "60"}])
    lib.save("species")
    assert "values" in s.library.library_fill()
    labels = {f.key: f for f, _v in s.plants.species_options(t["oak"].GlobalId).fields}
    assert labels["MatureHeight"].label.endswith("(office library)") and not labels["MatureHeight"].buttons
    assert labels["MatureAge"].label.endswith("(type default)")
    s.plants.set_plant_option(t["oak"].GlobalId, "MatureHeight", 75)
    f = {f.key: f for f, _v in s.plants.species_options(t["oak"].GlobalId).fields}["MatureHeight"]
    assert f.label.endswith("(set here)") and f.buttons == (("clear:MatureHeight", "×"),)
    assert s.plants.species_action(t["oak"].GlobalId, "clear:MatureHeight") == "The office library's value again"
    f, v = next((f, v) for f, v in s.plants.species_options(t["oak"].GlobalId).fields if f.key == "MatureHeight")
    assert f.label.endswith("(office library)") and v == pytest.approx(70.0)
    # with no library value, back to its type's default
    s.plants.set_plant_option(t["maple"].GlobalId, "MatureAge", 40)
    assert s.plants.plant_action(t["maple"].GlobalId, "clear:MatureAge") == "Its type's default again"
    # a type row's options are its defaults (0.83.0: in Lib › Plants' list; Planting's row has its plants' status)
    keys = [f.key for f, _v in s.plants.species_options("type:Tree").fields]
    assert "MatureHeight" in keys and "DefaultsType" not in keys


def test_a_plant_has_its_own_planted_size_and_date(site):
    s, t, els = site
    lib = s.library.plant_library()
    lib.sizes = [{"Type": "Trees", "Size": "2 in. cal.", "Width": "4", "Height": "10"}]
    lib.save("sizes")
    s.library._library = None
    one = els[0].GlobalId
    view = s.plants.plant_options(one)
    keys = [f.key for f, _v in view.fields]
    assert keys[:8] == [  # (0.105.21, Fen 261222: its species above its status; 0.105.23: Type above them)
        "PlantIn",
        "Species",
        "PlantStatus",
        "PlantedSize",
        "PlantedHeight",
        "PlantedWidth",
        "PlantedAge",
        "PlantedDate",
    ]  # (0.81.0: its age too)
    assert keys[-2:] == ["GroundTreatment", "GroundRadius"]  # (0.26: the ground treated round it)
    assert "MatureHeight" not in keys  # (0.83.0: its species' values in Lib › Plants, unless set for it)
    assert "2 in. cal." in view.fields[3][0].tip
    s.plants.set_plant_option(one, "PlantedSize", "2 in. cal.")
    v = dict((f.key, v) for f, v in s.plants.plant_options(one).fields)
    ft = plantlife._ft(s.project)
    assert v["PlantedHeight"] == pytest.approx(10 * ft) and v["PlantedWidth"] == pytest.approx(4 * ft)
    with pytest.raises(ValueError, match="no 15 gal"):
        s.plants.set_plant_option(one, "PlantedSize", "15 gal.")
    s.plants.set_plant_option(one, "PlantedDate", "2029-05-01")
    assert plantlife.planted_on(s.project, els[0])[0] == datetime.date(2029, 5, 1)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        s.plants.set_plant_option(one, "PlantedDate", "next spring")
    # the growth uses its own size; the plant's row shows it has its own
    prep = plantlife.prepare(s.project, [els[0], els[1]])
    assert prep[0]["v"]["PlantedHeight"] == pytest.approx(10 * ft)
    assert prep[1]["v"]["PlantedHeight"] != pytest.approx(10 * ft)
    s.plants.toggle_plant_row("type:Tree")
    s.plants.toggle_plant_row(t["oak"].GlobalId)
    assert next(r for r in s.plants.plant_items() if r.id == one).prefix.strip() == "✎"
    assert s.plants.plant_action(one, "clear:PlantedDate") == "Its species' value again"
    assert plantlife.planted_on(s.project, els[0])[0] != datetime.date(2029, 5, 1)
    # the bin: one plant
    assert s.plants.remove_plant_kind_question(one) == "Remove this plant in this iteration?"
    assert s.plants.remove_plant_kind(one) == "1 plant removed"
    assert len(s.plants.plants_of_type(t["oak"].GlobalId)) == 2
    assert "Pick a species" in s.plants.remove_plant_kind("type:Tree")


def test_the_office_library_through_the_session(site, tmp_path):
    s, t, _els = site
    view = s.library.library_view()
    assert view.fields[0][0].key == "LibraryFolder" and "Needs information: 3 species" in " ".join(view.lines)
    assert ("library_schedule", "Import Plant Schedule…") in view.buttons
    said = s.library.save_species_to_library()
    assert "3 species added" in said
    out = tmp_path / "species.csv"
    s.library.export_library_table("species", out)
    out.write_text(
        out.read_text(encoding="utf-8").replace("Acer rubrum,,,Tree,", "Acer rubrum,Red maple,,Tree,55"),
        encoding="utf-8",
    )
    assert "filled" in s.library.import_library_table("species", out)
    assert plantlife.value(s.project, t["maple"], "MatureHeight")[0] == pytest.approx(55 * plantlife._ft(s.project))
    # the library changes later: offered, not taken on its own
    lib = s.library.plant_library()
    lib.species[plantlibrary.key_of("Acer rubrum")]["MatureHeight"] = "60"
    lib.save("species")
    assert "newer values for 1 species" in " ".join(s.library.library_view().lines)
    assert "1 values" in s.library.take_newer_library_values()


def test_the_folder_setting_is_this_computers(tmp_path, monkeypatch):
    monkeypatch.delenv(plantlibrary.ENV, raising=False)
    monkeypatch.delenv("RIDGE_CONFIG_DIR", raising=False)  # (tools/test.py's own for each process)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert plantlibrary.folder_setting() == ""
    plantlibrary.set_folder_setting(tmp_path / "lib")
    assert plantlibrary.folder_setting() == str(tmp_path / "lib")
    monkeypatch.setenv("RIDGE_CONFIG_DIR", str(tmp_path / "own"))  # (0.105.1: a test process's own folder)
    assert plantlibrary.folder_setting() == ""


def test_the_list_does_not_follow_part_of_its_own_selection(tmp_path):
    """Fen 261205: "every time I click a plant or type or species in the list, all the plants in the viewport
    flicker on and off". A species picked selects its plants; when the view can select only some of them (a
    hidden plant can't be), that part was not the list's own selection, so the list followed it to one plant,
    which selected only that one, and so on."""
    s = hostsession.HostSession()
    s.plants.list_selected_plants(["a", "b", "c"])
    assert s.plants.plant_to_follow(["a", "b"], "a") is None  # (part of the list's own selection)
    assert s.plants.plant_to_follow(["a", "b", "c"], "a") is None
    assert s.plants.plant_to_follow(["d"], "d") == "d"  # (picked in the view by the user)
    assert s.plants.plant_to_follow(["a", "d"], "d") == "d"


def test_lib_plants_lists_every_species_and_saves_to_the_office(site):
    """0.43 (Fen 261209: "Lib > Plants: what a species is ... a species with settings of its own is marked; a
    filter 'only changed'", and the office library standard: Save to office, Update from office)."""
    from ridge_core import panel

    s, t, _els = site
    assert "plant_species" in panel.TAB_SECTIONS["lib"] and panel.LIB_OF["lib_species"] == "plant_species"

    # (0.83.0, Fen 261217: "make the list like the Plantings list"): Type ▸ Species, one type open at a time
    def species():
        return [r for r in s.plants.species_items() if r.level == 1]

    assert not species()
    s.plants.toggle_species_row("type:Tree")
    assert [r.name for r in species()] == ["Acer rubrum", "Quercus alba"]
    assert [r.info for r in species()] == ["Trees", "Trees"] and not any(r.suffix for r in species())
    s.plants.toggle_species_row("type:Forb")
    assert [(r.name, r.info) for r in species()] == [("Athyrium filix-femina", "Forbs")]
    s.plants.toggle_species_row("type:Tree")
    s.plants.set_species_option(t["oak"].GlobalId, "MatureHeight", 75)
    oak = next(r for r in s.plants.species_items() if r.name == "Quercus alba")
    assert oak.suffix == " •" and "set in this project" in oak.note_tip
    s.plants.set_species_filter("changed_only", True)
    assert [r.name for r in species()] == ["Quercus alba"]
    s.plants.set_species_filter("changed_only", False)
    s.plants.set_species_filter("search", "acer")
    assert [r.name for r in species()] == ["Acer rubrum"]
    s.plants.set_species_filter("search", "")
    # the office library: not in it yet, Save to office, then a newer value offered
    v = s.plants.species_options(t["oak"].GlobalId)
    assert "Not in the office plant library yet" in v.lines and [a for a, _l in v.buttons] == [
        "unlock",
        "species_push",
    ]
    assert "into the office library" in s.plants.species_action(t["oak"].GlobalId, "species_push")
    lib = s.library.plant_library()
    assert lib.find("Quercus alba") is not None
    lib.merge([{"Botanical": "Acer rubrum", "Type": "Tree", "MatureHeight": "60"}])
    lib.save("species")
    s.library._library = None
    v = s.plants.species_options(t["maple"].GlobalId)
    assert "species_pull" in [a for a, _l in v.buttons]
    assert "newer values taken" in s.plants.species_action(t["maple"].GlobalId, "species_pull")
    # the Bio row: its status and its species, with the pencil to Lib › Plants
    bio = s.plants.plant_options(t["maple"].GlobalId)
    sp = next(f for f, _v in bio.fields if f.key == "Species")
    assert sp.buttons == (("lib_species", "Edit…"),) and sp.choices[0][0] == t["maple"].GlobalId
