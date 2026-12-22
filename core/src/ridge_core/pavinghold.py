"""Paving and the operations that grade over it (0.89.0).

Fen 261217, the crumpled paving on Site A: "is there anything that can be done such that one hardscape option
doesnt interfere with another, or ... the hardscape cuts a retaining wall up or down rather than being distored like
that?" Measured there: a path's paving ends up to 0.97 ft above the court it runs into, and the court is graded after
the path. Paving that follows an Alignment or an Area takes its top from that design where the terrain still holds
it and from the terrain elsewhere (`hardscape.DesignTop`), so where a later operation regraded the ground under it
the paving bends down to that ground.

Two things, both worked out at the end of a phase's operations (`regrade._compute`, before the hardscapes' outlines
are cut into the ground and before the graded ground is meshed once):

* **Said** (`found`, `note`): for each paving that follows a design, how much of it is no longer on that design, by
  how far, and which operations later in the list moved the ground there. Which operation is read from the terrain's
  own tiles step by step (`RegradeRun.steps`): only an operation that really changed a height there is named. The
  note is kept in the hardscape's own settings (`GradedOver`, by state), so it is said again when the file is opened.
* **Holds its ground** (`KEY`; on unless switched off since 0.105.16, Fen 261222: "the 'hardscape' still aren't
  holding their own, they are able to be undermined"; off by default before): the ground under the paving is put
  back to the design it follows,
  as the design's own triangles (`tin.exact_tile`, as a TIN operation's are), and the ground beside it stays as the
  later operation left it. The step between the two is `STEP_FT` wide; how high is in the note. Never on a retaining
  wall's own ground, near its faces (`_near_faces`, 0.90.0): the wall is what holds the ground there.

Not here: a retaining wall offered along the step (with Fen).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np
import shapely

from . import log, states

KEY = "HoldsGround"  # in Ridge_Hardscape: "wall", "holds" or "bends" (hardscape.HOLD_MODES)
HELD = ("wall", "holds")  # the ground under it put back to its design after later operations
WALL_LEAST_FT = 0.25  # a step lower than this needs no wall
WALL_SHORT_FT = 2.0  # a run of step shorter than this: no wall
WALL_EMBED_FT = 1.0  # the wall's bottom this far below the lower side
WALL_TAG = "PavingWall"
NOTE_KEY = "GradedOver"  # in Ridge_Hardscape: {state id: what the last regrade found}, JSON (derived)
CACHE = "paving_graded_over"  # project.cached: {state id: {hardscape GlobalId: Collision}}
PROBE_FT = 0.5  # the paving is looked at every half foot
LEAST_SQFT = 1.0  # less than this off its design: nothing said (a hair along an edge)
STEP_FT = 0.5  # the step between held paving and the ground beside it: this wide
ROUND_FT = 1.0  # the ground put back reaches this far round where it was off (inside the paving)
MOVED_FT = 1e-3  # an operation changed the ground at a point: its height moved by more than this
WALL_CLEAR_FT = (
    1.0  # (0.90.0) a wall's own ground: its faces, half its thickness and its footing from its line, and this
)


@dataclass
class Collision:
    """What was found on one paving."""

    name: str  # the paving
    follows: str  # "Path (L1)"
    area: float  # of it off its design (project units²), a retaining wall's own ground among it
    most: float  # the farthest the ground is from its design there (project units)
    above: bool  # its design above the ground there (else below)
    by: list = field(default_factory=list)  # ["Court (A1)", …]: the later operations that moved that ground
    held: bool = False  # the ground was put back to its design (Holds its ground)
    walls: float = 0.0  # of the area: a retaining wall's own ground (project units²), never put back
    wall_by: list = field(default_factory=list)  # the retaining walls that grade there
    meets: float = 0.0  # (0.105.16) of the area: a later paving's own ground (project units²), left to it
    steps: list = field(default_factory=list)  # (0.105.16) the runs of step a wall stands along (`_steps`)

    def as_dict(self) -> dict:
        return {"name": self.name, "follows": self.follows, "area": round(self.area, 3), "most": round(self.most, 4),
                "above": self.above, "by": list(self.by), "held": self.held, "walls": round(self.walls, 3),
                "wall_by": list(self.wall_by), "meets": round(self.meets, 3), "steps": self.steps}  # fmt: skip

    @classmethod
    def of(cls, d: dict) -> Collision:
        return cls(str(d.get("name", "")), str(d.get("follows", "")), float(d.get("area", 0.0)),
                   float(d.get("most", 0.0)), bool(d.get("above", True)), [str(x) for x in d.get("by") or []],
                   bool(d.get("held", False)), float(d.get("walls", 0.0)),
                   [str(x) for x in d.get("wall_by") or []], float(d.get("meets", 0.0)),
                   [[tuple(q) for q in run] for run in d.get("steps") or []])  # fmt: skip

    def text(self, project) -> str:
        """In plain words, in the project's units."""
        ft = _ft(project)
        metric = project.length_unit.is_metric
        m = project.length_unit.metres

        def sq(a):
            return f"{a * m * m:,.1f} m²" if metric else f"{a / ft**2:,.0f} sq ft"

        far = f"{self.most * m:.2f} m" if metric else f"{self.most / ft:.1f} ft"
        side = "above" if self.above else "below"
        rest = self.area - self.walls
        out = ""
        if self.by and self.held and self.steps:  # (0.105.16)
            n = len(self.steps)
            out = (f"It holds its ground: {sq(rest)} of it that {_and(self.by)} graded over is back on the design of "
                   f"{self.follows}, held by {'a retaining wall' if n == 1 else f'{n} retaining walls'} along its "
                   f"edge, up to {far} high (the paving {side} the ground beside it)")  # fmt: skip
        elif self.by and self.held:
            out = (f"It holds its ground: {sq(rest)} of it that {_and(self.by)} graded over is back on the design of "
                   f"{self.follows}; a step of up to {far} is left at its edge there (the paving {side} the ground "
                   "beside it). Match the two heights, or have a wall hold it (Where graded over)")  # fmt: skip
        elif self.by:
            out = (f"⚠ {sq(rest)} of it is no longer on the design of {self.follows}: {_and(self.by)}, later in the "
                   f"list, graded there. Its design is up to {far} {side} that ground, so its top bends to meet it. "
                   "Match the two heights, move one in the list, or have it held (Where graded over)")  # fmt: skip
        if self.wall_by:
            wall = (
                f"{sq(self.walls)} of it is the ground of {_and(self.wall_by)}, a retaining wall graded after "
                f"{self.follows}: its top follows the wall's ground there"
            )
            alone = wall + f" (its design up to {far} {side} that ground)"
            out = f"{out}. {wall[0].upper()}{wall[1:]}" if out else alone
        if self.meets > 0 and self.held:  # (0.105.16)
            out += (f". Where a paving later in the list crosses it ({sq(self.meets)}) the ground is that paving's: "
                    "this one meets it at its edge")  # fmt: skip
        return out


def _and(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def _label(el) -> str:
    from . import grading

    tag = grading.tag_of(el)
    return f"{el.Name or tag} ({tag})" if tag else str(el.Name or "")


def holds(el) -> bool:
    from . import hardscape

    return hardscape.params(el).get(KEY) in HELD


def signature(project, sid) -> list:
    """What the terrain depends on of the pavings that hold their ground (nothing while none does: every file's
    terrain is as it was graded)."""
    from . import hardscape

    out = []
    for el in hardscape.elements(project, sid):
        prm = hardscape.params(el)
        if prm.get(KEY) not in HELD or not prm.get("Follows"):
            continue
        prm = {k: v for k, v in prm.items() if k in hardscape.DEFAULTS or k == "points"}  # (what a person sets)
        out.append([el.GlobalId, hardscape._settings_key(prm)])
    return out


def found(project, sid, guid):
    """The Collision of a paving at sid's last regrade, or None: from this session's, else as kept in the file."""
    memo = project.cached(CACHE, dict)
    if sid in memo:
        return memo[sid].get(guid)
    try:
        el = project.model.by_guid(guid)
    except Exception:  # noqa: BLE001 (no such element: nothing to say)
        return None
    from .pset_cache import cached_pset

    try:
        kept = json.loads((cached_pset(el, "Ridge_Hardscape") or {}).get(NOTE_KEY) or "{}")
        return Collision.of(kept[sid]) if sid in kept else None
    except (ValueError, TypeError, AttributeError) as e:
        log.caught(e, "a paving's note of what graded over it")
        return None


def note(project, sid, guid) -> str:
    c = found(project, sid, guid)
    return c.text(project) if c is not None else ""


def _keep(project, sid, got: dict) -> None:
    """Remembered for this session, and kept in each hardscape's settings (written only when it changed)."""
    from . import hardscape
    from .pset_cache import cached_pset

    project.cached(CACHE, dict)[sid] = got
    for el in hardscape.elements(project, sid):
        raw = (cached_pset(el, "Ridge_Hardscape") or {}).get(NOTE_KEY)
        try:
            kept = json.loads(raw or "{}")
        except (ValueError, TypeError):
            kept = {}
        new = dict(kept)
        if el.GlobalId in got:
            new[sid] = got[el.GlobalId].as_dict()
        else:
            new.pop(sid, None)
        known = {s["id"] for s in states.states(project)}
        new = {k: v for k, v in new.items() if k in known}
        if new != kept:
            project.set_pset(el, "Ridge_Hardscape", {NOTE_KEY: json.dumps(new, sort_keys=True) if new else None})
            project.forget("hardscape_outlines")


def apply(run) -> dict:
    """At the end of a phase's operations: each paving looked at, the ground put back under those that hold it.
    Returns {hardscape GlobalId: Collision}. A paving that can't be worked out is said in the log and left."""
    from . import hardscape, operations

    project, sid = run.project, run.sid
    got = {}
    els = [e for e in hardscape.elements(project, sid)
           if hardscape.params(e).get("Follows") and hardscape.params(e)["Shape"] != hardscape.STAIRS]  # fmt: skip
    if els:
        order = {op: i for i, op in enumerate(operations.operations(project, sid))}
        # 0.105.16 (Fen 261222, Site A: paving crumpled where two paths meet, each holding its ground): the earlier
        # put its design back over the later one's paving, which then bent to it and said nothing. Where two pavings
        # overlap, the one whose operation is later in the list has that ground (as a later operation grades over an
        # earlier one); the earlier holds everything of its own outside the later one's outline. In the list's order.
        grade = SimpleNamespace(sample=run.sampler())
        mine = {}
        for el in els:
            arm = hardscape.armature_of(project, hardscape.params(el)["Follows"], sid)
            try:
                fp = hardscape.footprint(project, el, sid, grade) if arm in order else None
            except Exception as e:  # (said: it gives way to none and none to it)
                log.caught(e, f"{el.Name}: its outline, for the pavings it meets")
                fp = None
            mine[el.GlobalId] = (order.get(arm, -1), fp)
        els = sorted(els, key=lambda e: mine[e.GlobalId][0])
        for el in els:
            at = mine[el.GlobalId][0]
            later = [fp for g, (k, fp) in mine.items()
                     if g != el.GlobalId and k > at and fp is not None and not fp.is_empty]  # fmt: skip
            try:
                c = _one(run, el, order, shapely.union_all(later) if later else None)
            except Exception as e:  # never silently: that paving as it was
                log.caught(e, f"{el.Name}: what graded over it")
                continue
            if c is not None:
                got[el.GlobalId] = c
    try:
        _keep(project, sid, got)
    except Exception as e:  # (said; the terrain is not held up by a note)
        log.caught(e, "keeping the pavings' notes")
    return got


def _probe(poly, step):
    x0, y0, x1, y1 = poly.bounds
    gx, gy = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    return xy[shapely.contains_xy(poly, xy[:, 0], xy[:, 1])] if len(xy) else xy


def _movers(run, xy, order, after) -> tuple:
    """(for each point the index in `ops` of the last operation after position `after` that moved the ground there,
    -1 where none did; ops)."""
    from .sampling import TinSampler

    last = np.full(len(xy), -1, np.int64)
    ops = sorted((op for op in run.steps if order.get(op, -1) > after), key=lambda op: order[op])
    for k, op in enumerate(ops):
        for _key, before, tile in run.steps[op]:
            if before is None or tile is None or not len(tile.points):
                continue
            lo, hi = tile.points[:, :2].min(axis=0), tile.points[:, :2].max(axis=0)
            at = np.flatnonzero((xy >= lo).all(axis=1) & (xy <= hi).all(axis=1))
            if not len(at):
                continue
            zb, za = TinSampler(before).sample(xy[at]), TinSampler(tile).sample(xy[at])
            moved = np.isfinite(zb) & np.isfinite(za) & (np.abs(za - zb) > MOVED_FT)
            last[at[moved]] = k
    return last, ops


def _one(run, el, order, later=None):
    from . import grading, hardscape, operations, wallop

    project, sid = run.project, run.sid
    prm = hardscape.params(el)
    arm = hardscape.armature_of(project, prm["Follows"], sid)
    if arm is None or arm not in order or not operations.enabled(project, arm, sid) or wallop.is_wall(arm):
        return None
    ft = _ft(project)
    grade = SimpleNamespace(sample=run.sampler())
    poly = hardscape.footprint(project, el, sid, grade)
    if poly is None or poly.is_empty:
        return None
    design = grading.Design(project, arm, grade.sample, sid=sid)
    top = hardscape.DesignTop(design, grade, ft)
    step = PROBE_FT * ft
    xy = _probe(poly.intersection(top.region), step)
    if not len(xy):
        return None
    g = np.asarray(grade.sample(xy), float)
    d = np.asarray(design.base_z(xy), float)
    off = np.isfinite(g) & np.isfinite(d) & (np.abs(d - g) > top.hold)
    if off.sum() * step * step < LEAST_SQFT * ft * ft:
        return None
    last, ops = _movers(run, xy[off], order, order[arm])
    if not (last >= 0).any():  # (nothing later in the list moved it: not a collision of two operations)
        return None
    pts, dz, last = xy[off][last >= 0], (d - g)[off][last >= 0], last[last >= 0]
    # 0.90.0 (Fen 261217, 0.89.1's screenshot: the Pickleball Path's paving still crumpled, Holds its ground on): a
    # wall regrades a wide band beside its faces (77,406 sq ft on Site A); only near its faces is the ground its own
    wall = np.zeros(len(pts), bool)
    for k in sorted(set(last.tolist())):
        if wallop.is_wall(ops[k]):
            at = last == k
            wall[at] = _near_faces(project, ops[k], pts[at], ft)
    cell = step * step
    by = [_label(ops[k]) for k in sorted(set(last[~wall].tolist()))]
    wall_by = [_label(ops[k]) for k in sorted(set(last[wall].tolist()))]
    c = Collision(str(el.Name or ""), _label(arm), float(len(pts) * cell), float(np.abs(dz).max()),
                  bool(np.median(dz) > 0), by, walls=float(wall.sum() * cell), wall_by=wall_by)  # fmt: skip
    if not wall.all():  # (how far apart where it can be held: the walls' own ground aside)
        c.most, c.above = float(np.abs(dz[~wall]).max()), bool(np.median(dz[~wall]) > 0)
    if prm.get(KEY) not in HELD or wall.all():
        return c

    def cells(q):
        return shapely.union_all(shapely.box(q[:, 0] - step / 2, q[:, 1] - step / 2, q[:, 0] + step / 2,
                                             q[:, 1] + step / 2))  # fmt: skip

    domain = cells(pts[~wall]).buffer(ROUND_FT * ft, join_style="mitre").intersection(poly).intersection(top.region)
    if wall.any():  # (never across a wall's own ground: a foot clear of where a wall moved it)
        domain = domain.difference(cells(pts[wall]).buffer(1.0 * ft))
    if later is not None:  # (0.105.16: a paving later in the list has its own ground; this one meets it at its edge)
        met = domain.intersection(later).area
        if met > 0:
            c.meets = float(met)
        domain = domain.difference(later)
    domain = domain.buffer(0)
    if domain.is_empty or domain.area <= 0:
        return c
    c.held = _hold(run, arm, design, domain, max(float(prm.get("Spacing") or 2.0), 2.0) * ft, ft) > 0
    if c.held and prm.get(KEY) == "wall":
        try:
            c.steps = _steps(domain, design, grade, later, ft)
        except Exception as e:  # never silently: held, with no wall
            log.caught(e, f"{el.Name}: the retaining wall along its step")
    return c


def _steps(domain, design, grade, later, ft) -> list:
    """The runs of the held ground's edge that stand above or below the ground beside them: [[(x, y, the paving's
    height, the ground's beside it, out x, out y), ...]], a point every foot. `grade` is the ground before it was
    held (outside the held ground nothing changed). Never across a paving later in the list (it crosses there)."""
    out = []
    reach = (STEP_FT + 0.25) * ft
    for part in shapely.get_parts(domain):
        if part.geom_type != "Polygon" or part.area <= 0:
            continue
        ring = shapely.segmentize(part.exterior, 1.0 * ft)
        xy = np.asarray(ring.coords)[:-1, :2]
        if len(xy) < 4:
            continue
        nxt, prv = np.roll(xy, -1, axis=0), np.roll(xy, 1, axis=0)
        t = nxt - prv
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-12)[:, None]
        nrm = np.column_stack([t[:, 1], -t[:, 0]])
        if shapely.contains_xy(part, *(xy[0] + nrm[0] * 0.05 * ft)):  # (the ring ran the other way round)
            nrm = -nrm
        zin = np.asarray(design.base_z(xy - nrm * 0.05 * ft), float)
        zout = np.asarray(grade.sample(xy + nrm * reach), float)
        ok = np.isfinite(zin) & np.isfinite(zout) & (np.abs(zin - zout) >= WALL_LEAST_FT * ft)
        if later is not None:
            ok &= ~shapely.contains_xy(
                later.buffer(reach), xy[:, 0] + nrm[:, 0] * reach, xy[:, 1] + nrm[:, 1] * reach
            )
        if not ok.any():
            continue
        n = len(xy)
        start = 0 if ok.all() else int(np.flatnonzero(~ok)[0])
        run = []
        for k in range(1, n + 1):  # (round the ring from a point with no step, so no run is cut in two)
            i = (start + k) % n
            if ok[i]:
                run.append((float(xy[i, 0]), float(xy[i, 1]), float(zin[i]), float(zout[i]), float(nrm[i, 0]),
                            float(nrm[i, 1])))  # fmt: skip
            if (not ok[i] or k == n) and run:
                if len(run) >= 2 and (len(run) - 1) * 1.0 * ft >= WALL_SHORT_FT * ft:
                    out.append([tuple(round(v, 3) for v in q) for q in run])
                run = []
    return out


def walls(project, sid) -> list:
    """The retaining walls that hold pavings up at their edges (0.105.16, Fen 261222: "the idea was to just have a
    retaining wall hold it up at its base rails ... not be stepped, follow contours"): `retaining.Wall`s, one a run of
    step found at the last regrade (`Collision.steps`). The wall stands in the step itself (STEP_FT thick, its inner
    face at the paving's edge), its top level with the higher side all along (never stepped), its bottom
    WALL_EMBED_FT below the lower side."""
    from . import hardscape, retaining

    ft = _ft(project)
    out = []
    for el in hardscape.elements(project, sid):
        c = found(project, sid, el.GlobalId)
        if c is None or not c.held or not c.steps or hardscape.params(el).get(KEY) != "wall":
            continue
        arm = hardscape.armature_of(project, hardscape.params(el)["Follows"], sid)
        if arm is None:
            continue
        for n, run in enumerate(c.steps, 1):
            q = np.asarray(run, float)
            if len(q) < 2:
                continue
            inner, nrm = q[:, :2], q[:, 4:6]
            outer = inner + nrm * STEP_FT * ft
            top = np.maximum(q[:, 2], q[:, 3])
            bottom = np.minimum(q[:, 2], q[:, 3]) - WALL_EMBED_FT * ft
            v, f = retaining._strip(inner, outer, top, bottom)
            length = float(np.hypot(*np.diff(inner, axis=0).T).sum())
            ring = np.vstack([inner, outer[::-1]])
            tag = f"{WALL_TAG}{n}"
            out.append(retaining.Wall(arm, el.GlobalId[:8], tag, f"{el.Name or 'Paving'}: wall {n}", "", v, f,
                                      shapely.Polygon(ring).buffer(0), length, STEP_FT * ft,
                                      float((top - bottom).mean())))  # fmt: skip
    return out


def _near_faces(project, el, xy, ft) -> np.ndarray:
    """Which points are a wall's own ground: within half its thickness, its toe or heel, and WALL_CLEAR_FT of its
    line. A wall whose line can't be read: all of them (never across it unknowing)."""
    from . import grading

    try:
        prm = grading.params(el)
        line = shapely.LineString(np.asarray(prm["points"], float)[:, :2])

        def num(key, default):
            v = prm.get(key)
            return float(v) if v not in (None, "") else default

        reach = num("WallThickness", 0.67) * ft / 2.0 + max(num("WallToe", 0.0), num("WallHeel", 0.0)) * ft
        return shapely.distance(line, shapely.points(xy)) <= reach + WALL_CLEAR_FT * ft
    except Exception as e:  # (said: all of it left to the wall)
        log.caught(e, f"{el.Name}'s faces, for the paving beside it")
        return np.ones(len(xy), bool)


def _hold(run, arm, design, domain, spacing, ft) -> int:
    """The ground inside `domain` put back to the design, tile by tile; how many tiles."""
    from . import hardscape, rails
    from . import tin as tin_mod

    parts = [g for g in shapely.get_parts(domain) if g.geom_type == "Polygon" and g.area > 0]
    P, T, n = [], [], 0
    for part in parts:
        xy, tris, _border = hardscape._mesh(part, spacing)
        if not len(tris):
            continue
        P.append(np.column_stack([xy, np.asarray(design.base_z(xy), float)]))
        T.append(np.asarray(tris, np.int64) + n)
        n += len(xy)
    if not P:
        return 0
    pts, tris = np.vstack(P), np.vstack(T)
    surf = SimpleNamespace(sample=lambda v: np.asarray(design.base_z(np.asarray(v, float)[:, :2]), float))
    # (a point of it every two steps: the design's triangles are put in with the tile's points, not its edges, and
    # a line with points only at its corners left the step as wide as the ground's next points were far)
    ring = shapely.segmentize(domain.buffer(STEP_FT * ft, join_style="mitre").boundary, 2.0 * STEP_FT * ft)
    ring = [g for g in shapely.get_parts(ring) if g.length > 1e-6]
    done = 0
    for key in run.keys():
        before = run.before(key)
        bxy = before.points[:, :2]
        box = shapely.box(*bxy.min(axis=0), *bxy.max(axis=0))  # (the tile's own square, from its points)
        if not domain.buffer(STEP_FT * ft).intersects(box):
            continue
        tile = before
        try:
            # the ground beside it as it is, on a line STEP_FT out: the step is no wider than that
            tile = rails.drape_lines(tile, box, ring) or tile
            tile = tin_mod.exact_tile(tile, box, pts, tris, domain, surf) or tile
        except Exception as e:  # never silently: that tile as it was
            log.caught(e, f"holding paving's ground in tile {key}")
            continue
        if tile is not before:
            # (its cut and fill counted on the tile's own points where there is no DEM to count on, as a TIN's)
            counted = tin_mod.apply_to_tile(before, surf, domain)
            run.replace(key, tile, source=arm, before=before, recorded=counted if counted is not None else before)
            done += 1
    return done
