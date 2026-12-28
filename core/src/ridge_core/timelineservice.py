"""The timeline's part of the session: the plants over the years and the seasons, the timeline and season sliders,
the plants' life (0.18.6, Fen 261130).

The session's part that was `HostSession.TimelineMixin` (moved in 0.105, the outside review of 0.102.0's R5: the
session composed of services); `session.timeline` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class TimelineService:
    """The plants over the years and the seasons (0.18.6, Fen 261130): a timeline slider (0 to
    timeline_max years, the phases marked, not to scale; it starts at the current phase's date)
    and a season slider (Jan 1 to Dec 31, the equinoxes and solstices marked). The plants are
    drawn at their size on that date, their leaves by that day. A view setting: not in the IFC."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    timeline_on = True  # the plants drawn at their age (off: every plant at its mature size)
    timeline_pos = None  # 0..1 on the slider; None: the current phase's date
    timeline_max = 50.0  # years
    season_day = 172  # Jun 21: leaves out
    _life = None  # (key, {guid: prepared})
    life_count = 0  # goes up whenever what a plant's life is read from may have changed (forget_life)

    def timeline_date(self):
        from . import plantlife

        if self.project is None:
            import datetime

            return datetime.date.today()
        if self.timeline_pos is None:
            pid = self.session.phase_id()
            for ph, _n, d in plantlife.phase_dates(self.project):
                if ph == pid:
                    return d
        return plantlife.date_at(self.project, self.timeline_pos or 0.0, self.timeline_max)

    def timeline_position(self) -> float:
        from . import plantlife

        if self.timeline_pos is not None:
            return float(self.timeline_pos)
        return plantlife.position_of(self.project, self.timeline_date(), self.timeline_max)

    def set_timeline(self, pos=None, max_years=None, on=None, season=None) -> None:
        """Move a slider (pos 0..1, or None for the current phase's date), change the timeline's
        length, turn it on or off, or set the season's day (1 to 365)."""
        if max_years is not None:
            if float(max_years) < 1:
                raise ValueError("The timeline is at least a year long")
            date = self.timeline_date() if self.timeline_pos is not None else None
            self.timeline_max = float(max_years)
            if date is not None:  # (the same date on the new scale)
                from . import plantlife

                self.timeline_pos = plantlife.position_of(self.project, date, self.timeline_max)
        if pos is not None:
            self.timeline_pos = min(max(float(pos), 0.0), 1.0)
        elif max_years is None and on is None and season is None:
            self.timeline_pos = None
        if on is not None:
            self.timeline_on = bool(on)
        if season is not None:
            self.season_day = min(max(int(season), 1), 365)

    def timeline_view(self) -> dict:
        """What both apps draw: the marks (position, label), where the slider is and what it says."""
        from . import plantlife

        start, marks, top = plantlife.timeline(self.project, self.timeline_max)
        when = self.timeline_date()
        years = plantlife.years_between(start, when)
        phases_ = [(pid, name) for pid, name, _d in plantlife.phase_dates(self.project)]
        after = self.timeline_after if self.timeline_after in dict(phases_) else (phases_[0][0] if phases_ else "")
        since = next((d for pid, _n, d in plantlife.phase_dates(self.project) if pid == after), start)
        return {
            # typed in (0.22, Fen 261203: "over each slider, can there be a manual input ... the years and
            # then a pulldown for which phase its relative to. For season, just a date selector")
            "years": round(plantlife.years_between(since, when), 1),
            "after": after,
            "phases": phases_,
            "marks": [(p, label) for p, label, _d in marks],
            "pos": self.timeline_position(),
            "text": f"{when:%b} {when.year}: {round(years)} year{'' if round(years) == 1 else 's'} after "
            f"{marks[0][1] if marks else 'the start'}",
            "on": self.timeline_on,
            "max": self.timeline_max,
            "season_marks": [((d - 1) / 364.0, label) for d, label in plantlife.SEASON_MARKS],
            "season": self.season_day,
            "season_text": plantlife.day_text(self.season_day),
        }

    timeline_after = ""  # the phase the typed-in years count from (its id; "" the first)

    def set_timeline_years(self, years, after=None) -> None:
        """The timeline set by typing (0.22, Fen 261203): `years` after phase `after` (its id)."""
        from . import plantlife

        dates = plantlife.phase_dates(self.project)
        if after is not None:
            self.timeline_after = str(after)
        pid = self.timeline_after if self.timeline_after in {d[0] for d in dates} else (dates[0][0] if dates else "")
        since = next((d for p, _n, d in dates if p == pid), None)
        if since is None:
            raise ValueError("The project has no phases with dates to count from")
        when = plantlife._add_years(since, max(float(years), 0.0))
        self.timeline_pos = min(max(plantlife.position_of(self.project, when, self.timeline_max), 0.0), 1.0)

    def set_season_date(self, month, day) -> None:
        """The season set by its month and day (0.22): the day of the year."""
        from . import panel, plantlife

        mmdd = panel.date_value(month, day)
        if mmdd:
            self.season_day = plantlife.day_of_year(mmdd)

    def forget_life(self) -> None:
        self._life = None
        self.life_count += 1

    def plant_life(self, els, ids=None, date=None) -> dict:
        """{GlobalId: the plant on the timeline's date and the season's day} (plantlife.at), or
        {} when the timeline is off. What the IFC says is read once (forget_life after edits).
        ids: the elements' GlobalIds when the caller has them (a slider step reads nothing from
        the IFC: 0.25, half of each step was asking 10,800 plants their GlobalId)."""
        from . import plantlife

        if self.project is None or not self.timeline_on:
            return {}
        cache = self.prepared_life(els, ids)
        ids = ids if ids is not None else [el.GlobalId for el in els]
        when = self.timeline_date() if date is None else date
        day = self.season_day
        return {g: plantlife.at(cache[g], when, day) for g in ids if cache.get(g) is not None}

    def plant_life_for_phase(self, els, pid, ids=None) -> dict:
        """plant_life evaluated at a specific phase's own date (or timeline_date if unset)."""
        from . import plantlife

        if self.project is None or not self.timeline_on:
            return {}
        when = next((d for ph, _n, d in plantlife.phase_dates(self.project) if ph == pid), None)
        return self.plant_life(els, ids=ids, date=when)

    def prepared_life(self, els, ids=None) -> dict:
        """{GlobalId: what the plant's life needs (plantlife.prepare), or None}, read once."""
        from . import plantlife

        key = (id(self.project), id(self.project.model))
        if self._life is None or self._life[0] != key:
            self._life = (key, {})
        cache = self._life[1]
        ids = ids if ids is not None else [el.GlobalId for el in els]
        todo = [(el, g) for el, g in zip(els, ids, strict=True) if g not in cache]
        if todo:
            for (_el, g), pr in zip(todo, plantlife.prepare(self.project, [el for el, _g in todo]), strict=True):
                cache[g] = pr
        return cache

    def type_defaults_options(self, kind):
        from . import panel

        return panel.type_defaults_options(self.project, kind)

    def _set_ground(self, target, key, value) -> None:
        from . import assemblies

        if key == "GroundTreatment":
            assemblies.set_ground(self.project, target, assembly=str(value or ""))
        else:
            v = float(value or 0.0)
            assemblies.set_ground(self.project, target, radius=v if (v > 0 or isinstance(target, str)) else None)
        self.session.ifc_dirty = True

    def set_type_default(self, kind, key, value) -> str:
        """A plant type's default set. Returns what it changes in the view: "shape" (its species'
        mature size: their models are drawn again) or "life" (its ages, dates and colors: only
        how the plants stand on the timeline's date). 0.26, Fen 261204: "setting the defaults ...
        especially the color and date pickers is very very slow": every change drew the whole view
        again (5 s on Site B), and a color picker sends a change for every step of a drag."""
        from . import plantlife

        if key in ("GroundTreatment", "GroundRadius"):  # (0.26: the ground round every plant of the type)
            self._set_ground(kind, key, value)
            return "ground"
        plantlife.set_type_default(self.project, kind, key, value)
        self.session.ifc_dirty = True
        self.forget_life()
        return "shape" if key in ("MatureHeight", "MatureSpread") else "life"
