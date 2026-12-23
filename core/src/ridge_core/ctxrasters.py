"""Context rasters (0.105.28, Fen 261222: "raster context ... draped on the terrain? ... say in Context theres
another carrot menu after QGIS called QGIS Rasters").

A raster layer of the QGIS project (an aerial photo, a scanned survey, a web map) shown on Ridge's ground: QGIS
renders the layer as it is styled there to a picture in Ridge Files › Rasters, and the project keeps a line about
it (its name, the picture's file, the rectangle of ground it covers). Blender drapes the picture on the terrain.
The raster itself is never copied into the IFC and never read by Ridge: only QGIS's picture of it. A fact of the
site, the same in every design state (as the rest of Context).
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .pset_cache import cached_pset
from .util import from_rel

KEY = "ContextRasters"  # in Ridge_Project: JSON [{id, name, file, bounds [x0, y0, x1, y1] local, hidden}]
FOLDER = "Rasters"  # in Ridge Files
MAX_PIXELS = 4096  # the picture's longer side, at most


def rasters(project) -> list:
    """[{id, name, file, bounds, hidden}] in the order they were added."""
    try:
        got = json.loads((cached_pset(project.ifc_project, "Ridge_Project") or {}).get(KEY) or "[]")
    except (TypeError, ValueError):
        return []
    out = []
    for r in got if isinstance(got, list) else ():
        try:
            b = [float(v) for v in r["bounds"]]
            if len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
                out.append({"id": str(r["id"]), "name": str(r["name"]), "file": str(r["file"]), "bounds": b,
                            "hidden": bool(r.get("hidden"))})  # fmt: skip
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _write(project, rows) -> None:
    project.set_pset(project.ifc_project, "Ridge_Project", {KEY: json.dumps(rows) if rows else ""})


def get(project, ident) -> dict | None:
    return next((r for r in rasters(project) if r["id"] == str(ident)), None)


def by_name(project, name) -> dict | None:
    return next((r for r in rasters(project) if r["name"] == str(name)), None)


def file_for(project, name) -> Path:
    """Where the picture of a layer of this name is written: Ridge Files › Rasters › <name>.png."""
    from . import team

    if project.path is None:
        raise ValueError("Save the project first: a raster's picture is kept beside it, in Ridge Files")
    safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(name)).strip(" .") or "raster"
    return team.folder(project.path, FOLDER) / f"{safe}.png"


def path_of(project, r) -> Path | None:
    """The picture's file, None when it is not there (or the project has no file yet)."""
    if project.path is None:
        return None
    p = from_rel(Path(project.path).parent, r["file"])
    return p if p.exists() else None


def add(project, name, file, bounds) -> str:
    """A raster's picture kept (again: one of the same name is the same raster, its picture and rectangle the new
    ones). file: the picture, inside the project's folder; bounds: (x0, y0, x1, y1) local. Returns its id."""
    b = [round(float(v), 3) for v in bounds]
    if not (b[2] > b[0] and b[3] > b[1]):
        raise ValueError("A raster covers some ground: its rectangle is empty")
    rel = Path(file).resolve().relative_to(Path(project.path).parent.resolve()).as_posix()
    rows = rasters(project)
    old = next((r for r in rows if r["name"] == str(name)), None)
    if old is not None:
        old.update(file=rel, bounds=b)
        _write(project, rows)
        return old["id"]
    ident = uuid.uuid4().hex[:12]
    rows.append({"id": ident, "name": str(name), "file": rel, "bounds": b, "hidden": False})
    _write(project, rows)
    return ident


def remove(project, ident) -> str:
    """A raster taken off the project (its picture's file is left where it is). Returns what to say."""
    rows = rasters(project)
    r = next((x for x in rows if x["id"] == str(ident)), None)
    if r is None:
        raise ValueError("That raster is not in the project")
    rows.remove(r)
    _write(project, rows)
    return f"{r['name']} is no longer draped (its picture stays in Ridge Files › {FOLDER})"


def set_hidden(project, ident, hidden: bool) -> bool:
    rows = rasters(project)
    r = next((x for x in rows if x["id"] == str(ident)), None)
    if r is None or r["hidden"] == bool(hidden):
        return False
    r["hidden"] = bool(hidden)
    _write(project, rows)
    return True


def picture_size(bounds, most: int = MAX_PIXELS) -> tuple:
    """(width, height) in pixels of the picture of a rectangle: its longer side `most`, the other in proportion."""
    w, h = float(bounds[2] - bounds[0]), float(bounds[3] - bounds[1])
    if w >= h:
        return most, max(int(round(most * h / w)), 1)
    return max(int(round(most * w / h)), 1), most


def drape(bounds, sample, cells: int = 320, over: bool = True):
    """A grid over the rectangle on the ground: (verts (n, 3), faces (m, 4), uv (n, 2)). sample(xy (k, 2)) -> z;
    where there is no ground a cell is left out. cells: along its longer side. over: each corner takes the highest
    ground of itself and the corners round it, so rough ground between two corners does not poke through the
    picture (seen on Site E's copy in a real window: a picture draped at each corner's own height was mostly
    hidden); False: each corner's own height."""
    import numpy as np

    x0, y0, x1, y1 = (float(v) for v in bounds)
    w, h = x1 - x0, y1 - y0
    nx = max(int(round(cells * w / max(w, h))), 1)
    ny = max(int(round(cells * h / max(w, h))), 1)
    gx, gy = np.meshgrid(np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1))
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    z = np.asarray(sample(xy), float)
    ok = np.isfinite(z)
    if over:
        grid = np.where(ok, z, -np.inf).reshape(ny + 1, nx + 1)
        pad = np.pad(grid, 1, constant_values=-np.inf)
        high = np.max([pad[a : a + ny + 1, b : b + nx + 1] for a in range(3) for b in range(3)], axis=0)
        z = np.where(ok, high.ravel(), np.nan)
    idx = np.arange(len(xy)).reshape(ny + 1, nx + 1)
    quads = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], axis=-1).reshape(-1, 4)
    quads = quads[ok[quads].all(axis=1)]
    used = np.unique(quads)
    new = np.full(len(xy), -1, int)
    new[used] = np.arange(len(used))
    verts = np.column_stack([xy[used], z[used]])
    uv = np.column_stack([(xy[used, 0] - x0) / w, (xy[used, 1] - y0) / h])
    return verts, new[quads], uv
