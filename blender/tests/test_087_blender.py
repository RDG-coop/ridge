"""0.87.0 in Blender: the Graded ground tolerance; a species' row sets how all its plants were planted."""

import inspect

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


class Flat:
    def sample(self, xy):
        return [0.0] * len(xy)


def test_the_graded_ground_tolerance_is_a_field_in_terrain_precision(opened):  # noqa: F811
    from ridge_blender import props, ui

    s = opened
    wm = bpy.context.window_manager
    assert "ridge_graded_tolerance" in inspect.getsource(ui._terrain_precision)
    props.sync_precision()
    assert wm.ridge_graded_tolerance == 0.0  # (not set: as the project area)
    wm.ridge_graded_tolerance = 0.05
    assert abs(s.precision.graded_tolerance() - 0.05) < 1e-6 and s.precision.precision_pending
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    wm.ridge_graded_tolerance = 0.0
    assert s.precision.graded_tolerance() == 0.0


def test_a_species_row_in_planting_sets_all_its_plants(opened):  # noqa: F811
    """Fen 261217: "these same [settings] should be available for species too, as species might be planted in runs
    where all those settings would be the same"."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plantbrowser, plants

    s = opened
    oak = plants.add_species(s.project, "Run Oak", "Quercus alba")
    plants.set_plant_type(s.project, oak, "Tree")
    els = [plants.place_plant(s.project, oak, 4.0 * k, 0.0, Flat(), sid=s.sid) for k in range(3)]
    lists.sync()
    view = lists.options("plants", oak.GlobalId)
    keys = [f.key for f, _v in view.fields]
    assert plantbrowser.RUN + "PlantedHeight" in keys and plantbrowser.RUN + "GroundTreatment" in keys
    lists.set_option("plants", oak.GlobalId, plantbrowser.RUN + "PlantedHeight", 7.0)
    assert all(plantbrowser.plant_own(e).get("PlantedHeight") == 7.0 for e in els)
