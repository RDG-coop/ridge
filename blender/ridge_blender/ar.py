"""The model for augmented reality (0.26, Fen 261204; ridge_core.arexport says what the two files
are for). Here: the USDZ for Apple's AR viewer, written with Blender's own USD exporter.

0.47 (Fen 261210: "the USDZ didnt seem to work"): a tabletop model at a scale (the default), or full size; Apple's
viewer stands a model on its lowest point, so a full-size one on sloping ground floats by the difference (said).

What shows in the 3D view is what goes: the ending terrain, hardscape, plants as they are drawn
now (so pick a light way of drawing them first: Planting › Plants show), Planting Areas, objects
and the ground round plants. The model's origin is put at a **standing point** on the ground (the
3D cursor), with a ring and an arrow to the north there.

Nothing in the scene is moved to do it: the objects are linked into one more collection, and an
instance of that collection, shifted so the standing point is the origin, is what is exported from
a scene of its own; both are taken away again afterwards."""

from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np

from .ridge_core import arexport
from .ridge_core import log as ridge_log

KIND = "ridge_kind"
SHOWN = ("terrain:finished", "hardscape", "plant", "object", "planting_area", "ground_ring")


def objects_to_send(session) -> list:
    """The Ridge objects that show in the view now and are part of what is built."""
    from . import view

    out = []
    for obj, _col in view.tree_objects():
        if obj.get(KIND) in SHOWN and obj.type in ("MESH", "POINTCLOUD") and obj.visible_get():
            out.append(obj)
    return out


def triangles(objs) -> int:
    """How many triangles the objects come to as drawn (their instances counted)."""
    mine = {o.original for o in objs}
    deps = bpy.context.evaluated_depsgraph_get()
    per_mesh, n = {}, 0
    for inst in deps.object_instances:
        owner = inst.parent.original if inst.is_instance and inst.parent is not None else inst.object.original
        me = getattr(inst.object, "data", None)
        if owner not in mine or me is None or not hasattr(me, "polygons"):
            continue
        key = me.as_pointer()
        if key not in per_mesh:
            per_mesh[key] = sum(max(len(p.vertices) - 2, 0) for p in me.polygons) if len(me.polygons) < 200_000 \
                else len(me.polygons) * 2  # fmt: skip
        n += per_mesh[key]
    return n


def standing_point(session, xy=None) -> tuple:
    """(x, y, z) in Blender's coordinates of the point to stand at: the 3D cursor (or xy), on the ground."""
    from .ridge_core.sampling import GradeSampler

    c = bpy.context.scene.cursor.location
    x, y = (float(xy[0]), float(xy[1])) if xy is not None else (float(c.x), float(c.y))
    sc, oh = session.scale, session.project.origin[2]
    z = float(np.asarray(GradeSampler(session.project, session.sid).sample(np.array([[x / sc, y / sc]])), float)[0])
    if not np.isfinite(z):
        raise ValueError("The standing point is off the terrain: put the 3D cursor on the site first")
    return x, y, (z + oh) * sc


def _bounds(objs) -> tuple:
    """(min (3,), max (3,)) of the objects' bounding boxes, world (Blender units)."""
    import mathutils

    pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
    a = np.array([tuple(p) for p in pts], float)
    return a.min(axis=0), a.max(axis=0)


def export_usdz(session, path, xy=None, size: str = "full") -> dict:
    """Write what shows as a USDZ. Full size: its origin at the standing point (the 3D cursor on the ground);
    tabletop ("200", "100", "500"): scaled down, its origin under the middle of the model. Returns {"path",
    "bytes", "objects", "triangles", "standing": (x, y, z) local, "size", "scale", "floats_ft", "across_m"}."""
    path = Path(path).with_suffix(".usdz")
    objs = objects_to_send(session)
    if not objs:
        raise ValueError("Nothing of the model is showing: switch on what you want to see first")
    k = arexport.size_scale(size)
    lo, hi = _bounds(objs)
    if size == "full":
        sx, sy, sz = standing_point(session, xy)
    else:  # (Apple's viewer stands it on its lowest point: the origin under its middle, at the bottom)
        sx, sy, sz = float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(lo[2])
    tris = triangles(objs)
    win = bpy.context.window
    scene0 = win.scene if win is not None else bpy.context.scene
    unit = float(scene0.unit_settings.scale_length or 1.0)  # (metres in one Blender unit)
    tmp = bpy.data.scenes.new("Ridge AR")
    tmp.unit_settings.system = scene0.unit_settings.system
    tmp.unit_settings.scale_length = scene0.unit_settings.scale_length
    col = bpy.data.collections.new("Ridge AR model")
    made = []
    was = session._snapping
    session._snapping = True  # (the scene changing under Ridge's own watchers: nothing of it is an edit)
    try:
        for o in objs:
            col.objects.link(o)
        model = bpy.data.objects.new("Ridge model", None)
        model.instance_type, model.instance_collection = "COLLECTION", col
        model.location = (-sx * k, -sy * k, -sz * k)
        model.scale = (k, k, k)
        tmp.collection.objects.link(model)
        pts, faces = arexport.standing_marker(0.5 if size == "full" else 0.03)
        me = bpy.data.meshes.new("Standing point")
        lift = 0.02 if size == "full" else 0.002
        me.from_pydata([(x / unit, y / unit, lift / unit) for x, y, _z in pts], [], faces)
        me.update()
        mat = bpy.data.materials.new("Ridge standing point")
        mat.diffuse_color = (0.9, 0.15, 0.1, 1.0)
        me.materials.append(mat)
        mark = bpy.data.objects.new("Standing point (arrow to north)", me)
        tmp.collection.objects.link(mark)
        made = [model, mark]
        if win is not None:
            win.scene = tmp
        with bpy.context.temp_override(scene=tmp, view_layer=tmp.view_layers[0]):
            bpy.ops.wm.usd_export(
                filepath=str(path),
                selected_objects_only=False,
                export_animation=False,
                export_cameras=False,
                export_lights=False,
                export_curves=False,
                export_volumes=False,
                export_materials=True,
                generate_preview_surface=True,
                export_textures_mode="NEW",
                overwrite_textures=True,
                usdz_downscale_size="1024",
                use_instancing=False,
                evaluation_mode="VIEWPORT",
                convert_orientation=True,
                export_global_up_selection="Y",
                export_global_forward_selection="NEGATIVE_Z",
                convert_scene_units="METERS",
                root_prim_path="/Ridge",
            )
    finally:
        if win is not None:
            win.scene = scene0
        for o in made:
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.meshes.remove(data)
        for o in list(col.objects):
            col.objects.unlink(o)
        bpy.data.collections.remove(col)
        bpy.data.scenes.remove(tmp)
        for m in [m for m in bpy.data.materials if m.name.startswith("Ridge standing point") and m.users == 0]:
            bpy.data.materials.remove(m)
        session._snapping = was
    if not path.exists():
        raise RuntimeError("Blender's USD exporter wrote no file (see the system console)")
    sc, oh = session.scale, session.project.origin[2]
    ft = 0.3048 / session.project.length_unit.metres
    unit_m = float(bpy.context.scene.unit_settings.scale_length or 1.0)
    out = {"path": path, "bytes": path.stat().st_size, "objects": len(objs), "triangles": tris,
           "standing": (sx / sc, sy / sc, sz / sc - oh), "size": size, "scale": k,
           "floats_ft": max(sz - float(lo[2]), 0.0) / sc / ft if size == "full" else 0.0,
           "across_m": float(max(hi[0] - lo[0], hi[1] - lo[1])) * unit_m * k}  # fmt: skip
    ridge_log.note(f"AR: {path.name}, {out['bytes'] / 1e6:.1f} MB, {tris:,} triangles")
    return out


def said(result) -> str:
    mb = result["bytes"] / 1e6
    head = f"{result['path'].name} written ({mb:.1f} MB, {result['triangles']:,} triangles)"
    if result.get("size", "full") != "full":
        across = result["across_m"] / 0.3048
        s = (f"{head}: a tabletop model at 1:{round(1 / result['scale']):g}, {across:,.1f} ft across. Send it to "
             "the iPhone or iPad, tap it, choose AR and point the phone at a table or the floor; pinch to scale, "
             "drag to move, twist to turn")  # fmt: skip
    else:
        s = (f"{head}. Send it to the iPhone or iPad, tap it, choose AR; stand at the 3D cursor's spot on site, put "
             "the model at your feet and turn it until the red arrow points north")  # fmt: skip
        if result.get("floats_ft", 0.0) > arexport.FLOAT_WARN_FT:
            s += (f". Note: Apple's viewer stands a model on its lowest point, which here is "
                  f"{result['floats_ft']:,.0f} ft below where you stand, so the model will show that much too high: "
                  "stand at the lowest spot of what shows (the 3D cursor there), or show less (a Work Area round "
                  "where you'll stand)")  # fmt: skip
    if result["triangles"] > arexport.PHONE_TRIANGLES:
        s += (f". It is heavy for a phone (over {arexport.PHONE_TRIANGLES:,} triangles): set Planting › Plants show "
              "to Simple, or hide what you don't need, and write it again")  # fmt: skip
    return s
