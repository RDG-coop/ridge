"""0.89.0 in Blender: paving graded over by a later operation is said, and can hold its ground."""

import bpy
import numpy as np
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_paving_graded_over_is_said_and_can_hold_its_ground(opened):  # noqa: F811
    """Fen 261217: "is there anything that can be done such that one hardscape option doesnt interfere with
    another". A path's paving, then a court graded after it over the path's end, 1.5 ft lower."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, hardscape, pavinghold, profiles

    s = opened
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    path = grading.add_linear(s.project, [(-40.0, 0.0, z), (40.0, 0.0, z + 4.0)], name="Path", ZMode="keep",
                              sid=s.sid, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(s.project, hardscape.LINEAR, "Path paving", follows=grading.tag_of(path), sid=s.sid)
    hs = hardscape.edit(s.project, hs, s.sid, HoldsGround="bends")  # (as every paving was until 0.105.16)
    court = grading.add_area(s.project, shapely.box(30, -20, 70, 20), z + 2.5, name="Court", sid=s.sid)
    s.hardscape.hardscape_pending = True
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    who = f"Court ({grading.tag_of(court)})"
    view = s.hardscape.hardscape_options(hs.GlobalId)
    assert any(who in line for line in view.lines), view.lines
    assert any(f.key == pavinghold.KEY and v == "bends" and f.type == "choice" for f, v in view.fields)
    row = next(it for it in lists.items("hardscape") if it.id == hs.GlobalId)
    assert who in row.error
    inside = np.array([[36.0, 0.0]])
    assert abs(float(s.grade().sample(inside)[0]) - (z + 2.5)) < 1e-3
    gid = s.hardscape.set_hardscape_option(hs.GlobalId, pavinghold.KEY, True)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert abs(float(s.grade().sample(inside)[0]) - (z + 3.8)) < 5e-3  # (the path's own design again)
    assert "holds its ground" in pavinghold.note(s.project, s.sid, gid)
    assert not next(it for it in lists.items("hardscape") if it.id == gid).error
    # Refresh again: nothing changes
    before = {o.name: o.data.as_pointer() for o in bpy.data.objects if o.type == "MESH"}
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert {o.name: o.data.as_pointer() for o in bpy.data.objects if o.type == "MESH"} == before
