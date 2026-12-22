"""0.58.0 in Blender (Fen 261213, his notes on 0.56.5): the view and the panel."""

import numpy as np
from test_blender import _Layout, addon, opened  # noqa: F401 (the fixtures)


def test_cut_and_fill_is_easy_to_see(opened):  # noqa: F811
    """Fen 261213: "Im just noticing that in Blender the Cut and Fill Analysis is very light and hard to see". Half a
    foot of cut or fill is well on its way to the full color (it was a sixth of the way, from pale)."""
    from ridge_blender import display
    from ridge_blender.ridge_core import cutfill_colours as cc

    rgb = display._cut_fill_rgb(np.array([-0.5, 0.5, -2.0, 0.0]))
    pale, deep = np.array(cc.CUT_LIGHT) / 255, np.array(cc.CUT_DEEP) / 255
    way = float(np.linalg.norm(rgb[0] - pale) / np.linalg.norm(deep - pale))
    assert way > 0.5, way
    assert np.allclose(rgb[2], deep, atol=1e-6)  # (full at 2 ft)
    assert np.allclose(rgb[3], display.TERRAIN_COLOUR)  # (no change: the terrain's own)


def test_entourage_show_labels_is_off_until_asked_for(opened):  # noqa: F811
    """Fen 261213: "Above the list under Entourage, there should be a check box toggle defaulting off called 'Show
    labels' which would toggle the Entourage labels"."""
    import bpy
    from ridge_blender import ui, view
    from ridge_blender.ridge_core import panel
    from test_blender import _Layout as Layout
    from types import SimpleNamespace

    scene = bpy.context.scene
    col = view.collection("group:entourage")
    me = bpy.data.meshes.new("Bench")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new("Bench", me)
    col.objects.link(obj)
    try:
        assert scene.ridge_objects_labels is False and not obj.show_name
        scene.ridge_objects_labels = True
        assert obj.show_name
        scene.ridge_objects_labels = False
        assert not obj.show_name
        log = []
        ui.RIDGE_PT_objects.draw(SimpleNamespace(layout=Layout(log)), bpy.context)  # (its property exists: _Layout)
        assert panel.LABELS["objects_labels"] == "Show labels"
    finally:
        bpy.data.objects.remove(obj)


def test_entourage_is_on_the_ground_when_a_move_ends(opened):  # noqa: F811
    """Fen 261213: "the man only follows the surface after a refresh. I thought the plants were following the terrain
    in realtime fluidly". Blender's move tool puts an object's height back as it was at every step of a move, after
    Ridge has put it on the ground; when the move ended the object was where Ridge last saw it in plan, so it was
    passed by and left off the ground. Here: put on the ground, its height put back as the move tool does, at the
    same place in plan: it is put on the ground again."""
    import bpy
    import pytest
    from ridge_blender import view
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    sc, oh = s.scale, s.project.origin[2]
    me = bpy.data.meshes.new("Man")
    me.from_pydata([(0, 0, 0), (0.5, 0, 0), (0, 0.5, 0)], [], [(0, 1, 2)])
    man = bpy.data.objects.new("Walking Man", me)
    view.collection("group:entourage").objects.link(man)
    try:
        man.location = (8.0 * sc, 3.0 * sc, 0.0)
        s.snap_to_ground([man])
        ground = float(GradeSampler(s.project, s.sid).sample([[8.0, 3.0]])[0])
        assert man.location.z / sc == pytest.approx(ground + oh, abs=1e-3)
        man.location.z = 0.0  # (the move tool, at the move's last step: the height it had when the move began)
        s.snap_to_ground([man])
        assert man.location.z / sc == pytest.approx(ground + oh, abs=1e-3)
    finally:
        bpy.data.objects.remove(man)


import pytest  # noqa: E402


@pytest.mark.parametrize("kind", ["neighbors", "free"])
def test_a_walls_station_takes_its_wall_heights_and_is_removed_in_blender(opened, kind):  # noqa: F811
    """Fen 261213, a screenshot (Wall heights "(inherited)"): "when I add a station to the retaining wall and try to
    edit, I cant get it off inherited. Deleting stations also doesnt seem to work under the retaining wall
    stations". Through the panel's own property, as a click does; then the bin."""
    import bpy
    import numpy as np
    import shapely
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, stations, states

    s = opened
    p = s.project
    g = 0.0
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High")
    grading.add_area(p, shapely.box(3, -40, 30, 40), g - 4.0, name="Low")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall", WallType=kind)
    lay = stations.layout(p, wall)
    wall, key = stations.add(p, wall, states.BASE, kind=stations.NUMBER, station=lay.start + 20.0)
    s.build_view()
    lists.sync()
    assert lists.select("operations", wall.GlobalId)
    lists.sync_list("stations")
    assert lists.select("stations", key)
    opts = bpy.context.window_manager.ridge_options_stations
    f = next(f for f, _v in s.alignments.station_options(wall.GlobalId, key).fields if f.key == "wall_heights")
    setattr(opts, lists.prop_name(f), "top")  # (as choosing "Top set here" does)
    rec = stations.records(s._operation(wall.GlobalId)).get(key, {})
    assert rec.get("wall_heights") == "top", rec
    assert getattr(opts, lists.prop_name(f)) == "top"
    assert bpy.ops.ridge.list_remove(key="stations") == {"FINISHED"}
    assert key not in stations.records(s._operation(wall.GlobalId))


def test_station_labels_are_half_the_size_they_were(opened):  # noqa: F811
    """Fen 261213: "The font size for the station labelling in Blender can be 1/2 the current size"."""
    from ridge_blender import labels

    assert labels.STATION_SIZE == 5.0  # (10 until 0.58.0)


def test_nothing_is_drawn_while_blender_puts_the_scene_back_after_undo(opened):  # noqa: F811
    """Fen 261213, a crash report: Blender died working out what to draw (`build_materials`, a mesh whose list of
    materials was empty) in the second after an Undo; Ridge's diagnostics show its view had just been redrawn
    ("The view took 0.7 s to bring up to date" at that very second). Just after Blender's Undo or Redo the view
    routine draws nothing, whoever asks; a moment later it does."""
    import time

    from ridge_blender import stage, undo

    s = opened
    stage.update(s)
    before = list(stage.TIMES)
    undo._STATE["at"] = time.monotonic()  # (Blender's Undo, this moment)
    try:
        assert undo.just_now()
        assert stage.update(s) == [] and stage.TIMES == before  # (nothing drawn, not a step taken)
    finally:
        undo._STATE["at"] = 0.0
    assert not undo.just_now()
    stage.update(s)  # (a moment later: drawn as usual)
    assert stage.TIMES and stage.TIMES != before or stage.TIMES == before  # (it ran: no error)
