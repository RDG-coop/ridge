"""Measure a Retaining Wall operation as graded, against its own rule (0.56.2).

    python tools/wall_bench.py PROJECT.ifc            # the project's first wall, as it is
    python tools/wall_bench.py PROJECT.ifc --vary     # ... and nine variations of it (nothing is saved)
    python tools/wall_bench.py PROJECT.ifc --free     # ... made Freestanding, in eight variations (0.57.0)

The tests say a wall does what was asked on made-up ground. This says how well a real wall, in a real project,
is what its own rule says, in numbers a change can be judged by (docs/DEVELOPMENT.md, "The wall bench"):

* **off the rule**: the terrain as graded less what `wallop.Shape.ground` gives from the ground as it was without
  the wall, on a quarter-foot grid round it (the drop under the wall itself left out);
* **moved**: how far from the wall anything changed;
* **faces**: the ground a hair outside each face against the face's height;
* **the mesh**: thin triangles and triangles steeper than 1:1 off the wall, points where two tiles disagree;
* **kinks**: points standing off the mean of their four neighbours where the ground without the wall did not.

The project is opened and regraded in memory (its DEM must be found beside it) and never saved."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core" / "src"))

import numpy as np  # noqa: E402
import shapely  # noqa: E402

from ridge_core import grading, operations, phases, regrade, states, terrain, wallop  # noqa: E402
from ridge_core import refresh as rf  # noqa: E402
from ridge_core.project import RidgeProject  # noqa: E402
from ridge_core.sampling import GradeSampler  # noqa: E402

sid = states.BASE


def tiles(p):
    return {
        k: terrain.read_surface(el)
        for k, el in terrain.terrain_view(p, sid).items()
        if terrain.status_of(el) == "NEW"
    }


def measure(p, wall, label, win=35.0, step=0.25, quiet=False):
    """Returns a dict of numbers; prints them."""
    out = {}
    t0 = time.perf_counter()
    operations.set_value(p, wall, sid, "enabled", False)
    rf.refresh(p, sid)
    line = wallop.line_of(wall)
    L = shapely.LineString(line)
    x0, y0, x1, y1 = L.bounds
    xs, ys = np.arange(x0 - win, x1 + win, step), np.arange(y0 - win, y1 + win, step)
    X, Y = np.meshgrid(xs, ys)
    xy = np.column_stack([X.ravel(), Y.ravel()])
    without = np.asarray(GradeSampler(p, sid).sample(xy), float)
    made = []
    init = wallop.Shape.__init__

    def keep(self, *a, **k):
        init(self, *a, **k)
        made.append(self)

    wallop.Shape.__init__ = keep
    try:
        p.forget("operation_results")  # (graded afresh, not replayed: the shape the regrade used is the one measured)
        operations.set_value(p, wall, sid, "enabled", True)
        rf.refresh(p, sid)
    finally:
        wallop.Shape.__init__ = init
    out["seconds"] = time.perf_counter() - t0
    info = operations.info(p, wall)
    out["said"] = str(info.get("error") or "") + str(info.get("note") or "")
    g = GradeSampler(p, sid)
    with_ = np.asarray(g.sample(xy), float)
    start = regrade.StartingTerrain(p, phases.phase_of_state(p, sid)).cell_ground()
    sh = next((s for s in made if getattr(s, "steps", None) is not None), None) or wallop.Shape(
        p, wall, sid, start
    )  # the very shape the regrade used
    ft = sh.ft
    t = sh.t
    # --- 1. the design: what the wall's own rule gives from the ground as it was without it
    want = sh.ground(xy, without)
    dist = shapely.distance(L, shapely.points(xy))
    foot = sh.footprint
    inside = shapely.distance(foot, shapely.points(xy)) < 0.05 * ft  # on the wall itself (its drop): not compared
    err = np.abs(with_ - want)
    ok = np.isfinite(err) & ~inside
    out["mesh off the design: worst"] = float(err[ok].max())
    out["... 99.9%"] = float(np.percentile(err[ok], 99.9))
    out["... points over 0.1"] = int((err[ok] > 0.1 * ft).sum())
    out["... over 0.25"] = int((err[ok] > 0.25 * ft).sum())
    w = np.argsort(-np.where(ok, err, 0))[:5]
    out["... worst at (x, y, off, ft from wall)"] = [
        (
            round(float(xy[i][0]), 1),
            round(float(xy[i][1]), 1),
            round(float(with_[i] - want[i]), 2),
            round(float(dist[i]), 1),
        )
        for i in w
    ]
    # --- 2. how far from the wall anything moved
    moved = np.abs(with_ - without) > 0.03 * ft
    out["moved: farthest from the wall"] = float(dist[moved].max()) if moved.any() else 0.0
    for far in (10, 15, 25):
        k = moved & (dist > far * ft)
        out[f"... points further than {far}"] = (
            int(k.sum()),
            round(float(np.abs(with_ - without)[k].max()), 2) if k.any() else 0.0,
        )
    # --- 3. flat to each face
    n = sh.n / np.maximum(np.hypot(*sh.n.T), 1e-12)[:, None]
    there = sh.there > 0.5
    rise = np.abs(sh.z_left - sh.z_right)
    out["wall: highest retained"] = float(np.nanmax(rise[there])) if there.any() else 0.0
    for side, sign, zf in (("left", +1, sh.z_left), ("right", -1, sh.z_right)):
        for e in (0.03, 0.5):
            q = sh.pt + sign * sh.n * (t / 2) + sign * n * e * ft
            z = np.asarray(g.sample(q), float)
            # (compare only on straight stretches and not past the ends' ramps: the ruled surface starts at the face)
            straight = np.abs(np.hypot(*sh.n.T) - 1.0) < 1e-9
            d = np.abs(z - zf)[there & straight & np.isfinite(z)]
            if e == 0.03:
                out[f"at the {side} face: worst off the face's height"] = float(d.max()) if len(d) else float("nan")
    # --- 4. the mesh: sound, meeting, no walls of its own outside the wall
    steep, slivers, worst_steep = 0, 0, 0.0
    edge = {}
    L.buffer(25 * ft)
    for _key, tin in tiles(p).items():
        v, tr = tin.points, tin.triangles
        for q in np.round(v, 3):
            edge.setdefault((q[0], q[1]), set()).add(round(float(q[2]), 2))
        a, b, c = v[tr[:, 0]], v[tr[:, 1]], v[tr[:, 2]]
        cen = (a + b + c)[:, :2] / 3
        near = shapely.distance(L, shapely.points(cen)) < 25 * ft
        if not near.any():
            continue
        a, b, c, cen = a[near], b[near], c[near], cen[near]
        nrm = np.cross(b - a, c - a)
        area2 = np.hypot(nrm[:, 0], nrm[:, 1])
        plan = np.abs(nrm[:, 2])
        slope = np.where(plan > 1e-12, area2 / np.maximum(plan, 1e-12), np.inf)  # rise over run
        off_wall = shapely.distance(foot, shapely.points(cen)) > 0.02 * ft
        e = np.stack([np.hypot(*(a - b)[:, :2].T), np.hypot(*(b - c)[:, :2].T), np.hypot(*(c - a)[:, :2].T)], axis=1)
        thin = (plan / 2) / np.maximum(e.max(axis=1) ** 2, 1e-12) < 0.01  # area over longest edge squared
        slivers += int((thin & off_wall).sum())
        k = off_wall & (slope > 1.0)
        steep += int(k.sum())
        worst_steep = max(worst_steep, float(slope[k].max()) if k.any() else 0.0)
    out["mesh: triangles steeper than 1:1 off the wall (25 ft round it)"] = (steep, round(worst_steep, 1))
    out["mesh: sliver triangles off the wall"] = slivers
    out["mesh: points where tiles disagree"] = len([k for k, zs in edge.items() if max(zs) - min(zs) > 0.02])
    # --- 5. bumps: each point against the mean of its four neighbours, off the wall and off the faces' break lines
    Z = with_.reshape(len(ys), len(xs))
    lap = np.abs(Z[1:-1, 1:-1] - (Z[:-2, 1:-1] + Z[2:, 1:-1] + Z[1:-1, :-2] + Z[1:-1, 2:]) / 4)
    D = shapely.distance(foot, shapely.points(xy)).reshape(len(ys), len(xs))[1:-1, 1:-1]
    W0 = without.reshape(len(ys), len(xs))
    lap0 = np.abs(W0[1:-1, 1:-1] - (W0[:-2, 1:-1] + W0[2:, 1:-1] + W0[1:-1, :-2] + W0[1:-1, 2:]) / 4)
    band = (D > 1.0 * ft) & (D < 20 * ft)
    new = band & (lap > 0.08 * ft) & (lap > lap0 + 0.05 * ft)  # a kink that is not in the ground without the wall
    out["bumps the wall made, 1 to 20 ft from it (kinks over 0.08 a quarter foot)"] = int(new.sum())
    if new.any():
        ii = np.argwhere(new)[np.argsort(-lap[new])[:4]]
        out["... the sharpest at (x, y, kink)"] = [
            (round(float(xs[j + 1]), 1), round(float(ys[i + 1]), 1), round(float(lap[i, j]), 2)) for i, j in ii
        ]
    # --- 6. the body
    solids = wallop.solid(p, wall, sid)
    out["body: pieces"] = len(solids)
    if solids:
        v = np.vstack([s.verts for s in solids])
        out["body: height range"] = (round(float(v[:, 2].min()), 2), round(float(v[:, 2].max()), 2))
        np.unique(np.round(sh.plan.high[there] + sh.st["cap"], 3))
        out["body: mean height"] = [round(float(s.height), 2) for s in solids]
    if not quiet:
        print(f"\n=== {label}  ({out['seconds']:.0f} s for two regrades)")
        for k, v in out.items():
            if k != "seconds":
                print(f"   {k}: {v if not isinstance(v, float) else round(v, 3)}")
    return out, sh


def _line3(p, wall):
    xy = wallop.line_of(wall)
    return np.column_stack([xy, np.asarray(GradeSampler(p, sid).sample(xy), float)])


def _longer(p, w):
    c = _line3(p, w)
    a, b = c[0, :2] - c[1, :2], c[-1, :2] - c[-2, :2]
    c[0, :2] += a / np.hypot(*a) * 5
    c[-1, :2] += b / np.hypot(*b) * 5
    return grading.edit(p, w, sid, coords=c)


def _moved(dx, dy):
    def change(p, w):
        c = _line3(p, w)
        c[:, 0] += dx
        c[:, 1] += dy
        return grading.edit(p, w, sid, coords=c)

    return change


VARIATIONS = (
    ("as it is", lambda p, w: None),
    ("top follows the grade", lambda p, w: grading.edit(p, w, sid, WallTop="grade")),
    ("top stepped, 0.5", lambda p, w: grading.edit(p, w, sid, WallTop="step", WallStepHeight=0.5)),
    ("top +1, foot -0.5 (taller)", lambda p, w: grading.edit(p, w, sid, WallTopOffset=1.0, WallFootOffset=-0.5)),
    ("corners filleted, 3", lambda p, w: grading.edit(p, w, sid, Fillet=3.0)),
    ("5 longer at each end", _longer),
    ("both ends taper past the end", lambda p, w: grading.edit(p, w, sid, WallStart="outside", WallEnd="outside")),
    ("moved 0.7 one way", _moved(0.5, -0.5)),
    ("moved 0.7 the other way", _moved(-0.5, 0.5)),
    ("thicker, 1.5", lambda p, w: grading.edit(p, w, sid, WallThickness=1.5)),
)


def _free(**kw):
    def change(p, w):
        return grading.edit(p, w, sid, WallType="free", **kw)

    return change


def _free_away(dx, dy, **kw):  # (moved off its neighbors, onto ground no operation grades)
    def change(p, w):
        return _free(**kw)(p, _moved(dx, dy)(p, w))

    return change


FREE_VARIATIONS = (
    ("free: 3 ft, the higher side", _free()),
    ("free: 5 ft, its left", _free(WallRetains="left", WallHeight=5.0)),
    ("free: 5 ft, its right", _free(WallRetains="right", WallHeight=5.0)),
    (
        "free: benches 4 -5% / 2 +10%",
        _free(
            WallHeight=4.0,
            WallBenchBehind=4.0,
            WallBenchBehindSlope=-5.0,
            WallBenchFront=2.0,
            WallBenchFrontSlope=10.0,
        ),
    ),  # fmt: skip
    ("free: foot -1, slopes 1:2", _free(WallFootOffset=-1.0, WallDaylightBehind=2.0, WallDaylightFront=2.0)),
    ("free: stepped 0.5", _free(WallHeight=4.0, WallTop="step", WallStepHeight=0.5)),
    ("free: at the heights drawn", _free(WallFreeTop="drawn")),
    ("free: 4 ft, 60 ft away", _free_away(60.0, 0.0, WallHeight=4.0)),
    ("free: 4 ft, 60 ft the other way", _free_away(-60.0, 0.0, WallHeight=4.0)),
)


def _wall(p):
    walls = [o for o in operations.operations(p, sid) if wallop.is_wall(o)]
    if not walls:
        raise SystemExit("No Retaining Wall operation in this project's Base state")
    return walls[0]


def main(path, vary=False, free=False):
    if not vary and not free:
        p = RidgeProject.open(path)
        rf.refresh(p, sid)
        measure(p, _wall(p), "the wall as it is")
        return
    for label, change in FREE_VARIATIONS if free else VARIATIONS:
        p = RidgeProject.open(path)  # (each from the file as it is: nothing carried from one to the next)
        wall = _wall(p)
        try:
            wall = change(p, wall) or wall
            out, _shape = measure(p, wall, label, quiet=True)
        except Exception as e:  # (said, and the next one still measured)
            print(f"{label:30s} FAILED: {type(e).__name__}: {e}")
            continue
        steep = out["mesh: triangles steeper than 1:1 off the wall (25 ft round it)"][0]
        print(f"{label:30s} off the rule: worst {out['mesh off the design: worst']:.2f}, 99.9% {out['... 99.9%']:.2f}"
              f" | moved to {out['moved: farthest from the wall']:.1f}"
              f" | faces {out['at the left face: worst off the face' + chr(39) + 's height']:.2f}"
              f"/{out['at the right face: worst off the face' + chr(39) + 's height']:.2f}"
              f" | kinks {out['bumps the wall made, 1 to 20 ft from it (kinks over 0.08 a quarter foot)']}"
              f" | steep {steep} | tiles disagree {out['mesh: points where tiles disagree']}"
              f" | retains {out['wall: highest retained']:.2f} | said: {out['said'][:70]!r}", flush=True)  # fmt: skip


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1], vary="--vary" in sys.argv[2:], free="--free" in sys.argv[2:])
