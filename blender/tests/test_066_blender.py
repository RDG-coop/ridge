"""0.66.0 in Blender: the Wetness Index QGIS saved, shown on the terrain."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_saved_wetness_index_colours_the_terrain(opened):  # noqa: F811
    """0.66.0 (Fen 261215: "Blender shows the saved result"): with a result saved (as QGIS saves it), Wetness Index
    on gives the terrain its colors (see-through below 6, dark from 9); a second update writes nothing; off: the
    terrain's own look again."""
    from ridge_blender import display, wetness_view
    from ridge_blender.ridge_core import wetness

    s = opened
    p = s.project
    lo = np.array([[-500.0, -500.0]])
    hi = np.array([[500.0, 500.0]])
    e0, n0 = p.to_map_xy(lo[:, 0], lo[:, 1])
    e1, n1 = p.to_map_xy(hi[:, 0], hi[:, 1])
    cell = 5.0
    w, h = int((e1[0] - e0[0]) / cell), int((n1[0] - n0[0]) / cell)
    twi = np.tile(np.linspace(4.0, 12.0, w), (h, 1))  # (west dry, east wet)
    wetness.save(p, s.sid, twi, twi - 1.0, (e0[0], cell, 0.0, n1[0], 0.0, -cell), ["a note"], "k1")
    bpy.context.scene.ridge_wetness = True
    terr = [o for o in bpy.data.objects if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH"
            and len(o.data.vertices)]  # fmt: skip
    assert terr
    o = terr[0]
    assert o.data.materials[0].name == wetness_view.MAT
    att = o.data.color_attributes[wetness_view.ATTRIBUTE]
    rgba = np.empty(len(o.data.vertices) * 4, np.float32)
    att.data.foreach_get("color", rgba)
    assert rgba.reshape(-1, 4)[:, 3].max() > 0.5
    key = o["ridge_wetness_key"]
    display.apply_terrain_material_all()
    assert o["ridge_wetness_key"] == key  # (nothing written again)
    assert "a note" in s.wetness.wetness_status()
    bpy.context.scene.ridge_wetness = False
    assert o.data.materials[0].name != wetness_view.MAT


def test_terrain_analysis_switch_turns_the_wetness_index_off_and_back(opened):  # noqa: F811
    """0.67.0 (Fen 261215, a screenshot: "when I turn off the main Terrain Analysis checkbox, the wetness index stays
    on. The main toggle should always be a master toggle that shuts off all the subs")."""
    scene = bpy.context.scene
    scene.ridge_wetness = True
    scene.ridge_show_grading = False
    assert not scene.ridge_wetness
    scene.ridge_show_grading = True
    assert scene.ridge_wetness
