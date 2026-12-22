"""The terrain colored by its elevation (0.26, Fen 261204)."""

import pytest

from ridge_core import elevation, panel
from ridge_core.project import RidgeProject


def test_five_colours_blend_evenly_from_the_lowest_ground_to_the_highest():
    c = elevation.DEFAULT
    assert elevation.colour_at(0.0) == pytest.approx(elevation.rgb(c[0]))
    assert elevation.colour_at(1.0) == pytest.approx(elevation.rgb(c[-1]))
    assert elevation.colour_at(0.5) == pytest.approx(elevation.rgb(c[2]))
    mid = elevation.colour_at(0.125)  # halfway between the first two: an even blend, no step
    a, b = elevation.rgb(c[0]), elevation.rgb(c[1])
    assert mid == pytest.approx(tuple((x + y) / 2 for x, y in zip(a, b)))
    assert elevation.colour_at(-3) == elevation.colour_at(0) and elevation.colour_at(7) == elevation.colour_at(1)
    r = elevation.ramp(100.0, 140.0)  # stretched over the site's own range
    assert [z for z, _c in r] == [100.0, 110.0, 120.0, 130.0, 140.0] and [h for _z, h in r] == list(c)
    assert elevation.ramp(5.0, 5.0)[-1][0] > 5.0  # (flat ground: still a ramp)


def test_the_colours_are_the_projects_and_ridges_until_changed():
    p = RidgeProject.create("Site", 2249, 700000.0, 2900000.0)
    assert elevation.stops(p) == list(elevation.DEFAULT)
    view = panel.elevation_options(p)
    assert [f.label for f, _v in view.fields] == list(elevation.NAMES)
    assert [v for _f, v in view.fields] == list(elevation.DEFAULT) and "elevation_reset" in panel.LABELS
    assert elevation.set_stop(p, 0, "#0000FF")[0] == "#0000ff"
    assert elevation.set_stop(p, 4, (1.0, 0.0, 0.0))[4] == "#ff0000"
    assert elevation.stops(p) == ["#0000ff", *elevation.DEFAULT[1:4], "#ff0000"]
    with pytest.raises(ValueError, match="isn't a color"):
        elevation.set_stop(p, 1, "blue-ish")
    assert elevation.reset(p) == list(elevation.DEFAULT) and elevation.stops(p) == list(elevation.DEFAULT)
