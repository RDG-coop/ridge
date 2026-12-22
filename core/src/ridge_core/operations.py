"""Terrain operations: the ordered list each phase applies to its starting terrain.

An operation is an element of a registered kind (kinds.OperationKind): a pad (Ridge_Pad)
or a TIN (Ridge_Operation, see tin) today. All carry Order and Enabled; pads keep their
own Ridge_Pad set and gain a Ridge_Operation set when reordered or switched off.
Operations belong to a phase like any element, and
design states can override them: switching one off, reordering or changing a setting in
an iteration is stored as that state's override (Base keeps its own values).

Timings and reports from the last computation are kept in memory (project.op_info),
not in the file.
"""

from __future__ import annotations

import json

from . import kinds, states
from .pset_cache import cached_pset

AREA, LINEAR, TIN = "Area", "Linear", "TIN"  # the built-in kinds (see kinds.OperationKind)
PAD = AREA  # (0.8.5 and earlier: pads, now Areas)


def kind(el) -> str | None:
    """The key of an element's operation kind ("Pad", "TIN" ...), or None if it isn't an operation."""
    k = kinds.operation(el)
    return k.key if k else None


def all_operations(project) -> list:
    return [el for el in project.model.by_type("IfcAnnotation") if kinds.operation(el)]


def _base_value(el, key, default):
    p = cached_pset(el, "Ridge_Operation") or {}
    if key == "order":
        if "Order" in p:
            return float(p["Order"])
        q = cached_pset(el, "Ridge_Pad") or {}
        return float(q.get("Order", 1000.0 + el.id() * 1e-6))
    if key == "enabled":
        return bool(p.get("Enabled", True))
    if key == "params":
        return json.loads(p.get("Params") or "{}")
    return default


def get(project, el, sid, key, default=None):
    """An operation's order / enabled / params in state sid (overrides, else Base)."""
    for s in states.chain(project, sid):
        if states.is_base(project, s):
            break
        entry = states.override(el, s)
        if key in entry:
            return entry[key]
    return _base_value(el, key, default)


def set_value(project, el, sid, key, value):
    """Set order / enabled / params in sid (Base: the element; iteration: an override)."""
    project.forget("stale")
    if states.is_base(project, sid):
        p = cached_pset(el, "Ridge_Operation") or {}
        props = {"RidgeKind": p.get("RidgeKind") or kind(el)}
        if key == "order":
            props["Order"] = float(value)
        elif key == "enabled":
            props["Enabled"] = bool(value)
        elif key == "params":
            props["Params"] = json.dumps(value)
        project.set_pset(el, "Ridge_Operation", props)
    else:
        states.set_override_value(project, el, sid, key, value)


def operations(project, sid) -> list:
    """The operations of sid's phase visible in sid, in order."""
    from . import phases

    pid = phases.phase_of_state(project, sid)
    out = []
    for el in all_operations(project):
        pe = phases.phase_of(project, el)
        if (pe == pid or (pe is None and pid == "proposed")) and states.visible(project, el, sid):
            out.append(el)
    return sorted(out, key=lambda e: (get(project, e, sid, "order"), e.id()))


def enabled(project, el, sid) -> bool:
    return bool(get(project, el, sid, "enabled"))


def next_order(project, sid) -> float:
    ops = operations(project, sid)
    return (max(get(project, e, sid, "order") for e in ops) + 1.0) if ops else 1.0


def move(project, el, sid, step: int) -> bool:
    """Move an operation up (-1) or down (+1) in sid's list. Returns True if it moved."""
    ops = operations(project, sid)
    i = ops.index(el)
    j = i + step
    if not 0 <= j < len(ops):
        return False
    ops[i], ops[j] = ops[j], ops[i]
    for n, e in enumerate(ops):  # renumber: plain 1, 2, 3 ...
        if get(project, e, sid, "order") != n + 1:
            set_value(project, e, sid, "order", float(n + 1))
    return True


def reorder(project, sid, guids) -> bool:
    """Put sid's operations in the given order (GlobalIds; others keep their place at the end).
    Returns True if anything changed (drag and drop in the list)."""
    ops = operations(project, sid)
    by = {e.GlobalId: e for e in ops}
    new = [by[g] for g in guids if g in by]
    new += [e for e in ops if e not in new]
    if new == ops:
        return False
    for n, e in enumerate(new):
        if get(project, e, sid, "order") != n + 1:
            set_value(project, e, sid, "order", float(n + 1))
    return True


def rename(project, el, name: str) -> bool:
    """Rename an operation (its name is shared by every state). True if it changed."""
    name = (name or "").strip()
    if not name or name == el.Name:
        return False
    el.Name = name
    return True


def remove(project, el, sid):
    """Remove an operation (and, for a TIN or an Area, its inputs: 0.59.0) from sid."""
    from . import areatin, tin

    if kind(el) == TIN:
        for inp in tin.input_elements(project, el, sid):
            states.remove(project, inp, sid)
    elif areatin.is_area(el):
        for inp in areatin.inputs(project, el, sid):
            states.remove(project, inp, sid)
    if areatin.is_design(el):  # (0.80.0: and what is on its sides)
        for inp in areatin.inputs(project, el, sid, areatin.SIDES):
            states.remove(project, inp, sid)
    states.remove(project, el, sid)


def info(project, el) -> dict:
    """Timing ("seconds") and report of the operation's last computation in this session."""
    return project.op_info.get(el.GlobalId, {})


def record(project, el, **kw):
    """Remember something about an operation's last computation (in memory only)."""
    project.op_info.setdefault(el.GlobalId, {}).update(kw)


_record = record  # the name used before 0.8


class OperationsFailed(RuntimeError):
    """Raised for the panel after a Refresh in which operations failed (Fen 261203: "the terrain
    operations are failing ... but Im not seeing an error. ... it should throw an error in the
    same manner as the refresh errors"). The Refresh itself finished: the rest of the operations
    ran and the terrain was written."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        n = len(problems)
        super().__init__(
            f"{n} terrain operation{'s' if n > 1 else ''} failed; the others ran: " + "; ".join(problems)
        )


def errors(project, sid) -> list[str]:
    """What went wrong in the operations of sid at their last run, one line each ("T2 First
    Grading: …"), in run order."""
    from .grading import tag_of

    out = []
    for el in operations(project, sid):
        err = info(project, el).get("error")
        if err and enabled(project, el, sid):
            tag = tag_of(el)
            out.append(f"{(tag + ' ') if tag else ''}{el.Name or 'Operation'}: {err}")
    return out


def signature(project, sid) -> list:
    """Everything the operations of sid contribute to its terrain (for change detection):
    each one's place, whether it runs, and what its kind says matters about it."""
    sig = []
    for el in operations(project, sid):
        k = kinds.operation(el)
        entry = [el.GlobalId, k.key, get(project, el, sid, "enabled"), get(project, el, sid, "order")]
        sig.append(entry + k.signature(project, el, sid))
    return sig
