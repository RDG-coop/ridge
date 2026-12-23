"""Small shared helpers. numpy and the standard library only."""

import hashlib
import json
import math

import numpy as np


def fingerprint(*parts) -> str:
    """Stable short hash of authored inputs, used for change detection."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def clean_value(v):
    """Convert numpy scalars to plain Python; NaN becomes None."""
    if v is None:
        return None
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(float(v)) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def portable_rel(path, folder) -> str:
    """A file's path from a folder as it is kept in the IFC: with forward slashes, whichever system writes it
    (0.105.37, Fen 261223: a project made on Windows and opened on a Mac: "relative paths should find them". They
    were written with Windows' backslashes, "..\\GIS\\scan.copc.laz", and a Mac reads that as one file name).
    Raises ValueError as `os.path.relpath` does when there is no way from one to the other (another drive)."""
    import os

    return os.path.relpath(path, folder).replace("\\", "/")


def from_rel(folder, rel):
    """The file a kept relative path names, from folder, on this system: either kind of slash is read (a path
    written by an older Ridge on Windows has backslashes)."""
    import os
    from pathlib import Path

    return Path(os.path.normpath(Path(folder) / str(rel).replace("\\", "/")))


def file_name(path) -> str:
    """A path's last part, whichever system wrote the path (a Windows path read on a Mac has no "/" in it)."""
    return str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def find_moved(stored, base, rel="") -> str:
    """Where a file kept by its whole path on another computer is on this one, looked for from the folder `base`
    (the folder of the file that remembers it), or "". Tried in turn: the whole path as kept; `rel`, its path
    from `base` when it was kept; its name in `base`; then its last folders under `base` and each folder above it
    (a shared drive is under another root on every computer: "H:/Shared drives/Team/Site/3D/x.ifc" is
    ".../Shared drives/Team/Site/3D/x.ifc" on a Mac)."""
    import os
    from pathlib import Path

    stored = str(stored or "")
    if stored and os.path.isfile(stored):
        return stored
    if not base:
        return ""
    base = Path(base)
    if rel:
        got = from_rel(base, rel)
        if got.is_file():
            return str(got)
    parts = [q for q in stored.replace("\\", "/").split("/") if q and not q.endswith(":")]
    if not parts:
        return ""
    for folder in (base, *list(base.parents)[:8]):
        for n in range(1, min(len(parts), 8) + 1):
            got = folder.joinpath(*parts[-n:])
            if got.is_file():
                return str(got)
            if n > 1 and not folder.joinpath(*parts[-n:-1]).is_dir():
                break  # (that folder is not here: a longer tail will not be either)
    return ""


def cdt_edges(edges):
    """Constraint edges as PythonCDT takes them: a contiguous (n, 2) array of C's `unsigned int`.

    0.105.32 (a colleague's Windows PC, opening a project: "RuntimeError: Incompatible format: expected a
    CDT::VertInd array!"): they were given as numpy's uint32. On Linux and macOS that is `unsigned int`; on Windows
    numpy calls its 32-bit unsigned type `unsigned long`, the same size under another name, and the library, which
    checks the name, refused it. `np.uintc` is `unsigned int` everywhere."""
    import numpy as np

    return np.ascontiguousarray(np.asarray(edges).reshape(-1, 2), dtype=np.uintc)
