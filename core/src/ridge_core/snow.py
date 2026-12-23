"""Snow (0.95.0, Fen 261218: "Re snow, also amazing, can you build? I think we can assume that any "hardscape" would
be shoveled or plowed. If its possible to take that volume of snow and load it say 3-5 feet next to the hardscapes
that would be amazing"; snow depth from a "Fetch button": Daymet; piles "beside each hardscape by default, areas I
draw optionally").

The snow on the ground on the season's day (Bio › Timeline's season), worked out in two layers:

1. **How deep on open, level ground** (`depth_on`): from the winter weather kept with the project (`Ridge_Snow`):
   * **Daymet** (Oak Ridge National Laboratory's daily weather on a 1 km grid, North America, 1980 on;
     `fetch_daymet`, only when the person presses Get winter weather: it sends the site's latitude and longitude to
     daymet.ornl.gov): its snow water equivalent (SWE) on each day of the last `YEARS` years, the median of each
     day of the year kept (`Climate`), as a depth at `DENSITY` (settled snow: a tenth of an inch of water in about
     four tenths of an inch of snow);
   * or **typed in**: the first snow, the melt and the deepest snow in midwinter (a rise and a fall between them).
2. **Where on the site it is deeper or shallower** (`grid`), on a grid of `CELL_FT` cells over the project area:
   * **sun**: a slope facing the sun melts sooner: its share of the day's sun against level ground's (the sun's way
     over that day at the site's latitude, `solarclearing.sun`); steep slopes (`SLIDE_DEG`) shed it;
   * **canopy**: less lands under an evergreen crown (`UNDER_EVERGREEN`), a little less under a bare one;
   * **wind**: the prevailing winter wind (`WindFrom`) scours what is open to it and drops snow in the lee of banks,
     walls, buildings and evergreen hedges (Winstral's shelter index, Sx: the steepest angle up to anything upwind
     within `REACH_FT`);
   * **hardscape is cleared** (shoveled or plowed, every one), and its snow piled: **beside it** on the soft ground
     along its edges (a bank `PileHeight` high at most, 4 ft by default, 3 to 5; sides at `PILE_SLOPE`), or, when
     the person draws them, **on pile areas** (all of it spread over them).

Nothing of the snow is stored but its settings and the weather: it is worked out again when the season or the design
changes. Both apps draw it: Blender as a white surface over the ground, QGIS as a depth map."""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass, field

import numpy as np
import shapely

from . import log
from .pset_cache import cached_pset

PSET = "Ridge_Snow"
YEARS = 10
DENSITY = 0.25  # settled snow, water in it per depth
CELL_FT = 3.0
MOST_CELLS = 600_000
SLIDE_DEG = (38.0, 50.0)  # steeper than the first sheds some, than the second all
UNDER_EVERGREEN = 0.5
UNDER_BARE = 0.85
UNDER_EAVES = 0.55  # of the snow on open ground, against a house's wall under its eaves (0.105.14) ...
STANDS_BELOW_FT = 7.0  # a linked building stands on what of it is lower than this above the ground (feet)
EAVES_SLUMP_FT = 3.0  # ... rising to all of it this far out from the wall (feet)
REACH_FT = 300.0
WIND_GAIN = 0.03  # per degree of shelter (Winstral, Elder & Davis 2002, as a simple index)
PILE_SLOPE = 1.5  # a pile's sides: horizontal per vertical
DEFAULTS = {"On": False, "Source": "typed", "FirstSnow": "1201", "Melt": "0331", "PeakDepth": 12.0,
            "PileHeight": 4.0, "PileWhere": "beside", "WindFrom": 300.0, "PlantsFrom": 1.0,
            "PlantsRidge": True}  # fmt: skip
PILE_WHERE = (("beside", "Beside each hardscape"), ("areas", "On the pile areas I draw"))
DAYMET_URL = "https://daymet.ornl.gov/single-pixel/api/data"


class SnowError(ValueError):
    """Something the person can fix (no latitude yet, no weather, Daymet unreachable)."""


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


# ---------------------------------------------------------------------------- settings


def settings(project) -> dict:
    p = cached_pset(project.ifc_project, PSET) or {}
    out = dict(DEFAULTS)
    for k, v in DEFAULTS.items():
        if p.get(k) not in (None, ""):
            out[k] = type(v)(p[k]) if not isinstance(v, bool) else bool(p[k])
    out["PileHeight"] = min(max(out["PileHeight"], 3.0), 5.0)
    if out["PileWhere"] not in dict(PILE_WHERE):
        out["PileWhere"] = "beside"
    try:
        out["PileAreas"] = [shapely.from_wkt(w) for w in json.loads(p.get("PileAreas") or "[]")]
    except Exception:  # noqa: BLE001 (damaged: none, said by its list)
        out["PileAreas"] = []
    try:
        out["Climate"] = json.loads(p.get("Climate") or "null")
    except ValueError:
        out["Climate"] = None
    return out


def set_setting(project, key, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    if key == "PileHeight" and not 3.0 <= float(value) <= 5.0:
        raise SnowError("Piles are 3 to 5 ft high")
    if key == "Source" and value not in ("typed", "daymet"):
        raise SnowError(f"No such source: {value!r}")
    if key == "PlantsFrom" and float(value) < 0:
        raise SnowError("The snow the plants take theirs from is 0 in or more")
    if key == "PileWhere" and value not in dict(PILE_WHERE):
        raise SnowError(f"No such place for the piles: {value!r}")
    if key in ("FirstSnow", "Melt"):
        from . import plantlife

        plantlife.day_of_year(str(value))  # (refused there when it isn't a month and day)
    d = DEFAULTS[key]
    project.set_pset(project.ifc_project, PSET, {key: bool(value) if isinstance(d, bool) else type(d)(value)})


def add_pile_area(project, geom) -> int:
    from .workarea import checked

    g = checked(geom)
    have = [shapely.to_wkt(x, rounding_precision=3) for x in settings(project)["PileAreas"]]
    have.append(shapely.to_wkt(g, rounding_precision=3))
    project.set_pset(project.ifc_project, PSET, {"PileAreas": json.dumps(have)})
    return len(have)


def clear_pile_areas(project) -> None:
    project.set_pset(project.ifc_project, PSET, {"PileAreas": "[]"})


# ---------------------------------------------------------------------------- the weather


def parse_daymet(text: str) -> dict:
    """Daymet's single-pixel CSV: {year: {day of year: swe mm}}."""
    lines = text.splitlines()
    start = next((k for k, ln in enumerate(lines) if ln.lower().startswith("year,yday")), None)
    if start is None:
        raise SnowError("Daymet's answer had no daily table in it")
    rows = csv.reader(io.StringIO("\n".join(lines[start:])))
    head = [h.strip().lower() for h in next(rows)]
    swe = next((k for k, h in enumerate(head) if h.startswith("swe")), None)
    if swe is None:
        raise SnowError("Daymet's answer had no snow water equivalent (swe) in it")
    out: dict = {}
    for r in rows:
        if len(r) <= swe:
            continue
        out.setdefault(int(float(r[0])), {})[int(float(r[1]))] = float(r[swe])
    return out


def climate_from(daily: dict) -> dict:
    """The typical winter: each day of the year's median SWE (mm) over the years given."""
    years = sorted(daily)
    days = np.full((len(years), 365), np.nan)
    for i, y in enumerate(years):
        for d, v in daily[y].items():
            if 1 <= d <= 365:
                days[i, d - 1] = v
    med = np.nanmedian(days, axis=0) if len(years) else np.zeros(365)
    med = np.where(np.isfinite(med), med, 0.0)
    return {"swe": [round(float(v), 1) for v in med], "years": f"{years[0]}–{years[-1]}" if years else "",
            "peak_swe": round(float(med.max()), 1), "source": "Daymet (ORNL DAAC), median of each day"}  # fmt: skip


def fetch_daymet(lat: float, lon: float, years: int = YEARS, timeout: float = 60.0, last_year: int | None = None):
    """Daymet's daily SWE at (lat, lon) for the last `years` full years: {year: {day: mm}}. Sends only the latitude
    and longitude (to daymet.ornl.gov). SnowError in words when it can't be reached."""
    import datetime
    import urllib.error
    import urllib.parse
    import urllib.request

    end = int(last_year or datetime.date.today().year - 1)
    q = urllib.parse.urlencode({"lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "vars": "swe",
                                "years": ",".join(str(y) for y in range(end - years + 1, end + 1))})  # fmt: skip
    req = urllib.request.Request(f"{DAYMET_URL}?{q}", headers={"User-Agent": "Ridge"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as e:
        raise SnowError(f"Daymet couldn't be reached ({e}): type the winter in instead, or try again") from e
    return parse_daymet(text)


def get_winter_weather(project, fetch=None) -> str:
    """Fetch the site's typical winter from Daymet and keep it with the project (Get winter weather). fetch: a
    stand-in for fetch_daymet (tests). Returns what to say."""
    at = project.site_latlon()
    if at is None:
        raise SnowError("The site's latitude isn't known yet: open the project in QGIS once (it is worked out from "
                        "the map) and save")  # fmt: skip
    daily = (fetch or fetch_daymet)(at[0], at[1])
    c = climate_from(daily)
    if not c["years"]:
        raise SnowError("Daymet had no days for this place (it covers North America)")
    project.set_pset(project.ifc_project, PSET, {"Climate": json.dumps(c), "Source": "daymet"})
    peak = c["peak_swe"] / DENSITY / 25.4
    return f"Winter weather from Daymet, {c['years']}: the typical deepest snow about {peak:.0f} in"


# ---------------------------------------------------------------------------- how deep on open ground


def _days_between(a: int, b: int) -> int:
    return (b - a) % 365


def depth_in(project, day: int) -> float:
    """Inches of snow on open, level ground on a day of the year (1 to 365)."""
    from . import plantlife

    s = settings(project)
    day = int(day)
    if s["Source"] == "daymet" and s["Climate"]:
        swe = s["Climate"]["swe"]
        return float(swe[(day - 1) % 365]) / DENSITY / 25.4
    a = plantlife.day_of_year(s["FirstSnow"])
    b = plantlife.day_of_year(s["Melt"])
    span, at = _days_between(a, b), _days_between(a, day)
    if span == 0 or at > span:
        return 0.0
    peak = float(s["PeakDepth"])
    rise = span * 0.4  # (deepening to midwinter, then settling and melting)
    return peak * (at / rise if at < rise else (span - at) / (span - rise))


def depth_on(project, day: int) -> float:
    """The same, in project units."""
    return depth_in(project, day) / 12.0 * _ft(project)


# ---------------------------------------------------------------------------- where on the site


@dataclass
class Snow:
    grid: object  # water.Grid of the ground
    depth: np.ndarray  # (ny, nx) project units; 0 where cleared or none
    base: float  # on open, level ground (project units)
    cleared: float  # snow taken off the hardscape (project units³)
    piled: float  # put on the piles
    day: int
    notes: list = field(default_factory=list)
    paved: object = None  # (0.98.0) the hardscape it was cleared from, one outline: the snow slopes down to its edge
    roofed: object = None  # (0.99.0) the buildings' footprints: no snow falls inside a house


def _sun_share(g, lat: float, day: int) -> np.ndarray:
    """Each cell's share of the day's sun against level ground's (1 on the level; more facing the sun)."""
    from .solarclearing import sun

    month = min(max(int((day - 1) / 30.5) + 1, 1), 12)
    d, _h = sun(lat, month)
    gy, gx = np.gradient(np.where(np.isfinite(g.z), g.z, np.nanmean(g.z)), g.cell)
    n = np.stack([-gx, -gy, np.ones_like(gx)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    if not len(d):
        return np.ones(g.z.shape)
    flat = float(np.sum(d[:, 2]))
    tot = np.sum(np.clip(np.einsum("ijk,sk->ijs", n, d), 0.0, None), axis=-1)
    return tot / max(flat, 1e-9)


def _slope_deg(g) -> np.ndarray:
    gy, gx = np.gradient(np.where(np.isfinite(g.z), g.z, np.nanmean(g.z)), g.cell)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def _shelter(g, tops: np.ndarray, wind_from: float, reach: float) -> np.ndarray:
    """Winstral's Sx (degrees): the steepest angle up to anything (tops: ground and what stands on it) upwind within
    reach; positive in a lee, negative where open."""
    th = math.radians(wind_from)
    ux, uy = math.sin(th), math.cos(th)  # (towards where it comes from: north 0, east 90)
    ny, nx = g.z.shape
    base = np.where(np.isfinite(g.z), g.z, -np.inf)
    best = np.full(g.z.shape, -90.0)
    steps = max(int(reach / g.cell), 1)
    for k in range(1, steps + 1):
        dist = k * g.cell
        dc, dr = int(round(ux * k)), int(round(uy * k))
        if dc == 0 and dr == 0:
            continue
        shifted = np.full(g.z.shape, -np.inf)
        r0, r1 = max(0, -dr), min(ny, ny - dr)
        c0, c1 = max(0, -dc), min(nx, nx - dc)
        if r1 <= r0 or c1 <= c0:
            break
        shifted[r0:r1, c0:c1] = tops[r0 + dr : r1 + dr, c0 + dc : c1 + dc]
        with np.errstate(invalid="ignore"):  # (no ground on either side: not counted)
            ang = np.degrees(np.arctan2(shifted - base, dist))
        best = np.maximum(best, np.where(np.isfinite(ang), ang, -90.0))
    return np.where(best > -90.0, best, 0.0)


def _plants(project, pid, area, ft, sid=None) -> list:
    from .solarclearing import _plants as found

    try:
        return found(project, pid, area, ft, sid)  # (0.105.24: the trees as the design state has them)
    except Exception as e:  # noqa: BLE001 (said: the snow without the canopy)
        log.caught(e, "snow: the plants")
        return []


def grid(project, sid, day: int, progress=None) -> Snow:
    """The snow over the project area on a day of the year (see the module)."""
    from . import hardscape, phases, water

    s = settings(project)
    ft = _ft(project)
    base = depth_on(project, day)
    notes = []
    area = water._area(project, [])
    g = water.ground(project, sid, area, CELL_FT * ft)
    while g.z.size > MOST_CELLS:
        g = water.ground(project, sid, area, g.cell * 1.5)
    if g.cell > CELL_FT * ft * 1.01:
        notes.append(f"A large area: worked out on {g.cell / ft:.1f} ft cells")
    ny, nx = g.z.shape
    depth = np.where(np.isfinite(g.z), base, 0.0)
    if base <= 0:
        return Snow(g, np.zeros_like(depth), 0.0, 0.0, 0.0, int(day), ["No snow on the ground that day"])
    at = project.site_latlon()
    if at is not None:  # sun: a slope facing it holds less
        share = _sun_share(g, at[0], day)
        depth = depth * np.clip(1.0 + 0.5 * (1.0 - share), 0.3, 1.7)
    else:
        notes.append("The site's latitude isn't known: the slopes' sun left out")
    sl = _slope_deg(g)
    depth = depth * np.clip((SLIDE_DEG[1] - sl) / (SLIDE_DEG[1] - SLIDE_DEG[0]), 0.0, 1.0)
    # canopy and the wind's obstacles
    xy = g.centres(np.arange(nx * ny))
    tops = np.where(np.isfinite(g.z), g.z, -np.inf).copy()
    pid = phases.phase_of_state(project, sid)
    for tree, (px, py), _base, top, radius, _el in _plants(project, pid, area, ft, sid):
        month = min(max(int((day - 1) / 30.5) + 1, 1), 12)
        ever = all(tree.leaves) if tree.leaves else True
        near = np.flatnonzero((np.abs(xy[:, 0] - px) <= radius) & (np.abs(xy[:, 1] - py) <= radius))
        inside = near[np.hypot(xy[near, 0] - px, xy[near, 1] - py) <= radius]
        f = depth.ravel()
        f[inside] *= UNDER_EVERGREEN if (ever or tree.leaves[month - 1]) else UNDER_BARE
        depth = f.reshape(ny, nx)
        if ever:  # (an evergreen crown stops the wind)
            t = tops.ravel()
            t[inside] = np.maximum(t[inside], g.z.ravel()[inside] + top)
            tops = t.reshape(ny, nx)
    try:  # buildings stop it too
        from . import fromscan, structures

        for b in structures.buildings(project, sid):
            foot = fromscan.footprint(project, b, sid)
            parts = fromscan.shapes(project, b, sid)  # (0.105.24: as this design state has them)
            if foot is None or not parts:
                continue
            h = max(float(np.max(np.asarray(q["verts"])[:, 2])) for q in parts)
            inside = g.inside(foot)
            t = tops.ravel()
            t[inside] = np.maximum(t[inside], h)
            tops = t.reshape(ny, nx)
    except Exception as e:  # noqa: BLE001 (said: the wind without the buildings)
        log.caught(e, "snow: the buildings in the wind")
    sx = _shelter(g, tops, float(s["WindFrom"]), REACH_FT * ft)
    depth = depth * np.clip(1.0 + WIND_GAIN * sx, 0.3, 2.5)
    if progress:
        progress(0.6)
    # hardscape cleared, its snow piled
    cell_a = g.cell * g.cell
    flat = depth.ravel()
    paved = np.zeros(flat.size, bool)
    feet = []
    for _el, poly in hardscape.footprints(project, sid):
        if poly is None or poly.is_empty:
            continue
        idx = g.inside(poly)
        v = float(np.sum(flat[idx]) * cell_a)
        flat[idx] = 0.0
        paved[idx] = True
        feet.append((poly, v))
    cleared = float(sum(v for _p, v in feet))
    piled = 0.0
    height = float(s["PileHeight"]) * ft
    if s["PileWhere"] == "areas" and s["PileAreas"]:
        idx = np.unique(np.concatenate([g.inside(a) for a in s["PileAreas"]]))
        idx = idx[~paved[idx] & np.isfinite(g.z.ravel()[idx])]
        if len(idx):
            h = cleared / (len(idx) * cell_a)
            flat[idx] += h
            piled = cleared
            if h > height:
                notes.append(f"The pile areas are too small: the snow is {h / ft:.1f} ft deep on them")
    else:
        if s["PileWhere"] == "areas":
            notes.append("No pile areas drawn: piled beside each hardscape")
        for poly, v in feet:
            piled += _pile_beside(g, flat, paved, poly, v, height, ft)
    if cleared - piled > cell_a * 0.01 * ft:
        notes.append(f"{(cleared - piled) / ft**3:,.0f} cu ft of the cleared snow had nowhere beside to go "
                     "(other paving all round)")  # fmt: skip
    depth = flat.reshape(ny, nx)
    depth[~np.isfinite(g.z)] = 0.0
    paved_at = shapely.union_all([p for p, _v in feet]) if feet else None
    # (0.99.0, Fen 261220: "snow also wouldnt fall inside the house"; 0.105.14, Fen 261222: "up against the house,
    # under the roof overhangs, there is zero snow on the ground ... realistically, it would slump and pack against
    # the house": none inside its walls; under its eaves it lies up to the wall, slumping towards it)
    roofed, eaves = _footprints(project, area, g)
    if roofed is not None:
        d = depth.ravel()
        d[g.inside(roofed)] = 0.0
        if eaves is not None and not eaves.is_empty:
            idx = g.inside(eaves)
            if len(idx):
                away = np.asarray(shapely.distance(roofed, shapely.points(g.centres(idx))), float)
                d[idx] *= UNDER_EAVES + (1.0 - UNDER_EAVES) * np.clip(away / (EAVES_SLUMP_FT * ft), 0.0, 1.0)
        depth = d.reshape(ny, nx)
    return Snow(g, depth, base, cleared, piled, int(day), notes, paved_at, roofed)


def _footprints(project, area, g=None):
    """(where the buildings stand inside area, the ground under their eaves beside that), each one outline or None.
    A linked model's footprint is everything of it seen from above, its eaves too: where it stands is its walls'
    and floors' outline, all of it near the ground (linked.standing); the rest of its footprint is under its eaves."""
    try:
        from . import fromscan, linked, structures

        ft = _ft(project)
        feet, under = [], []
        for b in structures.buildings(project):
            f = fromscan.footprint(project, b)
            if f is None or f.is_empty:
                continue
            if g is not None and linked.is_linked(b):
                z = g.z.ravel()[g.inside(f)]
                z = z[np.isfinite(z)]
                stands = linked.standing(project, b, float(np.median(z)), STANDS_BELOW_FT * ft) if len(z) else None
                if stands is not None and not stands.is_empty:
                    stands = stands.intersection(f)
                    under.append(f.difference(stands))
                    f = stands
            feet.append(f)
    except Exception as e:  # noqa: BLE001 (said: the snow as if there were no buildings)
        log.caught(e, "snow: the buildings' footprints")
        return None, None
    if not feet:
        return None, None
    got = shapely.union_all(feet).intersection(area)
    eaves = shapely.union_all(under).intersection(area).difference(got) if under else None
    return (None if got.is_empty else got), eaves


def _pile_beside(g, flat, paved, poly, volume, height, ft) -> float:
    """The cleared volume as a bank along the soft ground beside poly: triangular in section while it is lower than
    height, then flat-topped and wider. Returns what was piled."""
    if volume <= 0:
        return 0.0
    perim = max(poly.exterior.length if poly.geom_type == "Polygon" else poly.length, g.cell)
    a = volume / perim  # (its cross-section)
    s = PILE_SLOPE
    if a <= s * height**2:
        h = math.sqrt(a / s)
        top = 0.0
    else:
        h = height
        top = (a - s * height**2) / height
    width = top + 2 * s * h
    band = poly.buffer(width + g.cell).difference(poly)
    idx = g.inside(band)
    idx = idx[~paved[idx] & np.isfinite(g.z.ravel()[idx])]
    if not len(idx):
        return 0.0
    xy = g.centres(idx)
    d = np.asarray(shapely.distance(poly.boundary, shapely.points(xy)), float)
    mid = width / 2
    prof = np.where(np.abs(d - mid) <= top / 2, h, h - (np.abs(d - mid) - top / 2) / s)
    prof = np.clip(prof, 0.0, None)
    got = float(np.sum(prof) * g.cell * g.cell)
    if got <= 0:
        return 0.0
    prof *= min(volume / got, 1.0)  # (what lands on paving next door isn't piled: the rest is the volume)
    flat[idx] += prof
    return float(np.sum(prof) * g.cell * g.cell)


def lines(project, snow: Snow | None) -> list:
    """What the snow says."""
    s = settings(project)
    ft = _ft(project)
    out = []
    if s["Source"] == "daymet" and s["Climate"]:
        out.append(f"Winter weather: Daymet {s['Climate']['years']} (the median of each day)")
    else:
        out.append(f"Winter weather typed in: first snow {s['FirstSnow'][:2]}/{s['FirstSnow'][2:]}, melted by "
                   f"{s['Melt'][:2]}/{s['Melt'][2:]}, {s['PeakDepth']:g} in at its deepest")  # fmt: skip
    if snow is None:
        return out
    out.append(f"On open, level ground: {snow.base / ft * 12:.1f} in")
    if snow.cleared:
        out.append(f"Cleared from the hardscape: {snow.cleared / ft**3:,.0f} cu ft, piled "
                   + ("on the pile areas" if s["PileWhere"] == "areas" and s["PileAreas"] else
                      f"beside it (at most {s['PileHeight']:g} ft high)"))  # fmt: skip
    deep = float(np.max(snow.depth)) if snow.depth.size else 0.0
    out.append(f"Deepest: {deep / ft:.1f} ft (a drift or a pile)")
    return out + list(snow.notes)


def surface(snow: Snow, least: float = 0.0):
    """The snow's top as a mesh over the cells with more than `least` (project units) of snow: (verts (n, 3) local,
    quads (m, 4))."""
    g = snow.grid
    ny, nx = g.z.shape
    top = np.where(snow.depth > least, g.z + snow.depth, np.nan)
    have = np.isfinite(top)
    # corner heights: the mean of the cells round each corner that have snow
    pad = np.pad(np.where(have, top, 0.0), 1)
    cnt = np.pad(have.astype(float), 1)
    s = pad[:-1, :-1] + pad[1:, :-1] + pad[:-1, 1:] + pad[1:, 1:]
    c = cnt[:-1, :-1] + cnt[1:, :-1] + cnt[:-1, 1:] + cnt[1:, 1:]
    cz = np.where(c > 0, s / np.maximum(c, 1), np.nan)  # (ny+1, nx+1)
    rr, cc = np.nonzero(have)
    if not len(rr):
        return np.zeros((0, 3)), np.zeros((0, 4), np.int64)
    corner = np.full((ny + 1) * (nx + 1), -1, np.int64)
    used = np.unique(np.concatenate([rr * (nx + 1) + cc, rr * (nx + 1) + cc + 1, (rr + 1) * (nx + 1) + cc + 1,
                                     (rr + 1) * (nx + 1) + cc]))  # fmt: skip
    corner[used] = np.arange(len(used))
    ur, uc = np.divmod(used, nx + 1)
    verts = np.column_stack([g.x0 + uc * g.cell, g.y0 + ur * g.cell, cz.ravel()[used]])
    quads = np.column_stack([corner[rr * (nx + 1) + cc], corner[rr * (nx + 1) + cc + 1],
                             corner[(rr + 1) * (nx + 1) + cc + 1], corner[(rr + 1) * (nx + 1) + cc]])  # fmt: skip
    return verts, quads


def solid(snow: Snow, least: float = 0.0, ft: float = 1.0):
    """The snow as a closed solid (0.98.0): its top from the ground plus its depth, its bottom on the ground, over the
    cells with more than `least` of snow; cut along the hardscape's own outline (not the cells'), the depth falling to
    nothing at the paving's edge at the piles' side slope (Fen 261220: "snow piled around hardscape has jagged edges,
    it should slope down to the edge of hardscape"). (verts (n, 3) local, tris (m, 3)); empty when there is none."""
    from . import water

    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    g = snow.grid
    have = np.flatnonzero(((snow.depth > least) & np.isfinite(g.z)).ravel())
    if not len(have):
        return empty
    paved, roofed = snow.paved, getattr(snow, "roofed", None)
    cut = [x for x in (paved, roofed) if x is not None and not x.is_empty]
    # (0.99.0, Fen 261220: "snow beside hardscape still has really jagged edges. It should meet the hardscape like a
    # break line, so the snows edge should be the same as the hardscape edge"): the cells under the paving and the
    # buildings taken in, then their own outlines taken out, so the snow's edge is theirs, not the cells' steps
    under = np.unique(np.concatenate([g.inside(x) for x in cut])) if cut else np.zeros(0, np.int64)
    under = under[np.isfinite(g.z.ravel()[under])] if len(under) else under
    region = water._polygon(g, np.union1d(have, under))
    for x in cut:
        region = region.difference(x)
    region = shapely.make_valid(region)
    region = shapely.union_all([q for q in shapely.get_parts(region) if q.geom_type == "Polygon" and q.area > 0])
    if region.is_empty:
        return empty
    step = g.cell
    inner = g.centres(have)
    inner = inner[shapely.contains_xy(region.buffer(-step * 0.3), inner[:, 0], inner[:, 1])]
    edge = shapely.get_coordinates(region.boundary.segmentize(step))
    pts = np.unique(np.round(np.vstack([edge, inner]), 6), axis=0)
    tris = shapely.get_parts(shapely.delaunay_triangles(shapely.MultiPoint(pts)))
    if not len(tris):
        return empty
    keep = shapely.contains_xy(region, *shapely.get_coordinates(shapely.centroid(tris)).T)
    corners = shapely.get_coordinates(tris[keep]).reshape(-1, 4, 2)[:, :3]
    if not len(corners):
        return empty
    flat = np.round(corners.reshape(-1, 2), 6)
    xy, inv = np.unique(flat, axis=0, return_inverse=True)
    faces = inv.reshape(-1, 3)
    z = water._bilinear(g, xy)
    if np.isnan(z).any():
        z = np.where(np.isnan(z), np.nanmean(z) if np.isfinite(z).any() else 0.0, z)
    d = water._bilinear(water.Grid(snow.depth, g.x0, g.y0, g.cell), xy)
    d = np.clip(np.nan_to_num(d), 0.0, None)
    if paved is not None and not paved.is_empty:
        dist = np.asarray(shapely.distance(paved, shapely.points(xy)), float)
        d = np.minimum(d, dist / PILE_SLOPE)  # (down to the paving's edge at the piles' side slope)
    # (wound upwards: Delaunay's triangles are anticlockwise, seen from above)
    a, b, c = xy[faces[:, 0]], xy[faces[:, 1]], xy[faces[:, 2]]
    cw = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) < 0
    faces[cw] = faces[cw][:, ::-1]
    top = np.column_stack([xy, z + d])
    return water.slab(top, faces, z - 0.02 * ft)


def on_plants(project, day: int) -> bool:
    """Whether the plants show their snow on a day (0.99.0): Show snow on, and at least PlantsFrom inches on open
    ground."""
    s = settings(project)
    return bool(s["On"]) and depth_in(project, day) >= max(float(s["PlantsFrom"]), 0.01)


def ridge_on_plants(project) -> bool:
    """Whether a plant with no model for snow is given Ridge's own (0.100.0, Fen 261220: "the snow on trees should
    be a toggle check box under the seasons panel"; "if there is no snow model, the toggle applies"). A plant with a
    model for snow (Lib › Plants › With snow) shows it whatever this says."""
    return bool(settings(project)["PlantsRidge"])
