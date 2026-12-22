"""The Wetness Index on the terrain in Blender (0.66.0, Fen 261215; ridge_core.wetness): QGIS works it out with
SAGA; Blender shows the saved result, each terrain point colored as Fen's map is (see-through below 6, purple at 9,
dark blue at 10, black from 11), in a color attribute of its own, written only when it changed."""

from __future__ import annotations

import bpy
import numpy as np

ATTRIBUTE = "Wetness"
MAT = "Ridge wetness"
_SAVED = {}  # {path: (mtime, result)}: the saved result read once while it is unchanged


def saved(session):
    """This state's saved result (ridge_core.wetness.load), read again only when its file changed."""
    from .ridge_core import wetness

    if session.project is None:
        return None
    path = wetness.saved_path(session.project, session.sid)
    if path is None or not path.exists():
        return None
    mt = path.stat().st_mtime_ns
    got = _SAVED.get(str(path))
    if got is None or got[0] != mt:
        _SAVED.clear()
        got = _SAVED[str(path)] = (mt, wetness.load(session.project, session.sid))
    return got[1]


def colour(obj, session) -> bool:
    """The terrain object's points colored by the saved index (the one set to show); False when there is none."""
    from .ridge_core import wetness

    res = saved(session)
    if res is None:
        return False
    which = wetness.settings(session.project)["show"]
    me = obj.data
    n = len(me.vertices)
    key = f"{res.get('key', '')}|{which}|{n}|{tuple(round(v, 3) for v in obj.matrix_world.translation)}"
    if obj.get("ridge_wetness_key") == key and ATTRIBUTE in me.color_attributes:
        return True
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    m = np.array(obj.matrix_world)
    world = co @ m[:3, :3].T + m[:3, 3]
    xy = world[:, :2] / session.scale
    if which not in res or not np.isfinite(np.asarray(res[which], float)).any():  # (one saved before 0.68.0)
        which = "twi"
    rgba = wetness.rgba(wetness.at(session.project, res, xy, which), which)
    att = me.color_attributes.get(ATTRIBUTE)
    if att is None or att.domain != "POINT" or att.data_type != "FLOAT_COLOR":
        if att is not None:
            me.color_attributes.remove(att)
        att = me.color_attributes.new(ATTRIBUTE, "FLOAT_COLOR", "POINT")
    att.data.foreach_set("color", rgba.astype(np.float32).ravel())
    obj["ridge_wetness_key"] = key
    me.update()
    return True


def material():
    """The terrain's plain look with the index's color laid over it by its alpha."""
    from .display import TERRAIN_COLOUR

    mat = bpy.data.materials.get(MAT)
    if mat is not None and mat.get("ridge_key") == "1":
        return mat
    if mat is None:
        mat = bpy.data.materials.new(MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    n, lk = nt.nodes, nt.links.new
    att = n.new("ShaderNodeAttribute")
    att.attribute_name = ATTRIBUTE
    mix = n.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*TERRAIN_COLOUR[:3], 1.0)
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 1.0
    out = n.new("ShaderNodeOutputMaterial")
    lk(att.outputs["Alpha"], mix.inputs[0])
    lk(att.outputs["Color"], mix.inputs[7])
    lk(mix.outputs[2], bsdf.inputs["Base Color"])
    lk(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat.diffuse_color = (*TERRAIN_COLOUR[:3], 1.0)
    mat["ridge_key"] = "1"
    return mat
