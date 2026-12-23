"""Photo-real textures in Blender (0.95.0, Fen 261218; ridge_core.textures): each a material of its maps (color,
roughness, normal, displacement) laid on in world coordinates at its real size, so tiles, paving and patches line up
with no UVs; the terrain's look by the season a mix of up to four, weighted for the season's day (`season`).

Used by the terrain (display.apply_terrain_material asks `terrain_material`), each hardscape's top layer and each
planting area's ground (`update`), and the snow (snow_view). A texture not yet in the library is downloaded the first
time it is used (`ensure`), said; one that can't be has the plain look, said."""

from __future__ import annotations

import bpy

from .ridge_core import log as ridge_log

PREFIX = "Ridge Texture "
TEX_V = 2  # (how Ridge's texture materials are made: one made by an older Ridge is made again; 2: box-mapped, 0.99.0)
SEASON_MAT = "Ridge Terrain by the season"
KIND = "ridge_kind"
PATCH = "texture_patch"
_FAILED: set = set()  # (keys that couldn't be downloaded this session: not asked again at every redraw)


def ensure(key: str):
    """The texture's maps, downloaded first when they aren't in the library; None when that fails (said once)."""
    from .ridge_core import textures

    m = textures.maps(key)
    if m is not None or key in _FAILED:
        return m
    try:
        return textures.fetch(key)
    except Exception as e:  # never silently, once
        _FAILED.add(key)
        ridge_log.caught(e, f"downloading the texture {key}")
        return None


def forget() -> None:
    _FAILED.clear()


def _size_bu(session, size_m: float) -> float:
    """A texture's real width in Blender units."""
    return size_m / session.project.length_unit.metres * session.scale


def _image(path, colour: bool):
    img = bpy.data.images.load(str(path), check_existing=True)
    if not colour:
        img.colorspace_settings.name = "Non-Color"
    return img


def _maps_nodes(nt, m, size_bu, y=0, vary=False):
    """Image nodes for one texture, mapped by world position at its size: {map: its output socket}.

    vary (0.96.0, Fen 261219: "the material tiling repeats and looks artificial ... anything to break up tiling?"):
    the ground cut into two layers of patches about one and a half repeats across (Voronoi cells, the second layer
    offset from the first), each patch reading the texture shifted and turned at random; each map read once per
    layer, the two weighed by how far each point is from its own patch's edge, so no seam shows and no grid of
    repeats either. The height map is read once (a bump: the eye doesn't see it repeat)."""
    n, lk = nt.nodes, nt.links.new
    geo = n.new("ShaderNodeNewGeometry")
    geo.location = (-2000, y)
    sc = n.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs["Scale"].default_value = 1.0 / max(size_bu, 1e-6)
    sc.location = (-1800, y)
    lk(geo.outputs["Position"], sc.inputs[0])
    plain = sc.outputs["Vector"]
    layers = []
    if vary:
        for i, offset in enumerate(((0.0, 0.0, 0.0), (17.37, 9.71, 0.0))):
            layers.append(_patch_layer(nt, plain, offset, y + 300 + 700 * i))
    out = {}
    for k, colour, dy in (("color", True, 0), ("roughness", False, -260), ("normal", False, -520),
                          ("displacement", False, -780)):  # fmt: skip
        if k not in m:
            continue
        img = _image(m[k], colour)
        reads = [plain] if not layers or k == "displacement" else [v for v, _e in layers]
        socks = []
        for j, vec in enumerate(reads):
            t = n.new("ShaderNodeTexImage")
            t.image = img
            # (0.99.0, Fen 261220: "on the side of snow and at the cuts, the texture is stretched vertically, when
            # it should ideally just be the same flat texture as the top"): laid on from all three sides, each face
            # taking the side it faces most, blended at the corners
            t.projection = "BOX"
            t.projection_blend = 0.2
            t.location = (-560, y + dy - 120 * j)
            lk(vec, t.inputs["Vector"])
            socks.append(t.outputs["Color"])
        out[k] = socks[0]
        if len(socks) == 2:
            mix = n.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.location = (-300, y + dy)
            lk(_layer_weight(nt, layers, y), mix.inputs["Factor"])
            lk(socks[0], mix.inputs["A"])
            lk(socks[1], mix.inputs["B"])
            out[k] = mix.outputs["Result"]
    return out


def _patch_layer(nt, plain, offset, y):
    """One layer of patches: (the texture's coordinates in it, each patch shifted and turned at random; how far a
    point is from its patch's edge)."""
    import math

    n, lk = nt.nodes, nt.links.new
    moved = n.new("ShaderNodeVectorMath")
    moved.operation = "ADD"
    moved.inputs[1].default_value = offset
    moved.location = (-1600, y)
    lk(plain, moved.inputs[0])
    cells = n.new("ShaderNodeTexVoronoi")
    cells.voronoi_dimensions = "2D"
    cells.inputs["Scale"].default_value = 0.65
    cells.location = (-1400, y)
    lk(moved.outputs["Vector"], cells.inputs["Vector"])
    edge = n.new("ShaderNodeTexVoronoi")
    edge.voronoi_dimensions = "2D"
    edge.feature = "DISTANCE_TO_EDGE"
    edge.inputs["Scale"].default_value = 0.65
    edge.location = (-1400, y - 300)
    lk(moved.outputs["Vector"], edge.inputs["Vector"])
    rgb = n.new("ShaderNodeSeparateColor")
    rgb.location = (-1200, y)
    lk(cells.outputs["Color"], rgb.inputs["Color"])
    angle = n.new("ShaderNodeMath")
    angle.operation = "MULTIPLY"
    angle.inputs[1].default_value = 2.0 * math.pi
    angle.location = (-1050, y + 50)
    lk(rgb.outputs["Blue"], angle.inputs[0])
    rot = n.new("ShaderNodeVectorRotate")
    rot.rotation_type = "Z_AXIS"
    rot.location = (-900, y)
    lk(plain, rot.inputs["Vector"])
    lk(angle.outputs["Value"], rot.inputs["Angle"])
    shift = n.new("ShaderNodeCombineXYZ")
    shift.location = (-1050, y - 150)
    lk(rgb.outputs["Red"], shift.inputs["X"])
    lk(rgb.outputs["Green"], shift.inputs["Y"])
    add = n.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    add.location = (-750, y)
    lk(rot.outputs["Vector"], add.inputs[0])
    lk(shift.outputs["Vector"], add.inputs[1])
    return add.outputs["Vector"], edge.outputs["Distance"]


def _layer_weight(nt, layers, y):
    """The second layer's share: its distance from its patch's edge over both layers' (each smoothed), so each
    layer fades out at its own seams. Made once per material."""
    n, lk = nt.nodes, nt.links.new
    have = n.get(f"layer weight {y}")
    if have is not None:
        return have.outputs["Value"]
    near = []
    for i, (_v, dist) in enumerate(layers):
        r = n.new("ShaderNodeMapRange")
        r.interpolation_type = "SMOOTHSTEP"
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 0.0, 0.25
        r.location = (-1200, y + 1600 + 200 * i)
        lk(dist, r.inputs["Value"])
        near.append(r.outputs["Result"])
    total = n.new("ShaderNodeMath")
    total.operation = "ADD"
    total.inputs[1].default_value = 1e-4
    total.location = (-1000, y + 1700)
    lk(near[0], total.inputs[0])
    both = n.new("ShaderNodeMath")
    both.operation = "ADD"
    both.location = (-900, y + 1800)
    lk(total.outputs["Value"], both.inputs[0])
    lk(near[1], both.inputs[1])
    share = n.new("ShaderNodeMath")
    share.operation = "DIVIDE"
    share.name = f"layer weight {y}"
    share.location = (-750, y + 1700)
    lk(near[1], share.inputs[0])
    lk(both.outputs["Value"], share.inputs[1])
    return share.outputs["Value"]


def _finish(nt, colour, rough, normal, height, size_bu):
    """Principled BSDF from the mixed maps; displacement as bump in Eevee, true displacement in Cycles."""
    n, lk = nt.nodes, nt.links.new
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 0)
    out = n.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    lk(colour, bsdf.inputs["Base Color"])
    if rough is not None:
        lk(rough, bsdf.inputs["Roughness"])
    if normal is not None:
        nm = n.new("ShaderNodeNormalMap")
        nm.location = (0, -300)
        lk(normal, nm.inputs["Color"])
        lk(nm.outputs["Normal"], bsdf.inputs["Normal"])
    lk(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if height is not None:
        d = n.new("ShaderNodeDisplacement")
        d.location = (200, -400)
        d.inputs["Scale"].default_value = 0.02 * size_bu
        lk(height, d.inputs["Height"])
        lk(d.outputs["Displacement"], out.inputs["Displacement"])
    return bsdf


def pictures_here(mat) -> bool:
    """Whether every picture a material of Ridge's reads is a file on this computer (0.105.37, Fen 261223: "the
    ridge textures should still work right?", of a .blend made on a colleague's computer): the .blend keeps each
    picture's whole path where it was made, in another person's library folder. A material whose pictures are not
    here is made again from this computer's copy of the texture (downloaded if it is not there yet)."""
    import os

    nt = getattr(mat, "node_tree", None)
    for node in nt.nodes if nt is not None else ():
        img = getattr(node, "image", None)
        if img is None or img.packed_file is not None or img.source != "FILE":
            continue
        if not os.path.isfile(bpy.path.abspath(img.filepath)):
            return False
    return True


def material(session, key: str):
    """One texture's material (made once per texture and size), or None when it isn't there."""
    m = ensure(key)
    if m is None:
        return None
    size = _size_bu(session, m["size_m"])
    vary = _vary(session)
    name = f"{PREFIX}{key}"
    mat = bpy.data.materials.get(name)
    if (mat is not None and abs(float(mat.get("ridge_size", 0.0)) - size) < 1e-6
            and bool(mat.get("ridge_vary", False)) == vary and mat.get("ridge_tex_v") == TEX_V
            and pictures_here(mat)):  # fmt: skip
        return mat
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    got = _maps_nodes(nt, m, size, vary=vary)
    _finish(nt, got["color"], got.get("roughness"), got.get("normal"), got.get("displacement"), size)
    mat["ridge_size"] = size
    mat["ridge_vary"] = vary
    mat["ridge_tex_v"] = TEX_V
    mat["ridge_texture"] = key
    return mat


def _vary(session) -> bool:
    from .ridge_core import textures

    return session.project is not None and textures.anti_tiling(session.project)


def _weights(session) -> dict:
    from .ridge_core import textures

    day = int(getattr(getattr(session, "timeline", None), "season_day", 172) or 172)
    return textures.season_weights(session.project, day)


def season(session):
    """The terrain's look by the season on the season's day (0.96.0): a material of the person's own when it's
    theirs (it switches on its day); else Ridge's textures of the day, mixed by their weights (two at most, at a
    change)."""
    from .ridge_core import textures

    w = _weights(session)
    own = [k for k in w if textures.is_material(k)]
    if own:
        return bpy.data.materials.get(textures.material_name(own[0]))  # (None when it's gone: Ridge's plain look)
    have = [(k, ensure(k)) for k in sorted(w)]
    have = [(k, m) for k, m in have if m is not None]
    if not have:
        return None
    vary = _vary(session)
    sig = repr([(k, round(m["size_m"], 3)) for k, m in have]) + f"{session.scale:.6f}{vary}v{TEX_V}"
    mat = bpy.data.materials.get(SEASON_MAT)
    if mat is None or mat.get("ridge_sig") != sig or not pictures_here(mat):
        if mat is None:
            mat = bpy.data.materials.new(SEASON_MAT)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        n, lk = nt.nodes, nt.links.new
        sets = [(k, _maps_nodes(nt, m, _size_bu(session, m["size_m"]), y=-1400 * i, vary=vary))
                for i, (k, m) in enumerate(have)]  # fmt: skip
        outs = {}
        for chan in ("color", "roughness", "normal", "displacement"):
            prev = None
            for k, socks in sets:
                if chan not in socks:
                    continue
                if prev is None:
                    prev = socks[chan]
                    continue
                mix = n.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.name = f"mix {chan} {k}"
                lk(prev, mix.inputs["A"])
                lk(socks[chan], mix.inputs["B"])
                prev = mix.outputs["Result"]
            outs[chan] = prev
        _finish(nt, outs["color"], outs.get("roughness"), outs.get("normal"), outs.get("displacement"),
                _size_bu(session, have[0][1]["size_m"]))  # fmt: skip
        mat["ridge_sig"] = sig
        mat["ridge_order"] = [k for k, _m in have]
    set_season(session, mat)
    return mat


def set_season(session, mat=None) -> None:
    """The season's weights into the mix (each mix's factor: its texture's weight over all up to it)."""
    mat = mat or bpy.data.materials.get(SEASON_MAT)
    if mat is None or session.project is None:
        return
    w = _weights(session)
    order = list(mat.get("ridge_order", []))
    total = 0.0
    for k in order:
        wk = float(w.get(k, 0.0))
        total += wk
        fac = wk / total if total > 0 else 0.0
        for chan in ("color", "roughness", "normal", "displacement"):
            node = mat.node_tree.nodes.get(f"mix {chan} {k}")
            if node is not None and abs(node.inputs["Factor"].default_value - fac) > 1e-6:
                node.inputs["Factor"].default_value = fac


def season_moved(session) -> None:
    """The season's day moved (0.96.0): the terrain's material of the day, made again only when the looks of the
    day changed (two of Ridge's at a change, or one of the person's own), else only the mix's weights."""
    from . import display
    from .ridge_core import textures

    if session.project is None or textures.terrain(session.project) != textures.BY_SEASON:
        return
    target = season(session)
    for o in bpy.data.objects:
        if str(o.get("ridge_kind") or "").startswith("terrain") and o.type == "MESH" and len(o.data.materials):
            if o.data.materials[0] != target and target is not None:
                display.apply_terrain_material_all(recut=False)
            return


def terrain_material(session):
    """The terrain's material for Terrain › Texture, or None for Ridge's plain look."""
    from .ridge_core import textures

    if session.project is None:
        return None
    t = textures.terrain(session.project)
    if not t:
        return getattr(bpy.context.scene, "ridge_terrain_material", None)  # (the one chosen before 0.96.0)
    try:
        if t == textures.BY_SEASON:
            return season(session)
        if textures.is_material(t):
            return bpy.data.materials.get(textures.material_name(t))
        return material(session, t)
    except Exception as e:  # never silently: the plain look
        ridge_log.caught(e, "the terrain's texture")
        return None


UV_NAME = "Ridge metres"


def ensure_uv(obj, session) -> None:
    """A UV map in metres of the ground (x, y) on a terrain mesh (0.96.0): a material of the person's own, mapped
    by UV, keeps its real size. Written only when it differs (the quiet Refresh)."""
    import numpy as np

    me = obj.data
    if session.project is None or not len(me.loops):
        return
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    vi = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", vi)
    xy = co.reshape(-1, 3)[vi, :2] + np.array(obj.matrix_world.translation[:2], np.float32)
    uv = (xy / (session.scale / session.project.length_unit.metres)).astype(np.float32).ravel()
    lay = me.uv_layers.get(UV_NAME)
    if lay is None:
        lay = me.uv_layers.new(name=UV_NAME)
    else:
        have = np.empty(len(me.loops) * 2, np.float32)
        lay.data.foreach_get("uv", have)
        if np.allclose(have, uv, atol=1e-4):
            return
    lay.data.foreach_set("uv", uv)
    lay.active = lay.active_render = True


def update(session) -> None:
    """Each hardscape's top layer in its texture (or back to its color), each planting area's ground patch."""
    from .ridge_core import textures

    if session.project is None:
        return
    for o in bpy.data.objects:
        if o.get(KIND) != "hardscape" or o.get("ridge_layer") != 0 or o.data is None:
            continue
        key = textures.of(session.project, "Hardscape", str(o.get("ridge_guid", "")))
        mats = o.data.materials
        if not len(mats):
            continue
        if key:
            mat = material(session, key)
            if mat is not None and mats[0] != mat:
                o["ridge_own_material"] = mats[0].name if mats[0] is not None else ""
                mats[0] = mat
        elif mats[0] is not None and mats[0].name.startswith(PREFIX):
            own = bpy.data.materials.get(o.get("ridge_own_material", ""))
            if own is not None:
                mats[0] = own
    _patches(session)


def _patches(session) -> None:
    """A planting area with a texture: its ground draped over the terrain in it."""
    import numpy as np
    import shapely

    from . import view
    from .ridge_core import plantareas, textures
    from .ridge_core.sampling import GradeSampler

    for o in [o for o in bpy.data.objects if o.get(KIND) == PATCH]:
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    p = session.project
    want = textures._store(p)["PlantingAreas"]
    if not want:
        return
    parent = view.collection("group:planting")
    if parent is None:
        return
    g = GradeSampler(p, session.sid)
    ft = 0.3048 / p.length_unit.metres
    sc, oh = session.scale, p.origin[2]
    for guid, key in want.items():
        try:
            el = p.model.by_guid(guid)
        except RuntimeError:
            continue
        mat = material(session, key)
        poly = plantareas.outline(el)
        if mat is None or poly is None or poly.is_empty:
            continue
        step = 2.0 * ft
        x0, y0, x1, y1 = poly.bounds
        gx, gy = np.meshgrid(np.arange(x0, x1, step), np.arange(y0, y1, step))
        inner = shapely.points(gx.ravel(), gy.ravel())
        inner = inner[shapely.contains(poly.buffer(-step * 0.3), inner)]
        pts = shapely.union_all([poly.boundary.segmentize(step), shapely.MultiPoint(list(inner))])
        tris = shapely.delaunay_triangles(pts)
        faces, verts, index = [], [], {}
        for t in shapely.get_parts(tris):
            if not poly.contains(t.centroid):
                continue
            ids = []
            for c in list(t.exterior.coords)[:3]:
                k = (round(c[0], 4), round(c[1], 4))
                if k not in index:
                    index[k] = len(verts)
                    verts.append(k)
                ids.append(index[k])
            faces.append(ids)
        if not faces:
            continue
        xy = np.array(verts, float)
        z = np.asarray(g.sample(xy), float) + 0.03 * ft
        v = (np.column_stack([xy, np.where(np.isfinite(z), z, 0.0)]) + (0, 0, oh)) * sc
        me = bpy.data.meshes.new(f"{el.Name or 'Planting area'} ground")
        me.from_pydata(v.tolist(), [], faces)
        me.materials.append(mat)
        obj = bpy.data.objects.new(me.name, me)
        obj[KIND] = PATCH
        obj["ridge_guid"] = guid
        obj.hide_select = True
        view.link_only_to(obj, view.sub_collection("texture_patches", "Planting area ground", parent))
