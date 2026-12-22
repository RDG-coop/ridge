"""Cross-sections by station along an Alignment (0.10.0, part B; design docs/briefs: design-stations; Fen 261122).

A cross-section (Civil 3D: an assembly; IFC: IfcOpenCrossProfileDef, its points tagged) is an
ordered list of **named points on each side** of the Alignment's line, from the line outward, each a
width across and a slope (%) from the point before: a flat base is one point, "EdgeOfBase", at half
its width and 0%; a crowned path falls 2% to "EdgeOfPath"; a swale goes down to "SwaleBottom" then
up to "SwaleTop". Beyond the last point the sides run to the ground (or stop) as before.

Along an Alignment:
* The Alignment's own Cross-section is the one at its start. A station can set another (its
  "Cross-section"); **between two, each point's width and slope blend in a straight line by
  station** (a sharp change: two stations close together).
* Points are **matched by their names**; a point only one of the two has **grows from flat** (no
  width, no slope) in the other; two cross-sections whose shared points come in a **different
  order can't blend**: refused, with a message.
* The **sides** (cut and fill slopes) don't blend: each cross-section's own apply from its station
  on (they switch there).
* After the last station that sets one, its cross-section holds to the end.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely

from . import kinds

EDGE = "EdgeOfBase"
WALL_TAG = "Retainingwall"  # a retaining wall's point (xsections.py names it so: "Retainingwall1")


@dataclass(frozen=True)
class Section:
    left: tuple  # ((tag, width, slope %), ...) from the line outward
    right: tuple
    cut_run: float = 3.0
    fill_run: float = 3.0
    stops: frozenset = frozenset()  # (side, tag): a piece that stops at the next station (0.34; else it tapers)
    walls: tuple = ()  # (side, tag, where, piece index): its retaining walls (0.34)
    tapers: tuple = ()  # (side, tag, distance, "end" | "start"): a taper over a distance (0.39)

    @classmethod
    def of(cls, prof) -> Section:
        """A cross-section (profiles.Profile) as points: its own, or a flat base of its width."""
        left = tuple(prof.left) if prof.left else ((EDGE, prof.base_width / 2.0, 0.0),)
        right = tuple(prof.right) if prof.right else left
        return cls(left, right, prof.cut_run, prof.fill_run, getattr(prof, "stops", frozenset()),
                   tuple(getattr(prof, "walls", ())), tuple(getattr(prof, "tapers", ())))  # fmt: skip

    def taper(self, side: str, tag: str):
        """(distance, "end" | "start") a piece's point tapers over, or None (all the way)."""
        for sd, t, over, at in self.tapers:
            if sd == side and t == tag and over > 0:
                return float(over), at
        return None

    def half(self, side: str) -> float:
        return float(sum(w for _t, w, _s in getattr(self, side)))

    @property
    def flat(self) -> bool:
        """A plain flat base, the same both sides (graded as before 0.10.0)."""
        return self.left == self.right and all(abs(s) < 1e-12 for _t, _w, s in self.left)


def _merge(a: tuple, b: tuple, where: str) -> tuple[list, list]:
    """Two sides' points matched by name: (tags in order, [(width, slope) in a], [… in b]); a point
    missing from one is there with no width and no slope (it grows from flat)."""
    ta, tb = [t for t, _w, _s in a], [t for t, _w, _s in b]
    shared = [t for t in ta if t in tb]
    if shared != [t for t in tb if t in ta]:
        raise kinds.OperationError(
            f"The cross-sections {where} have their points in a different order ({', '.join(ta)} / "
            f"{', '.join(tb)}): they can't blend. Use two that list their points in the same order."
        )
    order, i, j = [], 0, 0
    while i < len(ta) or j < len(tb):  # each one's own points before the next shared one
        if i < len(ta) and ta[i] not in tb:
            order.append(ta[i])
            i += 1
        elif j < len(tb) and tb[j] not in ta:
            order.append(tb[j])
            j += 1
        else:
            order.append(ta[i])
            i, j = i + 1, j + 1
    da, db = {t: (w, s) for t, w, s in a}, {t: (w, s) for t, w, s in b}
    return order, [da.get(t, (0.0, 0.0)) for t in order], [db.get(t, (0.0, 0.0)) for t in order]


@dataclass
class _Span:
    d0: float
    d1: float
    sides: dict  # side: (tags, wa (m,), sa (m,), wb (m,), sb (m,))
    ends: dict = None  # side: (wb, sb) as the next cross-section has them (0.34: past the last station)
    # 0.39: side: {point index: (x0, x1, height only)}: that point blends from a to b over [x0, x1] along the
    # line, not over the whole span (a taper over a distance); height only: its width is held, its slope
    # blends (a retaining wall keeps its thickness as it tapers down)
    ramps: dict = None


class Sections:
    """An Alignment's cross-sections along it: [(distance, Section, label)] in order, the first at 0."""

    def __init__(self, length: float, entries: list):
        self.length = float(length)
        self.entries = sorted(entries, key=lambda e: e[0])
        self.spans = []
        for (d0, a, la), (d1, b, lb) in zip(self.entries[:-1], self.entries[1:]):
            where = f"at {la} and {lb}"
            sides, ends, ramps = {}, {}, {}
            for side in ("left", "right"):
                tags, pa, pb = _merge(getattr(a, side), getattr(b, side), where)
                wa, sa = np.array(pa, float).reshape(-1, 2).T
                wb, sb = np.array(pb, float).reshape(-1, 2).T
                ina = {t for t, _w, _s in getattr(a, side)}
                inb = {t for t, _w, _s in getattr(b, side)}
                ends[side] = (wb.copy(), sb.copy())
                ramp = {}
                for j, t in enumerate(tags):  # (0.34) a piece set to Stop: held to the next station, gone there;
                    if (side, t) in a.stops and t not in inb:  # one starting at b's station appears there
                        wb[j], sb[j] = wa[j], sa[j]
                    elif (side, t) in b.stops and t not in ina:
                        wa[j], sa[j] = 0.0, 0.0
                    elif (t in ina) != (t in inb):
                        # (0.39) a piece going (it is a's) or coming (it is b's) that tapers: over its own
                        # distance at one end of the span or the other, else all the way; a wall in height only
                        own = a if t in ina else b
                        over = own.taper(side, t)
                        wall = t.startswith(WALL_TAG)
                        x0, x1 = d0, d1
                        if over is not None:
                            dist = min(over[0], d1 - d0)
                            x0, x1 = (d0, d0 + dist) if over[1] == "start" else (d1 - dist, d1)
                        if over is not None or wall:
                            ramp[j] = (x0, x1, wall, t in ina)
                ramps[side] = ramp
                sides[side] = (tags, wa, sa, wb, sb)
            self.spans.append(_Span(d0, d1, sides, ends, ramps))

    @property
    def uniform(self) -> bool:
        """One flat cross-section all along (graded as before 0.10.0)."""
        return len(self.entries) == 1 and self.entries[0][1].flat

    def _points(self, d, side):
        """Per distance: the side's tags and (n, m) widths and slopes, blended by station."""
        d = np.atleast_1d(np.asarray(d, float))
        if not self.spans:
            sec = self.entries[0][1]
            pts = getattr(sec, side)
            w = np.tile([p[1] for p in pts], (len(d), 1))
            s = np.tile([p[2] for p in pts], (len(d), 1))
            return [w], [s], [np.ones(len(d), bool)]
        ws, ss, masks = [], [], []
        for k, sp in enumerate(self.spans):
            lo = -np.inf if k == 0 else sp.d0
            hi = np.inf if k == len(self.spans) - 1 else sp.d1
            m = (d >= lo) & (d < hi) if k < len(self.spans) - 1 else (d >= lo)
            t = np.clip((d[m] - sp.d0) / max(sp.d1 - sp.d0, 1e-9), 0.0, 1.0)[:, None]
            _tags, wa, sa, wb, sb = sp.sides[side]
            w = wa[None, :] * (1 - t) + wb[None, :] * t
            s = sa[None, :] * (1 - t) + sb[None, :] * t
            for j, (x0, x1, wall, going) in ((sp.ramps or {}).get(side) or {}).items():
                tj = np.clip((d[m] - x0) / max(x1 - x0, 1e-9), 0.0, 1.0)
                s[:, j] = sa[j] * (1 - tj) + sb[j] * tj
                if wall:  # its thickness held while there is any of it: only its height tapers
                    there = (tj < 1.0) if going else (tj > 0.0)
                    w[:, j] = np.where(there, wa[j] if going else wb[j], 0.0)
                else:
                    w[:, j] = wa[j] * (1 - tj) + wb[j] * tj
            if k == len(self.spans) - 1 and sp.ends:  # past the last station: its own cross-section
                past = d[m] >= sp.d1
                if past.any():
                    w[past], s[past] = sp.ends[side][0], sp.ends[side][1]
            ws.append(w)
            ss.append(s)
            masks.append(m)
        return ws, ss, masks

    def half_widths(self, d) -> tuple[np.ndarray, np.ndarray]:
        """The base's half widths (left, right) at distances along the line."""
        d = np.atleast_1d(np.asarray(d, float))
        out = []
        for side in ("left", "right"):
            h = np.zeros(len(d))
            for w, _s, m in zip(*self._points(d, side)):
                h[m] = w.sum(axis=1)
            out.append(h)
        return out[0], out[1]

    # (0.34) a retaining wall in "cut and fill" steps up where the ground beyond it is higher, down where it is
    # lower: signer(side, d, offset beyond the wall, height at its foot above the line's) -> +1 or -1 each,
    # set by grading.Design (it knows the ground); without one such a wall steps up
    signer = None

    def _tags(self, side) -> list:
        return [sp.sides[side][0] for sp in self.spans] or [[t for t, _w, _s in getattr(self.entries[0][1], side)]]

    def _both(self, side) -> set:
        return {t for e in self.entries for (sd, t, where, _i) in e[1].walls if sd == side and where == "both"}

    def cross(self, d, o) -> np.ndarray:
        """The base's height above the line's at distance d along it and o across (left +)."""
        d, o = np.atleast_1d(np.asarray(d, float)), np.atleast_1d(np.asarray(o, float))
        z = np.zeros(len(d))
        for side, sel in (("left", o >= 0), ("right", o < 0)):
            if not sel.any():
                continue
            ws, ss, masks = self._points(d[sel], side)
            both = self._both(side)
            a = np.abs(o[sel])
            dd = d[sel]
            zz = np.zeros(sel.sum())
            for w, s, m, tags in zip(ws, ss, masks, self._tags(side)):
                before = np.zeros(m.sum())
                acc = np.zeros(m.sum())
                for j in range(w.shape[1]):
                    run = np.clip(a[m] - before, 0.0, w[:, j])
                    slope = s[:, j]
                    if tags[j] in both and self.signer is not None and run.any():
                        slope = np.abs(slope) * self.signer(side, dd[m], before + w[:, j], acc)
                    acc += run * slope / 100.0
                    before = before + w[:, j]
                zz[m] = acc
            z[sel] = zz
        return z

    def runs(self, d) -> tuple[np.ndarray, np.ndarray]:
        """The sides' cut and fill runs at distances along the line: each cross-section's own from
        its station on (they switch there, they don't blend)."""
        d = np.atleast_1d(np.asarray(d, float))
        starts = np.array([e[0] for e in self.entries])
        k = np.clip(np.searchsorted(starts, d, side="right") - 1, 0, len(starts) - 1)
        cut = np.array([e[1].cut_run for e in self.entries])[k]
        fill = np.array([e[1].fill_run for e in self.entries])[k]
        return cut, fill

    def tags(self) -> dict:
        """{side: [the inner points' names]} (the outermost, the base edge, is its own rail)."""
        out = {}
        for side in ("left", "right"):
            names = []
            for e in self.entries:
                for t, _w, _s in getattr(e[1], side)[:-1]:
                    if t not in names:
                        names.append(t)
            out[side] = names
        return out


def of(project, el, prof) -> Sections:
    """An Alignment's cross-sections: its own at the start, and each station's that sets one."""
    from . import profiles, stations

    lay = stations.layout(project, el)
    entries = [(0.0, Section.of(prof), "the start")]
    recs = stations.records(el)
    for s in lay.stations:
        name = (recs.get(s.key) or {}).get("section") or ""
        if not name or s.distance is None:
            continue
        p = profiles.get(project, name) or profiles.preset(name, project)
        if p is None:
            raise kinds.OperationError(f"Station {s.ident}: there is no cross-section called “{name}”")
        label = f"{s.ident} ({stations.text(project, s.station)})"
        if s.distance < 1e-6:
            entries[0] = (0.0, Section.of(p), label)
        else:
            entries.append((float(s.distance), Section.of(p), label))
    return Sections(lay.length, entries)


# ---------- along the line (grading.Design uses these)


def _frame(line_xy):
    """Distances along a polyline and each segment's unit direction."""
    seg = np.diff(line_xy, axis=0)
    ln = np.hypot(*seg.T)
    cum = np.concatenate([[0.0], np.cumsum(ln)])
    u = seg / np.maximum(ln, 1e-12)[:, None]
    return cum, u


def locate(line_xy, xy) -> tuple[np.ndarray, np.ndarray]:
    """Each point's distance along the line and its offset across it (left of the line +)."""
    line = shapely.LineString(line_xy)
    pts = shapely.points(np.asarray(xy, float))
    d = shapely.line_locate_point(line, pts)
    cum, u = _frame(line_xy)
    k = np.clip(np.searchsorted(cum, d, side="right") - 1, 0, len(u) - 1)
    # At a corner of the line a point outside it is nearest the corner itself. It belongs to the stretch on
    # its side of the corner's bisector, at its distance across that stretch carried on (0.41, Fen 261209:
    # "If no fillet is select anywhere the outside corners should be totally sharp"): the two stretches'
    # cross-sections meet in one sharp line out from the corner. (Until 0.41 the whole outside went to the
    # stretch after the corner.) Only a fillet rounds a corner, and then the line itself is round.
    xy = np.asarray(xy, float)
    at = np.flatnonzero((np.abs(d - cum[k]) < 1e-9) & (k > 0))
    if len(at):
        before = k[at] - 1
        r = xy[at] - line_xy[k[at]]
        behind = (r * (u[before] + u[k[at]])).sum(axis=1) < 0
        k = k.copy()
        k[at[behind]] = before[behind]
    foot = line_xy[k] + u[k] * (d - cum[k])[:, None]
    v = xy - foot
    o = u[k, 0] * v[:, 1] - u[k, 1] * v[:, 0]
    return d, o


MITRE_COS = float(np.cos(np.radians(150.0)))  # a corner turning more than 150 degrees is cut off flat outside


def region(line_xy, secs: Sections):
    """The base: each side at its half width along the line (tapered where the cross-sections
    change), squared off at the ends, sharp at bends (shapely Polygon)."""
    cum, u = _frame(line_xy)
    extra = [e[0] for e in secs.entries if 0 < e[0] < cum[-1]]
    d = np.unique(np.concatenate([cum, extra]))
    x, y = np.interp(d, cum, line_xy[:, 0]), np.interp(d, cum, line_xy[:, 1])
    p = np.column_stack([x, y])
    wl, wr = secs.half_widths(d)
    wl, wr = np.maximum(wl, 1e-3), np.maximum(wr, 1e-3)
    seg = np.diff(p, axis=0)
    ln = np.hypot(*seg.T)
    ok = ln > 1e-9
    n = np.column_stack([-seg[:, 1], seg[:, 0]]) / np.maximum(ln, 1e-12)[:, None]
    polys = []
    for i in np.nonzero(ok)[0]:
        a, b, ni = p[i], p[i + 1], n[i]
        polys.append(shapely.Polygon([a + ni * wl[i], b + ni * wl[i + 1], b - ni * wr[i + 1], a - ni * wr[i]]))
    idx = np.nonzero(ok)[0]
    for i0, i1 in zip(idx[:-1], idx[1:]):  # a bend, both sides: sharp (0.41; a bevel until then)
        c = p[i1]
        for w, n0, n1 in ((wl[i1], n[i0], n[i1]), (wr[i1], -n[i0], -n[i1])):
            dot = float(n0 @ n1)
            ring = [c, c + n0 * w, c + n1 * w]
            if dot > MITRE_COS:  # (a hairpin with no fillet: cut off flat, not a spike many widths long)
                ring.insert(2, c + (n0 + n1) / (1.0 + dot) * w)
            tri = shapely.Polygon(ring)
            if tri.area > 0:
                polys.append(tri if tri.is_valid else tri.buffer(0))
    # pieces meeting along a nearly straight line can leave hairline gaps (0.10.0: the outline fell
    # apart there and only its largest piece was kept): closed by growing and shrinking a hair
    eps = 1e-4
    out = shapely.make_valid(
        shapely.union_all(polys).buffer(eps, join_style="mitre").buffer(-eps, join_style="mitre")
    )
    if out.geom_type != "Polygon":
        parts = [g for g in shapely.get_parts(out) if g.geom_type == "Polygon"]
        if len(parts) > 1:  # never silently: a Linear doubling back on itself, say
            from . import log

            log.note(
                f"An Alignment's base is in {len(parts)} pieces (it doubles back?): graded on its largest", "WARNING"
            )
        out = max(parts, key=lambda g: g.area) if parts else out
    return shapely.Polygon(out.exterior) if out.geom_type == "Polygon" else out


TURN_DEG = 3.0  # a bend of the line as drawn that is a corner (less: one smooth run)


def lines(line_xy, z_of, secs: Sections, spacing: float) -> dict:
    """The inner points' lines along the Alignment ({tag: (n, 3)} for each side): breaklines of the
    Sharp mesh, and rails in the preview (a crown's edges, a swale's bottom).

    Each is the true offset of the Alignment (0.41, Fen 261208/261209: "at a sharp corner ... overlap and
    create bad geometry ... any aspect of the cross section"): set out square to each stretch, and at a
    corner **one corner point where the two stretches carried on meet**, outside it (the two square ends
    were joined by a chord, 27 ft long at a tight corner; sharp, as Fen asked: only a fillet rounds) and
    inside it (what lay in the fold was left out since 0.36 and the line cut the corner). A corner point too
    far inside a tight bend is left out with the fold. So no line crosses itself or another."""
    line_xy = np.asarray(line_xy, float)
    cum, u = _frame(line_xy)
    centre = shapely.LineString(line_xy[:, :2])
    base_d = np.unique(np.concatenate([np.arange(0.0, cum[-1], max(spacing, 0.1)), [cum[-1]],
                                       [e[0] for e in secs.entries]]))  # fmt: skip
    # the stations, run by run: a corner of the line twice, once square to each of its stretches
    cross = u[:-1, 0] * u[1:, 1] - u[:-1, 1] * u[1:, 0]
    turn = np.degrees(np.arctan2(cross, (u[:-1] * u[1:]).sum(axis=1)))
    corners = [int(v) + 1 for v in np.flatnonzero(np.abs(turn) >= TURN_DEG)]  # the vertices that are corners
    cuts = [0, *corners, len(cum) - 1]
    d_parts, k_parts = [], []
    for a, b in zip(cuts[:-1], cuts[1:]):  # a run of the line with no corner in it
        dd = np.concatenate([[cum[a]], base_d[(base_d > cum[a] + 1e-9) & (base_d < cum[b] - 1e-9)], [cum[b]]])
        d_parts.append(dd)
        k_parts.append(np.clip(np.searchsorted(cum, dd, side="right") - 1, a, b - 1))
    d, k = np.concatenate(d_parts), np.concatenate(k_parts)
    run = np.concatenate([np.full(len(x), i) for i, x in enumerate(d_parts)])
    p = np.column_stack([np.interp(d, cum, line_xy[:, 0]), np.interp(d, cum, line_xy[:, 1])])
    n = np.column_stack([-u[k, 1], u[k, 0]])
    out = {}
    for side, sign in (("left", 1.0), ("right", -1.0)):
        ws, _ss, masks = secs._points(d, side)
        tags_by_span = [sp.sides[side][0] for sp in secs.spans] or [
            [t for t, _w, _s in getattr(secs.entries[0][1], side)]
        ]
        for name in secs.tags()[side]:
            off = np.full(len(d), np.nan)
            for w, m, tags in zip(ws, masks, tags_by_span):
                if name in tags:
                    j = tags.index(name)
                    off[m] = w[:, : j + 1].sum(axis=1)
            ok = np.isfinite(off) & (off > 1e-6)
            if ok.sum() < 2:
                continue
            q = _offset_line(p[ok], n[ok], off[ok], run[ok], sign, centre)
            if len(q) < 2:
                continue
            out[f"{name} ({side})"] = np.column_stack([q, z_of(q)])
    return out


def _offset_line(p, n, off, run, sign, centre) -> np.ndarray:
    """One line of the cross-section: p + sign * n * off, made a true offset at the corners (see `lines`)."""
    q = p + sign * n * off[:, None]
    pts, offs = [], []
    starts = np.flatnonzero(np.diff(run) != 0) + 1
    for a, b in zip([0, *starts], [*starts, len(q)]):
        i = a - 1  # the last point of the run before: the same corner, square to the other stretch
        first = a
        if a and np.hypot(*(p[a] - p[i])) < 1e-6:
            cross = n[i, 0] * n[a, 1] - n[i, 1] * n[a, 0]
            dot = float(n[i] @ n[a])
            r = 0.5 * (off[i] + off[a])
            outside = sign * cross < 0
            if dot > (MITRE_COS if outside else -0.999):
                # one corner point, where the two stretches carried on meet: outside the corner (sharp: Fen
                # 261209; a hairpin with no fillet is cut off flat instead) and inside it (where the two
                # square ends fold over each other)
                if len(pts[-1]) and np.hypot(*(pts[-1][-1] - q[i])) < 1e-9:  # (the run before's square end)
                    pts[-1], offs[-1] = pts[-1][:-1], offs[-1][:-1]
                pts.append((p[i] + sign * (n[i] + n[a]) / (1.0 + dot) * r)[None, :])
                offs.append(np.array([r]))
                first = a + 1
        pts.append(q[first:b])
        offs.append(off[first:b])
    pts, offs = np.vstack(pts), np.concatenate(offs)
    # inside a bend tighter than the point's own offset the line doubles back over itself (Fen 261207:
    # "overlapping rails"): what lies nearer the Linear than its offset is in such a fold, and is left out ...
    near = shapely.distance(centre, shapely.points(pts))
    flat = near >= offs * (1.0 - 1e-6) - 1e-6  # (every point is set out at exactly its offset, corners too)
    keep = np.flatnonzero(flat)
    if len(keep) < 2:
        return pts[:0]
    res = [pts[keep[0]]]
    for a, b in zip(keep[:-1], keep[1:]):
        if b - a > 1 and a >= 1 and b + 1 < len(pts) and flat[a - 1] and flat[b + 1]:
            # ... and the two stretches are carried on to the one point where they meet (0.41)
            # (never further off than the fold that was left out is long: two nearly parallel stretches
            # would meet far away)
            m = _meet(pts[a - 1], pts[a], pts[b], pts[b + 1])
            left_out = float(np.hypot(*np.diff(pts[a : b + 1], axis=0).T).sum())
            if m is not None and max(np.hypot(*(m - pts[a])), np.hypot(*(m - pts[b]))) <= left_out + 1e-6:
                res.append(m)
        res.append(pts[b])
    res = np.asarray(res)
    same = np.concatenate([[False], np.hypot(*np.diff(res, axis=0).T) < 1e-9])
    return res[~same]


def _meet(a0, a1, b0, b1):
    """Where the line a0->a1 carried on forward meets the line b0->b1 carried on backward, or None."""
    da, db = a1 - a0, b1 - b0
    den = da[0] * db[1] - da[1] * db[0]
    if abs(den) < 1e-12:
        return None
    t = ((b0[0] - a1[0]) * db[1] - (b0[1] - a1[1]) * db[0]) / den  # along a, from a1
    s_ = ((b0[0] - a1[0]) * da[1] - (b0[1] - a1[1]) * da[0]) / den  # along b, from b0
    if t < -1e-9 or s_ > 1e-9:
        return None
    return a1 + t * da
