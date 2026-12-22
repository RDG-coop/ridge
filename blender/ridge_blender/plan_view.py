"""A plan's outline in the view (0.72.0, Fen 261215: "when I click Draw a new plan, it creates a new shape, but then
the shape never becomes a plan"): Draw new makes the plan at once, and its rectangle stays as its outline, a mesh
of its own (kind PLAN_OUTLINE, the plan's id on it). Reshaped in Edit Mode, the plan takes the new outline at
Refresh, as a section's line does (take_edits, from EditsMixin.apply_edits). Never read as an element of the IFC."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
PLAN_OUTLINE = "plan_outline"
PLAN = "ridge_plan"


def _objects():
    return [o for o in bpy.data.objects if o.get(KIND) == PLAN_OUTLINE]


def outline_object(session, ident):
    """The plan's outline object, made (at its cut's height) when it has none. Returns it."""
    from .ridge_core import plans

    p = plans.plan(session.project, ident)
    obj = next((o for o in _objects() if o.get(PLAN) == str(ident)), None)
    if obj is not None or p is None or p["geom"] is None:
        return obj
    sc = session.scale
    ring = np.asarray(p["geom"].exterior.coords, float)[:-1, :2]
    z = float(p["elevation"]) * sc
    me = bpy.data.meshes.new(f"Plan outline {p['name']}")
    me.from_pydata([(x * sc, y * sc, z) for x, y in ring], [], [list(range(len(ring)))])
    obj = bpy.data.objects.new(f"Plan outline {p['name']}", me)
    obj[KIND], obj[PLAN] = PLAN_OUTLINE, str(ident)
    obj.display_type = "WIRE"
    from . import view

    col = view.collection("group:terrain") or bpy.context.scene.collection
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
    """{plan id: its outline as it is drawn now} where that differs from the plan's own."""
    from .ridge_core import plans, workarea

    out = {}
    if session.project is None:
        return out
    for o in _objects():
        p = plans.plan(session.project, o.get(PLAN))
        if p is None or p["geom"] is None:
            continue
        g = _shape(session, o)
        # (0.79.0: as kept, to 4 decimals: a reshaped outline, once taken, is no longer "reshaped")
        if g is not None and not g.is_empty and not workarea.same(g, p["geom"]):
            out[o[PLAN]] = g
    return out


def pending(session) -> int:
    return len(moved(session))


def take_edits(session) -> int:
    """Each plan whose outline was reshaped in the view takes it. Returns how many."""
    from .ridge_core import plans, workarea

    n = 0
    for ident, g in moved(session).items():
        p = plans.plan(session.project, ident)
        p["geom"] = workarea.checked(g)
        plans._write(session.project, ident, plans._rec(p))
        n += 1
    if n:
        session.ifc_dirty = True
    return n


def drop_gone(session) -> None:
    """Outlines of plans no longer in the project taken away."""
    from .ridge_core import plans

    have = {p["id"] for p in plans.plans(session.project)} if session.project is not None else set()
    for o in _objects():
        if o.get(PLAN) not in have:
            bpy.data.objects.remove(o, do_unlink=True)
