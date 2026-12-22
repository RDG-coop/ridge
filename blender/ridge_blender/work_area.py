"""The work area in Blender (0.43, Fen 261209: "Work area ... under the General tab, below section views, with a
toggle"; ridge_core.workarea): drawn only through ``stage.update`` (one step, ``apply``), never on its own.

* The outline is two objects of Ridge's own in Terrain > Work area: its fill (triangles, hidden: what the modifier
  looks down onto) and its edge (lines, shown).
* Every terrain, line, cloud and context object gets one geometry-nodes modifier, the first of its stack: a ray
  straight down from far above each point; a point whose ray misses the fill is left out of the view. Nothing in
  the mesh, the IFC or the design is changed; switched off (or cleared), the modifiers are taken away.
* Plants and objects are shown or hidden whole, by where each stands (as the section cut does).
"""

from __future__ import annotations

import bpy

from . import ridge_log

GROUP = "Ridge work area"  # the modifier, and its node group
FILL = "work_area_fill"  # ridge_kind of the outline's fill (hidden)
EDGE = "work_area_edge"  # ridge_kind of its edge (hidden since 0.58.0: it lay at height 0, seen through the ground)
OFF = "ridge_work_area_off"  # on a plant or object the work area hid
KEY = "ridge_work_area_key"
HIGH = 1.0e6  # (rays start this far above a point, in its object's own units)
WHOLE = ("plant", "object")  # shown or hidden whole, by where each stands
OUTLINE = "work_area_outline"  # 0.79.0: a drawn work area's rectangle, to reshape (its id on it, AREA)
AREA = "ridge_work_area_id"
NOT_CLIPPED = (
    FILL, EDGE, OUTLINE, "plant_library", "view_eye", "section", "section_camera", "rail_preview", "stations"
)  # fmt: skip
CLIPPED_TYPES = ("MESH", "CURVE", "CURVES", "POINTCLOUD")


def _objects(kind):
    return [o for o in bpy.data.objects if o.get("ridge_kind") == kind]


def _outline_objects(session, geom):
    """The fill and the edge as the project has the outline now (made again only when it changed)."""
    import numpy as np

    from . import view
    from .ridge_core import workarea

    key = geom.wkt[:64] + f"|{len(geom.wkt)}|{geom.area:.4f}|{session.scale:.9g}"
    fill = next(iter(_objects(FILL)), None)
    edge = next(iter(_objects(EDGE)), None)
    parent = view.collection("group:terrain")
    col = view.sub_collection("work_area", "Work area", parent) if parent is not None else None
    if fill is not None and edge is not None and fill.get(KEY) == key and edge.get(KEY) == key:
        return fill, edge
    sc = session.scale
    v, tri = workarea.triangles(geom)
    me = bpy.data.meshes.new("Work area fill")
    me.from_pydata([(float(x) * sc, float(y) * sc, 0.0) for x, y in v], [], [tuple(int(i) for i in f) for f in tri])
    verts, edges = [], []
    for r in workarea.rings(geom):
        r = np.asarray(r)[:-1]
        k = len(verts)
        verts.extend((float(x) * sc, float(y) * sc, 0.0) for x, y in r)
        edges.extend((k + i, k + (i + 1) % len(r)) for i in range(len(r)))
    me2 = bpy.data.meshes.new("Work area")
    me2.from_pydata(verts, edges, [])
    for obj, data, kind, name in ((fill, me, FILL, "Work area fill"), (edge, me2, EDGE, "Work area")):
        if obj is None:
            obj = bpy.data.objects.new(name, data)
        else:
            was, obj.data = obj.data, data
            if was is not None and was.users == 0:
                bpy.data.meshes.remove(was)
        obj["ridge_kind"], obj[KEY] = kind, key
        if col is not None and col.objects.get(obj.name) is None:
            view.link_only_to(obj, col)
        if kind == FILL:
            fill = obj
        else:
            edge = obj
    fill.hide_render = True
    fill.display_type = "WIRE"
    edge.hide_render = True
    edge.color = (0.95, 0.55, 0.1, 1.0)
    # 0.58.0 (Fen 261213: "the work area shape is down at the XY plane and always shows through the terrain, would
    # prefer these 2D items down on the XY plan to be not visible"): the edge kept (it is the outline's own lines),
    # never shown; the terrain's cut edge shows where the work area is
    edge.show_in_front = False
    if not edge.hide_viewport:
        edge.hide_viewport = True
    if not fill.hide_viewport:
        fill.hide_viewport = True  # (looked down onto by the modifier, never shown; still read by it)
    return fill, edge


def node_group(fill):
    """The modifier's node group: a point is kept where a ray straight down from far above it meets the fill."""
    ng = bpy.data.node_groups.get(GROUP)
    if ng is not None and ng.get("ridge_version") != 1:
        bpy.data.node_groups.remove(ng)
        ng = None
    if ng is not None:
        info = ng.nodes["Fill"]
        if info.inputs["Object"].default_value is not fill:
            info.inputs["Object"].default_value = fill
        return ng
    ng = bpy.data.node_groups.new(GROUP, "GeometryNodeTree")
    ng["ridge_version"] = 1
    face = ng.interface
    face.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    face.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, lk = ng.nodes, ng.links.new
    gin, gout = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    info = n.new("GeometryNodeObjectInfo")
    info.name = "Fill"
    info.transform_space = "RELATIVE"  # (the fill as each object sees it, wherever that object stands)
    info.inputs["Object"].default_value = fill
    pos = n.new("GeometryNodeInputPosition")
    sep = n.new("ShaderNodeSeparateXYZ")
    lk(pos.outputs["Position"], sep.inputs[0])
    up = n.new("ShaderNodeCombineXYZ")  # far above the point
    lk(sep.outputs["X"], up.inputs["X"])
    lk(sep.outputs["Y"], up.inputs["Y"])
    up.inputs["Z"].default_value = HIGH
    ray = n.new("GeometryNodeRaycast")
    lk(info.outputs["Geometry"], ray.inputs["Target Geometry"])
    lk(up.outputs["Vector"], ray.inputs["Source Position"])
    ray.inputs["Ray Direction"].default_value = (0.0, 0.0, -1.0)
    ray.inputs["Ray Length"].default_value = 2.0 * HIGH + 1.0e6
    miss = n.new("FunctionNodeBooleanMath")
    miss.operation = "NOT"
    lk(ray.outputs["Is Hit"], miss.inputs[0])
    away = n.new("GeometryNodeDeleteGeometry")
    away.domain = "POINT"
    lk(gin.outputs[0], away.inputs["Geometry"])
    lk(miss.outputs[0], away.inputs["Selection"])
    lk(away.outputs[0], gout.inputs[0])
    return ng


def _clipped(o) -> bool:
    """Whether the modifier clips it: points, clouds and context. 0.44 (Fen 261210: "work area also messes up the
    geometry of the sides ... a clean cut with soils just like the sections"): the terrain, hardscape and soil meshes
    are cut by the section's solid cut (section_solid, the work area's pieces as its blocks), and the lines of the
    linework hub cut to those blocks, so none of them is clipped here."""
    from . import section_view

    kind = str(o.get("ridge_kind") or "")
    if o.type not in CLIPPED_TYPES or not kind or kind in WHOLE:
        return False
    if kind.startswith("section_cut_copy") or section_view._cuttable(o) or o.get("ridge_line_kind"):
        return False
    return not kind.startswith(NOT_CLIPPED)


def _first(o, mod) -> None:
    """The work area's modifier first in the stack (before the lines' look and the section's cut)."""
    i = list(o.modifiers).index(mod)
    if i:
        try:
            o.modifiers.move(i, 0)
        except Exception as e:  # noqa: BLE001 (an older Blender: left where it is, still works)
            ridge_log.caught(e, "putting the work area's modifier first")


def take_away() -> int:
    """Every trace of the work area out of the view: the modifiers, the outline, plants shown again."""
    n = 0
    for o in bpy.data.objects:
        mod = o.modifiers.get(GROUP) if hasattr(o, "modifiers") else None
        if mod is not None:
            o.modifiers.remove(mod)
            n += 1
        if o.get(OFF):
            o.hide_viewport = o.hide_render = False
            del o[OFF]
    for kind in (FILL, EDGE):
        for o in _objects(kind):
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data is not None and data.users == 0:
                bpy.data.meshes.remove(data)
    return n


def apply(session) -> int:
    """The stage's step: the work area as the project and the switch have it now. Returns how many objects
    it clips (0: none, or off)."""
    import numpy as np

    from .ridge_core import workarea

    on = bool(getattr(bpy.context.scene, "ridge_work_area_on", False))
    geom = workarea.outline(session.project) if on else None
    if geom is None:
        take_away()
        return 0
    fill, _edge = _outline_objects(session, geom)
    ng = node_group(fill)
    n = 0
    sc = session.scale
    for o in bpy.data.objects:
        kind = str(o.get("ridge_kind") or "")
        if kind in WHOLE:
            x, y = o.matrix_world.translation.x / sc, o.matrix_world.translation.y / sc
            out = not bool(workarea.inside(session.project, np.array([[x, y]]))[0])
            if out and not o.hide_viewport:
                o.hide_viewport = o.hide_render = True
                o[OFF] = True
            elif not out and o.get(OFF):
                o.hide_viewport = o.hide_render = False
                del o[OFF]
            continue
        if not _clipped(o):
            mod = o.modifiers.get(GROUP) if hasattr(o, "modifiers") else None
            if mod is not None:  # (one from before 0.44, on what the solid cut now cuts)
                o.modifiers.remove(mod)
            continue
        mod = o.modifiers.get(GROUP)
        if mod is None:
            mod = o.modifiers.new(GROUP, "NODES")
        if mod.node_group is not ng:
            mod.node_group = ng
        _first(o, mod)
        n += 1
    return n


def set_from_selected(session, objs) -> str:
    """The work area from the selected objects' outlines in plan (faces, or closed lines). Returns what to say."""
    geom, name = outline_of(session, objs)
    return session.workareas.set_work_area(geom, name)


def outline_of(session, objs) -> tuple:
    """The selected objects' outlines in plan (faces, or closed lines), local: (shape, a name). Raises ValueError in
    plain words (0.71.0: Plans' From what is selected too)."""
    import numpy as np
    import shapely

    sc = session.scale
    parts = []
    if bpy.context.mode != "OBJECT":  # (0.43.1: still in Edit Mode after drawing: its edits written first)
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in objs:
        if o.get("ridge_kind") in (FILL, EDGE):
            continue
        dg = bpy.context.evaluated_depsgraph_get()
        ev = o.evaluated_get(dg)
        try:
            me = ev.to_mesh()
        except Exception as e:  # noqa: BLE001 (not a shape: said below)
            ridge_log.caught(e, f"reading {o.name} as a work area")
            continue
        try:
            mw = o.matrix_world
            co = np.array([(mw @ v.co)[:2] for v in me.vertices], float) / sc
            polys = [shapely.Polygon(co[list(p.vertices)]) for p in me.polygons if len(p.vertices) >= 3]
            if polys:
                parts.append(shapely.union_all([shapely.make_valid(p) for p in polys]))
            elif len(me.edges):
                lines = [shapely.LineString(co[list(e.vertices)]) for e in me.edges]
                parts.append(shapely.MultiLineString(lines))
        finally:
            ev.to_mesh_clear()
    if not parts:
        raise ValueError("Select a closed shape first (a mesh or curve: the property line, any outline), then + › "
                         "From what is selected")  # fmt: skip
    geom = shapely.union_all(parts) if len(parts) > 1 else parts[0]
    named = [o.name for o in objs if o.get("ridge_kind") not in (FILL, EDGE)]
    return geom, named[0] if len(named) == 1 else ""


# 0.79.0 (Fen 261216: "when I make a new work area in Blender, thats still not working"): Draw new made a rectangle
# and nothing else; the work area came only from a second step (+ › From what is selected), so the list stayed empty.
# Now, as Plans' Draw new (0.72.0, plan_view): the work area is made and used at once, and its rectangle stays as its
# outline, reshaped in Edit Mode and taken at Refresh (take_edits, from EditsMixin.apply_edits).


def outline_object(session, ident):
    """The work area's outline to reshape, made when it has none. Returns it (None: no such work area)."""
    import numpy as np

    from . import view
    from .ridge_core import workarea

    a = workarea.area(session.project, ident)
    obj = next((o for o in _objects(OUTLINE) if o.get(AREA) == str(ident)), None)
    if obj is not None or a is None or a["geom"] is None:
        return obj
    sc, oh = session.scale, session.project.origin[2]
    poly = max(getattr(a["geom"], "geoms", [a["geom"]]), key=lambda g: g.area)
    ring = np.asarray(poly.exterior.coords, float)[:-1, :2]
    me = bpy.data.meshes.new(f"Work area outline {a['name']}")
    me.from_pydata([(x * sc, y * sc, oh * sc) for x, y in ring], [], [list(range(len(ring)))])
    obj = bpy.data.objects.new(f"Work area outline {a['name']}", me)
    obj["ridge_kind"], obj[AREA] = OUTLINE, str(ident)
    obj.display_type = "WIRE"
    obj.show_in_front = True
    col = view.collection("group:terrain") or bpy.context.scene.collection
    col.objects.link(obj)
    return obj


def _drawn(session, obj):
    import numpy as np
    import shapely

    sc = session.scale
    if bpy.context.mode != "OBJECT" and obj.mode == "EDIT":
        obj.update_from_editmode()
    mw = obj.matrix_world
    co = np.array([(mw @ v.co)[:2] for v in obj.data.vertices], float) / sc
    polys = [shapely.Polygon(co[list(f.vertices)]) for f in obj.data.polygons if len(f.vertices) >= 3]
    return shapely.union_all([shapely.make_valid(q) for q in polys]) if polys else None


def moved(session) -> dict:
    """{work area id: its outline as drawn now} where that differs from the work area's own."""
    from .ridge_core import workarea

    out = {}
    if session.project is None:
        return out
    for o in _objects(OUTLINE):
        a = workarea.area(session.project, o.get(AREA))
        if a is None or a["geom"] is None:
            continue
        g = _drawn(session, o)
        if g is not None and not g.is_empty and not workarea.same(g, a["geom"]):
            out[o[AREA]] = g
    return out


def pending(session) -> int:
    return len(moved(session))


def take_edits(session) -> int:
    """Each work area whose outline was reshaped in the view takes it. Returns how many."""
    n = 0
    for ident, g in moved(session).items():
        try:
            n += bool(session.workareas.reshape_work_area(ident, g))
        except ValueError as e:  # (not a closed shape any more: said, the work area kept as it was)
            ridge_log.caught(e, "taking a work area's reshaped outline")
    return n


def drop_gone(session) -> None:
    """Outlines of work areas no longer in the project taken away."""
    from .ridge_core import workarea

    have = {a["id"] for a in workarea.areas(session.project)} if session.project is not None else set()
    for o in _objects(OUTLINE):
        if o.get(AREA) not in have:
            bpy.data.objects.remove(o, do_unlink=True)
