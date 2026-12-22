"""Phase 1 tests on the real RDG test site. Skipped unless RIDGE_SITE_DATA is set."""

import os
import sys
import time

import ifcopenshell.geom
import pytest

from ridge_core import plants, terrain
from ridge_core.intake import context
from ridge_core.intake.readers import read_vector, write_vector
from ridge_core.project import RidgeProject
from ridge_core.units import INTERNATIONAL_FOOT, US_SURVEY_FOOT_M
from sitecoords import E, N  # (the test site, by distance from its corner)

DATA = os.environ.get("RIDGE_SITE_DATA")
pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA to the site data folder")
PAD = (E(540), N(725), E(610), N(775))


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
    from build_site import build

    out = tmp_path_factory.mktemp("site") / "site.ifc"
    build(DATA, str(out), pad_box=PAD, log=lambda *a: None)
    t0 = time.perf_counter()
    p = RidgeProject.open(out)
    p.open_seconds = time.perf_counter() - t0
    return p


def test_units_and_crs(site):
    assert site.epsg == 6590 and site.length_unit == INTERNATIONAL_FOOT  # (0.11.1: on a survey-foot CRS)
    assert site.map_scale == pytest.approx(0.3048 / US_SURVEY_FOOT_M)


def test_terrain(site):
    from ridge_core import states

    existing = terrain.surfaces(site, "EXISTING")
    assert len(existing) > 20 and all(terrain.tile_key(e) for e in existing)
    base = terrain.terrain_view(site, states.BASE)
    it = terrain.terrain_view(site, states.state_by_name(site, "Iteration 1"))
    assert set(base) == set(it) and any(base[k] != it[k] for k in base)


@pytest.mark.parametrize(
    "name", ["Buildings_261010", "Driveway_261010", "Road_261010", "Estimated Property Boundary_260924"]
)
def test_shapefile_roundtrip(site, name, tmp_path):
    g0, r0, s0, epsg = read_vector(os.path.join(DATA, name + ".shp"))
    g1, r1, s1 = context.export_layer(site, name)
    assert s1 == s0 and len(g1) == len(g0)
    for a, b in zip(g0, g1):
        assert a.symmetric_difference(b).area < 1e-6 * max(a.area, 1)
    for a, b in zip(r0, r1):
        for k in s0:
            va, vb = context._clean(a[k]), b[k]
            assert va == vb or (isinstance(va, float) and vb is not None and abs(va - vb) < 1e-9), (k, va, vb)
    out = tmp_path / f"{name}.shp"
    write_vector(str(out), g1, r1, s1, epsg)
    g2, r2, _, _ = read_vector(str(out))
    assert all(a.symmetric_difference(b).area < 1e-6 * max(a.area, 1) for a, b in zip(g0, g2))


def test_plants_instanced_and_draped(site):
    from ridge_core import states
    from ridge_core.sampling import GradeSampler

    ps = [p for p in plants.plants(site) if states.visible(site, p, states.BASE)]
    assert len(ps) == 5
    grade = GradeSampler(site)
    for p in ps:
        rep = p.Representation.Representations[0]
        assert rep.Items[0].is_a("IfcMappedItem")  # instanced, not copied
        x, y, z = plants.plant_xyz(p)
        assert abs(grade.sample([(x, y)])[0] - z) < 1e-6  # sits on finished grade


def test_engine_tessellates_everything(site):
    s = ifcopenshell.geom.settings()
    for el in [p for p in plants.plants(site) if p.Representation] + terrain.surfaces(site, "NEW")[:3]:
        if el.Representation is not None:
            assert len(ifcopenshell.geom.create_shape(s, el).geometry.verts) > 0


def test_open_time(site):
    print(f"\n  reopen {site.open_seconds:.1f}s")
    assert site.open_seconds < 30
