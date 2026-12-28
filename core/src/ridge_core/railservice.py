"""The rail preview and the Limit of Grading: the graded lines of the selected or every operation, rough or precise,
worked out for display and never stored, and where the grading reaches (rails.py, regrade.py).

The session's part that was `HostSession.RailMixin` (moved in 0.105.8, the outside review of 0.102.0's R5: the
session composed of services); `session.rails` in both apps.
"""

from __future__ import annotations

import numpy as np

from . import log


class RailService:
    """The rail preview's and the Limit of Grading's part of the session: the switches outlive a project; what was
    worked out for it is let go with it (HostSession.drop_caches)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    @property
    def sid(self):
        return self.session.sid

    RAIL_MODES = ("off", "rough", "precise")
    rail_preview_mode = "off"  # Fen 0.9.0: one Rail Preview toggle, always precise; 0.70.0: off until turned on
    ROUGH_CAP_FT = 50.0

    @property
    def rail_preview_on(self) -> bool:
        return self.rail_preview_mode != "off"

    RAIL_SCOPES = (("selected", "The selected operations"), ("all", "Every operation shown"))
    rail_preview_scope = "selected"  # 0.34 (Fen 261207: "Option to turn just selected or all rails previews on")

    @property
    def rail_preview_pick(self) -> set:
        """The operations previewed: those selected in the list (both apps set this), or with Rail preview: Every
        operation shown (0.34), every Area and Alignment shown in the list."""
        if not hasattr(self, "_rail_pick"):
            self._rail_pick = set()
        if self.rail_preview_scope == "all" and self.project is not None:
            from . import grading

            return {e.GlobalId for e in grading.elements(self.project, sid=self.sid)
                    if not self.session.item_hidden("operations", e.GlobalId)}  # fmt: skip
        return self._rail_pick

    def set_rail_preview_scope(self, scope) -> None:
        if scope not in dict(self.RAIL_SCOPES):
            raise ValueError(f"rail preview scope {scope!r}")
        self.rail_preview_scope = scope

    def set_rail_preview(self, mode=None, pick=None) -> None:
        """Change the mode ("off", "rough", "precise") and/or the operations previewed."""
        if mode is not None:
            if mode not in self.RAIL_MODES:
                raise ValueError(f"rail preview mode {mode!r}")
            self.rail_preview_mode = mode
        if pick is not None:
            self._rail_pick = set(pick)

    def _rail_ground(self):
        """(signature, ground, DEM cell) of the phase's starting terrain, kept while it is the same."""
        from . import phases, regrade

        p = self.project
        start = regrade.StartingTerrain(p, phases.phase_of_state(p, self.sid))
        sig = (id(p.model), start.signature())
        kept = getattr(self, "_rail_ground_kept", None)
        if kept is None or kept[0] != sig:
            cell = float(np.sqrt(regrade.StartingTerrain(p).cell_area()))
            kept = (sig, start.cell_ground(), cell)
            self._rail_ground_kept = kept
        return kept

    def rail_preview_key(self, guids=None, edited=None, mode=None) -> tuple:
        """What the preview would show depends on (cheap): an app redraws only when this changed
        (0.9.0: Blender redrew it on every update Bonsai made, and it took seconds each time)."""
        from . import grading, kinds

        mode = mode or self.rail_preview_mode
        if mode == "off" or self.project is None:
            return (mode, self.grading_limit_on, self._limit_tiles())
        pick = self.rail_preview_pick if guids is None else set(guids)
        out = [mode, self.sid]
        from . import operations

        for el in grading.elements(self.project, sid=self.sid):
            if el.GlobalId not in pick or not operations.enabled(self.project, el, self.sid):
                continue  # (0.33.4, Fen 261207: an operation switched off isn't previewed)
            e = (edited or {}).get(el.GlobalId)
            from . import vehicles

            out.append(
                (
                    el.GlobalId,
                    repr(kinds.operation(el).signature(self.project, el, self.sid)),
                    None if e is None else np.round(np.asarray(e, float), 3).tobytes(),
                    vehicles.signature(self.project, el),
                )
            )  # fmt: skip  (0.105.29: its vehicle's path with it)
        if (
            self.session.soils.soil_crossings
        ):  # (0.27: its marks where rails pass a horizon, the soils as they are now)
            out.append(("soils", self.session.soils._soil_serial()))
        out.append(("limit", self.grading_limit_on, self._limit_tiles()))  # (0.60.2: its own switch; the terrain)
        return tuple(out)

    def rail_preview(self, guids=None, edited=None, mode=None) -> dict:
        """{GlobalId: {"tag": "A1", "lines": {rail: [(n, 3) local polylines]}, "note": "", "mode": …}}
        for the previewed operations (the selected ones, or guids), worked out on the phase's
        starting terrain without regrading (ridge_core.rails). edited: {GlobalId: (n, 3) local
        points} of lines being edited and not yet in the IFC. Each operation is worked out again
        only when it changed (its settings, its line, the terrain under it, the mode). One that
        can't be worked out says why in its note."""
        from . import grading, kinds, rails

        mode = mode or self.rail_preview_mode
        if mode == "off":  # (0.60.2: the overall limit of grading has a switch of its own)
            lines = self.grading_limit() if self.grading_limit_on and self.project is not None else []
            if not lines:
                return {}
            return {rails.OVERALL: {"tag": "All", "lines": {"OverallLimit": lines}, "note": "", "mode": mode}}
        p = self.project
        pick = self.rail_preview_pick if guids is None else set(guids)
        gsig, ground, cell = self._rail_ground()
        cache = getattr(self, "_rail_cache", None)
        if cache is None or cache.get("_ground") != gsig:
            cache = self._rail_cache = {"_ground": gsig}
        cap = self.ROUGH_CAP_FT * 0.3048 / p.length_unit.metres if mode == "rough" else None
        out = {}
        from . import operations

        for el in grading.elements(p, sid=self.sid):
            if el.GlobalId not in pick or not operations.enabled(p, el, self.sid):
                continue  # (0.33.4, Fen 261207: "if an item is off, the rail preview also be off")
            e = (edited or {}).get(el.GlobalId)
            from . import vehicles

            key = (mode, repr(kinds.operation(el).signature(p, el, self.sid)), vehicles.signature(p, el),
                   None if e is None else np.round(np.asarray(e, float), 3).tobytes(),
                   self.session.soils._soil_serial() if self.session.soils.soil_crossings else None)  # fmt: skip
            hit = cache.get(el.GlobalId)
            if hit is not None and hit[0] == key:
                out[el.GlobalId] = hit[1]
                continue
            item = {"tag": grading.tag_of(el), "lines": {}, "note": "", "mode": mode}
            from . import wallop

            if wallop.is_wall(el):  # (0.45) a retaining wall: its line; 0.55: its faces and how far it grades
                item["lines"] = {"Armature": [np.asarray(grading.params(el)["points"], float)]}
                try:
                    item["lines"].update(wallop.Shape(p, el, self.sid, ground).preview())
                except Exception as ex:  # said beside it, never silently missing
                    item["note"] = str(ex)
                    log.caught(ex, f"rail preview of the wall {el.GlobalId}")
                cache[el.GlobalId] = (key, item)
                out[el.GlobalId] = item
                continue
            try:
                design = grading.Design(p, el, ground, e)
                prm = grading.params(el)
                r = rails.Rails.of(design, ground, max(cell, 0.5), grading._rail(prm, "TopOfSlope"),
                                   rough=mode == "rough", cap=cap, corners=prm.get("Corners", "round"))  # fmt: skip
                item["lines"] = r.lines()
                self.session._rail_soil(item, ground, r)
                if vehicles.of(el):  # (0.105.29: the ground its vehicle sweeps, against its travelled way)
                    try:
                        item.update(vehicle_lines(p, el, r))
                    except Exception as ex:  # never in the way of the rails: said
                        item["vehicle"] = f"The vehicle's path could not be worked out ({ex})"
                        log.caught(ex, f"the vehicle's path along {el.GlobalId}")
            except Exception as ex:  # said beside it, never silently missing
                item["note"] = str(ex)
                log.caught(ex, f"rail preview {el.GlobalId}")
            cache[el.GlobalId] = (key, item)
            out[el.GlobalId] = item
        if self.grading_limit_on:
            # 0.45 (Fen 261210): the overall limit of grading. 0.60.2 (Fen 261214: "would love to have the TIN in the
            # limit of grading"): where the ground changed, whatever changed it (grading_limit)
            lines = self.grading_limit()
            if lines:
                out[rails.OVERALL] = {"tag": "All", "lines": {"OverallLimit": lines}, "note": "", "mode": mode}
        return out

    grading_limit_on = False  # (0.60.2) Terrain Operations' Limit of Grading switch (0.70.0: off until turned on)

    def _limit_tiles(self) -> tuple:
        """What the limit of grading is worked out from, cheaply: the two terrains' tiles (a Refresh changes them)."""
        from . import newcontours

        if self.project is None or not self.grading_limit_on:
            return ()
        try:
            start, end = self.session.contours.new_contours_terrains()
            return tuple(sorted((k, e.id()) for w in (start, end)
                                for k, e in newcontours.view_of(self.project, self.sid, w).items()))  # fmt: skip
        except Exception as ex:  # never in the way
            log.caught(ex, "the limit of grading's terrain")
            return ()

    _limit_memo = None
    _designed_memo = None

    def designed_ground(self, sid=None):
        """Where this phase designed the ground (newcontours.designed_ground), remembered while its tiles are
        unchanged: the contours' natural ground is smoothed outside it (0.70.0). None: everything natural."""
        from . import newcontours, phases

        if self.project is None:
            return None
        try:
            sid = self.sid if sid is None else sid
            pid = phases.phase_of_state(self.project, sid)
            views = [newcontours.view_of(self.project, sid, w) for w in (f"start:{pid}", pid)]
            key = (sid, pid, *sorted((k, e.id()) for v in views for k, e in v.items()))
            memo = self._designed_memo
            if isinstance(memo, tuple) and memo[0] == key:
                return memo[1]
            region = newcontours.designed_ground(self.project, sid, self.session.compare_grid())
            self._designed_memo = (key, region)
            return region
        except Exception as ex:  # said; then every contour is drawn as traced
            log.caught(ex, "where the ground was designed (contours)")
            return None

    def set_grading_limit(self, on: bool) -> None:
        self.grading_limit_on = bool(on)

    def grading_limit(self) -> list:
        """The overall limit of grading: the outline of where this phase's ground differs from the terrain it is
        compared with (the New Contours' From, by default Existing's ending) by more than New Contours' variance,
        so a TIN, a wall, an Area or an Alignment all count (0.60.2, Fen 261214; the merged daylight lines of the
        Areas and Alignments until then, rails.overall_limit). [(n, 3) closed rings, local, on the ground]; worked
        out again only when a tile changed."""
        from . import newcontours
        from .sampling import GradeSampler

        if self.project is None:
            return []
        try:
            start, end = self.session.contours.new_contours_terrains()
            unit = 0.01 if self.project.length_unit.is_metric else 0.0254
            variance = self.session.contours.new_contours_variance * unit / self.project.length_unit.metres
            a = newcontours.view_of(self.project, self.sid, start)
            b = newcontours.view_of(self.project, self.sid, end)
            key = (self.sid, start, end, variance, tuple(sorted((k, e.id()) for k, e in a.items())),
                   tuple(sorted((k, e.id()) for k, e in b.items())))  # fmt: skip
            memo = self._limit_memo if isinstance(self._limit_memo, dict) else {}
            if key in memo:  # (0.63.0: each phase's kept, so switching back finds its own)
                return memo[key]
            region = newcontours.changed_region(
                self.project, self.sid, start, end, self.session.compare_grid(), variance
            )
            # each TIN's drawn boundary whole, where it is on in this state (Fen 261214: "would love to have the TIN
            # in the limit of grading": a TIN that leaves part of its ground as it was still grades all of it)
            from . import operations, tin

            bounds = [tin.boundary_polygon(e) for op in operations.operations(self.project, self.sid)
                      if op.ObjectType == "Ridge TIN" and operations.enabled(self.project, op, self.sid)
                      for e in tin.input_elements(self.project, op, self.sid)
                      if tin.role(e) == "boundary" and not tin.is_automatic(e)]  # fmt: skip
            bounds = [b for b in bounds if b is not None and not b.is_empty]
            if bounds:
                import shapely

                region = shapely.union_all([*([region] if region is not None else []), *bounds])
            rings = []
            if region is not None:
                grade = GradeSampler(self.project, self.sid)
                for part in _shapely_parts(region):
                    xy = np.asarray(part.exterior.coords, float)[:, :2]
                    z = np.asarray(grade.sample(xy), float)
                    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
                    rings.append(np.column_stack([xy, z]))
            if len(memo) >= 4:
                memo.pop(next(iter(memo)))
            memo[key] = rings
            self._limit_memo = memo
            return rings
        except Exception as ex:  # said, never silently missing
            log.caught(ex, "the overall limit of grading")
            return []


def vehicle_lines(project, el, r) -> dict:
    """An Alignment's vehicle driven along its graded line (0.105.29): {"lines": the rails' own and "VehiclePath"
    (the edge of the ground its body covers) and "VehicleOver" (where that is off the travelled way: the base's
    edge), at the line's own heights; "vehicle": what it found, in a line}."""
    import shapely

    from . import stations, vehicles

    v = vehicles.get(project, vehicles.of(el))
    if v is None:
        return {"vehicle": "Its vehicle is no longer in Lib › Vehicles"}
    arm = np.asarray(r.armature, float)
    if r.closed or len(arm) < 2:
        return {"vehicle": f"{v['name']}: a vehicle is driven along an open line (this one is closed)"}
    edge = np.asarray(r.base_edge, float)
    base = shapely.make_valid(shapely.Polygon(edge[:, :2])) if len(edge) >= 3 else None
    ft = 0.3048 / project.length_unit.metres
    got = vehicles.sweep(arm[:, :2], v, vehicles.STEP_FT * ft, base)
    tree = shapely.STRtree(shapely.points(arm[:, :2]))

    def rings(geom):
        out = []
        for g in shapely.get_parts(geom) if geom is not None else ():
            if g.geom_type != "Polygon":
                continue
            xy = np.asarray(g.exterior.coords, float)
            z = arm[tree.nearest(shapely.points(xy)), 2]
            out.append(np.column_stack([xy, z]))
        return out

    lines = dict(r.lines())
    path = rings(got["swept"])
    if path:
        lines["VehiclePath"] = path
    over = rings(got["over"])
    if over:
        lines["VehicleOver"] = over
    length = float(np.hypot(*np.diff(arm[:, :2], axis=0).T).sum())
    return {"lines": lines, "vehicle": vehicles.said(project, v, got, stations.start_station(el), dead_end=length)}


def _shapely_parts(geom) -> list:
    from .hostsession import shapely_parts

    return shapely_parts(geom)
