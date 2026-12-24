"""0.105.41 in Blender (Fen 261223): an Area's cross-section's retaining wall, built round its edge."""

import bpy
import numpy as np
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_an_areas_wall_is_drawn_and_is_a_row_of_the_hardscape_list(opened):  # noqa: F811
    """Fen 261223: "I have an Area that has a cross section called Retaining wall patio assigned to it ... that
    retaining wall doesnt show up in the actual grading after refresh?" After Refresh the wall stands round the
    Area's edge as a solid, it is a row of the Hardscape list with its eye and its settings, and the ground steps
    at it."""
    from ridge_blender import lists, walls_view
    from ridge_blender.ridge_core import grading, profiles, xsections
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    p = s.project
    r = xsections.default(p)
    r.base_width = 0.0
    r.pieces = [dict(xsections.new_piece("wall", p), where="both", side="both", height=3.0)]
    profiles.save(p, xsections.profile_of(p, "Retaining Wall Patio", r))
    g0 = float(GradeSampler(p, s.sid).sample(np.array([[-45.0, -32.0]]))[0])
    area = grading.add_area(p, np.array([[-60, -40], [-30, -40], [-30, -25], [-60, -25]], float), g0 + 3.0,
                            "Patio", sid=s.sid, profile=profiles.get(p, "Retaining Wall Patio"))  # fmt: skip
    grading.edit(p, area, s.sid, ZMode="plane", Elevation=g0 + 3.0)
    s.refresh("delete")
    lists.sync()
    wm = bpy.context.window_manager
    area = next(e for e in grading.elements(p, grading.AREA, sid=s.sid) if e.Name == "Patio")
    rows = [x for x in wm.ridge_list_hardscape if x.kind == "Wall" and x.title.startswith(grading.tag_of(area))]
    assert [x.title for x in rows] == [f"{grading.tag_of(area)} Retaining wall 1 (edge)"]
    objs = walls_view.objects_of(rows[0].ident)
    assert objs and all(o.get("ridge_kind") == walls_view.WALL for o in objs)
    top = max(q.co.z for o in objs for q in o.data.vertices) / s.scale
    assert abs(top - (g0 + 3.0 + 0.5 + p.origin[2])) < 0.1 or abs(top - (g0 + 3.0 + 0.5)) < 0.1  # (the patio + cap)
    v = lists.options("hardscape", rows[0].ident)
    assert [f.key for f, _x in v.fields][:2] == ["height", "thickness"]
    assert any("Round the edge of" in t for t in v.lines)
    after = GradeSampler(p, s.sid)
    assert abs(float(after.sample(np.array([[-45.0, -32.0]]))[0]) - (g0 + 3.0)) < 0.05  # (the patio)
    assert float(after.sample(np.array([[-29.0, -32.0]]))[0]) < g0 + 1.5  # (a foot beyond its edge: below the wall)
