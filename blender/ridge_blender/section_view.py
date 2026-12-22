"""Section views in Blender (0.26, Fen 261204: "a section with depth and facing direction that
removes objects behind, movable in real time").

Each section line (ridge_core.sectionviews) is one object in a "Section lines" folder of Terrain +
Grading: a line through its points with a tick at each end the way it faces. **Moving, turning or
stretching the object, or moving its points in Edit Mode (0.31), is moving the section**: the IFC takes
its new line at the next Refresh or Save (take_edits). Its origin, where its arrows are, is the middle
of the line (0.31, Fen 261205), and its own X runs from its start to its end. A point added in Edit
Mode (Subdivide) is a bend (0.31: "can a line be not totally straight, ie. have angles in it?").

Two ways to look at the cut, both following the object as it moves:

* **Cut the view here** (cut): the model itself is cut, by a Geometry Nodes modifier ("Ridge
  section cut") that Ridge puts on the terrain, hardscape and soil objects while a section is
  cutting: faces wholly on the viewer's side (or beyond the section's depth) go, and the faces the
  plane passes through are drawn in to end on it. It reads the section object itself, so the cut
  moves with it at once; it shows in every shading mode and in renders; nothing in the IFC or in
  the meshes changes, and taking the modifier off puts everything back. Plants, objects and
  Planting Areas standing wholly on the viewer's side are switched off in the viewport (and on
  again afterwards); one standing on the line stays whole, as in a drawn section.
  (0.26 set the 3D view's own clipping planes instead: Fen 261205, "doesn't seem to cut". Blender
  only draws those when its own Alt+B tool has made its clipping box, which a script cannot.)
* **The section camera** (camera): an orthographic camera standing on the line, square to the cut,
  seeing from the cut as far as the section's depth. It is the section object's child, so it moves
  with it.

Bonsai's own section planes were looked at and left alone: they cut by adding nodes to every
material, which Ridge's plant and terrain materials would have to carry."""

from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Matrix

from .ridge_core import log as ridge_log
from .ridge_core.sectionviews import LEFT, SectionLine

KIND = "ridge_kind"
GUID = "ridge_guid"
SECTION = "section"
CAMERA = "section_camera"
KEY = "ridge_view_key"
TICK = "ridge_tick"  # a point attribute: 1 on the two ticks, 0 on the line's own points
LIFT = 0.5  # project units above the highest ground under the line, so the line is seen


def objects() -> dict:
    return {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == SECTION and o.get(GUID)}


def object_of(guid):
    return objects().get(guid)


def _lift(sec) -> float:
    """The line's height above the highest ground under it (its Line height, 0.34; LIFT before)."""
    try:
        return float(sec.params.get("line_height", LIFT))
    except (TypeError, ValueError):
        return LIFT


def _top(session, sec) -> float:
    """The highest ground under the line (local z), so the line is drawn above it."""
    from .ridge_core.sampling import GradeSampler

    a, u, _look = sec.frame()
    xy = a + np.outer(np.linspace(0.0, sec.length, 40), u)
    z = np.asarray(GradeSampler(session.project, session.sid).sample(xy), float)
    return float(np.nanmax(z)) if np.isfinite(z).any() else 0.0


def build(session) -> set:
    """Every section line as its object (made, or put back where the IFC says). Returns the
    objects' names. Display of what the IFC holds; a moved one is taken by take_edits first."""
    from . import view

    have = objects()
    keep = set()
    parent = view.collection("group:terrain")
    secs = SectionLine.all(session.project) if session.project is not None and parent is not None else []
    col = view.sub_collection("section_lines", "Section lines", parent) if secs else None
    sc, oh = session.scale, session.project.origin[2] if session.project is not None else 0.0
    for sec in secs:
        verts, edges, origin, turn, key = _shape(sec, sc)
        obj = have.pop(sec.guid, None)
        if obj is not None and obj.type != "CURVE":  # a file from before 0.36: its line was a mesh
            obj = _as_curve(obj, sec)
        if obj is not None and obj.mode == "EDIT" and obj.get(KEY) != key:
            keep.add(obj.name)  # (being drawn right now: left alone; it is put in order once out of Edit Mode)
            continue
        if obj is None or obj.get(KEY) != key:
            cu = _curve(f"Section {sec.name}", verts)
            if obj is None:
                obj = bpy.data.objects.new(f"Section {sec.name}", cu)
            else:
                was, obj.data = obj.data, cu
                if was.users == 0:
                    bpy.data.curves.remove(was)
            obj[KEY] = key
        top = _top(session, sec)
        z = (top + oh + _lift(sec)) * sc
        obj.matrix_world = Matrix.Translation((origin[0], origin[1], z)) @ Matrix.Rotation(turn, 4, "Z")
        obj["ridge_top"] = top  # (the highest ground under it: a move up or down is its Line height, 0.34)
        obj.name = f"Section {sec.name}"
        obj[KIND], obj[GUID] = SECTION, sec.guid
        obj.show_in_front, obj.show_name = True, True
        obj.color = (0.75, 0.12, 0.18, 1.0)
        # (0.34, Fen 261207: "Can the section line be moved vertically ... to get it up and out of the way")
        obj.lock_location[2], obj.lock_rotation[0], obj.lock_rotation[1] = False, True, True
        if col.objects.get(obj.name) is None:
            view.link_only_to(obj, col)
        if obj.name in bpy.context.view_layer.objects:
            obj.hide_set(session.item_hidden("sections", sec.guid))
        keep.add(obj.name)
    for obj in have.values():  # a section no longer in the IFC
        for child in list(obj.children):
            if child.get(KIND) == CAMERA:
                cam = child.data
                bpy.data.objects.remove(child, do_unlink=True)
                if cam is not None and cam.users == 0:
                    bpy.data.cameras.remove(cam)
        _remove_line(obj)
    if parent is not None:
        view.drop_empty_subs(parent)
    if col is not None and not bool(getattr(bpy.context.scene, "ridge_sections_on", False)):
        # (0.34, Fen 261207: "Turning off section view turns off the section line too": a file opened with Section
        # Views off drew its lines all the same)
        view.set_collection_visible(view.SUB + "section_lines", False)
    if session.sections.section_cutting and object_of(session.sections.section_cutting) is None:
        session.sections.section_cutting = ""  # (its section is gone)
    from . import stage

    stage.update(session)  # (the terrain was drawn again: its new meshes take the cut; none cutting: none left on)
    return keep


def _curve(name, verts):
    """The line as curve data: one plain (poly) spline through its points. A curve, so Blender's own drawing
    tools work on it in Edit Mode (0.36, Fen 261208: "Can the section be a curve object so that when its in
    edit mode the regular draw tools work?")."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(verts) - 1)
    for p, v in zip(sp.points, verts):
        p.co = (v[0], v[1], v[2], 1.0)
    return cu


def _remove_line(obj) -> None:
    data = obj.data
    kind = obj.type
    bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and data.users == 0:
        (bpy.data.curves if kind == "CURVE" else bpy.data.meshes).remove(data)


def _as_curve(old, sec):
    """An older file's mesh line taken away, with its camera (made again when asked for). Returns None:
    build makes the curve in its place."""
    for child in list(old.children):
        if child.get(KIND) == CAMERA:
            cam = child.data
            bpy.data.objects.remove(child, do_unlink=True)
            if cam is not None and cam.users == 0:
                bpy.data.cameras.remove(cam)
    _remove_line(old)
    return None


SIMPLER_OVER = 8  # a drawn line of more points than this is straightened a little (a freehand stroke)


def _spline_points(sp) -> np.ndarray:
    """A spline's points in the object's own frame (n, 3): a plain line's as they are, a Bezier's curve
    followed closely."""
    if sp.type == "BEZIER":
        from mathutils import geometry

        bp = list(sp.bezier_points)
        if len(bp) < 2:
            return np.array([tuple(b.co) for b in bp], float).reshape(-1, 3)
        out = [tuple(bp[0].co)]
        for a, b in zip(bp[:-1], bp[1:]):
            out += [tuple(q) for q in geometry.interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, 13)[1:]]
        return np.array(out, float)
    return np.array([tuple(q.co)[:3] for q in sp.points], float).reshape(-1, 3)


def _shape(sec, sc) -> tuple:
    """(points, edges, origin (x, y), turn, key) of a section's object, in Blender units: its line's
    points about the middle of the line, turned so the object's X runs from its start to its end, and
    a tick at each end square to its own piece, the way it faces."""
    xy = sec.points * sc
    a, u, _look = sec.frame()
    turn = math.atan2(u[1], u[0])
    origin = sec.at([sec.length / 2.0])[0] * sc  # (the middle of the line itself, bends and all)
    c, s_ = math.cos(-turn), math.sin(-turn)
    rot = np.array([[c, -s_], [s_, c]])
    local = (xy - origin) @ rot.T
    segs = sec.segments()
    n = sec.length * sc
    size = min(max(n * 0.06, 2.0 * sc), sec.reach * sc)
    del segs, size  # (0.33, Fen 261206: no ticks on the line; the way it faces is an arrow the app draws)
    pts = list(local)
    verts = [(float(x), float(y), 0.0) for x, y in pts]
    edges = [(k, k + 1) for k in range(len(verts) - 1)]
    key = "3:" + ";".join(
        f"{round(x, 2) + 0.0:.2f},{round(y, 2) + 0.0:.2f}" for x, y in pts
    )  # (to a hundredth: the IFC keeps a thousandth)
    return verts, edges, (float(origin[0]), float(origin[1])), turn, key


_BRANCHED: set = set()  # sections whose drawn line was said to branch (said once)


def line_of(obj, scale):
    """The line the object stands for now: its points (n, 2) local, wherever it was moved, turned or
    stretched to, and however its points were moved or drawn again in Edit Mode (0.31: Fen 261205, "I tried
    moving points in the section in blender to shorten the length of the section, and it didnt actually
    change the section cut"). 0.36: a curve; a line drawn beside the first (Blender's Draw tool makes a new
    one) is the section's line from then on. None when there is no line of two points."""
    pts = _own_points(obj)
    if pts is None:
        if obj.name not in _BRANCHED:
            _BRANCHED.add(obj.name)
            ridge_log.note(f"“{obj.name}” has no line of two points or more, so its section stays where it "
                           "was. Draw its line again in Edit Mode.")  # fmt: skip
        return None
    _BRANCHED.discard(obj.name)
    m = np.array(obj.matrix_world)
    return (np.column_stack([pts, np.ones(len(pts))]) @ m.T)[:, :2] / scale


def _own_points(obj):
    """The line's points in the object's own frame (n, 3), or None. Read point by point (a handful), in
    Edit Mode too (Fen 261208: reading a mesh line's edges in Edit Mode failed on every redraw, "foreach_get
    sequence length mismatch", which is what made the view choppy while a section was being edited)."""
    if obj.type != "CURVE":  # (a mesh line of an older file, until build has replaced it)
        me = obj.data
        pts = np.array([tuple(v.co) for v in (me.vertices if me is not None else [])], float).reshape(-1, 3)
        return pts if len(pts) >= 2 else None
    if obj.mode == "EDIT":
        obj.update_from_editmode()
    lines = [q for q in (_spline_points(sp) for sp in obj.data.splines) if len(q) >= 2]
    lines = [q for q in lines if float(np.hypot(*(q[-1] - q[0])[:2])) > 1e-9 or len(q) > 2]
    if not lines:
        return None
    pts = lines[-1]  # (the one drawn last)
    keep = np.concatenate([[True], np.hypot(*np.diff(pts[:, :2], axis=0).T) > 1e-9])
    pts = pts[keep]
    if len(pts) > SIMPLER_OVER:  # a freehand stroke: a few bends, not hundreds (each bend is a cut plane)
        import shapely

        line = shapely.LineString(pts[:, :2])
        tol = line.length * 0.01
        for _ in range(8):
            xy = np.asarray(line.simplify(tol).coords)
            if len(xy) <= SIMPLER_OVER:
                break
            tol *= 1.6
        pts = np.column_stack([xy, np.zeros(len(xy))])
    return pts if len(pts) >= 2 else None


def one_line(obj) -> bool:
    """Whether the object holds just its one plain line (nothing drawn beside it, no Bezier)."""
    sps = list(obj.data.splines) if obj.type == "CURVE" else []
    return len(sps) == 1 and sps[0].type == "POLY"


def draw_again(ctx, guid) -> None:
    """The section's line made ready to be drawn: selected alone, in Edit Mode, Blender's Draw tool in hand
    set to plain lines laid on what is under the pointer."""
    obj = object_of(guid)
    if obj is None:
        raise ValueError("That section has no line in the view")
    if ctx.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in ctx.view_layer.objects:
        o.select_set(o is obj)
    ctx.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    cps = ctx.scene.tool_settings.curve_paint_settings
    cps.curve_type, cps.depth_mode = "POLY", "SURFACE"
    cps.error_threshold = max(int(cps.error_threshold), 12)
    if not bpy.app.background:
        try:  # (only where there is a 3D view to hold the tool)
            bpy.ops.wm.tool_set_by_id(name="builtin.draw")
        except Exception as e:
            ridge_log.caught(e, "taking Blender's Draw tool for the section line")


def _local_ends(obj):
    """The line's first and last points in the object's own frame ((2, 2)), or None."""
    pts = _own_points(obj)
    if pts is None:
        return None
    return np.array([pts[0][:2], pts[-1][:2]])


def _moved(session) -> list:
    """[(GlobalId, points)] of the section objects that no longer lie where the IFC has their lines."""
    out = []
    if session.project is None:
        return out
    for guid, obj in objects().items():
        try:
            sec = SectionLine.get(session.project, guid)
        except RuntimeError:  # (no longer in the file: build takes its object away)
            continue
        pts = line_of(obj, session.scale)
        if pts is None:
            continue
        was = sec.points
        if len(pts) != len(was) or float(np.abs(pts - was).max()) > 0.01:
            out.append((guid, pts))
    return out


def pending(session) -> int:
    return len(_moved(session))


def take_edits(session) -> int:
    """Section objects moved in the view: their lines written to the IFC, and a move up or down kept as the line's
    height (0.34). Returns how many."""
    moved = _moved(session)
    for guid, pts in moved:
        session.sections.set_section_line(guid, pts)
    n = len(moved)
    if session.project is None:
        return n
    sc, oh = session.scale, session.project.origin[2]
    for guid, obj in objects().items():
        if "ridge_top" not in obj:
            continue
        try:
            sec = SectionLine.get(session.project, guid)
        except RuntimeError:
            continue
        lift = obj.matrix_world.translation.z / sc - oh - float(obj["ridge_top"])
        if abs(lift - _lift(sec)) > 0.01:
            session.sections.set_section_option(guid, "line_height", round(lift, 3))
            n += 1
    return n


def planes(session, guid) -> list:
    """The section's planes in Blender's own coordinates, from where its object is now (so they
    follow it as it is moved): [(nx, ny, nz, d)], kept where n·p + d >= 0."""
    obj = object_of(guid)
    sec = SectionLine.get(session.project, guid)
    if obj is None:
        return []
    pts = line_of(obj, 1.0)
    if pts is None:
        pts = sec.points * session.scale
    a, b = np.array(pts[0]), np.array(pts[-1])  # (a bent line's draft: the straight line between its ends)
    u = (b - a) / max(float(np.hypot(*(b - a))), 1e-9)
    left = np.array([-u[1], u[0]])
    look = left if sec.params["facing"] == LEFT else -left
    out = [(float(look[0]), float(look[1]), 0.0, -float(look @ a))]
    depth = float(sec.params["depth"]) * session.scale
    if depth > 0:
        out.append((-float(look[0]), -float(look[1]), 0.0, float(look @ a) + depth))
    return out


CUT = "Ridge section cut"  # the modifier, and its node group
CUT_KINDS = (
    "terrain:",
    "background",
    "hardscape",
    "retaining_wall",
    "ground_ring",
    "soil_skirt",
    "soil_water",
    "soil_cut_colour",  # (0.50: the cut ground colored by horizon, a mesh of its own over the terrain)
    "scan_building",  # (0.71.0: the buildings' parts, cut by a plan, a section, the work area)
    # 0.96.0 (Fen 261219: "snow should be cut with section, similar to soils"): the snow, the water's surfaces and a
    # planting area's textured ground
    "snow",
    "water",
    "texture_patch",
    # 0.105.20 (Fen 261222: "In sections, work areas, etc coudl the banana mesh be cut too? Right now the lines do"):
    # the solar banana's see-through shape, open where cut (cutface.OPEN)
    "solar_banana",
)  # meshes that are cut
HIDE_KINDS = ("plant", "object", "planting_area", "planting_area_outline", "soil_outline", "soil_pit")
# (0.30) the solid cut's own copies and outline are never cut again, nor read as edits
NOT_CUT = ("section_cut_copy", "section_outline", "section_cut_ghost")
HIDDEN = "ridge_section_hidden"  # on an object the cut switched off in the viewport
NO_DEPTH = 1.0e9


def cut_group(obj=None, side: float = 1.0, depth: float = NO_DEPTH, offset: float = 0.0):
    """The node group of the cut (one: one section cuts at a time), set to a section object, the
    side it faces (+1: its own +Y, -1: its -Y) and its depth. Geometry in; the geometry cut on the
    section's plane out. The section, the side and the depth are values inside the group (as the
    Planting Areas' groups keep theirs: a modifier's own inputs are set differently in each Blender).
    offset: how far off the object's own X its line runs (0.31: its origin is the line's middle; a bent
    line's draft cuts on the straight line between its ends)."""
    ng = bpy.data.node_groups.get(CUT)
    if ng is not None and ng.get("ridge_version") != 3:
        bpy.data.node_groups.remove(ng)
        ng = None
    if ng is not None:
        info, way, deep = ng.nodes["Section"], ng.nodes["Side"], ng.nodes["Depth"]
        shift = ng.nodes["Offset"]
        if shift.inputs["Y"].default_value != offset:
            shift.inputs["Y"].default_value = offset
        if info.inputs["Object"].default_value is not obj:
            info.inputs["Object"].default_value = obj
        if way.inputs["Y"].default_value != side:
            way.inputs["Y"].default_value = side
        if deep.outputs[0].default_value != depth:
            deep.outputs[0].default_value = depth
        return ng
    ng = bpy.data.node_groups.new(CUT, "GeometryNodeTree")
    ng["ridge_version"] = 3
    face = ng.interface
    face.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    face.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, lk = ng.nodes, ng.links.new
    gin, gout = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    info = n.new("GeometryNodeObjectInfo")
    info.name = "Section"
    info.transform_space = "RELATIVE"  # (the section as the cut object sees it: wherever that object stands)
    info.inputs["Object"].default_value = obj
    way = n.new("ShaderNodeCombineXYZ")  # the way it faces, in its own axes: (0, side, 0)
    way.name = "Side"
    way.inputs["Y"].default_value = side
    deep = n.new("ShaderNodeValue")
    deep.name = "Depth"
    deep.outputs[0].default_value = depth
    turn = n.new("FunctionNodeRotateVector")
    lk(way.outputs["Vector"], turn.inputs["Vector"])
    lk(info.outputs["Rotation"], turn.inputs["Rotation"])
    flat = n.new("ShaderNodeVectorMath")  # (level: a section is cut straight down, however the line is tilted)
    flat.operation = "MULTIPLY"
    flat.inputs[1].default_value = (1.0, 1.0, 0.0)
    lk(turn.outputs["Vector"], flat.inputs[0])
    look = n.new("ShaderNodeVectorMath")
    look.operation = "NORMALIZE"
    lk(flat.outputs["Vector"], look.inputs[0])
    shift = n.new("ShaderNodeCombineXYZ")  # the line's own place off the object's X, in its own axes
    shift.name = "Offset"
    shift.inputs["Y"].default_value = offset
    turn2 = n.new("FunctionNodeRotateVector")
    lk(shift.outputs["Vector"], turn2.inputs["Vector"])
    lk(info.outputs["Rotation"], turn2.inputs["Rotation"])
    on_line = n.new("ShaderNodeVectorMath")
    on_line.operation = "ADD"
    lk(info.outputs["Location"], on_line.inputs[0])
    lk(turn2.outputs["Vector"], on_line.inputs[1])
    pos = n.new("GeometryNodeInputPosition")
    rel = n.new("ShaderNodeVectorMath")
    rel.operation = "SUBTRACT"
    lk(pos.outputs["Position"], rel.inputs[0])
    lk(on_line.outputs["Vector"], rel.inputs[1])
    dist = n.new("ShaderNodeVectorMath")  # how far beyond the cutting plane a point is (negative: the viewer's side)
    dist.operation = "DOT_PRODUCT"
    lk(rel.outputs["Vector"], dist.inputs[0])
    lk(look.outputs["Vector"], dist.inputs[1])
    d = dist.outputs["Value"]

    def math(op, a, b=None):
        m = n.new("ShaderNodeMath")
        m.operation = op
        for k, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[k].default_value = v
            else:
                lk(v, m.inputs[k])
        return m.outputs["Value"]

    near = math("LESS_THAN", d, 0.0)  # 1 on the viewer's side
    far = math("GREATER_THAN", d, deep.outputs[0])  # 1 beyond its depth
    out_pt = math("MAXIMUM", near, far)
    on_face = n.new("GeometryNodeFieldOnDomain")  # a face's share of points that go: 1 means all of them
    on_face.data_type = "FLOAT"
    on_face.domain = "FACE"
    lk(out_pt, on_face.inputs[0])
    gone = math("GREATER_THAN", on_face.outputs[0], 0.999)
    cut_away = n.new("GeometryNodeDeleteGeometry")
    cut_away.domain = "FACE"
    lk(gin.outputs["Geometry"], cut_away.inputs["Geometry"])
    lk(gone, cut_away.inputs["Selection"])
    # the faces the plane passes through: their points on the wrong side are drawn in onto the plane
    back_in = math("MAXIMUM", math("MULTIPLY", d, -1.0), 0.0)  # how far to bring a near point forward
    forward = math("MAXIMUM", math("SUBTRACT", d, deep.outputs[0]), 0.0)  # and a far point back
    shift = math("SUBTRACT", back_in, forward)
    move = n.new("ShaderNodeVectorMath")
    move.operation = "SCALE"
    lk(look.outputs["Vector"], move.inputs[0])
    lk(shift, move.inputs["Scale"])
    put = n.new("GeometryNodeSetPosition")
    lk(cut_away.outputs["Geometry"], put.inputs["Geometry"])
    lk(move.outputs["Vector"], put.inputs["Offset"])
    lk(put.outputs["Geometry"], gout.inputs["Geometry"])
    return ng


def _cuttable(obj) -> bool:
    kind = str(obj.get(KIND) or "")
    return obj.type == "MESH" and kind.startswith(CUT_KINDS) and kind not in NOT_CUT


def is_cut(session) -> bool:
    """Whether the model really is cut now: the exact cut's copies (or originals it switched off), or the draft
    cut's modifier on the meshes."""
    from . import section_solid

    if not section_solid.cutting(session):
        return False
    objs = bpy.data.objects
    if session.sections.section_exact or section_solid.work_area_on(session) or section_solid.plan_on(session):
        return bool(section_solid._copies()) or any(o.get(section_solid.OFF) for o in objs)
    return any(o.type == "MESH" and o.modifiers.get(CUT) for o in objs)


def apply_cut(session) -> int:
    """The cut put on the model as the session has it. 0.35: done by the ground stage, with the ground and the
    soils, in its one order (stage.py); this asks for that. Returns how many meshes there are to cut."""
    from . import stage

    stage.update(session)
    return sum(1 for o in bpy.data.objects if _cuttable(o)) if session.sections.section_cutting else 0


def _apply_cut(session) -> int:
    """The stage's step: the cut as the session has it (a section cutting, or none): the terrain, hardscape and
    soil meshes cut, and what stands wholly on the viewer's side switched off. Returns how many meshes are cut."""
    from . import section_solid

    guid = session.sections.section_cutting
    obj = object_of(guid) if guid else None
    _MOVE["sig"] = _where(obj) if obj is not None else None  # (where it is now: a move is from here)
    if section_solid.work_area_on(session) or section_solid.plan_on(session):
        # 0.44: the work area cuts as a solid, a section within it (0.71.0: a plan too)
        for o in bpy.data.objects:
            mod = o.modifiers.get(CUT) if o.type == "MESH" else None
            if mod is not None:
                o.modifiers.remove(mod)
        section_solid.rebuild(session)
        hide_outside(session)
        return sum(1 for o in bpy.data.objects if _cuttable(o))
    if obj is None:
        section_solid.clear()
        for o in bpy.data.objects:
            mod = o.modifiers.get(CUT) if o.type == "MESH" else None
            if mod is not None:
                o.modifiers.remove(mod)
        hide_outside(session)
        return 0
    if session.sections.section_exact:  # 0.30 (Fen 261205): really cut, as a solid; the modifier is the draft
        for o in bpy.data.objects:
            mod = o.modifiers.get(CUT) if o.type == "MESH" else None
            if mod is not None:
                o.modifiers.remove(mod)
        section_solid.rebuild(session)
        hide_outside(session)
        return sum(1 for o in bpy.data.objects if _cuttable(o))
    section_solid.clear()
    n = _draft(session, guid, obj)
    section_solid.cut_clouds(section_solid.blocks(session, guid))  # (0.81.0: the point clouds, as the exact cut)
    hide_outside(session)
    return n


def _draft(session, guid, obj) -> int:
    """The quick cut (a modifier that follows the object at once): on every mesh there is to cut."""
    sec = SectionLine.get(session.project, guid)
    side = 1.0 if sec.params["facing"] == LEFT else -1.0
    depth = float(sec.params["depth"]) * session.scale
    ends = _local_ends(obj)
    offset = float((ends[0][1] + ends[1][1]) / 2.0) if ends is not None else 0.0
    ng = cut_group(obj, side, depth if depth > 0 else NO_DEPTH, offset)
    n = 0
    for o in bpy.data.objects:
        if not _cuttable(o):
            continue
        mod = o.modifiers.get(CUT)
        if mod is None:
            mod = o.modifiers.new(CUT, "NODES")
        if mod.node_group is not ng:
            mod.node_group = ng
        n += 1
    return n


def hide_outside(session) -> int:
    """Plants, objects and Planting Areas wholly outside what the cutting section shows are
    switched off in the viewport (by where each stands); the ones it switched off before and that
    are inside now, or all of them when nothing is cutting, are switched on again. Returns how many
    are off."""
    guid = session.sections.section_cutting
    pl = planes(session, guid) if guid and object_of(guid) is not None else []
    if pl and session.sections.section_exact:  # (cut as a block: beyond its ends is outside too)
        from . import section_solid

        pl = section_solid.block_planes(session, guid)
    n = 0
    for o in bpy.data.objects:
        if o.get(KIND) not in HIDE_KINDS:
            if o.get(HIDDEN):
                o.hide_viewport = o.hide_render = False
                del o[HIDDEN]
            continue
        out = False
        if pl:
            x, y = o.matrix_world.translation.x, o.matrix_world.translation.y
            reach = max(o.dimensions.x, o.dimensions.y) / 2.0  # (one that reaches the plane stays whole)
            if o.get(KIND) in ("planting_area", "planting_area_outline", "soil_outline"):
                out = False  # (spread over the ground: never switched off whole)
            else:
                out = any(q[0] * x + q[1] * y + q[3] < -reach for q in pl)  # (beyond any side of the block)
        if out and not o.hide_viewport:
            o.hide_viewport = o.hide_render = True  # (a render is cut as the view is: 0.30)
            o[HIDDEN] = True
        elif not out and o.get(HIDDEN):
            o.hide_viewport = o.hide_render = False
            del o[HIDDEN]
        n += bool(out)
    try:
        trim_plants(session)
    except Exception as e:  # never silently: the plants shown whole
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "trimming the plants to the cut")
    return n


TRIM = "Ridge plant cut"  # (0.81.0) the modifier on a plant the cut passes through, and its node group's name start


def _trim_group(name, planes_by_block):
    """A node group keeping a plant's points inside any of the blocks (each a list of (nx, ny, nz, d) in the plant's
    own coordinates, kept where n·p + d >= 0) and deleting the rest, their faces with them."""
    ng = bpy.data.node_groups.get(name) or bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.nodes.clear()
    if not ng.interface.items_tree:
        ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, lk = ng.nodes, ng.links.new
    gin, gout = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    pos = n.new("GeometryNodeInputPosition")
    any_in = None
    for planes in planes_by_block:
        all_in = None
        for nx, ny, nz, d in planes:
            dot = n.new("ShaderNodeVectorMath")
            dot.operation = "DOT_PRODUCT"
            lk(pos.outputs[0], dot.inputs[0])
            dot.inputs[1].default_value = (nx, ny, nz)
            add = n.new("ShaderNodeMath")
            add.operation = "ADD"
            lk(dot.outputs["Value"], add.inputs[0])
            add.inputs[1].default_value = d
            ge = n.new("ShaderNodeMath")
            ge.operation = "GREATER_THAN"
            lk(add.outputs[0], ge.inputs[0])
            ge.inputs[1].default_value = 0.0
            if all_in is None:
                all_in = ge.outputs[0]
            else:
                both = n.new("ShaderNodeMath")
                both.operation = "MINIMUM"
                lk(all_in, both.inputs[0])
                lk(ge.outputs[0], both.inputs[1])
                all_in = both.outputs[0]
        if all_in is None:
            continue
        if any_in is None:
            any_in = all_in
        else:
            either = n.new("ShaderNodeMath")
            either.operation = "MAXIMUM"
            lk(any_in, either.inputs[0])
            lk(all_in, either.inputs[1])
            any_in = either.outputs[0]
    out = n.new("ShaderNodeMath")
    out.operation = "LESS_THAN"  # (outside every block: deleted)
    out.inputs[1].default_value = 0.5
    if any_in is not None:
        lk(any_in, out.inputs[0])
    else:
        out.inputs[0].default_value = 1.0
    delete = n.new("GeometryNodeDeleteGeometry")
    delete.domain = "POINT"
    lk(gin.outputs[0], delete.inputs["Geometry"])
    lk(out.outputs[0], delete.inputs["Selection"])
    lk(delete.outputs[0], gout.inputs[0])
    return ng


def _untrim(o) -> None:
    mod = o.modifiers.get(TRIM)
    if mod is not None:
        ng = mod.node_group
        o.modifiers.remove(mod)
        if ng is not None and ng.users == 0:
            bpy.data.node_groups.remove(ng)


def _to_local(pl, a, t) -> tuple:
    """A world plane (n, d) in an object's own coordinates (A, t its matrix): n·(A q + t) + d = (Aᵀn)·q + n·t + d."""
    import numpy as np

    nn = np.asarray(pl[:3], float)
    return (*(a.T @ nn), float(nn @ t + pl[3]))


def trim_plants(session) -> int:
    """0.81.0 (Fen 261217: "Would it be possible to slice plants? ... maybe they dont need to be "cut" but just remove
    vertexs outside the section?"): a plant the cut passes through shown only inside it: its points outside deleted
    by a modifier (their faces with them; nothing capped). Only those it passes through; the rest are shown or
    switched off whole, as before. Returns how many are trimmed."""
    import numpy as np

    from . import section_solid

    guid = session.sections.section_cutting if session.project is not None else ""
    blks = section_solid.blocks(session, guid) if session.project is not None else []
    n, crossing = 0, []
    for o in bpy.data.objects:
        if o.get(KIND) != "plant" or o.type != "MESH":
            continue
        if not blks or o.hide_viewport:
            _untrim(o)
            continue
        m = np.array(o.matrix_world)
        corners = np.array([(*c, 1.0) for c in o.bound_box]) @ m.T
        whole, crosses = False, False
        for blk in blks:
            s = np.array([[corners[:, :3] @ np.asarray(pl[:3]) + pl[3]] for _s, pl in blk]).reshape(len(blk), -1)
            if (s >= 0).all():
                whole = True
                break
            if not (s < 0).all(axis=1).any():  # (no side of the block has it wholly beyond)
                crosses = True
        if whole or not crosses:
            _untrim(o)
            continue
        crossing.append(o)
        a, t = m[:3, :3], m[:3, 3]
        local = [[_to_local(pl, a, t) for _s, pl in blk] for blk in blks]
        key = repr(np.round(np.array([q for b in local for q in b], float), 5).tolist())
        mod = o.modifiers.get(TRIM)
        if mod is None or mod.node_group is None or mod.node_group.get("ridge_key") != key:
            ng = _trim_group(f"{TRIM}: {o.name}", local)
            ng["ridge_key"] = key
            if mod is None:
                mod = o.modifiers.new(TRIM, "NODES")
            mod.node_group = ng
        n += 1
    plant_cut(session, crossing, blks)
    plant_fill(session, crossing, blks)
    return n


PLANT_CUT = "section_plant_cut"  # 0.81.0: the black line where the cut's plane passes through a plant


def _tri_plane(co, tris, plane) -> tuple:
    """Where a plane passes through triangles (world points, (k, 3) indices): segments (starts, ends)."""
    import numpy as np

    d = co @ np.asarray(plane[:3], float) + plane[3]
    d = np.where(np.abs(d) < 1e-9, 1e-9, d)  # (a point on the plane: just in front of it)
    dt = d[tris]
    hit = (dt.min(axis=1) < 0) & (dt.max(axis=1) > 0)
    t, dt = tris[hit], dt[hit]
    if not len(t):
        return np.zeros((0, 3)), np.zeros((0, 3))
    i, j = np.array([0, 1, 2]), np.array([1, 2, 0])
    di, dj = dt[:, i], dt[:, j]
    cross = (di < 0) != (dj < 0)  # (two edges of each triangle hit)
    f = di / (di - dj)
    pts = co[t[:, i]] + f[..., None] * (co[t[:, j]] - co[t[:, i]])
    two = pts[cross].reshape(-1, 2, 3)
    return two[:, 0], two[:, 1]


PLANT_FILL = "section_plant_fill"  # 0.105.18: the faces that fill a cut plant's trunk and thick stems
WOOD = ("Ridge cut wood", (0.42, 0.29, 0.18, 1.0))


def plant_fill(session, crossing, blks) -> int:
    """0.105.18 (Fen 261222: "ideally tree trunks would be filled, or any thick woody trunk or stem ... ideally would
    be there optionally"): with Sections › Fill cut trunks on, one mesh of the faces that fill every closed ring the
    cut makes in the plants it crosses (a trunk, a thick branch: `cutface.fill_segments`; a leaf's card closes on
    nothing and is left), wood-coloured. Made again only when a plant, its model or the cut moved. Returns how
    many triangles."""
    import numpy as np

    from . import cutface, section_solid
    from .display import _material

    old = next((o for o in bpy.data.objects if o.get(KIND) == PLANT_FILL), None)

    def gone():
        if old is not None:
            me = old.data
            bpy.data.objects.remove(old, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
        return 0

    if not crossing or not blks or not bool(getattr(bpy.context.scene, "ridge_section_fill_plants", False)):
        return gone()
    key = repr([(o.name, o.data.name, len(o.data.vertices), np.round(np.array(o.matrix_world), 4).tolist())
                for o in crossing]
               + [np.round(np.array([pl for b in blks for _s, pl in b]), 5).tolist()])  # fmt: skip
    if old is not None and old.get("ridge_key") == key:
        return int(old.get("ridge_triangles", 0))
    vs, ts, base = [], [], 0
    for o in crossing:
        me = o.data
        me.calc_loop_triangles()
        if not len(me.loop_triangles):
            continue
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        m = np.array(o.matrix_world)
        co = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        tris = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", tris)
        tris = tris.reshape(-1, 3)
        tol = max(float(np.ptp(co, axis=0).max()), 1e-6) * 1e-5
        for blk in blks:
            for side, pl in blk:
                if side not in (section_solid.FRONT, section_solid.TOP):
                    continue
                a, b = _tri_plane(co, tris, pl)
                if len(a) < 3:
                    continue
                v, t = cutface.fill_segments(a, b, pl[:3], tol)
                if not len(t):
                    continue
                # only what of it is inside the block's other sides (a trunk beyond the line's end is not shown)
                mid = v[t].mean(axis=1)
                inside = np.ones(len(t), bool)
                for _s2, q in blk:
                    if q is not pl:
                        inside &= mid @ np.asarray(q[:3], float) + q[3] >= 0
                if inside.any():
                    vs.append(v)
                    ts.append(t[inside] + base)
                    base += len(v)
    if not ts:
        return gone()
    v, t = np.vstack(vs), np.vstack(ts)
    gone()
    me = bpy.data.meshes.new("Plant cut faces")
    me.from_pydata(v.tolist(), [], t.tolist())
    me.update()
    me.materials.append(_material(WOOD[0], colour=WOOD[1]))
    obj = bpy.data.objects.new("Plant cut faces", me)
    obj[KIND] = PLANT_FILL
    obj["ridge_key"], obj["ridge_triangles"] = key, len(t)
    obj.hide_select = True
    col = crossing[0].users_collection[0] if crossing[0].users_collection else bpy.context.scene.collection
    col.objects.link(obj)
    return len(t)


def plant_cut(session, crossing, blks) -> int:
    """0.81.0 (Fen 261217: "an option to actually cut the plant so they show in section cuts ... the actual cutting
    plane and line shows in black cutting the tree optionally? Defaulted to off"): with Sections › Cut plants on,
    one black line object where the cut's face (a section's front, a plan's level) passes through the plants it
    crosses, drawn from their whole models. Made again only when a plant, its model or the cut moved. Returns how
    many segments are drawn."""
    import numpy as np

    from . import linestyle, section_solid

    old = next((o for o in bpy.data.objects if o.get(KIND) == PLANT_CUT), None)
    if not crossing or not blks or not bool(getattr(bpy.context.scene, "ridge_section_cut_plants", False)):
        if old is not None:
            linestyle.remove(old)
        return 0
    key = repr([(o.name, o.data.name, len(o.data.vertices), np.round(np.array(o.matrix_world), 4).tolist())
                for o in crossing]
               + [np.round(np.array([pl for b in blks for _s, pl in b]), 5).tolist()])  # fmt: skip
    if old is not None and old.get("ridge_key") == key:
        return int(old.get("ridge_segments", 0))
    sa, sb = [], []
    for o in crossing:
        me = o.data
        me.calc_loop_triangles()
        if not len(me.loop_triangles):
            continue
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        m = np.array(o.matrix_world)
        co = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        tris = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", tris)
        tris = tris.reshape(-1, 3)
        for blk in blks:
            for side, pl in blk:
                if side not in (section_solid.FRONT, section_solid.TOP):
                    continue
                a, b = _tri_plane(co, tris, pl)
                if len(a):
                    a, b = section_solid._clip_segments(a, b, [(k, q) for k, (s2, q) in enumerate(blk)
                                                               if q is not pl])  # fmt: skip
                    sa.append(a)
                    sb.append(b)
    if not sa or not sum(len(a) for a in sa):
        if old is not None:
            linestyle.remove(old)
        return 0
    a, b = np.vstack(sa), np.vstack(sb)
    sc, oh = session.scale, session.project.origin[2]
    a, b = a / sc - (0.0, 0.0, oh), b / sc - (0.0, 0.0, oh)
    col = crossing[0].users_collection[0] if crossing[0].users_collection else bpy.context.scene.collection
    obj = linestyle.lines(session, "Plant cut", "section_outline", col, segs=(a, b), old=old, rgba=(0, 0, 0, 1),
                          ground=False, tag={KIND: PLANT_CUT}, clip=False)  # fmt: skip
    if obj is not None:
        obj["ridge_key"], obj["ridge_segments"] = key, len(a)
        obj.show_in_front = True
    return len(a)


def cut(session, guid) -> str:
    """Cut the model at this section ("" or the one already cutting: stop). Returns what to say."""
    from . import stage

    if not guid or session.sections.section_cutting == guid:
        session.sections.section_cutting = ""
        stage.update(session)
        return "The whole model is shown again"
    if object_of(guid) is None:
        build(session)
    session.sections.section_cutting = guid
    problems = stage.update(session)
    n = sum(1 for o in bpy.data.objects if _cuttable(o))
    name = SectionLine.get(session.project, guid).name
    if any("the section's cut" in x for x in problems):  # (never silently: 0.35, said where it was asked for)
        return f"The model couldn't be cut at “{name}”: {problems[0]}"
    if not n:
        return f"“{name}” will cut the terrain once it is drawn"
    if session.sections.section_exact:  # (never silently: say so when the cut made nothing, 0.33.2)
        from . import section_solid

        if not section_solid._copies() and not any(o.get(section_solid.OFF) for o in bpy.data.objects):
            if section_solid.LAST.get("key") is None:
                return f"The model couldn't be cut at “{name}”: what went wrong is in Copy diagnostics"
            return f"Nothing was cut at “{name}”: no terrain or hardscape lies within its line and depth"
    return f"The model is cut at “{name}”: move, turn or stretch its line and the cut follows"


def _soil_wall(session) -> None:
    """The ground's edge along the cutting section. 0.35: the ground stage's (stage.py); this asks for it."""
    from . import stage

    stage.update(session)


_SOON = [False]
_MOVE = {"last": 0.0, "draft": False}  # when the cutting section last moved; the quick cut shown meanwhile
SETTLE_S = 0.4  # 0.31 (Fen 261205: "If im moving the line, can it wait until the line is finished moving
# to redraw?"): the exact cut is made this long after the last move; until then the quick cut follows


def follow(session, depsgraph) -> None:
    """Called when the scene changed: the cutting section's object moved, or its points did (Edit Mode).
    While it moves, the quick cut follows it at once (a modifier reads the object); the exact cut, what
    is switched off and the ground's cut face are made once it has stopped (SETTLE_S after the last
    move), never at every step of a drag."""
    guid = session.sections.section_cutting
    if not guid or getattr(session, "building_view", False):
        return  # (the view being drawn moves the section's object into place itself, and cuts once drawn)
    for upd in depsgraph.updates:
        if not (upd.is_updated_transform or upd.is_updated_geometry) or not isinstance(upd.id, bpy.types.Object):
            continue
        obj = upd.id.original
        if obj is not None and obj.get(KIND) == SECTION and obj.get(GUID) == guid:
            # 0.33.2 (Fen 261207, with Bonsai, which touches objects all the time): only a real move of its line
            # counts; a touch that moved nothing took the exact cut away, again and again
            sig = _where(obj)
            if sig == _MOVE.get("sig"):
                return
            _MOVE["sig"] = sig
            import time

            _MOVE["last"] = time.monotonic()
            if bpy.app.background:
                # (no timers without a window, and the cut makes and removes objects, which must not be
                # done from inside Blender's own scene-changed call: whoever moved it calls settle; the
                # tests do)
                _SOON[0] = True
            elif not _SOON[0]:
                _SOON[0] = True
                bpy.app.timers.register(lambda: _tick(session), first_interval=0.05)
            return


def _where(obj) -> tuple:
    """Where a section's object is: its place, and its points (Edit Mode moves them), rounded."""
    m = tuple(round(float(x), 6) for row in obj.matrix_world for x in row)
    pts = _own_points(obj)
    return m, tuple(np.round(pts, 6).ravel().tolist()) if pts is not None else ()


def forget() -> None:
    """A file opened (or the project closed): nothing moving, nothing about to be cut."""
    _SOON[0] = False
    _MOVE.update(last=0.0, draft=False, sig=None)


def _tick(session):
    """The timer while the section moves: the quick cut on at once, the exact one once it has stopped."""
    import time

    try:
        if session.project is None or not session.sections.section_cutting:
            _SOON[0] = False
            return None
        if time.monotonic() - _MOVE["last"] < SETTLE_S:
            if session.sections.section_exact and not _MOVE["draft"]:
                _moving(session)
            return 0.1
    except Exception as e:  # never silently
        ridge_log.caught(e, "following the section line as it moves")
    return settle(session)


def _moving(session) -> None:
    """While the line is being moved: the exact cut taken away and the quick one put on, which follows
    the object by itself, so the move is smooth (0.31)."""
    from . import section_solid, soil_view

    obj = object_of(session.sections.section_cutting)
    if obj is None:
        return
    section_solid.clear()
    for o in list(soil_view._mine(soil_view.SECTION_WALL)) + list(soil_view._mine(soil_view.SECTION_WATER)):
        soil_view._remove(o)
    _draft(session, session.sections.section_cutting, obj)
    _MOVE["draft"] = True


def settle(session):
    """The section has stopped moving: the exact cut (or the quick one's companions) made where it is."""
    _SOON[0] = False
    try:
        if session.project is not None and session.sections.section_cutting:
            _MOVE["draft"] = False
            from . import stage

            stage.update(session)  # (the quick cut taken off; the exact one, the ground and the lines made)
    except Exception as e:  # never silently
        ridge_log.caught(e, "moving the cut with its section line")
    return None


def _views():
    wm = bpy.context.window_manager
    for win in getattr(wm, "windows", []) or []:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D" and space.region_3d is not None:
                        yield area, space.region_3d


def camera(session, guid, look_through=True):
    """The section's camera (made once, its child from then on): orthographic, standing on the
    line's middle, square to the cut, seeing from the cut as far as the section's depth. Returns it."""
    obj = object_of(guid)
    if obj is None:
        build(session)
        obj = object_of(guid)
    sec = SectionLine.get(session.project, guid)
    cam = next((c for c in obj.children if c.get(KIND) == CAMERA), None)
    if cam is None:
        data = bpy.data.cameras.new(f"Section camera {sec.name}")
        cam = bpy.data.objects.new(f"Section camera {sec.name}", data)
        cam[KIND] = CAMERA
        for col in obj.users_collection:
            col.objects.link(cam)
        cam.parent = obj
    from .ridge_core import sectionviews

    c = session.sections.section_cut(guid)
    zlo, zhi = c.z_range()
    sc, oh = session.scale, session.project.origin[2]
    ends = _local_ends(obj)  # (its line's ends in the object's own frame: the camera stands between them)
    n = float(np.hypot(*(ends[1] - ends[0]))) if ends is not None else sec.length * sc
    mid = (ends[0] + ends[1]) / 2.0 if ends is not None else np.zeros(2)
    side = 1.0 if sec.params["facing"] == LEFT else -1.0
    tall = max(zhi - zlo, 1.0) * sc
    mid_z = (zlo + zhi) / 2.0 * sc + oh * sc - obj.matrix_world.translation.z
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(n, tall) * 1.08
    reach = sec.reach * sc
    # a camera looks down its own -Z: turned to look along the section's facing (the object's ±Y), Z up
    cam.matrix_parent_inverse = Matrix.Identity(4)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0 if side > 0 else math.radians(180.0))
    cam.location = (float(mid[0]), float(mid[1]), mid_z)
    cam.data.clip_start = 0.001 * sc
    cam.data.clip_end = reach if reach < sectionviews.FAR * sc else max(n * 20.0, 1000.0 * sc)
    cam.name = f"Section camera {sec.name}"
    # 0.44 (Fen 261210: "the section view camera should always be non-visible"): never drawn in the view (it is still
    # the scene's camera, looked through and rendered from); nothing to pick by mistake
    cam.hide_select = True
    try:
        if not cam.hide_get():
            cam.hide_set(True)
    except RuntimeError:  # (not in the view layer: nothing drawn anyway)
        pass
    if look_through:
        bpy.context.scene.camera = cam
        for _area, rv3d in _views():
            rv3d.view_perspective = "CAMERA"
    return cam


def plan_camera(session, ident, look_through=True):
    """A plan's camera (0.71.0): orthographic, straight down on its outline from just above its cut. Returns it."""
    from . import view
    from .ridge_core import plans

    p = plans.plan(session.project, ident)
    if p is None or p["geom"] is None:
        raise ValueError("That plan has no outline")
    sc = session.scale
    name = f"Plan camera {p['name']}"
    cam = next((o for o in bpy.data.objects if o.get(KIND) == "plan_camera" and o.get("ridge_plan") == str(ident)),
               None)  # fmt: skip
    if cam is None:
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        cam[KIND], cam["ridge_plan"] = "plan_camera", str(ident)
        col = view.collection("group:terrain") or bpy.context.scene.collection
        col.objects.link(cam)
    x0, y0, x1, y1 = p["geom"].bounds
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(x1 - x0, y1 - y0) * sc * 1.08
    cam.rotation_euler = (0.0, 0.0, 0.0)  # (a camera looks down its own -Z: straight down)
    cam.location = ((x0 + x1) / 2.0 * sc, (y0 + y1) / 2.0 * sc, (float(p["elevation"]) * sc) + 1.0 * sc)
    cam.data.clip_start = 0.001 * sc
    cam.data.clip_end = (float(p["depth"]) + 1.0) * sc if p["depth"] > 0 else 1.0e5 * sc
    cam.name = name
    cam.hide_select = True
    try:
        if not cam.hide_get():
            cam.hide_set(True)
    except RuntimeError:
        pass
    if look_through:
        scene = bpy.context.scene
        if not scene.ridge_plans_on or plans.active_id(session.project) != str(ident):
            plans.use(session.project, ident)
            scene.ridge_plans_on = True
        scene.camera = cam
        for _area, rv3d in _views():
            rv3d.view_perspective = "CAMERA"
    return cam


def leave_camera(session) -> None:
    """Stop looking through the section camera (0.29: View section camera is a switch): the views go
    back to their own perspective."""
    session.sections.section_camera = ""
    for _area, rv3d in _views():
        if rv3d.view_perspective == "CAMERA":
            rv3d.view_perspective = "PERSP"


# ---------------------------------------------------------------- the way it faces (0.33)


def arrow(session, obj):
    """The arrow showing which way a section faces (Fen 261206: "something superimposed by the app"): drawn in
    the view over the line's middle while it is selected, never part of it (never rendered, never cut). Returns
    its lines [(a, b)] in Blender coordinates, or []."""
    from .ridge_core.sectionviews import SectionLine

    guid = obj.get(GUID) if obj is not None else None
    if not guid or session.project is None:
        return []
    try:
        sec = SectionLine.get(session.project, guid)
    except Exception:  # (removed since)
        return []
    pts = line_of(obj, session.scale)
    if pts is None or len(pts) < 2:
        return []
    sc = session.scale
    mid_d = sec.length / 2.0
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    k = int(np.clip(np.searchsorted(cum, mid_d) - 1, 0, len(pts) - 2))
    p, q = pts[k], pts[k + 1]
    u = (q - p) / max(float(np.hypot(*(q - p))), 1e-9)
    t = (mid_d - cum[k]) / max(cum[k + 1] - cum[k], 1e-9)
    m = p + (q - p) * t
    from .ridge_core.sectionviews import LEFT

    side = 1.0 if sec.params["facing"] == LEFT else -1.0
    look = side * np.array([-u[1], u[0]])
    size = min(max(sec.length * 0.08, 3.0), 25.0)
    tip = m + look * size
    z = float(obj.matrix_world.translation.z)
    head = [tip - look * size * 0.3 + u * size * 0.2, tip - look * size * 0.3 - u * size * 0.2]
    pts3 = lambda xy: (float(xy[0] * sc), float(xy[1] * sc), z)  # noqa: E731
    return [(pts3(m), pts3(tip)), (pts3(tip), pts3(head[0])), (pts3(tip), pts3(head[1]))]


_HANDLE = [None]


def _draw_arrow():
    from .session import SESSION

    obj = bpy.context.active_object
    if obj is None or obj.get(KIND) != SECTION or not obj.select_get():
        return
    lines = arrow(SESSION, obj)
    if not lines:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader

    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    batch = batch_for_shader(shader, "LINES", {"pos": [q for ab in lines for q in ab]})
    region = bpy.context.region
    shader.uniform_float("viewportSize", (region.width, region.height))
    shader.uniform_float("lineWidth", 3.0)
    shader.uniform_float("color", (0.95, 0.55, 0.1, 1.0))
    gpu.state.blend_set("ALPHA")
    batch.draw(shader)
    gpu.state.blend_set("NONE")


def register_arrow() -> None:
    if bpy.app.background or _HANDLE[0] is not None:
        return
    _HANDLE[0] = bpy.types.SpaceView3D.draw_handler_add(_draw_arrow, (), "WINDOW", "POST_VIEW")


def unregister_arrow() -> None:
    if _HANDLE[0] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_HANDLE[0], "WINDOW")
        _HANDLE[0] = None


BAR = "section_view_bar"  # the scale bar beside the cut, in the 3D view (0.34)


def bar(session) -> object | None:
    """The scale bar beside the cutting section's right-hand end (0.34, Fen 261207: "a little scale bar next to say
    the right side of the section cut ... default to 0-50-100-500 feet ... set under the section advanced settings"):
    its line along the section, a tick at each mark, alternate stretches drawn double, at the line's height; the
    marks' numbers drawn by labels.py. None, and any old one taken away, when no section cuts or it's off."""
    from . import linestyle, view
    from .ridge_core.sectionviews import bar_marks

    for o in [o for o in bpy.data.objects if o.get(KIND) == BAR]:
        linestyle.remove(o)
    session.section_bar_labels = []
    guid = session.sections.section_cutting
    obj = object_of(guid) if guid else None
    if obj is None or session.project is None or not bool(getattr(bpy.context.scene, "ridge_sections_on", False)):
        return None
    sec = SectionLine.get(session.project, guid)
    marks = bar_marks(sec.params.get("view_bar_marks")) if sec.params.get("view_bar", True) else []
    if not marks:
        return None
    sc, oh = session.scale, session.project.origin[2]
    pts = line_of(obj, 1.0)
    if pts is None or len(pts) < 2:
        return None
    a, b = np.asarray(pts[-2], float)[:2] / sc, np.asarray(pts[-1], float)[:2] / sc  # (its last piece: its end)
    u = (b - a) / max(float(np.hypot(*(b - a))), 1e-9)
    n = np.array([-u[1], u[0]])
    z = obj.matrix_world.translation.z / sc - oh
    start = b + u * 5.0  # (a little past the end, project units)
    tick = max(marks[-1] * 0.02, 1.0)
    lines, labels = [], []
    # 0.44 (Fen 261210: "The section scale is set horizontally on the XY plane, can you tilt this up so its sitting
    # vertically and facing the way the section cut is facing?"): upright, in the section's own plane, its ticks and
    # numbers going up, so the section's camera sees it as it sees the cut
    del n
    for k, m in enumerate(marks):
        p = start + u * m
        lines.append(np.array([[*p, z - tick], [*p, z + tick]]))
        labels.append({"text": f"{m:g}", "xyz": tuple((np.r_[p, z + tick * 1.6 + oh]) * sc)})
        if k:
            q = start + u * marks[k - 1]
            lines.append(np.array([[*q, z], [*p, z]]))
            if k % 2:  # (every other stretch drawn double, as a scale bar's filled blocks)
                lines.append(np.array([[*q, z + tick * 0.5], [*p, z + tick * 0.5]]))
    labels[-1]["text"] += " m" if session.project.length_unit.is_metric else " ft"
    col = view.sub_collection("section_lines", "Section lines", view.collection("group:terrain"))
    o = linestyle.lines(session, "Section scale bar", "section_line", col, polylines=lines, ground=False,
                        tag={KIND: BAR}, clip=False)  # fmt: skip
    session.section_bar_labels = labels
    return o
