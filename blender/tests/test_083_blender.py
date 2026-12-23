"""0.83.0 in Blender (Fen 261217, three screenshots): the plants' panels."""

import inspect

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_planting_and_lib_plants_as_fen_laid_them_out(opened):  # noqa: F811
    """ "Place by Clicking on Terrain should be just below the list"; the office plant library "under Lib > Plants";
    "the no two alike and complex models carrots can also go under advanced"; "The land fx import and export buttons
    should be under advanced"; Show plant labels' box beside its label."""
    from ridge_blender import ui

    planting = inspect.getsource(ui.RIDGE_PT_planting.draw)
    assert "after_list=place" in planting and "_office_library" not in planting
    assert "ridge_plant_variety" not in planting and 'split_row(top, panel.LABELS["plant_labels"])' in planting
    assert "_office_library" in inspect.getsource(ui.RIDGE_PT_plant_species.draw)
    adv = inspect.getsource(ui._plants_advanced)
    assert "_plant_looks_advanced" in adv and "ridge.import_landfx" in adv and "ridge.export_landfx" in adv


def test_lib_plants_types_open_and_the_pencil_opens_its_type(opened):  # noqa: F811
    """ "Can These Type settings also be in the List in Lib > Plants (make the list like the Plantings list)?"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants
    from ridge_blender.session import SESSION

    t = plants.add_species(SESSION.project, "Lib Oak 83", botanical_name="Quercus rubra")
    plants.set_plant_type(SESSION.project, t, "Tree")
    SESSION.plants.species_open_type = None
    lists.sync_list("plant_species")
    rows = bpy.context.window_manager.ridge_list_plant_species
    assert all(r.level == 0 for r in rows) and any(r.ident == "type:Tree" for r in rows)
    assert bpy.ops.ridge.list_caret(key="plant_species", ident="type:Tree") == {"FINISHED"}
    rows = bpy.context.window_manager.ridge_list_plant_species
    assert any(r.ident == t.GlobalId and r.level == 1 for r in rows)
    bpy.ops.ridge.list_caret(key="plant_species", ident="type:Tree")  # (closed)
    assert lists.go_lib("plant_species", t.GlobalId)  # (the pencil: its type opened, it picked)
    assert lists.current("plant_species") == t.GlobalId


def test_a_plants_own_values_are_marked(opened):  # noqa: F811
    """ "any individual plant with its settings localized have its text maybe be a color like green": Blender's text
    has no colour, so a green mark beside it and beside its row."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants
    from ridge_blender.session import SESSION

    els = plants.plants(SESSION.project)
    if not els:  # (the fixture's plants; else one placed)
        oak = plants.add_species(SESSION.project, "Own Oak", botanical_name="Quercus alba")
        els = [plants.place_plant(SESSION.project, oak, 0.0, 0.0, SESSION.grade(), sid=SESSION.sid)]
    one = els[0].GlobalId
    SESSION.plants.set_plant_option(one, "PlantedHeight", 6.0)
    assert any(f.own for f, _v in SESSION.plants.plant_options(one).fields if f.key == "PlantedHeight")
    assert lists.OWN_ICON != "NONE"  # (0.105.30: an icon this Blender has: 5.3 renamed it)
    SESSION.plants.set_plant_filter("PlantShow", "edited")
    assert all(it.level < 2 or it.own for it in SESSION.plants.plant_items())
    SESSION.plants.set_plant_filter("PlantShow", "all")
