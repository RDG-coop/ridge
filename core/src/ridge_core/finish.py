"""Graded ground meshed once (0.85.0; Fen 261217, screenshots of Site A in Draft and Exact: "we're still getting a ton
of that heavy fan triangulation where the terrain operations are happening"; "if we can add the options as pulldowns
... so that I can trial them side by side").

Each operation cuts its lines into the ground the one before it left, a point about every foot along every rail, and
the hardscape's edges are cut in after them: a flat court of 3,600 sq ft is 433 triangles, a straight path a ladder
of rungs, and where a dense edge faces a sparse one the triangles are slivers. Measured on Site A (Exact, Quality
TIN): flat faces hold a tenth of the graded triangles and more than half of the slivers.

This is a last pass over the ground a phase's operations (and the hardscape's edges) left, with Terrain Precision's
**Graded ground** set to "Meshed once" (`terrain_display.graded_ground`); "Cumulative meshing" (0.90.0) is the ground
as until 0.85, and the default. The operations themselves read and write the ground as they always did, so nothing
they grade (a retaining wall's sides) can move:

1. the tiles the operations changed are taken together, each connected group as one mesh, across the tile lines;
2. its **flat faces** are found: triangles in one plane within the tolerance (grown from the largest, each against
   its seed's plane, so a face never drifts);
3. the **edges between faces** (and the tile lines, and the group's outline) are thinned to where they bend: by the
   tolerance in height, by `FLAT_TOL_FT` in plan (a design's edge stays where it was drawn, so the paving on it
   still meets the ground); a point inside a flat face is dropped;
4. the group is triangulated once, those edges fixed (`tin._cdt`), and handed back tile by tile (no triangle crosses
   a tile line: the lines are among the fixed edges, with points only where something meets them).

The tolerance is the project area's own, of the mode in use (`tolerance`; Fen 261217: "we're at a landscape scale
... a say 2" or 0.2' tolerance in the terrain [is] totally fine"): Draft and Exact differ here by that alone. On
ground an operation shaped (`run.regions`) it is `DESIGN_TOL_FT`: a wall's low end, a swale's line, a curb's reveal
are smaller than the ground's tolerance, and are the design (measured on the wall bench: with the ground's
tolerance everywhere the ground at the wall's faces stood 0.12 ft off them). Every
point kept keeps its height, and a point dropped lay within the tolerance of the face or edge it was on. Checked
each time: where the new mesh is further than the tolerance from the old at any point the old one had, that group is
left as it was, and the report says so (never silently).

No scipy; nothing here is stored but the tiles themselves.
"""

from __future__ import annotations

import numpy as np

from . import log

FLAT_TOL_FT = 0.02  # how far a point may be from a line in plan to count as on it (and the least tolerance in height)
DESIGN_TOL_FT = 0.03  # the tolerance in height on ground an operation shaped (a wall's low end, a swale's line, a
# curb's reveal are smaller than the ground's tolerance, and are the design)
MIN_ANGLE = 15.0  # "Meshed once, quality": a triangle with an angle under this is given a point (0.86.0)
SHORTEST_FT = 1.0  # ... but no edge shorter than this is made for it
ROUNDS = 6
MORE = 0.25  # ... and at most this many more points than the mesh had, as a part of them
DECIMALS = 3  # (as stored: terrain.COORD_DECIMALS)


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def _groups(keys) -> list:
    """Tile keys in connected groups (tiles sharing a side), each sorted."""
    left, out = set(map(tuple, keys)), []
    while left:
        todo, group = [min(left)], set()
        left.discard(todo[0])
        while todo:
            i, j = todo.pop()
            group.add((i, j))
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if n in left:
                    left.discard(n)
                    todo.append(n)
        out.append(sorted(group))
    return sorted(out)


def _merged(tins) -> tuple:
    """Several tiles as one mesh: (points (n, 3), triangles (m, 3), which tile each triangle is of), points welded
    as stored."""
    vs, ts, own, n = [], [], [], 0
    for k, t in enumerate(tins):
        vs.append(np.asarray(t.points, float))
        ts.append(np.asarray(t.triangles, np.int64) + n)
        own.append(np.full(len(t.triangles), k, np.int64))
        n += len(t.points)
    v, t, own = np.vstack(vs), np.vstack(ts), np.concatenate(own)
    _u, first, inv = np.unique(np.round(v[:, :2], DECIMALS), axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    v, t = v[first[order]], rank[inv.ravel()][t]
    ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    return v, t[ok], own[ok]


def _edges(tri) -> dict:
    """{(a, b) a < b: [triangle indices]}"""
    out = {}
    for ti, (a, b, c) in enumerate(tri.tolist()):
        for e in ((a, b) if a < b else (b, a), (b, c) if b < c else (c, b), (a, c) if a < c else (c, a)):
            out.setdefault(e, []).append(ti)
    return out


def _plane(pts):
    """z = a x + b y + c fitted to (n, 3) points (least squares, about their middle): (a, b, c)."""
    m = pts.mean(axis=0)
    q = pts - m
    try:
        (a, b), *_ = np.linalg.lstsq(q[:, :2], q[:, 2], rcond=None)
    except np.linalg.LinAlgError:
        a = b = 0.0
    return float(a), float(b), float(m[2] - a * m[0] - b * m[1])


def flat_faces(v, tri, tol, edges=None) -> np.ndarray:
    """A face number per triangle: triangles whose points are all within tol (in height; one number, or one for each
    triangle) of one plane share one; a triangle alone has its own. Grown from the largest triangle outward; the
    plane is fitted again to the face as it grows (ground that wanders a little about a plane is one face, which
    one triangle's own plane, tilted by that wander, would not tell), and at the end every triangle is held against
    the face's final plane: one outside it is let go, to start or join another face. So a face never drifts: all of
    it is within tol of its plane."""
    edges = _edges(tri) if edges is None else edges
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    nbr = [[] for _ in range(len(tri))]
    for ts in edges.values():
        if len(ts) == 2:
            nbr[ts[0]].append(ts[1])
            nbr[ts[1]].append(ts[0])
    face = np.full(len(tri), -1, np.int64)
    tol = np.broadcast_to(np.asarray(tol, float), (len(tri),))
    upright = np.abs(n[:, 2]) < 1e-6 * np.maximum(ln, 1e-12)  # (no height at a place: never part of a face)

    def off(plane, ts):
        q = v[tri[ts]]
        return np.abs(q[..., 2] - (plane[0] * q[..., 0] + plane[1] * q[..., 1] + plane[2])).max(axis=-1)

    def grow(seed, refit):
        mine = [seed]
        face[seed] = seed
        plane = _plane(v[tri[seed]])
        todo, at = [seed], 4
        while todo:
            i = todo.pop()
            for j in nbr[i]:
                if face[j] < 0 and not upright[j] and off(plane, j) < tol[j]:
                    face[j] = seed
                    mine.append(j)
                    todo.append(j)
            if refit and len(mine) >= at:  # (fitted again each time the face has doubled)
                plane = _plane(v[np.unique(tri[mine])])
                at = 2 * len(mine)
                todo = list(mine)  # (what it now reaches, from all of it)
        if refit and len(mine) > 1:
            mine = np.array(mine)
            plane = _plane(v[np.unique(tri[mine])])
            out = mine[off(plane, mine) >= tol[mine]]
            if (
                len(out) and seed in out.tolist()
            ):  # (its own seed outside the fit: this face as its seed's plane says)
                face[mine] = -1
                return grow(seed, False)
            face[out] = -1
            return out.tolist()
        return []

    order = np.argsort(-ln, kind="stable").tolist()
    again = []
    for seed in order:
        if face[seed] < 0 and ln[seed] >= 1e-9 and not upright[seed]:
            again += grow(seed, True)
    for seed in again:  # (let go of a face: against one triangle's own plane, which never lets go)
        if face[seed] < 0:
            grow(seed, False)
    alone = face < 0
    face[alone] = np.flatnonzero(alone)
    return face


def _bends(p, tol, plan_tol=None) -> np.ndarray:
    """Douglas-Peucker on a line of (n, 3) points: the indices to keep (both ends always). A point is kept when it is
    more than plan_tol from the straight line in plan (a design's edge stays where it was drawn), or more than tol
    above or below it (the ground's own tolerance)."""
    plan_tol = tol if plan_tol is None else plan_tol
    keep = np.zeros(len(p), bool)
    keep[[0, -1]] = True
    todo = [(0, len(p) - 1)]
    while todo:
        i, j = todo.pop()
        if j <= i + 1:
            continue
        ab = p[j, :2] - p[i, :2]
        l2 = float(ab @ ab)
        q = p[i + 1 : j]
        if l2 > 1e-18:
            u = np.clip(((q[:, :2] - p[i, :2]) @ ab) / l2, 0.0, 1.0)
            side = np.linalg.norm(q[:, :2] - (p[i, :2] + np.outer(u, ab)), axis=1)
            up = np.abs(q[:, 2] - (p[i, 2] + u * (p[j, 2] - p[i, 2])))
        else:
            side = np.linalg.norm(q[:, :2] - p[i, :2], axis=1)
            up = np.abs(q[:, 2] - p[i, 2])
        score = np.maximum(side / plan_tol, up / tol)
        k = int(np.argmax(score))
        if score[k] > 1.0:
            keep[i + 1 + k] = True
            todo += [(i, i + 1 + k), (i + 1 + k, j)]
    return np.flatnonzero(keep)


def thinned(v, tri, own, tol, plan_tol=None, keep_outline=True) -> tuple:
    """(the points to keep, a set of indices; the fixed edges between them, {(x, y): the run of the mesh's points it
    stands for}; those of them on the mesh's outline; those along a flat face of several triangles): the edges
    between flat faces, the tile lines (between triangles of two tiles, `own`) and the mesh's own outline, each run
    thinned to where it bends: by tol in height (one number, or one for each triangle: a run by the tightest along
    it), plan_tol in plan. A point with no such edge at it (inside a flat face) is not kept.
    keep_outline: every point of the mesh's own outline is kept (the tiles beside a group, not changed, have them)."""
    edges = _edges(tri)
    # (half the tolerance either side of a face's plane: whatever triangles then fill the face stay inside that
    # slab, so a point dropped from it is within the whole tolerance of them)
    tol = np.broadcast_to(np.asarray(tol, float), (len(tri),))
    face = flat_faces(v, tri, 0.5 * tol, edges)
    plan_tol = float(tol.min()) if plan_tol is None else plan_tol
    at = np.full(len(v), np.inf)  # (each point's tolerance: the tightest of the triangles at it)
    np.minimum.at(at, tri.ravel(), np.repeat(tol, 3))
    _ids, inv = np.unique(face, return_inverse=True)
    size = np.bincount(inv)[inv]  # (how many triangles each triangle's face has)
    crease, outline = {}, set()
    for (i, j), ts in edges.items():
        # fixed: the outline; a tile line (no triangle may cross one); an edge between two faces. (0.86.0: letting
        # the natural ground's own edges go, to be joined again by Delaunay, was tried: on Site A 486 thin triangles
        # outside narrow strips against 493, nothing gained: a fan beside a design is what its points give)
        fixed = len(ts) == 1 or (own is not None and own[ts[0]] != own[ts[1]]) or face[ts[0]] != face[ts[1]]
        if fixed:
            crease.setdefault(i, set()).add(j)
            crease.setdefault(j, set()).add(i)
            if len(ts) == 1 and keep_outline:
                outline.update((i, j))
    # where runs start and end: a point where other than two fixed edges meet, and every point of the outline (the
    # tiles beside the group, not changed, have those points)
    node = {p for p, nb in crease.items() if len(nb) != 2 or p in outline}
    keep, fixed_edges, done, walked = set(node), {}, set(), set()  # (fixed_edges: {(x, y): the run it stands for})
    outer = set()  # (the fixed edges on the mesh's own outline: never given a point, the tiles beside have none)
    faced = set()  # (the fixed edges along a flat face of several triangles: a design's long straight edges)

    def run_from(a, b):
        line = [a, b]
        while line[-1] not in node and line[-1] != a:
            nxt = [x for x in crease[line[-1]] if x != line[-2]]
            if not nxt:
                break
            line.append(nxt[0])
        return line

    def add(line):
        k = _bends(v[line], float(at[line].min()), plan_tol).tolist()
        keep.update(line[i] for i in k)
        for i, j in zip(k[:-1], k[1:]):
            x, y = line[i], line[j]
            if x != y:
                key = (x, y) if x < y else (y, x)
                fixed_edges[key] = line[i : j + 1]
                q0, q1 = line[i], line[i + 1]
                ts = edges[(q0, q1) if q0 < q1 else (q1, q0)]
                if len(ts) == 1:
                    outer.add(key)
                elif face[ts[0]] != face[ts[1]] and max(size[ts[0]], size[ts[1]]) > 1:
                    faced.add(key)

    for a in sorted(node):
        for b in sorted(crease[a]):
            if (a, b) in done:
                continue
            line = run_from(a, b)
            done.add((line[0], line[1]))
            done.add((line[-1], line[-2]))
            walked.update(line)
            add(line)
    for a in sorted(crease):  # (a closed run with no such point on it: from any point of it, that point kept)
        if a in walked or a in keep:
            continue
        b = min(crease[a])
        line = run_from(a, b)
        if line[-1] != a:
            line.append(a)
        walked.update(line)
        add(line)
    return keep, fixed_edges, outer, faced


def remesh(v, tri, own, tol, plan_tol=None, keep_outline=True, quality=None, extra=None) -> tuple:
    """A mesh meshed once from its own flat faces and edges: (points (n, 3), triangles (m, 3)). Raises when the
    triangulation can't be made (the caller leaves the group as it was). quality: {"longest", "shortest",
    "min_angle"} for points added after it (`refine`), or None."""
    import re

    from .background import MeshHeights
    from .terrain import _ccw
    from .tin import _cdt

    keep, fixed, outer, faced = thinned(v, tri, own, tol, plan_tol, keep_outline)
    keep = set(keep)
    n_old = len(v)
    if extra is not None and len(extra):  # (0.92.0: the band's own points from the survey, kept as they are)
        v = np.vstack([v, np.asarray(extra, float)])
        keep.update(range(n_old, len(v)))
    for _ in range(200):
        idx = np.array(sorted(keep), np.int64)
        pos = {q: n for n, q in enumerate(idx.tolist())}
        pairs = sorted(fixed)
        e = np.array([(pos[x], pos[y]) for x, y in pairs], np.int64).reshape(-1, 2)
        p = v[idx]
        try:
            xy, t = _cdt(p[:, :2], e)
            break
        except RuntimeError as err:
            # two thinned edges that all but cross (two lines a hair apart): each as the mesh had it, every point of
            # its run, which never cross
            m = re.search(r"\((\d+), (\d+)\) and \((\d+), (\d+)\)", str(err))
            if not m:
                raise
            a, b, c, d = (int(idx[int(g)]) for g in m.groups())
            again = False
            for x, y in ((a, b), (c, d)):
                was = (x, y) if x < y else (y, x)
                run = fixed.pop(was, None)
                if run is not None and len(run) > 2:
                    again = True
                    keep.update(run)
                    for q0, q1 in zip(run[:-1], run[1:]):
                        fixed[(q0, q1) if q0 < q1 else (q1, q0)] = [q0, q1]
                        for kind in (outer, faced):
                            if was in kind:
                                kind.add((q0, q1) if q0 < q1 else (q1, q0))
                elif run is not None:
                    fixed[(x, y) if x < y else (y, x)] = run
            if not again:
                raise
    else:
        raise ValueError("its edges could not be triangulated")
    old = MeshHeights(v, tri)
    if len(xy) > len(p):  # (two fixed edges crossed after thinning: the points made there, at the old mesh's heights)
        extra = np.asarray(xy[len(p) :], float)
        z = np.asarray(old(extra), float)
        if not np.isfinite(z).all():
            raise ValueError("a point made where two edges cross is off the mesh")
        p = np.vstack([p, np.column_stack([extra, z])])

    def covered(p, t):  # (only what the old mesh covered: a group of tiles need not be convex, nor a tile whole)
        c = p[t][:, :, :2].mean(axis=1)
        t = t[np.isfinite(np.asarray(old(c), float))]
        return t[_areas(p, t) > 1e-9]

    t = covered(p, t)
    if quality:
        try:
            on_outline = np.array([pr in outer for pr in pairs], bool)
            on_face = np.array([pr in faced for pr in pairs], bool)
            p2, e2 = refine(p, t, e, on_outline, old, covered, on_face=on_face, **quality)
            xy2, t2 = _cdt(p2[:, :2], e2)
            if len(xy2) != len(p2):
                raise ValueError("points were made where edges cross")
            p, t = p2, covered(p2, t2)
        except Exception as err:  # (said: this group meshed once, without the points added for shape)
            log.caught(err, "Graded ground, quality: the points for shape left out of one area")
    return p, _ccw(p, t)


def min_angles(p, t) -> np.ndarray:
    """Each triangle's smallest angle in plan, in degrees."""
    a, b, c = p[t[:, 0], :2], p[t[:, 1], :2], p[t[:, 2], :2]

    def ang(p0, p1, p2):
        u, w = p1 - p0, p2 - p0
        return np.degrees(np.arctan2(np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]), (u * w).sum(axis=1)))

    return np.minimum.reduce([ang(a, b, c), ang(b, c, a), ang(c, a, b)])


def refine(p, t, e, on_outline, old, covered, longest, shortest, min_angle=MIN_ANGLE, rounds=ROUNDS,
           on_face=None) -> tuple:  # fmt: skip
    """Points added to a mesh just meshed once, for its triangles' shape (0.86.0; Fen 261217: "fans arent bad but
    slivers are. Slivers do seem to mess up the contours"; "the Civil 3D solution sounds interesting, can we integrate
    that?"). (points (n, 3), fixed edges (m, 2)), to triangulate again.

    1. **No edge of a flat face longer than `longest`** (Civil 3D's supplementing distance; `on_face`): a design's
       long straight edge is given evenly spaced points, at the edge's own heights, so the ground beside it meets it
       in several places instead of fanning to its two ends. Not the natural ground's own edges, nor a tile line.
    2. **Thin triangles** (an angle under `min_angle`, a side over twice `shortest`) get a point, as Ruppert's
       refinement does: the middle of the triangle's circle; where that would crowd a fixed edge (inside the circle
       on it), the edge's middle instead. Its height is the old mesh's there (on an edge: the edge's).

    Never a point on the outline (the tiles beside the group have none there), never two closer than half of
    `shortest`, never an edge shorter than `shortest` made (where two design lines meet at a sharp angle no points
    cure the thin triangles between them: a known limit of every such method), and no more than `rounds` times or
    `MORE` as many points again."""
    from .sampling import nearest_index
    from .tin import _cdt

    p = np.array(p, float)
    e = [tuple(int(x) for x in r) for r in np.asarray(e).reshape(-1, 2).tolist()]
    outer = {(min(a, b), max(a, b)) for (a, b), o in zip(e, on_outline.tolist()) if o}
    on_face = np.ones(len(e), bool) if on_face is None else on_face
    faced = {(min(a, b), max(a, b)) for (a, b), o in zip(e, on_face.tolist()) if o}
    most = max(100, int(MORE * len(p)))
    start = len(p)
    where = {tuple(q): n for n, q in enumerate(np.round(p[:, :2], DECIMALS).tolist())}  # (never a point twice)

    def split(edges, pts, parts_of):
        out = []
        for a, b in edges:
            n = parts_of(a, b)
            if n <= 1:
                out.append((a, b))
                continue
            last = a
            for k in range(1, n):
                q = p_at(a, b, k / n)
                key = tuple(np.round(q[:2], DECIMALS).tolist())
                at = where.get(key)
                if at is None:
                    pts.append(q)
                    at = where[key] = base[0] + len(pts) - 1
                if at != last and at != b:
                    out.append((last, at))
                    last = at
            out.append((last, b))
        return out

    def p_at(a, b, u):
        return cur[a] + (cur[b] - cur[a]) * u

    # 1. no fixed edge longer than `longest`
    cur, base, new = p, [len(p)], []

    def long_parts(a, b):
        if (min(a, b), max(a, b)) in outer or (min(a, b), max(a, b)) not in faced:
            return 1
        return int(np.ceil(float(np.hypot(*(cur[b, :2] - cur[a, :2]))) / longest - 1e-9)) if longest > 0 else 1

    e = split(e, new, long_parts)
    if new:
        p = np.vstack([p, np.array(new)])
    # 2. thin triangles
    for _ in range(rounds):
        if len(p) - start >= most:
            break
        ea = np.array(e, np.int64).reshape(-1, 2)
        xy, tri = _cdt(p[:, :2], ea)
        if len(xy) != len(p):
            break
        tri = covered(p, tri)
        if not len(tri):
            break
        a, b, c = p[tri[:, 0], :2], p[tri[:, 1], :2], p[tri[:, 2], :2]
        sides = np.stack([np.hypot(*(b - a).T), np.hypot(*(c - b).T), np.hypot(*(a - c).T)], axis=1)
        # (not a narrow strip between two lines side by side, a paving's edge by a rail, a wall's two faces: one
        # diagonal across it is as good as it gets, and points would only make it many small triangles)
        height = 2 * _areas(p, tri) / np.maximum(sides.max(axis=1), 1e-12)
        thin = (min_angles(p, tri) < min_angle) & (height > shortest) & (sides.max(axis=1) > 2 * shortest)
        bad = np.flatnonzero(thin)
        if not len(bad):
            break
        bad = bad[np.argsort(-sides[bad].max(axis=1), kind="stable")][:400]
        # each one's point: the middle of its circle
        d = 2 * (a[bad, 0] * (b[bad, 1] - c[bad, 1]) + b[bad, 0] * (c[bad, 1] - a[bad, 1])
                 + c[bad, 0] * (a[bad, 1] - b[bad, 1]))  # fmt: skip
        with np.errstate(divide="ignore", invalid="ignore"):
            sa, sb, sc = (a[bad] ** 2).sum(1), (b[bad] ** 2).sum(1), (c[bad] ** 2).sum(1)
            ux = (sa * (b[bad, 1] - c[bad, 1]) + sb * (c[bad, 1] - a[bad, 1]) + sc * (a[bad, 1] - b[bad, 1])) / d
            uy = (sa * (c[bad, 0] - b[bad, 0]) + sb * (a[bad, 0] - c[bad, 0]) + sc * (b[bad, 0] - a[bad, 0])) / d
        q = np.column_stack([ux, uy])
        zq = np.asarray(old(np.where(np.isfinite(q), q, 0.0)), float)
        ok = np.isfinite(q).all(axis=1) & np.isfinite(zq)
        # where it crowds a fixed edge (inside the circle on that edge): that edge's middle instead
        m = (p[ea[:, 0], :2] + p[ea[:, 1], :2]) / 2
        r = np.hypot(*(p[ea[:, 0], :2] - p[ea[:, 1], :2]).T) / 2
        halves, inside_pts = {}, []
        index = {(min(x, y), max(x, y)): n for n, (x, y) in enumerate(e)}
        for k in np.flatnonzero(~ok).tolist():
            # the middle of its circle is off the mesh (a sliver along an edge): its longest side's middle instead,
            # on the side itself where that is a fixed edge
            ti = bad[k]
            s0 = int(np.argmax(sides[ti]))
            i0, i1 = int(tri[ti][s0]), int(tri[ti][(s0 + 1) % 3])
            key = (min(i0, i1), max(i0, i1))
            if key in index:
                if key not in outer and sides[ti][s0] > 2 * shortest:
                    halves[index[key]] = True
                continue
            mid = (p[i0, :2] + p[i1, :2]) / 2
            zm = float(np.asarray(old(mid[None]), float)[0])
            if np.isfinite(zm):
                inside_pts.append((mid[0], mid[1], zm))
        for k in np.flatnonzero(ok).tolist():
            hit = np.flatnonzero(np.hypot(m[:, 0] - q[k, 0], m[:, 1] - q[k, 1]) < r * (1 - 1e-9))
            if not len(hit):
                inside_pts.append((q[k, 0], q[k, 1], zq[k]))
                continue
            j = int(hit[np.argmax(r[hit])])
            key = (min(e[j]), max(e[j]))
            if key not in outer and 2 * r[j] > 2 * shortest:
                halves[j] = True
        # not a point too near one it has, or another new one
        add = []
        if inside_pts:
            cand = np.array(inside_pts)
            near = np.hypot(*(p[nearest_index(p[:, :2], cand[:, :2]), :2] - cand[:, :2]).T)
            cand = cand[near > 0.5 * shortest]
            if len(cand):
                _u, first = np.unique(np.round(cand[:, :2] / (0.5 * shortest)), axis=0, return_index=True)
                add = cand[np.sort(first)].tolist()
        room = most - (len(p) - start)
        add = add[: max(room - len(halves), 0)]
        if not add and not halves:
            break
        add = [x for x in add if tuple(np.round(x[:2], DECIMALS).tolist()) not in where]
        cur, base, new = p, [len(p)], [list(x) for x in add]
        for n_, x in enumerate(add):
            where[tuple(np.round(x[:2], DECIMALS).tolist())] = len(p) + n_
        e = split(e, new, lambda a_, b_, _h={e[j] for j in halves}: 2 if (a_, b_) in _h else 1)
        if not new:
            break
        p = np.vstack([p, np.array(new)])
    return p, np.array(e, np.int64).reshape(-1, 2)


def _areas(p, t) -> np.ndarray:
    return 0.5 * np.abs(
        (p[t[:, 1], 0] - p[t[:, 0], 0]) * (p[t[:, 2], 1] - p[t[:, 0], 1])
        - (p[t[:, 1], 1] - p[t[:, 0], 1]) * (p[t[:, 2], 0] - p[t[:, 0], 0])
    )


def moved(v, tri, p, t, each: bool = False):
    """How far the new mesh (p, t) is from the old (v, tri) at the old one's points: the most (inf where the new one
    does not reach a point), or with `each` at every point."""
    from .background import MeshHeights

    z = np.asarray(MeshHeights(p, t).nearby(v[:, :2], 0.01), float)  # (a point on its outline: a hair off it)
    d = np.abs(z - v[:, 2])
    d[~np.isfinite(d)] = np.inf
    if each:
        return d
    return float(d.max()) if len(d) else 0.0


def tolerance(project) -> float:
    """How far a height may be from the ground the operations left (project units): the project area's tolerance in
    the mode in use (Terrain Precision; Fen 261217: "we're at a landscape scale ... a say 2\" or 0.2' tolerance in
    the terrain [is] totally fine"), never less than FLAT_TOL_FT."""
    from . import terrain_display

    s = terrain_display.precision(project)[terrain_display.terrain_mode(project)]["project"]
    return max(float(s.get("tolerance") or 0.0), FLAT_TOL_FT * _ft(project))


BAND_SPACING_CELLS = 2  # (0.92.0) the band's points: every other DEM cell at most


def _band_points(run, group, band, v, tri, tol) -> np.ndarray:
    """The survey's own points (n, 3) to hold the ground beside the design to `tol` (0.92.0, Fen 261217: "a finer
    band of natural ground beside the design"): DEM cells inside `band`, in this group's tiles where the phase starts
    from the survey itself (not from ground an earlier phase graded), where the ground is off the DEM by more than
    `tol` and was not moved by an operation (it is within the ground's tolerance of the DEM there)."""
    import json

    import shapely

    from .background import MeshHeights
    from .survey import reference

    start = run.start
    grid = start.grid
    ref = reference(run.project)
    if not ref or grid is None or not grid.available or getattr(grid, "reader", None) is None:
        return np.zeros((0, 3))
    keys = [k for k in group if k not in start.overlay]  # (tiles the phase starts from the survey itself)
    if not keys:
        return np.zeros((0, 3))
    boxes = [shapely.box(*run.current[k].points[:, :2].min(axis=0), *run.current[k].points[:, :2].max(axis=0))
             for k in keys]  # fmt: skip
    area = band.intersection(shapely.union_all(boxes))
    if area.is_empty:
        return np.zeros((0, 3))
    x0, dx, _, y0, _, dy = run.project.local_gt(json.loads(ref["GeoTransform"]))
    lo_x, lo_y, hi_x, hi_y = area.bounds

    def cells(v0, v1, origin, step):
        k = sorted(((v0 - origin) / step - 0.5, (v1 - origin) / step - 0.5))
        return np.arange(np.ceil(k[0] - 1e-6), np.floor(k[1] + 1e-6) + 1, BAND_SPACING_CELLS)

    ci, rj = cells(lo_x, hi_x, x0, dx), cells(lo_y, hi_y, y0, dy)
    if not len(ci) or not len(rj):
        return np.zeros((0, 3))
    c0, c1, r0, r1 = int(ci.min()), int(ci.max()), int(rj.min()), int(rj.max())
    block = np.asarray(grid.reader.read(c0, r0, c1 - c0 + 1, r1 - r0 + 1), float) - run.project.origin[2]
    gc, gr = np.meshgrid(ci.astype(int) - c0, rj.astype(int) - r0)
    gx, gy = np.meshgrid(x0 + (ci + 0.5) * dx, y0 + (rj + 0.5) * dy)
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    z = block[gr.ravel(), gc.ravel()]
    ok = np.isfinite(z) & shapely.contains_xy(area, xy[:, 0], xy[:, 1])
    if not ok.any():
        return np.zeros((0, 3))
    xy, z = xy[ok], z[ok]
    now = np.asarray(MeshHeights(v, tri)(xy), float)
    off = np.abs(now - z)
    keep = np.isfinite(now) & (off > tol) & (off <= tolerance(run.project) * 1.5)
    return np.column_stack([xy[keep], z[keep]])


def apply(run) -> dict:
    """The last pass of a regrade (after the operations and the hardscape's edges): each connected group of changed
    tiles meshed once. Returns {"groups", "left" (groups left as they were, each with why), "triangles_before",
    "triangles_after", "points_before", "points_after", "moved" (the most any height moved)}."""
    from .terrain import Tin

    project = run.project
    ft = _ft(project)
    ground_tol, plan_tol = tolerance(project), FLAT_TOL_FT * ft
    from . import phases, terrain_display

    # on ground an operation shaped: the Graded ground tolerance where it is set (0.87.0), else DESIGN_TOL_FT. In the
    # Existing phase the operations build the ground as surveyed: all of it at the ground's tolerance
    design_tol = min(terrain_display.design_tolerance(project, run.sid) or DESIGN_TOL_FT * ft, ground_tol)
    try:
        if phases.phase_of_state(project, run.sid) == "existing":
            design_tol = ground_tol
    except KeyError:
        pass
    import shapely

    quality = None
    if terrain_display.graded_ground(project) == "quality":
        quality = {"longest": terrain_display.graded_longest(project), "shortest": SHORTEST_FT * ft}
    shaped = [g for g in getattr(run, "regions", {}).values() if g is not None and not g.is_empty]
    shaped = shapely.union_all(shaped) if shaped else None
    width = terrain_display.graded_band(project)  # (0.92.0: the band beside the design)
    band = shaped.buffer(width).difference(shaped) if shaped is not None and width > 0 else None
    report = {"groups": 0, "left": [], "triangles_before": 0, "triangles_after": 0, "points_before": 0,
              "points_after": 0, "moved": 0.0, "tolerance": ground_tol}  # fmt: skip
    for group in _groups(run.touched):
        tins = [run.current[k] for k in group]
        if any(np.asarray(t.flags).any() for t in tins):  # (a tile with holes or voids marked: as it is)
            report["left"].append((group[0], "its triangles carry marks"))
            continue
        v, tri, own = _merged(tins)
        nt, npnt = len(tri), len(v)
        try:
            # the tolerance of each triangle: the design's on ground an operation shaped, the ground's elsewhere
            tol = np.full(len(tri), ground_tol)
            if shaped is not None:
                c0 = v[tri][:, :, :2].mean(axis=1)
                tol[shapely.contains_xy(shaped, c0[:, 0], c0[:, 1])] = design_tol
            extra = np.zeros((0, 3))
            check = tol.copy()  # (what a height may move by)
            if band is not None:
                c0 = v[tri][:, :, :2].mean(axis=1)
                inb = shapely.contains_xy(band, c0[:, 0], c0[:, 1])
                tol[inb] = design_tol
                # (the band's ground goes onto the survey's own points: it may move as far as they are off it)
                check[inb] = ground_tol * 1.5
                extra = _band_points(run, group, band, v, tri, design_tol)
                report["band_points"] = report.get("band_points", 0) + len(extra)
            p, t = remesh(v, tri, own, tol, plan_tol, quality=quality, extra=extra)
            d = moved(v, tri, p, t, each=True)
            allowed = np.zeros(len(v))  # (each point by the loosest of the triangles at it)
            np.maximum.at(allowed, tri.ravel(), np.repeat(check, 3))
            far = float(d.max()) if len(d) else 0.0
            if (d > allowed * 1.05 + 1e-6).any():
                worst = float((d - allowed).max())
                raise ValueError(f"its heights would move {worst / ft:.2f} ft more than the tolerance")
            c = p[t][:, :, :2].mean(axis=1)
            ours = np.zeros(len(t), bool)
            new = {}
            for key, tin in zip(group, tins):
                # (the tile's own square, from its points: tiles follow the DEM's cells, not round numbers)
                lo, hi = tin.points[:, :2].min(axis=0), tin.points[:, :2].max(axis=0)
                m = ((c >= lo) & (c <= hi)).all(axis=1) & ~ours
                if not m.any():
                    raise ValueError(f"tile {key} would be left empty")
                q = p[t[m]][:, :, :2]
                if ((q < lo - 1e-6) | (q > hi + 1e-6)).any():
                    raise ValueError(f"a triangle would cross the edge of tile {key}")
                ours |= m
                used, inv = np.unique(t[m], return_inverse=True)
                new[key] = Tin(p[used], inv.reshape(-1, 3), None)
            t = t[ours]  # (the hull's triangles outside the group's tiles are no part of it)
            was, now = float(_areas(v, tri).sum()), float(_areas(p, t).sum())
            if abs(was - now) > 1e-6 * max(was, 1.0):
                raise ValueError(f"it would cover {(now - was) / ft**2:+.3f} sq ft more ground than it did")
        except Exception as e:  # never silently: the group as the operations left it, and why
            log.caught(e, f"Graded ground meshed once: the tiles from {group[0]} left as they were")
            report["left"].append((group[0], str(e).splitlines()[0]))
            report["triangles_before"] += nt
            report["triangles_after"] += nt
            report["points_before"] += npnt
            report["points_after"] += npnt
            continue
        for key, tin in new.items():
            run.replace(key, tin)
        report["groups"] += 1
        report["moved"] = max(report["moved"], far)
        report["triangles_before"] += nt
        report["triangles_after"] += len(t)
        report["points_before"] += npnt
        report["points_after"] += len(p)
    return report
