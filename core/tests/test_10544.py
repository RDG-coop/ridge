"""0.105.44 (Fen 261222, 261223): protected trees: no clearing ever cuts one, and what keeping it costs is said."""

import pytest
import shapely
from test_093_core import _site
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, panel, phases, plants, solarclearing, states


def _protect(p, plant, on=True):
    p.set_pset(plant, "Ridge_Plant", {"NeverCut": on})
    clearing._CACHE.clear()


def test_no_clearing_removes_a_protected_tree(flat):  # noqa: F811
    """Fen 261222: "Protected trees ... a tree no clearing ever cuts, even worked out again ... We're using this to
    save oaks that are hundreds of years old." Never cut held for a solar clearing's own choosing alone: an Area
    clearing still removed the tree, and so did a solar clearing whose list had it ticked. Now none does."""
    from test_grading import _session

    p = flat
    south, north = _site(p)
    s = _session(p)
    pid = phases.phase_of_state(p, s.sid)
    x, y, _z = states.position(p, south, states.BASE)
    area = s.clearings.add_clearing(shapely.box(x - 5, y - 5, x + 5, y + 5), "Glade")
    el = p.model.by_guid(area)
    clearing.release(p)  # (what Refresh does: the clearing clears)
    assert plants.status_in(p, south, pid) == "Remove" and clearing.cleared(p, el)[0] == 1
    assert not clearing.protected(south) and clearing.protected_plants(p, s.sid) == []
    # protected: the Area clearing leaves it standing, and says so
    _protect(p, south)
    assert clearing.protected(south) and plants.status_in(p, south, pid) != "Remove"
    assert clearing.cleared(p, el)[0] == 0
    v = panel.clearing_options(p, area)
    assert any("1 protected plant inside it (never cut): left standing" in line for line in v.lines)
    s.kept_set_option("clearing", area, "ShowTrees", True)
    rows = [f.label for f, _v in panel.clearing_options(p, area).fields if f.key.startswith("clear_keep:")]
    assert rows == [f"Protected: {south.Name}"]
    # a solar clearing that has it in its list of cuts (ticked by hand, or from before it was marked): not removed
    sun = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden sun")
    sel = p.model.by_guid(sun)
    s.kept_set_option("clearing", sun, "Kind", "solar")
    clearing.set_cut(p, sel, f"plant:{south.GlobalId}", True)
    clearing.release(p)
    assert f"plant:{south.GlobalId}" in clearing.cuts(sel) and plants.status_in(p, south, pid) != "Remove"
    assert plants.status_in(p, north, pid) != "Remove"
    # marked for both apps: where it stands, and a ring at least as wide as its crown at maturity
    ((plant, px, py, r),) = clearing.protected_plants(p, s.sid)
    assert plant == south and (px, py) == pytest.approx((x, y)) and r >= 4.0
    # the mark taken off: cleared again
    _protect(p, south, False)
    assert plants.status_in(p, south, pid) == "Remove" and clearing.protected_plants(p, s.sid) == []
    labels = {f.key: f.label for f in panel.FIELDS["PlantOwn"]}
    assert labels["NeverCut"] == "Protected (never cut)"


def test_a_solar_clearing_says_what_keeping_its_protected_trees_costs(flat):  # noqa: F811
    """Fen 261222: "how many hours of sun keeping it costs". Worked out again and again a protected tree in the
    sun's way is listed and never chosen; the clearing says what it would gain were it cut: hours of sun a day, or
    (measured by energy) a share of the energy."""
    p = flat
    south, _north = _site(p)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Garden sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "SunHours", 12)
    free = solarclearing.work_out(p, el, states.BASE)
    assert free.cut == [f"plant:{south.GlobalId}"] and free.protected == (0, 0.0)
    _protect(p, south)
    res = solarclearing.work_out(p, el, states.BASE)
    assert res.cut == [] and [t.kept for t in res.trees if t.key == f"plant:{south.GlobalId}"] == [True]
    n, cost = res.protected
    assert n == 1 and cost > 0.2  # (hours of sun a day, on average over the clearing)
    gain = sum(free.after.values()) / len(free.after) - sum(res.after.values()) / len(res.after)
    assert cost == pytest.approx(gain, abs=0.05)  # (what cutting it would have given)
    solarclearing.keep(p, el, res)
    said = solarclearing.lines(p, el)
    (line,) = [x for x in said if "protected tree" in x]
    assert line.startswith("1 protected tree stands in the sun's way and is kept: keeping it costs")
    assert line.endswith("h of sun a day")
    # measured by energy: its cost as a share
    clearing.set_solar(p, el, "Measure", "access")
    clearing.set_solar(p, el, "AccessSurface", "flat")
    by_energy = solarclearing.work_out(p, el, states.BASE)
    assert by_energy.cut == [] and by_energy.protected[0] == 1 and 0.02 < by_energy.protected[1] < 1.0
    solarclearing.keep(p, el, by_energy)
    assert any("keeping it costs" in x and "% of its energy" in x for x in solarclearing.lines(p, el))
