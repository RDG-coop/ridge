"""The section's cut as a solid (0.30, Fen 261205: "It seems like everything is triangulated and the
section doesnt cut the surface, but just deletes triangles. It definitely needs to feel solid, clean
cut, soil and terrain match perfectly, and have thickness all the way around").

Until 0.30 the cut was a modifier that dropped every triangle reaching past the section's plane: a
saw-toothed edge, and a thin face of soil that met it only roughly. Here the meshes are really cut:

* every terrain, hardscape and soil mesh the section's planes pass through is copied and the copy
  sliced on the planes (Blender's own bisect: new points exactly on the plane, on the surface). The
  original is switched off while the cut is on; one wholly inside stays as it is, one wholly outside
  is switched off;
* the ground's cut faces are built from the very points the slicing made along the terrain, so the
  soil's layer cake starts on the terrain's edge exactly, down to where the soils end (or a thin band
  of plain earth with no soils), on every side the section cuts;
* its underside follows the bottom of the soils under the cut terrain (Fen: "just follow the bottom
  of the soils data ... a smooth shape vs a block with a square bottom");
* what the cut passes through is outlined in black (Fen: "slightly bold black lines outlining the
  things that are actually intersected by the section cut").

A section with a depth cuts a block: its line, the far side its depth away, and its two ends. With no
depth it cuts on its line only, and everything beyond is shown.

Everything made here is display only (kinds COPY and OUTLINE, and soil_view's cut face): none of it is
read as an edit, and it is all taken away when the cut stops.
"""

from __future__ import annotations

import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import cutface
from .ridge_core import log as ridge_log
from .ridge_core import soils
from .ridge_core.sectionviews import LEFT, SectionLine
from .ridge_core.viewcut import BACK, BOTTOM, END, FRONT, JOINT, TOP  # noqa: F401 (a block's sides)

KIND = "ridge_kind"
COPY = "section_cut_copy"  # a mesh sliced on the section's planes, shown instead of its original
GHOST = "section_cut_ghost"  # 0.74.0: what a plan's cut took away, drawn faintly over it
OUTLINE = "section_outline"  # the black lines round what the cut passes through
SOURCE = "ridge_section_source"  # on a copy: its original's name
OFF = "ridge_section_exact_off"  # on an original this switched off
# on a copy: where it was put, to see it moved by hand (0.105.39). 0.105.45 (Fen 261223, a section on: "It just
# reproduced tons of copies of the building all over ... appears it did something similar to the trees"): this was
# the world matrix the copy was given, compared with the world matrix Blender holds. Blender works that one out
# again from the copy's place, turn and size, and what comes back is not what went in wherever those three cannot
# say it (a skewed one: an unevenly scaled parent and a turned child) or only nearly (far from the origin): a copy
# nobody touched read as moved by hand, and its original moved, at every cut. Now what is kept and compared is the
# copy's own place, turn and size as one matrix (`matrix_basis`): only a hand, or Ridge, changes those
AT = "ridge_section_basis"
LAST = {"seconds": 0.0, "copies": 0}  # how long the last cut took (speed.py and the tests read it)


LEVEL = (TOP, BOTTOM, JOINT)  # sides with no wall of soil built on them


def plan_on(session) -> bool:
    """Whether a plan cuts the view now (0.71.0): Plans switched on and a plan in use."""
    if session.project is None or not bool(getattr(bpy.context.scene, "ridge_plans_on", False)):
        return False
    from .ridge_core import plans

    return plans.active(session.project) is not None


def plan_blocks(session) -> list:
    """The plan in use as blocks (0.71.0; viewcut.plan): its outline in convex pieces, each with upright END planes, a
    level TOP plane at its elevation (what is above taken away) and, with a depth, a BOTTOM plane that far below."""
    if not plan_on(session):
        return []
    from .ridge_core import plans, viewcut

    p = plans.active(session.project)
    return viewcut.plan(p["geom"], float(p["elevation"]), float(p["depth"]), session.scale)


def work_area_on(session) -> bool:
    """Whether the work area cuts the view now (0.44): it is switched on and the project has one in use."""
    if session.project is None or not bool(getattr(bpy.context.scene, "ridge_work_area_on", False)):
        return False
    from .ridge_core import workarea

    return workarea.outline(session.project) is not None


def cutting(session) -> bool:
    """Whether anything cuts the view: a section, the work area (0.44), or a plan (0.71.0)."""
    cut = getattr(getattr(session, "sections", None), "section_cutting", None)
    return bool(cut) or work_area_on(session) or plan_on(session)


def work_area_blocks(session) -> list:
    """The work area as blocks (0.44; viewcut.work_area): its outline in convex pieces, each a block of upright
    planes, END on the outline (a wall with its soils), JOINT where two pieces meet (none)."""
    if not work_area_on(session):
        return []
    from .ridge_core import viewcut, workarea

    return viewcut.work_area(workarea.outline(session.project), session.scale)


def _meets(a, b) -> bool:
    from .ridge_core import viewcut

    return viewcut.meets(a, b)


def blocks(session, guid) -> list:
    """What cuts the view, as blocks in Blender's coordinates: [[(side, (nx, ny, nz, d))]], kept where n·p + d >= 0
    (viewcut.combine: the work area first, a section within it, a plan with them)."""
    from .ridge_core import viewcut

    return viewcut.combine(work_area_blocks(session), _section_blocks(session, guid) if guid else [],
                           plan_blocks(session))  # fmt: skip


def _section_blocks(session, guid) -> list:
    """The section's blocks in Blender's coordinates (viewcut.section): one a straight piece of its line, FRONT on
    it, BACK at its depth, END at its ends (with a depth), JOINT between pieces."""
    from . import section_view
    from .ridge_core import viewcut

    obj = section_view.object_of(guid)
    if obj is None:
        return []
    sec = SectionLine.get(session.project, guid)
    pts = section_view.line_of(obj, 1.0)
    if pts is None:
        pts = sec.points * session.scale
    return viewcut.section(pts, sec.params["facing"] == LEFT, float(sec.params["depth"]) * session.scale)


def block_planes(session, guid) -> list:
    """Every block's planes, one list: [(nx, ny, nz, d)] (a straight line's four, with a depth)."""
    return [pl for blk in blocks(session, guid) for _side, pl in blk]


def _corners(obj) -> np.ndarray:
    m = np.array(obj.matrix_world)
    box = np.array([(*c, 1.0) for c in obj.bound_box])
    return (box @ m.T)[:, :3]


def _side(corners, plane) -> int:
    """+1: wholly kept, -1: wholly cut away, 0: the plane passes through."""
    s = corners @ np.array(plane[:3]) + plane[3]
    return 1 if (s >= 0).all() else -1 if (s < 0).all() else 0


def _copies() -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == COPY]


def stand_ins(obj) -> list:
    """What is seen of an object under the cut: the object itself, or, when the cut switched it off and shows it
    trimmed, its copies (none when all of it is outside the cut)."""
    if not obj.get(OFF):
        return [obj]
    return [c for c in _copies() if c.get(SOURCE) == obj.name]


def _world_of(obj):
    """An object's world matrix, right for one switched off in the view too (`view.world_of`, 0.105.45: an
    original this switched off has none worked out by Blender once its .blend is opened again)."""
    from . import view

    return view.world_of(obj)


def carry_moves() -> int:
    """A cut copy moved by hand carries its original with it (0.105.39, Fen 261223: an architect's building under
    a section's cut: "after hitting select its objects and moving, you can see it leaves behind a bunch of the
    building elements"). What the cut slices is seen as a trimmed copy, its original switched off where it cannot
    be selected or moved; a copy that is not where the cut put it (`AT`) was moved by hand, and its original is
    moved, turned and scaled the same way. Before anything reads what was moved, and before the cut is made again
    (from the originals). Returns how many originals were moved."""
    from mathutils import Matrix

    moved, found = {}, []
    for c in _copies():
        at = c.get(AT)
        if at is None or len(at) != 16:
            continue
        was = Matrix([list(at[i : i + 4]) for i in range(0, 16, 4)])
        now = c.matrix_basis
        if _same_place(now, was):
            continue
        try:
            delta = now @ was.inverted()
        except ValueError:  # (a copy squashed flat: nothing to carry)
            continue
        found.append((c, [float(v) for row in now for v in row]))
        moved.setdefault(str(c.get(SOURCE) or ""), delta)  # (an original cut in pieces: its first moved piece's)
    if not found:
        return 0
    try:
        for c, at in found:
            c[AT] = at
    except AttributeError:
        # (0.105.45: asked while Blender draws a panel, where nothing may be written: the diagnostics filled with
        # this, three times a redraw, while a building was dragged. Carried as soon as Blender allows)
        _carry_later()
        return 0
    n = 0
    for name, delta in moved.items():
        o = bpy.data.objects.get(name)
        if o is not None:
            o.matrix_world = delta @ _world_of(o)
            n += 1
    return n


def _same_place(now, was) -> bool:
    """Whether two matrices are one place, turn and size: to a millionth of their own size (a distance far from the
    origin is held less finely than one near it)."""
    a, b = np.array(now, float), np.array(was, float)
    return bool(np.abs(a - b).max() <= 1e-6 * max(1.0, float(np.abs(b).max())))


def _carry_later() -> None:
    """`carry_moves` once more, as soon as Blender is not drawing (one call waiting at a time)."""
    if getattr(_carry_later, "waiting", False):  # (kept on the function: nothing of a project is remembered)
        return
    _carry_later.waiting = True

    def run():
        _carry_later.waiting = False
        try:
            carry_moves()
        except Exception as ridge_error:  # never silently, never in the way
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "carrying what was moved by its cut copy")
        return None

    bpy.app.timers.register(run, first_interval=0.0)


def missing() -> list:
    """The names of the meshes the last cut made copies of that have none now and are still switched off: nothing
    of them is on screen. 0.56.1 (the review of 0.56; Fen 261212, "the terrain's surface gone after a contour
    switch"): a whole redraw took the terrain's copies away, and the cut, asked again, found its key the same and
    other copies (a hardscape's) still there, and did nothing."""
    have = {o.get(SOURCE) for o in _copies()}
    return [name for name in LAST.get("copied") or ()
            if name not in have and name in bpy.data.objects and bpy.data.objects[name].get(OFF)]  # fmt: skip


def clear(keep_off: bool = False) -> None:
    """The copies and the outline taken away, and every original this switched off on again."""
    for o in [*_copies(), *[o for o in bpy.data.objects if o.get(KIND) in (OUTLINE, GHOST)]]:
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Curve):
                bpy.data.curves.remove(data)
            elif isinstance(data, bpy.types.PointCloud):  # (0.81.0: a point cloud's cut copy)
                bpy.data.pointclouds.remove(data)
            else:
                bpy.data.meshes.remove(data)
    if not keep_off:
        _READ.clear()
        for o in bpy.data.objects:
            if o.get(OFF):
                o.hide_viewport = False
                o.hide_render = False
                del o[OFF]


_ATTRIBUTE = {  # an attribute's data type: (what its values are called, how many numbers each, numpy's type)
    "FLOAT": ("value", 1, np.float32),
    "INT": ("value", 1, np.int32),
    "INT8": ("value", 1, np.int8),
    "BOOLEAN": ("value", 1, bool),
    "FLOAT_VECTOR": ("vector", 3, np.float32),
    "FLOAT2": ("vector", 2, np.float32),
    "FLOAT_COLOR": ("color", 4, np.float32),
    "BYTE_COLOR": ("color", 4, np.float32),
}
_OWN = ("position", ".corner_vert", ".corner_edge", ".edge_verts")  # (the mesh's own make-up: set directly)


_READ: dict = {}  # an original's name -> (what it was read from, its points, corners, faces)

CLOUD_KINDS = ("pointcloud", "pointcloud:tree")  # (display.TREE_CLOUD)


def cut_clouds(blks) -> int:
    """0.81.0 (Fen 261217: "section cuts arent cutting point clouds in either mesh or point mode"; "Plans should also
    cut point clouds too"): each point cloud shown with only its points inside a block (as the work area does): a copy
    holding them, its modifiers (Mesh mode) kept, the original switched off. Returns how many were cut."""
    n = 0
    for o in list(bpy.data.objects):
        if o.type != "POINTCLOUD" or str(o.get(KIND) or "") not in CLOUD_KINDS or o.hide_viewport:
            continue
        pc = o.data
        count = len(pc.points)
        if not count:
            continue
        pos = np.empty(count * 3, np.float32)
        pc.attributes["position"].data.foreach_get("vector", pos)
        m = np.array(o.matrix_world)
        world = pos.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]
        keep = np.zeros(count, bool)
        for blk in blks:
            inside = np.ones(count, bool)
            for _s, pl in blk:
                inside &= world @ np.asarray(pl[:3], float) + float(pl[3]) >= 0.0
            keep |= inside
        if keep.all():
            continue
        o.hide_viewport = o.hide_render = True
        o[OFF] = True
        n += 1
        if not keep.any():
            continue
        new = bpy.data.pointclouds.new(pc.name + " (cut)")
        new.resize(int(keep.sum()))
        for a in pc.attributes:
            if a.name.startswith(".") or a.data_type not in _ATTRIBUTE:
                continue
            what, k, dtype = _ATTRIBUTE[a.data_type]
            vals = np.empty(count * k, dtype)
            a.data.foreach_get(what, vals)
            dst = new.attributes.get(a.name) or new.attributes.new(a.name, a.data_type, "POINT")
            dst.data.foreach_set(what, vals.reshape(count, k)[keep].ravel())
        shown = o.copy()
        shown.data = new
        for key in ("ridge_guid", "ridge_budget", "ridge_cull"):
            if key in shown:
                del shown[key]
        shown[KIND], shown[SOURCE] = COPY, o.name
        shown["ridge_section_kind"] = str(o.get(KIND) or "")
        shown.hide_select = True
        shown.hide_viewport = shown.hide_render = False
        if OFF in shown:
            del shown[OFF]
        for col in o.users_collection:
            col.objects.link(shown)
    return n


def _near(obj, planes):
    """A mesh of only those faces of obj that are not wholly outside one of the planes, with their UVs,
    colors and materials: what there is to slice. A terrain of millions of triangles is a few thousand
    near a section's band, and slicing is what takes the time (measured: 2 million triangles, 3.5 s
    sliced whole; under a tenth of that picked first). None: nothing of it is inside."""
    me = obj.data
    nv, nl, nf = len(me.vertices), len(me.loops), len(me.polygons)
    if not nf:
        return None
    key = (me.name, me.as_pointer(), nv, nl, nf)
    got = _READ.get(obj.name)
    if got is None or got[0] != key:  # (read once a mesh, not at every move of the section)
        co = np.empty(nv * 3, np.float32)
        me.vertices.foreach_get("co", co)
        lv = np.empty(nl, np.int32)
        me.loops.foreach_get("vertex_index", lv)
        start = np.empty(nf, np.int32)
        me.polygons.foreach_get("loop_start", start)
        total = np.empty(nf, np.int32)
        me.polygons.foreach_get("loop_total", total)
        got = _READ[obj.name] = (key, co.reshape(-1, 3), lv, start, total)
    _key, co, lv, start, total = got
    m = np.array(obj.matrix_world)
    r, t = m[:3, :3], m[:3, 3]
    gone = np.zeros(nf, bool)
    for _k, (nx, ny, nz, d) in planes:
        n = np.array((nx, ny, nz))
        out = (co @ (r.T @ n).astype(np.float32) + np.float32(n @ t + d)) < 0  # each point, in obj's own frame
        gone |= np.logical_and.reduceat(out[lv], start)
    keep = ~gone
    if not keep.any():
        return None
    loops = np.repeat(keep, total)
    used = np.unique(lv[loops])
    remap = np.full(nv, -1, np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    new = bpy.data.meshes.new(me.name + " (cut)")
    new.vertices.add(len(used))
    new.vertices.foreach_set("co", co[used].ravel())
    new.loops.add(int(loops.sum()))
    new.loops.foreach_set("vertex_index", remap[lv[loops]])
    kt = total[keep]
    new.polygons.add(len(kt))
    new.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(kt)[:-1]]).astype(np.int32))
    new.polygons.foreach_set("loop_total", kt)
    pick = {"POINT": used, "CORNER": loops, "FACE": keep}
    for a in me.attributes:
        if a.name in _OWN or a.domain not in pick or a.data_type not in _ATTRIBUTE:
            continue
        what, width, kind = _ATTRIBUTE[a.data_type]
        vals = np.empty(len(a.data) * width, kind)
        a.data.foreach_get(what, vals)
        vals = vals.reshape(-1, width)[pick[a.domain]]
        b = new.attributes.get(a.name) or new.attributes.new(a.name, a.data_type, a.domain)
        b.data.foreach_set(what, vals.ravel())
    for mat in me.materials:
        new.materials.append(mat)
    if me.uv_layers.active is not None and me.uv_layers.active.name in new.uv_layers:
        new.uv_layers.active = new.uv_layers[me.uv_layers.active.name]
    try:
        if me.color_attributes.active_color is not None:
            new.color_attributes.active_color = new.color_attributes[me.color_attributes.active_color.name]
        if me.color_attributes.render_color_index >= 0:
            name = me.color_attributes[me.color_attributes.render_color_index].name
            new.color_attributes.render_color_index = list(new.color_attributes.keys()).index(name)
    except (KeyError, ValueError, AttributeError, IndexError):  # (no colours to carry: nothing to choose)
        pass
    new.update(calc_edges=True)
    return new


# solids whose cut faces are filled (Fen 261213; 0.71.0; 0.98.0, Fen 261220: the snow "should have its texture not be
# empty" at the cut, and the water "the translucent texture at the section cut so it looks like water")
CAPPED = cutface.FILLED  # (0.105.18: said once, in cutface.py)
CAP_AHEAD_M = 0.005  # ... standing this far in front of the soil's cut face (0.58.0: a fifth of an inch)


def _cap(bm, cut_edges, no, ahead=0.0, checked=False) -> int:
    """Fill a solid's cut (Fen 261213: "Where sections cut hardscape, they should show as solid hardscape
    material... now theyre 'hollow'"): the closed loops of the new edges filled, facing out of the cut, in the
    material of the face each edge came from. Open runs (a mesh that wasn't closed) are left as they are."""
    edges = [e for e in cut_edges if e.is_valid and (checked or e.is_boundary)]
    if not edges:
        return 0
    # closed loops only: an edge with an end nothing else meets is taken away, and so on along its run. Two loops
    # that touch at a point stay (0.105.14, Fen 261222: "only half of the section cut area is showing the proper
    # texture when cutting the snow": where the snow thins to nothing its top meets its bottom, four edges at one
    # point, and both loops were taken for open runs)
    while True:
        count = {}
        for e in edges:
            for v in e.verts:
                count[v] = count.get(v, 0) + 1
        kept = [e for e in edges if all(count[v] >= 2 for v in e.verts)]
        if len(kept) == len(edges):
            break
        edges = kept
    if len(edges) < 3:
        return 0
    mat = {}
    for e in edges:
        if e.link_faces:
            mat[e] = e.link_faces[0].material_index
    faces = cutface.fill(bm, edges, no)
    common = max(set(mat.values()), key=list(mat.values()).count) if mat else 0
    for f in faces:
        f.normal_update()
        if f.normal.dot(no) > 0:  # (the kept side is the plane's positive side: the cap faces the other way)
            f.normal_flip()
        f.material_index = common
        f.smooth = False
    if ahead > 0 and faces:
        # 0.58.0 (Fen 261213: "its overlayed over the soil such that the soil texture shows through inconsistently.
        # Soil should not show through the hardscape"): the soil's cut face lies in this very plane, behind the
        # hardscape and under it, and the two flickered through each other. The cap stands a hair in front.
        moved = {v for f in faces for v in f.verts}
        bmesh.ops.translate(bm, verts=list(moved), vec=-no * ahead)
    return len(faces)


def _slice(obj, planes, cap=False, ahead=0.0):
    """A copy of obj's mesh sliced on the planes that pass through it: (mesh, {plane index: [world
    points of the new edges, two a segment]}). (None, {}) when nothing of it is inside. cap: a solid's
    cut faces filled (_cap)."""
    near = _near(obj, planes)
    if near is None:
        return None, {}
    mw = obj.matrix_world
    inv = mw.inverted()
    rot = mw.to_3x3().transposed()  # (a normal goes into the object's own frame by the transpose)
    bm = bmesh.new()
    bm.from_mesh(near)
    cuts = {}
    own = []  # (each plane in the object's own frame: its point and normal)
    for k, (nx, ny, nz, d) in planes:
        n = Vector((nx, ny, nz))
        co = inv @ (n * -d)  # (a point of the plane)
        no = (rot @ n).normalized()
        own.append((co, no))
        got = bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], dist=1e-6, plane_co=co,
                                     plane_no=no, clear_inner=True, clear_outer=False)  # fmt: skip
        cut_edges = [e for e in got["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        segs = [mw @ v.co for e in cut_edges for v in e.verts]
        if segs:
            cuts[k] = segs
        if not bm.faces:
            break
    if cap and cuts and bm.faces:
        # (0.98.0, Fen 261220: the snow "at the cut edge it should have its texture not be empty"): each plane's
        # face from every open edge lying in it once all the planes have cut: a solid crossing two of a block's planes
        # (the snow over the whole site: the line and its end) has one loop a plane, closed only by the other's cut
        tol = 1e-4 * max(1.0, max(obj.dimensions))

        def on(v, k):
            return abs((v.co - own[k][0]).dot(own[k][1])) < tol

        def in_plane(k):
            return [e for e in bm.edges if len(e.link_faces) < 2 and on(e.verts[0], k) and on(e.verts[1], k)]

        # where two planes meet (the line and its end), the solid's open ends there joined along that corner, top
        # to bottom, in pairs: nothing spans the corner, so neither plane's outline closed
        for k in range(len(own)):
            ends = {}
            for e in in_plane(k):
                for v in e.verts:
                    ends[v] = ends.get(v, 0) + 1
            loose = [v for v, c in ends.items() if c == 1]
            for j in range(len(own)):
                if j == k:
                    continue
                at = [v for v in loose if on(v, j)]
                if len(at) < 2:
                    continue
                axis = own[k][1].cross(own[j][1])
                at.sort(key=lambda v, a=axis: v.co.dot(a))
                for a, b in zip(at[0::2], at[1::2], strict=False):
                    if bm.edges.get((a, b)) is None:
                        bm.edges.new((a, b))
        loops = [(no, in_plane(k)) for k, (_co, no) in enumerate(own)]
        for no, edges in loops:
            if edges:
                _cap(bm, edges, no, ahead / max(obj.matrix_world.to_scale()[0], 1e-9), checked=True)
    bm.to_mesh(near)
    bm.free()
    return near, cuts


def _inside(points, planes, skip) -> np.ndarray:
    """Which points lie within every plane but `skip` (with a little room)."""
    ok = np.ones(len(points), bool)
    for k, (nx, ny, nz, d) in planes:
        if k != skip:
            ok &= points @ np.array((nx, ny, nz)) + d >= -1e-4
    return ok


def _runs(segs, plane, planes, k) -> list:
    """The cut's points along one plane as runs, each in order along the plane: [world points
    (n, 3)]. Segments beyond the block's other planes are dropped; a gap (the terrain's own edge,
    a hole in it) starts a new run."""
    pts = np.array([tuple(p) for p in segs], float).reshape(-1, 2, 3)
    keep = _inside(pts[:, 0], planes, k) & _inside(pts[:, 1], planes, k)
    pts = pts[keep]
    if not len(pts):
        return []
    along = np.array((-plane[1], plane[0], 0.0))  # (in plan, along the plane)
    t = pts @ along
    lo, hi = np.minimum(t[:, 0], t[:, 1]), np.maximum(t[:, 0], t[:, 1])
    order = np.argsort(lo)
    runs, cur, end = [], [], None
    tol = 1e-4 * max(float(np.ptp(t)), 1.0)
    for i in order:
        a, b = (pts[i, 0], pts[i, 1]) if t[i, 0] <= t[i, 1] else (pts[i, 1], pts[i, 0])
        if end is not None and lo[i] > end + tol:
            runs.append(cur)
            cur = []
        cur += [a, b]
        end = hi[i] if end is None else max(end, hi[i])
    runs.append(cur)
    out = []
    for r in runs:
        r = _stepped(np.array(r), along, tol)
        if len(r) >= 2:
            out.append(r)
    return out


def _stepped(r, along, tol) -> np.ndarray:
    """A run's points in order along the plane, one for each place, except where two heights share a place: both
    kept, a step straight up or down there, the one nearer the point before first (0.61.0, Fen 261214: "the
    section cut from the pickleball court goes out at a strange angle, and same from path above": the ground's edge
    at the paving and the paving's bottom corner lie one over the other; only one was kept, so the line ran
    from the ground straight to the paving's bottom corner)."""
    tt = r @ along
    key = np.round(tt / max(tol, 1e-9)).astype(np.int64)
    out = []
    for k in np.unique(key):
        here = r[key == k]
        zs = np.unique(np.round(here[:, 2] / max(tol, 1e-9)).astype(np.int64), return_index=True)[1]
        here = here[np.sort(zs)]
        if len(here) > 1:  # (a step: from the height nearer the line so far)
            prev = out[-1][2] if out else here[:, 2].mean()
            here = here[np.argsort(np.abs(here[:, 2] - prev))][[0, -1]]
        out.extend(here)
    return np.array(out)


def _beneath(tsegs, hsegs, plane) -> list:
    """The bottom of the hardscape's cut where the terrain has none (it is cut out under hardscape), as
    segments, so the soil's cut face goes on under the paving (0.31, Fen 261205: "the soil below hardscape
    should stay ... right now it totally removes it"; the gaps at the block's corners were the same)."""
    if not hsegs:
        return []
    along = np.array((-plane[1], plane[0], 0.0))
    hs = np.array([tuple(q) for q in hsegs], float).reshape(-1, 2, 3)
    ht = hs @ along
    lo, hi = ht.min(axis=1), ht.max(axis=1)
    if len(tsegs):
        ts = np.array([tuple(q) for q in tsegs], float).reshape(-1, 2, 3) @ along
        tlo, thi = ts.min(axis=1), ts.max(axis=1)
    else:
        tlo = thi = np.array([])
    tol = 1e-5 * max(float(np.ptp(ht)), 1.0)
    out, prev = [], None
    for st in np.unique(np.round(ht.ravel() / tol) * tol):
        if len(tlo) and ((tlo < st - tol) & (thi > st + tol)).any():
            prev = None  # (the terrain is there: its own cut is the top of the soil)
            continue
        cov = (lo <= st + tol) & (hi >= st - tol) & (hi - lo > tol)
        if not cov.any():
            prev = None
            continue
        best = None
        for i in np.flatnonzero(cov):
            t0, t1 = ht[i]
            f = 0.0 if abs(t1 - t0) < 1e-12 else (st - t0) / (t1 - t0)
            q = hs[i, 0] + f * (hs[i, 1] - hs[i, 0])
            if best is None or q[2] < best[2]:
                best = q
        if prev is not None:
            out += [Vector(prev), Vector(best)]
        prev = best
    return out


# what a cut leaves no outline of: the soils and the surroundings (their own way), and (0.105.20) the see-through
# solar banana: it is cut, its cut edge not drawn as a solid's
UNOUTLINED = ("soil_", "background", "solar_banana")
LINE_KINDS = (
    "context",
    "contours",
    "contours_overlay",
    "new_contours",
    "soil_crossing",
    "soil_outline",
    "planting_area_outline",
    "stations",  # (0.81.0, Fen 261217: "checking section cuts against all features": an Alignment's marks and ticks)
)


def _clip_segments(a, b, planes) -> tuple:
    """Segments ((m, 3) starts and ends, world) cut to the block: those inside every plane, ends brought
    onto the plane where it crosses them. All at once (contours are many thousands of segments)."""
    for _k, pl in planes:
        n, d = np.array(pl[:3]), pl[3]
        va, vb = a @ n + d, b @ n + d
        keep = (va >= 0) | (vb >= 0)
        a, b, va, vb = a[keep], b[keep], va[keep], vb[keep]
        den = va - vb
        f = va / np.where(np.abs(den) < 1e-12, 1.0, den)
        q = a + f[:, None] * (b - a)
        a = np.where((va < 0)[:, None], q, a)
        b = np.where((vb < 0)[:, None], q, b)
    return a, b


def _cut_lines(o, blks) -> int:
    """A line object (context, contours, crossings: Fen 261205, "Can the sections also cut the context
    information, so that stuff isnt floating around") shown cut to the section's blocks: a copy of its
    lines inside them, the original switched off. Returns 1 if a copy was made."""
    m = np.array(o.matrix_world)
    if o.type == "CURVE":
        starts, ends = [], []
        for sp in o.data.splines:
            co = np.empty(len(sp.points) * 4)
            sp.points.foreach_get("co", co)
            co = co.reshape(-1, 4)[:, :3]
            if len(co) >= 2:
                starts.append(co[:-1])
                ends.append(co[1:])
        if not starts:
            return 0
        a, b = np.vstack(starts), np.vstack(ends)
    elif o.type == "MESH" and not len(o.data.polygons):
        me = o.data
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        ev = np.empty(len(me.edges) * 2, np.int32)
        me.edges.foreach_get("vertices", ev)
        co, ev = co.reshape(-1, 3), ev.reshape(-1, 2)
        a, b = co[ev[:, 0]], co[ev[:, 1]]
    else:
        return 0
    r, t = m[:3, :3], m[:3, 3]
    a, b = a @ r.T + t, b @ r.T + t
    ka, kb = [], []
    for blk in blks:
        ca, cb = _clip_segments(a, b, list(enumerate(pl for _side, pl in blk)))
        ka.append(ca)
        kb.append(cb)
    a, b = np.vstack(ka), np.vstack(kb)
    o.hide_viewport = o.hide_render = True
    o[OFF] = True
    if not len(a):
        return 0
    inv = np.linalg.inv(m)
    a, b = a @ inv[:3, :3].T + inv[:3, 3], b @ inv[:3, :3].T + inv[:3, 3]
    if o.type == "CURVE":
        cu = o.data.copy()
        cu.splines.clear()
        cont = np.r_[np.abs(b[:-1] - a[1:]).max(axis=1) < 1e-6, False]  # (a segment carrying on from the last)
        cuts = np.flatnonzero(~cont) + 1
        for lo, hi in zip(np.r_[0, cuts[:-1]], cuts, strict=True):
            pts = np.vstack([a[lo:hi], b[hi - 1 : hi]])
            sp = cu.splines.new("POLY")
            sp.points.add(len(pts) - 1)
            sp.points.foreach_set("co", np.column_stack([pts, np.ones(len(pts))]).astype(np.float32).ravel())
        data = cu
    else:
        data = bpy.data.meshes.new(o.data.name + " (cut)")
        data.vertices.add(2 * len(a))
        data.vertices.foreach_set("co", np.column_stack([a, b]).reshape(-1, 3).astype(np.float32).ravel())
        data.edges.add(len(a))
        data.edges.foreach_set("vertices", np.arange(2 * len(a), dtype=np.int32))
        data.update()
        for mat in o.data.materials:
            data.materials.append(mat)
    c = bpy.data.objects.new(o.name + " (cut)", data)
    c.matrix_world = _world_of(o)
    c[KIND], c[SOURCE] = COPY, o.name
    c["ridge_section_kind"] = str(o.get(KIND) or "")
    c.hide_select = True
    c.color = o.color
    c.show_in_front = o.show_in_front
    for col in o.users_collection:
        col.objects.link(c)
    return 1


def build(session) -> dict:
    from . import view as _view

    _view.settle_switched_off()  # (0.105.45: the originals a cut switched off, where their settings say)
    carry_moves()  # (0.105.39: what was moved by its cut copy is where it was put, before the cut is made again)
    return _build(session)


def _build(session) -> dict:
    """The model cut as a solid on the cutting section (nothing when none is cutting). Returns
    {"copies", "runs", "seconds"}."""
    from . import section_view, soil_view, view

    t0 = time.perf_counter()
    guid = session.sections.section_cutting
    kept = dict(_READ)
    clear()
    blks = blocks(session, guid)  # (0.44: the work area's too)
    if blks:
        _READ.update(kept)
    wall_old = next(iter(soil_view._mine(soil_view.SECTION_WALL)), None)
    water_old = next(iter(soil_view._mine(soil_view.SECTION_WATER)), None)
    if not blks:
        for o in (wall_old, water_old):
            if o is not None:
                soil_view._remove(o)
        LAST.update(seconds=0.0, copies=0, copied=())
        return {"copies": 0, "runs": 0, "seconds": 0.0}  # (the lines and the ground: the stage's next steps)
    sc, oh = session.scale, session.project.origin[2]
    ghost = _ghost_setting(session)
    sec_ghost = _section_ghost(session)
    gblocks = _ghost_blocks(session, guid, sec_ghost[1]) if sec_ghost is not None and guid else []
    walls: dict = {}  # (block, side) -> {"terrain": the terrain's cut there, "hard": the hardscape's}
    other_segs = []  # hardscape and the rest: for the outline
    under_pts, under_tris = [], []
    n = 0
    unseen = []
    copied = []  # the meshes copies were made of (0.56.1: `missing` asks whether each still has one)
    n += cut_clouds(blks)  # (0.81.0: the point clouds too)
    for o in list(bpy.data.objects):
        kind = str(o.get(KIND) or "")
        if kind in (COPY, OUTLINE) or o.hide_viewport or not o.visible_get():
            if kind.startswith("terrain:") and o.type == "MESH" and not o.hide_viewport:
                unseen.append(o.name)  # (said in Copy diagnostics: a terrain Blender says isn't shown)
            continue  # (not shown anyway: the starting terrain while the ending one is, a hidden layer)
        if o.get("ridge_line_kind"):
            continue  # (0.33: a line of the linework hub: cut by the hub itself, whenever it is drawn)
        if kind in LINE_KINDS:
            n += _cut_lines(o, blks)
            continue
        if not section_view._cuttable(o):
            continue
        mod = o.modifiers.get(section_view.CUT)
        if mod is not None:  # (the draft cut's modifier: not on what is cut for real)
            o.modifiers.remove(mod)
        corners = _corners(o)
        terrain = kind.startswith("terrain:")
        hard = kind.startswith(("hardscape", "ground_ring"))
        pieces, whole = [], False
        for bi, blk in enumerate(blks):
            sides = [_side(corners, pl) for _s, pl in blk]
            if any(x < 0 for x in sides):
                continue  # (wholly outside this block)
            through = [(k, pl) for k, ((_s, pl), x) in enumerate(zip(blk, sides, strict=True)) if x == 0]
            if not through:
                whole = True  # wholly inside a block: shown as it is
                break
            pieces.append((bi, through))
        if whole:
            shown_list = [o]
        else:
            shown_list = []
            for bi, through in pieces:
                me, cuts = _slice(
                    o,
                    through,
                    cap=kind.startswith(CAPPED),
                    ahead=CAP_AHEAD_M / session.project.length_unit.metres * session.scale,
                )
                if me is None or not len(me.polygons):
                    if me is not None:
                        bpy.data.meshes.remove(me)
                    continue
                shown = bpy.data.objects.new(o.name + " (cut)", me)
                shown.matrix_world = _world_of(o)
                shown[KIND], shown[SOURCE] = COPY, o.name
                shown[AT] = [float(v) for row in shown.matrix_basis for v in row]  # (where it was put: `carry_moves`)
                shown["ridge_section_kind"] = kind  # (0.35: a section's switch finds its copies by this)
                shown.hide_select = True
                shown.color = o.color
                for mod in o.modifiers:  # (0.71.0: a wall's openings cut from its cut copy too)
                    if mod.type == "BOOLEAN" and mod.object is not None:
                        nm = shown.modifiers.new(mod.name, "BOOLEAN")
                        nm.operation, nm.object = mod.operation, mod.object
                for col in o.users_collection:
                    col.objects.link(shown)
                shown_list.append(shown)
                n += 1
                inblock = list(enumerate(pl for _s, pl in blks[bi]))
                for k, segs in cuts.items():
                    if blks[bi][k][0] in LEVEL:
                        # (where two pieces of a bent line meet: inside the cut, no wall; 0.71.0: a plan's level
                        # planes: what they pass through outlined, no soil wall)
                        if blks[bi][k][0] != JOINT and not terrain and not kind.startswith(UNOUTLINED):
                            other_segs += [(a, b) for a, b in np.array([tuple(q) for q in segs], float).reshape(
                                -1, 2, 3)]  # fmt: skip
                        continue
                    w = walls.setdefault((bi, k), {"terrain": [], "hard": []})
                    if terrain:
                        w["terrain"].extend(segs)
                    elif not kind.startswith(UNOUTLINED):
                        pts = np.array([tuple(q) for q in segs], float).reshape(-1, 2, 3)
                        keep = _inside(pts[:, 0], inblock, k) & _inside(pts[:, 1], inblock, k)
                        other_segs += [(a, b) for a, b in pts[keep]]
                        if hard:
                            w["hard"] += [Vector(q) for ab in pts[keep] for q in ab]
            o.hide_viewport = o.hide_render = True
            o[OFF] = True
            if ghost is not None:  # (0.74.0: what the plan took away, faintly over it)
                _ghost(o, *ghost)
            if sec_ghost is not None and gblocks:  # (0.96.0: what the section took away, faintly; 0.98.0: only
                # beyond its line, to its depth)
                _ghost_in(o, gblocks, sec_ghost[0])
            if not shown_list:
                continue
            copied.append(o.name)
        if terrain:  # the underside under what is left of the terrain
            for shown in shown_list:
                me = shown.data
                m = np.array(shown.matrix_world)
                co = np.empty(len(me.vertices) * 3)
                me.vertices.foreach_get("co", co)
                world = (np.column_stack([co.reshape(-1, 3), np.ones(len(me.vertices))]) @ m.T)[:, :3]
                me.calc_loop_triangles()
                tris = np.empty(len(me.loop_triangles) * 3, np.int32)
                me.loop_triangles.foreach_get("vertices", tris)
                under_tris.append(tris.reshape(-1, 3) + sum(len(q) for q in under_pts))
                under_pts.append(world)
    # the ground's cut faces: from the terrain's own cut points, so soil and terrain meet exactly; under
    # hardscape (where the terrain is cut out), from the bottom of the hardscape's cut
    g = session.soils.soil_ground()
    runs, outline, soil_lines = [], [list(map(tuple, q)) for q in other_segs], []
    for (bi, k), w in sorted(walls.items()):
        pl = blks[bi][k][1]
        inblock = list(enumerate(p_ for _s, p_ in blks[bi]))
        segs = w["terrain"] + _beneath(w["terrain"], w["hard"], pl)
        for r in _runs(segs, pl, inblock, k):
            xy = r[:, :2] / sc
            zn = r[:, 2] / sc - oh
            zs, _zn = soil_view._grounds(session, xy)
            runs.append((xy, zs, zn))
            bottom = (zs - soils.bottom_depth(session.project, g, xy) + oh) * sc
            top = [tuple(q) for q in r]
            low = [(x, y, z) for (x, y, _z), z in zip(r, bottom, strict=True)]
            outline.append(top)
            soil_lines.append(low)
            # an end upright where the cut really ends, not where two pieces of a bent line meet (0.34, Fen 261207:
            # "small gaps in the section cut lines": a double line at each bend)
            joints = [np.array(p_, float) for s_, p_ in blks[bi] if s_ == JOINT]
            for t_, lo in ((top[0], low[0]), (top[-1], low[-1])):
                if not any(abs(float(np.asarray(t_) @ j[:3] + j[3])) < 1e-3 * sc for j in joints):
                    soil_lines.append([t_, lo])
    cap = None
    if under_pts:
        world = np.vstack(under_pts)
        xy = world[:, :2] / sc
        zs, zn = soil_view._grounds(session, xy)
        zs = np.where(np.isfinite(zs), zs, world[:, 2] / sc - oh)
        z = zs - soils.bottom_depth(session.project, g, xy)
        cap = (np.column_stack([xy, z]), np.vstack(under_tris))
    # 0.33 (Fen 261206): the ground's soil is the solid ground's (ground_view), its edge here; the old cut face and
    # underside of this cut taken away
    for o in (wall_old, water_old):
        if o is not None:
            soil_view._remove(o)
    del cap
    outline += soil_lines
    _outline(session, outline, view.collection("group:terrain"), view, blks)
    # (0.35: every line cut to the section and the ground's solid are the stage's next steps, stage.py)
    LAST.update(seconds=time.perf_counter() - t0, copies=n, unseen=unseen[:12], copied=tuple(copied))
    return {"copies": n, "runs": len(runs), "seconds": LAST["seconds"]}


def _ghost_setting(session):
    """(the plan's level in Blender's units, its opacity 0..1) when the plan cutting shows the rest; else None."""
    if not plan_on(session):
        return None
    from .ridge_core import plans

    p = plans.active(session.project)
    if not p.get("ghost", True) or p.get("ghost_opacity", 0.0) <= 0.0:
        return None
    return float(p["elevation"]) * session.scale, float(p["ghost_opacity"]) / 100.0


def _section_ghost(session):
    """The section cutting's opacity (0..1) when it shows the rest (0.96.0, Fen 261219: "re sections would it be
    possible to, like plans, have a "show the rest" option with an opacity"); else None."""
    guid = str(getattr(getattr(session, "sections", None), "section_cutting", "") or "")
    if not guid or session.project is None:
        return None
    try:
        prm = SectionLine.get(session.project, guid).params
    except Exception:  # noqa: BLE001 (a section gone: nothing to show)
        return None
    if not prm.get("ghost") or float(prm.get("ghost_opacity") or 0.0) <= 0.0:
        return None
    return float(prm["ghost_opacity"]) / 100.0, float(prm.get("ghost_depth", 50.0)) * session.scale


def _ghost_blocks(session, guid, depth) -> list:
    """0.98.0 (Fen 261220: "it should only show it on the other side of the section line to a certain depth on the
    other side ... Not everywhere else"): where the section's rest is drawn: each straight piece of its line, the
    side its cut takes away, to `depth` beyond the line, between the line's two ends (and its joints)."""
    out = []
    for blk in _section_blocks(session, guid):
        front = next(pl for side, pl in blk if side == FRONT)
        nx, ny, _nz, d = front
        g = [(FRONT, (-nx, -ny, 0.0, -d)), (BACK, (nx, ny, 0.0, d + depth))]
        g += [(side, pl) for side, pl in blk if side in (JOINT,)]
        out.append(g)
    sec = SectionLine.get(session.project, guid)
    from . import section_view

    obj = section_view.object_of(guid)
    pts = section_view.line_of(obj, 1.0) if obj is not None else None
    pts = np.asarray(pts if pts is not None else sec.points * session.scale, float)
    if out and len(pts) >= 2:
        u0 = (pts[1] - pts[0]) / max(float(np.hypot(*(pts[1] - pts[0]))), 1e-9)
        u1 = (pts[-1] - pts[-2]) / max(float(np.hypot(*(pts[-1] - pts[-2]))), 1e-9)
        out[0].append((END, (float(u0[0]), float(u0[1]), 0.0, -float(u0 @ pts[0]))))
        out[-1].append((END, (-float(u1[0]), -float(u1[1]), 0.0, float(u1 @ pts[-1]))))
    return out


def _ghost_in(o, gblocks, opacity) -> None:
    """o's part inside the rest's blocks, drawn see-through."""
    corners = _corners(o)
    for blk in gblocks:
        sides = [_side(corners, pl) for _s, pl in blk]
        if any(x < 0 for x in sides):
            continue
        through = [(k, pl) for k, ((_s, pl), x) in enumerate(zip(blk, sides, strict=True)) if x == 0]
        _ghost_planes(o, through, opacity, "beyond the section")


def _ghost_planes(o, planes, opacity, what):
    """The part of o on the kept side of planes (all of it when there are none), drawn see-through (its own
    material at the object)."""
    from . import display

    if planes:
        me, _cuts = _slice(o, planes)
    else:
        me = o.data.copy()
    if me is None or not len(me.polygons):
        if me is not None:
            bpy.data.meshes.remove(me)
        return None
    g = bpy.data.objects.new(f"{o.name} ({what})", me)
    g.matrix_world = _world_of(o)
    g[KIND], g[SOURCE] = GHOST, o.name
    g.hide_select = True
    a = max(min(float(opacity), 1.0), 0.0)
    g.color = (0.85, 0.85, 0.85, a)
    mat = display._translucent(f"Ridge plan ghost {int(round(a * 100))}", (0.85, 0.85, 0.85, a))
    if not len(g.material_slots):
        me.materials.append(None)
    for slot in g.material_slots:
        slot.link = "OBJECT"
        slot.material = mat
    for col in o.users_collection:
        col.objects.link(g)
    return g


def _ghost(o, top, opacity):
    """What the plan's level took away of o (its part above it), drawn see-through over the plan (0.74.0, Fen 261215:
    "the full model visible over the plan at say 20% opacity ... Would enable me to see what is there lightly but see
    the plan cut most"). Its own see-through material at the object (the mesh's own are left as they are)."""
    from . import display

    me, _cuts = _slice(o, [(0, (0.0, 0.0, 1.0, -top))])
    if me is None or not len(me.polygons):
        if me is not None:
            bpy.data.meshes.remove(me)
        return None
    g = bpy.data.objects.new(o.name + " (above the plan)", me)
    g.matrix_world = _world_of(o)
    g[KIND], g[SOURCE] = GHOST, o.name
    g.hide_select = True
    a = max(min(float(opacity), 1.0), 0.0)
    g.color = (0.85, 0.85, 0.85, a)
    mat = display._translucent(f"Ridge plan ghost {int(round(a * 100))}", (0.85, 0.85, 0.85, a))
    if not len(g.material_slots):
        me.materials.append(None)
    for slot in g.material_slots:
        slot.link = "OBJECT"
        slot.material = mat
    for col in o.users_collection:
        col.objects.link(g)
    return g


def lifted(session, lines, blks) -> list:
    """Each outline line lying on one of the cut's faces moved out off it by half its own width and a little
    (0.34, Fen 261207: "The line work on the side of the section cut doesnt show well ... Can this distance it sits
    off the surface be related to the line width itself"): a wider line stands further off, a thin one hugs it."""
    from . import linestyle
    from .ridge_core import linework

    w = linestyle.weight_width(linework.kind(session.project, "section_outline").blender, session.scale)
    off = 0.5 * w + 0.002 * session.scale
    planes = [np.array(pl, float) for blk in blks for _side, pl in blk]
    out = []
    for ln in lines:
        ln = np.asarray(ln, float)
        for pl in planes:
            n, d = pl[:3], pl[3]
            if float(np.abs(ln @ n + d).max()) < 1e-3 * session.scale:  # (on this face: out along its outside)
                ln = ln - n * off
                break
        out.append(ln)
    return out


def _outline(session, lines, col, view, blks=None) -> None:
    """The cut's outline (world points): a line of the linework hub's (0.33: its "Section cut outline" weight),
    lifted off the cut's faces by its width (0.34)."""
    from . import linestyle

    lines = [np.asarray(ln, float) for ln in lines if len(ln) >= 2]
    if blks:
        lines = lifted(session, lines, blks)
    for o in [o for o in bpy.data.objects if o.get(KIND) == OUTLINE]:
        linestyle.remove(o)
    if not lines or col is None:
        return
    sc, oh = session.scale, session.project.origin[2]
    local = [ln / sc - (0.0, 0.0, oh) for ln in lines]
    linestyle.lines(session, "Section cut outline", "section_outline", col, polylines=local, ground=False,
                    tag={KIND: OUTLINE}, clip=False)  # fmt: skip


def _look(o) -> tuple:
    """How a mesh is colored now: its materials, the color it shows, the key of its soil colors. A cut's
    copies carry the original's colors as they were when it was copied, so the cut is made again when these
    change (0.37, Fen 261208: color cuts "undependable": switched on with a section cutting, they never
    reached the copies on screen; switched on first, they did)."""
    me = o.data
    try:
        active = me.color_attributes.active_color.name if me.color_attributes.active_color is not None else ""
    except (AttributeError, ReferenceError):
        active = ""
    return (tuple(m.name if m is not None else "" for m in me.materials), active,
            str(me.get("ridge_soil_key") or ""), str(me.get("ridge_look_key") or ""))  # fmt: skip


def _stamp(session) -> tuple:
    """What the cut depends on: the section's planes, the meshes there are to cut, the soils."""
    from . import section_view

    guid = session.sections.section_cutting
    # (0.44: the work area's planes too: blocks() is what cuts, either or both)
    planes = tuple(tuple(round(x, 6) for x in pl) for pl in block_planes(session, guid))
    # (0.97.0, Fen 261219: "the water isnt cut by the section / work area": water drawn again had the same names and
    # sizes as before, the cut took it for what it had cut already and left the new drawing whole; each mesh's own
    # identity now too)
    meshes = tuple(sorted((o.name, o.data.name, o.data.as_pointer(), len(o.data.vertices),
                           str(o.get("ridge_view_key") or ""), bool(o.get(OFF)) or o.visible_get(), _look(o))
                          for o in bpy.data.objects
                          if section_view._cuttable(o)))  # fmt: skip
    g = session.soils.soil_ground()
    clouds = tuple(sorted((o.name, len(o.data.points), str(o.get("ridge_cull") or ""),
                           bool(o.get(OFF)) or o.visible_get())
                          for o in bpy.data.objects
                          if o.type == "POINTCLOUD" and str(o.get(KIND) or "") in CLOUD_KINDS))  # fmt: skip
    # (0.96.0: the section's rest, faintly, last)
    return (guid, planes, meshes, getattr(g, "serial", None), session.sid, _ghost_setting(session), clouds,
            _section_ghost(session))  # fmt: skip


def rebuild(session) -> None:
    """build, never silently: what goes wrong is said in the log and the whole model shown. Not done
    again while nothing it depends on has changed (the same cut asked for twice in a row)."""
    LAST["error"] = ""
    try:
        key = _stamp(session)
        # (0.56.1: ... and every mesh it made copies of still has one. "Any copy is there" was true of a hardscape's
        # while the terrain's were gone)
        if LAST.get("key") == key and not missing() and (not key[1] or _copies() or LAST.get("copies") == 0):
            return
        build(session)
        LAST["key"] = _stamp(session)
    except Exception as e:
        ridge_log.caught(e, "cutting the model as a solid")
        LAST["key"] = None
        LAST["error"] = f"{type(e).__name__}: {e}"  # (0.35: said in the panel by the stage, not only the log)
        clear()
