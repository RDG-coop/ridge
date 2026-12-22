"""Planting Areas in Blender (0.14, Fen 261123): one object per area in the Planting collection,
its mesh one vertex per plant at the places Ridge Core chose (the same as QGIS's points), and a
Geometry Nodes modifier that puts an instance of the right plant on each: its plant of the mix, its
size and its turn (and, for a Draft blade, its tilt) from the vertex's attributes. The plants
themselves are kept once each in a hidden "Ridge plant library" collection: a meadow of 100,000
blades is one blade drawn 100,000 times.

A painted area is painted on its own grid (a mesh draped on the ground, its "Ridge paint" vertex
group the weights): "Paint" makes the grid and goes into Weight Paint; "Keep the paint" stores the
weights in the IFC and redraws the plants.

Display only: what an area is lives in the IFC (its outline or grid, settings and mix)."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from .ridge_core import log as ridge_log

KIND = "ridge_kind"
GUID = "ridge_guid"
PA = "planting_area"
PAINT = "planting_paint"
OUTLINE = "planting_area_outline"  # its boundary, its own object to edit (Fen 261130)
LIBRARY = "Ridge plant library"
VGROUP = "Ridge paint"
GN = "Ridge planting area"


def library():
    """The hidden collection holding one object per plant used (never linked to the scene: its
    objects are only drawn as instances)."""
    col = bpy.data.collections.get(LIBRARY)
    if col is None:
        col = bpy.data.collections.new(LIBRARY)
    return col


def _mix_collection(tag, objs):
    """The area's own instance collection: its mix's plants in order (named 00, 01 … so
    Collection Info's children come in the mix's order)."""
    name = f"{LIBRARY}: {tag}"
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    for o in list(col.objects):
        col.objects.unlink(o)
    for o in objs:
        col.objects.link(o)
    return col


def _library_object(name, mesh):
    obj = bpy.data.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        library().objects.link(obj)
    elif obj.data is not mesh:
        obj.data = mesh
    obj[KIND] = "plant_library"
    return obj


def _blade(session, height_ft, k, base_ft=0.0):
    """The Draft blade (a triangle base and a point at the top) at height_ft, in Blender units."""
    from .display import build_mesh
    from .ridge_core import plantareas

    ft = 0.3048 / session.project.length_unit.metres
    pts, tris = plantareas.blade_mesh(height_ft * ft, (base_ft * ft) or None)
    name = f"{k:02d} Ridge grass blade {height_ft:g} ft" + (f" {base_ft:g} ft base" if base_ft else "")
    me = bpy.data.meshes.get(name) or build_mesh(name, pts * session.scale, tris)
    me.shade_flat()
    return _library_object(name, me)


def _plant(session, guid, k, level="SIMPLE"):
    from .display import plant_mesh

    t = session.project.model.by_guid(guid)
    # the area's own Level (Fen 261130: set to Complex, it still showed the Simple models)
    me = plant_mesh(t, session.scale, level=level)
    obj = _library_object(f"{k:02d} Ridge plant: {t.Name}", me)
    from . import model_share  # (0.33.1: a shared model at this species' height)

    f = model_share.factor(session, t) if model_share.is_model_mesh(me) else 1.0
    if tuple(obj.scale) != (f, f, f):
        obj.scale = (f, f, f)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    return obj


def _node_group(tag, plants, target=None):
    """The area's own node group: Instance on Points, picking each point's plant (ridge_kind) from
    its collection of plants, with its turn and tilt (ridge_rot) and size (ridge_scale). (Its own
    group, the collection set in it: Blender 5 has no modifier input values from Python.) With a
    target (Billboard, 0.18.6), each plant turned about Z to face it instead."""
    name = f"{GN}: {tag}"
    ng = bpy.data.node_groups.get(name)
    if ng is not None and bool(ng.get("ridge_billboard")) != (target is not None):
        bpy.data.node_groups.remove(ng)
        ng = None
    if ng is not None:
        ci = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeCollectionInfo")
        if ci.inputs["Collection"].default_value is not plants:
            ci.inputs["Collection"].default_value = plants
        if ci.inputs["Reset Children"].default_value:  # (0.33.1: a shared model's size is its object's)
            ci.inputs["Reset Children"].default_value = False
        oi = next((n for n in ng.nodes if n.bl_idname == "GeometryNodeObjectInfo"), None)
        if oi is not None and oi.inputs["Object"].default_value is not target:
            oi.inputs["Object"].default_value = target
        return ng
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng["ridge_billboard"] = target is not None
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n = ng.nodes
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    ci = n.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = plants
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = False  # (0.33.1: each plant object's size kept: a shared
    ci.transform_space = "ORIGINAL"  # model is scaled to its species' height on its object)
    iop = n.new("GeometryNodeInstanceOnPoints")
    iop.inputs["Pick Instance"].default_value = True
    kind = n.new("GeometryNodeInputNamedAttribute")
    kind.data_type = "INT"
    kind.inputs["Name"].default_value = "ridge_kind"
    rot = n.new("GeometryNodeInputNamedAttribute")
    rot.data_type = "FLOAT_VECTOR"
    rot.inputs["Name"].default_value = "ridge_rot"
    e2r = n.new("FunctionNodeEulerToRotation")
    size = n.new("GeometryNodeInputNamedAttribute")
    size.data_type = "FLOAT"
    size.inputs["Name"].default_value = "ridge_scale"
    lk = ng.links.new
    lk(gi.outputs["Geometry"], iop.inputs["Points"])
    lk(ci.outputs["Instances"], iop.inputs["Instance"])
    lk(kind.outputs["Attribute"], iop.inputs["Instance Index"])
    if target is None:
        lk(rot.outputs["Attribute"], e2r.inputs["Euler"])
    else:  # its -Y towards the target: a turn of atan2(dx, -dy) about Z
        oi = n.new("GeometryNodeObjectInfo")
        oi.transform_space = "RELATIVE"
        oi.inputs["Object"].default_value = target
        pos = n.new("GeometryNodeInputPosition")
        sub = n.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        sep = n.new("ShaderNodeSeparateXYZ")
        neg = n.new("ShaderNodeMath")
        neg.operation = "MULTIPLY"
        neg.inputs[1].default_value = -1.0
        at2 = n.new("ShaderNodeMath")
        at2.operation = "ARCTAN2"
        comb = n.new("ShaderNodeCombineXYZ")
        lk(oi.outputs["Location"], sub.inputs[0])
        lk(pos.outputs["Position"], sub.inputs[1])
        lk(sub.outputs["Vector"], sep.inputs["Vector"])
        lk(sep.outputs["Y"], neg.inputs[0])
        lk(sep.outputs["X"], at2.inputs[0])
        lk(neg.outputs["Value"], at2.inputs[1])
        lk(at2.outputs["Value"], comb.inputs["Z"])
        lk(comb.outputs["Vector"], e2r.inputs["Euler"])
    lk(e2r.outputs["Rotation"], iop.inputs["Rotation"])
    lk(size.outputs["Attribute"], iop.inputs["Scale"])
    lk(iop.outputs["Instances"], go.inputs["Geometry"])
    return ng


def _points_mesh(name, xyz, kind, scale, rot):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(xyz))
    me.vertices.foreach_set("co", xyz.astype(np.float32).ravel())
    for attr, typ, vals, field in (
        ("ridge_kind", "INT", kind.astype(np.int32), "value"),
        ("ridge_scale", "FLOAT", scale.astype(np.float32), "value"),
        ("ridge_rot", "FLOAT_VECTOR", rot.astype(np.float32).ravel(), "vector"),
    ):
        a = me.attributes.new(attr, typ, "POINT")
        a.data.foreach_set(field, vals.ravel())
    me.update()
    return me


def build(session, col):
    """Every Planting Area shown in this state and phase as an instancing object in col. Returns
    the names of the objects kept and [(element, problem)]."""
    from .ridge_core import plantareas

    sc, oh = session.scale, session.project.origin[2]
    ok, bad = session.planting.planting_area_scatters()
    keep = set()
    session.planting_area_billboards = False
    for el, s, status in ok:
        tag = plantareas.tag_of(el)
        prm = plantareas.params(el)
        target = None
        if s.names:
            level = {plantareas.COMPLEX: "COMPLEX", plantareas.BILLBOARD: "BILLBOARD",
                     plantareas.BILLBOARD_OUTLINE: "BILLBOARD_OUTLINE",
                     plantareas.SIMPLE_OUTLINE: "SIMPLE_OUTLINE",
                     plantareas.BILLBOARD_360: "BILLBOARD_360"}.get(prm["Level"], "SIMPLE")  # fmt: skip
            if level in ("BILLBOARD", "BILLBOARD_OUTLINE", "BILLBOARD_360"):  # (each plant facing the view)
                from . import plant_looks

                target = plant_looks.follow_target(bpy.context.scene)
                session.planting_area_billboards = True
                plant_looks.start_eye()
            objs = [_plant(session, g, k, level) for k, g in enumerate(s.names)]
            kind = np.maximum(s.kind, 0)
        else:  # Draft: one blade
            objs = [_blade(session, float(prm["BladeHeight"] or 0.5), 0, float(prm.get("BladeBase") or 0.0))]
            kind = np.zeros(len(s), int)
        mix_col = _mix_collection(tag, objs)
        xyz = np.column_stack([s.xy, s.z + oh]) * sc
        tilt_dir = np.random.default_rng(int(prm["Seed"] or 0) + 1).uniform(0, 2 * np.pi, len(s))
        rot = np.column_stack([s.tilt * np.cos(tilt_dir), s.tilt * np.sin(tilt_dir), s.turn])
        key = hashlib.sha1(xyz.astype(np.float32).tobytes() + kind.astype(np.int32).tobytes()
                           + s.scale.astype(np.float32).tobytes() + "|".join(o.name for o in objs).encode()
                           ).hexdigest()[:12]  # fmt: skip
        name = f"Planting area {tag} {el.Name or ''}".strip()
        obj = next((o for o in bpy.data.objects if o.get(KIND) == PA and o.get(GUID) == el.GlobalId), None)
        if obj is None or obj.get("ridge_view_key") != key:
            me = _points_mesh(name, xyz, kind, s.scale, rot)
            if obj is None:
                obj = bpy.data.objects.new(name, me)
                col.objects.link(obj)
            else:
                old = obj.data
                obj.data = me
                if old.users == 0:
                    bpy.data.meshes.remove(old)
            obj["ridge_view_key"] = key
        if col.objects.get(obj.name) is None:  # (in its folder: Fen 261130)
            from . import view

            view.link_only_to(obj, col)
        mod = obj.modifiers.get(GN) or obj.modifiers.new(GN, "NODES")
        ng = _node_group(tag, mix_col, target)
        if mod.node_group is not ng:
            mod.node_group = ng
        obj.name = name
        obj[KIND], obj[GUID], obj["ridge_status"] = PA, el.GlobalId, status
        obj.color = {"Kill": (0.45, 0.42, 0.38, 1.0), "Remove": (0.85, 0.2, 0.15, 1.0)}.get(status, (1, 1, 1, 1))
        keep.add(obj.name)
        keep.add(_outline_object(session, el, col).name)
    for o in [o for o in bpy.data.objects if o.get(KIND) in (PA, OUTLINE)]:
        if o.name not in keep:
            me = o.data
            bpy.data.objects.remove(o)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    return keep, bad


GROUND = "ground_ring"  # the ground treated round plants (0.26): an object an assembly


def show_ground(session) -> list:
    """The ground treated round plants (0.26, Fen 261204), drawn: one surface an assembly, lying on
    the graded ground in its top layer's color, in a "Ground round plants" folder of Planting.
    Display only (worked out from the plants, their ground settings and the terrain); remade only
    when it changed. Returns the objects."""
    from . import display, view
    from .ridge_core import assemblies

    old = {o.get("ridge_assembly"): o for o in bpy.data.objects if o.get(KIND) == GROUND}
    meshes = assemblies.ground_meshes(session.project, session.sid) if session.project is not None else {}
    out = []
    parent = view.collection("group:planting")
    if meshes and parent is not None:
        col = view.sub_collection("ground_rings", "Ground round plants", parent)
        sc, oh = session.scale, session.project.origin[2]
        for name, (pts, tris, colour) in meshes.items():
            xyz = (pts + (0.0, 0.0, oh)) * sc
            key = hashlib.sha1(xyz.astype(np.float32).tobytes() + tris.astype(np.int32).tobytes()).hexdigest()[:12]
            obj = old.pop(name, None)
            if obj is None or obj.get("ridge_view_key") != key:
                me = bpy.data.meshes.new(f"Ground {name}")
                me.from_pydata(xyz.tolist(), [], tris.tolist())
                me.update()
                if obj is None:
                    obj = bpy.data.objects.new(f"Ground {name}", me)
                else:
                    was, obj.data = obj.data, me
                    if was.users == 0:
                        bpy.data.meshes.remove(was)
                obj["ridge_view_key"] = key
            rgba = (*colour, 1.0)
            mat = display._material(f"Ridge ground {name}", colour=rgba, recolour=True)
            if not obj.data.materials or obj.data.materials[0] is not mat:
                obj.data.materials.clear()
                obj.data.materials.append(mat)
            obj.color = rgba
            obj[KIND], obj["ridge_assembly"] = GROUND, name
            obj.hide_select = True  # (it follows the plants: there is nothing of it to move)
            if col.objects.get(obj.name) is None:
                view.link_only_to(obj, col)
            out.append(obj)
    for obj in old.values():  # an assembly no plant's ground uses now
        me = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    if parent is not None:
        view.drop_empty_subs(parent)
    return out


def _outline_key(poly) -> str:
    rings = [np.asarray(poly.exterior.coords)] + [np.asarray(r.coords) for r in poly.interiors]
    return hashlib.sha1(b"".join(np.round(r[:, :2], 3).tobytes() for r in rings)).hexdigest()[:12]


def _outline_object(session, el, col):
    """The area's boundary as its own mesh object, an edge loop just above the ground (Fen 261130:
    picking the area selects it, Tab to reshape it; kept apart from the plants). Remade only when
    the outline in the IFC changed."""
    from .ridge_core import plantareas
    from .ridge_core.sampling import GradeSampler

    poly = plantareas.outline(el)
    key = _outline_key(poly) if not poly.is_empty else ""
    name = f"Outline {plantareas.tag_of(el)} {el.Name or ''}".strip()
    obj = next((o for o in bpy.data.objects if o.get(KIND) == OUTLINE and o.get(GUID) == el.GlobalId), None)
    if obj is None or obj.get("ridge_outline_key") != key:
        sc, oh = session.scale, session.project.origin[2]
        verts, edges = [], []
        for ring in [poly.exterior, *poly.interiors] if not poly.is_empty else []:
            xy = np.asarray(ring.coords)[:-1, :2]
            z = np.asarray(GradeSampler(session.project, session.sid).sample(xy), float)
            z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
            n0 = len(verts)
            verts += (np.column_stack([xy, z + oh + 0.1]) * sc).tolist()
            edges += [(n0 + k, n0 + (k + 1) % len(xy)) for k in range(len(xy))]
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, edges, [])
        me.update()
        if obj is None:
            obj = bpy.data.objects.new(name, me)
        else:
            old = obj.data
            obj.data = me
            if old.users == 0:
                bpy.data.meshes.remove(old)
        obj["ridge_outline_key"] = key
    if col.objects.get(obj.name) is None:
        from . import view

        view.link_only_to(obj, col)
    obj.name = name
    obj[KIND], obj[GUID] = OUTLINE, el.GlobalId
    obj.show_in_front = True
    obj.color = (0.2, 0.7, 0.3, 1.0)
    return obj


def outline_from_object(obj, scale):
    """The polygon an outline object's edges make now (local, project units), or None."""
    import shapely

    me = obj.data
    if not len(me.edges):
        return None
    co = np.array([obj.matrix_world @ v.co for v in me.vertices])[:, :2] / scale
    lines = [shapely.LineString([co[a], co[b]]) for a, b in (e.vertices for e in me.edges)]
    polys = list(shapely.get_parts(shapely.polygonize(list(shapely.get_parts(shapely.union_all(lines))))))
    if not polys:
        return None
    outer = max(polys, key=lambda g: g.area)
    holes = [g for g in polys if g is not outer and outer.contains(g)]
    return shapely.Polygon(outer.exterior, [h.exterior for h in holes]) if holes else outer


def take_outline_edits(session) -> int:
    """Reshaped outline objects into the IFC (an area's outline); returns how many."""
    n = 0
    for obj in [o for o in bpy.data.objects if o.get(KIND) == OUTLINE]:
        poly = outline_from_object(obj, session.scale)
        if poly is None or poly.area <= 0:
            continue
        if _outline_key(poly) == obj.get("ridge_outline_key"):
            continue
        try:
            new = session.planting.set_planting_area_outline(obj.get(GUID), poly)
        except Exception as e:  # never silently: said, the others still taken
            ridge_log.caught(e, f"taking the outline of {obj.name}")
            continue
        obj[GUID] = new
        obj["ridge_outline_key"] = _outline_key(poly)  # (taken: not again)
        n += 1
    return n


def objects_of(guid):
    return [o for o in bpy.data.objects if o.get(KIND) in (PA, PAINT, OUTLINE) and o.get(GUID) == guid]


def shown(guid) -> bool | None:
    objs = [o for o in objects_of(guid) if o.get(KIND) == PA]
    return any(not o.hide_get() for o in objs) if objs else None


def set_shown(guid, on: bool):
    for o in objects_of(guid):
        if o.get(KIND) == PA:
            o.hide_set(not on)


# ---------- painting ----------


def paint(session, guid, col):
    """The area's paint grid as a mesh draped on the ground, its weights in the vertex group
    "Ridge paint": made (or remade) and made active. Returns the object."""
    from .display import build_mesh
    from .ridge_core import plantareas
    from .ridge_core.sampling import GradeSampler

    el = session.project.model.by_guid(guid)
    g = plantareas.grid(el)
    if g is None:
        raise ValueError("This area isn't painted: set its Where to Painted first")
    rows, cols = g["rows"], g["cols"]
    xy = plantareas.grid_points(el)
    z = np.asarray(GradeSampler(session.project, session.sid).sample(xy), float)
    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
    pts = np.column_stack([xy, z + session.project.origin[2] + 0.05]) * session.scale  # (just above the grade)
    r, c = np.meshgrid(np.arange(rows - 1), np.arange(cols - 1), indexing="ij")
    a = (r * cols + c).ravel()
    tris = np.vstack([np.column_stack([a, a + 1, a + cols + 1]), np.column_stack([a, a + cols + 1, a + cols])])
    for o in [o for o in objects_of(guid) if o.get(KIND) == PAINT]:
        me = o.data
        bpy.data.objects.remove(o)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    name = f"Paint: {plantareas.tag_of(el)} {el.Name or ''}".strip()
    obj = bpy.data.objects.new(name, build_mesh(name, pts, tris))
    col.objects.link(obj)
    obj[KIND], obj[GUID] = PAINT, guid
    vg = obj.vertex_groups.new(name=VGROUP)
    w = g["weights"].ravel()
    for value in np.unique(w):
        idx = np.nonzero(w == value)[0].tolist()
        vg.add(idx, float(value), "REPLACE")
    obj.show_wire = True
    return obj


def painted_weights(obj) -> np.ndarray:
    """The weights painted on a paint grid object (one per vertex, 0 where unpainted)."""
    vg = obj.vertex_groups.get(VGROUP)
    out = np.zeros(len(obj.data.vertices))
    if vg is None:
        return out
    for v in obj.data.vertices:
        for gr in v.groups:
            if gr.group == vg.index:
                out[v.index] = gr.weight
    return out


def keep_paint(session, obj) -> str:
    """Store the paint of a paint grid object in the IFC; the grid object goes. Returns the
    area's GlobalId now (an iteration's copy)."""
    from .ridge_core import plantareas

    guid = obj.get(GUID)
    el = session.project.model.by_guid(guid)
    g = plantareas.grid(el)
    w = painted_weights(obj).reshape(g["rows"], g["cols"])
    new = session.planting.set_planting_area_weights(guid, w)
    if bpy.context.mode != "OBJECT":
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except RuntimeError as e:
            ridge_log.caught(e, "leaving Weight Paint")
    me = obj.data
    bpy.data.objects.remove(obj)
    if me.users == 0:
        bpy.data.meshes.remove(me)
    return new
