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
