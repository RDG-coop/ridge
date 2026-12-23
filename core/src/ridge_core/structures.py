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

from . import states
from .pset_cache import cached_pset

PSET = "Ridge_Building"

# the elements a building can hold (Add selected): building elements and what is built into them
PARTS = ("IfcBuildingElement", "IfcBuiltElement", "IfcFurnishingElement", "IfcOpeningElement", "IfcCovering")


def buildings(project, sid=None) -> list:
    """Every IfcBuilding in the project, by name. sid (0.105.24): only those of that design state (`in_state`)."""
    out = sorted(project.model.by_type("IfcBuilding"), key=lambda b: ((b.Name or "").lower(), b.GlobalId))
    return out if sid is None else [b for b in out if in_state(project, b, sid)]


def _states_of(b, key) -> list:
    import json

    try:
        return list(json.loads((cached_pset(b, PSET) or {}).get(key) or "[]"))
    except (TypeError, ValueError):
        return []


def in_state(project, b, sid) -> bool:
    """Whether a building is of a design state (0.105.24, the design-state audit: one made in an iteration was in
    every state, and one removed in an iteration was removed from all): the nearest of the state and the states it
    grew from that says so decides: removed there, not; made there, yes; none says: yes unless it was made in an
    iteration (then only there and in what grows from it)."""
    only, gone = _states_of(b, "OnlyIn"), _states_of(b, "RemovedIn")
    for s in states.chain(project, sid):
        if s in gone:
            return False
        if s in only:
            return True
    return not only


def remove_in_state(project, b, sid) -> bool:
    """A building taken out of a design state. Returns whether it is to be deleted from the file altogether: in a
    Base, or one that was made in this very iteration; otherwise it is noted as removed there and stays for the
    others."""
    import json

    if states.is_base(project, sid) or _states_of(b, "OnlyIn") == [sid]:
        return True
    project.set_pset(b, PSET, {"RemovedIn": json.dumps(sorted({*_states_of(b, "RemovedIn"), sid}))})
    return False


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


def new_building(project, name: str = "", sid=None) -> object:
    """An empty building under the site, with a ground storey: walls and roofs are drawn into it (Bonsai's
    tools) or added to it (Add selected to building)."""
    m = project.model
    name = str(name or "").strip() or _next_name(project)
    b = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuilding", name=name)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[b], relating_object=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=b)
    storey(project, b)
    project.set_pset(b, PSET, {"MadeHere": True})
    if sid is not None and not states.is_base(project, sid):  # (0.105.24: made in an iteration, of it only)
        import json

        project.set_pset(b, PSET, {"OnlyIn": json.dumps([sid])})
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


def make_part(project, b, what: str, name: str, verts, faces, sid=None) -> object:
    """A building part made from a drawn shape (verts (n, 3) local project units, faces: lists of indices, each
    a polygon) as the IFC class chosen (MAKE_AS), in the building's storey. Returns it. sid (0.105.24): the design
    state it is made in: in an iteration it exists only there."""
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
    if sid is not None and not states.is_base(project, sid):
        states.mark_added_in_state(project, el, sid, phase=False)
    return el


def remove_part(project, b, part_guid: str, sid) -> str:
    """One part of a building taken out (0.105.35, Fen 261223: "the ability to delete specific structures elements";
    "delete only a part"). Returns what was done, in words; what can't be, a ValueError in words.

    A linked model's part: left out here, its file untouched, and it stays out when the file is read again
    (`linked.remove_parts`). A part of a building in this file: in a Base, or a part that exists only in this
    iteration, deleted with the openings and what fills them when it is a wall; in an iteration, a part that came
    from the state it grew from is not shown there, and every other state keeps it. A light building (one from a
    scan, kept as a list of walls and roof faces, drawn as one mesh) has no part to take out: Make IFC first."""
    from . import fromscan, linked

    if linked.is_linked(b):
        n = linked.remove_parts(project, b, [part_guid])
        return "Taken out of the linked model here (its file is as it was)" if n else "It was taken out already"
    if fromscan.is_light(b):
        raise ValueError("A light building is drawn as one mesh and has no part to take out: Make IFC builds its "
                         "walls and roof faces as parts, then one can be removed")  # fmt: skip
    try:
        el = project.model.by_guid(str(part_guid))
    except RuntimeError:
        raise ValueError("That part is not in the project any more") from None
    parts = ifcopenshell.util.element.get_decomposition(b)
    holes = [r.RelatedOpeningElement for w in parts for r in (getattr(w, "HasOpenings", None) or ())]
    fills = [r.RelatedBuildingElement for h in holes for r in (h.HasFillings or ())]
    if el.id() not in {e.id() for e in (*parts, *holes, *fills)}:
        raise ValueError(f"{el.Name or 'That'} is not a part of {b.Name or 'this building'}")
    name = el.Name or el.is_a()
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        mine = [r.RelatedOpeningElement for r in (getattr(el, "HasOpenings", None) or ())]
        inside = [r.RelatedBuildingElement for h in mine for r in (h.HasFillings or ())]
        fromscan.remove_products(project, list({e.id(): e for e in (el, *mine, *inside)}.values()))
        return f"{name} removed from {b.Name or 'the building'}"
    states.set_override(project, el, sid, vis=False)
    return f"{name} removed from {b.Name or 'the building'} in this design state (the others keep it)"


def reshape_in_state(project, el, sid, verts, faces):
    """A building part reshaped in a design state (0.105.24, Fen 261222: "in that new iteration, move that cube. When
    I then switch back to base, the cube stays where it was in the iteration"). In a Base, or a part that exists only
    in this state: the part itself. In an iteration, a part that came from the state it grew from: a copy of it,
    there only, with the new shape, and the one it came from not shown there; every other state keeps it as it was.
    Returns the element that holds the shape (the part, or its copy)."""
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        own = el.Representation is None  # (its shape is held for its state: back, changed, held again)
        if own:
            states.make_standard(project, el)
        set_part_shape(project, el, verts, faces)
        if own:
            states.make_nonstandard(project, el)
        return el
    m = project.model
    kw = {"predefined_type": el.PredefinedType} if getattr(el, "PredefinedType", None) else {}
    new = ifcopenshell.api.run("root.create_entity", m, ifc_class=el.is_a(), name=el.Name, **kw)
    if getattr(el, "ObjectType", None):
        new.ObjectType = el.ObjectType
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=new)
    box = ifcopenshell.util.element.get_container(el)
    if box is not None:
        ifcopenshell.api.run("spatial.assign_container", m, products=[new], relating_structure=box)
    set_part_shape(project, new, verts, faces)
    states.mark_added_in_state(project, new, sid, phase=False)
    states.set_override(project, el, sid, vis=False)
    return new


def set_part_shape(project, el, verts, faces) -> None:
    """A building part reshaped where it stands (0.105.24, Fen 261222: "when I hit refresh, it totally reset the
    buildings location and scale, undid all the work I did ... resize, reshape without refresh reverting it all"):
    its body is the mesh given (verts (n, 3) local project units, faces: lists of indices), its placement the
    project's own. What it was before (another program's wall with its layers and openings) is not kept as that: it
    is the shape the person left it in."""
    import numpy as np

    v = np.asarray(verts, float)
    fc = [list(map(int, f)) for f in faces if len(f) >= 3]
    if len(v) < 3 or not fc:
        raise ValueError(f"{el.Name or 'The part'}: no faces left to make it from")
    m = project.model
    for rep in [r for r in (el.Representation.Representations if el.Representation else ()) if
                r.RepresentationIdentifier == "Body"]:  # fmt: skip
        ifcopenshell.api.run("geometry.unassign_representation", m, product=el, representation=rep)
        ifcopenshell.api.run("geometry.remove_representation", m, representation=rep)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    pts = [[tuple(map(float, q)) for q in v]]
    shape = ifcopenshell.api.run("geometry.add_mesh_representation", m, context=project.context("Body"),
                                 vertices=pts, faces=[fc], unit_scale=1.0)  # fmt: skip
    ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=shape)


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


def move(project, b, dx: float, dy: float, turn: float = 0.0, pivot=(0.0, 0.0), sid=None) -> int:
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
    if sid is not None and not states.is_base(project, sid) and not linked.is_linked(b):
        # 0.105.24 (the design-state audit, Fen 261222: "check if any systems are not respond to the design states"):
        # moved in an iteration, a building is moved there only: each of its parts shown there reshaped in that
        # state (`reshape_in_state`: a copy of its own there), where every state's placements were moved before.
        # Its parts become the meshes they are drawn as; a wall's openings are cut into them no longer there.
        from . import fromscan

        by = {}
        for sh in fromscan.shapes(project, b, sid):
            if sh["kind"] == "opening":
                continue
            v, f, n = by.setdefault(sh["guid"], ([], [], [0]))
            v.append(np.asarray(sh["verts"], float))
            f.extend([[int(k) + n[0] for k in face] for face in sh["faces"]])
            n[0] += len(sh["verts"])
        for guid, (v, f, _n) in by.items():
            pts = np.vstack(v)
            pts[:, :2] = (pts[:, :2] - (px, py)) @ rot.T + (px + dx, py + dy)
            reshape_in_state(project, project.model.by_guid(guid), sid, pts, f)
        project.forget("hardscape_outlines")
        return len(by)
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
