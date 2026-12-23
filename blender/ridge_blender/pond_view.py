"""A drawn pond's outline in the view (0.99.0, Fen 261220: "When I add a new drawn pond, it comes up in the layers as
'plan outline drawn', feel like this should be labelled as something more clearly pond / water related. Also when I
click the list item under the water tab, it does not select the outline"): each pond's outline is a mesh of its own,
"Pond outline <name>", in the Water folder, draped on the ground (kind POND_OUTLINE, the pond's id on it). Reshaped in
Edit Mode, the pond takes the new outline at Refresh (take_edits, from EditsMixin.apply_edits), as a plan's does.
Never read as an element of the IFC."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
POND_OUTLINE = "pond_outline"
POND = "ridge_pond"


def _objects():
    return [o for o in bpy.data.objects if o.get(KIND) == POND_OUTLINE]


def outline_object(session, ident):
    """The pond's outline object, made (on the ground) when it has none. Returns it, or None."""
    from . import view
    from .ridge_core import water
    from .ridge_core.sampling import GradeSampler

    p = water.pond(session.project, ident, session.sid)
    obj = next((o for o in _objects() if o.get(POND) == str(ident)), None)
    if obj is not None or p is None or p["geom"] is None:
        return obj
    sc, oz = session.scale, session.project.origin[2]
    ring = np.asarray(p["geom"].exterior.coords, float)[:-1, :2]
    z = np.asarray(GradeSampler(session.project, session.sid).sample(ring), float)
    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
    name = f"Pond outline {p['name']}"
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x * sc, y * sc, (h + oz) * sc) for (x, y), h in zip(ring, z, strict=True)], [],
                   [list(range(len(ring)))])  # fmt: skip
    obj = bpy.data.objects.new(name, me)
    obj[KIND], obj[POND] = POND_OUTLINE, str(ident)
    obj.display_type = "WIRE"
    parent = view.collection("group:terrain")
    col = view.sub_collection("water", "Water", parent) if parent is not None else bpy.context.scene.collection
    col.objects.link(obj)
    return obj


def _shape(session, obj):
    import shapely

    sc = session.scale
    mw = obj.matrix_world
    if bpy.context.mode != "OBJECT" and obj.mode == "EDIT":
        obj.update_from_editmode()
    co = np.array([(mw @ v.co)[:2] for v in obj.data.vertices], float) / sc
    polys = [shapely.Polygon(co[list(f.vertices)]) for f in obj.data.polygons if len(f.vertices) >= 3]
    return shapely.union_all([shapely.make_valid(q) for q in polys]) if polys else None


def moved(session) -> dict:
    """{pond id: its outline as drawn now} where that differs from the pond's own."""
    from .ridge_core import water, workarea

    out = {}
    if session.project is None:
        return out
    for o in _objects():
        p = water.pond(session.project, o.get(POND), session.sid)
        if p is None or p["geom"] is None:
            continue
        g = _shape(session, o)
        if g is not None and not g.is_empty and not workarea.same(g, p["geom"]):
            out[o[POND]] = g
    return out


def take_edits(session) -> int:
    """Each pond whose outline was reshaped in the view takes it. Returns how many."""
    from .ridge_core import water, workarea

    n = 0
    for ident, g in moved(session).items():
        water.set_geom(session.project, ident, workarea.checked(g), session.sid)  # (0.105.24: in this state)
        n += 1
    if n:
        session.ifc_dirty = True
    return n


def renamed(session) -> None:
    """Each outline named after its pond again (after a rename)."""
    from .ridge_core import water

    for o in _objects():
        p = water.pond(session.project, o.get(POND), session.sid)
        if p is not None and o.name != f"Pond outline {p['name']}":
            o.name = o.data.name = f"Pond outline {p['name']}"


def drop_gone(session) -> None:
    """Outlines of ponds no longer in the project taken away."""
    from .ridge_core import water

    have = {p["id"] for p in water.ponds(session.project, session.sid)} if session.project is not None else set()
    for o in _objects():
        if o.get(POND) not in have:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
