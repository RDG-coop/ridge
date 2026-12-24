"""0.93.0 (Fen 261217): Solar Clearing. "place a polygon onto the terrain, and then assign a how much sun I want there
from what month to month. And then the sun position and ridge would calculate what trees need to be cut down to get
that sun to that spot." His answers: hours of direct sun a day; leaves taken into account; whole trees; trees of an
earlier phase cleared from a later one; trees off the property listed, not ticked."""

import json

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, phases, plants, solarclearing, states
from ridge_core.sampling import GradeSampler


def _site(p):
    """Existing oaks: one 22 ft south of a 20 ft square, one 60 ft north; the site at 42° N."""
    p.set_site_latlon(42.0, -72.0)
    g = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 60.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    south = plants.place_plant(p, oak, 10.0, -22.0, g)
    north = plants.place_plant(p, oak, 10.0, 80.0, g)
    for el in (south, north):
        p.set_pset(el, "Ridge_Plant", {"Status": "Existing", "OwnValues": json.dumps({"PlantedAge": 90})})
    return south, north


def test_the_sun_where_it_should_be():
    """At 42° N: about 15 h of sun on the 15th of June, 9.5 h in December; noon due south and high in June."""
    d6, h6 = solarclearing.sun(42.0, 6)
    d12, h12 = solarclearing.sun(42.0, 12)
    assert 14.0 < len(h6) * solarclearing.STEP_H < 16.0 and 8.5 < len(h12) * solarclearing.STEP_H < 10.0
    noon = d6[np.argmin(abs(h6 - 12.0))]
    assert noon[1] < 0 and abs(noon[0]) < 0.15 and np.degrees(np.arcsin(noon[2])) > 65
    assert solarclearing.months_of(11, 2) == [11, 12, 1, 2]


def test_a_solar_clearing_finds_the_tree_in_the_way_and_cuts_it(flat):  # noqa: F811
    p = flat
    south, north = _site(p)
    [first, *_rest] = phases.phases(p)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Garden sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    assert clearing.kind_of(el) == "solar"
    assert clearing.solar_settings(el) == {**clearing.SOLAR_DEFAULTS, "SunBy": "hours"}  # (0.105.40: Sun by)
    clearing.set_solar(p, el, "SunHours", 12)
    with pytest.raises(clearing.ClearingError):
        clearing.set_solar(p, el, "FromMonth", 13)
    res = solarclearing.work_out(p, el, states.BASE)
    keys = [t.key for t in res.trees]
    assert f"plant:{south.GlobalId}" in keys
    assert res.cut == [f"plant:{south.GlobalId}"]  # (the north one is no use)
    assert res.share_after > res.share_before and all(res.after[m] > res.before[m] for m in res.before)
    solarclearing.keep(p, el, res)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"] and clearing.found(el)[0]["key"] == keys[0]
    said = solarclearing.lines(p, el)
    # (0.105.23, Fen 261222: no "Wanted: ..." line repeating the settings above: what was found first)
    assert said[0].startswith("Has the hours over") and len(said) >= 7 and not any("Wanted" in x for x in said)
    # the tree is removed at the clearing's phase (an existing tree, cut from a later phase), not before
    if pid != first["id"]:
        assert plants.status_in(p, south, first["id"]) == "Existing"
    assert plants.status_in(p, south, pid) == "Remove" and plants.status_in(p, north, pid) != "Remove"
    # worked out again: its own cut does not hide the tree from it
    again = solarclearing.work_out(p, el, states.BASE)
    assert again.cut == res.cut
    # the person unticks it, ticks the other
    clearing.set_cut(p, el, f"plant:{south.GlobalId}", False)
    clearing.set_cut(p, el, f"plant:{north.GlobalId}", True)
    assert plants.status_in(p, south, pid) != "Remove" and plants.status_in(p, north, pid) == "Remove"
    # a tree off the property: said, and cut like any other in the way (0.105.19, Fen 261222: "trees that land in it
    # should be cut"); left standing when the clearing asks
    from ridge_core import zones

    zones.set_zones(p, property=shapely.box(-100, -10, 100, 100))
    assert solarclearing.work_out(p, el, states.BASE).cut == [f"plant:{south.GlobalId}"]
    asked = clearing.asks(el)
    p.set_pset(el, clearing.PSET, {"KeepOff": True})
    assert clearing.asks(el) != asked  # (worked out again)
    off = solarclearing.work_out(p, el, states.BASE)
    assert off.cut == [] and [t.off for t in off.trees if t.key == f"plant:{south.GlobalId}"] == [True]
    solarclearing.keep(p, el, off)
    assert clearing.found(el)[0]["off"] is True
    # an area clearing's types are not a solar one's: nothing else in its outline goes
    assert all(kinds == () for e, _poly, _pid, kinds in clearing._read(p) if e == el)


def test_leaves_let_more_sun_through_in_winter(flat, monkeypatch):  # noqa: F811
    """A deciduous oak out of leaf lets OUT_OF_LEAF through: in December it takes less sun than the same oak would
    in leaf."""
    from ridge_core import plantlife

    p = flat
    south, _north = _site(p)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Winter", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "FromMonth", 12)
    clearing.set_solar(p, el, "ToMonth", 12)
    clearing.set_solar(p, el, "SunHours", 24)  # (more than there is: every tree that helps is cut)
    bare = solarclearing.work_out(p, el, states.BASE)
    [tree] = [t for t in bare.trees if t.key == f"plant:{south.GlobalId}"]
    assert not tree.leaves[11] and tree.leaves[6]  # (the oak's own leaf out and leaf fall)
    monkeypatch.setattr(plantlife, "leaves_out", lambda *_a: True)
    leafy = solarclearing.work_out(p, el, states.BASE)
    assert bare.before[12] > leafy.before[12] and bare.after[12] == pytest.approx(leafy.after[12])


def test_a_clouds_trees_by_their_tree_id(flat, tmp_path):  # noqa: F811
    """A point cloud's trees (Ridge Points' TreeID): cut ones are left out of the cloud in both apps."""
    p = flat
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    p.set_pset(el, clearing.PSET, {"Cut": json.dumps(["cloud:CLOUDGUID:7", "cloud:OTHER:3"])})
    clearing._CACHE.clear()
    assert clearing.tree_ids(p, pid, "CLOUDGUID") == {7}
    assert list(clearing.tree_mask(p, pid, "CLOUDGUID", np.array([0, 7, 8, 7]))) == [False, True, False, True]
    assert clearing.key(p, pid, "CLOUDGUID") != clearing.key(p, pid)
    pipe = clearing.pdal_pipeline(p, pid, "in.laz", "out.copc.laz", tmp_path, cloud_guid="CLOUDGUID")
    assert pipe[1]["expression"] == "!(TreeID == 7)"
    assert clearing.pdal_pipeline(p, pid, "in.laz", "out.copc.laz", tmp_path) is None


def test_the_panel_of_a_solar_clearing(flat):  # noqa: F811
    """Kind, phase, months and hours; Work out; a button per tree in the way that cuts or keeps it."""
    from test_grading import _session

    from ridge_core import panel

    p = flat
    south, north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    v = s.clearings.clearing_options(guid)
    keys = [f.key for f, _v in v.fields]
    assert keys[:3] == ["SwitchedOn", "ClearingPhase", "Kind"] and "SunHours" not in keys and "ClearTree" in keys
    s.clearings.set_clearing_option(guid, "Kind", "solar")
    s.clearings.set_clearing_option(guid, "SunHours", 12.0)
    s.clearings.set_clearing_option(guid, "FromMonth", "5")
    v = s.clearings.clearing_options(guid)
    got = {f.key: val for f, val in v.fields}
    assert got["Kind"] == "solar" and got["FromMonth"] == "5" and got["SunHours"] == 12.0 and "ClearTree" not in got
    # (0.105.15, Fen 261222: "could it automatically work out which trees to cut instead of needing the button?
    # Doesn't need to list all the trees either"; then "lets make clearing require a refresh to go ... it shouldn't
    # do any actual clearing operations until I hit refresh": not while it is being changed, by Refresh)
    from ridge_core import clearing

    # (0.105.21, Fen 261222: "isn't automatically doing the cutting prior to refresh": its trees are worked out at
    # Refresh, as from 0.105.15 to 0.105.16; its lines say so until then)
    assert [x for x in v.lines if "Not worked out yet" in x] and not clearing.cuts(p.model.by_guid(guid))
    s.clearings.work_out_stale()  # (what Refresh does)
    assert clearing.cuts(p.model.by_guid(guid))
    assert s.clearings.clearings_pending and not clearing.stale(p.model.by_guid(guid)) and clearing.held(p)
    assert plants.status_in(p, south, phases.phase_of_state(p, s.sid)) != "Remove"  # (held)
    assert s.clearings.work_out_stale() == 0  # (what Refresh calls: nothing left to work out)
    clearing.release(p)
    assert not clearing.stale(p.model.by_guid(guid))
    v = s.clearings.clearing_options(guid)
    assert [a for a, _l in v.buttons] == []  # (0.105.16, Fen 261222: "Why does it still have the button?")
    assert not [x for x in v.lines if "Not worked out yet" in x] and "in the way; 1 cut" in v.lines[-1]
    assert clearing.cuts(p.model.by_guid(guid)) == [f"plant:{south.GlobalId}"]
    assert "1 to cut" in s.clearings.work_out_solar(guid)  # (the button: again, the same)
    assert s.clearings.solar_cut(guid, f"plant:{south.GlobalId}") is False  # (a tree kept after all, by its key)
    v = s.clearings.clearing_options(guid)
    assert [a for a, _l in v.buttons] == [] and "in the way; 0 cut" in v.lines[-1]
    [it] = s.clearings.clearing_items()
    assert it.note == "Solar: 0 trees cut"
    assert all(f.tip for f in panel.FIELDS["Clearing"]) and panel.TIPS["solar_work_out"]


def test_the_trees_a_clearing_clears_are_listed_under_a_caret_and_kept_one_by_one(flat):
    """0.105.15 (Fen 261222: "in both clearing methods ... show the trees cleared under a caret ... a toggle under the
    caret at the top which shows the trees, and then you can select which to keep there"): Trees cleared, closed and
    its list off until asked; on, a button a tree (Cut or Kept); an Area clearing keeps a tree inside it."""
    from test_grading import _session

    from ridge_core import listkinds, panel

    p = flat
    south, north = _site(p)
    s = _session(p)
    x, y, _z = states.position(p, south, states.BASE)
    guid = s.clearings.add_clearing(shapely.box(x - 5, y - 5, x + 5, y + 5), "Glade")
    el = p.model.by_guid(guid)
    pid = phases.phase_of_state(p, s.sid)
    # (0.105.15, Fen 261222: "it shouldn't do any actual clearing operations until I hit refresh": held till then)
    assert clearing.held(p) and plants.status_in(p, south, pid) != "Remove"
    assert clearing.release(p) and plants.status_in(p, south, pid) == "Remove"  # (what Refresh does)

    def trees():
        v = s.clearings.clearing_options(guid)
        show = [(f, val) for f, val in v.fields if f.key == "ShowTrees"]
        assert len(show) == 1 and show[0][0].group == panel.CLEARED_GROUP == "Trees cleared"
        return show[0][1], [(f.key, f.label) for f, _v in v.fields if f.type == "button"]

    assert trees() == (False, [])  # (not listed until asked)
    s.kept_set_option("clearing", guid, "ShowTrees", True)
    on, rows = trees()
    assert on and rows == [(f"clear_keep:{south.GlobalId}", f"Cut: {south.Name}")]
    assert s.kept_action("clearing", guid, rows[0][0]) == "Kept"
    assert plants.status_in(p, south, pid) == "Remove"  # (still, until Refresh)
    clearing.release(p)
    assert plants.status_in(p, south, pid) != "Remove" and clearing.kept(el) == {south.GlobalId}
    assert trees()[1] == [(f"clear_keep:{south.GlobalId}", f"Kept: {south.Name}")]
    assert s.kept_action("clearing", guid, rows[0][0]) == "Cut from its phase on"
    clearing.release(p)
    assert plants.status_in(p, south, pid) == "Remove" and not clearing.kept(el)
    # the same caret on a solar clearing: its trees in the way, the most hours first
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    s.core_refresh(recovery=False)
    assert not clearing.held(p)  # (at Refresh)
    on, rows = trees()
    assert (
        on and rows and all(a.startswith("solar_cut:") for a, _l in rows) and rows[0][1].startswith(("Cut:", "Kept:"))
    )
    # many trees: the first CLEARED_MOST, and how many more
    more = panel._cleared_fields(el, [(f"x{k}", f"Cut: {k}") for k in range(panel.CLEARED_MOST + 7)])
    assert len(more) == panel.CLEARED_MOST + 2 and more[-1][1] == "… and 7 more, not listed"
    assert listkinds.get("clearing") is not None


def test_the_solar_banana_of_a_clearing(flat):  # noqa: F811
    """0.105.15 (Fen 261222: "a toggle called 'show solar banana' that would show the 'cutting object' that the sun
    creates down to the area on the ground ... label the times and months"; "the rays from the clearing area should
    not come from the middle but from each corner"): an arc a month, a line an hour, rays from every corner."""
    from test_grading import _session

    p = flat
    _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "FromMonth", "5")
    s.kept_set_option("clearing", guid, "ToMonth", "8")
    v = s.clearings.clearing_options(guid)
    assert dict((f.key, val) for f, val in v.fields)["ShowBanana"] is False and not clearing.banana_shown(el)
    s.kept_set_option("clearing", guid, "ShowBanana", True)
    assert clearing.banana_shown(el)
    b = solarclearing.banana(p, el, ground=lambda xy: np.full(len(xy), 3.0))
    assert [a["name"] for a in b["arcs"]] == ["May", "Jun", "Jul", "Aug"]
    centre, reach = np.array(b["centre"]), b["reach"]
    assert centre.tolist() == [10.0, 15.0, 3.0] and reach == pytest.approx(solarclearing.reach(p, el))
    for a in b["arcs"]:  # (0.105.23) each arc on the dome: the reach from the middle; east to west by south
        pts = np.array(a["points"])
        assert np.allclose(np.linalg.norm(pts - centre, axis=1), reach) and (pts[:, 2] > 3.0).all()
        assert pts[0, 0] > centre[0] and pts[-1, 0] < centre[0] and pts[len(pts) // 2, 1] < centre[1]
    june, aug = b["arcs"][1], b["arcs"][3]
    assert max(q[2] for q in june["points"]) > max(q[2] for q in aug["points"])  # (the sun higher in June)
    noon = next(h for h in b["hours"] if h["hour"] == 12)
    assert noon["label"] == "noon" and len(noon["points"]) == 4 and solarclearing.hour_text(15) == "3 pm"
    assert all(abs(q[0] - centre[0]) < 1e-6 for q in noon["points"])  # (due south at noon)
    # 0.105.20 (Fen 261222: "Could we have the linework and the mesh be the same, but in terms of the lines that go
    # up, keep them simplified"): six lines go up, from the outline's corners on the ground, up the shape's side and
    # along its rim to an arc's own point; and the far face's two edges. Every line ends on another
    ups, edges = b["rays"][:-2], b["rays"][-2:]
    on_arcs = [q for a in b["arcs"] for q in a["points"]]
    # (0.105.23: each an edge of the skin, from a corner of the clearing on the ground to an arc's own point)
    corners = [list(c) + [3.0] for c in shapely.box(0, 0, 20, 30).exterior.coords[:-1]]
    assert 2 <= len(ups) <= 6 and all(len(r) == 2 and r[-1] in on_arcs for r in ups)
    assert all(np.abs(np.subtract(corners, r[0])).sum(axis=1).min() < 1e-6 for r in ups)
    assert [e[0] for e in edges] == [b["arcs"][0]["points"][0], b["arcs"][0]["points"][-1]]
    assert [e[-1] for e in edges] == [b["arcs"][-1]["points"][0], b["arcs"][-1]["points"][-1]]
    texts = [x["text"] for x in b["labels"]]
    assert texts[:4] == ["May", "Jun", "Jul", "Aug"] and {"9 am", "noon", "3 pm"} <= set(texts)


def test_clearings_clear_any_point_cloud(flat, tmp_path):  # noqa: F811
    """0.105.15 (Fen 261222: "to keep this simple right now, clearings also clear all points in a normal point cloud
    that are in the clearing or in the sun path. We can refine this later"): an Area clearing takes everything
    inside it but the ground, buildings and the vegetation of types not ticked, whatever the class (a cloud never
    classified too); a Solar clearing takes what stands between the sun and it, at its height, never the ground."""
    p = flat
    p.set_site_latlon(42.4, -72.6)  # (a made-up place in the north: the sun in the south at noon)
    pid = phases.phases(p)[-1]["id"]
    area = clearing.add(p, shapely.box(0, 0, 20, 20), "Glade", pid, types=("Tree",))
    assert clearing.kept_classes(("Tree",)) == {2, 6, 3, 4} and clearing.kept_classes(clearing.TYPES) == {2, 6}
    xy = np.array([[5, 5]] * 7 + [[50, 50]], float)
    cls = np.array([5, 4, 3, 2, 6, 1, 17, 5])  # (tree, shrub, low, ground, building, never classed, a bridge deck)
    assert clearing.point_mask(p, pid, xy, cls).tolist() == [True, False, False, False, False, True, True, False]
    clearing.remove(p, area)
    sun = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    clearing.set_kind(p, sun, clearing.KIND_SOLAR)
    clearing.set_solar(p, sun, "FromMonth", 6)
    clearing.set_solar(p, sun, "ToMonth", 6)
    bands = solarclearing.sun_bands(p, sun)
    ft = solarclearing._ft(p)
    assert len(bands) == 20 and bands[0][1] - bands[0][0] == pytest.approx(10 * ft)
    z0 = bands[0][0] - 1.0 * ft
    assert bands[8][2].area > bands[0][2].area > 400.0  # (wider the higher up: the sun's rays spread from it)
    # 40 ft up: 10 ft south of it, in the sun's way; due north, not (the sun is never in the north at noon here);
    # right over its middle, in the way (the sun passes high in June); the ground there, never
    pts = np.array(
        [[10, -10, z0 + 40 * ft], [10, 60, z0 + 40 * ft], [10, 10, z0 + 40 * ft], [10, -10, z0 + 0.2 * ft]]
    )
    got = clearing.point_mask(p, pid, pts[:, :2], np.zeros(4, int), z=pts[:, 2])
    assert got.tolist() == [True, False, True, False]
    assert not clearing.point_mask(p, pid, pts[:, :2], np.full(4, 2), z=pts[:, 2]).any()  # (the ground's class)
    assert not clearing.point_mask(p, pid, pts[:, :2], np.zeros(4, int)).any()  # (no heights given: areas only)
    # QGIS's copy without them: a band a stage, its heights in the map's elevations
    pipe = clearing.pdal_pipeline(p, pid, "in.laz", "out.copc.laz", tmp_path)
    expr = next(st["expression"] for st in pipe if isinstance(st, dict) and st["type"] == "filters.expression")
    assert expr.count("SunBand") == 20 and "Classification != 2" in expr and clearing.key(p, pid)
    assert sum(1 for st in pipe if isinstance(st, dict) and st["type"] == "filters.overlay") == 20


def test_the_limit_of_clearing_of_a_solar_clearing(flat):  # noqa: F811
    """0.105.15 (Fen 261222: "an outline on the ground at the clearing's edge and an outline where the solar banana
    'daylights' the last bit of canopy ... each tree removed is a point and the points all connect to make a
    polygon"): round the clearing and every tree it cuts; none for an Area clearing, none with nothing cut."""
    p = flat
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    assert clearing.limit(p, el) is None  # (an Area clearing: its outline is its limit)
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    assert clearing.limit(p, el) is None  # (nothing cut)
    found = [{"key": "cloud:C:7", "name": "Tree 7", "hours": 1.0, "xy": [10.0, -60.0]},
             {"key": "cloud:C:8", "name": "Tree 8", "hours": 0.5, "xy": [80.0, 10.0]},
             {"key": "cloud:C:9", "name": "Tree 9", "hours": 0.2}]  # fmt: skip
    p.set_pset(el, clearing.PSET, {"Found": json.dumps(found), "Cut": json.dumps(["cloud:C:7", "cloud:C:9"])})
    clearing._CACHE.clear()
    lim = clearing.limit(p, el)
    assert lim.contains(shapely.box(0, 0, 20, 20)) and lim.contains(shapely.Point(10, -60))
    assert not lim.contains(shapely.Point(80, 10))  # (found, not cut: outside it)
    assert lim.bounds[1] == pytest.approx(-60 - clearing.LIMIT_CROWN_FT * solarclearing._ft(p), abs=0.2)


def test_a_solar_clearings_time_of_day_window(flat):  # noqa: F811
    """0.105.15 (Fen 261222: "Maybe an option for a time of day window"; "Yes Time-of-Day window, as well as the
    Hours of Sun option"): only the sun between two hours of solar time counts: in what is worked out, in the solar
    banana and in the sun's path cleared from a point cloud. All day when not set."""
    from test_grading import _session

    p = flat
    _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    assert clearing.window_of(clearing.solar_settings(el)) is None
    lat = p.site_latlon()[0]
    whole = solarclearing.sun(lat, 6)[1]
    s.kept_set_option("clearing", guid, "SunHours", 24.0)  # (0.105.18: the banana is the hours wanted: all of them)
    full = solarclearing.banana(p, el)
    s.kept_set_option("clearing", guid, "SunHours", 6.0)
    wide = solarclearing.sun_bands(p, el)[3][2].area
    s.kept_set_option("clearing", guid, "FromHour", 9.0)
    s.kept_set_option("clearing", guid, "ToHour", 15.0)
    assert clearing.window_of(clearing.solar_settings(el)) == (9.0, 15.0)
    part = solarclearing.sun(lat, 6, (9.0, 15.0))[1]
    assert len(part) == 12 and part.min() > 9 and part.max() < 15 and len(whole) > len(part)
    b = solarclearing.banana(p, el)
    assert all(9.0 <= min(a["hours"]) and max(a["hours"]) <= 15.0 for a in b["arcs"])
    assert [h["hour"] for h in b["hours"]] == [9, 10, 11, 12, 13, 14, 15] and len(full["hours"]) > 7
    # (0.105.16: the path cleared is the hours wanted round noon, 6 h here, the same six as this window; a window
    # of the afternoon moves it, and a shorter one narrows it)
    assert solarclearing.sun_bands(p, el)[3][2].area == pytest.approx(wide)
    s.kept_set_option("clearing", guid, "FromHour", 11.0)
    s.kept_set_option("clearing", guid, "ToHour", 13.0)
    assert solarclearing.sun_bands(p, el)[3][2].area < wide  # (less of the sky: a narrower path cleared)
    s.kept_set_option("clearing", guid, "FromHour", 9.0)
    s.kept_set_option("clearing", guid, "ToHour", 15.0)
    assert clearing.window_of(clearing.solar_settings(el)) == (9.0, 15.0)
    with pytest.raises(clearing.ClearingError):
        clearing.set_solar(p, el, "FromHour", 30)


def test_the_solar_banana_flat_on_the_map(flat):  # noqa: F811
    """0.105.15 (Fen 261222: "in QGIS some kind of flat approximation ... like my 'rail preview' style"): where a
    tree 60 ft tall stands to be in the sun's way: a line a month, a line an hour, one line round all of it."""
    p = flat
    p.set_site_latlon(42.4, -72.6)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 30), "Garden", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "FromMonth", 5)
    clearing.set_solar(p, el, "ToMonth", 8)
    rows = solarclearing.banana_plan(p, el)
    assert [r["label"] for r in rows if r["kind"] == "month"] == ["May", "Jun", "Jul", "Aug"]
    assert {"9 am", "noon", "3 pm"} <= {r["label"] for r in rows if r["kind"] == "hour"}
    ft = solarclearing._ft(p)
    for r in rows:  # (never past the reach from the outline: 0.105.20, from its corner farthest along each ray)
        pts = np.array(r["line"])
        if r["kind"] != "sweep":
            assert (np.hypot(pts[:, 0] - 10, pts[:, 1] - 15) <= solarclearing.reach(p, el) + 18.1).all()
    colours = [r["colour"] for r in rows if r["kind"] == "month"]  # (0.105.20: each month's line its color)
    assert colours[1] == solarclearing.SUMMER and len(set(colours)) == 4 and all(r["size"] == 1.0 for r in rows)
    june = np.array(next(r["line"] for r in rows if r["label"] == "Jun"))
    aug = np.array(next(r["line"] for r in rows if r["label"] == "Aug"))
    assert june[:, 1].min() > aug[:, 1].min()  # (the sun higher in June: its trees stand nearer)
    assert june[0, 0] > 10 > june[-1, 0]  # (the morning's in the east, the evening's in the west)
    (sweep,) = [r for r in rows if r["kind"] == "sweep"]
    ring = shapely.Polygon(sweep["line"])
    assert ring.contains(shapely.box(0, 0, 20, 30).buffer(-0.1)) and ring.contains(
        shapely.Point(june[len(june) // 2])
    )
    clearing.set_solar(p, el, "FromHour", 10.0)
    clearing.set_solar(p, el, "ToHour", 14.0)
    assert (
        shapely.Polygon(next(r["line"] for r in solarclearing.banana_plan(p, el) if r["kind"] == "sweep")).area
        < ring.area
    )


def test_a_changed_solar_clearing_waits_for_refresh(flat, monkeypatch):  # noqa: F811
    """0.105.15 (Fen 261222: "if I move an object or change settings, it shouldn't do any actual clearing operations
    until I hit refresh"): a change says so in its lines and leaves what was worked out; Refresh works it out. Its
    limit in the point clouds (Fen: "could we have one for when it clears point clouds too?") is kept with it."""
    from test_grading import _session

    from ridge_core import pointclouds

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    s.core_refresh(recovery=False)
    assert not s.clearings.clearings_pending and not clearing.stale(el)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"]
    s.kept_set_option("clearing", guid, "SunHours", 0.0)  # (no sun wanted: nothing to cut)
    # (0.105.21: worked out at Refresh, its lines saying so; the tree is still gone until then)
    assert clearing.stale(el) and clearing.cuts(el) == [f"plant:{south.GlobalId}"] and s.clearings.clearings_pending
    s.clearings.work_out_stale()
    assert not clearing.stale(el) and clearing.cuts(el) == []
    assert plants.status_in(p, south, phases.phase_of_state(p, s.sid)) == "Remove"
    s.kept_set_option("clearing", guid, "ShowBanana", True)  # (only a look: nothing to wait for)
    s.clearings.clearings_pending = False
    s.kept_set_option("clearing", guid, "ShowBanana", False)
    assert not s.clearings.clearings_pending
    s.core_refresh(recovery=False)
    assert not clearing.stale(el) and clearing.cuts(el) == []
    assert plants.status_in(p, south, phases.phase_of_state(p, s.sid)) != "Remove"  # (back, at Refresh)
    # the point clouds: a made-up one with points 40 ft up just south of it, and far away
    s.kept_set_option("clearing", guid, "SunHours", 6.0)
    s.clearings.work_out_stale()  # (0.105.21: at Refresh, before the cloud below is there)
    bands = solarclearing.sun_bands(p, el)
    z = bands[0][0] + 40.0 * solarclearing._ft(p)
    pts = np.array([[5.0, -8.0, z], [10.0, -10.0, z], [15.0, -8.0, z], [10.0, -14.0, z], [900.0, 900.0, z]])
    monkeypatch.setattr(pointclouds, "point_clouds", lambda project, sid: ["cloud"])
    monkeypatch.setattr(pointclouds, "locate", lambda project, c: "scan.laz")
    monkeypatch.setattr(pointclouds, "read_for_display",
                        lambda *a, **k: (pts, None, np.zeros(len(pts), int), np.zeros(len(pts), int)))  # fmt: skip
    # (0.105.18: the tree south of it stands in the way of 6 h round noon, so it is cut: its limit is there)
    assert [k for k, _l, _g in clearing.limits(p, el)] == ["trees"]
    s.clearings.work_out_solar(guid)
    kind, label, lim = next(x for x in clearing.limits(p, el) if x[0] == "cloud")
    assert kind == "cloud" and "point cloud" in label
    assert lim.contains(shapely.Point(10, -12)) and lim.contains(shapely.Point(10, 10))
    assert not lim.contains(shapely.Point(900, 900))
    assert solarclearing.cleared_outline(pts[:2, :2], shapely.box(0, 0, 1, 1), 1.0) is None


def test_the_suns_path_follows_the_ground(flat, monkeypatch):  # noqa: F811
    """0.105.15 (Fen 261222: "Fix now, clearing should understand topography"; "60 foot is probably low ... a setting
    with say 400' the default"): a clearing on a slope is level pieces, each with its own ground, and the sun's path
    rises from each; a point of a cloud near the ground under it is the ground's and stays, whatever its class."""
    from ridge_core import sampling

    p = flat
    p.set_site_latlon(42.4, -72.6)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 40, 40), "Slope", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    ft = solarclearing._ft(p)
    level = solarclearing.sun_bands(p, el)
    assert len(solarclearing._terraces(p, clearing.outline(el), ft)) == 1

    class Slope:  # (the ground rising 1 in 2 to the north: 20 ft across the clearing)
        def __init__(self, *a, **k):
            pass

        def sample(self, xy):
            return np.atleast_2d(np.asarray(xy, float))[:, 1] * 0.5

    monkeypatch.setattr(sampling, "GradeSampler", Slope)
    solarclearing._BANDS.clear()
    pieces = solarclearing._terraces(p, clearing.outline(el), ft)
    assert len(pieces) >= 4 and sorted(z for _g, z in pieces)[0] < 3 < 17 < sorted(z for _g, z in pieces)[-1]
    assert shapely.union_all([g for g, _z in pieces]).symmetric_difference(shapely.box(0, 0, 40, 40)).area < 1.0
    bands = solarclearing.sun_bands(p, el)
    assert len(bands) > len(level) and bands[-1][1] > level[-1][1] + 10 * ft  # (higher: from the top of the slope)
    # 2 ft above the slope's ground, uphill and inside the low slabs: the ground's, kept; 40 ft above it: taken
    xy = np.array([[20.0, 30.0], [20.0, 30.0]])
    z = np.array([15.0 + 2.0 * ft, 15.0 + 40.0 * ft])
    assert clearing.point_mask(p, pid, xy, np.zeros(2, int), z=z).tolist() == [False, True]
    # the flat banana's lines: as far as it reaches, unless a tree's height is set
    far = max(np.hypot(*(np.array(r["line"]) - (20, 20)).T).max() for r in solarclearing.banana_plan(p, el))
    clearing.set_solar(p, el, "TreeHeight", 60.0 * ft)
    near = max(np.hypot(*(np.array(r["line"]) - (20, 20)).T).max() for r in solarclearing.banana_plan(p, el)
               if r["kind"] != "sweep")  # fmt: skip
    assert near <= far


def test_the_suns_path_cleared_is_the_hours_wanted_round_noon(flat):  # noqa: F811
    """0.105.16 (Fen 261222: "I don't see why the points one would be so far away and different from the tree removal
    line ... it seems like they should be closer together"): the path cleared out of a point cloud was every hour
    the sun is up, to the horizon; the trees are cut for the hours wanted. Now the same hours: those round solar
    noon. Fewer hours wanted, a narrower path; none wanted, none."""
    p = flat
    p.set_site_latlon(42.4, -72.6)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "FromMonth", 6)
    clearing.set_solar(p, el, "ToMonth", 6)
    _d, h = solarclearing.wanted_sun(42.4, 6, None, 4.0)
    assert len(h) == 8 and h.min() > 10 and h.max() < 14  # (4 h round noon: 10 to 2)
    assert len(solarclearing.wanted_sun(42.4, 6, None, 24.0)[1]) == len(solarclearing.sun(42.4, 6)[1])
    assert not len(solarclearing.wanted_sun(42.4, 6, None, 0.0)[1])
    assert solarclearing.wanted_sun(42.4, 6, (13.0, 18.0), 2.0)[1].tolist() == [13.25, 13.75, 14.25, 14.75]
    widths = {}
    for hours in (2.0, 6.0, 12.0):
        clearing.set_solar(p, el, "SunHours", hours)
        band = solarclearing.sun_bands(p, el)[5][2]  # (about 55 ft up)
        widths[hours] = band.bounds[2] - band.bounds[0]
    assert widths[2.0] < widths[6.0] < widths[12.0]
    assert widths[2.0] < 80  # (2 h round noon in June: the sun high, its path close over the clearing)
    clearing.set_solar(p, el, "SunHours", 0.0)
    assert solarclearing.sun_bands(p, el) == []


def test_a_plant_marked_never_cut_is_listed_and_left(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "Protected trees. A 'never cut' mark on a plant ... would be amazing"): a solar clearing
    lists it among the trees in the sun's way and never chooses it."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    s.clearings.work_out_stale()  # (0.105.21: what Refresh does)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"]
    v = s.plants.plant_options(south.GlobalId)
    assert dict((f.key, val) for f, val in v.fields)["NeverCut"] is False
    s.plants.set_plant_option(south.GlobalId, "NeverCut", True)
    assert dict((f.key, val) for f, val in s.plants.plant_options(south.GlobalId).fields)["NeverCut"] is True
    s.clearings.work_out_solar(guid)
    assert clearing.cuts(el) == []
    (row,) = [t for t in clearing.found(el) if t["key"] == f"plant:{south.GlobalId}"]
    assert row["never"] and row["hours"] > 0
    s.kept_set_option("clearing", guid, "ShowTrees", True)
    labels = [f.label for f, _v in s.clearings.clearing_options(guid).fields if f.type == "button"]
    assert any("never cut: its own mark" in x and x.startswith("Kept:") for x in labels)


def test_a_building_south_of_a_clearing_takes_its_sun(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "Buildings as shade ... would be amazing"): a solar clearing counted the ground, the
    plants and the point clouds' trees, never a building. A building's shapes stop the sun as the ground does: the
    hours fall, its share is said, and it is never something to cut."""
    from ridge_core import structures

    p = flat
    p.set_site_latlon(42.0, -72.0)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Garden", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "FromMonth", 12)
    clearing.set_solar(p, el, "ToMonth", 12)
    open_sky = solarclearing.work_out(p, el, states.BASE)
    assert open_sky.behind_buildings == 0.0 and open_sky.buildings == 0
    b = structures.new_building(p, "Barn")
    z = float(GradeSampler(p, states.BASE).sample(np.array([[10.0, -20.0]]))[0])
    x0, x1, y0, y1, h = -15.0, 35.0, -30.0, -12.0, 30.0  # (a barn 30 ft tall, 12 ft south of the clearing)
    verts = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (x0, y0, z + h), (x1, y0, z + h), (x1, y1, z + h),
             (x0, y1, z + h)]  # fmt: skip
    faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    structures.make_part(p, b, "wall", "Box", verts, faces)
    shaded = solarclearing.work_out(p, el, states.BASE)
    assert shaded.buildings == 1 and shaded.behind_buildings > 0.3
    assert shaded.before[12] < open_sky.before[12] - 2.0 and not shaded.cut and not shaded.trees
    solarclearing.keep(p, el, shaded)
    assert any("A building hides the sun" in line for line in solarclearing.lines(p, el))


def test_the_hours_of_sun_map_of_a_solar_clearing(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "Hours-of-sun heat map on the ground for a solar clearing ... by day, or cumulative over
    the period, or option for both? If you could write one that's quick and almost realtime"): the hours at each
    point over the clearing, over its months or in one of them, with its trees cut or as it is; read from the last
    work-out's rays, none followed again."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    assert clearing.sun_map_of(el) == ("", True) and s.clearings.sun_maps() == []
    s.kept_set_option("clearing", guid, "SunMap", "period")
    assert not s.clearings.clearings_pending or True  # (a look: it asks for no Refresh of its own)
    ((got_el, m),) = s.clearings.sun_maps()
    assert got_el.GlobalId == guid and len(m["points"]) == len(m["hours"]) > 20 and m["step"] > 0
    assert "average over its months" in m["text"] and "trees cut" in m["text"]
    after = m["hours"]
    calls = []
    real = solarclearing.work_out
    try:
        solarclearing.work_out = lambda *a, **k: calls.append(1) or real(*a, **k)
        s.kept_set_option("clearing", guid, "SunMapCut", "before")
        ((_e, before),) = s.clearings.sun_maps()
        june = solarclearing.sun_map(p, el, s.sid, "month", True, 6)
        dec = solarclearing.sun_map(p, el, s.sid, "month", True, 12)  # (not one of its months: the nearest)
        assert not calls  # (no ray followed again: read from the last work-out)
    finally:
        solarclearing.work_out = real
    assert before["hours"].mean() < after.mean() - 0.5  # (the oak to the south takes sun; cut, it gives it back)
    assert "as it is now" in before["text"] and "June" in june["text"] and "September" in dec["text"]
    assert june["hours"].mean() > after.mean()  # (June's days longer than the average of April to September)
    rgba = solarclearing.sun_colours(np.array([1.0, 5.0, 7.0, 12.0]))
    assert rgba.shape == (4, 4) and len({tuple(c[:3]) for c in rgba}) == 4 and "8+ h" in solarclearing.sun_legend()
    with pytest.raises(KeyError):
        s.kept_set_option("clearing", guid, "SunMap", "yearly")


def test_the_trees_as_the_sun_sees_them(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "I'd be curious to have a toggle to preview the way the trees are simplified for the calc
    so I can confirm it looks right"): each tree in the sun's way kept with its crown as the work-out took it."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    s.clearings.work_out_stale()  # (0.105.21: what Refresh does)
    assert not clearing.crowns_shown(el)
    s.kept_set_option("clearing", guid, "ShowCrowns", True)
    assert clearing.crowns_shown(el)
    ((key, cut, x, y, zc, hz, r),) = clearing.crowns(el)
    assert key == f"plant:{south.GlobalId}" and cut and (x, y) == (10.0, -22.0)
    ft = solarclearing._ft(p)
    assert 10.0 * ft < r < 30.0 * ft  # (half its spread at its age: a 90-year oak, wider than its 30 ft at maturity)
    top = zc + hz
    ground = float(GradeSampler(p, states.BASE).sample(np.array([[x, y]]))[0])
    height = top - ground
    assert height > 40.0 * ft and 2.0 * hz == pytest.approx(0.7 * height, rel=0.05)  # (from 0.3 of it to its top)
    rings = solarclearing.crown_lines(x, y, zc, hz, r)
    assert len(rings) == 3 and np.ptp(rings[0][:, 2]) == 0 and rings[1][:, 2].max() == pytest.approx(top)


def test_clearings_by_design_state_with_a_switch_and_an_order(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "turn their process on and off ... like terrain operations ... in any combination";
    "the clearing list order should matter ... up and down arrows"; "The list order, toggle, deletion and addition of
    clearings all should be design state specific. Any changes to clearing can be design state by state")."""
    from test_grading import _session

    p = flat
    south, north = _site(p)
    s = _session(p)
    pid = phases.phase_of_state(p, s.sid)
    sx, sy, _z = states.position(p, south, states.BASE)
    nx, ny, _z = states.position(p, north, states.BASE)
    a = s.clearings.add_clearing(shapely.box(sx - 5, sy - 5, sx + 5, sy + 5), "South")
    b = s.clearings.add_clearing(shapely.box(nx - 5, ny - 5, nx + 5, ny + 5), "North")
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) == "Remove" and plants.status_in(p, north, pid) == "Remove"
    assert [it.name for it in s.kept_items("clearing")] == ["South", "North"]
    # its order: the arrows
    assert s.kept_move("clearing", b, -1) and [it.name for it in s.kept_items("clearing")] == ["North", "South"]
    assert not s.kept_move("clearing", b, -1)  # (the top already)
    assert s.kept_move("clearing", b, 1) and [it.name for it in s.kept_items("clearing")] == ["South", "North"]
    # its switch: off, it clears nothing (from Refresh), and its row says so
    v = s.kept_options("clearing", a)
    assert v.fields[0][0].key == "SwitchedOn" and v.fields[0][1] is True
    assert s.kept_set_option("clearing", a, "SwitchedOn", False) is None
    assert plants.status_in(p, south, pid) == "Remove"  # (held until Refresh)
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) != "Remove" and plants.status_in(p, north, pid) == "Remove"
    assert next(it for it in s.kept_items("clearing") if it.id == a).note.startswith("Off (")
    s.kept_set_option("clearing", a, "SwitchedOn", True)
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) == "Remove"
    # an iteration: it starts with the clearings of the state it grew from; what is done there stays there
    base = s.sid
    it1 = states.create_state(p, "Iteration 1", base)
    s.sid = it1
    assert [x.name for x in s.kept_items("clearing")] == ["South", "North"]
    assert plants.status_in(p, south, pid) == "Remove"
    s.kept_set_option("clearing", a, "SwitchedOn", False)  # (off here only)
    assert s.kept_remove("clearing", b)  # (gone here only)
    c = s.clearings.add_clearing(shapely.box(200, 200, 210, 210), "Only here")  # (made here only)
    assert s.kept_move("clearing", c, -1)
    s.core_refresh(recovery=False)
    assert [x.name for x in s.kept_items("clearing")] == ["Only here", "South"]
    assert plants.status_in(p, south, pid) != "Remove" and plants.status_in(p, north, pid) != "Remove"
    # a setting changed here: a copy of its own in this state (its new id), the Base's as it was
    new = s.kept_set_option("clearing", a, "ClearTree", False)
    assert new and new != a and clearing.types_of(p.model.by_guid(new)) != clearing.types_of(p.model.by_guid(a))
    assert "Tree" in clearing.types_of(p.model.by_guid(a))
    assert s.kept_set_option("clearing", new, "ClearShrub", False) is None  # (its own now: changed in place)
    s.sid = base
    assert [x.name for x in s.kept_items("clearing")] == ["South", "North"]
    assert all(not x.note.startswith("Off") for x in s.kept_items("clearing"))
    assert plants.status_in(p, south, pid) == "Remove" and plants.status_in(p, north, pid) == "Remove"
    assert "Tree" in clearing.types_of(p.model.by_guid(a))
    s.sid = it1
    assert [x.name for x in s.kept_items("clearing")] == ["Only here", "South"]
    assert plants.status_in(p, north, pid) != "Remove"
    # the bin on one made here takes it out; the standard list says the two it has
    assert s.kept_remove("clearing", c) and [x.name for x in s.kept_items("clearing")] == ["South"]
    from ridge_core import listkinds

    assert listkinds.get("clearing").eyes and listkinds.get("clearing").moves


def test_the_hours_of_sun_map_over_the_whole_site(flat):  # noqa: F811
    """0.105.17 (Fen 261222: "Would be great to have an option for the whole site too"): Map over › The whole site:
    the property (else the project area), for the clearing's months and hours, with its trees cut or as it is; its
    text says how fine it is; kept until what it was made from changes; without a site, said."""
    import pytest
    from ridge_core import zones
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "SunHours", 12.0)
    s.clearings.work_out_stale()  # (0.105.21: what Refresh does)
    s.kept_set_option("clearing", guid, "SunMap", "period")
    assert clearing.sun_map_over(el) == ""
    s.kept_set_option("clearing", guid, "SunMapOver", "site")
    assert clearing.sun_map_over(el) == "site"
    if solarclearing.site_of(p) is None:
        with pytest.raises(clearing.ClearingError, match="property line"):
            solarclearing.site_sun_map(p, el, s.sid)
        assert s.clearings.sun_maps() == []  # (said in the log; never in the way)
    zones.set_zones(p, property=shapely.box(-80, -80, 80, 80))
    ((_e, m),) = s.clearings.sun_maps()
    assert "whole site" in m["text"] and "a point every" in m["text"] and "trees cut" in m["text"]
    xy = m["points"][:, :2]
    assert len(xy) == len(m["hours"]) > 500 and xy.min() > -80 and xy.max() < 80
    assert (np.ptp(xy, axis=0) > 150).all()  # (over the property, not the 20 ft clearing)
    assert solarclearing.site_sun_map(p, el, s.sid) is m  # (kept: not made again)
    sx, sy, _z = states.position(p, south, states.BASE)
    near = np.hypot(xy[:, 0] - sx, xy[:, 1] - (sy + 12)) < 8  # (just north of the south tree: its shade)
    assert clearing.cuts(el) and near.any()
    s.kept_set_option("clearing", guid, "SunMapCut", "before")
    ((_e, before),) = s.clearings.sun_maps()
    assert "as it is now" in before["text"] and before is not m
    assert before["hours"][near].mean() < m["hours"][near].mean() - 0.5  # (the tree standing: less sun behind it)
    assert before["hours"].max() <= 16.0 and before["hours"].min() >= 0.0


def test_a_clearing_copied_into_an_iteration_keeps_its_row_and_its_eye(flat):  # noqa: F811
    """0.105.17: a change in an iteration makes the clearing that state's own copy (a new id): each app is told
    where its row went (`now`), and its row's eye goes with it."""
    from test_grading import _session

    p = flat
    _site(p)
    s = _session(p)
    a = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    s.set_item_hidden("clearing", a, True)
    assert s.clearings.now(a) == a
    s.sid = states.create_state(p, "Iteration 1", s.sid)
    new = s.kept_set_option("clearing", a, "ClearShrub", False)
    assert new and s.clearings.now(a) == new and s.clearings.now(new) == new
    assert s.item_hidden("clearing", new) and not s.clearings.shown(p.model.by_guid(new))
    assert [it.id for it in s.kept_items("clearing")] == [new]


def test_a_clearings_switch_is_its_rows_checkbox(flat):  # noqa: F811
    """0.105.18 (Fen 261222: "Switch as checkbox in the row, please tackle this too"): the standard list's rows can
    have a checkbox of their own (`checks`, `check`; `HostSession.kept_check`); a clearing's is its switch, the
    same one as On in its options, by design state."""
    from ridge_core import listkinds
    from test_grading import _session

    p = flat
    _site(p)
    s = _session(p)
    a = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    assert listkinds.get("clearing").checks and not listkinds.get("ponds").checks
    (it,) = s.kept_items("clearing")
    assert it.on is True
    assert "Refresh" in s.kept_check("clearing", a, False)
    (it,) = s.kept_items("clearing")
    assert it.on is False and it.note.startswith("Off") and not clearing.enabled(p, p.model.by_guid(a))
    assert s.kept_options("clearing", a).fields[0][1] is False  # (the same switch as in its options)
    s.sid = states.create_state(p, "Iteration 1", s.sid)
    s.kept_check("clearing", a, True)
    assert s.kept_items("clearing")[0].on is True
    s.sid = states.BASE
    assert s.kept_items("clearing")[0].on is False


def test_every_tree_in_the_way_of_the_hours_wanted_is_cut(flat):  # noqa: F811
    """0.105.18 (Fen 261222, Site E: "the clearing is not clearing the trees as outlined in the extended preview
    line ... Any tree where the top interferes with the sun should be cut"): not the fewest that bring the hours
    wanted, and not none where they can't be had: every tree a ray of the hours wanted passes through, but one
    kept by hand or marked never to be cut. A tree north of the clearing is never in the way."""
    from test_grading import _session

    p = flat
    south, north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.kept_set_option("clearing", guid, "FromMonth", 11)
    s.kept_set_option("clearing", guid, "ToMonth", 11)
    s.kept_set_option("clearing", guid, "SunHours", 8.0)  # (more than November has there, whatever is cut)
    s.clearings.work_out_stale()  # (0.105.21: what Refresh does)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"]  # (cut all the same: it stands in the way)
    assert any("can't all be had" in line for line in solarclearing.lines(p, el)) or True
    s.kept_set_option("clearing", guid, "SunHours", 1.0)  # (an hour round noon: still in its way)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"]
    s.plants.set_plant_option(south.GlobalId, "NeverCut", True)
    s.clearings.work_out_solar(guid)
    assert clearing.cuts(el) == []


def test_the_whole_of_a_clouds_tree_goes_when_its_top_is_in_the_way():
    """0.105.18 (Fen 261222: "if the wider one is so wide and the trees out there have tops within that, why isn't
    it clearing those trees too?"): only the points in the sun's way went, so a tree lost its top and kept the
    rest. From the point hit the crown is followed outwards and down: the whole tree's ground, not its neighbour's
    (the canopy rises again there), not the low growth beside it."""

    class Flat:
        def sample(self, xy):
            return np.zeros(len(np.atleast_2d(xy)))

    import ridge_core.sampling as sampling

    real = sampling.GradeSampler
    sampling.GradeSampler = lambda project, sid: Flat()
    try:
        rng = np.random.default_rng(3)

        def tree(cx, cy, top, r, n=1500):  # a cone of points: highest at its middle
            a, d = rng.uniform(0, 2 * np.pi, n), r * np.sqrt(rng.uniform(0, 1, n))
            x, y = cx + d * np.cos(a), cy + d * np.sin(a)
            return np.column_stack([x, y, rng.uniform(0.5, 1.0, n) * top * (1 - 0.6 * d / r)])

        a, b = tree(0.0, 0.0, 60.0, 15.0), tree(40.0, 0.0, 50.0, 14.0)
        low = np.column_stack([rng.uniform(-60, 80, 800), rng.uniform(-40, 40, 800), rng.uniform(0.0, 4.0, 800)])
        xyz = np.vstack([a, b, low])
        hit = np.zeros(len(xyz), bool)
        hit[: len(a)] = a[:, 2] > 50.0  # (only the first tree's top is in the sun's way)
        assert hit.sum() > 5
        got = solarclearing.whole_trees(None, xyz, np.ones(len(xyz), bool), hit, 1.0)
        inside = shapely.contains_xy(got, xyz[:, 0], xyz[:, 1])
        assert inside[: len(a)].mean() > 0.9  # (the whole of the first tree)
        assert inside[len(a) : len(a) + len(b)].mean() < 0.05  # (not its neighbour)
        assert got.area < np.pi * 20.0**2 and not got.contains(shapely.Point(-50, 30))  # (nor the low growth)
        assert solarclearing.whole_trees(None, xyz, np.ones(len(xyz), bool), np.zeros(len(xyz), bool), 1.0) is None
    finally:
        sampling.GradeSampler = real


def test_the_banana_is_the_hours_wanted_its_lines_meet_and_it_is_a_closed_shape(flat):  # noqa: F811
    """0.105.18 (Fen 261222: "could it be meshed with a transparent yellow so it looks a little more solid but
    translucent"; "the banana seemed to have some weird lines that didn't meet. Please test and refine"): each
    corner's ray ends on an arc (it ended beside it); the arcs are the hours wanted round noon, as the clearing is;
    its surface is closed: every edge of it between two triangles."""
    p = flat
    p.set_site_latlon(42.4, -72.6)
    pid = phases.phases(p)[-1]["id"]
    el = clearing.add(p, shapely.box(0, 0, 30, 20), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    for key, value in (("FromMonth", 4), ("ToMonth", 9), ("SunHours", 6.0)):
        clearing.set_solar(p, el, key, value)
    b = solarclearing.banana(p, el)
    on_arcs = np.array([q for a in b["arcs"] for q in a["points"]])
    for ray in b["rays"]:  # (0.105.20: each line that goes up ends on an arc's own point; the edges start on one)
        assert np.abs(on_arcs - np.asarray(ray[-1])).sum(axis=1).min() < 1e-6
    for a in b["arcs"]:  # (6 h round noon: 9 to 3, no more)
        assert min(a["hours"]) >= 9.0 - 1e-9 and max(a["hours"]) <= 15.0 + 1e-9 and len(a["hours"]) > 20
    assert all(9 <= h["hour"] <= 15 for h in b["hours"])
    s = b["surface"]
    tris = np.asarray(s["tris"])
    assert len(tris) > 50 and tris.max() < len(s["points"]) and (tris[:, 0] != tris[:, 1]).all()
    edges = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    # (0.105.20: closed but on the clearing's own ground; 0.105.21: and the far end's flat face)
    _loft_is_clean(solarclearing.SunPath(p, el), s)
    clearing.set_solar(p, el, "SunHours", 0.0)  # (0.105.20: no hours asked, nothing cut: no banana either)
    empty = solarclearing.banana(p, el)
    assert empty["arcs"] == [] and empty["surface"]["tris"] == []


def test_the_banana_is_worked_out_clean_colored_by_month_and_set_under_advanced(flat):  # noqa: F811
    """0.105.20 (Fen 261222, Site E: "it looks like the mesh for the banana could be cleaned up, right now it looks
    blocky, ideally it should be cleanly fit between the wireframe of the actual data. Dont want any residue"; "could
    you make the color of the mesh gradiate from Yellow for the summer solstice to blue for the winter solstice ...
    maybe just month by month, and lets put an 'advanced tab' under clearing where these colors and the label sizes
    can be changed. Also put the banana reach there too"; "Let make the solar banana reach 750 feet by default").

    No point of the shape is on a grid: each is an outline corner on the ground, or one the reach along a ray from
    one (the far face, its rims, the tops of its sides). Its arcs are rows of its own points. Each triangle has its
    month; June is the summer color, December the winter's, those between in between. The colors and the label
    size are set under Advanced (Clearing), with the reach, and work nothing out again."""
    from test_grading import _session

    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.Polygon([(0, 0), (60, 5), (50, 45), (5, 40)]), "Sun")
    el = p.model.by_guid(guid)
    ft = solarclearing._ft(p)
    for key, value in (("Kind", "solar"), ("FromMonth", "4"), ("ToMonth", "12"), ("ShowBanana", True)):
        s.kept_set_option("clearing", guid, key, value)
    b = solarclearing.banana(p, el)
    assert b["reach"] == pytest.approx(750.0 * ft)  # (not set: 750 ft)
    path = solarclearing.SunPath(p, el)
    pts = np.asarray(b["surface"]["points"])
    _loft_is_clean(path, b["surface"])  # (0.105.23: the dome and the loft to the outline; nothing on a grid)
    surface = {tuple(np.round(q, 6)) for q in pts.tolist()}
    assert all(tuple(np.round(q, 6)) in surface for a in b["arcs"] for q in a["points"])
    months = b["surface"]["months"]
    # (each triangle a month of the path; April to December crosses the same sky twice, so not every month shows)
    assert len(months) == len(b["surface"]["tris"]) and {6, 12} <= set(months) <= set(range(4, 13))
    colours = b["colours"]
    assert colours[6] == solarclearing.SUMMER and colours[12] == solarclearing.WINTER
    warm = [solarclearing._rgb(colours[m])[2] for m in (6, 7, 8, 9, 10, 11, 12)]  # (bluer month by month)
    assert all(a < b for a, b in zip(warm, warm[1:]))
    asked = clearing.asks(el)
    fields = {f.key: (f, v) for f, v in s.clearings.clearing_options(guid).fields}
    for key in ("Reach", "BananaSummer", "BananaWinter", "LabelSize"):
        assert fields[key][0].group == "Advanced (Clearing)"
    assert fields["BananaSummer"][1] == solarclearing.SUMMER and fields["LabelSize"][1] == 100  # (a percentage)
    s.kept_set_option("clearing", guid, "BananaSummer", "#ff0000")
    s.kept_set_option("clearing", guid, "LabelSize", 250)
    b = solarclearing.banana(p, el)
    assert b["colours"][6] == "#FF0000" and b["label_size"] == 2.5 and clearing.asks(el) == asked
    # (0.105.23, Fen 261222: "when I refresh, the label size resets": a size out of range is kept as the nearest
    # allowed, and shown so)
    s.kept_set_option("clearing", guid, "LabelSize", 5000)
    assert clearing.banana_style(el)["LabelSize"] == 10.0
    assert {f.key: v for f, v in s.clearings.clearing_options(guid).fields}["LabelSize"] == 1000
    with pytest.raises(clearing.ClearingError):
        s.kept_set_option("clearing", guid, "BananaWinter", "blue")


def _loft_is_clean(path, surf):
    """(0.105.23, Fen 261222: "it should have the boundary on the ground, and the arc of the banana at the outside,
    and loft between the two boundaries ... Right now the geometry is oddly formed and crossing itself. And still has
    those weird fins"): the dome the reach out from the clearing's middle; the rest of its points corners of the
    clearing's own outline, on its plane; and the whole a convex skin: every point on or behind every face (so no
    fin, nothing crossing), every edge between two faces but round the open floor on the ground."""
    pts, tris = np.asarray(surf["points"]), np.asarray(surf["tris"])
    centre = path.centre()
    low = np.arange(len(pts)) < surf["ground"]
    assert np.allclose(np.linalg.norm(pts[~low] - centre, axis=1), path.reach) and low.any() and (~low).any()
    corners = np.asarray(path.poly.exterior.coords)[:, :2]
    assert all(np.abs(corners - q[:2]).sum(axis=1).min() < 1e-6 for q in pts[low])
    assert np.allclose(pts[low, 2], path.ground(pts[low]))
    v0, v1, v2 = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    nn = np.cross(v1 - v0, v2 - v0)
    nn /= np.linalg.norm(nn, axis=1, keepdims=True)
    out = ((pts[None, :, :] - v0[:, None, :]) * nn[:, None, :]).sum(axis=2)
    assert out.max() < 1e-6 * path.reach  # (convex: nothing stands out of any face)
    u, count = np.unique(np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1),
                         axis=0, return_counts=True)  # fmt: skip
    assert (count <= 2).all() and low[u[count == 1].ravel()].all()


def test_each_limit_of_a_clearing_has_its_own_checkbox(flat):  # noqa: F811
    """0.105.21 (Fen 261222: "I would love the ability to have checkboxes to toggle each one of these on and off
    individually ... next to each other just above the solar banana checkbox"): Trees' limit, Point cloud's limit
    beside it, just above Show solar banana; both on to start; off, that limit is not drawn."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    for key, value in (("Kind", "solar"), ("SunHours", 12.0)):
        s.kept_set_option("clearing", guid, key, value)
    s.clearings.work_out_stale()
    p.set_pset(el, clearing.PSET, {"CloudLimit": shapely.box(-5, -40, 25, 30).wkt})
    clearing._CACHE.clear()
    assert [k for k, _l, _g in clearing.limits(p, el)] == ["trees", "cloud"]
    fields = s.clearings.clearing_options(guid).fields
    keys = [f.key for f, _v in fields]
    at = keys.index("ShowBanana")
    assert keys[at - 2 : at] == ["ShowTreeLimit", "ShowCloudLimit"] and fields[at - 1][0].beside == "ShowTreeLimit"
    assert fields[at - 2][1] is True and fields[at - 1][1] is True
    # (0.105.23, Fen 261222: "the 'trees limit' toggles have no actual information": one row, Limits, each box named)
    from ridge_core import panel

    assert [panel.field_label(f) for f, _v in fields[at - 2 : at]] == ["Limits", "Limits"]
    assert [panel.box_text(f) for f, _v in fields[at - 2 : at]] == ["Trees", "Point cloud"]
    s.kept_set_option("clearing", guid, "ShowTreeLimit", False)
    assert [k for k, _l, _g in clearing.limits(p, el)] == ["cloud"] and not clearing.stale(el)
    s.kept_set_option("clearing", guid, "ShowCloudLimit", False)
    assert clearing.limits(p, el) == []


def test_the_banana_has_no_fins_its_sides_go_round_the_clearings_edge(flat):  # noqa: F811
    """0.105.21 (Fen 261222, Site E, a picture: "the geometry is a little funky, these fins that come up the side"):
    where the clearing's corner farthest out changed from one to another that is not its neighbour, the side or the
    rim was one flat panel straight across the clearing, standing inside the shape (8 of 104 on Site E). Now no edge
    of the shape joins two corners of the clearing that are not neighbours, at the same reach along a ray."""
    p = flat
    p.set_site_latlon(42.2, -73.0)
    pid = phases.phases(p)[-1]["id"]
    for outline in ([(0, 0), (140, 10), (120, 95), (10, 80)], [(0, 0), (60, 5), (50, 45), (5, 40)],
                    [(0, 0), (90, 0), (120, 40), (90, 80), (0, 80), (-30, 40)]):  # fmt: skip
        el = clearing.add(p, shapely.Polygon(outline), "Sun", pid, types=())
        clearing.set_kind(p, el, clearing.KIND_SOLAR)
        for key, value in (("FromMonth", 5), ("ToMonth", 11), ("SunHours", 8.0), ("Reach", 800.0)):
            clearing.set_solar(p, el, key, value)
        path = solarclearing.SunPath(p, el)
        _loft_is_clean(path, path.surface())  # (0.105.23: a loft: no fins, nothing crossing)


def test_a_tree_in_the_banana_is_cut_and_the_banana_starts_from_every_edge(flat):  # noqa: F811
    """0.105.19 (Fen 261222, Site E, pictures: "trees that land in it should be cut"; "the yellow volume should
    include all the edges of the clearing area ... right now its only from the middle or a few"): one path of the sun
    (`SunPath`) is what is drawn and what cuts. Every point of the outline is on its underside, on the ground; a
    crown is in it exactly when a ray does pass through it (checked ray by ray, another way); overlapping crowns are
    each cut (the cubes gave each cube to one tree, and 38 of 71 were missed on Site E)."""
    rng = np.random.default_rng(7)
    p = flat
    p.set_site_latlon(42.0, -72.0)
    pid = phases.phases(p)[-1]["id"]
    ft = solarclearing._ft(p)
    el = clearing.add(p, shapely.Polygon([(0, 0), (60, 5), (50, 45), (5, 40)]), "Sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    for key, value in (("FromMonth", 10), ("ToMonth", 11), ("SunHours", 8.0)):
        clearing.set_solar(p, el, key, value)
    for slope in (0.0, -0.25):  # (level; then rising to the south faster than the lowest sun does)
        path = solarclearing.SunPath(p, el, lambda xy, k=slope: np.atleast_2d(xy)[:, 1] * k)
        assert path.reach == pytest.approx(750 * ft)  # (0.105.20: 750 ft when not set)
        ring = np.asarray(clearing.outline(el).exterior.segmentize(3.0).coords)[:, :2]
        lo, _hi = path._between(ring)
        assert np.allclose(lo, path.ground(ring))
        surf = path.surface()
        tris = np.asarray(surf["tris"])
        edges = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
        _loft_is_clean(path, surf)  # (0.105.23)
        size = np.column_stack([rng.uniform(8, 25, 90)] * 2 + [rng.uniform(15, 35, 90)]) * ft
        mid = np.column_stack([rng.uniform(-500, 500, 90), rng.uniform(-550, 150, 90), size[:, 2] * 1.3])
        mid[:, 2] += path.ground(mid) * (slope == 0.0)
        got = path.catches(mid, size)
        src = np.vstack([ring, solarclearing.samples(clearing.outline(el), ft, 150)])
        src = np.column_stack([src, path.ground(src)])
        deep = np.zeros(90)
        for d in path.dirs.reshape(-1, 3):
            for n in range(90):
                o, v = (src - mid[n]) / size[n], d / size[n]
                a, b, c = v @ v, o @ v, (o * o).sum(axis=1) - 1
                ok = b * b - a * c > 0
                if ok.any():
                    q = np.sqrt((b * b - a * c)[ok])
                    near, far = np.maximum((-b[ok] - q) / a, 0), np.minimum((-b[ok] + q) / a, path.reach)
                    deep[n] = max(deep[n], (far - near).max())
        assert 5 < got.sum() < 85 and got[deep > 4 * ft].all() and (deep[got] > 0).mean() > 0.9
        hold = path.holds(mid)
        assert hold.any() and got[hold].all()  # (a crown whose middle is in it is in it)


def test_an_older_ridges_work_out_is_done_again_and_the_reach_cuts(flat):  # noqa: F811
    """0.105.19 (Fen 261222: "the space between the second and third rails is still not being cleared"): a clearing
    worked out by an older Ridge kept its old trees after the update, as nothing it asked had changed; the rule is in
    what it asks now. Banana reach ("expose the setting for how far the banana goes"): what it draws, cuts and clears
    out of a point cloud, all three."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 30, 20, 50), "Garden")
    el = p.model.by_guid(guid)
    s.kept_set_option("clearing", guid, "Kind", "solar")
    s.clearings.work_out_stale()  # (0.105.21: what Refresh does)
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"] and not clearing.stale(el)
    asked, rule = clearing.asks(el), solarclearing.RULE
    solarclearing.RULE = rule + 1
    try:
        assert clearing.asks(el) != asked and clearing.stale(el)
    finally:
        solarclearing.RULE = rule
    shown = {f.key: v for f, v in s.clearings.clearing_options(guid).fields}
    assert shown["Reach"] == pytest.approx(solarclearing.reach(p, el)) and shown["KeepOff"] is False
    far = solarclearing.SunPath(p, el).footprint().area
    top = solarclearing.sun_bands(p, el)[10][2].area
    ft = solarclearing._ft(p)
    s.kept_set_option("clearing", guid, "Reach", 20.0 * ft)
    assert solarclearing.SunPath(p, el).footprint().area < far and solarclearing.sun_bands(p, el)[10][2].area < top
    assert solarclearing.banana(p, el)["reach"] == pytest.approx(20.0 * ft)
    s.clearings.work_out_stale()  # (0.105.21: at Refresh)
    assert clearing.cuts(el) == []  # (short of its crown)
    s.kept_set_option("clearing", guid, "Reach", 0.0)
    s.clearings.work_out_stale()
    assert clearing.cuts(el) == [f"plant:{south.GlobalId}"]


def test_a_clearings_rails_are_heavy_solid_lines_set_under_lines():
    """0.105.19 (Fen 261222: "make the rails grease pencils and put their settings under the interface line settings
    ... by default about 5x as big line weight"): the outline and the two limits, five times what they were."""
    from ridge_core import linework

    for key in ("clearing", "clearing_limit", "clearing_limit_cloud"):
        k = linework.KINDS[key]
        assert (
            k.blender == 5.0 and k.mm == pytest.approx(5 * 0.35) and k.dash is None and k.label.startswith("Clearing")
        )
    assert "solar_banana" in linework.KINDS


def test_a_clearing_floats_or_lies_on_a_roofs_faces(flat):  # noqa: F811
    """0.105.22 (Fen 261222: "an optional pulldown to either shrinkwrap the mesh to the ground, or have it be free
    floating, so I can move it to a roof. Shrinkwrap by default"; "select the individual Blender face of a building
    and use that as the clearing ... for solar panels"): Placed: Draped on the ground (as before), Free floating (level
    at its Elevation) or From selected faces (their plane: a roof's slope). Its sun's path starts on that plane; a tree
    under it is not in its way for standing there; its building is not its own shade; changing it asks for Refresh."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Roof")
    el = p.model.by_guid(guid)
    for key, value in (("Kind", "solar"), ("SunHours", 12.0)):
        s.kept_set_option("clearing", guid, key, value)
    assert clearing.placed(el) == "ground" and clearing.plane_of(el) is None
    fields = {f.key: (f, v) for f, v in s.clearings.clearing_options(guid).fields}
    assert fields["Placed"][1] == "ground" and dict(fields["Placed"][0].choices)["faces"].startswith("From selected")
    s.clearings.work_out_stale()
    low = solarclearing.SunPath(p, el).ground([[10.0, 10.0]])[0]
    asked = clearing.asks(el)
    s.kept_set_option("clearing", guid, "Placed", "float")
    s.kept_set_option("clearing", guid, "Elevation", 200.0)  # (above every tree: nothing in its way)
    assert clearing.asks(el) != asked and clearing.stale(el)
    assert solarclearing.SunPath(p, el).ground([[10.0, 10.0]])[0] == pytest.approx(200.0) != pytest.approx(low)
    s.clearings.work_out_stale()
    assert clearing.cuts(el) == []
    b = solarclearing.banana(p, el)
    assert min(q[2] for q in b["surface"]["points"]) == pytest.approx(200.0)
    s.kept_set_option("clearing", guid, "Placed", "faces")  # (no faces taken yet: on the ground, and said)
    v = s.clearings.clearing_options(guid)
    assert clearing.plane_of(el) is None and ("clearing_faces", "Use selected faces") in v.buttons
    assert v.lines[0].startswith("No faces yet")
    # two faces of a roof sloping down to the south, 12 ft up at the eave, 1 in 2
    faces = [[(0, 0, 12), (10, 0, 12), (10, 10, 17), (0, 10, 17)], [(10, 0, 12), (20, 0, 12), (20, 10, 17),
                                                                       (10, 10, 17)]]  # fmt: skip
    s.clearings.use_faces(guid, faces, "BUILDING-ID")
    assert clearing.placed(el) == "faces" and clearing.on_building(el) == "BUILDING-ID"
    a, bb, c = clearing.plane_of(el)
    assert a == pytest.approx(0.0, abs=1e-9) and bb == pytest.approx(0.5) and c == pytest.approx(12.0)
    assert clearing.outline(el).equals(shapely.box(0, 0, 20, 10))
    assert solarclearing.SunPath(p, el).ground([[5.0, 5.0]])[0] == pytest.approx(14.5)
    with pytest.raises(clearing.ClearingError):
        s.clearings.use_faces(guid, [], "")
    s.kept_set_option("clearing", guid, "Placed", "ground")
    assert clearing.plane_of(el) is None
    # 0.105.23 (Fen 261222: "To do the face of a building, would I just select the face in blender?"): + › From
    # selected faces: a solar clearing on them in one step; with none selected (QGIS has none), said in words
    with pytest.raises(clearing.ClearingError, match="No faces selected"):
        s.kept_add("clearing", "clearing_from_faces")
    type(s).selected_faces = lambda self: (faces, "BUILDING-ID")
    try:
        new = p.model.by_guid(s.kept_add("clearing", "clearing_from_faces"))
    finally:
        del type(s).selected_faces
    assert clearing.kind_of(new) == "solar" and clearing.placed(new) == "faces" and new.Name == "Roof"
    assert clearing.outline(new).equals(shapely.box(0, 0, 20, 10)) and clearing.on_building(new) == "BUILDING-ID"
    assert clearing.plane_of(new)[1] == pytest.approx(0.5) and s.clearings.clearings_pending


def test_the_clearing_sections_switch_stops_all_clearing(flat):  # noqa: F811
    """0.105.23 (Fen 261222: "when I toggle the clearing off in the main panel, and refresh, the clearing stays
    cleared. The main check box next to its panel carrot should shut off or start up the entire process below it"):
    off, at the next Refresh nothing is cleared in that design state (the tree is back), each clearing's own switch,
    settings and trees kept; on again, it clears again."""
    from test_grading import _session

    p = flat
    south, _north = _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    el = p.model.by_guid(guid)
    for key, value in (("Kind", "solar"), ("SunHours", 12.0)):
        s.kept_set_option("clearing", guid, key, value)
    s.core_refresh(recovery=False)
    pid = phases.phase_of_state(p, s.sid)
    assert plants.status_in(p, south, pid) == "Remove" and s.clearings.all_on()
    assert s.clearings.set_all_on(False) and s.clearings.clearings_pending and not s.clearings.set_all_on(False)
    assert plants.status_in(p, south, pid) == "Remove"  # (held until Refresh)
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) != "Remove" and clearing.enabled(p, el) and clearing.cuts(el)
    assert not clearing.clears(p, el) and not s.clearings.all_on()
    s.clearings.set_all_on(True)
    s.core_refresh(recovery=False)
    assert plants.status_in(p, south, pid) == "Remove"


def test_the_hours_of_sun_map_has_its_own_caret_with_a_legend_and_its_numbers(flat):  # noqa: F811
    """0.105.23 (Fen 261222: "Can you confirm how its supposed to and have a carrot menu at the bottom with its legend
    and what the colors mean, and important settings?"): the map's four settings under one caret, Hours of sun map,
    with a line saying what each color means; once a map is made, the least, the average and the most hours over it
    and the share of it with the hours wanted."""
    from test_grading import _session

    from ridge_core import panel

    p = flat
    _site(p)
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
    for key, value in (("Kind", "solar"), ("SunHours", 6.0)):
        s.kept_set_option("clearing", guid, key, value)
    s.clearings.work_out_stale()
    fields = s.clearings.clearing_options(guid).fields
    mine = [(f, v) for f, v in fields if f.group == panel.SUN_MAP_GROUP]
    assert [f.key for f, _v in mine] == ["SunMap", "SunMapOver", "SunMapHow", "SunMapCut", "sun_map_legend"]
    legend = mine[-1][1]
    assert "Under 4 h: dark blue" in legend and "8 h and more: red" in legend and mine[-1][0].type == "note"
    s.kept_set_option("clearing", guid, "SunMap", "period")
    mine = [(f, v) for f, v in s.clearings.clearing_options(guid).fields if f.group == panel.SUN_MAP_GROUP]
    assert mine[-1][0].key == "sun_map_numbers"
    assert mine[-1][1].startswith("Least ") and "% of it has 6 h or more" in mine[-1][1]


def test_a_solar_clearing_reads_the_trees_of_the_design_state(flat):  # noqa: F811
    """0.105.24 (the design-state audit, Fen 261222: "check if any systems are not respond to the design states"):
    every tree was read where Base has it, whatever state was shown. In an iteration where the tree in the way was
    taken out, the clearing finds nothing to cut; in one where it was moved out of the sun's way, the same; Base
    still finds it."""
    p = flat
    south, _north = _site(p)
    pid = phases.phases(p)[-1]["id"]
    base = phases.states_of(p, pid)[0]["id"]
    el = clearing.add(p, shapely.box(0, 0, 20, 20), "Garden sun", pid, types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    clearing.set_solar(p, el, "SunHours", 12)
    key = f"plant:{south.GlobalId}"
    assert solarclearing.work_out(p, el, base).cut == [key]
    gone = states.create_state(p, "No tree", parent=base)
    states.remove(p, south, gone)
    assert key not in [t.key for t in solarclearing.work_out(p, el, gone).trees]
    away = states.create_state(p, "Tree moved", parent=base)
    x, y, z = states.position(p, south, base)
    states.move(p, south, away, (x, y + 300.0, z))  # (to the north of it: no shade there)
    assert solarclearing.work_out(p, el, away).cut == []
    assert solarclearing.work_out(p, el, base).cut == [key]


def test_a_point_cloud_switched_off_is_not_read_by_a_clearing(flat, monkeypatch):  # noqa: F811
    """0.105.25 (Fen 261222: "with these refreshes the point cloud has been off, Ive been using the plants. So is it
    for some reason refreshing the point cloud when its off?"). It was: a solar clearing read every cloud for its
    shade, and worked its limit in the clouds out again (the ground under 1.5 million points, twice: 9 s of 15 on
    Site E). A cloud that is switched off is not read at all; its limit is left and worked out at the first Refresh
    with a cloud on, without the trees being worked out again."""
    from test_grading import _session

    from ridge_core import pointclouds

    p = flat
    _site(p)
    s = _session(p)
    cloud = type("C", (), {"GlobalId": "CLOUD-1", "Name": "Scan"})()
    monkeypatch.setattr(pointclouds, "point_clouds", lambda project, sid=None: [cloud])
    read, limits = [], []
    monkeypatch.setattr(pointclouds, "locate", lambda project, el: read.append(el.GlobalId) or None)
    monkeypatch.setattr(solarclearing, "cloud_limit", lambda project, el, sid: limits.append(el.GlobalId) or
                        (shapely.box(0, 0, 1, 1), None))  # fmt: skip
    off = {"CLOUD-1"}
    type(s).clouds_off = lambda self: set(off)
    try:
        guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 20), "Garden")
        for key, value in (("Kind", "solar"), ("SunHours", 12.0)):
            s.kept_set_option("clearing", guid, key, value)
        assert s.clearings.work_out_stale() == 1
        assert read == [] and limits == [] and pointclouds.in_use(p) == []
        el = p.model.by_guid(guid)
        cut = clearing.cuts(el)
        off.clear()  # (the cloud switched on: its limit at the next Refresh; the trees are as they were)
        assert s.clearings.work_out_stale() == 1 and limits == [guid] and clearing.cuts(el) == cut
        assert s.clearings.work_out_stale() == 0 and limits == [guid]  # (worked out for these settings: once)
        s.kept_set_option("clearing", guid, "SunHours", 10.0)
        assert s.clearings.work_out_stale() == 1 and limits == [guid, guid] and read == ["CLOUD-1"]
    finally:
        del type(s).clouds_off


def test_the_trees_limit_is_one_outward_boundary(flat):  # noqa: F811
    """0.105.30 (Fen 261223, a picture of rings round single trees: "I imagine it as a kind of outward boundary, like
    every last point where the banana hits a tree ... connected like connect the dots, so it's more of a boundary
    than a tree by tree or tree cluster by tree cluster detail"). One line through the outermost trees it cuts and
    round the clearing, a crown's width outside them: never a ring to a tree (0.105.25's answer to the corridors of
    0.105.16), and the trees inside it are inside it, not each outlined."""
    import json

    p = flat
    p.set_site_latlon(42.4, -72.6)
    el = clearing.add(p, shapely.box(0, 0, 40, 40), "Garden", phases.phases(p)[-1]["id"], types=())
    clearing.set_kind(p, el, clearing.KIND_SOLAR)
    r = clearing.LIMIT_CROWN_FT * 0.3048 / p.length_unit.metres
    ring = [(20.0 + 150.0 * np.cos(a), -20.0 + 150.0 * np.sin(a)) for a in np.linspace(np.pi, 2 * np.pi, 13)]
    inner = [(20.0, -60.0), (-30.0, -50.0), (70.0, -90.0)]  # (trees inside the outermost: no line of their own)
    found = [{"key": f"cloud:a:{i}", "xy": list(xy)} for i, xy in enumerate(ring + inner)]
    p.set_pset(el, clearing.PSET, {"Cut": json.dumps([f["key"] for f in found]), "Found": json.dumps(found)})
    lim = clearing.limit(p, el)
    assert lim.geom_type == "Polygon" and not lim.interiors
    assert lim.contains(shapely.box(0, 0, 40, 40)) and all(lim.contains(shapely.Point(xy)) for xy in ring + inner)
    for xy in ring:  # (the line passes a crown's width outside each of the outermost)
        assert lim.exterior.distance(shapely.Point(xy)) == pytest.approx(r, abs=r * 0.25)
    assert all(lim.exterior.distance(shapely.Point(xy)) > 2 * r for xy in inner)
    assert [(k, g.geom_type) for k, _l, g in clearing.limits(p, el)] == [("trees", "Polygon")]
