"""A plant's life over the years and the seasons (0.18.6, Fen 261130).

* **Defaults by type.** A plant kind takes what it doesn't say itself (its LandFX schedule or
  an edit here) from its type's defaults: Fen's numbers below, editable per type (the project's
  own, kept in the IFC on the IfcProject, Ridge_PlantDefaults: one JSON property per type, so
  two people editing different types merge). A value taken from the defaults says so.
* **Growth.** A plant planted in a phase (its New) is its Planted size and age on that phase's
  date and grows to its Mature size at its Mature age; an Existing one is taken as mature on the
  first phase's date. Past its Death age (or once Killed) it is dead.
* **Seasons.** Its leaves are out from its Leaf out date to its Leaf fall date.
* **The timeline** (a horizontal slider, Fen: "simple horizontal slider", 0 to 50 years by
  default, its phases marked): not to scale. Each step between phases gets the same room and the
  years after the last phase are squeezed (the first ones roomier), so the phases stay readable.

Lengths in project units (the defaults are given in feet), ages in years, dates "MMDD" in a
year and "YYYYMMDD" for a day.
"""

from __future__ import annotations

import datetime
import functools
import json
import math

import ifcopenshell.util.element

from .pset_cache import cached_pset

PSET = "Ridge_PlantDefaults"
TYPES = ("Tree", "Shrub", "Forb", "Grass")  # (Fen 261202: Forbs and Grasses; Perennial before 0.21)
LEGACY_TYPES = {"Perennial": "Forb"}

# What a plant kind has (its own value, or its type's default): key → (label, unit)
KEYS = {
    "MatureHeight": ("Mature height", "L"),
    "MatureSpread": ("Mature width", "L"),
    "MatureAge": ("Mature age", "yr"),
    "DeathAge": ("Death", "yr"),
    "PlantedHeight": ("Planted height", "L"),
    "PlantedWidth": ("Planted width", "L"),
    "PlantedAge": ("Planted age", "yr"),
    "LeafOut": ("Leaf out", "date"),
    "LeafFall": ("Leaf fall", "date"),
    # Fen 261202: "Bloom color (a color picker), Bloom Date range, Fruiting Date range" (no default: empty)
    "BloomColour": ("Bloom color", "colour"),
    "BloomStart": ("Bloom start", "date"),
    "BloomEnd": ("Bloom end", "date"),
    "FruitStart": ("Fruiting start", "date"),
    "FruitEnd": ("Fruiting end", "date"),
    # Fen 261202: "fall foliage color as an input, defaulting to brown"; the fruit's colour too
    "FallColour": ("Fall color", "colour"),
    "FruitColour": ("Fruit color", "colour"),
}
LENGTHS = ("MatureHeight", "MatureSpread", "PlantedHeight", "PlantedWidth")
DATES = ("LeafOut", "LeafFall", "BloomStart", "BloomEnd", "FruitStart", "FruitEnd")
TEXTS = ("BloomColour", "FallColour", "FruitColour")  # kept as written ("#rrggbb")
OPTIONAL = ("BloomColour", "BloomStart", "BloomEnd", "FruitStart", "FruitEnd", "FruitColour")  # empty unless given

# Fen 261130 (feet, years, MMDD). Forbs and Grasses: Ridge's own, until Fen gives his.
BROWN = "#8b5a2b"  # fall colour unless given (Fen 261202: "defaulting to brown")
FEN_DEFAULTS = {
    "Tree": {"MatureHeight": 50.0, "MatureSpread": 50.0, "MatureAge": 100.0, "DeathAge": 200.0,
             "PlantedHeight": 5.0, "PlantedWidth": 5.0, "PlantedAge": 5.0, "LeafOut": "0515", "LeafFall": "1015",
             "FallColour": BROWN},
    "Shrub": {"MatureHeight": 8.0, "MatureSpread": 8.0, "MatureAge": 30.0, "DeathAge": 100.0,
              "PlantedHeight": 2.0, "PlantedWidth": 2.0, "PlantedAge": 3.0, "LeafOut": "0515", "LeafFall": "1015",
              "FallColour": BROWN},
    "Forb": {"MatureHeight": 2.0, "MatureSpread": 2.0, "MatureAge": 3.0, "DeathAge": 20.0,
             "PlantedHeight": 0.5, "PlantedWidth": 1.0, "PlantedAge": 1.0, "LeafOut": "0515",
             "LeafFall": "1015", "FallColour": BROWN},
    "Grass": {"MatureHeight": 3.0, "MatureSpread": 2.0, "MatureAge": 3.0, "DeathAge": 20.0,
              "PlantedHeight": 0.5, "PlantedWidth": 0.5, "PlantedAge": 1.0, "LeafOut": "0501",
              "LeafFall": "1101", "FallColour": "#b59a5a"},  # (straw: a grass dries where it stands)
}  # fmt: skip
FALL_DAYS = 21  # fall colour shows this many days before the leaves fall (Fen 261202)


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


# No date at all (0.25, Fen 261204: "Can the leaf out and fall dates both be 0 for evergreen?"): a
# Leaf out or Leaf fall left empty is kept as this, and a kind with either is an evergreen (its
# leaves all year, no fall colour). Until 0.25 an evergreen was "both the same day", which still is one.
NO_DATE = "0000"
LEAF_DATES = ("LeafOut", "LeafFall")
# Leaves: Deciduous or Evergreen (0.81.0, Fen 261217: "a deciduous evergreen pulldown, and when evergreen,
# there is no leaf on off dates"). Not stored: an evergreen is one with no leaf dates (NO_DATE), as before.
HABIT = "LeafHabit"
HABITS = (("deciduous", "Deciduous"), ("evergreen", "Evergreen"))


def habit(out, fall) -> str:
    """ "evergreen" or "deciduous", from the leaf dates (MMDD)."""
    return "evergreen" if _evergreen(day_of_year(out), day_of_year(fall)) else "deciduous"


def habit_dates(val, kind: str = "Tree", project=None) -> dict:
    """The leaf dates a habit sets: an evergreen none; a deciduous plant its type's (Fen's when its type
    is an evergreen)."""
    if str(val) not in dict(HABITS):
        raise ValueError("Leaves are Deciduous or Evergreen")
    if str(val) == "evergreen":
        return {k: NO_DATE for k in LEAF_DATES}
    d = type_defaults(project, kind) if project is not None else FEN_DEFAULTS.get(kind, FEN_DEFAULTS["Tree"])
    if habit(d["LeafOut"], d["LeafFall"]) == "evergreen":
        d = FEN_DEFAULTS.get(LEGACY_TYPES.get(kind, kind)) or FEN_DEFAULTS["Tree"]
    return {k: d[k] for k in LEAF_DATES}


def parse_mmdd(text) -> str:
    """ "0515", "5/15", "05-15" or "May 15" as "0515"; a clear error otherwise."""
    s = str(text or "").strip()
    if s in ("0", "00", "0000", "0/0", "00/00", "0-0", "00-00"):
        return NO_DATE
    try:
        for fmt in ("%m%d", "%m/%d", "%m-%d", "%b %d", "%B %d", "%d %b", "%d %B"):
            try:
                d = datetime.datetime.strptime(f"2001 {s}", f"%Y {fmt}")
                return d.strftime("%m%d")
            except ValueError:
                continue
        raise ValueError
    except ValueError:
        raise ValueError(f"“{s}” isn't a day of the year: write it MMDD, like 0515 (May 15)") from None


def parse_colour(text) -> str:
    """ "#e07a9a" (or "e07a9a"), or a picker's (r, g, b) from 0 to 1 (Blender's), as "#e07a9a"; a
    clear error otherwise."""
    if not isinstance(text, str) and hasattr(text, "__len__") and len(text) in (3, 4):
        try:
            return "#" + "".join(f"{round(max(0.0, min(1.0, float(c))) * 255):02x}" for c in list(text)[:3])
        except (TypeError, ValueError):
            pass
    s = str(text or "").strip().lower().lstrip("#")
    if len(s) != 6 or any(c not in "0123456789abcdef" for c in s):
        raise ValueError(f"“{text}” isn't a color: pick one, or write it like #e07a9a")
    return "#" + s


def mmdd_text(mmdd: str) -> str:
    """ "0515" → "May 15" ("" stays "")."""
    if not mmdd or mmdd == NO_DATE:
        return ""
    try:
        d = datetime.datetime.strptime(f"2001{mmdd}", "%Y%m%d")
    except ValueError:
        return str(mmdd)
    return f"{d:%b} {d.day}"


def day_of_year(mmdd: str) -> int:
    """ "0515" → 135 (in a common year: 1 to 365); no date (an evergreen's leaf dates) → 0."""
    return _day_of_year(str(mmdd or "").strip())


@functools.lru_cache(maxsize=2048)
def _day_of_year(mmdd: str) -> int:
    # (0.105.25: remembered by its text: read from the same few dates for every plant of a species, it was a third
    # of a second for a Forest of 2,697 trees, at every redraw of the panel)
    if mmdd in ("", NO_DATE):
        return 0
    d = datetime.datetime.strptime(f"2001{parse_mmdd(mmdd)}", "%Y%m%d")
    return d.timetuple().tm_yday


# ---------- defaults by type ----------


def _stored(project) -> dict:
    out = dict(cached_pset(project.ifc_project, PSET) or {})
    for old, new in LEGACY_TYPES.items():  # (a Perennial's defaults, edited before 0.21, are a Forb's)
        if out.get(old) and not out.get(new):
            out[new] = out[old]
    return out


def type_defaults(project, kind: str) -> dict:
    """The type's defaults in project units: Fen's, with the project's own edits over them."""
    kind = LEGACY_TYPES.get(kind, kind)
    base = dict(FEN_DEFAULTS.get(kind) or FEN_DEFAULTS["Tree"], **{k: "" for k in OPTIONAL})
    ft = _ft(project)
    out = {k: (v * ft if k in LENGTHS else v) for k, v in base.items()}
    try:
        own = json.loads(_stored(project).get(kind) or "{}")
    except ValueError:
        own = {}
    for k, v in own.items():
        if k in KEYS:
            out[k] = str(v) if k in DATES or k in TEXTS else float(v)
    out[HABIT] = habit(out["LeafOut"], out["LeafFall"])
    return out


def edited_defaults(project, kind: str) -> set:
    try:
        return set(json.loads(_stored(project).get(kind) or "{}"))
    except ValueError:
        return set()


def set_type_default(project, kind: str, key: str, value) -> None:
    """A type's default changed (project units; a date as MMDD). An empty value or 0 goes back to
    Fen's."""
    kind = LEGACY_TYPES.get(kind, kind)
    if kind not in TYPES:
        raise ValueError(f"A plant type is {', '.join(TYPES)}, not {kind!r}")
    if key == HABIT:
        for k, v in habit_dates(value, kind).items():
            set_type_default(project, kind, k, v)
        return
    if key not in KEYS:
        raise ValueError(f"{key!r} isn't one of a plant's defaults")
    try:
        own = json.loads(_stored(project).get(kind) or "{}")
    except ValueError:
        own = {}
    if key in LEAF_DATES and str(value if value is not None else "").strip() in ("", "0", NO_DATE):
        own[key] = NO_DATE  # (left empty: an evergreen, not "back to Fen's")
    elif value in (None, "") or (key not in DATES and key not in TEXTS and float(value) == 0):
        own.pop(key, None)
    elif key in DATES:
        own[key] = parse_mmdd(value)
    elif key in TEXTS:
        own[key] = parse_colour(value)
    else:
        v = float(value)
        if v < 0:
            raise ValueError("A size or an age can't be below 0")
        own[key] = v
    project._set_pset(project.ifc_project, PSET, {kind: json.dumps(own, sort_keys=True)})


# ---------- a plant kind's values ----------


def own_values(t) -> dict:
    return cached_pset(t, "Ridge_PlantType") or {}


def value(project, t, key: str):
    """(value, from_default): the kind's own value, or its type's default when it has none (or
    its sizes are Ridge's placeholders)."""
    from . import plants

    if key == HABIT:
        (a, da), (b, db) = value(project, t, "LeafOut"), value(project, t, "LeafFall")
        return habit(a, b), da and db
    v = own_values(t)
    own = v.get(key)
    placeholder = key in ("MatureHeight", "MatureSpread") and v.get("SizesArePlaceholder") is not False
    if own not in (None, "") and not placeholder:
        try:
            return (str(own) if key in DATES or key in TEXTS else float(own)), False
        except (TypeError, ValueError):
            pass
    return type_defaults(project, plants.plant_type(t))[key], True


def values(project, t) -> dict:
    """{key: (value, from_default)} for every key."""
    return {k: value(project, t, k) for k in KEYS}


def set_value(project, t, key, val) -> None:
    """The kind's own value (kept when the schedule comes again); empty (or 0) back to the
    default."""
    from .landfx import PSET as LPSET
    from .landfx import PlantData

    if key == HABIT:
        from . import plants

        for k, v in habit_dates(val, plants.plant_type(t), project).items():
            set_value(project, t, k, v)
        return
    data = PlantData(project)
    if key in LEAF_DATES and str(val if val is not None else "").strip() in ("", "0", NO_DATE):
        val = NO_DATE  # (left empty: an evergreen; pick a date to give it one again)
    if val in (None, "") or (key not in DATES and key not in TEXTS and float(val) == 0):
        lock = data.locked(t) - {key}
        project._set_pset(t, LPSET, {key: None, "Locked": json.dumps(sorted(lock))})
        if key in ("MatureHeight", "MatureSpread"):
            project._set_pset(t, LPSET, {"SizesArePlaceholder": True})
        return
    if key in DATES or key in TEXTS:
        lock = data.locked(t) | {key}
        v = parse_mmdd(val) if key in DATES else parse_colour(val)
        project._set_pset(t, LPSET, {key: v, "Locked": json.dumps(sorted(lock))})
        return
    data.edit(t, key, float(val))


# ---------- growth ----------


def _date(yyyymmdd: str) -> datetime.date | None:
    s = str(yyyymmdd or "").replace("-", "")[:8]
    try:
        return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def phase_dates(project) -> list[tuple[str, str, datetime.date]]:
    """[(phase id, name, date)] in order; a phase with no date a year after the one before
    (the first, with none, today)."""
    from . import phases

    out, prev = [], None
    for ph in phases.phases(project):
        d = _date(phases.phase_date(project, ph["id"]))
        if d is None:
            d = datetime.date.today() if prev is None else prev.replace(year=prev.year + 1)
        out.append((ph["id"], ph["name"], d))
        prev = d
    return out


def years_between(a: datetime.date, b: datetime.date) -> float:
    return (b - a).days / 365.25


# The growth curve (Fen 261202, a biology textbook's: "their growth isn't linear"): slow while it
# establishes (lag), fast (log), slowing (diminishing), then steady at its mature size (stationary).
# A logistic over the plant's life from 0 to its Mature age: steepest at MIDPOINT of it, STEEPNESS
# how sharp the bend; scaled so it runs from exactly 0 to exactly 1.
STEEPNESS, MIDPOINT = 10.0, 0.42


def curve(f: float) -> float:
    """The share of its mature size (0 to 1) a plant has grown at f of its Mature age (0 to 1)."""
    f = min(max(float(f), 0.0), 1.0)

    def s(x):
        return 1.0 / (1.0 + math.exp(-STEEPNESS * (x - MIDPOINT)))

    lo, hi = s(0.0), s(1.0)
    return (s(f) - lo) / (hi - lo)


def growth(age: float, planted_age: float, mature_age: float) -> float:
    """How far from its Planted size to its Mature one a plant of this age is (0 to 1), along the
    growth curve from its age at planting (so it starts at its planted size, no jump; Fen 261202)."""
    if mature_age <= 0:
        return 1.0
    c0 = curve(planted_age / mature_age)
    if c0 >= 1.0 - 1e-9:
        return 1.0 if age >= planted_age else 0.0
    return min(max((curve(age / mature_age) - c0) / (1.0 - c0), 0.0), 1.0)


def planted_on(project, el, dates=None) -> tuple[datetime.date | None, bool]:
    """(the date the plant was planted, existing): an Existing plant's is the first phase's
    (and it is taken as mature then); a New one's the phase it is New in."""
    from . import phases, plants

    dates = dates if dates is not None else phase_dates(project)
    if not dates:
        return None, True
    by = {pid: d for pid, _n, d in dates}
    first = dates[0][0]
    own_date = _date((cached_pset(el, "Ridge_Plant") or {}).get("PlantedDate"))
    if own_date is not None:  # its own planting date (0.23, Fen 261203: "date planting" per plant)
        return own_date, False
    ev = plants._events(el)
    news = [pid for pid, *_ in dates if ev.get(pid) == "New"]
    if news:
        return by[news[0]], False
    if plants.status_in(project, el, first) == "Existing":
        return dates[0][2], True
    own = phases.phase_of(project, el)
    return by.get(own, dates[0][2]), False


def killed_on(project, el, dates=None) -> datetime.date | None:
    from . import plants

    dates = dates if dates is not None else phase_dates(project)
    ev = plants._events(el)
    kills = [d for pid, _n, d in dates if ev.get(pid) == "Kill"]
    return kills[0] if kills else None


def _evergreen(out_day: int, fall_day: int) -> bool:
    """An evergreen: no Leaf out or no Leaf fall date (0), or both the same day (as until 0.25)."""
    return out_day == 0 or fall_day == 0 or out_day == fall_day


def leaves_out(project, t, day: int) -> bool:
    """Are the kind's leaves out on this day of the year (1 to 365)?"""
    a = day_of_year(value(project, t, "LeafOut")[0])
    b = day_of_year(value(project, t, "LeafFall")[0])
    return _evergreen(a, b) or (a <= day < b if a <= b else (day >= a or day < b))


def age_for_height(v: dict, kind_age: float, height: float) -> float | None:
    """The age at which an existing plant of these values stands `height` tall: `at`'s growth, read backwards
    (0.105.53, Fen 261224: "often I dont know the age of the trees. Id like to be able to place a tree and scale it
    to the size shown in the Lidar Scan ... age the tree to the relative proportion of its mature size"). None
    when it is as tall as its Mature height or taller: full grown. No taller than its Planted height: its
    species' planted age."""
    ph, mh, ma = float(v["PlantedHeight"]), float(v["MatureHeight"]), float(v["MatureAge"])
    if ma <= 0 or mh <= ph or height >= mh - 1e-9:
        return None
    if height <= ph:
        return float(kind_age)
    want = (float(height) - ph) / (mh - ph)
    lo, hi = float(kind_age), ma
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if growth(mid, kind_age, ma) < want:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def prepare(project, els, dates=None, kinds=None) -> list[dict]:
    """What the plants' sizes over time need, read once (the IFC isn't read again while a slider
    moves): per plant its kind's values, when it was planted (and whether existing) and killed. kinds: the
    species' values already read, kept by the caller across calls (0.105.54: thousands of scanned trees, one
    call a tree, each read its species' thirty values again)."""
    dates = dates if dates is not None else phase_dates(project)
    kinds, out = ({} if kinds is None else kinds), []
    for el in els:
        t = ifcopenshell.util.element.get_type(el)
        key = t.GlobalId if t is not None else ""
        if key not in kinds:
            kinds[key] = {k: value(project, t, k)[0] for k in KEYS} if t is not None else None
            if kinds[key] is not None:
                kinds[key]["_out"] = day_of_year(kinds[key]["LeafOut"])
                kinds[key]["_fall"] = day_of_year(kinds[key]["LeafFall"])
                for k2 in ("Bloom", "Fruit"):
                    a, b = kinds[key][f"{k2}Start"], kinds[key][f"{k2}End"]
                    kinds[key][f"_{k2.lower()}"] = (day_of_year(a), day_of_year(b)) if a and b else None
        if kinds[key] is None:
            out.append(None)
            continue
        planted, existing = planted_on(project, el, dates)
        v = kinds[key]
        mine = cached_pset(el, "Ridge_Plant") or {}
        own = {k: float(mine[k]) for k in ("PlantedHeight", "PlantedWidth") if mine.get(k) not in (None, "")}
        if mine.get("OwnValues"):  # any other value of its own, over its species' (0.29)
            try:
                own = {**json.loads(mine["OwnValues"]), **own}
            except ValueError:
                pass
        if own:  # its own planted size, over its species' (0.23)
            v = {**v, **own}
            if "LeafOut" in own or "LeafFall" in own:
                v["_out"], v["_fall"] = day_of_year(v["LeafOut"]), day_of_year(v["LeafFall"])
        out.append({"v": v, "planted": planted, "existing": existing,
                    "killed": killed_on(project, el, dates),
                    "own_age": own.get("PlantedAge"), "kind_age": kinds[key]["PlantedAge"]})  # fmt: skip
    return out


def at(prepared: dict, when: datetime.date, day: int | None = None) -> dict:
    """One prepared plant on a date: {"age", "height", "spread", "grow" (0 to 1), "dead",
    "leaves"}; sizes in project units. day: the day of the year for its leaves (else when's)."""
    v = prepared["v"]
    planted = prepared["planted"] or when
    since = years_between(planted, when)
    own_age = prepared.get("own_age")
    if prepared["existing"] and own_age not in (None, ""):
        # an existing plant given its own age (Fen 261217: an old oak in the Existing phase goes
        # in large and grows on with the rest): its size at that age, along its kind's curve
        age = float(own_age) + since
        g = growth(age, prepared.get("kind_age", v["PlantedAge"]), v["MatureAge"])
    else:
        age = (v["MatureAge"] if prepared["existing"] else v["PlantedAge"]) + since
        g = growth(age, v["PlantedAge"], v["MatureAge"])
    if since < 0 and not prepared["existing"]:  # not planted yet: shown at its planted size
        g = 0.0
    killed = prepared["killed"]
    dead = age >= v["DeathAge"] > 0 or (killed is not None and when >= killed)
    day = min(max(int(day if day is not None else when.timetuple().tm_yday), 1), 365)
    a, b = v["_out"], v["_fall"]
    evergreen = _evergreen(a, b)  # (leaves all year, no fall colour: conifers)
    leaves = evergreen or ((a <= day < b) if a <= b else (day >= a or day < b))
    fall = leaves and not evergreen and _within(day, (b - FALL_DAYS - 1) % 365 + 1, b)
    bloom = not dead and v.get("_bloom") is not None and _within(day, *v["_bloom"], end_in=True)
    fruit = not dead and v.get("_fruit") is not None and _within(day, *v["_fruit"], end_in=True)
    return {
        "age": age,
        "height": v["PlantedHeight"] + g * (v["MatureHeight"] - v["PlantedHeight"]),
        "spread": v["PlantedWidth"] + g * (v["MatureSpread"] - v["PlantedWidth"]),
        "grow": g,
        "dead": bool(dead),
        "leaves": (not dead) and leaves,
        "fall": (not dead) and fall,  # its leaves in their fall colour
        "bloom": bool(bloom),
        "fruit": bool(fruit),
        "bloom_set": v.get("_bloom") is not None,  # (no dates: its flowers always show, as its model came)
        "fruit_set": v.get("_fruit") is not None,
        "dead_years": years_between(killed, when)
        if dead and killed is not None and when >= killed
        else (max(age - v["DeathAge"], 0.0) if dead else 0.0),
    }


# ---------- seasons by degrees (0.25, Fen 261204: "fade by unevenly removing small splotches") ----------
# at() says yes or no (leaves, fall, bloom, fruit); amounts() says how much, so a season can come
# on and go by degrees: the leaves open over LEAF_OUT_DAYS, turn over the first TURN_SHARE of the
# FALL_DAYS before their Leaf fall and drop over the rest; flowers and fruit come and go over EDGE_DAYS.
LEAF_OUT_DAYS, TURN_SHARE, EDGE_DAYS = 14, 0.6, 5


def _days_from(a: int, day: int) -> int:
    """Days from day a of the year on to day (wrapping past the year's end)."""
    return (int(day) - int(a)) % 365


def _window(day: int, a: int, b: int, edge: int) -> float:
    """0 to 1: how far in a window from day a to day b (wrapping) the day is, rising over `edge`
    days after a and falling over `edge` days before b (never more than half the window each)."""
    length = _days_from(a, b)
    into = _days_from(a, day)
    if into > length:
        return 0.0
    edge = max(min(edge, length / 2.0), 1e-9)
    return float(min(1.0, (into + 1) / edge, (length - into + 1) / edge))


def amounts(prepared: dict, day: int, dead: bool = False) -> dict:
    """A prepared plant's season on a day of the year, by degrees (each 0 to 1): "leaves" (how
    much of its foliage is on), "fall" (how much of it has turned), "bloom", "fruit". Agrees with
    at(): leaves 0 exactly when at() says no leaves, fall above 0 only in its fall days."""
    v = prepared["v"]
    day = min(max(int(day), 1), 365)
    a, b = v["_out"], v["_fall"]
    out = {"leaves": 0.0, "fall": 0.0, "bloom": 0.0, "fruit": 0.0}
    if dead:
        return out
    if _evergreen(a, b):
        out["leaves"] = 1.0
    else:
        length, into = _days_from(a, b), _days_from(a, day)
        if into < length:
            left = length - into  # days until its leaves are down
            fall_days = min(FALL_DAYS, length)
            turn_days = max(fall_days * TURN_SHARE, 1e-9)
            drop_days = max(fall_days - turn_days, 1e-9)
            opened = min(1.0, (into + 1) / max(min(LEAF_OUT_DAYS, length / 2.0), 1e-9))
            dropped = 1.0 if left > drop_days else max(left / drop_days, 0.02)
            out["leaves"] = float(min(opened, dropped))
            if left <= fall_days:
                out["fall"] = float(min(1.0, (fall_days - left + 1) / turn_days))
    for key in ("bloom", "fruit"):
        w = v.get(f"_{key}")
        if w is None:
            out[key] = 1.0  # (no dates: always showing, as its model came)
        else:
            out[key] = _window(day, w[0], w[1], EDGE_DAYS)
    return out


# ---------- said in words (0.26, Fen 261204: bloom "is hard to debug") ----------


def season_said(prepared: dict, state: dict, day: int) -> str:
    """What a plant is doing on a day of the year, in a line for its options: "On 10 May: no
    leaves yet (out 15 May); in bloom (1 May to 20 May); no fruiting dates". state: at()'s."""
    v = prepared["v"]

    def span(a, b):
        return f"{day_text(a)} to {day_text(b)}"

    parts = []
    if state.get("dead"):
        return f"On {day_text(day)}: dead"
    if state.get("existing") is False and state.get("years", 0.0) < 0:
        parts.append("not planted yet")
    if _evergreen(v["_out"], v["_fall"]):
        parts.append("evergreen")
    elif state["leaves"]:
        parts.append("in fall color" if state.get("fall") else "in leaf")
        parts[-1] += f" (leaves fall {day_text(v['_fall'])})"
    else:
        parts.append(f"no leaves (out {day_text(v['_out'])})")
    for key, word in (("bloom", "bloom"), ("fruit", "fruit")):
        w = v.get(f"_{key}")
        if w is None:
            parts.append(f"no {'bloom' if key == 'bloom' else 'fruiting'} dates")
        elif state[key]:
            parts.append(f"in {word} ({span(*w)})")
        else:
            parts.append(f"not in {word} ({span(*w)})")
    return f"On {day_text(day)}: " + "; ".join(parts)


# ---------- no two plants quite alike (0.25, Fen 261204) ----------


def variation(guid: str) -> tuple[float, float]:
    """A plant's own (turn about its trunk, 0 to 1 of a full turn; size, -1 to 1), worked out from
    its GlobalId: the same every time, on every computer, with nothing stored. For drawing only:
    "so the trees don't look like copies ... it doesn't look so digital". Schedules and reports
    keep the kind's size."""
    import hashlib

    h = hashlib.blake2b(str(guid).encode("utf-8"), digest_size=8).digest()
    turn = int.from_bytes(h[:4], "big") / 2**32
    size = int.from_bytes(h[4:], "big") / (2**32 - 1) * 2.0 - 1.0
    return turn, size


def varied_size(guid: str, percent: float) -> float:
    """What a plant's drawn size is multiplied by, for a Size variation of percent (15: 0.85 to 1.15)."""
    return 1.0 + variation(guid)[1] * max(float(percent or 0.0), 0.0) / 100.0


def _within(day, a, b, end_in=False) -> bool:
    """day (1 to 365) between a and b (wrapping past the year's end); b counted when end_in."""
    if a <= b:
        return a <= day < b or (end_in and day == b)
    return day >= a or day < b or (end_in and day == b)


def state(project, el, when: datetime.date, day: int | None = None, dates=None) -> dict:
    """The plant on a date (see at)."""
    return at(prepare(project, [el], dates)[0], when, day)


# ---------- the timeline (not to scale) ----------

TAIL = 1.5  # the room the years after the last phase get, in steps between phases


def timeline(project, max_years: float = 50.0):
    """The slider's marks: (start date, [(position 0..1, label, date)], max years). Phases first,
    then a mark every ten years after the last."""
    dates = phase_dates(project)
    start = dates[0][2] if dates else datetime.date.today()
    knots = _knots(dates, start, max_years)
    marks = [(_pos(knots, years_between(start, d)), n, d) for _pid, n, d in dates]
    last = years_between(start, dates[-1][2]) if dates else 0.0
    y = 10.0 * (math.floor(last / 10.0) + 1)
    while y < max_years:
        marks.append((_pos(knots, y), f"+{y:g} yr", _add_years(start, y)))
        y += 10.0
    return start, marks, max_years


def _add_years(d: datetime.date, years: float) -> datetime.date:
    return d + datetime.timedelta(days=round(years * 365.25))


def _knots(dates, start, max_years):
    """[(slider position, years since start)]: every phase one step apart, the tail TAIL steps."""
    ys = sorted({max(years_between(start, d), 0.0) for *_x, d in dates}) or [0.0]
    ys = [y for y in ys if y < max_years] or [0.0]
    n = len(ys) - 1
    room = n + TAIL
    return [(k / room, y) for k, y in enumerate(ys)], (n / room, ys[-1]), max(max_years, ys[-1] + 1e-6)


def _pos(knots, years) -> float:
    pts, (p_last, y_last), y_max = knots
    if years >= y_last:
        f = min((years - y_last) / (y_max - y_last), 1.0) if y_max > y_last else 1.0
        return p_last + (1.0 - p_last) * math.sqrt(f)  # the first years after roomier
    for (p0, y0), (p1, y1) in zip(pts, pts[1:], strict=False):
        if years <= y1:
            return p0 + (p1 - p0) * ((years - y0) / (y1 - y0) if y1 > y0 else 0.0)
    return p_last


def years_at(project, position: float, max_years: float = 50.0) -> float:
    """The years since the start a slider position (0..1) stands for."""
    dates = phase_dates(project)
    start = dates[0][2] if dates else datetime.date.today()
    pts, (p_last, y_last), y_max = _knots(dates, start, max_years)
    position = min(max(float(position), 0.0), 1.0)
    if position >= p_last:
        f = ((position - p_last) / (1.0 - p_last)) ** 2 if p_last < 1.0 else 0.0
        return y_last + f * (y_max - y_last)
    for (p0, y0), (p1, y1) in zip(pts, pts[1:], strict=False):
        if position <= p1:
            return y0 + (y1 - y0) * ((position - p0) / (p1 - p0) if p1 > p0 else 0.0)
    return y_last


def date_at(project, position: float, max_years: float = 50.0) -> datetime.date:
    dates = phase_dates(project)
    start = dates[0][2] if dates else datetime.date.today()
    return _add_years(start, years_at(project, position, max_years))


def position_of(project, when: datetime.date, max_years: float = 50.0) -> float:
    dates = phase_dates(project)
    start = dates[0][2] if dates else datetime.date.today()
    return _pos(_knots(dates, start, max_years), years_between(start, when))


# ---------- the seasons ----------

# (day of the year, label): Fen 261130 "tick marks for the equinoxes and solstices"
SEASON_MARKS = ((79, "Spring equinox"), (172, "Summer solstice"), (265, "Fall equinox"), (355, "Winter solstice"))
SUMMER = 172  # the season slider's start: leaves out


def day_text(day: int) -> str:
    d = datetime.date(2001, 1, 1) + datetime.timedelta(days=int(day) - 1)
    return f"{d:%b} {d.day}"


# ---------- believable test values (0.22, Fen 261203: "a test feature under Advanced ... assign random
# believable values to plants ... just for testing the system") ----------

_TEST_RANGES = {  # (low, high): feet, years, month-day windows
    "Tree": {"MatureHeight": (25, 80), "MatureSpread": (20, 60), "MatureAge": (40, 120), "LeafOut": ("0420", "0520"),
             "LeafFall": ("1001", "1105"), "Bloom": ("0401", "0610", 10, 30), "Fruit": ("0715", "1015", 20, 45)},
    "Shrub": {"MatureHeight": (3, 15), "MatureSpread": (3, 12), "MatureAge": (10, 40), "LeafOut": ("0415", "0515"),
              "LeafFall": ("1001", "1115"), "Bloom": ("0425", "0715", 10, 25), "Fruit": ("0801", "1101", 20, 60)},
    "Forb": {"MatureHeight": (1, 5), "MatureSpread": (1, 3), "MatureAge": (2, 4), "LeafOut": ("0410", "0525"),
             "LeafFall": ("0915", "1101"), "Bloom": ("0515", "0915", 14, 45), "Fruit": None},
    "Grass": {"MatureHeight": (1, 6), "MatureSpread": (1, 4), "MatureAge": (2, 4), "LeafOut": ("0420", "0520"),
              "LeafFall": ("1001", "1201"), "Bloom": ("0715", "0915", 14, 40), "Fruit": None},
}  # fmt: skip
_BLOOMS = ("#f4f1e8", "#f7c6d9", "#e07a9a", "#c03a5b", "#f2d16b", "#f0a23b", "#9b7fd1", "#5d6ad8", "#ffffff")
_FALLS = ("#c0392b", "#e67e22", "#f1c40f", "#a0522d", "#8b5a2b", "#b03060", "#d35400")
_FRUITS = ("#8e1b2c", "#2c3e8f", "#c0392b", "#e67e22", "#4a235a", "#f5f5f5")


def _day(mmdd: str) -> int:
    return day_of_year(mmdd)


def _mmdd(day: int) -> str:
    d = datetime.date(2001, 1, 1) + datetime.timedelta(days=max(0, min(364, int(day) - 1)))
    return d.strftime("%m%d")


def believable_values(kind: str, rng) -> dict:
    """Plausible values for one plant species of a type: sizes, ages, leaf, bloom and fruit dates
    and colors (rng: a random.Random)."""
    r = _TEST_RANGES.get(kind) or _TEST_RANGES["Shrub"]
    out = {k: round(rng.uniform(*r[k]), 1) for k in ("MatureHeight", "MatureSpread", "MatureAge")}
    out["MatureSpread"] = round(min(out["MatureSpread"], out["MatureHeight"] * 1.3), 1)
    out["LeafOut"] = _mmdd(rng.randint(_day(r["LeafOut"][0]), _day(r["LeafOut"][1])))
    out["LeafFall"] = _mmdd(rng.randint(_day(r["LeafFall"][0]), _day(r["LeafFall"][1])))
    lo, hi, short, long = r["Bloom"]
    start = rng.randint(_day(lo), _day(hi))
    out["BloomStart"], out["BloomEnd"] = _mmdd(start), _mmdd(start + rng.randint(short, long))
    out["BloomColour"] = rng.choice(_BLOOMS)
    out["FallColour"] = rng.choice(_FALLS) if kind in ("Tree", "Shrub") else rng.choice(("#b59a5a", "#a0522d"))
    if r["Fruit"]:
        lo, hi, short, long = r["Fruit"]
        start = max(rng.randint(_day(lo), _day(hi)), _day(out["BloomEnd"]) + 20)
        out["FruitStart"], out["FruitEnd"] = _mmdd(start), _mmdd(start + rng.randint(short, long))
        out["FruitColour"] = rng.choice(_FRUITS)
    return out


def vary_from_defaults(project, percent: float = 20.0, seed: int | None = None) -> int:
    """Give every plant species its own values near its type's defaults (Planting's Advanced, 0.25,
    Fen 261204: "an option to randomize the values per species in the current model ... say within
    +/-20% or the colors would be random ... helpful for testing to have that data populate easily"):
    each size and age within percent of the default, each date within that share of two months of
    it (bloom and fruit dates made up when the type has none), each color picked at random. An
    evergreen type's species stay evergreen. Returns how many species changed."""
    import random

    from . import plants

    rng = random.Random(seed)
    share = max(float(percent), 0.0) / 100.0
    n = 0
    for t in plants.species_types(project).values():
        kind = plants.plant_type(t)
        d = type_defaults(project, kind)
        made = believable_values(kind, rng)  # (dates and colours for what the type leaves empty)
        for key in KEYS:
            base = d.get(key)
            if key in TEXTS:
                v = made.get(key) or rng.choice(_BLOOMS)
            elif key in DATES:
                if key in LEAF_DATES and day_of_year(base) == 0:
                    continue  # (an evergreen type: left as it is)
                day = day_of_year(base) or (day_of_year(made[key]) if made.get(key) else 0)
                if not day:
                    continue
                v = _mmdd((day + round(rng.uniform(-share, share) * 60) - 1) % 365 + 1)
            else:
                if not base:
                    continue
                v = float(base) * (1.0 + rng.uniform(-share, share))
            set_value(project, t, key, v)
        n += 1
    return n


def assign_test_values(project, seed: int | None = None) -> int:
    """Give every plant species believable, different values (for testing the seasons and growth; each
    species its own). Returns how many species changed."""
    import random

    from . import plants

    rng = random.Random(seed)
    n = 0
    for t in plants.species_types(project).values():
        kind = plants.plant_type(t)
        ft = _ft(project)
        for key, v in believable_values(kind, rng).items():
            set_value(project, t, key, v * ft if key in LENGTHS else v)
        n += 1
    return n
