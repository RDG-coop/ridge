"""Cut and fill colors, one set for both apps, the reports and the previews (0.22, Fen 261203;
GitHub #4, baswein 261123: "red green cut fill not color blind safe").

Blue for cut and brown for fill: blue against a warm color stays clear for nearly everyone, where
red against green is the pair the commonest color blindness confuses. Pale where the change is
small, full color at depth (ColorBrewer's brown-blue-green and red-blue scales, both rated
color-blind safe, are the source of the two ends)."""

from __future__ import annotations

import numpy as np

CUT_DEEP, CUT_LIGHT = (33, 102, 172), (171, 207, 229)  # deep blue, pale blue
FILL_DEEP, FILL_LIGHT = (140, 81, 10), (223, 194, 125)  # brown, pale tan
CUT_RAMP = (CUT_LIGHT, CUT_DEEP)  # pale to full
FILL_RAMP = (FILL_LIGHT, FILL_DEEP)
WORDS = ("blue", "brown")  # what the legends and hover texts say: cut, fill


def hex_of(rgb) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


def csv_of(rgb) -> str:
    """ "r,g,b" as QGIS's symbol properties take it."""
    return ",".join(str(round(c)) for c in rgb)


def rgb01(dz, full: float, floor: float = 0.0):
    """Colors (n, 3), 0 to 1, for changes dz (cut negative, fill positive): pale near the smallest
    change, full color at `full`. A dz of exactly 0 gives NaN (the caller keeps its own color). floor: the
    smallest change already this far from pale to full (0.58.0: Blender's)."""
    dz = np.asarray(dz, float)
    t = np.clip(floor + (1.0 - floor) * np.abs(dz) / full, 0.0, 1.0)[:, None]
    lc, dc = np.array(CUT_LIGHT) / 255, np.array(CUT_DEEP) / 255
    lf, df = np.array(FILL_LIGHT) / 255, np.array(FILL_DEEP) / 255
    rgb = np.where((dz < 0)[:, None], lc + (dc - lc) * t, lf + (df - lf) * t)
    return np.where((dz == 0)[:, None], np.nan, rgb)
