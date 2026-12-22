"""A Linear's vertices, edited one by one (0.33.4, Fen 261207: "a path with fixed percentage grade between vertex
... edit the fixed slope percentage between stations of vertex"; his colleague's QGIS Advanced Vertex Editor sets a
slope "but ... doesn't change the Z height of all the next vertex before and after").

The Linear's own heights (Heights: Keep Z), no stations needed: each vertex's station, elevation and slope from the
vertex before. Setting a vertex's **slope** moves it and every vertex after it by the same amount, so the slopes
after it are kept (as Civil 3D's grades between PVIs do; the plugin moved the one vertex only). Setting its
**elevation** moves that vertex alone. A **straight grade** between two vertices sets those between on one slope
(the plugin's linear interpolation by distance). With Heights: Profile or Project the heights are worked out, so
they are shown but not edited here (a Profile's grade points are the stations').

Distances are along the line as drawn between its vertices (plan); heights local (the project's origin off).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import grading


@dataclass
class Vertex:
    no: int  # from 1
    distance: float  # along the line from its first vertex (plan)
    z: float  # local, as drawn
    slope_in: float | None  # %, from the vertex before
    slope_out: float | None  # %, to the vertex after


def editable(el) -> bool:
    return (grading.params(el).get("ZMode") or "keep") == "keep"


def rows(project, el, sid) -> list:
    pts = grading.display_points(project, [el], sid)[el.GlobalId]
    xy, z = pts[:, :2], pts[:, 2]
    run = np.hypot(*np.diff(xy, axis=0).T) if len(xy) > 1 else np.zeros(0)
    d = np.concatenate([[0.0], np.cumsum(run)])
    slope = [(z[k + 1] - z[k]) / run[k] * 100.0 if run[k] > 1e-9 else 0.0 for k in range(len(run))]
    out = []
    for k in range(len(pts)):
        out.append(Vertex(k + 1, float(d[k]), float(z[k]), slope[k - 1] if k else None,
                          slope[k] if k < len(slope) else None))  # fmt: skip
    return out


def _write(project, el, sid, z):
    if not editable(el):
        raise ValueError("The vertices are edited here when the Alignment's Heights is Keep Z (its own heights); "
                         "with Profile, set its grade points under Stations")  # fmt: skip
    pts = grading.params(el)["points"].copy()
    pts[:, 2] = z
    return grading.edit(project, el, sid, coords=pts)


def set_value(project, el, sid, no: int, field: str, value: float):
    """A vertex's elevation (true; that vertex alone) or slope (%, from the vertex before; it and every vertex after
    it move by the same amount). Returns the element holding the change."""
    if not editable(el):
        _write(project, el, sid, None)  # (says why)
    r = rows(project, el, sid)
    z = np.array([v.z for v in r])
    k = int(no) - 1
    if not 0 <= k < len(r):
        raise ValueError(f"There is no vertex {no} (the line has {len(r)})")
    if field == "v_elevation":
        z[k] = float(value) - project.origin[2]
    elif field == "v_slope":
        if k == 0:
            raise ValueError("The first vertex has no slope before it: set its elevation")
        want = z[k - 1] + float(value) / 100.0 * (r[k].distance - r[k - 1].distance)
        z[k:] += want - z[k]
    else:
        raise KeyError(field)
    return _write(project, el, sid, z)


def even(project, el, sid, a: int, b: int):
    """One straight grade from vertex a to vertex b: those between on it, by distance (a and b stay)."""
    r = rows(project, el, sid)
    a, b = sorted((int(a) - 1, int(b) - 1))
    if a < 0 or b >= len(r) or b - a < 2:
        raise ValueError("Choose two vertices with at least one between them")
    z = np.array([v.z for v in r])
    d = np.array([v.distance for v in r])
    z[a + 1 : b] = np.interp(d[a + 1 : b], [d[a], d[b]], [z[a], z[b]])
    return _write(project, el, sid, z)
