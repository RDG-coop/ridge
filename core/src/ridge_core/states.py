"""States: Base plus user-named iterations, stored in the IFC file.

Model
-----
* Each design state is a standard IfcGroup (ObjectType "RidgeDesignState") named as the
  person named it, with its own GlobalId. Its property set Ridge_State holds its permanent
  id, its parent state, its phase, its place in the list and the fingerprint of its last
  regrade. Two people adding states therefore add two separate entities, which merge cleanly;
  other IFC software sees the states by name. (Before 0.8 the whole registry was one JSON
  text on the IfcProject; phases.ensure converts such files when they are opened.)
* Base is the standard IFC content: elements contained in the site with
  standard representations. Other software sees exactly this.
* An iteration is a sparse set of overrides relative to its parent. Per
  element, per state, an override may set visibility (shown / hidden) and/or
  an absolute position (operations add order, enabled and settings). Overrides live in the
  element's Ridge_StateOverrides property set, one property per state (named by the state's
  id, holding that state's small JSON entry), and the element is a member of each such
  state's group (one IfcRelAssignsToGroup per element and state), so a state's group lists
  what that state changes.
* Elements that exist only in iterations are "non-standard": not contained
  in the spatial structure and with no representation, so every viewer skips
  them. Their geometry lives on their type (plants, objects) or on a holder type's
  representation maps (tiles, context), which viewers do not draw alone.

Resolution walks the chain state -> parent -> ... -> base; the first state
with an opinion wins, and base answers from standard status.

Promotion makes an iteration the new Base. The old Base is preserved as a new
iteration that restores it, and other states are re-parented so that every
state's resolved view is unchanged by the promotion.
"""

from __future__ import annotations

import json
import uuid

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from .pset_cache import cached_pset

BASE = "base"


STATE_TYPE = "RidgeDesignState"  # ObjectType of a state's IfcGroup
PSET_STATE = "Ridge_State"
PSET_OVERRIDES = "Ridge_StateOverrides"
LEGACY_PSET = "Ridge_States"  # format 1: the registry as JSON on the IfcProject
DEFAULT_PHASE = "proposed"  # states of files from before phases belong to the Proposed phase


# ---------- registry ----------


class StateRegistry:
    """The design states of a project and where they are kept in the IFC.

    Everything else in Ridge sees the registry as a list of dicts {id, name, parent, phase},
    Base first. This class is the only place that knows it is stored as IfcGroups, so the
    storage can change (IFCX layers, later) without touching the rest."""

    def __init__(self, project):
        self.project = project

    @classmethod
    def of(cls, project) -> StateRegistry:
        return project.cached("state_registry", lambda: cls(project))

    # -- reading

    def groups(self) -> dict:
        """{state id: its IfcGroup}."""

        def read():
            out = {}
            for g in self.project.model.by_type("IfcGroup"):
                if g.ObjectType == STATE_TYPE:
                    sid = (cached_pset(g, PSET_STATE) or {}).get("Id")
                    if sid:
                        out[sid] = g
            return out

        return self.project.cached("state_groups", read)

    def _read(self) -> list[dict]:
        rows = []
        for sid, g in self.groups().items():
            p = cached_pset(g, PSET_STATE) or {}
            rows.append(
                (
                    float(p.get("Order", 0.0)),
                    g.id(),
                    {
                        "id": sid,
                        "name": g.Name,
                        "parent": p.get("Parent") or None,
                        "phase": p.get("Phase") or DEFAULT_PHASE,
                        "empty": bool(p.get("Empty")),
                    },
                )
            )
        if rows:
            return [r[2] for r in sorted(rows, key=lambda r: r[:2])]
        legacy = self.legacy()
        if legacy is not None:
            return legacy
        return [{"id": BASE, "name": "Base", "parent": None, "phase": DEFAULT_PHASE}]

    def load(self) -> list[dict]:
        """The registry, Base first. The caller may change the returned list and save() it."""
        return [dict(s) for s in self.project.cached("states", self._read)]

    def legacy(self) -> list[dict] | None:
        """The registry of a format 1 file not yet converted, or None."""
        p = cached_pset(self.project.ifc_project, LEGACY_PSET)
        return json.loads(p["Registry"]) if p and p.get("Registry") else None

    # -- writing

    def save(self, reg: list[dict]) -> None:
        """Make the stored states match reg, touching only the states that differ."""
        project, m = self.project, self.project.model
        groups = dict(self.groups())
        for i, s in enumerate(reg):
            g = groups.pop(s["id"], None)
            if g is None:
                g = ifcopenshell.api.run("group.add_group", m, name=s["name"])
                g.ObjectType = STATE_TYPE
            if g.Name != s["name"]:
                g.Name = s["name"]
            want = {
                "Id": s["id"],
                "Parent": s.get("parent") or "",
                "Phase": s.get("phase") or DEFAULT_PHASE,
                "Order": float(i),
                "Empty": bool(s.get("empty")) and bool(s.get("parent")),  # (a Base is never empty)
            }
            have = cached_pset(g, PSET_STATE) or {}
            diff = {k: v for k, v in want.items() if have.get(k) != v}
            if diff:
                project.set_pset(g, PSET_STATE, diff)
        for g in groups.values():  # states no longer in the registry
            ifcopenshell.api.run("group.remove_group", m, group=g)
        project.remove_pset(project.ifc_project, LEGACY_PSET)
        project.forget("states", "state_groups", "stale", "empty_states")

    # -- the fingerprint of each state's last regrade (see regrade)

    def signature(self, sid) -> str | None:
        g = self.groups().get(sid)
        return (cached_pset(g, PSET_STATE) or {}).get("Signature") if g else None

    def set_signature(self, sid, signature: str) -> None:
        g = self.groups().get(sid)
        if g is None:  # a registry never saved (the implicit Base of a bare file): store it first
            self.save(self.load())
            g = self.groups().get(sid)
        if g is not None and self.signature(sid) != signature:
            self.project.set_pset(g, PSET_STATE, {"Signature": signature})


def _registry(project) -> list[dict]:
    return StateRegistry.of(project).load()


def _save_registry(project, reg):
    StateRegistry.of(project).save(reg)


def is_base(project_or_sid, sid=None) -> bool:
    """Whether a state is a phase's Base. is_base(project, sid), or is_base(sid) for the
    Proposed phase's Base only (the id "base", as before phases)."""
    if sid is None:
        return project_or_sid == BASE
    if sid == BASE:
        return True
    return any(s["id"] == sid and s["parent"] is None for s in _registry(project_or_sid))


def base_of_state(project, sid) -> str:
    """The Base of the phase sid belongs to."""
    return chain(project, sid)[-1]


def states(project) -> list[dict]:
    """The states registry: [{id, name, parent}], Base first."""
    return _registry(project)


def state_by_name(project, name) -> str:
    """The id of the state with this name."""
    for s in _registry(project):
        if s["name"] == name:
            return s["id"]
    raise KeyError(name)


def create_state(project, name: str, parent: str = BASE, empty: bool = False) -> str:
    """Create an iteration based on parent (in parent's phase); returns its id. empty (Fen 261201:
    "the option to base it on 'empty' so it comes with none of the other states items"): it starts
    with none of the phase's own elements (its plants, objects, hardscape, terrain operations …);
    what earlier phases built and the context still show."""
    reg = _registry(project)
    if parent not in {s["id"] for s in reg}:
        raise KeyError(parent)
    sid = uuid.uuid4().hex[:8]
    phase = next(s for s in reg if s["id"] == parent).get("phase") or "proposed"
    reg.append({"id": sid, "name": name, "parent": parent, "phase": phase, "empty": bool(empty)})
    _save_registry(project, reg)
    return sid


def rename_state(project, sid, name):
    """Rename a state (ids never change)."""
    reg = _registry(project)
    next(s for s in reg if s["id"] == sid)["name"] = name
    _save_registry(project, reg)


def descendants(project, sid) -> list[str]:
    """sid and every iteration based on it (directly or not)."""
    reg = _registry(project)
    out, todo = [], [sid]
    while todo:
        cur = todo.pop()
        out.append(cur)
        todo += [s["id"] for s in reg if s["parent"] == cur]
    return out


def _children(project, sid) -> list[str]:
    return [s["id"] for s in _registry(project) if s["parent"] == sid]


def _carried(ov: dict, sid, children) -> dict:
    """An element's overrides with what sid says handed down to its children (a child's own wins),
    and sid's own taken out: the children show what they showed before sid went."""
    out = {k: dict(v) for k, v in ov.items() if k != sid}
    mine = ov.get(sid)
    if mine:
        for c in children:
            out[c] = {**mine, **out.get(c, {})}
    return out


def state_contents(project, sid) -> dict:
    """What deleting an iteration takes with it (0.45: only itself; Fen 261210): {"states": [its name],
    "added": elements added only in it and not carried into an iteration made from it, "changed":
    elements it changes}."""
    children = _children(project, sid)
    names = [s["name"] for s in _registry(project) if s["id"] == sid]
    added, changed = [], []
    for el in stateful_elements(project):
        ov = _overrides(el)
        if sid not in ov:
            continue
        left = _carried(ov, sid, children)
        shown_elsewhere = any(v.get("vis") is True for v in left.values())
        if not is_standard(project, el) and not shown_elsewhere:
            added.append(el)
        else:
            changed.append(el)
    return {"states": names, "added": added, "changed": changed}


def delete_state(project, sid) -> dict:
    """Delete an iteration (Fen 261201: "a trash can ... for the states"). 0.45 (Fen 261210: deleting one
    took all three): only that one goes. The iterations made from it are now based on what it was based
    on, and keep showing everything it added or changed (handed down into them). What was added only in
    it goes with it. A phase's Base can't be deleted: delete the phase. Returns state_contents."""
    from . import phases

    if is_base(project, sid):
        raise ValueError("The Base of a phase can't be deleted: delete the phase instead")
    what = state_contents(project, sid)
    reg = _registry(project)
    me = next(s for s in reg if s["id"] == sid)
    children = _children(project, sid)
    for el in what["added"]:
        phases.remove_element(project, el)
    for el in what["changed"]:
        _save_overrides(project, el, _carried(_overrides(el), sid, children))
    out = []
    for s in reg:
        if s["id"] == sid:
            continue
        if s["id"] in children:
            s = {**s, "parent": me["parent"]}
            if me.get("empty"):  # (made from an [Empty] iteration: still empty of the phase's own)
                s["empty"] = True
        out.append(s)
    _save_registry(project, out)
    project.forget()
    return what


def move_state(project, sid, step: int) -> bool:
    """An iteration earlier or later among those made from the same state (0.45: the Design states list).
    The Base stays first."""
    reg = _registry(project)
    me = next(s for s in reg if s["id"] == sid)
    if me["parent"] is None:
        return False
    sibs = [i for i, s in enumerate(reg) if s["parent"] == me["parent"] and s.get("phase") == me.get("phase")]
    k = sibs.index(next(i for i, s in enumerate(reg) if s["id"] == sid))
    if not 0 <= k + step < len(sibs):
        return False
    a, b = sibs[k], sibs[k + step]
    reg[a], reg[b] = reg[b], reg[a]
    _save_registry(project, reg)
    project.forget()
    return True


def tree(project, pid) -> list[tuple[dict, int]]:
    """A phase's states in the list's order: the Base, then each iteration followed by those made from it,
    with how deep each is (0 the Base)."""
    from . import phases

    mine = phases.states_of(project, pid)
    kids = {}
    for s in mine:
        kids.setdefault(s["parent"], []).append(s)
    out = []

    def walk(s, depth):
        out.append((s, depth))
        for c in kids.get(s["id"], []):
            walk(c, depth + 1)

    for root in kids.get(None, []):
        walk(root, 0)
    return out


def chain(project, sid) -> list[str]:
    """A state and its ancestors, ending with Base."""
    parents = {s["id"]: s["parent"] for s in _registry(project)}
    out = []
    while sid is not None:
        out.append(sid)
        sid = parents[sid]
    return out


# ---------- per-element overrides ----------


def _overrides(el) -> dict:
    """{state id: {"vis": bool, "pos": [x, y, z], ...}} for one element."""
    p = cached_pset(el, PSET_OVERRIDES)
    if not p:
        return {}
    if p.get("Overrides"):  # format 1: every state's entry in one JSON text
        return json.loads(p["Overrides"])
    return {k: json.loads(v) for k, v in p.items() if k != "id" and isinstance(v, str) and v}


def override(el, sid) -> dict:
    """What state sid itself says about an element ({} if nothing): vis, pos, and for
    operations order, enabled, params."""
    return _overrides(el).get(sid, {})


def set_override_value(project, el, sid, key, value) -> None:
    """Record one value (any key) for an element in a state."""
    ov = _overrides(el)
    ov.setdefault(sid, {})[key] = value
    _save_overrides(project, el, ov)


def value(project, el, sid, key: str, base):
    """A setting of an element as design state sid has it (0.105.27, the design-state audit): what the nearest
    state of sid's chain says of it, else `base` (what the element itself says: every Base's, and an iteration's
    until it is changed there)."""
    ov = _overrides(el)
    if ov:
        for s in chain(project, sid):
            said = ov.get(s, {}).get("values")
            if said and key in said:
                return said[key]
    return base


def set_value(project, el, sid, key: str, new) -> bool:
    """A setting changed in design state sid. True when it was recorded for that iteration alone; False in a Base,
    or for an element that exists only in sid: the caller writes it on the element itself, as before."""
    if is_base(project, sid) or exists_only_in(project, el, sid):
        return False
    ov = _overrides(el)
    ov.setdefault(sid, {}).setdefault("values", {})[key] = new
    _save_overrides(project, el, ov)
    return True


def clear_override(project, el, sid, key: str = "vis") -> bool:
    """Forget what state sid says about an element's key (it inherits again). True if it said something."""
    ov = _overrides(el)
    if key not in ov.get(sid, {}):
        return False
    del ov[sid][key]
    _save_overrides(project, el, ov)
    return True


def drop_state(project, el, sid, having: str | None = None) -> bool:
    """Forget everything state sid says about an element (only if it says `having`, when given)."""
    ov = _overrides(el)
    if sid not in ov or (having is not None and having not in ov[sid]):
        return False
    del ov[sid]
    _save_overrides(project, el, ov)
    return True


def exists_only_in(project, el, sid) -> bool:
    """Whether an element was added in iteration sid (it is no Base content and sid shows it)."""
    return not is_standard(project, el) and override(el, sid).get("vis") is True


def has_overrides(el) -> bool:
    """Whether any design state says something about this element."""
    return bool(_overrides(el))


def _save_overrides(project, el, ov):
    """Store an element's overrides: one property per state (so two people working in
    different states never write the same value), and membership of each such state's group."""
    ov = {sid: entry for sid, entry in ov.items() if entry}
    have = cached_pset(el, PSET_OVERRIDES) or {}
    if not ov:
        if have:
            project.remove_pset(el, PSET_OVERRIDES)
    else:
        props = {sid: json.dumps(entry, sort_keys=True) for sid, entry in ov.items()}
        props.update({k: None for k in have if k != "id" and k not in ov})  # states gone, and "Overrides"
        diff = {k: v for k, v in props.items() if have.get(k) != v}
        if diff:
            project.set_pset(el, PSET_OVERRIDES, diff)
    _sync_membership(project, el, set(ov))


def _sync_membership(project, el, sids: set) -> None:
    """Keep el a member of exactly the state groups in sids (those with an override for it)."""
    m = project.model
    groups = StateRegistry.of(project).groups()
    sid_of = {g.id(): sid for sid, g in groups.items()}
    have = {}
    for rel in getattr(el, "HasAssignments", None) or []:
        if rel.is_a("IfcRelAssignsToGroup") and rel.RelatingGroup.id() in sid_of:
            have[sid_of[rel.RelatingGroup.id()]] = rel
    for sid in sids - set(have):
        if sid in groups:
            m.createIfcRelAssignsToGroup(ifcopenshell.guid.new(), None, None, None, [el], None, groups[sid])
    for sid in set(have) - sids:
        rel = have[sid]
        if len(rel.RelatedObjects) == 1:
            m.remove(rel)
        else:
            rel.RelatedObjects = [o for o in rel.RelatedObjects if o != el]


def upgrade_overrides(project) -> int:
    """Format 1 -> 2: rewrite every element's overrides one property per state. Returns how many."""
    n = 0
    for pset in list(project.model.by_type("IfcPropertySet")):
        if pset.Name != PSET_OVERRIDES:
            continue
        for rel in list(pset.DefinesOccurrence or []):
            for el in list(rel.RelatedObjects):
                _save_overrides(project, el, _overrides(el))
                n += 1
    return n


def is_standard(project, el) -> bool:
    """Base content has a representation; state-only elements have none."""
    return el.Representation is not None


def _square(r) -> bool:
    """An axis placement that doesn't turn (its directions none, or the plain ones written out)."""
    ax, ref = r.Axis, r.RefDirection
    return (ax is None or tuple(ax.DirectionRatios) in ((0.0, 0.0, 1.0),)) and (
        ref is None or tuple(ref.DirectionRatios)[:2] in ((1.0, 0.0),)
    )


def placement_xyz(el):
    """An element's Base position (its IFC placement). 0.100.0 (Site E, Fen 261220: 6,521 trees, a clearing's options
    3 s each redraw, nearly all of it here): read straight from the placements when the ones it sits in aren't turned
    (its own turn doesn't move where it is), else the whole matrix as before."""
    pl = el.ObjectPlacement
    try:
        rel = pl.RelativePlacement
        x, y, z = (list(rel.Location.Coordinates) + [0.0, 0.0])[:3]
        up = pl.PlacementRelTo
        while up is not None:
            r = up.RelativePlacement
            if not up.is_a("IfcLocalPlacement") or not _square(r):
                raise ValueError  # (a turned parent: the matrix below)
            px, py, pz = (list(r.Location.Coordinates) + [0.0, 0.0])[:3]
            x, y, z = x + px, y + py, z + pz
            up = up.PlacementRelTo
        return [float(x), float(y), float(z)]
    except (AttributeError, ValueError, TypeError):
        m = ifcopenshell.util.placement.get_local_placement(pl)
        return [float(v) for v in m[:3, 3]]


def visible(project, el, sid) -> bool:
    """Whether an element exists in state sid (see phases for elements of other phases)."""
    from . import phases

    pe = phases.phase_of(project, el)
    if pe is not None:
        ps = phases.phase_of_state(project, sid)
        if phases.gone_in(project, el, ps):  # (0.105.55: demolished in this phase or one before it)
            return False
        if pe != ps:
            if phases.carries_forward(el) and pe in phases.start_chain(project, ps):
                # (0.105.52: an iteration of a later phase that took it out, `edits.delete`, does not have it. It
                # was read as its own phase's Base left it whatever the iteration said, so a tree of the Existing
                # phase deleted in an iteration of Proposed stayed, in the view and in its list)
                ov = _overrides(el)
                for s in chain(project, sid):
                    if is_base(project, s):
                        break
                    if "vis" in ov.get(s, {}):
                        return ov[s]["vis"]
                return is_standard(project, el)  # as that phase's Base left it
            return False
    ov = _overrides(el)
    empty = _empty_states(project)
    for s in chain(project, sid):
        if is_base(project, s):
            return is_standard(project, el)
        if "vis" in ov.get(s, {}):
            return ov[s]["vis"]
        if s in empty and pe is not None:  # an [Empty] state: none of the phase's own (Fen 261201)
            return False
    return is_standard(project, el)


def _empty_states(project) -> set:
    return project.cached("empty_states", lambda: {s["id"] for s in _registry(project) if s.get("empty")})


def is_empty(project, sid) -> bool:
    return sid in _empty_states(project)


def position(project, el, sid):
    """An element's position in state sid."""
    ov = _overrides(el)
    for s in chain(project, sid):
        if is_base(project, s):
            break
        if "pos" in ov.get(s, {}):
            return ov[s]["pos"]
    return placement_xyz(el)


def set_override(project, el, sid, vis=None, pos=None):
    """Record visibility and/or position for an element in a state."""
    ov = _overrides(el)
    entry = ov.setdefault(sid, {})
    if vis is not None:
        entry["vis"] = bool(vis)
    if pos is not None:
        entry["pos"] = [float(v) for v in pos]
    _save_overrides(project, el, ov)


HOLDER_NAME = "Ridge.StateGeometry"


def _holder(el):
    """The geometry-holder type of a state-only, untyped element (or None)."""
    for rel in getattr(el, "IsTypedBy", []) or []:
        t = rel.RelatingType
        if t.Name == HOLDER_NAME:
            return t
    return None


def make_nonstandard(project, el):
    """Detach an element's geometry so standard viewers skip it.

    Typed elements whose type carries geometry (plants) simply drop their
    mapped representation; Ridge rebuilds them from the type. Untyped elements
    (terrain tiles, context) move their representations into representation
    maps on a holder type, which viewers do not draw on its own."""
    m = project.model
    if el.Representation is None:
        return
    typ = ifcopenshell.util.element.get_type(el)
    if typ is not None and getattr(typ, "RepresentationMaps", None):
        shape = el.Representation
        el.Representation = None
        for rep in shape.Representations:
            for item in rep.Items:
                m.remove(item)
            m.remove(rep)
        m.remove(shape)
    else:
        desc = "Geometry of an element that exists only in Ridge iterations"
        if el.is_a("IfcGeographicElement"):
            # IFC requires geographic elements to be typed by IfcGeographicElementType
            holder = m.createIfcGeographicElementType(
                ifcopenshell.guid.new(), None, HOLDER_NAME, desc, None, None, None, None, None, "USERDEFINED"
            )
            holder.ElementType = HOLDER_NAME
        else:
            holder = m.createIfcTypeProduct(ifcopenshell.guid.new(), None, HOLDER_NAME, desc)
        origin = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)
        holder.RepresentationMaps = [
            m.createIfcRepresentationMap(origin, r) for r in el.Representation.Representations
        ]
        m.createIfcRelDefinesByType(ifcopenshell.guid.new(), None, None, None, [el], holder)
        shape = el.Representation
        el.Representation = None
        m.remove(shape)
    # (it stays in the site: with no shape of its own, viewers draw nothing for it, and IFC wants
    # every element placed in the spatial structure: buildingSMART SPS005 and SPS007, 0.11. Before,
    # it was taken out of the site.)


def remove_holder(project, holder, with_geometry: bool = False) -> None:
    """Delete a geometry-holder type. Its representations stay (they have gone back to the
    element) unless with_geometry, which deletes them too."""
    m = project.model
    for rel in list(holder.Types or []):
        m.remove(rel)
    maps = list(holder.RepresentationMaps or [])
    origins = {rm.MappingOrigin for rm in maps}  # maps may share one origin
    for rm in maps:
        rep = rm.MappedRepresentation
        m.remove(rm)
        if with_geometry:
            ifcopenshell.api.run("geometry.remove_representation", m, representation=rep)
    for o in origins:
        loc = o.Location
        m.remove(o)
        if loc is not None and not m.get_inverse(loc):
            m.remove(loc)
    m.remove(holder)


def make_standard(project, el):
    """Give a state-only element its geometry back and put it in the site (Base content)."""
    m = project.model
    if el.Representation is None:
        holder = _holder(el)
        if holder is not None:
            reps = [rm.MappedRepresentation for rm in holder.RepresentationMaps]
            el.Representation = m.createIfcProductDefinitionShape(None, None, reps)
            remove_holder(project, holder)
        else:
            typ = ifcopenshell.util.element.get_type(el)
            ifcopenshell.api.run("type.unassign_type", m, related_objects=[el])
            ifcopenshell.api.run("type.assign_type", m, related_objects=[el], relating_type=typ)
    if not ifcopenshell.util.element.get_container(el) and not el.is_a("IfcFeatureElement"):
        # (a feature, such as a cut, belongs to the element it cuts, never to the site)
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)


def representations(el):
    """Geometry of an element whether standard or state-only."""
    if el.Representation is not None:
        return list(el.Representation.Representations)
    holder = _holder(el)
    return [rm.MappedRepresentation for rm in holder.RepresentationMaps] if holder else []


def mark_added_in_state(project, el, sid, phase: bool = True):
    """Put a freshly created element in sid's phase (unless phase=False: context and surveys
    show in every phase); outside a Base, make it exist only in sid."""
    from . import phases

    if phase:
        phases.assign(project, el, phases.phase_of_state(project, sid))
    if is_base(project, sid):
        return
    make_nonstandard(project, el)
    set_override(project, el, sid, vis=True)


def _set_placement(project, el, xyz):
    mat = ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement).copy()
    mat[:3, 3] = xyz
    ifcopenshell.api.run("geometry.edit_object_placement", project.model, product=el, matrix=mat, is_si=False)


# ---------- editing in a state ----------


def move(project, el, sid, xyz):
    """Move an element in a state (Base: its placement; iteration: an override)."""
    if is_base(project, sid):
        _set_placement(project, el, xyz)
    else:
        set_override(project, el, sid, pos=xyz)


def remove(project, el, sid):
    """Remove an element in a state (Base: no longer standard; iteration: hidden there)."""
    if is_base(project, sid):
        make_nonstandard(project, el)
        # base no longer shows it; iterations that inherited it must not either
    else:
        set_override(project, el, sid, vis=False)


def stateful_elements(project):
    """Elements participating in states (everything Ridge manages)."""
    out = []
    for el in project.model.by_type("IfcProduct"):
        if el.is_a("IfcSpatialElement"):
            continue
        if el.Representation is None and not _overrides(el):
            continue
        out.append(el)
    return out


# ---------- promotion and flattening ----------


def promote(project, target: str, former_base_name: str = "Former Base") -> str:
    """Make `target` the new Base. Returns the id of the state holding the old Base."""
    if is_base(project, target):
        return target
    from . import phases

    base = base_of_state(project, target)
    pid = phases.phase_of_state(project, target)
    reg = _registry(project)
    elements = [e for e in stateful_elements(project) if phases.phase_of(project, e) in (pid, None)]
    before = {
        el.id(): (
            visible(project, el, base),
            position(project, el, base),
            visible(project, el, target),
            position(project, el, target),
        )
        for el in elements
    }

    former = create_state(project, former_base_name, base)
    for el in elements:
        old_vis, old_pos, new_vis, new_pos = before[el.id()]
        ov = _overrides(el)
        # new base content
        if new_vis and not is_standard(project, el):
            make_standard(project, el)
        elif not new_vis and is_standard(project, el):
            make_nonstandard(project, el)
        if new_vis and not np.allclose(new_pos, placement_xyz(el)):
            _set_placement(project, el, new_pos)
        # former base restores the old view where it differs
        entry = {}
        if old_vis != new_vis:
            entry["vis"] = old_vis
        if old_vis and not np.allclose(old_pos, new_pos):
            entry["pos"] = old_pos
        if entry:
            ov[former] = entry
        ov.pop(target, None)
        if ov or cached_pset(el, PSET_OVERRIDES):
            _save_overrides(project, el, ov)

    reg = _registry(project)
    target_parent = next(s for s in reg if s["id"] == target)["parent"]
    for s in reg:
        if s["id"] in (former, target):
            continue
        if s["parent"] == base:
            s["parent"] = former  # siblings and target's root ancestor
        elif s["parent"] == target:
            s["parent"] = base  # target's children now build on new base
    reg = [s for s in reg if s["id"] != target]
    if target_parent != base:
        pass  # target's ancestors were already re-parented via their root
    _save_registry(project, reg)
    return former


def flatten(project, sid: str):
    """Return a new RidgeProject containing only the resolved view of sid, as clean IFC."""
    import ifcopenshell

    from . import phases
    from .project import RidgeProject

    copy = RidgeProject(ifcopenshell.file.from_string(project.model.to_string()))
    promote(copy, sid)
    copy.forget()
    m = copy.model
    for el in stateful_elements(copy):
        if not is_standard(copy, el):
            phases.remove_element(copy, el)
    for el in stateful_elements(copy):
        _save_overrides(copy, el, {})  # the overrides and the state-group memberships
    StateRegistry.of(copy).save([])  # the state groups themselves
    for t in m.by_type("IfcTypeProduct"):
        if t.Name == HOLDER_NAME:
            for rel in list(t.Types or []):
                m.remove(rel)
            m.remove(t)
    from . import stations

    stations.write_alignments(copy)  # the exported state's Linears as IFC alignments
    return copy
