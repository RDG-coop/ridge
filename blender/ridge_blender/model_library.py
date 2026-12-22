"""The plant model library (0.25, Fen 261204): "the process to pick a complex object for a tree and
then it going through the processing is a real bottleneck ... store a copy of the complex model and
all the processed models in the Plant Model Library, and then they can pull to the local project
file. These could save with the filename of the original model ... from Botaniq."

A model is worked on once (its wood, leaves, flowers and fruit taken apart, its pictures rendered:
plant_models.use_selected), and what that made is kept in the library's folder, one model a file,
under the model's own name:

    <library>/<model>.blend   its parts, materials and pictures (packed)
    <library>/<model>.png     its thumbnail, for the picker
    <library>/<model>.json    which Ridge made it (PROCESS), its size, whether it is an evergreen

Giving a library model to a species brings it into this Blender file once (0.33.1: every species given
it shows that one, at its own height: model_share) and takes its pictures: no working out, no rendering.
One folder, set once, on a shared drive: a model
anyone worked on is there for everyone. A model made by an older Ridge (a lower PROCESS) is worked
on again, from its own copy in the library, the next time it is used: nothing to do by hand.

In the library's file a model's datablocks carry the name of a made-up kind ("⟪model⟫"), so they
never collide with a project's species when they are brought in."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import bpy
import numpy as np

from . import plant_looks, plant_models
from .ridge_core import log as ridge_log

PROCESS = 1  # goes up when what working on a model makes changes: older entries are made again when used
_ENTRIES = {}  # {(folder, its modified time): [entries]}
_PREVIEWS = [None]


def folder() -> Path | None:
    """The library's folder (Ridge's preference, set under Advanced › Plant model library), or None."""
    addon = bpy.context.preferences.addons.get(__package__)
    chosen = getattr(getattr(addon, "preferences", None), "processed_library", "") if addon is not None else ""
    if not chosen:
        return None
    p = Path(bpy.path.abspath(chosen))
    return p if p.is_dir() else None


def lib_kind(name: str) -> str:
    """The made-up kind a library model's datablocks are named for."""
    return f"⟪{name}⟫"


def clean_name(objs) -> str:
    """The model's own name, from what it was taken from (Botaniq's object or collection name,
    without Blender's ".001")."""
    import re

    for o in objs:
        col = getattr(o, "instance_collection", None)
        name = (col.name if col is not None else o.name) or ""
        name = re.sub(r"\.\d{3}$", "", name).strip()
        if name and not name.startswith("_ridge_library_"):
            return plant_looks._safe(name)
        if name.startswith("_ridge_library_"):
            return plant_looks._safe(name[len("_ridge_library_") :])
    return "Plant model"


def _mesh_names(kind) -> list:
    return [*plant_models.mesh_names(kind), plant_models.part_name(kind, "flowers"),
            plant_models.part_name(kind, "fruit"), plant_models.variant_name(kind, "bare"),
            plant_models.variant_name(kind, "dead")]  # fmt: skip


def _image_names(kind) -> list:
    """[(image name, the picture's file name ending)] of a kind's pictures."""
    out = [(plant_looks.image_name(kind, v), "" if v == "leaves" else f" {v}") for v in plant_looks.VARIANTS]
    out.append((plant_looks.views_name(kind), " views"))
    out.append((plant_looks.preview_name(kind), None))  # (the preview: kept in the Blender file only)
    return out


def _height(me) -> float:
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return float(co.reshape(-1, 3)[:, 2].max()) if len(co) else 0.0


# ---------------------------------------------------------------------- what is in the library


def entries(where=None) -> list:
    """[{"name", "blend", "thumb" (or None), "process", "triangles", "evergreen", "made", "stale"}]
    of the library's models, by name. Read again when the folder changes."""
    where = Path(where) if where else folder()
    if where is None or not where.is_dir():
        return []
    key = (str(where), where.stat().st_mtime)
    if key not in _ENTRIES:
        out = []
        for f in sorted(where.glob("*.json"), key=lambda f: f.stem.lower()):
            blend = f.with_suffix(".blend")
            if not blend.exists():
                continue
            try:
                info = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                ridge_log.caught(e, f"reading {f.name} in the plant model library")
                continue
            thumb = f.with_suffix(".png")
            process = int(info.get("process") or 0)
            out.append({"name": f.stem, "blend": blend, "thumb": thumb if thumb.exists() else None,
                        "process": process, "triangles": int(info.get("triangles") or 0),
                        "evergreen": bool(info.get("evergreen")), "made": str(info.get("made") or ""),
                        "stale": process < PROCESS})  # fmt: skip
        _ENTRIES.clear()
        _ENTRIES[key] = out
    return _ENTRIES[key]


def entry(name, where=None):
    return next((e for e in entries(where) if e["name"] == name), None)


def forget() -> None:
    """The folder read again (Refresh list), its thumbnails loaded again."""
    _ENTRIES.clear()
    if _PREVIEWS[0] is not None:
        import bpy.utils.previews

        bpy.utils.previews.remove(_PREVIEWS[0])
        _PREVIEWS[0] = None


def summary(where=None) -> str:
    """One line for the panel: how many models, how big, how many made by an older Ridge."""
    where = Path(where) if where else folder()
    if where is None:
        return "No folder set yet: choose one, once, on the shared drive"
    es = entries(where)
    size = sum(f.stat().st_size for e in es for f in (e["blend"], e["thumb"]) if f is not None and f.exists())
    old = sum(1 for e in es if e["stale"])
    text = f"{len(es)} model{'s' if len(es) != 1 else ''}, {size / 1e6:,.0f} MB"
    return text + (f"; {old} made by an older Ridge (made again when next used)" if old else "")


def picker_items(self=None, ctx=None) -> list:
    """The thumbnail picker's items: (name, name, tip, its thumbnail's icon, number)."""
    import bpy.utils.previews

    es = entries()
    if not es:
        return [("", "No models in the library yet", "", 0, 0)]
    if _PREVIEWS[0] is None:
        _PREVIEWS[0] = bpy.utils.previews.new()
    pcoll = _PREVIEWS[0]
    out = []
    for n, e in enumerate(es):
        icon = 0
        if e["thumb"] is not None:
            try:
                icon = (pcoll.get(e["name"]) or pcoll.load(e["name"], str(e["thumb"]), "IMAGE")).icon_id
            except (KeyError, RuntimeError, OSError) as err:
                ridge_log.caught(err, f"the thumbnail of {e['name']}")
        tip = f"{e['triangles']:,} triangles" + (
            "; made by an older Ridge: made again when used" if e["stale"] else ""
        )
        out.append((e["name"], e["name"], tip, icon, n))
    picker_items.kept = out  # (Blender needs the strings kept alive)
    return out


# ---------------------------------------------------------------------- into the library


def put(session, t, name, where=None) -> Path | None:
    """Species t's model (as plant_models.use_selected made it) kept in the library as `name`.
    Returns its file, or None when there is no library folder."""
    where = Path(where) if where else folder()
    if where is None:
        return None
    from . import model_share

    key = model_share.model_key(t.Name)  # (0.33.1: the model it shows, maybe another's)
    whole = bpy.data.meshes.get(plant_models.mesh_names(key)[0])
    if whole is None:
        raise ValueError(f"{t.Name} has no Complex model to keep")
    name = plant_looks._safe(name)
    kind = lib_kind(name)
    made = []
    try:
        for src, dst in zip(_mesh_names(key), _mesh_names(kind), strict=True):
            me = bpy.data.meshes.get(src)
            if me is None:
                continue
            c = me.copy()
            c.name = dst
            c.use_fake_user = True
            made.append(c)
        thumb = None
        for (src, _end), (dst, _e) in zip(_image_names(t.Name), _image_names(kind), strict=True):
            img = bpy.data.images.get(src)
            if img is None or not img.size[0]:
                continue
            c = img.copy()
            c.name = dst
            c.use_fake_user = True
            if not c.packed_file:
                try:
                    c.pack()
                except RuntimeError as e:  # (its file gone: the library goes without that picture)
                    ridge_log.caught(e, f"packing {img.name} for the plant model library")
                    bpy.data.images.remove(c)
                    continue
            made.append(c)
            if src == plant_looks.preview_name(t.Name):
                thumb = img
        for me in [m for m in made if isinstance(m, bpy.types.Mesh)]:  # their own textures packed too
            for mat in me.materials:
                for node in mat.node_tree.nodes if mat is not None and mat.node_tree else ():
                    img = getattr(node, "image", None)
                    if img is not None and not img.packed_file and img.source == "FILE":
                        try:
                            img.pack()
                        except RuntimeError as e:
                            ridge_log.caught(e, f"packing {img.name} for the plant model library")
        blend = where / f"{name}.blend"
        bpy.data.libraries.write(str(blend), set(made), fake_user=True, compress=True)
        if thumb is not None:
            try:
                thumb.save(filepath=str(where / f"{name}.png"))
            except (RuntimeError, TypeError) as e:
                ridge_log.caught(e, f"the thumbnail of {name}")
        info = {"process": PROCESS, "ridge": _version(), "triangles": plant_models._triangles(whole),
                "height": _height(whole), "evergreen": bool(plant_models.CONIFERS.search(name)),
                "made": datetime.date.today().isoformat()}  # fmt: skip
        (where / f"{name}.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    finally:
        for c in made:
            (bpy.data.meshes if isinstance(c, bpy.types.Mesh) else bpy.data.images).remove(c)
    _ENTRIES.clear()
    return blend


def _version() -> str:
    from .ridge_core import __version__

    return __version__


# ---------------------------------------------------------------------- out of the library


def take(name, where=None) -> str:
    """The library's model brought into this Blender file (under its made-up kind's name).
    Returns that kind's name."""
    e = entry(name, where)
    if e is None:
        raise ValueError(f"The plant model library has no model called “{name}”")
    kind = lib_kind(name)
    if bpy.data.meshes.get(plant_models.mesh_names(kind)[0]) is not None:
        return kind
    want_m, want_i = set(_mesh_names(kind)), {n for n, _e in _image_names(kind)}
    with bpy.data.libraries.load(str(e["blend"]), link=False) as (src, dst):
        dst.meshes = [n for n in src.meshes if n in want_m]
        dst.images = [n for n in src.images if n in want_i]
    if bpy.data.meshes.get(plant_models.mesh_names(kind)[0]) is None:
        raise ValueError(f"“{name}” in the plant model library holds no model (its file may be damaged)")
    return kind


def drop(name) -> None:
    """The library model's own datablocks taken out of this file again; 0.33.1: its meshes kept while a
    species shows them (shared, not copied)."""
    from . import model_share

    kind = lib_kind(name)
    if not model_share.sharers(kind):
        for n in _mesh_names(kind):
            me = bpy.data.meshes.get(n)
            if me is not None:
                bpy.data.meshes.remove(me)
    for n, _end in _image_names(kind):
        img = bpy.data.images.get(n)
        if img is not None:
            bpy.data.images.remove(img)


def copy_kind(session, kind, t, evergreen=False, from_type="") -> dict:
    """Kind `kind`'s model (another species', or a library model's made-up kind) given to species
    t: 0.33.1, shared, not copied (model_share: its plants show kind's model at t's height), its
    pictures taken, the IFC told. Nothing is worked out or rendered again. Returns {"height",
    "spread" (project units), "triangles", "images"}."""
    from . import model_share
    from .ridge_core import plantmodels

    src_whole = bpy.data.meshes.get(plant_models.mesh_names(model_share.model_key(kind))[0])
    if src_whole is None:
        raise ValueError(f"{kind} has no Complex model to copy")
    sc = session.scale
    height = plantmodels.target_height(session.project, t)
    k = height * sc / max(_height(src_whole), 1e-9)
    model_share.share(t.Name, kind, from_type)
    key = model_share.model_key(t.Name)
    whole = bpy.data.meshes[plant_models.mesh_names(key)[0]]
    wood = bpy.data.meshes.get(plant_models.mesh_names(key)[1])
    pts = np.empty(len(whole.vertices) * 3)
    whole.vertices.foreach_get("co", pts)
    pts = pts.reshape(-1, 3) * k  # (at t's height: the model itself stays at its own)
    spread = float(np.max(np.hypot(pts[:, 0], pts[:, 1])) * 2 / sc) if len(pts) else 0.0
    try:
        lines = [ln * k / sc for ln in plant_models.plan_branches(wood)] if wood is not None else []
    except Exception as e:  # never silently: the outline alone
        ridge_log.caught(e, f"tracing {t.Name}'s branches in plan")
        lines = []
    plantmodels.set_model(session.project, t, height, spread, points=pts / sc, plan_lines=lines)
    session.ifc_dirty = True
    images = _take_pictures(session, kind, t)
    if evergreen:
        from types import SimpleNamespace

        plant_models._evergreen_from([SimpleNamespace(name="conifer", get=lambda *a: "")], session, t)
    return {"height": height, "spread": spread, "triangles": plant_models._triangles(whole), "images": images}


def _take_pictures(session, kind, t) -> int:
    """Kind's pictures as species t's: copied, kept beside the IFC (as a render keeps them), its
    Simple model's picture named in the IFC, its materials made."""
    from .ridge_core import plantmodels

    where = plant_looks.image_dir(session)
    n = 0
    for (src, end), (dst, _e) in zip(_image_names(kind), _image_names(t.Name), strict=True):
        img = bpy.data.images.get(src)
        old = bpy.data.images.get(dst)
        if img is None or not img.size[0]:
            continue
        new = img.copy()
        if old is not None:
            old.user_remap(new)
            bpy.data.images.remove(old)
        new.name = dst
        new.use_fake_user = True
        if end is not None and where is not None:
            where.mkdir(parents=True, exist_ok=True)
            # 0.33.1 (Fen 261206: the Ridge folder's size): one picture file a model, not a species: the
            # file kind's picture is in already, else one named for the library's model
            have = Path(bpy.path.abspath(img.filepath)) if img.filepath and not img.packed_file else None
            stem = kind[1:-1] if kind.startswith("⟪") and kind.endswith("⟫") else t.Name
            out = have if have is not None and have.exists() and have.parent == where else (
                where / f"{plant_looks._safe(stem)}{end}.png")  # fmt: skip
            try:
                if not out.exists():
                    new.save(filepath=str(out))
                if new.packed_file:
                    new.unpack(method="REMOVE")
                new.filepath = str(out)
                new.reload()
                if end == "":  # its Simple model's picture, named in the IFC (relative to it)
                    rel = out.relative_to(Path(session.project.path).parent).as_posix()
                    plantmodels.set_texture(session.project, t, rel)
            except (RuntimeError, ValueError, OSError) as e:  # never silently: the picture stays in the Blender file
                ridge_log.caught(e, f"keeping {t.Name}'s picture beside the IFC")
        n += 1
    for v in plant_looks.VARIANTS:
        if bpy.data.images.get(plant_looks.image_name(t.Name, v)) is not None:
            plant_looks._material(t.Name, v, refresh=True)
    return n


def give(session, type_guid, name, where=None, render=True) -> dict:
    """The library's model `name` given to a species. A model made by an older Ridge is worked on
    again first, from its own copy in the library, and kept (so it is only ever done once). Returns
    copy_kind's, with "remade": whether it was worked on again."""
    e = entry(name, where)
    if e is None:
        raise ValueError(f"The plant model library has no model called “{name}”")
    t = session.project.model.by_guid(type_guid)
    kind = take(name, where)
    try:
        if e["stale"]:
            tmp = bpy.data.objects.new(name, bpy.data.meshes[plant_models.mesh_names(kind)[0]])
            bpy.context.scene.collection.objects.link(tmp)
            try:
                bpy.context.view_layer.update()
                r = plant_models.use_selected(session, type_guid, [tmp], render=render)
            finally:
                bpy.data.objects.remove(tmp)
            put(session, t, name, where)
            return {"height": r["height"], "spread": r["spread"], "images": r["images"],
                    "triangles": plant_models._triangles(plant_models.model_mesh(t)), "remade": True}  # fmt: skip
        r = copy_kind(session, kind, t, evergreen=e["evergreen"])
    finally:
        drop(name)
    return {**r, "remade": False}
