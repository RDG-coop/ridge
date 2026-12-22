"""Pads, now Areas (0.8.6): the names older code and scripts use, kept working.

A pad was a flat closed footprint at an elevation daylighting at one slope. In 0.8.6 it became an
**Area** (ridge_core.grading): the same thing with a profile (cut and fill slopes separate, an
optional bench), an optional sloped base and its own fillet and resample. Files are upgraded when
opened (``upgrade``); these functions do what they did, on Areas.
"""

from __future__ import annotations

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import grading, profiles, states
from .project import RidgeProject
from .pset_cache import cached_pset

PAD_KIND = grading.AREA


def add_pad(project: RidgeProject, polygon_local, elevation_local: float, slope: float = 3.0, name: str = "Pad",
            sid: str = states.BASE):  # fmt: skip
    """An Area at an elevation daylighting at slope:1 (cut and fill alike), as a pad was."""
    return grading.add_area(
        project, polygon_local, elevation_local, name=name, sid=sid, profile=profiles.daylight(slope), Mesh="grid"
    )  # fmt: skip (as a pad graded)


def edit_pad(project, el, polygon_local=None, elevation_local=None, slope=None, sid=states.BASE):
    values = {}
    if elevation_local is not None:
        values["Elevation"] = float(elevation_local)
    if slope is not None:
        values["Profile"] = profiles.daylight(slope)
    coords = None
    if polygon_local is not None:
        z = float(elevation_local if elevation_local is not None else grading.params(el)["Elevation"])
        ring = np.asarray(polygon_local.exterior.coords)[:-1, :2]
        coords = np.column_stack([ring, np.full(len(ring), z)])
    return grading.edit(project, el, sid, coords=coords, **values)


def pads(project, sid=None):
    """Areas, optionally only those visible in state sid."""
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        if grading.kind_of(el) == grading.AREA and (sid is None or states.visible(project, el, sid)):
            out.append(el)
    return out


def pad_params(el) -> dict:
    """An Area's outline (local), elevation (local) and slope (its profile's cut run)."""
    prm = grading.params(el)
    poly = shapely.Polygon(prm["points"][:, :2])
    return {"polygon": poly, "elevation": float(prm["Elevation"]), "slope": _run(el, prm)}


def _run(el, prm):
    from .project import RidgeProject  # noqa: F401  (for type checkers)

    name = prm.get("Profile") or ""
    if name.startswith("Daylight 1:"):
        try:
            return float(name.split(":")[1].split(" ")[0])
        except ValueError:
            pass
    return 3.0


def upgrade(project) -> int:
    """Pads written before 0.8.6 become Areas (same element: its outline as the armature at its
    elevation, its slope as a daylight profile, its place in the list kept). Returns how many."""
    n = 0
    for el in list(project.model.by_type("IfcAnnotation")):
        p = cached_pset(el, "Ridge_Pad")
        if not p or p.get("RidgeKind") != "Pad":
            continue
        rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint"), None)
        if rep is None:
            continue
        ring = np.asarray(rep.Items[0].Elements[0].Points.CoordList, float)[:, :2]
        z = float(p.get("Elevation") or 0.0)
        prof = profiles.ensure(project, profiles.daylight(float(p.get("Slope") or 3.0)))
        standard = el.Representation is not None
        if not standard:
            states.make_standard(project, el)
        grading._write_armature(project, el, np.column_stack([ring, np.full(len(ring), z)]), True)
        if not standard:
            states.make_nonstandard(project, el)
        project.set_pset(el, "Ridge_Area", {"RidgeKind": grading.AREA, **grading.DEFAULTS[grading.AREA],
                                             "Elevation": z, "Profile": prof, "Mesh": "grid"})  # fmt: skip
        op = cached_pset(el, "Ridge_Operation") or {}
        order = op.get("Order", p.get("Order", 1000.0 + el.id() * 1e-6))
        project.set_pset(el, "Ridge_Operation", {"RidgeKind": grading.AREA, "Order": float(order),
                                                  "Enabled": bool(op.get("Enabled", True))})  # fmt: skip
        pset = cached_pset(el, "Ridge_Pad", should_inherit=False)
        if pset and pset.get("id"):
            ifcopenshell.api.run("pset.remove_pset", project.model, product=el, pset=project.model.by_id(pset["id"]))
        el.ObjectType = "Ridge area"
        if not grading.tag_of(el):
            grading.set_tag(project, el, grading.next_tag(project, grading.AREA))
        n += 1
    return n


def __getattr__(name):
    """Names that lived here before the regrade got its own module (0.8): pads.regrade,
    pads.stale ... still work, so hosts and scripts written for 0.7 don't break."""
    from . import regrade as _regrade

    moved = {"regrade", "stale", "update_terrain_groups", "GROUPS", "StartingTerrain"}
    if name in moved:
        return getattr(_regrade, name)
    if name == "_Existing":
        return _regrade.StartingTerrain
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
