"""Wind's part of the session (0.105.0; the outside review of 0.102.0's R5: the session composed of services, each
beside its feature, given the session; Wind's were twelve methods of HostSession, 0.103.0). `session.wind` in both
apps: NOAA's stations near the site, the station's hourly record, the studies' options, runs and results, a plant's
exposure. The studies themselves are `windstudy`'s; the record and the measures `wind`'s; OpenFOAM `windfoam`'s.
"""

from __future__ import annotations

import numpy as np


class WindService:
    def __init__(self, session):
        self.session = session
        self.found: list = []  # NOAA's stations nearest the site, once found (Find stations nearby)
        self._hours = None  # (station, first, last, Hours) the record read
        self.running: dict = {}  # study id -> what its run is doing now (the apps run it in the background)

    @property
    def project(self):
        return self.session.project

    def settings(self) -> dict:
        from . import windstudy

        return windstudy.settings(self.project)

    def _cache(self):
        from . import merge

        return merge.cache_dir(self.project.path) if getattr(self.project, "path", None) else None

    def years(self) -> tuple:
        """(first, last): the years set, else the last YEARS full ones."""
        import datetime

        from . import wind

        w = self.settings()
        last = w["LastYear"] or datetime.date.today().year - 1
        first = w["FirstYear"] or last - wind.YEARS + 1
        return int(first), int(last)

    def find_stations(self, fetch=None) -> str:
        """Find stations nearby: NOAA's list read (kept a month), the nearest worked out here; the best picked when
        none is chosen yet."""
        from . import wind, windstudy

        at = self.project.site_latlon()
        if at is None:
            raise wind.WindError("The site's latitude isn't known yet: open the project in QGIS once and save")
        first, last = self.years()
        found = wind.nearest(wind.station_list(self._cache(), fetch), at[0], at[1], first, last)
        if not found:
            raise wind.WindError(f"No station near the site has a record for {first} to {last}: try fewer years")
        self.found = found
        if not self.settings()["Station"]:
            best = wind.pick(found)
            windstudy.set_setting(self.project, "Station", best.id)
            windstudy.set_setting(self.project, "StationName", best.name)
            self.session.ifc_dirty = True
        near = ", ".join(f"{s.name} {s.km:.0f} km" for s in found[:4])
        return f"{len(found)} stations with {first} to {last} nearby: {near}"

    def read_record(self, fetch=None, progress=None) -> str:
        """The station's hourly record for the years set, read from NOAA (each year once, kept)."""
        from . import wind

        w = self.settings()
        if not w["Station"]:
            raise wind.WindError("Find stations nearby first (one is picked; another can be chosen)")
        first, last = self.years()
        h = wind.station_years(self._cache(), w["Station"], first, last, fetch, progress)
        if not len(h):
            raise wind.WindError(f"NOAA has no hours for {w['StationName'] or w['Station']} in {first} to {last}")
        self._hours = (w["Station"], first, last, h)
        c = wind.completeness(h, first, last)
        return f"{w['StationName'] or w['Station']}, {first} to {last}: {len(h):,} hours, {100 * c:.0f}% with a wind"

    def hours(self, fetch=None):
        """The record for the station and years set: as read, else from the cache folder (no network), else None."""
        from . import wind

        w = self.settings()
        first, last = self.years()
        got = self._hours
        if got is not None and got[:3] == (w["Station"], first, last):
            return got[3]
        cache = self._cache()
        if not w["Station"] or cache is None:
            return None
        if not all((cache / "wind" / w["Station"] / f"{y}.csv").exists() for y in range(first, last + 1)):
            return None
        h = wind.station_years(cache, w["Station"], first, last, fetch=lambda *_a: "")
        self._hours = (w["Station"], first, last, h)
        return h

    def set(self, ident, key, value) -> None:
        from . import windstudy

        if key in ("Station", "FirstYear", "LastYear", "Roughness"):
            if key == "Station":
                name = next((s.name for s in self.found if s.id == value), "")
                windstudy.set_setting(self.project, "StationName", name)
            windstudy.set_setting(self.project, key, int(value) if key.endswith("Year") else str(value))
        else:
            windstudy.set_study(self.project, ident, key, value)
        self.session.ifc_dirty = True

    def lines(self, ident) -> list:
        """What a study's options say: the station and its record, OpenFOAM, the directions, its results."""
        from . import wind, windfoam, windstudy

        out = []
        w = self.settings()
        first, last = self.years()
        if w["Station"]:
            out.append(f"Station: {w['StationName'] or w['Station']}, {first} to {last}")
        else:
            out.append("No station yet: Find stations nearby")
        h = self.hours()
        row = windstudy.study(self.project, ident) or {}
        if h is None and w["Station"]:
            out.append("Its record isn't read yet: Read the station's record")
        elif h is not None:
            try:
                seasonal = wind.season_hours(h, row.get("Season") or "summer")
                r = wind.rose(seasonal)
                dirs, share = windstudy.directions_of(self.project, row, seasonal)
                top = np.argsort(-r.share)[:3]
                names = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW",
                         "NNW")  # fmt: skip
                often = ", ".join(f"{names[int(k) % 16]} {100 * r.share[k]:.0f}%" for k in top)
                out.append("Most often from " + often
                           + f"; calm {100 * r.calm:.0f}%")  # fmt: skip
                out.append(f"Runs {len(dirs)} directions ({', '.join(f'{d:.0f}°' for d, _w in dirs)}), "
                           f"{100 * share:.0f}% of the wind")  # fmt: skip
            except wind.WindError as e:
                out.append(str(e))
        if windfoam.find() is None:
            out.append(windfoam.INSTALL)
        doing = self.running.get(ident)
        if doing:
            out.append(f"Running: {doing}")
        res = windstudy.result(self.project, ident)
        if res is not None:
            out += res.lines
        return out

    def run(self, ident, progress=None, cancel=None) -> str:
        """A study run start to end in the foreground (the apps run its cases in the background:
        prepare, windstudy.run_cases, finish)."""
        from . import windstudy

        plan = self.prepare(ident, progress)
        windstudy.run_cases(plan, progress, cancel)
        return self.finish(plan)

    def prepare(self, ident, progress=None):
        from . import wind, windfoam, windstudy

        if windfoam.find() is None:
            raise wind.WindError(windfoam.INSTALL)
        h = self.hours()
        if h is None:
            raise wind.WindError("Read the station's record first")
        return windstudy.prepare(self.project, self.session.sid, ident, h, progress)

    def finish(self, plan) -> str:
        from . import windstudy

        res = windstudy.finish(plan)
        self.running.pop(plan.study_id, None)
        return "; ".join(res.lines[:2])

    def plant_lines(self, x, y, t) -> list:
        """A plant's exposure in each wind study run (the nearest point to it), and when its species' tolerance is
        less than that: "at risk" (windthrow for a tall tree, winter burn for an evergreen in a winter study)."""
        from . import plantlife, wind, windstudy

        out = []
        tol = wind.tolerance_of(t)
        for row in windstudy.studies(self.project):
            res = self.result(row["id"])
            if res is None or not len(res.points):
                continue
            k = int(np.argmin((res.points[:, 0] - x) ** 2 + (res.points[:, 1] - y) ** 2))
            exp = str(res.exposure[k])
            line = f"Wind ({row.get('Name')}): {exp}, {float(res.mph[k]):.1f} mph"
            if wind.at_risk(exp, tol):
                why = []
                h = float(plantlife.value(self.project, t, "MatureHeight")[0] or 0.0) if t is not None else 0.0
                if h / (0.3048 / self.project.length_unit.metres) > 30:
                    why.append("windthrow")
                lo = plantlife.value(self.project, t, "LeafOut")[0] if t is not None else ""
                if row.get("Season") == "winter" and lo and lo == plantlife.value(self.project, t, "LeafFall")[0]:
                    why.append("winter burn")
                line += f": at risk for its {tol} tolerance" + (f" ({', '.join(why)})" if why else "")
            out.append(line)
        return out

    def result(self, ident):
        from . import windstudy

        return windstudy.result(self.project, ident) if self.project is not None else None
