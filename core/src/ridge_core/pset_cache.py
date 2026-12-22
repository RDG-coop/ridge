"""Each element's property sets, read from the IFC once and remembered (0.24.0).

The review of 0.23.1 (docs/briefs: review-0.23.1) measured Fen's Site B project,
2,160 plants: every redraw asked IfcOpenShell for the same property sets of the same elements ten
or more times (a plant's status, its state overrides, its type's values, whether it is hidden),
and nothing was kept between one click and the next. A large share of every Refresh, every list
and every layer was that one lookup.

`cached_pset(element, name)` answers as `ifcopenshell.util.element.get_pset` does (the set's
values by property name, plus IfcOpenShell's own "id"; the type's set merged under the
occurrence's), from memory when it has read it before. It is always a fresh dict: change it
freely.

What keeps it right:

* Ridge writes properties through IfcOpenShell's API (RidgeProject.set_pset), and so does Bonsai.
  The API tells this module after each such call (its "post listeners"), and what that call could
  have changed is forgotten: the elements a set belongs to; everything, when a type's set changed
  (its occurrences inherit it) or an element was removed, retyped or copied. (Nothing inherits
  from the project or a group, so a write there forgets only that.)
* Only models a RidgeProject holds are remembered (watch); replacing a project's model (a merge,
  a reload) drops the old one's memory.
* An entry is kept under the element's number and its GlobalId, so a number used again by a new
  element is never mistaken for the old one.
* Code that changes property entities by hand (merge.consolidate_psets, merge.settle) calls
  forget(model).

Quantity sets and elements without a GlobalId are not remembered: they are read each time.
"""

from __future__ import annotations

import weakref

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element

_BY_MODEL: dict[int, dict] = {}  # _key(model) -> {(element number, GlobalId, set name, inherit): values}
_MISSES = [0]  # how many times the IFC was really read (the tests count them)
_WRITES: dict[int, int] = {}  # _key(model) -> how many property writes the API has told us of
_OWNER: dict[int, object] = {}  # _key(model) -> the token of the watch whose model is there now


def _key(model) -> int:
    """A model's identity. Not Python's id(): `element.file` hands back a new Python object each
    time, for the same model; the model's own address in IfcOpenShell is the same from both."""
    return model.file_pointer()


# The API calls after which a remembered set may be wrong.
_ONE_SET = ("pset.edit_pset",)  # settings["pset"]: its owners
# settings["product"], or ["products"] (add_pset itself calls assign_pset)
_ONE_PRODUCT = ("pset.add_pset", "pset.remove_pset", "pset.assign_pset", "pset.unassign_pset")
_EVERYTHING = (
    "pset.unshare_pset",
    "pset.copy_pset",
    "type.assign_type",
    "type.unassign_type",
    "root.remove_product",
    "root.copy_class",
    "root.reassign_class",
)
_LISTENING = [False]


def watch(model, fresh: bool = False) -> None:
    """Start remembering this model's property sets (RidgeProject does, for the model it holds)."""
    if model is None:
        return
    _listen()
    _forget_when_gone(model)
    if fresh or _key(model) not in _BY_MODEL:
        # 0.52: a model newly watched starts from nothing. The count is kept by the model's place in memory, and
        # another file may have left its own there: a bare IfcOpenShell file nobody watched, or a project's that
        # was let go without being released (fresh: RidgeProject, taking a model, says it is new to it).
        _WRITES.pop(_key(model), None)
    _BY_MODEL.setdefault(_key(model), {})


def _forget_when_gone(model) -> None:
    """(0.105.19) Forget the model's memory the moment its Python object is let go, released or not.

    IfcOpenShell puts a new file where the last one was let go (`_key` is that place), and only the object that
    opened a file frees it, so this always runs before anything else can be put there. Without it a project dropped
    without `release` left its memory behind, and a file opened later at its place was answered from it: GitHub's
    check found it (a bare file counted as read from memory), and a file saved and opened again by hand was given
    the old project's unsaved values (test_pset_cache: "a project dropped without release leaves nothing").
    A model watched again gets a new token: only the latest watch of a place clears it."""
    token = object()
    _OWNER[_key(model)] = token
    weakref.finalize(model, _gone, _key(model), token)


def _gone(key: int, token: object) -> None:
    if _OWNER.get(key) is token:
        _OWNER.pop(key, None)
        _BY_MODEL.pop(key, None)
        _WRITES.pop(key, None)


def unwatch(model) -> None:
    """Stop remembering a model (it was replaced or its project closed)."""
    if model is not None:
        _BY_MODEL.pop(_key(model), None)
        _WRITES.pop(_key(model), None)
        _OWNER.pop(_key(model), None)


def forget(model, element=None) -> None:
    """Forget what is remembered of a model: of one element, or (element None) all of it."""
    cache = _BY_MODEL.get(_key(model)) if model is not None else None
    if not cache:
        return
    if element is None:
        cache.clear()
        return
    number = element.id()
    for key in [k for k in cache if k[0] == number]:
        del cache[key]


def writes(model) -> int:
    """How many property writes this model has had (through IfcOpenShell's API, Bonsai's included):
    a redraw that drew the model at one count is still right at the same count."""
    return _WRITES.get(_key(model), 0) if model is not None else 0


def reads() -> int:
    """How many times a property set was really read from an IFC since the program started."""
    return _MISSES[0]


def cached_pset(element, name: str, prop=None, psets_only: bool = False, qtos_only: bool = False,
                should_inherit: bool = True):  # fmt: skip
    """`ifcopenshell.util.element.get_pset`, remembered. See this module's description."""
    if element is None:
        return None
    cache = None if qtos_only or not _BY_MODEL else _BY_MODEL.get(element.file_pointer())
    if cache is not None and _LISTENERS.get(_ONE_SET[0], _NONE).get(_NAME) is not _after:
        _listen(again=True)  # (someone cleared IfcOpenShell's listeners: nothing remembered can be trusted)
    guid = getattr(element, "GlobalId", None) if cache is not None else None
    if guid is None:
        return ifcopenshell.util.element.get_pset(
            element, name, prop=prop, psets_only=psets_only, qtos_only=qtos_only, should_inherit=should_inherit
        )
    key = (element.id(), guid, name, bool(should_inherit))
    values = cache.get(key, cache)  # (cache itself: "never read"; None is a real answer, no such set)
    if values is cache:
        _MISSES[0] += 1
        values = ifcopenshell.util.element.get_pset(
            element, name, psets_only=psets_only, should_inherit=should_inherit
        )
        cache[key] = values
    if values is None:
        return None
    if prop is not None:
        return values.get(prop)
    return dict(values)


# ---------- kept right: what IfcOpenShell's API tells us ----------


def _owners(pset):
    """(the elements a property set belongs to, whether one of them is a type or the like)."""
    out, wide = [], False
    for rel in getattr(pset, "DefinesOccurrence", None) or getattr(pset, "PropertyDefinitionOf", None) or ():
        out.extend(rel.RelatedObjects or ())
    if getattr(pset, "DefinesType", None):
        wide = True  # a type's set: every occurrence inherits it
    return out, wide or any(o.is_a("IfcTypeObject") for o in out)


_ADDING = [0]  # inside pset.add_pset, which itself calls assign_pset (without saying for what)


def _before_add(usecase, model, settings):
    _ADDING[0] += 1


def _after(usecase, model, settings):
    if usecase == "pset.add_pset":
        _ADDING[0] = max(0, _ADDING[0] - 1)
    elif _ADDING[0] and usecase == "pset.assign_pset":
        return  # (add_pset's own step: add_pset tells us the element when it is done)
    if _key(model) not in _BY_MODEL:
        return
    _WRITES[_key(model)] = _WRITES.get(_key(model), 0) + 1
    cache = _BY_MODEL[_key(model)]
    if not cache:
        return
    try:
        if usecase in _ONE_SET:
            owners, wide = _owners(settings["pset"])
            if wide or not owners:
                cache.clear()
            for o in owners:
                forget(model, o)
        elif usecase in _ONE_PRODUCT:
            product = settings.get("products", settings.get("product"))
            products = list(product) if isinstance(product, (list, tuple)) else [product]
            if any(p is None or p.is_a("IfcTypeObject") for p in products):
                cache.clear()  # a type's set: its occurrences inherit it, so all of it
            for p in products:
                if p is not None:
                    forget(model, p)
        else:
            cache.clear()
    except Exception:  # whatever went wrong telling what changed: forget it all (never a stale answer)
        cache.clear()


_NAME = "ridge_core.pset_cache"
_LISTENERS = ifcopenshell.api.post_listeners  # where our listener sits: looked at on each read
_NONE: dict = {}


def _listen(again: bool = False):
    """Ask IfcOpenShell's API to tell us of property writes. again: our listener had gone
    (ifcopenshell.api.remove_all_listeners, which Bonsai may call): everything remembered is
    dropped, since writes may have been missed, and we listen once more."""
    if _LISTENING[0] and not again:
        return
    _LISTENING[0] = True
    if again:
        for cache in _BY_MODEL.values():
            cache.clear()
    for usecase in (*_ONE_SET, *_ONE_PRODUCT, *_EVERYTHING):
        ifcopenshell.api.add_post_listener(usecase, _NAME, _after)
    _ADDING[0] = 0
    ifcopenshell.api.add_pre_listener("pset.add_pset", _NAME, _before_add)
