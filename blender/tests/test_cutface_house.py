"""A made-up gable house for the cut's tests (no test of its own)."""

import numpy as np


def gable_house(roof_thick=0.5, wall=1.0):
    """A gable house 20 x 30 ft: its ridge along y at x = 10, eaves at 10 ft, ridge at 18; the roof (two slabs that
    meet at the ridge) overhangs 2 ft all round; the gable walls rise under it to its underside. (points,
    triangles, the roof's top at x)."""

    def box(x0, x1, y0, y1, bot, top):
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        v = [(x, y, bot(x)) for x, y in c] + [(x, y, top(x)) for x, y in c]
        t = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7),
             (2, 7, 6), (3, 0, 4), (3, 4, 7)]  # fmt: skip
        return np.array(v, float), np.array(t)

    def under(x):
        return 10 + 0.8 * (10 - abs(x - 10))

    def top(x):
        return under(x) + roof_thick

    parts = [box(xa, xb, -2, 32, under, top) for xa, xb in ((-2, 10), (10, 22))]
    for ya in (0.0, 30.0 - wall):
        parts += [box(xa, xb, ya, ya + wall, lambda x: 0.0, under) for xa, xb in ((0, 10), (10, 20))]
    for xa in (0.0, 20.0 - wall):
        parts.append(box(xa, xa + wall, 0, 30, lambda x: 0.0, lambda x, xa=xa: under(xa + wall / 2)))
    vs, ts, n = [], [], 0
    for v, t in parts:
        vs.append(v)
        ts.append(t + n)
        n += len(v)
    return np.vstack(vs), np.vstack(ts), top
