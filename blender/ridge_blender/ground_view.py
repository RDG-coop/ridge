"""The ground as a solid, drawn (0.33, Fen 261206; ridge_core.ground_solid works it out).

One object, "Ground", in Terrain + Grading: walls on every edge of the terrain shown (or of what a cutting section
keeps of it) and an underside, so the ground always reads as a solid; the soil horizon by horizon with Soils on,
plain earth to Terrain's Earth depth with it off. Its water table is a line of the linework hub. The ground's top
is the terrain itself; its heights along the walls are read from the terrain mesh shown (Draft or Exact), so the
walls meet it.

Made again only when what it depends on changed: the terrain shown, the section, the soils, the switches. Never
from inside Blender's scene-changed call (section_view settles first).
"""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from . import ridge_log
from .ridge_core.background import edges_once

KIND = "ridge_kind"
GROUND = "ground_solid"
WATER = "ground_water"
_LAST: dict = {}


def terrain_kind() -> str:
    """The terrain the ground hangs from: the ending one, or (0.72.0, Fen 261215, a new project with no grading: "the
    soils arent showing") the starting one when it is the only one drawn: with nothing graded Blender draws the
    ground once, as Starting."""
    have = {str(o.get(KIND) or "") for o in bpy.data.objects if o.type == "MESH"}
    return "terrain:finished" if "terrain:finished" in have or "terrain:existing" not in have else "terrain:existing"


def _terrain_objects() -> list:
    k = terrain_kind()
    return [o for o in bpy.data.objects if o.type == "MESH" and str(o.get(KIND) or "") == k]


_BVH: dict = {}


def _shown_ground(session):
    """ground(xy local) -> z local: the terrain mesh shown (ray cast from above), where it isn't there the
    terrain's own surfaces (GradeSampler)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    from .ridge_core.sampling import GradeSampler

    sc, oh = session.scale, session.project.origin[2]
    objs = _terrain_objects()
    key = tuple(sorted((o.name, o.data.name, o.data.as_pointer(), len(o.data.vertices)) for o in objs))
    if _BVH.get("key") != key:
        trees, tops = [], []
        for o in objs:
            me = o.data
            if not len(me.polygons):
                continue
            m = np.array(o.matrix_world)
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            me.calc_loop_triangles()
            tris = np.empty(len(me.loop_triangles) * 3, np.int32)
            me.loop_triangles.foreach_get("vertices", tris)
            trees.append(BVHTree.FromPolygons(co.tolist(), tris.reshape(-1, 3).tolist()))
            tops.append(float(co[:, 2].max()))
        _BVH.update(key=key, trees=trees, top=max(tops) if tops else 0.0)
    trees = _BVH["trees"]
    grade = GradeSampler(session.project, session.sid)
    down = Vector((0.0, 0.0, -1.0))

    def ground(xy):
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        z = np.asarray(grade.sample(xy), float)
        if len(xy) > 20_000 or not trees:  # (the underside's grid: the terrain's own surfaces are enough)
            return z
        top = float(_BVH.get("top", 0.0)) + 10.0 * sc  # (just above the ground: single precision far up loses
        # a tenth of a foot; Fen 261206's walls stood off the terrain by that much from 1e6 up)
        for i, (x, y) in enumerate(xy * sc):
            best = None
            for t in trees:
                hit = t.ray_cast(Vector((x, y, top)), down)
                if hit[0] is not None and (best is None or hit[0].z > best):
                    best = hit[0].z
            if best is not None:
                z[i] = best / sc - oh
        return z

    return ground


_LOW: dict = {}
LOW_CELL_FT = 4.0  # the lowest-ground grid's cells (each: no point of the terrain drawn over it is lower)


def _lowest(session):
    """lowest(xy, r) -> z, local: no point of the terrain mesh drawn (its upward faces) within r of each point is
    lower. Each cell of a grid holds the least corner of every triangle that reaches over it (a lower bound,
    exact for small triangles); a query takes the least of the cells its square touches. 0.33.3 (Fen 261207:
    "weird lumps"): the underside measured on the terrain's own surfaces came up through the coarser mesh drawn."""
    objs = _terrain_objects()
    key = tuple(sorted((o.name, o.data.name, o.data.as_pointer(), len(o.data.vertices)) for o in objs))
    if _LOW.get("key") != key:
        sc, oh = session.scale, session.project.origin[2]
        cell = LOW_CELL_FT * 0.3048 / session.project.length_unit.metres
        tris_all = []
        for o in objs:
            me = o.data
            if not len(me.polygons):
                continue
            m = np.array(o.matrix_world)
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            co = (co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]) / sc - (0.0, 0.0, oh)
            me.calc_loop_triangles()
            t = np.empty(len(me.loop_triangles) * 3, np.int32)
            me.loop_triangles.foreach_get("vertices", t)
            tv = co[t.reshape(-1, 3)]
            n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
            up = np.abs(n[:, 2]) > 0.2 * np.linalg.norm(n, axis=1)  # (the surface, not its skirts)
            tris_all.append(tv[up])
        tv = np.concatenate(tris_all) if tris_all else np.zeros((0, 3, 3))
        if not len(tv):
            _LOW.update(key=key, grid=None, levels=None)
        else:
            lo_xy = tv[:, :, :2].reshape(-1, 2).min(axis=0) - cell
            hi_xy = tv[:, :, :2].reshape(-1, 2).max(axis=0) + cell
            nx, ny = (np.ceil((hi_xy - lo_xy) / cell).astype(int) + 1).tolist()
            grid = np.full((nx, ny), np.inf)
            i0 = np.floor((tv[:, :, 0].min(1) - lo_xy[0]) / cell).astype(int)
            i1 = np.floor((tv[:, :, 0].max(1) - lo_xy[0]) / cell).astype(int)
            j0 = np.floor((tv[:, :, 1].min(1) - lo_xy[1]) / cell).astype(int)
            j1 = np.floor((tv[:, :, 1].max(1) - lo_xy[1]) / cell).astype(int)
            zmin = tv[:, :, 2].min(1)
            small = ((i1 - i0) <= 2) & ((j1 - j0) <= 2)
            for di in range(3):  # (most triangles span a cell or two: a few passes)
                for dj in range(3):
                    sel = small & (i0 + di <= i1) & (j0 + dj <= j1)
                    if sel.any():
                        np.minimum.at(grid, (i0[sel] + di, j0[sel] + dj), zmin[sel])
            # a coarse triangle (the surroundings' are 30 ft and more): each square it reaches takes the least of
            # its own plane over that square, not the least of the whole triangle. 0.35 (Fen 261207, "the bottom
            # of the terrain ... still looks like block"): the whole triangle's least made a terrace of every one
            big = tv[~small]
            nrm = np.cross(big[:, 1] - big[:, 0], big[:, 2] - big[:, 0])
            nz = np.where(np.abs(nrm[:, 2]) > 1e-12, nrm[:, 2], 1e-12)
            gx, gy = -nrm[:, 0] / nz, -nrm[:, 1] / nz
            for q, a, b, c, d, z, sx, sy in zip(big, i0[~small], i1[~small], j0[~small], j1[~small], zmin[~small],
                                                gx, gy, strict=True):  # fmt: skip
                x = lo_xy[0] + (np.arange(a, b + 1) + (sx < 0)) * cell  # (each square's lowest corner on the plane)
                y = lo_xy[1] + (np.arange(c, d + 1) + (sy < 0)) * cell
                zc = q[0, 2] + sx * (x[:, None] - q[0, 0]) + sy * (y[None, :] - q[0, 1])
                np.minimum(grid[a : b + 1, c : d + 1], np.maximum(zc, z), out=grid[a : b + 1, c : d + 1])
            _LOW.update(key=key, grid=grid, lo=lo_xy, cell=cell, levels=None)
    grid = _LOW.get("grid")
    if grid is not None and _LOW.get("levels") is None:
        # 0.50: the same grid at half the detail again and again (each cell the least of the four under it), so a
        # wide reach is a few lookups at the level whose cells are about that size. The underside's wide triangles
        # ask about wide squares; cell by cell that was 8,000 lookups a call.
        levels = [grid]
        while min(levels[-1].shape) > 2:
            g0 = levels[-1]
            nx, ny = (g0.shape[0] + 1) // 2 * 2, (g0.shape[1] + 1) // 2 * 2
            pad = np.full((nx, ny), np.inf)
            pad[: g0.shape[0], : g0.shape[1]] = g0
            levels.append(pad.reshape(nx // 2, 2, ny // 2, 2).min(axis=(1, 3)))
        _LOW["levels"] = levels
    levels = _LOW.get("levels")

    def lowest(xy, r):
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        out = np.full(len(xy), np.nan)
        if grid is None or not len(xy):
            return out
        lo, cell = _LOW["lo"], _LOW["cell"]
        r = float(np.max(r))
        lv = int(min(max(np.floor(np.log2(max(r / cell / 2.0, 1.0))), 0), len(levels) - 1))  # (cells half r or less)
        g, c = levels[lv], cell * 2**lv
        # every cell (at this level) the square of half-width r round the point touches
        i0 = np.floor((xy[:, 0] - r - lo[0]) / c).astype(int)
        i1 = np.floor((xy[:, 0] + r - lo[0]) / c).astype(int)
        j0 = np.floor((xy[:, 1] - r - lo[1]) / c).astype(int)
        j1 = np.floor((xy[:, 1] + r - lo[1]) / c).astype(int)
        best = np.full(len(xy), np.inf)
        for di in range(int((i1 - i0).max()) + 1):
            for dj in range(int((j1 - j0).max()) + 1):
                ii, jj = i0 + di, j0 + dj
                ok = (ii <= i1) & (jj <= j1) & (ii >= 0) & (jj >= 0) & (ii < g.shape[0]) & (jj < g.shape[1])
                best[ok] = np.minimum(best[ok], g[ii[ok], jj[ok]])
        return np.where(np.isfinite(best), best, np.nan)

    return lowest


def _surveyed_under(session, shown):
    """The ground as surveyed, hung from the ground shown: shown minus what the grading changed (the graded
    surfaces minus the surveyed, both the terrain's own), so the walls show fill and cut only where there was
    grading, not where the mesh shown and the surfaces differ by a hair (Draft's simplified mesh)."""
    from .ridge_core.sampling import GradeSampler

    grade = GradeSampler(session.project, session.sid)
    was = session.soils.surveyed_ground()
    tiny = 0.01 * 0.3048 / session.project.length_unit.metres

    def surveyed(xy):
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        zn = np.asarray(shown(xy), float)
        dz = np.asarray(grade.sample(xy), float) - np.asarray(was.sample(xy), float)
        dz = np.where(np.isfinite(dz) & (np.abs(dz) > tiny), dz, 0.0)
        return zn - dz

    return surveyed


TUCK_FT = 0.03  # the walls' tops this far under the terrain drawn
_FOOT: dict = {}
INSET_FT = 0.02  # the walls stand this far inside the terrain's edge, so its heights are read on it, never off it


def footprint(session):
    """(plan outline, lowest z), local: where the terrain meshes shown are, as one area with no holes (each mesh's
    upward faces' own edge, the seams between them closed), and the lowest point of anything they hold (their seam
    skirts hang down). 0.33.2 (Fen 261207: "Edges are peeling away in some areas"): in 0.33 the walls stood round
    the terrain's surfaces' boxes, out past where a ring of coarser terrain really ends, so there they stood
    alone, off the ground."""
    import shapely

    objs = _terrain_objects()
    key = tuple(sorted((o.name, o.data.name, o.data.as_pointer(), len(o.data.vertices), len(o.data.polygons))
                       for o in objs))  # fmt: skip
    if _FOOT.get("key") == key:
        return _FOOT["area"], _FOOT["floor"]
    sc, oh = session.scale, session.project.origin[2]
    ft = 0.3048 / session.project.length_unit.metres
    areas, floor = [], np.inf
    for o in objs:
        me = o.data
        if not len(me.polygons):
            continue
        m = np.array(o.matrix_world)
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = (co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]) / sc
        floor = min(floor, float(co[:, 2].min()) - oh)
        nrm = np.empty(len(me.polygons) * 3)
        me.polygons.foreach_get("normal", nrm)
        up = np.abs(nrm.reshape(-1, 3)[:, 2]) > 0.2  # (the surface, not its skirts)
        start = np.empty(len(me.polygons), np.int64)
        total = np.empty(len(me.polygons), np.int64)
        me.polygons.foreach_get("loop_start", start)
        me.polygons.foreach_get("loop_total", total)
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        a_list, b_list = [], []
        for n in np.unique(total[up]):
            sel = np.flatnonzero(up & (total == n))
            idx = start[sel, None] + np.arange(n)[None, :]
            vv = lv[idx]
            a_list.append(vv.ravel())
            b_list.append(np.roll(vv, -1, axis=1).ravel())
        if not a_list:
            continue
        a, b = np.concatenate(a_list), np.concatenate(b_list)
        # (0.63.0: each edge as one number, counted at once: np.unique over pairs was 7 s of a few Refreshes)
        edge = edges_once(np.column_stack([a, b]))  # (the surface's own edge: an edge only one upward face has)
        if not len(edge):
            continue
        lines = shapely.linestrings(co[edge][:, :, :2])
        area = shapely.build_area(shapely.union_all(lines))
        if not area.is_empty:
            areas.append(area.buffer(0))
    if not areas:
        _FOOT.update(key=key, area=None, floor=None)
        return None, None
    whole = shapely.union_all(areas).buffer(0.5 * ft).buffer(-0.5 * ft - INSET_FT * ft)  # (seams closed)
    parts = [shapely.Polygon(p.exterior) for p in shapely.get_parts(whole) if p.area > ft * ft]  # (no holes)
    area = shapely.union_all(parts) if parts else None
    _FOOT.update(key=key, area=area, floor=floor if np.isfinite(floor) else None)
    return _FOOT["area"], _FOOT["floor"]


def region(session):
    """What of the terrain is shown (local plan): all of it, or what the cutting section keeps."""
    import shapely

    from .ridge_core import soils

    whole, _floor = footprint(session)
    if whole is None or whole.is_empty:
        whole = soils.site_extent(session.project, session.sid)
    if whole is None or whole.is_empty:
        return None
    guid = getattr(getattr(session, "sections", None), "section_cutting", None)
    from . import section_solid, section_view

    if not section_solid.cutting(session):  # (0.44: the work area too)
        return whole
    if not section_view.is_cut(session):  # (0.33.3: the ground is cut only when the terrain is, never alone)
        return whole
    blks = section_solid.blocks(session, guid)
    if not blks:
        return whole
    x0, y0, x1, y1 = whole.bounds
    pad = (x1 - x0) + (y1 - y0) + 1.0
    big = shapely.box(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    keep = []
    sc = session.scale
    for blk in blks:
        poly = big
        for _side, (nx, ny, _nz, d) in blk:
            # n·p + d/sc >= 0 (local): the half-plane as a large polygon on its kept side
            n = np.array([nx, ny], float)
            if np.linalg.norm(n) < 1e-12:
                continue
            n = n / np.linalg.norm(n)
            dd = d / sc / max(np.hypot(nx, ny), 1e-12)
            c = -dd * n  # (a point on the line)
            t = np.array([-n[1], n[0]])
            far = pad * 4
            half = shapely.Polygon([c + t * far, c + t * far + n * far, c - t * far + n * far, c - t * far])
            poly = poly.intersection(half)
        keep.append(poly)
    # (the pieces of a bent line's blocks meet exactly on paper; a hair apart in numbers they left a slit between
    # them, walled on both sides: Fen 261207's "small gaps in the section cut lines". Closed by a hair's width.)
    hair = 0.01 * 0.3048 / session.project.length_unit.metres
    joined = shapely.union_all([k.buffer(hair, join_style="mitre") for k in keep]).buffer(-hair, join_style="mitre")
    return whole.intersection(joined).simplify(hair)  # (and no hair-thin spike where they meet)


def cut_planes(session) -> list:
    """The cutting section's planes in local plan: [(unit normal (2,), offset)] with n·p + offset = 0 on each
    (none when nothing is cut)."""
    guid = getattr(getattr(session, "sections", None), "section_cutting", None)
    from . import section_solid, section_view

    if not section_solid.cutting(session):
        return []
    if not section_view.is_cut(session):
        return []
    out = []
    sc = session.scale
    for blk in section_solid.blocks(session, guid):
        for _side, (nx, ny, _nz, d) in blk:
            ln = float(np.hypot(nx, ny))
            if ln < 1e-12:
                continue
            out.append((np.array([nx, ny], float) / ln, d / sc / ln))
    return out


SOLIDS_KEPT = 4  # ground solids kept (0.44): a few states' worth
_SOLIDS: dict = {}


def _stamp(session, reg, data_names: bool = True) -> str:
    """What the ground's solid is made from, and nothing else (0.50, Fen 261211: "the sides and bottom cap of the
    solid ground should basically never have to change unless section cut or work area'd ... certainly shouldn't
    refresh unless it needs to"): the region shown (the cut, the work area), the terrain meshes it hangs from
    (their keys change when they are graded or drawn again), the soils and their colors, Soils on or off and the
    earth's depth. It used to hold the count of every property written anywhere in the project and of every edit
    in the session, so renaming a plant, or a wall written again at Refresh, made the whole ground again (15 s on
    Site A)."""
    import shapely

    from .ridge_core import soils

    g = session.soils.soil_ground()
    h = hashlib.sha1()
    h.update(shapely.to_wkb(reg).hex().encode() if reg is not None else b"none")
    on = bool(getattr(getattr(session, "soils", None), "soils_on", True))
    h.update(repr((session.sid, on, earth_depth(session),
                   g.signature if g else None,
                   sorted(soils.custom_colours(session.project).items()),
                   tuple(sorted((o.data.name if data_names else "", len(o.data.vertices),
                                 str(o.get("ridge_view_key") or ""))
                                for o in _terrain_objects())))).encode())  # fmt: skip
    return h.hexdigest()


def earth_depth(session) -> float:
    """Terrain, Advanced: how deep the plain earth goes with Soils off (project units)."""
    return float(getattr(bpy.context.scene, "ridge_earth_depth", 3.0))


SKIRT_Z0 = "Ridge skirt z"  # on a terrain mesh's points: a seam skirt's lower point as the terrain made it (else nan)
SKIRT_REACH_FT = 10.0  # how far past the ground's edge a skirt's point still takes the ground's underside
SKIRTS_MOVED: list = []  # the terrain meshes whose skirts the last pass moved (the stage cuts them again: 0.58.0)


def _skirts_inside(session, solid, shown=None) -> int:
    """The terrain's seam skirts (short walls hung where finer terrain meets coarser, so no crack shows from above)
    ended at the ground's underside, inside the solid: 0.33.3 (Fen 261207, "ghost vertical planes are still below
    the surface"): some hung 12 ft, out under the ground. Returns how many points are raised.

    0.35: each skirt point's own height, as the terrain made it, is kept on the mesh (SKIRT_Z0) and every pass
    starts from that: raised to the underside as it is now, put back where the ground is deeper again or there is
    none, and never to within a hair of the terrain above it. 0.33.3 moved the points for good, so what one
    ground left behind stayed in the mesh (and in the .blend) whatever the ground became."""
    from . import section_solid
    from .ridge_core.background import MeshHeights

    under = []
    if solid is not None:
        under = [f for f, n in zip(solid.faces, solid.names, strict=True) if n == "Underside"]
    cap = MeshHeights(solid.verts, np.asarray(under, np.int64)) if under else None
    sc, oh = session.scale, session.project.origin[2]
    ft = 0.3048 / session.project.length_unit.metres
    n = 0
    for o in _terrain_objects():
        me = o.data
        if not len(me.polygons):
            continue
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        m = np.array(o.matrix_world)
        inv = np.linalg.inv(m)
        att = me.attributes.get(SKIRT_Z0)
        if att is None:
            nrm = np.empty(len(me.polygons) * 3)
            me.polygons.foreach_get("normal", nrm)
            up = np.abs(nrm.reshape(-1, 3)[:, 2]) > 0.2
            z0 = np.full(len(me.vertices), np.nan)
            if not up.all():
                total = np.empty(len(me.polygons), np.int64)
                me.polygons.foreach_get("loop_total", total)
                lv = np.empty(len(me.loops), np.int64)
                me.loops.foreach_get("vertex_index", lv)
                on_top = np.zeros(len(me.vertices), bool)
                on_top[lv[np.repeat(up, total)]] = True
                low = np.flatnonzero(~on_top)  # (a skirt's lower points: no upward face has them)
                z0[low] = (co[low] @ m[:3, :3].T + m[:3, 3])[:, 2]
            att = me.attributes.new(SKIRT_Z0, "FLOAT", "POINT")
            att.data.foreach_set("value", z0.astype(np.float32))
        else:
            z0 = np.empty(len(me.vertices), np.float32)
            att.data.foreach_get("value", z0)
            z0 = z0.astype(float)
        low = np.flatnonzero(np.isfinite(z0))
        if not len(low):
            continue
        world = co[low] @ m[:3, :3].T + m[:3, 3]
        want = z0[low].copy()
        if cap is not None:
            # (0.58.0: a point just past the edge of a section's ground takes the height at its edge: the cut
            # through the skirt there falls between two raised points, not half way down to where it hung)
            z_cap = (cap.nearby(world[:, :2] / sc, SKIRT_REACH_FT * ft) + oh + 0.01 * ft) * sc
            want = np.where(np.isfinite(z_cap), np.maximum(want, z_cap), want)
        if shown is not None:  # (never up to the terrain above it: a skirt is under the surface, or it is a fin)
            top = (np.asarray(shown(world[:, :2] / sc), float) + oh - 0.05 * ft) * sc
            want = np.where(np.isfinite(top), np.minimum(want, top), want)
        move = np.abs(world[:, 2] - want) > 1e-6
        n += int((want > z0[low] + 1e-6).sum())
        if not move.any():
            continue
        world[move, 2] = want[move]
        co[low[move]] = world[move] @ inv[:3, :3].T + inv[:3, 3]
        me.vertices.foreach_set("co", co.ravel())
        me.update()
        section_solid._READ.pop(o.name, None)  # (its points changed: read again at the next cut)
        SKIRTS_MOVED.append(o.name)
    return n


def _mine(kind) -> list:
    return [o for o in bpy.data.objects if o.get(KIND) == kind]


def clear() -> None:
    from . import linestyle, soil_view

    for o in _mine(GROUND):
        soil_view._remove(o)
    for o in _mine(WATER):
        linestyle.remove(o)
    _LAST.clear()


def show(session) -> object | None:
    """The ground's solid as the view is now. 0.35: drawn by the ground stage, with the cut and the soils, in its
    one order (stage.py); this asks for that."""
    from . import stage

    stage.update(session)
    return next(iter(_mine(GROUND)), None)


def _draw(session):
    """The stage's own step (stage.py): the solid made, or kept when nothing it depends on changed. What goes
    wrong is the stage's to say."""
    return _show(session)


def _show(session):
    from . import display, linestyle, soil_view, view
    from .ridge_core import ground_solid

    if session.project is None:
        clear()
        return None
    if not _terrain_objects() and not _mine(GROUND):
        # 0.50: no terrain drawn yet and no ground to keep in step (a project being opened: the switches are read
        # before the view is built). It used to be made from the site's outline on the terrain's surfaces and
        # thrown away a moment later when the terrain was drawn: 4 to 20 s of opening Site A.
        return None
    reg = region(session)
    key = _stamp(session, reg)
    old = next(iter(_mine(GROUND)), None)
    if old is not None and _LAST.get("key") == key:
        return old
    col = view.collection("group:terrain")
    g = session.soils.soil_ground()
    drawn = _shown_ground(session)
    hair = TUCK_FT * 0.3048 / session.project.length_unit.metres

    planes = cut_planes(session)
    tol = 0.02 * 0.3048 / session.project.length_unit.metres

    def on_cut(xy):  # points on a section's cut planes (local plan)
        xy = np.asarray(xy, float)[:, :2]
        out = np.zeros(len(xy), bool)
        for n, off in planes:
            out |= np.abs(xy @ n + off) < tol
        return out

    def shown(xy):  # (0.34, Fen 261207: "the wall ... on the far side ... shows through the top of the terrain": the
        # walls' tops tucked a hair under the terrain drawn; ground_solid keeps them under it between their points;
        # on a section's cut the soil meets the terrain's cut line exactly)
        z = np.asarray(drawn(xy), float)
        return z - np.where(on_cut(xy), 0.0, hair) if planes else z - hair

    # 0.44 (Fen 261210: "takes about 20 seconds to switch between design states"): half of it was this solid, worked
    # out again on every switch; the last few are kept, by what they depend on, so going back to a state is quick
    skey = _stamp(session, reg, data_names=False)
    solid = _SOLIDS.get(skey)
    if solid is None:
        surveyed = _surveyed_under(session, shown) if g else shown
        solid = ground_solid.build(session.project, reg, surveyed, shown, g, earth=earth_depth(session),
                                   lowest=_lowest(session), exact=on_cut if planes else None)  # fmt: skip
        _SOLIDS[skey] = solid
        while len(_SOLIDS) > SOLIDS_KEPT:
            _SOLIDS.pop(next(iter(_SOLIDS)))
    else:
        _SOLIDS[skey] = _SOLIDS.pop(skey)  # (the most recent last)
    for o in _mine(WATER):
        linestyle.remove(o)
    try:
        _skirts_inside(session, None if solid.empty else solid, drawn)
    except Exception as e:  # never silently
        ridge_log.caught(e, "keeping the terrain's seam skirts inside the ground")
    if solid.empty or col is None:
        if old is not None:
            soil_view._remove(old)
        _LAST["key"] = key
        return None
    sc, oh = session.scale, session.project.origin[2]
    verts = ((solid.verts + (0.0, 0.0, oh)) * sc).tolist()
    obj = soil_view._mesh_object(session, "Ground", GROUND, verts, [], solid.faces, col, key, old=old)
    obj.hide_select = True
    me = obj.data
    order = list(solid.colours)
    me.materials.clear()
    for label in order:
        me.materials.append(display._material(f"Ridge soil: {label}", colour=(*solid.colours[label], 1.0),
                                              recolour=True))  # fmt: skip
    me.polygons.foreach_set("material_index", np.array([order.index(n) for n in solid.names], np.int32))
    me.update()
    if solid.water:
        lines = [np.array([a, b], float) for a, b in solid.water]
        linestyle.lines(session, "Ground: water table", "water_table", col, polylines=lines, ground=False,
                        tag={KIND: WATER})  # fmt: skip
    _LAST["key"] = key
    return obj
