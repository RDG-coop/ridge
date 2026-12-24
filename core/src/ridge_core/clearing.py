"""Clearing (0.31, Fen 261205: "So we have these point clouds of forests, and often we need to clear areas.
Id like to bring in the concept of 'clearing' ... draw a polygon onto the terrain to remove the trees and
point cloud from that area ... remove the trees where the trunk hits within the polygon").

A clearing is a polygon at a phase, and the plant types it clears (Tree, Shrub, Forb, Grass: Fen, "you can
select clearing by type too, so it could just be trees and not shrubs ... It would also apply to point
cloud"). From its phase on:

* every plant of those types whose trunk (its origin) is inside, and that is there at that phase, is
  removed: the same as a Remove event in that phase (plants.status_in reads it). Nothing is written on the
  plants (one-way derived data): move or reshape the clearing and the plants it takes change with it. A
  plant given its own event in that phase keeps it; a plant planted in a later phase is not touched;
* the point clouds' vegetation of those types inside is not drawn (the scan files are never touched):
  ASPRS classes 5 (high vegetation: trees), 4 (medium: shrubs), 3 (low: forbs and grasses), and points
  with no class (0, 1) whenever it clears anything. Ground, buildings and water stay.

In the IFC (Civil 3D has no clearing object; IFC neither): an IfcAnnotation (USERDEFINED, "Ridge
clearing") with its outline as a FootPrint curve set, the way a Planting Area keeps its outline, and
Ridge_Clearing (Phase, Types). Topsoil stripping (IFC's IfcEarthworksCut TOPSOILREMOVAL) is not part of it
(Fen: "You dont need to do the topsoil clearing").
"""

from __future__ import annotations

import contextlib
import json

import ifcopenshell.api
import numpy as np
import shapely

from . import states
from .pset_cache import cached_pset

KIND = "Clearing"
PSET = "Ridge_Clearing"
TYPES = ("Tree", "Shrub", "Forb", "Grass")
CLASSES = {"Tree": (5,), "Shrub": (4,), "Forb": (3,), "Grass": (3,)}  # ASPRS vegetation classes by type
UNCLASSED = (0, 1)  # never classified / unassigned: cleared whenever anything is


class ClearingError(ValueError):
    pass


# 0.93.0 (Fen 261217, Solar Clearing; ridge_core.solarclearing): a clearing is of a kind: an area (everything of its
# types inside) or solar (the trees it chose, or the person ticked, to let the sun in; anywhere, of any phase before)
KIND_AREA, KIND_SOLAR = "area", "solar"
KINDS = ((KIND_AREA, "Area"), (KIND_SOLAR, "Solar"))
# (0.105.15, Fen 261222: a time-of-day window: only the sun between FromHour and ToHour counts; solar time)
SOLAR_DEFAULTS = {
    "FromMonth": 4,
    "ToMonth": 9,
    "SunHours": 6.0,
    "FromHour": 0.0,
    "ToHour": 24.0,
    "TreeHeight": 0.0,
    "Reach": 0.0,  # (0.105.19) how far the sun's path goes from the clearing, project units; 0: worked out
}  # (TreeHeight, project units: the flat banana's tree; 0: 400 ft)


# 0.105.40 (Fen 261223: "there is the 'hours of the sun' and then there is the sun from and to. Are these two
# separate options that need a toggle between them? If so, can you add that?"): they were both read at once (so many
# hours round noon, inside the window). Now one or the other, chosen: so many hours a day round noon, or from an hour
# to an hour.
SUN_BY = (("hours", "Hours a day (round noon)"), ("window", "From an hour to an hour"))
# The Secondary sun (Fen 261223: "a 'Secondary' Carrot, that has those same five features... and they dont impact the
# clearing or the solar banana, but they draw a separate second preview line ... I could see the January through
# december, but then also ... another line transposed for say May Thru Sept"): its own months and hours, drawn only
SECONDARY_DEFAULTS = {"FromMonth": 5, "ToMonth": 9, "SunHours": 6.0, "FromHour": 0.0, "ToHour": 24.0}
SEC = "Sec"  # (its settings' names: the primary's with this before them)


# 0.105.43 (Fen 261223: "how much sun is actually needed and what the trade-offs are for less hours ... a sliding
# scale of what hours are available when and at what season"; "a pull down before the options with the way it's done
# now, and then also your alternative versions"; "make sure that the options as they exist now are available by
# default"): how a solar clearing measures its sun. "hours": hours of direct sun, as it always did (the default).
# "access": solar access, the share of the sun's energy that reaches it (`sunenergy`): an hour near noon counts for
# more than one near sunrise, by the beam's strength and the angle it strikes the surface at.
MEASURES = (("hours", "Hours of sun"), ("access", "Solar access (the sun's energy)"))
ACCESS_DEFAULTS = {"AccessTarget": 80.0, "AccessSurface": "plane", "Weather": "clear"}


def measure_of(el) -> str:
    if isinstance(el, _Held):
        return str(el.solar.get("Measure") or "hours")
    m = str((cached_pset(el, PSET) or {}).get("Measure") or "hours")
    return m if m in dict(MEASURES) else "hours"


def energy_settings(el) -> dict:
    """A solar clearing's energy settings, whichever way it measures: {Measure, AccessTarget (percent),
    AccessSurface, Weather}."""
    from . import sunenergy

    p = {} if isinstance(el, _Held) else (cached_pset(el, PSET) or {})
    surface = str(p.get("AccessSurface") or ACCESS_DEFAULTS["AccessSurface"])
    weather = str(p.get("Weather") or ACCESS_DEFAULTS["Weather"])
    return {
        "Measure": measure_of(el),
        "AccessTarget": min(max(_num(p.get("AccessTarget"), ACCESS_DEFAULTS["AccessTarget"]), 0.0), 100.0),
        "AccessSurface": surface if surface in dict(sunenergy.SURFACES) else ACCESS_DEFAULTS["AccessSurface"],
        "Weather": weather if weather in dict(sunenergy.WEATHERS) else ACCESS_DEFAULTS["Weather"],
    }


def _sun_by(p: dict, prefix: str = "") -> str:
    """How a clearing's sun is asked for: as kept, or (a file from before 0.105.40, which read both at once) the
    one that was deciding it: the hours, when those hours round noon lie inside the window."""
    by = str(p.get(prefix + "SunBy") or "")
    if by in dict(SUN_BY):
        return by
    a = _num(p.get(prefix + "FromHour"), 0.0)
    b = _num(p.get(prefix + "ToHour"), 24.0)
    if (a <= 0.0 and b >= 24.0) or b <= a:
        return "hours"
    h = _num(p.get(prefix + "SunHours"), 6.0)
    return "hours" if 12.0 - h / 2.0 >= a - 1e-9 and 12.0 + h / 2.0 <= b + 1e-9 else "window"


def _num(v, default: float) -> float:
    try:
        return float(v) if v not in (None, "") else float(default)
    except (TypeError, ValueError):
        return float(default)


def secondary_settings(el) -> dict:
    """The Secondary sun of a solar clearing: {FromMonth, ToMonth, SunHours, FromHour, ToHour, SunBy}."""
    p = cached_pset(el, PSET) or {}
    out = dict(SECONDARY_DEFAULTS)
    for k in ("FromMonth", "ToMonth"):
        if p.get(SEC + k) not in (None, ""):
            out[k] = min(max(int(p[SEC + k]), 1), 12)
    for k in ("SunHours", "FromHour", "ToHour"):
        out[k] = min(max(_num(p.get(SEC + k), out[k]), 0.0), 24.0)
    out["SunBy"] = _sun_by(p, SEC)
    return out


def secondary_shown(el) -> bool:
    """Whether a solar clearing's Secondary line on the ground is drawn (`secondary_limit`). 0.105.45 (Fen 261223:
    "the line that I was looking for was the one on the ground, not the solar banana. Just a second rail preview
    type line on the ground showing the second option. Might as well keep the banana as a separate toggle"): until
    then this switched the Secondary's banana lines, which now have a switch of their own."""
    return bool((cached_pset(el, PSET) or {}).get("ShowSecondary"))


def secondary_banana_shown(el) -> bool:
    """Whether the Secondary sun's banana lines are drawn (0.105.45: a switch of their own)."""
    return bool((cached_pset(el, PSET) or {}).get("ShowSecondaryBanana"))


def secondary_asks(el) -> str:
    """What the Secondary's line on the ground was worked out for: what the clearing asks, and the Secondary's own
    months and hours. Kept with the line (`SecFor`), so Refresh knows when to work it out again."""
    import hashlib

    said = (asks(el), sorted(secondary_settings(el).items()))
    return hashlib.sha1(json.dumps(said, default=str).encode()).hexdigest()[:16]


def secondary_limit(project, el):
    """The Secondary sun's limit of clearing: the line round the clearing and the trees it would cut were its sun
    the Secondary's, as last worked out at Refresh (None: not shown, not worked out yet, or it would cut nothing
    outside the clearing). Looked at only: nothing is cleared by it."""
    if kind_of(el) != KIND_SOLAR or not secondary_shown(el):
        return None
    wkt = (cached_pset(el, PSET) or {}).get("SecLimit")
    if not wkt:
        return None
    try:
        g = shapely.from_wkt(str(wkt))
    except shapely.errors.ShapelyError:
        return None
    return g if g.geom_type == "Polygon" and not g.is_empty else None


def secondary_stale(el) -> bool:
    """Whether the Secondary's line must be worked out (again): shown, and worked out for other settings or never."""
    return (kind_of(el) == KIND_SOLAR and secondary_shown(el)
            and str((cached_pset(el, PSET) or {}).get("SecFor") or "") != secondary_asks(el))  # fmt: skip


def solar_asked(el, secondary: bool = False) -> dict:
    """What a solar clearing asks of the sun, as the working-out reads it: `solar_settings` (or, secondary, the
    Secondary sun's months and hours with the clearing's own tree height and reach), with the one way of asking not
    chosen taken out: by hours, the whole day is open; by a window, the hours wanted are the window's length."""
    s = solar_settings(el)
    if secondary:
        s = {**s, **secondary_settings(el)}
        for k in ("Measure", "AccessTarget", "AccessSurface", "Weather"):
            s.pop(k, None)  # (the Secondary is in hours of sun, whatever the clearing's own measure)
    by = s.pop("SunBy", "hours")
    if s.get("Measure") == "access" and not secondary:
        # (0.105.43: energy is counted over every hour the sun is up: each weighs what it gives)
        s["FromHour"], s["ToHour"], s["SunHours"] = 0.0, 24.0, 24.0
    elif by == "window":
        w = window_of(s)
        s["SunHours"] = 24.0 if w is None else float(w[1] - w[0])
    else:
        s["FromHour"], s["ToHour"] = 0.0, 24.0
    return s


def hours_wanted(el) -> float:
    """The hours of sun a day a solar clearing asks for (by a window: its length)."""
    return float(solar_asked(el)["SunHours"])


# 0.105.28, experimental (Fen 261222: "one clearing following the hardscape with a buffer (5 ft default), a list with
# a checkbox and buffer per piece; for Solar each piece gets its own sun"): a clearing that follows a hardscape: its
# outline is that hardscape's, a buffer wider, made again at every Refresh. Each hardscape has a clearing of its
# own (a row of the list, with its checkbox and its buffer), so a solar one has its own sun and banana.
FOLLOW_BUFFER_FT = 5.0


def follows(el) -> str:
    """The hardscape (its GlobalId) a clearing's outline follows, "" when it is its own."""
    if isinstance(el, _Held):
        return ""
    return str((cached_pset(el, PSET) or {}).get("Follows") or "")


def buffer_of(project, el) -> float:
    """How far past its hardscape a following clearing reaches (project units; 5 ft unless it says)."""
    v = (cached_pset(el, PSET) or {}).get("Buffer")
    return float(v) if v not in (None, "") else FOLLOW_BUFFER_FT * 0.3048 / project.length_unit.metres


def followed_outline(project, el, sid):
    """The outline a following clearing should have now: its hardscape's, its buffer wider (one polygon: the
    largest part). None when its hardscape is not in the state, or can't be worked out."""
    from . import hardscape

    h = project.model.by_guid(follows(el)) if follows(el) else None
    if h is None or h not in hardscape.elements(project, sid):
        return None
    try:
        shape = hardscape.footprint(project, h, sid)
    except hardscape.HardscapeError:
        return None
    if shape is None or shape.is_empty:
        return None
    out = shapely.make_valid(shape.buffer(buffer_of(project, el), join_style="mitre", mitre_limit=2.0))
    if out.geom_type != "Polygon":
        out = max(shapely.get_parts(out), key=lambda q: q.area)
    return out if out.geom_type == "Polygon" and out.area > 0 else None


def kind_of(el) -> str:
    if isinstance(el, _Held):
        return el.kind
    k = str((cached_pset(el, PSET) or {}).get("Kind") or KIND_AREA)
    return k if k in dict(KINDS) else KIND_AREA


def set_kind(project, el, kind: str) -> None:
    if kind not in dict(KINDS):
        raise ClearingError(f"A clearing is {' or '.join(dict(KINDS).values())}, not {kind!r}")
    if kind_of(el) != kind:
        values = {"Kind": kind}
        if kind == KIND_SOLAR:
            p = cached_pset(el, PSET) or {}
            values.update({k: v for k, v in SOLAR_DEFAULTS.items() if p.get(k) in (None, "")})
        project._set_pset(el, PSET, values)
        _CACHE.clear()


def solar_settings(el) -> dict:
    if isinstance(el, _Held):
        return dict(el.solar)
    p = cached_pset(el, PSET) or {}
    out = dict(SOLAR_DEFAULTS)
    for k in ("FromMonth", "ToMonth"):
        if p.get(k) not in (None, ""):
            out[k] = min(max(int(p[k]), 1), 12)
    if p.get("SunHours") not in (None, ""):
        out["SunHours"] = min(max(float(p["SunHours"]), 0.0), 24.0)
    for k in ("FromHour", "ToHour"):
        if p.get(k) not in (None, ""):
            out[k] = min(max(float(p[k]), 0.0), 24.0)
    if p.get("TreeHeight") not in (None, ""):
        out["TreeHeight"] = max(float(p["TreeHeight"]), 0.0)
    if p.get("Reach") not in (None, ""):
        out["Reach"] = max(float(p["Reach"]), 0.0)
    out["SunBy"] = _sun_by(p)  # (0.105.40: by hours a day, or by a window)
    if measure_of(el) == "access":  # (0.105.43: only when it measures energy, so one that counts hours asks what
        out.update(energy_settings(el))  # it always did and is not worked out again for nothing)
    return out


def off_ground(project, xyz, ft: float, ground=None) -> np.ndarray:
    """Which points ((n, 3) local) of a cloud stand clear of the ground under them (solarclearing.OFF_GROUND_FT):
    the ones a sun path can take. All of them where there is no terrain to say."""
    from . import states
    from .sampling import GradeSampler
    from .solarclearing import OFF_GROUND_FT

    xyz = np.atleast_2d(np.asarray(xyz, float))
    if not len(xyz):
        return np.zeros(0, bool)
    try:
        g = np.asarray(GradeSampler(project, states.BASE).sample(xyz[:, :2]) if ground is None else ground, float)
    except Exception:  # noqa: BLE001
        return np.ones(len(xyz), bool)
    return ~np.isfinite(g) | (xyz[:, 2] >= g + OFF_GROUND_FT * ft)


def asks(el) -> str:
    """What a solar clearing asks, as a short hash: its outline, its months, hours and window, its phase. Kept with
    what was worked out (`WorkedFor`), so Refresh knows which to work out again (0.105.15, Fen 261222: "it shouldn't
    do any actual clearing operations until I hit refresh")."""
    import hashlib

    from .solarclearing import RULE

    # (0.105.19: and the rule its trees are chosen by: a file worked out by an older Ridge kept its old trees, since
    # nothing it asked had changed, Fen 261222: "the space between ... is still not being cleared")
    said = (
        outline(el).wkt,
        sorted(solar_settings(el).items()),
        phase_of(el),
        RULE,
        keeps_neighbours(el),
        *((placed(el), plane_of(el), on_building(el)) if placed(el) != "ground" else ()),
    )  # (0.105.22)
    return hashlib.sha1(repr(said).encode()).hexdigest()[:12]


def above(project, el) -> str:
    """What the clearings above a solar one in its list cut, as a short hash (0.105.17): kept with its work-out
    (`WorkedAbove`), so one whose turn comes after a change above it is worked out again at Refresh."""
    import hashlib

    said = []
    for e, _poly, pid, kinds in _read(project):
        if e.GlobalId == el.GlobalId:
            break
        if clears(project, e):
            said.append((e.GlobalId, pid, kinds, sorted(cuts(e)) if kind_of(e) == KIND_SOLAR else outline(e).wkt,
                         sorted(kept(e))))  # fmt: skip
    return hashlib.sha1(repr(said).encode()).hexdigest()[:12] if said else ""


def stale(el) -> bool:
    """Whether a solar clearing has changed since its trees were worked out (or never was). 0.105.51: also one
    whose steps were kept without where their trees stand (worked out before then): its 100% line is drawn wrong
    until it is worked out again."""
    if kind_of(el) != KIND_SOLAR:
        return False
    if (cached_pset(el, PSET) or {}).get("WorkedFor") != asks(el):
        return True
    return steps_shown(el) and any(v.get("xy") is None for v in steps_kept(el).values())


def stale_in(project, el) -> bool:
    """`stale`, or the clearings above it in the list cut something else than when it was worked out (0.105.17)."""
    if kind_of(el) != KIND_SOLAR:
        return False
    return stale(el) or str((cached_pset(el, PSET) or {}).get("WorkedAbove") or "") != above(project, el)


def window_of(s: dict) -> tuple | None:
    """A solar clearing's time-of-day window (from, to; solar hours) from its settings; None: all day."""
    a, b = float(s.get("FromHour", 0.0)), float(s.get("ToHour", 24.0))
    return None if (a <= 0.0 and b >= 24.0) or b <= a else (a, b)


def set_solar(project, el, key: str, value) -> None:
    name, key = key, key[len(SEC) :] if key.startswith(SEC) else key  # (the Secondary's: checked as the primary's)
    if name.startswith(SEC) and key in ("TreeHeight", "Reach"):
        raise ClearingError(f"No solar setting {name!r}")
    if key == "SunBy":
        value = str(value)
        if value not in dict(SUN_BY):
            raise ClearingError(f"The sun is asked for {' or '.join(v for _k, v in SUN_BY)}, not {value!r}")
    elif name in ("Measure", "AccessSurface", "Weather"):  # (0.105.43)
        from . import sunenergy

        value = str(value)
        allowed = {"Measure": MEASURES, "AccessSurface": sunenergy.SURFACES, "Weather": sunenergy.WEATHERS}[name]
        if value not in dict(allowed):
            raise ClearingError(f"{name} is one of {', '.join(k for k, _v in allowed)}, not {value!r}")
    elif name == "AccessTarget":
        value = float(value)
        if not 0 <= value <= 100:
            raise ClearingError("Solar access is a percentage, 0 to 100")
    elif key in ("FromMonth", "ToMonth"):
        value = int(value)
        if not 1 <= value <= 12:
            raise ClearingError("A month is 1 to 12")
    elif key == "SunHours":
        value = float(value)
        if not 0 <= value <= 24:
            raise ClearingError("Hours of sun a day are 0 to 24")
    elif key in ("FromHour", "ToHour"):
        value = float(value)
        if not 0 <= value <= 24:
            raise ClearingError("An hour of the day is 0 to 24")
    elif key == "TreeHeight":
        value = float(value)
        if value < 0:
            raise ClearingError("A tree's height is not less than 0")
    elif key == "Reach":
        value = float(value)
        if value < 0:
            raise ClearingError("The solar banana's reach is not less than 0")
    else:
        raise ClearingError(f"No solar setting {name!r}")
    project._set_pset(el, PSET, {name: value})
    _CACHE.clear()


def cuts(el) -> list:
    """The trees a solar clearing cuts: ["plant:<GlobalId>" or "cloud:<point cloud GlobalId>:<TreeID>"]."""
    if isinstance(el, _Held):
        return list(el.cuts)
    try:
        got = json.loads((cached_pset(el, PSET) or {}).get("Cut") or "[]")
    except ValueError:
        return []
    return [str(x) for x in got] if isinstance(got, list) else []


def found(el) -> list:
    """What a solar clearing's last working out found: [{"key", "name", "hours"}], most hours first."""
    try:
        got = json.loads((cached_pset(el, PSET) or {}).get("Found") or "[]")
    except ValueError:
        return []
    return got if isinstance(got, list) else []


def kept(el) -> frozenset:
    """The plants an Area clearing keeps although they stand inside it (0.105.15): their GlobalIds."""
    if isinstance(el, _Held):
        return el.kept
    try:
        got = json.loads((cached_pset(el, PSET) or {}).get("Keep") or "[]")
    except ValueError:
        return frozenset()
    return frozenset(str(x) for x in got) if isinstance(got, list) else frozenset()


def set_kept(project, el, guid: str, on: bool) -> None:
    have = sorted(kept(el))
    want = sorted((set(have) - {guid}) | ({guid} if on else set()))
    if want != have:
        project.set_pset(el, PSET, {"Keep": json.dumps(want)})
        _CACHE.clear()


def trees_listed(el) -> bool:
    """Whether its options list its trees (0.105.15: under Trees cleared, off until asked)."""
    return bool((cached_pset(el, PSET) or {}).get("ShowTrees"))


LIMIT_CROWN_FT = 8.0  # the limit of clearing passes this far outside a cut tree's trunk (feet)
LIMIT_TIGHT = 1.0  # 1: straight from one outermost tree to the next (a hull); less: drawn in between them, where
# a tree stands back (tried at 0.4 and 0.7: it then ran in to single trees inside, a detail again)


def limit(project, el):
    """(0.105.30: one Polygon: the outward boundary of the trees it cuts.)
    The limit of clearing of a Solar clearing (0.105.15, Fen 261222: "could they have outlines similar to the rail
    previews ... an outline on the ground at the clearing's edge and an outline where the solar banana 'daylights'
    the last bit of canopy ... maybe each tree removed is a point and the points all connect to make a polygon"):
    one line round the clearing and every tree it cuts (where each stands, a crown's width outside it), drawn tight
    (the hull). None for an Area clearing (its outline is its limit) and when it cuts nothing outside itself. Trees
    worked out before 0.105.15 have no place kept: a plant's is read from the plant, a point cloud's tree is in it
    once the clearing is worked out again."""
    from . import states

    if kind_of(el) != KIND_SOLAR:
        return None
    cut = set(cuts(el))
    if not cut:
        return None
    try:
        found = json.loads((cached_pset(el, PSET) or {}).get("Found") or "[]")
    except ValueError:
        found = []
    at = {f.get("key"): f.get("xy") for f in found if isinstance(f, dict)}
    pts = []
    for key in sorted(cut):
        xy = at.get(key)
        if xy is None and key.startswith("plant:"):
            try:
                xy = states.position(project, project.model.by_guid(key[len("plant:") :]), states.BASE)[:2]
            except RuntimeError:  # (a plant since deleted)
                continue
        if xy is not None:
            pts.append((float(xy[0]), float(xy[1])))
    return limit_round(project, el, pts)


def limit_round(project, el, pts):
    """One line round a clearing and the trees at pts [(x, y)] (see `limit`), or None when it holds no more than
    the clearing itself."""
    if not pts:
        return None
    poly = outline(el)
    r = LIMIT_CROWN_FT * 0.3048 / project.length_unit.metres
    # 0.105.30 (Fen 261223, a picture of a ring round every tree and pairs of rings joined: "very strange"; "I
    # imagine it as a kind of outward boundary, like every last point where the banana hits a tree and then goes off
    # into the sky, connected like connect the dots, so it's more of a boundary than a tree by tree or tree cluster
    # by tree cluster detail"): ONE line, through the outermost of the trees it cuts and round the clearing, drawn in
    # straight from one to the next (LIMIT_TIGHT), a crown's width outside them. Its history: one hull
    # (0.105.15), drawn close round each crown (0.105.16), a ring to each tree standing apart (0.105.25); a ring a
    # tree read as detail, not as a limit
    dots = shapely.MultiPoint([*pts, *shapely.get_coordinates(poly.exterior).tolist()])
    hull = shapely.concave_hull(dots, ratio=LIMIT_TIGHT)
    out = shapely.union_all([hull, poly]).buffer(r, 8)
    if out.geom_type != "Polygon":  # (never: the hull holds the clearing; the biggest then, said by its shape)
        out = max(shapely.get_parts(out), key=lambda g: g.area)
    out = shapely.Polygon(out.exterior)
    return None if out.is_empty or out.area <= poly.area * 1.001 else out


def limits(project, el) -> list:
    """Every limit of clearing a Solar clearing has, as [(kind, label, polygon)] (0.105.15): "trees" (round the
    trees it cuts: `limit`) and "cloud" (round the points it takes out of the point clouds, as last worked out:
    solarclearing.cloud_limit). Both can be there at once."""
    out = []
    shown = limits_shown(el)  # (0.105.21: each switched on and off by its own checkbox)
    lim = limit(project, el) if shown["trees"] else None
    if lim is not None:
        out.append(("trees", "Limit of clearing: trees", lim))
    second = secondary_limit(project, el)  # (0.105.45: what the Secondary sun would clear, drawn only)
    if second is not None:
        out.append(("second", "Secondary: limit of clearing", second))
    out += [(f"step:{pct}", f"Solar access {pct}%", g) for pct, g in step_limits(project, el)]
    wkt = (cached_pset(el, PSET) or {}).get("CloudLimit") if kind_of(el) == KIND_SOLAR and shown["cloud"] else None
    if wkt:
        try:
            g = shapely.from_wkt(str(wkt))
            if g.geom_type == "Polygon" and not g.is_empty:
                out.append(("cloud", "Limit of clearing: point cloud", g))
        except shapely.errors.ShapelyError:
            pass
    return out


def sun_map_over(el) -> str:
    """What a solar clearing's hours-of-sun map covers: "" the clearing, "site" the whole site (0.105.17)."""
    return "site" if str((cached_pset(el, PSET) or {}).get("SunMapOver") or "") == "site" else ""


def sun_map_exact(el) -> bool:
    """Whether a solar clearing's hours-of-sun map is made from the view's own meshes (Blender; 0.105.17)."""
    return str((cached_pset(el, PSET) or {}).get("SunMapHow") or "") == "exact"


def keeps_neighbours(el) -> bool:
    """Whether a solar clearing leaves the trees off the property standing (0.105.19). Until then it always did, and
    only its list said so (Fen 261217: "Yes" to listing them, never ticked); Fen 261222: "trees that land in it
    should be cut": every tree in the sun's path is cut unless this is on."""
    return bool((cached_pset(el, PSET) or {}).get("KeepOff"))


def crowns_shown(el) -> bool:
    """Whether a solar clearing draws its trees as the sun sees them (0.105.17)."""
    return bool((cached_pset(el, PSET) or {}).get("ShowCrowns"))


def crowns(el) -> list:
    """The crowns of the trees a solar clearing found in the sun's way, as worked out: [(key, cut?, x, y, z of its
    middle, half its height, radius)]. Plants only (a point cloud's tree is its own points)."""
    cut = set(cuts(el))
    out = []
    for t in found(el):
        if t.get("crown") and t.get("xy"):
            zc, hz, r = (float(v) for v in t["crown"])
            out.append((t["key"], t["key"] in cut, float(t["xy"][0]), float(t["xy"][1]), zc, hz, r))
    return out


def sun_map_of(el) -> tuple:
    """(which hours-of-sun map a solar clearing shows: "", "period" or "month"; with its trees cut?) (0.105.17)."""
    p = cached_pset(el, PSET) or {}
    which = str(p.get("SunMap") or "")
    return (which if which in ("period", "month") else ""), str(p.get("SunMapCut") or "after") != "before"


def limits_shown(el) -> dict:
    """Which of a solar clearing's limits are drawn (0.105.21, Fen 261222: "the ability to have checkboxes to toggle
    each one of these on and off individually ... just above the solar banana checkbox"): {"trees", "cloud"}, both
    on unless switched off. Display only."""
    p = cached_pset(el, PSET) or {}
    return {"trees": p.get("ShowTreeLimit") is not False, "cloud": p.get("ShowCloudLimit") is not False}


# 0.105.45 (Fen 261223, a clearing measured by solar access: "Would it be possible to preview the trees by every
# 10%, shading say the tree that it would take to get 100%, 90%, 80%, 70%? Or maybe showing that gradation in
# preview rail lines of different colors?"): the limit of what would be cut for each of these shares of the sun's
# energy, worked out with the clearing (solarclearing: the same trees in the same order, stopped at each share)
# and drawn as a line each. Looked at only: what is cut is what the clearing's own share asks.
STEPS = (100, 90, 80, 70)


def steps_shown(el) -> bool:
    """Whether a solar clearing measured by solar access draws its steps' lines."""
    return bool(kind_of(el) == KIND_SOLAR and (cached_pset(el, PSET) or {}).get("ShowSteps"))


def steps_kept(el) -> dict:
    """{percent: {"cut": [tree keys], "share": the share reached}} as last worked out ({}: not worked out)."""
    try:
        said = json.loads((cached_pset(el, PSET) or {}).get("Said") or "{}")
    except ValueError:
        return {}
    got = said.get("steps") if isinstance(said, dict) else None
    return {int(k): v for k, v in got.items()} if isinstance(got, dict) else {}


def step_limits(project, el) -> list:
    """[(percent, Polygon)]: the limit of clearing each step of solar access would have, the highest first; none
    for a step that cuts nothing outside the clearing, and none when the steps are not shown."""
    if not steps_shown(el):
        return []
    kept_ = steps_kept(el)
    if not kept_:
        return []
    try:
        found = json.loads((cached_pset(el, PSET) or {}).get("Found") or "[]")
    except ValueError:
        found = []
    at = {f.get("key"): f.get("xy") for f in found if isinstance(f, dict)}
    out = []
    for pct in sorted(kept_, reverse=True):
        if kept_[pct].get("xy") is not None:  # (0.105.51: where each of its trees stands, kept with the step)
            pts = [(float(x), float(y)) for x, y in kept_[pct]["xy"]]
        else:  # (worked out before: only the trees the clearing lists)
            pts = [(float(at[k][0]), float(at[k][1])) for k in kept_[pct].get("cut", ()) if at.get(k) is not None]
        g = limit_round(project, el, pts)
        if g is not None:
            out.append((pct, g))
    return out


def banana_shown(el) -> bool:
    """Whether a solar clearing's solar banana is drawn (0.105.15)."""
    return bool((cached_pset(el, PSET) or {}).get("ShowBanana"))


# ---------- where a solar clearing is (0.105.22) ----------
# Fen 261222: "could we have an option to offset the clearing above the ground? For like say roof solar panels ... an
# optional pulldown to either shrinkwrap the mesh to the ground, or have it be free floating, so I can move it to a
# roof. Shrinkwrap by default"; "if it were possible to actually select the individual Blender face of a building and
# use that as the clearing ... one or more faces ... As one of the options for how a clearing shape is generated".
PLACED = (("ground", "Draped on the ground"), ("float", "Free floating"), ("faces", "From selected faces (Blender)"))


def placed(el) -> str:
    """Where a solar clearing is: "ground" (on the ground, its default), "float" (level, at its Elevation) or
    "faces" (on the plane of the faces it was taken from: a roof's, for solar panels)."""
    v = str((cached_pset(el, PSET) or {}).get("Placed") or "ground")
    return v if v in dict(PLACED) else "ground"


def plane_of(el):
    """The plane a solar clearing lies on, (a, b, c) for z = a x + b y + c (local), or None when it is on the ground
    (the plane is then fitted to the ground under it, `solarclearing.SunPath`)."""
    import json

    p = cached_pset(el, PSET) or {}
    where = placed(el)
    if where == "float":
        return (0.0, 0.0, float(p.get("Elevation") or 0.0))
    if where == "faces":
        try:
            a, b, c = (float(v) for v in json.loads(p.get("Plane") or "null"))
            return (a, b, c)
        except (TypeError, ValueError):
            return None
    return None


def on_building(el) -> str:
    """The GlobalId of the building a clearing taken from faces lies on ("" for none): never shade for itself."""
    return str((cached_pset(el, PSET) or {}).get("OnBuilding") or "") if placed(el) == "faces" else ""


def set_placed(project, el, where: str, elevation=None) -> None:
    """Draped on the ground, Free floating (at `elevation`, local; else where its outline's ground is now) or From
    selected faces (only through `set_from_faces`, which gives the faces)."""
    if where not in dict(PLACED):
        raise ClearingError(f"A clearing is {', '.join(label for _k, label in PLACED)}")
    values = {"Placed": where}
    if where == "float":
        if elevation is None:
            elevation = (cached_pset(el, PSET) or {}).get("Elevation")
        values["Elevation"] = float(elevation) if elevation is not None else _ground_height(project, el)
    project._set_pset(el, PSET, values)
    _CACHE.clear()


def set_elevation(project, el, value) -> None:
    project._set_pset(el, PSET, {"Elevation": float(value)})
    _CACHE.clear()


def _ground_height(project, el) -> float:
    from . import states
    from .sampling import GradeSampler

    c = outline(el).representative_point()
    try:
        z = float(np.asarray(GradeSampler(project, states.BASE).sample(np.array([[c.x, c.y]])), float)[0])
    except Exception:  # noqa: BLE001 (no terrain there)
        return 0.0
    return z if np.isfinite(z) else 0.0


def set_from_faces(project, el, faces, building: str = "", sid=None, keep: bool = True) -> bool:
    """A solar clearing taken from faces (0.105.22): faces as [[(x, y, z) local, ...], ...] (each a flat face, its
    corners in order). Its outline is what they cover seen from above; its plane is fitted to their corners (one
    plane: faces of one roof slope; faces of several slopes give their average); `building`: the GlobalId of the
    building they belong to, never shade for it. 0.105.30: the faces and that building's points are kept, so the
    clearing follows the building (`follow_faces`); sid: the design state they were taken in. keep=False: only its
    outline and plane are put where these faces are (what it was taken as is left). Returns whether it changed."""
    import json

    rings = [np.asarray(f, float) for f in faces if len(f) >= 3]
    if not rings:
        raise ClearingError("No face selected: select one or more faces in Blender (a roof's)")
    polys = [shapely.Polygon(r[:, :2]).buffer(0) for r in rings]
    shape = shapely.union_all([p for p in polys if not p.is_empty])
    if shape.is_empty or shape.area <= 0:
        raise ClearingError("The faces selected are seen edge on from above: pick faces that face the sky")
    if shape.geom_type != "Polygon":  # (faces apart: the hull round them, as one clearing)
        shape = shape.convex_hull
    pts = np.vstack(rings)
    a = np.column_stack([pts[:, 0], pts[:, 1], np.ones(len(pts))])
    k = np.linalg.lstsq(a, pts[:, 2], rcond=None)[0]
    plane = json.dumps([round(float(v), 6) for v in k])
    if not keep:  # (only put where its faces are now: what they were taken as stays, to be followed from)
        same = shape.symmetric_difference(outline(el)).area <= 1e-6 * max(shape.area, 1.0)
        if not same or (cached_pset(el, PSET) or {}).get("Plane") != plane:
            set_outline(project, el, shape)
            project._set_pset(el, PSET, {"Plane": plane})
            _CACHE.clear()
            return True
        return False
    set_outline(project, el, shape)
    ref = _building_points(project, building, sid) if building else None
    project._set_pset(el, PSET, {
        "Placed": "faces", "Plane": plane, "OnBuilding": str(building or ""),
        "Faces": json.dumps([np.round(r, 4).tolist() for r in rings]),
        "FaceRef": json.dumps(np.round(ref, 4).tolist()) if ref is not None and len(ref) <= FACE_REF_MOST else None,
    })  # fmt: skip
    _CACHE.clear()
    return True


# ---------- a clearing taken from faces follows its building (0.105.30) ----------
# Fen 261223: "when I move a building that a clearing was added to its face, the clearing doesnt move with the
# building. Can this be parametric, so the clearing moves with the building? Stays stuck to those faces, even if they
# move or are changed in shape?" The clearing kept only what the faces covered when they were taken. It now keeps the
# faces' corners and every point of the building as they were then; at Refresh each corner goes where its point of
# the building is now. A building moved, turned, resized or reshaped point by point takes the clearing with it. One
# whose points are no longer the same ones (faces added or removed: a mesh has no lasting names for its faces) moves
# the clearing by as much as the building's middle moved, and its lines say to take the faces again.
FACE_REF_MOST = 4000  # a building of more points than this is followed by its middle only (an architect's model)
FACE_NEAR = 0.02  # a face's corner is the building's point nearer than this (project units)


def _building_points(project, building: str, sid=None):
    """Every point of a building's parts as drawn in a design state, (n, 3) local, in the parts' own order; None
    when the building is not there (deleted, or not in this state)."""
    from . import fromscan

    try:
        b = project.model.by_guid(str(building))
    except RuntimeError:
        return None
    pts = [np.asarray(s["verts"], float).reshape(-1, 3) for s in fromscan.shapes(project, b, sid)
           if s["kind"] != "opening" and len(s["verts"])]  # fmt: skip
    return np.vstack(pts) if pts else None


def building_under(project, el, sid=None) -> str:
    """The building whose own points the corners of a clearing's faces are, in a design state ("" for none): the
    one it was taken from, found again. 0.105.50 (Site E, Fen 261224: in two iterations "the 'clearing area' is
    also acting very strangely ... its huge"): their copies of a roof's clearing had no building (taken from faces
    whose object did not say whose it was, or copied before 0.105.31), so the building under the clearing was its
    shade, more than half of the year's sun, and every tree in reach was cut for a share that could not be had."""
    from . import structures

    faces, _ref = faces_of(el)
    if not faces:
        return ""
    corners = np.vstack([np.asarray(f, float).reshape(-1, 3) for f in faces])
    lo, hi = corners.min(axis=0) - FACE_NEAR, corners.max(axis=0) + FACE_NEAR
    for b in structures.buildings(project, sid):
        try:
            pts = _building_points(project, b.GlobalId, sid)
        except Exception as e:  # noqa: BLE001 (said: that building is not it)
            from . import log

            log.caught(e, f"looking for the building under a clearing ({b.Name})")
            continue
        if pts is None or not len(pts):
            continue
        near = pts[np.all((pts >= lo) & (pts <= hi), axis=1)]  # (only its points where the faces are)
        if not len(near):
            continue
        d = np.linalg.norm(near[None, :, :] - corners[:, None, :], axis=2).min(axis=1)
        if np.all(d <= FACE_NEAR):
            return str(b.GlobalId)
    return ""


def adopt_building(project, el, building: str, sid=None) -> None:
    """A clearing taken from faces given the building they belong to (found by `building_under`): never its own
    shade, and followed from now on. Worked out again at the next Refresh."""
    import json

    ref = _building_points(project, building, sid)
    project._set_pset(el, PSET, {
        "OnBuilding": str(building),
        "FaceRef": json.dumps(np.round(ref, 4).tolist()) if ref is not None and len(ref) <= FACE_REF_MOST else None,
        "WorkedFor": "",
    })  # fmt: skip
    _CACHE.clear()


def faces_of(el):
    """(the faces a clearing was taken from, the building's points then), each None when not kept (one taken before
    0.105.30, or a building of too many points)."""
    import json

    p = cached_pset(el, PSET) or {}

    def read(key):
        try:
            return json.loads(p.get(key) or "null")
        except ValueError:
            return None

    faces, ref = read("Faces"), read("FaceRef")
    return ([np.asarray(f, float) for f in faces] if faces else None,
            np.asarray(ref, float).reshape(-1, 3) if ref else None)  # fmt: skip


def follow_faces(project, el, sid=None):
    """Where the faces a clearing was taken from are now: (the faces, a note), the faces None when they are where
    they were (or can't be followed: the note then says why, "" when there is nothing to say)."""
    building = on_building(el)
    if not building:
        return None, ""
    faces, ref = faces_of(el)
    if faces is None:
        return None, "Taken from its faces before 0.105.30: Use selected faces again and it follows its building"
    now = _building_points(project, building, sid)
    if now is None:
        return None, "The building its faces belong to is not in this iteration: left where it was"
    if ref is None:
        return None, ""
    if len(now) == len(ref):
        if np.allclose(now, ref, atol=1e-3):
            return None, ""
        moved, lost = [], 0
        for ring in faces:
            d = np.linalg.norm(ref[None, :, :] - ring[:, None, :], axis=2)
            idx = d.argmin(axis=1)
            near = d[np.arange(len(ring)), idx] <= FACE_NEAR
            lost += int((~near).sum())
            # (a corner that was no point of the building goes as far as the point nearest it went)
            moved.append(np.where(near[:, None], now[idx], ring + (now[idx] - ref[idx])))
        return moved, ""
    # other points than when the faces were taken: by as much as the building's middle moved
    shift = (now.min(axis=0) + now.max(axis=0)) / 2 - (ref.min(axis=0) + ref.max(axis=0)) / 2
    note = "Its building's faces changed since it was taken from them: Use selected faces again"
    if np.allclose(shift, 0.0, atol=1e-3):
        return None, note
    return [ring + shift for ring in faces], note


LABEL_SIZES = (0.25, 10.0)  # the banana's labels: from a quarter to ten times the size of other labels


def banana_style(el) -> dict:
    """How a solar clearing's banana looks (0.105.20, Fen 261222: "an 'advanced tab' under clearing where these colors
    and the label sizes can be changed"): {"Summer", "Winter": "#RRGGBB", "LabelSize": times other labels'}. Display
    only: not part of what it asks (`asks`), so changing them works nothing out again."""
    from .solarclearing import SUMMER, WINTER

    p = cached_pset(el, PSET) or {}
    size = p.get("LabelSize")
    return {
        "Summer": _hex_or(p.get("BananaSummer"), SUMMER),
        "Winter": _hex_or(p.get("BananaWinter"), WINTER),
        "LabelSize": min(max(float(size), LABEL_SIZES[0]), LABEL_SIZES[1]) if size not in (None, "") else 1.0,
    }


def _hex_or(value, default: str) -> str:
    v = str(value or "").strip()
    if len(v) == 7 and v.startswith("#"):
        try:
            int(v[1:], 16)
            return v.upper()
        except ValueError:
            pass
    return default


def set_banana_style(project, el, key: str, value) -> None:
    """One of `banana_style`'s: "BananaSummer", "BananaWinter" (#RRGGBB) or "LabelSize"."""
    if key in ("BananaSummer", "BananaWinter"):
        v = _hex_or(value, "")
        if not v:
            raise ClearingError("A color is #RRGGBB")
        project.set_pset(el, PSET, {key: v})
    elif key == "LabelSize":
        # (0.105.23, Fen 261222: 100 typed, refused, and "when I refresh, the label size resets": a size out of range
        # is brought to the nearest allowed, never refused)
        v = min(max(float(value), LABEL_SIZES[0]), LABEL_SIZES[1])
        project.set_pset(el, PSET, {key: v})
    else:
        raise ClearingError(f"No banana setting {key!r}")


def plants_inside(project, el) -> list:
    """An Area clearing's plants: [(plant, kept)] of its types whose trunk is inside, there at its phase, by name."""
    from . import phases, plants, states

    found = {e.GlobalId: (poly, pid, kinds) for e, poly, pid, kinds in _read(project)}
    if el.GlobalId not in found:
        return []
    poly, pid, kinds = found[el.GlobalId]
    keep = kept(el)
    chain = set(phases.start_chain(project, pid))
    out = []
    for t in plants.species_types(project).values():
        if plants.plant_type(t) not in kinds:
            continue
        mine = list(plants.plants_of(project, t))
        if not mine:
            continue
        xy = np.array([states.position(project, p, states.BASE)[:2] for p in mine], float)
        inside = shapely.contains_xy(poly, xy[:, 0], xy[:, 1])
        for p in (q for q, ok in zip(mine, inside, strict=True) if ok):
            own = phases.phase_of(project, p)
            if own is None or own in chain:
                out.append((p, p.GlobalId in keep))
    return sorted(out, key=lambda q: str(q[0].Name or ""))


def set_cut(project, el, key: str, on: bool) -> None:
    have = cuts(el)
    want = [k for k in have if k != key] + ([key] if on else [])
    if want != have:
        project.set_pset(el, PSET, {"Cut": json.dumps(want)})
        _CACHE.clear()


def add(project, poly, name="", phase=None, types=TYPES, sid=None):
    """A new clearing over poly (shapely Polygon, local) at a phase (its id; the latest phase if None). sid: the
    design state it is made in (0.105.17: in an iteration it exists only there; None or a Base: in every state)."""
    from . import phases
    from .project import Chunk

    poly = shapely.make_valid(poly)
    if poly.is_empty or poly.area <= 0:
        raise ClearingError("A clearing is a closed outline with an area")
    if poly.geom_type != "Polygon":
        poly = max(shapely.get_parts(poly), key=lambda q: q.area)
    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name or _next_name(project))
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = "Ridge clearing"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    project.assign_chunk(el, Chunk.TERRAIN)
    from .plantareas import _write_outline

    _write_outline(project, el, poly)
    pid = phase or phases.phases(project)[-1]["id"]
    project._set_pset(el, PSET, {"RidgeKind": KIND, "Phase": pid, "Types": json.dumps(list(types))})
    if sid is not None and not states.is_base(project, sid):
        states.mark_added_in_state(project, el, sid, phase=False)
    _CACHE.clear()
    return el


def _next_name(project) -> str:
    have = {el.Name for el in all_clearings(project)}
    k = 1
    while f"Clearing {k}" in have:
        k += 1
    return f"Clearing {k}"


_CACHE: dict = {}  # (model, pset writes) -> [(el, polygon (prepared), phase, types)]


def all_clearings(project) -> list:
    return [el for el, *_rest in _read(project)]


# ---------------------------------------------------------------------------- held until Refresh
# 0.105.15 (Fen 261222: "lets make clearing require a refresh to go. I think if I move an object or change settings,
# it shouldn't do any actual clearing operations until I hit refresh"; asked whether strictly: "Yes"). A session
# holds the clearings as they were before the first change (`hold`), and what they clear (the plants removed, the
# point clouds' points) is read from that until Refresh lets it go (`release`). The lists, the options and the
# outlines show the clearings as they are. Without a session nothing is held: a change clears at once.


class _Held:
    """A clearing as it was when it was held: what its effects need, read then (the element may be gone since)."""

    __slots__ = ("GlobalId", "Name", "kind", "kept", "cuts", "solar", "bands")

    def __init__(self, project, el):
        self.GlobalId, self.Name = el.GlobalId, el.Name
        self.kind, self.kept, self.cuts, self.solar = kind_of(el), kept(el), list(cuts(el)), solar_settings(el)
        self.bands = None
        if self.kind == KIND_SOLAR:
            from . import pointclouds, solarclearing

            if not pointclouds.in_use(project):
                # (0.105.25: its sun's path is held for hiding the point clouds' points in it: with no cloud
                # switched on there is nothing to hide, and working it out was 4 s of every clearing change on
                # Site E. A cloud switched on while it is held shows whole until Refresh)
                self.bands = []
                return
            try:
                self.bands = solarclearing.sun_bands(project, el) + _tree_band(el)
            except Exception as e:  # noqa: BLE001 (said: its sun path clears nothing while held)
                from . import log

                log.caught(e, "holding a solar clearing's sun path")
                self.bands = []


_HELD: dict = {}  # id(model) -> (the model, weakly; [(_Held, polygon, phase, types)])


def _model_ref(model):
    import weakref

    try:
        return weakref.ref(model)
    except TypeError:  # (a model that can't be referred to weakly: kept, so its id is never another's)
        return lambda: model


def _held_rows(project):
    """What is held for this project, None when nothing is. 0.105.28: held by the model's id AND the model itself:
    a project let go without a Refresh left its hold behind, and a project opened later whose model happened to
    take the same place in memory read it as its own (its clearings cleared nothing: seen as a test that failed
    one run in two)."""
    got = _HELD.get(id(project.model))
    if got is None:
        return None
    if got[0]() is not project.model:  # (another project's, long gone)
        del _HELD[id(project.model)]
        return None
    return got[1]


def hold(project) -> bool:
    """What the clearings clear, held as it is now until `release`. Returns whether it was taken now (False: held
    already)."""
    if _held_rows(project) is not None:
        return False
    rows = [(_Held(project, el), poly, pid, kinds) for el, poly, pid, kinds in _read(project)
            if clears(project, el)]  # fmt: skip
    _HELD[id(project.model)] = (_model_ref(project.model), rows)
    return True


def release(project) -> bool:
    """What the clearings clear is what they are now again (Refresh; a project let go). Returns whether it was
    held."""
    was = _held_rows(project) is not None
    _HELD.pop(id(project.model), None)
    return was


def held(project) -> bool:
    return _held_rows(project) is not None


class as_they_are:
    """While this runs, what the clearings clear is read as they are now, held or not (0.105.16): a solar clearing
    is worked out against the clearings as they will be at the next Refresh, never as they were held."""

    def __init__(self, project):
        self.project, self.key, self.was = project, id(project.model), None

    def __enter__(self):
        _held_rows(self.project)  # (another project's, left behind: dropped)
        self.was = _HELD.pop(self.key, None)
        return self

    def __exit__(self, *_exc):
        if self.was is not None:
            _HELD[self.key] = self.was
        return False


def _counted(project) -> list:
    """`_applied`, without the clearings left out while a solar one's trees are worked out (`without`: itself and
    those after it in the list). 0.105.31 (Fen 261223, a picture: "When I have a hardscape clearing, and then turn
    it off, it appears that the trees cleared by the hardscape then become invisible to the sun clearing, and
    therefore arent cleared"): only the solar ones after it were left out, so an Area clearing lower in the list
    took its trees first; they were never the solar clearing's to cut, and stood in its sun once the other was off."""
    return [r for r in _applied(project) if r[0].GlobalId not in _IGNORE]


def _applied(project) -> list:
    """The clearings whose effects count: as held, or as they are."""
    got = _held_rows(project)
    if got is not None:
        return got
    return [r for r in _read(project) if clears(project, r[0])]  # (0.105.17: one switched off clears nothing)


def _bands(project, el) -> list:
    if isinstance(el, _Held):
        return el.bands or []
    from . import solarclearing

    return solarclearing.sun_bands(project, el) + _tree_band(el)


def _tree_band(el) -> list:
    """The whole trees of a point cloud whose tops stand in a solar clearing's sun (0.105.18: `CloudTrees`, worked
    out with its limit), as one more band of its sun's path, at every height: [(z from, z to, the ground under
    them)], or []."""
    wkt = (cached_pset(el, PSET) or {}).get("CloudTrees")
    if not wkt:
        return []
    try:
        g = shapely.from_wkt(str(wkt))
    except shapely.errors.ShapelyError:
        return []
    return [] if g.is_empty else [(-1.0e7, 1.0e7, g)]


# ---------------------------------------------------------------------------- by design state
# 0.105.17 (Fen 261222: "turn their process on and off and their eye on and off independently, like terrain
# operations ... the clearing list order should matter ... Clearings need to be by design state too ... The list
# order, toggle, deletion and addition of clearings all should be design state specific. Any changes to clearing can
# be design state by state"). A clearing is in a design state as a terrain operation is: made in an iteration it
# exists only there; taken out of one it is hidden there; changed in one it is copied there first (`own`); its
# switch and its place in the list are kept by state (`states.override`: "enabled", "order"). What the clearings
# clear is read for the state the session shows (`use_state`); with no session, Base.

_STATE: dict = {}  # id(model) -> the design state whose clearings count


def use_state(project, sid) -> None:
    """The design state whose clearings are listed and clear from now on (the session's, whenever it changes)."""
    key = id(project.model)
    if _STATE.get(key, states.BASE) != sid:
        _STATE[key] = sid
        _CACHE.clear()
        release(project)  # (another state: its own clearings, as they are)


def state_of(project) -> str:
    sid = _STATE.get(id(project.model), states.BASE)
    try:
        states.chain(project, sid)
    except KeyError:  # (a state since deleted)
        return states.BASE
    return sid


def _value(project, el, sid, key):
    for st in states.chain(project, sid):
        if states.is_base(project, st):
            break
        entry = states.override(el, st)
        if key in entry:
            return entry[key]
    p = cached_pset(el, PSET) or {}
    if key == "enabled":
        return p.get("Enabled") is not False and str(p.get("Enabled")).lower() != "false"
    return float(p["Order"]) if p.get("Order") not in (None, "") else 1000.0 + el.id() * 1e-6


def _set_value(project, el, sid, key, value) -> None:
    if states.is_base(project, sid):
        project._set_pset(el, PSET, {"Enabled" if key == "enabled" else "Order": value})
    else:
        states.set_override_value(project, el, sid, key, value)
    _CACHE.clear()


def all_on(project, sid=None) -> bool:
    """Whether clearing is on at all in a design state (0.105.23, Fen 261222: "when I toggle the clearing off in the
    main panel, and refresh, the clearing stays cleared. The main check box next to its panel carrot should shut off
    or start up the entire process below it"): off, no clearing clears anything there, whatever its own switch."""
    off = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("ClearingsOff")
    try:
        return (sid or state_of(project)) not in json.loads(off or "[]")
    except ValueError:
        return True


def labels_shown(project) -> bool:
    """Whether the clearings' labels are drawn: a solar banana's months and hours (0.105.48, Fen 261224: "add a
    toggle for clearing labels ... at the top of the clearing panel above the list"). The project's, the same in
    every iteration and both apps. Display only."""
    return not bool((cached_pset(project.ifc_project, "Ridge_Project") or {}).get("ClearingLabelsOff"))


def set_labels_shown(project, on: bool) -> None:
    project._set_pset(project.ifc_project, "Ridge_Project", {"ClearingLabelsOff": not bool(on)})


def set_all_on(project, on: bool, sid=None) -> None:
    sid = sid or state_of(project)
    try:
        off = set(json.loads((cached_pset(project.ifc_project, "Ridge_Project") or {}).get("ClearingsOff") or "[]"))
    except ValueError:
        off = set()
    off = off - {sid} if on else off | {sid}
    project._set_pset(project.ifc_project, "Ridge_Project", {"ClearingsOff": json.dumps(sorted(off))})
    _CACHE.clear()


def clears(project, el, sid=None) -> bool:
    """Whether a clearing clears in a design state: clearing is on there, and so is it."""
    return all_on(project, sid) and enabled(project, el, sid)


def enabled(project, el, sid=None) -> bool:
    """Whether a clearing is switched on in a design state (the one shown, by default): off, it clears nothing."""
    return bool(_value(project, el, sid or state_of(project), "enabled"))


def set_enabled(project, el, on: bool, sid=None) -> None:
    _set_value(project, el, sid or state_of(project), "enabled", bool(on))


def move(project, el, step: int, sid=None) -> bool:
    """A clearing moved up (-1) or down (+1) in its state's list. Returns whether it moved."""
    sid = sid or state_of(project)
    els = [e for e, *_r in _read(project)] if sid == state_of(project) else elements(project, sid)
    ids = [e.GlobalId for e in els]
    if el.GlobalId not in ids:
        return False
    i = ids.index(el.GlobalId)
    j = i + int(step)
    if not 0 <= j < len(els):
        return False
    els[i], els[j] = els[j], els[i]
    for n, e in enumerate(els):
        if _value(project, e, sid, "order") != float(n + 1):
            _set_value(project, e, sid, "order", float(n + 1))
    return True


def elements(project, sid) -> list:
    """The clearings of a design state, in its list's order."""
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        p = cached_pset(el, PSET)
        if p and p.get("RidgeKind") == KIND and states.visible(project, el, sid):
            out.append(el)
    return sorted(out, key=lambda e: (_value(project, e, sid, "order"), e.id()))


COPIED = ("Phase", "Types", "Kind", "FromMonth", "ToMonth", "SunHours", "FromHour", "ToHour", "TreeHeight",
          "Reach", "Cut", "SunBy", "SecFromMonth", "SecToMonth", "SecSunHours", "SecFromHour", "SecToHour",
          "SecSunBy", "ShowSecondary", "ShowSecondaryBanana", "SecLimit", "SecFor", "ShowSteps",
          "Measure", "AccessTarget", "AccessSurface", "Weather",
          "Found", "Said", "WorkedFor", "WorkedAbove", "CloudLimit", "CloudTrees", "CloudFor", "Keep", "ShowTrees",
          "ShowBanana",
          "ShowCrowns", "SunMap", "SunMapCut", "SunMapHow", "SunMapOver", "KeepOff",
          "Follows", "Buffer",
          # 0.105.31 (Fen 261223, in an iteration: "when I moved a structure vertically, the proposed roof clearing
          # area didnt follow"): where it lies was never copied (since 0.105.22), so an iteration's copy of a
          # clearing taken from faces lay on the ground again, with no building to follow, in that building's shade
          "Placed", "Elevation", "Plane", "OnBuilding", "Faces", "FaceRef",
          "ShowTreeLimit", "ShowCloudLimit", "LabelSize", "BananaSummer", "BananaWinter")  # fmt: skip
NOT_COPIED = ("RidgeKind", "Enabled", "Order")  # its kind is written when it is made; these two are by state


def own(project, el, sid=None):
    """The clearing to change in a design state: itself in a Base, or when it was made in that iteration; else a
    copy of it that exists only there, in its place in the list, the one it was copied from hidden there (the other
    states keep theirs as it was). Returns the element to change."""
    sid = sid or state_of(project)
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        return el
    p = cached_pset(el, PSET) or {}
    copy = add(project, outline(el), el.Name, p.get("Phase") or None, types_of(el), sid=sid)
    values = {k: p[k] for k in COPIED if p.get(k) not in (None, "")}
    if values:
        project._set_pset(copy, PSET, values)
    _set_value(project, copy, sid, "order", _value(project, el, sid, "order"))
    _set_value(project, copy, sid, "enabled", _value(project, el, sid, "enabled"))
    states.set_override(project, el, sid, vis=False)
    _CACHE.clear()
    return copy


def _read(project) -> list:
    from . import pset_cache

    sid = state_of(project)
    key = (id(project.model), pset_cache.writes(project.model), sid)
    got = _CACHE.get(key)
    if got is None:
        got = []
        for el in elements(project, sid):
            p = cached_pset(el, PSET)
            poly = outline(el)
            if poly.is_empty:
                continue
            shapely.prepare(poly)
            kinds = types_of(el) if kind_of(el) == KIND_AREA else ()  # (a solar one clears only the trees it cuts)
            got.append((el, poly, str(p.get("Phase") or ""), kinds))
        _CACHE.clear()
        _CACHE[key] = got
    return got


def outline(el):
    from .plantareas import outline as _outline

    return _outline(el)


def set_outline(project, el, poly) -> None:
    from .plantareas import _write_outline

    poly = shapely.make_valid(poly)
    if poly.geom_type != "Polygon":
        poly = max(shapely.get_parts(poly), key=lambda q: q.area)
    held_out = not states.is_standard(project, el)  # (one made in an iteration: its shape is kept aside)
    if held_out:
        states.make_standard(project, el)
    _write_outline(project, el, poly)
    if held_out:
        states.make_nonstandard(project, el)
    _CACHE.clear()


def phase_of(el) -> str:
    return str((cached_pset(el, PSET) or {}).get("Phase") or "")


def types_of(el) -> tuple:
    try:
        got = json.loads((cached_pset(el, PSET) or {}).get("Types") or "[]")
    except ValueError:
        got = list(TYPES)
    return tuple(t for t in TYPES if t in got)


def set_phase(project, el, pid) -> None:
    from . import phases

    if pid not in {p["id"] for p in phases.phases(project)}:
        raise ClearingError("A clearing happens in one of the project's phases")
    project._set_pset(el, PSET, {"Phase": pid})


def set_type(project, el, kind, on: bool) -> None:
    if kind not in TYPES:
        raise ClearingError(f"A clearing clears {', '.join(TYPES)}, not {kind!r}")
    have = set(types_of(el))
    have = have | {kind} if on else have - {kind}
    project._set_pset(el, PSET, {"Types": json.dumps([t for t in TYPES if t in have])})


def remove(project, el, sid=None) -> None:
    """A clearing taken out. In a Base (or with no state said): out of the project. In an iteration: one made there
    is taken out; one from the state it grew from is hidden there, and the other states keep it (0.105.17)."""
    if sid is None or states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        if not states.is_standard(project, el):
            states.make_standard(project, el)
        ifcopenshell.api.run("root.remove_product", project.model, product=el)
    else:
        states.set_override(project, el, sid, vis=False)
    _CACHE.clear()


# ---------------------------------------------------------------------------- what it clears


_IGNORE: set = set()  # solar clearings whose cuts are not counted for now (`without`)


@contextlib.contextmanager
def without(el, project=None):
    """A solar clearing's own cuts left out while its sun is worked out again (its trees are still in the way).
    With the project (0.105.17, Fen 261222: "the clearing list order should matter"): and those of the solar
    clearings after it in the list, so each is worked out against what the ones above it cut."""
    ids = {el.GlobalId}
    if project is not None:
        order = [e.GlobalId for e, *_r in _read(project)]
        if el.GlobalId in order:
            ids |= set(order[order.index(el.GlobalId) :])
    mine = ids - _IGNORE
    _IGNORE.update(mine)
    try:
        yield
    finally:
        _IGNORE.difference_update(mine)


def _solar_cuts(project) -> dict:
    """{phase id: set of keys} the solar clearings cut, read once per write (as held, when they are)."""
    from . import pset_cache

    if held(project):
        got = {}
        for el, _poly, pid, _kinds in _applied(project):
            if kind_of(el) == KIND_SOLAR and el.GlobalId not in _IGNORE:
                got.setdefault(pid, set()).update(cuts(el))
        return got
    key = ("solar", id(project.model), pset_cache.writes(project.model), tuple(sorted(_IGNORE)))
    got = _CACHE.get(key)
    if got is None:
        found = _applied(project)  # (first: it may empty _CACHE)
        got = {}
        for el, _poly, pid, _kinds in found:
            if kind_of(el) == KIND_SOLAR and el.GlobalId not in _IGNORE:
                got.setdefault(pid, set()).update(cuts(el))
        _CACHE[key] = got
    return got


# 0.105.44 (Fen 261222: "Protected trees ... a tree no clearing ever cuts, even worked out again; how many hours of
# sun keeping it costs; easy to spot in both apps. We're using this to save oaks that are hundreds of years old";
# 261223: "Can you build all the items in the 'asked for by you but not built yet'"). A plant's Never cut mark
# (0.105.17) held for solar clearings' choosing alone: an Area clearing still removed it, and so did a solar
# clearing whose list had it ticked by hand or from before it was marked. Now no clearing removes it, whatever
# its lists say: asked here, where every clearing's removals are worked out.
PROTECTED_RING_FT = 4.0  # the least radius of the ring drawn round a protected tree (feet)


def protected(plant) -> bool:
    """Whether a plant is protected: marked Never cut, so no clearing of any kind removes it."""
    return bool((cached_pset(plant, "Ridge_Plant") or {}).get("NeverCut"))


def protected_plants(project, sid) -> list:
    """The protected plants shown in a design state: [(plant, x, y, the radius of its ring)] (local): its crown
    at maturity, or PROTECTED_RING_FT if that is smaller. For both apps to mark them."""
    from . import plantlife, plants, states

    ft = 0.3048 / project.length_unit.metres
    out = []
    for el in plants.plants(project):
        if not protected(el) or not states.visible(project, el, sid):
            continue
        x, y, _z = states.position(project, el, sid)
        t = _species(el)
        try:
            spread = float(plantlife.value(project, t, "MatureSpread")[0]) if t is not None else 0.0
        except Exception:  # noqa: BLE001 (a species with no size: the least ring)
            spread = 0.0
        out.append((el, float(x), float(y), max(spread / 2.0, PROTECTED_RING_FT * ft)))
    return out


def removals(project, plant, events) -> dict:
    """{phase id: "Remove"} the clearings put on a plant (only in phases where it has no event of its own).
    plants.status_in merges these with the plant's own events."""
    found = _counted(project)
    if not found or protected(plant):  # (0.105.44: a protected plant: none)
        return {}
    from . import phases, plants, states

    out = {}
    for pid, keys in _solar_cuts(project).items():  # (0.93.0) a solar clearing's trees, wherever they stand
        if pid in events or f"plant:{plant.GlobalId}" not in keys:
            continue
        own = phases.phase_of(project, plant)
        if own is not None and own not in phases.start_chain(project, pid):
            continue  # (planted after the clearing: not there to be cleared)
        out[pid] = "Remove"

    t = _species(plant)
    kind = plants.plant_type(t) if t is not None else ""
    xy = None
    for cl, poly, pid, kinds in found:
        if kind not in kinds or pid in events or pid in out or plant.GlobalId in kept(cl):
            continue
        if xy is None:
            x, y, _z = states.position(project, plant, states.BASE)
            xy = shapely.Point(float(x), float(y))
        if not poly.contains(xy):
            continue
        own = phases.phase_of(project, plant)
        if own is not None and own not in phases.start_chain(project, pid):
            continue  # (planted after the clearing: not there to be cleared)
        out[pid] = "Remove"
    return out


def removals_all(project, els, events: dict) -> dict:
    """{GlobalId: removals(project, el, events[GlobalId])} for many plants at once (0.104.1, the outside review of
    0.102.0): the phase chains worked out once, and every plant's point tested against each clearing in one call."""
    found = _counted(project)
    out = {el.GlobalId: {} for el in els}
    if not found or not els:
        return out
    from . import phases, plants, states

    chains = {}

    def before(own, pid):  # (planted after the clearing: not there to be cleared)
        if own is None:
            return True
        if pid not in chains:
            chains[pid] = set(phases.start_chain(project, pid))
        return own in chains[pid]

    own = {el.GlobalId: phases.phase_of(project, el) for el in els}
    safe = {el.GlobalId for el in els if protected(el)}  # (0.105.44: no clearing removes a protected plant)
    for pid, keys in _solar_cuts(project).items():
        for el in els:
            g = el.GlobalId
            if g not in safe and pid not in events[g] and f"plant:{g}" in keys and before(own[g], pid):
                out[g][pid] = "Remove"
    if not any(kinds for _el, _poly, _pid, kinds in found):
        return out
    kind = {}
    for el in els:
        t = _species(el)
        kind[el.GlobalId] = plants.plant_type(t) if t is not None else ""
    xy = np.array([states.position(project, el, states.BASE)[:2] for el in els], float)
    for cl, poly, pid, kinds in found:
        if not kinds:
            continue
        keep = kept(cl)  # (0.105.15: the plants it keeps although they stand inside)
        inside = shapely.contains_xy(poly, xy[:, 0], xy[:, 1])
        for k in np.flatnonzero(inside):
            g = els[k].GlobalId
            if g in keep or g in safe:
                continue
            if kind[g] in kinds and pid not in events[g] and pid not in out[g] and before(own[g], pid):
                out[g][pid] = "Remove"
    return out


def _species(plant):
    import ifcopenshell.util.element

    return ifcopenshell.util.element.get_type(plant)


def cleared(project, el) -> tuple:
    """(plants it removes, their canopy area at maturity) for a clearing: counted at its phase."""
    from . import plantlife, plants, states

    found = {e.GlobalId: (poly, pid, kinds) for e, poly, pid, kinds in _read(project)}
    if el.GlobalId not in found:
        return 0, 0.0
    poly, pid, kinds = found[el.GlobalId]
    n, canopy = 0, 0.0
    for t in plants.species_types(project).values():
        if plants.plant_type(t) not in kinds:
            continue
        spread = None
        mine = list(plants.plants_of(project, t))
        if not mine:
            continue
        # (0.100.0, Site E: 6,521 trees: every position read, then one test for them all, not a shape each)
        xy = np.array([states.position(project, p, states.BASE)[:2] for p in mine], float)
        inside = shapely.contains_xy(poly, xy[:, 0], xy[:, 1])
        for p in (q for q, ok in zip(mine, inside, strict=True) if ok):
            if plants.status_in(project, p, pid) != "Remove":
                continue
            if spread is None:
                spread = float(plantlife.value(project, t, "MatureSpread")[0])
            n += 1
            canopy += np.pi * (spread / 2.0) ** 2
    return n, canopy


GROUND, BUILDING = 2, 6  # ASPRS classes a clearing never takes out of a point cloud


def kept_classes(kinds) -> set:
    """The ASPRS classes an Area clearing of these types leaves in a point cloud (0.105.15, Fen 261222: "clearings
    also clear all points in a normal point cloud that are in the clearing ... We can refine this later"): the
    ground, buildings, and the vegetation of the types not ticked. Everything else inside goes, whatever its class
    (a cloud never classified is all of it class 0 or 1)."""
    keep = {GROUND, BUILDING}
    for k in TYPES:
        if k not in kinds:
            keep |= set(CLASSES[k])
    for k in kinds:  # (Forb and Grass share a class: ticked wins)
        keep -= set(CLASSES[k])
    return keep


def point_mask(project, pid, xy, classes, z=None) -> np.ndarray:
    """Which points ((n, 2) local, with their ASPRS classes (n,)) are cleared by phase pid: inside an Area
    clearing of that phase or an earlier one, all but the classes it leaves (`kept_classes`); and, when their
    heights z (n,) local are given, those standing in the sun's path to a Solar clearing (0.105.15:
    solarclearing.sun_bands), all but the ground's."""
    from . import phases

    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    out = np.zeros(len(xy), bool)
    found = _applied(project)
    if not found or not len(xy):
        return out
    chain = set(phases.start_chain(project, pid))
    cls = np.asarray(classes) if classes is not None else np.zeros(len(xy), int)

    def inside(poly, hit):
        x0, y0, x1, y1 = poly.bounds  # (0.100.0: the points near it first; a scan has millions)
        hit = hit & (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
        if hit.any():
            idx = np.flatnonzero(hit)
            out[idx[shapely.contains_xy(poly, xy[idx, 0], xy[idx, 1])]] = True

    for el, poly, cpid, kinds in found:
        if cpid not in chain:
            continue
        if kinds:
            inside(poly, ~np.isin(cls, list(kept_classes(kinds))))
        elif z is not None and kind_of(el) == KIND_SOLAR and el.GlobalId not in _IGNORE:
            zs = np.asarray(z, float)
            bands = _bands(project, el)
            if not bands:
                continue
            near = (cls != GROUND) & (zs >= min(b[0] for b in bands)) & (zs < max(b[1] for b in bands))
            x0, y0, x1, y1 = shapely.union_all([g for _lo, _hi, g in bands]).bounds
            near &= (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
            if not near.any():
                continue
            # (the ground under each, where the clearing is on a slope or the cloud has no ground class)
            idx = np.flatnonzero(near)
            ft = 0.3048 / project.length_unit.metres
            near[idx] = off_ground(project, np.column_stack([xy[idx], zs[idx]]), ft)
            for lo, hi, band in bands:
                inside(band, near & (zs >= lo) & (zs < hi))
    return out


# ---------------------------------------------------------------------------- a cleared copy for QGIS
# (QGIS draws a scan itself and can't leave out the points inside a polygon: Ridge makes a copy without
# them with PDAL, at Refresh, kept by what it depends on; Fen 261205: "lets see how processor intensive
# that is. Assume this would only be on refresh and not realtime in QGIS")


def tree_ids(project, pid, cloud_guid) -> set:
    """The TreeIDs of a point cloud the solar clearings of phase pid or an earlier one cut (0.93.0)."""
    from . import phases

    chain = set(phases.start_chain(project, pid))
    head = f"cloud:{cloud_guid}:"
    out, plants_cut = set(), set()
    for cpid, keys in _solar_cuts(project).items():
        if cpid in chain:
            out |= {int(k[len(head) :]) for k in keys if k.startswith(head)}
            plants_cut |= {k[len("plant:") :] for k in keys if k.startswith("plant:")}
    if plants_cut:  # a tree brought in from Ridge Points and cut: its points too, by its TreeID (SourceId)
        for guid in plants_cut:
            try:
                el = project.model.by_guid(guid)
            except RuntimeError:
                continue
            sid = (cached_pset(el, "Ridge_FromScan") or {}).get("SourceId")
            if sid not in (None, ""):
                out.add(int(sid))
    return out


def tree_mask(project, pid, cloud_guid, tid) -> np.ndarray:
    """Which points (their TreeIDs (n,)) of a point cloud are cut by the solar clearings at phase pid."""
    tid = np.asarray(tid)
    gone = tree_ids(project, pid, cloud_guid)
    if not gone or not len(tid):
        return np.zeros(len(tid), bool)
    return np.isin(tid, np.fromiter(gone, np.uint32))


def key(project, pid, cloud_guid="") -> str:
    """What the clearings take out at phase pid, as a short hash ("" when nothing)."""
    import hashlib

    from . import phases

    chain = set(phases.start_chain(project, pid))
    parts = [(el.GlobalId, kinds, poly.wkt) for el, poly, cpid, kinds in _applied(project) if cpid in chain and kinds]
    # (0.105.15: a solar clearing's sun path too: its outline and what it asks)
    parts += [(el.GlobalId, "solar", poly.wkt, tuple(sorted(solar_settings(el).items())))
              for el, poly, cpid, kinds in _applied(project)
              if cpid in chain and not kinds and kind_of(el) == KIND_SOLAR]  # fmt: skip
    if cloud_guid:
        trees = tree_ids(project, pid, cloud_guid)
        if trees:
            parts.append(("trees", tuple(sorted(trees))))
    if not parts:
        return ""
    return hashlib.sha1(repr(sorted(parts)).encode()).hexdigest()[:12]


def pdal_pipeline(project, pid, src, out, workdir, cloud_guid="", hidden=()) -> list | None:
    """The PDAL pipeline writing `out` (COPC) from the scan `src` without what the clearings of phase pid
    take out; None when they take nothing. Its outlines go in a GeoJSON in workdir (the map's CRS). hidden
    (0.105.49): the cloud's own hidden areas (local polygons, `pointclouds.hidden_areas`): every point inside one
    is left out, whatever it is."""
    from pathlib import Path

    from . import phases

    chain = set(phases.start_chain(project, pid))
    feats, suns = [], []
    for el, poly, cpid, kinds in _applied(project):
        if cpid not in chain:
            continue
        if not kinds:
            if kind_of(el) == KIND_SOLAR:  # (0.105.15) what stands in the sun's path to it
                suns += _bands(project, el)
            continue
        g = project.geom_to_map(poly)
        props = {"any": 1, "tree": int("Tree" in kinds), "shrub": int("Shrub" in kinds),
                 "low": int("Forb" in kinds or "Grass" in kinds)}  # fmt: skip
        feats.append({"type": "Feature", "properties": props, "geometry": shapely.geometry.mapping(g)})
    trees = sorted(tree_ids(project, pid, cloud_guid)) if cloud_guid else []
    hidden = [g for g in hidden if g is not None and not g.is_empty]
    if not feats and not trees and not suns and not hidden:
        return None
    crs = project.crs_string() if hasattr(project, "crs_string") else f"EPSG:{project.epsg}"
    k = key(project, pid)
    if hidden:
        import hashlib

        k += "h" + hashlib.sha1("".join(g.wkt for g in hidden).encode()).hexdigest()[:10]

    def written(name, features):
        gj = Path(workdir) / f"clearings_{k}_{name}.geojson"
        gj.write_text(json.dumps({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": crs}},
                                  "features": features}), encoding="utf-8")  # fmt: skip
        return str(gj)

    stages, gone = [str(src)], []
    if hidden:
        hf = [{"type": "Feature", "properties": {"v": 1},
               "geometry": shapely.geometry.mapping(project.geom_to_map(g))} for g in hidden]  # fmt: skip
        stages.append({"type": "filters.ferry", "dimensions": "=>HiddenByHand"})
        stages.append({"type": "filters.overlay", "dimension": "HiddenByHand", "datasource": written("hidden", hf),
                       "column": "v"})  # fmt: skip
        gone.append("(HiddenByHand == 1)")
    if feats:
        # 0.105.15 (Fen 261222: "all points in a normal point cloud that are in the clearing"): everything inside
        # but the ground, buildings and the vegetation of the types not ticked (kept_classes)
        gj = written("areas", feats)
        stages.append({"type": "filters.ferry", "dimensions": "=>ClearAny,=>ClearTree,=>ClearShrub,=>ClearLow"})
        for dim, col in (("ClearAny", "any"), ("ClearTree", "tree"), ("ClearShrub", "shrub"), ("ClearLow", "low")):
            stages.append({"type": "filters.overlay", "dimension": dim, "datasource": gj, "column": col})
        kept = (f"Classification == {GROUND} || Classification == {BUILDING} || "
                "(ClearTree == 0 && Classification == 5) || (ClearShrub == 0 && Classification == 4) || "
                "(ClearLow == 0 && Classification == 3)")  # fmt: skip
        gone.append(f"(ClearAny == 1 && !({kept}))")
    oz = project.origin[2]
    for n, (lo, hi, band) in enumerate(suns):  # (each band of the sun's path: inside it, at its heights)
        dim = f"SunBand{n}"
        feat = {
            "type": "Feature",
            "properties": {"v": 1},
            "geometry": shapely.geometry.mapping(project.geom_to_map(band)),
        }
        stages.append({"type": "filters.ferry", "dimensions": f"=>{dim}"})
        stages.append({"type": "filters.overlay", "dimension": dim, "datasource": written(f"sun{n}", [feat]),
                       "column": "v"})  # fmt: skip
        gone.append(f"({dim} == 1 && Classification != {GROUND} && Z >= {lo + oz:.3f} && Z < {hi + oz:.3f})")
    if gone:
        stages.append({"type": "filters.expression", "expression": "!(" + " || ".join(gone) + ")"})
    if trees:
        stages.append({"type": "filters.expression",
                       "expression": "!(" + " || ".join(f"TreeID == {t}" for t in trees) + ")"})  # fmt: skip
    stages.append({"type": "writers.copc", "filename": str(out)})
    return stages
