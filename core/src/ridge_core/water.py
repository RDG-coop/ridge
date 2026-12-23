"""Water: ponds filled and spilled (0.95.0, Fen 261218: "if we have a pond with an outlet, being able to model water
filling the pond, then seeing at what point and how it would flow down out of the drainage"; "Water can be under Geo
as a new carrot"). Not animated: the water as it stands at a level, or after the design storm.

A pond is an outline kept with the project (``Ridge_Ponds.<id>``, as plans are): where it is, how its water is set
(by the design storm, or a level given) and its outlet (none, an orifice or a weir, at an invert elevation). The
water is worked out on the finished ground of the state shown, on a grid of `CELL_FT` cells over the project area:

* **The low spots** (priority-flood, Barnes et al. 2014): every cell's lowest way out to the edge of the grid; a cell
  lower than that holds water. A pond's basin is the low spot its lowest point is in; its **spill point** is where the
  water leaves when the basin is full (the lowest cell of its rim), at the **spill elevation**.
* **Its storage**: the water held at each level up to the spill elevation, the area and volume (the stage-storage
  table engineers use), from the level each cell is reached at from the lowest point (`_reached`).
* **The design storm** (the Wetness Index's setting, `wetness.storm_depth_in`): the runoff of every cell draining into
  the basin (TR-55's curve numbers of its soil or hardscape, as the Wetness Index weighs them), with what flows in
  from ponds above it. The level that volume reaches; above the outlet's invert, the rest leaves by the outlet
  (taken as able to carry it: how fast it can is SWMM's to say, `swmm`), and above the spill elevation over the rim.
* **Where it goes** (`Flow`): from the spill point (or, for an outlet, where its pipe comes out: taken as the spill
  point's downhill side), down the steepest way, cell by cell, into the next low spot, which fills and spills in its
  turn, until it leaves the area or is held.

Nothing of the water is stored but the ponds and their settings: it is worked out again when asked (Work out the
water), and both apps draw what was worked out last (a flat surface at each level, and the flow lines)."""

from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass, field

import numpy as np
import shapely

LIST = "Ridge_Ponds"
CELL_FT = 2.0  # the grid the water is worked out on
MOST_CELLS = 1_500_000  # a bigger area gets coarser cells (said)
REACH_FT = 600.0  # with no project area: this far round the ponds
TOL_FT = 0.01  # lower than its way out by less than this: not holding water
TABLE_STEPS = 12
BY = (("storm", "The design storm"), ("level", "A level I give"))
OUTLETS = (("none", "None"), ("orifice", "Orifice (a pipe)"), ("weir", "Weir (an overflow)"))
MOST_LOWS = 20  # low spots followed in a row below a pond


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


# ---------------------------------------------------------------------------- the ponds, kept


def _list(project) -> dict:
    from .pset_cache import cached_pset

    return (cached_pset(project.ifc_project, LIST) or {}) if project is not None else {}


def _order(key) -> tuple:
    return (0, int(key), "") if str(key).isdigit() else (1, 0, str(key))


_FIELDS = ("wkt", "by", "level", "outlet", "invert", "size")  # what a design state may have of its own


def _in_state(project, rec: dict, sid) -> dict | None:
    """A pond's record as a design state has it (0.105.24, Fen 261222: "Everything in the Lib panel is independent of
    design states, everything else is by design state"; ponds were the same in every state): its own values there
    over those of the states it grew from, over the record's; None when it is not of that state (made in another
    iteration, or removed in this one or one it grew from). sid None: the record as it is (Base's)."""
    if sid is None:
        return None if rec.get("only") else rec
    from . import states

    chain = list(states.chain(project, sid))  # (the state, then what it grew from)
    own = rec.get("states") or {}
    if rec.get("only") and rec["only"] not in chain:
        return None
    out = dict(rec)
    for s in reversed(chain):
        ov = own.get(s)
        if not ov:
            continue
        if ov.get("gone"):
            out = None
            continue
        out = dict(out if out is not None else rec)
        out.update({k: v for k, v in ov.items() if k in _FIELDS})
    return out


def ponds(project, sid=None) -> list:
    """Every pond of a design state (sid None: Base's): [{"id", "name", "geom", "by", "level", "outlet", "invert",
    "size"}] (elevations true)."""
    out = []
    ps = _list(project)
    for k in sorted((k for k in ps if k != "id" and not str(k).startswith("_") and ps[k]), key=_order):
        try:
            rec = json.loads(ps[k])
        except (TypeError, ValueError):
            rec = {}
        rec = _in_state(project, rec, sid)
        if rec is None:
            continue
        try:
            g = shapely.from_wkt(str(rec.get("wkt") or ""))
            g = g if (g is not None and not g.is_empty and g.area > 0) else None
        except Exception:  # noqa: BLE001 (damaged: said in its row)
            g = None
        out.append({"id": k, "name": str(rec.get("name") or "Pond"), "geom": g,
                    "by": rec.get("by") if rec.get("by") in dict(BY) else "storm",
                    "level": None if rec.get("level") is None else float(rec["level"]),
                    "outlet": rec.get("outlet") if rec.get("outlet") in dict(OUTLETS) else "none",
                    "invert": None if rec.get("invert") is None else float(rec["invert"]),
                    "size": float(rec.get("size") or 0.0)})  # fmt: skip
    return out


def pond(project, ident, sid=None):
    return next((p for p in ponds(project, sid) if p["id"] == str(ident)), None)


def _raw(project, ident) -> dict:
    try:
        return dict(json.loads(_list(project).get(str(ident)) or "{}"))
    except (TypeError, ValueError):
        return {}


def _keep(project, ident, p, sid=None) -> None:
    """A pond's values kept: in a Base (or with no state given), or for a pond made in this very iteration, in its
    record; in an iteration otherwise, as that state's own, the record left as every other state has it."""
    from . import states

    new = _rec(p)
    raw = _raw(project, ident)
    if sid is None or states.is_base(project, sid) or raw.get("only") == sid or not raw:
        for k in ("states", "only"):
            if raw.get(k):
                new[k] = raw[k]
        _write(project, ident, new)
        return
    own = dict(raw.get("states") or {})
    own[sid] = {k: new[k] for k in _FIELDS if k in new}
    raw["states"] = own
    _write(project, ident, raw)


def _write(project, ident, rec) -> None:
    project.set_pset(
        project.ifc_project, LIST, {str(ident): None if rec is None else json.dumps(rec, sort_keys=True)}
    )


def _rec(p) -> dict:
    wkt = shapely.to_wkt(p["geom"], rounding_precision=4) if p["geom"] is not None else ""
    r = {"name": p["name"], "wkt": wkt, "by": p["by"], "outlet": p["outlet"], "size": round(float(p["size"]), 4)}
    for k in ("level", "invert"):
        if p.get(k) is not None:
            r[k] = round(float(p[k]), 4)
    return r


def add(project, geom, name: str = "", sid=None) -> str:
    """Keep a new pond (an outline round it, local). Returns its id. sid: the design state it is made in: in an
    iteration it is of that state (and what grows from it) only."""
    from .workarea import checked

    try:
        g = checked(geom)
    except ValueError as e:
        raise ValueError(str(e).replace("a work area", "a pond")) from e
    used = {k for k in _list(project) if str(k).isdigit()}  # (every state's: an id is never given twice)
    n = 1
    while str(n) in used:
        n += 1
    ident = str(n)
    name = str(name or "").strip()[:60] or f"Pond {ident}"
    rec = _rec({"name": name, "geom": g, "by": "storm", "outlet": "none", "size": 0.0})
    if sid is not None:
        from . import states

        if not states.is_base(project, sid):
            rec["only"] = sid
    _write(project, ident, rec)
    return ident


def set_value(project, ident, key, value, sid=None) -> None:
    p = pond(project, ident, sid)
    if p is None:
        raise ValueError("That pond is gone")
    if key == "WaterBy":
        if value not in dict(BY):
            raise ValueError(f"No such way to set the water: {value!r}")
        p["by"] = value
    elif key == "WaterLevel":
        p["level"] = float(value)
    elif key == "Outlet":
        if value not in dict(OUTLETS):
            raise ValueError(f"No such outlet: {value!r}")
        p["outlet"] = value
    elif key == "OutletInvert":
        p["invert"] = float(value)
    elif key == "OutletSize":
        p["size"] = max(float(value), 0.0)
    else:
        raise KeyError(key)
    _keep(project, ident, p, sid)


SHOW = (("site", "The whole site"), ("drawn", "Drawn ponds"))


def show(project) -> str:
    """Geo › Water's Water from (0.97.0, Fen 261219: "more like a pulldown for the whole site or drawn, and only drawn
    has a list"): "site" or "drawn"; by default the drawn ponds when there are any, else the whole site."""
    v = str(_list(project).get("_show") or "")
    if v in dict(SHOW):
        return v
    return "drawn" if any(str(k).isdigit() and v for k, v in _list(project).items()) else "site"


def set_show(project, value) -> None:
    if value not in dict(SHOW):
        raise ValueError(f"No such water to show: {value!r}")
    project.set_pset(project.ifc_project, LIST, {"_show": value})


def storm_type(project) -> str:
    """How SWMM spreads the design storm over its day: NRCS Type II or III (every pond's)."""
    from .swmm import DEFAULT_DISTRIBUTION, DISTRIBUTIONS

    v = str(_list(project).get("_storm_type") or DEFAULT_DISTRIBUTION)
    return v if v in DISTRIBUTIONS else DEFAULT_DISTRIBUTION


def set_storm_type(project, value) -> None:
    from .swmm import DISTRIBUTIONS

    if value not in DISTRIBUTIONS:
        raise ValueError(f"No such storm distribution: {value!r}")
    project.set_pset(project.ifc_project, LIST, {"_storm_type": value})


def rename(project, ident, name) -> bool:
    """A pond's name: one name in every state (as an operation's)."""
    raw = _raw(project, ident)
    name = str(name or "").strip()[:60]
    if not raw or not name or name == raw.get("name"):
        return False
    raw["name"] = name
    _write(project, ident, raw)
    return True


def set_geom(project, ident, geom, sid=None) -> None:
    """A pond's outline reshaped (in the design state shown)."""
    p = pond(project, ident, sid)
    if p is None:
        raise ValueError("That pond is gone")
    p["geom"] = geom
    _keep(project, ident, p, sid)


def remove(project, ident, sid=None) -> bool:
    """A pond taken out: in a Base, or one made in this very iteration, out of the project; in an iteration
    otherwise, out of that state only."""
    if pond(project, ident, sid) is None:
        return False
    raw = _raw(project, ident)
    from . import states

    if sid is None or states.is_base(project, sid) or raw.get("only") == sid:
        _write(project, ident, None)
        return True
    own = dict(raw.get("states") or {})
    own[sid] = {"gone": True}
    raw["states"] = own
    _write(project, ident, raw)
    return True


# ---------------------------------------------------------------------------- the ground, as a grid


@dataclass
class Grid:
    z: np.ndarray  # (ny, nx) local heights; nan where there is no ground
    x0: float  # the first cell's lower-left corner (local)
    y0: float
    cell: float

    @property
    def shape(self):
        return self.z.shape

    def centres(self, idx) -> np.ndarray:
        """Cells' centres (n, 2) by their flat index."""
        idx = np.asarray(idx)
        r, c = np.divmod(idx, self.z.shape[1])
        return np.column_stack([self.x0 + (c + 0.5) * self.cell, self.y0 + (r + 0.5) * self.cell])

    def index(self, xy) -> np.ndarray:
        xy = np.asarray(xy, float).reshape(-1, 2)
        c = np.floor((xy[:, 0] - self.x0) / self.cell).astype(np.int64)
        r = np.floor((xy[:, 1] - self.y0) / self.cell).astype(np.int64)
        ny, nx = self.z.shape
        ok = (c >= 0) & (c < nx) & (r >= 0) & (r < ny)
        return np.where(ok, r * nx + c, -1)

    def inside(self, geom) -> np.ndarray:
        """The flat indices of the cells whose centres are inside geom."""
        ny, nx = self.z.shape
        x0, y0, x1, y1 = geom.bounds
        c0, c1 = max(int((x0 - self.x0) / self.cell) - 1, 0), min(int((x1 - self.x0) / self.cell) + 1, nx - 1)
        r0, r1 = max(int((y0 - self.y0) / self.cell) - 1, 0), min(int((y1 - self.y0) / self.cell) + 1, ny - 1)
        if c1 < c0 or r1 < r0:
            return np.zeros(0, np.int64)
        rr, cc = np.meshgrid(np.arange(r0, r1 + 1), np.arange(c0, c1 + 1), indexing="ij")
        idx = (rr * nx + cc).ravel()
        xy = self.centres(idx)
        return idx[shapely.contains_xy(geom, xy[:, 0], xy[:, 1])]


def _area(project, geoms) -> object:
    """Where the water is worked out: the project area, else round the ponds."""
    from . import zones

    try:
        a = zones.get(project).get("project_area")
    except Exception:  # noqa: BLE001 (no zones: round the ponds)
        a = None
    if a is not None and not a.is_empty:
        return a
    parts = [g for g in geoms if g is not None]
    if parts:
        return shapely.union_all(parts).buffer(REACH_FT * _ft(project))
    from . import terrain  # (no project area, nothing to be round: the terrain's tiles)

    size = terrain.tile_size(project)
    keys = list(terrain.terrain_view(project, "base")) if size else []
    if not keys:
        raise ValueError("There is no terrain to work it out on")
    i, j = np.array(keys, float).T
    return shapely.box(i.min() * size, j.min() * size, (i.max() + 1) * size, (j.max() + 1) * size)


def ground(project, sid, area, cell=None) -> Grid:
    """The finished ground of state sid over area on a grid (cell: project units; CELL_FT by default, coarser when
    the area would need more than MOST_CELLS)."""
    from .sampling import GradeSampler

    ft = _ft(project)
    cell = float(cell or CELL_FT * ft)
    x0, y0, x1, y1 = area.bounds
    while math.ceil((x1 - x0) / cell) * math.ceil((y1 - y0) / cell) > MOST_CELLS:
        cell *= 1.5
    nx, ny = max(int(math.ceil((x1 - x0) / cell)), 2), max(int(math.ceil((y1 - y0) / cell)), 2)
    g = Grid(np.full((ny, nx), np.nan), x0, y0, cell)
    xy = g.centres(np.arange(nx * ny))
    z = np.asarray(GradeSampler(project, sid).sample(xy), float)
    inside = shapely.contains_xy(area, xy[:, 0], xy[:, 1])
    z[~inside] = np.nan
    g.z = z.reshape(ny, nx)
    return g


# ---------------------------------------------------------------------------- low spots and the way down


_OFFS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def _neighbours(nx, ny):
    """Per direction: (flat offset, the cells (mask) that have that neighbour, the step's length in cells)."""
    rr, cc = np.divmod(np.arange(nx * ny), nx)
    out = []
    for dr, dc in _OFFS:
        ok = (rr + dr >= 0) & (rr + dr < ny) & (cc + dc >= 0) & (cc + dc < nx)
        out.append((dr * nx + dc, ok, math.hypot(dr, dc)))
    return out


def fill(z: np.ndarray, eps: float = 0.0) -> np.ndarray:
    """Priority-flood (Barnes, Lehman & Mulla 2014): each cell raised to its lowest way out to the edge of the ground
    (the grid's edge, or a cell with no ground); with eps > 0 every cell a little above the one it drains to, so each
    has a way down (the flats of a filled low spot lead to its spill point)."""
    ny, nx = z.shape
    flat = z.ravel()
    out = np.where(np.isfinite(flat), np.inf, np.nan)
    done = ~np.isfinite(flat)
    nbr = _neighbours(nx, ny)
    heap = []
    rr, cc = np.divmod(np.arange(nx * ny), nx)
    edge = (rr == 0) | (rr == ny - 1) | (cc == 0) | (cc == nx - 1)
    for off, ok, _d in nbr:  # (beside a cell with no ground: an edge too)
        has = ok.copy()
        has[ok] = ~np.isfinite(flat[np.arange(nx * ny)[ok] + off])
        edge |= has
    start = np.flatnonzero(edge & np.isfinite(flat))
    out[start] = flat[start]
    done[start] = True
    heap = list(zip(flat[start].tolist(), start.tolist()))
    heapq.heapify(heap)
    offs = [(off, ok) for off, ok, _d in nbr]
    push, pop = heapq.heappush, heapq.heappop
    zl, ol, dl = flat.tolist(), out.tolist(), done.tolist()
    okl = [ok.tolist() for _o, ok in offs]
    ofl = [o for o, _ok in offs]
    while heap:
        h, i = pop(heap)
        for k in range(8):
            if not okl[k][i]:
                continue
            j = i + ofl[k]
            if dl[j]:
                continue
            dl[j] = True
            v = zl[j]
            nv = v if v > h + eps else h + eps
            ol[j] = nv
            push(heap, (nv, j))
    return np.asarray(ol, float).reshape(ny, nx)


def receivers(zf: np.ndarray) -> np.ndarray:
    """Each cell's steepest way down (D8) on a filled-with-eps surface: the flat index it drains to, -1 at an edge."""
    ny, nx = zf.shape
    flat = zf.ravel()
    best = np.zeros(nx * ny)
    rec = np.full(nx * ny, -1, np.int64)
    idx = np.arange(nx * ny)
    for off, ok, d in _neighbours(nx, ny):
        j = idx[ok] + off
        drop = (flat[idx[ok]] - flat[j]) / d
        drop = np.where(np.isfinite(drop), drop, -1.0)
        better = drop > best[idx[ok]]
        sel = idx[ok][better]
        best[sel] = drop[better]
        rec[sel] = j[better]
    return rec


def _component(mask: np.ndarray, seed: int, nx: int, ny: int) -> np.ndarray:
    """The cells of mask (flat bool) joined to seed (8 ways), as flat indices."""
    seen = np.zeros(mask.size, bool)
    seen[seed] = True
    todo = [seed]
    out = []
    while todo:
        i = todo.pop()
        out.append(i)
        r, c = divmod(i, nx)
        for dr, dc in _OFFS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < ny and 0 <= cc < nx:
                j = rr * nx + cc
                if mask[j] and not seen[j]:
                    seen[j] = True
                    todo.append(j)
    return np.asarray(out, np.int64)


def _reached(z: np.ndarray, basin: np.ndarray, seed: int, nx: int, ny: int) -> dict:
    """{cell: the water level at which it is reached from the seed} over the basin (the lowest highest point on a
    way from the seed: a cell behind a knoll fills when the water passes the knoll)."""
    flat = z.ravel()
    inb = set(basin.tolist())
    out = {seed: flat[seed]}
    heap = [(flat[seed], seed)]
    while heap:
        h, i = heapq.heappop(heap)
        if out.get(i, math.inf) < h:
            continue
        r, c = divmod(i, nx)
        for dr, dc in _OFFS:
            rr, cc = r + dr, c + dc
            j = rr * nx + cc
            if 0 <= rr < ny and 0 <= cc < nx and j in inb:
                nh = max(h, flat[j])
                if nh < out.get(j, math.inf):
                    out[j] = nh
                    heapq.heappush(heap, (nh, j))
    return out


# ---------------------------------------------------------------------------- the water worked out


@dataclass
class Basin:
    cells: np.ndarray  # flat indices
    seed: int  # its lowest cell
    spill: float  # local: the level it spills at
    saddle: int  # the cell the water leaves by (outside the basin)
    reached: dict  # cell -> level reached at
    z: np.ndarray  # its cells' ground (local)
    at: np.ndarray  # its cells' level reached at

    def volume(self, level, cell) -> float:
        wet = self.at < level
        return float(np.sum(level - self.z[wet]) * cell * cell)

    def area(self, level, cell) -> float:
        return float(np.count_nonzero(self.at < level) * cell * cell)

    def level_for(self, volume, cell) -> float:
        """The level that holds volume (to the spill level at most)."""
        lo, hi = float(self.z.min()), float(self.spill)
        if volume <= 0:
            return lo
        if self.volume(hi, cell) <= volume:
            return hi
        for _ in range(40):
            mid = (lo + hi) / 2
            if self.volume(mid, cell) < volume:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2


def _basin(g: Grid, filled: np.ndarray, seed: int, tol: float) -> Basin | None:
    ny, nx = g.shape
    z, f = g.z.ravel(), filled.ravel()
    if not (np.isfinite(z[seed]) and f[seed] > z[seed] + tol):
        return None
    spill = float(f[seed])
    held = np.isfinite(z) & (np.abs(f - spill) < tol * 0.5 + 1e-9) & (z < spill)
    cells = _component(held, seed, nx, ny)
    low = int(cells[np.argmin(z[cells])])
    inb = np.zeros(z.size, bool)
    inb[cells] = True
    rim = []
    for i in cells.tolist():
        r, c = divmod(i, nx)
        for dr, dc in _OFFS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < ny and 0 <= cc < nx:
                j = rr * nx + cc
                if not inb[j] and np.isfinite(z[j]):
                    rim.append(j)
    saddle = int(min(rim, key=lambda j: z[j])) if rim else low
    reached = _reached(g.z, cells, low, nx, ny)
    at = np.array([reached.get(i, spill) for i in cells.tolist()])
    return Basin(cells, low, spill, saddle, reached, z[cells], at)


@dataclass
class Flow:
    source: str  # the pond's id, or "" for a low spot's
    line: np.ndarray  # (n, 3) local, down the steepest way
    volume: float  # what flows (project units³; 0 with a level given)
    ends: str  # where it ends, in words


@dataclass
class PondWater:
    id: str
    name: str
    level: float  # local
    area: float
    volume: float
    spill: float  # local
    spill_xy: tuple
    storage: float  # held to the spill level
    runoff: float  # the storm's runoff into it (project units³)
    inflow: float  # from ponds and low spots above
    out_outlet: float
    out_spill: float
    table: list  # [(level local, area, volume)]
    polygon: object  # the water's outline (local)
    catchment: float  # its drainage area
    notes: list = field(default_factory=list)
    bottom: float = math.nan  # its lowest ground (local)
    cells_xy: object = None  # its catchment's cells (local), for SWMM
    slope_pct: float = 2.0  # its catchment's mean slope


@dataclass
class Water:
    ponds: list
    flows: list
    lows: list  # [(polygon, level local)] low spots filled by what flows into them
    cell: float
    storm_in: float
    notes: list = field(default_factory=list)
    grid: object = None  # (0.97.0) the ground it was worked out on: the shores and channels are drawn from it


def _polygon(g: Grid, cells) -> object:
    """Cells as one outline (row runs joined)."""
    if len(cells) == 0:
        return shapely.Polygon()
    ny, nx = g.shape
    r, c = np.divmod(np.sort(np.asarray(cells)), nx)
    boxes = []
    start = 0
    for k in range(1, len(r) + 1):
        if k == len(r) or r[k] != r[start] or c[k] != c[k - 1] + 1:
            x0 = g.x0 + c[start] * g.cell
            x1 = g.x0 + (c[k - 1] + 1) * g.cell
            y0 = g.y0 + r[start] * g.cell
            boxes.append(shapely.box(x0, y0, x1, y0 + g.cell))
            start = k
    return shapely.union_all(boxes).simplify(g.cell * 0.25)


def _catchment(rec: np.ndarray, zf: np.ndarray, target: np.ndarray) -> np.ndarray:
    """The cells (flat bool) whose way down reaches the target cells."""
    flat = zf.ravel()
    order = np.argsort(np.where(np.isfinite(flat), flat, np.inf), kind="stable")
    reach = np.zeros(flat.size, bool)
    reach[target] = True
    recl, reachl = rec.tolist(), reach.tolist()
    for i in order.tolist():
        if not reachl[i]:
            j = recl[i]
            if j >= 0 and reachl[j]:
                reachl[i] = True
    return np.asarray(reachl, bool)


def _path(g: Grid, rec: np.ndarray, start: int, stop) -> list:
    """Cells down the steepest way from start until stop(cell) or an edge."""
    out = [start]
    seen = {start}
    i = start
    while True:
        j = int(rec[i])
        if j < 0 or j in seen:
            return out
        out.append(j)
        seen.add(j)
        if stop(j):
            return out
        i = j


def work_out(project, sid, only=None, storm_in=None, progress=None) -> Water:
    """The water of every pond (only: the ids to work out) in state sid: see the module."""
    from . import wetness

    ft = _ft(project)
    tol = TOL_FT * ft
    ps = [p for p in ponds(project, sid) if p["geom"] is not None and (only is None or p["id"] in only)]
    if not ps:
        raise ValueError("No pond to work out: add one in Geo › Water (draw round it, or select its outline)")
    area = _area(project, [p["geom"] for p in ps])
    g = ground(project, sid, area)
    ny, nx = g.shape
    if progress:
        progress(0.3)
    filled = fill(g.z)
    zf = fill(g.z, eps=1e-4 * ft)
    rec = receivers(zf)
    if progress:
        progress(0.5)
    p_in = wetness.storm_depth_in(project) if storm_in is None else float(storm_in)
    oz = project.origin[2]
    cell_a = g.cell * g.cell
    zflat, fflat = g.z.ravel(), filled.ravel()
    lowmask = np.isfinite(zflat) & (fflat > zflat + tol)
    notes = []
    if g.cell > CELL_FT * ft * 1.01:
        notes.append(f"A large area: worked out on {g.cell / ft:.1f} ft cells")
    basins, results = {}, []
    for p in ps:
        idx = g.inside(p["geom"])
        idx = idx[np.isfinite(zflat[idx])]
        if not len(idx):
            results.append((p, None, "There is no ground under it"))
            continue
        # 0.96.0 (Fen 261219: "it says it worked it out, but I dont see any water"): the deepest low spot inside
        # the outline, not its lowest ground (an outline drawn past the basin's bank, down the slope, has its
        # lowest ground outside the basin)
        held = idx[fflat[idx] > zflat[idx] + tol]
        if len(held):
            seed = int(held[np.argmax(fflat[held] - zflat[held])])
        else:
            seed = int(idx[np.argmin(zflat[idx])])
        b = _basin(g, filled, seed, tol)
        if b is None:
            results.append((p, None, "No low spot here: water runs off it (lower its outlet, or grade a basin)"))
            continue
        basins[p["id"]] = b
        results.append((p, b, ""))
    # upstream first: the highest spill level first
    order = sorted([r for r in results if r[1] is not None], key=lambda r: -r[1].spill)
    inflow = {p["id"]: 0.0 for p, _b, _n in results}
    out, flows, lows = [], [], []
    owner = {}
    for pid, b in basins.items():
        for i in b.cells.tolist():
            owner[i] = pid
    for p, b, _n in order:
        cells_in = _catchment(rec, zf, b.cells)
        c_idx = np.flatnonzero(cells_in & np.isfinite(zflat))
        runoff = 0.0
        if p["by"] == "storm" and len(c_idx):
            gr = wetness.grids(project, sid, g.centres(c_idx), p_in)
            frac = wetness.runoff_fraction(gr["cn"], p_in)
            runoff = float(np.sum(frac) * p_in / 12.0 * ft * cell_a)
        storage = b.volume(b.spill, g.cell)
        invert = None if p["outlet"] == "none" or p["invert"] is None else p["invert"] - oz
        cap = b.spill if invert is None else min(invert, b.spill)
        held_cap = b.volume(cap, g.cell)
        pn = []
        dry = False
        if p["by"] == "level" and p["level"] is not None:
            want = p["level"] - oz
            level = min(max(want, float(b.z.min())), cap)
            total, out_o, out_s = b.volume(level, g.cell), 0.0, 0.0
            if want > cap + tol:
                # 0.99.0 (Fen 261220: "Ive set the pond level way over that, but it just stops rather than flowing
                # over. Ideally the water would flow over at the lowest point and flow downhil until if found the next
                # lowest point"): the water poured in to the level given; what its bank (or outlet) can't hold runs
                # on from there
                extra = max(b.volume(want, g.cell) - held_cap, 0.0)
                total = b.volume(want, g.cell)
                if invert is not None and invert < b.spill:
                    out_o = extra
                    pn.append(f"Filled to {p['level']:,.2f}: it holds to its outlet ({invert + oz:,.2f}) and "
                              f"{extra / ft**3:,.0f} cu ft leaves by it")  # fmt: skip
                else:
                    out_s = extra
                    pn.append(f"Filled to {p['level']:,.2f}, above its lowest bank ({(b.spill + oz):,.2f}): "
                              f"{extra / ft**3:,.0f} cu ft spills over there and runs downhill")  # fmt: skip
            else:
                dry = True
        else:
            total = runoff + inflow[p["id"]]
            level = b.level_for(min(total, held_cap), g.cell)
            extra = max(total - held_cap, 0.0)
            if invert is not None and invert < b.spill:
                out_o, out_s = extra, 0.0
            else:
                out_o, out_s = 0.0, extra
        wet = b.cells[b.at < level]
        poly = _polygon(g, wet)
        table = []
        lo = float(b.z.min())
        for k in range(1, TABLE_STEPS + 1):
            lv = lo + (b.spill - lo) * k / TABLE_STEPS
            table.append((lv, b.area(lv, g.cell), b.volume(lv, g.cell)))
        sx, sy = g.centres([b.saddle])[0]
        out.append(PondWater(p["id"], p["name"], level, b.area(level, g.cell), b.volume(level, g.cell), b.spill,
                             (float(sx), float(sy)), storage, runoff, inflow[p["id"]], out_o, out_s, table, poly,
                             float(len(c_idx) * cell_a), pn, float(b.z.min()), g.centres(c_idx),
                             _slope_pct(g, c_idx)))  # fmt: skip
        names = {q["id"]: q["name"] for q in ps}
        _follow(
            g,
            rec,
            filled,
            lowmask,
            owner,
            b,
            p["id"],
            out_o + out_s,
            tol,
            inflow,
            names,
            flows,
            lows,
            p["by"] == "level" and dry,
        )  # (where it goes, even when nothing does: the way it would)
    for p, b, n in results:
        if b is None:
            out.append(PondWater(p["id"], p["name"], math.nan, 0.0, 0.0, math.nan, (math.nan, math.nan), 0.0, 0.0,
                                 0.0, 0.0, 0.0, [], shapely.Polygon(), 0.0, [n]))  # fmt: skip
    out.sort(key=lambda w: _order(w.id))
    return Water(out, flows, lows, g.cell, p_in, notes, g)


def _slope_pct(g: Grid, idx) -> float:
    """The mean slope (%) of the cells idx."""
    if len(idx) == 0:
        return 2.0
    gy, gx = np.gradient(g.z, g.cell)
    s = np.hypot(gx, gy).ravel()[np.asarray(idx)]
    s = s[np.isfinite(s)]
    return float(100.0 * s.mean()) if len(s) else 2.0


def _follow(g, rec, filled, lowmask, owner, b, pid, volume, tol, inflow, names, flows, lows, dry) -> None:
    """From a basin's spill point down the steepest way: into the next pond (its inflow), or a low spot (filled by
    what reaches it, spilling on when full), until the area's edge or the water is held. dry: the way water would
    go, drawn with no volume (a level given)."""
    zflat = g.z.ravel()
    start = b.saddle
    for _ in range(MOST_LOWS):
        own = set(b.cells.tolist())
        cells = _path(
            g, rec, start, lambda j, own=own: (lowmask[j] and j not in own) or (j in owner and j not in own)
        )
        xy = g.centres(cells)
        line = np.column_stack([xy, zflat[cells]])
        end = cells[-1]
        if end in owner and owner[end] != pid:
            other = owner[end]
            inflow[other] = inflow.get(other, 0.0) + (0.0 if dry else volume)
            flows.append(Flow(pid, line, 0.0 if dry else volume, f"into {names.get(other, 'another pond')}"))
            return
        if lowmask[end] and end not in owner:
            nb = _basin(g, filled, end, tol)
            if nb is None:
                flows.append(Flow(pid, line, volume, "held"))
                return
            hold = nb.volume(nb.spill, g.cell)
            if dry:
                flows.append(Flow(pid, line, 0.0, "into a low spot"))
                return
            lvl = nb.level_for(min(volume, hold), g.cell)
            lows.append((_polygon(g, nb.cells[nb.at < lvl]), lvl))
            if volume <= hold:
                flows.append(Flow(pid, line, volume, f"held in a low spot (level {lvl:,.2f} local)"))
                return
            flows.append(Flow(pid, line, volume, "into a low spot, which fills and spills on"))
            volume -= hold
            b = nb
            start = nb.saddle
            continue
        flows.append(Flow(pid, line, volume, "out of the area worked out"))
        return
    flows.append(Flow(pid, np.zeros((0, 3)), volume, f"on past {MOST_LOWS} low spots: not followed further"))


# ---------------------------------------------------------------------------- what is said


def said(project, w: PondWater | None, storm_in: float, units: str = "ft") -> list:
    """A pond's lines: its spill point, what it holds, the storm, where the water goes."""
    if w is None:
        return ["Not worked out yet: Work out the water"]
    if not np.isfinite(w.spill):
        return list(w.notes)
    oz = project.origin[2]
    ft = _ft(project)
    cu = "cu ft" if units == "ft" else "m³"
    full = w.table[-1][1] if w.table else 0.0
    out = [f"Spills at {w.spill + oz:,.2f} {units} (its lowest bank), holding {w.storage:,.0f} {cu} "
           f"over {full:,.0f} sq {units}"]  # fmt: skip
    deep = (w.level - w.bottom) / ft
    out.append(f"Water at {w.level + oz:,.2f} {units}: {w.area:,.0f} sq {units}, {w.volume:,.0f} {cu}, "
               f"{deep:,.1f} ft deep")  # fmt: skip
    if w.runoff or w.inflow:
        acres = w.catchment / 43560 / ft**2
        more = f", and {w.inflow:,.0f} {cu} flows in from above" if w.inflow else ""
        out.append(f"The {storm_in:g} in storm: {w.runoff:,.0f} {cu} runs off its {acres:,.2f} acre catchment{more}")
    if w.out_outlet:
        out.append(f"{w.out_outlet:,.0f} {cu} leaves by its outlet (how fast: Run SWMM)")
    if w.out_spill:
        out.append(f"{w.out_spill:,.0f} {cu} spills over its bank")
    elif not w.out_outlet and w.runoff:
        out.append("It holds the storm: nothing leaves")
    return out + list(w.notes)


def table_lines(project, w: PondWater | None, units: str = "ft") -> list:
    if w is None or not w.table:
        return []
    oz = project.origin[2]
    cu = "cu ft" if units == "ft" else "m³"
    return [f"{lv + oz:,.2f} {units}: {a:,.0f} sq {units}, {v:,.0f} {cu}" for lv, a, v in w.table]


def surface_mesh(polygon, z: float):
    """A flat water surface over polygon at level z: (verts (n, 3) local, triangles (m, 3)), holes kept."""
    tris = []
    for part in shapely.get_parts(polygon):
        if part.geom_type != "Polygon" or part.is_empty:
            continue
        for t in shapely.get_parts(shapely.constrained_delaunay_triangles(part)):
            c = np.asarray(t.exterior.coords, float)[:3, :2]
            tris.append(c)
    if not tris:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    pts = np.round(np.vstack(tris), 6)
    uniq, inv = np.unique(pts, axis=0, return_inverse=True)
    verts = np.column_stack([uniq, np.full(len(uniq), float(z))])
    return verts, inv.reshape(-1, 3).astype(np.int32)


# ---------------------------------------------------------------------------- the whole site (0.96.0)

SITE = "site"  # the Water list's first row: the whole site
MIN_POOL_FT2 = 50.0  # a low spot smaller than this, or shallower than MIN_POOL_DEPTH_FT, is left out (the DEM's
MIN_POOL_DEPTH_FT = 0.1  # roughness, not a place water stands)


def _label_lows(g: Grid, filled: np.ndarray, tol: float) -> np.ndarray:
    """Each cell's low spot (8 ways joined cells lower than their way out), -1 for none."""
    ny, nx = g.shape
    z, f = g.z.ravel(), filled.ravel()
    low = np.isfinite(z) & (f > z + tol)
    lab = np.full(z.size, -1, np.int64)
    n = 0
    for seed in np.flatnonzero(low).tolist():
        if lab[seed] >= 0:
            continue
        cells = _component(low & (lab < 0), seed, nx, ny)
        lab[cells] = n
        n += 1
    return lab


def whole_site(project, sid, storm_in=None, progress=None) -> Water:
    """0.96.0 (Fen 261219: "another way to do this is just have a water source, and it naturally fills up and spills
    out where the terrain would naturally spill. So its less set but something the system works out"): the design
    storm falls on the whole site; each low spot (bigger than MIN_POOL_FT2, deeper than MIN_POOL_DEPTH_FT) fills from
    what runs off into it, upstream first, and what it can't hold runs down the steepest way into the next, or off
    the site. No pond need be drawn. Returns a Water whose ponds are the low spots that hold water."""
    from . import wetness

    ft = _ft(project)
    tol = TOL_FT * ft
    area = _area(project, [])
    g = ground(project, sid, area)
    if progress:
        progress(0.3)
    filled = fill(g.z)
    zf = fill(g.z, eps=1e-4 * ft)
    rec = receivers(zf)
    p_in = wetness.storm_depth_in(project) if storm_in is None else float(storm_in)
    zflat, fflat = g.z.ravel(), filled.ravel()
    lab = _label_lows(g, filled, tol)
    cell_a = g.cell * g.cell
    # every cell's runoff, and where it ends up: the low spot its way down first reaches
    ok = np.flatnonzero(np.isfinite(zflat))
    gr = wetness.grids(project, sid, g.centres(ok), p_in)
    runoff = np.zeros(zflat.size)
    runoff[ok] = wetness.runoff_fraction(gr["cn"], p_in) * p_in / 12.0 * ft * cell_a
    goes = lab.copy()
    order = np.argsort(np.where(np.isfinite(zf.ravel()), zf.ravel(), np.inf), kind="stable")
    recl, goesl = rec.tolist(), goes.tolist()
    for i in order.tolist():
        if goesl[i] < 0:
            j = recl[i]
            if j >= 0:
                goesl[i] = goesl[j]
    goes = np.asarray(goesl)
    n_low = int(lab.max()) + 1
    inflow = np.bincount(goes[goes >= 0], weights=runoff[goes >= 0], minlength=max(n_low, 1))
    if progress:
        progress(0.6)
    # the low spots, upstream (higher spill) first
    basins = {}
    for k in range(n_low):
        cells = np.flatnonzero(lab == k)
        seed = int(cells[np.argmax(fflat[cells] - zflat[cells])])
        b = _basin(g, filled, seed, tol)
        if b is not None:
            basins[k] = b
    notes = []
    if g.cell > CELL_FT * ft * 1.01:
        notes.append(f"A large area: worked out on {g.cell / ft:.1f} ft cells")
    owner = {i: k for k, b in basins.items() for i in b.cells.tolist()}
    extra = {k: 0.0 for k in basins}
    out, flows, lows = [], [], []
    for k in sorted(basins, key=lambda k: -basins[k].spill):
        b = basins[k]
        total = float(inflow[k]) + extra[k]
        storage = b.volume(b.spill, g.cell)
        level = b.level_for(min(total, storage), g.cell)
        spill = max(total - storage, 0.0)
        wet = b.cells[b.at < level]
        big = len(wet) * cell_a >= MIN_POOL_FT2 * ft**2 and (level - float(b.z.min())) >= MIN_POOL_DEPTH_FT * ft
        if big:
            sx, sy = g.centres([b.saddle])[0]
            out.append(PondWater(f"low{k}", f"Low spot {len(out) + 1}", level, b.area(level, g.cell),
                                 b.volume(level, g.cell), b.spill, (float(sx), float(sy)), storage, float(inflow[k]),
                                 extra[k], 0.0, spill, [], _polygon(g, wet), 0.0, [], float(b.z.min())))  # fmt: skip
        if spill <= 0:
            continue
        cells = _path(g, rec, b.saddle, lambda j, own=set(b.cells.tolist()): j in owner and j not in own)
        end = cells[-1]
        xy = g.centres(cells)
        line = np.column_stack([xy, zflat[cells]])
        if end in owner and owner[end] != k:
            extra[owner[end]] += spill
            flows.append(Flow(f"low{k}", line, spill, "into the next low spot"))
        else:
            flows.append(Flow(f"low{k}", line, spill, "off the site"))
    out.sort(key=lambda w: -w.volume)
    for n, w in enumerate(out):
        w.name = f"Low spot {n + 1}"
    return Water(out, flows, lows, g.cell, p_in, notes, g)


def site_lines(project, w: Water | None, units: str = "ft") -> list:
    """The whole site's lines (its row of the Water list)."""
    if w is None:
        return ["The design storm on the whole site: every low spot fills from what runs into it and spills on. "
                "Work out the whole site"]  # fmt: skip
    oz = project.origin[2]
    cu = "cu ft" if units == "ft" else "m³"
    held = sum(p.volume for p in w.ponds)
    off = sum(f.volume for f in w.flows if f.ends == "off the site")
    out = [f"The {w.storm_in:g} in storm: {len(w.ponds)} low spot{'s' if len(w.ponds) != 1 else ''} hold "
           f"{held:,.0f} {cu}; {off:,.0f} {cu} runs off the site"]  # fmt: skip
    for p in w.ponds[:12]:
        full = " (full: it spills)" if p.out_spill > 0 else ""
        out.append(f"{p.name}: water at {p.level + oz:,.2f} {units}, {p.area:,.0f} sq {units}, "
                   f"{p.volume:,.0f} {cu}{full}")  # fmt: skip
    if len(w.ponds) > 12:
        out.append(f"and {len(w.ponds) - 12} more")
    return out + list(w.notes)


# ---------------------------------------------------------------------------- drawn as water (0.97.0)
#
# Fen 261219: "The mesh that makes up the water is blocky towards the edges. The drainage channels are just little
# pipes that run linearly, ideally I'd like this to behave more like water, it would overflow and fill the space of
# the actual channel."

MANNING_N = 0.035  # a grassed channel
MIN_SLOPE = 0.005
REACH_HALF_FT = 30.0  # a channel's cross-section looked at this far each side of its line
MOST_DEPTH_FT = 6.0
TC_LEAST_MIN = 10.0  # the least time to the peak's concentration


def _bilinear(g: Grid, xy) -> np.ndarray:
    """The ground at points (n, 2) from the grid's cell centres, bilinear; nan off the grid."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    ny, nx = g.shape
    fx = (xy[:, 0] - g.x0) / g.cell - 0.5
    fy = (xy[:, 1] - g.y0) / g.cell - 0.5
    c0 = np.clip(np.floor(fx).astype(np.int64), 0, nx - 2)
    r0 = np.clip(np.floor(fy).astype(np.int64), 0, ny - 2)
    tx, ty = np.clip(fx - c0, 0.0, 1.0), np.clip(fy - r0, 0.0, 1.0)
    z = g.z
    v = (z[r0, c0] * (1 - tx) * (1 - ty) + z[r0, c0 + 1] * tx * (1 - ty) + z[r0 + 1, c0] * (1 - tx) * ty
         + z[r0 + 1, c0 + 1] * tx * ty)  # fmt: skip
    off = (fx < -0.5) | (fy < -0.5) | (fx > nx - 0.5) | (fy > ny - 0.5)
    return np.where(off, np.nan, v)


def _mesh_of(tris_xy: list, level: float) -> tuple:
    """Triangles [(3, 2)] as one mesh at level: (verts (n, 3), tris (m, 3)), shared corners joined."""
    if not tris_xy:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    pts = np.round(np.vstack(tris_xy), 6)
    uniq, inv = np.unique(pts, axis=0, return_inverse=True)
    t = inv.reshape(-1, 3).astype(np.int32)
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]  # (slivers where the edge met a corner)
    return np.column_stack([uniq, np.full(len(uniq), float(level))]), t


def shore(g: Grid, polygon, level: float) -> tuple:
    """A pond's water as a mesh whose edge follows the ground where the level meets it (0.97.0): the ground's cells
    near the outline as triangles, each cut where the ground rises above the level. (verts (n, 3), tris (m, 3))."""
    if g is None or polygon is None or polygon.is_empty:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    ny, nx = g.shape
    keep = np.zeros(ny * nx, bool)
    keep[g.inside(polygon.buffer(g.cell * 1.6))] = True
    keep &= np.isfinite(g.z.ravel())
    k = keep.reshape(ny, nx)
    q = k[:-1, :-1] & k[1:, :-1] & k[:-1, 1:] & k[1:, 1:]
    r, c = np.nonzero(q)
    a = r * nx + c
    tris = np.concatenate([np.stack([a, a + 1, a + nx + 1], 1), np.stack([a, a + nx + 1, a + nx], 1)])
    z = g.z.ravel()
    xy = g.centres(np.arange(ny * nx)) if len(tris) else np.zeros((0, 2))
    tz = z[tris]
    below = tz < level
    n_below = below.sum(axis=1)
    out = [xy[t] for t in tris[n_below == 3]]
    for t in tris[(n_below == 1) | (n_below == 2)]:
        p, h = xy[t], z[t]
        ring = []
        for i in range(3):
            j = (i + 1) % 3
            if h[i] < level:
                ring.append(p[i])
            if (h[i] < level) != (h[j] < level):
                lo, hi = (i, j) if t[i] < t[j] else (j, i)  # (the same point from either side of the edge)
                f = (level - h[lo]) / (h[hi] - h[lo])
                ring.append(p[lo] + f * (p[hi] - p[lo]))
        for m in range(1, len(ring) - 1):
            out.append(np.array([ring[0], ring[m], ring[m + 1]]))
    return _mesh_of(out, level)


def mesh_outline(verts, tris):
    """A mesh's outline seen from above, as one shapely (Multi)Polygon (QGIS's layer)."""
    if not len(tris):
        return shapely.Polygon()
    polys = shapely.polygons(np.asarray(verts)[:, :2][tris])
    try:
        return shapely.coverage_union_all(polys)
    except Exception:  # noqa: BLE001 (not a clean coverage: the slower way)
        return shapely.union_all(polys)


def peak_cfs(project, f: Flow) -> float:
    """A flow's peak rate (cu ft/s) from its volume: the NRCS triangular hydrograph (qp = 0.749 V / Tp, Tp = 0.6 Tc),
    Tc by Kirpich along its own way down, at least TC_LEAST_MIN minutes. An estimate for drawing its channel; SWMM
    works the storm over time."""
    ft = _ft(project)
    v = float(f.volume) / ft**3
    line = np.asarray(f.line, float)
    if v <= 0 or len(line) < 2:
        return 0.0
    seg = np.hypot(*np.diff(line[:, :2], axis=0).T)
    length = float(seg.sum()) / ft
    drop = max(float(line[0, 2] - line[-1, 2]) / ft, 0.0)
    s = max(drop / max(length, 1.0), MIN_SLOPE)
    tc_min = max(0.0078 * max(length, 1.0) ** 0.77 * s**-0.385, TC_LEAST_MIN)
    return 0.749 * v / (0.6 * tc_min * 60.0)


def _smooth(xy: np.ndarray, step: float) -> np.ndarray:
    """A way down the grid (cell to cell) as a smooth line, at even steps."""
    if len(xy) > 4:
        k = 5
        pad = np.vstack([np.repeat(xy[:1], k // 2, 0), xy, np.repeat(xy[-1:], k // 2, 0)])
        sm = np.column_stack([np.convolve(pad[:, i], np.ones(k) / k, mode="valid") for i in (0, 1)])
        sm[0], sm[-1] = xy[0], xy[-1]
        xy = sm
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    if d[-1] <= 0:
        return xy[:1]
    at = np.linspace(0.0, d[-1], max(int(d[-1] / step) + 1, 2))
    return np.column_stack([np.interp(at, d, xy[:, 0]), np.interp(at, d, xy[:, 1])])


def channel(project, g: Grid, f: Flow, levels_only: bool = False) -> tuple:
    """A flow as the water in its channel (0.97.0): along its way down, at each step, the ground's cross-section
    filled to the depth that carries the flow's peak (Manning's equation, MANNING_N, the ground's slope along it),
    from bank to bank. (verts (n, 3) local, each at its level; tris (m, 3); deepest depth (project units))."""
    empty = (np.zeros((0, 3)), np.zeros((0, 3), np.int32), 0.0)
    if levels_only:
        empty = (np.zeros((0, 2)), np.zeros(0), 0.0)
    q = peak_cfs(project, f)
    line = np.asarray(f.line, float)
    if g is None or q <= 0 or len(line) < 2:
        return empty
    ft = _ft(project)
    step = g.cell
    xy = _smooth(line[:, :2], step)
    if len(xy) < 2:
        return empty
    tang = np.gradient(xy, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
    norm = np.column_stack([-tang[:, 1], tang[:, 0]])
    half = REACH_HALF_FT * ft
    offs = np.arange(-half, half + 1e-9, step / 2.0)
    mid = len(offs) // 2
    pts = xy[:, None, :] + offs[None, :, None] * norm[:, None, :]
    zs = _bilinear(g, pts.reshape(-1, 2)).reshape(len(xy), len(offs))
    near = np.abs(offs) <= step * 1.5
    thal = np.nanmin(np.where(near[None, :], zs, np.nan), axis=1)
    along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    ok = np.isfinite(thal)
    if ok.sum() < 2:
        return empty
    thal_s = np.interp(along, along[ok], thal[ok])
    slope = np.abs(np.gradient(np.convolve(np.pad(thal_s, 3, mode="edge"), np.ones(7) / 7, mode="valid"), along))
    slope = np.maximum(np.nan_to_num(slope, nan=MIN_SLOPE), MIN_SLOPE)
    dx = step / 2.0 / ft
    # where the ground has no banks the water spreads no wider than a stream carrying as much (Leopold & Maddock's
    # width, about 2.5 √Q ft): a sheet on a plain slope, not the whole slope
    spread = min(max(1.25 * math.sqrt(q), 1.0) * ft, half)
    lo_cap = int(np.searchsorted(offs, -spread))
    hi_cap = int(np.searchsorted(offs, spread, side="right")) - 1
    levels, lefts, rights, centres = [], [], [], []
    for i in range(len(xy)):
        zrow = zs[i]
        if not np.isfinite(thal[i]) or not np.isfinite(zrow[mid]):
            levels.append(np.nan)
            lefts.append(None)
            rights.append(None)
            centres.append(None)
            continue
        k0 = int(np.nanargmin(np.where(near, zrow, np.inf)))

        def span(h, zrow=zrow, k0=k0):
            lo = k0
            while lo > lo_cap and np.isfinite(zrow[lo - 1]) and zrow[lo - 1] < h:
                lo -= 1
            hi = k0
            while hi < hi_cap and np.isfinite(zrow[hi + 1]) and zrow[hi + 1] < h:
                hi += 1
            return lo, hi

        def carried(h, zrow=zrow, s=slope[i]):
            lo, hi = span(h)
            d = np.maximum(h - zrow[lo : hi + 1], 0.0) / ft
            a = float(np.sum(d) * dx)
            if a <= 0:
                return 0.0
            wet = float(np.sum(np.hypot(dx, np.diff(zrow[lo : hi + 1]) / ft))) + dx
            return 1.49 / MANNING_N * a * (a / wet) ** (2.0 / 3.0) * math.sqrt(s)

        z0 = float(zrow[k0])
        lo_h, hi_h = z0, z0 + MOST_DEPTH_FT * ft
        if carried(hi_h) < q:
            h = hi_h
        else:
            for _ in range(30):
                m = (lo_h + hi_h) / 2
                if carried(m) < q:
                    lo_h = m
                else:
                    hi_h = m
            h = hi_h
        lo, hi = span(h)

        def edge(k, out, zrow=zrow, h=h, i=i):
            """Where the water meets the bank (x, y, z): the bank's crossing of the level; at the spread's limit
            with no bank, the ground there (the sheet's edge comes down to it)."""
            if 0 <= out < len(zrow) and np.isfinite(zrow[out]) and zrow[out] >= h and zrow[out] != zrow[k]:
                o = offs[k] + (h - zrow[k]) / (zrow[out] - zrow[k]) * (offs[out] - offs[k])
                return (*(xy[i] + o * norm[i]), h)
            return (*(xy[i] + offs[k] * norm[i]), min(h, float(zrow[k])))

        levels.append(h)
        if levels_only:
            lefts.append(None)
            rights.append(None)
            centres.append(None)
            continue
        lefts.append(edge(lo, lo - 1))
        rights.append(edge(hi, hi + 1))
        centres.append((*xy[i], h))
    if levels_only:  # (0.101.0: the levels down its way, for the one water surface)
        return xy, np.asarray(levels, float), spread
    tris = []
    for i in range(len(xy) - 1):
        if lefts[i] is None or lefts[i + 1] is None:
            continue
        a, b, c = lefts[i], centres[i], rights[i]
        d, e, f2 = lefts[i + 1], centres[i + 1], rights[i + 1]
        tris += [(a, b, e), (a, e, d), (b, c, f2), (b, f2, e)]
    if not tris:
        return empty
    verts = np.asarray(tris, float).reshape(-1, 3)
    deepest = float(np.nanmax(np.asarray(levels) - thal)) if np.isfinite(levels).any() else 0.0
    return verts, np.arange(len(verts), dtype=np.int32).reshape(-1, 3), deepest


def drawing(project, w: Water | None, hidden=()) -> dict:
    """What both apps draw of a Water (0.97.0): {"water": (verts, tris) the one body of it all (0.101.0), "surfaces":
    [(name, verts, tris, outline, level)], "channels": [(verts, tris, outline, peak cfs)], "flows": [(n, 3) lines]},
    leaving out the ponds hidden by their eye and what flows from them. The surfaces and channels are parts of the
    one water (their outlines for QGIS); with no ground grid, the older way, each its own."""
    out = {"surfaces": [], "channels": [], "flows": [], "water": (np.zeros((0, 3)), np.zeros((0, 3), np.int64))}
    if w is None:
        return out
    g = w.grid
    if g is not None:
        for f in w.flows:
            if f.source not in hidden and len(f.line) >= 2:
                out["flows"].append(np.asarray(f.line, float))
        lev, src, names, near = level_field(project, w, hidden, reach=True)
        verts, tris, cells = surface(g, lev, near)
        if len(tris):
            out["water"] = _body(g, verts, tris)
            who = src.ravel()[cells]
            for k, (name, q) in enumerate(names):
                mine = tris[who == k]
                if not len(mine):
                    continue
                outline = mesh_outline(verts, mine)
                level = float(np.nanmax(verts[np.unique(mine), 2]))
                if q is not None:
                    out["channels"].append((verts, mine, outline, q))
                else:
                    out["surfaces"].append((name, verts, mine, outline, level))
        return out
    for p in w.ponds:
        if p.id in hidden or p.polygon is None or p.polygon.is_empty or not math.isfinite(p.level):
            continue
        verts, tris = shore(g, p.polygon, p.level) if g is not None else surface_mesh(p.polygon, p.level)
        if not len(tris):
            verts, tris = surface_mesh(p.polygon, p.level)
        out["surfaces"].append((p.name, *_body(g, verts, tris), mesh_outline(verts, tris), p.level))
    for poly, z in w.lows:
        if poly is None or poly.is_empty:
            continue
        verts, tris = shore(g, poly, z) if g is not None else surface_mesh(poly, z)
        if not len(tris):
            verts, tris = surface_mesh(poly, z)
        if len(tris):
            out["surfaces"].append(("Low spot", *_body(g, verts, tris), mesh_outline(verts, tris), z))
    for f in w.flows:
        if f.source in hidden or len(f.line) < 2:
            continue
        out["flows"].append(np.asarray(f.line, float))
        verts, tris, _deep = channel(project, g, f)
        if len(tris):
            outline = mesh_outline(verts, tris)
            pts = np.round(verts, 6)  # (corners shared: one body, not a box a triangle)
            uniq, inv = np.unique(pts, axis=0, return_inverse=True)
            out["channels"].append((*_body(g, uniq, inv.reshape(-1, 3)), outline, peak_cfs(project, f)))
    return out


def _body(g, verts, tris) -> tuple:
    """The water's surface made a body down to the ground under it (0.98.0, Fen 261220: water cut by a section
    "should have the translucent texture at the section cut so it looks like water")."""
    verts = np.asarray(verts, float)
    if g is None or not len(tris):
        return verts, np.asarray(tris)
    ground = _bilinear(g, verts[:, :2])
    ground = np.where(np.isfinite(ground), ground, verts[:, 2])
    return slab(verts, tris, ground - 1e-3)


def slab(verts, tris, bottom) -> tuple:
    """A surface mesh (verts (n, 3), tris (m, 3)) made a closed solid down to bottom (n heights): its top, its
    bottom turned over, and a side along every edge only one triangle has (0.98.0: what a section cuts shows a face,
    Fen 261220: "at the cut edge it should have its texture not be empty"). (verts (2n, 3), tris)."""
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    n = len(verts)
    if not len(tris):
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    a, b, c = verts[tris[:, 0], :2], verts[tris[:, 1], :2], verts[tris[:, 2], :2]
    cw = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) < 0
    tris = np.where(cw[:, None], tris[:, ::-1], tris)  # (the top faces up)
    low = verts.copy()
    low[:, 2] = np.minimum(np.asarray(bottom, float), verts[:, 2])
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    key = np.sort(e, axis=1)
    _u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    edge = e[cnt[inv.ravel()] == 1]  # (in the triangles' own order: the side faces outwards)
    a, b = edge[:, 0], edge[:, 1]
    sides = np.concatenate([np.stack([b, a, a + n], 1), np.stack([b, a + n, b + n], 1)])
    out = np.concatenate([tris, tris[:, ::-1] + n, sides])
    return np.vstack([verts, low]), out.astype(np.int64)


# ---------------------------------------------------------------------------- one water surface (0.101.0)
# Fen 261220: "The quality of the meshes is strange. Its like there are two types, one that fills and one that flows
# and they dont match. And the one that flows doesnt seem responsive to whats around it, its just like a tub. Any way
# to keep pushing this so its responsive and all one cohesive mesh? ... the shape expands and contracts dynamically to
# meet the terrain like water would". The water is now one level a cell over the ground's grid: a pond's (and a low
# spot's) flat, a flow's sloping down its way, each station's the depth that carries its peak (Manning, as before);
# a flow's water reaches out from its way only over ground lower than its level there and joined to it (it widens
# in a hollow, narrows between banks). The surface is made once from the levels, cut where each meets the ground.


TAPER = 1.0  # (0.102.0) past a flow's width its water comes down this much a foot out, to meet the ground
PATH_DEPTH_FT = 0.05  # (0.102.0) the cells a flow's way runs through hold at least this much (the flow unbroken)


def level_field(project, w: Water, hidden=(), reach: bool = False) -> tuple:
    """(level (ny, nx) local, nan where dry; source (ny, nx) int, -1 dry; [(name, peak cu ft/s for a channel, else
    None)]) for a Water; reach: and (ny, nx) the level each water would have where it is dry nearby (nan beyond), so
    its edge is cut where that level meets the ground (0.102.0).

    0.102.0 (Fen 261220: "edges are blocky where it flows ... smooth ... gaps"): a flow's level read along its way
    (each cell's point on it), not from its nearest station (steps between stations); past its width it comes down
    TAPER to the ground, so it ends where the ground rises to it, not at a corridor's edge cell by cell; the cells
    its way runs through hold PATH_DEPTH_FT at least (a steep drop between stations left them dry: a gap)."""
    g = w.grid
    ny, nx = g.shape
    z = g.z.ravel()
    lev = np.full(ny * nx, np.nan)
    near = np.full(ny * nx, np.nan)
    src = np.full(ny * nx, -1, np.int64)
    names = []

    def put(idx, h, k):
        idx = np.asarray(idx, np.int64)
        h = np.broadcast_to(np.asarray(h, float), idx.shape)
        ok = np.isfinite(z[idx]) & (z[idx] < h) & ~(np.isfinite(lev[idx]) & (lev[idx] >= h))
        lev[idx[ok]] = h[ok]
        src[idx[ok]] = k

    def reaches(idx, h):
        idx = np.asarray(idx, np.int64)
        h = np.broadcast_to(np.asarray(h, float), idx.shape)
        near[idx] = np.fmax(near[idx], h)

    for p in w.ponds:
        if p.id in hidden or p.polygon is None or p.polygon.is_empty or not math.isfinite(p.level):
            continue
        names.append((p.name, None))
        idx = g.inside(p.polygon.buffer(g.cell * 1.6))
        put(idx, p.level, len(names) - 1)
        reaches(g.inside(p.polygon.buffer(g.cell * 3.0)), p.level)
    for poly, zl in w.lows:
        if poly is None or poly.is_empty:
            continue
        names.append(("Low spot", None))
        put(g.inside(poly.buffer(g.cell * 1.6)), zl, len(names) - 1)
        reaches(g.inside(poly.buffer(g.cell * 3.0)), zl)
    ft = _ft(project)
    for f in w.flows:
        if f.source in hidden or len(f.line) < 2:
            continue
        xy, h, spread = channel(project, g, f, levels_only=True)
        ok = np.isfinite(h)
        if ok.sum() < 2:
            continue
        xy, h = xy[ok], h[ok]
        q = peak_cfs(project, f)
        names.append((f"Channel, {q:,.1f} cu ft/s at its peak", q))
        k = len(names) - 1
        way = shapely.LineString(xy)
        if way.length <= 0:
            continue
        along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
        cells = g.inside(way.buffer(spread + 3.0 * g.cell))
        if not len(cells):
            continue
        pts = shapely.points(g.centres(cells))
        at = shapely.line_locate_point(way, pts)
        off = shapely.distance(way, pts)
        hc = np.interp(at, along, h) - np.maximum(off - spread, 0.0) * TAPER
        # the cells its way runs through: never dry (a gap)
        dense = _smooth(xy, g.cell / 3.0)
        path = np.unique(g.index(dense))
        path = path[path >= 0]
        on_path = np.isin(cells, path)
        zc = z[cells]
        hc = np.where(on_path & np.isfinite(zc), np.maximum(hc, zc + PATH_DEPTH_FT * ft), hc)
        wet = np.zeros(ny * nx, bool)
        wet[cells[np.isfinite(zc) & (zc < hc)]] = True
        joined = np.zeros(ny * nx, bool)
        for sd in path:
            if wet[sd] and not joined[sd]:
                joined[_component(wet, int(sd), nx, ny)] = True
        level_at = np.full(ny * nx, np.nan)
        level_at[cells] = hc
        keep = np.flatnonzero(joined)
        put(keep, level_at[keep], k)
        reaches(cells, hc)
    if reach:
        return lev.reshape(ny, nx), src.reshape(ny, nx), names, near.reshape(ny, nx)
    return lev.reshape(ny, nx), src.reshape(ny, nx), names


def surface(g: Grid, lev: np.ndarray, near: np.ndarray | None = None) -> tuple:
    """The water over a level field as one mesh (verts (n, 3), tris (m, 3), each triangle's cell (m,)): the grid's
    cells as triangles, each at its level where wet, cut where the level meets the ground (the edge at the ground's
    own height there), so a pond's flat water runs on into its channel's sloping water as one surface. near
    (0.102.0, level_field's reach): the level a dry corner beside the water would have, so the edge is cut where
    that level meets the ground (along its contour), not halfway to the dry corner."""
    ny, nx = g.shape
    z = g.z.ravel()
    lv = lev.ravel()
    depth = np.where(np.isfinite(lv) & np.isfinite(z), lv - z, -np.inf)
    wet = depth > 0
    if near is not None:
        nv = near.ravel()
        dry_near = ~wet & np.isfinite(nv) & np.isfinite(z)
        depth = np.where(dry_near, np.minimum(nv - z, -1e-6), depth)
    if not wet.any():
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros(0, np.int64)
    w2 = wet.reshape(ny, nx)
    q = w2[:-1, :-1] | w2[1:, :-1] | w2[:-1, 1:] | w2[1:, 1:]
    ok2 = np.isfinite(g.z)
    q &= ok2[:-1, :-1] & ok2[1:, :-1] & ok2[:-1, 1:] & ok2[1:, 1:]
    r, c = np.nonzero(q)
    a = r * nx + c
    tris = np.concatenate([np.stack([a, a + 1, a + nx + 1], 1), np.stack([a, a + nx + 1, a + nx], 1)])
    xy = g.centres(np.arange(ny * nx))
    # a dry corner's own level: the ground (so a cut edge lies on it); a wet one: its water
    top = np.where(wet, lv, z)
    dt = depth[tris]
    n_wet = (dt > 0).sum(axis=1)
    pts, cell = [], []
    full = tris[n_wet == 3]
    if len(full):
        pts.append(np.concatenate([xy[full], top[full][:, :, None]], axis=2))
        cell.append(full[:, 0])
    for t in tris[(n_wet == 1) | (n_wet == 2)]:
        ring = []
        for i in range(3):
            j = (i + 1) % 3
            a_, b_ = t[i], t[j]
            if depth[a_] > 0:
                ring.append((*xy[a_], top[a_]))
            if (depth[a_] > 0) != (depth[b_] > 0):
                lo, hi = (a_, b_) if a_ < b_ else (b_, a_)  # (the same point from either side of the edge)
                da, db = depth[lo], depth[hi]
                da = da if np.isfinite(da) else -1.0
                db = db if np.isfinite(db) else -1.0
                fr = da / (da - db) if da != db else 0.5
                p_ = xy[lo] + fr * (xy[hi] - xy[lo])
                zz = z[lo] + fr * (z[hi] - z[lo])
                ring.append((*p_, zz))
        ring = np.asarray(ring, float)
        for m in range(1, len(ring) - 1):
            pts.append(np.array([[ring[0], ring[m], ring[m + 1]]]))
            cell.append(np.array([t[0]]))
    allp = np.concatenate(pts, axis=0).reshape(-1, 3)
    cells = np.concatenate(cell)
    key = np.round(allp, 5)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    tt = inv.reshape(-1, 3).astype(np.int64)
    good = (tt[:, 0] != tt[:, 1]) & (tt[:, 1] != tt[:, 2]) & (tt[:, 0] != tt[:, 2])
    return uniq, tt[good], cells[good]
