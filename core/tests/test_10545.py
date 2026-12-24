"""0.105.45 (Fen 261224): a solar clearing's Secondary sun as a line on the ground; its steps of solar access."""

import shapely
from test_093_core import _site
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, panel


def _solar(p, s, name="Garden sun"):
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), name)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    return guid, p.model.by_guid(guid)


def test_the_secondary_sun_is_a_line_on_the_ground(flat):  # noqa: F811
    """Fen 261224: "the line that I was looking for was the one on the ground, not the solar banana. Just a second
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
