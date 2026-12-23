"""Water and snow: the state's ponds, flows and storm (water.py, swmm.py) and its snow on the season's day
(snow.py), worked out when asked and kept until the state or the day changes.

The session's part that was `HostSession.WaterMixin` (moved in 0.105.3, the outside review of 0.102.0's R5: the
session composed of services); `session.water` in both apps.
"""

from __future__ import annotations


class WaterService:
    """The session's water and snow, worked out when asked and kept until the state or the season's day changes."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- Water (0.95.0, Fen 261218; ridge_core.water, ridge_core.swmm): worked out when asked, kept for the state

    _water = None  # (sid, water.Water)
    _swmm = None  # (sid, swmm.Result)

    # ---- Snow (0.95.0; ridge_core.snow): worked out for the state and the season's day, kept until either changes

    _snow = None  # (key, snow.Snow)

    def forget_snow(self) -> None:
        self._snow = None

    def snow_result(self):
        """The snow on the season's day in the state shown (snow.Snow), or None when Show snow is off."""
        from . import pset_cache, snow

        if self.project is None or not snow.settings(self.project)["On"]:
            return None
        day = int(getattr(self.session.timeline, "season_day", None) or 1)
        key = (self.session.sid, day, id(self.project.model), pset_cache.writes(self.project.model))
        if self._snow is None or self._snow[0] != key:
            self._snow = (key, snow.grid(self.project, self.session.sid, day))
        return self._snow[1]

    def snow_known(self):
        """The snow as last worked out for this state and day, without working it out (0.96.0: the panel reads
        this, so drawing it is never slow); None when it isn't yet."""
        from . import pset_cache, snow

        if self.project is None or not snow.settings(self.project)["On"] or self._snow is None:
            return None
        day = int(getattr(self.session.timeline, "season_day", None) or 1)
        key = (self.session.sid, day, id(self.project.model), pset_cache.writes(self.project.model))
        return self._snow[1] if self._snow[0] == key else None

    def snow_drawing(self):
        """The snow as a closed solid (verts (n, 3) local, triangles (m, 3); 0.98.0: snow.solid), or None."""
        from . import snow

        s = self.snow_result()
        if s is None or not s.depth.any():
            return None
        ft = snow._ft(self.project)
        verts, tris = snow.solid(s, 0.02 * ft, ft)
        return (verts, tris) if len(tris) else None

    _water_site = None  # (sid, water.Water): 0.96.0, the whole site

    def water_site(self):
        return (
            self._water_site[1] if self._water_site is not None and self._water_site[0] == self.session.sid else None
        )

    def work_out_site_water(self, progress=None) -> str:
        """The design storm on the whole site (0.96.0): every low spot filled and spilled. Returns what to say."""
        from . import water

        w = water.whole_site(self.project, self.session.sid, progress=progress)
        self._water_site = (self.session.sid, w)
        off = sum(f.volume for f in w.flows if f.ends == "off the site")
        return (
            f"The whole site worked out ({w.storm_in:g} in storm): {len(w.ponds)} low spot"
            f"{'s' if len(w.ponds) != 1 else ''} hold water; {off:,.0f} cu ft runs off the site"
        )

    def water_result(self):
        """What was worked out last for the state shown (water.Water), or None."""
        return self._water[1] if self._water is not None and self._water[0] == self.session.sid else None

    def water_of(self, ident):
        w = self.water_result()
        return next((p for p in w.ponds if p.id == str(ident)), None) if w is not None else None

    def water_flows(self) -> list:
        w = self.water_result()
        return list(w.flows) if w is not None else []

    def water_storm(self) -> float:
        from . import wetness

        w = self.water_result()
        return w.storm_in if w is not None else wetness.storm_depth_in(self.project)

    def swmm_of(self, ident):
        r = self._swmm[1] if self._swmm is not None and self._swmm[0] == self.session.sid else None
        return next((p for p in r.ponds if p.id == str(ident)), None) if r is not None else None

    def work_out_water(self, progress=None) -> str:
        """Every pond's water on the state shown (Work out the water). Returns what to say."""
        from . import water

        w = water.work_out(self.project, self.session.sid, progress=progress)
        self._water = (self.session.sid, w)
        self._swmm = None
        spills = sum(1 for p in w.ponds if p.out_spill > 0)
        held = sum(1 for p in w.ponds if p.table and not p.out_spill and not p.out_outlet)
        n = len(w.ponds)
        notes = "; " + "; ".join(w.notes) if w.notes else ""
        return (
            f"Water worked out ({w.storm_in:g} in storm): {n} pond{'s' if n != 1 else ''}, {held} holding it, "
            f"{spills} spilling over a bank{notes}"
        )

    def run_swmm(self) -> str:
        """The ponds through SWMM (Run SWMM): worked out first when they aren't. Returns what to say."""
        from . import merge, swmm, water

        if self.water_result() is None:
            self.work_out_water()
        w = self.water_result()
        ps = swmm.ponds_of(self.project, self.session.sid, w)
        folder = merge.cache_dir(self.project.path) / "swmm" if self.project.path else None
        if folder is None:
            raise ValueError("Save the project first: SWMM's model is kept beside it, in its cache folder")
        try:
            r = swmm.run(ps, w.storm_in, folder, water.storm_type(self.project), self.project.ifc_project.Name or "")
        except swmm.SwmmMissing as e:
            return str(e)
        self._swmm = (self.session.sid, r)
        over = [p.name for p in r.ponds if p.overflowed]
        what = f"{', '.join(over)} overflow{'s' if len(over) == 1 else ''} a bank" if over else "no pond overflows"
        return f"SWMM ran the {w.storm_in:g} in storm: {what} (the model: {r.path})"

    _water_drawn = None  # (key, water.drawing(...)): 0.97.0, worked out once for both apps' drawing

    def water_drawing(self) -> dict:
        """What both apps draw of the water (water.drawing): Geo › Water's Water from (the whole site, or the drawn
        ponds), less the ponds whose eye is off; empty when nothing is worked out for this state."""
        from . import water

        site = water.show(self.project) == "site"
        w = self.water_site() if site else self.water_result()
        hidden = frozenset(k.split(":", 1)[1] for k in self.session.view_hidden() if k.startswith("ponds:"))
        key = (id(w), site, hidden)
        if self._water_drawn is None or self._water_drawn[0] != key:
            self._water_drawn = (key, water.drawing(self.project, w, hidden if not site else ()))
        return self._water_drawn[1]

    def _water_due(self) -> bool:
        """Whether Refresh works the water out (0.98.0): the drawn ponds, whenever there are any; the whole site, once
        it has been worked out (it takes longer). Not while Water is switched off."""
        from . import water

        if self.project is None or "water" in (getattr(self.session.readout, "sections_off", None) or set()):
            return False
        if water.show(self.project) == "site":
            return self._water_site is not None
        return bool(water.ponds(self.project, self.session.sid))

    def water_after_refresh(self) -> str:
        from . import water

        if water.show(self.project) == "site":
            return self.work_out_site_water()
        return self.work_out_water()

    def set_water_show(self, value) -> None:
        """Geo › Water's Water from (0.97.0)."""
        from . import water

        water.set_show(self.project, value)
        self.session.ifc_dirty = True
