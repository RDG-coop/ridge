"""Operations' results kept on disk (0.104.1; the outside review of 0.102.0, R7's first step).

A regrade remembers each operation's result under a fingerprint of everything it depends on (`regrade._compute`:
the starting terrain, every operation above it, itself), so an unchanged operation is replayed, not run again. That
memory went with the session: the first Refresh after opening a project ran every operation again. Now each result
is also written to Ridge's cache folder for the project (never the IFC, never beside it), and read back when the
memory doesn't have it.

What is kept: the tiles the operation replaced (each before and after, and what it counted for cut and fill), what it
recorded for the panel, the ground it shapes, and what it does beside the tiles, as data (`ALSO`; a result that does
something that can't be said as data is kept in memory only). The file's name adds to the fingerprint Ridge's version
and the ground's own files' fingerprints (the DEM's SHA-256, a lidar mesh's cloud's), so a result is never read for
other code or other ground. A file that can't be read is passed over (said in the log) and the operation runs.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import numpy as np

from . import log

FOLDER = "operations"
KEPT_MB = 400  # the folder kept under this, the files read longest ago removed first
FORMAT = 1

# What an operation does beside the tiles, as data: {name: fn(project, *args)} (regrade.RegradeRun.also's `saved`)
ALSO: dict = {}


def also(name):
    """Register a follow-up an operation's result can name on disk."""

    def put(fn):
        ALSO[name] = fn
        return fn

    return put


def folder(project) -> Path | None:
    if not getattr(project, "path", None):
        return None
    try:
        return project.cache_folder() / FOLDER
    except OSError as e:
        log.caught(e, "the operations' results folder")
        return None


def salt(project) -> str:
    """What a result also depends on beyond its chain: Ridge's version and the ground's own files' fingerprints (the
    DEM's SHA-256; the lidar cloud's, where the mesh is TIN from lidar points)."""
    from . import __version__, survey, terrain_display
    from .pset_cache import cached_pset
    from .util import fingerprint

    dem = (survey.reference(project) or {}).get("SHA256") or ""
    cloud = terrain_display.lidar_cloud(project)
    points = (cached_pset(cloud, "Ridge_PointCloud") or {}).get("Fingerprint") if cloud is not None else ""
    return fingerprint(FORMAT, __version__, dem, points or "")


def _name(chain, salt_) -> str:
    from .util import fingerprint

    return fingerprint(chain, salt_)


def save(project, chain, salt_, result) -> bool:
    """Write one operation's result. False (and nothing written) when it can't be kept on disk."""
    where = folder(project)
    if where is None or any(a is None for a in result.get("saved", [None] * len(result["also"]))):
        return False
    if len(result.get("saved", [])) != len(result["also"]):
        return False
    tins, index = [], {}

    def put(tin):
        if tin is None:
            return -1
        k = index.get(id(tin))
        if k is None:
            k = index[id(tin)] = len(tins)
            tins.append(tin)
        return k

    tiles = []
    for key, tin, counted, before, recorded in result["tiles"]:
        if not (isinstance(key, tuple) and len(key) == 2 and all(isinstance(v, (int, np.integer)) for v in key)):
            return False
        tiles.append([int(key[0]), int(key[1]), put(tin), bool(counted), put(before), put(recorded)])
    region = result.get("region")
    try:
        meta = json.dumps(
            {
                "format": FORMAT,
                "tiles": tiles,
                "info": result["info"],
                "region": region.wkb_hex if region is not None else None,
                "also": result.get("saved", []),
            },
            default=_plain,
        )
    except (TypeError, ValueError):
        return False  # (something it recorded isn't data: kept in memory only)
    arrays = {"meta": np.frombuffer(meta.encode(), dtype=np.uint8)}
    for k, t in enumerate(tins):
        arrays[f"p{k}"], arrays[f"t{k}"], arrays[f"f{k}"] = t.points, t.triangles, t.flags
    try:
        where.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        np.savez(buf, **arrays)
        final = where / f"{_name(chain, salt_)}.npz"
        tmp = final.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(buf.getvalue())
        os.replace(tmp, final)  # (whole or not at all: both apps may keep the same project's results)
    except OSError as e:
        log.caught(e, "keeping an operation's result on disk")
        return False
    _tidy(where)
    return True


def load(project, chain, salt_) -> dict | None:
    """An operation's result written before, or None."""
    where = folder(project)
    if where is None:
        return None
    path = where / f"{_name(chain, salt_)}.npz"
    if not path.is_file():
        return None
    from shapely import wkb

    from .terrain import Tin

    try:
        with np.load(path, allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode())
            if meta.get("format") != FORMAT:
                return None
            n = 1 + max([max(r[2], r[4], r[5]) for r in meta["tiles"]], default=-1)
            tins = [Tin(z[f"p{k}"], z[f"t{k}"], z[f"f{k}"]) for k in range(n)]
        if any(name not in ALSO for name, *_args in meta["also"]):
            return None  # (a follow-up this Ridge doesn't know)
        os.utime(path)  # (read now: kept longest)
    except Exception as e:  # never silently: the operation runs instead
        log.caught(e, f"reading an operation's result kept on disk ({path.name})")
        return None

    def get(k):
        return tins[k] if k >= 0 else None

    saved = [list(s) for s in meta["also"]]
    return {
        "tiles": [((i, j), get(a), counted, get(b), get(r)) for i, j, a, counted, b, r in meta["tiles"]],
        "info": meta["info"],
        "region": wkb.loads(meta["region"], hex=True) if meta.get("region") else None,
        "also": [(lambda s=s: ALSO[s[0]](project, *s[1:])) for s in saved],
        "saved": saved,
    }


def _plain(v):
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return float(v)
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, (set, frozenset)):
        return sorted(v)
    raise TypeError(type(v).__name__)


def _tidy(where: Path) -> None:
    """The folder kept under KEPT_MB: the results read longest ago removed first."""
    try:
        files = [(f.stat().st_mtime, f.stat().st_size, f) for f in where.glob("*.npz")]
    except OSError as e:
        log.caught(e, "tidying the operations' results")
        return
    total = sum(s for _t, s, _f in files)
    for _t, size, f in sorted(files):
        if total <= KEPT_MB * 1e6:
            break
        try:
            f.unlink()
            total -= size
        except OSError as e:
            log.caught(e, "tidying the operations' results")
