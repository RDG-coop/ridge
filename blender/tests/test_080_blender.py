"""0.80.0 in Blender (Fen 261216): TIN Inside Area renamed; TIN Outside Area (an Area's sides) and TIN On Sides (an
Alignment's), each a list under the design's options, drawn in a collection of its own and graded at Refresh."""

import json

import bpy
import numpy as np
import pytest
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_spots_on_an_areas_sides_from_its_list(opened):  # noqa: F811
    from ridge_blender import lists
    from ridge_blender.ridge_core import areatin, grading, panel

    s = opened
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0]) + 4.0  # (raised: fill slopes all round)
    el = grading.add_area(s.project, shapely.box(-20, -20, 20, 20), z, sid=s.sid, name="Mound")
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    guid = el.GlobalId
    before = float(s.grade().sample(np.array([[23.0, 0.0]]))[0])
    view = panel.operation_options(s.project, s.sid, guid)
    assert view.sublist == "inside_list" and "sides_list" in view.more_sublists
    assert panel.LABELS["inside_list"] == "TIN Inside Area" and panel.LABELS["sides_list"] == "TIN Outside Area"
    lists.select("operations", guid)
    pts = json.dumps([[23.0, 0.0]])
    assert bpy.ops.ridge.area_inside_draw(area=guid, what="SPOT", above=1.5, points=pts, where="sides") == {
        "FINISHED"
    }
    items = lists.items("sides_list")
    assert len(items) == 1 and "+1.50" in items[0].info
    assert not areatin.inputs(s.project, el, s.sid)  # (none inside)
    col = next(c for c in bpy.data.collections if c.get("ridge_tin") == guid and c.get("ridge_where") == "sides")
    assert col.name.startswith("TIN Outside") and any(o.get("ridge_kind") == "tin_spots" for o in col.objects)
    assert not s.pending_edits()
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert float(s.grade().sample(np.array([[23.0, 0.0]]))[0]) - before == pytest.approx(1.5, abs=0.05)
    lists.select("sides_list", items[0].id)
    assert bpy.ops.ridge.list_remove(key="sides_list") == {"FINISHED"}
    assert not lists.items("sides_list")


def test_an_alignments_list_is_tin_on_sides(opened):  # noqa: F811
    from ridge_blender.ridge_core import grading, panel, profiles

    s = opened
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    el = grading.add_linear(s.project, np.array([[-30.0, 0.0, z], [30.0, 0.0, z]]),
                            profile=profiles.Profile("Path", 6.0, 3.0, 3.0), sid=s.sid)  # fmt: skip
    view = panel.operation_options(s.project, s.sid, el.GlobalId)
    assert "sides_list" in view.more_sublists and view.sublist_titles["sides_list"] == "TIN On Sides"
