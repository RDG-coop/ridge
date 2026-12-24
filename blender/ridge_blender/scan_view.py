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
from mathutils import Matrix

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
    "shell": (0.82, 0.80, 0.76, 1.0),  # 0.105.42: a light building's outside, one mesh, one color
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
    # (0.105.39, Fen 261223: "We dont need this trunk data": not drawn, those kept from before neither)
    if p is not None and fromscan.trunks_shown(p) and fromscan.settings(p)["show"] != "plants":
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
    # (0.105.39: a copy made by hand carries its original's id: never taken for the part, never removed here)
    have = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == PART and not is_copy(o)}
    session.building_parts = {}  # (0.105.35) the parts drawn, each its building: one whose object is gone was deleted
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
        own = not linked.is_linked(b)
        # 0.105.35 (Fen 261223: "for structures, when you select them all, their origin is still at the 0,0,0 or
        # maybe just for IFC imports"): a linked model's parts all have one origin, under the model's middle at its
        # foot (it was the world's zero): with them all selected the gizmo is on the building, and it turns about
        # its own middle. How far it was moved is read from there (`moved`)
        whole = np.zeros(3)
        if parts:  # (a building with nothing in it yet, or all its layers hidden: nothing to draw)
            every = (np.vstack([np.asarray(q["verts"], float) for q in parts]) + (0.0, 0.0, oz)) * scale
            whole = np.r_[(every[:, :2].min(axis=0) + every[:, :2].max(axis=0)) / 2, every[:, 2].min()]
        for p in parts:
            world = (np.asarray(p["verts"], float) + (0.0, 0.0, oz)) * scale
            # 0.105.24 (Fen 261222: "When I select it theres no outline or gadgets ... have their origins stay with
            # them, have them be able to use widgets"): a part of a building made here has its origin under its own
            # middle, at its foot (it was the world's zero, so its gizmo was far from it); a linked model's parts
            # stay as they were (they are moved as one, by their matrix)
            at = np.r_[(world[:, :2].min(axis=0) + world[:, :2].max(axis=0)) / 2, world[:, 2].min()] if own \
                else whole  # fmt: skip
            key = soil_view._key(world)
            old = have.pop(p["guid"], None)
            fresh = old is None or old.get("ridge_view_key") != key
            obj = soil_view._mesh_object(session, f"{b.Name or 'Building'}: {p['name']}", PART,
                                         (world - at).tolist(), [], p["faces"], bcol, key, COLOURS[p["kind"]],
                                         p["guid"], old)  # fmt: skip
            if fresh:  # (only when drawn anew: one the person moved and Refresh has not taken stays where it is)
                obj.matrix_world = Matrix.Translation(tuple(float(x) for x in at))
                obj[SHAPE] = _shape_key(obj) if own else ""
                # (where Ridge put its origin, as Blender holds it: `moved` measures from it)
                obj[AT] = [float(x) for x in obj.matrix_world.translation]
            if p["kind"] != "opening":
                session.building_parts[p["guid"]] = b.GlobalId
            objs[p["guid"]] = obj
            obj[DRAWN_AS] = obj.name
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
AT = "ridge_at"  # on a building's object: where Ridge put its origin, in the world (0.105.35)
DRAWN_AS = "ridge_drawn_as"  # on a building's object: its own name as Ridge drew it (0.105.39: a copy has another)


def _at(obj):
    """A building object's world matrix, right for one switched off in the view too (a section's cut switches off
    what it slices; `view.world_of`, 0.105.45)."""
    from . import view

    return view.world_of(obj)


def is_copy(obj) -> bool:
    """Whether a building's object is a copy made by hand of one Ridge drew (0.105.39, Fen 261223: "if I want to
    duplicate that object and do so by copying that object and pasting, then adding to the structure, it gets
    confused ... the two might conflict in Ridge because of some ID and then one gets deleted haphazardly"). A copy
    (Ctrl+C then Ctrl+V, Shift+D) carries everything Ridge wrote on the original, its id with it, so there were two
    objects of one part: either could be taken for it, and the other was removed at the next drawing. A copy is the
    one whose name is not the name it was drawn as while the object of that name, with that id, is still there."""
    if obj.get(KIND) != PART or not obj.get(GUID):
        return False
    was = obj.get(DRAWN_AS)
    if not was or was == obj.name:
        return False
    first = bpy.data.objects.get(str(was))
    return first is not None and first is not obj and first.get(GUID) == obj.get(GUID)


def copies() -> list:
    """The building objects that are copies made by hand ([object]): each becomes a part of its own."""
    return [o for o in bpy.data.objects if is_copy(o)]


def take_copies(session) -> int:
    """Each copy made a part of its own in the building its original is in (a copy of a building from a scan
    drawn as one: a building of its own, one part), as Duplicate makes a new Area of an Area; the copy's object
    goes, and Ridge draws the new part. Returns how many."""
    from .ridge_core import log as ridge_log
    from .ridge_core import structures

    sc, oh = session.scale, session.project.origin[2]
    n = 0
    for o in copies():
        try:
            m = np.array(_at(o))
            co = np.array([tuple(v.co) for v in o.data.vertices], float)
            world = (np.column_stack([co, np.ones(len(co))]) @ m.T)[:, :3]
            shape = (o.name, world / sc - (0.0, 0.0, oh), [list(p.vertices) for p in o.data.polygons])
            guid, what = str(o.get(BUILDING) or ""), "GENERIC"
            if o.get("ridge_parts"):  # (a scanned building drawn as one object: a building of its own)
                was = session.project.model.by_guid(guid)
                guid = session.structures.new_building(f"{was.Name or 'Building'} copy")
            else:
                try:
                    el = session.project.model.by_guid(str(o[GUID]))
                    what = next((k for k, _l, cls, _p in structures.MAKE_AS if el.is_a(cls)), "GENERIC")
                except RuntimeError:
                    pass
            session.structures.make_building_parts(guid, what, [shape])
            bpy.data.objects.remove(o, do_unlink=True)
            n += 1
        except Exception as e:  # never silently; the copy stays as it is
            ridge_log.caught(e, "making a copied building part a part of its own")
    if n:
        ridge_log.note(f"{n} copied building part{'' if n == 1 else 's'} made part{'' if n == 1 else 's'} of "
                       "their own")  # fmt: skip
    return n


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
    if not parts:
        return 0
    every = (np.vstack([np.asarray(p["verts"], float) for p in body or parts]) + (0.0, 0.0, oz)) * scale
    at = np.r_[(every[:, :2].min(axis=0) + every[:, :2].max(axis=0)) / 2, every[:, 2].min()]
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
        fresh = old is None or old.get("ridge_view_key") != key
        obj = soil_view._mesh_object(session, f"{name}" + (": openings" if which == "openings" else ""), PART,
                                     (np.asarray(verts, float) - at).tolist(), [], faces, bcol, key,
                                     COLOURS["wall"], ident, old)  # fmt: skip
        if fresh:  # (0.105.35: its origin under its middle, at its foot; it was the world's zero)
            obj.matrix_world = Matrix.Translation(tuple(float(x) for x in at))
            obj[AT] = [float(x) for x in obj.matrix_world.translation]  # (as Blender holds it)
        obj[BUILDING] = b.GlobalId
        obj[DRAWN_AS] = obj.name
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
SHAPE = "ridge_shape_key"  # on a part made here: its shape and place as Ridge drew it (`_shape_key`)


def _world(obj) -> np.ndarray:
    """A mesh object's own vertices where they are in the view ((n, 3)); not what its modifiers make of them."""
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    m = np.array(_at(obj), float)
    return co.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]


def _shape_key(obj) -> str:
    faces = [tuple(p.vertices) for p in obj.data.polygons]
    return soil_view._key(np.round(_world(obj), 4)) + f":{len(faces)}:{hash(tuple(faces)) & 0xFFFFFF:x}"


def reshaped(session) -> list:
    """The parts of buildings made here that were moved, turned, scaled or reshaped in the view since Ridge drew
    them (0.105.24): [object]. Read from the mesh as it is; one being edited (Edit Mode) is read once it is left."""
    carry_unseen()  # (0.105.39: a part moved by its cut copy; one not seen at all, with its building)
    out = []
    for o in bpy.data.objects:
        if is_copy(o):  # (0.105.39: a copy is a new part, not its original reshaped)
            continue
        if o.get(KIND) != PART or not o.get(SHAPE) or o.type != "MESH" or o.mode == "EDIT":
            continue
        if _shape_key(o) != o[SHAPE]:
            out.append(o)
    return out


def take_reshaped(session) -> int:
    """Each of them written to the IFC as it now is (`structures.set_part_shape`). Returns how many."""
    from .ridge_core import log as ridge_log
    from .ridge_core import structures

    sc, oz = session.scale, session.project.origin[2]
    n = 0
    for o in reshaped(session):
        try:
            el = session.project.model.by_guid(o.get(GUID))
            faces = [list(p.vertices) for p in o.data.polygons]
            # (in the design state shown: in an iteration, a copy of its own there; 0.105.24)
            now = structures.reshape_in_state(
                session.project, el, session.sid, _world(o) / sc - (0.0, 0.0, oz), faces
            )
            o[GUID] = now.GlobalId
            o["ridge_view_key"] = ""  # (drawn again from the IFC at the redraw, its origin under it)
            o[SHAPE] = _shape_key(o)
            n += 1
        except Exception as e:  # never silently; the part stays as the person left it in the view
            ridge_log.caught(e, f"taking the changed shape of {o.name}")
    if n:
        session.ifc_dirty = True
    return n


def carry_unseen() -> int:
    """A building moved by hand under a cut takes its unseen parts with it (0.105.39, Fen 261223: "it leaves
    behind a bunch of the building elements"). A part wholly outside the cut is switched off and nothing of it is
    shown: it cannot be selected, so it stayed where it was while the rest of its building moved. Where every part
    of a building that is seen was moved the same way from where Ridge drew it (`AT`), the parts that are not seen
    are moved that way too. Returns how many."""
    from mathutils import Matrix

    from . import section_solid

    section_solid.carry_moves()  # (first: the parts moved by their cut copies)
    by = {}
    for o in bpy.data.objects:
        if o.get(KIND) == PART and o.get(BUILDING) and o.get(AT) is not None:
            by.setdefault(o[BUILDING], []).append(o)
    n = 0
    for parts in by.values():
        unseen = [o for o in parts if o.get(section_solid.OFF) and not section_solid.stand_ins(o)]
        seen = [o for o in parts if o not in unseen]
        if not unseen or not seen:
            continue

        def delta(o):
            return _at(o) @ Matrix.Translation([-float(v) for v in o[AT]])

        d0 = delta(seen[0])
        same = all(np.allclose(np.array(delta(o)), np.array(d0), atol=1e-5) for o in seen[1:])
        if not same or np.allclose(np.array(d0), np.eye(4), atol=1e-6):
            continue  # (not moved, or its parts moved each their own way: nothing to follow)
        for o in unseen:
            if np.allclose(np.array(delta(o)), np.eye(4), atol=1e-6):
                o.matrix_world = d0 @ _at(o)
                n += 1
    return n


def moved(session) -> dict:
    """{building GlobalId: the 4x4 world matrix one of its linked parts was moved by} (none when none moved)."""
    carry_unseen()  # (0.105.39: a part moved by its cut copy; one not seen at all, with its building)
    out = {}
    for o in bpy.data.objects:
        if is_copy(o):  # (0.105.39: a copy is a new part, not its original moved)
            continue
        if o.get(KIND) != PART or not o.get(BUILDING) or o.get(BUILDING) in out or o.get(SHAPE):
            continue  # (0.105.24: a part made here is read by its own shape, `reshaped`)
        m = np.array(_at(o))
        at = o.get(AT)
        if at is not None:  # (0.105.35: its origin is under the building, not the world's zero: from there)
            back = np.eye(4)
            back[:3, 3] = -np.asarray(at, float)
            m = m @ back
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


def removed(session) -> dict:
    """{part's GlobalId: its building's} for the parts Ridge drew whose object is not there any more (0.105.35,
    Fen 261223: "the ability to delete specific structures elements"): deleted in the view, taken out of the
    building at Refresh."""
    drawn = dict(getattr(session, "building_parts", None) or {})
    if not drawn or session.project is None:
        return {}
    here = {o.get(GUID) for o in bpy.data.objects if o.get(KIND) == PART and not is_copy(o)}
    return {g: b for g, b in drawn.items() if g not in here}


def take_removed(session) -> int:
    """Each of them taken out of its building (`structureservice.remove_parts`), said in the log. Returns how many."""
    from .ridge_core import log as ridge_log

    gone = removed(session)
    by_building = {}
    for g, b in gone.items():
        by_building.setdefault(b, []).append(g)
    n = 0
    for b, parts in by_building.items():
        try:
            ridge_log.note(session.structures.remove_parts(b, parts))
            n += len(parts)
        except Exception as e:  # never silently; drawn again at the redraw
            ridge_log.caught(e, "taking a deleted part out of its building")
        for g in parts:
            session.building_parts.pop(g, None)
    return n


def pending(session) -> int:
    return len(moved(session)) + len(reshaped(session)) + len(removed(session)) + len(copies())


def take_edits(session) -> int:
    """Each linked building moved or turned in the view: its Shift and Turn set so it stays where it was put (only
    its turn about the vertical is kept: a tilt is let go). Returns how many."""
    import math

    from .ridge_core import linked

    done = take_copies(session)  # (0.105.39: a part copied by hand: a part of its own)
    done += take_removed(session)  # (0.105.35: a part whose object was deleted)
    done += take_reshaped(session)  # (0.105.24: parts made here, each as it was left)
    sc = session.scale
    from .ridge_core import structures

    for g, m in moved(session).items():
        b = session.project.model.by_guid(g)
        if not linked.is_linked(b):  # (0.91.0: any other building: its parts moved and turned where they are)
            th = math.atan2(m[1, 0], m[0, 0])
            structures.move(
                session.project, b, float(m[0, 3]) / sc, float(m[1, 3]) / sc, th, (0.0, 0.0), sid=session.sid
            )  # (0.105.24: in an iteration, there only)
            for o in bpy.data.objects:
                if o.get(KIND) == PART and o.get(BUILDING) == g:
                    o.matrix_world = Matrix.Identity(4)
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
                o.matrix_world = Matrix.Identity(4)  # (drawn where it now is at the redraw)
                o["ridge_view_key"] = ""
        done += 1
    if done:
        session.ifc_dirty = True
    return done
