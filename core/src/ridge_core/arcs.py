"""Arcs kept as arcs (0.84.0, #48; Fen 261217: "In QGIS if I make an arc line, and then it goes into ridge, its arc
becomes a series of hundreds of vertexes. I would like to preserve the arc editability ... a system that allows arc in
QGIS and then Bezier in Blender, but saves it such that it doesnt become hundreds of vertices").

An arc is kept as what a Bezier line already is in Ridge (0.48: its drawn points and each one's handles,
`grading.handles_of`): the arc's ends are points, and their handles make the cubic that follows the circle, an arc of
more than 90 degrees split at its middle (or in thirds) so each piece is within 0.03 % of the radius. So the grading,
Blender's curves and Blender's editing need nothing new; QGIS shows a stretch whose handles follow a circle as an arc
(a CircularString), editable as one, and reads an arc drawn there back into handles.

    parts       a line as QGIS has it: [("line", (n, 3) points) | ("arc", (2k+1, 3) a CircularString: start, a point
                on it, end, and for each further arc a point on it and its end)]
    coords      the drawn points (n, 3)
    handles     each point's (left, right) offsets from it, or None (as `grading.handles_of`)
"""

from __future__ import annotations

import math

import numpy as np

MAX_PIECE = math.pi / 2  # an arc longer than this is split (a cubic follows a quarter circle within 0.027 %)
ARC_TOL = 1e-3  # how near the circle a cubic must stay, as a part of its radius, to be shown as an arc


def _circle(a, m, b):
    """(centre (2,), radius) of the circle through three points in plan, or None (in a line)."""
    ax, ay = a[:2]
    bx, by = m[:2]
    cx, cy = b[:2]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    c = np.array([ux, uy])
    return c, float(np.hypot(*(np.asarray(a[:2], float) - c)))


def _sweep(c, a, m, b) -> tuple:
    """(start angle, signed sweep) of the arc from a through m to b round c."""
    t0 = math.atan2(a[1] - c[1], a[0] - c[0])
    tm = math.atan2(m[1] - c[1], m[0] - c[0])
    t1 = math.atan2(b[1] - c[1], b[0] - c[0])
    ccw = (t1 - t0) % (2 * math.pi)
    mid = (tm - t0) % (2 * math.pi)
    return (t0, ccw) if mid <= ccw else (t0, ccw - 2 * math.pi)


def arc_pieces(a, m, b) -> list:
    """An arc from a through m to b as Bezier pieces: [(p0, right handle offset, left handle offset, p1), ...]; its
    heights straight along it from start to end (NaN where either end has none). A straight "arc" (three points in
    a line): one straight piece."""
    a, m, b = (np.asarray(v, float) for v in (a, m, b))
    a = a if len(a) == 3 else np.r_[a, 0.0]
    b = b if len(b) == 3 else np.r_[b, 0.0]
    circ = _circle(a, m, b)
    if circ is None:
        return [(a, np.zeros(3), np.zeros(3), b)]
    c, r = circ
    t0, sweep = _sweep(c, a, m, b)
    n = max(1, int(math.ceil(abs(sweep) / MAX_PIECE - 1e-9)))
    out = []
    for k in range(n):
        s0, s1 = t0 + sweep * k / n, t0 + sweep * (k + 1) / n
        z0, z1 = a[2] + (b[2] - a[2]) * k / n, a[2] + (b[2] - a[2]) * (k + 1) / n  # (NaN when an end has none)
        p0 = np.array([c[0] + r * math.cos(s0), c[1] + r * math.sin(s0), z0])
        p1 = np.array([c[0] + r * math.cos(s1), c[1] + r * math.sin(s1), z1])
        if k == 0:
            p0 = a.copy()
        if k == n - 1:
            p1 = b.copy()
        kk = 4.0 / 3.0 * math.tan((s1 - s0) / 4.0) * r
        t_start = np.array([-math.sin(s0), math.cos(s0), 0.0]) * kk
        t_end = np.array([-math.sin(s1), math.cos(s1), 0.0]) * kk
        out.append((p0, t_start, -t_end, p1))
    return out


def from_parts(parts, closed: bool = False) -> tuple:
    """A line drawn of straight pieces and arcs -> (coords (n, 3), handles): every straight piece's points, each arc
    as Bezier pieces (their ends points of the line, their handles the arc's)."""
    pts, hs = [], []

    def add(p, left=None, right=None):
        p = np.asarray(p, float)
        p = p if len(p) == 3 else np.r_[p, 0.0]
        if pts and np.allclose(pts[-1][:2], p[:2], atol=1e-6):
            if left is not None:
                hs[-1] = (left, hs[-1][1] if hs[-1] is not None else np.zeros(3))
            if right is not None:
                hs[-1] = (hs[-1][0] if hs[-1] is not None else np.zeros(3), right)
            return
        pts.append(p)
        hs.append(
            None
            if left is None and right is None
            else (left if left is not None else np.zeros(3), right if right is not None else np.zeros(3))
        )

    for kind, geom in parts:
        g = np.asarray(geom, float)
        if kind == "arc":
            pieces = [pc for i in range(0, len(g) - 2, 2) for pc in arc_pieces(g[i], g[i + 1], g[i + 2])]
            for p0, hr, hl, p1 in pieces:
                add(p0, right=hr)
                add(p1, left=hl)
        else:
            for p in g:
                add(p)
    coords = np.array(pts, float).reshape(-1, 3)
    if closed and len(coords) > 2 and np.allclose(coords[0][:2], coords[-1][:2], atol=1e-6):
        last = hs.pop()
        coords = coords[:-1]
        if last is not None:  # (the closing point's left handle is the first point's)
            first = hs[0] if hs[0] is not None else (np.zeros(3), np.zeros(3))
            hs[0] = (last[0], first[1])
    return coords, tuple(hs)


def _cubic(a, hr, hl, b, t):
    c0, c1, c2, c3 = a, a + hr, b + hl, b
    t = np.asarray(t, float)[:, None]
    return (1 - t) ** 3 * c0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t**2 * c2 + t**3 * c3


def stretch_arc(a, hr, hl, b):
    """The point halfway along the arc a cubic stretch follows (to draw it as one), or None when it is straight or
    no arc (a Bezier shaped otherwise: drawn as points)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    hr = np.zeros(3) if hr is None else np.asarray(hr, float)
    hl = np.zeros(3) if hl is None else np.asarray(hl, float)
    if not hr[:2].any() and not hl[:2].any():
        return None
    q = _cubic(a, hr, hl, b, np.linspace(0, 1, 9))
    circ = _circle(a, q[4], b)
    if circ is None:
        return None
    c, r = circ
    off = np.abs(np.hypot(q[:, 0] - c[0], q[:, 1] - c[1]) - r)
    if off.max() > ARC_TOL * r:
        return None
    m = q[4].copy()
    m[2] = (a[2] + b[2]) / 2.0
    return m


FIT_MOST = 4  # a Bezier stretch is drawn in QGIS as at most 2 ** FIT_MOST arcs
FIT_INCH = 1.0  # how near to a Bezier stretch its arcs stay, in inches


def fit_for(project) -> float:
    """How near a Bezier stretch's arcs stay to it in QGIS, in the project's units (FIT_INCH)."""
    return FIT_INCH * 0.0254 / project.length_unit.metres


def fit_arcs(a, hr, hl, b, tol: float, depth: int = 0) -> list:
    """A Bezier stretch that follows no circle as a few arcs that stay within tol of it in plan (0.105.31, Fen
    261223: "how would this be handled in QGIS, as I know QGIS doesnt have bezier? Can it be made into arcs which
    QGIS does handle?"): [(start, a point on it, end)], each a piece of the stretch cut in half until an arc through
    its ends and its middle is near enough (or FIT_MOST times). Heights straight along each arc."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    hr, hl = np.asarray(hr, float), np.asarray(hl, float)
    q = _cubic(a, hr, hl, b, np.linspace(0, 1, 17))
    m = q[8].copy()
    m[2] = (a[2] + b[2]) / 2.0
    circ = _circle(a, m, b)
    if circ is None:  # (its ends and middle in a line)
        chord = b[:2] - a[:2]
        n = float(np.hypot(*chord)) or 1.0
        off = np.abs((q[:, 0] - a[0]) * chord[1] - (q[:, 1] - a[1]) * chord[0]) / n
    else:
        off = np.abs(np.hypot(q[:, 0] - circ[0][0], q[:, 1] - circ[0][1]) - circ[1])
    if off.max() <= tol or depth >= FIT_MOST:
        return [(a, m, b)]
    # the stretch cut in half (de Casteljau), each half fitted
    c0, c1, c2, c3 = a, a + hr, b + hl, b
    d0, d1, d2 = (c0 + c1) / 2, (c1 + c2) / 2, (c2 + c3) / 2
    e0, e1 = (d0 + d1) / 2, (d1 + d2) / 2
    mid = (e0 + e1) / 2
    return (fit_arcs(c0, d0 - c0, e0 - mid, mid, tol, depth + 1)
            + fit_arcs(mid, e1 - mid, d2 - c3, c3, tol, depth + 1))  # fmt: skip


def _fitted(a, hr, hl, b, tol: float):
    """A Bezier stretch's arcs as one part's points: start, a point on the first, its end, and so on."""
    arcs_ = fit_arcs(a, hr, hl, b, tol)
    return np.vstack([arcs_[0][0], *[row for _s, m, e in arcs_ for row in (m, e)]])


def to_parts(coords, handles, closed: bool = False, fit: float | None = None) -> list:
    """A line's points and handles as QGIS draws it: straight runs, and arcs where a stretch's handles follow a circle
    (two arcs in a row joined into one where they share a circle). Any other curved stretch (a Bezier from Blender):
    with `fit` (a length: how near, 0.105.31) as a few arcs that stay that near to it (`fit_arcs`), so QGIS shows the
    curve the ground is graded along; without, straight between its points, as QGIS showed it until then. Never
    traced as hundreds of points. Its handles are kept through an edit in QGIS that leaves it alone (`put_back`,
    `carry`)."""
    p = np.asarray(coords, float)
    if p.shape[1] == 2:
        p = np.column_stack([p, np.zeros(len(p))])
    n = len(p)
    hs = list(handles or ()) + [None] * (n - len(handles or ()))
    pairs = [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed and n > 2 else [])
    parts = []
    for i, j in pairs:
        a, b = p[i], p[j]
        hr = np.asarray(hs[i][1], float)[:3] if hs[i] is not None else np.zeros(3)
        hl = np.asarray(hs[j][0], float)[:3] if hs[j] is not None else np.zeros(3)
        if not hr[:2].any() and not hl[:2].any():
            if parts and parts[-1][0] == "line":
                parts[-1] = ("line", np.vstack([parts[-1][1], b[None]]))
            else:
                parts.append(("line", np.vstack([a, b])))
            continue
        m = stretch_arc(a, hr, hl, b)
        if m is not None:
            if parts and parts[-1][0] == "arc":  # (one arc split in pieces: one arc again where they share a circle)
                g = parts[-1][1]
                c0, c1 = _circle(g[-3], g[-2], g[-1]), _circle(a, m, b)
                if c0 and c1 and np.allclose(c0[0], c1[0], atol=1e-4 * c0[1]) and abs(c0[1] - c1[1]) < 1e-4 * c0[1]:
                    if len(g) == 3 and np.hypot(*(b[:2] - g[0][:2])) > 1e-6 * c0[1]:
                        parts[-1] = ("arc", np.vstack([g[0], g[2], b]))  # (start, a point on it, end)
                    else:  # (a whole circle: a CircularString of two arcs or more)
                        parts[-1] = ("arc", np.vstack([g, m, b]))
                    continue
            parts.append(("arc", np.vstack([a, m, b])))
            continue
        if fit:  # (0.105.31) a Bezier shaped otherwise: a few arcs near it
            parts.append(("arc", _fitted(a, hr, hl, b, float(fit))))
            continue
        if parts and parts[-1][0] == "line":  # (a Bezier shaped otherwise: straight between its points, as before
            parts[-1] = ("line", np.vstack([parts[-1][1], b[None]]))  # 0.84; its handles kept: `carry`)
        else:
            parts.append(("line", np.vstack([a, b])))
    return parts


def put_back(old_coords, old_handles, coords, handles, closed: bool = False, fit: float | None = None) -> tuple:
    """A line as read from QGIS after an edit there, with every Bezier stretch the edit left alone put back as it
    was (0.105.31): (coords, handles, kept), kept the indices of `coords` that stay. QGIS drew such a stretch as a
    few arcs (`to_parts` with `fit`) and hands them back as their ends and the circles' handles; where those are
    still the arcs it was given, the ends between the stretch's own two points are taken out again and its two
    handles are the Bezier's own. A stretch whose arcs were moved is what QGIS says it is now: its arcs."""
    new = np.asarray(coords, float)
    hs = list(handles or ()) + [None] * (len(new) - len(handles or ()))
    keep = np.ones(len(new), bool)
    if not fit or not len(new):
        return new, tuple(hs), np.arange(len(new))
    old = np.asarray(old_coords, float)
    if old.shape[1] == 2:
        old = np.column_stack([old, np.zeros(len(old))])
    ho = list(old_handles or ()) + [None] * (len(old) - len(old_handles or ()))
    n, k = len(old), len(new)
    near = max(float(fit), 1e-6) * 0.02

    def at(i):
        return i % k if closed else i

    def same(p, q):
        return bool(np.hypot(p[0] - q[0], p[1] - q[1]) <= near)

    for i, j in [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed and n > 2 else []):
        hr = np.asarray(ho[i][1], float)[:3] if ho[i] is not None else np.zeros(3)
        hl = np.asarray(ho[j][0], float)[:3] if ho[j] is not None else np.zeros(3)
        if (not hr[:2].any() and not hl[:2].any()) or stretch_arc(old[i], hr, hl, old[j]) is not None:
            continue  # (straight, or an arc QGIS shows as itself)
        want, want_h = from_parts([("arc", _fitted(old[i], hr, hl, old[j], float(fit)))])
        for start in range(k):
            idx = [at(start + m) for m in range(len(want))]
            if (not closed and idx[-1] >= k) or len(set(idx)) != len(idx) or not keep[idx].all():
                continue
            if not all(same(new[x], w) for x, w in zip(idx, want)):
                continue
            # its arcs are the ones it was given: the handles between its ends are the circles', unmoved
            inner_ok = True
            for x, w in zip(idx[1:-1], want_h[1:-1]):
                got = hs[x]
                if got is None or w is None:
                    inner_ok = False
                    break
                for side in (0, 1):
                    if np.hypot(*(np.asarray(got[side], float)[:2] - np.asarray(w[side], float)[:2])) > near * 5:
                        inner_ok = False
            first, last = hs[idx[0]], hs[idx[-1]]
            if not inner_ok or first is None or last is None:
                continue
            if (
                np.hypot(*(np.asarray(first[1], float)[:2] - np.asarray(want_h[0][1], float)[:2])) > near * 5
                or np.hypot(*(np.asarray(last[0], float)[:2] - np.asarray(want_h[-1][0], float)[:2])) > near * 5
            ):
                continue  # fmt: skip
            keep[idx[1:-1]] = False
            hs[idx[0]] = (tuple(np.asarray(first[0], float)[:3]), tuple(hr))
            hs[idx[-1]] = (tuple(hl), tuple(np.asarray(last[1], float)[:3]))
            break
    kept = np.flatnonzero(keep)
    return new[kept], tuple(hs[x] for x in kept), kept


def _is_arc_side(coords, handles, i, side, closed) -> bool:
    """Whether point i's handle on this side (0 left, 1 right) is part of a stretch shown as an arc."""
    n = len(coords)
    j = i - 1 if side == 0 else i + 1
    if closed:
        j %= n
    if j < 0 or j >= n:
        return False
    a, b = (j, i) if side == 0 else (i, j)
    ha, hb = handles[a], handles[b]
    hr = np.zeros(3) if ha is None else np.asarray(ha[1], float)[:3]
    hl = np.zeros(3) if hb is None else np.asarray(hb[0], float)[:3]
    return stretch_arc(coords[a], hr, hl, coords[b]) is not None


def carry(old_coords, old_handles, coords, handles, closed: bool = False) -> tuple:
    """A line's handles after an edit in QGIS: what QGIS drew (arcs as their handles, `from_parts`), and where a point
    was not moved (within a hundredth) the handles it had on a side that QGIS showed straight (a Bezier from Blender
    kept through an edit that didn't touch it). A side QGIS showed as an arc is what QGIS says it is now."""
    old = np.asarray(old_coords, float)
    hs_old = list(old_handles or ()) + [None] * (len(old) - len(old_handles or ()))
    out = list(handles or ()) + [None] * (len(coords) - len(handles or ()))
    if not any(h is not None for h in hs_old) or not len(old):
        return tuple(out)
    for k, q in enumerate(np.asarray(coords, float)):
        d = np.hypot(old[:, 0] - q[0], old[:, 1] - q[1])
        i = int(np.argmin(d))
        if d[i] >= 0.01 or hs_old[i] is None:
            continue
        sides = [np.zeros(3), np.zeros(3)] if out[k] is None else [np.asarray(v, float)[:3] for v in out[k]]
        for side in (0, 1):
            was = np.asarray(hs_old[i][side], float)[:3]
            if not sides[side][:2].any() and was[:2].any() and not _is_arc_side(old, hs_old, i, side, closed):
                sides[side] = was
        out[k] = None if not (sides[0].any() or sides[1].any()) else (tuple(sides[0]), tuple(sides[1]))
    return tuple(out)


# ---------- as QGIS writes and reads them (WKT) ----------


def _num(v) -> str:
    return repr(float(v)) if np.isfinite(v) else "0"


def _pts(a, z: bool) -> str:
    return ", ".join(" ".join(_num(v) for v in (p[:3] if z else p[:2])) for p in np.asarray(a, float))


def to_wkt(parts, closed: bool = False, z: bool = True) -> str:
    """Parts (as `to_parts`) as a CompoundCurve, or for a closed line (an Area) a CurvePolygon of one."""
    zz = " Z" if z else ""
    if closed and parts:  # (the ring ends where it starts)
        last = parts[-1]
        first = np.asarray(parts[0][1], float)[0]
        if not np.allclose(np.asarray(last[1], float)[-1][:2], first[:2]):
            if last[0] == "line":
                parts = parts[:-1] + [("line", np.vstack([last[1], first[None]]))]
            else:
                parts = parts + [("line", np.vstack([np.asarray(last[1], float)[-1], first]))]
    body = ", ".join(f"({_pts(g, z)})" if k == "line" else f"CIRCULARSTRING{zz} ({_pts(g, z)})" for k, g in parts)
    curve = f"COMPOUNDCURVE{zz} ({body})"
    return f"CURVEPOLYGON{zz} ({curve})" if closed else curve


def _split_top(text: str) -> list:
    """The comma-separated items of a WKT list at its top level."""
    out, depth, cur = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur).strip())
    return out


def _inside(text: str) -> tuple:
    """(the WKT word(s) before the first bracket, what is inside its brackets)."""
    i = text.index("(")
    return text[:i].strip().upper(), text[i + 1 : text.rindex(")")]


def _coords(text: str) -> np.ndarray:
    rows = [[float(v) for v in item.split()] for item in _split_top(text)]
    a = np.array([r[:3] + [np.nan] * (3 - len(r[:3])) for r in rows], float)
    return a


_KINDS = ("LINESTRING", "CIRCULARSTRING", "COMPOUNDCURVE", "POLYGON", "CURVEPOLYGON", "MULTILINESTRING",
          "MULTICURVE", "MULTIPOLYGON", "MULTISURFACE")  # fmt: skip


def parts_of_wkt(wkt: str) -> tuple:
    """(parts, closed) of a line or outline as QGIS gives it: LineString, CircularString, CompoundCurve, Polygon or
    CurvePolygon (its outer ring), or the first of a Multi one. Heights missing: NaN. None when it has no line."""
    text = wkt.strip()
    if not text or text.upper().endswith("EMPTY"):
        return None
    word, body = _inside(text)
    kind = word.replace(" ", "")  # ("CompoundCurveZ" as QGIS writes it, "COMPOUNDCURVE Z" as others do)
    for dims in ("ZM", "Z", "M"):
        if kind.endswith(dims) and kind[: -len(dims)] in _KINDS:
            kind = kind[: -len(dims)]
            break
    if kind.startswith("MULTI"):
        first = _split_top(body)[0]
        if first.startswith("("):  # (MultiLineString / MultiPolygon: plain lists)
            first = ("POLYGON " if kind in ("MULTIPOLYGON", "MULTISURFACE") else "LINESTRING ") + first
        return parts_of_wkt(first)
    if kind in ("POLYGON", "CURVEPOLYGON"):
        ring = _split_top(body)[0]
        if ring.startswith("("):
            ring = "LINESTRING " + ring
        got = parts_of_wkt(ring)
        return None if got is None else (got[0], True)
    if kind == "LINESTRING":
        return [("line", _coords(body))], False
    if kind == "CIRCULARSTRING":
        a = _coords(body)
        return ([("arc", a[: 1 + 2 * ((len(a) - 1) // 2)])] if len(a) >= 3 else []), False
    if kind == "COMPOUNDCURVE":
        parts = []
        for item in _split_top(body):
            sub = parts_of_wkt(item if not item.startswith("(") else "LINESTRING " + item)
            if sub:
                parts.extend(sub[0])
        return parts, False
    raise ValueError(f"not a line: {kind}")
