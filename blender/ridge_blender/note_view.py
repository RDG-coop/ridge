"""A dimension's and a leader's line in the view (0.105.45, Fen 261223: "It would be great if dimensions were based
on an actual line that shows up in blender, and that can be TAB edited to change its location and size after the
dimension is created ... Similarly for leaders, they need to be able to be clickable and move the arrow head and
the text location independently ... an actual line that you can tab edit, and it edits the arrow head tip, the
elbow where the arrow line meets the leader and the text location independently").

Dimensions and leaders are drawn over the view, nothing of them in the .blend (0.105.36): there was nothing to
click. Each now has a line of its own, an object (kind NOTE_LINE, its GlobalId on it) whose points lie ON the lines
drawn, so nothing new is seen: a dimension's first point, the two ends of its dimension line, its second point; a
leader's tip, its elbow, where its text begins. Moved in Edit Mode (or the whole line moved), the dimension or
leader takes it at Refresh (`take_edits`, from EditsMixin.apply_edits; the core's `annotate.reshaped` says what
each point changes). Deleted by hand, its item is removed (`deleted_view`). Never read as an element of the IFC."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
GUID = "ridge_guid"
NOTE_LINE = "note_line"
NOTE_KIND = "ridge_note_kind"  # "dimension" or "leader"
DRAWN = "ridge_note_drawn"  # its points as Ridge drew them (local x, y, flat): what moved is told from these
AGAIN = "ridge_note_again"  # its edit was taken (or could not be): drawn again at the next drawing
LIST_OF = {"dimension": "dimensions", "leader": "leaders"}


def _objects():
    return [o for o in bpy.data.objects if o.get(KIND) == NOTE_LINE]


def _points(session, obj) -> np.ndarray:
    """Its points where they are now, local x and y ((n, 2)), read from its own mesh and its own place."""
    from . import view

    if bpy.context.mode != "OBJECT" and obj.mode == "EDIT":
        obj.update_from_editmode()
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    m = np.array(view.world_of(obj), float)
    return (co.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3])[:, :2] / session.scale


def _drawn(obj) -> np.ndarray:
    return np.asarray(list(obj.get(DRAWN) or ()), float).reshape(-1, 2)


def _eps(session) -> float:
    from .ridge_core import annotate

    return 1e-3 * annotate._ft(session.project)


def moved(session) -> dict:
    """{GlobalId: (its points as drawn, as they are now)} for every line moved by hand (or with a point lost)."""
    out = {}
    if session.project is None:
        return out
    for o in _objects():
        was = _drawn(o)
        if not len(was) or o.data is None or o.get(AGAIN):
            continue
        now = _points(session, o)
        if len(now) != len(was) or np.abs(now - was).max() > _eps(session):
            out[str(o[GUID])] = (was, now)
    return out


def pending(session) -> int:
    return len(moved(session))


def _mesh(obj, pts, z, sc) -> None:
    me = obj.data
    me.clear_geometry()
    me.from_pydata([(x * sc, y * sc, z) for x, y in pts], [(k, k + 1) for k in range(len(pts) - 1)], [])
    me.update()
    obj[DRAWN] = [float(v) for p in pts for v in p]


def sync(session) -> int:
    """Every dimension and leader shown has its line, where it is drawn; the lines of those gone are taken away.
    A line moved by hand and not yet taken (Refresh) is left as it is. Returns how many were made or drawn again."""
    from mathutils import Matrix

    from . import view
    from .ridge_core import annotate

    if session.project is None:
        return 0
    sc, oh = session.scale, session.project.origin[2]
    waiting = moved(session)
    have = {str(o[GUID]): o for o in _objects()}
    n = 0
    for kind in (annotate.DIMENSION, annotate.LEADER):
        for m in session.annotations.marks(kind):
            obj = have.pop(m.guid, None)
            if m.problem or not m.handle:
                if obj is not None and m.guid not in waiting:
                    _remove(obj)
                continue
            if m.guid in waiting:
                continue
            pts = [(float(x), float(y)) for x, y in m.handle]
            z = ((m.z if m.z is not None else 0.0) + oh) * sc
            if obj is None:
                me = bpy.data.meshes.new(f"{m.name} line")
                obj = bpy.data.objects.new(f"{m.name} line", me)
                obj[KIND], obj[GUID], obj[NOTE_KIND] = NOTE_LINE, m.guid, kind
                obj.display_type = "WIRE"
                obj.show_in_front = True  # (clicked through the ground it lies on)
                (view.collection("group:terrain") or bpy.context.scene.collection).objects.link(obj)
            elif (not obj.get(AGAIN) and len(_drawn(obj)) == len(pts)
                  and np.abs(_drawn(obj) - np.asarray(pts)).max() <= _eps(session)
                  and abs(float(obj.get("ridge_note_z", 0.0)) - z) < 1e-6):  # fmt: skip
                continue  # (as drawn: nothing touched)
            if bpy.context.mode != "OBJECT" and obj.mode == "EDIT":
                continue  # (being edited: left alone until it is not)
            obj.matrix_world = Matrix.Identity(4)
            _mesh(obj, pts, z, sc)
            obj["ridge_note_z"], obj[AGAIN] = z, False
            n += 1
    for g, obj in have.items():
        if g not in waiting:
            _remove(obj)
    show()
    return n


def show() -> None:
    """Each line shown while its section's checkbox is on (Views › Dimensions, Leaders), as what is drawn of it."""
    from . import labels, switches

    for o in _objects():
        off = not switches.is_on(labels.NOTE_SECTIONS.get(str(o.get(NOTE_KIND)), "dimensions"))
        if o.hide_viewport != off:
            o.hide_viewport = off


def _remove(obj) -> None:
    me = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if me is not None and me.users == 0:
        bpy.data.meshes.remove(me)


def take_edits(session) -> int:
    """Each dimension and leader whose line was moved in the view takes it. One that can't (a point deleted from
    its line, its two points put on one spot) is said, and its line drawn again as it was. Returns how many."""
    from .ridge_core import log as ridge_log

    n = 0
    for guid, (was, now) in moved(session).items():
        obj = next((o for o in _objects() if o.get(GUID) == guid), None)
        try:
            if session.annotations.reshape(guid, [tuple(p) for p in was], [tuple(p) for p in now]):
                n += 1
        except (ValueError, RuntimeError) as e:
            ridge_log.note(f"A dimension's or leader's line was not taken: {e}", "WARNING")
            session.last_result = ("WARNING", f"{e}")
        if obj is not None:
            obj[AGAIN] = True  # (drawn again from the dimension or leader as it now is: `sync`)
    if any(o.get(AGAIN) for o in _objects()):
        sync(session)  # (now: a Refresh that changes nothing else draws nothing again)
    return n


def drop_gone(session) -> None:
    """Lines of dimensions and leaders no longer in the project taken away."""
    from .ridge_core import annotate

    have = set()
    if session.project is not None:
        for kind in (annotate.DIMENSION, annotate.LEADER):
            have |= {n.guid for n in annotate.Note.all(session.project, kind)}
    for o in _objects():
        if o.get(GUID) not in have:
            _remove(o)
