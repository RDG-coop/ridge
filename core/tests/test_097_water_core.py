"""0.97.0 (Fen 261219): the water drawn as water. "The mesh that makes up the water is blocky towards the edges. The
drainage channels are just little pipes that run linearly, ideally I'd like this to behave more like water, it would
overflow and fill the space of the actual channel"; "more like a pulldown for the whole site or drawn, and only drawn
has a list"; each pond's eye; the bin."""

import numpy as np
import pytest
import shapely
from test_095_water_core import BOWLS, R, site  # noqa: F401 (the fixture)

from ridge_core import states, water


def test_the_shore_follows_the_ground(site):  # noqa: F811
    """A bowl's water ends where its level meets the ground: a round edge, not the cells' steps."""
    p = site
    w = water.whole_site(p, states.BASE, storm_in=3.0)
    pond = max(w.ponds, key=lambda q: q.volume)
    verts, tris = water.shore(w.grid, pond.polygon, pond.level)
    assert len(tris) and np.allclose(verts[:, 2], pond.level)
    outline = water.mesh_outline(verts, tris)
    # its edge is on the ground at the level: every vertex on the outline has the ground within a hair of the level
    edge = np.asarray(shapely.get_coordinates(outline.boundary))
    ground = water._bilinear(w.grid, edge)
    assert np.nanmax(np.abs(ground - pond.level)) < 0.15
    # round, as the bowl's contour is: the blocky outline's corners are gone
    blocky = pond.polygon
    roundness = lambda g: 4 * np.pi * g.area / g.length**2  # noqa: E731
    assert roundness(outline) > roundness(blocky) and roundness(outline) > 0.9
    assert abs(outline.area - blocky.area) / blocky.area < 0.25


def test_a_channel_carries_its_flow_bank_to_bank(site):  # noqa: F811
    """The upper bowl overfilled: what spills runs down the slope to the lower one, drawn as water as wide and deep
    as carries its peak (Manning), not a pipe; a bigger flow is wider."""
    p = site
    w = water.whole_site(p, states.BASE, storm_in=60.0)
    f = next(f for f in w.flows if f.ends == "into the next low spot")
    q = water.peak_cfs(p, f)
    assert q > 0
    verts, tris, deep = water.channel(p, w.grid, f)
    assert len(tris) and 0 < deep < water.MOST_DEPTH_FT
    outline = water.mesh_outline(verts, tris)
    width = outline.area / max(shapely.LineString(f.line[:, :2]).length, 1.0)
    assert width > 1.0  # (a channel of water, not a line)
    bigger = water.Flow(f.source, f.line, f.volume * 20, f.ends)
    v2, t2, deep2 = water.channel(p, w.grid, bigger)
    assert water.mesh_outline(v2, t2).area > outline.area and deep2 > deep
    d = water.drawing(p, w)
    assert d["channels"] and d["channels"][0][3] == pytest.approx(q)


def test_water_from_the_eyes_and_the_bin(site):  # noqa: F811
    from test_grading import _session

    p = site
    for k in water.ponds(p):
        water.remove(p, k["id"])
    s = _session(p)
    a = s.kept_add("ponds", "pond_draw", shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper")
    b = s.kept_add("ponds", "pond_draw", shapely.Point(BOWLS[1][:2]).buffer(R + 5), "Lower")
    assert water.show(p) == "drawn"
    s.kept_action("ponds", a, "water_work_out")
    assert [n for n, *_r in s.water.water_drawing()["surfaces"]] == ["Upper", "Lower"]
    # the eye: a pond hidden, its water (and what flows from it) not drawn
    s.set_item_hidden("ponds", a, True)
    assert [n for n, *_r in s.water.water_drawing()["surfaces"]] == ["Lower"]
    s.set_item_hidden("ponds", a, False)
    # the whole site instead: the drawn ponds not drawn
    s.water.set_water_show("site")
    assert s.water.water_drawing()["surfaces"] == []  # (not worked out yet)
    s.kept_action("ponds", a, "water_site")
    assert all(n.startswith("Low spot") for n, *_r in s.water.water_drawing()["surfaces"])
    s.water.set_water_show("drawn")
    # the bin: gone from the list and from what is drawn
    assert s.kept_remove("ponds", a)
    assert [it.id for it in s.kept_items("ponds")] == [b]
    assert [n for n, *_r in s.water.water_drawing()["surfaces"]] == ["Lower"]
    with pytest.raises(ValueError):
        water.set_show(p, "both")


def test_ponds_follow_the_design_state(site):  # noqa: F811
    """0.105.24 (Fen 261222: "Everything in the Lib panel is independent of design states, everything else is by
    design state"; the audit: every edit of a pond changed every state). A pond's level, outlet and outline changed
    in an iteration are so there only; one made in an iteration is of it (and what grows from it); one removed in an
    iteration is removed there; its name is one name everywhere."""
    p = site
    base = states.BASE
    for q in water.ponds(p, base):  # (the site is shared with the tests before: start from none)
        water.remove(p, q["id"], base)
    one = water.add(p, shapely.Point(BOWLS[0][:2]).buffer(R + 5), "Upper pond", base)
    it = states.create_state(p, "Option B", parent=base)
    kid = states.create_state(p, "Option B2", parent=it)
    other = states.create_state(p, "Option C", parent=base)
    water.set_value(p, one, "WaterBy", "level", it)
    water.set_value(p, one, "WaterLevel", 123.0, it)
    assert water.pond(p, one, it)["level"] == 123.0 and water.pond(p, one, kid)["by"] == "level"
    assert water.pond(p, one, base)["by"] == "storm" and water.pond(p, one, other)["level"] is None
    assert water.pond(p, one)["by"] == "storm"  # (no state given: Base's)
    small = shapely.Point(BOWLS[0][:2]).buffer(R)
    water.set_geom(p, one, small, other)
    assert water.pond(p, one, other)["geom"].area == pytest.approx(small.area, rel=1e-3)
    assert water.pond(p, one, base)["geom"].area > small.area * 1.1
    two = water.add(p, shapely.Point(BOWLS[1][:2]).buffer(R + 5), "Lower pond", it)
    assert two != one and [q["id"] for q in water.ponds(p, it)] == [one, two]
    assert [q["id"] for q in water.ponds(p, kid)] == [one, two] and [q["id"] for q in water.ponds(p, base)] == [one]
    assert water.remove(p, one, kid) and [q["id"] for q in water.ponds(p, kid)] == [two]
    assert [q["id"] for q in water.ponds(p, it)] == [one, two] and water.pond(p, one, base) is not None
    assert water.rename(p, one, "Mill pond") and water.pond(p, one, it)["name"] == "Mill pond"
    assert water.pond(p, one, it)["level"] == 123.0  # (its own values there kept through the rename)
    assert water.remove(p, two, it) and water.ponds(p, it)[0]["id"] == one and len(water.ponds(p, it)) == 1
    assert water.add(p, small, "Third", base) != one  # (never the id of a pond another state still has)
    assert water.remove(p, one, base) and water.pond(p, one, it) is None
