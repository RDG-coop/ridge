"""The Ridge panel, described once for both apps.

Ridge for QGIS and Ridge for Blender draw the same panel from this description: the
same sections in the same order, the same rows, labels, tips and status texts. Each
app supplies a widget for each row id; rows named "slot:..." are filled with
app-specific controls (or left out). Lists use one shared shape: a list of items
(time, name, on/off) with add / move up / move down / remove, and the selected item's
options below, described by FIELDS.

Change the panel here and both apps follow.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from ..naming import NAME_LENGTH, Names  # layer names are shared with both apps' layer trees
from ..objectkinds import object_kinds
from ..pset_cache import cached_pset
from .layout import (  # noqa: F401 (the layout: sections, tabs, menu, keys; every name, as panel.X)
    ALL_SECTIONS_KEY,
    ANALYSIS_SWITCHES,
    BAR_LEFT,
    BAR_RIGHT,
    BY_STATE,
    CARET_HOLDS_OPTIONS,
    CONTEXT_MENU,
    EMPTY_STATE,
    EVERY_STATE,
    EXPORT_CARETS,
    FIELD_ICONS,
    GENERAL_CARETS,
    HEADER_CHECKS,
    HUD_KEY,
    IMPORT_CARETS,
    KEYS_CHANGED_IN,
    LIB_OF,
    LIBRARY,
    MENU,
    MENU_TOP,
    REDO_KEY,
    REFRESH_KEY,
    SEARCH_LISTS,
    SECTION_KEYS,
    SECTIONS,
    SECTIONS_KEY,
    SHOW_SWITCHES,
    STATE_SCOPE,
    STATE_TOOLS,
    SWITCH_OFF_AT_FIRST,
    TAB_SECTIONS,
    TAB_TIPS,
    TABS,
    TABS_KEY,
    TOOLBAR,
    TOOLBAR_LEFT,
    TOOLBAR_RIGHT,
    TOP_ROWS,
    TOP_TITLE,
    UNDO_KEY,
    Section,
    _in_tab_order,
    menu_label,
    menu_outline,
    section,
    sections_for,
    state_base_choices,
    tab_of,
    tab_sections,
    top_title,
    units_line,
)
from .texts import LABELS, PLANT_STATUS_TIP, TIPS  # noqa: F401 (the words)


def ago(t) -> str:
    """'3 min ago' style text for a timestamp (empty if unknown)."""
    if not t:
        return ""
    d = max(0, time.time() - t)
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        h = int(d // 3600)
        return f"{h} hour{'s' if h > 1 else ''} ago"
    return time.strftime("%b %d, %H:%M", time.localtime(t))


def status(saving=False, pending: dict | None = None, dirty=False, last_saved=None) -> tuple[str, str]:
    """(kind, text) for the IFC status line: kind is "busy", "warning", "dirty" or "ok"."""
    if saving:
        return "busy", "Saving IFC in the background…"
    pending = {k: v for k, v in (pending or {}).items() if v}
    if pending:
        return "warning", "Edits not refreshed: " + ", ".join(f"{v} {k}" for k, v in pending.items())
    if dirty:
        return "dirty", "IFC has unsaved changes"
    when = ago(last_saved)
    return "ok", "IFC saved" + (f" {when}" if when else "")


@dataclass
class StatusLine:
    """The one status line under the project name (RDG request 0.8.5): the most important thing
    now, in a few words; clicking it shows `details` and any `actions` to choose from."""

    kind: str  # "ok", "dirty", "warning", "error", "busy"
    text: str
    details: list = field(default_factory=list)  # lines shown when the line is clicked
    actions: list = field(default_factory=list)  # [(action id, label, tip)] ("recover", "discard")
    section: str = ""  # (0.91.0) the section where what needs attention is ("team", "general"), or ""


def status_line(
    saving=False,
    pending: dict | None = None,
    dirty=False,
    last_saved=None,
    last_result: tuple | None = None,
    recovery: dict | None = None,
    team: dict | None = None,
) -> StatusLine:
    """What the status line says, for both apps. In order of importance: unsaved work waiting to
    be recovered, a save in progress, the last task's error, edits not refreshed, unsaved changes,
    then when the IFC was saved. last_result: (kind, message, when) of the last task."""
    kind, text = status(saving, pending, dirty, last_saved)
    details = [text]
    result_kind, result_msg, result_when = last_result or (None, "", None)
    if result_msg:
        details.append(result_line(result_kind, result_msg, result_when))
    if recovery:
        lead = recovery.get("title") or "Ridge closed without saving this project"
        actions = [("recover", "Recover", "Bring back the work up to the last Refresh (not saved until you Save)")]
        if not recovery.get("safe", True):
            actions = []
        actions.append(("discard", "Discard", "Delete the unsaved work for good"))
        return StatusLine("warning", lead, [recovery.get("text", lead), *details], actions, section="general")
    if kind == "busy":
        return StatusLine(kind, text, details)
    if team and team.get("kind") == "warning":  # (0.21: read-only, their save, Drive's copy)
        lines = [*team.get("details", []), *details]
        return StatusLine("warning", team["text"], lines, list(team.get("actions", [])), section="team")
    if team:
        details += list(team.get("details", []))
    if result_kind == "ERROR" and (not last_saved or (result_when or 0) >= last_saved):
        return StatusLine("error", result_msg.split("\n")[0], details)
    return StatusLine(kind, text, details)


def attention_tab(line: StatusLine | None) -> str:
    """The tab whose name is bold while the top says Needs attention (0.91.0, Fen 261217: "If the 'needs attention'
    warning is up at the top, can the text of the tab that the attention is needed under be bold?"), or ""."""
    if line is None or bar_status(line) != "Needs attention" or not line.section:
        return ""
    try:
        return tab_of(line.section)
    except StopIteration:
        return ""


def popup_tabs(app) -> list:
    """The pop-up menu (0.91.0, Fen 261217): [(tab key, its name, [(section key, its title)])], each tab's top-level
    sections as this app draws them."""
    return [(k, label, [(x.key, x.title) for x in tab_sections(k, app)]) for k, label in TABS]


@dataclass
class Found:
    """One thing the panel's search found (0.91.0)."""

    section: str  # the section it is in
    row: str  # the row (a setting), or "" for the section itself
    text: str  # its name
    where: str  # "Geo › Terrain › Terrain Precision"
    tip: str = ""


def _row_label(row) -> str:
    key = row.split(":", 1)[-1]
    return str(LABELS.get(key) or LABELS.get(row) or "")


# rows only one app draws (0.91.0): Show IFC outline is the Buildings layer's outline in QGIS; Blender draws none
ROW_APPS = {"structure_outline": ("qgis",), "terrain_texture": ("blender",)}


# what a row holds that has its own name, for the search: (a key of LABELS and TIPS, or a Field)
def _inside(row) -> list:
    if row == "terrain_precision":
        keys = ["terrain_mode", "graded_ground", "graded_tolerance", "graded_band", "graded_longest", "zone_property",
                "zone_area", "lidar_cloud", "show_boundaries", "preset_choose", "perf_test"]  # fmt: skip
        return keys + list(precision_fields("property"))
    return []


def search(query: str, app: str, most: int = 20) -> list[Found]:
    """The panel's search (0.91.0, Fen 261217: "a search bar in the top most panel ... that could search for features
    and bring up a list below if found, and then clicking the items brings you to it"): sections and their settings
    whose name, or failing that whose hover text or the section's sentence, has every word typed. Names first."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    tabs = dict(TABS)
    titles = {x.key: x.title for x in SECTIONS}
    named, described = [], []

    def where(sec) -> str:
        path, s = [sec.title], sec
        while s.parent:
            s = next(x for x in SECTIONS if x.key == s.parent)
            path.insert(0, s.title)
        return " › ".join([tabs[tab_of(sec.key)], *path])

    def has(text) -> bool:
        t = text.lower()
        return all(w in t for w in words)

    for sec in SECTIONS:
        if app not in sec.apps:
            continue
        w = where(sec)
        if has(sec.title):
            named.append(Found(sec.key, "", sec.title, w, sec.hint))
        elif has(sec.hint):
            described.append(Found(sec.key, "", sec.title, w, sec.hint))
        for row in sec.rows:
            label = _row_label(row)
            if not label or label == titles.get(sec.key) or app not in ROW_APPS.get(row, (app,)):
                continue
            tip = str(TIPS.get(row.split(":", 1)[-1]) or "")
            if has(label):
                named.append(Found(sec.key, row, label, w, tip))
            elif tip and has(tip):
                described.append(Found(sec.key, row, label, w, tip))
            for item in _inside(row):
                if isinstance(item, Field):
                    lab, tp = item.label, item.tip
                else:
                    lab, tp = str(LABELS.get(item) or ""), str(TIPS.get(item) or "")
                if not lab:
                    continue
                at = f"{w} › {label}" if label else w
                if has(lab):
                    named.append(Found(sec.key, row, lab, at, tp))
                elif tp and has(tp):
                    described.append(Found(sec.key, row, lab, at, tp))
    return (named + described)[:most]


PLANTS_WAIT = "Changed: Refresh to redraw the plants (Update as you change them is off)"

# a plant whose Complex model was taken in another Blender file (the IFC keeps only the Simple one)
# (0.105.21, Fen 261222: "the visualization settings should all be under the specific species under trees. And then
# the forest should just have a list when you add the species and enter the percentage")
FOREST_LOOK = "Its plants are drawn as the species of its mix: give each species its look in its own row"
COMPLEX_MISSING = "Its Complex model isn't in this Blender file: shown Simple (Use selected to take it again)"

BAR_STATUS = {"ok": "Saved", "dirty": "Not saved", "warning": "Refresh needed", "error": "Error",
              "busy": "Saving…"}  # fmt: skip


def bar_status(line: StatusLine | None) -> str:
    """The top bar's few words on the IFC (Fen 261130: "saved status minor text" after the icons);
    the whole line is its hover text and General's info icon."""
    if line is None:
        return ""
    if line.kind == "warning" and not line.text.startswith("Edits not refreshed"):
        return "Needs attention"
    return BAR_STATUS.get(line.kind, "")


def threshold_units(project) -> list[tuple[str, str, float]]:
    """[(key, label, size in project units)] for the Smallest change shown units dropdown
    (inches first in a feet project: the default is 1 inch)."""
    if project.length_unit.is_metric:
        m = project.length_unit.metres
        return [("cm", "cm", 0.01 / m), ("m", "m", 1.0 / m)]
    return [("in", "inches", 1.0 / 12.0), ("ft", "feet", 1.0)]


def earthworks_table(project, sid) -> dict:
    """Cut and fill of each grading source in sid, as a table with a Total row (RDG request
    0.8.5): {"header": (...), "rows": [(name, cut, fill, net)], "total": (...)}; texts, in yd³
    in a feet project (m³ in a metric one). Empty rows when nothing is graded."""
    from .. import earthworks

    p = project
    imperial = not p.length_unit.is_metric
    unit = "yd³" if imperial else "m³"
    conv = (lambda v: earthworks.cubic_yards(v, p)) if imperial else (lambda v: v * p.length_unit.metres**3)
    rows, tc, tf = [], 0.0, 0.0
    for r in earthworks.summary(p, sid):
        c, f = conv(r["cut"]), conv(r["fill"])
        tc, tf = tc + c, tf + f
        rows.append((r["name"], f"{c:,.0f}", f"{f:,.0f}", f"{f - c:+,.0f}"))
    return {
        "header": ("Source", f"Cut {unit}", f"Fill {unit}", f"Net {unit}"),
        "rows": rows,
        "total": ("Total", f"{tc:,.0f}", f"{tf:,.0f}", f"{tf - tc:+,.0f}"),
    }


# 0.59.0: the lists whose selected item can be put into edit mode by the toolbar's Edit button (after the other
# icons), where the app has something of it to edit (QGIS: a layer's feature; Blender: an object)
# 0.105.53 (Fen 261224: "howabout just an 'edit' icon next to the trash on the right side above each list, and
# when you click that, it edits the feature you have selected?"): hardscape, clearings, buildings and planting
# areas too. What is edited for an item that is worked out from another (a paving that follows an Alignment) is
# said once, by `HostSession.edit_target`.
EDIT_LISTS = (
    "operations",
    "sections",
    "spots",
    "work_areas",
    "hardscape",
    "clearing",
    "buildings",
    "planting_areas",
    "cloud_hidden",
)  # fmt: skip (0.105.56: a point cloud's hidden area, reshaped)

# What each list's toolbar has (RDG request 0.8.5: one toolbar for every list, attached to it:
# + and Open at the left, then ▲ ▼, the bin at the right). "open" is the list's file picker
# (None: the list has none in that app); the tips are the hover texts.
LIST_TOOLS = {
    "habitat": {"add": None, "open": None},  # 0.47: its rows are worked out
    "draw_order": {"add": None, "open": None},  # 0.105.48: Ridge's own kinds, moved only
    "spots": {"add": "Add a spot elevation: a point you click, or on the vertex or station selected", "open": None},
    "dimensions": {
        "add": "Add a dimension: click its first point, its second, then where its line goes",
        "open": None,
    },  # fmt: skip
    "leaders": {"add": "Add a leader: click what it points at, then where its text goes", "open": None},
    "phases": {"add": "Add a phase (it starts from the ending terrain of the phase before it)", "open": None},
    "states": {"add": "Add an iteration: a copy of the iteration ticked, to try changes in", "open": None},
    "operations": {"add": "Add a terrain operation: a TIN, an Area or an Alignment", "open": None},
    "stations": {"add": "Add a station: by typing its number or vertex, or by clicking on the line", "open": None},
    "point_clouds": {
        "add": "Add a point cloud layer that is already open (QGIS) as a survey",
        "open": "Add a point cloud file (.laz, .las, .copc.laz) as a survey",
    },
    "analyses": {"add": "Add a cut and fill analysis by elevation…", "open": None},
    "sections": {"add": "Add a section line", "open": None},
    "work_areas": {"add": "Add a work area: from what is selected, drawn, or the property boundary", "open": None},
    "plans": {"add": "Add a plan: drawn, from the work area, or from what is selected", "open": None},
    "textures": {"add": None, "open": None},  # 0.95.0: Ridge's catalogue
    "vehicles": {"add": "Add a vehicle (a copy of the passenger car, to change)", "open": None},  # 0.105.29
    "ponds": {"add": "Add a pond: drawn round it, or from what is selected", "open": None},  # 0.95.0
    "wind_studies": {"add": "Add a study: summer, winter or the whole year", "open": None},  # 0.103.0
    "seasons": {"add": "Add a pile area for the cleared snow: drawn, or from what is selected", "open": None},
    "materials": {"add": "Add a material: a copy of the one selected, to change its look", "open": None},
    "soils": {"add": "Add a test pit (it starts as the soil survey's horizons there)", "open": None},
    "clearing": {"add": "Add a clearing over the selected outline (a closed curve or polygon)", "open": None},
    "assemblies": {"add": "Add an assembly: a new one, or Ridge's starter set", "open": None},
    "hardscape": {
        "add": "Add hardscape: a Linear or an Area, following a Linear or Area of the grading, "
        "or the selected line or polygon",
        "open": None,
    },
    # (0.105.21, Fen 261222: "there is no plus sign to add a species")
    "plant_species": {
        "add": "Add a species with no plants yet, of the picked row's type: give it its look below, "
        "then add it to a Forest's mix",
        "open": None,
    },  # fmt: skip
    "plants": {
        "add": "Add a plant: its name and type, then place its plants",
        "open": "Import from LandFX: a Processed Template (.csv, .xls), a folder of its four exports, or a planting "
        "plan (.dwg, or .dxf with nothing to install)",
    },
    "hardscape_stations": {"add": "Add a station: its width and height can change from there", "open": None},
    "inside_list": {"add": "Add a spot or draw a break line inside the Area", "open": None},
    "sides_list": {
        "add": "Add a spot or draw a break line on its sides, between its base edge and its daylight line",
        "open": None,
    },
    "area_mix": {"add": "Add a plant to the mix (its weight in its options)", "open": None},
    "forest_mix": {"add": "Add a species to the Forest's mix (its share in its options)", "open": None},
    "slope_breaks": {"add": "Add a slope class (its break and color in its options)", "open": None},
    "planting_areas": {
        "add": "Add a Planting Area: grass, groundcover or a mix, over the selected polygon (QGIS) or closed "
        "curve (Blender)",
        "open": None,
    },
    "objects": {"add": "Add entourage or an object", "open": None},
    "context": {
        "add": "Add the layer selected in the Layers panel as context",
        "open": "Add a GIS file (.shp, .gpkg, .geojson …) as context",
    },
    "cad": {
        "add": None,
        "open": "Link a CAD drawing (.dwg), read only: shown as context, read again whenever it changes",
    },
    "cad_layers": {"add": None, "open": None},
    # (0.105.56: a point cloud's hidden areas; its + draws one, or takes the polygon selected)
    "cloud_hidden": {
        "add": "Hide an area of this point cloud: draw its outline, or use the polygon selected",
        "open": None,
    },  # fmt: skip
    "conflicts": {"add": None, "open": None},
    # 0.33 (Fen 261206): Structures' + makes an empty building in the IFC, drawn into with Bonsai's tools
    "buildings": {
        "add": "New building: an empty building in the IFC (with a ground storey), to draw walls and "
        "roofs into, or to add selected ones to",
        "open": None,
    },
}


def result_line(kind: str, message: str, when: float | None = None) -> str:
    stamp = time.strftime("%H:%M", time.localtime(when or time.time()))
    return f"{stamp}  {message}"


def phase_label(project, pid) -> str:
    from .. import phases, regrade

    name = phases.phase(project, pid)["name"]
    return name + ("  (out of date)" if pid in regrade.stale(project) else "")


def start_choices(project, pid) -> list[tuple[str, str]]:
    """[(value, label)] for a phase's Starting terrain (Fen 0.9.0): the DEM, then each earlier
    phase's starting and ending terrain."""
    from .. import phases

    out = [(phases.SURVEY, LABELS["start_dem"])]
    for p in phases.phases(project):
        if p["id"] == pid:
            break
        out.append((phases.STARTING + p["id"], Names.phase_starting(p["name"])))
        out.append((p["id"], Names.phase_ending(p["name"])))
    return out


def refresh_message(project, report, current_sid, upstream=None) -> str:
    """Plain words for a Refresh (or Update) result: which phases were rebuilt."""
    from .. import phases, states

    names = {x["id"]: x["name"] for x in states.states(project)}
    written = {k: v for k, v in report.get("terrain", {}).items() if v.get("written") or v.get("removed")}
    cur = phases.phase_of_state(project, current_sid)
    done_phases = []
    for sid in report.get("terrain", {}):
        pid = phases.phase_of_state(project, sid)
        if pid not in done_phases:
            done_phases.append(pid)
    lead = ""
    if upstream == "later" and len(done_phases) > 1:
        later = [phases.phase(project, p)["name"] for p in done_phases if p != cur]
        lead = f"Refreshed {phases.phase(project, cur)['name']}, then {', '.join(later)}. "
    elif upstream and len(done_phases) > 1:
        earlier = [phases.phase(project, p)["name"] for p in done_phases if p != cur]
        lead = f"Updated {', '.join(earlier)}, then refreshed {phases.phase(project, cur)['name']}. "
    if not written:
        return lead + "Terrain unchanged." if lead else "Refreshed: terrain unchanged"
    parts = [f"{names.get(k, k)}: {v.get('written', 0)} tiles written" for k, v in written.items()]
    return (lead or "Refreshed: ") + ", ".join(parts)


def stale_text(project, pid) -> str:
    from .. import phases, regrade

    stale = regrade.stale(project)
    if pid in stale:
        return "This phase is out of date: Refresh, or Update to rebuild its starting terrain first."
    later = [phases.phase(project, q)["name"] for q in stale if q in phases.later_phases(project, pid)]
    if later:
        verb = "needs" if len(later) == 1 else "need"
        return (
            f"This phase is up to date. {', '.join(later)} (built on it) {verb} a Refresh: "
            "Update › Refresh this and all later phases."
        )
    return ""


# ---------- lists ----------


TREE_INDENT = "    "  # one level of a tree row, as text
CARETS = {"open": "▾ ", "closed": "▸ ", "": ""}
TREE_LISTS = ("plants", "plant_species")  # lists drawn as a tree (level, caret; 0.83.0: Lib › Plants too)
LEVEL_ICONS = ("OUTLINER_COLLECTION", "OUTLINER_OB_CURVES", "DOT")  # Blender: type, species, plant
LEVEL_COLOURS = ("#1f2933", "#2f6f3e", "#6b7280")  # type, species, plant (QGIS; Blender: icon and dimming)
OWN_COLOUR = "#1e9e3e"  # 0.83.0 (Fen 261217): a plant's own values and an edited plant, green (Blender: a green mark)
# A list whose selected item's options sit under a caret of their own, named by this label
# (0.25, Fen 261204: "Could the plant options under the main list also be under a caret?").
OPTIONS_CARETS = {"plants": "plant_options"}


@dataclass
class Item:
    """One row of a list: [info] [prefix + name] [eye] [check].

    The eye shows or hides the item (its layers / objects); the check says whether it runs
    (operations only). Both apps draw the same two toggles (RDG request 0.6.7)."""

    id: str  # GlobalId (or layer name for context)
    name: str
    on: bool | None = None  # runs: checkbox (None: none)
    info: str = ""  # left column (time, date ...)
    kind: str = ""
    error: str = ""
    shown: bool | None = None  # visible: eye (None: none); filled in by each app
    prefix: str = ""  # shown before the name, not part of it
    renamable: bool = False  # double-click to rename
    tag: str = ""  # a short id (A1, L1, T1) in its own column between the info and the name (operations)
    note: str = ""  # its own column after the name, where a list has one (NOTE_HEADERS: a plant's Status)
    note_tip: str = ""  # the note's hover text
    # a tree in a flat list (the plants: Type ▸ Species ▸ Plant, 0.24.1): how deep the row is, and
    # its caret ("open", "closed", or "" for a row with nothing under it). Only the caret opens or
    # closes a row; clicking its name selects it (Fen 261204: "the arrows feel janky").
    level: int = 0
    caret: str = ""
    # 0.31 (Fen 261205: "icons (edit, delete, save local, save office)"): icons at the end of the row, each
    # an action of the list's provider on this row: ((action, icon, tip), ...); each app draws its own icon
    actions: tuple = ()
    suffix: str = ""  # shown after the name, not part of it (0.33: an assembly's layers in parentheses)
    own: bool = False  # 0.83.0 (Fen 261217): a plant with values of its own: its name drawn green

    @property
    def label(self) -> str:
        """The row as plain text (QGIS draws this; Blender draws level and caret itself)."""
        return TREE_INDENT * self.level + CARETS.get(self.caret, "") + self.prefix + self.name + self.suffix


def operation_items(project, sid) -> list[Item]:
    """Terrain operations in run order: each with its kind (drawn as an icon: KIND_ICONS) and its
    short id (RDG request 0.8.6: an ID column between Time and Name)."""
    from .. import grading, operations, wallop

    out = []
    for el in operations.operations(project, sid):
        inf = operations.info(project, el)
        secs = inf.get("seconds")
        out.append(
            Item(
                el.GlobalId,
                el.Name or "",
                operations.enabled(project, el, sid),
                "" if secs is None else (f"{secs * 1000:.0f} ms" if secs < 1 else f"{secs:.1f} s"),
                "Wall" if wallop.is_wall(el) else operations.kind(el),  # (0.48: its own kind, Fen 261211)
                inf.get("error") or "",
                renamable=True,
                tag=grading.tag_of(el),
            )
        )
    return out


def ordered(project, key, items) -> list[Item]:
    """items in the order the person put this list in (ridge_core.listorder)."""
    from ..listorder import ListOrder

    return ListOrder(project, key).apply(items)


def point_cloud_items(project, sid) -> list[Item]:
    from .. import pointclouds

    return ordered(
        project,
        "point_clouds",
        [
            Item(sv["GlobalId"], sv.get("Name") or "", None, sv.get("Date") or "undated", "pointcloud")
            for sv in pointclouds.surveys(project, sid)
            if sv["Kind"] != "DEM"
        ],
    )


def context_names(project) -> list[str]:
    """Context layer names, in import order (from Ridge_Source; the GIS readers aren't needed).
    RDG report (0.6.6): the lists were empty: this read a property set nothing writes."""

    names = []
    for el in project.model.by_type("IfcAnnotation"):
        p = cached_pset(el, "Ridge_Source")
        if p and p.get("Layer") and p["Layer"] not in names:
            names.append(p["Layer"])
    return names


def context_items(project) -> list[Item]:
    return ordered(project, "context", [Item(n, n, None, "", "context") for n in context_names(project)])


def object_items(project, sid) -> list[Item]:
    from .. import objects, states

    out = []
    for el in objects.mesh_elements(project):
        if not states.visible(project, el, sid):
            continue
        out.append(Item(el.GlobalId, el.Name or objects.label_of(el), None, objects.label_of(el), "object"))
    return ordered(project, "objects", out)


# The lists' column headers, the same in both apps (RDG request 0.6.7: headers like QGIS's own
# lists). The first column says what its info is for each list.
LIST_HEADERS = {
    "habitat": "Area",  # 0.47
    "linked_layers": "Elements",  # 0.46: a linked model's layers
    "spots": "Elevation",  # 0.45
    "dimensions": "Distance",  # 0.105.36
    "leaders": "",
    "phases": "Date",  # 0.45
    "states": "",  # 0.45
    "buildings": "Built – Demolished",  # 0.32: the phase that demolishes it, if any; 0.105.30: and builds it
    "plants": "Plants",
    "operations": "Time",
    "point_clouds": "Date",
    "objects": "Type",
    "context": "Features",
    "analyses": "Result",
    "sections": "Length",
    "work_areas": "Area",
    "plans": "Cut at",
    "textures": "Downloaded",
    "vehicles": "",
    "draw_order": "",  # 0.105.48
    "ponds": "Water at",  # 0.95.0: its level, once worked out
    "wind_studies": "Season",  # 0.103.0
    "seasons": "Shown",
    "materials": "From",
    "soils": "Area",
    "clearing": "Phase",
    "stations": "Station",
    "vertices": "Station",
    "hardscape": "Shape",
    "planting_areas": "Level",
    "hardscape_stations": "Changes",
    "inside_list": "Height",
    "sides_list": "Height",
    "area_mix": "Weight",  # a Planting Area's plants (Fen 261130)
    "forest_mix": "Share",  # (0.102.0)
    "slope_breaks": "",  # Slope Analysis's classes (Fen 261201): the name says it ("2–5%"), then its colour
    "cad": "Layers",  # linked drawings (0.19, Fen 261201): how many of their layers have something
    "cad_layers": "Has",  # a drawing's layers: lines, hatches, notes
    "cloud_hidden": "Area",  # (0.105.56) a point cloud's hidden areas: how large each is
    "conflicts": "With",  # whose save it met (0.21)
}
COLUMN_HEADERS = ("", "Name", "Show", "Run")  # info (from LIST_HEADERS), name, eye, check
TAG_HEADER = "ID"  # the short-id column, drawn between the info and the name
TAG_HEADERS = {
    "plants": "Type",
}  # (the plants' column is their Type: Tree, Shrub, Forb, Grass; 0.13, 0.21)


# Lists with a column after the name (Fen 261125: the plants' Status, "existing, new, killed, etc")
NOTE_HEADERS = {
    "buildings": "From",
    "plants": "Status",
    "area_mix": "Share",
    "forest_mix": "Drawn",
    "slope_breaks": "Color",
    "cad_layers": "Color",
}  # fmt: skip (0.33: an assembly's layers are after its name, in brackets)


def version_text() -> str:
    """Advanced's first line (Fen 261130: "list the current version of ridge on the top")."""
    from .. import __version__

    return f"Ridge {__version__}"


def operation_tools(project, guids) -> set:
    """Which buttons under the operations list the picked operations use (0.22, Fen 261203: "the rail
    preview and station labels buttons should only be visible when an operation that supports those
    is selected, like linear or area"): "rail_toggle" for an Area or an Alignment, "station_labels" for a
    Alignment."""
    from .. import grading, operations

    out = set()
    if project is None:
        return out
    for g in guids or ():
        try:
            k = operations.kind(project.model.by_guid(g))
        except (RuntimeError, TypeError):
            continue
        if k in (grading.AREA, grading.LINEAR):
            out.add("rail_toggle")
        if k == grading.LINEAR:
            out.add("station_labels")
    return out


def tag_header(key) -> str:
    return TAG_HEADERS.get(key, TAG_HEADER)


TAGGED_LISTS = (
    "operations",
    "stations",
    "vertices",
    "hardscape",
    "plants",
    "planting_areas",
)  # lists that have it (plants: its Type)

# Each kind's icon in the lists (RDG request 0.8.6: a small icon for TIN, Linear and Area), named
# once here as (QGIS theme icon, Blender icon). Kinds not listed have none.
KIND_ICONS = {
    # a retaining wall (its row under Hardscape, 0.39; the operation and the + menu, 0.48). 0.54 (Fen 261212): in
    # QGIS the Alignment's icon, not the Area's (a wall is drawn as a line); Blender's own wall icon stays
    "Wall": ("/mIconLineLayer.svg", "MOD_BUILD"),
    "TIN": ("/mIconMeshLayer.svg", "MOD_TRIANGULATE"),
    "Area": ("/mIconPolygonLayer.svg", "MESH_PLANE"),
    "Linear": ("/mIconLineLayer.svg", "IPO_LINEAR"),
    "Stairs": ("/mIconLineLayer.svg", "MOD_ARRAY"),  # 0.46: a stairs hardscape
    "balance": ("/mActionCalculateField.svg", "MOD_SMOOTH"),  # a Balance try (0.20.1)
}
KIND_NAMES = {
    "habitat_settings": "Settings",  # 0.47
    "patch": "Woodland patch",
    "pool": "Vernal pool",
    "dimension": "Dimension",  # 0.105.36
    "leader": "Leader",
    "spot_free": "Free point",  # 0.45: spot elevations
    "spot_vertex": "On a vertex",
    "spot_station": "On a station",
    "Wall": "Retaining wall",
    "TIN": "TIN",
    "Area": "Area",
    "Linear": "Alignment",  # (0.41: what a Linear is called; the kind stored in the IFC stays "Linear")
    "balance": "Balance try",
}  # the kind's name in hover text


# ---------- the filter row over every list (0.45, Fen 261210: "Directly above all lists ... on the left half of
# the row ... a type filter pulldown and on the right half of the row ... a search") ----------

ALL_KINDS = ""  # the type pulldown's first choice: every type


def kind_label(kind: str) -> str:
    """A kind of row as the type pulldown says it."""
    if kind in KIND_NAMES:
        return KIND_NAMES[kind]
    return (kind or "Other").replace("_", " ").strip().capitalize()


def filter_kinds(items) -> list[tuple[str, str]]:
    """The type pulldown's choices for these rows: All types, then each kind there is in them (in the order they
    first come), never one that isn't."""
    seen = []
    for it in items:
        k = getattr(it, "kind", "") or ""
        if k not in seen:
            seen.append(k)
    return [(ALL_KINDS, "All types")] + [(k, kind_label(k)) for k in seen]


def matches(it, kind: str = ALL_KINDS, text: str = "") -> bool:
    """Whether a row is shown with this type and search: its kind is the one chosen (or All types), and every
    word searched is somewhere in its name, id, info or note (case ignored)."""
    if kind and (getattr(it, "kind", "") or "") != kind:
        return False
    words = str(text or "").lower().split()
    if not words:
        return True
    hay = " ".join(str(getattr(it, a, "") or "") for a in ("name", "tag", "info", "note", "prefix")).lower()
    return all(w in hay for w in words)


# ---------- what every list does, in both apps (0.102.0, Fen 261220: "the default ... should be there in all lists,
# please check and amend the appropriate docs to update default list behavior"; ARCHITECTURE §9.4). Each app's tests
# check its lists against these.
LIST_STANDARD = (
    "A click on a row picks it: its options below, and it selected in the view and the layers",
    "Shift+click picks every row from the one picked to it; Ctrl+click (Cmd+click on a Mac) adds one row, or takes "
    "it out",
    "The bin removes every row picked, with one question for them all; the eye or the tick of a picked row acts on "
    "every row picked",
    "A list whose rows have an eye has an eye at its top too: everything in it hidden if anything shows, else all "
    "shown",
    "+ adds; the arrows move the picked row where the order matters; the search and the type pulldown sit over it",
)
ONE_AT_A_TIME = ("sections", "work_areas", "plans")  # (0.58.0) a row's dot is the one in use: one at a time
ONLY_ONE: tuple = ()  # lists where only one row can be picked (none, 0.102.0)


def picks_several(key) -> bool:
    """Can several rows of this list be picked at once (Shift, Ctrl/Cmd)? Every list's can (0.102.0)."""
    return key not in ONLY_ONE


def several_selected(n: int, eye=True, run=False, remove=True) -> str:
    """The line under a list with several rows selected: what acts on them all (both apps the same words)."""
    acts = [w for w, on in (("the eye", eye), ("Run", run), ("the bin", remove)) if on]
    what = " and ".join([", ".join(acts[:-1]), acts[-1]] if len(acts) > 1 else acts)
    return f"{n} selected" + (f": {what} act{'s' if len(acts) == 1 else ''} on all of them" if acts else "")


def headers(key) -> tuple:
    return (LIST_HEADERS.get(key, ""), *COLUMN_HEADERS[1:])


# ---------- options of the selected item ----------


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str  # "float", "bool", "int", "str", "choice" (a dropdown of `choices`); "button" (a full-width
    # button: its key the action, its label the text) and "note" (its value a line of text): no value kept
    tip: str = ""
    min: float = 0.0
    max: float = 1e6
    step: float = 0.1
    decimals: int = 2
    group: str = ""  # drawn inside a collapsed section with this title ("Advanced (TIN)")
    depends: str = ""  # shown only when this bool field is on, or "key=a|b": when that field is a or b
    choices: tuple = ()  # for "choice": ((value, label), ...) in the order shown
    unit: str = ""  # shown after the label (Fen 0.9.0: units on every input); "L" the project's length
    heading: str = ""  # a small heading drawn above this field, inside its group ("Rails")
    buttons: tuple = ()  # ((action id, label), ...) small buttons to the right of the field (New, Edit)
    beside: str = ""  # drawn on the same line as this other field's control, after it (Fen 261130)
    inherited: bool = False  # its value is the level above's (a plant's from its species): drawn grey, and
    # still editable; a value typed makes it this row's own (0.29, Fen 261205)
    own: bool = False  # 0.83.0 (Fen 261217): a value set for this one (a plant's own): drawn green, with its ×


# Units of the option fields (Fen, 0.9.0: "please always include units everywhere"): "L" is the
# project's length unit (ft or m); a field's own unit, when it has one, wins.
UNITS = {
    **dict.fromkeys(
        (
            "simplify_h",
            "simplify_v",
            "spacing",
            "wrap",
            "boundary_buffer",
            "offset",
            "snap_distance",
            "SideWidth",
            "TargetElevation",
            "Offset",
            "Elevation",
            "Elevation2",
            "Fillet",
            "Resample",
            "BaseEdgeFillet",
            "BaseEdgeResample",
            "TopOfSlopeFillet",
            "TopOfSlopeResample",
            "base_width",
            "interval",
            "band",
            "top",
            "MatureHeight",
            "MatureSpread",
            "PlantedHeight",
            "PlantedWidth",
        ),
        "L",
    ),  # fmt: skip
    "Slope": "%",
    "keep_angle": "°",
    "Direction": "° from north",
    "MatureAge": "yr",
    "PlantedAge": "yr",
}


def unit_text(project) -> str:
    """The project's length unit as shown after a label: ft or m."""
    return "m" if project is not None and project.length_unit.is_metric else "ft"


def with_unit(label: str, unit: str, length: str = "ft") -> str:
    """'Side width' and 'L' → 'Side width (ft)'."""
    u = length if unit == "L" else unit
    return f"{label} ({u})" if u else label


def field_unit(f, length: str = "ft") -> str:
    """A field's unit as shown ("ft", "%", ""): for a number drawn without its label, beside another field
    (0.42, Fen 261209: "0.5 (feet? Please add units everywhere a number is used)")."""
    u = f.unit or UNITS.get(f.key, "")
    return length if u == "L" else u


def field_label(f, length: str = "ft") -> str:
    """A field's label with its unit (both apps draw this). A checkbox named "Row: Box" (0.105.23) is in a row of
    checkboxes: the row's label is "Row"; its own name, beside its box, is `box_text`."""
    if f.type == "bool" and ": " in f.label:
        return f.label.split(": ", 1)[0]
    return with_unit(f.label, f.unit or UNITS.get(f.key, ""), length)


def box_text(f) -> str:
    """The name drawn beside a checkbox that shares its row with others ("Limits: Trees" -> "Trees"); "" otherwise."""
    return f.label.split(": ", 1)[1] if f.type == "bool" and ": " in f.label else ""


ADVANCED_TIN = "Advanced (TIN)"  # RDG request (0.6.7): everything but Simplify lines goes here
ADVANCED_TERRAIN = LABELS["terrain_advanced"]  # the DEM, zones and display settings


def depends_met(f, values: dict) -> bool:
    """Is field f shown, given the other fields' current values (Fen 261122: only the pertinent
    inputs)? depends "simplify": that bool is on; "Sides=fixed|elevation": that choice is one of
    those; conditions joined by "&" must all hold, alternatives split by ";" any one."""
    if not f.depends:
        return True

    def one(cond):
        key, eq, wanted = cond.partition("=")
        if key not in values:
            return True
        return bool(values[key]) if not eq else str(values[key]) in wanted.split("|")

    return any(all(one(c) for c in alt.split("&")) for alt in f.depends.split(";"))


def drawn_last(group: str) -> bool:
    """Advanced sections go at the very bottom of an item's options, below its buttons and its own
    list (Stations), in both apps (Fen 261123: "advanced should always be at the bottom")."""
    # (Fen 261202: "under Cut and Fill by Elevation, can you put the balance within box carrot at the bottom")
    return group.split(" (")[0] in ("Advanced", "Balance within box")


def grouped(fields) -> list:
    """[(group title, [(Field, value) ...])] in order, "" first (the fields always shown)."""
    out: dict = {"": []}
    for f, v in fields:
        out.setdefault(f.group, []).append((f, v))
    return [(g, fs) for g, fs in out.items() if fs or not g]


FIELDS = {
    "TIN": (
        # 0.80.0 (Fen 261216: "a feature for TINs which says that it snaps its boundary to a neighboring operations
        # with x threshold, maybe 5 feet by default"; "that should be a toggle option, defaulting to on")
        Field(
            "snap_boundary",
            "Snap boundary to neighbours",
            "bool",
            "Where the TIN's boundary comes within this distance of the limit of grading of an Area or Alignment "
            "above it in the list (graded before it), the boundary is moved onto that limit: no gap and no sliver "
            "between them",
        ),
        Field(
            "snap_distance",
            "Within",
            "float",
            "How near the limit of grading the boundary is snapped to it",
            0,
            1000,
            0.5,
            1,
            depends="snap_boundary",
            beside="snap_boundary",
        ),
        Field(
            "simplify",
            "Simplify lines",
            "bool",
            "Thin very dense lines (Douglas-Peucker) before building",
            group=ADVANCED_TIN,  # RDG request 0.8.5: everything under Advanced (TIN)
        ),
        Field(
            "simplify_h",
            "Horizontal tolerance",
            "float",
            "Simplified lines stay this close in plan",
            0,
            10,
            0.05,
            3,
            depends="simplify",
            group=ADVANCED_TIN,
        ),
        Field(
            "simplify_v",
            "Vertical tolerance",
            "float",
            "With Simplify lines: a point is dropped only if the line stays this close in height without it",
            0,
            10,
            0.05,
            3,
            depends="simplify",
            group=ADVANCED_TIN,
        ),
        Field(
            "keep_angle",
            "Keep corners sharper than",
            "float",
            "Corners turning more than this always stay",
            0,
            180,
            5,
            0,
            depends="simplify",
            group=ADVANCED_TIN,
        ),
        Field(
            "spacing",
            "Resample spacing",
            "float",
            "Points added along lines this far apart (0: the DEM cell size). "
            "Original vertices and corners are always kept.",
            0,
            100,
            0.5,
            group=ADVANCED_TIN,
        ),
        Field(
            "wrap",
            "Wrap gaps up to",
            "float",
            "With no boundary drawn, the TIN wraps tightly round its inputs, bridging gaps between "
            "neighboring lines up to this wide (wider bays and empty corners are left out). 0: the convex outline",
            0,
            100000,
            10,
            0,
            group=ADVANCED_TIN,
        ),
        Field(
            "boundary_buffer",
            "Buffer",
            "float",
            "Around the wrapped inputs, when no boundary is drawn",
            0,
            1000,
            1,
            1,
            group=ADVANCED_TIN,
        ),
        Field(
            "offset",
            "Vertical offset",
            "float",
            "Added to every elevation (to correct a datum difference)",
            -1000,
            1000,
            0.1,
            2,
            group=ADVANCED_TIN,
        ),
        Field(
            "flat_triangles",
            "Add points to flat triangles",
            "bool",
            "Minimize flat areas, as Civil 3D: a point in the middle of each edge of a triangle whose corners "
            "are all at one height, its height interpolated along the flat triangles to the ground beyond",
            group=ADVANCED_TIN,
        ),
        Field(
            "flat_edges",
            "Add points to flat edges",
            "bool",
            "Minimize flat areas, as Civil 3D: a point in the middle of a flat edge whose opposite points are "
            "both higher or both lower (a valley bottom or a ridge top)",
            group=ADVANCED_TIN,
        ),
    ),
}

ADVANCED_OPERATION = "Advanced"  # Fen 261122: Cross-section, Heights and Sides shown; the rest here
ADVANCED_GRADING = ADVANCED_OPERATION  # the rails' own fillet and resample: the same section, under "Rails"


def _grading_fields(kind):
    from ..grading import AREA_ANCHORS, AREA_RISES, AREA_ZMODES, CORNERS, LINEAR_ZMODES, MESHES, SIDES

    sides = (
        Field(
            "Sides",
            "Sides",
            "choice",
            "Where the sides stop. Daylight: where they meet the ground. Fixed width: "
            "at the side width. Target elevation: at that height. Target line: at a line you draw (Targets)",
            choices=SIDES,
        ),
        Field(
            "SideWidth",
            "Side width",
            "float",
            "How far the sides reach with Fixed width",
            0,
            1e4,
            0.5,
            2,
            depends="Sides=fixed",
        ),  # fmt: skip
        Field(
            "TargetElevation",
            "Target elevation",
            "float",
            "With Target elevation: the height the sides grade up or down to (true elevation)",
            -1e5,
            1e5,
            0.5,
            2,
            depends="Sides=elevation",
        ),
        Field(
            "TargetLine",
            "Target line",
            "choice",
            "With Target line: the line the sides grade to (drawn in the Targets layer / object; it shows by its id)",
            choices=(),
            depends="Sides=line",
        ),
        Field(
            "Mesh",
            "Mesh",
            "choice",
            "Sharp: the graded surface built on its rails (flat base, clean sides). "
            "Grid: the ground's own points given new heights, where the ground is a grid of them (Terrain "
            "Precision's Grid; as before 0.8.8); on any other ground it is built Sharp, and says so. Cut and fill "
            "are the same either way",
            choices=MESHES,
            group=ADVANCED_OPERATION,
        ),
        Field(
            "Corners",
            "Corners",
            "choice",
            "Outside corners of the sides. Round: the slope goes round the corner as a cone (the daylight line "
            "is an arc there). Mitred: the two side slopes meet in a sharp crease (the daylight line keeps the "
            "corner). Mitred needs Mesh: Sharp; a Grid is always round",
            choices=CORNERS,
            group=ADVANCED_OPERATION,
            depends="Mesh=sharp",
        ),
    )
    common_end = (
        Field("Fillet", "Fillet radius", "float", "Round each corner of the armature to this radius (0: sharp)",
              0, 1e4, 0.5, 2, group=ADVANCED_OPERATION),
        Field("Resample", "Resample spacing", "float", "Add points along the armature so none is further apart than "
              "this (0: off); corners are always kept", 0, 1e4, 0.5, 2, group=ADVANCED_OPERATION),
        Field("BaseEdgeFillet", "Base edge: fillet radius", "float", "The base edge rail's own fillet: its corners "
              "rounded to this radius (0: none)", 0, 1e4, 0.5, 2, group=ADVANCED_GRADING, heading="Rails"),
        Field("BaseEdgeResample", "Base edge: resample spacing", "float", "The base edge rail's own resample: "
              "points no further apart than this (0: none)", 0, 1e4, 0.5, 2, group=ADVANCED_GRADING),
        Field("TopOfSlopeFillet", "Daylight line: fillet radius", "float", "The daylight line's own fillet (where "
              "the sides meet the ground: the top of a cut, the bottom of a fill; Civil 3D's name), to smooth it "
              "(0: none)", 0, 1e4, 0.5, 2, group=ADVANCED_GRADING),
        Field("TopOfSlopeResample", "Daylight line: resample spacing", "float", "The daylight line's own "
              "resample: points no further apart than this (0: the DEM cell)", 0, 1e4, 0.5, 2,
              group=ADVANCED_GRADING),
    )  # fmt: skip
    # (0.34, Fen 261207: made and changed in the Cross-sections list below, not New… and Edit… beside it)
    profile = Field("Profile", "Cross-section", "choice", "The cross-section: a base, pieces and cut and fill slopes "
                    "(Civil 3D: the assembly). Made and changed in Lib > Cross-sections (the pencil)", choices=(),
                    buttons=(("profile_edit", LABELS["profile_edit"]),))  # fmt: skip
    offset = Field("Offset", "Offset", "float", "With Project to terrain: added to the terrain's height "
                   "at each point (negative: below it); with Profile from the ground, at its start", -1e4, 1e4, 0.25,
                   2, depends="ZMode=project;ZMode=profile&StartFrom=ground")  # fmt: skip
    if kind == "Area":
        return (
            profile,
            Field("ZMode", "Heights", "choice", "Plane: the base at the elevation, with the slope below. Keep Z: the "
                  "outline's own heights. Project: the terrain's heights under its points, plus the offset",
                  choices=AREA_ZMODES),
            offset,
            # 0.59.0 (Fen 261213, the pickleball court: its downhill edge at 1044.5, 2% up from that edge)
            Field("AreaAnchor", "Elevation at", "choice", "Where the elevation is: at the Area's center, at a vertex "
                  "(V1, V2 … as its vertex labels), along an edge (from a vertex to the next: the edge is level and "
                  "the slope runs square to it), or through two vertices, each at its own elevation",
                  choices=AREA_ANCHORS, depends="ZMode=plane"),
            Field("AnchorVertex", "Vertex", "int", "The vertex the elevation is at (1 is V1); along an edge, the "
                  "edge from this vertex to the next", 1, 999, 1, 0,
                  depends="ZMode=plane&AreaAnchor=vertex|edge|points"),
            Field("Elevation", "Elevation", "float", "The base's height there (true elevation): at the center, the "
                  "vertex, along the edge, or at the first vertex", -1e5, 1e5, 0.5, 2, depends="ZMode=plane"),
            Field("AnchorVertex2", "Second vertex", "int", "The second vertex the plane passes through", 1, 999, 1,
                  0, depends="ZMode=plane&AreaAnchor=points"),
            Field("Elevation2", "Its elevation", "float", "The second vertex's height (true elevation)", -1e5, 1e5,
                  0.5, 2, depends="ZMode=plane&AreaAnchor=points"),
            Field("Slope", "Slope", "float", "The base's slope (0: level)", 0, 100, 0.5, 2,
                  depends="ZMode=plane&AreaAnchor=center|vertex|edge||None"),
            Field("AnchorRises", "Away from the edge", "choice", "Whether the base rises or falls away from the "
                  "edge, into the Area", choices=AREA_RISES, depends="ZMode=plane&AreaAnchor=edge"),
            Field("Direction", "Falls toward", "float", "The direction the base slopes down toward, "
                  "in degrees clockwise from north (-360 to 360; negative turns counter-clockwise)", -360, 360, 5, 0,
                  depends="ZMode=plane&AreaAnchor=center|vertex||None"),
            *sides,
            *common_end,
        )  # fmt: skip
    return (
        # A retaining wall's settings (0.45; shown for a wall only, by grading's options: `Role`, which the + menu
        # sets, is what makes an Alignment a wall; no "Use" pulldown since 0.54). 0.55 (Fen 261212): how its top
        # runs, a pulldown of its own above its thickness; each end under a heading of its own
        # 0.61.0 (Fen 261214, "Top of Wall" wherever the wall's top is meant): "Top" until then
        Field("WallTop", "Top of Wall", "choice", "Follows the grade: the wall's top follows the higher side's "
              "grade, tapering down with it at an end. Stepped: its top is level, stepping straight down by the step "
              "height once the ground behind has dropped a whole step (the ground itself never steps)",
              choices=WALL_TOPS),
        # 0.57.0 (Fen 261213: "just below the Top pulldown, there would be a 'Type' pulldown and the options would
        # shift depending on the type selected")
        Field("WallType", "Type", "choice", "To neighboring operations: the wall stands between the operations above "
              "and below it, its top and foot their grades. Freestanding: the wall needs no operation beside it; "
              "its top is set here, and behind and in front of it the ground runs out to the ground as it is",
              choices=WALL_TYPES),
        Field("WallThickness", "Wall thickness", "float", "The wall's thickness, centered on the line", 0.1, 20, 0.05,
              2, unit="L"),
        Field("WallCap", "Cap above the higher side", "float", "How far the wall stands above the higher side's "
              "grade", 0, 20, 0.1, 2, unit="L"),
        # 0.59.0 (Fen 261213: "Lets also add batter"): the face leans back
        Field("WallBatter", "Batter", "float", "The wall leans back into the ground it holds: its top this many feet "
              "back for each 100 up, its foot where it is drawn; the ground behind meets it at its top (0: upright)",
              0, 100, 0.5, 1, unit="%"),
        # 0.57.0 Foundation depth; 0.59.0 (Fen 261213: "change our term from foundation depth to embedment depth",
        # "from the lowest terrain point in front of the wall (the downhill side) to bottom of footing", "it would
        # have to be flat at all places, so it would either have to be stepped or totally flat at the bottom")
        Field("WallEmbedment", "Embedment depth", "float", "From the lowest ground in front of the wall (its "
              "Bottom of Wall) down to the bottom of its footing (or of the wall, with no footing)", 0, 50, 0.25, 2,
              unit="L", heading="Below ground"),
        Field("WallBottom", "Bottom", "choice", "The bottom is level. Stepped: level runs, stepping down by the step "
              "height where the ground in front drops. Flat: one level for the whole wall", choices=WALL_BOTTOMS),
        Field("WallBottomStep", "Bottom step height", "float", "How far the bottom steps down at a time", 0.1, 20,
              0.25, 2, unit="L", depends="WallBottom=stepped||None"),
        Field("WallFootingDepth", "Footing depth", "float", "The footing's thickness: the wall stands on it (0: no "
              "footing)", 0, 20, 0.25, 2, unit="L"),
        Field("WallToe", "Toe width (front)", "float", "How far the footing reaches past the face, in front", 0, 50,
              0.25, 2, unit="L"),
        Field("WallHeel", "Heel width (back)", "float", "How far the footing reaches past the back, behind", 0, 50,
              0.25, 2, unit="L"),
        # 0.54 (Fen 261212: "an option to offset the top of the retaining wall up or down from its default height
        # ... for the whole wall", "and the same below for the bottom")
        # 0.56.4 (Fen 261213): Grades above and below, Fixed (the offsets) or Relative (a slope from each side's
        # base to the wall): its own heading, just above Start
        Field("WallRetains", "Retains", "choice", "The side it holds the ground up on (looking along the line from "
              "its start). Automatic: the side where the ground is higher, along the whole wall",
              choices=WALL_RETAINS, heading="Freestanding", depends="WallType=free"),
        Field("WallFreeTop", "Top of Wall height", "choice", "Follows the ground behind, plus a height: the top "
              "that far above the ground just behind it. At the heights drawn: the line's own heights. Even from its "
              "start to its end: a straight slope between the two tops typed. Wherever a station sets a top, that "
              "wins",
              choices=WALL_FREE_TOPS, depends="WallType=free"),
        Field("WallHeight", "Height above the ground behind", "float", "The wall's top this far above the ground "
              "just behind it (5: a 5' wall on flat ground, filled behind to its cap)", -50, 50, 0.5, 2, unit="L",
              depends="WallType=free&WallFreeTop=ground||None"),
        Field("WallTopStartZ", "Top of Wall at its start", "float", "The wall's top at its start (true elevation; "
              "0: the ground behind there plus the height)", -1e5, 1e5, 0.5, 2, unit="L",
              depends="WallType=free&WallFreeTop=even"),
        Field("WallTopEndZ", "Top of Wall at its end", "float", "The wall's top at its end (true elevation; 0: the "
              "ground behind there plus the height)", -1e5, 1e5, 0.5, 2, unit="L",
              depends="WallType=free&WallFreeTop=even"),
        Field("WallGrades", "Type", "choice", "How the wall's top and foot are set from the operations above and "
              "below it. Fixed: at their grades, moved up or down by the offsets. Relative: from the upper "
              "operation's base the ground runs down to the wall at a slope, and that is the top; from the lower's "
              "it runs up at a slope, and that is the foot", choices=WALL_GRADES, heading="Grades above and below",
              depends="WallType=neighbors||None"),
        Field("WallTopOffset", "Top of Wall offset", "float", "The wall's top and the ground behind it, up (+) or "
              "down (-) from the higher side's grade, along the whole wall (a station's own top still sets it there)",
              -50, 50, 0.1, 2, unit="L",
              depends="WallType=free&WallFreeTop=drawn|even;WallType=neighbors||None&WallGrades=fixed||None"),
        Field("WallFootOffset", "Bottom of Wall offset", "float", "The wall's foot and the ground in front of it, up "
              "(+) or down (-) from the lower side's grade, along the whole wall (a station's own foot still sets it "
              "there; Freestanding: from the ground in front)", -50, 50, 0.1, 2, unit="L",
              depends="WallType=free;WallType=neighbors||None&WallGrades=fixed||None"),
        Field("WallSlopeUpper", "Grade down from upper, 1:", "float", "From the upper operation's base the ground "
              "runs down to the wall at this slope (this many feet out for each foot down), and the wall's top is "
              "where it meets the wall (0: level with the base)", 0, 100, 0.5, 1,
              depends="WallType=neighbors||None&WallGrades=relative"),
        Field("WallSlopeLower", "Grade up from lower, 1:", "float", "From the lower operation's base the ground "
              "runs up to the wall at this slope (this many feet out for each foot up), and the wall's foot is "
              "where it meets the wall (0: level with the base)", 0, 100, 0.5, 1,
              depends="WallType=neighbors||None&WallGrades=relative"),
        # 0.57.0: a Freestanding wall's two sides (Fen 261213: "The slopes should be able to be positive or negative
        # for both"): a bench, up or down, then to the ground as it is, up (cut) or down (fill)
        # 0.59.0 (Fen 261213: "Benches - ideally Id like to have custom cross sections for these as an option both
        # in general and by station", "an option to just use basic options by default rather than a cross section")
        Field("WallBehindSection", "Bench", "choice", "Basic bench: the width and slope below. Or a cross-section "
              "(Lib > Cross-sections, the pencil): its points out from the wall's back, then its cut or fill slope "
              "to the ground as it is. A station can set another from it on", choices=(), heading="Behind the wall",
              depends="WallType=free", buttons=(("profile_edit", LABELS["profile_edit"]),)),
        Field("WallBenchBehind", "Bench width", "float", "Behind the wall: a bench this wide at the retained "
              "ground (0: none)", 0, 200, 0.5, 2, unit="L", depends="WallType=free&WallBehindSection=|None"),
        Field("WallBenchBehindSlope", "Bench slope", "float", "The bench rises (+) or falls (-) away from the wall",
              -100, 100, 0.5, 1, unit="%", depends="WallType=free&WallBehindSection=|None"),
        Field("WallDaylightBehind", "Then to the ground at 1:", "float", "Past the bench the ground runs to the "
              "ground as it is, up or down, at this slope: this many feet out for each foot (0: a cliff)", 0, 100,
              0.5, 1, depends="WallType=free&WallBehindSection=|None"),
        Field("WallFrontSection", "Bench", "choice", "Basic bench: the width and slope below. Or a cross-section "
              "(Lib > Cross-sections, the pencil): its points out from the wall's face, then its cut or fill slope "
              "to the ground as it is. A station can set another from it on", choices=(),
              heading="In front of the wall", depends="WallType=free",
              buttons=(("profile_edit", LABELS["profile_edit"]),)),
        Field("WallBenchFront", "Bench width", "float", "In front of the wall: a bench this wide at its foot (0: "
              "none)", 0, 200, 0.5, 2, unit="L", depends="WallType=free&WallFrontSection=|None"),
        Field("WallBenchFrontSlope", "Bench slope", "float", "The bench rises (+) or falls (-) away from the wall",
              -100, 100, 0.5, 1, unit="%", depends="WallType=free&WallFrontSection=|None"),
        Field("WallDaylightFront", "Then to the ground at 1:", "float", "Past the bench the ground runs to the "
              "ground as it is, up or down, at this slope: this many feet out for each foot (0: a cliff)", 0, 100,
              0.5, 1, depends="WallType=free&WallFrontSection=|None"),
        Field("WallStepHeight", "Step height", "float", "A stepped top: each step's height", 0.1, 20, 0.1,
              2, unit="L", depends="WallTop=step"),
        # 0.55 (Fen 261212): from each point of the wall the ground runs square out to the FIRST base it meets and
        # stops there. 0.56: where it meets none, and past the wall's ends, it runs to the ground as it was at a
        # SLOPE (until then within a distance, which at 0 was a cliff)
        Field("WallDaylight", "Where no base: slopes to ground at 1:", "float", "From its face the ground runs "
              "square out to the first pad's or path's base it meets, and no further. Where it meets none, and "
              "past the wall's ends, it runs to the ground as it was at this slope: this many feet out for each "
              "foot of height (3: 1 in 3; 0: straight to the ground as it was, a cliff)", 0, 100, 0.5, 1,
              depends="WallType=neighbors||None"),
        Field("WallStart", "Wall", "choice", "At its start. Wall tapers inside its length: the two sides come "
              "together within the wall as drawn, its height running out at its start. Wall tapers past its start: "
              "the wall carries on beyond its drawn start far enough for that, keeping its full height for its drawn "
              "length", choices=WALL_ENDS, heading="Start"),
        Field("WallStartMeet", "The sides meet at", "float", "Where the ground behind and the ground in front "
              "meet at the wall's start: this far up from the lower side to the higher (50: halfway)", 0, 100, 5, 0,
              unit="%"),
        Field("WallStartSlopeBehind", "Ground behind tapers at 1:", "float", "How the ground behind the wall "
              "comes down to that height toward the start: this many feet along for each foot down (3: 1 in 3; 0: "
              "it does not, the wall stops square)", 0, 100, 0.5, 1),
        Field("WallStartSlopeFront", "Ground in front tapers at 1:", "float", "How the ground in front of the "
              "wall comes up to that height toward the start: this many feet along for each foot up (0: it does "
              "not)", 0, 100, 0.5, 1),
        Field("WallEnd", "Wall", "choice", "At its end. Wall tapers inside its length: the two sides come "
              "together within the wall as drawn, its height running out at its end. Wall tapers past its end: "
              "the wall carries on beyond its drawn end far enough for that, keeping its full height for its drawn "
              "length", choices=WALL_ENDS, heading="End"),
        Field("WallEndMeet", "The sides meet at", "float", "Where the ground behind and the ground in front "
              "meet at the wall's end: this far up from the lower side to the higher (50: halfway)", 0, 100, 5, 0,
              unit="%"),
        Field("WallEndSlopeBehind", "Ground behind tapers at 1:", "float", "How the ground behind the wall "
              "comes down to that height toward the end: this many feet along for each foot down (3: 1 in 3; 0: "
              "it does not, the wall stops square)", 0, 100, 0.5, 1),
        Field("WallEndSlopeFront", "Ground in front tapers at 1:", "float", "How the ground in front of the "
              "wall comes up to that height toward the end: this many feet along for each foot up (0: it does "
              "not)", 0, 100, 0.5, 1),
        profile,
        # 0.43 (Fen 261209: "alignment as left/right edge"): which part of the base the drawn line is
        Field("BaseLine", "Line is the base's", "choice", "Center: the base is laid either side of the line. Left "
              "or right edge (looking along the line from its start): the line is that edge, and the base lies to "
              "the other side of it, as wide as the cross-section's base. The whole line; where a station's "
              "cross-section has another base width, the center stays and the far edge moves",
              choices=(("centre", "Center"), ("left", "Left edge"), ("right", "Right edge"))),
        Field("ZMode", "Heights", "choice", "Keep Z: the line's own heights (kept when you switch). Project: the "
              "terrain's heights under its points, plus the offset; between points the line runs straight. "
              "Profile (by station): the line stays where it was, and its stations set heights: a custom "
              "elevation, a slope, on the ground (Civil 3D's profile), with vertical curves",
              choices=LINEAR_ZMODES),
        Field("SlopeLimit", "Slope limit", "float", "Stretches steeper than this are flagged ⚠ in the Stations "
              "list (5 or 8.33 for an accessible path). 0: no limit. Nothing is changed by it", 0, 100, 0.5, 2,
              unit="%", depends="ZMode=profile"),
        Field("StartFrom", "Starts at", "choice", "With Profile: where the line starts. The ground: the terrain at "
              "its first point, plus the offset. An elevation: the one given", choices=(("ground", "The ground"),
              ("elevation", "An elevation")), depends="ZMode=profile"),
        Field("StartElevation", "Start elevation", "float", "With Profile, starting at an elevation: the line's "
              "start (true elevation)", -1e5, 1e5, 0.5, 2, unit="L", depends="ZMode=profile&StartFrom=elevation"),
        offset,
        *sides,
        *common_end[:2],
        Field("StartStation", "Start station", "float", "The station at the line's start (Civil 3D: the start "
              "station); every station is this plus the distance along the line", -1e6, 1e6, 1, 2, unit="L",
              group=ADVANCED_OPERATION),
        # 0.64.0 (Fen 261215: "Defaulting to 2ft is fine, but I like this responsive idea")
        Field("LongestPanel", "Longest paving panel", "float", "Paving that follows this Alignment is built of "
              "panels straight across it: at its stations and corners, where its grade changes, and along curves as "
              "often as keeps each within 1/4\" of the true shape. With a length here, no panel is longer than "
              "that (2 ft looks like poured joints); 0: as long as the shape allows", 0, 1000, 0.5, 2, unit="L",
              group=ADVANCED_OPERATION),
        *common_end[2:],  # (the rails, under their heading)
    )  # fmt: skip


# A retaining wall's ends and a station's settings for it (0.48; wallop.ENDS, FACES, HEIGHTS: the same, the tests
# see to it)
WALL_ENDS = (("inside", "Wall tapers inside its length"), ("outside", "Wall tapers past its end"))
WALL_TOPS = (("grade", "Follows the grade"), ("step", "Stepped"))
WALL_GRADES = (("fixed", "Fixed"), ("relative", "Relative"))  # 0.56.4: Grades above and below
WALL_TYPES = (("neighbors", "To neighboring operations"), ("free", "Freestanding"))  # 0.57.0
WALL_RETAINS = (("auto", "Automatic: the higher side"), ("left", "Its left"), ("right", "Its right"))
WALL_FREE_TOPS = (("ground", "Follows the ground behind, plus a height"), ("drawn", "At the heights drawn"),
                  ("even", "Even from its start to its end"))  # fmt: skip
WALL_BOTTOMS = (("stepped", "Stepped"), ("flat", "Flat"))  # 0.59.0 (footing.BOTTOMS)
# A station's dialog (Add station… / Edit…), the same fields in both apps (0.10.0; Fen 261122).
# A station's rows (0.42, Fen 261209, as he laid them out: no titles; "(inherited)" where nothing is set here; the
# vertex or the station number beside its Kind; a number beside its pulldown; units on every number)
INHERITED = "(inherited)"
STATION_FIELDS = (
    Field("name", "Name", "str", f"Optional, up to {NAME_LENGTH} characters: shown in the list (with its elevation "
          "and slope after it), in its label and in the IFC"),
    Field("kind", "Kind", "choice", "At a vertex: tied to one of the line's vertices (it follows the vertex when "
          "the line is edited; at a rounded corner it is in the middle of the arc). At a station number: it "
          "stays at that number", choices=(("vertex", "At a vertex"), ("number", "At a station number"))),
    Field("vertex", "Vertex", "choice", "The vertex, counted from the line's start (its station shown)",
          choices=(), depends="kind=vertex", beside="kind"),
    Field("station", "Station", "float", "The station number (the start station plus the distance along the line)",
          -1e6, 1e6, 1, 2, unit="L", depends="kind=number", beside="kind"),
    Field("offset", "Offset along the line", "float", "Along the line from the vertex (negative: back toward the "
          "start). Not a height", -1e5, 1e5, 0.5, 2, unit="L", depends="kind=vertex"),
)  # fmt: skip
# A retaining wall's station (0.48, agreed with Fen 261210 14:51): its top and foot inherited (gray) from the
# neighbors' grades, either set here; its face from here on. In place of a section, fillet and height (a wall
# grades nothing of its own)
STATION_WALL_FIELDS = (
    Field("wall_heights", "Wall heights", "choice", "(inherited): the wall's top and foot are the two sides' own "
          "grades here. Top, foot or both set here: at the elevations below; between this station and the next "
          "the wall runs straight from one to the other (from the neighbors' grade where the next sets nothing), "
          "and the ground on that side meets its own grade again within the wall's Meets grade within",
          choices=(("", INHERITED), ("top", "Top of Wall set here"), ("foot", "Bottom of Wall set here"),
                   ("both", "Top and Bottom of Wall set here"))),
    Field("wall_top", "Top of Wall", "float", "The ground at the wall's back here, the higher side (true "
          "elevation; its cap stands above it): gray when it is that side's own grade, typed to set it here",
          -1e5, 1e5, 0.25, 2, unit="L"),
    Field("wall_foot", "Bottom of Wall", "float", "The ground at the wall's face here, the lower side (true "
          "elevation): gray when it is that side's own grade, typed to set it here", -1e5, 1e5, 0.25, 2, unit="L"),
    # 0.59.0: a Freestanding wall's benches from here on ("by station")
    Field("wall_behind_section", "Bench behind", "choice", "A Freestanding wall's bench behind it from here on: "
          "(inherited): as before this station; the basic bench (its width and slope); or a cross-section",
          choices=()),
    Field("wall_front_section", "Bench in front", "choice", "A Freestanding wall's bench in front of it from here "
          "on: (inherited): as before this station; the basic bench (its width and slope); or a cross-section",
          choices=()),
    Field("wall_face", "Face", "choice", "Which side the wall's face (the lower side) is on, from here on. "
          "(inherited): as before this station. Automatic: whichever side is lower, changing sides where the "
          "grades cross. On the left or right (looking along the line from its start): only there; where that side "
          "is not the lower, no wall", choices=(("", INHERITED), ("auto", "Automatic: the lower side"),
                                               ("left", "On the left"), ("right", "On the right"))),
)  # fmt: skip
# A station's cross-section (part B; sections.py): from here on, blending from the one before
STATION_SECTION_FIELDS = (
    Field("section", "Cross-section", "choice", "A cross-section starting here: the base's points (widths and "
          "slopes, matched by name) blend in a straight line from the cross-section before; its side slopes "
          "start here. (inherited): nothing changes here. Made and changed in Lib > Cross-sections (the pencil)",
          choices=(), buttons=(("profile_edit", LABELS["profile_edit"]),)),
)  # fmt: skip
# A station's fillet (0.39, Fen 261208): the corners from here on rounded to this radius, until a station
# after it says otherwise; 0.42: or this station's own corner only (a station at a vertex: stations.vertex_fillet)
STATION_FILLET_FIELDS = (
    Field("st_fillet_by", "Fillet", "choice", "(inherited): the corners rounded as before this station (the "
          "Alignment's own Fillet, or an earlier station's). From here on: the corners from this station on, to "
          "the radius beside it, until a later station sets another. This station only: this station's own "
          "corner (a station at a vertex)",
          choices=(("", INHERITED), ("from", "From here on"), ("only", "This station only"))),
    Field("st_fillet", "Radius", "float", "The radius this corner is rounded with (0: a sharp corner)", 0, 1e4, 1, 2,
          unit="L", depends="st_fillet_by=from|only", beside="st_fillet_by"),
)  # fmt: skip
# A station's height (Heights: Profile; vertical.py; 0.42, Fen 261209). One rule a station: (inherited): at the
# line's height here; a custom elevation; a slope from the station before; on the ground. Each stretch between two
# stations has ONE slope: shown as "after" on its first station and "before" on its second; typing one sets the
# far station's rule. Civil 3D's PVI and its vertical curve, under Advanced
PROFILE_NOTE = "Set Heights to Profile to use these"
_CURVED = "grade_by=elevation|slope|ground"
STATION_PROFILE_FIELDS = (
    Field("grade_by", "Grade point", "choice", "(inherited): at the height the line has here. Custom elevation: "
          "fixed at the elevation below. Slope from the one before: set by the slope before. On the ground: on the "
          "terrain here, plus the distance beside it. The stretches either side of a station with a height of its "
          "own run at a straight grade",
          choices=(("", INHERITED), ("elevation", "Custom elevation"), ("slope", "Slope from the one before"),
                   ("ground", "On the ground"))),
    Field("ground_offset", "Above the ground", "float", "Above the terrain here (negative: below it)", -1e4, 1e4,
          0.25, 2, unit="L", depends="grade_by=ground", beside="grade_by"),
    Field("elevation", "Elevation", "float", "The line's height here (true elevation): gray when it is worked out, "
          "typed to make it a custom elevation", -1e5, 1e5, 0.5, 2, unit="L"),
    Field("slope", "Slope before", "float", "The grade from the station before to this one, in % (negative: "
          "down): gray when it is worked out; typed, this station is set by it", -100, 100, 0.5, 2, unit="%"),
    Field("slope_after", "Slope after", "float", "The grade from this station to the next: the next station's "
          "slope before (typed here, the next station is set by it)", -100, 100, 0.5, 2, unit="%"),
    Field("curve_by", "Vertical curve", "choice", "The curve easing the change of grade here (a parabola, "
          "centered here). None: a sharp change. By length: how long the easing is. By K value: its length for "
          "each 1% change of grade", choices=(("", "None (sharp)"), ("length", "By length"), ("k", "By K value")),
          depends=_CURVED, group="Advanced"),
    Field("curve_length", "Curve length", "float", "The vertical curve's length", 0, 1e4, 1, 2, unit="L",
          depends="curve_by=length", beside="curve_by", group="Advanced"),
    Field("curve_k", "K value", "float", "The curve's length for each 1% change of grade (Civil 3D's K)",
          0, 1e4, 1, 2, depends="curve_by=k", beside="curve_by", group="Advanced"),
    Field("profile_note", "", "note", ""),
)  # fmt: skip


def station_items(project, el, sid=None) -> list:
    """An Alignment's stations as a list (Fen 261122: a list like the others): the station, its id,
    its name; ⚠ on one that is flagged. In order along the line. With Heights: Profile, a grade point's
    slope from the one before beside its station (0.33.3, Fen 261207: the grades between vertices at a glance)."""
    from .. import stations

    out = []
    lay = stations.layout(project, el)
    try:
        _with_profile(project, el, lay, sid)
    except Exception as e:  # never silently: the list without the slopes
        from .. import log

        log.caught(e, "the stations' slopes")
    oz = project.origin[2]
    for s in lay.stations:
        shown = stations.text(project, s.station) if s.station is not None else "—"
        # between its id and its name (0.33.4, Fen 261207: "more important than name is like elevation and type
        # (ie. set elevation or slope, and if the latter the slope)"): the height here and how the grade is set
        p = getattr(s, "pvi", None)
        z = getattr(s, "z", None)
        grade = ""
        if p is not None and p.by in ("elevation", "ground"):
            grade = f"El {p.elevation + oz:.2f} · {'Elevation set' if p.by == 'elevation' else 'On the ground'}"
        elif p is not None:
            grade = f"El {p.elevation + oz:.2f} · Slope {p.slope_in or 0.0:+.2f}%"
        elif z is not None:
            node = getattr(s, "node", None)
            slope = getattr(node, "slope_in", None)
            grade = f"El {z + oz:.2f}" + (f" · {slope:+.2f}%" if slope is not None else "")
        # 0.42 (Fen 261209): "Name (just shows the elevation and slope if no name, if a name is assigned this info
        # is in parenthesis after)"
        label = (f"{s.name} ({grade})" if grade else s.name) if s.name else grade
        steep = getattr(s, "steep", "")
        out.append(Item(s.key, label, info=shown, kind="station", error=s.problem or steep, tag=s.ident))
    return out


def _wall_station_rows(project, el, key, sid) -> list:
    """A retaining wall's station: its heights rule, its top and foot (set, else the two sides' own grades here),
    its face from here on."""
    from .. import stations, wallop

    rec = stations.records(el).get(key, {}) if key else {}
    hts = str(rec.get("wall_heights") or "")
    oz = project.origin[2]
    hi, lo, _face = wallop.at_station(project, el, sid, key) if key else (None, None, "")

    def value(k, on, inherited):
        v = rec.get(k)
        if on and v not in ("", None):
            return float(v)
        return (inherited + oz) if inherited is not None else (float(v) if v not in ("", None) else 0.0)

    vals = {
        "wall_heights": hts,
        "wall_top": value("wall_top", hts in ("top", "both"), hi),
        "wall_foot": value("wall_foot", hts in ("foot", "both"), lo),
        "wall_face": str(rec.get("wall_face") or ""),
        "wall_behind_section": str(rec.get("wall_behind_section") or ""),
        "wall_front_section": str(rec.get("wall_front_section") or ""),
    }
    free = wallop.settings(project, el)["type"] == "free"
    rows = []
    for f in STATION_WALL_FIELDS:
        if f.key in ("wall_behind_section", "wall_front_section"):
            if not free:  # (0.59.0: a Freestanding wall's benches only)
                continue
            f = bench_field(project, f, station=True)
        rows.append((f, vals[f.key]))
    return rows


def station_options(project, el, key, sid=None) -> OptionsView:
    """A station's options, under the Stations list: its fields in Fen's order (0.42); what is worked out, or
    can't be set here, grayed; on a line not in Profile its height rows grayed and locked, with why."""
    from .. import armature, grading, stations

    v = OptionsView(length=unit_text(project))
    lay = stations.layout(project, el)
    _with_profile(project, el, lay, sid)
    s = next((s for s in lay.stations if s.key == key), None)
    if s is not None:
        v.summary = [f"{s.ident} {stations.summary(project, s)}"]
        if getattr(s, "steep", ""):
            v.lines.append(f"⚠ {s.steep}")
    v.fields = station_dialog(project, el, key, profile=True, sid=sid, lay=lay)
    if s is not None and s.vertex_no:  # 0.43.1 (Fen 261210: "the fillet isnt changing"): a radius cut down, said
        try:
            prm = grading.params(el)
            used = armature.used_radii(prm["points"], float(prm["Fillet"]), False, stations.corner_radii(el, prm))
            asked, got = used[s.vertex_no - 1]
            if asked > 0 and got < asked - 1e-3:
                unit = "m" if project.length_unit.is_metric else "ft"
                v.lines.append(f"⚠ Fillet limited to {got:.2f} {unit} here: the corner is too tight for its legs "
                               f"(a bigger round needs its vertices either side further away)")  # fmt: skip
        except Exception as e:  # never in the way of the station's rows
            from .. import log

            log.caught(e, "a station's fillet as made")
    vals = {f.key: val for f, val in v.fields}
    from .. import wallop

    if wallop.is_wall(el):  # 0.48: a top or foot not set here is the side's own grade (gray: typing sets it)
        hts = vals.get("wall_heights") or ""
        grey = {k for k, on in (("wall_top", hts in ("top", "both")), ("wall_foot", hts in ("foot", "both")))
                if not on}  # fmt: skip
        from dataclasses import replace as _grey

        v.fields = [(_grey(f, inherited=True) if f.key in grey else f, val) for f, val in v.fields]
        v.disabled = set()
        return v
    by = vals.get("grade_by") or ""
    height = {"grade_by", "ground_offset", "elevation", "slope", "slope_after", "curve_by", "curve_length", "curve_k"}
    if grading.params(el).get("ZMode") != "profile":
        v.disabled = set(height)
        return v
    from dataclasses import replace

    v.disabled = set()
    grey = set()  # (worked out: drawn grey, and still typed in: typing sets the rule)
    if by != "elevation":
        grey.add("elevation")
    if by in ("elevation", "ground"):
        v.disabled.add("slope")
    elif by != "slope":
        grey.add("slope")
    nxt = _next_station(lay, s)
    nxt_by = (stations.records(el).get(nxt.key, {}).get("grade_by") or "") if nxt is not None else ""
    if nxt is None or nxt_by in ("elevation", "ground"):
        v.disabled.add("slope_after")
    elif nxt_by != "slope":
        grey.add("slope_after")
    v.fields = [(replace(f, inherited=True) if f.key in grey else f, val) for f, val in v.fields]
    return v


# 0.43 (Fen 261209: "a 'spreadsheet' style editor where you have each station, its elevation, slope before, slope
# after cross section, fillet etc in a pop up window in QGIS so I can edit them all at once more quickly"): the
# columns, in the rows' own order; each cell is the station's own row (grey where inherited, locked where it can't
# be set), so typing in a cell is the same as typing in the panel
TABLE_COLUMNS = (
    "name", "kind", "vertex", "station", "offset", "section", "st_fillet_by", "st_fillet", "grade_by",
    "ground_offset", "elevation", "slope", "slope_after", "curve_by", "curve_length", "curve_k",
    "wall_heights", "wall_top", "wall_foot", "wall_face",
)  # fmt: skip


@dataclass
class TableCell:
    value: object
    field: object  # its Field (its type, choices, unit)
    grey: bool = False  # inherited: worked out, typing sets it
    locked: bool = False  # can't be set here (said in why)
    shown: bool = True  # False: doesn't apply to this station (another kind, another rule)


def station_table(project, el, sid=None) -> tuple:
    """([Field] the columns, [(station key, its ident and summary, {column: TableCell})] the rows, in order along
    the line, lines saying what can't be set and why)."""
    from .. import stations

    lay = stations.layout(project, el)
    order = sorted(lay.stations, key=lambda t: (t.distance if t.distance is not None else 1e18, t.key))
    cols, rows, notes = {}, [], []
    for st in order:
        v = station_options(project, el, st.key, sid)
        vals = {f.key: val for f, val in v.fields}
        cells = {}
        for f, val in v.fields:
            if f.key not in TABLE_COLUMNS or f.type in ("note", "button"):
                continue
            cols.setdefault(f.key, f)
            cells[f.key] = TableCell(val, f, grey=bool(f.inherited), locked=f.key in v.disabled,
                                     shown=depends_met(f, vals))  # fmt: skip
        rows.append((st.key, f"{st.ident} {stations.summary(project, st)}".strip(), cells))
    if rows and any(c.locked and c.field.key == "elevation" for c in rows[0][2].values()):
        notes.append(PROFILE_NOTE)
    columns = [cols[k] for k in TABLE_COLUMNS if k in cols]
    return columns, rows, notes


def _next_station(lay, s):
    """The station after s along the line (None: s is the last, or not on the line)."""
    if s is None or s.distance is None:
        return None
    after = [t for t in lay.stations if t.distance is not None and t.key != s.key
             and (t.distance, t.key) > (s.distance, s.key)]  # fmt: skip
    return min(after, key=lambda t: (t.distance, t.key)) if after else None


def _with_profile(project, el, lay, sid):
    """Put each station's place in the Alignment's profile on it (Heights: Profile), for its summary."""
    from .. import grading, vertical

    if grading.params(el).get("ZMode") != "profile":
        return None
    prof = vertical.of(project, el, vertical.ground_for(project, sid) if sid else None, lay)
    lay.profile = prof
    by_key = {p.key: p for p in prof.points}
    nodes = {p.key: p for p in getattr(prof, "nodes", prof.points)}
    limit = float(grading.params(el).get("SlopeLimit") or 0.0)
    steep = vertical.steep(prof, limit)
    for s in lay.stations:
        s.pvi = by_key.get(s.key)
        s.node = nodes.get(s.key)
        if s.distance is not None:
            s.z = float(prof.z([s.distance])[0])
            # (0.42) the stretch ending here is steeper than the Alignment's slope limit: flagged, nothing changed
            before = [g for d0, d1, g in steep if d0 < s.distance - 1e-6 and d1 > _before(lay, s) + 1e-6]
            if before:
                worst = max(before, key=abs)
                s.steep = (
                    f"The stretch before this station reaches {worst:+.1f}%: steeper than the limit of {limit:g}%"
                )
    lay.steep = steep
    return prof


def _before(lay, s) -> float:
    """The distance of the station before s (0: none)."""
    d = [t.distance for t in lay.stations if t.distance is not None and t.distance < s.distance - 1e-9]
    return max(d) if d else 0.0


def _station_fillet_rows(el, key, s) -> list:
    """A station's fillet rows: the corners from here on (0.39), or this station's own corner (0.42)."""
    from dataclasses import replace

    from .. import grading, stations

    rec = stations.records(el).get(key, {}) if key else {}
    has = rec.get("fillet") not in ("", None)
    whole = float(grading.params(el).get("Fillet") or 0.0)
    at_vertex = s is not None and s.kind == "vertex" and s.vertex_no and abs(s.offset) < 1e-9
    own = stations.vertex_fillet(el, s.vertex_no) if at_vertex else None
    by = "from" if has else ("only" if own is not None else "")
    fv = {"st_fillet_by": by, "st_fillet": float(rec["fillet"]) if has else (own if own is not None else whole)}
    out = []
    for f in STATION_FILLET_FIELDS:
        if f.key == "st_fillet_by" and not at_vertex:  # (only a station at a vertex has a corner of its own)
            f = replace(f, choices=tuple(c for c in f.choices if c[0] != "only"))
        out.append((f, fv[f.key]))
    return out


def station_dialog(project, el, key=None, profile=False, sid=None, lay=None) -> list:
    """[(Field, value)] for the station dialog: a new station's defaults, or key's values; with
    profile (and Heights: Profile), its grade point's fields too."""
    from dataclasses import replace

    from .. import grading, stations

    lay = lay or stations.layout(project, el)
    vertices = tuple((str(k + 1), f"{k + 1} ({stations.text(project, lay.start + d)})")
                     for k, (_v, d) in enumerate(lay.vertices))  # fmt: skip
    if not vertices:  # no ids yet: counted by place
        import numpy as np

        from .. import grading

        n = len(np.asarray(grading.params(el)["points"]))
        vertices = tuple((str(k + 1), str(k + 1)) for k in range(n))
    vals = {"kind": "number", "vertex": "1", "offset": 0.0, "station": lay.start, "name": ""}
    s = next((s for s in lay.stations if s.key == key), None)
    if s is not None:
        vals.update(kind=s.kind, offset=s.offset, name=s.name,
                    station=s.number if s.kind == "number" else (s.station or lay.start))  # fmt: skip
        if s.kind == "vertex":
            vals["vertex"] = str(s.vertex_no) if s.vertex_no else ""
    out = []
    for f in STATION_FIELDS:
        if f.key == "vertex":
            f = replace(f, choices=vertices + ((("", "(deleted: choose one)"),) if vals["vertex"] == "" else ()))
        out.append((f, vals[f.key]))
    if profile:  # 0.48: a retaining wall's station: its top, foot and face, nothing else of an Alignment's
        from .. import wallop

        if wallop.is_wall(el):  # (0.55, Fen 261212: "Both the individual stations and the overall wall should
            # have a fillet option": the corner's fillet as any Alignment's station has it, then the wall's own)
            return out + _station_fillet_rows(el, key, s) + _wall_station_rows(project, el, key, sid)
    if profile:  # its cross-section (part B)
        from .. import profiles

        rec = stations.records(el).get(key, {}) if key else {}
        f = replace(STATION_SECTION_FIELDS[0],
                    choices=(("", INHERITED),) + tuple((n, n) for n in profiles.choices(project)))  # fmt: skip
        out.append((f, rec.get("section") or ""))
    if profile:  # the corners' fillet: from here on (0.39), or this station's own corner (0.42)
        out += _station_fillet_rows(el, key, s)
    if profile:  # its height (0.42: always shown; greyed and locked on a line not in Profile, with why)
        rec = stations.records(el).get(key, {}) if key else {}
        on = grading.params(el).get("ZMode") == "profile"
        if on and lay.profile is None:
            _with_profile(project, el, lay, sid)
        p = getattr(s, "pvi", None) if s is not None else None
        node = (getattr(s, "node", None) if s is not None else None) or p
        oz = project.origin[2]
        z = getattr(s, "z", None) if s is not None else None
        curve = float(rec.get("curve") or 0.0)
        pv = {
            "grade_by": rec.get("grade_by") or "",
            "ground_offset": float(rec.get("ground_offset") or 0.0),
            "elevation": (node.elevation if node is not None else (z if z is not None else 0.0)) + oz,
            "slope": node.slope_in
            if node is not None and node.slope_in is not None
            else float(rec.get("slope") or 0.0),
            "slope_after": node.slope_out if node is not None and node.slope_out is not None else 0.0,
            "curve_by": (rec.get("curve_by") or "length") if curve > 0 else "",
            "curve_length": p.length
            if p is not None and curve > 0
            else (curve if rec.get("curve_by") != "k" else 0.0),
            "curve_k": (p.k or 0.0)
            if p is not None and curve > 0
            else (curve if rec.get("curve_by") == "k" else 0.0),
            "profile_note": "" if on else PROFILE_NOTE,
        }
        out.extend((f, pv[f.key]) for f in STATION_PROFILE_FIELDS if f.key != "profile_note" or not on)
    return out


# The cross-section dialog (New cross-section… / Edit cross-section…), the same fields in both apps.
# A cross-section is shared: editing it changes every Area and Linear that uses it (the dialog says
# how many). (Stored as Ridge_Profile, IFC's IfcOpenCrossProfileDef; "profile" in the panel is the
# vertical design, Civil 3D's name, from 0.10.)
PROFILE_FIELDS = (
    Field("name", "Name", "str", "The cross-section's name, in each Area's and Alignment's Cross-section dropdown"),
    Field("base_width", "Base width", "float", "The flat base's full width: centered on an Alignment's line; for an "
          "Area a bench outside its edge (0: none)", 0, 1e4, 0.5, 2),
    Field("cut_run", "Cut slope 1:", "float", "Cut sides rise 1 for every this much across (3: 1:3)",
          0.1, 1000, 0.5, 2),
    Field("fill_run", "Fill slope 1:", "float", "Fill sides fall 1 for every this much across (3: 1:3)",
          0.1, 1000, 0.5, 2),
)  # fmt: skip


def target_field(project, field, sid=None):
    """The Target line dropdown: the project's target lines, by id and name (0.8.8)."""
    from dataclasses import replace

    from .. import grading

    out = [("", "(none)")]
    for el in grading.targets(project, sid):
        tag = (cached_pset(el, grading.TARGET_PSET) or {}).get("Id", "")
        out.append((el.GlobalId, f"{tag} {el.Name or ''}".strip()))
    return replace(field, choices=tuple(out))


def profile_field(project, field):
    """The Profile dropdown with the project's profiles in it."""
    from dataclasses import replace

    from .. import profiles

    return replace(field, choices=tuple((n, n) for n in profiles.choices(project)))  # (and the presets)


BASIC_BENCH_LABEL = "Basic bench (width and slope)"


def bench_field(project, field, station=False):
    """A Freestanding wall's bench dropdown (0.59.0): the basic bench, then the project's cross-sections; a
    station's starts with (inherited)."""
    from dataclasses import replace

    from .. import profiles

    first = (("", INHERITED), ("basic", BASIC_BENCH_LABEL)) if station else (("", BASIC_BENCH_LABEL),)
    return replace(field, choices=first + tuple((n, n) for n in profiles.choices(project)))


FIELDS["Area"] = _grading_fields("Area")
FIELDS["Linear"] = _grading_fields("Linear")
# (both apps' inputs)
FIELDS["Station"] = (STATION_FIELDS + STATION_SECTION_FIELDS + STATION_FILLET_FIELDS + STATION_PROFILE_FIELDS
                     + STATION_WALL_FIELDS)  # fmt: skip

# A Linear's vertex (0.33.4, vertexgrade.py): its height, or its slope from the vertex before (it and every vertex
# after it move, the later slopes kept), and a straight grade between two vertices
VERTEX_FIELDS = (
    Field("v_elevation", "Elevation", "float", "This vertex's height (true elevation): it alone moves", -1e5, 1e5,
          0.5, 2, unit="L"),
    Field("v_slope", "Slope", "float", "The grade from the vertex before to this one, in % (negative: down): this "
          "vertex and every vertex after it move, so the slopes after it stay as they are", -100, 100, 0.5, 2,
          unit="%"),
    Field("v_fillet_by", "Fillet", "choice", "This corner rounded as the rest of the line (the Alignment's own "
          "Fillet, or a station's before it), or to a radius of its own", choices=(("", "As the line's"),
          ("own", "Its own")), group="Fillet"),
    Field("v_fillet", "Radius", "float", "This corner's own radius (0: sharp)", 0, 1e4, 1, 2, unit="L",
          depends="v_fillet_by=own", group="Fillet"),
    Field("even_from", "From vertex", "float", "The first vertex of a straight grade (it stays)", 1, 10000, 1, 0,
          group="Straight grade"),
    Field("even_to", "To vertex", "float", "The last vertex of a straight grade (it stays)", 1, 10000, 1, 0,
          group="Straight grade"),
)  # fmt: skip
FIELDS["Vertex"] = VERTEX_FIELDS


def vertex_items(project, el, sid) -> list:
    """An Alignment's vertices as a list (0.33.4): its number, its station, and between them and the name its
    elevation and the slope from the vertex before."""
    from .. import stations, vertexgrade

    lay = stations.layout(project, el)
    oz = project.origin[2]
    out = []
    for v in vertexgrade.rows(project, el, sid):
        grade = f"El {v.z + oz:.2f}" + (f" · Slope {v.slope_in:+.2f}%" if v.slope_in is not None else "")
        out.append(Item(str(v.no), "", info=stations.text(project, lay.start + v.distance), kind="vertex",
                        tag=f"V{v.no}", prefix=grade))  # fmt: skip
    return out


def vertex_options(project, el, key, sid) -> OptionsView:
    """A vertex's options: its Elevation and Slope, and From / To for a straight grade with its button. Grayed with
    a line saying why when the Alignment's heights are worked out (Profile, Project)."""
    from .. import vertexgrade

    v = OptionsView(length=unit_text(project))
    rows = vertexgrade.rows(project, el, sid)
    k = int(key) - 1 if str(key).isdigit() else -1
    if not 0 <= k < len(rows):
        return v
    r = rows[k]
    vals = {"v_elevation": r.z + project.origin[2], "v_slope": r.slope_in if r.slope_in is not None else 0.0,
            "even_from": float(r.no), "even_to": float(len(rows))}  # fmt: skip
    from .. import grading, stations

    own = stations.vertex_fillet(el, r.no)
    held = stations.corner_radii(el)
    line = held[k] if k < len(held) and held[k] is not None else float(grading.params(el).get("Fillet") or 0.0)
    vals.update(v_fillet_by="own" if own is not None else "", v_fillet=own if own is not None else line)
    v.fields = [(f, vals[f.key]) for f in VERTEX_FIELDS if depends_met(f, vals)]
    v.buttons = [("vertex_even", LABELS["vertex_even"])]
    if k in (0, len(rows) - 1) and not grading.params(el).get("Closed"):
        v.disabled |= {"v_fillet_by", "v_fillet"}  # (an open line's ends are no corners)
    if r.slope_in is None:
        v.disabled.add("v_slope")
    if not vertexgrade.editable(el):
        v.disabled |= {"v_elevation", "v_slope", "even_from", "even_to"}
        v.buttons = []
        v.lines = ["The heights are worked out (Heights: Profile or Project): set Heights to Keep Z to edit the "
                   "vertices here; with Profile, use the grade points under Stations"]  # fmt: skip
    return v


SAME_AS_CUTFILL = "As Show cut and fill"


def analysis_against_choices(project, sid) -> tuple:
    """The Measured against dropdown: as Show cut and fill (the default), then each phase's
    starting and ending terrain."""
    from .. import compare

    return (("", SAME_AS_CUTFILL), *compare.choices(project, sid))


FIELDS["Analysis"] = (
    Field(
        "against",
        "Measured against",
        "choice",
        "The terrain this phase's ending terrain is measured against (Fen 261130): as Show cut and fill, or "
        "any phase's starting or ending terrain",
        choices=(("", SAME_AS_CUTFILL),),
    ),
    Field("area_from", "Area", "choice", "Set the area: the selected polygon (QGIS) or closed curve (Blender), or "
          "a Ridge context layer's polygons", choices=(("", "—"),)),
    Field("baseline_from", "Baseline", "choice", "Set the baseline sections are cut across: the selected line, or "
          "a Ridge context layer's longest line (none set: the area's long axis)", choices=(("", "—"),)),
    Field("interval", "Section interval", "float", "Distance between sections along the baseline", 0.1, 10000, 1, 2),
    Field(
        "band",
        "Elevation band",
        "float",
        "Height of each elevation band (1: 1044–1045, 1045–1046 …)",
        0.01,
        1000,
        0.5,
        2,
    ),
    Field(
        "use_top",
        "Stop at a top elevation",
        "bool",
        "Only count bands below a set elevation (e.g. the flood elevation)",
    ),
    Field("top", "Top elevation", "float", "The highest elevation counted: bands above it are left out",
          -1e5, 1e5, 1, 2, depends="use_top"),
    # Balance within box (0.19.3; 0.20.0, Fen 261202): the ground in the box regraded so each foot's
    # cut and fill net out; its box, its status and its buttons inside its own section
    Field("within_direction", "Regrade", "choice", "Which ground in the box may move. Up from the base: only "
          "ground above the "
          "Base elevation. Down from the base: only ground below it. Both ways: all of it, with no base",
          choices=(("up", "Up from the base"), ("down", "Down from the base"), ("both", "Both ways (no base)")),
          group="Balance within box"),
    Field("within_base", "Base elevation", "float", "Regrade only the ground above (or below) this elevation",
          -1e5, 1e5, 1, 2, unit="L", group="Balance within box", depends="within_direction=up|down"),
    Field("within_max_slope", "Steepest slope", "float", "The steepest the regraded ground may be: how close the "
          "contours may come (33%: 3:1). The slopes win: a foot they keep from netting out is named",
          0.1, 1000, 1, 1, unit="%", group="Balance within box"),
    Field("within_min_slope", "Gentlest slope", "float", "The gentlest the regraded ground should be (said when it "
          "isn't)", 0.0, 1000, 0.5, 1, unit="%", group="Balance within box"),
    Field("within_smooth", "Smoothness", "float", "How much the first try (Smoothed) rounds its contours off: 0 a "
          "little, 1 a lot", 0.0, 1.0, 0.05, 2, group="Balance within box"),
    Field("within_variety", "Variety", "float", "How different tries 2 (Straight) and 4 (Wild card) are from the "
          "first: 0 close to it, 1 each its own shape", 0.0, 1.0, 0.05, 2, group="Balance within box"),
    Field("within_keep", "Keep the design's changes", "bool", "On: what the design already changes in the box (a "
          "pad, grading) stays as drawn, and the ground around it makes up for it. Off: all of it is regraded",
          group="Balance within box"),
    Field("bal_box_note", "", "note", "", group="Balance within box"),
    # 0.22 (Fen 261203): "instead of having buttons for set area and baseline from selection, please make
    # those a pulldown, having an option to select from selection, or select an actual layer"
    Field("bal_box_from", "Box", "choice", "The box Balance regrades: the selected polygon (QGIS) or closed curve "
          "(Blender), or a Ridge context layer's polygons", choices=(("", "—"),), group="Balance within box"),
    Field("balance_within", "Balance within box", "button", "Regrades the ground inside the box so its cut "
          "equals its "
          "fill, added to the list as a terrain operation", group="Balance within box"),
    Field("balance_preview", "Preview the four tries", "button", "Shows the four ways the box could be balanced, "
          "with "
          "each one's volumes, before any is kept", group="Balance within box"),
)  # fmt: skip


def analysis_items(project) -> list[Item]:
    from ..analysis import AnalysisDefinition

    return ordered(
        project,
        "analyses",
        [Item(d.guid, d.name, None, "", "analysis", renamable=True) for d in AnalysisDefinition.all(project)],
    )


def analysis_options(project, guid, result=None, error="", sid=None) -> OptionsView:
    """Settings, then the last result (or what's missing), then the actions."""
    from ..analysis import AnalysisDefinition

    d = AnalysisDefinition.get(project, guid)
    v = OptionsView(length=unit_text(project))
    prm = d.params
    v.fields = []
    for f in FIELDS["Analysis"]:
        if f.key == "against" and sid is not None:
            f = replace(f, choices=analysis_against_choices(project, sid))
            have = {c for c, _ in f.choices}
            v.fields.append((f, prm.get("against", "") if prm.get("against", "") in have else ""))
            continue
        if f.key == "bal_box_note":
            box = "Box set" if prm.get("bal_box") else "No box yet: choose one under Box"
            v.fields.append((f, box))
            continue
        if f.key in FROM_CHOICES:
            now = {"area_from": "Area drawn" if d.area is not None else "No area yet",
                   "baseline_from": "Baseline drawn" if d.drawn_baseline is not None else "The area's long axis",
                   "bal_box_from": "Box set" if prm.get("bal_box") else "No box yet"}[f.key]  # fmt: skip
            f = replace(f, choices=from_choices(project, FROM_CHOICES[f.key], now))
            v.fields.append((f, ""))
            continue
        v.fields.append((f, prm.get(f.key)))
    if d.area is None:
        v.lines.append("No area yet: choose one under Area")
    if error:
        v.lines.append("Problem: " + error)
    elif result is not None:
        v.lines += result.lines(project, limit=8)
    else:
        v.lines.append("Not run yet in this session: Run analysis")
    v.buttons = [
        ("run", "Run analysis"),
        ("preview", "Preview report"),  # (Fen 261130: look first, nothing saved)
        ("export", "Export report…"),
    ]
    return v


# ---------- clearing (0.31, Fen 261205; ridge_core.clearing) ----------

_CLEARS = {  # type: (its row's label, the point clouds' vegetation it takes)
    "Tree": ("Clears trees", "high"),
    "Shrub": ("Clears shrubs", "medium"),
    "Forb": ("Clears forbs", "low"),
    "Grass": ("Clears grasses", "low"),
}
_MONTH_CHOICES = tuple((str(i + 1), m) for i, m in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
     "December")))  # fmt: skip
CLEARED_GROUP = "Trees cleared"
CLEARING_ADVANCED = "Advanced (Clearing)"  # (0.105.20)
SECONDARY_GROUP = "Secondary"  # (0.105.40: a solar clearing's second sun, looked at only)
# (0.105.43: how a solar clearing measures its sun, and what its energy is reckoned with; `clearing.MEASURES`,
# `sunenergy.SURFACES`, `sunenergy.WEATHERS`, said here as the panel loads before them: a test holds them equal)
MEASURES = (("hours", "Hours of sun"), ("access", "Solar access (the sun's energy)"))
ACCESS_SURFACES = (("plane", "Its own plane (a roof's faces, or the ground's slope)"), ("flat", "Level ground"),
                   ("sun", "Facing the sun (all of the beam)"))  # fmt: skip
WEATHERS = (("clear", "Clear sky"), ("nasa", "The site's weather (NASA POWER)"),
            ("nrel", "The site's typical year (NREL; needs a key)"))  # fmt: skip
# (0.105.40: how a solar clearing's sun is asked for; `clearing.SUN_BY`, said here as the panel loads before it)
SUN_BY = (("hours", "Hours a day (round noon)"), ("window", "From an hour to an hour"))
# 0.105.23 (Fen 261222: "have a carrot menu at the bottom with its legend and what the colors mean, and important
# settings"): the hours-of-sun map's settings, its legend and its numbers, under one caret
SUN_MAP_GROUP = "Hours of sun map"


def sun_map_notes(wanted: float, hours=None) -> list:
    """The Hours of sun map caret's lines: its legend, and (a map made: its hours) the least, the average and the
    most over it and the share of it with the hours wanted. [(Field, text)]."""
    from .. import solarclearing

    names = ("dark blue", "light blue", "yellow", "red")
    lo, parts = 0.0, []
    for (below, _rgb), name in zip(solarclearing.SUN_CLASSES, names, strict=True):
        parts.append(f"{lo:g} h and more: {name}" if below > 24 else f"{'under' if lo == 0 else f'{lo:g} to'} "
                     f"{below:g} h: {name}")  # fmt: skip
        lo = below
    out = [(Field("sun_map_legend", "", "note", "", group=SUN_MAP_GROUP),
            "Hours of direct sun a day. " + "; ".join(parts).capitalize())]  # fmt: skip
    if hours is not None and len(hours):
        import numpy as np

        h = np.asarray(hours, float)
        share = float((h >= wanted - 1e-9).mean()) * 100.0
        out.append((Field("sun_map_numbers", "", "note", "", group=SUN_MAP_GROUP),
                    f"Least {h.min():.1f} h, average {h.mean():.1f} h, most {h.max():.1f} h a day; {share:.0f}% "
                    f"of it has {wanted:g} h or more"))  # fmt: skip
    return out


FIELDS["Clearing"] = (
    Field("ClearingPhase", "Created in", "choice", "The phase it is cleared in: what it clears is gone from then on"),
    # 0.93.0 (Fen 261217): Solar Clearing, the trees cut to let the sun in
    Field("Kind", "Kind", "choice", "Area: the plants of the types ticked whose trunk is inside are removed. "
          "Solar: Ridge works out the trees, inside or out, that keep the sun off it, and the ones ticked are cut",
          choices=(("area", "Area"), ("solar", "Solar"))),
    *(Field(f"Clear{t}", label, "bool", f"Remove the {label[7:]} whose trunk is inside, and the point clouds' "
            f"{veg} vegetation there", depends="Kind=area") for t, (label, veg) in _CLEARS.items()),
    # 0.105.22 (Fen 261222: "an optional pulldown to either shrinkwrap the mesh to the ground, or have it be free
    # floating, so I can move it to a roof. Shrinkwrap by default"; "select the individual Blender face of a building
    # and use that as the clearing ... one or more faces")
    Field("Placed", "Placed", "choice", "Where the sun is wanted: on the ground (its outline draped on it), free "
          "floating (level, at its Elevation), or on faces selected in Blender (a roof's, for solar panels: the "
          "faces' own slope; their building is not counted as their shade). Its trees are worked out at Refresh",
          choices=(("ground", "Draped on the ground"), ("float", "Free floating"),
                   ("faces", "From selected faces (Blender)")), depends="Kind=solar"),
    Field("Elevation", "Elevation", "float", "The height it floats at (the project's own heights)", min=-100000.0,
          max=100000.0, step=1.0, decimals=2, unit="L", depends="Kind=solar&Placed=float"),
    # 0.105.43 (Fen 261223: "a pull down before the options with the way it's done now, and then also your
    # alternative versions"; "the options as they exist now are available by default. And the pilldown can replace
    # the options as we have had them with the alternate options")
    Field("Measure", "Measure", "choice", "How the sun wanted is measured. Hours of sun: so many hours of direct "
          "sun a day, each hour the same (as it always was; for plants). Solar access: the share of the sun's "
          "energy that reaches it, an hour near noon counting for more than one near sunrise (for solar panels: "
          "installers ask for 75 to 80%)", choices=MEASURES, depends="Kind=solar"),
    Field("FromMonth", "From", "choice", "The first month the sun is wanted there", choices=_MONTH_CHOICES,
          depends="Kind=solar"),
    Field("ToMonth", "To", "choice", "The last month the sun is wanted there (to before from: over the new year)",
          choices=_MONTH_CHOICES, depends="Kind=solar"),
    # 0.105.40 (Fen 261223: "there is the 'hours of the sun' and then there is the sun from and to. Are these two
    # separate options that need a toggle between them? If so, can you add that?"): one or the other
    Field("SunBy", "Sun by", "choice", "How the sun wanted is said: so many hours a day, taken round solar noon "
          "(when the sun is highest), or from one hour of the day to another", choices=SUN_BY,
          depends="Kind=solar&Measure=hours"),
    Field("SunHours", "Hours of sun", "float", "The hours of direct sun a day wanted there, on average over those "
          "months, over all of it; taken round solar noon (6 h: 9 to 3)", min=0.0, max=24.0, step=0.5,
          decimals=1, unit="h a day", depends="Kind=solar&Measure=hours&SunBy=hours"),
    # 0.105.15 (Fen 261222: "an option for a time of day window")
    Field("FromHour", "Sun from", "float", "The sun is wanted from this hour of the day (0: from sunrise). Solar "
          "time: 12 is the sun due south, up to about an hour from the clock's", min=0.0, max=24.0, step=0.5,
          decimals=1, unit="h", depends="Kind=solar&Measure=hours&SunBy=window"),
    Field("ToHour", "Sun to", "float", "The sun is wanted to this hour of the day (24: to sunset). Solar time",
          min=0.0, max=24.0, step=0.5, decimals=1, unit="h", depends="Kind=solar&Measure=hours&SunBy=window"),
    # 0.105.43: measured as solar access
    Field("AccessTarget", "Solar access wanted", "float", "The share of the sun's direct energy that should reach "
          "it over those months, the clearing as a whole. Trees are cut, the one that takes the most first, until "
          "it has that much; a tree that shades it only early or late may stand", min=0.0, max=100.0, step=5.0,
          decimals=0, unit="%", depends="Kind=solar&Measure=access"),
    Field("AccessSurface", "Falling on", "choice", "The surface the energy is reckoned on: the clearing's own "
          "plane (a roof's faces, or the ground's slope: for panels that lie in it), level ground (a garden), or a "
          "surface that always faces the sun (all of the beam)", choices=ACCESS_SURFACES,
          depends="Kind=solar&Measure=access"),
    Field("Weather", "Sky", "choice", "What sky the energy is reckoned under. Clear sky: no clouds, from the sun's "
          "height alone (needs nothing). The site's weather: its real mean beam by month and hour, so a month of "
          "afternoon cloud counts for less; fetched once (Get the site's weather) from NASA POWER, or from NREL's "
          "typical year with a free key of your own. What is asked of them is the site's latitude and longitude, "
          "rounded to a hundredth of a degree", choices=WEATHERS, depends="Kind=solar&Measure=access"),
    Field("NrelKey", "NREL key", "str", "Your own key for NREL's data (free: developer.nlr.gov/signup). Kept on "
          "this computer, never in the project", depends="Kind=solar&Measure=access&Weather=nrel"),
    # 0.105.40 (Fen 261223: "under can there be a 'Secondary' Carrot, that has those same five features... and they
    # dont impact the clearing or the solar banana, but they draw a separate second preview line"): looked at only
    # 0.105.45 (Fen 261223: "the line that I was looking for was the one on the ground, not the solar banana ...
    # Might as well keep the banana as a separate toggle since its already built")
    Field("ShowSecondary", "Show its line on the ground", "bool", "Draw, on the ground, the limit of what would be "
          "cleared were the sun wanted these months and hours instead: a second line beside the clearing's own "
          "limit, in purple. Worked out at Refresh. Looked at only: nothing is cleared by it",
          depends="Kind=solar", group=SECONDARY_GROUP),
    Field("ShowSecondaryBanana", "Show its banana's lines", "bool", "Draw the sun's path for these months and hours "
          "as a second set of lines in the sky, in purple. Looked at only: the solar banana stays the clearing's",
          depends="Kind=solar", group=SECONDARY_GROUP),
    Field("SecFromMonth", "From", "choice", "The Secondary line's first month", choices=_MONTH_CHOICES,
          depends="Kind=solar", group=SECONDARY_GROUP),
    Field("SecToMonth", "To", "choice", "The Secondary line's last month (to before from: over the new year)",
          choices=_MONTH_CHOICES, depends="Kind=solar", group=SECONDARY_GROUP),
    Field("SecSunBy", "Sun by", "choice", "The Secondary line's sun: so many hours a day round solar noon, or from "
          "one hour of the day to another", choices=SUN_BY, depends="Kind=solar", group=SECONDARY_GROUP),
    Field("SecSunHours", "Hours of sun", "float", "The Secondary line's hours of sun a day, round solar noon",
          min=0.0, max=24.0, step=0.5, decimals=1, unit="h a day", depends="Kind=solar&SecSunBy=hours",
          group=SECONDARY_GROUP),
    Field("SecFromHour", "Sun from", "float", "The Secondary line's sun from this hour of the day (solar time)",
          min=0.0, max=24.0, step=0.5, decimals=1, unit="h", depends="Kind=solar&SecSunBy=window",
          group=SECONDARY_GROUP),
    Field("SecToHour", "Sun to", "float", "The Secondary line's sun to this hour of the day (solar time)",
          min=0.0, max=24.0, step=0.5, decimals=1, unit="h", depends="Kind=solar&SecSunBy=window",
          group=SECONDARY_GROUP),
    # 0.105.21 (Fen 261222: "checkboxes to toggle each one of these on and off individually ... next to each other
    # just above the solar banana checkbox")
    # (0.105.23, Fen 261222: "the 'trees limit' toggles have no actual information": one row, each box named)
    # 0.105.45 (Fen 261223: "that gradation in preview rail lines of different colors")
    Field("ShowSteps", "Limits: Steps of solar access", "bool", "A line on the ground for each of 100, 90, 80 and "
          "70% solar access: the limit of what would be cut to reach it, each in its own color (red, orange, yellow, "
          "green) and labeled. Worked out at Refresh, with the same trees in the same order as the clearing's own. "
          "Looked at only: what is cut is what Solar access wanted asks", depends="Kind=solar&Measure=access"),
    Field("ShowTreeLimit", "Limits: Trees", "bool", "The limit of clearing round the trees it cuts (orange), drawn "
          "or not", depends="Kind=solar"),
    Field("ShowCloudLimit", "Limits: Point cloud", "bool", "The limit of clearing round the points it takes out of "
          "the point clouds (blue), drawn or not", depends="Kind=solar", beside="ShowTreeLimit"),
    # 0.105.15 (Fen 261222: "a toggle called 'show solar banana'")
    Field("ShowBanana", "Show solar banana", "bool", "The part of the sky the sun crosses in those months, seen "
          "from the clearing. Blender: the sun's whole path down to the clearing as a see-through shape, from every "
          "side of its outline (a tree whose crown is in it is cut), with an arc a month and a line an hour. QGIS: "
          "the same flat on the map: a line a month, a line an hour, and one line round all of it. Solar time: noon "
          "is the sun due south, up to about an hour from the clock's. Measured by solar access it is the whole "
          "day's, and Blender draws it strong where the sun gives the clearing the most energy and faint where it "
          "gives little (early, late, low in winter)", depends="Kind=solar"),
    # 0.105.19 (Fen 261222: "trees that land in it should be cut"; those off the property never were, until now)
    Field("KeepOff", "Keep trees off the property", "bool", "On: trees in the sun's way that stand outside the "
          "property line are left (and listed). Off: every tree in the sun's path is cut, whoever's it is",
          depends="Kind=solar"),
    # 0.105.17 (Fen 261222: "Hours-of-sun heat map ... by day, or cumulative over the period, or option for both?")
    Field("SunMap", "Shown", "choice", "The hours of direct sun a day drawn over the clearing, in four "
          "colors (under 4 h dark blue, 4 to 6 light blue, 6 to 8 yellow, 8 and more red): on average over its "
          "months, or in the month the season's slider is in. Made from its last work-out: quick, the trees as "
          "simple crowns", choices=(("", "Off"), ("period", "Over its months"), ("month", "In the season's month")),
          depends="Kind=solar", group=SUN_MAP_GROUP),
    Field("SunMapOver", "Map over", "choice", "The clearing, or the whole site: the property's outline (else the "
          "project area), for this clearing's months and time of day. The whole site takes a little longer the "
          "first time (its text says how fine it is)",
          choices=(("", "The clearing"), ("site", "The whole site (the property)")), depends="Kind=solar",
          group=SUN_MAP_GROUP),
    Field("SunMapHow", "Map made", "choice", "Quick: from its last work-out, the trees as simple crowns that let a "
          "little sun through; both apps. Exact: Blender follows each ray through the view as it is drawn (every "
          "tree's and building's own mesh, nothing let through, what is hidden not counted), so it shows the view "
          "as it is now; QGIS shows the quick one",
          choices=(("quick", "Quick (simple crowns)"), ("exact", "Exact (the view's meshes; Blender)")),
          depends="Kind=solar", group=SUN_MAP_GROUP),
    Field("ShowCrowns", "Show trees as the sun sees them", "bool", "Each tree in the sun's way drawn as the simple "
          "crown the work-out uses (an egg from three tenths of its height to its top, as wide as its spread): red "
          "the ones cut, green the ones kept. To check sizes and places against the trees themselves",
          depends="Kind=solar"),
    Field("SunMapCut", "Map shows", "choice", "The map with the trees it cuts gone, or as the clearing is now",
          choices=(("after", "With the trees cut"), ("before", "As it is now")), depends="Kind=solar",
          group=SUN_MAP_GROUP),
    Field("TreeHeight", "Tree height", "float", "QGIS's flat solar banana: its month and hour lines are "
          "where a tree this tall stands to be in the sun's way (0: the banana's own reach)",
          min=0.0, max=10000.0, step=10.0, decimals=0, unit="L", depends="Kind=solar"),
    # 0.105.20 (Fen 261222: "lets put an 'advanced tab' under clearing where these colors and the label sizes can be
    # changed. Also put the banana reach there too"; "make the solar banana reach 750 feet by default")
    Field("Reach", "Banana reach", "float", "How far the sun's path goes from the clearing, along a ray. It is "
          "drawn, cuts trees and clears point clouds this far. 0: 750 ft", min=0.0, max=10000.0, step=50.0,
          decimals=0, unit="L", depends="Kind=solar", group=CLEARING_ADVANCED),
    Field("BananaSummer", "Summer color", "color", "The solar banana's color at the summer solstice; the months "
          "between it and the winter one are colored between the two", depends="Kind=solar",
          group=CLEARING_ADVANCED),
    Field("BananaWinter", "Winter color", "color", "The solar banana's color at the winter solstice",
          depends="Kind=solar", group=CLEARING_ADVANCED),
    Field("LabelSize", "Label size", "float", "The solar banana's month and hour labels, as a percentage of the "
          "size of the other labels: 100 the same, 300 three times as large (25 to 1000)", min=25.0, max=1000.0,
          step=25.0, decimals=0, unit="%", depends="Kind=solar", group=CLEARING_ADVANCED),
    # 0.105.15 (Fen 261222: "show the trees cleared under a caret ... a toggle under the caret at the top which
    # shows the trees, and then you can select which to keep there"), both kinds
    Field("ShowTrees", "List the trees", "bool", "Each tree it clears as a button: press one to keep that tree, "
          "again to cut it", group=CLEARED_GROUP),
)  # fmt: skip
CLEARED_MOST = 150  # buttons at most (a clearing over a forest: the first this many, and how many more said)


def _cleared_fields(el, rows) -> list:
    """The Trees cleared caret: its switch, then (when on) a button a tree. rows: [(action, label)]."""
    from .. import clearing

    show_f = FIELDS["Clearing"][-1]
    on = clearing.trees_listed(el)
    out = [(show_f, on)]
    if on:
        out += [
            (Field(a, label, "button", show_f.tip, group=CLEARED_GROUP), None) for a, label in rows[:CLEARED_MOST]
        ]
        if len(rows) > CLEARED_MOST:
            out.append((Field("cleared_more", "", "note", "", group=CLEARED_GROUP),
                        f"… and {len(rows) - CLEARED_MOST} more, not listed"))  # fmt: skip
    return out


# 0.105.17 (Fen 261222: "turn their process on and off ... like terrain operations"): a clearing's switch, by state
# 0.105.29 (Fen 261222: "normal car or personal truck, and then a fire truck ... where do you propose to put this
# vehicle": Lib › Vehicles, and a Vehicle on each Alignment, shown with the rail preview)
FIELDS["AlignmentVehicle"] = (
    Field("Vehicle", "Vehicle", "choice", "The vehicle this Alignment is checked for (Lib › Vehicles): with the rail "
          "preview on, the ground its body covers driven along the line is drawn, and where it leaves the travelled "
          "way or the line turns tighter than it steers is said. Nothing is graded from it",
          choices=(("", "None"),)),
    Field("Turnaround", "Add a turnaround", "choice", "A turnaround at the end of the line, as the fire codes draw "
          "them (International Fire Code, Appendix D): added as a hardscape Area of its own, to move and reshape. A "
          "dead end over 150 ft needs one",
          choices=(("", "Choose one to add…"),)),
)  # fmt: skip
FIELDS["Vehicle"] = (
    Field("length", "Length", "float", "The vehicle's whole length, bumper to bumper", min=0.1, max=1000.0,
          step=1.0, decimals=1, unit="L"),
    Field("width", "Width", "float", "The width of its body, mirrors left out", min=0.1, max=100.0, step=0.5,
          decimals=1, unit="L"),
    Field("wheelbase", "Wheelbase", "float", "Front axle to rear axle", min=0.1, max=1000.0, step=1.0, decimals=1,
          unit="L"),
    Field("front", "Front overhang", "float", "How far its body reaches ahead of its front axle", min=0.01,
          max=100.0, step=0.5, decimals=1, unit="L"),
    Field("inside", "Inside radius", "float", "The tightest turn it makes: the radius its inside rear sweeps. A fire "
          "apparatus's is the local fire official's (commonly 28 ft)", min=0.1, max=1000.0, step=1.0, decimals=1,
          unit="L"),
    Field("outside", "Outside radius", "float", "The tightest turn it makes: the radius its outside front corner "
          "sweeps (a fire apparatus's commonly 48 ft)", min=0.1, max=1000.0, step=1.0, decimals=1, unit="L"),
)  # fmt: skip


def vehicle_options(project, ident) -> OptionsView | None:
    """Lib › Vehicles: one vehicle's lengths, and what its tightest turn comes to."""
    from .. import vehicles

    v = vehicles.get(project, ident)
    if v is None:
        return None
    view = OptionsView(length=unit_text(project))
    view.fields = [(f, v[f.key]) for f in FIELDS["Vehicle"]]
    u = unit_text(project)
    view.lines = [f"The middle of its front axle turns no tighter than {vehicles.min_front_radius(v):.0f} {u}",
                  "Set on an Alignment (its options, Vehicle) and shown with the rail preview"]  # fmt: skip
    return view


def alignment_vehicle_fields(project, el) -> list:
    """The Vehicle of an Alignment, and (when it has one) Add a turnaround: [(field, value)]."""
    from .. import vehicles

    vehicle_f, turn_f = FIELDS["AlignmentVehicle"]
    every = tuple((v["id"], v["name"]) for v in vehicles.vehicles(project))
    mine = vehicles.of(el)
    choices = (("", "None"), *every) + (() if not mine or mine in dict(every) else ((mine, "(removed from Lib)"),))
    out = [(replace(vehicle_f, choices=choices), mine)]
    if mine:
        out.append((replace(turn_f, choices=(("", "Choose one to add…"), *vehicles.TURNAROUNDS)), ""))
    return out


FIELDS["ClearingBuffer"] = (
    Field("HardscapeBuffer", "Buffer", "float", "Experimental. This clearing follows a hardscape: its outline is the "
          "hardscape's and this much more on every side, made again at every Refresh",
          min=0.0, max=1000.0, step=1.0, decimals=1, unit="L"),
)  # fmt: skip
FIELDS["ClearingOn"] = (
    Field("SwitchedOn", "On", "bool", "Off: it clears nothing in this iteration (its outline, settings and trees "
          "worked out are kept). Each iteration has its own clearings, switches and order. From the next "
          "Refresh"),
)  # fmt: skip


def clearing_items(project) -> list:
    """The clearings: each its phase in the first column, what it clears after its name."""
    from .. import clearing, phases

    names = {p["id"]: p["name"] for p in phases.phases(project)}
    out = []
    for el in clearing.all_clearings(project):
        # (0.105.18: its switch as the row's checkbox, as a terrain operation's)
        it = Item(el.GlobalId, el.Name or "Clearing", clearing.enabled(project, el),
                  names.get(clearing.phase_of(el), "?"), "clearing")  # fmt: skip
        it.renamable = True
        kinds = clearing.types_of(el)
        it.note = ", ".join(kinds) if kinds else "Nothing"
        if clearing.kind_of(el) == clearing.KIND_SOLAR:  # (0.93.0)
            n = len(clearing.cuts(el))
            it.note = f"Solar: {n} tree{'s' if n != 1 else ''} cut"
        if not clearing.enabled(project, el):  # (0.105.17)
            it.note = f"Off ({it.note})"
        out.append(it)
    return out


def clearing_options(project, guid) -> OptionsView:
    """A clearing's phase and the types it clears; what it removes, said."""
    from dataclasses import replace

    from .. import clearing, phases

    el = project.model.by_guid(guid)
    v = OptionsView(length=unit_text(project))
    phase_f, kind_f, *rest = FIELDS["Clearing"][:-1]  # (the last: Trees cleared's switch, added below)
    type_fs = [f for f in rest if f.key.startswith("Clear")]
    v.fields = [(FIELDS["ClearingOn"][0], clearing.enabled(project, el)),
                (replace(phase_f, choices=tuple((p["id"], p["name"]) for p in phases.phases(project))),
                 clearing.phase_of(el)), (kind_f, clearing.kind_of(el))]  # fmt: skip
    if clearing.follows(el):  # (0.105.28, experimental: its outline is a hardscape's, this much wider)
        v.fields.append((FIELDS["ClearingBuffer"][0], clearing.buffer_of(project, el)))
    if clearing.kind_of(el) == clearing.KIND_SOLAR:
        return _solar_options(project, el, v, [f for f in rest if not f.key.startswith("Clear")])
    kinds = clearing.types_of(el)
    v.fields += [(f, f.key[len("Clear") :] in kinds) for f in type_fs]
    n, canopy = clearing.cleared(project, el)
    area = clearing.outline(el).area
    u = unit_text(project)
    v.lines = [f"Removes {n} plant{'s' if n != 1 else ''} (their canopy {canopy:,.0f} sq {u} at maturity) "
               f"over {area:,.0f} sq {u}",
               "Point clouds: the vegetation inside is not drawn from its phase on"]  # fmt: skip
    v.buttons.append(("habitat_effect", LABELS["habitat_effect"]))  # (0.47)
    guarded = sum(1 for p, _k in clearing.plants_inside(project, el) if clearing.protected(p))
    if guarded:  # (0.105.44: its protected plants: left standing whatever its lists say)
        v.lines.append(f"{guarded} protected plant{'s' if guarded != 1 else ''} inside it (never cut): left standing")
    v.fields += _cleared_fields(el, [(f"clear_keep:{p.GlobalId}",
                                      f"Protected: {p.Name}" if clearing.protected(p)
                                      else f"{'Kept' if keep else 'Cut'}: {p.Name}")
                                     for p, keep in clearing.plants_inside(project, el)])  # fmt: skip
    return v


def _solar_options(project, el, v, fields) -> OptionsView:
    """A solar clearing (0.93.0): its months and hours, what it found, and Work out again (0.105.15: worked out by
    itself when what it asks changes; its trees counted, and listed under Trees cleared when asked). Fen 261217:
    trees off the property are said (cut too, unless Keep trees off the property)."""
    from .. import clearing, solarclearing, sunenergy

    s = clearing.solar_settings(el)
    which, after = clearing.sun_map_of(el)
    s = {
        **s,
        "KeepOff": clearing.keeps_neighbours(el),
        "Reach": s.get("Reach") or solarclearing.reach(project, el),
        **clearing.banana_style(el),
        "ShowBanana": clearing.banana_shown(el),
        "Placed": clearing.placed(el),
        "Elevation": (clearing.plane_of(el) or (0.0, 0.0, 0.0))[2] if clearing.placed(el) == "float" else 0.0,
        "ShowTreeLimit": clearing.limits_shown(el)["trees"],
        "ShowSteps": clearing.steps_shown(el),
        "ShowCloudLimit": clearing.limits_shown(el)["cloud"],
        "SunMap": which,
        "SunMapCut": "after" if after else "before",
        "ShowCrowns": clearing.crowns_shown(el),
        "SunMapHow": "exact" if clearing.sun_map_exact(el) else "quick",
        "SunMapOver": clearing.sun_map_over(el),
        # (0.105.40: the Secondary sun: its own months and hours, looked at only)
        "ShowSecondary": clearing.secondary_shown(el),
        "ShowSecondaryBanana": clearing.secondary_banana_shown(el),
        **{clearing.SEC + k: val for k, val in clearing.secondary_settings(el).items()},
        **clearing.energy_settings(el),  # (0.105.43: its measure, and what its energy is reckoned with)
        "NrelKey": sunenergy.nrel_key(),
    }
    s["BananaSummer"], s["BananaWinter"] = s.pop("Summer"), s.pop("Winter")
    s["LabelSize"] = round(float(s["LabelSize"]) * 100.0)  # (0.105.23: shown as a percentage)
    v.fields += [(f, str(s[f.key]) if f.type == "choice" else s[f.key]) for f in fields]
    v.lines = solarclearing.lines(project, el)
    if s["Measure"] == "access" and s["Weather"] != sunenergy.CLEAR:  # (0.105.43: the site's weather, fetched once)
        v.lines.append(sunenergy.weather_said(project, s["Weather"]))
        v.buttons.append(("solar_weather", "Get the site's weather"))
    if clearing.placed(el) == "faces":  # (0.105.22: the faces given by the button, in Blender)
        v.buttons.append(("clearing_faces", "Use selected faces"))
        if clearing.plane_of(el) is None:
            v.lines.insert(0, "No faces yet: select a roof's faces in Blender's view, then Use selected faces (until "
                           "then it lies on the ground)")  # fmt: skip
    # (0.105.16, Fen 261222: "Why does it still have the 'work out again' button?": worked out whenever what it asks
    # changes and at Refresh; no button. The action stays, for a script.)
    cut = set(clearing.cuts(el))
    found = clearing.found(el)
    if found:
        # (0.105.15, Fen 261222: one line; the trees themselves under Trees cleared, when asked)
        off = sum(1 for t in found if t.get("off"))
        gone = sum(1 for t in found if t.get("off") and t["key"] in cut)
        v.lines.append(f"{len(found)} tree{'s' if len(found) != 1 else ''} in the way; {len(cut)} cut"
                       + (f" ({off} stand off the property, {gone} of them cut)" if off else ""))  # fmt: skip
    rows = []
    by_energy = solarclearing.said_measure(el) == "access"  # (0.105.43: what each takes, as it was worked out)
    for t in found:  # (the most hours first)
        away = " (off the property)" if t.get("off") else " (never cut: its own mark)" if t.get("never") else ""
        word = "Cut" if t["key"] in cut else "Kept"
        takes = f"{t['hours'] * 100:.1f}% of its energy" if by_energy else f"{t['hours']:.1f} h a day"
        rows.append((f"solar_cut:{t['key']}", f"{word}: {t['name']}, {takes}{away}"))
    v.fields += _cleared_fields(el, rows)
    return v


def solar_cut_key(action: str) -> str:
    """The tree a solar clearing's button cuts or keeps ("" for another button)."""
    return action[len("solar_cut:") :] if action.startswith("solar_cut:") else ""


# ---------- soils (0.27, Fen 261204; ridge_core.soils) ----------

PIT_HORIZONS = 6  # horizon slots a test pit's options show
SOIL_SWITCHES = ("soil_crossings", "soil_colour_cuts")  # view settings both apps have (Blender: the skirt too)
SOIL_SHOW = ("soil_lines", "soil_labels")  # 0.31 (Fen 261205): just under Soils' own checkbox, both apps


def soil_items(project) -> list[Item]:
    """The soil units (the biggest first), then the test pits."""
    from .. import soils

    acre = 43560.0 * soils._ft(project) ** 2
    found = []
    for el in soils.units(project):
        area = soils._area_of(el)
        a = float(area.area) if area is not None else 0.0
        it = Item(el.GlobalId, el.Name or "Soil", None, f"{a / acre:.2f} ac", "soil_unit")
        it.note = "Survey"
        found.append((-a, it))
    out = [it for _a, it in sorted(found, key=lambda x: x[0])]
    for el in soils.pits(project):
        it = Item(el.GlobalId, el.Name or "Test pit", None, "", "test_pit", renamable=True)
        it.note = "Test pit"
        out.append(it)
    return out


def soil_options(project, guid) -> OptionsView:
    """A soil unit: what the survey says, in lines. A test pit: its horizons to type in (each a
    name and the depth of its bottom), and where water and rock were met."""
    from .. import soils

    el = project.model.by_guid(guid)
    col = soils.column_of(el)
    v = OptionsView(length=unit_text(project))
    if col.source != "pit":
        return v  # (0.31: what the survey says is in Info, at the bottom: soil_info)
    hz = col.horizons
    for k in range(1, PIT_HORIZONS + 1):
        h = hz[k - 1] if k - 1 < len(hz) else None
        if h is None and k - 1 > len(hz):
            break  # (one empty slot after the last, to add the next)
        v.fields.append((Field(f"Horizon{k}", f"Horizon {k}", "str", "What it is: its name and texture as you "
                               "would write them (\"A dark loam\", \"Dense till\"). Empty: no such horizon"),
                         h.label if h else ""))  # fmt: skip
        v.fields.append((Field(f"Horizon{k}Bottom", "down to", "float", "The depth of its bottom, below the "
                               "ground", min=0.0, max=200.0, step=0.5, decimals=1, unit="L", beside=f"Horizon{k}"),
                         float(h.bottom) if h else 0.0))  # fmt: skip
    v.fields.append((Field("WaterTable", "Water met at", "float", "The depth at which water stood in the pit. "
                           "0: none met", min=0.0, max=200.0, step=0.5, decimals=1, unit="L"),
                     float(col.water or 0.0)))  # fmt: skip
    v.fields.append((Field("Restriction", "Rock or hardpan at", "float", "The depth at which the digging stopped "
                           "on rock or a hard layer. 0: none met", min=0.0, max=200.0, step=0.5, decimals=1,
                           unit="L"), float(col.rock or 0.0)))  # fmt: skip
    v.fields.append((Field("RestrictionKind", "It was", "choice", "Bedrock ends the layer cake; anything else is "
                           "drawn as a line through it", depends="Restriction",
                           choices=(("Bedrock", "Bedrock"), ("Dense till", "Dense till"), ("Hardpan", "Hardpan"))),
                     col.rock_kind or "Bedrock"))  # fmt: skip
    return v


def soil_info(project, guid, said) -> list:
    """Soils › Info (0.31, Fen 261205: "put all the soils text information at the bottom under a caret
    called Info"): the picked soil unit's or test pit's lines, then what the grading cuts (said)."""
    from .. import soils

    out = []
    el = project.model.by_guid(guid) if guid else None
    col = soils.column_of(el) if el is not None else None
    if col is not None:
        out.append(f"{el.Name or 'Soil'}:")
        if col.source == "pit":
            out.append("Replaces the soil survey's horizons for the soil unit it stands in")
        out += col.said(project)
    return out + list(said or [])


def soil_key_fields(project) -> list:
    """Soils › Key (0.31): [(Field, "#rrggbb")] one a color the soils use, in the order drawn."""
    from .. import soils

    out = []
    for name, rgb, what in soils.key(project):
        tip = {"group": "Every horizon of this kind (its first letter): set one color for them all",
               "horizon": "This horizon alone (Detailed): its own color over its group's",
               "ground": "Drawn where there is no horizon",
               "line": "A line drawn over the ground or the section"}[what]  # fmt: skip
        # (a horizon's own row: "keyd:", shown under Detailed)
        out.append((Field(f"{'keyd' if what == 'horizon' else 'key'}:{name}", name, "colour", tip), soils._hex(rgb)))
    return out


def pit_column_with(project, el, key, value):
    """A test pit's column with one option changed (what soils.set_pit takes)."""
    from .. import soils

    col = soils.column_of(el)
    if key == "WaterTable":
        col.water = float(value) if float(value) > 0 else None
    elif key == "Restriction":
        col.rock = float(value) if float(value) > 0 else None
        col.rock_kind = col.rock_kind or "Bedrock"
    elif key == "RestrictionKind":
        col.rock_kind = str(value)
    elif key.startswith("Horizon"):
        k = int("".join(c for c in key if c.isdigit())) - 1
        hz = [[h.label, h.bottom] for h in col.horizons]
        while len(hz) <= k:
            hz.append(["", (hz[-1][1] if hz else 0.0) + 1.0 * soils._ft(project)])
        if key.endswith("Bottom"):
            hz[k][1] = float(value)
        else:
            hz[k][0] = str(value).strip()
        hz = [h for h in hz if h[0]]
        col.horizons, top = [], 0.0
        for name, bottom in hz:  # top down: each starts where the one above ends
            bottom = max(float(bottom), top + 0.05)
            col.horizons.append(soils.Horizon(name, top, bottom))
            top = bottom
    else:
        raise KeyError(key)
    return col


# ---------- section views (0.26, Fen 261204; ridge_core.sectionviews) ----------

SECTION_APP_BUTTONS = {  # what only one app can do with a section, after the buttons both have
    "qgis": ("section_redraw", "section_profile"),
    "blender": (),  # (0.29: Cut in viewport and View section camera are switches among its options)
}


# ---------- phases and design states as lists (0.45, Fen 261210) ----------

PHASE_FIELDS = (
    Field("date", "Date", "str", tip="The phase's date (YYYY-MM-DD), kept for the time slider"),
    Field(
        "start",
        "Starts from",
        "choice",
        tip="The ground this phase's operations grade from: the survey (the "
        "DEM), "
        "or the starting or ending terrain of an earlier phase",
    ),  # (its choices: start_choices)
)


FIELDS["Phase"] = PHASE_FIELDS  # (Blender makes its option properties from FIELDS)


def phase_items(project, sid) -> list[Item]:
    """The phases in time order; the tick is the phase shown (only one)."""
    from .. import phases, regrade

    shown = phases.phase_of_state(project, sid)
    stale = regrade.stale(project)
    out = []
    for p in phases.phases(project):
        out.append(
            Item(
                p["id"],
                p["name"],
                p["id"] == shown,
                phases.phase_date(project, p["id"]),
                "phase",
                renamable=True,
                error="Out of date: Refresh rebuilds its terrain" if p["id"] in stale else "",
            )
        )
    return out


def state_items(project, sid) -> list[Item]:
    """The shown phase's design states: its Base, then each iteration with those made from it under it
    (indented); the tick is the state shown."""
    from .. import phases, states

    pid = phases.phase_of_state(project, sid)
    out = []
    for st, depth in states.tree(project, pid):
        out.append(
            Item(
                st["id"],
                st["name"],
                st["id"] == sid,
                "",
                "state",
                renamable=depth > 0,
                prefix=("    " * (depth - 1) + "↳ ") if depth else "",
            )
        )
    return out


def phase_options(project, pid) -> OptionsView:
    from .. import phases

    v = OptionsView(length=unit_text(project))
    date, start = PHASE_FIELDS
    v.fields.append((date, phases.phase_date(project, pid)))
    v.fields.append((replace(start, choices=tuple(start_choices(project, pid)), tip=TIPS["start"]),
                     phases.phase(project, pid)["start"]))  # fmt: skip
    n = len(phases.states_of(project, pid))
    v.lines.append(f"{n} iteration{'s' if n != 1 else ''} (the list below)")
    return v


def state_options(project, sid) -> OptionsView:
    from .. import states

    v = OptionsView(length=unit_text(project))
    reg = {s["id"]: s for s in states.states(project)}
    me = reg.get(sid)
    if me is None:
        return v
    if me["parent"] is None:
        v.lines.append("The Base: the phase's design. Iterations are copies of it to try changes in.")
        return v
    v.lines.append(f"Made from: {reg[me['parent']]['name']}" if me["parent"] in reg else "")
    if me.get("empty"):
        v.lines.append("Started empty: none of the phase's own elements")
    v.buttons.append(("promote", LABELS["promote"]))
    return v


# ---------- spot elevations (0.45, Fen 261210; ridge_core.spots) ----------

_TIED_TIP = "Free: where you put it. On a vertex or station: it follows that point of a terrain operation"
SPOT_FIELDS = (
    Field("tied", "Placed", "choice", tip=_TIED_TIP,
          choices=(("free", "Free point"), ("vertex", "On a vertex"), ("station", "On a station"))),
    Field("op", "Terrain operation", "choice", depends="tied=vertex|station", tip="The Area or Alignment it is on"),
    Field("at", "Vertex or station", "choice", depends="tied=vertex|station", tip="The vertex (V1, V2 …) or "
          "station of the Area or Alignment the spot follows"),
    Field("decimals", "Decimals", "int", min=0, max=3, step=1, decimals=0, tip="Decimal places in the elevation"),
)  # fmt: skip


FIELDS["Spot"] = SPOT_FIELDS


def spot_items(project, sid, placed=None) -> list[Item]:
    from .. import spots

    placed = spots.place(project, sid) if placed is None else placed
    return [
        Item(
            p.guid, p.name, None, p.text or "–", f"spot_{p.tied}", error=p.problem, renamable=True, note="", prefix=""
        )  # fmt: skip
        for p in placed
    ]


def spot_options(project, sid, guid) -> OptionsView:
    from .. import grading, spots, stations

    v = OptionsView(length=unit_text(project))
    s = spots.Spot.get(project, guid)
    prm = s.params
    tied, op_f, at_f, dec = SPOT_FIELDS
    v.fields.append((tied, prm["tied"]))
    ops = [(el.GlobalId, f"{grading.tag_of(el)} {el.Name or ''}".strip())
           for el in grading.elements(project, sid=sid)]  # fmt: skip
    v.fields.append((replace(op_f, choices=tuple(ops)), prm["op"]))
    ats = []
    if prm["op"]:
        el = spots._operation(project, prm["op"], sid)
        if el is not None:
            if prm["tied"] == spots.VERTEX:
                ats = [(vid, f"V{k + 1}") for k, vid in enumerate(stations.vertex_ids(el))]
            elif prm["tied"] == spots.STATION:
                ats = [(st.key, st.ident + (f" {st.name}" if st.name else "")) for st in stations.layout(project, el)
                       .stations]  # fmt: skip
    v.fields.append((replace(at_f, choices=tuple(ats)), prm["at"]))
    v.fields.append((dec, int(prm["decimals"])))
    p = spots.place(project, sid, [s])[0]
    if p.text:
        v.lines.append(f"Elevation {p.text} {unit_text(project)}" + (f" at {p.what}" if p.what else ""))
    if p.problem:
        v.lines.append(p.problem)
    return v


# ---------- dimensions and leaders (0.105.36, Fen 261223; ridge_core.annotate) ----------

_NOTE_SIZE = Field("NoteSize", "Text size", "float", "The height of its text on the ground, as CAD's model-space "
                   "text: it is drawn that size at any zoom. About 1.5 ft reads well at 1\" = 20'", min=0.01,
                   max=1000.0, step=0.25, decimals=2, unit="L")  # fmt: skip
FIELDS["Dimension"] = (
    Field("DimStyle", "Measures", "choice", "Aligned: along the line between its two points, at any angle. "
          "Horizontal or Vertical: only that part of the distance (east-west, north-south)",
          choices=(("aligned", "Aligned"), ("horizontal", "Horizontal"), ("vertical", "Vertical"))),
    Field("DimOffset", "Offset", "float", "How far its line stands off its points: positive to the left of the "
          "first point looking at the second (above, for Horizontal; right, for Vertical), negative the other side",
          min=-1e5, max=1e5, step=0.5, decimals=2, unit="L"),
    Field("DimUnits", "Units", "choice", "What its distance is written in, whatever the project's units are",
          choices=(("project", "Project units"), ("ft_in", "Feet and inches"), ("ft", "Decimal feet"),
                   ("in", "Inches"), ("m", "Metres"), ("cm", "Centimetres"), ("mm", "Millimetres"))),
    Field("DimDecimals", "Precision", "int", "Decimal places. For Feet and inches: 0 rounds to the inch, 1 to the "
          "half inch, 2 the quarter, 3 the eighth, 4 the sixteenth", min=0, max=4, step=1, decimals=0),
    _NOTE_SIZE,
    Field("DimEnds", "Ends", "choice", "What is drawn where its line meets each extension line",
          choices=(("arrow", "Arrows"), ("tick", "Ticks"), ("dot", "Dots"))),
    Field("DimText", "Text", "str", "Leave empty for the distance. Typed text is written in its place; <> in it "
          "stands for the distance (\"<> clear\", \"<> typ.\")"),
)  # fmt: skip
FIELDS["Leader"] = (
    Field("LeaderText", "Text", "str", "What the leader says, beside its landing line"),
    _NOTE_SIZE,
    Field("LeaderEnds", "End", "choice", "What is drawn at the point",
          choices=(("arrow", "Arrow"), ("dot", "Dot"), ("none", "None"))),
)  # fmt: skip
NOTE_LISTS = {"dimensions": "dimension", "leaders": "leader"}  # each list's kind (annotate.DIMENSION, LEADER)


def note_items(project, sid, kind, placed=None) -> list[Item]:
    from .. import annotate

    placed = annotate.place(project, sid, kind) if placed is None else placed
    return [
        Item(
            p.guid,
            p.name,
            None,
            (p.text or "–") if kind == annotate.DIMENSION else "",
            kind,
            error=p.problem,
            renamable=True,
            note="",
            prefix="",
        )  # fmt: skip
        for p in placed
    ]


def note_options(project, sid, guid) -> OptionsView:
    from .. import annotate

    v = OptionsView(length=unit_text(project))
    n = annotate.Note.get(project, guid)
    prm = n.params
    if n.kind == annotate.DIMENSION:
        style, off, units, dec, size, ends, text = FIELDS["Dimension"]
        v.fields += [(style, prm["style"]), (off, float(prm["offset"])), (units, prm["units"]),
                     (dec, int(prm["decimals"])), (size, float(prm["size"])), (ends, prm["ends"]),
                     (text, str(prm["text"] or ""))]  # fmt: skip
    else:
        text, size, ends = FIELDS["Leader"]
        v.fields += [(text, str(prm["text"] or "")), (size, float(prm["size"])), (ends, prm["ends"])]
    p = annotate.place(project, sid, n.kind, [n])[0]
    if p.problem:
        v.lines.append(p.problem)
    elif n.kind == annotate.DIMENSION:
        v.lines.append(f"{p.text} ({p.value:.3f} {unit_text(project)} in plan)")
    tied = [k for k in ("a", "b") if k in prm and prm[k]["tied"] != annotate.FREE]
    if p.what:
        v.lines.append(f"Snapped: {p.what}. It follows the design")
    elif not p.problem:
        v.lines.append("Free: it stays where it was put")
    v.buttons = [(f"{n.kind}_again", LABELS[f"{n.kind}_again"])]
    if tied:
        v.buttons.append(("note_free", LABELS["note_free"]))
    return v


# ---------- habitat pattern (0.47; ridge_core.habitat) ----------

HABITAT_SETTINGS = "settings"
FIELDS["Habitat"] = (
    Field("EdgeDepth", "Edge depth", "float", "Interior begins this far in from a woodland's edge (edge effects "
          "reach tens of metres: NOAA 57185, northeastern US)", 0, 2000, 5, 0, unit="ft"),
    Field("Years", "Years after the phase", "float", "The cover as grown this many years after the phase (its "
          "plants by their growth)", 0, 200, 1, 0, unit="yr"),
    Field("CanopyHeight", "Canopy from", "float", "Trees at least this tall are canopy; smaller ones and shrubs "
          "are shrub cover", 0, 200, 1, 0, unit="ft"),
    Field("Gap", "Close canopy gaps under", "float", "Gaps between crowns narrower than this don't split a patch",
          0, 200, 1, 0, unit="ft"),
    Field("Reach", "Corridors within", "float", "Patches this near each other are linked by a corridor (unless "
          "another patch lies between)", 0, 5000, 10, 0, unit="ft"),
    Field("CorridorWidth", "Corridor width", "float", "The narrowest a continuous corridor can be and still count as "
          "one (narrower: stepping stones); also what it crosses is measured over this width", 1, 1000, 5, 0,
          unit="ft"),
    Field("PoolLayer", "Vernal pools", "choice", "The context layer holding the vernal pools (points or outlines)"),
)  # fmt: skip


def habitat_items(project, hv) -> list[Item]:
    """The Habitat Pattern list: its settings first, then the woodland patches, the corridors, the vernal pools."""
    from .. import habitat

    out = [Item(HABITAT_SETTINGS, "Settings and summary", None, "", "habitat_settings")]
    if hv is None:
        return out
    for p in hv["patches"]:
        out.append(Item(p.ident, f"Woodland: interior {p.interior_ac:,.2f} ac ({p.interior_share:.0%})", None,
                        f"{p.area_ac:,.2f} ac", "patch", tag=p.ident))  # fmt: skip
    for c in hv.get("corridors") or []:
        what = "Pool link" if c.ident.startswith("P") else "Corridor"
        out.append(Item(c.ident, f"{what} {c.a} to {c.b}: {habitat.CORRIDOR_KINDS[c.kind].lower()}", None,
                        f"{c.quality}, {c.length_ft:,.0f} ft", "corridor", tag=c.ident,
                        error="" if c.quality != "Poor" else "; ".join(c.why)))  # fmt: skip
    for q in hv["pools"]:
        bad = sum(1 for _r, ok, _w in q.checks if not ok)
        out.append(Item(q.ident, q.name, None, "✓ all" if not bad else f"✗ {bad}", "pool", tag=q.ident,
                        error="" if not bad else f"{bad} of Calhoun & Klemens's checks not met"))  # fmt: skip
    return out


def habitat_options(project, ident, hv) -> OptionsView:
    from .. import context_read, habitat

    v = OptionsView(length=unit_text(project))
    if ident == HABITAT_SETTINGS:
        st = habitat.settings(project)
        for f in FIELDS["Habitat"]:
            if f.key == "PoolLayer":
                f = replace(f, choices=(("", "None"), *((n, n) for n in context_read.layers(project))))
            v.fields.append((f, st[f.key]))
        v.lines = list(hv["lines"]) if hv is not None else ["Not worked out yet: Work out again"]
        v.buttons.append(("habitat_work_out", LABELS["habitat_work_out"]))
        return v
    if hv is None:
        return v
    p = next((x for x in hv["patches"] if x.ident == ident), None)
    if p is not None:
        v.lines = [f"Area {p.area_ac:,.2f} ac; interior {p.interior_ac:,.2f} ac ({p.interior_share:.0%})",
                   f"Shape: compactness {p.compactness:.2f} (1: a circle), {p.elongation:.1f} times as long as "
                   "wide",
                   "Compact keeps interior; long and thin is all edge (Forman, Land Mosaics 1995)"]  # fmt: skip
        lengths = habitat.edge_lengths(project, (hv.get("edges") or {}).get(p.ident, []))
        total = sum(lengths.values()) or 1.0
        v.lines.append("Edge: " + ", ".join(f"{k} {ft_:,.0f} ft ({ft_ / total:.0%})" for k, ft_ in lengths.items()))
        v.lines += [f"  {t}" for t in habitat.EDGE_KINDS.values()]
        return v
    c = next((x for x in hv.get("corridors") or [] if x.ident == ident), None)
    if c is not None:
        v.lines = habitat.corridor_lines(c)
        return v
    q = next((x for x in hv["pools"] if x.ident == ident), None)
    if q is not None:
        v.lines = habitat.pool_lines(q)
    return v


def work_area_items(project) -> list[Item]:
    """The work areas (0.44, Fen 261210): each with its area; its tick says it is the one used (only one is)."""
    from .. import workarea

    used = workarea.active_id(project)
    out = []
    for a in workarea.areas(project):
        size = workarea.area_text(project, a["geom"]) if a["geom"] is not None else "unreadable"
        out.append(
            Item(
                a["id"],
                a["name"],
                a["id"] == used,
                size,
                "work_area",
                renamable=True,
                error="" if a["geom"] is not None else "This outline couldn't be read: make it again",
            )
        )
    return out


def section_items(project) -> list[Item]:
    from .. import report
    from ..sectionviews import SectionLine

    return ordered(
        project,
        "sections",
        [Item(d.guid, d.name, None, report.station(d.length), "section", renamable=True)
         for d in SectionLine.all(project)],
    )  # fmt: skip


def section_options(project, guid, sid=None, app="qgis", cutting=False, camera=False, exact=True) -> OptionsView:
    """A section line's settings and what can be done with it. cutting: this one is cutting the
    3D views now (Blender: its button says Stop)."""
    from ..sectionviews import SectionLine

    d = SectionLine.get(project, guid)
    prm = d.params
    v = OptionsView(length=unit_text(project))
    # 0.29 (Fen 261205): the depth just under the list; then Flip section, Cut in viewport and View section
    # camera as switches, in that order; the drawing's own settings and its button last, under a caret
    from ..sectionviews import NOT_SHOWN, RIGHT, TREES

    depth, flip, cut_f, exact_f, cam, against, exag, scale, bar, trees, height, vbar, marks = FIELDS["Section"]
    v.fields = [(depth, float(prm["depth"])), (flip, prm["facing"] == RIGHT)]
    if app == "blender":
        # 0.58.0 (Fen 261213: "This can really just be on at all times, and removed as a toggle, thats the point of
        # the main toggle"): no Cut in viewport; Section Views on cuts at the section whose dot is on
        del cut_f
        v.fields += [(cam, bool(camera)), (exact_f, bool(exact))]
        g, go, gd = FIELDS["SectionGhost"]  # (0.96.0: what the cut takes away, faintly; 0.98.0: how far beyond)
        v.fields += [(g, bool(prm.get("ghost", False))), (go, float(prm.get("ghost_opacity", 20.0))),
                     (gd, float(prm.get("ghost_depth", 50.0)))]  # fmt: skip
        # 0.34 (Fen 261207): the line's height and the view's scale bar, under Advanced
        v.fields += [(height, float(prm.get("line_height", 0.5))), (vbar, bool(prm.get("view_bar", True))),
                     (marks, str(prm.get("view_bar_marks") or "0, 25, 50, 100"))]  # fmt: skip
    choices = (("", "As Show cut and fill"),)
    if sid is not None:
        choices = tuple(analysis_against_choices(project, sid))
    choices = ((NOT_SHOWN, "Not shown"), *(c for c in choices if c[0] != NOT_SHOWN))
    have = {c for c, _l in choices}
    v.fields += [
        (replace(against, choices=choices), prm["against"] if prm["against"] in have else NOT_SHOWN),
        (exag, float(prm["exaggeration"])),
        (scale, f"{float(prm.get('scale') or 0.0):g}"),
        (bar, bool(prm.get("scale_bar", True))),
        (replace(trees, choices=TREES), prm.get("trees") or "profile"),
        # (0.105.54, Fen 261224: the sheet it is made on; a PDF and a DXF, each saved where it is chosen)
        (Field("paper", LABELS["section_paper"], "choice", TIPS["section_paper"], choices=SECTION_PAPERS,
               group=SECTION_DRAWING), prm.get("paper") or SECTION_PAPERS[1][0]),
        (Field("section_pdf", LABELS["section_pdf"], "button", TIPS["section_pdf"], group=SECTION_DRAWING), None),
        (Field("section_dxf", LABELS["section_dxf"], "button", TIPS["section_dxf"], group=SECTION_DRAWING), None),
    ]  # fmt: skip
    v.buttons = [(b, LABELS[b]) for b in SECTION_APP_BUTTONS.get(app, ())]
    return v


FIELDS["SectionGhost"] = (  # 0.96.0 (Fen 261219): as a plan's (Blender)
    Field("ghost", "Show the rest", "bool", "What the section's cut takes away still drawn, faintly, over it "
          "(Blender)"),
    Field("ghost_opacity", "Its opacity (%)", "float", "How strongly the rest is drawn over the section (0 to 100)",
          0.0, 100.0, 5.0, 0, depends="ghost"),
    # 0.98.0 (Fen 261220: "it should only show it on the other side of the section line to a certain depth on the
    # other side, that has an input. Not everywhere else")
    Field("ghost_depth", "Its depth", "float", "How far beyond the section line the rest is drawn (between the "
          "line's two ends); nothing past it", 0.0, 1e5, 5.0, 1, depends="ghost", unit="L"),
)  # fmt: skip

PHASE_KEY = "ItsPhase"  # (0.105.54) the option, in an item's settings, for the phase it is in ("Created in")
# 0.105.55 (Fen 261224: every list of built things has "their first input be name, second be 'Created in', and
# third be 'Demolished In'"): the three options' keys, the same in every list (`HostSession.life_fields`)
NAME_KEY, DEMOLISHED_KEY = "ItsName", "ItsDemolished"
NEVER = "never"  # Demolished in: never
LIFE_KEYS = (NAME_KEY, PHASE_KEY, DEMOLISHED_KEY)
SECTION_DRAWING = "Section drawing"
from ..svgpage import PAPERS as _PAPERS  # noqa: E402
from ..svgpage import paper_label as _paper_label  # noqa: E402

SECTION_PAPERS = tuple((n, _paper_label(n)) for n, _w, _h in _PAPERS)  # (0.105.54) the sheets a section's PDF takes
SECTION_ADVANCED = "Advanced (Section)"  # (0.34) Blender's view: the line's height and its scale bar
FIELDS["Section"] = (
    Field("depth", "Depth", "float", "How much of the site beyond the line is shown: a band this wide. The plants "
          "and objects within it stand behind the cut. 0: everything beyond the line", min=0.0, max=1e5, step=5.0,
          decimals=1, unit="L"),
    Field("flip", "Flip section", "bool", "Look at the cut from the other side of its line"),
    Field("cut", "Cut in viewport", "bool", "Cut the model at the section line: the terrain, hardscape and soil "
          "end on it as one solid, and what stands on the viewer's side is hidden"),
    Field("exact", "Exact cut", "bool", "On: the model is really sliced on the section, a clean solid with soil "
          "on every side (worked out again a moment after each move). Off: a draft cut that follows at once "
          "and drops whole triangles, for a very large terrain"),
    Field("camera", "View section camera", "bool", "Look through an orthographic camera square to the cut, seeing "
          "as far as the section's depth"),
    Field("against", "Cut/Fill", "choice", "The terrain drawn dashed under or over the ending terrain, with the cut "
          "and fill between them. Not shown: the ending terrain alone", group=SECTION_DRAWING,
          choices=(("none", "Not shown"),)),
    Field("exaggeration", "Heights times", "float", "Heights drawn this many times the lengths in the section "
          "drawing (1: true to scale)", min=0.1, max=20.0, step=0.5, decimals=1, group=SECTION_DRAWING),
    Field("scale", "Scale", "choice", "The drawing's scale on its 17 x 11 in sheet, in the project's units to an "
          "inch; Fit to the sheet: as large as fits", group=SECTION_DRAWING, unit="L",
          choices=(("0", "Fit to the sheet"), *((f"{x:g}", f"1 in = {x:g}") for x in (5, 10, 20, 30, 40, 50, 60,
                                                                                     100, 200)))),
    Field("scale_bar", "Scale bar", "bool", "A scale bar under the section", group=SECTION_DRAWING),
    Field("trees", "Trees", "choice", "Plants drawn as each species' outline (Profile), or with their leaves and "
          "bark (Textured)", group=SECTION_DRAWING, choices=(("profile", "Profile"), ("textured", "Textured"))),
    Field("line_height", "Line height", "float", "How far above the highest ground under it the section line is "
          "drawn in the 3D view (move the line up or down in the view and this follows)", -1e4, 1e4, 1.0, 1,
          group=SECTION_ADVANCED, unit="L"),
    Field("view_bar", "Scale bar in the view", "bool", "A scale bar beside the cut's right-hand end, in the 3D view",
          group=SECTION_ADVANCED),
    Field("view_bar_marks", "Scale bar marks", "str", "Where the view's scale bar is marked, in the project's "
          "units, from 0 (for example 0, 25, 50, 100)", group=SECTION_ADVANCED, depends="view_bar"),
)  # fmt: skip


BALANCE_GROUP = "Balance within box"  # its own sub-section, Balance Cut and Fill Volumes (0.22)
FROM_SELECTION = "selection"
FROM_LAYER = "layer:"
FROM_CHOICES = {"area_from": "polygon", "baseline_from": "line", "bal_box_from": "polygon"}


def from_choices(project, want: str, now: str) -> tuple:
    """An Area / Baseline / Box pulldown's choices (0.22, Fen 261203): what is set now, From selection,
    then each Ridge context layer holding polygons (want "polygon") or lines ("line")."""
    out = [("", now), (FROM_SELECTION, "From selection")]
    for name in context_layers_of(project, want):
        out.append((FROM_LAYER + name, f"Layer: {name}"))
    return tuple(out)


def context_layers_of(project, want: str) -> list[str]:
    """Ridge context layers whose features are polygons ("polygon") or lines ("line")."""
    from .. import context_read as context

    kinds = {"polygon": ("Polygon", "MultiPolygon"), "line": ("LineString", "MultiLineString", "LinearRing")}[want]
    out = []
    for name in context.layers(project):
        els = context.features(project, name)
        g = next((context.feature_geometry_map(project, el) for el in els[:1]), None) if els else None
        if g is not None and g.geom_type in kinds:
            out.append(name)
    return out


def without_group(view, group):
    """view with group's fields left out (the analyses list leaves Balance to its own sub-section)."""
    return replace(view, fields=[(f, v) for f, v in view.fields if f.group != group])


# 0.105.23 (Fen 261222: "the name and type should be at the top of the options under the list, and not inside 'plant
# visualization'"): a species' Name and Type, drawn just under the list in both apps; the rest in Plant Visualization
SPECIES_TOP = ("Name", "RidgeType")


def only_keys(view, keys):
    """view with only the fields of these keys, in their order there (nothing else of the item's)."""
    return OptionsView(fields=[(f, v) for f, v in view.fields if f.key in keys], length=view.length)


def without_keys(view, keys):
    """view with the fields of these keys left out (drawn elsewhere)."""
    return replace(view, fields=[(f, v) for f, v in view.fields if f.key not in keys])


def only_group(view, group):
    """view with only group's fields (its section drawn on its own), nothing else of the item's."""
    return OptionsView(fields=[(replace(f, group=""), v) for f, v in view.fields if f.group == group],
                       length=view.length)  # fmt: skip


@dataclass
class OptionsView:
    """What an app shows for the selected item: fields (with values), text lines, buttons."""

    fields: list = field(default_factory=list)  # [(Field, value)]
    summary: list = field(default_factory=list)  # info text shown above the fields (a TIN's inputs)
    lines: list = field(default_factory=list)  # info text
    buttons: list = field(default_factory=list)  # [(action id, label)]
    buttons_top: list = field(default_factory=list)  # [(action id, label)] before the fields (0.33: an assembly's)
    sublist: str = ""  # a list of the item's own under its options ("stations" for a Linear)
    more_sublists: tuple = ()  # more lists of its own under the first (0.33.4: a Linear's "vertices")
    sublist_titles: dict = field(default_factory=dict)  # a list's own title where not LABELS' (0.80.0: TIN On Sides)
    disabled: set = field(default_factory=set)  # fields shown greyed: worked out, not typed (Fen 261122)
    length: str = "ft"  # the project's length unit, shown after length fields' labels (field_label)


def operation_options(project, sid, guid) -> OptionsView:
    """Fields and info for an operation, as its kind describes them (kinds.OperationKind.options)."""
    from .. import kinds, operations

    el = project.model.by_guid(guid)
    v = OptionsView(length=unit_text(project))
    kind = kinds.operation(el)
    if kind is None:
        return v
    kind.options(project, el, sid, v)
    error = operations.info(project, el).get("error")
    if error:
        where = v.summary if v.summary else v.lines
        where.insert(min(1, len(where)), "Problem: " + error)
    return v


def set_operation_option(project, sid, guid, key, value):
    """Change one option of an operation in sid (its kind knows what the option means)."""
    from .. import kinds

    el = project.model.by_guid(guid)
    kind = kinds.operation(el)
    if kind is None:
        return el
    return kind.set_option(project, el, sid, key, value) or el


# ---------- objects (hardscape and entourage) ----------

FIELDS["Object"] = (
    Field(
        "kind",
        "Kind",
        "choice",
        "What it is. This sets its IFC class (a sign is an IfcSign, a fence an IfcRailing …); "
        "“Other” is always fine. Guessed from the name when the object is added.",
        choices=tuple(object_kinds()),
    ),
    Field("follow", "Follow ground", "bool", "Keep it on the terrain at every Refresh"),
)


def object_options(project, guid, sid=None) -> OptionsView:
    """The options of a hardscape or entourage object, the same in both apps (0.105.27: its Follow ground as the
    design state sid has it; its Kind is the object's own, the same in every state: it is its IFC class)."""
    from .. import objects

    el = project.model.by_guid(guid)
    kind, follow = FIELDS["Object"]
    v = OptionsView()
    v.fields = [(kind, objects.kind_of(el)), (follow, objects.follows_ground(el, project, sid))]
    v.lines = [f"Type: {objects.label_of(el)} ({el.is_a()})"]
    return v


def set_object_option(project, guid, key, value, sid=None):
    """Change one option of an object. Returns the element (a new handle if its kind, and so
    its IFC class, changed)."""
    from .. import objects

    el = project.model.by_guid(guid)
    if key == "kind":
        return objects.set_kind(project, el, str(value))
    if key == "follow":
        objects.set_follows_ground(project, el, bool(value), sid)
    return el


# ---------- plants (LandFX data, RDG request 0.7.0: the Botanical Name browser in both apps) ----------

FIELDS["PlantKind"] = (
    Field(
        "RidgeType",
        "Type",
        "choice",
        "Tree, Shrub, Forb (a flowering plant that isn't woody, ferns too) or Grass",
        choices=(
            ("Tree", "Tree"),
            ("Shrub", "Shrub"),
            ("Forb", "Forb"),
            ("Grass", "Grass"),
            ("Forest", "Forest (a mix of species)"),
        ),
    ),  # fmt: skip
    Field(
        "PlanSymbol",
        "Plan symbol",
        "choice",
        "How its plants are drawn in plan (QGIS): its outline seen from "
        "above, in scallops, with its main branches, with spokes, or a circle (Fen 261202)",
        choices=(
            ("outline", "Outline"),
            ("cloud", "Cloud"),
            ("branches", "Branches"),
            ("spokes", "Spokes"),
            ("circle", "Circle"),
        ),
    ),  # fmt: skip
)


def _life_field(key, tip_end="") -> Field:
    from ..plantlife import DATES, KEYS

    label, unit = KEYS[key]
    if unit == "colour":  # (Fen 261202: a colour picker)
        return Field(key, label, "color", f"{label}: the color of its flowers{tip_end}")
    if key in DATES:  # a month and day picker, no year (0.22, Fen 261203: "just a text box")
        return Field(key, label, "date", f"{label}: the day of the year (no year){tip_end}")
    if unit == "yr":
        return Field(key, label, "float", f"{label}, in years{tip_end}", 0, 1000, 1, 0, unit="yr")
    return Field(key, label, "float", f"{label}{tip_end}", 0, 1000, 0.5, 1, unit="L")


# a plant kind's sizes, ages and leaf dates (0.18.6, Fen 261130: Death and the leaf dates added;
# a value taken from its type's defaults says so; empty it to take the default again)
def _habit_field() -> Field:
    from ..plantlife import HABIT, HABITS

    return Field(HABIT, "Leaves", "choice", "Deciduous: its leaves come out and fall on the dates below. "
                 "Evergreen: leaves all year, no leaf dates or fall color", choices=HABITS)  # fmt: skip


_LEAFY = ("LeafOut", "LeafFall", "FallColour")  # shown for a deciduous plant only (0.81.0, Fen 261217)
FIELDS["Plant"] = tuple(
    _habit_field() if k == "LeafHabit" else replace(
        _life_field(k, " (from the LandFX schedule, or its type's default; change it here to keep it, empty it "
                       "for the default)"), depends="LeafHabit=deciduous" if k in _LEAFY else "")
    for k in ("MatureHeight", "MatureSpread", "MatureAge", "DeathAge", "PlantedHeight", "PlantedWidth", "PlantedAge",
              "LeafHabit", "LeafOut", "LeafFall", "FallColour", "BloomColour", "BloomStart", "BloomEnd",
              "FruitColour", "FruitStart", "FruitEnd")
)  # fmt: skip
DEFAULT_NOTE = " (default)"  # after the label of a value taken from the type's defaults


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def date_parts(value) -> tuple[int, int]:
    """A date field's value ("May 15", "0515" or "") as (month, day), (0, 0) when empty."""
    from .. import plantlife

    if not str(value or "").strip():
        return 0, 0
    mmdd = plantlife.parse_mmdd(value)
    if mmdd == plantlife.NO_DATE:  # (an evergreen's leaf dates)
        return 0, 0
    return int(mmdd[:2]), int(mmdd[2:])


def date_value(month: int, day: int) -> str:
    """A date field's value from a picker: "MMDD", or "" (month 0: none). The day is kept within its
    month (Feb 31 → Feb 28)."""
    import calendar

    month = int(month or 0)
    if not 1 <= month <= 12:
        return ""
    day = max(1, min(int(day or 1), calendar.monthrange(2001, month)[1]))
    return f"{month:02d}{day:02d}"


def life_fields(project, t) -> list:
    """The kind's sizes, ages and leaf dates: (field, value), a default one's label saying so."""
    from .. import plantlife

    out = []
    for f in FIELDS["Plant"]:
        v, from_default = plantlife.value(project, t, f.key)
        if f.key in plantlife.DATES:
            v = plantlife.mmdd_text(v)
        if from_default and v not in ("", None):  # (bloom and fruiting: empty unless given, no "(default)")
            f = replace(f, label=f.label + DEFAULT_NOTE)
        out.append((f, v))
    return out


DEFAULTS_TYPE = Field("DefaultsType", "Defaults for", "choice",
                      "The plant type (trees, shrubs, forbs or grasses) whose defaults are shown below: what a "
                      "plant of that type "
                      "takes when neither it nor its species says",
                      choices=(("Tree", "Trees"), ("Shrub", "Shrubs"), ("Forb", "Forbs"),
                               ("Grass", "Grasses")))  # fmt: skip


def type_defaults_options(project, kind) -> OptionsView:
    """Planting's Advanced (Fen 261130): a plant type's defaults, editable (kept in the IFC)."""
    from .. import plantlife

    kind = kind if kind in plantlife.TYPES else "Tree"
    v = plantlife.type_defaults(project, kind)
    view = OptionsView(length=unit_text(project))
    view.fields = [(DEFAULTS_TYPE, kind)]
    for f in FIELDS["Plant"]:
        val = plantlife.mmdd_text(v[f.key]) if f.key in plantlife.DATES else v[f.key]
        what = plantlife.KEYS[f.key][0] if f.key in plantlife.KEYS else f.label
        view.fields.append((replace(f, tip=f"{what}: what a {kind.lower()} takes when it "
                                             "doesn't say (empty: Ridge's default)"), val))  # fmt: skip
    view.fields += ground_fields(project, kind)  # (0.26: the ground treated round each, unless it says otherwise)
    return view


# The Plant library (Fen 261130): a plant kind's name and type, and (Blender) its models
LIBRARY_FIELDS = (
    Field("Name", "Name", "str", "The plant's name in Ridge (its LandFX symbol and botanical name stay)"),
)


FIELDS["PlantLibrary"] = LIBRARY_FIELDS

# The plant browser (0.23, Fen 261203; ridge_core.plantbrowser): its filter above the list, a plant's own
# planted size and date, the office library's folder
FIELDS["PlantFilter"] = (
    Field("PlantFind", "Find", "str", "Words in the botanical or common name, or the code (empty: all)"),
    Field("PlantOfType", "Type", "choice", "Narrows the list to one plant type (trees, shrubs, forbs or grasses); "
          "All types shows every plant",
          choices=(("all", "All types"), ("Tree", "Trees"), ("Shrub", "Shrubs"), ("Forb", "Forbs"),
                   ("Grass", "Grasses"))),
    Field("PlantShow", "Show", "choice", "Which plants the list shows. All plants: every one. Set by hand: those "
          "with values "
          "typed in. Needs information: those whose mature size or age isn't known yet. Selected: those selected on "
          "the map or in the view. New in this phase: planted in the phase shown. Edited plants: those with a value "
          "of their own (green)",
          choices=(("all", "All plants"), ("hand", "Set by hand"), ("missing", "Needs information"),
                   ("selected", "Selected"), ("new", "New in this phase"), ("edited", "Edited plants"))),
)  # fmt: skip
FIELDS["PlantOwn"] = (
    Field("PlantedSize", "Planted as", "str", "A size from the office library's As Planted Sizes (“15 gal.”, "
          "“2 in. cal.”): sets this plant's planted height and width. Empty: its species'"),
    Field("PlantedDate", "Planted on", "str", "The date this plant was planted, YYYY-MM-DD (empty: its phase's)"),
    # 0.105.17 (Fen 261222: "Protected trees. A 'never cut' mark on a plant")
    Field("NeverCut", "Protected (never cut)", "bool", "No clearing ever removes this plant: an Area clearing "
          "leaves it standing, a solar clearing lists it among those in the sun's way, says what keeping it costs "
          "and never cuts it. Marked in both apps by a ring round it"),
)  # fmt: skip
FIELDS["OfficeLibrary"] = (
    Field("LibraryFolder", "Folder", "str", "The office plant library's folder on the shared drive (its four "
          "tables: Species, As Planted Sizes, Growth Rates, Height and Width Reference). Chosen once on this "
          "computer, for both apps", buttons=(("library_choose", "…"),)),
    # 0.105.30 (Fen 261223: "an option to select a specific file path to it? Maybe a pulldown in the Lib asking if
    # its in the office folder or custom")
    Field("SymbolsFrom", "Plan symbols from", "choice", "Where the office's plan symbols for plants (QGIS) are "
          "read from: the style database in the office library's folder (or its Styles folder), or a file chosen "
          "on this computer",
          choices=(("office", "The office library's folder"), ("file", "A file I choose"))),
    Field("SymbolsFile", "File", "str", "The QGIS style database (.db) the plan symbols are read from. Chosen once "
          "on this computer, for both apps", buttons=(("symbols_choose", "…"),)),
)  # fmt: skip
FIELDS["PlantDefaults"] = (DEFAULTS_TYPE,)


# How a point cloud is shown (0.18.6, Fen 261130), kept in the IFC: which points are left out
# first, just under the list, then Points or Mesh and that one's settings
FIELDS["PointCloud"] = (
    Field("CullGround", "Leave out the ground", "bool",
          "Leave out the points within this distance of the terrain, above or below (the ground itself)"),
    Field("GroundDistance", "Within", "float", "How near the terrain (±) a point is left out", 0.0, 100.0, 0.25, 2,
          unit="L", depends="CullGround", beside="CullGround"),
    Field("CullAbove", "Leave out above", "bool", "Leave out the points higher than this over the terrain"),
    Field("AboveHeight", "Height", "float", "How high over the terrain a point is left out", 0.0, 10000.0, 5.0, 1,
          unit="L", depends="CullAbove", beside="CullAbove"),
    Field("CullBuildings", "Leave out buildings", "bool",
          "Leave out the points on every building standing in this phase, and within this distance of its footprint "
          "(in plan)"),
    Field("BuildingDistance", "Within", "float", "How far around a building's footprint a point is left out", 0.0,
          1000.0, 0.5, 2, unit="L", depends="CullBuildings", beside="CullBuildings"),
    Field("CullPlants", "Leave out plants", "bool",
          "Leave out the points in every tree's and shrub's crown (its spread today) and within this distance of it "
          "(in plan)"),
    Field("PlantDistance", "Within", "float", "How far around a plant's crown a point is left out", 0.0, 1000.0,
          0.5, 2, unit="L", depends="CullPlants", beside="CullPlants"),
    Field("ShowAs", "Show as", "choice",
          "Points: each point drawn; Mesh: the points made a volume and its surface a mesh (in Blender)",
          choices=(("points", "Points"), ("mesh", "Mesh"))),
    Field("PointSize", "Point size", "float", "How big each point is drawn (0: from the point spacing)", 0.0, 10.0,
          0.05, 3, unit="L", depends="ShowAs=points"),
    Field("VoxelSize", "Voxel size", "float", "The volume's cell: smaller is finer and slower", 0.01, 100.0, 0.1, 2,
          unit="L", depends="ShowAs=mesh"),
    Field("Radius", "Radius", "float", "How far each point reaches into the volume", 0.01, 100.0, 0.1, 2, unit="L",
          depends="ShowAs=mesh"),
    Field("Threshold", "Threshold", "float", "Where the surface is: lower is fuller", 0.0, 10.0, 0.05, 2,
          depends="ShowAs=mesh"),
    Field("MeshMaterial", "Material", "str", "A Blender material for the mesh (empty: the points' own colors)",
          depends="ShowAs=mesh"),
)  # fmt: skip


# How Blender draws a layer's lines (0.19, Fen 261201): QGIS's style by default, or its own (kept
# apart: QGIS never overwrites it, and it never goes to QGIS)
LINE_FIELDS = (
    Field("LineLook", "Line in Blender", "choice",
          "From QGIS: Blender draws the layer as QGIS styles it (each time QGIS saves). Own: its own color, "
          "width and dashes, in Blender only", choices=(("qgis", "From QGIS"), ("own", "Own"))),
    Field("LineColour", "Color", "color", "The line's color in Blender", depends="LineLook=own"),
    Field("LineWidth", "Width", "float", "The line's width, as on paper (QGIS's millimeters); Advanced's "
          "Line widths sets how wide that is in the 3D view", 0.0, 20.0, 0.05, 2, unit="mm", depends="LineLook=own"),
    Field("LineDash", "Dashes", "choice", "The line's pattern: Solid, Dashed, Dotted, Dash dot or Long dash; From "
          "QGIS keeps the pattern the layer has in QGIS", depends="LineLook=own",
          choices=(("solid", "Solid"), ("dash", "Dashed"), ("dot", "Dotted"), ("dashdot", "Dash dot"),
                   ("long", "Long dash"), ("custom", "From QGIS"))),  # (layerstyles.DASHES; 0.20.1: Blender's
    # list was empty, the choices only ever set per layer)
)  # fmt: skip


def _line_fields(project, role, default_colour="#000000", default_width=0.25):
    """The LINE_FIELDS with this layer's values: [(Field, value)], and a line saying what's drawn."""
    from dataclasses import replace

    from .. import layerstyles as ls

    look, own = ls.line_look(project, role)
    colour = ls.hex_colour(look.line) if look is not None and look.line is not None else default_colour
    width = look.width_mm if look is not None and look.width_mm else default_width
    dash = "solid"
    if look is not None and look.dash:
        dash = next((k for k, _l, d in ls.DASHES if d and tuple(round(x, 2) for x in d) ==
                     tuple(round(x, 2) for x in look.dash)), "custom")  # fmt: skip
    choices = tuple((k, label) for k, label, _d in ls.DASHES) + (
        (("custom", "From QGIS"),) if dash == "custom" else ()
    )
    fields = [
        (LINE_FIELDS[0], "own" if own else "qgis"),
        (LINE_FIELDS[1], colour),
        (LINE_FIELDS[2], round(float(width), 3)),
        (replace(LINE_FIELDS[3], choices=choices), dash),
    ]
    return fields


KEEP_BELOW = Field("KeepBelow", "Beneath the design", "bool", "Drawn under Ridge's own layers and hidden under the "
                   "hardscape, so the design is never covered by it (0.45; display only)")  # fmt: skip


# 0.105.23 (Fen 261222): shown through everything; how often its lines get a point on the ground
ALWAYS_ABOVE = Field("AlwaysAbove", "Always show above", "bool", "Drawn over everything, the trees and the ground "
                     "too, so it is never hidden (a property boundary under trees). Off: what stands in front of "
                     "it hides it. Display only")  # fmt: skip
RESAMPLE = Field("DrapeEvery", "Resample length", "float", "How often its lines get a point where Blender lays "
                 "them on the ground: shorter follows the ground more closely, longer is lighter to draw. 2 ft at "
                 "first", 0.1, 500.0, 1.0, 2, unit="L")  # fmt: skip
# (KEEP_BELOW with them: it was in no group, so Blender, which makes a control for each field listed here, never
# drew "Beneath the design" on a context layer or a linked drawing)
FIELDS["ContextShow"] = (KEEP_BELOW, ALWAYS_ABOVE, RESAMPLE)


def context_options(project, name, host="") -> OptionsView:
    """A context layer's options (0.19): how Blender draws its lines; 0.45: kept beneath the design; 0.105.23:
    always shown above, and its resample length under Dashes."""
    from .. import beneath

    role = f"context:{name}"
    v = OptionsView(length=unit_text(project))
    v.fields = (
        [(KEEP_BELOW, beneath.below(project, role)), (ALWAYS_ABOVE, beneath.above(project, role))]
        + list(_line_fields(project, role))
        + [(RESAMPLE, round(beneath.resample(project, role), 2))]
    )
    return v


FIELDS["LineStyle"] = LINE_FIELDS

# A linked CAD drawing (0.19, Fen 261201): what of it shows, and where it goes
CAD_FIELDS = (
    Field("ShowHatches", "Show hatches", "bool", "The drawing's hatches (off at first)"),
    Field("ShowAnnotations", "Show annotations", "bool", "Its text, dimensions and leaders (off at first)"),
    Field("OneColor", "All lines one color", "bool", "Every line, hatch and note of the drawing drawn in one "
          "color, whatever its layer's (Fen 261207); off: each keeps its own"),
    Field("OneColorValue", "Color", "color", "The one color of the drawing's lines (white at first)",
          depends="OneColor"),
    Field("Units", "Units", "choice", "What one unit of the drawing is. As the map: it is already in the project's "
          "coordinate system. Feet, US survey feet, Meters, Inches or Millimeters: converted from that unit",
          choices=(("map", "As the map"), ("ft", "Feet"),
          ("usft", "US survey feet"), ("m", "Meters"), ("in", "Inches"), ("mm", "Millimeters")),
          group="Placement"),
    Field("Crs", "Coordinate system", "str", "The drawing's coordinate system as an EPSG number (2249), if it isn't "
          "the project's; worked out in QGIS (its pyproj)", group="Placement"),
    Field("Rotation", "Turn", "float", "Then turned about the project's origin, anticlockwise", -360.0, 360.0, 0.1, 3,
          unit="°", group="Placement"),
    Field("ShiftX", "Shift east", "float", "Then moved east (map units)", -1e7, 1e7, 1.0, 3, unit="L",
          group="Placement"),
    Field("ShiftY", "Shift north", "float", "The drawing moved north by this much (map units; negative: south)",
          -1e7, 1e7, 1.0, 3, unit="L", group="Placement"),
)  # fmt: skip
FIELDS["CadLink"] = CAD_FIELDS
PLACEMENT_KEYS = ("Units", "Crs", "Rotation", "ShiftX", "ShiftY")


def cad_items(project, hidden=frozenset()) -> list[Item]:
    from .. import cad

    out = []
    for el in cad.links(project):
        n = len(cad.layer_names(project, el))
        it = Item(el.GlobalId, el.Name or "", None, f"{n}", "cad")
        it.shown = el.GlobalId not in hidden
        out.append(it)
    return ordered(project, "cad", out)


def cad_options(project, el) -> OptionsView:
    from .. import beneath, cad

    v = OptionsView(length=unit_text(project))
    prm = cad.params(el)
    v.fields = [(KEEP_BELOW, beneath.below(project, f"cad:{el.GlobalId}"))] + [(f, prm[f.key]) for f in CAD_FIELDS]
    v.lines = cad.summary(project, el)
    v.buttons = [("cad_reread", LABELS["cad_reread"])]
    v.sublist = "cad_layers"
    return v


def cad_layer_items(project, el) -> list[Item]:
    """A drawing's layers (Fen 261201: "the DWGs own layer in the settings below with an option to turn
    layers on and off"), each with what it has and its color."""
    from .. import cad

    hid = cad.hidden_layers(el)
    words = {cad.LINES: "lines", cad.HATCH: "hatch", cad.NOTES: "notes"}
    out = []
    for name, colour, _w, _d, kinds in cad.layer_names(project, el):
        it = Item(name, name, None, ", ".join(words[k] for k in (cad.LINES, cad.HATCH, cad.NOTES) if k in kinds),
                  "cad_layer")  # fmt: skip
        it.note = colour
        it.shown = name not in hid
        out.append(it)
    return out


def cad_layer_options(project, el, layer) -> OptionsView:
    from .. import cad

    v = OptionsView(length=unit_text(project))
    look = next((x for x in cad.layer_names(project, el) if x[0] == layer), None)
    if look is None:
        return v
    _n, colour, width, dash, _k = look
    v.lines = [f"In the drawing: {colour}, {width:g} mm" + (", dashed" if dash else "")]
    v.fields = _line_fields(project, f"cad:{el.GlobalId}:{layer}", colour, width)
    return v


POINT_CLOUD_IN_BLENDER = (
    "How it is drawn (leaving out the ground, points or a mesh, the point size) is set in "
    "Blender; QGIS draws the file as it is, styled in Layer Styling"
)


def point_cloud_options(project, el, drawn_here: bool = True) -> OptionsView:
    """drawn_here False (QGIS, 0.42; Fen 261209: "do they have any effect in QGIS? If not maybe they should be
    in blender only"): the settings of how it is drawn are left out, and a line says where they are."""
    from .. import pointclouds

    inf = pointclouds.info(el)
    v = OptionsView(length=unit_text(project))
    prm = pointclouds.view_params(el, project)
    v.fields = [(f, prm[f.key]) for f in FIELDS["PointCloud"]] if drawn_here else []
    v.lines = [f"{k}: {inf[k]}" for k in ("Name", "Date", "FileName", "PointCount", "Note") if inf.get(k)]
    if not drawn_here:
        v.lines.append(POINT_CLOUD_IN_BLENDER)
    # 0.105.49 (Fen 261224: "an option under point clouds to add polygon(s) that hide areas of the point cloud")
    hidden = pointclouds.hidden_said(project, el)
    if hidden:
        v.lines.append(hidden)
    v.buttons = [(a, LABELS[a]) for a in CLOUD_HIDE_ACTIONS[: 2 if not hidden else 4]]
    v.sublist = "cloud_hidden"  # (0.105.56: its hidden areas, a list of their own under a caret)
    return v


CLOUD_HIDE_ACTIONS = ("cloud_hide_draw", "cloud_hide_selected", "cloud_show_last", "cloud_show_all")


def plant_library_options(project, guid) -> OptionsView:
    from .. import plantbrowser, plants

    view = OptionsView(length=unit_text(project))
    t = None
    if guid and not str(guid).startswith(plantbrowser.TYPE_ROW):  # (0.83.0: a type's row in Lib › Plants is no plant)
        try:
            t = project.model.by_guid(guid)
        except RuntimeError:
            t = None
    if t is None:
        view.lines = ["Pick a plant in the list above"]
        return view
    from .. import plantmodels

    kind = plants.FOREST if plants.is_forest(t) else plants.plant_type(t)
    from .. import wind

    view.fields = [(LIBRARY_FIELDS[0], t.Name or ""), (FIELDS["PlantKind"][0], kind),
                   (WIND_TOLERANCE, wind.tolerance_of(t)),
                   (FIELDS["PlantKind"][1], plantmodels.plan_style(t))]  # fmt: skip
    if kind == plants.FOREST:  # 0.100.0 (Fen 261220); 0.102.0: its mix a list of its own (species, %)
        mix = plants.forest_mix(project, t)
        view.sublist = "forest_mix"
        view.buttons = [("forest_even", LABELS["forest_even"])] if mix else []
        each = f"Each of its plants drawn as one of these {len(mix)} species, the same one each time"
        view.lines = (
            [each + " (a Forest is trees to everything else: its own size and values)"]
            if mix
            else ["Its mix: + adds a species of the project, then its share (%) in the species' options"]
        )
    return view


FOREST_MIX_FIELDS = (
    Field(
        "plant",
        "Species",
        "choice",
        "A species of the project the Forest's plants are drawn as (a tree, shrub ... with its own model)",
    ),
    Field(
        "share",
        "Share",
        "float",
        "This species' share of the Forest's plants, in percent (the shares are of "
        "their total: 60, 20 and 20 are 60%, 20% and 20%)",
        0,
        100,
        5,
        1,
        unit="%",
    ),
)
# (0.105.23, Fen 261222: "When I select a tree under the lib > plants > forest, there is no setting below to select
# its percentage": its share was never drawn in Blender, which makes a control only for the fields listed here)
FIELDS["ForestMix"] = FOREST_MIX_FIELDS


def forest_mix_items(project, t) -> list[Item]:
    """A Forest's mix as a list (0.102.0, Fen 261220: "a list which allows you to select a species and a % of the
    total mix"): each species with its share, its % of the total, and how many plants are drawn as it."""
    from .. import plantareas, plants

    pairs = plants.forest_pairs(project, t)
    total = sum(float(s) for _g, s in pairs) or 1.0
    counts = plants.forest_counts(project, t)
    out = []
    for k, (g, s) in enumerate(pairs):
        it = Item(str(k), plantareas.plant_name(project, g), None, f"{100 * float(s) / total:.0f}%", "plant")
        it.note = f"{counts.get(g, 0):,} drawn"
        out.append(it)
    return out


def forest_mix_options(project, t, k) -> OptionsView:
    from .. import plants

    v = OptionsView()
    pairs = plants.forest_pairs(project, t)
    k = int(k)
    if not 0 <= k < len(pairs):
        return v
    choices = tuple(c for c in planting_area_plant_choices(project)[1:] if c[0] != t.GlobalId and not
                    plants.is_forest(project.model.by_guid(c[0])))  # fmt: skip
    v.fields = [(replace(FOREST_MIX_FIELDS[0], choices=choices), pairs[k][0]), (FOREST_MIX_FIELDS[1], pairs[k][1])]
    return v


def plant_items(project, sid, pid=None, browser=None) -> list[Item]:
    """The plants list (0.23, Fen 261203): Type ▸ Species ▸ Plant (ridge_core.plantbrowser), with how many
    of each are placed in this state and their status in phase pid; edited (locked) values show a lock."""
    from .. import plantbrowser

    return plantbrowser.items(project, sid, pid, browser)


def status_summary(counts) -> tuple:
    """A plant row's Status column and its hover text from {status: how many}: the one status when
    they share it ("New"), else "Mixed" with how many of each on hover."""
    from .. import plants

    counts = {k: n for k, n in (counts or {}).items() if n and k != plants.GONE}
    if not counts:
        return "", ""
    order = [s for s in plants.STATUSES if s in counts] + sorted(k for k in counts if k not in plants.STATUSES)
    tip = ", ".join(f"{counts[k]} {k}" for k in order)
    return (order[0] if len(order) == 1 else "Mixed"), tip


MIXED = "MIXED"  # the Status dropdown when the plants differ (choosing it changes nothing)


def plant_status_field():
    from .. import plants

    return Field(
        "PlantStatus",
        "Status",
        "choice",
        "The selected plants' status from this phase on (picking a plant in the list selects all of its plants; "
        "select fewer on the map or in the view to change only those): Existing, New, Kill (dead, staying) or "
        "Remove (taken out)",
        choices=((MIXED, "Mixed"), *((s, s) for s in plants.STATUSES)),
    )


FIELDS["PlantStatus"] = (plant_status_field(),)


# 0.105.23 (Fen 261222: "when I select an individual tree under the forest, it still doesnt give me the type option to
# change it to a tree (so that its not longer in the forest, in that case it should keep its species that was assigned
# to it in the forest) ... a pulldown for 'type' above the status")
FIELDS["PlantIn"] = (
    Field("PlantIn", "Type", "choice", "In a Forest: one of its mix, drawn as a species of it. Tree: a plant of a "
          "species of its own. A Forest's tree made a Tree keeps the species it was drawn as; a tree made Forest "
          "joins the project's Forest. With several plants picked, all of them",
          choices=(("forest", "Forest (one of its mix)"), ("own", "Its own species"))),
)  # fmt: skip


# 0.105.27 (Fen 261222: "Our firm has a styles database ... Id love for the way trees and plants are made visibile to
# use these"): a species' own choice among the office's plan symbols (QGIS draws with it); its choices are the
# symbols in the office's style database, so the field is offered only when there is one
FIELDS["OfficeSymbol"] = (
    Field("OfficeSymbol", "Office symbol", "choice", "The office's plan symbol its plants are drawn with in QGIS, "
          "sized to each crown: its kind's default, one chosen here, or none (Ridge's own plan symbol)",
          choices=(("", "By its kind (the office's default)"),)),
)  # fmt: skip


def office_symbol_field(t, folder):
    """(the field with the office's symbols as its choices, the species' own choice), or None with no database."""
    from .. import plansymbols

    choices = plansymbols.choices(folder)
    if not choices:
        return None
    mine = plansymbols.own(t)
    if mine and mine not in dict(choices):  # (one no longer in the database: said, not lost)
        choices = [*choices, (mine, f"{mine} (not in the office's database)")]
    return replace(FIELDS["OfficeSymbol"][0], choices=tuple(choices)), mine


def species_field(project, t, every=False) -> Field:
    """A plant's species in Bio (0.43): its name, with the pencil to Lib › Plants. every (0.102.0, one plant's
    row): every species of the project offered, so a plant can be moved to another (a Forest's tree to a Tree)."""
    from .. import plants
    from ..plantlibrary import species_name

    def name(x):
        return species_name(x) or x.Name

    def kind(x):  # (0.105.21: its type said, so a Forest's tree is seen to go to a Tree)
        return plants.FOREST if plants.is_forest(x) else plants.plant_type(x)

    others = sorted(plants.species_types(project).values(), key=lambda x: name(x).lower()) if every else [t]
    return Field("Species", LABELS["species"], "choice", TIPS["species_plant"] if every else TIPS["species"],
                 choices=tuple((x.GlobalId, f"{name(x)} ({kind(x)})" if every else name(x)) for x in others),
                 buttons=(("lib_species", LABELS["lib_species"]),))  # fmt: skip


def species_bio_options(project, guid, pid=None, sid=None) -> OptionsView:
    """A species' row in Bio › Planting (0.43, Fen 261209): its plants' status and the species, with its pencil;
    what the species is, in Lib › Plants."""
    full = plant_options(project, guid, pid, sid)
    t = project.model.by_guid(guid)
    view = OptionsView(length=full.length)
    # (0.105.21, Fen 261222: "when I select a tree in the forest, it doesnt give me the option to change its type to
    # tree ... there should be a pulldown for 'type' above the status": every species offered, its type said; it
    # moves the plants picked, as Status changes theirs)
    view.fields = [(species_field(project, t, every=True), guid)] + [x for x in full.fields
                                                                      if x[0].key == "PlantStatus"]  # fmt: skip
    view.lines = full.lines[:1] + ["Its sizes, ages, colors, ground and model: Lib › Plants (the pencil)"]
    view.buttons = []  # (0.83.0: LandFX's import and export in Planting › Advanced)
    return view


def species_items(project, search="", changed_only=False, lib=None, open_type=None, open_all=False) -> list:
    """Lib › Plants' rows: 0.83.0 (Fen 261217: "Can These Type settings also be in the List in Lib > Plants (make the
    list like the Plantings list)?"), Type ▸ Species as in Planting, each type its defaults; a species a row under
    its type, botanical name; a • on one with values set in this project; its standing against the office plant
    library in its hover text. open_type: the one type open (None: only the types; a search opens every type)."""
    from .. import plantbrowser, plantlibrary, plants

    words = [w for w in str(search or "").lower().split() if w]
    newer = {t.GlobalId for t, _k in plantlibrary.newer(project, lib)} if lib is not None else set()
    groups: dict = {}
    types = sorted(
        plants.species_types(project).values(), key=lambda t: (plantlibrary.species_name(t) or t.Name).lower()
    )
    for t in types:
        name = plantlibrary.species_name(t) or t.Name
        mine = plantbrowser.set_by_hand(project, t)
        if changed_only and not mine:
            continue
        if words and not all(w in f"{name} {t.Name}".lower() for w in words):
            continue
        kind = plants.list_type(t)  # (0.102.0: Forests a row of their own, first)
        it = Item(t.GlobalId, name, None, plantbrowser.TYPE_NAMES.get(kind, kind), "species")
        it.level = 1
        it.suffix = " •" if mine else ""
        tips = [
            "Values set in this project (•)" if mine else "Its values from the office library, LandFX or its type"
        ]
        if lib is not None:
            tips.append(
                "The office library has newer values"
                if t.GlobalId in newer
                else ("In the office library" if lib.find(name) is not None else "Not in the office library")
            )
        it.note_tip = "\n".join(tips)
        groups.setdefault(kind, []).append(it)
    out = []
    finding = bool(words) or bool(changed_only)
    first = (plants.FOREST, *plants.PLANT_TYPES)
    for kind in list(first) + sorted(k for k in groups if k not in first):
        members = groups.get(kind, [])
        if kind == plants.FOREST and not members:
            continue  # (no Forest yet: no row for it)
        if not members and finding:
            continue
        opened = finding or open_all or open_type == kind
        head = Item(plantbrowser.TYPE_ROW + kind, f"{plantbrowser.TYPE_NAMES.get(kind, kind)} ({len(members)} "
                    "species)", None, "", "plant_type")  # fmt: skip
        head.level, head.caret = 0, (("open" if opened else "closed") if members else "")
        head.note_tip = "Its defaults: what its species take when they don't say"
        out.append(head)
        if opened:
            out.extend(members)
    return out


def species_lib_options(project, guid, lib=None) -> OptionsView:
    """A species in Lib › Plants (0.43): every value of it (each saying where it comes from, gray where it is
    not its own, × to take one back), its ground, its model; Save to office and Update from office."""
    from .. import plantlibrary

    view = plant_options(project, guid)
    t = project.model.by_guid(guid)
    view.buttons = [b for b in view.buttons if b[0] == "unlock"]
    if lib is not None:
        view.buttons.append(("species_push", LABELS["species_push"]))
        if any(x.GlobalId == guid for x, _k in plantlibrary.newer(project, lib)):
            view.buttons.append(("species_pull", LABELS["species_pull"]))
            view.lines.append("The office plant library has newer values for it")
        elif lib.find(plantlibrary.species_name(t)) is None:
            view.lines.append("Not in the office plant library yet")
    return view


def plant_options(project, guid, pid=None, sid=None) -> OptionsView:
    from ..landfx import PlantData

    t = project.model.by_guid(guid)
    data = PlantData(project)
    v = data.values(t)
    view = OptionsView(length=unit_text(project))
    from .. import plants

    # its Status first, just under the list (Fen 261125: "a pulldown labelled status just below the list")
    if pid is not None:
        from collections import Counter

        counts = Counter(plants.statuses(project, list(plants.plants_of(project, t, sid)), pid).values())
        now, _tip = status_summary(counts)
        view.fields = [(FIELDS["PlantStatus"][0], now if now in plants.STATUSES else MIXED)]
    else:
        view.fields = []
    from .. import plantbrowser

    # each value says where it comes from; one set here has a × (0.23, Fen 261203)
    view.fields += plantbrowser.life_fields(project, t)  # (its name and type: the Plant library, 0.18.6)
    view.lines = [
        " · ".join(x for x in (str(v.get("Common") or ""), str(v.get("Code") or ""), t.Name) if x),
    ]
    lock = sorted(data.locked(t))
    if lock:
        view.lines.append("Edited here (kept when the schedule is imported again): " + ", ".join(lock))

    from .. import plantmodels  # 0.15: its Complex model (Blender) and the Simple one in the IFC

    pt = cached_pset(t, "Ridge_PlantType") or {}
    if plantmodels.has_model(t):
        ft = 0.3048 / project.length_unit.metres
        view.lines.append(
            f"Complex model: {float(pt.get('ModelHeight') or 0) / ft:.1f} ft tall, "
            f"{float(pt.get('ModelSpread') or 0) / ft:.1f} ft wide (the IFC has its Simple model)"
        )
    else:
        h = plantmodels.target_height(project, t) / (0.3048 / project.length_unit.metres)
        view.lines.append(
            f"No Complex model yet (in Blender: select one, then + Use selected; it is made {h:.0f} ft tall)"
        )
    # (picking a plant in the list selects its plants: Fen 261125, no "Select these plants"; their
    # status is the Status dropdown, not four buttons)
    view.buttons = []  # (0.83.0, Fen 261217: "The land fx import and export buttons should be under advanced")
    if lock:
        view.buttons.append(("unlock", "Unlock (take the schedule's values)"))
    return view


# ---------- Terrain Precision (Fen 0.9.0): the same fields for each mode and zone, in both apps


def precision_fields(zone) -> tuple:
    """The fields of one zone in Terrain Precision (Tolerance, Mesh type; the property's buffer)."""
    from ..terrain_display import BUFFER_TIP, MESH_TIP, MODES, SMOOTH_TIP, TOLERANCE_TIP

    out = (
        Field("mesh", "Mesh", "choice", MESH_TIP, choices=MODES),
        Field("tolerance", "Tolerance", "float", TOLERANCE_TIP, 0.01, 100.0, 0.25, 2, unit="L"),
        Field(
            "smoothing", "Smoothing", "float", SMOOTH_TIP, 0.0, 50.0, 0.5, 1, unit="L"
        ),  # (0.79.0: any mesh; 0 off)
    )
    if zone == "property":
        out += (Field("buffer", "Buffer around property line", "float", BUFFER_TIP, 0.0, 10000.0, 10.0, 1,
                      unit="L"),)  # fmt: skip
    return out


def one_line(lines) -> tuple[str, str]:
    """Several info lines as one (Fen 0.9.0: a TIN showed four): (the first, with "…" when there
    are more; all of them, for its hover text)."""
    lines = [str(x) for x in lines if str(x).strip()]
    if not lines:
        return "", ""
    return (lines[0] + ("  …" if len(lines) > 1 else "")), "\n".join(lines)


# ---------- hardscape (0.12, Fen 261123; docs/briefs: design-hardscape) ----------

HARDSCAPE_LAYERS = 3  # layer slots shown (top down); a layer set to "(none)" is left out
NO_LAYER = "(none)"


# (0.105.16) hardscape.HOLD_MODES, said here too so the panel needs no hardscape to be described (a test holds them
# to one another)
HOLD_MODES = (("wall", "Held by a retaining wall"), ("holds", "Holds its ground (a step)"),
              ("bends", "Bends to the ground"))  # fmt: skip


def _hardscape_fields() -> tuple:
    from ..hardscape import MATERIALS, SIDES

    mats = ((NO_LAYER, NO_LAYER), *((m, m) for m in MATERIALS))
    out = [
        Field("Follows", "Follows", "choice", "The Alignment or Area it follows (by its id), or its own line"),
        Field(
            "Width",
            "Width",
            "float",
            "0: the Alignment's cross-section width at each station (it changes with them); or a width of its own",
            0,
            500,
            0.5,
            2,
            unit="ft",
        ),  # fmt: skip
        Field(
            "Side",
            "Side",
            "choice",
            "Centered: half its width each side of the line. Left of the line or Right of the line: all of it on "
            "that "
            "side, looking from the line's start (a curb along a path's edge)",
            choices=SIDES,
        ),  # fmt: skip
        Field(
            "Offset",
            "Offset",
            "float",
            "Its top above the finished grade (0: flush with it)",
            -24,
            48,
            0.25,
            2,
            unit="in",
        ),  # fmt: skip
        Field(
            "CutTerrain",
            "Cut the terrain",
            "bool",
            "Dig the ground out under it to the bottom of its layers, counted in the earthworks",
        ),  # fmt: skip
    ]
    for k in range(1, HARDSCAPE_LAYERS + 1):
        out.append(Field(f"Layer{k}", f"Layer {k}", "choice", "Its material (IFC material layers, top down)",
                         choices=mats, heading="Layers" if k == 1 else ""))  # fmt: skip
        out.append(Field(f"Layer{k}Thickness", f"Layer {k} thickness", "float", "How thick this layer is",
        0, 48, 0.125,
                         3, unit="in",
                         depends=f"Layer{k}!={NO_LAYER}"))  # fmt: skip
    out.append(Field("HoldsGround", "Where graded over", "choice", "Where an operation later in the list grades "
                     "over it. Held by a retaining wall: the ground under it is put back to the design it follows "
                     "and "
                     "a wall stands along its edge wherever that leaves a step (its top follows the higher side, "
                     "never stepped). Holds its ground: put back, a short step left at its edge. Bends to the "
                     "ground: its top follows the ground as that operation left it. Where two pavings cross, the "
                     "one later in the list has the ground", choices=HOLD_MODES,
                     depends="Follows"))  # fmt: skip
    out.append(Field("ShowPanels", "Show panel lines", "bool", "Following an Alignment or an Area: the lines its "
                     "panels meet at (where the grade changes, round curves), drawn on the plan in QGIS (Blender "
                     "shows them in the paving itself)", depends="Follows"))  # fmt: skip
    out.append(Field("Spacing", "Follow the ground every", "float", "How closely its top follows the ground",
                     0.25, 50, 0.25, 2, unit="ft", group=ADVANCED_OPERATION))  # fmt: skip
    out += list(STAIRS_FIELDS)  # (0.46: shown for Stairs only)
    return tuple(out)


# Stairs (0.46, Fen 261210: "rise dim, run dim, and width ... structure depth")
STAIRS_FIELDS = (
    Field("Rise", "Highest riser", "float", "No riser is higher than this; all of them are equal", 1, 12, 0.25, 2,
          unit="in"),
    Field("Run", "Shortest run", "float", "Each tread's depth at least this (shorter: the stairs say they are too "
          "steep)", 6, 60, 0.5, 2, unit="in"),
    Field("Depth", "Structure depth", "float", "How far the structure goes below the bottom of each riser, into the "
          "ground", 0, 48, 0.5, 2, unit="in"),
    Field("TopElevation", "Top elevation", "float", "Its own line: the top's elevation (0: the ground at its end)",
          -1e5, 1e5, 0.5, 2, unit="L"),
    Field("FromStation", "From station", "choice", "In an Alignment: the station the stairs start at"),
    Field("ToStation", "To station", "choice", "In an Alignment: the station the stairs end at"),
)  # fmt: skip
STAIRS_KEYS = tuple(f.key for f in STAIRS_FIELDS)
STAIRS_SKIP = ("Side", "Offset", "Spacing", "ShowPanels")  # (what stairs don't use)


FIELDS["Hardscape"] = _hardscape_fields()


def hardscape_items(project, sid) -> list[Item]:
    from .. import hardscape, pavinghold

    out = []
    for el in hardscape.elements(project, sid):
        prm = hardscape.params(el)
        over = pavinghold.found(project, sid, el.GlobalId)  # (0.89.0: graded over by a later operation, not held)
        warn = over.text(project) if over is not None and over.by and not over.held else ""
        warn = hardscape.lost(project, el, sid) or warn  # (0.105.25: its Alignment not in this state)
        out.append(Item(el.GlobalId, el.Name or "", None, prm["Shape"], prm["Shape"], renamable=True,
                        tag=hardscape.tag_of(el), error=warn))  # fmt: skip
    # 0.39 (Fen 261208: "the retaining walls under hardscape"): each wall of a Linear's cross-sections, a row
    from .. import retaining

    for w in retaining.rows(project, sid):
        tip = (f"The Retaining Wall operation {grading_tag(w.linear)}'s wall" if w.operation
               else "Holds a paving up where a later operation graded over it (the paving's Where graded over)"
               if w.paving else f"A piece of cross-section “{w.section}”")  # fmt: skip
        out.append(Item(w.id, w.name, None, WALL_ROW, WALL_ROW, note_tip=tip))
    return ordered(project, "hardscape", out)


WALL_ROW = "Wall"  # a retaining wall's row in the Hardscape list: its kind and its first column


def grading_tag(el) -> str:
    from .. import grading

    return grading.tag_of(el)


WALL_ROW_KEYS = ("height", "thickness", "cap", "batter", "embedment", "where", "assembly")


def wall_options(project, sid, ident, grade=None) -> OptionsView | None:
    """A retaining wall's options in the Hardscape list (0.39): its height, thickness, cap, batter, where it
    is built and its assembly. They are its cross-section's piece's: the lines say which cross-section, and
    how many Linears a change here changes. Then its length, volume and carbon (as last worked out)."""
    from dataclasses import replace

    from .. import carbon, earthworks, grading, retaining, xsections

    w = retaining.row(project, sid, ident)
    if w is None:
        return None
    if w.operation:
        return _operation_wall_options(project, sid, w, grade)
    if w.paving:
        return _paving_wall_options(project, sid, w)
    v = OptionsView(length=unit_text(project))
    defaults = xsections.PIECE_DEFAULTS.get("wall", {})
    for f in _piece_fields(project):
        if f.key in WALL_ROW_KEYS:
            v.fields.append((replace(f, depends=""), w.values.get(f.key, defaults.get(f.key))))
    n = len(xsections.users(project, w.section))
    both = " (both sides: one piece)" if str(w.values.get("side") or "both") == "both" else ""
    on = f"{grading.tag_of(w.linear)} {w.linear.Name or ''}".rstrip()
    if w.side == retaining.AREA_SIDE:  # (0.105.41: an Area's wall, round its edge)
        v.lines.append(f"Round the edge of {on}, on the outside")
    else:
        v.lines.append(f"On {on}, {w.side} side{both}")
    v.lines.append(f"These are cross-section “{w.section}”'s: a change here changes "
                   + (f"only this {'Area' if w.side == retaining.AREA_SIDE else 'Alignment'} (nothing else uses it)"
                      if n <= 1 else f"all {n} that use it")
                   + ". Its place, side and taper: Cross-sections ▸ Pieces")  # fmt: skip
    if w.others:
        v.lines.append("Further along, " + ", ".join(f"“{o}”" for o in w.others) + " has this wall with its own "
                       "settings: change those under Cross-sections")  # fmt: skip
    try:
        built = [x for x in retaining.walls(project, w.linear, sid, grade) if x.row_key() == w.key()]
    except Exception as e:  # noqa: BLE001 never silently: said in its options
        from .. import log

        log.caught(e, f"working out {w.name}")
        v.lines.append(f"Problem: {e}")
        return v
    if not built:
        v.lines.append("Not built: the ground it would hold back is not there (In: cut or fill), or its Alignment "
                       "is switched off")  # fmt: skip
        return v
    t = carbon.Takeoff(w.name)
    for x in built:
        t.add_layers(project, retaining.layers(project, x), x.face_area)
    length = sum(x.length for x in built)
    high = max(x.height for x in built)
    unit = unit_text(project)
    if project.length_unit.is_metric:
        m = project.length_unit.metres
        vol = f"{t.volume * m**3:,.2f} m³"
    else:
        vol = f"{earthworks.cubic_yards(t.volume, project):,.1f} yd³"
    kg = t.kg.get("typical")
    v.lines.append(f"{length:,.1f} {unit} long · about {high:,.1f} {unit} high · {vol}"
                   + (f" · {carbon.weight_text(kg)}" if kg is not None else ""))  # fmt: skip
    return v


def _paving_wall_options(project, sid, w) -> OptionsView:
    """A wall that holds a paving up where it was graded over (0.105.17, Fen 261222: "have a retaining wall hold it
    up at its base rails"): nothing of its own to set; what it is, and where to change it."""
    from .. import carbon, earthworks, pavinghold, retaining

    v = OptionsView(length=unit_text(project))
    try:
        name = project.model.by_guid(w.paving).Name if w.paving else ""
    except RuntimeError:
        name = ""
    v.lines.append(
        f"Holds the paving “{name or 'Paving'}” up where a later operation graded over it. Made by the "
        "paving's “Where graded over: Held by a retaining wall”, at each Refresh: change that setting "
        "there to take it away (Holds its ground: a step with no wall; Bends to the ground: none)"
    )
    built = [x for x in pavinghold.walls(project, sid) if x.key() == w.key()]
    if not built:
        v.lines.append("Not built now: nothing steps along that edge since the last Refresh")
        return v
    t = carbon.Takeoff(w.name)
    for x in built:
        t.add_layers(project, retaining.layers(project, x), x.face_area)
    unit = unit_text(project)
    if project.length_unit.is_metric:
        vol = f"{t.volume * project.length_unit.metres**3:,.2f} m³"
    else:
        vol = f"{earthworks.cubic_yards(t.volume, project):,.1f} yd³"
    kg = t.kg.get("typical")
    x = built[0]
    v.lines.append(f"{x.length:,.1f} {unit} long · about {x.height:,.1f} {unit} high, foot to top · "
                   f"{x.thickness:,.2f} {unit} thick · {vol}"
                   + (f" · {carbon.weight_text(kg)}" if kg is not None else ""))  # fmt: skip
    return v


def _operation_wall_options(project, sid, w, grade=None) -> OptionsView:
    """A Retaining Wall operation's wall in the Hardscape list (0.56.4): its thickness, cap, top, step height and
    assembly, which are the operation's own settings (the same fields as its options in Terrain Operations: a
    change in either is a change in both), then its length, height, volume and carbon."""
    from dataclasses import replace

    from .. import carbon, earthworks, grading, retaining, wallop

    v = OptionsView(length=unit_text(project))
    own = {f.key: f for f in FIELDS[grading.LINEAR]}
    for key in retaining.WALL_OPERATION_KEYS:
        if key == "WallAssembly":  # (drawn as a piece's assembly is, under that field's own key)
            f = replace(next(f for f in _piece_fields(project) if f.key == "assembly"), depends="")
        else:
            f = replace(own[key], heading="", group="")
        v.fields.append((f, w.values.get(key)))
    v.lines.append(f"The Retaining Wall operation {grading.tag_of(w.linear)} {w.linear.Name or ''}".rstrip()
                   + ": these are its own settings (its grading is in Terrain Operations)")  # fmt: skip
    try:
        built = wallop.solid(project, w.linear, sid, grade)
    except Exception as e:  # noqa: BLE001 never silently: said in its options
        from .. import log

        log.caught(e, f"working out {w.name}")
        v.lines.append(f"Problem: {e}")
        return v
    if not built:
        v.lines.append("Not built: nothing to retain along it (the two sides level), or it is switched off")
        return v
    t = carbon.Takeoff(w.name)
    for x in built:
        t.add_layers(project, retaining.layers(project, x), x.face_area)
    length = sum(x.length for x in built)
    high = max(x.height for x in built)
    unit = unit_text(project)
    if project.length_unit.is_metric:
        vol = f"{t.volume * project.length_unit.metres**3:,.2f} m³"
    else:
        vol = f"{earthworks.cubic_yards(t.volume, project):,.1f} yd³"
    kg = t.kg.get("typical")
    v.lines.append(f"{length:,.1f} {unit} long · about {high:,.1f} {unit} high · {vol}"
                   + (f" · {carbon.weight_text(kg)}" if kg is not None else ""))  # fmt: skip
    return v


def hardscape_follow_choices(project, sid, shape) -> tuple:
    """(value, label) for Follows: its own line, then the Linears (a Linear hardscape) or Areas."""
    from .. import grading

    kind = grading.LINEAR if shape == "Linear" else grading.AREA
    out = [("", "Its own line" if shape == "Linear" else "Its own outline")]
    for el in grading.elements(project, kind, sid):
        out.append((grading.tag_of(el), f"{grading.tag_of(el)}  {el.Name or ''}".strip()))
    return tuple(out)


def _stair_station_choices(project, sid, follows) -> tuple:
    """(key, label) of the stations of the Alignment stairs follow."""
    from .. import hardscape, stations

    arm = hardscape.armature_of(project, follows, sid)
    if arm is None:
        return ()
    return tuple((s.key, f"{s.ident} {stations.text(project, s.station)}" if s.station is not None else s.ident)
                 for s in stations.layout(project, arm).stations)  # fmt: skip


def hardscape_options(project, sid, guid, grade=None) -> OptionsView:
    """A hardscape's settings, its layers (IFC material layers), and its area and volumes."""
    from dataclasses import replace

    from .. import hardscape

    v = OptionsView(length=unit_text(project))
    el = project.model.by_guid(guid)
    prm = hardscape.params(el)
    lay = hardscape.layers(project, el)
    values = dict(prm)
    for k in range(1, HARDSCAPE_LAYERS + 1):
        m, t = lay[k - 1] if k - 1 < len(lay) else (NO_LAYER, 0.0)
        values[f"Layer{k}"], values[f"Layer{k}Thickness"] = m, t
    shown = dict(values, Shape=prm["Shape"])
    from .. import assemblies

    mine = assemblies.of(el)  # 0.26 (Fen 261204): an assembly, or layers of its own
    v.fields.append((assembly_field(project, assemblies.HARDSCAPE), mine.GlobalId if mine is not None else ""))
    for f in FIELDS["Hardscape"]:
        if f.key.startswith("Layer"):
            # (its assembly's layers: edited in Lib > Assemblies; 0.43, Fen 261209: "hardscape layer info to Lib":
            # one of its own, from before, is said below with a button to make it an assembly)
            continue
        stairs = prm["Shape"] == "Stairs"
        if (f.key in STAIRS_KEYS) != stairs and not (stairs and f.key not in STAIRS_KEYS):
            continue  # (0.46: the stairs' own settings for stairs only)
        if stairs and f.key in STAIRS_SKIP:
            continue
        if stairs and f.key == "TopElevation" and prm["Follows"]:
            continue  # (in an Alignment: its stations set the heights)
        if stairs and f.key in ("FromStation", "ToStation"):
            if not prm["Follows"]:
                continue
            f = replace(f, choices=_stair_station_choices(project, sid, prm["Follows"]))
        if f.key == "Follows":
            f = replace(f, choices=hardscape_follow_choices(project, sid, "Linear" if stairs else prm["Shape"]))
        if f.key in ("Width", "Side") and prm["Shape"] == "Area":  # (an Area fills its outline)
            continue
        if f.depends.startswith("Layer") and "!=" in f.depends:
            key, val = f.depends.split("!=")
            if shown.get(key) == val:
                continue
            f = replace(f, depends="")
        v.fields.append((f, values.get(f.key)))
    if mine is not None:
        v.lines.append(assemblies.summary(project, mine))
    elif lay:
        v.lines.append(LABELS["own_layers"] + ": " + ", ".join(f"{m} {t:g} in" for m, t in lay))
        v.buttons.append(("assembly_from_own", LABELS["assembly_from_own"]))
    v.lines.append(hardscape.summary(project, el, sid, grade))
    from .. import pavinghold

    over = pavinghold.note(project, sid, guid)  # (0.89.0: an operation later in the list graded over it)
    if over:
        v.lines.append(over)
    gone = hardscape.lost(project, el, sid)  # (0.105.25)
    if gone:
        v.lines.insert(0, f"⚠ {gone}")
    if prm["Shape"] == "Stairs":  # (0.46) its risers and runs, and too steep said
        from .. import stairs as stairs_mod
        from ..sampling import GradeSampler

        try:
            fl = hardscape.stair_flight(project, el, sid, grade or GradeSampler(project, sid))[3]
            v.lines.append(stairs_mod.say(project, fl))
        except hardscape.HardscapeError as e:
            v.lines.append(f"⚠ {e}")
    if prm["Shape"] == "Linear":  # its own stations: a list under its options (0.18, Fen 261125)
        v.sublist = "hardscape_stations"
    return v


def assembly_field(project, use, none_label=None) -> Field:
    """The Assembly dropdown: the project's assemblies of a use, and "its own layers" (or none)."""
    from .. import assemblies

    choices = [("", none_label or LABELS["assembly_own"])]
    choices += [(t.GlobalId, t.Name) for t in assemblies.all_assemblies(project, use)]
    return Field("Assembly", LABELS["assembly"], "choice", TIPS["assembly"], choices=tuple(choices),
                 buttons=(("lib_assembly", LABELS["lib_assembly"]),))  # fmt: skip


def layer_slot_fields(lay, project=None) -> list:
    """[(Field, value)] for an assembly's layer slots (the same slots a hardscape's own layers have); project: its own
    materials offered too (0.44)."""
    from dataclasses import replace

    values = {}
    for k in range(1, HARDSCAPE_LAYERS + 1):
        m, t = lay[k - 1] if k - 1 < len(lay) else (NO_LAYER, 0.0)
        values[f"Layer{k}"], values[f"Layer{k}Thickness"] = m, t
    out = []
    for f in FIELDS["Hardscape"]:
        if not f.key.startswith("Layer"):
            continue
        if f.depends.startswith("Layer") and "!=" in f.depends:
            key, val = f.depends.split("!=")
            if values.get(key) == val:
                continue
            f = replace(f, depends="")
        if f.type == "choice":  # (every material: the planting ones too; 0.44 the project's own)
            from .. import materials

            f = replace(
                f,
                choices=tuple([(NO_LAYER, NO_LAYER)] + [(m, m) for m in materials.names(project)]),
                buttons=(("lib_material", "Edit…"),),
            )
        out.append((replace(f, group=""), values.get(f.key)))
    return out


def layers_text(lay) -> str:
    """An assembly's layers on one line, top down: "(Concrete 4 in, Gravel base 6 in)"."""
    from .. import assemblies

    return "(" + ", ".join(f"{m} {assemblies.inches_text(i)}" for m, i in lay) + ")" if lay else ""


def assembly_items(project, lib=None, use=None, search="", editing="", draft=None) -> list:
    """The assemblies list's rows (0.33, Fen 261206: "the name and then the layers can be in one column with just
    the layers in parentheses after the name"): its name with its layers after it, its thickness at the right; the
    project's, then the office library's that the project doesn't have. A mark (•) where the project's differs
    from the office's; "(editing)" on the one being edited."""
    from .. import assemblies

    words = str(search or "").lower().split()

    def wanted(name, a_use, lay):
        if use and a_use != use:
            return False
        text = (name + " " + " ".join(m for m, _i in lay)).lower()
        return all(w in text for w in words)

    out = []
    have = set()
    for t in assemblies.all_assemblies(project):
        have.add(t.Name)
        lay = assemblies.layers(project, t)
        i = assemblies.info(t)
        if not wanted(t.Name, i["Use"], lay):
            continue
        st = assemblies.status(project, t, lib)
        mark = " •" if lib is not None and st in (assemblies.CHANGED, assemblies.NEWER) else ""
        it = Item(t.GlobalId, t.Name, None, assemblies.inches_text(sum(x for _m, x in lay)), "assembly")
        it.prefix = ""
        it.note = ""
        it.name = t.Name
        it.suffix = f"{mark} {layers_text(lay)}" + ("  (editing)" if editing == t.GlobalId else "")
        described = (t.Description or "").strip()
        it.note_tip = "\n".join(x for x in (described, f"{assemblies.USE_NAMES[i['Use']]} assembly", st) if x)
        it.renamable = True
        it.actions = (
            ("assembly_duplicate", "duplicate", TIPS.get("assembly_duplicate", LABELS["assembly_duplicate"])),
            ("assembly_delete", "delete", TIPS["assembly_delete"]),
        )
        out.append(it)
    for name in lib.names() if lib is not None else ():
        row = lib.rows[name]
        if name in have or not wanted(name, row["use"], row["layers"]):
            continue
        it = Item(OFFICE_ROW + name, name, None, assemblies.inches_text(sum(x for _m, x in row["layers"])),
                  "assembly_office")  # fmt: skip
        it.suffix = f" {layers_text(row['layers'])}"
        it.note_tip = f"{assemblies.USE_NAMES.get(row['use'], row['use'])} assembly\n{assemblies.OFFICE_ONLY}"
        it.actions = (("assembly_pull", "save_local", TIPS["assembly_pull"]),)
        out.append(it)
    return out


OFFICE_ROW = "office:"  # an assemblies row for one only the office library has: "office:Concrete walk"
# a row icon's look in each app (0.31): QGIS's theme icon, Blender's icon name
ROW_ICONS = {
    "edit": ("/mActionToggleEditing.svg", "GREASEPENCIL"),
    "duplicate": ("/mActionDuplicateLayer.svg", "DUPLICATE"),
    "delete": ("/mActionDeleteSelected.svg", "TRASH"),
    "save_local": ("/mActionFileSave.svg", "IMPORT"),
    "save_office": ("/mActionSharingExport.svg", "EXPORT"),
}
# sub-lists whose rows move up and down (0.31: an assembly's layers; 0.34: a cross-section's pieces)
MOVABLE_SUBLISTS = ("assembly_layers", "xsection_pieces")


def assembly_options(project, ident, lib=None, editing="", draft=None, dirty=False) -> OptionsView:
    """0.33 (Fen 261206): selected, an assembly's information, read only, with Edit (and Refresh from office when
    the office has a newer one); being edited (draft: what it will be), Close without saving, Save (local) and Save
    (office) at the top, its name, type, description and layers to change. An office-only one: what it is."""
    from .. import assemblies

    v = OptionsView(length=unit_text(project))
    if str(ident).startswith(OFFICE_ROW):
        name = str(ident)[len(OFFICE_ROW) :]
        row = lib.rows.get(name) if lib is not None else None
        if row is None:
            return v
        v.lines = [f"{assemblies.USE_NAMES.get(row['use'], row['use'])} assembly in the office library",
                   " / ".join(f"{m} {assemblies.inches_text(i)}" for m, i in row["layers"])]  # fmt: skip
        v.buttons = [("assembly_pull", LABELS["assembly_pull"])]
        return v
    t = project.model.by_guid(ident)
    i = assemblies.info(t)
    if editing == ident and draft is not None:
        v.buttons_top = [("assembly_close", LABELS["assembly_close"]), ("assembly_save", LABELS["assembly_save"])]
        if lib is not None:
            v.buttons_top.append(("assembly_push", LABELS["assembly_push"]))
        name_f, type_f, desc_f = FIELDS["Assembly"]
        v.fields = [(name_f, draft["name"]), (type_f, draft["use"]), (desc_f, draft["description"])]
        v.sublist = "assembly_layers"
        if dirty:
            v.lines = [
                "Changes not saved yet: Save (local) or Save (office) keeps them, Close without saving drops them"
            ]
        return v
    lay = assemblies.layers(project, t)
    users = assemblies.users_of(project, t)
    st = assemblies.status(project, t, lib)
    v.lines = [
        f"{assemblies.USE_NAMES[i['Use']]} assembly"
        + (f": {t.Description.strip()}" if (t.Description or "").strip() else ""),
        *(f"{m} {assemblies.inches_text(x)}" for m, x in lay),
        f"In all: {assemblies.inches_text(sum(x for _m, x in lay))}",
        f"Used by {len(users)} {'thing' if len(users) == 1 else 'things'} in the project"
        if users
        else "Nothing uses it yet",
        {assemblies.LOCAL: "This project's own (not in the office library)",
         assemblies.OFFICE: "As in the office library",
         assemblies.CHANGED: "Changed here: the office library's is as it was",
         assemblies.NEWER: "The office library has a newer one"}.get(st, st),
    ]  # fmt: skip
    v.buttons_top = [("assembly_edit", LABELS["assembly_edit"])]
    if lib is not None and st == assemblies.NEWER:
        v.buttons_top.append(("assembly_refresh", LABELS["assembly_refresh"]))
    return v


def assembly_layer_items(project, t, layers=None) -> list:
    """An assembly's layers as a list (0.31), top down: each its material, its depth in the first column (0.33:
    the draft's while it is being edited)."""
    from .. import assemblies

    lay = assemblies.layers(project, t) if layers is None else layers
    return [Item(str(k), m, None, assemblies.inches_text(x), "assembly_layer") for k, (m, x) in enumerate(lay)]


def assembly_layer_options(project, t, k, layers=None) -> OptionsView:
    """One layer of an assembly: its material and its thickness (inches)."""
    from .. import assemblies

    v = OptionsView(length=unit_text(project))
    lay = assemblies.layers(project, t) if layers is None else layers
    k = int(k)
    if not 0 <= k < len(lay):
        return v
    m, x = lay[k]
    mat_f, thick_f = FIELDS["AssemblyLayer"]
    from .. import materials

    choices = tuple((q, q) for q in materials.names(project))  # (0.44: the project's own materials too)
    v.fields = [(replace(mat_f, choices=choices), m), (thick_f, float(x))]
    return v


def _assembly_layer_fields() -> tuple:
    from ..hardscape import MATERIALS

    return (
        Field(
            "Material",
            "Material",
            "choice",
            "What the layer is (its look: Lib › Materials, the pencil)",
            choices=tuple((q, q) for q in MATERIALS),
            buttons=(("lib_material", "Edit…"),),
        ),
        Field("Thickness", "Thickness", "float", "How thick the layer is, in inches", 0.1, 120.0, 0.5, 2, unit="in"),
    )


ASSEMBLY_LAYERS = "Layers"
FIELDS["AssemblyLayer"] = _assembly_layer_fields()  # 0.31: one layer of an assembly, in its list
FIELDS["Assembly"] = (
    Field("Name", "Name", "str", "The assembly's name (one of each name in a project)"),
    Field("Use", "Type", "choice", "What it is for: hardscape (paths, patios, roads), or planting (the ground of "
          "Planting Areas and round plants)", choices=(("hardscape", "Hardscape"), ("planting", "Planting"))),
    Field("Description", "Description", "str", "A line about it: shown on hover wherever assemblies are listed"),
)  # fmt: skip


# The ground treated round a plant (0.26); declared so both apps have a control for each (0.29, Fen
# 261205: "in blender Im not seeing the thing that lets you add a planting bed at the base of a plant and
# the radius": Blender draws only fields it has a property for, and these two were made on the spot)
FIELDS["Ground"] = (
    Field("GroundTreatment", LABELS["ground"], "choice", TIPS["ground"], choices=(("", LABELS["ground_none"]),)),
    Field("GroundRadius", LABELS["ground_radius"], "float", TIPS["ground_radius"], 0.0, 200.0, 0.5, 1, unit="L"),
)


def ground_fields(project, target) -> list:
    """[(Field, value)]: the ground treatment and its radius for a plant, a species or a plant type."""
    from .. import assemblies

    name, radius, where = assemblies.ground_of(project, target)
    said = {"own": "", "species": " (its species')", "type": " (its type's)", "": ""}[where]
    choices = [("", LABELS["ground_none"])]
    choices += [(t.Name, t.Name) for t in assemblies.all_assemblies(project, assemblies.PLANTING)]
    treat, rad = FIELDS["Ground"]
    return [(replace(treat, label=treat.label + said, choices=tuple(choices), inherited=where in ("species", "type")),
             name),
            (replace(rad, inherited=where in ("species", "type")), radius)]  # fmt: skip


def hardscape_layers_with(project, el, key, value) -> list:
    """el's layers with one slot (Layer2, Layer2Thickness) changed: what set_layers takes."""
    from .. import hardscape

    lay = [list(x) for x in hardscape.layers(project, el)]
    while len(lay) < HARDSCAPE_LAYERS:
        lay.append([NO_LAYER, 0.0])
    k = int("".join(c for c in key if c.isdigit())) - 1
    if key.endswith("Thickness"):
        lay[k][1] = float(value)
    else:
        lay[k][0] = str(value)
        if value != NO_LAYER and lay[k][1] <= 0:
            lay[k][1] = 2.0
    return [(m, t) for m, t in lay if m != NO_LAYER and t > 0]


# ---------- Planting Areas (0.14, Fen 261123; docs/briefs: design-planting-areas) ----------

AREA_MIX = 4  # plant slots in a mix shown (plantareas.MIX_SLOTS)
NO_PLANT = ""


def _planting_area_fields() -> tuple:
    from ..plantareas import LEVELS, MODES

    mixed = "Level=billboard|simple|complex"
    from ..plantareas import FEATHER_SIDES
    from ..plants import STATUSES

    out = [
        # its status from this phase on, a dropdown (Fen 261130: "rather than buttons ... just a
        # status pulldown", everywhere)
        Field(
            "AreaStatus",
            "Status",
            "choice",
            "Its plants' status from this phase on. " + PLANT_STATUS_TIP,
            choices=tuple((s, s) for s in STATUSES),
        ),
        Field(
            "Mode",
            "Where",
            "choice",
            "Outline: in or out (with an edge feather); Painted: its own grid, painted in Blender (weight paint)",
            choices=MODES,
        ),
        Field(
            "Level",
            "Level",
            "choice",
            "Draft: grass blades; Billboard (one plane each, facing the view), Simple or Complex: its mix of plants",
            choices=LEVELS,
        ),
        Field(
            "Density", "Density", "float", "How many plants on each square foot", 0.01, 100, 0.25, 2, unit="per sq ft"
        ),
        Field(
            "SizeVariation",
            "Size variation",
            "float",
            "Each plant is up to this much larger or smaller",
            0,
            90,
            5,
            0,
            unit="%",
        ),
        Field(
            "EdgeFeather",
            "Edge feather",
            "float",
            "Fewer plants towards the edge, over this distance inside it (0: a hard edge)",
            0,
            100,
            0.5,
            2,
            unit="ft",
            depends="Mode=outline",
        ),
        Field(
            "EdgeFeatherSide",
            "Feather side",
            "choice",
            "Inward: the plants thin out inside the edge; Outward: they thin out past it",
            choices=FEATHER_SIDES,
            depends="Mode=outline",
            beside="EdgeFeather",
        ),
        Field("KeepClear", "Keep clear", "bool", "No plants on hardscape or under tree canopies"),
        Field(
            "BladeHeight",
            "Blade height",
            "float",
            "How tall one blade of the grass stands (drawn in Blender's grass)",
            0.05,
            10,
            0.1,
            2,
            unit="ft",
            depends="Level=draft",
        ),
        Field(
            "BladeBase",
            "Blade base",
            "float",
            "How wide a blade is at its base (0: 12% of its height): smaller is more slender",
            0,
            5,
            0.01,
            2,
            unit="ft",
            depends="Level=draft",
        ),
        Field(
            "BladeTilt",
            "Blade tilt",
            "float",
            "How far a blade leans off upright, at most",
            0,
            60,
            5,
            0,
            unit="°",
            depends="Level=draft",
        ),
    ]
    for k in range(1, AREA_MIX + 1):
        out.append(
            Field(
                f"Plant{k}",
                f"Plant {k}",
                "choice",
                "A plant of the project (from LandFX), in this mix",
                heading="Mix" if k == 1 else "",
                depends=mixed,
            )
        )
        out.append(
            Field(
                f"Share{k}",
                f"Plant {k} share",
                "float",
                "How much of the Planting Area this plant takes, as a share of all the shares in the mix",
                0,
                100,
                5,
                0,
                unit="%",
                depends=f"{mixed}&Plant{k}",
            )
        )
    out += [
        Field(
            "MinSpacing",
            "Minimum spacing",
            "float",
            "No two plants closer than this (0: half the average spacing)",
            0,
            50,
            0.1,
            2,
            unit="ft",
            group=ADVANCED_OPERATION,
        ),
        Field(
            "Seed",
            "Seed",
            "int",
            "Where the plants fall: another number, another scatter (the same in both apps)",
            0,
            1e6,
            1,
            0,
            group=ADVANCED_OPERATION,
        ),
    ]
    return tuple(out)  # fmt: skip


FIELDS["PlantingArea"] = _planting_area_fields()


def planting_area_items(project, sid) -> list[Item]:
    from .. import plantareas

    labels = dict(plantareas.LEVELS)
    out = []
    for el in plantareas.elements(project, sid):
        prm = plantareas.params(el)
        lvl = labels.get(prm["Level"], prm["Level"])
        out.append(Item(el.GlobalId, el.Name or "", None, lvl, "planting_area", renamable=True,
                        tag=plantareas.tag_of(el)))  # fmt: skip
    return ordered(project, "planting_areas", out)


def planting_area_plant_choices(project) -> tuple:
    """(plant type GlobalId, its name) for a mix's dropdowns: (none), then every plant type."""
    from .. import plantareas, plants

    out = [(NO_PLANT, "(none)")]
    for t in sorted(plants.species_types(project).values(), key=lambda t: plantareas.plant_name(project, t.GlobalId)):
        out.append((t.GlobalId, f"{plantareas.plant_name(project, t.GlobalId)}  ({plants.plant_type(t)})"))
    return tuple(out)


def planting_area_options(project, sid, guid, pid=None) -> OptionsView:
    """A Planting Area's settings, its mix, how many plants it has, and its status."""

    from .. import plantareas

    v = OptionsView(length=unit_text(project))
    el = project.model.by_guid(guid)
    prm = plantareas.params(el)
    values = dict(prm)
    mx = plantareas.mix(el)
    for k in range(1, AREA_MIX + 1):
        m = mx[k - 1] if k - 1 < len(mx) else {}
        values[f"Plant{k}"], values[f"Share{k}"] = m.get("plant", NO_PLANT), float(m.get("share", 0.0))
    for f in FIELDS["PlantingArea"]:
        if f.key.startswith(("Plant", "Share")) and f.key[-1].isdigit():
            continue  # (its mix is a list of its own, any length: Fen 261130)
        v.fields.append((f, values.get(f.key)))
    from .. import assemblies  # 0.26 (Fen 261204): its ground (mulch, fabric, amended soil), an assembly

    ground = assemblies.of(el)
    v.fields.append((assembly_field(project, assemblies.PLANTING, LABELS["ground_none"]),
                     ground.GlobalId if ground is not None else ""))  # fmt: skip
    if prm["Level"] in (plantareas.BILLBOARD, plantareas.SIMPLE, plantareas.COMPLEX):
        v.sublist = "area_mix"
    v.lines.append(plantareas.summary(project, el, sid))
    if ground is not None:
        try:
            poly = plantareas.outline(el)
            ft = 0.3048 / project.length_unit.metres
            vols = "; ".join(f"{m} {poly.area * i / 12.0 * ft / ft**3 / 27.0:,.1f} cu yd"
                             for m, i in assemblies.layers(project, ground))  # fmt: skip
            v.lines.append(f"{ground.Name}: {poly.area / ft**2:,.0f} sq ft; {vols}")
        except Exception as e:  # (a line of quantities: never in the way of the options)
            from .. import log

            log.caught(e, "a planting area's ground quantities")
    if pid is not None:
        now = plantareas.status_in(project, el, pid)
        v.fields = [(f, now if f.key == "AreaStatus" else val) for f, val in v.fields]
    else:
        v.fields = [(f, val) for f, val in v.fields if f.key != "AreaStatus"]
    v.buttons += [("reseed", "New seed (another scatter)")]
    from .. import soilcarbon  # 0.33 (Fen 261206): its land cover, for soil carbon

    if soilcarbon.settings(project)["on"]:
        from dataclasses import replace

        cover, under = SOIL_CARBON_FIELDS
        v.fields += [
            (replace(cover, choices=soilcarbon.AREA_COVERS), soilcarbon.area_cover(el)),
            (replace(under, choices=(("", "As the study's map has it"), *((c, c) for c in soilcarbon.UPLAND))),
             soilcarbon.area_existing(el)),
        ]  # fmt: skip
    return v


SOIL_CARBON_FIELDS = (
    Field("LandCover", "Land cover", "choice", "What it is for soil carbon (Soils › Soil carbon): by its plants, or "
          "said here", group="Soil carbon"),
    Field("ExistingLandCover", "Under it now", "choice", "What grows there now, when you know better than the "
          "study's map", group="Soil carbon"),
)  # fmt: skip


AREA_MIX_FIELDS = (
    Field("plant", "Plant", "choice", "A plant of the project (from LandFX, or added with + in Planting)"),
    Field(
        "share",
        "Weight",
        "float",
        "How much of the mix this plant is: weights are shares of their total (60 and 20 and 20: 60%, 20%, 20%)",
        0,
        10000,
        5,
        0,
    ),
)


SLOPE_FIELDS = (
    Field("upper", "Up to", "float", "This class runs up to this slope (percent); the next starts there", 0.01,
          1000.0, 0.5, 3, unit="%"),
    Field("colour", "Color", "color", "The color this slope class is drawn in, on the map and in the legend"),
)  # fmt: skip
FIELDS["SlopeBreak"] = SLOPE_FIELDS


def elevation_options(project) -> OptionsView:
    """The five elevation colors as a form (0.26), lowest to highest."""
    from .. import elevation

    view = OptionsView()
    view.fields = [(Field(str(k), name, "color", f"The color of the {name.lower()} ground"), c)
                   for k, (name, c)
                   in enumerate(zip(elevation.NAMES, elevation.stops(project), strict=True))]  # fmt: skip
    return view


def slope_items(project) -> list[Item]:
    """Slope Analysis's classes (Fen 261201): "< 2%", "2–5%", … "> 50%", each with its color."""
    from .. import slope

    b = slope.breaks(project)
    out = []
    for i, (_u, c) in enumerate(b):
        it = Item(str(i), slope.label(b, i), None, "", "slope_break")
        it.note, it.note_tip = c, "Its color"
        out.append(it)
    return out


def slope_options(project, i) -> OptionsView:
    from .. import slope

    b = slope.breaks(project)
    v = OptionsView()
    i = int(i)
    if not 0 <= i < len(b):
        return v
    u, c = b[i]
    v.fields = [(SLOPE_FIELDS[1], c)] if u is None else [(SLOPE_FIELDS[0], u), (SLOPE_FIELDS[1], c)]
    if u is None:
        v.lines = ["The steepest class: everything above the last break"]
    return v


def area_mix_items(project, el) -> list[Item]:
    """A Planting Area's mix as a list (Fen 261130: "a list ... with the ability to weight the
    species, not just 4"): each plant with its weight and its share of the whole."""
    from .. import plantareas

    mx = plantareas.mix(el)
    total = sum(float(m.get("share") or 0) for m in mx) or 1.0
    out = []
    for k, m in enumerate(mx):
        w = float(m.get("share") or 0)
        it = Item(str(k), plantareas.plant_name(project, m.get("plant")), None, f"{w:g}", "plant")
        it.note = f"{100 * w / total:.0f}%"
        out.append(it)
    return out


def area_mix_options(project, el, k) -> OptionsView:
    from .. import plantareas

    v = OptionsView()
    mx = plantareas.mix(el)
    k = int(k)
    if not 0 <= k < len(mx):
        return v
    for f in AREA_MIX_FIELDS:
        if f.key == "plant":
            f = replace(f, choices=planting_area_plant_choices(project)[1:])
        v.fields.append((f, mx[k].get(f.key)))
    return v


def planting_area_mix_with(el, key, value) -> list:
    """el's mix with one slot (Plant2, Share2) changed: what plantareas.edit takes as Mix."""
    from .. import plantareas

    mx = plantareas.mix(el)
    while len(mx) < AREA_MIX:
        mx.append({"plant": NO_PLANT, "share": 0.0})
    k = int("".join(c for c in key if c.isdigit())) - 1
    if key.startswith("Share"):
        mx[k]["share"] = float(value)
    else:
        mx[k]["plant"] = str(value)
        if value and float(mx[k].get("share") or 0) <= 0:
            mx[k]["share"] = 100.0 if not any(m["plant"] for i, m in enumerate(mx) if i != k) else 25.0
    return [m for m in mx if m["plant"]]


# ---------- each section's info icon (0.18, Fen 261125) ----------
#
# "beside each caret menu a small i icon for info. A mouse over will give you lots of hover info
# about the status of things in that panel. And if there is a warning, like something needs
# refreshed, instead of those messages in the main body, the i icon turns to a warning symbol with
# a few words after it, and a mouse over hover." Described once here; both apps draw it.


@dataclass
class Notice:
    """A section's info icon: kind "info" (an i, hover for the details), "note" (an i and a few
    words: unsaved work, say) or "warning" (a warning sign and a few words); details shown on hover
    and on a click (selectable, with any actions: [(action id, label)], "copy:<text>" copies)."""

    kind: str = "info"
    short: str = ""
    details: list = field(default_factory=list)
    actions: list = field(default_factory=list)


def team_lines(session) -> list[str]:
    """Working Together's text: who else has it open, then the last few things people did."""
    from .. import team

    t = session.together.team() if session is not None and hasattr(session, "together") else None
    if t is None:
        return ["Open a project saved somewhere: who else has it open shows here"]
    here = t.here()
    out = [f"Open by: {team.describe(o)}" for o in here] or ["No one else has it open"]
    if getattr(session.project, "read_only", False):
        out.insert(0, "You opened it read-only: Edit anyway (in General) to change it")
    hist = session.together.team_history(6)
    if hist:
        out.append("Lately:")
        out += hist
    return out


def section_notice(session, key, app="qgis", pending=None) -> Notice:
    """What section key's info icon says now (session None: no project open)."""
    sec = section(key)
    n = Notice(details=[sec.hint] if sec.hint else [])
    project = getattr(session, "project", None) if session is not None else None
    try:
        if key == "general":
            _general_notice(n, session, project, pending)
            if project is not None and n.kind != "warning":  # Working Together sits in General (0.22)
                t = section_notice(session, "team", app, pending)
                if t.kind == "warning":
                    n.kind, n.short = t.kind, t.short
                    n.details[:0] = t.details[:1]
        elif project is None:
            pass
        elif key == "wind":  # (0.103.0, Fen 261220: "Can the installs (links) for OpenFoam be included in the
            # plugin?"): OpenFOAM not found, said with its install steps and its download pages
            from .. import windfoam

            if windfoam.find() is None:
                n.kind, n.short = "warning", "OpenFOAM not installed"
                n.details += ["", *windfoam.INSTALL_STEPS]
                n.actions += [(f"url:{windfoam.MAC_APP}", "Download for Mac"),
                              (f"url:{windfoam.WINDOWS_LINUX}", "Other systems")]  # fmt: skip
        elif key in ("terrain", "operations"):
            from .. import regrade

            pid = session.phase_id()
            if pid in regrade.stale(project):
                n.kind, n.short = "warning", "Refresh needed"
                n.details.insert(0, stale_text(project, pid) or "Changed since the last Refresh: Refresh to rebuild")
            if key == "terrain" and getattr(getattr(session, "precision", None), "precision_pending", False):
                n.kind, n.short = "warning", "Refresh needed"
                n.details.insert(0, "Terrain Precision changed: Refresh to draw the terrain with it")
            if key == "terrain":
                from .. import zones

                n.details.append(zones.summary(project))
            roles = ("areas", "linears", "targets") if key == "operations" else ()
            waiting = sum(sum(v) if isinstance(v, (tuple, list)) else int(v or 0)
                          for r, v in (pending or {}).items() if r in roles or r.startswith("tin"))  # fmt: skip
            if waiting:
                n.kind, n.short = "warning", "Refresh needed"
                n.details.insert(0, f"{waiting} drawn edits not refreshed yet")
        elif key == "team":
            t = session.together.team() if hasattr(session, "together") else None
            here = t.here() if t is not None else []
            n.details.insert(0, f"{len(here)} other{'s' if len(here) != 1 else ''} with it open" if here
                             else "No one else has it open")  # fmt: skip
            from .. import merge

            k = len(merge.conflicts(project))
            if k:
                n.kind, n.short = "warning", f"{k} conflict{'s' if k > 1 else ''}"
            if getattr(project, "read_only", False):
                n.kind, n.short = "warning", "Read-only"
        elif key == "planting":
            from .. import plants

            n.details.insert(0, f"{len(plants.plants(project))} plants")
            n.details.append("+ adds a plant (its name and type); the folder imports from LandFX")
        elif key == "planting_areas":
            from .. import plantareas

            n.details.insert(0, f"{len(plantareas.elements(project, session.sid))} Planting Areas")
        elif key == "hardscape":
            from .. import hardscape

            if getattr(getattr(session, "hardscape", None), "hardscape_pending", False):
                n.kind, n.short = "warning", "Refresh needed"
                n.details.insert(0, "Hardscape changed: Refresh to rebuild it (its outline shows in red until then)")
            n.details.append(f"{len(hardscape.elements(project, session.sid))} hardscape items")
    except Exception as e:  # never silently, and never without the panel
        from .. import log

        log.caught(e, f"the {key} section's info")
        n.kind, n.short = "warning", "Problem"
        n.details.insert(0, f"Its status couldn't be worked out: {e}")
    if not n.details:
        n.details = [sec.title]
    return n


def _general_notice(n, session, project, pending):
    from .. import landfx_dwg

    if project is not None:
        line = session.status_line(False, pending)
        n.details = list(line.details) + n.details
        n.actions = [(a, label) for a, label, _tip in line.actions]
        if line.kind in ("warning", "error"):
            n.kind, n.short = "warning", line.text
        elif line.kind in ("dirty", "busy"):
            n.kind, n.short = "note", line.text
    else:
        n.details.insert(0, "No Ridge project open: New makes one, Open opens one")
    if landfx_dwg.dwgread_path() is None:  # (Fen 261125: "a warning in the General panel by default")
        n.details += ["", landfx_dwg.INSTALL_STEPS]
        n.actions.append((f"copy:{landfx_dwg.INSTALL_MAC}", "Copy the Mac install command"))
        n.actions.append((f"copy:{landfx_dwg.INSTALL_WINDOWS}", "Copy the Windows download address"))  # (0.105.32)
        if n.kind != "warning":
            n.kind, n.short = "warning", "LibreDWG not installed"


# ---------- a Linear hardscape's own stations (0.18, Fen 261125) ----------

# 0.68.0 (Fen 261215: "How do I edit or delete the spot and breaklines in an area? Should there be a carrot menu above
# advanced under the areas options with a list that I can add, edit, delete?"): an Area's spots and break lines
AREA_INSIDE_FIELDS = (
    Field("name", "Name", "str", "Its name, shown in the list"),
    Field("above", "Height", "float", "How far above the Area's base (negative: below), the same at every one of its "
          "points", -1e4, 1e4, 0.1, 2, unit="L"),
    Field("relative", "Moves with the Area", "bool", "On: kept this high above the Area's base however the Area "
          "moves. Off: it stays at its own elevation"),
)  # fmt: skip
FIELDS["AreaInside"] = AREA_INSIDE_FIELDS  # (Blender makes its option properties from FIELDS)


def area_inside_items(project, el, sid, where="inside") -> list[Item]:
    """An Area's spots and break lines (0.68.0), each its height above the Area (0.80.0: or a design's on its sides,
    above its slopes)."""
    from .. import areatin, tin

    out = []
    base = areatin._base(project, el, sid, where)
    unit = unit_text(project)
    for inp in areatin.inputs(project, el, sid, where):
        up = areatin.above(project, inp, sid, base)
        info = "varies" if isinstance(up, str) else ("—" if up is None else f"{up:+.2f} {unit}")
        out.append(Item(inp.GlobalId, inp.Name or tin.role(inp).title(), info=info, kind=tin.role(inp) or ""))
    return out


def area_inside_options(project, el, sid, key, where="inside") -> OptionsView:
    from .. import areatin, tin

    v = OptionsView(length=unit_text(project))
    inp = next((e for e in areatin.inputs(project, el, sid, where) if e.GlobalId == key), None)
    if inp is None:
        return v
    up = areatin.above(project, inp, sid)
    vals = {"name": inp.Name or "", "above": float(up) if isinstance(up, (int, float)) else 0.0,
            "relative": areatin.relative(inp)}  # fmt: skip
    v.fields = [(f, vals[f.key]) for f in AREA_INSIDE_FIELDS]
    what = "A spot" if tin.role(inp) == "spot" else "A break line"
    there = "on its sides, above its slopes" if where == areatin.SIDES else "inside the Area"
    v.lines = [f"{what} {there}" + (": its points at different heights (a height typed sets them all)"
                                    if isinstance(up, str) else "")]  # fmt: skip
    return v


HARDSCAPE_STATION_FIELDS = (
    Field("station", "Station", "float", "How far along its line, from its start", 0, 1e6, 1.0, 2, unit="ft"),
    Field("width", "Width", "float", "Its width from here (blending from the station before); 0: unchanged",
          0, 500, 0.5, 2, unit="ft"),
    Field("offset", "Offset", "float", "Its top above the finished grade from here (blending from the station "
          "before)", -120, 120, 0.5, 2, unit="in"),
)  # fmt: skip


def hardscape_station_items(project, el) -> list[Item]:
    from .. import hardscape

    out = []
    for st in hardscape.stations(el):
        bits = []
        if st.get("width"):
            bits.append(f"{float(st['width']):.2f} ft wide")
        if st.get("offset") is not None:
            bits.append(f"{float(st['offset']):+.1f} in")
        out.append(Item(st["key"], f"{float(st['station']):.2f} ft", info=", ".join(bits) or "—",
                        kind="station"))  # fmt: skip
    return out


def hardscape_station_options(project, el, key) -> OptionsView:
    from .. import hardscape

    st = next((x for x in hardscape.stations(el) if x["key"] == key), None)
    v = OptionsView(length=unit_text(project))
    if st is None:
        return v
    vals = {"station": float(st["station"]), "width": float(st.get("width") or 0.0),
            "offset": float(st["offset"]) if st.get("offset") is not None else 0.0}  # fmt: skip
    v.fields = [(f, vals[f.key]) for f in HARDSCAPE_STATION_FIELDS]
    v.lines = ["Its width and height blend in a straight line to the next station; they hold past the last"]
    return v


# ---------- the HUD (0.28): volumes and carbon in the corner of the view ----------

READOUT_SWITCHES = ("readout_selected", "readout_project")


def readout_levels() -> list:
    """[(key, label)] for Carbon figures."""
    from .. import carbon

    return list(carbon.LEVELS)


def popup_key_text() -> str:
    """Click for options' key as a line."""
    return f"Key: {HUD_KEY} (Option+` on a Mac); to change it: Ridge's keys, in the app's own settings"


# 0.91.0 (Fen 261217: "Each item under the interface should have a one sentence description of what it does down
# there"): the line at the top of each of Interface's carets ("about:<key>" rows)
ABOUT = {
    "firm": "Written into every IFC Ridge saves: the firm as its organization, with its address, and the author. "
    "Empty: nothing written, and nothing taken out of a file that has them.",
    "popup_menu": f"Press {TABS_KEY} (Option+3 on a Mac) anywhere: the panel's tabs come up by the mouse, each with "
    "its sections beside it; choosing a section shows it alone, open, in the panel.",
    "click_options": f"Press {HUD_KEY} (Option+` on a Mac): the cursor becomes a question mark, and clicking "
    "anything Ridge drew shows all its settings by the cursor, as in the panel; a right click, Esc or any other key "
    "ends it.",
    "readout": "The volumes and carbon of what is selected and of the whole project, written in the corner of the "
    "view.",
    "lines": "Every kind of line Ridge draws and how heavy it is, for this project.",
    "draw_order": "What is drawn over what, the top of the list over everything below it. QGIS draws its layers in "
    "this order. Blender, where what stands in front hides what is behind, leaves out a contour that lies inside "
    "what is over the contours (a building). A context layer ticked Always show above is in front of all of it. "
    "Move a row with the arrows. In QGIS, Follow the Layers panel leaves the order to the Layers panel instead.",
}


def about(row) -> str:
    """An "about:<key>" row's sentence ("" for any other row)."""
    return ABOUT.get(row[6:], "") if row.startswith("about:") else ""


def readout_source() -> str:
    """The line under the HUD's settings: where the figures are from, and what they leave out."""
    from .. import carbon

    return (f"Figures: {carbon.SOURCE}, CC BY-NC 4.0. Making the materials and moving the earth only: "
            "not hauling, replacing, or what plants and soil take up.")  # fmt: skip


# ---------- from the point cloud plugin (0.32, Fen 261206; ridge_core.fromscan) ----------

KEEP_BUILDING = "keep"  # the Demolished in choice that keeps it
EXISTING_BUILDING = "start"  # the Built in choice of a building that stands from the first phase on
FIELDS["Building"] = (
    # 0.105.30 (Fen 261223: "there needs to be a phase created pulldown. Right now a building created in proposed
    # phase, shows up in existing too")
    Field("BuildingBuilt", "Created in", "choice",
          "The phase that builds it: not there before it (not drawn, no shade, no outline cut into the ground). A "
          "scanned building stands from the start; one made or linked here is built in the phase it was added in"),
    Field("BuildingDemolished", "Demolished in", "choice",
          "The phase it is taken down in: it stands in the phases before and is gone from that one on"),
)  # fmt: skip


# A linked architect's model (0.46): moved and turned as one
# 0.71.0: a plan's options (listkinds.Plans)
def _texture_choices(kind):
    from ..textures import choices

    return choices(kind)


FIELDS["Texture"] = (  # 0.95.0: a hardscape's or a planting area's own (ridge_core.textures)
    Field("HardscapeTexture", "Texture", "choice", "Its photo-real texture (Lib › Textures), drawn in Blender over "
          "its material's color; none: its color", choices=_texture_choices("hardscape")),
    Field("AreaTexture", "Texture", "choice", "The ground's photo-real texture under its plants (Lib › Textures), "
          "drawn in Blender; none: the terrain's", choices=_texture_choices("ground")),
)  # fmt: skip

FIELDS["SeasonGround"] = (  # 0.95.0: the terrain by the season (ridge_core.textures)
    Field("GreenUp", "Green-up", "date", "From this day the terrain's look is the green one (lawn)"),
    Field("GreenUpLook", "Its material", "choice", "The terrain's material from green-up (in Blender, any of the "
          ".blend's materials too)",
          choices=_texture_choices("ground")[1:]),
    Field("LeafFall", "Leaf fall", "date", "From this day: leaf litter"),
    Field("LeafFallLook", "Its material", "choice", "The terrain's material from leaf fall",
          choices=_texture_choices("ground")[1:]),
    Field("Dormant", "Dormant", "date", "From this day: the dormant grass"),
    Field("DormantLook", "Its material", "choice", "The terrain's material while dormant",
          choices=_texture_choices("ground")[1:]),
    Field("Thaw", "Thaw", "date", "From this day: the thaw (mud), until green-up"),
    Field("ThawLook", "Its material", "choice", "The terrain's material at the thaw",
          choices=_texture_choices("ground")[1:]),
)  # fmt: skip

FIELDS["Snow"] = (  # 0.95.0 (ridge_core.snow)
    Field("On", "Show snow", "bool", "The snow on the ground on the season's day (Timeline), drawn: white over the "
          "ground in Blender, a depth map in QGIS"),
    Field("Source", "Winter from", "choice", "Daymet's record for the site (Get winter weather), or the dates and "
          "depth typed below", choices=(("daymet", "Daymet"), ("typed", "Typed in"))),
    Field("FirstSnow", "First snow", "date", "The first lasting snow of the winter", depends="Source=typed"),
    Field("Melt", "Melted by", "date", "When the last of it has melted", depends="Source=typed"),
    Field("PeakDepth", "Deepest", "float", "The snow at its deepest in midwinter, on open level ground", 0.0, 200.0,
          1.0, 0, unit="in", depends="Source=typed"),
    Field("PileWhere", "Cleared snow piled", "choice", "Hardscape is cleared (shoveled or plowed): its snow banked "
          "on the soft ground beside it, or on the pile areas drawn (the list's +)", choices=(
              ("beside", "Beside each hardscape"), ("areas", "On the pile areas I draw"))),
    Field("PileHeight", "Piles at most", "float", "How high the banks of cleared snow beside the hardscape get "
          "before they spread wider (3 to 5 ft)", 3.0, 5.0, 0.5, 1, unit="ft"),
    Field("WindFrom", "Winter wind from", "float", "Where the prevailing winter wind comes from (degrees: north 0, "
          "east 90, west 270): it scours the open ground and drifts snow in the lee of banks, walls, buildings and "
          "evergreens", 0.0, 360.0, 15.0, 0, unit="°"),
    # 0.99.0 (Fen 261220): the plants' snow (Botaniq's winter models, or Ridge's lumps on any model) from this deep
    Field("PlantsFrom", "Plants snowy from", "float", "From this much snow on open ground the trees and shrubs show "
          "theirs (Blender): their model for winter, Botaniq's when there is one, else Ridge's snow on their own",
          0.0, 48.0, 0.5, 1, unit="in"),
    # 0.100.0 (Fen 261220: "the snow on trees should be a toggle check box under the seasons panel")
    Field("PlantsRidge", "Ridge's snow on plants", "bool", "Plants with no model for snow (Lib › Plants › With "
          "snow) are given Ridge's own: lumps on their leaves and needles, a coat along the top of their branches. "
          "Off: only the models for snow you set are shown (Blender)"),
)  # fmt: skip

FIELDS["Pond"] = (  # 0.95.0 (ridge_core.water)
    Field("WaterBy", "Water", "choice", "Where its water comes from: the design storm (the Wetness Index's, in "
          "Terrain Analysis) running off its catchment, or a level you give", choices=(
              ("storm", "The design storm"), ("level", "A level I give"))),
    Field("WaterLevel", "Level", "float", "The level it is filled to (true elevation). Above its lowest bank, what "
          "it can't hold spills over there and runs downhill, filling the low spots below", -1e5, 1e5, 0.25, 2,
          unit="L", depends="WaterBy=level"),
    # 0.99.0 (Fen 261220: "Im not sure what the outlet setting is supposed to do ... Ideally Im not trying to set a
    # given outside, but just let the water overflow"): none by default, tucked away; with none it spills over its
    # lowest bank by itself
    Field("Outlet", "Outlet", "choice", "Only for a pond with an outlet you design (for SWMM): a pipe (orifice) or "
          "an overflow (weir) at its lowest bank, at the invert you give; the water above the invert leaves by it. "
          "None (usual): it fills to its lowest bank and spills over there by itself", choices=(
              ("none", "None"), ("orifice", "Orifice (a pipe)"), ("weir", "Weir (an overflow)")),
          group="Outlet (optional)"),
    Field("OutletInvert", "Outlet invert", "float", "The outlet's lowest point (true elevation): the water above it "
          "leaves by it, at the pond's lowest bank", -1e5, 1e5, 0.25, 2, unit="L", depends="Outlet=orifice|weir",
          group="Outlet (optional)"),
    Field("OutletSize", "Outlet size", "float", "An orifice's diameter in inches, or a weir's crest length in feet "
          "(SWMM uses it: how fast the water leaves)", 0.0, 1000.0, 1.0, 1, depends="Outlet=orifice|weir",
          group="Outlet (optional)"),
    Field("StormType", "Storm spread (SWMM)", "choice", "How the design storm falls over its 24 hours in SWMM: NRCS "
          "Type III (the Northeast and the coasts) or Type II (most of the US). Every pond's", choices=(
              ("III", "NRCS Type III"), ("II", "NRCS Type II"))),
)  # fmt: skip

WIND_SHOW = (("speed", "Wind speed"), ("comfort", "Comfort (Lawson)"), ("safety", "Safety (gusts)"),
             ("chill", "Wind chill (winter)"), ("exposure", "Plants' exposure"))  # fmt: skip

# 0.103.0 (Fen 261220: "We dont have wind tolerance right now for species. You can just add wind tolerance and set
# to medium by default"): against its plants' exposure in a wind study
WIND_TOLERANCE = Field("WindTolerance", "Wind tolerance", "choice", "How much wind its plants take: those more "
                       "exposed than that in a wind study are said in their options (Medium when none is set)",
                       choices=(("Low", "Low"), ("Medium", "Medium"), ("High", "High")))  # fmt: skip

# 0.103.0 (ridge_core.windstudy; Fen 261220: "try all of these ... explore which are helpful")
FIELDS["WindStudy"] = (
    Field("Show", "Show", "choice", "What its heat map shows: the wind's mean speed at the height; Lawson's comfort "
          "(sitting, standing, strolling, walking, uncomfortable: the speed passed no more than 5% of the hours); "
          "safety (where gusts unbalance people more than 2 hours a year); wind chill (the coldest tenth of winter's "
          "hours); the plants' exposure (sheltered, moderate, exposed against the open field)", choices=WIND_SHOW),
    Field("Season", "Season", "choice", "Summer (May to September, trees in leaf), winter (December to March, trees "
          "bare but evergreens) or the whole year",
          choices=(("summer", "Summer (in leaf)"), ("winter", "Winter (bare)"), ("year", "The whole year"))),
    Field("Detail", "Detail", "choice", "Draft: 6 m cells, refined to 3 m at the ground and 1.5 m at buildings ("
          "about "
          "an hour for a site); Fine: half those (overnight)", choices=(("draft", "Draft"), ("fine", "Fine"))),
    Field("HeightFt", "Height", "float", "The height above the ground the heat map is at (Fen 261220: 4 ft by "
          "default)", 0.5, 200.0, 0.5, 1, unit="ft"),
    Field("Directions", "Directions", "str", "The wind's directions run (degrees it comes from, comma separated). "
          "Empty: from the wind rose, those that bring 95% of the wind (6 to 16)"),
    Field("Station", "Station", "choice", "NOAA's station whose hourly record is used (Find stations nearby lists "
          "them); every study's", choices=(("", "(Find stations nearby first)"),), group="The wind's record"),
    Field("FirstYear", "From", "int", "The record read from this year", 1950, 2100, 1, 0, group="The wind's record"),
    Field("LastYear", "To", "int", "The record read up to this year (the last full year by default)", 1950, 2100, 1,
          0, group="The wind's record"),
    Field("Roughness", "Site roughness", "choice", "What covers the land round the site, upwind: the station's open-"
          "field wind is carried to it (the log law)", choices=(("open", "Open: fields, lawns, water"),
                                                                ("scattered", "Scattered trees and houses"),
                                                                ("suburban", "Houses and gardens, woods' edges"),
                                                                ("woods", "Woods, a town")),
          group="The wind's record"),
)  # fmt: skip

FIELDS["Plan"] = (
    Field("Elevation", "Cut at elevation", "float", "The level the plan cuts at, looking down (true elevation)",
          -1e5, 1e5, 0.5, 2, unit="L"),
    Field("Depth", "Seen below", "float", "How far below the cut the plan shows things (0: all the way down)",
          0.0, 1e5, 1.0, 2, unit="L"),
    # 0.74.0 (Fen 261215: "the full model visible over the plan at say 20% opacity, with that opacity able to be
    # selected"): what the cut takes away, drawn faintly (Blender)
    Field("Ghost", "Show the rest", "bool", "What the plan's cut takes away still drawn, faintly, over it (Blender)"),
    Field("GhostOpacity", "Its opacity (%)", "float", "How strongly the rest is drawn over the plan (0 to 100)",
          0.0, 100.0, 5.0, 0, depends="Ghost"),
)  # fmt: skip

FIELDS["LinkedModel"] = (
    Field("ShiftX", "Shift east", "float", "Moved east as a whole, after its map position", -1e6, 1e6, 0.5, 2,
          unit="L"),
    Field("ShiftY", "Shift north", "float", "The whole model moved north by this much (negative: south)",
          -1e6, 1e6, 0.5, 2, unit="L"),
    Field("ShiftZ", "Shift up", "float", "Moved up (or down) as a whole", -1e4, 1e4, 0.1, 2, unit="L"),
    # 0.71.0 (Fen 261215: "about 3x too large ... can you add a "scale" input under shift up?")
    Field("Scale", "Scale", "float", "Made bigger or smaller as a whole, about its own origin (1: as their file has "
          "it; 0.3048: a model drawn in feet that was read as metres)", 0.001, 1000.0, 0.01, 4),
    Field("Rotation", "Turn", "float", "Turned about the project's center, anticlockwise", -360, 360, 0.5, 2,
          unit="°"),
)  # fmt: skip


ORIGIN_TEXT = {"scan": "Ridge Points", "here": "made here", "IFC": "from the IFC", "linked": "linked IFC"}


def building_items(project, sid=None) -> list:
    """Structures (0.33): every building, the phase that demolishes each, if any, first; the eye its own."""
    from .. import fromscan, phases, structures

    names = {p["id"]: p["name"] for p in phases.phases(project)}
    out = []
    for b in structures.buildings(project, sid):
        pid = fromscan.demolished_in(project, b)
        # (0.105.30: the phase that builds it, then the one that demolishes it, if any)
        built = fromscan.built_in(project, b)
        gone = names.get(pid, "—") if pid else ""
        # (from the start: the phase that demolishes it, as before; built later: that phase, then the other)
        when = f"{names.get(built, '?')}{' – ' + gone if gone else ''}" if built else gone or "—"
        it = Item(b.GlobalId, b.Name or "Building", None, when, "building")
        it.renamable = True
        it.shown = not structures.hidden(b)
        it.note = ORIGIN_TEXT[structures.origin(b)]
        out.append(it)
    return out


def building_options(project, guid) -> OptionsView:
    from dataclasses import replace

    from .. import fromscan, phases

    b = project.model.by_guid(guid)
    v = OptionsView(length=unit_text(project))
    built_f, f = FIELDS["Building"]
    every = phases.phases(project)
    # (0.105.55: gone from that phase on, so only a phase after the one it is built in; "Never", as every list's)
    made = fromscan.built_in(project, b) or (every[0]["id"] if every else "")
    after = [p for k, p in enumerate(every) if made in [q["id"] for q in every[:k]]]
    choices = ((KEEP_BUILDING, "Never"), *((p["id"], p["name"]) for p in after))
    first = every[0]["name"] if every else "the start"
    built = ((EXISTING_BUILDING, f"{first} (from the start)"), *((p["id"], p["name"]) for p in every[1:]))
    v.fields = [(replace(built_f, choices=built), fromscan.built_in(project, b) or EXISTING_BUILDING),
                (replace(f, choices=choices), fromscan.demolished_in(project, b) or KEEP_BUILDING)]  # fmt: skip
    from .. import linked

    if linked.is_linked(b):  # (0.46) an architect's model: where it goes, its layers below
        prm = linked.params(b)
        v.fields += [(lf, prm[lf.key]) for lf in FIELDS["LinkedModel"]]
        try:
            v.lines = linked.said(project, b)
        except linked.LinkError as e:
            v.lines = [f"⚠ {e}"]
        v.sublist = "linked_layers"
        v.buttons = [("building_select", LABELS["building_select"]),
                     ("linked_centre", LABELS["linked_centre"]),
                     ("building_remove_part", LABELS["building_remove_part"])]  # (0.105.35)  # fmt: skip
        if prm["removed"]:
            v.buttons.append(("building_restore_parts", LABELS["building_restore_parts"]))
        return v
    v.lines = fromscan.building_lines(project, b)
    v.buttons = [("structure_add", LABELS["structure_add"]), ("building_select", LABELS["building_select"])]
    if fromscan.is_light(b):  # (0.100.0, Fen 261220: "convert specific buildings to IFC after at my discretion")
        v.buttons.append(("building_make_ifc", LABELS["building_make_ifc"]))
    else:  # (0.105.35: one part of it taken out; a light building has none to take)
        v.buttons.append(("building_remove_part", LABELS["building_remove_part"]))
    return v


def linked_layer_items(project, guid) -> list[Item]:
    """A linked model's layers (0.46): how many elements each, its eye (one hidden in their file starts hidden)."""
    from .. import linked

    b = project.model.by_guid(guid)
    out = []
    for name, n, shown in linked.layer_rows(project, b):
        it = Item(name, name, None, str(n), "layer")
        it.shown = shown
        out.append(it)
    return out


def soil_carbon_view(project) -> dict:
    """Soils › Soil carbon (0.33): {on, fallback, choices, table (a line), lines (each phase's change, the
    caveats)}. Both apps draw it."""
    from .. import soilcarbon

    st = soilcarbon.settings(project)
    tbl = soilcarbon.table(project)
    out = {"on": st["on"], "fallback": st["fallback"],
           "choices": (("", LABELS["soil_carbon_fallback_none"]), *((c, c) for c in soilcarbon.UPLAND)),
           "table": f"The study's table: {len(tbl.rows):,} rows (office library)" if tbl
           else LABELS["soil_carbon_no_table"], "lines": []}  # fmt: skip
    if not st["on"]:
        return out
    try:
        for name, c in soilcarbon.by_phase(project, tbl):
            out["lines"] += soilcarbon.lines(project, c, name)
    except Exception as e:  # (said, never in the way of the panel)
        from .. import log

        log.caught(e, "soil carbon")
        out["lines"].append(f"Soil carbon couldn't be worked out: {e}")
    out["lines"] += [f"Source: {soilcarbon.SOURCE}.", *soilcarbon.CAVEATS]
    return out


def scan_trees_as_choices(project) -> list:
    """[(species id, its name and type)] for Trees come in as (0.105.23): the one in use first."""
    from .. import fromscan, plants
    from ..plantlibrary import species_name

    now = fromscan.tree_species(project, make=False)
    out = []
    for t in sorted(plants.species_types(project).values(), key=lambda t: (species_name(t) or t.Name or "").lower()):
        kind = "Forest" if plants.is_forest(t) else plants.plant_type(t)
        out.append((t.GlobalId, f"{species_name(t) or t.Name} ({kind})"))
    out.sort(key=lambda c: now is None or c[0] != now.GlobalId)
    return out or [("", "A Forest made for them")]


def scan_within_choices(project) -> list:
    """What trees and buildings are brought in within (0.100.0): [(key, label)]: the project area first (the
    default), the ground Ridge uses, all of the scan, then the context layers' outlines."""
    from .. import fromscan, zones

    return [(fromscan.WITHIN_GROUND, LABELS["scan_within_ground"]),  # (0.102.0: the default, first)
            (fromscan.WITHIN_PROJECT, LABELS["scan_within_project"]),
            (fromscan.WITHIN_ALL, LABELS["scan_within_all"]),
            *((n, n) for n in zones.property_layer_candidates(project))]  # fmt: skip


SCAN_BUILDINGS_AS = (("light", "scan_as_light"), ("ifc", "scan_as_ifc"))  # (0.100.0)


SCAN_SHOW = (("plants", "scan_show_plants"), ("points", "scan_show_points"), ("both", "scan_show_both"))


def scan_lines(run_label: str, last: list) -> list[str]:
    """Under the file: the run it is, and what bringing it in last did."""
    return [run_label, *last] if run_label else [LABELS["scan_none"], *last]


def check_lines(project) -> list[str]:
    """What the scan was unsure of, one line each."""
    from .. import fromscan

    return [f"{el.Name or '?'}: {why}" for el, why in fromscan.to_check(project)]


def line_weight_rows(project, app: str) -> list:
    """Lines (0.33): [(kind key, label, weight)] in this app's weights ("mm": QGIS; "blender")."""
    from .. import linework

    if project is None:
        return []
    return [(k.key, k.label, getattr(k, app)) for k in linework.kinds(project).values()]


# ---------- Cross-sections (0.34, Fen 261207: "a Cross-sections caret ... a list", in Terrain Operations)
# A cross-section is a base, pieces in order outward from it, then the cut and fill slopes (xsections.py).
# The list: every cross-section of the project and the presets; + copies the selected one under a new name;
# the bin asks first when something uses it. "Used by": how many Areas and Linears use it (a Linear's
# stations count it once).


def _xs_fields():
    from .. import xsections as x

    return (
        Field("name", "Name", "str", "The cross-section's name, in each Area's and Alignment's Cross-section dropdown "  # noqa: E501
              "and each station's"),
        Field("base_width", "Base width", "float", "The base's full width, centered on an Alignment's line (an Area: a "  # noqa: E501
              "bench outside its edge; 0 none)", 0, 1e4, 0.5, 2, unit="L", heading="Base"),
        Field("crown_in", "Crown", "float", "The base's middle this much above its edges (negative: a dip)",
              -48, 48, 0.25, 2, unit="in"),
        Field("cross_slope", "Cross slope", "float", "The whole base tilted across, as a percent", 0, 100, 0.5, 2,
              unit="%"),
        Field("cross_down", "Falls to the", "choice", "Which side is the low one, looking along the line from "
              "its start: Left side down, or "
              "Right side down",
              choices=x.CROSS_DOWN),
        Field("slopes_as", "Slopes as", "choice", "Cut and fill slopes typed as rise:run (1:3) or as a percent",
              choices=x.SLOPES_AS, heading="Cut and fill"),
        Field("cut_run", "Cut slope 1:", "float", "Cut sides rise 1 for every this much across (3: 1:3)",
              0.1, 1000, 0.5, 2, depends="slopes_as=ratio"),
        Field("fill_run", "Fill slope 1:", "float", "Fill sides fall 1 for every this much across (3: 1:3)",
              0.1, 1000, 0.5, 2, depends="slopes_as=ratio"),
        Field("cut_pct", "Cut slope", "float", "Cut sides rise this percent (33.3: 1:3)", 0.1, 1000, 1.0, 1,
              unit="%", depends="slopes_as=percent"),
        Field("fill_pct", "Fill slope", "float", "Fill sides fall this percent (33.3: 1:3)", 0.1, 1000, 1.0, 1,
              unit="%", depends="slopes_as=percent"),
    )  # fmt: skip


def _piece_fields(project=None):
    from .. import assemblies
    from .. import xsections as x

    walls = (("", "None (concrete)"),)
    if project is not None:
        walls += tuple((a.Name, a.Name) for a in assemblies.all_assemblies(project, assemblies.WALL))
    return (
        Field("side", "Side", "choice", "Which side of the line the piece is on, looking along the line from its "
              "start: "
              "Both sides, Left or Right", choices=x.SIDES),
        Field("at_next", "At the next station", "choice", "Where the next station's cross-section has no such "
              "piece: it stops there, or tapers to nothing between the stations (only this piece shrinks)",
              choices=x.AT_NEXT),
        Field("taper_over", "Taper over", "float", "How far along the line it takes to taper to nothing (0: all "
              "the way between the two stations)", 0, 1e5, 1, 2, unit="L", depends="at_next=taper"),
        Field("taper_at", "Tapering", "choice", "Which end of the stretch the taper is at: it ends at the next "
              "station (full size until then), or starts at this piece's own station (gone sooner)",
              choices=x.TAPER_AT, depends="at_next=taper"),
        Field("bottom_width", "Bottom width", "float", "How wide the swale's flat bottom is (0: a V)",
              0, 1e3, 0.5, 2, unit="L",
              depends="kind=swale"),
        Field("side_run", "Side slope 1:", "float", "Its sides fall 1 for every this much across", 0.1, 100, 0.5, 2,
              depends="kind=swale"),
        Field("depth", "Depth", "float", "From its edges down to its bottom", 0, 100, 0.25, 2, unit="L",
              depends="kind=swale"),
        Field("height", "Height", "float", "How much the ground steps at the wall", 0, 100, 0.25, 2, unit="L",
              depends="kind=wall"),
        Field("thickness", "Thickness", "float", "How thick the wall is, front to back", 0.05, 20, 0.05, 2, unit="L",
              depends="kind=wall"),
        Field("cap", "Cap", "float", "Its top above the ground it holds back", 0, 20, 0.25, 2, unit="L",
              depends="kind=wall"),
        Field("batter", "Batter (%)", "float", "How far the face that shows leans back into the ground it holds, as "
              "a percent of its height (8.33: 1 in 12); 0: upright", 0, 50, 1, 2, depends="kind=wall"),
        # 0.57.0 Foundation depth; 0.59.0 (Fen 261213): Embedment depth, from the lowest ground in front to the
        # bottom of its footing, the bottom level (stepped or flat), and its footing (footing.py)
        Field("embedment", "Embedment depth", "float", "From the lowest ground in front of the wall down to the "
              "bottom of its footing (or of the wall, with no footing)", 0, 50, 0.25, 2, unit="L",
              depends="kind=wall"),
        Field("bottom", "Bottom", "choice", "The bottom is level. Stepped: level runs, stepping down by the step "
              "height where the ground in front drops. Flat: one level for the whole wall", choices=WALL_BOTTOMS,
              depends="kind=wall"),
        Field("bottom_step", "Bottom step height", "float", "How far the bottom steps down at a time", 0.1, 20, 0.25,
              2, unit="L", depends="kind=wall&bottom=stepped||None"),
        Field("footing_depth", "Footing depth", "float", "The footing's thickness: the wall stands on it (0: no "
              "footing)", 0, 20, 0.25, 2, unit="L", depends="kind=wall"),
        Field("toe", "Toe width (front)", "float", "How far the footing reaches past the face, in front", 0, 50, 0.25,
              2, unit="L", depends="kind=wall"),
        Field("heel", "Heel width (back)", "float", "How far the footing reaches past the back, behind", 0, 50, 0.25,
              2, unit="L", depends="kind=wall"),
        Field("where", "In", "choice", "Where it is built: in cut (it holds the ground up beyond it), in fill (it "
              "holds the base up), or either, as the ground there is", choices=x.WALL_WHERE, depends="kind=wall"),
        Field("assembly", "Assembly", "choice", "What it is built of (Assemblies: a Wall); its volume and carbon in "
              "the HUD", choices=walls, depends="kind=wall", buttons=(("lib_assembly", "Edit…"),)),
        Field("curb_height_in", "Height", "float", "How high the curb's face stands above the base beside it",
              0, 48, 0.5, 2, unit="in", depends="kind=curb"),
        Field("curb_width", "Width", "float", "How wide the curb's top is", 0.1, 20, 0.25, 2, unit="L",
              depends="kind=curb"),
        Field("shoulder_width", "Width", "float", "How wide the shoulder is, out from the piece before it",
              0, 1e3, 0.5, 2, unit="L",
              depends="kind=shoulder"),
        Field("shoulder_slope", "Slope", "float", "Its fall across, as a percent (negative: down outward)", -100,
              100, 0.5, 2, unit="%", depends="kind=shoulder"),
    )  # fmt: skip


# 0.104.2: the Firm section's rows, in order: (key in ridge_core.firm, label, hover text)
FIRM_KEYS = ("Name", "Address", "Phone", "Email", "Website", "Author")
FIRM_ROWS = tuple((k, LABELS[f"firm_{k}"], TIPS[f"firm_{k}"]) for k in FIRM_KEYS)
LABELS.setdefault("xsections", "Cross-sections")
LABELS.setdefault("xsection_pieces", "Pieces")
LABELS.setdefault("xsection_preview", "Profile preview")  # 0.37 (Fen 261207/08): the cross-section drawn in 2D
LABELS.setdefault("xsection_preview_size", "Size")
TIPS.setdefault(
    "xsection_preview",
    "The selected cross-section drawn across, on a grid, true to scale: its base and pieces, and (dashed) the "
    "cut and fill slopes beyond them",
)
TIPS.setdefault("xsection_preview_size", "How large the picture is in the panel")
LIST_HEADERS.setdefault("plant_species", "Type")  # 0.43: Lib › Plants
LIST_TOOLS.setdefault("plant_species", {"add": None, "open": None})  # (a species comes in with its plants: Bio)
LABELS.setdefault("plant_species", "Plants")
TIPS.setdefault("plant_species", "Every species of the project: what it is. Its plants are in Bio › Planting")
LIST_HEADERS.setdefault("xsections", "Used by")
LIST_HEADERS.setdefault("xsection_pieces", "")
NOTE_HEADERS.setdefault("xsection_pieces", "Where")
LIST_TOOLS.setdefault("xsections", {"add": "Add a cross-section: a copy of the selected one, under a new name",
                                    "open": None})  # fmt: skip
LIST_TOOLS.setdefault("xsection_pieces", {"add": "Add a piece outward from the base: a swale, a retaining wall, a "
                                          "curb or a shoulder", "open": None})  # fmt: skip
TIPS.setdefault(
    "xsections",
    "The project's cross-sections: a base, pieces outward from it, cut and fill slopes. "
    "Choose one for an Area or an Alignment, or for a station",
)
TIPS.setdefault("xsection_pieces", "Its pieces outward from the base edge, in order (▲ ▼ to reorder)")
FIELDS["CrossSection"] = _xs_fields()
FIELDS["CrossSectionPiece"] = _piece_fields()


def xsection_names(project) -> list:
    from .. import profiles

    return profiles.choices(project)


def xsection_items(project, lib=None) -> list[Item]:
    """The cross-sections list: the project's (a • where it differs from the office library's), then the office
    library's the project doesn't have (0.43: the office library standard)."""
    from .. import profiles, xsectionlib, xsections

    out = []
    stored = set(profiles.names(project))
    have = profiles.choices(project)
    for name in have:
        n = len(xsections.users(project, name))
        it = Item(name, name, None, f"{n}", "xsection")
        it.renamable = True
        st = xsectionlib.status(project, name, lib) if lib is not None else ""
        if st in (xsectionlib.CHANGED, xsectionlib.NEWER):
            it.suffix = " •"
        tips = []
        if name not in stored:
            tips.append("A preset: stored in the project once it is changed or chosen")
        if st:
            tips.append(st)
        it.note_tip = "\n".join(tips)
        out.append(it)
    for name in lib.names() if lib is not None else ():
        if name in have:
            continue
        it = Item(OFFICE_ROW + name, name, None, "", "xsection_office")
        it.note_tip = xsectionlib.OFFICE_ONLY
        it.actions = (("xsection_pull", "save_local", TIPS["xsection_pull"]),)
        out.append(it)
    return out


def xsection_options(project, name, lib=None) -> OptionsView:
    from .. import profiles, xsectionlib, xsections

    v = OptionsView(length=unit_text(project))
    if str(name).startswith(OFFICE_ROW):  # (0.43) one only the office library has: bring it in
        v.lines = [f"{xsectionlib.OFFICE_ONLY}: bring it into this project to use it"]
        v.buttons = [("xsection_pull", LABELS["xsection_pull"])]
        return v
    prof = profiles.get(project, name) or profiles.preset(name, project)
    if prof is None:
        return v
    r = xsections.recipe(project, prof)
    vals = {"name": name, "base_width": r.base_width, "crown_in": r.crown_in, "cross_slope": r.cross_slope,
            "cross_down": r.cross_down, "slopes_as": r.slopes_as, "cut_run": r.cut_run, "fill_run": r.fill_run,
            "cut_pct": 100.0 / max(r.cut_run, 1e-9), "fill_pct": 100.0 / max(r.fill_run, 1e-9)}  # fmt: skip
    v.fields = [(f, vals[f.key]) for f in _xs_fields()]
    n = len(xsections.users(project, name))
    v.lines = [
        f"Used by {n} Area{'' if n == 1 else 's'} and Alignment{'' if n == 1 else 's'}: a change changes them "
        "all (Refresh to regrade)"
        if n
        else "Not used yet: choose it for an Area or an Alignment, or a station"
    ]
    if r.points is not None:
        v.lines.append(
            "Kept as its points from before 0.34 (its base is wider on one side): a change of its base "
            "or pieces makes it over as a recipe"
        )
    if name not in profiles.names(project):
        v.lines.append("A preset: stored in the project once it is changed or chosen")
    if lib is not None:  # 0.43: where it stands against the office library, and its two buttons
        st = xsectionlib.status(project, name, lib)
        v.lines.append({xsectionlib.LOCAL: "Only in this project", xsectionlib.OFFICE: "As in the office library",
                        xsectionlib.CHANGED: "Changed in this project since it came from the office library",
                        xsectionlib.NEWER: "The office library has a newer version"}[st])  # fmt: skip
        v.buttons.append(("xsection_push", LABELS["xsection_push"]))
        if st in (xsectionlib.CHANGED, xsectionlib.NEWER):
            v.buttons.append(("xsection_pull", LABELS["xsection_update"]))
    v.sublist = "xsection_pieces"
    return v


def xsection_piece_items(project, name) -> list[Item]:
    from .. import profiles, xsections

    prof = profiles.get(project, name) or profiles.preset(name, project)
    if prof is None:
        return []
    out = []
    for k, p in enumerate(xsections.recipe(project, prof).pieces):
        it = Item(str(k), xsections.piece_name(p), None, f"{k + 1}", "piece")
        it.note = xsections.piece_note(project, p)
        out.append(it)
    return out


def xsection_piece_options(project, name, k) -> OptionsView:
    from .. import profiles, xsections

    v = OptionsView(length=unit_text(project))
    prof = profiles.get(project, name) or profiles.preset(name, project)
    if prof is None:
        return v
    pieces = xsections.recipe(project, prof).pieces
    k = int(k)
    if not 0 <= k < len(pieces):
        return v
    p = pieces[k]
    now = dict(p)
    for f in _piece_fields(project):
        if depends_met(f, now):
            default = xsections.PIECE_DEFAULTS.get(p["kind"], {}).get(f.key, xsections.COMMON.get(f.key))
            v.fields.append((f, p.get(f.key, default)))
    return v


# ---------- materials (0.44, Fen 261210; ridge_core.materials) ----------

FIELDS["Material"] = (
    Field("color", "Color", "color", "Its color: what QGIS fills with, and what IFC viewers show"),
    Field("pattern", "Pattern", "choice", "How it looks in Blender. Speckled: fine grain (concrete, asphalt, "
          "sand). Stones: "
          "rounded cells (gravel). Bricks: rows of pavers. Boards: decking. A picture: an image of it, repeated",
          choices=(("noise", "Speckled"), ("voronoi", "Stones"), ("brick", "Bricks"), ("boards", "Boards"),
                   ("picture", "A picture"))),  # fmt: skip
    Field("picture", "Picture", "str", "A picture of it (an image file), repeated at its scale: kept in the office "
          "library's Materials folder when written there", buttons=(("material_picture", "Choose…"),),
          depends="pattern=picture"),
    Field("size", "Scale", "float", "How many feet one repeat of its pattern or picture covers on the ground (a "
          "paver's 8 in: 0.67)", 0.01, 100.0, 0.05, 2, unit="ft"),
    Field("category", "Category", "str", "What kind of material it is (IFC's category: Concrete, Aggregate, Wood …)"),
)  # fmt: skip
LABELS.setdefault("material_push", "Write to the office library")
LABELS.setdefault("material_pull", "Take the office library's")
LABELS.setdefault("material_preview", "Preview")
TIPS.setdefault(
    "material_push",
    "Write this material's look to the office library (its picture copied there), so "
    "everyone's projects are offered it",
)
TIPS.setdefault("material_pull", "Take the office library's look of this material into the project")
TIPS.setdefault("lib_material", "Edit this material in Lib › Materials: its color, pattern or picture, and scale")
TIPS.setdefault("material_picture", "Choose a picture of it (an image file)")


def material_items(project, lib=None) -> list[Item]:
    """The materials (0.44): the project's and Ridge's own, then the office library's the project doesn't have. From:
    Project (its own look), Ridge (as Ridge starts it), Office (only in the office library); a • where the
    project's differs from the office's."""
    from .. import materials

    out = []
    have = materials.names(project)
    for n in have:
        lk = materials.look(project, n)
        st = materials.status(project, n, lib)
        info = "Project" if lk["own"] else "Ridge"
        out.append(Item(n, n, None, info, "material", renamable=lk["own"], suffix=" •" if st == "changed" else "",
                        note_tip="It differs from the office library's" if st == "changed" else ""))  # fmt: skip
    if lib is not None:
        for n in sorted(lib.rows, key=str.lower):
            if n not in have:
                out.append(Item(n, n, None, "Office", "material"))
    return out


def material_options(project, name, lib=None) -> OptionsView:
    """A material's look and what can be done with it; an office-only one: only taking it."""
    from .. import materials

    v = OptionsView(length=unit_text(project))
    if lib is not None and name in lib.rows and name not in materials.names(project):
        v.lines = ["Only in the office library: take it to use it here"]
        v.buttons = [("material_pull", LABELS["material_pull"])]
        return v
    lk = materials.look(project, name)
    vals = {"color": materials._hex(lk["rgb"]), "pattern": lk["pattern"], "picture": lk["picture"],
            "size": float(lk["size"]), "category": lk["category"]}  # fmt: skip
    for f in FIELDS["Material"]:
        if f.depends and "=" in f.depends:
            key, val = f.depends.split("=")
            if vals.get(key) != val:
                continue
        v.fields.append((f, vals[f.key]))
    n = materials.users(project, name)
    v.lines = [f"Used by {n} layer{'s' if n != 1 else ''} of the assemblies" if n else "No assembly uses it yet"]
    if lk["pattern"] == "picture" and lk["picture"] and materials.picture_path(project, lk) is None:
        v.lines.append(f"⚠ The picture “{lk['picture']}” isn't found on this computer: its color is shown")
    if lib is not None:
        v.buttons = [("material_push", LABELS["material_push"])]
        if materials.status(project, name, lib) == "changed":
            v.buttons.append(("material_pull", LABELS["material_pull"]))
    return v
