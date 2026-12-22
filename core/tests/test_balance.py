"""Balance within box (0.19.3; four tries in 0.20.0, Fen 261202): the ground in a box regraded so
each foot's cut and fill net out; the tries Smoothed (switched on), Straight, Least earth moved and
Wild card; the slopes win; up, down or both ways; the analysis's area outside the box made up for."""

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import analysis, balance, balance_within, operations, pads, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.survey import SurveyGrid

TILE = 50.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Balance", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def _padded(p, where=(20, -15, 40, 15), at=309.0):
    pads.add_pad(p, shapely.box(*where), at - p.origin[2])  # on the hill's side: cut above, fill below
    refresh(p)


def _nets(p, d):
    res = analysis.run(p, states.BASE, d, SurveyGrid(p), against="start")
    return {round(r["low"]): r["net"] for r in res.grid.rows()}


def test_balance_within_box_four_tries_each_foot_nets_out(proj):
    """Fen 261201: "redraws the contour lines ... such that at each elevation the net cut and net
    fill balance out"; Fen 261202: four tries that differ, the smoothed one first and switched on;
    each foot within the tolerance (1 yd³) once its TIN is built, or named."""
    p = proj
    _padded(p)
    box = shapely.box(0, -50, 80, 50)
    d = analysis.AnalysisDefinition.create(p, "Flood", box, params={"interval": 5.0})
    before = _nets(p, d)
    assert max(abs(v) for v in before.values()) > 50  # out of balance foot by foot to begin with
    out = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box, balance_within.DEFAULTS)
    assert [r.name for r in out] == [
        "Balance within 1 (smoothed)",
        "Balance within 2 (straight)",
        "Balance within 3 (least earth moved)",
        "Balance within 4 (wild card: parallel)",
    ]
    assert [r.enabled for r in out] == [True, False, False, False]
    tol = balance_within.tolerance(p)
    assert tol == pytest.approx(27.0)  # (1 yd³ in feet)
    for r in out:
        assert r.footprint is not None and box.buffer(1e-6).contains(r.footprint), r.name
        assert r.contours and all(level == round(level) for level, _ in r.contours)
        missed = {lo for lo, _v in r.misses}
        assert all(abs(row["after"]) <= tol or row["low"] in missed for row in r.rows), (r.name, r.rows)
        assert len(r.misses) <= 1, (r.name, r.misses)
    # the edge meets the existing ground
    cell = max(2.0, np.sqrt(box.area / balance_within.MAX_CELLS))
    basin = balance_within.Basin(p, states.BASE, box, cell)
    edge = basin.inside & (basin.dist < cell * 0.75)
    assert np.allclose(out[1].z1[edge], basin.g0[edge])
    # the tries as Terrain Operations in this state, the first switched on
    ops = [balance.write(p, states.BASE, r, d.name) for r in out]
    assert [operations.enabled(p, op, states.BASE) for op in ops] == [True, False, False, False]
    refresh(p)
    nets = _nets(p, d)
    assert max(abs(v) for v in nets.values()) < 3 * tol, (before, nets)
    # the tries are different ground: the least earth moved moves the least
    moved = [float(np.nansum(np.abs(r.z1 - basin.g0))) for r in out]
    assert moved[2] == min(moved), moved


def test_balance_within_straight_and_parallel_contours(proj):
    """Fen 261202: "draw straight lines between where each contour line hits the edges of the box";
    the wild card: every contour straight and parallel; Variety 0 keeps them near try 1's shape."""
    p = proj
    _padded(p, (90, -15, 110, 15), 305.0)
    box = shapely.box(70, -50, 150, 50)  # on the hill's side: each contour crosses the box once
    prm = dict(balance_within.DEFAULTS, within_variety=1.0)
    out = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box, prm, checked=False)

    inner = box.buffer(-12)

    def bends(r):  # how far each contour strays from the straight line between its ends (away from the edge)
        out = []
        for _lv, lines in r.contours:
            for g in shapely.get_parts(shapely.intersection(shapely.MultiLineString(lines), inner)):
                if g.geom_type == "LineString" and g.length > 20:
                    chord = shapely.LineString([g.coords[0], g.coords[-1]])
                    out.append(g.hausdorff_distance(chord))
        return float(np.mean(out))

    def headings(r):
        out = []
        for _lv, lines in r.contours:
            for g in shapely.get_parts(shapely.intersection(shapely.MultiLineString(lines), inner)):
                if g.geom_type == "LineString" and g.length > 20:
                    (x0, y0), (x1, y1) = g.coords[0][:2], g.coords[-1][:2]
                    out.append(np.degrees(np.arctan2(y1 - y0, x1 - x0)) % 180)
        return np.array(out)

    assert bends(out[1]) < bends(out[0])  # straighter than the smoothed try
    h = headings(out[3])
    assert np.ptp(h) < 30 or np.ptp((h + 90) % 180) < 30, h  # all one way: parallel
    close = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box,
                               dict(prm, within_variety=0.0), checked=False)  # fmt: skip
    assert np.nanmean(np.abs(close[1].z1 - close[0].z1)) < np.nanmean(np.abs(out[1].z1 - out[0].z1))


def test_balance_within_keeps_the_design_and_the_base(proj):
    """Keep the design's changes (off by default, Fen 261202): on, the pad stays as drawn and only
    the ground around it is regraded. Nothing goes below the base going up; Both ways has no base."""
    p = proj
    _padded(p)
    box = shapely.box(0, -50, 80, 50)
    assert balance_within.DEFAULTS["within_keep"] is False
    cell = max(2.0, np.sqrt(box.area / balance_within.MAX_CELLS))
    basin = balance_within.Basin(p, states.BASE, box, cell)
    on_pad = basin.inside & shapely.contains_xy(shapely.box(21, -14, 39, 14), basin.X, basin.Y)
    grid = SurveyGrid(p)
    run = lambda **kw: balance_within.run(p, states.BASE, "start", grid, 1.0, box,  # noqa: E731
                                          dict(balance_within.DEFAULTS, **kw), checked=False)[0]  # fmt: skip
    assert np.allclose(run(within_keep=True).z1[on_pad], 309.0)
    assert not np.allclose(run().z1[on_pad], 309.0)
    based = run(within_base=307.0, within_direction="up")
    changed = basin.inside & (np.abs(based.z1 - basin.g0) > 0.02)
    assert changed.any() and (based.z1[changed] >= 307.0 - 1e-6).all()
    assert (basin.g0[changed] >= 307.0).all()  # only ground above the base was touched
    both = run(within_base=307.0, within_direction="both")
    assert (basin.g0[basin.inside & (np.abs(both.z1 - basin.g0) > 0.02)] < 307.0).any()  # no base


def test_balance_within_makes_up_for_the_analysis_outside_the_box(proj):
    """Fen 261202 (1043-1044 net +24.7 yd³ after a try): the analysis's area reached past the box,
    and the design there wasn't made up for. Now the box makes up for it, so the analysis nets out."""
    p = proj
    _padded(p, (-35, -15, -15, 15), 309.0)  # a pad outside the box, at heights the box has plenty of
    area = shapely.box(-50, -50, 80, 50)
    box = shapely.box(0, -50, 80, 50)
    d = analysis.AnalysisDefinition.create(p, "Flood", area)
    before = _nets(p, d)
    out = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box, balance_within.DEFAULTS,
                             outside=area.difference(box))  # fmt: skip
    assert out[0].outside
    balance.write(p, states.BASE, out[0], d.name)
    refresh(p)
    nets = _nets(p, d)
    tol = balance_within.tolerance(p)
    assert max(abs(v) for v in before.values()) > 5 * tol
    assert max(abs(v) for v in nets.values()) < 3 * tol, (before, nets)
    # heights the box hasn't got (a pad lower down outside): those feet named, not met
    _padded(p, (100, -15, 120, 15), 303.0)
    area2 = shapely.box(0, -50, 130, 50)
    low = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box, balance_within.DEFAULTS,
                             outside=area2.difference(box))  # fmt: skip
    said = balance_within.describe(low[0], lambda v: v / 27, "yd³")
    assert low[0].misses and any("still" in line for line in said), said


def test_balance_within_target_heights_net_out_each_band():
    """The elevations handed to the free cells: each band's clipped total is the old one less what
    the cells that stay add, with no heap of cells at a whole foot (no terraces)."""
    from ridge_core.balance_within import target_heights

    rng = np.random.default_rng(1)
    old = np.sort(rng.uniform(300, 310, 4000))
    fixed = {float(lo): (-60.0 if 303 <= lo <= 305 else 0.0) for lo in range(300, 310)}
    t = target_heights(old, fixed, 1.0)
    for lo in range(300, 310):
        want = (np.clip(old, lo, lo + 1) - lo).sum() - fixed[float(lo)]
        assert abs((np.clip(t, lo, lo + 1) - lo).sum() - want) < 2.0, lo
    at_whole_feet = np.abs(t - np.round(t)) < 0.03
    assert at_whole_feet.mean() < 0.1  # (uniform: 6%)


def test_balance_within_a_box_past_the_terrain_edge(proj):
    """A box hanging over the terrain's edge (Fen's tests 261201: 'The TIN boundary reaches past the
    starting terrain'): the regraded outline stays on the terrain, and the tries can be written and
    switched on."""
    from ridge_core import balance_within

    p = proj
    pads.add_pad(p, shapely.box(150, -15, 170, 15), 302.0 - p.origin[2])
    refresh(p)
    box = shapely.box(120, -60, 260, 60)  # (the terrain ends at x = 200)
    out = balance_within.run(p, states.BASE, "start", SurveyGrid(p), 1.0, box, balance_within.DEFAULTS)
    assert all(r.footprint is not None for r in out)
    op = balance.write(p, states.BASE, out[1])
    operations.set_value(p, op, states.BASE, "enabled", True)  # (the second: switched on by hand)
    refresh(p)  # (failed: the TIN's boundary off the terrain)
    assert not operations.info(p, op).get("error"), operations.info(p, op)


def test_balance_tries_are_operations_worked_out_at_refresh(proj):
    """Fen 261202: "I'm still getting +27 net cut fill at the top 1043-1044 ... is this because of the
    area operation ... have the Balance iterations run at the end of the terrain operations, so it
    takes into account any operations happening before". The tries are Balance operations worked out
    at each Refresh from the terrain as it stands there: change an operation before them and the
    first try still nets out. No contours or spots are kept in the file for them."""
    from ridge_core import grading

    p = proj
    _padded(p)
    box = shapely.box(0, -50, 80, 50)
    d = analysis.AnalysisDefinition.create(p, "Flood", box)
    st = dict(balance_within.DEFAULTS, analysis=d.guid, analysis_name=d.name, box=box.wkt, against="start",
              band=1.0, outside="")  # fmt: skip
    annotations = len(p.model.by_type("IfcAnnotation"))
    ops = [
        balance_within.add_try(p, states.BASE, w, n, st, enabled=n == 1)
        for n, w in enumerate(balance_within.TRIES, 1)
    ]
    assert len(p.model.by_type("IfcAnnotation")) == annotations + 4  # (the four tries; no breaks, no spots)
    assert [grading.tag_of(op) for op in ops] == ["B1", "B2", "B3", "B4"]
    assert [operations.enabled(p, op, states.BASE) for op in ops] == [True, False, False, False]
    assert balance_within.tries_of(p, states.BASE, d.guid) == ops
    tol = balance_within.tolerance(p)
    refresh(p)
    assert max(abs(v) for v in _nets(p, d).values()) < 3 * tol
    rep = operations.info(p, ops[0]).get("report")
    assert rep and rep["rows"] and not rep["misses"]
    # an operation before the tries changes (a second pad, lower down): the first try follows it
    _padded(p, (40, 20, 60, 40), 307.0)
    order = [o.GlobalId for o in operations.operations(p, states.BASE)]
    late = order.pop()  # (the new pad went last: put it before the tries, as Fen's Area is)
    order.insert(order.index(ops[0].GlobalId), late)
    operations.reorder(p, states.BASE, order)
    refresh(p)
    nets = _nets(p, d)
    assert max(abs(v) for v in nets.values()) < 3 * tol, nets


def test_balance_preview_page(tmp_path, proj):
    """Fen 261202: "a preview report ... the four plans side by side with the net cut and fill
    numbers", from the terrain before the tries, whether or not one is in the terrain already."""
    from ridge_core.hostsession import HostSession

    p = proj
    _padded(p)
    box = shapely.box(0, -50, 80, 50)
    p.save(tmp_path / "b.ifc")

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    guid = s.analyses.add_analysis("Flood", box)
    s.analyses.set_balance_box(guid, box)
    s.analyses.balance_within_box(guid)
    first = s.analyses.balance_preview(guid)  # (nothing worked out yet: the terrain as it is)
    # Fen 261203: "can the preview of 4 tries be a PDF?" (all four on one page); measured against the
    # reference terrain, now and after each try
    assert first.suffix == ".pdf"
    pdf = first.read_bytes()
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page ") == 1
    assert all(f"Balance within {n}".encode() in pdf for n in range(1, 5))
    assert b"after this try: cut" in pdf and b"Against " in pdf and b"(now)" in pdf
    refresh(p)
    balance_within._BEFORE.clear()  # (as after reopening: the try is in the terrain, what was before isn't known)
    again = s.analyses.balance_preview(guid).read_bytes()
    assert again.count(b"Balance within") == pdf.count(b"Balance within")
    ops = balance_within.tries_of(p, states.BASE, guid)
    assert [operations.enabled(p, el, states.BASE) for el in ops] == [True, False, False, False]  # (left as it was)


def test_balance_preview_shows_the_context_and_the_terrain_round_the_box(tmp_path, proj):
    """Fen 261204: the four plans each in a frame, the visible context over them, the reference
    terrain's contours out to the frame's edge."""
    from ridge_core import report
    from ridge_core.hostsession import HostSession

    p = proj
    _padded(p)
    box = shapely.box(0, -50, 80, 50)
    p.save(tmp_path / "b.ifc")

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = p, states.BASE
    guid = s.analyses.add_analysis("Flood", box)
    s.analyses.set_balance_box(guid, box)
    s.analyses.balance_within_box(guid)
    seen = {}
    real = balance_within.report_page

    def spy(*a, **k):
        seen["page"] = real(*a, **k)
        seen["around"] = k.get("around")
        return seen["page"]

    balance_within.report_page = spy
    try:
        pdf = s.analyses.balance_preview(guid).read_bytes()
    finally:
        balance_within.report_page = real
    assert pdf.startswith(b"%PDF") and isinstance(seen["around"], report.Surroundings)
    svg = seen["page"].svg()
    assert svg.count(f'stroke="{report.FRAME_INK}"') == 4  # a frame a try
    assert svg.count(f'stroke="{report.OUTER_CONTOUR}"') >= 4  # the terrain round each box


def test_terrain_analyses_are_a_standard_list(proj):
    """0.105.12 (the outside review's R4): Terrain Analysis through the one standard list, as both apps call it:
    its + takes an area (and a baseline), a rename, the bin; each row has its eye."""
    from ridge_core import listkinds, panel
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project, s.sid = proj, states.BASE
    kind = listkinds.get("analyses")
    assert kind.eyes and all(panel.LABELS[h] and panel.TIPS[h] for h in kind.adds)
    with pytest.raises(ValueError, match="takes an area"):
        s.kept_add("analyses", "analysis_draw")
    guid = s.kept_add("analyses", "analysis_draw", shapely.box(0, -50, 80, 50), "Flood")
    row = next(it for it in s.kept_items("analyses") if it.id == guid)
    assert row.name == "Flood" and row.info == "" and s.kept_options("analyses", guid) is not None
    assert s.kept_rename("analyses", guid, "Storage") and s.kept_remove("analyses", guid) is True
    assert not s.kept_items("analyses")
