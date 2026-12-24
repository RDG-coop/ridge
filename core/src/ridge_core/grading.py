"""Areas and Alignments: grading along armatures with profiles (design: docs/briefs: design-grading-engine).

* An **Area** (was: pad) is a closed armature. Inside it, its base: a plane at its elevation,
  optionally sloped (slope %, falling toward a direction in degrees from north), or the
  armature's own heights (Keep Z) or the terrain's under it (Project to terrain), filled in
  between. Outside, the profile's sides from its edge (after the profile's base, used as a bench)
  to daylight: cut and fill at their own slopes.
* A **Alignment** is an open armature. Its profile's base runs along it at the armature's height,
  then the sides, to daylight or to a fixed width (a toggle per Alignment).

Both are terrain operations (kinds.OperationKind): the regrade, change detection, cut and fill and
both panels follow without code of their own. Each is an IfcAnnotation with its armature as a 3D
curve ("Axis") and its settings, one property each, in Ridge_Area or Ridge_Linear; its short id
(A1, L1; TINs T1) is Ridge_Operation's Id (IfcAnnotation has no Tag). In a design iteration an
edit hides the Base element and adds an edited copy (Base is never changed), as pads did.
"""

from __future__ import annotations

import json
import math

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import armature, kinds, log, profiles, states
from .project import Chunk
from .pset_cache import cached_pset

AREA, LINEAR = "Area", "Linear"
PSETS = {AREA: "Ridge_Area", LINEAR: "Ridge_Linear"}
PREFIX = {AREA: "A", LINEAR: "L", "TIN": "T", "balance": "B"}  # (B: Balance tries, 0.20.1)
AREA_ZMODES = (("plane", "Plane (elevation and slope)"),) + armature.ZMODES
LINEAR_ZMODES = armature.ZMODES + (("profile", "Profile (by station)"),)  # 0.10.0: heights by station
# Where a side stops (Civil 3D's grading targets; RDG request 0.8.8 "control the rails")
SIDES = (
    ("daylight", "Daylight"),
    ("fixed", "Fixed width"),
    ("elevation", "Target elevation"),
    ("line", "Target line"),
)
MESHES = (("sharp", "Sharp (from the rails)"), ("grid", "Grid (DEM cells)"))
CORNERS = (
    ("round", "Round"),
    ("mitred", "Mitred"),
)  # outside corners of the sides (Fen 0.9.0)  # RDG requests 0.8.8, 0.9.0 (named)
# 0.105.32 (Fen 261223: "Id like project to terrain to be the default height setting"): the Heights of an Area or
# Alignment drawn in an app. (DEFAULTS below is what one already in a file is read with when it says nothing: that
# stays Plane and Keep Z, so no file changes; and an Area drawn in QGIS with an elevation typed is still a plane at
# it.)
NEW_HEIGHTS = "project"
RAIL_DEFAULT = 0.0  # a rail's own fillet radius or resample spacing: 0 none (0.9.0; -1 in 0.8.8 files: none too)
TARGET = "Target"  # a target line (IfcAnnotation "Ridge target"): where a side is graded to
TARGET_PSET = "Ridge_Target"

_COMMON = {
    "Handles": "",  # 0.48 (Fen 261211): a Bezier line's handles (handles_of); "" straight between its points
    "Sides": "daylight",
    "SideWidth": 10.0,
    "TargetElevation": 0.0,
    "TargetLine": "",
    "Mesh": "sharp",
    "Corners": "round",  # Fen 0.9.0: round (a cone round outside corners) or mitred (a sharp crease)
    "Fillet": 0.0,
    "Resample": 0.0,
    "BaseEdgeFillet": RAIL_DEFAULT,
    "BaseEdgeResample": RAIL_DEFAULT,
    "TopOfSlopeFillet": RAIL_DEFAULT,
    "TopOfSlopeResample": RAIL_DEFAULT,
}
DEFAULTS = {
    # AreaAnchor (0.59.0, Fen 261213: the pickleball court's downhill edge at 1044.5, the 2% slope up from that
    # edge): where the Elevation is: "center", "vertex" (AnchorVertex), "edge" (from AnchorVertex to the next,
    # level, the slope square to it: AnchorRises) or "points" (AnchorVertex at Elevation, AnchorVertex2 at
    # Elevation2)
    AREA: {"Elevation": 0.0, "Slope": 0.0, "Direction": 180.0, "ZMode": "plane", "Profile": "", "Offset": 0.0,
           "AreaAnchor": "center", "AnchorVertex": 1, "AnchorVertex2": 2, "Elevation2": 0.0, "AnchorRises": "rises",
           "Inner": "", **_COMMON},
    # ProfileBase (0.42): with Heights: Profile, what the line was before ("project", "keep"): its stations are
    # laid over that; "": a line from before 0.42 (from its start, flat until a grade point). SlopeLimit: steeper
    # stretches are flagged (0: none). BaseLine: the drawn line is the base's "centre", "left" or "right" edge
    # Role (0.45, Fen 261210): "grade" (its own base and sides) or "wall" (a retaining wall dividing its neighbors:
    # ridge_core.wallop), with the wall's thickness and cap
    LINEAR: {"ZMode": "keep", "Profile": "", "Offset": 0.0, "StartFrom": "ground", "StartElevation": 0.0,
             "ProfileBase": "", "SlopeLimit": 0.0, "BaseLine": "centre", "LongestPanel": 0.0, "Role": "grade",
             "WallThickness": 0.67,
             "WallCap": 0.5, "WallTop": "grade", "WallStart": "inside", "WallEnd": "inside", "WallStepHeight": 1.0,
             "WallDaylight": 3.0, "WallTopOffset": 0.0, "WallFootOffset": 0.0,
             "WallGrades": "fixed", "WallSlopeUpper": 0.0, "WallSlopeLower": 0.0, "WallAssembly": "",
             "WallFoundation": 0.0, "WallEmbedment": 0.0, "WallBottom": "stepped", "WallBottomStep": 1.0,
             "WallFootingDepth": 0.0, "WallToe": 0.0, "WallHeel": 0.0, "WallBatter": 0.0,
             "WallBehindSection": "", "WallFrontSection": "",
             "WallType": "neighbors", "WallRetains": "auto", "WallFreeTop": "ground", "WallHeight": 3.0,
             "WallTopStartZ": 0.0, "WallTopEndZ": 0.0, "WallBenchBehind": 0.0, "WallBenchBehindSlope": 0.0,
             "WallDaylightBehind": 3.0, "WallBenchFront": 0.0, "WallBenchFrontSlope": 0.0, "WallDaylightFront": 3.0,
             "WallStartMeet": 50.0, "WallStartSlopeBehind": 3.0, "WallStartSlopeFront": 3.0,
             "WallEndMeet": 50.0, "WallEndSlopeBehind": 3.0, "WallEndSlopeFront": 3.0, **_COMMON},
}  # fmt: skip
NOT_GRADED = ("LongestPanel",)  # (0.64.0: the paving's panels only: the ground isn't graded again for it)
DEFAULT_PROFILE = profiles.Profile("Daylight 1:3", 0.0, 3.0, 3.0)  # an Area's (RDG request 0.8.7)


def default_profile(project, kind) -> profiles.Profile:
    """A new operation's profile (RDG request 0.8.7): an Area 1:3 sides, no base; an Alignment a 6'
    base (1.8 m in a metric project) with 1:3 sides."""
    if kind == LINEAR:
        metric = project.length_unit.is_metric
        return profiles.Profile("Base 1.8 m, 1:3" if metric else "Base 6', 1:3", 1.8 if metric else 6.0, 3.0, 3.0)
    return DEFAULT_PROFILE


# ---------- ids (IFC's Tag) ----------


def tag_of(el) -> str:
    """An operation's short id (A1, L2, T1 …), "" if it has none yet."""
    return str((cached_pset(el, "Ridge_Operation") or {}).get("Id") or "")


def set_tag(project, el, tag: str) -> None:
    project.set_pset(el, "Ridge_Operation", {"Id": tag})


def next_tag(project, kind: str) -> str:
    """The next free short id for a kind: A1, A2 … (Areas), L… (Alignments), T… (TINs)."""
    prefix = PREFIX[kind]
    used = set()
    for el in project.model.by_type("IfcAnnotation"):
        t = tag_of(el)
        if t.startswith(prefix) and t[len(prefix) :].isdigit():
            used.add(int(t[len(prefix) :]))
    n = 1
    while n in used:
        n += 1
    return f"{prefix}{n}"


def ensure_tags(project) -> int:
    """Give every operation without one a short id (files from before 0.8.6). Returns how many."""
    from . import operations

    n = 0
    for el in sorted(operations.all_operations(project), key=lambda e: e.id()):
        k = operations.kind(el)
        if not tag_of(el) and k in PREFIX:
            set_tag(project, el, next_tag(project, k))
            n += 1
    return n


# ---------- authoring ----------


def _write_armature(project, el, coords, closed: bool, ids=None):
    """The armature as a 3D curve ("Axis"); ids: its vertices' ids (IFC's TagList; stations)."""
    m = project.model
    p = np.asarray(coords, float)
    if p.shape[1] == 2:
        p = np.column_stack([p, np.zeros(len(p))])
    if closed and np.allclose(p[0], p[-1]):
        p = p[:-1]
    idx = list(range(1, len(p) + 1)) + ([1] if closed else [])
    pl = m.createIfcCartesianPointList3D(p.tolist(), list(ids) if ids and len(ids) == len(p) else None)
    curve = m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(idx)], False)
    rep = m.createIfcShapeRepresentation(project.context("Axis"), "Axis", "Curve3D", [curve])
    old = el.Representation
    el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])
    if old is not None:
        for r in old.Representations:
            ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
        m.remove(old)


def _new(project, kind, coords, name, sid, settings, order=None, ids=None):
    from . import operations

    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = f"Ridge {kind.lower()}"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    _write_armature(project, el, coords, kind == AREA, ids)
    values = dict(DEFAULTS[kind], **settings)
    if not values.get("Profile"):
        values["Profile"] = profiles.ensure(project, default_profile(project, kind))
    project.set_pset(el, PSETS[kind], {"RidgeKind": kind, **values})
    project.set_pset(
        el,
        "Ridge_Operation",
        {"RidgeKind": kind, "Order": float(order if order is not None else operations.next_order(project, sid)),
         "Enabled": True, "Id": next_tag(project, kind)},
    )  # fmt: skip
    project.assign_chunk(el, Chunk.MAIN)
    states.mark_added_in_state(project, el, sid)
    return el


def add_area(project, polygon_local, elevation_local=0.0, name="Area", sid=states.BASE, profile=None, **settings):
    """An Area: a closed armature (shapely Polygon, or (n, 2|3) points) at an elevation, graded to
    the terrain around it with a profile (a Profile, or the name of a stored one)."""
    coords = np.asarray(polygon_local.exterior.coords) if hasattr(polygon_local, "exterior") else polygon_local
    coords = np.asarray(coords, float)
    if coords.shape[1] == 2:
        coords = np.column_stack([coords, np.full(len(coords), float(elevation_local))])
    if isinstance(profile, profiles.Profile):
        profile = profiles.ensure(project, profile)
    return _new(project, AREA, coords, name, sid, {"Elevation": float(elevation_local), "Profile": profile or "",
                                                   **settings})  # fmt: skip


def add_linear(project, coords_local, name="Alignment", sid=states.BASE, profile=None, **settings):
    """An Alignment: an open armature ((n, 3) points; heights used with Keep Z) with a profile."""
    if isinstance(profile, profiles.Profile):
        profile = profiles.ensure(project, profile)
    return _new(project, LINEAR, coords_local, name, sid, {"Profile": profile or "", **settings})


def elements(project, kind=None, sid=None) -> list:
    """Areas and Alignments (or only one kind), optionally only those visible in state sid."""
    out = []
    for el, k in _graded(project):
        if (kind is None or k == kind) and (sid is None or states.visible(project, el, sid)):
            out.append(el)
    return out


def _graded(project) -> list:
    """[(element, its kind)] of every Area and Alignment in the model, remembered until an annotation is added or
    removed (0.63.0: on Site A, with thousands of the drawing's and the context's annotations, going through
    all of them each time an outline asked for the Alignment it follows was 15 s of a few Refreshes)."""
    anns = project.model.by_type("IfcAnnotation")
    key = (len(anns), anns[-1].id() if anns else 0)
    got = project.recall("graded_elements")
    if got is not None and got[0] == key:
        return got[1]
    found = [(el, k) for el in anns for k in [kind_of(el)] if k]
    project.keep("graded_elements", (key, found))
    return found


def area_pieces_built(project, prm) -> str:
    """What an Area builds of its cross-section round its edge, said ("" when it has no pieces). 0.105.41 (Fen
    261223: "that retaining wall doesnt show up in the actual grading after refresh?"; 0.105.39 said they were not
    built): the pieces of its cross-section (a retaining wall, a curb, a shoulder, a swale) are built on the
    outside of its edge, as along an Alignment, and its side slopes start beyond them."""
    from . import profiles, xsections

    name = prm.get("Profile") or ""
    prof = profiles.get(project, name) or profiles.preset(name, project) if name else None
    if prof is None:
        return ""
    try:
        pieces = list(xsections.recipe(project, prof).pieces)
    except Exception:  # noqa: BLE001 (a cross-section with no recipe: a base and slopes, nothing to say)
        pieces = []
    kinds = list(dict.fromkeys(xsections.KIND_NAMES.get(str(q.get("kind") or ""), "piece") for q in pieces))
    if not kinds:
        return ""
    return f"Round its edge, from “{name}”: {', '.join(k.lower() for k in kinds)} (on the outside; its slopes beyond)"


def current_in(project, el, sid):
    """The element that holds el's changes in state sid: el itself, or (el hidden there) the iteration's own copy of
    it, the one with its id (L1, A2 …) that sid shows. Fen 261210: several edits in one go (every station deleted)
    were each given the element the first had hidden, and each copied it again."""
    if states.is_base(project, sid) or states.visible(project, el, sid):
        return el
    tag = tag_of(el)
    if not tag:
        return el
    k = kind_of(el)
    for other in elements(project, k, sid):
        if other != el and tag_of(other) == tag and states.exists_only_in(project, other, sid):
            return other
    return el


def profile_users(project, name: str, sid=None) -> list:
    """The Areas and Alignments that use the profile called name (in sid, if given)."""
    return [el for el in elements(project, sid=sid) if params_light(el).get("Profile") == name]


def params_light(el) -> dict:
    """An operation's settings without its armature points (cheap)."""
    k = kind_of(el)
    return dict(DEFAULTS[k], **(cached_pset(el, PSETS[k]) or {})) if k else {}


# ---------- target lines (0.8.8)


def add_target(project, coords_local, name="Target", sid=states.BASE):
    """A target line: an open line a side can be graded to (Sides: Target line). Its own id
    (G1, G2 …) is how an Area's or Alignment's options pick it."""
    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = "Ridge target"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    _write_armature(project, el, np.asarray(coords_local, float), False)
    n = 1 + sum(1 for e in targets(project))
    project.set_pset(el, TARGET_PSET, {"RidgeKind": TARGET, "Id": f"G{n}"})
    project.assign_chunk(el, Chunk.MAIN)
    states.mark_added_in_state(project, el, sid)
    project.forget("stale")
    return el


def targets(project, sid=None) -> list:
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        if (cached_pset(el, TARGET_PSET) or {}).get("RidgeKind") == TARGET:
            if sid is None or states.visible(project, el, sid):
                out.append(el)
    return out


def target_points(el) -> np.ndarray:
    rep = next(r for r in states.representations(el) if r.RepresentationIdentifier == "Axis")
    return np.asarray(rep.Items[0].Points.CoordList, float)


def target_by_ref(project, ref):
    """A target line by GlobalId (as Ridge stores it) or by id ("G1")."""
    if not ref:
        return None
    for el in targets(project):
        if el.GlobalId == ref or (cached_pset(el, TARGET_PSET) or {}).get("Id") == ref:
            return el
    return None


def edit_target(project, el, sid, coords):
    """A target line reshaped (in an iteration: a copy, Base unchanged). Returns the element."""
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        if not states.is_base(project, sid):
            states.make_standard(project, el)
        _write_armature(project, el, np.asarray(coords, float), False)
        if not states.is_base(project, sid):
            states.make_nonstandard(project, el)
        project.forget("stale")
        return el
    states.set_override(project, el, sid, vis=False)
    copy = add_target(project, coords, el.Name, sid)
    project.set_pset(copy, TARGET_PSET, {"Id": cached_pset(el, TARGET_PSET).get("Id")})
    return copy


def kind_of(el) -> str | None:
    """Area, Alignment, or None (remembered by GlobalId once found, as kinds.ElementKind.matches)."""
    from .kinds import KNOWN

    gid = el.GlobalId if el.is_a("IfcRoot") else None
    n = None
    for k, ps in PSETS.items():
        known = KNOWN.get((gid, ps)) if gid else None
        if isinstance(known, str):
            if known == k:
                return k
            continue
        if known is not None:
            n = len(el.IsDefinedBy) if n is None else n
            if known == n:  # (none, and no property set added since)
                continue
        p = cached_pset(el, ps)
        kind = p.get("RidgeKind") if p else None
        if gid:
            KNOWN[(gid, ps)] = kind or len(el.IsDefinedBy)
        if kind == k:
            return k
    return None


def params(el) -> dict:
    """An Area's or an Alignment's settings (with the defaults filled in) and its armature points."""
    k = kind_of(el)
    out = dict(DEFAULTS[k])
    out.update({key: v for key, v in (cached_pset(el, PSETS[k]) or {}).items() if key != "id"})
    if out.get("Mesh") == "exact":  # 0.8.8 files: Exact is called Sharp since 0.9.0
        out["Mesh"] = "sharp"
    rep = next(r for r in states.representations(el) if r.RepresentationIdentifier == "Axis")
    out["points"] = np.asarray(rep.Items[0].Points.CoordList, float)
    out["kind"] = k
    return out


def edit(project, el, sid=states.BASE, coords=None, **values):
    """Change an Area or an Alignment in sid: its armature (coords) and settings. In an iteration the
    Base element is hidden and an edited copy added (Base never changes). Returns the element now
    holding the change."""
    k = kind_of(el)
    if "Profile" in values and isinstance(values["Profile"], profiles.Profile):
        values["Profile"] = profiles.ensure(project, values["Profile"])
    from . import stations

    el = current_in(project, el, sid)
    if k == LINEAR and values.get("ZMode") == "profile" and "ProfileBase" not in values:
        # 0.42 (Fen 261209): switched to Profile, the line stays where it was (on the ground, or at its drawn
        # heights) until a station is given a height
        was = params(el).get("ZMode")
        if was in ("project", "keep"):
            values["ProfileBase"] = was

    if coords is not None and "Handles" not in values:  # 0.48: a Bezier line's handles kept with its points
        old = params(el)
        if old.get("Handles"):
            values["Handles"] = _carry_handles(old["points"], handles_of(old), coords)
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        if coords is not None:
            ids = stations.carry_ids(params(el)["points"], stations.vertex_ids(el), coords)  # vertices keep ids
            if not states.is_base(project, sid):
                states.make_standard(project, el)
            _write_armature(project, el, coords, k == AREA, ids)
            if not states.is_base(project, sid):
                states.make_nonstandard(project, el)
        if values:
            project.set_pset(el, PSETS[k], values)
        project.forget("stale")
        return el
    prm = params(el)
    states.set_override(project, el, sid, vis=False)
    settings = {key: prm[key] for key in DEFAULTS[k]}
    settings.update(values)
    pts = prm["points"] if coords is None else coords
    ids = (
        stations.vertex_ids(el)
        if coords is None
        else stations.carry_ids(prm["points"], stations.vertex_ids(el), coords)
    )
    from . import operations

    copy = _new(project, k, pts, el.Name, sid, settings, order=operations.get(project, el, sid, "order"), ids=ids)
    set_tag(project, copy, tag_of(el) or tag_of(copy))  # the same Area in this iteration: the same id
    stations.copy_records(project, el, copy)  # and the same stations
    return copy


# ---------- grading ----------


def handles_of(prm) -> tuple:
    """A Bezier line's handles (armature.LineSettings.handles): each point's (left, right) offsets, or None;
    () when it has none, or they don't match its points (said in the log)."""
    raw = prm.get("Handles") or ""
    if not raw:
        return ()
    try:
        rows = json.loads(raw)
    except ValueError as e:
        log.caught(e, "a line's handles unreadable: drawn straight")
        return ()
    if len(rows) != len(prm["points"]):
        return ()
    return tuple(None if r is None else (tuple(r[:3]), tuple(r[3:6])) for r in rows)


def handles_text(handles) -> str:
    """handles (as handles_of) as they are kept: JSON, "" when none is curved."""
    if not handles or all(h is None or not (np.any(h[0]) or np.any(h[1])) for h in handles):
        return ""
    return json.dumps([None if h is None else [round(float(v), 6) for v in (*h[0], *h[1])] for h in handles])


def _carry_handles(old_points, handles, new_points) -> str:
    """A line's handles after its points were moved, added or removed (where nothing set new ones: QGIS, or a
    Blender line made a poly line): the same count keeps them point by point; otherwise each new point takes the
    handles of an old one where it is (within a hundredth), and the rest none."""
    if not handles:
        return ""
    old, new = np.asarray(old_points, float)[:, :2], np.asarray(new_points, float)[:, :2]
    if len(old) == len(new):
        return handles_text(handles)
    out = []
    for q in new:
        d = np.hypot(*(old - q).T)
        k = int(np.argmin(d)) if len(d) else -1
        out.append(handles[k] if k >= 0 and d[k] < 0.01 else None)
    return handles_text(out)


def _rail(prm, rail: str) -> armature.LineSettings:
    """A rail's own fillet radius and resample spacing (Fen 0.8.8: each rail its own, 0 none)."""
    f, s = prm.get(f"{rail}Fillet"), prm.get(f"{rail}Resample")
    return armature.LineSettings(max(float(f or 0.0), 0.0), max(float(s or 0.0), 0.0))


def display_points(project, els, sid) -> dict:
    """{GlobalId: (n, 3) local points} of Areas and Alignments as the apps draw them: the authored
    points (not filleted or resampled, so they can be edited), an Area in plane mode at its
    elevation, and one projected to terrain on the phase's starting terrain plus its offset (RDG
    report 0.8.6: projected lines sat at their stored heights, under the ground). The stored
    heights stay in the IFC: switching back to Keep Z returns them."""
    from . import phases, regrade

    out, ground = {}, None
    for el in els:
        prm = params(el)
        pts = prm["points"].copy()
        if prm["kind"] == AREA and prm["ZMode"] == "plane":
            pts[:, 2] = float(prm["Elevation"])
        elif prm["kind"] == LINEAR and prm["ZMode"] == "profile":  # 0.10.0: the profile's heights
            from . import stations, vertical

            if ground is None:
                ground = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).sampler({})
            try:
                lay = stations.layout(project, el)
                d = [dd for _v, dd in lay.vertices] or stations.vertex_distances(pts[:, :2], lay.line)
                pts[:, 2] = vertical.of(project, el, ground, lay).z(d)
            except Exception as e:  # drawn at its stored heights, and said in the log
                log.caught(e, f"grading.display_points profile {el.GlobalId}")
        elif prm["ZMode"] == "project":
            if ground is None:
                ground = regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).sampler({})
            try:
                pts[:, 2] = armature.drape(pts[:, :2], ground, float(prm.get("Offset") or 0.0))
            except ValueError as e:  # off the terrain: drawn at its stored heights
                log.caught(e, f"grading.display_points {el.GlobalId}")
        out[el.GlobalId] = pts
    return out


def stored_heights(el, xy, closed: bool, given=None) -> np.ndarray:
    """An edited line's points with heights to store: its own heights carried along (in Project
    mode the drawn heights are the terrain's, so they never overwrite the stored ones), or (Keep
    Z) the heights given in the app where there are any."""
    prm = params(el)
    if prm["ZMode"] in ("project", "profile"):  # drawn from the terrain or the profile: never stored
        given = None
    return armature.carry_heights(xy, prm["points"], closed, given=given)


class Design:
    """The design surface of one Area or Alignment: its base region and heights, and its profile."""

    def __init__(self, project, el, ground, points=None, sid=None, inner=True):
        """points: the armature as it is being edited (the rail preview), instead of the stored one. sid: the design
        state an Area's spots and break lines inside it are seen in (areatin.py; None: the Base); inner False: the
        base without them."""
        prm = params(el)
        self._inner = (project, el, states.BASE if sid is None else sid) if inner and prm["kind"] == AREA else None
        from . import areatin  # (0.80.0: what is on its sides, when it has any)

        self._outer = (project, el, states.BASE if sid is None else sid) if areatin.has_sides(el) else None
        self._offsets = None
        if prm["kind"] == AREA and prm.get("ZMode") == "profile":
            prm["ZMode"] = "keep"
        if points is not None:
            prm["points"] = np.asarray(points, float)
        self._ground = ground
        self._unit_ft = 0.3048 / project.length_unit.metres  # a foot, in the project's units
        self.kind = prm["kind"]
        self.profile = profiles.get(project, prm["Profile"]) or default_profile(project, prm["kind"])
        closed = self.kind == AREA
        pts = prm["points"].copy()
        zmode = prm["ZMode"]
        if closed and zmode == "plane":
            pts[:, 2] = float(prm["Elevation"])
        line = armature.LineSettings(float(prm["Fillet"]), float(prm["Resample"]), handles=handles_of(prm))
        if self.kind == LINEAR and points is None:  # (0.39) a corner's own fillet, by vertex or by station
            from . import stations

            line = stations.line_settings(el, prm)
        self.arm = armature.Armature(
            pts, closed, line, "project" if zmode == "project" else "keep", ground, float(prm.get("Offset") or 0.0),
        )  # fmt: skip
        self.vprofile = None
        if self.kind == LINEAR and zmode == "profile":  # 0.10.0: heights by station (vertical.py)
            from . import vertical

            self.vprofile = vertical.of(project, el, ground)
            self.arm.follow(self.vprofile)
        half = self.profile.base_width / 2.0
        self.base_line = (prm.get("BaseLine") or "centre") if self.kind == LINEAR else "centre"
        if self.base_line in ("left", "right") and half > 0:
            # 0.43 (Fen 261209: "alignment as left/right edge"): the line drawn is that edge of the base; the centre,
            # which everything grades from, is half the line's own base width across, each point at its height.
            # (Whole line: where a station's cross-section is wider or narrower, the centre stays where the line's
            # own puts it.)
            self.arm.points = armature.side_shift(self.arm.points, -half if self.base_line == "left" else half)
        self.sections = None
        if self.kind == LINEAR:  # 0.10.0 (part B): its cross-section's points, and others by station
            from . import sections

            secs = sections.of(project, el, self.profile)
            if not secs.uniform:
                self.sections = secs
                if any(w[2] == "both" for e in secs.entries for w in e[1].walls):
                    secs.signer = self._wall_signer  # (0.34) a wall in cut and fill: up or down by the ground
        if self.sections is not None:
            self.region = sections.region(self.arm.points[:, :2], self.sections)
            settings = _rail(prm, "BaseEdge")
            if settings.fillet > 0 and self.region.geom_type == "Polygon":
                self.region = armature.round_corners(self.region, settings.fillet)
        else:
            self.region = armature.base_edge(self.arm.line, half, _rail(prm, "BaseEdge"), closed)
        self.sides = prm.get("Sides") or "daylight"
        self.side_width = float(prm["SideWidth"]) if self.sides == "fixed" else 0.0
        self.target_z = float(prm.get("TargetElevation") or 0.0)
        self.target = None
        if self.sides == "line":
            tl = target_by_ref(project, prm.get("TargetLine"))
            if tl is None:
                raise kinds.OperationError("Sides: Target line, but no target line is chosen (or it was deleted)")
            self.target = shapely.LineString(target_points(tl)[:, :2])
        self.prm = prm
        self._interior = None
        if closed and zmode == "plane":
            self._plane = area_plane(prm, self.arm.line.centroid)
        else:
            self._plane = None
        self.edge, self.ring, self.core = None, None, self.region
        if closed:
            self._edge_pieces(project, el)

    def _edge_pieces(self, project, el) -> None:
        """An Area builds the pieces of its cross-section (a retaining wall, a curb, a shoulder, a swale) round its
        edge, on the outside, as an Alignment builds them along its line (0.105.41, Fen 261223: "I have an Area that
        has a cross section called Retaining wall patio assigned to it. That cross section has a two foot retaining
        wall. But that retaining wall doesnt show up in the actual grading after refresh?"; "please build").

        The Area's base edge is taken as a line that closes on itself (`ring`, counter-clockwise, so the outside is
        its right), and the cross-section's points beyond its base edge as that line's right side (`edge`, a
        `sections.Sections`): what locates a point across an Alignment, shapes its base and sets out its lines does
        the same here. The base grows by the pieces' width (`region`; `core` is the Area itself), and the side
        slopes start beyond them. The ring starts in the middle of its longest side, where its two ends meet in a
        straight line."""
        from . import sections

        sec = sections.Section.of(self.profile)
        pieces = max((tuple(sec.left[1:]), tuple(sec.right[1:])), key=len)
        if not pieces or self.region.is_empty or self.region.geom_type != "Polygon":
            return
        side = "left" if pieces == tuple(sec.left[1:]) else "right"
        ring = np.asarray(shapely.geometry.polygon.orient(self.region, 1.0).exterior.coords, float)[:-1, :2]
        seg = np.roll(ring, -1, axis=0) - ring
        k = int(np.argmax(np.hypot(*seg.T)))
        mid = ring[k] + seg[k] / 2.0
        self.ring = np.vstack([mid, np.roll(ring, -(k + 1), axis=0), mid])
        walls = tuple(("right", t, where, i) for sd, t, where, i in sec.walls if sd == side)
        tiny = 1e-3 * self._unit_ft
        own = sections.Section(((sections.EDGE, tiny, 0.0),), pieces, sec.cut_run, sec.fill_run, frozenset(), walls)
        length = float(np.hypot(*np.diff(self.ring, axis=0).T).sum())
        self.edge = sections.Sections(length, [(0.0, own, "the Area's edge")])
        if any(w[2] == "both" for w in walls):
            self.edge.signer = self._wall_signer
        self.edge_piece_index = {t: i for _sd, t, _where, i in walls}
        grown = shapely.union(self.core, sections.region(self.ring, self.edge))
        if grown.geom_type == "Polygon":
            self.region = shapely.Polygon(grown.exterior)

    def _wall_signer(self, side, d, beyond, dz):
        """A wall in Cut and fill: -1 where the ground just beyond it is below its top (fill: it steps down and holds
        the base up), 0 where it is above (cut: no step, the cut slope starts at the base's edge). 0.45 (Fen 261210:
        "the wall on the fill side, cut lines attached at the top of the base, the wall dropping the fill lines");
        until then it stepped up in cut, as Cut only does. d: along the line; beyond: the wall's outer face from the
        line; dz: its top's height above the line's (0.34)."""
        from . import sections

        line = self.ring if self.edge is not None else self.arm.points[:, :2]  # (an Area: its edge, 0.105.41)
        cum, u = sections._frame(line)
        k = np.clip(np.searchsorted(cum, d, side="right") - 1, 0, len(u) - 1)
        foot = line[k] + u[k] * (d - cum[k])[:, None]
        n = np.column_stack([-u[k, 1], u[k, 0]]) * (1.0 if side == "left" else -1.0)
        q = foot + n * (beyond + 1.0)[:, None]  # (a little beyond its face)
        g = np.asarray(self._ground(q), float)
        if self.edge is not None:
            zl = self._core_z(foot)
        else:
            zl = np.interp(d, np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))]),
                           self.arm.points[:, 2])  # fmt: skip
        return np.where(np.isfinite(g) & (g < zl + dz), -1.0, 0.0)

    def side_offsets(self, rails):
        """A design's spots and break lines on its sides (0.80.0, areatin.SideOffsets), or None: zero along the
        rails' base edge and daylight line."""
        if self._outer is None or rails is None:
            return None
        got = getattr(rails, "_side_offsets", None)
        if got is None:
            from . import areatin

            project, el, sid = self._outer
            got = areatin.SideOffsets(project, el, sid, getattr(rails, "base_edge", None),
                                      getattr(rails, "top_of_slope", None),
                                      lambda xy: self.grade(xy, self._ground(xy)))  # fmt: skip
            try:
                rails._side_offsets = got
            except AttributeError:
                pass
        return None if got.empty else got

    def offsets(self):
        """An Area's spots and break lines inside it (areatin.Offsets), or None."""
        if self._inner is None:
            return None
        if self._offsets is None:
            from . import areatin

            project, el, sid = self._inner
            self._offsets = areatin.Offsets(project, el, sid, self.arm.points, self._base_z)
        return None if self._offsets.empty else self._offsets

    def base_z(self, xy) -> np.ndarray:
        """Heights of the base at points (inside or on its edge); an Area's raised by its inside (0.59.0), and
        beyond its own edge shaped by its cross-section's pieces (0.105.41)."""
        if self.edge is None:
            return self._core_z(xy)
        from . import sections

        xy = np.asarray(xy, float)[:, :2]
        z = np.empty(len(xy))
        own = shapely.contains_xy(self.core, xy[:, 0], xy[:, 1])
        if own.any():
            z[own] = self._core_z(xy[own])
        if (~own).any():
            d, o = sections.locate(self.ring, xy[~own])
            cum, u = sections._frame(self.ring)
            k = np.clip(np.searchsorted(cum, d, side="right") - 1, 0, len(u) - 1)
            foot = self.ring[k] + u[k] * (d - cum[k])[:, None]
            z[~own] = self._core_z(foot) + self.edge.cross(d, np.minimum(o, -1e-12))
        return z

    def _core_z(self, xy) -> np.ndarray:
        """The base's own heights (an Area's: inside it and on its edge)."""
        z = self._base_z(xy)
        off = self.offsets()
        return z if off is None else z + off(np.asarray(xy, float)[:, :2])

    def _base_z(self, xy) -> np.ndarray:
        xy = np.asarray(xy, float)
        if self._plane is not None:
            return self._plane(xy)
        if self.kind == LINEAR:
            z = self.arm.heights_along(xy)
            if self.sections is not None:  # the cross-section's own shape across (a crown, a swale)
                from . import sections

                d, o = sections.locate(self.arm.points[:, :2], xy)
                z = z + self.sections.cross(d, o)
            return z
        return self._interior_z(xy)

    @property
    def max_run(self) -> float:
        """The longest side run anywhere along it (how far a side can reach per unit of height)."""
        if self.sections is None:
            return max(self.profile.cut_run, self.profile.fill_run)
        return max(max(e[1].cut_run, e[1].fill_run) for e in self.sections.entries)

    def runs_at(self, xy):
        """The sides' cut and fill runs at base-edge points (by station when the cross-section changes
        along an Alignment: they switch at its station)."""
        xy = np.asarray(xy, float)
        if self.sections is None:
            return np.full(len(xy), self.profile.cut_run), np.full(len(xy), self.profile.fill_run)
        from . import sections

        d, _o = sections.locate(self.arm.points[:, :2], xy)
        return self.sections.runs(d)

    def section_lines(self, spacing: float) -> dict:
        """The cross-section's inner points as lines along the Alignment ({name: (n, 3)}), when it has any."""
        from . import sections

        if self.edge is not None:  # (0.105.41) an Area's pieces: its own edge, and each piece's line round it
            ring = np.column_stack([self.ring, self._core_z(self.ring)])
            return {"EdgeOfBase (edge)": ring, **sections.lines(self.ring, self.base_z, self.edge, spacing)}
        if self.sections is None:
            return {}
        return sections.lines(self.arm.points[:, :2], self.base_z, self.sections, spacing)

    def _interior_z(self, xy):
        """An Area with its own heights: the base is triangulated from its armature's points."""
        if self._interior is None:
            from .sampling import TinSampler
            from .terrain import Tin
            from .tin import _cdt

            p = self.arm.points
            n = len(p)
            edges = np.column_stack([np.arange(n), (np.arange(n) + 1) % n])
            v, tri = _cdt(p[:, :2], edges)
            if len(v) != n:
                raise kinds.OperationError("The Area's outline crosses itself: draw it without crossings")
            c = v[tri].mean(axis=1)
            tri = tri[shapely.contains_xy(self.arm.line, c[:, 0], c[:, 1])]
            self._interior = TinSampler(Tin(p, tri, None))
        z = self._interior.sample(xy)
        bad = ~np.isfinite(z)
        if bad.any():  # outside the armature (the bench): the nearest armature point's height
            line = shapely.LinearRing(self.arm.points[:, :2])
            near = shapely.get_coordinates(shapely.shortest_line(line, shapely.points(xy[bad])))[0::2]
            z[bad] = self._interior.sample(near + (np.mean(self.arm.points[:, :2], axis=0) - near) * 1e-6)
        return z

    def grade(self, xy, ground) -> np.ndarray:
        """The graded heights at points over the ground's heights there."""
        xy = np.asarray(xy, float)
        pts = shapely.points(xy)
        inside = shapely.contains_xy(self.region, xy[:, 0], xy[:, 1])
        z = np.array(ground, float)
        if inside.any():
            z[inside] = self.base_z(xy[inside])
        out = ~inside
        if out.any():
            d = shapely.distance(self.region, pts[out])
            edge = shapely.get_coordinates(shapely.shortest_line(self.region.exterior, pts[out]))[0::2]
            ez = self.base_z(edge)
            z0 = z[out].copy()
            z[out] = self._side(d, edge, ez, z0, xy[out])
            if self.sides not in ("elevation", "line"):
                z[out] = self._other_legs(xy[out], d, edge, z0, z[out])
        return z

    LEG_PIECE_FT = 10.0  # the base's edge is looked at in pieces this long for a side coming from another leg

    def _other_legs(self, xy, d1, edge1, ground, z1):
        """The side slopes that reach a point from another part of the base than the nearest one.

        Each point takes its height from the nearest place on the base's edge. Between two legs of a
        Alignment that doubles back (or two arms of an Area) the nearest place switches from one leg to the
        other along the line midway, and a slope coming down from the higher leg stopped there, short of the
        ground: a wall along the midline, which the mesh drew as upright slivers (0.38, Fen 261207/08:
        "upright comb pieces", "finer triangles inside an Alignment's loop"; 2.9 ft in the test). A fill slope
        from further along the edge that still stands above what the nearest gave carries on (the higher
        of them); a cut slope still below it carries on (the lower). Only an edge place well away along the
        edge from the nearest counts as another leg (more than four times the point's distance from it), so
        a plain run is graded exactly as before."""
        from shapely.ops import substring

        ring = self.region.exterior
        if ring is None or not len(xy):
            return z1
        ft = self._unit_ft
        cache = getattr(self, "_leg_cache", None)
        if cache is None:
            step = self.LEG_PIECE_FT * ft
            n = max(int(np.ceil(ring.length / step)), 1)
            cuts = np.linspace(0.0, ring.length, n + 1)
            pieces = [substring(ring, a, b) for a, b in zip(cuts[:-1], cuts[1:])]
            reach = float(self.reach_distance(self._ground))
            cache = self._leg_cache = (np.array(pieces, dtype=object), shapely.STRtree(pieces), reach, step,
                                       cuts[:-1])  # fmt: skip
        pieces, tree, reach, step, starts = cache
        pts = shapely.points(xy)
        ip, ic = tree.query(pts, predicate="dwithin", distance=reach)
        if not len(ip):
            return z1
        # how far along the edge each point's own nearest place is: looked for once a point, on the piece it lies on
        # (0.105.39, Site E's Road, 25 s of every Refresh: it was looked for along the whole edge, thousands of
        # points long, for every point and every piece near it)
        own, back = np.unique(ip, return_inverse=True)
        on_edge = shapely.points(edge1[own])
        k1 = tree.nearest(on_edge)
        s1 = (starts[k1] + shapely.line_locate_point(pieces[k1], on_edge))[back]
        # a piece all of which lies within the reach of the point's own stretch of the edge cannot hold another
        # leg's place (the test below, taken at the piece's farthest end): left out before anything is measured
        mid = np.abs(starts[ic] + step / 2.0 - s1)
        mid = np.minimum(mid, ring.length - mid)
        maybe = mid + step > np.maximum(4.0 * d1[ip], 2.0 * step)
        if not maybe.any():
            return z1
        ip, ic, s1 = ip[maybe], ic[maybe], s1[maybe]
        lines = pieces[ic]
        e2 = shapely.get_coordinates(shapely.shortest_line(lines, pts[ip]))[0::2]
        d2 = np.hypot(*(e2 - xy[ip]).T)
        s2 = starts[ic] + shapely.line_locate_point(lines, shapely.points(e2))
        gap = np.abs(s2 - s1)
        gap = np.minimum(gap, ring.length - gap)
        far = gap > np.maximum(4.0 * d1[ip], 2.0 * step)
        if not far.any():
            return z1
        ip, e2, d2 = ip[far], e2[far], d2[far]
        ez2 = self.base_z(e2)
        cut, fill = self.runs_at(e2)
        g = ground[ip]
        # (only a slope that can stand clear of the ground here is worked out in full)
        above = ez2 - d2 / np.maximum(fill, 1e-6) > g + 1e-3
        below = ez2 + d2 / np.maximum(cut, 1e-6) < g - 1e-3
        can = np.isfinite(ez2) & (above | below)
        if self.sides == "fixed":
            can &= d2 <= self.side_width
        if not can.any():
            return z1
        ip, e2, d2, ez2, g = ip[can], e2[can], d2[can], ez2[can], g[can]
        s = self._side(d2, e2, ez2, g, xy[ip])
        out = np.array(z1, float)
        up = np.full(len(out), -np.inf)
        down = np.full(len(out), np.inf)
        np.maximum.at(up, ip, np.where(s > g + 1e-3, s, -np.inf))
        np.minimum.at(down, ip, np.where(s < g - 1e-3, s, np.inf))
        filled = np.isfinite(up) & (out >= ground - 1e-3)  # the nearest left ground or fill: more fill may lie on it
        dug = np.isfinite(down) & (out <= ground + 1e-3)
        both = filled & dug & (np.abs(out - ground) <= 1e-3)  # a fill and a cut both reach bare ground: neither
        out = np.where(filled & ~both, np.maximum(out, up), out)
        out = np.where(dug & ~both, np.minimum(out, down), out)
        return out

    DAYLIGHT_SAMPLES = 12  # places looked at between the base edge and a point for an earlier daylight

    def _side(self, d, edge, ez, ground, xy=None):
        """The side's heights at distance d beyond the base edge (edge point, its height ez), over
        the ground there, by where the side stops (Sides; Civil 3D's grading targets). With the
        points themselves (xy), a slope stops at the first place it meets the ground going out from
        the edge, as Civil 3D's daylight does (GitHub #5, 261123: "if the grading reaches daylight and
        then resumes after that point the daylight line and the grading are different")."""
        cut, fill = self.runs_at(edge)
        if self.sides in ("fixed", "daylight") or self.sides not in ("elevation", "line"):
            up, down = ez + d / np.maximum(cut, 1e-6), ez - d / np.maximum(fill, 1e-6)
            is_cut = ground > ez
            early = np.zeros(len(d), bool)
            if xy is not None and len(d):
                t = np.arange(1, self.DAYLIGHT_SAMPLES) / self.DAYLIGHT_SAMPLES
                path = edge[:, None, :] + (np.asarray(xy, float) - edge)[:, None, :] * t[None, :, None]
                g = np.asarray(self._ground(path.reshape(-1, 2)), float).reshape(len(d), len(t))
                s = d[:, None] * t[None, :]
                near = g[:, 0]
                is_cut = np.where(np.isfinite(near), near > ez, is_cut)  # cut or fill: by the ground at the edge
                met = np.where(
                    is_cut[:, None],
                    g <= ez[:, None] + s / np.maximum(cut, 1e-6)[:, None],
                    g >= ez[:, None] - s / np.maximum(fill, 1e-6)[:, None],
                )
                early = (met & np.isfinite(g)).any(axis=1)
            z = np.where(is_cut, np.minimum(ground, up), np.maximum(ground, down))
            z = np.where(early, ground, z)  # past its daylight: the ground
            return np.where(d > self.side_width, ground, z) if self.sides == "fixed" else z
        if self.sides == "elevation":  # up (cut slope) or down (fill slope) to the target height, then stop
            t = self.target_z
            run = np.where(t > ez, cut, fill)
            width = np.abs(t - ez) * run
            z = ez + np.sign(t - ez) * np.minimum(d, width) / np.maximum(run, 1e-6)
            return np.where(d <= width + 1e-9, z, ground)
        if self.sides == "line":  # a straight grade from the base edge to the ground at the target line
            ep = shapely.points(edge)
            reach = shapely.distance(self.target, ep)
            on_target = shapely.get_coordinates(shapely.shortest_line(self.target, ep))[0::2]
            zt = self._ground(on_target)
            zt = np.where(np.isfinite(zt), zt, ez)
            t = d / np.maximum(reach, 1e-6)
            return np.where(t <= 1.0, ez + (zt - ez) * t, ground)
        return ground

    def stop_distance(self, base_xy, base_z):
        """Where a side stops short of the ground, per base-edge point (Fixed width: the width;
        Target elevation: where it reaches it), or None (it runs to the ground)."""
        if self.sides == "fixed":
            return np.full(len(base_xy), self.side_width)
        if self.sides == "elevation":
            cut, fill = self.runs_at(base_xy)
            run = np.where(self.target_z > base_z, cut, fill)
            return np.abs(self.target_z - np.asarray(base_z)) * run
        return None

    def reach_distance(self, ground, base_xy=None) -> float:
        """How far beyond the base edge the sides can reach (what the rails and the regrade look at)."""
        ring = np.asarray(self.region.exterior.coords)[:, :2] if base_xy is None else np.asarray(base_xy)
        zb = self.base_z(ring)
        if self.sides == "fixed":
            return self.side_width + 1.0
        if self.sides == "elevation":
            run = self.max_run
            return float(np.nanmax(np.abs(self.target_z - zb))) * run + 1.0
        if self.sides == "line":
            return float(shapely.distance(self.target, shapely.points(ring)).max()) + 1.0
        probe = np.vstack([ring, np.asarray(self.region.buffer(30).exterior.coords)[:, :2]])
        zz = ground(probe)
        if not np.isfinite(zz).any():
            return 30.0
        dz = max(float(np.nanmax(np.abs(zz[: len(ring)] - zb))), float(np.nanmax(np.abs(zz - np.nanmean(zb)))))
        return self.max_run * abs(dz) * 1.25 + 10.0

    def reach(self, ground) -> object:
        """The region the design can change (the base and as far as its sides can reach)."""
        return self.region.buffer(self.reach_distance(ground))


FLOOD_DZ = 0.02  # a tile's edge point moved by more than this: the tile across that edge is regraded too
MAX_RINGS = 12  # how many tiles beyond its reckoned reach a design's slope is followed


class _GradingOperation(kinds.OperationKind):
    kind = ""

    @property
    def key(self):
        return self.kind

    @property
    def label(self):
        return self.kind

    @property
    def pset(self):
        return PSETS[self.kind]

    def signature(self, project, el, sid) -> list:
        from . import wallop

        if wallop.is_wall(el):  # (0.45) a retaining wall: its line and its neighbors'
            return wallop.signature(project, el, sid)
        prm = params(el)
        prof = profiles.get(project, prm["Profile"]) or default_profile(project, self.kind)
        # (0.45: the retaining wall's own settings left out, so an Alignment graded before isn't graded again)
        # (0.59.0: an Area's anchor and inside left out while as they were, so an Area graded before isn't again)
        vals = [prm[k] for k in sorted(DEFAULTS[self.kind]) if k not in wallop.WALL_DEFAULTS and k not in NOT_GRADED
                and not (k in AREA_NEW_KEYS and prm[k] == DEFAULTS[self.kind][k])]  # fmt: skip
        out = [vals, np.round(prm["points"], 6).tolist(), [prof.base_width, prof.cut_run, prof.fill_run]]
        if prof.left:  # its points (0.10.0)
            out.append([prof.left, prof.right])
        if prof.stops or prof.walls:  # its pieces that stop at the next station, its walls (0.34)
            out.append([sorted(prof.stops), list(prof.walls)])
        if getattr(prof, "tapers", ()):  # (0.39) its pieces that taper over a distance
            out.append(["tapers", list(prof.tapers)])
        from .terrain_display import terrain_mode

        out.append(terrain_mode(project))  # Draft and Exact grade differently (Fen 0.9.0)
        if self.kind == AREA:  # (0.59.0) its spots and break lines inside
            from . import areatin

            inside = areatin.signature(project, el, sid)
            if inside:
                out.append(["inside", inside])
        from . import areatin

        if areatin.has_sides(el):  # (0.80.0) its spots and break lines on its sides
            on_sides = areatin.signature(project, el, sid, areatin.SIDES)
            if on_sides:
                out.append(["sides", on_sides])
        from . import stations

        recs = stations.records(el) if self.kind == LINEAR else {}
        if self.kind == LINEAR:  # (0.39) each corner's own fillet, by vertex or by station
            own = stations.corner_radii(el, prm)
            if own:
                out.append(["corner fillets", list(own)])
            # (0.41) outside a corner the ground is sharp now (sections.locate): an Alignment as drawn with a
            # corner in it is graded again once; one without is left alone
            pts = np.asarray(params(el).get("points", ()), float)
            if len(pts) > 2:
                seg = np.diff(pts[:, :2], axis=0)
                seg = seg[np.hypot(*seg.T) > 1e-9]
                bend = np.abs(seg[:-1, 0] * seg[1:, 1] - seg[:-1, 1] * seg[1:, 0]) / (
                    np.hypot(*seg[:-1].T) * np.hypot(*seg[1:].T))  # fmt: skip
                if len(bend) and float(bend.max()) > 0.05:
                    out.append("sharp outside corners")
        if prm.get("ZMode") == "profile" or any(r.get("section") for r in recs.values()):
            # what its profile and its cross-sections by station are made of (0.10.0)
            out.append([stations.start_station(el), sorted(recs.items())])
            for name in sorted({r.get("section") for r in recs.values() if r.get("section")}):
                q = profiles.get(project, name)
                out.append(
                    [
                        name,
                        None
                        if q is None
                        else [q.base_width, q.cut_run, q.fill_run, q.left, q.right]
                        + ([sorted(q.stops), list(q.walls)] if q.stops or q.walls else [])
                        + ([list(q.tapers)] if getattr(q, "tapers", ()) else [])
                        # (0.39: a wall that tapers keeps its thickness and loses height: regraded once)
                        + (
                            ["walls taper in height"]
                            if any((side, tag) not in q.stops for side, tag, *_r in q.walls)
                            else []
                        ),
                    ]
                )  # (0.34)
        if prm.get("Sides") == "line":  # the target line's shape counts too
            tl = target_by_ref(project, prm.get("TargetLine"))
            out.append(np.round(target_points(tl), 6).tolist() if tl is not None else None)
        # (0.38: side slopes are followed across tile edges; a project graded before is regraded once)
        out.append("slopes followed across tiles")
        return out

    def reach(self, project, el, sid, grade):
        from . import wallop

        if wallop.is_wall(el):  # (0.45)
            return wallop.reach(project, el, sid, grade)
        try:
            return Design(project, el, grade.sample).reach(grade.sample)
        except kinds.OperationError:
            return None

    def apply(self, run, el) -> None:
        from . import wallop
        from .terrain import Tin

        if wallop.is_wall(el):  # (0.45) a retaining wall: each side graded by its own operations
            return wallop.apply(run, el)

        # the ground as it was before this operation: tiles it replaces below must not change what
        # its sides look out over (the first daylight, GitHub #5)
        zf = run.start.sampler(dict(run.current))
        design = Design(run.project, el, zf, sid=run.sid)
        far = design.reach(zf)
        exact = params(el).get("Mesh", "sharp") != "grid"
        if not exact:
            # (0.89.0) Mesh: Grid gives the ground's own points new heights. Where they are not a grid (a TIN mesh
            # in Terrain Precision, ground an operation above it built Sharp) they are few, or none inside it: a
            # pad 30 ft square on a Quality TIN graded nothing, and said nothing. Built Sharp there, and said
            def gridded(pts) -> bool:
                return len(np.unique(np.round(pts[:, 0], 4))) * len(np.unique(np.round(pts[:, 1], 4))) == len(pts)

            near = [k for k in run.keys() if far.intersects(run.start.box(k))]
            if any(not gridded(run.before(k).points) for k in near):
                exact = True
                run.record(el, note="Mesh: Grid gives the ground's own points new heights, and the ground here "
                           "is not a grid (Terrain Precision's mesh, or ground graded Sharp above it): built "
                           "Sharp")  # fmt: skip
        rails = None
        if exact:  # RDG request 0.8.8: the graded surface built on its rails (Mesh: Exact)
            from . import rails as _rails
            from .terrain_display import terrain_mode

            spacing = float(np.sqrt(run.start.cell_area()))
            draft = terrain_mode(run.project) == "draft"  # Fen 0.9.0: rails worked out more coarsely
            try:
                prm = params(el)
                rails = _rails.Rails.of(design, zf, spacing * (2 if draft else 1), _rail(prm, "TopOfSlope"),
                                        refine=6 if draft else None, corners=prm.get("Corners", "round"))  # fmt: skip
            except Exception as e:  # never silently: the Grid mesh, and the reason recorded
                log.caught(e, f"grading exact mesh rails {el.GlobalId}")
                run.record(el, note=f"Sharp mesh not possible here ({e}); graded as a Grid")
                rails = None
        as_grid = 0  # Sharp tiles that could not be built (graded as a Grid, and said so)
        # (0.80.0: design surfaces' lean rails, and a tile's seam points dropped inside a design, were tried in the
        # tiles and left out: each moved the ground round a retaining wall; tools/wall_bench.py, tests/test_wallop.py)

        def grade_tile(key):
            """One tile regraded; returns (its points' places, how much each moved), or None if none did."""
            nonlocal as_grid
            before = run.before(key)
            xy, z0 = before.points[:, :2], before.points[:, 2]
            if rails is not None and rails.footprint.intersects(shapely.box(*xy.min(axis=0), *xy.max(axis=0))):
                from . import rails as _rails
                from .sampling import TinSampler

                try:
                    box = shapely.box(*xy.min(axis=0), *xy.max(axis=0))
                    sharp, grid = _rails.exact_tile(before, box, design, rails, TinSampler(before).sample)
                    dz = np.abs(grid.points[:, 2] - z0)
                    # (0.82.0: or where the footprint covers any of the tile: on a Quality TIN its few points can all
                    # miss it, and the design's slope then stopped at the tile's edge, the tile beside it without the
                    # rails' points on their shared edge, found on Site A)
                    if (dz > 1e-3).any() or rails.footprint.intersection(box).area > 1e-6:
                        run.replace(key, sharp, source=el, before=before, recorded=grid)
                        run.where(el, rails.footprint)  # (0.79.0: its cut and fill measured there)
                        return xy, dz
                    return None
                except Exception as e:  # this tile as a Grid, said in the log and beside the operation
                    log.caught(e, f"grading exact tile {key} of {el.GlobalId}")
                    as_grid += 1
            z1 = design.grade(xy, z0)
            dz = np.abs(z1 - z0)
            if (dz > 1e-3).any():
                run.replace(key, Tin(np.column_stack([xy, z1]), before.triangles.copy(), None), source=el,
                            before=before)  # fmt: skip
                return xy, dz
            return None

        # The tiles within the design's reckoned reach, then outward (0.38, Fen 261207/08, "upright comb
        # pieces"): a cut or fill slope chasing ground nearly as steep as itself runs further than reckoned
        # from the ground near the base. Each tile is regraded whole, so the slope carried on to the edge
        # of the last tile within reach and stopped there, a wall along the tile's edge (9 to 13 ft on
        # Site B). Where a regraded tile's change reaches one of its edges, the tile across it is
        # regraded too, until the slope has met the ground or MAX_RINGS tiles out (then said).
        keys = run.keys()
        todo = [k for k in keys if far.intersects(run.start.box(k))]
        done, ring, cut_short, off_area = set(), 0, False, False
        while todo:
            nxt = []
            for key in todo:
                if key in done:
                    continue
                done.add(key)
                got = grade_tile(key)
                if got is None or not isinstance(key, tuple):
                    continue
                xy, dz = got
                lo, hi = xy.min(axis=0), xy.max(axis=0)
                moved = dz > FLOOD_DZ
                sides = (
                    ((-1, 0), np.abs(xy[:, 0] - lo[0]) < 1e-6),
                    ((1, 0), np.abs(xy[:, 0] - hi[0]) < 1e-6),
                    ((0, -1), np.abs(xy[:, 1] - lo[1]) < 1e-6),
                    ((0, 1), np.abs(xy[:, 1] - hi[1]) < 1e-6),
                )
                for (dx, dy), at in sides:
                    nb = (key[0] + dx, key[1] + dy)
                    if not (moved & at).any():
                        continue
                    if nb not in keys:
                        off_area = True  # (no full-accuracy tile there: the project area ends)
                    elif nb not in done:
                        nxt.append(nb)
            ring += 1
            if nxt and ring > MAX_RINGS:
                cut_short = True
                break
            todo = nxt
        if cut_short:  # never silently
            run.record(
                el,
                note=f"Its side slope has not met the ground {MAX_RINGS} tiles beyond where it was expected to: "
                "the ground there is about as steep as the slope. Steepen the slope, or hold the ground with a "
                "retaining wall",
            )
        if off_area:  # never silently
            run.record(
                el,
                note="Its side slope runs on past the edge of the project area, where the ground is not regraded: "
                "a step shows there. Widen the project area (Terrain, Advanced), or steepen the slope",
            )
        if as_grid:
            run.record(
                el, note=f"{as_grid} tile(s) could not be built Sharp here; graded as a Grid there (see the log)"
            )

    def options(self, project, el, sid, v) -> None:
        from . import panel

        prm = params(el)
        fields = []
        for f in panel.FIELDS[self.kind]:
            val = prm.get(f.key)
            if f.key in ("StartFrom", "StartElevation") and prm.get("ProfileBase"):
                continue  # (0.42: a Profile line stays where it was; only a line from before starts somewhere)
            if f.key in ("Elevation", "Elevation2"):
                val = float(val) + project.origin[2]  # true elevation
            if f.key == "Profile":
                f = panel.profile_field(project, f)
            if f.key in ("WallBehindSection", "WallFrontSection"):  # (0.59.0) the basic bench or a cross-section
                f = panel.bench_field(project, f)
            if f.key in ("TargetElevation", "StartElevation"):
                val = float(val) + project.origin[2]  # true elevation
            if f.key == "StartStation":  # stations (0.10.0) are kept in their own property set
                from . import stations

                val = stations.start_station(el)
            if f.key == "TargetLine":  # the project's target lines, by id (0.8.8)
                f = panel.target_field(project, f, sid)
                tl = target_by_ref(project, val)
                val = tl.GlobalId if tl is not None else ""
            fields.append((f, val))
        v.fields = fields
        from . import wallop

        if self.kind == LINEAR and wallop.is_wall(el):  # (0.45) a retaining wall: only what it uses
            from dataclasses import replace

            order = {k: i for i, k in enumerate(wallop.OPTION_KEYS)}
            mine = sorted(((f, val) for f, val in fields if f.key in order), key=lambda fv: order[fv[0].key])
            # (its Fillet is an Alignment's own field, kept under Advanced there: on a wall it is one of the few)
            v.fields = [(replace(f, group="") if f.key == "Fillet" else f, val) for f, val in mine]
            if wallop.settings(project, el)["type"] == "free":  # (0.57.0: no neighbors to name)
                st = wallop.settings(project, el)
                side = st["retains"]
                v.lines.append(
                    "Freestanding: " + ("retains the higher side" if side == "auto" else f"retains its {side}")
                )
            else:
                nb = wallop.neighbors(project, el, sid)
                for side in ("left", "right"):
                    names = ", ".join(f"{tag_of(e)} {e.Name or ''}".strip() for e in nb[side]) or "nothing"
                    v.lines.append(f"On its {side}: {names}")
            v.lines += [f"⚠ {t}" for t in wallop.problems(project, el, sid)]
            v.lines.append("A station sets its top, its foot or its face: in the Stations list below (or its table)")
            v.sublist = "stations"
            v.buttons.append(("profile_view", panel.LABELS["profile_view"]))  # (0.59.0: Top and Bottom of Wall; QGIS)
            return
        # (0.54: a wall's settings are a wall's alone; the "Use" pulldown that switched between the two is gone)
        v.fields = [(f, val) for f, val in fields if f.key not in wallop.OWN_KEYS]
        # (no summary line above the options: the Cross-section dropdown says it; Fen 261123)
        if self.kind == AREA:  # (0.59.0) its spots and break lines inside it
            from . import areatin

            ins = areatin.inputs(project, el, sid)
            if ins:
                n_s = sum(1 for e in ins if tin_role(e) == "spot")
                n_b = len(ins) - n_s
                v.lines.append(f"Inside: {n_s} spot{'s' * (n_s != 1)}, {n_b} break line{'s' * (n_b != 1)}")
            said = area_pieces_built(project, prm)
            if said:
                v.lines.append(said)
            v.sublist = "inside_list"  # (0.68.0: a list of its own, its + adding a spot or a break line)
            v.more_sublists = ("sides_list",)  # (0.80.0: TIN Outside Area)
        problem = anchor_problem(prm) if self.kind == AREA and prm.get("ZMode") == "plane" else ""
        if problem:  # (0.60.1: graded from its center meanwhile)
            v.lines.append(f"⚠ {problem}. Graded from its center until then")
        elif self.kind == AREA and prm.get("ZMode") == "plane" and prm.get("AreaAnchor") == "points":
            try:  # (0.59.0: through two vertices, the slope is theirs: said, as it is not typed)
                pts = area_vertices(prm)
                a = _vertex(pts, prm.get("AnchorVertex", 1), "The first vertex")
                b = _vertex(pts, prm.get("AnchorVertex2", 2), "The second vertex")
                run = float(np.hypot(*(b - a)))
                rise = float(prm.get("Elevation2", 0.0)) - float(prm["Elevation"])
                if run > 1e-9:
                    down = (a - b) if rise > 0 else (b - a)
                    az = math.degrees(math.atan2(down[0], down[1])) % 360.0
                    v.lines.append(f"Slope {abs(rise) / run * 100.0:.2f} %, falling toward {az:.0f}° from north"
                                   if abs(rise) > 1e-9 else "Level")  # fmt: skip
            except kinds.OperationError as e:
                v.lines.append(f"⚠ {e}")
        if self.kind == LINEAR:
            v.sublist = "stations"  # its stations, a list of their own under its options (Fen 261122)
            # (0.42, Fen 261209: one list, Stations; the Vertices list of 0.33.4 is no longer shown: a station at
            # every vertex is the quick setup, and a vertex's own fillet is its station's "This station only")
            v.buttons.append(("profile_view", panel.LABELS["profile_view"]))  # (QGIS; Blender's later)
            v.buttons.append(("grade_vertices", panel.LABELS["grade_vertices"]))  # (0.33.3, both apps)
            v.buttons.append(("grade_new_vertices", panel.LABELS["grade_new_vertices"]))  # (0.44, Fen 261210)
            if not wallop.is_wall(el):  # (0.64.0, Fen 261215; a retaining wall not yet)
                v.buttons.append(("reverse_alignment", panel.LABELS["reverse_alignment"]))
                v.more_sublists = ("sides_list",)  # (0.80.0: TIN On Sides)
                v.sublist_titles = {"sides_list": panel.LABELS["sides_linear"]}

    def set_option(self, project, el, sid, key, value):
        if key == "StartStation":
            from . import stations

            return stations.set_start(project, el, sid, float(value))
        if key in ("Elevation", "Elevation2", "TargetElevation", "StartElevation"):
            value = float(value) - project.origin[2]
        elif key in ("AnchorVertex", "AnchorVertex2"):
            value = int(round(float(value)))
        elif key in (
            "ZMode",
            "Sides",
            "Profile",
            "Mesh",
            "Corners",
            "TargetLine",
            "StartFrom",
            "ProfileBase",
            "BaseLine",
            "Role",  # (0.45: an Alignment or a retaining wall)
            "WallStart",  # (0.54: words; taken for numbers until then, so choosing one failed and was lost)
            "WallEnd",
            "WallTop",
            "WallGrades",  # (0.56.4)
            "WallAssembly",
            "WallType",  # (0.57.0)
            "WallRetains",
            "WallFreeTop",
            "AreaAnchor",  # (0.59.0)
            "AnchorRises",
            "WallBottom",
            "WallBehindSection",
            "WallFrontSection",
        ):
            value = str(value)
            preset = profiles.preset(value, project) if key == "Profile" else None
            if preset is not None and profiles.get(project, value) is None:
                profiles.ensure(project, preset)  # a preset chosen: stored from now on
        else:
            value = float(value)
        if key in ("AnchorVertex", "AnchorVertex2"):  # (0.60.1: never one vertex twice; the second moves on)
            prm = params(el)
            n = len(area_vertices(prm)) if prm.get("points") is not None else 0
            other = "AnchorVertex2" if key == "AnchorVertex" else "AnchorVertex"
            if n >= 2 and int(round(float(prm.get(other, 0) or 0))) == value:
                if key == "AnchorVertex2":
                    raise kinds.OperationError(f"V{value} is already the first vertex: choose another for the second")
                return edit(project, el, sid, AnchorVertex=value, AnchorVertex2=value % n + 1)
        if key == "WallEmbedment":  # (0.59.0: it takes the place of 0.57.0's Foundation depth)
            return edit(project, el, sid, WallEmbedment=value, WallFoundation=0.0)
        return edit(project, el, sid, **{key: value})


def tin_role(el):
    from . import tin

    return tin.role(el)


AREA_NEW_KEYS = ("AreaAnchor", "AnchorVertex", "AnchorVertex2", "Elevation2", "AnchorRises", "Inner")  # (0.59.0)
AREA_ANCHORS = (
    ("center", "At its center"),
    ("vertex", "At a vertex"),
    ("edge", "Along an edge"),
    ("points", "Through two vertices"),
)
AREA_RISES = (("rises", "Rises away from the edge"), ("falls", "Falls away from the edge"))


def area_vertices(prm) -> np.ndarray:
    """An Area's outline as drawn, (n, 2), its last point not its first again: V1 is [0] (as its vertex labels)."""
    pts = np.asarray(prm["points"], float)[:, :2]
    if len(pts) > 2 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    return pts


def _vertex(pts, k, what) -> np.ndarray:
    k = int(round(float(k)))
    if not 1 <= k <= len(pts):
        raise kinds.OperationError(f"{what}: V{k}, but the Area has {len(pts)} vertices (V1 to V{len(pts)})")
    return pts[k - 1]


def anchor_problem(prm) -> str:
    """What is wrong with an Area's anchor (a vertex it hasn't, two vertices that are one point), or "" (0.60.1)."""
    try:
        _area_plane(prm, shapely.Point(0.0, 0.0))
    except kinds.OperationError as e:
        return str(e)
    return ""


def area_plane(prm, centroid=None):
    """An Area's base as a plane (_area_plane). An anchor that can't be used (anchor_problem) is graded as anchored
    at its center until it is mended, and said in its options: never a failure in everything that reads the Area
    (0.60.1, Fen 261214: Through two vertices with V2 and V2 made the hardscape, the wall, the spots, the rail
    preview and the labels all fail)."""
    try:
        return _area_plane(prm, centroid)
    except kinds.OperationError:
        return _area_plane({**prm, "AreaAnchor": "center"}, centroid)


def _area_plane(prm, centroid=None):
    """An Area's base as a plane (Heights: Plane): xy (n, 2) -> heights. Its Elevation is at its center, at a
    vertex (falling toward the Direction from there), along an edge (the edge level, the slope square to it, rising
    or falling away from it into the Area), or the plane through two vertices at their elevations (level square to
    the line between them). 0.59.0 (Fen 261213); until then always at the center."""
    anchor = str(prm.get("AreaAnchor") or "center")
    g = float(prm["Slope"]) / 100.0
    z0 = float(prm["Elevation"])
    if anchor == "edge":
        pts = area_vertices(prm)
        a = _vertex(pts, prm.get("AnchorVertex", 1), "The edge's first vertex")
        k = int(round(float(prm.get("AnchorVertex", 1))))
        b = pts[k % len(pts)]
        u = b - a
        n = float(np.hypot(*u))
        if n < 1e-9:
            raise kinds.OperationError(f"The edge from V{k} has no length: choose another")
        u = u / n
        left = np.array([-u[1], u[0]])
        inside = 1.0 if shapely.Polygon(pts).exterior.is_ccw else -1.0  # (the Area is on the edge's left, drawn ccw)
        s = inside * (1.0 if str(prm.get("AnchorRises") or "rises") == "rises" else -1.0)
        return lambda xy: z0 + s * g * ((np.asarray(xy, float)[:, :2] - a) @ left)
    if anchor == "points":
        pts = area_vertices(prm)
        a = _vertex(pts, prm.get("AnchorVertex", 1), "The first vertex")
        b = _vertex(pts, prm.get("AnchorVertex2", 2), "The second vertex")
        d = b - a
        dd = float(d @ d)
        if dd < 1e-12:
            raise kinds.OperationError("The two vertices are one point: choose two different vertices")
        z1 = float(prm.get("Elevation2", 0.0))
        return lambda xy: z0 + (z1 - z0) * (((np.asarray(xy, float)[:, :2] - a) @ d) / dd)
    if anchor == "vertex":
        c = _vertex(area_vertices(prm), prm.get("AnchorVertex", 1), "The vertex")
        cx, cy = float(c[0]), float(c[1])
    else:
        if centroid is None:
            centroid = shapely.Polygon(area_vertices(prm)).centroid
        cx, cy = centroid.x, centroid.y
    az = math.radians(float(prm["Direction"]))
    # falls toward the direction (degrees from north, clockwise), level through the anchor
    return lambda xy: z0 - g * ((xy[:, 0] - cx) * math.sin(az) + (xy[:, 1] - cy) * math.cos(az))


@kinds.register
class AreaOperation(_GradingOperation):
    """An Area: a base inside a closed armature, the profile's sides outward to daylight."""

    kind = AREA


@kinds.register
class LinearOperation(_GradingOperation):
    """An Alignment: the profile run along an open armature."""

    kind = LINEAR
