"""0.90.0 in Blender."""

import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_point_cloud_with_no_points_left_draws_empty(opened):  # noqa: F811
    """Fen 261217 (0.89.0, Blender 5.3, Site D): "KeyError: 'bpy_prop_collection[key]: key "position" not found'" at
    opening and at Refresh, and the buildings missing from Structures: a cloud with every point left out (its trees,
    or what is culled under the ground and round buildings) is a point cloud of no points, and Blender gives such a
    cloud no "position" at all. The rest of the view was never drawn."""
    from ridge_blender import display

    obj = display._point_cloud_object("Empty cloud", np.zeros((0, 3)), None)
    assert obj is not None and len(obj.data.points) == 0
    again = display._point_cloud_object("Empty cloud", np.zeros((0, 3)), np.zeros((0, 3)), obj)
    assert again is obj and len(obj.data.points) == 0
    full = display._point_cloud_object("Cloud", np.random.default_rng(1).random((5, 3)) * 10, None, obj)
    assert len(full.data.points) == 5


def test_a_view_not_drawn_whole_reads_nothing_as_added(opened, monkeypatch):  # noqa: F811
    """Fen 261217 (0.89.0): "Edits not refreshed: 80 added" after the view stopped part way: a Refresh or a Save then
    could have written them into the IFC."""
    import bpy
    from ridge_blender import display, view

    s = opened
    del display

    def broken(self):
        raise KeyError('bpy_prop_collection[key]: key "position" not found')

    monkeypatch.setattr(type(s), "_build_view", broken)
    try:
        s.build_view()
    except KeyError:
        pass
    assert s.view_incomplete
    # (0.105.51: made now, after the drawing stopped: what is edited by hand is applied before a drawing, but never
    # from a view that was not drawn whole)
    plants = view.collection("group:entourage")
    me = bpy.data.meshes.new("stray")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new("stray", me)
    plants.objects.link(obj)
    assert not s.pending_edits().get("added")
    monkeypatch.undo()
    s.build_view()
    assert not s.view_incomplete
    assert s.pending_edits().get("added")  # (drawn whole: the same stray is read as added, as it should be)
    bpy.data.objects.remove(obj)
