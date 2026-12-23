"""Architects' IFC buildings, linked (0.46, Fen 261210: "an IFC Import into structures to import IFC files of
buildings that come from outside architects ... would this come in as one block in Blender that I can move up and down
as one building? If they have more detail than I need can there a layers control that can turn off some layers?";
17:36: "love the linked file, go with that ... might be better if ridge can read the IFCs vis settings").

A linked model is an IfcBuilding of Ridge's project (so it is a row of Structures, with its eye) holding a reference
to the architect's file (IfcDocumentReference, relative to the project's folder) and, in Ridge_LinkedModel, where it
goes and which of its layers are hidden. Nothing of the architect's model is copied into Ridge's IFC: it is read from
their file each time it is drawn (and remembered while the file is unchanged), so a new version from the architect is
taken in by pointing Ridge at it again.

* **Where it goes**: where its own IfcMapConversion puts it on the map (its eastings, northings, height, rotation and
  scale) when it has one; else at the project's centre, said. Then moved by Shift east / north / up and turned by
  Turn, as a whole.
* **Its layers**: the CAD-style presentation layers the architect's software wrote (IfcPresentationLayerAssignment);
  one hidden in their file (IfcPresentationLayerWithStyle, LayerOn false) starts hidden here. A model with no layers
  is listed by its kinds of element (Walls, Slabs …). Each layer's eye in Ridge is Ridge's own; their file is never
  changed.

Both apps draw it as they draw any building (fromscan.shapes, fromscan.footprint): Blender as its parts, QGIS as its
outline."""

from __future__ import annotations

import json
import math
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import numpy as np
import shapely

from . import log
from .pset_cache import cached_pset
from .util import from_rel, portable_rel

PSET = "Ridge_LinkedModel"
DEFAULTS = {"ShiftX": 0.0, "ShiftY": 0.0, "ShiftZ": 0.0, "Scale": 1.0, "Rotation": 0.0}  # (0.71.0: Scale)
_READ: dict = {}  # (path, size, mtime) -> what was read (read's dict)


class LinkError(ValueError):
    """Something a person can fix (no such file, not an IFC)."""


def is_linked(b) -> bool:
    return bool(cached_pset(b, PSET))


def links(project) -> list:
    return [b for b in project.model.by_type("IfcBuilding") if is_linked(b)]


def params(b) -> dict:
    p = cached_pset(b, PSET) or {}
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        if p.get(k) is not None:
            out[k] = float(p[k])
    out["hidden"] = set(json.loads(p.get("Hidden") or "[]"))
    out["shown"] = set(json.loads(p.get("Shown") or "[]"))  # (layers hidden in their file, shown here)
    out["RelativePath"] = p.get("RelativePath") or ""
    out["FileName"] = p.get("FileName") or ""
    out["skip"] = set(json.loads(p.get("Skip") or "[]"))  # (0.94.0: elements brought in as Ridge's own, not drawn)
    out["removed"] = set(json.loads(p.get("Removed") or "[]"))  # (0.105.35: parts taken out here, by their ids there)
    return out


def _relative(project, path: Path) -> str:
    if project.path is None:
        return str(path)
    try:
        return portable_rel(path, Path(project.path).parent)
    except ValueError:  # (another drive)
        return str(path)


def link(project, path, name: str = "") -> object:
    """Link an architect's IFC: an IfcBuilding of this project pointing at it. Returns it."""
    path = Path(path).resolve()
    if not path.is_file():
        raise LinkError(f"{path} is not a file")
    if path.suffix.lower() != ".ifc":
        raise LinkError(f"{path.name} isn't an IFC file")
    read(project, path)  # (refused here, in words, when it can't be read)
    m = project.model
    b = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuilding", name=name or path.stem)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[b], relating_object=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=b)
    rel = _relative(project, path)
    project.set_pset(b, PSET, {"FileName": path.name, "RelativePath": rel, **DEFAULTS, "Hidden": "[]",
                               "Shown": "[]"})  # fmt: skip
    ref = m.createIfcDocumentReference(rel, None, path.name, "Linked architect's model (read only)", None)
    m.createIfcRelAssociatesDocument(ifcopenshell.guid.new(), None, "Ridge linked model", None, [b], ref)
    return b


def locate(project, b) -> Path | None:
    """The linked file on this computer, or None."""
    p = params(b)
    rel = p["RelativePath"]
    if not rel:
        return None
    path = Path(rel)
    if not path.is_absolute() and project.path is not None:
        path = from_rel(Path(project.path).parent, rel)  # (0.105.37: either kind of slash)
    return path if path.is_file() else None


def set_param(project, b, key, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    project.set_pset(b, PSET, {key: float(value)})


def set_layer_shown(project, b, layer: str, on: bool) -> None:
    p = params(b)
    hidden, shown = set(p["hidden"]), set(p["shown"])
    (hidden.discard if on else hidden.add)(layer)
    (shown.add if on else shown.discard)(layer)
    project.set_pset(b, PSET, {"Hidden": json.dumps(sorted(hidden)), "Shown": json.dumps(sorted(shown))})


# ---------- reading the architect's file


def _unit_m(model, kind="LENGTHUNIT") -> float:
    import ifcopenshell.util.unit

    try:
        return float(ifcopenshell.util.unit.calculate_unit_scale(model, kind))
    except Exception:
        return 1.0


def _map_conversion(model):
    """Its map conversion: IFC4's IfcMapConversion, or in an IFC2X3 file (Revit's, Fen 261215: "Entity with name
    'IfcMapConversion' not found in schema 'IFC2X3'") the same values in ePSet_MapConversion on its project or site,
    the way buildingSMART gives for IFC2X3; None when it has neither."""
    try:
        for mc in model.by_type("IfcMapConversion"):
            return mc
    except RuntimeError:  # (an IFC2X3 file: the entity isn't in its schema)
        pass
    import types

    import ifcopenshell.util.element

    for el in [*model.by_type("IfcProject"), *model.by_type("IfcSite")]:
        p = ifcopenshell.util.element.get_pset(el, "ePSet_MapConversion")
        if not p or p.get("Eastings") is None or p.get("Northings") is None:
            continue
        return types.SimpleNamespace(
            Eastings=p["Eastings"], Northings=p["Northings"], OrthogonalHeight=p.get("OrthogonalHeight"),
            XAxisAbscissa=p.get("XAxisAbscissa"), XAxisOrdinate=p.get("XAxisOrdinate"), Scale=p.get("Scale"),
            TargetCRS=None)  # fmt: skip
    return None


def _layers_of(model) -> tuple[dict, dict]:
    """({product GlobalId: layer name}, {layer name: on in their file})."""
    of_rep, on = {}, {}
    for la in model.by_type("IfcPresentationLayerAssignment"):
        name = la.Name or "Layer"
        on[name] = bool(getattr(la, "LayerOn", True)) if la.is_a("IfcPresentationLayerWithStyle") else True
        for item in la.AssignedItems or ():
            of_rep[item.id()] = name
    out = {}
    for el in model.by_type("IfcProduct"):
        rep = getattr(el, "Representation", None)
        if rep is None:
            continue
        for r in rep.Representations:
            name = of_rep.get(r.id()) or next((of_rep[i.id()] for i in r.Items if i.id() in of_rep), None)
            if name:
                out[el.GlobalId] = name
                break
    return out, on


def _kind_name(el) -> str:
    cls = el.is_a()
    name = cls[3:] if cls.startswith("Ifc") else cls
    if name.endswith("StandardCase"):
        name = name[: -len("StandardCase")]
    return name + ("es" if name.endswith(("s", "ch", "sh")) else "s")


def read(project, path) -> dict:
    """What a linked file holds, remembered while it is unchanged: {"layers": {name: on in their file}, "parts":
    [{guid, name, layer, verts (n, 3) in their model's map units or metres, faces}], "placed": bool, "note": str}."""
    import ifcopenshell.geom

    path = Path(path)
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime)
    if key in _READ:
        return _READ[key]
    try:
        model = ifcopenshell.open(str(path))
    except Exception as e:
        raise LinkError(f"{path.name} couldn't be read as an IFC: {e}") from e
    by_layer, on = _layers_of(model)
    gs = ifcopenshell.geom.settings()
    gs.set("use-world-coords", True)
    parts, kinds, failed = [], {}, 0
    names: dict = {}  # (0.73.0) a surface style's own name, by its rendering's id
    for el in model.by_type("IfcElement"):
        if el.Representation is None or el.is_a("IfcOpeningElement"):
            continue
        try:
            g = ifcopenshell.geom.create_shape(gs, el).geometry
        except Exception:
            failed += 1
            continue
        v = np.asarray(g.verts, float).reshape(-1, 3)
        f = np.asarray(g.faces, int).reshape(-1, 3)
        if not len(f):
            continue
        layer = by_layer.get(el.GlobalId)
        if layer is None:
            layer = _kind_name(el)
            kinds[layer] = True
        styles, ids = _styles(model, g, len(f), names)
        parts.append({"guid": el.GlobalId, "name": el.Name or el.is_a(), "layer": layer, "verts": v, "faces": f,
                      "styles": styles, "style_ids": ids})  # fmt: skip
    layers = dict(on)
    layers.update({k: True for k in kinds if k not in layers})
    layers = {k: layers[k] for k in sorted(layers) if any(p["layer"] == k for p in parts)}
    mc = _map_conversion(model)
    note = "" if mc is not None else "It has no position on the map in it: placed at the project's centre"
    if failed:
        note = (note + "; " if note else "") + f"{failed} of its elements couldn't be drawn"
    out = {"layers": layers, "parts": parts, "placed": mc is not None, "note": note, "map": _map_of(model, mc)}
    if len(_READ) > 4:
        _READ.clear()
    _READ[key] = out
    return out


def _styles(model, g, n_faces, names) -> tuple:
    """(0.73.0, Fen 261215: "the IFC import doesnt preserve materials, window transparency, etc. When I import into
    Bonsai it does"): a part's surface styles as IfcOpenShell gives them with its shape: ([(name, (r, g, b, a))],
    style index of each face (n_faces,)). a: 1 less the style's transparency (the glass's 0.75: a 0.25)."""
    out = []
    for mt in getattr(g, "materials", None) or ():
        try:
            d = mt.diffuse
            rgb = (float(d.r()), float(d.g()), float(d.b()))
        except Exception:  # noqa: BLE001 (no colour said: Ridge's own grey)
            rgb = (0.7, 0.7, 0.7)
        t = float(getattr(mt, "transparency", 0.0) or 0.0)
        if not np.isfinite(t):
            t = 0.0
        out.append((_style_name(model, mt, names), (*rgb, max(0.05, 1.0 - t))))
    ids = np.asarray(getattr(g, "material_ids", None) or (), np.int64)
    if len(ids) != n_faces or not out:
        ids = np.zeros(n_faces, np.int64)
    return out, np.clip(ids, 0, max(len(out) - 1, 0))


def _style_name(model, mt, names) -> str:
    """Its IfcSurfaceStyle's name (the architect's material name), else what IfcOpenShell calls it."""
    raw = str(getattr(mt, "name", "") or "")
    try:
        sid = int(raw.rsplit("-", 1)[1])
    except (IndexError, ValueError):
        return raw or "Material"
    if sid not in names:
        name = ""
        try:
            for inv in model.get_inverse(model.by_id(sid)):
                if inv.is_a("IfcSurfaceStyle") and inv.Name:
                    name = inv.Name
                    break
        except RuntimeError:
            pass
        names[sid] = name or raw
    return names[sid]


def _map_of(model, mc) -> dict | None:
    """Its map conversion in metres: eastings, northings, height, the x axis's angle, scale."""
    if mc is None:
        return None
    unit = _unit_m(model)
    crs = getattr(mc, "TargetCRS", None)
    mu = getattr(crs, "MapUnit", None) if crs is not None else None
    map_m = unit
    if mu is not None:
        try:
            if mu.is_a("IfcSIUnit"):
                import ifcopenshell.util.unit

                map_m = float(ifcopenshell.util.unit.get_prefix_multiplier(mu.Prefix)) if mu.Prefix else 1.0
            elif mu.is_a("IfcConversionBasedUnit"):
                map_m = float(mu.ConversionFactor.ValueComponent.wrappedValue)
        except Exception as e:  # (said in the log; their model's own unit used)
            log.caught(e, "reading a linked model's map unit")
    a = float(mc.XAxisAbscissa or 1.0)
    o = float(mc.XAxisOrdinate or 0.0)
    # 0.94.0: Scale turns the model's own units into the map's (buildingSMART's files in millimetres: Scale 0.001 to
    # a map in metres); the points read are in metres already, so that change of unit is taken back out of it. With
    # no Scale, 1 (as before)
    scale = float(mc.Scale) * map_m / unit if mc.Scale else 1.0
    return {"e": float(mc.Eastings) * map_m, "n": float(mc.Northings) * map_m,
            "h": float(mc.OrthogonalHeight or 0.0) * map_m, "angle": math.atan2(o, a), "scale": scale}  # fmt: skip


# ---------- placed in Ridge's project


def _to_local(project, b, verts_m, info) -> np.ndarray:
    """Their model's points (metres, their coordinates) as Ridge's local ones (project units), placed and moved."""
    p = params(b)
    ru = project.length_unit.metres
    v = np.asarray(verts_m, float)
    mp = info.get("map")
    if mp is not None:
        c, s = math.cos(mp["angle"]), math.sin(mp["angle"])
        x = mp["scale"] * (c * v[:, 0] - s * v[:, 1]) + mp["e"]
        y = mp["scale"] * (s * v[:, 0] + c * v[:, 1]) + mp["n"]
        z = v[:, 2] + mp["h"]
        oe, on, oh = project.origin
        x, y, z = x / ru - oe, y / ru - on, z / ru - oh
    else:
        x, y, z = v[:, 0] / ru, v[:, 1] / ru, v[:, 2] / ru
    # 0.71.0 (Fen 261215: "It appears to come in about 3x too large ... can you add a "scale" input"): scaled about
    # its own origin (where its map position puts it, or the project's centre), before it is turned and moved
    k = float(p.get("Scale") or 1.0)
    if k != 1.0:
        o = _to_local_origin(project, info)
        x, y, z = o[0] + (x - o[0]) * k, o[1] + (y - o[1]) * k, o[2] + (z - o[2]) * k
    t = math.radians(p["Rotation"])
    c, s = math.cos(t), math.sin(t)
    xr, yr = c * x - s * y, s * x + c * y
    return np.column_stack([xr + p["ShiftX"], yr + p["ShiftY"], z + p["ShiftZ"]])


def _to_local_origin(project, info) -> tuple:
    """Where their model's own origin lands in Ridge's local coordinates (before Shift and Turn)."""
    mp = info.get("map")
    if mp is None:
        return (0.0, 0.0, 0.0)
    ru = project.length_unit.metres
    oe, on, oh = project.origin
    return (mp["e"] / ru - oe, mp["n"] / ru - on, mp["h"] / ru - oh)


def to_property_centre(project, b, grade) -> str:
    """Moved so its middle is the property's (0.70.0, Fen 261215: "an option under anthro structures to locate the
    building to the center of the property"), and, when its file has no map position, its level 0 on the ground
    there (grade: a sampler). Its Rotation kept. Returns what was done, in words; ValueError when there is no
    property boundary or nothing of it to place."""
    from . import fromscan, workarea

    prop, _name = workarea.property_outline(project)
    foot = fromscan.footprint(project, b)
    if foot is None or foot.is_empty:
        raise ValueError("Nothing of it is drawn to place (its layers are all hidden, or its file isn't found)")
    p = params(b)
    target = prop.centroid if prop.contains(prop.centroid) else prop.representative_point()
    here = foot.centroid
    shift = {"ShiftX": p["ShiftX"] + target.x - here.x, "ShiftY": p["ShiftY"] + target.y - here.y}
    path = locate(project, b)
    placed = path is not None and read(project, path)["placed"]
    if not placed:
        z0 = float(_to_local(project, b, np.zeros((1, 3)), {"map": None})[0, 2])
        g = float(np.asarray(grade.sample(np.array([[target.x, target.y]])), float)[0])
        if np.isfinite(g):
            shift["ShiftZ"] = p["ShiftZ"] + g - z0
    project.set_pset(b, PSET, {k: float(v) for k, v in shift.items()})
    return "Put at the property's centre" + ("" if placed else ", its level 0 on the ground there")


def layer_shown(b, layer: str, on_in_file: bool) -> bool:
    p = params(b)
    if layer in p["hidden"]:
        return False
    if layer in p["shown"]:
        return True
    return bool(on_in_file)


def shapes(project, b) -> list[dict]:
    """Its parts on the layers shown, in Ridge's local coordinates (fromscan.shapes' form; kind "other")."""
    path = locate(project, b)
    if path is None:
        return []
    try:
        info = read(project, path)
    except LinkError as e:
        log.note(str(e))
        return []
    out = []
    skip, removed = params(b)["skip"], params(b)["removed"]
    for part in info["parts"]:
        if part["guid"] in skip or not layer_shown(b, part["layer"], info["layers"].get(part["layer"], True)):
            continue
        if part["guid"] in removed:  # (0.105.35: taken out here; it stays out when their file is read again)
            continue
        v = _to_local(project, b, part["verts"], info)
        out.append({"guid": part["guid"], "name": part["name"], "kind": "other", "verts": v,
                    "faces": part["faces"].tolist(), "styles": part.get("styles") or [],
                    "style_ids": part.get("style_ids")})  # fmt: skip
    return out


def remove_parts(project, b, guids) -> int:
    """Parts of a linked model taken out here (0.105.35, Fen 261223: "the ability to delete specific structures
    elements"; "If an IFC is refreshed, that portion of the IFC should stay deleted"): their file is never changed;
    their ids in it are kept with the link, and a part whose id is kept is not drawn, however often the file is
    read again. (A part the architect deletes and draws again has a new id there: it comes back.) Returns how many
    more are out now."""
    was = params(b)["removed"]
    now = was | {str(g) for g in guids if g}
    if now == was:
        return 0
    project.set_pset(b, PSET, {"Removed": json.dumps(sorted(now))})
    return len(now) - len(was)


def restore_parts(project, b) -> int:
    """Every part taken out here drawn again. Returns how many were out."""
    n = len(params(b)["removed"])
    if n:
        project.set_pset(b, PSET, {"Removed": None})
    return n


def footprint(project, b):
    """Its outline in plan (local): its shown parts' plan outlines joined."""
    hulls = []
    for part in shapes(project, b):
        pts = np.asarray(part["verts"], float)[:, :2]
        if len(pts) >= 3:
            h = shapely.MultiPoint(pts).convex_hull
            if h.geom_type == "Polygon":
                hulls.append(h)
    if not hulls:
        return None
    # (0.105.39: every piece of it, apart where its parts are apart; it was the largest piece alone, so a garage or
    # a deck apart from the house had no outline)
    return shapely.union_all(hulls)


def standing(project, b, ground, below):
    """Where it stands, in plan (0.105.14: the snow lies up to its walls, not up to its eaves; 0.105.15, Fen 261222:
    "it is running across the whole terrain under the house": a house on piers stands on all its floor, not on its
    piers alone): everything of it lower than `below` above the ground (its walls' feet, floors, piers, steps; not
    its roofs and eaves), each part's points there outlined, joined, what they enclose filled. None when nothing of
    it is that low."""
    hulls = []
    for part in shapes(project, b):
        v = np.asarray(part["verts"], float)
        low = v[v[:, 2] <= ground + below][:, :2] if len(v) else v
        if len(low) >= 3:
            h = shapely.MultiPoint(low).convex_hull
            if h.geom_type == "Polygon":
                hulls.append(h)
    if not hulls:
        return None
    u = shapely.union_all(hulls)
    whole = [shapely.Polygon(q.exterior) for q in shapely.get_parts(u) if q.geom_type == "Polygon"]
    return shapely.union_all(whole) if whole else None


def layer_rows(project, b) -> list[tuple[str, int, bool]]:
    """[(layer, how many elements, shown)] of the linked file."""
    path = locate(project, b)
    if path is None:
        return []
    info = read(project, path)
    skip = params(b)["skip"]
    out = []
    for name, on in info["layers"].items():
        n = sum(1 for q in info["parts"] if q["layer"] == name and q["guid"] not in skip)
        if n:
            out.append((name, n, layer_shown(b, name, on)))
    return out


def said(project, b) -> list[str]:
    """Lines about the link: the file, found or not, how it is placed."""
    p = params(b)
    path = locate(project, b)
    if path is None:
        return [f"Linked to {p['FileName'] or p['RelativePath']}: not found on this computer (put it back beside the "
                "project, or link it again)"]  # fmt: skip
    info = read(project, path)
    n, k = len(info["parts"]), len(info["layers"])
    out = [f"Linked to {path.name}: {n} elements on {k} layers; never changed here"]
    gone = len(p["removed"])
    if gone:  # (0.105.35)
        out.append(f"{gone} of its parts taken out here (they stay out when its file is read again): Put back "
                   "removed parts draws them again")  # fmt: skip
    out.append("Placed where its map position puts it" if info["placed"] else info["note"] or "")
    if info["placed"] and info["note"]:
        out.append(info["note"])
    return [x for x in out if x]
