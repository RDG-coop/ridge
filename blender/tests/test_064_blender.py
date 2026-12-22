"""0.64.0 in Blender."""

import bpy
import numpy as np
import pytest
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _path(s):
    from ridge_blender.ridge_core import grading, hardscape, profiles

    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    el = grading.add_linear(s.project, [(-30.0, 0.0, z), (30.0, 0.0, z + 2.0)], name="Path", ZMode="keep",
                            sid=s.sid, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(s.project, hardscape.LINEAR, "Path paving", follows=grading.tag_of(el), sid=s.sid)
    s.ifc_dirty = True
    s.hardscape.hardscape_pending = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    return el.GlobalId, hs.GlobalId


def test_paving_along_an_alignment_is_drawn_as_its_panels(opened):  # noqa: F811
    """0.64.0 (Fen 261214: "mesh panels oriented across the hardscape"): the paving's top in Blender is its panels
    (an even path: its corners and a row at each end, no grid of points), on the Alignment's design."""
    s = opened
    _guid, hs = _path(s)
    objs = [o for o in bpy.data.objects if o.get("ridge_kind") == "hardscape" and o.get("ridge_guid") == hs]
    assert objs
    top = min(objs, key=lambda o: int(o.get("ridge_layer") or 0))
    assert len(top.data.vertices) <= 16, len(top.data.vertices)  # (a 2 ft grid: ~150)


def test_reverse_direction_from_the_operations_list(opened):  # noqa: F811
    """0.64.0 (Fen 261215: "can there be an option to reverse which direction they start in?"): the Alignment's
    Reverse direction button: it starts at the other end; the paving on it is where it was."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, hardscape

    s = opened
    guid, hs = _path(s)
    before = hardscape.footprint(s.project, s.project.model.by_guid(hs), s.sid)
    first = np.asarray(grading.params(s.project.model.by_guid(guid))["points"], float)[0]
    lists.sync_list("operations")
    lists.select("operations", guid)
    assert bpy.ops.ridge.list_action(key="operations", action="reverse_alignment") == {"FINISHED"}
    el = grading.current_in(s.project, s.project.model.by_guid(guid), s.sid)
    assert np.asarray(grading.params(el)["points"], float)[-1] == pytest.approx(first)
    after = hardscape.footprint(s.project, s.project.model.by_guid(hs), s.sid)
    assert before.symmetric_difference(after).area < 0.01 * before.area
