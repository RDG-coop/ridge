"""Accuracy zones for existing terrain: fine where you design, light elsewhere.

The source DEM stays the truth. Downstream of it, existing terrain in the IFC
is built in three zones, each with its own vertical tolerance:

    project area   tiles at 0.25 ft (grading replaces tiles here, at full DEM resolution)
    property       one simplified surface at 1 ft (from the property boundary)
    background     one simplified surface at 3 ft (the rest of the DEM)

Zones are settings stored on the project (Ridge_Zones), never baked in:
changing the project area or a tolerance rebuilds the existing terrain from
the DEM (rezone), and "survey accuracy" rebuilds everything at the project
tolerance. Proposed terrain comes from pads and the full-resolution DEM, so it
is unaffected by re-zoning. Grading outside the project area expands it.

Zone surfaces meet exactly: each coarse surface is triangulated together with
the exact edge points of its neighbors (full-resolution tile edges along the
project area, densified points along the property boundary).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import shapely

from . import log
from .pset_cache import cached_pset

DEFAULT_TOLERANCES = {"project": 0.25, "property": 1.0, "background": 3.0}
ZONE_NAMES = ("property", "background")


# ------------------------------------------------------------------ settings


def get(project) -> dict:
    """Zone settings: {"project_area", "property" (shapely, local, or None), "tolerances", "all_fine"}."""
    p = cached_pset(project.ifc_project, "Ridge_Zones") or {}
    from .terrain_display import user_defaults

    mine = user_defaults()  # this computer's "Use these as my defaults" (RDG request 0.8.7)
    out = {
        "project_area": None,
        "property": None,
        "tolerances": dict(DEFAULT_TOLERANCES, **(mine.get("tolerances") or {})),
        "all_fine": False,
        "buffer": float(p.get("Buffer", mine.get("buffer", 0.0)) or 0.0),
        # automatic (Fen 261202): no project area picked, so it follows the terrain operations
        # (their reach plus MARGIN_FT), growing and shrinking at each Refresh. A file from before
        # 0.21 with no project area is automatic; one with an area kept it (it may have been picked).
        "auto": bool(p.get("AutoArea", not p.get("ProjectArea"))),
    }
    for k in ("project_area", "property"):
        wkt = p.get(k.title().replace("_", ""))
        if wkt:
            out[k] = shapely.from_wkt(wkt)
    if p.get("Tolerances"):
        out["tolerances"].update(json.loads(p["Tolerances"]))
    out["all_fine"] = bool(p.get("AllFine", False))
    return out


def set_zones(
    project, project_area=None, property=None, tolerances=None, all_fine=None, buffer=None, clear_project_area=False,
    auto=None,
):  # fmt: skip
    """Store zone settings (local coordinates). Does not rebuild; see rezone().
    buffer: distance around the property outline that is also treated as property (project units)."""
    cur = get(project)
    if clear_project_area:
        cur["project_area"] = None
    if buffer is not None:
        cur["buffer"] = max(0.0, float(buffer))
    if project_area is not None:
        cur["project_area"] = project_area
        if auto is None:  # (an area given is picked, unless said otherwise)
            cur["auto"] = False
    if property is not None:
        cur["property"] = property
    if tolerances:
        cur["tolerances"].update(tolerances)
    if all_fine is not None:
        cur["all_fine"] = bool(all_fine)
    if auto is not None:
        cur["auto"] = bool(auto)
    project._set_pset(
        project.ifc_project,
        "Ridge_Zones",
        {
            "ProjectArea": cur["project_area"].wkt if cur["project_area"] is not None else "",
            "Property": cur["property"].wkt if cur["property"] is not None else "",
            "Tolerances": json.dumps(cur["tolerances"]),
            "AllFine": cur["all_fine"],
            "Buffer": float(cur["buffer"]),
            "AutoArea": bool(cur["auto"]),
        },
    )
    return cur


def property_area(zones):
    """The property outline grown by the buffer (local), or None."""
    prop = zones["property"]
    if prop is None or not zones.get("buffer"):
        return prop
    return prop.buffer(zones["buffer"], join_style="mitre")


def boundaries(project) -> list:
    """The outlines the terrain is built with now (0.81.0, Fen 261217: "an overlay that shows the bounds of the
    project area and property that are being used"): [(role, label, polygon local)]: the project area as tiled (the
    tiles' own extent), the property with its buffer."""
    out = []
    fine = fine_region(project)
    if fine is not None and not fine.is_empty:
        out.append(("project", "Project area (as tiled)", fine))
    prop = property_area(get(project))
    if prop is not None and not prop.is_empty:
        out.append(("property", "Property (with its buffer)", prop))
    return out


def fine_area(zones):
    """The area to tile at the project tolerance: the project area, else the (buffered) property."""
    return zones["project_area"] if zones["project_area"] is not None else property_area(zones)


# ------------------------------------------------------------------ surfaces


def zone_surfaces(project) -> dict:
    """{zone name: element} for the coarse existing-terrain surfaces."""
    from .terrain import surfaces

    out = {}
    for el in surfaces(project, "EXISTING"):
        z = (cached_pset(el, "Ridge_Terrain") or {}).get("Zone")
        if z in ZONE_NAMES:
            out[z] = el
    return out


def fine_region(project):
    """The exact area covered by existing tiles (union of tile extents), local; None if no tiles."""
    from .terrain import read_surface, surfaces, tile_key

    boxes = []
    for el in surfaces(project, "EXISTING"):
        if tile_key(el) is None:
            continue
        p = read_surface(el).points
        boxes.append(shapely.box(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()))
    return shapely.union_all(boxes) if boxes else None


def _delaunay(points_xy):
    """Delaunay triangles of points: (n, 3) indices into points_xy.

    GEOS's triangulation can stop with "Could not locate vertex" on grid-aligned points that are
    well apart (seen on a zoned rebuild with a project area: 1,872 points, nearest pair 1.1 ft).
    Then PythonCDT, which uses exact arithmetic, triangulates the same points instead. GEOS stays
    first so surfaces that build today come out exactly as before."""
    try:
        return _delaunay_geos(points_xy)
    except shapely.errors.GEOSException as e:
        log.caught(e, "GEOS Delaunay failed on a zone surface; using PythonCDT")
        return _delaunay_cdt(points_xy)


def _delaunay_cdt(points_xy):
    import pythoncdt as cdt

    xy = np.ascontiguousarray(points_xy, dtype=np.float64)
    t = cdt.Triangulation(cdt.VertexInsertionOrder.AS_PROVIDED, cdt.IntersectingConstraintEdges.TRY_RESOLVE, 0.0)
    t.insert_vertices(xy)
    t.erase_super_triangle()
    v = t.vertices_array()
    if len(v) != len(xy) or not np.allclose(np.column_stack([v["x"], v["y"]]), xy):
        raise RuntimeError("PythonCDT changed the points of a zone surface")
    tris = t.triangles_array()["vertices"].astype(np.int64)
    a, b, c = xy[tris[:, 0]], xy[tris[:, 1]], xy[tris[:, 2]]
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return tris[np.abs(area2) > 1e-9]  # no flat slivers along straight runs of the outline


def _delaunay_geos(points_xy):
    tris = shapely.delaunay_triangles(shapely.MultiPoint(points_xy))
    polys = np.asarray(shapely.get_parts(tris))
    if len(polys) == 0:
        return np.zeros((0, 3), np.int64)
    coords = shapely.get_coordinates(polys).reshape(len(polys), 4, 2)[:, :3]
    keys = np.round(np.vstack([points_xy, coords.reshape(-1, 2)]), 6)
    _, inv = np.unique(keys, axis=0, return_inverse=True)
    inv = inv.ravel()
    lookup = np.full(inv.max() + 1, -1, np.int64)
    lookup[inv[: len(points_xy)]] = np.arange(len(points_xy))
    return lookup[inv[len(points_xy) :]].reshape(-1, 3)


def coarse_surface(z, gt, window, origin, region, boundary_pts, tolerance, avoid):
    """One simplified surface for a zone region (local shapely polygon, may have holes).

    z: DEM window values; boundary_pts: (n, 3) local points shared with neighboring
    zones (kept exactly); avoid: internal boundary lines near which Delatin's own
    vertices are dropped, so the shared edges triangulate cleanly."""
    from .survey import simplify_whole
    from .terrain import Tin, _ccw

    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = gt
    oe, on, oh = origin
    if len(boundary_pts):
        # (0.77.0) the shared points are kept exactly, and where a neighbour's ground comes from elsewhere (a
        # smoothed DEM, lidar points: Terrain Precision) they are not the DEM's at their cells: the check holds those
        # cells to them, so the surface meets its neighbour and is held to the DEM everywhere else
        z = np.array(z, dtype=float, copy=True)
        bc = (boundary_pts[:, 0] + oe - x0) / dx - 0.5 - col
        br = (boundary_pts[:, 1] + on - y0) / dy - 0.5 - row
        on_cell = (np.abs(bc - np.round(bc)) < 1e-3) & (np.abs(br - np.round(br)) < 1e-3)
        ci, ri = np.round(bc[on_cell]).astype(int), np.round(br[on_cell]).astype(int)
        ok = (ci >= 0) & (ci < ncols) & (ri >= 0) & (ri < nrows)
        z[ri[ok], ci[ok]] = boundary_pts[on_cell][ok, 2] + oh
    verts = simplify_whole(z, tolerance)  # (n, 2) grid (col, row)
    xs = x0 + (col + verts[:, 0] + 0.5) * dx - oe
    ys = y0 + (row + verts[:, 1] + 0.5) * dy - on
    zs = z[verts[:, 1], verts[:, 0]] - oh
    pts = np.column_stack([xs, ys, zs])
    pts = pts[np.isfinite(zs)]
    inside = shapely.contains_xy(region, pts[:, 0], pts[:, 1])
    if avoid is not None and not avoid.is_empty:
        far = shapely.distance(avoid, shapely.points(pts[:, :2])) > 1.5 * abs(dx)
        inside &= far
    # exact DEM points every few cells along the window's outer edge: without them, sparse
    # edge vertices get joined by long slivers across steep ground
    step = 4
    cc = np.r_[np.arange(0, ncols, step), ncols - 1]
    rr = np.r_[np.arange(0, nrows, step), nrows - 1]
    edge = np.vstack(
        [
            np.column_stack([cc, np.zeros_like(cc)]),
            np.column_stack([cc, np.full_like(cc, nrows - 1)]),
            np.column_stack([np.zeros_like(rr), rr]),
            np.column_stack([np.full_like(rr, ncols - 1), rr]),
        ]
    )
    ez = z[edge[:, 1], edge[:, 0]] - oh
    ept = np.column_stack([x0 + (col + edge[:, 0] + 0.5) * dx - oe, y0 + (row + edge[:, 1] + 0.5) * dy - on, ez])
    ept = ept[np.isfinite(ez) & shapely.contains_xy(region.buffer(1e-6), ept[:, 0], ept[:, 1])]
    allp = np.vstack([pts[inside], boundary_pts, ept]) if len(boundary_pts) else np.vstack([pts[inside], ept])
    allp = allp[np.unique(np.round(allp[:, :2], 6), axis=0, return_index=True)[1]]
    from .survey import ROUNDING_MARGIN

    limit = tolerance - ROUNDING_MARGIN
    for _ in range(12):  # refine until every DEM cell passes
        tris = _delaunay(allp[:, :2])
        if len(tris) == 0:
            return None
        c = allp[tris][:, :, :2].mean(axis=1)
        tris = tris[shapely.contains_xy(region, c[:, 0], c[:, 1])]
        worst = _worst_cells(allp, tris, z, gt, window, origin, limit)
        if len(worst) == 0:
            break
        cols, rows = worst[:, 0], worst[:, 1]
        add = np.column_stack(
            [x0 + (col + cols + 0.5) * dx - oe, y0 + (row + rows + 0.5) * dy - on, z[rows, cols] - oh]
        )
        allp = np.vstack([allp, add])
        allp = allp[np.unique(np.round(allp[:, :2], 6), axis=0, return_index=True)[1]]
    else:
        raise RuntimeError(f"terrain zone did not converge to {tolerance} after refinement")
    return Tin(allp, _ccw(allp, tris), None)


def _worst_cells(pts, tris, z, gt, window, origin, limit, budget=6_000_000):
    """For each triangle with a DEM cell more than `limit` from the surface, its worst
    cell as (col, row) in the window. Checks every cell inside every triangle, in
    batches of about `budget` cells so memory stays bounded (0.9.1: batched by cells, in
    32-bit numbers: a new project's zone check took most of its time)."""
    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = gt
    oe, on, oh = origin
    g = np.column_stack([(pts[:, 0] + oe - x0) / dx - 0.5 - col, (pts[:, 1] + on - y0) / dy - 0.5 - row])
    zl = pts[:, 2] + oh
    a_all, b_all, c_all = g[tris[:, 0]], g[tris[:, 1]], g[tris[:, 2]]
    lo_all = np.maximum(np.ceil(np.minimum(np.minimum(a_all, b_all), c_all) - 1e-9).astype(np.int64), 0)
    hi_all = np.minimum(np.floor(np.maximum(np.maximum(a_all, b_all), c_all) + 1e-9).astype(np.int64),
                        [ncols - 1, nrows - 1])  # fmt: skip
    n_all = np.maximum(hi_all[:, 0] - lo_all[:, 0] + 1, 0) * np.maximum(hi_all[:, 1] - lo_all[:, 1] + 1, 0)
    cum = np.cumsum(n_all)
    cuts = np.searchsorted(cum, np.arange(budget, int(cum[-1]) + budget, budget)) if len(cum) else []
    bounds = np.unique(np.r_[0, np.minimum(np.asarray(cuts, np.int64) + 1, len(tris)), len(tris)])
    zf = z.astype(np.float32, copy=False)
    out = []
    for s0, s1 in zip(bounds[:-1], bounds[1:]):
        t = tris[s0:s1]
        a, b, c = a_all[s0:s1], b_all[s0:s1], c_all[s0:s1]
        za, zb, zc = zl[t[:, 0]], zl[t[:, 1]], zl[t[:, 2]]
        lo, hi = lo_all[s0:s1], hi_all[s0:s1]
        w = np.maximum(hi[:, 0] - lo[:, 0] + 1, 0)
        n = n_all[s0:s1]
        if n.sum() == 0:
            continue
        ti = np.repeat(np.arange(len(t), dtype=np.int32), n)
        k = np.arange(n.sum(), dtype=np.int64) - np.repeat(np.cumsum(n) - n, n)
        wt = w[ti]
        cx = (lo[ti, 0] + k % wt).astype(np.int32)
        cy = (lo[ti, 1] + k // wt).astype(np.int32)
        del k, wt
        v0, v1 = (b - a).astype(np.float32), (c - a).astype(np.float32)
        a32 = a.astype(np.float32)
        px, py = cx - a32[ti, 0], cy - a32[ti, 1]
        den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = (1.0 / den)[ti]
            u = (px * v1[ti, 1] - v1[ti, 0] * py) * inv
            v = (v0[ti, 0] * py - px * v0[ti, 1]) * inv
        del px, py, inv
        inside = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (den != 0)[ti]
        dzb, dzc = (zb - za).astype(np.float32), (zc - za).astype(np.float32)
        zi = za.astype(np.float32)[ti] + u * dzb[ti] + v * dzc[ti]
        err = np.abs(zi - zf[cy, cx])
        bad = inside & np.isfinite(err) & (err > limit)
        if not bad.any():
            continue
        ti, cx, cy, err = ti[bad], cx[bad], cy[bad], err[bad]
        order = np.lexsort((-err, ti))  # worst cell first, per triangle
        first = order[np.r_[True, ti[order][1:] != ti[order][:-1]]]
        out.append(np.column_stack([cx[first], cy[first]]).astype(np.int64))
    return np.vstack(out) if out else np.zeros((0, 2), np.int64)


def max_error(tin, z, gt, window, origin) -> float:
    """Largest |surface - DEM| over every DEM cell the surface covers (for checks)."""
    worst = _worst_cells(tin.points, tin.triangles, z, gt, window, origin, -1.0)
    if len(worst) == 0:
        return 0.0
    from .sampling import TinSampler

    col, row, *_ = window
    x0, dx, _, y0, _, dy = gt
    oe, on, oh = origin
    xy = np.column_stack([x0 + (col + worst[:, 0] + 0.5) * dx - oe, y0 + (row + worst[:, 1] + 0.5) * dy - on])
    v = TinSampler(tin).sample(xy)
    return float(np.nanmax(np.abs(v + oh - z[worst[:, 1], worst[:, 0]])))


def densify(lines, step):
    """Points every `step` along lines (shapely), including vertices; (n, 2)."""
    out = []
    for g in shapely.get_parts(lines):
        if g.geom_type == "Polygon":
            g = g.exterior
        n = max(int(np.ceil(g.length / step)), 1)
        out.append(shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, n + 1))))
    return np.vstack(out) if out else np.zeros((0, 2))


def bilinear(z, gt, window, origin, xy):
    """DEM height (local) at local xy, bilinear on cell centers."""
    col, row, ncols, nrows = window
    x0, dx, _, y0, _, dy = gt
    oe, on, oh = origin
    fc = (xy[:, 0] + oe - x0) / dx - 0.5 - col
    fr = (xy[:, 1] + on - y0) / dy - 0.5 - row
    c0 = np.clip(np.floor(fc).astype(int), 0, ncols - 2)
    r0 = np.clip(np.floor(fr).astype(int), 0, nrows - 2)
    tc, tr = np.clip(fc - c0, 0, 1), np.clip(fr - r0, 0, 1)
    a, b = z[r0, c0], z[r0, c0 + 1]
    c, d = z[r0 + 1, c0], z[r0 + 1, c0 + 1]
    return (a * (1 - tc) + b * tc) * (1 - tr) + (c * (1 - tc) + d * tc) * tr - oh


# ------------------------------------------------------------------ rebuilding (non-destructive)


RETIRED = "RETIRED"  # existing terrain set aside during a rebuild (removed on success, restored on failure)


def preflight(project):
    """Raise a clear error before anything changes if existing terrain can't be rebuilt here."""
    from . import survey

    # (0.105.23, Fen 261222: "RuntimeError: The source DEM was not found (or has changed)" when adding an alignment:
    # the file it looks for, and Locate DEM…, said in words; `survey.require_dem`, which knows the source files)
    dem = survey.require_dem(project)
    if survey._delatin() is None:
        raise RuntimeError(
            "Terrain simplification (pydelatin) isn't available in this app, so the terrain can't be rebuilt "
            "here. Rebuild it in QGIS (Survey: Terrain), or update the Ridge plugin."
        )
    survey.DemReader(dem)  # raises if the DEM can't be read here
    return dem


def rezone(project, progress=None, incremental: bool = False) -> dict:
    """Rebuild existing terrain from the source DEM with the current zone settings.

    Safe: the old terrain is set aside and only removed once the new terrain is complete;
    on any failure it is restored and nothing has changed. Graded tiles stay tiled, so the
    design is never lost. incremental=True (the project area only grew) keeps every existing
    tile and adds the missing ones; only the coarse zone surfaces are rebuilt."""
    import ifcopenshell.api

    from . import survey, terrain

    dem = preflight(project)
    ref = survey.reference(project)
    keep = {terrain.tile_key(e) for e in terrain.surfaces(project, "NEW")} - {None}
    old = terrain.surfaces(project, "EXISTING")
    kept = [e for e in old if incremental and terrain.tile_key(e) is not None]
    retire = [e for e in old if e not in kept]
    for el in retire:
        project._set_pset(el, "Ridge_Terrain", {"Status": RETIRED})
    project.forget("existing_tiles")
    try:
        reader = survey.DemReader(dem)
        col, row, ncols, nrows = json.loads(ref["Window"])
        x0, dx, _, y0, _, dy = reader.geotransform
        bounds = (x0 + col * dx, y0 + (row + nrows) * dy, x0 + (col + ncols) * dx, y0 + row * dy)
        stats = survey.build_existing(
            project,
            dem,
            bounds,
            float(ref["TileSize"]),
            float(get(project)["tolerances"]["project"]),
            survey_date=ref.get("Date") or None,
            progress=progress,
            keep_keys=keep,
            skip_keys={terrain.tile_key(e) for e in kept},
        )
    except BaseException:
        for el in terrain.surfaces(project, "EXISTING"):  # anything new: remove
            if el not in kept:
                ifcopenshell.api.run("root.remove_product", project.model, product=el)
        for el in retire:  # and put the old terrain back
            project._set_pset(el, "Ridge_Terrain", {"Status": "EXISTING"})
        project.forget("existing_tiles")
        raise
    for el in retire:
        ifcopenshell.api.run("root.remove_product", project.model, product=el)
    project.forget("existing_tiles")
    from .regrade import update_terrain_groups

    update_terrain_groups(project)
    stats["summary"] = summary(project)
    return stats


def _survey_bounds(ref) -> tuple:
    """The part of the DEM the project was built from, in map coordinates (xmin, ymin, xmax, ymax)."""
    col, row, ncols, nrows = json.loads(ref["Window"])
    x0, dx, _, y0, _, dy = json.loads(ref["GeoTransform"])
    return (x0 + col * dx, y0 + (row + nrows) * dy, x0 + (col + ncols) * dx, y0 + row * dy)


def compare_dem(project, path, samples: int = 4000) -> dict:
    """Another DEM against the project's ground as it is, before it takes its place (0.105.25, Fen 261222, whose DEM
    was made again by Ridge Points on another grid: "can we refresh with a new DEM, like what Im trying to do now?
    Seems like this is something we need to resolve"). {"covers": the share of the project's ground it covers,
    "cell_was", "cell_is": the cell sizes, "n": points compared, "max", "mean", "rms": how far its heights are from
    the ground the project has now (project units), "name"}. The ground now is the stored existing terrain, read at
    `samples` points spread over it; the old DEM is not needed."""
    from . import phases, survey
    from .sampling import GradeSampler

    ref = survey.reference(project)
    if not ref:
        raise ValueError("This project has no DEM to replace")
    reader = survey.DemReader(path)
    old = _survey_bounds(ref)
    x0, dx, _, y0, _, dy = reader.geotransform
    new = (x0, y0 + reader.height * dy, x0 + reader.width * dx, y0)
    both = (max(old[0], new[0]), max(old[1], new[1]), min(old[2], new[2]), min(old[3], new[3]))
    area = max(old[2] - old[0], 0.0) * max(old[3] - old[1], 0.0)
    share = max(both[2] - both[0], 0.0) * max(both[3] - both[1], 0.0) / area if area else 0.0
    out = {"covers": share, "cell_was": abs(json.loads(ref["GeoTransform"])[1]), "cell_is": abs(dx),
           "name": Path(path).name, "n": 0, "max": 0.0, "mean": 0.0, "rms": 0.0}  # fmt: skip
    if share <= 0:
        return out
    rng = np.random.default_rng(1)
    side = int(max(np.sqrt(samples), 2))
    gx, gy = np.meshgrid(np.linspace(both[0], both[2], side + 2)[1:-1], np.linspace(both[1], both[3], side + 2)[1:-1])
    gx = gx.ravel() + rng.uniform(-0.25, 0.25, gx.size) * abs(dx)
    gy = gy.ravel()
    lx, ly = project.to_local_xy(gx, gy)
    xy = np.column_stack([lx, ly])
    first = phases.phases(project)[0]["id"]
    sid = phases.states_of(project, first)[0]["id"]
    now = np.asarray(GradeSampler(project, sid).sample(xy), float)
    window = reader.window_for(both)
    z = reader.read(*window)
    then = bilinear(z, project.local_gt(reader.geotransform), window, project.local_origin, xy)
    ok = np.isfinite(now) & np.isfinite(then)
    if ok.any():
        d = np.abs(then[ok] - now[ok])
        out.update(n=int(ok.sum()), max=float(d.max()), mean=float(d.mean()), rms=float(np.sqrt((d**2).mean())))
    return out


def compare_said(project, c: dict) -> str:
    """`compare_dem`'s answer in words, for the question asked before a DEM is replaced."""
    u = "m" if project.length_unit.is_metric else "ft"
    lines = [f"{c['name']} covers {c['covers'] * 100:.0f}% of the ground the project was built from."]
    if abs(c["cell_is"] - c["cell_was"]) > 1e-6:
        lines.append(f"Its cells are {c['cell_is']:g} across; the project's DEM had {c['cell_was']:g}.")
    if c["n"]:
        lines.append(f"Against the project's ground now, at {c['n']:,} points: {c['mean']:.2f} {u} apart on average, "
                     f"{c['max']:.2f} {u} at the most.")  # fmt: skip
    else:
        lines.append("Its heights could not be compared with the project's ground.")
    lines.append("Replacing rebuilds the starting terrain from it and regrades every phase; plants and objects are "
                 "put on the new ground. The design itself is not changed.")  # fmt: skip
    return "\n".join(lines)


COVERS_LEAST = 0.98  # a DEM that covers less than this of the project's ground does not replace its DEM


def replace_dem(project, path, progress=None) -> dict:
    """The project's DEM replaced by another survey of the same ground (0.105.25): its reference pointed at the
    new file and the starting terrain rebuilt from it (`rezone`: the old terrain set aside and put back if anything
    fails). Every phase is then out of date: the caller regrades them (`HostSession.replace_dem`). Refused in words
    when it does not cover the project's ground. Returns `compare_dem`'s answer with the rebuild's statistics."""
    from . import survey
    from .progress import Progress

    progress = Progress.of(progress)
    c = compare_dem(project, path)
    if c["covers"] < COVERS_LEAST:
        raise ValueError(
            f"{c['name']} covers {c['covers'] * 100:.0f}% of the ground this project was built from: it is not a "
            "survey of the same site, or it is cut smaller. Nothing was changed"
        )
    was = dict(survey.reference(project))
    reader = survey.DemReader(path)
    window = reader.window_for(_survey_bounds(was))
    try:
        survey.write_reference(project, path, window, reader.geotransform, float(was["Tolerance"]),
                               float(was["TileSize"]), date=str(was.get("Date") or ""))  # fmt: skip
        project.forget()
        progress(0.02, "Rebuilding the starting terrain from the new DEM")
        stats = rezone(project, progress=progress.part(0.02, 1.0))
    except BaseException:
        project._set_pset(project.ifc_project, "Ridge_Survey", {k: v for k, v in was.items() if k != "id"})
        project.forget()
        raise
    return {**c, "stats": stats}


def survey_accuracy(project, on: bool = True, progress=None) -> dict:
    """Everything at the project tolerance (on), or back to zones (off). Rebuilds from the DEM."""
    if not on:
        return apply(project, progress=progress)
    set_zones(project, all_fine=True)
    return rezone(project, progress)


def ensure_covers(project, polygons, margin=None) -> bool:
    """Grow the project area (any shape) to cover these areas (local polygons), and
    rebuild, if they reach outside the tiled area. Returns True if it grew."""
    zs = get(project)
    if zs["all_fine"] or not zone_surfaces(project):
        return False  # everything is already tiled
    region = fine_region(project)
    need = shapely.union_all([p for p in polygons if p is not None and not p.is_empty])
    if need.is_empty or (region is not None and region.buffer(1e-6).covers(need)):
        return False
    base = fine_area(zs)
    grown = need if base is None else shapely.union_all([base, need])
    preflight(project)  # a clear error before anything changes
    before = get(project)["project_area"]
    set_zones(project, project_area=grown.buffer(0))
    try:
        rezone(project, incremental=True)  # only the new tiles and the coarse surfaces are built
    except BaseException:
        if before is None:
            set_zones(project, clear_project_area=True)
        else:
            set_zones(project, project_area=before)
        raise
    return True


MARGIN_FT = 25.0  # the automatic project area: this far round the operations (Fen 261202)


def follow_operations(project, polygons) -> str:
    """At a Refresh: the project area made to fit the terrain operations' reach (local polygons).
    A picked project area only grows to cover them (ensure_covers). An automatic one (none picked:
    Fen 261202) is their reach plus MARGIN_FT: it grows (only the new tiles built) and shrinks
    (rebuilt from the DEM) once whole tiles lie more than another margin away, so a small change
    doesn't rebuild the terrain. Returns "grew", "shrank" or ""."""
    zs = get(project)
    if zs["all_fine"] or not zone_surfaces(project):
        return ""
    if not zs["auto"]:
        return "grew" if ensure_covers(project, polygons) else ""
    need = [p for p in polygons if p is not None and not p.is_empty]
    if not need:
        return ""  # (no operations: the area stays as it is)
    m = MARGIN_FT * 0.3048 / project.length_unit.metres
    want = shapely.union_all(need).buffer(m)
    region = fine_region(project)
    cur = zs["project_area"]
    from . import terrain

    size = terrain.tile_size(project) or 0.0
    spare = []
    if region is not None and size:
        loose = want.buffer(m)
        for el in terrain.surfaces(project, "EXISTING"):
            k = terrain.tile_key(el)
            if k is not None and not shapely.box(k[0] * size, k[1] * size, (k[0] + 1) * size,
                                                 (k[1] + 1) * size).intersects(loose):  # fmt: skip
                spare.append(k)
    covered = region is not None and region.buffer(1e-6).covers(want)
    if covered and not spare and cur is not None:
        return ""
    if not covered and not spare and cur is not None and region is not None and cur.buffer(1e-6).covers(want):
        # 0.51 (second review): the area already holds all that is wanted, and the fine terrain still doesn't
        # reach it: the survey ends first (an operation near the DEM's edge). There is nothing more to grow.
        # It "grew" to the same area at every Refresh, the existing terrain's zones made again each time and
        # every property they carry written again, so both apps drew the whole view again as well.
        return ""
    try:
        preflight(project)
    except RuntimeError as e:
        if covered:  # only shrinking: not possible here (no DEM), so left as it is, and said
            log.caught(e, "the project area couldn't shrink to the operations")
            return ""
        raise
    before = cur
    if covered or spare or cur is None:  # shrink (or the first automatic area): rebuilt from the DEM
        set_zones(project, project_area=want.buffer(0), auto=True)
        how, incremental = "shrank", False
    else:
        set_zones(project, project_area=shapely.union_all([cur, want]).buffer(0), auto=True)
        how, incremental = "grew", True
    try:
        rezone(project, incremental=incremental)
    except BaseException:
        set_zones(project, clear_project_area=before is None, project_area=before, auto=True)
        raise
    return how


# ------------------------------------------------------------------ the property outline


class NoPropertyOutline(ValueError):
    """Raised when no usable property outline can be found or built."""


def property_layer_candidates(project) -> list[str]:
    """Context layers that could be the property boundary, likeliest first."""
    from . import context_read as context

    names = context.layers(project)
    likely = [n for n in names if "property" in n.lower() or "boundary" in n.lower() or "parcel" in n.lower()]
    return likely + [n for n in names if n not in likely]


def property_from_layer(project, layer: str):
    """The property outline (local coordinates) from a context layer (see outline_from_layer)."""
    return outline_from_layer(project, layer)


def outline_from_layer(project, layer: str):
    """An outline (local coordinates) from a context layer, e.g. the property or project area."""
    from . import context_read as context
    from . import log

    oe, on, _ = project.origin
    geoms = [context.feature_geometry_map(project, el) for el in context.features(project, layer)]
    notes = []
    out = outline_from_geometries(geoms, (oe, on), layer, project.map_scale, notes)
    for n in notes:  # (said, never done silently)
        log.note(f"The outline from “{layer}”: {n}")
    return out


JOIN_GAP = 0.02  # pieces of a boundary are joined across a gap of up to this share of their whole length


def _joined_rings(lines, notes=None):
    """Open lines made into closed outlines (Fen 261203: "Property Line Engineer" was drawn as an open
    line, and Ridge said it had no outline; 261208: "allow importing a polyline and have it close into a
    polygon": engineers' property lines come as loose pieces, in no order). Pieces whose ends meet (or
    lie within JOIN_GAP of the whole length of each other) are joined end to end, nearest first; the
    longest line that makes is closed straight across from its last point to its first, the others only
    when they nearly close. Every gap joined or closed is said in notes."""
    chains = [np.asarray(ln.coords, float)[:, :2] for ln in lines if ln.length > 0]
    if not chains:
        return []
    total = float(sum(shapely.LineString(c).length for c in chains))
    touch, reach = max(total * 1e-4, 1e-6), JOIN_GAP * total
    while len(chains) > 1:
        ends = np.array([p for c in chains for p in (c[0], c[-1])])  # (chain k: rows 2k and 2k + 1)
        d = np.hypot(*(ends[:, None, :] - ends[None, :, :]).transpose(2, 0, 1))
        same = np.arange(len(ends)) // 2
        d[same[:, None] == same[None, :]] = np.inf
        i, j = np.unravel_index(int(np.argmin(d)), d.shape)
        gap = float(d[i, j])
        if gap > reach:
            break
        a, b = chains[i // 2], chains[j // 2]
        a = a if i % 2 else a[::-1]  # (a ends at the joint)
        b = b[::-1] if j % 2 else b  # (b starts at it)
        if gap > touch and notes is not None:
            notes.append(f"joined two pieces across a {gap:.2f} gap")
        joined = np.vstack([a, b[1:] if gap <= touch else b])
        chains = [c for k, c in enumerate(chains) if k not in (i // 2, j // 2)] + [joined]
    out = []
    longest = max(range(len(chains)), key=lambda k: shapely.LineString(chains[k]).length)
    for k, co in enumerate(chains):
        if len(co) < 3:
            continue
        length = shapely.LineString(co).length
        gap = float(np.hypot(*(co[0] - co[-1])))
        if gap <= touch:
            out.append(shapely.LineString(np.vstack([co[:-1], co[:1]])))
        elif gap <= JOIN_GAP * length:
            out.append(shapely.LineString(np.vstack([co, co[:1]])))
            if notes is not None:
                notes.append(f"closed a {gap:.2f} gap between its ends")
        elif k == longest:
            out.append(shapely.LineString(np.vstack([co, co[:1]])))
            if notes is not None:
                notes.append(f"an open line: closed straight across the {gap:.2f} between its ends")
    return out


def outline_from_geometries(geoms, origin=(0.0, 0.0), name: str = "the layer", scale: float = 1.0, notes=None):
    """One outline (local coordinates) from map geometries. Polygons are used as they are;
    closed lines are turned into polygons (survey boundaries are often drawn as lines), and open
    lines are joined end to end and closed (_joined_rings; what was done goes in notes)."""
    parts, open_lines = [], []
    for g in geoms:
        if g is None:
            continue
        for piece in shapely.get_parts(g):
            if piece.geom_type == "Polygon":
                parts.append(piece)
            elif piece.geom_type in ("LineString", "LinearRing") and len(piece.coords) >= 2:
                co = np.asarray(piece.coords)
                if len(co) >= 4 and np.allclose(co[0, :2], co[-1, :2]):
                    parts.extend(shapely.get_parts(shapely.polygonize([piece])))
                else:
                    open_lines.append(shapely.LineString(co[:, :2]))
    if not parts and open_lines:
        for ring in _joined_rings(open_lines, notes):
            if not ring.is_simple:
                raise NoPropertyOutline(
                    f"“{name}” can't be closed into an outline: its lines cross each other. Draw it as one "
                    "line round the property (or a polygon)"
                )
            poly = shapely.Polygon(ring.coords)
            if poly.area > 0:
                parts.append(poly)
    if not parts:
        raise NoPropertyOutline(f"“{name}” has no polygons or lines that enclose an area to use as an outline")
    outline = shapely.union_all(parts).buffer(0)
    # map to local: less the origin, over the map scale (0.11.1)
    return shapely.transform(outline, lambda c: (c - np.array([origin[0], origin[1]])) / scale)


def apply(
    project, layer: str | None = None, progress=None, area_layer: str | None = None, clear_area: bool = False
) -> dict:
    """Use accuracy zones, taking the property outline from `layer` (or the stored outline,
    or the likeliest boundary layer) and optionally the project area from `area_layer`.
    Never silently falls back to tiling everything."""
    if area_layer:  # picked: it holds (Fen 261202)
        set_zones(project, project_area=outline_from_layer(project, area_layer), auto=False)
    elif clear_area:  # none picked: it follows the operations from the next Refresh
        set_zones(project, clear_project_area=True, auto=True)
    zs = get(project)
    prop = zs["property"]
    if layer:
        prop = property_from_layer(project, layer)
    elif prop is None:
        for name in property_layer_candidates(project)[:3]:
            try:
                prop = property_from_layer(project, name)
                break
            except NoPropertyOutline:
                continue
    if prop is None and zs["project_area"] is None:
        raise NoPropertyOutline(
            "No property outline found. Choose the property boundary layer in Survey: Terrain "
            "(polygons or closed lines), or add one to the Ridge project first."
        )
    set_zones(project, property=prop, all_fine=False)
    return rezone(project, progress)


def summary(project) -> str:
    """One line describing the existing terrain's zones, read from the IFC."""
    from .terrain import surfaces, tile_key

    zs = get(project)
    tiles = sum(1 for e in surfaces(project, "EXISTING") if tile_key(e) is not None)
    t = zs["tolerances"]
    u = " m" if project.length_unit.is_metric else " ft"  # units everywhere (Fen 0.9.0)
    surf = zone_surfaces(project)
    if zs["all_fine"] or not surf:
        return f"Survey accuracy: all terrain at {t['project']:g}{u} ({tiles} tiles)"
    parts = [f"project area{' (round the operations)' if zs['auto'] else ''} {tiles} tiles at {t['project']:g}{u}"]
    for name in ZONE_NAMES:
        if name in surf:
            parts.append(f"{'surroundings' if name == 'background' else name} at {t[name]:g}{u}")
    return "Zoned: " + "; ".join(parts)
