"""Feet or inches beside each length (0.56.5, Fen 261213: "for all linear inputs that would be in ft/in, can the
units be selectable between feet and inches with a pulldown to the right of the input?"; "choice is remembered
with the project").

A length is always stored in the project's unit (feet, or metres). The pulldown only changes how it is typed and
read: inches (centimetres in a metre project) show the same value times 12 (100). The choice is kept per field
with the project (`Ridge_InputUnits`, one property per field, so two people's choices merge), so both apps and
everyone opening the project see it alike."""

from __future__ import annotations

from .pset_cache import cached_pset

PSET = "Ridge_InputUnits"


def units(project) -> tuple:
    """(the project's unit, the small one): ("ft", "in") or ("m", "cm")."""
    return ("m", "cm") if project is not None and project.length_unit.is_metric else ("ft", "in")


def small_factor(project) -> float:
    return 100.0 if units(project)[1] == "cm" else 12.0


def unit_of(project, key: str) -> str:
    """How this field's length is typed: the project's unit or the small one."""
    big, small = units(project)
    if project is None:
        return big
    return small if (cached_pset(project.ifc_project, PSET) or {}).get(key) == small else big


def factor(project, key: str) -> float:
    """What a stored value is multiplied by to be shown (1, or 12 / 100)."""
    return small_factor(project) if unit_of(project, key) == units(project)[1] else 1.0


def set_unit(project, key: str, unit: str) -> bool:
    """Type this field's length in unit (the project's or the small one). Returns whether it changed."""
    big, small = units(project)
    unit = small if unit == small else big
    if unit_of(project, key) == unit:
        return False
    project.set_pset(project.ifc_project, PSET, {key: small if unit == small else None})
    return True
