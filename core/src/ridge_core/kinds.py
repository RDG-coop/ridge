"""Element kinds: what each sort of Ridge element is, declared once.

Ridge keeps many sorts of thing in the IFC (terrain tiles, plants, pads, TINs and their
inputs, objects, point clouds, analyses, context features). Each is an ``ElementKind``
registered here by the module that owns it, and the rest of the core asks the registry
instead of testing IFC classes and property sets by hand:

    kinds.of(element)            -> its ElementKind, or None for elements Ridge doesn't manage
    kinds.carries_forward(el)    -> does it show in phases that build on its phase?
    kinds.operation(element)     -> its OperationKind, if it is a terrain operation

A terrain operation (pad, TIN; corridors, walls and swales to come) is an ``OperationKind``:
besides recognising its elements it says what they contribute to change detection
(``signature``), how far they can reach (``reach``, so full-accuracy terrain can be grown
under them) and how they change the terrain (``apply``). ``regrade`` runs whatever kinds
are registered, in list order, so a new kind of operation is a new class and one
``register`` call: no edits to the regrade itself. Its panel fields go in ``panel.FIELDS``
under the same key. (This is the first step of the feature registry, ARCHITECTURE §4.2.)
"""

from __future__ import annotations

import importlib

from .pset_cache import cached_pset

# Modules that register Ridge's own kinds when imported. Loaded the first time the registry
# is asked something, so importing kinds never drags the whole core in (or in a circle).
BUILTIN = (
    "terrain",
    "plants",
    "objects",
    "grading",
    "tin",
    "earthworks",
    "pointclouds",
    "analysis",
    "sectionviews",
    "soils",
    "hardscape",
    "plantareas",
    "balance_within",  # (Balance tries: operations worked out at Refresh, 0.20.1)
)


# (GlobalId, marking property set) -> its RidgeKind once found, or (none yet) how many property sets
# it had when looked at (see ElementKind.matches)
KNOWN: dict = {}


class ElementKind:
    """One sort of element Ridge manages."""

    key: str = ""  # stable id, also the RidgeKind value in the element's property set
    label: str = ""  # for people
    ifc_class: str = "IfcProduct"  # the IFC class its elements are instances of
    pset: str = ""  # the Ridge property set that marks it (with RidgeKind == key), if any
    carries_forward: bool = True  # built things show in phases that build on theirs

    def matches(self, el) -> bool:
        """Whether el is one of these. The default: the IFC class and the marking property set
        (remembered by GlobalId once found: an element's kind is set when it's made and never
        changes, and reading property sets again and again was much of every redraw, Fen 261202)."""
        if not el.is_a(self.ifc_class):
            return False
        if not self.pset:
            return True
        gid = el.GlobalId if el.is_a("IfcRoot") else None
        known = KNOWN.get((gid, self.pset)) if gid else None
        if isinstance(known, str):
            return known == self.key
        # (none: remembered with how many property sets it had, so one added later is still seen)
        n = len(el.IsDefinedBy) if gid else -1
        if known is not None and known == n:
            return False
        p = cached_pset(el, self.pset)
        kind = p.get("RidgeKind") if p else None
        if gid:
            KNOWN[(gid, self.pset)] = kind or n
        return kind == self.key

    def all(self, project) -> list:
        """Every element of this kind in the project (any phase, any state)."""
        return [el for el in project.model.by_type(self.ifc_class) if self.matches(el)]

    def __repr__(self):
        return f"<{type(self).__name__} {self.key}>"


class OperationKind(ElementKind):
    """A kind of terrain operation: an element in a phase's ordered list that changes its terrain."""

    ifc_class = "IfcAnnotation"
    carries_forward = False  # operations act in their own phase only

    def signature(self, project, el, sid) -> list:
        """Everything about el that affects the terrain in state sid, as plain values. Two
        equal signatures must mean the same terrain: this is what skips unchanged states."""
        raise NotImplementedError

    def reach(self, project, el, sid, grade):
        """The area (a shapely geometry, local coordinates) el may change, or None. Full-accuracy
        tiles are grown to cover it before regrading. grade samples the finished terrain."""
        return None

    def apply(self, run, el) -> None:
        """Change the terrain: read tiles with run.before(key), replace them with
        run.replace(key, tin, source=el). run (regrade.RegradeRun) also gives the starting
        terrain (run.start), a sampler of the terrain so far (run.sampler()), progress
        (run.step) and a place to report (run.record)."""
        raise NotImplementedError

    def options(self, project, el, sid, view) -> None:
        """Fill the panel's options for el (panel.OptionsView): view.fields from
        panel.FIELDS[self.key] with their values in state sid, info lines, buttons."""

    def set_option(self, project, el, sid, key, value):
        """Change one of those options in state sid (Base: the element; iteration: an override).
        Returns the element now holding the value (an iteration may get its own copy)."""
        raise NotImplementedError


class OperationError(RuntimeError):
    """An operation couldn't be built from its inputs. The regrade reports it on that operation
    (plain words: the message is shown in the panel) and carries on with the next one."""


class KindRegistry:
    """The kinds Ridge knows, in registration order."""

    def __init__(self):
        self._kinds: dict[str, ElementKind] = {}
        self._loaded = False

    def register(self, kind):
        """Register a kind (an ElementKind instance, or a class, which is instantiated).
        Usable as a class decorator. Registering a key again replaces it."""
        obj = kind() if isinstance(kind, type) else kind
        if not obj.key:
            raise ValueError(f"{obj!r} has no key")
        self._kinds[obj.key] = obj
        return kind

    def _load(self):
        if not self._loaded:
            self._loaded = True
            for name in BUILTIN:
                importlib.import_module(f"{__package__}.{name}")

    def all(self) -> list[ElementKind]:
        self._load()
        return list(self._kinds.values())

    def get(self, key: str) -> ElementKind:
        self._load()
        return self._kinds[key]

    def of(self, el) -> ElementKind | None:
        """The kind of an element, or None if Ridge doesn't manage it."""
        self._load()
        for kind in self._kinds.values():
            if kind.matches(el):
                return kind
        return None

    def operations(self) -> list[OperationKind]:
        return [k for k in self.all() if isinstance(k, OperationKind)]

    def operation(self, el) -> OperationKind | None:
        """The operation kind of an element, or None if it isn't a terrain operation."""
        if not el.is_a("IfcAnnotation"):
            return None
        for kind in self.operations():
            if kind.matches(el):
                return kind
        return None


REGISTRY = KindRegistry()
register = REGISTRY.register
of = REGISTRY.of
get = REGISTRY.get
operation = REGISTRY.operation


def carries_forward(el) -> bool:
    """Built things carry into later phases; operations, their inputs, analyses and earthworks
    stay in their own. Elements Ridge doesn't manage (say, a Bonsai wall) count as built
    unless they are annotations."""
    kind = of(el)
    if kind is not None:
        return kind.carries_forward
    return not el.is_a("IfcAnnotation")
