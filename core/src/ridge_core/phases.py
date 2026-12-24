"""Phases: an ordered list of project stages, each holding its own design states.

Model
-----
* Each phase is a standard IfcTask in an IfcWorkSchedule ("Ridge phases"), the structure
  4D tools read. The task is the record of the phase (since 0.8; before, the list was JSON
  text on the IfcProject and the tasks only mirrored it): its Name is the phase's name, its
  Identification "Ridge:<id>", and its property set Ridge_Phase holds what the phase starts
  from (``Start``: "survey", the project DEM, or the id of an earlier phase, whose finished
  terrain, its Base, this phase starts from), the id of its Base design state (``Base``)
  and its place in the list (``Order``). An IfcRelSequence from the starting phase's task
  shows the same start to other software.
* The task's Status says how the phase relates to current conditions ("Historic",
  "Existing" or "Proposed"); the "current conditions" phase is a marker kept on the
  schedule (Ridge_PhaseSchedule.Current).
* Elements belong to a phase through a standard IfcRelAssignsToProcess (one
  relationship per element, so two people adding elements never edit the same
  relationship). Elements with no phase (context, surveys, survey terrain)
  appear in every phase.
* An element of phase Q appears in phase P if Q is P or in P's start chain,
  as Q's Base had it; operations (pads, TINs) and earthworks appear only in
  their own phase (each element kind says which: kinds.carries_forward).

Design states belong to phases (see states). The Proposed phase's Base keeps the id
"base", so files from before phases open unchanged.
"""

from __future__ import annotations

import json
import uuid

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element

from .pset_cache import cached_pset

SURVEY = "survey"
STARTING = "start:"  # "start:<phase id>": the same starting terrain as that phase (Fen 0.9.0)


def resolve_start(project, start: str) -> str:
    """What a start value builds on: SURVEY or a phase id (that phase's ending terrain).
    "start:<id>" is that phase's own start, followed until it is one of those."""
    by = {p["id"]: p for p in phases(project)}
    seen = set()
    while isinstance(start, str) and start.startswith(STARTING) and start not in seen:
        seen.add(start)
        other = by.get(start[len(STARTING) :])
        start = other["start"] if other is not None else SURVEY
    return SURVEY if isinstance(start, str) and start.startswith(STARTING) else start


SCHEDULE_NAME = "Ridge phases"
TASK_PREFIX = "Ridge:"


PSET_PHASE = "Ridge_Phase"
PSET_SCHEDULE = "Ridge_PhaseSchedule"
LEGACY_PSET = "Ridge_Phases"  # format 1: the phase list as JSON on the IfcProject
LEGACY_SIGNATURES = "Ridge_Grading"  # format 1: every state's regrade fingerprint in one JSON


# ---------- registry ----------


def _tasks(project) -> dict:
    """{phase id: its IfcTask}."""
    return {
        t.Identification[len(TASK_PREFIX) :]: t
        for t in project.model.by_type("IfcTask")
        if (t.Identification or "").startswith(TASK_PREFIX)
    }


def _read(project) -> dict:
    rows = []
    for pid, t in _tasks(project).items():
        p = cached_pset(t, PSET_PHASE)
        if p:
            rows.append(
                (
                    float(p.get("Order", 0.0)),
                    t.id(),
                    {"id": pid, "name": t.Name, "start": p["Start"], "base": p["Base"]},
                )
            )
    if rows:
        ws = next((w for w in project.model.by_type("IfcWorkSchedule") if w.Name == SCHEDULE_NAME), None)
        current = (cached_pset(ws, PSET_SCHEDULE) or {}).get("Current") if ws else None
        return {"phases": [r[2] for r in sorted(rows, key=lambda r: r[:2])], "current": current}
    legacy = cached_pset(project.ifc_project, LEGACY_PSET) or {}
    if legacy.get("Phases"):
        return {"phases": json.loads(legacy["Phases"]), "current": legacy.get("Current")}
    return {}


def _raw(project) -> dict:
    raw = project.cached("phases", lambda: _read(project))
    return {"phases": [dict(p) for p in raw["phases"]], "current": raw["current"]} if raw else {}


def _save(project, phases_list, current):
    """Make the stored phases match the list, touching only the tasks that differ."""
    for i, p in enumerate(phases_list):
        t = _task(project, p["id"], p["name"])
        want = {"Start": p["start"], "Base": p["base"], "Order": float(i)}
        have = cached_pset(t, PSET_PHASE) or {}
        diff = {k: v for k, v in want.items() if have.get(k) != v}
        if diff:
            project.set_pset(t, PSET_PHASE, diff)
    ws = _schedule(project)
    if (cached_pset(ws, PSET_SCHEDULE) or {}).get("Current") != (current or ""):
        project.set_pset(ws, PSET_SCHEDULE, {"Current": current or ""})
    project.remove_pset(project.ifc_project, LEGACY_PSET)
    project.forget("phases", "stale")
    _sync_tasks(project, phases_list, current)
    project.forget("phases", "stale")  # (syncing read them back before the tasks had their new names)


def _migrate(project) -> bool:
    """Format 1 -> 2: phases, states and regrade fingerprints out of JSON text on the
    IfcProject into tasks and groups. True if anything was converted."""
    from . import states

    changed = False
    legacy = cached_pset(project.ifc_project, LEGACY_PSET) or {}
    if legacy.get("Phases"):
        _save(project, json.loads(legacy["Phases"]), legacy.get("Current"))
        changed = True
    registry = states.StateRegistry.of(project)
    old_states = registry.legacy()
    if old_states is not None:
        registry.save(old_states)
        changed = True
    sigs = cached_pset(project.ifc_project, LEGACY_SIGNATURES) or {}
    if sigs:
        for sid, sig in json.loads(sigs.get("Signatures") or "{}").items():
            if sid in registry.groups():
                registry.set_signature(sid, sig)
        project.remove_pset(project.ifc_project, LEGACY_SIGNATURES)
        changed = True
    return changed


def phases(project) -> list[dict]:
    """The phases in order: [{id, name, start, base}]. Creates the default two if missing."""
    raw = _raw(project)
    if not raw:
        ensure(project)
        raw = _raw(project)
    return raw["phases"]


def phase(project, pid) -> dict:
    return next(p for p in phases(project) if p["id"] == pid)


def current_conditions(project) -> str:
    """The phase marked as current conditions (earlier: historic; later: proposed)."""
    raw = _raw(project) or {}
    cur = raw.get("current")
    ids = [p["id"] for p in phases(project)]
    return cur if cur in ids else ids[0]


def set_current_conditions(project, pid):
    _save(project, phases(project), pid)


def ensure(project) -> bool:
    """Set up phases on a file that has none (new, or from before 0.6.3). Returns True if changed.

    Two phases are made: Existing (from the survey) and Proposed (from Existing). Everything
    designed so far (Base and its iterations, pads, proposed terrain, earthworks, plants,
    objects) becomes the Proposed phase."""
    from . import states

    changed = _migrate(project)
    if _raw(project):
        return changed
    lst = [
        {"id": "existing", "name": "Existing", "start": SURVEY, "base": "base-existing"},
        {"id": "proposed", "name": "Proposed", "start": "existing", "base": states.BASE},
    ]
    _save(project, lst, "existing")
    reg = states._registry(project)
    for s in reg:
        s.setdefault("phase", states.DEFAULT_PHASE)
    if not any(s["id"] == "base-existing" for s in reg):
        reg.insert(0, {"id": "base-existing", "name": "Base", "parent": None, "phase": "existing"})
    states._save_registry(project, reg)
    for el in _designed_elements(project):
        assign(project, el, "proposed")
    return True


def _designed_elements(project):
    """Elements made by design work (not context, surveys or survey terrain)."""
    m = project.model
    out = []
    for el in m.by_type("IfcProduct"):
        if el.is_a("IfcSpatialElement"):
            continue
        if el.is_a("IfcGeographicElement"):
            p = cached_pset(el, "Ridge_Terrain")
            if p:
                if p.get("Status") == "NEW":
                    out.append(el)
                continue
            if cached_pset(el, "Ridge_Context"):
                continue
            out.append(el)  # plants
        elif el.is_a("IfcAnnotation"):
            if cached_pset(el, "Ridge_Pad"):
                out.append(el)
        elif el.is_a("IfcEarthworksCut") or el.is_a("IfcEarthworksFill"):
            out.append(el)
        elif el.is_a("IfcBuildingElementProxy") or el.is_a("IfcFurnishingElement"):
            if cached_pset(el, "Ridge_Context"):
                continue
            out.append(el)
    return out


def add_phase(project, name: str, start: str | None = None, before: str | None = None) -> str:
    """Add a phase (at the end, or before another). Its start defaults to the phase before it."""
    from . import states

    lst = phases(project)
    pid = uuid.uuid4().hex[:8]
    idx = len(lst) if before is None else [p["id"] for p in lst].index(before)
    if start is None:
        start = lst[idx - 1]["id"] if idx > 0 else SURVEY
    base = f"base-{pid}"
    lst.insert(idx, {"id": pid, "name": name, "start": start, "base": base})
    _save(project, lst, current_conditions(project))
    reg = states._registry(project)
    reg.append({"id": base, "name": "Base", "parent": None, "phase": pid})
    states._save_registry(project, reg)
    return pid


def rename_phase(project, pid, name):
    lst = phases(project)
    next(p for p in lst if p["id"] == pid)["name"] = name
    _save(project, lst, current_conditions(project))


def phase_date(project, pid) -> str:
    """The phase's date, "YYYYMMDD" (Fen 261130: that format), or "" when none: its task's
    ScheduleStart, standard IFC (IfcTaskTime, which holds it as YYYY-MM-DD)."""
    t = _tasks(project).get(pid)
    tt = getattr(t, "TaskTime", None) if t is not None else None
    start = getattr(tt, "ScheduleStart", None) if tt is not None else None
    return str(start)[:10].replace("-", "") if start else ""


def parse_date(text: str) -> str:
    """ "YYYYMMDD" (or "YYYY-MM-DD") as "YYYY-MM-DD"; "" stays ""; anything else a clear error."""
    import datetime

    text = (text or "").strip()
    if not text:
        return ""
    digits = text.replace("-", "")
    try:
        if len(digits) != 8 or not digits.isdigit():
            raise ValueError
        return datetime.date(int(digits[:4]), int(digits[4:6]), int(digits[6:])).isoformat()
    except ValueError:
        raise ValueError(f"“{text}” isn't a date: write it YYYYMMDD, like 20270415") from None


def set_phase_date(project, pid, date: str) -> None:
    """Set (or with "" clear) the phase's date, "YYYYMMDD" (or "YYYY-MM-DD")."""
    date = parse_date(date)
    t = _tasks(project).get(pid) or _task(project, pid)
    tt = t.TaskTime
    if tt is None:
        if not date:
            return
        tt = ifcopenshell.api.run("sequence.add_task_time", project.model, task=t)
    tt.ScheduleStart = f"{date}T00:00:00" if date else None
    project.forget("phases", "stale")


def set_start(project, pid, start: str):
    """Choose what a phase starts from: "survey" (the DEM), an earlier phase (its ending terrain)
    or "start:<earlier phase>" (that phase's starting terrain, Fen 0.9.0)."""
    lst = phases(project)
    ids = [p["id"] for p in lst]
    other = start[len(STARTING) :] if start.startswith(STARTING) else start
    if start != SURVEY and (other not in ids or ids.index(other) >= ids.index(pid)):
        raise ValueError("A phase can only start from the DEM or an earlier phase's starting or ending terrain")
    next(p for p in lst if p["id"] == pid)["start"] = start
    _save(project, lst, current_conditions(project))


def remove_phase(project, pid):
    """Remove an empty phase (no elements, no iterations). Phases starting from it start from its start."""
    from . import states

    lst = phases(project)
    if len(lst) <= 1:
        raise ValueError("A project needs at least one phase")
    if any(phase_of(project, el) == pid for el in project.model.by_type("IfcProduct")):
        raise ValueError("This phase still has content; remove it first")
    gone = next(p for p in lst if p["id"] == pid)
    for p in lst:
        if p["start"] in (pid, STARTING + pid):
            p["start"] = gone["start"]
    lst = [p for p in lst if p["id"] != pid]
    cur = current_conditions(project)
    _save(project, lst, cur if cur != pid else lst[0]["id"])
    states._save_registry(project, [s for s in states._registry(project) if s.get("phase") != pid])


def phase_contents(project, pid) -> dict:
    """What deleting a phase takes with it: {"elements": made in it, "states": its states'
    names, "later": the phases that start from its terrain}."""
    from . import states

    els = [el for el in project.model.by_type("IfcProduct") if not el.is_a("IfcSpatialElement")
           and phase_of(project, el) == pid]  # fmt: skip
    names = [s["name"] for s in states._registry(project) if (s.get("phase") or "proposed") == pid]
    later = [p["name"] for p in phases(project) if p["id"] != pid and p["start"] in (pid, STARTING + pid)]
    return {"elements": els, "states": names, "later": later}


def delete_phase(project, pid) -> dict:
    """Delete a phase (Fen 261201: "a trash can to the right of the edit icon next to the phase"):
    with everything made in it (its terrain operations, plants, hardscape ...; built things gone
    from later phases too) and its states. Phases that started from its terrain start from what it
    started from. Returns phase_contents."""
    from . import states

    if len(phases(project)) <= 1:
        raise ValueError("A project needs at least one phase")
    what = phase_contents(project, pid)
    mine = {s["id"] for s in states._registry(project) if (s.get("phase") or "proposed") == pid}
    for el in what["elements"]:
        remove_element(project, el)
    for el in states.stateful_elements(project):  # (other phases' elements its states changed)
        ov = states._overrides(el)
        if mine & set(ov):
            states._save_overrides(project, el, {k: v for k, v in ov.items() if k not in mine})
    project.forget()
    remove_phase(project, pid)
    project.forget()
    return what


def start_chain(project, pid) -> list[str]:
    """The phase and the phases its terrain builds on, nearest first (survey not included)."""
    by = {p["id"]: p for p in phases(project)}
    out = []
    while pid in by and pid not in out:
        out.append(pid)
        pid = resolve_start(project, by[pid]["start"])
    return out


def base_of(project, pid) -> str:
    return phase(project, pid)["base"]


def phase_of_state(project, sid) -> str:
    """The phase a design state belongs to."""
    from . import states

    for s in states._registry(project):
        if s["id"] == sid:
            return s.get("phase") or "proposed"
    raise KeyError(sid)


def move_phase(project, pid, step: int) -> bool:
    """A phase earlier (step -1) or later (+1) in the timeline (0.45, Fen 261210: phases as a list that can be
    reordered). Refused, in plain words, when a phase would then start from a later one."""
    lst = phases(project)
    ids = [p["id"] for p in lst]
    i = ids.index(pid)
    j = i + step
    if not 0 <= j < len(lst):
        return False
    lst[i], lst[j] = lst[j], lst[i]
    order = [p["id"] for p in lst]
    for k, ph in enumerate(lst):
        st = ph["start"]
        other = st[len(STARTING) :] if st.startswith(STARTING) else st
        if st != SURVEY and other in order and order.index(other) >= k:
            names = {p["id"]: p["name"] for p in lst}
            raise ValueError(
                f"“{ph['name']}” starts from “{names[other]}”, which would then come after it. Change what "
                f"“{ph['name']}” starts from first (its options below the list)."
            )
    _save(project, lst, current_conditions(project))
    return True


def states_of(project, pid) -> list[dict]:
    from . import states

    return [s for s in states._registry(project) if (s.get("phase") or "proposed") == pid]


def later_phases(project, pid) -> list[str]:
    """Phases whose start chain includes pid (they build on its terrain)."""
    return [p["id"] for p in phases(project) if p["id"] != pid and pid in start_chain(project, p["id"])]


# ---------- element membership ----------


def phase_of(project, el) -> str | None:
    """The phase an element belongs to (None: shown in every phase)."""
    for rel in getattr(el, "HasAssignments", None) or []:
        if rel.is_a("IfcRelAssignsToProcess"):
            task = rel.RelatingProcess
            ident = getattr(task, "Identification", None) or ""
            if task.is_a("IfcTask") and ident.startswith(TASK_PREFIX):
                return ident[len(TASK_PREFIX) :]
    return None


def assign(project, el, pid):
    """Put an element in a phase (replacing any earlier phase)."""
    if phase_of(project, el) == pid:
        return
    unassign(project, el)
    task = _task(project, pid)
    project.model.createIfcRelAssignsToProcess(ifcopenshell.guid.new(), None, None, None, [el], None, task, None)


def unassign(project, el):
    for rel in list(getattr(el, "HasAssignments", None) or []):
        if rel.is_a("IfcRelAssignsToProcess") and (rel.RelatingProcess.Identification or "").startswith(TASK_PREFIX):
            if len(rel.RelatedObjects) == 1:
                project.model.remove(rel)
            else:
                rel.RelatedObjects = [o for o in rel.RelatedObjects if o != el]


def remove_element(project, el):
    """Delete an element, with its phase assignment."""
    unassign(project, el)
    ifcopenshell.api.run("root.remove_product", project.model, product=el)


PSET_LIFE = "Ridge_Life"
NEVER = ""  # Demolished in: never


def demolished_in(el) -> str:
    """The phase from which a built thing is gone ("" never): 0.105.55, Fen 261224 ("Created in", "Demolished
    In": "the Demolished in would always default to Never")."""
    from .pset_cache import cached_pset

    return str((cached_pset(el, PSET_LIFE) or {}).get("DemolishedIn") or "")


def can_demolish_in(project, el) -> list[str]:
    """The phases a thing can be demolished in: those after the one it was created in that build on it."""
    made = phase_of(project, el)
    if made is None:
        return []
    return [p["id"] for p in phases(project) if p["id"] != made and made in start_chain(project, p["id"])]


def set_demolished(project, el, pid: str) -> None:
    """A built thing is gone from phase pid on ("" or None: never). It must be a phase after the one it was created
    in: a ValueError says so."""
    pid = str(pid or "")
    if pid and pid not in can_demolish_in(project, el):
        made = phase_of(project, el)
        name = phase(project, made)["name"] if made is not None else "no phase"
        raise ValueError(f"It can only be demolished in a phase after the one it was created in ({name})")
    project.set_pset(el, PSET_LIFE, {"DemolishedIn": pid or None})
    project.forget("demolished")


def gone_in(project, el, pid) -> bool:
    """Whether a thing was demolished in phase pid or a phase pid builds on."""
    d = demolished_in(el)
    return bool(d) and d in start_chain(project, pid)


def carries_forward(el) -> bool:
    """Built things carry into later phases; operations and earthworks stay in their own
    (each element kind says which: kinds.carries_forward)."""
    from . import kinds

    return kinds.carries_forward(el)


# ---------- standard IFC mirror ----------


def _schedule(project):
    m = project.model
    for ws in m.by_type("IfcWorkSchedule"):
        if ws.Name == SCHEDULE_NAME:
            return ws
    ws = ifcopenshell.api.run("sequence.add_work_schedule", m, name=SCHEDULE_NAME)
    ws.PredefinedType = "PLANNED"
    return ws


def _task(project, pid, name=None):
    m = project.model
    for t in m.by_type("IfcTask"):
        if t.Identification == TASK_PREFIX + pid:
            return t
    name = name if name is not None else phase(project, pid)["name"]
    t = ifcopenshell.api.run("sequence.add_task", m, work_schedule=_schedule(project), name=name)
    t.Identification = TASK_PREFIX + pid
    t.PredefinedType = "CONSTRUCTION"
    return t


def _sync_tasks(project, lst, current):
    """Keep the IfcTasks named, labeled and sequenced like the phases."""
    m = project.model
    ids = [p["id"] for p in lst]
    ci = ids.index(current) if current in ids else 0
    tasks = {}
    for i, p in enumerate(lst):
        t = tasks[p["id"]] = _task(project, p["id"], p["name"])
        want = {
            "Name": p["name"],
            "Status": "Historic" if i < ci else ("Existing" if i == ci else "Proposed"),
            "Description": "Starts from the survey"
            if resolve_start(project, p["start"]) == SURVEY
            else f"Starts from phase {resolve_start(project, p['start'])}",
        }
        for attr, value in want.items():
            if getattr(t, attr) != value:
                setattr(t, attr, value)
    for t in m.by_type("IfcTask"):
        ident = t.Identification or ""
        if ident.startswith(TASK_PREFIX) and ident[len(TASK_PREFIX) :] not in ids:
            for rel in list(t.OperatesOn or []):
                m.remove(rel)
            ifcopenshell.api.run("sequence.remove_task", m, task=t)
    # the start of each phase, as a standard sequence between tasks
    for p in lst:
        t = tasks[p["id"]]
        want = tasks.get(resolve_start(project, p["start"]))
        found = False
        for rel in list(t.IsSuccessorFrom or []):
            if (rel.RelatingProcess.Identification or "").startswith(TASK_PREFIX):
                if rel.RelatingProcess == want and not found:
                    found = True
                else:
                    m.remove(rel)
        if want is not None and not found:
            m.createIfcRelSequence(ifcopenshell.guid.new(), None, None, None, want, t, None, "FINISH_START", None)
