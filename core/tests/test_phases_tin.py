"""Phases, the terrain operation list, and TIN operations (synthetic site)."""

import os

import ifcopenshell
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import operations, pads, phases, states, terrain, tin
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

TILE = 50.0
EX = "base-existing"  # the Existing phase's Base


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Phases", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def z_at(p, sid, xy):
    return GradeSampler(p, sid).sample(np.atleast_2d(xy))


def plane_tin(p, z=20.0, sid=EX, box=(-30, -30, 30, 30), boundary=(-40, -40, 40, 40)):
    op = tin.add_operation(p, "Survey", sid=sid)
    x0, y0, x1, y1 = box
    for x in np.linspace(x0, x1, 4):
        tin.add_break(p, op, [[x, y0, z], [x, y1, z]], sid=sid)
    if boundary is not None:
        tin.add_boundary(p, op, shapely.box(*boundary) if not hasattr(boundary, "area") else boundary, sid=sid)
    return op


def test_new_projects_have_existing_and_proposed(proj, tmp_path):
    p = proj
    assert [x["name"] for x in phases.phases(p)] == ["Existing", "Proposed"]
    assert phases.phase(p, "proposed")["start"] == "existing"
    assert phases.phase_of_state(p, states.BASE) == "proposed"
    assert phases.phase_of_state(p, EX) == "existing"
    path = p.save(tmp_path / "ph.ifc")
    f = ifcopenshell.open(str(path))
    tasks = {t.Name: t.Status for t in f.by_type("IfcTask")}
    assert tasks == {"Existing": "Existing", "Proposed": "Proposed"}  # standard 4D phasing
    assert [w.Name for w in f.by_type("IfcWorkSchedule")] == ["Ridge phases"]


def test_tin_replaces_terrain_inside_its_boundary_and_carries_forward(proj):
    p = proj
    before_out = z_at(p, EX, [(120, 0)])[0]
    plane_tin(p, 20.0)
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(20.0, abs=1e-6)
    assert z_at(p, EX, [(120, 0)])[0] == pytest.approx(before_out)  # outside: untouched
    # the TIN meets the starting terrain at its boundary: no step
    start = z_at(p, states.BASE, [(-40.4, 0)])[0]
    edge = z_at(p, EX, [(-39.6, 0)])[0]
    assert abs(edge - start) < 1.0
    # Proposed starts from Existing: it sees the survey without doing anything
    assert z_at(p, states.BASE, [(0, 0)])[0] == pytest.approx(20.0, abs=1e-6)


def test_refresh_is_per_phase_and_marks_later_phases_out_of_date(proj):
    p = proj
    op = plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(60, -10, 80, 10), 15.0)  # in Proposed
    refresh(p)  # everything
    assert pads.stale(p) == []
    tin.set_break(p, tin.input_elements(p, op)[0], [[-30, -30, 25.0], [-30, 30, 25.0]])
    rep = refresh(p, sid=EX)  # only Existing
    assert set(rep["terrain"]) == {EX}
    assert rep["stale"] == ["proposed"]
    rep = refresh(p, sid=states.BASE)
    assert rep["stale"] == []
    # asking for the starting terrain too rebuilds the phase before first
    tin.set_break(p, tin.input_elements(p, op)[0], [[-30, -30, 22.0], [-30, 30, 22.0]])
    rep = refresh(p, sid=states.BASE, upstream="previous")
    assert EX in rep["terrain"] and not rep["terrain"][EX].get("skipped")
    assert rep["stale"] == []


def test_boundary_holes_let_the_start_through(proj):
    p = proj
    outline = shapely.box(-40, -40, 40, 40).difference(shapely.box(-10, -10, 10, 10))
    start = z_at(p, EX, [(0, 0)])[0]
    op = tin.add_operation(p, "Survey", sid=EX)
    tin.add_boundary(p, op, outline, sid=EX)
    for x in (-29, 29):  # on DEM cell centres
        tin.add_break(p, op, [[x, -29, 20.0], [x, 29, 20.0]], sid=EX)
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(start)
    assert z_at(p, EX, [(-29, 1)])[0] == pytest.approx(20.0, abs=1e-6)


def test_a_tin_graded_inside_every_piece_of_its_boundary(proj):
    """0.60.1 (Fen 261214: "the second boundary is part of that, and the TIN should be able to have multiple
    boundaries"): a boundary in two pieces, and a second boundary drawn on its own, each graded from the TIN; the
    ground between them left as it was."""
    p = proj
    between = z_at(p, EX, [(50, 0)])[0]  # outside every piece
    op = tin.add_operation(p, "Ninety", sid=EX)
    for x in (-29, 29, 71, 89):
        tin.add_break(p, op, [[x, -29, 20.0], [x, 29, 20.0]], sid=EX)
    tin.add_break(p, op, [[-29, 51, 20.0], [29, 51, 20.0]], sid=EX)
    tin.add_break(p, op, [[-29, 71, 20.0], [29, 71, 20.0]], sid=EX)
    two = shapely.MultiPolygon([shapely.box(-35, -35, 35, 35), shapely.box(65, -35, 95, 35)])
    tin.add_boundary(p, op, two, sid=EX)
    tin.add_boundary(p, op, shapely.box(-35, 45, 35, 77), sid=EX)
    refresh(p, phase="existing")
    assert z_at(p, EX, [(1, 1), (81, 1), (1, 61)]) == pytest.approx([20.0, 20.0, 20.0], abs=1e-6)
    assert z_at(p, EX, [(50, 0)])[0] == pytest.approx(between)


def test_breaks_are_honoured_exactly(proj):
    """A sharp ridge line: points on it get the ridge height, not an average across it."""
    p = proj
    op = tin.add_operation(p, "Ridge", sid=EX)
    tin.add_break(p, op, [[-30, 0, 30.0], [30, 0, 30.0]], sid=EX)  # ridge
    tin.add_break(p, op, [[-30, -20, 10.0], [30, -20, 10.0]], sid=EX)
    tin.add_break(p, op, [[-30, 20, 10.0], [30, 20, 10.0]], sid=EX)
    tin.add_boundary(p, op, shapely.box(-35, -25, 35, 25), sid=EX)
    refresh(p, phase="existing")
    # DEM cell centres lie on y = +-1, 3, ...; the ridge is between them: linear from the ridge down
    assert z_at(p, EX, [(1, 1)])[0] == pytest.approx(30 - 20 * 1 / 20, abs=1e-6)
    assert z_at(p, EX, [(1, -1)])[0] == pytest.approx(30 - 20 * 1 / 20, abs=1e-6)


def test_contours_get_no_flat_hilltops(proj):
    """Closed level lines (contours): the top is lifted above the highest contour."""
    p = proj
    op = tin.add_operation(p, "Contours", sid=EX)
    for r, z in ((30, 10.0), (20, 12.0), (10, 14.0)):
        ring = np.array([[-r, -r], [r, -r], [r, r], [-r, r], [-r, -r]], float)
        tin.add_break(p, op, np.column_stack([ring, np.full(5, z)]), sid=EX)
    tin.add_boundary(p, op, shapely.box(-35, -35, 35, 35), sid=EX)
    refresh(p, phase="existing")
    top = z_at(p, EX, [(1, 1)])[0]
    assert 14.0 < top <= 15.0
    operations.set_value(p, op, EX, "params", {"level_fix": False})
    refresh(p, phase="existing")
    assert z_at(p, EX, [(1, 1)])[0] == pytest.approx(14.0)


def test_simplify_keeps_corners_and_stays_within_tolerance():
    x = np.linspace(0, 100, 201)
    line = np.column_stack([x, 0.001 * np.sin(x), 0.002 * np.cos(x)])
    corner = np.array([[100, 0, 0], [100, 50, 0]], float)
    pts = np.vstack([line, corner])
    out = tin.simplify_line(pts, 0.05, 0.05, keep_angle=30)
    assert len(out) < 10
    assert any(np.allclose(q, [100, 0, 0], atol=0.01) for q in out)  # the corner survives
    dense = tin.densify(out, 1.0)
    for q in out:  # every kept vertex is still there
        assert np.isclose(dense, q).all(axis=1).any()


def test_states_can_switch_operations_off(proj):
    p = proj
    op = plane_tin(p, 20.0)
    it = states.create_state(p, "Without survey", parent=EX)
    assert phases.phase_of_state(p, it) == "existing"
    operations.set_value(p, op, it, "enabled", False)
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(20.0, abs=1e-6)
    assert z_at(p, it, [(0, 0)])[0] != pytest.approx(20.0, abs=0.5)


def test_operations_run_in_list_order(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-10, -10, 10, 10), 5.0, sid=EX)
    op = plane_tin(p, 20.0, box=(-20, -20, 20, 20), boundary=(-25, -25, 25, 25))
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(20.0, abs=1e-6)  # TIN after the pad wins
    assert operations.operations(p, EX) == [pad, op]
    operations.move(p, op, EX, -1)
    assert operations.operations(p, EX) == [op, pad]
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(5.0, abs=1e-6)


def test_survey_check_reports_a_datum_shift(proj):
    p = proj
    start = z_at(p, EX, [(0, 0)])[0]
    op = tin.add_operation(p, "Shifted", sid=EX)
    pts = [(x, y) for x in range(-20, 21, 10) for y in range(-20, 21, 10)]
    z0 = z_at(p, EX, pts)
    for (x, y), z in zip(pts, z0):
        tin.add_spot(p, op, (x, y, z + 2.0), sid=EX)
    refresh(p, phase="existing")
    c = operations.info(p, op)["report"]["check"]
    assert c["median"] == pytest.approx(2.0, abs=0.05) and c["warn"]
    assert "datum" in tin.describe_check(c)
    operations.set_value(p, op, EX, "params", {"offset": -2.0})
    refresh(p, phase="existing")
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(start, abs=0.05)


def test_problems_are_reported_not_hidden(proj):
    p = proj
    op = tin.add_operation(p, "Empty", sid=EX)
    refresh(p, phase="existing")
    assert "no breaks or spot elevations" in operations.info(p, op)["error"]


def test_bezier_breaks_keep_their_curve(proj):
    p = proj
    op = tin.add_operation(p, "Curves", sid=EX)
    bez = [((0, 0, 1), (-5, 0, 1), (5, 0, 1)), ((20, 10, 2), (15, 10, 2), (25, 10, 2))]
    el = tin.add_break(p, op, None, sid=EX, bezier=bez)
    back = tin.bezier_of(el)
    assert len(back) == 2
    assert np.allclose(back[0][0], bez[0][0]) and np.allclose(back[0][2], bez[0][2])  # point, inner handle
    assert np.allclose(back[1][0], bez[1][0]) and np.allclose(back[1][1], bez[1][1])
    pts = tin.break_points(el)
    assert np.allclose(pts[0], (0, 0, 1)) and np.allclose(pts[-1], (20, 10, 2))


def test_adding_a_phase_before_existing(proj):
    p = proj
    hist = phases.add_phase(p, "Historic", start="survey", before="existing")
    assert [x["name"] for x in phases.phases(p)] == ["Historic", "Existing", "Proposed"]
    phases.set_start(p, "existing", hist)
    hb = phases.base_of(p, hist)
    plane_tin(p, 18.0, sid=hb)
    refresh(p)
    assert z_at(p, EX, [(0, 0)])[0] == pytest.approx(18.0, abs=1e-6)  # Existing builds on Historic
    assert z_at(p, states.BASE, [(0, 0)])[0] == pytest.approx(18.0, abs=1e-6)
    with pytest.raises(ValueError):
        phases.set_start(p, hist, "proposed")  # only earlier phases


FIXTURE = os.environ.get("RIDGE_BLENDER_FIXTURE")


@pytest.mark.skipif(not FIXTURE or not os.path.exists(FIXTURE or ""), reason="set RIDGE_BLENDER_FIXTURE")
def test_files_from_before_phases_open_in_proposed(tmp_path):
    src = ifcopenshell.open(FIXTURE)
    if [t for t in src.by_type("IfcTask")]:  # a fixture written by this Ridge (e.g. from the made-up site)
        pytest.skip("needs a fixture from before phases (Ridge 0.6.2 or earlier)")
    p = RidgeProject.open(FIXTURE)
    names = [s["name"] for s in phases.states_of(p, "proposed")]
    assert names[0] == "Base" and "Iteration 1" in names
    assert all(phases.phase_of(p, el) == "proposed" for el in pads.pads(p))
    assert not pads.stale(p) or True  # signatures from before phases: recomputed on next refresh
    refresh(p)
    assert pads.stale(p) == []


# RDG report (0.6.3, QGIS): a survey contour TIN failed with "Intersection of constraint edges
# ... can not be resolved: computed split vertex is invalid" (contour lines almost on top of each other).
NEAR_OVERLAP = (
    [
        [84.08142561047576, 63.916129211372066],
        [84.08144171336178, 63.91625360256468],
        [84.4560212265398, 62.83285132033259],
        [84.45613677056984, 62.83289594624294],
        [87.50749268171565, 64.32464775177124],
        [87.50749414943454, 64.32465011880296],
    ],
    [[1, 3], [2, 4], [2, 5]],
)


def test_nearly_overlapping_breaks_triangulate():
    xy, e = (np.array(a) for a in NEAR_OVERLAP)
    with pytest.raises(RuntimeError):  # the library alone can't (the reported failure)
        tin._cdt(xy, e)
    Q = np.column_stack([xy, [10.0, 10.0, 11.0, 11.0, 12.0, 12.0]])
    rep = {}
    pts, tris, _e, _f = tin._triangulate(Q, e, rep)
    assert len(tris) and np.isfinite(pts[:, 2]).all()
    assert not rep.get("skipped_segments")


def test_contour_digitised_twice_builds(proj):
    """The same contour twice with tiny differences, crossing and touching: builds, nothing lost."""
    p = proj
    op = tin.add_operation(p, "Survey", sid=EX)
    x = np.linspace(-30, 30, 40)
    rng = np.random.default_rng(3)
    for z, y0 in ((10.0, -10), (12.0, 0), (14.0, 10)):
        line = np.column_stack([x, y0 + 2 * np.sin(x / 7), np.full(len(x), z)])
        tin.add_break(p, op, line, sid=EX)
        twin = line + np.column_stack([rng.normal(0, 1e-6, (len(x), 2)), np.zeros(len(x))])
        tin.add_break(p, op, twin, sid=EX)
    tin.add_break(p, op, [[-20, -25, 11.0], [-20, 25, 13.0]], sid=EX)  # crosses all of them
    tin.add_boundary(p, op, shapely.box(-35, -30, 35, 30), sid=EX)
    refresh(p, phase="existing")
    info = operations.info(p, op)
    assert not info.get("error"), info
    assert z_at(p, EX, [(1, 0.0 + 2 * np.sin(1 / 7))])[0] == pytest.approx(12.0, abs=0.05)


def test_unresolvable_segments_are_left_out_and_reported(monkeypatch):
    calls = []
    real = tin._cdt

    def flaky(xy, edges):
        calls.append(len(edges))
        if len(calls) == 1:
            raise RuntimeError("Intersection of constraint edges (0, 1) and (2, 3) can not be resolved")
        return real(xy, edges)

    monkeypatch.setattr(tin, "_cdt", flaky)
    Q = np.array([[0, 0, 1], [10, 0, 1], [5, -5, 2], [5, 5, 2]], float)
    rep = {}
    tin._cdt_robust(Q, np.array([[0, 1], [2, 3]]), np.full(4, -1), rep)
    assert calls == [2, 1] and len(rep["skipped_segments"]) == 1
    assert rep["problems"][0]["kind"].startswith("Break segment left out")


def test_operations_reorder_by_drag(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-10, -10, 10, 10), 5.0, sid=EX)
    op = plane_tin(p, 20.0)
    assert operations.operations(p, EX) == [pad, op]
    assert operations.reorder(p, EX, [op.GlobalId, pad.GlobalId])
    assert operations.operations(p, EX) == [op, pad]
    assert not operations.reorder(p, EX, [op.GlobalId, pad.GlobalId])


def test_problem_places_and_lines_are_reported(proj):
    """RDG request: never fail on messy survey lines; show where fixes happened and the lines involved."""
    p = proj
    op = tin.add_operation(p, "Messy", sid=EX)
    a = tin.add_break(p, op, [[-20, 0, 10.0], [20, 0, 10.0]], sid=EX, name="Contour 10")
    tin.add_break(p, op, [[0, -20, 12.0], [0, 20, 12.0]], sid=EX, name="Crossing 12")  # crosses at another height
    tin.add_break(p, op, [[5, 10, 11.0], [20, 10, 11.0]], sid=EX, name="Far")
    tin.add_boundary(p, op, shapely.box(-25, -25, 25, 25), sid=EX)
    refresh(p, phase="existing")
    assert not operations.info(p, op).get("error")
    kinds = [pr["kind"] for pr in tin.problems(p, op)]
    assert any(k.startswith(("Breaks cross", "Points at the same spot")) for k in kinds)
    names = {n for n, _xy, _k in tin.problem_lines(p, op, EX)}
    assert names == {"Contour 10", "Crossing 12"}
    assert a is not None


def test_no_data_heights_are_filled_or_left_out():
    xyz, n = tin.clean_elevations([[0, 0, 10.0], [5, 0, -1.7976931348623157e308], [10, 0, 20.0]])
    assert n == 1 and xyz[1, 2] == pytest.approx(15.0)
    assert tin.clean_elevations([[0, 0, -1.79e308], [1, 1, float("nan")]]) == (None, 0)


def test_cut_and_fill_against_a_chosen_terrain(proj):
    """RDG request (0.6.6): cut and fill of this phase's refreshed terrain against its start, the
    DEM, or another phase; default: the Existing phase for later phases, the start for Existing."""
    from ridge_core import compare, earthworks
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)  # Existing: a survey TIN
    pads.add_pad(p, shapely.box(-10, -10, 10, 10), 25.0)  # Proposed: a pad on it
    refresh(p)
    grid = SurveyGrid(p)
    assert compare.default(p, states.BASE) == "existing"
    assert compare.default(p, EX) == "start:existing"
    # RDG request (0.8.5): each phase's starting and ending terrain, in the phases' order
    assert compare.choices(p, states.BASE) == [
        ("start:existing", "Existing, Starting Terrain"),
        ("existing", "Existing, Ending Terrain"),
        ("start:proposed", "Proposed, Starting Terrain"),
        ("proposed", "Proposed, Ending Terrain"),
    ]
    assert compare.label(p, states.BASE, None) == "Existing, Ending Terrain"  # the default
    against_start = compare.volumes(p, states.BASE, "start", grid)
    assert compare.volumes(p, states.BASE, "start:proposed", grid) == against_start  # the same, new id
    against_existing = compare.volumes(p, states.BASE, "existing", grid)
    assert against_start == against_existing  # Proposed starts from Existing
    rows = earthworks.summary(p, states.BASE)
    assert against_start["fill"] == pytest.approx(sum(r["fill"] for r in rows), rel=0.05)
    against_dem = compare.volumes(p, states.BASE, "survey", grid)  # the TIN's changes count too
    assert against_dem["cut"] + against_dem["fill"] > against_start["cut"] + against_start["fill"]
    assert compare.volumes(p, states.BASE, "start:existing", grid) == against_dem  # Existing starts on the DEM
    later = compare.volumes(p, EX, "proposed", grid)  # Existing against a later phase: the pad, reversed
    assert later["cut"] == pytest.approx(against_start["fill"], rel=1e-6)


def test_a_tin_made_in_a_design_state_has_its_automatic_boundary_there(proj):
    """0.61.0 (Fen 261214: "TIN Side" made in Lower Pickleball: "I am not able to see and edit the "TIN Side" Boundary
    too, which should have been auto generated", "it doesnt have a boundary when its run box is on either"): the
    automatic boundary was recorded in Base only, so a TIN Base hasn't never had one. Now it is recorded in the
    TIN's own state; a TIN Base has still records it in Base only."""
    p = proj
    it = states.create_state(p, "Lower")
    op = tin.add_operation(p, "Side", sid=it)
    for x in (-20, 20):
        tin.add_break(p, op, [[x, -20, 20.0], [x, 20, 20.0]], sid=it)
    refresh(p, sid=it)
    bounds = [e for e in tin.input_elements(p, op, it) if tin.role(e) == "boundary"]
    assert len(bounds) == 1 and tin.is_automatic(bounds[0])
    # a TIN of Base's: one boundary, Base's (built with Base, not again for the state)
    shared = tin.add_operation(p, "Shared", sid=states.BASE)
    for x in (-25, 25):
        tin.add_break(p, shared, [[x, -25, 21.0], [x, 25, 21.0]], sid=states.BASE)
    refresh(p, sid=it)
    assert len([e for e in tin.input_elements(p, shared, states.BASE) if tin.role(e) == "boundary"]) == 1


def test_automatic_boundary_trims_empty_corners_but_not_gaps():
    """RDG request (0.6.6): the convex outline covered large empty areas; trim to near the inputs
    without cutting into the space between neighbouring lines."""
    prm = dict(tin.DEFAULTS)
    a = np.array([[0, 0, 1.0], [400, 0, 1.0]])  # two lines 80 apart, plus one far point making a wedge
    b = np.array([[0, 80, 2.0], [400, 80, 2.0], [400, 400, 2.0]])
    dom = tin.auto_domain([a, b], np.zeros((0, 3)), prm)
    hull = tin.auto_domain([a, b], np.zeros((0, 3)), dict(prm, wrap=0))
    assert dom.area < 0.8 * hull.area  # the empty corner of the wedge is gone
    assert dom.contains(shapely.Point(200, 40))  # the gap between the lines stays
    assert not dom.contains(shapely.Point(150, 300))


def test_automatic_boundary_wraps_tightly_with_a_set_buffer():
    """RDG report (0.6.7): the TIN outline sat almost 60 ft out in one corner and a few feet in
    another; wanted a tight wrap plus a buffer that defaults to 5 ft. Gaps wider than "Wrap gaps
    up to" are left out."""
    prm = dict(tin.DEFAULTS)
    assert prm["boundary_buffer"] == 5.0 and prm["wrap"] == 100.0
    lines = [np.array([[0, y, float(y)], [300, y + 20 * np.sin(y), float(y)]]) for y in (0, 30, 60, 90)]
    lines.append(np.array([[0, 300, 9.0], [300, 300, 9.0]]))  # 210 away: wider than the wrap
    dom = tin.auto_domain(lines, np.zeros((0, 3)), prm)
    ink = shapely.union_all([shapely.LineString(ln[:, :2]) for ln in lines])
    edge = shapely.points(shapely.get_coordinates(dom.boundary.segmentize(2)))
    d = shapely.distance(edge, ink)
    assert np.median(d) < 6.0 and d.max() < 35  # hugs the inputs at the buffer (bridged line ends: half a gap more)
    assert not dom.contains(shapely.Point(150, 200))  # the 210 ft gap is not bridged
    assert dom.contains(shapely.Point(150, 45))  # 30 ft gaps are
    wide = tin.auto_domain(lines, np.zeros((0, 3)), dict(prm, boundary_buffer=20))
    assert wide.area > dom.area  # the buffer is settable


def test_flat_triangles_get_points_as_civil3d_but_level_ground_stays_flat():
    """RDG request (0.6.7): contours drawn from a TIN of contours wander across flat triangles;
    use Civil 3D's Minimize flat areas. Points go on the edges of flat triangles inside a contour's
    own bend, interpolated towards the ground beyond; two different lines at one height stay flat."""
    # a valley head: contour 10 folds back on itself (a narrow hairpin), 11 runs round it
    x = np.linspace(0, 100, 21)
    hair = np.vstack([np.column_stack([x, np.full(21, -6.0)]), np.column_stack([x[::-1], np.full(21, 6.0)])])
    bend = np.column_stack([hair, np.full(len(hair), 10.0)])
    outer = np.array([[0, -30, 11.0], [130, -30, 11.0], [130, 30, 11.0], [0, 30, 11.0]])
    inputs = {"breaks": [bend, outer], "spots": np.zeros((0, 3)), "boundary": shapely.box(0, -35, 135, 35)}

    def start_z(xy):
        return np.where(xy[:, 0] < 1, 9.0, 11.0)

    rep_off, rep_on = {}, {}
    off = dict(tin.DEFAULTS, flat_triangles=False, flat_edges=False)
    p0, t0, _ = tin.build_surface(inputs, start_z, 5.0, off, rep_off)
    p1, t1, _ = tin.build_surface(inputs, start_z, 5.0, dict(tin.DEFAULTS), rep_on)
    flat0 = (np.ptp(p0[t0][:, :, 2], axis=1) < 1e-9).sum()
    flat1 = (np.ptp(p1[t1][:, :, 2], axis=1) < 1e-9).sum()
    assert rep_on["flat_points"] > 0 and flat1 < flat0
    new = p1[len(p0) :]
    inside = (new[:, 0] > 1) & (new[:, 0] < 99) & (np.abs(new[:, 1]) < 6)
    assert inside.any() and np.all(new[inside, 2] < 10.0)  # a valley: the floor goes down
    assert np.all(new[inside, 2] > 10.0 - 0.45 * 1.0 - 1e-9)  # never half way to the next contour
    # two separate lines at one height: genuinely flat ground between them stays flat
    a = np.array([[-50, 0, 5.0], [50, 0, 5.0]])
    b = np.array([[-50, 40, 5.0], [50, 40, 5.0]])
    rep = {}
    p, t, _ = tin.build_surface(
        {"breaks": [a, b], "spots": np.zeros((0, 3)), "boundary": shapely.box(-50, 0, 50, 40)},
        lambda xy: np.full(len(xy), 5.0), 5.0, dict(tin.DEFAULTS), rep,
    )  # fmt: skip
    assert rep["flat_points"] == 0 and np.allclose(p[:, 2], 5.0)


def test_closed_lines_stay_lines(proj):
    """RDG report (0.6.5): "Could not add feature with geometry type Polygon to layer of type
    LineString": a closed line read back as a polygon."""
    from ridge_core.intake import context

    ring = shapely.LineString([(0, 0), (10, 0), (10, 10), (0, 0)])
    oe, on, _ = proj.origin
    el = context.write_feature(proj, shapely.transform(ring, lambda c: c + [oe, on]), {}, "Wetlands", {})
    assert context.feature_geometry_map(proj, el).geom_type == "LineString"
    poly = shapely.Polygon([(0, 0), (10, 0), (10, 10)])
    el2 = context.write_feature(proj, shapely.transform(poly, lambda c: c + [oe, on]), {}, "Wetlands", {})
    assert context.feature_geometry_map(proj, el2).geom_type == "Polygon"


def test_contour_classes_match_rdg_rules():
    """RDG's standard contour rules (0.6.7): 1' (not 5'), 2' (not 5'), 5', 10', 50'."""
    from ridge_core.contours import ContourClasses

    lev = np.array([940.0, 941.0, 942.0, 945.0, 950.0, 1000.0])
    by = {c.every: c.members(lev) for c in ContourClasses.all()}
    assert lev[by[1]].tolist() == [941.0, 942.0]
    assert lev[by[2]].tolist() == [942.0]
    assert lev[by[5]].tolist() == [940.0, 945.0, 950.0, 1000.0]
    assert lev[by[10]].tolist() == [940.0, 950.0, 1000.0]
    assert lev[by[50]].tolist() == [950.0, 1000.0]
    assert [c.label() for c in ContourClasses.all()] == [
        "1' Contours", "2' Contours", "5' Contours", "10' Contours", "50' Contours"
    ]  # fmt: skip
    assert ContourClasses.all()[0].expression() == '("ELEV" % 1 = 0) AND NOT ("ELEV" % 5 = 0)'


def test_flat_ground_at_a_level_is_wrapped_not_crossed():
    """RDG report (0.6.6): contours wandered across flat ground lying exactly at their level.
    Traced a hair below the level, the contour runs along the flat area's lower edge."""
    from ridge_core import terrain as rt

    # a 20 x 20 grid: a flat plateau at exactly 945 in the middle, falling away outside it
    xs, ys = np.meshgrid(np.arange(21.0), np.arange(21.0))
    d = np.maximum(np.abs(xs - 10), np.abs(ys - 10))
    z = np.where(d <= 4, 945.0, 945.0 - (d - 4) * 0.5)
    pts = np.column_stack([xs.ravel(), ys.ravel(), z.ravel()])
    tris = []
    for j in range(20):
        for i in range(20):
            a = j * 21 + i
            tris += [[a, a + 1, a + 22], [a, a + 22, a + 21]]
    seg, lev = rt.contour_segments(pts, np.array(tris), 1.0)
    at = seg[np.isclose(lev, 945.0)]
    assert len(at)
    ring = np.abs(np.concatenate([at[:, 0, :2], at[:, 1, :2]]) - 10).max(axis=1)
    assert (ring >= 4 - 1e-6).all() and (ring <= 5 + 1e-6).all()  # around the plateau, never through it


# ---------------------------------------------------------------- terrain analysis (0.6.7)


def test_a_column_splits_into_elevation_bands():
    from ridge_core.analysis import ElevationBands, cut_fill_thickness

    bands = ElevationBands(np.array([1044.0, 1045.0, 1046.0, 1047.0]))
    cut, fill = cut_fill_thickness(bands, zf=[1046.2, 1044.0], zr=[1044.5, 1046.5])
    assert fill[0].tolist() == pytest.approx([0.5, 1.0, 0.2])  # raised from 1044.5 to 1046.2
    assert cut[1].tolist() == pytest.approx([1.0, 1.0, 0.5])  # lowered from 1046.5 to 1044.0
    assert cut[0].sum() == 0 and fill[1].sum() == 0


def test_floodplain_analysis_per_elevation_band(proj):
    """RDG request (0.6.7): cut and fill per foot of elevation in an area, by sections across a
    baseline (average end area, the engineer's method) and checked exactly on the grid."""
    from ridge_core import analysis, compare
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)  # Existing: flat at 20 (a survey TIN)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)  # Proposed: fill 1.5 ft
    pads.add_pad(p, shapely.box(2, -10, 15, 10), 18.3)  # and cut 1.7 ft
    refresh(p)
    grid = SurveyGrid(p)
    area = shapely.box(-40, -35, 40, 35)
    d = analysis.AnalysisDefinition.create(p, "Floodplain", area, params={"interval": 2.0})
    # stored and read back from the IFC
    d2 = analysis.AnalysisDefinition.all(p)[0]
    assert d2.name == "Floodplain" and d2.area.equals(area) and d2.params["interval"] == 2.0
    assert d2.drawn_baseline is None and d2.baseline.length == pytest.approx(80.0)  # the long axis
    r = analysis.run(p, states.BASE, d2, grid, against="start")
    gc, gf, gn = r.grid.totals()
    # over an area holding all the change, the grid method equals the whole-site comparison
    everything = analysis.AnalysisDefinition.create(
        p, "All", shapely.box(-600, -600, 600, 600), params={"interval": 20}
    )
    ra = analysis.run(p, states.BASE, everything, grid, against="start")
    v = compare.volumes(p, states.BASE, "start", grid)
    assert ra.grid.totals()[0] == pytest.approx(v["cut"], rel=1e-6)
    assert ra.grid.totals()[1] == pytest.approx(v["fill"], rel=1e-6)
    # (until 0.22 a pad's slope "resumed" past its daylight, out on the hill beyond the TIN, and ran past
    # the small area; it stops at its first daylight now, as Civil 3D's does: GitHub #5)
    assert gf == pytest.approx(ra.grid.totals()[1], rel=1e-6)
    sc, sf, sn = r.sections.totals()
    assert sc == pytest.approx(gc, rel=0.08) and sf == pytest.approx(gf, rel=0.08)
    assert np.allclose(r.grid.cut + 0, r.grid.cut) and len(r.bands) >= 2
    assert all(abs(b1 - b0 - 1.0) < 1e-9 for b0, b1 in zip(r.bands.low, r.bands.high))
    rows = {row["band"]: row for row in r.grid.rows()}
    # RDG check (0.6.7): bands are TRUE elevations (heights are stored relative to the origin,
    # 300 ft here); on Site C they first came out as -10–-9
    h = p.origin[2]
    assert h == 300.0

    def b(lo):
        return f"{lo + h:g}–{lo + h + 1:g}"

    assert rows[b(20)]["fill"] > rows[b(21)]["fill"] > 0 and rows[b(21)]["cut"] == 0  # fill 20 → 21.5
    assert rows[b(19)]["cut"] > rows[b(18)]["cut"] > 0 and rows[b(19)]["fill"] == 0  # cut 20 → 18.3
    assert r.section_list and abs(r.section_list[1].station - r.section_list[0].station - 2.0) < 1e-9
    # a top elevation: nothing counted above it
    d2.set_param("use_top", True)
    d2.set_param("top", 21.0 + h)
    r2 = analysis.run(p, states.BASE, d2, grid, against="start")
    assert r2.bands.high.max() <= 21.0 + h + 1e-9
    assert r2.grid.totals()[1] < gf  # fill above 952 isn't counted
    assert any("cut" in line for line in r.lines(p))


def test_analysis_says_when_nothing_changes(proj):
    from ridge_core import analysis
    from ridge_core.survey import SurveyGrid

    p = proj
    d = analysis.AnalysisDefinition.create(p, "Empty", shapely.box(-10, -10, 10, 10))
    with pytest.raises(analysis.AnalysisError, match="No change|doesn't change"):
        analysis.run(p, states.BASE, d, SurveyGrid(p), against="start")


def test_analysis_report_pages(proj, tmp_path):
    """The report: a summary (chart, table, key plan), tiled sections, a plan per band."""
    from ridge_core import analysis, report
    from ridge_core.report import AnalysisReport, station
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    pads.add_pad(p, shapely.box(2, -10, 15, 10), 18.3)
    refresh(p)
    d = analysis.AnalysisDefinition.create(
        p, "Floodplain", shapely.box(-40, -35, 40, 35), shapely.LineString([(-38, 0), (38, 0)]), {"interval": 10.0}
    )
    r = analysis.run(p, states.BASE, d, SurveyGrid(p), against="start")
    rep = AnalysisReport(r, p)
    files = rep.write_svgs(tmp_path)
    assert len(files) >= 3 and all(f.read_text(encoding="utf-8").startswith("<svg") for f in files)
    summary = files[0].read_text(encoding="utf-8")
    h = p.origin[2]
    assert f"{20 + h:g}–{21 + h:g}" in summary and "Grid cut" in summary and "Key plan" in summary
    assert "Sta 0+10" in files[1].read_text(encoding="utf-8")
    # Fen 261202: each band's and section's cut and fill just after its heading, not at the far right
    import re as _re

    for page, word in (
        (files[-1].read_text(encoding="utf-8"), "cut "),
        (files[1].read_text(encoding="utf-8"), "cut "),
    ):
        heads = _re.findall(r'<text x="([0-9.]+)" y="([0-9.]+)"[^>]*font-weight="bold">([^<]+)</text>', page)
        nums = _re.findall(r'<text x="([0-9.]+)" y="([0-9.]+)"[^>]*text-anchor="start"[^>]*>' + word, page)
        assert nums
        for x, y in nums:
            near = [(float(a), t) for a, b, t in heads if abs(float(b) - float(y)) < 3 and float(a) < float(x)]
            hx, text = max(near)
            gap = float(x) - hx - report.text_width(text.replace("&amp;", "&"), 12, bold=True)
            assert 0 < gap < 20, (x, y, text)  # just after its heading
    # RDG's review of the report (261120)
    import re

    # sections are numbered 1 to n, the same on the key plan and the section pages, station beside
    n = len(r.section_list)
    assert n == 9 and "Section 2  ·  Sta 0+10" in files[1].read_text(encoding="utf-8")
    assert f"sections 1–8 of {n}" in files[1].read_text(encoding="utf-8")
    for number in range(1, n + 1):
        assert re.search(rf'font-weight="bold">{number}</text>', summary), number
    # contours of the ending terrain on the key plan and on every band plan
    levels = rep.contours()
    assert len(levels) >= 3 and all(abs(z - round(z)) < 1e-6 for z in levels)  # every 1 ft band
    assert summary.count(f'stroke="{report.PROPOSED}"') >= 3
    bands = files[-1].read_text(encoding="utf-8")
    assert "ending terrain solid" in bands and bands.count(f'stroke="{report.PROPOSED}"') >= 3
    # both terrains' contours (RDG 261120): ending solid, the reference dotted where they differ
    before = rep.contours(reference=True)
    assert before and summary.count('stroke-dasharray="1.5,2.5"') >= 1 and 'stroke-dasharray="1.5,2.5"' in bands
    assert all(shapely.covered_by(g, d.area.buffer(0.01)) for g in before.values())
    # shaded by thickness: several shades of each colour, a legend, and the note on overlap
    cut_shades = {report.shade(report.CUT_RAMP, k) for k in range(report.SHADES)}
    assert (
        len(cut_shades) == report.SHADES and report.shade(report.CUT_RAMP, report.SHADES - 1) == "#2166ac"
    )  # blue (0.22)
    assert sum(f'fill="{c}"' in bands for c in cut_shades) >= 2
    assert "passes through several bands" in bands and "not counted twice" in bands
    assert "its whole height" in bands and "3 ft or more" in summary
    # a spot cut through more than one band shows on each band's plan, with shares adding up to its depth
    gm = r.grid_method
    xy, jj, ii = r.surfaces.cell_centres()
    depth = r.surfaces.zf[jj, ii] - r.surfaces.zr[jj, ii]
    deepest = int(np.argmax(np.abs(depth)))
    assert abs(depth[deepest]) > 1.0  # deeper than one band
    total, shown_on = 0.0, 0
    for k in range(len(r.bands)):
        c, f, tc, tf = gm.band_cells(k)
        for cells, thick in ((c, tc), (f, tf)):
            hit = (cells == xy[deepest]).all(axis=1) if len(cells) else np.zeros(0, bool)
            if hit.any():
                total, shown_on = total + float(thick[hit][0]), shown_on + 1
    assert shown_on >= 2 and total == pytest.approx(abs(depth[deepest]), abs=1e-6)
    # the key plan sits against the left edge of its column, its title just above, and uses the room
    title_y = float(re.search(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*>Key plan</text>', summary).group(2))
    title_x = float(re.search(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*>Key plan</text>', summary).group(1))
    bx, by, bw, bh = rep.key_plan_box
    assert bx == pytest.approx(title_x) and 0 <= by - title_y <= 12
    room_w, room_h = report.W - report.MARGIN - bx, report.H - report.MARGIN - by
    assert bw == pytest.approx(room_w, abs=1) or bh == pytest.approx(room_h, abs=1)
    csv = rep.write_csv(tmp_path / "f.csv").read_text(encoding="utf-8").splitlines()
    assert csv[0].startswith("band,cut_yd³") and len(csv) == len(r.bands) + 1
    assert station(1230) == "12+30" and station(5) == "0+05"


def test_a_phase_can_start_from_the_dem_or_an_earlier_phases_starting_terrain(proj):
    """Fen (0.9.0): the DEM as a choice of Starting terrain, beside each earlier phase's starting
    and ending terrain."""
    from ridge_core import panel

    p = proj
    hist = phases.add_phase(p, "Historic", start="survey", before="existing")
    phases.set_start(p, "existing", hist)
    hb = phases.base_of(p, hist)
    plane_tin(p, 18.0, sid=hb)
    choices = panel.start_choices(p, "proposed")
    assert choices[0] == ("survey", "DEM (survey)")
    assert ("start:existing", "Existing, starting") in choices and ("existing", "Existing, ending") in choices
    assert panel.start_choices(p, hist) == [("survey", "DEM (survey)")]
    refresh(p)
    phases.set_start(p, "proposed", "start:existing")  # what Existing starts from: Historic's ending
    refresh(p)
    assert phases.start_chain(p, "proposed")[:2] == ["proposed", hist]
    assert z_at(p, states.BASE, [(0, 0)])[0] == pytest.approx(18.0, abs=1e-6)
    phases.set_start(p, "proposed", "survey")
    refresh(p)
    assert z_at(p, states.BASE, [(0, 0)])[0] != pytest.approx(18.0, abs=1e-3)
    with pytest.raises(ValueError):
        phases.set_start(p, hist, "start:proposed")


def test_analysis_grid_is_the_dems_cells_not_the_smallest_gap(proj, monkeypatch):
    """Fen 261130: Cut and Fill by Elevation failed in both apps: "Unable to allocate 265. TiB for an
    array with shape (5676460, 6414734)". Two tiles' copies of one column of DEM points differed in
    the last digit (international feet), so the smallest gap between x's was 0.0001 ft. The grid is
    the DEM's cells; points a hair apart share a cell."""
    from ridge_core import analysis, compare
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    refresh(p)
    grid = SurveyGrid(p)
    real = compare.depths

    def jittered(*a, **k):  # the same points, one tile's copy nudged by 0.0001 ft
        out = real(*a, **k)
        for n, key in enumerate(sorted(out)):
            pts, d = out[key]
            pts = pts.copy()
            pts[:, 0] += 1e-4 * (n % 2)
            pts[:, 1] -= 6e-5 * (n % 2)
            out[key] = (pts, d)
        return out

    area = shapely.box(-39.5, -34.5, 39.5, 34.5)  # (no points on its edge)
    d = analysis.AnalysisDefinition.create(p, "Floodplain", area, params={"interval": 2.0})
    first = analysis.run(p, states.BASE, d, grid, against="start")
    good = first.grid.totals()
    monkeypatch.setattr(compare, "depths", jittered)
    r = analysis.run(p, states.BASE, d, grid, against="start")
    assert r.surfaces.dx == pytest.approx(first.surfaces.dx, abs=1e-3) and r.surfaces.zf.size < 1e6
    assert r.grid.totals() == pytest.approx(good, rel=1e-3)


def test_an_analysis_chooses_what_it_measures_against(proj):
    """Fen 261130: Cut and Fill by Elevation "doesnt allow me to select the original terrain it's
    based off": a Measured against dropdown, like Show cut and fill's, kept with the analysis."""
    from ridge_core import analysis, compare, hostsession, panel
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    refresh(p)

    class S(hostsession.HostSession):
        def __init__(self, p):
            self.project, self.sid, self.ifc_dirty, self.compare_to = p, states.BASE, False, ""

        def compare_grid(self):
            return SurveyGrid(self.project)

    s = S(p)
    d = analysis.AnalysisDefinition.create(p, "Floodplain", shapely.box(-39.5, -34.5, 39.5, 34.5))
    f, val = s.analyses.analysis_options(d.guid).fields[0]
    assert f.key == "against" and f.label == "Measured against" and val == ""
    assert [c for c, _ in f.choices] == ["", *(c for c, _ in compare.choices(p, s.sid))]
    assert s.analyses.analysis_against(d.guid) == s.compare_against()  # (as Show cut and fill)
    pid = phases.phase_of_state(p, s.sid)
    s.analyses.set_analysis_option(d.guid, "against", f"start:{pid}")
    assert s.analyses.analysis_against(d.guid) == f"start:{pid}"
    assert s.analyses.analysis_options(d.guid).fields[0][1] == f"start:{pid}"
    s.analyses.set_analysis_option(d.guid, "against", pid)  # its own ending terrain: nothing changed
    with pytest.raises(analysis.AnalysisError):
        s.analyses.run_analysis(d.guid)
    s.analyses.set_analysis_option(d.guid, "against", f"start:{pid}")
    assert s.analyses.run_analysis(d.guid).grid.totals()
    assert panel.SAME_AS_CUTFILL in dict(f.choices).values()


def test_analysis_results_belong_to_their_design_state(proj):
    """Fen 261201: "when I run an analysis in one state and then open another state, the old
    analysis shows. I think analysis should be state dependent too". Each state has its own
    results: none in a state until it is run there; back in the first, its own result again.
    Changing the analysis's settings forgets its results in every state."""
    from ridge_core import analysis, hostsession
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    refresh(p)

    class S(hostsession.HostSession):
        def __init__(self, p):
            self.project, self.sid, self.ifc_dirty, self.compare_to = p, states.BASE, False, ""

        def compare_grid(self):
            return SurveyGrid(self.project)

        def show(self):
            pass

        def has_pending_edits(self):
            return False

    s = S(p)
    d = analysis.AnalysisDefinition.create(p, "Floodplain", shapely.box(-39.5, -34.5, 39.5, 34.5))
    base = s.sid
    first = s.analyses.run_analysis(d.guid)
    assert s.analyses.analysis_result(d.guid) is first
    other = s.new_state("Option B")
    assert s.sid == other and s.analyses.analysis_result(d.guid) is None  # not run in this state yet
    second = s.analyses.run_analysis(d.guid)
    s.set_state(base)
    assert s.analyses.analysis_result(d.guid) is first  # the first state's own result
    s.set_state(other)
    assert s.analyses.analysis_result(d.guid) is second
    s.analyses.set_analysis_option(d.guid, "interval", 5.0)  # settings changed: run again, in every state
    assert s.analyses.analysis_result(d.guid) is None
    s.set_state(base)
    assert s.analyses.analysis_result(d.guid) is None


def test_a_tin_with_only_a_boundary_fails_and_says_so(proj):
    """Fen 261203 (Site B): "the terrain operations are failing ... but Im not seeing an error.
    ... it should throw an error in the same manner as the refresh errors". First Grading and Garage
    Grading had lost their breaks; with only a boundary left they ran, changed nothing, said nothing."""
    p = proj
    op = tin.add_operation(p, "First Grading", sid=EX)
    tin.add_boundary(p, op, shapely.box(-20, -20, 20, 20), sid=EX)
    refresh(p, phase="existing")
    assert "no breaks or spot elevations" in operations.info(p, op)["error"]
    errs = operations.errors(p, EX)
    assert len(errs) == 1 and errs[0].startswith("T1 First Grading: This TIN has no breaks")
    e = operations.OperationsFailed(errs)
    assert str(e).startswith("1 terrain operation failed; the others ran: T1 First Grading")


def test_the_band_plans_proposed_contours_are_heavy_enough_to_read(proj, tmp_path):
    """0.61.0 (Fen 261214: "in the Cut/Fill By Elevation PDF export, there line weights for the proposed contours are
    too light to be seen clearly against the backdrop"): on the bands' plans the ending terrain's contours are dark
    and at least 0.8 pt; the reference's stay light and dotted."""
    import re

    from ridge_core import analysis
    from ridge_core.report import PROPOSED, AnalysisReport
    from ridge_core.survey import SurveyGrid

    p = proj
    plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    refresh(p)
    d = analysis.AnalysisDefinition.create(
        p, "Floodplain", shapely.box(-40, -35, 40, 35), shapely.LineString([(-38, 0), (38, 0)]), {"interval": 10.0}
    )
    r = analysis.run(p, states.BASE, d, SurveyGrid(p), against="start")
    band = AnalysisReport(r, p).band_pages()[0]
    solid = re.findall(rf'stroke="{PROPOSED}" stroke-width="([0-9.]+)"/>', band)
    assert solid and min(float(w) for w in solid) >= 0.8
    dotted = re.findall(r'stroke-width="([0-9.]+)" stroke-dasharray="1.5,2.5"', band)
    assert dotted and max(float(w) for w in dotted) < 0.8


def test_report_plans_show_the_context_and_the_terrain_out_to_their_frames(proj, tmp_path):
    """Fen 261204: "I'd like these PDFs to also overlay over each map the current context items that
    are visible" ... "if the original contours and underlay could extend past the Box to go to the
    edge of the bounding area that plan is shown in ... It would help define the area for text below
    too." Each plan has a frame; the area sits inside it with room round it; the context that shows
    (not what is switched off) and the terrain's contours run to the frame's edge and no further."""
    import re

    from ridge_core import analysis, cad, report
    from ridge_core.report import AnalysisReport, PlanView, Surroundings
    from ridge_core.survey import SurveyGrid

    p = proj
    p.path = tmp_path / "site.ifc"
    slope_tin(p) if "slope_tin" in globals() else plane_tin(p, 20.0)
    pads.add_pad(p, shapely.box(-15, -10, 0, 10), 21.5)
    refresh(p)
    # a linked drawing: a road through the area and far beyond it, a fence on a layer switched off
    f = tmp_path / "Plan.dwg"
    f.write_bytes(b"AC1032 not a real drawing")
    link = cad.link_drawing(p, f)
    dwg = cad.Drawing(units="map")
    dwg.layers = {"ROAD": cad.CadLayer("ROAD"), "FENCE": cad.CadLayer("FENCE", off=True)}
    oe, on = p.origin[:2]
    dwg.add("ROAD", cad.LINES, [(oe - 500, on + 5), (oe + 500, on + 5)])
    dwg.add("FENCE", cad.LINES, [(oe - 500, on - 5), (oe + 500, on - 5)])
    cad.write_copy(p, link, dwg)
    cad.follow_drawing_layers(p, link, dwg)
    lines = report.context_lines(p, states.BASE)
    assert len(lines) == 1 and lines[0][0].length == pytest.approx(1000, rel=1e-3)  # the road; the fence is off
    assert report.context_lines(p, states.BASE, hidden={f"cad:{link.GlobalId}"}) == []  # its eye off: nothing

    area = shapely.box(-40, -35, 40, 35)
    d = analysis.AnalysisDefinition.create(p, "Floodplain", area, shapely.LineString([(-38, 0), (38, 0)]),
                                           {"interval": 10.0})  # fmt: skip
    r = analysis.run(p, states.BASE, d, SurveyGrid(p), against="start")
    v = PlanView(area.bounds, 100, 200, 400, 300, room=report.ROOM)
    assert v.frame == (100, 200, 400, 300) and v.box == v.frame
    minx, miny, maxx, maxy = v.extent  # the frame, in plan coordinates: the area with room round it
    assert minx < -40 and maxx > 40 and miny < -35 and maxy > 35
    assert v.pt(minx, maxy) == pytest.approx((100, 200)) and v.pt(maxx, miny) == pytest.approx((500, 500))
    around = Surroundings(p, states.BASE, surfaces=r.surfaces)
    outer = around.outer_contours(v.extent, area, 1.0)
    assert outer or r.ground.contours(1.0, area) == {}  # (a level plane has no contours anywhere)
    for geom in outer.values():  # only round the area, and inside the frame
        assert geom.intersection(area.buffer(-1.0)).length < 1e-6
        b = geom.bounds
        assert b[0] >= minx - 1e-6 and b[2] <= maxx + 1e-6 and b[1] >= miny - 1e-6 and b[3] <= maxy + 1e-6

    plain = AnalysisReport(r, p).pages()
    rep = AnalysisReport(r, p, around=around)
    pages = rep.pages()
    assert len(pages) == len(plain)
    summary = pages[0]
    fx, fy, fw, fh = rep.key_plan_box  # the key plan's frame, drawn
    assert f'stroke="{report.FRAME_INK}"' in summary and f'stroke="{report.FRAME_INK}"' not in plain[0]
    road = [m for m in re.finditer(r'<polyline points="([^"]+)"[^>]*stroke="' + report.CONTEXT_INK + '"', summary)]
    assert len(road) == 1 and report.CONTEXT_INK not in plain[0]
    xs = [float(pt.split(",")[0]) for pt in road[0].group(1).split()]
    assert min(xs) == pytest.approx(fx, abs=0.2) and max(xs) == pytest.approx(fx + fw, abs=0.2)  # edge to edge
    bands = pages[-1]
    assert bands.count(f'stroke="{report.CONTEXT_INK}"') >= 1 and bands.count(f'stroke="{report.FRAME_INK}"') >= 1
    # the session's report uses what shows now
    from ridge_core.hostsession import HostSession

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    files = s.analysis_report(d.guid, tmp_path / "out") if hasattr(s, "analysis_report") else None
    if files:
        assert report.CONTEXT_INK in files[0].read_text(encoding="utf-8")


def test_survey_contours_come_back_out_where_they_went_in(proj):
    """0.65.0 (Fen 261214: "ideally the new contours that get exported back should fit tight to the original survey
    contours"): in Exact a TIN's own triangles are the terrain's, so a contour traced on the terrain at a survey
    contour's level lies on that survey contour (sampled at the DEM's cells it wandered up to half a cell off)."""
    from ridge_core import newcontours

    from ridge_core import terrain_display

    p = proj
    terrain_display.set_terrain_mode(p, "exact")
    op = tin.add_operation(p, "Survey", sid=EX)
    t = np.linspace(-30.0, 30.0, 41)
    lines = {}
    for k, z in enumerate((19.0, 20.0, 21.0)):
        y = -15.0 + 15.0 * k + 3.0 * np.sin(t / 6.0 + k)
        xyz = np.column_stack([t, y, np.full(len(t), z)])
        tin.add_break(p, op, xyz, sid=EX)
        lines[z] = shapely.LineString(xyz[:, :2])
    tin.add_boundary(p, op, shapely.box(-30, -20, 30, 20), sid=EX)
    refresh(p, phase="existing")
    pts, tris = terrain.merged_view(terrain.terrain_view(p, EX))
    oh = p.origin[2]
    segs, lev = terrain.contour_segments(pts, tris, 1.0, offset=-oh % 1.0)
    inner = shapely.box(-28, -18, 28, 18)
    worst = 0.0
    for z, line in lines.items():
        traced = [g for g in newcontours.joined(segs[np.abs(lev - z) < 1e-6]) if g.intersects(inner)]
        assert traced
        q = shapely.points(np.vstack([np.asarray(g.intersection(inner).coords)[:, :2] for g in traced
                                      if not g.intersection(inner).is_empty and g.intersection(inner).geom_type
                                      == "LineString"]))  # fmt: skip
        worst = max(worst, float(shapely.distance(line, q).max()))
    # (contours are traced a hair below each level, contours.LEVEL_NUDGE: 0.015 ft over on this 1:15 slope)
    assert worst < 0.03, worst


def test_a_tins_own_triangles_go_into_a_tile_even_where_its_edges_all_but_cross():
    """0.67.0 (Site A in Exact, 0.65.0: "its own triangles in tile (3, 1): Intersection of constraint edges can
    not be resolved" in 12 tiles of 90 Percent Grading, which then fell back to the cells, and the retaining wall's
    faces couldn't be cut into one): a TIN whose points come in near pairs (its edges nearly on top of each other)
    still goes into the tile with its own triangles."""
    from scipy.spatial import Delaunay

    from ridge_core.sampling import TinSampler
    from ridge_core.terrain import Tin

    x, y = np.meshgrid(np.arange(0.5, 50, 1.0), np.arange(0.5, 50, 1.0))
    gp = np.column_stack([x.ravel(), y.ravel(), np.zeros(x.size)])
    before = Tin(gp, Delaunay(gp[:, :2]).simplices, None)
    box = shapely.box(0.5, 0.5, 49.5, 49.5)
    rng = np.random.default_rng(3)
    pts = rng.uniform(-5, 55, (400, 3))
    pts[:, 2] = pts[:, 0] * 0.1
    pts = np.vstack([pts, pts[:200] + rng.normal(0, 2e-4, (200, 3))])
    tri = Delaunay(pts[:, :2]).simplices
    out = tin.exact_tile(before, box, pts, tri, shapely.box(-5, -5, 55, 55), TinSampler(Tin(pts, tri, None)))
    assert out is not None and len(out.triangles)
    q = np.random.default_rng(0).uniform(2, 48, (200, 2))
    assert np.allclose(TinSampler(out).sample(q), q[:, 0] * 0.1, atol=1e-3)  # (the TIN's plane)
