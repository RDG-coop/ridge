"""0.81.0 in QGIS (Fen 261217): Color by elevation spans the site, not the surroundings."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_color_by_elevation_spans_the_site(session):  # noqa: F811
    from ridge_qgis import styles

    s = session
    d = _panel(s)
    layers = [lyr for lyr in (s.layer(r) for r in d.TERRAIN_ROLES) if lyr is not None]
    whole = styles.elevation_range(layers)
    ext = d._site_extent()
    assert whole is not None and ext is not None
    site = styles.elevation_range(layers, ext)
    assert site is not None and whole[0] - 1e-3 <= site[0] <= site[1] <= whole[1] + 1e-3
    # (QGIS's statistics for an extent gave the whole raster's at the first call: the cells are read instead; the
    # same each time. test_session's test_the_terrain_coloured_by_its_elevation caught it)
    assert styles.elevation_range(layers, ext) == site
    s.elevation.elevation_on = True
    assert d.apply_elevation()
    s.elevation.elevation_on = False
    d.apply_elevation()


def test_show_boundaries_in_qgis(session):  # noqa: F811
    """Fen 261217: "show boundaries", at the top of Terrain Precision, off to start."""
    from ridge_qgis import zone_bounds

    s = session
    d = _panel(s)
    assert not d.boundaries_check.isChecked() and not zone_bounds.layers()
    d.boundaries_check.setChecked(True)
    [lyr] = zone_bounds.layers()
    assert lyr.featureCount() >= 1 and "project" in {f["zone"] for f in lyr.getFeatures()}
    s.load_layers()  # (as it was: kept)
    assert zone_bounds.layers() == [lyr]
    d.boundaries_check.setChecked(False)
    assert not zone_bounds.layers()


def test_plant_visualization_and_the_defaults_are_in_lib_plants(session):  # noqa: F811
    """Fen 261217: "Plant visualization should be under the plants in Lib ... and the defaults under advanced"."""
    from qgis.gui import QgsCollapsibleGroupBox

    from ridge_qgis.ridge_core import plants

    s = session
    d = _panel(s)
    adv = d.findChild(QgsCollapsibleGroupBox, "ridge_plants_lib_advanced")
    assert adv is not None and d.defaults_layout.parentWidget() is adv
    t = plants.add_species(s.project, "Lib Oak", botanical_name="Quercus")
    d.lists["plant_species"].refresh()
    d.lists["plant_species"].provider.picked([t.GlobalId])
    assert d.library_form is not None  # (Plant Visualization: the species picked in Lib)
    # 0.105.23 (Fen 261222: "the name and type should be at the top of the options under the list, and not inside
    # 'plant visualization'"): a form of their own above the caret, with those two; neither in the caret's form
    top = d.library_top_form
    assert top is not None and top.parentWidget() is not d.library_form.parentWidget()
    assert set(top.widgets) == {"Name", "RidgeType"}
    assert not {"Name", "RidgeType"} & set(d.library_form.widgets) and d.library_form.widgets


def test_a_species_is_added_with_plus_in_lib_plants(session):  # noqa: F811
    """0.105.21 (Fen 261222: "under the plants list, there is no plus sign to add a species. I think here a species can
    be added and just have zero trees that are assigned to it"): + in Lib › Plants adds one, with no plants, shown
    below the list for its look."""
    from ridge_qgis.ridge_core import plants

    s = session
    d = _panel(s)
    before = set(plants.species_types(s.project))
    lst = d.lists["plant_species"]
    guid = lst.provider.add()
    added = [k for k in plants.species_types(s.project) if k not in before]
    assert len(added) == 1 and s.project.model.by_guid(guid).Name.startswith("New ")
    assert not s.plants.plants_of_type(guid) and d.library_form is not None


def test_planting_opacity_reaches_every_plant_layer(session):  # noqa: F811
    """0.105.22 (Fen 261222: "a universal opacity setting ... at the top of the plantings panel ... from 0 to 100"):
    Opacity at the top of Planting sets the plant layers' own opacity, kept with the QGIS project and given again to a
    plant layer made later."""
    from qgis.core import QgsProject

    s = session
    d = _panel(s)
    box = d.plant_opacity_box
    assert box.value() == 100
    box.setValue(40)
    assert abs(s.layer("plants").opacity() - 0.4) < 1e-6
    assert QgsProject.instance().readNumEntry("ridge", "plant_opacity", 100)[0] == 40
    s.layer("plants").setOpacity(1.0)  # (as a layer made again starts)
    d._repaint()
    assert abs(s.layer("plants").opacity() - 0.4) < 1e-6
    box.setValue(100)
    assert abs(s.layer("plants").opacity() - 1.0) < 1e-6
