"""A retaining wall's shape (0.105.12, out of wallop.py: the outside review of 0.102.0's R7, "wallop.Shape split into
the wall's geometry and the cutting of tiles"): its settings, its line, pins and benches, its top and foot, which
operations it divides and holds back, and what the ground beside it becomes (`Shape`, in three parts: its frame, what
it holds back, the ground on each side); then the wall as built (its tops, profile lines and solid). What the wall is
and how it grades is said in wallop.py's own text, which cuts this shape into the tiles (`wallop.apply`).

Nothing here was changed by the move: 13 made-up walls grade to the same heights, to the last digit, before and
after."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely

from . import footing, kinds, log

ROLE_GRADE, ROLE_WALL = "grade", "wall"
# feet (the project's units converted)
WALL_DEFAULTS = {"Role": ROLE_GRADE, "WallThickness": 0.67, "WallCap": 0.5, "WallTop": "grade",
                 "WallStart": "inside", "WallEnd": "inside", "WallStepHeight": 1.0, "WallDaylight": 3.0,
                 "WallTopOffset": 0.0, "WallFootOffset": 0.0,
                 "WallGrades": "fixed", "WallSlopeUpper": 0.0, "WallSlopeLower": 0.0,
                 "WallFoundation": 0.0,
                 # 0.59.0 (Fen 261213, footing.py): the bottom, its footing and the face's batter (the solid only)
                 "WallEmbedment": 0.0, "WallBottom": "stepped", "WallBottomStep": 1.0, "WallFootingDepth": 0.0,
                 "WallToe": 0.0, "WallHeel": 0.0, "WallBatter": 0.0,
                 "WallType": "neighbors", "WallRetains": "auto", "WallFreeTop": "ground", "WallHeight": 3.0,
                 "WallTopStartZ": 0.0, "WallTopEndZ": 0.0,
                 "WallBehindSection": "", "WallFrontSection": "",  # 0.59.0: a cross-section for a bench, or ""
                 "WallBenchBehind": 0.0, "WallBenchBehindSlope": 0.0, "WallDaylightBehind": 3.0,
                 "WallBenchFront": 0.0, "WallBenchFrontSlope": 0.0, "WallDaylightFront": 3.0,
                 "WallStartMeet": 50.0, "WallStartSlopeBehind": 3.0, "WallStartSlopeFront": 3.0,
                 "WallEndMeet": 50.0, "WallEndSlopeBehind": 3.0, "WallEndSlopeFront": 3.0}  # fmt: skip
TOPS = (("grade", "Follows the grade"), ("step", "Stepped"))
ENDS = (("inside", "Wall tapers inside its length"), ("outside", "Wall tapers past its end"))
FACES = (
    ("", "(inherited)"),
    ("auto", "Automatic: the lower side"),
    ("left", "On the left"),
    ("right", "On the right"),
)
HEIGHTS = (
    ("", "(inherited)"),
    ("top", "Top of Wall set here"),
    ("foot", "Bottom of Wall set here"),
    ("both", "Top and Bottom of Wall set here"),
)  # (0.59.0, Fen 261213: the words spelled out)
# its own settings, in the panel's order; and with them the one of an Alignment's that a wall uses too (its fillet)
OWN_KEYS = ("WallTop", "WallType", "WallThickness", "WallCap", "WallBatter", "WallStepHeight",
            "WallEmbedment", "WallBottom", "WallBottomStep", "WallFootingDepth", "WallToe", "WallHeel",
            "WallDaylight",
            "WallRetains", "WallFreeTop", "WallHeight", "WallTopStartZ", "WallTopEndZ",
            "WallGrades", "WallTopOffset", "WallFootOffset", "WallSlopeUpper", "WallSlopeLower",
            "WallBehindSection", "WallBenchBehind", "WallBenchBehindSlope", "WallDaylightBehind",
            "WallFrontSection", "WallBenchFront", "WallBenchFrontSlope", "WallDaylightFront",
            "WallStart", "WallStartMeet", "WallStartSlopeBehind", "WallStartSlopeFront",
            "WallEnd", "WallEndMeet", "WallEndSlopeBehind", "WallEndSlopeFront")  # fmt: skip
# the panel's order (OWN_KEYS keeps its own: the grading's signature reads it). 0.60.1 (Fen 261214: "Where no base
# slopes to ground ... should be up above under fillet radius", "Below Ground section should be at the end below
# 'End' section")
BELOW_GROUND_KEYS = ("WallEmbedment", "WallBottom", "WallBottomStep", "WallFootingDepth", "WallToe", "WallHeel")
OPTION_KEYS = (*OWN_KEYS[:6], "Fillet", "WallDaylight",
               *(k for k in OWN_KEYS[6:] if k not in BELOW_GROUND_KEYS and k != "WallDaylight"),
               *BELOW_GROUND_KEYS)  # fmt: skip
TEXT_KEYS = (
    "WallTop",
    "WallStart",
    "WallEnd",
    "WallGrades",
    "WallType",
    "WallRetains",
    "WallFreeTop",
    "WallBottom",
    "WallBehindSection",
    "WallFrontSection",
)  # (words)
# 0.59.0: in the signature only once set (a wall graded before is not graded again for them)
SINCE_059 = ("WallBehindSection", "WallFrontSection")
# 0.59.0: what shapes the wall as built and not the ground (kept out of its grading's signature: footing.py)
SOLID_KEYS = (
    "WallEmbedment",
    "WallBottom",
    "WallBottomStep",
    "WallFootingDepth",
    "WallToe",
    "WallHeel",
)  # (0.61.0: the batter grades the ground behind the wall too, so it is in the signature)
TYPES = (("neighbors", "To neighboring operations"), ("free", "Freestanding"))  # 0.57.0
RETAINS = (("auto", "Automatic: the higher side"), ("left", "Its left"), ("right", "Its right"))
FREE_TOPS = (("ground", "Follows the ground behind, plus a height"), ("drawn", "At the heights drawn"),
             ("even", "Even from its start to its end"))  # fmt: skip
GRADES = (("fixed", "Fixed"), ("relative", "Relative"))  # 0.56.4: how its top and foot are set from its neighbors
REACH_FT = (
    50.0  # how far from the wall an operation's base may be and still be named its neighbor in the panel (feet)
)
FADE_FT = 10.0  # near the wall's ends an operation is held back less and less, over this length (feet)
SHADOW_FT = 150.0  # how far from the wall an operation's base may be and still be held back by it (feet)
MIN_RISE_FT = 0.05  # less between the two sides than this: nothing to retain, no wall there (feet)
BASE_EDGE_FT = 0.3  # the first base's own grade is carried this far past where it was met (feet): see `ground`
STEP_TOL_FT = 0.005  # an operation changed the ground at a point when its tile is this far from the one before (feet)
# (in its signature, so a terrain graded the way of an earlier version is done again)
SIGNATURE = "retaining wall: faces and bases' edges as break lines, first base (round a corner along each point's own way), ends that meet, held back by the tiles (0.61.0)"  # noqa: E501


def is_wall(el) -> bool:
    from . import grading

    return grading.kind_of(el) == grading.LINEAR and str(grading.params(el).get("Role") or ROLE_GRADE) == ROLE_WALL


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def line_of(el) -> np.ndarray:
    """The wall's line in plan as built: its corners' fillets and (0.48) a Bezier's curve traced."""
    from . import stations

    return np.asarray(stations._graded_line(el), float)[:, :2]


def settings(project, el) -> dict:
    """The wall's settings in the project's units: thickness, cap, offsets, how its top runs, each end."""
    from . import grading

    prm = grading.params(el)
    ft = _ft(project)

    def num(k, lo=0.0, scale=ft):
        v = prm.get(k)
        return max(float(WALL_DEFAULTS[k] if v in ("", None) else v), lo) * scale

    def signed(k):
        v = prm.get(k)
        return float(0.0 if v in ("", None) else v) * ft

    def end(which):
        kind = prm.get(f"Wall{which}")
        return {"kind": "outside" if kind == "outside" else "inside",
                "meet": min(num(f"Wall{which}Meet", 0.0, 1.0), 100.0) / 100.0,
                "behind": num(f"Wall{which}SlopeBehind", 0.0, 1.0),
                "front": num(f"Wall{which}SlopeFront", 0.0, 1.0)}  # fmt: skip

    # (a wall from before 0.55 whose end "Steps down": its top is stepped, its ends taper inside)
    old_step = "step" in (prm.get("WallStart"), prm.get("WallEnd"))
    stepped = prm.get("WallTop") == "step" or (prm.get("WallTop") in ("", None, "grade") and old_step)
    # 0.56.4 (Fen 261213): "Grades above and below". Fixed: the top and foot offsets, as before. Relative: from the
    # upper operation's base the ground runs down to the wall at 1 in this, and that is its top; from the lower's it
    # runs up at 1 in this, and that is its foot (0: level, as Fixed with no offset)
    free = prm.get("WallType") == "free"
    relative = prm.get("WallGrades") == "relative" and not free

    def text(k, allowed):
        v = str(prm.get(k) or WALL_DEFAULTS[k])
        return v if v in allowed else WALL_DEFAULTS[k]

    def bench(which):
        return {"width": num(f"WallBench{which}"), "slope": float(prm.get(f"WallBench{which}Slope") or 0.0) / 100.0,
                "run": num(f"WallDaylight{which}", 0.0, 1.0),
                "section": str(prm.get(f"Wall{which}Section") or "")}  # fmt: skip

    def elevation(k):
        v = prm.get(k)
        return None if v in ("", None) or abs(float(v)) < 1e-12 else float(v) - project.origin[2]

    height = prm.get("WallHeight")
    return {"thickness": num("WallThickness", 0.1), "cap": num("WallCap"), "step": num("WallStepHeight", 0.1),
            "foundation": num("WallFoundation"),  # (0.57.0: below the ground in front; 0.59.0: its embedment)
            **footing.settings(prm, num),  # (0.59.0) its bottom, footing and batter
            "daylight": num("WallDaylight", 0.0, 1.0),
            # (0.58.0, Fen 261213: "At the heights drawn settings should have a top offset"; Even too)
            "top_offset": 0.0 if relative or (free and prm.get("WallFreeTop") not in ("drawn", "even"))
            else signed("WallTopOffset"),
            "foot_offset": 0.0 if relative else signed("WallFootOffset"),
            "grades": "relative" if relative else "fixed",
            "slope_upper": num("WallSlopeUpper", 0.0, 1.0) if relative else 0.0,
            "slope_lower": num("WallSlopeLower", 0.0, 1.0) if relative else 0.0,
            "top": "step" if stepped else "grade", "start": end("Start"), "end": end("End"),
            # 0.57.0: a Freestanding wall's own heights (the module text)
            "type": "free" if free else "neighbors",
            "retains": text("WallRetains", ("auto", "left", "right")),
            "free_top": text("WallFreeTop", ("ground", "drawn", "even")),
            "height": (WALL_DEFAULTS["WallHeight"] if height in ("", None) else float(height)) * ft,
            "top_start": elevation("WallTopStartZ"), "top_end": elevation("WallTopEndZ"),
            "behind": bench("Behind"), "front": bench("Front")}  # fmt: skip


def extended(line, before: float, after: float) -> np.ndarray:
    """The wall's line carried on past its drawn ends by these lengths (an end that tapers past it)."""
    out = np.asarray(line, float).copy()
    if before > 0:
        u = out[0] - out[1]
        out = np.vstack([out[0] + u / max(float(np.hypot(*u)), 1e-12) * before, out])
    if after > 0:
        u = out[-1] - out[-2]
        out = np.vstack([out, out[-1] + u / max(float(np.hypot(*u)), 1e-12) * after])
    return out


@dataclass
class Pin:
    """A station's settings for the wall: its top or foot (local elevations; None: inherited), its face from here on
    ("": as before it)."""

    d: float  # along the drawn line
    top: float | None
    foot: float | None
    face: str
    key: str = ""
    behind: str = ""  # (0.59.0) a Freestanding wall's bench from here on: a cross-section, BASIC_BENCH, "": as before
    front: str = ""


def pins(project, el) -> list[Pin]:
    """The wall's stations, in order along the line, with what each sets."""
    from . import stations

    try:
        lay = stations.layout(project, el)
    except Exception as e:  # (said; the wall as inherited)
        log.caught(e, f"retaining wall {el.Name}: its stations")
        return []
    recs = stations.records(el)
    oz = project.origin[2]
    out = []
    for s in lay.stations:
        if s.distance is None:
            continue
        r = recs.get(s.key, {})
        hts = str(r.get("wall_heights") or "")
        top = r.get("wall_top") if hts in ("top", "both") else None
        foot = r.get("wall_foot") if hts in ("foot", "both") else None
        top = None if top in ("", None) else float(top) - oz
        foot = None if foot in ("", None) else float(foot) - oz
        out.append(
            Pin(
                float(s.distance),
                top,
                foot,
                str(r.get("wall_face") or ""),
                s.key,
                str(r.get("wall_behind_section") or ""),
                str(r.get("wall_front_section") or ""),
            )
        )
    out.sort(key=lambda p: (p.d, p.key))
    return out


BASIC_BENCH = "basic"  # a station's bench: the basic bench (its width and slope), whatever the wall has


def benches(d, ps: list, general: str, which: str) -> np.ndarray:
    """Each distance's bench on one side ("behind" or "front"): a cross-section's name, or "" for the basic bench
    (its width and slope): the wall's own, then each station's from it on."""
    d = np.atleast_1d(np.asarray(d, float))
    out = np.full(len(d), str(general or ""), object)
    for p in ps:
        v = getattr(p, which)
        if v:
            out[d >= p.d - 1e-9] = "" if v == BASIC_BENCH else v
    return out


def bench_profile_z(prof, zf, off):
    """A cross-section as a wall's bench: heights at distances off out from the face (at heights zf): its left side's
    points (each a width and a slope in %) one after another, a flat base of half its width where it has none; and
    how wide it is. Past its width it stays at its last height (the caller runs it to the ground)."""
    segs = list(prof.left) or [("EdgeOfBase", prof.base_width / 2.0, 0.0)]
    z = np.asarray(zf, float).copy()
    start = 0.0
    off = np.asarray(off, float)
    for _tag, w, s in segs:
        w = float(w)
        z = z + np.clip(off - start, 0.0, w) * float(s) / 100.0
        start += w
    return z, start


def faces(d, ps: list) -> np.ndarray:
    """The face set at each distance: "auto", "left" or "right" (the last station at or before it that sets one)."""
    d = np.atleast_1d(np.asarray(d, float))
    out = np.full(len(d), "auto", object)
    for p in ps:
        if p.face in ("auto", "left", "right"):
            out[d >= p.d - 1e-9] = p.face
    return out


@dataclass
class Plan:
    """Along the wall: which side is the face, the two sides' grades inherited, and what they become."""

    d: np.ndarray  # along the drawn line
    low_left: np.ndarray  # the face (the lower side) is on the left
    inherited_high: np.ndarray
    inherited_low: np.ndarray
    high: np.ndarray  # the retained ground at the wall's back, after the stations and the ends
    low: np.ndarray  # the ground at its face


def curve_top(project, el, d):
    """0.48 (Fen 261211: "retaining walls, which I would like the bezier to affect the verticals by default"): a
    Bezier wall's top along it (local elevations at the drawn line's distances d), its handles shaping the heights
    as in Blender; None for a wall that isn't a Bezier."""
    from . import armature, grading

    prm = grading.params(el)
    hs = grading.handles_of(prm)
    if not hs or all(h is None for h in hs):
        return None
    line = armature.bezier(prm["points"], hs, False, heights="curve")
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line[:, :2], axis=0).T))])
    return np.interp(np.atleast_1d(np.asarray(d, float)), cum, line[:, 2])


def drawn_top(project, el, d) -> np.ndarray:
    """The line's own heights at the drawn line's distances d (a Bezier's curve traced), held past its ends: a
    Freestanding wall's top "At the heights drawn" (0.57.0)."""
    from . import armature, grading, stations

    ct = curve_top(project, el, d)
    if ct is not None:
        return ct
    prm = grading.params(el)
    line = np.asarray(armature.process(prm["points"], stations.line_settings(el, prm), False), float)
    if line.shape[1] < 3:
        return np.full(len(np.atleast_1d(d)), np.nan)
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line[:, :2], axis=0).T))])
    return np.interp(np.atleast_1d(np.asarray(d, float)), cum, line[:, 2])


def free_top(project, el, d, behind, st=None) -> np.ndarray:
    """A Freestanding wall's top along it (0.57.0, Fen 261213: "the top comes first"): the ground behind it (at the
    distances d) plus its height; the heights drawn; or even from its top at its start to its top at its end (an
    end with no top typed: the ground behind there plus its height)."""
    st = st or settings(project, el)
    d, behind = np.atleast_1d(np.asarray(d, float)), np.atleast_1d(np.asarray(behind, float))
    by_ground = behind + st["height"]
    if st["free_top"] == "drawn":
        z = drawn_top(project, el, d)
        return np.where(np.isfinite(z), z, by_ground)
    if st["free_top"] == "even" and len(d):
        length = float(shapely.LineString(line_of(el)).length)
        a = st["top_start"] if st["top_start"] is not None else float(np.interp(0.0, d, by_ground))
        b = st["top_end"] if st["top_end"] is not None else float(np.interp(length, d, by_ground))
        return np.interp(d, [0.0, max(length, 1e-9)], [a, b])
    return by_ground


def retained_side(project, el, zl, zr, st=None) -> str:
    """The side a Freestanding wall retains: as set, or (Automatic) the side whose ground is higher along it, on
    the whole (one side all along: the face never flips), its left where the two are level."""
    st = st or settings(project, el)
    if st["retains"] in ("left", "right"):
        return st["retains"]
    diff = np.asarray(zl, float) - np.asarray(zr, float)
    diff = diff[np.isfinite(diff)]
    return "right" if len(diff) and float(np.mean(diff)) < -1e-6 else "left"


def plan(project, el, d, zl, zr) -> Plan:
    """What the wall does along it, from the two sides' own grades just left (zl) and right (zr) of it (a Bezier
    wall: its curve's heights its top, the retained ground its cap below it). A Freestanding wall (0.57.0): zl and
    zr are the ground beside it; its top is its own (`free_top`), its foot the ground in front."""
    d, zl, zr = (np.atleast_1d(np.asarray(a, float)) for a in (d, zl, zr))
    ps = pins(project, el)
    fc = faces(d, ps)
    st = settings(project, el)
    if st["type"] == "free":  # (Automatic: the face on the side it doesn't retain, all along)
        fc = np.where(fc == "auto", "right" if retained_side(project, el, zl, zr, st) == "left" else "left", fc)
    low_left = np.where(fc == "left", True, np.where(fc == "right", False, zl <= zr)).astype(bool)
    ih = np.where(low_left, zr, zl)
    il = np.where(low_left, zl, zr)
    ct = curve_top(project, el, d) if st["type"] != "free" else None
    if ct is not None:
        ih = ct - st["cap"]
    if st["type"] == "free":
        ih = free_top(project, el, d, ih, st) - st["cap"]

    def shift(which, inh):
        known = [(p.d, getattr(p, which)) for p in ps]
        if not any(v is not None for _d, v in known) or not len(d):
            return np.zeros(len(d))
        xs = np.array([k for k, _v in known])
        at = np.interp(xs, d, inh)
        ds = np.array([0.0 if v is None else v - a for (_k, v), a in zip(known, at)])
        return np.interp(d, xs, ds)

    hi = ih + shift("top", ih) + st["top_offset"]  # (0.54: the whole wall's top and foot, up or down)
    lo = il + shift("foot", il) + st["foot_offset"]
    return Plan(d, low_left, ih, il, hi, lo)  # (its ends: Shape._meet_at_ends)


def at_station(project, el, sid, key) -> tuple:
    """(top, foot, face) inherited at a station (local elevations; the face "left" or "right"): what its rows show
    gray. (None, None, "") where it can't be worked out."""
    from . import phases, regrade, stations

    s = next((t for t in stations.layout(project, el).stations if t.key == key), None)
    if s is None or s.distance is None or sid is None:
        return None, None, ""
    try:
        start = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).cell_ground()
        shape = Shape(project, el, sid, start)
        k = int(np.argmin(np.abs(shape.d - s.distance)))
        if shape.free:  # (0.57.0: its own top, less its cap, and the ground in front)
            pl = shape.plan
            return float(pl.inherited_high[k]), float(pl.inherited_low[k]), "left" if pl.low_left[k] else "right"
        zl, zr = float(shape.inherited["left"][k]), float(shape.inherited["right"][k])
        ps = [p for p in pins(project, el) if p.key != key] + [Pin(s.distance, None, None, "", key)]
        fc = faces([s.distance], sorted(ps, key=lambda p: (p.d, p.key)))[0]
        left = fc == "left" or (fc == "auto" and zl <= zr)
        hi, lo = (zr, zl) if left else (zl, zr)
        ct = curve_top(project, el, [s.distance])
        if ct is not None:  # (a Bezier wall: its curve's height, less its cap)
            hi = float(ct[0]) - settings(project, el)["cap"]
        return float(hi), float(lo), "left" if left else "right"
    except Exception as e:  # (shown as nothing: said in the log)
        log.caught(e, f"retaining wall {el.Name}: its grades at a station")
        return None, None, ""


def neighbors(project, el, sid, ground=None) -> dict:
    """{"left": [elements], "right": [elements]} in the list's (run) order: the operations shown, switched on and
    not walls, whose base lies within reach of the wall's line, on the side their base is on."""
    from . import grading, operations, sections

    line = line_of(el)
    if len(line) < 2:
        return {"left": [], "right": []}
    wall = shapely.LineString(line)
    reach = REACH_FT * _ft(project)
    out = {"left": [], "right": []}
    order = {e.GlobalId: k for k, e in enumerate(operations.operations(project, sid))}
    for other in grading.elements(project, sid=sid):
        if other == el or is_wall(other) or not operations.enabled(project, other, sid):
            continue
        try:
            region = grading.Design(project, other, ground or (lambda xy: np.zeros(len(xy)))).region
        except Exception as e:  # (one that can't be worked out divides nothing; noted)
            log.caught(e, f"retaining wall {el.Name}: reading {other.Name}")
            continue
        if region is None or region.is_empty or shapely.distance(wall, region) > reach:
            continue
        near = shapely.get_coordinates(shapely.shortest_line(wall, region))[1]
        _d, o = sections.locate(line, near[None, :])
        if abs(float(o[0])) < 1e-6:  # (the base crosses the wall: its centre decides)
            _d, o = sections.locate(line, np.asarray(region.representative_point().coords)[:1])
        out["left" if float(o[0]) > 0 else "right"].append(other)
    for side in out:
        out[side].sort(key=lambda e: order.get(e.GlobalId, 1e9))
    return out


def problems(project, el, sid) -> list[str]:
    """What keeps the wall from doing what it should, in plain words."""
    from . import grading, operations

    if settings(project, el)["type"] == "free":  # (0.57.0: it needs no neighbor)
        return []
    nb = neighbors(project, el, sid)
    out = []
    for side in ("left", "right"):
        if not nb[side]:
            out.append(f"Nothing on its {side}: draw it between the operations it divides")
    order = [e.GlobalId for e in operations.operations(project, sid)]
    mine = order.index(el.GlobalId) if el.GlobalId in order else -1
    later = [e.Name or "?" for side in nb.values() for e in side
             if e.GlobalId in order and order.index(e.GlobalId) > mine]  # fmt: skip
    if later:
        out.append("Put it below the operations it divides in the list (" + ", ".join(later) + " come after it)")
    # 0.48 (agreed 261210: "a wall drawn over an operation's flat base: warn, change nothing")
    wall = shapely.LineString(line_of(el))
    ft = _ft(project)
    for side in nb.values():
        for other in side:
            try:
                base = grading.Design(project, other, lambda xy: np.zeros(len(xy))).region
            except Exception as e:  # (said in the log; nothing to warn of)
                log.caught(e, f"retaining wall {el.Name}: {other.Name}'s base")
                continue
            if base is None or base.is_empty:
                continue
            inside = wall.intersection(base.buffer(-0.5 * ft))
            if not inside.is_empty and inside.length > 1.0 * ft:
                out.append(f"It crosses {grading.tag_of(other)} {other.Name or ''}'s base for "
                           f"{inside.length / ft:,.0f} ft: a wall changes nothing inside a base (it keeps its own "
                           "grade there); move the wall to the base's edge")  # fmt: skip
    return out


def reach(project, el, sid, grade):
    """Where the wall may change the terrain: round its line, as far out as it can hold an operation back (an end
    that tapers past it is far shorter than that)."""
    st = settings(project, el)
    return shapely.LineString(line_of(el)).buffer(SHADOW_FT * _ft(project) + st["thickness"])


def signature(project, el, sid) -> list:
    """What the wall's grading depends on: its line, its settings, its stations' settings, and each neighbor's
    signature."""
    from . import grading

    prm = grading.params(el)
    vals = [prm.get(k) for k in sorted(WALL_DEFAULTS) if k not in SOLID_KEYS
            and not (k in SINCE_059 and prm.get(k) in ("", None))]  # fmt: skip
    out = [SIGNATURE, np.round(line_of(el), 6).tolist(), vals,
           [[round(p.d, 6), p.top, p.foot, p.face] + ([p.behind, p.front] if p.behind or p.front else [])
            for p in pins(project, el)]]  # fmt: skip
    from . import profiles

    for name in sorted({prm.get(k) for k in SINCE_059} | {x for p in pins(project, el) for x in (p.behind, p.front)}):
        if name and name != BASIC_BENCH:  # (a bench's cross-section: what it is now)
            prof = profiles.get(project, name) or profiles.preset(name, project)
            if prof is not None:
                out.append(["bench", name, list(prof.left), prof.base_width, prof.cut_run, prof.fill_run])
    nb = {"left": [], "right": []} if settings(project, el)["type"] == "free" else neighbors(project, el, sid)
    for side in ("left", "right"):
        for other in nb[side]:
            out.append([side, other.GlobalId, kinds.operation(other).signature(project, other, sid)])
    return out


def _frame_points(line, added: float, ft: float, thickness: float):
    """Along the wall as built: (distance along the drawn line, point, the way to its left face) every foot and
    at every corner. At a corner the way to the face is along the corner's own line (the mitre: both faces turn
    their corner there), and the points nearer the corner than the faces cross are left out: taken square to
    each stretch, the wall's body missed its corner outside and folded over itself inside (0.55, Fen 261212:
    "The corner of the retaining wall ends up missing the corner")."""
    from . import sections

    line = np.asarray(line, float)
    cum, u = sections._frame(line)
    dx = np.unique(np.concatenate([np.arange(0.0, cum[-1], ft), cum]))
    k = np.clip(np.searchsorted(cum, dx, side="right") - 1, 0, len(u) - 1)
    pt = line[k] + u[k] * (dx - cum[k])[:, None]
    n = np.column_stack([-u[k, 1], u[k, 0]])
    keep = np.ones(len(dx), bool)
    for v in range(1, len(line) - 1):
        a, b = u[v - 1], u[v]
        cos_full = float(np.clip(a @ b, -1.0, 1.0))
        if cos_full > 1.0 - 1e-9:
            continue  # (straight on)
        half = np.arccos(cos_full) / 2.0
        m = np.array([-(a[1] + b[1]), a[0] + b[0]])
        m = m / max(float(np.hypot(*m)), 1e-12) / max(np.cos(half), 0.35)  # (a hairpin's mitre no longer than 3x)
        at = int(np.argmin(np.abs(dx - cum[v])))
        n[at] = m
        near = (np.abs(dx - cum[v]) < thickness / 2 * np.tan(half) + 1e-9) & (np.arange(len(dx)) != at)
        keep &= ~near
    keep[0] = keep[-1] = True
    return dx[keep] - added, pt[keep], n[keep]


class _Frame:
    """The first part of `Shape`: the wall laid out (its footprint, its top and foot along it, its neighbors' first
    bases, its ends)."""

    def __init__(self, project, el, sid, start, nb=None, steps=None):
        from . import grading, operations

        self.project, self.el, self.sid = project, el, sid
        self.ft = _ft(project)
        st = self.st = settings(project, el)
        self.wall = shapely.LineString(line_of(el))  # (as drawn; `_build` sets it as built)
        self.t = st["thickness"]
        self.daylight = st["daylight"]  # where no base is met, and past its ends: to the ground at 1 in this
        self.fade = FADE_FT * self.ft  # near its ends an operation is held back less and less over this
        self.start = start
        self.free = st["type"] == "free"  # (0.57.0: Freestanding; no neighbors, holds nothing back)
        self.nb = {"left": [], "right": []} if self.free else (nb or neighbors(project, el, sid, start))
        # the terrain's tiles as each operation above the wall left them (regrade.RegradeRun.steps), when the wall
        # is being graded: `own_side` takes an operation's work out of the ground from these. None: outside a
        # regrade (the wall's body, the preview), where the ground is not asked for.
        self.steps = steps
        self.above = []  # every operation above the wall that is on, whatever its kind, in the list's order
        self._samplers: dict = {}
        # every operation above the wall in the list, in its order (a wall divides what was graded before it)
        self.ops = []
        for other in [] if self.free else operations.operations(project, sid):
            if other == el:
                break
            if operations.enabled(project, other, sid):
                self.above.append(other)
            if is_wall(other) or grading.kind_of(other) not in (grading.AREA, grading.LINEAR):
                continue
            if not operations.enabled(project, other, sid):
                continue
            try:
                design = grading.Design(project, other, start, sid=sid)
                base = design.region
                near = base is not None and not base.is_empty
                if near and shapely.distance(self.wall, base) <= SHADOW_FT * self.ft:
                    shapely.prepare(base)
                    self.ops.append((other, design, base))
            except Exception as e:  # (said; the wall takes no account of that one)
                log.caught(e, f"retaining wall {el.Name}: reading {other.Name}")
        self.bases = shapely.union_all([b for _o, _d, b in self.ops]) if self.ops else None  # every base near it
        if self.bases is not None:
            shapely.prepare(self.bases)
        # the wall as drawn; then, where an end tapers past it, carried on by what that end's slopes need
        self._build(line_of(el), 0.0)
        ends = self._end_lengths()
        # how long each end's taper is (the longer of its two slopes' runs; at least a foot): along it an operation
        # is held back less and less, as the wall itself stands lower and lower (`_rebuilt`)
        self.taper = {name: max(max(ends[name]), 1.0 * self.ft) for name in ("start", "end")}
        before = max(ends["start"]) if st["start"]["kind"] == "outside" else 0.0
        after = max(ends["end"]) if st["end"]["kind"] == "outside" else 0.0
        if before > 0 or after > 0:
            self._build(extended(line_of(el), before, after), before)
        self._meet_at_ends()
        pl = self.plan
        rise = pl.high - pl.low
        self.z_left = np.where(pl.low_left, pl.low, pl.high)
        self.z_right = np.where(pl.low_left, pl.high, pl.low)
        self.there = (rise >= -1e-9).astype(float)  # (a station's face on the higher side: nothing changes there)

    def _build(self, line, added: float) -> None:
        """Everything that follows from the wall's line as built: its footprint, the points along it, and from
        each of them square out on each side the first base met (`first`), which gives each side its own grade."""
        st = self.st
        self.line, self.added = np.asarray(line, float), float(added)
        self.wall = shapely.LineString(self.line)
        self.length = float(self.wall.length)
        # its footprint: the line's thickness, square at its ends and its corners (the two faces and the ends are
        # its outline: the break lines)
        self.footprint = self.wall.buffer(self.t / 2, cap_style="flat", join_style="mitre")
        self.zone = self.wall.buffer(self.t / 2 + SHADOW_FT * self.ft)
        self.d, self.pt, self.n = _frame_points(self.line, self.added, self.ft, self.t)
        self.first = {"left": self._first_base(+1.0), "right": self._first_base(-1.0)}
        self.inherited = {side: f["grade"] for side, f in self.first.items()}
        self.plan = plan(self.project, self.el, self.d, self.inherited["left"], self.inherited["right"])
        if st["grades"] == "relative" and (st["slope_upper"] > 0 or st["slope_lower"] > 0):
            self._relative_grades()
        del st

    def _relative_grades(self) -> None:
        """Grades above and below, Relative (0.56.4, Fen 261213: "Grade down from upper, 1:" and "Grade up from
        lower, 1:"): where a side met a base, its grade at the wall is that base's grade carried to the wall at the
        slope, down from the upper side's and up from the lower side's, so the ground between the face and the base
        is that slope (`ground` runs it straight from the face to the base). Which side is upper is the plan's,
        point by point. Where a side met no base its grade stays the ground's."""
        st, pl = self.st, self.plan
        for side, upper_where in (("left", ~pl.low_left), ("right", pl.low_left)):
            f = self.first[side]
            met = np.isfinite(f["far"]) & np.isfinite(f["base_z"])
            run_up = np.where(upper_where, st["slope_upper"], st["slope_lower"])
            sign = np.where(upper_where, -1.0, 1.0)  # (down from the upper side; up from the lower)
            g = self.inherited[side].copy()
            k = met & (run_up > 0)
            g[k] = f["base_z"][k] + sign[k] * f["far"][k] / run_up[k]
            self.inherited[side] = g
            f["grade"] = g
        self.plan = plan(self.project, self.el, self.d, self.inherited["left"], self.inherited["right"])

    def _first_base(self, sign: float) -> dict:
        """From each point along the wall, square out from its face on one side: how far to the first base met
        (inf: none within reach), which operation's, that base's grade there, and the side's own grade at the
        wall (the base's, carried straight to it; with no base, the ground as the operations not held back there
        grade it).

        0.55 (Fen 261212: "can we just have it so those perpendicular paths that come off from the wall vertex
        just hit the first operations base rail and then stops, doesnt continue to subsequent rails? ... then we
        don't have to set a distance"). 0.54 took the base nearest each point of the ground, up to 50 ft off: a
        path's far leg, over the slopes between."""
        length = np.maximum(np.hypot(*self.n.T), 1e-12)
        out = sign * self.n / length[:, None]
        face = self.pt + sign * self.n * (self.t / 2)
        reach = SHADOW_FT * self.ft
        rays = shapely.linestrings(np.stack([face + out * 1e-6, face + out * reach], axis=1))
        pts = shapely.points(face)
        far = np.full(len(face), np.inf)
        which = np.full(len(face), -1)
        for i, (_other, _design, base) in enumerate(self.ops):
            hit = shapely.intersection(rays, base)
            dist = np.where(shapely.is_empty(hit), np.inf, shapely.distance(pts, hit))
            nearer = dist < far
            far[nearer], which[nearer] = dist[nearer], i
        # A ray that passes the base beside it. Round the outside of a bend the rays fan apart, and a pad's corner
        # in the gap between two of them is missed: the ray runs on to whatever lies behind (0.55 on Site A:
        # at the wall's corner the "first base" was 20 and 49 ft off where its neighbors were 1.4, the foot took
        # that far base's grade, a foot lower, and the ground was pulled down to it: "at the corner of the wall
        # there is a hole in the ground", "it juts down quite a bit"). So: the nearest base on this side, where it
        # is much nearer than what the ray met.
        near_d = np.full(len(face), np.inf)
        near_i = np.full(len(face), -1)
        near_xy = np.full((len(face), 2), np.nan)
        for i, (_other, _design, base) in enumerate(self.ops):
            line = shapely.shortest_line(pts, base)
            end = shapely.get_coordinates(line).reshape(-1, 2, 2)[:, 1]
            dist = shapely.length(line)
            same_side = ~shapely.intersects(line, self.wall) | (dist < 1e-9)
            ahead = ((end - face) * out).sum(axis=1) > -1e-9  # (not behind the face)
            ok = same_side & ahead & (dist < near_d)
            near_d[ok], near_i[ok], near_xy[ok] = dist[ok], i, end[ok]
        missed = np.isfinite(near_d) & (far > np.maximum(3.0 * near_d, near_d + 3.0 * self.ft))
        far[missed], which[missed] = near_d[missed], near_i[missed]
        grade = np.full(len(face), np.nan)
        base_z = np.full(len(face), np.nan)
        for i, (other, design, _base) in enumerate(self.ops):
            k = np.flatnonzero(which == i)
            if not len(k):
                continue
            try:
                at = face[k] + out[k] * (far[k] + 1e-3 * self.ft)[:, None]  # (a hair inside it: its base's grade)
                m = missed[k]
                if m.any():  # (the nearest point of it, a hair further in from the face)
                    way = near_xy[k][m] - face[k][m]
                    way = way / np.maximum(np.hypot(*way.T), 1e-12)[:, None]
                    at[m] = near_xy[k][m] + way * (1e-3 * self.ft)
                base_z[k] = design.grade(at, self.start(at))
            except Exception as e:  # (said beside the wall, never silently)
                log.caught(e, f"retaining wall {self.el.Name}: {other.Name}'s base")
                far[k], which[k] = np.inf, -1
        grade[:] = base_z
        none = ~np.isfinite(grade)
        if none.any():
            q = face[none] + out[none] * (0.1 * self.ft)
            grade[none] = self._fold(q, self._relate(q), hold=True)
        return {"far": far, "which": which, "base_z": base_z, "grade": grade, "face": face, "out": out}

    def _end_lengths(self) -> dict:
        """{"start": (behind, in front), "end": …}: how long each end's two tapers are, from the two sides' grades
        at that end and the end's slopes (a slope of 1:3 over a foot of height: 3 ft)."""
        pl = self.plan
        got = {}
        for name, k in (("start", 0), ("end", -1)):
            e = self.st[name]
            rise = float(pl.high[k] - pl.low[k])
            if not np.isfinite(rise) or rise <= 0:
                got[name] = (0.0, 0.0)
                continue
            got[name] = ((1.0 - e["meet"]) * rise * e["behind"], e["meet"] * rise * e["front"])
        return got

    def _meet_at_ends(self) -> None:
        """At each end of the wall as built the two sides meet, at a height between them (halfway unless set), the
        ground behind coming down to it and the ground in front coming up to it, each at its own slope.

        0.55 (Fen 261212: "The ground always has to meet at the end of the retaining wall, right now it seems
        like the mesh is doing it in a kind of uncontrolled way"). Until then only the retained ground ramped,
        down to the foot, over a typed length."""
        pl = self.plan
        hi, lo = pl.high.copy(), pl.low.copy()
        for name, k, x in (("start", 0, self.d - self.d[0]), ("end", -1, self.d[-1] - self.d)):
            e = self.st[name]
            rise = float(pl.high[k] - pl.low[k])
            if not np.isfinite(rise) or rise <= 0:
                continue
            meet = float(pl.low[k]) + e["meet"] * rise
            if e["behind"] > 0:
                hi = np.minimum(hi, meet + x / e["behind"])
            if e["front"] > 0:
                lo = np.maximum(lo, meet - x / e["front"])
        self.plan = Plan(pl.d, pl.low_left, pl.inherited_high, pl.inherited_low, hi, np.minimum(lo, hi))

    def _lean(self) -> np.ndarray:
        """At each of the wall's points, how far its top stands back from its foot (footing.lean_at): its batter over
        its height from the bottom of its stem to the ground it holds."""
        st, pl = self.st, self.plan
        stem = np.asarray(pl.low, float) - st["embedment"] + st["footing_depth"]
        return footing.lean_at(pl.high, stem, st["batter"])

    FAN_DEG = 5.0  # a point this far round from its stretch's square line is in a corner's fan (0.61.0)

    def _fan(self, q, dd, left, off, over, within) -> tuple:
        """The points beside the wall that lie round the outside of a corner, off every square line (more than
        FAN_DEG from the way out at the corner), and where each meets the first base along its own way from the
        corner's face: (their indices into q, their distance from that face point, how far the base is that way,
        the base's grade where it is met). Points that meet no base that way are left out."""
        empty = (np.zeros(0, int), np.zeros(0), np.zeros(0), np.zeros(0))
        cand = np.flatnonzero(~within & (over < 1e-9))
        if not len(cand):
            return empty
        out_idx = []
        res = []
        for side, sel in (("left", left[cand]), ("right", ~left[cand])):
            k = cand[sel]
            if not len(k):
                continue
            f = self.first[side]
            face = np.column_stack([np.interp(dd[k], self.d, f["face"][:, c]) for c in (0, 1)])
            way_out = np.column_stack([np.interp(dd[k], self.d, f["out"][:, c]) for c in (0, 1)])
            way_out /= np.maximum(np.hypot(*way_out.T), 1e-12)[:, None]
            v = q[k] - face
            dist = np.hypot(*v.T)
            u = v / np.maximum(dist, 1e-12)[:, None]
            turned = np.degrees(np.arccos(np.clip((u * way_out).sum(axis=1), -1.0, 1.0))) > self.FAN_DEG
            m = turned & (dist > 1e-6) & ((u * way_out).sum(axis=1) > 0.0)
            if not m.any():
                continue
            k, face, u, dist = k[m], face[m], u[m], dist[m]
            reach = SHADOW_FT * self.ft
            rays = shapely.linestrings(np.stack([face + u * 1e-6, face + u * reach], axis=1))
            starts = shapely.points(face)
            far = np.full(len(k), np.inf)
            which = np.full(len(k), -1)
            for i, (_other, _design, base) in enumerate(self.ops):
                hit = shapely.intersection(rays, base)
                dd_i = np.where(shapely.is_empty(hit), np.inf, shapely.distance(starts, hit))
                nearer = dd_i < far
                far[nearer], which[nearer] = dd_i[nearer], i
            zb = np.full(len(k), np.nan)
            for i, (other, design, _base) in enumerate(self.ops):
                j = np.flatnonzero(which == i)
                if not len(j):
                    continue
                try:
                    at = face[j] + u[j] * (far[j] + 1e-3 * self.ft)[:, None]
                    zb[j] = design.grade(at, self.start(at))
                except Exception as e:  # (said, never silently: those points left as they were)
                    log.caught(e, f"retaining wall {self.el.Name}: {other.Name}'s base round a corner")
            ok = np.isfinite(far) & np.isfinite(zb)
            out_idx.append(k[ok])
            res.append((dist[ok], far[ok], zb[ok]))
        if not out_idx:
            return empty
        idx = np.concatenate(out_idx)
        return idx, *(np.concatenate([r[c] for r in res]) for c in range(3))

    def _first_at(self, side: str, dd) -> tuple:
        """(how far to the first base, its grade there) on this side at these distances along the wall: between
        two of the wall's points that meet the same base, between theirs; otherwise the nearer point's."""
        f = self.first[side]
        n = len(self.d)
        b = np.clip(np.searchsorted(self.d, dd), 1, n - 1)
        a = b - 1
        t = np.clip((dd - self.d[a]) / np.maximum(self.d[b] - self.d[a], 1e-12), 0.0, 1.0)
        same = (f["which"][a] == f["which"][b]) & (f["which"][a] >= 0)
        near = np.where(t < 0.5, a, b)
        with np.errstate(invalid="ignore"):  # (no base met at either: inf less inf, not used)
            far = np.where(same, f["far"][a] + (f["far"][b] - f["far"][a]) * t, f["far"][near])
        z = np.where(same, f["base_z"][a] + (f["base_z"][b] - f["base_z"][a]) * t, f["base_z"][near])
        return far, z

    # -- the operations, point by point


class _HeldBack:
    """The second part of `Shape`: which operations the wall holds back at a point, and the ground with what they did
    taken out (from the terrain's own tiles)."""

    def _relate(self, q) -> list:
        """For each operation: (design, the nearest point of its base to each point, how far, inside its base,
        how much the wall holds it back there: 0 not at all, 1 wholly)."""
        pts = shapely.points(q)
        out = []
        fade = self.fade
        for other, design, base in self.ops:
            near = shapely.get_coordinates(shapely.shortest_line(pts, base)).reshape(-1, 2, 2)[:, 1]
            b = np.hypot(*(near - q).T)
            inside = b < 1e-9
            held = np.zeros(len(q))
            k = np.flatnonzero(~inside)
            if len(k):
                seg = shapely.linestrings(np.stack([q[k], near[k]], axis=1))
                hit = shapely.intersects(seg, self.wall)
                kk = k[hit]
                if len(kk):
                    x = shapely.intersection(seg[hit], self.wall)
                    along = shapely.line_locate_point(self.wall, shapely.centroid(x))
                    held[kk] = np.clip(np.minimum(along, self.length - along) / fade, 0.0, 1.0)
            out.append((other, design, near, b, inside, held, base))
        return out

    def _fold(self, q, rel, hold: bool = True) -> np.ndarray:
        """The starting terrain graded by the operations in order, each held back by the wall where it is."""
        z = np.asarray(self.start(q), float).copy()
        for other, design, _near, _b, _inside, held, _base in rel:
            try:
                zz = np.asarray(design.grade(q, z), float)
            except Exception as e:  # (said beside the wall, never silently)
                log.caught(e, f"retaining wall {self.el.Name}: grading {other.Name}")
                continue
            ok = np.isfinite(zz) & np.isfinite(z)
            w = (1.0 - held) if hold else 1.0
            z = np.where(ok, z + w * (zz - z), z)
        return z

    # -- the operations, tile by tile: what each really did to the ground (0.56.2)

    def _crossed(self, q) -> dict:
        """{operation: how much the wall holds it back at each point, 0 (not at all: the straight way from the
        point to the nearest part of the operation's base does not cross the wall) to 1 (wholly: it crosses where
        the wall stands at its full height). Along each end's taper, from none at the end to all of it where the
        taper ends: the wall is lower and lower there, and holds less and less.}"""
        pts = shapely.points(q)
        out = {}
        for other, _design, base in self.ops:
            x = np.zeros(len(q))
            near = shapely.get_coordinates(shapely.shortest_line(pts, base)).reshape(-1, 2, 2)[:, 1]
            k = np.flatnonzero(np.hypot(*(near - q).T) >= 1e-9)
            if len(k):
                seg = shapely.linestrings(np.stack([q[k], near[k]], axis=1))
                hit = shapely.intersects(seg, self.wall)
                if hit.any():
                    cut = shapely.intersection(seg[hit], self.wall)
                    along = shapely.line_locate_point(self.wall, shapely.centroid(cut))
                    x[k[hit]] = np.clip(
                        np.minimum(along / self.taper["start"], (self.length - along) / self.taper["end"]), 0.0, 1.0
                    )
            out[other] = x
        return out

    def _step_at(self, op, q) -> tuple:
        """(the ground before this operation, the ground as it left it) at each point, from the terrain's own
        tiles of this regrade; NaN where it replaced no tile there."""
        from .sampling import TinSampler

        tiles = {}
        for key, before, after in self.steps.get(op) or ():
            tiles[key] = (tiles[key][0] if key in tiles else before, after)  # (its first "before", its last word)
        bef, aft = np.full(len(q), np.nan), np.full(len(q), np.nan)
        for before, after in tiles.values():
            lo, hi = after.points[:, :2].min(axis=0), after.points[:, :2].max(axis=0)
            k = np.flatnonzero(((q >= lo - 1e-6) & (q <= hi + 1e-6)).all(axis=1) & ~np.isfinite(aft))
            if not len(k):
                continue
            for tin, into in ((before, bef), (after, aft)):
                if id(tin) not in self._samplers:
                    self._samplers[id(tin)] = (tin, TinSampler(tin))  # (the tile kept with it: its id stays its own)
                into[k] = self._samplers[id(tin)][1].sample(q[k])
        return bef, aft

    def _own_side_from_steps(self, q, g) -> np.ndarray:
        """`own_side`, worked out from the terrain itself. The operations above the wall are gone through in
        their order, each with the tiles as it found them and as it left them. Where one changed the ground at
        a point and the wall does not hold it back there, the ground is what it left. Where the wall holds it
        back, the ground stays what it was before it; along each end's taper, part of each (`_crossed`). What
        comes of that, less what the terrain is, is added to the ground given: nothing at all where no operation
        is held back, to the last digit."""
        out = np.asarray(g, float).copy()
        crossed = self._crossed(q)
        some = np.zeros(len(q), bool)
        for hold in crossed.values():
            some |= hold > 0
        s = np.flatnonzero(some)  # (only where something is held back is there anything to work out)
        if len(s):
            z, last = self._rebuilt(q[s], {op: hold[s] for op, hold in crossed.items()})
            k = np.isfinite(z) & np.isfinite(last) & np.isfinite(out[s])
            out[s[k]] = out[s[k]] + (z[k] - last[k])
        return out

    def _rebuilt(self, q, crossed=None) -> tuple:
        """(the ground at each point with the held-back work left out, the ground there as it is in the terrain):
        both from the tiles; NaN where no operation above the wall changed the ground (`_own_side_from_steps`)."""
        tol = STEP_TOL_FT * self.ft
        z = np.full(len(q), np.nan)  # the ground so far, with the held-back work left out
        last = np.full(len(q), np.nan)  # the ground so far, as it is in the terrain
        crossed = self._crossed(q) if crossed is None else crossed
        base_of = {other: base for other, _design, base in self.ops}
        pts = shapely.points(q)
        for op in self.above:
            if not self.steps.get(op):
                continue
            bef, aft = self._step_at(op, q)
            changed = np.isfinite(bef) & np.isfinite(aft) & (np.abs(aft - bef) > tol)
            if op in base_of:
                # (in its own base, and on its edge, the ground is the operation's whether or not that differs
                # from what it found: a path's edge lying just where an earlier slope had left the ground is still
                # the path's, and an earlier operation the wall holds back has no say there)
                changed |= np.isfinite(aft) & (shapely.distance(base_of[op], pts) < 1e-6)
            if not changed.any():
                continue
            so_far = np.where(np.isfinite(z), z, bef)
            new = aft.copy()
            hold = crossed.get(op)
            if hold is not None:
                held = changed & (hold > 0)
                new[held] = aft[held] + hold[held] * (so_far[held] - aft[held])
            z = np.where(changed, new, z)
            last = np.where(changed, aft, last)
        return z, last

    def own_side(self, q, g, rel=None) -> np.ndarray:
        """The ground at each point with the operations the wall holds back there taken out of it.

        **While the terrain is being graded** (0.56.2), from the terrain's own tiles as each operation left them
        (`_own_side_from_steps`): exact, and nothing changes where nothing is held back. Until 0.56.2 a held
        point was graded again alone and compared with the terrain, and a point graded alone is never quite what
        the terrain's mesh holds: differences under 0.15 ft were therefore left and those up to 0.45 ft taken in
        part. Measured on Site A' wall (24.6 ft, a pad below, a path above): a lip of 0.2 to 0.3 ft left
        along the pad's edge beside the wall; points a hair apart at heights 0.17 ft apart on the pad's edge
        (slivers standing nearly upright); and, inside the path 8 ft away, a strip where the rule asked for
        ground 0.45 ft higher than the path as built. And an operation was held back "less and less" over 10 ft
        from each end, whatever the wall: on a 25 ft wall, nowhere wholly. Now over each end's own taper (what
        its slopes need for its height: a foot or so on Site A), and wholly between them.

        **Outside a regrade** (no tiles to go by), as before: where it holds one back wholly, the point graded
        again by the others alone; where it holds none back, the ground as it was (g), untouched; in between
        (near the wall's ends), between the two."""
        q = np.atleast_2d(np.asarray(q, float))
        if self.steps is not None:
            return self._own_side_from_steps(q, np.asarray(g, float))
        out = np.asarray(g, float).copy()
        rel = self._relate(q) if rel is None else rel
        most = np.zeros(len(q))
        for r in rel:
            most = np.maximum(most, r[5])
        k = np.flatnonzero(most > 0)
        if len(k):
            sub = [(o, dsg, near[k], b[k], inside[k], held[k], base) for o, dsg, near, b, inside, held, base in rel]
            z = self._fold(q[k], sub, hold=True)
            # ... and only where that differs from the ground as built by more than the terrain's own mesh does
            # from a point graded alone (Draft: up to a quarter foot): under 0.15 ft the ground is left as it is,
            # over 0.45 ft it is the point graded again, between them between the two. (0.55: faint bumps of 0.1
            # to 0.25 ft 10 to 15 ft behind the wall on Site A, where the pad was "held back" from ground it
            # never reached. Judging it by grading the point with and without the held operation was tried: a
            # path's slope over a pad is in the terrain as built and not in the path graded at that one point.)
            lo, hi = 0.15 * self.ft, 0.45 * self.ft
            share = most[k] * np.clip((np.abs(z - out[k]) - lo) / (hi - lo), 0.0, 1.0)
            ok = np.isfinite(z) & np.isfinite(share)
            out[k[ok]] = out[k[ok]] + share[ok] * (z[ok] - out[k[ok]])
        return out

    # -- the wall's own geometry


class _Sides:
    """The third part of `Shape`: the ground beside the wall (`ground`), a Freestanding wall's benches and slopes, its
    creases, and what the rail preview shows."""

    def faces_at(self, xy) -> tuple:
        """(distance along the drawn line, offset left +, the face's height on the point's side, both faces')."""
        from . import sections

        d, o = sections.locate(self.line, xy)
        dd = np.clip(d - self.added, self.d[0], self.d[-1])
        zl, zr = np.interp(dd, self.d, self.z_left), np.interp(dd, self.d, self.z_right)
        return dd, o, np.where(o > 0, zl, zr), zl, zr

    def past_end(self, xy) -> np.ndarray:
        """How far past the wall's ends each point is, along it (0 beside it)."""
        u0 = self.line[1] - self.line[0]
        u1 = self.line[-1] - self.line[-2]
        u0, u1 = u0 / max(float(np.hypot(*u0)), 1e-12), u1 / max(float(np.hypot(*u1)), 1e-12)
        before = -((xy - self.line[0]) @ u0)
        after = (xy - self.line[-1]) @ u1
        return np.maximum(np.maximum(before, after), 0.0)

    def ground(self, xy, g) -> np.ndarray:
        """The ground at xy beside the wall, from the ground as graded so far (g).

        First each side gets its own grade back where the other side's operations ran over it (`own_side`).
        Then, on a face: the face's height. Within the footprint: straight from one face to the other (the wall
        stands there). Beside it, on each side: from the face square out to the first base met (`_first_base`),
        a ruled surface between two break lines, and nothing beyond that base; where no base is met, to the
        ground as it was at the wall's slope ("Where no base: slopes to ground at 1:"). Past the wall's ends the
        same, carried on from the end and running out to the ground as it was at that slope."""
        from . import sections

        xy = np.atleast_2d(np.asarray(xy, float))
        g = np.asarray(g, float)
        out = g.copy()
        near_wall = shapely.distance(self.zone, shapely.points(xy)) < 1e-9
        idx = np.flatnonzero(near_wall & np.isfinite(g))
        if not len(idx):
            return out
        q = xy[idx]
        gq = self.own_side(q, g[idx])
        out[idx] = gq
        dd, o, zf, zl, zr = self.faces_at(q)
        over = self.past_end(q)
        within = (shapely.distance(self.footprint, shapely.points(q)) < 1e-9) & (over < 1e-9)
        off = np.maximum(np.abs(o) - self.t / 2, 0.0)  # square out from the face
        if self.st.get("batter", 0.0) > 0 and not self.free:
            # 0.61.0 (Fen 261214: "batter works but it doesnt regrade properly"): the wall leans back into the ground
            # it holds, so on that side the ground meets its back where the top stands, the lean further out
            lean = np.interp(dd, self.d, self._lean())
            held = (o > 0) != self._low_left_at(dd)
            off = np.where(held & ~within, np.maximum(off - lean, 0.0), off)
        far_l, z_l = self._first_at("left", dd)
        far_r, z_r = self._first_at("right", dd)
        left = o > 0
        far, zb = np.where(left, far_l, far_r), np.where(left, z_l, z_r)
        met = np.isfinite(far) & np.isfinite(zb)
        if self.steps is not None and met.any():
            # The height the ground runs to at the first base's edge is the ground AS IT IS LEFT there (0.56.2): the
            # base's own grade along most of the wall, and near the wall's ends and past them whatever of the
            # held-back slope still lies on the base's edge. Taken as the base's grade everywhere, the ground
            # between the wall and the base ended in a cliff along the base's edge wherever the two differed: at
            # each end, and past it (the triangles there ran every which way: "spiky ground past the wall's end").
            way = np.column_stack([np.interp(dd, self.d, self.n[:, 0]), np.interp(dd, self.d, self.n[:, 1])])
            way = way / np.maximum(np.hypot(*way.T), 1e-12)[:, None] * np.where(left, 1.0, -1.0)[:, None]
            m = np.flatnonzero(met & (off <= far + BASE_EDGE_FT * self.ft))  # (only between the wall and the base)
            edge = q[m] + way[m] * (far[m] - off[m] + 1e-3 * self.ft)[:, None]  # (a hair inside the base)
            ze, _last = self._rebuilt(edge)
            zb = zb.copy()
            zb[m] = np.where(np.isfinite(ze), ze, zb[m])
        if not self.free and self.ops:
            # 0.61.0 (Fen 261214: "it doesnt pick up the path", "its still missing that corner"): round the outside of
            # a corner the lines square out from the two stretches fan apart, and a point in the wedge between them
            # took the corner's own line's first base, as far as the base lies along the mitre only: past that it
            # was "beyond the base" and left as it was. Now such a point looks along its own way from the corner.
            fan, f_off, f_far, f_zb = self._fan(q, dd, left, off, over, within)
            if len(fan):
                off, far, zb, met = off.copy(), far.copy(), zb.copy(), met.copy()
                off[fan], far[fan], zb[fan], met[fan] = f_off, f_far, f_zb, True
        if self.free:  # (0.57.0) its bench, then to the ground as it was at that side's slope
            ruled = self._free_side(zf, gq, off, left != self._low_left_at(dd), dd)
        else:
            ruled = self._to_ground(zf, gq, off)  # no base met: to the ground as it was, at its slope
        w = np.ones(len(q))
        # (0.56.2: ... and a hand's breadth past where the base was met, at the base's grade there. How far the
        # first base lies is known at the wall's points, a foot apart, and between them only nearly: at a pad's
        # corner a point 0.1 ft outside the pad was taken for "past the base", and kept the slope the wall holds
        # back)
        k = met & (off <= far + BASE_EDGE_FT * self.ft)
        ruled[k] = zf[k] + (zb[k] - zf[k]) * np.minimum(off[k] / np.maximum(far[k], 1e-9), 1.0)
        w[met & ~k] = 0.0  # beyond the first base's edge: not the wall's
        if within.any():
            f = np.clip(o[within] / self.t + 0.5, 0.0, 1.0)
            ruled[within] = zr[within] + (zl[within] - zr[within]) * f
            w[within] = 1.0
        # past its ends: what the end itself would have there, running out to the ground as it was at the slope
        past = over > 1e-9
        if past.any() and self.free:
            ruled[past] = self._to_ground(ruled[past], gq[past], over[past], self._run_past())
        elif past.any():
            ruled[past] = self._to_ground(ruled[past], gq[past], over[past])
        w *= np.interp(dd, self.d, self.there) > 0.5
        del sections
        res = gq + w * (ruled - gq)
        # Past the first base on its side the wall gives a base its own grade back (the pad flat to the wall,
        # where the path's slope had lapped onto it) and touches nothing else: outside every base the ground
        # stays exactly as it was. (0.56.2. Fen 261212: square out to the first base "and then stops". Taken out
        # of the ground everywhere in the wall's reach, a held-back slope's last traces moved points 25 to 30 ft
        # away by a tenth of a foot, and a strip a foot wide between the path's legs by 0.45 ft: a bump wherever
        # the mesh happened to have a point in it.)
        beyond = met & ~k & ~within
        if beyond.any() and self.bases is not None:
            # (... nor within a foot past the first base's edge: round a pad's corner there are slivers of ground a
            # tenth of a foot outside the pad that the wall's square lines count as past it)
            loose = beyond.copy()
            loose[beyond] = (shapely.distance(self.bases, shapely.points(q[beyond])) > 1e-6) & (
                off[beyond] > far[beyond] + 1.0 * self.ft
            )
            res[loose] = g[idx][loose]
        if self.bases is not None:
            # 0.59.0 (Fen 261213: with Relative grades at 1:3, "it actually undermines the grading of the pathway
            # above, which it should never do as a rule"): inside any operation's base the wall's slopes change
            # nothing, the base keeps its own grade (on his file the path's edge was pulled down 0.15 ft by the ruled
            # ground between the wall's points, near its corner)
            inside = (shapely.distance(self.bases, shapely.points(q)) < 1e-3 * self.ft) & ~within & (over < 1e-9)
            res[inside] = gq[inside]
        if self.free:
            res = self._every_stretch(q, gq, res, o, within)
        out[idx] = res
        return out

    def _free_side(self, zf, g, off, back, dd=None) -> np.ndarray:
        """A Freestanding wall's ground beside it (0.57.0): from its face a bench of its width, rising or falling at
        its slope away from the wall, then to the ground as it was at that side's slope; behind (back) or in front.
        0.59.0 (Fen 261213: "Benches - ideally Id like to have custom cross sections for these as an option both in
        general and by station"): a side's bench may be a cross-section: its points (widths and slopes) out from the
        face, then its cut or fill slope to the ground as it was. dd: where along the wall each point is (a station
        sets a side's bench from it on)."""
        out = np.empty(len(zf))
        names = self._bench_names(dd, len(zf))
        for is_back, which in ((True, "behind"), (False, "front")):
            side = self.st[which]
            for name in set(names[which][back == is_back]):
                k = (back == is_back) & (names[which] == name)
                prof = self._bench_profile(name)
                if prof is None:
                    z = zf[k] + np.minimum(off[k], side["width"]) * side["slope"]
                    out[k] = self._to_ground(z, g[k], np.maximum(off[k] - side["width"], 0.0), side["run"])
                    continue
                z, width = bench_profile_z(prof, zf[k], off[k])
                rest = np.maximum(off[k] - width, 0.0)
                cut = g[k] > z
                res = np.empty(int(k.sum()))
                res[cut] = self._to_ground(z[cut], g[k][cut], rest[cut], prof.cut_run)
                res[~cut] = self._to_ground(z[~cut], g[k][~cut], rest[~cut], prof.fill_run)
                out[k] = res
        return out

    def _bench_names(self, dd, n) -> dict:
        """{"behind": names, "front": names}: each point's bench (a cross-section's name, or "": the basic bench)."""
        if getattr(self, "_benches", None) is None:
            ps = pins(self.project, self.el)
            self._benches = {w: benches(self.d, ps, self.st[w].get("section", ""), w) for w in ("behind", "front")}
        if dd is None:
            return {w: np.full(n, a[0] if len(a) else "", object) for w, a in self._benches.items()}
        k = np.clip(np.searchsorted(self.d, np.asarray(dd, float), side="right") - 1, 0, len(self.d) - 1)
        return {w: a[k] for w, a in self._benches.items()}

    def _bench_profile(self, name):
        if not name:
            return None
        from . import profiles

        prof = profiles.get(self.project, name) or profiles.preset(name, self.project)
        if prof is None:
            log.note(f"retaining wall {self.el.Name}: its bench's cross-section “{name}” is gone: the basic bench")
        return prof

    def free_creases(self) -> list:
        """A Freestanding wall's creases beside it (0.57.0), points every foot or so along each: on each side the
        bench's far edge and where the slope past it meets the ground as it was. The mesh must have points on
        them (as on the line where an operation's ruled surface meets its first base), or its triangles cut the
        corner: measured on Site A' wall made Freestanding, up to 0.5 ft off with benches."""
        out = []
        for side, z in (("left", self.z_left), ("right", self.z_right)):
            f = self.first[side]
            back = ~self.plan.low_left if side == "left" else self.plan.low_left
            w = np.where(back, self.st["behind"]["width"], self.st["front"]["width"])
            slope = np.where(back, self.st["behind"]["slope"], self.st["front"]["slope"])
            run = np.where(back, self.st["behind"]["run"], self.st["front"]["run"]).astype(float)
            zb = z + w * slope
            names = self._bench_names(self.d, len(self.d))  # (0.59.0: a cross-section's bench: its width and end)
            for is_back, which in ((True, "behind"), (False, "front")):
                for name in set(names[which][back == is_back]) - {""}:
                    prof = self._bench_profile(name)
                    k = (back == is_back) & (names[which] == name)
                    if prof is None or not k.any():
                        continue
                    zk, width = bench_profile_z(prof, z[k], np.full(int(k.sum()), 1e9))
                    w = np.where(k, width, w)
                    zb[k] = zk
                    run[k] = max(prof.cut_run, prof.fill_run)
            ok = self.there > 0.5
            if (w > 0).any():
                out.append((f["face"] + f["out"] * w[:, None])[ok & (w > 0)])
            reach = w.copy()
            for _ in range(2):  # (where the slope meets the ground: the ground there read again once)
                at = f["face"] + f["out"] * reach[:, None]
                g = np.asarray(self.start(at), float)
                reach = w + np.where(np.isfinite(g), np.abs(zb - g) * run, 0.0)
            meet = (f["face"] + f["out"] * reach[:, None])[ok & (reach > w + 1e-6)]
            out.append(meet)
            out += self._round_corners(side, w, zb, ok)
        return [c for c in out if len(c)]

    def _round_corners(self, side: str, w, zb, ok) -> list:
        """Round the outside of each corner the ground beside a Freestanding wall fans out like a cone from the
        corner: its creases there are arcs, which the rays square out from the stretches do not reach (Site A'
        wall: its worst points, 0.2 ft off, all just outside its corner). Points on those arcs, every 10 degrees."""
        from . import sections

        cum, u = sections._frame(self.line)
        sign = 1.0 if side == "left" else -1.0
        out = []
        for v in range(1, len(self.line) - 1):
            a, b = u[v - 1], u[v]
            turn = a[0] * b[1] - a[1] * b[0]
            k = int(np.argmin(np.abs(self.d + self.added - cum[v])))
            if not ok[k] or abs(turn) < 1e-9:
                continue
            if sign * turn > 0:  # (the inside of the corner: the two sides' slopes meet along its bisector, a crease)
                m = sign * np.array([-(a[1] + b[1]), a[0] + b[0]])
                m = m / max(float(np.hypot(*m)), 1e-12)
                far = float(w[k]) + abs(float(zb[k]) - float(np.asarray(self.start(self.line[v][None, :]))[0])) * (
                    self._side_run(side, k)
                )
                steps = np.arange(self.t / 2 + 0.5 * self.ft, self.t / 2 + far + 1.0 * self.ft, 0.5 * self.ft)
                out.append(self.line[v] + m * steps[:, None])
                continue
            na, nb = sign * np.array([-a[1], a[0]]), sign * np.array([-b[1], b[0]])
            ang = np.arctan2(na[0] * nb[1] - na[1] * nb[0], na @ nb)
            for f in np.linspace(0.0, 1.0, max(int(abs(np.degrees(ang)) / 10.0) + 2, 3))[1:-1]:
                c, s = np.cos(ang * f), np.sin(ang * f)
                way = np.array([na[0] * c - na[1] * s, na[0] * s + na[1] * c])
                face = self.line[v] + way * (self.t / 2)
                if w[k] > 0:
                    out.append((face + way * w[k])[None, :])
                reach = float(w[k])
                for _ in range(2):
                    g = float(np.asarray(self.start((face + way * reach)[None, :]), float)[0])
                    reach = float(w[k]) + (abs(float(zb[k]) - g) * self._side_run(side, k) if np.isfinite(g) else 0.0)
                out.append((face + way * reach)[None, :])
        return out

    def _side_run(self, side: str, k: int) -> float:
        back = not self.plan.low_left[k] if side == "left" else bool(self.plan.low_left[k])
        return self.st["behind" if back else "front"]["run"]

    def _every_stretch(self, q, g, res, o, skip) -> np.ndarray:
        """Beside a Freestanding wall with corners, the slopes from each of its stretches (0.57.0). A point was given
        the slope of the stretch it is nearest, and where the stretches' faces stand at different heights the ground
        stepped where "nearest" changed: along the bisector inside a corner, and square off an end that tapers while
        the next stretch stands full height (half a foot and more on Site A' wall). Each stretch's slope is
        worked out at every point on the same side of it (square out from it, or round its ends), and they are
        combined as grading combines them: the most fill any of them asks for, and the most cut."""
        from . import sections

        if len(self.line) < 3:
            return res
        cum, u = sections._frame(self.line)
        side = np.sign(o)
        fill = np.maximum(res - g, 0.0)
        cut = np.minimum(res - g, 0.0)
        for s in range(len(u)):
            rel = q - self.line[s]
            length = cum[s + 1] - cum[s]
            along = np.clip(rel @ u[s], 0.0, length)
            foot = self.line[s] + u[s] * along[:, None]
            way = q - foot
            os_ = way @ np.array([-u[s][1], u[s][0]])
            dist = np.hypot(*way.T)
            ok = (np.sign(os_) == side) & (dist > self.t / 2) & ~skip
            if not ok.any():
                continue
            dd = np.clip(cum[s] + along - self.added, self.d[0], self.d[-1])
            zf = np.where(side > 0, np.interp(dd, self.d, self.z_left), np.interp(dd, self.d, self.z_right))
            back = (side > 0) != self._low_left_at(dd)
            z = self._free_side(zf, g, np.maximum(dist - self.t / 2, 0.0), back, dd)
            w = np.interp(dd, self.d, self.there) > 0.5
            ok &= w & np.isfinite(z)
            fill[ok] = np.maximum(fill[ok], z[ok] - g[ok])
            cut[ok] = np.minimum(cut[ok], z[ok] - g[ok])
        out = res.copy()
        k = ~skip & np.isfinite(g)
        out[k] = g[k] + fill[k] + cut[k]
        return out

    def _low_left_at(self, dd) -> np.ndarray:
        """Whether the face (the lower side) is on the left at these distances along the wall: the side it retains,
        never a comparison of the two sides' heights, which are the same at its ends (0.57.0: there a bench flipped
        from one side to the other, a step of half a foot in the ground)."""
        k = np.clip(np.searchsorted(self.d, dd), 0, len(self.d) - 1)
        return self.plan.low_left[k]

    def _run_past(self) -> float:
        """Past a Freestanding wall's ends: the gentler of its two sides' slopes."""
        return max(self.st["behind"]["run"], self.st["front"]["run"])

    def _to_ground(self, z, g, dist, run=None) -> np.ndarray:
        """From a height z the ground runs to the ground as it was (g) at the wall's slope (1 in `daylight`), over
        the distance dist: as any graded edge meets the ground. (0.56, Fen 261212: "if the wall ends low, should
        probably mirror the slope behind the wall (say 1:3) for the terrain going away from the wall too". Until
        then: within a typed distance, which he had at 0, a cliff the mesh drew as slivers and spikes.)"""
        run = self.daylight if run is None else run
        gap = z - g
        left = np.maximum(np.abs(gap) - (dist / run if run > 0 else np.inf), 0.0)
        return g + np.sign(gap) * left

    def preview(self) -> dict:
        """What the Rail Preview shows of a wall before Refresh (0.55, Fen 261212: "Your rail preview idea is
        great, please implement"): its two faces at their heights (as an operation's base edge is shown), and
        how far it grades on each side (as a daylight line is): the first base met, or "Where no base"; with a
        tick across the wall where each end's taper begins."""
        pl = self.plan
        lines = {"BaseEdge": [], "DaylightLine": []}
        for side, z in (("left", self.z_left), ("right", self.z_right)):
            f = self.first[side]
            lines["BaseEdge"].append(np.column_stack([f["face"], z]))
            met = np.isfinite(f["far"]) & np.isfinite(f["base_z"])
            away = np.abs(z - np.asarray(self.start(f["face"]), float)) * self.daylight  # (no base: its slope's run)
            reach = np.where(met, f["far"], np.where(np.isfinite(away), away, 0.0))
            edge = f["face"] + f["out"] * reach[:, None]
            ze = np.where(met, f["base_z"], np.asarray(self.start(edge), float))
            # 0.59.0 (Fen 261213: "the rail previews of the wall ... get strange at the corners of the neighboring
            # operations"): where the square lines pass a base's corner the point met jumps from one side of it to
            # another (or to another base, or to none): the line is broken there, not drawn across the base
            step = np.hypot(*np.diff(edge, axis=0).T)
            run = np.hypot(*np.diff(f["face"], axis=0).T)
            jump = (step > run + 2.0 * self.ft) | (np.diff(f["which"]) != 0) | (np.diff(met.astype(int)) != 0)
            for part in np.split(np.arange(len(edge)), np.flatnonzero(jump) + 1):
                if len(part) >= 2:
                    # 0.61.0 (Fen 261214: "still seeing odd edges in the rail preview for the wall"): on the inside
                    # of a corner the line out from each face overshoots the other's and folds back: the loop cut
                    lines["DaylightLine"].append(unloop(np.column_stack([edge[part], ze[part]])))
        full = np.isclose(pl.high, pl.inherited_high + self.st["top_offset"], atol=1e-6) | ~np.isfinite(pl.high)
        for k in np.flatnonzero(np.diff(full.astype(int)) != 0):
            i = k + 1 if full[k + 1] else k
            a, b = self.first["left"]["face"][i], self.first["right"]["face"][i]
            lines["DaylightLine"].append(np.array([[*a, self.z_left[i]], [*b, self.z_right[i]]]))
        return lines

    def ring_heights(self, xy) -> np.ndarray:
        """The height of each point of the footprint's outline: its face's."""
        _dd, _o, zf, _zl, _zr = self.faces_at(xy)
        return zf


REFINE_TOL_FT = 0.02  # a tile gets a point of its own where its triangles are this far off the ground wanted
REFINE_ROUNDS = 3


class Shape(_Frame, _HeldBack, _Sides):
    """The wall as it meets the terrain (0.54): its footprint, the heights along its two faces, the operations
    above it in the list with their bases, and what the ground beside it becomes (`ground`). Worked out once for
    a Refresh.

    **Which operations the wall holds back, point by point** (`_relate`): an operation is held back at a point
    when the straight line from the point to the nearest part of the operation's base crosses the wall. So an
    operation that wraps round the wall (a path with a hairpin) still grades the ground on its own side of it,
    which a list of "the operations on the left" and "on the right" could not say. Near the wall's ends it is
    held back less and less (over Meets grade within), so nothing steps where the wall stops."""


def tops(shape) -> tuple:
    """The wall's Top of Wall along it (at shape.d; its cap above the retained side, or stepped) and where it
    stands (each stretch carried on one point to where the two sides meet)."""
    st, ft = shape.st, shape.ft
    t, cap, step = st["thickness"], st["cap"], st["step"]
    d, n = shape.d, shape.n
    hi, lo = shape.plan.high, shape.plan.low
    ok = np.isfinite(hi) & np.isfinite(lo)
    retained = ok & (hi - lo > MIN_RISE_FT * ft)
    top = np.where(retained, hi + cap, lo)
    if st["top"] == "step" and retained.any():
        highest = float(np.max(top[retained]))
        top = np.where(ok, highest - np.floor((highest - np.maximum(hi + cap, lo)) / step + 1e-6) * step, lo)
        # never a step ON a corner (0.56, Fen 261212: "when the wall is set to stepped, can we ensure that the wall
        # corners never cut at a 45 degree angle? Always at a 90 degree"): two levels met along the corner's own
        # line, a riser on the diagonal. The higher level is carried round the corner, a wall's thickness and a
        # foot each way, so every riser stands square on a straight stretch.
        corner = np.abs(np.hypot(*n.T) - 1.0) > 1e-9  # (a corner's way to its face is longer than 1)
        for c in np.flatnonzero(corner):
            near = np.abs(d - d[c]) <= t + 1.0 * ft
            top[near & ok] = np.max(top[near & ok])
        retained = ok & (top - lo > MIN_RISE_FT * ft)
        top = np.where(retained, top, lo)
    there = retained.copy()  # (each stretch ends ON the ground: one point further, where the two sides meet)
    there[1:] |= retained[:-1]
    there[:-1] |= retained[1:]
    there &= ok
    return top, there


def unloop(pts) -> np.ndarray:
    """A line (n, 2 or 3) with each loop where it crosses itself cut out: from the first crossing, straight on from
    the crossing point to where the line comes back across (0.61.0). A line that doesn't cross itself is returned
    as it is."""
    pts = np.asarray(pts, float)
    out = [pts[0]]
    i, n = 0, len(pts)
    while i < n - 1:
        a, b = pts[i, :2], pts[i + 1, :2]
        hit = None
        for j in range(n - 2, i + 1, -1):  # (the furthest crossing on: the whole loop at once)
            c, d = pts[j, :2], pts[j + 1, :2]
            r, s = b - a, d - c
            den = r[0] * s[1] - r[1] * s[0]
            if abs(den) < 1e-12:
                continue
            q = c - a
            t_ = (q[0] * s[1] - q[1] * s[0]) / den
            u = (q[0] * r[1] - q[1] * r[0]) / den
            if 1e-9 < t_ < 1 - 1e-9 and 1e-9 < u < 1 - 1e-9:
                hit = (j, t_, u)
                break
        if hit is None:
            out.append(pts[i + 1])
            i += 1
            continue
        j, t_, u = hit
        x = pts[i] + t_ * (pts[i + 1] - pts[i])
        if pts.shape[1] > 2:  # (its height: the later stretch's, where the line goes on)
            x = x.copy()
            x[2:] = (pts[j] + u * (pts[j + 1] - pts[j]))[2:]
        out.append(x)
        out.append(pts[j + 1])
        i = j + 1
    return np.array(out)


def profile_lines(project, el, sid) -> dict:
    """A wall's profile (0.59.0, Fen 261213: "Top and Bottom of wall in a profile view sounds amazing"): along its
    line, its Top of Wall and Bottom of Wall (the ground at its face), and the bottom of its footing (local heights;
    NaN where there is no wall). {"line": (n, 2), "d": distance along, "Top of Wall", "Bottom of Wall", "Footing"}."""
    from . import phases, regrade

    start = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).cell_ground()
    shape = Shape(project, el, sid, start)
    top, there = tops(shape)
    lo = np.asarray(shape.plan.low, float)
    st = shape.st
    nan = np.full(len(lo), np.nan)
    bottom = nan.copy()
    cuts = np.nonzero(np.diff(there.astype(int)))[0] + 1
    for b in np.split(np.arange(len(lo)), cuts):  # (each stretch its own bottom, as the solid)
        if len(b) >= 2 and there[b[0]]:
            bottom[b] = footing.bottom(lo[b], st["embedment"], st["bottom"], st["bottom_step"])
    return {"line": shape.pt.copy(), "d": shape.d.copy(), "Top of Wall": np.where(there, top, nan),
            "Bottom of Wall": np.where(there, lo, nan), "Footing": np.where(there, bottom, nan)}  # fmt: skip


def solid(project, el, sid, grade=None):
    """The wall as built (retaining.Wall): along its line (carried on past an end that tapers past it), its
    thickness centred on it, turning its corners; its foot the face side's grade, its top the other side's plus
    its cap, or stepped; none where there is nothing to retain.

    **Stepped** (0.55, Fen 261212: "the top of the wall is always flat and as it goes down, it steps down
    straight the distance of the step height ... once the terrain behind cleared the next step down, it could
    step down"): its top is level in runs, each a whole number of step heights below its highest, never below
    the retained ground plus its cap; the ground behind is not stepped."""
    from . import grading, phases, regrade, retaining

    prm = grading.params(el)
    if len(line_of(el)) < 2:
        return []
    start = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).cell_ground()
    shape = Shape(project, el, sid, start)
    st = shape.st
    t = st["thickness"]
    d, p, n = shape.d, shape.pt, shape.n
    lo = shape.plan.low
    top, there = tops(shape)
    inner, outer = p + n * (t / 2), p - n * (t / 2)
    out = []
    cuts = np.nonzero(np.diff(there.astype(int)))[0] + 1
    blocks = [b for b in np.split(np.arange(len(d)), cuts) if len(b) >= 2 and there[b[0]]]
    # 0.59.0 (footing.py): its bottom level (stepped or flat) at the embedment below the lowest ground in front, its
    # footing under it (toe in front, heel behind), its face leaning back by the batter
    low_left = np.asarray(shape.plan.low_left, bool)
    deep, toe, heel = st["footing_depth"], st["toe"], st["heel"]
    for i, b in enumerate(blocks):
        bottom = footing.bottom(lo[b], st["embedment"], st["bottom"], st["bottom_step"])
        stem = bottom + deep  # (the wall stands on its footing)
        rows = footing.rows(top[b], stem, st["top"] == "step")  # (a riser at each step of its top or bottom)
        at = np.array([r[0] for r in rows])
        bt, bs = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
        bi, bo, ll = inner[b][at], outer[b][at], low_left[b][at]
        it, ot = footing.batter_tops(bi, bo, bt, bs, st["batter"], ll, whole=True)  # (0.61.0: the wall leans whole)
        v, f = retaining._strip(bi, bo, bt, bs, it, ot)
        if deep > 1e-9:  # its footing: the wall's width and the toe and heel, from its bottom up its depth
            pb, nb = p[b][at], n[b][at]
            left = pb + nb * (t / 2 + np.where(ll, toe, heel))[:, None]
            right = pb - nb * (t / 2 + np.where(ll, heel, toe))[:, None]
            fv, ff = retaining._strip(left, right, bs, bs - deep)
            v, f = np.vstack([v, fv]), np.vstack([f, ff + len(v)])
        poly = shapely.Polygon(np.vstack([inner[b], outer[b][::-1]])).buffer(0)
        tag = grading.tag_of(el) + (f".{i + 1}" if len(blocks) > 1 else "")
        name = f"{el.Name or grading.tag_of(el)} (retaining wall)"
        length = float(np.sum(np.hypot(*np.diff(p[b], axis=0).T)))
        out.append(retaining.Wall(el, "centre", f"Wall{tag}", name, str(prm.get("WallAssembly") or ""), v, f, poly,
                                  length, t, float(np.mean(top[b] - lo[b]))))  # fmt: skip
    del grade
    return out
