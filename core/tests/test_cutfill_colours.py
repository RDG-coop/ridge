"""Cut and fill colors (0.22, Fen 261203; GitHub #4: "red green cut fill not color blind safe")."""

import numpy as np

from ridge_core import cutfill_colours as cc
from ridge_core import report

# Viénot, Brettel and Mollon's simulation of the two red-green colour blindnesses (linear RGB)
SIMULATE = {
    "protanopia": np.array([[0.11238, 0.88762, 0.0], [0.11238, 0.88762, 0.0], [0.00401, -0.00401, 1.0]]),
    "deuteranopia": np.array([[0.29275, 0.70725, 0.0], [0.29275, 0.70725, 0.0], [-0.02234, 0.02234, 1.0]]),
}


def _linear(rgb):
    c = np.asarray(rgb, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def test_cut_is_blue_and_fill_brown_everywhere():
    """Fen 261203: "brown for fill and blue for cut"."""
    r, g, b = cc.CUT_DEEP
    assert b > r and b > g  # blue
    r, g, b = cc.FILL_DEEP
    assert r > g > b  # brown
    assert report.CUT == cc.hex_of(cc.CUT_DEEP) and report.FILL == cc.hex_of(cc.FILL_DEEP)
    assert report.CUT_RAMP == cc.CUT_RAMP and report.FILL_RAMP == cc.FILL_RAMP


def test_cut_and_fill_stay_apart_for_red_green_colour_blindness():
    for name, m in SIMULATE.items():
        for a, b in ((cc.CUT_DEEP, cc.FILL_DEEP), (cc.CUT_LIGHT, cc.FILL_LIGHT)):
            seen_a, seen_b = m @ _linear(a), m @ _linear(b)
            assert np.abs(seen_a - seen_b).max() > 0.2, name  # (red 170,25,25 and green 25,130,45: 0.04)
