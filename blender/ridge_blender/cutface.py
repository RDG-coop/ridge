"""What a section, a plan or a work area shows where it cuts through a thing (0.105.18).

Fen 261222: "having trouble with the section texture mapping is something that we struggled with for a while with
the soils. I thought we figured out an engine to do that reliably, are you using the same engine? ... Seems like
this is a good opportunity for object oriented approach? ... We may have other items like this, like ground covers
and other things getting cut in section, so having that operation rock solid would be ideal."

There are three ways a thing shows in a cut, and each kind of thing is one of them, said here once (`HOW`):

- **BUILT**: the ground and its soils. Not sliced: its cut face is made from the ground's own heights along the
  line, horizon by horizon (`soil_view.show_section_wall`, `soils.skirt`). Nothing to go wrong.
- **FILLED**: a solid (hardscape, a retaining wall, a building, snow, water). Its mesh is really sliced
  (`section_solid._slice`), and the outline the slice leaves is filled here (`fill`), in the solid's own material.
- **OPEN**: a surface or a line (the terrain's tiles, plants, linework). Sliced, nothing to fill.

A new kind of solid that should show a face where it is cut (ground covers, say) is added to `HOW` as FILLED: that
is all it takes. `fill` is the one routine that fills, whatever the solid: one test holds it to closed solids,
hollow ones, solids passing through each other, and outlines that touch at a point."""

from __future__ import annotations

import numpy as np
from mathutils import Vector

BUILT, FILLED_HOW, OPEN = "built", "filled", "open"
# each kind of drawn thing (the start of its ridge_kind) and how it shows in a cut; anything else is OPEN
HOW = {
    "ground_solid": BUILT,
    "soil": BUILT,
    "hardscape": FILLED_HOW,
    "retaining_wall": FILLED_HOW,
    "scan_building": FILLED_HOW,
    "snow": FILLED_HOW,
    "water": FILLED_HOW,
}
FILLED = tuple(k for k, v in HOW.items() if v == FILLED_HOW)


def how(kind) -> str:
    """How a thing of this ridge_kind shows where it is cut."""
    kind = str(kind or "")
    return next((v for k, v in HOW.items() if kind.startswith(k)), OPEN)


def fill(bm, edges, no) -> list:
    """The faces that fill the outline a cut left in a solid (bm: its BMesh; edges: the cut's edges, lying in the
    plane whose normal is `no`). Returns the new faces.

    The edges, flat in the plane, are triangulated with themselves as constraints (Blender's constrained Delaunay,
    which also splits edges that cross), and a triangle is kept when it is inside the solid:

    - by **winding** when every edge knows which side of it the solid is on (from the face it came from) and the
      outline goes round (the mesh's faces all face one way): a ray from the triangle's middle counts each edge
      it crosses, plus one or minus one by its direction, and anything but nought is inside. Inside two solids at
      once (two walls passing through each other at a corner) is still inside; a hollow in a solid (a shell
      inside a shell, facing in) is still a hollow.
    - **even-odd** otherwise (an edge added by hand with no face, or a mesh whose faces face both ways): inside
      when the ray crosses an odd number.

    Blender's triangle_fill, used until 0.105.17, gave up on an outline of many loops or loops that touch: the
    snow on a made-up gable roof cut across left 85 to 103 of the cut's edges open; the house itself 3."""
    from mathutils.geometry import delaunay_2d_cdt

    edges = [e for e in edges if e.is_valid]
    verts = list({v for e in edges for v in e.verts})
    if len(edges) < 3 or len(verts) < 3:
        return []
    no = Vector(no).normalized()
    ux = no.orthogonal().normalized()
    uy = no.cross(ux).normalized()
    index = {v: i for i, v in enumerate(verts)}
    origin = verts[0].co.copy()
    p2 = np.array([((v.co - origin).dot(ux), (v.co - origin).dot(uy)) for v in verts], float)
    cons, known = [], True
    for e in edges:
        a, b = index[e.verts[0]], index[e.verts[1]]
        f = e.link_faces[0] if e.link_faces else None
        if f is None:
            known = False
        else:  # (the solid is behind the face: on the side its normal points away from)
            f.normal_update()
            inward = np.array((-f.normal.dot(ux), -f.normal.dot(uy)))
            d = p2[b] - p2[a]
            if (-d[1] * inward[0] + d[0] * inward[1]) < 0:  # (the solid on its right: turned round)
                a, b = b, a
        cons.append((a, b))
    size = float(np.abs(p2).max()) or 1.0
    try:
        vco, _ed, tris, orig, _oe, _of = delaunay_2d_cdt([Vector(q) for q in p2], cons, [], 0, 1e-7 * size)
    except Exception as e:  # never silently: this cut stays open, said
        from .ridge_core import log

        log.caught(e, "filling a section's cut face")
        return []
    tris = [t for t in tris if len(t) == 3]
    if not tris:
        return []
    out = np.array([(c.x, c.y) for c in vco], float)
    mid = out[np.array(tris)].mean(axis=1)
    seg = np.array([[*p2[a], *p2[b]] for a, b in cons], float)
    x0, y0, x1, y1 = (seg[:, k][None, :] for k in range(4))
    mx, my = mid[:, 0][:, None], mid[:, 1][:, None]
    spans = (y0 > my) != (y1 > my)
    with np.errstate(divide="ignore", invalid="ignore"):
        at = x0 + (my - y0) * (x1 - x0) / (y1 - y0)
    crossed = spans & (at > mx)
    if known:  # (and the outline goes round: as many edges come into each point as leave it)
        deg = np.zeros(len(verts), int)
        np.add.at(deg, [a for a, _b in cons], 1)
        np.add.at(deg, [b for _a, b in cons], -1)
        known = not deg.any()
    if known:
        inside = (crossed * np.where(y1 > y0, 1, -1)).sum(axis=1) != 0
    else:
        inside = crossed.sum(axis=1) % 2 == 1
    new = {}

    def vert(i):
        if orig[i]:
            return verts[orig[i][0]]
        if i not in new:  # (a point the triangulation added where two edges of the outline cross)
            new[i] = bm.verts.new(origin + ux * vco[i].x + uy * vco[i].y)
        return new[i]

    made = []
    for t, keep in zip(tris, inside, strict=True):
        if not keep:
            continue
        tv = [vert(i) for i in t]
        if len(set(tv)) < 3:
            continue
        try:
            made.append(bm.faces.new(tv))
        except ValueError:  # (that face is there already)
            continue
    return made


def fill_segments(a, b, no, tol: float = 1e-4) -> tuple:
    """The faces that fill the closed outlines among loose segments (a, b: (n, 3) starts and ends, lying in the
    plane whose normal is `no`): (points (k, 3), triangles (m, 3)). For what is not sliced as a mesh (a plant: its
    model is trimmed by a modifier, and where the cut passes through it is worked out as segments).

    The segments' ends are joined where they meet (within tol); runs that close on nothing (a leaf's card, a
    twig drawn as one face) are taken away, end by end; what is left is filled outline by outline (those that
    share a point together), even-odd, as `fill` does. A trunk's ring and a thick branch's are filled; leaves
    are not."""
    from mathutils.geometry import delaunay_2d_cdt

    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    a, b = np.asarray(a, float).reshape(-1, 3), np.asarray(b, float).reshape(-1, 3)
    if len(a) < 3:
        return empty
    pts = np.vstack([a, b])
    _u, first, inv = np.unique(np.round(pts / tol).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    co = pts[first]
    e = np.sort(np.column_stack([inv[: len(a)], inv[len(a) :]]), axis=1)
    e = np.unique(e[e[:, 0] != e[:, 1]], axis=0)
    while len(e):  # (runs that end on nothing, taken away end by end)
        deg = np.bincount(e.ravel(), minlength=len(co))
        keep = (deg[e[:, 0]] >= 2) & (deg[e[:, 1]] >= 2)
        if keep.all():
            break
        e = e[keep]
    if len(e) < 3:
        return empty
    root = np.arange(len(co))

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for p, q in e:
        root[find(p)] = find(q)
    group = np.array([find(p) for p in e[:, 0]])
    n = np.asarray(Vector(no).normalized(), float)
    ux = np.asarray(Vector(no).orthogonal().normalized(), float)
    uy = np.cross(n, ux)
    out_v, out_t, base = [], [], 0
    for g in np.unique(group):
        ge = e[group == g]
        used, local = np.unique(ge, return_inverse=True)
        cons = local.reshape(-1, 2)
        origin = co[used[0]]
        p2 = np.column_stack([(co[used] - origin) @ ux, (co[used] - origin) @ uy])
        size = float(np.abs(p2).max()) or 1.0
        try:
            pairs = [tuple(map(int, c)) for c in cons]
            vco, _ed, tris, _o, _oe, _of = delaunay_2d_cdt([Vector(q) for q in p2], pairs, [], 0, 1e-7 * size)
        except Exception as err:  # never silently: this outline stays open, said
            from .ridge_core import log

            log.caught(err, "filling a plant's cut")
            continue
        tris = np.array([t for t in tris if len(t) == 3], np.int64).reshape(-1, 3)
        if not len(tris):
            continue
        flat = np.array([(c.x, c.y) for c in vco], float)
        mid = flat[tris].mean(axis=1)
        x0, y0 = p2[cons[:, 0], 0][None, :], p2[cons[:, 0], 1][None, :]
        x1, y1 = p2[cons[:, 1], 0][None, :], p2[cons[:, 1], 1][None, :]
        mx, my = mid[:, 0][:, None], mid[:, 1][:, None]
        spans = (y0 > my) != (y1 > my)
        with np.errstate(divide="ignore", invalid="ignore"):
            at = x0 + (my - y0) * (x1 - x0) / (y1 - y0)
        inside = (spans & (at > mx)).sum(axis=1) % 2 == 1
        if not inside.any():
            continue
        out_v.append(origin + flat[:, :1] * ux + flat[:, 1:] * uy)
        out_t.append(tris[inside] + base)
        base += len(flat)
    if not out_t:
        return empty
    return np.vstack(out_v), np.vstack(out_t)
