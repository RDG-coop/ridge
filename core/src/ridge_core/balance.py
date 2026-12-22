"""The pieces of Balance within box (ridge_core.balance_within) that aren't its solver: the box's
grid and ground (Basin), a try's result, its contours, and writing it as a TIN operation.

(0.19.2's Balance by elevation, renamed Supply from box in 0.19.3, dug in a box to make up for the
rest of a design. Fen 261202: "You can drop the supply from box, not what we need": its solver went
in 0.20.0; its saved settings, bal_*, are left alone in older files, unread.)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely

MAX_CELLS = 15_000  # the solver's grid: at most this many cells in the box (coarser than the DEM if need be)


class BalanceError(ValueError):
    """Balancing can't be done, in plain words."""


@dataclass
class BalanceResult:
    name: str
    contours: list = field(default_factory=list)  # [(true level, [LineString local])]
    footprint: object = None  # where the ground changes (local polygon)
    spots: np.ndarray = None  # (n, 3) local x, y and TRUE elevation
    rows: list = field(default_factory=list)  # [{low, before, after}] project units³
    notes: list = field(default_factory=list)
    misses: list = field(default_factory=list)  # [(band low, after)] bands still off by more than the tolerance
    z1: np.ndarray = None  # the new ground on the solver's grid (true elevations)
    enabled: bool = False  # written switched on (the first try, Fen 261202)
    outside: bool = False  # the analysis's area outside the box made up for too
    regraded: tuple = (-np.inf, np.inf)  # the elevations it may regrade (the base's side)
    step: float = 1.0  # the band


def _blur(a, sigma):
    """Gaussian blur of a 2D array with NaN outside (normalised, so the edges aren't pulled down)."""
    if sigma <= 0:
        return a
    ok = np.isfinite(a)
    v = np.where(ok, a, 0.0)
    w = ok.astype(float)
    ny, nx = a.shape
    r = int(np.ceil(3 * sigma))
    shape = (ny + 2 * r, nx + 2 * r)
    fy = np.fft.fftfreq(shape[0])[:, None]
    fx = np.fft.fftfreq(shape[1])[None, :]
    kernel = np.exp(-2 * (np.pi * sigma) ** 2 * (fx**2 + fy**2))  # a Gaussian, in frequencies

    def conv(x):
        pad = np.zeros(shape)
        pad[r : r + ny, r : r + nx] = x
        return np.real(np.fft.ifft2(np.fft.fft2(pad) * kernel))[r : r + ny, r : r + nx]

    with np.errstate(invalid="ignore", divide="ignore"):
        out = conv(v) / conv(w)
    return np.where(ok, out, np.nan)


MAX_CELLS = 15_000  # cells the new ground is worked out on (coarser than the DEM in a big box)


class Basin:
    """The grid inside the box and its existing ground."""

    def __init__(self, project, sid, box, cell, sampler=None, anchor=None):
        """sampler: heights at points (local), the state's finished grade by default; anchor: a
        point the cells' centers line up with (the DEM's points), else the box's corner."""
        from .sampling import GradeSampler

        self.project = project
        self.box = box
        self.cell = float(cell)
        x0, y0, x1, y1 = box.bounds
        if anchor is not None:  # (on the DEM's own points, as the analyses measure)
            ax, ay = anchor
            x0 = ax + np.ceil((x0 - ax) / cell) * cell - cell / 2
            y0 = ay + np.ceil((y0 - ay) / cell) * cell - cell / 2
        xs = np.arange(x0 + cell / 2, x1, cell)
        ys = np.arange(y0 + cell / 2, y1, cell)
        if len(xs) * len(ys) > 4_000_000:
            raise BalanceError("The box is too big to balance at the DEM's cells: draw a smaller one")
        X, Y = np.meshgrid(xs, ys)
        inside = shapely.contains_xy(box, X, Y)
        if inside.sum() < 9:
            raise BalanceError("The box is too small: draw it bigger than a few cells")
        self.X, self.Y, self.inside = X, Y, inside
        oh = float(project.origin[2])
        g = np.full(X.shape, np.nan)
        sampler = sampler or GradeSampler(project, sid)
        g[inside] = np.asarray(sampler.sample(np.column_stack([X[inside], Y[inside]])), float) + oh
        if not np.isfinite(g[inside]).any():
            raise BalanceError("There's no terrain inside the box")
        self.g0 = np.where(inside, g, np.nan)
        d = np.full(X.shape, np.nan)
        d[inside] = shapely.distance(shapely.points(X[inside], Y[inside]), box.exterior)
        self.dist = d


def _contours(basin, z, changed, step):
    """The new ground's contours at every band edge, where it changes: [(true level, [lines])]."""
    from . import terrain

    ny, nx = z.shape
    jj, ii = np.meshgrid(np.arange(ny), np.arange(nx), indexing="ij")
    idx = jj * nx + ii
    zz = np.where(np.isfinite(z), z, np.nan)
    pts = np.column_stack([basin.X.ravel(), basin.Y.ravel(), zz.ravel()])
    a, b, cc, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    tris = np.concatenate([np.column_stack([a, b, cc]), np.column_stack([a, cc, d])])
    good = np.isfinite(pts[tris][:, :, 2]).all(axis=1)
    near = changed.ravel()[tris].any(axis=1)
    tris = tris[good & near]
    segs, levels = terrain.contour_segments(pts, tris, step)
    out = []
    for L in np.unique(np.round(levels, 6)):
        m = np.isclose(levels, L)
        merged = shapely.line_merge(shapely.MultiLineString([s[:, :2] for s in segs[m]]))
        lines = [g for g in shapely.get_parts(merged) if g.geom_type == "LineString" and g.length > basin.cell]
        if lines:
            out.append((float(L), lines))
    return out


def write(project, sid, res: BalanceResult, analysis_name: str = ""):
    """A TIN operation of one try in sid, switched on or off as res.enabled. Returns it."""
    from . import operations, tin

    if res.footprint is None or res.footprint.is_empty:
        raise BalanceError(f"{res.name}: nothing changes")
    oh = float(project.origin[2])
    op = tin.add_operation(project, f"{res.name}{': ' + analysis_name if analysis_name else ''}", sid=sid)
    operations.set_value(project, op, sid, "enabled", bool(res.enabled))
    for level, lines in res.contours:
        for g in lines:
            xy = np.asarray(g.coords)[:, :2]
            tin.add_break(project, op, np.column_stack([xy, np.full(len(xy), level - oh)]), sid=sid,
                          name=f"{level:g}")  # fmt: skip
    for x, y, z in res.spots if res.spots is not None else ():
        tin.add_spot(project, op, (float(x), float(y), float(z) - oh), sid=sid, name="Regraded")
    tin.add_boundary(project, op, res.footprint, sid=sid, name="Regraded outline")
    return op
