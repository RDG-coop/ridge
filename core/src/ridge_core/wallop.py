"""The Retaining Wall operation (0.45, Fen 261210 14:42/14:51: a wall between two terrain operations whose limits of
grading overlap, the Pickleball pad A1 and the path L1).

A retaining wall is an Alignment whose Use is "Retaining wall" (grading.params "Role" = "wall"): drawn, moved and
given vertices and stations as any Alignment, in both apps. It grades nothing of its own. It divides its neighbors:

* **its neighbors**: the other Areas and Alignments shown whose limit of grading reaches the wall's line, each on the
  side of the wall its base is on.
* **each side keeps its own grade**: across the wall's length (not beyond its ends), every point is graded by the
  operations on its side only, from the phase's starting terrain, in the list's order. So each side's slope stops at
  the wall instead of running over the other's.
* **its top and foot are inherited**: the higher side's grade at the wall is its top (plus its cap), the lower's its
  foot, point by point, so the face that shows is on the lower side wherever that is (it changes sides along the wall
  when the grades cross).
* **the wall itself**: an IfcWall of its thickness, written with the others at Refresh (retaining.write_bodies),
  listed under Hardscape.

0.48 (Fen 261211: "build those retaining wall features now so the retaining wall system is fully built"), as agreed
on 261210 14:51:

* **a station sets its top or its foot** (true elevations, typed in its rows; gray when inherited): the retained
  ground at the wall's back, the ground at its face. Between stations the difference from the neighbors' grade runs
  straight; past the first and last station it holds. That side's ground meets its own grade again within *Meets
  grade within* (WallBlend, 10 ft) of the wall.
* **a station sets the face** from there on: Automatic (the lower side, flipping where the grades cross), or Left
  or Right (the wall built only where that side is the lower: no flipping back and forth).
* **each end**: Steps down (the retained ground ramps down to the foot over the end's length, the wall's top
  stepping down above it by the Step height), Tapers inside its length (the same, its top following the ground), or
  Tapers past its end (the wall carries on beyond its drawn end and ramps down there, keeping its full height for
  its drawn length).
* a wall drawn across an operation's base is said: it changes nothing inside a base (move it to the base's edge).

Never silently: a wall with nothing on one side, or before its neighbors in the list, says so.

0.54 (Fen 261212, after testing on Site A: "the top and the bottom of the wall should act like TIN break
lines ... between the upper and lower operations"). How the wall changes the terrain was built again:

* **its two faces are break lines cut into the terrain** (`_tile_with_breaks`): the back face at the retained
  ground, the front face at the foot, the wall's thickness apart. Until 0.54 the wall only re-heighted the
  terrain's own points, so the drop was smeared over the triangles that straddled it (a slope into the back of
  the wall, another at its foot).
* **it starts from the terrain as graded so far** and changes only a band beside it (`Shape.ground`): from each
  face straight across to the nearest base of a neighbor on that side (a ruled surface, as a TIN between the two
  lines), or, where there is no base, back to the ground as it was within *Meets grade within*. Until 0.54 every
  point within 150 ft was graded again from the starting terrain by the operations counted on its side; an
  operation that wrapped round to the other side was lost there (the jagged bump far from the wall).
* **Top offset and Foot offset**: the whole wall's top and foot moved up or down from what they inherit, the
  ground behind and in front with them. A station's own top or foot still sets it there.
* **the ground never steps**: an end ramps; only the wall's top steps, where an end "Steps down". New walls
  taper inside their length.
* **no wall where there is nothing to retain** (the two sides within `MIN_RISE_FT`): the body stops there.

0.57.0 (Fen 261213: "Freestanding ... would be needed if there are no operations above or below to work off of";
"the top comes first"; "I could theoretically draw a retaining wall on flat ground at 5' high and it would fill
behind the wall"). **Type** (`WallType`): To neighboring operations (all of the above), or **Freestanding**, the same
wall on the same machinery (`Shape`) with its heights its own:

* **it retains one side** (`WallRetains`): left, right, or Automatic (the side where the ground is higher along it);
* **its top first** (`WallFreeTop`): following the ground behind it plus a height, at the line's heights as drawn, or
  even from a top at its start to a top at its end; a station's own top still sets it there (by stations). The
  retained ground is the top less the cap;
* **its foot**: the ground in front of it, up or down by the foot offset (a station's own foot still sets it);
* **behind it and in front**: a bench of a width and a slope (% up or down away from the wall), then the ground runs
  to the ground as it was at a slope (1 in this, up or down: a cut or a fill);
* it holds back no operation and needs no neighbor; its heights are read from the phase's starting terrain."""

from __future__ import annotations

import numpy as np
import shapely

from . import log
from .wallshape import (  # noqa: F401  (the wall's shape, still reached as wallop.X)
    BASE_EDGE_FT,
    BASIC_BENCH,
    BELOW_GROUND_KEYS,
    ENDS,
    FACES,
    FADE_FT,
    FREE_TOPS,
    GRADES,
    HEIGHTS,
    MIN_RISE_FT,
    OPTION_KEYS,
    OWN_KEYS,
    REACH_FT,
    REFINE_ROUNDS,
    REFINE_TOL_FT,
    RETAINS,
    SHADOW_FT,
    SIGNATURE,
    SINCE_059,
    SOLID_KEYS,
    STEP_TOL_FT,
    TEXT_KEYS,
    TOPS,
    TYPES,
    WALL_DEFAULTS,
    Pin,
    Plan,
    Shape,
    _frame_points,
    _ft,
    at_station,
    bench_profile_z,
    benches,
    curve_top,
    drawn_top,
    extended,
    faces,
    free_top,
    is_wall,
    line_of,
    neighbors,
    pins,
    plan,
    problems,
    profile_lines,
    reach,
    retained_side,
    settings,
    signature,
    solid,
    tops,
    unloop,
)

GRID_FT = 2.0  # beside a wall the mesh has a point at least every this far (feet), where the wall changes the ground
FREE_GRID_FT = 1.0  # ... beside a Freestanding wall (0.57.0: its slopes bend along its ends and corners, measured)


def _tile_with_breaks(before, box, shape: Shape, spacing: float):
    """A tile with the wall's outline cut into it as break lines (as rails.exact_tile cuts an operation's
    rails): the tile's own points kept (all of those on its edge; none inside the footprint), the outline's
    points added, no triangle across the outline; and points of its own added beside the wall where its
    triangles, made for the ground as it was, are too coarse for the ground as it is now (a pad's few big
    triangles cannot ramp down along the wall's end). Returns (the tile, the tile's own points re-heighted:
    for cut and fill counted per cell as always)."""
    from .rails import EDGE_SNAP, _ground_at, _on_box, _weld
    from .sampling import TinSampler
    from .terrain import Tin, _ccw
    from .tin import _cdt, _cdt_dropping

    pts = before.points
    xy = pts[:, :2]
    grid = Tin(np.column_stack([xy, shape.ground(xy, pts[:, 2])]), before.triangles.copy(), None)
    foot = shape.footprint
    ground_before = TinSampler(before).sample
    on_edge = shapely.distance(box.exterior, shapely.points(xy)) < EDGE_SNAP
    inside = shapely.contains_xy(foot.buffer(1e-6), xy[:, 0], xy[:, 1]) & ~on_edge
    base_xy = xy[~inside]
    new_xy, new_edges = [], []
    if foot.intersects(box):
        ring = shapely.segmentize(foot.exterior, 1.0 * shape.ft)
        clipped = shapely.intersection(ring, box)
        for part in shapely.get_parts(shapely.line_merge(clipped) if not clipped.is_empty else clipped):
            if part.geom_type != "LineString" or part.length < 1e-6:
                continue
            c = np.round(np.asarray(part.coords)[:, :2], 6)
            first = sum(len(q) for q in new_xy)
            new_xy.append(c)
            new_edges += [(first + i, first + i + 1) for i in range(len(c) - 1)]
    # 0.59.0 (Fen 261213: Relative grades "undermines the grading of the pathway above"): each base's edge near the
    # wall a break line too, so no triangle runs from the wall's slope into a base (on his file one did, from a point
    # 0.2 ft outside the path's edge, and pulled the path's edge down 0.15 ft)
    near_box = shape.zone.intersection(box)
    base_edges = None
    n_ring = len(new_edges)  # (the wall's outline's edges; the bases' after them)
    if shape.ops and not near_box.is_empty:
        # (all of them noded together: where two bases' edges cross there is a point of both, or the triangulation
        # cannot resolve the crossing; measured: a tile of Site A graded coarsely for it)
        edges_ = [shapely.intersection(shapely.segmentize(b.boundary, 1.0 * shape.ft), near_box) for _o, _d, b in
                  shape.ops]  # fmt: skip
        base_edges = shapely.difference(shapely.union_all([e for e in edges_ if not e.is_empty]),
                                        foot.buffer(0.05 * shape.ft))  # fmt: skip
        # (and a point of the tile's own lying on one of them a point of it: a constraint passing through a vertex
        # it doesn't have is a crossing the triangulation can't resolve, measured on Site A)
        if not base_edges.is_empty:
            on = base_xy[shapely.distance(base_edges, shapely.points(base_xy)) < 1e-3]
            if len(on):
                base_edges = shapely.snap(base_edges, shapely.multipoints(on), 1e-3)
        merged = shapely.line_merge(base_edges) if base_edges.geom_type.startswith("Multi") else base_edges
        for part in shapely.get_parts(merged):
            if part.geom_type != "LineString" or part.length < 1e-6:
                continue
            c = np.round(np.asarray(part.coords)[:, :2], 6)
            first = sum(len(q) for q in new_xy)
            new_xy.append(c)
            new_edges += [(first + i, first + i + 1) for i in range(len(c) - 1)]
    extra = np.vstack(new_xy) if new_xy else np.zeros((0, 2))
    raw_edges = np.array(new_edges, np.int64) + len(base_xy) if new_edges else np.zeros((0, 2), np.int64)
    # the tile's own edges stay edges (all that do not pass through the wall): they are its operations' rails and
    # bases, and a tile triangulated afresh from its points alone would lay its triangles across them (the ground
    # changed 47 ft from the wall in the test, and a pad's edge was no longer an edge of the mesh)
    t = before.triangles[before.visible] if hasattr(before, "visible") else before.triangles
    own = np.unique(np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
    renumber = -np.ones(len(xy), np.int64)
    renumber[~inside] = np.arange(len(base_xy))
    own = renumber[own]
    own = own[(own >= 0).all(axis=1)]
    if len(own) and foot.intersects(box):
        clear = ~shapely.intersects(shapely.linestrings(np.stack([base_xy[own[:, 0]], base_xy[own[:, 1]]], axis=1)),
                                    foot.buffer(1e-3))  # fmt: skip
        own = own[clear]
    if len(own):
        # ... and not where the wall changes the ground along them (0.56): such an edge was a held-back slope's
        # triangle, running from rail to rail across the ground the wall now shapes; kept, it cut the new points
        # into slivers (a 7 ft sliver across a 1 in 3 slope in the test). A base the wall carries the ground to
        # is unchanged along itself, and stays.
        # (an end the wall moved settles it; a short edge between two unmoved ends is the grid's own; only the long
        # ones are looked along, which keeps this to a handful of points: each costs a regrade of the held sides)
        tol = REFINE_TOL_FT * shape.ft
        moved_pt = (np.abs(grid.points[:, 2] - pts[:, 2]) > tol)[~inside]
        ends_moved = moved_pt[own[:, 0]] | moved_pt[own[:, 1]]
        a0, b0 = base_xy[own[:, 0]], base_xy[own[:, 1]]
        length = np.hypot(*(b0 - a0).T)
        look = np.flatnonzero(~ends_moved & (length > 1.5 * spacing))
        if len(look):
            seg = shapely.linestrings(np.stack([a0[look], b0[look]], axis=1))
            look = look[shapely.intersects(seg, shape.zone)]
        changed = np.zeros(len(own), bool)
        if len(look):
            fr = np.linspace(0.0, 1.0, 9)[1:-1][None, :, None]
            along = (a0[look][:, None, :] + (b0[look] - a0[look])[:, None, :] * fr).reshape(-1, 2)
            g0 = np.asarray(ground_before(along), float)
            fin = np.isfinite(g0)
            dz = np.zeros(len(along))
            if fin.any():
                dz[fin] = np.abs(shape.ground(along[fin], g0[fin]) - g0[fin])
            changed[look] = (dz.reshape(-1, 7) > tol).any(axis=1)
        own = own[~(ends_moved | changed)]
    if len(own) and base_edges is not None and not base_edges.is_empty:
        # (a tile edge lying along a base's edge, the base's own rail: the base's edge takes its place; two
        # overlapping constraints with different points are a crossing the triangulation can't resolve)
        a_on = shapely.distance(base_edges, shapely.points(base_xy[own[:, 0]])) < 1e-3
        b_on = shapely.distance(base_edges, shapely.points(base_xy[own[:, 1]])) < 1e-3
        own = own[~(a_on & b_on)]
    is_base = np.zeros(len(raw_edges), bool)
    is_base[n_ring:] = True
    if len(own):
        is_base = np.concatenate([np.zeros(len(own), bool), is_base])
    raw_edges = np.vstack([own, raw_edges]) if len(own) else raw_edges

    def mesh(more=None):
        allxy = _on_box(np.vstack([base_xy, extra] + ([more] if more is not None and len(more) else [])), box)
        _u, first, inv = np.unique(np.round(allxy, 3), axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        uxy = allxy[np.sort(first)]
        order = np.argsort(first)
        rank = np.empty(len(order), np.int64)
        rank[order] = np.arange(len(order))
        edges = rank[inv[raw_edges]] if len(raw_edges) else raw_edges
        keep = edges[:, 0] != edges[:, 1] if len(edges) else np.zeros(0, bool)
        edges, base = (edges[keep], is_base[keep]) if len(edges) else (edges, is_base[:0])
        try:
            v, tri = _cdt_dropping(uxy, edges)  # (0.67.0: only a piece that can't be resolved left out)
        except RuntimeError as e:  # (a base's edge crossing another edge where it can't be resolved: its points
            # alone there, said in the log)
            log.caught(e, f"retaining wall {shape.el.Name}: the bases' edges kept as points only in a tile")
            v, tri = _cdt(uxy, edges[~base])
        v, tri = _weld(np.asarray(v, float)[:, :2], np.asarray(tri, np.int64))
        z = shape.ground(v, _ground_at(v, ground_before, pts, box))
        on_ring = shapely.distance(foot.exterior, shapely.points(v)) < 2e-3
        if on_ring.any():  # (a point of the outline: its face's height, whichever side the arithmetic put it on)
            there = np.interp(shape.faces_at(v[on_ring])[0], shape.d, shape.there) > 0.5
            past = shape.past_end(v[on_ring]) > 1e-9
            z[on_ring] = np.where(there & ~past, shape.ring_heights(v[on_ring]), z[on_ring])
        return v, tri, z

    # candidates for points of its own: a grid at the terrain's own spacing (no coarser than 2 ft: a wall's
    # tapers and slopes are a few feet long, whatever the survey's cells are), beside the wall, off the tile's edge
    spacing = min(spacing, (FREE_GRID_FT if shape.free else GRID_FT) * shape.ft)
    x0, y0, x1, y1 = box.bounds
    gx = np.arange(np.ceil(x0 / spacing) * spacing, x1, spacing)
    gy = np.arange(np.ceil(y0 / spacing) * spacing, y1, spacing)
    cand = np.array([(x, y) for y in gy for x in gx]) if len(gx) and len(gy) else np.zeros((0, 2))
    if len(cand):
        near = shapely.distance(shape.zone, shapely.points(cand)) < 1e-9
        off_edge = shapely.distance(box.exterior, shapely.points(cand)) > 10 * EDGE_SNAP
        out_of_wall = ~shapely.contains_xy(foot.buffer(0.05 * shape.ft), cand[:, 0], cand[:, 1])
        cand = cand[near & off_edge & out_of_wall]
    # and where the square lines out from the wall meet their first base: the ruled surface from the wall's face
    # ends there, in a crease the mesh must have points on (a later operation's mesh may have left none)
    creases = []
    for f in shape.first.values():
        met = np.isfinite(f["far"])
        if met.any():
            c = f["face"][met] + f["out"][met] * f["far"][met][:, None]
            inside_box = shapely.contains_xy(box, c[:, 0], c[:, 1])
            c = c[inside_box]
            creases.append(c[shapely.distance(box.exterior, shapely.points(c)) > 10 * EDGE_SNAP])
    if shape.free:
        creases += [c[shapely.contains_xy(box, c[:, 0], c[:, 1])] for c in shape.free_creases()]
        creases = [c[shapely.distance(box.exterior, shapely.points(c)) > 10 * EDGE_SNAP] for c in creases]
    crease = np.vstack(creases) if creases else np.zeros((0, 2))
    if not len(extra) and not len(cand):
        return grid, grid
    v, tri, z = mesh()
    if len(crease) and len(tri):  # (only where the tile as it is misses the ground wanted there)
        g0 = np.asarray(ground_before(crease), float)
        got = TinSampler(Tin(np.column_stack([v, z]), np.asarray(tri, np.int64), None)).sample(crease)
        want = shape.ground(crease, g0)
        crease = crease[np.isfinite(g0) & np.isfinite(got) & (np.abs(got - want) > REFINE_TOL_FT * shape.ft / 2)]
    # round each end of the wall, rings of points: the end is one point where the two sides meet, and without
    # them every triangle beside it ran to that point
    rings = []
    radii = (1.0, 2.0, 3.5, 5.5, 8.0)
    if shape.free:  # (0.57.0: round a Freestanding wall's ends its benches and slopes meet: closer, and further out)
        radii = tuple(np.arange(0.5, 16.1, 0.75))
    for end, back in ((shape.line[0], shape.line[1]), (shape.line[-1], shape.line[-2])):
        u = end - back
        u = u / max(float(np.hypot(*u)), 1e-12)
        for r in radii:
            for a in np.radians(np.arange(-150.0, 151.0, 15.0 if shape.free else 30.0)):
                way = np.array([u[0] * np.cos(a) - u[1] * np.sin(a), u[0] * np.sin(a) + u[1] * np.cos(a)])
                rings.append(end + way * (r * shape.ft))
    ring_pts = np.array(rings)
    ring_pts = ring_pts[shapely.contains_xy(box, ring_pts[:, 0], ring_pts[:, 1])]
    if len(ring_pts):
        ring_pts = ring_pts[shapely.distance(box.exterior, shapely.points(ring_pts)) > 10 * EDGE_SNAP]
    if len(ring_pts):
        ring_pts = ring_pts[~shapely.contains_xy(foot.buffer(0.05 * shape.ft), ring_pts[:, 0], ring_pts[:, 1])]
    if len(ring_pts):
        cand = np.vstack([cand, ring_pts]) if len(cand) else ring_pts
    if len(crease):
        cand = np.vstack([crease, cand]) if len(cand) else crease
    if len(cand) and len(tri):
        g0 = np.asarray(ground_before(cand), float)
        ok = np.isfinite(g0)
        cand, g0 = cand[ok], g0[ok]
        want = shape.ground(cand, g0)
        add = np.zeros(len(cand), bool)
        add[: len(crease)] = True
        # every one of the terrain's own grid points where the wall changes the ground, not only where the tile's
        # triangles are far off (0.56, Fen 261212: "Any ideas on how to make the mesh more well formed?": with
        # only the worst points added the band beside the wall was long thin triangles from the wall's face to
        # whatever point lay beyond)
        moved = np.abs(want - g0) > REFINE_TOL_FT * shape.ft
        add |= moved
        if moved.any() and not moved.all():
            # ... and the grid points just round them, which the wall leaves as they were: where the wall's
            # grading runs out the mesh must have points too, or the last changed point's triangles run on to
            # whatever point of the tile lies beyond (a pad's far corner), dragging the change with them
            tree = shapely.STRtree(shapely.points(cand[moved]))
            still = np.flatnonzero(~moved)
            hit = tree.query(shapely.points(cand[still]), predicate="dwithin", distance=1.6 * spacing)
            add[still[np.unique(hit[0])]] = True
        if add.any():
            v, tri, z = mesh(cand[add])
        for _round in range(REFINE_ROUNDS):
            got = TinSampler(Tin(np.column_stack([v, z]), np.asarray(tri, np.int64), None)).sample(cand)
            off = np.abs(got - want)
            worse = np.isfinite(off) & (off > REFINE_TOL_FT * shape.ft) & ~add
            if not worse.any():
                break
            add |= worse
            v, tri, z = mesh(cand[add])
        if not len(extra) and not add.any():
            return grid, grid  # (its own triangles do: only their heights change)
    out = Tin(np.column_stack([v, z]), _ccw(np.column_stack([v, z]), np.asarray(tri, np.int64)), None)
    return out, grid


def apply(run, el) -> None:
    """The wall's two faces cut into the terrain as break lines, at the retained ground and at the foot; the
    ground beside it from each face straight across to its neighbors' bases (0.54)."""
    from .sampling import TinSampler
    from .terrain import Tin

    p = run.project
    # the phase's starting terrain, each side's own grade read from it: between the DEM's cells, as the wall's own
    # body reads it (`solid`), so the wall and the ground it stands in are worked out from the same heights (and
    # several times faster than looking each point up among the triangles: 3.5 of 6.8 s on Site A)
    start = run.start.cell_ground()
    free = settings(p, el)["type"] == "free"
    nb = {"left": [], "right": []} if free else neighbors(p, el, run.sid, start)
    if not free and not nb["left"] and not nb["right"]:
        run.record(el, note="Nothing on either side to divide: draw it between the operations it divides")
        return
    shape = Shape(p, el, run.sid, start, nb, steps=run.steps)
    said = problems(p, el, run.sid)
    as_points = 0
    changes = []  # (xy, z before, z after) of each tile's own points: for the diagnostics' line
    spacing = float(np.sqrt(run.start.cell_area()))
    for key in run.keys():
        box = run.start.box(key)
        if not shape.zone.intersects(box):
            continue
        before = run.before(key)
        xy, z0 = before.points[:, :2], before.points[:, 2]
        # the tile's own square, from its own points as an operation's exact tile takes it (0.56: the starting
        # terrain's "box" is a loose one, 5 % of a tile wider; the wall's outline was cut to that, so a wall near a
        # tile's edge left a fan of triangles hanging past the edge, over its neighbour: seen past a wall's end
        # in the test, the ground 1.4 ft off for 5 ft)
        box = shapely.box(*xy.min(axis=0), *xy.max(axis=0))
        try:
            tile, grid = _tile_with_breaks(before, box, shape, spacing)
        except Exception as e:  # (this tile's own triangles re-heighted, said beside the wall and in the log)
            log.caught(e, f"retaining wall {el.Name}: cutting its faces into tile {key}")
            as_points += bool(shape.footprint.intersects(box))
            z1 = shape.ground(xy, z0)
            tile = grid = Tin(np.column_stack([xy, z1]), before.triangles.copy(), None)
        changes.append((xy, z0, grid.points[:, 2]))
        if tile is grid:
            if (np.abs(grid.points[:, 2] - z0) > 1e-3).any():
                run.replace(key, grid, source=el, before=before)
        else:
            run.replace(key, tile, source=el, before=before, recorded=grid)
        # (0.79.0) the ground it shapes in this tile, where its cut and fill are measured: its own zone and round
        # every point of the tile it made that stands off the ground as it was
        made = tile.points
        off = np.abs(made[:, 2] - TinSampler(before).sample(made[:, :2])) > 1e-3
        if off.any():
            run.where(el, shapely.union(shape.zone, shapely.multipoints(made[off, :2]).buffer(2.0 * shape.ft)))
    if as_points:
        said.append(f"Its faces could not be cut into {as_points} terrain tile(s): the ground slopes across the "
                    "wall there (see Advanced, Copy diagnostics)")  # fmt: skip
    run.record(el, note="; ".join(said) if said else "")
    from . import diagnostics

    diagnostics.wall_graded(el, shape, changes)  # (0.56.3: one line in the rolling diagnostics)
