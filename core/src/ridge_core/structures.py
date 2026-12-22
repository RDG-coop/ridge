"""Structures (0.33, Fen 261206): every building in the project, whatever made it.

A building is IFC's own IfcBuilding under the site, with a storey its parts are in. Ridge keeps no building
of its own (Fen 261206: "New building would create a new building in the IFC. Ridge would just read
this"): it lists them, makes an empty one (New building), puts selected elements in one (Add selected to
building), and says the phase a design demolishes one in (Ridge_Building's events, as a plant's Remove).
Where one came from: brought in from Ridge Points (fromscan), made here, or anything else (an architect's
IFC, Bonsai's own tools), all treated the same.
"""

from __future__ import annotations

import ifcopenshell.api
import ifcopenshell.util.element

from .pset_cache import cached_pset

PSET = "Ridge_Building"

# the elements a building can hold (Add selected): building elements and what is built into them
PARTS = ("IfcBuildingElement", "IfcBuiltElement", "IfcFurnishingElement", "IfcOpeningElement", "IfcCovering")


def buildings(project) -> list:
    """Every IfcBuilding in the project, by name."""
    return sorted(project.model.by_type("IfcBuilding"), key=lambda b: ((b.Name or "").lower(), b.GlobalId))


def origin(b) -> str:
    """Where a building came from, said: 'scan', 'here' (New building) or 'IFC' (anything else)."""
    if cached_pset(b, "Ridge_FromScan"):
        return "scan"
    if cached_pset(b, "Ridge_LinkedModel"):  # (0.46: an architect's model, linked)
        return "linked"
    return "here" if (cached_pset(b, PSET) or {}).get("MadeHere") else "IFC"


def storey(project, b):
    """The building's first storey (one is made when it has none)."""
    for el in ifcopenshell.util.element.get_decomposition(b):
        if el.is_a("IfcBuildingStorey"):
            return el
    st = ifcopenshell.api.run("root.create_entity", project.model, ifc_class="IfcBuildingStorey", name="Ground")
    st.Elevation = 0.0
    ifcopenshell.api.run("aggregate.assign_object", project.model, products=[st], relating_object=b)
    ifcopenshell.api.run("geometry.edit_object_placement", project.model, product=st)
    return st


def new_building(project, name: str = "") -> object:
    """An empty building under the site, with a ground storey: walls and roofs are drawn into it (Bonsai's
    tools) or added to it (Add selected to building)."""
    m = project.model
    name = str(name or "").strip() or _next_name(project)
    b = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuilding", name=name)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[b], relating_object=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=b)
    storey(project, b)
    project.set_pset(b, PSET, {"MadeHere": True})
    return b


def _next_name(project) -> str:
    have = {b.Name for b in project.model.by_type("IfcBuilding")}
    n = 1
    while f"Building {n}" in have:
        n += 1
    return f"Building {n}"


def building_of(el):
    """The building an element is in (through its storey), or None."""
    c = ifcopenshell.util.element.get_container(el)
    while c is not None and not c.is_a("IfcBuilding"):
        c = ifcopenshell.util.element.get_aggregate(c)
    return c


def add_to_building(project, b, elements) -> tuple[int, list]:
    """Put elements in a building (its storey). Returns (how many were put in, [(name, why) not put in]),
    each one not put in said: a building can hold building elements only; one already in another building
    is moved, and said."""
    st = storey(project, b)
    done, said = 0, []
    for el in elements:
        if el is None:
            continue
        name = el.Name or el.is_a()
        if el.is_a("IfcBuilding") or el.is_a("IfcSpatialElement"):
            said.append((name, "a place, not a part"))
            continue
        if not any(el.is_a(c) for c in PARTS):  # (is_a is False for a name the schema doesn't have)
            said.append((name, f"not a building part (an {el.is_a()})"))
            continue
        was = building_of(el)
        if was is not None and was.id() == b.id():
            said.append((name, "already in it"))
            continue
        ifcopenshell.api.run("spatial.assign_container", project.model, products=[el], relating_structure=st)
        if was is not None:
            said.append((name, f"moved from {was.Name or 'another building'}"))
        done += 1
    return done, said


# 0.71.0 (Fen 261215: "when I draw a cube to act as a floor ... If the object isnt an IFC object, could it bring up a
# pulldown for what it is and convert it to a generic IFC of that type?"): what a drawn shape can be made
MAKE_AS = (
    ("SLAB", "Slab (floor)", "IfcSlab", "FLOOR"),
    ("WALL", "Wall", "IfcWall", None),
    ("ROOF", "Roof", "IfcRoof", None),
    ("COLUMN", "Column", "IfcColumn", None),
    ("BEAM", "Beam", "IfcBeam", None),
    ("DOOR", "Door", "IfcDoor", None),
    ("WINDOW", "Window", "IfcWindow", None),
    ("GENERIC", "Generic", "IfcBuildingElementProxy", None),
)


def make_part(project, b, what: str, name: str, verts, faces) -> object:
    """A building part made from a drawn shape (verts (n, 3) local project units, faces: lists of indices, each
    a polygon) as the IFC class chosen (MAKE_AS), in the building's storey. Returns it."""
    import numpy as np

    rec = next((r for r in MAKE_AS if r[0] == str(what).upper()), None)
    if rec is None:
        raise ValueError(f"Not a kind of building part: {what}")
    v = np.asarray(verts, float)
    fc = [list(map(int, f)) for f in faces if len(f) >= 3]
    if len(v) < 3 or not fc:
        raise ValueError(f"{name}: no faces to make it from")
    m = project.model
    kw = {"predefined_type": rec[3]} if rec[3] else {}
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class=rec[2], name=str(name or rec[1]), **kw)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    pts = [[tuple(map(float, q)) for q in v]]
    shape = ifcopenshell.api.run("geometry.add_mesh_representation", m, context=project.context("Body"),
                                 vertices=pts, faces=[fc], unit_scale=1.0)  # fmt: skip
    ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=shape)
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=storey(project, b))
    return el


def hidden(b) -> bool:
    return bool((cached_pset(b, PSET) or {}).get("Hidden"))


def set_hidden(project, b, on: bool) -> None:
    """Shown or not, in both apps (kept in the project so both agree)."""
    project.set_pset(b, PSET, {"Hidden": bool(on)})


def parts(b) -> list:
    """The building's parts: what its storeys hold and what makes it up, once each."""
    out = {}
    for el in ifcopenshell.util.element.get_decomposition(b):
        if el.is_a("IfcElement"):
            out[el.id()] = el
    return list(out.values())


def move(project, b, dx: float, dy: float, turn: float = 0.0, pivot=(0.0, 0.0)) -> int:
    """A building moved by (dx, dy) and turned by `turn` (radians, about the vertical through `pivot`), local project
    units (0.91.0, Fen 261217: "I also cant move a building in QGIS, the layer is locked"). A linked architect's
    building: its Shift and Turn, as Blender's G and R set them. Any other: every part's placement, and its openings'
    and what fills them (each moved where it is, never through its parent). Returns how many were moved."""
    import math

    import ifcopenshell.util.placement
    import numpy as np

    from . import linked

    c, s = math.cos(turn), math.sin(turn)
    rot = np.array([[c, -s], [s, c]])
    px, py = float(pivot[0]), float(pivot[1])
    if linked.is_linked(b):
        p = linked.params(b)
        x, y = rot @ np.array([p["ShiftX"] - px, p["ShiftY"] - py]) + (px + dx, py + dy)
        deg = (p["Rotation"] + math.degrees(turn) + 180.0) % 360.0 - 180.0
        project.set_pset(b, linked.PSET, {"ShiftX": float(x), "ShiftY": float(y), "Rotation": float(deg)})
        return 1
    els, seen = [], set()

    def add(el):
        if el is not None and el.id() not in seen and getattr(el, "ObjectPlacement", None) is not None:
            seen.add(el.id())
            els.append(el)

    for el in parts(b):
        add(el)
        for r in getattr(el, "HasOpenings", None) or ():
            add(r.RelatedOpeningElement)
            for f in getattr(r.RelatedOpeningElement, "HasFillings", None) or ():
                add(f.RelatedBuildingElement)
    m = project.model
    t = np.eye(4)
    t[:2, :2] = rot
    t[:2, 3] = rot @ np.array([-px, -py]) + (px + dx, py + dy)
    # only those placed on their own: an opening placed in its wall, a window in its opening, go with it
    placed = {el.ObjectPlacement.id() for el in els}

    def under_another(el) -> bool:
        rel = getattr(el.ObjectPlacement, "PlacementRelTo", None)
        while rel is not None:
            if rel.id() in placed:
                return True
            rel = getattr(rel, "PlacementRelTo", None)
        return False

    roots = [el for el in els if not under_another(el)]
    before = {el.id(): np.asarray(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), float)
              for el in roots}  # fmt: skip
    for el in roots:
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el, matrix=t @ before[el.id()], is_si=False,
                             should_transform_children=True)  # fmt: skip
    project.forget("hardscape_outlines")
    return len(els)
