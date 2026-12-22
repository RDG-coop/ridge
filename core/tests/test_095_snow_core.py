"""0.95.0 (Fen 261218): snow. "I think we can assume that any "hardscape" would be shoveled or plowed. If its possible
to take that volume of snow and load it say 3-5 feet next to the hardscapes that would be amazing." On the flat test
site: the depth from the winter typed in or Daymet's (a made-up answer: nothing is fetched here), a patio cleared and
its snow piled beside it (or on a pile area), deeper in the lee of a bank, shallower on a steep one."""

import json

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import hardscape, plantlife, snow, states

DAYMET = """Latitude: 42.0  Longitude: -72.0
X & Y on Lambert Conformal Conic: 1 1
Tile: 11935
Elevation: 300 meters
All years; all variables; Daymet Software Version 4.0; Daymet Data Version 4.0.

year,yday,swe (kg/m^2)
""" + "\n".join(
    f"{y},{d},{max(0.0, 60.0 - abs(((d + 50) % 365) - 75)):.1f}" for y in (2021, 2022, 2023) for d in range(1, 366)
)  # (a made-up winter: deepest about Jan 25, 60 mm of water)


def test_the_winter_typed_in_and_from_daymet(flat):  # noqa: F811
    p = flat
    assert snow.settings(p)["Source"] == "typed"
    mid = plantlife.day_of_year("0101")
    assert snow.depth_in(p, mid) > 6 and snow.depth_in(p, plantlife.day_of_year("0701")) == 0.0
    daily = snow.parse_daymet(DAYMET)
    assert sorted(daily) == [2021, 2022, 2023] and len(daily[2021]) == 365
    p.set_site_latlon(42.0, -72.0)
    said = snow.get_winter_weather(p, fetch=lambda lat, lon: daily)
    assert said.startswith("Winter weather from Daymet, 2021–2023")
    assert snow.settings(p)["Source"] == "daymet"
    assert snow.depth_in(p, 25) == pytest.approx(60.0 / snow.DENSITY / 25.4, rel=0.01)
    assert snow.depth_in(p, 200) == 0.0
    with pytest.raises(snow.SnowError):
        snow.parse_daymet("nothing here")
    with pytest.raises(snow.SnowError):
        snow.set_setting(p, "PileHeight", 7)


def test_hardscape_is_cleared_and_piled_beside_it(flat):  # noqa: F811
    p = flat
    p.set_site_latlon(42.0, -72.0)
    snow.set_setting(p, "PeakDepth", 18.0)
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (40, 0), (40, 20), (0, 20)])
    day = plantlife.day_of_year("0115")
    s = snow.grid(p, states.BASE, day)
    g = s.grid
    on = g.inside(shapely.box(2, 2, 38, 18))
    assert s.base > 0 and np.all(s.depth.ravel()[on] == 0)  # (cleared)
    assert s.cleared > 0 and s.piled == pytest.approx(s.cleared, rel=0.02)  # (all of it piled)
    ring = g.inside(shapely.box(-12, -12, 52, 32).difference(shapely.box(0, 0, 40, 20)))
    far = g.inside(shapely.box(100, 100, 140, 120))
    assert s.depth.ravel()[ring].max() > s.depth.ravel()[far].max()  # (a bank beside it)
    assert s.depth.ravel()[ring].max() <= 4.0 + 1e-6 + s.base * 2.5  # (no higher than the pile height over the snow)
    lines = snow.lines(p, s)
    assert any(t.startswith("Cleared from the hardscape") and "beside it" in t for t in lines)
    # on pile areas instead
    snow.set_setting(p, "PileWhere", "areas")
    snow.add_pile_area(p, shapely.box(100, 100, 140, 120))
    s2 = snow.grid(p, states.BASE, day)
    assert s2.depth.ravel()[far].mean() > s.depth.ravel()[far].mean() + 0.1
    assert s2.piled == pytest.approx(s2.cleared, rel=1e-6)
    v, q = snow.surface(s2, 0.01)
    assert len(q) and v[:, 2].max() > 0
    del patio


def test_summer_has_no_snow(flat):  # noqa: F811
    s = snow.grid(flat, states.BASE, plantlife.day_of_year("0715"))
    assert s.base == 0 and not s.depth.any() and s.notes == ["No snow on the ground that day"]


def test_the_wind_drifts_in_the_lee_of_a_wall_of_ground():
    """Sx on a little grid: a ridge across the wind; the cells just downwind of it are sheltered (positive), the
    ridge's windward face open (negative)."""
    from ridge_core.water import Grid

    z = np.zeros((20, 20))
    z[:, 8:10] = 3.0  # (a bank running north-south)
    g = Grid(z, 0.0, 0.0, 1.0)
    sx = snow._shelter(g, z.copy(), 270.0, 15.0)  # (the wind from the west)
    assert sx[10, 12] > 5 and sx[10, 5] <= 0.5
    json.dumps(snow.DEFAULTS)


def test_the_panel_never_works_the_snow_out(flat):  # noqa: F811
    """0.96.0 (Fen's log, 261219: the Seasons panel took 0.3 s each time Blender drew it)."""
    from test_grading import _session

    p = flat
    s = _session(p)
    snow.set_setting(p, "On", True)
    s.timeline.season_day = plantlife.day_of_year("0120")
    s.kept_options("seasons", "snow")
    assert s.water._snow is None  # (not worked out by the panel)
    s.water.snow_result()
    assert s.water.snow_known() is not None
    assert any(t.startswith("On open, level ground") for t in s.kept_options("seasons", "snow").lines)
