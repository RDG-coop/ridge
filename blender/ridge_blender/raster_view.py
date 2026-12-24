"""QGIS Rasters in Blender (0.105.28, Fen 261222: "raster context ... draped on the terrain"): each raster kept in
the project (`ridge_core.ctxrasters`: QGIS's picture of a raster layer, in Ridge Files › Rasters) as a mesh that
follows the ground a little above it, the picture on it, in the Rasters collection under Context. Drawn again
only when the picture, its rectangle or the ground under it changed. Display only: never read as an element."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from . import view
from .ridge_core import log as ridge_log

KIND = "ridge_kind"
RASTER = "context_raster"
ID = "ridge_raster"
FOLDER = ("rasters", "Rasters")  # (named QGIS Rasters until 0.105.42: one from its own file is no QGIS layer)
LIFT_FT = 0.1  # above the ground, so the terrain does not show through it
MAT = "Ridge raster: "


def _objects() -> dict:
    return {o.get(ID): o for o in bpy.data.objects if o.get(KIND) == RASTER}


def _material(name, path, opacity: float = 1.0):
    """The picture as a material (made once a raster; its picture read again when its file changed). opacity
    (0.105.42): how much of it shows, times the picture's own alpha."""
    mat = bpy.data.materials.get(MAT + name)
    if mat is None:
        mat = bpy.data.materials.new(MAT + name)
        mat.use_nodes = True
        nt = mat.node_tree
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.name = "ridge_picture"
        tex.extension = "CLIP"
        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf is not None:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
            bsdf.inputs["Roughness"].default_value = 1.0
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    nt = mat.node_tree
    tex = nt.nodes.get("ridge_picture")
    bsdf = nt.nodes.get("Principled BSDF")
    fade = nt.nodes.get("ridge_opacity")
    if fade is None and tex is not None and bsdf is not None:  # (0.105.42: the picture's alpha times its opacity)
        fade = nt.nodes.new("ShaderNodeMath")
        fade.name, fade.operation = "ridge_opacity", "MULTIPLY"
        nt.links.new(tex.outputs["Alpha"], fade.inputs[0])
        nt.links.new(fade.outputs[0], bsdf.inputs["Alpha"])
    if fade is not None and abs(fade.inputs[1].default_value - float(opacity)) > 1e-6:
        fade.inputs[1].default_value = float(opacity)
    if tex is not None:
        img = bpy.data.images.load(str(path), check_existing=True)
        img.reload()
        tex.image = img
    return mat


def reset() -> None:
    """Everything of the project let go (its objects go with the Ridge tree; the materials and pictures here)."""
    for mat in [m for m in bpy.data.materials if m.name.startswith(MAT)]:
        bpy.data.materials.remove(mat)


def build(session) -> int:
    """Every raster kept in the project as it should be now; returns how many are drawn."""
    from .ridge_core import ctxrasters

    have = _objects()
    p = session.project
    rows = [] if p is None else [r for r in ctxrasters.rasters(p) if not r["hidden"]]
    want = [(r, ctxrasters.path_of(p, r)) for r in rows]
    want = [(r, path) for r, path in want if path is not None]
    keep = {r["id"] for r, _path in want}
    for ident, o in list(have.items()):
        if ident not in keep:
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.meshes.remove(data)
    if not want:
        return 0
    parent = view.collection("group:context")
    col = view.sub_collection(*FOLDER, parent) if parent is not None else bpy.context.scene.collection
    sc, oz = session.scale, p.origin[2]
    lift = LIFT_FT * 0.3048 / p.length_unit.metres
    n = 0
    for r, path in want:
        try:
            verts, faces, uv = ctxrasters.drape(r["bounds"], session.grade().sample)
            if not len(faces):
                continue
            stamp = path.stat()
            key = hashlib.sha1(np.ascontiguousarray(verts, np.float32).tobytes()
                               + f"{stamp.st_mtime_ns}:{stamp.st_size}:{path}".encode()).hexdigest()[:12]  # fmt: skip
            name = f"Raster: {r['name']}"
            obj = have.get(r["id"])
            if obj is not None and obj.get("ridge_view_key") == key:
                obj.name = name
                _material(r["name"], path, r.get("opacity", 1.0))  # (its opacity alone: nothing drawn again)
                n += 1
                continue
            me = bpy.data.meshes.new(name)
            me.from_pydata(((verts + (0.0, 0.0, oz + lift)) * sc).tolist(), [], faces.tolist())
            layer = me.uv_layers.new(name="UVMap")
            corner = np.array([v for f in me.polygons for v in f.vertices], int)
            layer.data.foreach_set("uv", uv[corner].astype(np.float32).ravel())
            me.materials.append(_material(r["name"], path, r.get("opacity", 1.0)))
            if obj is None:
                obj = bpy.data.objects.new(name, me)
                obj[KIND], obj[ID] = RASTER, r["id"]
                view.link_only_to(obj, col)
            else:
                was, obj.data = obj.data, me
                if was is not None and was.users == 0:
                    bpy.data.meshes.remove(was)
                obj.name = name
            obj["ridge_view_key"] = key
            obj.hide_select = True
            n += 1
        except Exception as e:  # never silently
            ridge_log.caught(e, f"draping the raster {r['name']}")
    return n
