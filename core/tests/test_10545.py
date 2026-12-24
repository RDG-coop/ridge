"""0.105.45 (Fen 261223): a solar clearing's Secondary sun as a line on the ground; its steps of solar access."""

import shapely
from test_093_core import _site
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, panel


def _solar(p, s, name="Garden sun"):
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), name)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    return guid, p.model.by_guid(guid)


def test_the_secondary_sun_is_a_line_on_the_ground(flat):  # noqa: F811
    """Fen 261223: "the line that I was looking for was the one on the ground, not the solar banana. Just a second
    rail preview type line on the ground showing the second option. Might as well keep the banana as a separate
    toggle since its already built". The Secondary's months and hours are worked out at Refresh as the clearing's
    own are, and the limit of what they would clear is drawn; nothing is cleared by it."""
    from test_grading import _session

    p = flat
    south, north = _site(p)
    s = _session(p)
    guid, el = _solar(p, s)
    # the clearing itself: two hours round noon in summer
    s.kept_set_option("clearing", guid, "FromMonth", "6")
    s.kept_set_option("clearing", guid, "ToMonth", "7")
    s.kept_set_option("clearing", guid, "SunHours", 2.0)
    s.clearings.work_out_stale()
    cut = clearing.cuts(el)
    kinds = [k for k, _label, _g in clearing.limits(p, el)]
    assert "second" not in kinds and not clearing.secondary_stale(el)
    # its Secondary: the whole year. Shown: worked out at Refresh
    s.kept_set_option("clearing", guid, "SecFromMonth", "1")
    s.kept_set_option("clearing", guid, "SecToMonth", "12")
    s.clearings.clearings_pending = False
    s.kept_set_option("clearing", guid, "ShowSecondary", True)
    assert s.clearings.clearings_pending and clearing.secondary_stale(el)
    assert clearing.secondary_limit(p, el) is None  # (not until Refresh)
    s.clearings.work_out_stale()
    assert not clearing.secondary_stale(el)
    ((kind, label, line),) = [x for x in clearing.limits(p, el) if x[0] == "second"]
    assert label == "Secondary: limit of clearing"
    x, y, _z = plants_at(p, south)
    assert line.contains(shapely.Point(x, y)) and line.contains(clearing.outline(el))
    assert not line.contains(shapely.Point(*plants_at(p, north)[:2]))
    # nothing is cleared by it
    assert clearing.cuts(el) == cut
    # a Refresh that changes nothing works nothing out again; a change to the Secondary does
    was = el.id(), clearing.secondary_asks(el)
    assert not s.clearings._secondary_limit(el)
    s.kept_set_option("clearing", guid, "SecFromMonth", "6")
    s.kept_set_option("clearing", guid, "SecToMonth", "7")
    s.kept_set_option("clearing", guid, "SecSunHours", 2.0)
    assert clearing.secondary_stale(el) and clearing.secondary_asks(el) != was[1]
    s.clearings.work_out_stale()
    assert not clearing.secondary_stale(el)  # (worked out for what it asks now)
    # switched off: no line, and nothing worked out
    s.kept_set_option("clearing", guid, "SecFromMonth", "1")
    s.kept_set_option("clearing", guid, "ShowSecondary", False)
    assert not clearing.secondary_stale(el) and clearing.secondary_limit(p, el) is None
    # the banana's lines: a switch of their own
    keys = [f.key for f, _v in panel.clearing_options(p, guid).fields if f.group == panel.SECONDARY_GROUP]
    assert keys[:2] == ["ShowSecondary", "ShowSecondaryBanana"]
    assert not clearing.secondary_banana_shown(el)


def plants_at(p, plant):
    from ridge_core import states

    return states.position(p, plant, states.BASE)


def test_a_dimensions_and_a_leaders_line_moved_by_hand(flat):  # noqa: F811
    """Fen 261223: "It would be great if dimensions were based on an actual line that shows up in blender, and that
    can be TAB edited to change its location and size after the dimension is created ... Similarly for leaders,
    they need to be able to be clickable and move the arrow head and the text location independently ... the arrow
    head tip, the elbow where the arrow line meets the leader and the text location independently". The core's
    part: the points of that line, on the lines drawn, and what moving each one changes."""
    import pytest
    from test_grading import _session

    from ridge_core import annotate

    p = flat
    s = _session(p)
    ft = annotate._ft(p)
    # a dimension from (100, 100) to (140, 100), its line 6 above
    guid = s.annotations.add_dimension([(100.0, 100.0), (140.0, 100.0), (120.0, 106.0)], tol=0.0)
    (m,) = s.annotations.marks(annotate.DIMENSION)
    assert m.handle == [(100.0, 100.0), (100.0, 106.0), (140.0, 106.0), (140.0, 100.0)]
    assert m.lines[0] == [m.handle[1], m.handle[2]]  # (on the dimension line itself: nothing new is seen)
    assert not s.annotations.reshape(guid, m.handle, list(m.handle))  # (nothing moved: nothing changed)
    # its second point pulled out to 150: 50 long
    now = list(m.handle)
    now[3] = (150.0, 100.0)
    assert s.annotations.reshape(guid, m.handle, now, tol=0.0)
    (m,) = s.annotations.marks(annotate.DIMENSION)
    assert m.value == pytest.approx(50.0) and m.handle[2] == pytest.approx((150.0, 106.0))
    # an end of its dimension line pulled to 12 above: its offset
    now = list(m.handle)
    now[1] = (100.0, 112.0)
    assert s.annotations.reshape(guid, m.handle, now, tol=0.0)
    (m,) = s.annotations.marks(annotate.DIMENSION)
    assert m.handle[1] == pytest.approx((100.0, 112.0)) and m.handle[2] == pytest.approx((150.0, 112.0))
    assert m.value == pytest.approx(50.0)
    with pytest.raises(ValueError, match="one spot"):
        s.annotations.reshape(guid, m.handle, [m.handle[0], m.handle[1], m.handle[2], m.handle[0]], tol=0.0)
    with pytest.raises(ValueError, match="lost or gained"):
        s.annotations.reshape(guid, m.handle, m.handle[:3], tol=0.0)
    # a leader: its tip, its elbow, where its text begins (a short landing beside the elbow until it is moved)
    lead = s.annotations.add_leader([(200.0, 100.0), (210.0, 110.0)], tol=0.0, text="Oak")
    (q,) = s.annotations.marks(annotate.LEADER)
    size = annotate.default_size(p)
    assert q.handle == [(200.0, 100.0), (210.0, 110.0), (210.0 + size, 110.0)] and q.lines[0] == q.handle
    assert q.align == "left" and size == pytest.approx(annotate.TEXT_FT * ft)
    # the text moved alone: the tip and the elbow stay
    now = [q.handle[0], q.handle[1], (190.0, 125.0)]
    assert s.annotations.reshape(lead, q.handle, now, tol=0.0)
    (q,) = s.annotations.marks(annotate.LEADER)
    assert q.handle == [pytest.approx(h) for h in now]
    assert q.align == "right" and q.text_at[0] < 190.0 and q.text_at[1] == pytest.approx(125.0)
    # the tip moved alone: the elbow and the text stay where they are on the ground
    now = [(205.0, 90.0), q.handle[1], q.handle[2]]
    assert s.annotations.reshape(lead, q.handle, now, tol=0.0)
    (q,) = s.annotations.marks(annotate.LEADER)
    assert q.handle == [pytest.approx(h) for h in now]
    # the elbow moved alone
    now = [q.handle[0], (215.0, 105.0), q.handle[2]]
    assert s.annotations.reshape(lead, q.handle, now, tol=0.0)
    (q,) = s.annotations.marks(annotate.LEADER)
    assert q.handle == [pytest.approx(h) for h in now] and q.text == "Oak"


def test_the_steps_of_solar_access_are_a_line_each(flat):  # noqa: F811
    """Fen 261223 (a clearing measured by solar access, set to 80%): "Would it be possible to preview the trees by
    every 10%, shading say the tree that it would take to get 100%, 90%, 80%, 70%? Or maybe showing that gradation
    in preview rail lines of different colors?" What each of those shares would cut, the same trees in the same
    order as the clearing's own, and the limit of each as a line."""
    import json

    from test_grading import _session

    from ridge_core import linework, plants, states
    from ridge_core.sampling import GradeSampler

    p = flat
    south, _north = _site(p)
    g = GradeSampler(p, states.BASE)
    (oak,) = plants.species_types(p).values()
    for x, y in ((-25.0, 5.0), (45.0, 5.0), (10.0, -55.0), (-30.0, -30.0), (50.0, -30.0)):
        el_ = plants.place_plant(p, oak, x, y, g)
        p.set_pset(el_, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    s = _session(p)
    guid, el = _solar(p, s)
    for k, v in (("Measure", "access"), ("AccessSurface", "flat"), ("AccessTarget", 80.0)):
        s.kept_set_option("clearing", guid, k, v)
    s.clearings.work_out_stale()
    assert clearing.steps_kept(el) == {} and not [x for x in clearing.limits(p, el) if x[0].startswith("step:")]
    assert not clearing.stale_in(p, el)
    # asked for: worked out at Refresh, with the clearing
    s.clearings.clearings_pending = False
    s.kept_set_option("clearing", guid, "ShowSteps", True)
    assert clearing.steps_shown(el) and clearing.stale_in(p, el)
    s.clearings.work_out_stale()
    steps = clearing.steps_kept(el)
    assert sorted(steps) == [70, 80, 90, 100]
    cuts = [steps[pct]["cut"] for pct in (70, 80, 90, 100)]
    assert all(a == b[: len(a)] for a, b in zip(cuts, cuts[1:], strict=False))  # (the same trees, in the same order)
    assert len(cuts[0]) < len(cuts[-1])  # (the test means nothing otherwise)
    shares = [steps[pct]["share"] for pct in (70, 80, 90, 100)]
    assert shares == sorted(shares) and shares[0] >= 0.7 - 1e-4
    assert sorted(steps[80]["cut"]) == sorted(clearing.cuts(el))  # (its own share's step is what it cuts)
    # a line each, of a kind of line of its own
    lines = [(k, label, g_) for k, label, g_ in clearing.limits(p, el) if k.startswith("step:")]
    assert [label for _k, label, _g in lines][0] == "Solar access 100%"
    by = {int(k[5:]): g_ for k, _l, g_ in lines}
    order = sorted(by, reverse=True)
    # (each takes in no less ground than the next lower one; drawn tight round its trees, so not always wholly
    # round it)
    assert len(order) >= 2 and all(by[a].area >= by[b].area - 1e-6 for a, b in zip(order, order[1:], strict=False))
    assert len({linework.kind(p, f"access_step_{pct}").rgb for pct in clearing.STEPS}) == 4
    # off: no lines; the field is there only for a clearing measured by solar access
    s.kept_set_option("clearing", guid, "ShowSteps", False)
    assert not [x for x in clearing.limits(p, el) if x[0].startswith("step:")]
    f = next(f for f, _v in panel.clearing_options(p, guid).fields if f.key == "ShowSteps")
    assert f.depends == "Kind=solar&Measure=access"
    assert linework.kind(p, "solar_secondary_limit").mm == linework.kind(p, "clearing_limit").mm


def test_the_banana_of_a_clearing_measured_by_solar_access_says_where_the_energy_comes_from(flat):  # noqa: F811
    """Fen 261223 (solar access at 80%: "the clearing shrinks considerably, and the solar banana gets bigger"; then,
    of drawing it by energy: "that would be amazing, it helps visualize whats going on in this different setting").
    Measured by solar access the banana is the whole day's, though what is cut is the trees that take the most
    energy: each part of its shape says how much of the sun's energy comes from there."""
    import numpy as np
    from test_grading import _session

    from ridge_core import solarclearing

    p = flat
    _site(p)
    s = _session(p)
    guid, el = _solar(p, s)
    assert "energy" not in solarclearing.banana(p, el)["surface"]  # (by hours: as it was)
    s.kept_set_option("clearing", guid, "Measure", "access")
    s.kept_set_option("clearing", guid, "AccessSurface", "flat")
    b = solarclearing.banana(p, el)
    surf = b["surface"]
    e = np.array(surf["energy"])
    assert len(e) == len(surf["tris"]) == len(surf["months"]) and e.min() >= 0.0 and e.max() <= 1.0
    assert e.max() > 0.8 and e.min() < 0.3  # (strong somewhere, faint somewhere)
    # strongest high in the sky, faintest low: the triangles' mean height against their energy
    pts, tris = np.array(surf["points"]), np.array(surf["tris"])
    height = pts[tris][:, :, 2].mean(axis=1)
    assert height[e > 0.75].mean() > height[e < 0.25].mean()
    assert "energy" not in solarclearing.banana(p, el, secondary=True)["surface"]
