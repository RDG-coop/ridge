"""0.105.30 (Fen 261223, testing 0.105.29): the site's latitude and longitude, and a Save said in the diagnostics."""

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import log, merge


def test_a_project_without_a_latitude_is_given_one_where_it_can_be_worked_out(flat):  # noqa: F811
    """ "the project was made fresh in QGIS, why wasnt it assigned then?": worked out from the project's own
    coordinate system wherever pyproj is (where a project is made, and in QGIS), written once, never over one that
    is there."""
    p = flat
    p.site.RefLatitude = p.site.RefLongitude = None
    at = p.work_out_latlon()
    assert at is not None and -90 <= at[0] <= 90 and -180 <= at[1] <= 180
    assert p.keep_latlon() is True and p.site_latlon() == pytest.approx(at, abs=1e-6)
    assert p.keep_latlon() is False  # (it has one: left)
    p.set_site_latlon(10.0, 20.0)
    assert p.keep_latlon() is False and p.site_latlon() == pytest.approx((10.0, 20.0), abs=1e-6)


def test_a_save_is_said_in_the_diagnostics(flat, tmp_path):  # noqa: F811
    """A latitude that never reached the file, and neither app's log could say whether its Save had run: every Save
    leaves a line with the file, how it was written, and whether it has its latitude."""
    p = flat
    path = tmp_path / "said.ifc"
    p.site.RefLatitude = p.site.RefLongitude = None
    merge.save(p, path)
    said = [m for m in log.recent() if "Saved said.ifc" in m]
    assert said and "written" in said[-1] and "not in the file yet" in said[-1]
    p.set_site_latlon(42.5, -72.5)
    merge.save(p, path)
    said = [m for m in log.recent() if "Saved said.ifc" in m]
    assert "42.500000, -72.500000" in said[-1]


def test_a_solar_clearing_that_cant_be_worked_out_says_why(flat):  # noqa: F811
    """ "I just added a clearing and hit refresh a few times, and it keeps saying 'not worked out yet'. Refresh the
    first time should trigger the work out": it had, each time; why it could not (no latitude in the file) was only
    in the log. Said in the clearing's own lines and in what Refresh says, and gone once it is worked out."""
    import shapely
    from test_grading import _session

    from ridge_core import solarclearing

    p = flat
    s = _session(p)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 20, 30), "Roof")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    el = p.model.by_guid(guid)
    p.site.RefLatitude = p.site.RefLongitude = None
    assert solarclearing.lines(p, el) == ["Not worked out yet: Refresh works out the trees to cut"]
    s.clearings.set_all_on(False)  # (the Clearing section switched off: Refresh leaves it, and its line says so)
    assert s.clearings.work_out_stale() == 0 and "switched off in this iteration" in solarclearing.lines(p, el)[0]
    s.clearings.set_all_on(True)
    assert s.clearings.work_out_stale() == 0
    [line] = solarclearing.lines(p, el)
    assert line.startswith("Couldn't be worked out at the last Refresh: The site's latitude isn't known yet")
    assert s.clearings.could_not and s.clearings.could_not[0].startswith("Roof: The site's latitude")
    said = s.refresh_sentence({}, {"clearings_not": s.clearings.could_not}, 1.0, False)
    assert "clearing not worked out (Roof: The site's latitude" in said and "Nothing changed" not in said
    p.set_site_latlon(42.4, -72.6)
    assert s.clearings.work_out_stale() == 1 and not s.clearings.could_not
    assert not any("Couldn't" in x for x in solarclearing.lines(p, el))
    # (the limit in the point clouds, ticked, with no cloud in the project: said, not left to be wondered at)
    assert "No limit in the point clouds: no point cloud is switched on in this project" in solarclearing.lines(p, el)
    s.drop_caches()
    assert not solarclearing._CANT


def test_a_building_is_not_there_before_the_phase_that_builds_it(flat):  # noqa: F811
    """ "For buildings, there needs to be a phase created pulldown. Right now a building created in proposed phase,
    shows up in existing too": Built in, beside Demolished in. One made here is built in the phase shown; before it
    the building does not stand (what both apps draw, the sun's shade, the wind and the rest ask `standing`)."""
    from test_grading import _session

    from ridge_core import fromscan, panel, phases, structures

    p = flat
    s = _session(p)
    first, last = (ph["id"] for ph in (phases.phases(p)[0], phases.phases(p)[-1]))
    assert first != last
    old = structures.new_building(p, "Barn")  # (as a scan's: no phase said: from the start)
    assert fromscan.built_in(p, old) == "" and fromscan.standing(p, old, first)
    s.sid = next(st["id"] for st in s.state_list() if phases.phase_of_state(p, st["id"]) == last)
    new = p.model.by_guid(s.structures.new_building("Studio"))
    assert fromscan.built_in(p, new) == last
    assert not fromscan.standing(p, new, first) and fromscan.standing(p, new, last)
    assert [b.Name for b, _parts in s.structures.buildings_to_draw()] == ["Barn", "Studio"]
    v = s.structures.building_options(new.GlobalId)
    assert [f.key for f, _v in v.fields] == ["BuildingBuilt", "BuildingDemolished"] and v.fields[0][1] == last
    assert v.fields[0][0].choices[0][0] == panel.EXISTING_BUILDING
    row = next(it for it in s.structures.building_items() if it.id == new.GlobalId)
    assert row.info == phases.phases(p)[-1]["name"]
    with pytest.raises(ValueError, match="after the one it is built in"):
        s.structures.set_building_option(new.GlobalId, "BuildingDemolished", first)
    s.structures.set_building_option(new.GlobalId, "BuildingBuilt", panel.EXISTING_BUILDING)
    assert fromscan.built_in(p, new) == "" and fromscan.standing(p, new, first)
    # (0.105.55, Fen 261224: "Demolished in phase X means that it should be gone in phase X")
    s.structures.set_building_option(new.GlobalId, "BuildingDemolished", last)
    with pytest.raises(ValueError, match="demolished by that phase"):
        s.structures.set_building_option(new.GlobalId, "BuildingBuilt", last)
    assert fromscan.standing(p, new, first) and not fromscan.standing(p, new, last)  # (gone from the last)
    assert [b.Name for b, _parts in s.structures.buildings_to_draw()] == ["Barn"]


def test_a_building_of_added_objects_has_an_outline_and_says_what_it_holds(flat):  # noqa: F811
    """ "The new building I added ... arent showing in QGIS": a concept volume (a mesh added to a building made
    here) has no wall, and the outline both apps and QGIS's layer use is taken from walls: none. Its outline is what
    its parts cover; and its line no longer reads "0 walls, 0 roof faces, 0 windows, 0 doors"."""
    import shapely

    from ridge_core import fromscan, structures

    p = flat
    b = structures.new_building(p, "Concept")
    assert fromscan.footprint(p, b) is None
    assert fromscan.building_lines(p, b)[0].startswith("Nothing in it yet")
    box = [(0, 0, 0), (30, 0, 0), (30, 20, 0), (0, 20, 0), (0, 0, 12), (30, 0, 12), (30, 20, 12), (0, 20, 12)]
    part = {"guid": "x", "name": "Cube", "kind": "other", "verts": box, "faces": [[0, 1, 2, 3]]}
    real = fromscan.shapes
    fromscan.shapes = lambda project, bb, sid=None: [part] if bb == b else real(project, bb, sid)
    try:
        fp = fromscan.footprint(p, b)
        assert fp.equals(shapely.box(0, 0, 30, 20))
        [line] = fromscan.building_lines(p, b)[:1]
        assert line.startswith("1 object added to it (a volume") and "600 sq" in line and "0 walls" not in line
    finally:
        fromscan.shapes = real


def test_a_clearing_taken_from_faces_follows_its_building(flat):  # noqa: F811
    """ "when I move a building that a clearing was added to its face, the clearing doesnt move with the building.
    Can this be parametric ... Stays stuck to those faces, even if they move or are changed in shape?" It keeps its
    faces' corners and the building's points; at Refresh each corner goes where its point is now. Moved, turned and
    reshaped point by point it follows exactly and is worked out again; with other points than when it was taken
    (faces added) it moves as far as the building's middle and says to take the faces again."""
    import numpy as np
    import shapely
    from test_grading import _session

    from ridge_core import clearing, fromscan, structures

    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    b = structures.new_building(p, "Shed")
    foot = [(0, 0), (30, 0), (30, 20), (0, 20)]
    box = np.array([(x, y, 0) for x, y in foot] + [(x, y, 12 if y == 0 else 14) for x, y in foot], float)
    state = {"verts": box}
    real = fromscan.shapes
    fromscan.shapes = lambda project, bb, sid=None: (
        [{"guid": "x", "name": "Shed", "kind": "other", "verts": state["verts"], "faces": [[4, 5, 6, 7]]}]
        if bb == b else real(project, bb, sid))  # fmt: skip
    try:
        guid = s.clearings.add_clearing(shapely.box(0, 0, 5, 5), "Roof")
        s.kept_set_option("clearing", guid, "Kind", "solar")
        s.clearings.use_faces(guid, [box[[4, 5, 6, 7]].tolist()], b.GlobalId)
        el = p.model.by_guid(guid)
        assert clearing.outline(el).symmetric_difference(shapely.box(0, 0, 30, 20)).area < 1e-6
        assert s.clearings.clearing_options(guid).lines[0].startswith("Follows its building")
        s.clearings.work_out_stale()
        assert not clearing.stale(el) and s.clearings.follow_buildings() == 0  # (where it was: nothing)
        # moved and turned a quarter: every corner with its point
        turned = np.column_stack([-box[:, 1] + 200.0, box[:, 0] + 50.0, box[:, 2] + 3.0])
        state["verts"] = turned
        assert s.clearings.follow_buildings() == 1
        el = p.model.by_guid(guid)
        assert clearing.outline(el).symmetric_difference(shapely.box(180, 50, 200, 80)).area < 1e-3
        assert clearing.stale(el)
        a, bb, c = clearing.plane_of(el)
        assert a * 190.0 + bb * 65.0 + c == pytest.approx(16.0, abs=0.05)  # (the roof's middle, 3 higher)
        assert s.clearings.follow_buildings() == 0  # (followed: once)
        # reshaped: one corner of the roof pulled out
        pulled = turned.copy()
        pulled[6] += (-10.0, 0.0, 0.0)
        state["verts"] = pulled
        assert s.clearings.follow_buildings() == 1
        assert clearing.outline(p.model.by_guid(guid)).bounds[0] == pytest.approx(170.0, abs=1e-3)
        # other points than when it was taken: by its middle, and said
        more = np.vstack([pulled + (40.0, 0.0, 0.0), pulled[:2] + (40.0, 0.0, 1.0)])
        state["verts"] = more
        was = clearing.outline(p.model.by_guid(guid)).centroid
        assert s.clearings.follow_buildings() == 1
        now = clearing.outline(p.model.by_guid(guid)).centroid
        assert now.x - was.x == pytest.approx(40.0, abs=0.01) and now.y == pytest.approx(was.y, abs=0.01)
        assert "Use selected faces again" in s.clearings.clearing_options(guid).lines[0]
        assert s.clearings.follow_buildings() == 0  # (and not moved again by the same)
        assert "Use selected faces again" in s.clearings.clearing_options(guid).lines[0]
    finally:
        fromscan.shapes = real
