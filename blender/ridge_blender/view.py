"""The Ridge tree in Blender's outliner: "the collection is the category".

    Ridge: <project> [<phase>: <state>]   everything here is stored in the IFC
      Context                  draped GIS outlines (authored in QGIS)
      Planting                 plants (instances, one mesh per species)
      Hardscape + Structures   mesh elements you add (IfcBuildingElementProxy)
      Entourage + Objects      mesh elements you add (IfcFurnishingElement)
      Point Clouds             point clouds (laser scans, lidar), by date
      Terrain + Grading        terrain, starting terrain, contours, cut and fill, TINs, Areas, Linears

The names come from ridge_core.naming, the same table as the QGIS Layers panel and the
panel. Collections are found by a hidden role tag (ridge_role), never by name, and objects
are matched to IFC elements by a hidden ID (ridge_guid). Refreshing the view updates existing
objects in place (location, mesh) so materials and modifiers you add in Blender survive.
"""

from __future__ import annotations

import bpy
import numpy as np

from .ridge_core.naming import Names
from .ridge_core.project import Chunk

KIND, GUID, SPECIES, HASH = "ridge_kind", "ridge_guid", "ridge_species", "ridge_mesh_hash"
# The kinds of object that are an element of the IFC, there to be moved, reshaped, copied and deleted
# (0.50). Every other kind is something Ridge drew from the IFC: never read as an edit, never written.
# A new kind of drawn thing needs nothing here; a new kind of element is added here and to edits._diff.
ELEMENT_KINDS = ("plant", "object")
ROLE = "ridge_role"
GROUPS = {  # group role -> (chunk the IFC uses, what may be authored there)
    "group:terrain": (Chunk.TERRAIN, "derived"),
    "group:planting": (Chunk.PLANTING, "plants"),
    "group:hardscape": (Chunk.HARDSCAPE, "meshes"),
    "group:entourage": (Chunk.ENTOURAGE, "meshes"),
    "group:context": (Chunk.MAIN, "derived"),
    "group:surveys": (Chunk.TERRAIN, "derived"),
}
CHUNK_GROUP = {
    Chunk.TERRAIN: "group:terrain",
    Chunk.PLANTING: "group:planting",
    Chunk.HARDSCAPE: "group:hardscape",
    Chunk.ENTOURAGE: "group:entourage",
    Chunk.MAIN: "group:context",
}
# Collections inside Terrain + Grading (display only; toggled as a whole)
TERRAIN_PARTS = ("terrain:finished", "terrain:existing", "contours:finished", "contours:existing", "terrain:cutfill")
# Names used by earlier versions, adopted (tagged and renamed) when a file is opened
LEGACY = {
    "Ridge/Terrain + Grading": "group:terrain",
    "Ridge/Planting": "group:planting",
    "Ridge/Hardscape + Structures": "group:hardscape",
    "Ridge/Entourage + Objects": "group:entourage",
    "Ridge/Context": "group:context",
    "Ridge/Surveys": "group:surveys",
    "Ridge/Terrain: finished": "terrain:finished",
    "Ridge/Terrain: finished grade": "terrain:finished",
    "Ridge/Terrain: proposed": "terrain:finished",
    "Ridge/Terrain: starting": "terrain:existing",
    "Ridge/Terrain: existing": "terrain:existing",
    "Ridge/Contours: finished": "contours:finished",
    "Ridge/Contours: proposed": "contours:finished",
    "Ridge/Contours: starting": "contours:existing",
    "Ridge/Contours: existing": "contours:existing",
    "Ridge/Cut and fill": "terrain:cutfill",
}


def display_name(role: str) -> str:
    return Names.group(role) if role.startswith("group:") else Names.layer(role)


def collection(role: str):
    """The Ridge collection with this role, or None."""
    for col in bpy.data.collections:
        if col.get(ROLE) == role:
            return col
    return None


# 0.105.45 (Fen 261223, a section on, the .blend opened again: "It just reproduced tons of copies of the building all
# over ... it seems to be doing something almost the same as when the trees were all stacked up ... make sure its
# fixed for all objects"). Blender works out an object's world matrix only while the object is shown: one switched
# off in the viewport (what a section's cut slices: its original; a row whose eye is off) comes back from a .blend
# opened again, and from Undo, with a world matrix of nothing at all (its place, turn and size are kept). Whatever
# read `matrix_world` of one then read it as standing on the project's origin: 51 buildings "moved" there, and
# moved at the next Refresh. The trees were read from their own settings in 0.105.35 (`edits.plant_where`); this is
# the same for every object.


def world_of(obj):
    """An object's world matrix from its own place, turn and size (and its parent's): what `matrix_world` is while
    the object is shown, and right when it is not. Nothing is written."""
    m = obj.matrix_basis
    if obj.parent is not None:
        return world_of(obj.parent) @ obj.matrix_parent_inverse @ m
    return m.copy()


def switched_off(obj) -> bool:
    """Whether Blender leaves an object's world matrix alone: switched off in the viewport, or in a collection
    that is."""
    return bool(obj.hide_viewport or any(c.hide_viewport for c in obj.users_collection))


def settle_switched_off() -> int:
    """Every object switched off in the viewport given the world matrix its place, turn and size say (see above):
    after a .blend is opened, after Undo and Redo, before edits are read and before a cut is made. Returns how many
    were wrong. Where Blender allows nothing to be written (while it draws), nothing is, and 0 is returned: what
    reads an edit there reads through `world_of`."""
    n = 0
    try:
        for o in bpy.data.objects:
            if not switched_off(o):
                continue
            want = world_of(o)
            have = o.matrix_world
            if any(abs(a - b) > 1e-6 * max(1.0, abs(a)) for ra, rb in zip(want, have, strict=True)
                   for a, b in zip(ra, rb, strict=True)):  # fmt: skip
                o.matrix_world = want
                n += 1
    except AttributeError:  # (Blender is drawing: nothing may be written)
        return 0
    if n:
        from .ridge_core import log as ridge_log

        ridge_log.note(f"{n} object(s) switched off in the view had no place worked out by Blender: put back from "
                       "their own settings")  # fmt: skip
    return n


def role_of(col) -> str | None:
    return col.get(ROLE) if col is not None else None


def follows_ground(obj) -> bool:
    """Whether moving this object puts it on the ground under its origin (its scale and turns kept). A plant always;
    an object as its Follow ground says; and (0.56.4, Fen 261213: "Entourage items dont seem to hug the surface. The
    goal is for their origin point at their base to stay on the ground") an object with no word either way, if it
    is Ridge's or in Entourage + Objects (or under it): until then only one drawn from the IFC or applied by Refresh
    carried the word, so a car or a person just put in Entourage stayed where it was dropped (on Site A three
    of five, one of them 0.7 ft under the ground)."""
    if obj is None:
        return False
    kind = obj.get(KIND)
    if kind == "plant":
        return True
    said = obj.get("ridge_follow_ground")
    if said is not None:
        return bool(said)
    if kind == "object":
        return True
    entourage = collection("group:entourage")
    if entourage is None or obj.type not in ("MESH", "EMPTY"):
        return False
    under = {entourage.name, *(c.name for c in entourage.children_recursive)}
    return any(c.name in under for c in obj.users_collection)


def entourage(obj) -> bool:
    """Whether obj is an entourage item or an object (0.58.0: what Show labels names): Ridge's, or put in
    Entourage + Objects (or under it)."""
    if obj.get(KIND) == "object":
        return True
    col = collection("group:entourage")
    if col is None or obj.get(KIND) is not None or obj.type not in ("MESH", "EMPTY"):
        return False
    under = {col.name, *(c.name for c in col.children_recursive)}
    return any(c.name in under for c in obj.users_collection)


def entourage_labels(on: bool) -> int:
    """Show labels (0.58.0, Fen 261213: "Above the list under Entourage, there should be a check box toggle defaulting
    off called 'Show labels'"): each entourage item's and object's name drawn in the view, or none. Only what
    differs is touched. Returns how many changed."""
    n = 0
    for obj in bpy.data.objects:
        if entourage(obj) and obj.show_name != on:
            obj.show_name = on
            n += 1
    return n


def _adopt_legacy():
    for name, role in LEGACY.items():
        old = bpy.data.collections.get(name)
        if old is not None and old.get(ROLE) is None and collection(role) is None:
            old[ROLE] = role
            old.name = display_name(role)


def _child(role, parent):
    col = collection(role)
    if col is None:
        col = bpy.data.collections.new(display_name(role))
        col[ROLE] = role
    elif col.name != display_name(role) and not col.name.startswith(display_name(role) + "."):
        col.name = display_name(role)
    if col.name not in [c.name for c in parent.children]:
        parent.children.link(col)
    return col


def ensure_tree(project, phase: str | None = None, state: str | None = None):
    """Create (or find) the Ridge collection tree. Returns {role: collection} ("root" too)."""
    _adopt_legacy()
    scene_root = bpy.context.scene.collection
    root = find_root()
    if root is None:
        root = bpy.data.collections.get(f"Ridge/{project.ifc_project.Name}")  # before 0.6.7
        if root is None:
            root = bpy.data.collections.new(Names.root(project.ifc_project.Name))
        root["ridge_root"] = True
    want = Names.root(project.ifc_project.Name, phase, state)
    if root.name != want:
        root.name = want
    if root.name not in [c.name for c in scene_root.children]:
        scene_root.children.link(root)
    root.color_tag = "COLOR_04"  # green: stored in the IFC
    out = {"root": root}
    for role in Names.group_roles():
        col = _child(role, root)
        col.color_tag = "COLOR_04"
        out[role] = col
    for role in TERRAIN_PARTS:
        out[role] = _child(role, out["group:terrain"])
    return out


def contour_class_collections(contours_role: str, unit: str = "'") -> dict:
    """The two collections of contours inside a contours collection (0.31, Fen 261205): "Major contours" and
    "Minor contours" (until 0.31, RDG's 1', 2', 5', 10', 50' classes, which are taken away with their lines):
    {"major": collection, "minor": collection}. Each is shown as its row in Terrain says."""
    from .ridge_core.contours import ROWS

    parent = collection(contours_role)
    if parent is not None:  # (the old classes, from a file made before 0.31)
        for child in list(parent.children):
            role = str(child.get(ROLE) or "")
            if role.startswith(contours_role + ":") and role.rsplit(":", 1)[-1] not in ROWS:
                for o in list(child.objects):
                    me = o.data
                    bpy.data.objects.remove(o, do_unlink=True)
                    if me is not None and me.users == 0:
                        bpy.data.meshes.remove(me)
                bpy.data.collections.remove(child)
    out = {}
    ending = Names.ENDING if contours_role == "contours:finished" else Names.STARTING
    for row in ROWS:
        role = f"{contours_role}:{row}"
        col = collection(role)
        name = f"{row.capitalize()} contours, {ending}"
        new = col is None
        if new:
            col = bpy.data.collections.new(name)
            col[ROLE] = role
        elif col.name != name:
            col.name = name
        linked = False
        if parent is not None and col.name not in [x.name for x in parent.children]:
            parent.children.link(col)
            linked = True
        if new or linked:  # (a collection linked under a hidden one starts hidden: shown as its row says)
            set_collection_visible(role, bool(getattr(bpy.context.scene, f"ridge_contours_{row}", True)))
        out[row] = col
    return out


def set_collection_visible(role, visible: bool):
    """Show or hide a Ridge collection (by role) in the active view layer."""
    col = collection(role)
    if col is None:
        return

    def find(lc):
        if lc.collection == col:
            return lc
        for child in lc.children:
            r = find(child)
            if r is not None:
                return r
        return None

    lc = find(bpy.context.view_layer.layer_collection)
    if lc is not None:
        lc.hide_viewport = not visible
    col.hide_render = not visible


def find_root():
    """The Ridge root collection, or None."""
    for col in bpy.data.collections:
        if col.get("ridge_root"):
            return col
    return None


def tree_objects():
    """[(object, group role)] for every object under the Ridge root ("root": dropped there)."""
    root = find_root()
    out = []
    if root is None:
        return out
    for col in root.children:
        for obj in col.all_objects:
            out.append((obj, role_of(col)))
    for obj in root.objects:  # dropped directly into the root
        out.append((obj, "root"))
    return out


def chunk_of_collection(role):
    """(chunk, what may be authored there) for a Ridge group role."""
    return GROUPS.get(role, (None, None))


def remove_tree():
    """Delete the Ridge tree and its data."""
    root = find_root()
    if root is None:
        return

    def descendants(col):
        out = []
        for c in col.children:
            out += descendants(c) + [c]
        return out

    nested = [c for c in descendants(root) if c not in list(root.children)]  # deepest first
    for col in nested + list(root.children) + [root]:
        for obj in list(col.objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and getattr(data, "users", 1) == 0:
                coll = {
                    bpy.types.Mesh: bpy.data.meshes,
                    bpy.types.Curve: bpy.data.curves,
                    bpy.types.PointCloud: bpy.data.pointclouds,
                }.get(type(data).__mro__[0])
                for base, c in (
                    (bpy.types.Mesh, bpy.data.meshes),
                    (bpy.types.Curve, bpy.data.curves),
                    (bpy.types.PointCloud, bpy.data.pointclouds),
                ):
                    if isinstance(data, base):
                        coll = c
                if coll is not None:
                    try:
                        coll.remove(data)
                    except (ReferenceError, RuntimeError, TypeError):
                        pass
    for col in nested + list(root.children):
        bpy.data.collections.remove(col)
    bpy.data.collections.remove(root)
    for col in [c for c in bpy.data.collections if c.get(ROLE) and not c.users]:  # orphans
        bpy.data.collections.remove(col)


def objects_by_guid():
    """{guid: object} for objects in the Ridge tree."""
    out = {}
    for obj, _col in tree_objects():
        g = obj.get(GUID)
        if g:
            out.setdefault(g, obj)
    return out


SUB = "sub:"  # a folder inside a group (one per plant: Fen 261130), role "sub:<what>"


def sub_collection(key: str, name: str, parent):
    """The folder with role "sub:<key>" inside parent, named name (made, renamed, linked there)."""
    col = collection(SUB + key)
    if col is None:
        col = bpy.data.collections.new(name)
        col[ROLE] = SUB + key
    elif col.name != name and not col.name.startswith(name + "."):
        col.name = name
    if col.name not in [c.name for c in parent.children]:
        parent.children.link(col)
    return col


def drop_empty_subs(parent):
    """Folders left empty inside parent go."""
    for c in list(parent.children):
        if str(c.get(ROLE) or "").startswith(SUB) and not c.all_objects:
            bpy.data.collections.remove(c)


def link_only_to(obj, col):
    """Ensure obj is in col (and not in other Ridge collections or folders)."""
    for c in list(obj.users_collection):
        if c != col and (role_of(c) in GROUPS or c.get("ridge_root") or str(role_of(c) or "").startswith(SUB)):
            c.objects.unlink(obj)
    if obj.name not in col.objects:
        col.objects.link(obj)


GEOMETRY_TYPES = {"MESH", "CURVE", "SURFACE", "META", "FONT"}


def has_geometry(obj) -> bool:
    """Objects Ridge can store as a mesh element: meshes, curves, text and the like (with
    their modifiers), and empties that place a collection (asset library rocks, trees ...)."""
    return obj.type in GEOMETRY_TYPES or (obj.type == "EMPTY" and obj.instance_collection is not None)


def mesh_from_blender(obj, scale):
    """(verts in element coords, project units; triangles) from an object's
    evaluated mesh, with the object's scale baked in (rotation and location
    go to the IFC placement). An empty placing a collection gives the meshes it places."""
    dg = bpy.context.evaluated_depsgraph_get()
    if obj.type == "EMPTY":
        return _instanced_mesh(obj, scale, dg)
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        n = len(me.vertices)
        co = np.empty(n * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(n, 3) * np.array(obj.scale)
        tris = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", tris)
        return co.astype(float) / scale, tris.reshape(-1, 3)
    finally:
        ev.to_mesh_clear()


def _instanced_mesh(obj, scale, dg):
    """The meshes a collection-instance empty places, in its own coordinates (scale baked in)."""
    import mathutils

    loc, rot, _sc = obj.matrix_world.decompose()
    to_local = (mathutils.Matrix.Translation(loc) @ rot.to_matrix().to_4x4()).inverted()
    verts, tris, n = [], [], 0
    for inst in dg.object_instances:
        if not inst.is_instance or inst.parent is None or inst.parent.original != obj:
            continue
        ob = inst.object
        if ob.type not in GEOMETRY_TYPES:
            continue
        me = ob.to_mesh()
        try:
            me.calc_loop_triangles()
            m = np.array(to_local @ inst.matrix_world)
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3).astype(float)
            co = (np.column_stack([co, np.ones(len(co))]) @ m.T)[:, :3]
            t = np.empty(len(me.loop_triangles) * 3, np.int32)
            me.loop_triangles.foreach_get("vertices", t)
            verts.append(co)
            tris.append(t.reshape(-1, 3) + n)
            n += len(co)
        finally:
            ob.to_mesh_clear()
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    return np.vstack(verts) / scale, np.vstack(tris)


def placement_from_blender(obj, scale, zoff=0.0):
    """4x4 placement in project units: rotation and location, no scale.
    zoff is the origin height (Blender Z is true elevation, the IFC is local)."""
    loc, rot, _ = obj.matrix_basis.decompose()
    m = np.array(rot.to_matrix().to_4x4())
    m[:3, 3] = np.array(loc) / scale - (0.0, 0.0, zoff)
    return m
