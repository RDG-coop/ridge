"""Terrain surfaces as IfcGeographicElement.TERRAIN with TIN geometry.

TIN flags (IFC 4.3, IfcTriangulatedIrregularNetwork.Flags), one per triangle:
  -2 void (excluded, no fallback), -1 hole (excluded, falls back to another
  surface), 0 normal, 1..7 breakline bitmask on edges 1-3.

Existing surfaces carry Status EXISTING; proposed patches carry Status NEW and
mark unchanged triangles as holes so they fall back to existing terrain.
There is no standard Status property for IfcGeographicElement in IFC 4.3,
so status lives in the Ridge_Terrain property set.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np

from .project import Chunk, RidgeProject
from .pset_cache import cached_pset

VOID, HOLE, NORMAL = -2, -1, 0


@dataclass
class Tin:
    """A triangulated surface: points (local), CCW triangles, per-triangle flags."""

    points: np.ndarray  # (n, 3) float64, local project coordinates
    triangles: np.ndarray  # (m, 3) int, zero-based, CCW from above
    flags: np.ndarray  # (m,) int

    def __post_init__(self):
        self.points = np.asarray(self.points, dtype=float)
        self.triangles = np.asarray(self.triangles, dtype=np.int64)
        if self.flags is None:
            self.flags = np.zeros(len(self.triangles), dtype=np.int64)
        self.flags = np.asarray(self.flags, dtype=np.int64)

    @property
    def visible(self) -> np.ndarray:
        """Mask of triangles that are not holes or voids."""
        return self.flags >= 0


def _ccw(points, tris):
    """Reorder triangles so they are counterclockwise viewed from above."""
    a, b, c = (points[tris[:, i], :2] for i in range(3))
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    tris = tris.copy()
    flip = cross < 0
    tris[flip] = tris[flip][:, [0, 2, 1]]
    return tris


def dem_to_tin(z: np.ndarray, geotransform, project: RidgeProject, nodata=None) -> Tin:
    """Full-resolution TIN from a DEM grid. No downsampling.

    geotransform follows GDAL: (x0, dx, 0, y0, 0, dy), in the project CRS.
    Vertices sit at cell centers. Cells touching nodata are skipped.
    """
    z = np.asarray(z, dtype=float)
    rows, cols = z.shape
    x0, dx, _, y0, _, dy = geotransform
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    e = x0 + (jj + 0.5) * dx
    n = y0 + (ii + 0.5) * dy
    valid = np.isfinite(z) if nodata is None else (np.isfinite(z) & (z != nodata))

    oh = project.origin[2]
    lx, ly = project.to_local_xy(e, n)  # (the map scale applied: 0.11.1)
    pts = np.column_stack([lx.ravel(), ly.ravel(), (z - oh).ravel()])
    idx = np.arange(rows * cols).reshape(rows, cols)

    a, b = idx[:-1, :-1], idx[:-1, 1:]
    c, d = idx[1:, :-1], idx[1:, 1:]
    ok = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    t1 = np.column_stack([a[ok], c[ok], b[ok]])
    t2 = np.column_stack([b[ok], c[ok], d[ok]])
    tris = np.vstack([t1, t2])

    # drop unused (nodata) vertices and reindex
    used = np.unique(tris)
    remap = -np.ones(len(pts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    pts, tris = pts[used], remap[tris]
    return Tin(pts, _ccw(pts, tris), None)


def proposed_pad(existing: Tin, pad_polygon_local, pad_z: float, slope: float = 3.0, tolerance: float = 1e-3) -> Tin:
    """A simple proposed pad for Phase 1 testing (not the grading engine).

    Inside the polygon the surface is flat at pad_z. Outside it daylights to
    existing grade at `slope` horizontal : 1 vertical. The patch covers the
    pad's zone of influence; triangles that match existing grade are flagged
    as holes so they fall back to the existing surface.
    """
    import shapely

    poly = shapely.geometry.shape(pad_polygon_local) if isinstance(pad_polygon_local, dict) else pad_polygon_local
    xy = existing.points[:, :2]
    z_exist = existing.points[:, 2]
    dist = shapely.distance(poly, shapely.points(xy))
    reach = dist / slope
    z_prop = pad_z + np.clip(z_exist - pad_z, -reach, reach)

    changed_v = np.abs(z_prop - z_exist) > tolerance
    # zone of influence: triangles with any changed vertex, plus one ring of
    # unchanged neighbours flagged as holes to demonstrate fallback
    tri_changed = changed_v[existing.triangles].any(axis=1)
    touch = np.zeros(len(xy), dtype=bool)
    touch[existing.triangles[tri_changed].ravel()] = True
    in_zone = touch[existing.triangles].any(axis=1)

    tris = existing.triangles[in_zone]
    flags = np.where(tri_changed[in_zone], NORMAL, HOLE)
    used = np.unique(tris)
    remap = -np.ones(len(xy), dtype=np.int64)
    remap[used] = np.arange(len(used))
    pts = np.column_stack([xy[used], z_prop[used]])
    return Tin(pts, remap[tris], flags)


def write_surface(
    project: RidgeProject, tin: Tin, name: str, status: str, survey_date: str | None = None, source: str | None = None
):
    """Write a TIN as an IfcGeographicElement.TERRAIN in the Terrain chunk."""
    m = project.model
    element = ifcopenshell.api.run(
        "root.create_entity", m, ifc_class="IfcGeographicElement", predefined_type="TERRAIN", name=name
    )
    ifcopenshell.api.run("spatial.assign_container", m, products=[element], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=element)

    coords = m.createIfcCartesianPointList3D(np.round(tin.points, COORD_DECIMALS).tolist())
    item = m.createIfcTriangulatedIrregularNetwork(
        coords, None, False, (tin.triangles + 1).tolist(), None, tin.flags.tolist()
    )
    rep = m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [item])
    ifcopenshell.api.run("geometry.assign_representation", m, product=element, representation=rep)

    props = {"Status": status, "RidgeKind": "TerrainSurface"}
    if survey_date:
        props["SurveyDate"] = survey_date
    if source:
        props["Source"] = source
    project._set_pset(element, "Ridge_Terrain", props)
    project.assign_chunk(element, Chunk.TERRAIN)
    return element


_READ: dict = {}  # {(IFC file, TIN item id): (points, triangles, flags), read-only}; see read_surface
_READ_BYTES = 0
READ_LIMIT = 400 * 2**20  # the most kept (a large project's tiles are well under; a long test run's aren't)


def read_surface(element) -> Tin:
    """Read the TIN back from a terrain element. Each TIN is read from the file once (Fen 261202: a
    phase switch read the same tiles five times over); the arrays are shared and read-only, so a
    caller that changes heights makes its own copy. Changing a TIN in place: call forget_surfaces.
    (A project's model is forgotten when it's replaced or let go: RidgeProject.model.)"""
    from .states import representations

    for rep in representations(element):
        for item in rep.Items:
            if item.is_a("IfcTriangulatedIrregularNetwork"):
                key = (hash(item.file), item.id())
                got = _READ.get(key)
                if got is None:
                    global _READ_BYTES
                    if _READ_BYTES > READ_LIMIT:  # (old tiles of a long session, other files: let go)
                        _READ.clear()
                        _READ_BYTES = 0
                    pts = np.array(item.Coordinates.CoordList, dtype=float)
                    tris = np.array(item.CoordIndex, dtype=np.int64) - 1
                    flags = np.array(item.Flags, dtype=np.int64)
                    for a in (pts, tris, flags):
                        a.flags.writeable = False
                    got = _READ[key] = (pts, tris, flags)
                    _READ_BYTES += pts.nbytes + tris.nbytes + flags.nbytes
                return Tin(*got)
    raise ValueError(f"{element} has no TIN representation")


def forget_surfaces(model=None) -> None:
    """TINs read before are read again (one changed in place, or the model let go)."""
    global _READ_BYTES
    if model is None:
        _READ.clear()
        _READ_BYTES = 0
        return
    h = hash(model)
    for k in [k for k in _READ if k[0] == h]:
        del _READ[k]


def surfaces(project: RidgeProject, status: str | None = None):
    """Terrain elements, optionally only those with this status (EXISTING / NEW)."""
    out = []
    for el in project.model.by_type("IfcGeographicElement"):
        if el.PredefinedType != "TERRAIN":
            continue
        pset = cached_pset(el, "Ridge_Terrain") or {}
        if status is None or pset.get("Status") == status:
            out.append(el)
    return out


# ---------------------------------------------------------------------------
# Tiles. The existing survey is cut once into a fixed grid of tiles, keyed
# (i, j) = floor(x / size), floor(y / size) in local coordinates. Each DEM
# quad belongs to the tile containing its centre, so tile edges follow lidar
# grid lines and neighbouring tiles share identical edge vertices (watertight).
# Proposed terrain is a complete replacement tile for every tile the grading
# touches. Existing tiles are never rewritten.
# ---------------------------------------------------------------------------


def dem_to_tiles(z, geotransform, project: RidgeProject, tile_size: float, nodata=None) -> dict:
    """Full-resolution TIN tiles from a DEM. Returns {(i, j): Tin}."""
    z = np.asarray(z, dtype=float)
    rows, cols = z.shape
    x0, dx, _, y0, _, dy = geotransform
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    oh = project.origin[2]
    x, y = project.to_local_xy(x0 + (jj + 0.5) * dx, y0 + (ii + 0.5) * dy)  # (map scale: 0.11.1)
    valid = np.isfinite(z) if nodata is None else (np.isfinite(z) & (z != nodata))
    pts = np.column_stack([x.ravel(), y.ravel(), (z - oh).ravel()])
    idx = np.arange(rows * cols).reshape(rows, cols)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    ok = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    cx = (x[:-1, :-1] + x[1:, 1:]) / 2
    cy = (y[:-1, :-1] + y[1:, 1:]) / 2
    ti = np.floor(cx / tile_size).astype(np.int64)[ok]
    tj = np.floor(cy / tile_size).astype(np.int64)[ok]
    quads = np.column_stack([a[ok], b[ok], c[ok], d[ok]])
    keys = np.column_stack([ti, tj])
    tiles = {}
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.ravel()
    order = np.argsort(inverse, kind="stable")
    bounds = np.searchsorted(inverse[order], np.arange(len(uniq) + 1))
    for k, key in enumerate(uniq):
        q = quads[order[bounds[k] : bounds[k + 1]]]
        tris = np.vstack([q[:, [0, 2, 1]], q[:, [1, 2, 3]]])
        used = np.unique(tris)
        remap = np.empty(used.max() + 1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        tp = pts[used]
        tiles[(int(key[0]), int(key[1]))] = Tin(tp, _ccw(tp, remap[tris]), None)
    return tiles


def pad_tiles(existing: dict, pad_polygon_local, pad_z: float, slope: float = 3.0, tolerance: float = 1e-3) -> dict:
    """Phase 1 stand-in for grading: a flat pad daylighting at slope:1.
    Returns complete replacement tiles {(i, j): Tin} for every touched tile."""
    import shapely

    poly = pad_polygon_local
    out = {}
    for key, tin in existing.items():
        xy, z0 = tin.points[:, :2], tin.points[:, 2]
        reach = shapely.distance(poly, shapely.points(xy)) / slope
        z1 = pad_z + np.clip(z0 - pad_z, -reach, reach)
        if (np.abs(z1 - z0) > tolerance).any():
            out[key] = Tin(np.column_stack([xy, z1]), tin.triangles.copy(), None)
    return out


def write_tile(
    project: RidgeProject,
    key,
    tin: Tin,
    status: str,
    tile_size: float,
    survey: str = "",
    survey_date: str | None = None,
    state_id: str | None = None,
):
    """Write one terrain tile (existing or proposed; optionally state-only)."""
    if status == "EXISTING":
        project.forget("existing_tiles")  # new existing terrain: drop the tile index cache
    name = f"{'Existing' if status == 'EXISTING' else 'Proposed'} grade {key[0]},{key[1]}"
    el = write_surface(project, tin, name, status, survey_date=survey_date, source=survey)
    project._set_pset(el, "Ridge_Terrain", {"TileI": int(key[0]), "TileJ": int(key[1]), "TileSize": float(tile_size)})
    if state_id:
        from .states import mark_added_in_state

        mark_added_in_state(project, el, state_id)
    return el


def tile_key(element):
    """(i, j) of a tile element, or None if untiled."""
    p = cached_pset(element, "Ridge_Terrain") or {}
    if "TileI" not in p:
        return None
    return (int(p["TileI"]), int(p["TileJ"]))


def tile_size(project) -> float | None:
    """The project's terrain tile size, if tiled."""
    p = cached_pset(project.ifc_project, "Ridge_Project") or {}
    return p.get("TileSize")


_VIEWING: dict | None = None


@contextlib.contextmanager
def viewing():
    """While a view is drawn (nothing in the model changes), each state's terrain is resolved once
    (Fen 261202: a phase switch resolved the same views five times over). Nested: the outer one."""
    global _VIEWING
    outer = _VIEWING
    _VIEWING = {} if outer is None else outer
    try:
        yield
    finally:
        _VIEWING = outer


def terrain_view(project: RidgeProject, sid: str = "base", status: str = "FINISHED") -> dict:
    """Resolve the terrain shown in state sid (see _terrain_view); remembered while viewing()."""
    if _VIEWING is None:
        return _terrain_view(project, sid, status)
    key = (hash(project.model), sid, status)
    if key not in _VIEWING:
        _VIEWING[key] = _terrain_view(project, sid, status)
    return dict(_VIEWING[key])


def _terrain_view(project: RidgeProject, sid: str = "base", status: str = "FINISHED") -> dict:
    """Resolve the terrain shown in state sid: {(i, j): element}.

    "FINISHED" (default): for each tile, sid's own tile if any, else the nearest earlier
    phase in its start chain that changed it (as that phase's Base left it), else the
    survey tile. "EXISTING": the phase's starting terrain (the same without sid's phase)."""
    from . import phases
    from .states import visible

    pid = phases.phase_of_state(project, sid)
    chain = phases.start_chain(project, pid)
    if status == "EXISTING":
        chain = chain[1:]
    view, rank = {}, {}
    survey = []
    for el in surfaces(project):
        key = tile_key(el)
        if key is None:
            continue
        st = (cached_pset(el, "Ridge_Terrain") or {}).get("Status")
        if st == "NEW":
            pe = phases.phase_of(project, el) or "proposed"
            if pe not in chain or not visible(project, el, sid):
                continue
            r = chain.index(pe)
            if key not in rank or r < rank[key]:
                view[key], rank[key] = el, r
        elif st == "EXISTING" or st is None:
            survey.append((key, el))
    for key, el in survey:
        if key not in view and visible(project, el, sid):
            view[key] = el
    return view


def same(a, b) -> bool:
    """Whether two tiles are the same element. (Not `is`: IfcOpenShell gives a new Python object
    each time an element is read, so `a is b` was never true and every tile looked changed: Fen
    261201, Contours Overlay drawn over the very terrain shown, and New Contours too wide.)"""
    if a is None or b is None:
        return False
    if a is b:
        return True
    try:
        return a.id() == b.id()
    except AttributeError:  # (not IFC elements)
        return False


def status_of(element) -> str:
    """A terrain element's status: "EXISTING" or "NEW"."""
    return (cached_pset(element, "Ridge_Terrain") or {}).get("Status", "EXISTING")


def merged_tins(tins: dict, values: dict | None = None):
    """Weld TINs {key: Tin} into one mesh: (points local, triangles 0-based[, values]).

    Neighboring tiles share identical grid points along their edges; welding
    them makes one connected surface. values maps key -> one number per point."""
    pts, tris, vals, n = [], [], [], 0
    for key in sorted(tins):
        t = tins[key]
        pts.append(t.points)
        tris.append(t.triangles + n)
        if values is not None:
            v = values.get(key)
            if v is None or len(v) != len(t.points):  # (never silently wrong: a mismatch is logged, shown as 0)
                if v is not None:
                    from . import log

                    log.caught(ValueError(f"tile {key}: {len(v)} values for {len(t.points)} points"), "merged_tins")
                v = np.zeros(len(t.points))
            vals.append(v)
        n += len(t.points)
    if not pts:
        empty = (np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
        return empty + ((np.zeros(0),) if values is not None else ())
    p = np.vstack(pts)
    t = np.vstack(tris)
    _, first, inverse = np.unique(np.round(p[:, :2], 6), axis=0, return_index=True, return_inverse=True)
    t = inverse.ravel()[t]
    # a triangle whose corners welded into one point is left out (0.9.0: Blender crashed on one)
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if values is None:
        return p[first], t
    return p[first], t, np.concatenate(vals)[first]


def merged_view(view: dict, values: dict | None = None):
    """Weld the tiles (elements) of a view into one mesh; see merged_tins."""
    return merged_tins({k: read_surface(e) for k, e in view.items()}, values)


COORD_DECIMALS = 3  # coordinates are stored to 0.001 project units (see project.round_coordinates)


ON = 1e-9  # a corner counted as on a contour's level (just above it)
ON_FLAT = 1e-3  # project units: a corner of flat ground at a level, counted as this far above it
FLAT_AREA = 1.0  # project units²: flat ground at a level is at least this big in plan
FLAT_WIDTH = 0.5  # project units: and at least this wide (twice its area over its outline)


def _flat_at_level(z, xy, t, interval, snap) -> np.ndarray:
    """(points,) bool: the points of flat ground at a contour level (0.70.0): the corners of the triangles lying
    within snap of one level, where together they make ground at least FLAT_AREA big and FLAT_WIDTH wide. The thin
    strings of triangles at a surveyed contour's bends, or a slope's points just off its level, are not flat ground,
    and their contours are traced exactly."""
    import shapely

    out = np.zeros(len(z), bool)
    if not len(t):
        return out
    lev = np.round(z / interval)
    near = np.abs(z - lev * interval) < snap
    lt = lev[t]
    cand = np.flatnonzero(near[t].all(axis=1) & (lt[:, 0] == lt[:, 1]) & (lt[:, 1] == lt[:, 2]))
    if not len(cand):
        return out
    for level in np.unique(lt[cand, 0]):
        these = cand[lt[cand, 0] == level]
        ring = xy[t[these]]
        polys = shapely.polygons(np.concatenate([ring, ring[:, :1]], axis=1))
        merged = shapely.union_all(polys, grid_size=1e-6)
        keep = [g for g in shapely.get_parts(merged)
                if g.area >= FLAT_AREA and 2.0 * g.area / max(g.length, 1e-12) >= FLAT_WIDTH]  # fmt: skip
        if not keep:
            continue
        c = ring.mean(axis=1)
        inside = shapely.intersects_xy(shapely.union_all(keep).buffer(1e-6), c[:, 0], c[:, 1])
        out[t[these[inside]].ravel()] = True
    return out


def contour_segments(points, triangles, interval: float, offset: float = 0.0, snap: float | None = None):
    """Contour lines of a TIN as straight segments, fully vectorised.

    Returns (segments (n, 2, 3), levels (n,)): each segment lies on a triangle
    where the surface crosses a level (a multiple of interval, shifted by
    offset), so contours are draped exactly on the terrain. Heights on a level
    count as just above it, so no segment is lost or doubled; flat ground at a level
    (within contours.LEVEL_SNAP of it: _flat_at_level) is wrapped, not crossed. Upright
    triangles (the skirts hung along seams, no area in plan) have no contours:
    Fen 261125, contour lines stacked on the skirts showed as walls in Blender."""
    p = np.asarray(points, float)
    t = np.asarray(triangles, np.int64)
    if len(t):
        q = p[t][:, :, :2]
        a, b = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        plan = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        t = t[plan > 1e-9]
    if len(t) == 0 or interval <= 0:
        return np.zeros((0, 2, 3)), np.zeros(0)
    from .contours import LEVEL_NUDGE, LEVEL_SNAP

    # traced a hair below each level, as QGIS's contours are (GDAL, ridge_core.contours): ground
    # lying at a level within float error (a TIN's vertices on a surveyed contour, ±0.00001) is
    # wrapped, not crossed at random (Fen 261201: the overlay stair-stepped where QGIS's didn't)
    z = p[t][:, :, 2] - offset
    snap = max(LEVEL_NUDGE, min(LEVEL_SNAP if snap is None else snap, interval / 20.0))  # (snap: the project's own)
    flat = _flat_at_level(p[:, 2] - offset, p[:, :2], t, interval, snap)
    lo = np.ceil((z.min(axis=1) - snap) / interval).astype(np.int64)
    hi = np.floor((z.max(axis=1) + snap) / interval).astype(np.int64)
    n = np.maximum(hi - lo + 1, 0)
    tri = np.repeat(np.arange(len(t)), n)
    if len(tri) == 0:
        return np.zeros((0, 2, 3)), np.zeros(0)
    k = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    level = (lo[tri] + k) * interval
    s = z[tri] - level[:, None]
    s[(s > -LEVEL_NUDGE) & (s < ON)] = ON  # (at the level, or a hair below: above it)
    # 0.70.0 (Fen 261215: flat hardscape at a contour's level): a point of flat ground at a level counts as on it
    # though a few thousandths off (where the neighbouring designs meet the flat's edge), so its contour wraps it
    # (taken as a thousandth above it, so the line is traced just outside the flat, clear of its corners: at ON the
    # lines round a one-cell strip of it fell on one another once rounded)
    s[flat[t[tri]] & (np.abs(s) < snap)] = ON_FLAT
    verts = p[t[tri]]  # (m, 3, 3)
    pts = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        cross = (s[:, a] > 0) != (s[:, b] > 0)
        f = np.where(cross, s[:, a] / np.where(cross, s[:, a] - s[:, b], 1.0), np.nan)
        pts.append((verts[:, a] + f[:, None] * (verts[:, b] - verts[:, a]), cross))
    out = np.full((len(tri), 2, 3), np.nan)
    filled = np.zeros(len(tri), np.int64)
    for q, cross in pts:
        idx = np.nonzero(cross & (filled < 2))[0]
        out[idx, filled[idx]] = q[idx]
        filled[idx] += 1
    ok = filled == 2
    return out[ok], level[ok] + offset


def _register_kind():
    from . import kinds

    @kinds.register
    class TerrainSurface(kinds.ElementKind):
        """A terrain tile or zone surface (survey or proposed)."""

        key = "TerrainSurface"
        label = "Terrain"
        ifc_class = "IfcGeographicElement"

        def matches(self, el) -> bool:
            return el.is_a("IfcGeographicElement") and el.PredefinedType == "TERRAIN"


_register_kind()
