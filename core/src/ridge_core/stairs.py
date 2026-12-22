"""Stairs (0.46, Fen 261210: "Could we have stairs be an option in an alignment, between two vertices/stations? And
then also have a separate stairs hardscape thats free standing? The basics for stairs for now would be rise dim, run
dim, and width"; 17:36: "its basically just a "slope" between two stations, but if the rise run is 1:2, its just a
1:2 slope, with stairs filling it. For both stairs, as with all hardscape, it would cut out the terrain below and sit
in it as a 3-d object ... structure depth. ie how far below the bottom of a rise the structure goes").

Stairs are a hardscape whose Shape is Stairs (ridge_core.hardscape), so they are listed, drawn, given an assembly,
written to the IFC and counted in the earthworks and carbon as every hardscape is:

* **free-standing**: along a line of their own, walking up from its lower end; the bottom on the ground there, the
  top on the ground at the other end unless a Top elevation is given.
* **in an Alignment**: following an Alignment between two of its stations (Follows, FromStation, ToStation). The
  Alignment grades the slope between them as always (its stations set the heights); the stairs fill it.

The steps: as many risers as it takes for none to be higher than Rise, all equal; their runs share the length out
equally. If a run comes out shorter than Run, the stairs are too steep for those numbers: they are still drawn, and
they say so in plain words. Each step is a solid block: its tread level at the top of its riser, its back edge on the
slope, so the slope lies under the treads; down to its structure depth below the bottom of its riser.

Not yet (said in ARCHITECTURE): landings, handrails, nosings, a riser count typed."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
import shapely.ops

INCH = 1.0 / 12.0


@dataclass
class Flight:
    """The steps worked out: n risers of rise, n treads of run (project units), along a line from z0 to z1."""

    n: int
    rise: float
    run: float
    length: float
    z0: float
    z1: float
    problem: str = ""


def flight(length, z0, z1, rise_max, run_min, ft=1.0) -> Flight:
    """The steps for a run of `length` from height z0 to z1, no riser higher than rise_max, runs at least run_min
    (a shorter one is said, not changed)."""
    dz = abs(float(z1) - float(z0))
    if length <= 1e-9:
        return Flight(0, 0.0, 0.0, 0.0, z0, z1, "The stairs have no length")
    rise_max = max(float(rise_max), 0.25 * INCH * ft)
    n = max(int(math.ceil(dz / rise_max - 1e-9)), 1)
    rise, run = dz / n, length / n
    problem = ""
    if run < float(run_min) - 1e-6:
        problem = (f"Too steep for a {run_min / (INCH * ft):g}\" run: {n} risers of {rise / (INCH * ft):.1f}\" leave "
                   f"runs of {run / (INCH * ft):.1f}\". Lengthen the stairs, or allow a higher rise")  # fmt: skip
    return Flight(n, rise, run, length, float(z0), float(z1), problem)


def steps(line_xy, z0, z1, width, rise_max, run_min, depth, ft=1.0):
    """The stairs along a line (n, 2) from height z0 at its start to z1 at its end: (verts (k, 3), tris (m, 3) facing
    out, outline Polygon, Flight). Walks up from the lower end."""
    from .hardscape import _closed, _mesh

    line = shapely.LineString(np.asarray(line_xy, float)[:, :2])
    f = flight(line.length, z0, z1, rise_max, run_min, ft)
    if f.n == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), shapely.Polygon(), f
    up = 1.0 if f.z1 >= f.z0 else -1.0
    low = min(f.z0, f.z1)
    verts, tris = [], []
    for i in range(f.n):
        # step i counted from the low end: its run along the line from there
        k = i if up > 0 else f.n - 1 - i
        a, b = k * f.run, (k + 1) * f.run
        piece = shapely.ops.substring(line, a, b)
        if piece.length <= 1e-9:
            continue
        poly = piece.buffer(width / 2.0, cap_style="flat", join_style="mitre")
        if poly.is_empty or poly.area <= 0:
            continue
        top = low + (i + 1) * f.rise
        bottom = low + i * f.rise - depth
        for part in shapely.get_parts(poly):
            xy, tt, border = _mesh(part, max(width, f.run) * 2.0)
            v, t = _closed(xy, tt, border, np.full(len(xy), top), np.full(len(xy), bottom))
            tris.append(t + sum(len(x) for x in verts))
            verts.append(v)
    outline = line.buffer(width / 2.0, cap_style="flat", join_style="mitre")
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), outline, f
    return np.vstack(verts), np.vstack(tris), outline, f


def say(project, f: Flight) -> str:
    """One line about the stairs: how many risers and treads of what size."""
    if f.n == 0:
        return f.problem
    inch = INCH * 0.3048 / project.length_unit.metres
    out = f'{f.n} risers of {f.rise / inch:.2f}", runs of {f.run / inch:.1f}"'
    return out + (f" · ⚠ {f.problem}" if f.problem else "")
