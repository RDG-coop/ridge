"""TIN inputs in Blender: one collection per TIN under Terrain + Grading.

    TIN: <name>             (collection; custom property ridge_tin = the TIN's GlobalId)
      breaks                one curve object per break: poly lines, or Bezier curves
      Spots                 one mesh of loose vertices: each vertex is a spot elevation
      Boundary              cyclic curves: the outline and its holes

Draw a new curve in the collection to add a break (a curve named "Boundary…" becomes the
boundary); add vertices to Spots to add spot elevations; move, reshape or delete to edit.
Refresh applies the changes. A Bezier curve keeps its handles in the IFC (as a B-spline
beside the polyline QGIS and the TIN use). Blender Z is true elevation.
"""

from __future__ import annotations

import bpy
import numpy as np

from . import view
from .ridge_core import operations, states, tin
from .ridge_core.naming import Names
from .view import GUID, KIND

SPOT_INDEX = "ridge_spot"  # per-vertex: 1-based index into the object's ridge_spot_guids (0: new)


WHERE = "ridge_where"  # (0.80.0) on a collection of a design's inputs: "inside" or "sides" ("" a TIN's own)


def collection_name(op, where="") -> str:
    from .ridge_core import areatin
    from .ridge_core.grading import tag_of

    if where == areatin.SIDES:  # (0.80.0) a design's spots and break lines on its sides
        return Names.design_sides(op.Name, tag_of(op), area=areatin.is_area(op))
    if areatin.is_area(op):  # (0.59.0) an Area's spots and break lines inside it
        return Names.area_inside(op.Name, tag_of(op))
    return Names.tin(op.Name, tag_of(op))


def _has_inputs(op) -> bool:
    """A TIN, or an Area with spots and break lines inside it (or started: 0.59.0)."""
    from .ridge_core import areatin

    return operations.kind(op) == operations.TIN or (areatin.is_area(op) and areatin.has_inside(op))


def groups(p, sid) -> list:
    """[(op, where)]: each TIN ("") and each design's inputs inside it and on its sides (0.80.0)."""
    from .ridge_core import areatin

    out = []
    for op in operations.operations(p, sid):
        if _has_inputs(op):
            out.append((op, areatin.INSIDE if areatin.is_area(op) else ""))
        if areatin.is_design(op) and areatin.has_sides(op):
            out.append((op, areatin.SIDES))
    return out


def _base_of(p, op, sid, where):
    from .ridge_core import areatin

    if not where:
        return None
    if where == areatin.SIDES:
        return areatin._base(p, op, sid, areatin.SIDES)
    return areatin.base_of(p, op, sid)


def build(session, tcol, keep: set):
    """(Re)build each TIN's input objects for the active state; record what was loaded."""
    p, sid, sc = session.project, session.sid, session.scale
    oh = p.origin[2]
    wanted = set()
    from .ridge_core import areatin

    for op, where in groups(p, sid):
        area = bool(where)  # (a design's: its inside's or its sides')
        base = _base_of(p, op, sid, where)  # (a design's: shown at their true heights)
        name = collection_name(op, where)
        mine = (where,) if where == areatin.SIDES else ("", where)
        col = next((c for c in tcol.children if c.get("ridge_tin") == op.GlobalId
                    and str(c.get(WHERE) or "") in mine), None)  # fmt: skip
        if col is None:
            col = bpy.data.collections.new(name)
            tcol.children.link(col)
        col.name = name
        col["ridge_tin"] = op.GlobalId
        col[WHERE] = where
        col[view.ROLE] = f"tin:{op.GlobalId}" + (":sides" if where == areatin.SIDES else "")
        wanted.add(col.name)
        # 0.60.0 (principle 15; Fen 261213 "Redraw only what changed"): what the collection shows, fingerprinted; the
        # same as last time, its objects are kept as they are (what was loaded recorded again from them)
        els = areatin.inputs(p, op, sid, where) if area else tin.input_elements(p, op, sid)
        key = _view_key(p, op, sid, els, base, sc, oh)
        if col.get("ridge_view_key") == key and _keep(session, col, els, base):
            for o in col.objects:
                keep.add(o.name)
            continue
        col["ridge_view_key"] = key
        for obj in list(col.objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                (bpy.data.curves if isinstance(data, bpy.types.Curve) else bpy.data.meshes).remove(data)
        spots, spot_guids = [], []
        for el in els:
            r = tin.role(el)
            if r == "break":
                bez = None if area else tin.bezier_of(el)
                pts = areatin.shown_z(p, el, sid, base) if area else tin.break_points(el)
                obj = _curve(el.Name or "Break", pts, bez, sc, oh)
                obj[KIND], obj[GUID] = "tin_break", el.GlobalId
                obj.color = (1.0, 0.0, 0.0, 1.0)  # bright red, as in QGIS
                col.objects.link(obj)
                session.loaded[el.GlobalId] = {"kind": "tin_break", "sig": _curve_sig(obj)}
            elif r == "boundary":
                poly = tin.boundary_polygon(el)
                if poly is None:
                    continue
                obj = _boundary(el.Name or "Boundary", poly, sc, oh, session)
                obj[KIND], obj[GUID] = "tin_boundary", el.GlobalId
                col.objects.link(obj)
                session.loaded[el.GlobalId] = {"kind": "tin_boundary", "sig": _curve_sig(obj)}
            elif r == "spot":
                spots.append(areatin.shown_z(p, el, sid, base)[0] if area else tin.spot_point(el))
                spot_guids.append(el.GlobalId)
        me = bpy.data.meshes.new("Spots")
        pts = (np.array(spots).reshape(-1, 3) + (0.0, 0.0, oh)) * sc
        me.vertices.add(len(pts))
        me.vertices.foreach_set("co", pts.astype(np.float32).ravel())
        attr = me.attributes.new(SPOT_INDEX, "INT", "POINT")
        attr.data.foreach_set("value", np.arange(1, len(pts) + 1, dtype=np.int32))
        me.update()
        obj = bpy.data.objects.new("Spots", me)
        obj[KIND] = "tin_spots"
        obj["ridge_spot_guids"] = spot_guids
        col.objects.link(obj)
        for g, xyz in zip(spot_guids, spots):
            session.loaded[g] = {"kind": "tin_spot", "sig": tuple(np.round(xyz, 3))}
        probs = [] if area else tin.problems(p, op)
        if probs:
            col.objects.link(_problems_object(probs, sc, oh, session))
        for o in col.objects:
            keep.add(o.name)
    for c in list(tcol.children):  # TINs no longer in this state
        if c.get("ridge_tin") and c.name not in wanted:
            for obj in list(c.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(c)


def _shown(p, el, sid, base):
    """An input's points as drawn (local): an Area's at their true heights."""
    from .ridge_core import areatin

    if base is not None:
        return areatin.shown_z(p, el, sid, base)
    r = tin.role(el)
    if r == "break":
        return tin.break_points(el)
    if r == "spot":
        return np.atleast_2d(tin.spot_point(el))
    poly = tin.boundary_polygon(el)
    if poly is None:
        return np.zeros((0, 3))
    import shapely

    # every ring of every piece (0.60.1, Fen 261214: a drawn boundary in two pieces stopped opening and Reload)
    rings = [r for part in shapely.get_parts(poly) for r in (part.exterior, *part.interiors)]
    return np.vstack([np.asarray(r.coords, float)[:, :2] for r in rings]) if rings else np.zeros((0, 2))


def _view_key(p, op, sid, els, base, sc, oh) -> str:
    import hashlib

    h = hashlib.sha1(f"{op.Name}|{sc}|{oh}|{base is not None}".encode())
    for el in sorted(els, key=lambda e: e.GlobalId):
        pts = _shown(p, el, sid, base)
        h.update(f"{el.GlobalId}|{el.Name}|{tin.role(el)}|{tin.bezier_of(el) is not None}".encode())
        h.update(np.round(np.asarray(pts, float), 4).tobytes())
    if base is None:
        h.update(repr(tin.problems(p, op)).encode())
    return h.hexdigest()


def _keep(session, col, els, base) -> bool:
    """The collection's objects kept: what each was loaded as recorded again (the edits Refresh reads are against
    it). False when an object is missing (then drawn again)."""
    p, sid = session.project, session.sid
    by_guid = {o.get(GUID): o for o in col.objects if o.get(GUID)}
    spots = next((o for o in col.objects if o.get(KIND) == "tin_spots"), None)
    loaded = {}
    for el in els:
        r = tin.role(el)
        if r == "spot":
            if spots is None or el.GlobalId not in list(spots.get("ridge_spot_guids", [])):
                return False
            loaded[el.GlobalId] = {"kind": "tin_spot", "sig": tuple(np.round(_shown(p, el, sid, base)[0], 3))}
        else:
            obj = by_guid.get(el.GlobalId)
            if obj is None:
                if r == "boundary" and tin.boundary_polygon(el) is None:
                    continue
                return False
            loaded[el.GlobalId] = {"kind": "tin_" + r, "sig": _curve_sig(obj)}
    session.loaded.update(loaded)
    return True


def _problems_object(probs, sc, oh, session, radius=2.0, segs=12):
    """Red rings where the TIN's preprocessing fixed or skipped something (display only)."""
    xy = np.array([(pr["x"], pr["y"]) for pr in probs], float)
    z = session.grade().sample(xy)
    z = np.where(np.isfinite(z), z, 0.0) + oh + 0.2
    a = np.linspace(0, 2 * np.pi, segs, endpoint=False)
    ring = np.column_stack([np.cos(a), np.sin(a)]) * radius
    verts = (xy[:, None, :] + ring[None]).reshape(-1, 2)
    verts = np.column_stack([verts, np.repeat(z, segs)]) * sc
    base = np.arange(len(xy))[:, None] * segs
    k = np.arange(segs)
    edges = (base[:, :, None] + np.stack([k, (k + 1) % segs], axis=1)[None]).reshape(-1, 2)
    me = bpy.data.meshes.new("Problems")
    me.from_pydata(verts.tolist(), edges.tolist(), [])
    obj = bpy.data.objects.new(f"Problems ({len(probs)})", me)
    obj[KIND] = "tin_problems"
    obj.color = (0.9, 0.1, 0.1, 1.0)
    obj.show_in_front = True
    obj.hide_select = True
    obj["ridge_problems"] = "; ".join(sorted({pr["kind"] for pr in probs}))
    return obj


def _curve(name, pts, bez, sc, oh):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    shift = np.array([0.0, 0.0, oh])
    if bez is not None:
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(len(bez) - 1)
        for bp, (co, hl, hr) in zip(sp.bezier_points, bez):
            bp.co = (np.asarray(co) + shift) * sc
            bp.handle_left_type = bp.handle_right_type = "FREE"
            bp.handle_left = (np.asarray(hl) + shift) * sc
            bp.handle_right = (np.asarray(hr) + shift) * sc
    else:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        co = np.column_stack([(pts + shift) * sc, np.ones(len(pts))])
        sp.points.foreach_set("co", co.astype(np.float32).ravel())
    return bpy.data.objects.new(name, cu)


def _boundary(name, poly, sc, oh, session):
    import shapely

    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    g = session.grade()
    for part in shapely.get_parts(poly):
        for ring in [part.exterior, *part.interiors]:
            xy = np.asarray(ring.coords)[:-1, :2]
            z = g.sample(xy)
            z = np.where(np.isfinite(z), z, 0.0) + oh  # drawn on the ground, for seeing it
            sp = cu.splines.new("POLY")
            sp.points.add(len(xy) - 1)
            co = np.column_stack([xy * sc, z * sc, np.ones(len(xy))])
            sp.points.foreach_set("co", co.astype(np.float32).ravel())
            sp.use_cyclic_u = True
    return bpy.data.objects.new(name, cu)


def _world_splines(obj, sc, oh):
    """[(kind, data)] per spline in local project units: ("poly", Nx3) or ("bezier", [(co, hl, hr)])."""
    mw = obj.matrix_world
    shift = np.array([0.0, 0.0, oh])
    out = []
    for sp in obj.data.splines:
        if sp.type == "BEZIER":
            pts = [
                tuple(np.array(mw @ v) / sc - shift for v in (bp.co, bp.handle_left, bp.handle_right))
                for bp in sp.bezier_points
            ]
            out.append(("bezier", pts, sp.use_cyclic_u))
        else:
            pts = np.array([np.array(mw @ p.co.xyz) for p in sp.points]) / sc - shift
            out.append(("poly", pts, sp.use_cyclic_u))
    return out


def _curve_sig(obj):
    import bpy as _b  # noqa: F401  (keeps the module importable without Blender in docs)

    vals = []
    for sp in obj.data.splines:
        if sp.type == "BEZIER":
            for bp in sp.bezier_points:
                vals += [*(obj.matrix_world @ bp.co), *(obj.matrix_world @ bp.handle_left)]
        else:
            for pt in sp.points:
                vals += list(obj.matrix_world @ pt.co.xyz)
    return tuple(np.round(vals, 4))


class _OnSides:
    """A design whose inputs on its sides a collection holds (0.80.0): the design, marked so its edits go there."""

    def __init__(self, op):
        self.op = op

    def __getattr__(self, name):
        return getattr(self.op, name)


def _target(op):
    """(the operation, where its inputs go: "sides" or None)."""
    return (op.op, "sides") if isinstance(op, _OnSides) else (op, None)


def diff(session) -> dict:
    """Changes to TIN inputs: {"add": [(op, role, obj, data)], "edit": [...], "delete": [guids]}."""
    p = session.project
    out = {"add": [], "edit": [], "delete": []}
    root = view.find_root()
    if root is None or p is None:
        return out
    seen = set()
    tg = view.collection("group:terrain")
    for col in tg.children if tg else []:
        op_guid = col.get("ridge_tin")
        if not op_guid:
            continue
        try:
            op = p.model.by_guid(op_guid)
        except RuntimeError:
            continue
        if col.get(WHERE) == "sides":  # (0.80.0) a design's sides: its inputs carry where they go
            op = _OnSides(op)
        for obj in col.objects:
            kind = obj.get(KIND)
            if obj.type == "CURVE":
                guid = obj.get(GUID)
                role = "boundary" if kind == "tin_boundary" or obj.name.lower().startswith("boundary") else "break"
                if guid and guid in session.loaded and guid not in seen:
                    seen.add(guid)
                    if _curve_sig(obj) != session.loaded[guid]["sig"]:
                        out["edit"].append((op, role, obj, guid))
                else:
                    out["add"].append((op, role, obj, None))
            elif obj.type == "MESH" and kind == "tin_spots":
                guids = list(obj.get("ridge_spot_guids", []))
                me = obj.data
                n = len(me.vertices)
                co = np.empty(n * 3, np.float32)
                me.vertices.foreach_get("co", co)
                co = co.reshape(n, 3)
                world = np.array([np.array(obj.matrix_world @ v.co) for v in me.vertices]) if n else co
                local = world / session.scale - (0.0, 0.0, p.origin[2])
                idx = np.zeros(n, np.int32)
                if SPOT_INDEX in me.attributes:
                    me.attributes[SPOT_INDEX].data.foreach_get("value", idx)
                used = set()
                for k in range(n):
                    i = int(idx[k])
                    g = guids[i - 1] if 0 < i <= len(guids) else None
                    if g is None or g in used:
                        out["add"].append((op, "spot", None, local[k]))
                        continue
                    used.add(g)
                    seen.add(g)
                    if tuple(np.round(local[k], 3)) != session.loaded.get(g, {}).get("sig"):
                        out["edit"].append((op, "spot", None, (g, local[k])))
    for g, st in session.loaded.items():
        if st.get("kind", "").startswith("tin_") and g not in seen:
            out["delete"].append(g)
    return out


def pending(session) -> int:
    d = diff(session)
    return len(d["add"]) + len(d["edit"]) + len(d["delete"])


def apply(session) -> int:
    """Write TIN input changes to the IFC in the active state. Returns how many."""
    from .ridge_core import edits as core_edits

    p, sid, sc, oh = session.project, session.sid, session.scale, session.project.origin[2]
    d = diff(session)
    base = states.is_base(p, sid)
    from .ridge_core import areatin

    for op, role, obj, data in d["add"]:
        op, where = _target(op)
        if where or areatin.is_area(op):  # (0.59.0) an Area's inside (0.80.0: a design's sides): kept above its base
            _area_input(session, op, role, obj, data, None, where)
            continue
        if role == "spot":
            tin.add_spot(p, op, data, sid=sid)
            continue
        for kind, pts, cyclic in _world_splines(obj, sc, oh):
            if role == "boundary":
                import shapely

                xy = pts[:, :2] if kind == "poly" else np.array([c[0][:2] for c in pts])
                if len(xy) >= 3:
                    el = tin.add_boundary(p, op, shapely.Polygon(xy).buffer(0), sid=sid, name=obj.name)
            elif kind == "bezier":
                el = tin.add_break(p, op, None, sid=sid, name=obj.name, bezier=_closed(pts, cyclic))
            else:  # a "line" of one point is a spot elevation (Fen 261203)
                got, el = tin.add_line(p, op, np.vstack([pts, pts[:1]]) if cyclic else pts, sid=sid, name=obj.name)
                if got != "break":  # the curve goes; the spot is drawn as one at the next redraw
                    bpy.data.objects.remove(obj, do_unlink=True)
                    break
            obj[GUID], obj[KIND] = el.GlobalId, "tin_" + role
    for op, role, obj, data in d["edit"]:
        op, where = _target(op)
        if where or areatin.is_area(op):
            _area_input(
                session,
                op,
                role,
                obj,
                data[1] if role == "spot" else None,
                data[0] if role == "spot" else data,
                where,
            )
            continue
        if role == "spot":
            g, xyz = data
            el = p.model.by_guid(g)
            if base:
                tin.set_spot(p, el, xyz)
            else:
                states.set_override(p, el, sid, vis=False)
                tin.add_spot(p, op, xyz, sid=sid)
            continue
        el = p.model.by_guid(data)
        splines = _world_splines(obj, sc, oh)
        if not splines:
            continue
        kind, pts, cyclic = splines[0]
        if role == "boundary":
            import shapely

            polys = [
                shapely.Polygon(s[1][:, :2] if s[0] == "poly" else np.array([c[0][:2] for c in s[1]]))
                for s in splines
            ]
            geom = polys[0]
            for q in polys[1:]:
                geom = geom.symmetric_difference(q)
            setter, adder, args = tin.set_boundary, tin.add_boundary, (geom.buffer(0),)
            kw = {}
        elif kind == "bezier":
            setter, adder, args, kw = tin.set_break, tin.add_break, (None,), {"bezier": _closed(pts, cyclic)}
        else:
            setter, adder, args, kw = tin.set_break, tin.add_break, (pts,), {}
        if base:
            setter(p, el, *args, **kw)
        else:
            states.set_override(p, el, sid, vis=False)
            new = adder(p, op, *args, sid=sid, name=el.Name, **kw)
            obj[GUID] = new.GlobalId
    for g in d["delete"]:
        try:
            core_edits.delete(p, p.model.by_guid(g), sid)
        except RuntimeError:
            pass
    return len(d["add"]) + len(d["edit"]) + len(d["delete"])


def _area_input(session, area, role, obj, xyz, guid, where=None):
    """An Area's spot or break line added (guid None) or changed in Blender, written as Ridge keeps it (0.59.0): its
    height above the Area's base. A Bezier curve is kept as the polyline through it; a boundary is not an Area's."""
    from .ridge_core import areatin

    p, sid, sc, oh = session.project, session.sid, session.scale, session.project.origin[2]
    el = p.model.by_guid(guid) if guid else None
    if role == "spot":
        areatin.apply_edit(p, area, el, "spot", np.atleast_2d(xyz), sid, where=where)
        return
    if role == "boundary":
        session.last_result = ("WARNING", "An Area's outline is its boundary: the curve drawn as one was left out", 0)
        return
    for kind, pts, cyclic in _world_splines(obj, sc, oh)[:1]:
        if kind == "bezier":
            pts = tin.bezier_points(_closed(pts, cyclic))
        elif cyclic:
            pts = np.vstack([pts, pts[:1]])
        new = areatin.apply_edit(p, area, el, "break", pts, sid, name=obj.name, where=where)
        if tin.role(new) == "break":
            obj[GUID], obj[KIND] = new.GlobalId, "tin_break"
        else:  # (one point: a spot, drawn as one at the next redraw)
            bpy.data.objects.remove(obj, do_unlink=True)


def _closed(bez, cyclic):
    return list(bez) + [bez[0]] if cyclic and bez else list(bez)


def add_from_objects(session, guid, objs) -> dict:
    """A TIN's inputs from Blender objects (RDG request 0.8.6: a TIN from one or more objects):
    copies of curves become its breaks (a curve named "Boundary…" its boundary), the vertices of
    meshes its spot elevations. The originals are untouched; Refresh applies them."""
    col = next((c for c in bpy.data.collections if c.get("ridge_tin") == guid), None)
    if col is None:
        raise RuntimeError("The TIN's collection is missing: rebuild the view first")
    counts = {"break": 0, "spot": 0}
    for obj in objs:
        if obj.type == "CURVE" and obj.data.splines:
            copy = obj.copy()
            copy.data = obj.data.copy()
            for k in (GUID, KIND):
                if k in copy:
                    del copy[k]
            col.objects.link(copy)
            counts["break"] += len(obj.data.splines)
        elif obj.type == "MESH" and len(obj.data.vertices):
            world = [obj.matrix_world @ v.co for v in obj.data.vertices]
            me = bpy.data.meshes.new(f"Spots from {obj.name}")
            me.from_pydata([tuple(v) for v in world], [], [])
            spots = bpy.data.objects.new(me.name, me)
            spots[KIND] = "tin_spots"  # vertices with no index: new spot elevations
            col.objects.link(spots)
            counts["spot"] += len(world)
    return counts
