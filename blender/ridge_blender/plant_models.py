"""Complex plant models in Blender (0.15, Fen 261123): a plant type's model taken from the scene
(Botanique) with "+ Use selected".

Ridge works on a copy, as Fen does it by hand: instances made real (Object > Apply > Make Instances
Real), every part its own data (Make Single User > Objects & Data), modifiers applied; then the
wood and the leaves kept as two parts (by their materials: leaf, foliage, needle, flower …; the
wood alone is the dead plant, Kill), the origin at the trunk's base, scaled to the type's height
(its mature height: LandFX's, else its type's default) and the scale applied. The
model is kept in the hidden "Ridge plant library" (never in the IFC); every plant of the type is
an instance of it. The IFC gets the Simple model traced from it: its silhouettes and its plan
outline a third of the way up (ridge_core.plantmodels.silhouettes; 0.18.1).

What's selected is left as it was."""

from __future__ import annotations

import re

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

PREFIX = "Ridge complex"
# A model's parts, by its materials' names (Fen 261202: Botaniq's are bq_<Part>_<species>: Bark or Stem,
# Leaf or Grass, Flower, Fruit, Snow; Deep Tree's whole crown is foliage). The first that matches.
ROLES = (
    ("snow", re.compile(r"snow", re.I)),
    ("flowers", re.compile(r"flower|petal|blossom|bloom", re.I)),
    ("fruit", re.compile(r"fruit|berry|berries", re.I)),
    ("leaves", re.compile(r"leaf|leaves|foliage|needle|frond|grass|canopy|crown|deeptree|twig_leaf", re.I)),
)
LEAF = ROLES[3][1]  # (kept for older callers)


def role_of(mat) -> str:
    """ "wood", "leaves", "flowers", "fruit" or "snow" (dropped: Botaniq's winter models)."""
    if mat is None:
        return "wood"
    for role, rx in ROLES:
        if rx.search(mat.name):
            return role
    return "wood"


def mesh_names(type_name):
    """(the whole model, its wood, its leaves) mesh names for a plant type."""
    base = f"{PREFIX}: {type_name}"
    return base, f"{base} (wood)", f"{base} (leaves)"


def part_name(type_name, role) -> str:
    """A part's own mesh: wood, leaves, flowers or fruit (0.21)."""
    return f"{PREFIX}: {type_name} ({role})"


def _parts(objs, depsgraph):
    """[(evaluated mesh object, its world matrix)] of objs: their children, the objects of the
    collections they instance (made real), every one evaluated (its modifiers applied)."""
    out, seen = [], set()

    def walk(o, m, depth=0):
        if depth > 8 or (o.name, depth) in seen:
            return
        seen.add((o.name, depth))
        if o.type == "MESH":
            out.append((o.evaluated_get(depsgraph), m))
        if o.instance_type == "COLLECTION" and o.instance_collection is not None:
            col = o.instance_collection
            off = Matrix.Translation(-col.instance_offset)
            for c in col.all_objects:
                if c.parent is None or c.parent.name not in col.all_objects:
                    walk(c, m @ off @ c.matrix_world, depth + 1)
        for ch in o.children:
            walk(ch, m @ o.matrix_world.inverted() @ ch.matrix_world, depth + 1)

    for o in objs:
        if o.parent is not None and o.parent in objs:
            continue
        walk(o, o.matrix_world.copy())
    return out


def _is_leaf(mat) -> bool:
    return role_of(mat) != "wood"


def _bucket(parts, leaves):
    """One bmesh of the faces of every part whose material's role is in leaves (a set of roles; True:
    every role but wood and snow; False: wood), in world space; and its materials in order."""
    want = {"leaves", "flowers", "fruit"} if leaves is True else ({"wood"} if leaves is False else set(leaves))
    bm = bmesh.new()
    mats = []
    for ob, m in parts:
        me = bpy.data.meshes.new_from_object(ob)
        me.transform(m)
        src = list(me.materials) or [None]
        t = bmesh.new()
        t.from_mesh(me)
        drop = [f for f in t.faces if role_of(src[min(f.material_index, len(src) - 1)]) not in want]
        bmesh.ops.delete(t, geom=drop, context="FACES")
        for f in t.faces:
            mat = src[min(f.material_index, len(src) - 1)]
            if mat not in mats:
                mats.append(mat)
            f.material_index = mats.index(mat)
        t.to_mesh(me)
        t.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    return bm, mats


def _to_mesh(bm, name, mats, shift, scale):
    bmesh.ops.translate(bm, verts=bm.verts, vec=-shift)
    bmesh.ops.scale(bm, verts=bm.verts, vec=(scale, scale, scale))
    me = bpy.data.meshes.get(name)
    if me is None:
        me = bpy.data.meshes.new(name)
    else:
        me.clear_geometry()
        me.materials.clear()
    bm.to_mesh(me)
    bm.free()
    for mat in mats:
        me.materials.append(mat)
    me.use_fake_user = True  # (kept in the .blend even when no plant shows it)
    return me


FROM_TYPE = "ridge_from_type"  # on a species' model: the plant type ("Tree") it was given through


# What a model's materials read from the object that shows it (0.25, found 261204 rendering Fen's
# beech: its leaves came out black). Botaniq's leaf material takes its brightness and its variety
# from properties on the object ("bq_brightness", "bq_random_per_leaf" ...); Ridge shows a model on
# its own plant objects, which had none of them, so the brightness read as 0. They are kept with the
# model when it is taken, and every object that shows the model is given them (wear).
OBJECT_PROPS = "ridge_object_props"


def _props_of(obj) -> dict:
    out = {}
    for k in obj.keys():
        v = obj[k]
        if k.startswith("bq_") and isinstance(v, (int, float)):
            out[k] = float(v)
    return out


def keep_object_props(me, objs) -> dict:
    """The numbers the model's materials read from its object, kept on its mesh (me)."""
    found = {}
    for o in objs:
        col = getattr(o, "instance_collection", None)
        for src in [o, *(col.all_objects if col is not None else ())]:
            for k, v in _props_of(src).items():
                found.setdefault(k, v)
    me[OBJECT_PROPS] = found
    return found


def _key(name) -> str:
    """The name whose model meshes a species shows (0.33.1: shared, not copied: model_share)."""
    from . import model_share

    return model_share.model_key(name)


def wear(obj, type_name) -> bool:
    """obj given what type_name's model's materials read from the object showing it. Returns
    whether anything was set."""
    whole = bpy.data.meshes.get(mesh_names(_key(type_name))[0])
    props = whole.get(OBJECT_PROPS) if whole is not None else None
    if not props:
        return False
    changed = False
    for k, v in props.items():
        if obj.get(k) != v:
            obj[k] = v
            changed = True
    return changed


def species_of_type(session, kind) -> list:
    """The project's species of a plant type ("Tree", "Shrub" ...), by name."""
    from .ridge_core import plants

    ts = [t for t in plants.species_types(session.project).values() if plants.plant_type(t) == kind]
    return sorted(ts, key=lambda t: (t.Name or "").lower())


def has_own_model(t) -> bool:
    """Whether a species has a Complex model given to it itself (not through its type)."""
    from . import model_share

    me = model_mesh(t)
    if me is None:
        return False
    if model_share.is_shared(t.Name):
        return not model_share.shared_from_type(t.Name)
    return not me.get(FROM_TYPE)


def use_selected_for_type(session, kind, objs, render=True) -> dict:
    """Plant Visualization for a whole type (0.24.1, Fen 261204: "when I click on Trees ... that
    selection apply to all trees, unless specific trees have exceptions"): the selected objects
    become the Complex model of every species of that type that has no model of its own. One given
    its own model keeps it; one given a model this way before takes the new one. Each species has
    the one model, drawn at its own height (0.33.1). Returns {"given": [names], "kept": [names]}."""
    given, kept = [], []
    objs = list(objs)
    first = None
    for t in species_of_type(session, kind):
        if has_own_model(t):
            kept.append(t.Name)
            continue
        if first is None:  # worked on once; the others show it at their own height (0.25: it was
            use_selected(session, t.GlobalId, objs, render=render)  # worked on, and its pictures
            first = t  # rendered, again for every species of the type; 0.33.1: shared, not copied)
            me = model_mesh(t)
            if me is not None:
                me[FROM_TYPE] = kind
        else:
            from . import model_library

            model_library.copy_kind(session, first.Name, t, from_type=kind)
        given.append(t.Name)
    return {"given": given, "kept": kept}


def use_selected(session, type_guid, objs, render=True) -> dict:
    """Make the selected objects the Complex model of a plant type. Returns {"height", "spread"
    (project units), "wood", "leaves" (faces)}."""
    from .planting_view import library
    from .ridge_core import plantmodels

    if not objs:
        raise ValueError("Select the plant model in the view first (from Botanique, or any mesh)")
    t = session.project.model.by_guid(type_guid)
    parts = _parts(list(objs), bpy.context.evaluated_depsgraph_get())
    if not parts:
        raise ValueError("Nothing to use: the selection has no meshes (or instances of them)")
    from . import model_share  # (0.33.1: those showing its old model keep it; it shows its own from now)

    model_share.rehome(t.Name)
    model_share.unshare(t.Name)
    model_share.localise(t.Name)  # (kept in Ridge Files: its meshes written here again)
    wood, wmats = _bucket(parts, False)
    leaves, lmats = _bucket(parts, True)
    extra = {r: _bucket(parts, {r}) for r in ("flowers", "fruit")}  # (its own parts too, 0.21)
    co = np.array([v.co[:] for v in wood.verts] + [v.co[:] for v in leaves.verts], float)
    if not len(co):
        raise ValueError("The selected model has no faces")
    zmin, zmax = co[:, 2].min(), co[:, 2].max()
    trunk = np.array([v.co[:] for v in wood.verts], float) if len(wood.verts) else co
    # (its lowest wood: 0.21, a model whose leaves hang below its wood found no trunk, and failed)
    trunk = trunk[trunk[:, 2] <= trunk[:, 2].min() + 0.05 * (zmax - zmin) + 1e-9]
    base = np.array([*trunk[:, :2].mean(axis=0), zmin])  # the trunk's base
    sc = session.scale
    height = plantmodels.target_height(session.project, t)
    k = height * sc / max(zmax - zmin, 1e-9)
    spread = float(np.max(np.linalg.norm(co[:, :2] - base[:2], axis=1)) * 2 * k / sc)
    from mathutils import Vector

    whole, wname, lname = mesh_names(t.Name)
    nw, nl = len(wood.faces), len(leaves.faces)
    both = bmesh.new()
    for bm in (wood, leaves):
        tmp = bpy.data.meshes.new("_ridge_tmp")
        bm.to_mesh(tmp)
        both.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
    # the whole model's materials: wood's then leaves' (its leaf faces' indices shifted)
    for f in list(both.faces)[nw:]:
        f.material_index += len(wmats)
    shift = Vector(base.tolist())
    _to_mesh(wood, wname, wmats, shift, k)
    foliage, fmats = _bucket(parts, {"leaves"})
    _to_mesh(foliage, lname, fmats, shift, k)  # (its leaves alone: flowers and fruit have their own)
    leaves.free()
    names = [whole, wname, lname]
    for role, (bm, mats) in extra.items():
        if len(bm.faces):
            _to_mesh(bm, part_name(t.Name, role), mats, shift, k)
            names.append(part_name(t.Name, role))
        else:
            bm.free()
            gone = bpy.data.meshes.get(part_name(t.Name, role))
            if gone is not None:
                bpy.data.meshes.remove(gone)
    me_whole = _to_mesh(both, whole, wmats + lmats, shift, k)
    import uuid

    me_whole["ridge_model_stamp"] = uuid.uuid4().hex[:8]  # (the variants made from it are made again)
    keep_object_props(me_whole, objs)
    _evergreen_from(objs, session, t)
    lib = library()
    for name in names:
        obj = bpy.data.objects.get(name) or bpy.data.objects.new(name, bpy.data.meshes[name])
        obj.data = bpy.data.meshes[name]
        if obj.name not in lib.objects:
            lib.objects.link(obj)
        obj["ridge_kind"] = "plant_library"
    me = bpy.data.meshes[whole]  # the model as kept: its base at 0, in Blender's units
    pts = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", pts)
    # the Simple model traced from it (Fen 261125: its outlines, not full rectangles); its main
    # branches seen from above kept with its plan outline (a plan symbol: 0.21, Fen 261202)
    try:
        lines = [ln / sc for ln in plan_branches(bpy.data.meshes[wname])]
    except Exception as e:  # never silently: the outline alone
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, f"tracing {t.Name}'s branches in plan")
        lines = []
    plantmodels.set_model(session.project, t, height, spread, points=pts.reshape(-1, 3) / sc, plan_lines=lines)
    session.ifc_dirty = True
    partner = winter_partner_for(objs)  # (0.99.0: Botaniq's same tree for winter, when it is in this file)
    if partner and not has_variant(t, "snow"):
        try:
            use_variant(session, type_guid, [bpy.data.objects[partner]], "snow")
        except Exception as e:  # never silently: Ridge's own snow on it instead
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, f"taking {partner} as {t.Name}'s model with snow")
    from . import plant_looks  # its images for the Simple and Billboard models (0.18.6)

    images = plant_looks.render_all(session, t) if render else 0
    # (0.33.1, Fen 261206: kept in this file only; Advanced › Plant models kept in Ridge Files moves them
    # there at the next save: model_share.offload. Until 0.33.1 a copy a species went to Plant models too.)
    return {"height": height, "spread": spread, "wood": nw, "leaves": nl, "images": images}


CONIFERS = re.compile(r"conif|picea|pinus|abies|cedrus|juniperus|taxus|thuja|tsuga|sequoia|cupressus|"
                      r"chamaecyparis|araucaria", re.I)  # fmt: skip


def _evergreen_from(objs, session, t) -> None:
    """A conifer's model (Botaniq's coniferous folder, or its genus) keeps its leaves all year: its
    leaf out and leaf fall the same day (unless set already)."""
    from .ridge_core import plantlife

    words = " ".join([t.Name or ""] + [o.name for o in objs]
                     + [str(o.get("polygoniq_addon_blend_path", "")) for o in objs])  # fmt: skip
    if CONIFERS.search(words) and plantlife.value(session.project, t, "LeafOut")[1]:
        plantlife.set_value(session.project, t, "LeafOut", "0101")
        plantlife.set_value(session.project, t, "LeafFall", "0101")


def variant_name(type_name, variant):
    """The mesh of a kind's model without leaves ("bare") or dead, set in the Plant library."""
    return f"{PREFIX}: {type_name} ({variant})"


def has_variant(t, variant) -> bool:
    return t is not None and bpy.data.meshes.get(variant_name(_key(t.Name), variant)) is not None


def variant_from(t, variant) -> str:
    """What a kind's model without leaves, dead or with snow is (0.100.0, Fen 261220: "the rest might be default
    say automatically generated, and give you the option to select a specific one"): the model set for it, or ""
    when Ridge makes it (from its model with leaves)."""
    me = bpy.data.meshes.get(variant_name(_key(t.Name), variant)) if t is not None else None
    if me is None:
        return ""
    return str(me.get("ridge_variant_from") or "your own model")


def clear_variant(session, t, variant) -> bool:
    """The model set for a variant let go: Ridge makes it again (0.100.0). False when none was set."""
    name = variant_name(_key(t.Name), variant)
    me = bpy.data.meshes.get(name)
    if me is None:
        return False
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.data is me:
        bpy.data.objects.remove(obj)
    me.name = f"{name} (let go)"  # (no longer found; the plants drawn again from what Ridge makes)
    session.build_view()
    if me.users == 0:
        bpy.data.meshes.remove(me)
    if variant != "snow":
        from . import plant_looks

        plant_looks.render_image(session, t, variant)
    return True


def model_mesh(t, status="", variant=None):
    """The Complex model's mesh for a plant type, or None. variant: "leaves" (the whole model),
    "bare" (its model without leaves, else its wood), "dead" or "dead1".."dead3" (its dead model,
    else its wood with the twigs (1), the small branches (2) or all but the main limbs (3) gone:
    Fen 261202), or parts joined by "+" (0.21): "foliage" (wood and leaves), "fall" (wood and its
    leaves in their fall color), "bare", "flowers", "fruit" (each in its color). A Killed plant
    is dead."""
    if t is None:
        return None
    key = _key(t.Name)  # (0.33.1: the model it shows, shared)
    whole, wood, _leaves = mesh_names(key)
    if status == "Kill" and not str(variant or "").startswith("dead"):
        variant = "dead"
    variant = variant or "leaves"
    if variant == "leaves":
        return bpy.data.meshes.get(whole)
    if bpy.data.meshes.get(whole) is None:
        return None
    if variant.startswith("dead"):
        me = bpy.data.meshes.get(variant_name(key, "dead"))  # (its own dead model, set in the library)
        if me is not None:
            return me
        stage = int(variant[4:] or 2) if variant[4:].isdigit() or not variant[4:] else 2
        return dead_mesh(t, stage)
    if variant == "bare":
        for name in (variant_name(key, "bare"), wood):
            me = bpy.data.meshes.get(name)
            if me is not None:
                return me
        return bpy.data.meshes.get(whole)
    return composed(t, variant)


def has_part(t, role) -> bool:
    """Whether the kind's model has flowers, fruit (or leaves)."""
    if t is None:
        return False
    key = _key(t.Name)
    name = mesh_names(key)[2] if role == "leaves" else part_name(key, role)
    me = bpy.data.meshes.get(name)
    return me is not None and len(me.polygons) > 0


def _stamp(t) -> str:
    me = bpy.data.meshes.get(mesh_names(_key(t.Name))[0])
    return str(me.get("ridge_model_stamp", "")) if me is not None else ""


def composed(t, variant):
    """The model's parts joined (variant "foliage+flowers", "fall+fruit", "bare+fruit" …), made once a
    model (again when its model is taken again). 0.33.1: the parts only, shared by every species showing
    the model ("fall" is "foliage": the colors are each species' own, on its plants' materials:
    model_share.look_slots); the whole model when the look has all its parts."""
    key = _key(t.Name)
    want = set(variant.split("+"))
    if "fall" in want:
        want = (want - {"fall"}) | {"foliage"}
    whole, wood, foliage = mesh_names(key)
    has = {r for r in ("flowers", "fruit") if bpy.data.meshes.get(part_name(key, r)) is not None}
    if "foliage" in want and has <= want and bpy.data.meshes.get(variant_name(key, "bare")) is None:
        return bpy.data.meshes.get(whole)
    stamp = f"{_stamp(t)}|{sorted(want)}|parts"
    name = f"{PREFIX}: {key} [{'+'.join(sorted(want))}]"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_variant_key") == stamp:
        return me
    parts = []
    bare = bpy.data.meshes.get(variant_name(key, "bare")) or bpy.data.meshes.get(wood)
    if "bare" in want or "foliage" not in want:
        parts.append(bare)
    else:
        parts.append(bpy.data.meshes.get(wood))
        parts.append(bpy.data.meshes.get(foliage))
    for r in ("flowers", "fruit"):
        if r in want:
            parts.append(bpy.data.meshes.get(part_name(key, r)))
    new = join_meshes(name, [(m, None) for m in parts if m is not None and len(m.polygons)])
    new["ridge_variant_key"] = stamp
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
        new.name = name
    return new


def join_meshes(name, parts):
    """One mesh of these [(mesh, tint "#rrggbb" or None)], each part's materials tinted (its faces'
    material slots kept apart). Its attributes (UVs, colors Botaniq's materials read) are kept."""
    bm = bmesh.new()
    mats, off = [], 0
    for me, tint in parts:
        tmp = me.copy()
        n = len(tmp.polygons)
        if n and off:
            mi = np.empty(n, np.int32)
            tmp.polygons.foreach_get("material_index", mi)
            tmp.polygons.foreach_set("material_index", mi + off)
        bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        src = list(me.materials) or [None]
        mats += [tinted(m, tint) if tint else m for m in src]
        off += len(src)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for m in mats:
        out.materials.append(m)
    out.use_fake_user = True
    return out


def tinted(mat, colour, how="COLOR", factor=0.8):
    """A copy of a material with its color turned toward color (#rrggbb; how: a Mix node's blend,
    "COLOR" keeps its light and shade, "SATURATION" with gray grays it): flowers in their bloom
    color, leaves in their fall color, dead wood gray (Fen 261202). The original is untouched."""
    if mat is None or not colour:
        return mat
    name = f"{mat.name} · Ridge {how.lower()} {colour}"
    have = bpy.data.materials.get(name)
    if have is not None:
        return have
    from .ridge_core import slope

    rgb = slope.rgb(colour)
    new = mat.copy()
    new.name = name
    nt = new.node_tree if new.use_nodes else None
    target = None
    if nt is not None:
        out = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial" and n.is_active_output), None)
        surf = out.inputs["Surface"].links[0].from_node if out and out.inputs["Surface"].links else None
        for node in [surf] + list(nt.nodes):
            if node is not None and node.inputs.get("Base Color") is not None:
                target = node.inputs["Base Color"]
                break
    if target is None:  # (no node to colour: its viewport colour, at least)
        new.diffuse_color = (*rgb, 1.0)
        return new
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", how
    mix.inputs[0].default_value = factor
    a, b = mix.inputs[6], mix.inputs[7]  # (the colour sockets A and B)
    if target.links:
        nt.links.new(target.links[0].from_socket, a)
    else:
        a.default_value = target.default_value
    b.default_value = (*rgb, 1.0)
    nt.links.new(mix.outputs[2], target)
    new.diffuse_color = (*rgb, 1.0)
    return new


# ---------- lighter Complex models for the 3D view (0.25, Fen 261204) ----------
# Botaniq's trees are 44,000 to 483,000 triangles each: Site B's 238 plants with a model drew
# 17 million. A lighter copy is made from the model by Blender's Decimate (Collapse), about a
# second a model, once; the 3D view shows it when Lighter Complex models is on, renders the full one.
LIGHT_MIN = 3000  # a model with fewer triangles than this is light already


def _triangles(me) -> int:
    n = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", n)
    return int((n - 2).sum())


def light_mesh(me, keep_percent=15.0):
    """me's lighter copy keeping keep_percent of its triangles (made once, again when me or the
    percent changes), or me itself when it is light already (or the copy can't be made)."""
    if me is None:
        return None
    keep = min(max(float(keep_percent), 1.0), 100.0) / 100.0
    if keep >= 0.999 or _triangles(me) < LIGHT_MIN:
        return me
    name = f"{me.name} [light]"
    mats = "|".join(m.name if m else "" for m in me.materials)
    made = f"{me.get('ridge_model_stamp', '')}|{me.get('ridge_variant_key', '')}"
    key = f"{len(me.vertices)}|{len(me.polygons)}|{made}|{keep:.3f}|{mats}"
    out = bpy.data.meshes.get(name)
    if out is not None and out.get("ridge_light_key") == key:
        return out
    try:
        new = _decimated(me, keep)
    except Exception as e:  # never silently: said; the full model shows
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, f"making {me.name}'s lighter copy")
        return me
    new["ridge_light_key"] = key
    new.use_fake_user = True
    if out is not None:
        out.user_remap(new)
        bpy.data.meshes.remove(out)
    new.name = name
    return new


def _decimated(me, keep: float):
    """A copy of me with keep (0 to 1) of its faces, by a Decimate modifier in a scene of its own."""
    scene = bpy.data.scenes.new("Ridge lighter model")
    obj = bpy.data.objects.new("_ridge_light", me)
    try:
        scene.collection.objects.link(obj)
        mod = obj.modifiers.new("Ridge lighter", "DECIMATE")
        mod.decimate_type, mod.ratio = "COLLAPSE", keep
        layer = scene.view_layers[0]
        layer.update()
        new = bpy.data.meshes.new_from_object(obj.evaluated_get(layer.depsgraph))
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.scenes.remove(scene)
    return new


# ---------- seasons by material (0.25, experimental; Fen 261204) ----------
# "So the leaves falling, bloom colour, etc would be just by making the leaf material transparent?
# ... It could fade by unevenly removing small splotches rather than a straight transparency to
# mimic leaf fall." One mesh per kind all year (the whole model, its leaf, flower and fruit
# materials copied for the kind): each copy hides its part patch by patch, by a blotchy pattern of
# its own for each plant, as far as its amount says (ridge_core.plantlife.amounts), and a leaf
# material turns to the kind's fall colour patch by patch, the patches that turn first falling
# first. A season step sets a few numbers per kind, however many plants there are.
SEASON_LOOK = 2  # the season materials' nodes: made again when older
AMOUNT, TURN, FALL_RGB = "Ridge season: amount", "Ridge season: turned", "Ridge season: fall color"
PATCHES = 7.0  # about this many blotches up a plant's height


def season_name(type_name) -> str:
    return f"{PREFIX}: {type_name} [seasons]"


def season_mesh(t):
    """The kind's one mesh for all seasons (its whole model with season materials), made once
    (again when its model is taken again); None when it has no Complex model."""
    whole = bpy.data.meshes.get(mesh_names(t.Name)[0])
    if whole is None:
        return None
    name = season_name(t.Name)
    key = f"{_stamp(t)}|{SEASON_LOOK}|{len(whole.polygons)}"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_variant_key") == key:
        return me
    co = np.empty(len(whole.vertices) * 3)
    whole.vertices.foreach_get("co", co)
    height = float(co.reshape(-1, 3)[:, 2].max()) if len(co) else 1.0
    new = whole.copy()
    for i, mat in enumerate(list(new.materials)):
        role = role_of(mat)
        if mat is not None and role in ("leaves", "flowers", "fruit"):
            new.materials[i] = season_material(mat, t, role, height)
    new["ridge_variant_key"] = key
    new.use_fake_user = True
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
    new.name = name
    return new


def season_material(mat, t, role, height=1.0):
    """mat's copy for kind t's part (role): shown patch by patch as far as its AMOUNT node says,
    and (leaves) turned to its FALL_RGB node's color patch by patch as far as its TURN node says."""
    name = f"{mat.name} · Ridge season · {t.Name}"
    have = bpy.data.materials.get(name)
    if have is not None and have.get("ridge_season_look") == SEASON_LOOK:
        return have
    new = mat.copy()
    if have is not None:
        have.user_remap(new)
        bpy.data.materials.remove(have)
    new.name = name
    new["ridge_season_look"], new["ridge_season_role"] = SEASON_LOOK, role
    new["ridge_season_rgb"] = [float(c) for c in mat.diffuse_color[:3]]  # (its own colour, for Solid view)
    new.use_nodes = True
    nt = new.node_tree
    N = nt.nodes.new
    out = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial" and n.is_active_output), None)
    if out is None:
        out = N("ShaderNodeOutputMaterial")
    surface = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].links else None

    def math(op, a, b=None):
        m = N("ShaderNodeMath")
        m.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = float(v)
            else:
                nt.links.new(v, m.inputs[i])
        return m.outputs[0]

    amount, turned, rgb = N("ShaderNodeValue"), N("ShaderNodeValue"), N("ShaderNodeRGB")
    amount.name = amount.label = AMOUNT
    turned.name = turned.label = TURN
    rgb.name = rgb.label = FALL_RGB
    amount.outputs[0].default_value, turned.outputs[0].default_value = 1.0, 0.0
    # the blotches: a noise in the plant's own space, shifted by the plant's own random number
    coord, info, noise = N("ShaderNodeTexCoord"), N("ShaderNodeObjectInfo"), N("ShaderNodeTexNoise")
    shift = N("ShaderNodeVectorMath")
    shift.operation = "ADD"
    nt.links.new(coord.outputs["Object"], shift.inputs[0])
    spread = N("ShaderNodeVectorMath")
    spread.operation = "SCALE"
    spread.inputs[0].default_value = (37.0, 91.0, 53.0)
    nt.links.new(info.outputs["Random"], spread.inputs["Scale"])
    nt.links.new(spread.outputs[0], shift.inputs[1])
    nt.links.new(shift.outputs[0], noise.inputs["Vector"])
    noise.inputs["Scale"].default_value = PATCHES / max(float(height), 1e-6)
    noise.inputs["Detail"].default_value = 1.5
    noise.inputs["Roughness"].default_value = 0.5
    spreadout = N("ShaderNodeMapRange")  # (a noise bunches round a half: spread it over 0 to 1)
    spreadout.clamp = True
    spreadout.inputs["From Min"].default_value, spreadout.inputs["From Max"].default_value = 0.28, 0.72
    spreadout.inputs["To Min"].default_value, spreadout.inputs["To Max"].default_value = 0.0, 0.998
    nt.links.new(noise.outputs[0], spreadout.inputs["Value"])
    n = spreadout.outputs[0]
    # shown where its number is above what has gone (1 - amount); turned where it is below what has turned
    shown = math("GREATER_THAN", n, math("SUBTRACT", 0.999, amount.outputs[0]))
    if role == "leaves":
        target = None
        first = surface.node if surface is not None else None
        for node in [first] + list(nt.nodes):
            if node is not None and node.inputs.get("Base Color") is not None:
                target = node.inputs["Base Color"]
                break
        if target is not None:
            is_turned = math("LESS_THAN", n, turned.outputs[0])
            mix = N("ShaderNodeMix")
            mix.data_type, mix.blend_type = "RGBA", "COLOR"
            nt.links.new(math("MULTIPLY", is_turned, 0.85), mix.inputs[0])
            a, b = mix.inputs[6], mix.inputs[7]
            if target.links:
                nt.links.new(target.links[0].from_socket, a)
            else:
                a.default_value = target.default_value
            nt.links.new(rgb.outputs[0], b)
            nt.links.new(mix.outputs[2], target)
    clear, both = N("ShaderNodeBsdfTransparent"), N("ShaderNodeMixShader")
    nt.links.new(shown, both.inputs[0])
    nt.links.new(clear.outputs[0], both.inputs[1])
    if surface is not None:
        nt.links.new(surface, both.inputs[2])
    nt.links.new(both.outputs[0], out.inputs["Surface"])
    for attr, value in (("surface_render_method", "DITHERED"), ("blend_method", "HASHED"),
                        ("use_transparent_shadow", True), ("use_backface_culling", False)):  # fmt: skip
        try:
            setattr(new, attr, value)
        except (AttributeError, TypeError):
            pass
    return new


def _set_node(nt, name, value) -> bool:
    node = nt.nodes.get(name)
    if node is None:
        return False
    sock = node.outputs[0]
    if isinstance(value, (int, float)):
        if abs(sock.default_value - float(value)) < 1e-4:
            return False
        sock.default_value = float(value)
        return True
    if all(abs(a - b) < 1e-4 for a, b in zip(sock.default_value[:3], value)):
        return False
    sock.default_value = (*value, 1.0)
    return True


def set_season(session, t, amounts):
    """Kind t's season set on its season materials (amounts: plantlife.amounts, or None for its
    model as it came: all its leaves, flowers and fruit, nothing turned). Returns (the mesh its
    plants show, the materials their slots are given): its model with its season materials (0.33.1: the
    model shared, the materials its own, on its plants), its wood alone when nothing is on it (lighter to
    draw: hidden leaves are still drawn), or (None, None) when it has no Complex model."""
    from .ridge_core import plantlife, slope

    whole = model_mesh(t)
    if whole is None:
        return None, None
    from . import model_share

    co_h = max(model_share.mesh_height(whole), 1e-6)
    slots = []
    for mat in whole.materials:
        role = role_of(mat)
        slots.append(season_material(mat, t, role, co_h) if mat is not None and role in ("leaves", "flowers", "fruit")
                     else mat)  # fmt: skip
    a = amounts or {"leaves": 1.0, "fall": 0.0, "bloom": 1.0, "fruit": 1.0}
    fall_hex = str(plantlife.value(session.project, t, "FallColour")[0] or "") if session.project is not None else ""
    fall_rgb = slope.rgb(fall_hex) if fall_hex else (0.80, 0.45, 0.10)
    on = 0.0
    for mat in slots:
        role = mat.get("ridge_season_role") if mat is not None else None
        if not role or mat.node_tree is None:
            continue
        amount = a[{"leaves": "leaves", "flowers": "bloom", "fruit": "fruit"}[role]]
        on = max(on, amount)
        _set_node(mat.node_tree, AMOUNT, amount)
        own = tuple(mat.get("ridge_season_rgb") or mat.diffuse_color[:3])
        f = a["fall"] if role == "leaves" else 0.0
        if role == "leaves":
            _set_node(mat.node_tree, TURN, a["fall"])
            _set_node(mat.node_tree, FALL_RGB, fall_rgb)
        # Solid view shows a material's viewport colour only: turned and thinned evenly there
        want = (*[o + (c - o) * f for o, c in zip(own, fall_rgb)], max(amount, 0.0))
        if any(abs(x - y) > 1e-3 for x, y in zip(mat.diffuse_color, want)):
            mat.diffuse_color = want
    if on <= 0.0:
        return model_mesh(t, variant="bare"), None
    return whole, slots


DEAD_STAGES = {1: 0.04, 2: 0.12, 3: 0.30}  # pieces smaller than this share of its height drop off
DEAD_GREY = "#8c8882"


def dead_mesh(t, stage=2):
    """The dead plant made from its wood (Fen 261202: "deteriorate the smaller branches"): its
    separate pieces (Botaniq's maple: 7,708, from the trunk to 16 cm twigs) dropped smallest first,
    by stage (1: recently dead, the twigs; 2: the small branches; 3: a snag), some a little bigger
    too at random so they don't all look alike; the bark grayed."""
    key = _key(t.Name)  # (0.33.1: made once a model)
    whole, wood_name, _l = mesh_names(key)
    wood = bpy.data.meshes.get(variant_name(key, "bare")) or bpy.data.meshes.get(wood_name)
    if wood is None or not len(wood.polygons):
        return wood
    stage = min(max(int(stage), 1), 3)
    name = f"{PREFIX}: {key} [dead{stage}]"
    key = f"{_stamp(t)}|{stage}|{wood.name}|{len(wood.vertices)}"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_variant_key") == key:
        return me
    nv = len(wood.vertices)
    co = np.empty(nv * 3)
    wood.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ev = np.empty(len(wood.edges) * 2, np.int64)
    wood.edges.foreach_get("vertices", ev)
    part = pieces(nv, ev.reshape(-1, 2))
    lo = np.full((part.max() + 1, 3), np.inf)
    hi = np.full((part.max() + 1, 3), -np.inf)
    np.minimum.at(lo, part, co)
    np.maximum.at(hi, part, co)
    size = np.linalg.norm(hi - lo, axis=1)
    height = max(float(co[:, 2].max() - co[:, 2].min()), 1e-6)
    cut = DEAD_STAGES[stage] * height
    rng = np.random.default_rng(sum(map(ord, key)) % (2**32))  # (the same every time, every computer)
    drop = (size < cut) | ((size < 2 * cut) & (rng.random(len(size)) < 0.4))
    drop[part[np.argmin(co[:, 2])]] = False  # (never the trunk)
    gone = drop[part]
    bm = bmesh.new()
    bm.from_mesh(wood)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if gone[v.index]], context="VERTS")
    new = bpy.data.meshes.new(name)
    bm.to_mesh(new)
    bm.free()
    for m in wood.materials:
        new.materials.append(tinted(m, DEAD_GREY, "SATURATION", 0.85))
    new.use_fake_user = True
    new["ridge_variant_key"] = key
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
        new.name = name
    return new


def plan_branches(wood, most: int = 60, share: float = 0.08) -> list:
    """The model's main branches seen from above: each separate piece of its wood at least share of
    its height long, as the straight line along it in plan (its longest way), the biggest first."""
    nv = len(wood.vertices)
    if not nv:
        return []
    co = np.empty(nv * 3)
    wood.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ev = np.empty(len(wood.edges) * 2, np.int64)
    wood.edges.foreach_get("vertices", ev)
    part = pieces(nv, ev.reshape(-1, 2))
    height = max(float(np.ptp(co[:, 2])), 1e-6)
    order = np.argsort(part, kind="stable")
    bounds = np.searchsorted(part[order], np.arange(part.max() + 2))
    out = []
    for k in range(part.max() + 1):
        xyz = co[order[bounds[k] : bounds[k + 1]]]
        if len(xyz) < 3 or np.linalg.norm(np.ptp(xyz, axis=0)) < share * height:
            continue
        xy = xyz[:, :2] - xyz[:, :2].mean(axis=0)
        if np.ptp(xy, axis=0).max() < 0.02 * height:  # (upright: a point in plan)
            continue
        axis = np.linalg.svd(xy, full_matrices=False)[2][0]
        u = xy @ axis
        a, b = xyz[np.argmin(u), :2], xyz[np.argmax(u), :2]
        out.append((float(np.ptp(u)), np.array([a, b])))
    out.sort(key=lambda r: -r[0])
    return [ln for _len, ln in out[:most]]


def pieces(n, edges) -> np.ndarray:
    """Each vertex's piece (connected by edges): its smallest vertex index's label."""
    lab = np.arange(n)
    if not len(edges):
        return lab
    a, b = edges[:, 0], edges[:, 1]
    for _ in range(200):
        before = lab.copy()
        m = np.minimum(lab[a], lab[b])
        np.minimum.at(lab, a, m)
        np.minimum.at(lab, b, m)
        lab = lab[lab]  # (each label to its own label: long branches settle in a few rounds)
        if np.array_equal(lab, before):
            break
    _u, out = np.unique(lab, return_inverse=True)
    return out.reshape(-1)


# ---------- the models kept in the project's folder (0.21, Fen 261202) ----------


def _model_file(session, t):
    from pathlib import Path

    from .ridge_core import team

    if not getattr(session.project, "path", None):
        return None
    safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in t.Name).strip() or "plant"
    return team.folder(Path(session.project.path), team.MODELS, make=False) / f"{safe}.blend"


def save_to_project(session, t) -> str | None:
    """The kind's model (its parts, their materials and pictures, packed) written to the project's
    Plant models folder, so a colleague's Blender has it too."""
    f = _model_file(session, t)
    if f is None:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    names = [*mesh_names(t.Name), part_name(t.Name, "flowers"), part_name(t.Name, "fruit"),
             variant_name(t.Name, "bare"), variant_name(t.Name, "dead")]  # fmt: skip
    meshes = {bpy.data.meshes[n] for n in names if n in bpy.data.meshes}
    for me in meshes:
        for m in me.materials:
            for node in m.node_tree.nodes if m is not None and m.node_tree else ():
                img = getattr(node, "image", None)
                if img is not None and not img.packed_file and img.source == "FILE":
                    try:
                        img.pack()
                    except RuntimeError as e:  # (a picture not found here: the model goes without it)
                        from .ridge_core import log as ridge_log

                        ridge_log.caught(e, f"packing {img.name} with {t.Name}'s model")
    bpy.data.libraries.write(str(f), meshes, fake_user=True, compress=True)
    return str(f)


def load_from_project(session, t) -> bool:
    """A kind's model taken from the project's Plant models folder when this Blender file hasn't it
    (a colleague took it). Returns True when it came."""
    f = _model_file(session, t)
    if f is None or not f.exists() or bpy.data.meshes.get(mesh_names(t.Name)[0]) is not None:
        return False
    from .planting_view import library

    with bpy.data.libraries.load(str(f), link=False) as (src, dst):
        dst.meshes = [n for n in src.meshes if n.startswith(f"{PREFIX}: {t.Name}")]
    lib = library()
    for me in dst.meshes:
        if me is None:
            continue
        me.use_fake_user = True
        obj = bpy.data.objects.get(me.name) or bpy.data.objects.new(me.name, me)
        obj.data = me
        if obj.name not in lib.objects:
            lib.objects.link(obj)
        obj["ridge_kind"] = "plant_library"
    return bpy.data.meshes.get(mesh_names(t.Name)[0]) is not None


def rename(old, new):
    """A kind renamed (the Plant library): its models and images follow."""
    from . import model_share, plant_looks

    model_share.rename(old, new)
    for a, b in zip(mesh_names(old), mesh_names(new), strict=True):
        if a in bpy.data.meshes:
            bpy.data.meshes[a].name = b
        if a in bpy.data.objects:
            bpy.data.objects[a].name = b
    for v in ("bare", "dead", "snow"):
        if variant_name(old, v) in bpy.data.meshes:
            bpy.data.meshes[variant_name(old, v)].name = variant_name(new, v)
    for v in plant_looks.VARIANTS:
        img = bpy.data.images.get(plant_looks.image_name(old, v))
        if img is not None:
            img.name = plant_looks.image_name(new, v)


def use_variant(session, type_guid, objs, variant) -> dict:
    """The selected objects as the kind's model without leaves ("bare") or dead (the Plant
    library, Fen 261130): placed and scaled as its model with leaves was (its base at 0, the
    kind's height), kept whole."""
    from .planting_view import library

    if variant not in ("bare", "dead", "snow"):
        raise ValueError(f"A model is with leaves, bare, dead or with snow, not {variant!r}")
    t = session.project.model.by_guid(type_guid)
    from . import model_share  # (0.33.1: a bare or dead model is its own: its own copy of a shared model)

    model_share.rehome(t.Name)
    model_share.materialise(t.Name)
    whole = bpy.data.meshes.get(mesh_names(t.Name)[0])
    if whole is None:
        raise ValueError("Set its model with leaves first (+ Use selected)")
    parts = _parts(list(objs), bpy.context.evaluated_depsgraph_get())
    if not parts:
        raise ValueError("Nothing to use: the selection has no meshes (or instances of them)")
    wood, wmats = _bucket(parts, False)
    leaves, lmats = _bucket(parts, True)
    nwf = len(wood.faces)
    both = bmesh.new()
    for bm in (wood, leaves):
        tmp = bpy.data.meshes.new("_ridge_tmp")
        bm.to_mesh(tmp)
        both.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        bm.free()
    for f in list(both.faces)[nwf:]:  # (its leaf faces' materials after the wood's)
        f.material_index += len(wmats)
    co = np.array([v.co[:] for v in both.verts], float)
    if not len(co):
        raise ValueError("The selected model has no faces")
    zmin, zmax = co[:, 2].min(), co[:, 2].max()
    low = co[co[:, 2] <= zmin + 0.05 * (zmax - zmin) + 1e-9]
    base = np.array([*low[:, :2].mean(axis=0), zmin])
    wz = np.empty(len(whole.vertices) * 3)
    whole.vertices.foreach_get("co", wz)
    k = float(wz.reshape(-1, 3)[:, 2].max()) / max(zmax - zmin, 1e-9)  # as tall as its model with leaves
    from mathutils import Vector

    name = variant_name(t.Name, variant)
    me = _to_mesh(both, name, wmats + lmats, Vector(base.tolist()), k)
    me["ridge_variant_from"] = ", ".join(sorted(o.name for o in objs))[:120]  # (0.100.0: said in its row)
    lib = library()
    obj = bpy.data.objects.get(name) or bpy.data.objects.new(name, me)
    obj.data = me
    if obj.name not in lib.objects:
        lib.objects.link(obj)
    obj["ridge_kind"] = "plant_library"
    from . import plant_looks

    if variant != "snow":  # (its pictures are of the season's looks; the snowy one is only drawn)
        plant_looks.render_image(session, t, variant)
    return {"faces": len(me.polygons)}


# ---------- snow on the model (0.99.0, Fen 261220) ----------

SNOW_MAT = "Ridge Snow on plants"
SNOW_V = 6  # (how Ridge's snow is made: a model's made by an older Ridge is made again; 6: smaller clumps)
SNOW_ATTR = "ridge_snow"  # (0.102.0) each face's whiteness, 0 to 1: how much snow lies on it
WINTER = " [in winter]"  # a leaf's material in winter: whitened by SNOW_ATTR (not named "snow": role_of)
SNOW_WHITE = (0.93, 0.95, 0.99, 1.0)


def in_winter(mat):
    """mat (a leaf's, a flower's) with the snow on it (0.102.0): its color mixed towards white by the face's
    SNOW_ATTR, in every Principled BSDF it has, its cut-out (alpha) as it was, so the snow is only where the leaf
    is. Made once a material. A material with no Principled BSDF is lightened in the viewport only (said in the
    log)."""
    name = mat.name + WINTER
    got = bpy.data.materials.get(name)
    if got is not None and got.get("ridge_winter_v") == SNOW_V:
        return got
    new = mat.copy()
    if got is not None:
        got.user_remap(new)
        bpy.data.materials.remove(got)
    new.name = name
    new["ridge_winter_v"] = SNOW_V
    r, g, b, a = new.diffuse_color
    w = SNOW_WHITE
    new.diffuse_color = (r * 0.4 + 0.6 * w[0], g * 0.4 + 0.6 * w[1], b * 0.4 + 0.6 * w[2], a)
    nt = new.node_tree
    found = 0
    for tree in _trees_of(nt):
        for node in [n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"]:
            sock = node.inputs.get("Base Color")
            if sock is None:
                continue
            attr = tree.nodes.new("ShaderNodeAttribute")
            attr.attribute_type = "GEOMETRY"
            attr.attribute_name = SNOW_ATTR
            mix = tree.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MIX"
            mix.inputs[7].default_value = SNOW_WHITE  # (B)
            if sock.is_linked:
                tree.links.new(sock.links[0].from_socket, mix.inputs[6])  # (A: the leaf's own color)
            else:
                mix.inputs[6].default_value = tuple(sock.default_value)
            tree.links.new(attr.outputs["Fac"], mix.inputs[0])
            tree.links.new(mix.outputs[2], sock)
            found += 1
    if not found:
        from .ridge_core import log as ridge_log

        ridge_log.note(f"{mat.name}: no Principled BSDF, so its snow shows in the viewport's colors only", "INFO")
    return new


def _trees_of(nt):
    """A winter material's node tree and the groups inside it (Botaniq's leaves are drawn in a group), each group
    a winter copy of its own (a group is shared: whitening the summer one would whiten the summer leaves)."""
    out, todo = [], [nt] if nt is not None else []
    while todo:
        t = todo.pop()
        out.append(t)
        for n in t.nodes:
            g = getattr(n, "node_tree", None)
            if g is None or n.bl_idname != "ShaderNodeGroup":
                continue
            if not g.name.endswith(WINTER):
                copy = bpy.data.node_groups.get(g.name + WINTER)
                if copy is None or copy.get("ridge_winter_v") != SNOW_V:
                    if copy is not None:
                        bpy.data.node_groups.remove(copy)
                    copy = g.copy()
                    copy.name = g.name + WINTER
                    copy["ridge_winter_v"] = SNOW_V
                    todo.append(copy)
                n.node_tree = copy
    return out


def snow_material():
    """The plants' snow: white, a little light passing in (as Botaniq's snow is)."""
    mat = bpy.data.materials.get(SNOW_MAT)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(SNOW_MAT)
    mat.diffuse_color = (0.93, 0.95, 0.99, 1.0)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF") if nt is not None else None
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.93, 0.95, 0.99, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        for name in ("Subsurface Weight", "Subsurface"):
            if name in bsdf.inputs:
                bsdf.inputs[name].default_value = 0.25
                break
    return mat


def winter_partner_for(objs) -> str:
    """The name of Botaniq's winter model for the selected summer one, when it is in this file ("" if none)."""
    from .ridge_core import plantsnow

    names = [o.name for o in bpy.data.objects]
    for o in objs:
        for cand in (o.name, getattr(getattr(o, "instance_collection", None), "name", "")):
            got = plantsnow.winter_partner(cand, names)
            if got:
                return got
    return ""


def snowy(t, me, variant="", ridge=True):
    """The plant's model with snow on it: its own (Botaniq's for winter, set in the Plant library or found when its
    model was set), else me with Ridge's lumps (made once a model: plantsnow.lumps). A dead plant's stays as it is."""
    if me is None or t is None or str(variant or "").startswith("dead"):
        return me
    own = bpy.data.meshes.get(variant_name(_key(t.Name), "snow"))
    if own is not None:
        return own
    return lumped(me) if ridge else me


def lumped(me):
    """me with Ridge's snow on it, made once (again when me changes)."""
    from .ridge_core import plantsnow

    name = f"{me.name} [snow]"
    stamp = f"{len(me.vertices)}|{len(me.polygons)}|{me.get('ridge_model_stamp', '')}|v{SNOW_V}"
    got = bpy.data.meshes.get(name)
    if got is not None and got.get("ridge_snow_key") == stamp:
        return got
    me.calc_loop_triangles()
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    tri = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    mi = np.empty(len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("material_index", mi)
    # 0.100.0: by part (lumps on leaves, a coat on the wood), so a bare tree's snow is on its branches
    by_slot = np.array([role_of(m) for m in me.materials] or ["wood"], dtype=object)
    roles = by_slot[np.clip(mi, 0, len(by_slot) - 1)]
    # 0.102.0 (Fen 261220: "it should drop from above, and sit on any exposed branches"): each face's exposure to the
    # falling snow; the leaves whitened by it in their own materials (no lumps), a coat on the exposed wood
    lv, lt, white = plantsnow.snow_cover(co.reshape(-1, 3), tri.reshape(-1, 3), roles)
    new = me.copy()
    if len(new.polygons):
        poly = np.empty(len(me.loop_triangles), np.int32)
        me.loop_triangles.foreach_get("polygon_index", poly)
        per = np.zeros(len(me.polygons), np.float32)
        np.maximum.at(per, poly, white.astype(np.float32))
        att = new.attributes.get(SNOW_ATTR) or new.attributes.new(SNOW_ATTR, "FLOAT", "FACE")
        att.data.foreach_set("value", per)
        for k, m in enumerate(new.materials):
            if m is not None and role_of(m) in ("leaves", "flowers", "fruit"):
                new.materials[k] = in_winter(m)
    mat = snow_material()
    new.materials.append(mat)
    slot = len(new.materials) - 1
    if len(lt):
        bm = bmesh.new()
        bm.from_mesh(new)
        vs = [bm.verts.new(tuple(p)) for p in lv.tolist()]
        for a, b, c in lt.tolist():
            try:
                f = bm.faces.new((vs[a], vs[b], vs[c]))
                f.material_index = slot
                f.smooth = True
            except ValueError:  # (a face already there: none in practice)
                pass
        bm.to_mesh(new)
        bm.free()
    new["ridge_snow_key"] = stamp
    if got is not None:
        got.user_remap(new)
        bpy.data.meshes.remove(got)
    new.name = name
    return new


# ---------- a library of models (0.18.6, Fen 261130: "a model pulldown ... default Botaniq") ----------

_LIB_CACHE = {}


def chosen_folder() -> str:
    """The folder set in Planting's Advanced (a preference of Ridge for Blender), or ""."""
    addon = bpy.context.preferences.addons.get(__package__)
    return getattr(getattr(addon, "preferences", None), "model_library", "") if addon is not None else ""


def library_folder():
    """The plant model library's folder: the one set in Planting's Advanced, else Botaniq's
    (its .blend files of models), else None."""
    from pathlib import Path

    chosen = chosen_folder()
    if chosen:
        p = Path(bpy.path.abspath(chosen))
        return p if p.is_dir() else None
    for base in bpy.utils.script_paths(subdir="addons") + [bpy.utils.user_resource("EXTENSIONS")]:
        root = Path(base)
        if not root.is_dir():
            continue
        for d in root.rglob("botaniq*"):
            if d.is_dir() and any(d.rglob("*.blend")):
                return d
    return None


def library_models(folder=None) -> list:
    """[(path, model name)] of the library's .blend files (a model a file: Botaniq's way), sorted."""
    from pathlib import Path

    folder = Path(folder) if folder else library_folder()
    if folder is None:
        return []
    key = (str(folder), folder.stat().st_mtime if folder.exists() else 0)
    if key not in _LIB_CACHE:
        files = sorted(folder.rglob("*.blend"), key=lambda f: f.stem.lower())
        _LIB_CACHE.clear()
        _LIB_CACHE[key] = [(str(f), f.stem) for f in files if not f.name.startswith(".")]
    return _LIB_CACHE[key]


def append_model(path):
    """The model in a library file brought in for a moment: an instance of its collection (or
    its objects), linked to the scene; returns (the objects to use, a function taking them away)."""
    from pathlib import Path

    stem = Path(path).stem
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        cols = [c for c in src.collections if c == stem] or list(src.collections[:1])
        if cols:
            dst.collections = cols
        else:
            dst.objects = list(src.objects)
    scene = bpy.context.scene
    made = []
    if cols and dst.collections and dst.collections[0] is not None:
        col = dst.collections[0]
        inst = bpy.data.objects.new(f"_ridge_library_{stem}", None)
        inst.instance_type, inst.instance_collection = "COLLECTION", col
        scene.collection.objects.link(inst)
        made, objs = [inst], [inst]
    else:
        objs = [o for o in dst.objects if o is not None]
        for o in objs:
            scene.collection.objects.link(o)
        made = list(objs)
    bpy.context.view_layer.update()

    def done():
        for o in made:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)

    return objs, done
