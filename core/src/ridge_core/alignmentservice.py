"""Alignments' stations, vertices and profiles: the stations list and table, each vertex edited one by one, the
grading profiles, the labels along the line, a wall's profile (stations.py, vertexgrade.py, profiles.py).

The session's part that was `HostSession.AlignmentMixin` (moved in 0.105.7, the outside review of 0.102.0's R5: the
session composed of services); `session.alignments` in both apps.
"""

from __future__ import annotations

import numpy as np

from . import log


class AlignmentService:
    """The Alignments' stations, vertices and profiles, a part of the session (the operations stay on it)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    @property
    def sid(self):
        return self.session.sid

    def station_items(self, guid) -> list:
        from . import panel

        el = self.session._operation(guid)
        return [] if el is None else panel.station_items(self.project, el, self.sid)

    def station_table(self, guid) -> tuple:
        """Every station of an Alignment at once (0.43): panel.station_table."""
        from . import panel

        el = self.session._operation(guid)
        return ([], [], []) if el is None else panel.station_table(self.project, el, self.sid)

    def station_options(self, guid, key):
        from . import panel

        el = self.session._operation(guid)
        return None if el is None else panel.station_options(self.project, el, key, self.sid)

    def grade_at_vertices(self, guid, only_new: bool = False) -> tuple:
        """Every vertex of the Alignment a grade point by slope (0.33.3), or only the vertices with none (0.44): (the
        GlobalId now holding it, said)."""
        from . import vertical

        self.session.ifc_dirty = True
        el, said = vertical.grade_at_vertices(self.project, self.session._operation(guid), self.sid, only_new)
        return self._kept(guid, el), said

    def reverse_alignment(self, guid) -> tuple:
        """Reverse Direction (0.64.0, Fen 261215): the Alignment's start at its other end, nothing on the ground
        moved (ridge_core.reverse). Tried moving its profile's slopes along first, then with them kept as the heights
        they make; if the design would still change, everything is taken back and said. (the GlobalId now holding it,
        said)."""
        from . import reverse

        el = self.session._operation(guid)
        if el is None:
            raise reverse.ReverseError("That Alignment isn't in this iteration")
        self.session.step()  # (what was done before: its own step)
        before = reverse.snapshot(self.project, el, self.sid)
        why = ""
        for heights in (False, True):
            new = reverse.reverse(self.project, el, self.sid, profile_heights=heights)
            why = reverse.differs(self.project, new, self.sid, before)
            if not why:
                self.session.ifc_dirty = True
                said = "Reversed: station 0 is at the other end, nothing moved"
                if heights:
                    said += " (its slopes by station are kept as the heights they make)"
                return self._kept(guid, new), said
            if self.session.history is None or not self.session.step("Reverse direction (taken back)"):
                break
            self.session.history.undo()
            el = self.session._operation(guid)
        raise reverse.ReverseError(f"It can't be reversed without changing it: {why}. Nothing was changed")

    def vertex_stations_warning(self, guid) -> str:
        """What "Stations at every vertex" asks first (0.44), "" when nothing would be undone."""
        from . import grading, vertical

        el = self.session._operation(guid)
        if el is None:
            return ""
        return vertical.vertex_stations_warning(self.project, grading.current_in(self.project, el, self.sid))

    def set_station_labels(self, on: bool) -> None:
        self.session.station_labels_on = bool(on)

    vertex_labels_on = False  # each vertex labelled with its elevation and slopes, in purple (0.33.4; a view setting)

    def set_vertex_labels(self, on: bool) -> None:
        self.vertex_labels_on = bool(on)

    # ---- a Linear's vertices, edited one by one (0.33.4, vertexgrade.py)

    def vertex_items(self, guid) -> list:
        from . import grading, panel

        el = self.session._operation(guid)
        if el is None or grading.kind_of(el) != grading.LINEAR:
            return []
        return panel.vertex_items(self.project, el, self.sid)

    def vertex_options(self, guid, key):
        from . import panel

        el = self.session._operation(guid)
        return None if el is None else panel.vertex_options(self.project, el, key, self.sid)

    def set_vertex_value(self, guid, key, field, value) -> str:
        """A vertex's Elevation or Slope typed; From and To for a straight grade kept for its button. Returns the
        GlobalId now holding the Alignment (an iteration's copy)."""
        from . import vertexgrade

        if field in ("even_from", "even_to"):
            self.session.__dict__.setdefault("_even", {})[field] = int(round(float(value)))
            return guid
        self.session.ifc_dirty = True
        if field in ("v_fillet_by", "v_fillet"):  # (0.39: this corner's own radius)
            from . import grading, stations

            el = self.session._operation(guid)
            if field == "v_fillet_by" and str(value or "") != "own":
                radius = None
            elif field == "v_fillet_by":  # its own, starting from what it has now
                held = stations.corner_radii(el)
                k = int(key) - 1
                radius = held[k] if k < len(held) and held[k] is not None else float(grading.params(el)["Fillet"])
            else:
                radius = float(value)
                if radius < 0:
                    raise ValueError("A radius can't be below 0 (0 is a sharp corner)")
            return self._kept(guid, stations.set_vertex_fillet(self.project, el, self.sid, int(key), radius))
        el = vertexgrade.set_value(self.project, self.session._operation(guid), self.sid, int(key), field, value)
        return self._kept(guid, el)

    def even_grade(self, guid, key) -> tuple:
        """A straight grade from vertex From to vertex To (the picked vertex and the last by default). Returns
        (the GlobalId now holding it, said)."""
        from . import vertexgrade

        el = self.session._operation(guid)
        n = len(vertexgrade.rows(self.project, el, self.sid))
        even = self.session.__dict__.get("_even", {})
        a = int(even.get("even_from") or int(key or 1))
        b = int(even.get("even_to") or n)
        self.session.ifc_dirty = True
        el = vertexgrade.even(self.project, el, self.sid, a, b)
        return self._kept(guid, el), f"One straight grade from V{min(a, b)} to V{max(a, b)}: Refresh to regrade"

    def set_station_value(self, guid, key, field, value) -> str:
        """One field of a station changed under the table. Returns the GlobalId now holding it. 0.42 (Fen
        261209): a height typed sets the station's rule (an elevation: a custom elevation; a slope before: by
        that slope; a slope after: the NEXT station by that slope, each stretch having one slope); a fillet for
        "this station only" is its vertex's own; on a line not in Profile the height rows are locked."""
        from . import grading, panel, stations

        el = self.session._operation(guid)
        wall_fields = ("wall_heights", "wall_top", "wall_foot", "wall_face", "wall_behind_section",
                       "wall_front_section")  # fmt: skip
        if field in wall_fields:  # 0.48: a retaining wall's station (0.59.0: and a Freestanding wall's benches)
            return self._set_wall_station(guid, key, field, value)
        height = ("grade_by", "ground_offset", "elevation", "slope", "slope_after", "curve_by", "curve_length",
                  "curve_k")  # fmt: skip
        if field in height and grading.params(el).get("ZMode") != "profile":
            raise ValueError(panel.PROFILE_NOTE)
        if field == "slope_after":
            lay = stations.layout(self.project, el)
            s = next((t for t in lay.stations if t.key == key), None)
            nxt = panel._next_station(lay, s)
            if nxt is None:
                raise ValueError("There is no station after this one: add one to set the slope after it")
            if (stations.records(el).get(nxt.key, {}).get("grade_by") or "") in ("elevation", "ground"):
                raise ValueError(f"{nxt.ident} has a height of its own: the slope to it is worked out")
            self.set_station_value(guid, nxt.key, "slope", value)
            return self._kept(guid, stations._holder(self.project, self.session._operation(guid), self.sid))
        values = {f.key: v for f, v in panel.station_dialog(self.project, el, key, profile=True, sid=self.sid)}
        values[field] = value
        if field in ("curve_length", "curve_k"):  # the one typed is the one that sets the curve
            values["curve_by"] = "length" if field == "curve_length" else "k"
        if field == "elevation":
            values["grade_by"] = "elevation"
        elif field == "slope":
            values["grade_by"] = "slope"
        elif field == "ground_offset":
            values["grade_by"] = "ground"
        if field in ("st_fillet_by", "st_fillet"):
            return self._set_station_fillet(guid, key, values)
        values.pop("st_fillet_by", None)  # (not what changed: the fillet left as it is)
        return self.edit_station(guid, key, values)

    pending_walls = 0  # 0.48: Retaining wall chosen in the + menu: the next Alignments drawn are walls

    def made_linear(self, el) -> None:
        """An Alignment just drawn: a retaining wall if one was asked for (the + menu's Retaining wall)."""
        from . import grading, states

        if self.pending_walls > 0 and el is not None:
            self.pending_walls -= 1
            grading.edit(self.project, el, self.sid or states.BASE, Role="wall")

    def _set_wall_station(self, guid, key, field, value) -> str:
        """A retaining wall's station (0.48): a top or foot typed sets it here (its rule becomes Top, Foot or both);
        (inherited) lets both go; the face from here on."""
        from . import panel, stations, wallop

        el = self.session._operation(guid)
        if not wallop.is_wall(el):
            raise ValueError("Only a retaining wall's station has a top, foot and face")
        rec = stations.records(el).get(key, {})
        hts = str(rec.get("wall_heights") or "")
        values = {}
        if field == "wall_heights":
            hts = str(value or "")
            if hts in ("top", "both", "foot"):  # (chosen: the gray values become the set ones)
                shown = {f.key: v for f, v in panel.station_dialog(self.project, el, key, profile=True, sid=self.sid)}
                if hts in ("top", "both") and rec.get("wall_top") in ("", None):
                    values["wall_top"] = float(shown["wall_top"])
                if hts in ("foot", "both") and rec.get("wall_foot") in ("", None):
                    values["wall_foot"] = float(shown["wall_foot"])
        elif field in ("wall_top", "wall_foot"):
            values[field] = float(value)
            mine = "top" if field == "wall_top" else "foot"
            hts = mine if hts in ("", mine) else "both"
        elif field in ("wall_behind_section", "wall_front_section"):  # (0.59.0: a Freestanding wall's benches)
            values[field] = str(value or "")
        else:
            values["wall_face"] = str(value or "")
        values["wall_heights"] = hts
        if hts == "":  # (inherited: what was set let go)
            values.update(wall_top="", wall_foot="")
        self.session.ifc_dirty = True
        el = stations.edit(self.project, el, self.sid, key, **values)
        return self._kept(guid, el)

    def _set_station_fillet(self, guid, key, values) -> str:
        """A station's fillet: from here on (on the station), or its own corner only (on its vertex)."""
        from . import stations

        el = self.session._operation(guid)
        by, radius = str(values.get("st_fillet_by") or ""), max(float(values.get("st_fillet") or 0.0), 0.0)
        lay = stations.layout(self.project, el)
        s = next((t for t in lay.stations if t.key == key), None)
        at_vertex = s is not None and s.kind == "vertex" and s.vertex_no and abs(s.offset) < 1e-9
        if by == "only" and not at_vertex:
            raise ValueError("Only a station at a vertex has a corner of its own: choose From here on")
        self.session.ifc_dirty = True
        el = stations.edit(self.project, el, self.sid, key, fillet=radius if by == "from" else "")
        if at_vertex and (by == "only" or stations.vertex_fillet(el, s.vertex_no) is not None):
            el = stations.set_vertex_fillet(self.project, el, self.sid, s.vertex_no, radius if by == "only" else None)
        return self._kept(guid, el)

    # ---- grading profiles (New profile… / Edit profile…, panel.PROFILE_FIELDS)

    def profile_of(self, guid) -> dict:
        """The profile an Area or Alignment uses, as the dialog's values, and how many use it."""
        from . import grading, profiles

        prm = grading.params(self.session._operation(guid))
        prof = profiles.get(self.project, prm["Profile"]) or grading.DEFAULT_PROFILE
        users = grading.profile_users(self.project, prof.name)
        return {"name": prof.name, "base_width": prof.base_width, "cut_run": prof.cut_run,
                "fill_run": prof.fill_run, "users": len(users)}  # fmt: skip

    def save_profile(self, guid, values: dict, new: bool) -> str:
        """Edit the profile guid uses (every operation using it changes), or with new=True make
        a new one from values and give it to guid. Returns the element now holding guid's change."""
        from . import grading, profiles, states

        el = self.session._operation(guid)
        name = str(values.get("name") or "").strip()
        if not name:
            raise ValueError("A profile needs a name")
        old = grading.params(el)["Profile"]
        from dataclasses import replace

        # (0.10.0) a cross-section with named points keeps them, their widths scaled to the base width
        here = profiles.get(self.project, old) or profiles.preset(old, self.project) or profiles.Profile(name)
        prof = replace(here.with_base_width(float(values.get("base_width") or 0.0)), name=name,
                       cut_run=float(values["cut_run"]), fill_run=float(values["fill_run"]))  # fmt: skip
        if prof.cut_run <= 0 or prof.fill_run <= 0:
            raise ValueError("Cut and fill slopes need a run above 0 (1:3 is 3)")
        self.session.ifc_dirty = True
        taken = profiles.get(self.project, name) is not None and (new or name != old)
        if taken:
            raise ValueError(f"There is already a profile called “{name}”: choose it from the Profile list")
        if new:
            profiles.save(self.project, prof)
            return grading.edit(self.project, el, self.sid, Profile=name).GlobalId
        if not states.is_base(self.project, self.sid):
            # an iteration never changes Base: its Areas and Linears get a changed copy of the profile
            if name == old:
                name = profiles.free_name(self.project, f"{old} ({self.session.state_name()})")
            profiles.save(self.project, replace(prof, name=name))
            keep = guid
            for user in grading.profile_users(self.project, old, self.sid):
                done = grading.edit(self.project, user, self.sid, Profile=name)
                keep = done.GlobalId if user.GlobalId == guid else keep
            return keep
        profiles.rename(self.project, old, name)
        profiles.save(self.project, prof)
        self.project.forget("stale")
        return guid

    def station_profile_of(self, guid, key) -> dict:
        """The cross-section a station starts (or, with none, its Alignment's), as the dialog's values."""
        from . import grading, profiles, stations

        rec = stations.records(self.session._operation(guid)).get(key, {})
        name = rec.get("section") or ""
        if not name:
            return self.profile_of(guid)
        prof = profiles.get(self.project, name) or profiles.preset(name, self.project) or grading.DEFAULT_PROFILE
        return {"name": prof.name, "base_width": prof.base_width, "cut_run": prof.cut_run,
                "fill_run": prof.fill_run, "users": len(grading.profile_users(self.project, prof.name))}  # fmt: skip

    def save_station_profile(self, guid, key, values: dict, new: bool) -> str:
        """+ beside a station's Cross-section (Fen 261125): a new cross-section, chosen for the
        station; the pencil: its cross-section changed (everything using it changes). Returns the
        GlobalId now holding the Alignment."""
        from dataclasses import replace

        from . import profiles

        name = str(values.get("name") or "").strip()
        if not name:
            raise ValueError("A cross-section needs a name")
        cur = self.station_profile_of(guid, key)
        here = (profiles.get(self.project, cur["name"]) or profiles.preset(cur["name"], self.project)
                or profiles.Profile(name))  # fmt: skip
        prof = replace(here.with_base_width(float(values.get("base_width") or 0.0)), name=name,
                       cut_run=float(values["cut_run"]), fill_run=float(values["fill_run"]))  # fmt: skip
        if prof.cut_run <= 0 or prof.fill_run <= 0:
            raise ValueError("Cut and fill slopes need a run above 0 (1:3 is 3)")
        if profiles.get(self.project, name) is not None and (new or name != cur["name"]):
            raise ValueError(f"There is already a cross-section called “{name}”: choose it from the list")
        self.session.ifc_dirty = True
        if not new:
            profiles.rename(self.project, cur["name"], name)
        profiles.save(self.project, prof)
        self.project.forget("stale")
        return self.set_station_value(guid, key, "section", name)

    # ---- stations along a Linear (0.10.0; panel.STATION_FIELDS, stations.py)

    def station_dialog(self, guid, key=None) -> list:
        """[(Field, value)] for Add station… (key None) or Edit… (a station's key)."""
        from . import panel

        return panel.station_dialog(self.project, self.session._operation(guid), key)

    def _station_values(self, values: dict) -> dict:
        kind = str(values.get("kind") or "number")
        out = {"kind": kind, "name": str(values.get("name") or "").strip()}
        if kind == "vertex":
            out.update(vertex=str(values.get("vertex") or ""), offset=float(values.get("offset") or 0.0))
        else:
            out["station"] = float(values.get("station") or 0.0)
        if "section" in values:  # its cross-section (part B); a preset chosen is stored from now on
            from . import profiles

            name = str(values.get("section") or "")
            if name and profiles.get(self.project, name) is None and profiles.preset(name, self.project) is not None:
                profiles.ensure(self.project, profiles.preset(name, self.project))
            out["section"] = name
        if "st_fillet_by" in values:  # the corners' radius from here on (0.39); "" takes it away
            radius = max(float(values.get("st_fillet") or 0.0), 0.0)
            out["fillet"] = radius if values["st_fillet_by"] == "from" else ""
        if "grade_by" in values:  # its height in the Alignment's profile (Heights: Profile)
            by = str(values.get("grade_by") or "")
            curve_by = str(values.get("curve_by") or "")  # ("": none, a sharp change: 0.42)
            curve = values.get("curve_length" if curve_by == "length" else "curve_k") if curve_by else 0.0
            out.update(grade_by=by, curve_by=curve_by or "length", curve=float(curve or 0.0),
                       slope=float(values.get("slope") or 0.0),
                       ground_offset=float(values.get("ground_offset") or 0.0),
                       elevation=float(values.get("elevation") or 0.0) - self.project.origin[2])  # fmt: skip
        return out

    def _kept(self, guid, el) -> str:
        if el.GlobalId != guid and guid in self.session.rails.rail_preview_pick:  # an iteration's own copy: previewed
            self.session.rails._rail_pick = (self.session.rails.rail_preview_pick - {guid}) | {el.GlobalId}
        return el.GlobalId

    def add_station(self, guid, values: dict) -> str:
        """A new station on an Alignment. Returns the GlobalId now holding it (an iteration's copy)."""
        from . import stations

        v = self._station_values(values)
        self.session.ifc_dirty = True
        el, key = stations.add(self.project, self.session._operation(guid), self.sid, **v)
        self.session.station_pick = key  # the new station picked: its options shown
        return self._kept(guid, el)

    def edit_station(self, guid, key, values: dict) -> str:
        from . import stations

        v = self._station_values(values)
        if v["kind"] == "vertex":
            v["station"] = None
        self.session.ifc_dirty = True
        return self._kept(guid, stations.edit(self.project, self.session._operation(guid), self.sid, key, **v))

    def remove_station(self, guid, key) -> str:
        from . import stations

        self.session.ifc_dirty = True
        return self._kept(guid, stations.remove(self.project, self.session._operation(guid), self.sid, key))

    def add_station_at(self, guid, xy_local, snap: float) -> tuple:
        """A station where the user clicked (local x, y): tied to a vertex within snap, otherwise at
        the station number there. Returns (GlobalId holding it, what was added, in words)."""
        from . import stations

        el = self.session._operation(guid)
        v = stations.at_point(self.project, el, xy_local, snap)
        new = self.add_station(guid, v)
        what = (f"Station added at vertex {v['vertex']}" if v["kind"] == "vertex"
                else f"Station added at {stations.text(self.project, v['station'])}")  # fmt: skip
        return new, what

    pending_lines = {}  # {GlobalId: (n, 3) local points} of lines being edited, not yet applied (0.44): the stations
    # follow them before Refresh, as the rail preview does; each app sets it where it gathers them

    def station_marks(self, guids=None, heights=False, sid=None) -> list:
        """What both apps draw along each Alignment shown in this state (local coordinates): its ticks
        (every 25 ft, labeled every 100 ft) and its stations, with their labels (stations.label_places).
        [{"guid", "tag", "half", "ticks": [(station, xy, dir, major)], "stations": [Station],
        "layout"}]; with heights, also "tick_z" and "station_z" (the line's height as drawn)."""
        from . import armature, grading, stations

        sid = self.session.sid if sid is None else sid
        out = []
        tick, label = stations.spacing(self.project)
        for el in grading.elements(self.project, grading.LINEAR, sid=sid):
            if guids is not None and el.GlobalId not in guids:
                continue
            try:
                lay = stations.layout(self.project, el, (self.pending_lines or {}).get(el.GlobalId))
            except Exception as e:  # never silently: logged, the other Linears still drawn
                log.caught(e, f"station_marks {el.GlobalId}")
                continue
            if len(lay.line) < 2:
                continue
            from . import panel

            try:  # with Heights: Profile, each station's grade point (its label says it)
                panel._with_profile(self.project, el, lay, sid)
            except Exception as e:  # never silently: logged, drawn without it
                log.caught(e, f"station_marks profile {el.GlobalId}")
            ticks = lay.ticks(tick, label)
            mark = {"guid": el.GlobalId, "tag": lay.tag, "half": lay.half, "ticks": ticks,
                    "stations": lay.stations, "layout": lay,
                    "labels": stations.label_places(self.project, lay, ticks, lay.half,
                                                    vertices=self._vertex_rows(el)),
                    "station_span": self._station_spans(el, lay)}  # fmt: skip
            # 0.43.1 (Fen 261210: hover and the "?" anywhere along a station's line): each station label its line's
            # two ends (local x, y), as drawn
            ends = {}
            for st, (left, right) in zip([x for x in lay.stations if x.xy is not None], mark["station_span"]):
                xy, u = lay.at(st.distance)
                n = np.array([-u[1], u[0]], float)
                ends[st.key] = (tuple(np.asarray(xy) + n * left), tuple(np.asarray(xy) - n * right))
            for q in mark["labels"]:
                if q.get("station") in ends:
                    q["ends"] = ends[q["station"]]
            if lay.profile is not None:  # the designed line in 3D (the profile view draws it)
                arm = armature.Armature(np.column_stack([lay.line, np.zeros(len(lay.line))]), False,
                                        armature.LineSettings())  # fmt: skip
                arm.follow(lay.profile)
                mark["profile_line"] = arm.points
            # 0.44 (Fen 261210: "the main alignment … a dark black line … and the functional alignment (ie. after
            # fillet, etc) a dotted black line"): the line as graded, its corners rounded, at its heights, every
            # Alignment (the line being edited too); both apps draw it dotted over the line as drawn
            prm = grading.params(el)
            pend = (self.pending_lines or {}).get(el.GlobalId)
            drawn = (np.asarray(pend, float) if pend is not None
                     else grading.display_points(self.project, [el], sid)[el.GlobalId])  # fmt: skip
            if pend is not None:
                prm = dict(prm, points=drawn)
            arm = armature.Armature(drawn, False, stations.line_settings(el, prm))  # (0.39: corners' own)
            if lay.profile is not None:  # the profile's own heights (curves included)
                arm.follow(lay.profile)
            mark["effective_line"] = arm.points
            if heights:
                xy = [t[1] for t in mark["ticks"]]
                mark["tick_z"] = arm.heights_along(np.asarray(xy, float)) if xy else np.zeros(0)
                at = [s.xy for s in lay.stations if s.xy is not None]
                mark["station_z"] = arm.heights_along(np.asarray(at, float)) if at else np.zeros(0)
                at = [q["xy"] for q in mark["labels"]]
                mark["label_z"] = arm.heights_along(np.asarray(at, float)) if at else np.zeros(0)
            out.append(mark)
        return out

    def wall_profile(self, guid) -> dict:
        """A retaining wall's profile (0.59.0): {"Top of Wall" | "Bottom of Wall" | "Footing": [(n, 3) true heights,
        map-free local x, y, one array per stretch]}: wallop.profile_lines, split where there is no wall."""
        from . import wallop

        el = self.session._operation(guid)
        if not wallop.is_wall(el):
            raise ValueError("A profile of Top of Wall and Bottom of Wall is a retaining wall's")
        got = wallop.profile_lines(self.project, el, self.sid)
        oz = self.project.origin[2]
        out = {}
        for name in ("Top of Wall", "Bottom of Wall", "Footing"):
            z = np.asarray(got[name], float)
            ok = np.isfinite(z)
            parts = np.split(np.arange(len(z)), np.flatnonzero(np.diff(ok.astype(int))) + 1)
            out[name] = [np.column_stack([got["line"][b], z[b] + oz]) for b in parts if len(b) >= 2 and ok[b[0]]]
        return out

    def _design_for(self, guid, where):
        """The operation guid names, checked to take spots and break lines there (0.80.0: inside an Area, or on the
        sides of an Area or an Alignment)."""
        from . import areatin

        el = self.session._operation(guid)
        if where == areatin.SIDES:
            if not areatin.is_design(el):
                raise ValueError("Spots and break lines on the sides go on an Area or an Alignment")
        elif not areatin.is_area(el):
            raise ValueError("Spots and break lines inside go in an Area")
        return el

    def vertex_labels(self, guid) -> list:
        """An Area's or an Alignment's vertices, each its number and its height as graded (0.58.0, Fen 261213: "If
        station labels is on an an area, or alignment, is selected that doesnt have stations, there should be vertex
        labels with the Vertex number and elevation"): [{"text": "V1  1,044.50", "xy": (x, y), "z": local height}].
        None for an Alignment that has stations (its station labels say it) or anything else."""
        from . import grading, phases, regrade, stations

        try:
            el = self.session._operation(guid)
        except Exception:  # (not an operation of this state)
            return []
        kind = grading.kind_of(el)
        if kind not in (grading.AREA, grading.LINEAR):
            return []
        if kind == grading.LINEAR and stations.records(el):
            return []
        from . import wallop

        if wallop.is_wall(el):
            return self._wall_vertex_labels(el)
        try:
            pts = np.asarray(grading.params(el)["points"], float)[:, :2]
            if kind == grading.AREA and len(pts) > 2 and np.allclose(pts[0], pts[-1]):
                pts = pts[:-1]  # (a closed outline's last point is its first)
            start = regrade.StartingTerrain(self.project, phases.phase_of_state(self.project, self.sid)).cell_ground()
            z = np.asarray(grading.Design(self.project, el, start, sid=self.sid).base_z(pts), float)
        except Exception as e:  # (said in the log; no labels)
            log.caught(e, f"vertex labels of {getattr(el, 'Name', guid)}")
            return []
        oz = self.project.origin[2]
        return [{"text": f"V{i + 1}  {zi + oz:,.2f}" if np.isfinite(zi) else f"V{i + 1}", "xy": (float(x), float(y)),
                 "z": float(zi) if np.isfinite(zi) else None}
                for i, ((x, y), zi) in enumerate(zip(pts, z))]  # fmt: skip

    def _wall_vertex_labels(self, el) -> list:
        """A retaining wall's vertices, each its Top of Wall and Bottom of Wall as built (0.61.0, Fen 261214: "Re wall
        labels, see screenshot, this is what I see": "V1 1,046.32", the height of the line, not the wall's): the
        wall's own profile (wallop.profile_lines) at the point of it nearest each vertex; "z" its top."""
        from . import grading, wallop

        try:
            pts = np.asarray(grading.params(el)["points"], float)[:, :2]
            got = wallop.profile_lines(self.project, el, self.sid)
        except Exception as e:  # (said in the log; no labels)
            log.caught(e, f"wall labels of {getattr(el, 'Name', el.GlobalId)}")
            return []
        line = np.asarray(got["line"], float)
        top, bottom = np.asarray(got["Top of Wall"], float), np.asarray(got["Bottom of Wall"], float)
        oz = self.project.origin[2]
        out = []
        for i, (x, y) in enumerate(pts):
            k = int(np.argmin(np.hypot(*(line - (x, y)).T))) if len(line) else -1
            tz, bz = (top[k], bottom[k]) if k >= 0 else (np.nan, np.nan)
            if np.isfinite(tz) and np.isfinite(bz):
                text = f"V{i + 1}  Top of Wall {tz + oz:,.2f} / Bottom of Wall {bz + oz:,.2f}"
            else:
                text = f"V{i + 1}  no wall here"
            out.append({"text": text, "xy": (float(x), float(y)), "z": float(tz) if np.isfinite(tz) else None})
        return out

    def _vertex_rows(self, el):
        """Each vertex's height and slopes for its label, with Vertex Labels on (0.33.4); else None."""
        if not self.vertex_labels_on:
            return None
        from . import vertexgrade

        try:
            return vertexgrade.rows(self.project, el, self.sid)
        except Exception as e:  # never silently: the short labels instead
            log.caught(e, f"vertex labels {el.GlobalId}")
            return None

    def _station_spans(self, el, lay) -> list:
        """How far each placed station's line reaches either side of the Alignment, (left, right) along its normal.
        0.43.1 (Fen 261210: "make the station blue lines just a fixed width, say the width of the base, and across
        the base (ie. if its left aligned the blue line would always go from base rail to base rail"): the base's
        width, rail to rail: half each side of a center line; from an edge line all to the other side. (Before:
        out to the rail preview's edges, Fen 261125, which ran far out on a wide daylight.)"""
        from . import grading

        placed = [st for st in lay.stations if st.xy is not None]
        width = 2.0 * float(lay.half)
        side = (grading.params(el).get("BaseLine") or "centre") if el is not None else "centre"
        if side == "left":  # (the base lies to the right of a line drawn along its left edge)
            span = (0.0, width)
        elif side == "right":
            span = (width, 0.0)
        else:
            span = (width / 2.0, width / 2.0)
        return [span] * len(placed)
