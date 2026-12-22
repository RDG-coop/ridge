"""Import an IFC (0.94.0, Fen 261218: "under General under export at the bottom we can have Import, and for now just
import IFCs? Id be curious how their categories land into ridge"; after his colleague's files from buildingSMART's
Certification-datasets would not open as Ridge projects).

An outside IFC is never opened as a Ridge project (a Ridge project is its DEM, phases, states and terrain; an outside
file has none of them, and Ridge would write its own into it): it is brought into the open project, each category of
element where Ridge keeps that kind of thing, and a report says where each went.

* **Plants** (`is_plant`): a geographic element that is vegetation (its PredefinedType VEGETATION, or its name or
  type says tree, shrub, hedge ...) becomes a Ridge plant, editable as any other: of a species named as the element
  (one species per name, its height and spread from the first one's size), at the middle of its base, on the ground of
  the state shown. Each remembers where it came from (Ridge_Imported), so importing the file again adds none twice.
* **Everything else** (buildings' walls and slabs, a bridge, signs, the other geographic elements such as lawns and
  soil, the site's own shapes): the file linked as one building of Structures (`linked`), read from it each time,
  never copied or changed; its layers (the file's own, or its kinds of element) shown or hidden there; the elements
  brought in as plants left out of it.
* **Where it goes**: by the file's map position (IfcMapConversion, or ePSet_MapConversion in IFC2X3) when it has one,
  else at the project's centre (said; then moved in Structures as any linked model).

Read with IfcOpenShell, any schema it reads (IFC2X3, IFC4, IFC4X3)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import linked
from .pset_cache import cached_pset

PSET = "Ridge_Imported"
FAR_M = 5000.0  # placed further than this from the project's centre by its map position: in another system
PLANT_WORDS = ("tree", "shrub", "bush", "hedge", "plant", "palm", "conifer", "vegetation", "perennial", "sapling",
               "oak", "maple", "pine", "birch", "willow", "spruce", "fir", "cedar")  # fmt: skip
GROUND_WORDS = ("grass", "lawn", "turf", "meadow", "verge", "ground cover", "groundcover", "moss", "mulch")
MIN_PLANT_M = 0.3  # smaller than this (an apple on a tree, a detail): not a plant of its own


class IfcImportError(ValueError):
    """Something a person can fix (no such file, not an IFC)."""


@dataclass
class Category:
    name: str  # "Walls", "Geographic elements: grass"
    count: int = 0
    lands: str = ""  # where it went
    examples: list = field(default_factory=list)


@dataclass
class Report:
    file: str
    schema: str
    placed: bool
    categories: list
    plants: int = 0  # plants added
    species: int = 0  # species added
    again: int = 0  # plants already brought in before
    building: str = ""  # the linked model's GlobalId
    where: str = ""  # how it was placed
    off_ground: int = 0  # plants beyond the terrain, at their own base
    notes: list = field(default_factory=list)

    def lines(self) -> list:
        out = [f"{self.file} ({self.schema})", self.where]
        for c in self.categories:
            ex = f" ({', '.join(c.examples[:3])})" if c.examples else ""
            out.append(f"{c.name} ×{c.count}{ex} → {c.lands}")
        if self.plants or self.again:
            out.append(f"Plants: {self.plants} added in {self.species} new species"
                       + (f"; {self.again} brought in before, not added again" if self.again else ""))  # fmt: skip
        if self.off_ground:
            out.append(f"{self.off_ground} of them beyond the terrain: at the height their file gives")
        return out + self.notes


def _words(el) -> str:
    import ifcopenshell.util.element

    t = ifcopenshell.util.element.get_type(el)
    return " ".join(str(x or "") for x in (el.Name, getattr(el, "ObjectType", None), t.Name if t else None)).lower()


def is_plant(el) -> bool:
    """Is it vegetation: a geographic element (or, in IFC2X3, a proxy) that says so."""
    if not (el.is_a("IfcGeographicElement") or el.is_a("IfcBuildingElementProxy")):
        return False
    w = _words(el)
    if any(re.search(rf"\b{re.escape(k)}s?\b", w) for k in GROUND_WORDS):
        return False  # (grass and lawns are vegetation in IFC, but ground in Ridge)
    if str(getattr(el, "PredefinedType", "") or "") == "VEGETATION":
        return True
    return any(re.search(rf"\b{re.escape(k)}s?\b", w) for k in PLANT_WORDS)


def kind_label(el) -> str:
    """Its IFC class in words, plural: "Building element proxies", "Walls", "Furniture"."""
    cls = el.is_a()[3:].replace("StandardCase", "")
    words = re.findall(r"[A-Z][a-z0-9]*", cls) or [cls]
    last = words[-1].lower()
    if last in ("furniture", "equipment", "earthworks"):
        pass
    elif last.endswith("y") and last[-2:-1] not in "aeiou":
        last = last[:-1] + "ies"
    elif last.endswith(("s", "ch", "sh", "x")):
        last += "es"
    else:
        last += "s"
    return " ".join([words[0], *(w.lower() for w in words[1:-1]), last] if len(words) > 1 else [last.capitalize()])


def _category(el) -> str:
    name = kind_label(el)
    if el.is_a("IfcGeographicElement"):
        what = re.sub(r"\s+", " ", str(el.Name or "").split(" - ")[-1]).strip().lower()
        return f"{name}: {what}" if what else name
    return name


class _Level:
    """A sampler giving one height (a plant beyond the terrain, at its own base)."""

    def __init__(self, z):
        self.z = z

    def sample(self, xy):
        return [self.z] * len(xy)


def _size_m(part) -> float:
    v = np.asarray(part["verts"], float)
    return float((v.max(axis=0) - v.min(axis=0)).max()) if len(v) else 0.0


def species_name(el) -> str:
    """The species a plant from an outside file is of: its name, without a number at the end ("apple tree 3")."""
    n = re.sub(r"[\s_#-]*\d+$", "", str(el.Name or "").strip()) or el.is_a()[3:]
    return n[:1].upper() + n[1:]


def _imported(project) -> set:
    out = set()
    for el in project.model.by_type("IfcGeographicElement"):
        p = cached_pset(el, PSET)
        if p and p.get("SourceId"):
            out.add((str(p.get("File") or ""), str(p["SourceId"])))
    return out


def run(project, path, sid="base", grade=None) -> Report:
    """Bring an outside IFC into the project (see the module). grade: a sampler of the state's ground (heights of the
    plants); the state's own when None."""
    import ifcopenshell

    from . import plants
    from .sampling import GradeSampler

    path = Path(path)
    if not path.is_file():
        raise IfcImportError(f"{path} is not a file")
    if path.suffix.lower() != ".ifc":
        raise IfcImportError(f"{path.name} isn't an IFC file")
    try:
        model = ifcopenshell.open(str(path))
    except Exception as e:
        raise IfcImportError(f"{path.name} couldn't be read as an IFC: {e}") from e
    from .project import is_ridge_model

    if is_ridge_model(model):
        raise IfcImportError(f"{path.name} is a Ridge project: open it in Ridge, or link it from Structures")
    info = linked.read(project, path)
    drawn = {q["guid"]: q for q in info["parts"]}
    b = linked.link(project, path, path.stem)
    rep = Report(path.name, model.schema, info["placed"], [], building=b.GlobalId)
    grade = grade or GradeSampler(project, sid)
    rep.where = _bring_near(project, b, info, grade) or "Placed by its map position"
    cats: dict = {}
    skip, before = [], _imported(project)
    kinds = plants.species_types(project)
    sizes: dict = {}
    ru = project.length_unit.metres
    for el in model.by_type("IfcElement"):
        if el.is_a("IfcOpeningElement") or el.is_a("IfcFeatureElement"):
            continue
        part = drawn.get(el.GlobalId)
        plant = is_plant(el) and part is not None and _size_m(part) >= MIN_PLANT_M
        cname = "Plants: " + species_name(el).lower() if plant else _category(el)
        c = cats.setdefault(cname, Category(cname))
        c.count += 1
        if el.Name and len(c.examples) < 3 and el.Name not in c.examples and not plant:
            c.examples.append(str(el.Name))
        if part is None:
            import ifcopenshell.util.element

            whole = bool(ifcopenshell.util.element.get_decomposition(el))
            c.lands = c.lands or ("drawn by its parts (listed with their own kinds)" if whole
                                  else "nothing: it has no shape Ridge can draw")  # fmt: skip
            continue
        if not plant:
            c.lands = f"Structures, linked as {b.Name} (layer {part['layer']})"
            continue
        skip.append(el.GlobalId)
        if (path.name, el.GlobalId) in before:
            rep.again += 1
            c.lands = "Plants (brought in before)"
            continue
        v = linked._to_local(project, b, part["verts"], info)
        lo, hi = v.min(axis=0), v.max(axis=0)
        x, y = float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2)
        height, spread = float(hi[2] - lo[2]), float(max(hi[0] - lo[0], hi[1] - lo[1]))
        name = species_name(el)
        t = kinds.get(name)
        if t is None:
            t = plants.add_species(project, name, None, round(height, 1) or None, round(spread, 1) or None)
            plants.set_plant_type(project, t, "Tree" if "tree" in _words(el) else "Shrub")
            kinds[name] = t
            rep.species += 1
        n = sizes[name] = sizes.get(name, 0) + 1
        g = grade
        if not np.isfinite(float(np.asarray(grade.sample([(x, y)]), float)[0])):
            g = _Level(float(lo[2]))  # (off the terrain: at its own base, said)
            rep.off_ground += 1
        p = plants.place_plant(project, t, x, y, g, fid=n, sid=sid)
        project.set_pset(p, PSET, {"File": path.name, "SourceId": el.GlobalId, "Category": el.is_a()})
        rep.plants += 1
        c.lands = f"Plants, species {name} ({height:.0f} {'ft' if abs(ru - 0.3048) < 0.01 else 'm'} tall)"
    if skip:
        project.set_pset(b, linked.PSET, {"Skip": json.dumps(sorted(skip))})
    rep.categories = sorted(cats.values(), key=lambda c: (not c.name.startswith("Plants"), c.name))
    if info["note"] and info["placed"]:
        rep.notes.append(info["note"])
    elif "couldn't be drawn" in (info["note"] or ""):
        rep.notes.append(info["note"].split("; ")[-1])
    if not linked.shapes(project, b):
        rep.notes.append("Nothing of it is left to draw as a linked model: everything came in as plants")
    project.set_pset(b, PSET, {"File": path.name, "SourceId": "", "Category": "linked model",
                               "Said": json.dumps(rep.lines())})  # fmt: skip
    return rep


def _bring_near(project, b, info, grade) -> str:
    """Put a model with no map position, or one whose map position is far from the project (another coordinate
    system), at the property's centre (the project's when there is none), its own origin on the ground there.
    Returns what was done ("" when it stays where its map position puts it)."""
    from . import workarea

    parts = info["parts"]
    if not parts:
        return ""
    v = np.vstack([linked._to_local(project, b, q["verts"], info) for q in parts])
    lo, hi = v.min(axis=0), v.max(axis=0)
    here = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
    far = FAR_M / project.length_unit.metres
    if info["placed"] and np.hypot(*here) < far:
        return ""
    try:
        prop, _name = workarea.property_outline(project)
    except Exception:  # noqa: BLE001 (no property outline: the project's centre)
        prop = None
    if prop is not None and not prop.is_empty:
        c = prop.centroid if prop.contains(prop.centroid) else prop.representative_point()
        target, where = (c.x, c.y), "the property's centre"
    else:
        target, where = (0.0, 0.0), "the project's centre"
    z0 = float(linked._to_local(project, b, np.zeros((1, 3)), info)[0, 2])
    g = float(np.asarray(grade.sample(np.array([target])), float)[0])
    p = linked.params(b)
    shift = {"ShiftX": p["ShiftX"] + target[0] - here[0], "ShiftY": p["ShiftY"] + target[1] - here[1]}
    if np.isfinite(g):
        shift["ShiftZ"] = p["ShiftZ"] + g - z0
    project.set_pset(b, linked.PSET, {k: float(val) for k, val in shift.items()})
    why = ("its map position is in another coordinate system, far from the project" if info["placed"]
           else "it has no map position")  # fmt: skip
    return f"Put at {where}, its origin on the ground there: {why} (move it in Structures)"


def said(b) -> list:
    """What an import said, kept with its linked model."""
    p = cached_pset(b, PSET) or {}
    try:
        return list(json.loads(p.get("Said") or "[]"))
    except ValueError:
        return []
