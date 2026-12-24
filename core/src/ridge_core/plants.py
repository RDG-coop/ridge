"""Plants: species as IfcGeographicElementType (VEGETATION), plants as instances.

Geometry is defined once per species as representation maps on the type
(a low-poly proxy body and a plan symbol). Each plant references them through
mapped items with its own placement, so 100 trees of one species store one
geometry. XY is authored; Z is derived from finished grade.

Standard Pset_VegetationCommon holds BotanicalName / LocalName; everything
else is in Ridge_PlantType and Ridge_Plant.
"""

from __future__ import annotations

import weakref

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np

from .project import Chunk, RidgeProject
from .pset_cache import cached_pset
from .util import fingerprint

# Placeholder mature sizes (ft) until the plant library exists.
DEFAULT_SIZES = {
    "oak": (60, 50, "round"),
    "pine": (50, 25, "cone"),
    "pear": (25, 20, "round"),
    "mulberry": (30, 30, "round"),
    "dogwood": (20, 20, "round"),
}


def _proxy_mesh(height, spread, form, segs=10, rings=6):
    """Trunk prism plus crown (ellipsoid or cone). Returns (points, triangles)."""
    pts, tris = [], []
    tr, th = max(spread * 0.03, 0.4), height * 0.35
    base = len(pts)
    for k in range(segs):
        a = 2 * np.pi * k / segs
        pts += [(tr * np.cos(a), tr * np.sin(a), 0.0), (tr * np.cos(a), tr * np.sin(a), th)]
    for k in range(segs):
        i0, i1 = base + 2 * k, base + 2 * ((k + 1) % segs)
        tris += [(i0, i1, i0 + 1), (i1, i1 + 1, i0 + 1)]
    r = spread / 2
    if form == "cone":
        c0 = len(pts)
        for k in range(segs):
            a = 2 * np.pi * k / segs
            pts.append((r * np.cos(a), r * np.sin(a), th * 0.6))
        apex = len(pts)
        pts.append((0, 0, height))
        bottom = len(pts)
        pts.append((0, 0, th * 0.6))
        for k in range(segs):
            a, b = c0 + k, c0 + (k + 1) % segs
            tris += [(a, b, apex), (b, a, bottom)]
    else:
        cz, rz = th + (height - th) / 2, (height - th) / 2
        top = len(pts)
        pts.append((0, 0, cz + rz))
        ring0 = len(pts)
        for i in range(1, rings):
            phi = np.pi * i / rings
            for k in range(segs):
                a = 2 * np.pi * k / segs
                pts.append((r * np.sin(phi) * np.cos(a), r * np.sin(phi) * np.sin(a), cz + rz * np.cos(phi)))
        bot = len(pts)
        pts.append((0, 0, cz - rz))
        for k in range(segs):
            tris.append((top, ring0 + k, ring0 + (k + 1) % segs))
        for i in range(rings - 2):
            r0, r1 = ring0 + i * segs, ring0 + (i + 1) * segs
            for k in range(segs):
                a, b = r0 + k, r0 + (k + 1) % segs
                c, d = r1 + k, r1 + (k + 1) % segs
                tris += [(a, c, b), (b, c, d)]
        last = ring0 + (rings - 2) * segs
        for k in range(segs):
            tris.append((bot, last + (k + 1) % segs, last + k))
    return np.array(pts, float), np.array(tris, int)


def add_species(
    project: RidgeProject, local_name: str, botanical_name: str | None = None, height=None, spread=None, form=None
):
    """Add a species type with a proxy body and plan symbol (sizes are placeholders)."""
    m = project.model
    h0, s0, f0 = DEFAULT_SIZES.get(local_name.lower(), (25, 20, "round"))
    height, spread, form = height or h0, spread or s0, form or f0

    t = ifcopenshell.api.run(
        "root.create_entity", m, ifc_class="IfcGeographicElementType", predefined_type="VEGETATION", name=local_name
    )
    pts, tris = _proxy_mesh(height, spread, form)
    body = m.createIfcTriangulatedFaceSet(
        m.createIfcCartesianPointList3D(pts.tolist()), None, True, (tris + 1).tolist(), None
    )
    ifcopenshell.api.run(
        "geometry.assign_representation",
        m,
        product=t,
        representation=m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [body]),
    )
    n = 24
    circle = [(spread / 2 * np.cos(2 * np.pi * k / n), spread / 2 * np.sin(2 * np.pi * k / n)) for k in range(n)]
    curve = m.createIfcIndexedPolyCurve(
        m.createIfcCartesianPointList2D(circle), [m.createIfcLineIndex(list(range(1, n + 1)) + [1])], False
    )
    ifcopenshell.api.run(
        "geometry.assign_representation",
        m,
        product=t,
        representation=m.createIfcShapeRepresentation(
            project.context("FootPrint"), "FootPrint", "GeometricCurveSet", [m.createIfcGeometricCurveSet([curve])]
        ),
    )

    veg = {"LocalName": local_name}
    if botanical_name:
        veg["BotanicalName"] = botanical_name
    project._set_pset(t, "Pset_VegetationCommon", veg)
    project._set_pset(
        t,
        "Ridge_PlantType",
        {
            "RidgeKind": "PlantType",
            "MatureHeight": float(height),
            "MatureSpread": float(spread),
            "ProxyForm": form,
            "SizesArePlaceholder": True,
        },
    )
    return t


def species_types(project) -> dict:
    """{species name: type} for every vegetation type in the project."""
    out = {}
    for t in project.model.by_type("IfcGeographicElementType"):
        if t.PredefinedType == "VEGETATION":
            out[t.Name] = t
    return out


def botanical_of(plant) -> str:
    """A plant's own botanical name: LandFX's, from its PLANT data (the 6th text: "PLANT", "", code,
    category, "", botanical, …), else its kind's."""
    import json

    own = cached_pset(plant, "Ridge_Plant") or {}
    raw = own.get("LandFXData")
    if raw:
        try:
            texts = [v for c, v in json.loads(raw) if int(c) == 1000]
        except (ValueError, TypeError):
            texts = []
        if len(texts) > 5 and str(texts[0]).upper() == "PLANT" and str(texts[5]).strip():
            return str(texts[5]).strip()
    t = ifcopenshell.util.element.get_type(plant)
    if t is None:
        return ""
    from .plantlibrary import species_name

    return species_name(t)


def regroup_by_species(project) -> dict:
    """Plant kinds made one per species (botanical name), as the plant browser lists them (0.23, Fen
    261203: "Type ▸ Species ▸ Plant"). Before 0.23 a LandFX plan's plants were grouped by LandFX symbol,
    and one symbol can stand for several species (Site B: LAFX-SHRB-ALPH-010-001 drew seven). A kind
    whose plants are all one species keeps everything (its models included) and is named after it; the
    others' plants move to a new kind per species, with their kind's values, and a kind left empty goes.
    Returns {"kinds": made, "moved": plants moved, "renamed": kinds renamed}. Doing it again changes
    nothing."""
    from .plantlibrary import key_of, species_name

    m = project.model
    groups = {}  # species key: [plants]
    names = {}
    for el in plants(project):
        bot = botanical_of(el)
        if not bot:
            continue
        k = key_of(bot)
        groups.setdefault(k, []).append(el)
        names.setdefault(k, bot)
    by_kind = {}
    for k, els in groups.items():
        for el in els:
            t = ifcopenshell.util.element.get_type(el)
            if t is not None:
                by_kind.setdefault(t.id(), (t, set()))[1].add(k)
    home = {}  # species key: its kind
    renamed = 0
    for t, keys in by_kind.values():  # a kind holding one species: that species' home
        if len(keys) == 1:
            k = next(iter(keys))
            if k in home:
                continue
            home[k] = t
            by_symbol = (t.Name or "") == _symbol_of(t, "") and bool(t.Name)  # (a LandFX kind named by its symbol)
            if key_of(species_name(t)) != k or (by_symbol and t.Name != names[k]):
                symbol = t.Name
                t.Name = names[k]
                project._set_pset(t, "Ridge_PlantType", {"Botanical": names[k], "Symbol": _symbol_of(t, symbol)})
                renamed += 1
    made = moved = 0
    for k, els in groups.items():
        t = home.get(k)
        for el in els:
            old = ifcopenshell.util.element.get_type(el)
            if old is not None and t is not None and old.id() == t.id():
                continue
            if t is None:
                t = _species_from(project, old, names[k])
                home[k] = t
                made += 1
            ifcopenshell.api.run("type.assign_type", m, related_objects=[el], relating_type=t)
            project._set_pset(el, "Ridge_Plant", {"Species": t.Name})
            moved += 1
    from . import plantareas

    in_mixes = {str(x.get("plant")) for a in plantareas.all_elements(project) for x in plantareas.mix(a)}
    for t, _keys in by_kind.values():  # left with no plants (and in no Planting Area's mix): gone
        if not ifcopenshell.util.element.get_types(t) and t.GlobalId not in in_mixes:
            ifcopenshell.api.run("root.remove_product", m, product=t)
    return {"kinds": made, "moved": moved, "renamed": renamed}


def _symbol_of(t, fallback) -> str:
    v = cached_pset(t, "Ridge_PlantType") or {}
    return str(v.get("Symbol") or fallback or "")


def _species_from(project, src, botanical):
    """A new kind for a species, with the values of the kind its plants came from."""
    v = dict(cached_pset(src, "Ridge_PlantType") or {}) if src is not None else {}
    spread = v.get("MatureSpread") if v.get("SizesArePlaceholder") is False else None
    t = add_species(project, botanical, botanical, spread=spread)
    keep = {k: val for k, val in v.items() if k not in ("id", "RidgeKind", "Botanical", "FromLibrary", "Common")
            and val not in (None, "")}  # fmt: skip
    keep["Symbol"] = _symbol_of(src, src.Name if src is not None else "") if src is not None else ""
    keep["Botanical"] = botanical
    project._set_pset(t, "Ridge_PlantType", keep)
    return t


def add_plant(project: RidgeProject, species_type, e, n, grade, fid=None, attrs=None, sid="base"):
    """Place one plant at map coordinates (e, n). Z is derived from grade."""
    x, y = project.to_local_xy(e, n)
    return place_plant(project, species_type, x, y, grade, fid, attrs, sid)


def place_plant(project: RidgeProject, species_type, x, y, grade, fid=None, attrs=None, sid="base"):
    """Place one plant at local coordinates (x, y) in state sid."""
    m = project.model
    z = float(grade.sample([(x, y)])[0])

    p = ifcopenshell.api.run(
        "root.create_entity",
        m,
        ifc_class="IfcGeographicElement",
        predefined_type="VEGETATION",
        name=f"{species_type.Name} {fid}",
    )
    ifcopenshell.api.run("spatial.assign_container", m, products=[p], relating_structure=project.site)
    matrix = np.eye(4)
    matrix[:3, 3] = (x, y, z)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=p, matrix=matrix, is_si=False)
    ifcopenshell.api.run("type.assign_type", m, related_objects=[p], relating_type=species_type)

    props = {
        "RidgeKind": "Plant",
        "Species": species_type.Name,
        "SourceFID": int(fid) if fid is not None else -1,
        "ZDerivedFromGrade": True,
        "Fingerprint": fingerprint(round(x, 6), round(y, 6), species_type.Name),
    }
    project._set_pset(p, "Ridge_Plant", props)
    if attrs:
        vals = {k: v for k, v in attrs.items() if v is not None}
        if vals:
            project._set_pset(p, "Ridge_Attributes", vals)
    project.assign_chunk(p, Chunk.PLANTING)
    from .states import mark_added_in_state

    mark_added_in_state(project, p, sid)
    return p


def own(project: RidgeProject, el, sid):
    """The plant to change in design state sid (0.105.27, the design-state audit; Fen 261222: "Everything in the Lib
    panel is independent of design states, everything else is by design state"): itself in a Base, or when it was
    added in that iteration; else a copy of it that exists only there (where it stands there, its species, its own
    values, its phase), the one it was copied from hidden there. The other states keep theirs as it was. Returns
    the plant to change."""
    from . import phases, states

    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        return el
    m = project.model
    x, y, z = states.position(project, el, sid)
    p = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcGeographicElement",
                             predefined_type="VEGETATION", name=el.Name)  # fmt: skip
    ifcopenshell.api.run("spatial.assign_container", m, products=[p], relating_structure=project.site)
    matrix = np.eye(4)
    matrix[:3, 3] = (x, y, z)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=p, matrix=matrix, is_si=False)
    t = ifcopenshell.util.element.get_type(el)
    if t is not None:
        ifcopenshell.api.run("type.assign_type", m, related_objects=[p], relating_type=t)
    for name in ("Ridge_Plant", "Ridge_Attributes"):
        vals = {k: v for k, v in (cached_pset(el, name) or {}).items() if k != "id" and v not in (None, "")}
        if vals:
            project._set_pset(p, name, vals)
    project.assign_chunk(p, Chunk.PLANTING)
    states.mark_added_in_state(project, p, sid)
    pid = phases.phase_of(project, el)
    if pid:
        phases.assign(project, p, pid)
    states.set_override(project, el, sid, vis=False)
    return p


def place_plants(project: RidgeProject, species_type, points, names=None, sid="base") -> list:
    """Many plants of one species at local (x, y, z) at once (0.99.0, Fen 261220: 6,500 trees from a scan "on a
    pinwheel for a few minutes"): as place_plant, but each list every plant joins (the site's contents, the
    species', the planting group) is written once for them all, not once a plant (it grew, and was written again
    whole, with every plant added: the time went up with the square of their number)."""
    from .states import mark_added_in_state

    m = project.model
    made = []
    for k, (x, y, z) in enumerate(points):
        p = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcGeographicElement",
                                 predefined_type="VEGETATION",
                                 name=(names[k] if names else f"{species_type.Name} None"))  # fmt: skip
        matrix = np.eye(4)
        matrix[:3, 3] = (x, y, z)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=p, matrix=matrix, is_si=False)
        project._set_pset(p, "Ridge_Plant", {"RidgeKind": "Plant", "Species": species_type.Name, "SourceFID": -1,
                                             "ZDerivedFromGrade": True,
                                             "Fingerprint": fingerprint(round(x, 6), round(y, 6),
                                                                        species_type.Name)})  # fmt: skip
        made.append(p)
    if not made:
        return made
    ifcopenshell.api.run("spatial.assign_container", m, products=made, relating_structure=project.site)
    ifcopenshell.api.run("type.assign_type", m, related_objects=made, relating_type=species_type)
    ifcopenshell.api.run("group.assign_group", m, products=made, group=project.chunk_group(Chunk.PLANTING))
    for p in made:
        mark_added_in_state(project, p, sid)
    return made


def set_species(project, els, species_type) -> int:
    """Plants moved to another species (0.102.0, Fen 261220: a Ridge Points tree "pulled to Tree type"): its type
    and its Species; everything else of it (where it stands, its own values, its phases) as it was. Returns how
    many changed."""
    els = [e for e in els if ifcopenshell.util.element.get_type(e) != species_type]
    if not els:
        return 0
    from . import states

    only = [e for e in els if not states.is_standard(project, e)]  # (those that exist only in iterations)
    ifcopenshell.api.run("type.assign_type", project.model, related_objects=els, relating_type=species_type)
    for p in els:
        project._set_pset(p, "Ridge_Plant", {"Species": species_type.Name})
    for p in only:  # (0.105.27: the new type gave each a shape of its own: it showed in every state from then on)
        states.make_nonstandard(project, p)
    return len(els)


def move_plant(project, plant, x, y, grade, sid="base"):
    """Move a plant in state sid. Z is re-derived from that state's grade."""
    from .states import move

    z = float(grade.sample([(x, y)])[0])
    move(project, plant, sid, [x, y, z])


def remove_plant(project, plant, sid="base"):
    """Remove a plant in a state (see states.remove)."""
    from .states import remove

    remove(project, plant, sid)


def redrape(project, sid="base", grade=None, tolerance=1e-4) -> int:
    """Re-derive Z for every plant visible in sid. Returns the number changed. (0.104.1, the outside review of
    0.102.0: the ground sampled for every plant in one call, and only those that moved written; it sampled and moved
    one plant a call.)"""
    from .sampling import GradeSampler
    from .states import move, position, visible

    grade = grade or GradeSampler(project, sid)
    shown = [p for p in plants(project) if visible(project, p, sid)]
    if not shown:
        return 0
    xyz = np.array([position(project, p, sid) for p in shown], float)
    z1 = np.asarray(grade.sample(xyz[:, :2]), float)
    moved = np.flatnonzero(np.isfinite(z1) & (np.abs(z1 - xyz[:, 2]) > tolerance))
    for k in moved:
        move(project, shown[k], sid, [xyz[k, 0], xyz[k, 1], float(z1[k])])
    return len(moved)


_PLANTS = weakref.WeakKeyDictionary()  # {model: (key, [plants])} (0.104.1)


def plants(project):
    """Plant occurrences. Occurrences inherit VEGETATION from their type, so
    IfcOpenShell leaves the occurrence's own PredefinedType empty. (0.104.1, the outside review of 0.102.0: worked out
    again only when a geographic element was added or removed, or a type assigned; it asked every one its type at
    each of nineteen calls.)"""
    m = project.model
    geo = m.by_type("IfcGeographicElement")
    rels = m.by_type("IfcRelDefinesByType")
    key = (len(geo), geo[-1].id() if geo else 0, len(rels), sum(len(r.RelatedObjects) for r in rels))
    got = _PLANTS.get(m)
    if got is not None and got[0] == key:
        return list(got[1])
    out = [e for e in geo if ifcopenshell.util.element.get_predefined_type(e) == "VEGETATION"]
    try:
        _PLANTS[m] = (key, out)
    except TypeError:  # (a model that can't be weakly held: worked out each time)
        pass
    return list(out)


def plants_of(project, t, sid=None) -> list:
    """The plants of type t (in state sid when given: those it shows)."""
    out = [e for e in ifcopenshell.util.element.get_types(t) if e.is_a("IfcGeographicElement")]
    if sid is not None:
        from . import states

        out = [e for e in out if states.visible(project, e, sid)]
    return out


def plant_xyz(plant, project=None, sid="base") -> tuple[float, float, float]:
    """Plant position in state sid (base placement if no project given)."""
    if project is not None:
        from .states import position

        return tuple(position(project, plant, sid))
    import ifcopenshell.util.placement

    mat = ifcopenshell.util.placement.get_local_placement(plant.ObjectPlacement)
    return tuple(mat[:3, 3])


def _register_kind():
    from . import kinds

    @kinds.register
    class Plant(kinds.ElementKind):
        """A plant: an occurrence of a species type, on the finished terrain."""

        key = "Plant"
        label = "Plant"
        ifc_class = "IfcGeographicElement"

        def matches(self, el) -> bool:
            return (
                el.is_a("IfcGeographicElement") and ifcopenshell.util.element.get_predefined_type(el) == "VEGETATION"
            )


_register_kind()


# ---------- type and status (0.13, Fen 261123) ----------

PLANT_TYPES = ("Tree", "Shrub", "Forb", "Grass")  # Fen 261202 (Perennial before 0.21: a Forb)
# A plant's status from a phase on (Fen 261123: stored as events). IFC's own words for it in
# brackets, as Pset_*Common.Status uses them: Existing (EXISTING), New (NEW), Kill (a dead plant
# that stays, EXISTING), Remove (taken out in that phase: DEMOLISH; gone in the phases after).
STATUSES = ("Existing", "New", "Kill", "Remove")
IFC_STATUS = {"Existing": "EXISTING", "New": "NEW", "Kill": "EXISTING", "Remove": "DEMOLISH"}
GONE = "Gone"  # after a Remove: not drawn


def drawn(status: str) -> bool:
    """Is a plant of this status drawn? Not once removed: from the phase of its Remove on (0.102.0, Fen 261220:
    "trees killed or removed in a given phase dont show in that phase"; a Kill stays standing, dead). Its row and
    its Remove stay in the lists, so it can be put back; the reports count it as removed in that phase."""
    return status not in (GONE, "Remove")


def plant_type(t) -> str:
    """A species' type: Tree, Shrub, Forb or Grass (set here, or from its LandFX type or category).
    A Perennial (before 0.21) is a Forb."""
    from .landfx_dwg import category_type

    v = cached_pset(t, "Ridge_PlantType") or {}
    own = {"Perennial": "Forb", FOREST: "Tree"}.get(v.get("RidgeType"), v.get("RidgeType"))  # (a Forest: trees)
    if own in PLANT_TYPES:
        return own
    return category_type(str(v.get("Category") or ""), str(v.get("PlantType") or t.Name or ""),
                         str(v.get("Botanical") or t.Name or ""))  # fmt: skip


def set_plant_type(project, t, value: str) -> None:
    value = {"Perennial": "Forb"}.get(value, value)
    if value not in (*PLANT_TYPES, FOREST):
        raise ValueError(f"A plant is a {', '.join(PLANT_TYPES)} or a {FOREST}, not {value!r}")
    project._set_pset(t, "Ridge_PlantType", {"RidgeType": value})


# ---------- a Forest: a mix of species (0.100.0, Fen 261220) ----------
# "a plant type 'forest' which would enable me to apply multiple different species under it, which are randomized ...
# for vast forests where I dont know the species". A Forest is trees to everything else in Ridge (clearings, habitat,
# carbon, its defaults, its own values); its mix is only how each of its plants is drawn: one of its species, picked
# by the plant's own id, so it stays the same one.

FOREST = "Forest"


def list_type(t) -> str:
    """The type row a species sits under in the plants list: Forest for a Forest (0.102.0, Fen 261220: "forest is a
    plant type above tree"), else its type. Everything else reads plant_type (a Forest is trees)."""
    return FOREST if is_forest(t) else plant_type(t)


def is_forest(t) -> bool:
    return t is not None and (cached_pset(t, "Ridge_PlantType") or {}).get("RidgeType") == FOREST


def forest_mix(project, t) -> list:
    """[(its species' type, share 0..1)] of a Forest, the shares adding to 1; [] when it has none."""
    import json

    raw = (cached_pset(t, "Ridge_PlantType") or {}).get("Mix") or "[]"
    try:
        pairs = json.loads(raw)
    except ValueError:
        return []
    out = []
    for guid, share in pairs:
        try:
            m = project.model.by_guid(guid)
        except RuntimeError:  # (a species since removed: left out)
            continue
        if float(share) > 0 and m != t:
            out.append((m, float(share)))
    total = sum(s for _m, s in out)
    return [(m, s / total) for m, s in out] if total > 0 else []


def mix_text(project, t) -> str:
    """A Forest's mix as typed: "Red maple 40, White pine 30" (in percent)."""
    return ", ".join(f"{m.Name} {round(100 * s):g}" for m, s in forest_mix(project, t))


def set_forest_mix(project, t, text: str) -> str:
    """A Forest's mix from what was typed: each species by its name (or botanical name), then its share; the shares
    are scaled to add to 100. Returns the mix as kept. Names not found are refused, in plain words."""
    import json
    import re

    names = {}
    for s in species_types(project).values():
        if s == t or is_forest(s):
            continue
        for n in (s.Name, (cached_pset(s, "Pset_VegetationCommon") or {}).get("BotanicalName"),
                  (cached_pset(s, "Ridge_PlantType") or {}).get("Botanical")):  # fmt: skip
            if n:
                names[str(n).strip().lower()] = s
    pairs, missing = [], []
    for part in [p.strip() for p in str(text or "").split(",") if p.strip()]:
        m = re.match(r"^(.*?)\s*(\d+(?:\.\d+)?)\s*%?$", part)
        name, share = (m.group(1), float(m.group(2))) if m else (part, 1.0)
        s = names.get(name.strip().lower())
        if s is None:
            missing.append(name.strip())
        elif share > 0:
            pairs.append([s.GlobalId, share])
    if missing:
        raise ValueError(f"No species called {', '.join(repr(n) for n in missing)} in this project: add it first "
                         "(a Forest mixes the project's own species)")  # fmt: skip
    project._set_pset(t, "Ridge_PlantType", {"Mix": json.dumps(pairs)})
    return mix_text(project, t)


def forest_pairs(project, t) -> list:
    """A Forest's mix as kept: [[species GlobalId, share as typed]] (its rows, in order)."""
    import json

    try:
        return [list(p) for p in json.loads((cached_pset(t, "Ridge_PlantType") or {}).get("Mix") or "[]")]
    except ValueError:
        return []


def set_forest_pairs(project, t, pairs) -> None:
    import json

    project._set_pset(t, "Ridge_PlantType", {"Mix": json.dumps([[str(g), float(s)] for g, s in pairs])})


def forest_counts(project, t) -> dict:
    """{species GlobalId: how many of the Forest's plants are drawn as it} (0.102.0: said beside each row)."""
    out = {}
    for p in plants_of(project, t):
        m = forest_pick(project, t, p.GlobalId)
        if m is not None:
            out[m.GlobalId] = out.get(m.GlobalId, 0) + 1
    return out


def forest_pick(project, t, plant_guid: str):
    """The species a Forest's plant is drawn as: picked by its own id (the same each time), by the shares; None
    when the Forest has no mix."""
    import hashlib

    mix = forest_mix(project, t)
    if not mix:
        return None
    u = int(hashlib.sha1(str(plant_guid).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    acc = 0.0
    for m, s in mix:
        acc += s
        if u <= acc:
            return m
    return mix[-1][0]


def _events(el, pset="Ridge_Plant") -> dict:
    import json

    raw = (cached_pset(el, pset) or {}).get("Events") or "{}"
    try:
        return dict(json.loads(raw))
    except ValueError:
        return {}


def status_in(project, el, pid, pset="Ridge_Plant") -> str:
    """el's status in phase pid: the latest event in pid or the phases it builds on; before any,
    Existing for a plant of the drawing's existing ones (or of the first phase), else New. After a
    Remove in an earlier phase: Gone. (pset: where the events are; a Planting Area's own.)"""
    from . import phases

    ev = _events(el, pset)
    if pset == "Ridge_Plant":  # 0.31: a clearing's Remove where the plant has no event of its own
        from . import clearing

        ev = {**clearing.removals(project, el, ev), **ev}
    chain = phases.start_chain(project, pid)  # pid first, then the earlier ones
    for k, ph in enumerate(chain):
        if ph in ev:
            if ev[ph] == "Remove" and k > 0:
                return GONE
            return ev[ph]
    given = (cached_pset(el, pset) or {}).get("Status")
    if given == "Existing":
        return "Existing"
    own = phases.phase_of(project, el)
    first = phases.phases(project)[0]["id"]
    return "Existing" if own == first else "New"


def statuses(project, els, pid, pset="Ridge_Plant") -> dict:
    """{GlobalId: status_in(project, el, pid)} for many plants at once (0.104.1, the outside review of 0.102.0:
    status_in worked out the phase chain, the first phase and the clearings again for every plant, at every draw):
    the same answers, the chain, the first phase and whether there are clearings worked out once."""
    from . import clearing, phases

    chain = phases.start_chain(project, pid)
    first = phases.phases(project)[0]["id"]
    any_clearing = pset == "Ridge_Plant" and bool(clearing._read(project) or clearing._solar_cuts(project))
    events = {el.GlobalId: _events(el, pset) for el in els}
    cleared = clearing.removals_all(project, els, events) if any_clearing else {}
    out = {}
    for el in els:
        ev = events[el.GlobalId]
        if any_clearing:
            ev = {**cleared[el.GlobalId], **ev}
        got = None
        for k, ph in enumerate(chain):
            if ph in ev:
                got = GONE if (ev[ph] == "Remove" and k > 0) else ev[ph]
                break
        if got is None:
            if (cached_pset(el, pset) or {}).get("Status") == "Existing":
                got = "Existing"
            else:
                got = "Existing" if phases.phase_of(project, el) == first else "New"
        out[el.GlobalId] = got
    return out


def set_status(project, els, pid, status: str, pset="Ridge_Plant") -> int:
    """An event: from phase pid on, els have this status (a Remove takes them out after pid).
    Returns how many changed."""
    import json

    if status not in STATUSES:
        raise ValueError(f"A plant's status is {', '.join(STATUSES)}, not {status!r}")
    n = 0
    for el in els:
        ev = _events(el, pset)
        if ev.get(pid) == status:
            continue
        ev[pid] = status
        project._set_pset(el, pset, {"Events": json.dumps(ev, sort_keys=True)})
        n += 1
    return n


def _removed_later(project, el, pid) -> bool:
    """A plant of an earlier phase deleted in a later phase's Base (0.105.52): removed from that phase on, as a
    clearing removes it; it stays in its own phase. Not a plant: not dealt with here."""
    from . import pset_cache

    if (pset_cache.cached_pset(el, "Ridge_Plant") or {}).get("RidgeKind") != "Plant":
        return False
    set_status(project, [el], pid, "Remove")
    return True


def _register_removed_later():
    from . import edits

    if _removed_later not in edits.CARRIED:
        edits.CARRIED.append(_removed_later)


_register_removed_later()
