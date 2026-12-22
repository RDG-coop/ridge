"""An Alignment's profile: heights by station (0.10.0, part A; Fen 261122, docs/briefs: design-stations)."""

import numpy as np
import pytest
from test_grading import proj, z_at  # noqa: F401 (the fixture)

from ridge_core import grading, panel, states, stations, vertical
from ridge_core.refresh import refresh

STRAIGHT = np.array([[-90, 0, 0.0], [90, 0, 0.0]])  # 180 ft, west to east


def test_each_stretch_is_fixed_by_its_elevation_or_its_slope_and_the_other_is_worked_out():
    prof = vertical.build(200.0, 100.0, [
        ("a", 50.0, {"grade_by": "slope", "slope": -5.0}),  # down 5% for 50 ft: 97.5
        ("b", 150.0, {"grade_by": "elevation", "elevation": 99.5}),  # up 2% over 100 ft
        ("c", 120.0, {}),  # not a grade point
    ])  # fmt: skip
    a, b = prof.points
    assert a.elevation == pytest.approx(97.5) and a.slope_out == pytest.approx(2.0)
    assert b.slope_in == pytest.approx(2.0) and b.slope_out == pytest.approx(2.0)  # carries on to the end
    assert prof.pvis[-1].distance == 200.0 and prof.pvis[-1].elevation == pytest.approx(100.5)
    assert prof.z([0, 25, 100]) == pytest.approx([100.0, 98.75, 98.5])


def test_a_vertical_curve_by_length_or_by_k_is_a_parabola_centred_on_its_point():
    g = {"grade_by": "slope", "slope": -4.0}
    by_length = vertical.build(200.0, 100.0, [("a", 100.0, dict(g, curve_by="length", curve=40.0)),
                                              ("b", 200.0, {"grade_by": "slope", "slope": 2.0})])  # fmt: skip
    p = by_length.points[0]
    assert p.length == 40.0 and p.k == pytest.approx(40.0 / 6.0)  # K = length per 1% change of grade
    by_k = vertical.build(200.0, 100.0, [("a", 100.0, dict(g, curve_by="k", curve=40.0 / 6.0)),
                                         ("b", 200.0, {"grade_by": "slope", "slope": 2.0})])  # fmt: skip
    assert by_k.points[0].length == pytest.approx(40.0)
    d = np.array([80.0, 100.0, 120.0])
    z = by_length.z(d)
    assert z[0] == pytest.approx(100 - 0.04 * 80) and z[2] == pytest.approx(96 + 0.02 * 20)  # meets the grades
    assert z[1] == pytest.approx(96 + 40 * 0.06 / 8)  # the middle: the PVI plus A·L/8
    dz = np.diff(by_length.z(np.linspace(79, 121, 421)))
    assert (np.diff(dz) >= -1e-9).all()  # its grade changes smoothly (a sag curve)


def test_a_curve_longer_than_the_room_is_shortened_and_said_so():
    prof = vertical.build(100.0, 0.0, [("a", 30.0, {"grade_by": "slope", "slope": 5.0, "curve": 200.0}),
                                       ("b", 100.0, {"grade_by": "slope", "slope": -5.0})])  # fmt: skip
    a = prof.points[0]
    assert a.length == pytest.approx(60.0) and "shortened" in a.problem


def _profiled(p, **settings):
    el = grading.add_linear(p, STRAIGHT, ZMode="profile", StartFrom="elevation", StartElevation=4.0, **settings)
    el, k1 = stations.add(p, el, states.BASE, station=60.0, grade_by="slope", slope=5.0, curve_by="length", curve=0.0)
    el, k2 = stations.add(p, el, states.BASE, station=140.0, grade_by="elevation", elevation=3.0)
    return el, k1, k2


def test_a_linear_graded_to_its_profile(proj):  # noqa: F811
    el, _k1, _k2 = _profiled(proj)
    # 4 ft at the start, +5% to station 60 (7 ft), down to 3 ft at 140, the same grade to the end
    shown = grading.display_points(proj, [el], states.BASE)[el.GlobalId]
    assert shown[:, 2] == pytest.approx([4.0, 3.0 - 0.05 * 40])
    refresh(proj)
    on_line = np.array([[-90 + d, 0.0] for d in (10.0, 60.0, 100.0)])
    assert z_at(proj, on_line) == pytest.approx([4.5, 7.0, 5.0], abs=0.05)


def test_station_options_grey_out_what_is_worked_out(proj):  # noqa: F811
    el, k1, k2 = _profiled(proj)
    v = panel.station_options(proj, el, k1, states.BASE)
    vals = {f.key: val for f, val in v.fields}
    assert vals["grade_by"] == "slope" and vals["elevation"] == pytest.approx(7.0 + proj.origin[2])
    # 0.42 (Fen 261209): what is worked out is grey and can still be typed in (typing sets the rule); what can't
    # be set here is locked: the slope before a station with an elevation of its own
    grey = {f.key for f, _x in v.fields if f.inherited}
    assert "elevation" in grey and "slope" not in grey and "slope" not in v.disabled
    assert vals["curve_by"] == "" and vals["slope_after"] == pytest.approx(-5.0)  # (no curve; the grade to k2)
    assert "slope_after" in v.disabled  # (k2 has an elevation of its own: the slope to it is worked out)
    v2 = panel.station_options(proj, el, k2, states.BASE)
    assert "slope" in v2.disabled and {f.key: x for f, x in v2.fields}["slope"] == pytest.approx(-5.0)
    assert "slope_after" in v2.disabled  # (no station after it)
    s = next(s for s in stations.layout(proj, el).stations if s.key == k2)
    assert s.pvi is None  # (worked out only where asked)
    lay = stations.layout(proj, el)
    panel._with_profile(proj, el, lay, states.BASE)
    s = next(s for s in lay.stations if s.key == k2)
    assert "El " in stations.summary(proj, s) and "-5.00% → -5.00%" in stations.summary(proj, s)
    # 0.42: on a line not in Profile the height rows are there, greyed and locked, with why (Fen: they were hidden,
    # and looked as if they had been taken away)
    plain = grading.add_linear(proj, STRAIGHT + (0, 50, 0))
    plain, k = stations.add(proj, plain, states.BASE, station=10.0)
    pv = panel.station_options(proj, plain, k, states.BASE)
    keys = [f.key for f, _v in pv.fields]
    assert {"grade_by", "elevation", "slope", "slope_after", "curve_by"} <= set(keys) & pv.disabled
    assert dict((f.key, x) for f, x in pv.fields)["profile_note"] == "Set Heights to Profile to use these"
    # the rows in his order: name; kind with its vertex or number beside it; cross-section (its pencil); fillet with
    # its radius beside it; the grade point; the slopes; the curve under Advanced
    assert keys[:9] == ["name", "kind", "vertex", "station", "offset", "section", "st_fillet_by", "st_fillet",
                        "grade_by"]  # fmt: skip
    by = {f.key: f for f, _v in pv.fields}
    assert by["vertex"].beside == by["station"].beside == "kind" and by["st_fillet"].beside == "st_fillet_by"
    assert by["section"].choices[0] == ("", "(inherited)") and by["section"].buttons
    assert [c[1] for c in by["st_fillet_by"].choices] == ["(inherited)", "From here on"]  # (not at a vertex)
    assert by["curve_by"].group == "Advanced" and by["curve_by"].choices[0] == ("", "None (sharp)")
    assert panel.field_label(by["offset"], "ft") == "Offset along the line (ft)"


def test_the_ifc_alignment_carries_the_profile(proj):  # noqa: F811
    import ifcopenshell.api.alignment as A
    import ifcopenshell.validate

    el, _k1, _k2 = _profiled(proj)
    refresh(proj)
    [al] = proj.model.by_type("IfcAlignment")
    vert = A.get_vertical_layout(al)
    assert vert is not None
    segs = A.get_layout_segments(vert)
    assert len(segs) >= 3
    h = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(proj.model, h)
    assert not [x for x in h.statements if "Alignment" in str(x)]


BENT = np.array([[0.0, 0.0, 10.0], [40.0, 0.0, 12.0], [80.0, 30.0, 11.0], [120.0, 30.0, 11.5]])


def test_grade_points_at_every_vertex_keep_the_line_and_a_slope_moves_everything_after(proj):  # noqa: F811
    """Fen 261207: "a path with fixed percentage grade between vertex or stations ... is there a system to actually
    edit the fixed slope percentage between stations of vertex? The profile view brings it up but doesn't let me
    adjust"; his colleague's plugin sets a slope "but ... doesn't change the Z height of all the next vertex". One
    button makes every vertex a grade point by slope, at the slopes the line has now (nothing moves); a slope
    changed then moves every vertex after it by the same amount, the slopes after it kept."""
    p = proj
    el = grading.add_linear(p, BENT, ZMode="keep")
    before = grading.display_points(p, [el], states.BASE)[el.GlobalId][:, 2].copy()
    el, said = vertical.grade_at_vertices(p, el, states.BASE)
    assert "the 3 after it" in said
    prm = grading.params(el)
    assert prm["ZMode"] == "profile" and prm["StartFrom"] == "elevation"
    now = grading.display_points(p, [el], states.BASE)[el.GlobalId][:, 2]
    assert now == pytest.approx(before, abs=1e-6)  # (nothing moved)
    # the stations list says each stretch's slope
    items = panel.station_items(p, el, states.BASE)
    # 0.34 (Fen 261207: "doesn't put one on the starting vertex"): the first vertex by its elevation
    assert len(items) == 4 and "Elevation set" in items[0].name and all("Slope" in it.name for it in items[1:])
    lay = stations.layout(p, el)
    assert lay.stations[0].vertex_no == 1
    first = lay.stations[1]
    assert first.vertex_no == 2
    assert stations.records(el)[first.key]["slope"] == pytest.approx(5.0)  # (2 ft over 40 ft)
    # the first stretch steeper: every vertex after it up by the same 2 ft, the later slopes as they were
    el = stations.edit(p, el, states.BASE, first.key, grade_by="slope", slope=10.0)
    moved = grading.display_points(p, [el], states.BASE)[el.GlobalId][:, 2]
    assert moved[0] == pytest.approx(before[0])
    assert moved[1:] - before[1:] == pytest.approx([2.0, 2.0, 2.0], abs=1e-6)
    # pressed again: nothing doubled, the slopes kept
    el, said = vertical.grade_at_vertices(p, el, states.BASE)
    assert len(stations.layout(p, el).stations) == 4
    assert grading.display_points(p, [el], states.BASE)[el.GlobalId][:, 2] == pytest.approx(moved, abs=1e-6)


# ---------- 0.42 (Fen 261209): stations laid over the line as it was


MIDDLE = np.array([[-90, 0, 0.0], [0, 0, 0.0], [90, 0, 0.0]])  # a vertex in the middle (in plan, a straight line)


def _on_the_ground(p, ds):
    """A line projected to terrain: each of MIDDLE's vertices on the ground, straight between them."""
    at = z_at(p, MIDDLE[:, :2])
    return np.interp(ds, [0.0, 90.0, 180.0], at)


def _heights(p, el, ds):
    g = vertical.ground_for(p, states.BASE)
    return vertical.of(p, el, g).z(np.asarray(ds, float)), g


def test_switched_to_profile_the_line_stays_where_it_was_until_a_station_has_a_height(proj):  # noqa: F811
    """Fen 261209: "The profile by station option is turned on, then whats the default? It just sits wherever it
    was until a station is added right?" (it went flat from its first point). On the ground it stays on the
    ground, at its drawn heights it keeps them; a station added changes nothing until it is given a height."""
    ds = np.linspace(0.0, 180.0, 37)
    ground = _on_the_ground(proj, ds)  # (Project to terrain: each vertex on the ground, straight between them)
    assert abs(ground[18] - (ground[0] + ground[-1]) / 2) > 0.3  # (not one straight line end to end)
    el = grading.add_linear(proj, MIDDLE, ZMode="project", Offset=0.5)
    el = grading.edit(proj, el, states.BASE, ZMode="profile")
    assert grading.params(el)["ProfileBase"] == "project"
    z, _g = _heights(proj, el, ds)
    assert z == pytest.approx(ground + 0.5, abs=0.02)
    el, key = stations.add(proj, el, states.BASE, station=60.0)  # inherited: at the line's height there
    z, _g = _heights(proj, el, ds)
    assert z == pytest.approx(ground + 0.5, abs=0.02)
    prof = vertical.of(proj, el, vertical.ground_for(proj, states.BASE))
    assert prof.points == [] and [n.key for n in prof.nodes] == [key] and prof.straight == [False, False]
    # drawn heights kept
    drawn = np.array([[-90, 20, 3.0], [0, 20, 9.0], [90, 20, 5.0]])
    k = grading.edit(proj, grading.add_linear(proj, drawn, ZMode="keep"), states.BASE, ZMode="profile")
    assert grading.params(k)["ProfileBase"] == "keep"
    z, _g = _heights(proj, k, [0.0, 45.0, 90.0, 135.0, 180.0])
    assert z == pytest.approx([3.0, 6.0, 9.0, 7.0, 5.0])
    # a line from before 0.42 is as it was: from its start, flat until a grade point
    old = grading.add_linear(proj, STRAIGHT + (0, 40, 0), ZMode="profile", StartFrom="elevation", StartElevation=4.0)
    assert grading.params(old)["ProfileBase"] == "" and _heights(proj, old, [0.0, 90.0, 180.0])[0] == pytest.approx(
        4.0
    )


def test_a_station_with_a_height_pins_the_line_and_its_neighbours_stretches_run_straight(proj):  # noqa: F811
    """An inherited station is at the line's height there; one with a height of its own pins it; the stretches
    beside a pinned station are straight grades, the others stay as they were. One height rule a station:
    a custom elevation, a slope from the one before, or on the ground (plus an offset)."""
    ds = np.linspace(0.0, 180.0, 37)
    ground = _on_the_ground(proj, ds)
    g_at = lambda d: float(np.interp(d, ds, ground))  # noqa: E731
    el = grading.edit(proj, grading.add_linear(proj, MIDDLE, ZMode="project"), states.BASE, ZMode="profile")
    el, a = stations.add(proj, el, states.BASE, station=40.0)
    el, b = stations.add(proj, el, states.BASE, station=80.0, grade_by="elevation", elevation=g_at(80.0) + 2.0)
    el, c = stations.add(proj, el, states.BASE, station=120.0)
    el, d = stations.add(proj, el, states.BASE, station=160.0)
    z, _g = _heights(proj, el, ds)
    on = lambda lo, hi: (ds >= lo) & (ds <= hi)  # noqa: E731
    assert z[on(0, 40)] == pytest.approx(ground[on(0, 40)], abs=0.02)  # as it was
    assert z[on(120, 180)] == pytest.approx(ground[on(120, 180)], abs=0.02)
    line = lambda d0, z0, d1, z1: z0 + (ds - d0) / (d1 - d0) * (z1 - z0)  # noqa: E731
    assert z[on(40, 80)] == pytest.approx(line(40, g_at(40), 80, g_at(80) + 2)[on(40, 80)], abs=0.02)
    assert z[on(80, 120)] == pytest.approx(line(80, g_at(80) + 2, 120, g_at(120))[on(80, 120)], abs=0.02)
    prof = vertical.of(proj, el, vertical.ground_for(proj, states.BASE))
    assert prof.straight == [False, True, True, False, False] and [p.key for p in prof.points] == [b]
    # a slope from the one before: the station after b, +5% over 40 ft
    el = stations.edit(proj, el, states.BASE, c, grade_by="slope", slope=5.0)
    z, _g = _heights(proj, el, [120.0, 100.0, 160.0])
    assert z[0] == pytest.approx(g_at(80) + 2 + 2.0, abs=0.02) and z[1] == pytest.approx(g_at(80) + 2 + 1.0, abs=0.02)
    assert z[2] == pytest.approx(g_at(160), abs=0.02)  # (the station after it is inherited: on the line as it was)
    # on the ground, plus an offset
    el = stations.edit(proj, el, states.BASE, d, grade_by="ground", ground_offset=0.75)
    z, _g = _heights(proj, el, [160.0])
    assert z[0] == pytest.approx(float(z_at(proj, [[70.0, 0.0]])[0]) + 0.75, abs=0.02)  # (the terrain itself there)
    # a custom elevation takes a slope's place (one rule a station)
    el = stations.edit(proj, el, states.BASE, c, grade_by="elevation", elevation=1.25)
    assert _heights(proj, el, [120.0])[0][0] == pytest.approx(1.25)
    # a vertical curve where the line is straight either side; the graded ground follows
    el = stations.edit(proj, el, states.BASE, b, curve_by="length", curve=20.0)
    prof = vertical.of(proj, el, vertical.ground_for(proj, states.BASE))
    pb = next(p for p in prof.points if p.key == b)
    assert pb.length == 20.0 and prof.z([80.0])[0] != pytest.approx(g_at(80) + 2.0, abs=1e-3)
    refresh(proj)
    assert z_at(proj, [[-90 + 120.0, 0.0]])[0] == pytest.approx(1.25, abs=0.05)


def test_stretches_steeper_than_the_limit_are_found(proj):  # noqa: F811
    """A slope limit on the Alignment (5%, 8.33% for an accessible path): the stretches steeper than it, to flag."""
    el = grading.edit(proj, grading.add_linear(proj, np.array([[-90, 0, 0.0], [90, 0, 0.0]]), ZMode="keep"),
                      states.BASE, ZMode="profile")  # fmt: skip
    el, a = stations.add(proj, el, states.BASE, station=60.0, grade_by="elevation", elevation=6.0)  # +10%
    el, b = stations.add(proj, el, states.BASE, station=160.0, grade_by="elevation", elevation=8.0)  # +2%
    prof = vertical.of(proj, el, None)
    assert vertical.steep(prof, 0.0) == [] and vertical.steep(prof, 50.0) == []
    [(d0, d1, g)] = [s for s in vertical.steep(prof, 8.33) if s[2] > 0]
    assert d0 == pytest.approx(0.0, abs=2.1) and d1 == pytest.approx(60.0, abs=2.1) and g == pytest.approx(10.0)
    down = [s for s in vertical.steep(prof, 8.33) if s[2] < 0]  # 8 ft down to 0 over the last 20 ft
    assert down and down[0][2] == pytest.approx(-40.0)


def test_a_height_typed_sets_the_stations_rule_and_each_stretch_has_one_slope(proj):  # noqa: F811
    """Fen 261209: an elevation typed makes it a custom elevation; a slope before, this station by that slope; a
    slope after sets the NEXT station (each stretch has one slope, shown after its first station and before its
    second); a set elevation takes a slope's place; what can't be honoured is refused in plain words. A fillet
    for "This station only" is its vertex's own. On a line not in Profile the height rows are locked."""
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project, s.sid = proj, states.BASE
    oz = proj.origin[2]
    el = grading.edit(proj, grading.add_linear(proj, MIDDLE, ZMode="keep"), states.BASE, ZMode="profile")
    g = el.GlobalId
    el, a = stations.add(proj, el, states.BASE, station=40.0)
    el, b = stations.add(proj, el, states.BASE, kind="vertex", vertex=2)  # at the middle vertex (station 90)
    el, c = stations.add(proj, el, states.BASE, station=140.0, name="Gate")
    vals = lambda k: {f.key: x for f, x in s.alignments.station_options(g, k).fields}  # noqa: E731
    assert vals(a)["grade_by"] == "" and vals(a)["elevation"] == pytest.approx(oz)  # (the drawn heights are 0)
    s.alignments.set_station_value(g, a, "elevation", oz + 4.0)
    assert vals(a)["grade_by"] == "elevation" and vals(a)["slope"] == pytest.approx(10.0)  # 4 ft over 40
    assert vals(a)["slope_after"] == pytest.approx(-8.0)  # back to the line's own height at b, 50 ft on
    s.alignments.set_station_value(g, a, "slope_after", 2.0)  # the next station, b, by that slope
    assert vals(b)["grade_by"] == "slope" and vals(b)["slope"] == pytest.approx(2.0)
    assert vals(b)["elevation"] == pytest.approx(oz + 5.0) and vals(a)["slope_after"] == pytest.approx(2.0)
    s.alignments.set_station_value(g, b, "elevation", oz + 6.0)  # a set elevation takes the slope's place
    assert vals(b)["grade_by"] == "elevation" and vals(b)["slope"] == pytest.approx(4.0)
    with pytest.raises(ValueError, match="has a height of its own"):
        s.alignments.set_station_value(g, a, "slope_after", 1.0)
    with pytest.raises(ValueError, match="no station after this one"):
        s.alignments.set_station_value(g, c, "slope_after", 1.0)
    s.alignments.set_station_value(g, c, "slope", -5.0)
    assert vals(c)["grade_by"] == "slope" and vals(c)["elevation"] == pytest.approx(oz + 6.0 - 2.5)
    s.alignments.set_station_value(g, c, "grade_by", "ground")
    s.alignments.set_station_value(g, c, "ground_offset", 0.5)
    here = float(z_at(proj, [[50.0, 0.0]])[0])
    assert vals(c)["elevation"] == pytest.approx(here + 0.5 + oz, abs=0.02)
    # the list: its elevation and slope, after its name in parentheses when it has one
    names = {i.id: i.name for i in s.alignments.station_items(g)}
    assert (
        names[a] == f"El {oz + 4.0:.2f} · Elevation set"
        and names[c].startswith("Gate (El ")
        and "On the ground" in names[c]
    )
    # the fillet: this station only (its vertex's own), from here on, back to inherited
    assert [ch[0] for ch in dict((f.key, f) for f, _x in s.alignments.station_options(g, b).fields)["st_fillet_by"].choices] == [
        "", "from", "only"]  # fmt: skip
    s.alignments.set_station_value(g, b, "st_fillet_by", "only")
    s.alignments.set_station_value(g, b, "st_fillet", 7.0)
    el = proj.model.by_guid(g)
    assert stations.vertex_fillet(el, 2) == 7.0 and "fillet" not in stations.records(el)[b]
    assert vals(b)["st_fillet_by"] == "only" and vals(b)["st_fillet"] == 7.0
    s.alignments.set_station_value(g, b, "st_fillet_by", "from")
    el = proj.model.by_guid(g)
    assert stations.vertex_fillet(el, 2) is None and stations.records(el)[b]["fillet"] == 7.0
    s.alignments.set_station_value(g, b, "st_fillet_by", "")
    assert "fillet" not in stations.records(proj.model.by_guid(g))[b]
    with pytest.raises(ValueError, match="Only a station at a vertex"):
        s.alignments.set_station_value(g, a, "st_fillet_by", "only")
    # a vertical curve: none by default; by length; back to none
    s.alignments.set_station_value(g, b, "curve_by", "length")
    s.alignments.set_station_value(g, b, "curve_length", 12.0)
    assert vals(b)["curve_by"] == "length" and vals(b)["curve_length"] == 12.0
    s.alignments.set_station_value(g, b, "curve_by", "")
    assert vals(b)["curve_by"] == "" and stations.records(proj.model.by_guid(g))[b]["curve"] == 0.0
    # the slope limit: flagged, nothing changed
    grading.edit(proj, proj.model.by_guid(g), states.BASE, SlopeLimit=8.33)
    items = {i.id: i for i in s.alignments.station_items(g)}
    assert "steeper than the limit of 8.33%" in items[a].error and not items[b].error
    assert any("⚠" in t and "+10.0%" in t for t in s.alignments.station_options(g, a).lines)
    # back to Project to terrain: the settings kept, the rows locked
    grading.edit(proj, proj.model.by_guid(g), states.BASE, ZMode="project")
    with pytest.raises(ValueError, match="Set Heights to Profile"):
        s.alignments.set_station_value(g, a, "elevation", 1.0)
    assert stations.records(proj.model.by_guid(g))[a]["grade_by"] == "elevation"
    s.alignments.set_station_value(g, a, "name", "Top")  # (what is not a height can still be changed)


def test_every_station_at_once_as_a_table(proj):  # noqa: F811
    """0.43 (Fen 261209: "a 'spreadsheet' style editor where you have each station, its elevation, slope before,
    slope after cross section, fillet etc"): a row a station along the line, a column a field, each cell the same
    as the panel's row (grey where worked out, locked where it can't be set)."""
    from ridge_core.hostsession import HostSession

    el, k1, k2 = _profiled(proj)
    cols, rows, notes = panel.station_table(proj, el, states.BASE)
    keys = [c.key for c in cols]
    assert keys[:2] == ["name", "kind"] and {"elevation", "slope", "slope_after", "section", "st_fillet"} <= set(keys)
    assert [r[0] for r in rows] == [k1, k2]  # (along the line)
    c1, c2 = rows[0][2], rows[1][2]
    assert c1["elevation"].grey and c1["elevation"].value == pytest.approx(7.0 + proj.origin[2])
    assert c1["slope_after"].locked and c2["slope"].locked
    assert c1["grade_by"].value == "slope" and not notes
    # typed in the table: the same as typed in the panel
    s = HostSession.__new__(HostSession)
    s.project, s.sid = proj, states.BASE
    s.ifc_dirty = False
    new = s.alignments.set_station_value(el.GlobalId, k1, "elevation", 9.0 + proj.origin[2])
    el = proj.model.by_guid(new)
    _c, rows, _n = panel.station_table(proj, el, states.BASE)
    cell = rows[0][2]["elevation"]
    assert cell.value == pytest.approx(9.0 + proj.origin[2]) and not cell.grey
    # on a line not in Profile, said once
    plain = grading.add_linear(proj, STRAIGHT + (0, 50, 0))
    plain, _k = stations.add(proj, plain, states.BASE, station=10.0)
    _c, prow, pnotes = panel.station_table(proj, plain, states.BASE)
    assert prow[0][2]["elevation"].locked and pnotes == [panel.PROFILE_NOTE]


def test_stations_at_new_vertices_only_and_a_warning_before_setting_them_all_again(proj):  # noqa: F811
    """Fen 261210: "next to 'grade points at every vertex' there could be another button 'add grade points to new
    vertices'. And if there are already stations on a vertex, clicking 'grade points at every vertex' would throw a
    warning." Renamed Stations at every vertex / Add stations to new vertices."""
    p = proj
    el = grading.add_linear(p, BENT, ZMode="keep")
    assert vertical.vertex_stations_warning(p, el) == ""  # none yet: nothing to lose
    el, _said = vertical.grade_at_vertices(p, el, states.BASE)
    assert "4 stations at its vertices" in vertical.vertex_stations_warning(p, el)
    first = stations.layout(p, el).stations[1]
    el = stations.edit(p, el, states.BASE, first.key, grade_by="slope", slope=10.0)  # typed by hand
    shown = grading.display_points(p, [el], states.BASE)[el.GlobalId]
    pts = grading.params(el)["points"].copy()
    mid = (pts[1] + pts[2]) / 2.0 + np.array([0.0, 3.0, 0.0])
    el = grading.edit(p, el, states.BASE, coords=np.vstack([pts[:2], [mid], pts[2:]]))  # a vertex added
    el, said = vertical.grade_at_vertices(p, el, states.BASE, only_new=True)
    assert said.startswith("1 station added at the new vertices")
    lay = stations.layout(p, el)
    assert [s.vertex_no for s in lay.stations] == [1, 2, 3, 4, 5]
    assert stations.records(el)[first.key]["slope"] == pytest.approx(10.0)  # the typed slope kept
    assert grading.display_points(p, [el], states.BASE)[el.GlobalId][[0, 1], 2] == pytest.approx(shown[[0, 1], 2])
    el, said = vertical.grade_at_vertices(p, el, states.BASE, only_new=True)
    assert said == "Every vertex already has a station"
