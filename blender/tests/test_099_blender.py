"""0.99.0 (Fen 261220) in Blender: a pond's outline named as one and picked from its list; plants with snow."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_drawn_pond_has_its_own_outline_and_the_list_picks_it(opened):  # noqa: F811
    """Fen 261220: "When I add a new drawn pond, it comes up in the layers as 'plan outline drawn' ... when I click
    the list item under the water tab, it does not select the outline ... whenever something is selected in a list,
    it should be selected in the viewport and the layers"."""
    from ridge_blender import lists, pond_view

    s = opened
    assert bpy.ops.ridge.kept_add(key="ponds", how="pond_draw") == {"FINISHED"}
    ident = lists.current("ponds")
    obj = bpy.context.view_layer.objects.active
    assert obj.name.startswith("Pond outline") and obj.get(pond_view.POND) == ident
    assert not [o for o in bpy.data.objects if o.name.startswith("Plan outline")]
    obj.select_set(False)
    lists.select("ponds", ident)
    assert obj.select_get() and bpy.context.view_layer.objects.active == obj  # (the list's pick: the view's)
    # reshaped in the view: the pond takes it at Refresh
    from ridge_blender.ridge_core import water

    before = water.pond(s.project, ident)["geom"].area
    obj.data.vertices[0].co.x -= 10.0 * s.scale
    assert pond_view.take_edits(s) == 1 and water.pond(s.project, ident)["geom"].area != before
    assert s.kept_remove("ponds", ident)
    pond_view.drop_gone(s)
    assert not pond_view._objects()


def test_plants_with_snow_on_a_snowy_day(opened):  # noqa: F811
    """Fen 261220: Botaniq's winter model where there is one, else Ridge's snow on the plant's own model; from the
    snow set in Bio › Seasons › Snow (Plants snowy from); none in summer."""
    from ridge_blender import plant_looks, plant_models
    from ridge_blender.ridge_core import snow

    s = opened
    plants = [o for o in bpy.data.objects if o.get("ridge_kind") == "plant"]
    facts = plant_looks._facts(s, plants) if plants else {}
    with_model = [o for o in plants if o.name in facts and plant_models.model_mesh(facts[o.name][2]) is not None]
    me = bpy.data.meshes.new(f"{plant_models.PREFIX}: Made-up tree")
    v = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 2), (1, 0, 2), (0, 1, 2)]
    me.from_pydata(v, [], [(0, 1, 2), (3, 4, 5)])
    snowy = plant_models.lumped(me)
    assert snowy is not me and snowy.name.endswith("[snow]") and len(snowy.vertices) > len(me.vertices)
    assert snowy.materials[-1].name == plant_models.SNOW_MAT
    assert plant_models.lumped(me) is snowy  # (made once)
    snow.set_setting(s.project, "Source", "typed")
    snow.set_setting(s.project, "On", True)
    snow.set_setting(s.project, "PlantsFrom", 1.0)
    s.timeline.set_season_date(1, 20)
    assert snow.on_plants(s.project, s.timeline.season_day)
    bpy.context.scene.ridge_plant_level = "COMPLEX"
    plant_looks.apply_life(s)
    if with_model:
        assert any(o.data.name.endswith("[snow]") or o.data.name.endswith("(snow)") for o in with_model)
    s.timeline.set_season_date(7, 20)
    plant_looks.apply_life(s)
    assert not any(o.data.name.endswith("[snow]") for o in plants)
    snow.set_setting(s.project, "On", False)
    assert np.isfinite(len(plants))
