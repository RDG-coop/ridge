"""Hardscape (0.12, docs/briefs: design-hardscape): Linear and Area paving with IFC material layers,
its top on the finished grade plus an offset, real volumes, and the ground dug out for it."""

import ifcopenshell.util.element
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import grading, hardscape, profiles, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.sampling import GradeSampler

TILE = 50.0


def _flat(z0=300.0, slope=0.0):
    """A 2 ft DEM 400 × 300 ft at z0, rising slope ft per ft to the east."""
    rows, cols, cell = 150, 200, 2.0
    jj, ii = np.meshgrid(np.arange(cols), np.arange(rows))
    x = (jj - cols / 2) * cell + cell / 2
    z = z0 + slope * x
    gt = (ORIGIN[0] - cols * cell / 2, cell, 0.0, ORIGIN[1] + rows * cell / 2, 0.0, -cell)
    return z, gt


@pytest.fixture
def flat():
    z, gt = _flat()
    p = RidgeProject.create("Hardscape", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    return p


def test_an_area_patio_on_flat_ground_has_exact_volumes(flat):
    """A 20 × 10 ft patio, pavers 2 3/8" on sand 1" on gravel 6": each layer's volume is its area
    times its thickness, and the top is the ground (offset 0)."""
    p = flat
    el = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    assert el.is_a("IfcPavement") and el.Name == "Patio" and hardscape.tag_of(el) == "H1"
    assert hardscape.layers(p, el) == [pytest.approx(("Pavers", 2.375)), ("Bedding sand", 1.0), ("Gravel base", 6.0)]
    lset = ifcopenshell.util.element.get_material(el, should_skip_usage=True)
    assert lset.is_a("IfcMaterialLayerSet") and len(lset.MaterialLayers) == 3  # IFC's own layers (Fen 261123)
    ss = hardscape.solids(p, el, states.BASE)
    assert [s.material for s in ss] == ["Pavers", "Bedding sand", "Gravel base"]
    for s, inches in zip(ss, (2.375, 1.0, 6.0)):
        assert s.area == pytest.approx(200.0) and s.volume == pytest.approx(200.0 * inches / 12.0)
        assert _closed_volume(s) == pytest.approx(s.volume, rel=1e-6)  # a closed solid, facing out
    assert ss[0].verts[:, 2].max() == pytest.approx(0.0, abs=1e-6)  # flush with the ground (local z)
    assert ss[-1].verts[:, 2].min() == pytest.approx(-(2.375 + 1 + 6) / 12.0, abs=1e-6)
    assert hardscape.excavation(p, el, states.BASE) == pytest.approx(200.0 * 9.375 / 12.0)


def test_an_offset_road_stands_above_the_grade_and_digs_out_less(flat):
    """Fen's example: a 6" asphalt road with a 1" offset stands 1" above, 5" below."""
    p = flat
    el = hardscape.add(p, hardscape.LINEAR, "Road", coords=[(0, 0, 0), (100, 0, 0)], Width=12.0, Offset=1.0,
                       layers_in=[("Asphalt", 6.0)])  # fmt: skip
    [s] = hardscape.solids(p, el, states.BASE)
    assert s.verts[:, 2].max() == pytest.approx(1 / 12.0, abs=1e-6)
    assert s.verts[:, 2].min() == pytest.approx(-5 / 12.0, abs=1e-6)
    assert s.area == pytest.approx(1200.0) and s.volume == pytest.approx(600.0)
    assert hardscape.excavation(p, el, states.BASE) == pytest.approx(1200 * 5 / 12.0)
    hardscape.edit(p, el, CutTerrain=False)
    assert hardscape.excavation(p, el, states.BASE) == 0.0


def test_on_a_slope_the_top_follows_the_ground():
    z, gt = _flat(slope=0.1)
    p = RidgeProject.create("Slope", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    el = hardscape.add(p, hardscape.LINEAR, "Path", coords=[(-40, 5, 0), (40, 5, 0)], Width=4.0)
    [top, _base] = hardscape.solids(p, el, states.BASE)
    g = GradeSampler(p).sample(top.verts[: len(top.verts) // 2, :2])
    assert np.allclose(top.verts[: len(top.verts) // 2, 2], g, atol=1e-6)
    assert np.ptp(g) > 7.0  # it climbs with the ground (80 ft at 10%)


def test_a_linears_hardscape_takes_its_cross_section_width_by_station(flat):
    """Fen 261123: the width is the cross-section's, so it changes at the stations by default."""
    from ridge_core import stations

    p = flat
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (60.0, 0.0, 0.0)], name="Path",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))
    assert hardscape.elements(p, states.BASE) == [hs]  # Base content (it has a shape: its Reference line)
    a0 = hardscape.footprint(p, hs, states.BASE).area
    assert a0 == pytest.approx(120 * 6.0, rel=0.02)  # the cross-section's 6 ft all the way
    profiles.save(p, profiles.Profile("Base 6'", 6.0, 3.0, 3.0))
    profiles.save(p, profiles.Profile("Wide", 10.0, 3.0, 3.0))
    lin, _k = stations.add(p, lin, states.BASE, station=40.0, section="Base 6'")
    lin, _k = stations.add(p, lin, states.BASE, station=80.0, section="Wide")
    a1 = hardscape.footprint(p, hs, states.BASE).area
    assert a1 > a0 * 1.1  # wider past the station
    hardscape.edit(p, hs, Width=4.0)  # or a number of its own
    assert hardscape.footprint(p, hs, states.BASE).area == pytest.approx(120 * 4.0, rel=0.01)


def test_in_an_iteration_a_change_is_a_copy_with_the_same_id(flat):
    p = flat
    el = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    it = states.create_state(p, "Iteration 1")
    copy = hardscape.edit(p, el, it, layers_in=[("Concrete", 4.0)])
    assert copy != el and hardscape.tag_of(copy) == "H1"
    assert hardscape.elements(p, it) == [copy] and hardscape.elements(p, states.BASE) == [el]
    assert hardscape.layers(p, el)[0][0] == "Pavers" and hardscape.layers(p, copy) == [("Concrete", 4.0)]
    assert hardscape.solids(p, copy, it)[0].volume == pytest.approx(200 * 4 / 12.0)


def test_refresh_writes_a_body_other_viewers_show(flat, tmp_path):
    """The Base element's Body: one closed solid per layer, styled by its material; its outline
    as FootPrint. Valid against the schema."""
    import ifcopenshell
    import ifcopenshell.validate

    from ridge_core.refresh import refresh

    p = flat
    el = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    refresh(p)
    reps = {r.RepresentationIdentifier: r for r in el.Representation.Representations}
    assert {"Axis", "Body", "FootPrint"} <= set(reps)
    assert len(reps["Body"].Items) == 3 and all(i.Closed for i in reps["Body"].Items)
    assert all(i.StyledByItem for i in reps["Body"].Items)
    path = p.save(tmp_path / "h.ifc")
    lines = []

    class Log:
        def error(self, msg, *a, **k):
            lines.append(str(msg))

        warning = info = debug = error

    ifcopenshell.validate.validate(ifcopenshell.open(str(path)), Log(), express_rules=True)
    assert not lines, lines[:5]


def test_a_problem_is_said_in_plain_words(flat):
    p = flat
    el = hardscape.add(p, hardscape.LINEAR, "Path", follows="L9")
    with pytest.raises(hardscape.HardscapeError, match="L9"):
        hardscape.solids(p, el, states.BASE)
    assert hardscape.summary(p, el, states.BASE).startswith("Problem: It follows L9")
    with pytest.raises(hardscape.HardscapeError):
        hardscape.add(p, "Wall", "x", coords=[(0, 0), (1, 0)])


def _closed_volume(s):
    """The volume a closed mesh holds (divergence theorem): wrong if it isn't closed or faces in."""
    a, b, c = s.verts[s.tris[:, 0]], s.verts[s.tris[:, 1]], s.verts[s.tris[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def test_every_shape_as_a_polygon():
    """(the strips: centred, left, right)"""
    line = shapely.LineString([(0, 0), (10, 0)])
    assert hardscape._strip(line, 2, "centre").bounds == pytest.approx((0, -1, 10, 1))
    assert hardscape._strip(line, 2, "left").bounds == pytest.approx((0, 0, 10, 2))
    assert hardscape._strip(line, 2, "right").bounds == pytest.approx((0, -2, 10, 0))


def test_the_dig_out_is_in_the_earthworks(flat):
    from ridge_core import earthworks

    p = flat
    hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    rows = earthworks.summary(p, states.BASE)
    [row] = [r for r in rows if r["name"].startswith("Patio")]
    assert row["cut"] == pytest.approx(200 * 9.375 / 12.0) and row["fill"] == 0.0


def test_the_panel_shows_its_settings_and_layers(flat):
    from ridge_core import panel
    from ridge_core.hardscapeservice import HardscapeService

    p = flat
    el = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    [it] = panel.hardscape_items(p, states.BASE)
    assert (it.name, it.tag, it.kind, it.info) == ("Patio", "H1", "Area", "Area")
    v = panel.hardscape_options(p, states.BASE, el.GlobalId)
    keys = [f.key for f, _v in v.fields]
    assert "Width" not in keys and "Side" not in keys  # (an Area fills its outline)
    vals = {f.key: val for f, val in v.fields}
    assert "Layer1" not in vals and vals["CutTerrain"] is True  # (0.43: its layers said, edited in Lib)
    assert v.lines[0].startswith("Its own layers: Pavers") and "6 in" in v.lines[0]
    assert "sq ft" in v.lines[-1] and "yd³" in v.lines[-1]

    class S:  # (a stand-in for the session: 0.105.4, hardscape its service)
        project, sid, ifc_dirty = p, states.BASE, False

        def _element(self, guid):
            return p.model.by_guid(guid)

    s = S()
    s.hardscape = HardscapeService(s)
    s.hardscape.set_hardscape_option(el.GlobalId, "Layer2", panel.NO_LAYER)  # a layer taken out
    assert [m for m, _t in hardscape.layers(p, el)] == ["Pavers", "Gravel base"]
    s.hardscape.set_hardscape_option(el.GlobalId, "Layer2Thickness", 8.0)
    assert hardscape.layers(p, el)[1] == ("Gravel base", pytest.approx(8.0))
    s.hardscape.set_hardscape_option(el.GlobalId, "Offset", "0.5")
    assert hardscape.params(el)["Offset"] == 0.5 and s.ifc_dirty


def test_hardscape_following_a_linear_projected_to_the_terrain(flat):
    """Fen 261125 (0.17.0): saving in QGIS failed with "'GradeSampler' object is not callable": the
    Refresh rebuilds hardscape, and a Linear set to Project to terrain needs the ground as a
    function, not the sampler."""
    p = flat
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (60.0, 0.0, 0.0)], name="Path", ZMode="project",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))
    assert hardscape.footprint(p, hs, states.BASE).area == pytest.approx(120 * 6.0, rel=0.02)
    assert hardscape.write_bodies(p) is not None
    assert hardscape.summary(p, hs, states.BASE)
    assert hardscape.length_of(p, hs, states.BASE) == pytest.approx(120.0, rel=0.01)


def test_raised_hardscape_reaches_the_ground_with_no_gap(flat):
    """Fen 261125: "if I make an offset vertically, a gap forms" (10" up, 7" of layers): the base
    goes down to the ground, so the hardscape stands on it."""
    p = flat
    el = hardscape.add(p, hardscape.LINEAR, "Raised", coords=[(0, 0, 0), (100, 0, 0)], Width=12.0, Offset=10.0,
                       layers_in=[("Stone dust", 3.0), ("Gravel base", 4.0)])  # fmt: skip
    top, base = hardscape.solids(p, el, states.BASE)
    assert top.verts[:, 2].max() == pytest.approx(10 / 12.0, abs=1e-6)
    assert base.verts[:, 2].min() == pytest.approx(0.0, abs=1e-6)  # on the ground, no gap
    assert base.volume == pytest.approx(1200 * 7 / 12.0, rel=1e-3)


def test_a_linear_hardscapes_own_stations_change_its_width_and_height(flat):
    """Fen 261125: "there was no system to have stations for hardscape": at a station a Linear
    hardscape takes a width and an offset of its own, blending to the next and holding past the last."""
    from ridge_core.hardscapeservice import HardscapeService

    class S:  # (a stand-in for the session: 0.105.4, hardscape its service)
        project, sid, ifc_dirty = flat, states.BASE, False

        def _element(self, guid):
            return flat.model.by_guid(guid)

        def item_hidden(self, *a):
            return False

    p = flat
    el = hardscape.add(p, hardscape.LINEAR, "Path", coords=[(0, 0, 0), (100, 0, 0)], Width=4.0,
                       layers_in=[("Asphalt", 6.0)])  # fmt: skip
    s = S()
    s.hardscape = HardscapeService(s)
    guid, k1 = s.hardscape.add_hardscape_station(el.GlobalId, 0.0)
    guid = s.hardscape.set_hardscape_station(guid, k1, "width", 4.0)
    guid, k2 = s.hardscape.add_hardscape_station(guid, 50.0)
    guid = s.hardscape.set_hardscape_station(guid, k2, "width", 12.0)
    guid = s.hardscape.set_hardscape_station(guid, k2, "offset", 6.0)
    el = p.model.by_guid(guid)
    poly = hardscape.footprint(p, el, states.BASE)
    assert poly.area == pytest.approx(50 * (4 + 12) / 2 + 50 * 12, rel=0.02)  # widening, then held
    [sol] = hardscape.solids(p, el, states.BASE)
    top_at = lambda x: sol.verts[np.isclose(sol.verts[:, 0], x, atol=1.1)][:, 2].max()  # noqa: E731
    assert top_at(0.0) == pytest.approx(0.0, abs=0.01) and top_at(75.0) == pytest.approx(0.5, abs=0.01)
    items = s.hardscape.hardscape_station_items(guid)
    assert [it.name for it in items] == ["0.00 ft", "50.00 ft"] and "12.00 ft wide" in items[1].info
    guid = s.hardscape.remove_hardscape_station(guid, k1)
    assert len(hardscape.stations(p.model.by_guid(guid))) == 1 and s.hardscape.hardscape_pending


def test_a_hardscapes_body_is_written_only_when_it_changed(flat):
    """0.50 (review 261211, Site A): every Refresh made each hardscape's Body and FootPrint again (new entity
    numbers each time, the file four entities bigger, the model counted as changed). The same key: nothing touched;
    changed, it is written again."""
    from ridge_core import pset_cache

    p = flat
    el = hardscape.add(
        p, hardscape.AREA, "Terrace", coords=[(0, 0, 0), (20, 0, 0), (20, 10, 0), (0, 10, 0), (0, 0, 0)]
    )
    assert hardscape.write_bodies(p) == 1
    ids, writes = {e.id() for e in p.model}, pset_cache.writes(p.model)
    assert hardscape.write_bodies(p) == 0  # (0.51: how many were written)
    assert {e.id() for e in p.model} == ids and pset_cache.writes(p.model) == writes
    el = hardscape.edit(p, el, states.BASE, coords=[(0, 0, 0), (30, 0, 0), (30, 10, 0), (0, 10, 0), (0, 0, 0)])
    assert hardscape.write_bodies(p) == 1
    assert {e.id() for e in p.model} != ids


def test_contours_show_over_hardscape(flat):
    """0.58.0 (Fen 261213): "Ideally contours would show above hardscape, so we can see how the hardscape interacts
    with the contours and terrain." Inside a hardscape's outline a contour is raised above its top (its offset and a
    margin); outside it, not at all; the key changes when the hardscape does."""
    p = flat
    el = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)], Offset=2.0)
    lift, key = hardscape.contour_lift(p, states.BASE, [(5.0, 5.0), (30.0, 5.0)])
    assert lift[0] == pytest.approx(2.0 / 12.0 + hardscape.CONTOURS_OVER_FT) and lift[1] == 0.0
    [top] = hardscape.solids(p, el, states.BASE)[:1]
    assert lift[0] > top.verts[:, 2].max()  # (above the top: seen)
    hardscape.edit(p, el, Offset=4.0)
    assert hardscape.contour_lift(p, states.BASE, [(5.0, 5.0)])[1] != key


def test_paving_along_an_alignment_creases_where_its_grade_changes(flat):
    """0.62.0 (Fen 261214: "when the slopes along an alignment [change], there is a crease in the hardscape ... I want
    the crease to show, so landings become visualized"): a path climbing to a landing: its paving has a line of points
    straight across it where the grade changes, and no triangle of its top reaches across that line (the paving's
    grid of points smeared the break over the triangles round it)."""
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-40.0, 0.0, 0.0), (0.0, 0.0, 4.0), (40.0, 0.0, 4.0)], name="Ramp", ZMode="keep",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Ramp paving", follows=grading.tag_of(lin))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    breaks = hardscape.grade_breaks(p, hs, states.BASE, grade, hardscape.footprint(p, hs, states.BASE, grade))
    assert len(breaks) == 1 and abs(breaks[0].centroid.x) < 0.01  # (the landing's start, not the even stretches)
    top = hardscape.solids(p, hs, states.BASE, grade)[0]
    v, f = top.verts, top.tris
    up = v[:, 2] > np.median(v[:, 2]) - 10  # (every point; the top's triangles are those facing up)
    tv = v[f]
    nz = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])[:, 2]
    tops = tv[nz > 1e-9]
    across = (tops[:, :, 0].min(axis=1) < -0.01) & (tops[:, :, 0].max(axis=1) > 0.01)
    assert not across.any() and up.any()
    on_line = v[np.abs(v[:, 0]) < 1e-6]
    assert len(on_line) >= 4  # (a line of points across it there)


def _top_faces(solid):
    v, f = solid.verts, solid.tris
    tv = v[f]
    nz = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])[:, 2]
    return tv[nz > 1e-9]


def test_paving_on_an_alignment_is_panels_from_its_design(flat):
    """0.64.0 (Fen 261214: "mesh panels oriented across the hardscape over regular increments along the alignment
    ... Rather than try to 'fix' contour issues, I'd rather have the underlying geometry of the hardscape be well
    formed"): paving on a straight Alignment at one grade is its outline and a row across at each end, no grid of
    points; its top is the Alignment's own design, not the terrain's triangles."""
    from ridge_core import grading as g
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-40.0, 0.0, 0.0), (40.0, 0.0, 4.0)], name="Path", ZMode="keep",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    top = hardscape.solids(p, hs, states.BASE, grade)[0]
    faces = _top_faces(top)
    pts = np.unique(faces.reshape(-1, 3).round(6), axis=0)
    assert len(pts) <= 8, len(pts)  # (Site A; a grid every 2 ft put ~120 points here)
    design = g.Design(p, lin, grade.sample)
    want = design.base_z(pts[:, :2]) + 0.0
    assert np.abs(pts[:, 2] - want).max() < 1e-6


def test_paving_panels_follow_a_curve_within_a_quarter_inch_and_the_longest_panel(flat):
    """0.64.0 (Fen 261215: "On a long straight run there may just be one panel, whereas on a curve there would be
    more ... Defaulting to 2ft is fine, but I like this responsive idea"): rows along a curve as often as keep each
    panel within 1/4" of the true line, few on the straight; with Longest paving panel, none further apart."""
    from ridge_core import grading as g
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 60.0, 0.0)], name="Bend", ZMode="keep",
                             Fillet=20.0, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    design = g.Design(p, lin, grade.sample)
    tol = hardscape.PANEL_TOL_IN / 12.0
    rows = hardscape.panel_rows(design, tol, 0.0, (), 0.25)
    line = design.arm.line
    straight = [d for d in rows if d < 39.0 or d > line.length - 39.0]
    assert len(straight) <= 4, straight  # (its ends and where the curve starts and ends)
    on_curve = [d for d in rows if 41.0 < d < line.length - 41.0]
    assert len(on_curve) >= 4
    dense = np.linspace(0.0, line.length, 2000)
    xy = shapely.get_coordinates(shapely.line_interpolate_point(line, dense))
    chords = shapely.LineString(shapely.get_coordinates(shapely.line_interpolate_point(line, rows)))
    assert float(shapely.distance(chords, shapely.points(xy)).max()) <= tol + 1e-6
    capped = hardscape.panel_rows(design, tol, 2.0, (), 0.25)
    assert max(np.diff(capped)) <= 2.0 + 1e-6
    el = grading.edit(p, lin, states.BASE, LongestPanel=2.0)
    assert grading.params(el)["LongestPanel"] == 2.0


def test_a_spot_on_paving_reads_the_design_it_follows(flat):
    """0.64.0: a spot on paving that follows an Alignment reads that Alignment's design there (what its panels are
    laid on), not the terrain's triangles."""
    from ridge_core import grading as g
    from ridge_core import spots
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-40.0, 0.0, 0.0), (40.0, 0.0, 4.0)], name="Path", ZMode="keep",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    want = float(g.Design(p, lin, grade.sample).base_z(np.array([(7.3, 1.1)]))[0])
    assert abs(spots.top_at(p, states.BASE, (7.3, 1.1), grade) - want) < 1e-6


def test_paving_round_a_tight_curve_has_no_holes(flat):
    """0.67.0 (Fen 261215: "in materials preview vs wireframe the hardscape mesh isn't well formed, on the long run it
    looks like its missing a surface"): round a curve tighter than half the path's width its rows cross on the
    inside; the triangulation took the strips between crossings for holes. Its top covers all of its outline."""
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-40.0, 0.0, 0.0), (0.0, 0.0, 1.0), (-5.0, 30.0, 2.0), (30.0, 40.0, 2.5)],
                             name="Bend", ZMode="keep", Fillet=2.0,
                             profile=profiles.Profile("Path 16'", 16.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Bend paving", follows=grading.tag_of(lin))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    poly = hardscape.footprint(p, hs, states.BASE, grade)
    faces = _top_faces(hardscape.solids(p, hs, states.BASE, grade)[0])
    a, b = faces[:, 1, :2] - faces[:, 0, :2], faces[:, 2, :2] - faces[:, 0, :2]
    area = float(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2.0)
    assert area == pytest.approx(poly.area, rel=0.01)  # (0.66.0: 82%)
    parts = list(poly.geoms) if hasattr(poly, "geoms") else [poly]
    assert all(hardscape.design_mesh(p, hs, states.BASE, grade, q, hardscape.params(hs)) is not None for q in parts)


def test_panel_lines_only_where_the_grade_changes_not_round_a_curve(flat):
    """0.72.0 (Fen 261215: "the panel lines are very complex and all over the place, they should really be breaking
    only where stations change the slope"): round a fillet at one grade no panel line is drawn (its mesh still keeps
    rows there, to follow the curve); where the grade changes, one is."""
    from ridge_core import grading as g
    from ridge_core.refresh import refresh

    p = flat
    lin = grading.add_linear(p, [(-60.0, 0.0, 0.0), (0.0, 0.0, 3.0), (0.0, 60.0, 0.0)], name="Bend", ZMode="keep",
                             Fillet=20.0, profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Bend paving", follows=grading.tag_of(lin))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    design = g.Design(p, lin, grade.sample)
    tol = hardscape.PANEL_TOL_IN / 12.0
    seams = hardscape.seam_rows(design, tol, 0.0, (), 0.25)
    rows = hardscape.panel_rows(design, tol, 0.0, (), 0.25)
    assert len(rows) > len(seams) + 3  # (the mesh's rows round the curve; no seams there)
    line = design.arm.line
    s = np.linspace(0.0, line.length, 400)
    z = design.base_z(shapely.get_coordinates(shapely.line_interpolate_point(line, s)))
    gr = np.diff(z) / np.diff(s)
    for a in seams[1:-1]:  # (each seam where the grade changes)
        i = int(np.argmin(np.abs(s[:-1] - a)))
        lo, hi = max(i - 8, 0), min(i + 8, len(gr) - 1)
        assert abs(gr[hi] - gr[lo]) > 1e-3, a
    drawn = hardscape.panel_lines(p, hs, states.BASE, grade)
    assert 1 <= len(drawn) <= len(seams) + 2


def test_paving_on_an_area_with_a_spot_inside_is_a_few_clean_facets(flat):
    """0.72.0 (Fen 261215, the court: "the complex triangulation throughout the hardscape. What do we need to do to
    make these simple and well formed?"): a 60 ft square Area with one spot inside is its corners and the spot, a
    pyramid of a few facets, not 1,200 small triangles; its seams are those facets' creases."""
    from ridge_core import grading as g
    from ridge_core.hostsession import HostSession
    from ridge_core.refresh import refresh

    p = flat
    area = grading.add_area(p, shapely.box(0, 0, 60, 60), 5.0)
    s = HostSession()
    s.project, s.sid = p, states.BASE
    s.add_area_inside(area.GlobalId, "spot", [[30.0, 30.0]], 1.0)
    hs = hardscape.add(p, hardscape.AREA, "Court paving", follows=grading.tag_of(p.model.by_guid(area.GlobalId)))
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    part = hardscape.footprint(p, hs, states.BASE, grade)
    got = hardscape.design_mesh(p, hs, states.BASE, grade, part, hardscape.params(hs))
    assert got is not None
    xy, tris, _border, _top = got
    assert len(tris) <= 12, len(tris)  # (four facets from the corners to the spot, and the outline's own points)
    design = g.Design(p, p.model.by_guid(area.GlobalId), grade.sample)
    assert design.base_z(np.array([[30.0, 30.0]]))[0] == pytest.approx(design.base_z(np.array([[1.0, 1.0]]))[0] + 1.0,
                                                                      abs=0.05)  # fmt: skip
    seams = hardscape.panel_lines(p, hs, states.BASE, grade)
    assert 2 <= len(seams) <= 4  # (the pyramid's creases from the spot to the corners)


def test_a_paving_whose_alignment_is_not_in_the_state_says_so_on_its_row(flat):
    """0.105.25 (Fen 261222, Site E: "While Alignment paving's outline, to keep context beneath it: HardscapeError:
    It follows L1, which isn't in this state", in the log at every redraw). A paving that follows an Alignment taken
    out of the design state shown says so on its own row and at the top of its settings, with what to do; where
    context is kept beneath the design it covers nothing, without a word in the log."""
    from ridge_core import beneath, log, operations, panel

    p = flat
    lin = grading.add_linear(p, [(-40.0, 0.0, 0.0), (40.0, 0.0, 4.0)], name="Path", ZMode="keep",
                             profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    hs = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(lin))
    assert hardscape.lost(p, hs, states.BASE) == ""
    row = next(i for i in panel.hardscape_items(p, states.BASE) if i.id == hs.GlobalId)
    assert not row.error
    it = states.create_state(p, "Without the path", parent=states.BASE)
    operations.remove(p, lin, it)
    said = hardscape.lost(p, hs, it)
    assert said.startswith(f"It follows {grading.tag_of(lin)}, which isn't in this design state")
    row = next(i for i in panel.hardscape_items(p, it) if i.id == hs.GlobalId)
    assert row.error == said and panel.hardscape_options(p, it, hs.GlobalId).lines[0] == f"⚠ {said}"
    before = len(log.recent()) if hasattr(log, "recent") else None
    beneath.cover(p, it)  # (nothing raised, nothing said)
    assert before is None or len(log.recent()) == before
    assert hardscape.lost(p, hs, states.BASE) == ""
