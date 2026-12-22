"""Balance within box (0.19.3; four tries in 0.20.0, Fen 261202): the ground inside a box
regraded so that at every elevation band the cut and the fill (against the analysis's comparison
terrain) net out.

Fen 261201: "redraws the contour lines in 2D, such that at each elevation the net cut and net fill
balance out to zero or slight"; the slopes are "the slopes on the actual surface (ie. the distance
between contours lines)". Fen 261202: the smoothed try first and switched on; "draw straight lines
between where each contour line hits the edges of the box"; "1-2 totally different tries to see
what strategies are available ... a wild card"; "a variable that when turned up tries more wildly
varying options"; up, down, or both ways with no base; the slopes win over the balance.

Why it works: in a band [lo, hi) a cell's fill less its cut is clip(new, lo, hi) - clip(old, lo,
hi), so a band nets out when the new ground has as much area above each elevation as the old. Any
surface whose cells take the old cells' elevations, rearranged, nets out at every elevation; what
the cells that don't change add (the box's edge, the design's own changes when kept, the analysis's
area outside the box) is made up for by shifting the elevations handed out (target_heights).

The tries differ in the ORDER the cells take those elevations, i.e. the shape of the contours:
 1. Smoothed: the design's ground, smoothed again and again (the contours rounded off);
 2. Straight: the ground the box's edge alone gives (a TIN of the edge: straight contours between
    where each one meets the edge or the base);
 3. Least earth moved: the ground as it is (each cell keeps its rank: the least change there is);
 4. Wild card: one tilted plane fitted to the edge (every contour straight and parallel).
Variety (0..1) is how far tries 2 and 4 go toward their own shape from try 1's. Each is then held
to the steepest slope (the slopes win); its TIN, built as the Terrain Operation will build it, is
measured at the DEM's cells and corrected until each foot nets out within a tolerance (1 yd³, 1 m³);
a foot that can't is named.

What is written: a TIN operation per try (the first switched on, the rest off): its breaks the new
contours at every band edge, spot elevations on a grid, its boundary the outline of where the
ground changes.
"""

from __future__ import annotations

import numpy as np
import shapely

from . import kinds
from .analysis import DEFAULTS as ANALYSIS_DEFAULTS
from .balance import MAX_CELLS, BalanceError, BalanceResult, Basin, _blur, _contours
from .pset_cache import cached_pset

# kept with the analysis (analysis.DEFAULTS): within_direction ("up" or "down" from within_base,
# or "both": no base), within_base (true elevation), within_min_slope and within_max_slope
# (percent, of the ground: the spacing of the contours), within_smooth (0..1, try 1's smoothing),
# within_variety (0..1), within_keep (the design's own changes in the box stay; off by default),
# bal_box (the box, WKT, local coordinates)
DEFAULTS = {k: v for k, v in ANALYSIS_DEFAULTS.items() if k.startswith("within_")}
TRIES = ("smoothed", "straight", "least earth moved", "wild card: parallel")
CHECKS = 4  # a try's TIN measured and corrected at most this many times


def tolerance(project) -> float:
    """How far a foot may end from even, in project units³: 1 yd³ (feet), 1 m³ (meters)."""
    u = project.length_unit
    side = 1.0 if u.is_metric else 0.9144
    return (side / u.metres) ** 3


def _rearrange(z, free, target, by_shape=True):
    """Each free cell takes the target elevation of its rank (target sorted, one per free cell).
    by_shape: ranked by the ground lightly smoothed first (cells left level by the slopes would be
    ranked row by row otherwise, and their contours drawn as stair-steps)."""
    out = z.copy()
    zz = np.where(np.isfinite(z), z, np.nan)
    if by_shape:
        near, wide = _blur(zz, 1.0), _blur(zz, 4.0)  # (inside a wide level patch the near blur ties too)
        order = np.lexsort((z[free], wide[free], near[free]))
    else:
        order = np.lexsort((_blur(zz, 1.0)[free], z[free]))
    v = np.empty(len(order))
    v[order] = target
    out[free] = v
    return out


def target_heights(zr_free, fixed_net, step, n_fix=40, allowed=(-np.inf, np.inf)):
    """Elevations for the free cells (sorted, one each) so that every band [lo, lo + step) nets out
    with the cells that stay: the free cells' summed clipped heights in each band are the old ones
    less what the staying cells already add there (fixed_net: {lo: their fill less cut, in
    cell-heights}). Worked on the area-above curve F(z) (how many free cells stand above z): each
    band's F is shifted by what it must give, kept between 0 and every cell, never rising with z,
    and corrected until the bands agree; then read back as one elevation per cell. Bands outside
    allowed (the base) aren't asked to give anything."""
    zs_sorted = np.sort(zr_free)
    n = len(zs_sorted)
    lows = sorted(fixed_net)
    top = max(float(zs_sorted[-1]), max(lows, default=zs_sorted[-1]) + step) + 2 * step
    bottom = min(float(zs_sorted[0]), min(lows, default=zs_sorted[0])) - 2 * step
    dz = step / n_fix
    z = np.arange(bottom, top + dz, dz)
    mid = z + dz / 2
    F_r = n - np.searchsorted(zs_sorted, mid, side="right")  # free cells above each slice, old
    # the change of F is one smooth curve g over every band (hats centred on the bands, so no band
    # edge gets a jump: a jump would heap cells there, a terrace at every whole foot), its integral
    # over each band what that band must give
    first = np.floor(bottom / step) * step
    edges = np.arange(first, top + step, step)
    centres = edges[:-1] + step / 2
    K = len(centres)
    gives = np.zeros(K)
    for k, lo in enumerate(edges[:-1]):
        key = min(fixed_net, key=lambda x: abs(x - lo), default=None)
        if key is not None and abs(key - lo) < 1e-6 and allowed[0] - 1e-9 <= lo and lo + step <= allowed[1] + 1e-9:
            gives[k] = -fixed_net[key]
    A = step * (0.75 * np.eye(K) + 0.125 * (np.eye(K, k=1) + np.eye(K, k=-1)))

    def curve(b):
        c = np.linalg.solve(A, b)
        return np.interp(mid, np.concatenate([[centres[0] - step], centres, [centres[-1] + step]]),
                         np.concatenate([[0.0], c, [0.0]]))  # fmt: skip

    band_of = np.clip(np.floor((mid - first) / step).astype(int), 0, K - 1)
    old_int = np.bincount(band_of, F_r * dz, minlength=K)
    goal = old_int + gives
    cells_goal = np.array([float((np.clip(zs_sorted, lo, lo + step) - lo).sum()) for lo in edges[:-1]]) + gives
    need = n - np.arange(n) - 0.5
    b = gives.copy()
    for _outer in range(10):  # (read back as cells, the bands differ a little: corrected on the cells)
        bb = b.copy()
        for _round in range(12):  # (clipped to 0..n and made never rising, the bands drift: corrected)
            F = np.minimum.accumulate(np.clip(F_r + curve(bb), 0.0, n))
            err = goal - np.bincount(band_of, F * dz, minlength=K)
            if np.abs(err).max() < 1e-4 * n * step:
                break
            bb = bb + err
        # one elevation per cell: the r-th lowest cell has n - r cells at or above it
        t = np.interp(need, F[::-1], mid[::-1] + dz / 2)  # (F falls with z: read it reversed)
        t = np.clip(np.sort(t), allowed[0], allowed[1])
        got = np.array([float((np.clip(t, lo, lo + step) - lo).sum()) for lo in edges[:-1]])
        miss = cells_goal - got
        if np.abs(miss).max() < 1e-3 * step * max(n, 1) ** 0.5:
            break
        goal = goal + miss
        b = bb + miss
    # many cells at one elevation (often right on a band edge, where the contours are drawn) would
    # draw stair-stepped contours along the cells: spread each such group by a hair (its mean kept),
    # in rank order, so the contour follows the smoothed ground
    vals, start, counts = np.unique(t, return_index=True, return_counts=True)
    if (counts > 1).any():
        pos = np.arange(n) - np.repeat(start, counts)
        frac = (pos + 0.5) / np.repeat(counts, counts) * 2 - 1
        t = t + np.where(np.repeat(counts, counts) > 1, frac, 0.0) * min(0.02, step / 50)
    return t


def _hold_slopes(z, free, smax, cell, passes=4):
    """No free cell steeper than smax to its 8 neighbors: pulled within reach of them."""
    if smax <= 0:
        return z
    ny, nx = z.shape
    out = z.copy()
    steps = [(dj, di, smax * cell * np.hypot(dj, di)) for dj in (-1, 0, 1) for di in (-1, 0, 1) if dj or di]
    for _ in range(passes):
        hi = np.full(z.shape, np.inf)
        lo = np.full(z.shape, -np.inf)
        pad = np.pad(out, 1, constant_values=np.nan)
        for dj, di, reach in steps:
            nb = pad[1 + dj : 1 + dj + ny, 1 + di : 1 + di + nx]
            ok = np.isfinite(nb)
            hi = np.where(ok, np.minimum(hi, nb + reach), hi)
            lo = np.where(ok, np.maximum(lo, nb - reach), lo)
        with np.errstate(invalid="ignore"):  # (NaN outside the box)
            mid = np.where(hi >= lo, np.clip(out, lo, hi), (hi + lo) / 2)  # (both can't hold: halfway)
        out = np.where(free, mid, out)
    return out


def _slopes(z, ok, cell):
    """The ground's slope at each cell (rise over run)."""
    gy, gx = np.gradient(np.where(ok, z, np.nan), cell)
    return np.hypot(gx, gy)


def band_net(z, zr, ok, step, lows, area):
    """{band low: fill less cut} of z against zr over the cells ok (project units³)."""
    a, b = z[ok], zr[ok]
    return {lo: float((np.clip(a, lo, lo + step) - np.clip(b, lo, lo + step)).sum() * area) for lo in lows}


def _edge_points(basin, z, free, most=4000):
    """The cells that stay, next to the cells that change: (n, 3) x, y, z."""
    ok = np.isfinite(z) & basin.inside
    pad = np.pad(free, 1)
    near = np.zeros_like(free)
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            near |= pad[1 + dj : 1 + dj + free.shape[0], 1 + di : 1 + di + free.shape[1]]
    edge = ok & ~free & near
    pts = np.column_stack([basin.X[edge], basin.Y[edge], z[edge]])
    if len(pts) > most:
        pts = pts[:: int(np.ceil(len(pts) / most))]
    return pts


def straight(basin, z, free, ring=None, step=1.0):
    """The ground of straight contours (Fen 261202: "draw straight lines between where each contour
    line hits the edges of the box"): for each band edge L, where the box's edge crosses L, the ends
    of each stretch of edge above L joined by a straight line (on a convex box lines of different
    elevations can't cross: their stretches nest); a cell between the lines of L and L + step takes
    an elevation between them by its distance to each. ring: (n, 3) points along the box's edge in
    order (x, y, true z); without it, or where a cell can't be placed, the TIN of the edge."""
    tin_like = _edge_tin(basin, z, free)
    if ring is None or len(ring) < 8 or not np.isfinite(ring[:, 2]).all():
        return tin_like
    zr = ring[:, 2]
    lo = np.floor(zr.min() / step) * step
    levels = np.arange(lo + step, zr.max(), step)
    if not len(levels):
        return tin_like
    q = shapely.points(basin.X[free], basin.Y[free])
    above = np.zeros(len(q), int)  # how many levels' higher ground each cell is in
    chords = {}
    for L in levels:
        up = zr >= L
        if up.all() or not up.any():
            continue
        # the stretches of edge above L (the ring is closed: rolled to start below L)
        start = int(np.argmin(up))
        u = np.roll(up, -start)
        pts = np.roll(ring, -start, axis=0)
        edges = np.flatnonzero(np.diff(u.astype(int)))
        lines, regions = [], []
        for k in range(0, len(edges) - 1, 2):
            i0, i1 = edges[k], edges[k + 1]  # (below at i0, above from i0 + 1 to i1, below after)
            a = _crossing(pts[i0], pts[i0 + 1], L)
            b = _crossing(pts[i1], pts[(i1 + 1) % len(pts)], L)
            arc = np.vstack([a[None], pts[i0 + 1 : i1 + 1, :2], b[None]])
            lines.append(shapely.LineString([a, b]))
            if len(arc) >= 3:
                regions.append(shapely.Polygon(arc).buffer(0))
        if not lines:
            continue
        chords[L] = shapely.MultiLineString(lines)
        inside = np.zeros(len(q), bool)
        for r in regions:
            inside |= shapely.contains(r, q)
        above += inside
    if not chords:
        return tin_like
    levs = sorted(chords)
    v = np.full(len(q), np.nan)
    base_level = lo + above * step  # the highest level whose higher ground holds the cell
    for L in [lo] + levs:
        m = np.isclose(base_level, L)
        if not m.any():
            continue
        below_line, above_line = chords.get(L), chords.get(L + step)
        if below_line is None or above_line is None:
            continue
        d0 = shapely.distance(q[m], below_line)
        d1 = shapely.distance(q[m], above_line)
        v[m] = L + step * d0 / np.maximum(d0 + d1, 1e-9)
    miss = ~np.isfinite(v)
    v[miss] = tin_like[free][miss]
    out = z.copy()
    out[free] = v
    return out


def _crossing(p, q, L):
    """Where the edge from p to q (x, y, z) crosses elevation L."""
    t = (L - p[2]) / (q[2] - p[2]) if q[2] != p[2] else 0.5
    t = min(max(t, 0.0), 1.0)
    return np.array([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])])


def _edge_tin(basin, z, free):
    """The ground the edge alone gives: a TIN of the cells around the free ones; None if too few."""
    pts = _edge_points(basin, z, free)
    if len(pts) < 3:
        return None
    tris = shapely.get_parts(shapely.delaunay_triangles(shapely.MultiPoint(pts)))
    if not len(tris):
        return None
    corners = np.array([np.asarray(t.exterior.coords)[:3] for t in tris])  # (m, 3, 3)
    tree = shapely.STRtree(tris)
    q = np.column_stack([basin.X[free], basin.Y[free]])
    pi, ti = tree.query(shapely.points(q), predicate="intersects")
    out = z.copy()
    v = np.full(len(q), np.nan)
    a, b, c = corners[ti, 0], corners[ti, 1], corners[ti, 2]
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    det = np.where(np.abs(det) < 1e-12, np.nan, det)
    w1 = ((b[:, 1] - c[:, 1]) * (q[pi, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (q[pi, 1] - c[:, 1])) / det
    w2 = ((c[:, 1] - a[:, 1]) * (q[pi, 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (q[pi, 1] - c[:, 1])) / det
    v[pi] = w1 * a[:, 2] + w2 * b[:, 2] + (1 - w1 - w2) * c[:, 2]
    miss = ~np.isfinite(v)  # (outside every triangle: the nearest edge point's)
    if miss.any():
        d = np.hypot(q[miss, None, 0] - pts[None, :, 0], q[miss, None, 1] - pts[None, :, 1])
        v[miss] = pts[np.argmin(d, axis=1), 2]
    out[free] = v
    return out


def parallel(basin, z, free):
    """One tilted plane fitted to the cells around the free ones (every contour straight and
    parallel: the wild card); None if too few."""
    pts = _edge_points(basin, z, free)
    if len(pts) < 3:
        return None
    A = np.column_stack([pts[:, 0], pts[:, 1], np.ones(len(pts))])
    coef, *_ = np.linalg.lstsq(A, pts[:, 2], rcond=None)
    out = z.copy()
    out[free] = coef[0] * basin.X[free] + coef[1] * basin.Y[free] + coef[2]
    return out


def solve(basin: Basin, zr, free, step, smax, smin, start, sigma=0.0, rounds=3, name="Balance within",
          allowed=(-np.inf, np.inf), extra=None, by_shape=True) -> BalanceResult:  # fmt: skip
    """The new ground for one try. zr: the comparison terrain on the basin's grid; free: the cells
    that may change (the rest stay as the design has them, and the free cells make up for them);
    start: the ground whose order the free cells take (its contours' shapes); sigma, rounds: how much
    it's smoothed along the way. extra: {band low: project units³} more for the free cells to make
    up for (outside the box; what the written TIN came out off by). The slopes win: the last step
    holds them. Returns a BalanceResult with z1, rows (before and after per band) and notes."""
    ok = basin.inside & np.isfinite(basin.g0) & np.isfinite(zr)
    free = free & ok
    g0 = np.where(ok, basin.g0, np.nan)
    res = BalanceResult(name)
    area = basin.cell**2
    stay = ok & ~free
    lows_all = np.arange(np.floor(np.nanmin(np.minimum(g0, zr)[ok]) / step) * step,
                         np.nanmax(np.maximum(g0, zr)[ok]) + step, step)  # fmt: skip
    fixed = {float(lo): v / area for lo, v in band_net(g0, zr, stay, step, lows_all, area).items()}
    for lo, v in (extra or {}).items():
        near = min(fixed, key=lambda x: abs(x - lo))
        if abs(near - lo) < 1e-6:
            fixed[near] += v / area
    target = target_heights(zr[free], fixed, step, allowed=allowed)
    z = np.where(free, start, g0)
    for _ in range(rounds):
        if sigma > 0:
            z = np.where(free, _blur(z, sigma), g0)
        z = _rearrange(z, free, target, by_shape)
        z = _hold_slopes(z, free, smax, basin.cell)
    z = _hold_slopes(_rearrange(z, free, target, by_shape), free, smax, basin.cell, passes=8)  # (the slopes win)
    if allowed[0] > -np.inf or allowed[1] < np.inf:
        z = np.where(free, np.clip(z, allowed[0], allowed[1]), z)
    res.z1 = z
    lows = list(np.arange(np.floor(np.nanmin(np.minimum(z, zr)[ok]) / step) * step,
                          np.nanmax(np.maximum(z, zr)[ok]), step))  # fmt: skip
    before = band_net(g0, zr, ok, step, lows, area)
    after = band_net(z, zr, ok, step, lows, area)
    for lo in lows:
        if abs(before[lo]) > 1e-6 or abs(after[lo]) > 1e-6:
            res.rows.append({"low": float(lo), "before": before[lo], "after": after[lo]})
    changed = free & (np.abs(z - g0) > 0.02)  # (a quarter inch)
    if not changed.any():
        res.notes.append(f"{name}: nothing changes: the ground in the box already nets out this way")
        return res
    new_s, old_s = (_slopes(v, ok, basin.cell)[changed] for v in (z, g0))
    fine = np.isfinite(new_s) & np.isfinite(old_s)
    new_s, old_s = new_s[fine], old_s[fine]
    if len(new_s):
        steep = float((new_s > smax * 1.05).mean())
        if steep > 0.01:
            was = float((old_s > smax * 1.05).mean())
            res.notes.append(f"{name}: {100 * steep:.0f}% of the regraded ground is steeper than {100 * smax:g}% "
                             f"(it was {100 * was:.0f}%)")  # fmt: skip
        flat = float((new_s < smin * 0.95).mean()) if smin > 0 else 0.0
        if flat > 0.01:
            was = float((old_s < smin * 0.95).mean())
            res.notes.append(f"{name}: {100 * flat:.0f}% of the regraded ground is flatter than {100 * smin:g}% "
                             f"(it was {100 * was:.0f}%)")  # fmt: skip
    res.footprint = _outline(basin, changed, ok)
    if res.footprint is None:
        res.notes.append(f"{name}: nothing changes on the terrain inside the box")
        return res
    res.contours = _contours(basin, z, changed, step)
    every = 3
    ny, nx = z.shape
    pick = changed & (np.arange(nx)[None] % every == 0) & (np.arange(ny)[:, None] % every == 0)
    res.spots = np.column_stack([basin.X[pick], basin.Y[pick], z[pick]])
    return res


def _cells(basin, mask):
    """The cells of mask as one polygon: each row's runs of cells joined into a rectangle first
    (a union of every cell took 30 s on Fen's 261201 box; of the runs, well under one)."""
    c = basin.cell / 2
    rects = []
    for j in np.flatnonzero(mask.any(axis=1)):
        row = np.concatenate([[False], mask[j], [False]]).astype(int)
        d = np.diff(row)
        for i0, i1 in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True):
            y = basin.Y[j, i0]
            rects.append(shapely.box(basin.X[j, i0] - c, y - c, basin.X[j, i1 - 1] + c, y + c))
    return shapely.union_all(rects, grid_size=basin.cell / 100) if rects else shapely.Polygon()


def _outline(basin, changed, ok):
    """Where the ground changes, as a smooth outline (no cell stair-steps, Fen 261202), with small
    islands of unchanged ground inside taken in; kept on the terrain (a box over the terrain's edge
    gave "The TIN boundary reaches past the starting terrain", Fen 261201) and in the box."""
    c = basin.cell / 2
    fp = _cells(basin, changed)
    fp = fp.buffer(basin.cell * 1.5, join_style="round", quad_segs=4).buffer(-basin.cell * 0.5, quad_segs=4)
    on_ground = _cells(basin, ok).buffer(-c - basin.cell * 0.05, join_style="mitre")
    fp = fp.intersection(basin.box).intersection(on_ground)
    small = 25 * basin.cell**2
    parts = []
    for g in shapely.get_parts(fp):
        if g.geom_type != "Polygon" or g.area <= basin.cell**2:
            continue
        holes = [r for r in g.interiors if shapely.Polygon(r).area > small]
        parts.append(shapely.Polygon(g.exterior, holes))
    if not parts:
        return None
    fp = shapely.union_all(parts).simplify(basin.cell / 4)
    return None if fp.is_empty else fp


class Fine:
    """The box at the DEM's own cells: what a try comes to once written (its TIN, built as the
    Terrain Operation builds it), measured band by band against the comparison terrain."""

    def __init__(self, project, sid, box, cell, ground):
        from .sampling import GradeSampler

        self.project, self.sid = project, sid
        self.basin = Basin(project, sid, box, cell, ground.finished, anchor=ground.anchor)
        self.zr = ground.on(self.basin)
        self.ok = self.basin.inside & np.isfinite(self.basin.g0) & np.isfinite(self.zr)
        self.xy = np.column_stack([self.basin.X[self.ok], self.basin.Y[self.ok]])
        self.start = ground.start or GradeSampler(project, sid).sample  # (what the TIN's edge stands on)
        self.spacing = ground.spacing or cell  # (the TIN built at the Refresh's own spacing)

    def written(self, res):
        """The try's ground at the DEM's cells as its TIN gives it (the design's outside the TIN)."""
        from . import tin
        from .sampling import TinSampler
        from .terrain import Tin

        oh = float(self.project.origin[2])
        z = self.basin.g0.copy()
        if res.footprint is None or res.footprint.is_empty:
            return z
        breaks = [np.column_stack([np.asarray(g.coords)[:, :2], np.full(len(g.coords), lv - oh)])
                  for lv, lines in res.contours for g in lines]  # fmt: skip
        spots = res.spots - [0, 0, oh] if res.spots is not None else np.zeros((0, 3))
        prm = dict(tin.DEFAULTS, **tin._unit_defaults(self.project))
        pts, tris, domain = tin.build_surface({"breaks": breaks, "spots": spots, "boundary": res.footprint},
                                              self.start, self.spacing, prm)  # fmt: skip
        inside = shapely.contains_xy(domain, self.xy[:, 0], self.xy[:, 1])
        zz = np.asarray(TinSampler(Tin(pts, tris, None)).sample(self.xy[inside]), float) + oh
        v = z[self.ok]
        idx = np.nonzero(inside)[0]
        good = np.isfinite(zz)
        v[idx[good]] = zz[good]
        z[self.ok] = v
        return z

    def nets(self, z, step):
        lows = np.arange(np.floor(np.nanmin(np.minimum(z, self.zr)[self.ok]) / step) * step,
                         np.nanmax(np.maximum(z, self.zr)[self.ok]) + step, step)  # fmt: skip
        return band_net(z, self.zr, self.ok, step, lows, self.basin.cell**2)


class Ground:
    """The two terrains, read as the analysis reads them (each tile at full resolution): this
    state's ground and the one it's compared with (the analysis's "against"). so_far: z(xy), local,
    of the terrain as it stands at a Balance operation's place in a Refresh (the operations before
    it applied), instead of the state's finished ground; spacing: that Refresh's TIN spacing."""

    def __init__(self, project, sid, against, grid, so_far=None, spacing=None):
        from . import compare

        self.project = project
        self.finished = compare.sampler(project, sid, against, grid, finished=True)
        if so_far is not None:
            self.finished = _Fn(so_far, self.finished.size)
        self.reference = compare.sampler(project, sid, against, grid)
        self.start = so_far
        self.spacing = spacing
        self.anchor = None  # (a DEM point, once cell() has looked)

    def cell(self, box) -> float:
        """The DEM's cell: from its record, else from a tile's points under the box."""
        from . import compare, survey

        c = box.centroid
        key = tuple(np.floor(np.array([c.x, c.y]) / self.reference.size).astype(np.int64).tolist())
        t = self.reference._tile(key) or getattr(self.finished, "_tile", lambda k: None)(key)
        pts = t.p if t is not None else None
        self.anchor = tuple(pts[0, :2]) if pts is not None and len(pts) else None  # (a DEM point)
        if survey.reference(self.project):
            return float(min(compare.cell_size(self.project)))
        return float(min(compare.cell_size(self.project, pts)))

    def on(self, basin: Basin):
        """The comparison terrain on the basin's grid (true elevations)."""
        zr = np.full(basin.X.shape, np.nan)
        ok = basin.inside
        zr[ok] = np.asarray(self.reference.sample(np.column_stack([basin.X[ok], basin.Y[ok]])), float)
        return zr + float(self.project.origin[2])


class _Fn:
    """A z(xy) function as a sampler (.sample)."""

    def __init__(self, z, size):
        self.sample, self.size = z, size


class Setup:
    """What every try in a box shares: the grid, both terrains on it, which cells may change, the
    base, what the analysis's area outside the box adds, and the measurer at the DEM's cells."""

    def __init__(self, project, sid, ground, step, box, params, checked=True, outside=None):
        prm = dict(DEFAULTS, **(params or {}))
        if box is None or box.is_empty:
            raise BalanceError("Set the box first: select a polygon (QGIS) or a closed curve (Blender)")
        self.smax = float(prm["within_max_slope"]) / 100.0
        self.smin = float(prm["within_min_slope"]) / 100.0
        if self.smax <= 0 or self.smin < 0 or self.smin > self.smax:
            raise BalanceError("The slopes: the gentlest at least 0, the steepest more than 0 and above the gentlest")
        self.project, self.step, self.box, self.prm = project, step, box, prm
        cell_dem = ground.cell(box)
        cell = max(cell_dem, float(np.sqrt(box.area / MAX_CELLS)))
        self.basin = basin = Basin(project, sid, box, cell, ground.finished)
        self.zr = zr = ground.on(basin)
        ok = basin.inside & np.isfinite(basin.g0) & np.isfinite(zr)
        free = ok & (basin.dist > cell * 0.75)  # (the edge stays: the new ground meets the old there)
        if prm.get("within_keep", False):  # the design's own changes stay; the ground around makes up for them
            free &= np.abs(basin.g0 - zr) <= 0.02
        way = prm.get("within_direction", "up")
        self.allowed = (-np.inf, np.inf)
        if way in ("up", "down"):
            base = float(prm.get("within_base") or 0.0)
            if way == "up":
                free &= (zr >= base) & (basin.g0 >= base)
                self.allowed = (base, np.inf)
            else:
                free &= (zr < base) & (basin.g0 < base)
                self.allowed = (-np.inf, base)
        if free.sum() < 9:
            raise BalanceError("Too little of the box can change: draw it bigger, check the base elevation, or "
                               "switch off Keep the design's changes")  # fmt: skip
        self.free = free
        self.g0 = np.where(ok, basin.g0, np.nan)
        self.tol = tolerance(project)
        self.fine = Fine(project, sid, box, cell_dem, ground) if checked else None
        self.extra0 = {}
        if outside is not None and not outside.is_empty and outside.area > 9 * cell_dem**2:
            try:  # the analysis's area outside the box: its cut and fill made up for in the box too
                far = Fine(project, sid, outside, max(cell_dem, float(np.sqrt(outside.area / 400_000))), ground)
                self.extra0 = {lo: v for lo, v in far.nets(far.basin.g0, step).items() if abs(v) > 1e-6}
            except BalanceError:
                self.extra0 = {}
        self.ring = _ring(project, ground, box, cell)

    def shape(self, word):
        """How a try orders the cells: its start, smoothing and rounds (TRIES)."""
        prm, basin, g0, free = self.prm, self.basin, self.g0, self.free
        variety = float(np.clip(prm.get("within_variety", 0.7), 0.0, 1.0))
        sigma = (0.25 + 1.75 * float(np.clip(prm["within_smooth"], 0.0, 1.0))) * 2.0  # cells
        if word == "smoothed":
            return dict(start=g0, sigma=sigma, rounds=8)
        if word == "least earth moved":
            return dict(start=g0, sigma=0.0, rounds=2, by_shape=False)
        start = straight(basin, g0, free, self.ring, self.step) if word == "straight" else parallel(basin, g0, free)
        if start is None:
            return None
        return dict(start=np.where(free, (1 - variety) * g0 + variety * start, g0), sigma=0.0, rounds=3)

    def solve(self, word, name) -> BalanceResult:
        """One try, checked (when measured) and its feet left off named."""
        how = self.shape(word)
        if how is None:
            res = BalanceResult(name)
            res.notes.append(f"{name}: left out: too little ground around the box's edge to shape it from")
            return res
        args = (self.basin, self.zr, self.free, self.step, self.smax, self.smin)
        res = solve(*args, name=name, allowed=self.allowed, extra=self.extra0, **how)
        if self.fine is not None and res.footprint is not None:
            res = _checked(res, self.fine, *args, name, self.allowed, self.extra0, how, self.tol)
        res.misses = [(x["low"], x["after"]) for x in res.rows if _regraded_band(x["low"], self.step, self.allowed)
                      and abs(x["after"]) > self.tol]  # fmt: skip
        res.outside = bool(self.extra0)
        res.regraded, res.step = self.allowed, self.step
        return res


def run(project, sid, against, grid, step, box, params, checked=True, outside=None, progress=None,
        ground=None) -> list:  # fmt: skip
    """The four tries inside the box (local polygon), measured against the terrain `against` (as
    the analysis: compare.choices). outside: the rest of the analysis's area (local polygon) whose
    cut and fill the box also makes up for. checked: each try's TIN measured at the DEM's cells and
    corrected (its rows are then those measurements). Returns [BalanceResult], the first enabled."""
    say = progress or (lambda *_a: None)
    setup = Setup(project, sid, ground or Ground(project, sid, against, grid), step, box, params, checked, outside)
    out = []
    for n, word in enumerate(TRIES, 1):
        say(None, f"Working out try {n} of {len(TRIES)}: {word}")
        res = setup.solve(word, f"Balance within {n} ({word})")
        res.enabled = n == 1  # (the first switched on, Fen 261202)
        out.append(res)
    return out


def _ring(project, ground, box, cell):
    """Points along the box's edge, in order, with the design's ground there: (n, 3) true z."""
    ring = box.exterior if box.geom_type == "Polygon" else box.convex_hull.exterior
    n = max(16, int(ring.length / cell))
    xy = np.array([ring.interpolate(t, normalized=True).coords[0][:2] for t in np.linspace(0, 1, n, endpoint=False)])
    z = np.asarray(ground.finished.sample(xy), float) + float(project.origin[2])
    return np.column_stack([xy, z])


def _regraded_band(lo, step, allowed):
    return allowed[0] - 1e-9 <= lo and lo + step <= allowed[1] + 1e-9


def _checked(res, fine, basin, zr, free, step, smax, smin, name, allowed, extra0, how, tol):
    """The try's TIN, built as the Terrain Operation will build it, measured at the DEM's cells
    and corrected (up to CHECKS times) until each regraded foot nets out within tol; the best kept,
    its rows those measurements."""
    try:
        before = fine.nets(fine.basin.g0, step)
        got = fine.nets(fine.written(res), step)
    except kinds.OperationError as e:  # (said; the try is kept as worked out)
        res.notes.append(f"{name}: couldn't check it as its TIN will build it ({e})")
        return res

    def off(nets):
        bad = [abs(v + extra0.get(lo, 0.0)) for lo, v in nets.items() if _regraded_band(lo, step, allowed)]
        return max(bad, default=0.0)

    best, best_got = res, got
    extra = dict(extra0)
    for _check in range(CHECKS - 1):
        if off(got) <= tol:
            break
        for lo, v in got.items():
            extra[lo] = extra.get(lo, 0.0) + v + extra0.get(lo, 0.0)
        res = solve(basin, zr, free, step, smax, smin, name=name, allowed=allowed, extra=extra, **how)
        if res.footprint is None:
            break
        got = fine.nets(fine.written(res), step)
        if off(got) < off(best_got):
            best, best_got = res, got
    best.rows = [{"low": float(lo), "before": before.get(lo, 0.0) + extra0.get(lo, 0.0),
                  "after": v + extra0.get(lo, 0.0)}
                 for lo, v in sorted(best_got.items())
                 if abs(v) > 1e-6 or abs(before.get(lo, 0.0)) > 1e-6]  # fmt: skip
    return best


def describe(res: BalanceResult, convert, unit) -> list[str]:
    """Plain words: how far the worst regraded foot is off before and after, any foot that still
    is, the feet the base keeps it from (not regraded), and each band's net."""
    if not res.rows:
        return res.notes
    mine = [r for r in res.rows if _regraded_band(r["low"], res.step, res.regraded)]
    others = [r for r in res.rows if r not in mine]
    worst = max((abs(r["after"]) for r in mine), default=0.0)
    was = max((abs(r["before"]) for r in mine), default=0.0)
    out = [f"{res.name}{' (switched on)' if res.enabled else ''}: the most any regraded foot is off by goes "
           f"from {convert(was):,.1f} to {convert(worst):,.1f} {unit}"
           + (" (counting the analysis's area outside the box)" if res.outside else "")]  # fmt: skip
    for lo, v in res.misses:
        out.append(f"  {lo:g}–{lo + res.step:g}: still {convert(v):+,.1f} {unit} (the slope limits or the base "
                   "hold it)")  # fmt: skip
    if others:
        side = "above" if res.regraded[1] < np.inf else "below"
        nets = ", ".join(f"{r['low']:g}–{r['low'] + res.step:g} {convert(r['after']):+,.1f}" for r in others)
        out.append(f"  Not regraded ({side} the base): {nets} {unit}")
    for r in mine:
        out.append(f"  {r['low']:g}–{r['low'] + res.step:g}: net {convert(r['before']):+,.1f} before, "
                   f"{convert(r['after']):+,.1f} after")  # fmt: skip
    return out + res.notes


# ---------------------------------------------------------------- the tries as terrain operations

KIND = "balance"
_BEFORE: dict = {}  # (id(project), sid, analysis guid): z(xy) of the terrain before that analysis's tries


def add_try(project, sid, word: str, n: int, settings: dict, enabled: bool):
    """A Balance try as a terrain operation in sid (Fen 261202: "have the Balance iterations ...
    run at the end of the terrain operations, so it takes into account any operations happening
    before"): worked out at each Refresh from the terrain as it stands at its place in the list.
    settings: the analysis guid, name, box and outside (WKT), against, band and the within_* values."""
    import json

    import ifcopenshell.api

    from . import grading, operations, states
    from .project import Chunk
    from .tin import _set_rep

    m = project.model
    name = f"Balance within {n} ({word}): {settings.get('analysis_name', '')}".rstrip(": ")
    el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
    el.PredefinedType = "USERDEFINED"
    el.ObjectType = "Ridge Balance"
    ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
    project._set_pset(el, "Ridge_Operation", {
        "RidgeKind": KIND,
        "Order": float(operations.next_order(project, sid)),
        "Enabled": bool(enabled),
        "Params": json.dumps(dict(settings, **{"try": word}), sort_keys=True),
        "Id": grading.next_tag(project, KIND),
    })  # fmt: skip
    pt = m.createIfcCartesianPoint([0.0, 0.0, 0.0])
    _set_rep(project, el, [m.createIfcShapeRepresentation(project.context("Axis"), "Reference", "Point", [pt])])
    project.assign_chunk(el, Chunk.TERRAIN)
    states.mark_added_in_state(project, el, sid)
    return el


def try_settings(el) -> dict:
    import json

    raw = (cached_pset(el, "Ridge_Operation") or {}).get("Params") or "{}"
    return json.loads(raw)


def tries_of(project, sid, analysis_guid) -> list:
    """The Balance tries an analysis made, in sid's list."""
    from . import operations

    return [el for el in operations.operations(project, sid)
            if operations.kind(el) == KIND and try_settings(el).get("analysis") == analysis_guid]  # fmt: skip


@kinds.register
class BalanceOperation(kinds.OperationKind):
    """One Balance try, worked out at Refresh (balance_within)."""

    key = KIND
    label = "Balance"
    pset = "Ridge_Operation"

    def signature(self, project, el, sid) -> list:
        import json

        return [json.dumps(try_settings(el), sort_keys=True)]

    def reach(self, project, el, sid, grade):
        box = shapely.from_wkt(try_settings(el).get("box") or "POLYGON EMPTY")
        return None if box.is_empty else box.buffer(10.0)

    def apply(self, run, el) -> None:
        from . import tin
        from .sampling import TinSampler
        from .survey import SurveyGrid
        from .terrain import Tin

        project, sid = run.project, run.sid
        st = try_settings(el)
        box = shapely.from_wkt(st.get("box") or "POLYGON EMPTY")
        outside = shapely.from_wkt(st["outside"]) if st.get("outside") else None
        spacing = float(np.sqrt(run.start.cell_area()))
        so_far = run.sampler()
        _BEFORE[(id(project), sid, st.get("analysis"))] = run.start.sampler(dict(run.current))
        run.step(0.05, f"{run.name}: working out the new contours")
        try:
            ground = Ground(project, sid, st.get("against", "start"), SurveyGrid(project), so_far, spacing)
            setup = Setup(project, sid, ground, float(st.get("band", 1.0)), box, st, True, outside)
            res = setup.solve(st.get("try", "smoothed"), el.Name or "Balance")
        except BalanceError as e:
            raise kinds.OperationError(str(e)) from e
        report = {"rows": res.rows, "misses": res.misses, "notes": res.notes, "outside": res.outside,
                  "regraded": [float(v) for v in res.regraded], "step": res.step}  # fmt: skip
        if res.footprint is None:
            run.record(el, report=report)
            return
        oh = float(project.origin[2])
        breaks = [np.column_stack([np.asarray(g.coords)[:, :2], np.full(len(g.coords), lv - oh)])
                  for lv, lines in res.contours for g in lines]  # fmt: skip
        spots = res.spots - [0, 0, oh] if res.spots is not None else np.zeros((0, 3))
        prm = dict(tin.DEFAULTS, **tin._unit_defaults(project))
        run.step(0.5, f"{run.name}: building the regraded ground")
        pts, tris, domain = tin.build_surface({"breaks": breaks, "spots": spots, "boundary": res.footprint},
                                              so_far, spacing, prm)  # fmt: skip
        surf = TinSampler(Tin(pts, tris, None))
        for key in list(run.keys()):
            if not domain.intersects(run.start.box(key)):
                continue
            after = tin.apply_to_tile(run.before(key), surf, domain)
            if after is not None:
                run.replace(key, after)
        run.record(el, report=report, domain=domain.wkt)

    def options(self, project, el, sid, v) -> None:
        from . import operations
        from .analysis import volume_units

        st = try_settings(el)
        v.summary.append(
            f"A Balance try ({st.get('try', '')}), worked out at each Refresh from the terrain as it stands here "
            "(after the operations above it). Its settings are the analysis's: change them under Balance "
            "within box and run it again."
        )
        rep = operations.info(project, el).get("report") or {}
        if rep.get("rows") is not None:
            res = BalanceResult(el.Name or "Balance", rows=rep["rows"], notes=rep.get("notes") or [])
            res.misses = [tuple(m) for m in rep.get("misses") or []]
            res.outside = bool(rep.get("outside"))
            res.regraded = tuple(rep.get("regraded") or (-np.inf, np.inf))
            res.step = rep.get("step") or 1.0
            conv, unit = volume_units(project)
            v.summary += [line.strip() for line in describe(res, conv, unit)[: 2 + len(res.misses)]]
        else:
            v.summary.append("Not worked out yet: switch it on and Refresh.")

    def set_option(self, project, el, sid, key, value):
        raise ValueError("A Balance try's settings are its analysis's: change them under Balance within box")


def report_page(project, results, setup, title, conv, unit, reference="the terrain it's measured against",
                around=None):  # fmt: skip
    """The tries side by side on one page (Fen 261202: "a preview report ... the four plans side by
    side with the net cut and fill numbers"). Each try's plan: the reference terrain's contours in
    gray (what it's measured against: Fen 261203, "the gray lines ... should be" the reference), its
    cut and fill against that terrain shaded blue and brown by depth, its new contours, the box; under
    it each foot's net now and after this try, both against the reference, then the earth moved.
    Returns the page (svgpage.SvgPage: .svg(), or svgpage.pdf_of([page]))."""
    from . import cutfill_colours as cc
    from . import report as rp

    pg = rp.SvgPage(title, f"Balance Cut and Fill Volumes: the four tries, each against {reference}")
    n = len(results)
    gap = 16
    colw = (rp.W - 2 * rp.MARGIN - gap * (n - 1)) / n
    top = rp.MARGIN + 70
    plan_h = colw * 1.05
    basin = setup.basin
    area = basin.cell**2
    ok = basin.inside & np.isfinite(setup.zr)
    lows = sorted({r["low"] for res in results for r in res.rows
                   if _regraded_band(r["low"], setup.step, setup.allowed)})  # fmt: skip
    # the key: blue cut, brown fill, pale to full depth
    kx = rp.W - rp.MARGIN - 24 - rp.SHADES * 16
    for row, (name, ramp) in enumerate((("cut", cc.CUT_RAMP), ("fill", cc.FILL_RAMP))):
        yy = rp.MARGIN + 6 + row * 13
        pg.text(kx, yy + 8, name, size=9, fill=rp.GREY)
        for k in range(rp.SHADES):
            pg.rect(kx + 24 + k * 16, yy, 16, 9, fill=rp.shade(ramp, k))
    pg.text(rp.W - rp.MARGIN, rp.MARGIN + 45, f"pale: a little · dark: {rp.DEPTH_FULL:g} or more", size=8,
            fill=rp.GREY, anchor="end")  # fmt: skip

    def shaded(v, dz):
        for sign, ramp in ((-1, cc.CUT_RAMP), (1, cc.FILL_RAMP)):
            sel = ok & np.isfinite(dz) & (np.sign(dz) == sign) & (np.abs(dz) > 0.05)  # (rounding left out)
            step = np.minimum((np.abs(dz) / rp.DEPTH_FULL * rp.SHADES).astype(int), rp.SHADES - 1)
            for k in range(rp.SHADES):
                g = _cells(basin, sel & (step == k))
                if not g.is_empty:
                    pg.path(v.path_of(g), fill=rp.shade(ramp, k))

    def moved(dz):
        dz = np.where(ok & np.isfinite(dz), dz, 0.0)
        return conv(float(-dz[dz < 0].sum() * area)), conv(float(dz[dz > 0].sum() * area))

    now = setup.g0 - setup.zr
    for k, res in enumerate(results):
        x0 = rp.MARGIN + k * (colw + gap)
        pg.text(x0, top, res.name, size=12, weight="bold")
        if around is not None:  # (0.25, Fen 261204: the context, and the terrain out to the plan's edge)
            v = rp.PlanView(setup.box.bounds, x0, top + 8, colw, plan_h, room=rp.ROOM)
            around.draw(pg, v, setup.box, setup.step)
        else:
            v = rp.PlanView(setup.box.bounds, x0, top + 8, colw, plan_h)
        if res.z1 is not None:
            shaded(v, res.z1 - setup.zr)
        for _lv, lines in _contours(basin, setup.zr, ok, setup.step):  # the reference's, in grey
            for g in lines:
                for pts in v.line_pts(g):
                    pg.polyline(pts, stroke="#9a9a9a", width=0.5)
        for _lv, lines in res.contours:  # this try's new contours
            for g in lines:
                for pts in v.line_pts(g):
                    pg.polyline(pts, stroke=rp.INK, width=0.9)
        pg.path(v.path_of(setup.box), stroke="#333333", width=0.8)
        y = top + plan_h + 28
        after = {r["low"]: r["after"] for r in res.rows}
        was = {r["low"]: r["before"] for r in res.rows}
        pg.text(x0, y, "each foot's net", size=9, fill=rp.GREY)
        pg.text(x0 + colw * 0.62, y, "now", size=9, anchor="end", fill=rp.GREY)
        pg.text(x0 + colw, y, "this try", size=9, anchor="end", fill=rp.GREY)
        y += 15
        for lo in lows:
            val = conv(after.get(lo, 0.0))
            bad = abs(after.get(lo, 0.0)) > setup.tol
            pg.text(x0, y, f"{lo:g}–{lo + setup.step:g}", size=10)
            pg.text(x0 + colw * 0.62, y, f"{conv(was.get(lo, 0.0)):+,.1f}", size=10, anchor="end", fill=rp.GREY)
            pg.text(x0 + colw, y, f"{val:+,.1f} {unit}", size=10, anchor="end", fill="#c62828" if bad else rp.INK,
                    weight="bold" if bad else "normal")  # fmt: skip
            y += 15
        c0, f0 = moved(now)
        pg.text(x0, y + 6, f"Against {reference}: now cut {c0:,.0f}, fill {f0:,.0f} {unit}", size=9, fill=rp.GREY)
        if res.z1 is not None:
            c1, f1 = moved(res.z1 - setup.zr)
            y += 15
            pg.text(x0, y + 6, f"after this try: cut {c1:,.0f}, fill {f1:,.0f} {unit}", size=9, fill=rp.INK)
        for note in res.notes[:2]:
            y += 16
            text = note[len(res.name) + 2 :] if note.startswith(res.name + ": ") else note
            pg.text(x0, y + 6, text[:70], size=9, fill=rp.GREY)
    return pg
