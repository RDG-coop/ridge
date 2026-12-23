"""Planting Areas (0.13, Fen 261123): grass, groundcover and mixes scattered over an area.

Two ways to say where (Fen's spec):

* **Outline**: a polygon (with holes), in or out, always on the finished grade; an **edge feather**
  (ft) fades it out over that distance inside its edge, for a gradient without painting.
* **Painted**: a fixed grid (its own, draped on the terrain; Fen: "agree with its own fixed grid
  draped") whose cells hold a weight 0–1, painted in Blender (weight paint) and kept in the IFC, so
  it survives every Refresh and two people's paint can merge cell by cell.

Three levels (Fen's spec): **Draft** (a 4-sided grass blade: a triangle base and a point at the top;
its height, random turn about Z and a random tilt off Z), **Simple** and **Complex** (a list of
plants, each with its share of the mix and a size variation; Simple is the complex model as three
crossed textured planes, as the trees). Density is plants per sq ft, with a minimum spacing so
nothing clumps; every plant turns at random about Z.

Only the area is stored (Fen: "only the area would store"): its outline or grid, its settings, its
plant list and a **seed**. Ridge Core chooses the plant locations from them (the same in both apps,
the same each time until something changes); Blender instances one mesh per plant on them with
Geometry Nodes; QGIS draws them as points; their counts go to the planting schedule. Plants keep
clear of hardscape and of tree canopies when asked. Status as events, as single plants.
"""

from __future__ import annotations

import base64
import json
import math

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from . import kinds, states
from .project import Chunk
from .pset_cache import cached_pset

KIND = "planting_area"
PSET = "Ridge_PlantingArea"
PREFIX = "P"
OBJECT_TYPE = "PLANTINGAREA"  # USERDEFINED: not VEGETATION, which is how single plants are found
OUTLINE, PAINTED = "outline", "painted"
MODES = ((OUTLINE, "Outline"), (PAINTED, "Painted"))
DRAFT, BILLBOARD, SIMPLE, COMPLEX = "draft", "billboard", "simple", "complex"
BILLBOARD_OUTLINE, SIMPLE_OUTLINE, BILLBOARD_360 = "billboard_outline", "simple_outline", "billboard_360"  # (0.21)
FEATHER_SIDES = (("inside", "Inward"), ("outside", "Outward"))
LEVELS = ((DRAFT, "Draft"), (BILLBOARD_OUTLINE, "Billboard outlined"), (BILLBOARD, "Billboard textured"),
          (BILLBOARD_360, "Billboard 360"),
          (SIMPLE_OUTLINE, "Simple outlined"), (SIMPLE, "Simple textured"), (COMPLEX, "Complex"))  # fmt: skip
MIX_SLOTS = 4  # plants in a mix shown in the panel
MAX_PLANTS = 250_000  # more is said, not drawn (a whole meadow of blades at 10 per sq ft)

DEFAULTS = {
    "Mode": OUTLINE,
    "Level": DRAFT,
    "Density": 2.0,  # plants per sq ft
    "MinSpacing": 0.0,  # ft between plants at least (0: half the average spacing)
    "SizeVariation": 20.0,  # ± %
    "EdgeFeather": 0.0,  # ft
    "EdgeFeatherSide": "inside",  # the feather fades inside the edge, or outside it (Fen 261130)
    "KeepClear": True,  # off hardscape and tree canopies
    "Seed": 1,
    "BladeHeight": 0.5,  # ft (Draft)
    "BladeBase": 0.0,  # ft across its base (Draft; 0: 12% of its height): slender or broad (Fen 261130)
    "BladeTilt": 15.0,  # degrees off Z, at most (Draft)
    "Mix": "[]",  # JSON [{"plant": its plant type's GlobalId, "share": %}] (Simple, Complex)
    "Grid": "",  # JSON (Painted): {"cell", "x0", "y0", "cols", "rows", "w": base64 uint8 0–255}
}


class PlantingAreaError(ValueError):
    """Plain words, shown on the item."""


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def all_elements(project) -> list:
    return [e for e in project.model.by_type("IfcGeographicElement")
            if (cached_pset(e, PSET) or {}).get("RidgeKind") == KIND]  # fmt: skip


def elements(project, sid=None) -> list:
    return [e for e in all_elements(project) if sid is None or states.visible(project, e, sid)]


def tag_of(el) -> str:
    return str((cached_pset(el, PSET) or {}).get("Id") or "")


def next_tag(project) -> str:
    used = {tag_of(e) for e in all_elements(project)}
    n = 1
    while f"{PREFIX}{n}" in used:
        n += 1
    return f"{PREFIX}{n}"


def params(el) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cached_pset(el, PSET) or {}).items() if k != "id"})
    return out


def mix(el) -> list[dict]:
    try:
        return [dict(m) for m in json.loads(params(el)["Mix"] or "[]")]
    except ValueError:
        return []


# ---------- the outline ----------


def _write_outline(project, el, poly):
    m = project.model
    rings = [poly.exterior, *poly.interiors]
    curves = []
    for ring in rings:
        c = np.asarray(ring.coords, float)[:-1, :2]
        pl = m.createIfcCartesianPointList2D(np.round(c, 4).tolist())
        idx = list(range(1, len(c) + 1)) + [1]
        curves.append(m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(idx)], False))
    rep = m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint", "GeometricCurveSet",
                                         [m.createIfcGeometricCurveSet(curves)])  # fmt: skip
    old = el.Representation
    el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])
    if old is not None:
        for r in old.Representations:
            ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
        m.remove(old)


def outline(el):
    """The area's outline (shapely Polygon, local), holes and all."""
    rep = next((r for r in states.representations(el) if r.RepresentationIdentifier == "FootPrint"), None)
    if rep is None:
        return shapely.Polygon()
    rings = []
    for item in rep.Items:
        for curve in item.Elements:
            rings.append(np.asarray(curve.Points.CoordList, float)[:, :2])
    if not rings:
        return shapely.Polygon()
    return shapely.make_valid(shapely.Polygon(rings[0], rings[1:]))


def add(project, poly, name="", mode=OUTLINE, sid=states.BASE, **settings):
    """A new Planting Area over poly (shapely Polygon, local). Painted: its grid covers poly's
    bounds (cells of `cell` ft, 2 by default), the cells inside it fully on to start."""
    if poly is None or poly.is_empty or poly.area <= 0:
        raise PlantingAreaError("A Planting Area needs an outline with some area")
    poly = shapely.make_valid(shapely.force_2d(poly))
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    el = project.new_element("IfcGeographicElement", name or "Planting area", Chunk.PLANTING,
                             object_type=OBJECT_TYPE)  # fmt: skip
    _write_outline(project, el, poly)
    values = dict(DEFAULTS, Mode=mode, **settings)
    if mode == PAINTED and not values.get("Grid"):
        values["Grid"] = json.dumps(grid_from_outline(project, poly, float(settings.get("cell", 2.0))))
    values.pop("cell", None)
    project.set_pset(el, PSET, {"RidgeKind": KIND, **values, "Id": next_tag(project)})
    states.mark_added_in_state(project, el, sid)
    return el


CARRIED = ("Ridge_SoilCarbon",)  # other property sets of an area that its copy in an iteration takes with it


def edit(project, el, sid=states.BASE, poly=None, **values):
    """Change it in sid (in an iteration: a copy with the same id). Returns the element now holding
    the change."""
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        if poly is not None:
            if not states.is_base(project, sid):
                states.make_standard(project, el)
            _write_outline(project, el, shapely.make_valid(poly))
            if not states.is_base(project, sid):
                states.make_nonstandard(project, el)
        if values:
            project.set_pset(el, PSET, values)
        return el
    prm = params(el)
    states.set_override(project, el, sid, vis=False)
    settings = {k: prm[k] for k in DEFAULTS}
    settings.update(values)
    copy = add(project, poly if poly is not None else outline(el), el.Name, settings.pop("Mode"), sid, **settings)
    project.set_pset(copy, PSET, {"Id": tag_of(el)})
    for name in CARRIED:  # (0.105.27: what else is said of it goes with it: its land cover was lost in the copy)
        more = {k: v for k, v in (cached_pset(el, name) or {}).items() if k != "id" and v not in (None, "")}
        if more:
            project.set_pset(copy, name, more)
    return copy


def remove(project, el, sid=states.BASE):
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        ifcopenshell.api.run("root.remove_product", project.model, product=el)
    else:
        states.set_override(project, el, sid, vis=False)


# ---------- the painted grid ----------


def new_grid(project, poly, cell_ft=2.0) -> dict:
    ft = _ft(project)
    cell = cell_ft * ft
    x0, y0, x1, y1 = poly.bounds
    cols, rows = max(int(math.ceil((x1 - x0) / cell)) + 1, 2), max(int(math.ceil((y1 - y0) / cell)) + 1, 2)
    return {"cell": cell, "x0": x0, "y0": y0, "cols": cols, "rows": rows,
            "w": base64.b64encode(np.zeros(cols * rows, np.uint8).tobytes()).decode()}  # fmt: skip


def grid_from_outline(project, poly, cell_ft=2.0) -> dict:
    """A new painted grid over poly, its cells inside poly fully on (1), the rest off."""
    g = new_grid(project, poly, cell_ft)
    xs = g["x0"] + np.arange(g["cols"]) * g["cell"]
    ys = g["y0"] + np.arange(g["rows"]) * g["cell"]
    gx, gy = np.meshgrid(xs, ys)
    on = shapely.contains_xy(poly.buffer(g["cell"] * 0.5), gx.ravel(), gy.ravel())
    g["w"] = base64.b64encode((on * 255).astype(np.uint8).tobytes()).decode()
    return g


def grid(el) -> dict | None:
    """The painted grid: {"cell", "x0", "y0", "cols", "rows", "weights" (rows, cols) 0–1}."""
    raw = params(el).get("Grid") or ""
    if not raw:
        return None
    g = json.loads(raw)
    w = np.frombuffer(base64.b64decode(g["w"]), np.uint8).astype(float) / 255.0
    g["weights"] = w.reshape(g["rows"], g["cols"])
    return g


def grid_points(el) -> np.ndarray:
    """The grid's points (rows × cols, 2) local: where its vertices are (row 0 at y0)."""
    g = grid(el)
    xs = g["x0"] + np.arange(g["cols"]) * g["cell"]
    ys = g["y0"] + np.arange(g["rows"]) * g["cell"]
    gx, gy = np.meshgrid(xs, ys)
    return np.column_stack([gx.ravel(), gy.ravel()])


def set_weights(project, el, weights, sid=states.BASE):
    """The painted weights (rows × cols, 0–1), stored to 1/255 (from Blender's weight paint)."""
    g = grid(el)
    w = np.clip(np.asarray(weights, float).reshape(g["rows"], g["cols"]), 0, 1)
    g["w"] = base64.b64encode(np.round(w * 255).astype(np.uint8).tobytes()).decode()
    g.pop("weights")
    return edit(project, el, sid, Grid=json.dumps(g))


def _grid_weight(g, xy):
    """Bilinear weight at points xy (n, 2); 0 off the grid."""
    fx = (xy[:, 0] - g["x0"]) / g["cell"]
    fy = (xy[:, 1] - g["y0"]) / g["cell"]
    c0, r0 = np.floor(fx).astype(int), np.floor(fy).astype(int)
    ok = (c0 >= 0) & (r0 >= 0) & (c0 < g["cols"] - 1) & (r0 < g["rows"] - 1)
    out = np.zeros(len(xy))
    if not ok.any():
        return out
    c0, r0, tx, ty = c0[ok], r0[ok], fx[ok] - c0[ok], fy[ok] - r0[ok]
    w = g["weights"]
    out[ok] = (w[r0, c0] * (1 - tx) * (1 - ty) + w[r0, c0 + 1] * tx * (1 - ty) + w[r0 + 1, c0] * (1 - tx) * ty
               + w[r0 + 1, c0 + 1] * tx * ty)  # fmt: skip
    return out


# ---------- the plants ----------


class Scatter:
    """The plants of one area: xy (n, 2) and z (n,) local, which plant of the mix each is (kind;
    -1 a Draft blade), its scale, turn about Z and tilt (radians)."""

    def __init__(self, xy, z, kind, scale, turn, tilt, names, capped=0):
        self.xy, self.z, self.kind, self.scale, self.turn, self.tilt = xy, z, kind, scale, turn, tilt
        self.names = names  # the mix's plant kinds, in order (kind indexes them)
        self.capped = capped  # how many more there would have been past MAX_PLANTS

    def __len__(self):
        return len(self.xy)

    def counts(self) -> dict:
        """{plant kind: how many} (the schedule's numbers); Draft blades as "Draft blades"."""
        out = {}
        for k, n in zip(*np.unique(self.kind, return_counts=True)):
            out[self.names[k] if k >= 0 else "Draft blades"] = int(n)
        return out


def keep_clear(project, sid, grade=None):
    """What plants stay off (local): every hardscape's outline and every tree's canopy."""
    from . import hardscape, plants

    parts = [g for _el, g in hardscape.footprints(project, sid, grade)]
    for el in plants.plants(project):
        if not states.visible(project, el, sid):
            continue
        t = ifcopenshell.util.element.get_type(el)
        if t is None or plants.plant_type(t) != "Tree":
            continue
        spread = float((cached_pset(t, "Ridge_PlantType") or {}).get("MatureSpread") or 0)
        if spread > 0:
            x, y, _z = states.position(project, el, sid)
            parts.append(shapely.Point(x, y).buffer(spread / 2.0, quad_segs=6))
    return shapely.union_all(parts) if parts else None


def scatter(project, el, sid, grade=None, clear=None, with_z=True) -> Scatter:
    """The plants of el in sid: a jittered grid at the density (so they keep a minimum spacing,
    never clumping), each kept with the area's weight there (an outline: 1 inside, fading over the
    edge feather; painted: its cells' weights), then given a plant of the mix by its share, a size
    and a turn, all from the seed: the same every time until something changes."""
    prm = params(el)
    ft = _ft(project)
    poly = outline(el)
    if poly.is_empty:
        raise PlantingAreaError("It has no outline")
    density = max(float(prm["Density"] or 0.0), 0.0) / (ft * ft)  # per project unit²
    if density <= 0:
        return Scatter(np.zeros((0, 2)), np.zeros(0), np.zeros(0, int), np.zeros(0), np.zeros(0), np.zeros(0), [])
    spacing = 1.0 / math.sqrt(density)
    rng = np.random.default_rng(int(prm["Seed"] or 0))
    feather = float(prm["EdgeFeather"] or 0.0) * ft if prm["Mode"] != PAINTED else 0.0
    outward = feather > 0 and prm.get("EdgeFeatherSide") == "outside"
    reach = poly.buffer(feather) if outward else poly  # (outward: the plants thin out past the edge)
    x0, y0, x1, y1 = reach.bounds
    nx, ny = int(math.ceil((x1 - x0) / spacing)) + 1, int(math.ceil((y1 - y0) / spacing)) + 1
    capped = 0
    if nx * ny > MAX_PLANTS * 4:
        raise PlantingAreaError(f"{nx * ny:,} plants is too many to place: lower the density or split the area")
    gx, gy = np.meshgrid(x0 + np.arange(nx) * spacing, y0 + np.arange(ny) * spacing)
    # each plant moves at most j of the spacing off its grid point, so two are never closer than
    # (1 - 2j) × spacing: the minimum spacing (half the average when not given)
    min_sp = float(prm.get("MinSpacing") or 0.0) * ft or spacing / 2
    j = float(np.clip((1.0 - min_sp / spacing) / 2.0, 0.0, 0.4))
    xy = np.column_stack([gx.ravel(), gy.ravel()]) + rng.uniform(-j, j, (nx * ny, 2)) * spacing
    keep_draw = rng.uniform(0.0, 1.0, len(xy))  # (drawn for every grid point, so a change elsewhere
    pick = rng.uniform(0.0, 1.0, len(xy))  # never moves the plants that stay)
    size = rng.uniform(-1.0, 1.0, len(xy))
    turn = rng.uniform(0.0, 2 * math.pi, len(xy))
    tilt = rng.uniform(0.0, 1.0, len(xy))
    inside = shapely.contains_xy(reach, xy[:, 0], xy[:, 1])
    if prm["Mode"] == PAINTED and prm.get("Grid"):
        w = _grid_weight(grid(el), xy)
    else:
        w = np.ones(len(xy))
        if feather > 0:
            d = shapely.distance(poly.boundary, shapely.points(xy))
            if outward:  # all inside the edge, fading to none at the feather's distance outside it
                w = np.where(shapely.contains_xy(poly, xy[:, 0], xy[:, 1]), 1.0, np.clip(1.0 - d / feather, 0.0, 1.0))
            else:
                w = np.clip(d / feather, 0.0, 1.0)
    ok = inside & (keep_draw < w)
    if prm["KeepClear"]:
        clear = keep_clear(project, sid, grade) if clear is None else clear
        if clear is not None and not clear.is_empty:
            shapely.prepare(clear)
            ok &= ~shapely.contains_xy(clear, xy[:, 0], xy[:, 1])
    idx = np.nonzero(ok)[0]
    if len(idx) > MAX_PLANTS:
        capped = len(idx) - MAX_PLANTS
        idx = idx[:MAX_PLANTS]
    xy = xy[idx]
    if not with_z:  # (counting only)
        z = np.zeros(len(xy))
    else:
        if grade is None:
            from .sampling import GradeSampler

            grade = GradeSampler(project, sid)
        z = np.asarray(grade.sample(xy), float) if len(xy) else np.zeros(0)
    var = max(float(prm["SizeVariation"] or 0.0), 0.0) / 100.0
    scale = 1.0 + size[idx] * var
    tilt_max = math.radians(float(prm["BladeTilt"] or 0.0)) if prm["Level"] == DRAFT else 0.0
    if prm["Level"] == DRAFT:
        kind, names = np.full(len(idx), -1, int), []
    else:
        mx = [m for m in mix(el) if m.get("plant") and float(m.get("share") or 0) > 0]
        if not mx:
            raise PlantingAreaError("Give it at least one plant (its mix), or use Draft")
        shares = np.array([float(m["share"]) for m in mx])
        edges = np.cumsum(shares / shares.sum())
        kind = np.minimum(np.searchsorted(edges, pick[idx], side="right"), len(mx) - 1)
        names = [str(m["plant"]) for m in mx]
    fin = np.isfinite(z)
    return Scatter(xy[fin], z[fin], kind[fin], scale[fin], turn[idx][fin], (tilt[idx] * tilt_max)[fin], names,
                   capped)  # fmt: skip


def blade_mesh(height=0.5, width=None):
    """The Draft blade (Fen's spec): a triangle base and one point at the top, 4 faces; its base on
    0. (points (4, 3), triangles (4, 3)), height in the caller's units."""
    w = width or height * 0.12
    r = w / math.sqrt(3)
    base = [(r * math.cos(a), r * math.sin(a), 0.0) for a in (0, 2 * math.pi / 3, 4 * math.pi / 3)]
    pts = np.array([*base, (0.0, 0.0, height)], float)
    tris = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]], np.int64)
    return pts, tris


def plant_name(project, guid) -> str:
    """A plant type's name for people (its botanical name, else its name), by its GlobalId."""
    try:
        t = project.model.by_guid(guid)
    except RuntimeError:
        return "(a plant no longer in the project)"
    veg = cached_pset(t, "Pset_VegetationCommon") or {}
    return str(veg.get("BotanicalName") or t.Name or "Plant")


def summary(project, el, sid, grade=None) -> str:
    try:
        s = scatter(project, el, sid, grade)
    except PlantingAreaError as e:
        return f"Problem: {e}"
    area = outline(el).area / _ft(project) ** 2
    c = s.counts()
    parts = [f"{area:,.0f} sq ft", f"{len(s):,} {'blades' if 'Draft blades' in c else 'plants'}"]
    if c and "Draft blades" not in c:
        parts.append(
            ", ".join(f"{n:,} {plant_name(project, k)}" for k, n in sorted(c.items(), key=lambda kv: -kv[1])[:4])
        )
    if s.capped:
        parts.append(f"{s.capped:,} more past the {MAX_PLANTS:,} drawn")
    return " · ".join(parts)


def schedule_counts(project, sid, pid=None) -> dict:
    """{plant type GlobalId: how many} over every Planting Area shown in sid and not gone in phase
    pid (Draft areas aren't counted: their blades stand for grass, not plants on the schedule)."""
    from collections import Counter

    from . import plants

    total = Counter()
    clear = None
    for el in elements(project, sid):
        if params(el)["Level"] == DRAFT or not mix(el):
            continue
        if pid is not None and status_in(project, el, pid) == plants.GONE:
            continue
        try:
            if clear is None and params(el)["KeepClear"]:
                clear = keep_clear(project, sid)
            total.update(scatter(project, el, sid, clear=clear, with_z=False).counts())
        except PlantingAreaError:
            continue
    return dict(total)


# ---------- status (as single plants': events per phase) ----------


def status_in(project, el, pid) -> str:
    from . import plants

    return plants.status_in(project, el, pid, pset=PSET)


def set_status(project, els, pid, status) -> int:
    from . import plants

    return plants.set_status(project, els, pid, status, pset=PSET)


@kinds.register
class PlantingAreaKind(kinds.ElementKind):
    key = KIND
    label = "Planting Area"
    ifc_class = "IfcGeographicElement"
    pset = PSET
