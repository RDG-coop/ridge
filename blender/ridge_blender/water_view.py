"""Water in Blender (0.95.0, Fen 261218: "being able to model water filling the pond, then seeing at what point and
how it would flow down out of the drainage"): each pond's water as a flat surface at its level, the low spots its
overflow fills, and where the water goes as lines down the ground. In the "Water" folder of Terrain.

Display only: drawn from what Geo › Water worked out last (session.water.water_drawing), again whenever it is worked
out; never edited here."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
WATER = "water"
FOLDER = ("water", "Water")
LOOKS = {
    "surface": ("Ridge Water", (0.10, 0.36, 0.62, 0.70)),
    "low": ("Ridge Water Low Spot", (0.25, 0.52, 0.78, 0.55)),
    "flow": ("Ridge Water Flow", (0.10, 0.40, 0.70, 0.75)),  # (0.97.0: water in its channel, as a pond's)
}
LIFT_FT = 0.05  # the surface this far above its level, so the ground at the edge doesn't flicker through it


def objects() -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == WATER]


def clear() -> None:
    for o in objects():
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data is not None and data.users == 0:
            (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.curves).remove(data)


def _mesh(name, verts, tris, look):
    from .display import _translucent

    me = bpy.data.meshes.new(name)
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", np.asarray(verts, np.float32).ravel())
    n = len(tris)
    me.loops.add(n * 3)
    me.loops.foreach_set("vertex_index", np.asarray(tris, np.int32).ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, dtype=np.int32))
    me.update()
    me.materials.append(_translucent(*LOOKS[look]))
    return me


def build(session) -> list:
    """The water worked out last, drawn; the old drawing gone. Returns the objects.

    0.97.0 (Fen 261219: "The mesh that makes up the water is blocky towards the edges. The drainage channels are just
    little pipes"): each pond's water ends where its level meets the ground (water.shore), and what flows on fills its
    channel bank to bank (water.channel), in the "Water flow" folder."""
    from . import view

    clear()
    if session.project is None:
        return []
    d = session.water.water_drawing()
    if not (d["surfaces"] or d["channels"]):
        _recut(session)
        return []
    parent = view.collection("group:terrain")
    if parent is None:
        return []
    col = view.sub_collection(*FOLDER, parent)
    p = session.project
    sc, oh = session.scale, p.origin[2]
    lift = LIFT_FT * 0.3048 / p.length_unit.metres
    made = []

    def link(obj, where):
        obj[KIND] = WATER
        obj.hide_select = True  # (display only: a click goes through to the ground)
        view.link_only_to(obj, where)
        made.append(obj)

    verts, tris = d.get("water") or (np.zeros((0, 3)), np.zeros((0, 3)))
    if len(tris):  # 0.101.0 (Fen 261220: "all one cohesive mesh"): the ponds and what flows from them, one body
        me = _mesh("Water", (np.asarray(verts, float) + (0, 0, oh + lift)) * sc, tris, "surface")
        link(bpy.data.objects.new(me.name, me), col)
    else:  # (no ground grid: each its own, as before)
        for k, (name, verts, tris, _outline, _level) in enumerate(d["surfaces"]):
            if not len(tris):
                continue
            look = "low" if name == "Low spot" else "surface"
            me = _mesh(f"{name} water" if look == "surface" else f"Low spot {k + 1}",
                       (np.asarray(verts, float) + (0, 0, oh + lift)) * sc, tris, look)  # fmt: skip
            link(bpy.data.objects.new(me.name, me), col)
        flows_col = view.sub_collection("water_flow", "Water flow", col)  # (Water's switch hides both)
        for k, (verts, tris, _outline, _q) in enumerate(d["channels"]):
            me = _mesh(f"Water flow {k + 1}", (np.asarray(verts, float) + (0, 0, oh + lift)) * sc, tris, "flow")
            link(bpy.data.objects.new(me.name, me), flows_col)
    _recut(session)
    return made


def _recut(session) -> None:
    from . import stage

    stage.redrawn(session)
