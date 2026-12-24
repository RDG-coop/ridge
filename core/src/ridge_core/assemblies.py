"""Assemblies: named build-ups of material layers, shared by what uses them (0.26, Fen 261204).

"I'd like to have the hardscape setup be, rather than the 'layers' that's there now, a list of
preset sets, filterable like the plants, and then when you select one, you have the option to edit
it, push it to the database (maybe in the office folder)" ... "This would apply to the hardscape,
but also the planting areas (i.e. could have mulch, landscape fabric, etc.)".

**In the IFC** an assembly is an IFC type with IFC's own material layers (IfcMaterialLayerSet): an
IfcPavementType for hardscape, an IfcGeographicElementType for a planting area's ground. What uses
it is typed by it (IfcRelDefinesByType) and has no layers of its own, so it reads the type's:
editing the assembly changes everything in the project that uses it. Standard IFC: Bonsai's type
tools and any IFC viewer see the same thing. An element can still keep layers of its own.

**The office library** is a table beside the plant library's (Assemblies.csv, a row a layer): a
person can read it, Drive syncs it, and two people's additions don't collide. An edit stays in the
project; pushing it to the office library is a separate, deliberate act. Each assembly says where it
stands (status): Local, Office, Local changed, Office has newer."""

from __future__ import annotations

import csv
import datetime
import io
from pathlib import Path

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np

from . import hardscape, log, states
from .pset_cache import cached_pset

PSET = "Ridge_Assembly"
HARDSCAPE, PLANTING = "hardscape", "planting"
WALL, ROOF = "wall", "roof"  # 0.32 (Fen 261206): buildings from a scan, "Existing wall" and "Existing roof"
USES = {HARDSCAPE: "IfcPavementType", PLANTING: "IfcGeographicElementType", WALL: "IfcWallType", ROOF: "IfcSlabType"}
USE_NAMES = {HARDSCAPE: "Hardscape", PLANTING: "Planting", WALL: "Wall", ROOF: "Roof"}
FILE = "Assemblies.csv"
COLUMNS = ("Assembly", "Use", "Order", "Material", "ThicknessIn", "Updated")
LOCAL, OFFICE, CHANGED, NEWER, OFFICE_ONLY = (
    "Local",
    "Office",
    "Local, changed",
    "Office has newer",
    "In the office library",
)

# What goes on and into the ground of a planting (the hardscape materials are hardscape.MATERIALS)
PLANTING_MATERIALS = {
    "Mulch": {"category": "Organic", "rgb": (0.36, 0.25, 0.17), "pattern": "noise", "size": 0.08},
    "Wood chips": {"category": "Organic", "rgb": (0.62, 0.48, 0.32), "pattern": "noise", "size": 0.1},
    "Compost": {"category": "Organic", "rgb": (0.20, 0.15, 0.11), "pattern": "noise", "size": 0.05},
    "Landscape fabric": {"category": "Geotextile", "rgb": (0.15, 0.15, 0.16), "pattern": "noise", "size": 0.02},
    "Amended soil": {"category": "Soil", "rgb": (0.30, 0.22, 0.15), "pattern": "noise", "size": 0.06},
    "Topsoil": {"category": "Soil", "rgb": (0.26, 0.19, 0.13), "pattern": "noise", "size": 0.06},
    "Sand": {"category": "Aggregate", "rgb": (0.84, 0.77, 0.60), "pattern": "noise", "size": 0.03},
}
for _name, _info in PLANTING_MATERIALS.items():
    hardscape.MATERIALS.setdefault(_name, _info)

# Ridge's starter set (to be corrected to RDG's own details): name -> (use, layers top down, inches)
STARTER = {
    "Concrete walk": (HARDSCAPE, (("Concrete", 4.0), ("Gravel base", 4.0))),
    "Concrete drive": (HARDSCAPE, (("Concrete", 6.0), ("Gravel base", 8.0))),
    "Asphalt drive": (HARDSCAPE, (("Asphalt", 3.0), ("Gravel base", 8.0))),
    "Asphalt path": (HARDSCAPE, (("Asphalt", 2.0), ("Gravel base", 6.0))),
    "Unit pavers on sand": (HARDSCAPE, (("Pavers", 2.375), ("Bedding sand", 1.0), ("Gravel base", 6.0))),
    "Stone dust path": (HARDSCAPE, (("Stone dust", 3.0), ("Gravel base", 4.0))),
    "Gravel path": (HARDSCAPE, (("Gravel", 3.0), ("Gravel base", 4.0))),
    "Gravel drive": (HARDSCAPE, (("Gravel", 4.0), ("Gravel base", 8.0))),
    "Mulch 3 in": (PLANTING, (("Mulch", 3.0),)),
    "Mulch over fabric": (PLANTING, (("Mulch", 3.0), ("Landscape fabric", 0.05))),
    "Mulch over compost": (PLANTING, (("Mulch", 3.0), ("Compost", 2.0))),
    "Planting bed": (PLANTING, (("Mulch", 3.0), ("Amended soil", 12.0))),
    "Wood chip ring": (PLANTING, (("Wood chips", 4.0),)),
    # 0.105.42 (Fen 261223: "can ridge have it come preloaded with standard assemblies, even if its not connected to
    # an office folder? ... just propose a starter set and starter materials for now, and we can refine")
    "Bluestone on stone dust": (HARDSCAPE, (("Bluestone", 1.5), ("Stone dust", 1.0), ("Gravel base", 6.0))),
    "Bluestone on concrete": (
        HARDSCAPE,
        (("Bluestone", 1.5), ("Bedding sand", 1.0), ("Concrete", 4.0), ("Gravel base", 4.0)),
    ),  # fmt: skip
    "Brick on sand": (HARDSCAPE, (("Brick", 2.25), ("Bedding sand", 1.0), ("Gravel base", 6.0))),
    "Permeable pavers": (
        HARDSCAPE,
        (("Permeable pavers", 3.125), ("Crushed stone", 2.0), ("Open-graded base", 12.0)),
    ),
    "Crushed stone path": (HARDSCAPE, (("Crushed stone", 3.0), ("Gravel base", 4.0))),
    "Wood deck": (HARDSCAPE, (("Wood decking", 1.5),)),
    "Concrete steps": (HARDSCAPE, (("Concrete", 6.0), ("Gravel base", 6.0))),
    "Concrete wall 8 in": (WALL, (("Concrete", 8.0),)),
    "Concrete wall 12 in": (WALL, (("Concrete", 12.0),)),
    "Concrete block wall 8 in": (WALL, (("Concrete block", 8.0),)),
    "Segmental block wall": (WALL, (("Segmental block", 12.0), ("Crushed stone", 12.0))),
    "Dry-laid stone wall": (WALL, (("Fieldstone", 18.0), ("Crushed stone", 6.0))),
    "Mortared stone wall": (WALL, (("Fieldstone", 8.0), ("Concrete", 8.0))),
    "Granite block wall": (WALL, (("Granite", 12.0),)),
    "Timber wall": (WALL, (("Timber", 6.0),)),
    "Topsoil 6 in": (PLANTING, (("Topsoil", 6.0),)),
    "Lawn on topsoil": (PLANTING, (("Topsoil", 4.0),)),
}
STANDARD = "1"  # (0.105.42) which standard set a project has been given (Ridge_Project.StandardAssemblies)


class AssemblyError(ValueError):
    """Something about an assembly the person can put right (said plainly)."""


# ---------------------------------------------------------------------- in the project


def info(t) -> dict:
    p = cached_pset(t, PSET) or {}
    return {"Use": p.get("Use") or HARDSCAPE, "Source": p.get("Source") or "",
            "OfficeUpdated": p.get("OfficeUpdated") or "", "Changed": bool(p.get("Changed"))}  # fmt: skip


def all_assemblies(project, use=None) -> list:
    """The project's assemblies (IFC types carrying Ridge_Assembly), by name; of one use if given."""
    out = []
    for cls in set(USES.values()):
        for t in project.model.by_type(cls):
            p = cached_pset(t, PSET)
            if p and (use is None or p.get("Use") == use):
                out.append(t)
    return sorted(out, key=lambda t: (t.Name or "").lower())


def find(project, name, use=None):
    name = str(name or "").strip().lower()
    return next((t for t in all_assemblies(project, use) if (t.Name or "").strip().lower() == name), None)


def create(project, use, name, layers, source="", updated="") -> object:
    """A new assembly: its use, name and layers [(material, inches)], top down."""
    name = str(name or "").strip()
    if use not in USES:
        raise AssemblyError(f"An assembly is for {' or '.join(USES)}, not “{use}”")
    if not name:
        raise AssemblyError("An assembly needs a name")
    if find(project, name) is not None:
        raise AssemblyError(f"There is already an assembly called “{name}”")
    if not layers:
        raise AssemblyError("An assembly needs at least one layer")
    t = ifcopenshell.api.run("root.create_entity", project.model, ifc_class=USES[use], name=name)
    try:
        ifcopenshell.api.run("project.assign_declaration", project.model, definitions=[t],
                             relating_context=project.ifc_project)  # fmt: skip
    except Exception as e:  # (declared to the project where the API allows: a type needs no more than that)
        log.caught(e, "declaring an assembly to the project")
    hardscape.set_layers(project, t, layers)
    project.set_pset(
        t, PSET, {"Use": use, "Source": source or None, "OfficeUpdated": updated or None, "Changed": None}
    )
    return t


def layers(project, t) -> list:
    """[(material, inches)] top down."""
    return hardscape.layers(project, t)


def set_layers(project, t, new_layers) -> None:
    """The assembly's layers changed: everything typed by it reads them. Marked changed against the
    office library's copy, if it came from there."""
    if not new_layers:
        raise AssemblyError("An assembly needs at least one layer")
    users = users_of(project, t)
    hardscape.set_layers(project, t, new_layers)
    for el in users:  # (IFC keeps a usage of the type's layer set on each: pointed at the new set)
        _follow_type(project, el, t)
    if info(t)["Source"] == "office":
        project.set_pset(t, PSET, {"Changed": True})


def rename(project, t, name) -> None:
    name = str(name or "").strip()
    if not name:
        raise AssemblyError("An assembly needs a name")
    other = find(project, name)
    if other is not None and other != t:
        raise AssemblyError(f"There is already an assembly called “{name}”")
    t.Name = name
    project.set_pset(t, PSET, {"Source": None, "OfficeUpdated": None, "Changed": None})  # (another name: its own)


def thickness(project, t) -> float:
    """Its whole thickness, inches."""
    return float(sum(inches for _m, inches in layers(project, t)))


def inches_text(inches: float) -> str:
    v = round(float(inches), 3)
    return (f"{v:.3f}".rstrip("0").rstrip(".") or "0") + " in"


def summary(project, t) -> str:
    """ "8 in: Concrete 4 in / Gravel base 4 in" """
    lay = layers(project, t)
    return f"{inches_text(sum(i for _m, i in lay))}: " + " / ".join(f"{m} {inches_text(i)}" for m, i in lay)


def users_of(project, t) -> list:
    """The elements typed by the assembly."""
    return list(ifcopenshell.util.element.get_types(t)) if t is not None else []


def of(el):
    """The assembly an element uses, or None (layers of its own, or none)."""
    t = ifcopenshell.util.element.get_type(el)
    return t if t is not None and cached_pset(t, PSET) else None


def _drop_own_layers(project, el) -> None:
    m = project.model
    for rel in list(getattr(el, "HasAssociations", None) or ()):
        if not rel.is_a("IfcRelAssociatesMaterial"):
            continue
        mat = rel.RelatingMaterial
        ifcopenshell.api.run("material.unassign_material", m, products=[el])
        if mat.is_a("IfcMaterialLayerSetUsage"):
            mat = mat.ForLayerSet if not m.get_inverse(mat) else None
            if mat is None:
                continue
        elif m.get_inverse(mat):
            continue
        if mat.is_a("IfcMaterialLayerSet") and not m.get_inverse(mat):
            for layer in list(mat.MaterialLayers or ()):
                m.remove(layer)
            m.remove(mat)
        break


def _follow_type(project, el, t) -> None:
    """el reads its type's layers: any of its own are taken off."""
    _drop_own_layers(project, el)


def assign(project, el, t) -> None:
    """el uses the assembly: typed by it, with no layers of its own."""
    use = info(t)["Use"]
    want = {HARDSCAPE: "IfcPavement", WALL: "IfcWall", ROOF: "IfcRoof"}.get(use, "IfcGeographicElement")
    if not el.is_a(want) and not (use == HARDSCAPE and el.is_a("IfcStair")):  # (0.46: stairs are hardscape)
        raise AssemblyError(
            f"“{t.Name}” is a {USE_NAMES[use].lower()} assembly: it can't go on {el.Name or el.is_a()}"
        )
    _drop_own_layers(project, el)
    ifcopenshell.api.run("type.assign_type", project.model, related_objects=[el], relating_type=t,
                         should_map_representations=False)  # fmt: skip
    _drop_own_layers(project, el)  # (the API gives each a usage of the type's set: the type's is read)


def make_unique(project, el) -> list:
    """el keeps the layers it shows as its own and stops following its assembly. Returns them."""
    t = of(el)
    lay = layers(project, t) if t is not None else hardscape.layers(project, el)
    if t is not None:
        ifcopenshell.api.run("type.unassign_type", project.model, related_objects=[el])
    if lay:
        hardscape.set_layers(project, el, lay)
    return lay


def layers_of(project, el) -> list:
    """What an element is built of: its assembly's layers, else its own."""
    t = of(el)
    return layers(project, t) if t is not None else hardscape.layers(project, el)


def remove(project, t) -> int:
    """The assembly taken out of the project. What used it keeps its layers as its own. Returns how many did."""
    users = users_of(project, t)
    for el in users:
        make_unique(project, el)
    m = project.model
    mat = ifcopenshell.util.element.get_material(t, should_skip_usage=True)
    if mat is not None:
        ifcopenshell.api.run("material.unassign_material", m, products=[t])
        if mat.is_a("IfcMaterialLayerSet") and not m.get_inverse(mat):
            for layer in list(mat.MaterialLayers or ()):
                m.remove(layer)
            m.remove(mat)
    ifcopenshell.api.run("root.remove_product", m, product=t)
    return len(users)


def add_starter(project) -> int:
    """Ridge's starter assemblies the project doesn't have yet. Returns how many were added."""
    n = 0
    for name, (use, lay) in STARTER.items():
        if find(project, name) is None:
            create(project, use, name, lay)
            n += 1
    return n


def ensure_standard(project) -> int:
    """Ridge's standard assemblies given to a project that has not been given them (0.105.42, Fen 261223: "can
    ridge have it come preloaded with standard assemblies, even if its not connected to an office folder?"): those
    it does not have by name are added, once (the project remembers: one deleted since stays deleted). No office
    folder is needed. Returns how many were added (0: given before, or it had them all)."""
    root = project.model.by_type("IfcProject")[0]
    if str((cached_pset(root, "Ridge_Project") or {}).get("StandardAssemblies") or "") == STANDARD:
        return 0
    n = add_starter(project)
    project.set_pset(root, "Ridge_Project", {"StandardAssemblies": STANDARD})
    return n


# ---------------------------------------------------------------------- its cross-section


def section_rows(project, t_or_layers) -> list:
    """[(material, inches, (r, g, b))] top down, for drawing its cross-section."""
    lay = t_or_layers if isinstance(t_or_layers, (list, tuple)) else layers(project, t_or_layers)
    return [(m, float(i), tuple(hardscape.MATERIALS.get(m, {"rgb": (0.6, 0.6, 0.6)})["rgb"])) for m, i in lay]


def section_pixels(rows, width=220, height=120, thinnest=5) -> np.ndarray:
    """A cross-section as a picture ((height, width, 4) of 0 to 255, the top first): each layer a
    band of its color, as thick as its share of the whole (a film like a fabric still gets
    `thinnest` pixels, so it is seen), a dark line between layers, the ground it sits in at the sides."""
    out = np.zeros((height, width, 4), np.uint8)
    out[..., :3] = (96, 84, 70)  # the ground beside and under it
    out[..., 3] = 255
    if not rows:
        return out
    pad_x, pad_top, pad_bottom = width // 7, 4, height // 6
    room = height - pad_top - pad_bottom
    total = sum(i for _m, i, _c in rows) or 1.0
    px = [max(int(round(room * i / total)), thinnest) for _m, i, _c in rows]
    while sum(px) > room and max(px) > thinnest:
        px[int(np.argmax(px))] -= 1
    y = pad_top
    for (_m, _i, c), h in zip(rows, px):
        out[y : y + h, pad_x : width - pad_x, :3] = [round(v * 255) for v in c]
        out[y : y + 1, pad_x : width - pad_x, :3] = (40, 40, 40)
        y += h
    out[y : y + 1, pad_x : width - pad_x, :3] = (40, 40, 40)
    out[:pad_top, :, :3] = (214, 228, 240)  # the air above
    return out


# ---------------------------------------------------------------------- the office library


def library_folder():
    """The office library's folder (the plant library's), or None when none is set."""
    from . import plantlibrary

    f = plantlibrary.folder_setting()
    return Path(f) if f else None


class Library:
    """The office library's assemblies (Assemblies.csv in its folder): {name: {"use", "layers",
    "updated"}}."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.rows = {}
        self.load()

    def load(self) -> None:
        self.rows = {}
        if not self.path.exists():
            return
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                name = (r.get("Assembly") or "").strip()
                if not name or not (r.get("Material") or "").strip():
                    continue
                try:
                    inches, order = float(r.get("ThicknessIn") or 0), float(r.get("Order") or 0)
                except ValueError:
                    log.note(
                        f"Assemblies.csv: “{name}” has a thickness or an order that isn't a number: row left out"
                    )
                    continue
                a = self.rows.setdefault(name, {"use": (r.get("Use") or HARDSCAPE).strip().lower(), "layers": [],
                                                "updated": ""})  # fmt: skip
                a["layers"].append((order, r["Material"].strip(), inches))
                a["updated"] = max(a["updated"], (r.get("Updated") or "").strip())
        for a in self.rows.values():
            a["layers"] = [(m, i) for _o, m, i in sorted(a["layers"])]

    def names(self, use=None) -> list:
        return sorted((n for n, a in self.rows.items() if use is None or a["use"] == use), key=str.lower)

    def write(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(COLUMNS)
        for name in sorted(self.rows, key=str.lower):
            a = self.rows[name]
            for k, (m, i) in enumerate(a["layers"], 1):
                w.writerow([name, a["use"], k, m, f"{float(i):g}", a["updated"]])
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(buf.getvalue(), encoding="utf-8")
        tmp.replace(self.path)


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def status(project, t, lib: Library | None) -> str:
    """Where a project's assembly stands against the office library (one of the tags above)."""
    i = info(t)
    row = lib.rows.get(t.Name) if lib is not None else None
    if i["Source"] != "office" or row is None:
        return LOCAL
    if i["Changed"]:
        return CHANGED
    if row["updated"] > i["OfficeUpdated"]:
        return NEWER
    return OFFICE


def push(project, t, lib: Library) -> str:
    """The project's assembly written to the office library (over the office's of that name: the
    apps ask twice first). Returns what to say."""
    lib.load()  # (a colleague may have written since)
    had = t.Name in lib.rows
    stamp = _stamp()
    lib.rows[t.Name] = {"use": info(t)["Use"], "layers": list(layers(project, t)), "updated": stamp}
    lib.write()
    project.set_pset(t, PSET, {"Source": "office", "OfficeUpdated": stamp, "Changed": None})
    return f"“{t.Name}” {'replaced' if had else 'added'} in the office library"


def pull(project, lib: Library, name) -> object:
    """The office library's assembly brought into the project (over the project's of that name).
    Returns it."""
    lib.load()
    row = lib.rows.get(name)
    if row is None:
        raise AssemblyError(f"The office library has no assembly called “{name}”")
    t = find(project, name)
    if t is None:
        return create(project, row["use"], name, row["layers"], source="office", updated=row["updated"])
    set_layers(project, t, row["layers"])
    project.set_pset(
        t, PSET, {"Use": row["use"], "Source": "office", "OfficeUpdated": row["updated"], "Changed": None}
    )
    return t


def newer(project, lib: Library) -> list:
    """The names of the project's assemblies the office library has a newer copy of."""
    return [t.Name for t in all_assemblies(project) if status(project, t, lib) == NEWER]


# ---------------------------------------------------------------------- the ground round a plant
# 0.26 (Fen 261204): "each tree would have the option to have a mulch ring ... trees, shrubs, etc
# under plantings could be linked to them with a radius around them". A plant type (Trees), a
# species or one plant names a planting assembly and a radius; a plant takes its own, else its
# species', else its type's. The rings are worked out, never stored: where rings of one assembly
# overlap they count once, and inside a Planting Area the area's own ground wins.
GROUND = "Ridge_GroundTreatment"  # on a species (its plants take it) or on one plant
NONE = "(none)"  # a species or a plant that takes no ring although its type gives one


def _type_grounds(project) -> dict:
    import json

    raw = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("GroundTreatment")
    try:
        return dict(json.loads(raw)) if raw else {}
    except (ValueError, TypeError):
        return {}


def ground_of(project, target) -> tuple:
    """(assembly name or "", radius, where from: "own", "species", "type" or "") for a plant, a
    species (an IFC type) or a plant type's name ("Tree")."""
    from . import plants

    if isinstance(target, str):
        d = _type_grounds(project).get(target) or {}
        name = str(d.get("assembly") or "")
        return (name, float(d.get("radius") or 0.0), "type" if name else "")
    species = target if target.is_a("IfcTypeObject") else ifcopenshell.util.element.get_type(target)
    kind = plants.plant_type(species) if species is not None else ""
    steps = []
    if not target.is_a("IfcTypeObject"):
        steps.append((cached_pset(target, GROUND, should_inherit=False) or {}, "own"))
    if species is not None:
        steps.append((cached_pset(species, GROUND) or {}, "species" if not target.is_a("IfcTypeObject") else "own"))
    base_name, base_r, _w = ground_of(project, kind) if kind else ("", 0.0, "")
    name, radius, where = base_name, base_r, ("type" if base_name else "")
    for p, w in reversed(steps):  # (the species' over the type's, the plant's own over both)
        if p.get("Assembly"):
            name, where = str(p["Assembly"]), w
        if p.get("Radius") is not None:
            radius = float(p["Radius"])
            where = w if name else where
    if name == NONE:
        return ("", 0.0, where)
    return (name, radius, where)


def set_ground(project, target, assembly=..., radius=...) -> None:
    """The ground treatment of a plant, a species or a plant type ("Tree"): its planting assembly's
    name ("" for what it would take anyway; NONE for no ring) and/or its radius (project units;
    None for what it would take anyway)."""
    import json

    if assembly not in (..., "", None, NONE) and find(project, assembly, PLANTING) is None:
        raise AssemblyError(f"There is no planting assembly called “{assembly}”")
    if radius not in (..., None) and float(radius) < 0:
        raise AssemblyError("A radius can't be less than 0")
    if isinstance(target, str):
        d = _type_grounds(project)
        e = dict(d.get(target) or {})
        if assembly is not ...:
            e["assembly"] = "" if assembly in (None, NONE) else str(assembly)
        if radius is not ...:
            e["radius"] = float(radius or 0.0)
        if e.get("assembly"):
            d[target] = e
        else:
            d.pop(target, None)
        project.set_pset(project.ifc_project, "Ridge_Project", {"GroundTreatment": json.dumps(d) if d else None})
        return
    props = {}
    if assembly is not ...:
        props["Assembly"] = str(assembly) if assembly else None
    if radius is not ...:
        props["Radius"] = None if radius is None else float(radius)
    project.set_pset(target, GROUND, props)


def ground_rings(project, sid) -> dict:
    """{assembly name: shapely geometry (local plan)} of the ground treated round the plants shown
    in state sid: every plant's ring, merged an assembly, less the Planting Areas."""
    import shapely

    from . import plantareas, plants

    by = {}
    for t in plants.species_types(project).values():
        name, r, _w = ground_of(project, t)
        for el in plants.plants_of(project, t, sid):
            n_el, r_el = name, r
            if cached_pset(el, GROUND, should_inherit=False):
                n_el, r_el, _w = ground_of(project, el)
            if not n_el or r_el <= 0 or find(project, n_el, PLANTING) is None:
                continue
            x, y, _z = states.position(project, el, sid)
            by.setdefault(n_el, []).append(shapely.Point(x, y).buffer(r_el, quad_segs=12))
    if not by:
        return {}
    areas = [plantareas.outline(a) for a in plantareas.elements(project, sid)]
    areas = [a for a in areas if a is not None and not a.is_empty]
    areas = shapely.union_all(areas) if areas else None
    out = {}
    for name, rings in by.items():
        g = shapely.union_all(rings)
        if areas is not None and not areas.is_empty:
            g = g.difference(areas)
        if not g.is_empty:
            out[name] = g
    return out


def ground_colour(project, name) -> tuple:
    """(r, g, b) 0 to 1 of a ground assembly's top layer: what its rings are drawn in."""
    rows = section_rows(project, find(project, name, PLANTING))
    return tuple(rows[0][2]) if rows else (0.45, 0.33, 0.22)


def ground_meshes(project, sid, spacing: float = 2.0, lift: float = 0.05) -> dict:
    """{assembly name: (points (n, 3) local, on the graded ground and `lift` above it; triangles
    (m, 3); (r, g, b))}: the treated ground as a surface an app can draw. Worked out from the
    rings and the terrain each time, never stored (principle 9)."""
    import shapely

    from .sampling import GradeSampler

    out = {}
    rings = ground_rings(project, sid)
    if not rings:
        return out
    sampler = GradeSampler(project, sid)
    for name, g in sorted(rings.items()):
        g = shapely.segmentize(g, spacing)
        x0, y0, x1, y1 = g.bounds
        gx, gy = np.meshgrid(np.arange(x0, x1 + spacing, spacing), np.arange(y0, y1 + spacing, spacing))
        inner = shapely.points(np.column_stack([gx.ravel(), gy.ravel()]))
        inner = inner[shapely.contains(g.buffer(-spacing / 4), inner)]
        pts = np.vstack([shapely.get_coordinates(g), shapely.get_coordinates(inner).reshape(-1, 2)])
        pts = np.unique(np.round(pts, 4), axis=0)
        if len(pts) < 3:
            continue
        tris = shapely.delaunay_triangles(shapely.multipoints(pts))
        tris = [t for t in tris.geoms if g.buffer(1e-6).contains(t.centroid)]
        if not tris:
            continue
        index = {tuple(q): k for k, q in enumerate(map(tuple, pts))}
        faces = np.array(
            [[index[tuple(np.round(c, 4))] for c in np.asarray(t.exterior.coords)[:3]] for t in tris], int
        )
        z = np.asarray(sampler.sample(pts), float)
        z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
        out[name] = (np.column_stack([pts, z + lift]), faces, ground_colour(project, name))
    return out


def ground_quantities(project, sid) -> list:
    """[{"assembly", "area" (project units squared), "layers": [(material, inches, volume in
    project units cubed)]}] of the ground treated round the plants."""
    ft = hardscape._ft(project)
    out = []
    for name, g in sorted(ground_rings(project, sid).items()):
        t = find(project, name, PLANTING)
        lay = [(m, i, g.area * i * hardscape.INCH * ft) for m, i in layers(project, t)]
        out.append({"assembly": name, "area": float(g.area), "layers": lay})
    return out


def ground_said(project, sid) -> list:
    """The quantities in lines for a panel: "Mulch 3 in: 1,240 sq ft; Mulch 11.5 cu yd"."""
    ft = hardscape._ft(project)
    out = []
    for q in ground_quantities(project, sid):
        vols = "; ".join(f"{m} {v / ft**3 / 27.0:,.1f} cu yd" for m, _i, v in q["layers"])
        out.append(f"{q['assembly']}: {q['area'] / ft**2:,.0f} sq ft; {vols}")
    return out
