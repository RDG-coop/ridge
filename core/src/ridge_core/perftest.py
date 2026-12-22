"""Run performance test (0.82.0, Fen 261216: "a performance test button ... run through all the mesh types in draft
and exact, and give a table of the refresh times and quality"): every mesh of Terrain Precision, in Draft and in
Exact, on a copy of the project as it is saved (opened again from its file, never saved), each measured the same way:

    Rebuild         seconds to build the stored ground (Exact only: Draft's mesh is built at Refresh)
    Refresh         seconds for a Refresh with the mesh just chosen (everything graded on it)
    Refresh again   seconds for a second Refresh with nothing changed
    Triangles       of the ground in the project area, graded tiles and the rest
    95% within      of the DEM (Exact: what was built; Draft: not stored, so not said)
    Zig-zags        per 100 ft of 1 ft contours over the graded tiles: turns sharper than 60 degrees
    Cut + fill      the state's earthworks, project units cubed

The lidar mesh only when asked (it reads the point cloud: minutes). The rows go to a spreadsheet (CSV) and, line by
line, to the diagnostics log."""

from __future__ import annotations

import csv
import time

import numpy as np

from . import log

COLUMNS = ("Mode", "Mesh", "Rebuild (s)", "Refresh (s)", "Refresh again (s)", "Triangles", "95% of DEM within",
           "Zig-zags", "Cut + fill")  # fmt: skip


class Cancelled(Exception):
    """The test was stopped part way: the rows so far are kept (`rows`)."""

    def __init__(self, rows):
        super().__init__("Performance test stopped")
        self.rows = rows


def meshes(lidar: bool = False) -> list:
    """[(key, label)] of the meshes tested, in Terrain Precision's order."""
    from .terrain_display import MODES

    return [(k, label) for k, label in MODES if k != "smoothed" and (lidar or k != "lidar")]


def zigzags(project, sid, interval: float = 1.0) -> float:
    """Turns sharper than 60 degrees per 100 ft of contour (every `interval`) over the graded tiles: a contour on a
    good mesh turns smoothly; a sliver makes it double back."""
    from . import terrain

    ft = 0.3048 / project.length_unit.metres
    turns, length = 0, 0.0
    for el in terrain.terrain_view(project, sid).values():
        if terrain.status_of(el) != "NEW":
            continue
        t = terrain.read_surface(el)
        if t is None or not len(t.triangles):
            continue
        segs, levels = terrain.contour_segments(t.points, t.triangles, interval * ft)
        if not len(segs):
            continue
        from .newcontours import joined

        for lev in np.unique(levels):
            for line in joined(segs[levels == lev]):
                c = np.asarray(line.coords)[:, :2]
                if len(c) < 3:
                    length += line.length
                    continue
                d = np.diff(c, axis=0)
                a = np.arctan2(d[:, 1], d[:, 0])
                turn = np.abs((np.diff(a) + np.pi) % (2 * np.pi) - np.pi)
                turns += int((turn > np.radians(60)).sum())
                length += line.length
    return 100.0 * ft * turns / length if length > 0 else 0.0


def _triangles(project, sid) -> int:
    from . import terrain

    n = 0
    for el in terrain.terrain_view(project, sid).values():
        t = terrain.read_surface(el)
        if t is not None:
            n += len(t.triangles)
    return n


def _earthworks(project, sid) -> float:
    from . import earthworks

    return float(sum(abs(r.get("cut", 0.0)) + abs(r.get("fill", 0.0)) for r in earthworks.summary(project, sid)))


def todo(lidar: bool = False) -> list:
    """[(mode, mesh key, mesh label)] in the order they are measured."""
    from . import terrain_display as td

    return [(mode, k, label) for mode, _ml in td.TERRAIN_MODES for k, label in meshes(lidar)]


def measure(path, mode, key, label, sid=None) -> dict:
    """One row: the project opened again from its file, set to this mode and mesh, rebuilt (Exact), refreshed
    twice."""
    from . import refresh as rf
    from . import states, zones
    from . import terrain_display as td
    from .project import RidgeProject

    sid = sid or states.BASE
    row = {"Mode": dict(td.TERRAIN_MODES)[mode], "Mesh": label}
    try:
        p = RidgeProject.open(str(path))
        td.set_terrain_mode(p, mode)
        td.set_precision(p, mode, "project", "mesh", key)
        row["Rebuild (s)"] = ""
        if mode == "exact":
            t0 = time.perf_counter()
            if zones.get(p)["all_fine"]:
                zones.survey_accuracy(p, True)
            else:
                zones.apply(p)
            row["Rebuild (s)"] = round(time.perf_counter() - t0, 1)
        t0 = time.perf_counter()
        rf.refresh(p, sid)
        row["Refresh (s)"] = round(time.perf_counter() - t0, 1)
        t0 = time.perf_counter()
        rf.refresh(p, sid)
        row["Refresh again (s)"] = round(time.perf_counter() - t0, 1)
        row["Triangles"] = _triangles(p, sid)
        b = td.built(p).get("project") or {}
        ft = 0.3048 / p.length_unit.metres
        row["95% of DEM within"] = round(b["p95"] / ft, 3) if mode == "exact" and b.get("p95") is not None else ""
        row["Zig-zags"] = round(zigzags(p, sid), 1)
        row["Cut + fill"] = round(_earthworks(p, sid), 1)
    except Exception as e:  # never silently: the row says it failed, the rest still measured
        log.caught(e, f"performance test, {mode} {key}")
        row["Refresh (s)"] = f"failed: {e}"
    log.note("Performance test: " + ", ".join(f"{c} {row.get(c, '')}" for c in COLUMNS))
    return row


def run(path, sid=None, lidar: bool = False, progress=None, cancelled=None) -> list[dict]:
    """Every row, one per mode and mesh. path: the project's file (opened again: what was saved). cancelled(): True
    to stop between rows (raises Cancelled with the rows so far)."""
    from . import terrain_display as td
    from .progress import Progress

    progress = Progress.of(progress)
    steps = todo(lidar)
    rows = []
    for i, (mode, key, label) in enumerate(steps):
        if cancelled is not None and cancelled():
            raise Cancelled(rows)
        progress(i / len(steps), f"Performance test: {dict(td.TERRAIN_MODES)[mode]}, {label}")
        rows.append(measure(path, mode, key, label, sid))
    progress(1.0, "Performance test done")
    return rows


def write_csv(rows, path) -> str:
    """The rows as a spreadsheet (CSV, one header row). Returns the path."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(COLUMNS))
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})
    return str(path)


def as_text(rows) -> str:
    """The rows as a fixed-width table (for a dialog or the log)."""
    widths = [max(len(c), *(len(str(r.get(c, ""))) for r in rows)) if rows else len(c) for c in COLUMNS]
    line = "  ".join(c.ljust(w) for c, w in zip(COLUMNS, widths))
    out = [line, "  ".join("-" * w for w in widths)]
    for r in rows:
        out.append("  ".join(str(r.get(c, "")).ljust(w) for c, w in zip(COLUMNS, widths)))
    return "\n".join(out)
