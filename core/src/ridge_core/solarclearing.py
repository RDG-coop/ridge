"""Solar clearing (0.93.0, Fen 261217: "place a polygon onto the terrain, and then assign a how much sun I want there
from what month to month. And then the sun position and ridge would calculate what trees need to be cut down to get
that sun to that spot. The trees could either be actual plants, or a point cloud that has tree ids assigned").

A clearing of the Solar kind (`clearing.KIND_SOLAR`): its outline, its phase, the months (`FromMonth`, `ToMonth`) and
the hours of direct sun a day wanted there (`SunHours`; Fen: "Hours of direct sun in a day"). `work_out` finds the
trees in the way and the fewest that, cut, give that sun; the person may tick others or untick some (`Cut`). From its
phase on the trees it cuts are gone (`clearing.removals` for plants, of any phase before it: Fen, "if its in proposed,
should be able to clear existing trees"; `clearing.tree_mask` for a point cloud's trees, by their TreeID).

How it is worked out, kept simple and said:

* **The sun** (`sun`): its height and bearing from the site's latitude (IfcSite), on the 15th of each month, every
  half hour of solar time (noon is when the sun is highest; the clock's hour is not needed to count hours). The map's
  grid north is taken as true north.
* **Where the sun is wanted**: points over the outline (`samples`), half a foot above the ground of the phase.
* **What is in the way**, on a grid of 2 ft cubes round the outline (as far as `REACH_FT`): the ground itself
  (it can't be cut: said apart), each Ridge plant (a tree or shrub at its size at the clearing's phase, its crown
  an ellipsoid from `CROWN_BASE` of its height to its top), and each tree of a point cloud (its own points, by
  TreeID; one that is also a plant brought in from Ridge Points is that plant). Trees off the property (the
  project's property outline) are said, and left standing only when the clearing asks (`KeepOff`, 0.105.19).
* **Leaves** (Fen: "Leaves can be taken into account, surprise me"): a crown in leaf lets `IN_LEAF` of the sun
  through, a deciduous crown out of leaf (its own Leaf out and Leaf fall) `OUT_OF_LEAF`: branches still shade. A point
  cloud's tree with no plant has no dates: in leaf all year.
* **The hours** at a point: each half hour the sun is up and not behind the ground, the product of what each crown on
  the way lets through; averaged over the months. **Enough** when `SHARE` of the points have the hours wanted.
* **Which to cut**: every tree whose crown is in the sun's path for the hours wanted (`SunPath`, 0.105.19: the shape
  the solar banana draws, from every side of the outline, as far as `Reach`). Whole trees.

Nothing of it is stored but the settings, what was found (`Found`: each tree, its name and the hours it takes) and the
trees cut (`Cut`).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np
import shapely
import shapely.affinity
import shapely.ops

from . import log

REACH_FT = 300.0  # trees as far as this from the outline can shade it
VOXEL_FT = 2.0
CROWN_BASE = 0.3  # a plant's crown from this share of its height up
IN_LEAF = 0.1  # sun through a crown in leaf
OUT_OF_LEAF = 0.6  # sun through a deciduous crown out of leaf
# enough: this share of the points have the hours wanted. All of it (0.105.16, Fen 261222: "it should be on all the
# clearing for both, not 80%": the trees cut and the sun's path cleared from a point cloud); 0.8 before
SHARE = 1.0
WORTH_H = 0.05  # a tree is worth cutting for this much more sun a day, on average over the clearing (hours)
STEP_H = 0.5  # hours between two looks at the sun
MIN_ALT = 2.0  # the sun lower than this (degrees): not counted
MOST_SAMPLES = 160
CLOUD_BUDGET = 1_500_000
DAYS = (15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349)  # the 15th of each month, as days of the year
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")  # fmt: skip


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def sun(lat: float, month: int, window=None) -> tuple[np.ndarray, np.ndarray]:
    """(directions (n, 3) toward the sun, unit, x east y north z up; hours of solar time (n,)) on the 15th of `month`
    (1 to 12), every STEP_H while the sun is above MIN_ALT; window (from, to; solar hours): only between them
    (0.105.15, a clearing's time-of-day window)."""
    n = DAYS[month - 1]
    decl = math.radians(23.44) * math.sin(math.radians(360.0 / 365.0 * (284 + n)))
    phi = math.radians(lat)
    hours = np.arange(0.0, 24.0, STEP_H) + STEP_H / 2
    ha = np.radians(15.0 * (hours - 12.0))
    sin_alt = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * np.cos(ha)
    alt = np.arcsin(np.clip(sin_alt, -1, 1))
    az = np.arctan2(np.sin(ha), np.cos(ha) * math.sin(phi) - math.tan(decl) * math.cos(phi)) + math.pi
    up = alt > math.radians(MIN_ALT)
    if window is not None:
        up &= (hours >= window[0]) & (hours <= window[1])
    alt, az = alt[up], az[up]
    d = np.column_stack([np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)])
    return d, hours[up]


def wanted_sun(lat: float, month: int, window, sun_hours: float) -> tuple[np.ndarray, np.ndarray]:
    """`sun`, but only the hours of the day a clearing asks for (0.105.16, Fen 261222: "I don't see why the points
    one would be so far away and different from the tree removal line"): the sun's path cleared out of a point cloud
    was every hour the sun is up, down to 2 degrees above the horizon, while the trees are cut for the hours of sun
    wanted only. The hours wanted are taken round solar noon, when the sun is highest and the least stands in its
    way (inside the time-of-day window, when there is one): 8 h wanted is 8 to 4. None when no sun is wanted."""
    d, h = sun(lat, month, window)
    n = int(round(max(float(sun_hours), 0.0) / STEP_H))
    if n <= 0 or not len(h):
        return d[:0], h[:0]
    if n >= len(h):
        return d, h
    keep = np.sort(np.argsort(np.abs(h - 12.0), kind="stable")[:n])
    return d[keep], h[keep]


def sun_at(lat: float, month: int, hours) -> tuple[np.ndarray, np.ndarray]:
    """(directions (n, 3) toward the sun, unit, x east y north z up; its height in degrees (n,)) on the 15th of
    `month` at each of `hours` (solar time: 12 is the sun due south)."""
    n = DAYS[month - 1]
    decl = math.radians(23.44) * math.sin(math.radians(360.0 / 365.0 * (284 + n)))
    phi = math.radians(lat)
    ha = np.radians(15.0 * (np.asarray(hours, float) - 12.0))
    sin_alt = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * np.cos(ha)
    alt = np.arcsin(np.clip(sin_alt, -1, 1))
    az = np.arctan2(np.sin(ha), np.cos(ha) * math.sin(phi) - math.tan(decl) * math.cos(phi)) + math.pi
    d = np.column_stack([np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)])
    return d, np.degrees(alt)


SUN_BAND_FT = 10.0  # the sun's path as bands of height this thick ...
SUN_TOP_FT = 200.0  # ... up to this far above the clearing's ground (feet; Fen 261222: trees of 100 to 200 ft)
TERRACE_FT = 5.0  # the clearing's ground as level pieces this far apart in height (feet)
OFF_GROUND_FT = 3.0  # a point of a cloud lower than this above the ground under it is the ground's: it stays
_BANDS: dict = {}


def _terraces(project, poly, ft, plane=None) -> list:
    """A clearing's ground as level pieces: [(piece of the outline, its ground's height)], the outline cut by the
    height of the ground under it, TERRACE_FT a step (0.105.15, Fen 261222: "clearing should understand
    topography"). One piece on level ground, or where there is no terrain."""
    from . import states
    from .sampling import GradeSampler

    xy = samples(poly, ft)
    try:
        z = np.asarray(GradeSampler(project, states.BASE).sample(xy), float)
    except Exception:  # noqa: BLE001 (no terrain there: level with the origin)
        z = np.zeros(len(xy))
    if plane is not None:  # (0.105.22: a clearing off the ground: its own plane's heights)
        z = xy[:, 0] * plane[0] + xy[:, 1] * plane[1] + plane[2]
    ok = np.isfinite(z)
    if not ok.any():
        return [(poly, 0.0)]
    z = np.where(ok, z, float(np.mean(z[ok])))
    step = TERRACE_FT * ft
    if float(z.max() - z.min()) < step:  # (level enough: one piece)
        return [(poly, float(z.mean()))]
    bins = np.round(z / step).astype(int)
    reach = max(math.sqrt(poly.area / MOST_SAMPLES), 2.0 * ft)
    out, taken = [], None
    for b in sorted(set(bins.tolist())):
        m = bins == b
        piece = shapely.MultiPoint(xy[m]).buffer(reach * 0.75, 2).intersection(poly)
        if not piece.is_empty:
            out.append((piece, float(z[m].mean())))
            taken = piece if taken is None else taken.union(piece)
    rest = poly.difference(taken) if taken is not None else poly  # (slivers between the pieces: with the nearest)
    if not rest.is_empty and out:
        out.append((rest, float(z.mean())))
    return out or [(poly, float(z.mean()))]


# the way the trees to cut are chosen: raised when it changes, so an older work-out is done again (0.105.19; 3 in
# 0.105.20: the reach 750 ft when not set; 4 in 0.105.31: an Area clearing after it in the list no longer takes its
# trees first, so every solar clearing worked out before is worked out again, once)
RULE = 4
REACH_DEFAULT_FT = 750.0  # (0.105.20, Fen 261222: "Let make the solar banana reach 750 feet by default")
PATH_STEP_H = 0.25  # the sun's path every so many hours (at most)
SECOND_COLOUR = "#B040D8"  # (0.105.40) the Secondary sun's lines, in both apps: apart from the banana's own colors
PATH_BETWEEN = 3  # steps from one month's day to the next's


def _hull(pts) -> np.ndarray:
    """The convex hull of points ((n, 3)) as triangles ((m, 3) indices, facing out). Ridge's own (no scipy in what
    Blender loads): a first tetrahedron, then each point outside it added by replacing the faces it sees with a fan
    from their horizon. Points within a hair of a face are taken as on it."""
    p = np.asarray(pts, float)
    span = float(np.ptp(p, axis=0).max()) or 1.0
    eps = 1e-9 * span
    a = int(np.argmin(p[:, 0]))
    b = int(np.argmax(np.linalg.norm(p - p[a], axis=1)))
    ab = p[b] - p[a]
    c = int(np.argmax(np.linalg.norm(np.cross(p - p[a], ab), axis=1)))
    nrm = np.cross(ab, p[c] - p[a])
    side = (p - p[a]) @ nrm
    dd = int(np.argmax(np.abs(side)))
    if abs(side[dd]) <= eps * np.linalg.norm(nrm):
        return np.zeros((0, 3), np.int64)  # (all in one plane: no solid)
    faces = [(a, b, c), (a, c, dd), (a, dd, b), (b, dd, c)] if side[dd] < 0 else [(a, c, b), (a, dd, c), (a, b, dd),
                                                                                (b, c, dd)]  # fmt: skip
    f = np.array(faces, np.int64)
    done = {a, b, c, dd}
    far = np.argsort(-np.linalg.norm(p - p[[a, b, c, dd]].mean(axis=0), axis=1))  # (the farthest first: fewer redone)
    for q in far:
        q = int(q)
        if q in done:
            continue
        v0, v1, v2 = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
        nn = np.cross(v1 - v0, v2 - v0)
        ln = np.linalg.norm(nn, axis=1)
        sees = ((p[q] - v0) * nn).sum(axis=1) > eps * np.maximum(ln, 1e-300)
        if not sees.any():
            continue
        gone = f[sees]
        edges = np.concatenate([gone[:, [0, 1]], gone[:, [1, 2]], gone[:, [2, 0]]])
        back = {(int(y), int(x)) for x, y in edges}
        rim = [
            (int(x), int(y)) for x, y in edges if (int(x), int(y)) not in back
        ]  # (the horizon: seen from one side)
        f = np.vstack([f[~sees], np.array([(x, y, q) for x, y in rim], np.int64).reshape(-1, 3)])
    return f


class SunPath:
    """The sun's path down to a solar clearing (0.105.19, Fen 261222: "trees that land in it should be cut"; "the
    yellow volume should include all the edges of the clearing area"): every point from which a ray of the hours
    wanted comes down anywhere inside the outline, as far as `reach` along the ray. One definition: the banana drawn
    is this volume (`surface`), a tree is cut when its crown is in it (`holds`), and a point cloud is cleared along
    the same directions (`sun_bands`).

    The clearing's ground is one plane fitted to it (its slope kept). dirs: (months, hours, 3), unit, towards the
    sun; empty when no hour is wanted, or none can be had."""

    def __init__(self, project, el, ground=None, secondary: bool = False):
        from . import clearing

        at = project.site_latlon()
        if at is None:
            raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                         "worked out from the map) and save")  # fmt: skip
        self.ft = ft = _ft(project)
        s = clearing.solar_asked(el, secondary)
        self.poly = clearing.outline(el)
        self.dirs = path_directions(at[0], s, clearing.window_of(s))
        self.months = path_months(at[0], s, clearing.window_of(s))
        self.lat = float(at[0])
        self.reach = reach_of(self.dirs, s, ft)
        ring = np.asarray(self.poly.exterior.segmentize(10.0 * ft).coords)[:-1, :2]
        xy = np.vstack([ring, samples(self.poly, ft)])
        z = np.zeros(len(xy)) if ground is None else np.asarray(ground(xy), float)
        ok = np.isfinite(z)
        self.plane = np.zeros(3)
        own = clearing.plane_of(el)  # (0.105.22: free floating, or on a roof's faces: its own plane)
        if own is not None:
            self.plane = np.asarray(own, float)
        elif ok.sum() >= 3:
            c = xy[ok].mean(axis=0)
            a = np.column_stack([xy[ok] - c, np.ones(int(ok.sum()))])
            k = np.linalg.lstsq(a, z[ok], rcond=None)[0]
            self.plane = np.array([k[0], k[1], k[2] - k[0] * c[0] - k[1] * c[1]])

    def ground(self, xy) -> np.ndarray:
        xy = np.atleast_2d(np.asarray(xy, float))
        return xy[:, 0] * self.plane[0] + xy[:, 1] * self.plane[1] + self.plane[2]

    def _rays(self):
        """Each direction as (sideways for each unit up (n, 2), the most it climbs (n,), 1 - the slope along it)."""
        d = self.dirs.reshape(-1, 3)
        f = d[:, :2] / np.maximum(d[:, 2:3], 1e-9)
        return f, self.reach * d[:, 2], 1.0 - f @ self.plane[:2]

    def holds(self, xyz) -> np.ndarray:
        """Which points ((n, 3) local) are in the path."""
        xyz = np.atleast_2d(np.asarray(xyz, float))
        out = np.zeros(len(xyz), bool)
        if not self.dirs.size:
            return out
        f, cap, den = self._rays()
        x0, y0, x1, y1 = self.poly.bounds
        shapely.prepare(self.poly)
        up = xyz[:, 2] - self.ground(xyz)
        for k in np.flatnonzero(np.abs(den) > 1e-9):
            # (den below nought: the clearing's own ground rises towards the sun faster than that low a ray. The ray
            # is real all the same from its upper side, and past the clearing the ground is not that plane)
            todo = np.flatnonzero(~out & (up / den[k] > 0))
            h = up[todo] / den[k]
            sx, sy = xyz[todo, 0] - h * f[k, 0], xyz[todo, 1] - h * f[k, 1]
            near = (h <= cap[k]) & (sx >= x0) & (sx <= x1) & (sy >= y0) & (sy <= y1)
            if near.any():
                out[todo[near]] = shapely.contains_xy(self.poly, sx[near], sy[near])
        return out

    def catches(self, middles, sizes) -> np.ndarray:
        """Which crowns are in the path: ellipsoids, middles (n, 3) local and half sizes (n, 3) (across, across,
        up). Exact for each direction, not by points: the crown's shadow along it on the clearing's plane (an
        ellipse) touches the outline. A low sun skimming a slope makes the path a thin sheet there, which points
        spread over a crown miss."""
        mid, size = np.asarray(middles, float).reshape(-1, 3), np.asarray(sizes, float).reshape(-1, 3)
        out = np.zeros(len(mid), bool)
        if not self.dirs.size or not len(mid):
            return out
        ring = np.asarray(self.poly.exterior.coords)[:, :2]
        ring = np.column_stack([ring, self.ground(ring)])
        shapely.prepare(self.poly)
        ang = np.linspace(0.0, 2 * np.pi, 20, endpoint=False)
        wide = 1.0 / math.cos(math.pi / 20)  # (twenty sides drawn round the crown, never inside it)
        cos, sin = wide * np.cos(ang)[None, :, None], wide * np.sin(ang)[None, :, None]
        for d in self.dirs.reshape(-1, 3):
            f = d[:2] / d[2]
            den = 1.0 - f @ self.plane[:2]
            if abs(den) < 1e-6:
                continue
            v = d / size
            half = np.linalg.norm(size * d, axis=1)  # (how far the crown goes along the ray, either side)
            along = ring @ d
            at = mid @ d
            todo = np.flatnonzero(~out & (at - along.max() - half <= self.reach) & (at - along.min() + half > 0))
            if not len(todo):
                continue
            n = v[todo] / np.linalg.norm(v[todo], axis=1, keepdims=True)
            u = np.cross(n, np.where(np.abs(n[:, 2:3]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]]))
            u /= np.linalg.norm(u, axis=1, keepdims=True)
            w = np.cross(n, u)
            rim = mid[todo, None] + (cos * u[:, None] + sin * w[:, None]) * size[todo, None]
            flat = rim.reshape(-1, 3)
            h = (flat[:, 2] - self.ground(flat)) / den
            src = (flat[:, :2] - h[:, None] * f).reshape(len(todo), -1, 2)
            shade = shapely.polygons(np.concatenate([src, src[:, :1]], axis=1))
            out[todo[shapely.intersects(self.poly, shade)]] = True
        return out

    def footprint(self):
        """The ground under the whole path (a polygon, local)."""
        parts = [self.poly]
        if self.dirs.size:
            d = self.dirs[:, :, :2] * self.reach
            m, n = d.shape[:2]
            ring = np.asarray(self.poly.exterior.coords)[:-1, :2]
            # (0.105.23: each cell of the path's directions: the hull of the outline's own corners and of them moved
            # to the cell's four corners. Worked out from the corners, not by joining five outlines: that was 432
            # joins a work-out, 4 s of a Refresh on Site E)
            for i in range(max(m - 1, 1)):
                for j in range(max(n - 1, 1)):
                    off = d[i : i + 2, j : j + 2].reshape(-1, 2)
                    pts = np.vstack([ring, *(ring + o for o in off)])
                    parts.append(shapely.MultiPoint(pts).convex_hull)
        out = shapely.union_all(parts)
        return out if out.geom_type == "Polygon" else out.convex_hull

    def centre(self) -> np.ndarray:
        """The clearing's middle on its plane (local, (3,)): where its dome is drawn from."""
        c = self.poly.centroid
        return np.array([c.x, c.y, float(self.ground([[c.x, c.y]])[0])])

    def dome(self, d) -> np.ndarray:
        """The banana's far side along each direction d (..., 3): the reach out from the clearing's middle (0.105.23;
        the arcs and hour lines are on it)."""
        return self.centre() + self.reach * np.asarray(d, float)

    def border(self) -> list:
        """The dome's edge as [(row, column)], round once: the first month's row, the latest hour's column, the last
        month's row back, the earliest hour's column back; each sample once."""
        rows, cols = self.dirs.shape[:2]
        out = [(0, j) for j in range(cols)] + [(i, cols - 1) for i in range(1, rows)]
        if rows > 1:
            out += [(rows - 1, j) for j in range(cols - 2, -1, -1)] + [(i, 0) for i in range(rows - 2, 0, -1)]
        return out

    def month_of_row(self, i: float) -> int:
        """The month a row of directions is nearest (rows between two months: the nearer of them)."""
        k = int(round(i / PATH_BETWEEN))
        return self.months[min(max(k, 0), len(self.months) - 1)]

    def surface(self, weights=None) -> dict:
        """The path as a shape to draw (0.105.23, Fen 261222: "It almost seems like it should have the boundary on the
        ground, and the arc of the banana at the outside, and loft between the two boundaries ... Right now the
        geometry is oddly formed and crossing itself. And still has those weird fins"): {"points", "tris", "months",
        "ground": how many of the first points are the clearing's, on the ground}.

        The dome (over each of the sun's directions, the reach out from the clearing's middle: its arcs and hour lines
        are on it) and the clearing's outline on the ground, wrapped as tightly as a skin can be drawn round both:
        their convex hull (`_hull`), less its floor. A hull has no fins and cannot cross itself, whatever the
        outline's shape. It is a picture of the path: an outline with a notch is wrapped as though it had none, and
        what is cut is still every ray from the outline itself (`holds`, `catches`). Each triangle has its month.
        (0.105.20 to 0.105.22 drew the exact outside of the swept outline: it folded and stood fins.)

        weights (0.105.45): how much each of the sun's directions counts, 0 to 1, as `dirs` is laid out: each
        triangle then has its "energy" too, the mean over its corners on the dome."""
        empty = {"points": [], "tris": [], "months": [], "ground": 0}
        if not self.dirs.size:
            return empty
        d = self.dirs
        rows, cols = d.shape[:2]
        ring = np.asarray(self.poly.exterior.coords)[:-1, :2]
        foot = np.column_stack([ring, self.ground(ring)])
        pts = np.vstack([foot, self.dome(d).reshape(-1, 3)])
        g = len(foot)
        tris = _hull(pts)
        tris = tris[(tris >= g).any(axis=1)]  # (its floor, on the clearing, left open)
        # each triangle its month: by how near the solstices its corners' days are, not by their place in the list
        # (from April to December the sun crosses the same sky twice: April's and August's arcs lie together)
        of_month = np.array([season(self.lat, m) for m in self.months])
        at = np.arange(rows) / PATH_BETWEEN
        of_row = np.interp(at, np.arange(len(self.months)), of_month)
        row = np.where(tris >= g, (tris - g) // cols, 0)
        mean = np.where(tris >= g, of_row[row], np.nan)
        months = [self.months[int(np.argmin(np.abs(of_month - np.nanmean(r))))] for r in mean]
        used, inv = np.unique(tris, return_inverse=True)
        out = {"points": pts[used].tolist(), "tris": inv.reshape(-1, 3).tolist(), "months": months,
               "ground": int((used < g).sum())}  # fmt: skip
        if weights is not None:
            w = np.asarray(weights, float).reshape(-1)
            of = np.where(tris >= g, w[np.clip(tris - g, 0, len(w) - 1)], np.nan)
            out["energy"] = [round(float(v), 3) for v in np.nanmean(of, axis=1)]
        return out

    def _between(self, xy) -> tuple:
        """(lowest, highest) height a ray to the clearing passes over each point; nan where none does."""
        f, cap, den = self._rays()
        ring = shapely.get_coordinates(self.poly.exterior)[:, :2]
        a, e = ring[:-1], np.diff(ring, axis=0)
        base = self.ground(xy)
        lo, hi = np.full(len(xy), np.inf), np.full(len(xy), -np.inf)
        within = shapely.intersects_xy(self.poly.buffer(1e-6 * self.ft), xy[:, 0], xy[:, 1])
        lo[within] = hi[within] = base[within]
        wide = self.poly.buffer(1e-6 * self.ft)
        shapely.prepare(wide)
        rel = xy[:, None, :] - a[None]  # (from each side's start to each point)
        for k in np.flatnonzero(np.abs(den) > 1e-9):
            fk = f[k]
            cr = fk[0] * e[:, 1] - fk[1] * e[:, 0]
            with np.errstate(divide="ignore", invalid="ignore"):
                h = (
                    rel[:, :, 0] * e[:, 1] - rel[:, :, 1] * e[:, 0]
                ) / cr  # (the climb at which it is over that side)
                t = (rel[:, :, 0] * fk[1] - rel[:, :, 1] * fk[0]) / -cr  # (how far along the side)
            on = np.isfinite(h) & (h >= 0) & (h <= cap[k] * (1 + 1e-9)) & (t >= -1e-6) & (t <= 1 + 1e-6)
            z = base[:, None] + h * den[k]
            lo = np.minimum(lo, np.where(on, z, np.inf).min(axis=1))
            hi = np.maximum(hi, np.where(on, z, -np.inf).max(axis=1))
            end = xy - cap[k] * fk
            far = shapely.contains_xy(wide, end[:, 0], end[:, 1])
            top = base + cap[k] * den[k]
            lo = np.where(far, np.minimum(lo, top), lo)
            hi = np.where(far, np.maximum(hi, top), hi)
        lo[within] = base[within]  # (over the clearing itself, from the ground up)
        hi = np.maximum(hi, lo)
        bad = ~np.isfinite(lo) | ~np.isfinite(hi)
        lo[bad] = hi[bad] = np.nan
        return lo, hi


def asked_hours(lat, month, window, sun_hours) -> tuple | None:
    """(from, to) in solar time: the hours of a month's day a clearing asks for, round noon; None: none."""
    _d, h = wanted_sun(lat, month, window, sun_hours)
    if not len(h):
        return None
    return float(h.min() - STEP_H / 2), float(h.max() + STEP_H / 2)


def path_months(lat, settings, window) -> list:
    """The months of a solar clearing's path, in order: those with an hour of sun wanted. Row k * PATH_BETWEEN of
    `path_directions` is the k-th of them (0.105.20: the banana's months, colored by)."""
    return [m for m in months_of(settings["FromMonth"], settings["ToMonth"])
            if asked_hours(lat, m, window, settings["SunHours"]) is not None]  # fmt: skip


def path_directions(lat, settings, window) -> np.ndarray:
    """The directions of the sun a solar clearing asks for, (months, hours, 3): each month's day and steps between
    one month's and the next's, across the hours wanted."""
    spans = [(m, asked_hours(lat, m, window, settings["SunHours"]))
             for m in months_of(settings["FromMonth"], settings["ToMonth"])]  # fmt: skip
    spans = [(m, sp) for m, sp in spans if sp is not None]
    if not spans:
        return np.zeros((0, 0, 3))
    n = max(int(math.ceil(max(b - a for _m, (a, b) in spans) / PATH_STEP_H)), 1) + 1
    days = [sun_at(lat, m, np.linspace(a, b, n))[0] for m, (a, b) in spans]
    out = []
    for one, two in zip(days[:-1], days[1:], strict=True):
        for q in range(PATH_BETWEEN):
            w = q / PATH_BETWEEN
            out.append(one * (1 - w) + two * w)
    out.append(days[-1])
    d = np.stack(out)
    d /= np.maximum(np.linalg.norm(d, axis=2, keepdims=True), 1e-12)
    low = math.sin(math.radians(MIN_ALT))
    d[:, :, 2] = np.maximum(d[:, :, 2], low)
    return d


def reach_of(dirs, settings, ft) -> float:
    """How far the path goes from the clearing, along a ray (project units): as set (`Reach`), else
    REACH_DEFAULT_FT (0.105.20; before, worked out from the lowest sun: 150 to 600 ft)."""
    if float(settings.get("Reach") or 0.0) > 0:
        return float(settings["Reach"])
    return REACH_DEFAULT_FT * ft


def reach(project, el) -> float:
    """How far a solar clearing's path goes now (project units), set or worked out."""
    from . import clearing

    at = project.site_latlon()
    s = clearing.solar_asked(el)
    dirs = path_directions(at[0], s, clearing.window_of(s)) if at is not None else np.zeros((0, 0, 3))
    return reach_of(dirs, s, _ft(project))


def sun_bands(project, el) -> list:
    """The sun's path down to a solar clearing, for clearing what stands in it out of a point cloud (0.105.15, Fen
    261222: "clearings also clear all points in a normal point cloud that are in the clearing or in the sun path";
    "clearing should understand topography"): [(z from, z to, outline)], local, a slab of height each. A point at
    height h above the clearing's ground stands between the sun and the clearing when, moved back along a ray of
    the sun by that height, it lands inside the outline; said the other way round, when it is inside the outline
    moved towards the sun by h. The clearing's ground is taken as level pieces (`_terraces`), each moved from its
    own height; a slab is all of them, for every hour of the months wanted (as far as `reach_of`), joined. From a foot
    above the lowest piece to SUN_TOP_FT above the highest. Only the hours of sun wanted, round noon (`wanted_sun`).
    [] when the latitude is not known."""
    from . import clearing

    at = project.site_latlon()
    if at is None:
        return []
    ft = _ft(project)
    s = clearing.solar_asked(el)
    poly = clearing.outline(el)
    win = clearing.window_of(s)
    grid = path_directions(at[0], s, win)  # (0.105.19: the banana's own directions, as far as it reaches)
    far = reach_of(grid, s, ft)
    dirs = grid[:, ::2].reshape(-1, 3)
    flat = dirs[:, :2] / np.maximum(dirs[:, 2:3], 1e-9)  # (how far a ray goes sideways for each unit it climbs)
    pieces = _terraces(project, poly, ft, clearing.plane_of(el))
    # (0.105.23, Fen 261222: "refreshing when the tree clearing is now seems to take a very long time": remembered by
    # what it is made from (what the clearing asks, its ground's heights), not until the next property is written:
    # on Site E it was made again some twenty times in one Refresh, 7.8 s of 12.3 s)
    key = (id(project.model), el.GlobalId, clearing.asks(el), tuple(round(float(z), 2) for _g, z in pieces))
    got = _BANDS.get(key)
    if got is not None:
        return got
    low, high = min(z for _g, z in pieces), max(z for _g, z in pieces)
    thick = SUN_BAND_FT * ft
    out = []
    lo = low + 1.0 * ft  # (the ground's own points, and what is lower than a foot, stay)
    while lo < high + SUN_TOP_FT * ft:
        hi = lo + thick
        parts = []
        for piece, z0 in pieces:
            h = (lo + hi) / 2.0 - z0
            if h < 1.0 * ft or h > SUN_TOP_FT * ft:
                continue
            shift = flat[h <= far * dirs[:, 2]] * h
            parts += [piece] + [shapely.affinity.translate(piece, float(dx), float(dy)) for dx, dy in shift]
        if parts and len(flat):
            out.append((lo, hi, shapely.union_all(parts)))
        lo = hi
    _BANDS.clear()
    _BANDS[key] = out
    return out


def cleared_outline(xy, poly, ft: float):
    """One line round a clearing and the points ((n, 2) local) it takes out of the point clouds: drawn close round
    them (a concave hull), a little outside. None with fewer than three points."""
    xy = np.atleast_2d(np.asarray(xy, float))
    if len(xy) < 3:
        return None
    if len(xy) > 20000:  # (enough for a line; the same ones every time)
        xy = xy[:: len(xy) // 20000 + 1]
    hull = shapely.concave_hull(shapely.MultiPoint(xy), ratio=0.25)
    if hull.geom_type != "Polygon" or hull.is_empty:
        hull = shapely.MultiPoint(xy).convex_hull
    out = shapely.union_all([poly, hull.buffer(2.0 * ft)])
    out = out if out.geom_type == "Polygon" else out.convex_hull
    return shapely.Polygon(out.exterior).simplify(0.5 * ft)


def cloud_limit(project, el, sid):
    """The limit of clearing in the point clouds of a Solar clearing (0.105.15, Fen 261222: "could we have one for
    when it clears point clouds too? ... the point clouds may be more useful in some ways"): round the clearing and
    every point of a cloud standing in the sun's path to it (`clearing.point_mask`'s own test). The clouds are read
    here (CLOUD_BUDGET points each, near it), so it is worked out with the trees, at Refresh, and kept
    (`CloudLimit`). (the limit, the ground under the whole trees whose tops are in the way: `whole_trees`, kept as
    `CloudTrees`), each None when it takes no point, or there is no cloud."""
    from . import clearing, pointclouds

    bands = sun_bands(project, el)
    if not bands:
        return None, None
    b = shapely.union_all([g for _lo, _hi, g in bands]).bounds
    lo, hi = project.to_map_xy(b[0], b[1]), project.to_map_xy(b[2], b[3])
    gone, trees = [], []
    for cloud in pointclouds.in_use(project, sid):  # (0.105.25: one switched off is not read)
        path = pointclouds.locate(project, cloud)
        if path is None:
            continue
        try:
            xyz, _rgb, cls, _tid = pointclouds.read_for_display(path, project.origin, CLOUD_BUDGET,
                                                                bounds=(lo[0], lo[1], hi[0], hi[1]),
                                                                scale=project.map_scale, tree_ids=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001 (said: that cloud left out of the line)
            log.caught(e, "the limit of clearing: reading a point cloud")
            continue
        if not len(xyz):
            continue
        cls = np.asarray(cls) if cls is not None and len(cls) == len(xyz) else np.zeros(len(xyz), int)
        hit = np.zeros(len(xyz), bool)
        # (0.105.25: the ground under its points looked up once: it was looked up twice, 2.4 s each on Site E)
        try:
            from . import states
            from .sampling import GradeSampler

            under = np.asarray(GradeSampler(project, states.BASE).sample(xyz[:, :2]), float)
        except Exception:  # noqa: BLE001 (each then looks it up itself, as before)
            under = None
        up = clearing.off_ground(project, xyz, _ft(project), ground=under)
        for z0, z1, band in bands:
            m = up & (cls != clearing.GROUND) & (xyz[:, 2] >= z0) & (xyz[:, 2] < z1)
            if m.any():
                idx = np.flatnonzero(m)
                hit[idx[shapely.contains_xy(band, xyz[idx, 0], xyz[idx, 1])]] = True
        gone.append(xyz[hit, :2])
        try:  # (0.105.18) the whole of each tree whose top is hit, not only the part of it in the sun's way
            whole = whole_trees(project, xyz, cls != clearing.GROUND, hit, _ft(project), ground=under)
        except Exception as e:  # noqa: BLE001 (said: only what is in the sun's way goes)
            log.caught(e, "the whole trees in a point cloud whose tops are in the sun's way")
            whole = None
        if whole is not None and not whole.is_empty:
            trees.append(whole)
    if not gone or not sum(len(g) for g in gone):
        return None, None
    found = shapely.union_all(trees) if trees else None
    xy = np.vstack(gone)
    if found is not None and not found.is_empty:
        xy = np.vstack([xy, shapely.get_coordinates(found)])
    return cleared_outline(xy, clearing.outline(el), _ft(project)), found


TREE_CELL_FT = 3.0  # a cloud's canopy looked at in squares this size
TREE_LEAST_FT = 6.0  # what is lower than this above the ground is not a tree's crown
TREE_RISE_FT = 1.5  # going out from a tree's top the canopy may rise this much before it is the next tree
TREE_REACH = 0.5  # a crown reaches no further from its top than this share of its height (and 10 ft at least)


def whole_trees(project, xyz, above, hit, ft, ground=None):
    """The ground under the whole of every tree of a point cloud whose top stands in the sun's way (0.105.18, Fen
    261222: "if the wider one is so wide and the trees out there have tops within that, why isn't it clearing those
    trees too? Any tree where the top interferes with the sun should be cut"): only the points in the sun's way
    went, so a tree far out lost its top and kept the rest. A cloud has no trees, only points: the canopy's height
    above the ground is taken in squares (TREE_CELL_FT), and from each square with a point in the sun's way the
    crown is followed outwards and down, square to square, while the canopy does not rise again (the next tree)
    and stays a crown (TREE_LEAST_FT), no further than a crown reaches (TREE_REACH of its height). A polygon
    (local), or None. xyz (n, 3) local; above (n,) not the ground's class; hit (n,) in the sun's way."""
    from collections import deque

    from . import states
    from .sampling import GradeSampler

    if not hit.any():
        return None
    g = np.asarray(GradeSampler(project, states.BASE).sample(xyz[:, :2]) if ground is None else ground, float)
    h = np.where(np.isfinite(g), xyz[:, 2] - g, np.nan)
    ok = above & np.isfinite(h) & (h >= OFF_GROUND_FT * ft)
    if not (ok & hit).any():
        return None
    cell = TREE_CELL_FT * ft
    x0, y0 = xyz[ok, 0].min(), xyz[ok, 1].min()
    ij = np.floor((xyz[:, :2] - (x0, y0)) / cell).astype(np.int64)
    nx, ny = int(ij[ok, 0].max()) + 1, int(ij[ok, 1].max()) + 1
    chm = np.zeros((nx, ny))
    np.maximum.at(chm, (ij[ok, 0], ij[ok, 1]), h[ok])
    seeds = np.unique(ij[ok & hit], axis=0)
    order = np.argsort(-chm[seeds[:, 0], seeds[:, 1]])
    taken = np.zeros((nx, ny), bool)
    least, rise = TREE_LEAST_FT * ft, TREE_RISE_FT * ft
    for si, sj in seeds[order]:
        top = chm[si, sj]
        if top < least:
            continue
        reach = max(TREE_REACH * top, 10.0 * ft) / cell
        taken[si, sj] = True
        todo = deque([(int(si), int(sj))])
        while todo:
            ci, cj = todo.popleft()
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = ci + di, cj + dj
                if not (0 <= ni < nx and 0 <= nj < ny) or taken[ni, nj]:
                    continue
                if chm[ni, nj] < least or chm[ni, nj] > chm[ci, cj] + rise:
                    continue
                if (ni - si) ** 2 + (nj - sj) ** 2 > reach * reach:
                    continue
                taken[ni, nj] = True
                todo.append((ni, nj))
    ti, tj = np.nonzero(taken)
    if not len(ti):
        return None
    boxes = shapely.box(x0 + ti * cell, y0 + tj * cell, x0 + (ti + 1) * cell, y0 + (tj + 1) * cell)
    out = shapely.union_all(boxes).buffer(cell / 2).buffer(-cell / 4).simplify(cell / 4)
    return out if not out.is_empty else None


BANANA_STEP_H = 0.25  # an arc's points this far apart (hours)
SHORT_MONTHS = tuple(m[:3] for m in ("January", "February", "March", "April", "May", "June", "July", "August",
                                     "September", "October", "November", "December"))  # fmt: skip


def hour_text(h: float) -> str:
    """A solar hour in words: 9 -> "9 am", 12 -> "noon", 15 -> "3 pm"."""
    h = int(round(h))
    return "noon" if h == 12 else f"{h} am" if h < 12 else f"{h - 12} pm"


SUMMER, WINTER = "#FFD126", "#3D7FE0"  # (0.105.20: the banana's months, from the summer solstice to the winter's)


def _declination(month: int) -> float:
    return 23.44 * math.sin(math.radians(360.0 / 365.0 * (284 + DAYS[month - 1])))


def season(lat: float, month: int) -> float:
    """How near a month is to the summer solstice's: 1 for June, 0 for December (north of the equator; south of it
    the other way round), the others by the sun's declination on their day."""
    lo, hi = _declination(12), _declination(6)
    t = (_declination(month) - lo) / (hi - lo)
    t = min(max(t, 0.0), 1.0)
    return t if lat >= 0 else 1.0 - t


def _rgb(hexed: str) -> tuple:
    h = str(hexed).lstrip("#")
    return tuple(int(h[k : k + 2], 16) / 255.0 for k in (0, 2, 4))


def month_colour(lat: float, month: int, summer: str = SUMMER, winter: str = WINTER) -> str:
    """A month's color on the banana (0.105.20, Fen 261222: "gradiate from Yellow for the summer solstice to blue for
    the winter solstice ... maybe just month by month"): between the two, as near to each as its day's sun is."""
    t = season(lat, month)
    a, b = _rgb(winter), _rgb(summer)
    return "#" + "".join(f"{round(255 * (x + (y - x) * t)):02X}" for x, y in zip(a, b, strict=True))


def banana(project, el, ground=None, secondary: bool = False) -> dict:
    """The solar banana of a solar clearing (0.105.15, Fen 261222: "a toggle called 'show solar banana' that would
    show the 'cutting object' that the sun creates down to the area on the ground ... label the times and months"):
    the sun's path down to the clearing (`SunPath`), drawn as one shape and its lines.

    0.105.20 (Fen 261222: "the mesh shows the full clearings areas worth, but the linework for the banana only shows
    from the middle. Could we have the linework and the mesh be the same, but in terms of the lines that go up, keep
    them simplified"): the lines are the shape's own.

    * "arcs": a line a month (the 15th), across the hours wanted, on the shape's far face;
    * "hours": a line a whole hour of solar time, across the months, on the far face;
    * "rays": the lines that go up, few: from the ground at the clearing to each corner of the far face and each end
      month's noon, up the shape's side and along its rim to the arc's own point; and the far face's morning and
      evening edges;
    * "surface": the shape (`SunPath.surface`), each triangle with its month;
    * "colours": {month: "#RRGGBB"}, from the clearing's summer and winter colors (`clearing.banana_style`);
    * "labels": the month at the morning end of each arc, the hour along the highest arc; "label_size": their size.

    All in local coordinates, [(x, y, z)]; ground: fn((n, 2) points) -> their heights (None: 0). Solar time: noon is
    the sun due south, up to about an hour from the clock's."""
    from . import clearing

    at = project.site_latlon()
    if at is None:
        raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                     "worked out from the map) and save")  # fmt: skip
    s = clearing.solar_asked(el, secondary)
    style = clearing.banana_style(el)
    path = SunPath(project, el, ground, secondary=secondary)
    centre = path.centre()
    colours = {m: month_colour(at[0], m, style["Summer"], style["Winter"]) for m in range(1, 13)}
    out = {"centre": centre.tolist(), "reach": float(path.reach), "arcs": [], "hours": [], "rays": [], "labels": [],
           "surface": path.surface(), "colours": colours, "label_size": style["LabelSize"]}  # fmt: skip
    if not path.dirs.size:
        return out
    win = clearing.window_of(s)
    d = path.dirs
    rows, cols = d.shape[:2]
    cap = path.dome(d)
    spans = {m: asked_hours(at[0], m, win, s["SunHours"]) for m in path.months}
    noon_alt = {}
    for k, m in enumerate(path.months):
        a, b = spans[m]
        hours = np.linspace(a, b, cols)
        out["arcs"].append({"month": m, "name": SHORT_MONTHS[m - 1], "hours": hours.tolist(),
                            "points": cap[k * PATH_BETWEEN].tolist()})  # fmt: skip
        noon_alt[m] = float(sun_at(at[0], m, [12.0])[1][0])
    if s.get("Measure") == "access" and not secondary:
        # 0.105.45 (Fen 261223, a clearing measured by solar access, whose banana is the whole day's: "that would be
        # amazing, it helps visualize whats going on in this different setting"): each part of the shape says how
        # much of the sun's energy comes to the clearing from there, 1 where it is most (`surface`'s "energy"): the
        # apps draw it strong there and faint where the sun gives little (early, late, low in winter)
        from . import sunenergy

        weather = None if s.get("Weather") == sunenergy.CLEAR else sunenergy.kept(project, s.get("Weather"))
        normal = sunenergy.normal_of(s.get("AccessSurface"), path.plane)
        w = np.zeros((rows, cols))
        for i in range(rows):
            m = path.month_of_row(i)
            a, b = spans[m]
            w[i] = sunenergy.energy(d[i], np.full(cols, m), np.linspace(a, b, cols), normal, weather)
        if w.max() > 0:
            out["surface"] = path.surface(w / w.max())
    for h in range(1, 24):
        pts, ms = [], []
        for m in path.months:
            a, b = spans[m]
            if a - 1e-9 <= h <= b + 1e-9:
                dh, alt = sun_at(at[0], m, [float(h)])
                dh[:, 2] = np.maximum(dh[:, 2], math.sin(math.radians(MIN_ALT)))  # (as `path_directions`)
                pts.append(path.dome(dh)[0].tolist())
                ms.append(m)
        if len(pts) >= 2 or (len(pts) == 1 and len(path.months) == 1):
            out["hours"].append({"hour": h, "label": hour_text(h), "points": pts, "months": ms})
    # the lines that go up, few (Fen: "keep them simplified so it doesnt get really messy"): strips of the loft, from
    # the outline on the ground to the dome's four corners and each end month's noon (0.105.23: so they lie on it)
    want = {(0, 0), (0, cols - 1), (rows - 1, 0), (rows - 1, cols - 1)}
    for i in (0, rows - 1):
        a, b = spans[path.month_of_row(i)]
        want.add((i, int(round((12.0 - a) / max(b - a, 1e-9) * (cols - 1))) if a < 12.0 < b else cols // 2))
    surf = out["surface"]
    sp, st, sg = np.asarray(surf["points"]), np.asarray(surf["tris"]), surf["ground"]
    for i, j in sorted(want):  # (an edge of the shape from the ground to that point of the dome, where it has one)
        hit = np.flatnonzero(np.abs(sp - cap[i, j]).sum(axis=1) < 1e-6)
        if not len(hit):
            continue
        with_it = st[(st == hit[0]).any(axis=1)]
        low = sorted({int(v) for v in with_it.ravel() if v < sg})
        if low:
            near = min(low, key=lambda v: float(np.linalg.norm(sp[v] - cap[i, j])))
            out["rays"].append([sp[near].tolist(), cap[i, j].tolist()])
    out["rays"] += [cap[:, 0].tolist(), cap[:, -1].tolist()]  # (the dome's morning and evening edges)
    out["labels"] = [{"at": a["points"][0], "text": a["name"]} for a in out["arcs"]]
    high = max(noon_alt, key=noon_alt.get)
    for hr in out["hours"]:
        if high in hr["months"]:
            out["labels"].append({"at": hr["points"][hr["months"].index(high)], "text": hr["label"]})
    return out


def banana_plan(project, el, secondary: bool = False) -> list:
    """The solar banana flat on the map (0.105.15, Fen 261222: "in QGIS some kind of flat approximation ... something
    like my 'rail preview' style"): where the top of a tree of the clearing's Tree height stands when it is between
    the sun and the clearing. [{"kind", "label", "line": [(x, y)]}], local:

    * "month": a line a month, from the clearing's middle through the hours wanted, as far as the banana reaches (or,
      with a Tree height set, where a tree that tall shades the middle);
    * "hour": a line a whole hour of solar time, across the months;
    * "sweep": one closed line round the ground under the whole path (`SunPath.footprint`).

    Each with its "colour" (0.105.20: a month's line its month's, as the banana in Blender) and its label's "size"."""
    from . import clearing

    at = project.site_latlon()
    if at is None:
        raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                     "worked out from the map) and save")  # fmt: skip
    ft = _ft(project)
    s = clearing.solar_asked(el, secondary)
    win = clearing.window_of(s)
    path = SunPath(project, el, secondary=secondary)
    tall = float(s.get("TreeHeight") or 0.0)  # (0: the lines as far as the banana reaches, 0.105.19)
    months = months_of(s["FromMonth"], s["ToMonth"])
    grid = np.arange(0.0, 24.0 + 1e-9, BANANA_STEP_H)

    style = clearing.banana_style(el)

    def at_points(m, hours):
        """(points (n, 2), which are drawn): 0.105.20, as the shape's far face (`SunPath.far`), from the outline's
        corner farthest along each ray, as Blender's lines are; with a Tree height, where a tree that tall stands."""
        d, alt = sun_at(at[0], m, hours)
        hours = np.asarray(hours, float)
        ok = alt > MIN_ALT
        if win is not None:
            ok &= (hours >= win[0] - 1e-9) & (hours <= win[1] + 1e-9)
        want = asked_hours(at[0], m, win, s["SunHours"])  # (0.105.19: the hours wanted, as what is cleared)
        if want is None:
            return np.zeros((len(hours), 2)), np.zeros(len(hours), bool)
        ok &= (hours >= want[0] - 1e-9) & (hours <= want[1] + 1e-9)
        d[:, 2] = np.maximum(d[:, 2], math.sin(math.radians(MIN_ALT)))
        xy = path.dome(d)[:, :2]
        if tall > 0:
            xy = path.centre()[:2] + d[:, :2] / np.maximum(d[:, 2:3], 1e-9) * tall
            ok &= tall <= path.reach * d[:, 2]
        return xy, ok

    out = []
    for m in months:
        xy, ok = at_points(m, grid)
        if ok.sum() >= 2:
            out.append({"kind": "month", "label": SHORT_MONTHS[m - 1], "line": xy[ok].tolist(),
                        "colour": month_colour(at[0], m, style["Summer"], style["Winter"])})  # fmt: skip
    for hr in range(1, 24):
        pts = []
        for m in months:
            xy, ok = at_points(m, [float(hr)])
            if ok[0]:
                pts.append(xy[0].tolist())
        if len(pts) >= 2:
            out.append({"kind": "hour", "label": hour_text(hr), "line": pts, "colour": SUMMER})
    foot = path.footprint()
    if path.dirs.size:
        out.append({"kind": "sweep", "label": f"The sun's path, to {path.reach / ft:,.0f} ft",
                    "line": [tuple(q[:2]) for q in foot.exterior.coords], "colour": SUMMER})  # fmt: skip
    for r in out:
        r["size"] = style["LabelSize"]
        if secondary:  # (0.105.40: the Secondary sun's lines: one color of their own, said to be the secondary's)
            r["kind"], r["colour"] = f"second_{r['kind']}", SECOND_COLOUR
            if r["kind"] == "second_sweep":
                r["label"] = "Secondary: " + r["label"][0].lower() + r["label"][1:]
    return out


def crown_lines(x, y, zc, hz, r, n: int = 20) -> list:
    """A crown as the sun sees it, as three rings [(n + 1, 3)]: round its middle, and two upright through its top
    (0.105.17, Fen 261222: "a toggle to preview the way the trees are simplified for the calc")."""
    a = np.linspace(0.0, 2.0 * math.pi, n + 1)
    c, s = np.cos(a), np.sin(a)
    return [np.column_stack([x + r * c, y + r * s, np.full(n + 1, zc)]),
            np.column_stack([x + r * c, np.full(n + 1, y), zc + hz * s]),
            np.column_stack([np.full(n + 1, x), y + r * c, zc + hz * s])]  # fmt: skip


_MAPS: dict = {}  # (model, clearing GlobalId) -> its last work-out's rays (sun_map)
SUN_CLASSES = (
    (4.0, (0.17, 0.23, 0.55)),
    (6.0, (0.29, 0.66, 0.85)),
    (8.0, (0.96, 0.84, 0.24)),
    (99.0, (0.88, 0.33, 0.16)),
)  # fmt: skip  (hours a day below: its color; Sun Shade's own four)
SUN_MAPS = (("", "Off"), ("period", "Over its months"), ("month", "In the season's month"))
SUN_CUTS = (("after", "With the trees cut"), ("before", "As it is now"))
SUN_HOWS = (("quick", "Quick (simple crowns)"), ("exact", "Exact (the view's meshes; Blender)"))


def sun_rays(project, el, when="period", month=None) -> tuple:
    """(directions (r, 3) toward the sun, the hours each stands for (r,), how many months they are of) for a solar
    clearing's hours-of-sun map made by following rays in the view itself (0.105.17, Blender's Exact map): every
    half hour the sun is up in its months (inside its time-of-day window), or in the one month asked."""
    from . import clearing

    at = project.site_latlon()
    if at is None:
        raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                     "worked out from the map) and save")  # fmt: skip
    s = clearing.solar_asked(el)
    months = months_of(s["FromMonth"], s["ToMonth"])
    if when == "month" and months:
        m = int(month) if month else months[0]
        if m not in months:
            m = min(months, key=lambda q: min((q - m) % 12, (m - q) % 12))
        months = [m]
    win = clearing.window_of(s)
    dirs = [sun(at[0], m, win)[0] for m in months]
    d = np.vstack(dirs) if dirs else np.zeros((0, 3))
    return d, np.full(len(d), STEP_H), max(len(months), 1)


def sun_map(project, el, sid, when="period", after=True, month=None) -> dict | None:
    """The hours of direct sun a day at each point over a solar clearing (0.105.17, Fen 261222: "Hours-of-sun heat
    map ... by day, or cumulative over the period, or option for both? If you could write one that's quick and
    almost realtime"): {"points" (n, 3) local, "hours" (n,), "step" (the points' spacing), "text"}.

    when "period": the average over its months; "month": the one month `month` (the nearest of its months when that
    one is not among them). after: with the trees it cuts gone, else as it is now. Made from the rays of the last
    work-out, kept in memory (`_MAPS`): the months, the window and the trees ticked are read from them with no ray
    followed again. Worked out first when there is none, or what the clearing asks has changed since. The trees
    are their simplified crowns (an ellipsoid letting a tenth of the sun through in leaf), as in the work-out."""
    from . import clearing

    if clearing.kind_of(el) != clearing.KIND_SOLAR:
        return None
    key = (id(project.model), el.GlobalId)
    got = _MAPS.get(key)
    if got is None or got["asks"] != clearing.asks(el):
        with clearing.as_they_are(project):
            work_out(project, el, sid)
        got = _MAPS.get(key)
        if got is None:
            return None
    months = got["months"]
    ray = got["after" if after else "before"]
    n = len(got["points"])
    if when == "month" and months:
        m = int(month) if month else months[0]
        if m not in months:  # (the nearest of its months, round the year)
            m = min(months, key=lambda q: min((q - m) % 12, (m - q) % 12))
        sel = got["month"] == m
        hours = np.bincount(got["point"][sel], ray[sel], minlength=n)
        text = f"Hours of direct sun a day in {MONTHS[m - 1]}"
    else:
        hours = np.bincount(got["point"], ray, minlength=n) / max(len(months), 1)
        text = "Hours of direct sun a day, on average over its months"
    text += ", with the trees cut" if after else ", as it is now"
    return {"points": np.asarray(got["points"], float), "hours": hours, "step": float(got["step"]), "text": text}


SUN_OVERS = (("", "The clearing"), ("site", "The whole site (the property)"))
SITE_SAMPLES = 2500  # the whole site's map: at most this many points ...
SITE_CUBES = 12_000_000  # ... and the cubes round it no more than this many (they are made larger to fit)
_SITE: dict = {}  # (model, clearing GlobalId) -> (what it was made for, the map): kept until that changes


def site_of(project):
    """The whole site an hours-of-sun map is made over: the property's outline, else the project area; else None."""
    from . import zones

    z = zones.get(project)
    for k in ("property", "project_area"):
        g = z.get(k)
        if g is not None and not g.is_empty:
            return g
    return None


def site_sun_map(project, el, sid, when="period", after=True, month=None) -> dict | None:
    """A solar clearing's hours-of-sun map over the whole site (0.105.17, Fen 261222: "Would be great to have an
    option for the whole site too"): as `sun_map`, over the property (else the project area), for the clearing's
    months and time of day, with the trees it cuts gone (after) or as it is now. Its own rays: at most SITE_SAMPLES
    points, the cubes as large as keeps them under SITE_CUBES (said in its text), the trees their simplified crowns,
    the buildings and the ground in the way. Kept until what it was made from changes."""
    from . import clearing, phases

    if clearing.kind_of(el) != clearing.KIND_SOLAR:
        return None
    poly = site_of(project)
    if poly is None:
        raise clearing.ClearingError("The whole site isn't known: draw the property line, or pick a project area "
                                     "(Geo › Terrain zones)")  # fmt: skip
    at = project.site_latlon()
    if at is None:
        raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                     "worked out from the map) and save")  # fmt: skip
    ft = _ft(project)
    s = clearing.solar_asked(el)
    months = months_of(s["FromMonth"], s["ToMonth"])
    if when == "month" and months:
        m = int(month) if month else months[0]
        if m not in months:
            m = min(months, key=lambda q: min((q - m) % 12, (m - q) % 12))
        months = [m]
    gone = (set(clearing.cuts(el)) - set(clearing.kept(el))) if after else set()
    key = (clearing.asks(el), tuple(months), tuple(sorted(gone)), poly.wkt,
           len(project.model.by_type("IfcGeographicElement")))  # fmt: skip
    had = _SITE.get((id(project.model), el.GlobalId))
    if had is not None and had[0] == key:
        return had[1]
    pid = clearing.phase_of(el) or phases.phase_of_state(project, sid)
    psid = next((x["id"] for x in phases.states_of(project, pid)), sid)
    notes = []
    area = poly.buffer(REACH_FT * ft)
    with clearing.as_they_are(project), clearing.without(el, project):
        found = _plants(project, pid, area, ft, sid if phases.phase_of_state(project, sid) == pid else psid)
    tall = max([f[3] for f in found] + [80.0 * ft])
    box = area.bounds
    step = max(math.sqrt(poly.area / SITE_SAMPLES), 2.0 * ft)
    xy = samples(poly, ft, SITE_SAMPLES)
    from .sampling import GradeSampler

    zs = np.asarray(GradeSampler(project, psid).sample(xy), float)
    ok = np.isfinite(zs)
    if not ok.any():
        raise clearing.ClearingError("There is no ground under the site")
    z0, z1 = float(zs[ok].min()) - 4.0 * ft, float(zs[ok].max()) + tall + 40.0 * ft
    vol = (box[2] - box[0]) * (box[3] - box[1]) * (z1 - z0)
    v = max(VOXEL_FT * ft, (vol / SITE_CUBES) ** (1.0 / 3.0))
    grid = _Grid(project, box, z0, z1, ft, v)
    _ground(project, psid, grid)
    trees = []
    keys_of_plants = {}
    for n, (tree, pxy, base, top, radius, pel) in enumerate(found):
        trees.append(tree)
        keys_of_plants[pel.GlobalId] = tree.key
        _fill_tree(grid, n, tree, pxy, base, top, max(radius, v / 2), pel)
    with clearing.as_they_are(project), clearing.without(el, project):
        _clouds(project, psid, area, grid, trees, keys_of_plants, notes)
    _buildings(project, pid, area, grid, notes, sid=sid)
    pts = np.column_stack([xy, np.where(ok, zs, z0) + 0.5 * ft])
    win = clearing.window_of(s)
    starts, dirs, mon, point = [], [], [], []
    for m in months:
        d, _h = sun(at[0], m, win)
        if not len(d):
            continue
        starts.append(np.repeat(pts, len(d), axis=0))
        dirs.append(np.tile(d, (len(pts), 1)))
        mon.append(np.full(len(pts) * len(d), m))
        point.append(np.repeat(np.arange(len(pts)), len(d)))
    if not starts:
        raise clearing.ClearingError("The sun is never up in those months here")
    starts, dirs, mon, point = np.vstack(starts), np.vstack(dirs), np.concatenate(mon), np.concatenate(point)
    hidden, pairs = _march(grid, starts, dirs, z1)
    logs = np.zeros(len(starts))
    if len(pairs) and trees:
        r, t = pairs[:, 0].astype(np.int64), pairs[:, 1].astype(np.int64)
        through = np.zeros((len(trees), 13))
        cut = np.zeros(len(trees), bool)
        for n, tr in enumerate(trees):
            cut[n] = tr.key in gone
            for m in range(1, 13):
                through[n, m] = math.log(IN_LEAF if tr.leaves[m - 1] else OUT_OF_LEAF)
        stays = ~cut[t]
        logs = np.bincount(r[stays], through[t[stays], mon[r[stays]]], minlength=len(starts))
    sunlit = np.where(hidden, 0.0, np.exp(logs)) * STEP_H
    hours = np.bincount(point, sunlit, minlength=len(pts)) / max(len(months), 1)
    text = (f"Hours of direct sun a day over the whole site in {MONTHS[months[0] - 1]}" if when == "month"
            else "Hours of direct sun a day over the whole site, on average over its months")  # fmt: skip
    text += ", with the trees cut" if after else ", as it is now"
    text += f" (a point every {step / ft:,.0f} ft, cubes of {v / ft:,.1f} ft, {len(trees):,} trees)"
    out = {"points": pts, "hours": hours,
           "step": float(step), "text": text}  # fmt: skip
    _SITE.clear()
    _SITE[(id(project.model), el.GlobalId)] = (key, out)
    return out


def sun_colours(hours) -> np.ndarray:
    """(n, 4) the color of each point's hours of sun (SUN_CLASSES), see-through enough to show the ground."""
    hours = np.asarray(hours, float)
    out = np.zeros((len(hours), 4), float)
    out[:, 3] = 0.75
    done = np.zeros(len(hours), bool)
    for below, rgb in SUN_CLASSES:
        m = ~done & (hours < below)
        out[m, :3] = rgb
        done |= m
    return out


def sun_legend() -> str:
    lo = 0.0
    parts = []
    for below, _rgb in SUN_CLASSES:
        parts.append(f"{lo:g}+ h" if below > 24 else f"{lo:g} to {below:g} h")
        lo = below
    return "Dark blue, light blue, yellow, red: " + ", ".join(parts)


def months_of(a: int, b: int) -> list:
    a, b = int(a), int(b)
    return list(range(a, b + 1)) if a <= b else [*range(a, 13), *range(1, b + 1)]


def samples(poly, ft, most=None) -> np.ndarray:
    """Points over an outline (n, 2): a grid as fine as gives at most MOST_SAMPLES of them, at least its middle."""
    step = max(math.sqrt(poly.area / (most or MOST_SAMPLES)), 2.0 * ft)
    x0, y0, x1, y1 = poly.bounds
    gx, gy = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    xy = xy[shapely.contains_xy(poly, xy[:, 0], xy[:, 1])] if len(xy) else xy
    if not len(xy):
        c = poly.representative_point()
        xy = np.array([[c.x, c.y]])
    return xy


@dataclass
class Tree:
    key: str  # "plant:<GlobalId>" or "cloud:<point cloud GlobalId>:<TreeID>"
    name: str
    leaves: list = field(default_factory=list)  # per month (1 to 12): in leaf
    xy: tuple | None = None  # where it stands
    off: bool = False  # off the property (listed, and said; kept when the clearing asks, 0.105.19)
    kept: bool = False  # (0.105.17) marked Never cut on the plant itself: listed, never chosen
    crown: tuple | None = None  # (0.105.17) its crown as the sun sees it: (z of its middle, half its height, radius)
    hull: bool = False  # (0.105.27) shaded by its own crown, kept from the scan's points, not a rounded one


@dataclass
class Result:
    trees: list  # [Tree] in the way
    taken: np.ndarray  # (trees,) the hours a day each takes, on average over the points (alone)
    before: dict  # {month: mean hours a day}
    after: dict
    share_before: float
    share_after: float
    cut: list  # [key] chosen
    behind_ground: float  # the share of the sun's half hours the ground hides (can't be cut)
    points: int
    notes: list = field(default_factory=list)
    behind_buildings: float = 0.0  # (0.105.17) the share the buildings hide (never cut)
    buildings: int = 0  # how many buildings stand near enough to count
    # 0.105.43: measured as solar access: `taken`, `before`, `after` and the shares are shares of the energy (0 to
    # 1), `want` the share wanted, and what the energy was reckoned with
    measure: str = "hours"
    want: float = 0.0
    weather: str = ""
    surface: str = ""
    peak_hours: tuple = (0.0, 0.0)  # peak sun hours a day (kWh/m2 of beam): with the trees cut, with no shade at all
    # 0.105.44: (the protected trees in the sun's way, what keeping them costs: hours a day, or a share of the energy)
    protected: tuple = (0, 0.0)
    # 0.105.45: {percent: {"cut": [keys], "share": reached}}: what each step of solar access would cut (when shown)
    steps: dict = field(default_factory=dict)


class _Grid:
    """The cubes round the outline: which tree each is part of (-1: none), and the ground's height."""

    def __init__(self, project, box, z0, z1, ft, v=None):
        self.v = VOXEL_FT * ft if v is None else float(v)
        self.x0, self.y0, self.z0 = box[0], box[1], z0
        self.nx = max(int(math.ceil((box[2] - box[0]) / self.v)), 1)
        self.ny = max(int(math.ceil((box[3] - box[1]) / self.v)), 1)
        self.nz = max(int(math.ceil((z1 - z0) / self.v)), 1)
        self.tree = np.full((self.nx, self.ny, self.nz), -1, np.int32)
        self.ground = np.full((self.nx, self.ny), np.nan)
        self.solid = None  # (0.105.17) the cubes a building is in: (nx, ny, nz) bool, once there is one
        self.by_building = None  # (r,) bool after a march: the rays a building stopped

    def ijk(self, p):
        p = np.asarray(p, float)
        i = np.floor((p[..., 0] - self.x0) / self.v).astype(np.int64)
        j = np.floor((p[..., 1] - self.y0) / self.v).astype(np.int64)
        k = np.floor((p[..., 2] - self.z0) / self.v).astype(np.int64)
        return i, j, k

    def inside(self, i, j, k):
        return (i >= 0) & (i < self.nx) & (j >= 0) & (j < self.ny) & (k >= 0) & (k < self.nz)

    def centres(self, i, j):
        return self.x0 + (i + 0.5) * self.v, self.y0 + (j + 0.5) * self.v


def _ground(project, sid, grid):
    from .sampling import GradeSampler

    ii, jj = np.meshgrid(np.arange(grid.nx), np.arange(grid.ny), indexing="ij")
    x, y = grid.centres(ii.ravel(), jj.ravel())
    z = np.asarray(GradeSampler(project, sid).sample(np.column_stack([x, y])), float)
    grid.ground = z.reshape(grid.nx, grid.ny)


def _buildings(project, pid, area, grid, notes, skip: str = "", sid=None) -> int:
    """The buildings standing at phase pid within `area` into the cubes (0.105.17, Fen 261222: "Buildings as shade
    ... would be amazing"): every part of each (walls, roofs, an architect's linked model's shapes), its triangles
    sampled closer than a cube apart. They stop the sun as the ground does and are never cut. Returns how many
    buildings. One that can't be read is said and left out."""
    from . import fromscan, structures

    n = 0
    step = grid.v * 0.5
    for b in structures.buildings(project, sid):
        try:
            if b.GlobalId == skip:  # (0.105.22: the building a roof's clearing lies on is never its own shade)
                continue
            if structures.hidden(b) or not fromscan.standing(project, b, pid):
                continue
            fp = fromscan.footprint(project, b, sid)  # (None for a building made here: its shapes say where it is)
            if fp is not None and not fp.is_empty and not fp.intersects(area):
                continue
            hit = False
            for part in fromscan.shapes(project, b, sid):  # (0.105.24: as the design state has them)
                if part.get("kind") in ("opening",):
                    continue
                v = np.asarray(part["verts"], float).reshape(-1, 3)
                if not len(v) or not shapely.box(*v[:, :2].min(axis=0), *v[:, :2].max(axis=0)).intersects(area):
                    continue
                for face in part["faces"]:
                    idx = list(face)
                    for k in range(1, len(idx) - 1):  # (a fan: its faces are flat)
                        a, bb, c = v[idx[0]], v[idx[k]], v[idx[k + 1]]
                        e1, e2 = bb - a, c - a
                        m = int(min(max(math.ceil(max(np.linalg.norm(e1), np.linalg.norm(e2)) / step), 1), 400))
                        uu, vv = np.meshgrid(np.arange(m + 1) / m, np.arange(m + 1) / m)
                        ok = uu + vv <= 1.0 + 1e-9
                        pts = a + uu[ok][:, None] * e1 + vv[ok][:, None] * e2
                        i, j, kk = grid.ijk(pts)
                        inside = grid.inside(i, j, kk)
                        if inside.any():
                            if grid.solid is None:
                                grid.solid = np.zeros((grid.nx, grid.ny, grid.nz), bool)
                            grid.solid[i[inside], j[inside], kk[inside]] = True
                            hit = True
            n += int(hit)
        except Exception as e:  # noqa: BLE001 (said: that building left out)
            log.caught(e, f"solar clearing: the building “{b.Name}”")
            notes.append(f"{b.Name or 'A building'}: its shape could not be read; its shade is not counted")
    return n


def _plants(project, pid, area, ft, sid=None) -> list:
    """[(Tree, centre xy, base z offset, top, radius, plant)] the plants (trees and shrubs) standing at phase pid
    within `area`, at their size then. sid (0.105.24, the design-state audit): the design state: a tree added,
    moved or taken out in an iteration is read as it is there (each was read where Base has it, whatever was
    shown)."""
    import ifcopenshell.util.element

    from . import phases, plantlife, plants, states

    when = next((d for p, _n, d in plantlife.phase_dates(project) if p == pid), None)
    import datetime

    when = when or datetime.date.today()
    out, els = [], []
    for t in plants.species_types(project).values():
        if plants.plant_type(t) not in ("Tree", "Shrub"):
            continue
        for el in plants.plants_of(project, t):
            if sid is not None and not states.visible(project, el, sid):
                continue
            x, y, _z = states.position(project, el, sid or states.BASE)
            if not shapely.contains_xy(area, float(x), float(y)):
                continue
            if plants.status_in(project, el, pid) in ("Remove", "Kill", plants.GONE):
                continue
            own = phases.phase_of(project, el)
            if own is not None and own not in phases.start_chain(project, pid):
                continue  # (planted after: not there)
            els.append((el, float(x), float(y)))
    if not els:
        return out
    prepared = plantlife.prepare(project, [e for e, _x, _y in els])
    leaves_of = {}  # (0.105.15: a species' leaves by month read once, not once a tree: 2,700 trees took seconds)
    for (el, x, y), prep in zip(els, prepared):
        if prep is None:
            continue
        now = plantlife.at(prep, when)
        if now["dead"] or now["height"] <= 0:
            continue
        t = ifcopenshell.util.element.get_type(el)
        tk = t.GlobalId if t is not None else ""
        if tk not in leaves_of:
            leaves_of[tk] = [plantlife.leaves_out(project, t, d) if t is not None else True for d in DAYS]
        leaves = leaves_of[tk]
        name = " ".join(w for w in str(el.Name or (t.Name if t is not None else "Plant")).split() if w != "None")
        tree = Tree(f"plant:{el.GlobalId}", name, leaves, (x, y))
        tree.kept = bool((plants.cached_pset(el, "Ridge_Plant") or {}).get("NeverCut"))  # (0.105.17)
        out.append((tree, (x, y), CROWN_BASE * now["height"], now["height"], max(now["spread"] / 2.0, 0.5 * ft), el))
    return out


def _fill_plant(grid, idx, xy, base, top, radius):
    """A plant's crown into the cubes: an ellipsoid from base to top above the ground at its trunk."""
    i0, j0, _k = grid.ijk(np.array([xy[0] - radius, xy[1] - radius, grid.z0]))
    i1, j1, _k = grid.ijk(np.array([xy[0] + radius, xy[1] + radius, grid.z0]))
    i0, j0 = max(int(i0), 0), max(int(j0), 0)
    i1, j1 = min(int(i1), grid.nx - 1), min(int(j1), grid.ny - 1)
    if i1 < i0 or j1 < j0:
        return 0
    ti, tj = grid.ijk(np.array([xy[0], xy[1], grid.z0]))[:2]
    g = grid.ground[min(max(int(ti), 0), grid.nx - 1), min(max(int(tj), 0), grid.ny - 1)]
    g = 0.0 if not np.isfinite(g) else float(g)
    zc, hz = g + (base + top) / 2.0, max((top - base) / 2.0, grid.v / 2)
    ii, jj, kk = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), np.arange(grid.nz), indexing="ij")
    x, y = grid.centres(ii, jj)
    z = grid.z0 + (kk + 0.5) * grid.v
    inside = ((x - xy[0]) / radius) ** 2 + ((y - xy[1]) / radius) ** 2 + ((z - zc) / hz) ** 2 <= 1.0
    grid.tree[ii[inside], jj[inside], kk[inside]] = idx
    return int(inside.sum())


def _fill_hull(grid, idx, pts) -> int:
    """A scanned tree's own crown into the cubes (0.105.27): every cube whose middle is inside the convex hull of
    its spanning points (local coordinates). Returns how many (0: none, the caller falls back on its rounded
    crown)."""
    p = np.asarray(pts, float)
    try:
        tris = _hull(p)
    except Exception:  # noqa: BLE001 (points in a plane or a line: no hull; the rounded crown stands in)
        return 0
    if not len(tris):
        return 0
    a, b, c = p[tris[:, 0]], p[tris[:, 1]], p[tris[:, 2]]
    nrm = np.cross(b - a, c - a)
    size = np.linalg.norm(nrm, axis=1)
    ok = size > 1e-12
    nrm, a = nrm[ok] / size[ok, None], a[ok]
    d = np.einsum("ij,ij->i", nrm, a)
    i0, j0, k0 = (int(v) for v in grid.ijk(p.min(axis=0)))
    i1, j1, k1 = (int(v) for v in grid.ijk(p.max(axis=0)))
    i0, j0, k0 = max(i0, 0), max(j0, 0), max(k0, 0)
    i1, j1, k1 = min(i1, grid.nx - 1), min(j1, grid.ny - 1), min(k1, grid.nz - 1)
    if i1 < i0 or j1 < j0 or k1 < k0:
        return 0
    ii, jj, kk = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), np.arange(k0, k1 + 1), indexing="ij")
    x, y = grid.centres(ii, jj)
    z = grid.z0 + (kk + 0.5) * grid.v
    mid = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    inside = ((mid @ nrm.T) <= d + 1e-6).all(axis=1).reshape(ii.shape)
    grid.tree[ii[inside], jj[inside], kk[inside]] = idx
    return int(inside.sum())


def _fill_tree(grid, n, tree, xy, base, top, radius, el) -> None:
    """A plant into the cubes, and its crown as the sun sees it said on it. 0.105.27 (Fen 261222: "convex hull might
    be better to get a good wrap of the canopy"): a scanned tree's own crown, kept from its points in the cloud
    (`fromscan.keep_crowns`), where it has one; its rounded crown otherwise."""
    from . import fromscan

    ti, tj = grid.ijk(np.array([xy[0], xy[1], grid.z0]))[:2]
    gz = grid.ground[min(max(int(ti), 0), grid.nx - 1), min(max(int(tj), 0), grid.ny - 1)]
    gz = 0.0 if not np.isfinite(gz) else float(gz)
    own = fromscan.crown_of(el)
    if own is not None and _fill_hull(grid, n, own + (xy[0], xy[1], gz)):
        lo, hi = float(own[:, 2].min()), float(own[:, 2].max())
        wide = float(np.hypot(own[:, 0], own[:, 1]).max())
        tree.crown = (gz + (lo + hi) / 2.0, max((hi - lo) / 2.0, grid.v / 2), wide)
        tree.hull = True
        return
    _fill_plant(grid, n, xy, base, top, radius)
    tree.crown = (gz + (base + top) / 2.0, max((top - base) / 2.0, grid.v / 2), float(radius))


def _clouds(project, sid, area, grid, trees, keys_of_plants, notes):
    """Each point cloud's trees (by TreeID) inside `area` into the cubes; a tree that is also a plant brought in
    from Ridge Points is that plant (its key, its leaves)."""
    from . import fromscan, pointclouds

    by_source = {}
    try:
        for el in fromscan.scanned(project, "tree"):
            p = fromscan.cached_pset(el, fromscan.PSET) or {}
            if p.get("SourceId") not in (None, ""):
                by_source[int(p["SourceId"])] = el.GlobalId
    except Exception as e:  # noqa: BLE001 (said: then a cloud's trees are its own)
        log.caught(e, "solar clearing: the trees brought in from Ridge Points")
    index = {t.key: n for n, t in enumerate(trees)}
    b = area.bounds
    lo = project.to_map_xy(b[0], b[1])
    hi = project.to_map_xy(b[2], b[3])
    for el in pointclouds.in_use(project, sid):  # (0.105.25: one switched off casts no shade here: its trees are
        # the plants, or it is not wanted)
        path = pointclouds.locate(project, el)
        if path is None:
            continue
        try:
            box = (lo[0], lo[1], hi[0], hi[1])
            got = pointclouds.read_for_display(path, project.origin, CLOUD_BUDGET, bounds=box,
                                               scale=project.map_scale, tree_ids=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001 (said: that cloud's trees left out)
            log.caught(e, "solar clearing: reading a point cloud")
            notes.append(f"{el.Name}: its points could not be read ({e}); its trees are not counted")
            continue
        xyz, _rgb, _cls, tid = got
        keep = tid > 0
        if not keep.any():
            continue
        xyz, tid = xyz[keep], tid[keep]
        i, j, k = grid.ijk(xyz)
        ok = grid.inside(i, j, k)
        for t in np.unique(tid[ok]):
            plant = by_source.get(int(t))
            key = keys_of_plants.get(plant) if plant else None
            if key is None:
                key = f"cloud:{el.GlobalId}:{int(t)}"
            n = index.get(key)
            m = ok & (tid == t)
            if n is None:
                n = len(trees)
                c = xyz[tid == t].mean(axis=0)
                trees.append(Tree(key, f"{el.Name} tree {int(t)}", [True] * 12, (float(c[0]), float(c[1]))))
                index[key] = n
            grid.tree[i[m], j[m], k[m]] = n


def _march(grid, starts, dirs, top):
    """For each ray (starts (r, 3), dirs (r, 3)): (hidden by the ground (r,), the trees it passes [(r_idx, tree)])."""
    steps = int(math.ceil(np.sqrt(grid.nx**2 + grid.ny**2) + grid.nz)) + 2
    hidden = np.zeros(len(starts), bool)
    grid.by_building = np.zeros(len(starts), bool)
    hits_r, hits_t = [], []
    for c in range(0, len(starts), 4000):
        s, d = starts[c : c + 4000], dirs[c : c + 4000]
        alive = np.ones(len(s), bool)
        for n in range(1, steps):
            p = s + d * (n * grid.v * 0.7)
            i, j, k = grid.ijk(p)
            inside2d = (i >= 0) & (i < grid.nx) & (j >= 0) & (j < grid.ny)
            alive &= inside2d & (p[:, 2] < top)
            if not alive.any():
                break
            a = np.flatnonzero(alive)
            g = grid.ground[i[a], j[a]]
            under = np.isfinite(g) & (p[a, 2] < g - 1e-6)
            hidden[c + a[under]] = True
            alive[a[under]] = False
            a = a[~under]
            kk = k[a]
            inz = (kk >= 0) & (kk < grid.nz)
            a, kk = a[inz], kk[inz]
            if grid.solid is not None:  # (0.105.17) a building: the ray ends there, as at the ground
                wall = grid.solid[i[a], j[a], kk]
                hidden[c + a[wall]] = True
                grid.by_building[c + a[wall]] = True
                alive[a[wall]] = False
                a, kk = a[~wall], kk[~wall]
            t = grid.tree[i[a], j[a], kk]
            hit = t >= 0
            hits_r.append(c + a[hit])
            hits_t.append(t[hit])
    if hits_r:
        r, t = np.concatenate(hits_r), np.concatenate(hits_t)
        pairs = np.unique(np.column_stack([r, t]), axis=0) if len(r) else np.zeros((0, 2), np.int64)
    else:
        pairs = np.zeros((0, 2), np.int64)
    return hidden, pairs


def work_out(project, el, sid, secondary: bool = False) -> Result:
    """The trees in the way of the sun wanted over a solar clearing, and the fewest to cut (see the module). Its own
    cuts are not counted: the trees it cut are in the way again until it is worked out. secondary (0.105.45): for
    its Secondary sun instead (its months and hours, in hours of sun): what that would cut, to be looked at."""
    from . import clearing

    with clearing.without(el, project):
        return _work_out(project, el, sid, secondary)


def secondary_limit_now(project, el, sid):
    """The Secondary sun's limit of clearing, worked out now (0.105.45, Fen 261223: "a second rail preview type line
    on the ground showing the second option"): the line round the clearing and the trees its Secondary sun would
    cut. A Polygon, or None when it would cut nothing outside the clearing."""
    from . import clearing

    res = work_out(project, el, sid, secondary=True)
    cut = set(res.cut)
    pts = [(float(t.xy[0]), float(t.xy[1])) for t in res.trees if t.key in cut and t.xy is not None]
    return clearing.limit_round(project, el, pts)


def _work_out(project, el, sid, secondary: bool = False) -> Result:
    from . import clearing, phases

    ft = _ft(project)
    at = project.site_latlon()
    if at is None:
        raise clearing.ClearingError("The site's latitude isn't known yet: open the project in QGIS once (it is "
                                     "worked out from the map) and save")  # fmt: skip
    s = clearing.solar_asked(el, secondary)
    poly = clearing.outline(el)
    pid = clearing.phase_of(el) or phases.phase_of_state(project, sid)
    psid = next((x["id"] for x in phases.states_of(project, pid)), sid)
    notes = []
    from .sampling import GradeSampler

    grade = GradeSampler(project, psid)
    path = SunPath(project, el, grade.sample, secondary=secondary)
    # (what can shade it at any hour, for its hours of sun; and all the trees its path reaches)
    area = shapely.union_all([poly.buffer(REACH_FT * ft), path.footprint().buffer(40.0 * ft)])
    trees = []
    found = _plants(project, pid, area, ft, sid if phases.phase_of_state(project, sid) == pid else psid)
    tall = max([f[3] for f in found] + [80.0 * ft])
    box = area.bounds
    ends = np.asarray(grade.sample(np.vstack([samples(area, ft, 4000), samples(poly, ft)])), float)
    gz = ends[np.isfinite(ends)]
    if not len(gz):
        raise clearing.ClearingError("There is no ground under the solar clearing")
    z0, z1 = float(gz.min()) - 6.0 * ft, float(gz.max()) + tall + 40.0 * ft
    if clearing.plane_of(el) is not None:  # (0.105.22: a roof above the trees: the cubes reach over it too)
        z1 = max(z1, float(path.ground(samples(poly, ft)).max()) + 40.0 * ft)
    v = max(VOXEL_FT * ft, ((box[2] - box[0]) * (box[3] - box[1]) * (z1 - z0) / SITE_CUBES) ** (1.0 / 3.0))
    grid = _Grid(project, box, z0, z1, ft, v)
    _ground(project, psid, grid)
    keys_of_plants = {}
    for n, (tree, xy, base, top, radius, pel) in enumerate(found):
        trees.append(tree)
        keys_of_plants[pel.GlobalId] = tree.key
        _fill_tree(grid, n, tree, xy, base, top, radius, pel)
    _clouds(project, psid, area, grid, trees, keys_of_plants, notes)
    built = _buildings(project, pid, area, grid, notes, skip=clearing.on_building(el), sid=sid)
    from . import zones

    prop = zones.get(project).get("property")
    if prop is not None and not prop.is_empty:
        for t in trees:
            t.off = t.xy is not None and not prop.contains(shapely.Point(t.xy))
    keep_off = clearing.keeps_neighbours(el)
    xy = samples(poly, ft)
    ti, tj, _k = grid.ijk(np.column_stack([xy, np.zeros(len(xy))]))
    zs = grid.ground[np.clip(ti, 0, grid.nx - 1), np.clip(tj, 0, grid.ny - 1)] + 0.5 * ft
    if clearing.plane_of(el) is not None:  # (0.105.22: off the ground: on its own plane, half a foot above it)
        zs = path.ground(xy) + 0.5 * ft
    pts = np.column_stack([xy, np.where(np.isfinite(zs), zs, z0)])
    months = months_of(s["FromMonth"], s["ToMonth"])
    lat = at[0]
    # every ray: (point, month, half hour)
    starts, dirs, mon, asked, hour = [], [], [], [], []
    win = clearing.window_of(s)
    for m in months:
        d, hrs = sun(lat, m, win)
        if not len(d):
            continue
        starts.append(np.repeat(pts, len(d), axis=0))
        dirs.append(np.tile(d, (len(pts), 1)))
        mon.append(np.full(len(pts) * len(d), m))
        hour.append(np.tile(hrs, len(pts)))
        # (0.105.18) which of the rays are the hours wanted, round noon: the ones a tree is cut for
        asked.append(np.tile(np.isin(hrs, wanted_sun(lat, m, win, s["SunHours"])[1]), len(pts)))
    if not starts:
        raise clearing.ClearingError("The sun is never up in those months here")
    starts, dirs, mon = np.vstack(starts), np.vstack(dirs), np.concatenate(mon)
    asked, hour = np.concatenate(asked), np.concatenate(hour)
    point = np.concatenate([np.repeat(np.arange(len(pts)), len(sun(lat, m, win)[0])) for m in months])
    hidden, pairs = _march(grid, starts, dirs, z1)
    nt = len(trees)
    # what each tree lets through on each ray (log), by its leaves that month
    through = np.zeros((nt, 13))
    for n, t in enumerate(trees):
        for m in range(1, 13):
            through[n, m] = math.log(IN_LEAF if t.leaves[m - 1] else OUT_OF_LEAF)
    r, t = pairs[:, 0].astype(np.int64), pairs[:, 1].astype(np.int64)
    lw = through[t, mon[r]]
    nm = len(months)

    npts = len(pts)
    # 0.105.43 (Fen 261223: "do different hours have a higher rating? Say, for example, noon is the highest rating"):
    # measured as solar access, each look at the sun weighs the energy its beam gives the surface (`sunenergy`), and
    # a point's value is the share of that energy that reaches it; measured as hours (the default) each weighs the
    # same and a point's value is its hours a day, as it always was
    access = s.get("Measure") == "access"
    wgt = denom = None
    if access:
        from . import sunenergy

        weather = None
        if s.get("Weather") != sunenergy.CLEAR:
            weather = sunenergy.kept(project, s["Weather"])
            if weather is None:
                notes.append("The site's weather has not been fetched on this computer: worked out with a clear "
                             "sky (Get the site's weather, under its settings)")  # fmt: skip
        wgt = sunenergy.energy(dirs, mon, hour, sunenergy.normal_of(s.get("AccessSurface"), path.plane), weather)
        denom = np.bincount(point, wgt, minlength=npts)
        if not denom.sum() > 0:
            raise clearing.ClearingError("No direct sun falls on that surface in those months")

    def hours(cut_mask):
        logs = np.zeros(len(starts))
        keep = ~cut_mask[t] if nt else np.zeros(0, bool)
        if keep.any():
            logs = np.bincount(r[keep], lw[keep], minlength=len(starts))
        through_now = np.where(hidden, 0.0, np.exp(logs))
        if access:
            sunlit = through_now * wgt
            return np.bincount(point, sunlit, minlength=npts) / np.maximum(denom, 1e-9), sunlit
        sunlit = through_now * STEP_H
        per_point = np.bincount(point, sunlit, minlength=npts)
        return per_point / nm, sunlit

    cut0 = np.zeros(nt, bool)
    base_h, base_ray = hours(cut0)
    want = float(s["AccessTarget"]) / 100.0 if access else float(s["SunHours"])
    taken = np.zeros(nt)
    if nt:  # the hours each takes, alone, on average over the points (access: the share of the clearing's energy)
        gain_ray = base_ray[r] * (np.exp(-lw) - 1.0)  # (cutting it: that ray's sun divided by what it let through)
        taken = np.bincount(t, gain_ray, minlength=nt) / (float(denom.sum()) if access else nm * npts)
    cut = cut0.copy()
    chosen = []
    steps = {}
    if access and want > 0 and nt:
        # by energy the trees are cut one by one, the one that takes the most first, until the clearing as a whole
        # has the access wanted: a tree that only shades it early or late may stand
        for n in np.argsort(-taken):
            if float(hours(cut)[0].mean()) >= want - 1e-9:
                break
            if taken[n] <= 0 or (trees[n].off and keep_off) or trees[n].kept:
                continue
            cut[n] = True
            chosen.append(trees[n].key)
        if clearing.steps_shown(el) and not secondary:
            steps = _steps(lambda mask: float(hours(mask)[0].mean()), taken, trees, keep_off, nt)
        now = float(hours(cut)[0].mean())
        if now < want - 1e-9:
            notes.append(f"{want * 100:.0f}% can't be had there in those months: {now * 100:.0f}% with every "
                         "tree that takes any of it cut (the ground, a building or a tree kept hides the "
                         "rest)")  # fmt: skip
    elif want > 0 and nt:
        # 0.105.19 (Fen 261222, Site E: "Any tree where the top interferes with the sun should be cut"; "trees that
        # land in [the banana] should be cut"): every tree whose crown is in the sun's path (`SunPath`, the very
        # shape drawn), or that stands in the clearing. (0.105.18 asked the cubes the hours are worked out with:
        # where crowns overlap each cube is one tree's only, and 38 of 71 were missed on Site E.) A tree known only
        # from a point cloud has no crown of its own: its points in the cubes. Not one kept by hand, never to be
        # cut, or (when the clearing asks: Keep trees off the property) off it. The most shading first, as listed.
        in_way = np.zeros(nt, bool)
        in_way[np.unique(t[asked[r]])] = True
        crowned = np.array([n for n, tr in enumerate(trees) if tr.crown is not None], int)
        if len(crowned):
            mid = np.array([[*trees[n].xy, trees[n].crown[0]] for n in crowned])
            size = np.array([[trees[n].crown[2], trees[n].crown[2], trees[n].crown[1]] for n in crowned])
            in_way[crowned] = path.catches(mid, size)
            if clearing.placed(el) == "ground":  # (0.105.22: under a roof's clearing a tree is not in its way)
                in_way[crowned] |= shapely.contains_xy(poly, mid[:, 0], mid[:, 1])
        for n in np.argsort(-taken):
            if in_way[n] and not ((trees[n].off and keep_off) or trees[n].kept):
                cut[n] = True
                chosen.append(trees[n].key)
        now_h, _r = hours(cut)
        if (now_h >= want - 1e-9).sum() < SHARE * npts:
            notes.append("The hours wanted can't all be had there in those months with every tree in the sun's way "
                         "cut: the ground, a building or a tree kept hides the rest")  # fmt: skip
    after_h, _ray = hours(cut)
    # 0.105.44 (Fen 261222: "how many hours of sun keeping it costs"): the protected trees in the sun's way, and
    # what the clearing would gain were they cut with the rest
    guarded = np.array([bool(tr.kept) and taken[n] > 0 for n, tr in enumerate(trees)], bool) if nt else cut0
    spared = (0, 0.0)
    if nt and guarded.any():
        spared = (int(guarded.sum()), max(float(hours(cut | guarded)[0].mean()) - float(after_h.mean()), 0.0))

    def by_month(per_ray):
        out = {}
        for m in months:
            sel = mon == m
            if access:  # (the share of that month's energy that reaches the clearing)
                out[m] = float(per_ray[sel].sum() / max(float(wgt[sel].sum()), 1e-9))
                continue
            per_point = np.zeros(len(pts))
            np.add.at(per_point, point[sel], per_ray[sel])
            out[m] = float(per_point.mean())
        return out

    _h, ray0 = hours(cut0)
    _h, ray1 = hours(cut)
    # (a tree cut is always listed: it can be kept from its row; by energy: one that takes a thousandth or more)
    keep = (taken > (0.001 if access else 0.01)) | cut
    order = np.argsort(-taken)
    listed = [trees[n] for n in order if keep[n]]
    # (0.105.17) what the hours-of-sun map is made from, kept for this session: each ray's sun, before and after
    if not secondary:  # (the Secondary's is looked at only: the map is the clearing's own)
        _MAPS.clear()
        _MAPS[(id(project.model), el.GlobalId)] = {
            "asks": clearing.asks(el), "points": pts, "step": max(math.sqrt(poly.area / MOST_SAMPLES), 2.0 * ft),
            "point": point, "month": mon, "months": list(months),
            # (the map is of hours of sun whichever way it is measured: by energy a ray's share of its beam, times its
            # half hour)
            "before": ray0 / np.maximum(wgt, 1e-9) * STEP_H if access else ray0,
            "after": ray1 / np.maximum(wgt, 1e-9) * STEP_H if access else ray1}  # fmt: skip
    if access:
        return Result(listed, np.array([taken[n] for n in order if keep[n]]), by_month(ray0), by_month(ray1),
                      float(base_h.mean()), float(after_h.mean()), chosen,
                      float((hidden & ~grid.by_building).mean()), len(pts), notes,
                      float(grid.by_building.mean()), int(built), measure="access", want=want,
                      weather=(weather.said if weather is not None else "a clear sky"),
                      surface=str(s.get("AccessSurface")), protected=spared, steps=steps,
                      # (the energy of a mean day, as hours of full sun, 1 kW/m2: with the trees cut, and unshaded)
                      peak_hours=(float(ray1.sum()) / npts / nm * STEP_H / 1000.0,
                                  float(wgt.sum()) / npts / nm * STEP_H / 1000.0))  # fmt: skip
    return Result(listed, np.array([taken[n] for n in order if keep[n]]), by_month(ray0), by_month(ray1),
                  float((base_h >= want - 1e-9).mean()), float((after_h >= want - 1e-9).mean()), chosen,
                  float((hidden & ~grid.by_building).mean()), len(pts), notes,
                  float(grid.by_building.mean()), int(built), protected=spared)  # fmt: skip


def _steps(share_of, taken, trees, keep_off, nt) -> dict:
    """What each step of solar access (`clearing.STEPS`) would cut: the trees taken one by one as the clearing's
    own share takes them (the one that takes the most first; never one protected, or off the property when those
    are kept), and where each step's share is reached. {percent: {"cut": [keys], "share": the share then, "xy":
    where each of them stands}}; a step that can't be reached has every tree that takes anything, and the share
    that gives. 0.105.51 (Site E, Fen 261224: "One of the solar studies isnt showing the maroon red line for the
    100%"): where they stand is kept with each step. The clearing itself lists only the trees that take a
    thousandth or more; the last few percent are had from very many that each take less, so the 100% line was
    drawn round the listed ones alone, and lay exactly under the 90% line."""
    from . import clearing

    mask = np.zeros(nt, bool)
    order, at, shares = [], [], [share_of(mask)]
    top = max(clearing.STEPS) / 100.0
    for n in np.argsort(-taken):
        if shares[-1] >= top - 1e-9:
            break
        if taken[n] <= 0 or (trees[n].off and keep_off) or trees[n].kept:
            continue
        mask[n] = True
        order.append(trees[n].key)
        xy = getattr(trees[n], "xy", None)
        at.append(None if xy is None else [round(float(xy[0]), 1), round(float(xy[1]), 1)])
        shares.append(share_of(mask))
    out = {}
    for pct in clearing.STEPS:
        k = next((i for i, v in enumerate(shares) if v >= pct / 100.0 - 1e-9), len(shares) - 1)
        out[pct] = {"cut": order[:k], "share": round(float(shares[k]), 4), "xy": [q for q in at[:k] if q is not None]}
    return out


def keep(project, el, res: Result) -> None:
    """What was worked out kept with the clearing: what it found, the trees chosen (Cut) and what it gives."""
    from .clearing import _CACHE, PSET

    # (0.105.15: where each stands too, for the limit of clearing's line)
    found = [{"key": t.key, "name": t.name, "hours": round(float(h), 3), "off": bool(t.off),
              **({"never": True} if t.kept else {}),
              **({"crown": [round(float(v), 2) for v in t.crown]} if t.crown is not None else {}),
              **({"xy": [round(float(t.xy[0]), 2), round(float(t.xy[1]), 2)]} if t.xy is not None else {})}
             for t, h in zip(res.trees, res.taken)]  # fmt: skip
    said = {"before": {str(k): round(v, 2) for k, v in res.before.items()},
            "after": {str(k): round(v, 2) for k, v in res.after.items()},
            "share_before": round(res.share_before, 3), "share_after": round(res.share_after, 3),
            "ground": round(res.behind_ground, 3), "points": res.points, "notes": res.notes,
            "buildings": round(res.behind_buildings, 3), "built": res.buildings}  # fmt: skip
    if res.protected[0]:
        said["protected"] = [int(res.protected[0]), round(float(res.protected[1]), 4)]
    if res.measure == "access":  # (0.105.43: shares of the energy, kept finer; and what it was reckoned with)
        said.update(measure="access", want=round(res.want, 3), weather=res.weather, surface=res.surface,
                    peak=[round(float(v), 2) for v in res.peak_hours],
                    before={str(k): round(v, 4) for k, v in res.before.items()},
                    after={str(k): round(v, 4) for k, v in res.after.items()})  # fmt: skip
        for row, h in zip(found, res.taken):
            row["hours"] = round(float(h), 5)
        if res.steps:  # (0.105.45)
            said["steps"] = {str(k): v for k, v in res.steps.items()}
    from .clearing import above, asks

    project.set_pset(el, PSET, {"Found": json.dumps(found), "Cut": json.dumps(res.cut), "Said": json.dumps(said),
                                "WorkedFor": asks(el), "WorkedAbove": above(project, el)})  # fmt: skip
    _CACHE.clear()


_CANT: dict = {}  # (id(model), clearing GlobalId) -> why Refresh could not work it out, in words (0.105.30)


def cannot(project, el, why: str | None) -> None:
    """Why a solar clearing could not be worked out at the last Refresh (None: it could), for its lines."""
    key = (id(project.model), el.GlobalId)
    if why:
        _CANT[key] = str(why)
    else:
        _CANT.pop(key, None)


def said_measure(el) -> str:
    """How a solar clearing was measured when it was last worked out: "hours" or "access" (0.105.43)."""
    from .clearing import PSET
    from .pset_cache import cached_pset

    try:
        return str(json.loads((cached_pset(el, PSET) or {}).get("Said") or "{}").get("measure") or "hours")
    except ValueError:
        return "hours"


def lines(project, el) -> list:
    """What a solar clearing says (from what was last worked out)."""
    from .clearing import PSET
    from .pset_cache import cached_pset

    p = cached_pset(el, PSET) or {}
    try:
        said = json.loads(p.get("Said") or "{}")
    except ValueError:
        said = {}
    from .clearing import stale

    # (0.105.23, Fen 261222: "get rid of those two info items at the bottom ... just repeating what options are
    # clearly shown above": no "Wanted: ..." line; what is said is what the settings above do not say)
    why = _CANT.get((id(project.model), el.GlobalId))
    if not said:
        # 0.105.30 (Fen 261223: "I just added a clearing and hit refresh a few times, and it keeps saying 'not worked
        # out yet'": Refresh had tried each time, and why it could not was only in the log)
        if why:
            return [f"Couldn't be worked out at the last Refresh: {why}"]
        from . import clearing

        if not clearing.clears(project, el):  # (seen on a copy of Fen's file: Clearing off there, and this line
            # told him to Refresh, which leaves one switched off alone)
            return ["Not worked out yet, and switched off in this iteration (its own On, or the Clearing "
                    "section's): Refresh works out the trees to cut once it is on"]  # fmt: skip
        return ["Not worked out yet: Refresh works out the trees to cut"]
    out = []
    if why:
        out.append(f"Couldn't be worked out again at the last Refresh: {why} (what follows is from before)")
    if stale(el):  # (0.105.15: worked out at Refresh, never while it is being changed)
        out.append("Changed since its trees were worked out: Refresh works them out again (what follows is from "
                   "before)")  # fmt: skip
    before, after = said.get("before") or {}, said.get("after") or {}
    if said.get("measure") == "access":  # (0.105.43: the share of the sun's energy that reaches it)
        from . import sunenergy

        on = dict(sunenergy.SURFACES).get(said.get("surface"), "its own plane")
        out.append(f"Solar access {said.get('share_before', 0) * 100:.0f}% now, "
                   f"{said.get('share_after', 0) * 100:.0f}% with the trees cut ({said.get('want', 0) * 100:.0f}% "
                   "wanted): the share of the sun's direct energy that reaches it")  # fmt: skip
        out.append(f"Reckoned on {on[0].lower() + on[1:]}, with {said.get('weather') or 'a clear sky'}; the beam "
                   "only (the sky's diffuse light is much the same with a tree or without)")  # fmt: skip
        peak = said.get("peak") or []
        if len(peak) == 2 and peak[1] > 0:  # (what the percentage is of, in the trade's own unit)
            out.append(f"{peak[0]:.1f} peak sun hours a day with the trees cut, of {peak[1]:.1f} with no shade at "
                       "all (a peak sun hour: an hour of full sun, 1 kW a square metre)")  # fmt: skip
        for k in before:
            out.append(f"{MONTHS[int(k) - 1]}: {before[k] * 100:.0f}% now, "
                       f"{after.get(k, before[k]) * 100:.0f}% with the trees cut")  # fmt: skip
    else:
        out.append(f"Has the hours over {said.get('share_before', 0) * 100:.0f}% of it now, "
                   f"{said.get('share_after', 0) * 100:.0f}% with the trees cut")  # fmt: skip
        for k in before:
            out.append(f"{MONTHS[int(k) - 1]}: {before[k]:.1f} h a day now, "
                       f"{after.get(k, before[k]):.1f} h with the trees cut")  # fmt: skip
    guard = said.get("protected") or []
    if len(guard) == 2 and guard[0]:  # (0.105.44: what its protected trees cost)
        n = int(guard[0])
        cost = (f"{guard[1] * 100:.1f}% of its energy" if said.get("measure") == "access"
                else f"{guard[1]:.1f} h of sun a day")  # fmt: skip
        if n == 1:
            out.append(f"1 protected tree stands in the sun's way and is kept: keeping it costs {cost}")
        else:
            out.append(f"{n} protected trees stand in the sun's way and are kept: keeping them costs {cost}")
    if said.get("ground", 0) > 0.02:
        out.append(f"The ground itself hides the sun {said['ground'] * 100:.0f}% of the time: no cutting helps there")
    if said.get("buildings", 0) > 0.005:  # (0.105.17)
        n = int(said.get("built") or 0)
        out.append(f"{'A building hides' if n == 1 else 'Buildings hide'} the sun {said['buildings'] * 100:.0f}% of "
                   "the time: no cutting helps there")  # fmt: skip
    out += list(said.get("notes") or [])
    # 0.105.30 (Fen 261223: the limit previews "arent showing for points": his project had no point cloud): why
    # the limit in the point clouds, ticked, is not drawn
    from .clearing import limits_shown

    if limits_shown(el)["cloud"] and not p.get("CloudLimit"):
        try:
            from . import clearing, pointclouds

            if not pointclouds.in_use(project, clearing.state_of(project)):
                out.append("No limit in the point clouds: no point cloud is switched on in this project")
            elif p.get("CloudFor"):
                out.append("No limit in the point clouds: none of their points stands in the sun's way")
        except Exception as e:  # noqa: BLE001 (a line of the panel: never in its way)
            log.caught(e, "saying why a clearing has no limit in the point clouds")
    return out
