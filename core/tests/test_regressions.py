"""Bugs found by the 0.8 review that need no site data to reproduce (each test names how it was found)."""

import os
from pathlib import Path

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import survey
from ridge_core.intake import context
from ridge_core.project import RidgeProject


def test_an_empty_block_is_refused_not_a_crash():
    """Found with the sample site: a window beyond a small DEM gave an empty block, and pydelatin
    took the whole Python process down with a segmentation fault (in QGIS or Blender: the app)."""
    for shape in ((0, 88), (70, 0), (1, 88), (70, 1)):
        with pytest.raises(ValueError, match="at least 2 x 2 cells"):
            survey.simplify_block(np.zeros(shape), 0.25)


def test_a_gis_field_called_id_keeps_its_values():
    """Found with the sample site: QGIS names a new layer's first field "id". Reading attributes
    back went through IfcOpenShell's get_pset, which adds its own "id" (an internal entity
    number) to the result, so every feature's id came back as a meaningless large number.
    RDG's own layers hid it: their id fields are empty."""
    p = RidgeProject.create("Fields", EPSG, *ORIGIN)
    e, n = ORIGIN[0], ORIGIN[1]
    geoms = [shapely.box(e + 10 * k, n, e + 10 * k + 5, n + 5) for k in range(3)]
    records = [{"id": k, "name": f"Building {k}"} for k in range(3)]
    schema = {"id": "int", "name": "str"}
    context.import_layer(p, geoms, records, "Buildings", schema)
    _g, back, _s = context.export_layer(p, "Buildings")
    assert [r["id"] for r in back] == [0, 1, 2] and [r["name"] for r in back] == [r["name"] for r in records]
    assert [context.feature_record(el)["id"] for el in context.features(p, "Buildings")] == [0, 1, 2]


def test_skirts_have_no_contours():
    """Fen 261125 (Ridge_Sample_261125.blend): "strange vertical planes with contours" in Blender.
    The project zone's contours were traced over the skirts hung along its seams (142,510 of its
    176,230 segments in Fen's file): stacked lines on an upright wall. Upright triangles have no
    contours; the surface keeps all of its own."""
    import numpy as np

    from ridge_core.background import clip_mesh
    from ridge_core.terrain import contour_segments

    xs, ys = np.meshgrid(np.arange(11.0), np.arange(11.0))
    verts = np.column_stack([xs.ravel(), ys.ravel(), 0.1 * xs.ravel() + 5.0])
    tris = []
    for j in range(10):
        for i in range(10):
            a = j * 11 + i
            tris += [(a, a + 1, a + 12), (a, a + 12, a + 11)]
    tris = np.array(tris)
    region = shapely.box(0, 0, 6, 10)
    v, t, n_surface = clip_mesh(verts, tris, region, region.boundary, skirt=6.0)
    assert len(t) > n_surface  # it has skirts
    with_skirts, _ = contour_segments(v, t, 0.25)
    surface, _ = contour_segments(v, t[:n_surface], 0.25)
    assert len(with_skirts) == len(surface) > 0
    assert np.all(np.abs(with_skirts[:, 0, 2] - with_skirts[:, 1, 2]) < 1e-9)


def test_a_handled_error_says_where_in_ridge_it_happened():
    """Fen 261125: Blender showed only "'NoneType' object has no attribute 'by_type'", with nothing
    in Copy diagnostics to say where. A failed action is now logged, and the line names Ridge's
    own last line it went through as well as where it finally failed (often inside a library)."""
    import json

    from ridge_core import log

    log.clear()
    try:
        json.loads(None)  # fails inside the json library, called from here
    except TypeError as e:
        with log.expecting(TypeError):  # (0.104.0: the strict mode lets an expected one through)
            log.caught(e, "testing")
    [line] = [x for x in log.recent() if "testing" in x]
    assert "test_regressions.py:" in line and "→" in line


def test_seam_skirts_hang_only_as_deep_as_the_surfaces_part():
    """Fen 261130 (Blender, wireframe): walls a fixed height (20 ft) hanging below the terrain along
    every zone boundary. A seam's ends sit on the finer surface, so a skirt need only reach as far as
    the finer surface bends away from the straight edge between them."""
    import numpy as np

    from ridge_core.background import clip_mesh

    xs, ys = np.meshgrid(np.arange(0.0, 21.0, 10.0), np.arange(0.0, 21.0, 10.0))
    verts = np.column_stack([xs.ravel(), ys.ravel(), np.full(xs.size, 5.0)])
    tris = []
    for j in range(2):
        for i in range(2):
            a = j * 3 + i
            tris += [(a, a + 1, a + 4), (a, a + 4, a + 3)]
    tris = np.array(tris)
    region = shapely.box(0, 0, 10, 20)

    class Finer:  # the finer surface: 5 at the grid points, a bump of 0.3 between them
        spacing = 0.0

        def __call__(self, xy):
            return 5.0 + 0.3 * np.sin(np.pi * np.asarray(xy)[:, 1] / 10.0) ** 2

    finer = Finer()

    v, t, n = clip_mesh(verts, tris, region, region.boundary.intersection(shapely.LineString([(10, 0), (10, 20)])),
                        skirt=20.0, heights=finer)  # fmt: skip
    drop = v[t[n:]][:, :, 2]
    depth = drop.max(axis=1) - drop.min(axis=1)
    assert len(depth) and depth.max() < 0.5 and depth.min() > 0.25  # (was 20)
    v, t, n = clip_mesh(verts, tris, region, shapely.LineString([(10, 0), (10, 20)]), skirt=20.0)  # nothing to read
    drop = v[t[n:]][:, :, 2]
    assert np.isclose((drop.max(axis=1) - drop.min(axis=1)).max(), 20.0)


def test_tile_edge_points_line_up_and_read_the_ground_there():
    """Fen 261130 (Sandbox): upright "fins" up to 25 ft along graded tiles' edges, and steps of
    11 ft to the next tile. A tile's own edge points sat a hair outside its square while the rails
    crossed it exactly on it (slivers, upright once stored to 0.001), and points on the very edge
    fell outside the tile's triangles, so took its average height."""
    import numpy as np

    from ridge_core import rails

    box = shapely.box(0.32, 0.32, 100.4, 100.4)
    xy = np.array([[10.0, 0.3199994], [20.0, 0.32], [100.4000004, 50.0], [50.0, 50.0], [50.0, 0.3214]])
    on = rails._on_box(xy, box)
    assert on[0, 1] == 0.32 and on[2, 0] == 100.4  # onto the edge, exactly
    assert on[3].tolist() == [50.0, 50.0] and on[4, 1] == 0.321  # (not near enough: kept, rounded)

    def ground(q):  # the tile's own triangles stop a hair inside its edge
        q = np.asarray(q)
        inside = (q[:, 0] > 0.3205) & (q[:, 1] > 0.3205) & (q[:, 0] < 100.3995) & (q[:, 1] < 100.3995)
        return np.where(inside, 0.1 * q[:, 0], np.nan)

    pts = np.array([[0.32, 0.32, 0.0], [100.4, 0.32, 10.0], [100.4, 100.4, 10.0], [0.32, 100.4, 0.0]])
    z = rails._ground_at(np.array([[60.0, 0.32], [100.4, 70.0], [50.0, 50.0]]), ground, pts, box)
    assert z == pytest.approx([6.0, 10.04, 5.0], abs=0.01)  # (not the average of the tile)


SANDBOX = os.environ.get("RIDGE_FEN_261130")


@pytest.mark.skipif(not SANDBOX, reason="set RIDGE_FEN_261130 to Fen's 261130 IFC (its DEM beside it)")
def test_fens_sandbox_tiles_have_no_fins_and_meet(tmp_path, monkeypatch):
    """Fen's own file: the Sandbox phase regraded: no upright triangles, and neighbouring graded
    tiles meet (11.6 ft apart before; the drafted existing tiles beside them differ by their
    tolerance, which the terrain drawn in the apps hides)."""
    import shutil

    import numpy as np

    from ridge_core import regrade, terrain
    from ridge_core.project import RidgeProject
    from ridge_core.sampling import TinSampler

    src = Path(SANDBOX)
    for f in src.parent.rglob("*"):  # (the IFC and its DEM, as Fen keeps them)
        if f.is_file() and f.suffix.lower() in (".ifc", ".tif"):
            dst = tmp_path / f.relative_to(src.parent)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst)
    p = RidgeProject.open(tmp_path / src.name)
    sid = "base-4f78c026"
    monkeypatch.setattr(regrade, "_stored_signatures", lambda project: {})  # (rebuilt from scratch)
    regrade.regrade(p, phase="4f78c026")
    view = terrain.terrain_view(p, sid, "FINISHED")
    tins = {k: terrain.read_surface(el) for k, el in view.items()}
    for k, t in tins.items():
        q = np.asarray(t.points)[np.asarray(t.triangles)]
        a, b = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        assert (np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) > 1e-9).all(), k
    worst = 0.0
    for (i, j), A in tins.items():
        for di, dj in ((1, 0), (0, 1)):
            n = (i + di, j + dj)
            if n not in tins or "NEW" not in {terrain.status_of(view[(i, j)]), terrain.status_of(view[n])}:
                continue
            if terrain.status_of(view[(i, j)]) != terrain.status_of(view[n]):
                continue  # (graded beside drafted existing: their tolerance)
            pa = np.asarray(A.points)
            s = np.linspace(0.5, 99.5, 100)
            if di:
                xy = np.column_stack([np.full(100, pa[:, 0].max() - 1e-4), pa[:, 1].min() + s])
            else:
                xy = np.column_stack([pa[:, 0].min() + s, np.full(100, pa[:, 1].max() - 1e-4)])
            za = TinSampler(A).sample(xy)
            zb = TinSampler(tins[n]).sample(xy + 2e-4 * np.array([di, dj]))
            worst = max(worst, float(np.nanmax(np.abs(za - zb))))
    assert worst < 0.5


def test_a_change_to_grading_itself_rebuilds_every_state_once(monkeypatch):
    """0.18.5: Fen's stored Sandbox tiles kept their fins until their terrain was rebuilt; nothing
    about his file had changed, so Refresh skipped it. The grading's own version is part of what a
    state's terrain depends on."""
    from ridge_core import regrade

    calls = []
    monkeypatch.setattr(regrade, "fingerprint", lambda *a: calls.append(a) or repr(a))
    monkeypatch.setattr(regrade, "_operations_signature", lambda p, s: "ops")
    monkeypatch.setattr(regrade, "_own_new_tiles", lambda p, s: {})
    monkeypatch.setattr(regrade.states, "states", lambda p: [{"id": "base", "parent": None}])
    from ridge_core import pavinghold

    monkeypatch.setattr(pavinghold, "signature", lambda p, s: [])  # (0.89.0: no project here to hold pavings)
    before = regrade._inputs_signature(None, "base", "start")
    monkeypatch.setattr(regrade, "GRADING_VERSION", regrade.GRADING_VERSION + 1)
    assert regrade._inputs_signature(None, "base", "start") != before


def test_a_tile_left_as_it_was_inside_graded_ones_is_not_cut_out():
    """Fen 261130 (Sandbox): a tile missing from the terrain in Blender. It was a tile left as it
    was with graded tiles all round it: the outline of the graded tiles took it in too, so the
    terrain round them had it cut out and nothing drew it."""
    import numpy as np

    from ridge_core.background import footprint

    pts, tris = [], []
    for i in range(3):
        for j in range(3):
            if (i, j) == (1, 1):
                continue
            n = len(pts)
            pts += [(i, j, 0), (i + 1, j, 0), (i + 1, j + 1, 0), (i, j + 1, 0)]
            tris += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
    pts = np.array(pts, float)
    _u, inv = np.unique(pts, axis=0, return_inverse=True)  # (shared corners: one point)
    tris = inv.ravel()[np.array(tris)]
    pts = _u
    f = footprint(pts, tris)
    assert f.area == pytest.approx(8.0) and not f.contains(shapely.Point(1.5, 1.5))


def test_the_finest_zones_skirts_are_sized_edge_by_edge():
    """Fen 261130 (0.18.4): teeth below the terrain. The finest zone's skirts, sized after the
    coarser zones are built, took each edge's depth from the wrong triangles (clip_mesh lists every
    edge's first triangle, then every edge's second), so the bottoms zig-zagged up to 77 ft."""
    import numpy as np

    from ridge_core.background import clip_mesh, resize_skirts

    xs, ys = np.meshgrid(np.arange(0.0, 41.0, 10.0), np.arange(0.0, 41.0, 10.0))
    verts = np.column_stack([xs.ravel(), ys.ravel(), 5.0 + 0.05 * ys.ravel()])
    tris = []
    for j in range(4):
        for i in range(4):
            a = j * 5 + i
            tris += [(a, a + 1, a + 6), (a, a + 6, a + 5)]
    region = shapely.box(0, 0, 20, 40)
    v, t, n = clip_mesh(verts, np.array(tris), region, shapely.LineString([(20, 0), (20, 40)]), skirt=20.0)

    class Coarser:  # the next zone: the same plane, 0.4 lower between y = 10 and 20 only
        spacing = 0.0

        def __call__(self, xy):
            xy = np.asarray(xy)
            return 5.0 + 0.05 * xy[:, 1] - 0.4 * ((xy[:, 1] > 10) & (xy[:, 1] < 20))

    v2 = resize_skirts(v, t, n, Coarser(), 20.0)
    sk = t[n:]
    half = len(sk) // 2
    first, second = sk[:half], sk[half:]
    depth_a = v2[first[:, 1], 2] - v2[first[:, 2], 2]  # each edge's two ends: the same depth
    depth_b = v2[second[:, 0], 2] - v2[second[:, 2], 2]
    assert np.allclose(depth_a, depth_b)
    mids = v2[first[:, :2]][:, :, 1].mean(axis=1)
    assert depth_a.max() < 0.6 and depth_a[(mids > 10) & (mids < 20)].min() > 0.35
    assert depth_a[(mids < 10) | (mids > 20)].max() < 0.2


FEN_261201 = os.environ.get("RIDGE_FEN_261201")


@pytest.mark.skipif(not FEN_261201, reason="set RIDGE_FEN_261201 to Fen's 261201 IFC (its DEM beside it)")
def test_fens_new_contours_from_existing_to_90_percent():
    """Fen 261201 (Existing's ending terrain to 90%'s, variance 6"): "changed contours that didn't
    change, and unchanged contours that should have changed". Nothing drawn as new may lie on the
    same contour of the From terrain; a field contour moved tens of feet must be drawn."""
    import shapely

    from ridge_core import newcontours, phases, terrain
    from ridge_core.project import RidgeProject
    from ridge_core.survey import SurveyGrid

    p = RidgeProject.open(FEN_261201)
    sid = phases.base_of(p, "b5a45b01")
    grid = SurveyGrid(p)
    segs, lev = newcontours.changed(p, sid, "existing", "b5a45b01", grid, 1.0, 0.5)
    assert len(segs) > 100
    a = newcontours.view_of(p, sid, "existing")
    old = []
    for el in a.values():
        s, lv = terrain.contour_segments(*(lambda t: (t.points, t.triangles))(newcontours._surface(el, grid)),
                                         1.0, (-p.origin[2]) % 1.0)  # fmt: skip
        old += [shapely.LineString(q[:, :2]) for q, L in zip(s, lv, strict=True) if abs(L - lev[0]) < 1e-6]
    mid = segs[lev == lev[0]].mean(axis=1)
    if old and len(mid):
        tree = shapely.STRtree(old)
        _i, d = tree.query_nearest(shapely.points(mid[:, :2]), return_distance=True, all_matches=False)
        assert d.min() > 2.0  # (none lying on the old one)
    v1, _ = newcontours.changed(p, sid, "existing", "b5a45b01", grid, 1.0, 1 / 12)
    assert len(v1) > len(segs)


def test_contours_wrap_ground_lying_at_a_level_within_float_error():
    """Fen 261201: Contours Overlay stair-stepped where QGIS's contours of the same terrain didn't. A
    TIN's vertices on a surveyed contour sit at the level ± float error; QGIS (GDAL) traces a hair
    below each level, so that ground is wrapped; Ridge's own tracing crossed it at random. Now the
    same rule: the contour runs round the flat, not through it."""
    import numpy as np
    import shapely

    from ridge_core import terrain

    n = 21
    xs, ys = np.meshgrid(np.arange(n, dtype=float), np.arange(n, dtype=float))
    rng = np.random.default_rng(1)
    z = np.full(xs.shape, 10.0) + rng.uniform(-1e-5, 1e-5, xs.shape)  # flat at 10, float noise
    edge = (xs < 3) | (xs > n - 4) | (ys < 3) | (ys > n - 4)
    z[edge] = 9.5  # lower all round
    pts = np.column_stack([xs.ravel(), ys.ravel(), z.ravel()])
    tris = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i
            tris += [[a, a + 1, a + n + 1], [a, a + n + 1, a + n]]
    segs, lev = terrain.contour_segments(pts, np.array(tris), 1.0)
    at10 = segs[np.isclose(lev, 10.0)]
    flat = shapely.box(3, 3, n - 4, n - 4)
    mids = shapely.points(at10.mean(axis=1)[:, :2])
    assert len(at10) and (shapely.distance(mids, flat.exterior) < 1.01).all()  # round it, never across


def test_the_same_tile_is_the_same_terrain(tmp_path):
    """Fen 261201: Contours Overlay of the very terrain shown drew every tile (and New Contours read
    every tile as changed): tiles were compared with `is`, never true for IfcOpenShell's elements."""
    from conftest import EPSG, ORIGIN

    from ridge_core import terrain
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("t", EPSG, *ORIGIN)
    el = p.model.createIfcGeographicElement(__import__("ifcopenshell").guid.new())
    again = p.model.by_id(el.id())
    assert terrain.same(el, again) and not terrain.same(el, None)


# ---- the review of 0.23.1 on Fen's Site B project (261204) ----


def _schema_problems(path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "validate_ifc", Path(__file__).parents[2] / "tools" / "validate_ifc.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.schema_errors(path)


def test_a_very_short_context_line_is_still_valid_ifc(tmp_path):
    """Site B failed buildingSMART's schema check in two places: context lines a few
    thousandths long were taken for closed (numpy's "allclose" at project-size coordinates),
    leaving a curve of one point with no segments."""
    p = RidgeProject.create("Short", EPSG, *ORIGIN)
    e, n = ORIGIN[0], ORIGIN[1]
    geoms = [
        shapely.LineString([(e + 300.0, n + 200.0), (e + 300.002, n + 200.001)]),  # a sliver
        shapely.LineString([(e, n), (e + 10, n), (e + 10, n + 10), (e, n)]),  # really closed
    ]
    context.import_layer(p, geoms, [{"name": "a"}, {"name": "b"}], "Lines", {"name": "str"})
    for curve in p.model.by_type("IfcIndexedPolyCurve"):
        n_pts = len(curve.Points.CoordList)
        assert n_pts >= 2 and curve.Segments and all(len(s.wrappedValue) >= 2 for s in curve.Segments), curve
    out = tmp_path / "short.ifc"
    p.save(out)
    assert _schema_problems(out) == []


def test_the_validator_says_what_is_wrong(tmp_path):
    """tools/validate_ifc.py printed "%s" for every problem: it kept the message's pattern and
    dropped its values. A checker that can't say what it found fails silently."""
    p = RidgeProject.create("Broken", EPSG, *ORIGIN)
    m = p.model
    m.createIfcIndexedPolyCurve(m.createIfcCartesianPointList2D([[0.0, 0.0]]), [], False)
    out = tmp_path / "broken.ifc"
    m.write(str(out))
    lines = _schema_problems(out)
    assert lines and all("%s" not in line for line in lines)
    assert any("IfcIndexedPolyCurve" in line for line in lines)


def test_the_organizer_is_not_in_ridge():
    """Fen 261205: the Scripts and Models Organizer "totally separate" from Ridge, in its own
    repository (github.com/fenjoh/models-scripts-organizer): Ridge neither builds it nor carries its
    code, so nothing of it can come back by accident."""
    import importlib.util

    from ridge_core import panel

    root = Path(__file__).resolve().parents[2]
    assert importlib.util.find_spec("ridge_core.processing_library") is None
    assert not hasattr(panel, "library_items") and "scripts" not in panel.LABELS
    assert not (root / "organizer").exists()
    assert "organizer" not in (root / "tools" / "build.py").read_text(encoding="utf-8").lower()
