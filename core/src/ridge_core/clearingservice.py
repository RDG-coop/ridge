"""Clearings: the areas whose plants are taken out in a phase, and Solar Clearing's trees cut for the sun
(clearing.py, solarclearing.py).

The session's part that was `HostSession.ClearingMixin` (moved in 0.105.5, the outside review of 0.102.0's R5: the
session composed of services); `session.clearings` in both apps.
"""

from __future__ import annotations

from . import phases

# (0.105.40) a solar clearing's Secondary sun: its settings' names
SECONDARY_KEYS = ("SecFromMonth", "SecToMonth", "SecSunBy", "SecSunHours", "SecFromHour", "SecToHour")


class ClearingService:
    """Clearings's part of the session."""

    def __init__(self, session):
        self.session = session
        self.clearings_pending = False  # (0.105.15: a clearing changed; Refresh draws what it clears)
        self.copied = {}  # (0.105.17) a clearing's id -> its copy's, where a change in an iteration made one

    @property
    def project(self):
        return self.session.project

    def _own(self, guid):
        """The clearing a change is made to, in the design state shown (0.105.17): a copy of its own there when it
        came from the state this one grew from (`clearing.own`)."""
        from . import clearing

        el = clearing.own(self.project, self.project.model.by_guid(guid), self.session.sid)
        if el.GlobalId != guid:  # (its copy here: its row's eye with it, and where its row went, for the apps)
            self.copied[guid] = el.GlobalId
            if self.session.item_hidden("clearing", guid):
                self.session.set_item_hidden("clearing", el.GlobalId, True)
        return el

    def now(self, guid):
        """The id a clearing's row has now: its copy's in this design state when a change here made one (0.105.17),
        so each app keeps the same row picked."""
        seen = set()
        while guid in self.copied and guid not in seen:
            seen.add(guid)
            guid = self.copied[guid]
        return guid

    def shown(self, el, pid=None) -> bool:
        """Whether a clearing's own drawings are shown (its row's eye; 0.105.17, Fen 261222: "their eye on and off
        independently"): its outline, limits, banana, crowns and hours-of-sun map. What it clears is its switch's."""
        return not self.session.item_hidden("clearing", el.GlobalId) and self.in_phase(el, pid=pid)

    def in_phase(self, el, pid=None) -> bool:
        """Whether a clearing is of the phase shown or of one that phase builds on (0.105.37, Fen 261223: "I have
        a clearing thats in the proposed phase, but when Im viewing existing, I still see it"): one of a later
        phase is not drawn (its outline, limits, banana, crowns, hours-of-sun map), as it clears nothing yet. It
        stays in the list, where its phase is set. One with no phase is every phase's."""
        from . import clearing, phases

        cpid = clearing.phase_of(el)
        if not cpid or self.project is None:
            return True
        try:
            target = self.session.phase_id() if pid is None else pid
            return cpid in phases.start_chain(self.project, target)
        except Exception as e:  # noqa: BLE001 (a phase that can't be read: drawn, and said)
            from . import log

            log.caught(e, "whether a clearing is of the phase shown")
            return True

    def move_clearing(self, guid, step: int) -> bool:
        """Up (-1) or down (+1) in this state's list: the order they clear in (a solar one is worked out against
        what those above it cut)."""
        from . import clearing

        self._hold()
        done = clearing.move(self.project, self.project.model.by_guid(guid), step, self.session.sid)
        if done:
            self.session.ifc_dirty = True
            self.clearings_pending = True
        return done

    def _hold(self) -> None:
        """Before a clearing changes: what the clearings clear held as it is, until Refresh (0.105.15)."""
        from . import clearing, pointclouds

        pointclouds.set_off(self.project, self.session.clouds_off())  # (0.105.25: what is not shown is not held)
        clearing.hold(self.project)

    # ---- Clearing (0.31, Fen 261205)

    def clearing_items(self) -> list:
        from . import panel

        return panel.clearing_items(self.project)

    def clearing_options(self, guid):
        from . import panel

        if not guid:
            return None
        v = panel.clearing_options(self.project, guid)
        from . import clearing

        try:  # (0.105.37: why nothing of it is drawn, when its phase comes after the one shown)
            if not self.in_phase(self.project.model.by_guid(guid)):
                v.lines.insert(0, f"Not drawn in {self.session.phase_name()}: it is of a later phase. Show its "
                                  "phase to see it")  # fmt: skip
        except Exception as e:  # noqa: BLE001 (the line alone is lost: said)
            from . import log

            log.caught(e, "saying a clearing is of a later phase")

        el = self.project.model.by_guid(guid)
        if clearing.kind_of(el) == clearing.KIND_SOLAR:  # (0.105.23: the map's legend and numbers, in its caret)
            hours = next((m["hours"] for e, m in self.sun_maps() if e.GlobalId == guid), None)
            notes = panel.sun_map_notes(clearing.hours_wanted(el), hours)
            at = max(k for k, (f, _v) in enumerate(v.fields) if f.group == panel.SUN_MAP_GROUP) + 1
            v.fields[at:at] = notes
        said = (getattr(self.session.habitat, "_habitat_effects", None) or {}).get((guid, self.session.sid))
        if said:  # (0.47: worked out when asked, with its button)
            v.lines += said
        if clearing.placed(el) == "faces" and clearing.on_building(el):  # (0.105.30: it follows its building)
            note = self.face_notes.get(guid) or clearing.follow_faces(self.project, el, self.session.sid)[1]
            v.lines.insert(0, note or "Follows its building: moved or reshaped, it goes with those faces at Refresh")
        return v

    def add_clearing(self, poly, name="") -> str:
        """A new clearing over poly (shapely Polygon, local), in this state's phase."""
        self._hold()
        from . import clearing

        el = clearing.add(
            self.project, poly, name, phases.phase_of_state(self.project, self.session.sid), sid=self.session.sid
        )  # (0.105.17: in the design state shown)
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return el.GlobalId

    # ---- Over hardscape (0.105.28, experimental)

    def add_over_hardscape(self) -> list:
        """+ › Over hardscape: a clearing for each hardscape of the design state shown that has none yet, its
        outline the hardscape's and 5 ft more (its Buffer), kept to it at every Refresh. Returns the new ids."""
        from . import clearing, hardscape, log, states

        p, sid = self.project, self.session.sid
        have = {clearing.follows(el) for el in clearing.all_clearings(p) if states.visible(p, el, sid)}
        made = []
        for h in hardscape.elements(p, sid):
            if h.GlobalId in have:
                continue
            try:
                shape = hardscape.footprint(p, h, sid)
            except hardscape.HardscapeError as e:
                log.note(f"Over hardscape: {h.Name} is left out ({e})")
                continue
            if shape is None or shape.is_empty:
                continue
            ft = 0.3048 / p.length_unit.metres
            out = shape.buffer(clearing.FOLLOW_BUFFER_FT * ft, join_style="mitre", mitre_limit=2.0)
            if out.geom_type != "Polygon":
                out = max(clearing.shapely.get_parts(out), key=lambda q: q.area)
            guid = self.add_clearing(out, f"Over {h.Name or 'hardscape'}")
            p.set_pset(p.model.by_guid(guid), clearing.PSET, {"Follows": h.GlobalId})
            made.append(guid)
        return made

    def follow_hardscape(self) -> int:
        """Every clearing that follows a hardscape given that hardscape's outline as it is now (at Refresh, and
        when its Buffer changes). One whose hardscape is not in this state is left as it is, and said. Returns how
        many changed."""
        from . import clearing, log, states, workarea

        p, sid = self.project, self.session.sid
        n = 0
        for el in list(clearing.all_clearings(p)):
            if not clearing.follows(el) or not states.visible(p, el, sid):
                continue
            want = clearing.followed_outline(p, el, sid)
            if want is None:
                log.note(f"{el.Name}: the hardscape it follows is not in this iteration (or has no outline); "
                         "its outline is left as it is")  # fmt: skip
                continue
            if workarea.same(want, clearing.outline(el)):
                continue
            clearing.set_outline(p, self._own(el.GlobalId), want)
            self.session.ifc_dirty = True
            self.clearings_pending = True
            n += 1
        return n

    def set_clearing_outline(self, guid, poly) -> None:
        """A clearing's outline reshaped in an app (0.105.15): kept, and a solar one's trees worked out again."""
        self._hold()
        from . import clearing

        el = self._own(guid)
        clearing.set_outline(self.project, el, poly)
        self.session.ifc_dirty = True
        self.clearings_pending = True
        self._preview(el)

    def all_on(self) -> bool:
        from . import clearing

        return self.project is None or clearing.all_on(self.project, self.session.sid)

    def labels_shown(self) -> bool:
        from . import clearing

        return self.project is None or clearing.labels_shown(self.project)

    def set_labels_shown(self, on: bool) -> bool:
        """The clearings' labels drawn or not (0.105.48). Returns whether it changed; the app draws again."""
        from . import clearing

        if self.project is None or clearing.labels_shown(self.project) == bool(on):
            return False
        clearing.set_labels_shown(self.project, bool(on))
        self.session.ifc_dirty = True
        return True

    def set_all_on(self, on: bool) -> bool:
        """The Clearing section's own switch (0.105.23): off, no clearing clears in this design state from the next
        Refresh (its trees back, its point clouds whole); on, each that is itself on clears again. Returns whether
        it changed."""
        self._hold()
        from . import clearing

        if clearing.all_on(self.project, self.session.sid) == bool(on):
            return False
        clearing.set_all_on(self.project, bool(on), self.session.sid)
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return True

    def use_faces(self, guid, faces, building="") -> None:
        """A solar clearing taken from faces (0.105.22, Fen 261222: "select the individual Blender face of a building
        and use that as the clearing"): its outline and plane from them; its trees at Refresh."""
        self._hold()
        from . import clearing

        el = self._own(guid)
        clearing.set_from_faces(self.project, el, faces, building, self.session.sid)
        self.face_notes.pop(el.GlobalId, None)
        self.session.ifc_dirty = True
        self.clearings_pending = True

    face_notes: dict = {}  # clearing GlobalId -> what following its building said at the last Refresh (0.105.30)

    def follow_buildings(self) -> int:
        """Every clearing taken from a building's faces put where those faces are now (0.105.30, at Refresh): the
        building moved, turned or reshaped takes it along. Returns how many moved; what could not be followed is
        said in the clearing's own lines (`face_notes`)."""
        from . import clearing, states

        p, sid = self.project, self.session.sid
        n, notes = 0, {}
        for el in list(clearing.all_clearings(p)):
            if clearing.placed(el) != "faces" or not states.visible(p, el, sid):
                continue
            if not clearing.on_building(el):
                # 0.105.50 (Site E, Fen 261224): one with no building: the one its faces are of, found again
                found = clearing.building_under(p, el, sid)
                if found:
                    clearing.adopt_building(p, el, found, sid)
                    self.session.ifc_dirty = True
                    self.clearings_pending = True
                    from . import log

                    log.note(f"The clearing “{el.Name}” lies on a building it did not know of: found again, no "
                             "longer its own shade; worked out again")  # fmt: skip
            faces, note = clearing.follow_faces(p, el, sid)
            if faces is not None:
                own = self._own(el.GlobalId)
                # (its building's points the same ones, moved: kept as they are now, to be followed from; other
                # points than when its faces were taken: only put where they are, what was taken stays)
                if clearing.set_from_faces(p, own, faces, clearing.on_building(own), sid, keep=not note):
                    self.session.ifc_dirty = True
                    self.clearings_pending = True
                    n += 1
                el = own
            if note:
                notes[el.GlobalId] = note
        self.face_notes = notes
        return n

    def set_clearing_option(self, guid, key, value):
        self._hold()
        from . import clearing

        if key == "SwitchedOn":  # (0.105.17: its switch, in this design state; no copy of it is needed for that)
            clearing.set_enabled(self.project, self.project.model.by_guid(guid), bool(value), self.session.sid)
            self.session.ifc_dirty = True
            self.clearings_pending = True
            return None
        el = self._own(guid)
        if key == "ClearingPhase":
            clearing.set_phase(self.project, el, str(value))
        elif key == "HardscapeBuffer":  # (0.105.28: how far past its hardscape it reaches; its outline at once)
            if float(value) < 0:
                raise clearing.ClearingError("A buffer can't be below 0")
            self.project.set_pset(el, clearing.PSET, {"Buffer": float(value)})
            want = clearing.followed_outline(self.project, el, self.session.sid)
            if want is not None:
                clearing.set_outline(self.project, el, want)
        elif key == "Kind":  # 0.93.0 (Fen 261217): Area or Solar
            clearing.set_kind(self.project, el, str(value))
        elif key in (
            "FromMonth",
            "ToMonth",
            "SunHours",
            "FromHour",
            "ToHour",
            "TreeHeight",
            "Reach",
            "SunBy",
            "Measure",
            "AccessTarget",
            "AccessSurface",
            "Weather",
        ):  # fmt: skip  (0.105.43: its measure)
            clearing.set_solar(self.project, el, key, value)
        elif key == "NrelKey":  # (0.105.43: the person's own key: on this computer, never in the project)
            from . import sunenergy

            sunenergy.set_nrel_key(str(value))
            return None
        elif key in SECONDARY_KEYS:  # (0.105.40: the Secondary sun: drawn only, nothing to work out)
            clearing.set_solar(self.project, el, key, value)
        elif key in ("ShowSecondary", "ShowSecondaryBanana"):
            self.project.set_pset(el, clearing.PSET, {key: bool(value)})
        elif key == "Placed":  # (0.105.22: on the ground, free floating, or from faces)
            clearing.set_placed(self.project, el, str(value))
        elif key == "Elevation":
            clearing.set_elevation(self.project, el, float(value))
        elif key == "LabelSize":  # (0.105.23: typed as a percentage, 100 the size of other labels)
            clearing.set_banana_style(self.project, el, key, float(value) / 100.0)
        elif key in ("BananaSummer", "BananaWinter"):  # (0.105.20: how the banana looks)
            clearing.set_banana_style(self.project, el, key, value)
        elif key in (
            "ShowTreeLimit",  # (0.105.21: each limit its own checkbox)
            "ShowCloudLimit",
            "ShowSteps",  # (0.105.45: the steps of solar access, a line each)
            "ShowTrees",
            "ShowBanana",
            "ShowCrowns",
            "KeepOff",
        ):  # (0.105.15; 0.105.17: its trees' crowns drawn)
            self.project.set_pset(el, clearing.PSET, {key: bool(value)})
            if key == "ShowSteps" and value and not clearing.steps_kept(el):
                # (they are worked out with the clearing: worked out again at Refresh, now that they are asked for)
                self.project.set_pset(el, clearing.PSET, {"WorkedFor": ""})
        elif key in (
            "SunMap",
            "SunMapCut",
            "SunMapHow",
            "SunMapOver",
            "ShowTreeLimit",  # (0.105.21)
            "ShowCloudLimit",
            "BananaSummer",  # (0.105.20: how the banana looks)
            "BananaWinter",
            "LabelSize",
        ):  # (0.105.17: its hours-of-sun map, of what, and how)
            from . import solarclearing

            allowed = {"SunMap": solarclearing.SUN_MAPS, "SunMapCut": solarclearing.SUN_CUTS,
                       "SunMapHow": solarclearing.SUN_HOWS, "SunMapOver": solarclearing.SUN_OVERS}[key]  # fmt: skip
            if str(value) not in dict(allowed):
                raise KeyError(value)
            self.project.set_pset(el, clearing.PSET, {key: str(value)})
        elif key.startswith("Clear") and key[len("Clear") :] in clearing.TYPES:
            clearing.set_type(self.project, el, key[len("Clear") :], bool(value))
        else:
            raise KeyError(key)
        self.session.ifc_dirty = True
        # 0.105.15 (Fen 261222: "could it automatically work out which trees to cut instead of needing the button?";
        # then "lets make clearing require a refresh to go ... if I move an object or change settings, it shouldn't
        # do any actual clearing operations until I hit refresh"): worked out by Refresh (work_out_stale), and what
        # it clears drawn by Refresh
        looks = (
            *SECONDARY_KEYS,  # (0.105.40: looked at only)
            "NrelKey",
            "ShowSecondary",
            "ShowSecondaryBanana",
            "ShowTrees",
            "ShowBanana",
            "ShowCrowns",
            "TreeHeight",
            "SunMap",
            "SunMapCut",
            "SunMapHow",
            "SunMapOver",
        )
        if key not in looks:  # (only what is looked at: nothing to wait for)
            self.clearings_pending = True
            self._preview(el)
        elif (key == "ShowSecondary" or key in SECONDARY_KEYS) and clearing.secondary_stale(el):
            self.clearings_pending = True  # (0.105.45: its line on the ground is worked out at Refresh)
        return el.GlobalId if el.GlobalId != guid else None  # (0.105.17: its copy in this design state)

    def _secondary_limit(self, el) -> bool:
        """A solar clearing's Secondary line on the ground worked out when it is shown and what it was worked out
        for has changed (0.105.45); kept with the clearing. Never in the way of the Refresh. Returns whether it
        was."""
        from . import clearing, log, solarclearing

        if not clearing.secondary_stale(el):
            return False
        try:
            lim = solarclearing.secondary_limit_now(self.project, el, self.session.sid)
        except Exception as e:  # never silently: no line, said
            log.caught(e, f"working out the Secondary's line of “{el.Name}”")
            return False
        self.project.set_pset(el, clearing.PSET, {"SecLimit": lim.wkt if lim is not None else None,
                                                  "SecFor": clearing.secondary_asks(el)})  # fmt: skip
        clearing._CACHE.clear()
        self.session.ifc_dirty = True
        return True

    def fetch_weather(self, guid) -> str:
        """The site's weather fetched for a solar clearing that reckons its energy with it (0.105.43): NASA POWER,
        or NREL's typical year with the person's key; kept in the cache folder. The clearing is worked out with it
        at the next Refresh. Returns what to say."""
        from . import clearing, sunenergy

        el = self._own(guid)
        source = clearing.energy_settings(el)["Weather"]
        if source == sunenergy.CLEAR:
            return "A clear sky needs no weather"
        try:
            w = sunenergy.fetch(self.project, source, key=sunenergy.nrel_key())
        except ValueError as e:
            raise clearing.ClearingError(str(e)) from None
        self.project.set_pset(el, clearing.PSET, {"WorkedFor": None})  # (another sky: worked out again at Refresh)
        clearing._CACHE.clear()
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return f"{w.said}: kept on this computer. Refresh works the clearing out with it"

    def _preview(self, el) -> None:
        """What follows a change to a solar clearing at once: its outline and its banana, drawn by the app from what
        it asks (`solarclearing.banana`, a hundredth of a second). Its trees are worked out at Refresh
        (`work_out_stale`), and its lines say so until then.

        0.105.16 to 0.105.20 worked the trees out here, at every change (Fen 261222: "can just these previews be more
        in real time like the rail previews"): 4 s on Site E, and the banana waited for it. 0.105.21 (Fen 261222:
        "the solar banana and its mesh should be very simple computationally and should be very responsive in real
        time ... and isn't automatically doing the cutting prior to refresh"; asked which, "1": the trees, their
        list and limits at Refresh): nothing is worked out here."""
        return None

    def sun_maps(self, sid=None, pid=None) -> list:
        """[(clearing, solarclearing.sun_map's dict)] for every solar clearing that shows its hours-of-sun map
        (0.105.17), in the season's month where that is asked. One that can't be made is said in the log."""
        import datetime

        from . import clearing, log, solarclearing

        sid = self.session.sid if sid is None else sid
        if pid is None and self.project is not None:
            pid = phases.phase_of_state(self.project, sid)
        out = []
        day = int(getattr(self.session.timeline, "season_day", 172))
        month = (datetime.date(2001, 1, 1) + datetime.timedelta(days=day - 1)).month
        for el in clearing.all_clearings(self.project):
            which, after = clearing.sun_map_of(el)
            if not which or clearing.kind_of(el) != clearing.KIND_SOLAR or not self.shown(el, pid=pid):
                continue
            try:
                make = solarclearing.site_sun_map if clearing.sun_map_over(el) else solarclearing.sun_map
                got = make(self.project, el, sid, which, after, month)
            except Exception as e:  # never silently
                log.caught(e, f"the hours-of-sun map of “{el.Name}”")
                continue
            if got is not None and len(got["points"]):
                out.append((el, got))
        return out

    def work_out_stale(self) -> int:
        """Every solar clearing that changed since its trees were worked out, worked out (at Refresh). Returns how
        many. Never in the way of the Refresh: one that can't be is said in the log, and in its own lines."""
        from . import clearing, log

        n = 0
        self.could_not = []
        try:  # (0.105.28: those that follow a hardscape take its outline as it is now, before any is worked out)
            self.follow_hardscape()
        except Exception as e:  # never silently, never in the way of the Refresh
            log.caught(e, "the clearings that follow a hardscape")
        try:  # (0.105.30: those taken from a building's faces go where the faces are now)
            self.follow_buildings()
        except Exception as e:  # never silently, never in the way of the Refresh
            log.caught(e, "the clearings that follow a building's faces")
        clouds = self._clouds_now()
        for el in clearing.all_clearings(self.project):
            if not clearing.clears(self.project, el):
                continue  # (one switched off waits)
            self._secondary_limit(el)  # (0.105.45: its Secondary's line on the ground, when asked for and changed)
            if not clearing.stale_in(self.project, el):
                # (0.105.25: its trees are as worked out; its limit in the point clouds was left while no cloud
                # was on, or was worked out for other settings: worked out now that one is on)
                from .pset_cache import cached_pset

                p = cached_pset(el, clearing.PSET) or {}
                if clouds and clearing.kind_of(el) == clearing.KIND_SOLAR and p.get("WorkedFor") \
                        and p.get("CloudFor") != clearing.asks(el):  # fmt: skip
                    if self._cloud_limit(el):
                        self.session.ifc_dirty = True
                        n += 1
                continue  # (0.105.17: in the list's order, each after those above it)
            from . import solarclearing

            try:
                self._crowns_once()
                self.work_out_solar(el.GlobalId)
                solarclearing.cannot(self.project, el, None)
                n += 1
            except Exception as e:  # never silently
                log.caught(e, f"working out the trees of the solar clearing “{el.Name}”")
                # (0.105.30: said in its own lines and in Refresh's result, not only in the log)
                solarclearing.cannot(self.project, el, str(e))
                self.could_not.append(f"{el.Name}: {e}")
        return n

    could_not: list = []  # the clearings the last Refresh could not work out, each with why (0.105.30)

    _crowns_looked = False

    def _crowns_once(self) -> None:
        """Scanned trees brought in before 0.105.27 have no crown of their own yet: kept from the project's point
        clouds before the first solar clearing of the session is worked out (one read of each cloud, then never
        again: a tree with none is marked so). Never in the way: said in the log."""
        if self._crowns_looked:
            return
        self._crowns_looked = True
        from . import fromscan, log

        try:
            kept, notes = fromscan.keep_crowns(self.project, mark=True)
            if kept:
                log.note(f"{kept} scanned trees' own crowns kept from the point cloud (for their shade)")
                self.session.ifc_dirty = True
            for note in notes:
                log.note(note)
        except Exception as e:  # noqa: BLE001
            log.caught(e, "keeping the scanned trees' crowns")

    def _clouds_now(self) -> list:
        """The point clouds that count now: the app's switched-off ones told to the core first (0.105.25)."""
        from . import pointclouds

        pointclouds.set_off(self.project, self.session.clouds_off())
        return pointclouds.in_use(self.project, self.session.sid)

    def _cloud_limit(self, el) -> bool:
        """A solar clearing's limit in the point clouds and the whole trees it takes of them, worked out and kept
        with what it was worked out for (`CloudFor`). With no cloud switched on there is nothing to work out
        (0.105.25: it was 9 s of every Refresh on Site E, the cloud off): left, and worked out once one is on
        (`work_out_stale`). Returns whether it was worked out."""
        from . import clearing, log, solarclearing

        if not self._clouds_now():
            return False
        try:
            lim, whole = solarclearing.cloud_limit(self.project, el, self.session.sid)
            said = {
                "CloudLimit": lim.wkt if lim is not None else "",
                "CloudTrees": whole.wkt if whole is not None else "",  # (0.105.18: the whole trees it takes)
                "CloudFor": clearing.asks(el),
            }
            self.project.set_pset(el, "Ridge_Clearing", said)
            return True
        except Exception as e:  # never silently: no line, said
            log.caught(e, "working out the limit of clearing in the point clouds")
            return False

    def work_out_solar(self, guid) -> str:
        """A solar clearing's trees worked out (0.93.0, Fen 261217): the ones chosen ticked. Returns what to say."""
        self._hold()
        from . import solarclearing

        el = self._own(guid)
        from . import clearing, log

        with (
            log.timed(f"working out the trees of the solar clearing “{el.Name}”"),
            clearing.as_they_are(self.project),
        ):
            res = solarclearing.work_out(self.project, el, self.session.sid)  # (its time in Copy diagnostics)
        solarclearing.keep(self.project, el, res)
        self._cloud_limit(el)  # (0.105.15) its limit in the point clouds, worked out with it
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return (
            f"{len(res.trees)} tree{'s' if len(res.trees) != 1 else ''} in the way, {len(res.cut)} to cut: "
            f"the hours wanted over {res.share_after * 100:.0f}% of it (now {res.share_before * 100:.0f}%)"
        )

    def solar_cut(self, guid, key, on=None) -> bool:
        """A tree a solar clearing cuts (on: cut it; None: the other way round). Returns whether it is cut now."""
        self._hold()
        from . import clearing

        el = self._own(guid)
        if on is None:
            on = key not in clearing.cuts(el)
        clearing.set_cut(self.project, el, key, bool(on))
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return bool(on)

    def keep_plant(self, guid, plant_guid, on=None) -> bool:
        """A plant an Area clearing keeps although it stands inside (0.105.15; on: keep it; None: the other way
        round). Returns whether it is kept now."""
        self._hold()
        from . import clearing

        el = self._own(guid)
        if on is None:
            on = plant_guid not in clearing.kept(el)
        clearing.set_kept(self.project, el, str(plant_guid), bool(on))
        self.session.ifc_dirty = True
        self.clearings_pending = True
        return bool(on)

    def rename_clearing(self, guid, name) -> bool:
        name = str(name or "").strip()
        el = self.project.model.by_guid(guid)
        if not name or name == el.Name:
            return False
        el.Name = name
        self.session.ifc_dirty = True
        return True

    def remove_clearing(self, guid) -> None:
        self._hold()
        from . import clearing

        clearing.remove(self.project, self.project.model.by_guid(guid), self.session.sid)
        self.session.ifc_dirty = True
        self.clearings_pending = True
