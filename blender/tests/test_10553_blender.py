"""0.105.53 in Blender (Fen 261224): Edit on a paving that follows an Area edits the Area."""

import bpy
import pytest
from test_blender import FIXTURE, addon, opened  # noqa: F401 (the fixtures)


def test_edit_on_a_paving_that_follows_an_area_edits_the_area(opened):  # noqa: F811
    """Fen 261224: "I cant seem to edit hardscapes ... howabout just an 'edit' icon next to the trash on the right
    side above each list ... in Blender it would select the object and hit edit mode". A paving that follows an
    Area or an Alignment is drawn from it at every Refresh: the Area is what goes into Edit Mode, and it is said.
    One whose Area is not in the iteration shown has nothing to edit, and says why."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import grading, hardscape, panel

    s = opened
    p = s.project
    assert {"hardscape", "clearing", "buildings", "planting_areas"} <= set(panel.EDIT_LISTS)
    area = grading.add_area(p, [(10.0, 10.0), (40.0, 10.0), (40.0, 30.0), (10.0, 30.0)], 0.0, name="Court")
    guid = s.hardscape.add_hardscape(hardscape.AREA, "Terrace", follows=grading.tag_of(area))
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert s.edit_target("hardscape", guid)[0] == area.GlobalId
    lists.sync_list("hardscape")
    lists.select("hardscape", guid)
    assert bpy.ops.ridge.list_edit(key="hardscape") == {"FINISHED"}
    active = bpy.context.view_layer.objects.active
    assert bpy.context.mode == "EDIT_CURVE" and active.get("ridge_guid") == area.GlobalId
    bpy.ops.object.mode_set(mode="OBJECT")
    # the Area it follows is not there: nothing to edit, and it says so
    hardscape.edit(p, p.model.by_guid(guid), s.sid, Follows="A99")
    with pytest.raises(RuntimeError, match="not in this iteration"):
        bpy.ops.ridge.list_edit(key="hardscape")
    assert bpy.context.mode == "OBJECT"
