"""The terrain colored by its elevation (0.26, Fen 261204: "under contours overlay, could we have
a toggle to visualize the terrain by elevation, so the higher the elevation goes the color changes?
... Colors would be continuous, blending cleanly, and the default could be standard elevation
colors"; "the site's own lowest to highest is fine").

Five colors, lowest to highest, blended evenly between; stretched over the shown terrain's own
lowest and highest ground, so a site with ten feet of relief uses all of them. The colors are the
project's (Ridge_Project.ElevationColours, kept only when they differ from Ridge's); whether they
are shown is each app's view."""

from __future__ import annotations

import json

from .pset_cache import cached_pset

# the classic map tints: lowland green, through yellow and brown, to pale high ground
DEFAULT = ("#3b8f4a", "#a9cf7a", "#f3e79b", "#c08f5c", "#f6f1ea")
NAMES = ("Lowest", "Low", "Middle", "High", "Highest")


def _hex(value) -> str:
    """ "#rrggbb" from a hex text or an (r, g, b) of 0 to 1; ValueError for anything else."""
    if isinstance(value, str):
        v = value.strip().lstrip("#")
        if len(v) == 6 and all(c in "0123456789abcdefABCDEF" for c in v):
            return "#" + v.lower()
        raise ValueError(f"“{value}” isn't a color (like #a9cf7a)")
    r, g, b = (min(max(float(c), 0.0), 1.0) for c in tuple(value)[:3])
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


def rgb(hexc: str) -> tuple:
    v = _hex(hexc)[1:]
    return tuple(int(v[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def stops(project) -> list:
    """The project's five colors, lowest first (Ridge's unless the project changed them)."""
    raw = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("ElevationColours") if project else None
    try:
        own = [_hex(c) for c in json.loads(raw)] if raw else None
    except (ValueError, TypeError):
        own = None
    return own if own and len(own) == len(DEFAULT) else list(DEFAULT)


def set_stop(project, index: int, colour) -> list:
    """One of the five colors changed. Returns them all."""
    now = stops(project)
    now[int(index)] = _hex(colour)
    project.set_pset(project.ifc_project, "Ridge_Project",
                     {"ElevationColours": None if tuple(now) == DEFAULT else json.dumps(now)})  # fmt: skip
    return now


def reset(project) -> list:
    project.set_pset(project.ifc_project, "Ridge_Project", {"ElevationColours": None})
    return list(DEFAULT)


def colour_at(share: float, colours=DEFAULT) -> tuple:
    """The (r, g, b) a share of the way (0 to 1) from the lowest ground to the highest."""
    n = len(colours) - 1
    x = min(max(float(share), 0.0), 1.0) * n
    i = min(int(x), n - 1)
    a, b = rgb(colours[i]), rgb(colours[i + 1])
    f = x - i
    return tuple(a[k] + (b[k] - a[k]) * f for k in range(3))


def ramp(low: float, high: float, colours=DEFAULT) -> list:
    """[(elevation, "#rrggbb")] for a renderer that blends between entries itself."""
    low, high = float(low), float(high)
    if high <= low:
        high = low + 1e-6
    n = len(colours) - 1
    return [(low + (high - low) * k / n, _hex(c)) for k, c in enumerate(colours)]
