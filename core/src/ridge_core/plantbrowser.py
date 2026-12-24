"""The plant browser (0.23, Fen 261203): the Planting list as Type ▸ Species ▸ Plant.

Hundreds of plants of dozens of species don't fit a flat list, so the list is a tree drawn with the
lists both apps already have: a row per plant type ("Trees"), under it a row per species, and under
the species that is open, a row per plant. Picking a type opens or closes it; picking a species opens
it (and closes the one that was open: one open at a time, so the list stays short). The rows' ids say
which level they are: "type:Tree", a species' GlobalId, a plant's GlobalId.

Above the list, a filter: words to look for (botanical, common name or code), a type, and which plants
to show (all, those set by hand, those that need information, the selected ones, the new ones in this
phase).

A plant's status is worked out for the phase being looked at (Existing, New, Kill, Remove): the list
shows the plants that are there in this state, each with its status now.

Each value of a species says where it comes from: set here (a × takes it back), the office plant library
(plantlibrary), LandFX, or its type's default. A plant can have its own planted size and date (Ridge_Plant
PlantedHeight, PlantedWidth, PlantedDate), over its species'.
"""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass, field, replace

import ifcopenshell.util.element

from .pset_cache import cached_pset

TYPE_ROW = "type:"  # a type row's id: "type:Tree"
TYPE_NAMES = {"Forest": "Forests", "Tree": "Trees", "Shrub": "Shrubs", "Forb": "Forbs", "Grass": "Grasses"}
OPEN, CLOSED = "▾ ", "▸ "  # a row's caret
INDENT = "    "  # a species row under its type; a plant row twice

SHOW = (
    ("all", "All plants"),
    ("hand", "Set by hand"),
    ("missing", "Needs information"),
    ("selected", "Selected"),
    ("new", "New in this phase"),
    ("edited", "Edited plants"),  # 0.83.0 (Fen 261217): only plants with a value of their own
)  # (the same as panel.FIELDS["PlantFilter"]'s Show)

# where a species' value comes from (its label says it; only one set here has the × to take it back)
HERE, LIBRARY, LANDFX, DEFAULT = "here", "library", "landfx", "default"
SOURCE_NOTES = {HERE: " (set here)", LIBRARY: " (office library)", LANDFX: " (LandFX)", DEFAULT: " (type default)"}
CLEAR = "clear:"  # a field's × button: "clear:MatureHeight"
RUN = "run:"  # a species' row in Planting: a field set for every one of its plants ("run:PlantedHeight"; 0.87.0)
RUN_KEYS = ("PlantedSize", "PlantedHeight", "PlantedWidth", "PlantedAge", "PlantedDate", "GroundTreatment",
            "GroundRadius")  # fmt: skip

PLANT_KEYS = ("PlantedHeight", "PlantedWidth", "PlantedDate")  # a plant's own (Ridge_Plant)
PLANTED = ("PlantedHeight", "PlantedWidth", "PlantedAge")  # (0.81.0) set plant by plant, not on its species


@dataclass
class Browser:
    """What the list shows: the filter and which rows are open (a view setting, not in the IFC)."""

    search: str = ""
    kind: str = "all"  # "all" types, else a type (Tree, Shrub, Forb, Grass)
    show: str = "all"
    # One caret open at each level (0.29, Fen 261205: "It should default to showing only the top level
    # types at first ... Only one carrot level open at a time")
    open_type: str | None = None  # the one type open (its species shown); None: only the types
    open_species: str | None = None  # the one species open (its plants shown)
    open_all: bool = False  # every type open (the tests'; an "Expand all" could set it)
    selected: set = field(default_factory=set)  # the plants selected on the map or in the view


def level_of(project, ident) -> str:
    """ "type", "species", "plant", or "" when the id is no row's."""
    if not ident:
        return ""
    if str(ident).startswith(TYPE_ROW):
        return "type"
    try:
        el = project.model.by_guid(ident)
    except (RuntimeError, TypeError):
        return ""
    if el.is_a("IfcTypeObject"):
        return "species"
    from . import plants

    return "plant" if el in set(plants.plants(project)) else ""


def species_of(project, ident):
    """The species (plant type element) a row stands for: its own, or its plant's; None for a type row."""
    lvl = level_of(project, ident)
    if lvl == "species":
        return project.model.by_guid(ident)
    if lvl == "plant":
        return ifcopenshell.util.element.get_type(project.model.by_guid(ident))
    return None


def plants_of_row(project, ident, sid) -> list:
    """The plants (elements) a row stands for in state sid: a type's, a species', or the one plant."""
    from . import plants, states

    lvl = level_of(project, ident)
    if lvl == "type":
        kind = str(ident)[len(TYPE_ROW) :]
        return [el for t in plants.species_types(project).values() if plants.list_type(t) == kind
                for el in plants.plants_of(project, t, sid)]  # fmt: skip
    if lvl == "species":
        return plants.plants_of(project, project.model.by_guid(ident), sid)
    if lvl == "plant":
        el = project.model.by_guid(ident)
        return [el] if states.visible(project, el, sid) else []
    return []


def pick(browser: Browser, project, ident) -> bool:
    """A row picked (its name clicked): it is selected, and nothing opens or closes (0.24.1, Fen
    261204: until then a click both selected a row and opened it, and refilled the whole list).
    Always False: the rows don't change."""
    return False


def toggle(browser: Browser, project, ident) -> bool:
    """A row's caret clicked: a type opens or closes; a species opens (the one open before closes)
    or, if it was the open one, closes. True when the rows change."""
    lvl = level_of(project, ident)
    if lvl == "type":
        kind = str(ident)[len(TYPE_ROW) :]
        browser.open_type = None if browser.open_type == kind else kind
        browser.open_species = None
        return True
    if lvl == "species":
        browser.open_species = None if browser.open_species == ident else ident
        return True
    return False


def reveal(browser: Browser, project, guid) -> bool:
    """A plant's own row brought into the list: its type opened, its species the open one (0.26,
    Fen 261204: "can selecting a plant in the viewport select it in the plant list?"). True when the
    rows change. A filter that leaves its species out is left as it is (its row then isn't there)."""
    from . import plants

    try:
        el = project.model.by_guid(guid)
    except (RuntimeError, TypeError):
        return False
    t = ifcopenshell.util.element.get_type(el)
    if t is None:
        return False
    kind = plants.list_type(t)
    changed = browser.open_type != kind or browser.open_species != t.GlobalId
    browser.open_type = kind
    browser.open_species = t.GlobalId
    return changed


# ---------- what a species has, and where each value comes from


def sources(project, t) -> dict:
    """{key: HERE | LIBRARY | LANDFX | DEFAULT} for each of a species' values (plantlife.KEYS)."""
    from . import plantlife
    from .landfx import PlantData

    locked = PlantData(project).locked(t)
    own = plantlife.own_values(t)
    try:
        lib = set(json.loads(own.get("FromLibrary") or "[]"))
    except ValueError:
        lib = set()
    out = {}
    for k in plantlife.KEYS:
        if k in locked:
            out[k] = HERE
        elif plantlife.value(project, t, k)[1]:
            out[k] = DEFAULT
        elif k in lib:
            out[k] = LIBRARY
        else:
            out[k] = LANDFX
    return out


def set_by_hand(project, t) -> bool:
    from .landfx import PlantData

    return bool(PlantData(project).locked(t))


def plant_own(el) -> dict:
    """A plant's own planted size and date ({} when it takes its species')."""
    v = cached_pset(el, "Ridge_Plant") or {}
    return {k: v[k] for k in PLANT_KEYS if v.get(k) not in (None, "")}


# ---------- the rows


def _matches(words, t, values) -> bool:
    if not words:
        return True
    from .plantlibrary import species_name

    text = " ".join(str(x) for x in (species_name(t), values.get("Common"), values.get("Code"), t.Name) if x).lower()
    return all(w in text for w in words)


def items(project, sid, pid, browser: Browser | None = None) -> list:
    """The list's rows, Type ▸ Species ▸ Plant, filtered as browser says (panel.Item each)."""
    from collections import Counter

    from . import plantareas, plants, states
    from .landfx import PlantData
    from .panel import Item, status_summary
    from .plantlibrary import needs, species_name

    b = browser or Browser()
    data = PlantData(project)
    words = [w for w in b.search.lower().split() if w]
    by_type: dict = {}  # type guid -> [plants visible here]
    for el in plants.plants(project):
        if states.visible(project, el, sid):
            t = ifcopenshell.util.element.get_type(el)
            if t is not None:
                by_type.setdefault(t.GlobalId, []).append(el)
    status = plants.statuses(project, [el for els in by_type.values() for el in els], pid) if pid else {}
    try:  # (the Planting Areas' plants count too: the schedule's numbers, 0.14)
        area_counts = plantareas.schedule_counts(project, sid)
    except Exception as e:  # (never the list lost for an area that can't be worked out)
        from . import log

        log.caught(e, "counting the Planting Areas' plants")
        area_counts = {}

    groups: dict = {}  # kind -> [(name, Item, [plant Items])]
    for t in data.types():
        kind = plants.list_type(t)  # (0.102.0: a Forest's own row, first)
        if b.kind not in ("", "all") and kind != b.kind:
            continue
        v = data.values(t)
        if not _matches(words, t, v):
            continue
        mine = [el for el in by_type.get(t.GlobalId, []) if status.get(el.GlobalId) != plants.GONE]
        if b.show == "hand" and not (set_by_hand(project, t) or any(plant_own(el) for el in mine)):
            continue
        if b.show == "missing" and not needs(project, t):
            continue
        if b.show == "selected":
            mine = [el for el in mine if el.GlobalId in b.selected]
            if not mine:
                continue
        if b.show == "new":
            mine = [el for el in mine if status.get(el.GlobalId) == "New"]
            if not mine:
                continue
        if b.show == "edited":  # (0.83.0: a plant with a value of its own; its species and type shown with it)
            mine = [el for el in mine if plant_own(el) or own_values(el)]
            if not mine:
                continue
        n = len(mine) + int(area_counts.get(t.GlobalId, 0) if b.show in ("all", "hand", "missing") else 0)
        name = species_name(t) or "Plant"
        it = Item(t.GlobalId, name, None, str(n), "plant", tag=kind)
        counts = Counter(status[el.GlobalId] for el in mine if el.GlobalId in status)
        it.note, it.note_tip = status_summary(counts)
        opened = b.open_species == t.GlobalId
        it.level, it.caret = 1, (("open" if opened else "closed") if mine else "")
        if data.locked(t):
            it.prefix = "🔒 "
        missing = needs(project, t)
        if missing:  # (said on hover, after its status)
            from .plantlife import KEYS

            said = ", ".join(KEYS[k][0].lower() if k in KEYS else k for k in missing)
            it.note_tip = (it.note_tip + "\nNeeds information: " + said).strip()
        rows = []
        if opened:
            from . import plantlife

            dates = plantlife.phase_dates(project)
            planted_dates = {el.GlobalId: plantlife.planted_on(project, el, dates)[0] for el in mine}
            for k, el in enumerate(mine, 1):
                own = plant_own(el) or own_values(el)
                p = Item(el.GlobalId, f"{name} {k}", None, "", "plant_one")
                p.level, p.prefix = 2, ("✎ " if own else "")
                p.own = bool(own)  # (0.83.0: drawn green)
                p.note = status.get(el.GlobalId, "")
                when = planted_dates.get(el.GlobalId)
                p.info = when.isoformat() if when else ""  # its planting date (its own, or its phase's)
                p.shown = None
                rows.append(p)
        groups.setdefault(kind, []).append((name.lower(), it, rows, counts, n))

    out = []
    finding = bool(words) or b.kind not in ("", "all") or b.show != "all"
    first = (plants.FOREST, *plants.PLANT_TYPES)
    order = list(first) + sorted(k for k in groups if k not in first)
    for kind in order:
        if kind not in groups:
            continue
        members = sorted(groups[kind], key=lambda g: g[0])
        total = sum(g[4] for g in members)
        counts = Counter()
        for g in members:
            counts.update(g[3])
        closed = (
            kind != b.open_type and not finding and not b.open_all
        )  # (a filter's finds are shown: their types open)
        head = Item(TYPE_ROW + kind, f"{TYPE_NAMES.get(kind, kind)} ({len(members)} species)", None, str(total),
                    "plant_type", tag="")  # fmt: skip
        head.level, head.caret = 0, ("closed" if closed else "open")
        head.note, head.note_tip = status_summary(counts)
        head.shown = None
        out.append(head)
        if closed:
            continue
        for _n, it, rows, _c, _t in members:
            out.append(it)
            out.extend(rows)
    return out


# ---------- the filter above the list


def filter_options(browser: Browser):
    from .panel import FIELDS, OptionsView

    view = OptionsView()
    find, kind, show = FIELDS["PlantFilter"]
    view.fields = [(find, browser.search), (kind, browser.kind), (show, browser.show)]
    return view


def set_filter(browser: Browser, key, value) -> None:
    if key == "PlantFind":
        browser.search = str(value or "")
    elif key == "PlantOfType":
        browser.kind = str(value or "all")
    elif key == "PlantShow":
        if str(value) not in dict(SHOW):
            raise ValueError(f"Show is one of {', '.join(dict(SHOW).values())}")
        browser.show = str(value)
    else:
        raise KeyError(key)


# ---------- a species' and a plant's options


def life_fields(project, t) -> list:
    """The species' values, each label saying where it comes from; one set here has a × to take it back
    (to the office library's, LandFX's or its type's default)."""
    from . import panel, plantlife

    src = sources(project, t)
    out = []
    for f in panel.FIELDS["Plant"]:
        if f.key in PLANTED:  # (0.81.0, Fen 261217: "Planted Height Width Age should all be tree by tree")
            continue
        v, from_default = plantlife.value(project, t, f.key)
        if f.key in plantlife.DATES:
            v = plantlife.mmdd_text(v)
        s = src.get(f.key, DEFAULT)
        if not (s == DEFAULT and v in ("", None)):  # (bloom and fruit: empty unless given, no note)
            f = replace(f, label=f.label + SOURCE_NOTES[s])
        if s == HERE:
            f = replace(f, buttons=((CLEAR + f.key, "×"),))
        else:  # not its own: drawn grey; typing a value makes it its own (0.29, Fen 261205)
            f = replace(f, inherited=True)
        out.append((f, v))
    return out


def plant_fields(project, el, pid, sizes=()) -> list:
    """One plant's own: its status, how it was planted (a size from the office library, or its height
    and width), and the date it was planted (empty: its phase's)."""
    from . import panel, plantlife, plants

    t = ifcopenshell.util.element.get_type(el)
    own = plant_own(el)
    out = []
    if pid is not None:
        out.append((panel.FIELDS["PlantStatus"][0], plants.status_in(project, el, pid)))
    size_f = panel.FIELDS["PlantOwn"][0]
    if sizes:
        size_f = replace(size_f, tip=size_f.tip + ": " + ", ".join(sizes))
    out.append((size_f, str((cached_pset(el, "Ridge_Plant") or {}).get("PlantedSize") or "")))
    over = own_values(el)
    _when, existing = plantlife.planted_on(project, el)
    for k, label in (("PlantedHeight", "Planted height"), ("PlantedWidth", "Planted width"),
                     ("PlantedAge", "Planted age")):  # fmt: skip
        mine = own.get(k) if k != "PlantedAge" else over.get(k)  # (0.81.0: its age too, tree by tree)
        sp = plantlife.value(project, t, k)[0] if t is not None else 0.0
        tip = f"This plant's {label.lower()}; empty: its species'"
        if k == "PlantedAge" and existing:  # (Fen 261217: an existing old oak goes in large, grows on)
            label = "Age at the first phase"
            sp = plantlife.value(project, t, "MatureAge")[0] if t is not None else 0.0
            tip = (
                "An existing plant's age at the first phase: drawn at that age's size along its "
                "species' growth, and growing on with the rest; empty: full grown"
            )
        f = panel.Field(k, label + (" (its own)" if mine is not None else " (its species')"), "float", tip,
                        0.0, 1000.0, 0.5, 2, unit="yr" if k == "PlantedAge" else "L")  # fmt: skip
        f = replace(f, buttons=((CLEAR + k, "×"),), own=True) if mine is not None else replace(f, inherited=True)
        out.append((f, float(mine) if mine is not None else round(float(sp), 2)))
    if existing and t is not None:
        # 0.105.53 (Fen 261224: an existing tree whose age is not known, sized from the lidar scan): its size at
        # the first phase, typed; its age is worked out from it along its species' growth, and it grows on
        now = _size_now(project, el)
        if now is not None:
            for k, label, what in (("HeightNow", "Height at the first phase", "height"),
                                   ("WidthNow", "Width at the first phase", "spread")):  # fmt: skip
                tip = (
                    "How tall this existing plant is at the first phase (measured, or read from a scan). Its age is "
                    "worked out from it along its species' growth, so it grows on from there with the years. As "
                    "tall as its species' mature height or taller: full grown, at this height"
                    if k == "HeightNow"
                    else "How wide this existing plant is at the first phase: it keeps that proportion as it grows"
                )
                out.append((panel.Field(k, label, "float", tip, 0.0, 1000.0, 0.5, 2, unit="L"),
                            round(float(now[what]), 2)))  # fmt: skip
    when, _existing = plantlife.planted_on(project, el)
    mine = own.get("PlantedDate")
    f = panel.FIELDS["PlantOwn"][1]
    f = replace(f, label=f.label + (" (its own)" if mine else " (its phase's)"))
    f = replace(f, buttons=((CLEAR + "PlantedDate", "×"),), own=True) if mine else replace(f, inherited=True)
    out.append((f, date_text(mine) if mine else (when.isoformat() if when else "")))
    # 0.83.0 (Fen 261217: "only the status, and as planted settings should ever be in the Bio > Planting panel, and
    # by default the individual plants inherit the settings of their Species (ie. they appear greyed out), unless
    # something is edited and then that setting becomes localized"): the species' other values are in Lib › Plants
    # (the pencil); a value this plant was given of its own before is still shown here, green, with its ×
    if t is not None:
        for sf in panel.FIELDS["Plant"]:
            if sf.key in PLANTED:
                continue
            if sf.key == plantlife.HABIT:
                if any(k in over for k in plantlife.LEAF_DATES):
                    dates = [over[k] if k in over else plantlife.value(project, t, k)[0]
                             for k in plantlife.LEAF_DATES]  # fmt: skip
                    out.append((replace(sf, label=sf.label + " (its own)", own=True,
                                        buttons=((CLEAR + sf.key, "×"),)), plantlife.habit(*dates)))  # fmt: skip
                continue
            if sf.key in over:
                v = plantlife.mmdd_text(over[sf.key]) if sf.key in plantlife.DATES else over[sf.key]
                out.append((replace(sf, label=sf.label + " (its own)", own=True,
                                    buttons=((CLEAR + sf.key, "×"),)), v))  # fmt: skip
    return out


OWN = "OwnValues"  # Ridge_Plant: a JSON of the plant's own values of its species' keys (plantlife.KEYS)


def run_fields(per_plant: list) -> list:
    """A species' row in Bio › Planting (0.87.0, Fen 261217: "these same [settings] should be available for species
    too, as species might be planted in runs where all those settings would be the same"): how its plants were
    planted, as one plant's fields are, each for all of them. per_plant: each plant's own [(Field, value)] (its
    planted fields and its ground). A field all of them have alike is shown as theirs (its species' value, grey,
    where none has its own); where they differ it says (mixed) and shows the first one's. Setting one sets it for
    every plant of the species here (`RUN` + key); × takes them all back to the species'."""
    if not per_plant:
        return []
    out = []
    for f, v in per_plant[0]:
        if f.key not in RUN_KEYS:
            continue
        same = True
        for other in per_plant[1:]:
            g = next(((of, ov) for of, ov in other if of.key == f.key), None)
            if g is None or bool(g[0].own) != bool(f.own) or g[1] != v or bool(g[0].inherited) != bool(f.inherited):
                same = False
                break
        label = f.label.replace(" (its own)", " (its plants')")
        if not same:
            base = label.split(" (")[0]
            f = replace(f, label=base + " (mixed)", inherited=False, own=True)
        else:
            f = replace(f, label=label)
        buttons = (
            ((CLEAR + RUN + f.key, "×"),)
            if (f.own or not same) and f.key not in ("GroundTreatment", "GroundRadius", "PlantedSize")
            else ()
        )
        out.append((replace(f, key=RUN + f.key, buttons=buttons), v))
    return out


def own_values(el) -> dict:
    """A plant's own values over its species' ({} when it takes them all)."""
    try:
        v = json.loads((cached_pset(el, "Ridge_Plant") or {}).get(OWN) or "{}")
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def date_text(yyyymmdd) -> str:
    s = str(yyyymmdd or "").replace("-", "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else s


def parse_date(text) -> str:
    """ "2027-04-15" (or 20270415, 2027/4/15) as YYYYMMDD; "" for empty. A wrong date says so."""
    s = str(text or "").strip()
    if not s:
        return ""
    for sep in ("-", "/", "."):
        if sep in s:
            parts = s.split(sep)
            break
    else:
        parts = [s[:4], s[4:6], s[6:8]]
    try:
        d = datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, IndexError) as e:
        raise ValueError(f"A date is YYYY-MM-DD (2027-04-15), not “{s}”") from e
    return d.strftime("%Y%m%d")


def _size_now(project, el, when=None, kept=None):
    """An existing plant on the first phase's date, or on `when` (`plantlife.at`), or None when it has no species or
    no date. kept: a dict the caller keeps across many plants (the phases' dates and the species' values, read
    once: `fromscan._sized`)."""
    from . import plantlife

    kept = {} if kept is None else kept
    if "dates" not in kept:
        kept["dates"] = plantlife.phase_dates(project)
    dates = kept["dates"]
    prep = plantlife.prepare(project, [el], dates, kept.setdefault("kinds", {}))[0]
    if prep is None or not dates:
        return None
    return {**plantlife.at(prep, when or prep["planted"] or dates[0][2]), "_prep": prep}


def set_size_now(project, el, key, value, when=None, kept=None) -> None:
    """An existing plant's height or width at the first phase (0.105.53), or on the date `when` (as it was sized by
    hand in the view on the date shown: it is exactly that size on that date). Height: its age is worked out along
    its species' growth (`plantlife.age_for_height`) and kept as its own age at the first phase; as tall as its
    Mature height or taller, it is full grown and that height is its own Mature height. Width: kept as its own
    proportion (its own Mature spread, so that it is this wide then); a plant that has not grown yet takes it as
    its planted width. Empty or 0: its species' values again."""
    from . import plantlife

    now = _size_now(project, el, when, kept)
    if now is None:
        raise ValueError("This plant has no species or no phase date to work its size out from")
    prep, over = now["_prep"], own_values(el)
    empty = value in (None, "") or float(value) == 0
    if key == "HeightNow":
        over.pop("PlantedAge", None)
        over.pop("MatureHeight", None)
        if not empty:
            v = {**prep["v"]}
            t = ifcopenshell.util.element.get_type(el)
            # (its species' own: not a height typed before. Read once a species when the caller keeps it)
            mature = (kept if kept is not None else {}).setdefault("mature", {})
            tid = t.id() if t is not None else 0
            if tid not in mature:
                mature[tid] = plantlife.value(project, t, "MatureHeight")[0]
            v["MatureHeight"] = mature[tid]
            kind_age = prep.get("kind_age", v["PlantedAge"])
            age = plantlife.age_for_height(v, kind_age, float(value))
            if age is None:
                over["MatureHeight"] = float(value)
            else:
                first = prep["planted"] or (kept or {}).get("dates", None) or plantlife.phase_dates(project)
                first = first[0][2] if isinstance(first, list) else first
                since = plantlife.years_between(first, when) if when is not None else 0.0
                over["PlantedAge"] = round(max(age - since, 0.0), 3)  # (its age at the first phase)
        project._set_pset(el, "Ridge_Plant", {OWN: json.dumps(over, sort_keys=True) if over else None})
        return
    over.pop("MatureSpread", None)
    planted_w = None
    if not empty:
        g, pw = float(now["grow"]), float(prep["v"]["PlantedWidth"])
        if g > 1e-6:
            over["MatureSpread"] = max(pw + (float(value) - pw) / g, 0.01)
        else:
            planted_w = float(value)
    project._set_pset(el, "Ridge_Plant", {OWN: json.dumps(over, sort_keys=True) if over else None})
    if planted_w is not None:
        project._set_pset(el, "Ridge_Plant", {"PlantedWidth": planted_w})


def set_sizes_now(project, el, height, width, kept=None) -> None:
    """An existing plant's height and width at the first phase, both at once and written once (0.105.54: a scan's
    thousands of trees; `set_size_now` twice a tree read and wrote each tree four times over). The same rules:
    its age from its height along its species' growth, full grown at a height its species does not reach, its
    width kept in proportion. A height or width that is None or 0 is left to its species."""
    from . import plantlife

    now = _size_now(project, el, None, kept)
    if now is None:
        raise ValueError("This plant has no species or no phase date to work its size out from")
    prep, over = now["_prep"], own_values(el)
    for k in ("PlantedAge", "MatureHeight", "MatureSpread"):
        over.pop(k, None)
    v = {**prep["v"]}
    kind_age = prep.get("kind_age", v["PlantedAge"])
    t = ifcopenshell.util.element.get_type(el)
    mature = (kept if kept is not None else {}).setdefault("mature", {})
    tid = t.id() if t is not None else 0
    if tid not in mature:
        mature[tid] = (plantlife.value(project, t, "MatureHeight")[0], plantlife.value(project, t, "MatureSpread")[0])
    v["MatureHeight"] = mature[tid][0]
    g = 1.0  # (an existing plant with no age of its own is full grown)
    if height:
        age = plantlife.age_for_height(v, kind_age, float(height))
        if age is None:
            over["MatureHeight"] = float(height)
        else:
            over["PlantedAge"] = round(age, 3)
            g = plantlife.growth(over["PlantedAge"], kind_age, v["MatureAge"])
    values = {}
    if width:
        pw = float(v["PlantedWidth"])
        if g > 1e-6:
            over["MatureSpread"] = max(pw + (float(width) - pw) / g, 0.01)
        else:
            values["PlantedWidth"] = float(width)
    values[OWN] = json.dumps(over, sort_keys=True) if over else None
    project._set_pset(el, "Ridge_Plant", values)


def set_plant_value(project, el, key, value, lib=None) -> None:
    """One plant's own planted size or date; empty (or 0) takes its species' again."""
    from . import plantlife, plants

    if key in ("HeightNow", "WidthNow"):
        set_size_now(project, el, key, value)
        return

    if key == "PlantedSize":
        size = str(value or "")
        if not size:
            project._set_pset(el, "Ridge_Plant", {"PlantedSize": None, "PlantedHeight": None, "PlantedWidth": None})
            return
        t = ifcopenshell.util.element.get_type(el)
        wh = lib.planted_size(plants.plant_type(t), size) if lib is not None else None
        if wh is None:
            raise ValueError(f"The office library has no {size} for a {plants.plant_type(t).lower()}")
        ft = plantlife._ft(project)
        project._set_pset(el, "Ridge_Plant", {"PlantedSize": size, "PlantedWidth": wh[0] * ft,
                                              "PlantedHeight": wh[1] * ft})  # fmt: skip
        return
    if key == "PlantedDate":
        project._set_pset(el, "Ridge_Plant", {"PlantedDate": parse_date(value) or None})
        return
    if key == plantlife.HABIT:  # (0.81.0) its own leaf dates: none for an evergreen
        t = ifcopenshell.util.element.get_type(el)
        if value in (None, ""):  # (×: its species' leaf dates again)
            for k in plantlife.LEAF_DATES:
                set_plant_value(project, el, k, "", lib)
            return
        for k, v in plantlife.habit_dates(value, plants.plant_type(t), project).items():
            set_plant_value(project, el, k, v, lib)
        return
    if key not in PLANT_KEYS and key != "PlantedSize" and key in plantlife.KEYS:  # any other of its species' values
        over = own_values(el)
        number = key not in plantlife.DATES and key not in plantlife.TEXTS
        empty = value in (None, "") or (number and float(value) == 0)
        if empty:
            over.pop(key, None)
        elif key in plantlife.DATES:
            over[key] = plantlife.parse_mmdd(value)
        elif key in plantlife.TEXTS:
            over[key] = plantlife.parse_colour(value)
        else:
            over[key] = float(value)
        project._set_pset(el, "Ridge_Plant", {OWN: json.dumps(over, sort_keys=True) if over else None})
        return
    if key in ("PlantedHeight", "PlantedWidth"):
        x = None if value in (None, "") or float(value) == 0 else float(value)
        if x is not None and x < 0:
            raise ValueError("A size can't be below 0")
        project._set_pset(el, "Ridge_Plant", {key: x, "PlantedSize": None})
        return
    raise KeyError(key)
