"""Lib › Plants in Blender (0.43, Fen 261209: "Lib > Plants: what a species is ... Bio keeps the plants ... with a
species pulldown and pencil")."""

from types import SimpleNamespace

import bpy
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


class Flat:
    def sample(self, xy):
        return [0.0] * len(xy)


def test_lib_plants_and_the_pencil_from_bio(opened, tmp_path, monkeypatch):  # noqa: F811
    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import panel, plantlibrary, plants

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    s = opened
    p = s.project
    oak = plants.add_species(p, "Quercus alba", "Quercus alba")
    plants.set_plant_type(p, oak, "Tree")
    plants.place_plant(p, oak, 0.0, 0.0, Flat(), sid=s.sid)
    s.plants.reveal_species(oak.GlobalId)  # (0.83.0: Lib › Plants is Type ▸ Species, its type opened)
    lists.sync()
    wm = bpy.context.window_manager
    assert "Quercus alba" in [r.title for r in wm.ridge_list_plant_species]
    # the panel in the Lib tab: its filter and its list
    log = []
    ctx = SimpleNamespace(scene=bpy.context.scene, window_manager=wm, region=SimpleNamespace(width=320),
                          active_object=None, view_layer=bpy.context.view_layer)  # fmt: skip
    ui.RIDGE_PT_plant_species.draw(SimpleNamespace(layout=_Layout(log)), ctx)  # (each property drawn exists)
    assert panel.tab_of("plant_species") == "lib"
    # a value set here: marked, and the filter shows only those
    assert lists.select("plant_species", oak.GlobalId)
    lists.set_option("plant_species", oak.GlobalId, "MatureHeight", 75.0)
    assert any(it.suffix == " •" for it in s.plants.species_items())
    wm.ridge_species_changed_only = True
    rows = [r.name.strip() for r in wm.ridge_list_plant_species if not r.ident.startswith("type:")]
    assert rows == ["Quercus alba •"]  # (marked: set here; 0.83.0: under its type's row)
    wm.ridge_species_changed_only = False
    # Save to office
    assert bpy.ops.ridge.list_action(key="plant_species", action="species_push") == {"FINISHED"}
    assert s.library.plant_library().find("Quercus alba") is not None
    # Bio: the species' row has its status and the species with the pencil, which comes here
    view = s.plants.plant_options(oak.GlobalId)
    keys = [f.key for f, _v in view.fields]  # (0.87.0: then how its plants were planted, for all of them)
    assert keys[:2] == ["Species", "PlantStatus"] and all(k.startswith("run:") for k in keys[2:])  # (0.105.21)
    wm.ridge_tab = "bio"
    assert bpy.ops.ridge.go_lib(section="plant_species", value=oak.GlobalId) == {"FINISHED"}
    assert wm.ridge_tab == "lib" and lists.current("plant_species") == oak.GlobalId


def test_lib_plants_bin_removes_the_species_and_its_plants(opened):  # noqa: F811
    """0.43: Lib › Plants' bin is the plants list's (both apps)."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants

    s = opened
    fig = plants.add_species(s.project, "Ficus carica", "Ficus carica")
    plants.set_plant_type(s.project, fig, "Shrub")
    plants.place_plant(s.project, fig, 3.0, 3.0, Flat(), sid=s.sid)
    s.plants.reveal_species(fig.GlobalId)  # (0.83.0: Lib › Plants is Type ▸ Species, its type opened)
    lists.sync()
    assert lists.select("plant_species", fig.GlobalId)
    assert bpy.ops.ridge.list_remove("EXEC_DEFAULT", key="plant_species") == {"FINISHED"}
    assert not any(t.GlobalId == fig.GlobalId for t in plants.species_types(s.project).values())
