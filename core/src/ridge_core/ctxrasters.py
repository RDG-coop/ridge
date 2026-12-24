"""Context rasters (0.105.28, Fen 261222: "raster context ... draped on the terrain? ... say in Context theres
another carrot menu after QGIS called QGIS Rasters").

A raster layer of the QGIS project (an aerial photo, a scanned survey, a web map) shown on Ridge's ground: QGIS
renders the layer as it is styled there to a picture in Ridge Files › Rasters, and the project keeps a line about
it (its name, the picture's file, the rectangle of ground it covers). Blender drapes the picture on the terrain.
The raster itself is never copied into the IFC and never read by Ridge: only QGIS's picture of it. A fact of the
site, the same in every design state (as the rest of Context).

0.105.42 (Fen 261223: "could this also just be rasters, and allow you to open a raster from a tif file? And could
this have transparency, and by default be wrapped to the terrain?"): a GeoTIFF in the project's own coordinate
system added straight from its file (`add_file`: where it lies is read from the file's own tags, or the world file
beside it, with nothing but Python, so Blender can; the file is named by its path from the project, never copied),
and each raster's opacity.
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
                            "hidden": bool(r.get("hidden")),
                            "opacity": min(max(float(r.get("opacity", 1.0)), 0.0), 1.0),
                            "source": str(r.get("source") or "qgis")})  # fmt: skip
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
        old.update(file=rel, bounds=b, source="qgis")
        _write(project, rows)
        return old["id"]
    ident = uuid.uuid4().hex[:12]
    rows.append({"id": ident, "name": str(name), "file": rel, "bounds": b, "hidden": False, "opacity": 1.0,
                 "source": "qgis"})  # fmt: skip
    _write(project, rows)
    return ident


def set_opacity(project, ident, opacity: float) -> bool:
    """How much of the ground shows through a raster: 1 none of it, 0 all of it. Returns whether it changed."""
    value = round(min(max(float(opacity), 0.0), 1.0), 3)
    rows = rasters(project)
    r = next((x for x in rows if x["id"] == str(ident)), None)
    if r is None:
        raise ValueError("That raster is not in the project")
    if abs(r["opacity"] - value) < 1e-9:
        return False
    r["opacity"] = value
    _write(project, rows)
    return True


def add_file(project, path, name=None) -> str:
    """A georeferenced picture (a GeoTIFF, or a picture with a world file beside it) draped from its own file. It
    must be in the project's coordinate system and not rotated: Ridge reads where it lies, and nothing else of it
    (no reprojecting here: QGIS does that, Context › Rasters there). The file stays where it is, named by its path
    from the project. One of the same name is the same raster. Returns its id."""
    from .util import portable_rel

    if project.path is None:
        raise ValueError("Save the project first: a raster is named by its path from the project")
    path = Path(path)
    if not path.exists():
        raise ValueError(f"{path.name} is not there")
    frame = picture_frame(path)
    epsg = frame.get("epsg")
    if epsg and int(epsg) != int(project.epsg):
        raise ValueError(f"{path.name} is in EPSG:{epsg}; the project is in EPSG:{project.epsg}. Add it in QGIS "
                         "(Context › Rasters), which draws it in the project's coordinate system")  # fmt: skip
    x0, y0, x1, y1 = frame["bounds"]
    import numpy as np

    lx, ly = project.to_local_xy(np.array([x0, x1], float), np.array([y0, y1], float))
    b = [round(float(v), 3) for v in (min(lx), min(ly), max(lx), max(ly))]
    if not (b[2] > b[0] and b[3] > b[1]):
        raise ValueError(f"{path.name} covers no ground")
    try:
        rel = portable_rel(path.resolve(), Path(project.path).parent.resolve())
    except ValueError:  # (another drive: no way from the project's folder; its whole path, found here only)
        rel = path.resolve().as_posix()
    name = str(name or path.stem)
    rows = rasters(project)
    old = next((r for r in rows if r["name"] == name), None)
    if old is not None:
        old.update(file=rel, bounds=b, source="file")
        _write(project, rows)
        return old["id"]
    ident = uuid.uuid4().hex[:12]
    rows.append({"id": ident, "name": name, "file": rel, "bounds": b, "hidden": False, "opacity": 1.0,
                 "source": "file"})  # fmt: skip
    _write(project, rows)
    return ident


# ---------- where a georeferenced picture lies, read with Python alone

_TIFF_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 16: 8, 17: 8, 18: 8}
_TIFF_CODES = {1: "B", 2: "c", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 11: "f", 12: "d", 16: "Q", 17: "q", 18: "Q"}
_WORLD = (".tfw", ".tifw", ".wld", ".pgw", ".jgw", ".pngw", ".jpgw")


def _tiff_tags(path, wanted) -> dict:
    """The values of the wanted tags of a TIFF's first image ({tag: tuple}); classic TIFF and BigTIFF."""
    import struct

    with open(path, "rb") as f:
        head = f.read(16)
        bo = {b"II": "<", b"MM": ">"}.get(head[:2])
        if bo is None:
            raise ValueError("not a TIFF")
        magic = struct.unpack(bo + "H", head[2:4])[0]
        if magic == 42:
            off, n_fmt, entry, v_fmt = struct.unpack(bo + "I", head[4:8])[0], "H", 12, "I"
        elif magic == 43:
            off, n_fmt, entry, v_fmt = struct.unpack(bo + "Q", head[8:16])[0], "Q", 20, "Q"
        else:
            raise ValueError("not a TIFF")
        f.seek(off)
        n = struct.unpack(bo + n_fmt, f.read(struct.calcsize(n_fmt)))[0]
        raw = f.read(n * entry)
        out = {}
        width = struct.calcsize(v_fmt)
        for k in range(n):
            e = raw[k * entry : (k + 1) * entry]
            tag, kind = struct.unpack(bo + "HH", e[:4])
            if tag not in wanted or kind not in _TIFF_CODES:
                continue
            count = struct.unpack(bo + v_fmt, e[4 : 4 + width])[0]
            size = _TIFF_SIZES[kind] * count
            field = e[4 + width :]
            if size <= width:
                data = field[:size]
            else:
                f.seek(struct.unpack(bo + v_fmt, field)[0])
                data = f.read(size)
            out[tag] = struct.unpack(bo + _TIFF_CODES[kind] * count, data)
    return out


def picture_frame(path) -> dict:
    """Where a georeferenced picture lies: {"bounds": (x0, y0, x1, y1) in its own coordinates, "width", "height",
    "epsg" (None when it does not say)}. A GeoTIFF's own tags (its pixel scale and tie point, or its matrix), else
    the world file beside it. Raises ValueError, in words, when it says nowhere, or is rotated."""
    path = Path(path)
    tags = {}
    if path.suffix.lower() in (".tif", ".tiff"):
        try:
            tags = _tiff_tags(path, {256, 257, 33550, 33922, 34264, 34735})
        except (ValueError, OSError) as e:
            raise ValueError(f"{path.name} can't be read as a TIFF ({e})") from None
    w = int(tags[256][0]) if 256 in tags else None
    h = int(tags[257][0]) if 257 in tags else None
    epsg, point = None, False
    keys = tags.get(34735) or ()
    for k in range(4, len(keys) - 3, 4):
        kid, where, _count, value = keys[k : k + 4]
        if where != 0:
            continue
        if kid == 1025:
            point = value == 2  # (a pixel is a point at its middle, not an area from its corner)
        elif kid == 3072 or (kid == 2048 and epsg is None):
            epsg = int(value) if 0 < int(value) < 32767 else epsg
    frame = None
    if 33550 in tags and 33922 in tags and w and h:
        sx, sy = float(tags[33550][0]), float(tags[33550][1])
        i, j, _k, x, y = (float(v) for v in tags[33922][:5])
        frame = (x - i * sx, y + j * sy, sx, sy)
    elif 34264 in tags and w and h:
        m = [float(v) for v in tags[34264]]
        if abs(m[1]) > 1e-12 or abs(m[4]) > 1e-12:
            raise ValueError(f"{path.name} is rotated: Ridge drapes pictures that lie square to the map")
        frame = (m[3], m[7], m[0], -m[5])
    if frame is not None and point:
        frame = (frame[0] - frame[2] / 2.0, frame[1] + frame[3] / 2.0, frame[2], frame[3])
    if frame is None:
        world = next((path.with_suffix(s) for s in _WORLD if path.with_suffix(s).exists()), None)
        if world is None:
            raise ValueError(f"{path.name} does not say where it lies (no GeoTIFF tags, no world file beside it)")
        if not (w and h):
            w, h = _picture_size_of(path)
        try:
            a, d, b, e, c, f6 = (float(x) for x in world.read_text(encoding="utf-8").split()[:6])
        except ValueError:
            raise ValueError(f"{world.name} is not a world file (six numbers)") from None
        if abs(d) > 1e-12 or abs(b) > 1e-12:
            raise ValueError(f"{path.name} is rotated: Ridge drapes pictures that lie square to the map")
        frame = (c - a / 2.0, f6 - e / 2.0, a, -e)  # (a world file gives the middle of the first pixel)
    x0, y1, sx, sy = frame
    if sx <= 0 or sy <= 0:
        raise ValueError(f"{path.name} has no size on the ground")
    return {"bounds": (x0, y1 - h * sy, x0 + w * sx, y1), "width": w, "height": h, "epsg": epsg}


def _picture_size_of(path) -> tuple:
    """(width, height) of a PNG or JPEG in pixels, from its header."""
    import struct

    with open(path, "rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                mark = f.read(4)
                if len(mark) < 4:
                    break
                code, size = mark[1], struct.unpack(">H", mark[2:4])[0]
                if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
                    hh, ww = struct.unpack(">HH", f.read(5)[1:5])
                    return ww, hh
                f.seek(size - 2, 1)
    raise ValueError(f"{Path(path).name}: its size in pixels can't be read (a TIFF, a PNG or a JPEG)")


def remove(project, ident) -> str:
    """A raster taken off the project (its picture's file is left where it is). Returns what to say."""
    rows = rasters(project)
    r = next((x for x in rows if x["id"] == str(ident)), None)
    if r is None:
        raise ValueError("That raster is not in the project")
    rows.remove(r)
    _write(project, rows)
    if r["source"] == "file":
        return f"{r['name']} is no longer draped (its file is where it was)"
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
