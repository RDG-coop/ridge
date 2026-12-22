"""Stations along an Alignment (0.10.0; design: docs/briefs: design-stations).

A station is a place along an Alignment's armature, measured as a distance from its start plus the
Alignment's start station (Civil 3D's stationing; Fen 261122: plain numbers, "125.00 ft", no x+xx).
Two kinds (Fen's decision):

* a **vertex** station is tied to one of the armature's vertices by the vertex's own id, which
  stays with the vertex when the line is edited (points added, removed or moved), plus an optional
  offset along the line. At a filleted corner it sits in the middle of the arc. If its vertex is
  deleted the station stays, flagged, until it is tied to another vertex or removed.
* a **station-number** station stays at its number however the line changes; past the end of the
  line it is flagged too.

Stations are measured along the armature as it is graded (filleted and resampled), the same line
the grading uses.

Storage (authored, so it merges: one property per station, CONTRIBUTING rule 9):
* the vertex ids are IFC's own: the TagList of the armature's IfcCartesianPointList3D;
* Ridge_Stations on the Alignment: StartStation, and one property per station named by its key
  (S + 6 hex digits, never reused) holding a small JSON text, with the short id shown (S1, S2 …).

Derived (one way, CONTRIBUTING rule 4): an IfcAlignment per Alignment shown in a Base (and in an
exported state), its horizontal layout by IFC's PI method with the Alignment's fillet radius, the
start station and one IfcReferent per station. Written at Refresh, only when it changed.
"""

from __future__ import annotations

import json
import math
import secrets
from dataclasses import dataclass, field

import numpy as np
import shapely

from . import armature, log
from .pset_cache import cached_pset

PSET = "Ridge_Stations"
START = "StartStation"
ALIGNMENT_PSET = "Ridge_Alignment"
VERTEX, NUMBER = "vertex", "number"
KINDS = ((VERTEX, "At a vertex"), (NUMBER, "At a station number"))
MATCH = 0.01  # a point within this of where a vertex was is that vertex (project units)


def spacing(project) -> tuple[float, float]:
    """(tick, label) spacing along an Alignment: every 25 ft with a label every 100 ft (Fen 261122);
    in a metric project every 10 m, labeled every 50 m."""
    return (10.0, 50.0) if project.length_unit.is_metric else (25.0, 100.0)


def unit(project) -> str:
    return "m" if project.length_unit.is_metric else "ft"


def text(project, station: float) -> str:
    """A station as shown: "125.00 ft" (plain numbers, Fen 261122)."""
    return f"{station:.2f} {unit(project)}"


# ---------- vertex ids (IFC's TagList on the armature's points)


def _point_list(el):
    from . import states

    rep = next(r for r in states.representations(el) if r.RepresentationIdentifier == "Axis")
    return rep.Items[0].Points


def new_id(taken=()) -> str:
    while True:
        v = "V" + secrets.token_hex(3)
        if v not in taken:
            return v


def vertex_ids(el) -> list:
    """The armature's vertex ids, one per point ([] if it has none yet)."""
    return list(_point_list(el).TagList or [])


def ensure_vertex_ids(el) -> list:
    """Give the armature's points ids if they have none (or the wrong number). Returns them."""
    pl = _point_list(el)
    ids = list(pl.TagList or [])
    if len(ids) != len(pl.CoordList) or len(set(ids)) != len(ids):
        ids = []
        for _ in pl.CoordList:
            ids.append(new_id(ids))
        pl.TagList = ids
    return ids


def _in_order(olds, news) -> list:
    """Which of news each of olds is (len(news) >= len(olds)): positions in news, increasing, with the least total
    distance (each old point one new one, in the same order)."""
    m, n = len(olds), len(news)
    d = np.hypot(*(olds[:, None, :] - news[None, :, :]).transpose(2, 0, 1))
    best = np.full((m + 1, n + 1), np.inf)
    best[0, :] = 0.0
    for a in range(1, m + 1):
        for b in range(a, n + 1):
            best[a, b] = min(best[a, b - 1], best[a - 1, b - 1] + d[a - 1, b - 1])
    out, b = [], n
    for a in range(m, 0, -1):
        while best[a, b] == best[a, b - 1] and b > a:
            b -= 1
        out.append(b - 1)
        b -= 1
    return out[::-1]


def carry_ids(old_points, old_ids, new_points) -> list:
    """The ids of an edited line's points: a point where an old one was keeps its id; between two
    kept points, as many new points as there were old ones there are those points moved (in
    order); any other point is new and gets a new id. A vertex that is gone takes its id with it."""
    old = np.asarray(old_points, float)[:, :2]
    new = np.asarray(new_points, float)[:, :2]
    if not len(old_ids) or len(old_ids) != len(old):
        return []
    if len(old) == len(new):
        return list(old_ids)  # the same number of points: each moved (or not)
    match = [-1] * len(new)
    used = set()
    j0 = 0
    for i, q in enumerate(new):  # coincident points, in order along the line
        d = np.hypot(*(old[j0:] - q).T) if j0 < len(old) else np.array([])
        if len(d) and d.min() <= MATCH:
            j = j0 + int(d.argmin())
            match[i], j0 = j, j + 1
            used.add(j)
    anchors = [(-1, -1)] + [(i, j) for i, j in enumerate(match) if j >= 0] + [(len(new), len(old))]
    for (i0, a), (i1, b) in zip(anchors[:-1], anchors[1:]):
        gap_new, gap_old = list(range(i0 + 1, i1)), [j for j in range(a + 1, b) if j not in used]
        if gap_new and len(gap_new) == len(gap_old):  # moved points between two kept ones
            for i, j in zip(gap_new, gap_old):
                match[i] = j
                used.add(j)
        elif gap_old and len(gap_new) > len(gap_old):
            # points added there (Fen 261210: one dragged 26 ft while one was added after it lost its station):
            # every old point is one of the new ones, the nearest in order along the line, however far it went
            for i, j in zip(_in_order(old[gap_old], new[gap_new]), gap_old):
                match[gap_new[i]] = j
                used.add(j)
    # moved a little (Fen 261210: a vertex added and those either side of it moved, in one edit, lost their ids):
    # between two kept points, each old point left takes the nearest new point left, in order along the line, if
    # it is within half the length of the old point's shorter segment (further than that it is a new vertex)
    anchors = [(-1, -1)] + [(i, j) for i, j in enumerate(match) if j >= 0] + [(len(new), len(old))]
    for (i0, a), (i1, b) in zip(anchors[:-1], anchors[1:]):
        free_new = [i for i in range(i0 + 1, i1) if match[i] < 0]
        start = 0
        for j in [j for j in range(a + 1, b) if j not in used]:
            segs = [np.hypot(*(old[j] - old[k])) for k in (j - 1, j + 1) if 0 <= k < len(old)]
            near = max(MATCH, 0.5 * min(segs)) if segs else MATCH
            best = None
            for pos in range(start, len(free_new)):
                d = float(np.hypot(*(new[free_new[pos]] - old[j])))
                if d <= near and (best is None or d < best[1]):
                    best = (pos, d)
            if best is not None:
                match[free_new[best[0]]] = j
                used.add(j)
                start = best[0] + 1
    out = [old_ids[j] if j >= 0 else None for j in match]
    taken = set(old_ids)
    for i, v in enumerate(out):
        if v is None:
            out[i] = new_id(taken)
            taken.add(out[i])
    return out


# ---------- station records


def _records(el) -> dict:

    ps = cached_pset(el, PSET) or {}
    out = {}
    for k, v in ps.items():
        if k in ("id", START) or not isinstance(v, str) or k.startswith(VERTEX_KEY):
            continue  # (a vertex's own settings, 0.39, are kept beside the stations: vertex_records)
        try:
            out[k] = json.loads(v)
        except ValueError as e:
            log.caught(e, f"stations: {el.GlobalId} {k} unreadable")
    return out


VERTEX_KEY = "V"  # a vertex's id (V and 6 hex digits; a station's key starts with S)


def vertex_records(el) -> dict:
    """{vertex id: what that vertex holds} (0.39: {"fillet": radius}), kept in Ridge_Stations under the
    vertex's own id, one property a vertex (so two people's changes to different vertices merge)."""
    out = {}
    for k, v in (cached_pset(el, PSET) or {}).items():
        if not k.startswith(VERTEX_KEY) or not isinstance(v, str):
            continue
        try:
            got = json.loads(v)
        except ValueError as e:
            log.caught(e, f"stations: {el.GlobalId} {k} unreadable")
            continue
        if isinstance(got, dict):
            out[k] = got
    return out


def vertex_fillet(el, number: int):
    """The radius the vertex (counted from 1) has of its own, or None (the station's before it, or the
    Alignment's, holds there)."""
    ids = vertex_ids(el)
    if not 1 <= int(number) <= len(ids):
        return None
    r = vertex_records(el).get(ids[int(number) - 1], {}).get("fillet")
    return None if r in ("", None) else float(r)


def set_vertex_fillet(project, el, sid, number: int, radius):
    """Give a vertex (counted from 1) a fillet radius of its own (0: sharp), or None to take it away.
    Returns the element holding it (an iteration's own copy)."""
    el = _holder(project, el, sid)
    ids = ensure_vertex_ids(el)
    if not 1 <= int(number) <= len(ids):
        raise ValueError(f"There is no vertex {number} (the line has {len(ids)})")
    key = ids[int(number) - 1]
    if radius in ("", None):
        project.set_pset(el, PSET, {key: None})
    else:
        rec = dict(vertex_records(el).get(key, {}), fillet=max(float(radius), 0.0))
        project.set_pset(el, PSET, {key: json.dumps(rec, sort_keys=True)})
    project.forget("stale")
    return el


def corner_radii(el, prm=None) -> tuple:
    """Each drawn point's own fillet radius, in order (None: the Alignment's own), or () when no vertex and no
    station sets one (0.39, Fen 261208: "fillet by station and by vertex"). A vertex's own comes first;
    else the radius of the last station at or before it that sets one ("from here on"); else None.

    Where a station lies is reckoned along the line as drawn (corner to corner): a vertex station at its
    vertex plus its offset, a station number at its number less the start station. The rounded line is a
    little shorter than the drawn one, so a station number set right at a corner should be a vertex station."""
    from . import grading

    prm = prm or grading.params(el)
    pts = np.asarray(prm["points"], float)[:, :2]
    ids = vertex_ids(el)
    own = vertex_records(el) if len(ids) == len(pts) else {}
    from_station = [(k, r) for k, r in _records(el).items() if r.get("fillet") not in ("", None)]
    if not from_station and not any(v.get("fillet") not in ("", None) for v in own.values()):
        return ()
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]) if len(pts) > 1 else np.zeros(len(pts))
    start = start_station(el)
    marks = []
    for _k, r in from_station:
        if r.get("kind") == VERTEX:
            if r.get("vertex") not in ids:
                continue  # (its vertex is gone: flagged in the list, and it sets nothing)
            at = float(d[ids.index(r["vertex"])]) + float(r.get("offset") or 0.0)
        else:
            at = float(r.get("station") or 0.0) - start
        marks.append((at, max(float(r["fillet"]), 0.0)))
    marks.sort()
    out = []
    for i in range(len(pts)):
        mine = own.get(ids[i], {}).get("fillet") if own else None
        if mine not in ("", None):
            out.append(max(float(mine), 0.0))
            continue
        held = [r for at, r in marks if at <= d[i] + 1e-6]
        out.append(held[-1] if held else None)
    return tuple(out)


def line_settings(el, prm=None):
    """How the Alignment's drawn line is made the line that is graded: its fillet, each corner's own, its
    resample spacing (armature.LineSettings)."""
    from . import grading

    prm = prm or grading.params(el)
    return armature.LineSettings(float(prm["Fillet"]), float(prm["Resample"]), corner_radii(el, prm),
                                 grading.handles_of(prm))  # fmt: skip


records = _records  # {key: record}: what each station holds (vertical.py reads a PVI's settings)
PLACE_KEYS = ("kind", "vertex", "offset", "station", "name", "id")  # where a station is; the rest of a
# record is what it carries (a PVI's settings, part A; a cross-section's, part B), kept as it is


def start_station(el) -> float:

    return float((cached_pset(el, PSET) or {}).get(START) or 0.0)


@dataclass
class Station:
    key: str
    kind: str
    name: str = ""
    ident: str = ""  # its short id on this Linear: S1, S2 … in order along the line (0.44; until then kept as given)
    vertex: str = ""  # a vertex station's vertex id
    offset: float = 0.0  # a vertex station's offset along the line
    number: float = 0.0  # a station-number station's station
    distance: float | None = None  # along the line from its start (None: not on the line)
    station: float | None = None  # start station + distance
    xy: tuple | None = None
    vertex_no: int | None = None  # the vertex's place along the line, from 1 (shown to the user)
    problem: str = ""  # why it is flagged ("" if it isn't)
    pvi: object = None  # its grade point in the Linear's profile (vertical.PVI), when it is one
    z: float | None = None  # the profile's height here (local), with Heights: Profile
    section: str = ""  # the cross-section it starts (part B; "" none)


@dataclass
class Layout:
    """An Alignment's stations, worked out along its graded line."""

    guid: str
    tag: str
    line: np.ndarray  # (n, 2) the armature as graded
    length: float
    start: float
    stations: list = field(default_factory=list)
    vertices: list = field(default_factory=list)  # [(vertex id, distance)] in order
    half: float = 3.0  # half a tick's length (half the cross-section's base, at least 2 ft)
    profile: object = None  # the Linear's profile (vertical.VerticalProfile), once worked out

    def at(self, distance: float):
        """(x, y) and the line's direction (unit (dx, dy)) at a distance along it."""
        d = float(np.clip(distance, 0.0, self.length))
        seg = np.diff(self.line, axis=0)
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*seg.T))])
        i = int(np.clip(np.searchsorted(cum, d, side="right") - 1, 0, len(seg) - 1))
        ln = cum[i + 1] - cum[i]
        f = (d - cum[i]) / ln if ln > 0 else 0.0
        u = seg[i] / ln if ln > 0 else np.array([1.0, 0.0])
        return self.line[i] + seg[i] * f, u

    def ticks(self, tick: float, label: float) -> list:
        """[(station, (x, y), (dx, dy), major)] every tick along the line (major: labeled)."""
        out = []
        if tick <= 0 or self.length <= 0:
            return out
        s = math.ceil(self.start / tick - 1e-9) * tick
        while s <= self.start + self.length + 1e-9:
            xy, u = self.at(s - self.start)
            major = abs(s / label - round(s / label)) < 1e-6
            out.append((s, tuple(xy), tuple(u), major))
            s += tick
        return out


def _graded_line(el, points=None) -> np.ndarray:
    from . import grading

    prm = grading.params(el)
    if points is not None:
        prm = dict(prm, points=np.asarray(points, float))
    return armature.process(prm["points"], line_settings(el, prm), False)[:, :2]


def vertex_distances(raw_xy, line) -> list:
    return _vertex_distances(raw_xy, line)


def _vertex_distances(raw_xy, line) -> list:
    """Each raw vertex's distance along the graded line: the nearest point on it, searched in
    order (so a line that comes back near itself doesn't jump), which at a filleted corner is the
    middle of the arc."""
    ls = shapely.LineString(line)
    total = ls.length
    out, at = [], 0.0
    raw_len = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(raw_xy, axis=0).T))])
    for i, q in enumerate(raw_xy):
        if i == 0:
            out.append(0.0)
            continue
        if i == len(raw_xy) - 1:
            out.append(total)
            continue
        ahead = raw_len[min(i + 1, len(raw_xy) - 1)] - raw_len[i - 1]  # never further than the raw line
        part = shapely.ops.substring(ls, at, min(total, at + ahead + MATCH))
        d = at + float(part.project(shapely.Point(q))) if part.length > 0 else at
        out.append(d)
        at = d
    return out


def layout(project, el, points=None) -> Layout:
    """An Alignment's stations along its graded line, each placed or flagged. points: the line as it is being edited,
    not yet in the IFC (0.44, Fen 261210: "before refresh the stations dont update"); its vertices keep their ids as
    the edit will (carry_ids)."""
    import shapely.ops  # noqa: F401 (substring)

    from . import grading, profiles

    prm = grading.params(el)
    ids = vertex_ids(el)
    if points is not None:
        points = np.asarray(points, float)
        ids = carry_ids(prm["points"], ids, points) or ids
        prm = dict(prm, points=points)
    raw = prm["points"][:, :2]
    line = _graded_line(el, None if points is None else points)
    length = float(shapely.LineString(line).length) if len(line) > 1 else 0.0
    prof = profiles.get(project, prm["Profile"]) or grading.default_profile(project, grading.LINEAR)
    lay = Layout(el.GlobalId, grading.tag_of(el), line, length, start_station(el),
                 half=max(prof.base_width / 2.0, 0.6 if project.length_unit.is_metric else 2.0))  # fmt: skip
    dist = _vertex_distances(raw, line) if len(raw) > 1 else [0.0] * len(raw)
    lay.vertices = list(zip(ids, dist)) if len(ids) == len(raw) else []
    where = {v: (k, d) for k, (v, d) in enumerate(lay.vertices)}
    for key, rec in sorted(_records(el).items()):
        s = Station(key, rec.get("kind", NUMBER), str(rec.get("name") or ""), str(rec.get("id") or ""))
        s.section = str(rec.get("section") or "")
        if s.kind == VERTEX:
            s.vertex, s.offset = str(rec.get("vertex") or ""), float(rec.get("offset") or 0.0)
            if s.vertex not in where:
                s.problem = "Its vertex was deleted: tie it to another vertex, or remove it"
            else:
                k, d = where[s.vertex]
                s.vertex_no, s.distance = k + 1, d + s.offset
        else:
            s.number = float(rec.get("station") or 0.0)
            s.distance = s.number - lay.start
        if s.distance is not None:
            if s.distance < -1e-6 or s.distance > length + 1e-6:
                s.problem = s.problem or "Past the end of the line"
                s.distance = None
            else:
                s.distance = float(np.clip(s.distance, 0.0, length))
                s.station = lay.start + s.distance
                s.xy = tuple(lay.at(s.distance)[0])
        lay.stations.append(s)
    lay.stations.sort(key=lambda s: (s.distance is None, s.distance or 0.0, s.key))
    for n, s in enumerate(lay.stations, 1):  # 0.44 (Fen 261210): S1, S2 … in order along the line, as vertices are
        s.ident = f"S{n}"
    return lay


def summary(project, s: Station) -> str:
    """What a station is, in a few words: "Vertex 3 + 10.00 ft", "Station number" (its elevation
    and cross-section join this as they are built); why it is flagged, if it is."""
    if s.kind == VERTEX:
        out = f"Vertex {s.vertex_no}" if s.vertex_no else "Deleted vertex"
        if s.offset:
            out += f" {'+' if s.offset > 0 else '−'} {text(project, abs(s.offset))}"
    else:
        out = "Station number" if s.station is not None else f"Station number {text(project, s.number)}"
    if s.section:  # the cross-section it starts (part B)
        out += f" · {s.section}"
    p = s.pvi
    if p is not None:  # a grade point (Heights: Profile): its elevation, grades and curve
        out += f" · El {text(project, p.elevation + project.origin[2])}"
        g = [f"{x:+.2f}%" for x in (p.slope_in, p.slope_out) if x is not None]
        if g:
            out += " · " + " → ".join(g)
        if p.length > 0:
            out += f" · curve {text(project, p.length)}" + (f" (K {p.k:.1f})" if p.k else "")
        if p.problem:
            out += f" · ⚠ {p.problem}"
    return f"⚠ {out}: {s.problem}" if s.problem else out


def label(project, s: Station) -> str:
    """A station's map label, one item a line (Fen 261122): id, station, name, summary."""
    parts = (s.ident, text(project, s.station) if s.station is not None else "", s.name,
             *summary(project, s).split(" · "))  # fmt: skip
    return "\n".join(x for x in parts if x)


def label_places(project, lay, ticks, half, vertices=None) -> list:
    """Where both apps put the labels (Fen 261122), off the line so they are easy to read: a tick's
    station just past the tick's end, parallel to it (turned so it never reads upside down; anchor
    "start" or "end": which end of the text is at the point), a station's lines just above its
    mark, horizontal (anchor "above"), and each vertex's number and station just below it ("below").
    [{"kind", "text", "xy" (local), "angle" (degrees, counter-clockwise from east), "anchor"}]"""
    gap = 0.3 if project.length_unit.is_metric else 1.0
    out = []
    for st, xy, u, major in ticks:
        if not major:
            continue
        n = np.array([-u[1], u[0]])
        at = np.asarray(xy, float) + n * (half * 0.8 + gap)
        a = math.degrees(math.atan2(n[1], n[0]))
        anchor = "start"
        if a > 100 or a <= -80:  # pointing left (or down): turned round, its end at the point (upright text;
            # an upright one reads upward, as maps do)
            a, anchor = (a - 180 if a > 0 else a + 180), "end"
        out.append({"kind": "tick", "text": text(project, st), "xy": tuple(at), "angle": a, "anchor": anchor})
    dists = [d for _vid, d in lay.vertices]
    if not dists and vertices:  # (no vertex ids yet: the vertices' own distances, 0.33.4)
        dists = [v.distance for v in vertices]
    for k, dist in enumerate(dists):  # each vertex: its number and station, below it (Fen 261125)
        xy, u = lay.at(dist)
        n = np.array([-u[1], u[0]])
        ends = (xy - n * half * 0.6, xy + n * half * 0.6)
        low = min(ends, key=lambda q: q[1]) - (0.0, gap)
        v = vertices[k] if vertices is not None and k < len(vertices) else None
        if v is not None:  # Vertex Labels (0.33.4, Fen 261207: "label each vertex ... with elevation, slope etc,
            # maybe in purple"): its number, station, elevation and the slopes either side
            unit = "m" if project.length_unit.is_metric else "ft"
            slopes = " │ ".join(f"{q:+.2f}%" for q in (v.slope_in, v.slope_out) if q is not None)
            words = [f"V{k + 1}", text(project, lay.start + dist), f"El {v.z + project.origin[2]:.2f} {unit}", slopes]
            out.append({"kind": "vertex_detail", "text": "\n".join(w for w in words if w), "xy": tuple(low),
                        "angle": 0.0, "anchor": "below", "at": tuple(xy)})  # fmt: skip
            continue
        out.append(
            {
                "kind": "vertex",
                "text": f"V{k + 1}  {text(project, lay.start + dist)}",
                "xy": tuple(low),
                "angle": 0.0,
                "anchor": "below",
                "at": tuple(xy),
            }
        )  # fmt: skip  (0.44: its point, for a leader)
    for s in lay.stations:
        if s.xy is None:
            continue
        xy, u = lay.at(s.distance)
        n = np.array([-u[1], u[0]])
        ends = (xy - n * half * 1.2, xy + n * half * 1.2)
        top = max(ends, key=lambda q: q[1]) + (0.0, gap)
        out.append(
            {
                "kind": "station",
                "text": label(project, s),
                "xy": tuple(top),
                "angle": 0.0,
                "anchor": "above",
                "station": s.key,
                "at": tuple(xy),
            }
        )  # fmt: skip  (0.43: which station, and where it is)
    return out


def describe(project, s: Station) -> str:
    """A station's one line: "125.00 ft · at vertex 3 + 2.00 ft · name" or "40.00 ft · station number · Gate"."""
    where = text(project, s.station) if s.station is not None else "⚠ not on the line"
    if s.kind == VERTEX:
        how = f"at vertex {s.vertex_no}" if s.vertex_no else "at a deleted vertex"
        if s.offset:
            how += f" {'+' if s.offset > 0 else '−'} {text(project, abs(s.offset))}"
    else:
        how = "station number" if s.station is not None else f"station number {text(project, s.number)}"
    return " · ".join(x for x in (where, how, s.name) if x)


# ---------- authoring


def _holder(project, el, sid):
    """The element that takes a change in sid (in an iteration a Base Alignment is copied first,
    Base unchanged, as for any edit)."""
    from . import grading, states

    el = grading.current_in(project, el, sid)
    if states.is_base(project, sid) or states.exists_only_in(project, el, sid):
        return el
    return grading.edit(project, el, sid)


def add(project, el, sid, kind=NUMBER, station=None, vertex=None, offset=0.0, name="", **carries) -> tuple:
    """A new station on an Alignment. kind "number": at station (a number); "vertex": at the vertex
    with this id (or its place from 1), plus offset; carries: what it holds (a PVI's settings …).
    Returns (the element holding it, its key)."""
    el = _holder(project, el, sid)
    rec = _record(el, kind, station, vertex, offset, name)
    rec.update({k: v for k, v in carries.items() if v is not None and not (k == "fillet" and v == "")})
    have = _records(el)
    used = {str(r.get("id") or "") for r in have.values()}
    n = 1
    while f"S{n}" in used:
        n += 1
    rec["id"] = f"S{n}"
    key = "S" + secrets.token_hex(3)
    while key in have:
        key = "S" + secrets.token_hex(3)
    project.set_pset(el, PSET, {key: json.dumps(rec, sort_keys=True)})
    project.forget("stale")
    return el, key


def _record(el, kind, station, vertex, offset, name, keep=None) -> dict:
    """keep: a vertex id already stored, kept as it is even if its vertex is gone (still flagged)."""
    from .naming import NAME_LENGTH

    name = str(name or "").strip()[:NAME_LENGTH]
    if kind == VERTEX:
        ids = ensure_vertex_ids(el)
        if isinstance(vertex, int) or (isinstance(vertex, str) and vertex.isdigit()):
            k = int(vertex) - 1
            if not 0 <= k < len(ids):
                raise ValueError(f"There is no vertex {vertex} (the line has {len(ids)})")
            vertex = ids[k]
        if vertex in ("", None) and keep:
            vertex = keep
        if vertex not in ids and vertex != keep:
            raise ValueError("That vertex isn't on this line")
        return {"kind": VERTEX, "vertex": vertex, "offset": float(offset or 0.0), "name": name or ""}
    if station is None:
        raise ValueError("A station number is needed")
    return {"kind": NUMBER, "station": float(station), "name": name or ""}


def edit(project, el, sid, key, **values) -> object:
    """Change a station (kind, station, vertex, offset, name, and what it carries). Returns the
    element holding it."""
    el = _holder(project, el, sid)
    rec = _records(el).get(key)
    if rec is None:
        raise ValueError("That station is gone")
    keep = rec.get("vertex") if rec.get("kind") == VERTEX else None
    rec = dict(rec, **{k: v for k, v in values.items() if k != "kind" and v is not None})
    kind = values.get("kind", rec.get("kind", NUMBER))
    ident = rec.get("id")
    carries = {k: v for k, v in rec.items() if k not in PLACE_KEYS}
    if carries.get("fillet") in ("", None):  # (0.39: a station's fillet taken away)
        carries.pop("fillet", None)
    rec = _record(el, kind, rec.get("station"), rec.get("vertex"), rec.get("offset"), rec.get("name"), keep)
    rec.update(carries)
    if ident:
        rec["id"] = ident
    project.set_pset(el, PSET, {key: json.dumps(rec, sort_keys=True)})
    project.forget("stale")
    return el


def remove(project, el, sid, key) -> object:
    el = _holder(project, el, sid)
    project.set_pset(el, PSET, {key: None})
    project.forget("stale")
    return el


def set_start(project, el, sid, value: float) -> object:
    el = _holder(project, el, sid)
    project.set_pset(el, PSET, {START: float(value)})
    project.forget("stale")
    return el


def at_point(project, el, xy, snap: float) -> dict:
    """What a click at xy (local) adds: a vertex station if a vertex is within snap, otherwise a
    station-number station at the nearest point on the line, rounded to 0.01."""
    from . import grading

    lay = layout(project, el)

    pts = grading.params(el)["points"][:, :2]
    d = np.hypot(*(pts - np.asarray(xy, float)[:2]).T)
    k = int(d.argmin())
    if d[k] <= snap:
        return {"kind": VERTEX, "vertex": k + 1}
    along = float(shapely.LineString(lay.line).project(shapely.Point(xy[:2])))
    return {"kind": NUMBER, "station": round(lay.start + along, 2)}


def copy_records(project, src, dst) -> None:
    """A copy of an Alignment (an iteration's edit) carries its stations and start station."""

    ps = {k: v for k, v in (cached_pset(src, PSET) or {}).items() if k != "id"}
    if ps:
        project.set_pset(dst, PSET, ps)


# ---------- the derived IfcAlignment


def _pi_layout(el):
    """The armature's points of intersection and each corner's radius as the fillet makes it
    (smaller where a segment is too short), for IFC's PI method."""
    from . import grading

    prm = grading.params(el)
    p = prm["points"][:, :2]
    keep = [0]
    for i in range(1, len(p) - 1):  # drop points on a straight line (no corner there)
        u, w = p[keep[-1]] - p[i], p[i + 1] - p[i]
        if np.linalg.norm(u) < 1e-9 or np.linalg.norm(w) < 1e-9:
            continue
        if abs(u[0] * w[1] - u[1] * w[0]) / (np.linalg.norm(u) * np.linalg.norm(w)) > 1e-6:
            keep.append(i)
    keep.append(len(p) - 1)
    pi = p[keep]
    whole = float(prm["Fillet"])
    own = corner_radii(el, prm)  # (0.39: a corner's own radius, by vertex or by station)
    radii = []
    for i in range(1, len(pi) - 1):
        a, b, c = pi[i - 1], pi[i], pi[i + 1]
        u, w = a - b, c - b
        la, lc = np.linalg.norm(u), np.linalg.norm(w)
        theta = math.acos(float(np.clip((u / la) @ (w / lc), -1.0, 1.0)))
        radius = whole if not own or own[keep[i]] is None else float(own[keep[i]])
        if radius <= 0:
            radii.append(0.0)
            continue
        t = min(radius / math.tan(theta / 2), 0.5 * la, 0.5 * lc)
        radii.append(t * math.tan(theta / 2))
    return pi, radii


def _vertical_layout(project, el, lay):
    """With Heights: Profile, the profile for IFC's vertical PI method: [(distance, height)] from the
    line's start to its end, and each grade point's curve length; (None, None) otherwise."""
    from . import grading, phases, regrade, vertical

    if grading.params(el).get("ZMode") != "profile":
        return None, None
    pid = phases.phase_of(project, el)
    ground = regrade.StartingTerrain(project, pid).sampler({}) if pid else None
    lay.profile = vertical.of(project, el, ground, lay)
    pv = lay.profile.pvis
    return [(p.distance, p.elevation) for p in pv], [p.length for p in pv[1:-1]]


def _signature(project, el, lay) -> str:
    import hashlib

    pi, radii = _pi_layout(el)
    marks = [(s.key, s.ident, s.name, None if s.distance is None else round(s.distance, 4)) for s in lay.stations]
    vp, lengths = _vertical_layout(project, el, lay)
    vertical_part = None if vp is None else [np.round(vp, 4).tolist(), np.round(lengths, 4).tolist()]
    data = [np.round(pi, 4).tolist(), np.round(radii, 4).tolist(), round(lay.start, 4), el.Name, marks, vertical_part]
    return hashlib.sha1(json.dumps(data).encode()).hexdigest()[:16]


def _ridge_alignments(project) -> dict:

    out = {}
    for al in project.model.by_type("IfcAlignment"):
        ps = cached_pset(al, ALIGNMENT_PSET) or {}
        if ps.get("Source"):
            out.setdefault(ps["Source"], []).append((al, ps.get("Signature")))
    return out


def _segment_end(seg, length=None):
    """Where a curve segment of an alignment ends (x, y), from its own start, heading and length: a line, or an
    arc of a circle (a length above zero turns left)."""
    pl = seg.Placement
    x, y = (float(c) for c in pl.Location.Coordinates[:2])
    d = pl.RefDirection.DirectionRatios if pl.RefDirection else (1.0, 0.0)
    h = math.atan2(d[1], d[0])
    length = float(seg.SegmentLength.wrappedValue) if length is None else float(length)
    curve = seg.ParentCurve
    if not curve.is_a("IfcCircle"):
        return x + length * math.cos(h), y + length * math.sin(h)
    r = float(curve.Radius)
    side = 1.0 if length > 0 else -1.0
    cx, cy = x - r * math.sin(h) * side, y + r * math.cos(h) * side
    return cx + r * math.sin(h + length / r) * side, cy - r * math.cos(h + length / r) * side


def mend_arcs(model, segments_before=(), flat_before=(), tol: float = 1e-3) -> int:
    """0.52 (the second review's F7; Fen 261212: "I definitely want to be able to use them"). IFC has nothing
    against a hairpin corner. IfcOpenShell's `create_by_pi_method` rounds some of them THE LONG WAY ROUND: a left
    turn of 166 degrees comes out as a right turn of 194, which ends feet away from the next segment and breaks
    IFC's rule that an alignment's curve is continuous (11 curves in Site A' file). Each arc written since
    `segments_before` that does not end where the next segment starts, and would the other way round, is turned
    the other way: its length, and the same on the alignment's own horizontal segment (its radius' sign too).
    Returns how many. One that ends in the wrong place either way is left and said in the log."""
    changed = 0
    for curve in model.by_type("IfcCompositeCurve", include_subtypes=False):  # (the plan's curve, not the profile's)
        segs = list(curve.Segments or ())
        if not segs or segs[0].id() in segments_before:
            continue
        turned = []
        for i, seg in enumerate(segs[:-1]):
            if not seg.is_a("IfcCurveSegment") or not seg.ParentCurve.is_a("IfcCircle"):
                continue
            nxt = segs[i + 1].Placement.Location.Coordinates[:2]
            ex, ey = _segment_end(seg)
            if math.hypot(ex - nxt[0], ey - nxt[1]) <= tol:
                continue
            length, r = float(seg.SegmentLength.wrappedValue), float(seg.ParentCurve.Radius)
            other = -math.copysign(2.0 * math.pi * r - abs(length), length)
            ox, oy = _segment_end(seg, other)
            if math.hypot(ox - nxt[0], oy - nxt[1]) > tol:
                log.note(f"an arc of an IFC alignment ends {math.hypot(ex - nxt[0], ey - nxt[1]):.3f} from the "
                         "next segment and Ridge could not mend it")  # fmt: skip
                continue
            seg.SegmentLength = model.create_entity(seg.SegmentLength.is_a(), other)
            if seg.Transition == "DISCONTINUOUS":
                seg.Transition = "CONTSAMEGRADIENT"
            turned.append((abs(length), r, abs(other)))
            changed += 1
        if not turned:
            continue
        # the same corners as the alignment itself describes them (found by their length and radius)
        for flat in model.by_type("IfcAlignmentHorizontalSegment"):
            if flat.id() in flat_before or flat.PredefinedType != "CIRCULARARC":
                continue
            for was, r, now in turned:
                if (
                    abs(float(flat.SegmentLength) - was) < 1e-6
                    and abs(abs(float(flat.StartRadiusOfCurvature)) - r) < 1e-9
                ):
                    flat.SegmentLength = now
                    flat.StartRadiusOfCurvature = -float(flat.StartRadiusOfCurvature)
                    flat.EndRadiusOfCurvature = -float(flat.EndRadiusOfCurvature)
                    break
    return changed


def _remove_alignment(project, al) -> None:
    import ifcopenshell.api
    import ifcopenshell.util.element

    m = project.model
    things, i = [al], 0
    while i < len(things):
        for rel in getattr(things[i], "IsNestedBy", None) or []:
            things.extend(o for o in rel.RelatedObjects if o not in things)
        i += 1
    params = [t.DesignParameters for t in things if t.is_a("IfcAlignmentSegment") and t.DesignParameters]
    for t in reversed(things):
        ifcopenshell.api.run("root.remove_product", m, product=t)
    for d in params:
        ifcopenshell.util.element.remove_deep2(m, d)


def write_alignments(project) -> int:
    """The derived IfcAlignment of each Alignment in a Base (standard IFC: other software sees the
    Alignment's line and stations): rewritten only where it changed; those of Alignments gone removed.
    Returns how many were written."""
    import ifcopenshell.api.alignment as ifc_alignment

    from . import grading, states

    have = _ridge_alignments(project)
    wanted = {el.GlobalId: el for el in grading.elements(project, grading.LINEAR) if states.is_standard(project, el)}
    for guid, items in list(have.items()):
        if guid not in wanted:
            for al, _sig in items:
                _remove_alignment(project, al)
    n = 0
    for guid, el in wanted.items():
        try:
            lay = layout(project, el)
            if len(lay.line) < 2 or lay.length <= 0:
                continue
            sig = _signature(project, el, lay)
            items = have.get(guid, [])
            if len(items) == 1 and items[0][1] == sig:
                continue
            for al, _sig in items:
                _remove_alignment(project, al)
            pi, radii = _pi_layout(el)
            name = f"{lay.tag} {el.Name}".strip()
            vpoints, lengths = _vertical_layout(project, el, lay)
            al = ifc_alignment.create_by_pi_method(project.model, name, pi.tolist(), radii, vpoints=vpoints,
                                                   lengths=lengths, start_station=lay.start)  # fmt: skip
            for s in lay.stations:
                if s.distance is None:
                    continue
                ifc_alignment.add_positioning_referent(
                    project.model,
                    f"{s.ident} {s.name or text(project, s.station)}".strip(),
                    al,
                    s.distance,
                    s.station,
                    el,
                )
            project.set_pset(al, ALIGNMENT_PSET, {"Source": guid, "Signature": sig})
            n += 1
        except Exception as e:  # never silently: logged; the design itself is unaffected
            log.caught(e, f"stations.write_alignments {guid}")
    try:  # (those just written, and those a Ridge before 0.52 wrote: once mended, nothing more to do)
        mended = mend_arcs(project.model) if (n or have) else 0
        if mended:
            log.note(f"{mended} corner(s) of the IFC alignments turned the short way round")
    except Exception as e:  # never silently
        log.caught(e, "stations.mend_arcs")
    return n
