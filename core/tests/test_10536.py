"""0.105.36: Dimensions and Leaders (Fen 261223: "can you make CAD style dimensions, so that you can click a first
point and second point (at any angle) and it gives you a dimensions line? Ideally if you click a point on a ridge
object, it would stay snapped to that"; "Leaders - CAD style text labels with leader lines"; "allow the text size
to be changed, and the units to be changed (dimensions)"; "change the name of "Labels" to spot elevations")."""

import math

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import annotate, panel


def test_the_views_tab_has_spot_elevations_dimensions_and_leaders():
    assert panel.section("labels").title == "Spot elevations"
    views = panel.TAB_SECTIONS["views"]
    assert views[views.index("labels") :] == ("labels", "dimensions", "leaders")
    assert panel.section("dimensions").rows == ("dimensions",) and panel.section("leaders").rows == ("leaders",)


def test_a_distance_is_written_in_the_units_chosen(flat):  # noqa: F811
    p = flat  # (a project in feet)
    assert not p.length_unit.is_metric
    d = 12.53125  # 12 ft 6 3/8 in
    assert annotate.length_text(p, d, "project", 2) == "12.53'"
    assert annotate.length_text(p, d, "ft", 1) == "12.5'"
    assert annotate.length_text(p, d, "in", 0) == '150"'
    assert annotate.length_text(p, d, "ft_in", 0) == "12'-6\""
    assert annotate.length_text(p, d, "ft_in", 3) == "12'-6 3/8\""
    assert annotate.length_text(p, d, "ft_in", 4) == "12'-6 3/8\""  # (reduced: 6/16 is 3/8)
    assert annotate.length_text(p, 11.999, "ft_in", 1) == "12'-0\""  # (rounds up into the next foot)
    m = d * p.length_unit.metres
    assert annotate.length_text(p, d, "m", 2) == f"{m:.2f} m"
    assert annotate.length_text(p, d, "cm", 0) == f"{m * 100:.0f} cm"
    assert annotate.length_text(p, d, "mm", 0) == f"{m * 1000:.0f} mm"


def test_a_dimension_at_any_angle_its_line_text_and_ends(flat):  # noqa: F811
    from test_grading import _session

    p = flat
    s = _session(p)
    # a 3-4-5 triangle's long side, the line 6 to its left
    guid = s.kept_add("dimensions", "dimension_click", [(10.0, 10.0), (40.0, 50.0), (4.0, 20.0)])
    (row,) = s.kept_items("dimensions")
    assert row.id == guid and row.name == "Dimension 1" and row.info == "50.00'" and not row.error
    (m,) = s.annotations.marks("dimension")
    n = annotate.Note.get(p, guid)
    assert (
        n.params["offset"] == pytest.approx(annotate.offset_from((10, 10), (40, 50), (4, 20)))
        and n.params["offset"] > 0
    )
    main = m.lines[0]
    assert math.dist(*main) == pytest.approx(50.0) and m.value == pytest.approx(50.0)
    # parallel to the measured line, off it by the offset, on the third click's side
    off = n.params["offset"]
    assert main[0] == pytest.approx((10.0 - 0.8 * off, 10.0 + 0.6 * off))
    assert len(m.lines) == 3 and len(m.filled) == 2  # (two extension lines; two arrowheads, filled)
    assert m.angle == pytest.approx(math.atan2(40.0, 30.0)) and m.align == "centre"
    # its text is above the line as it is read
    mid = ((main[0][0] + main[1][0]) / 2, (main[0][1] + main[1][1]) / 2)
    up = (-math.sin(m.angle), math.cos(m.angle))
    assert (m.text_at[0] - mid[0]) * up[0] + (m.text_at[1] - mid[1]) * up[1] == pytest.approx(0.35 * m.size)
    assert m.size == pytest.approx(annotate.default_size(p)) and m.z is not None
    # the options: units, precision, text size, ends, typed text; horizontal and vertical
    v = s.kept_options("dimensions", guid)
    assert [f.label for f, _v in v.fields] == [
        "Measures",
        "Offset",
        "Units",
        "Precision",
        "Text size",
        "Ends",
        "Text",
    ]
    s.kept_set_option("dimensions", guid, "DimUnits", "ft_in")
    s.kept_set_option("dimensions", guid, "DimDecimals", 1)
    assert s.kept_items("dimensions")[0].info == "50'-0\""
    s.kept_set_option("dimensions", guid, "NoteSize", 3.0)
    s.kept_set_option("dimensions", guid, "DimEnds", "tick")
    s.kept_set_option("dimensions", guid, "DimText", "<> clear")
    (m,) = s.annotations.marks("dimension")
    assert m.size == 3.0 and m.text == "50'-0\" clear" and not m.filled and len(m.lines) == 5
    s.kept_set_option("dimensions", guid, "DimText", "")
    s.kept_set_option("dimensions", guid, "DimStyle", "horizontal")
    (m,) = s.annotations.marks("dimension")
    assert m.value == pytest.approx(30.0) and m.angle == pytest.approx(0.0)
    assert m.lines[0][0][1] == pytest.approx(50.0 + off) == m.lines[0][1][1]  # (above the higher point)
    s.kept_set_option("dimensions", guid, "DimStyle", "vertical")
    (m,) = s.annotations.marks("dimension")
    assert m.value == pytest.approx(40.0) and m.angle == pytest.approx(math.pi / 2)
    with pytest.raises(ValueError):
        s.kept_set_option("dimensions", guid, "DimUnits", "furlongs")
    # read right way up whichever way it was clicked
    back = s.kept_add("dimensions", "dimension_click", [(40.0, 50.0), (10.0, 10.0)])
    m = next(x for x in s.annotations.marks("dimension") if x.guid == back)
    assert -math.pi / 2 < m.angle <= math.pi / 2
    # renamed, removed
    assert s.kept_rename("dimensions", guid, "Drive width") and s.kept_items("dimensions")[0].name == "Drive width"
    s.kept_remove("dimensions", guid)
    s.kept_remove("dimensions", back)
    assert s.kept_items("dimensions") == []
    with pytest.raises(ValueError):
        s.kept_add("dimensions", "dimension_click", [(1.0, 1.0)])


def test_a_point_clicked_on_the_design_stays_on_it(flat):  # noqa: F811
    """ "if you click a point on a ridge object, it would stay snapped to that": a vertex of an Area, a plant, a
    building's corner; the distance follows them."""
    from test_grading import _session

    from ridge_core import grading, plants, states, stations

    p = flat
    s = _session(p)
    area = grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), 0.0, sid=s.sid)
    oak = p.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    from ridge_core.sampling import GradeSampler

    tree = plants.place_plant(p, oak, 70.0, 20.0, GradeSampler(p, s.sid), sid=s.sid)
    # clicked half a foot off the Area's corner and off the tree: both snap
    guid = s.kept_add("dimensions", "dimension_click", [(40.4, 20.3), (69.6, 19.8)])
    prm = annotate.Note.get(p, guid).params
    assert prm["a"]["tied"] == "vertex" and prm["a"]["op"] == area.GlobalId
    assert prm["a"]["at"] == stations.vertex_ids(area)[1]
    assert prm["b"]["tied"] == "plant" and prm["b"]["op"] == tree.GlobalId
    assert s.kept_items("dimensions")[0].info == "30.00'"
    v = s.kept_options("dimensions", guid)
    assert any(x.startswith("Snapped: A1 V2 to ") for x in v.lines)
    assert [a for a, _l in v.buttons] == ["dimension_again", "note_free"]
    # the tree moved 5 east, the corner 2 west: 37
    states.move(p, tree, s.sid, (75.0, 20.0, 0.0))
    pts = np.array(grading.params(area)["points"], float)
    pts[1, 0] = 38.0
    grading.edit(p, area, s.sid, coords=pts)
    assert s.kept_items("dimensions")[0].info == "37.00'"
    # a click far from everything is free; a tolerance of nothing snaps to nothing
    free = s.kept_add("dimensions", "dimension_click", {"points": [(40.0, 20.0), (5.0, 60.0)], "tol": 0.0})
    assert {annotate.Note.get(p, free).params[k]["tied"] for k in "ab"} == {"free"}
    # the plant deleted: said, not drawn, never guessed
    plants.remove_plant(p, tree, s.sid)
    row = next(r for r in s.kept_items("dimensions") if r.id == guid)
    assert "gone" in row.error and row.info == "–"
    m = next(x for x in s.annotations.marks("dimension") if x.guid == guid)
    assert not m.lines and m.text_at is None
    # Make free: the corner where it is now, the gone plant's end where it was placed
    assert s.kept_action("dimensions", guid, "note_free").startswith("Made free")
    row = next(r for r in s.kept_items("dimensions") if r.id == guid)
    assert not row.error and row.info == "32.00'"
    assert s.kept_action("dimensions", guid, "note_free") == "Its points are free already"


def test_a_leader_points_at_the_design_and_its_text_goes_with_it(flat):  # noqa: F811
    from test_grading import _session

    from ridge_core import grading

    p = flat
    s = _session(p)
    area = grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), 0.0, sid=s.sid)
    guid = s.kept_add("leaders", "leader_click", [(20.2, 34.9), (10.0, 45.0)])
    (row,) = s.kept_items("leaders")
    assert row.name == "Leader 1" and not row.error
    v = s.kept_options("leaders", guid)
    assert [f.label for f, _v in v.fields] == ["Text", "Text size", "End"]
    s.kept_set_option("leaders", guid, "LeaderText", "Stone terrace")
    s.kept_set_option("leaders", guid, "NoteSize", 2.0)
    (m,) = s.annotations.marks("leader")
    assert (
        m.text == "Stone terrace" and m.size == 2.0 and m.align == "right"
    )  # (the text is to the left: it ends there)
    tip, elbow, land = m.lines[0]
    assert tip == pytest.approx((20.0, 35.0)) and elbow == pytest.approx((10.0, 45.0))
    assert land == pytest.approx((elbow[0] - 2.0, elbow[1])) and m.text_at[0] < land[0]
    assert len(m.filled) == 1 and m.filled[0][0] == pytest.approx(tip)  # (the arrowhead, its point on the corner)
    # the corner moved: the whole label goes with it
    pts = np.array(grading.params(area)["points"], float)
    pts[3, :2] = (25.0, 40.0)
    grading.edit(p, area, s.sid, coords=pts)
    (m,) = s.annotations.marks("leader")
    assert m.lines[0][0] == pytest.approx((25.0, 40.0)) and m.lines[0][1] == pytest.approx((15.0, 50.0))
    # to the right: its text starts at the landing; no end drawn
    s.annotations.place_again(guid, [(60.0, 60.0), (70.0, 66.0)], tol=0.0)
    s.kept_set_option("leaders", guid, "LeaderEnds", "none")
    (m,) = s.annotations.marks("leader")
    assert m.align == "left" and not m.filled and m.lines[0][0] == (60.0, 60.0)
    s.kept_remove("leaders", guid)
    assert s.kept_items("leaders") == []


def test_a_plan_cuts_a_building_whose_faces_have_different_numbers_of_corners(flat):  # noqa: F811
    """A colleague's project (QGIS on Windows, a plan switched on): "setting an array element with a sequence. The
    requested array has an inhomogeneous shape after 1 dimensions. The detected shape was (28,) + inhomogeneous
    part": a building's part with triangles, quads and n-gons together."""
    import shapely
    from test_grading import _session

    from ridge_core import plans, structures

    p = flat
    s = _session(p)
    b = p.model.by_guid(s.structures.new_building("Decks"))
    import ifcopenshell.api

    el = ifcopenshell.api.run("root.create_entity", p.model, ifc_class="IfcBuildingElementProxy", name="Deck")
    ifcopenshell.api.run("geometry.edit_object_placement", p.model, product=el)
    ifcopenshell.api.run(
        "spatial.assign_container", p.model, products=[el], relating_structure=structures.storey(p, b)
    )
    oz = 0.0
    v = np.array([(0, 0, oz), (10, 0, oz), (10, 8, oz), (0, 8, oz), (0, 0, oz + 9), (10, 0, oz + 9), (10, 8, oz + 9),
                  (0, 8, oz + 9)], float)  # fmt: skip
    faces = [[0, 1, 2, 3], [4, 5, 6], [4, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.set_part_shape(p, el, v, faces)
    assert plans.triangles_of(faces).shape == (12, 3)
    assert plans.triangles_of([[0, 1, 2], [0, 2, 3]]).tolist() == [[0, 1, 2], [0, 2, 3]]
    ident = plans.add(p, shapely.box(-20, -20, 40, 40), "Plan", elevation=p.origin[2] + 4.0)
    lines = plans.cut_lines(p, s.sid, plans.plan(p, ident), session=s)
    built = [ln for kind, ln in lines if kind == "building"]
    assert built and sum(ln.length for ln in built) == pytest.approx(36.0, abs=1e-6)  # (the deck's outline at 4 up)


def test_a_dimension_snapped_to_a_buildings_corner_moves_with_the_building(flat):  # noqa: F811
    from test_10535 import _building_of_two
    from test_grading import _session

    from ridge_core import fromscan, structures

    p = flat
    s = _session(p)
    b, _parts = _building_of_two(p, s)  # (two volumes: x 0 to 10 and 20 to 30, y 0 to 8)
    corners = {tuple(round(v, 3) for v in c[:2]) for g in getattr(fromscan.footprint(p, b), "geoms",
               [fromscan.footprint(p, b)]) for c in g.exterior.coords}  # fmt: skip
    near = min(corners, key=lambda c: (c[0] - 30.0) ** 2 + (c[1] - 8.0) ** 2)
    guid = s.kept_add(
        "dimensions", "dimension_click", [(near[0] + 0.4, near[1] + 0.3), (near[0] + 0.4, near[1] + 40.3)]
    )
    prm = annotate.Note.get(p, guid).params
    assert prm["a"]["tied"] == "building" and prm["a"]["op"] == b.GlobalId and prm["b"]["tied"] == "free"
    (m,) = s.annotations.marks("dimension")
    first = m.value
    assert "Studio" in s.kept_options("dimensions", guid).lines[-1]
    structures.move(p, b, 0.0, 10.0, 0.0, (0.0, 0.0), sid=s.sid)  # (10 north, towards the free point)
    (m,) = s.annotations.marks("dimension")
    assert m.value == pytest.approx(first - 10.0, abs=0.05)
