"""0.59.0 in Blender: an Area's spots and break lines inside it."""

import bpy
import numpy as np
import pytest
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_spots_inside_an_area_drawn_in_its_inside_collection(opened):  # noqa: F811
    """0.59.0 (Fen 261213: "TIN inside an Area", "relative to the area's height by default"): the Area's button opens
    its Inside collection; a vertex added to its Spots a foot above the Area raises the Area there by a foot, kept
    above the Area when it moves."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import areatin, grading

    s = opened
    p, sc, oh = s.project, s.scale, s.project.origin[2]
    z = float(s.grade().sample(np.array([[0.0, 0.0]]))[0])
    el = grading.add_area(p, shapely.box(-20, -20, 20, 20), z, sid=s.sid)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    guid = el.GlobalId
    lists.sync_list("operations")
    lists.select("operations", guid)
    assert bpy.ops.ridge.list_action(key="operations", action="area_inside") == {"FINISHED"}
    col = next(c for c in bpy.data.collections if c.get("ridge_tin") == guid)
    assert col.name.startswith("TIN Inside") and bpy.context.view_layer.active_layer_collection.collection == col
    spots = next(o for o in col.objects if o.get("ridge_kind") == "tin_spots")
    spots.data.vertices.add(1)
    spots.data.vertices[0].co = (0.0, 0.0, (z + 1.0 + oh) * sc)
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert float(s.grade().sample(np.array([[0.0, 0.0]]))[0]) == pytest.approx(z + 1.0, abs=0.05)
    el = p.model.by_guid(guid)
    (spot,) = areatin.inputs(p, el, s.sid)
    assert areatin.relative(spot) and areatin.above(p, spot, s.sid) == pytest.approx(1.0, abs=0.01)
    # the Area raised: the spot goes with it, drawn at its new height
    grading.edit(p, el, s.sid, Elevation=z + 2.0)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert float(s.grade().sample(np.array([[0.0, 0.0]]))[0]) == pytest.approx(z + 3.0, abs=0.05)
    col = next(c for c in bpy.data.collections if c.get("ridge_tin") == guid)
    spots = next(o for o in col.objects if o.get("ridge_kind") == "tin_spots")
    assert (spots.matrix_world @ spots.data.vertices[0].co).z == pytest.approx((z + 3.0 + oh) * sc, abs=0.01)


def test_the_lists_edit_button_puts_the_selected_one_into_edit_mode(opened):  # noqa: F811
    """0.59.0 (Fen 261213: "on lists like Work Area, Section, etc, there was an 'edit' button at the top of the list
    on the left side after the other icons, that put the selected item into edit mode")."""
    from ridge_blender import lists, section_view

    s = opened
    assert bpy.ops.ridge.add_section(how="MIDDLE") == {"FINISHED"}
    guid = lists.current("sections")
    assert bpy.ops.ridge.list_edit(key="sections") == {"FINISHED"}
    assert bpy.context.mode == "EDIT_CURVE" and bpy.context.view_layer.objects.active == section_view.object_of(guid)
    bpy.ops.object.mode_set(mode="OBJECT")
    # nothing selected in a list with nothing of its own in the view: said, nothing changed
    lists.select("spots", "")
    with pytest.raises(RuntimeError, match="Select one first"):
        bpy.ops.ridge.list_edit(key="spots")
    assert bpy.context.mode == "OBJECT"
    del s
