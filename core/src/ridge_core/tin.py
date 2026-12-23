"""TIN operations: surveyed breaks and spot elevations replace the terrain inside a boundary.

An operation (IfcAnnotation "Ridge TIN", property set Ridge_Operation) owns its inputs,
each an IfcAnnotation with Ridge_TinInput.Role:

* "break": a 3D line (IfcIndexedPolyCurve in an "Axis" representation). Lines drawn as
  Bezier curves in Blender keep their authored form as a B-spline ("Ridge.Bezier"
  representation); the polyline beside it is derived and never read back as input.
* "spot": one spot elevation (an IfcCartesianPoint).
* "boundary": an outline with optional holes (where the starting terrain comes through).

Computing an operation (see apply): inputs are optionally simplified (Douglas-Peucker with
horizontal and vertical tolerances, keeping corners sharper than an angle), densified to the
resample spacing (every original vertex kept), joined with points on the boundary taken
from the starting terrain (so the TIN meets it exactly), triangulated with constraints
(PythonCDT: no triangle crosses a break), and flat triangles between points of one level
line (contours) get extra points as Civil 3D's "Minimize flat areas" does (FlatAreas). The
result is sampled at every DEM cell inside the boundary.
"""

from __future__ import annotations

import json

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import kinds, opresults, states
from .project import Chunk
from .pset_cache import cached_pset
from .util import cdt_edges

KIND = "TIN"
DEFAULTS = {
    "spacing": 0.0,  # resample spacing along lines; 0 = the DEM cell size
    "simplify": False,
    "simplify_h": 0.1,  # horizontal tolerance
    "simplify_v": 0.05,  # vertical tolerance
    "keep_angle": 30.0,  # corners turning more than this are always kept
    "boundary_buffer": 5.0,  # around the inputs when no boundary is drawn
    "wrap": 100.0,  # no boundary drawn: wrap tightly round the inputs, bridging gaps up to this wide
    "offset": 0.0,  # added to every input elevation (datum correction)
    "flat_triangles": True,  # Minimize flat areas (as Civil 3D): add points to flat triangles
    "flat_edges": True,  # ... and to flat edges with both opposite points higher or both lower
    # lines or points lying on top of a higher one are moved this far downhill (Fen 261203: "offset
    # them a tiny bit out towards the next lower contour ... and just note that it did that")
    "nudge": 0.05,
    # 0.80.0: the boundary snapped to the limit of grading of the operations above it, where it comes this near
    "snap_boundary": True,
    "snap_distance": 5.0,
}


FAR_FROM_ZERO_M = 15.0  # a site whose origin is this far from elevation 0: a stored height of 0 is unset


class TinError(kinds.OperationError, ValueError):
    """A TIN operation can't be computed (no inputs, missing elevations ...)."""


# ---------- authoring ----------


def add_operation(project, name="TIN", sid=states.BASE, params=None, order=None):
    """A new, empty TIN operation in sid's phase."""
    from . import operations

    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = "Ridge TIN"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    p = dict(DEFAULTS, **_unit_defaults(project), **(params or {}))
    project._set_pset(
        el,
        "Ridge_Operation",
        {
            "RidgeKind": KIND,
            "Order": float(order if order is not None else operations.next_order(project, sid)),
            "Enabled": True,
            "Params": json.dumps(p),
            "Inputs": el.GlobalId,
            "Id": _next_id(project),
        },
    )
    # an operation has no geometry of its own; a reference point marks it as Base content
    pt = m.createIfcCartesianPoint([0.0, 0.0, 0.0])
    _set_rep(project, el, [m.createIfcShapeRepresentation(project.context("Axis"), "Reference", "Point", [pt])])
    project.assign_chunk(el, Chunk.TERRAIN)
    states.mark_added_in_state(project, el, sid)
    return el


def _next_id(project) -> str:
    from .grading import next_tag

    return next_tag(project, "TIN")


def _unit_defaults(project) -> dict:
    """Distances in DEFAULTS are in feet; a metric project gets the same in meters (rounded)."""
    try:
        metric = project.length_unit.is_metric
    except AttributeError:
        metric = False
    return {"wrap": 30.0, "boundary_buffer": 1.5, "nudge": 0.015, "snap_distance": 1.5} if metric else {}


def params(op) -> dict:
    """The op's saved settings (Base), with defaults for anything not set."""
    p = cached_pset(op, "Ridge_Operation") or {}
    return upgrade_params(DEFAULTS, json.loads(p.get("Params") or "{}"))


def settings(project, op, sid) -> dict:
    """The settings the op runs with in sid: Base's, overridden by this state's."""
    from . import operations

    p = cached_pset(op, "Ridge_Operation") or {}
    saved = dict(json.loads(p.get("Params") or "{}"), **(operations.get(project, op, sid, "params") or {}))
    return upgrade_params(DEFAULTS, saved)


def upgrade_params(defaults: dict, saved: dict) -> dict:
    """Settings saved by earlier versions: "Fix flat tops" (level_fix) switched off means both
    flat-area options off; "reach" was replaced by "wrap" and isn't read any more."""
    saved = dict(saved)
    if saved.get("level_fix") is False and "flat_triangles" not in saved and "flat_edges" not in saved:
        saved["flat_triangles"] = saved["flat_edges"] = False
    saved.pop("level_fix", None)
    saved.pop("reach", None)
    return dict(defaults, **saved)


def inputs_key(op) -> str:
    """The key an op's inputs carry: a TIN's own, or an Area's inner key (0.59.0: areatin.py)."""
    return (
        (cached_pset(op, "Ridge_Operation") or {}).get("Inputs")
        or (cached_pset(op, "Ridge_Area") or {}).get("Inner")
        or op.GlobalId
    )


def _new_input(project, op, role, name, sid):
    m = project.model
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = {"break": "Ridge break", "spot": "Ridge spot elevation", "boundary": "Ridge TIN boundary"}[role]
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    project._set_pset(el, "Ridge_TinInput", {"RidgeKind": "TinInput", "Role": role, "Inputs": inputs_key(op)})
    project.assign_chunk(el, Chunk.TERRAIN)
    return el


def _set_rep(project, el, reps):
    m = project.model
    old = el.Representation
    el.Representation = m.createIfcProductDefinitionShape(None, None, reps)
    if old is not None:
        for r in old.Representations:
            ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
        m.remove(old)


def _polyline_rep(project, pts3):
    m = project.model
    plist = m.createIfcCartesianPointList3D(np.round(np.asarray(pts3, float), 3).tolist())
    curve = m.createIfcIndexedPolyCurve(plist, None, False)
    return m.createIfcShapeRepresentation(project.context("Axis"), "Axis", "Curve3D", [curve])


def _bezier_rep(project, bezier):
    """bezier: list of (co, handle_left, handle_right) per control point -> cubic B-spline."""
    m = project.model
    cps = []
    for k, (co, hl, hr) in enumerate(bezier):
        if k > 0:
            cps.append(hl)
        cps.append(co)
        if k < len(bezier) - 1:
            cps.append(hr)
    n_seg = len(bezier) - 1
    pts = [m.createIfcCartesianPoint([float(v) for v in np.round(c, 3)]) for c in cps]
    mult = [4] + [3] * (n_seg - 1) + [4]
    knots = [float(i) for i in range(n_seg + 1)]
    curve = m.createIfcBSplineCurveWithKnots(3, pts, "UNSPECIFIED", False, False, mult, knots, "UNSPECIFIED")
    return m.createIfcShapeRepresentation(project.context("Axis"), "Ridge.Bezier", "Curve3D", [curve])


def bezier_points(bezier, per_segment: int = 12) -> np.ndarray:
    """The polyline of a cubic Bezier [(co, hl, hr), ...], keeping every control point."""
    out = []
    for a, b in zip(bezier[:-1], bezier[1:]):
        p0, p1, p2, p3 = (np.asarray(v, float) for v in (a[0], a[2], b[1], b[0]))
        t = np.linspace(0, 1, per_segment, endpoint=False)[:, None]
        out.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3 * p3)
    out.append(np.asarray(bezier[-1][0], float)[None])
    return np.vstack(out)


NODATA_Z = 1e30  # shapefiles and CAD exports write "no elevation" as huge values (-1.8e308)


def clean_elevations(xyz):
    """A line's or point's coordinates with missing elevations (NaN, infinite, or a no-data
    value) filled in along the line from its neighbors. Returns (xyz, filled count), or
    (None, 0) when no vertex has an elevation."""
    xyz = np.array(xyz, float)
    if xyz.ndim != 2 or xyz.shape[1] < 3:
        return None, 0
    z = xyz[:, 2]
    ok = np.isfinite(z) & (np.abs(z) < NODATA_Z)
    if ok.all():
        return xyz[:, :3], 0
    if not ok.any():
        return None, 0
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xyz[:, :2], axis=0), axis=1))])
    xyz[~ok, 2] = np.interp(d[~ok], d[ok], z[ok])
    return xyz[:, :3], int((~ok).sum())


def note_import_problem(project, op, xy, kind, line=None):
    """Remember (for this session) a place where an imported input was skipped or patched;
    line: its coordinates (local, x y [z]) so it can be shown in the problem lines layer."""
    from . import operations

    info = operations.info(project, op)
    lst = list(info.get("import_problems", []))
    lst.append(
        {
            "x": float(xy[0]),
            "y": float(xy[1]),
            "kind": kind,
            "dz": None,
            "line": None if line is None else np.asarray(line, float)[:, :2].tolist(),
        }
    )
    operations.record(project, op, import_problems=lst[:PROBLEM_LIMIT])


def problem_lines(project, op, sid=None, near: float = 0.5) -> list:
    """The input lines involved in this TIN's problems, copied out for checking:
    [(name, xy (n, 2) local, kinds)]. Breaks within `near` of a problem place, plus imported
    lines that were left out (those are not in the TIN at all)."""
    probs = problems(project, op)
    if not probs:
        return []
    out = []
    for pr in probs:
        if pr.get("line"):
            out.append(("(left out on import)", np.asarray(pr["line"], float), pr["kind"]))
    pts = [pr for pr in probs if not pr.get("line")]
    if pts:
        brk = [e for e in input_elements(project, op, sid) if role(e) == "break"]
        lines = [shapely.LineString(break_points(e)[:, :2]) for e in brk]
        if lines:
            tree = shapely.STRtree(lines)
            hits = {}
            P = shapely.points([(pr["x"], pr["y"]) for pr in pts])
            pi, li = tree.query(P, predicate="dwithin", distance=near)
            for a, b in zip(pi.tolist(), li.tolist()):
                hits.setdefault(b, set()).add(pts[a]["kind"])
            for b, found in sorted(hits.items()):
                out.append((brk[b].Name or "Break", break_points(brk[b])[:, :2], "; ".join(sorted(found))))
    return out


def problems(project, op) -> list:
    """Places the last build (and this session's imports) fixed or skipped, local coordinates."""
    from . import operations

    info = operations.info(project, op)
    return list(info.get("import_problems", [])) + list((info.get("report") or {}).get("problems", []))


def distinct_points(pts3) -> np.ndarray:
    """A line's points with repeated ones (the same place one after another) left out."""
    pts = np.asarray(pts3, float)
    if pts.ndim == 1:
        pts = pts.reshape(1, -1)
    if len(pts) < 2:
        return pts
    keep = np.r_[True, np.linalg.norm(np.diff(pts[:, :2], axis=0), axis=1) > NODE_TOL]
    return pts[keep]


class ShortBreak(TinError):
    """A break with fewer than two different points: not a line (Fen 261203, Site B)."""


def add_break(project, op, pts3, sid=states.BASE, name="Break", bezier=None):
    """A break line (local 3D points), or a Bezier [(co, hl, hr) ...] drawn in Blender. A break
    needs two different points (ShortBreak otherwise: use add_line, which makes a spot of it)."""
    if bezier is None:
        pts3 = distinct_points(pts3)
        if len(pts3) < 2:
            raise ShortBreak(f"“{name}” has fewer than two different points: it isn't a line")
    el = _new_input(project, op, "break", name, sid)
    set_break(project, el, pts3, bezier)
    states.mark_added_in_state(project, el, sid)
    return el


def set_break(project, el, pts3=None, bezier=None):
    if bezier is not None:
        pts3 = bezier_points(bezier)
        _set_rep(project, el, [_polyline_rep(project, pts3), _bezier_rep(project, bezier)])
    else:
        pts3 = distinct_points(pts3)
        if len(pts3) < 2:
            raise ShortBreak(f"“{el.Name}” would have fewer than two different points: it isn't a line")
        _set_rep(project, el, [_polyline_rep(project, pts3)])


def add_line(project, op, pts3, sid=states.BASE, name="Break"):
    """A line from a layer or a drawing, whatever it turned out to be (Fen 261203: point features
    in a grading layer came in as one-point "lines" and stopped the TIN's layers loading): two or
    more different points make a break, a single point a spot elevation. Returns (role, element),
    (None, None) when there is nothing."""
    pts = distinct_points(pts3)
    if len(pts) >= 2:
        return "break", add_break(project, op, pts, sid=sid, name=name)
    if len(pts) == 1:
        return "spot", add_spot(project, op, pts[0], sid=sid, name=name)
    return None, None


def line_elevation(pts3):
    """A break's height for its layer's elevation column (Fen 261203: "the elevation column showing
    the actual elevations"): the one height when every point shares it, else "varies"."""
    z = np.asarray(pts3, float)[:, 2]
    if not len(z) or not np.isfinite(z).all():
        return None
    return round(float(z[0]), 3) if float(np.ptp(z)) < 1e-6 else VARIES


VARIES = "varies"


def typed_elevation(value):
    """What someone typed in an elevation column: a number, or None (blank, or "varies" left alone)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if np.isfinite(value) else None
    text = str(value).strip().replace(",", "")
    if not text or text.lower() == VARIES:
        return None
    try:
        return float(text)
    except ValueError as e:
        raise TinError(f"“{value}” isn't an elevation: type a number") from e


def add_spot(project, op, xyz, sid=states.BASE, name="Spot"):
    el = _new_input(project, op, "spot", name, sid)
    set_spot(project, el, xyz)
    states.mark_added_in_state(project, el, sid)
    return el


def set_spot(project, el, xyz):
    m = project.model
    pt = m.createIfcCartesianPoint([float(v) for v in np.round(np.asarray(xyz, float), 3)])
    _set_rep(project, el, [m.createIfcShapeRepresentation(project.context("Axis"), "Axis", "Point", [pt])])


CLOSED_WITHIN = 0.01  # a line whose ends are this close (project units) counts as closed


def as_boundary(geom):
    """A shape as a TIN boundary polygon (flat), or None when it can't be one: polygons as they
    are, closed lines as the polygon they enclose. Open lines and points give None."""
    import shapely
    from shapely.geometry import Polygon

    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "Polygon":
        return shapely.force_2d(geom)
    if geom.geom_type in ("LineString", "LinearRing"):
        xy = np.asarray(geom.coords, float)[:, :2]
        if len(xy) >= 4 and np.hypot(*(xy[0] - xy[-1])) <= CLOSED_WITHIN:
            poly = Polygon(xy[:-1])
            if not poly.is_valid:
                poly = shapely.make_valid(poly)
            return poly if poly.geom_type in ("Polygon", "MultiPolygon") and poly.area > 0 else None
    return None


BOUNDARY_AUTO, BOUNDARY_ADD = "automatic", "add"  # the Boundary dropdown's first and last choices
BOUNDARY_DRAW = "draw"  # draw one in the TIN's Boundary layer / collection (RDG request 0.8.7)


def add_boundary(project, op, polygon, sid=states.BASE, name="Boundary"):
    """An outline drawn by a person (local, shapely Polygon/MultiPolygon); its holes let the
    starting terrain through. It replaces the automatic boundary, if there was one."""
    for old in [e for e in input_elements(project, op, sid) if role(e) == "boundary" and is_automatic(e)]:
        states.remove(project, old, sid)
    el = _new_input(project, op, "boundary", name, sid)
    _write_boundary(project, el, polygon)
    states.mark_added_in_state(project, el, sid)
    return el


def remove_drawn_boundaries(project, op, sid=states.BASE) -> int:
    """Take the boundaries a person added out of sid (the automatic one returns at the next
    build). Returns how many were removed."""
    drawn = [e for e in input_elements(project, op, sid) if role(e) == "boundary" and not is_automatic(e)]
    for e in drawn:
        states.remove(project, e, sid)
    return len(drawn)


def set_boundary(project, el, polygon):
    """A person edited the boundary: it is theirs from now on (no longer automatic)."""
    _write_boundary(project, el, polygon)
    if is_automatic(el):
        project._set_pset(el, "Ridge_TinInput", {"Automatic": False})
        if (el.Name or "").endswith(" (automatic)"):
            el.Name = el.Name[: -len(" (automatic)")]


def is_automatic(el) -> bool:
    """True for the boundary Ridge worked out itself (no boundary drawn): shown so the exact
    outline used is on record (RDG request 0.6.7), replaced on each build until edited."""
    return bool((cached_pset(el, "Ridge_TinInput") or {}).get("Automatic"))


@opresults.also("tin.boundary")
def _boundary_again(project, guid, sid, wkt):
    """store_automatic_boundary, as a result kept on disk names it (0.104.1)."""
    op = project.model.by_guid(guid)
    store_automatic_boundary(project, op, sid, shapely.from_wkt(wkt))


def store_automatic_boundary(project, op, sid, polygon):
    """Record the outline a build used when no boundary was drawn (in Base for a TIN Base has: the other states show
    Base's; in its own state for a TIN made there, 0.61.0, Fen 261214: "TIN Side" in Lower Pickleball never had one,
    so its boundary couldn't be seen or edited). Unchanged outlines aren't rewritten."""
    if not states.is_base(project, sid):
        from . import phases

        base = phases.base_of(project, phases.phase_of_state(project, sid))
        if states.visible(project, op, base):
            return None
    mine = [e for e in input_elements(project, op, sid) if role(e) == "boundary"]
    if any(not is_automatic(e) for e in mine):
        return None  # a drawn boundary is in charge
    polygon = shapely.set_precision(polygon, 0.001)
    if mine:
        el = mine[0]
        old = boundary_polygon(el)
        if old is not None and old.equals_exact(polygon, 0.001):
            return el
        _write_boundary(project, el, polygon)
        return el
    el = _new_input(project, op, "boundary", "Boundary (automatic)", sid)
    project._set_pset(el, "Ridge_TinInput", {"Automatic": True})
    _write_boundary(project, el, polygon)
    return el


def _write_boundary(project, el, polygon):
    m = project.model
    curves = []
    for poly in shapely.get_parts(polygon):
        for ring in [poly.exterior, *poly.interiors]:
            xy = np.round(np.asarray(ring.coords)[:-1, :2], 3)
            plist = m.createIfcCartesianPointList2D(xy.tolist())
            idx = list(range(1, len(xy) + 1)) + [1]
            curves.append(m.createIfcIndexedPolyCurve(plist, [m.createIfcLineIndex(idx)], False))
    rep = m.createIfcShapeRepresentation(
        project.context("FootPrint"), "FootPrint", "GeometricCurveSet", [m.createIfcGeometricCurveSet(curves)]
    )
    _set_rep(project, el, [rep])


def role(el) -> str | None:
    return (cached_pset(el, "Ridge_TinInput") or {}).get("Role")


def input_elements(project, op, sid=None, key=None) -> list:
    """The op's inputs (visible in sid, if given); key: another key of its (0.80.0: a design's sides, areatin)."""
    key = key or inputs_key(op)
    out = []
    for el in project.model.by_type("IfcAnnotation"):
        p = cached_pset(el, "Ridge_TinInput")
        if p and p.get("Inputs") == key and (sid is None or states.visible(project, el, sid)):
            out.append(el)
    return out


def break_points(el) -> np.ndarray:
    for rep in states.representations(el):
        if rep.RepresentationIdentifier == "Axis":
            return np.array(rep.Items[0].Points.CoordList, float)
    return np.zeros((0, 3))


def bezier_of(el):
    """The authored Bezier [(co, hl, hr) ...] of a break drawn as a curve, or None."""
    for rep in states.representations(el):
        if rep.RepresentationIdentifier == "Ridge.Bezier":
            c = rep.Items[0]
            cps = [np.array(p.Coordinates, float) for p in c.ControlPointsList]
            out = []
            n = (len(cps) + 2) // 3
            for k in range(n):
                co = cps[3 * k]
                hl = cps[3 * k - 1] if k > 0 else None
                hr = cps[3 * k + 1] if k < n - 1 else None
                # the outer handles of the end points don't shape the curve: mirror the inner ones
                hl = hl if hl is not None else (2 * co - hr if hr is not None else co)
                hr = hr if hr is not None else 2 * co - hl
                out.append((co, hl, hr))
            return out
    return None


def spot_point(el) -> np.ndarray:
    for rep in states.representations(el):
        if rep.RepresentationType == "Point":
            return np.array(rep.Items[0].Coordinates, float)
    return np.full(3, np.nan)


def boundary_polygon(el):
    rings = []
    for rep in states.representations(el):
        if rep.RepresentationIdentifier == "FootPrint":
            for c in rep.Items[0].Elements:
                rings.append(np.array(c.Points.CoordList, float)[:, :2])
    if not rings:
        return None
    polys = [shapely.Polygon(r) for r in rings]
    out = None  # even-odd: rings inside an outline are holes
    for p in sorted(polys, key=lambda q: -q.area):
        p = p.buffer(0)
        out = p if out is None else out.symmetric_difference(p)
    return out


def gather(project, op, sid, prm=None) -> dict:
    """Inputs of an op in sid: {"breaks": [Nx3], "spots": Mx3, "boundary": polygon|None},
    with the offset of prm (default: the op's own settings) applied."""
    prm = prm or params(op)
    breaks, spots, bounds = [], [], []
    # Heights stored at exactly elevation 0 on a site far from 0 are unset vertices of a CAD or survey file,
    # brought in as heights before 0.38 (Fen 261208: a tower of terrain down to the XY plane). They are filled
    # in from their neighbours along the line here, each time the TIN is built; a line or spot wholly at 0 is
    # left out. ("healed": how many, for the Refresh's report.)
    zero = -float(project.origin[2])
    heal = abs(zero) > FAR_FROM_ZERO_M / project.length_unit.metres
    healed = 0
    for el in input_elements(project, op, sid):
        r = role(el)
        if r == "break":
            pts = break_points(el)
            if heal and len(pts):
                unset = np.abs(pts[:, 2] - zero) < 1e-6
                if unset.any():
                    healed += int(unset.sum())
                    pts = np.array(pts, float)
                    pts[unset, 2] = np.nan
                    pts, _n = clean_elevations(pts)
                    if pts is None:
                        continue
            pts = distinct_points(pts)
            if len(pts) >= 2:
                breaks.append(pts + [0, 0, prm["offset"]])
            elif len(pts) == 1:  # (a one-point "line" from before 0.22: used as the spot it is)
                spots.append(pts[0] + [0, 0, prm["offset"]])
        elif r == "spot":
            q = spot_point(el)
            if heal and abs(float(q[2]) - zero) < 1e-6:
                healed += 1
                continue
            spots.append(q + [0, 0, prm["offset"]])
        elif r == "boundary" and not is_automatic(el):  # the automatic one is a record, not an input
            b = boundary_polygon(el)
            if b is not None:
                bounds.append(b)
    spots = np.array(spots).reshape(-1, 3)
    return {
        "breaks": breaks,
        "spots": spots[np.isfinite(spots).all(axis=1)],
        "boundary": shapely.union_all(bounds).buffer(0) if bounds else None,
        "healed": healed,
    }


# ---------- preprocessing ----------


def simplify_line(pts, tol_h: float, tol_v: float, keep_angle: float = 30.0) -> np.ndarray:
    """Douglas-Peucker in 3D with separate horizontal and vertical tolerances: the simplified
    line stays within tol_h (plan) and tol_v (height) of the original. Corners turning by
    more than keep_angle degrees are always kept; so are the ends."""
    pts = np.asarray(pts, float)
    n = len(pts)
    if n <= 2:
        return pts
    keep = np.zeros(n, bool)
    keep[[0, -1]] = True
    stack = [(0, n - 1)]
    th, tv = max(tol_h, 1e-12), max(tol_v, 1e-12)
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = pts[b, :2] - pts[a, :2]
        L2 = float(seg @ seg)
        mid = pts[a + 1 : b]
        if L2 < 1e-18:
            t = np.zeros(len(mid))
            dh = np.linalg.norm(mid[:, :2] - pts[a, :2], axis=1)
        else:
            t = np.clip(((mid[:, :2] - pts[a, :2]) @ seg) / L2, 0, 1)
            dh = np.linalg.norm(mid[:, :2] - (pts[a, :2] + t[:, None] * seg), axis=1)
        dv = np.abs(mid[:, 2] - (pts[a, 2] + t * (pts[b, 2] - pts[a, 2])))
        excess = np.maximum(dh / th, dv / tv)
        k = int(np.argmax(excess))
        if excess[k] > 1.0:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    if keep_angle is not None and keep_angle < 180:
        d1 = pts[1:-1, :2] - pts[:-2, :2]
        d2 = pts[2:, :2] - pts[1:-1, :2]
        n1, n2 = np.linalg.norm(d1, axis=1), np.linalg.norm(d2, axis=1)
        ok = (n1 > 1e-12) & (n2 > 1e-12)
        cos = np.ones(len(d1))
        cos[ok] = np.einsum("ij,ij->i", d1[ok], d2[ok]) / (n1[ok] * n2[ok])
        turn = np.degrees(np.arccos(np.clip(cos, -1, 1)))
        keep[1:-1] |= turn > keep_angle
    return pts[keep]


def densify(pts, spacing: float) -> np.ndarray:
    """Add points every `spacing` along each segment (z interpolated). Every original vertex is kept."""
    pts = np.asarray(pts, float)
    if spacing <= 0 or len(pts) < 2:
        return pts
    out = [pts[:1]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = int(np.ceil(np.linalg.norm(b[:2] - a[:2]) / spacing))
        t = np.arange(1, max(n, 1) + 1)[:, None] / max(n, 1)
        out.append(a + t * (b - a))
    return np.vstack(out)


# ---------- the surface ----------


def _cdt(xy, edges):
    try:
        import pythoncdt as cdt
    except ImportError as e:
        raise TinError(
            "The triangulation library (PythonCDT) isn't installed: in QGIS use Install Ridge "
            "dependencies; in Blender update the Ridge extension"
        ) from e

    t = cdt.Triangulation(cdt.VertexInsertionOrder.AUTO, cdt.IntersectingConstraintEdges.TRY_RESOLVE, 0.0)
    t.insert_vertices(np.ascontiguousarray(xy, dtype=np.float64))
    if len(edges):
        t.insert_edges(cdt_edges(edges))  # (0.105.32: the type Windows takes too)
    t.erase_super_triangle()
    v = t.vertices_array()
    tri = t.triangles_array()["vertices"].astype(np.int64)
    return np.column_stack([v["x"], v["y"]]), tri


def _z_on_edges(xy_new, P, edges):
    """z of points created where constraint edges cross: interpolated on each edge through it."""
    z = np.full(len(xy_new), np.nan)
    spread = np.zeros(len(xy_new))
    a, b = P[edges[:, 0]], P[edges[:, 1]]
    ab = b[:, :2] - a[:, :2]
    L2 = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-18)
    for i, q in enumerate(xy_new):
        t = np.clip(((q - a[:, :2]) * ab).sum(1) / L2, 0, 1)
        d = np.linalg.norm(a[:, :2] + t[:, None] * ab - q, axis=1)
        on = d < 1e-6 * max(1.0, float(np.abs(q).max()))
        if on.any():
            zz = a[on, 2] + t[on] * (b[on, 2] - a[on, 2])
            z[i], spread[i] = zz.mean(), np.ptp(zz)
    return z, spread


def build_surface(inputs, start_z, spacing: float, prm: dict, report: dict | None = None):
    """The TIN of an operation: (points (n, 3), triangles (m, 3), domain polygon).

    start_z(xy) gives the starting terrain's elevation (for the boundary)."""
    report = {} if report is None else report
    report.pop("problems", None)
    breaks = list(inputs["breaks"])
    spots = inputs["spots"]
    if prm.get("simplify"):
        breaks = [simplify_line(b, prm["simplify_h"], prm["simplify_v"], prm["keep_angle"]) for b in breaks]
    level = [bool(np.ptp(b[:, 2]) < 1e-6) for b in breaks]
    breaks = [densify(b, spacing) for b in breaks]
    breaks, spots = _unstack(breaks, np.asarray(spots, float).reshape(-1, 3), float(prm.get("nudge", 0.0)), report)
    allxy = [b[:, :2] for b in breaks] + [spots[:, :2]]
    allxy = np.vstack(allxy) if allxy else np.zeros((0, 2))
    if not breaks and not len(spots):  # (Fen 261203: two grading TINs with only a boundary ran, changed
        # nothing, and said nothing)
        raise TinError("This TIN has no breaks or spot elevations: add them (Add breaks and spots from layers…)")
    if len(allxy) < 3 and inputs["boundary"] is None:
        raise TinError("This TIN has fewer than three points: add breaks or spot elevations")

    domain = inputs["boundary"]
    if domain is None:
        # no drawn boundary: the outline around the inputs, trimmed to within reach of them
        domain = auto_domain(breaks, spots, prm)
    domain = shapely.make_valid(domain).buffer(0)
    limits = inputs.get("snap_to")
    if limits is not None and prm.get("snap_boundary") and float(prm.get("snap_distance") or 0.0) > 0:
        snapped = snap_boundary(domain, limits, float(prm["snap_distance"]))
        if snapped is not None and not snapped.is_empty and snapped.area > 0:
            report["snapped"] = round(float(snapped.symmetric_difference(domain).area), 2)
            domain = snapped
    if domain.is_empty:
        raise TinError("The TIN boundary is empty")

    # boundary rings from the starting terrain (the TIN meets it exactly there)
    ring_pts, ring_edges, P = [], [], []
    n = 0
    for poly in shapely.get_parts(domain):
        for ring in [poly.exterior, *poly.interiors]:
            closed = np.asarray(ring.coords)[:, :2]  # first point repeated at the end
            xy = densify(np.column_stack([closed, np.zeros(len(closed))]), spacing)[:-1, :2]
            z = start_z(xy)
            if np.isnan(z).any():
                raise TinError("The TIN boundary reaches past the starting terrain")
            ring_pts.append(np.column_stack([xy, z]))
            k = len(xy)
            ring_edges.append(np.column_stack([np.arange(k) + n, (np.arange(k) + 1) % k + n]))
            n += k
    P = [*ring_pts]
    edges = [*ring_edges]
    inner = domain.buffer(-1e-6)
    level_flag = [np.full(n, -1)]  # per point: the level line it lies on (-1: none)
    for li, (b, lv) in enumerate(zip(breaks, level)):
        inside = shapely.contains_xy(inner, b[:, 0], b[:, 1])
        # split into runs of points inside the domain
        idx = np.nonzero(inside)[0]
        if len(idx) == 0:
            continue
        runs = np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1)
        for r in runs:
            seg = b[r]
            P.append(seg)
            level_flag.append(np.full(len(seg), li if lv else -1))
            if len(seg) >= 2:
                edges.append(np.column_stack([np.arange(len(seg) - 1) + n, np.arange(1, len(seg)) + n]))
            n += len(seg)
    if len(spots):
        inside = shapely.contains_xy(inner, spots[:, 0], spots[:, 1])
        P.append(spots[inside])
        level_flag.append(np.full(int(inside.sum()), -1))
        n += int(inside.sum())
    P = np.vstack(P)
    level_flag = np.concatenate(level_flag)
    edges = np.vstack(edges) if edges else np.zeros((0, 2), np.int64)

    # merge points at the same spot; disagreeing elevations are reported
    key = np.round(P[:, :2], 4)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    zsum = np.bincount(inv, P[:, 2])
    cnt = np.bincount(inv)
    zmin = np.full(len(first), np.inf)
    zmax = np.full(len(first), -np.inf)
    np.minimum.at(zmin, inv, P[:, 2])
    np.maximum.at(zmax, inv, P[:, 2])
    bad = np.nonzero(zmax - zmin > 0.01)[0]
    report["conflicts"] = [
        {"x": float(P[first[i], 0]), "y": float(P[first[i], 1]), "dz": float(zmax[i] - zmin[i])}
        for i in bad[:PROBLEM_LIMIT]
    ]
    report["conflict_count"] = int(len(bad))
    Q = np.column_stack([P[first, :2], zsum / cnt])
    qlevel = np.full(len(first), -1)
    np.maximum.at(qlevel, inv, level_flag)
    qe = inv[edges] if len(edges) else edges
    qe = qe[qe[:, 0] != qe[:, 1]] if len(qe) else qe
    qe = np.unique(np.sort(qe, axis=1), axis=0) if len(qe) else qe

    for c in report.get("conflicts", []):
        _problem(report, (c["x"], c["y"]), "Points at the same spot with different heights (averaged)", c["dz"])
    pts, tris, qe, qlevel = _triangulate(Q, qe, report, qlevel)
    n_clean = len(pts)
    fa = FlatAreas(prm.get("flat_triangles", True), prm.get("flat_edges", True))
    if fa.enabled:
        for _ in range(int(prm.get("_flat_passes", 1))):  # one pass, as Civil 3D does
            extra = fa.points(pts, tris, qe, domain, qlevel)
            if not len(extra):
                break
            Q2 = np.vstack([pts, extra])
            pts, tris, qe, qlevel = _triangulate(Q2, qe, report, np.concatenate([qlevel, np.full(len(extra), -1)]))
    report["flat_points"] = int(len(pts) - n_clean)
    cent = pts[tris][:, :, :2].mean(axis=1)
    tris = tris[shapely.contains_xy(domain, cent[:, 0], cent[:, 1])]
    report.update(points=int(len(pts)), triangles=int(len(tris)), breaks=len(breaks), spots=int(len(spots)))
    return pts, tris, domain


def _downhill(pts, z_ok, radius):
    """A function giving the downhill direction (unit xy) at a place, from a plane fitted to
    the inputs within radius of it (points on top of each other left out)."""
    cells = {}
    keys = np.floor(pts[:, :2] / radius).astype(np.int64)
    for i, k in enumerate(map(tuple, keys)):
        cells.setdefault(k, []).append(i)

    def at(xy):
        ci, cj = np.floor(np.asarray(xy) / radius).astype(np.int64)
        idx = [i for di in (-1, 0, 1) for dj in (-1, 0, 1) for i in cells.get((ci + di, cj + dj), ())]
        if len(idx) < 3:
            return None
        q = pts[np.asarray(idx)]
        q = q[z_ok[np.asarray(idx)] & (np.linalg.norm(q[:, :2] - xy, axis=1) <= radius)]
        if len(q) < 3:
            return None
        A = np.column_stack([q[:, 0] - xy[0], q[:, 1] - xy[1], np.ones(len(q))])
        (gx, gy, _), *_ = np.linalg.lstsq(A, q[:, 2], rcond=None)
        g = np.hypot(gx, gy)
        return None if g < 1e-9 else -np.array([gx, gy]) / g

    return at


def _unstack(breaks, spots, nudge, report):
    """Fen 261203: "If lines/points are located directly over one another ... offset them a tiny bit
    out towards the next lower contour ... and just note that it did that". A stretch of a break
    lying along a higher break or spot (in plan), or a spot on a higher one, is moved `nudge`
    downhill, at right angles to its own line, so a wall's top and bottom drawn on top of each other
    become a steep face, the way Civil 3D asks for wall breaklines. Lines that only cross are left
    to the crossing rules; lines repeated exactly are left out. Each fix is noted."""
    report["nudged"] = report["duplicates"] = 0
    if nudge <= 0 or not (breaks or len(spots)):
        return breaks, spots
    kept, seen = [], set()
    for b in breaks:
        key = np.round(b, 3).tobytes()
        if key in seen or np.round(b[::-1], 3).tobytes() in seen:
            _problem(report, b[len(b) // 2, :2], "The same line twice: one left out")
            report["duplicates"] += 1
            continue
        seen.add(key)
        kept.append(b)
    breaks = kept
    tol = max(nudge * 0.2, NODE_TOL * 5)
    lines = [shapely.LineString(b) for b in breaks]
    spot_pts = list(shapely.points(spots)) if len(spots) else []
    shapes = lines + spot_pts  # 3D: lines first, then spots
    tree = shapely.STRtree(shapes)
    allp = np.vstack([*breaks, spots]) if len(spots) else np.vstack(breaks)
    downhill = None

    def higher_at(j, xy):
        """The height of shape j where the points xy (on it) lie."""
        g = shapes[j]
        if j >= len(lines):
            return np.full(len(xy), spots[j - len(lines), 2])
        at = shapely.line_interpolate_point(g, shapely.line_locate_point(g, shapely.points(xy)))
        return shapely.get_coordinates(at, include_z=True)[:, 2]

    def move(i, pts, own_line):
        """Indices of pts (shape i's points) on top of a higher shape: moved downhill."""
        nonlocal downhill
        hit = np.zeros(len(pts), bool)
        P = shapely.points(pts[:, :2])
        for j in tree.query(shapes[i], predicate="dwithin", distance=tol):
            if j == i:
                continue
            near = shapely.dwithin(shapes[j], P, tol) & ~hit
            if not near.any():
                continue
            zj = higher_at(j, pts[near, :2])
            up = zj > pts[near, 2] + 0.01
            idx = np.nonzero(near)[0][up]
            hit[idx] = True
        if own_line:  # only stretches lying along the other (two or more points running): a line
            # merely crossing another is left to the crossing rules
            runs = np.split(np.arange(len(pts)), np.nonzero(np.diff(hit.astype(int)))[0] + 1)
            for r in runs:
                if hit[r[0]] and len(r) < 2:
                    hit[r] = False
        if not hit.any():
            return pts
        if downhill is None:
            z_ok = np.ones(len(allp), bool)
            downhill = _downhill(allp, z_ok, nudge * 200)
        out = pts.copy()
        for k in np.nonzero(hit)[0]:
            d = downhill(pts[k, :2])
            if own_line:  # at right angles to the line, on its downhill side
                a, b = pts[max(k - 1, 0), :2], pts[min(k + 1, len(pts) - 1), :2]
                t = b - a
                n = np.array([-t[1], t[0]]) / (np.hypot(*t) or 1.0)
                if d is not None and float(n @ d) < 0:
                    n = -n
                d = n
            if d is None:
                d = np.array([1.0, 0.0])
            out[k, :2] = pts[k, :2] + d * nudge
        report["nudged"] += int(hit.sum())
        _problem(
            report, pts[np.nonzero(hit)[0][0], :2], f"On top of a higher line or point: moved {nudge:g} downhill"
        )
        return out

    breaks = [move(i, b, True) for i, b in enumerate(breaks)]
    if len(spots):
        spots = np.vstack([move(len(lines) + i, spots[i : i + 1], False) for i in range(len(spots))])
    return breaks, spots


def snap_boundary(domain, limits, dist: float):
    """The boundary moved onto the limits (lines, shapely) wherever it comes within dist of them (0.80.0): each ring
    walked at a quarter of dist, every point that near moved to the nearest point of a limit. Returns the polygon."""
    if domain is None or domain.is_empty or limits is None or limits.is_empty:
        return domain
    if not domain.buffer(dist).intersects(limits):
        return domain
    step = max(dist / 4.0, 1e-3)

    def ring(coords):
        r = shapely.segmentize(shapely.LinearRing(coords), step)
        c = np.asarray(r.coords, float)[:-1, :2]
        pts = shapely.points(c)
        near = shapely.distance(pts, limits) <= dist
        if near.any():
            moved = shapely.shortest_line(pts[near], limits)
            c[near] = shapely.get_coordinates(moved)[1::2]
        return c

    parts = []
    for poly in shapely.get_parts(domain):
        if poly.geom_type != "Polygon":
            continue
        q = shapely.make_valid(shapely.Polygon(ring(poly.exterior.coords), [ring(h.coords) for h in poly.interiors]))
        parts += [g for g in shapely.get_parts(q) if g.geom_type == "Polygon" and g.area > 1e-6]
    if not parts:
        return domain
    return shapely.union_all(parts).buffer(0).simplify(1e-3)


def auto_domain(breaks, spots, prm):
    """The area a TIN covers when no boundary is drawn: a tight wrap round its inputs (a
    morphological closing: gaps between neighboring lines narrower than prm["wrap"] are
    bridged, wider bays and empty corners are left out), enclosed gaps kept, then the buffer.
    RDG request (0.6.7): the old outline (convex hull trimmed by distance) sat 60 ft out in
    places and a few feet in others, and the long thin triangles out there drew stray contours."""
    geoms = [shapely.LineString(b[:, :2]) for b in breaks if len(b) >= 2]
    if len(spots):
        geoms += list(shapely.points(np.asarray(spots)[:, :2]))
    if not geoms:
        return None
    allp = np.vstack([np.asarray(shapely.get_coordinates(g)) for g in geoms])
    if len(allp) < 3:
        return None
    wrap = float(prm.get("wrap", DEFAULTS["wrap"]) or 0.0)
    if wrap <= 0:
        dom = shapely.MultiPoint(allp).convex_hull
    else:
        r = wrap / 2.0
        ink = shapely.union_all([g.simplify(r / 25) for g in geoms])
        dom = ink.buffer(r, quad_segs=8).buffer(-r, quad_segs=8)
        dom = shapely.union_all([dom, ink.buffer(min(r / 50, 0.5), quad_segs=2)])  # lone lines and spots too
        dom = shapely.union_all(  # enclosed gaps stay inside: only outer edges are wrapped
            [
                shapely.Polygon(g.exterior)
                for g in shapely.get_parts(shapely.make_valid(dom))
                if g.geom_type == "Polygon"
            ]
        )
    buf = float(prm.get("boundary_buffer", DEFAULTS["boundary_buffer"]) or 0.0)
    return dom.buffer(buf, join_style="mitre").simplify(min(0.25, wrap / 400 if wrap else 0.25))


def domain_estimate(inputs, prm):
    """The area a TIN will cover (before computing it), or None without inputs."""
    if inputs["boundary"] is not None:
        return inputs["boundary"]
    return auto_domain(inputs["breaks"], inputs["spots"], prm)


def qlevel_ext(flags, n):
    if len(flags) >= n:
        return flags[:n]
    return np.concatenate([flags, np.full(n - len(flags), -1)])


NODE_TOL = 1e-3  # project units: the precision coordinates are stored to


def _node(Q, edges, report, tol=NODE_TOL):
    """Split breaks where they cross, touch or nearly overlap, before triangulating.

    The triangulation library can't resolve every crossing itself (nearly overlapping
    lines, e.g. a contour digitised twice, make it fail), so crossings become shared
    points here: an existing point when one is within tol, else a new point whose
    elevation is interpolated on each line through it (differences are reported).
    Returns (Q, edges) with no two edges crossing away from their ends."""
    if len(edges) < 2:
        return Q, edges
    A, B = Q[edges[:, 0], :2], Q[edges[:, 1], :2]
    segs = shapely.linestrings(np.stack([A, B], axis=1))
    tree = shapely.STRtree(segs)
    i, j = tree.query(segs, predicate="dwithin", distance=tol)
    keep = i < j
    i, j = i[keep], j[keep]
    if not len(i):
        return Q, edges
    ei, ej = edges[i], edges[j]
    shared = (ei[:, :, None] == ej[:, None, :]).any(axis=(1, 2))
    if shared.any():
        # pairs sharing an end only matter if the other ends overlap the other segment
        pa = shapely.points(np.vstack([Q[ej[:, 0], :2], Q[ej[:, 1], :2]]))
        pb = shapely.points(np.vstack([Q[ei[:, 0], :2], Q[ei[:, 1], :2]]))
        n = len(i)
        dj = shapely.distance(pa, np.concatenate([segs[i], segs[i]])).reshape(2, n)
        di = shapely.distance(pb, np.concatenate([segs[j], segs[j]])).reshape(2, n)
        not_shared_j = ~np.isin(ej, ei).T  # (2, n): end of j that isn't an end of i
        not_shared_i = ~np.isin(ei, ej).T
        close = ((dj < tol) & not_shared_j).any(0) | ((di < tol) & not_shared_i).any(0)
        sel = ~shared | close
        i, j = i[sel], j[sel]
    if not len(i):
        return Q, edges

    P = [q for q in Q]
    # every existing point by its snapped position: a crossing found again (e.g. on a later
    # pass) reuses the point already there instead of making an exact duplicate
    new_key = {tuple(k): n for n, k in enumerate(np.round(Q[:, :2] / tol).astype(np.int64).tolist())}
    zs = {}
    splits = {}

    def edge_param(e, c):
        a, b = P[edges[e, 0]][:2], P[edges[e, 1]][:2]
        d = b - a
        t = float(np.clip(np.dot(c - a, d) / max(np.dot(d, d), 1e-18), 0.0, 1.0))
        return t, float(np.linalg.norm(a + t * d - c))

    for a, b in zip(i.tolist(), j.tolist()):
        cands = []
        g = shapely.intersection(segs[a], segs[b])
        if not g.is_empty:
            cands += [np.asarray(c, float)[:2] for c in shapely.get_coordinates(g)]
        for e_from, e_to in ((a, b), (b, a)):
            for v in edges[e_from]:
                c = P[v][:2]
                if edge_param(e_to, c)[1] < tol:
                    cands.append(np.asarray(c, float))
        ends = list(dict.fromkeys([*edges[a].tolist(), *edges[b].tolist()]))
        for c in cands:
            # the point: an end of either segment when close, else a (shared) new point
            near = [v for v in ends if np.linalg.norm(P[v][:2] - c) < tol]
            at = P[near[0]][:2] if near else c
            hits = []
            for e in (a, b):
                if near and near[0] in edges[e]:
                    continue
                t, d = edge_param(e, at)
                if d <= tol and 0.0 < t < 1.0:
                    hits.append((e, t))
            if not hits:
                continue
            if near:
                v = near[0]
            else:
                k = tuple(np.round(c / tol).astype(np.int64).tolist())
                v = new_key.get(k)
                if v is None:
                    v = len(P)
                    new_key[k] = v
                    P.append(np.array([c[0], c[1], np.nan]))
            for e, t in hits:
                if v in edges[e]:
                    continue
                splits.setdefault(e, {})[v] = t
                if v >= len(Q):
                    za, zb = P[edges[e, 0]][2], P[edges[e, 1]][2]
                    zs.setdefault(v, []).append(za + t * (zb - za))
    if not splits:
        return Q, edges
    P = np.array(P, float)
    spread = 0
    for v, zz in zs.items():
        P[v, 2] = float(np.mean(zz))
        if np.ptp(zz) > 0.01:
            spread += 1
            _problem(report, P[v], "Breaks cross at different heights (averaged)", float(np.ptp(zz)))
    out = [edges[e : e + 1] for e in range(len(edges)) if e not in splits]
    for e, vs in splits.items():
        chain = [int(edges[e, 0]), *sorted(vs, key=vs.get), int(edges[e, 1])]
        out.append(np.column_stack([chain[:-1], chain[1:]]))
    E = np.vstack(out)
    E = E[E[:, 0] != E[:, 1]]
    E = np.unique(np.sort(E, axis=1), axis=0)
    report["crossings_split"] = report.get("crossings_split", 0) + len(splits)
    return P, E


PROBLEM_LIMIT = 5000


def _problem(report, xy, kind, dz=None):
    """Note something the preprocessing fixed, where it happened (shown on the map)."""
    lst = report.setdefault("problems", [])
    if len(lst) < PROBLEM_LIMIT:
        lst.append({"x": float(xy[0]), "y": float(xy[1]), "kind": kind, "dz": dz})


def _merge_close(Q, edges, flags, report, tol=NODE_TOL):
    """Snap points to a tol grid and merge those that land together (heights averaged,
    differences noted). Returns (Q, edges, flags) with no duplicate points."""
    key = np.round(Q[:, :2] / tol).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    if len(first) == len(Q):
        return Q, edges, flags
    m = len(first)
    zsum, cnt = np.bincount(inv, Q[:, 2], m), np.bincount(inv, minlength=m)
    zmin, zmax = np.full(m, np.inf), np.full(m, -np.inf)
    np.minimum.at(zmin, inv, Q[:, 2])
    np.maximum.at(zmax, inv, Q[:, 2])
    out = np.column_stack([Q[first, :2], zsum / cnt])
    for k in np.nonzero(zmax - zmin > 0.01)[0]:
        _problem(
            report, out[k], "Points at the same spot with different heights (averaged)", float(zmax[k] - zmin[k])
        )
    report["merged_points"] = report.get("merged_points", 0) + len(Q) - m
    f = np.full(m, -1)
    np.maximum.at(f, inv, flags)
    E = inv[edges] if len(edges) else edges
    if len(E):
        E = E[E[:, 0] != E[:, 1]]
        E = np.unique(np.sort(E, axis=1), axis=0)
    return out, E, f


def _cdt_robust(Q, edges, flags, report):
    """Triangulate, never failing on messy input: a duplicate point the library finds is merged,
    a break segment it can't place is left out (both noted where they are). As a last resort the
    points are triangulated without the breaks. Returns (Q, edges, flags, xy, triangles)."""
    import re

    edges = np.asarray(edges)
    for _ in range(500):
        try:
            xy, tris = _cdt(Q[:, :2], edges)
            return Q, edges, flags, xy, tris
        except RuntimeError as e:
            msg = str(e)
            dup = re.search(r"#(\d+) is a duplicate of #(\d+)", msg)
            if dup:
                a, b = int(dup.group(1)), int(dup.group(2))
                keep = np.ones(len(Q), bool)
                keep[a] = False
                if abs(Q[a, 2] - Q[b, 2]) > 0.01:
                    _problem(
                        report,
                        Q[b],
                        "Points at the same spot with different heights (averaged)",
                        float(abs(Q[a, 2] - Q[b, 2])),
                    )
                Q = Q.copy()
                Q[b, 2] = (Q[a, 2] + Q[b, 2]) / 2
                flags = flags.copy()
                flags[b] = max(flags[a], flags[b])
                remap = np.cumsum(keep) - 1
                E = np.where(edges == a, b, edges)
                E = remap[E]
                E = E[E[:, 0] != E[:, 1]]
                edges = np.unique(np.sort(E, axis=1), axis=0) if len(E) else E
                Q, flags = Q[keep], flags[keep]
                report["merged_points"] = report.get("merged_points", 0) + 1
                continue
            m = re.search(r"\((\d+), (\d+)\) and \((\d+), (\d+)\)", msg)
            hit = []
            if m and len(edges):
                for g in ((3, 4), (1, 2)):
                    pair = sorted([int(m.group(g[0])), int(m.group(g[1]))])
                    hit = np.nonzero((np.sort(edges, axis=1) == pair).all(axis=1))[0]
                    if len(hit):
                        break
            if len(hit):
                e0 = edges[hit[0]]
                _problem(report, Q[e0, :2].mean(axis=0), "Break segment left out (lies on another break)")
                report.setdefault("skipped_segments", []).append(Q[e0, :2].mean(axis=0).tolist())
                edges = np.delete(edges, hit, axis=0)
                continue
            if len(edges):  # anything else: keep the points, drop the breaks, and say so
                report["breaks_dropped"] = msg.splitlines()[0]
                _problem(report, Q[:, :2].mean(axis=0), "Breaks couldn't be used here: points only")
                edges = np.zeros((0, 2), np.int64)
                continue
            raise TinError(f"The TIN couldn't be triangulated: {msg.splitlines()[0]}") from e
    raise TinError("The TIN couldn't be triangulated: too many overlapping breaks (check for duplicated lines)")


def _triangulate(Q, edges, report, flags=None):
    """Clean up, then triangulate. Returns (points, triangles, edges, flags), all for the
    cleaned points (flags: the level line each point lies on, -1 for none)."""
    flags = np.full(len(Q), -1) if flags is None else np.asarray(flags)
    edges = np.asarray(edges, np.int64).reshape(-1, 2)
    report["crossings_split"] = 0
    Q, edges, flags = _merge_close(Q, edges, flags, report)
    for _ in range(4):  # splitting can create new near-touches; a few passes settle it
        n0, e0 = len(Q), len(edges)
        Q, edges = _node(Q, edges, report)
        flags = qlevel_ext(flags, len(Q))
        Q, edges, flags = _merge_close(Q, edges, flags, report)
        if len(Q) == n0 and len(edges) == e0:
            break
    Q, edges, flags, xy, tris = _cdt_robust(Q, edges, flags, report)
    z = np.full(len(xy), np.nan)
    z[: len(Q)] = Q[:, 2]
    if len(xy) > len(Q):  # crossing breaks the library split itself: points where they meet
        zn, spread = _z_on_edges(xy[len(Q) :], Q, edges)
        z[len(Q) :] = zn
        for q, sp in zip(xy[len(Q) :][spread > 0.01], spread[spread > 0.01]):
            _problem(report, q, "Breaks cross at different heights (averaged)", float(sp))
    report["crossing_conflicts"] = sum(
        1 for pr in report.get("problems", []) if pr["kind"].startswith("Breaks cross")
    )
    return np.column_stack([xy, z]), tris, edges, qlevel_ext(flags, len(xy))


class FlatAreas:
    """Civil 3D's "Minimize flat areas" for TINs built from contours (Autodesk Civil 3D User
    Guide, "To Minimize Flat Areas"), one pass as Civil 3D does:

    * flat triangles: a triangle whose three corners are at one height (inside a bend of a
      contour, or where it folds back at a hilltop, ridge end or valley head) gets a point at
      the middle of each of its edges that isn't a break;
    * flat edges: an edge (not a break) whose two ends are at one height, with the points
      opposite it on both sides higher, or both lower (a chord across a valley bottom or a
      ridge top), gets a point at its middle.

    Heights, as Civil 3D: linear interpolation along the chain of flat triangles to the first
    triangle that isn't flat (the ground beyond the contour on that side). Where the chain
    never leaves the contour (a top or a valley head, closed by the contour all round) the
    slope from outside continues inwards, up for tops and down for valleys. A new point never
    goes more than about half way to the next contour."""

    TOL = 1e-6

    def __init__(self, triangles: bool = True, edges: bool = True):
        self.triangles, self.edges = bool(triangles), bool(edges)

    @property
    def enabled(self) -> bool:
        return self.triangles or self.edges

    @staticmethod
    def interval(z) -> float:
        """The contour interval of the inputs: the usual step between heights many points share."""
        lev, cnt = np.unique(np.round(z, 3), return_counts=True)
        lev = lev[cnt >= 3]
        steps = np.diff(lev)
        steps = steps[steps > 1e-3]
        return float(np.median(steps)) if len(steps) else np.inf

    def points(self, pts, tris, constraint_edges, domain=None, line_of=None) -> np.ndarray:
        """New points (k, 3) for one pass; empty when nothing is flat.

        line_of: per point, the level line it lies on (-1: none). Only triangles and edges whose
        corners all lie on one line count as flat: ground between two different lines at the
        same height (a drawn level pad, a pond) is genuinely flat and stays so."""
        if not len(tris):
            return np.zeros((0, 3))
        z = pts[:, 2]
        nt = len(tris)
        e = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
        opp = np.concatenate([tris[:, 2], tris[:, 0], tris[:, 1]])
        tri_of = np.tile(np.arange(nt), 3)
        cons = np.sort(np.asarray(constraint_edges, np.int64).reshape(-1, 2), axis=1)
        n = len(pts) + 1
        ekey = e[:, 0] * n + e[:, 1]
        free = ~np.isin(ekey, cons[:, 0] * n + cons[:, 1]) if len(cons) else np.ones(len(e), bool)
        # the triangle on the other side of each edge (-1 at the outside)
        order = np.argsort(ekey, kind="stable")
        ks = ekey[order]
        pair = np.nonzero(ks[1:] == ks[:-1])[0]
        mate = np.full(len(e), -1)
        mate[order[pair]] = order[pair + 1]
        mate[order[pair + 1]] = order[pair]
        flat_tri = np.ptp(z[tris], axis=1) < self.TOL
        level = z[e[:, 0]]
        flat_edge = np.abs(z[e[:, 0]] - z[e[:, 1]]) < self.TOL
        if line_of is not None:
            lo = np.asarray(line_of)[: len(pts)]
            lt = lo[tris]
            flat_tri &= (lt[:, 0] >= 0) & (lt[:, 0] == lt[:, 1]) & (lt[:, 1] == lt[:, 2])
            flat_edge &= (lo[e[:, 0]] >= 0) & (lo[e[:, 0]] == lo[e[:, 1]])

        cand_edges, kind = [], []
        if self.triangles:
            sel = np.nonzero(flat_tri[tri_of] & free)[0]
            sel = sel[(mate[sel] < 0) | (sel < np.where(mate[sel] < 0, len(e), mate[sel]))]  # each edge once
            cand_edges.append(sel)
            kind.append(np.zeros(len(sel), np.int8))
        if self.edges:
            sel = np.nonzero(flat_edge & free & (mate >= 0) & ~flat_tri[tri_of])[0]
            sel = sel[sel < mate[sel]]
            m = mate[sel]
            sel = sel[~flat_tri[tri_of[m]]]
            m = mate[sel]
            da, db = z[opp[sel]] - level[sel], z[opp[m]] - level[sel]
            ok = ((da > self.TOL) & (db > self.TOL)) | ((da < -self.TOL) & (db < -self.TOL))
            cand_edges.append(sel[ok])
            kind.append(np.ones(int(ok.sum()), np.int8))
        if not cand_edges:
            return np.zeros((0, 3))
        sel = np.concatenate(cand_edges)
        kind = np.concatenate(kind)
        if not len(sel):
            return np.zeros((0, 3))
        _, keep = np.unique(ekey[sel], return_index=True)  # an edge of a flat triangle and a flat edge: once
        sel, kind = sel[keep], kind[keep]
        mid = (pts[e[sel, 0], :2] + pts[e[sel, 1], :2]) / 2
        if domain is not None:  # never add points outside the TIN's area
            ok = shapely.contains_xy(domain, mid[:, 0], mid[:, 1])
            sel, kind, mid = sel[ok], kind[ok], mid[ok]
        if not len(sel):
            return np.zeros((0, 3))
        L = level[sel]

        # flat regions: flat triangles joined across edges that aren't breaks
        parent = np.arange(nt)

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        jn = np.nonzero(free & (mate >= 0) & flat_tri[tri_of])[0]
        jn = jn[flat_tri[tri_of[mate[jn]]] & (np.abs(level[jn] - z[opp[mate[jn]]]) < self.TOL)]
        for a, b in zip(tri_of[jn].tolist(), tri_of[mate[jn]].tolist()):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
        root = np.array([find(t) for t in range(nt)])
        # exits of each region: free edges into a triangle that isn't flat -> the point beyond
        ex = np.nonzero(free & (mate >= 0) & flat_tri[tri_of])[0]
        ex = ex[~flat_tri[tri_of[mate[ex]]]]
        exit_region = root[tri_of[ex]]
        exit_pt = opp[mate[ex]]
        interval = self.interval(z)
        out = L.copy()
        own = np.where(kind == 0, root[tri_of[sel]], -1)
        # points of a flat region with exits: interpolate towards the nearest exit point
        by_region = {}
        for r, q in zip(exit_region.tolist(), exit_pt.tolist()):
            by_region.setdefault(r, []).append(q)
        enclosed = np.zeros(len(sel), bool)
        for i in np.nonzero(kind == 0)[0]:
            qs = by_region.get(int(own[i]))
            if not qs:
                enclosed[i] = True
                continue
            qs = np.unique(qs)
            d = np.linalg.norm(pts[qs, :2] - mid[i], axis=1)
            k = int(np.argmin(d))
            zo = z[qs[k]]
            # distance back to the contour: half the chord is a fair measure inside a bend
            dl = float(np.linalg.norm(pts[e[sel[i], 0], :2] - pts[e[sel[i], 1], :2])) / 2
            t = dl / max(dl + float(d[k]), 1e-9)
            out[i] = L[i] + (zo - L[i]) * t
        # flat edges, and closed tops and valley heads: continue the slope from outside
        ext = np.nonzero((kind == 1) | enclosed)[0]
        if len(ext):
            for lev in np.unique(np.round(L[ext], 6)):
                ii = ext[np.abs(L[ext] - lev) < self.TOL]
                o = np.abs(z - lev) >= self.TOL
                if not o.any():
                    continue
                P = pts[o]
                tree = shapely.STRtree(shapely.points(P[:, :2]))
                idx, d_o = tree.query_nearest(shapely.points(mid[ii]), return_distance=True, all_matches=False)
                zo = P[idx[1], 2]
                dl = np.linalg.norm(pts[e[sel[ii], 0], :2] - pts[e[sel[ii], 1], :2], axis=1) / 2
                slope = np.abs(zo - lev) / np.maximum(d_o + dl, 1e-9)
                if np.any(kind[ii] == 1):  # flat edges: the opposite points say up or down
                    m = mate[sel[ii]]
                    side = np.sign(lev - (z[opp[sel[ii]]] + z[opp[np.maximum(m, 0)]]) / 2)
                    sign = np.where(kind[ii] == 1, side, np.sign(lev - zo))
                else:
                    sign = np.sign(lev - zo)
                out[ii] = lev + sign * slope * dl
        cap = 0.45 * interval
        if np.isfinite(cap):
            out = L + np.clip(out - L, -cap, cap)
        return np.column_stack([mid, out])


def apply_to_tile(before, surf_sampler, domain):
    """A tile (Tin on the DEM grid) with z replaced by the TIN inside its domain; None if untouched."""
    from .terrain import Tin

    xy = before.points[:, :2]
    inside = shapely.contains_xy(domain, xy[:, 0], xy[:, 1])
    if not inside.any():
        return None
    z = before.points[:, 2].copy()
    zz = surf_sampler.sample(xy[inside])
    ok = np.isfinite(zz)
    idx = np.nonzero(inside)[0][ok]
    if not len(idx):
        return None
    z[idx] = zz[ok]
    return Tin(np.column_stack([xy, z]), before.triangles, before.flags)


def zone_tile(run, key, before, box, surf, domain):
    """A tile with the TIN in it, meshed as Terrain Precision says for the project area (0.82.0, #67, option A; Fen
    261216: "the zone mesh should drive the whole ground"; "those long triangles are killer"): the TIN is read at the
    tile's own DEM cells and meshed with the zone's mesh and tolerance, as the starting ground is; outside the TIN
    the tile as it was. The tile's edge points are all kept (so its neighbours still meet), with the cells along its
    edge that the mesh keeps inside the TIN (the tile beside it, sharing them, keeps the same), and the TIN's own
    outline a break line. Until 0.82 the TIN's own triangles were put in (0.65.0, Fen 261214, contours "tight to the
    original survey contours"), with every ground point inside it: on Site A 47,000 slivers of 109,000 graded
    triangles. Now its contours are within the zone's tolerance of the survey's. Returns a Tin, or None when the
    tile has no DEM block (the TIN's own triangles then, exact_tile)."""
    from . import survey
    from .rails import DECIMALS, EDGE_SNAP, _on_box, _weld
    from .sampling import TinSampler
    from .terrain import Tin, _ccw

    project = run.project
    start = getattr(run, "start", None)
    el = start.elements.get(key) if start is not None else None
    bp = cached_pset(el, "Ridge_Terrain") or {} if el is not None else {}
    ref = survey.reference(project)
    if "BlockCol" not in bp or not ref:
        return None
    part = domain.intersection(box)
    if part.is_empty or part.area <= 0:
        return None
    col, row, ncols, nrows = (int(bp[k]) for k in ("BlockCol", "BlockRow", "BlockCols", "BlockRows"))
    lgt = project.local_gt(json.loads(ref["GeoTransform"]))
    oe, on, oh = project.local_origin
    x0, dx, _r1, y0, _r2, dy = lgt
    cc, rr = np.meshgrid(np.arange(ncols), np.arange(nrows))
    cxy = np.column_stack([x0 + (col + cc.ravel() + 0.5) * dx - oe, y0 + (row + rr.ravel() + 0.5) * dy - on])
    before_z = TinSampler(before).sample
    in_dom = shapely.contains_xy(domain, cxy[:, 0], cxy[:, 1])
    zc = before_z(cxy)
    zt = surf.sample(cxy[in_dom])
    zc[np.flatnonzero(in_dom)[np.isfinite(zt)]] = zt[np.isfinite(zt)]
    bad = ~np.isfinite(zc)
    if bad.any():  # (a cell outside the tile's own triangles: the ground round it, the tiles beside it too, as the
        # tile beside it reads the cells it shares; else the nearest point's height)
        zc[bad] = np.asarray(run.sampler()(cxy[bad]), float)
        bad = ~np.isfinite(zc)
    if bad.any():
        from .sampling import nearest_index

        zc[bad] = before.points[nearest_index(before.points[:, :2], cxy[bad]), 2]
    zb = (zc + oh).reshape(nrows, ncols)
    settings = dict(start.settings)
    mesh = settings.get("mesh", "grid")
    store = "grid" if mesh == "grid" else survey.stored_mesh(mesh)
    stride = 1
    if store == "coarse":
        try:
            stride = survey.stride_for(project, start.grid.reader, settings)
        except Exception:  # noqa: BLE001 (no DEM open: every other cell's spacing guessed as one)
            stride = 1
    # 0.87.0 (Fen 261217: the ground by a TIN operation "fairly blocky ... will want to be much higher resolution"):
    # the Graded ground tolerance where it is set, in every phase after Existing
    from . import terrain_display

    tol = terrain_display.design_tolerance(project, run.sid) or float(settings.get("tolerance") or 0.0)
    verts, tris, _how = survey.mesh_block(zb, store, tol, col, row, stride)
    gxy = np.column_stack([x0 + (col + verts[:, 0] + 0.5) * dx - oe, y0 + (row + verts[:, 1] + 0.5) * dy - on])
    on_block_edge = (verts[:, 0] == 0) | (verts[:, 0] == ncols - 1) | (verts[:, 1] == 0) | (verts[:, 1] == nrows - 1)
    inside = shapely.contains_xy(domain, gxy[:, 0], gxy[:, 1]) & ~on_block_edge
    # along each edge, the cells where its heights bend more than the tolerance (inside the TIN), in order of their
    # coordinates: the tile beside it, sharing those cells, takes the same
    from .rails import _keep_bends

    zg = zc.reshape(nrows, ncols)
    deep = domain.buffer(-1.5 * max(abs(dx), abs(dy)))
    xg, yg = cxy[:, 0].reshape(nrows, ncols), cxy[:, 1].reshape(nrows, ncols)
    edge_xy = []
    for sl in ((0, slice(None)), (nrows - 1, slice(None)), (slice(None), 0), (slice(None), ncols - 1)):
        ex, ey, ez = xg[sl], yg[sl], zg[sl]
        along = ex if isinstance(sl[1], slice) else ey
        o = np.argsort(along, kind="stable")
        ex, ey, ez, along = ex[o], ey[o], ez[o], along[o]
        k = _keep_bends(along, ez, tol or 1e-6)
        q = np.column_stack([ex[k], ey[k]])
        # (only where the TIN reaches a cell past the edge: the tile beside it is then in the TIN too, and adds them)
        edge_xy.append(q[shapely.contains_xy(deep, q[:, 0], q[:, 1])])
    xy = before.points[:, :2]
    on_edge = shapely.distance(box.exterior, shapely.points(xy)) < EDGE_SNAP
    in_tin = shapely.contains_xy(domain.buffer(EDGE_SNAP), xy[:, 0], xy[:, 1])
    # the zone's mesh inside the TIN (its edge cells too, inside it), the tile's own points outside it and on its edge
    base_xy = np.vstack([xy[on_edge | ~in_tin], gxy[inside], *edge_xy])
    # (the TIN's own outline, not its piece's: that runs along the tile's edge too, and its ends there made points the
    # tile beside it didn't have)
    lines = [g for g in shapely.get_parts(shapely.intersection(domain.boundary, box)) if g.geom_type == "LineString"]
    new_xy, new_edges = [], []
    start_i = len(base_xy)
    for g in lines:
        c = np.round(np.asarray(g.coords, float)[:, :2], 6)
        if len(c) < 2:
            continue
        new_xy.append(c)
        new_edges += [(start_i + i, start_i + i + 1) for i in range(len(c) - 1)]
        start_i += len(c)
    allxy = _on_box(np.vstack([base_xy, *new_xy]) if new_xy else base_xy, box)
    _u, first, inv = np.unique(np.round(allxy, DECIMALS), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    uxy = allxy[np.sort(first)]
    order = np.argsort(first)
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    edges = rank[inv[np.array(new_edges, np.int64)]] if new_edges else np.zeros((0, 2), np.int64)
    edges = edges[edges[:, 0] != edges[:, 1]] if len(edges) else edges
    v, tri = _cdt_dropping(uxy, edges)
    v, tri = _weld(np.asarray(v, float)[:, :2], np.asarray(tri, np.int64))
    c = v[tri].mean(axis=1)
    tri = tri[shapely.contains_xy(box.buffer(EDGE_SNAP), c[:, 0], c[:, 1])]
    z = before_z(v)
    z_tin = surf.sample(v)
    dom = shapely.intersects_xy(domain.buffer(EDGE_SNAP), v[:, 0], v[:, 1])
    z = np.where(dom & np.isfinite(z_tin), z_tin, z)
    bad = ~np.isfinite(z)
    if bad.any():
        from .sampling import nearest_index

        z[bad] = before.points[nearest_index(xy, v[bad]), 2]
    p3 = np.column_stack([v, z])
    return Tin(p3, _ccw(p3, np.asarray(tri, np.int64)), None)


def exact_tile(before, box, pts, tris, domain, surf):
    """A tile with the TIN's own triangles in it (0.65.0, Exact mode; Fen 261214: "ideally the new contours that
    get exported back should fit tight to the original survey contours"): inside the TIN's domain every edge of the
    TIN is a breakline of the tile, so the tile's triangles there lie on the TIN's (cut where the tile's edge and its
    cells' points cross them), at the TIN's heights; outside it the tile as it was. Every point of the tile is kept
    (its edge, so neighbors still meet; its cells, so an operation graded on it later has them). Returns a Tin, or
    None when the TIN doesn't reach into the tile.
    (Until 0.65.0 a TIN was sampled at the tile's DEM cells: a contour traced on it wandered off the survey's
    by up to half a cell.)"""
    from .rails import DECIMALS, EDGE_SNAP, _on_box, _weld
    from .sampling import TinSampler
    from .terrain import Tin, _ccw

    part = domain.intersection(box)
    if part.is_empty or part.area <= 0:
        return None
    bp = before.points
    xy = bp[:, :2]
    keep_xy = xy  # (every cell's point kept, at the TIN's height inside it: what grades on it later has them)
    # the TIN's edges near the tile, clipped to its domain within the tile, and the domain's edge there
    e = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    a, b = pts[e[:, 0], :2], pts[e[:, 1], :2]
    x0, y0, x1, y1 = box.bounds
    near = ((np.maximum(a[:, 0], b[:, 0]) >= x0) & (np.minimum(a[:, 0], b[:, 0]) <= x1)
            & (np.maximum(a[:, 1], b[:, 1]) >= y0) & (np.minimum(a[:, 1], b[:, 1]) <= y1))  # fmt: skip
    segs = shapely.linestrings(np.stack([a[near], b[near]], axis=1))
    lines = [g for g in shapely.get_parts(shapely.intersection(segs, part)) if g.geom_type == "LineString"]
    lines += [g for g in shapely.get_parts(shapely.intersection(part.boundary, box)) if g.geom_type == "LineString"]
    # (0.67.0, Site A' 90 Percent Grading: 12 tiles failed, "intersection of constraint edges can not be
    # resolved", two lines all but crossing at a hair's angle) noded on the grid the coordinates are stored to: every
    # crossing a point of both, no two lines nearer than that without meeting
    if lines:
        noded = shapely.union_all(lines, grid_size=10.0**-DECIMALS)
        lines = [g for g in shapely.get_parts(noded) if g.geom_type == "LineString" and g.length > 0]
    new_xy, new_edges = [], []
    start = len(keep_xy)
    for g in lines:
        c = np.round(np.asarray(g.coords, float)[:, :2], 6)
        if len(c) < 2:
            continue
        new_xy.append(c)
        new_edges += [(start + i, start + i + 1) for i in range(len(c) - 1)]
        start += len(c)
    base_xy = np.vstack([keep_xy, *new_xy]) if new_xy else keep_xy
    raw_edges = np.array(new_edges, np.int64).reshape(-1, 2)
    before_z = TinSampler(before).sample

    def heights(v):
        z_before = before_z(v)
        z_tin = surf.sample(v)
        in_dom = shapely.intersects_xy(domain.buffer(EDGE_SNAP), v[:, 0], v[:, 1])
        z = np.where(in_dom & np.isfinite(z_tin), z_tin, z_before)
        bad = ~np.isfinite(z)
        if bad.any():  # (a hair off the tile's own triangles: the nearest point of it)
            from .sampling import nearest_index

            j = nearest_index(xy, v[bad])
            z[bad] = bp[j, 2]
        return z

    def mesh(more=None):
        allxy = _on_box(np.vstack([base_xy, more]) if more is not None and len(more) else base_xy, box)
        _u, first, inv = np.unique(np.round(allxy, DECIMALS), axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        uxy = allxy[np.sort(first)]
        order = np.argsort(first)
        rank = np.empty(len(order), np.int64)
        rank[order] = np.arange(len(order))
        edges = rank[inv[raw_edges]] if len(raw_edges) else np.zeros((0, 2), np.int64)
        edges = edges[edges[:, 0] != edges[:, 1]] if len(edges) else edges
        v, tri = _cdt_dropping(uxy, edges)
        v, tri = _weld(np.asarray(v, float)[:, :2], np.asarray(tri, np.int64))
        c = v[tri].mean(axis=1)
        tri = tri[shapely.contains_xy(box.buffer(EDGE_SNAP), c[:, 0], c[:, 1])]  # (the square's own triangles)
        return v, tri, heights(v)

    v, tri, z = mesh()
    p3 = np.column_stack([v, z])
    return Tin(p3, _ccw(p3, np.asarray(tri, np.int64)), None)


def _cdt_dropping(xy, edges, most: int = 50):
    """_cdt, and where two constraint edges still can't be resolved the shorter left out (its points stay), noted;
    at most `most` times."""
    import re

    from . import log

    edges = np.asarray(edges, np.int64).reshape(-1, 2)
    for _ in range(most):
        try:
            return _cdt(xy, edges)
        except RuntimeError as e:
            m = re.search(r"\((\d+), (\d+)\) and \((\d+), (\d+)\)", str(e))
            if not m:
                raise
            a, b, c, d = (int(g) for g in m.groups())
            la = float(np.hypot(*(xy[a] - xy[b])))
            lc = float(np.hypot(*(xy[c] - xy[d])))
            drop = (a, b) if la <= lc else (c, d)
            keep = ~(((edges[:, 0] == drop[0]) & (edges[:, 1] == drop[1]))
                     | ((edges[:, 0] == drop[1]) & (edges[:, 1] == drop[0])))  # fmt: skip
            if keep.all():
                raise
            log.note(f"A breakline piece {min(la, lc):.3f} long left out where two lines all but crossed", "DEBUG")
            edges = edges[keep]
    return _cdt(xy, edges)


def check(inputs, start_z) -> dict:
    """How the survey compares with the starting terrain (for spotting datum errors)."""
    pts = [b for b in inputs["breaks"]] + [inputs["spots"]]
    pts = np.vstack(pts) if pts else np.zeros((0, 3))
    if not len(pts):
        return {"n": 0}
    z0 = start_z(pts[:, :2])
    ok = np.isfinite(z0)
    d = pts[ok, 2] - z0[ok]
    if not len(d):
        return {"n": 0}
    return {
        "n": int(len(d)),
        "mean": float(d.mean()),
        "median": float(np.median(d)),
        "max": float(np.abs(d).max()),
        "warn": bool(abs(np.median(d)) > 0.5),
    }


def describe_check(c, unit="ft") -> str:
    if not c or not c.get("n"):
        return "No survey points over the starting terrain to compare."
    s = (
        f"Survey vs starting terrain: {c['median']:+.2f} {unit} typical (mean {c['mean']:+.2f}), "
        f"{c['max']:.2f} {unit} at most, over {c['n']} points."
    )
    if c.get("warn"):
        s += " The survey sits consistently above or below: check the vertical datum or units, or set an offset."
    return s


# ---------- the operation ----------


@kinds.register
class TinOperation(kinds.OperationKind):
    """A surface triangulated from breaks, spot elevations and an optional boundary."""

    key = KIND
    label = "TIN"
    pset = "Ridge_Operation"

    def signature(self, project, el, sid) -> list:
        sig = [json.dumps(settings(project, el, sid), sort_keys=True)]
        for inp in sorted(input_elements(project, el, sid), key=lambda e: e.GlobalId):
            if is_automatic(inp):
                continue  # the record of the outline used: an output, not an input
            r = role(inp)
            if r == "break":
                g = np.round(break_points(inp), 4).tolist()
            elif r == "spot":
                g = np.round(spot_point(inp), 4).tolist()
            else:
                b = boundary_polygon(inp)
                g = b.wkt if b is not None else None
            sig.append((inp.GlobalId, r, g))
        # a TIN holding heights stored at elevation 0 is built differently from 0.38 on (gather heals them):
        # its fingerprint says so, so a project saved before is regraded at its next Refresh; no other TIN is
        zero = -float(project.origin[2])
        if abs(zero) > FAR_FROM_ZERO_M / project.length_unit.metres and any(
            isinstance(g, list) and len(g) and np.any(np.abs(np.atleast_2d(np.array(g, float))[:, 2] - zero) < 1e-4)
            for _id, r, g in sig[1:]
            if r in ("break", "spot")
        ):
            sig.append("heights at elevation 0 taken as missing")
        from .terrain_display import terrain_mode

        if terrain_mode(project) == "exact":  # (0.82.0: the zone's mesh of it in the tiles; Draft as before)
            sig.insert(1, "zone mesh")
            from . import terrain_display

            if terrain_display.design_tolerance(project, sid):  # (0.87.0)
                sig.insert(2, ("graded tolerance", round(terrain_display.design_tolerance(project, sid), 4)))
        return sig

    def reach(self, project, el, sid, grade):
        prm = settings(project, el, sid)
        d = domain_estimate(gather(project, el, sid, prm), prm)
        return d.buffer(10.0) if d is not None else None

    def apply(self, run, el) -> None:
        from .sampling import TinSampler
        from .terrain import Tin

        project, sid = run.project, run.sid
        prm = settings(project, el, sid)
        spacing = prm["spacing"] or float(np.sqrt(run.start.cell_area()))
        report = {}
        inputs = gather(project, el, sid, prm)
        if inputs.get("healed"):  # never silently
            from . import log

            report["healed"] = inputs["healed"]
            log.note(f"{run.name}: {inputs['healed']} heights stored at elevation 0 taken as missing and filled in "
                     "from their neighbors (unset vertices of the file they came from)")  # fmt: skip
        zf = run.sampler()
        report["check"] = check(inputs, zf)  # against the terrain before this TIN
        if prm.get("snap_boundary") and getattr(run, "regions", None):  # (0.80.0: the operations above it)
            from . import grading, wallop

            lims = [g.boundary for op, g in run.regions.items()
                    if grading.kind_of(op) in (grading.AREA, grading.LINEAR) and not wallop.is_wall(op)]  # fmt: skip
            if lims:
                inputs["snap_to"] = shapely.union_all(lims)
        run.step(0.05, f"{run.name}: triangulating")
        pts, tris, domain = build_surface(inputs, zf, spacing, prm, report)
        surf = TinSampler(Tin(pts, tris, None))
        from .terrain_display import terrain_mode

        exact = terrain_mode(project) == "exact"  # (0.65.0: its own triangles in the tiles)
        keys = list(run.keys())
        for n, key in enumerate(keys):
            if n % 20 == 0:
                run.step(0.4 + 0.6 * n / max(len(keys), 1), f"{run.name}: sampling the terrain")
            before = run.before(key)
            bxy = before.points[:, :2]
            box = shapely.box(*bxy.min(axis=0), *bxy.max(axis=0))  # (the tile's own square, from its points)
            if not domain.intersects(box):
                continue
            after = apply_to_tile(before, surf, domain)
            if after is None and not (exact and domain.intersection(box).area > 0):
                continue
            # (0.82.0: in Exact, a tile the TIN covers any of goes through it, though none of the tile's own points is
            # inside it: the tile beside it adds the cells along their shared edge, so this one must too)
            if exact:
                try:
                    sharp = zone_tile(run, key, before, box, surf, domain)
                    if sharp is None:  # (no DEM block for this tile: the TIN's own triangles, as until 0.82)
                        sharp = exact_tile(before, box, pts, tris, domain, surf)
                except Exception as e:  # (said, never silently: this tile sampled at its cells, as in Draft)
                    from . import log

                    log.caught(e, f"{run.name}: its own triangles in tile {key}")
                    sharp = None
                if sharp is not None:
                    run.replace(key, sharp, before=before, recorded=after if after is not None else before)
                    continue
                if after is None:
                    continue
            run.replace(key, after)  # no source: TINs record no cut and fill of their own (as before)
        run.record(el, report=report, domain=domain.wkt)
        if inputs["boundary"] is None:
            # also(): done now, and again if this result is replayed (the outline is part of what
            # the operation produces, though it isn't a tile)
            run.also(
                lambda: store_automatic_boundary(project, el, sid, domain),
                saved=["tin.boundary", el.GlobalId, sid, domain.wkt],
            )

    def options(self, project, el, sid, v) -> None:
        from . import operations, panel

        prm = settings(project, el, sid)
        ins = input_elements(project, el, sid)
        drawn = [e for e in ins if role(e) == "boundary" and not is_automatic(e)]
        # the boundary as a dropdown (RDG request 0.8.5): Automatic, the boundary in use, and always
        # a last choice to add or replace it
        current = BOUNDARY_AUTO if not drawn else drawn[0].GlobalId
        names = ", ".join(sorted({e.Name or "Boundary" for e in drawn}))
        choices = ((BOUNDARY_AUTO, "Automatic"),)
        if drawn:
            choices += ((current, names),)
        choices += ((BOUNDARY_DRAW, "Draw a boundary…"), (BOUNDARY_ADD, "Add or replace TIN boundary…"))
        boundary = panel.Field(
            "boundary",
            "Boundary",
            "choice",
            "The TIN's outer edge. Automatic: Ridge wraps the breaks and spots (see Advanced (TIN)). "
            "Draw: draw its outline in the TIN's Boundary layer. Add or replace: use polygons or closed "
            "lines from a layer.",
            choices=choices,
        )
        v.fields = [(boundary, current)] + [(f, prm.get(f.key)) for f in panel.FIELDS[self.key]]
        n = {r: sum(1 for e in ins if role(e) == r and not is_automatic(e)) for r in ("break", "spot", "boundary")}
        bez = sum(1 for e in ins if role(e) == "break" and bezier_of(e) is not None)
        # RDG request 0.8.5: the TIN's summary sits above its options
        v.summary.append(
            f"{n['break']} breaks{f' ({bez} curves)' if bez else ''}, {n['spot']} spot elevations, "
            + (
                "a drawn boundary"
                if n["boundary"]
                else "automatic boundary (shown in its Boundary layer; edit it to make it yours)"
            )
        )
        rep = operations.info(project, el).get("report") or {}
        if rep.get("check"):
            unit = "m" if project.length_unit.is_metric else "ft"
            v.summary.append(describe_check(rep["check"], unit))
        probs = problems(project, el)
        if probs:
            from collections import Counter

            for kind, n in Counter(pr["kind"] for pr in probs).most_common():
                v.summary.append(f"{n} × {kind}")
            v.summary.append(
                "Each place is circled in red (the TIN's “problems” layer in QGIS, “Problems” in Blender); "
                "in QGIS the lines involved are copied to its “problem lines” layer."
            )
        if rep.get("breaks_dropped"):
            v.summary.append("The breaks couldn't be used at all, so the TIN was built from their points only.")
        v.buttons = [
            ("tin_inputs", "Add breaks and spots from layers…"),
            ("tin_check", "Check against terrain"),
        ]
        if bez:
            v.buttons.append(("tin_downsample", "Convert curves to polylines…"))

    def set_option(self, project, el, sid, key, value):
        from . import operations

        if key == "boundary":
            if value == BOUNDARY_AUTO:  # back to the automatic boundary: the drawn ones leave this state
                remove_drawn_boundaries(project, el, sid)
            return el  # ADD and DRAW are the app's to handle (a layer to ask for; drawing); a drawn one: no change
        prm = dict(operations.get(project, el, sid, "params") or {})
        prm[key] = value
        operations.set_value(project, el, sid, "params", prm)
        return el


@kinds.register
class TinInput(kinds.ElementKind):
    """A break, spot elevation or boundary of a TIN."""

    key = "TinInput"
    label = "TIN input"
    ifc_class = "IfcAnnotation"
    pset = "Ridge_TinInput"
    carries_forward = False
