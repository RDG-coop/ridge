"""0.89.0: the comparison of two terrains reads every DEM cell whatever the mesh (issue #68)."""

import numpy as np
import pytest
import shapely
from sitecoords import E, N  # (the test site, by distance from its corner)
from test_zones import DATA, HOUSE, _zoned

from ridge_core import analysis, compare, pads, states
from ridge_core import terrain_display as td
from ridge_core.refresh import refresh
from ridge_core.survey import SurveyGrid

pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")


def test_two_terrains_are_compared_at_every_dem_cell_whatever_the_mesh(tmp_path):
    """Issue #68, found at 0.87.0 when a new project's zones became Quality TIN: the comparison behind the analyses
    by elevation band and the soils' cut by horizon took a tile at the DEM's cells only for a Grid; on a TIN mesh at
    the stored tile's own few points (9 in an area a Grid read hundreds of cells in), each counted as one cell."""
    oe, on, oh = E(810), N(710), 950.0
    pad = shapely.box(HOUSE[0] - oe + 20, HOUSE[1] - on + 20, HOUSE[0] - oe + 80, HOUSE[1] - on + 70)
    area = pad.buffer(60)
    out = {}
    for mesh in ("grid", "quality"):
        (tmp_path / mesh).mkdir()
        p, _ = _zoned(tmp_path / mesh)
        td.set_precision(p, "exact", "project", "mesh", mesh)
        pads.add_pad(p, pad, 925.0 - oh, name="Shed")
        refresh(p)
        grid = SurveyGrid(p)
        parts = compare.depths(p, states.BASE, "start", grid)
        pts = np.vstack([q for q, _d in parts.values()])
        d = np.concatenate([d for _q, d in parts.values()])
        changed = int((d != 0).sum())
        v = compare.volumes(p, states.BASE, "start", grid)
        a = analysis.AnalysisDefinition.create(p, "Bands", area, params={"interval": 2.0})
        r = analysis.run(p, states.BASE, a, grid, against="start")
        out[mesh] = (changed, v, r.grid.totals(), len(r.grid.rows()), pts)
    cg, vg, tg, ng, _ = out["grid"]
    cq, vq, tq, nq, pq = out["quality"]
    assert cq > 0.8 * cg, (cq, cg)  # (as many cells read where the ground changed, not the tile's few points)
    step = compare.cell_size(p)
    assert np.allclose((pq[:, 0] / step[0]) % 1, (pq[0, 0] / step[0]) % 1, atol=1e-3)  # (on the DEM's cells)
    room = max(5.0, 0.01 * (vg["cut"] + vg["fill"]))
    assert vq["cut"] == pytest.approx(vg["cut"], rel=0.05, abs=room), (vq, vg)
    assert vq["fill"] == pytest.approx(vg["fill"], rel=0.05, abs=room), (vq, vg)
    assert tq[0] == pytest.approx(tg[0], rel=0.05, abs=room) and tq[1] == pytest.approx(tg[1], rel=0.05, abs=room)
    assert nq == ng


# ---- paving and the operations that grade over it


def _path_and_court(hold="bends"):
    """A path rising to the east, paved; then a court graded after it over the path's east end, 1 ft lower than the
    path is there. hold: the paving's Where graded over ("bends", as every paving was until 0.105.16 unless Holds
    its ground was ticked; None: as a new paving is, held by a retaining wall)."""
    from test_hardscape import _flat
    from conftest import EPSG, ORIGIN

    from ridge_core import grading, hardscape, profiles, terrain
    from ridge_core.project import RidgeProject

    z, gt = _flat()
    p = RidgeProject.create("Paving", EPSG, *ORIGIN, tile_size=50.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 50.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 50.0)
    path = grading.add_linear(p, [(-40.0, 0.0, 0.0), (40.0, 0.0, 4.0)], name="Path", ZMode="keep",
                              profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    paving = hardscape.add(p, hardscape.LINEAR, "Path paving", follows=grading.tag_of(path))
    if hold is not None:
        paving = hardscape.edit(p, paving, states.BASE, HoldsGround=hold)
    court = grading.add_area(p, shapely.box(30, -20, 70, 20), 2.5, name="Court")  # (the path is 3.5 to 4 ft there)
    return p, path, paving, court


def test_paving_graded_over_by_a_later_operation_says_which_and_by_how_much():
    """Fen 261217 (the crumpled paving by A1 and T3 on Site A): "is there anything that can be done such that one
    hardscape option doesnt interfere with another". Measured there: the path's paving ends up to 0.97 ft above the
    court, which is graded after it. First, said: which operation, over how much of it, how far apart."""
    from ridge_core import pavinghold

    p, path, paving, court = _path_and_court()
    refresh(p)
    c = pavinghold.found(p, states.BASE, paving.GlobalId)
    assert c is not None and c.by == ["Court (A1)"] and not c.held
    assert c.area == pytest.approx(60.0, rel=0.25)  # (6 ft wide, the last 10 ft of it)
    assert c.most == pytest.approx(1.5, abs=0.1) and c.above  # (the path's design 4 ft at its end, the court 2.5)
    text = pavinghold.note(p, states.BASE, paving.GlobalId)
    assert "Court (A1)" in text and "Path (L1)" in text and "1.5 ft" in text and "above" in text
    # in the panel, under its settings
    from ridge_core import panel

    v = panel.hardscape_options(p, states.BASE, paving.GlobalId)
    assert any("Court (A1)" in line for line in v.lines)
    assert any(f.key == pavinghold.KEY for f, _v in v.fields)
    row = next(it for it in panel.hardscape_items(p, states.BASE) if it.id == paving.GlobalId)
    assert "Court (A1)" in row.error  # (its row marked, the note its hover text)
    # kept with the file: said again when it is opened, before anything is graded again
    p.forget(pavinghold.CACHE)
    assert "Court (A1)" in pavinghold.note(p, states.BASE, paving.GlobalId)
    # the court alone, nothing after it: nothing said
    p2, path2, paving2, court2 = _path_and_court()
    from ridge_core import operations

    operations.set_value(p2, court2, states.BASE, "enabled", False)
    refresh(p2)
    assert pavinghold.found(p2, states.BASE, paving2.GlobalId) is None
    assert pavinghold.note(p2, states.BASE, paving2.GlobalId) == ""


def test_paving_that_holds_its_ground_keeps_its_design_and_leaves_a_step():
    """Holds its ground (0.89.0): the ground under the paving is put back to the design it follows after the
    operations later in the list; the paving is whole again, and the step at its edge is said."""
    from ridge_core import grading, hardscape, pavinghold
    from ridge_core.sampling import GradeSampler

    p, path, paving, court = _path_and_court()
    refresh(p)
    inside = np.array([(34.0, 0.0), (38.0, 2.0), (36.0, -2.5)])  # (on the paving, in the court)
    beside = np.array([(36.0, 6.0), (45.0, 0.0), (36.0, -8.0)])  # (on the court, off the paving)
    g = GradeSampler(p, states.BASE)
    assert np.allclose(g.sample(inside), 2.5, atol=1e-6)  # (as it was: the court's)
    hardscape.edit(p, paving, states.BASE, **{pavinghold.KEY: True})
    report = refresh(p)
    assert report  # (the option alone grades the phase again)
    g = GradeSampler(p, states.BASE)
    want = grading.Design(p, path, g.sample).base_z(inside)
    assert np.allclose(g.sample(inside), want, atol=2e-3) and want.min() > 3.5  # (coordinates are stored to 0.001)
    assert np.allclose(g.sample(beside), 2.5, atol=1e-6)  # (the court as it was beside it)
    c = pavinghold.found(p, states.BASE, paving.GlobalId)
    assert c.held and c.by == ["Court (A1)"]
    text = pavinghold.note(p, states.BASE, paving.GlobalId)
    assert "holds" in text and "step" in text and "1.5 ft" in text
    from ridge_core import panel

    assert not next(it for it in panel.hardscape_items(p, states.BASE) if it.id == paving.GlobalId).error
    # its top is the path's own design from end to end
    top = hardscape.solids(p, paving, states.BASE, g)[0]
    on_design = np.isclose(top.verts[:, 2], grading.Design(p, path, g.sample).base_z(top.verts[:, :2]), atol=1e-6)
    assert on_design.sum() >= len(top.verts) // 2  # (its top; the rest are its bottom's)
    # Refresh again: nothing graded, nothing written
    again = refresh(p)
    assert all(r.get("skipped") for r in again["terrain"].values()) if "terrain" in again else True
    # switched off: the court's ground again
    hardscape.edit(p, paving, states.BASE, **{pavinghold.KEY: False})
    refresh(p)
    assert np.allclose(GradeSampler(p, states.BASE).sample(inside), 2.5, atol=1e-6)


def test_an_area_set_to_grid_still_grades_where_the_ground_is_a_tin(tmp_path):
    """Found at 0.89.0 behind issue #68 (Fen 261217: "I want to make sure grid is not being defaulted to anywhere
    ... Please keep an eye for wherever the grid is being used and fix that"): an Area whose own Mesh is Grid
    re-heights the ground's own points. On a Quality TIN those are few: a pad 30 ft square cut 4 ft into the test
    site graded nothing at all, and said nothing."""
    from ridge_core import grading, operations
    from ridge_core.sampling import GradeSampler

    oe, on, oh = E(810), N(710), 950.0
    pad = shapely.box(HOUSE[0] - oe + 20, HOUSE[1] - on + 20, HOUSE[0] - oe + 50, HOUSE[1] - on + 50)
    p, _ = _zoned(tmp_path)
    td.set_precision(p, "exact", "project", "mesh", "quality")
    el = pads.add_pad(p, pad, 925.0 - oh, name="Shed")
    assert grading.params(el)["Mesh"] == "grid"
    refresh(p)
    x0, y0, x1, y1 = pad.buffer(-1.0).bounds
    gx, gy = np.meshgrid(np.arange(x0, x1, 2.0), np.arange(y0, y1, 2.0))
    z = GradeSampler(p, states.BASE).sample(np.column_stack([gx.ravel(), gy.ravel()]))
    assert np.abs(z - (925.0 - oh)).max() < 1e-3, float(np.abs(z - (925.0 - oh)).max())  # (its base, all of it)
    assert "Grid" in (p.op_info.get(el.GlobalId) or {}).get("note", "")  # (and said beside it)
    assert not operations.errors(p, states.BASE)


def test_paving_beside_a_retaining_wall_graded_after_it_holds_its_ground():
    """Fen 261217 (0.89.1, a screenshot of the Pickleball Path's paving still crumpled with Holds its ground on):
    the last operation to move that ground was the retaining wall, graded after the path, and 0.89 never held "a
    retaining wall's own ground". But the wall regrades a wide band beside its faces (77,406 sq ft on Site A) and the
    paving is 4.2 ft from its line: only the wall's faces themselves are its own."""
    from ridge_core import grading, hardscape, pavinghold, profiles
    from ridge_core.sampling import GradeSampler

    p, path, paving, court = _path_and_court()
    grading.edit(p, court, states.BASE, coords=None)  # (the court as it was: east of the path's end)
    g0 = GradeSampler(p, states.BASE)
    zg = float(g0.sample([[0.0, 0.0]])[0])
    high = grading.add_area(p, shapely.box(-30, 12, 20, 30), zg + 3.0, name="Lawn")
    low = grading.add_area(p, shapely.box(-30, -30, 20, -12), zg - 3.0, name="Yard")
    wall = grading.add_linear(p, np.array([[-35.0, 7.0, zg], [25.0, 7.0, zg]]), name="Retain")
    grading.edit(p, wall, states.BASE, Role="wall")
    del profiles
    refresh(p)
    c = pavinghold.found(p, states.BASE, paving.GlobalId)
    assert c is not None and f"Retain ({grading.tag_of(wall)})" in c.by, c  # (named, as any operation is)
    assert not c.wall_by  # (none of it is the wall's own: the paving is 4 ft from its line)
    assert "Retain" in pavinghold.note(p, states.BASE, paving.GlobalId) and "⚠" in pavinghold.note(
        p, states.BASE, paving.GlobalId)  # fmt: skip
    hardscape.edit(p, paving, states.BASE, **{pavinghold.KEY: True})
    refresh(p)
    g = GradeSampler(p, states.BASE)
    on = np.array([(-20.0, 0.0), (0.0, 1.5), (10.0, -2.0)])  # (on the paving, beside the wall, west of the court)
    want = grading.Design(p, path, g.sample).base_z(on)
    assert np.allclose(g.sample(on), want, atol=2e-3), (g.sample(on), want)
    c = pavinghold.found(p, states.BASE, paving.GlobalId)
    assert c.held and not c.wall_by


def test_two_pavings_that_cross_the_later_has_the_ground_and_neither_crumples():
    """0.105.16 (Fen 261222, Site A, a screenshot: paving crumpled where two paths meet; "the 'hardscape' still
    aren't holding their own, they are able to be undermined"). Reproduced: with both holding their ground, the
    earlier path put its design back over the later one's paving, which bent 0.44 ft and said nothing. The later in
    the list has the ground where they overlap; the earlier holds the rest and meets it at its edge. And a paving
    holds its ground unless switched off."""
    from ridge_core import grading, hardscape, pavinghold, profiles
    from ridge_core.sampling import GradeSampler

    p, path, paving, _court = _path_and_court(hold=None)
    cross = grading.add_linear(p, [(0.0, -40.0, 3.0), (0.0, 40.0, 0.5)], name="Cross", ZMode="keep",
                               profile=profiles.Profile("Path 6'", 6.0, 3.0, 3.0))  # fmt: skip
    pav2 = hardscape.add(p, hardscape.LINEAR, "Cross paving", follows=grading.tag_of(cross))
    assert pavinghold.holds(paving) and pavinghold.holds(pav2)  # (nothing set: they hold; 0.105.53: with a step)
    from ridge_core import panel, retaining

    assert hardscape.params(paving)[pavinghold.KEY] == hardscape.NEW_HOLD == "holds"
    assert panel.HOLD_MODES == hardscape.HOLD_MODES
    # (what follows is of pavings held by a retaining wall: what a new one was given until 0.105.53)
    paving = hardscape.edit(p, paving, states.BASE, HoldsGround="wall")
    pav2 = hardscape.edit(p, pav2, states.BASE, HoldsGround="wall")
    assert hardscape.hold_mode(True) == "holds" and hardscape.hold_mode(False) == "bends"  # (from before 0.105.16)
    refresh(p)
    g = GradeSampler(p, states.BASE)
    d1, d2 = grading.Design(p, path, g.sample), grading.Design(p, cross, g.sample)
    on_cross = np.array([(0.0, -20.0), (1.0, 0.0), (-2.0, 1.5), (0.0, 25.0)])  # (the later paving, the crossing too)
    assert np.allclose(g.sample(on_cross), d2.base_z(on_cross), atol=2e-3)
    on_path = np.array([(-20.0, 0.0), (-8.0, 1.0), (12.0, -1.0), (36.0, 0.0)])  # (the earlier, clear of the crossing)
    assert np.allclose(g.sample(on_path), d1.base_z(on_path), atol=2e-3)
    c = pavinghold.found(p, states.BASE, paving.GlobalId)
    assert (
        c.held and c.meets > 0 and "later in the list crosses it" in pavinghold.note(p, states.BASE, paving.GlobalId)
    )
    assert pavinghold.found(p, states.BASE, pav2.GlobalId) is None  # (nothing graded over the later one)
    # held by a retaining wall (Fen: "the idea was to just have a retaining wall hold it up at its base rails ...
    # not be stepped, follow contours"): along the path's edges where the court left it standing above the ground,
    # never across the path that crosses it; its top level with the higher side all along
    held = [w for w in retaining.all_walls(p, states.BASE, g) if w.tag.startswith(pavinghold.WALL_TAG)]
    assert held and "retaining wall" in pavinghold.note(p, states.BASE, paving.GlobalId)
    for w in held:
        assert (
            w.length >= pavinghold.WALL_SHORT_FT and w.height >= pavinghold.WALL_EMBED_FT + pavinghold.WALL_LEAST_FT
        )
        assert not w.outline.intersects(shapely.box(-3, -40, 3, 40).buffer(-0.5))  # (not across the Cross path)
        assert shapely.box(28, -6, 72, 6).buffer(2).contains(w.outline)  # (in the court, along the path there)
        top = w.verts[: len(w.verts) // 4]  # (its inner face's top: the first quarter of a strip's points)
        assert np.allclose(top[:, 2], d1.base_z(top[:, :2]), atol=0.3)  # (follows the paving's grade: no steps)
        assert np.abs(np.diff(top[:, 2])).max() < 0.2  # (never a step along it)
    # 0.105.17: each such wall a row of the Hardscape list: what it is and where to change it; nothing of its own
    from ridge_core import panel as _panel

    rows = [r for r in retaining.rows(p, states.BASE) if r.paving]
    assert len(rows) == len(held) and all(r.paving == paving.GlobalId for r in rows)
    items = {it.id: it for it in _panel.hardscape_items(p, states.BASE)}
    assert all(r.id in items and items[r.id].kind == _panel.WALL_ROW for r in rows)
    v = _panel.wall_options(p, states.BASE, rows[0].id)
    assert not v.fields and "Where graded over" in v.lines[0] and " long " in v.lines[1]
    # the other two choices: a step and no wall; bending, said
    hardscape.edit(p, paving, states.BASE, **{pavinghold.KEY: "holds"})
    refresh(p)
    assert not [r for r in retaining.rows(p, states.BASE) if r.paving]
    assert not [w for w in retaining.all_walls(p, states.BASE) if w.tag.startswith(pavinghold.WALL_TAG)]
    assert "a step of up to" in pavinghold.note(p, states.BASE, paving.GlobalId)
    hardscape.edit(p, paving, states.BASE, **{pavinghold.KEY: "bends"})
    refresh(p)
    assert "⚠" in pavinghold.note(p, states.BASE, paving.GlobalId)
