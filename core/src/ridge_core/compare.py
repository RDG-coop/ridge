"""Cut and fill shown against a chosen terrain (RDG request, 0.6.6).

The terrain being judged is always the active state's finished terrain (as last refreshed).
What it is compared with is chosen in the panel (RDG request 0.8.5): the starting or the
ending terrain of any phase, in the phases' order:

    "start:<phase id>"  that phase's starting terrain ("start" alone, from 0.8.4: this phase's)
    "<phase id>"        that phase's finished terrain (as its Base left it), earlier or later
    "survey"            the DEM (0.8.4 and earlier; no longer offered)

The default is the Existing phase's ending terrain (the current-conditions phase) for any other
phase, and its own starting terrain for that phase itself. The choice is a display setting held by the session,
not stored in the IFC. The IFC's earthworks elements stay per phase, against its start.
"""

from __future__ import annotations

import json

import numpy as np

from . import phases, terrain
from .naming import Names

CHANGE = 0.01  # smaller differences are rounding (coordinates are stored to 0.001)


STARTING, ENDING = "Starting Terrain", "Ending Terrain"


def choices(project, sid) -> list[tuple[str, str]]:
    """[(id, label)] for the "compare with" dropdown: the starting and the ending terrain of each
    phase, in the phases' order (RDG request 0.8.5). Ids: "start:<phase id>" and "<phase id>"."""
    out = []
    for p in phases.phases(project):
        out.append((f"start:{p['id']}", f"{p['name']}, {STARTING}"))
        out.append((p["id"], f"{p['name']}, {ENDING}"))
    return out


def default(project, sid) -> str:
    """The Existing phase's ending terrain; for the Existing phase itself, its own starting terrain."""
    pid = phases.phase_of_state(project, sid)
    cur = phases.current_conditions(project)
    return cur if cur != pid and any(p["id"] == cur for p in phases.phases(project)) else f"start:{pid}"


def resolve(project, sid, against) -> str:
    """A valid choice (falls back to the default when the chosen phase no longer exists). The
    ids of 0.8.4 and earlier, "start" (this phase's start) and "survey" (the DEM), still work."""
    ids = {i for i, _ in choices(project, sid)} | {"start", "survey"}
    return against if against in ids else default(project, sid)


def label(project, sid, against) -> str:
    against = resolve(project, sid, against)
    if against == "survey":
        return "DEM"
    if against == "start":
        against = f"start:{phases.phase_of_state(project, sid)}"
    return dict(choices(project, sid)).get(against, Names.layer("terrain:existing"))


def reference_view(project, sid, against) -> dict:
    """{tile key: element} of the terrain compared with."""
    against = resolve(project, sid, against)
    pid = phases.phase_of_state(project, sid)
    if against == "survey":
        return _survey_tiles(project)
    if against.startswith("start"):
        other = against.partition(":")[2] or pid
        # this phase's own start is that of the state shown; another phase's, that of its Base
        return terrain.terrain_view(project, sid if other == pid else phases.base_of(project, other), "EXISTING")
    return terrain.terrain_view(project, phases.base_of(project, against), "FINISHED")


def _survey_tiles(project) -> dict:
    out = {}
    for el in terrain.surfaces(project):
        key = terrain.tile_key(el)
        if key is not None and terrain.status_of(el) != "NEW":
            out[key] = el
    return out


def differing(project, sid, against):
    """(finished view, reference view, keys where the two differ)."""
    fin = terrain.terrain_view(project, sid, "FINISHED")
    ref = reference_view(project, sid, against)
    keys = {k for k in fin.keys() | ref.keys() if fin.get(k) and ref.get(k) and not terrain.same(fin[k], ref[k])}
    keys = {k for k in keys if terrain.status_of(fin[k]) == "NEW" or terrain.status_of(ref[k]) == "NEW"}
    return fin, ref, keys


def _points(el, grid):
    return (terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)).points


def _on_same_points(fin_el, ref_el, pf, pr, grid, on_finished=False):
    """The two tiles' heights on one set of points (the one with more points, normally the DEM
    grid of an ungraded tile): the other is sampled there (0.8.8: Exact meshes)."""
    from .sampling import TinSampler

    def tin(el):
        return terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)

    def sample(t, xy):
        """Heights at xy; a point a hair outside the tile (stored coordinates are rounded to
        0.001, 0.9.1) is taken at the tile's edge."""
        z = TinSampler(t).sample(xy)
        miss = ~np.isfinite(z)
        if miss.any():
            lo, hi = t.points[:, :2].min(axis=0), t.points[:, :2].max(axis=0)
            q = xy[miss]
            near = (q >= lo - 0.01).all(axis=1) & (q <= hi + 0.01).all(axis=1)
            idx = np.nonzero(miss)[0][near]
            if len(idx):
                z[idx] = TinSampler(t).sample(np.clip(xy[idx], lo + 1e-9, hi - 1e-9))
        return z

    if len(pr) >= len(pf) and not on_finished:
        z = sample(tin(fin_el), pr[:, :2])
        ok = np.isfinite(z)
        return np.column_stack([pr[ok, :2], z[ok]]), pr[ok]
    z = sample(tin(ref_el), pf[:, :2])
    if on_finished:  # one value per point of the finished tile, always (0.9.1: Blender's colours
        # failed with "index out of bounds" when edge points the reference doesn't reach were left out)
        z = np.where(np.isfinite(z), z, pf[:, 2])  # nothing to compare: no change there
        return pf, np.column_stack([pf[:, :2], z])
    ok = np.isfinite(z)
    return pf[ok], np.column_stack([pf[ok, :2], z[ok]])


def _same_xy(a, b) -> bool:
    return len(a) == len(b) and _regular(a) and np.allclose(a[:, :2], b[:, :2], atol=1e-6)


def _regular(pts) -> bool:
    """Whether points lie on a grid (every column at every row): a DEM tile's own."""
    if not len(pts):
        return False
    xs = np.unique(np.round(pts[:, 0], 4))
    ys = np.unique(np.round(pts[:, 1], 4))
    return len(xs) * len(ys) == len(pts)


def _on_cells(fin_el, ref_el, cells, grid):
    """Both tiles' heights at the survey's cells (those both reach)."""
    from .sampling import TinSampler

    def tin(el):
        return terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)

    xy = np.asarray(cells, float)[:, :2]
    zf, zr = TinSampler(tin(fin_el)).sample(xy), TinSampler(tin(ref_el)).sample(xy)
    ok = np.isfinite(zf) & np.isfinite(zr)
    return np.column_stack([xy[ok], zf[ok]]), np.column_stack([xy[ok], zr[ok]])


def _at_dem_cells(project, fin_el, ref_el, grid):
    """Both tiles' heights at every one of the DEM's cells inside the tile (as cut and fill per operation are
    measured, `earthworks.at_cells`), or None without a DEM's record. A tile meshed afresh differs from the one it
    came from within the mesh's tolerance everywhere: only the cells where the ground really changed (and two round
    them) are taken, as there."""
    from . import earthworks
    from .terrain_display import active

    def tin(el):
        return terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)

    try:
        noise = float((active(project).get("project") or {}).get("tolerance") or 0.0)
    except (TypeError, ValueError):
        noise = 0.0
    b, a = tin(ref_el), tin(fin_el)
    rb, ra = earthworks.at_cells(project, b, a, noise=noise)
    if rb is b:  # (no DEM's record: nothing to take the cells from)
        return None
    return ra.points, rb.points


def _survey_points(project, key, grid):
    """The survey's own cells of a tile (its points, (n, 3)), or None."""
    memo = project.cached("survey_tile_points", dict)
    if key not in memo:
        el = next((e for e in terrain.surfaces(project, "EXISTING") if terrain.tile_key(e) == key), None)
        memo[key] = None if el is None else (grid.full_res_tile(el) if grid is not None else
                                             terrain.read_surface(el)).points  # fmt: skip
    return memo[key]


def depths(project, sid, against, grid, keys=None, threshold: float = CHANGE, on_finished=False) -> dict:
    """{key: (points (n, 3) of the finished tile, dz (n,))}: finished minus reference, 0 where
    the change is below threshold (display; volumes use CHANGE, the rounding of stored
    coordinates). When the two tiles' points differ (an Exact mesh), both are taken on the denser
    one's points, or (on_finished, for coloring a mesh per vertex) on the finished tile's own."""
    fin, ref, diff = differing(project, sid, against)
    out = {}
    for k in diff if keys is None else set(keys) & diff:
        pf, pr = _points(fin[k], grid), _points(ref[k], grid)
        cells = None
        if not on_finished and not (_regular(pf) and _regular(pr)) and not _same_xy(pf, pr):
            # (0.65.0: a TIN's own triangles on both sides: both on the survey's cells of that tile, so each
            # height counts for one DEM cell)
            cells = _survey_points(project, k, grid)
        lattice = None
        if cells is not None and not _regular(cells):
            # (0.89.0, issue #68: with a TIN mesh the survey's stored tile holds a few of the DEM's cells, and each
            # was counted as one cell) every DEM cell inside the tile
            lattice = _at_dem_cells(project, fin[k], ref[k], grid)
        if lattice is not None:
            pf, pr = lattice
        elif cells is not None:
            pf, pr = _on_cells(fin[k], ref[k], cells, grid)
        elif len(pf) != len(pr) or not np.allclose(pf[:, :2], pr[:, :2], atol=1e-6):
            # different points (an Exact mesh, a TIN): both on the denser one's points (the DEM grid)
            pf, pr = _on_same_points(fin[k], ref[k], pf, pr, grid, on_finished)
        d = pf[:, 2] - pr[:, 2]
        d[np.abs(d) < max(threshold, CHANGE)] = 0.0
        out[k] = (pf, d)
    return out


_VOL: dict = {}


def sampler(project, sid, against, grid, finished=False):
    """Heights at points (local z), read as the analyses read them: the reference terrain's tiles
    (or, finished, this state's), each at its full resolution (an ungraded tile at the DEM's own
    cells, not its stored coarse copy). NaN where the view has no tile."""
    from .sampling import GradeSampler, TinSampler

    view = terrain.terrain_view(project, sid, "FINISHED") if finished else reference_view(project, sid, against)

    class ViewSampler(GradeSampler):
        def __init__(self):
            super().__init__(project, sid)
            self.view = view

        def _zones(self):
            return []  # (no stand-in outside the tiles: NaN there, as the analyses leave such cells out)

        def _tile(self, key):
            if key not in self._cache:
                el = self.view.get(key)
                if el is None:
                    self._cache[key] = None
                else:
                    t = terrain.read_surface(el) if terrain.status_of(el) == "NEW" else grid.full_res_tile(el)
                    self._cache[key] = TinSampler(t)
            return self._cache[key]

    return ViewSampler()


def cell_size(project, points=None) -> tuple:
    """(dx, dy) of one DEM cell in local units (from the DEM's record), else the points' usual
    spacing (the median gap, ignoring gaps under 0.01: two tiles' copies of one column)."""
    from . import survey

    r = survey.reference(project) or {}
    if r:
        gt = json.loads(r["GeoTransform"])
        return abs(gt[1]) / project.map_scale, abs(gt[5]) / project.map_scale
    out = []
    for c in (0, 1):
        v = np.unique(np.asarray(points, float)[:, c]) if points is not None and len(points) else np.zeros(0)
        g = np.diff(v)
        g = g[g > 0.01]
        out.append(float(np.median(g)) if len(g) else 1.0)
    return tuple(out)


def _cell_area(project, parts) -> float:
    """Area of one DEM cell (from the DEM's record, else from the tile points' spacing)."""
    from . import survey

    r = survey.reference(project) or {}
    if r:
        gt = json.loads(r["GeoTransform"])
        return abs(gt[1] * gt[5]) / project.map_scale**2  # in local units (0.11.1)
    if not parts:
        return 1.0
    pts = parts[0][0]
    xs, ys = np.unique(np.round(pts[:, 0], 6)), np.unique(np.round(pts[:, 1], 6))
    dx = float(np.min(np.diff(xs))) if len(xs) > 1 else 1.0
    dy = float(np.min(np.diff(ys))) if len(ys) > 1 else 1.0
    return dx * dy


def volumes(project, sid, against, grid) -> dict:
    """{"cut", "fill"} volumes (project units³, both positive) of the comparison, DEM-cell
    prisms, tile seams counted once. Memoised per terrain and choice."""
    fin, ref, diff = differing(project, sid, against)
    key = (
        id(project.model),
        resolve(project, sid, against),
        tuple(sorted((k, fin[k].id(), ref[k].id()) for k in diff)),
    )
    if key in _VOL:
        return _VOL[key]
    parts = list(depths(project, sid, against, grid).values())
    area = _cell_area(project, parts)
    cut = fill = 0.0
    if parts:
        xy = np.round(np.vstack([p[:, :2] for p, _ in parts]), 3)
        d = np.concatenate([d for _, d in parts])
        _, first = np.unique(xy, axis=0, return_index=True)  # tile seams once
        d = d[first]
        cut, fill = float(-d[d < 0].sum() * area), float(d[d > 0].sum() * area)
    while len(_VOL) >= 16:  # (several kept: switching states back and forth reuses them, Fen 261202)
        _VOL.pop(next(iter(_VOL)))
    _VOL[key] = {"cut": cut, "fill": fill}
    return _VOL[key]
