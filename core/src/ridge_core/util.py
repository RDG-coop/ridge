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


def cdt_edges(edges):
    """Constraint edges as PythonCDT takes them: a contiguous (n, 2) array of C's `unsigned int`.

    0.105.32 (a colleague's Windows PC, opening a project: "RuntimeError: Incompatible format: expected a
    CDT::VertInd array!"): they were given as numpy's uint32. On Linux and macOS that is `unsigned int`; on Windows
    numpy calls its 32-bit unsigned type `unsigned long`, the same size under another name, and the library, which
    checks the name, refused it. `np.uintc` is `unsigned int` everywhere."""
    import numpy as np

    return np.ascontiguousarray(np.asarray(edges).reshape(-1, 2), dtype=np.uintc)
