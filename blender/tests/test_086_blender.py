"""0.86.0 in Blender: a Refresh with nothing changed makes nothing again (Save, then Undo)."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def _pointers():
    out = {}
    for kind in ("objects", "meshes", "curves", "collections", "materials", "node_groups"):
        for i in getattr(bpy.data, kind):
            out[(kind, i.name)] = i.as_pointer()
    return out


def test_a_refresh_with_nothing_changed_makes_nothing_again_not_even_an_empty_folder(opened):  # noqa: F811
    """Found by the full runs of 0.85 and 0.86 (a crash in Blender's own Undo, there since before 0.84): Save, then
    Ctrl+Z, as the first Undo after opening, brought Blender down. Each Refresh made the empty "Soils" folder (a
    project with no soils) and took it away again as an empty folder, so it was a new collection every time; Save
    refreshes without a step of Blender's (the first Ctrl+Z after Save would seem to do nothing), and the next Undo
    put back a scene that still pointed at the folder taken away. Nothing in the scene is made again by a Refresh
    with nothing changed (principle 15), a folder with nothing in it included."""
    s = opened
    assert bpy.ops.ridge.refresh() == {"FINISHED"}
    before = _pointers()
    # (a change to the file that draws nothing: the ground and everything on it are as they were)
    s.project.set_pset(s.project.model.by_type("IfcSite")[0], "Ridge_Test", {"A": 1})
    s.refresh(for_save=True)  # (as Save does)
    after = _pointers()
    assert sorted(k for k in before if k not in after) == []
    assert sorted(k for k in after if k not in before) == []
    assert sorted(k for k in before if before[k] != after[k]) == []
