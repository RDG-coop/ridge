"""Stations along an Alignment (0.10.0; Fen 261122, docs/briefs: design-stations)."""

import numpy as np
import pytest
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import grading, states, stations
from ridge_core.refresh import refresh

L_SHAPE = np.array([[0, 0, 0.0], [100, 0, 0.0], [100, 80, 0.0]])


def _linear(p, pts=L_SHAPE, **settings):
    return grading.add_linear(p, pts, ZMode="project", **settings)


def test_a_station_number_stays_at_its_number_and_past_the_end_is_flagged(proj):  # noqa: F811
    el = _linear(proj)
    el, key = stations.add(proj, el, states.BASE, station=125.0)
    lay = stations.layout(proj, el)
    s = next(s for s in lay.stations if s.key == key)
    assert s.station == pytest.approx(125.0) and np.allclose(s.xy, (100, 25))
    assert stations.describe(proj, s).startswith("125.00 ft")
    stations.set_start(proj, el, states.BASE, 100.0)  # the line starts at station 100
    s = next(s for s in stations.layout(proj, el).stations if s.key == key)
    assert np.allclose(s.xy, (25, 0))
    stations.edit(proj, el, states.BASE, key, station=500.0)
    s = next(s for s in stations.layout(proj, el).stations if s.key == key)
    assert s.problem and s.distance is None  # flagged, never dropped


def test_a_vertex_station_follows_its_vertex_through_edits(proj):  # noqa: F811
    el = _linear(proj)
    el, key = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=2, offset=5.0)

    def where():
        return next(s for s in stations.layout(proj, el).stations if s.key == key)

    assert np.allclose(where().xy, (100, 5))  # vertex 2 at 100 ft, plus 5 ft
    # a point added before it: the station stays on the same vertex (now the third)
    el = grading.edit(proj, el, states.BASE, coords=np.array([[0, 0, 0], [50, -20, 0], [100, 0, 0], [100, 80, 0.0]]))
    assert where().vertex_no == 3 and np.allclose(where().xy, (100, 5))
    # the vertex moved: the station goes with it
    el = grading.edit(proj, el, states.BASE, coords=np.array([[0, 0, 0], [50, -20, 0], [120, 0, 0], [100, 80, 0.0]]))
    assert np.allclose(where().xy[0], 120 - 5 * 20 / np.hypot(20, 80), atol=1e-6)
    # the vertex deleted: the station stays, flagged
    el = grading.edit(proj, el, states.BASE, coords=np.array([[0, 0, 0], [50, -20, 0], [100, 80, 0.0]]))
    assert where().problem and where().xy is None


def test_a_vertex_station_at_a_filleted_corner_is_in_the_middle_of_the_arc(proj):  # noqa: F811
    el = _linear(proj, Fillet=20.0)
    el, key = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=2)
    s = next(s for s in stations.layout(proj, el).stations if s.key == key)
    # the arc's middle is on the corner's bisector, 20 * (sqrt 2 - 1) from the corner
    assert np.allclose(
        s.xy, (100 - 20 * (1 - 1 / np.sqrt(2)), 20 * (1 - 1 / np.sqrt(2))), atol=0.1
    )  # (drawn with 10° chords)
    assert s.distance == pytest.approx(80 + 20 * np.pi / 4, abs=0.05)  # the straight, then half the arc


def test_ticks_every_25_ft_labelled_every_100(proj):  # noqa: F811
    lay = stations.layout(proj, _linear(proj))
    ticks = lay.ticks(*stations.spacing(proj))
    assert [t[0] for t in ticks] == [0, 25, 50, 75, 100, 125, 150, 175]
    assert [t[0] for t in ticks if t[3]] == [0, 100]


def test_an_iteration_copies_the_linear_with_its_stations_and_base_keeps_its_own(proj):  # noqa: F811
    el = _linear(proj)
    el, key = stations.add(proj, el, states.BASE, station=50.0)
    it = states.create_state(proj, "Option B")
    copy, key2 = stations.add(proj, el, it, station=150.0)
    assert copy != el
    assert {s.key for s in stations.layout(proj, copy).stations} == {key, key2}
    assert {s.key for s in stations.layout(proj, el).stations} == {key}


def test_refresh_writes_each_linear_as_an_ifc_alignment_with_its_stations(proj):  # noqa: F811
    import ifcopenshell.api.alignment as A
    import ifcopenshell.validate

    el = _linear(proj, Fillet=20.0)
    el, _key = stations.add(proj, el, states.BASE, station=125.0)
    refresh(proj)
    als = proj.model.by_type("IfcAlignment")
    assert len(als) == 1
    curve = A.get_curve(als[0])
    assert sum(float(s.SegmentLength.wrappedValue) for s in curve.Segments) == pytest.approx(
        stations.layout(proj, el).length, abs=0.1
    )
    refs = [r for r in proj.model.by_type("IfcReferent") if r.Name == "S1 125.00 ft"]
    assert len(refs) == 1
    n = len(list(proj.model))
    refresh(proj)  # unchanged: nothing rewritten (two people's Refresh must merge)
    assert len(list(proj.model)) == n
    stations.add(proj, el, states.BASE, station=10.0)
    refresh(proj)
    assert len(proj.model.by_type("IfcAlignment")) == 1
    h = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(proj.model, h)
    assert not [s for s in h.statements if "Alignment" in str(s) or "Referent" in str(s)]


def test_a_click_near_a_vertex_ties_the_station_to_it(proj):  # noqa: F811
    el = _linear(proj)
    assert stations.at_point(proj, el, (99.5, 0.4), snap=2.0) == {"kind": "vertex", "vertex": 2}
    assert stations.at_point(proj, el, (40.0, 3.0), snap=2.0) == {"kind": "number", "station": 40.0}


def test_stations_have_short_ids_short_names_and_one_item_a_line_labels(proj):  # noqa: F811
    """Fen (261122): an id (S1, S2 …, kept when others go), a name of up to 12 characters, a
    summary, and labels with one item a line, placed off the line."""
    el = _linear(proj)
    el, a = stations.add(proj, el, states.BASE, station=40.0, name="The north gate of the farm")
    el, b = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=2, offset=5.0)
    stations.remove(proj, el, states.BASE, a)
    el, c = stations.add(proj, el, states.BASE, station=10.0)
    lay = stations.layout(proj, el)
    by = {s.key: s for s in lay.stations}
    assert by[b].ident == "S2" and by[c].ident == "S1"  # S1 free again; S2 kept its id
    assert stations.summary(proj, by[b]) == "Vertex 2 + 5.00 ft"
    assert stations.label(proj, by[b]) == "S2\n105.00 ft\nVertex 2 + 5.00 ft"
    el, d = stations.add(proj, el, states.BASE, station=60.0, name="The north gate of the farm")
    assert next(s for s in stations.layout(proj, el).stations if s.key == d).name == "The north ga"
    places = stations.label_places(proj, lay, lay.ticks(25, 100), lay.half)
    st = next(q for q in places if q["kind"] == "station" and q["text"].startswith("S2"))
    assert st["anchor"] == "above" and st["xy"][1] > by[b].xy[1]  # just above the station
    tick = next(q for q in places if q["kind"] == "tick" and q["text"] == "0.00 ft")
    assert tick["angle"] == pytest.approx(90.0) and tick["xy"][1] > lay.half  # along the tick, past its end


def test_a_station_whose_vertex_was_deleted_keeps_it_when_its_name_changes(proj):  # noqa: F811
    el = _linear(proj)
    el, key = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=2)
    el = grading.edit(proj, el, states.BASE, coords=L_SHAPE[[0, 2]])
    stations.edit(proj, el, states.BASE, key, kind="vertex", vertex="", name="Old bend")
    [s] = stations.layout(proj, el).stations
    assert s.name == "Old bend" and s.problem  # still flagged, not moved to another vertex


def test_only_the_pertinent_options_are_shown():
    """Fen (261122): an option that doesn't apply goes away (Target elevation with Daylight sides)."""
    from ridge_core import panel

    f = {x.key: x for x in panel.FIELDS["Linear"]}
    assert not panel.depends_met(f["TargetElevation"], {"Sides": "daylight"})
    assert panel.depends_met(f["TargetElevation"], {"Sides": "elevation"})
    assert panel.depends_met(f["Offset"], {"ZMode": "project"}) and not panel.depends_met(
        f["Offset"], {"ZMode": "keep"}
    )
    assert not panel.depends_met(f["Corners"], {"Mesh": "grid"})
    shown = [x.key for x in panel.FIELDS["Linear"] if not x.group]
    assert shown == [
        # (0.45: a retaining wall's own; 0.54: no "Use" pulldown, and the options view shows a wall these alone and
        # an Alignment none of them: test_wallop.test_use_is_gone_from_walls_and_alignments. 0.55: how its top
        # runs first, each end's four under its heading)
        "WallTop",
        "WallType",  # (0.57.0: To neighboring operations or Freestanding; a Freestanding wall's own after the cap)
        "WallThickness",
        "WallCap",
        "WallBatter",  # (0.59.0: the face's batter; below ground: its embedment, level bottom and footing)
        "WallEmbedment",
        "WallBottom",
        "WallBottomStep",
        "WallFootingDepth",
        "WallToe",
        "WallHeel",
        "WallRetains",
        "WallFreeTop",
        "WallHeight",
        "WallTopStartZ",
        "WallTopEndZ",
        "WallGrades",  # (0.56.4: Fixed, or Relative to the grades above and below)
        "WallTopOffset",
        "WallFootOffset",
        "WallSlopeUpper",
        "WallSlopeLower",
        "WallBehindSection",  # (0.59.0: the basic bench, or a cross-section)
        "WallBenchBehind",
        "WallBenchBehindSlope",
        "WallDaylightBehind",
        "WallFrontSection",
        "WallBenchFront",
        "WallBenchFrontSlope",
        "WallDaylightFront",
        "WallStepHeight",
        "WallDaylight",  # (0.56: where no base, a slope; a distance until then)
        "WallStart",
        "WallStartMeet",
        "WallStartSlopeBehind",
        "WallStartSlopeFront",
        "WallEnd",
        "WallEndMeet",
        "WallEndSlopeBehind",
        "WallEndSlopeFront",
        "Profile",
        "BaseLine",  # (0.43: the line as the base's centre or an edge)
        "ZMode",
        "SlopeLimit",  # (0.42: with Profile; steeper stretches flagged)
        "StartFrom",
        "StartElevation",
        "Offset",
        "Sides",
        "SideWidth",
        "TargetElevation",
        "TargetLine",
    ]
    # one Advanced section, the rails' settings under a heading in it (Fen 261122)
    assert [g for g, _f in panel.grouped([(x, None) for x in panel.FIELDS["Linear"]])] == ["", "Advanced"]
    assert [x.key for x in panel.FIELDS["Linear"] if x.heading] == [
        "WallEmbedment",  # (0.59.0: Below ground)
        "WallRetains",
        "WallGrades",
        "WallBehindSection",
        "WallFrontSection",
        "WallStart",
        "WallEnd",
        "BaseEdgeFillet",
    ]


def test_every_choice_field_has_its_choices_listed():
    """0.20.1: Blender builds each dropdown from the field's own choices; Dashes had none listed (set
    per layer only), so Blender's list was empty and the plants' and layers' options didn't show."""
    from ridge_core import layerstyles, panel

    dyn = {
        "boundary",
        "vertex",
        "section",
        "Profile",
        "TargetLine",
        "Follows",
        "plant",
        "against",
        "MeshMaterial",
        "ClearingPhase",
        "BuildingDemolished",  # (0.32: the project's phases)
        "BuildingBuilt",  # (0.105.30: the project's phases)
        "start",  # (0.45: a phase's, the earlier phases)
        "op",  # (0.45: a spot's terrain operation)
        "at",  # (0.45: its vertex or station)
        "FromStation",  # (0.46: stairs in an Alignment)
        "ToStation",
        "PoolLayer",  # (0.47: the context layers)
        "WallBehindSection",  # (0.59.0: the basic bench and the project's cross-sections)
        "WallFrontSection",
        "wall_behind_section",
        "wall_front_section",
    } | {f"Plant{k}" for k in range(1, 5)}  # fmt: skip  (0.31: the phases)
    empty = [f.key for g in panel.FIELDS.values() for f in g if f.type == "choice" and not f.choices
             and f.key not in dyn]  # fmt: skip
    assert not empty, empty
    dash = next(f for f in panel.LINE_FIELDS if f.key == "LineDash")
    assert [k for k, _l in dash.choices][:-1] == [k for k, _l, _d in layerstyles.DASHES]


def test_vertex_ids_carried_when_vertices_are_moved_and_one_added_in_the_same_stretch():
    """Fen 261210 (a screenshot: every station "Deleted vertex" after an edit and a save): a vertex added and the
    vertices either side of it moved a little in one edit lost their ids (only points left exactly in place, or
    as many moved as before, kept theirs), so their stations lost their vertex. A point moved a little keeps its
    id, in order along the line."""
    from ridge_core import stations

    old = np.array([[0, 0], [10, 0], [20, 0], [30, 0], [40, 0.0]])
    ids = ["Va", "Vb", "Vc", "Vd", "Ve"]
    new = np.array([[0, 0], [11.5, 1.0], [15, 2], [19, -1.5], [31, 0.5], [40, 0.0]])  # b, c, d moved; one added
    got = stations.carry_ids(old, ids, new)
    assert got[0] == "Va" and got[1] == "Vb" and got[3] == "Vc" and got[4] == "Vd" and got[5] == "Ve"
    assert got[2] not in ids  # (the added one: new)
    # a point dragged far away is a new vertex, not the old one
    far = np.array([[0, 0], [10, 0], [20, 60], [25, 0], [40, 0.0]])
    got = stations.carry_ids(old, ids, np.vstack([far[:3], [[22, 0]], far[3:]]))
    assert got[0] == "Va" and got[1] == "Vb" and got[-1] == "Ve"


def test_a_fillet_too_big_for_a_tight_corner_is_said_and_uses_a_whole_leg_beside_sharp_corners(proj):  # noqa: F811
    """Fen 261210 (Site A, S5: 1, 5 and 10 ft all looked the same): a hairpin's 14.5° corner with 12 ft legs
    can only round 0.76 ft when each corner takes half of each leg; beside corners that aren't rounded it may take
    a whole leg (about 1.5 ft), and the station's rows say the radius was cut down."""
    import math

    from ridge_core import armature, panel

    ang = math.radians(14.5)
    b = np.array([0.0, 0.0])
    a = b + 12.0 * np.array([1.0, 0.0])
    c = b + 12.0 * np.array([math.cos(ang), math.sin(ang)])
    pts = np.array([a + (12.0, 0.0), a, b, c, c + 12.0 * np.array([math.cos(ang), math.sin(ang)])])
    both = armature.used_radii(pts, 0.0, False, [None, 0.0, 10.0, 5.0, None])
    assert both[2][0] == 10.0 and both[2][1] == pytest.approx(12.0 * 0.5 * math.tan(ang / 2), rel=1e-6)
    alone = armature.used_radii(pts, 0.0, False, [None, 0.0, 10.0, 0.0, None])
    assert alone[2][1] == pytest.approx(12.0 * math.tan(ang / 2), rel=1e-6)  # (a whole leg: twice as much)
    el = grading.add_linear(proj, np.column_stack([pts, np.zeros(len(pts))]))
    stations.ensure_vertex_ids(el)
    el, key = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=3)
    el = stations.set_vertex_fillet(proj, el, states.BASE, 3, 10.0)
    [el] = [e for e in grading.elements(proj, grading.LINEAR, states.BASE) if grading.tag_of(e) == grading.tag_of(el)]
    v = panel.station_options(proj, el, key, states.BASE)
    assert any(line.startswith("⚠ Fillet limited to 1.53 ft here") for line in v.lines), v.lines


def test_removing_every_station_in_an_iteration_makes_one_copy_not_one_each(proj):  # noqa: F811
    """Fen 261210 (QGIS 4.4, "Iteration 2"): all of an Alignment's stations deleted at once left a copy of the
    Alignment for each station (L1 "Pickleball Path 2" many times in Operations). Each removal was given the
    element the iteration had just hidden, and copied it again. The second and later edits go to the
    iteration's own copy."""
    el = _linear(proj)
    keys = []
    for at in (10.0, 50.0, 150.0):
        el, k = stations.add(proj, el, states.BASE, station=at)
        keys.append(k)
    it = states.create_state(proj, "Iteration 2")
    held = {stations.remove(proj, el, it, k).GlobalId for k in keys}  # el: the Base one, each time
    assert len(held) == 1
    shown = [e for e in grading.elements(proj, grading.LINEAR) if states.visible(proj, e, it)]
    assert len(shown) == 1 and not stations.layout(proj, shown[0]).stations
    assert len(grading.elements(proj, grading.LINEAR)) == 2  # Base's, and the iteration's one copy
    assert {s.key for s in stations.layout(proj, el).stations} == set(keys)  # Base untouched


def test_a_vertex_moved_far_while_one_is_added_keeps_its_station(proj):  # noqa: F811
    """Fen 261210 (Iteration 3 of Site A, L1 centred): vertex 3 dragged about 26 ft and a vertex added after
    it, in one edit: its station said "Deleted vertex". Where points were only added between two that stayed, every
    old point there is one of the new ones (the nearest, in order), however far it went: stations stay with their
    vertex. Only where there are fewer points than before was one deleted."""
    old = [(281.42, -13.19), (267.43, 11.67), (245.59, 19.17), (216.49, 14.81), (214.23, 18.88), (225.32, 28.54)]
    ids = ["Va", "Vb", "Vc", "Vd", "Ve", "Vf"]
    new = [(281.42, -13.19), (267.43, 11.67), (251.86, -6.38), (230.13, -9.85), (216.49, 14.81), (214.23, 18.88),
           (225.32, 28.54)]  # fmt: skip
    got = stations.carry_ids(old, ids, new)
    assert got[:3] == ["Va", "Vb", "Vc"] and got[4:] == ["Vd", "Ve", "Vf"]
    assert got[3] not in ids
    # the same far move with the added point before it: the old one takes the nearer of the two
    new2 = [new[0], new[1], (240.0, 25.0), (251.86, -6.38), *new[4:]]
    got2 = stations.carry_ids(old, ids, new2)
    assert got2[3] == "Vc" or got2[2] == "Vc"
    assert got2.count("Vc") == 1
    # one deleted (fewer points): its id goes with it, the others keep theirs
    gone = stations.carry_ids(old, ids, [old[0], old[1], old[3], old[4], old[5]])
    assert gone == ["Va", "Vb", "Vd", "Ve", "Vf"]


def test_station_ids_follow_their_order_along_the_line(proj):  # noqa: F811
    """Fen 261210: with a vertex added, "S5 Vertex 6, S6 Vertex 7 …": the ids no longer matched. Stations are
    numbered S1, S2 … in order along the line, as vertices are; each stays on its own vertex."""
    el = _linear(proj, pts=np.array([[0, 0, 0], [50, 0, 0], [100, 0, 0], [150, 0, 0.0]]))
    for v in (1, 3, 4):
        el, _k = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=v)
    el, _k = stations.add(proj, el, states.BASE, kind=stations.VERTEX, vertex=2)  # added last, second along
    assert [(s.ident, s.vertex_no) for s in stations.layout(proj, el).stations] == [
        ("S1", 1), ("S2", 2), ("S3", 3), ("S4", 4)]  # fmt: skip
    el = grading.edit(proj, el, states.BASE,
                      coords=np.array([[0, 0, 0], [25, 10, 0], [50, 0, 0], [100, 0, 0], [150, 0, 0.0]]))  # fmt: skip
    assert [(s.ident, s.vertex_no) for s in stations.layout(proj, el).stations] == [
        ("S1", 1), ("S2", 3), ("S3", 4), ("S4", 5)]  # fmt: skip


def test_a_change_sent_with_the_base_id_in_a_state_reads_and_writes_the_states_copy(proj):  # noqa: F811
    """0.50 (Fen 261211: in design states "the stations' attachment to the terrain operations was a little shaky").
    The first change in a state copies the Alignment (a new id). A second change still sent with the first id (a
    panel row or a hovered station drawn before the copy) read Base's values and wrote them over the state's: a
    station given its own elevation went back to inherited when its name was typed next, and the list read with
    that id showed Base's stations. Whatever id comes in, the state's element is the one read and written."""
    from test_grading import _session

    p = proj
    s = _session(p)
    el = grading.add_linear(p, L_SHAPE, name="Path", ZMode="profile")
    el, key = stations.add(p, el, states.BASE, station=50.0)
    base = el.GlobalId
    refresh(p)
    s.sid = states.create_state(p, "Option B")
    copy = s.alignments.set_station_value(base, key, "elevation", 12.0)
    assert copy != base  # (the state's own copy)
    assert s.alignments.set_station_value(base, key, "name", "Low point") == copy  # sent with the Base id again
    rec = stations.records(p.model.by_guid(copy))[key]
    assert rec["grade_by"] == "elevation" and rec["elevation"] == pytest.approx(12.0 - p.origin[2], abs=0.05)
    assert rec["name"] == "Low point"
    assert "grade_by" not in stations.records(el)[key] or not stations.records(el)[key]["grade_by"]  # Base as it was
    # read with either id: the state's stations
    for guid in (base, copy):
        assert [it.id for it in s.alignments.station_items(guid)] == [key]
        assert "Low point" in " ".join(
            str(it.name) + str(getattr(it, "detail", "")) for it in s.alignments.station_items(guid)
        )
    # in Base, the same ids read Base
    s.sid = states.BASE
    assert s._operation(base).GlobalId == base


def test_a_hairpin_corner_of_an_ifc_alignment_is_rounded_the_short_way():
    """0.52 (the second review, F7; Fen 261212: "IFC doesn't like deep angle alignments? I definitely want to be
    able to use them"). IFC is fine with them. IfcOpenShell's builder rounds some hairpins the long way round (Site
    A' Pickleball Path, its fourth corner: a left turn of 166 degrees written as a right turn of 194), so the
    arc ends away from the next segment. `mend_arcs` turns such an arc the other way; every segment then ends
    where the next begins, and the alignment's own description of the corner says the same."""
    import math

    import ifcopenshell.api
    import ifcopenshell.api.alignment as A

    pi = [[279.262, -14.47], [254.506, 30.929], [252.082, 35.335], [256.478, 37.716], [266.337, 44.726],
          [255.057, 40.358], [250.667, 37.964], [232.573, 29.965], [227.485, 26.785], [224.862, 31.042],
          [223.292, 33.54]]  # fmt: skip
    radii = [0.0, 0.0, 0.0, 0.01, 0.0, 0.0, 0.0, 0.0, 0.0]
    m = ifcopenshell.api.run("project.create_file", version="IFC4X3")
    ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcProject", name="p")
    ifcopenshell.api.run("unit.assign_unit", m)
    A.create_by_pi_method(m, "Pickleball Path", pi, radii)

    def worst_gap():
        worst = 0.0
        for curve in m.by_type("IfcCompositeCurve", include_subtypes=False):
            segs = curve.Segments
            for i, seg in enumerate(segs[:-1]):
                ex, ey = stations._segment_end(seg)
                nx, ny = segs[i + 1].Placement.Location.Coordinates[:2]
                worst = max(worst, math.hypot(ex - nx, ey - ny))
                assert seg.Transition != "DISCONTINUOUS" or worst > 1e-3
        return worst

    if worst_gap() < 1e-3:
        pytest.skip("this IfcOpenShell rounds the hairpin the right way: nothing to mend")
    assert stations.mend_arcs(m) == 1
    assert worst_gap() < 1e-3
    arcs = [s for s in m.by_type("IfcCurveSegment") if s.ParentCurve.is_a("IfcCircle")]
    assert all(abs(float(s.SegmentLength.wrappedValue)) <= math.pi * float(s.ParentCurve.Radius) + 1e-9 for s in arcs)
    flat = [f for f in m.by_type("IfcAlignmentHorizontalSegment") if f.PredefinedType == "CIRCULARARC"]
    for f in flat:
        assert float(f.SegmentLength) <= math.pi * abs(float(f.StartRadiusOfCurvature)) + 1e-9
    assert stations.mend_arcs(m) == 0  # (nothing left to mend)


def test_vertex_labels_for_an_area_and_an_alignment_without_stations():
    """0.58.0 (Fen 261213): "If station labels is on an an area, or alignment, is selected that doesnt have stations,
    there should be vertex labels with the Vertex number and elevation". An Area's corners each its number and its
    base's height; an Alignment with stations has none (its station labels say it)."""
    import numpy as np
    import shapely
    from conftest import EPSG, ORIGIN
    from ridge_core import grading, states
    from ridge_core.hostsession import HostSession
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Vertices", EPSG, *ORIGIN)

    class S(HostSession):
        pass

    s = S()
    s.project, s.sid = p, states.BASE
    pad = grading.add_area(p, shapely.box(0, 0, 20, 10), 12.0, name="Pad")
    got = s.alignments.vertex_labels(pad.GlobalId)
    assert [q["text"].split()[0] for q in got] == ["V1", "V2", "V3", "V4"]
    assert all(abs(q["z"] - 12.0) < 1e-6 for q in got)
    assert got[0]["text"].endswith(f"{12.0 + p.origin[2]:,.2f}")  # (its true elevation)
    line = grading.add_linear(p, np.array([[0.0, 20.0, 5.0], [30.0, 20.0, 8.0]]), name="Path")
    assert [q["text"].split()[0] for q in s.alignments.vertex_labels(line.GlobalId)] == ["V1", "V2"]
