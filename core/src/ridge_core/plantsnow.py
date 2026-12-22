"""Snow on a plant's model (0.99.0, Fen 261220: "If it was possible to see how botaniq adds snow to a normal tree, if
you could reverse engineer that and just have ridge do something on any of the trees, that would be amazing").

What Botaniq does (its winter trees, measured against the same tree for summer): the summer model unchanged, vertex
for vertex, and closed lumps of snow added on top in a snow material of their own; the snow's area about an eighth to
a third of the leaves'. Ridge does the same to any model: the surfaces facing up and open to the sky (from above,
the highest of what is there at each spot, within a little), and on them flattened lumps, dome over a flat base,
each a few hundredths of the model's height across, so many that together they cover about COVER of what holds snow.
Made once a model (every plant of a species shares its model), in the model's own units.

A model of Botaniq's for winter ("bq_Tree_<Species>_<letter>_winter") is used instead when there is one
(`winter_partner`): its snow is made by hand.

0.100.0 (Fen 261220: "the snow spots are too large and oval shaped"): the lumps were a twelfth of the tree's height
across and flat, and lay on the model's leaves even when the leaves were not shown, so in winter they floated.
Now (`on_model`) the snow goes on what is shown, by part: on the leaves (an evergreen's, or any still on) small,
round lumps (`LUMP`); on the wood a coat along the top of each branch, as thick as the branch allows
(`coat`), its edges on the bark.

0.102.0 (Fen 261220: "if we are doing snow internally, its like it should drop from above, and sit on any exposed
branches"): snow falls from above. Each surface's exposure (`exposure`): how much of it the sky sees, from straight
above and from a little to each side (snow falls slanting), worked out once a model by a height map from each of those
directions. The leaves are whitened in their own material by it (`snow_cover`'s whiteness; Blender: the attribute
"ridge_snow", the leaves' materials mixed towards white by it), so the snow is only where a leaf really is, never on
the empty corners of its card; no lumps. The wood's coat only where it is exposed. The model with snow is made once
and kept in the .blend (as before): its pictures for Simple textured and Billboard are rendered from it."""

from __future__ import annotations

import re

import numpy as np

UP_LEAST = 0.2  # a surface facing up less than this holds no snow
COVER = 0.9  # of the area that holds snow, this much is covered (the lumps overlap: they merge into drifts)
LUMP = 0.016  # a lump's radius, of the model's height (0.99.0: 0.085, too large)
COAT = 0.014  # the coat on a branch at most this thick, of the model's height (0.105.14: 0.006, too thin)
COAT_ROOM = 0.9  # ... and at most this much of the branch's own size there (0.105.14: half of it)
# 0.105.14 (Fen 261222: "the accumulation of snow on trees is now too thin ... clumping on evergreens. On deciduous
# without leaves it would obviously be a bit thinner with the branching but still a little thicker clumping
# especially on the thick branches"): clumps, as Botaniq's winter trees have them
CLUMP = 0.013  # a clump's radius on exposed foliage, of the model's height (0.105.14: 0.035, too big)
CLUMP_COVER = 0.5  # of the foliage that holds snow, this much lies under clumps (the rest is whitened)
CLUMP_UP = 0.35  # foliage facing up (either side of its card) at least this much holds a clump
CLUMP_MOST = 6000  # clumps on the foliage at most a model
WOOD_CLUMP = 1.3  # a clump on a branch: this many times the branch's own size there across, at most CLUMP
WOOD_CLUMP_LEAST = 0.004  # ... and none on a twig smaller than this, of the model's height
WOOD_CLUMP_COVER = 0.6  # of the thick branches' tops, this much lies under clumps
WOOD_CLUMP_MOST = 4000
COAT_UP = 0.35  # a branch's surface facing up at least this much holds the coat
COAT_MOST = 60000  # triangles of coat at most a model (the steepest-up first)
MOST = 8000  # lumps at most a model
SIDES = 8  # a lump's rings: this many corners
OUTER = 0.55  # the crown's outer shell: this far out from its middle, of its widest at that height, or more
FALL = (0.0, 15.0)  # the snow falls straight down and slanting this many degrees ...
FALL_TURNS = 6  # ... from this many directions around
GRID = 160  # the height map's cells across the model
SEEN = 0.02  # a point lies under the snow when it is within this much of the model's height below the top there
WHITE_UP = 0.15  # a leaf facing up at least this much whitens (more, the more it faces up)


def exposure(verts, tris, height: float | None = None) -> np.ndarray:
    """Each triangle's exposure to falling snow, 0 to 1: of the directions snow falls from (FALL, FALL_TURNS), the
    share from which its middle is the top of the model there (within SEEN of the height). A height map a direction,
    of points on every triangle (its corners, the middles of its edges, its middle)."""
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris):
        return np.zeros(0)
    height = float(height or np.ptp(verts[:, 2])) or 1.0
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    mid = (a + b + c) / 3.0
    pts, grid = _cover_points(a, b, c, float(max(np.ptp(verts[:, 0]), np.ptp(verts[:, 1]), 1e-9)))
    dirs = [(0.0, 0.0)]
    for deg in FALL[1:]:
        t = np.tan(np.radians(deg))
        dirs += [(t * np.cos(k * 2 * np.pi / FALL_TURNS), t * np.sin(k * 2 * np.pi / FALL_TURNS))
                 for k in range(FALL_TURNS)]  # fmt: skip
    seen = np.zeros(len(tris))
    n = grid + 1
    for dx, dy in dirs:
        # looked at along the fall: a point lands where it would be at height 0
        px, py = pts[:, 0] - dx * pts[:, 2], pts[:, 1] - dy * pts[:, 2]
        mx, my = mid[:, 0] - dx * mid[:, 2], mid[:, 1] - dy * mid[:, 2]
        lx, ly = float(px.min()), float(py.min())
        cell = max(float(px.max() - lx), float(py.max() - ly), 1e-9) / grid
        ix = np.clip(((px - lx) / cell).astype(np.int64), 0, n - 1)
        iy = np.clip(((py - ly) / cell).astype(np.int64), 0, n - 1)
        top = np.full(n * n, -np.inf)
        np.maximum.at(top, ix * n + iy, pts[:, 2])
        jx = np.clip(((mx - lx) / cell).astype(np.int64), 0, n - 1)
        jy = np.clip(((my - ly) / cell).astype(np.int64), 0, n - 1)
        seen += mid[:, 2] >= top[jx * n + jy] - SEEN * height
    return seen / len(dirs)


def _cover_points(a, b, c, span, most: int = 48, budget: int = 6_000_000) -> tuple:
    """(points on every triangle, the height map's cells across): the points close enough together (half a cell)
    that the map has no holes under a big triangle, a triangular grid of k steps a side by its longest edge (at most
    `most`); the map made coarser (from GRID) until they number at most `budget`."""
    longest = np.maximum(np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)),
                         np.linalg.norm(a - c, axis=1))  # fmt: skip
    grid = GRID
    while True:
        ks = np.clip(np.ceil(longest / max(span / grid * 0.5, 1e-12)).astype(np.int64), 1, most)
        total = 4 * len(ks) + int(((ks + 1) * (ks + 2) // 2)[ks > 1].sum())
        if total <= budget or grid <= 16:
            break
        grid = max(16, int(grid / 1.5))
    out = [a, b, c, (a + b + c) / 3.0]
    for k in np.unique(ks[ks > 1]):
        sel = ks == k
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        keep = (i + j) <= k
        u, v = (i[keep] / k)[None, :, None], (j[keep] / k)[None, :, None]
        A, B, C = a[sel][:, None, :], b[sel][:, None, :], c[sel][:, None, :]
        out.append((A + u * (B - A) + v * (C - A)).reshape(-1, 3))
    return np.concatenate(out), grid


def snow_cover(verts, tris, roles=None) -> tuple:
    """Snow falling on a model (0.102.0): (coat verts, coat tris, each triangle's whiteness 0 to 1). The coat on the
    wood that is exposed; the whiteness on the leaves, flowers and fruit facing up and exposed (0 elsewhere). roles:
    as on_model's (None: all of it leaves)."""
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    none = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    if not len(tris):
        return *none, np.zeros(0)
    roles = np.full(len(tris), "leaves", dtype=object) if roles is None else np.asarray(roles, dtype=object)
    height = float(np.ptp(verts[:, 2])) if len(verts) else 0.0
    open_ = exposure(verts, tris, height)
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    nrm = np.cross(b - a, c - a)
    area2 = np.linalg.norm(nrm, axis=1)
    up = np.abs(np.where(area2 > 0, nrm[:, 2] / np.maximum(area2, 1e-30), 0.0))  # (a leaf's card: either side up)
    soft = (roles != "wood") & (roles != "snow")
    white = np.where(soft, open_ * np.sqrt(np.clip((up - WHITE_UP) / (1.0 - WHITE_UP), 0.0, 1.0)), 0.0)
    wood = (roles == "wood") & (open_ >= 0.5)
    cv, ct = coat(verts, tris[wood], height=height) if wood.any() else none
    kv, kt = clumps(verts, tris, open_, roles, height)
    if len(kt):
        cv, ct = np.concatenate([cv, kv]), np.concatenate([ct, kt + len(cv)]).astype(np.int64)
    return cv, ct, white


def clumps(verts, tris, open_, roles, height: float, seed: int = 0) -> tuple:
    """Clumps of snow on a model (0.105.14): (verts, tris) of closed pillows. On the foliage open to the sky and
    facing up, a clump CLUMP of the height across, give or take, over CLUMP_COVER of it (an evergreen's boughs); on
    the wood open to the sky, clumps as wide as the branch they lie on, so the thick limbs carry thick ones and the
    twigs none (a bare tree: thinner, but clumped along its big branches)."""
    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris) or height <= 0:
        return empty
    roles = np.asarray(roles, dtype=object)
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    nrm = np.cross(b - a, c - a)
    area2 = np.linalg.norm(nrm, axis=1)
    upz = np.where(area2 > 0, nrm[:, 2] / np.maximum(area2, 1e-30), 0.0)
    rng = np.random.default_rng(seed)
    at_all, r_all, h_all = [], [], []

    def place(weight, radius, cover, most):
        total = float(weight.sum())
        if total <= 0:
            return
        mean_r2 = float((weight * radius**2).sum() / total)
        area = float((np.where(weight > 0, area2 * 0.5, 0.0)).sum())
        count = int(min(most, max(1, round(cover * area / (np.pi * max(mean_r2, 1e-30))))))
        pick = rng.choice(len(tris), size=count, p=weight / total)
        u, v = 1 / 3 + rng.uniform(-0.2, 0.2, count), 1 / 3 + rng.uniform(-0.2, 0.2, count)
        at_all.append(a[pick] + u[:, None] * (b[pick] - a[pick]) + v[:, None] * (c[pick] - a[pick]))
        r = radius[pick] * rng.uniform(0.7, 1.4, count)
        r_all.append(r)
        h_all.append(r * rng.uniform(0.4, 0.6, count))  # (low pillows: 0.105.15, they stood like caps)

    soft = (roles != "wood") & (roles != "snow")
    leaf = soft & (open_ >= 0.5) & (np.abs(upz) >= CLUMP_UP) & (area2 > 0)
    place(np.where(leaf, area2 * 0.5 * np.abs(upz) * open_, 0.0), np.full(len(tris), CLUMP * height),
          CLUMP_COVER, CLUMP_MOST)  # fmt: skip
    # a branch's own size at a triangle: its shortest edge (round the branch; its long edges run along it)
    girth = np.minimum(np.minimum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)),
                       np.linalg.norm(a - c, axis=1))  # fmt: skip
    wide = np.minimum(WOOD_CLUMP * girth, CLUMP * height)
    limb = (roles == "wood") & (open_ >= 0.5) & (upz >= COAT_UP) & (wide >= WOOD_CLUMP_LEAST * height)
    place(np.where(limb, area2 * 0.5 * upz * wide, 0.0), wide, WOOD_CLUMP_COVER, WOOD_CLUMP_MOST)
    if not at_all:
        return empty
    at, r, h = np.concatenate(at_all), np.concatenate(r_all), np.concatenate(h_all)
    return _domes(at, r, h, rng.uniform(0, 2 * np.pi, len(at)))


def on_model(verts, tris, roles=None, seed: int = 0) -> tuple:
    """The snow on a model as shown: (verts, tris). roles: each triangle's part ("wood", "leaves", "flowers",
    "fruit", "snow"; plant_models.role_of), only the parts shown given; None: all of it leaves (0.99.0's way).
    Lumps on the leaves, flowers and fruit; a coat on the wood; none on a model's own snow."""
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if roles is None:
        return lumps(verts, tris, seed)
    roles = np.asarray(roles, dtype=object)
    height = float(np.ptp(verts[:, 2])) if len(verts) else 0.0
    wood = roles == "wood"
    soft = ~wood & (roles != "snow")
    parts = [lumps(verts, tris[soft], seed, height=height)] if soft.any() else []
    if wood.any():
        parts.append(coat(verts, tris[wood], height=height))
    vs, fs, n = [], [], 0
    for v, f in parts:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    if not vs:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    return np.concatenate(vs), np.concatenate(fs).astype(np.int64)


def coat(verts, tris, height: float | None = None) -> tuple:
    """Snow along the top of the branches: the wood's surfaces facing up (COAT_UP), copied and raised, each point by
    as much as the branch allows there (COAT_ROOM of its triangles' edges around it, COAT of the height at most), the
    coat's edges left on the bark: a ridge of snow along each branch, thicker on the big limbs."""
    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris):
        return empty
    height = float(height or np.ptp(verts[:, 2]))
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    n = np.cross(b - a, c - a)
    area2 = np.linalg.norm(n, axis=1)
    up = np.where(area2 > 0, n[:, 2] / np.maximum(area2, 1e-30), 0.0)
    keep = np.flatnonzero((up >= COAT_UP) & (area2 > 0))
    if not len(keep) or height <= 0:
        return empty
    if len(keep) > COAT_MOST:
        keep = keep[np.argsort(-up[keep], kind="stable")[:COAT_MOST]]
    t = tris[keep]
    used, inv = np.unique(t, return_inverse=True)
    t = inv.reshape(-1, 3)
    p = verts[used].copy()
    # each point's room: half the mean length of the coat's edges at it
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    length = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
    tot, cnt = np.zeros(len(p)), np.zeros(len(p))
    np.add.at(tot, e[:, 0], length)
    np.add.at(tot, e[:, 1], length)
    np.add.at(cnt, e[:, 0], 1)
    np.add.at(cnt, e[:, 1], 1)
    room = COAT_ROOM * tot / np.maximum(cnt, 1)
    # the coat's edge (an edge of one coat triangle only) stays on the bark
    key = np.sort(e, axis=1)
    _u, ix, ec = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    edge = np.zeros(len(p), bool)
    border = key[ec[ix.ravel()] == 1]
    edge[border.ravel()] = True
    lift = np.where(edge, 0.03, 1.0) * np.minimum(room, COAT * height)
    p[:, 2] += lift
    return p, t.astype(np.int64)


def lumps(verts, tris, seed: int = 0, height: float | None = None) -> tuple:
    """The snow on a model: (verts (n, 3), tris (m, 3)) of closed lumps, domes over a flat base sunk a little into the
    foliage; empty when nothing holds any. On what faces up on the crown's outer shell, or is the highest at its spot
    seen from above (Botaniq's snow lies there: the inside of a crown is sheltered)."""
    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(tris):
        return empty
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    n = np.cross(b - a, c - a)
    area2 = np.linalg.norm(n, axis=1)
    up = np.where(area2 > 0, n[:, 2] / np.maximum(area2, 1e-30), 0.0)
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    height = float(height or (hi[2] - lo[2]))
    if height <= 0:
        return empty
    mid = (a + b + c) / 3.0
    axis = (lo[:2] + hi[:2]) / 2.0
    # the crown's outer shell: by height, how far out it reaches
    bins = 20
    vb = np.clip(((verts[:, 2] - lo[2]) / height * bins).astype(np.int64), 0, bins - 1)
    vr = np.hypot(verts[:, 0] - axis[0], verts[:, 1] - axis[1])
    reach = np.zeros(bins)
    np.maximum.at(reach, vb, vr)
    mb = np.clip(((mid[:, 2] - lo[2]) / height * bins).astype(np.int64), 0, bins - 1)
    outer = np.hypot(mid[:, 0] - axis[0], mid[:, 1] - axis[1]) >= OUTER * np.maximum(reach[mb], 1e-9)
    # or the highest at its spot, seen from above
    cell = max(float(max(hi[0] - lo[0], hi[1] - lo[1])) / 40.0, 1e-6)
    key = ((mid[:, 0] - lo[0]) / cell).astype(np.int64) * 100003 + ((mid[:, 1] - lo[1]) / cell).astype(np.int64)
    order = np.argsort(key, kind="stable")
    ks = key[order]
    starts = np.r_[0, np.flatnonzero(np.diff(ks)) + 1]
    tops = np.maximum.reduceat(mid[order, 2], starts)
    top_of = np.empty(len(key))
    top_of[order] = np.repeat(tops, np.diff(np.r_[starts, len(ks)]))
    open_ = mid[:, 2] >= top_of - 0.12 * height
    holds = (up >= UP_LEAST) & (outer | open_) & (area2 > 0)
    if not holds.any():
        return empty
    weight = np.where(holds, area2 * 0.5 * up, 0.0)
    total = float(weight.sum())
    r0 = LUMP * height
    count = int(min(MOST, max(1, round(COVER * total / (np.pi * r0 * r0)))))
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(tris), size=count, p=weight / total)
    # near the middle of its triangle (0.100.0: a leaf's card is mostly empty towards its corners)
    u, v = 1 / 3 + rng.uniform(-0.2, 0.2, count), 1 / 3 + rng.uniform(-0.2, 0.2, count)
    at = a[pick] + u[:, None] * (b[pick] - a[pick]) + v[:, None] * (c[pick] - a[pick])
    r = r0 * rng.uniform(0.6, 1.4, count)
    h = r * rng.uniform(0.6, 0.85, count)  # (0.99.0: 0.3 to 0.5, flat)
    return _domes(at, r, h, rng.uniform(0, 2 * np.pi, count))


def _domes(at, r, h, turn) -> tuple:
    """Closed lumps at `at`: each a dome (radius r, height h, turned by turn) over a flat base sunk a little."""
    count = len(at)
    k = np.arange(SIDES)
    ang = turn[:, None] + 2 * np.pi * k[None, :] / SIDES

    def ring(rad, dz):
        return np.stack([at[:, 0, None] + rad[:, None] * np.cos(ang), at[:, 1, None] + rad[:, None] * np.sin(ang),
                         at[:, 2, None] + dz[:, None] + np.zeros((1, SIDES))], axis=-1)  # fmt: skip

    base_ring = ring(r, -0.15 * h)
    mid_ring = ring(0.78 * r, 0.55 * h)
    apex = at + np.column_stack([np.zeros(count), np.zeros(count), h])
    under = at - np.column_stack([np.zeros(count), np.zeros(count), 0.3 * h])
    per = 2 * SIDES + 2
    vs = np.concatenate([base_ring, mid_ring, apex[:, None, :], under[:, None, :]], axis=1).reshape(-1, 3)
    o = (np.arange(count) * per)[:, None]
    nk = (k + 1) % SIDES
    B, M, A, U = 0, SIDES, 2 * SIDES, 2 * SIDES + 1  # (each lump's base ring, its middle ring, its apex, beneath)

    def tri(p, q, r_):
        return np.stack([np.broadcast_to(p, (count, SIDES)) + o, np.broadcast_to(q, (count, SIDES)) + o,
                         np.broadcast_to(r_, (count, SIDES)) + o], axis=-1)  # fmt: skip

    side = [tri(B + k, B + nk, M + nk), tri(B + k, M + nk, M + k)]
    top = [tri(M + k, M + nk, np.full(SIDES, A))]
    beneath = [tri(B + nk, B + k, np.full(SIDES, U))]
    faces = np.concatenate([*side, *top, *beneath], axis=1)
    return vs, faces.reshape(-1, 3).astype(np.int64)


_BQ = re.compile(r"^bq_([A-Za-z]+)_([A-Za-z-]+)_([A-Z])_(.+?)(?:\.\d{3})?$")


def winter_partner(name: str, names) -> str | None:
    """Botaniq's model for winter of the same species as `name` (a summer one: "..._spring-summer-autumn"), among
    names: the same letter first, else any; None when there is none, or `name` is no Botaniq model."""
    m = _BQ.match(str(name or ""))
    if m is None or "winter" in m.group(4):
        return None
    kind, species, letter = m.group(1), m.group(2), m.group(3)
    found = []
    for other in names:
        o = _BQ.match(str(other))
        if o and o.group(1) == kind and o.group(2) == species and "winter" in o.group(4):
            found.append((o.group(3) != letter, str(other).endswith(tuple(f".{i:03d}" for i in range(1000))),
                          str(other)))  # fmt: skip
    return min(found)[2] if found else None
