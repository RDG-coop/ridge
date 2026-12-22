"""Wind (0.103.0, Fen 261220: "bringing wind into this system ... bring in wind data from some weather repository and
do things like visualize wind over trees and buildings, possibly run studys to see over certain time periods which
part of the terrain gets the most wind pressure (kinda like the solar analysis, resulting in a heat map of sorts)";
the plan: `docs/briefs/2026-12-20-claude-wind-plan.md`).

The wind's record: NOAA's hourly station records (NCEI Global Hourly, the ISD): speed and direction, gusts and
temperature, at airports and the like, 10 m up over open ground. The stations nearest the site are listed with their
distance, years and how complete their wind is (`nearest`); one is chosen, its years read and kept in the cache folder
(never the IFC: the station and the years are settings in it). Sends NOAA only the station's id and the years.

From a season's hours (`season_hours`): the wind rose (`rose`: how often and how hard from each of 16 directions), the
directions a study runs (`choose_directions`: those that bring most of the wind, Fen: "automatically generated from
the wind rose data"), and the wind carried from the station's open field to the site's roughness (`to_site`). The
study itself (OpenFOAM) is `windfoam`; what is made of its results here: Lawson's comfort and safety (`lawson`), wind
chill (`wind_chill_f`), a plant's exposure (`exposure_class`).

Reports, never scores (as habitat's)."""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

STATIONS_URL = "https://www.ncei.noaa.gov/pub/data/noaa/isd-history.csv"
# (0.103.0: NOAA's own address now sends these to its Open Data copy on Amazon's servers: read there first)
DATA_URLS = ("https://noaa-global-hourly-pds.s3.amazonaws.com/{year}/{station}.csv",
             "https://www.ncei.noaa.gov/data/global-hourly/access/{year}/{station}.csv")  # fmt: skip
DATA_URL = DATA_URLS[0]
PSET = "Ridge_Wind"  # on the IfcProject: the station, the years, the studies' settings
SECTORS = 16  # the wind rose's directions
CALM_MS = 0.5  # slower than this: calm (no direction)
COVER = 0.95  # a study runs the directions that bring this much of the wind ...
LEAST_DIRECTIONS, MOST_DIRECTIONS = 6, 16  # ... at least and at most this many
STATION_Z0 = 0.03  # m: the open field a station measures over
STATION_Z = 10.0  # m: how high it measures
BLEND_Z = 60.0  # m: the height above which the ground's roughness no longer matters (the wind carried through it)
KARMAN = 0.41
ROUGHNESS = (  # the site's roughness length z0 (m), by what covers it (WMO, Davenport's classes)
    ("open", "Open: fields, lawns, water", 0.03),
    ("scattered", "Scattered trees and houses", 0.25),
    ("suburban", "Houses and gardens, woods' edges", 0.5),
    ("woods", "Woods, a town", 1.0),
)
SEASONS = (  # (key, label, months): summer, the trees in leaf; winter, bare (Fen 261220: "Yes separate studies")
    ("summer", "Summer (in leaf)", (5, 6, 7, 8, 9)),
    ("winter", "Winter (bare)", (12, 1, 2, 3)),
    ("year", "The whole year", tuple(range(1, 13))),
)
YEARS = 10  # the years a station's record is read for, by default (the last full ones)
HEIGHT_FT = 4.0  # (Fen 261220: "height should be adjustible, but default to say 4'") the heat map's height


class WindError(Exception):
    """Something about the wind's record, said in words."""


# ---------------------------------------------------------------------------- the stations


@dataclass
class Station:
    id: str  # USAF + WBAN, as NOAA's files are named
    name: str
    lat: float
    lon: float
    elev_m: float
    begin: int  # YYYYMMDD
    end: int
    km: float = 0.0  # from the site (nearest)
    complete: float | None = None  # the share of the hours with a wind (once read)


def parse_stations(text: str) -> list[Station]:
    """NOAA's station list (isd-history.csv) as Stations (those with a place)."""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            lat, lon = float(row["LAT"]), float(row["LON"])
        except (TypeError, ValueError, KeyError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            continue
        try:
            elev = float(row.get("ELEV(M)") or "nan")
            begin, end = int(row.get("BEGIN") or 0), int(row.get("END") or 0)
        except ValueError:
            continue
        sid = f"{row['USAF']}{row['WBAN']}"
        out.append(Station(sid, (row.get("STATION NAME") or "").strip().title(), lat, lon, elev, begin, end))
    return out


def km_between(lat1, lon1, lat2, lon2) -> np.ndarray:
    """Great-circle distance in km."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(np.asarray(lon2) - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def nearest(stations, lat: float, lon: float, first: int, last: int, n: int = 8) -> list[Station]:
    """The n stations nearest (lat, lon) whose record covers the years first to last, nearest first (Fen 261220: "it
    could just find the closest stations and let the user choose if a few are within a similar distance")."""
    ok = [s for s in stations if s.begin // 10000 <= first and s.end // 10000 >= last]
    if not ok:
        return []
    d = km_between(lat, lon, np.array([s.lat for s in ok]), np.array([s.lon for s in ok]))
    order = np.argsort(d)[:n]
    out = []
    for k in order:
        s = ok[int(k)]
        s.km = float(d[k])
        out.append(s)
    return out


def pick(stations: list[Station], similar: float = 1.5) -> Station | None:
    """The station Ridge picks: of those about as near as the nearest (within `similar` times its distance), the one
    with the most complete wind; the nearest when none is known."""
    if not stations:
        return None
    reach = stations[0].km * similar + 1.0
    near = [s for s in stations if s.km <= reach]
    known = [s for s in near if s.complete is not None]
    return max(known, key=lambda s: (s.complete, -s.km)) if known else stations[0]


# ---------------------------------------------------------------------------- the hourly records


@dataclass
class Hours:
    """A station's hourly records: each an hour's time, the wind's direction (degrees from, nan calm or missing),
    speed (m/s, nan missing), gust (m/s, nan none) and temperature (°C, nan missing)."""

    t: np.ndarray = field(default_factory=lambda: np.zeros(0, "datetime64[s]"))
    direction: np.ndarray = field(default_factory=lambda: np.zeros(0))
    speed: np.ndarray = field(default_factory=lambda: np.zeros(0))
    gust: np.ndarray = field(default_factory=lambda: np.zeros(0))
    temp_c: np.ndarray = field(default_factory=lambda: np.zeros(0))

    def __len__(self):
        return len(self.t)


def _part(text: str, k: int) -> str:
    bits = (text or "").split(",")
    return bits[k] if k < len(bits) else ""


def parse_hourly(text: str) -> Hours:
    """NOAA Global Hourly's CSV (one station, one year) as Hours: its WND ("ddd,q,t,ssss,q": degrees, speed in tenths
    of m/s; 999 and 9999 missing; type C calm), OC1 (gust, tenths of m/s) and TMP ("+0123,q": tenths of °C, +9999
    missing). Hours whose quality code says erroneous (3, 7) are left out."""
    rows = list(csv.DictReader(io.StringIO(text)))
    n = len(rows)
    t = np.empty(n, "datetime64[s]")
    d, s, g, tc = (np.full(n, np.nan) for _ in range(4))
    keep = np.ones(n, bool)
    for i, r in enumerate(rows):
        try:
            t[i] = np.datetime64(r["DATE"])
        except (KeyError, ValueError):
            keep[i] = False
            continue
        wnd = r.get("WND") or ""
        if wnd:
            dd, dq, typ, ss, sq = (_part(wnd, k) for k in range(5))
            if sq not in ("3", "7") and ss not in ("", "9999"):
                s[i] = int(ss) / 10.0
            if typ == "C" or (np.isfinite(s[i]) and s[i] < CALM_MS):
                d[i] = np.nan
            elif dq not in ("3", "7") and dd not in ("", "999"):
                d[i] = float(int(dd) % 360)
        oc = r.get("OC1") or ""
        if oc and _part(oc, 0) not in ("", "9999") and _part(oc, 1) not in ("3", "7"):
            g[i] = int(_part(oc, 0)) / 10.0
        tmp = r.get("TMP") or ""
        if tmp and _part(tmp, 0) not in ("", "+9999", "9999") and _part(tmp, 1) not in ("3", "7"):
            tc[i] = int(_part(tmp, 0)) / 10.0
    h = Hours(t[keep], d[keep], s[keep], g[keep], tc[keep])
    return hourly(h)


def hourly(h: Hours) -> Hours:
    """One record an hour (the first of each; stations report more often, some hours twice), in time order."""
    if not len(h):
        return h
    hour = h.t.astype("datetime64[h]")
    order = np.argsort(hour, kind="stable")
    _u, first = np.unique(hour[order], return_index=True)
    k = order[first]
    return Hours(hour[k].astype("datetime64[s]"), h.direction[k], h.speed[k], h.gust[k], h.temp_c[k])


def join(parts) -> Hours:
    parts = [p for p in parts if len(p)]
    if not parts:
        return Hours()
    return hourly(Hours(*(np.concatenate([getattr(p, f) for p in parts]) for f in
                          ("t", "direction", "speed", "gust", "temp_c"))))  # fmt: skip


def completeness(h: Hours, first: int, last: int) -> float:
    """The share of the hours of the years first to last that have a wind speed."""
    total = (np.datetime64(f"{last + 1}-01-01") - np.datetime64(f"{first}-01-01")).astype("timedelta64[h]")
    return float(np.isfinite(h.speed).sum()) / max(float(total.astype(int)), 1.0)


def season_hours(h: Hours, season: str) -> Hours:
    months = dict((k, m) for k, _l, m in SEASONS).get(season)
    if months is None:
        raise WindError(f"A season is one of {', '.join(k for k, _l, _m in SEASONS)}, not {season!r}")
    month = (h.t.astype("datetime64[M]").astype(int) % 12) + 1
    k = np.isin(month, months)
    return Hours(h.t[k], h.direction[k], h.speed[k], h.gust[k], h.temp_c[k])


# ---------------------------------------------------------------------------- reading them from NOAA


def _get(url: str, timeout: float, tries: int = 3) -> str:
    """The text at url ("" when it isn't there); a dropped connection tried again (tries in all)."""
    import time
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Ridge"})
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):  # (Amazon's copy says 403 for a station-year it doesn't have)
                return ""
            if k == tries - 1:
                raise WindError(f"NOAA couldn't be reached ({e}): try again") from e
        except (urllib.error.URLError, OSError) as e:
            if k == tries - 1:
                raise WindError(f"NOAA couldn't be reached ({e}): try again") from e
        time.sleep(1.0 + 2.0 * k)
    return ""


def station_list(cache: Path | None, fetch=None, timeout: float = 120.0) -> list[Station]:
    """NOAA's stations, read once and kept in the cache folder (a month)."""
    import time

    path = Path(cache) / "wind" / "isd-history.csv" if cache else None
    if path is not None and path.exists() and time.time() - path.stat().st_mtime < 30 * 86400:
        return parse_stations(path.read_text(encoding="utf-8"))
    text = (fetch or _get)(STATIONS_URL, timeout)
    if not text:
        raise WindError("NOAA's list of stations came back empty: try again")
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return parse_stations(text)


def station_years(cache: Path | None, station: str, first: int, last: int, fetch=None, progress=None,
                  timeout: float = 120.0) -> Hours:  # fmt: skip
    """A station's hours for the years first to last, each year read once and kept in the cache folder."""
    parts = []
    years = list(range(int(first), int(last) + 1))
    for k, y in enumerate(years):
        if progress is not None:
            progress(k / max(len(years), 1), f"NOAA: {station}, {y}")
        path = Path(cache) / "wind" / station / f"{y}.csv" if cache else None
        if path is not None and path.exists():
            text = path.read_text(encoding="utf-8")
        else:
            text = ""
            for url in DATA_URLS:
                text = (fetch or _get)(url.format(year=y, station=station), timeout)
                if text.lstrip().startswith('"STATION"'):
                    break
                text = ""  # (a redirect's page, not the record: the next address)
            if path is not None and text:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        if text:
            parts.append(parse_hourly(text))
    return join(parts)


# ---------------------------------------------------------------------------- the wind rose and the directions


@dataclass
class Rose:
    """How often the wind blows from each of SECTORS directions (the share of all hours, calms included) and how
    hard: its mean speed and the mean of its cube (what it brings), m/s; the calm share."""

    share: np.ndarray
    mean: np.ndarray
    cube: np.ndarray
    calm: float
    hours: int

    def centre(self, k) -> float:
        return float(k) * 360.0 / len(self.share)


def rose(h: Hours, sectors: int = SECTORS) -> Rose:
    ok = np.isfinite(h.speed)
    n = int(ok.sum())
    if n == 0:
        raise WindError("No hours with a wind in this record")
    sp, d = h.speed[ok], h.direction[ok]
    calm = ~np.isfinite(d) | (sp < CALM_MS)
    width = 360.0 / sectors
    k = (np.floor(((np.nan_to_num(d) + width / 2) % 360.0) / width)).astype(int) % sectors
    share, mean, cube = np.zeros(sectors), np.zeros(sectors), np.zeros(sectors)
    for s in range(sectors):
        m = (~calm) & (k == s)
        share[s] = m.sum() / n
        if m.any():
            mean[s] = float(sp[m].mean())
            cube[s] = float((sp[m] ** 3).mean())
    return Rose(share, mean, cube, float(calm.sum() / n), n)


def choose_directions(r: Rose, cover: float = COVER, least: int = LEAST_DIRECTIONS, most: int = MOST_DIRECTIONS):
    """The directions a study runs (Fen 261220: "automatically generated from the wind rose data"): the rose's
    sectors ranked by the wind each brings (how often x the mean of the speed's cube), as many as bring `cover` of
    it, `least` to `most`; each with its weight, every sector's share given to the nearest one run (so the weights
    add up to the windy hours' share). [(degrees from, weight)], by direction; and the share of the wind they
    bring."""
    energy = r.share * r.cube
    total = float(energy.sum())
    if total <= 0:
        raise WindError("No wind in this record to study")
    order = np.argsort(-energy, kind="stable")
    got, chosen = 0.0, []
    for s in order:
        if len(chosen) >= most:
            break
        if got >= cover * total and len(chosen) >= least:
            break
        if energy[s] <= 0 and len(chosen) >= least:
            break
        chosen.append(int(s))
        got += float(energy[s])
    n = len(r.share)
    weight = {s: 0.0 for s in chosen}
    for s in range(n):  # (each sector's hours to the nearest direction run)
        near = min(chosen, key=lambda c: min((s - c) % n, (c - s) % n))
        weight[near] += float(r.share[s])
    return sorted((r.centre(s), weight[s]) for s in chosen), got / total


# ---------------------------------------------------------------------------- carried to the site


def to_site(speed10, z, z0: float, z0_station: float = STATION_Z0) -> np.ndarray:
    """The station's 10 m open-field speed carried to the site: up to BLEND_Z over the station's roughness, then down
    over the site's to height z (m above the ground, z > z0). The log law both ways (u* = κ u / ln(z / z0))."""
    speed10 = np.asarray(speed10, float)
    u_blend = speed10 * math.log(BLEND_Z / z0_station) / math.log(STATION_Z / z0_station)
    z = np.maximum(np.asarray(z, float), z0 * 1.5)
    return u_blend * np.log(z / z0) / math.log(BLEND_Z / z0)


# ---------------------------------------------------------------------------- what is made of a study


LAWSON = (  # (key, label, the speed (m/s) not exceeded more than 5% of the hours) London Docklands' criteria
    ("sitting", "Sitting", 4.0),
    ("standing", "Standing", 6.0),
    ("strolling", "Strolling", 8.0),
    ("walking", "Business walking", 10.0),
)
UNCOMFORTABLE = ("uncomfortable", "Uncomfortable")
EXCEED = 0.05
SAFETY_MS = 15.0  # gusts that unbalance people (Lawson: unsafe for the general public when exceeded ...)
SAFETY_HOURS = 2.0  # ... more than this many hours a year (0.023% of the year)
GUST_FACTOR = 1.85  # a mean speed's gust (gust-equivalent mean: the mean's peak over a few seconds)


def exceedance(ratio: np.ndarray, weights, hours_by_dir: list[np.ndarray], threshold: float) -> np.ndarray:
    """The share of the season's hours a point's wind is above threshold: for each direction run, its hours' station
    speeds times the point's speed-up for that direction (ratio (directions, points): the point's speed over the
    station's 10 m speed)."""
    out = np.zeros(ratio.shape[1])
    total = sum(len(h) for h in hours_by_dir) or 1
    for k, sp in enumerate(hours_by_dir):
        if not len(sp):
            continue
        # for each point: how many of this direction's hours, times its speed-up, pass the threshold
        need = threshold / np.maximum(ratio[k], 1e-9)
        srt = np.sort(sp)
        out += (len(srt) - np.searchsorted(srt, need, side="right")) / total
    return out


def lawson(ratio, hours_by_dir) -> tuple:
    """(each point's comfort class key, its safety: True where gusts pass SAFETY_MS more than SAFETY_HOURS a year)."""
    keys = np.full(ratio.shape[1], UNCOMFORTABLE[0], dtype=object)
    for key, _label, ms in reversed(LAWSON):
        ok = exceedance(ratio, None, hours_by_dir, ms) <= EXCEED
        keys[ok] = key
    total = sum(len(h) for h in hours_by_dir)
    per_year = 8766.0 / max(total, 1)
    unsafe = exceedance(ratio * GUST_FACTOR, None, hours_by_dir, SAFETY_MS) * total * per_year > SAFETY_HOURS
    return keys, unsafe


def wind_chill_f(t_f, v_mph) -> np.ndarray:
    """The US National Weather Service's wind chill (2001), °F, from the air's °F and the wind at about face height,
    mph; the air's own temperature where it doesn't apply (above 50 °F, or wind under 3 mph)."""
    t_f, v = np.asarray(t_f, float), np.asarray(v_mph, float)
    vp = np.power(np.maximum(v, 0.0), 0.16)
    wc = 35.74 + 0.6215 * t_f - 35.75 * vp + 0.4275 * t_f * vp
    return np.where((t_f <= 50.0) & (v >= 3.0), wc, t_f)


EXPOSURE = (("sheltered", "Sheltered", 0.6), ("moderate", "Moderate", 0.9), ("exposed", "Exposed", np.inf))
TOLERANCE = ("Low", "Medium", "High")  # a species' Wind tolerance (Fen 261220: "set to medium by default")


def exposure_class(ratio_mean) -> np.ndarray:
    """Sheltered, moderate or exposed: a point's mean wind against the open field's at the same height."""
    r = np.asarray(ratio_mean, float)
    out = np.full(r.shape, EXPOSURE[-1][0], dtype=object)
    for key, _label, below in reversed(EXPOSURE[:-1]):
        out[r < below] = key
    return out


def tolerance_of(t) -> str:
    """A species' Wind tolerance (Medium when none is set)."""
    from .pset_cache import cached_pset

    v = str((cached_pset(t, "Ridge_PlantType") or {}).get("WindTolerance") or "") if t is not None else ""
    return v if v in TOLERANCE else "Medium"


def at_risk(exposure: str, tolerance: str) -> bool:
    """A plant whose exposure is more than its species takes: exposed and not High; moderate and Low."""
    return (exposure == "exposed" and tolerance != "High") or (exposure == "moderate" and tolerance == "Low")
