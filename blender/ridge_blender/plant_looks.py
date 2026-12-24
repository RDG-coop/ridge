"""How plants look in Blender (0.18.6, Fen 261130): textured Simple and Billboard models, the
Billboard turning to face the camera, and the plants over the years and the seasons.

* **Textures.** When a kind gets its Complex model, Ridge renders it once into one small image
  (ridge_core.plantmodels' atlas: the model square on to each of the Simple model's three planes,
  then from above), with Cycles on transparent film: leaves with their own alpha come out right.
  The Simple and Billboard models show it, cut out by its alpha (a dithered material: no sorting,
  cheap however many plants). One image for leaves out, one without leaves (its model without
  leaves, else its wood), kept beside the IFC ("<file> plants/") and named in the IFC (the Simple
  model's IfcImageTexture), so the Simple model is textured in other IFC viewers too.
* **Billboard.** One upright plane per plant, turned about Z only to face the viewport's eye or
  the scene's camera (Fen: "rotating in the Z axis only"): Ridge turns the plants itself, only
  those whose direction to the eye changed and a bounded number at a time (turn_billboards, 0.25);
  an instance in a Planting Area is turned in its node group, to an empty Ridge keeps at the eye.
* **Over the years.** Each plant is scaled to its size on the timeline's date and shows its model
  with or without leaves (or dead) by the season's day (ridge_core.plantlife): only the scale and
  which mesh it shows change, so the sliders move in real time.

Display only: the IFC keeps the Simple model and the image's name."""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import numpy as np

from .ridge_core import log as ridge_log

KIND = "ridge_kind"
EYE = "Ridge view eye"
TRACK = "Ridge faces the camera"  # (the constraint Ridge gave a Billboard until 0.25: taken off when met)
CELL_PX = 256  # each cell of a kind's image (four cells): small, still readable
VARIANTS = ("leaves", "fall", "bloom", "fruit", "bare", "dead")
# each picture of a kind, made from its model's parts (0.21, Fen 261202)
MESH_FOR = {"leaves": "foliage", "fall": "fall", "bloom": "foliage+flowers", "fruit": "foliage+fruit",
            "bare": "bare", "dead": "dead2"}  # fmt: skip
LOOK = 3  # the plants' materials (0.21: cut out sharp, no sheen, lit as from above): made again when older


# 0.26 (Fen 261204: "it doesn't seem like the bloom times are working but it's hard to debug").
# Until now only a Complex model with flowers of its own showed bloom. The outlined styles are
# flat colours: in its bloom dates a plant with a Bloom colour is drawn in it (its Fruit colour in
# its fruiting dates), whether or not it has a model. in_colour() says so; plant_mesh draws it.
OUTLINED = ("SIMPLE_OUTLINE", "BILLBOARD_OUTLINE")
IN_COLOUR = {"in bloom": "bloom", "in fruit": "fruit"}


def in_colour(session, t, st):
    """ "in bloom" or "in fruit" when the plant is in those dates and its kind has that color, else None."""
    from .ridge_core import plantlife

    if st is None or t is None or st.get("dead") or session.project is None:
        return None
    for key, colour, name in (("bloom", "BloomColour", "in bloom"), ("fruit", "FruitColour", "in fruit")):
        if st.get(key) and st.get(f"{key}_set") and str(plantlife.value(session.project, t, colour)[0] or ""):
            return name
    return None


def image_variant(variant, t=None) -> str:
    """The picture that shows a model variant (see plant_models.model_mesh) at the simpler levels:
    its own when the kind has one, else the nearest it has."""
    v = str(variant or "leaves")
    if v == "snow":  # (0.102.0: the snowy model's picture)
        return "snow" if t is None or image_of(t.Name, "snow") is not None else "leaves"
    if v.startswith("dead"):
        want = "dead"
    elif v.startswith("bare"):
        want = "bare"
    elif "fall" in v:
        want = "fall"
    elif "flowers" in v or v == "leaves":
        want = "bloom"
    elif "fruit" in v:
        want = "fruit"
    else:
        want = "leaves"
    if t is not None:
        img = image_of(t.Name, want)
        if img is None:
            return "leaves"
        for v2 in (want, "bare", "leaves"):
            if img.name == image_name(t.Name, v2):
                return v2
    return want


# ---------- the image ----------


def image_dir(session) -> Path | None:
    path = getattr(session.project, "path", None)
    if not path:
        return None
    from .ridge_core import team

    return team.folder(path, team.IMAGES, make=False)  # ("Site Ridge/Plant images", 0.21; "Site plants" before)


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in " -_." else "_" for c in name).strip() or "plant"


def image_name(type_name: str, variant: str) -> str:
    return f"Ridge plant image: {type_name}" + ("" if variant == "leaves" else f" ({variant})")


def body_points(session, t):
    """The kind's Simple model (its IFC Body) in project units: (points, triangles) or None."""
    for rm in (t.RepresentationMaps or []) if t is not None else []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier != "Body":
            continue
        for item in rep.Items:
            if item.is_a("IfcTriangulatedFaceSet"):
                return np.asarray(item.Coordinates.CoordList, float), np.asarray(item.CoordIndex, np.int64) - 1
    return None


def cell_px() -> int:
    """Each cell's size in pixels: Planting's Advanced, Picture resolution (Fen 261201)."""
    try:
        return int(getattr(bpy.context.scene, "ridge_plant_px", CELL_PX) or CELL_PX)
    except (TypeError, ValueError):
        return CELL_PX


def _as_species(session, o, t, me, variant) -> None:
    """A render's object showing a shared model as species t's plants show it: at t's height, in its
    colors (0.33.1, model_share)."""
    from . import model_share

    if model_share.is_model_mesh(me):
        f = model_share.factor(session, t)
        o.scale = (f, f, f)
        model_share.dress(o, model_share.look_slots(session, t, me, variant))


def render_image(session, t, variant="leaves", px=None):
    """Render the kind's model (variant: leaves out, bare, dead) into its image; returns the
    Blender image. Its file goes beside the IFC (when the IFC has been saved), else it is packed
    in the .blend."""
    from . import plant_models
    from .ridge_core import plantmodels

    if variant == "snow":  # (0.102.0) its winter look with the snow on it: its leaves if evergreen, else bare
        base = "foliage" if evergreen(session, t) else "bare"
        me = plant_models.model_mesh(t, variant=base)
        me = plant_models.snowy(t, me, base, True) if me is not None else None
    else:
        me = plant_models.model_mesh(t, variant=MESH_FOR.get(variant, variant))
    body = body_points(session, t)
    if me is None or body is None:
        return None
    px = int(px or cell_px())
    sc = session.scale
    L = plantmodels.atlas_extent(body[0]) * sc
    scene = bpy.data.scenes.new("Ridge plant render")
    try:
        objs = []
        for k in range(plantmodels.ATLAS_CELLS):
            o = bpy.data.objects.new(f"_ridge_render_{k}", me)
            scene.collection.objects.link(o)
            plant_models.wear(o, t.Name)  # (0.25: a Botaniq leaf is black without its object's brightness)
            _as_species(session, o, t, me, MESH_FOR.get(variant, variant))  # (0.33.1: a shared model)
            x = (k + 0.5) * L - plantmodels.ATLAS_CELLS * L / 2
            if k < 3:  # square on to plane k: its direction (cos a, sin a) to the camera's right
                o.rotation_euler = (0.0, 0.0, -math.pi * k / 3)
                o.location = (x, 0.0, 0.0)
            else:  # from above: its +Z to the camera, its +Y up the image
                o.rotation_euler = (math.pi / 2, 0.0, 0.0)
                o.location = (x, 0.0, L / 2)
            objs.append(o)
        cam = bpy.data.objects.new("_ridge_render_cam", bpy.data.cameras.new("_ridge_render_cam"))
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = plantmodels.ATLAS_CELLS * L
        cam.data.clip_end = 100 * L + 1000
        cam.location = (0.0, -10 * L - 10, L / 2)
        cam.rotation_euler = (math.pi / 2, 0.0, 0.0)
        scene.collection.objects.link(cam)
        scene.camera = cam
        sun = bpy.data.objects.new("_ridge_render_sun", bpy.data.lights.new("_ridge_render_sun", "SUN"))
        sun.data.energy = 4.0  # (0.21, Fen 261202: "they default to be a bit dark")
        sun.rotation_euler = (math.radians(50), 0.0, math.radians(-30))
        scene.collection.objects.link(sun)
        world = bpy.data.worlds.new("_ridge_render_world")
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
            bg.inputs["Strength"].default_value = 1.1
        scene.world = world
        r = scene.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = px * plantmodels.ATLAS_CELLS, px, 100
        r.film_transparent = True
        r.image_settings.file_format = "PNG"
        r.image_settings.color_mode = "RGBA"
        try:
            r.engine = "CYCLES"
            scene.cycles.samples = 16
            scene.cycles.device = "CPU"
            scene.cycles.use_denoising = False
        except (AttributeError, TypeError):
            r.engine = "BLENDER_WORKBENCH"
        folder = image_dir(session)
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{_safe(t.Name)}{'' if variant == 'leaves' else ' ' + variant}.png"
        else:
            import tempfile

            out = Path(tempfile.mkdtemp(prefix="ridge_")) / f"{_safe(t.Name)} {variant}.png"
        r.filepath = str(out)
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        for o in list(scene.collection.objects):
            data = o.data
            bpy.data.objects.remove(o)
            if data is not None and data is not me and getattr(data, "users", 1) == 0:
                for coll in (bpy.data.cameras, bpy.data.lights):
                    try:
                        coll.remove(data)
                        break
                    except (TypeError, RuntimeError, ReferenceError):
                        continue
        w = scene.world
        bpy.data.scenes.remove(scene)
        if w is not None and w.users == 0:
            bpy.data.worlds.remove(w)
    bleed(out)  # (Fen 261202: white residue round the edges)
    name = image_name(t.Name, variant)
    old = bpy.data.images.get(name)
    img = bpy.data.images.load(str(out), check_existing=False)
    if old is not None:
        old.user_remap(img)
        bpy.data.images.remove(old)
    img.name = name
    img.use_fake_user = True
    if folder is None:
        img.pack()
    if variant == "leaves" and folder is not None:  # named in the IFC, beside it
        rel = out.relative_to(Path(session.project.path).parent).as_posix()  # (relative to the IFC)
        plantmodels.set_texture(session.project, t, rel)
        session.ifc_dirty = True
    _material(t.Name, variant, refresh=True)
    return img


def bleed(path, rounds: int = 8) -> None:
    """The colors at a picture's edge spread into its see-through pixels (their alpha kept), so the
    texture's smoothing near an edge picks up the leaves' color, not white (Fen 261202: "you can
    see the white residue")."""
    img = bpy.data.images.load(str(path), check_existing=False)
    try:
        w, h = img.size
        px = np.asarray(img.pixels[:], np.float32).reshape(h, w, 4)
        rgb, solid = px[..., :3].copy(), px[..., 3] > 0.5
        known = solid.copy()
        for _ in range(rounds):
            acc = np.zeros_like(rgb)
            cnt = np.zeros((h, w), np.float32)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                k = np.roll(known, (dy, dx), axis=(0, 1))
                acc += np.roll(rgb, (dy, dx), axis=(0, 1)) * k[..., None]
                cnt += k
            grow = (~known) & (cnt > 0)
            if not grow.any():
                break
            rgb[grow] = acc[grow] / cnt[grow][:, None]
            known |= grow
        px[..., :3] = np.where(solid[..., None], px[..., :3], rgb)
        img.pixels.foreach_set(px.ravel())
        img.filepath_raw = str(path)
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)


def preview_name(type_name) -> str:
    return f"Ridge plant preview: {type_name}"


def preview(session, t, px=160):
    """A picture of the kind's Billboard and Simple models side by side, seen from 45° up (the
    Plant library, Fen 261130). Returns the image (packed in the .blend), or None."""
    import tempfile

    from .display import _species_mesh

    bb = billboard(session, t)
    body = body_points(session, t)
    if bb is None or body is None:
        return None
    simple = textured(_species_mesh(t, session.scale), session, t, "leaves")
    from .ridge_core import plantmodels

    L = plantmodels.atlas_extent(body[0]) * session.scale
    scene = bpy.data.scenes.new("Ridge plant preview")
    made = []
    try:
        for k, me in enumerate((bb, simple)):
            o = bpy.data.objects.new(f"_ridge_preview_{k}", me)
            o.location = ((k - 0.5) * 1.3 * L, 0.0, 0.0)
            o.rotation_euler = (0.0, 0.0, math.radians(20))
            scene.collection.objects.link(o)
            made.append(o)
        cam = bpy.data.objects.new("_ridge_preview_cam", bpy.data.cameras.new("_ridge_preview_cam"))
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 2.8 * L
        a = math.radians(45)  # 45° up (Fen: "a 45 degree preview")
        cam.location = (0.0, -10 * L * math.cos(a), 0.45 * L + 10 * L * math.sin(a))
        cam.rotation_euler = (math.pi / 2 - a, 0.0, 0.0)
        scene.collection.objects.link(cam)
        scene.camera = cam
        sun = bpy.data.objects.new("_ridge_preview_sun", bpy.data.lights.new("_ridge_preview_sun", "SUN"))
        sun.data.energy = 3.0
        sun.rotation_euler = (math.radians(40), 0.0, math.radians(-30))
        scene.collection.objects.link(sun)
        r = scene.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = 2 * px, px, 100
        r.film_transparent = True
        r.image_settings.file_format = "PNG"
        try:
            r.engine = "CYCLES"
            scene.cycles.samples = 16
            scene.cycles.device = "CPU"
            scene.cycles.use_denoising = False
        except (AttributeError, TypeError):
            r.engine = "BLENDER_WORKBENCH"
        out = Path(tempfile.mkdtemp(prefix="ridge_")) / "preview.png"
        r.filepath = str(out)
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        for o in list(scene.collection.objects):
            data = o.data
            bpy.data.objects.remove(o)
            for coll in (bpy.data.cameras, bpy.data.lights):
                if data is not None and getattr(data, "users", 1) == 0:
                    try:
                        coll.remove(data)
                        break
                    except (TypeError, RuntimeError, ReferenceError):
                        continue
        bpy.data.scenes.remove(scene)
    name = preview_name(t.Name)
    old = bpy.data.images.get(name)
    img = bpy.data.images.load(str(out), check_existing=False)
    img.pack()
    if old is not None:
        old.user_remap(img)
        bpy.data.images.remove(old)
    img.name = name
    img.use_fake_user = True
    return img


def render_all(session, t) -> int:
    """Its images: leaves out, and without leaves (and dead, when it has a dead model)."""
    from . import plant_models

    n = 0
    for variant in VARIANTS:
        if variant == "dead" and not plant_models.has_variant(t, "dead"):
            continue  # (a dead plant's picture is made when one is first shown)
        if variant in ("fall", "bare") and evergreen(session, t):
            continue  # (a conifer keeps its leaves: no fall colour, never bare; dead shows its wood)
        if variant == "fall" and not plant_models.has_part(t, "leaves"):
            continue
        if variant == "bloom" and not plant_models.has_part(t, "flowers"):
            continue
        if variant == "fruit" and not plant_models.has_part(t, "fruit"):
            continue
        try:
            if render_image(session, t, variant) is not None:
                n += 1
        except Exception as e:  # never silently: said; the plant still shows untextured
            ridge_log.caught(e, f"rendering {t.Name}'s image")
    if n:
        try:
            preview(session, t)
        except Exception as e:
            ridge_log.caught(e, f"rendering {t.Name}'s preview")
    return n


def evergreen(session, t) -> bool:
    """Leaf out and leaf fall the same day: it keeps its leaves all year (a conifer)."""
    from .ridge_core import plantlife

    try:
        return plantlife.value(session.project, t, "LeafOut")[0] == plantlife.value(session.project, t, "LeafFall")[0]
    except Exception:
        return False


def image_of(type_name, variant):
    """The kind's image for a variant (dead: its own, else without leaves; bloom, fruit, fall: their
    own, else with leaves)."""
    chain = {"dead": ("dead", "bare"), "bloom": ("bloom", "leaves"), "fruit": ("fruit", "leaves"),
             "fall": ("fall", "leaves")}.get(variant, (variant,))  # fmt: skip
    for v in chain:
        img = bpy.data.images.get(image_name(type_name, v))
        if img is not None:
            return img
    return None


def _material(type_name, variant, refresh=False):
    """The material showing the kind's image, cut out by its alpha (dithered: cheap, no sorting)."""
    img = image_of(type_name, variant)
    if img is None:
        return None
    name = f"Ridge plant: {type_name}" + ("" if variant == "leaves" else f" ({variant})")
    mat = bpy.data.materials.get(name)
    if mat is not None and not refresh and mat.get("ridge_look") == LOOK and _image_in(mat) is img:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat["ridge_look"] = LOOK
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Linear"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    clip = nt.nodes.new("ShaderNodeMath")  # (sharp edges: see-through or not, nothing between)
    clip.operation = "GREATER_THAN"
    clip.inputs[1].default_value = 0.5
    nt.links.new(tex.outputs["Alpha"], clip.inputs[0])
    nt.links.new(clip.outputs[0], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _matte(nt, bsdf)
    for attr, value in (("surface_render_method", "DITHERED"), ("use_backface_culling", False),
                        ("blend_method", "CLIP"), ("alpha_threshold", 0.5)):  # fmt: skip
        try:
            setattr(mat, attr, value)
        except (AttributeError, TypeError):
            pass
    px = np.asarray(img.pixels[:], np.float32).reshape(-1, 4) if img.size[0] else np.zeros((0, 4))
    seen = px[px[:, 3] > 0.5]
    if len(seen):  # Solid view: the image's own average colour
        mat.diffuse_color = (*seen[:, :3].mean(axis=0).tolist(), 1.0)
    return mat


def _image_in(mat):
    for n in mat.node_tree.nodes if mat.node_tree else ():
        if n.bl_idname == "ShaderNodeTexImage":
            return n.image
    return None


def _matte(nt, bsdf) -> None:
    """No sheen or glint from the sun (Fen 261202: it "draws attention to their flatness"), and lit
    as if facing up, as the crown it stands for is (flat planes seen edge-on to the sun went dark)."""
    for key, value in (("Roughness", 1.0), ("Specular IOR Level", 0.0), ("Specular", 0.0), ("Coat Weight", 0.0),
                       ("Sheen Weight", 0.0), ("Metallic", 0.0)):  # fmt: skip
        sock = bsdf.inputs.get(key)
        if sock is not None:
            sock.default_value = value
    up = nt.nodes.new("ShaderNodeCombineXYZ")
    up.inputs[2].default_value = 1.0
    nt.links.new(up.outputs[0], bsdf.inputs["Normal"])


OUTLINE_GREEN = (0.30, 0.42, 0.22)


def mean_colour(img):
    """The picture's color where it isn't see-through, or None: worked out once and kept on the
    picture (0.25: the outlined styles read every pixel of every kind's picture at each slider
    step, four fifths of the step; a picture rendered again is a new one, and is read again)."""
    kept = img.get("ridge_mean")
    if kept is not None:
        return tuple(kept) if len(kept) == 3 else None
    px = np.asarray(img.pixels[:], np.float32).reshape(-1, 4)
    seen = px[px[:, 3] > 0.5]
    colour = tuple(float(c) for c in seen[:, :3].mean(axis=0)) if len(seen) else None
    img["ridge_mean"] = list(colour) if colour is not None else [0.0]
    return colour


def outline_material(t, variant):
    """The outlined levels' material (Fen 261202: "only the outlines, no texture"): the kind's own
    color (its picture's, else green; bare brown, dead gray), matte, solid."""
    from .ridge_core import plantlife
    from .session import SESSION

    colour = None
    if variant in ("fall", "bloom", "fruit") and SESSION.project is not None:
        key = {"fall": "FallColour", "bloom": "BloomColour", "fruit": "FruitColour"}[variant]
        hexc = str(plantlife.value(SESSION.project, t, key)[0] or "")
        if hexc:
            from .ridge_core import slope

            colour = slope.rgb(hexc)
    img = image_of(t.Name, variant)
    if colour is None and img is not None and img.size[0]:
        colour = mean_colour(img)
    if colour is None:
        colour = {"bare": (0.36, 0.27, 0.19), "dead": (0.50, 0.48, 0.45)}.get(variant, OUTLINE_GREEN)
    name = f"Ridge plant outline: {t.Name} ({variant})"
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    key = f"{LOOK}|{tuple(round(float(c), 3) for c in colour)}"
    if mat.get("ridge_look") == key:
        return mat
    mat["ridge_look"] = key
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*[float(c) for c in colour], 1.0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _matte(nt, bsdf)
    mat.diffuse_color = (*[float(c) for c in colour], 1.0)
    mat.roughness = 1.0
    mat.metallic = 0.0
    try:
        mat.use_backface_culling = False
    except AttributeError:
        pass
    return mat


def outlined(me, session, t, variant):
    """The Simple model (its crossed silhouettes) in its kind's flat color: Simple outlined."""
    mat = outline_material(t, variant)
    name = f"{me.name} [outline {variant}]"
    key = f"{me.get('ridge_body_key', '')}|{mat.name}"
    out = bpy.data.meshes.get(name)
    if out is not None and out.get("ridge_tex_key") == key:
        return out
    new = me.copy()
    new.name = name
    new.materials.clear()
    new.materials.append(mat)
    new["ridge_tex_key"] = key
    if out is not None:
        out.user_remap(new)
        bpy.data.meshes.remove(out)
        new.name = name
    return new


def billboard_outline(session, t, variant="leaves"):
    """Billboard outlined: one upright plane cut to the model's side silhouette (its Simple model's
    first plane), in its kind's flat color, turned to face the view."""
    from .display import build_mesh

    body = body_points(session, t)
    if body is None:
        return None
    pts, tris = body
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    n = np.cross(b - a, c - a)
    nn = np.linalg.norm(n, axis=1) + 1e-12
    first = (np.abs(n[:, 1]) / nn > 0.99) & (np.abs(pts[tris].reshape(-1, 3, 3)[:, :, 1]).max(axis=1) < 1e-6)
    sel = tris[first]
    if not len(sel):
        return None
    used = np.unique(sel)
    remap = -np.ones(len(pts), np.int64)
    remap[used] = np.arange(len(used))
    mat = outline_material(t, variant)
    name = f"Ridge billboard outline: {t.Name} ({variant})"
    key = f"{len(pts)}|{float(pts[:, 2].max()):.4f}|{mat.name}"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_tex_key") == key:
        return me
    new = build_mesh(name, pts[used] * session.scale, remap[sel])
    new.materials.append(mat)
    new["ridge_tex_key"] = key
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
        new.name = name
    return new


def readable(img) -> bool:
    """Whether a picture in this .blend can be drawn here: packed in it, made in it, or a file on this computer
    (0.105.39, Fen 261223: a colleague's .blend, its trees pink: its pictures were named in it and their files
    were at her computer's paths). One that is only a name is as good as none: it is rendered again."""
    import os

    if img is None:
        return False
    if img.packed_file is not None or img.source != "FILE" or not img.filepath:
        return True
    return os.path.isfile(bpy.path.abspath(img.filepath))


def has_image(type_name) -> bool:
    return readable(bpy.data.images.get(image_name(type_name, "leaves")))


# ---------- textured meshes ----------


def textured(me, session, t, variant):
    """me (the kind's Simple mesh, from its IFC Body) with its image, or me as it is."""
    from .ridge_core import plantmodels

    mat = _material(t.Name, variant)
    body = body_points(session, t)
    if mat is None or body is None:
        return me
    name = f"{me.name} [{variant}]"
    key = f"{me.get('ridge_body_key', '')}|{mat.name}"
    out = bpy.data.meshes.get(name)
    if out is not None and out.get("ridge_tex_key") == key:
        return out
    pts, tris = body
    if len(pts) != len(me.vertices):
        return me
    uv = plantmodels.atlas_uv(pts, tris, plantmodels.atlas_extent(pts))
    new = me.copy()
    new.name = name
    _set_uv(new, uv)
    new.materials.clear()
    new.materials.append(mat)
    new["ridge_tex_key"] = key
    if out is not None:
        out.user_remap(new)
        bpy.data.meshes.remove(out)
        new.name = name
    return new


def _set_uv(me, uv):
    layer = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    vi = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", vi)
    layer.data.foreach_set("uv", np.asarray(uv, np.float32)[vi].ravel())


def billboard(session, t, variant="leaves"):
    """The kind's Billboard: one plane, its image's first cell; None when it has no image (it
    then shows its Simple model)."""
    from .display import build_mesh
    from .ridge_core import plantmodels

    mat = _material(t.Name, variant)
    body = body_points(session, t)
    if mat is None or body is None:
        return None
    L = plantmodels.atlas_extent(body[0])
    name = f"Ridge billboard: {t.Name}" + ("" if variant == "leaves" else f" ({variant})")
    key = f"{L:.4f}|{mat.name}"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_tex_key") == key:
        return me
    pts, tris, uv = plantmodels.billboard_mesh(L)
    new = build_mesh(name, pts * session.scale, tris)
    uvv = np.zeros((len(pts), 2))
    uvv[:] = uv
    _set_uv(new, uvv)
    new.materials.append(mat)
    new["ridge_tex_key"] = key
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
        new.name = name
    return new


# ---------- Billboard 360: the picture from the side it's seen from (0.21, Fen 261202: "Deep Tree") ----------
# Deep Tree's trees look real for very little: a light shape whose material shows photos of the tree
# taken all round, the one from the side it's seen from. The same from a plant's own model: it is
# rendered from VIEWS sides into one picture, and a Billboard's material picks the one facing the eye.
VIEWS = 8


def views_name(type_name, variant="leaves") -> str:
    return f"Ridge plant views: {type_name}" + ("" if variant == "leaves" else f" ({variant})")


def render_views(session, t, variant="leaves", px=None):
    """The kind's model seen from VIEWS sides (side k from the azimuth k × 360° / VIEWS, east first,
    counterclockwise), side by side in one picture."""
    from . import plant_models
    from .ridge_core import plantmodels

    if variant == "snow":  # (0.102.0) its winter look with the snow on it: its leaves if evergreen, else bare
        base = "foliage" if evergreen(session, t) else "bare"
        me = plant_models.model_mesh(t, variant=base)
        me = plant_models.snowy(t, me, base, True) if me is not None else None
    else:
        me = plant_models.model_mesh(t, variant=MESH_FOR.get(variant, variant))
    body = body_points(session, t)
    if me is None or body is None:
        return None
    px = int(px or cell_px())
    L = plantmodels.atlas_extent(body[0]) * session.scale
    scene = bpy.data.scenes.new("Ridge plant views")
    try:
        for k in range(VIEWS):
            o = bpy.data.objects.new(f"_ridge_views_{k}", me)
            scene.collection.objects.link(o)
            plant_models.wear(o, t.Name)  # (0.25: a Botaniq leaf is black without its object's brightness)
            _as_species(session, o, t, me, MESH_FOR.get(variant, variant))  # (0.33.1: a shared model)
            # (the camera looks north from the south: the side facing azimuth a is turned to face south)
            o.rotation_euler = (0.0, 0.0, -math.pi / 2 - 2 * math.pi * k / VIEWS)
            o.location = ((k + 0.5) * L - VIEWS * L / 2, 0.0, 0.0)
        _light_and_shoot(scene, L, VIEWS, px)
        folder = image_dir(session)
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{_safe(t.Name)} views{'' if variant == 'leaves' else ' ' + variant}.png"
        else:
            import tempfile

            out = Path(tempfile.mkdtemp(prefix="ridge_")) / f"{_safe(t.Name)} views.png"
        scene.render.filepath = str(out)
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        _clear_scene(scene, keep=me)
    bleed(out)
    name = views_name(t.Name, variant)
    old = bpy.data.images.get(name)
    img = bpy.data.images.load(str(out), check_existing=False)
    if old is not None:
        old.user_remap(img)
        bpy.data.images.remove(old)
    img.name = name
    img.use_fake_user = True
    if folder is None:
        img.pack()
    return img


def _light_and_shoot(scene, L, cells, px):
    cam = bpy.data.objects.new("_ridge_render_cam", bpy.data.cameras.new("_ridge_render_cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = cells * L
    cam.data.clip_end = 100 * L + 1000
    cam.location = (0.0, -10 * L - 10, L / 2)
    cam.rotation_euler = (math.pi / 2, 0.0, 0.0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    sun = bpy.data.objects.new("_ridge_render_sun", bpy.data.lights.new("_ridge_render_sun", "SUN"))
    sun.data.energy = 4.0
    sun.rotation_euler = (math.radians(50), 0.0, math.radians(-30))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("_ridge_render_world")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        bg.inputs["Strength"].default_value = 1.1
    scene.world = world
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = px * cells, px, 100
    r.film_transparent = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    try:
        r.engine = "CYCLES"
        scene.cycles.samples = 16
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = False
    except (AttributeError, TypeError):
        r.engine = "BLENDER_WORKBENCH"


def _clear_scene(scene, keep=None):
    for o in list(scene.collection.objects):
        data = o.data
        bpy.data.objects.remove(o)
        if data is not None and data is not keep and getattr(data, "users", 1) == 0:
            for coll in (bpy.data.cameras, bpy.data.lights):
                try:
                    coll.remove(data)
                    break
                except (TypeError, RuntimeError, ReferenceError):
                    continue
    w = scene.world
    bpy.data.scenes.remove(scene)
    if w is not None and w.users == 0:
        bpy.data.worlds.remove(w)


def _views_material(type_name, variant="leaves"):
    """The picture of the side facing the eye (VIEWS sides), cut out sharp, matte: from the shading
    point's direction to the eye (Geometry › Incoming), its azimuth picks the side."""
    img = bpy.data.images.get(views_name(type_name, variant)) or bpy.data.images.get(views_name(type_name))
    if img is None:
        return None
    name = f"Ridge plant views: {type_name}" + ("" if variant == "leaves" else f" ({variant})")
    mat = bpy.data.materials.get(name)
    if mat is not None and mat.get("ridge_look") == LOOK and _image_in(mat) is img:
        return mat
    mat = mat or bpy.data.materials.new(name)
    mat["ridge_look"] = LOOK
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    out, bsdf, tex = N("ShaderNodeOutputMaterial"), N("ShaderNodeBsdfPrincipled"), N("ShaderNodeTexImage")
    tex.image, tex.interpolation = img, "Linear"
    geo, uv = N("ShaderNodeNewGeometry"), N("ShaderNodeUVMap")
    sep_i, sep_uv, comb = N("ShaderNodeSeparateXYZ"), N("ShaderNodeSeparateXYZ"), N("ShaderNodeCombineXYZ")
    nt.links.new(geo.outputs["Incoming"], sep_i.inputs[0])
    nt.links.new(uv.outputs["UV"], sep_uv.inputs[0])

    def math(op, a, b=None):
        m = N("ShaderNodeMath")
        m.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = float(v)
            else:
                nt.links.new(v, m.inputs[i])
        return m.outputs[0]

    az = math("ARCTAN2", sep_i.outputs["Y"], sep_i.outputs["X"])  # (-π..π: toward the eye)
    turns = math("WRAP", math("DIVIDE", az, 2 * math_pi()), None)
    wrap = turns.node
    wrap.inputs[1].default_value, wrap.inputs[2].default_value = 1.0, 0.0  # (0..1)
    side = math("FLOOR", math("ADD", math("MULTIPLY", turns, float(VIEWS)), 0.5))
    side = math("MODULO", side, float(VIEWS))
    u = math("DIVIDE", math("ADD", side, sep_uv.outputs["X"]), float(VIEWS))
    nt.links.new(u, comb.inputs[0])
    nt.links.new(sep_uv.outputs["Y"], comb.inputs[1])
    nt.links.new(comb.outputs[0], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    clip = math("GREATER_THAN", tex.outputs["Alpha"], 0.5)
    nt.links.new(clip, bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _matte(nt, bsdf)
    for attr, value in (("surface_render_method", "DITHERED"), ("use_backface_culling", False),
                        ("blend_method", "CLIP"), ("alpha_threshold", 0.5)):  # fmt: skip
        try:
            setattr(mat, attr, value)
        except (AttributeError, TypeError):
            pass
    px = np.asarray(img.pixels[:], np.float32).reshape(-1, 4) if img.size[0] else np.zeros((0, 4))
    seen = px[px[:, 3] > 0.5]
    if len(seen):
        mat.diffuse_color = (*seen[:, :3].mean(axis=0).tolist(), 1.0)
    return mat


def math_pi() -> float:
    return math.pi


def billboard_views(session, t, variant="leaves"):
    """Billboard 360: one plane facing the eye, showing the model from the side it's seen from;
    its views rendered the first time they're needed. None when it has no Complex model."""
    from . import plant_models
    from .display import build_mesh
    from .ridge_core import plantmodels

    if plant_models.model_mesh(t) is None:
        return None
    if not readable(bpy.data.images.get(views_name(t.Name, variant))) and not readable(
        bpy.data.images.get(views_name(t.Name))
    ):  # (0.105.39: one whose file is not on this computer is rendered again)
        if render_views(session, t, "leaves") is None:
            return None
    mat = _views_material(t.Name, variant)
    body = body_points(session, t)
    if mat is None or body is None:
        return None
    L = plantmodels.atlas_extent(body[0])
    name = f"Ridge billboard 360: {t.Name}" + ("" if variant == "leaves" else f" ({variant})")
    key = f"{L:.4f}|{mat.name}"
    me = bpy.data.meshes.get(name)
    if me is not None and me.get("ridge_tex_key") == key:
        return me
    pts, tris, _uv = plantmodels.billboard_mesh(L)
    new = build_mesh(name, pts * session.scale, tris)
    _set_uv(new, np.array([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]))
    new.materials.append(mat)
    new["ridge_tex_key"] = key
    if me is not None:
        me.user_remap(new)
        bpy.data.meshes.remove(me)
        new.name = name
    return new


# ---------- facing the camera ----------
# 0.25 (Fen 261204, after measuring every style on Site B): a Billboard was turned by a Locked
# Track constraint aimed at an empty kept at the eye. Blender then worked every plant out again on
# every view move (0.2 s a move with 10,800 plants) and drew a blue line from each to the eye. Now
# Ridge turns the plants itself: only those whose direction to the eye changed by more than
# TURN_STEP, the furthest out first, at most TURN_BUDGET of them a look, so a view move costs the
# same however many plants there are, and no constraints means no lines.
FACES = "ridge_faces"  # on a plant object: it is a Billboard now (Ridge turns it to the eye)
TURN_STEP = math.radians(2.0)
TURN_BUDGET = 750
_TURN = {"objs": None, "loc": None, "ang": None, "turned": False}


def follow_target(scene):
    """What a Planting Area's Billboards face (its node group's target): the scene's camera, or
    the empty kept at the viewport's eye. (The plants themselves are turned by turn_billboards.)"""
    if getattr(scene, "ridge_billboard_follow", "VIEW") == "CAMERA" and scene.camera is not None:
        return scene.camera
    eye = bpy.data.objects.get(EYE)
    if eye is None:
        eye = bpy.data.objects.new(EYE, None)
        eye.empty_display_size = 0.01
        eye.hide_select = True
        eye[KIND] = "view_eye"
    if eye.name not in scene.collection.objects:
        scene.collection.objects.link(eye)
    eye.hide_viewport = False  # (a node group follows it: hidden in the outliner's eye only)
    eye.hide_set(True)
    return eye


def face_camera(obj, on: bool, target=None):
    """obj is a Billboard (Ridge keeps it turned about Z to face the eye), or no longer one. A
    constraint an older Ridge gave it is taken off."""
    con = obj.constraints.get(TRACK)
    if con is not None:
        obj.constraints.remove(con)
    if bool(obj.get(FACES)) != bool(on):
        obj[FACES] = bool(on)
        forget_turning()


def forget_turning() -> None:
    """Which plants are Billboards, or where they stand, changed: looked up again at the next turn."""
    _TURN["objs"] = None
    _PLACES["objs"] = None


def turned_by_ridge() -> bool:
    """Whether Ridge turned Billboards since this was last asked (the scene's "something moved"
    that follows is Ridge's own doing, not the user's)."""
    was, _TURN["turned"] = _TURN["turned"], False
    return was


def _turning():
    if _TURN["objs"] is None:
        objs = [o for o in bpy.data.objects if o.get(KIND) == "plant" and o.get(FACES)]
        _TURN["objs"] = objs
        _TURN["loc"] = np.array([(o.location.x, o.location.y) for o in objs], float).reshape(-1, 2)
        _TURN["ang"] = np.array([o.rotation_euler.z for o in objs], float)
    return _TURN["objs"], _TURN["loc"], _TURN["ang"]


def turn_billboards(eye, budget=TURN_BUDGET, everything=False) -> int:
    """The Billboards turned about Z to face eye (their -Y towards it): those more than TURN_STEP
    off, the furthest off first, at most budget of them (all of them with everything: a render, a
    change of style). Returns how many are still waiting for their turn."""
    if eye is None:
        return 0
    try:
        objs, loc, ang = _turning()
        if not objs:
            return 0
        want = np.arctan2(float(eye[1]) - loc[:, 1], float(eye[0]) - loc[:, 0]) + math.pi / 2
        off = np.abs((want - ang + math.pi) % (2 * math.pi) - math.pi)
        todo = np.nonzero(off > (1e-6 if everything else TURN_STEP))[0]
        left = 0
        if not everything and len(todo) > budget:
            left = len(todo) - budget
            todo = todo[np.argpartition(-off[todo], budget)[:budget]]
        for i in todo:
            objs[i].rotation_euler.z = want[i]
        if len(todo):
            ang[todo] = want[todo]
            _TURN["turned"] = True
        return left
    except ReferenceError:  # (a plant's object went since they were looked up)
        forget_turning()
        return 0


def eye_position():
    """Where the viewport's eye is now: the biggest 3D view's (None without a window)."""
    best, size = None, -1
    wm = bpy.context.window_manager
    for win in getattr(wm, "windows", []):
        for area in win.screen.areas:
            if area.type != "VIEW_3D":
                continue
            r3d = getattr(area.spaces.active, "region_3d", None)
            if r3d is not None and area.width * area.height > size:
                best, size = r3d, area.width * area.height
    if best is None:
        return None
    return best.view_matrix.inverted().translation.copy()


def keep_eye():
    """A timer (while Billboards are shown): the Billboards turned to the viewport's eye (or the
    camera) when it moved, and the Planting Areas' eye empty kept there. Returns the seconds to the
    next look, or None to stop."""
    from .session import SESSION

    scene = bpy.context.scene
    if scene is None or not _billboards_on(scene):
        return None
    try:
        follow_view = getattr(scene, "ridge_billboard_follow", "VIEW") == "VIEW"
        pos = eye_position() if follow_view else None
        if pos is None and scene.camera is not None and not follow_view:
            pos = scene.camera.matrix_world.translation.copy()
        if pos is None:
            return 0.5
        if follow_view and getattr(SESSION, "planting_area_billboards", False):
            eye = bpy.data.objects.get(EYE)
            if eye is not None and (eye.location - pos).length > 1e-3:
                eye.location = pos
        if getattr(scene, "ridge_plant_level", "") == BY_DISTANCE:
            _lod_follow(scene, pos)
        turn_billboards(pos)
    except Exception as e:  # never silently, never stopping the timer
        ridge_log.caught(e, "turning the Billboards to the view")
    return 0.05


# ---------- by distance (0.22, Fen 261203) ----------

BY_DISTANCE = "BY_DISTANCE"
_LOD = {"at": None}  # where the eye was when the plants' levels were last worked out


def distance_level(scene, distance: float) -> str:
    """The level a plant this far from the eye is drawn at (Blender units)."""
    if distance <= scene.ridge_lod_near:
        return scene.ridge_lod_near_level
    if distance <= scene.ridge_lod_far:
        return scene.ridge_lod_mid_level
    return scene.ridge_lod_far_level


def eye_for(scene, render=False):
    """Where the plants are seen from: the render camera when rendering (or with no view), else the
    viewport's eye."""
    pos = None if render else eye_position()
    if pos is None and scene.camera is not None:
        pos = scene.camera.matrix_world.translation.copy()
    return pos


_PLACES = {"objs": None, "pos": None, "lod": None}  # the plants, where they stand, each one's level now


def _places():
    if _PLACES["objs"] is None:
        objs = [o for o in bpy.data.objects if o.get(KIND) == "plant"]
        _PLACES["objs"] = objs
        _PLACES["pos"] = np.array([tuple(o.location) for o in objs], float).reshape(-1, 3)
        _PLACES["lod"] = np.array([str(o.get("ridge_lod") or "") for o in objs], dtype=object)
    return _PLACES["objs"], _PLACES["pos"], _PLACES["lod"]


def update_lod(session, eye=None, render=False) -> int:
    """Each plant at the level its distance from the eye asks for: only the plants whose level
    changed take a new mesh. Returns how many changed. (Where the plants stand is remembered
    until one moves or the view is drawn again: 0.25, each look asked all of them.)"""
    scene = bpy.context.scene
    if session.project is None or getattr(scene, "ridge_plant_level", "") != BY_DISTANCE:
        return 0
    eye = eye if eye is not None else eye_for(scene, render)
    if eye is None:
        return 0
    from mathutils import Vector

    eye = Vector(tuple(eye))
    try:
        objs, pos, lod = _places()
        if not objs:
            return 0
        d = np.linalg.norm(pos - np.array(tuple(eye)), axis=1)
        mid_far = np.where(d <= scene.ridge_lod_far, scene.ridge_lod_mid_level, scene.ridge_lod_far_level)
        want = np.where(d <= scene.ridge_lod_near, scene.ridge_lod_near_level, mid_far)
        idx = np.nonzero(want != lod)[0]
        _LOD["at"] = tuple(eye)
        if not len(idx):
            return 0
        changed = [objs[i] for i in idx]
        n = apply_life(session, changed, eye=eye)
        for o in changed:  # a billboard faces the eye; anything else doesn't turn
            face_camera(o, o.get("ridge_lod") in BILLBOARDS)
        lod[idx] = want[idx]
    except ReferenceError:  # (a plant's object went since they were looked up)
        forget_turning()
        return 0
    turn_billboards(eye, everything=True)
    return n


def _lod_follow(scene, pos):
    """The view moved far enough to matter (a twentieth of the Close by distance): levels again."""
    from .session import SESSION

    at = _LOD["at"]
    step = max(scene.ridge_lod_near / 20, 1e-3)
    if at is not None and np.linalg.norm(np.array(tuple(pos)) - np.array(at)) < step:
        return
    try:
        update_lod(SESSION, eye=pos)
    except Exception as e:  # never silently, never stopping the timer
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "plants by distance")


BILLBOARDS = ("BILLBOARD", "BILLBOARD_OUTLINE", "BILLBOARD_360")


def _billboards_on(scene) -> bool:
    from .session import SESSION

    level = getattr(scene, "ridge_plant_level", "SIMPLE")
    if level in BILLBOARDS or level == BY_DISTANCE:  # (by distance: the eye is what decides)
        return True
    return bool(getattr(SESSION, "planting_area_billboards", False))


def start_eye():
    if not bpy.app.timers.is_registered(keep_eye):
        bpy.app.timers.register(keep_eye, first_interval=0.05, persistent=True)


def restyle(session) -> int:
    """The plants in the style now chosen (Plants show, By distance's levels, lighter Complex
    models, seasons by material): each takes its mesh, nothing else is drawn again (0.25: a change
    of style rebuilt the whole view, 6 s on Site B and 50 s with five times its plants).
    Returns how many plants changed."""
    scene = bpy.context.scene
    objs = [o for o in bpy.data.objects if o.get(KIND) == "plant"]
    if session.project is None or not objs:
        return 0
    n = apply_life(session, objs)
    level = getattr(scene, "ridge_plant_level", "SIMPLE")
    by_distance = level == BY_DISTANCE
    bb = level in BILLBOARDS or by_distance
    for o in objs:
        face_camera(o, o.get("ridge_lod") in BILLBOARDS if by_distance else bb)
    forget_turning()
    if bb:
        start_eye()
        turn_billboards(eye_for(scene), everything=True)
    return n


_RENDER = [False]  # a render is being made: the full Complex models, whatever the viewport shows


SEE_THROUGH = 64  # hidden leaves a Cycles ray may pass before it gives up (and paints black)
_BOUNCES = {}


def _see_through(scene, on: bool) -> None:
    """Seasons by material hides leaves by making them see-through, and Cycles stops a ray after 8
    see-through surfaces and paints it black: a half-bare tree came out with black patches
    (261204, Fen's beech). While a render is made with Seasons by material on, Cycles is let through
    SEE_THROUGH of them; its own setting is put back after."""
    cycles = getattr(scene, "cycles", None)
    if cycles is None or not hasattr(cycles, "transparent_max_bounces"):
        return
    if on:
        if getattr(scene, "ridge_season_materials", False) and cycles.transparent_max_bounces < SEE_THROUGH:
            _BOUNCES[scene.name] = cycles.transparent_max_bounces
            cycles.transparent_max_bounces = SEE_THROUGH
    elif scene.name in _BOUNCES:
        cycles.transparent_max_bounces = _BOUNCES.pop(scene.name)


def for_render(session, scene, on: bool) -> None:
    """Before a render (and after): the plants as its camera sees them. By distance from the
    camera, Billboards turned to it, the full Complex models where the viewport shows lighter ones."""
    _RENDER[0] = bool(on)
    _see_through(scene, on)
    if session.project is None:
        return
    cam = scene.camera.matrix_world.translation.copy() if scene.camera is not None else None
    level = getattr(scene, "ridge_plant_level", "SIMPLE")
    if getattr(scene, "ridge_complex_light", False):
        objs = [o for o in bpy.data.objects if o.get(KIND) == "plant"]
        apply_life(session, objs, eye=(cam if on else None) if level == BY_DISTANCE else None)
    if level == BY_DISTANCE:
        update_lod(session, eye=cam if on else None)
    if level in BILLBOARDS or level == BY_DISTANCE:
        turn_billboards(cam if on and cam is not None else eye_for(scene), everything=True)


# ---------- over the years and the seasons ----------


def _body_size(session, t):
    """The kind's Simple model's (its IFC Body's) height and width, project units: the size every
    one of its models is drawn at (its Complex model and Billboard are made to it)."""
    b = body_points(session, t)
    if b is None or not len(b[0]):
        return 0.0, 0.0
    p = b[0]
    return float(p[:, 2].max()), float(2 * np.max(np.hypot(p[:, 0], p[:, 1])))


SNOW_NOW = [False]  # (0.102.0) snow on the plants whatever the day: Measure plant display speed's "with snow"
SNOW_PICTURES = ("SIMPLE", "BILLBOARD")  # (0.102.0) the levels drawn from pictures that show the snow


def snow_picture(session, t, ridge=True) -> bool:
    """Has species t a picture of its model with snow (rendered now when it hasn't, once)? Not without a model, nor
    with Ridge's snow off and no snowy model of its own."""
    from . import plant_models

    if image_of(t.Name, "snow") is not None:
        return True
    if plant_models.model_mesh(t) is None or not (ridge or plant_models.has_variant(t, "snow")):
        return False
    try:
        with ridge_log.timed(f"{t.Name}: its picture with snow"):
            return render_image(session, t, "snow") is not None
    except Exception as e:  # never silently: drawn without snow
        ridge_log.caught(e, f"{t.Name}'s picture with snow")
        return False


def season_variant(t, st, status="", parts=None) -> str:
    """Which of its model's looks a plant shows (plant_models.model_mesh): dead (by how long,
    Fen 261202: the twigs, then the small branches, then a snag), bare, its leaves (in their fall
    color the weeks before they fall), its flowers in their dates (always, without dates), its
    fruit likewise. parts: {"flowers": whether its model has them, "fruit": ...} when known."""
    from . import plant_models

    if st is None:
        return "dead2" if status == "Kill" else "leaves"
    if st["dead"] or status == "Kill":
        y = st.get("dead_years", 0.0)
        return "dead1" if y < 2 else ("dead2" if y < 6 else "dead3")
    if parts is None:
        parts = {r: plant_models.has_part(t, r) for r in ("flowers", "fruit")}
    shown = []
    for r, k in (("flowers", "bloom"), ("fruit", "fruit")):
        if parts[r] and (st.get(k) or not st.get(f"{k}_set")):
            shown.append(r)
    if not st["leaves"]:
        # (0.26: its flowers too. A cherry or a magnolia blooms on bare branches, before its
        # Leaf out: until now flowers only showed with leaves)
        return "+".join(["bare", *shown])
    if not st.get("fall") and len(shown) == sum(parts[r] for r in ("flowers", "fruit")):
        return "leaves"  # (the whole model, as it came)
    return "+".join(["fall" if st.get("fall") else "foliage", *shown])


# What a slider step needs to know of each plant, read once and kept until the IFC changes or the
# view is drawn again (0.25: every step asked the IFC each plant's kind and GlobalId and Blender
# each kind's parts, for every plant: a second a step with 10,800 plants).
_FACTS = {"key": None, "by": {}}


def forget_facts() -> None:
    _FACTS["key"] = None


DRAWN = "ridge_drawn_scale"  # on a plant's object: the size Ridge last gave it (0.105.53)
BY_HAND = 0.005  # a size this share off what Ridge drew, on any axis, was made by hand


def resized(o):
    """(sideways, upward): how many times the size Ridge gave it a plant's object is now, or None when it is as
    Ridge drew it (or Ridge has not sized it yet)."""
    drawn = o.get(DRAWN)
    if drawn is None or len(drawn) != 3 or min(abs(float(q)) for q in drawn) < 1e-9:
        return None
    r = [float(o.scale[i]) / float(drawn[i]) for i in range(3)]
    if all(abs(q - 1.0) <= BY_HAND for q in r):
        return None
    return (r[0] + r[1]) / 2.0, r[2]


def resized_by_hand(session, o, el=None) -> bool:
    """Whether a plant's object was sized by hand in the view and is one whose size that sets: an existing plant
    (Fen 261224: "for existing trees, I may be adding a lot of them quickly and custom, so it would be great if I
    could use blenders scale without a lot of data entry"). A planted one's size is how it was planted: put back."""
    if resized(o) is None or o.hide_viewport or session.project is None:
        return False
    from .ridge_core import plantlife

    try:
        el = el if el is not None else session.project.model.by_guid(str(o.get("ridge_guid") or ""))
        return bool(plantlife.planted_on(session.project, el)[1])
    except Exception:  # noqa: BLE001 (an object the IFC doesn't know: not a plant to size)
        return False


def _facts(session, objs) -> dict:
    """{object name: (GlobalId, element, its kind, the kind's name, the kind's GlobalId, status,
    its own turn (radians), its own size (-1 to 1))}, or None for an object the IFC doesn't know."""
    import ifcopenshell.util.element

    from .ridge_core import plantlife, plants

    m = session.project.model
    key = (m.file_pointer(), session.timeline.life_count, session.edit_count)
    if _FACTS["key"] != key:
        _FACTS["key"], _FACTS["by"] = key, {}
    by = _FACTS["by"]
    for o in objs:
        name = o.name
        guid = o.get("ridge_guid")
        got = by.get(name, False)
        if got is not False and (got is None or got[0] == guid):
            continue  # (0.101.0: an object's name taken by another plant is looked up again, never its facts)
        # (0.105.52, a colleague's project, Fen 261224: "ValueError: invalid null reference in method
        # 'file_by_guid'" stopped the plants being shown in another style: an object with no id of Ridge's among
        # the plants, a copy made by hand, is one the IFC doesn't know)
        try:
            el = m.by_guid(str(guid)) if guid else None
        except (RuntimeError, ValueError, TypeError):
            el = None
        if el is None:
            by[name] = None
            continue
        t = ifcopenshell.util.element.get_type(el)
        if t is not None and plants.is_forest(t):  # (0.100.0: a Forest's plant drawn as one of its species)
            t = plants.forest_pick(session.project, t, guid) or t
        turn, size = plantlife.variation(guid)
        by[name] = (guid, el, t, t.Name if t else "Unknown", t.GlobalId if t else "",
                    o.get("ridge_status", ""), turn * 2 * math.pi, size)  # fmt: skip
    return by


def apply_life(session, objs=None, eye=None) -> int:
    """Every plant object scaled to its size on the timeline's date, its leaves by the season
    (or back to its mature size and leaves with the timeline off), with its own turn and size
    (Fen 261204). Returns how many changed. By distance: each at the level its distance from eye
    (the view's, by default) asks for."""
    from . import model_share, plant_models
    from .display import plant_mesh
    from .ridge_core import plantlife, plantmodels

    scene = bpy.context.scene
    level = getattr(scene, "ridge_plant_level", "SIMPLE")
    if level == BY_DISTANCE and eye is None:
        eye = eye_for(scene)
    if eye is not None:
        from mathutils import Vector

        eye = Vector(tuple(eye))
    objs = objs if objs is not None else [o for o in bpy.data.objects if o.get(KIND) == "plant"]
    if session.project is None or not objs:
        return 0
    if level == BY_DISTANCE:
        _PLACES["objs"] = None  # (levels are set below: read again by the next update_lod)
    by = _facts(session, objs)
    known = [f for f in (by.get(o.name) for o in objs) if f is not None]
    ids = [f[0] for f in known]
    life = session.timeline.plant_life([f[1] for f in known], ids)
    sc = session.scale
    vary = max(float(getattr(scene, "ridge_plant_size_variation", 0.0) or 0.0), 0.0) / 100.0
    turns = bool(getattr(scene, "ridge_plant_random_turn", False))
    by_material = bool(getattr(scene, "ridge_season_materials", False))
    prepared = session.timeline.prepared_life([f[1] for f in known], ids) if (by_material and life) else {}
    day = session.timeline.season_day
    sizes, cache, parts, variants, seasons, colours, dressed, factors = {}, {}, {}, {}, {}, {}, {}, {}
    winter, snow_pics = {}, {}
    try:
        from .ridge_core import snow

        snowy_day = SNOW_NOW[0] or snow.on_plants(session.project, int(day or 1))
        ridge_snow = SNOW_NOW[0] or snow.ridge_on_plants(session.project)
    except Exception as e:  # never silently: no snow on them
        ridge_log.caught(e, "the plants' snow")
        snowy_day, ridge_snow = False, False
    n = 0
    for o in objs:
        f = by.get(o.name)
        if f is None:
            continue
        guid, _el, t, tname, tguid, status, turn, size = f
        st = life.get(guid)
        if tguid not in parts:
            parts[tguid] = {r: plant_models.has_part(t, r) for r in ("flowers", "fruit")}
        if st is None:
            vkey = (tguid, status)
        else:
            vkey = (tguid, status, st["dead"], int(min(st.get("dead_years", 0.0), 6.0) // 2), st["leaves"],
                    st.get("fall"), st.get("bloom"), st.get("fruit"))  # fmt: skip
        variant = variants.get(vkey)
        if variant is None:
            variant = variants[vkey] = season_variant(t, st, status, parts[tguid])
        lvl = level
        if level == BY_DISTANCE:
            lvl = distance_level(scene, (o.location - eye).length) if eye is not None else scene.ridge_lod_mid_level
            if o.get("ridge_lod") != lvl:
                o["ridge_lod"] = lvl
        me = None
        if lvl in OUTLINED and st is not None:
            ckey = (tguid, st.get("bloom"), st.get("fruit"), st.get("dead"))
            if ckey not in colours:
                colours[ckey] = in_colour(session, t, st)
            if colours[ckey]:
                me = plant_mesh(t, sc, status, cache, lvl, colours[ckey], name=tname)
        slots = None
        if by_material and lvl == "COMPLEX" and t is not None and not variant.startswith("dead"):
            # 0.25, Fen 261204: its leaves, flowers and fruit shown by their materials, one mesh all year
            if tguid not in seasons:
                pr = prepared.get(guid)
                amounts = plantlife.amounts(pr, day) if (st is not None and pr is not None) else None
                seasons[tguid] = plant_models.set_season(session, t, amounts)
            me, slots = seasons[tguid]
            if me is not None and getattr(scene, "ridge_complex_light", False) and not _RENDER[0]:
                me = plant_models.light_mesh(me, scene.ridge_complex_light_keep)
        if (snowy_day and me is None and t is not None and lvl in SNOW_PICTURES and not variant.startswith("dead")
                and status != "Kill"):  # fmt: skip
            # 0.102.0 (Fen 261220: "the snow transferring to all model types including simple textured, billboard"):
            # the picture of its model with snow, rendered once and kept
            if tguid not in snow_pics:
                snow_pics[tguid] = snow_picture(session, t, ridge_snow)
            if snow_pics[tguid]:
                me = plant_mesh(t, sc, status, cache, lvl, "snow", name=tname)
        if me is None:
            me = plant_mesh(t, sc, status, cache, lvl, variant, name=tname)
        if snowy_day and lvl == "COMPLEX" and me is not None and plant_models.model_mesh(t) is not None:
            # 0.99.0 (Fen 261220): its model with snow (Botaniq's for winter, or Ridge's lumps on its own)
            wk = (tguid, me.name, variant, ridge_snow)
            if wk not in winter:
                try:
                    winter[wk] = plant_models.snowy(t, me, variant, ridge_snow)
                except Exception as e:  # never silently: as it is
                    ridge_log.caught(e, f"snow on {tname}")
                    winter[wk] = me
            me = winter[wk]
        model = model_share.is_model_mesh(me)
        if model and slots is None:  # (0.33.1: the species' own colours on its plants, the mesh shared)
            sk = (tguid, me.name, variant)
            if sk not in dressed:
                dressed[sk] = model_share.look_slots(session, t, me, variant)
            slots = dressed[sk]
        if o.data is not me:
            o.data = me
            n += 1
            if lvl == "COMPLEX":  # (what its materials read from the object: Botaniq's brightness ...)
                plant_models.wear(o, tname)
        if model_share.dress(o, slots if model else None):
            n += 1
        own = 1.0 + size * vary
        if model:  # (0.33.1: a shared model is at its own height: the species' height over it)
            if tguid not in factors:
                factors[tguid] = model_share.factor(session, t)
            own *= factors[tguid]
        if st is None or t is None:
            s = (own, own, own)
        else:
            if tguid not in sizes:
                sizes[tguid] = (*_body_size(session, t), plantmodels.has_model(t))
            h, w, model = sizes[tguid]
            sz = st["height"] / h if h > 0 else 1.0
            # a Complex model keeps its own shape (scaled by its height); Ridge's stand-in takes the width too
            sxy = sz if (model or w <= 0) else st["spread"] / w
            s = (sxy * own, sxy * own, sz * own)
        was = o.scale
        if resized_by_hand(session, o, _el):
            pass  # (0.105.53: an existing plant sized by hand in the view: left as it was put until that is applied)
        elif abs(was[0] - s[0]) > 1e-5 or abs(was[1] - s[1]) > 1e-5 or abs(was[2] - s[2]) > 1e-5:
            o.scale = s
            o[DRAWN] = [float(q) for q in s]
            n += 1
        elif o.get(DRAWN) is None:
            o[DRAWN] = [float(q) for q in s]
        if lvl not in BILLBOARDS:  # (a Billboard is turned to the eye: turn_billboards)
            rz = turn if turns else 0.0
            if abs(o.rotation_euler.z - rz) > 1e-6:
                o.rotation_euler.z = rz
                n += 1
    return n
