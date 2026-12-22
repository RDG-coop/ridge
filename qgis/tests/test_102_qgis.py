"""0.102.0 (Fen 261220) in QGIS: a Forest's mix as a list (species, %), Even out; From Ridge Points: Bring in
again, Remove what was brought in, Let go of the file."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_forests_mix_is_a_list(session):  # noqa: F811
    from ridge_qgis.ridge_core import plants

    s = session
    maple = plants.add_species(s.project, "Red maple", "Acer rubrum")
    pine = plants.add_species(s.project, "White pine", "Pinus strobus")
    for t in (maple, pine):
        plants.set_plant_type(s.project, t, "Tree")
    woods = plants.add_species(s.project, "Woods")
    plants.set_plant_type(s.project, woods, plants.FOREST)
    d = _panel(s)
    d.refresh_ui()
    d.show_plant_library(woods.GlobalId)
    mix = d.lists["forest_mix"]
    assert mix.provider.items() == []
    k = mix.provider.add()
    mix.provider.set_option(int(k), "plant", maple.GlobalId)
    mix.provider.set_option(int(k), "share", 60.0)
    mix = d.lists["forest_mix"]  # (the form is built again after a change)
    k2 = mix.provider.add()
    mix = d.lists["forest_mix"]
    mix.provider.set_option(int(k2), "plant", pine.GlobalId)
    mix = d.lists["forest_mix"]
    pairs = plants.forest_pairs(s.project, woods)
    assert [g for g, _ in pairs] == [maple.GlobalId, pine.GlobalId] and float(pairs[0][1]) == 60.0
    assert len(mix.provider.items()) == 2
    d._forest_even(woods.GlobalId)
    shares = {round(sh, 3) for _, sh in plants.forest_pairs(s.project, woods)}
    assert len(shares) == 1
    d.lists["forest_mix"].provider.remove(k2)
    assert len(plants.forest_pairs(s.project, woods)) == 1


def test_bring_in_again_remove_and_let_go(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import fromscan
    from ridge_qgis.ridge_core.fromscan_sample import sample

    s = session
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    d = _panel(s)
    d.refresh_ui()
    assert d.use_scan_file(gp)
    before = s.layer("plants").featureCount()  # (the site's own plants)
    s.scan.set_scan_setting("within", fromscan.WITHIN_ALL)
    got = d.bring_in_scan_again()
    assert got is not None and len(got) == 2
    trees = len(fromscan.scanned(s.project, "tree"))
    assert trees > 0 and s.layer("plants").featureCount() == before + trees
    again = d.bring_in_scan_again()  # (nothing new: every one updated, none added)
    assert again[0].added == 0 and len(fromscan.scanned(s.project, "tree")) == trees
    asked = []
    monkeypatch.setattr(d, "_ask_scan_remove", lambda came: asked.append(came) or None)
    d.remove_scan_all()  # (Cancel: nothing taken out)
    assert asked and len(fromscan.scanned(s.project, "tree")) == trees
    monkeypatch.setattr(d, "_ask_scan_remove", lambda came: "all")
    d.remove_scan_all()
    assert not fromscan.scanned(s.project, "tree") and not fromscan.scanned(s.project, "building")
    assert s.layer("plants").featureCount() == before
    d.forget_scan_file()
    assert s.scan.scan_path == "" and s.scan.scan_run is None


def test_a_forests_tree_moved_to_a_species_of_its_own(session, tmp_path):  # noqa: F811
    """Fen 261220: "individual trees can be pulled to Tree type": a plant's Species in its options."""
    from ridge_qgis.ridge_core import fromscan, plants
    from ridge_qgis.ridge_core.fromscan_sample import sample

    s = session
    oe, on, oz = s.project.origin
    gp = sample(tmp_path / "site_points.gpkg", oe - 150, on - 150, oz, version=5)
    d = _panel(s)
    d.refresh_ui()
    assert d.use_scan_file(gp)
    s.scan.set_scan_setting("within", fromscan.WITHIN_ALL)
    d.bring_in_scan("trees")
    oak = plants.add_species(s.project, "Red oak", "Quercus rubra")
    plants.set_plant_type(s.project, oak, "Tree")
    tree = fromscan.scanned(s.project, "tree")[0]
    d.lists["plants"].provider.set_option(tree.GlobalId, "Species", oak.GlobalId)
    assert plants.ifcopenshell.util.element.get_type(tree) == oak


def test_every_list_keeps_the_standard(session):  # noqa: F811
    """ARCHITECTURE §9.4 (0.102.0): every list picks several (Shift, Ctrl/Cmd: the tree's extended selection); the eye
    at the top wherever the rows have eyes (Structures too)."""
    from qgis.PyQt.QtWidgets import QAbstractItemView as _V
    from ridge_qgis.ridge_core import panel

    d = _panel(session)
    d.refresh_ui()
    assert d.lists
    for key, lst in d.lists.items():
        if panel.picks_several(key):
            assert lst.tree.selectionMode() == _V.SelectionMode.ExtendedSelection, key
        if hasattr(lst.provider, "set_shown"):
            assert "show_all" in lst.buttons, key
    assert "show_all" in d.lists["buildings"].buttons
