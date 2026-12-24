"""A point cloud's hidden areas, each with an outline that can be reshaped in the view (0.105.56, Fen 261224: "have
this be a list with our standard list functions that you can add and subtract items from either by drawing, or by
selecting a polygon. And they should be editable").

As a work area's is (`work_area.outline_object`, 0.79.0): an area has no object until its Edit is pressed; then a
flat mesh of its outline, which is reshaped in Edit Mode and taken at Refresh (`take_edits`, with the other edits
made by hand). Its object deleted by hand shows the area again (`take_edits` too). An outline whose area is gone
is taken away (`drop_gone`). Nothing is stored but the areas themselves, on their cloud.
"""

from __future__ import annotations

import bpy
import numpy as np

from .ridge_core import log as ridge_log

OUTLINE = "cloud_hidden_outline"  # ridge_kind of an area's outline, to reshape
AREA = "ridge_cloud_hidden_id"  # on it: its row's id, "<the cloud's id>:<its number>"
_MADE = {}  # {the row's id: its outline's name}: made here, not yet taken away (a deletion is read from it)


def reset() -> None:
    _MADE.clear()


def _objects() -> list:
    return [o for o in bpy.data.objects if o.get("ridge_kind") == OUTLINE]


def outline_object(session, ident):
    """The outline of the hidden area `ident`, made when it is not there yet; None when the area is gone."""
    from . import view

    ident = str(ident)
    obj = next((o for o in _objects() if o.get(AREA) == ident), None)
    if obj is not None:
        return obj
    poly = session.plants.cloud_hidden_outline(ident)
    if poly is None:
        return None
    sc, oh = session.scale, session.project.origin[2]
    ring = np.asarray(poly.exterior.coords, float)[:-1, :2]
    name = f"Hidden area {int(ident.rpartition(':')[2]) + 1}"
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x * sc, y * sc, oh * sc) for x, y in ring], [], [list(range(len(ring)))])
    obj = bpy.data.objects.new(name, me)
    obj["ridge_kind"], obj[AREA] = OUTLINE, ident
    obj.display_type = "WIRE"
    obj.show_in_front = True
    col = view.collection("group:surveys") or view.collection("group:terrain") or bpy.context.scene.collection
    col.objects.link(obj)
    _MADE[ident] = obj.name
    return obj


def _drawn(session, obj):
    import shapely

    if bpy.context.mode != "OBJECT" and obj.mode == "EDIT":
        obj.update_from_editmode()
    mw = obj.matrix_world
    co = np.array([(mw @ v.co)[:2] for v in obj.data.vertices], float) / session.scale
    polys = [shapely.Polygon(co[list(f.vertices)]) for f in obj.data.polygons if len(f.vertices) >= 3]
    return shapely.union_all([shapely.make_valid(q) for q in polys]) if polys else None


def moved(session) -> dict:
    """{row id: its outline as drawn now} where that differs from the area's own."""
    out = {}
    if session.project is None:
        return out
    for o in _objects():
        poly = session.plants.cloud_hidden_outline(o.get(AREA))
        if poly is None:
            continue
        g = _drawn(session, o)
        if g is not None and not g.is_empty and not g.equals_exact(poly, 1e-4):
            out[str(o[AREA])] = g
    return out


def deleted(session) -> list:
    """The row ids whose outline was made here and is in the file no more: deleted by hand."""
    have = {str(o.get(AREA)) for o in _objects()}
    return [i for i in _MADE if i not in have and session.plants.cloud_hidden_outline(i) is not None]


def pending(session) -> int:
    return len(moved(session)) + len(deleted(session))


def take_edits(session) -> int:
    """Each hidden area whose outline was reshaped takes it; each whose outline was deleted is shown again. The
    areas' numbers change when one goes, so every outline is taken away after that (made again by Edit). Returns
    how many changed."""
    n = 0
    for ident, g in moved(session).items():
        try:
            n += bool(session.plants.reshape_cloud_hidden(ident, g))
        except ValueError as e:  # (not a closed shape any more: said, the area kept as it was)
            ridge_log.caught(e, "taking a hidden area's reshaped outline")
    gone = sorted(deleted(session), key=lambda i: -int(i.rpartition(":")[2]))
    for ident in gone:
        try:
            session.plants.remove_cloud_hidden(ident)
            n += 1
        except ValueError as e:
            ridge_log.caught(e, "showing a hidden area again")
    if gone:
        take_away()
    return n


def take_away() -> None:
    """Every outline out of the view (after a row was removed: the rows' numbers have changed)."""
    for o in _objects():
        bpy.data.objects.remove(o, do_unlink=True)
    _MADE.clear()


def drop_gone(session) -> None:
    """Outlines of areas no longer hidden taken away."""
    for o in _objects():
        if session.project is None or session.plants.cloud_hidden_outline(o.get(AREA)) is None:
            _MADE.pop(str(o.get(AREA)), None)
            bpy.data.objects.remove(o, do_unlink=True)
