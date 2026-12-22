"""The buildings, drawn (0.32, Fen 261206: those brought in from a scan; 0.33: every building, Structures).

Each part (a wall, a roof face, a window, a door) is an object of its own in Hardscape + Structures ▸
Buildings, from `fromscan.shapes`: the walls cut by their openings (a Boolean modifier, the openings hidden
cutters). Only the buildings standing in this state's phase are drawn: one a phase demolishes is drawn in that
phase and gone after it. In Bonsai mode the buildings are Bonsai's own (real, editable IfcWall, IfcRoof,
IfcWindow, IfcDoor): Ridge draws none of its own and only hides those demolished before this phase.
"""

from __future__ import annotations

import bpy
import numpy as np

from . import soil_view, view
from .ridge_core.naming import Names

KIND = "ridge_kind"
GUID = "ridge_guid"
PART = "scan_building"  # a building part's object
BUILDING = "ridge_building"  # the building's GlobalId on each of its parts' objects

COLOURS = {  # the viewport's solid colours (Object colour)
    "wall": (0.86, 0.83, 0.77, 1.0),
    "roof": (0.42, 0.30, 0.26, 1.0),
    "window": (0.40, 0.58, 0.78, 1.0),
    "door": (0.46, 0.31, 0.19, 1.0),
    "opening": (0.2, 0.2, 0.2, 1.0),
    "step": (0.86, 0.83, 0.77, 1.0),  # 0.33: a step between roof levels, a wall
    "other": (0.70, 0.70, 0.70, 1.0),  # 0.33: a part of another kind (an architect's, Bonsai's)
}


def _bonsai(session) -> None:
    """Bonsai's own building objects: hidden when the building is demolished before this phase, or hidden in
    Structures (0.33: every building)."""
    from . import display
    from .ridge_core import fromscan, phases, structures

    tool = display.bonsai_tool()
    if tool is None:
        return
    pid = phases.phase_of_state(session.project, session.sid)
    for b in structures.buildings(session.project):
        up = fromscan.standing(session.project, b, pid) and not structures.hidden(b)
        for p in fromscan.shapes(session.project, b):
            obj = tool.Ifc.get_object(session.project.model.by_guid(p["guid"]))
            if obj is None or p["kind"] == "opening":
                continue
            try:
                obj.hide_set(not up)
            except RuntimeError:
                pass
            obj.hide_render = not up


TRUNKS = "scan_trunks"


def show_trunks(session):
    """The scanned trees' traced trunks (0.33, Ridge Points' `trunks`), one line object in Planting, drawn when
    scanned trees are shown as points or both (as plants, the plant is the tree). Returns it, or None."""
    from . import linestyle
    from .ridge_core import fromscan

    old = next((o for o in bpy.data.objects if o.get(KIND) == TRUNKS), None)
    p = session.project
    lines = []
    if p is not None and fromscan.settings(p)["show"] != "plants":
        for el in fromscan.scanned(p, "tree"):
            lines += [np.asarray(t, float) for t in fromscan.trunks(el)]
    parent = view.collection("group:planting")
    if not lines or parent is None:
        if old is not None:
            linestyle.remove(old)
        return None
    col = view.sub_collection("scan_trunks", Names.layer("scan_trunks"), parent)
    return linestyle.lines(session, Names.layer("scan_trunks"), "trunk", col, polylines=lines, old=old,
                           ground=False, tag={KIND: TRUNKS})  # fmt: skip


def show(session) -> int:
    """Draw the buildings standing in this state's phase; returns how many parts are drawn (and the scanned
    trees' trunks: show_trunks)."""
    try:
        show_trunks(session)
    except Exception as e:  # (never silently: said in the log, the buildings still drawn)
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "drawing the scanned trees' trunks")
    have = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == PART}
    if getattr(session, "mode", "") == "bonsai":
        for obj in have.values():
            soil_view._remove(obj)
        _bonsai(session)
        return 0
    parent = view.collection("group:hardscape")
    found = session.structures.buildings_to_draw() if parent is not None and session.project is not None else []
    col = view.sub_collection("buildings", Names.layer("buildings"), parent) if found else None
    oz, scale = session.project.origin[2] if session.project is not None else 0.0, session.scale
    n = 0
    texts = []
    from .ridge_core import fromscan, linked

    joined = {b.GlobalId for b, _p in found if not linked.is_linked(b)} & {
        e.GlobalId for e in fromscan.scanned(session.project, "building")} if found else set()  # fmt: skip
    for b, parts in found:
        try:  # (its name over its middle, at its top: Label structures, 0.71.0)
            allv = np.vstack([np.asarray(p["verts"], float) for p in parts if p["kind"] != "opening"])
            mid = allv[:, :2].min(axis=0) / 2 + allv[:, :2].max(axis=0) / 2
            texts.append((b.Name or "Building", tuple(float(x) for x in (np.r_[mid, allv[:, 2].max()] + (0, 0, oz))
                                                        * scale)))  # fmt: skip
        except ValueError:
            pass
        # 0.71.0 (Fen 261215: "can each building go under a sub collection under structures, so it stays organized?")
        bcol = view.sub_collection(f"building:{b.GlobalId}", b.Name or "Building", col)
        if b.GlobalId in joined:  # 0.102.0 (Fen 261220: "each mesh separate for each individual face ... joined")
            n += _draw_joined(session, b, parts, bcol, have, oz, scale)
            continue
        cutters, objs = {}, {}
        for p in parts:
            verts = ((np.asarray(p["verts"], float) + (0.0, 0.0, oz)) * scale).tolist()
            obj = soil_view._mesh_object(session, f"{b.Name or 'Building'}: {p['name']}", PART, verts, [],
                                         p["faces"], bcol, soil_view._key(verts), COLOURS[p["kind"]], p["guid"],
                                         have.pop(p["guid"], None))  # fmt: skip
            objs[p["guid"]] = obj
            if p.get("styles"):  # (0.73.0: an architect's own materials, glass see-through)
                _apply_styles(obj, p["styles"], p.get("style_ids"))
            obj[BUILDING] = b.GlobalId
            obj["ridge_part"] = p["kind"]
            obj.hide_select = False  # (selectable: picking one selects its building in the list)
            if p["kind"] == "opening":  # a cutter: works hidden
                _cutter(obj)
                cutters[p["guid"]] = obj
            n += 1
        for p in parts:
            if p["kind"] != "wall":
                continue
            wall = objs[p["guid"]]
            el = session.project.model.by_guid(p["guid"])
            mine = [cutters[r.RelatedOpeningElement.GlobalId] for r in (el.HasOpenings or ())
                    if r.RelatedOpeningElement.GlobalId in cutters]  # fmt: skip
            _cut_by(wall, mine)
    for obj in have.values():
        soil_view._remove(obj)
    if col is not None:
        view.drop_empty_subs(col)
    session.building_label_texts = texts
    return n


JOINED = "building"  # (0.102.0) a Ridge Points building's parts as one object: its ridge_part


def _cutter(obj) -> None:
    obj.display_type = "WIRE"
    obj.hide_render = True
    try:
        obj.hide_set(True)
    except RuntimeError:
        pass


def _cut_by(obj, cutters) -> None:
    """obj cut by each of cutters (its openings), with a Boolean each; the old ones taken off first."""
    for m in [m for m in obj.modifiers if m.name.startswith("Ridge opening")]:
        obj.modifiers.remove(m)
    for k, c in enumerate(cutters):
        m = obj.modifiers.new(f"Ridge opening {k + 1}", "BOOLEAN")
        m.operation, m.object = "DIFFERENCE", c


def _draw_joined(session, b, parts, bcol, have, oz, scale) -> int:
    """A Ridge Points building drawn as one object (0.102.0, Fen 261220: "buildings come in with each mesh separate
    for each individual face, these should probably be joined"): its walls, roofs, windows and doors one mesh, each
    face with its part's color; its openings one hidden cutter. The IFC keeps every part. Returns 1 (or 2 with the
    cutter)."""
    body = [p for p in parts if p["kind"] != "opening"]
    holes = [p for p in parts if p["kind"] == "opening"]
    name = b.Name or "Building"
    made = 0
    for which, group in (("body", body), ("openings", holes)):
        ident = f"{b.GlobalId}:{which}"
        old = have.pop(ident, None)
        if not group:
            if old is not None:
                soil_view._remove(old)
            continue
        verts, faces, slots, idx = [], [], [], []
        for p in group:
            base = len(verts)
            verts.extend(((np.asarray(p["verts"], float) + (0.0, 0.0, oz)) * scale).tolist())
            faces.extend([[i + base for i in f] for f in p["faces"]])
            styles = p.get("styles") or [(f"Ridge building {p['kind']}", COLOURS[p["kind"]])]
            ids = p.get("style_ids")
            ids = [0] * len(p["faces"]) if ids is None or len(ids) != len(p["faces"]) else list(ids)
            here = []
            for st in styles:
                st = (st[0], tuple(float(c) for c in st[1]))
                if st not in slots:
                    slots.append(st)
                here.append(slots.index(st))
            idx.extend(here[int(k)] if int(k) < len(here) else here[0] for k in ids)
        key = soil_view._key(verts, idx) + soil_view._key([len(f) for f in faces])
        obj = soil_view._mesh_object(session, f"{name}" + (": openings" if which == "openings" else ""), PART,
                                     verts, [], faces, bcol, key, COLOURS["wall"], ident, old)  # fmt: skip
        obj[BUILDING] = b.GlobalId
        obj["ridge_part"] = JOINED if which == "body" else "opening"
        obj["ridge_parts"] = ",".join(p["guid"] for p in group)  # (its parts in the IFC: Add selected to building)
        obj.hide_select = False
        if which == "body":
            _apply_styles(obj, slots, idx)
        else:
            _cutter(obj)
        made += 1
    body_obj = next((o for o in bcol.objects if o.get(GUID) == f"{b.GlobalId}:body"), None)
    cut = next((o for o in bcol.objects if o.get(GUID) == f"{b.GlobalId}:openings"), None)
    if body_obj is not None:
        _cut_by(body_obj, [cut] if cut is not None else [])
    return made


MATERIAL_PREFIX = "Ridge linked: "  # (0.73.0) a linked model's materials, one per style name and colour


def _material_for(name, rgba):
    """A Blender material for an architect's surface style (made once, found by its name and colour)."""
    from . import display

    key = f"{MATERIAL_PREFIX}{name} " + "".join(f"{int(round(c * 255)):02x}" for c in rgba)
    if rgba[3] < 0.999:
        return display._translucent(key, tuple(rgba))
    return display._material(key, colour=tuple(rgba))


def _apply_styles(obj, styles, ids) -> None:
    """A linked part's materials (0.73.0, Fen 261215: "the IFC import doesnt preserve materials, window transparency,
    etc."): each face takes its own style's material. Only when they differ from what it has."""
    import hashlib

    key = hashlib.sha1(repr((styles, None if ids is None else np.asarray(ids).tolist())).encode()).hexdigest()[:12]
    if obj.get("ridge_styles_key") == key and len(obj.data.materials) == len(styles):
        return
    me = obj.data
    me.materials.clear()
    for name, rgba in styles:
        me.materials.append(_material_for(name, rgba))
    n = len(me.polygons)
    idx = np.zeros(n, np.int32) if ids is None or len(ids) != n else np.asarray(ids, np.int32)
    me.polygons.foreach_set("material_index", idx)
    me.update()
    if len(styles) == 1:
        obj.color = tuple(styles[0][1])  # (the solid view's object colour too)
    obj["ridge_styles_key"] = key


# 0.71.0 (Fen 261215: "be able to move it in Blender in XYZ"): a linked building's parts moved (G) or turned (R)
# in the view are its Shift and Turn, taken at Refresh as any edit is; its parts are then drawn where it now is.
def moved(session) -> dict:
    """{building GlobalId: the 4x4 world matrix one of its linked parts was moved by} (none when none moved)."""
    out = {}
    for o in bpy.data.objects:
        if o.get(KIND) != PART or not o.get(BUILDING) or o.get(BUILDING) in out:
            continue
        m = np.array(o.matrix_world)
        if np.allclose(m, np.eye(4), atol=1e-6):
            continue
        out[o[BUILDING]] = m
    if not out or session.project is None:
        return {}
    keep = {}
    for g, m in out.items():  # (0.91.0: every building, not only a linked one: structures.move)
        try:
            session.project.model.by_guid(g)
        except RuntimeError:
            continue
        keep[g] = m
    return keep


def pending(session) -> int:
    return len(moved(session))


def take_edits(session) -> int:
    """Each linked building moved or turned in the view: its Shift and Turn set so it stays where it was put (only
    its turn about the vertical is kept: a tilt is let go). Returns how many."""
    import math

    from .ridge_core import linked

    done = 0
    sc = session.scale
    from .ridge_core import structures

    for g, m in moved(session).items():
        b = session.project.model.by_guid(g)
        if not linked.is_linked(b):  # (0.91.0: any other building: its parts moved and turned where they are)
            th = math.atan2(m[1, 0], m[0, 0])
            structures.move(session.project, b, float(m[0, 3]) / sc, float(m[1, 3]) / sc, th, (0.0, 0.0))
            for o in bpy.data.objects:
                if o.get(KIND) == PART and o.get(BUILDING) == g:
                    o.matrix_world = np.eye(4).tolist()
                    o["ridge_view_key"] = ""  # (drawn where it now is at the redraw)
            done += 1
            continue
        p = linked.params(b)
        th = math.atan2(m[1, 0], m[0, 0])
        c, s = math.cos(th), math.sin(th)
        sx, sy = p["ShiftX"], p["ShiftY"]
        t = m[:3, 3] / sc
        turn = (p["Rotation"] + math.degrees(th) + 180.0) % 360.0 - 180.0
        session.project.set_pset(b, linked.PSET, {
            "ShiftX": c * sx - s * sy + float(t[0]), "ShiftY": s * sx + c * sy + float(t[1]),
            "ShiftZ": p["ShiftZ"] + float(t[2]), "Rotation": turn})  # fmt: skip
        for o in bpy.data.objects:
            if o.get(KIND) == PART and o.get(BUILDING) == g:
                o.matrix_world = np.eye(4).tolist()  # (drawn where it now is at the redraw)
                o["ridge_view_key"] = ""
        done += 1
    if done:
        session.ifc_dirty = True
    return done
