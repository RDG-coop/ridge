"""Spot elevations (0.45, Fen 261210: "Under general > general, and below section views ... a carrot called
"labels". First label to add is "spot elevations", where I would just draw a point, and that point would label the
spot elevation of the terrain/hardscape at that exact place. They would be parametric so as the elevation changed, it
would adjust. If it were possible to add one to a vertex/station on a terrain operation, so its parametrically tied to
that, that would be ideal!").

A spot is an IfcAnnotation (ObjectType "Ridge spot elevation") with its settings in Ridge_Spot:

* **free**: a point (x, y local). Its elevation is whatever is on top there in the state shown: a hardscape's top
  where one covers the point, else the finished grade.
* **tied**: to a terrain operation's vertex (its id, kept through edits) or station (its key). It goes where that
  vertex or station is in the state shown, and reads the top there the same way.

Nothing about the elevation is stored: it is worked out each time it is drawn, so it always follows the design. A spot
whose point can't be found (its vertex deleted, its operation gone, off the terrain) is drawn without a number and
says why, never with a made-up one.

Drawn as in RDG's DWG plans: a small circle with a cross, the elevation beside it."""

from __future__ import annotations

import json
from dataclasses import dataclass

import ifcopenshell.api

from .project import Chunk
from .pset_cache import cached_pset

PSET = "Ridge_Spot"
KIND = "spot"
OBJECT_TYPE = "Ridge spot elevation"
FREE, VERTEX, STATION = "free", "vertex", "station"
DEFAULTS = {"x": 0.0, "y": 0.0, "tied": FREE, "op": "", "at": "", "decimals": 2}
SYMBOL_INCHES = 0.08  # the circle's radius on a sheet at 1" = 20': about 1.6 ft (scaled by the project's unit)


@dataclass
class Placed:
    """A spot worked out in a state: where it is and its elevation (None: couldn't, and why)."""

    guid: str
    name: str
    xy: tuple | None
    z: float | None  # local (add the project's origin z for the real elevation)
    text: str  # the number drawn beside it ("" when there is none)
    problem: str = ""
    tied: str = FREE
    what: str = ""  # what it is tied to, in words ("L1 V3"), "" when free


class Spot:
    """One spot elevation as stored in the IFC."""

    def __init__(self, project, el):
        self.project, self.el = project, el

    @classmethod
    def create(cls, project, name, xy=None, tied=FREE, op="", at="") -> Spot:
        m = project.model
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
        el.PredefinedType = "USERDEFINED"
        el.ObjectType = OBJECT_TYPE
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        project.assign_chunk(el, Chunk.TERRAIN)
        s = cls(project, el)
        prm = dict(DEFAULTS, tied=tied, op=op or "", at=str(at or ""))
        if xy is not None:
            prm["x"], prm["y"] = float(xy[0]), float(xy[1])
        s.set_params(prm)
        return s

    @classmethod
    def all(cls, project) -> list[Spot]:
        out = []
        for el in project.model.by_type("IfcAnnotation"):
            p = cached_pset(el, PSET)
            if p and p.get("RidgeKind") == KIND:
                out.append(cls(project, el))
        return out

    @classmethod
    def get(cls, project, guid) -> Spot:
        return cls(project, project.model.by_guid(guid))

    @property
    def guid(self) -> str:
        return self.el.GlobalId

    @property
    def name(self) -> str:
        return self.el.Name or "Spot"

    def rename(self, name) -> bool:
        name = (name or "").strip()
        if not name or name == self.el.Name:
            return False
        self.el.Name = name
        return True

    @property
    def params(self) -> dict:
        p = cached_pset(self.el, PSET) or {}
        return dict(DEFAULTS, **json.loads(p.get("Params") or "{}"))

    def set_params(self, prm: dict) -> None:
        self.project._set_pset(self.el, PSET, {"RidgeKind": KIND, "Params": json.dumps(prm)})

    def set(self, **values) -> None:
        prm = self.params
        for k, v in values.items():
            if k not in DEFAULTS:
                raise KeyError(k)
            prm[k] = v
        if prm["tied"] not in (FREE, VERTEX, STATION):
            raise ValueError("A spot is free, or tied to a vertex or a station")
        prm["decimals"] = int(min(max(int(prm["decimals"]), 0), 3))
        self.set_params(prm)

    def remove(self) -> None:
        ifcopenshell.api.run("root.remove_product", self.project.model, product=self.el)


def _operation(project, guid, sid):
    from . import grading

    try:
        el = project.model.by_guid(guid)
    except RuntimeError:
        return None
    return grading.current_in(project, el, sid)


def tied_point(project, prm, sid) -> tuple[tuple | None, str, str]:
    """Where a tied spot is in state sid: ((x, y) or None, what it is tied to in words, the problem if any)."""
    from . import grading, stations

    el = _operation(project, prm["op"], sid) if prm["op"] else None
    if el is None:
        return None, "", "The terrain operation it was tied to is gone: tie it again, or make it free"
    tag = grading.tag_of(el)
    if prm["tied"] == VERTEX:
        ids = stations.vertex_ids(el)
        pts = grading.params(el)["points"]
        if prm["at"] not in ids or len(ids) != len(pts):
            return None, tag, "Its vertex was deleted: tie it to another, or make it free"
        k = ids.index(prm["at"])
        return (float(pts[k][0]), float(pts[k][1])), f"{tag} V{k + 1}", ""
    lay = stations.layout(project, el)
    s = next((x for x in lay.stations if x.key == prm["at"]), None)
    if s is None:
        return None, tag, "Its station was removed: tie it to another, or make it free"
    if s.xy is None:
        return None, f"{tag} {s.ident}", s.problem or "Its station is not on the line"
    return (float(s.xy[0]), float(s.xy[1])), f"{tag} {s.ident}", ""


def top_at(project, sid, xy, grade=None) -> float | None:
    """What is on top at a point in state sid (local z): a hardscape's top where one covers it, else the finished
    grade; None off the terrain."""
    import numpy as np
    import shapely

    from . import hardscape
    from .sampling import GradeSampler

    grade = grade or GradeSampler(project, sid)
    z = float(np.asarray(grade.sample([xy]), float)[0])
    if not np.isfinite(z):
        return None
    pt = shapely.Point(xy)
    for el in hardscape.elements(project, sid):
        try:
            poly = hardscape.footprint(project, el, sid, grade)
        except Exception as e:  # (a hardscape that can't be worked out isn't on top of anything; noted)
            from . import log

            log.caught(e, f"reading {el.Name}'s outline for a spot elevation")
            continue
        if poly.is_empty or not poly.covers(pt):
            continue
        prm = hardscape.params(el)
        z = hardscape.base_at(project, el, sid, grade, xy, z)  # (0.64.0: the design it follows, as its panels)
        off = float(prm.get("Offset") or 0.0)
        sts = hardscape.stations(el)
        if any(x.get("offset") is not None for x in sts):
            line = hardscape.axis_line(project, el, sid, grade)
            d = float(shapely.line_locate_point(line, pt)) / hardscape._ft(project)
            off = hardscape.along(sts, "offset", off, d)
        return z + off * hardscape.INCH * hardscape._ft(project)
    return z


def place(project, sid, spots=None, grade=None) -> list[Placed]:
    """Every spot (or those given) worked out in state sid."""
    from .sampling import GradeSampler

    spots = Spot.all(project) if spots is None else spots
    if not spots:
        return []
    grade = grade or GradeSampler(project, sid)
    oz = float(project.origin[2])
    out = []
    for s in spots:
        prm = s.params
        if prm["tied"] == FREE:
            xy, what, problem = (float(prm["x"]), float(prm["y"])), "", ""
        else:
            xy, what, problem = tied_point(project, prm, sid)
        z = None
        if xy is not None and not problem:
            z = top_at(project, sid, xy, grade)
            if z is None:
                problem = "Off the terrain: no elevation there"
        text = f"{z + oz:.{int(prm['decimals'])}f}" if z is not None else ""
        out.append(Placed(s.guid, s.name, xy, z, text, problem, prm["tied"], what))
    return out


def symbol_radius(project) -> float:
    """The circle's radius in the project's units (about 1.6 ft)."""
    ft = 0.3048 / project.length_unit.metres
    return 1.6 * ft


def symbol_lines(xy, r) -> list:
    """The circle with a cross, as line strings [(x, y), ...] (for CAD and for apps that draw lines)."""
    import math

    x, y = xy
    circle = [(x + r * math.cos(t * math.pi / 12), y + r * math.sin(t * math.pi / 12)) for t in range(25)]
    return [circle, [(x - r, y), (x + r, y)], [(x, y - r), (x, y + r)]]


def next_name(project) -> str:
    n = len(Spot.all(project)) + 1
    names = {s.name for s in Spot.all(project)}
    while f"Spot {n}" in names:
        n += 1
    return f"Spot {n}"
