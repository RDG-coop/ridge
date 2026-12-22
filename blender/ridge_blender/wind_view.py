"""Wind studies' heat maps in Blender (0.103.0, Fen 261220: "visualize wind over trees and buildings ... resulting in
a heat map of sorts"): each study run and shown (its eye) as a mesh of squares at the study's height over the ground,
one square a point, colored by what its Show says (windstudy.colours: the same as QGIS's), in the Wind collection
under the terrain. Drawn again only when what it shows changed."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from . import view
from .ridge_core import log as ridge_log

KIND = "ridge_kind"
MAP = "wind_map"
STUDY = "ridge_wind_study"
FOLDER = ("wind", "Wind")
ATTR = "ridge_wind"


def _material():
    name = "Ridge wind map"
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_type = "GEOMETRY"
    attr.attribute_name = ATTR
    if bsdf is not None:
        nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(attr.outputs["Alpha"], bsdf.inputs["Alpha"])
        bsdf.inputs["Roughness"].default_value = 0.9
    mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else mat.blend_method
    return mat


def _objects() -> dict:
    return {o.get(STUDY): o for o in bpy.data.objects if o.get(KIND) == MAP}


def build(session) -> int:
    """Every study's heat map as it should be now; returns how many are drawn."""
    from .ridge_core import windstudy

    have = _objects()
    if session.project is None:
        for o in have.values():
            bpy.data.objects.remove(o, do_unlink=True)
        return 0
    want = []
    for row in windstudy.studies(session.project):
        sid = row["id"]
        if session.item_hidden("wind_studies", sid):
            continue
        res = session.wind.result(sid)
        if res is None or not len(res.points):
            continue
        want.append((row, res))
    keep = {row["id"] for row, _res in want}
    for sid, o in list(have.items()):
        if sid not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    if not want:
        return 0
    parent = view.collection("group:terrain")
    col = view.sub_collection(*FOLDER, parent)
    sc, oz = session.scale, session.project.origin[2]
    n = 0
    for row, res in want:
        try:
            rgba, _legend = windstudy.colours(res, row.get("Show") or "speed")
            half = windstudy.spacing(session.project, row["id"]) / 2.0
            p = np.asarray(res.points, float)
            key = hashlib.sha1(np.ascontiguousarray(p, np.float32).tobytes() + np.round(rgba, 3).tobytes()
                               + repr(half).encode()).hexdigest()[:12]  # fmt: skip
            obj = have.get(row["id"])
            name = f"Wind: {row.get('Name') or 'study'}"
            if obj is not None and obj.get("ridge_view_key") == key:
                obj.name = name
                n += 1
                continue
            corners = np.array([[-half, -half], [half, -half], [half, half], [-half, half]])
            verts = np.concatenate([np.column_stack([p[:, 0] + dx, p[:, 1] + dy, p[:, 2]]) for dx, dy in corners])
            m = len(p)
            k = np.arange(m)
            faces = np.stack([k, k + m, k + 2 * m, k + 3 * m], axis=1)
            verts = (verts + (0.0, 0.0, oz)) * sc
            me = bpy.data.meshes.new(name)
            me.from_pydata(verts.tolist(), [], faces.tolist())
            att = me.color_attributes.new(ATTR, "FLOAT_COLOR", "CORNER")
            att.data.foreach_set("color", np.repeat(rgba, 4, axis=0).astype(np.float32).ravel())
            me.materials.append(_material())
            if obj is None:
                obj = bpy.data.objects.new(name, me)
                obj[KIND] = MAP
                obj[STUDY] = row["id"]
                view.link_only_to(obj, col)
            else:
                was, obj.data = obj.data, me
                if was.users == 0:
                    bpy.data.meshes.remove(was)
                obj.name = name
            obj["ridge_view_key"] = key
            obj.hide_select = True
            n += 1
        except Exception as e:  # never silently
            ridge_log.caught(e, f"drawing the wind study {row.get('Name')}")
    view.drop_empty_subs(parent) if hasattr(view, "drop_empty_subs") else None
    return n
