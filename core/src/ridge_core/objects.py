"""General mesh elements authored in a host (e.g. a boulder or bench added in Blender).

Each is a real IFC element in a chunk (Hardscape + Structures or Entourage + Objects) and
has a **kind** chosen from a short list (OBJECT_KINDS: Seating, Sign, Stone, Vehicle ...).
The kind decides the IFC class, always an existing IFC 4.3 one (a sign is an IfcSign, a
fence an IfcRailing of type FENCE, a boulder an IfcGeographicElement); only "Other" falls
back to the generic class of its chunk (IfcBuildingElementProxy / IfcFurnishingElement).
Ridge guesses the kind from the object's name, and it can be changed at any time.

Geometry lives on an IFC **type** (IfcFurnitureType, IfcSignType ...), stored once: every
object with the same type name and the same mesh is an occurrence of one type and shares its
geometry through a mapped representation, as plants do. The occurrence's placement carries
location and rotation. A content hash detects mesh edits.
"""

from __future__ import annotations

import hashlib
import re

import ifcopenshell.api
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.schema
import numpy as np

from . import kinds, states
from .objectkinds import (  # noqa: F401 (part of this module's API)
    OBJECT_KINDS,
    OTHER,
    ObjectKind,
    guess_kind,
    object_kinds,
)
from .project import Chunk, RidgeProject
from .pset_cache import cached_pset

KIND = "Object"
PSET = "Ridge_Object"
PSET_TYPE = "Ridge_ObjectType"
CLASS_FOR_CHUNK = {Chunk.HARDSCAPE: "IfcBuildingElementProxy", Chunk.ENTOURAGE: "IfcFurnishingElement"}
_KINDS = {k.key: k for k in OBJECT_KINDS}


def kind_of(el) -> str:
    """The kind key of a mesh element ("other" if never set)."""
    k = (cached_pset(el, PSET) or {}).get("Kind")
    return k if k in _KINDS else OTHER


def kind_label(el) -> str:
    return _KINDS[kind_of(el)].label


def _class_for(kind: ObjectKind, chunk: Chunk | None) -> str:
    return kind.ifc_class or CLASS_FOR_CHUNK.get(chunk, CLASS_FOR_CHUNK[Chunk.ENTOURAGE])


def type_label(name: str) -> str:
    """Object type from a name: Blender's .001-style suffixes and trailing numbers removed
    ("Bench.002" -> "Bench", "Boulder 3" -> "Boulder")."""
    base = re.sub(r"(\.\d+)+$", "", (name or "").strip())
    base = re.sub(r"[\s_-]*\d+$", "", base).strip()
    return base or "Object"


def label_of(el) -> str:
    """The object type of a mesh element (stored, or derived from its name)."""
    p = cached_pset(el, PSET) or {}
    return p.get("TypeLabel") or type_label(el.Name)


def mesh_hash(verts, tris) -> str:
    """Short content hash of a mesh, used to detect reshaping."""
    h = hashlib.sha1()
    h.update(np.round(np.asarray(verts, float), 5).tobytes())
    h.update(np.asarray(tris, np.int64).tobytes())
    return h.hexdigest()[:16]


def same_mesh(verts_a, tris_a, verts_b, tris_b, tolerance: float = 1e-4) -> bool:
    """Whether two meshes are the same shape within a tolerance (project units).

    mesh_hash is exact after rounding, so a value sitting on a rounding boundary can hash
    differently after a harmless round trip through an app's single-precision numbers: of a
    26,768-vertex rock, one coordinate did, and Blender reported the rock as reshaped every
    time the project was opened (RDG, 0.8.0). Compare with this before believing a changed hash."""
    va, vb = np.asarray(verts_a, float), np.asarray(verts_b, float)
    ta, tb = np.asarray(tris_a), np.asarray(tris_b)
    if va.shape != vb.shape or ta.shape != tb.shape:
        return False
    return bool(np.array_equal(ta, tb)) and (not len(va) or float(np.abs(va - vb).max()) <= tolerance)


def _shape(project, verts, tris):
    m = project.model
    item = m.createIfcTriangulatedFaceSet(
        m.createIfcCartesianPointList3D(np.asarray(verts, float).tolist()),
        None,
        None,
        (np.asarray(tris) + 1).tolist(),
        None,
    )
    return m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [item])


# ---------- types: geometry stored once ----------


def _type_index(project) -> dict:
    """{(IFC type class, type name, mesh hash): the IFC type}."""

    def read():
        out = {}
        for t in project.model.by_type("IfcElementType"):
            p = cached_pset(t, PSET_TYPE)
            if p and p.get("MeshHash"):
                out[(t.is_a(), t.Name, p["MeshHash"])] = t
        return out

    return project.cached("object_types", read)


def _type_for(project, ifc_class: str, kind: ObjectKind, label: str, verts, tris):
    """The type holding this mesh under this name (found, or made)."""
    m = project.model
    type_class, h = ifc_class + "Type", mesh_hash(verts, tris)
    index = _type_index(project)
    t = index.get((type_class, label, h))
    if t is not None:
        return t
    t = ifcopenshell.api.run("root.create_entity", m, ifc_class=type_class, name=label)
    if kind.predefined_type and hasattr(t, "PredefinedType"):
        t.PredefinedType = kind.predefined_type
        if kind.predefined_type == "USERDEFINED":
            t.ElementType = kind.object_type
    ifcopenshell.api.run("geometry.assign_representation", m, product=t, representation=_shape(project, verts, tris))
    project.set_pset(t, PSET_TYPE, {"Kind": kind.key, "MeshHash": h})
    index[(type_class, label, h)] = t
    return t


def _drop_type_if_unused(project, t) -> None:
    if t is None or (t.Types and any(rel.RelatedObjects for rel in t.Types)):
        return
    if not cached_pset(t, PSET_TYPE):
        return  # not one of ours (a state-geometry holder, or another program's type)
    project.forget("object_types")
    ifcopenshell.api.run("root.remove_product", project.model, product=t)


def _drop_own_shape(project, el) -> None:
    """Remove an element's own representation (direct or mapped), leaving its type's geometry alone."""
    m = project.model
    shape = el.Representation
    if shape is None:
        return
    el.Representation = None
    reps = list(shape.Representations)
    m.remove(shape)
    for rep in reps:
        ifcopenshell.api.run("geometry.remove_representation", m, representation=rep)


def _retype(project, el, kind: ObjectKind, verts, tris, standard: bool | None = None):
    """Make el an occurrence of the type for (its class, its label, this mesh). standard: whether
    it shows its geometry (Base content); by default as it does now."""
    m = project.model
    old = ifcopenshell.util.element.get_type(el)
    new = _type_for(project, el.is_a(), kind, label_of(el), verts, tris)
    if old is not None and old == new:
        return
    if standard is None:
        standard = el.Representation is not None
    if old is not None:
        holder = old.Name == states.HOLDER_NAME
        ifcopenshell.api.run("type.unassign_type", m, related_objects=[el])
        if holder:
            states.remove_holder(project, old, with_geometry=True)
    _drop_own_shape(project, el)
    if getattr(el, "PredefinedType", None) is not None:
        el.PredefinedType = None  # an occurrence takes its predefined type from its type
    ifcopenshell.api.run(
        "type.assign_type", m, related_objects=[el], relating_type=new, should_map_representations=standard
    )
    _drop_type_if_unused(project, old)


def add_mesh_element(
    project: RidgeProject,
    chunk: Chunk,
    name: str,
    verts,
    tris,
    matrix,
    sid: str = states.BASE,
    kind: str | None = None,
):
    """verts/tris in the element's own coordinates (project units); matrix 4x4 placement.
    kind: a key of OBJECT_KINDS (guessed from the name when not given)."""
    k = _KINDS[kind if kind in _KINDS else guess_kind(name)]
    el = project.new_element(_class_for(k, chunk), name, chunk, matrix=np.asarray(matrix, float))
    project.set_pset(
        el,
        PSET,
        {"RidgeKind": KIND, "Kind": k.key, "MeshHash": mesh_hash(verts, tris), "TypeLabel": type_label(name)},
    )
    _retype(project, el, k, verts, tris, standard=True)
    states.mark_added_in_state(project, el, sid)
    return el


def mesh_elements(project):
    """All mesh elements Ridge manages (any state)."""
    out = []
    for el in project.model.by_type("IfcElement"):
        p = cached_pset(el, PSET)
        if p and p.get("RidgeKind") == KIND:
            out.append(el)
    return out


def _face_set(representations):
    for rep in representations:
        for item in rep.Items:
            if item.is_a("IfcTriangulatedFaceSet"):
                return np.array(item.Coordinates.CoordList, float), np.array(item.CoordIndex, np.int64) - 1
    return None


def mesh_of(el):
    """(verts, tris) in the element's own coordinates."""
    t = ifcopenshell.util.element.get_type(el)
    found = None
    if t is not None and t.RepresentationMaps:
        found = _face_set(rm.MappedRepresentation for rm in t.RepresentationMaps)
    if found is None:  # geometry on the element itself (files from before object types)
        found = _face_set(states.representations(el))
    return found if found is not None else (np.zeros((0, 3)), np.zeros((0, 3), np.int64))


def placement_matrix(el) -> np.ndarray:
    """4x4 placement of an element in project units."""
    return ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement)


def set_mesh(project, el, verts, tris):
    """Replace geometry (Base). Callers handle iterations by copy-on-write. Other objects
    sharing the old type keep the old shape: this one moves to the type for its new mesh."""
    _retype(project, el, _KINDS[kind_of(el)], verts, tris)
    project.set_pset(el, PSET, {"MeshHash": mesh_hash(verts, tris)})


def set_kind(project, el, kind: str):
    """Change an object's kind, and with it its IFC class (the element keeps its identity,
    place, phase and states). Returns the element (a new handle when the class changed)."""
    if kind not in _KINDS:
        raise KeyError(kind)
    k = _KINDS[kind]
    verts, tris = mesh_of(el)
    target = _class_for(k, chunk_of(project, el))
    if not el.is_a(target):
        old = ifcopenshell.util.element.get_type(el)
        if old is not None:
            holder = old.Name == states.HOLDER_NAME
            ifcopenshell.api.run("type.unassign_type", project.model, related_objects=[el])
            if holder:
                states.remove_holder(project, old, with_geometry=True)
            else:
                _drop_type_if_unused(project, old)
        standard = el.Representation is not None
        _drop_own_shape(project, el)
        el = ifcopenshell.util.schema.reassign_class(project.model, el, target)
        if getattr(el, "PredefinedType", None) is not None:
            el.PredefinedType = None
        new = _type_for(project, el.is_a(), k, label_of(el), verts, tris)
        ifcopenshell.api.run(
            "type.assign_type",
            project.model,
            related_objects=[el],
            relating_type=new,
            should_map_representations=standard,
        )
        project.forget()  # handles to the old entity may be remembered
    project.set_pset(el, PSET, {"Kind": k.key})
    _retype(project, el, k, verts, tris)
    return el


def set_matrix(project, el, matrix):
    """Set an element's placement (Base); iterations store positions via states."""
    ifcopenshell.api.run(
        "geometry.edit_object_placement", project.model, product=el, matrix=np.asarray(matrix, float), is_si=False
    )


def chunk_of(project, el):
    """The chunk an element belongs to, or None."""
    for rel in getattr(el, "HasAssignments", []) or []:
        if rel.is_a("IfcRelAssignsToGroup"):
            p = cached_pset(rel.RelatingGroup, "Ridge_Chunk")
            if p:
                return Chunk[p["Key"]]
    return None


def follows_ground(el, project=None, sid=None) -> bool:
    """Whether a mesh element sits on finished grade by its origin (0.105.27: in design state sid, when given)."""
    own = bool((cached_pset(el, PSET) or {}).get("FollowGround"))
    return bool(states.value(project, el, sid, "FollowGround", own)) if project is not None and sid else own


def set_follows_ground(project, el, value: bool, sid=None):
    """(0.105.27, the design-state audit: changed in an iteration, it is that iteration's alone.)"""
    if sid and states.set_value(project, el, sid, "FollowGround", bool(value)):
        return
    project.set_pset(el, PSET, {"FollowGround": bool(value)})


def redrape(project, sid=states.BASE) -> int:
    """Put every Follow-ground element visible in sid on finished grade at its origin."""
    from .sampling import GradeSampler

    els = [e for e in mesh_elements(project) if follows_ground(e, project, sid) and states.visible(project, e, sid)]
    if not els:
        return 0
    g = GradeSampler(project, sid)
    for el in els:
        x, y, z = states.position(project, el, sid)
        nz = g.sample([(x, y)])[0]
        if np.isfinite(nz) and abs(nz - z) > 1e-6:
            if states.is_base(project, sid):
                m = placement_matrix(el).copy()
                m[2, 3] = nz
                set_matrix(project, el, m)
            else:
                states.move(project, el, sid, [x, y, nz])
    return len(els)


def set_chunk(project, el, chunk: Chunk):
    """Move an element to another chunk (its IFC group)."""
    m = project.model
    for rel in list(getattr(el, "HasAssignments", []) or []):
        if rel.is_a("IfcRelAssignsToGroup") and cached_pset(rel.RelatingGroup, "Ridge_Chunk"):
            ifcopenshell.api.run("group.unassign_group", m, products=[el], group=rel.RelatingGroup)
    project.assign_chunk(el, chunk)


def block_mesh(polygon, height: float):
    """A prism (verts, triangles) over a plan outline (local coordinates around its own origin):
    the placeholder shape for entourage drawn in QGIS, swapped for a real model in Blender."""
    import shapely

    from .tin import _cdt

    poly = shapely.make_valid(polygon)
    poly = max(shapely.get_parts(poly), key=lambda g: g.area) if poly.geom_type != "Polygon" else poly
    poly = shapely.orient_polygons(poly) if hasattr(shapely, "orient_polygons") else poly.buffer(0)
    rings = [np.asarray(poly.exterior.coords)[:-1, :2]] + [np.asarray(r.coords)[:-1, :2] for r in poly.interiors]
    xy = np.vstack(rings)
    edges, n = [], 0
    for r in rings:
        k = len(r)
        edges.append(np.column_stack([np.arange(k) + n, (np.arange(k) + 1) % k + n]))
        n += k
    pts, tris = _cdt(xy, np.vstack(edges))
    cent = pts[tris].mean(axis=1)
    tris = tris[shapely.contains_xy(poly, cent[:, 0], cent[:, 1])]
    m = len(pts)
    verts = np.vstack([np.column_stack([pts, np.zeros(m)]), np.column_stack([pts, np.full(m, float(height))])])
    faces = [tris[:, ::-1], tris + m]  # bottom (facing down), top
    for e in np.vstack(edges):  # sides
        a, b = int(e[0]), int(e[1])
        faces.append(np.array([[a, b, b + m], [a, b + m, a + m]]))
    return verts, np.vstack(faces).astype(np.int64)


def add_block(
    project,
    chunk: Chunk,
    name: str,
    polygon_local,
    height: float,
    grade=None,
    sid: str = states.BASE,
    kind: str | None = None,
):
    """A placeholder block over a plan outline (local coordinates), standing on the ground
    (its lowest corner on the terrain when grade is given). Marked Placeholder so Blender can
    offer to swap it for a model; it follows the ground like other entourage."""
    import shapely

    c = polygon_local.centroid
    z0 = 0.0
    if grade is not None:
        ring = np.asarray(shapely.get_coordinates(polygon_local))[:, :2]
        zz = grade.sample(np.vstack([ring, [[c.x, c.y]]]))
        z0 = float(np.nanmin(zz)) if np.isfinite(zz).any() else 0.0
    local = shapely.transform(polygon_local, lambda q: q - [c.x, c.y])
    verts, tris = block_mesh(local, height)
    m = np.eye(4)
    m[:3, 3] = (c.x, c.y, z0)
    el = add_mesh_element(project, chunk, name, verts, tris, m, sid, kind=kind)
    project.set_pset(el, PSET, {"Placeholder": True, "FollowGround": chunk == Chunk.ENTOURAGE})
    return el


def plan_rotation(old, new) -> float:
    """The rotation (radians, counter-clockwise) that turns outline old into outline new about
    their centers: QGIS's Rotate tool keeps the vertices in order, so the turn of each vertex
    about the center is averaged. None when the outline was reshaped, not just turned."""
    a = np.asarray(old, float)
    b = np.asarray(new, float)
    if a.shape != b.shape or len(a) < 3:
        return None
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    va, vb = a - ca, b - cb
    if not np.allclose(
        np.linalg.norm(va, axis=1), np.linalg.norm(vb, axis=1), atol=1e-3 * max(1.0, np.abs(va).max())
    ):
        return None
    ang = np.arctan2(va[:, 0] * vb[:, 1] - va[:, 1] * vb[:, 0], (va * vb).sum(axis=1))
    w = np.linalg.norm(va, axis=1)
    return float(np.arctan2((np.sin(ang) * w).sum(), (np.cos(ang) * w).sum()))


def upgrade_types(project) -> int:
    """Format 1 -> 2: give every mesh element a kind (guessed from its name), the IFC class
    that goes with it, and a type holding its geometry. Returns how many were converted."""
    n = 0
    for el in mesh_elements(project):
        t = ifcopenshell.util.element.get_type(el)
        if t is not None and cached_pset(t, PSET_TYPE):
            continue
        set_kind(project, el, guess_kind(label_of(el)))
        n += 1
    return n


@kinds.register
class MeshObject(kinds.ElementKind):
    """A hardscape or entourage object."""

    key = KIND
    label = "Object"
    ifc_class = "IfcElement"
    pset = PSET
