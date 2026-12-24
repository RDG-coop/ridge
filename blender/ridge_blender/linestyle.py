"""Lines in Blender: the linework hub's drawer (0.33, Fen 261206; ridge_core.linework is the list of kinds).

Every line Ridge draws (contours, soil lines, crossings, the water table, context, section outlines …) is an edge
mesh made here by `lines`: set on the ground and lifted a hair where it lies on it, cut to the section being cut,
dashed, and drawn as the Line style says: **Styled**, Grease Pencil strokes of its kind's color and weight
(× Line widths, × how far the view is zoomed out, so lines never fade to nothing), or **Plain**, Blender's own thin
lines. What each object was made from is kept here (not in the .blend), so the section moving cuts it again
without making it again (`reclip_all`); the Line style or widths changing only restyles (`restyle_all`).

(Before 0.33: lines drawn with their layer's look (0.19, Fen 261201: "right now the linework in
Blender gets muddy because its all black"): the color, width and dashes QGIS gives a layer
(ridge_core.layerstyles), or Blender's own for it.)

A plain curve in Blender's 3D view is a one-pixel line in one color. Each styled curve object gets
a Geometry Nodes modifier that also makes its splines Grease Pencil strokes, which have a width and
take a material's color; the curves themselves stay (so nothing is lost where Grease Pencil isn't
drawn). Dashes are cut when the curve is built (ridge_core.layerstyles.dash_pieces).
"""

from __future__ import annotations

import bpy
import numpy as np

GN = "Ridge line style 2"  # (0.33: edge meshes too, and the zoom)
MOD = "Ridge line style"
ZOOM = "Ridge zoom"
LINE_KIND = "ridge_line_kind"
STYLED, PLAIN = "STYLED", "PLAIN"
_UNCUT: set = set()  # objects drawn whole whatever the section (its own outline)
_SOURCE: dict = {}  # object name → (kind, starts, ends, rgba, weight): what it was made from, uncut (world)


def _srgb_to_linear(c):
    c = float(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def material(rgba):
    """A Grease Pencil material of this color (shared by every line of that color)."""
    r, g, b = (round(float(x), 3) for x in list(rgba)[:3])
    name = f"Ridge line {r:.3f} {g:.3f} {b:.3f}"
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        try:
            bpy.data.materials.create_gpencil_data(mat)
        except (AttributeError, RuntimeError, TypeError):
            pass
        gp = getattr(mat, "grease_pencil", None)
        if gp is not None:
            gp.color = (_srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b), 1.0)
            gp.show_stroke = True
            gp.show_fill = False
        mat.diffuse_color = (r, g, b, 1.0)
    return mat


def group():
    """The node group: the curves kept, and made Grease Pencil strokes of the width given, in the
    material given."""
    ng = bpy.data.node_groups.get(GN)
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new(GN, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    w = ng.interface.new_socket("Width", in_out="INPUT", socket_type="NodeSocketFloat")
    w.default_value = 0.05
    ng.interface.new_socket("Material", in_out="INPUT", socket_type="NodeSocketMaterial")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, lk = ng.nodes, ng.links.new
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    half = n.new("ShaderNodeMath")
    half.operation = "MULTIPLY"
    half.inputs[1].default_value = 0.5
    m2c = n.new("GeometryNodeMeshToCurve")  # (0.33: the hub's lines are edge meshes; curves pass through)
    zoom = n.new("ShaderNodeValue")
    zoom.name = zoom.label = ZOOM
    zoom.outputs[0].default_value = 1.0
    times = n.new("ShaderNodeMath")
    times.operation = "MULTIPLY"
    rad = n.new("GeometryNodeSetCurveRadius")
    c2g = n.new("GeometryNodeCurvesToGreasePencil")
    if "Instances as Layers" in c2g.inputs:
        c2g.inputs["Instances as Layers"].default_value = False
    sm = n.new("GeometryNodeSetMaterial")
    join = n.new("GeometryNodeJoinGeometry")
    lk(gi.outputs["Width"], half.inputs[0])
    lk(half.outputs[0], times.inputs[0])
    lk(zoom.outputs[0], times.inputs[1])
    lk(times.outputs[0], rad.inputs["Radius"])
    lk(gi.outputs["Geometry"], m2c.inputs["Mesh"])
    curves = n.new("GeometryNodeJoinGeometry")  # (an edge mesh made curves, and any curves as they are)
    lk(m2c.outputs[0], curves.inputs[0])
    lk(gi.outputs["Geometry"], curves.inputs[0])
    lk(curves.outputs[0], rad.inputs["Curve"] if "Curve" in rad.inputs else rad.inputs[0])
    lk(rad.outputs[0], c2g.inputs["Curves"])
    lk(c2g.outputs[0], sm.inputs["Geometry"])
    lk(gi.outputs["Material"], sm.inputs["Material"])
    lk(gi.outputs["Geometry"], join.inputs[0])
    lk(sm.outputs[0], join.inputs[0])
    lk(join.outputs[0], go.inputs["Geometry"])
    return ng


def _socket_id(ng, name):
    for item in ng.interface.items_tree:
        if getattr(item, "in_out", "") == "INPUT" and item.name == name:
            return item.identifier
    return None


def set_input(mod, sid, value) -> None:
    """A Geometry Nodes modifier's input (Blender 5.2: mod.properties.inputs; before: mod[sid])."""
    if sid is None:
        return
    props = getattr(mod, "properties", None)
    slot = getattr(getattr(props, "inputs", None), sid, None) if props is not None else None
    now = slot.value if slot is not None else mod.get(sid)
    if isinstance(value, float) and isinstance(now, float) and abs(now - value) <= 1e-6 * max(1.0, abs(value)):
        return  # (unchanged: no redraw)
    if now == value:
        return
    if slot is not None:
        slot.value = value
    else:
        mod[sid] = value


def get_input(mod, sid):
    props = getattr(mod, "properties", None)
    slot = getattr(getattr(props, "inputs", None), sid, None) if props is not None else None
    return slot.value if slot is not None else mod.get(sid)


def style() -> str:
    return str(getattr(bpy.context.scene, "ridge_line_style", STYLED) or STYLED)


def apply(obj, rgba, width) -> None:
    """Draw a line object's lines in this color and width (Blender units): Styled, strokes of that width;
    Plain, Blender's own thin lines (the modifier taken off)."""
    obj.color = tuple(rgba[:3]) + (1.0,)
    if obj.type not in ("CURVE", "MESH"):
        return
    if obj.type == "MESH" and len(obj.data.polygons):
        return
    if style() == PLAIN:
        mod = obj.modifiers.get(MOD)
        if mod is not None:
            obj.modifiers.remove(mod)
        return
    ng = group()
    mod = obj.modifiers.get(MOD)
    if mod is None:
        mod = obj.modifiers.new(MOD, "NODES")
    if mod.node_group is not ng:
        mod.node_group = ng
    mat = material(rgba)
    for name, value in (("Width", float(width)), ("Material", mat)):
        set_input(mod, _socket_id(ng, name), value)
    if not obj.data.materials or obj.data.materials[0] != mat:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    obj.update_tag()


def width_of(width_mm, scene, scale) -> float:
    """A line's width in Blender units: its millimeters × Line widths (project units per mm)."""
    per_mm = float(getattr(scene, "ridge_line_scale", 0.5))
    return max(float(width_mm or 0.25), 0.05) * per_mm * scale


# ---------------------------------------------------------------- the hub (0.33)


def weight_width(weight, scale) -> float:
    """A weight (the kind's Blender weight, mm-like) as a stroke's width in Blender units, before the zoom."""
    per_mm = float(getattr(bpy.context.scene, "ridge_line_scale", 0.5))
    return max(float(weight), 0.01) * per_mm * scale


def section_blocks(session):
    """The blocks the lines are cut to now (Blender coordinates), or None: a section being cut in the view."""
    guid = getattr(getattr(session, "sections", None), "section_cutting", None)
    try:
        from . import section_solid

        if not section_solid.cutting(session):  # (0.44: the work area too)
            return None
        blks = section_solid.blocks(session, guid)
    except Exception as e:  # never silently: the lines are drawn whole
        from . import ridge_log

        ridge_log.caught(e, "reading the section the lines are cut to")
        return None
    return [[pl for _side, pl in blk] for blk in blks] or None


WELD = 1.0e-4  # Blender units: ends this close are one point


def welded(a, b):
    """Segments (starts a, ends b) as points and edges with every shared end one point: (points (m, 3),
    edges (k, 2)). A line of a thousand pieces is then one line to Blender, not a thousand (0.36, Fen
    261208: Material Preview "very choppy ... gets better when I turn off contours": his contours were
    888,000 separate two-point lines, each made a stroke of its own every time the view's zoom stepped)."""
    n = len(a)
    if n == 0:
        return np.zeros((0, 3), np.float32), np.zeros((0, 2), np.int32)
    pts = np.column_stack([a, b]).reshape(-1, 3)
    q = np.round(pts / WELD).astype(np.int64)
    order = np.lexsort((q[:, 2], q[:, 1], q[:, 0]))
    qs = q[order]
    first = np.concatenate([[True], np.any(qs[1:] != qs[:-1], axis=1)])
    ids = np.cumsum(first) - 1
    index = np.empty(len(pts), np.int64)
    index[order] = ids
    out = pts[order][first]
    edges = index.reshape(-1, 2)
    edges = edges[edges[:, 0] != edges[:, 1]]  # (a piece shorter than the weld: nothing to draw)
    return out.astype(np.float32), edges.astype(np.int32)


def _mesh(name, a, b, old=None):
    me = bpy.data.meshes.new(name)
    pts, edges = welded(np.asarray(a, float).reshape(-1, 3), np.asarray(b, float).reshape(-1, 3))
    me.vertices.add(len(pts))
    me.vertices.foreach_set("co", pts.ravel())
    me.edges.add(len(edges))
    me.edges.foreach_set("vertices", edges.ravel())
    me.update()
    return me


def _set_data(obj, me) -> None:
    old, obj.data = obj.data, me
    if old is not None and old.users == 0:
        bpy.data.meshes.remove(old)


def lines(session, name, kind, col, polylines=None, segs=None, old=None, rgba=None, weight=None, ground=None,
          dash=None, tag=None, clip=True, every=None, wide=False, drape_weight=None):  # fmt: skip
    """One line object of a kind (ridge_core.linework): polylines [(n, 2|3)] or segs (starts, ends), local project
    coordinates. On the ground (the kind's, unless ground= says): draped on the ground shown (ground(xy) -> z)
    when given one, else lifted from the heights they have. Dashed (dash: mm; default the kind's), cut to the
    section, styled. old: the object to reuse. tag: {key: value} set on it. Returns the object, or None when
    nothing is left to draw (old removed)."""
    from .ridge_core import linework

    project = session.project
    k = linework.kind(project, kind)
    on_ground = k.ground if ground is None else bool(ground)
    sc, oh = session.scale, project.origin[2]
    if polylines is not None:
        pl = [np.asarray(p, float) for p in polylines if len(p) >= 2]
        if on_ground and callable(ground):
            # (0.105.23: every: a point this often, the kind's own by default; wide: set on the highest ground
            # across the width it is drawn with, so a wide line on a slope is not half under the ground)
            per_mm = float(getattr(bpy.context.scene, "ridge_line_scale", 0.5))
            # (0.105.44: drape_weight: the width it is set on the ground with, when not its own: the lines of one
            # symbol, drawn one on another, all lie on the widest one's ground)
            across = drape_weight if drape_weight is not None else (k.blender if weight is None else weight)
            half = max(float(across), 0.01) * per_mm / 2.0 if wide else 0.0
            pl = linework.drape(project, pl, ground, every=every, half=half)
        else:
            pl = [np.column_stack([p[:, :2], (p[:, 2] if p.shape[1] > 2 else np.zeros(len(p)))
                                   + (linework.lift(project) if on_ground else 0.0)]) for p in pl]  # fmt: skip
        dash = k.dash if dash is None else dash
        if dash:
            pl = linework.dashed(pl, dash, float(getattr(bpy.context.scene, "ridge_line_scale", 0.5)))
        a, b = linework.segments(pl)
    else:
        a, b = (np.asarray(x, float).reshape(-1, 3) for x in segs)
        if on_ground:
            up = np.array([0.0, 0.0, linework.lift(project)])
            a, b = a + up, b + up
    a, b = (a + (0.0, 0.0, oh)) * sc, (b + (0.0, 0.0, oh)) * sc
    rgba = tuple(rgba) if rgba is not None else (*k.rgb, 1.0)
    w = k.blender if weight is None else float(weight)
    obj = old
    if obj is not None and obj.type != "MESH":
        _remove(obj)
        obj = None
    if obj is None:
        obj = bpy.data.objects.new(name, _mesh(name, np.zeros((0, 3)), np.zeros((0, 3))))
    elif obj.name != name and bpy.data.objects.get(name) is None:
        obj.name = name
    obj[LINE_KIND] = kind
    for key, value in (tag or {}).items():
        obj[key] = value
    obj.hide_select = True
    obj.matrix_world = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
    _SOURCE[obj.name] = (kind, a, b, rgba, w)
    if not clip:
        _UNCUT.add(obj.name)
    else:
        _UNCUT.discard(obj.name)
    _cut(session, obj, section_blocks(session))
    if col is not None and col not in obj.users_collection:
        for other in list(obj.users_collection):
            other.objects.unlink(obj)
        col.objects.link(obj)
    return obj


_CUT_AS: dict = {}  # a line object's name -> what its mesh was last cut from (_cut_key) and the mesh it made


def _blocks_key(blocks):
    """The cutting blocks as something to compare (None: nothing cuts)."""
    if not blocks:
        return None
    import hashlib

    h = hashlib.sha1()
    for blk in blocks:
        for pl in blk:
            h.update(np.ascontiguousarray(np.asarray(pl, float)).tobytes())
        h.update(b"|")
    return h.hexdigest()[:16]


def _cut_key(obj, blocks_key, scale):
    """What a line's mesh is made from: its pieces (their count and sums: cheap, and a change of any point shows),
    its colour and weight, whether the section cuts it, and the blocks that do."""
    _kind, a, b, rgba, w = _SOURCE[obj.name]
    uncut = obj.name in _UNCUT
    return (len(a), float(np.sum(a)), float(np.sum(b)), tuple(rgba), float(w), float(scale), uncut,
            None if uncut else blocks_key)  # fmt: skip


def _cut(session, obj, blocks, blocks_key="?") -> bool:
    """A line's mesh made from its pieces, cut to the section. 0.50 (review 261211): only when what it is made from
    changed. Every line was made again at every update of the view (72 on Site A: 1.4 of the 1.5 s any switch
    cost with nothing else to do). True when it was made."""
    from .ridge_core import linework

    if blocks_key == "?":
        blocks_key = _blocks_key(blocks)
    key = _cut_key(obj, blocks_key, session.scale)
    had = _CUT_AS.get(obj.name)
    me = obj.data
    if had is not None and had[0] == key and me is not None and (me.name, len(me.vertices)) == had[1:]:
        return False
    kind, a, b, rgba, w = _SOURCE[obj.name]
    ca, cb = linework.clip(a, b, None if obj.name in _UNCUT else blocks)
    _set_data(obj, _mesh(obj.name, ca, cb))
    apply(obj, rgba, weight_width(w, session.scale))
    _CUT_AS[obj.name] = (key, obj.data.name, len(obj.data.vertices))
    return True


def forget() -> None:
    """What each line was last cut from, forgotten (a project let go, Undo, a file loaded): all are cut again."""
    _CUT_AS.clear()


def _remove(obj) -> None:
    _SOURCE.pop(obj.name, None)
    _CUT_AS.pop(obj.name, None)
    data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and data.users == 0:
        (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.curves).remove(data)


def remove(obj) -> None:
    """A hub line object taken away (and what it was made from)."""
    _remove(obj)


def hub_objects() -> list:
    return [o for o in bpy.data.objects if o.get(LINE_KIND)]


def reclip_all(session) -> int:
    """Every hub line cut to the section as it is now (or drawn whole: no section cut). Returns how many were
    made again (0.50: none when neither the line nor the cut changed)."""
    blocks = section_blocks(session)
    key = _blocks_key(blocks)
    n = 0
    for obj in hub_objects():
        if obj.name in _SOURCE:
            n += bool(_cut(session, obj, blocks, key))
    return n


def restyle_all(session) -> int:
    """Every hub line drawn again as the Line style and widths say (its lines unchanged)."""
    from .ridge_core import linework

    n = 0
    for obj in hub_objects():
        src = _SOURCE.get(obj.name)
        if src is not None:
            kind, _a, _b, rgba, w = src
        else:  # (a file opened again: its kind's look)
            kind = obj[LINE_KIND]
            k = linework.kind(session.project, kind) if session.project is not None else linework.KINDS[kind]
            rgba, w = (*k.rgb, 1.0), k.blender
        apply(obj, rgba, weight_width(w, session.scale))
        n += 1
    return n


# ---------------------------------------------------------------- the zoom

ZOOM_REF_FT = 100.0  # the view distance (feet) at which lines are their own width; further out they grow
ZOOM_MAX = 40.0


def zoom_factor(view_distance_ft: float) -> float:
    """How much wider lines are drawn this far out: 1 up close, growing with the distance, in steps (√2) so the
    strokes are not made again at every turn of the wheel."""
    f = max(float(view_distance_ft) / ZOOM_REF_FT, 1.0)
    step = 2 ** (np.round(np.log2(f) * 2) / 2)
    return float(min(step, ZOOM_MAX))


def set_zoom(f: float) -> bool:
    """The strokes' zoom (one value, shared by every Styled line). Returns whether it changed."""
    ng = bpy.data.node_groups.get(GN)
    node = ng.nodes.get(ZOOM) if ng is not None else None
    if node is None or abs(node.outputs[0].default_value - f) < 1e-6:
        return False
    node.outputs[0].default_value = f
    return True


def _view_distance_ft(session):
    """The 3D view's distance to what it looks at (the largest view), in feet; the section camera's width when
    looking through an orthographic camera."""
    best = None
    for win in getattr(bpy.context.window_manager, "windows", []):
        for area in win.screen.areas:
            if area.type != "VIEW_3D":
                continue
            r3 = area.spaces.active.region_3d
            if r3 is None:
                continue
            d = r3.view_distance
            cam = bpy.context.scene.camera
            if r3.view_perspective == "CAMERA" and cam is not None and cam.data.type == "ORTHO":
                d = cam.data.ortho_scale
            size = area.width * area.height
            if best is None or size > best[0]:
                best = (size, d)
    if best is None or session.project is None:
        return None
    metres = best[1] / max(session.scale, 1e-12) * session.project.length_unit.metres
    return metres / 0.3048


def zoom_timer():
    """Every half second: the lines' zoom follows the view (nothing done when it hasn't stepped)."""
    try:
        from .session import SESSION

        if SESSION.project is not None and style() == STYLED:
            d = _view_distance_ft(SESSION)
            if d is not None:
                set_zoom(zoom_factor(d))
    except Exception as e:  # never silently (but never stop the timer)
        from . import ridge_log

        ridge_log.caught(e, "following the view's zoom for the lines")
    return 0.5
