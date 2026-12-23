"""0.105.21 (Fen 261222, testing 0.105.20 on Site E): species added with no plants, moved from a Forest from the
species' row, said in plain words."""

import json
from test_102_core import _scan_site, _session

from ridge_core import clearing, crop, fromscan, log, plantbrowser, plants


def test_a_species_is_added_with_no_plants_of_the_picked_rows_type(tmp_path):
    """Fen 261222: "under the plants list, there is no plus sign to add a species. I think here a species can be added
    and just have zero trees that are assigned to it": + adds one of the picked row's type (a Tree when nothing is
    picked), named to be found, with no plants, opened in Lib › Plants."""
    p, gp = _scan_site(tmp_path)
    s = _session(p, gp)
    first = s.plants.add_new_species(None)
    t = p.model.by_guid(first)
    assert t.Name == "New tree" and plants.plant_type(t) == "Tree" and not s.plants.plants_of_type(first)
    second = s.plants.add_new_species(first)  # (picked: a Tree species: another Tree)
    assert p.model.by_guid(second).Name == "New tree 2"
    shrub = s.plants.add_new_species(plantbrowser.TYPE_ROW + "Shrub")
    assert plants.plant_type(p.model.by_guid(shrub)) == "Shrub" and p.model.by_guid(shrub).Name == "New shrub"
    woods = s.plants.add_new_species(plantbrowser.TYPE_ROW + plants.FOREST)
    assert plants.is_forest(p.model.by_guid(woods))
    assert s.plants.species_open_type == plants.list_type(p.model.by_guid(woods))  # (Lib › Plants opened at it)
    # it can go into a Forest's mix: + there offers it
    k = s.planting.add_forest_mix(woods)
    assert plants.forest_pairs(p, p.model.by_guid(woods))[k][0] in {first, second, shrub}


def test_a_forests_trees_move_to_a_tree_from_the_species_row(tmp_path):
    """Fen 261222: "when I select a tree in the forest, it doesnt give me the option to change its type to tree, so
    that it takes it out of the forest ... there should be a pulldown for 'type' above the status": a species' row
    offers every species, its type said, above Status; choosing one moves the plants picked (on the map, in the
    view), else all of the species' plants. A plant's own row the same, above its Status."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    trees = fromscan.scanned(p, "tree")
    forest = plants.ifcopenshell.util.element.get_type(trees[0])
    assert plants.is_forest(forest)
    maple = p.model.by_guid(s.plants.add_new_species(None))
    view = s.plants.plant_options(forest.GlobalId)
    keys = [f.key for f, _v in view.fields]
    assert keys.index("Species") < keys.index("PlantStatus")
    field = view.fields[keys.index("Species")][0]
    labels = dict(field.choices)
    assert labels[maple.GlobalId].endswith("(Tree)") and labels[forest.GlobalId].endswith("(Forest)")
    one = s.plants._one_plant_options(trees[1].GlobalId)
    assert [f.key for f, _v in one.fields][:2] == ["PlantIn", "Species"]  # (0.105.23: Type above it)
    s.plants.set_plant_option(forest.GlobalId, "Species", maple.GlobalId, selected=[trees[0].GlobalId])
    assert plants.ifcopenshell.util.element.get_type(trees[0]) == maple
    assert all(plants.ifcopenshell.util.element.get_type(t) == forest for t in trees[1:])
    s.plants.set_plant_option(forest.GlobalId, "Species", forest.GlobalId)  # (the same: nothing)
    assert all(plants.ifcopenshell.util.element.get_type(t) == forest for t in trees[1:])
    shown = s.plants.plants_of_type(forest.GlobalId)  # (none picked: all of them shown in this state)
    s.plants.set_plant_option(forest.GlobalId, "Species", maple.GlobalId)
    assert all(plants.ifcopenshell.util.element.get_type(p.model.by_guid(g)) == maple for g in shown)


def test_a_forests_heading_of_one_forest_stands_for_it(tmp_path):
    """Fen 261222 (Site E: its mix showed empty): the Forests heading in Bio › Planting, with one forest under it,
    shows that forest below the list (and its mix); a heading of several shows none."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    forest = plants.ifcopenshell.util.element.get_type(fromscan.scanned(p, "tree")[0])
    heading = plantbrowser.TYPE_ROW + plants.FOREST
    assert s.plants.species_of_row(heading) == forest.GlobalId
    s.plants.add_new_species(heading)
    assert s.plants.species_of_row(heading) is None  # (two forests: which, the list says)


def test_what_ridge_says_on_purpose_is_said_in_plain_words():
    """Fen 261222: "ValueError: Every species of the project is in this mix already: add a plant in Planting first"
    shown as an error. What Ridge raises to tell the person (a ValueError, or Ridge Core's own kinds of it) is shown as
    its words alone; a fault in the code keeps its kind and its traceback."""
    assert log.said(ValueError("x")) and log.said(clearing.ClearingError("x")) and log.said(crop.CropError("x"))
    assert not log.said(TypeError("x")) and not log.said(KeyError("x")) and not log.said(RuntimeError("x"))


def test_a_forests_plus_makes_a_species_when_none_is_left(tmp_path):
    """0.105.23 (Fen 261222: "Im still getting that same error when I try to add a species to the forest list" ...
    "you had to make it first as a new species"): with every species in the mix already, + on the mix makes a new
    one (a tree, no plants) and adds it; no error."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    forest = plants.ifcopenshell.util.element.get_type(fromscan.scanned(p, "tree")[0])
    while True:  # (until every species there is in it)
        have = {g for g, _s in plants.forest_pairs(p, forest)}
        free = [t for t in plants.species_types(p).values() if t.GlobalId not in have and not plants.is_forest(t)]
        if not free:
            break
        s.planting.add_forest_mix(forest.GlobalId)
    before = set(plants.species_types(p))
    k = s.planting.add_forest_mix(forest.GlobalId)
    made = [t for name, t in plants.species_types(p).items() if name not in before]
    assert len(made) == 1 and plants.forest_pairs(p, forest)[k][0] == made[0].GlobalId
    assert plants.plant_type(made[0]) == "Tree" and not s.plants.plants_of_type(made[0].GlobalId)


def test_one_tree_of_a_picked_forest_clicked_in_the_view_is_followed(tmp_path):
    """0.105.23 (Fen 261222: "when I select an individual tree in the forest, it doesnt go to the same tree in the
    Planting list. It should"): the forest's row picked selects all its trees (the list's own selection, never
    followed: 0.29, 0.31); one of them then clicked in the view is the person's, and the list goes to it."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    ids = [t.GlobalId for t in fromscan.scanned(p, "tree")]
    s.plants.list_selected_plants(ids)
    assert s.plants.plant_to_follow(ids, ids[0]) is None  # (the list's own selection, all of it)
    assert s.plants.plant_to_follow([ids[1]], ids[1]) is None  # (at once: still the list's doing)
    s.plants._list_selected_at -= 5.0  # (a moment later)
    assert s.plants.plant_to_follow([ids[1]], ids[1]) == ids[1]
    assert s.plants.plant_to_follow(ids, ids[0]) is None


def test_a_forests_tree_made_a_tree_keeps_the_species_it_was_drawn_as(tmp_path):
    """0.105.23 (Fen 261222: "it still doesnt give me the type option to change it to a tree (so that its not longer
    in the forest, in that case it should keep its species that was assigned to it in the forest) ... a pulldown for
    'type' above the status"): Type, above Species and Status, on one tree; Its own species moves a Forest's tree to
    the species the Forest drew it as; Forest puts it back in the project's Forest."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    tree = fromscan.scanned(p, "tree")[0]
    get_type = plants.ifcopenshell.util.element.get_type
    forest = get_type(tree)
    oak = p.model.by_guid(s.plants.add_new_species(None))
    plants.set_forest_pairs(p, forest, [[oak.GlobalId, 100.0]])
    drawn = plants.forest_pick(p, forest, tree.GlobalId)
    assert drawn == oak
    keys = [f.key for f, _v in s.plants._one_plant_options(tree.GlobalId).fields]
    assert keys[:3] == ["PlantIn", "Species", "PlantStatus"]
    assert s.plants._one_plant_options(tree.GlobalId).fields[0][1] == "forest"
    s.plants.set_plant_option(tree.GlobalId, "PlantIn", "own")
    assert get_type(tree) == drawn and not plants.is_forest(get_type(tree))
    assert s.plants._one_plant_options(tree.GlobalId).fields[0][1] == "own"
    s.plants.set_plant_option(tree.GlobalId, "PlantIn", "forest")
    assert get_type(tree) == forest


def test_a_species_name_and_type_are_drawn_apart_from_plant_visualization(tmp_path):
    """0.105.23 (Fen 261222: "the name and type should be at the top of the options under the list, and not inside
    'plant visualization'"): both apps draw `panel.SPECIES_TOP` just under the list (`only_keys`) and the rest in
    Plant Visualization (`without_keys`); between them nothing is lost or drawn twice."""
    from ridge_core import panel

    p, gp = _scan_site(tmp_path)
    s = _session(p, gp)
    oak = p.model.by_guid(s.plants.add_new_species(None))
    view = panel.plant_library_options(p, oak.GlobalId)
    top, rest = panel.only_keys(view, panel.SPECIES_TOP), panel.without_keys(view, panel.SPECIES_TOP)
    assert [f.label for f, _v in top.fields] == ["Name", "Type"]
    assert sorted(f.key for f, _v in top.fields + rest.fields) == sorted(f.key for f, _v in view.fields)
    assert not {f.key for f, _v in rest.fields} & set(panel.SPECIES_TOP) and rest.lines == view.lines


def test_a_scanned_trees_species_is_renamed_and_chosen_like_any_other(tmp_path):
    """0.105.23 (Fen 261222: "when a tree was set to 'unknown' from the Ridge Points import, that name is fixed, when
    I change it in the settings below it doesnt change. I think rather than having ridge points come in as a special
    unknown species, there should just be a default that can be changed"). Three things: a species whose botanical
    name is only a name Ridge gave it shows its own Name in the lists (a file renamed before this build too); a
    rename takes such a name with it; and the species the scan's trees come in as is a setting, kept by its id, so
    renaming it never makes a second one, and any species can be chosen."""
    import pytest

    from ridge_core import panel, plantlibrary
    from ridge_core.pset_cache import cached_pset

    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    # a file from before: "Unknown tree", renamed there to Maple; the list showed "Unknown tree" still
    old = plants.add_species(p, "Unknown tree", "Unknown tree")
    old.Name = "Maple"
    assert plantlibrary.species_name(old) == "Maple"
    # renamed now: its standard names go with it
    other = plants.add_species(p, "Unknown tree", "Unknown tree")
    s.plants.set_plant_option(other.GlobalId, "Name", "Red oak")
    veg = cached_pset(other, "Pset_VegetationCommon")
    assert (other.Name, veg["BotanicalName"], veg["LocalName"]) == ("Red oak", "Red oak", "Red oak")
    real = plants.add_species(p, "Lib Oak", botanical_name="Quercus alba")  # (a real botanical name stays)
    s.plants.set_plant_option(real.GlobalId, "Name", "White oak")
    assert cached_pset(real, "Pset_VegetationCommon")["BotanicalName"] == "Quercus alba"
    assert plantlibrary.species_name(real) == "Quercus alba"
    # the scan's trees: a Forest by default, found by its id once made
    assert fromscan.tree_species(p, make=False) is None
    s.scan.bring_in_scan_again()
    forest = fromscan.tree_species(p)
    get_type = plants.ifcopenshell.util.element.get_type
    assert plants.is_forest(forest) and fromscan.settings(p)["trees_as"] == forest.GlobalId
    assert all(get_type(t) == forest for t in fromscan.scanned(p, "tree"))
    s.plants.set_plant_option(forest.GlobalId, "Name", "Back woods")
    n = len(plants.species_types(p))
    s.scan.bring_in_scan_again()
    assert fromscan.tree_species(p) == forest and len(plants.species_types(p)) == n  # (no second Forest)
    assert panel.scan_trees_as_choices(p)[0] == (forest.GlobalId, "Back woods (Forest)")
    # another species chosen: what comes in from now on is that
    assert s.scan.set_scan_setting("trees_as", other.GlobalId) == ""
    assert fromscan.tree_species(p) == other and panel.scan_trees_as_choices(p)[0][0] == other.GlobalId
    with pytest.raises(ValueError, match="a species of the project"):
        fromscan.set_settings(p, trees_as="nothing")


def test_a_species_row_builds_its_planted_fields_once_for_plants_that_are_alike(tmp_path, monkeypatch):
    """0.105.25 (Fen 261222, Site E, a Forest of 2,697 scanned trees picked: "Slow: working out the panel's options
    ... took 1.7 s" at every redraw): each tree's whole options were built to read a few planted fields. Trees that
    are alike in what those fields read (a scanned tree's own height is no part of them) are worked out once; one
    with a planted size of its own is still told apart, and the row says (mixed)."""
    from ridge_core import plantbrowser

    p, gp = _scan_site(tmp_path)
    s = _session(p, gp)
    forest = plants.add_species(p, "Row oak")
    trees = plants.place_plants(p, forest, [(float(k), 0.0, 0.0) for k in range(6)], sid=s.sid)
    for k, t in enumerate(trees):  # (as a scanned tree's own height: different tree by tree, no part of its fields)
        p.set_pset(t, "Ridge_Plant", {plantbrowser.OWN: json.dumps({"MatureHeight": 30.0 + k})})
    assert len(plantbrowser.plants_of_row(p, forest.GlobalId, s.sid)) == 6
    calls = []
    real = plantbrowser.plant_fields
    monkeypatch.setattr(plantbrowser, "plant_fields", lambda *a, **k: calls.append(1) or real(*a, **k))
    fields = {f.key: f for f, _v in s.plants.plant_options(forest.GlobalId).fields}
    assert len(calls) == 1 and "(mixed)" not in fields[plantbrowser.RUN + "PlantedHeight"].label
    s.plants.set_plant_option(trees[0].GlobalId, "PlantedHeight", 9.0)
    calls.clear()
    fields = {f.key: f for f, _v in s.plants.plant_options(forest.GlobalId).fields}
    assert len(calls) == 2 and "(mixed)" in fields[plantbrowser.RUN + "PlantedHeight"].label
