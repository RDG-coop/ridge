"""The sun's energy on a surface, hour by hour (0.105.43, Fen 261223: "how solar panels measure optimum placement,
Does it have to do with hours per day, or do different hours have a higher rating? Say, for example, noon is the
highest rating, 11 a.m. less, 10 a.m. less ... a sliding scale of what hours are available when and at what
season"; "ideally real weather for the site would be great. Can you hook it up to NREL's data? That can also be an
option, giving clear sky model as the default so that we know that it works").

A solar clearing counted hours: every half hour of direct sun the same. A panel, and a plant, takes energy, and an
hour near noon gives much more of it than one near sunrise: the sun's beam comes through less air, and strikes a
surface that faces it more squarely. The solar industry's measure is **solar access**: the energy that reaches a
surface with its shading, as a share of what would reach it with none.

* **The beam** (direct normal irradiance, W/m2) at each look at the sun: from a clear sky model (the air the beam
  crosses: Kasten and Young's air mass, Meinel's 0.7 ^ AM ^ 0.678), or from a weather record of the site: a
  table of its mean beam by month and hour of solar time, so a month of afternoon cloud counts for less.
* **The surface** it falls on: the clearing's own plane (a roof's faces, or the ground's slope), level ground, or a
  surface that always faces the sun. The beam times the cosine of the angle it strikes at.
* Only the beam: a tree's shade takes the beam, and the sky's diffuse light is much the same with it or without.
  Said wherever a figure is shown.

The weather is a record fetched once and kept in the project's cache folder, never in the IFC (as Wind's and
Snow's): NASA POWER (no key; hourly since 2001, about half a degree of latitude and longitude a cell) and NREL's
typical year through PVWatts (a free key of the person's own, kept on their computer, never in the project). What
is asked of either is a latitude and a longitude rounded to a hundredth of a degree, and nothing else.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SOLAR_CONSTANT = 1361.0  # W/m2 outside the air
SURFACES = (("plane", "Its own plane (a roof's faces, or the ground's slope)"), ("flat", "Level ground"),
            ("sun", "Facing the sun (all of the beam)"))  # fmt: skip
CLEAR, NASA, NREL = "clear", "nasa", "nrel"
WEATHERS = ((CLEAR, "Clear sky"), (NASA, "The site's weather (NASA POWER)"),
            (NREL, "The site's typical year (NREL; needs a key)"))  # fmt: skip
NASA_URL = "https://power.larc.nasa.gov/api/temporal/hourly/point"
# (the laboratory's service answered at developer.nlr.gov when this was built, and not at developer.nrel.gov, the
# address its older documents give: tried in this order; seen with a made-up place and its public demo key)
NREL_URLS = ("https://developer.nlr.gov/api/pvwatts/v8.json", "https://developer.nrel.gov/api/pvwatts/v8.json")
NREL_SIGNUP = "developer.nlr.gov/signup"
NASA_YEARS = 3  # the last full years averaged
ROUND = 2  # decimals of a degree asked for: about a kilometre; both records' cells are far larger


def air_mass(sin_alt):
    """The air a beam crosses, in atmospheres (1 straight down), by Kasten and Young (1989); inf below the horizon."""
    s = np.asarray(sin_alt, float)
    alt = np.degrees(np.arcsin(np.clip(s, -1.0, 1.0)))
    with np.errstate(invalid="ignore", divide="ignore"):
        am = 1.0 / (s + 0.50572 * np.power(np.maximum(alt + 6.07995, 1e-9), -1.6364))
    return np.where(alt > 0.0, am, np.inf)


def clear_beam(sin_alt):
    """The beam under a clear sky, W/m2 on a surface facing it (Meinel and Meinel, 1976): 0 below the horizon."""
    am = air_mass(sin_alt)
    with np.errstate(over="ignore", invalid="ignore"):
        dni = SOLAR_CONSTANT * np.power(0.7, np.power(am, 0.678))
    return np.where(np.isfinite(am), dni, 0.0)


@dataclass
class Weather:
    """A site's beam by month and hour of solar time: table[month - 1][hour] in W/m2, the mean of every such hour
    of the record (hour h: from h to h + 1, solar time)."""

    source: str
    lat: float
    lon: float
    table: list  # 12 x 24
    said: str = ""  # what it is, in words (the years averaged, or "a typical year")
    fetched: str = ""
    notes: list = field(default_factory=list)

    def beam(self, months, hours):
        """The mean beam at these months (1 to 12) and hours of solar time (the hour's middle counts for it; between
        two middles: in proportion)."""
        t = np.asarray(self.table, float)
        m = np.asarray(months, int) - 1
        h = np.asarray(hours, float) - 0.5
        lo = np.floor(h).astype(int)
        f = h - lo
        return t[m, lo % 24] * (1.0 - f) + t[m, (lo + 1) % 24] * f

    def to_json(self) -> str:
        return json.dumps({"source": self.source, "lat": self.lat, "lon": self.lon, "table": self.table,
                           "said": self.said, "fetched": self.fetched, "notes": self.notes})  # fmt: skip

    @classmethod
    def from_json(cls, text: str) -> Weather:
        d = json.loads(text)
        table = [[float(v) for v in row] for row in d["table"]]
        if len(table) != 12 or any(len(r) != 24 for r in table):
            raise ValueError("a weather record is twelve months of twenty-four hours")
        return cls(str(d["source"]), float(d["lat"]), float(d["lon"]), table, str(d.get("said") or ""),
                   str(d.get("fetched") or ""), list(d.get("notes") or []))  # fmt: skip


def energy(dirs, months, hours, normal=None, weather: Weather | None = None):
    """The beam's power on a surface at each look at the sun, W/m2: dirs (n, 3) toward the sun (z up), months and
    hours (n,) (solar time), normal: the surface's (3,), or None for one that faces the sun. weather: the site's
    record, or None for a clear sky."""
    d = np.asarray(dirs, float).reshape(-1, 3)
    if weather is None:
        beam = clear_beam(d[:, 2])
    else:
        beam = np.where(d[:, 2] > 0.0, weather.beam(months, hours), 0.0)
    if normal is None:
        return beam
    n = np.asarray(normal, float)
    n = n / max(float(np.linalg.norm(n)), 1e-12)
    return beam * np.clip(d @ n, 0.0, None)


def normal_of(surface: str, plane=None):
    """The normal of the surface a clearing's energy falls on: "flat": straight up; "plane": the clearing's own
    plane (z = a x + b y + c: its a and b); "sun": None (it faces the sun)."""
    if surface == "sun":
        return None
    if surface == "plane" and plane is not None:
        a, b = float(plane[0]), float(plane[1])
        return np.array([-a, -b, 1.0]) / math.sqrt(a * a + b * b + 1.0)
    return np.array([0.0, 0.0, 1.0])


# ---------- the site's weather: fetched once, kept in the cache folder


def _place(lat, lon) -> tuple:
    return round(float(lat), ROUND), round(float(lon), ROUND)


def cache_file(project, source: str) -> Path:
    return Path(project.cache_folder()) / f"sun-weather-{source}.json"


def kept(project, source: str) -> Weather | None:
    """The site's record of this kind, as fetched before; None when there is none here (or it is another place's)."""
    if source not in (NASA, NREL) or project.path is None:
        return None
    f = cache_file(project, source)
    if not f.exists():
        return None
    try:
        w = Weather.from_json(f.read_text(encoding="utf-8"))
    except (ValueError, KeyError, OSError):
        return None
    at = project.site_latlon()
    if at is None or _place(*at) != (w.lat, w.lon):
        return None
    return w


def keep(project, weather: Weather) -> Path:
    f = cache_file(project, weather.source)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(weather.to_json(), encoding="utf-8")
    return f


def _get(url: str, headers: dict | None = None, timeout: float = 120.0) -> dict:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Ridge", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (a fixed https address)
        return json.loads(r.read().decode("utf-8"))


def nasa_urls(lat, lon, last_year: int) -> list:
    """The addresses that give NASA POWER's hourly beam of the last full years, one a year, in local solar time."""
    lat, lon = _place(lat, lon)
    return [f"{NASA_URL}?parameters=ALLSKY_SFC_SW_DNI&community=RE&longitude={lon}&latitude={lat}"
            f"&start={y}0101&end={y}1231&format=JSON&time-standard=LST"
            for y in range(last_year - NASA_YEARS + 1, last_year + 1)]  # fmt: skip


def nasa_table(answers: list, lon: float) -> tuple:
    """(the table, how many hours it is made of) from NASA POWER's answers. Its hours are a time zone's solar time
    (a 15 degree swath's middle): moved to the place's own by its longitude within the swath. A missing hour (-999)
    is left out."""
    total = np.zeros((12, 24))
    count = np.zeros((12, 24))
    shift = (float(lon) - round(float(lon) / 15.0) * 15.0) / 15.0  # hours the place's noon is before its swath's
    for a in answers:
        values = a["properties"]["parameter"]["ALLSKY_SFC_SW_DNI"]
        for stamp, v in values.items():
            v = float(v)
            if v < 0:
                continue
            month, hour = int(stamp[4:6]), int(stamp[8:10])
            solar = hour + 0.5 + shift  # the middle of its hour, in the place's solar time
            lo = math.floor(solar - 0.5)
            f = (solar - 0.5) - lo
            for h, part in ((lo % 24, 1.0 - f), ((lo + 1) % 24, f)):
                total[month - 1, h] += v * part
                count[month - 1, h] += part
    if count.sum() < 24 * 300:
        raise ValueError("NASA POWER gave less than a year of hours for this place")
    with np.errstate(invalid="ignore", divide="ignore"):
        table = np.where(count > 0, total / count, 0.0)
    return table.round(1).tolist(), int(count.sum())


def nrel_url(lat, lon, base: str | None = None) -> str:
    """The address that gives NREL's typical year of hourly beam through PVWatts (the array asked for is a token one:
    only the weather it was worked out with is read). The person's key goes in the request's header, never in the
    address."""
    lat, lon = _place(lat, lon)
    return (f"{base or NREL_URLS[0]}?lat={lat}&lon={lon}&system_capacity=1&module_type=0&losses=0&array_type=0"
            "&tilt=0&azimuth=180&timeframe=hourly")  # fmt: skip


def nrel_table(answer: dict, lon: float) -> list:
    """The table from PVWatts' answer: its "dn", the beam of each of a typical year's 8760 hours in the place's
    standard time, moved to solar time by its longitude and time zone."""
    errors = answer.get("errors") or []
    if errors:
        raise ValueError("NREL: " + "; ".join(str(e) for e in errors))
    dn = (answer.get("outputs") or {}).get("dn")
    if not dn or len(dn) < 8760:
        raise ValueError("NREL gave no hourly beam for this place")
    tz = float((answer.get("station_info") or {}).get("tz") or round(float(lon) / 15.0))
    shift = float(lon) / 15.0 - tz
    days = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    total = np.zeros((12, 24))
    count = np.zeros((12, 24))
    k = 0
    for month, n in enumerate(days):
        for _day in range(n):
            for hour in range(24):
                solar = hour + 0.5 + shift
                lo = math.floor(solar - 0.5)
                f = (solar - 0.5) - lo
                v = float(dn[k])
                for h, part in ((lo % 24, 1.0 - f), ((lo + 1) % 24, f)):
                    total[month, h] += v * part
                    count[month, h] += part
                k += 1
    return (total / np.maximum(count, 1e-9)).round(1).tolist()


def fetch(project, source: str, key: str = "", get=None, year: int | None = None) -> Weather:
    """The site's record fetched from its service and kept in the cache folder. get: fn(url, headers) -> the answer
    as a dict (the tests' stand-in). Raises ValueError, in words, when there is none to be had."""
    import time

    at = project.site_latlon()
    if at is None:
        raise ValueError("The site's latitude isn't known yet: open the project in QGIS once and save")
    lat, lon = _place(*at)
    get = get or _get
    stamp = time.strftime("%Y-%m-%d")
    try:
        if source == NASA:
            last = int(year or time.localtime().tm_year - 1)
            table, hours = nasa_table([get(u, None) for u in nasa_urls(lat, lon, last)], lon)
            w = Weather(
                NASA, lat, lon, table, f"NASA POWER, {last - NASA_YEARS + 1} to {last} ({hours:,} hours)", stamp
            )
        elif source == NREL:
            if not str(key).strip():
                raise ValueError(f"NREL needs a key: a free one from {NREL_SIGNUP}, typed under Sky (NREL key)")
            answer = None
            for k, base in enumerate(NREL_URLS):  # (its newer address, then its older one)
                try:
                    answer = get(nrel_url(lat, lon, base), {"X-Api-Key": str(key).strip()})
                    break
                except OSError:
                    if k == len(NREL_URLS) - 1:
                        raise
            w = Weather(NREL, lat, lon, nrel_table(answer, lon), "NREL's typical year (PVWatts)", stamp)
        else:
            raise ValueError(f"No weather record called {source!r}")
    except OSError as e:  # (no network, or the service is away)
        raise ValueError(f"The weather could not be fetched ({e}): clear sky is used until it is") from None
    keep(project, w)
    return w


# ---------- the person's own NREL key: on their computer, never in the project


def nrel_key() -> str:
    from . import team

    try:
        return str(json.loads(team._settings_file().read_text(encoding="utf-8")).get("nrel_key") or "")
    except (OSError, ValueError):
        return ""


def set_nrel_key(key: str) -> None:
    from . import team

    f = team._settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        cur = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    cur["nrel_key"] = str(key or "").strip()
    f.write_text(json.dumps(cur), encoding="utf-8")


def weather_said(project, source: str) -> str:
    """What the site's weather is reckoned with, in words (for the panel)."""
    if source == CLEAR:
        return ""
    w = kept(project, source)
    if w is None:
        return ("The site's weather is not on this computer yet: Get the site's weather (until then a clear sky "
                "is used)")  # fmt: skip
    return f"Weather: {w.said}, fetched {w.fetched}"
