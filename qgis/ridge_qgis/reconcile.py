"""Turning edits in Ridge's QGIS layers into IFC edits (the edit side of the session).

Each layer is compared with what was loaded from the IFC; additions, changes and
deletions are applied in the active state through Ridge Core.
"""

from __future__ import annotations

import json

import numpy as np
import shapely

from .compat import to_python
from .ridge_core import arcs, armature, grading, plants, pointclouds, regrade, states
from .ridge_core import edits as core_edits
from .ridge_core import objects as ridge_objects
from .ridge_core.intake import context
from .ridge_core.project import Chunk
from .ridge_core.sampling import GradeSampler

GUID = "ridge_guid"


def _drawn(added, changed, deleted, plan):
    """Leave out features with no line or outline (Fen 0.10.0): a new one not drawn yet waits; one
    whose line was deleted (its only part) is deleted."""
    from .compat import to_python

    gone = [to_python(f[GUID]) for f, _ in changed if plan(f) is None]
    return ([f for f in added if plan(f) is not None], [(f, o) for f, o in changed if plan(f) is not None],
            list(deleted) + [g for g in gone if g])  # fmt: skip


class _GroundWhenAsked:
    """The ground of an iteration whose grading was just edited, regraded the first time a height is asked of it
    (0.105.53): what is placed in the same Refresh as a grading edit stands on the new ground, and a Refresh that
    places nothing leaves the regrade to its own step."""

    def __init__(self, project, sid):
        self._project, self._sid, self._ground = project, sid, None

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if self._ground is None:
            from .ridge_core import phases

            regrade.regrade(self._project, phases.phase_of_state(self._project, self._sid))
            self._ground = GradeSampler(self._project, self._sid)
        return getattr(self._ground, name)


class ReconcileMixin:
    """Applies layer edits to the IFC (mixed into RidgeSession)."""

    STYLED = ("context:", "objects:", "areas", "linears", "targets", "plants")  # layers whose look Blender copies

    def store_layer_styles(self) -> int:
        """Keep each Ridge layer's colors and line style in the IFC for Blender (RDG request
        0.6.7). Only the look: visibility stays separate in each app."""
        from .ridge_core.layerstyles import LayerStyles, drop_parts, set_feature_looks
        from .styles import category_styles, feature_looks, layer_style

        out = []
        classed = 0
        for role in list(self.layers):
            lyr = self.layer(role)
            if lyr is None:
                continue
            if role.startswith("cad:"):  # a drawing's layers: one style per drawing layer (0.19)
                guid, kind = role.split(":")[1:3]
                if kind in ("lines", "annotation_lines"):
                    out += category_styles(f"cad:{guid}:", lyr)
                continue
            if not role.startswith(self.STYLED):
                continue
            st = layer_style(role, lyr)
            if st is not None:
                out.append(st)
            if role.startswith("context:"):  # (0.105.44: its features' own looks: categories, rules, cased lines)
                try:
                    looks, by = feature_looks(role, lyr)
                    out += looks
                    els = context.features(self.project, role[len("context:") :])
                    classed += set_feature_looks(self.project, els, by)
                    classed += drop_parts(self.project, role, {st.role for st in looks})
                except Exception as e:  # never silently; the layer's own look is still kept
                    from .ridge_core import log

                    log.caught(e, f"reading the looks of {lyr.name()}'s features")
        changed = LayerStyles(self.project).write(out) if out else 0
        if changed or classed:
            # unsaved, but not an edit the view must be drawn again for: the styles came from the
            # layers themselves (0.24.0: counted, it made every Refresh redraw)
            self._ifc_dirty = True
        return changed

    def placeholder_height(self) -> float:
        """Height of a placeholder block drawn in QGIS: 3 ft (1 m in metric projects)."""
        return 1.0 if self.project.length_unit.is_metric else 3.0

    def _move_object(self, el, old_g, new_g, sid):
        """A footprint moved and/or rotated in QGIS: move and turn the element (RDG request 0.6.7).
        A reshaped outline isn't a change Ridge can make to a 3D object: it is said, not applied."""
        import numpy as np

        p = self.project
        ang = None
        oa = [np.asarray(g.exterior.coords) for g in shapely.get_parts(old_g) if g.geom_type == "Polygon"]
        na = [np.asarray(g.exterior.coords) for g in shapely.get_parts(new_g) if g.geom_type == "Polygon"]
        if len(oa) == len(na) and oa:
            angs = [ridge_objects.plan_rotation(x, y) for x, y in zip(oa, na)]
            if any(a is None for a in angs):
                self.log(f"“{el.Name}”: its outline was reshaped in QGIS; change its shape in Blender (moved only)")
            else:
                ang = float(np.mean(angs))
        oc, nc = old_g.centroid, new_g.centroid
        dx, dy = nc.x - oc.x, nc.y - oc.y
        turn = ang is not None and abs(ang) > 1e-6
        if abs(dx) < 1e-6 and abs(dy) < 1e-6 and not turn:
            return
        m = ridge_objects.placement_matrix(el).copy()
        x, y, z = states.position(p, el, sid)
        m[:3, 3] = (x, y, z)
        dx, dy = dx / p.map_scale, dy / p.map_scale  # map units to local (0.11.1)
        if turn:  # about the outline's centre, as QGIS's Rotate tool turns it
            cx, cy = p.to_local_xy(oc.x, oc.y)
            r = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
            m[:2, :3] = r @ m[:2, :3]
            m[:2, 3] = r @ (m[:2, 3] - [cx, cy]) + [cx, cy]
        m[0, 3] += dx
        m[1, 3] += dy
        if states.is_base(p, sid):
            ridge_objects.set_matrix(p, el, m)
        elif not turn:
            states.move(p, el, sid, [m[0, 3], m[1, 3], m[2, 3]])
        else:  # an iteration turning an object: its own copy (as Blender does for reshaping)
            verts, tris = ridge_objects.mesh_of(el)
            states.set_override(p, el, sid, vis=False)
            ridge_objects.add_mesh_element(
                p, ridge_objects.chunk_of(p, el) or Chunk.ENTOURAGE, el.Name, verts, tris, m, sid
            )

    def pending_edits(self) -> dict:
        """{role: (added, changed, deleted)} counts, without applying anything."""
        out = {}
        self._forget_missing_layers()
        for role in list(self.loaded):
            a, c, d = self._diff(role)
            if a or c or d:
                out[role] = (len(a), len(c), len(d))
        return out

    def _forget_missing_layers(self):
        """Layers removed from the QGIS project (by hand, or replaced by a rebuild) have no
        edits to apply: forget them. Never read as "every feature deleted"."""
        for role in list(self.loaded):
            if self.layer(role) is None:
                self.loaded.pop(role, None)
                self.layers.pop(role, None)

    def _diff(self, role):
        lyr = self.layer(role)
        before = self.loaded.get(role)
        if lyr is None or before is None:
            return [], [], []
        now = {f.id(): (self._sig(f), f) for f in lyr.getFeatures()}
        # 0.56.3 (the review of 0.56): two features with one id. QGIS's paste and "copy and move feature" copy
        # every attribute, Ridge's id with them; the copy was read as the original changed (a pasted plant moved
        # its original and was itself gone after the redraw). The feature that was there before is the element;
        # any other with its id is a new one.
        with_id = {}
        for fid, (sig, _f) in now.items():
            if sig[0]:
                with_id.setdefault(sig[0], []).append(fid)
        copies = set()
        for guid, fids in with_id.items():
            if len(fids) > 1:
                first = next((fid for fid in fids if fid in before and before[fid][0] == guid), min(fids))
                copies.update(fid for fid in fids if fid != first)
        added = [f for fid, (sig, f) in now.items() if not sig[0] or fid in copies]
        seen = {sig[0] for sig, _ in now.values() if sig[0]}
        deleted = [guid for guid, _, _ in before.values() if guid and guid not in seen]
        old_by_guid = {g: (w, a) for g, w, a in before.values() if g}
        changed = []
        for fid, (sig, f) in now.items():
            if fid in copies:
                continue
            if sig[0] and sig[0] in old_by_guid and (sig[1], sig[2]) != old_by_guid[sig[0]]:
                changed.append((f, old_by_guid[sig[0]]))
        return added, changed, deleted

    def _apply_grading_edits(self, grade) -> dict:
        """The Areas and Alignments layers (RDG request 0.8.6). An outline or line redrawn in plan
        keeps the heights it had (armature.carry_heights); a new Alignment takes the terrain's
        heights under it, or the heights typed on its vertices."""
        p, sid = self.project, self.sid
        oh = p.origin[2]
        by_guid = p.model.by_guid
        counts = {}

        def plan(f):
            """(xy, z, handles) of a feature's outline or line; None when it has none (or a single point). z: None
            where no height was given (0.84.0: arcs kept as arcs, `_drawn_line`)."""
            got = self._drawn_line(f)
            if got is None:
                return None
            coords, handles = got
            z = coords[:, 2]
            z = None if not np.isfinite(z).any() else np.where(np.isfinite(z), z, 0.0)
            return coords[:, :2], z, handles

        def value(f, key, default=None):
            v = to_python(f[key]) if key in f.fields().names() else None
            return default if v is None or v == "" else v

        # Areas
        a, c, d = self._diff("areas")
        a, c, d = _drawn(a, c, d, plan)
        for f in a:
            xy, _, hs = plan(f)
            elev = value(f, "elevation")
            typed = elev is not None
            if elev is None:  # no elevation typed: the ground's middle height along the outline
                elev = float(np.nanmedian(grade.sample(xy))) + oh
            grading.add_area(
                p,
                xy,
                float(elev) - oh,
                name=value(f, "name", "Area"),
                sid=sid,
                Slope=float(value(f, "slope", 0.0)),
                Direction=float(value(f, "direction", 180.0)),
                Handles=grading.handles_text(hs),
                # (0.105.32: on the terrain by default; with an elevation typed, a plane at it, as before)
                ZMode="plane" if typed else grading.NEW_HEIGHTS,
            )
        for f, _ in c:
            el = by_guid(f[GUID])
            prm = grading.params(el)
            xy, _, hs = plan(f)
            # (0.105.31: a Bezier stretch QGIS drew as arcs and this edit left alone: its own points and handles)
            xy, hs, _kept = arcs.put_back(prm["points"], grading.handles_of(prm), xy, hs, closed=True,
                                          fit=arcs.fit_for(p))  # fmt: skip
            coords = grading.stored_heights(el, xy, closed=True)
            hs = arcs.carry(prm["points"], grading.handles_of(prm), xy, hs, closed=True)
            elev = float(value(f, "elevation", prm["Elevation"] + oh)) - oh
            if prm["ZMode"] == "plane":
                coords[:, 2] = elev
            el = grading.edit(p, el, sid, coords=coords, Elevation=elev, Slope=float(value(f, "slope", prm["Slope"])),
                              Direction=float(value(f, "direction", prm["Direction"])),
                              Handles=grading.handles_text(hs))  # fmt: skip
            if value(f, "name") and value(f, "name") != el.Name:
                el.Name = value(f, "name")
        for g in d:
            self._delete(by_guid(g))
        counts["areas"] = (len(a), len(c), len(d))

        # Linears
        a, c, d = self._diff("linears")
        a, c, d = _drawn(a, c, d, plan)
        waiting = []
        for f in a:
            xy, z, hs = plan(f)
            ground = grade.sample(xy)
            if z is None:
                z = np.zeros(len(xy))
            z = np.where(z != 0.0, z, ground)
            if not np.isfinite(z).any():  # (0.33.3, Fen 261207: raised at every check while drawing; QGIS hung)
                waiting.append(f"An Alignment drawn off the terrain wasn't added (“{value(f, 'name', 'Linear')}”): "
                               "draw it again over the site")  # fmt: skip
                continue
            z = np.where(np.isfinite(z), z, np.nanmean(z))
            el = grading.add_linear(p, np.column_stack([xy, z]), name=value(f, "name", "Alignment"), sid=sid,
                                    Handles=grading.handles_text(hs), ZMode=grading.NEW_HEIGHTS)  # fmt: skip
            self.alignments.made_linear(el)  # (0.48: a retaining wall if one was asked for)
        from .ridge_core import stations as _stations

        for f, _ in c:
            el = by_guid(f[GUID])
            xy, z, hs = plan(f)
            old = grading.params(el)
            # (0.105.31: a Bezier stretch QGIS drew as arcs and this edit left alone: its own points and handles)
            xy, hs, kept = arcs.put_back(old["points"], grading.handles_of(old), xy, hs, fit=arcs.fit_for(p))
            z = None if z is None else np.asarray(z)[kept]
            coords = grading.stored_heights(el, xy, closed=False, given=z)
            hs = arcs.carry(old["points"], grading.handles_of(old), xy, hs)
            had = {  # (by key: 0.44 numbers the stations again after the edit; named as they were before it)
                st.key: st.ident
                for st in _stations.layout(p, el).stations
                if st.kind == _stations.VERTEX and not st.problem
            }
            el = grading.edit(p, el, sid, coords=coords, Handles=grading.handles_text(hs))
            lost = sorted(had[st.key] for st in _stations.layout(p, el).stations if st.key in had and st.problem)
            if lost:  # (Fen 261210: never silently: which stations lost their vertex in this edit)
                waiting.append(f"{len(lost)} station(s) of {grading.tag_of(el)} lost their vertex in this edit "
                               f"({', '.join(lost)}): tie each to another vertex, or remove it")  # fmt: skip
            if value(f, "name") and value(f, "name") != el.Name:
                el.Name = value(f, "name")
        for g in d:
            self._delete(by_guid(g))
        counts["linears"] = (len(a) - len(waiting), len(c), len(d))
        self._grading_waiting = waiting

        # target lines (0.8.8): plain 2D lines; their heights don't matter (sides meet the ground there)
        a, c, d = self._diff("targets")
        a, c, d = _drawn(a, c, d, plan)
        for f in a:
            xy, _, _ = plan(f)
            grading.add_target(p, np.column_stack([xy, np.zeros(len(xy))]), name=value(f, "name", "Target"), sid=sid)
        for f, _ in c:
            xy, _, _ = plan(f)
            el = grading.edit_target(p, by_guid(f[GUID]), sid, np.column_stack([xy, np.zeros(len(xy))]))
            if value(f, "name") and value(f, "name") != el.Name:
                el.Name = value(f, "name")
        for g in d:
            self._delete(by_guid(g))
        counts["targets"] = (len(a), len(c), len(d))
        return counts

    def edited_lines(self) -> dict:
        """{GlobalId: (n, 3) local points} of Areas and Alignments reshaped in their layers and not
        yet in the IFC (for the rail preview while you edit)."""
        from .compat import to_python as _py

        out = {}
        for role in ("areas", "linears"):
            _a, c, _d = self._diff(role)
            for f, _ in c:
                guid = _py(f[GUID])
                el = self.project.model.by_guid(guid) if guid else None
                if el is None:
                    continue
                got = self._drawn_line(f, closed=role == "areas")
                if got is None:
                    continue
                coords, hs = got
                prm = grading.params(el)
                coords, hs, _kept = arcs.put_back(prm["points"], grading.handles_of(prm), coords, hs,
                                                  closed=role == "areas", fit=arcs.fit_for(self.project))  # fmt: skip
                hs = arcs.carry(prm["points"], grading.handles_of(prm), coords, hs, closed=role == "areas")
                # (0.84.0: traced along its arcs, as it will be graded)
                xy = armature.bezier(coords[:, :2], hs, role == "areas") if any(h is not None for h in hs) else coords
                out[guid] = grading.stored_heights(el, np.asarray(xy, float)[:, :2], closed=role == "areas")
        return out

    def grading_waiting(self) -> list:
        """What was drawn and couldn't be added (said, never raised): an Alignment off the terrain (0.33.3)."""
        return list(getattr(self, "_grading_waiting", []) or [])

    def adopt_new_grading(self) -> list:
        """RDG request (0.8.7): an Area or an Alignment just drawn shows in Terrain Operations at once,
        with its settings, not only after Refresh. Adds (and reshapes) in the Areas and Alignments
        layers go into the IFC now, without regrading (Refresh still does that: the terrain is
        marked out of date); the layers stay in editing. Returns the new elements' GlobalIds."""
        pend = self.pending_edits()
        if not any(pend.get(r, (0, 0, 0))[0] for r in ("areas", "linears", "targets")):
            self._grading_waiting = []  # (nothing waiting any more)
            return []
        before = {e.GlobalId for e in grading.elements(self.project)}
        editing = []
        for role in ("areas", "linears", "targets"):
            lyr = self.layer(role)
            if lyr is not None and lyr.isEditable():
                editing.append(role)
                lyr.commitChanges()
        self.ifc_dirty = True
        self._apply_grading_edits(GradeSampler(self.project, self.sid))
        self._edits_applied = True  # (these layers are drawn from the IFC now: layers._sync_vector_now)
        from qgis.core import QgsProject

        lyr = self.layer("areas") or self.layer("linears")
        node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
        self._load_grading(node.parent() if node is not None else None, *self.project.origin)
        self._edits_applied = False
        for role in editing:
            self.layer(role).startEditing()
        if self.on_layers_changed:
            self.on_layers_changed()
        return [e.GlobalId for e in grading.elements(self.project, sid=self.sid) if e.GlobalId not in before]

    def _commit_layer_edits(self):
        for role in list(self.loaded):
            lyr = self.layer(role)
            if lyr is not None and lyr.isEditable():
                lyr.commitChanges()

    def _drawn_line(self, f, closed=None):
        """(coords (n, 3) local, handles) of an Area's outline or an Alignment's line as drawn in its layer (0.84.0,
        #48): its straight runs' points, and each arc as its ends with the handles of the circle (`arcs`), never as
        hundreds of points. A height not given (QGIS's 0, or none) is NaN. None when it has no line (or one point)."""
        from .ridge_core import arcs as _arcs

        g = f.geometry()
        if g is None or g.isNull() or g.isEmpty():
            return None
        try:
            got = _arcs.parts_of_wkt(g.asWkt(17))
        except ValueError as e:  # (a point, or a kind of line not known here: read as its vertices, as before 0.84)
            shp = self._geom(f)
            if shp is not None and shp.geom_type.startswith("Multi"):
                shp = shp.geoms[0]
            if shp is None or shp.geom_type == "Point":
                return None
            from .ridge_core import log as _log

            _log.caught(e, "a drawn line read as its vertices")
            ring = shp.exterior if shp.geom_type == "Polygon" else shp
            got = [("line", np.asarray(ring.coords, float))], shp.geom_type == "Polygon"
        if got is not None and got[0]:
            got = ([(k, v if v.shape[1] >= 3 else np.column_stack([v[:, :2], np.full(len(v), np.nan)])) for k, v in
                    ((k, np.atleast_2d(np.asarray(v, float))) for k, v in got[0])], got[1])  # fmt: skip
        if got is None or not got[0]:
            return None
        parts, was_closed = got
        closed = was_closed if closed is None else closed
        oh = self.project.origin[2]
        local = []
        for kind, pts in parts:
            pts = np.asarray(pts, float)
            xy = self.project.local_points(pts[:, :2])  # (with the map scale: 0.11.1)
            z = np.where((pts[:, 2] == 0.0) | ~np.isfinite(pts[:, 2]), np.nan, pts[:, 2] - oh)
            local.append((kind, np.column_stack([xy, z])))
        coords, handles = _arcs.from_parts(local, closed=closed)
        if len(coords) < 2:
            return None
        return coords, handles

    def _geom(self, f):
        """A feature's geometry (shapely), or None when it has none: one not drawn yet, or whose
        only part was deleted (Fen 0.10.0: reading that empty geometry was an error)."""
        g = f.geometry()
        if g is None or g.isNull() or g.isEmpty():
            return None
        from .qgis_io import _shapely_of  # (a one-point "line" read as its point: Fen 261203)

        return _shapely_of(g)

    def _apply_cloud_hidden_edits(self) -> dict:
        """0.105.56: the Hidden areas layer's edits. An outline reshaped is that area's; one deleted is shown
        again; a polygon drawn there hides one more area of the cloud whose areas the layer holds (the picked
        one, `cloud_hidden_for`, when there are several). Its row's id is "<cloud>:<number>": the numbers of what
        is left change when one is removed, so the removals go last, highest first."""
        if "cloud_hidden" not in self.loaded:
            return {}
        import shapely

        a, c, d = _drawn(*self._diff("cloud_hidden"), lambda f: True if self._geom(f) is not None else None)

        def outline(f):
            g = self._geom(f)
            parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 0]
            return self.project.geom_to_local(shapely.force_2d(shapely.union_all(parts))) if parts else None

        n = 0
        for f, (old_wkb, _old_attrs) in c:
            if bytes(f.geometry().asWkb()) == bytes(old_wkb or b""):
                continue
            g = outline(f)
            if g is not None:
                n += bool(self.plants.reshape_cloud_hidden(to_python(f[GUID]), g))
        new = 0
        for f in a:
            g = outline(f)
            cloud = getattr(self, "cloud_hidden_for", "") or next(
                (el.GlobalId for el in pointclouds.point_clouds(self.project, self.sid)), "")  # fmt: skip
            if g is not None and cloud:
                self.plants.hide_cloud_area(cloud, g)
                new += 1
        gone = 0
        for ident in sorted(d, key=lambda x: -int(str(x).rpartition(":")[2] or 0)):
            try:
                self.plants.remove_cloud_hidden(ident)
                gone += 1
            except ValueError:
                continue
        if n or new or gone:
            self.ifc_dirty = True
            self._edits_applied = True  # (the layer, and the clouds without their hidden areas, drawn again)
            self.cloud_hidden_changed = True
        return {"cloud_hidden": (new, n, gone)}

    def _apply_hardscape_edits(self) -> dict:
        """0.105.53 (Fen 261224: "I cant seem to edit hardscapes"; "items that arent attached to an
        alignment/area"): the Hardscape layer's edits. An Area hardscape with its own outline, reshaped: its
        outline. One deleted there: removed. Anything else (one that follows an Area or an Alignment, a line with
        a width, a polygon drawn new) is not this layer's to change: said, and drawn again as it is."""
        if "hardscape" not in self.loaded:
            return {}
        from .ridge_core import edits as core_edits
        from .ridge_core import hardscape
        from .ridge_core import log as ridge_log

        a, c, d = _drawn(*self._diff("hardscape"), lambda f: True if self._geom(f) is not None else None)
        p, sid, n, left = self.project, self.sid, 0, []
        for f, (old_wkb, _old_attrs) in c:
            if bytes(f.geometry().asWkb()) == bytes(old_wkb or b""):
                continue
            el = p.model.by_guid(to_python(f[GUID]))
            if not hardscape.own_outline(el):
                follows = hardscape.params(el).get("Follows")
                left.append(f"“{el.Name}” " + (f"follows {follows}: edit that" if follows else
                                               "is a line with a width: change it in its options"))  # fmt: skip
                continue
            g = self._geom(f)
            parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 0]
            if not parts:
                left.append(f"“{el.Name}” was left with no outline: kept as it was")
                continue
            ring = np.asarray(max(parts, key=lambda q: q.area).exterior.coords, float)[:-1, :2]
            local = p.local_points(np.column_stack([ring, np.zeros(len(ring))]))[:, :2]
            hardscape.edit(p, el, sid, coords=local)
            n += 1
        gone = 0
        for guid in d:
            try:
                core_edits.delete(p, p.model.by_guid(guid), sid)
                gone += 1
            except RuntimeError:  # (not in this file any more)
                continue
        if a:
            left.append(f"{len(a)} polygon(s) drawn in the Hardscape layer: add a hardscape with + in its list")
        if left:
            self.log("Hardscape: " + "; ".join(left))
            ridge_log.note("Hardscape layer: " + "; ".join(left))
        if n or gone:
            self.ifc_dirty = True
            self.hardscape.hardscape_pending = True
        if n or gone or left:
            self._edits_applied = True  # (the layer is drawn again from the IFC)
        return {"hardscape": (0, n, gone)}

    def _apply_clearing_edits(self) -> dict:
        """0.105.15 (Fen 261222: clearings "should always be editable, adding, removing points"): the Clearings
        layer's edits. An outline reshaped is the clearing's; a new polygon, a new clearing (Area, in this state's
        phase); its name typed; deleted, gone (what it cleared comes back)."""
        import shapely

        a, c, d = _drawn(*self._diff("clearings"), lambda f: True if self._geom(f) is not None else None)

        def outline(f):
            g = self._geom(f)
            parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 0]
            if not parts:
                return None
            return self.project.geom_to_local(shapely.force_2d(shapely.union_all(parts)))

        for f in a:
            poly = outline(f)
            if poly is not None:
                self.clearings.add_clearing(poly, to_python(f["name"]) or "")
        for f, (old_wkb, old_attrs) in c:
            guid = to_python(f[GUID])
            if bytes(f.geometry().asWkb()) != bytes(old_wkb or b""):
                poly = outline(f)
                if poly is not None:
                    self.clearings.set_clearing_outline(guid, poly)
            name = to_python(f["name"])
            if name and name != old_attrs.get("name"):
                self.clearings.rename_clearing(guid, name)
        for g in d:
            self.clearings.remove_clearing(g)
        if a or c or d:
            self._edits_applied = True  # (the layers drawn again from the IFC)
        return {"clearings": (len(a), len(c), len(d))}

    def apply_edits(self) -> dict:
        """Apply QGIS layer edits to the IFC in the active state. Returns counts."""
        self._forget_missing_layers()
        self.store_layer_styles()
        from .ridge_core.hostsession import _any

        if _any(self.pending_edits()):  # (0.24.0: its counts, not the dict itself, which is never empty)
            self.ifc_dirty = True
        self._commit_layer_edits()
        p, sid = self.project, self.sid
        counts = {}
        grade = GradeSampler(p, sid)
        by_guid = p.model.by_guid

        counts.update(self._apply_grading_edits(grade))
        counts.update(self._apply_tin_edits())
        counts.update(self._apply_area_inside_edits())
        counts.update(self._apply_section_spot_edits())
        counts.update(self._apply_clearing_edits())
        counts.update(self._apply_hardscape_edits())
        counts.update(self._apply_cloud_hidden_edits())

        # terrain may have changed: this phase is regraded before anything is placed on it. 0.105.53 (Site E, Fen
        # 261224: "very long grading refresh times"): only when something is placed (a plant, an object, a context
        # feature: `_GroundWhenAsked`). It was regraded here every time, on the main thread with no progress shown
        # and the window not answering, and Refresh, finding the terrain already graded, said "terrain untouched"
        # and timed nothing. Refresh's own regrade (in the background, with its progress and its times) does it.
        if any(
            any(v)
            for k, v in counts.items()
            if k in ("areas", "linears", "targets") or k.startswith(("tin:", "inside:", "sides:"))
        ):
            grade = _GroundWhenAsked(p, sid)

        def present(a, c, d):  # (Fen 0.10.0) a feature with no geometry: a new one waits, an emptied one goes
            def has(f):
                return self._geom(f) is not None

            return _drawn(a, c, d, lambda f: True if has(f) else None)

        # plants
        a, c, d = present(*self._diff("plants"))
        types = plants.species_types(p)

        def species(name):
            name = name or "Unknown"
            if name not in types:
                types[name] = plants.add_species(p, name)
            return types[name]

        for f in a:
            pt = self._geom(f)
            plants.place_plant(
                p, species(to_python(f["species"])), *p.to_local_xy(pt.x, pt.y), grade, fid=None, sid=sid
            )
        for f, (old_wkb, old_attrs) in c:
            el = by_guid(f[GUID])
            pt = self._geom(f)
            new_species = to_python(f["species"])
            if new_species != old_attrs.get("species"):
                self._delete(el)
                plants.place_plant(p, species(new_species), *p.to_local_xy(pt.x, pt.y), grade, sid=sid)
            elif bytes(f.geometry().asWkb()) != old_wkb:
                plants.move_plant(p, el, *p.to_local_xy(pt.x, pt.y), grade, sid)
        for g in d:
            self._delete(by_guid(g))
        counts["plants"] = (len(a), len(c), len(d))

        # mesh elements: moving or rotating a footprint moves or turns the element (its shape is
        # Blender's); deleting removes it; a new outline becomes a placeholder block
        for role in [r for r in self.loaded if r.startswith("objects:")]:
            a, c, d = present(*self._diff(role))
            for f, (old_wkb, _old) in c:
                self._move_object(by_guid(f[GUID]), shapely.from_wkb(old_wkb), self._geom(f), sid)
            for g in d:
                self._delete(by_guid(g))
            chunk = Chunk[role.split(":")[1]]
            label = role.split(":", 2)[2]
            for f in a:
                for poly in shapely.get_parts(self._geom(f)):
                    if poly.geom_type == "Polygon" and poly.area > 0:
                        local = p.geom_to_local(poly)  # (with the map scale: 0.11.1)
                        ridge_objects.add_block(p, chunk, label, local, self.placeholder_height(), grade, sid)
            counts[role] = (len(a), len(c), len(d))

        # context layers
        for role in [r for r in self.loaded if r.startswith("context:")]:
            name = role.split(":", 1)[1]
            schema = json.loads(self.layer(role).customProperty("ridge/schema"))
            a, c, d = present(*self._diff(role))
            for f in a:
                rec = {k: to_python(f[k]) for k in schema}
                el = context.write_feature(p, self._geom(f), rec, name, schema, source="QGIS", grade=grade)
                states.mark_added_in_state(p, el, sid, phase=False)  # context shows in every phase
            for f, _ in c:
                el = by_guid(f[GUID])
                rec = {k: to_python(f[k]) for k in schema}
                if states.is_base(p, sid):
                    context.update_feature(p, el, self._geom(f), rec, grade)
                else:  # copy-on-write: Base keeps the original
                    states.set_override(p, el, sid, vis=False)
                    new = context.write_feature(p, self._geom(f), rec, name, schema, source="QGIS", grade=grade)
                    states.mark_added_in_state(p, new, sid, phase=False)
            for g in d:
                self._delete(by_guid(g))
            counts[role] = (len(a), len(c), len(d))
        counts.update(self._apply_building_moves())
        self._edits_applied = True  # (every layer is drawn from the IFC at the next load: layers._sync_vector_now)
        return counts

    def _apply_building_moves(self) -> dict:
        """Buildings moved or turned in their layer (0.91.0, Fen 261217): each whole building moved and turned with
        them (structures.move). A reshaped outline, a new or a deleted feature is not a change the outline can make
        to a building: said, and drawn as it is again."""
        import numpy as np

        from .ridge_core import log as ridge_log
        from .ridge_core import structures

        if "buildings" not in self.loaded:
            return {}
        p = self.project
        a, c, d = self._diff("buildings")
        moved = 0
        for f, (old_wkb, _old) in c:
            old_g, new_g = shapely.from_wkb(old_wkb), self._geom(f)
            if old_g is None or new_g is None or old_g.is_empty or new_g is None:
                continue
            try:
                b = p.model.by_guid(f[GUID])
            except RuntimeError:
                continue
            oa = [np.asarray(g.exterior.coords) for g in shapely.get_parts(old_g) if g.geom_type == "Polygon"]
            na = [np.asarray(g.exterior.coords) for g in shapely.get_parts(new_g) if g.geom_type == "Polygon"]
            angs = [ridge_objects.plan_rotation(x, y) for x, y in zip(oa, na)] if len(oa) == len(na) else [None]
            if not angs or any(x is None for x in angs):
                self.log(f"“{b.Name}”: its outline was reshaped; only moving and turning a building is taken here")
                continue
            oc, nc = old_g.centroid, new_g.centroid
            if abs(nc.x - oc.x) < 1e-6 and abs(nc.y - oc.y) < 1e-6 and abs(float(np.mean(angs))) < 1e-6:
                continue
            pivot = p.to_local_xy(oc.x, oc.y)
            structures.move(
                p,
                b,
                (nc.x - oc.x) / p.map_scale,
                (nc.y - oc.y) / p.map_scale,
                float(np.mean(angs)),
                pivot,
                sid=self.sid,
            )  # fmt: skip (0.105.24: in an iteration, there only)
            moved += 1
        if a or d:
            ridge_log.note(f"Buildings: {len(a)} new and {len(d)} deleted outline(s) left as they were: buildings "
                           "are made and removed in Structures", "WARNING")  # fmt: skip
        if moved:
            self.ifc_dirty = True
        return {"buildings": (0, moved, 0)}

    def _apply_tin_edits(self) -> dict:
        """Breaks, spot elevations and boundaries edited in a TIN's layers. Elevations come
        from the geometry's Z unless an elevation is typed in. Curves drawn in Blender are
        read-only here: their edits are undone with a message."""
        from .ridge_core import tin

        p, sid = self.project, self.sid
        by_guid = p.model.by_guid
        counts = {}
        for role in [r for r in self.loaded if r.startswith("tin:")]:
            _, op_guid, which = role.split(":")
            try:
                op = by_guid(op_guid)
            except RuntimeError:
                continue
            a, c, d = _drawn(*self._diff(role), lambda f: True if self._geom(f) is not None else None)
            if not (a or c or d):
                continue

            def local(f, old_attrs=None, which=which, role=role):
                g = self._geom(f)
                if which == "boundary":
                    return p.geom_to_local(g).buffer(0)
                xyz = np.asarray(g.coords if which == "break" else [g.coords[0]], float)
                if xyz.shape[1] < 3:
                    xyz = np.column_stack([xyz, np.full(len(xyz), np.nan)])
                # a number typed in sets the whole line; "varies" (or the height it showed) left
                # alone changes nothing (Fen 261203)
                typed = tin.typed_elevation(to_python(f["elevation"]))
                before = tin.typed_elevation(old_attrs.get("elevation")) if old_attrs is not None else None
                if typed is not None and (old_attrs is None or typed != before):
                    xyz[:, 2] = float(typed)
                elif not np.isfinite(xyz[:, 2]).all():
                    raise tin.TinError(
                        f"A {which} in “{self.layer(role).name()}” has no elevation: "
                        "draw it with Z values or type an elevation"
                    )
                xyz = p.local_points(xyz)  # (with the map scale: 0.11.1)
                return xyz if which == "break" else xyz[0]

            add = {"break": tin.add_break, "spot": tin.add_spot, "boundary": tin.add_boundary}[which]
            for f in a:
                name = to_python(f["name"]) or which.title()
                if which == "break":  # one point drawn or pasted into Breaks: a spot (Fen 261203)
                    got, _el = tin.add_line(p, op, local(f), sid=sid, name=name)
                    if got == "spot":
                        self.log(f"A line with one point in “{self.layer(role).name()}” became a spot elevation")
                    continue
                add(p, op, local(f), sid=sid, name=name)
            for f, (_old_wkb, old_attrs) in c:
                el = by_guid(f[GUID])
                if which == "break" and tin.bezier_of(el) is not None:
                    self.log(
                        f"“{el.Name}” is a curve drawn in Blender and can't be edited here: "
                        "use Convert curves to polylines in the TIN's options first"
                    )
                    continue
                geom = local(f, old_attrs)
                if states.is_base(p, sid):
                    {"break": tin.set_break, "spot": tin.set_spot, "boundary": tin.set_boundary}[which](p, el, geom)
                else:  # copy-on-write: Base keeps the original
                    states.set_override(p, el, sid, vis=False)
                    add(p, op, geom, sid=sid, name=el.Name)
            for g in d:
                self._delete(by_guid(g))
            counts[role] = (len(a), len(c), len(d))
        return counts

    def _apply_section_spot_edits(self) -> dict:
        """0.59.0 (Fen 261213: section lines and spot elevations "no way to edit" in QGIS). Section lines: a line
        reshaped or moved is the section's line (the first part: the ticks at its ends are drawn from it); a new line,
        a new section; its name, facing and depth typed; deleted, gone. Spot elevations: moved, a free spot where it
        was put; a new point, a new spot; its name typed; deleted, gone."""
        from .ridge_core.sectionviews import LEFT, RIGHT

        counts = {}
        a, c, d = _drawn(*self._diff("section_lines"), lambda f: True if self._geom(f) is not None else None)

        def line(f):
            g = self._geom(f)
            first = g.geoms[0] if hasattr(g, "geoms") else g
            return self.project.local_points(np.asarray(first.coords, float)[:, :2])[:, :2]

        for f in a:
            pts = line(f)
            if len(pts) >= 2:
                self.sections.add_section(pts, name=to_python(f["name"]) or None)
        for f, (old_wkb, old_attrs) in c:
            guid = to_python(f[GUID])
            if bytes(f.geometry().asWkb()) != bytes(old_wkb or b""):
                pts = line(f)
                if len(pts) >= 2:
                    self.sections.set_section_line(guid, pts)
            name = to_python(f["name"])
            if name and name != old_attrs.get("name"):
                self.sections.rename_section(guid, name)
            facing = to_python(f["facing"])
            if facing in (LEFT, RIGHT) and facing != old_attrs.get("facing"):
                self.sections.set_section_option(guid, "facing", facing)
            depth = to_python(f["depth"])
            if depth is not None and depth != old_attrs.get("depth"):
                self.sections.set_section_option(guid, "depth", max(float(depth), 0.0))
        for g in d:
            self.sections.remove_section(g)
        counts["section_lines"] = (len(a), len(c), len(d))
        a, c, d = _drawn(*self._diff("spot_elevations"), lambda f: True if self._geom(f) is not None else None)

        def at(f):
            pt = self._geom(f)
            return self.project.local_points(np.array([[pt.x, pt.y, 0.0]]))[0, :2]

        for f in a:
            self.spots.add_spot(at(f), name=to_python(f["name"]) or "")
        for f, (old_wkb, old_attrs) in c:
            guid = to_python(f[GUID])
            if bytes(f.geometry().asWkb()) != bytes(old_wkb or b""):
                self.spots.move_spot(guid, at(f))
            name = to_python(f["name"])
            if name and name != old_attrs.get("name"):
                self.spots.rename_spot(guid, name)
        for g in d:
            self.spots.remove_spot(g)
        counts["spot_elevations"] = (len(a), len(c), len(d))
        if any(any(v) for v in counts.values()):
            self._edits_applied = True  # (the layers drawn again from the IFC)
        return counts

    def _apply_area_inside_edits(self) -> dict:
        """An Area's spots and break lines (0.59.0) edited in its Inside layers: kept above the Area's base (the
        core's areatin.apply_edit). A number typed in "above" sets every point's height above the Area; otherwise
        the geometry's Z is its true height; none (drawn on the plan): on the Area. "relative" switched keeps it
        where it is, now moving with the Area or not."""
        from .ridge_core import areatin, tin

        p, sid = self.project, self.sid
        by_guid = p.model.by_guid
        counts = {}
        for role in [r for r in self.loaded if r.startswith(("inside:", "sides:"))]:
            where, area_guid, which = role.split(":")  # (0.80.0: "sides:", a design's sides)
            try:
                area = by_guid(area_guid)
            except RuntimeError:
                continue
            a, c, d = _drawn(*self._diff(role), lambda f: True if self._geom(f) is not None else None)
            if not (a or c or d):
                continue

            def shown(f, which=which):
                g = self._geom(f)
                xyz = np.asarray(g.coords if which == "break" else [g.coords[0]], float)
                if xyz.shape[1] < 3:
                    xyz = np.column_stack([xyz, np.full(len(xyz), np.nan)])
                return p.local_points(xyz)

            for f in a:
                typed = tin.typed_elevation(to_python(f["above"]))
                areatin.apply_edit(p, area, None, which, shown(f), sid, name=to_python(f["name"]) or which.title(),
                                   typed=None if isinstance(typed, str) else typed, where=where)  # fmt: skip
            for f, (_old_wkb, old_attrs) in c:
                el = by_guid(f[GUID])
                rel = to_python(f["relative"])
                if rel is not None and bool(rel) != areatin.relative(el):
                    areatin.set_relative(p, area, el, bool(rel), sid)
                typed = tin.typed_elevation(to_python(f["above"]))
                before = tin.typed_elevation(old_attrs.get("above"))
                typed = typed if typed is not None and not isinstance(typed, str) and typed != before else None
                areatin.apply_edit(p, area, el, which, shown(f), sid, typed=typed, where=where)
            for g in d:
                self._delete(by_guid(g))
            counts[role] = (len(a), len(c), len(d))
        return counts

    def _delete(self, el):
        """Delete in the active state (see ridge_core.edits.delete)."""
        core_edits.delete(self.project, el, self.sid)
