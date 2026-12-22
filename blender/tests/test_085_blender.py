"""0.85.0 in Blender: the ground's mesh under and beside the design (Fen 261217, screenshots in Draft and Exact:
"when the hardscape is turned off, we dont get those missing triangles at the hardscape/terrain interaction")."""

import numpy as np
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_grounds_edge_along_a_paving_is_on_the_ground():
    """The dark notches along a paving's edge: where the ground is cut out under a paving for display, each point of
    the cut's edge took the height of the ground's nearest own point outside it. With a mesh of few points (Quality
    TIN) that point is far off, up or down the slope: on Site A one edge point in twelve stood more than 0.1 ft off
    the ground, up to 1 ft. The edge is on the ground's own surface."""
    from ridge_blender import hardscape_view

    # a plain slope (z = x / 2) of two triangles, 100 ft square: its only own points are its corners
    pts = np.array([[0, 0, 0], [100, 0, 50], [100, 100, 50], [0, 100, 0]], float)
    tris = np.array([[0, 1, 2], [0, 2, 3]])
    cut = shapely.box(40, 40, 60, 60)  # a paving in its middle
    hardscape_view.TOPS[0] = None
    v, t, _ = hardscape_view.cut_mesh(pts, tris, cut)
    on = shapely.distance(shapely.points(v[:, :2]), cut.boundary) < 1e-6
    assert on.sum() >= 4
    tops = {}  # (each edge point has a skirt's point under it: the higher of the two is the ground's edge)
    for x, y, z in v[on]:
        tops[(round(x, 6), round(y, 6))] = max(z, tops.get((round(x, 6), round(y, 6)), -np.inf))
    assert max(abs(z - x / 2) for (x, _y), z in tops.items()) < 1e-6
    # and nothing of the ground left inside it
    c = v[t].mean(axis=1)
    assert not shapely.contains_xy(cut.buffer(-1e-6), c[:, 0], c[:, 1]).any()


def test_graded_ground_is_a_pulldown_in_terrain_precision(opened):  # noqa: F811
    """Fen 261217: "if we can add the options as pulldowns ... so that I can trial them side by side": Graded ground,
    in Terrain Precision; kept when picked, applied by Refresh; what the pass did said under it."""
    import inspect

    import bpy

    from ridge_blender import props, ui
    from ridge_blender.ridge_core import regrade, terrain_display

    s = opened
    wm = bpy.context.window_manager
    assert "ridge_graded_ground" in inspect.getsource(ui._terrain_precision)
    props.sync_precision()
    assert wm.ridge_graded_ground == "operations" and s.precision.graded_ground() == "operations"  # (as until 0.85)
    assert not s.precision.graded_ground_note()
    wm.ridge_graded_ground = "once"
    assert terrain_display.graded_ground(s.project) == "once" and s.precision.precision_pending
    assert s.precision.graded_ground_note() == "Changed: Refresh meshes the graded ground this way"
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    rep = regrade.last_finish(s.project, s.sid)
    assert rep is not None and not rep["left"]
    assert s.precision.graded_ground_note().startswith("Meshed once: ")
    assert bpy.ops.ridge.refresh() == {"FINISHED"}  # (and again: nothing to say against it)
    wm.ridge_graded_ground = "operations"
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert not s.precision.graded_ground_note()
    # 0.86.0: Meshed once, quality, and its Longest edge
    wm.ridge_graded_ground = "quality"
    wm.ridge_graded_longest = 10.0
    assert s.precision.graded_ground() == "quality" and s.precision.graded_longest() == 10.0
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert s.precision.graded_ground_note().startswith("Meshed once, quality: ")
    assert "ridge_graded_longest" in inspect.getsource(ui._terrain_precision)
