"""Plant models (0.15, Fen 261123): a plant type's Complex model (from Botanique, in Blender) and the
Simple model made from it, which is what the IFC holds.

The Complex model lives in the Blender file only (a hidden "Ridge plant library": wood and leaves
kept apart, so the wood alone is the dead plant, Kill). The IFC holds what every IFC program can
show: the Simple model, untextured (Fen: "simple untextured in the IFC"). Made from the Complex
model (0.18.1, Fen 261125: "they are full rectangles … the outlines should follow the actual
leaves, branches and trunk"): three crossed upright planes, each the model's silhouette seen square
on to it, and a plan shape a third of the way up (not at the ground), the model's outline seen from
above. That outline is also the type's FootPrint (its plan symbol: QGIS draws it). Each type knows it has a Complex
model (`Ridge_PlantType.HasComplexModel`) and its size (`ModelHeight`, `ModelSpread`).

Sizes: a model is scaled to its type's height: LandFX's mature height when the schedule gave one,
else the type's default (plantlife: Tree, Shrub, Forb, Grass)."""

from __future__ import annotations

import math

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_PlantType"


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def target_height(project, t) -> float:
    """The height (project units) a model of t is scaled to: its mature height (from LandFX or a
    hand edit, else its type's default: plantlife, Fen 261130)."""
    from . import plantlife

    return float(plantlife.value(project, t, "MatureHeight")[0])


PLAN_AT = 1.0 / 3.0  # the plan shape's height, of the model's (Fen 261125: "1/3 of the way up")


def simple_mesh(height, spread, planes=3, disc=16):
    """Three crossed upright planes (height × spread, through the trunk) and a plan disc a third
    of the way up: (points (n, 3), triangles (m, 3)), the base at 0. Double-sided: each plane's
    two triangles are given both ways. (For a model whose shape isn't known: silhouettes is the
    one made from a Complex model.)"""
    pts, tris = [], []
    r = spread / 2.0
    for k in range(planes):
        a = math.pi * k / planes
        dx, dy = r * math.cos(a), r * math.sin(a)
        b = len(pts)
        pts += [(-dx, -dy, 0.0), (dx, dy, 0.0), (dx, dy, height), (-dx, -dy, height)]
        tris += [(b, b + 1, b + 2), (b, b + 2, b + 3), (b, b + 2, b + 1), (b, b + 3, b + 2)]
    c = len(pts)
    pts.append((0.0, 0.0, PLAN_AT * height))
    for k in range(disc):
        a = 2 * math.pi * k / disc
        pts.append((r * math.cos(a), r * math.sin(a), PLAN_AT * height))
    for k in range(disc):
        tris.append((c, c + 1 + k, c + 1 + (k + 1) % disc))
        tris.append((c, c + 1 + (k + 1) % disc, c + 1 + k))
    return np.array(pts, float), np.array(tris, np.int64)


SAMPLE = 20_000  # the most of a model's points its outlines are traced from
HULL_RATIO = 0.2  # how closely an outline follows the points (0: tightest; 1: the convex hull)


def _outline(xy, detail):
    """The outline round 2D points: their concave hull, simplified to `detail`; a Polygon."""
    import shapely

    xy = np.unique(np.round(np.asarray(xy, float), 6), axis=0)
    if len(xy) < 3:
        return shapely.Polygon()
    g = shapely.concave_hull(shapely.MultiPoint(xy), ratio=HULL_RATIO)
    if g.geom_type != "Polygon" or g.area <= 0:
        g = shapely.convex_hull(shapely.MultiPoint(xy))
    if g.geom_type != "Polygon":
        return shapely.Polygon()
    g = shapely.make_valid(g.simplify(detail, preserve_topology=True))
    if g.geom_type != "Polygon":
        polys = [q for q in shapely.get_parts(g) if q.geom_type == "Polygon"]
        g = max(polys, key=lambda q: q.area) if polys else shapely.Polygon()
    return shapely.Polygon(g.exterior) if not g.is_empty else g  # (no holes: a silhouette)


def silhouettes(points, planes=3, seed=0):
    """A Complex model's Simple model (Fen 261125): `planes` crossed upright planes through the
    trunk (its origin), each the model's silhouette seen square on, and its plan outline a third
    of the way up. points: the model's vertices (n, 3), its base at 0. Returns (points (k, 3),
    triangles (m, 3), plan outline (j, 2) round the trunk). Double-sided."""
    from .background import _triangulate

    p = np.asarray(points, float)
    if len(p) > SAMPLE:
        p = p[np.random.default_rng(seed).choice(len(p), SAMPLE, replace=False)]
    height = float(p[:, 2].max()) if len(p) else 0.0
    if len(p) < 3 or height <= 0:
        raise ValueError("The model has no height")
    detail = height / 100.0
    out_p, out_t, n = [], [], 0

    def add(xyz, tris):
        nonlocal n
        out_p.append(xyz)
        out_t.extend([tris + n, tris[:, ::-1] + n])
        n += len(xyz)

    for k in range(planes):
        a = math.pi * k / planes
        c, s = math.cos(a), math.sin(a)
        u = p[:, 0] * c + p[:, 1] * s
        shape = _outline(np.column_stack([u, p[:, 2]]), detail)
        if shape.is_empty:
            continue
        uz, tris = _triangulate(shape)
        if len(tris):
            add(np.column_stack([uz[:, 0] * c, uz[:, 0] * s, uz[:, 1]]), tris)
    plan = _outline(p[:, :2], detail)
    ring = np.zeros((0, 2))
    if not plan.is_empty:
        xy, tris = _triangulate(plan)
        if len(tris):
            add(np.column_stack([xy, np.full(len(xy), PLAN_AT * height)]), tris)
        ring = np.asarray(plan.exterior.coords, float)[:-1, :2]
    if not out_t:
        raise ValueError("The model's outline couldn't be traced")
    return np.vstack(out_p), np.vstack(out_t).astype(np.int64), ring


# ---------- the plan symbol (0.21, Fen 261202: "experiment with a few options") ----------

PLAN_STYLES = (
    ("outline", "Outline"),  # the model's canopy seen from above
    ("cloud", "Cloud"),  # that outline in scallops, a drawn tree's
    ("branches", "Branches"),  # the outline and the model's main branches seen from above
    ("spokes", "Spokes"),  # the outline and eight lines from the trunk: an architect's tree
    ("circle", "Circle"),  # a circle its width wide, the trunk at its middle
)


def plan_style(t) -> str:
    v = str((cached_pset(t, PSET) or {}).get("PlanSymbol") or "outline") if t else ""
    return v if v in dict(PLAN_STYLES) else "outline"


def plan_symbol(style, ring, lines=(), spread: float = 0.0):
    """(fill polygon, extra lines) of a plant's plan symbol round its trunk (project units):
    ring, its outline (n, 2) (None: a circle spread wide); lines, its main branches seen from
    above. Shapely geometries; lines a MultiLineString or None."""
    import shapely

    if ring is None or len(ring) < 3 or style == "circle":
        none = ring is None or len(ring) < 3
        r = max(float(spread) / 2, 0.01) if none else float(np.max(np.hypot(*np.asarray(ring).T)))
        poly = shapely.Point(0, 0).buffer(r, 32)
    else:
        poly = shapely.make_valid(shapely.Polygon(ring)).buffer(0)
    extra = None
    if style == "cloud" and not poly.is_empty:
        size = float(np.sqrt(poly.area / np.pi))  # (its radius were it round)
        r = max(size * 0.2, 1e-3)
        core = poly.buffer(-r).buffer(r * 0.2).simplify(r * 0.3)  # (in from the edge, smoothed)
        core = core if not core.is_empty else poly.buffer(-r * 0.5)
        edge = (core if core.geom_type == "Polygon" else core.convex_hull).exterior
        n = max(int(edge.length / (1.3 * r)), 8)
        bumps = [edge.interpolate(k * edge.length / n).buffer(r, 8) for k in range(n)]
        poly = shapely.union_all([core, *bumps]).buffer(0)
    elif style == "branches" and lines:
        parts = [shapely.LineString(ln) for ln in lines if len(ln) >= 2]
        extra = shapely.MultiLineString(parts).intersection(poly.buffer(1e-6)) if parts else None
    elif style == "spokes" and not poly.is_empty:
        far = float(np.sqrt(poly.area / np.pi)) * 3 + 1.0
        spokes = []
        for a in np.arange(8) * np.pi / 4:  # (each from the trunk to the outline it first meets)
            cut = shapely.LineString([(0, 0), (far * np.cos(a), far * np.sin(a))]).intersection(poly)
            near = [
                g
                for g in shapely.get_parts(cut)
                if g.geom_type == "LineString" and g.distance(shapely.Point(0, 0)) < 1e-6
            ]
            spokes += near[:1]
        extra = shapely.MultiLineString(spokes) if spokes else None
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda q: q.area)
    return poly, (extra if extra is not None and not extra.is_empty else None)


def branch_lines(t) -> list:
    """The model's main branches seen from above, kept with its plan outline (the FootPrint's other
    curves, 0.21): [(n, 2)], project units round the trunk."""
    out, first = [], True
    for rm in (t.RepresentationMaps or []) if t is not None else []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier != "FootPrint":
            continue
        for item in rep.Items:
            for c in getattr(item, "Elements", None) or [item]:
                if c.is_a("IfcIndexedPolyCurve"):
                    if first:
                        first = False
                        continue
                    out.append(np.asarray(c.Points.CoordList, float)[:, :2])
    return out


def set_model(project, t, height, spread, points=None, plan_lines=None) -> None:
    """t has a Complex model height × spread (project units): its IFC Body becomes the Simple model
    and its type remembers the model's size. With points (the model's vertices, project units, its
    base at 0) the Simple model is its silhouettes and the type's FootPrint its plan outline
    (0.18.1); without, crossed planes and a disc."""
    m = project.model
    set_texture(project, t, None)  # (its image goes with the old Body; the app renders a new one)
    outline = None
    if points is not None:
        pts, tris, outline = silhouettes(points)
    else:
        pts, tris = simple_mesh(height, spread)
    body = m.createIfcTriangulatedFaceSet(m.createIfcCartesianPointList3D(np.round(pts, 4).tolist()), None, False,
                                          (tris + 1).tolist(), None)  # fmt: skip
    rep = next((rm.MappedRepresentation for rm in t.RepresentationMaps or []
                if rm.MappedRepresentation.RepresentationIdentifier == "Body"), None)  # fmt: skip
    if rep is None:
        rep = m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [body])
        ifcopenshell.api.run("geometry.assign_representation", m, product=t, representation=rep)
    else:  # in place: every plant maps the type's Body, so the map stays and its item changes
        old = list(rep.Items)
        rep.Items = [body]
        for item in old:
            ifcopenshell.util.element.remove_deep2(m, item)
    if outline is not None and len(outline) >= 3:
        set_footprint(project, t, outline, plan_lines)
    side = elevation_outline(points) if points is not None else None
    if side is not None and len(side) >= 3:  # (0.30: its outline from the side, for sections and elevations)
        set_profile(project, t, side)
    project._set_pset(t, PSET, {"HasComplexModel": True, "ModelHeight": float(height),
                                "ModelSpread": float(spread)})  # fmt: skip


def set_footprint(project, t, ring, lines=None) -> None:
    """The type's plan symbol (its FootPrint curve) becomes this closed outline (project units,
    round the plant's origin), and its main branches seen from above (lines, 0.21) as more curves:
    every plant maps it, so the plan follows the model."""
    m = project.model
    ring = np.round(np.asarray(ring, float)[:, :2], 4)
    n = len(ring)
    curve = m.createIfcIndexedPolyCurve(m.createIfcCartesianPointList2D(ring.tolist()),
                                        [m.createIfcLineIndex([*range(1, n + 1), 1])], False)  # fmt: skip
    curves = [curve]
    for ln in lines or ():
        ln = np.round(np.asarray(ln, float)[:, :2], 4)
        if len(ln) >= 2 and np.ptp(ln, axis=0).max() > 0:
            idx = [m.createIfcLineIndex(list(range(1, len(ln) + 1)))]
            curves.append(m.createIfcIndexedPolyCurve(m.createIfcCartesianPointList2D(ln.tolist()), idx, False))
    rep = next((rm.MappedRepresentation for rm in t.RepresentationMaps or []
                if rm.MappedRepresentation.RepresentationIdentifier == "FootPrint"), None)  # fmt: skip
    item = m.createIfcGeometricCurveSet(curves)
    if rep is None:
        rep = m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "GeometricCurveSet", [item])
        ifcopenshell.api.run("geometry.assign_representation", m, product=t, representation=rep)
        return
    old = list(rep.Items)
    rep.Items = [item]
    for it in old:
        ifcopenshell.util.element.remove_deep2(m, it)


# ---------- the elevation profile (0.30, Fen 261205: "these 2D section profiles untextured would also be
# the ones saved in the IFC and used in QGIS or elsewhere"; "any reason not to just add them as the
# section/elevation views in IFC now?") ----------
#
# A species' outline seen from the side, kept on its type as IFC's own "Profile" representation (an
# upright curve through the trunk, in the plane of X and Z; its context's target view ELEVATION_VIEW),
# beside its Body and FootPrint. Section drawings draw it (both apps), and any IFC program that shows
# elevation views can.

PROFILE = "Profile"


def elevation_outline(points, seed=0):
    """A model's outline seen square on from the side: (n, 2) of (across, up), its base at 0, the trunk
    at 0 across. points: the model's vertices (n, 3). None when it can't be traced."""
    p = np.asarray(points, float)
    if len(p) > SAMPLE:
        p = p[np.random.default_rng(seed).choice(len(p), SAMPLE, replace=False)]
    height = float(p[:, 2].max()) if len(p) else 0.0
    if len(p) < 3 or height <= 0:
        return None
    shape = _outline(np.column_stack([p[:, 0], p[:, 2]]), height / 100.0)
    if shape.is_empty:
        return None
    return np.asarray(shape.exterior.coords, float)[:-1, :2]


def _profile_context(project):
    try:
        return project.context(PROFILE)
    except KeyError:
        parent = next(c for c in project.model.by_type("IfcGeometricRepresentationContext", include_subtypes=False)
                      if c.ContextType == "Model")  # fmt: skip
        return ifcopenshell.api.run(
            "context.add_context",
            project.model,
            context_type="Model",
            context_identifier=PROFILE,
            target_view="ELEVATION_VIEW",
            parent=parent,
        )


def set_profile(project, t, ring) -> None:
    """The type's elevation profile becomes this closed outline ((across, up), project units, its base
    at 0): its "Profile" representation, an upright curve every plant of the type maps."""
    m = project.model
    ring = np.round(np.asarray(ring, float)[:, :2], 4)
    n = len(ring)
    if n < 3:
        raise ValueError("A profile is an outline of three points or more")
    pts = [[float(x), 0.0, float(z)] for x, z in ring]
    curve = m.createIfcIndexedPolyCurve(m.createIfcCartesianPointList3D(pts),
                                        [m.createIfcLineIndex([*range(1, n + 1), 1])], False)  # fmt: skip
    item = m.createIfcGeometricCurveSet([curve])
    rep = next((rm.MappedRepresentation for rm in t.RepresentationMaps or []
                if rm.MappedRepresentation.RepresentationIdentifier == PROFILE), None)  # fmt: skip
    if rep is None:
        rep = m.createIfcShapeRepresentation(_profile_context(project), PROFILE, "GeometricCurveSet", [item])
        ifcopenshell.api.run("geometry.assign_representation", m, product=t, representation=rep)
        return
    old = list(rep.Items)
    rep.Items = [item]
    for it in old:
        ifcopenshell.util.element.remove_deep2(m, it)


def profile(t):
    """The type's own elevation profile as (n, 2) of (across, up), or None when it has none."""
    for rm in (t.RepresentationMaps or []) if t is not None else []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier != PROFILE:
            continue
        for item in rep.Items:
            for c in getattr(item, "Elements", None) or [item]:
                if c.is_a("IfcIndexedPolyCurve"):
                    pts = np.asarray(c.Points.CoordList, float)
                    return pts[:, [0, 2]] if len(pts) >= 3 and pts.shape[1] == 3 else None
    return None


def _stock_profile(kind: str, seed: int = 0) -> np.ndarray:
    """A plain outline for a plant with no model, by its type: one high and one wide, its base at 0."""
    a = np.linspace(0.0, 2.0 * math.pi, 28, endpoint=False)
    if kind == "Tree":
        # 0.105.55 (Fen 261224, of a section of hundreds of scanned trees: "many of them are those lollipop style"):
        # a tree with no model is a broad uneven crown on a trunk that widens to the ground, not a circle on a
        # stick. `seed` turns its lobes, so a row of them is not one shape repeated. One high and one wide.
        a = np.linspace(0.0, 2.0 * math.pi, 44, endpoint=False)
        ph = float(seed % 997) * 0.731
        r = 1.0 + 0.09 * np.sin(3 * a + ph) + 0.06 * np.sin(5 * a + 2.1 * ph) + 0.04 * np.sin(8 * a + 0.7 * ph)
        x = 0.5 * r * np.sin(a)
        z = 0.64 + 0.36 * r * -np.cos(a) * (1.0 - 0.12 * np.sin(a) ** 2)
        x *= 1.0 / float(np.ptp(x))  # (one wide, whichever way its lobes lean)
        z = 0.28 + (z - z.min()) * (1.0 - 0.28) / (z.max() - z.min())
        crown = np.column_stack([x, z])
        k = int(np.argmin(crown[:, 1]))
        crown = np.roll(crown, -k, axis=0)
        low = float(crown[0, 1])  # (the trunk meets the crown at its lowest point, never inside it)
        return np.vstack([[0.045, 0.0], [0.028, 0.12], [0.022, low], crown[1:], [-0.022, low], [-0.028, 0.12],
                          [-0.045, 0.0]])  # fmt: skip
    if kind == "Shrub":  # a low dome from the ground
        half = np.linspace(0.0, math.pi, 16)
        return np.column_stack([0.5 * np.cos(half), np.sin(half)])
    # a forb or a grass: a tuft
    xs = np.linspace(-0.5, 0.5, 9)
    return np.array([(x, 1.0 - 0.5 * abs(x) * 2 if k % 2 else 0.0) for k, x in enumerate(xs)])


def profile_for(t, kind: str, height: float, spread: float, seed: int = 0) -> np.ndarray:
    """The outline to draw a plant with in a section: its type's own profile scaled to the plant's height
    and spread now, or a plain one for its type (seed: which way a tree's stand-in is turned, so many are not
    one shape). (n, 2) of (across, up) in the plant's own units."""
    own = profile(t)
    if own is not None and np.ptp(own[:, 0]) > 0 and own[:, 1].max() > 0:
        ring = own.copy()
        ring[:, 0] *= float(spread) / float(np.ptp(own[:, 0]))
        ring[:, 1] *= float(height) / float(own[:, 1].max())
        return ring
    return _stock_profile(kind, seed) * (float(spread), float(height))


def footprint(t):
    """The type's plan outline (its FootPrint's first closed curve) as (n, 2), or None."""
    for rm in (t.RepresentationMaps or []) if t is not None else []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier != "FootPrint":
            continue
        for item in rep.Items:
            for c in getattr(item, "Elements", None) or [item]:
                if c.is_a("IfcIndexedPolyCurve"):
                    pts = np.asarray(c.Points.CoordList, float)[:, :2]
                    return pts if len(pts) >= 3 else None
    return None


def has_model(t) -> bool:
    return bool((cached_pset(t, PSET) or {}).get("HasComplexModel"))


# Botaniq's (Botanique's) asset names: bq_<Kind>_<Genus-species>_<variant>_<season>
_BQ_KINDS = {
    "tree": "Tree",
    "sapling": "Tree",
    "shrub": "Shrub",
    "bush": "Shrub",
    "flower": "Forb",
    "plant": "Forb",
    "grass": "Grass",
    "fern": "Forb",
    "groundcover": "Forb",
}  # fmt: skip (Fen 261202)


def name_from_model(object_name: str) -> tuple:
    """(botanical name, plant type) from a model's name (Fen 261130: a Botaniq tree added as a
    plant): "bq_Tree_Acer-pseudoplatanus_C_summer" → ("Acer pseudoplatanus", "Tree"); any other
    name as it is, a Tree."""
    import re

    name = re.sub(r"\.\d{3}$", "", object_name.strip())
    parts = name.split("_")
    if len(parts) >= 3 and parts[0].lower() == "bq":
        kind = _BQ_KINDS.get(parts[1].lower(), "Tree")
        return parts[2].replace("-", " ").strip().capitalize(), kind
    return name.replace("_", " ").strip() or "Plant", "Tree"


# ---------- textured Simple and Billboard models (0.18.6, Fen 261130) ----------
# One image per plant kind, four square cells side by side: the model seen square on to each of
# the Simple model's three planes, then from above (its plan disc). The Billboard is the first
# cell on one plane. Each cell shows the same square, ATLAS_CELLS wide: a side cell spans
# -L/2..L/2 along its plane and 0..L up; the top cell -L/2..L/2 both ways.
ATLAS_CELLS = 4


def atlas_extent(points) -> float:
    """L: the side of the square every cell shows (project units), from the model's points."""
    p = np.asarray(points, float)
    if not len(p):
        return 1.0
    return float(max(2.0 * np.max(np.hypot(p[:, 0], p[:, 1])), np.max(p[:, 2]), 1e-6)) * 1.02


def atlas_uv(points, tris, extent, planes=3) -> np.ndarray:
    """(n, 2) texture coordinates of a Simple model's vertices in its kind's image: a vertex on
    an upright plane in that plane's cell, one on the plan disc in the top cell."""
    p = np.asarray(points, float)
    t = np.asarray(tris, np.int64)
    cell = np.full(len(p), -1, int)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    n = np.cross(b - a, c - a)
    nn = np.linalg.norm(n, axis=1) + 1e-12
    flat = np.abs(n[:, 2]) / nn > 0.9
    ang = np.arctan2(-n[:, 0], n[:, 1])  # the plane's direction, from its normal
    k = np.mod(np.round(ang / (np.pi / planes)), planes).astype(int)
    tc = np.where(flat, planes, k)
    for j in range(3):
        unset = cell[t[:, j]] < 0
        cell[t[unset, j]] = tc[unset]
    cell[cell < 0] = 0
    L = float(extent)
    uv = np.zeros((len(p), 2))
    for kk in range(planes):
        m = cell == kk
        aa = np.pi * kk / planes
        u = p[m, 0] * np.cos(aa) + p[m, 1] * np.sin(aa)
        uv[m, 0] = (kk + 0.5 + u / L) / ATLAS_CELLS
        uv[m, 1] = p[m, 2] / L
    m = cell == planes
    uv[m, 0] = (planes + 0.5 + p[m, 0] / L) / ATLAS_CELLS
    uv[m, 1] = 0.5 + p[m, 1] / L
    return np.clip(uv, 0.0, 1.0)


def billboard_mesh(extent):
    """The Billboard: one upright plane (in X and Z, facing -Y), the first cell of the image.
    (points (4, 3), triangles (2, 3), texture coordinates (4, 2))."""
    h = float(extent) / 2.0
    pts = np.array([(-h, 0.0, 0.0), (h, 0.0, 0.0), (h, 0.0, 2 * h), (-h, 0.0, 2 * h)])
    uv = np.array([(0.0, 0.0), (1.0 / ATLAS_CELLS, 0.0), (1.0 / ATLAS_CELLS, 1.0), (0.0, 1.0)])
    return pts, np.array([(0, 1, 2), (0, 2, 3)], np.int64), uv


def set_texture(project, t, url: str | None) -> None:
    """The kind's Simple model (its IFC Body) textured with its image (url: relative to the IFC,
    standard IFC: IfcImageTexture on an IfcIndexedTriangleTextureMap); None takes it off."""
    m = project.model
    body = None
    for rm in t.RepresentationMaps or []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier == "Body":
            body = next((i for i in rep.Items if i.is_a("IfcTriangulatedFaceSet")), None)
    if body is None:
        return
    for tm in list(getattr(body, "HasTextures", None) or []):
        for tex in list(tm.Maps or []):
            for st in list(m.get_inverse(tex)):
                if st.is_a("IfcSurfaceStyleWithTextures"):
                    for ss in list(m.get_inverse(st)):
                        if ss.is_a("IfcSurfaceStyle"):
                            for sty in list(m.get_inverse(ss)):
                                ifcopenshell.util.element.remove_deep2(m, sty)
        ifcopenshell.util.element.remove_deep2(m, tm)
    if not url:
        return
    pts = np.asarray(body.Coordinates.CoordList, float)
    tris = np.asarray(body.CoordIndex, np.int64) - 1
    uv = atlas_uv(pts, tris, atlas_extent(pts))
    tex = m.createIfcImageTexture(True, True, None, None, None, url)
    tvl = m.createIfcTextureVertexList([tuple(map(float, q)) for q in np.round(uv, 5)])
    m.createIfcIndexedTriangleTextureMap([tex], body, tvl, (tris + 1).tolist())
    style = m.createIfcSurfaceStyle(t.Name, "BOTH", [m.createIfcSurfaceStyleWithTextures([tex])])
    m.createIfcStyledItem(body, [style], None)
    project._set_pset(t, PSET, {"Texture": url})


def texture_of(t) -> str:
    return str((cached_pset(t, PSET) or {}).get("Texture") or "")
