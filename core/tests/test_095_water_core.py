"""0.95.0 (Fen 261218): Water: "if we have a pond with an outlet, being able to model water filling the pond, then
seeing at what point and how it would flow down out of the drainage". A made-up slope falling east with two bowls
dug in it, one above the other: the upper one fills and spills, the water runs down into the lower one."""

import numpy as np
import pytest
import shapely
from test_hardscape import ORIGIN, TILE, _flat

from ridge_core import states, terrain, water, wetness
from ridge_core.project import RidgeProject

BOWLS = ((-100.0, 0.0, 4.0), (60.0, 0.0, 6.0))  # (x, y local, depth ft): the upper (west) one, the lower one
R = 30.0  # their radius


def _site():
    z, gt = _flat(z0=300.0, slope=-0.02)  # (falls 2% to the east)
    rows, cols = z.shape
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    x = gt[0] + (jj + 0.5) * gt[1] - ORIGIN[0]
    y = gt[3] + (ii + 0.5) * gt[5] - ORIGIN[1]
    for bx, by, d in BOWLS:
        r = np.hypot(x - bx, y - by)
        z = z - np.where(r < R, d * (1 - (r / R) ** 2), 0.0)
    p = RidgeProject.create("Water", 6590, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    return p


@pytest.fixture(scope="module")
def site():
    return _site()


def test_the_low_spots_and_the_way_down():
    """Priority-flood on a little grid: a pit fills to its rim's lowest cell; each cell drains somewhere."""
    z = np.full((5, 5), 10.0)
    z[2, 2] = 7.0
    z[2, 3] = 9.0  # (the rim's lowest way out is 9: east)
    z[2, 4] = 8.5
    f = water.fill(z)
    assert f[2, 2] == 9.0 and f[2, 3] == 9.0 and f[0, 0] == 10.0
    fe = water.fill(z, eps=1e-3)
    rec = water.receivers(fe)
    assert rec[2 * 5 + 2] >= 0  # (the pit's floor has a way down, through the filled flat)


def test_a_pond_fills_spills_and_runs_into_the_one_below(site):
    p = site
    upper = water.add(p, shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper pond")
    water.add(p, shapely.Point(BOWLS[1][:2]).buffer(R + 5), "Lower pond")
    assert [q["name"] for q in water.ponds(p)] == ["Upper pond", "Lower pond"]
    # a level given: the spill point and its storage
    water.set_value(p, upper, "WaterBy", "level")
    water.set_value(p, upper, "WaterLevel", 1e6)  # (above its bank: it spills there, said)
    w = water.work_out(p, states.BASE, only={upper})
    [u] = w.ponds
    assert u.spill_xy[0] > BOWLS[0][0]  # (it spills on its east, downhill side)
    bowl_v = np.pi * R**2 * BOWLS[0][2] / 2  # (a paraboloid's volume, the bowl dug)
    assert 0.3 * bowl_v < u.storage < 1.1 * bowl_v
    assert any("above its lowest bank" in t for t in u.notes)  # (0.99.0: and the rest spills on)
    assert [v for _l, _a, v in u.table] == sorted(v for _l, _a, v in u.table)  # (the table rises)
    f = w.flows[0]  # (0.99.0: a level far over its bank pours on, through every low spot below: several)
    assert f.line[-1][0] > u.spill_xy[0] and f.line[0][2] >= f.line[-1][2]  # (down to the east)
    # the design storm: a big one overfills the upper pond, and its overflow reaches the lower one
    water.set_value(p, upper, "WaterBy", "storm")
    w = water.work_out(p, states.BASE, storm_in=60.0)
    u, lo = w.ponds
    assert u.runoff > u.storage and u.out_spill == pytest.approx(u.runoff - u.storage, rel=1e-6)
    assert u.level == pytest.approx(u.spill)
    assert lo.inflow == pytest.approx(u.out_spill) and "into Lower pond" in w.flows[0].ends
    # an outlet below the bank: the water stops at its invert and the rest leaves by it
    oz = p.origin[2]
    water.set_value(p, upper, "Outlet", "orifice")
    water.set_value(p, upper, "OutletInvert", u.spill + oz - 1.0)
    w = water.work_out(p, states.BASE, storm_in=60.0)
    u = w.ponds[0]
    assert u.level == pytest.approx(u.spill - 1.0, abs=0.05) and u.out_outlet > 0 and u.out_spill == 0
    lines = water.said(p, u, w.storm_in)
    assert lines[0].startswith("Spills at ") and any("leaves by its outlet" in t for t in lines)
    assert len(water.table_lines(p, u)) == water.TABLE_STEPS
    # a small storm is held
    w = water.work_out(p, states.BASE, storm_in=0.5)
    assert w.ponds[0].out_outlet == 0 and w.ponds[0].out_spill == 0
    assert wetness.storm_depth_in(p) > 0


def test_a_pond_with_no_low_spot_says_so(site):
    p = site
    ident = water.add(p, shapely.Point(0.0, 80.0).buffer(15), "On the slope")
    w = water.work_out(p, states.BASE, only={ident})
    assert "No low spot here" in w.ponds[0].notes[0]
    assert water.said(p, w.ponds[0], w.storm_in) == w.ponds[0].notes
    assert water.rename(p, ident, "Swale") and water.remove(p, ident) and water.pond(p, ident) is None


def test_swmm_runs_the_ponds_storm(site, tmp_path):
    """The SWMM model Ridge writes runs in EPA's engine (pyswmm): the upper pond with an orifice overflows its bank
    in a big storm and sends water to the lower one; its highest water is near what Ridge's own worked out."""
    from ridge_core import swmm

    p = site
    for q in water.ponds(p):
        water.remove(p, q["id"])
    upper = water.add(p, shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper pond")
    water.add(p, shapely.Point(BOWLS[1][:2]).buffer(R + 5), "Lower pond")
    w = water.work_out(p, states.BASE, storm_in=60.0)
    u = w.ponds[0]
    water.set_value(p, upper, "Outlet", "orifice")
    water.set_value(p, upper, "OutletInvert", u.spill + p.origin[2] - 1.0)
    water.set_value(p, upper, "OutletSize", 6.0)
    w = water.work_out(p, states.BASE, storm_in=60.0)
    ps = swmm.ponds_of(p, states.BASE, w)
    assert [q.name for q in ps] == ["Upper pond", "Lower pond"] and ps[0].to == "2"
    text = swmm.inp(ps, 60.0)
    assert "[STORAGE]" in text and "O_Upper_pond" in text and "Bank_Upper_pond" in text
    assert sum(v for _h, v in swmm.hyetograph(60.0)) == pytest.approx(60.0)
    if not swmm.available():
        with pytest.raises(swmm.SwmmMissing):
            swmm.run(ps, 60.0, tmp_path)
        assert (tmp_path / "ridge_ponds.inp").exists()
        pytest.skip("pyswmm isn't installed here")
    res = swmm.run(ps, 60.0, tmp_path)
    up, lo = res.ponds
    assert up.overflowed and up.outlet_cfs > 0  # (a 60 in storm: more than a 6 in pipe can carry)
    assert up.peak_ft == pytest.approx(ps[0].bottom_ft + ps[0].full_depth_ft, abs=1.0)
    assert lo.peak_ft > ps[1].bottom_ft
    small = swmm.run(ps, 1.0, tmp_path)
    assert not small.ponds[0].overflowed
    assert swmm.said(small.ponds[0])[-1] == "SWMM: it doesn't overflow its bank"


def test_the_water_list_in_geo(site):
    """Geo › Water: the standard list of ponds; Work out the water and Run SWMM are its buttons; what both apps
    draw."""
    from test_grading import _session

    from ridge_core import listkinds, panel

    p = site
    for q in water.ponds(p):
        water.remove(p, q["id"])
    assert panel.TAB_SECTIONS["geo"][-2:] == ("water", "wind")  # (0.103.0; 0.105.18: the clouds in Views)
    assert panel.section("water").rows == ("water_show", "ponds")
    s = _session(p)
    ident = s.kept_add("ponds", "pond_draw", shapely.Point(BOWLS[0][:2]).buffer(R + 5), "")
    [it] = s.kept_items("ponds")  # (0.97.0: the whole site is Water from's other choice, not a row)
    assert water.show(p) == "drawn" and it.name == "Pond 1" and it.info == "—"
    v = s.kept_options("ponds", ident)
    assert [a for a, _l in v.buttons] == ["water_work_out", "water_swmm"] and v.lines == [
        "Not worked out yet: Work out the water"
    ]
    said = s.kept_action("ponds", ident, "water_work_out")
    assert said.startswith("Water worked out") and "1 pond" in said
    v = s.kept_options("ponds", ident)
    assert v.lines[0].startswith("Spills at") and "Its storage, level by level (to its spill point):" in v.lines
    got = {f.key: val for f, val in v.fields}
    assert got["WaterBy"] == "storm" and got["StormType"] == "III"
    s.kept_set_option("ponds", ident, "StormType", "II")
    assert water.storm_type(p) == "II" and [q["id"] for q in water.ponds(p)] == [ident]  # (not a pond of its own)
    d = s.water.water_drawing()
    assert [n for n, *_r in d["surfaces"] if n != "Low spot"] == ["Pond 1"] and d["flows"]  # (no channel)
    assert all(f.tip for f in panel.FIELDS["Pond"]) and panel.TIPS["water_swmm"]
    assert listkinds.get("ponds").adds == ("pond_draw", "pond_selected")


def test_an_outline_drawn_past_the_bank_finds_the_basin(site):
    """0.96.0 (Fen 261219: "it says it worked it out, but I dont see any water"): a rectangle drawn round the upper
    bowl reaching well down the slope still finds the bowl, not the slope's lowest ground."""
    p = site
    for q in water.ponds(p):
        water.remove(p, q["id"])
    bx, by, _d = BOWLS[0]
    ident = water.add(p, shapely.box(bx - 45, by - 45, bx + 120, by + 45), "Drawn")  # (east: downhill, past it)
    w = water.work_out(p, states.BASE, only={ident}, storm_in=3.0)
    [u] = w.ponds
    assert u.table and u.notes == [] and u.volume > 0
    assert abs(u.spill_xy[1] - by) < R  # (its own bank)


def test_the_whole_site_fills_and_spills_by_itself(site):
    """0.96.0 (Fen 261219: "have a water source, and it naturally fills up and spills out where the terrain would
    naturally spill. So its less set but something the system works out"): no pond drawn; the storm on the whole
    site fills both bowls; a big one overfills the upper and its overflow reaches the lower."""
    from test_grading import _session

    p = site
    for q in water.ponds(p):
        water.remove(p, q["id"])
    small = water.whole_site(p, states.BASE, storm_in=3.0)
    assert len(small.ponds) == 2 and all(w.out_spill == 0 for w in small.ponds)
    big = water.whole_site(p, states.BASE, storm_in=60.0)
    upper = max(big.ponds, key=lambda w: w.spill)
    lower = min(big.ponds, key=lambda w: w.spill)
    assert upper.out_spill > 0 and lower.inflow == pytest.approx(upper.out_spill, rel=1e-6)
    assert any(f.ends == "into the next low spot" for f in big.flows)
    lines = water.site_lines(p, big)
    assert lines[0].startswith("The 60 in storm: 2 low spots hold")
    s = _session(p)
    assert water.show(p) == "site"  # (no pond drawn: the whole site, by default)
    said = s.kept_action("ponds", water.SITE, "water_site")
    assert "2 low spots hold water" in said and len(s.water.water_drawing()["surfaces"]) == 2
    assert s.kept_items("ponds") == []
