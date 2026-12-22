"""Retaining walls in Blender (0.34, Fen 261207: "solid in Blender"): each wall of a Linear's cross-sections as a
solid in the Hardscape + Structures collection, in its assembly's top material (concrete without one).

Display only: a wall is worked out from its Linear and its cross-sections (ridge_core.retaining) each time the
view is built; it is changed in the Cross-sections list, never by editing its mesh."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

KIND = "ridge_kind"
GUID = "ridge_guid"
WALL = "retaining_wall"
ROW = "ridge_row"


def objects_of(row) -> list:
    """The solids of one wall's row in the Hardscape list (a wall built in several runs: several)."""
    return [o for o in bpy.data.objects if o.get(KIND) == WALL and o.get(ROW) == row]


def shown(row) -> bool | None:
    objs = objects_of(row)
    return any(not o.hide_get() for o in objs) if objs else None


def set_shown(row, on: bool) -> None:
    for o in objects_of(row):
        o.hide_set(not on)


def build(session, col) -> set:
    """The walls of the active state in col (made, kept or replaced). Returns the names of the objects."""
    from . import hardscape_view
    from .ridge_core import retaining
    from .ridge_core.sampling import GradeSampler

    p = session.project
    sc, oh = session.scale, p.origin[2]
    keep = set()
    for w in retaining.all_walls(p, session.sid, GradeSampler(p, session.sid)):
        gid = retaining.guid_of(w.key())
        lay = retaining.layers(p, w)
        material = lay[0][0] if lay else "Concrete"
        key = hashlib.sha1(np.round(w.verts, 4).tobytes() + w.tris.tobytes() + material.encode()).hexdigest()[:12]
        obj = next((o for o in col.objects if o.get(GUID) == gid and o.get(KIND) == WALL), None)
        if obj is None or obj.get("ridge_view_key") != key:
            me = bpy.data.meshes.new(w.name)
            v = (w.verts + (0.0, 0.0, oh)) * sc
            me.vertices.add(len(v))
            me.vertices.foreach_set("co", v.astype(np.float32).ravel())
            n = len(w.tris)
            me.loops.add(n * 3)
            me.loops.foreach_set("vertex_index", w.tris.astype(np.int32).ravel())
            me.polygons.add(n)
            me.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, dtype=np.int32))
            me.update()
            me.shade_flat()  # (0.38: nothing smooth)
            me.materials.append(hardscape_view._material(material, session))
            if obj is None:
                obj = bpy.data.objects.new(w.name, me)
                col.objects.link(obj)
            else:
                old = obj.data
                obj.data = me
                if old.users == 0:
                    bpy.data.meshes.remove(old)
            obj["ridge_view_key"] = key
        obj.name = w.name
        obj[KIND], obj[GUID] = WALL, gid
        obj["ridge_linear"] = w.linear.GlobalId
        row = retaining.guid_of(w.row_key())  # its row in the Hardscape list (0.39): its eye hides it
        if obj.get(ROW) != row:
            obj[ROW] = row
            if session.item_hidden("hardscape", row):
                try:
                    obj.hide_set(True)
                except RuntimeError:  # (not in the view layer yet: hidden when it is shown from its row)
                    pass
        keep.add(obj.name)
    for o in list(col.objects):
        if o.get(KIND) == WALL and o.name not in keep:
            me = o.data
            bpy.data.objects.remove(o)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    return keep
