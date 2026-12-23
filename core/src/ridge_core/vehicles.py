"""Vehicles and the path they sweep along an Alignment (0.105.29, Fen 261222: "normal car or personal truck, and
then a fire truck ... find the codes ... where do you propose to put this vehicle": Lib › Vehicles, and a Vehicle
on each Alignment, shown with the rail preview).

A vehicle is a few lengths: how long and wide it is, its wheelbase, how far its body reaches ahead of its front
axle, and the tightest turn it makes (the radius its inside rear sweeps, and the radius its outside front corner
sweeps). Two come with Ridge and can be changed, and more can be added:

- a passenger car, AASHTO's design vehicle P (A Policy on Geometric Design of Highways and Streets): 19 ft long,
  7 ft wide, 11 ft wheelbase, 3 ft front overhang; minimum inside radius 14.4 ft, its outside front corner 25.5 ft;
- a fire apparatus, as the fire codes ask of an access road (International Fire Code Appendix D, NFPA 1 Chapter
  18: an unobstructed width of 20 ft; the turning radius is the fire official's, commonly 28 ft inside and 48 ft
  outside): 40 ft long, 8.5 ft wide. Its wheelbase and overhang are worked out from those radii. The local fire
  official's own numbers come first: type them in.

The sweep (`sweep`): the vehicle is driven along the Alignment's graded line with the middle of its front axle on
the line; its rear axle follows as a trailer's does (each step it is pulled straight toward the front axle, its
wheelbase behind it); the body is a rectangle on those two axles. The ground it covers is all those rectangles
together. Against the Alignment's own base (its travelled way) that says where the vehicle leaves it and by how
much, and where the line turns tighter than the vehicle can steer. Display and a note only: nothing is graded
from it.
"""

from __future__ import annotations

import json
import math
import uuid

import numpy as np
import shapely

from .pset_cache import cached_pset

KEY = (
    "Vehicles"  # in Ridge_Project: JSON [{id, name, length, width, wheelbase, front, inside, outside}], project units
)
PSET = "Ridge_Vehicle"  # on an Alignment: {"Vehicle": id}
LENGTHS = ("length", "width", "wheelbase", "front", "inside", "outside")
FIRE_WIDTH_FT = 20.0  # the unobstructed width the fire codes ask of an access road (IFC 503.2.1, NFPA 1 18.2.3.5.1.1)
DEAD_END_FT = 150.0  # a dead end longer than this needs a turnaround (IFC 503.2.5, D103.4)
STEP_FT = 1.0  # how far the vehicle is moved between the places its body is drawn


def _derived(width, inside, outside) -> float:
    """Wheelbase plus front overhang of a vehicle whose inside rear sweeps `inside` and whose outside front corner
    sweeps `outside` at full lock: outside² = (inside + width)² + (wheelbase + front)²."""
    return math.sqrt(max(outside**2 - (inside + width) ** 2, 0.0))


def defaults(ft: float = 1.0) -> list:
    """Ridge's two vehicles, in project units (ft: a foot in them)."""
    reach = _derived(8.5, 28.0, 48.0)  # (31.2 ft)
    rows = [
        {"id": "car", "name": "Passenger car (AASHTO P)", "length": 19.0, "width": 7.0, "wheelbase": 11.0,
         "front": 3.0, "inside": 14.4, "outside": 25.5},
        {"id": "fire", "name": "Fire apparatus (IFC D / NFPA 1)", "length": 40.0, "width": 8.5,
         "wheelbase": round(reach * 0.75, 1), "front": round(reach * 0.25, 1), "inside": 28.0, "outside": 48.0},
    ]  # fmt: skip
    return [{**r, **{k: round(r[k] * ft, 3) for k in LENGTHS}} for r in rows]


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def vehicles(project) -> list:
    """The project's vehicles (Ridge's two until the list is changed)."""
    try:
        got = json.loads((cached_pset(project.ifc_project, "Ridge_Project") or {}).get(KEY) or "null")
    except (TypeError, ValueError):
        got = None
    if not isinstance(got, list):
        return defaults(_ft(project))
    out = []
    for r in got:
        try:
            out.append({"id": str(r["id"]), "name": str(r["name"]), **{k: float(r[k]) for k in LENGTHS}})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _write(project, rows) -> None:
    project.set_pset(project.ifc_project, "Ridge_Project", {KEY: json.dumps(rows)})


def get(project, ident) -> dict | None:
    return next((v for v in vehicles(project) if v["id"] == str(ident)), None)


def add(project, name: str = "") -> str:
    """A new vehicle, a copy of the passenger car to change. Returns its id."""
    rows = vehicles(project)
    names = {v["name"] for v in rows}
    base = name or "Vehicle"
    n, new = 2, base
    while new in names:
        new, n = f"{base} {n}", n + 1
    ident = uuid.uuid4().hex[:10]
    rows.append({**defaults(_ft(project))[0], "id": ident, "name": new})
    _write(project, rows)
    return ident


def rename(project, ident, name) -> bool:
    rows = vehicles(project)
    v = next((x for x in rows if x["id"] == str(ident)), None)
    name = str(name or "").strip()
    if v is None or not name or v["name"] == name:
        return False
    if any(x["name"] == name for x in rows):
        raise ValueError(f"There is a vehicle called {name} already")
    v["name"] = name
    _write(project, rows)
    return True


def set_value(project, ident, key, value) -> None:
    if key not in LENGTHS:
        raise KeyError(key)
    rows = vehicles(project)
    v = next((x for x in rows if x["id"] == str(ident)), None)
    if v is None:
        raise ValueError("That vehicle is not in the project")
    x = float(value)
    if x <= 0:
        raise ValueError("A vehicle's lengths are above 0")
    new = {**v, key: x}
    if new["outside"] <= new["inside"] + new["width"]:
        raise ValueError("Its outside radius is more than its inside radius and its width together")
    if new["wheelbase"] + new["front"] > new["length"]:
        raise ValueError("Its wheelbase and front overhang together are no longer than the vehicle")
    v[key] = x
    _write(project, rows)


def remove(project, ident) -> str:
    """A vehicle taken off the list; the Alignments that had it have none. Returns what to say."""
    from . import grading

    rows = vehicles(project)
    v = next((x for x in rows if x["id"] == str(ident)), None)
    if v is None:
        raise ValueError("That vehicle is not in the project")
    rows.remove(v)
    _write(project, rows)
    had = [el for el in grading.elements(project) if of(el) == v["id"]]
    for el in had:
        project.set_pset(el, PSET, {"Vehicle": None})
    return f"{v['name']} removed" + (f"; {len(had)} Alignment{'s' if len(had) != 1 else ''} had it" if had else "")


def of(el) -> str:
    """The vehicle (its id) an Alignment is checked for, "" for none."""
    return str((cached_pset(el, PSET) or {}).get("Vehicle") or "")


def set_of(project, el, ident) -> None:
    ident = str(ident or "")
    if ident and get(project, ident) is None:
        raise ValueError("That vehicle is not in the project")
    project.set_pset(el, PSET, {"Vehicle": ident or None})


def signature(project, el) -> str:
    """What an Alignment's vehicle check depends on beside its line and base (for the preview's cache)."""
    v = get(project, of(el)) if of(el) else None
    return "" if v is None else repr(sorted(v.items()))


# ---------------------------------------------------------------------------------------- the sweep


def _resample(xy, step):
    seg = np.hypot(*np.diff(xy, axis=0).T)
    keep = np.r_[True, seg > 1e-9]
    xy = xy[keep]
    seg = np.hypot(*np.diff(xy, axis=0).T)
    along = np.r_[0.0, np.cumsum(seg)]
    if along[-1] <= 0:
        return xy, along
    at = np.linspace(0.0, along[-1], max(int(math.ceil(along[-1] / step)), 1) + 1)
    return np.column_stack([np.interp(at, along, xy[:, 0]), np.interp(at, along, xy[:, 1])]), at


def min_front_radius(v) -> float:
    """The tightest circle the middle of the front axle can follow: the rear axle's middle on inside + width / 2,
    the front axle a wheelbase ahead of it."""
    return math.hypot(v["inside"] + v["width"] / 2.0, v["wheelbase"])


def sweep(line_xy, v, step: float = 1.0, base=None) -> dict:
    """A vehicle driven along a line ((n, 2) local, open), its front axle on it. Returns {"swept": the ground its
    body covers (Polygon), "over": the part of that outside `base` (a Polygon of the travelled way; None: not
    compared), "over_by": the furthest it leaves the base, "over_at": the distance along the line where,
    "tight": [(distance along the line, the line's radius there)] where it turns tighter than the vehicle steers,
    "need": that radius}."""
    xy, along = _resample(np.asarray(line_xy, float)[:, :2], step)
    out = {"swept": None, "over": None, "over_by": 0.0, "over_at": None, "tight": [], "need": min_front_radius(v)}
    if len(xy) < 2:
        return out
    wb, half = v["wheelbase"], v["width"] / 2.0
    rear_oh = max(v["length"] - v["wheelbase"] - v["front"], 0.0)
    t0 = (xy[1] - xy[0]) / np.hypot(*(xy[1] - xy[0]))
    rear = xy[0] - wb * t0
    boxes, last, first = [], None, None
    for f in xy:
        d = f - rear
        n = float(np.hypot(*d))
        h = d / n if n > 1e-9 else t0
        rear = f - wb * h
        side = np.array([-h[1], h[0]]) * half
        a, b = rear - rear_oh * h, f + v["front"] * h
        box = np.array([a + side, b + side, b - side, a - side])
        if last is not None:  # (the ground between two places, too: no gaps on a turn)
            boxes.append(shapely.MultiPoint(np.vstack([last, box])).convex_hull)
        else:
            first = box
        last = box
    swept = shapely.union_all(boxes) if boxes else shapely.Polygon(last)
    out["swept"] = swept
    k = max(int(round(5.0 * STEP_FT / max(step, 1e-9))), 1)  # (over a few steps: a drawn line's corners are not one)
    if len(xy) >= 2 * k + 1:  # where the line itself turns tighter than the front axle can follow
        p0, p1, p2 = xy[: -2 * k], xy[k:-k], xy[2 * k :]
        a, b, c = (np.hypot(*(p1 - p0).T), np.hypot(*(p2 - p1).T), np.hypot(*(p2 - p0).T))
        area = np.abs((p1[:, 0] - p0[:, 0]) * (p2[:, 1] - p0[:, 1]) - (p1[:, 1] - p0[:, 1]) * (p2[:, 0] - p0[:, 0]))
        with np.errstate(divide="ignore", invalid="ignore"):
            radius = np.where(area > 1e-12, a * b * c / (2.0 * area), np.inf)
        tight = np.flatnonzero(radius < out["need"] * 0.98)
        if len(tight):  # (one a bend: its tightest place)
            groups = np.split(tight, np.flatnonzero(np.diff(tight) > 1) + 1)
            out["tight"] = [(float(along[g[np.argmin(radius[g])] + k]), float(radius[g].min())) for g in groups]
    if base is not None and not base.is_empty:
        # (where it stands at the line's two ends, its body reaching past them, is not leaving the way)
        ends = shapely.union_all([shapely.Polygon(first).buffer(half), shapely.Polygon(last).buffer(half)])
        over = swept.difference(shapely.union_all([base.buffer(1e-6), ends]))
        if not over.is_empty and over.area > 1e-6:
            out["over"] = over
            edge = base.exterior if base.geom_type == "Polygon" else base.boundary
            pts = np.array([c for g in shapely.get_parts(over) for c in g.exterior.coords])
            far = shapely.distance(edge, shapely.points(pts))
            k = int(np.argmax(far))
            out["over_by"] = float(far[k])
            out["over_at"] = float(along[int(np.argmin(np.hypot(*(xy - pts[k]).T)))])
    return out


def said(project, v, got, start_station: float = 0.0, dead_end: float | None = None) -> str:
    """What a sweep found, in a line."""
    ft = _ft(project)
    u = "m" if project.length_unit.is_metric else "ft"

    def sta(d):
        return f"{start_station + d:,.0f}"

    parts = []
    if got["over"] is not None and got["over_by"] > 0.05 * ft:
        parts.append(f"leaves the travelled way by up to {got['over_by']:.1f} {u} near station {sta(got['over_at'])}")
    for d, r in got["tight"][:3]:
        parts.append(f"the turn near station {sta(d)} is too tight (radius {r:.0f} {u}; it needs {got['need']:.0f})")
    if len(got["tight"]) > 3:
        parts.append(f"and {len(got['tight']) - 3} more turns too tight")
    text = f"{v['name']}: " + ("; ".join(parts) if parts else "fits the travelled way and its turns")
    if v["id"] == "fire" and dead_end is not None and dead_end > DEAD_END_FT * ft:
        text += (f". A dead end over {DEAD_END_FT * ft:,.0f} {u} needs a turnaround (IFC 503.2.5, Appendix D): "
                 "Turnaround, in its options, adds one at its end")  # fmt: skip
    return text


# ---------------------------------------------------------------------------------------- turnarounds

TURNAROUNDS = (("hammerhead", "Hammerhead (120 ft)"), ("y", "Y (60 ft arms)"), ("culdesac", "Cul-de-sac (96 ft)"))


def turnaround(kind: str, end_xy, direction, ft: float = 1.0, width: float | None = None):
    """A turnaround's outline at the end of an Alignment (IFC Appendix D, figure D103.1): `end_xy` the end of the
    line, `direction` the way it was heading there. hammerhead: a bar 120 ft long and 20 ft wide across the end;
    y: two arms 60 ft long, 20 ft wide, at 45° either side; culdesac: a circle 96 ft across, its near edge at the
    end. Lengths in project units (ft: a foot in them). Returns a Polygon."""
    d = np.asarray(direction, float)[:2]
    d = d / np.hypot(*d)
    n = np.array([-d[1], d[0]])
    e = np.asarray(end_xy, float)[:2]
    w = (width if width is not None else FIRE_WIDTH_FT * ft) / 2.0
    if kind == "hammerhead":
        bar = 60.0 * ft
        pts = [e + n * bar, e + n * bar + d * 2 * w, e - n * bar + d * 2 * w, e - n * bar]
        return shapely.Polygon(pts).union(shapely.Polygon([e - d * w + n * w, e + d * w + n * w, e + d * w - n * w,
                                                           e - d * w - n * w]))  # fmt: skip
    if kind == "y":
        arms = []
        for sign in (1.0, -1.0):
            a = (d + sign * n) / math.sqrt(2.0)
            arms.append(shapely.LineString([e, e + a * 60.0 * ft]).buffer(w, cap_style="flat"))
        return shapely.union_all([*arms, shapely.Point(e).buffer(w * 1.5)])
    if kind == "culdesac":
        return shapely.Point(e + d * 48.0 * ft).buffer(48.0 * ft, quad_segs=16)
    raise KeyError(kind)
