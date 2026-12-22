"""New Contours (0.18.6, Fen 261130; 0.18.7): the contours that changed between two terrains.

Two terrains are chosen as for cut and fill (ridge_core.compare's ids: a phase's starting or
ending terrain). The To terrain's contours are traced where it differs from the From terrain,
and a piece of one counts as new where both:

* it has **moved**: the From terrain's contour at the same elevation is farther away than
  "Moved at least" (2 ft by default), so a contour lying where it was is never new; and
* the ground under it **changed** by more than the variance (1 inch by default).

0.18.6 used only the second (Fen 261201: "changed contours that didn't change, and unchanged
contours that should have changed"): on steep banks a few inches up or down is a contour moved a
few inches, drawn as new where it lay on the old one; on a flat field a few inches is a contour
moved fifty feet, left out. The From terrain's contours are read from the changed tiles and the
ones round them, so a contour crossing a tile's edge finds its old self next door.

Derived for display, never stored; what's chosen is a view setting of the session."""

from __future__ import annotations

import numpy as np
import shapely

from . import compare, contours, terrain
from .sampling import TinSampler

VARIANCE_FT = 1.0 / 12.0  # 1 inch
MOVED_FT = 0.0  # (0.64.0: off by default; the old contour's band decides what is new)
# 0.60.2 (Fen 261214: "When I export the DXF file, or run the "new contours", its a little shakey"): the contours as
# drawn, whole pieces kept or left out, smoothed; and the region where the ground changed (also the overall limit
# of grading)
SMOOTH_FT = 0.12  # zig-zags smaller than this taken out (the terrain's ½ ft grid shows as a wobble)
KEEP_DEG = 25.0  # a corner turning more than this is the ground's own (a pad's or paving's edge): kept sharp
MIN_PIECE_FT = 3.0  # a new contour's piece shorter than this is left out (a scrap, not a line)
MIN_AREA_SQFT = 25.0  # where the ground changed: a patch smaller than this is a speck, a hole smaller is filled


def view_of(project, sid, which) -> dict:
    """{tile key: element} of a terrain id ("start:<phase>" or "<phase>")."""
    return compare.reference_view(project, sid, which)


def _surface(el, grid):
    return terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)


def changed(project, sid, start, end, grid, interval=1.0, variance=None, moved=None, base=None):
    """(segments (n, 2, 3) local, levels (n,)): the To terrain's contours that moved more than
    moved (project units) from where they were and where the ground changed more than variance
    (project units). grid: a SurveyGrid (the DEM tiles at full resolution). base: a `baseline.Baseline` (0.88.0;
    the one chosen in the project when None, False for none): inside what it covers the old contours are the
    survey's own lines, and each new contour is cut to where the ground changed and tied onto the survey's line of
    its level."""
    ft = 0.3048 / project.length_unit.metres
    variance = VARIANCE_FT * ft if variance is None else float(variance)
    moved = MOVED_FT * ft if moved is None else float(moved)
    a, b = view_of(project, sid, start), view_of(project, sid, end)
    offset = (-project.origin[2]) % interval  # (at true elevations)
    diff = [k for k in sorted(set(a) & set(b)) if not terrain.same(a[k], b[k])]
    if not diff:
        return np.zeros((0, 2, 3)), np.zeros(0)
    # the From terrain's contours: the changed tiles and the ones round them
    near = {(i + di, j + dj) for i, j in diff for di in (-1, 0, 1) for dj in (-1, 0, 1)} & set(a)
    old_s, old_l = [], []
    surfaces = {}
    for k in sorted(near):
        ta = _surface(a[k], grid)
        surfaces[k] = ta
        s, lev = terrain.contour_segments(ta.points, ta.triangles, interval, offset, snap=contours.snap(project))
        if len(s):
            old_s.append(s[:, :, :2])
            old_l.append(lev)
    old_s = np.concatenate(old_s) if old_s else np.zeros((0, 2, 2))
    old_l = np.round(np.concatenate(old_l), 6) if old_l else np.zeros(0)
    if base is None:
        from . import baseline

        try:
            base = baseline.read(project, interval=interval)
        except Exception as e:  # noqa: BLE001 (said: then the From terrain's own contours, as until 0.88)
            from . import log

            log.caught(e, "New Contours: the baseline contours")
            base = None
    base = base or None
    if base is not None:
        from . import baseline

        old_s, old_l = baseline.existing(base, old_s, old_l)
        old_l = np.round(old_l, 6)
    segs, levels = [], []
    for k in diff:
        tb = _surface(b[k], grid)
        s, lev = terrain.contour_segments(tb.points, tb.triangles, interval, offset, snap=contours.snap(project))
        if len(s):
            segs.append(s)
            levels.append(lev)
    if not segs:
        return np.zeros((0, 2, 3)), np.zeros(0)
    region = changed_region(project, sid, start, end, grid, variance)
    return finish(np.concatenate(segs), np.concatenate(levels), region, old_s, old_l, moved, ft, base)


def changed_region(project, sid, start, end, grid, variance=None):
    """Where the ground changed between two terrains by more than variance (project units): one shape, its specks
    and small holes cleaned away, or None (0.60.2, Fen 261214: the new contours "a little shakey", "The limit of
    grading do not appear to include TIN operations"): read from the two terrains themselves, so every operation
    that changed the ground counts, a TIN, a wall, an Area or an Alignment alike."""
    ft = 0.3048 / project.length_unit.metres
    variance = VARIANCE_FT * ft if variance is None else float(variance)
    a, b = view_of(project, sid, start), view_of(project, sid, end)
    diff = [k for k in sorted(set(a) & set(b)) if not terrain.same(a[k], b[k])]
    cells = []
    g = None
    for k in diff:
        ta, tb = _surface(a[k], grid), _surface(b[k], grid)
        pts = np.asarray(tb.points, float)
        if not len(pts):
            continue
        if g is None:
            g = float(np.clip(min(compare.cell_size(project, pts)), 0.25 * ft, 5.0 * ft))
        lo, hi = pts[:, :2].min(axis=0), pts[:, :2].max(axis=0)
        xs = np.arange(lo[0] + g / 2, hi[0], g)
        ys = np.arange(lo[1] + g / 2, hi[1], g)
        if not len(xs) or not len(ys):
            continue
        gx, gy = np.meshgrid(xs, ys)
        xy = np.column_stack([gx.ravel(), gy.ravel()])
        dz = np.asarray(TinSampler(tb).sample(xy), float) - np.asarray(TinSampler(ta).sample(xy), float)
        on = (np.abs(dz) > variance) & np.isfinite(dz)
        on = on.reshape(gx.shape)
        for r in range(on.shape[0]):  # each row's runs of changed cells, one box each
            row = np.concatenate([[False], on[r], [False]]).astype(np.int8)
            starts = np.flatnonzero(np.diff(row) == 1)
            ends = np.flatnonzero(np.diff(row) == -1)
            y0 = ys[r] - g / 2
            for s0, e0 in zip(starts, ends, strict=True):
                cells.append(shapely.box(xs[s0] - g / 2, y0, xs[e0 - 1] + g / 2, y0 + g))
    if not cells:
        return None
    merged = shapely.union_all(cells).buffer(g, join_style="mitre").buffer(-g, join_style="mitre")
    least = MIN_AREA_SQFT * ft * ft
    parts = []
    for part in shapely.get_parts(merged):
        if part.geom_type != "Polygon" or part.area < least:
            continue
        holes = [h for h in part.interiors if shapely.Polygon(h).area >= least]
        parts.append(shapely.Polygon(part.exterior, holes).simplify(g / 2))
    if not parts:
        return None
    return _smooth_area(shapely.union_all(parts))


def _chaikin(xy, closed, n=2):
    """A line's corners rounded (Chaikin's cutting, n times); an open line keeps its ends."""
    xy = np.asarray(xy, float)
    for _ in range(n):
        if len(xy) < 3:
            return xy
        if closed:
            a, b = xy, np.roll(xy, -1, axis=0)
            q, r = 0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b
            xy = np.column_stack([q, r]).reshape(-1, xy.shape[1])
        else:
            a, b = xy[:-1], xy[1:]
            q, r = 0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b
            xy = np.vstack([xy[:1], np.column_stack([q, r]).reshape(-1, xy.shape[1]), xy[-1:]])
    return xy


def _smooth_area(geom):
    """A region's outlines with the grid's steps rounded off."""
    out = []
    for part in shapely.get_parts(geom):
        if part.geom_type != "Polygon":
            continue
        ext = _chaikin(np.asarray(part.exterior.coords)[:-1, :2], True)
        holes = [_chaikin(np.asarray(h.coords)[:-1, :2], True) for h in part.interiors]
        poly = shapely.make_valid(shapely.Polygon(ext, [h for h in holes if len(h) >= 3]))
        out += [q for q in shapely.get_parts(poly) if q.geom_type == "Polygon" and not q.is_empty]
    return shapely.union_all(out) if out else None


def joined(segs, ndigits=3):
    """Contour segments (n, 2, 2 or 3) of one level joined into whole lines (shapely), their ends snapped together
    first (two tiles' copies of one crossing differ in the last digits, which kept every tile's piece apart)."""
    s = np.round(np.asarray(segs, float)[:, :, :2], ndigits)
    s = s[np.any(s[:, 0] != s[:, 1], axis=1)]
    if not len(s):
        return []
    merged = shapely.line_merge(shapely.multilinestrings(shapely.linestrings(s)))
    return [g for g in shapely.get_parts(merged) if g.geom_type == "LineString" and not g.is_empty]


def smoothed_outside(line, unit_ft=1.0, keep=None) -> list:
    """A contour line's points as drawn, as one or more lines [(n, 2)]: smoothed (smoothed) on natural ground, and
    exactly as traced inside keep, the ground that was designed (0.64.0, Fen 261215: the design is never smoothed;
    only natural ground is). Its pieces meet where it crosses keep's edge."""
    if keep is None or keep.is_empty or not line.intersects(keep):
        return [smoothed(line, unit_ft)]
    out = []
    for part in shapely.get_parts(line.intersection(keep)):
        if part.geom_type == "LineString" and not part.is_empty:
            out.append(np.asarray(part.simplify(SIMPLIFY_FT * unit_ft).coords, float)[:, :2])
    for part in shapely.get_parts(line.difference(keep)):
        if part.geom_type == "LineString" and not part.is_empty:
            out.append(smoothed(part, unit_ft))
    if len(out) < 2:
        return out
    merged = shapely.line_merge(shapely.multilinestrings([shapely.LineString(c) for c in out if len(c) >= 2]))
    return [np.asarray(g.coords, float)[:, :2] for g in shapely.get_parts(merged) if g.geom_type == "LineString"]


def smoothed_segments(segs, levels, keep=None, unit_ft=1.0):
    """(segments (n, 2, 3), levels (n,)) drawn as the DXF draws them (0.70.0, Fen 261215: "scalloped rough
    contours", in QGIS and in Blender): each level's segments joined into lines, smoothed on natural ground and
    exactly as traced inside keep (the ground that was designed, local shapely; None: all natural), then cut into
    segments again at the level's height. The design is never smoothed."""
    segs = np.asarray(segs, float)
    levels = np.asarray(levels, float)
    if not len(segs):
        return segs.reshape(0, 2, 3), levels
    out, outl = [], []
    for level in np.unique(np.round(levels, 6)):
        on = np.abs(levels - level) < 1e-6
        z = float(np.mean(segs[on][:, :, 2]))
        for g in joined(segs[on]):
            for c in smoothed_outside(g, unit_ft, keep):
                if len(c) < 2:
                    continue
                c3 = np.column_stack([c, np.full(len(c), z)])
                out.append(np.stack([c3[:-1], c3[1:]], axis=1))
                outl.append(np.full(len(c) - 1, levels[on][0]))
    if not out:
        return np.zeros((0, 2, 3)), np.zeros(0)
    return np.concatenate(out), np.concatenate(outl)


def designed_ground(project, sid, grid):
    """Where this phase designed the ground (local shapely, or None in the Existing phase or where nothing was):
    what the contours keep exactly as traced while the rest, natural ground, is smoothed (the DXF since 0.64.0,
    QGIS and Blender since 0.70.0)."""
    from . import phases

    pid = phases.phase_of_state(project, sid)
    if pid is None or pid == phases.current_conditions(project):
        return None
    return changed_region(project, sid, f"start:{pid}", pid, grid)


def smoothed(line, unit_ft=1.0) -> np.ndarray:
    """A contour line's points (n, 2) as drawn: zig-zags smaller than SMOOTH_FT taken out and its bends rounded
    (0.60.2, Fen 261214: "a little shakey"), its sharp corners kept where they are (0.62.0, Fen 261214: "The DWG
    export is smoothing the contours too much, see where there is hardscape. That mesh is meant to be tight to the
    hardscape edges, but its swimmy"): it is rounded between corners, never through one. A closed one stays closed."""
    xy = np.asarray(line.simplify(SMOOTH_FT * unit_ft).coords, float)[:, :2]
    closed = len(xy) > 3 and np.allclose(xy[0], xy[-1])
    if closed:
        xy = xy[:-1]
    if len(xy) < 3:
        return np.vstack([xy, xy[:1]]) if closed and len(xy) else xy
    prev = np.roll(xy, 1, axis=0) if closed else np.vstack([xy[:1], xy[:-1]])
    nxt = np.roll(xy, -1, axis=0) if closed else np.vstack([xy[1:], xy[-1:]])
    a, b = xy - prev, nxt - xy
    turn = np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1))))
    sharp = turn > KEEP_DEG
    if not closed:
        sharp[[0, -1]] = True  # (its ends stay too)
    corners = np.flatnonzero(sharp)
    if closed and not len(corners):
        out = _chaikin(xy, True)
        return np.vstack([out, out[:1]])
    if closed:  # (start at a corner, so every piece runs corner to corner)
        xy = np.roll(xy, -int(corners[0]), axis=0)
        sharp = np.roll(sharp, -int(corners[0]))
        xy, sharp = np.vstack([xy, xy[:1]]), np.append(sharp, True)
        corners = np.flatnonzero(sharp)
    pieces = []
    for i, j in zip(corners[:-1], corners[1:], strict=True):
        piece = _chaikin(xy[i : j + 1], False)
        pieces.append(piece if not pieces else piece[1:])
    return np.vstack(pieces)


BAND_FT = 0.03  # the new contour within this of the old one at its level lies on it (C, 0.64.0)
GAP_FT = 3.0  # two new pieces of one contour less than this apart along it are drawn as one
SIMPLIFY_FT = 0.01  # points along a straight run taken out (the shape itself kept: the design is never smoothed)


def finish(to_segs, to_levels, region, from_segs, from_levels, moved, unit_ft=1.0, base=None):
    """New contours as drawn (0.64.0, Fen 261215: "lets try your idea!"): at each level, the To terrain's contour
    with what lies on the From terrain's contour of that level (within BAND_FT) taken away. What is left is new,
    and each piece of it ends where it leaves the old contour and where it joins it again (its tie-ins: the new
    line meets the old one, with no gap and no overlap). Then pieces less than GAP_FT apart along one contour are
    drawn as one, a piece where the ground did not change (outside region) or shorter than a scrap is left out,
    and, with moved (project units, 0: off), a piece that never strays farther than that from the old contour.
    Designed ground is not smoothed. Returns (segments (n, 2, 3), levels (n,)) at the contours' levels."""
    from shapely import ops

    to_segs = np.asarray(to_segs, float)
    to_levels = np.asarray(to_levels, float)
    empty = (np.zeros((0, 2, 3)), np.zeros(0))
    if not len(to_segs) or region is None or region.is_empty:
        return empty
    shapely.prepare(region)
    lev_r = np.round(to_levels, 6)
    old_l = np.round(np.asarray(from_levels, float), 6) if len(from_levels) else np.zeros(0)
    old_xy = np.asarray(from_segs, float)[:, :, :2] if len(from_segs) else np.zeros((0, 2, 2))
    least, band_w, gap = MIN_PIECE_FT * unit_ft, BAND_FT * unit_ft, GAP_FT * unit_ft
    segs, levels = [], []
    for L in np.unique(lev_r):
        m = lev_r == L
        level = float(to_levels[m][0])
        o = old_l == L
        old = shapely.multilinestrings(joined(old_xy[o])) if o.any() else None
        band = old.buffer(band_w, cap_style="flat") if old is not None and not old.is_empty else None
        if band is not None:
            shapely.prepare(band)
        for line in joined(to_segs[m]):
            off = line.difference(band) if band is not None else line
            if off.is_empty:
                continue
            spans = []
            for piece in shapely.get_parts(shapely.line_merge(off) if off.geom_type == "MultiLineString" else off):
                if piece.geom_type != "LineString" or piece.is_empty:
                    continue
                a = float(line.project(shapely.Point(piece.coords[0])))
                b = float(line.project(shapely.Point(piece.coords[-1])))
                if b < a or abs((b - a) - piece.length) > band_w * 4:  # (a closed line's start inside it)
                    spans.append((None, piece))
                    continue
                spans.append(((a, b), piece))
            ordered = sorted((x for x in spans if x[0] is not None), key=lambda x: x[0][0])
            merged = []
            for (a, b), _piece in ordered:
                if merged and a - merged[-1][1] < gap:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            pieces = [ops.substring(line, a, b) for a, b in merged] + [pc for k, pc in spans if k is None]
            if base is not None:
                # 0.88.0: against a survey's own lines the ground the design left alone is not ON the old contour
                # (its mesh is within its tolerance of the survey, feet sideways on gentle ground), so a new piece
                # would run on over it: each is cut to where the ground changed, and tied on below
                cut = []
                for piece in pieces:
                    if piece.geom_type != "LineString":
                        continue
                    part = piece.intersection(region)
                    part = shapely.line_merge(part) if part.geom_type == "MultiLineString" else part
                    cut += [g for g in shapely.get_parts(part) if g.geom_type == "LineString" and not g.is_empty]
                pieces = cut
            for piece in pieces:
                if piece.geom_type != "LineString" or piece.length < least:
                    continue
                inside = piece.intersection(region).length
                if inside < min(least, 0.5 * piece.length):  # (the ground didn't change under it)
                    continue
                if moved and moved > 0 and old is not None and not old.is_empty:
                    q = shapely.line_interpolate_point(piece, np.linspace(0.0, 1.0, 21), normalized=True)
                    if float(shapely.distance(old, q).max()) <= moved:
                        continue
                xy = np.asarray(piece.simplify(SIMPLIFY_FT * unit_ft).coords, float)[:, :2]
                if len(xy) < 2:
                    continue
                if base is not None:  # (each end onto the survey's line of this level)
                    from . import baseline

                    xy = baseline.tie(base, xy, L, baseline.TIE_FT * unit_ft)
                pts = np.column_stack([xy, np.full(len(xy), level)])
                segs.append(np.stack([pts[:-1], pts[1:]], axis=1))
                levels.append(np.full(len(pts) - 1, level))
    if not segs:
        return empty
    return np.concatenate(segs), np.concatenate(levels)


def pick(to_segs, to_levels, from_segs, from_levels, ground, variance, moved):
    """The rule, whoever traced the contours (QGIS traces them as it shows them, with GDAL: Fen
    261201): of the To terrain's contour segments, those where the ground changed more than
    variance and the From terrain's contour at the same level is farther than moved.
    to_segs (n, 2, 2 or 3), to_levels (n,), from_segs (m, 2, 2 or 3), from_levels (m,), ground (n,)
    the change in height under each To segment. Returns (segments, levels)."""
    to_segs = np.asarray(to_segs, float)
    to_levels = np.asarray(to_levels, float)
    if not len(to_segs):
        return to_segs, to_levels
    ground = np.asarray(ground, float)
    keep = ground > variance
    mid = to_segs.mean(axis=1)[:, :2]
    old_xy = np.asarray(from_segs, float)[:, :, :2] if len(from_segs) else np.zeros((0, 2, 2))
    old_l = np.round(np.asarray(from_levels, float), 6)
    lev_r = np.round(to_levels, 6)
    far = np.full(len(to_segs), np.inf)
    for L in np.unique(lev_r[keep]):
        m = keep & (lev_r == L)
        o = old_l == L
        if not o.any():
            continue
        tree = shapely.STRtree(shapely.linestrings(old_xy[o]))
        (q, _t), d = tree.query_nearest(shapely.points(mid[m]), return_distance=True, all_matches=False)
        dd = np.full(int(m.sum()), np.inf)
        dd[q] = d
        far[m] = dd
    keep &= far > moved
    return to_segs[keep], to_levels[keep]


def overlay(project, sid, which, grid, interval=1.0):
    """Contours Overlay (0.18.8, Fen 261201: "a simple overlay that shows a reference set of
    contours"): the chosen terrain's contours (ids as for cut and fill), where it differs from the
    ending terrain shown (elsewhere they would lie exactly on the normal contours).
    (segments (n, 2, 3) local, levels (n,)) at true elevations."""
    ref = view_of(project, sid, which)
    shown = terrain.terrain_view(project, sid, "FINISHED")
    offset = (-project.origin[2]) % interval
    segs, levels = [], []
    for k in sorted(ref):
        if terrain.same(shown.get(k), ref[k]):
            continue
        t = _surface(ref[k], grid)
        s, lev = terrain.contour_segments(t.points, t.triangles, interval, offset, snap=contours.snap(project))
        if len(s):
            segs.append(s)
            levels.append(lev)
    if not segs:
        return np.zeros((0, 2, 3)), np.zeros(0)
    return np.concatenate(segs), np.concatenate(levels)
