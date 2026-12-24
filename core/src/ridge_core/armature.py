"""Armatures and rails: the lines grading runs along (design: docs/briefs: design-grading-engine).

An armature is an authored line: open for an Alignment, closed for an Area. Before grading it is
**filleted** (each corner rounded to a radius, as far as its two segments allow) and
**resampled** (points added so none is more than the spacing apart; every existing point,
corners and arc points included, is kept). Its heights are its own (**Keep Z**, stored in the
IFC and never changed by projecting) or the terrain's under each control point plus an offset
(**Project to terrain**; between control points the line runs straight, so how many points you
keep sets the grades).

Rails are lines through the same profile point all along (IFC 4.3: points with the same tag
joined between cross-sections; Civil 3D: feature lines). ``BaseEdge`` is the armature offset by
the profile's half base (mitred, so widths hold round corners); each rail has its own fillet and
resample, the armature's unless set.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely

ZMODES = (("project", "Project to terrain"), ("keep", "Keep Z"))
ARC_STEP = math.radians(10.0)  # an arc is drawn with a point at least every 10°


@dataclass(frozen=True)
class LineSettings:
    """How a line is processed before it is used: fillet radius and resample spacing (0: off)."""

    fillet: float = 0.0
    resample: float = 0.0
    # 0.39 (Fen 261208: "fillet by station and by vertex"): a radius for each drawn point, in order (None:
    # the line's own, `fillet`); empty: every corner the line's own
    corners: tuple = ()
    # 0.48 (Fen 261211: Bezier Areas, Alignments and walls in Blender): each drawn point's handles as offsets from
    # it ((left (3,), right (3,)) or None: straight on that side); empty: a line of straight stretches
    handles: tuple = ()


def _wanted(radius, own, n, closed):
    """Each corner's asked-for radius (0 at an open line's ends)."""
    out = []
    for i in range(n):
        if not closed and i in (0, n - 1):
            out.append(0.0)
        else:
            out.append(float(radius if not own or own[i] is None else own[i]) or 0.0)
    return out


def used_radii(coords, radius: float, closed: bool, radii=()) -> list:
    """Each point's corner radius as the fillet can make it (0.43.1, Fen 261210: "the fillet isnt changing": at a
    tight corner with short legs the radius asked for can't fit, and that was never said). [(asked, used)]."""
    p = np.asarray(coords, float)
    if closed and len(p) > 1 and np.allclose(p[0], p[-1]):
        p = p[:-1]
    own = list(radii) if radii is not None and len(radii) == len(p) else []
    n = len(p)
    want = _wanted(radius, own, n, closed)
    out = []
    for i in range(n):
        geo = _corner(p, i, n, want, closed)
        out.append((want[i], geo[3] if geo is not None else 0.0))
    return out


def _corner(p, i, n, want, closed):
    """(tangent length, theta, unit vectors (u, w), radius used) of corner i, or None (no corner)."""
    if want[i] <= 0 or (not closed and i in (0, n - 1)):
        return None
    a, b, c = p[(i - 1) % n], p[i], p[(i + 1) % n]
    u, w = a[:2] - b[:2], c[:2] - b[:2]
    la, lc = float(np.linalg.norm(u)), float(np.linalg.norm(w))
    if la < 1e-9 or lc < 1e-9:
        return None
    u, w = u / la, w / lc
    theta = math.acos(float(np.clip(u @ w, -1.0, 1.0)))  # the angle inside the corner
    if theta > math.pi - 1e-3:  # straight on: no corner
        return None
    t = want[i] / math.tan(theta / 2)
    # a corner takes half of a segment it shares with another rounded corner, all of one it doesn't (0.43.1: before,
    # always half, so a tight corner beside sharp ones was cut down for nothing)
    share_a = 0.5 if want[(i - 1) % n] > 0 else 1.0
    share_c = 0.5 if want[(i + 1) % n] > 0 else 1.0
    t = min(t, share_a * la, share_c * lc)
    return t, theta, (u, w, la, lc), t * math.tan(theta / 2)


def fillet(coords, radius: float, closed: bool, radii=()) -> np.ndarray:
    """Round each corner to radius (smaller where a segment is too short for it: used_radii says how much).
    Points are (x, y) or (x, y, z); heights along an arc are interpolated between its two tangent points.
    radii: a corner's own radius, one per point in order (None: radius; 0: sharp)."""
    p = np.asarray(coords, float)
    own = list(radii) if radii is not None and len(radii) == len(p) else []
    if (radius <= 0 and not any(r is not None and r > 0 for r in own)) or len(p) < 3:
        return p
    if closed and np.allclose(p[0], p[-1]):
        p = p[:-1]
        own = own[:-1] if len(own) == len(p) + 1 else own
    n = len(p)
    want = _wanted(radius, own, n, closed)
    out = []
    corners = range(n) if closed else range(1, n - 1)
    if not closed:
        out.append(p[0])
    for i in corners:
        a, b, c = p[(i - 1) % n], p[i], p[(i + 1) % n]
        geo = _corner(p, i, n, want, closed)
        if geo is None:
            out.append(b)
            continue
        t, theta, (u, w, la, lc), r = geo
        p1, p2 = b + (a - b) * (t / la), b + (c - b) * (t / lc)
        bis = (u + w) / np.linalg.norm(u + w)
        centre = b[:2] + bis * (r / math.sin(theta / 2))
        a1 = math.atan2(p1[1] - centre[1], p1[0] - centre[0])
        a2 = math.atan2(p2[1] - centre[1], p2[0] - centre[0])
        turn = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        steps = max(2, int(math.ceil(abs(turn) / ARC_STEP)))
        for k in range(steps + 1):
            f = k / steps
            ang = a1 + turn * f
            q = np.array([centre[0] + r * math.cos(ang), centre[1] + r * math.sin(ang)])
            if p.shape[1] > 2:
                q = np.r_[q, p1[2] + (p2[2] - p1[2]) * f]
            out.append(q)
    if not closed:
        out.append(p[-1])
    return np.array(out)


def resample(coords, spacing: float, closed: bool) -> np.ndarray:
    """Points added along each segment so none is more than spacing apart. Every point already
    there is kept: corners stay exactly where they are."""
    p = np.asarray(coords, float)
    if spacing <= 0 or len(p) < 2:
        return p
    if closed and not np.allclose(p[0], p[-1]):
        p = np.vstack([p, p[:1]])
    out = [p[0]]
    for a, b in zip(p[:-1], p[1:]):
        n = int(math.ceil(np.linalg.norm(b[:2] - a[:2]) / spacing))
        for k in range(1, n + 1):
            out.append(a + (b - a) * (k / n))
    out = np.array(out)
    return out[:-1] if closed else out


def process(coords, settings: LineSettings, closed: bool) -> np.ndarray:
    if settings.handles and any(h is not None for h in settings.handles):  # 0.48: a Bezier line (no fillets)
        return resample(bezier(coords, settings.handles, closed), settings.resample, closed)
    return resample(fillet(coords, settings.fillet, closed, settings.corners), settings.resample, closed)


BEZIER_STEPS = 24  # points a curved stretch is traced with


def bezier(coords, handles, closed: bool, heights: str = "straight") -> np.ndarray:
    """A Bezier line traced as points: each stretch between two drawn points a cubic through their handles in
    plan; its heights straight along it by distance, from the one point's to the next's (Fen, 260701 and 261211:
    "dont want the bezier curves to affect the heights anywhere but retaining walls"); heights="curve": the
    handles shape the heights too (a retaining wall's top). A stretch whose handles are both nothing stays
    straight."""
    p = np.asarray(coords, float)
    if p.shape[1] == 2:
        p = np.column_stack([p, np.zeros(len(p))])
    n = len(p)
    hs = list(handles) + [None] * (n - len(handles))
    pairs = [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed and n > 2 else [])
    out = [p[0]]
    for i, j in pairs:
        a, b = p[i], p[j]
        hr = np.asarray(hs[i][1], float)[:3] if hs[i] is not None else np.zeros(3)
        hl = np.asarray(hs[j][0], float)[:3] if hs[j] is not None else np.zeros(3)
        if not hr[:2].any() and not hl[:2].any() and (heights != "curve" or not (hr[2] or hl[2])):
            out.append(b)
            continue
        t = np.linspace(0.0, 1.0, BEZIER_STEPS + 1)[1:, None]
        c0, c1, c2, c3 = a, a + hr, b + hl, b
        xyz = (1 - t) ** 3 * c0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t**2 * c2 + t**3 * c3
        if heights != "curve":
            seg = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(np.vstack([c0[:2], xyz[:, :2]]), axis=0).T))])
            xyz[:, 2] = a[2] + (b[2] - a[2]) * seg[1:] / max(seg[-1], 1e-12)
        out.extend(xyz)
    out = np.asarray(out, float)
    if closed and len(out) > 1 and np.allclose(out[-1], out[0]):
        out = out[:-1]
    return out


def drape(xy, ground, offset: float = 0.0) -> np.ndarray:
    """Project to terrain (RDG request 0.8.7): the terrain's height at each control point only
    (after fillet and resample, so the points you keep set the grades between them), plus a
    vertical offset. A point off the terrain takes the others' mean."""
    z = np.asarray(ground(np.asarray(xy, float)[:, :2]), float)
    ok = np.isfinite(z)
    if not ok.any():
        raise ValueError("The line is off the terrain: none of its points has ground under it")
    return np.where(ok, z, np.nanmean(z)) + float(offset)


class Armature:
    """An armature ready to grade with: processed points with heights, in local coordinates."""

    def __init__(self, coords, closed: bool, settings: LineSettings, zmode: str = "keep", ground=None,
                 offset: float = 0.0):  # fmt: skip
        p = np.asarray(coords, float)
        if p.shape[1] == 2:
            p = np.column_stack([p, np.zeros(len(p))])
        self.closed = closed
        self.points = process(p, settings, closed)
        if zmode == "project" and ground is not None:
            self.points[:, 2] = drape(self.points[:, :2], ground, offset)

    @property
    def line(self):
        """The armature in plan (shapely), heights dropped."""
        xy = self.points[:, :2]
        return shapely.Polygon(xy) if self.closed else shapely.LineString(xy)

    def follow(self, vprofile) -> None:
        """Heights from a profile (vertical.VerticalProfile, by distance along the line), with
        points added at its PVIs and along its curves so the line keeps their shape (0.10.0)."""
        xy = self.points[:, :2]
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
        extra = np.asarray(vprofile.extra_distances(), float)
        extra = extra[np.min(np.abs(extra[:, None] - cum[None, :]), axis=1) > 1e-6] if len(extra) else extra
        d = np.sort(np.concatenate([cum, extra]))
        x, y = np.interp(d, cum, xy[:, 0]), np.interp(d, cum, xy[:, 1])
        self.points = np.column_stack([x, y, vprofile.z(d)])

    def heights_along(self, xy) -> np.ndarray:
        """For each point, the armature's height at its nearest point (an Alignment's stations)."""
        from .util import along

        stations = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(self.points[:, :2], axis=0), axis=1))])
        s = along(self.points[:, :2], xy)  # (0.105.53: shared with the cross-section's and the sides' look)
        return np.interp(s, stations, self.points[:, 2])


def side_shift(points, dist: float, mitre_limit: float = 5.0) -> np.ndarray:
    """An open line moved sideways by dist (positive: to its left, walking along it), each point kept with its
    height: the corners mitred (no further out than mitre_limit times dist), so the moved line keeps one point per
    point and the same stations (0.43: an Alignment drawn along the base's edge, its center worked out)."""
    p = np.array(points, float)
    if len(p) < 2 or dist == 0.0:
        return p
    seg = np.diff(p[:, :2], axis=0)
    ln = np.hypot(seg[:, 0], seg[:, 1])
    keep = ln > 1e-9
    u = np.zeros_like(seg)
    u[keep] = seg[keep] / ln[keep, None]
    for i in range(len(u)):  # (a zero-length step takes its neighbour's direction)
        if not keep[i]:
            j = next((k for k in range(i - 1, -1, -1) if keep[k]), next((k for k in range(i + 1, len(u)) if keep[k]),
                                                                          None))  # fmt: skip
            u[i] = u[j] if j is not None else (1.0, 0.0)
    n = np.column_stack([-u[:, 1], u[:, 0]])  # the left normal of each segment
    m = np.vstack([n[:1], n[:-1] + n[1:], n[-1:]])  # at each point: the sum of the normals beside it
    m /= np.maximum(np.hypot(m[:, 0], m[:, 1]), 1e-12)[:, None]
    nn = np.vstack([n[:1], n[:-1], n[-1:]])
    cos = np.clip(np.einsum("ij,ij->i", m, nn), 1.0 / mitre_limit, 1.0)
    out = p.copy()
    out[:, :2] = p[:, :2] + m * (dist / cos)[:, None]
    return out


def base_edge(shape, half_width: float, settings: LineSettings, closed: bool):
    """The BaseEdge rail as the region inside it (shapely): an Area's outline grown by its bench,
    or a band either side of an Alignment's armature (square ends), mitred; then the rail's own fillet
    and resample."""
    if closed:
        region = shape.buffer(half_width, join_style="mitre", mitre_limit=5.0) if half_width > 0 else shape
    else:
        region = shape.buffer(max(half_width, 1e-3), cap_style="flat", join_style="mitre", mitre_limit=5.0)
    if region.is_empty or region.geom_type != "Polygon":
        return region
    if settings.fillet > 0:  # 0.9.0: rounded as an outline, so it can't cross itself
        region = round_corners(region, settings.fillet)
    if settings.resample > 0:
        ring = np.asarray(region.exterior.coords)[:-1]
        region = shapely.Polygon(resample(ring, settings.resample, True)).buffer(0)
    return region


def round_corners(poly, radius: float):
    """An outline's corners rounded to radius (0.9.0). The outline is first thinned to its real
    corners (a dense line, like a top of slope a point per DEM cell, has a "corner" at every point),
    then each corner is filleted, and anything the fillet made cross itself is taken as the outline
    of what it covers: a fillet that can't make stars. Narrow parts are kept (a band narrower than
    the radius is not removed, as an opening of the shape would)."""
    if radius <= 0 or poly.is_empty:
        return poly
    ext = shapely.simplify(poly.exterior, min(radius / 10.0, 0.5))
    ring = np.asarray(ext.coords)[:-1]
    if len(ring) < 3:
        return poly
    out = shapely.make_valid(shapely.Polygon(fillet(ring, radius, True)))
    parts = [g for g in shapely.get_parts(out) if g.geom_type == "Polygon" and g.area > 0]
    if not parts:
        return poly
    out = shapely.union_all(parts)
    if out.geom_type != "Polygon":
        out = max(shapely.get_parts(out), key=lambda g: g.area)
    return shapely.Polygon(out.exterior)


def carry_heights(new_xy, old_points, closed: bool, given=None) -> np.ndarray:
    """An armature redrawn in plan (an app's 2D edit) with heights: each new point takes the old
    armature's height at its nearest place along it, except where ``given`` has a height for it
    (finite and not 0, QGIS's default Z for a new vertex). Returns (n, 3) points."""
    xy = np.asarray(new_xy, float)[:, :2]
    old = np.asarray(old_points, float)
    ring = np.vstack([old, old[:1]]) if closed and len(old) > 2 and not np.allclose(old[0], old[-1]) else old
    line = shapely.LineString(ring[:, :2])
    stations = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(ring[:, :2], axis=0), axis=1))])
    z = np.interp(shapely.line_locate_point(line, shapely.points(xy)), stations, ring[:, 2])
    if given is not None:
        g = np.asarray(given, float)
        use = np.isfinite(g) & (g != 0.0)
        z = np.where(use, g, z)
    return np.column_stack([xy, z])
