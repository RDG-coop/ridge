"""Flat faces from triangles (0.78.0, Fen 261216: "In geometry nodes theres an option for a plane mesh to be either
triangulated or n-gons, where the latter are much more simple planes where they are flat").

A closed mesh's triangles that lie in one plane and touch along edges are one face: its outline (and any holes) as
loops of the mesh's own vertices. Every vertex on a face's edge is kept, so a face meets its neighbours at exactly
the points they share and the solid stays closed. Used for hardscape's bodies: in the IFC an IfcPolygonalFaceSet,
in Blender n-gons. A bent surface (a path on a curve that also changes grade) stays as its triangles there.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# project units: a triangle whose corners are this near a face's plane is in it (0.003 ft, a twenty-fifth of an inch:
# heights are stored to 0.001, and a long thin triangle's own tilt from that rounding is no bend)
PLANE_TOL = 3e-3


@dataclass
class Face:
    outer: list  # vertex indices round the face, counter-clockwise seen from its front
    holes: list = field(default_factory=list)  # loops of vertex indices
    tris: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))  # the triangles it was made of


def merge(verts, tris, tol: float = PLANE_TOL) -> list[Face]:
    """The mesh's flat faces: each group of triangles that touch along edges and lie within tol of the first one's
    plane, as a Face. Triangles that can't be joined into loops (a vertex touching itself) stay faces of one."""
    v = np.asarray(verts, float)
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(t):
        return []
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    length = np.linalg.norm(n, axis=1)
    ok = length > 1e-12
    unit = np.zeros_like(n)
    unit[ok] = n[ok] / length[ok, None]
    # a sliver (its area tiny for its longest side): its own tilt means nothing, its corners lying in the plane do
    longest = np.max(np.stack([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1),
                               np.linalg.norm(a - c, axis=1)]), axis=0)  # fmt: skip
    sliver = length < 1e-2 * np.maximum(longest, 1e-12) ** 2
    # edges: each undirected edge's triangles
    edge_tris: dict = {}
    for i, tri in enumerate(t.tolist()):
        for k in range(3):
            e = (min(tri[k], tri[(k + 1) % 3]), max(tri[k], tri[(k + 1) % 3]))
            edge_tris.setdefault(e, []).append(i)
    group = -np.ones(len(t), np.int64)
    faces = []
    # (each face grown from its largest triangle, whose plane is the surest: a long thin one's own tilt, from heights
    # stored to 0.001, would turn its neighbours away)
    for seed in np.argsort(-length).tolist():
        if group[seed] >= 0:
            continue
        gid = len(faces)
        group[seed] = gid
        members = [seed]
        if ok[seed] and not sliver[seed]:
            nrm, d = unit[seed], float(unit[seed] @ a[seed])
            stack = [seed]
            while stack:
                i = stack.pop()
                tri = t[i]
                for k in range(3):
                    e = (min(tri[k], tri[(k + 1) % 3]), max(tri[k], tri[(k + 1) % 3]))
                    for j in edge_tris[e]:
                        if group[j] >= 0 or (ok[j] and not sliver[j] and float(unit[j] @ nrm) < 0.9):
                            continue  # (taken, or facing another way)
                        if np.all(np.abs(v[t[j]] @ nrm - d) <= tol):
                            group[j] = gid
                            members.append(j)
                            stack.append(j)
        faces.append(_face(t, np.asarray(members, np.int64), v, unit[seed]))
    out = []
    for f in faces:
        out.extend(f)
    return out


def _face(t, members, v, nrm) -> list[Face]:
    """One flat group's faces: its outline traced along the edges only one of its triangles has, turning as sharply
    right as it can where the outline touches itself (so every loop is simple); each loop going round the front
    counter-clockwise is a face, the others its holes (in the face they lie in). The group's triangles one face each
    if the edges can't be traced."""
    tri = t[members]
    u = np.cross(nrm, [1.0, 0.0, 0.0] if abs(nrm[0]) < 0.9 else [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    w = np.cross(nrm, u)
    xy = np.column_stack([v @ u, v @ w])  # (the plane's own 2D)

    def as_triangles():
        return [Face(list(r), [], np.array([m])) for r, m in zip(tri.tolist(), members.tolist(), strict=True)]

    directed = set()
    for row in tri.tolist():
        for k in range(3):
            directed.add((row[k], row[(k + 1) % 3]))
    out_edges: dict = {}
    for p, q in directed:
        if (q, p) not in directed:
            out_edges.setdefault(p, []).append(q)
    if not out_edges:
        return as_triangles()
    used = set()
    loops = []
    for p0 in list(out_edges):
        for q0 in out_edges[p0]:
            if (p0, q0) in used:
                continue
            loop, p, q = [p0], p0, q0
            used.add((p, q))
            for _ in range(len(directed) + 1):
                if q == p0:
                    break
                loop.append(q)
                options = [r for r in out_edges.get(q, []) if (q, r) not in used]
                if not options:
                    return as_triangles()
                if len(options) > 1:  # (the sharpest right turn: the loop stays simple)
                    back = np.arctan2(*(xy[p] - xy[q])[::-1])
                    turn = [(np.arctan2(*(xy[r] - xy[q])[::-1]) - back) % (2 * np.pi) for r in options]
                    r = options[int(np.argmin(turn))]
                else:
                    r = options[0]
                used.add((q, r))
                p, q = q, r
            else:
                return as_triangles()
            loops.append(loop)

    def area(loop):
        x, y = xy[loop, 0], xy[loop, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    areas = [area(lp) for lp in loops]
    outers = [i for i, a in enumerate(areas) if a > 0]
    if not outers:
        return as_triangles()
    import shapely

    shapes = {i: shapely.Polygon(xy[loops[i]]) for i in outers}
    faces = {i: Face(loops[i], [], np.zeros(0, np.int64)) for i in outers}
    for i, a in enumerate(areas):
        if a > 0:
            continue
        pt = shapely.Point(xy[loops[i]].mean(axis=0))
        home = next((j for j in sorted(outers, key=lambda j: areas[j]) if shapes[j].contains(pt)), None)
        if home is None:
            return as_triangles()
        faces[home].holes.append(loops[i])
    # (which triangles each face was made of: by where they lie)
    c = xy[tri].mean(axis=1)
    owner = np.full(len(tri), -1)
    for j in sorted(outers, key=lambda j: areas[j]):
        inside = shapely.contains_xy(shapes[j], c[:, 0], c[:, 1]) & (owner < 0)
        owner[inside] = j
    owner[owner < 0] = outers[0]
    for j in outers:
        faces[j].tris = members[owner == j]
    return [faces[j] for j in outers]


def complete(faces: list[Face], tris) -> list[Face]:
    """The faces, and each triangle no face was made of as a face of its own (the solid stays closed whatever a
    trace missed); a face whose triangles another already has is dropped."""
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    seen = np.zeros(len(t), bool)
    out = []
    for f in faces:
        idx = np.asarray(f.tris, np.int64)
        if len(idx) and seen[idx].any():
            continue
        seen[idx] = True
        out.append(f)
    out += [Face(list(t[i]), [], np.array([i])) for i in np.flatnonzero(~seen).tolist()]
    # every edge met by the face on its other side, or the faces there back to their triangles (until all are: the
    # triangles are a closed mesh)
    for _ in range(20):
        edges = {}
        for k, f in enumerate(out):
            for loop in (f.outer, *f.holes):
                for i in range(len(loop)):
                    edges.setdefault((loop[i], loop[(i + 1) % len(loop)]), []).append(k)
        bad = {k for (a, b), ks in edges.items() if (b, a) not in edges for k in ks}
        bad = {k for k in bad if len(out[k].tris) > 1}
        if not bad:
            break
        keep = [f for k, f in enumerate(out) if k not in bad]
        for k in bad:
            keep += [Face(list(t[i]), [], np.array([i])) for i in np.asarray(out[k].tris).tolist()]
        out = keep
    return out


def shifted(f: Face, dv: int, dt: int) -> Face:
    """The face with its vertex numbers moved on dv and its triangles dt (meshes put one after another)."""
    return Face([i + dv for i in f.outer], [[i + dv for i in h] for h in f.holes], np.asarray(f.tris) + dt)


def triangles_of(faces: list[Face], tris) -> np.ndarray:
    """The triangles the faces were made of, in the faces' order (for what needs triangles)."""
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    idx = np.concatenate([f.tris for f in faces]) if faces else np.zeros(0, np.int64)
    return t[idx]
