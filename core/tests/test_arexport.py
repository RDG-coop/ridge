"""The design for augmented reality on site (0.26, Fen 261204): a trimmed, georeferenced IFC of
what is built, and the mark at the standing point of the USDZ."""

import ifcopenshell
import ifcopenshell.validate
import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import arexport, hardscape, pads, plants, sectionviews, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

TILE = 100.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("AR", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def test_a_trimmed_ifc_of_what_is_built(proj, tmp_path):
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 309.0 - p.origin[2])
    hardscape.add(p, hardscape.LINEAR, "Walk", coords=[(-30.0, -20.0, 0.0), (-30.0, 20.0, 0.0)], Width=6.0)
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba")
    for k in range(3):
        plants.place_plant(p, oak, -10.0 + 5 * k, 8.0, grade)
    sectionviews.SectionLine.create(p, "A-A", (-60.0, 0.0), (80.0, 0.0))
    tiles = len(terrain.terrain_view(p, states.BASE, "FINISHED"))
    assert len(terrain.surfaces(p)) > tiles  # (the graded tiles and the ones they replaced)
    before = len(p.model.by_type("IfcAnnotation"))
    out = arexport.site_ifc(p, states.BASE, tmp_path / "site AR.ifc")
    assert len(p.model.by_type("IfcAnnotation")) == before  # (the project itself is left alone)
    assert out["kept"] == {"terrain tiles": tiles, "plants": 3, "hardscape": 1, "objects": 0}
    assert out["dropped"]["drawings and settings"] >= 2 and out["dropped"]["terrain the design replaced"] >= 1
    assert "site AR.ifc written" in arexport.said(out) and "GAMMA AR" in arexport.said(out)
    m = ifcopenshell.open(str(out["path"]))
    assert len(m.by_type("IfcAnnotation")) == 0 and len(m.by_type("IfcPavement")) == 1
    conv = m.by_type("IfcMapConversion")[0]  # georeferenced as the project is
    assert (conv.Eastings, conv.Northings) == pytest.approx(ORIGIN[:2])
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(m, logger)
    assert [s["message"] for s in logger.statements] == []
    # the terrain it holds is the ending terrain: the pad is in it
    q = RidgeProject.open(out["path"])
    assert float(GradeSampler(q, states.BASE).sample(np.array([[30.0, 0.0]]))[0]) == pytest.approx(
        309.0 - p.origin[2], abs=0.05
    )


def test_the_standing_points_mark():
    pts, faces = arexport.standing_marker(0.5)
    pts = np.array(pts)
    assert np.allclose(pts[:, 2], 0.0) and pts[:, 1].max() == pytest.approx(1.6)  # flat; its arrow to the north
    assert abs(pts[:, 0].max() + pts[:, 0].min()) < 1e-9 and all(max(f) < len(pts) for f in faces)
