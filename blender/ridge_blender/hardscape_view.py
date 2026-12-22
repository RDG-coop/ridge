"""Hardscape in Blender (0.12, Fen 261123): each hardscape's layers as solids in the Hardscape
collection, each layer with its material's textures at true scale (a paver is 4" × 8" whatever the
patio's size, mapped by world position so neighboring pieces line up). The terrain is cut out
exactly under every hardscape (display.HS_CUT), so the paving never sits on (and flickers
against) the ground, flush or not.

Display only: what a hardscape is lives in the IFC (its settings and IFC material layers); its
solids are worked out from them and the finished grade each time the view is built."""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from .ridge_core import log as ridge_log

KIND = "ridge_kind"
GUID = "ridge_guid"
HS = "hardscape"


def footprint_cut(session):
    """(union of every shown hardscape's outline (local) or None, a key that changes with them):
    the terrain is cut out exactly under it (only where Cut the terrain is on, or under every one?
    under every one: nothing should sit on the ground and flicker)."""
    import shapely

    from . import switches
    from .ridge_core import hardscape
    from .ridge_core.sampling import GradeSampler

    p, sid = session.project, session.sid
    if not switches.is_on("hardscape"):
        # Hardscape switched off is off altogether (0.36, Fen 261208: "a hard kill switch ... anywhere
        # hardscape is cutting into terrain"): the terrain is drawn whole, nothing of the ground's solid
        # showing through where the paving was
        return None, ""
    els = hardscape.elements(p, sid) if p is not None else []
    if not els:
        return None, ""
    grade = GradeSampler(p, sid)
    # a hidden one leaves the terrain whole under it (Fen 261125: hidden, it left a hole)
    polys = [g for el, g in hardscape.footprints(p, sid, grade) if not session.item_hidden("hardscape", el.GlobalId)]
    if not polys:
        return None, ""
    cut = shapely.union_all(polys)
    h = hashlib.sha1(shapely.to_wkb(shapely.set_precision(cut, 1e-3)))
    tops = _tops(session, els, grade)
    if tops is not None:
        h.update(np.round(tops.tv, 3).tobytes())
    TOPS[0] = tops
    return cut, h.hexdigest()[:10]


TOPS = [None]  # (0.62.0) the shown hardscape's tops (MeshHeights) from the last footprint_cut: what the ground's
# edge along it may reach


def _tops(session, els, grade):
    """The shown hardscape's top faces as heights (background.MeshHeights), or None: the paving's own top, which the
    terrain's edge along it never rises above (0.62.0)."""
    from .ridge_core import hardscape
    from .ridge_core.background import MeshHeights

    vs, ts, n = [], [], 0
    for el in els:
        if session.item_hidden("hardscape", el.GlobalId):
            continue
        try:
            sol = hardscape.solids(session.project, el, session.sid, grade)
        except Exception as e:  # (said; that one's edge is not held down)
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, f"{el.Name}'s top, for the terrain's edge along it")
            continue
        if not sol:
            continue
        v, f = np.asarray(sol[0].verts, float), np.asarray(sol[0].tris, np.int64)
        tv = v[f]
        up = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])[:, 2] > 1e-12
        vs.append(v)
        ts.append(f[up] + n)
        n += len(v)
    if not vs:
        return None
    return MeshHeights(np.vstack(vs), np.vstack(ts))


def cut_mesh(pts, tris, cut, extra=None):
    """A terrain mesh (local points, triangles) with the hardscape's outline cut out exactly;
    extra: a value per point (cut and fill depth) carried to the new points. (pts, tris, extra)"""
    import shapely

    from .ridge_core.background import MeshHeights, around

    if cut is None or not len(tris):
        return pts, tris, extra
    box = shapely.box(*np.min(pts[:, :2], axis=0), *np.max(pts[:, :2], axis=0))
    if not box.intersects(cut):
        return pts, tris, extra
    pts = np.asarray(pts, float)
    ground = _Outside(pts, cut, TOPS[0], tris)
    v, t = around(pts, np.asarray(tris, np.int64), cut.intersection(box.buffer(1.0)), 0.5, ground)
    if extra is not None:
        src = np.column_stack([np.asarray(pts, float)[:, :2], np.asarray(extra, float)])
        e = MeshHeights(src, tris)(v[:, :2])
        extra = np.where(np.isfinite(e), e, 0.0)
    return v, t, extra


class _Outside:
    """The ground's height just outside the hardscape, for the terrain's edge along it (0.61.0, Fen 261214: "when
    the sections cut, the lines dont hug the actual features properly, see how the section cut from the pickleball
    court goes out at a strange angle": the ground is dug down to the paving's bottom under it, and the terrain's
    triangles ramp from the ground outside to that bottom across the edge, so the cut edge read the ramp halfway
    down, a slope to the paving's bottom corner): the height of the terrain's nearest own point outside it, so the
    edge meets the paving's side at the ground and goes straight down it."""

    spacing = 0.0  # (background.clip_mesh: no extra points along the edge)

    def __init__(self, pts, cut, tops=None, tris=None):
        import shapely

        from .ridge_core.background import MeshHeights

        self.tops = tops  # (0.62.0) never above the paving's own top
        # 0.85.0 (Fen 261217: "when the hardscape is turned off, we dont get those missing triangles at the
        # hardscape/terrain interaction"): the ground's own surface, where the edge is. The nearest own point
        # outside (0.61, when the ground was dug down under the paving; it has not been since 0.80, its edges break
        # lines at the ground's own heights) is far off in a mesh of few points, up or down the slope: on Site A one
        # edge point in twelve stood more than 0.1 ft off the ground, up to 1 ft, the dark notches along the paving.
        self.own = MeshHeights(np.asarray(pts, float), np.asarray(tris, np.int64)) if tris is not None else None
        out = ~shapely.contains_xy(cut, pts[:, 0], pts[:, 1])
        self.z = pts[out, 2]
        self.tree = shapely.STRtree(shapely.points(pts[out, :2])) if out.any() else None

    def __call__(self, xy):
        import shapely

        xy = np.asarray(xy, float).reshape(-1, 2)
        if not len(xy) or (self.tree is None and self.own is None):
            return np.full(len(xy), np.nan)
        z = self.z[self.tree.nearest(shapely.points(xy))] if self.tree is not None else np.full(len(xy), np.nan)
        if self.own is not None:
            own = np.asarray(self.own(xy), float)
            z = np.where(
                np.isfinite(own), own, z
            )  # (off the mesh, a hair past its edge: the nearest point, as before)
        if self.tops is not None:
            # 0.62.0 (Fen 261214: "we have some weird grading residue showing up"): beside a wall the nearest point
            # outside can be on its high side, and the edge stood up to 0.55 ft above the court's top. Never above
            # the paving's top there (a hair under it, so the paving shows)
            top = np.asarray(self.tops(xy), float)
            z = np.where(np.isfinite(top), np.minimum(z, top - 0.01), z)
        return z


def forget_materials(session=None) -> None:
    """The hardscape's materials as their looks are now (0.44: a material's look changed): each made again in place,
    so everything that wears it follows."""
    for mat in [m for m in bpy.data.materials if m.name.startswith("Ridge hardscape: ")]:
        _material(mat.name.removeprefix("Ridge hardscape: "), session)


def _material(name, session=None):
    """A material for a layer, its texture at true scale (world position: Blender units are the project's, so a
    pattern's size is in feet). 0.44 (Fen 261210): its look as the project has it (Lib › Materials): its color, its
    pattern or a picture, its scale; made again when that changes."""
    from .ridge_core import materials

    project = getattr(session, "project", None)
    info = materials.look(project, name)
    pic = materials.picture_path(project, info) if info["pattern"] == "picture" else None
    look_key = repr((sorted((k, v) for k, v in info.items() if k != "own"), str(pic or "")))
    mname = f"Ridge hardscape: {name}"
    mat = bpy.data.materials.get(mname)
    if mat is not None and mat.get("ridge_look") == look_key:
        return mat
    r, g, b = info["rgb"]
    if mat is None:
        mat = bpy.data.materials.new(mname)
    mat["ridge_look"] = look_key
    mat.diffuse_color = (r, g, b, 1.0)  # what Solid view draws
    try:
        mat.use_nodes = True
        nt = mat.node_tree
        for n in [n for n in nt.nodes if n.type not in ("BSDF_PRINCIPLED", "OUTPUT_MATERIAL")]:
            nt.nodes.remove(n)
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        coord = nt.nodes.new("ShaderNodeTexCoord")
        ft = 0.3048 / project.length_unit.metres if project is not None else 1.0  # (project units in a foot)
        size = max(float(info.get("size") or 0.5), 1e-3) * ft * float(getattr(session, "scale", 1.0) or 1.0)
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (1.0 / size, 1.0 / size, 1.0 / size)
        nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
        pattern = info.get("pattern")
        if pattern == "picture" and pic is not None:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(pic), check_existing=True)
            tex.extension = "REPEAT"
            nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        elif pattern in ("brick", "boards"):
            tex = nt.nodes.new("ShaderNodeTexBrick")
            tex.inputs["Color1"].default_value = (r, g, b, 1)
            tex.inputs["Color2"].default_value = (r * 0.85, g * 0.85, b * 0.85, 1)
            tex.inputs["Mortar"].default_value = (r * 0.6, g * 0.6, b * 0.6, 1)
            tex.inputs["Scale"].default_value = 1.0
            tex.inputs["Mortar Size"].default_value = 0.02
            if pattern == "boards":
                tex.inputs["Brick Width"].default_value = 8.0
                tex.inputs["Row Height"].default_value = 1.0
            else:
                tex.inputs["Brick Width"].default_value = 1.0
                tex.inputs["Row Height"].default_value = 0.5
            nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        else:  # (a picture not found on this computer: its color, speckled; said in its options)
            tex = nt.nodes.new("ShaderNodeTexVoronoi" if pattern == "voronoi" else "ShaderNodeTexNoise")
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.color_ramp.elements[0].color = (r * 0.75, g * 0.75, b * 0.75, 1)
            ramp.color_ramp.elements[1].color = (min(r * 1.15, 1), min(g * 1.15, 1), min(b * 1.15, 1), 1)
            nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
            out = tex.outputs.get("Fac") or tex.outputs.get("Distance")
            nt.links.new(out, ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.85
    except Exception as e:  # the viewport colour is there anyway
        ridge_log.caught(e, f"hardscape material {name}")
    return mat


def build(session, col):
    """The hardscape solids of the active state in col (made or updated in place). Returns the
    names of the objects kept, and [(element, problem)] for any that can't be worked out."""
    sc = session.scale
    oh = session.project.origin[2]
    ok, bad = session.hardscape.hardscape_solids()
    keep = set()
    for el, solids in ok:
        for k, s in enumerate(solids):
            name = f"{el.Name} · {k + 1} {s.material}"
            polys = _polygons(s)  # (0.78.0: each flat part one n-gon)
            key = hashlib.sha1(
                np.round(s.verts, 4).tobytes() + s.tris.tobytes() + repr([len(p) for p in polys]).encode()
            ).hexdigest()[:12]
            obj = next((o for o in col.objects if o.get(GUID) == el.GlobalId and o.get("ridge_layer") == k), None)
            if obj is None or obj.get("ridge_view_key") != key:
                me = bpy.data.meshes.new(name)
                v = (s.verts + (0.0, 0.0, oh)) * sc
                me.vertices.add(len(v))
                me.vertices.foreach_set("co", v.astype(np.float32).ravel())
                sizes = np.array([len(p) for p in polys], np.int32)
                me.loops.add(int(sizes.sum()))
                me.loops.foreach_set("vertex_index", np.concatenate(polys).astype(np.int32))
                me.polygons.add(len(polys))
                me.polygons.foreach_set("loop_start", (np.cumsum(sizes) - sizes).astype(np.int32))
                me.update()
                me.shade_flat()  # (0.38: nothing smooth)
                me.materials.append(_material(s.material, session))
                if obj is None:
                    obj = bpy.data.objects.new(name, me)
                    col.objects.link(obj)
                else:
                    old = obj.data
                    obj.data = me
                    if old.users == 0:
                        bpy.data.meshes.remove(old)
                obj["ridge_view_key"] = key
            obj.name = name
            obj[KIND], obj[GUID], obj["ridge_layer"] = HS, el.GlobalId, k
            keep.add(obj.name)
    for o in list(col.objects):
        if o.get(KIND) == HS and o.name not in keep:
            me = o.data
            bpy.data.objects.remove(o)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)
    return keep, bad


def _polygons(sol) -> list:
    """A solid's faces as Blender polygons (vertex index lists): its flat faces as n-gons (0.78.0), a face with a hole
    as its triangles (a Blender polygon has none); without flat faces, its triangles."""
    tris = np.asarray(sol.tris, np.int64)
    if sol.faces is None:
        return list(tris)
    out = []
    for f in sol.faces:
        if f.holes:
            out += list(tris[f.tris])
        else:
            out.append(np.asarray(f.outer, np.int64))
    return out


def shown(guid) -> bool | None:
    objs = [o for o in bpy.data.objects if o.get(KIND) == HS and o.get(GUID) == guid]
    return any(not o.hide_get() for o in objs) if objs else None


def set_shown(guid, on: bool):
    for o in bpy.data.objects:
        if o.get(KIND) == HS and o.get(GUID) == guid:
            o.hide_set(not on)
