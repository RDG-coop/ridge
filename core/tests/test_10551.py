"""0.105.51 (Site E, Fen 261224): each step of solar access keeps where its own trees stand."""

import json

from test_10545 import _site, _solar
from test_grading import _session
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, plants, states
from ridge_core.pset_cache import cached_pset
from ridge_core.sampling import GradeSampler


def test_a_step_of_solar_access_is_drawn_round_all_its_trees(flat):  # noqa: F811
    """Fen 261224: "One of the solar studies isnt showing the maroon red line for the 100%, the others are, just not
    this one. Am I missing a settings?" A clearing lists only the trees that each take a thousandth or more of its
    sun; the last few percent are had from many that take less. The 100% line was drawn round the listed trees
    alone: the same ones as the 90% line's, and so exactly under it. Each step keeps where every one of its trees
    stands, and a clearing whose steps were kept without that is worked out again at Refresh."""
    p = flat
    _site(p)
    g = GradeSampler(p, states.BASE)
    (oak,) = plants.species_types(p).values()
    for x, y in ((-25.0, 5.0), (45.0, 5.0), (10.0, -55.0), (-30.0, -30.0), (50.0, -30.0)):
        el_ = plants.place_plant(p, oak, x, y, g)
        p.set_pset(el_, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    s = _session(p)
    guid, el = _solar(p, s)
    for k, v in (("Measure", "access"), ("AccessSurface", "flat"), ("AccessTarget", 80.0), ("ShowSteps", True)):
        s.kept_set_option("clearing", guid, k, v)
    s.clearings.work_out_stale()
    steps = clearing.steps_kept(el)
    assert all(len(v["xy"]) == len(v["cut"]) and v["cut"] for v in steps.values())
    lines = dict(clearing.step_limits(p, el))
    # the clearing's own list without most of its trees (as when they each take too little to be listed): the
    # steps' lines are as they were (the 100% line fell back on the list, and shrank to the 90% line's)
    ps = cached_pset(el, clearing.PSET)
    found = json.loads(ps["Found"])
    assert len(found) >= 3
    p.set_pset(el, clearing.PSET, {"Found": json.dumps(found[:1])})
    clearing._CACHE.clear()
    after = dict(clearing.step_limits(p, el))
    assert sorted(after) == sorted(lines) and all(after[k].equals(lines[k]) for k in lines)
    # steps kept before 0.105.51 (no places): worked out again at Refresh, and then they have them
    said = json.loads(cached_pset(el, clearing.PSET)["Said"])
    for v in said["steps"].values():
        v.pop("xy")
    p.set_pset(el, clearing.PSET, {"Said": json.dumps(said), "Found": json.dumps(found)})
    clearing._CACHE.clear()
    assert clearing.stale(el)
    s.clearings.work_out_stale()
    assert not clearing.stale(el) and all(v.get("xy") for v in clearing.steps_kept(el).values())
    # with the steps not shown, one worked out before is not stale for that
    s.kept_set_option("clearing", guid, "ShowSteps", False)
    assert not clearing.stale(el)
