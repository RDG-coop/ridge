"""Stairs (0.46, Fen 261210): free-standing, or in an Alignment between two stations; rise, run, width and structure
depth; risers all equal and none higher than the rise; too steep said, not hidden."""

import numpy as np
import pytest
import shapely
from test_hardscape import TILE, _flat

from ridge_core import grading, hardscape, profiles, stairs, states, stations, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler
from conftest import EPSG, ORIGIN


@pytest.fixture
def slope():
    z, gt = _flat(slope=0.25)  # rising 1 in 4 to the east
    p = RidgeProject.create("Stairs", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    return p


def test_the_flight_has_equal_risers_none_higher_than_the_rise():
    f = stairs.flight(10.0, 0.0, 4.0, 0.5, 1.0)  # 4 ft up in 10 ft, 6" risers, 12" runs
    assert f.n == 8 and f.rise == pytest.approx(0.5) and f.run == pytest.approx(1.25) and not f.problem
    f = stairs.flight(10.0, 0.0, 4.1, 0.5, 1.0)
    assert f.n == 9 and f.rise < 0.5 and f.rise == pytest.approx(4.1 / 9)
    steep = stairs.flight(4.0, 0.0, 4.0, 0.5, 1.0)  # 8 risers in 4 ft: runs of 6"
    assert steep.n == 8 and "Too steep" in steep.problem and '6.0"' in steep.problem


def test_free_standing_stairs_walk_up_the_slope_as_solid_steps(slope):
    p = slope
    el = hardscape.add(p, hardscape.STAIRS, "Garden steps", coords=[(0.0, 0.0), (12.0, 0.0)], Width=4.0)
    assert el.is_a("IfcStair") and el.PredefinedType == "STRAIGHT_RUN_STAIR"
    assert el in hardscape.elements(p, states.BASE)
    [s] = hardscape.solids(p, el, states.BASE)
    g = np.asarray([float(x) for x in GradeSampler(p, states.BASE).sample([[0.0, 0.0], [12.0, 0.0]])])
    rise_total = g[1] - g[0]  # 3 ft over 12 ft
    tops = np.unique(np.round(s.verts[:, 2], 4))
    assert s.verts[:, 2].max() == pytest.approx(g[1], abs=1e-3)  # the last tread at the top
    assert len(tops) >= 2 * int(np.ceil(rise_total / 0.5))  # a top and a bottom per step
    _v, _f, _o, fl = hardscape.stair_flight(p, el, states.BASE, GradeSampler(p, states.BASE))
    assert fl.n == 6 and fl.rise == pytest.approx(0.5, abs=0.01) and fl.run == pytest.approx(2.0)
    assert s.verts[:, 2].min() == pytest.approx(g[0] - 4.0 / 12.0, abs=1e-3)  # the structure depth below
    assert hardscape.footprint(p, el, states.BASE).area == pytest.approx(48.0, rel=0.01)
    assert "6 risers" in stairs.say(p, fl)
    hardscape.edit(p, el, states.BASE, Run=30.0)  # 30" runs won't fit 6 risers in 12 ft
    assert "Too steep" in stairs.say(p, hardscape.stair_flight(p, el, states.BASE, GradeSampler(p, states.BASE))[3])


def test_stairs_in_an_alignment_between_two_stations(slope):
    p = slope
    lin = grading.add_linear(p, np.array([[-20.0, 5.0, 0.0], [20.0, 5.0, 0.0]]), ZMode="project",
                             profile=profiles.Profile("Path 4'", 4.0, 3.0, 3.0))  # fmt: skip
    _el, a = stations.add(p, lin, states.BASE, stations.NUMBER, station=10.0)
    _el, b = stations.add(p, lin, states.BASE, stations.NUMBER, station=22.0)
    refresh(p)
    st = hardscape.add(p, hardscape.STAIRS, "Path steps", follows=grading.tag_of(lin), FromStation=a, ToStation=b)
    xy, z0, z1 = hardscape.stair_line(p, st, states.BASE, GradeSampler(p, states.BASE))
    assert shapely.LineString(xy).length == pytest.approx(12.0, abs=0.01) and z1 > z0
    [s] = hardscape.solids(p, st, states.BASE)
    assert hardscape.footprint(p, st, states.BASE).area == pytest.approx(48.0, rel=0.02)  # the path's 4 ft base
    assert s.verts[:, 2].max() == pytest.approx(z1, abs=1e-3)


def test_the_stairs_options_and_adding_them_between_stations(slope):
    from test_grading import _session

    from ridge_core import panel

    p = slope
    lin = grading.add_linear(p, np.array([[-20.0, 5.0, 0.0], [20.0, 5.0, 0.0]]), ZMode="project",
                             profile=profiles.Profile("Path 4'", 4.0, 3.0, 3.0))  # fmt: skip
    _el, a = stations.add(p, lin, states.BASE, stations.NUMBER, station=10.0)
    _el, b = stations.add(p, lin, states.BASE, stations.NUMBER, station=22.0)
    s = _session(p)
    with pytest.raises(ValueError, match="two stations"):
        s.hardscape.add_stairs_between(lin.GlobalId, a, "")
    guid = s.hardscape.add_stairs_between(lin.GlobalId, a, b)
    v = s.hardscape.hardscape_options(guid)
    keys = [f.key for f, _v in v.fields]
    assert {"Rise", "Run", "Depth", "FromStation", "ToStation", "Width"} <= set(keys)
    assert "TopElevation" not in keys and "Offset" not in keys and "Side" not in keys
    assert any("risers" in t for t in v.lines)
    s.hardscape.set_hardscape_option(guid, "Rise", 7.0)
    assert hardscape.params(p.model.by_guid(guid))["Rise"] == 7.0
    free = s.hardscape.add_hardscape("Stairs", "Steps", "", [(0.0, -10.0), (8.0, -10.0)], Width=3.0)
    keys = [f.key for f, _v in s.hardscape.hardscape_options(free).fields]
    assert "TopElevation" in keys and "FromStation" not in keys
    lin_hs = s.hardscape.add_hardscape("Linear", "Walk", "", [(0.0, -20.0), (8.0, -20.0)], Width=3.0)
    assert not set(panel.STAIRS_KEYS) & {f.key for f, _v in s.hardscape.hardscape_options(lin_hs).fields}
