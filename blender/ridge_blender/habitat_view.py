"""The habitat pattern in Blender as very translucent volumes (0.47, Fen 261210: "in 3D, maybe very translucent
volumes that are overlaid the different buffers and areas"; 21:05: "above the canopy a distance, maybe fading out"):
each woodland patch to 30 ft over the canopy height, its interior a denser green inside it, each vernal pool's
envelope and its critical habitat in blues; each edge a thin curtain on the woodland's outline coloured by what it
faces, each corridor a band by what it crosses; all on the ground, fading out upward. In the "Habitat pattern"
folder of Planting (its eye turns them all off).

Display only: worked out from the habitat view each time it is worked out; never edited here."""

from __future__ import annotations

import bpy
import numpy as np

KIND = "ridge_kind"
HABITAT = "habitat_volume"
FOLDER = ("habitat", "Habitat pattern")

# kind: (name, RGBA): pale and see-through; the interior and the envelope a little stronger
# (Fen 261210 21:05: above the canopy and "fading out": each at this alpha at its foot, clear at its top)
LOOKS = {
    "woodland": ("Ridge Habitat Woodland", (0.30, 0.62, 0.30, 0.30)),
    "interior": ("Ridge Habitat Interior", (0.06, 0.34, 0.12, 0.28)),
    "pool": ("Ridge Habitat Pool", (0.12, 0.36, 0.80, 0.55)),
    "envelope": ("Ridge Habitat Pool Envelope", (0.20, 0.48, 0.88, 0.30)),
    "critical": ("Ridge Habitat Critical Habitat", (0.40, 0.64, 0.92, 0.14)),
    "edge_hard": ("Ridge Habitat Edge Hard", (0.72, 0.28, 0.14, 0.70)),
    "edge_soft": ("Ridge Habitat Edge Soft", (0.60, 0.74, 0.22, 0.60)),
    "edge_open": ("Ridge Habitat Edge Open", (0.86, 0.74, 0.42, 0.50)),
    "corridor_strip": ("Ridge Habitat Corridor Strip", (0.06, 0.40, 0.20, 0.45)),
    "corridor_line": ("Ridge Habitat Corridor Line", (0.22, 0.58, 0.30, 0.42)),
    "corridor_stepping": ("Ridge Habitat Corridor Stepping", (0.55, 0.76, 0.40, 0.40)),
    "corridor_open": ("Ridge Habitat Corridor Open", (0.86, 0.74, 0.42, 0.40)),
    "corridor_broken": ("Ridge Habitat Corridor Broken", (0.80, 0.20, 0.20, 0.40)),
}
NAMES = {"woodland": "woodland", "interior": "interior", "pool": "pool", "envelope": "envelope 0-100 ft",
         "critical": "critical habitat 100-750 ft", "edge_hard": "edge hard", "edge_soft": "edge soft",
         "edge_open": "edge open", "corridor_strip": "strip corridor", "corridor_line": "line corridor",
         "corridor_stepping": "corridor stepping stones",
         "corridor_open": "corridor open gap", "corridor_broken": "corridor broken"}  # fmt: skip
FADE = "ridge_fade"  # each vertex's share of the look: 1 at the ground, 0 at the top


def _faded(name, rgba):
    """A see-through material whose alpha is rgba's times the mesh's FADE attribute (so it fades upward); its
    viewport colour rgba (Solid view shows it flat)."""
    from .display import _translucent

    mat = _translucent(name, rgba)
    nt = mat.node_tree
    if nt is None or nt.nodes.get("Ridge fade") is not None:
        return mat
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None or "Alpha" not in bsdf.inputs:
        return mat
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.name = "Ridge fade"
    attr.attribute_name = FADE
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = rgba[3]
    nt.links.new(attr.outputs["Fac"], mul.inputs[0])
    nt.links.new(mul.outputs[0], bsdf.inputs["Alpha"])
    if "Emission Color" in bsdf.inputs:  # (a little of its own light, so it reads in shade too)
        bsdf.inputs["Emission Color"].default_value = rgba
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = 0.3
    mat.use_backface_culling = False
    return mat


def objects() -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == HABITAT]


def clear() -> None:
    for o in objects():
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)


def build(session, hv) -> list:
    """The volumes of the habitat view hv (None: none) in the folder; the old ones gone. Returns the objects."""
    from . import view
    from .ridge_core import habitat
    from .ridge_core.sampling import GradeSampler

    clear()
    if not hv:
        return []
    parent = view.collection("group:planting")
    if parent is None:
        return []
    col = view.sub_collection(*FOLDER, parent)
    p = session.project
    sc, oh = session.scale, p.origin[2]
    g = GradeSampler(p, session.sid)

    def g_z(verts):
        z = np.asarray(g.sample(np.asarray(verts, float)[:, :2]), float)
        return np.where(np.isfinite(z), z, np.nanmin(np.asarray(verts, float)[:, 2]))

    made = []
    for v in habitat.volumes(p, hv, g.sample):
        name, rgba = LOOKS[v.kind]
        me = bpy.data.meshes.new(f"{v.ident} {NAMES[v.kind]}")
        verts = (np.asarray(v.verts, float) + (0.0, 0.0, oh)) * sc
        tris = np.asarray(v.tris, np.int32)
        me.vertices.add(len(verts))
        me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
        n = len(tris)
        me.loops.add(n * 3)
        me.loops.foreach_set("vertex_index", tris.ravel())
        me.polygons.add(n)
        me.polygons.foreach_set("loop_start", np.arange(0, n * 3, 3, dtype=np.int32))
        me.update()
        at = me.attributes.new(FADE, "FLOAT", "POINT")
        top = float(np.max(v.verts[:, 2] - g_z(v.verts))) if len(v.verts) else 0.0
        at.data.foreach_set("value", habitat.fade(v.verts, g.sample, top).astype(np.float32))
        me.materials.append(_faded(name, rgba))
        obj = bpy.data.objects.new(me.name, me)
        obj[KIND] = HABITAT
        obj["ridge_habitat_kind"] = v.kind
        obj.hide_select = True  # (display only: a click goes through to the plants and the ground)
        view.link_only_to(obj, col)
        made.append(obj)
    return made
