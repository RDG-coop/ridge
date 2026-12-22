"""0.78.0 in Blender: Hardscape's Faces and Panel tolerance; a flat slab drawn as its flat faces (n-gons)."""

import bpy
import numpy as np
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_hardscape_faces_in_blender(opened):  # noqa: F811
    from ridge_blender import hardscape_view
    from ridge_blender.ridge_core import facets, hardscape

    s = opened
    wm = bpy.context.window_manager
    assert wm.ridge_hardscape_faces == "ngons"
    wm.ridge_panel_tolerance = 0.5
    assert abs(hardscape.panel_tolerance_in(s.project) - 0.5) < 1e-9 and s.ifc_dirty
    # a slab: its top, bottom and four sides, each one polygon
    xy = np.array([[0, 0], [10, 0], [10, 6], [0, 6], [5, 3]], float)
    import shapely

    xy, tris, border = hardscape._triangulated(xy, [], shapely.box(0, 0, 10, 6))
    v, f = hardscape._closed(xy, tris, border, np.full(len(xy), 1.0), np.full(len(xy), 0.5))
    sol = hardscape.Solid("Slab", "Concrete", v, f, 60.0, 0.5)
    sol.faces = facets.merge(v, f)
    polys = hardscape_view._polygons(sol)
    assert len(polys) == 6 and sorted(len(p) for p in polys) == [4] * 6
    wm.ridge_hardscape_faces = "triangles"
    assert hardscape.faces_mode(s.project) == "triangles"
