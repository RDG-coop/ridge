"""International feet for new projects (0.11.1, Fen 261123): survey feet are being retired, and
buildingSMART's rule PJS001 accepts only the international foot. A project on a US-survey-foot CRS
is drawn in international feet; IfcMapConversion.Scale records the 2 ppm between them and every
crossing between map and local coordinates applies it. Older files (drawn in survey feet, Scale 1)
open and work as before."""

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import context_read, plants, terrain, zones
from ridge_core.intake import context as intake_context
from ridge_core.project import RidgeProject
from ridge_core.sampling import GradeSampler
from ridge_core.units import INTERNATIONAL_FOOT, US_SURVEY_FOOT, US_SURVEY_FOOT_M

S = 0.3048 / US_SURVEY_FOOT_M  # project (international) feet to map (survey) feet


@pytest.fixture
def proj():
    return RidgeProject.create("Feet", EPSG, *ORIGIN, tile_size=50.0)


def test_new_project_is_in_international_feet_with_the_scale_recorded(proj, tmp_path):
    p = RidgeProject.open(proj.save(tmp_path / "feet.ifc"))
    assert p.length_unit == INTERNATIONAL_FOOT and p.length_unit.name == "foot"
    conv = p.model.by_type("IfcMapConversion")[0]
    assert conv.Scale == pytest.approx(S) and conv.TargetCRS.MapUnit.Name == US_SURVEY_FOOT.name
    names = {u.Name for u in p.ifc_project.UnitsInContext.Units if hasattr(u, "Name")}
    assert {"foot", "square foot", "cubic foot"} <= names  # what PJS001 accepts


def test_map_and_local_round_trip_with_the_scale(proj):
    p = proj
    e, n = ORIGIN[0] + 3000.0, ORIGIN[1] - 2000.0  # survey feet from the origin
    x, y = p.to_local_xy(e, n)
    assert (x, y) == pytest.approx((3000.0 / S, -2000.0 / S))  # a little longer in international feet
    assert x - 3000.0 == pytest.approx(0.006, abs=1e-3)  # 2 ppm: 0.006 ft at 3,000 ft
    assert p.to_map_xy(x, y) == pytest.approx((e, n), abs=1e-9)
    pts = np.array([[e, n, 350.0], [ORIGIN[0], ORIGIN[1], ORIGIN[2]]])
    loc = p.local_points(pts)
    assert loc[1] == pytest.approx([0.0, 0.0, 0.0]) and loc[0, 2] == pytest.approx(50.0)  # heights not scaled
    assert p.map_points(loc) == pytest.approx(pts)
    g = shapely.box(e, n, e + 100, n + 100)
    assert p.geom_to_map(p.geom_to_local(g)).equals_exact(g, 1e-6)
    assert p.geom_to_local(g).area == pytest.approx(100 * 100 / S**2)


def test_dem_terrain_and_sampling_agree_with_the_scale(proj, synthetic_dem):
    """A DEM cell's centre (map) and the terrain point made from it (local) are the same place;
    the grade sampler finds the DEM's own height there."""
    z, gt, nodata = synthetic_dem
    p = proj
    tiles = terrain.dem_to_tiles(z, gt, p, 50.0, nodata=nodata)
    for key, tin in tiles.items():
        terrain.write_tile(p, key, tin, "EXISTING", 50.0)
    x0, dx, _, y0, _, dy = gt
    r, c = 7, 11
    e, n = x0 + (c + 0.5) * dx, y0 + (r + 0.5) * dy
    x, y = p.to_local_xy(e, n)
    pts = np.vstack([t.points for t in tiles.values()])
    hit = np.argmin(np.hypot(pts[:, 0] - x, pts[:, 1] - y))
    assert np.hypot(pts[hit, 0] - x, pts[hit, 1] - y) < 1e-6
    assert pts[hit, 2] + ORIGIN[2] == pytest.approx(z[r, c])
    # (the tiles' points are stored to 0.001 ft, so the sampler's height is within that)
    assert GradeSampler(p).sample([(x, y)])[0] + ORIGIN[2] == pytest.approx(z[r, c], abs=2e-3)


def test_context_and_plants_come_back_where_they_were(proj):
    p = proj
    e, n = ORIGIN[0] + 1500.0, ORIGIN[1] + 800.0
    flat = type("Flat", (), {"sample": lambda self, xy: np.zeros(len(np.atleast_2d(xy)))})()
    line = shapely.LineString([(e, n), (e + 200, n + 50)])
    intake_context.import_layer(p, [line], [{"name": "fence"}], "Fences", {"name": "str"}, grade=flat)
    [el] = context_read.features(p, "Fences")
    back = context_read.feature_geometry_map(p, el)
    assert back.equals_exact(line, 1e-6)
    pine = plants.add_species(p, "Pine")
    tree = plants.add_plant(p, pine, e, n, flat)
    from ridge_core import states

    x, y, _z = states.position(p, tree, "base")
    assert p.to_map_xy(x, y) == pytest.approx((e, n), abs=1e-3)
    outline = zones.outline_from_geometries([shapely.box(e, n, e + 100, n + 100)], ORIGIN, scale=p.map_scale)
    assert outline.area == pytest.approx(100 * 100 / S**2)


def test_an_older_file_in_survey_feet_works_as_before(tmp_path):
    """Before 0.11.1 projects were drawn in survey feet (Scale 1): nothing about them changes."""
    p = RidgeProject.create("Old", EPSG, *ORIGIN)
    conv = p.model.by_type("IfcMapConversion")[0]
    # as 0.11.0 wrote it: the project unit the survey foot, Scale 1
    from ridge_core.units import add_length_unit

    units = p.ifc_project.UnitsInContext
    units.Units = [add_length_unit(p.model, US_SURVEY_FOOT) if getattr(u, "UnitType", "") == "LENGTHUNIT" else u
                   for u in units.Units]  # fmt: skip
    conv.Scale = 1.0
    q = RidgeProject.open(p.save(tmp_path / "old.ifc"))
    assert q.length_unit == US_SURVEY_FOOT and q.map_scale == 1.0
    assert q.to_local_xy(ORIGIN[0] + 3000.0, ORIGIN[1]) == pytest.approx((3000.0, 0.0))
