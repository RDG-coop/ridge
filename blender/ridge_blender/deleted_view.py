"""What Ridge drew for an item of one of its lists, deleted by hand in the view or the Outliner (0.105.39, Fen
261223: "When you delete a ridge object in the blender or QGIS outliner, should ridge check in and see if it should
delete the related Ridge objects? If not, the ridge info stays in the panels, but is gone from the actual file,
which is an issue").

Plants, objects, Areas, Alignments, Targets, a TIN's inputs and the parts of a building are read by their own
code (`edits._diff`, `tin_view`, `scan_view.removed`). The rest of what stands for an item with a row in a list
was only drawn: a section's line, a plan's, a pond's or a work area's outline, a clearing's outline, a building
from a scan drawn as one object. Deleted by hand it was gone from the view while its row, and the item in the
project, stayed; some came back at the next drawing, some never.

Now such a deletion is a change waiting, as a move is: counted with the pending edits, and at Refresh the item is
removed the way its row's bin removes it (by design state, where its list is). Nothing is removed before Refresh.

How a deletion by hand is told from Ridge taking its own drawing away (a row's eye closed, another state shown, a
switch off): after everything Ridge does (`note`: at the end of every drawing of the view, of every operator and
panel field of Ridge's, and after Blender's Undo and Redo) the objects there are noted afresh. An object noted
then and gone when the pending edits are counted was not taken away by Ridge.

What only a picture is (the terrain, contours, stations, a building's label) is not here: drawn again when the
view is.

0.105.44 (Fen 261223: "Can you build all the items in the 'asked for by you but not built yet'"): three more kinds
whose lists are their own (`OWN`): a **hardscape** (its layers are an object each: it is deleted when none of them
is left), a **point cloud** (the project lets go of the cloud; its file is where it was) and a **linked CAD
drawing** (when no object of the drawing is left; one of its layers deleted alone comes back at the next drawing).
Dimensions, leaders and spot elevations have no object to delete: they are drawn over the view.
"""

from __future__ import annotations

import bpy

from .ridge_core import log as ridge_log

GUID = "ridge_guid"
KIND = "ridge_kind"


def _hardscape_rows(session) -> set:
    return {str(r.id) for r in session.hardscape.hardscape_items()}


def _cloud_rows(session) -> set:
    from .ridge_core import pointclouds

    return {el.GlobalId for el in pointclouds.point_clouds(session.project, session.sid)}


def _remove_hardscape(session, ident):
    session.hardscape.remove_hardscape(ident)
    return "its hardscape removed"


def _remove_cloud(session, ident):
    from .ridge_core import edits

    edits.delete(session.project, session.project.model.by_guid(ident), session.sid)
    return "the project let go of the point cloud (its file is where it was)"


# the lists that are their own (not the standard list): {key: (the ids of its rows now, how one is removed)}
OWN = {"hardscape": (_hardscape_rows, _remove_hardscape), "point_clouds": (_cloud_rows, _remove_cloud)}


def drawn_now() -> dict:
    """{object's name: (its list's key, the item's id)} for every object there now that stands for an item."""
    from . import (
        cad_view,
        display,
        hardscape_view,
        note_view,
        plan_view,
        pond_view,
        scan_view,
        section_view,
        work_area,
    )

    out = {}
    cad = {}  # (a linked drawing's objects: in its own collection, which says whose they are)
    for col in bpy.data.collections:
        role = str(col.get("ridge_role") or "")
        if role.startswith("cad:"):
            for o in col.objects:
                cad[o.name] = role[len("cad:") :]
    for o in bpy.data.objects:
        kind = o.get(KIND)
        if o.name in cad and kind == cad_view.KIND:  # (0.105.44)
            out[o.name] = ("cad", cad[o.name])
            continue
        if not kind:
            continue
        if kind == hardscape_view.HS and o.get(GUID):  # (0.105.44: each of its layers; gone when all are)
            out[o.name] = ("hardscape", str(o[GUID]))
        elif kind == "pointcloud" and o.get(GUID):  # (0.105.44)
            out[o.name] = ("point_clouds", str(o[GUID]))
        elif kind == section_view.SECTION and o.get(GUID):
            out[o.name] = ("sections", str(o[GUID]))
        elif kind == plan_view.PLAN_OUTLINE and o.get(plan_view.PLAN):
            out[o.name] = ("plans", str(o[plan_view.PLAN]))
        elif kind == note_view.NOTE_LINE and o.get(GUID):  # (0.105.45: a dimension's or a leader's line)
            out[o.name] = (note_view.LIST_OF.get(str(o.get(note_view.NOTE_KIND)), "dimensions"), str(o[GUID]))
        elif kind == pond_view.POND_OUTLINE and o.get(pond_view.POND):
            out[o.name] = ("ponds", str(o[pond_view.POND]))
        elif kind == work_area.OUTLINE and o.get(work_area.AREA):
            out[o.name] = ("work_areas", str(o[work_area.AREA]))
        elif kind == display.CLEARING and o.get(GUID):
            out[o.name] = ("clearing", str(o[GUID]))
        elif (kind == scan_view.PART and o.get("ridge_part") == scan_view.JOINED and o.get(scan_view.BUILDING)
              and not scan_view.is_copy(o)):  # fmt: skip
            out[o.name] = ("buildings", str(o[scan_view.BUILDING]))
    return out


def note(session) -> None:
    """What stands for an item now, noted: called after everything Ridge does. Never in the way of it."""
    try:
        session.drawn_items = drawn_now() if getattr(session, "project", None) is not None else {}
    except Exception as e:  # never silently
        ridge_log.caught(e, "noting what Ridge drew for its lists")


def deleted(session) -> list:
    """[(list's key, item's id, the object's name)] of the items whose object was deleted by hand: noted when Ridge
    last did something, not there now, and the item still in its list in the state shown."""
    drawn = dict(getattr(session, "drawn_items", None) or {})
    if not drawn or getattr(session, "project", None) is None:
        return []
    there = {o.name for o in bpy.data.objects}
    still = {(key, ident) for key, ident in drawn_now().values()}  # (drawn by another object: not gone)
    out, rows = [], {}
    for name, (key, ident) in drawn.items():
        if name in there or (key, ident) in still:
            continue
        if key not in rows:
            try:
                rows[key] = OWN[key][0](session) if key in OWN else {str(r.id) for r in session.kept_items(key)}
            except Exception as e:  # never silently; that list's are left alone
                ridge_log.caught(e, f"reading the {key} list for what was deleted in the view")
                rows[key] = set()
        # (one item once, however many objects stood for it: a hardscape's layers, a drawing's pieces)
        if ident in rows[key] and not any((k, i) == (key, ident) for k, i, _n in out):
            out.append((key, ident, name))
    return out


def pending(session) -> int:
    return len(deleted(session))


def take(session) -> int:
    """Each of them removed as its row's bin removes it; what can't be is said and its drawing comes back. Returns
    how many were removed."""
    n = 0
    for key, ident, name in deleted(session):
        try:
            said = OWN[key][1](session, ident) if key in OWN else session.kept_remove(key, ident)
            ridge_log.note(f"Deleted in the view: {name}" + (f" ({said})" if isinstance(said, str) and said else ""))
            n += 1
        except Exception as e:  # never silently
            ridge_log.caught(e, f"removing {name}, deleted in the view")
    if n:
        session.ifc_dirty = True
    # (0.105.44: noted afresh, not forgotten: a Refresh with nothing to draw again left nothing noted, and what was
    # deleted by hand straight after it was never seen)
    note(session)
    return n
