"""Plant models shared, not copied (0.33.1, Fen 261206: his .blend reached 2 GB).

Until 0.33.1 a species given a model (from the plant model library, from another species, or from its
plant type) got a copy of every one of its meshes, scaled to its height; and every look made from a
model (fall, foliage, flowers, fruit) was another copy, a species. Fourteen of Site B's trees were
one Botaniq tree, at about 50 MB a copy, three or four copies each.

Now a species points at the model it uses (`model_key`): its meshes are the model's own, once. What
differs between species is set on each plant object, not in the mesh:

* **its size**: a model's meshes stay at the model's own height; each plant object is scaled by its
  species' height over the model's (`factor`), on top of its size on the timeline's date;
* **its colors**: a look's parts are the model's (its leaves, flowers and fruit, joined once a model);
  a species' fall, bloom and fruit colors, and its season materials, are given to its plants' material
  slots (object-level materials: `dress`).

The map {species: model} is kept on the plant library collection (in the .blend, nothing in the IFC). A
species that takes a model of its own again (+ Use selected) leaves the others that shared its old one
with that one (`rehome`). `consolidate` turns an older file's copies into shared models, once, at open.
"""

from __future__ import annotations

import json
import os

import bpy
import numpy as np

SHARE = "ridge_model_of"  # on the plant library collection: JSON {species: {"model": key, "from_type": kind}}
DRESS = "ridge_dress"  # on a plant object: what its material slots were last given
HIDDEN = "Ridge hidden part"


def _library():
    from .planting_view import library

    return library()


def share_map() -> dict:
    try:
        return json.loads(_library().get(SHARE) or "{}")
    except (TypeError, ValueError):
        return {}


def _set_map(m: dict) -> None:
    _library()[SHARE] = json.dumps(m, sort_keys=True)


def model_key(name: str) -> str:
    """The name whose model meshes species `name` shows (its own name when it has its own)."""
    from . import plant_models

    m = share_map()
    seen = set()
    key = name
    while key in m and key not in seen:
        seen.add(key)
        key = m[key].get("model") or key
    if key != name and bpy.data.meshes.get(plant_models.mesh_names(key)[0]) is None:
        return name  # (its model gone: as before, its own)
    return key


def shared_from_type(name: str) -> str:
    """The plant type a species was given its shared model through ("" when it was given it itself)."""
    return str(share_map().get(name, {}).get("from_type") or "")


def is_shared(name: str) -> bool:
    return name in share_map()


def sharers(key: str) -> list:
    """The species that show `key`'s model."""
    return sorted(n for n in share_map() if model_key(n) == key and n != key)


def own_meshes(name: str) -> list:
    """Every mesh made for name's own model: its parts, its looks, its lighter copies (not another species'
    whose name begins with name's: "Cornus florida 'Cherokee Brave'")."""
    import re

    from . import plant_models

    rx = re.compile(re.escape(f"{plant_models.PREFIX}: {name}")
                    + r"( \((wood|leaves|flowers|fruit|bare|dead)\))?( \[[^\]]*\])*$")  # fmt: skip
    return [me for me in bpy.data.meshes if rx.match(me.name)]


def share(name: str, key: str, from_type: str = "") -> None:
    """Species `name` shows `key`'s model from now on (its own meshes, if no one else shows them, gone)."""
    key = model_key(key)
    m = share_map()
    if key == name:
        m.pop(name, None)
        _set_map(m)
        return
    rehome(name)
    m = share_map()
    m[name] = {"model": key, "from_type": from_type}
    _set_map(m)
    _drop_own(name)


def materialise(name: str) -> None:
    """A species that shows another's model given its own copy of it (before something is set on its model
    alone: its bare or dead model)."""
    from . import plant_models

    key = model_key(name)
    if key == name:
        localise(name)
        return
    whole = bpy.data.meshes.get(plant_models.mesh_names(key)[0])
    k = 1.0
    if whole is not None:
        from .session import SESSION

        k = factor(SESSION, SESSION.project.model.by_guid(_guid(name))) if SESSION.project is not None else 1.0
    from mathutils import Matrix

    for n in _base_names(key):
        me = bpy.data.meshes.get(n)
        if me is None:
            continue
        c = me.copy()
        c.transform(Matrix.Scale(k, 4))
        c.name = n.replace(f"{plant_models.PREFIX}: {key}", f"{plant_models.PREFIX}: {name}", 1)
        c.use_fake_user = True
    unshare(name)


def _guid(name):
    from .ridge_core import plants
    from .session import SESSION

    t = next((x for x in plants.species_types(SESSION.project).values() if x.Name == name), None)
    return t.GlobalId if t is not None else ""


def unshare(name: str) -> None:
    m = share_map()
    if m.pop(name, None) is not None:
        _set_map(m)


def rehome(name: str) -> str:
    """Before `name` takes another model: the species showing its present one keep it, under the first
    of them's name. Returns that name ("" when no one shows it)."""
    from . import plant_models

    users = sharers(name)
    if not users:
        return ""
    localise(name)  # (kept in Ridge Files: brought back before it is renamed)
    heir = users[0]
    _drop_own(heir)
    for me in own_meshes(name):
        me.name = me.name.replace(f"{plant_models.PREFIX}: {name}", f"{plant_models.PREFIX}: {heir}", 1)
    for obj in [o for o in bpy.data.objects if o.get("ridge_kind") == "plant_library"]:
        if obj.name.startswith(f"{plant_models.PREFIX}: {name}"):
            obj.name = obj.name.replace(f"{plant_models.PREFIX}: {name}", f"{plant_models.PREFIX}: {heir}", 1)
    m = share_map()
    heir_from = m.pop(heir, {}).get("from_type", "")
    for n in users[1:]:
        m[n] = {"model": heir, "from_type": m.get(n, {}).get("from_type", "")}
    _set_map(m)
    if heir_from:
        whole = bpy.data.meshes.get(plant_models.mesh_names(heir)[0])
        if whole is not None:
            whole[plant_models.FROM_TYPE] = heir_from
    return heir


def _drop_own(name: str) -> int:
    """name's own meshes taken out (their objects shown something else until drawn again)."""
    from . import plant_models

    localise(name)
    key = model_key(name)
    to = bpy.data.meshes.get(plant_models.mesh_names(key)[0]) if key != name else None
    n = 0
    for me in own_meshes(name):
        if to is not None and me.users:
            me.user_remap(to)
        for obj in [o for o in bpy.data.objects if o.data is me and o.get("ridge_kind") == "plant_library"]:
            bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(me)
        n += 1
    return n


def rename(old: str, new: str) -> None:
    """A species renamed: the map follows."""
    m = share_map()
    if old in m:
        m[new] = m.pop(old)
    for v in m.values():
        if v.get("model") == old:
            v["model"] = new
    _set_map(m)


# ---------------------------------------------------------------------------- size


_HEIGHTS = {}  # {(mesh name, its stamp, vertices): height}


def mesh_height(me) -> float:
    """A mesh's height (Blender units), read once."""
    k = (me.name, str(me.get("ridge_model_stamp", "")), len(me.vertices))
    if k not in _HEIGHTS:
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        _HEIGHTS[k] = float(co.reshape(-1, 3)[:, 2].max()) if len(co) else 0.0
    return _HEIGHTS[k]


def is_model_mesh(me) -> bool:
    from . import plant_models

    return me is not None and me.name.startswith(plant_models.PREFIX + ":")


def factor(session, t) -> float:
    """What species t's plants showing its model are scaled by on top of their size: its height over the
    model's (1 for a model of its own, made at its height)."""
    from . import plant_looks, plant_models

    if t is None:
        return 1.0
    key = model_key(t.Name)
    if key == t.Name:
        return 1.0
    whole = bpy.data.meshes.get(plant_models.mesh_names(key)[0])
    if whole is None:
        return 1.0
    h = plant_looks._body_size(session, t)[0] * session.scale
    H = mesh_height(whole)
    return h / H if h > 0 and H > 0 else 1.0


# ---------------------------------------------------------------------------- colours


def hidden_material():
    """A material showing nothing (a part a look leaves out)."""
    mat = bpy.data.materials.get(HIDDEN)
    if mat is None:
        mat = bpy.data.materials.new(HIDDEN)
        mat.use_nodes = True
        nt = mat.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        clear = nt.nodes.new("ShaderNodeBsdfTransparent")
        nt.links.new(clear.outputs[0], out.inputs["Surface"])
        mat.diffuse_color = (0.0, 0.0, 0.0, 0.0)
        for attr, value in (("surface_render_method", "DITHERED"), ("blend_method", "CLIP")):
            try:
                setattr(mat, attr, value)
            except (AttributeError, TypeError):
                pass
    return mat


def look_slots(session, t, me, variant) -> list | None:
    """The materials species t's plants showing mesh me (a look of its model) are given, slot by slot, or
    None when the mesh's own will do. variant: as plant_models.model_mesh's."""
    from . import plant_models
    from .ridge_core import plantlife

    if t is None or me is None or not variant or variant == "leaves" or variant.startswith("dead"):
        return None
    want = set(variant.split("+"))
    if not (want & {"fall", "flowers", "fruit"}):
        return None
    colours = {}
    if session.project is not None:
        for k in ("FallColour", "BloomColour", "FruitColour"):
            colours[k] = str(plantlife.value(session.project, t, k)[0] or "")
    out, changed = [], False
    for mat in me.materials:
        role = plant_models.role_of(mat)
        new = mat
        if role == "leaves" and "fall" in want:
            new = plant_models.tinted(mat, colours.get("FallColour"))
        elif role == "flowers":
            new = plant_models.tinted(mat, colours.get("BloomColour"))
        elif role == "fruit":
            new = plant_models.tinted(mat, colours.get("FruitColour"))
        changed = changed or new is not mat
        out.append(new)
    return out if changed else None


def dress(obj, slots) -> bool:
    """obj's material slots given these materials (object-level, its mesh untouched), or back to its
    mesh's own (slots None). Returns whether anything changed."""
    key = "|".join(m.name if m is not None else "" for m in slots) if slots else ""
    if obj.get(DRESS, "") == key and (not slots or len(obj.material_slots) == len(slots)):
        return False
    for i, slot in enumerate(obj.material_slots):
        if slots and i < len(slots):
            slot.link = "OBJECT"
            slot.material = slots[i]
        elif slot.link != "DATA":
            slot.material = None
            slot.link = "DATA"
    obj[DRESS] = key
    return True


# ---------------------------------------------------------------------------- older files


def _fingerprint(me):
    """(the same counts and materials, the shape over its height): two meshes one model at another height
    when the first are equal and the second close."""
    n = len(me.vertices)
    if n == 0:
        return None, None
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    h = float(co[:, 2].max()) or 1.0
    mats = tuple(m.name if m else "" for m in me.materials)
    return (n, len(me.polygons), mats), co[:: max(1, n // 2000)] / h


def consolidate(session) -> str:
    """An older file's copies of one model (each species its own, scaled) turned into one model the
    species share, and the looks made a species (fall, foliage …, its season mesh) dropped: made again,
    shared, when shown. Returns what was done, said ("" when nothing)."""
    from . import plant_models
    from .ridge_core import plants

    if session.project is None:
        return ""
    groups = {}
    for t in sorted(plants.species_types(session.project).values(), key=lambda x: (x.Name or "").lower()):
        if is_shared(t.Name):
            continue
        whole = bpy.data.meshes.get(plant_models.mesh_names(t.Name)[0])
        if whole is None or whole.library is not None:
            continue
        if any(bpy.data.meshes.get(plant_models.variant_name(t.Name, v)) for v in ("bare", "dead")):
            continue  # (a model with its own bare or dead model: its own)
        fp, shape = _fingerprint(whole)
        if fp is None:
            continue
        same = groups.setdefault(fp, [])
        for g in same:
            if np.allclose(g[0], shape, atol=1e-3):
                g[1].append(t)
                break
        else:
            same.append((shape, [t]))
    before = sum(1 for me in bpy.data.meshes if is_model_mesh(me))
    shared = 0
    for ts in [ts for same in groups.values() for _shape, ts in same]:
        keeper = ts[0]
        for t in ts[1:]:
            whole = bpy.data.meshes.get(plant_models.mesh_names(t.Name)[0])
            ft = str(whole.get(plant_models.FROM_TYPE, "")) if whole is not None else ""
            share(t.Name, keeper.Name, ft)
            shared += 1
    # the looks made a species before 0.33.1 (their tints in the mesh): made again, a model, when shown
    gone = 0
    for me in [m for m in bpy.data.meshes if is_model_mesh(m) and m.library is None]:
        old_look = " [" in me.name and me.name.endswith("]") and not me.name.endswith("[light]")
        if old_look and ("ridge_variant_key" in me and "|parts" not in str(me.get("ridge_variant_key"))):
            if me.name.endswith("[seasons]") or "[dead" not in me.name:
                base = bpy.data.meshes.get(me.name.split(" [", 1)[0])
                if base is not None and me.users:
                    me.user_remap(base)
                bpy.data.meshes.remove(me)
                gone += 1
    after = sum(1 for me in bpy.data.meshes if is_model_mesh(me))
    if not shared and not gone:
        return ""
    return (f"Plant models shared: {shared} species now show another's model instead of a copy; "
            f"{before - after} copies removed. Save to make the file smaller")  # fmt: skip


# ---------------------------------------------------------------------------- kept in Ridge Files


def _base_names(key) -> list:
    """What a model is (not the looks made from it): the whole, its parts, its bare and dead models."""
    from . import plant_models

    return [*plant_models.mesh_names(key), plant_models.part_name(key, "flowers"),
            plant_models.part_name(key, "fruit"), plant_models.variant_name(key, "bare"),
            plant_models.variant_name(key, "dead")]  # fmt: skip


def models_folder(session):
    from pathlib import Path

    from .ridge_core import team

    if session.project is None or not getattr(session.project, "path", None):
        return None
    return team.folder(Path(session.project.path), team.MODELS, make=False)


def keys() -> list:
    """Every model shown in this file (its whole mesh's key)."""
    from . import plant_models

    head, tail = f"{plant_models.PREFIX}: ", " (wood)"
    out = {me.name[len(head) : -len(tail)] for me in bpy.data.meshes
           if me.name.startswith(head) and me.name.endswith(tail) and " [" not in me.name}  # fmt: skip
    return sorted(k for k in out if bpy.data.meshes.get(plant_models.mesh_names(k)[0]) is not None)


def localise(key) -> int:
    """A model kept in Ridge Files brought back into this file (before it is changed here)."""
    n = 0
    for name in _base_names(key):
        me = next((m for m in bpy.data.meshes if m.name == name and m.library is not None), None)
        if me is not None:
            me = me.make_local()
            n += 1
        for mat in list(me.materials) if me is not None else []:
            if mat is not None and mat.library is not None:
                mat = mat.make_local()
            for node in mat.node_tree.nodes if mat is not None and mat.node_tree else ():
                img = getattr(node, "image", None)
                if img is not None and img.library is not None:
                    img.make_local()
    _forget_unused_libraries()
    return n


def _forget_unused_libraries() -> None:
    """Ridge Files' model files nothing here links any more, let go."""
    for lib in list(bpy.data.libraries):
        p = bpy.path.abspath(lib.filepath).replace("\\", "/")
        if "/Plant models/" not in p:
            continue  # (not Ridge's)
        ids = [*bpy.data.meshes, *bpy.data.materials, *bpy.data.images, *bpy.data.node_groups]
        if not any(getattr(i, "library", None) == lib for i in ids):
            bpy.data.libraries.remove(lib)


def offload(session, on: bool) -> str:
    """Advanced › Plant models kept in Ridge Files (0.33.1, Fen 261206: "an option under advanced to
    offload the models to the folder"). On: each model written once to Ridge Files › Plant models, and this
    file links it instead of holding it (the looks made from it, fall, bloom, dead, lighter, stay here). Off:
    every model brought back into this file. Returns what was done, said."""
    from . import plant_looks

    folder = models_folder(session)
    if on and folder is None:
        raise ValueError("Save the IFC first: the models go in the “Ridge Files” folder beside it")
    if not on:
        n = sum(localise(k) for k in keys())
        return f"{n} plant model meshes kept in this file again" if n else "The plant models are in this file"
    folder.mkdir(parents=True, exist_ok=True)
    written = 0
    for key in keys():
        local = [bpy.data.meshes.get(n) for n in _base_names(key)]
        local = [m for m in local if m is not None and m.library is None]
        if not local:
            continue
        stamp = str(local[0].get("ridge_model_stamp", "")) or "model"
        f = folder / f"{plant_looks._safe(key)} {stamp}.blend"
        for m in local:  # (its pictures go with it)
            for mat in m.materials:
                for node in mat.node_tree.nodes if mat is not None and mat.node_tree else ():
                    img = getattr(node, "image", None)
                    if img is not None and not img.packed_file and img.source == "FILE":
                        try:
                            img.pack()
                        except RuntimeError as e:
                            from .ridge_core import log as ridge_log

                            ridge_log.caught(e, f"packing {img.name} with {key}'s model")
        bpy.data.libraries.write(str(f), set(local), fake_user=True, compress=True)
        names = [m.name for m in local]
        with bpy.data.libraries.load(str(f), link=True, relative=True) as (_src, dst):
            dst.meshes = names
        for m, linked in zip(local, dst.meshes, strict=True):
            if linked is None:
                continue
            m.user_remap(linked)
            bpy.data.meshes.remove(m)
        for old in folder.glob(f"{plant_looks._safe(key)} *.blend"):  # (its older files, now unused)
            if old != f and not any(bpy.path.abspath(lib.filepath) == str(old) for lib in bpy.data.libraries):
                try:
                    old.unlink()
                except OSError:
                    pass
        written += 1
    if not written:
        return "The plant models are in “Ridge Files › Plant models”"
    many = "s" if written != 1 else ""
    return f"{written} plant model{many} moved to “Ridge Files › Plant models”; this file links them"


def missing() -> list:
    """The models this file links that aren't where it looks for them (a .blend copied without its Ridge
    Files): [file names]."""
    out = []
    for lib in bpy.data.libraries:
        p = bpy.path.abspath(lib.filepath)
        from pathlib import Path

        if not Path(p).exists():
            out.append(Path(p).name)
    return out


def kept_lines(session) -> list:
    """Advanced › Plant models: how many models, shared by how many species, where they are kept."""
    m = share_map()
    ks = keys()
    linked = sum(1 for k in ks if (bpy.data.meshes.get(f"{_head()}{k}") or _Nothing).library is not None)
    out = [f"{len(ks)} model{'s' if len(ks) != 1 else ''} in this file, shown by {len(ks) + len(m)} species"
           if ks else "No Complex plant models yet"]  # fmt: skip
    if linked:
        out.append(f"{linked} kept in “Ridge Files › Plant models”, linked")
    old = old_copies(session) + old_pictures(session)
    if old:
        mb = sum(f.stat().st_size for f in old) / 1e6
        out.append(f"{len(old)} older file{'s' if len(old) != 1 else ''} in Ridge Files nothing uses ({mb:,.0f} MB)")
    gone = missing()
    if gone:
        out.append(f"Not found (Simple models shown instead): {', '.join(gone[:4])}" + ("…" if len(gone) > 4 else ""))
    return out


class _Nothing:
    library = None


def _head() -> str:
    from . import plant_models

    return f"{plant_models.PREFIX}: "


def old_copies(session) -> list:
    """Files in Ridge Files › Plant models this file doesn't use: the copy a species Ridge kept there until
    0.33.1 (each species' own, a few hundred MB together), or a model since moved back into this file."""
    folder = models_folder(session)
    if folder is None or not folder.is_dir():
        return []
    # (0.50: compared as real paths. A library's path is kept relative to the .blend once that is saved, and
    # read back with ".." in it, so a model in use was offered for removal)
    used = {os.path.realpath(bpy.path.abspath(lib.filepath)) for lib in bpy.data.libraries}
    return sorted(f for f in folder.glob("*.blend") if os.path.realpath(f) not in used)


def remove_old_copies(session) -> str:
    """old_copies and old_pictures deleted (Advanced › Plant models: asked first). Returns what was done, said."""
    files = old_copies(session) + old_pictures(session)
    size, n = 0, 0
    for f in files:
        try:
            size += f.stat().st_size
            f.unlink()
            n += 1
        except OSError as e:  # never silently
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, f"removing {f.name}")
    return f"{n} older plant file{'s' if n != 1 else ''} removed from Ridge Files ({size / 1e6:,.0f} MB)"


def old_pictures(session) -> list:
    """Pictures in Ridge Files › Plant images nothing uses: not named in the IFC, not read by this file (the
    copy a species older Ridge made of another's)."""
    from pathlib import Path

    from . import plant_looks
    from .ridge_core import plantmodels, plants

    where = plant_looks.image_dir(session)
    if where is None or not where.is_dir() or session.project is None:
        return []
    base = Path(session.project.path).parent
    used = {str((base / plantmodels.texture_of(t)).resolve()) for t in plants.species_types(session.project).values()
            if plantmodels.texture_of(t)}  # fmt: skip
    used |= {str(Path(bpy.path.abspath(i.filepath)).resolve()) for i in bpy.data.images if i.filepath}
    return sorted(f for f in where.glob("*.png") if str(f.resolve()) not in used)
