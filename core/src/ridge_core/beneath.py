"""Context beneath the design (0.45, Fen 261210: "context layers (QGIS and CAD) should always show beneath IFC
elements, so that the IFC elements are never invisible below Context. This could also be a toggle check box for
each context type").

Each GIS context layer ("context:<name>") and linked CAD drawing ("cad:<guid>") is kept beneath the design unless
its Beneath the design box is unticked (kept with the project, in Ridge_ContextBelow: the ones that are NOT).

* QGIS draws them under Ridge's own layers, just above the terrain (the layer order; qgis/ridge_qgis/layers.py).
* Blender drapes them on the ground and lifts them off it as before, except where a hardscape covers the ground:
  there they go a little under the ground, so the hardscape's top hides them (`ground_beneath`).

Display only: nothing about the design changes."""

from __future__ import annotations

import json

import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_ContextBelow"


def key_of(role: str) -> str:
    """The key a layer is kept under: "context:<name>" as it is, "cad:<guid>:<kind>" as "cad:<guid>"."""
    parts = str(role or "").split(":")
    if parts[0] == "cad" and len(parts) >= 2:
        return f"cad:{parts[1]}"
    return str(role or "")


def _not_below(project) -> set:
    p = cached_pset(project.ifc_project, PSET) or {}
    try:
        return set(json.loads(p.get("NotBelow") or "[]"))
    except (TypeError, ValueError):
        return set()


def below(project, role: str) -> bool:
    """Whether this context layer or drawing is kept beneath the design (yes, unless unticked)."""
    return key_of(role) not in _not_below(project)


def set_below(project, role: str, on: bool) -> bool:
    """Tick or untick it. Returns whether that changed anything."""
    off = _not_below(project)
    k = key_of(role)
    was = k not in off
    if bool(on) == was:
        return False
    (off.discard if on else off.add)(k)
    project.set_pset(project.ifc_project, PSET, {"NotBelow": json.dumps(sorted(off))})
    return True


def cover(project, sid):
    """Where the design covers the ground in state sid: the hardscape's outlines, as one shape (or None). Worked out
    each time (hardscape changes often; this is drawn rarely)."""
    import shapely

    from . import hardscape, log
    from .sampling import GradeSampler

    grade = GradeSampler(project, sid)
    parts = []
    for el in hardscape.elements(project, sid):
        try:
            g = hardscape.footprint(project, el, sid, grade)
        except Exception as e:  # (one that can't be worked out covers nothing; noted)
            log.caught(e, f"{el.Name}'s outline, to keep context beneath it")
            continue
        if g is not None and not g.is_empty:
            parts.append(g)
    return shapely.union_all(parts) if parts else None


def ground_beneath(project, sid, ground, shape=None):
    """A ground function (xy -> z) for draping context: the ground itself, and where the design covers it a little
    under it (twice the lines' lift, so a line ends under the hardscape's top and is hidden by it)."""
    import shapely

    from . import linework

    shape = cover(project, sid) if shape is None else shape
    if shape is None:
        return ground
    drop = 2.0 * linework.lift(project)

    def z(xy):
        xy = np.atleast_2d(np.asarray(xy, float))
        out = np.asarray(ground(xy), float).copy()
        inside = shapely.contains_xy(shape, xy[:, 0], xy[:, 1]) | shapely.intersects_xy(shape, xy[:, 0], xy[:, 1])
        out[inside] -= drop
        return out

    return z
