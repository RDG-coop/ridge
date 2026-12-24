"""Where the test site is: every test coordinate is a distance from its south-west corner, never a real place.

RIDGE_SITE_DATA (the made-up site from tools/make_sample_site.py, or RDG's own sample) holds a file SITE_ANCHOR.txt:
one line, the easting and northing of that corner in the site's coordinate system (EPSG:6590, US survey feet). The
made-up site writes its own, at an invented place; RDG's sample has one added beside its data, kept private. No real
site's coordinates are written in the repository (AGENTS.md, rule 4). Without site data the invented place is used.

A copy of this module is in each suite's tests folder (core, qgis, blender): keep them the same.
"""

from __future__ import annotations

import os
from pathlib import Path

MADE_UP = (1700000.0, 500000.0)  # an invented place in EPSG:6590, nobody's site (tools/make_sample_site.py)


def anchor() -> tuple[float, float]:
    """The site's south-west corner (easting, northing), from SITE_ANCHOR.txt beside the site data."""
    data = os.environ.get("RIDGE_SITE_DATA")
    f = Path(data) / "SITE_ANCHOR.txt" if data else None
    if f is not None and f.exists():
        e, n = f.read_text(encoding="utf-8").split()[:2]
        return float(e), float(n)
    return MADE_UP


E0, N0 = anchor()


def E(dx: float) -> float:
    """An easting dx feet east of the site's corner."""
    return E0 + dx


def N(dy: float) -> float:
    """A northing dy feet north of the site's corner."""
    return N0 + dy
