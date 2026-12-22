"""Cross-sections by station along an Alignment (0.10.0, part B; Fen 261122, docs/briefs: design-stations)."""

import numpy as np
import pytest
from test_grading import proj, z_at  # noqa: F401 (the fixture)

from ridge_core import grading, kinds, profiles, rails, regrade, sections, states, stations
from ridge_core.refresh import refresh

STRAIGHT = np.array([[-90, 0, 5.0], [90, 0, 5.0]])  # 180 ft, west to east, at 5 ft (Keep Z)


def _design(p, el):
    from ridge_core import phases

    ground = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).sampler({})
    return grading.Design(p, el, ground), ground


def test_a_plain_cross_section_is_graded_as_before(proj):  # noqa: F811
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.Profile("Base 6'", 6.0, 3.0, 3.0))
    design, _g = _design(proj, el)
    assert design.sections is None  # one flat cross-section: the 0.9 path, unchanged


def test_widths_blend_in_a_straight_line_between_stations(proj):  # noqa: F811
    profiles.save(proj, profiles.Profile("Path 10'", 10.0, 3.0, 3.0))
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.Profile("Base 6'", 6.0, 3.0, 3.0))
    el, _k = stations.add(proj, el, states.BASE, station=60.0, section="Base 6'")
    el, _k = stations.add(proj, el, states.BASE, station=120.0, section="Path 10'")
    design, _g = _design(proj, el)
    wl, wr = design.sections.half_widths([30.0, 60.0, 90.0, 120.0, 170.0])
    assert wl == pytest.approx([3.0, 3.0, 4.0, 5.0, 5.0]) and wr == pytest.approx(wl)  # held, blended, held
    reg = design.region  # tapered: 6 ft wide at station 60, 10 ft from 120
    assert reg.contains(__import__("shapely").Point(-90 + 150, 4.5)) and not reg.contains(
        __import__("shapely").Point(-90 + 40, 4.5))  # fmt: skip


def test_a_crown_and_a_swale_from_the_presets(proj):  # noqa: F811
    crown = profiles.preset("Crown 6', 2%")
    el = grading.add_linear(proj, STRAIGHT, profile=crown)
    design, _g = _design(proj, el)
    z = design.base_z(np.array([[0.0, 0.0], [0.0, 1.5], [0.0, -3.0]]))
    assert z == pytest.approx([5.0, 5.0 - 0.03, 5.0 - 0.06])  # the crown on the line, falling 2% each way
    swale = profiles.preset("Swale 2' bottom, 1' deep, 1:3")
    el2 = grading.add_linear(proj, STRAIGHT + (0, 80, 0), profile=swale)
    d2, _g = _design(proj, el2)
    z = d2.base_z(np.array([[0.0, 80.0], [0.0, 81.0], [0.0, 84.0]]))
    assert z == pytest.approx([5.0, 5.0, 6.0])  # flat bottom, then up 1 ft over 3 ft
    r = rails.Rails.of(d2, _g, 1.0)
    assert "SectionPoint" in r.lines() and len(r.inner) == 2  # the bottom's edges: rails and breaklines
    assert set(profiles.choices(proj)) >= {p.name for p in profiles.PRESETS}


def test_a_point_only_one_cross_section_has_grows_from_flat(proj):  # noqa: F811
    swale = profiles.preset("Swale 2' bottom, 1' deep, 1:3")
    profiles.ensure(proj, swale)
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.Profile("Base 6'", 6.0, 3.0, 3.0))
    el, _k = stations.add(proj, el, states.BASE, station=100.0, section=swale.name)
    design, _g = _design(proj, el)
    half = design.sections.half_widths([10.0, 50.0, 100.0])[0]
    assert half == pytest.approx([3.0 * 0.9 + 4.0 * 0.1, 3.0 * 0.5 + 4.0 * 0.5, 4.0])
    # half way: the swale's points half grown (half as wide, half as steep): up 1.5 × 1/6
    assert design.sections.cross([50.0], [4.0])[0] == pytest.approx(1.5 * (100 / 3 / 2) / 100)


def test_points_in_a_different_order_are_refused_with_a_message(proj):  # noqa: F811
    # (0.34: a recipe names its pieces by their order, so only cross-sections kept as their points, from before
    # 0.34 and with a base wider on one side, can disagree)
    a = profiles.Profile(
        "A", 6.0, left=(("Inner", 1.0, 0.0), ("Outer", 2.0, 0.0)), right=(("Inner", 1.5, 0.0), ("Outer", 2.0, 0.0))
    )
    b = profiles.Profile(
        "B", 6.0, left=(("Outer", 2.0, 0.0), ("Inner", 1.0, 0.0)), right=(("Outer", 1.5, 0.0), ("Inner", 1.0, 0.0))
    )
    profiles.ensure(proj, b)
    el = grading.add_linear(proj, STRAIGHT, profile=a)
    el, _k = stations.add(proj, el, states.BASE, station=100.0, section="B")
    with pytest.raises(kinds.OperationError, match="different order"):
        _design(proj, el)


def test_side_slopes_switch_at_the_station(proj):  # noqa: F811
    profiles.save(proj, profiles.Profile("Steep", 6.0, 1.5, 1.5))
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.Profile("Base 6'", 6.0, 3.0, 3.0))
    el, _k = stations.add(proj, el, states.BASE, station=100.0, section="Steep")
    design, _g = _design(proj, el)
    cut, fill = design.sections.runs([50.0, 99.0, 100.0, 150.0])
    assert cut == pytest.approx([3.0, 3.0, 1.5, 1.5])  # not blended


def test_a_crowned_linear_graded_sharp(proj):  # noqa: F811
    el = grading.add_linear(proj, STRAIGHT, profile=profiles.preset("Crown 6', 2%"), Mesh="sharp")
    refresh(proj)
    z = z_at(proj, np.array([[0.0, 0.0], [0.0, 2.9], [0.0, -2.9]]))
    assert z[0] == pytest.approx(5.0, abs=0.01) and z[1:] == pytest.approx(5.0 - 0.058, abs=0.01)
    d = profiles._defs(proj)["Crown 6', 2%"][0]  # in the IFC: the cross-section's own points, tagged
    assert list(d.Tags) == ["Armature", "BaseEdge", "TopOfSlope"] and d.Slopes[0] == pytest.approx(np.arctan(-0.02))
    assert profiles.get(proj, "Crown 6', 2%") == profiles.preset("Crown 6', 2%")  # read back the same


def test_the_base_outline_stays_whole_along_a_profiled_bend():
    """Found checking 0.10.0 on the profile view: an Alignment with a profile (points added along its
    vertical curve) and a cross-section changing along it graded only from 130 ft on. Its base
    outline, pieced together along the line, had hairline gaps where the line ran nearly straight,
    fell apart, and only the largest piece was kept."""
    import shapely

    from ridge_core import armature, vertical

    line = np.array([[0, 0, 0], [110, -10, 0], [150, 70, 0], [260, 90.0, 0]])
    arm = armature.Armature(line, False, armature.LineSettings(25.0, 0.0))
    length = shapely.LineString(arm.points[:, :2]).length
    arm.follow(vertical.build(length, 0.0, [("a", 108.3, {"grade_by": "slope", "slope": -4, "curve": 40}),
                                            ("b", 200, {"grade_by": "slope", "slope": 2})]))  # fmt: skip
    secs = sections.Sections(length, [(0.0, sections.Section.of(profiles.Profile("B", 6.0)), "start"),
                                      (200.0, sections.Section.of(profiles.preset("Swale 2' bottom, 1' deep, 1:3")),
                                       "S2")])  # fmt: skip
    reg = sections.region(arm.points[:, :2], secs)
    assert reg.geom_type == "Polygon" and reg.contains(shapely.LineString(arm.points[1:-1, :2]))


def test_a_cross_sections_lines_do_not_fold_at_a_tight_bend(proj):  # noqa: F811
    """Fen 261207/08: "the overlapping rails are a concern, but Im wondering if these are just in the
    preview?" Where an Alignment bends more tightly than a cross-section point lies from it, the point's line
    (set out square to each stretch) doubled back over itself on the inside of the bend. The same lines
    are the mesh's breaklines, so they are untangled there: every one a simple line, none nearer the
    Alignment than its own offset."""
    import shapely

    crown = profiles.Profile("Wide swale", 4.0, 3.0, 3.0)
    swale = profiles.preset("Swale 2' bottom, 1' deep, 1:3")
    del crown
    hairpin = np.array([[-60, 0, 5.0], [0, 0, 5.0], [3, 4, 5.0], [0, 8, 5.0], [-60, 8, 5.0]])
    el = grading.add_linear(proj, hairpin, profile=swale)
    design, ground = _design(proj, el)
    r = rails.Rails.of(design, ground, 1.0)
    assert len(r.inner) >= 2
    centre = shapely.LineString(hairpin[:, :2])
    for q in r.inner:
        line = shapely.LineString(q[:, :2])
        assert line.is_simple, "a cross-section line crosses itself at the bend"
        d = shapely.distance(centre, shapely.points(q[:, :2]))
        # all of it at its offset from the Alignment: nothing left inside a fold; 0.41: outside an unfilleted
        # corner the line comes to one sharp point further out (a mitre), never nearer
        assert d.min() > 0.999 * float(np.median(d)) and d.max() < 4.0 * d.min()
    # on a straight Linear nothing is taken away
    el2 = grading.add_linear(proj, STRAIGHT + (0, 80, 0), profile=swale)
    d2, g2 = _design(proj, el2)
    assert all(len(q) > 150 for q in rails.Rails.of(d2, g2, 1.0).inner)


def test_a_fillet_at_one_vertex_and_from_a_station_on(proj):  # noqa: F811
    """Fen 261208: "I'd like to have fillet by station and by vertex. So while the current fillet settings
    apply across the entire alignment or linear feature, I'd like to be able to set a fillet specifically
    per vertex or per station ... under the vertex and station settings." A vertex's own radius is its
    corner's; a station's holds from there on, until another station's; elsewhere, the Alignment's."""
    from ridge_core import armature

    def corner_radius(line, corner):
        """How far the rounded line stays from a corner of the drawn one (0 where it is sharp)."""
        d = float(np.hypot(*(np.asarray(line)[:, :2] - np.asarray(corner, float)).T).min())
        return d / (np.sqrt(2.0) - 1.0)  # (a right-angled corner: the arc's middle is r (√2 − 1) from it)

    zig = np.array([[0, 0, 5.0], [40, 0, 5.0], [40, 40, 5.0], [80, 40, 5.0], [80, 80, 5.0], [120, 80, 5.0]])
    el = grading.add_linear(proj, zig, profile=profiles.preset("Crown 6', 2%"))
    corners = [zig[k, :2] for k in (1, 2, 3, 4)]
    line = stations.layout(proj, el).line
    assert [corner_radius(line, c) for c in corners] == pytest.approx(
        [0.0, 0.0, 0.0, 0.0], abs=0.2
    )  # the Linear's: sharp

    el = grading.edit(proj, el, states.BASE, Fillet=4.0)
    el = stations.set_vertex_fillet(proj, el, states.BASE, 3, 10.0)  # the third vertex: its own
    assert stations.vertex_fillet(el, 3) == 10.0 and stations.vertex_fillet(el, 2) is None
    line = stations.layout(proj, el).line
    assert [corner_radius(line, c) for c in corners] == pytest.approx([4.0, 10.0, 4.0, 4.0], abs=0.4)
    # the same line is what is graded, and what the IFC's alignment is laid out from
    design, _g = _design(proj, el)
    assert [corner_radius(design.arm.points, c) for c in corners] == pytest.approx([4.0, 10.0, 4.0, 4.0], abs=0.4)
    _pi, radii = stations._pi_layout(el)
    assert radii == pytest.approx([4.0, 10.0, 4.0, 4.0])

    # from a station on: every corner after it, until another station says otherwise; a vertex's own still wins
    el, k1 = stations.add(proj, el, states.BASE, kind="vertex", vertex=4, fillet=2.0)
    line = stations.layout(proj, el).line
    assert [corner_radius(line, c) for c in corners] == pytest.approx([4.0, 10.0, 2.0, 2.0], abs=0.4)
    el, _k2 = stations.add(proj, el, states.BASE, kind="number", station=150.0, fillet=0.0)  # sharp from 150
    line = stations.layout(proj, el).line
    assert [corner_radius(line, c) for c in corners] == pytest.approx([4.0, 10.0, 2.0, 0.0], abs=0.4)
    el = stations.set_vertex_fillet(proj, el, states.BASE, 5, 6.0)
    assert corner_radius(stations.layout(proj, el).line, corners[3]) == pytest.approx(6.0, abs=0.2)
    # taken off again: back to what holds there
    el = stations.set_vertex_fillet(proj, el, states.BASE, 5, None)
    el = stations.edit(proj, el, states.BASE, k1, fillet="")
    line = stations.layout(proj, el).line
    assert [corner_radius(line, c) for c in corners] == pytest.approx([4.0, 10.0, 4.0, 0.0], abs=0.4)
    # the stations themselves are as they were (a vertex's fillet is no station)
    assert len(stations.layout(proj, el).stations) == 2
    # a change of fillet is a change to regrade for
    before = kinds.operation(el).signature(proj, el, states.BASE)
    el = stations.set_vertex_fillet(proj, el, states.BASE, 2, 7.0)
    assert kinds.operation(el).signature(proj, el, states.BASE) != before
    del armature
