"""0.60.1 in Blender: a TIN whose boundary is in more than one piece."""

import bpy
import shapely
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_a_tin_boundary_in_two_pieces_opens_and_reloads(opened):  # noqa: F811
    """0.60.1 (Fen 261214, "90 Percent Grading": "AttributeError: 'MultiPolygon' object has no attribute 'exterior'"
    on Reload and on opening; the Operations list empty and 14 things counted as added): a TIN's drawn boundary in
    two pieces is drawn, both pieces, and nothing is counted as an edit after the view is drawn again."""
    from ridge_blender import tin_view
    from ridge_blender.ridge_core import tin

    s = opened
    guid = s.add_tin("Ninety")
    op = s.project.model.by_guid(guid)
    for x in (-20, 20):
        tin.add_break(s.project, op, [[x, -20, 0.0], [x, 20, 0.0]], sid=s.sid)
    two = shapely.MultiPolygon([shapely.box(-30, -30, 30, 30), shapely.box(40, -5, 50, 5)])
    tin.add_boundary(s.project, op, two, sid=s.sid)
    s.ifc_dirty = True
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    bpy.ops.ridge.save()
    assert bpy.ops.ridge.reload("EXEC_DEFAULT") == {"FINISHED"}
    s = opened
    (bound,) = [o for o in bpy.data.objects if o.get("ridge_kind") == "tin_boundary"]
    assert len(bound.data.splines) == 2
    assert tin_view.pending(s) == 0
    assert not s.pending_edits()
    # drawn again with nothing changed: kept, still nothing pending
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    assert tin_view.pending(s) == 0
