"""Turning changes in the Ridge tree into IFC edits (the edit side of the session).

EditsMixin._diff compares the tree with what was loaded; apply_edits writes the
differences to the IFC in the active state through Ridge Core.
"""

from __future__ import annotations

import bpy
import numpy as np

from . import view
from .ridge_core import armature, bundles, grading, plants, states
from .ridge_core import edits as core_edits
from .ridge_core import objects as ridge_objects
from .ridge_core.project import Chunk
from .ridge_core.sampling import GradeSampler
from .view import GUID, KIND, SPECIES

_SAME = {}  # {(object name, GlobalId): the hash Blender gives the IFC's own shape}, where the object can't hold it


def _write_hash(obj, h) -> None:
    obj[view.HASH] = h


def _keep_hash(obj, guid, h) -> None:
    """Remember that this object's mesh is its element's shape, so it isn't compared again (a costly comparison).
    Fen 261210: from a panel's drawing (the top bar's status, the info icons) Blender refuses to write to an object:
    "Writing to ID classes in this context is not allowed", logged hundreds of times a minute, and the comparison
    done again at every redraw. There it is remembered here instead."""
    try:
        _write_hash(obj, h)
    except AttributeError:
        _SAME[(obj.name, guid)] = h


def _same_handles(a, b, atol=1e-4) -> bool:
    """Whether two lines' handles (as grading.handles_of) are the same, within what Blender keeps (0.84.0: an arc's
    handles worked out in QGIS came back from Blender's single-precision points a millionth off, and read as an
    edit at every Refresh)."""

    def rows(h):
        h = () if not h else h
        return [np.zeros(6) if q is None else np.r_[np.ravel(q[0])[:3], np.ravel(q[1])[:3]] for q in h]

    ra, rb = rows(a), rows(b)
    if not any(r.any() for r in ra) and not any(r.any() for r in rb):
        return True
    return len(ra) == len(rb) and all(np.allclose(x, y, atol=atol) for x, y in zip(ra, rb))


def _world_of(obj):
    """An object's world matrix, right for one switched off in the view too (`view.world_of`, 0.105.45)."""
    from . import view

    return view.world_of(obj)


class EditsMixin:
    """Applies Ridge-tree changes to the IFC (mixed into RidgeBlenderSession)."""

    def keep_edits(self) -> bool:
        """What was moved, reshaped, added or deleted by hand and not applied yet, applied now (0.105.51, Fen
        261224: "if I dont refresh, itll revert the move. Or sometimes refreshing seems to reset the move"). Every
        drawing of the view puts each object where the project has it; a move made since the last Refresh was put
        back, and Refresh then had nothing to apply. Called before the view is drawn again and before another
        iteration is shown: the edit is in the project, in the iteration it was made in. The terrain is graded
        again, and plants put on it, at Refresh as before. What was dragged out of Ridge's tree waits for Refresh,
        which asks. Returns whether anything was applied; never in the way of the drawing."""
        from .ridge_core import log as ridge_log

        if self.project is None or getattr(self, "keeping_edits", False) or getattr(self, "building_view", False):
            return False
        if getattr(self, "view_incomplete", False):  # (a view not drawn whole is no record of what was done)
            return False
        if getattr(self, "applied_undrawn", False):
            # (edits were applied and the view not drawn since, as inside Refresh: what the objects stand for is
            # not settled until it is, and an object just added read as new once more, and was added twice)
            return False
        try:
            waiting = {k: v for k, v in self.pending_edits().items()
                       if v and k not in ("moved_out", "deleted in the view")}  # fmt: skip
        except Exception as e:  # never silently
            ridge_log.caught(e, "reading the edits waiting before the view is drawn again")
            return False
        if not waiting:
            return False
        self.keeping_edits = True
        try:
            ridge_log.started(f"keeping edits made by hand: {waiting}")
            self.apply_edits("wait")
            self.ifc_dirty = True
            self.edits_kept = dict(waiting)
            ridge_log.note(f"Edits made by hand kept before the view was drawn again ({waiting}): Refresh grades "
                           "and settles them")  # fmt: skip
            return True
        except Exception as e:  # never silently: the view is still drawn
            ridge_log.caught(e, "keeping the edits made by hand")
            return False
        finally:
            self.keeping_edits = False

    def pending_edits(self) -> dict:
        """Counts of changes not yet applied, or {} if none."""
        if not self.project:
            return {}
        d = self._diff()
        counts = {
            "moved": len(d["moved"]),
            "resized": len(d["resized"]),
            "added": len(d["added"]),
            "deleted": len(d["deleted"]),
            "areas": sum(1 for c in d["grading"] if c[1] == grading.AREA),
            "linears": sum(1 for c in d["grading"] if c[1] == grading.LINEAR),
            "targets": len(d["targets"]),
            "reshaped": len(d["reshaped"]),
            "recategorised": len(d["recategorised"]),
            "moved_out": len(d["moved_out"]),
        }
        from . import tin_view

        counts["TIN inputs"] = tin_view.pending(self)
        from . import section_view

        counts["section lines"] = section_view.pending(self)  # (moved in the view: 0.26)
        from . import scan_view

        counts["buildings moved"] = scan_view.pending(self)  # (0.71.0)
        from . import deleted_view

        counts["deleted in the view"] = deleted_view.pending(self)  # (0.105.39)
        from . import plan_view

        counts["plans reshaped"] = plan_view.pending(self)  # (0.72.0)
        from . import note_view

        counts["dimensions and leaders moved"] = note_view.pending(self)  # (0.105.45)
        from . import work_area

        counts["work areas reshaped"] = work_area.pending(self)  # (0.79.0)
        from . import cloud_hide_view

        counts["hidden areas changed"] = cloud_hide_view.pending(self)  # (0.105.56: a point cloud's)
        return counts if any(counts.values()) else {}

    def _diff(self) -> dict:
        """Compare the Ridge tree with what was loaded from the IFC."""
        from . import section_solid, view

        view.settle_switched_off()  # (0.105.45: what is switched off has the world matrix its settings say)
        section_solid.carry_moves()  # (0.105.39: an object moved by its cut copy is where it was put)
        bpy.context.view_layer.update()  # world matrices must be current before comparing
        out = {
            "moved": [],
            "resized": [],  # (0.105.53) existing plants sized by hand in the view
            "added": [],
            "deleted": [],
            "reshaped": [],
            "recategorised": [],
            "moved_out": [],
            "ignored": [],
            "grading": [],  # (action, kind, guid, points, name, handles): see _grading_changes
            "strays": [],  # curves drawn in Terrain + Grading: their splines become Areas and Linears
            "targets": [],  # (action, guid, points) of target lines (0.8.8)
        }
        seen = set()
        # (Fen 261203: asking each object for its collections looks through every collection in the
        # file; with Bonsai's thousands that made the panel freeze for seconds at every redraw)
        in_tins = {o.name for c in bpy.data.collections if c.get("ridge_tin") for o in c.all_objects}
        for role in ("areas", "linears"):  # (0.105.34: each Area and Alignment an object of its own)
            changes, extra = self._grading_changes(role)
            out["grading"] += changes
            out["strays"] += extra
        for obj, col in view.tree_objects():
            guid = obj.get(GUID)
            kind = obj.get(KIND)
            if obj.name in in_tins:
                if guid:
                    seen.add(guid)
                continue  # a TIN's breaks, spots and boundary: see tin_view
            if kind in ("areas", "linears"):
                continue  # (0.105.34: an object each; looked at together below, by their ids)
            if kind == "targets":
                out["targets"] += self._target_changes(obj)
                continue
            if obj.type == "CURVE" and col == "group:terrain" and not kind and not guid:
                splines = self._splines(obj)
                if splines:
                    out["strays"].append(obj)
                    hs = self._spline_handles(obj)
                    out["grading"] += [("add", grading.AREA if closed else grading.LINEAR, None, pts, obj.name, h)
                                       for (pts, closed), h in zip(splines, hs)]  # fmt: skip
                continue
            if kind and kind not in view.ELEMENT_KINDS:
                # Something Ridge drew (0.50, review 261211). It used to be a list of kinds to pass over, which
                # every new thing drawn had to be added to; the retaining wall's (0.34) never was, and each
                # Refresh and Save wrote it into the IFC as a new object. Now only the kinds that ARE elements
                # (view.ELEMENT_KINDS) can be read as the user's: anything else with a kind is a picture.
                continue
            if guid and self.mapping.get(guid) == obj.name:
                seen.add(guid)
                st = self.loaded[guid]
                mat = [round(v, 6) for row in obj.matrix_basis for v in row]
                if kind == "plant":
                    # a plant's turn and size are Ridge's own doing (its turn to the eye as a Billboard,
                    # its own turn and size, its growth on the timeline: 0.25): only where it stands counts
                    # (0.81.0: where its model stands, Apply Location or not)
                    # (0.105.35: one switched off in the viewport, as a cut or the work area does to what stands
                    # outside it, cannot have been moved by hand: never read as moved)
                    x, y = plant_where(obj)
                    if not obj.hide_viewport and (abs(x - st["matrix"][3]) > 1e-5 or abs(y - st["matrix"][7]) > 1e-5):
                        out["moved"].append(obj)
                    from . import plant_looks

                    if plant_looks.resized_by_hand(self, obj):  # (0.105.53: its size at the first phase)
                        out["resized"].append(obj)
                elif any(abs(a - b) > 1e-5 for a, b in zip(mat, st["matrix"])):
                    out["moved"].append(obj)
                if kind == "object" and not obj.hide_viewport:
                    # (one switched off in the viewport, as a section's cut does to what stands outside
                    # it, gives its mesh without its modifiers: not a shape to compare or to keep.
                    # Review 261205: a smoothed rock the cut hid read as reshaped)
                    verts, tris = view.mesh_from_blender(obj, self.scale)
                    h = ridge_objects.mesh_hash(verts, tris)
                    if h != st.get("hash") and h != obj.get(view.HASH) and _SAME.get((obj.name, guid)) != h:
                        # a different hash is not yet a different shape (see objects.same_mesh)
                        stored = ridge_objects.mesh_of(self.project.model.by_guid(guid))
                        if ridge_objects.same_mesh(verts, tris, *stored):
                            _keep_hash(obj, guid, h)  # the same shape as Blender holds it: not asked again
                        else:
                            out["reshaped"].append(obj)
                if col != st["collection"]:
                    out["recategorised"].append(obj)
                continue
            # new object (no ID, or a duplicate of an existing object)
            chunk, role = view.chunk_of_collection(col)
            if role == "plants" or (kind == "plant" and role != "meshes"):
                out["added"].append(obj)
            elif role == "meshes" and view.has_geometry(obj):
                out["added"].append(obj)
            else:
                out["ignored"].append(obj)
        if getattr(self, "view_incomplete", False) and out["added"]:
            # (0.90.0: the view stopped part way; what is in it isn't known to be the user's until it is drawn whole)
            from .ridge_core import log as ridge_log

            ridge_log.note(f"{len(out['added'])} object(s) not read as added: the view wasn't drawn whole (Refresh "
                           "draws it again)", "WARNING")  # fmt: skip
            out["ignored"] += out["added"]
            out["added"] = []
        for guid, name in self.mapping.items():
            if guid in seen:
                continue
            obj = bpy.data.objects.get(name)
            if obj is not None and obj.get(GUID) == guid:
                out["moved_out"].append(obj)  # still in the scene, but outside the Ridge tree
            else:
                out["deleted"].append(guid)
        return out

    def _take_sizes(self, objs) -> int:
        """Existing plants sized by hand in the view (0.105.53, Fen 261224: "If I scaled it to a size, I would want
        the existing tree to retain that exact size"): each is that tall and that wide on the date shown, its age
        at the first phase worked out from the height (`plantbrowser.set_size_now`); it grows on from there. In an
        iteration it is that iteration's plant. Ridge draws it at that size itself from here."""
        from . import plant_looks
        from .ridge_core import log as ridge_log
        from .ridge_core import plantbrowser

        p, n = self.project, 0
        when = self.timeline.timeline_date() if self.timeline.timeline_on else None
        for obj in objs:
            r = plant_looks.resized(obj)
            if r is None:
                continue
            try:
                el = plants.own(p, p.model.by_guid(obj[GUID]), self.sid)
                seen = plantbrowser._size_now(p, el, when)
                if seen is None:
                    continue
                plantbrowser.set_size_now(p, el, "HeightNow", float(seen["height"]) * r[1], when)
                plantbrowser.set_size_now(p, el, "WidthNow", float(seen["spread"]) * r[0], when)
                obj[plant_looks.DRAWN] = [float(q) for q in obj.scale]  # (taken: Ridge's to draw from here)
                n += 1
            except Exception as e:  # never silently: that one is put back as it was drawn
                ridge_log.caught(e, f"taking {obj.name}'s size from the view")
        if n:
            self.timeline.forget_life()
            ridge_log.did(f"{n} existing plant{'' if n == 1 else 's'} sized by hand in the view: kept as "
                          f"{'its' if n == 1 else 'their'} size at the first phase")  # fmt: skip
        return n

    # ------------------------------------------------------------------ Areas and Linears

    def _splines(self, obj) -> list:
        """[(points in local project units (n, 3), closed)] of a curve object's splines, in world
        space (Bezier splines by their control points)."""
        out = []
        sc, oh = self.scale, self.project.origin[2]
        mw = np.array(_world_of(obj))
        for sp in obj.data.splines:
            if sp.type == "BEZIER":
                co = np.array([tuple(q.co) for q in sp.bezier_points], float)
            else:
                co = np.array([tuple(q.co)[:3] for q in sp.points], float)
            if len(co) < 2:
                continue
            world = (np.column_stack([co, np.ones(len(co))]) @ mw.T)[:, :3]
            closed = bool(sp.use_cyclic_u)
            if len(world) > 3 and np.linalg.norm(world[0] - world[-1]) < 1e-6:
                world, closed = world[:-1], True  # a closed outline that repeats its first point
            if closed and len(world) < 3:
                continue
            out.append((world / sc - (0.0, 0.0, oh), closed))
        return out

    def _spline_handles(self, obj) -> list:
        """0.48 (Fen 261211: Bezier Areas, Alignments and walls): each spline's handles as _splines reads it (the
        same splines, in order): a Bezier's ((left offset, right offset) per point, local project units, from its
        point), None for a poly spline."""
        out = []
        sc = self.scale
        rot = np.array(_world_of(obj))[:3, :3]
        for sp in obj.data.splines:
            n = len(sp.bezier_points) if sp.type == "BEZIER" else len(sp.points)
            if n < 2:
                continue
            if sp.type != "BEZIER":
                out.append(None)
                continue
            hs = []
            for q in sp.bezier_points:
                co, hl, hr = (np.array(tuple(v), float) for v in (q.co, q.handle_left, q.handle_right))
                hs.append((tuple((rot @ (hl - co)) / sc), tuple((rot @ (hr - co)) / sc)))
            closed = bool(sp.use_cyclic_u)
            if (
                n > 3
                and not closed
                and np.linalg.norm(np.array(tuple(sp.bezier_points[0].co)) - np.array(tuple(sp.bezier_points[-1].co)))
                < 1e-6
            ):
                hs = hs[:-1]  # (as _splines: a closed outline repeating its first point)
            out.append(tuple(hs))
        return out

    def _line_objects(self, role) -> list:
        """The Areas' (or Alignments') objects in the Ridge tree."""
        return [o for o, _col in view.tree_objects() if o.get(KIND) == role and o.type == "CURVE"]

    def _grading_changes(self, role) -> tuple:
        """The Areas' or Alignments' objects against what Ridge drew: ([(action, kind, guid, points, name,
        handles)], [objects to take away once applied]), action "add", "edit" or "delete".

        0.105.34 (Fen 261223: "Each Area as its own object"): an object is the Area whose id it carries, however
        far it was moved or reshaped: nothing is compared (until then they were splines of one object, matched to
        what Ridge drew by shape, `ridge_core.bundles`). Its first spline is its line; a spline more in it (added
        in Edit Mode) is a new line. An object without an id (started with +, or drawn), and a copy of one
        (Duplicate copies the id: the object Ridge drew is the Area, the copy is new), are new lines, taken away
        once Refresh has made them Areas. An Area whose object is gone, or has no spline left, is deleted. A line
        closed or opened changes kind: a new one of the other kind, the old one deleted."""
        kind = grading.AREA if role == "areas" else grading.LINEAR
        drawn = self.loaded.get(f"bundle:{role}", {})
        before = dict(drawn.get("lines", []))
        hs_before = drawn.get("handles", {})
        names = drawn.get("objects", {})
        objs = self._line_objects(role)
        # the object Ridge drew for an id comes first, so a copy of it never takes its place
        objs.sort(key=lambda o: 0 if names.get(o.get(GUID)) == o.name else 1)
        out, extra, seen = [], [], set()
        for obj in objs:
            gid = obj.get(GUID)
            mine = gid in before and gid not in seen
            lines = list(zip(self._splines(obj), self._spline_handles(obj)))
            for n, ((pts, closed), h) in enumerate(lines):
                k = grading.AREA if closed else grading.LINEAR
                if n == 0 and mine and k == kind:
                    seen.add(gid)
                    if (len(before[gid]) != len(pts) or not np.allclose(np.asarray(before[gid]), pts, atol=1e-4)
                            or not _same_handles(h, hs_before.get(gid))):  # fmt: skip
                        out.append(("edit", kind, gid, pts, None, h))
                else:  # (a new line; or this one closed or opened: its old kind's is deleted below)
                    # (its own name when it was given one: one started with + is "Area" or "Alignment", as before)
                    named = None if gid or obj.get("ridge_new") else obj.name
                    out.append(("add", k, None, pts, named, h))
            if not mine:
                extra.append(obj)
        out += [("delete", kind, gid, None, None, None) for gid in before if gid not in seen]
        return out, extra

    def _target_changes(self, obj) -> list:
        """The Targets curve object against what Ridge drew (as for Areas and Alignments)."""
        old = self.loaded.get("bundle:targets", {}).get("lines", [])
        now = [pts for pts, _closed in self._splines(obj)]
        ids = bundles.match(old, now)
        before = dict(old)
        out = []
        for gid, pts in zip(ids, now):
            if gid is None:
                out.append(("add", None, pts))
            elif len(before[gid]) != len(pts) or not np.allclose(np.asarray(before[gid])[:, :2], pts[:, :2],
                                                                  atol=1e-4):  # fmt: skip
                out.append(("edit", gid, pts))
        out += [("delete", gid, None) for gid, _p in old if gid not in ids]
        return out

    def edited_lines(self) -> dict:
        """{GlobalId: (n, 3) local points} of Areas and Alignments reshaped and not yet applied (the
        rail preview follows them, RDG request 0.8.8)."""
        out = {}
        for role in ("areas", "linears"):
            for action, kind, gid, pts, _name, _h in self._grading_changes(role)[0]:
                if action == "edit":
                    el = self.project.model.by_guid(gid)
                    out[gid] = (grading.stored_heights(el, pts[:, :2], kind == grading.AREA)
                                if grading.params(el)["ZMode"] == "project" else pts)  # fmt: skip
        return out

    def _apply_grading(self, changes, strays) -> None:
        p, sid = self.project, self.sid
        grade = None
        for action, kind, gid, pts, name, hs in changes:
            if action == "delete":
                core_edits.delete(p, p.model.by_guid(gid), sid)
                continue
            pts = np.asarray(pts, float)
            curve = {"Handles": grading.handles_text(hs)}  # (0.48: a Bezier's handles kept; a poly line none)
            if action == "add":
                if kind == grading.AREA:
                    el = grading.add_area(
                        p, pts, float(np.mean(pts[:, 2])), name=name or "Area", sid=sid, ZMode=grading.NEW_HEIGHTS
                    )  # (0.105.32: on the terrain by default)
                    if curve["Handles"]:
                        grading.edit(p, el, sid, **curve)
                else:
                    if np.allclose(pts[:, 2] + p.origin[2], 0.0, atol=1e-3):  # drawn at z 0: on the terrain
                        grade = grade or GradeSampler(p, sid)
                        z = grade.sample(pts[:, :2])
                        pts[:, 2] = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
                    el = grading.add_linear(p, pts, name=name or "Alignment", sid=sid, ZMode=grading.NEW_HEIGHTS)
                    self.alignments.made_linear(el)  # (0.48: a wall?)
                    if curve["Handles"]:
                        grading.edit(p, p.model.by_guid(el.GlobalId), sid, **curve)
                continue
            el = p.model.by_guid(gid)
            prm = grading.params(el)
            if kind == grading.AREA and prm["ZMode"] == "plane":
                elev = float(np.mean(pts[:, 2]))
                moved = abs(elev - float(prm["Elevation"])) > 1e-4
                pts = armature.carry_heights(pts[:, :2], prm["points"], closed=True)
                pts[:, 2] = elev if moved else pts[:, 2]
                grading.edit(p, el, sid, coords=pts, **({"Elevation": elev} if moved else {}), **curve)
            elif prm["ZMode"] == "project":  # the drawn heights are the terrain's: keep the stored ones
                grading.edit(p, el, sid, coords=grading.stored_heights(el, pts[:, :2], kind == grading.AREA), **curve)
            else:
                grading.edit(p, el, sid, coords=pts, **curve)
        for obj in strays:  # their splines are Areas and Linears now
            bpy.data.objects.remove(obj, do_unlink=True)

    def apply_edits(self, moved_out: str = "delete") -> dict:
        """Apply the Ridge tree's changes to the IFC in the active state.
        moved_out: 'delete' (remove from IFC), 'keep' (keep in IFC; object goes back) or (0.105.51) 'wait': what
        was dragged out of the tree is left as it is, for Refresh to ask about."""
        p, sid, sc = self.project, self.sid, self.scale
        self.applied_undrawn = True  # (0.105.51: until the view is drawn again, nothing more is read as an edit)
        from . import planting_view

        planting_view.take_outline_edits(self)  # (a Planting Area's boundary reshaped: Fen 261130)
        from . import section_view

        section_view.take_edits(self)  # (a section line moved in the view: 0.26)
        from . import scan_view

        scan_view.take_edits(self)  # (0.71.0: a linked building moved or turned in the view)
        from . import deleted_view

        if moved_out != "wait":
            # (0.105.39: a list's item whose drawing was deleted by hand. 0.105.51: not when edits are only being
            # kept before a redraw: a row of a list is removed at Refresh, and its drawing is held out of the view
            # until then, `display._keep_deleted`: what Ridge itself took away must never be read as deleted here)
            deleted_view.take(self)
        from . import plan_view

        plan_view.take_edits(self)  # (0.72.0: a plan's outline reshaped in the view)
        from . import note_view

        note_view.take_edits(self)  # (0.105.45: a dimension's or a leader's line moved in the view)
        from . import pond_view

        pond_view.take_edits(self)  # (0.99.0: a pond's likewise)
        from . import display as _display

        _display.take_clearing_edits(self)  # (0.100.0: a clearing's likewise)
        from . import work_area

        work_area.take_edits(self)  # (0.79.0: a drawn work area's outline reshaped)
        from . import cloud_hide_view

        if cloud_hide_view.take_edits(self):  # (0.105.56: a hidden area reshaped, or its outline deleted)
            self.cloud_hidden_changed = True
        d = self._diff()
        grade = GradeSampler(p, sid)
        for obj in d["moved"]:
            el = p.model.by_guid(obj[GUID])
            if obj[KIND] == "plant":
                x, y = plant_where(obj)
                plants.move_plant(p, el, x / sc, y / sc, grade, sid)
            elif states.is_base(p, sid):
                ridge_objects.set_matrix(p, el, view.placement_from_blender(obj, sc, p.origin[2]))
            else:
                states.move(p, el, sid, list(np.array(obj.location) / sc - (0.0, 0.0, p.origin[2])))
        if d["resized"]:
            self._take_sizes(d["resized"])
        for obj in d["reshaped"]:
            el = p.model.by_guid(obj[GUID])
            verts, tris = view.mesh_from_blender(obj, sc)
            obj[view.HASH] = ridge_objects.mesh_hash(verts, tris)
            if states.is_base(p, sid):
                ridge_objects.set_mesh(p, el, verts, tris)
            else:  # copy-on-write in an iteration
                states.set_override(p, el, sid, vis=False)
                new = ridge_objects.add_mesh_element(
                    p,
                    ridge_objects.chunk_of(p, el) or Chunk.ENTOURAGE,
                    el.Name,
                    verts,
                    tris,
                    view.placement_from_blender(obj, sc, p.origin[2]),
                    sid,
                )
                obj[GUID] = new.GlobalId
        for obj in d["recategorised"]:
            el = p.model.by_guid(obj[GUID])
            chunk, _ = view.chunk_of_collection(view.role_of(obj.users_collection[0]))
            if chunk is not None:
                ridge_objects.set_chunk(p, el, chunk)
        types = plants.species_types(p)
        for obj in list(d["added"]):
            col = next((view.role_of(c) for c in obj.users_collection if view.role_of(c) in view.GROUPS), None)
            chunk, role = view.chunk_of_collection(col)
            if role == "plants" or obj.get(KIND) == "plant":
                species = obj.get(SPECIES) or obj.name.split(" [")[0].split(".")[0]
                t = types.get(species) or plants.add_species(p, species)
                types[species] = t
                x, y = plant_where(obj)
                el = plants.place_plant(p, t, x / sc, y / sc, grade, sid=sid)
            else:
                verts, tris = view.mesh_from_blender(obj, sc)
                if not len(tris):  # nothing to store (an empty collection, a curve with no fill)
                    d["added"].remove(obj)
                    d["ignored"].append(obj)
                    continue
                el = ridge_objects.add_mesh_element(
                    p,
                    chunk,
                    obj.name,
                    verts,
                    tris,
                    view.placement_from_blender(obj, sc, p.origin[2]),
                    sid,
                    kind=obj.get("ridge_object_kind"),  # chosen in Add to Ridge; else guessed from the name
                )
                obj[KIND] = "object"
                if "ridge_follow_ground" not in obj:
                    obj["ridge_follow_ground"] = chunk == Chunk.ENTOURAGE  # entourage follows ground
                obj[view.HASH] = ridge_objects.mesh_hash(verts, tris)  # IFC copy matches: keep this mesh
            obj[GUID] = el.GlobalId
        gone = list(d["deleted"])
        if moved_out == "delete":
            gone += [o[GUID] for o in d["moved_out"]]
            for o in d["moved_out"]:
                for k in (GUID, KIND):
                    if k in o:
                        del o[k]  # it is a plain Blender object now
        elif moved_out != "wait":
            for o in d["moved_out"]:
                st = self.loaded[o[GUID]]
                for c in list(o.users_collection):  # take it back out of wherever it was dragged
                    c.objects.unlink(o)
                view.collection(st["collection"]).objects.link(o)
        for obj, _col in view.tree_objects():  # Follow ground toggles
            if obj.get(KIND) == "object" and obj.get(GUID) and "ridge_follow_ground" in obj:
                el = p.model.by_guid(obj[GUID])
                if bool(obj["ridge_follow_ground"]) != ridge_objects.follows_ground(el, p, sid):
                    ridge_objects.set_follows_ground(p, el, bool(obj["ridge_follow_ground"]), sid)
        for guid in gone:
            core_edits.delete(p, p.model.by_guid(guid), sid)
        self._apply_grading(d["grading"], d["strays"])
        for action, gid, pts in d["targets"]:
            p = self.project
            if action == "add":
                grading.add_target(p, np.column_stack([pts[:, :2], np.zeros(len(pts))]), sid=self.sid)
            elif action == "edit":
                flat = np.column_stack([pts[:, :2], np.zeros(len(pts))])
                grading.edit_target(p, p.model.by_guid(gid), self.sid, flat)
            else:
                core_edits.delete(p, p.model.by_guid(gid), self.sid)
        from . import tin_view

        tin_changes = tin_view.apply(self)
        return {
            "TIN inputs": tin_changes,
            "moved": len(d["moved"]),
            "resized": len(d["resized"]),
            "added": len(d["added"]),
            "deleted": len(gone),
            "areas": sum(1 for c in d["grading"] if c[1] == grading.AREA),
            "linears": sum(1 for c in d["grading"] if c[1] == grading.LINEAR),
            "targets": len(d["targets"]),
            "reshaped": len(d["reshaped"]),
            "recategorised": len(d["recategorised"]),
            "ignored": [o.name for o in d["ignored"]],
        }


def plant_where(obj) -> tuple[float, float]:
    """Where a plant stands (Blender's units, world): its origin, as Ridge draws it, or, its model's geometry moved
    off its origin (0.81.0, Fen 261217: "if I apply location, the origin goes back to the 0,0,0 and the plant ends up
    in the sky"), the middle of its model's footprint. Its height is always the ground's."""
    from mathutils import Vector

    # 0.105.35 (Fen 261223, a colleague's project: 648 of 693 trees written onto the project's origin): its place
    # is read from its own settings and its own mesh, never from what Blender shows of it. `bound_box` is the
    # shape after its modifiers: a tree the section's cut trims had its middle off its origin and was read as
    # moved, and one switched off has no shape and no world matrix worked out at all. A plant that shares its
    # species' model (every one Ridge draws) cannot have had Apply Location: that makes its mesh its own
    m = obj.matrix_basis if obj.parent is None else obj.matrix_world
    loc = m.translation
    data = getattr(obj, "data", None)
    if data is None or getattr(data, "users", 2) > 1 or not hasattr(data, "vertices") or not len(data.vertices):
        return float(loc.x), float(loc.y)
    co = np.empty(len(data.vertices) * 3, dtype=np.float32)
    data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    lo, hi = co.min(axis=0), co.max(axis=0)
    box = [m @ Vector((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    xs, ys = [b.x for b in box], [b.y for b in box]
    cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    half = max(max(xs) - min(xs), max(ys) - min(ys)) / 2.0
    if half > 0 and ((cx - loc.x) ** 2 + (cy - loc.y) ** 2) ** 0.5 > max(0.5 * half, 1e-3):
        return float(cx), float(cy)
    return float(loc.x), float(loc.y)
