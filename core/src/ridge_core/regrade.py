"""Regrade: build each design state's terrain from its phase's operations.

    regrade(project, phase) -> for every state of the phase, rebuild its changed tiles

A phase's terrain is its starting terrain (the survey, or an earlier phase's finished
terrain) with the phase's operations applied in list order. What an operation does is up
to its kind (kinds.OperationKind: pads and TINs today); this module only runs them,
writes the tiles that changed and records cut and fill.

Regrading is incremental at the tile level: each proposed tile records a
content hash, and only tiles whose content changed are rewritten, so git sees
small diffs. A state whose operations are identical to its parent's inherits the
parent's terrain and stores nothing of its own. A state whose inputs are unchanged
since its last regrade (its fingerprint, kept on the state) is skipped without reading
any terrain.

Terrain groups are refreshed afterwards so that users of plain IFC software
can toggle existing / proposed for Base by selecting a group.
"""

from __future__ import annotations

import hashlib
import weakref

import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np
import shapely

from . import earthworks, kinds, log, operations, phases, states, terrain
from .progress import Progress
from .project import RidgeProject
from .pset_cache import cached_pset
from .util import fingerprint


def _tin_hash(tin) -> str:
    h = hashlib.sha1()
    h.update(np.round(tin.points, 6).tobytes())
    return h.hexdigest()[:16]


class StartingTerrain:
    """The starting terrain of a phase, for regrading: survey tile elements and, where an
    earlier phase in the start chain changed a tile, that phase's (Base) tile; full-resolution
    TINs (survey tiles from the source DEM when available)."""

    def __init__(self, project, pid=None):
        self.project = project
        self.size = terrain.tile_size(project)
        self.elements = project.cached(  # survey tiles are write-once
            "existing_tiles",
            lambda: {
                terrain.tile_key(e): e
                for e in terrain.surfaces(project, "EXISTING")
                if terrain.tile_key(e) is not None and states.is_standard(project, e)  # tiles, not zones
            },
        )
        self.overlay = {}
        if pid is not None:
            chain = phases.start_chain(project, pid)[1:]
            rank = {}
            for el in terrain.surfaces(project, "NEW"):
                pe = phases.phase_of(project, el) or "proposed"
                key = terrain.tile_key(el)
                if key is None or pe not in chain or not states.is_standard(project, el):
                    continue
                r = chain.index(pe)
                if key not in rank or r < rank[key]:
                    self.overlay[key], rank[key] = el, r
        self._grid = None  # opened only if a pad actually needs full-resolution terrain
        self._full = {}
        self._samplers = {}

    @property
    def grid(self):
        """The source DEM (opened only if a pad needs full-resolution terrain)."""
        if self._grid is None:
            from .survey import SurveyGrid

            self._grid = SurveyGrid(self.project)
        return self._grid

    def signature(self) -> str:
        over = sorted(
            (k, e.GlobalId, (cached_pset(e, "Ridge_Terrain") or {}).get("TileHash")) for k, e in self.overlay.items()
        )
        # (0.77.0: the project area's mesh: Grid grades from every DEM cell, a TIN from the stored tiles)
        from . import terrain_display

        # (0.77.0: the project area's mesh: Grid grades from every DEM cell, a TIN from the stored tiles; 0.79.0: the
        # mode's own settings, Draft's in Draft)
        return fingerprint(sorted(e.GlobalId for e in self.elements.values()), over,
                           terrain_display.grading_key(self.project))  # fmt: skip

    def zrange(self, key):
        """(min, max) elevation of a tile, local."""
        el = self.overlay.get(key, self.elements[key])
        p = cached_pset(el, "Ridge_Terrain") or {}
        if "ZMin" in p:
            return p["ZMin"], p["ZMax"]
        z = self.full(key).points[:, 2]
        return float(z.min()), float(z.max())

    def full(self, key):
        """The starting TIN for a tile: an earlier phase's, else the ground as Terrain Precision builds it. With the
        project area's Exact mesh Grid, every DEM cell (full resolution, from the DEM, else the IFC tile); with any
        other mesh, the stored existing tile itself (0.77.0, Fen 261216: the project area's precision "seems like
        [it's] been overridden": until 0.77 grading always started from the full DEM grid)."""
        if key not in self._full:
            if key in self.overlay:
                self._full[key] = terrain.read_surface(self.overlay[key])
            elif self.start_mesh == "grid":
                self._full[key] = self.grid.full_res_tile(self.elements[key])
            elif self.mode == "draft" and self.grid.available:  # (0.79.0: Draft's own mesh, made from the DEM)
                from .survey import tile_from_dem

                try:
                    self._full[key] = tile_from_dem(self.project, self.grid.reader, self.elements[key], self.settings)
                except Exception as e:  # (said: that tile from the stored ground)
                    from . import log

                    log.caught(e, f"Draft's ground for tile {key}")
                    self._full[key] = terrain.read_surface(self.elements[key])
            else:
                self._full[key] = terrain.read_surface(self.elements[key])
        return self._full[key]

    @property
    def mode(self) -> str:
        from . import terrain_display

        return terrain_display.terrain_mode(self.project)

    @property
    def settings(self) -> dict:
        """The project area's Terrain Precision for the mode in use (0.79.0: Draft grades from Draft's)."""
        if not hasattr(self, "_settings"):
            from . import terrain_display

            self._settings = dict(terrain_display.precision(self.project)[self.mode]["project"])
        return self._settings

    @property
    def start_mesh(self) -> str:
        return self.settings.get("mesh", "grid")

    def sampler(self, current: dict):
        """z(xy) of the terrain so far (current tiles over the start), for TIN boundaries."""
        from .sampling import TinSampler

        def z(xy):
            xy = np.atleast_2d(np.asarray(xy, float))
            out = np.full(len(xy), np.nan)
            keys = np.floor(xy / self.size).astype(np.int64)
            for key in set(map(tuple, keys)):
                sel = np.nonzero((keys[:, 0] == key[0]) & (keys[:, 1] == key[1]))[0]
                for k in [key] + [(key[0] + a, key[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]:
                    if k not in self.elements:
                        continue
                    tin = current.get(k)
                    sk = (k, id(tin))
                    if sk not in self._samplers:
                        self._samplers[sk] = TinSampler(tin if tin is not None else self.full(k))
                    todo = sel[np.isnan(out[sel])]
                    if not len(todo):
                        break
                    out[todo] = self._samplers[sk].sample(xy[todo])
            return out

        return z

    def cell_ground(self, current: dict | None = None):
        """A fast z(xy) of the terrain so far (current tiles over the start), bilinear between
        the DEM's cells (sampling.CellGround), or the triangle sampler when the project has no
        DEM record. Used by the rail preview (0.9.0)."""
        from .sampling import CellGround
        from .survey import reference

        ref = reference(self.project)
        if not ref or not self.size:
            return self.sampler(current or {})
        cur = current or {}

        oh = self.project.origin[2]

        def tile_of(key):
            if key in cur:
                return cur[key]
            if key not in self.elements:
                return None
            if (
                key not in self.overlay
                and key not in self._full
                and self.start_mesh == "grid"
                and self.grid.available
            ):
                p = cached_pset(self.elements[key], "Ridge_Terrain") or {}
                if "BlockCol" in p:  # straight from the DEM, already on its cells
                    zb = self.grid.reader.read(p["BlockCol"], p["BlockRow"], p["BlockCols"], p["BlockRows"])
                    return int(p["BlockCol"]), int(p["BlockRow"]), np.asarray(zb, float) - oh
            return self.full(key)

        return CellGround(self.project, ref, self.size, tile_of)

    def cell_area(self) -> float:
        """Area of one DEM cell in project units squared (vertices are cell centers)."""
        import json

        from .survey import reference

        ref = reference(self.project)
        if ref:
            gt = json.loads(ref["GeoTransform"])
            return abs(gt[1] * gt[5]) / self.project.map_scale**2  # in local units (0.11.1)
        pts = self.full(next(iter(self.elements))).points if self.elements else np.zeros((2, 3))
        xs, ys = np.unique(np.round(pts[:, 0], 6)), np.unique(np.round(pts[:, 1], 6))
        dx = float(np.min(np.diff(xs))) if len(xs) > 1 else 1.0
        dy = float(np.min(np.diff(ys))) if len(ys) > 1 else 1.0
        return dx * dy

    def box(self, key):
        """A tile's footprint, slightly enlarged to include its edge vertices."""
        i, j = key
        m = 0.05 * self.size  # tiles extend half a DEM cell past their nominal square
        return shapely.box(i * self.size - m, j * self.size - m, (i + 1) * self.size + m, (j + 1) * self.size + m)


def _operations_signature(project, sid):
    """Fingerprint of everything sid's operations contribute to its terrain."""
    return fingerprint(operations.signature(project, sid))


RESULTS_KEPT = 48  # operation results remembered per project (each a few changed tiles)


class RegradeRun:
    """One state's terrain being rebuilt: what each operation's apply() works with.

    The terrain so far is the starting terrain with the tiles replaced by earlier operations
    in the list. An operation reads tiles with before(key) and puts changed ones back with
    replace(key, tin).

    Everything an operation does through the run (tiles replaced, what it recorded, any
    follow-up registered with also()) is noted as that operation's *result*, so the regrade
    can remember it and replay it instead of running the operation again (see _compute)."""

    def __init__(self, project, sid, start: StartingTerrain):
        self.project, self.sid, self.start = project, sid, start
        self.current: dict = {}  # {(i, j): Tin} replaced so far
        self.touched: set = set()
        self.changes: dict = {}  # {operation element: [(before, after) per tile]} for cut and fill
        # {operation element: [(key, the tile before it, the tile as it left it)]}: the terrain's own meshes, step
        # by step (0.56.2: a retaining wall takes an operation's work out of the ground from these, exactly)
        self.steps: dict = {}
        self.regions: dict = {}  # {operation element: the ground it shapes} (0.79.0: its cut and fill measured there)
        self.step = Progress.of(None)  # progress within the operation being applied
        self.name = ""  # "<kind>: <name> (2 of 5)", for progress texts
        self._result = None  # the result being noted for the operation now running

    def keys(self):
        """Every full-accuracy tile of the starting terrain."""
        return self.start.elements

    def before(self, key):
        """The tile as it is so far (after the operations above this one)."""
        return self.current.get(key) or self.start.full(key)

    def replace(self, key, tin, source=None, before=None, recorded=None) -> None:
        """Put a changed tile back. source (the operation's element) records the change for
        that operation's cut and fill; before is the tile it was made from. recorded: the change
        as counted for cut and fill when tin's points aren't before's (an Exact mesh: the tile's
        own grid points re-heighted to the same design, so volumes are per DEM cell as always)."""
        if source is not None and before is None:
            before = self.before(key)
        if source is not None:
            self.changes.setdefault(source, []).append((before, recorded if recorded is not None else tin))
            self.steps.setdefault(source, []).append((key, before, tin))
        if self._result is not None:
            self._result["tiles"].append((key, tin, source is not None, before, recorded))
        self.current[key] = tin
        self.touched.add(key)

    def sampler(self):
        """z(xy) of the terrain so far."""
        return self.start.sampler(self.current)

    def record(self, el, **info) -> None:
        """Remember something about this run of an operation (report, domain ...) for the panel."""
        operations.record(self.project, el, **info)
        if self._result is not None:
            self._result["info"].update(info)

    def where(self, el, region) -> None:
        """The ground el shapes (shapely, local): its cut and fill on a TIN start are measured there only (0.79.0).
        Kept with its result, so a replay measures the same."""
        if region is None or region.is_empty:
            return
        self.regions[el] = region if el not in self.regions else self.regions[el].union(region)
        if self._result is not None:
            self._result["region"] = self.regions[el]

    def also(self, follow_up, saved=None) -> None:
        """Do something beside changing tiles (say, store the outline a TIN used), now and
        again whenever this operation's result is replayed instead of recomputed. saved: the same as data,
        [name, *args] of a follow-up registered in opresults.ALSO, so the result can be kept on disk (0.104.1)."""
        follow_up()
        if self._result is not None:
            self._result["also"].append(follow_up)
            self._result["saved"].append(saved)

    def result(self) -> dict:
        return {k: self.current[k] for k in self.touched}

    # -- remembering and replaying one operation's result

    def _begin(self) -> None:
        self._result = {"tiles": [], "info": {}, "also": [], "saved": []}

    def _end(self) -> dict:
        result, self._result = self._result, None
        return result

    def _replay(self, el, result) -> None:
        for key, tin, counted, before, recorded in result["tiles"]:
            self.replace(key, tin, source=el if counted else None, before=before, recorded=recorded)
        if result.get("region") is not None:
            self.regions[el] = result["region"]
        if result["info"]:
            operations.record(self.project, el, **result["info"])
        for follow_up in result["also"]:
            follow_up()


def _remembered(project) -> dict:
    """{chain fingerprint: an operation's result} for this project's model (in memory; on disk too: opresults)."""
    from collections import OrderedDict

    return project.cached("operation_results", OrderedDict)


def _compute(project, sid, existing: StartingTerrain, progress=None):
    """Proposed tiles {(i, j): Tin} from sid's operations in order, plus each operation's
    changes {element: [(before, after) per tile]} for cut and fill. Each operation is applied
    by its kind (kinds.OperationKind.apply); only tiles an operation can reach are read.

    **An operation whose inputs haven't changed isn't run again** (0.8.1). What an operation
    produces depends only on the terrain it starts from and on its own signature, so each
    result is remembered under a fingerprint of exactly that: the starting terrain, then every
    operation above it in the list, then itself. Switching a pad off no longer rebuilds the
    TIN above it; changing the TIN still rebuilds everything below it, as it must. (0.104.1: also kept on disk, so
    the first Refresh after opening a project replays them too: opresults.)"""
    import time

    progress = Progress.of(progress)
    run = RegradeRun(project, sid, existing)
    from . import opresults

    remembered = _remembered(project)
    salt = None  # (what a result kept on disk also depends on: worked out when first needed)
    chain = fingerprint(GRADING_VERSION, existing.signature())
    ops = operations.operations(project, sid)
    for i, op in enumerate(ops):
        kind = kinds.operation(op)
        run.name = f"{kind.key}: {op.Name or ''} ({i + 1} of {len(ops)})"
        progress(i / max(len(ops), 1), run.name)
        run.step = progress.part(i / max(len(ops), 1), (i + 1) / max(len(ops), 1))
        on = operations.enabled(project, op, sid)
        chain = fingerprint(chain, op.GlobalId, kind.key, on, kind.signature(project, op, sid) if on else None)
        if not on:
            operations.record(project, op, seconds=0.0, error=None, off=True)
            continue
        t0 = time.perf_counter()
        known = remembered.get(chain)
        if known is None:  # (0.104.1: kept on disk by an earlier session)
            if salt is None:
                salt = opresults.salt(project)
            known = opresults.load(project, chain, salt)
            if known is not None:
                remembered[chain] = known
        if known is not None:
            remembered.move_to_end(chain)
            run._replay(op, known)
            operations.record(project, op, error=None, seconds=time.perf_counter() - t0, off=False, reused=True)
            continue
        run._begin()
        log.started(f"grading {getattr(op, 'Name', None) or 'an operation'} ({type(kind).__name__})")
        try:
            kind.apply(run, op)
            operations.record(project, op, error=None)
            remembered[chain] = run._end()
            if salt is None:
                salt = opresults.salt(project)
            opresults.save(project, chain, salt, remembered[chain])
            while len(remembered) > RESULTS_KEPT:
                remembered.popitem(last=False)
        except kinds.OperationError as e:  # said on that operation in the panel; the rest still run
            run._end()  # a failed operation is tried again next time, never replayed
            operations.record(project, op, error=str(e), report=None)
        operations.record(project, op, seconds=time.perf_counter() - t0, off=False, reused=False)
    _run_passes(run, progress)
    return run.result(), run.changes, run.steps, run.regions


# ---- the passes after a phase's operations (0.105.9, the outside review of 0.102.0's R7): each a registered kind
# with its own key, run in the order registered, its report kept for the panel. A new pass is a Pass registered here,
# never an `if` in _compute.


class Pass:
    """A pass over a phase's graded tiles after its operations. key: its name (its report kept under it); applies:
    whether it runs for this project now; apply(run): changes the run's tiles, returns its report; signature(project,
    sid): what of the project it reads that the operations' signatures don't (None: nothing more); message: what the
    progress says while it runs ("" nothing)."""

    key = ""
    message = ""

    def applies(self, project) -> bool:
        return True

    def apply(self, run):
        raise NotImplementedError

    def signature(self, project, sid):
        return None


class PavingHolds(Pass):
    """0.89.0: paving graded over by a later operation: said, and held where it is set to (pavinghold.py)."""

    key = "paving_holds"

    def apply(self, run):
        from . import pavinghold

        return pavinghold.apply(run)

    def signature(self, project, sid):
        from . import pavinghold

        held = pavinghold.signature(project, sid)  # (the fingerprint as it was while no paving holds its ground)
        return ["paving holds its ground", held] if held else None


class HardscapeEdges(Pass):
    """0.80.0: every hardscape's outline cut into the ground as a break line (_hardscape_breaks)."""

    key = "hardscape_edges"

    def apply(self, run):
        return _hardscape_breaks(run)


class Finish(Pass):
    """0.85.0: the last pass, the graded ground meshed once (finish.py), when Terrain Precision's Graded ground
    asks."""

    key = "finish"
    message = "Meshing the graded ground once"

    def applies(self, project) -> bool:
        from . import terrain_display

        return terrain_display.graded_ground(project) != "operations"

    def apply(self, run):
        from . import finish

        return finish.apply(run)


PASSES: list[Pass] = []


def register_pass(p: Pass) -> Pass:
    """A pass added to the end of the order (its key unique)."""
    if any(q.key == p.key for q in PASSES):
        raise ValueError(f"A pass {p.key!r} is registered already")
    PASSES.append(p)
    return p


for _p in (PavingHolds(), HardscapeEdges(), Finish()):
    register_pass(_p)


# {project: {sid: {pass key: its report}}} of the last regrade (for the panel's notes). 0.104.0 (the outside review of
# 0.102.0): held by the project itself, weakly: it goes with the project, and never answers for another one that
# Python gave the same id (it was keyed by id(project))
LAST_PASSES = weakref.WeakKeyDictionary()


def _run_passes(run, progress) -> None:
    kept = LAST_PASSES.setdefault(run.project, {}).setdefault(run.sid, {})
    for p in PASSES:
        if not p.applies(run.project):
            kept.pop(p.key, None)
            continue
        if p.message:
            progress(1.0, p.message)
        log.started(f"after the operations: {p.key}")
        kept[p.key] = p.apply(run)


def last_pass(project, sid, key):
    """What pass `key` did at the last regrade of state sid of this project (None: it did not run, or nothing yet)."""
    return LAST_PASSES.get(project, {}).get(sid, {}).get(key)


def last_finish(project, sid):
    """What the finish did at the last regrade of state sid of this project (None: nothing yet)."""
    return last_pass(project, sid, "finish")


def _hardscape_breaks(run) -> int:
    """Every hardscape's outline cut into the ground as a break line, at the ground's own heights (0.80.0, Fen 261216:
    "when a hardscape is added ... its edges are break lines right?"; "Yes, ok re 3 please do that"): the ground
    meets its edges exactly, and no triangle of it runs under a hardscape's edge. Returns how many tiles."""
    from types import SimpleNamespace

    from . import hardscape, log, rails

    project, sid = run.project, run.sid
    if not hardscape.elements(project, sid):
        return 0
    grade = SimpleNamespace(sample=run.sampler())
    lines = []
    for _el, poly in hardscape.footprints(project, sid, grade):
        if poly is not None and not poly.is_empty:
            lines += [g for g in shapely.get_parts(poly.boundary) if g.length > 1e-6]
    if not lines:
        return 0
    whole = shapely.union_all(lines)
    # (not across a retaining wall's own ground: its faces stand all but upright there, and a point put on one takes
    # the top's height or the foot's; on Site A 250 more slivers and twice the steep triangles by the wall)
    from . import wallop

    walls = [g for op, g in run.regions.items() if wallop.is_wall(op)]
    if walls:
        whole = whole.difference(shapely.union_all(walls).buffer(1.0 * 0.3048 / project.length_unit.metres))
        lines = [g for g in shapely.get_parts(whole) if g.geom_type == "LineString" and g.length > 1e-6]
        if not lines:
            return 0
    n = 0
    for key in run.keys():
        if not whole.intersects(run.start.box(key)):
            continue
        before = run.before(key)
        bxy = before.points[:, :2]
        box = shapely.box(*bxy.min(axis=0), *bxy.max(axis=0))  # (the tile's own square, from its points)
        try:
            tile = rails.drape_lines(before, box, lines)
        except Exception as e:  # never silently: that tile as it was
            log.caught(e, f"hardscape edges cut into tile {key}")
            continue
        if tile is not None:
            run.replace(key, tile)
            n += 1
    return n


def _own_earthworks(project, sid) -> list:
    pid = phases.phase_of_state(project, sid)
    mine = [e for e in earthworks.elements(project) if (phases.phase_of(project, e) or "proposed") == pid]
    if states.is_base(project, sid):
        return [e for e in mine if states.is_standard(project, e)]
    return [e for e in mine if states.exists_only_in(project, e, sid)]


def _write_earthworks(project, sid, changes, existing, steps=None, regions=None):
    """Each operation's cut and fill in this state. 0.60.0 (Fen 261213: "Cut and fill (earthworks) written per
    operation"): an operation whose changes are as they were keeps its earthworks (their key: earthworks.change_key);
    only the others' are written again, and those of operations that change nothing now are removed. Until then
    every earthwork of the state was removed and written again at every regrade."""
    from .terrain_display import terrain_mode

    draft = terrain_mode(project) == "draft"  # Fen 0.9.0: Draft records volumes, not the 3D cut and fill bodies
    area = existing.cell_area()
    wanted = {}
    # (0.77.0: TIN ground: volumes measured at every DEM cell. 0.79.0: always: a phase that starts from an earlier
    # phase's graded ground starts from its TIN whatever the mesh, and on Site A Proposed counted only that
    # TIN's few points, the Pickleball Area 0 and 25 cu ft for about 1,200 and 600)
    lattice = existing.grid.available
    # (0.79.0: and from the DEM where an operation changed ground nothing graded before it)
    starts = {id(t) for k, t in existing._full.items() if k not in existing.overlay} if lattice else set()
    dem = existing.grid if lattice and existing.grid.available else None
    # (0.79.0, measured on Site A: a TIN start gave 5,810 cu ft against the grid's 3,158, the ground the same) a
    # TIN tile graded is triangulated afresh: its heights shift everywhere, most along the break lines of a TIN graded
    # before it. Each operation is measured on the tile it really made, only on the ground it shapes (its footprint,
    # RegradeRun.where); one that gives none, where it changed the ground by more than the mesh's tolerance
    try:
        noise = float(existing.settings.get("tolerance") or 0.0) if lattice else 0.0
    except (TypeError, ValueError):
        noise = 0.0

    def measured(b, a, region):
        if not lattice:
            return b, a
        return earthworks.at_cells(project, b, a, dem if id(b) in starts else None, noise=noise, region=region)

    for pad, pairs in changes.items():
        made = [(b, a) for _k, b, a in (steps or {}).get(pad, ())] if lattice and steps else pairs
        region = (regions or {}).get(pad)
        xy, dz = earthworks.dedupe([earthworks.changes(*measured(b, a, region)) for b, a in made])
        tin_pairs = None if draft else pairs
        wanted[pad.GlobalId] = (pad, xy, dz, tin_pairs, earthworks.change_key(xy, dz, tin_pairs))
    own = {}
    for el in _own_earthworks(project, sid):
        own.setdefault((cached_pset(el, "Ridge_Earthworks") or {}).get("Source"), []).append(el)
    kept = set()
    for source, els in own.items():
        w = wanted.get(source)
        if w is not None and all(earthworks.key_of(e) == w[4] for e in els):
            kept.add(source)
            continue
        for el in els:
            _remove(project, el)
    if not states.is_base(project, sid):  # this state shows only its own earthworks
        for el in earthworks.elements(project):
            if states.visible(project, el, sid) and not states.exists_only_in(project, el, sid):
                states.set_override(project, el, sid, vis=False)
    for source, (pad, xy, dz, tin_pairs, key) in wanted.items():
        if source not in kept:
            earthworks.write(project, pad, xy, dz, area, sid, tin_pairs=tin_pairs, key=key)
    return len(wanted) - len(kept)


def _phase_tiles(project, pid):
    return [e for e in terrain.surfaces(project, "NEW") if (phases.phase_of(project, e) or "proposed") == pid]


def _own_new_tiles(project, sid) -> dict:
    """Proposed tiles that belong to state sid itself (not inherited)."""
    out = {}
    for el in _phase_tiles(project, phases.phase_of_state(project, sid)):
        if states.is_base(project, sid):
            if states.is_standard(project, el):
                out[terrain.tile_key(el)] = el
        elif states.exists_only_in(project, el, sid):
            out[terrain.tile_key(el)] = el
    return out


def _remove(project, el):
    phases.remove_element(project, el)


def _regrade_state(project, sid, existing, size, progress=None) -> dict:
    progress = Progress.of(progress)

    reg = {s["id"]: s for s in states.states(project)}
    parent = reg[sid]["parent"]
    pid = phases.phase_of_state(project, sid)
    own = _own_new_tiles(project, sid)
    stats = {"written": 0, "kept": 0, "removed": 0}

    if parent is not None and _operations_signature(project, sid) == _operations_signature(project, parent):
        # inherit the parent's terrain and earthworks: drop anything of our own
        for el in list(own.values()) + _own_earthworks(project, sid):
            _remove(project, el)
            stats["removed"] += 1
        for el in _phase_tiles(project, pid) + earthworks.elements(project):
            states.drop_state(project, el, sid, having="vis")
        return stats

    target, changes, steps, regions = _compute(project, sid, existing, progress=progress.part(0, 0.7))
    progress(0.7, "Recording cut and fill")
    _write_earthworks(project, sid, changes, existing, steps, regions)
    if not states.is_base(project, sid):
        # hide every inherited tile of this phase; this state shows only its own
        for el in _phase_tiles(project, pid):
            if el not in own.values() and states.visible(project, el, sid):
                states.set_override(project, el, sid, vis=False)
    for key, el in own.items():
        if key not in target:
            _remove(project, el)
            stats["removed"] += 1
    write = progress.part(0.75, 1.0)
    from .terrain_display import terrain_mode

    quality = terrain_mode(project)  # graded tiles made in Draft are marked so (Fen 0.9.0)
    for n, (key, tin) in enumerate(target.items()):
        if n % 10 == 0:
            write(n / max(len(target), 1), f"Writing terrain tiles ({n} of {len(target)})")
        h = _tin_hash(tin)
        el = own.get(key)
        known = (cached_pset(el, "Ridge_Terrain") or {}) if el is not None else {}
        if el is not None and known.get("TileHash") == h:
            stats["kept"] += 1
            if known.get("Quality", "exact") != quality:
                project.set_pset(el, "Ridge_Terrain", {"Quality": quality})
            continue
        if el is not None:
            _remove(project, el)
        new = terrain.write_tile(project, key, tin, "NEW", size, state_id=sid)
        z = tin.points[:, 2]
        project.set_pset(new, "Ridge_Terrain", {"TileHash": h, "ZMin": float(z.min()), "ZMax": float(z.max()),
                                                "Quality": quality})  # fmt: skip
        stats["written"] += 1
    return stats


# Bumped when grading itself changes so every state is rebuilt once at its next Refresh, and no
# remembered operation result is replayed (2: 0.18.5, tile edges without fins or steps, Fen 261130)
GRADING_VERSION = 4  # (3: 0.67.0, an Area's inside triangles kept in its mesh, a TIN's lines noded; 4: 0.72.0, an
# Area's inside triangulated on its own points only)


def _inputs_signature(project, sid, existing_sig) -> str:
    """Everything a state's terrain depends on: its operations, its parent's operations
    (inheritance), the starting terrain, its own tiles, and what the passes read."""
    parent = {s["id"]: s["parent"] for s in states.states(project)}[sid]
    parts = [
        GRADING_VERSION,
        existing_sig,
        _operations_signature(project, sid),
        _operations_signature(project, parent) if parent else None,
        sorted(e.GlobalId for e in _own_new_tiles(project, sid).values()),
    ]
    for p in PASSES:  # (0.105.9: each pass's own; 0.89.0's paving hold the only one so far, as it was)
        sig = p.signature(project, sid)
        if sig is not None:
            parts.append(sig)
    return fingerprint(*parts)


def _cover_operations(project, pids=None):
    """Grading needs full-resolution tiles: grow the project area to cover each operation's reach."""
    from . import zones
    from .sampling import GradeSampler

    if not zones.zone_surfaces(project):
        return
    grade, need = GradeSampler(project), []
    if zones.get(project)["auto"]:  # (an automatic area fits every phase's operations, not only these)
        pids = None
    pids = pids or [p["id"] for p in phases.phases(project)]
    for pid in pids:
        for sid in [s["id"] for s in phases.states_of(project, pid)]:
            for op in operations.operations(project, sid):
                area = kinds.operation(op).reach(project, op, sid, grade)
                if area is not None:
                    need.append(area)
    how = zones.follow_operations(project, need)  # (picked: grows to cover them; automatic: follows them)
    if how:
        project.op_info["_project_area"] = how


def _cover_key(project) -> str:
    """What the project area's fit depends on: every state's operations and the area's settings."""
    from . import zones

    ops = [(s["id"], _operations_signature(project, s["id"])) for s in states.states(project)]
    return fingerprint(sorted(ops), repr(sorted(zones.get(project).items(), key=lambda kv: kv[0])))


def _cover_if_changed(project, pids=None) -> bool:
    """Fit the project area to the operations only when an operation or the area's settings
    changed (0.23.2, review 261204: working out each TIN's reach took 3 of an unchanged Refresh's
    3.4 s on Site B, before the check that found nothing to do). The first Refresh after
    opening fits it only if some phase's terrain is out of date: an up-to-date file was fitted
    when it was last refreshed. Returns whether it was fitted."""
    key, seen = _cover_key(project), project.recall("covered")
    if seen == key or (seen is None and not _stale(project)):
        project.keep("covered", key)
        return False
    project.op_info.pop("_project_area", None)
    _cover_operations(project, pids)
    if project.op_info.get("_project_area"):
        # the area moved: fitted again at the next Refresh too (an automatic area settles over two,
        # the ground it left being rebuilt in between), and remembered once a fit changes nothing
        project.forget("covered")
        project.keep("covered", "")
    else:
        project.keep("covered", _cover_key(project))
    return True


def _phase_order(project, pid) -> list[str]:
    reg = states.states(project)
    order = []

    def visit(sid):
        order.append(sid)
        for s in reg:
            if s["parent"] == sid:
                visit(s["id"])

    visit(phases.base_of(project, pid))
    return order


def regrade(project: RidgeProject, phase: str | None = None, upstream: str | None = None, progress=None) -> dict:
    """Rebuild terrain from the operations of one phase (or every phase, in order).

    upstream: "previous" also rebuilds the phase this one starts from first; "all" rebuilds
    the whole start chain back to the survey; "later" rebuilds this phase and then every
    phase built on it, in order. Otherwise later phases are not touched: they show as out of
    date (see stale) until refreshed themselves.

    States whose inputs are unchanged since their last regrade are skipped without reading
    any terrain, so Refresh is fast when only plants moved."""
    progress = Progress.of(progress)
    if phase is None:
        todo = [p["id"] for p in phases.phases(project)]
    else:
        chain = phases.start_chain(project, phase)
        extra = chain[1:2] if upstream == "previous" else chain[1:] if upstream == "all" else []
        todo = list(reversed(extra)) + [phase]
        if upstream == "later":
            todo += [p["id"] for p in phases.phases(project) if p["id"] in phases.later_phases(project, phase)]
    progress(0.0, "Checking what changed")
    _cover_if_changed(project, todo)
    size = terrain.tile_size(project)
    stored = _stored_signatures(project)
    report = {}
    changed = False
    names = {s["id"]: s["name"] for s in states.states(project)}
    jobs = [(pid, sid) for pid in todo for sid in _phase_order(project, pid)]
    existing_of = {}
    for part, (pid, sid) in progress.part(0.02, 1.0).each(
        jobs,
        lambda j, i, n: (
            f"Rebuilding terrain: {phases.phase(project, j[0])['name']}, {names.get(j[1], j[1])}"
            + (f" ({i + 1} of {n})" if n > 1 else "")
        ),
    ):
        if pid not in existing_of:
            existing_of[pid] = StartingTerrain(project, pid)
        existing = existing_of[pid]
        start_sig = existing.signature()
        sig = _inputs_signature(project, sid, start_sig)
        if stored.get(sid) == sig:
            report[sid] = {"written": 0, "kept": 0, "removed": 0, "skipped": True}
            continue
        from . import operations, sources

        try:
            sources.require_dem(project)  # never rebuild terrain from anything but the survey
        except sources.SourceMissing:
            # 0.105.16 (Fen 261222, Site E: a clearing moved in a second design state, and Refresh stopped for a DEM
            # that is not on that computer): a state with no terrain operation switched on has nothing to rebuild
            # (its ground is the starting ground). Left as it is, and asked again once it has an operation.
            if any(operations.enabled(project, op, sid) for op in operations.operations(project, sid)):
                raise
            report[sid] = {"written": 0, "kept": 0, "removed": 0, "skipped": True}
            # 0.105.24 (Fen 261222: "my file keeps saying refresh is needed, but when I refresh is says nothing needs
            # refreshed"): left as it is, and so dealt with: without this its phase stayed "out of date" at every
            # Refresh for as long as the DEM was away, and each Refresh truthfully said nothing changed
            stored[sid] = sig
            continue
        report[sid] = _regrade_state(project, sid, existing, size, progress=part)
        stored[sid] = _inputs_signature(project, sid, start_sig)
        changed = True
    _save_signatures(project, stored)
    project.forget("stale")
    if changed:
        update_terrain_groups(project)
    return report


def _stale_cached(project, max_age: float = 30.0) -> tuple[list[str], list[str]]:
    import time

    when, pids, sids = project.cached("stale", lambda: (time.monotonic(), *_stale_info(project)))
    if time.monotonic() - when >= max_age:
        project.forget("stale")
        when, pids, sids = project.cached("stale", lambda: (time.monotonic(), *_stale_info(project)))
    return pids, sids


def stale(project, max_age: float = 30.0) -> list[str]:
    """Phases whose terrain is out of date (operations or starting terrain changed since
    their last refresh). Remembered for max_age seconds (panels ask on every redraw); a
    regrade, a phase change or an operation setting forgets it at once."""
    return list(_stale_cached(project, max_age)[0])


def stale_states(project, max_age: float = 30.0) -> list[str]:
    """Design state IDs (phase Bases and iterations) whose terrain is out of date."""
    return list(_stale_cached(project, max_age)[1])


def _stale(project) -> list[str]:
    return _stale_info(project)[0]


def _stale_info(project) -> tuple[list[str], list[str]]:
    stored = _stored_signatures(project)
    out_pids = []
    out_sids = []
    for p in phases.phases(project):
        existing = StartingTerrain(project, p["id"])
        sig = existing.signature()
        pid_stale = False
        for sid in _phase_order(project, p["id"]):
            if stored.get(sid) != _inputs_signature(project, sid, sig):
                out_sids.append(sid)
                pid_stale = True
        if pid_stale:
            out_pids.append(p["id"])
    return out_pids, out_sids


def _stored_signatures(project) -> dict:
    """{state id: the fingerprint of the inputs its terrain was last built from}. Each is kept
    on its own state (states.StateRegistry), so refreshing one state never rewrites another's."""
    registry = states.StateRegistry.of(project)
    out = {}
    for s in states.states(project):
        sig = registry.signature(s["id"])
        if sig:
            out[s["id"]] = sig
    return out


def _save_signatures(project, sigs):
    registry = states.StateRegistry.of(project)
    known = {s["id"] for s in states.states(project)}
    for sid, sig in sigs.items():
        if sid in known:
            registry.set_signature(sid, sig)


# ---------- groups for plain IFC software ----------

GROUPS = {
    "proposed": "Ridge: Terrain proposed (Base)",
    "replaced": "Ridge: Terrain existing, replaced by proposed (Base)",
    "unchanged": "Ridge: Terrain existing, unchanged (Base)",
}


def update_terrain_groups(project):
    """Refresh the IFC groups plain-IFC users can use to toggle existing and proposed
    (for the last phase's Base)."""
    m = project.model
    last = phases.phases(project)[-1]["id"]
    view = terrain.terrain_view(project, phases.base_of(project, last))
    existing = {
        terrain.tile_key(e): e for e in terrain.surfaces(project, "EXISTING") if states.is_standard(project, e)
    }
    proposed = {k: e for k, e in view.items() if terrain.status_of(e) == "NEW"}
    members = {
        "proposed": list(proposed.values()),
        "replaced": [e for k, e in existing.items() if k in proposed],
        "unchanged": [e for k, e in existing.items() if k not in proposed],
    }
    for key, name in GROUPS.items():
        group = next((g for g in m.by_type("IfcGroup") if g.Name == name), None)
        if group is None:
            group = ifcopenshell.api.run("group.add_group", m, name=name)
        for rel in list(group.IsGroupedBy or []):
            m.remove(rel)
        if members[key]:
            m.createIfcRelAssignsToGroup(ifcopenshell.guid.new(), None, None, None, members[key], None, group)


def draft_tiles(project) -> int:
    """How many graded tiles were worked out in Draft terrain mode (Fen 0.9.0)."""
    return sum(
        1
        for el in terrain.surfaces(project, "NEW")
        if (cached_pset(el, "Ridge_Terrain") or {}).get("Quality") == "draft"
    )
