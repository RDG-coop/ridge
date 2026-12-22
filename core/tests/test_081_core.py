"""0.81.0 (Fen 261217): three more meshes for Terrain Precision: Grid (fitted diagonals), Triangular lattice and
Isotropic adaptive. On the real site DEM (RIDGE_SITE_DATA)."""

import numpy as np
import pytest
from test_zones import DATA

from ridge_core import survey
from ridge_core import terrain_display as td

pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")


def _blocks():
    """Two blocks of the site's DEM side by side, sharing a column (as two tiles share their edge)."""
    import glob
    import os

    dem = glob.glob(os.path.join(DATA, "*.tif"))[0]
    r = survey.DemReader(dem)
    c0, r0, w, h = r.width // 2 - 60, r.height // 2 - 30, 61, 61
    a = np.asarray(r.read(c0, r0, w, h), float)
    b = np.asarray(r.read(c0 + w - 1, r0, w, h), float)
    return a, b, c0, r0, w


def _min_angles(v, t):
    p = np.asarray(v, float)[np.asarray(t)]
    out = []
    for i in range(3):
        u, w = p[:, (i + 1) % 3] - p[:, i], p[:, (i + 2) % 3] - p[:, i]
        cos = (u * w).sum(1) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(w, axis=1), 1e-12)
        out.append(np.degrees(np.arccos(np.clip(cos, -1, 1))))
    return np.min(out, axis=0)


@pytest.mark.parametrize("mesh", ["grid_fit", "lattice", "isotropic"])
def test_each_new_mesh_meets_its_neighbour_and_keeps_to_the_tolerance(mesh):
    a, b, c0, r0, w = _blocks()
    tol = 0.25
    assert mesh in dict(td.MODES)
    va, ta, how = survey.mesh_block(a, mesh, tol, c0, r0)
    vb, tb, _how = survey.mesh_block(b, mesh, tol, c0 + w - 1, r0)
    assert how == mesh
    # the shared column: the same cells on both sides
    left = sorted(int(r) for c, r in va if c == w - 1)
    right = sorted(int(r) for c, r in vb if c == 0)
    assert left == right
    if mesh != "grid_fit":  # (every cell: exact)
        err = survey.tin_errors(np.asarray(va), np.asarray(ta), a)
        assert np.nanmax(err[np.isfinite(err)]) <= tol + 1e-3
    tin_v, tin_t, _h = survey.mesh_block(a, "triangles", tol, c0, r0)
    if mesh in ("lattice", "isotropic"):  # (near-equilateral: far fewer slivers than the TIN of the DEM)
        sliver = (_min_angles(va, ta) < 15.0).mean()
        assert sliver < (_min_angles(tin_v, tin_t) < 15.0).mean()


def test_the_fitted_grid_splits_each_square_along_its_more_level_diagonal():
    z = np.array([[0.0, 1.0], [1.0, 2.0]])  # (the a-d diagonal rises 2, the b-c one 0: b-c)
    v, t = survey.fitted_grid(z)
    edges = {tuple(sorted(e)) for tri in t for e in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0]))}
    cells = {tuple(map(int, q)): i for i, q in enumerate(v)}
    assert tuple(sorted((cells[(1, 0)], cells[(0, 1)]))) in edges
    assert tuple(sorted((cells[(0, 0)], cells[(1, 1)]))) not in edges


# ---------- plants (no site data needed) ----------


@pytest.fixture
def life():
    from conftest import EPSG, ORIGIN

    from ridge_core import phases, plants
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Life", EPSG, *ORIGIN, tile_size=50.0)
    phases.ensure(p)
    phases.set_phase_date(p, "existing", "20270415")
    oak = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(p, oak, "Tree")

    class Flat:
        def sample(self, xy):
            return [300.0] * len(xy)

    el = plants.place_plant(p, oak, 0.0, 0.0, Flat())
    plants.set_status(p, [el], "existing", "Existing")
    return p, oak, el


def test_an_existing_plant_given_its_age_goes_in_at_that_size_and_grows_on(life):
    """Fen 261217: "say an oak tree is added in the "existing" phase, I need to be able to set the age to older
    or whatever it is, so it grows along with the rest but goes in large"."""
    import datetime

    from ridge_core import plantbrowser, plantlife

    p, oak, el = life
    ft = 0.3048 / p.length_unit.metres
    assert plantlife.planted_on(p, el)[1]  # existing
    full = plantlife.state(p, el, datetime.date(2027, 6, 1))
    assert full["height"] == pytest.approx(50 * ft)  # no age of its own: full grown, as before
    plantbrowser.set_plant_value(p, el, "PlantedAge", 30)
    now = plantlife.state(p, el, datetime.date(2027, 6, 1))
    later = plantlife.state(p, el, datetime.date(2047, 6, 1))
    assert 5 * ft < now["height"] < 50 * ft and now["age"] == pytest.approx(30, abs=0.2)
    assert now["height"] < later["height"] < 50 * ft  # grows on with the rest
    f = {f.key: (f, v) for f, v in plantbrowser.plant_fields(p, el, None)}
    assert f["PlantedAge"][0].label.startswith("Age at the first phase") and f["PlantedAge"][1] == 30
    # (Fen 261217: "Planted Height Width Age should all be tree by tree, not under the Library")
    assert not {"PlantedHeight", "PlantedWidth", "PlantedAge"} & {f.key for f, _v in plantbrowser.life_fields(p, oak)}


def test_leaves_deciduous_or_evergreen_hides_the_leaf_dates(life):
    """Fen 261217: "a deciduous evergreen pulldown, and when evergreen, there is no leaf on off dates"."""
    import datetime

    from ridge_core import panel, plantbrowser, plantlife

    p, oak, el = life
    keys = [f.key for f in panel.FIELDS["Plant"]]
    assert keys.index("LeafHabit") == keys.index("LeafOut") - 1

    def shown(fields):
        vals = {f.key: v for f, v in fields}
        return {f.key for f, _v in fields if panel.depends_met(f, vals)}

    assert plantlife.value(p, oak, "LeafHabit")[0] == "deciduous"
    assert {"LeafOut", "LeafFall", "FallColour"} <= shown(plantbrowser.life_fields(p, oak))
    plantlife.set_value(p, oak, "LeafHabit", "evergreen")
    assert plantlife.value(p, oak, "LeafOut")[0] == plantlife.NO_DATE
    assert not {"LeafOut", "LeafFall", "FallColour"} & shown(plantbrowser.life_fields(p, oak))
    assert plantlife.state(p, el, datetime.date(2030, 1, 10))["leaves"]  # leaves in winter
    plantlife.set_value(p, oak, "LeafHabit", "deciduous")  # back: its type's dates
    assert plantlife.value(p, oak, "LeafOut")[0] == "0515"
    # one plant its own: evergreen, while its species is deciduous; × takes it back
    plantbrowser.set_plant_value(p, el, "LeafHabit", "evergreen")
    f = dict((f.key, v) for f, v in plantbrowser.plant_fields(p, el, None))
    assert f["LeafHabit"] == "evergreen" and plantlife.state(p, el, datetime.date(2030, 1, 10))["leaves"]
    plantbrowser.set_plant_value(p, el, "LeafHabit", "")
    assert "LeafHabit" not in dict((f.key, v) for f, v in plantbrowser.plant_fields(p, el, None))  # (0.83.0: its
    # species' again, shown in Lib › Plants)
    assert plantlife.value(p, oak, "LeafHabit")[0] == "deciduous"
    # a type's defaults
    plantlife.set_type_default(p, "Shrub", "LeafHabit", "evergreen")
    assert plantlife.type_defaults(p, "Shrub")["LeafHabit"] == "evergreen"
    vals = dict((f.key, v) for f, v in panel.type_defaults_options(p, "Shrub").fields)
    assert vals["LeafHabit"] == "evergreen"


@pytest.mark.parametrize("mesh", ["grid_fit", "lattice", "isotropic"])
def test_each_new_mesh_builds_the_ground_exact_and_draft(tmp_path, mesh):
    """0.81.0: the new meshes were refused where the ground is read (`groundsource.MESHES`: "mesh 'grid_fit'"), found
    on Site A by the benchmark; through the real path here: Exact's rebuild and Draft's Refresh."""
    import shapely
    from test_zones import _zoned

    from ridge_core import terrain, zones
    from ridge_core.refresh import refresh

    p, _dem = _zoned(tmp_path)
    td.set_precision(p, "exact", "project", "mesh", mesh)
    zones.rezone(p)
    b = td.built(p)["project"]
    assert b["mesh"] == mesh and b["p95"] <= 0.3
    # the tiles' points on the project area's edge are the property's too (test_zones' check, without its count:
    # an isotropic mesh has few points along a level edge)
    fine = zones.fine_region(p)
    pts = np.vstack([terrain.read_surface(e).points for e in terrain.surfaces(p, "EXISTING") if terrain.tile_key(e)])
    on_edge = pts[shapely.distance(fine.boundary, shapely.points(pts[:, :2])) < 1e-6]
    whole = shapely.box(*pts[:, :2].min(axis=0), *pts[:, :2].max(axis=0))
    zs = zones.zone_surfaces(p)
    for e in zs.values():
        q = terrain.read_surface(e).points
        whole = whole.union(shapely.box(*q[:, :2].min(axis=0), *q[:, :2].max(axis=0)))
    on_edge = on_edge[shapely.distance(whole.exterior, shapely.points(on_edge[:, :2])) > 1e-3]
    have = {tuple(v) for v in np.round(np.vstack([terrain.read_surface(e).points for e in zs.values()])[:, :2], 3)}
    assert len(on_edge) > 10 and all(tuple(v) in have for v in np.round(on_edge[:, :2], 3))
    td.set_terrain_mode(p, "draft")
    td.set_precision(p, "draft", "project", "mesh", mesh)
    refresh(p)
    assert td.built(p)


def _quality(v, t):
    """Each triangle's shape: 1 for equilateral, near 0 for a sliver."""
    p = np.asarray(v, float)[np.asarray(t)]
    a, b, c = (np.linalg.norm(p[:, (i + 1) % 3] - p[:, i], axis=1) for i in range(3))
    s = (a + b + c) / 2
    area = np.sqrt(np.maximum(s * (s - a) * (s - b) * (s - c), 0))
    return 4 * np.sqrt(3) * area / (a * a + b * b + c * c + 1e-9), p.mean(axis=1)


@pytest.mark.parametrize("tol", [0.25, 0.5])
def test_isotropic_adaptive_has_no_slivers_at_the_seams(tol):
    """Fen 261216, with pictures of Site A in Draft: "Sadly isotropic adaptive does bad stuff at the seams": the
    inside's points came up to a tile's edge while the edge kept only a few, so slivers ran along every seam and the
    contours dipped across them. The edge is now spaced as the inside is, and the inside grows out from it."""
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:88, 0:88].astype(float)
    z = 900 + 0.04 * xx - 0.03 * yy + 1.5 * np.sin(xx / 9) * np.cos(yy / 13) + rng.normal(0, 0.05, xx.shape)
    v, t, _ = survey.mesh_block(z, "isotropic", tol)
    q, centre = _quality(v, t)
    near = np.minimum(centre, 87 - centre).min(axis=1) < 4
    assert near.any() and int((q[near] < 0.2).sum()) == 0
    assert survey.tin_errors(np.asarray(v), np.asarray(t), z).max() <= tol + 1e-6
