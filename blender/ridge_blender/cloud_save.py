"""Point clouds are not kept in the .blend (0.43, Fen 261209: "Blender files seem to be taking forever to save";
"Why are they in the blend file if they are in the IFC? Are they in duplicate?").

The points are in three places: the survey's own file (all of them), Ridge's cache (thinned to the point budget, so
opening is quick), and, until 0.43, the .blend: Blender writes every object's data, and a cloud's two million points
were 31 of the 65 MB of his file (measured: 64.8 MB, 34.1 MB without them). Now, just before Blender writes the file,
each cloud object is given an empty stand-in for its points, and has its own points back just after: Blender does
not write data nothing uses. Opened again, the cloud is drawn from Ridge's cache as at any open (the object is
marked as not drawn yet, so the loader fills it).

Nothing here reads or changes the survey's file or the IFC.
"""

from __future__ import annotations

import bpy

from .ridge_core import log as ridge_log

# (a cloud and its trees' points are drawn again by the loader at open; "detail here" points are asked for by
# hand and would not come back by themselves, so they are written as before)
KINDS = ("pointcloud", "pointcloud:tree")
_OUT: list = []  # [(object name, its own data's name, its budget mark)] between before_save and after_save
_STAND_IN = "Ridge points (not kept in the file)"


def _clouds():
    return [o for o in bpy.data.objects if o.type == "POINTCLOUD" and o.get("ridge_kind") in KINDS]


def before_save() -> int:
    """Each cloud's points taken out of what Blender is about to write. Returns how many clouds."""
    _OUT.clear()
    try:
        clouds = _clouds()
        if not clouds:
            return 0
        empty = bpy.data.pointclouds.get(_STAND_IN) or bpy.data.pointclouds.new(_STAND_IN)
        for o in clouds:
            own = o.data
            if own is None or own.name == _STAND_IN:
                continue
            own.use_fake_user = False
            _OUT.append((o.name, own.name, o.get("ridge_budget")))
            for mat in own.materials:  # (the stand-in looks the same in the saved file's material list)
                if mat is not None and mat.name not in [m.name for m in empty.materials if m is not None]:
                    empty.materials.append(mat)
            o.data = empty
            if "ridge_budget" in o:
                o["ridge_budget"] = 0  # (as saved: not drawn yet, so opening the file draws it from the cache)
        return len(_OUT)
    except Exception as e:  # never in the way of a save: the points are written as before
        ridge_log.caught(e, "leaving the point clouds out of the .blend")
        after_save()
        return 0


def after_save() -> int:
    """Each cloud given its own points back (in the open file nothing has changed). Returns how many."""
    n = 0
    for name, data_name, budget in _OUT:
        try:
            o = bpy.data.objects.get(name)
            own = bpy.data.pointclouds.get(data_name)
            if o is None or own is None:
                continue
            o.data = own
            if budget is not None:
                o["ridge_budget"] = budget
            n += 1
        except Exception as e:  # said; the cloud is drawn again at the next Refresh
            ridge_log.caught(e, f"putting {name}'s points back after the save")
    _OUT.clear()
    empty = bpy.data.pointclouds.get(_STAND_IN)
    if empty is not None and empty.users == 0:
        bpy.data.pointclouds.remove(empty)
    return n
