"""Slope Analysis (0.18.7, Fen 261201): the terrain colored by its slope, in classes with hard
breaks between them ("for breaks 0-2 and 2-5, the color would change immediately when it
passes 2%, not fade").

The breaks and their colors are the project's own, kept in the IFC (Ridge_SlopeAnalysis on the
IfcProject: one JSON list, [[upper %, "#rrggbb"], ...], the last class open-ended with no
upper), so every app and everyone working on the file sees the same classes. Showing it is a view
setting of the session. Each app draws it its own way from the same breaks: QGIS a slope raster
(GDAL's slope, in percent) with a discrete color ramp; Blender the terrain's material, its slope
from each point's normal through a constant color ramp."""

from __future__ import annotations

import json

import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_SlopeAnalysis"

# Fen 261201's breaks, with colours near his shader's
DEFAULT = (
    (2.0, "#fffaeb"),  # < 2%: near white
    (5.0, "#28aaaa"),  # teal
    (100.0 / 12.0, "#28aa28"),  # 8.333% (1:12): green
    (10.0, "#aaaa32"),  # olive
    (15.0, "#aa5a1e"),  # brown-orange
    (25.0, "#b41414"),  # red
    (33.0, "#aa1eaa"),  # magenta
    (50.0, "#5a14aa"),  # purple
    (None, "#141496"),  # > 50%: deep blue
)


def _check_colour(c) -> str:
    s = str(c or "").strip()
    if not s.startswith("#"):
        s = "#" + s
    if len(s) != 7 or any(ch not in "0123456789abcdefABCDEF" for ch in s[1:]):
        raise ValueError(f"“{c}” isn't a color: write it #rrggbb")
    return s.lower()


def breaks(project) -> list[tuple[float | None, str]]:
    """[(upper %, "#rrggbb")], ascending, the last with no upper (open-ended)."""
    raw = (cached_pset(project.ifc_project, PSET) or {}).get("Breaks")
    try:
        got = [(None if u is None else float(u), _check_colour(c)) for u, c in json.loads(raw)] if raw else None
    except (TypeError, ValueError):
        got = None
    return got or list(DEFAULT)


def set_breaks(project, items) -> None:
    items = [(None if u is None else float(u), _check_colour(c)) for u, c in items]
    ups = [u for u, _c in items if u is not None]
    if any(u <= 0 for u in ups):
        raise ValueError("A slope break is above 0%")
    if len(set(ups)) != len(ups):
        raise ValueError("Two slope breaks at the same slope")
    closed = sorted([(u, c) for u, c in items if u is not None])
    last = next((c for u, c in items if u is None), DEFAULT[-1][1])
    project._set_pset(project.ifc_project, PSET, {"Breaks": json.dumps([*closed, (None, last)])})


def label(items, i) -> str:
    """ "< 2%", "2–5%", "> 50%"."""

    def num(v):
        return f"{v:.3f}".rstrip("0").rstrip(".")

    def pct(v):
        return num(v) + "%"

    u = items[i][0]
    lo = items[i - 1][0] if i > 0 else None
    if lo is None and u is not None:
        return f"< {pct(u)}"
    if u is None:
        return f"> {pct(lo)}" if lo is not None else "All slopes"
    return f"{num(lo)}–{pct(u)}"


def classify(slope_pct, items) -> np.ndarray:
    """The class of each slope (percent): 0 for under the first break, … (a slope exactly at a
    break goes to the class above it: "passes 2%")."""
    ups = np.array([u for u, _c in items if u is not None], float)
    return np.searchsorted(ups, np.asarray(slope_pct, float), side="right")


def rgb(colour: str) -> tuple[float, float, float]:
    c = _check_colour(colour)
    return tuple(int(c[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
