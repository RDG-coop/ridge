"""Many lines in one object, like a shapefile (RDG request 0.8.6: in Blender, all the Areas are
one curve object and all the Alignments another, each Area or Alignment one spline in it).

A Blender spline can't carry an id, so after an edit Ridge works out which spline is which by
comparing the splines with the lines it put there. Blender keeps the splines' order (new ones
are added at the end, deleted ones leave a gap), so the lines are lined up in order (as ``diff``
lines up text) and a spline is the same Area or Alignment as the one it lines up with when it is
the same shape or close to it. A spline left over is new; a line left over was deleted. An exact
copy of a line (Duplicate) is the line once and new after that. When as many lines are changed as there were
(nothing added, nothing deleted), each is the line it was, however far it was moved (0.105.31).
"""

from __future__ import annotations

import numpy as np

GAP = 1.0  # the cost of a spline or a line left unmatched
CLOSE = 1.5  # a reshaped spline is matched to a line when they are at most this far apart (in sizes)


def _key(points) -> tuple:
    return tuple(np.round(np.asarray(points, float), 4).ravel())


def _size(points) -> float:
    p = np.asarray(points, float)[:, :2]
    return float(np.linalg.norm(p.max(axis=0) - p.min(axis=0))) if len(p) else 0.0


def _apart(a, b) -> float:
    """How far apart two lines are, in their sizes: 0 for the same place, 1 for a size apart."""
    pa, pb = np.asarray(a, float)[:, :2], np.asarray(b, float)[:, :2]
    scale = max(_size(pa), _size(pb), 1e-6)
    return float(np.linalg.norm(pa.mean(axis=0) - pb.mean(axis=0))) / scale


def match(old: list, new: list) -> list:
    """old: [(id, points)] as Ridge drew them, in order; new: [points] as they are now, in order.
    Returns, for each new line, the id it is (None: a new line)."""
    out: list = [None] * len(new)
    used: set = set()
    exact: dict = {}
    for gid, pts in old:
        exact.setdefault(_key(pts), []).append(gid)
    for j, pts in enumerate(new):  # unchanged lines first (a copy matches only once)
        for gid in exact.get(_key(pts), []):
            if gid not in used:
                out[j] = gid
                used.add(gid)
                break
    rest_old = [(g, p) for g, p in old if g not in used]
    rest_new = [j for j in range(len(new)) if out[j] is None]
    n, m = len(rest_old), len(rest_new)
    if not n or not m:
        return out
    if n == m:
        # 0.105.31 (Fen 261223: "the hardscape for the area paving got disconnected from the terrain operation"; his
        # log shows the Area run after the Alignment where it had run before it: a new operation). As many lines
        # changed as there were: none was added and none deleted, so each is the line it was, however far it was
        # moved or reshaped (Blender keeps the splines' order). Until now one moved further than CLOSE was taken
        # for a new line and its old one for deleted: a new id, and whatever followed the old one lost it
        for (gid, _p), j in zip(rest_old, rest_new):
            out[j] = gid
        return out
    # line up the rest in order (edit distance; a match costs how far apart the two are)
    cost = np.zeros((n + 1, m + 1))
    cost[:, 0] = np.arange(n + 1) * GAP
    cost[0, :] = np.arange(m + 1) * GAP
    far = np.array([[_apart(rest_old[i][1], new[rest_new[j]]) for j in range(m)] for i in range(n)])
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            pair = cost[i - 1, j - 1] + (far[i - 1, j - 1] if far[i - 1, j - 1] <= CLOSE else np.inf)
            cost[i, j] = min(pair, cost[i - 1, j] + GAP, cost[i, j - 1] + GAP)
    i, j = n, m
    while i > 0 and j > 0:
        if far[i - 1, j - 1] <= CLOSE and np.isclose(cost[i, j], cost[i - 1, j - 1] + far[i - 1, j - 1]):
            out[rest_new[j - 1]] = rest_old[i - 1][0]
            i, j = i - 1, j - 1
        elif np.isclose(cost[i, j], cost[i - 1, j] + GAP):
            i -= 1
        else:
            j -= 1
    return out
