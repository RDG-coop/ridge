"""What cuts the view, as blocks of planes (0.105.9, the outside review of 0.102.0's R8: one cut).

A Work Area, a Plan and a Section are three kinds of one thing: what of the model is kept in view. Each is a list of
convex blocks; a block is its planes [(side, (nx, ny, nz, d))], and a point p is kept by a block where n·p + d >= 0
for every plane of it (in a block's coordinates: the project's local ones, times a scale, as each app draws them).
Kept is what any block keeps.

A plane's side says what it is, so an app knows where a wall goes: FRONT (a section's line), BACK (its depth), END (a
section's ends with a depth, an outline's own edge), JOINT (where two pieces of one cut meet: no wall), TOP and
BOTTOM (a plan's level and its depth: what they pass is outlined, no soil wall).

Each app applies the blocks its own way (Blender: bisect and caps, section_solid.py); this module only says them.
"""

from __future__ import annotations

import numpy as np

FRONT, BACK, END, JOINT = "front", "back", "end", "joint"  # a block's sides: walls on all but a joint
TOP, BOTTOM = "top", "bottom"  # a plan's level planes


def _outline_blocks(geom, scale: float) -> list:
    """An outline's convex pieces (workarea.convex_pieces), each a block of upright planes: END on the outline, JOINT
    where two pieces meet."""
    from . import workarea

    out = []
    for ring, flags in workarea.convex_pieces(geom):
        r = np.asarray(ring, float) * scale
        blk = []
        for i, on in enumerate(flags):
            a, b = r[i], r[(i + 1) % len(r)]
            t = b - a
            ln = float(np.hypot(*t))
            if ln < 1e-12:
                continue
            n = np.array([-t[1], t[0]]) / ln  # (anticlockwise: the inside on the left)
            blk.append((END if on else JOINT, (float(n[0]), float(n[1]), 0.0, -float(n @ a))))
        if blk:
            out.append(blk)
    return out


def work_area(geom, scale: float = 1.0) -> list:
    """The work area (0.44, Fen 261210: "The side should be a clean cut with soils just like the sections"): its
    outline's pieces, upright planes only."""
    return _outline_blocks(geom, scale) if geom is not None else []


def plan(geom, elevation: float, depth: float = 0.0, scale: float = 1.0) -> list:
    """A plan (0.71.0): its outline's pieces, each with a level TOP plane at its elevation (what is above taken away)
    and, with a depth, a BOTTOM plane that far below. Elevation and depth in the project's units, as the IFC has
    them (an app's z is the true elevation, scaled)."""
    top = float(elevation) * scale
    out = []
    for blk in _outline_blocks(geom, scale):
        blk = [*blk, (TOP, (0.0, 0.0, -1.0, top))]
        if depth > 0:
            blk.append((BOTTOM, (0.0, 0.0, 1.0, -(top - float(depth) * scale))))
        out.append(blk)
    return out


def section(points, facing_left: bool, depth: float = 0.0) -> list:
    """A section (0.31: its line may bend): a block a straight piece of its line. Each: its piece (FRONT); with a
    depth, the far side (BACK); at the line's two ends (END, with a depth); and where it meets the next piece, the
    plane halfway between their directions (JOINT), so the blocks meet exactly and no wall is built there. points:
    the line's (n, 2+) in the blocks' coordinates; depth in the same."""
    pts = np.asarray(points, float)[:, :2]
    if len(pts) < 2:
        return []
    side = 1.0 if facing_left else -1.0
    depth = float(depth)
    us = [(q - p) / max(float(np.hypot(*(q - p))), 1e-9) for p, q in zip(pts[:-1], pts[1:], strict=True)]
    out = []
    for k, u in enumerate(us):
        p, q = pts[k], pts[k + 1]
        look = side * np.array([-u[1], u[0]])
        blk = [(FRONT, (float(look[0]), float(look[1]), 0.0, -float(look @ p)))]
        if depth > 0:
            blk.append((BACK, (-float(look[0]), -float(look[1]), 0.0, float(look @ p) + depth)))
        if k == 0:
            if depth > 0:
                blk.append((END, (float(u[0]), float(u[1]), 0.0, -float(u @ p))))
        else:
            n = us[k - 1] + u
            n = n / max(float(np.hypot(*n)), 1e-9)
            blk.append((JOINT, (float(n[0]), float(n[1]), 0.0, -float(n @ p))))
        if k == len(us) - 1:
            if depth > 0:
                blk.append((END, (-float(u[0]), -float(u[1]), 0.0, float(u @ q))))
        else:
            n = u + us[k + 1]
            n = n / max(float(np.hypot(*n)), 1e-9)
            blk.append((JOINT, (-float(n[0]), -float(n[1]), 0.0, float(n @ q))))
        out.append(blk)
    return out


def meets(a, b) -> bool:
    """Whether two blocks share any ground: their upright planes' half-planes together leave an area."""
    import shapely

    big = 1.0e7
    poly = shapely.box(-big, -big, big, big)
    for _side, (nx, ny, _nz, d) in [*a, *b]:
        ln = float(np.hypot(nx, ny))
        if ln < 1e-12:
            continue
        n = np.array([nx, ny]) / ln
        c = -(d / ln) * n
        t = np.array([-n[1], n[0]])
        far = 4 * big
        poly = poly.intersection(shapely.Polygon([c + t * far, c + t * far + n * far, c - t * far + n * far,
                                                  c - t * far]))  # fmt: skip
        if poly.is_empty:
            return False
    return poly.area > 1e-9


def combine(work_area_blocks: list, section_blocks: list, plan_blocks: list) -> list:
    """The cuts on at once, as one list of blocks. 0.44 (Fen 261210: "I think work area should process first, then
    section should process on the work area"): the work area's pieces, and a cutting section's blocks within them
    (each section block with each piece: their planes together); either alone when the other is off. A plan is
    with a section as the work area is with both (0.71.0)."""
    wa, sec, pl = work_area_blocks, section_blocks, plan_blocks
    if pl:
        sec = [s + q for s in sec for q in pl if meets(s, q)] if sec else pl
    if not wa:
        return sec
    if not sec:  # (no section, or its line not drawn yet: the work area alone)
        return wa
    both = [s + w for s in sec for w in wa if meets(s, w)]
    return both or wa  # (a section wholly outside the work area: the work area alone, never everything)


def kept(blocks, points) -> np.ndarray:
    """Which points (n, 3) the blocks keep (any block's every plane); no blocks: all."""
    pts = np.asarray(points, float)
    if not blocks:
        return np.ones(len(pts), bool)
    out = np.zeros(len(pts), bool)
    for blk in blocks:
        ok = np.ones(len(pts), bool)
        for _side, (nx, ny, nz, d) in blk:
            ok &= pts @ np.array([nx, ny, nz]) + d >= -1e-9
        out |= ok
    return out
