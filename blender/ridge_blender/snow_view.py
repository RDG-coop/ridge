"""Snow in Blender (0.95.0, Fen 261218): the snow on the season's day as a white surface over the ground, deeper in
the drifts, nothing on the hardscape (cleared), banks of what was cleared beside it or on the pile areas. In the
"Snow" folder of Terrain.

Display only: from session.water.snow_drawing, drawn again when the season, Show snow or the snow's settings change;
never edited here."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
SNOW = "snow"
FOLDER = ("snow", "Snow")
LOOK = ("Ridge Snow", (0.94, 0.96, 1.0, 1.0))
_PENDING = [False]


def objects() -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == SNOW]


def clear() -> None:
    for o in objects():
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)


def build(session) -> list:
    """The snow drawn as it is now; the old drawing gone. Returns the objects."""
    from . import view
    from .display import _material

    clear()
    if session.project is None:
        return []
    try:
        cover(session)  # (0.97.0: on the roofs and the trees too)
    except Exception as e:  # never silently: the ground's snow is drawn all the same
        from .ridge_core import log

        log.caught(e, "the snow on roofs and trees")
    got = session.water.snow_drawing()
    if got is None:
        made = _roofs_drawn(session)
        _recut(session)  # (the cut's copy of the snow taken away too)
        return made
    verts, tris = got
    parent = view.collection("group:terrain")
    if parent is None:
        return []
    col = view.sub_collection(*FOLDER, parent)
    sc, oh = session.scale, session.project.origin[2]
    v = ((np.asarray(verts, float) + (0.0, 0.0, oh)) * sc).astype(np.float32)
    me = bpy.data.meshes.new("Snow")
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.ravel())
    n = len(tris)  # (0.98.0: a closed solid, so a cut shows the snow's face)
    me.loops.add(n * 3)
    me.loops.foreach_set("vertex_index", np.asarray(tris, np.int32).ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, dtype=np.int32))
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(n, bool))
    from . import textures_view  # (0.95.0: the Snow texture when it is in the library, else plain white)

    me.materials.append(textures_view.material(session, "snow") or _material(*LOOK[:1], colour=LOOK[1]))
    obj = bpy.data.objects.new("Snow", me)
    obj[KIND] = SNOW
    obj.hide_select = True  # (display only: a click goes through to the ground)
    view.link_only_to(obj, col)
    made = [obj, *_roofs_drawn(session)]
    _recut(session)
    return made


def _roofs_drawn(session) -> list:
    from . import textures_view
    from .display import _material

    try:
        mat = textures_view.material(session, "snow") or _material(*LOOK[:1], colour=LOOK[1])
        got = roofs(session, mat)
    except Exception as e:  # never silently: the ground's snow is drawn all the same
        from .ridge_core import log

        log.caught(e, "the snow on the roofs")
        return []
    return [got] if got is not None else []


def _recut(session) -> None:
    from . import stage

    stage.redrawn(session)


def soon(session) -> None:
    """Drawn again once the season slider rests (its sliding redraws the plants at once; the snow takes longer)."""
    if _PENDING[0]:
        return
    _PENDING[0] = True

    def go():
        _PENDING[0] = False
        try:
            build(session)
        except Exception as e:  # never silently
            from .ridge_core import log

            log.caught(e, "drawing the snow")
        return None

    bpy.app.timers.register(go, first_interval=0.4)


# 0.97.0 (Fen 261219: "We'd talked about snow piling on trees and homes and things, not just the terrain. Is that
# possible simply?"): the snow on everything that faces up, drawn by the materials: each plant's and each building's
# material whitened where its surface faces the sky (a roof, a branch's top, an evergreen's crown), as much as the
# snow lying on open ground that day (full cover from COVER_FULL_IN), nothing in summer. One shared amount: the season
# moves it, no material is made again.

COVER = "Ridge Snow Cover"
COVER_FULL_IN = 3.0
COVER_TAG = "ridge_snow_cover"
# (0.98.0: white from a fifth of the way up, so a branch's top and an evergreen's sloping needles hold some)
FACES_UP = (0.2, 0.6)


def _cover_group():
    """The shared node group: how much snow a surface holds (its normal's upward part, times the day's amount)."""
    ng = bpy.data.node_groups.get(COVER)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(COVER, "ShaderNodeTree")
    ng.interface.new_socket("Factor", in_out="OUTPUT", socket_type="NodeSocketFloat")
    n, lk = ng.nodes, ng.links.new
    geo = n.new("ShaderNodeNewGeometry")
    up = n.new("ShaderNodeSeparateXYZ")
    lk(geo.outputs["Normal"], up.inputs[0])
    faces = n.new("ShaderNodeMapRange")
    faces.name = "faces"
    faces.interpolation_type = "SMOOTHSTEP"
    faces.inputs["From Min"].default_value, faces.inputs["From Max"].default_value = FACES_UP
    lk(up.outputs["Z"], faces.inputs["Value"])
    amount = n.new("ShaderNodeValue")
    amount.name = amount.label = "amount"
    amount.outputs[0].default_value = 0.0
    times = n.new("ShaderNodeMath")
    times.operation = "MULTIPLY"
    lk(faces.outputs["Result"], times.inputs[0])
    lk(amount.outputs[0], times.inputs[1])
    out = n.new("NodeGroupOutput")
    lk(times.outputs["Value"], out.inputs["Factor"])
    _open_to_sky(ng)
    return ng


def _open_to_sky(ng) -> None:
    """(0.105.14) The group's factor times what is open to the sky: a building's faces under its roof (the
    attribute INDOORS, 1 there) hold none. A mesh without the attribute (a plant) reads 0: all of it open. Added
    once to a group made before."""
    n, lk = ng.nodes, ng.links.new
    if n.get("indoors") is not None:
        return
    out = next((x for x in n if x.type == "GROUP_OUTPUT"), None)
    if out is None or not out.inputs["Factor"].is_linked:
        return
    was = out.inputs["Factor"].links[0].from_socket
    att = n.new("ShaderNodeAttribute")
    att.name = att.label = "indoors"
    att.attribute_type = "GEOMETRY"
    att.attribute_name = "ridge_indoors"
    outside = n.new("ShaderNodeMath")
    outside.operation = "SUBTRACT"
    outside.inputs[0].default_value = 1.0
    lk(att.outputs["Fac"], outside.inputs[1])
    both = n.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    lk(was, both.inputs[0])
    lk(outside.outputs["Value"], both.inputs[1])
    lk(both.outputs["Value"], out.inputs["Factor"])


COLOUR_OF = {"BSDF_PRINCIPLED": "Base Color", "BSDF_DIFFUSE": "Color", "BSDF_TRANSLUCENT": "Color"}


def _principled(nt, seen=None):
    """(node tree, the color input) a material's color comes from: its Principled BSDF (or a Diffuse or Translucent
    one, as leaves often have), its own or inside its node groups (0.98.0: plant materials often keep theirs in a
    group)."""
    seen = seen if seen is not None else set()
    if nt is None or nt.name in seen:
        return None
    seen.add(nt.name)
    for kind in COLOUR_OF:
        node = next((x for x in nt.nodes if x.type == kind), None)
        if node is not None:
            return nt, node.inputs[COLOUR_OF[kind]]
    for x in nt.nodes:
        if x.type == "GROUP" and x.node_tree is not None:
            got = _principled(x.node_tree, seen)
            if got is not None:
                return got
    return None


def _snowed(mat, ng) -> bool:
    """The material's base color whitened by the group's factor (once a material). False: no Principled BSDF.

    0.98.0 (Fen 261220: "I dont see any snow piling on roofs or tree"): Blender 5's materials have their nodes
    whatever the old use_nodes says (it read False, and every material was passed by); a material with no node tree
    at all is given one, its color kept."""
    if mat is None or mat.get(COVER_TAG):
        return bool(mat is not None and mat.get(COVER_TAG))
    if getattr(mat, "node_tree", None) is None:
        colour = tuple(mat.diffuse_color)
        mat.use_nodes = True
        b = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree is not None else None
        if b is not None:
            b.inputs["Base Color"].default_value = colour
    got = _principled(getattr(mat, "node_tree", None))
    if got is None:
        return False
    nt, base = got
    if nt.get(COVER_TAG):  # (a group shared by several materials: once)
        mat[COVER_TAG] = True
        return True
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.name = mix.label = "Ridge snow"
    mix.inputs["B"].default_value = LOOK[1]
    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.name = "Ridge snow cover"
    nt.links.new(grp.outputs["Factor"], mix.inputs["Factor"])
    if base.is_linked:
        nt.links.new(base.links[0].from_socket, mix.inputs["A"])
    else:
        mix.inputs["A"].default_value = tuple(base.default_value)
    nt.links.new(mix.outputs["Result"], base)
    mat[COVER_TAG] = True
    if nt is not mat.node_tree:
        nt[COVER_TAG] = True
    return True


def _covered_objects() -> list:
    return [o for o in bpy.data.objects if o.type == "MESH" and (o.get("ridge_building") or o.get(KIND) in (
        "plant", "plant_library"))]  # fmt: skip


def cover(session) -> float:
    """The snow on the plants and buildings for the season's day. Returns the amount (0 to 1)."""
    from .ridge_core import snow

    on = session.project is not None and snow.settings(session.project)["On"]
    amount = 0.0
    if on:
        day = int(getattr(getattr(session, "timeline", None), "season_day", 1) or 1)
        depth_in = snow.depth_in(session.project, day)
        amount = float(min(max(depth_in / COVER_FULL_IN, 0.0), 1.0))
    ng = bpy.data.node_groups.get(COVER)
    if ng is None and amount <= 0:
        return 0.0  # (no snow, and none ever drawn: nothing to touch)
    ng = ng or _cover_group()
    _open_to_sky(ng)  # (a group made before 0.105.14)
    if amount > 0:
        try:
            indoors(session)
        except Exception as e:  # never silently: the snow as before, indoors too
            from .ridge_core import log

            log.caught(e, "marking what of the buildings is under a roof, for the snow")
        seen = set()
        for o in _covered_objects():
            for slot in o.material_slots:
                m = slot.material
                if m is not None and m.name not in seen:
                    seen.add(m.name)
                    _snowed(m, ng)
    node = ng.nodes.get("amount")
    if node is not None and abs(node.outputs[0].default_value - amount) > 1e-6:
        node.outputs[0].default_value = amount
    faces = ng.nodes.get("faces") or next((x for x in ng.nodes if x.type == "MAP_RANGE"), None)
    if faces is not None and faces.inputs["From Min"].default_value != FACES_UP[0]:  # (a group made by 0.97)
        faces.inputs["From Min"].default_value, faces.inputs["From Max"].default_value = FACES_UP
    return amount


def _buildings_whole() -> list:
    """Each building shown, whole: [(its points in the world (n, 3), its triangles (m, 3), [(object, where its
    triangles start, how many)])], its openings left out."""
    groups = {}
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.get("ridge_building") or o.hide_viewport or not o.visible_get():
            continue
        if o.get("ridge_part") == "opening":
            continue
        groups.setdefault(str(o.get("ridge_building")), []).append(o)
    out = []
    for objs in groups.values():
        vs, ts, parts, nv, nt = [], [], [], 0, 0
        for o in objs:
            me = o.data
            me.calc_loop_triangles()
            n = len(me.loop_triangles)
            if not n:
                continue
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            m = np.array(o.matrix_world)
            vs.append((np.column_stack([co.reshape(-1, 3), np.ones(len(me.vertices))]) @ m.T)[:, :3])
            tri = np.empty(n * 3, np.int32)
            me.loop_triangles.foreach_get("vertices", tri)
            ts.append(tri.reshape(-1, 3) + nv)
            parts.append((o, nt, n))
            nv += len(me.vertices)
            nt += n
        if ts:
            out.append((np.vstack(vs), np.vstack(ts), parts))
    return out


INDOORS = "ridge_indoors"  # (0.105.14) each face of a building: 1 under its roof, 0 open to the sky
_INDOORS_DONE: dict = {}  # mesh name -> what it was worked out from


def indoors(session) -> int:
    """Each building's faces marked open to the sky or not (0.105.14, Fen 261222: "the interior of the buildings has
    snow in it"), for the materials' snow (`_cover_group` whitens only what is open). Worked out once a building as
    it stands (again when a part changes or moves). Returns how many meshes were marked."""
    from .ridge_core import roofsnow, snow

    ft = snow._ft(session.project) * session.scale
    done = 0
    for world, tri, parts in _buildings_whole():
        key = tuple((o.data.name, len(o.data.vertices), len(o.data.polygons),
                     tuple(np.round(np.array(o.matrix_world).ravel(), 4))) for o, _a, _n in parts)  # fmt: skip
        if all(_INDOORS_DONE.get(o.data.name) == key and INDOORS in o.data.attributes for o, _a, _n in parts):
            continue
        open_ = roofsnow.sky(world, tri, ft)
        for o, a, n in parts:
            me = o.data
            poly = np.empty(n, np.int32)
            me.loop_triangles.foreach_get("polygon_index", poly)
            under = np.ones(len(me.polygons), np.float32)
            under[poly[open_[a : a + n]]] = 0.0  # (a face with any triangle open to the sky is open)
            att = me.attributes.get(INDOORS) or me.attributes.new(INDOORS, "FLOAT", "FACE")
            att.data.foreach_set("value", under)
            _INDOORS_DONE[me.name] = key
            done += 1
    return done


ROOFS = "Snow on roofs"


def roofs(session, material):
    """0.98.0 (Fen 261220: "I dont see any snow piling on roofs"); 0.99.0 ("it should taper at the edges, like a lump
    rather than like a straight line"; "snow is also piling on top of window sills in an odd way"): the snow lying on
    each building's roofs, as deep as on open ground that day, less on steeper roofs (none past snow.SLIDE_DEG),
    rounding down to nothing at a roof's edges, none on ledges narrower than ROOF_LEAST_FT (sills, trim). A closed
    solid, cut by the section like the rest. Returns the object, or None when there is none."""
    from . import view
    from .ridge_core import roofsnow, snow

    if session.project is None or not snow.settings(session.project)["On"]:
        return None
    day = int(getattr(getattr(session, "timeline", None), "season_day", 1) or 1)
    d = snow.depth_on(session.project, day) * session.scale
    if d <= 0:
        return None
    ft = snow._ft(session.project) * session.scale  # (a foot in Blender's units)
    verts_all, tris_all = [], []
    base = 0
    # (0.105.14, Fen 261222: "the interior of the buildings has snow in it in section"): each building whole, all its
    # parts together, so a floor, a counter or a table under its roof holds none (they were each taken alone)
    for world, tri, _parts in _buildings_whole():
        sv, st = roofsnow.layer(world, tri, d, ft, snow.SLIDE_DEG)
        if not len(st):
            continue
        verts_all.append(sv)
        tris_all.append(st + base)
        base += len(sv)
    if not verts_all:
        return None
    verts, tris = np.vstack(verts_all), np.vstack(tris_all)
    me = bpy.data.meshes.new(ROOFS)
    me.from_pydata(verts.tolist(), [], tris.tolist())
    me.update()
    me.materials.append(material)
    obj = bpy.data.objects.new(ROOFS, me)
    obj[KIND] = SNOW
    obj.hide_select = True
    parent = view.collection("group:terrain")
    if parent is not None:
        view.link_only_to(obj, view.sub_collection(*FOLDER, parent))
    else:
        bpy.context.scene.collection.objects.link(obj)
    return obj
