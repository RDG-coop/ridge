"""Hardscape: paths, roads, patios, curbs with real thickness (0.12, docs/briefs: design-hardscape).

Two shapes only (Fen 261123: "aren't they just linear hardscape that we can assign things to?"):
a **Linear** hardscape follows a line, a **Area** hardscape fills an outline; each is named by the
person. Either follows an armature of the grading by its id (a Linear "L1", an Area "A1": the id
stays the same in an iteration's copy) or its own line or outline (an Axis curve on the element).

Each is an ``IfcPavement`` with IFC's own material layers (``IfcMaterialLayerSet``: a material and a
thickness per layer, top down) and Ridge's settings in ``Ridge_Hardscape``:

* Width (ft): 0 takes the Linear's cross-section base width at each station (it narrows and widens
  with it); a number is a fixed width. Side: centered on the line, or to its left or right.
* Offset (in): the top above the finished grade (0: flush).
* CutTerrain: the ground under it is dug out to the bottom of its layers, and that excavation is
  counted in the earthworks (on by default).

The terrain stays the finished grade. The solids are worked out from the settings and the finished
grade whenever they are drawn (derived, one way); Refresh also writes them to the Base element's
Body (one closed triangulated solid per layer, styled by its material) for other IFC viewers.
"""

from __future__ import annotations

import hashlib
import json
import math

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import kinds, log, states
from .project import Chunk
from .pset_cache import cached_pset
from .util import cdt_edges

KIND = "hardscape"
PSET = "Ridge_Hardscape"
LINEAR, AREA, STAIRS = "Linear", "Area", "Stairs"
SHAPES = (LINEAR, AREA, STAIRS)  # 0.46: Stairs (ridge_core.stairs), an IfcStair
PREFIX = "H"
INCH = 1.0 / 12.0  # feet; the project's own unit converts (in_project)

DEFAULTS = {
    "Shape": LINEAR,
    "Follows": "",  # an armature's id (L1, A1), or "" for its own line / outline
    "Width": 0.0,  # ft; 0: the Linear's cross-section base width at each station
    "Side": "centre",  # centre, left, right
    "Offset": 0.0,  # in: the top above the finished grade
    "CutTerrain": True,  # dug out to its bottom; the excavation counted in the earthworks
    "Spacing": 2.0,  # ft: how closely the top follows the ground (points inside and along its edges)
    # (0.89.0, ridge_core.pavinghold) where a later operation grades over it. 0.105.16 (Fen 261222: "the idea was to
    # just have a retaining wall hold it up at its base rails ... you can keep your system and have it selectable by
    # pull down"): "wall" (held, a retaining wall along the step), "holds" (held, a step) or "bends" (its top
    # follows the ground). True and False, from before, read as "holds" and "bends" (pavinghold.mode)
    "HoldsGround": "wall",
    "ShowPanels": True,  # (0.67.0) its panel lines drawn in plan (QGIS), where it follows an Alignment or an Area
    "Stations": "[]",  # JSON [{"key", "station" ft along its line, "width" ft, "offset" in}] (0.18, Fen 261125)
    # Stairs (0.46, Fen 261210): the highest riser (in), the shortest run (in), the structure below a riser (in),
    # the top's elevation (true; 0: the ground at its end), and with Follows the two stations of the Alignment
    # between which it runs (their keys)
    "Rise": 6.0,
    "Run": 12.0,
    "Depth": 4.0,
    "TopElevation": 0.0,
    "FromStation": "",
    "ToStation": "",
}
SIDES = (("centre", "Centered"), ("left", "Left of the line"), ("right", "Right of the line"))

# The starter material library (Fen 261123: "if you have a scale starter set in mind"). Colour
# (r, g, b 0–1) for QGIS and IFC viewers; pattern and size (ft) for Blender's textures at true
# scale; IFC category (IfcMaterial.Category).
MATERIALS = {
    "Concrete": {"category": "Concrete", "rgb": (0.74, 0.73, 0.70), "pattern": "noise", "size": 0.5},
    "Asphalt": {"category": "Asphalt", "rgb": (0.20, 0.20, 0.21), "pattern": "noise", "size": 0.08},
    "Pavers": {"category": "Concrete", "rgb": (0.62, 0.45, 0.36), "pattern": "brick", "size": 8.0 / 12.0},
    "Stone dust": {"category": "Aggregate", "rgb": (0.78, 0.74, 0.66), "pattern": "noise", "size": 0.05},
    "Gravel": {"category": "Aggregate", "rgb": (0.55, 0.53, 0.50), "pattern": "voronoi", "size": 0.08},
    "Gravel base": {"category": "Aggregate", "rgb": (0.48, 0.46, 0.43), "pattern": "voronoi", "size": 0.1},
    "Bedding sand": {"category": "Aggregate", "rgb": (0.82, 0.74, 0.58), "pattern": "noise", "size": 0.03},
    "Wood decking": {"category": "Wood", "rgb": (0.55, 0.40, 0.26), "pattern": "boards", "size": 5.5 / 12.0},
    "Steel": {"category": "Steel", "rgb": (0.35, 0.33, 0.31), "pattern": "noise", "size": 0.5},
    # 0.105.42 (Fen 261223: "just propose a starter set and starter materials for now, and we can refine"): what
    # the standard assemblies are built of, beyond the above
    "Bluestone": {"category": "Stone", "rgb": (0.42, 0.47, 0.52), "pattern": "brick", "size": 2.0},
    "Granite": {"category": "Stone", "rgb": (0.66, 0.65, 0.64), "pattern": "noise", "size": 0.3},
    "Fieldstone": {"category": "Stone", "rgb": (0.56, 0.53, 0.48), "pattern": "voronoi", "size": 1.0},
    "Brick": {"category": "Masonry", "rgb": (0.60, 0.30, 0.24), "pattern": "brick", "size": 8.0 / 12.0},
    "Concrete block": {"category": "Concrete", "rgb": (0.68, 0.68, 0.66), "pattern": "brick", "size": 16.0 / 12.0},
    "Segmental block": {"category": "Concrete", "rgb": (0.62, 0.58, 0.52), "pattern": "brick", "size": 1.5},
    "Timber": {"category": "Wood", "rgb": (0.45, 0.33, 0.22), "pattern": "boards", "size": 6.0 / 12.0},
    "Crushed stone": {"category": "Aggregate", "rgb": (0.60, 0.59, 0.57), "pattern": "voronoi", "size": 0.06},
    "Permeable pavers": {"category": "Concrete", "rgb": (0.58, 0.55, 0.50), "pattern": "brick", "size": 8.0 / 12.0},
    "Open-graded base": {"category": "Aggregate", "rgb": (0.52, 0.51, 0.49), "pattern": "voronoi", "size": 0.12},
    # 0.32: buildings (Fen 261206: an existing building's walls and roof, plain defaults)
    "Wood frame": {"category": "Wood", "rgb": (0.86, 0.84, 0.80), "pattern": "boards", "size": 0.5},
    "Roofing": {"category": "Asphalt", "rgb": (0.36, 0.34, 0.33), "pattern": "noise", "size": 0.1},
}
# Starting layers, top down: (material, thickness in inches)
DEFAULT_LAYERS = {
    LINEAR: (("Stone dust", 3.0), ("Gravel base", 4.0)),
    AREA: (("Pavers", 2.375), ("Bedding sand", 1.0), ("Gravel base", 6.0)),
    STAIRS: (("Concrete", 6.0),),  # (0.46: what the steps are made of; their solid is the steps themselves)
}


class HardscapeError(ValueError):
    """A hardscape can't be worked out (plain words, shown on the item)."""


# ---------- authoring ----------


def _ft(project) -> float:
    """Project units in one foot (1.0 in feet; 3.28… in meters)."""
    return 0.3048 / project.length_unit.metres


def next_tag(project) -> str:
    used = {str((cached_pset(e, PSET) or {}).get("Id") or "") for e in all_elements(project)}
    n = 1
    while f"{PREFIX}{n}" in used:
        n += 1
    return f"{PREFIX}{n}"


def tag_of(el) -> str:
    return str((cached_pset(el, PSET) or {}).get("Id") or "")


def material(project, name: str):
    """The IfcMaterial called name, made (with its color) the first time."""
    m = project.model
    for mat in m.by_type("IfcMaterial"):
        if mat.Name == name:
            return mat
    info = MATERIALS.get(name, {"category": "", "rgb": (0.6, 0.6, 0.6)})
    mat = ifcopenshell.api.run("material.add_material", m, name=name, category=info["category"] or None)
    try:  # a colour viewers show (IfcSurfaceStyle on the material)
        style = ifcopenshell.api.run("style.add_style", m, name=name)
        r, g, b = info["rgb"]
        ifcopenshell.api.run(
            "style.add_surface_style", m, style=style, ifc_class="IfcSurfaceStyleShading",
            attributes={"SurfaceColour": {"Name": None, "Red": r, "Green": g, "Blue": b}},
        )  # fmt: skip
        body = project.context("Body")
        ifcopenshell.api.run("style.assign_material_style", m, material=mat, style=style, context=body)
    except Exception as e:  # a colour is a nicety; the material is what counts
        from . import log

        log.caught(e, f"coloring the material {name}")
    return mat


def set_layers(project, el, layers) -> None:
    """IFC's material layers for el, top down: [(material name, thickness in inches)]."""
    m = project.model
    ft = _ft(project)
    old = ifcopenshell.util.element.get_material(el, should_skip_usage=True)
    if old is not None and old.is_a("IfcMaterialLayerSet"):
        ifcopenshell.api.run("material.unassign_material", m, products=[el])
        if not m.get_inverse(old):
            for layer in list(old.MaterialLayers or ()):
                m.remove(layer)
            m.remove(old)
    lset = ifcopenshell.api.run("material.add_material_set", m, name=el.Name or "Hardscape",
                                set_type="IfcMaterialLayerSet")  # fmt: skip
    for k, (name, inches) in enumerate(layers):
        if float(inches) <= 0:
            raise HardscapeError(f"Layer {k + 1} ({name}) needs a thickness above 0 in.")
        layer = ifcopenshell.api.run("material.add_layer", m, layer_set=lset, material=material(project, name))
        ifcopenshell.api.run(
            "material.edit_layer", m, layer=layer,
            attributes={"LayerThickness": float(inches) * INCH * ft, "Name": name,
                        "Category": "Surface" if k == 0 else "Base"},
        )  # fmt: skip
    ifcopenshell.api.run("material.assign_material", m, products=[el], material=lset)


def layers(project, el) -> list[tuple[str, float]]:
    """el's layers, top down: [(material name, thickness in inches)]."""
    lset = ifcopenshell.util.element.get_material(el, should_skip_usage=True)
    if lset is None or not lset.is_a("IfcMaterialLayerSet"):
        return []
    ft = _ft(project)
    return [(ly.Material.Name if ly.Material else (ly.Name or ""), float(ly.LayerThickness) / ft / INCH)
            for ly in lset.MaterialLayers]  # fmt: skip


def add(project, shape: str, name: str = "", follows: str = "", coords=None, sid: str = states.BASE,
        layers_in=None, **settings):  # fmt: skip
    """A new hardscape: shape Linear or Area; follows an armature's id (L1, A1) or, with coords
    ((n, 2|3) local points), its own line or outline. Returns the IfcPavement."""
    if shape not in SHAPES:
        raise HardscapeError(f"A hardscape is a Linear, an Area or Stairs, not {shape!r}")
    if not follows and coords is None:
        raise HardscapeError("A hardscape follows a Linear or an Area, or its own line")
    name = name or ("Stairs" if shape == STAIRS else f"{shape} hardscape")
    if shape == STAIRS:  # (0.46: stairs are IFC's own IfcStair)
        el = project.new_element("IfcStair", name, Chunk.HARDSCAPE, predefined_type="STRAIGHT_RUN_STAIR")
    else:
        el = project.new_element("IfcPavement", name, Chunk.HARDSCAPE, object_type="Ridge hardscape")
    if coords is not None:
        _write_line(project, el, coords, shape == AREA)
    else:
        _write_reference(project, el, follows, sid)
    # (0.105.53, Fen 261224: "Under 'where graded over', the default should be 'hold its ground (a step)'": a new
    # one's. One in a file from before, with nothing written, is read as it was: DEFAULTS is not changed)
    values = {**DEFAULTS, "HoldsGround": NEW_HOLD, "Shape": shape, "Follows": follows, **settings}
    project.set_pset(el, PSET, {"RidgeKind": KIND, **values, "Id": next_tag(project)})
    set_layers(project, el, layers_in or DEFAULT_LAYERS[shape])
    states.mark_added_in_state(project, el, sid)
    return el


def _write_line(project, el, coords, closed):
    from .grading import _write_armature

    _write_armature(project, el, coords, closed)


def _write_reference(project, el, follows, sid):
    """For one that follows an armature: that armature's line, as it was when this was made, as a
    "Reference" curve. Base content has a shape (states.is_standard); this is its shape until
    Refresh writes its Body and FootPrint. Never read back as its line."""
    from . import grading

    m = project.model
    arm = armature_of(project, follows, sid)
    pts = grading.target_points(arm) if arm is not None else np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
    pl = m.createIfcCartesianPointList3D(np.asarray(pts, float).tolist())
    idx = list(range(1, len(pts) + 1))
    curve = m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(idx)], False)
    rep = m.createIfcShapeRepresentation(project.context("Axis"), "Reference", "Curve3D", [curve])
    el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])


HOLD_MODES = (("wall", "Held by a retaining wall"), ("holds", "Holds its ground (a step)"),
              ("bends", "Bends to the ground"))  # fmt: skip
NEW_HOLD = "holds"  # what a new hardscape is given (0.105.53)


def hold_mode(v) -> str:
    """HoldsGround as one of HOLD_MODES' keys (True and False from before 0.105.16: "holds" and "bends")."""
    if isinstance(v, (bool, int, float)):  # (a checkbox's, however the file gives it back)
        return "holds" if v else "bends"
    v = str(v or "")
    if v.lower() in ("true", "false", "1", "0"):  # (a yes or no written into a property that holds text)
        return "holds" if v.lower() in ("true", "1") else "bends"
    return v if v in dict(HOLD_MODES) else "wall"


def params(el) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cached_pset(el, PSET) or {}).items() if k != "id"})
    out["HoldsGround"] = hold_mode(out.get("HoldsGround"))
    rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "Axis"), None)
    out["points"] = np.asarray(rep.Items[0].Points.CoordList, float) if rep is not None else None
    return out


def all_elements(project) -> list:
    return [e for cls in ("IfcPavement", "IfcStair") for e in project.model.by_type(cls)
            if (cached_pset(e, PSET) or {}).get("RidgeKind") == KIND]  # fmt: skip


def elements(project, sid=None) -> list:
    """Hardscape elements, optionally only those visible in state sid."""
    return [e for e in all_elements(project) if sid is None or states.visible(project, e, sid)]


def edit(project, el, sid=states.BASE, coords=None, layers_in=None, **values):
    """Change a hardscape in sid. In an iteration the Base element is hidden and an edited copy
    added with the same id (Base never changes). Returns the element now holding the change."""
    prm = params(el)
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        if coords is not None:
            if not states.is_base(project, sid):
                states.make_standard(project, el)
            _write_line(project, el, coords, prm["Shape"] == AREA)
            if not states.is_base(project, sid):
                states.make_nonstandard(project, el)
        if values:
            project.set_pset(el, PSET, values)
        if layers_in is not None:
            set_layers(project, el, layers_in)
        return el
    states.set_override(project, el, sid, vis=False)
    settings = {k: prm[k] for k in DEFAULTS if k not in ("Shape", "Follows")}
    settings.update(values)
    copy = add(project, prm["Shape"], el.Name, prm["Follows"],
               coords if coords is not None else prm["points"], sid,
               layers_in if layers_in is not None else layers(project, el), **settings)  # fmt: skip
    project.set_pset(copy, PSET, {"Id": tag_of(el)})  # the same hardscape in this iteration: the same id
    return copy


def remove(project, el, sid=states.BASE):
    """Taken out in sid. 0.105.55 (Fen 261224: "if you manually delete ... an object in a phase after it was
    created ... it becomes demolished in that phase, and still exists in prior phases"): one of an earlier phase,
    removed in a later phase's Base, is demolished there (`phases.set_demolished`); in the phase it was created
    in it is removed; in an iteration it is hidden there, as before."""
    from . import phases

    ps = phases.phase_of_state(project, sid)
    if states.is_base(project, sid) and states.is_standard(project, el) and ps in phases.can_demolish_in(project, el):
        phases.set_demolished(project, el, ps)
        return
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        ifcopenshell.api.run("root.remove_product", project.model, product=el)
    else:
        states.set_override(project, el, sid, vis=False)


# ---------- geometry ----------


def own_outline(el) -> bool:
    """Whether a hardscape's shape is the person's own outline (an Area hardscape that follows nothing): the one
    kind whose shape is edited where it is drawn (0.105.53). One that follows an Area or an Alignment is drawn
    from it; a line's outline is worked out from its line and width."""
    prm = cached_pset(el, PSET) or {}
    return prm.get("Shape") == AREA and not prm.get("Follows")


def armature_of(project, ref: str, sid):
    """The Alignment or Area with id ref (L1, A1) visible in sid, or None."""
    from . import grading

    for e in grading.elements(project, sid=sid):
        if grading.tag_of(e) == ref:
            return e
    return None


def lost(project, el, sid) -> str:
    """What a hardscape that follows an Alignment says when that Alignment is not in the design state shown ("" when
    it is, or it follows none). 0.105.25 (Fen 261222, Site E: "While Alignment paving's outline ...: HardscapeError:
    It follows L1, which isn't in this state", logged at every redraw): said once, on its own row and in its
    settings, with what to do."""
    follows = params(el).get("Follows")
    if not follows or armature_of(project, follows, sid) is not None:
        return ""
    return (f"It follows {follows}, which isn't in this iteration: nothing of it is drawn here. Choose another "
            "Alignment under Follows, or switch its Alignment back on in Terrain Operations")  # fmt: skip


def footprint(project, el, sid, grade=None):
    """The hardscape's outline (shapely Polygon or MultiPolygon, local): its own, or with Merge on (0.46,
    ridge_core.seams) as it meets the others."""
    from . import seams

    if not seams.settings(project)[0] or el not in elements(project, sid):
        return own_footprint(project, el, sid, grade)
    out = merged_footprints(project, sid, grade)[0].get(el.GlobalId)
    if out is None or out.is_empty:
        return own_footprint(project, el, sid, grade)
    return out


def merged_footprints(project, sid, grade=None) -> tuple[dict, list]:
    """Every hardscape's outline in sid as merged (seams.merged) and the seams, in the list's order."""
    from . import seams
    from .listorder import ListOrder

    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    els = elements(project, sid)
    order = {g: k for k, g in enumerate(ListOrder(project, "hardscape").ids())}
    pos = {e.GlobalId: k for k, e in enumerate(els)}
    els.sort(key=lambda e: order.get(e.GlobalId, len(order) + pos[e.GlobalId]))
    raw = []
    for e in els:
        try:
            raw.append((e, own_footprint(project, e, sid, grade)))
        except HardscapeError:
            raw.append((e, None))
    return seams.merged(project, sid, raw)


def own_footprint(project, el, sid, grade=None):
    """The hardscape's own outline, as drawn (shapely Polygon or MultiPolygon, local); remembered until its settings
    or those of the Alignment or Area it follows change (0.63.0: the hardscape's cut, the contours' lift, the
    ground's solid and the spots each worked every outline out again, 32 s of a few Refreshes on Site A)."""
    prm = params(el)
    if prm["Shape"] == STAIRS:  # (its flight follows the ground: never remembered)
        return _own_footprint(project, el, sid, grade, prm)
    arm_el = armature_of(project, prm["Follows"], sid) if prm["Follows"] else None
    arm = _settings_key(_arm_params(project, arm_el)) if arm_el is not None else None
    key = repr((el.GlobalId, sid, _settings_key(prm), arm))
    memo = project.cached("hardscape_outlines", dict)
    if key not in memo:
        if len(memo) > 500:
            memo.clear()
        memo[key] = _own_footprint(project, el, sid, grade, prm)
    return memo[key]


def _arm_params(project, arm_el) -> dict:
    """What an Alignment's or Area's outline is made from: its settings and its cross-section as defined now."""
    from . import grading, profiles, stations

    prm = dict(grading.params(arm_el))
    try:
        recs = stations.records(arm_el)
        named = {str(r.get("section")) for r in dict(recs).values() if isinstance(r, dict) and r.get("section")}
        names = {prm.get("Profile")} | named
        prm["_stations"] = repr(recs)
        prm["_profiles"] = repr(sorted((str(n), repr(profiles.get(project, n))) for n in names if n))
    except Exception:  # noqa: BLE001 (the key only: worked out again each time)
        prm["_stations"] = repr(object())
    return prm


def _settings_key(prm) -> str:
    """Settings as text to compare: arrays by their rounded values."""
    return repr(sorted((k, np.round(np.asarray(v, float), 6).tobytes() if isinstance(v, np.ndarray) else v)
                       for k, v in prm.items()))  # fmt: skip


def _own_footprint(project, el, sid, grade, prm):
    from . import grading

    ft = _ft(project)
    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    if prm["Shape"] == STAIRS:  # (0.46)
        return stair_flight(project, el, sid, grade)[2]
    width = float(prm["Width"] or 0.0) * ft
    side = prm.get("Side") or "centre"
    if prm["Follows"]:
        arm_el = armature_of(project, prm["Follows"], sid)
        if arm_el is None:
            raise HardscapeError(f"It follows {prm['Follows']}, which isn't in this iteration")
        d = grading.Design(project, arm_el, grade.sample)  # (the ground as a function: Fen 261125)
        if prm["Shape"] == LINEAR and _widths(prm):  # its own stations' widths (0.18)
            return shapely.make_valid(_varying_strip(d.arm.line, prm, width or float(d.profile.base_width), side, ft))
        if prm["Shape"] == AREA or (width <= 0 and side == "centre"):
            # the cross-section's base width at each station (it changes with them); an Area's own outline, not the
            # pieces built round its edge (0.105.41: a patio's paving stops at its wall)
            region = d.core
        else:
            line = d.arm.line
            if width <= 0:
                width = float(d.profile.base_width)
            region = _strip(line, width, side)
        return shapely.make_valid(region)
    pts = prm["points"]
    if pts is None or len(pts) < 2:
        raise HardscapeError("It has no line of its own")
    if prm["Shape"] == AREA:
        if len(pts) < 3:
            raise HardscapeError("Its outline needs three points or more")
        return shapely.make_valid(shapely.Polygon(pts[:, :2]))
    if _widths(prm):  # its own stations' widths (0.18)
        if width <= 0:
            width = next(st["width"] for st in stations(el) if st.get("width")) * ft
        return shapely.make_valid(_varying_strip(shapely.LineString(pts[:, :2]), prm, width, side, ft))
    if width <= 0:
        raise HardscapeError("Give it a width (its own line has no cross-section to take one from)")
    return _strip(shapely.LineString(pts[:, :2]), width, side)


# ---------- its own stations (0.18, Fen 261125: "there was no system to have stations for hardscape")
#
# A Linear hardscape's width and height can change along its line: at a station (a distance along
# the line, from its start) it takes a width (ft) and/or an offset (in); from its own Width and
# Offset at the start they blend in a straight line, and past the last they hold (Civil 3D's corridor
# regions, simply). Its own stations are its own: the Linear it follows keeps its own.


def stations(el) -> list[dict]:
    """[{"key", "station" (ft), "width" (ft or None), "offset" (in or None)}] along its line, in order."""
    try:
        raw = json.loads(params(el).get("Stations") or "[]")
    except ValueError:
        return []
    return sorted((dict(x) for x in raw if isinstance(x, dict)), key=lambda x: float(x.get("station") or 0.0))


def _widths(prm) -> bool:
    try:
        return any(x.get("width") for x in json.loads(prm.get("Stations") or "[]"))
    except ValueError:
        return False


def along(sts, key, base, d_ft) -> float:
    """The value of key (width or offset) at d_ft along the line: from its own (base) at the start,
    blended between the stations that give one, held past the last."""
    pts = [(float(x["station"]), float(x[key])) for x in sts if x.get(key) is not None and x.get(key) != ""]
    if not pts:
        return base
    if pts[0][0] > 0:  # (from its own value at the start of the line)
        pts.insert(0, (0.0, base))
    xs, ys = zip(*pts)
    return float(np.interp(d_ft, xs, ys))


def _varying_strip(line, prm, base_width, side, ft):
    """The strip along line whose width follows its stations (project units)."""
    sts = [dict(x) for x in json.loads(prm.get("Stations") or "[]")]
    spacing = max(float(prm.get("Spacing") or 2.0), 0.25) * ft
    n = max(int(math.ceil(line.length / spacing)), 1)
    ds = sorted(set(np.linspace(0.0, line.length, n + 1).tolist()
                    + [min(max(float(x["station"]) * ft, 0.0), line.length) for x in sts]))  # fmt: skip
    left, right = [], []
    for d in ds:
        p = np.asarray(line.interpolate(d).coords[0][:2])
        q = np.asarray(line.interpolate(min(d + 0.01, line.length)).coords[0][:2])
        r = np.asarray(line.interpolate(max(d - 0.01, 0.0)).coords[0][:2])
        u = q - r
        u = u / (np.hypot(*u) or 1.0)
        nrm = np.array([-u[1], u[0]])
        w = along(sts, "width", base_width / ft, d / ft) * ft
        a, b = {"left": (w, 0.0), "right": (0.0, w)}.get(side, (w / 2.0, w / 2.0))
        left.append(p + nrm * a)
        right.append(p - nrm * b)
    return shapely.Polygon(np.vstack([left, right[::-1]]))


def axis_line(project, el, sid, grade=None):
    """Its line (shapely LineString, local): its own, or the Alignment's it follows; None for an Area."""
    from . import grading

    prm = params(el)
    if prm["Shape"] != LINEAR:
        return None
    if prm["Follows"]:
        arm_el = armature_of(project, prm["Follows"], sid)
        if arm_el is None:
            return None
        if grade is None:
            from .sampling import GradeSampler

            grade = GradeSampler(project, sid)
        return grading.Design(project, arm_el, grade.sample).arm.line
    pts = prm["points"]
    return shapely.LineString(pts[:, :2]) if pts is not None and len(pts) >= 2 else None


def set_stations(project, el, sts, sid=states.BASE):
    """Its stations, all at once (each given a key if it has none). Returns the element now holding it."""
    used = {x.get("key") for x in sts if x.get("key")}
    out = []
    for x in sts:
        x = {"key": x.get("key"), "station": float(x.get("station") or 0.0),
             "width": None if x.get("width") in (None, "", 0, 0.0) else float(x["width"]),
             "offset": None if x.get("offset") in (None, "") else float(x["offset"])}  # fmt: skip
        if not x["key"]:
            k = 1
            while f"s{k}" in used:
                k += 1
            x["key"] = f"s{k}"
            used.add(x["key"])
        out.append(x)
    out.sort(key=lambda x: x["station"])
    return edit(project, el, sid, Stations=json.dumps(out))


def _strip(line, width, side):
    if side == "left":
        return line.buffer(width, single_sided=True, cap_style="flat", join_style="mitre")
    if side == "right":
        return line.buffer(-width, single_sided=True, cap_style="flat", join_style="mitre")
    return line.buffer(width / 2.0, cap_style="flat", join_style="mitre")


def _outline_and_lines(poly, lines, step=None):
    """The polygon's rings and the lines (clipped to it) as points and edges for a constrained triangulation."""
    pts, edges = [], []
    for ring in [poly.exterior, *poly.interiors]:
        c = np.asarray(ring.coords, float)[:-1, :2]
        start = len(pts)
        pts.extend(c.tolist())
        edges += [(start + i, start + (i + 1) % len(c)) for i in range(len(c))]
    for line in lines:
        for piece in shapely.get_parts(shapely.intersection(line, poly.buffer(-1e-6))):
            if piece.geom_type != "LineString" or piece.length < 1e-6:
                continue
            c = np.asarray((shapely.segmentize(piece, step) if step else piece).coords, float)[:, :2]
            start = len(pts)
            pts.extend(c.tolist())
            edges += [(start + i, start + i + 1) for i in range(len(c) - 1)]
    return pts, edges


def _mesh(poly, spacing, creases=()):
    """A polygon (with holes) as triangles with points inside every `spacing` and along its
    edges, so its top can follow the ground: (xy (k, 2), tris (m, 3), boundary edges (e, 2)).
    creases: lines across it the triangles' edges keep to (0.62.0: where the ground's slope changes)."""
    poly = shapely.segmentize(poly, spacing)
    pts, edges = _outline_and_lines(poly, creases, spacing / 2.0)
    x0, y0, x1, y1 = poly.bounds
    gx, gy = np.meshgrid(np.arange(x0 + spacing / 2, x1, spacing), np.arange(y0 + spacing / 2, y1, spacing))
    inner = np.column_stack([gx.ravel(), gy.ravel()])
    if len(inner):
        keep = shapely.contains_xy(poly.buffer(-spacing * 0.3), inner[:, 0], inner[:, 1])
        inner = inner[keep]
    xy = np.vstack([np.asarray(pts, float), inner]) if len(inner) else np.asarray(pts, float)
    return _triangulated(xy, edges, poly)


def _triangulated(xy, edges, poly=None):
    """Points and constraint edges (index pairs) as (xy, tris, the outline's edges facing out). With poly, the
    triangles kept are those inside it (0.67.0: lines across it that cross each other, rows on the inside of a curve,
    made the triangulation's own inside-or-out count take strips between them for holes: a path missing its top)."""
    import pythoncdt as cdt

    xy, inv = np.unique(np.round(np.asarray(xy, float), 9), axis=0, return_inverse=True)
    inv = inv.ravel()
    e = np.array([(inv[i], inv[j]) for i, j in edges if inv[i] != inv[j]], np.uint32)
    t = cdt.Triangulation(cdt.VertexInsertionOrder.AS_PROVIDED, cdt.IntersectingConstraintEdges.TRY_RESOLVE, 0.0)
    t.insert_vertices(np.ascontiguousarray(xy))
    t.insert_edges(cdt_edges(e))  # (0.105.32: the type Windows takes too)
    if poly is None:
        t.erase_outer_triangles_and_holes()
    else:
        t.erase_super_triangle()
    v = t.vertices_array()
    xy = np.column_stack([v["x"], v["y"]])
    tris = t.triangles_array()["vertices"].astype(np.int64)
    if poly is not None and len(tris):
        c = xy[tris].mean(axis=1)
        a, b = xy[tris[:, 1]] - xy[tris[:, 0]], xy[tris[:, 2]] - xy[tris[:, 0]]
        area = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        longest = np.max(np.stack([np.hypot(*a.T), np.hypot(*b.T), np.hypot(*(b - a).T)]), axis=0)
        flat = area <= 1e-6 * np.maximum(longest, 1e-9) ** 2  # (a sliver along a straight edge, its points in a line)
        tris = tris[shapely.contains_xy(poly, c[:, 0], c[:, 1]) & ~flat]
    # the outline's edges: those used by one triangle only
    allE = np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    uniq, count = np.unique(allE, axis=0, return_counts=True)
    once = {tuple(x) for x in uniq[count == 1]}
    if poly is not None and once:  # (0.78.0) only edges on the outline: a flat sliver taken out inside left two walls
        oe = np.array(sorted(once), np.int64)
        mid = (xy[oe[:, 0]] + xy[oe[:, 1]]) / 2.0
        on = shapely.distance(poly.boundary, shapely.points(mid)) < 1e-3  # (points noded to 1e-4)
        once = {tuple(x) for x in oe[on].tolist()}
    border = []
    for tri in tris:  # in each triangle's own (counter-clockwise) order, so the walls face out
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            if (min(a, b), max(a, b)) in once:
                border.append((a, b))
    return xy, tris, np.asarray(border, np.int64).reshape(-1, 2)


# ---------- paving built from the design (0.64.0)
#
# Fen 261214: "Rather than try to 'fix' contour issues, I'd rather have the underlying geometry of the hardscape be
# well formed ... mesh panels oriented across the hardscape over regular increments along the alignment"; 261215: "I
# like this responsive idea". A hardscape that follows an Alignment or an Area takes its top from that operation's
# design (Design.base_z), not from the terrain's triangles under it, and is built of panels: rows straight across it
# where the line needs one (its stations, its corners, a change of grade, and along a curve or a vertical curve as
# often as keeps every panel within PANEL_TOL_IN of the true shape), no longer than the Alignment's Longest panel
# when one is set, the cross-section's own lines (a crown, a swale) along it. An Area's paving is its outline's own
# triangles. Points are added only where a triangle would leave the design by more than PANEL_TOL_IN.

PANEL_TOL_IN = (
    0.25  # a panel within this of the true shape (inches); the project's own since 0.78.0 (panel_tolerance)
)
FACES = (("ngons", "Flat faces (n-gons)"), ("triangles", "Triangles"))  # 0.78.0: how bodies are made of faces
FACES_TIP = (
    "Flat faces: each flat part of a hardscape (a court's top, a straight run of path at one grade, a side) is one "
    "face, as Geometry Nodes' n-gons; in the IFC a polygonal face set. Triangles: every face split into triangles, "
    "as until 0.78"
)
PANEL_TOL_TIP = (
    "How closely paving and the design surfaces under it follow the design (inches): a design's points and a paving "
    "panel's edges only where its shape or grade changes by more than this"
)


def faces_mode(project) -> str:
    """How hardscape bodies are made: "ngons" (flat faces, the default since 0.78.0) or "triangles"."""
    v = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("HardscapeFaces") if project else None
    return v if v in dict(FACES) else "ngons"


def set_faces_mode(project, m: str) -> None:
    if m not in dict(FACES):
        raise ValueError(f"faces {m!r}")
    project.set_pset(project.ifc_project, "Ridge_Project", {"HardscapeFaces": m})


def panel_tolerance_in(project) -> float:
    """The panel tolerance in inches (PANEL_TOL_IN unless set)."""
    v = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("PanelTolerance") if project else None
    try:
        return float(v) if v is not None and float(v) > 0 else PANEL_TOL_IN
    except (TypeError, ValueError):
        return PANEL_TOL_IN


def panel_tolerance(project) -> float:
    """The panel tolerance in project units."""
    return panel_tolerance_in(project) * INCH * _ft(project)


def set_panel_tolerance(project, inches: float) -> None:
    v = float(inches)
    if not 0.01 <= v <= 12.0:
        raise ValueError("The panel tolerance must be between 0.01 and 12 inches")
    project.set_pset(project.ifc_project, "Ridge_Project", {"PanelTolerance": v})


DESIGN_HOLDS_FT = 0.25  # the terrain within this of the design: the design is what was built there
ROW_STEP_FT = 0.5  # how closely the line is looked at to find its rows


class DesignTop:
    """The paving's top as the operation it follows designs it: the design's heights inside the operation's base
    where the terrain still agrees with it (another operation later in the list may have changed the ground), the
    terrain's elsewhere. Called with points (n, 2): heights (n,)."""

    def __init__(self, design, grade, ft):
        self.design, self.grade = design, grade
        self.hold = DESIGN_HOLDS_FT * ft
        self.region = design.region.buffer(1e-3 * ft)

    def __call__(self, xy):
        xy = np.asarray(xy, float).reshape(-1, 2)
        g = np.asarray(self.grade.sample(xy), float)
        z = g.copy()
        inside = np.flatnonzero(shapely.contains_xy(self.region, xy[:, 0], xy[:, 1]))
        if len(inside):
            d = np.asarray(self.design.base_z(xy[inside]), float)
            ok = np.isfinite(d) & (~np.isfinite(g[inside]) | (np.abs(d - g[inside]) <= self.hold))
            z[inside[ok]] = d[ok]
        return z

    def held(self, xy) -> np.ndarray:
        """Where the design is what the terrain holds (a mask)."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        out = np.zeros(len(xy), bool)
        inside = np.flatnonzero(shapely.contains_xy(self.region, xy[:, 0], xy[:, 1]))
        if len(inside):
            g = np.asarray(self.grade.sample(xy[inside]), float)
            d = np.asarray(self.design.base_z(xy[inside]), float)
            out[inside] = np.isfinite(d) & (~np.isfinite(g) | (np.abs(d - g) <= self.hold))
        return out

    def agrees(self, xy) -> bool:
        """Whether the design is what the terrain holds over most of these points (an operation switched off, or
        graded over by another: the paving follows the terrain as before)."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        inside = shapely.contains_xy(self.region, xy[:, 0], xy[:, 1])
        if not inside.any():
            return False
        g = np.asarray(self.grade.sample(xy[inside]), float)
        d = np.asarray(self.design.base_z(xy[inside]), float)
        ok = np.isfinite(d) & np.isfinite(g) & (np.abs(d - g) <= self.hold)
        return bool(ok.mean() >= 0.5)


def panel_rows(design, tol, longest=0.0, must=(), step=None) -> list:
    """Distances along an Alignment's graded line where its paving has a row straight across: its ends, each
    distance in must (its stations), and wherever the line in plan or in height bends by more than tol between
    two rows (Douglas-Peucker on the line in 3D); then none further apart than longest (0: no limit)."""
    line = design.arm.line
    length = float(line.length)
    if length <= 0:
        return [0.0]
    step = step or max(tol * 24.0, 1e-3)
    corners = [float(line.project(shapely.Point(q))) for q in np.asarray(line.coords, float)[:, :2]]
    keep_d = {0.0, length, *(min(max(float(m), 0.0), length) for m in must)}
    d = np.unique(np.concatenate([np.arange(0.0, length, step), [length], corners, sorted(keep_d)]))
    p = np.asarray(shapely.get_coordinates(shapely.line_interpolate_point(line, d)), float)[:, :2]
    z = np.asarray(design.base_z(p), float)
    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
    xyz = np.column_stack([p, z])
    must_i = sorted({int(np.argmin(np.abs(d - m))) for m in keep_d})
    kept = set(must_i)
    stack = list(zip(must_i[:-1], must_i[1:]))
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        t = ((d[a + 1 : b] - d[a]) / (d[b] - d[a]))[:, None]
        dev = np.linalg.norm(xyz[a + 1 : b] - (xyz[a] + t * (xyz[b] - xyz[a])), axis=1)
        k = int(np.argmax(dev))
        if dev[k] > tol:
            m = a + 1 + k
            kept.add(m)
            stack += [(a, m), (m, b)]
    rows = sorted(float(d[i]) for i in kept)
    if longest and longest > 0:
        out = [rows[0]]
        for b in rows[1:]:
            n = int(math.ceil((b - out[-1]) / longest - 1e-9))
            a = out[-1]
            out += [a + (b - a) * j / n for j in range(1, n)] + [b]
        rows = out
    return rows


SHARP_DEG = 20.0  # a turn of the line in plan this sharp at one point (not a fillet's arc) is a seam


def seam_rows(design, tol, longest=0.0, own=(), step=None) -> list:
    """Distances along an Alignment's graded line where its paving's panel lines are drawn (0.72.0, Fen 261215: "the
    panel lines are very complex and all over the place, they should really be breaking only where stations change
    the slope"): its ends, where its grade changes by more than tol between two of them (Douglas-Peucker on the
    height alone: a curve in plan at one grade is no seam), its sharp corners in plan, its own stations (where its
    width or offset changes: own), then none further apart than longest (0: no limit). The mesh keeps its rows on
    curves (panel_rows); these are the seams shown."""
    line = design.arm.line
    length = float(line.length)
    if length <= 0:
        return [0.0]
    step = step or max(tol * 24.0, 1e-3)
    c = np.asarray(line.coords, float)[:, :2]
    sharp = []
    for i in range(1, len(c) - 1):
        a, b = c[i] - c[i - 1], c[i + 1] - c[i]
        if np.hypot(*a) < 1e-9 or np.hypot(*b) < 1e-9:
            continue
        turn = abs(math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], float(a @ b))))
        if turn > SHARP_DEG:
            sharp.append(float(line.project(shapely.Point(c[i]))))
    keep_d = {0.0, length, *sharp, *(min(max(float(m), 0.0), length) for m in own)}
    d = np.unique(np.concatenate([np.arange(0.0, length, step), [length], sorted(keep_d)]))
    p = np.asarray(shapely.get_coordinates(shapely.line_interpolate_point(line, d)), float)[:, :2]
    z = np.asarray(design.base_z(p), float)
    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
    must_i = sorted({int(np.argmin(np.abs(d - m))) for m in keep_d})
    kept = set(must_i)
    stack = list(zip(must_i[:-1], must_i[1:]))
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        t = (d[a + 1 : b] - d[a]) / (d[b] - d[a])
        dev = np.abs(z[a + 1 : b] - (z[a] + t * (z[b] - z[a])))
        k = int(np.argmax(dev))
        if dev[k] > tol:
            m = a + 1 + k
            kept.add(m)
            stack += [(a, m), (m, b)]
    rows = sorted(float(d[i]) for i in kept)
    if longest and longest > 0:
        out = [rows[0]]
        for b in rows[1:]:
            n = int(math.ceil((b - out[-1]) / longest - 1e-9))
            a = out[-1]
            out += [a + (b - a) * j / n for j in range(1, n)] + [b]
        rows = out
    return rows


def row_lines(line, rows, reach) -> list:
    """A line straight across line at each distance in rows, reach to either side."""
    out = []
    length = float(line.length)
    for d in rows:
        a = np.asarray(line.interpolate(max(d - 0.01, 0.0)).coords[0][:2])
        b = np.asarray(line.interpolate(min(d + 0.01, length)).coords[0][:2])
        u = b - a
        nu = float(np.hypot(*u))
        if nu <= 0:
            continue
        u /= nu
        n = np.array([-u[1], u[0]])
        c = np.asarray(line.interpolate(d).coords[0][:2])
        out.append(shapely.LineString([c - n * reach, c + n * reach]))
    return out


def panel_mesh(poly, lines, top, tol, rounds=4, spacing=None):
    """The polygon as panels: its outline's own points and the lines across and along it, no grid; then a point
    added in each triangle that leaves top (the design) by more than tol, a few times over. Where the terrain no
    longer holds the design (top.held False: graded over by a later operation), a grid of points every spacing
    follows the terrain there, as before 0.64.0 (0.67.0: one point after another put in thin triangles there, a
    fan). (xy, tris, border)."""
    if lines:  # (0.67.0) noded on a fine grid: rows crossing each other round a tight curve meet at a point of both
        inside = [g for line in lines for g in shapely.get_parts(shapely.intersection(line, poly.buffer(-1e-6)))
                  if g.geom_type == "LineString" and g.length > 1e-6]  # fmt: skip
        noded = shapely.union_all([poly.boundary, *inside], grid_size=1e-4)
        pieces = [g for g in shapely.get_parts(noded) if g.geom_type == "LineString" and g.length > 0]
        pts, edges = [], []
        for g in pieces:
            c = np.asarray(g.coords, float)[:, :2]
            start = len(pts)
            pts.extend(c.tolist())
            edges += [(start + i, start + i + 1) for i in range(len(c) - 1)]
    else:
        pts, edges = _outline_and_lines(poly, lines)
    held = getattr(top, "held", None)
    if held is not None and spacing:
        x0, y0, x1, y1 = poly.bounds
        gx, gy = np.meshgrid(np.arange(x0 + spacing / 2, x1, spacing), np.arange(y0 + spacing / 2, y1, spacing))
        g = np.column_stack([gx.ravel(), gy.ravel()])
        if len(g):
            g = g[shapely.contains_xy(poly.buffer(-spacing * 0.3), g[:, 0], g[:, 1])]
        if len(g):
            g = g[~held(g)]
            pts = list(pts) + g.tolist()
    xy, tris, border = _triangulated(pts, edges, poly)
    for _ in range(rounds):
        if not len(tris):
            break
        z = top(xy)
        c = xy[tris].mean(axis=1)
        mids = [(xy[tris[:, i]] + xy[tris[:, j]]) / 2.0 for i, j in ((0, 1), (1, 2), (2, 0))]
        err = np.abs(top(c) - z[tris].mean(axis=1))
        for k, m in enumerate(mids):
            i, j = ((0, 1), (1, 2), (2, 0))[k]
            err = np.maximum(err, np.abs(top(m) - (z[tris[:, i]] + z[tris[:, j]]) / 2.0))
        bad = np.isfinite(err) & (err > tol)
        if not bad.any():
            break
        if held is not None:  # (where the terrain is followed, its grid is enough)
            bad &= held(c)
            if not bad.any():
                break
        extra = c[bad]
        pts = list(xy.tolist()) + extra.tolist()
        edges = [tuple(e) for e in border.tolist()] + [e for e in _inner_constraints(xy, tris, lines)]
        xy, tris, border = _triangulated(pts, edges, poly)
    return xy, tris, border


def _inner_constraints(xy, tris, lines) -> list:
    """The triangles' edges that lie along the lines (kept as constraints when points are added)."""
    if not lines:
        return []
    allE = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    mid = (xy[allE[:, 0]] + xy[allE[:, 1]]) / 2.0
    near = shapely.dwithin(shapely.union_all(lines), shapely.points(mid), 1e-6)
    return [tuple(e) for e in allE[near].tolist()]


def base_at(project, el, sid, grade, xy, ground):
    """The height a hardscape's top is laid on at a point (before its offset): the design it follows where its panels
    take it from that (design_mesh), else ground (the finished grade there)."""
    from . import grading

    prm = params(el)
    if not prm.get("Follows") or prm["Shape"] == STAIRS:
        return ground
    arm_el = armature_of(project, prm["Follows"], sid)
    if arm_el is None:
        return ground
    try:
        top = DesignTop(grading.Design(project, arm_el, grade.sample), grade, _ft(project))
        part = footprint(project, el, sid, grade)
        probe = np.vstack([np.asarray(shapely.get_coordinates(part.boundary), float)[:, :2], [xy]])
        if not top.agrees(probe):
            return ground
        z = float(top(np.asarray([xy], float))[0])
    except Exception as e:  # (said, never silently: the finished grade there)
        log.caught(e, f"{el.Name}'s top at a spot")
        return ground
    return z if np.isfinite(z) else ground


def _panel_lines(project, el, sid, grade, part, prm):
    """(the lines across and along a part of a hardscape that follows a design: its seams, top, tol), or None when
    it follows none or the terrain no longer holds that design there. Raises when it can't be worked out."""
    from . import grading
    from . import stations as st_mod

    if not prm.get("Follows") or prm["Shape"] == STAIRS:
        return None
    arm_el = armature_of(project, prm["Follows"], sid)
    if arm_el is None:
        return None
    ft = _ft(project)
    tol = panel_tolerance(project)
    design = grading.Design(project, arm_el, grade.sample)
    top = DesignTop(design, grade, ft)
    probe = np.asarray(part.exterior.coords, float)[:, :2]
    probe = np.vstack([probe, np.asarray(part.representative_point().coords, float)[:, :2]])
    if not top.agrees(probe):
        return None
    lines, seams = [], []
    if design.kind == grading.LINEAR:
        must = []
        try:
            lay = st_mod.layout(project, arm_el)
            must = [float(s.distance) for s in lay.stations if s.distance is not None]
        except Exception as e:  # (said, never silently: rows at its corners and grades only)
            log.caught(e, f"{el.Name}'s stations for its panels")
        own = [float(x.get("station") or 0.0) * ft for x in stations(el)]  # (its own widths, offsets)
        must += own
        longest = float(grading.params(arm_el).get("LongestPanel") or 0.0)  # (project units)
        rows = panel_rows(design, tol, longest, must, ROW_STEP_FT * ft)
        reach = 2.0 * float(np.sqrt(max(part.area, 1e-9))) + float(part.length)
        along = [shapely.LineString(np.asarray(v, float)[:, :2]) for v in design.section_lines(2.0 * ft).values()
                 if len(v) >= 2]  # fmt: skip
        lines = row_lines(design.arm.line, rows, reach) + along
        # (0.72.0: the seams shown are only where its grade changes; its mesh keeps the curve's rows)
        seams = row_lines(design.arm.line, seam_rows(design, tol, longest, own, ROW_STEP_FT * ft), reach) + along
    else:  # an Area (0.72.0, Fen 261215, the court: 1,240 triangles): its inside's own triangles, no fill
        off = design.offsets()
        if off is not None:
            lines = [shapely.LineString(e) for e in off.edges]
            seams = [shapely.LineString(e) for e in off.creases()]
    return lines, top, tol, seams


def design_mesh(project, el, sid, grade, part, prm):
    """(xy, tris, border, top) of a part of a hardscape built from the design it follows, or None when it follows
    none (or the terrain no longer holds that design there: then the grid as before)."""
    try:
        got = _panel_lines(project, el, sid, grade, part, prm)
        if got is None:
            return None
        lines, top, tol, _seams = got
        spacing = max(float(prm.get("Spacing") or 2.0), 0.25) * _ft(project)
        xy, tris, border = panel_mesh(part.buffer(0), lines, top, tol, spacing=spacing)
    except Exception as e:  # (said, never silently: the grid that follows the terrain, as before 0.64.0)
        log.caught(e, f"{el.Name}'s panels")
        return None
    return xy, tris, border, top


def panel_lines(project, el, sid, grade=None, heights=False) -> list:
    """The paving's panel lines (its seams) as drawn in plan (0.67.0, Fen 261215: "I would like the seam lines in
    QGIS too, its important in 2D"): its rows across and the cross-section's lines along it, within its outline; []
    when it follows no design or its Show panel lines is off. [shapely LineString, local]; with heights (0.70.0,
    Blender: "I am not seeing the seam lines in either QGIS or Blender"), [(n, 3) local] on the paving's top."""
    prm = params(el)
    if not prm.get("ShowPanels", True) or not prm.get("Follows") or prm["Shape"] == STAIRS:
        return []
    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    try:
        poly = footprint(project, el, sid, grade)
    except HardscapeError:
        return []
    out = []
    for part in shapely.get_parts(poly):
        if part.geom_type != "Polygon" or part.area <= 0:
            continue
        try:
            got = _panel_lines(project, el, sid, grade, part, prm)
        except Exception as e:  # (said: no seams drawn for it)
            log.caught(e, f"{el.Name}'s panel lines")
            continue
        if got is None:
            continue
        inner = part.buffer(-1e-6)
        for line in got[3]:
            pieces = [g for g in shapely.get_parts(shapely.intersection(line, inner))
                      if g.geom_type == "LineString" and g.length > 1e-3]  # fmt: skip
            if not heights:
                out += pieces
                continue
            for g in pieces:
                xy = np.asarray(shapely.segmentize(g, _ft(project)).coords, float)[:, :2]
                z = np.asarray(got[1](xy), float) + _offset_at(project, el, sid, grade, prm, xy)
                if np.isfinite(z).all():
                    out.append(np.column_stack([xy, z]))
    return out


def _offset_at(project, el, sid, grade, prm, xy) -> np.ndarray:
    """(n,) how far a hardscape's top is above what it is laid on at points (its Offset, or its stations' offsets
    along it), project units: as spots.top_at."""
    off = np.full(len(xy), float(prm.get("Offset") or 0.0))
    sts = stations(el)
    if any(x.get("offset") is not None for x in sts):
        line = axis_line(project, el, sid, grade)
        d = shapely.line_locate_point(line, shapely.points(xy)) / _ft(project)
        off = np.array([along(sts, "offset", float(prm.get("Offset") or 0.0), float(t)) for t in d])
    return off * INCH * _ft(project)


class Solid:
    """One layer of a hardscape as a closed mesh: verts (n, 3) local, tris (m, 3) facing out; faces (0.78.0): its flat
    faces (facets.Face: outline, holes, the triangles they were) when bodies are made of them, else None."""

    def __init__(self, name, material, verts, tris, area, thickness):
        self.name, self.material = name, material
        self.verts, self.tris = verts, tris
        self.area, self.thickness = area, thickness  # sq ft-units, project units
        self.faces = None

    @property
    def volume(self) -> float:
        return self.area * self.thickness


def solids(project, el, sid, grade=None) -> list[Solid]:
    """el's layers as closed solids, top down: the top on the finished grade plus the offset."""
    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    prm = params(el)
    ft = _ft(project)
    if prm["Shape"] == STAIRS:  # (0.46) the steps themselves, in what its first layer is
        v, f, outline, fl = stair_flight(project, el, sid, grade)
        if not len(v):
            raise HardscapeError(fl.problem or "Its steps couldn't be worked out")
        lay = layers(project, el)
        mat = lay[0][0] if lay else "Concrete"
        return [Solid(f"{el.Name} · {mat}", mat, v, f, float(outline.area), max(fl.rise, 1e-6) + float(prm["Depth"])
                      * INCH * ft)]  # fmt: skip
    poly = footprint(project, el, sid, grade)
    if poly.is_empty or poly.area <= 0:
        raise HardscapeError("Its outline is empty")
    parts = list(poly.geoms) if hasattr(poly, "geoms") else [poly]
    lay = layers(project, el)
    if not lay:
        raise HardscapeError("It has no layers")
    spacing = max(float(prm.get("Spacing") or 2.0), 0.25) * ft
    offset = float(prm.get("Offset") or 0.0) * INCH * ft
    sts = stations(el)
    line = axis_line(project, el, sid, grade) if any(x.get("offset") is not None for x in sts) else None
    creases = grade_breaks(project, el, sid, grade, poly)
    ngons, tol = faces_mode(project) == "ngons", panel_tolerance(project)  # (0.78.0: flat faces, within ¼")
    out = {}
    for part in parts:
        if not part.geom_type == "Polygon" or part.area <= 0:
            continue
        built = design_mesh(project, el, sid, grade, part, prm)
        if built is not None:  # (0.64.0: panels, its top as the design makes it)
            xy, tris, border, top_of = built
            z = np.asarray(top_of(xy), float)
        else:
            xy, tris, border = _mesh(part, spacing, creases)
            z = np.asarray(grade.sample(xy), float)
        if not np.all(np.isfinite(z)):
            raise HardscapeError("Part of it is off the terrain")
        top = z + offset
        if line is not None:  # its stations' offsets, blended along its line (0.18)
            d = shapely.line_locate_point(line, shapely.points(xy)) / ft
            base = float(prm.get("Offset") or 0.0)
            top = z + np.array([along(sts, "offset", base, float(q)) for q in d]) * INCH * ft
        area = float(part.area)
        for k, (mat, inches) in enumerate(lay):
            t = inches * INCH * ft
            bottom = top - t
            if k == len(lay) - 1:
                # raised above the grade (an offset up, Fen 261125: "a gap forms"): the base goes down
                # to the ground, so the hardscape stands on it with no gap
                bottom = np.minimum(bottom, z)
                t = float(np.mean(top - bottom))
            v, f = _closed(xy, tris, border, top, bottom)
            pf = None
            if ngons:  # (0.78.0) its top and bottom each flat part one face, its sides one face to a straight run
                from . import facets

                try:
                    pf = facets.complete(facets.merge(v, f, tol), f)
                except Exception as e:  # (said: that part as triangles)
                    log.caught(e, f"{el.Name}'s flat faces")
            if k in out:
                n = len(out[k].verts)
                nf = len(out[k].tris)
                out[k].verts = np.vstack([out[k].verts, v])
                out[k].tris = np.vstack([out[k].tris, f + n])
                out[k].area += area
                if out[k].faces is not None and pf is not None:
                    out[k].faces += [facets.shifted(x, n, nf) for x in pf]
                else:
                    out[k].faces = None
            else:
                out[k] = Solid(f"{el.Name} · {mat}", mat, v, f, area, t)
                out[k].faces = pf
            top = bottom
    return [out[k] for k in sorted(out)]


CREASE_PCT = 0.5  # the slope along the line changes by more than this (percent): a crease across the paving


def grade_breaks(project, el, sid, grade, poly) -> list:
    """Lines straight across a hardscape that follows an Alignment, where the Alignment's grade changes along it by
    more than CREASE_PCT: at its stations and its vertices (0.62.0, Fen 261214: "when the slopes along an alignment
    [change], there is a crease in the hardscape ... so landings become visualized"; the paving's grid of points
    smeared a grade break over the triangles round it). Empty for anything else."""
    from . import grading
    from . import stations as st_mod

    prm = params(el)
    if prm["Shape"] != LINEAR or not prm.get("Follows"):
        return []
    arm_el = armature_of(project, prm["Follows"], sid)
    if arm_el is None:
        return []
    try:
        lay = st_mod.layout(project, arm_el)
        line = shapely.LineString(np.asarray(lay.line, float)[:, :2])
        design = grading.Design(project, arm_el, grade.sample)
        ds = {float(s.distance) for s in lay.stations if s.distance is not None}
        ds |= {float(line.project(shapely.Point(q))) for q in np.asarray(lay.line, float)[:, :2]}
    except Exception as e:  # (said, never silently: the paving drawn without its creases)
        log.caught(e, f"{el.Name}'s grade breaks")
        return []
    ft = _ft(project)
    h = 1.0 * ft  # (the slope a foot either side)
    reach = 2.0 * float(np.sqrt(max(poly.area, 1e-9))) + float(poly.length)  # (across all of it)
    out = []
    for d in sorted(ds):
        if d - h < 0 or d + h > line.length:
            continue
        p = [np.asarray(line.interpolate(x).coords[0][:2]) for x in (d - h, d, d + h)]
        z = np.asarray(design.base_z(np.array(p)), float)
        if not np.isfinite(z).all():
            continue
        before, after = (z[1] - z[0]) / h, (z[2] - z[1]) / h
        if abs(after - before) * 100.0 <= CREASE_PCT:
            continue
        u = p[2] - p[0]
        u = u / (np.hypot(*u) or 1.0)
        n = np.array([-u[1], u[0]])
        out.append(shapely.LineString([p[1] - n * reach, p[1] + n * reach]))
    return out


def stair_line(project, el, sid, grade):
    """Stairs' line (n, 2) and the heights at its two ends (local): its own line, the bottom on the ground and the
    top on the ground or at its Top elevation; or the Alignment it follows between its two stations, at the graded
    heights there."""
    from . import grading
    from . import stations as st_mod

    prm = params(el)
    if prm["Follows"]:
        arm_el = armature_of(project, prm["Follows"], sid)
        if arm_el is None:
            raise HardscapeError(f"It follows {prm['Follows']}, which isn't in this iteration")
        lay = st_mod.layout(project, arm_el)
        at = {s.key: s for s in lay.stations}
        a, b = at.get(prm.get("FromStation")), at.get(prm.get("ToStation"))
        if a is None or b is None or a.distance is None or b.distance is None:
            raise HardscapeError("Choose the two stations of the Alignment it runs between")
        d0, d1 = sorted((float(a.distance), float(b.distance)))
        line = shapely.ops.substring(shapely.LineString(lay.line), d0, d1)
        xy = np.asarray(line.coords, float)[:, :2]
        if len(xy) < 2:
            raise HardscapeError("Its two stations are at the same place")
        design = grading.Design(project, arm_el, grade.sample)
        z = design.base_z(xy[[0, -1]])
        return xy, float(z[0]), float(z[-1])
    pts = prm["points"]
    if pts is None or len(pts) < 2:
        raise HardscapeError("Draw its line, walking up or down")
    xy = np.asarray(pts, float)[:, :2]
    z = np.asarray(grade.sample(xy[[0, -1]]), float)
    if not np.isfinite(z).all():
        raise HardscapeError("An end of it is off the terrain")
    top = float(prm.get("TopElevation") or 0.0)
    z1 = top - float(project.origin[2]) if top else float(z[1])
    return xy, float(z[0]), z1


def stair_flight(project, el, sid, grade):
    """(verts, tris, outline, Flight) of stairs (ridge_core.stairs)."""
    import shapely.ops  # noqa: F401 (substring)

    from . import stairs

    prm = params(el)
    ft = _ft(project)
    xy, z0, z1 = stair_line(project, el, sid, grade)
    width = float(prm["Width"] or 0.0) * ft
    if width <= 0 and prm["Follows"]:
        from . import grading

        width = float(grading.Design(project, armature_of(project, prm["Follows"], sid), grade.sample)
                      .profile.base_width)  # fmt: skip
    if width <= 0:
        raise HardscapeError("Give the stairs a width")
    inch = INCH * ft
    return stairs.steps(xy, z0, z1, width, float(prm["Rise"]) * inch, float(prm["Run"]) * inch,
                        float(prm["Depth"]) * inch, ft)  # fmt: skip


def _closed(xy, tris, border, top, bottom):
    n = len(xy)
    v = np.vstack([np.column_stack([xy, top]), np.column_stack([xy, bottom])])
    up = tris  # counter-clockwise from above: facing up
    down = tris[:, ::-1] + n
    a, b = border[:, 0], border[:, 1]
    walls = np.vstack([np.column_stack([a, a + n, b]), np.column_stack([b, a + n, b + n])])
    return v, np.vstack([up, down, walls])


def excavation(project, el, sid, grade=None) -> float:
    """The ground dug out for el (project units³): its outline × how far its bottom is below the
    finished grade (0 when Cut the terrain is off)."""
    prm = params(el)
    if not prm.get("CutTerrain", True):
        return 0.0
    ft = _ft(project)
    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    depth = sum(t for _m, t in layers(project, el)) * INCH * ft - float(prm.get("Offset") or 0.0) * INCH * ft
    return max(depth, 0.0) * float(footprint(project, el, sid, grade).area)


def summary(project, el, sid, grade=None) -> str:
    """One line: its layers, area and volumes, in plain words."""
    try:
        ss = solids(project, el, sid, grade)
    except HardscapeError as e:
        return f"Problem: {e}"
    from . import earthworks

    imperial = not project.length_unit.is_metric
    area = ss[0].area if ss else 0.0
    vol = sum(s.volume for s in ss)
    ex = excavation(project, el, sid, grade)
    if imperial:
        return (f"{area / _ft(project) ** 2:,.0f} sq ft · {earthworks.cubic_yards(vol, project):,.1f} yd³ built"
                + (f" · {earthworks.cubic_yards(ex, project):,.1f} yd³ dug out" if ex else ""))  # fmt: skip
    m = project.length_unit.metres
    return f"{area * m * m:,.1f} m² · {vol * m**3:,.2f} m³ built" + (f" · {ex * m**3:,.2f} m³ dug out" if ex else "")


def footprints(project, sid, grade=None) -> list:
    """[(element, outline)] of every hardscape shown in sid that can be worked out."""
    out = []
    for el in elements(project, sid):
        try:
            out.append((el, footprint(project, el, sid, grade)))
        except HardscapeError:  # (said on the item itself)
            pass
    return out


CONTOURS_OVER_FT = 0.1  # contours over hardscape: this far above its top (its mesh is coarser than the terrain's)


def contour_lift(project, sid, xy, grade=None) -> tuple:
    """How far a contour must be raised at each point to show over the hardscape there (0.58.0, Fen 261213: "Ideally
    contours would show above hardscape, so we can see how the hardscape interacts with the contours and terrain"):
    inside a hardscape's outline its top's offset above the grade plus a margin, elsewhere 0. Returns (the lifts,
    a key saying what they were worked out from)."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    lift = np.zeros(len(xy))
    key = []
    ft = _ft(project)
    pts = shapely.points(xy) if len(xy) else None
    for el, poly in footprints(project, sid, grade):
        if poly is None or poly.is_empty:
            continue
        up = max(float(params(el).get("Offset") or 0.0) * INCH * ft, 0.0) + CONTOURS_OVER_FT * ft
        key.append((el.GlobalId, round(up, 4), tuple(round(v, 2) for v in poly.bounds), round(poly.area, 2)))
        if pts is not None:
            inside = shapely.contains_xy(poly, xy[:, 0], xy[:, 1])
            lift = np.where(inside, np.maximum(lift, up), lift)
    return lift, repr(sorted(key))


# ---------- the IFC body (Refresh) ----------


def write_bodies(project, grade=None) -> int:
    """Each Base hardscape's solids as its Body (one closed IfcTriangulatedFaceSet per layer,
    styled by its material) and its outline as FootPrint, for other IFC viewers. Derived: worked
    out at every Refresh, written when it changed. Returns how many were written (0.51: it returned how many
    there are, which `HostSession.redraw_needed` read as "hardscape changed": QGIS drew every layer again at
    every Refresh of a project with any hardscape in it)."""
    m = project.model
    n = 0
    for el in elements(project, states.BASE):
        if el.Representation is None and states.representations(el):  # (state-only: not here)
            continue
        try:
            ss = solids(project, el, states.BASE, grade)
            poly = footprint(project, el, states.BASE, grade)
        except HardscapeError:
            continue
        # 0.50 (review 261211): written only when it changed. It was made again at every Refresh (new numbers
        # each time, a few entities left behind, the model counted as changed); the key of what it was made from
        # is kept on it, and at the same key nothing is touched.
        h = hashlib.sha1()
        for s in ss:
            h.update(np.round(np.asarray(s.verts, float), 4).tobytes())
            h.update(np.asarray(s.tris, np.int64).tobytes())
            h.update(str(s.material).encode())
            if s.faces is not None:  # (0.78.0: made of flat faces)
                h.update(repr([(f.outer, f.holes) for f in s.faces]).encode())
        h.update(shapely.to_wkb(poly, output_dimension=2))
        key = h.hexdigest()[:16]
        have = {r.RepresentationIdentifier for r in el.Representation.Representations} if el.Representation else set()
        if (cached_pset(el, PSET) or {}).get("BodyKey") == key and {"Body", "FootPrint"} <= have:
            continue
        keep = []
        if el.Representation is not None:
            for r in list(el.Representation.Representations):
                if r.RepresentationIdentifier in ("Body", "FootPrint"):
                    ifcopenshell.api.run("geometry.unassign_representation", m, product=el, representation=r)
                    ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
                else:
                    keep.append(r)
        items = []
        for s in ss:
            pl = m.createIfcCartesianPointList3D(np.round(s.verts, 4).tolist())
            if s.faces is not None:  # (0.78.0) each flat part one face: IfcPolygonalFaceSet
                faces = []
                for f in s.faces:
                    outer = [i + 1 for i in f.outer]
                    if f.holes:
                        holes = [[i + 1 for i in h] for h in f.holes]
                        faces.append(m.createIfcIndexedPolygonalFaceWithVoids(outer, holes))
                    else:
                        faces.append(m.createIfcIndexedPolygonalFace(outer))
                fs = m.createIfcPolygonalFaceSet(pl, True, faces, None)
            else:
                fs = m.createIfcTriangulatedFaceSet(pl, None, True, (s.tris + 1).tolist(), None)
            items.append(fs)
            try:
                mat = material(project, s.material)
                style = next((st for st in m.by_type("IfcSurfaceStyle") if st.Name == mat.Name), None)
                if style is not None:
                    ifcopenshell.api.run("style.assign_item_style", m, item=fs, style=style)
            except Exception as e:  # noqa: BLE001
                from . import log

                log.caught(e, "styling a hardscape layer")
        body = m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", items)
        rings = [poly] if poly.geom_type == "Polygon" else list(poly.geoms)
        curves = []
        for ring in rings:
            c = np.asarray(ring.exterior.coords, float)[:-1, :2]
            pl2 = m.createIfcCartesianPointList2D(np.round(c, 4).tolist())
            idx = list(range(1, len(c) + 1)) + [1]
            curves.append(m.createIfcIndexedPolyCurve(pl2, [m.createIfcLineIndex(idx)], False))
        fp = m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "GeometricCurveSet",
                                            [m.createIfcGeometricCurveSet(curves)])  # fmt: skip
        old = el.Representation
        el.Representation = m.createIfcProductDefinitionShape(None, None, [*keep, body, fp])
        if old is not None:
            m.remove(old)
        project.set_pset(el, PSET, {"BodyKey": key})
        n += 1
    return n


# ---------- the kind ----------


@kinds.register
class HardscapeKind(kinds.ElementKind):
    key = KIND
    label = "Hardscape"
    ifc_class = "IfcBuiltElement"  # (IfcPavement; 0.46 IfcStair too)
    pset = PSET


def length_of(project, el, sid, grade=None) -> float:
    """A Linear hardscape's length along its line (project units), 0 for an Area."""
    prm = params(el)
    if prm["Shape"] != LINEAR:
        return 0.0
    if prm["Follows"]:
        from . import grading
        from .sampling import GradeSampler

        a = armature_of(project, prm["Follows"], sid)
        grade = grade or GradeSampler(project, sid)
        return float(grading.Design(project, a, grade.sample).arm.line.length) if a is not None else 0.0
    pts = prm["points"]
    return float(shapely.LineString(pts[:, :2]).length) if pts is not None and len(pts) > 1 else 0.0
