"""An Alignment's profile: its heights set by station (0.10.0, part A; design docs/briefs: design-stations;
Fen 261122). Civil 3D's names: a **profile** of **PVIs** (points of vertical intersection) with
straight grades between them and a **vertical curve** (a symmetric parabola) at each.

* The line starts at an elevation, or on the ground plus the offset (Heights: Profile).
* A station becomes a PVI when its "Profile" is set: the stretch ending there is fixed either by the
  **elevation** there or by its **slope** (%, from the PVI before); the other is worked out and
  shown grayed (Fen). After the last PVI the last grade carries on to the end of the line.
* Each PVI's vertical curve is given by its **length** or its **K value** (length per 1% change of
  grade); the other is shown. A curve longer than the room either side is shortened, and said so.

Heights are local (the project's origin height off), as everywhere in Ridge's IFC.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

GRADE_BY = (
    ("", "(inherited)"),
    ("elevation", "Custom elevation"),
    ("slope", "Slope from the point before"),
    ("ground", "On the ground"),
)
CURVE_BY = (("length", "Curve length"), ("k", "K value"))
PROFILE_KEYS = (
    "grade_by",
    "elevation",
    "slope",
    "curve_by",
    "curve",
    "ground_offset",
)  # a station record's profile part
CURVE_STEP = 2.0  # a curve is drawn with a point at least this often (project units)


@dataclass
class PVI:
    key: str  # the station's key ("" for the line's start and end)
    distance: float
    elevation: float  # local
    by: str = "elevation"  # how it is fixed: "elevation" or "slope"
    slope_in: float | None = None  # %, from the PVI before
    slope_out: float | None = None  # %, to the PVI after
    curve_by: str = "length"
    length: float = 0.0  # the vertical curve's length (0: a sharp break)
    k: float | None = None  # length per % change of grade (None: no change)
    problem: str = ""


@dataclass
class VerticalProfile:
    length: float  # the line's length
    pvis: list = field(default_factory=list)  # in order, with the line's start and end

    @property
    def points(self) -> list:
        """The PVIs a station set (not the line's own start and end)."""
        return [p for p in self.pvis if p.key]

    def z(self, d) -> np.ndarray:
        """The profile's heights at distances along the line (curves included)."""
        d = np.asarray(d, float)
        ds = np.array([p.distance for p in self.pvis])
        zs = np.array([p.elevation for p in self.pvis])
        out = np.interp(d, ds, zs)
        for p in self.pvis[1:-1]:
            if p.length <= 0 or p.slope_in is None or p.slope_out is None:
                continue
            g1, g2, half = p.slope_in / 100.0, p.slope_out / 100.0, p.length / 2.0
            x = d - (p.distance - half)
            on = (x >= 0) & (x <= p.length)
            z_bvc = p.elevation - g1 * half
            out[on] = z_bvc + g1 * x[on] + (g2 - g1) / (2.0 * p.length) * x[on] ** 2
        return out

    def extra_distances(self) -> np.ndarray:
        """Distances to add to the graded line so it follows the profile: each PVI, and along each
        curve at least every CURVE_STEP."""
        out = [p.distance for p in self.pvis]
        for p in self.pvis[1:-1]:
            if p.length > 0:
                n = max(4, int(np.ceil(p.length / CURVE_STEP)))
                out.extend(np.linspace(p.distance - p.length / 2, p.distance + p.length / 2, n + 1))
        d = np.array(out, float)
        return np.unique(d[(d >= 0) & (d <= self.length)])


def build(length: float, start_z: float, points: list) -> VerticalProfile:
    """The profile from the line's start height and its stations' settings, in order along the
    line: [(key, distance, record)] where record has grade_by, elevation, slope, curve_by, curve."""
    prof = VerticalProfile(length, [PVI("", 0.0, float(start_z), by="start")])
    prev = prof.pvis[0]
    for key, d, rec in sorted(points, key=lambda q: q[1]):
        by = rec.get("grade_by") or ""
        if by not in ("elevation", "slope"):
            continue
        p = PVI(key, float(d), 0.0, by=by, curve_by=rec.get("curve_by") or "length")
        run = p.distance - prev.distance
        if by == "elevation":
            p.elevation = float(rec.get("elevation") or 0.0)
            if run > 1e-6:
                p.slope_in = (p.elevation - prev.elevation) / run * 100.0
            else:
                p.problem = "At the same station as the point before: its grade can't be worked out"
                p.slope_in = prev.slope_in if prev.slope_in is not None else 0.0
        else:
            p.slope_in = float(rec.get("slope") or 0.0)
            p.elevation = prev.elevation + p.slope_in / 100.0 * max(run, 0.0)
        if p.distance < 1e-6:  # a grade point at the very start sets the start
            prof.pvis[0].elevation = p.elevation
            p.slope_in = None
        prev.slope_out = p.slope_in
        p._curve = float(rec.get("curve") or 0.0)  # (worked out below, once the grade after is known)
        prof.pvis.append(p)
        prev = p
    end_slope = prev.slope_in if prev.slope_in is not None else 0.0
    end = PVI("", float(length), prev.elevation + end_slope / 100.0 * max(length - prev.distance, 0.0), by="end",
              slope_in=end_slope)  # fmt: skip
    if length - prev.distance > 1e-6:
        prev.slope_out = end_slope
        prof.pvis.append(end)
    else:  # the last PVI is the end
        prev.slope_out = None
    # vertical curves: by length or by K; no longer than the room on either side
    for i, p in enumerate(prof.pvis[1:-1], start=1):
        c = getattr(p, "_curve", 0.0)
        a = None if p.slope_in is None or p.slope_out is None else abs(p.slope_out - p.slope_in)
        want = c if p.curve_by == "length" else (c * a if a else 0.0)
        before, after = prof.pvis[i - 1], prof.pvis[i + 1]
        # half the curve fits before (after the curve before ends) and after (the next one fits itself)
        room = 2.0 * min(p.distance - before.distance - before.length / 2.0, after.distance - p.distance)
        if want > room + 1e-6:
            p.problem = p.problem or f"Curve shortened to {max(room, 0):.2f} (no room for {want:.2f})"
            want = max(room, 0.0)
        p.length = max(float(want), 0.0)
        p.k = p.length / a if a and a > 1e-9 else None
    for p in prof.pvis:
        p.__dict__.pop("_curve", None)
    return prof


PINNED = ("elevation", "slope", "ground")  # a station with a height of its own ("": inherited)


@dataclass
class OverBase(VerticalProfile):
    """A profile laid over the line's own heights (0.42, Fen 261209: switched to Profile, the line "just sits
    wherever it was until a station is added"). base_d, base_z: the line as it was (on the ground, or at its drawn
    heights), by distance. Each station is a node: an inherited one at the line's height there, one with a height
    of its own pinned. straight[i]: the stretch from node i to node i + 1 has a pinned end and runs at a straight
    grade; the others follow the line as it was."""

    base_d: np.ndarray = None
    base_z: np.ndarray = None
    straight: list = field(default_factory=list)

    @property
    def points(self) -> list:
        """The stations with a height of their own."""
        return [p for p in self.pvis if p.key and p.by in PINNED]

    @property
    def nodes(self) -> list:
        """Every station's node, inherited ones too (the line's start and end left out)."""
        return [p for p in self.pvis if p.key]

    def z(self, d) -> np.ndarray:
        d = np.asarray(d, float)
        out = np.interp(d, self.base_d, self.base_z)
        for i, st in enumerate(self.straight):
            a, b = self.pvis[i], self.pvis[i + 1]
            if st and b.distance - a.distance > 1e-9:
                on = (d >= a.distance) & (d <= b.distance)
                out[on] = np.interp(d[on], [a.distance, b.distance], [a.elevation, b.elevation])
        for i, p in enumerate(self.pvis[1:-1], start=1):
            if p.length <= 0 or not (self.straight[i - 1] and self.straight[i]):
                continue
            g1, g2, half = p.slope_in / 100.0, p.slope_out / 100.0, p.length / 2.0
            x = d - (p.distance - half)
            on = (x >= 0) & (x <= p.length)
            out[on] = p.elevation - g1 * half + g1 * x[on] + (g2 - g1) / (2.0 * p.length) * x[on] ** 2
        return out

    def extra_distances(self) -> np.ndarray:
        out = [p.distance for p in self.pvis]
        for i, p in enumerate(self.pvis[1:-1], start=1):
            if p.length > 0 and self.straight[i - 1] and self.straight[i]:
                n = max(4, int(np.ceil(p.length / CURVE_STEP)))
                out.extend(np.linspace(p.distance - p.length / 2, p.distance + p.length / 2, n + 1))
        d = np.array(out, float)
        return np.unique(d[(d >= 0) & (d <= self.length)])


def build_over(length: float, base_d, base_z, points: list, ground_at=None) -> OverBase:
    """The profile over the line's own heights: points as in `build`, a record's grade_by also "ground" (on the
    terrain there, plus its ground_offset). ground_at(distance) -> the terrain's height there (local), or None."""
    base_d, base_z = np.asarray(base_d, float), np.asarray(base_z, float)
    base = lambda d: float(np.interp(d, base_d, base_z))  # noqa: E731
    prof = OverBase(length, [PVI("", 0.0, base(0.0), by="start")], base_d=base_d, base_z=base_z)
    prev = prof.pvis[0]
    for key, d, rec in sorted(points, key=lambda q: q[1]):
        by = rec.get("grade_by") or ""
        by = by if by in PINNED else ""
        p = PVI(key, float(np.clip(d, 0.0, length)), 0.0, by=by, curve_by=rec.get("curve_by") or "length")
        run = p.distance - prev.distance
        if by == "elevation":
            p.elevation = float(rec.get("elevation") or 0.0)
        elif by == "slope":
            p.elevation = prev.elevation + float(rec.get("slope") or 0.0) / 100.0 * max(run, 0.0)
        elif by == "ground":
            g = ground_at(p.distance) if ground_at is not None else None
            if g is None or not np.isfinite(g):
                p.problem = "Off the terrain: at the line's own height here"
                g = base(p.distance) - float(rec.get("ground_offset") or 0.0)
            p.elevation = float(g) + float(rec.get("ground_offset") or 0.0)
        else:
            p.elevation = base(p.distance)
        if run <= 1e-6 and by in PINNED and prev.by not in PINNED:  # at the node before (the line's start): it
            prev.elevation = p.elevation
            if prev.by != "start":  # an inherited station at the same place takes the pinned one's height
                prev.by = by
        p._curve = float(rec.get("curve") or 0.0) if by in PINNED else 0.0
        prof.pvis.append(p)
        prev = p
    end = PVI("", float(length), base(length), by="end")
    if length - prev.distance > 1e-6:
        prof.pvis.append(end)
    pv = prof.pvis
    pinned = [p.by in PINNED for p in pv]
    if len(pv) > 1 and pv[1].distance <= 1e-6 and pinned[1]:
        pinned[0] = True  # (a pinned station at the very start: the start is its)
    prof.straight = [pinned[i] or pinned[i + 1] for i in range(len(pv) - 1)]
    for i in range(len(pv) - 1):  # each stretch's grade (a stretch that follows the line: from end to end)
        run = pv[i + 1].distance - pv[i].distance
        g = (pv[i + 1].elevation - pv[i].elevation) / run * 100.0 if run > 1e-6 else None
        pv[i].slope_out = g
        pv[i + 1].slope_in = g if g is not None else pv[i].slope_in
        if g is None and pv[i + 1].by in PINNED and pv[i + 1].distance > 1e-6:
            pv[i + 1].problem = "At the same station as the point before: its grade can't be worked out"
    for i, p in enumerate(pv[1:-1], start=1):  # vertical curves, where the line is straight either side
        c = getattr(p, "_curve", 0.0)
        ok = prof.straight[i - 1] and prof.straight[i] and p.slope_in is not None and p.slope_out is not None
        a = abs(p.slope_out - p.slope_in) if ok else None
        want = (c if p.curve_by == "length" else (c * a if a else 0.0)) if ok else 0.0
        before, after = pv[i - 1], pv[i + 1]
        room = 2.0 * min(p.distance - before.distance - before.length / 2.0, after.distance - p.distance)
        if want > room + 1e-6:
            p.problem = p.problem or f"Curve shortened to {max(room, 0):.2f} (no room for {want:.2f})"
            want = max(room, 0.0)
        p.length = max(float(want), 0.0)
        p.k = p.length / a if a and a > 1e-9 else None
    for p in pv:
        p.__dict__.pop("_curve", None)
    return prof


def steep(prof, limit: float) -> list:
    """The stretches steeper than limit (%; 0: no limit): [(from distance, to distance, grade %)]. Checked
    along the profile as it is graded (a stretch that follows the ground too)."""
    if not limit or limit <= 0 or prof is None or prof.length <= 0:
        return []
    d = np.unique(np.concatenate([np.linspace(0.0, prof.length, max(int(prof.length // 2.0), 2) + 1),
                                  [p.distance for p in prof.pvis]]))  # fmt: skip
    z = prof.z(d)
    g = np.diff(z) / np.maximum(np.diff(d), 1e-9) * 100.0
    out, over = [], np.abs(g) > limit + 1e-6
    i = 0
    while i < len(g):
        if over[i]:
            j = i
            while j + 1 < len(g) and over[j + 1]:
                j += 1
            k = i + int(np.argmax(np.abs(g[i : j + 1])))
            out.append((float(d[i]), float(d[j + 1]), float(g[k])))
            i = j + 1
        else:
            i += 1
    return out


def start_height(project, el, ground) -> float:
    """The line's start: its Start elevation (local), or the ground there plus the Offset."""
    from . import grading

    prm = grading.params(el)
    if (prm.get("StartFrom") or "ground") == "elevation":
        return float(prm.get("StartElevation") or 0.0)
    xy = prm["points"][:1, :2]
    z = float(ground(xy)[0]) if ground is not None else float("nan")
    if not np.isfinite(z):
        z = float(prm["points"][0, 2])  # off the terrain: its own stored height
    return z + float(prm.get("Offset") or 0.0)


def of(project, el, ground, lay=None) -> VerticalProfile:
    """An Alignment's profile from its stations (lay: its stations.layout, if already worked out)."""
    from . import armature, grading, stations

    lay = lay or stations.layout(project, el)
    recs = stations.records(el)
    pts = [(s.key, s.distance, recs.get(s.key, {})) for s in lay.stations if s.distance is not None]
    prm = grading.params(el)
    over = prm.get("ProfileBase") or ""
    if over not in ("project", "keep"):  # a line from before 0.42: from its start, flat until a grade point
        return build(lay.length, start_height(project, el, ground), pts)
    # 0.42: over the line as it was (on the ground, or at its drawn heights)
    arm = armature.Armature(prm["points"], False, stations.line_settings(el, prm), over, ground,
                            float(prm.get("Offset") or 0.0))  # fmt: skip
    xy = arm.points[:, :2]
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    if cum[-1] > 1e-9:
        cum = cum * (lay.length / cum[-1])

    def ground_at(d):
        if ground is None:
            return None
        at = np.array([[np.interp(d, cum, xy[:, 0]), np.interp(d, cum, xy[:, 1])]])
        return float(np.asarray(ground(at), float)[0])

    return build_over(lay.length, cum, arm.points[:, 2], pts, ground_at)


def ground_for(project, sid):
    """The starting terrain of sid's phase, for a profile that starts on the ground."""
    from . import phases, regrade

    return regrade.StartingTerrain(project, phases.phase_of_state(project, sid)).sampler({})


def vertex_stations_warning(project, el) -> str:
    """What "Stations at every vertex" asks first when the Alignment already has stations at its vertices (Fen
    261210), or "" when there is nothing to lose."""
    from . import stations

    n = sum(1 for s in stations.layout(project, el).stations if s.kind == stations.VERTEX and not s.offset)
    if not n:
        return ""
    return (
        f"This Alignment already has {n} station{'s' if n != 1 else ''} at its vertices: their grades will be set "
        "again from the line as it is now, which undoes slopes and heights you typed. To give stations only to "
        "vertices that have none, use Add stations to new vertices. Go on?"
    )


def grade_at_vertices(project, el, sid, only_new: bool = False) -> tuple:
    """Every vertex of an Alignment a grade point fixed by its slope from the one before (0.33.3, Fen 261207: "a path
    with fixed percentage grade between vertex ... edit the fixed slope percentage between stations"), at the
    slopes the line has now, so nothing moves; Heights: Profile, starting at the first vertex's height. From then
    on a slope changed moves every vertex after it by the same amount (each later stretch keeps its slope: Civil
    3D's grades between PVIs), which his colleague's vertex editor didn't. A vertex that already has a station
    keeps it (made a grade point by slope if it wasn't one); pressed again, nothing is doubled or moved. Returns
    (the element holding it, what was done, said). only_new (0.44, "Add stations to new vertices"): stations only for
    the vertices that have none, at the slopes the line has there now; every other station as it is."""
    from . import grading, stations

    el = stations._holder(project, el, sid)  # (in an iteration, its own copy: Base unchanged)
    shown = grading.display_points(project, [el], sid)[el.GlobalId]
    ids = stations.ensure_vertex_ids(el)
    lay = stations.layout(project, el)
    dist = [d for _v, d in lay.vertices] or stations.vertex_distances(shown[:, :2], lay.line)
    if len(dist) != len(shown) or len(shown) < 2:
        raise ValueError("This line needs at least two vertices")
    z = np.asarray(shown[:, 2], float)
    at_vertex = {s.vertex: s for s in lay.stations if s.kind == stations.VERTEX and not s.offset}
    recs = stations.records(el)
    made = changed = 0
    # the first vertex too (0.34, Fen 261207: "doesn't put one on the starting vertex"): a grade point by its
    # elevation, which sets where the line starts (vertical.build: a grade point at the very start)
    s0 = at_vertex.get(ids[0])
    rec0 = (recs.get(s0.key) or {}) if s0 is not None else {}
    if only_new:
        if all(v in at_vertex for v in ids):
            return el, "Every vertex already has a station"
        for k in range(len(ids)):
            if ids[k] in at_vertex:
                continue
            if k == 0:
                el, _key = stations.add(project, el, sid, kind=stations.VERTEX, vertex=1, grade_by="elevation",
                                        elevation=round(float(z[0]), 6), curve_by="length", curve=0.0)  # fmt: skip
            else:
                run = dist[k] - dist[k - 1]
                slope = (z[k] - z[k - 1]) / run * 100.0 if run > 1e-9 else 0.0
                el, _key = stations.add(project, el, sid, kind=stations.VERTEX, vertex=k + 1, grade_by="slope",
                                        slope=round(slope, 6), curve_by="length", curve=0.0)  # fmt: skip
            made += 1
        if grading.params(el).get("ZMode") != "profile":
            el = grading.edit(project, el, sid, ZMode="profile", StartFrom="elevation", StartElevation=float(z[0]))
        return el, (
            f"{made} station{'s' if made != 1 else ''} added at the new vertices, at the slopes the line has "
            "there now; the other stations as they were"
        )
    if s0 is None:
        el, _key = stations.add(project, el, sid, kind=stations.VERTEX, vertex=1, grade_by="elevation",
                                elevation=round(float(z[0]), 6), curve_by="length", curve=0.0)  # fmt: skip
        made += 1
    elif rec0.get("grade_by") != "elevation" or abs(float(rec0.get("elevation") or 0.0) - z[0]) > 1e-6:
        el = stations.edit(project, el, sid, s0.key, grade_by="elevation", elevation=round(float(z[0]), 6))
        changed += 1
    for k in range(1, len(ids)):
        run = dist[k] - dist[k - 1]
        slope = (z[k] - z[k - 1]) / run * 100.0 if run > 1e-9 else 0.0
        s = at_vertex.get(ids[k])
        if s is None:
            el, _key = stations.add(project, el, sid, kind=stations.VERTEX, vertex=k + 1, grade_by="slope",
                                    slope=round(slope, 6), curve_by="length", curve=0.0)  # fmt: skip
            made += 1
        elif (recs.get(s.key) or {}).get("grade_by") != "slope" or abs(
            float((recs.get(s.key) or {}).get("slope") or 0.0) - slope
        ) > 1e-6:
            el = stations.edit(project, el, sid, s.key, grade_by="slope", slope=round(slope, 6))
            changed += 1
    el = grading.edit(project, el, sid, ZMode="profile", StartFrom="elevation", StartElevation=float(z[0]))
    n = len(ids) - 1
    said = (f"Every vertex is a grade point: the first by its elevation, the {n} after it each by its slope from the "
            "one before (as the line is now): change one and every vertex after it follows")  # fmt: skip
    if made or changed:
        said += f" ({made} stations added, {changed} changed)"
    return el, said
