"""A wind study of the project (0.103.0; `wind` for the record and the measures, `windfoam` for the OpenFOAM case).

A study is a row of Geo › Wind's list, kept in the IFC (`Ridge_Wind`'s `Studies`): its name, season (summer in leaf,
winter bare, the year), detail (Draft, Fine), height (4 ft by default, Fen 261220: "height should be adjustible, but
default to say 4'"), and the directions when the person set them (else from the wind rose). Everything it makes is in
the project's cache folder (`merge.cache_dir(...)/wind/<study>`): one OpenFOAM case a direction, and the results
(`results.npz`): the points, each direction's speed-up, and what is made of them with the season's hours. A direction
whose case was made from the same project is not run again (`windfoam.case_key`).

What is built from the project, in the state's own design (its phase): the ground (Ridge's own ground, sampled over
the
whole domain; beyond it the nearest of it); the buildings standing (`fromscan.shapes`: walls, roofs, windows, doors);
the trees and shrubs (their height and width at maturity, a crown from a third of the height up; evergreen when their
leaves never fall); the study's area (the project's area, the ground's own); the points: a grid at the height over the
ground, its spacing by the detail."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import wind, windfoam
from .pset_cache import cached_pset

STUDY_FIELDS = ("Name", "Season", "Detail", "HeightFt", "Directions", "Show")
SPACING = {"draft": 3.0, "fine": 1.5}  # m: the points' spacing
GROUND_CELL = {"draft": 4.0, "fine": 2.0}  # m: the ground's grid for the case
CROWN_FROM = 1.0 / 3.0  # a crown from this share of the plant's height up
LEAST_PLANT_FT = 4.0  # plants lower than this are left to the ground's roughness


@dataclass
class Result:
    """What a study made (in the project's units): the points (n, 3), the mean speed-up over the station's 10 m speed,
    the mean speed (mph), Lawson's comfort class and safety, the exposure class, the wind chill on the season's
    coldest
    windy hours (°F; nan for summer), the directions run [(degrees, weight)], and what it says."""

    points: np.ndarray
    ratio: np.ndarray
    mph: np.ndarray
    comfort: np.ndarray
    unsafe: np.ndarray
    exposure: np.ndarray
    chill_f: np.ndarray
    directions: list
    lines: list


# ---------------------------------------------------------------------------- settings


def settings(project) -> dict:
    p = cached_pset(project.ifc_project, wind.PSET) or {}
    try:
        studies = json.loads(p.get("Studies") or "[]")
    except ValueError:
        studies = []
    return {
        "Station": str(p.get("Station") or ""),
        "StationName": str(p.get("StationName") or ""),
        "FirstYear": int(p.get("FirstYear") or 0),
        "LastYear": int(p.get("LastYear") or 0),
        "Roughness": str(p.get("Roughness") or "scattered"),
        "Studies": studies if isinstance(studies, list) else [],
    }


def set_setting(project, key, value) -> None:
    if key == "Roughness" and value not in [k for k, _l, _z in wind.ROUGHNESS]:
        raise wind.WindError(f"The site's roughness is one of {', '.join(k for k, _l, _z in wind.ROUGHNESS)}")
    project.set_pset(project.ifc_project, wind.PSET, {key: value})


def studies(project) -> list:
    return settings(project)["Studies"]


def _put(project, rows) -> None:
    project.set_pset(project.ifc_project, wind.PSET, {"Studies": json.dumps(rows)})


def add_study(project, season: str = "summer", name: str = "") -> str:
    if season not in [k for k, _l, _m in wind.SEASONS]:
        raise wind.WindError(f"A season is one of {', '.join(k for k, _l, _m in wind.SEASONS)}")
    rows = studies(project)
    sid = uuid.uuid4().hex[:8]
    label = dict((k, label) for k, label, _m in wind.SEASONS)[season]
    rows.append({"id": sid, "Name": name or f"Wind, {label.lower()}", "Season": season, "Detail": "draft",
                 "HeightFt": wind.HEIGHT_FT, "Directions": ""})  # fmt: skip
    _put(project, rows)
    return sid


def study(project, sid) -> dict | None:
    return next((r for r in studies(project) if r.get("id") == sid), None)


def set_study(project, sid, key, value) -> None:
    rows = studies(project)
    row = next((r for r in rows if r.get("id") == sid), None)
    if row is None:
        raise wind.WindError("That study is gone")
    if key == "Season" and value not in [k for k, _l, _m in wind.SEASONS]:
        raise wind.WindError(f"A season is one of {', '.join(k for k, _l, _m in wind.SEASONS)}")
    if key == "Detail" and value not in windfoam.DETAIL:
        raise wind.WindError(f"Detail is one of {', '.join(windfoam.DETAIL)}")
    if key == "HeightFt":
        value = float(value)
        if not 0.5 <= value <= 200.0:
            raise wind.WindError("The height is between half a foot and 200 ft")
    if key == "Directions":
        value = ",".join(str(int(float(d)) % 360) for d in str(value).replace(" ", ",").split(",") if d.strip())
    if key not in STUDY_FIELDS:
        raise wind.WindError(f"A study has no {key}")
    row[key] = value
    _put(project, rows)


def remove_study(project, sid) -> bool:
    rows = studies(project)
    keep = [r for r in rows if r.get("id") != sid]
    if len(keep) == len(rows):
        return False
    _put(project, keep)
    return True


def folder(project, sid) -> Path | None:
    from . import merge

    if not getattr(project, "path", None):
        return None
    return merge.cache_dir(project.path) / "wind" / sid


# ---------------------------------------------------------------------------- from the project


def _m(project) -> float:
    return float(project.length_unit.metres)


def area_box(project) -> tuple:
    """The study's area: the project's area (the zones' property), else the ground's own extent; project units."""
    from . import zones

    try:
        poly = zones.property_area(zones.get(project))
    except Exception:  # (no zones yet)
        poly = None
    if poly is not None and not poly.is_empty:
        return tuple(poly.bounds)
    from .terrain import terrain_view, tile_size

    size = tile_size(project)
    keys = list(terrain_view(project, "base")) if size else []
    if not keys:
        raise wind.WindError("The project has no ground yet")
    k = np.array(keys, float)
    return (k[:, 0].min() * size, k[:, 1].min() * size, (k[:, 0].max() + 1) * size, (k[:, 1].max() + 1) * size)


def ground_grid(project, sid, xy0, xy1, cell_m) -> tuple:
    """The ground over a rectangle on a grid (metres): (xs, ys, z), the gaps beyond Ridge's ground filled with the
    nearest of it along each row and column (a flat edge round it)."""
    from .sampling import GradeSampler

    m = _m(project)
    n = max(int(math.ceil((xy1[0] - xy0[0]) / cell_m)), 2) + 1
    k = max(int(math.ceil((xy1[1] - xy0[1]) / cell_m)), 2) + 1
    xs, ys = np.linspace(xy0[0], xy1[0], n), np.linspace(xy0[1], xy1[1], k)
    gx, gy = np.meshgrid(xs / m, ys / m)
    z = GradeSampler(project, sid).sample(np.column_stack([gx.ravel(), gy.ravel()])).reshape(gx.shape) * m
    if not np.isfinite(z).any():
        raise wind.WindError("The ground isn't there round the study's area")
    for _ in range(2):  # (fill along rows, then columns, from the nearest known)
        for row in (z, z.T):
            for r in row:
                ok = np.isfinite(r)
                if ok.any() and not ok.all():
                    r[~ok] = np.interp(np.flatnonzero(~ok), np.flatnonzero(ok), r[ok])
    z[~np.isfinite(z)] = float(np.nanmean(z))
    return xs, ys, z


def build(project, sid_state, row, progress=None) -> windfoam.Study:
    """The study's geometry from the project (metres)."""
    from . import fromscan, phases, plantlife, plants, states, structures

    m = _m(project)
    detail = row.get("Detail") or "draft"
    season = row.get("Season") or "summer"
    x0, y0, x1, y1 = (v * m for v in area_box(project))
    pid = phases.phase_of_state(project, sid_state)
    # buildings standing
    bv, bt, n = [], [], 0
    for b in structures.buildings(project, sid_state):
        if structures.hidden(b) or not fromscan.standing(project, b, pid):
            continue
        for p in fromscan.shapes(project, b, sid_state):  # (0.105.24: as this design state has them)
            if p["kind"] == "opening" or not len(p["faces"]):
                continue
            v = np.asarray(p["verts"], float) * m
            f = [list(face) for face in p["faces"]]
            tris = [(face[0], face[i], face[i + 1]) for face in f for i in range(1, len(face) - 1)]
            bv.append(v)
            bt.append(np.asarray(tris, np.int64) + n)
            n += len(v)
    buildings = (np.vstack(bv), np.vstack(bt)) if bv else (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    # trees and shrubs, as they stand in this phase
    trees = []
    for el in plants.plants(project):
        if not states.visible(project, el, sid_state) or not plants.drawn(plants.status_in(project, el, pid)):
            continue
        t = plants.ifcopenshell.util.element.get_type(el)
        if t is None:
            continue
        h = float(plantlife.value(project, t, "MatureHeight")[0] or 0.0)
        w = float(plantlife.value(project, t, "MatureSpread")[0] or 0.0)
        if h * m < LEAST_PLANT_FT * 0.3048 or w <= 0:
            continue
        x, y, z = states.position(project, el, sid_state)
        if not (x0 - 50 <= x * m <= x1 + 50 and y0 - 50 <= y * m <= y1 + 50):
            continue
        lo, hi = plantlife.value(project, t, "LeafOut")[0], plantlife.value(project, t, "LeafFall")[0]
        trees.append(windfoam.Tree(x * m, y * m, z * m + h * m * CROWN_FROM, z * m + h * m, w * m / 2.0,
                                   evergreen=bool(lo) and lo == hi))  # fmt: skip
    # the points: a grid at the height over the ground
    sp = SPACING.get(detail, 3.0)
    px, py = np.meshgrid(np.arange(x0 + sp / 2, x1, sp), np.arange(y0 + sp / 2, y1, sp))
    from .sampling import GradeSampler

    gz = GradeSampler(project, sid_state).sample(np.column_stack([px.ravel(), py.ravel()]) / m) * m
    ok = np.isfinite(gz)
    height = float(row.get("HeightFt") or wind.HEIGHT_FT) * 0.3048
    points = np.column_stack([px.ravel()[ok], py.ravel()[ok], gz[ok] + height])
    z0 = dict((k, z) for k, _l, z in wind.ROUGHNESS).get(settings(project)["Roughness"], 0.25)
    st = windfoam.Study(ground=(np.zeros(2), np.zeros(2), np.zeros((2, 2))), buildings=buildings, trees=trees,
                        points=points, box=(x0, y0, x1, y1), z0=z0, season=season, detail=detail)  # fmt: skip
    # the ground over every direction's domain: the circle round them all
    st.ground = (np.array([x0, x1]), np.array([y0, y1]), np.zeros((2, 2)) + float(np.nanmean(gz)))
    h = windfoam.tallest(st)
    reach = max(windfoam.UPSTREAM, windfoam.DOWNSTREAM, windfoam.SIDES) * h + math.hypot(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    st.ground = ground_grid(project, sid_state, (cx - reach, cy - reach), (cx + reach, cy + reach),
                            GROUND_CELL.get(detail, 4.0))  # fmt: skip
    return st


# ---------------------------------------------------------------------------- running and combining


def directions_of(project, row, hours: wind.Hours) -> tuple:
    """[(degrees, weight)] and the share of the wind they bring: the person's when set, else from the rose."""
    r = wind.rose(hours)
    own = [float(d) for d in str(row.get("Directions") or "").split(",") if d.strip()]
    if not own:
        return wind.choose_directions(r)
    n = len(r.share)
    width = 360.0 / n
    weight = {d: 0.0 for d in own}
    for s in range(n):
        c = s * width
        near = min(own, key=lambda d: min((c - d) % 360, (d - c) % 360))
        weight[near] += float(r.share[s])
    return sorted(weight.items()), 1.0


def hours_by_direction(hours: wind.Hours, dirs) -> list:
    """Each direction run's hours' station speeds (m/s): every windy hour to the nearest direction run; the calms to
    none (they add to no exceedance)."""
    out = [[] for _ in dirs]
    angles = np.array([d for d, _w in dirs])
    ok = np.isfinite(hours.speed) & np.isfinite(hours.direction)
    for d, s in zip(hours.direction[ok], hours.speed[ok]):
        k = int(np.argmin(np.minimum((d - angles) % 360, (angles - d) % 360)))
        out[k].append(s)
    return [np.asarray(v, float) for v in out]


def combine(st: windfoam.Study, ratios: np.ndarray, dirs, hours: wind.Hours, season: str) -> Result:
    """The heat map and the measures from each direction's speed-ups (ratios (directions, points))."""
    w = np.array([wt for _d, wt in dirs], float)
    w = w / max(w.sum(), 1e-12)
    r = np.nan_to_num(ratios, nan=0.0)
    mean_ratio = (w[:, None] * r).sum(axis=0)
    by = hours_by_direction(hours, dirs)
    allsp = np.concatenate([b for b in by if len(b)]) if any(len(b) for b in by) else np.zeros(1)
    mean_station = float(np.mean(allsp))
    mph = mean_ratio * mean_station * 2.23694
    comfort, unsafe = wind.lawson(r, by)
    # the open field's speed-up at the same height: the exposure's yardstick
    height = float(np.median(st.points[:, 2] - np.interp(st.points[:, 0], st.ground[0], st.ground[2][0])))
    open_ratio = float(wind.to_site(1.0, max(height, 0.5), st.z0))
    exposure = wind.exposure_class(mean_ratio / max(open_ratio, 1e-9))
    chill = np.full(len(mean_ratio), np.nan)
    if season == "winter" and np.isfinite(hours.temp_c).any():
        cold = np.isfinite(hours.temp_c) & np.isfinite(hours.speed)
        t_f = hours.temp_c[cold] * 9 / 5 + 32
        sp = hours.speed[cold]
        k = t_f <= np.nanpercentile(t_f, 10)  # (the season's coldest tenth of its hours)
        chill = np.nanmean(wind.wind_chill_f(t_f[k][None, :], (mean_ratio[:, None] * sp[k][None, :]) * 2.23694),
                           axis=1)  # fmt: skip
    keep = ~np.isnan(ratios).all(axis=0)
    lines = [
        f"{len(dirs)} directions, {keep.sum():,} points; the station's mean wind {mean_station * 2.23694:.1f} mph"
    ]
    counts = {k: int((comfort[keep] == k).sum()) for k, _l, _ms in wind.LAWSON}
    lines.append("Comfort: " + ", ".join(f"{label.lower()} {100 * counts[k] / max(keep.sum(), 1):.0f}%"
                                         for k, label, _ms in wind.LAWSON))  # fmt: skip
    if unsafe[keep].any():
        lines.append(f"Unsafe gusts at {int(unsafe[keep].sum()):,} points (Lawson's safety)")
    return Result(st.points, mean_ratio, mph, comfort, unsafe, exposure, chill, list(dirs), lines)


@dataclass
class Plan:
    """A study ready to run (`prepare`): what it is built of, its directions, and the cases still to run (a direction
    run before on the same design is not run again). `run_cases` needs nothing of the project: it runs in the
    background while Ridge is used (overnight)."""

    study_id: str
    base: Path
    st: windfoam.Study
    dirs: list
    season: str
    hours: wind.Hours
    todo: list  # [(degrees, case folder)]
    metres: float


def prepare(project, sid_state, study_id, hours: wind.Hours, progress=None) -> Plan:
    """The study's geometry from the project, its directions, its cases written (those to run)."""
    row = study(project, study_id)
    if row is None:
        raise wind.WindError("That study is gone")
    base = folder(project, study_id)
    if base is None:
        raise wind.WindError("Save the project first: a study is kept in Ridge's cache folder for it")
    season = row.get("Season") or "summer"
    seasonal = wind.season_hours(hours, season)
    if not np.isfinite(seasonal.speed).any():
        raise wind.WindError("The station's record has no hours in this season: read more years, or another station")
    dirs, _share = directions_of(project, row, seasonal)
    if progress is not None:
        progress(0.1, "The study's ground, buildings and trees")
    st = build(project, sid_state, row)
    todo = []
    for deg, _w in dirs:
        case = base / f"from_{int(round(deg)):03d}"
        key = windfoam.case_key(st, deg)
        done = case / "ridge_case.txt"
        if (
            done.exists()
            and done.read_text(encoding="ascii").split("\n")[0] == key
            and (case / "ridge_done.txt").exists()
        ):
            continue
        windfoam.write_case(case, st, deg)
        todo.append((deg, case))
    return Plan(study_id, base, st, dirs, season, seasonal, todo, _m(project))


def run_cases(plan: Plan, progress=None, cancel=None, launcher=None) -> None:
    """OpenFOAM on each case still to run (in the background: nothing of the project is read)."""
    from .progress import Progress

    progress = Progress.of(progress)
    n = max(len(plan.todo), 1)
    for k, (deg, case) in enumerate(plan.todo):
        part = progress.part(k / n, (k + 1) / n)
        windfoam.run(case, launcher, progress=lambda f, what, d=deg, p=part: p(f, f"Wind from {d:.0f}°: {what}"),
                     cancel=cancel)  # fmt: skip
        (case / "ridge_done.txt").write_text("done\n", encoding="ascii")
    progress(1.0, "OpenFOAM done")


def finish(plan: Plan) -> Result:
    """Each direction's speed-ups read back and combined with the season's hours; kept in results.npz."""
    ratios = [windfoam.ratios(plan.base / f"from_{int(round(deg)):03d}", plan.st, deg) for deg, _w in plan.dirs]
    res = combine(plan.st, np.vstack(ratios), plan.dirs, plan.hours, plan.season)
    res.points = res.points / plan.metres
    np.savez_compressed(plan.base / "results.npz", points=res.points, ratio=res.ratio, mph=res.mph,
                        comfort=res.comfort.astype(str), unsafe=res.unsafe, exposure=res.exposure.astype(str),
                        chill_f=res.chill_f, directions=np.array(plan.dirs), lines=np.array(res.lines))  # fmt: skip
    return res


def run(project, sid_state, study_id, hours: wind.Hours, progress=None, cancel=None, launcher=None) -> Result:
    """A study run start to end, in the foreground (the tests; the apps run run_cases in the background)."""
    plan = prepare(project, sid_state, study_id, hours)
    run_cases(plan, progress, cancel, launcher)
    return finish(plan)


def result(project, study_id) -> Result | None:
    """A study's results as last run (None when it hasn't been)."""
    base = folder(project, study_id)
    path = base / "results.npz" if base is not None else None
    if path is None or not path.exists():
        return None
    d = np.load(path, allow_pickle=False)
    return Result(d["points"], d["ratio"], d["mph"], d["comfort"].astype(object), d["unsafe"],
                  d["exposure"].astype(object), d["chill_f"], [tuple(x) for x in d["directions"]],
                  [str(x) for x in d["lines"]])  # fmt: skip


# ---------------------------------------------------------------------------- the heat map's colours (both apps)

COMFORT_RGBA = {"sitting": (0.18, 0.55, 0.85, 1.0), "standing": (0.35, 0.75, 0.45, 1.0),
                "strolling": (0.95, 0.85, 0.30, 1.0), "walking": (0.95, 0.55, 0.20, 1.0),
                "uncomfortable": (0.85, 0.20, 0.20, 1.0)}  # fmt: skip
EXPOSURE_RGBA = {"sheltered": (0.30, 0.65, 0.35, 1.0), "moderate": (0.95, 0.80, 0.30, 1.0),
                 "exposed": (0.85, 0.30, 0.20, 1.0)}  # fmt: skip
RAMP = ((0.0, (0.17, 0.32, 0.75)), (0.35, (0.20, 0.70, 0.75)), (0.6, (0.95, 0.85, 0.30)), (1.0, (0.85, 0.20, 0.20)))


def _ramp(t) -> np.ndarray:
    t = np.clip(np.asarray(t, float), 0.0, 1.0)
    xs = [a for a, _c in RAMP]
    return np.column_stack([np.interp(t, xs, [c[k] for _a, c in RAMP]) for k in range(3)] + [np.ones(len(t))])


def colours(res: Result, show: str) -> tuple:
    """(each point's RGBA (n, 4), a legend [(label, RGBA)]) for what a study's heat map shows (panel.WIND_SHOW)."""
    n = len(res.points)
    if show == "comfort":
        label = dict((k, lab) for k, lab, _ms in wind.LAWSON) | {wind.UNCOMFORTABLE[0]: wind.UNCOMFORTABLE[1]}
        rgba = np.array([COMFORT_RGBA.get(str(c), (0.5, 0.5, 0.5, 1.0)) for c in res.comfort])
        return rgba, [(label[k], COMFORT_RGBA[k]) for k in COMFORT_RGBA]
    if show == "safety":
        rgba = np.where(np.asarray(res.unsafe, bool)[:, None], (0.85, 0.10, 0.10, 1.0), (0.80, 0.80, 0.80, 0.25))
        return rgba, [("Unsafe gusts", (0.85, 0.10, 0.10, 1.0)), ("Safe", (0.80, 0.80, 0.80, 0.25))]
    if show == "exposure":
        rgba = np.array([EXPOSURE_RGBA.get(str(c), (0.5, 0.5, 0.5, 1.0)) for c in res.exposure])
        return rgba, [(k.title(), v) for k, v in EXPOSURE_RGBA.items()]
    if show == "chill":
        v = np.asarray(res.chill_f, float)
        if not np.isfinite(v).any():
            return np.tile((0.6, 0.6, 0.6, 0.3), (n, 1)), [("No wind chill (a summer study)", (0.6, 0.6, 0.6, 0.3))]
        lo, hi = float(np.nanmin(v)), float(np.nanmax(v))
        rgba = _ramp(1.0 - (v - lo) / max(hi - lo, 1e-9))  # (colder: redder)
        return rgba, [(f"{hi:.0f} °F", tuple(_ramp([0.0])[0])), (f"{lo:.0f} °F", tuple(_ramp([1.0])[0]))]
    v = np.asarray(res.mph, float)
    hi = max(float(np.nanpercentile(v, 99)) if np.isfinite(v).any() else 1.0, 1e-6)
    return _ramp(v / hi), [("0 mph", tuple(_ramp([0.0])[0])), (f"{hi:.0f} mph", tuple(_ramp([1.0])[0]))]


def spacing(project, study_id) -> float:
    """The study's points' spacing, in project units (the heat map's square)."""
    row = study(project, study_id) or {}
    return SPACING.get(row.get("Detail") or "draft", 3.0) / _m(project)
