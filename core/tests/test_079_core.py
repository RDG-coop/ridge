"""0.79.0: what came with Terrain Precision's second pass (Fen 261216)."""

import numpy as np
import pytest

from ridge_core import fromscan, panel, phases, plants, pointclouds
from ridge_core.project import RidgeProject
from ridge_core.units import US_SURVEY_FOOT
from sitecoords import E, N  # (the test site, by distance from its corner)

E0, N0, H0 = E(810), N(950), 900.0


class _Flat:
    def sample(self, xy):
        return np.zeros(len(xy))


def test_point_clouds_leave_out_buildings_and_plants_each_with_its_distance():
    """Fen 261216: "Leave out the buildings, plus a distance buffer, leave out trees with a distance buffer ...
    the point cloud mesh defaults should be voxel side 1 ft, radius 1.5 ft, threshold .25"."""
    p = RidgeProject.create("Cull", 6590, E0, N0, H0, tile_size=100.0, unit=US_SURVEY_FOOT)
    phases.ensure(p)
    el = p.model.createIfcAnnotation(__import__("ifcopenshell").guid.new(), None, "Scan")
    v = pointclouds.view_params(el, p)
    ft = 0.3048 / p.length_unit.metres
    assert v["VoxelSize"] == pytest.approx(1.0 * ft) and v["Radius"] == pytest.approx(1.5 * ft)
    assert v["Threshold"] == 0.25 and not v["CullBuildings"] and not v["CullPlants"]
    keys = [f.key for f, _x in panel.point_cloud_options(p, el).fields]
    assert keys.index("CullBuildings") < keys.index("ShowAs") and keys.index("CullPlants") < keys.index("ShowAs")
    # a 20 x 10 building at (0, 0); a tree at (60, 0)
    c = [(0, 0), (20, 0), (20, 10), (0, 10)]
    walls = [{"a": c[k], "b": c[(k + 1) % 4], "base": 0.0, "top": 10.0, "thickness": 0.5, "id": k + 1}
             for k in range(4)]  # fmt: skip
    fromscan.build_building(p, "Barn", walls)
    oak = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(p, oak, "Tree")
    plants.place_plant(p, oak, 60.0, 0.0, _Flat())
    xy = np.array([[10, 5], [22, 5], [26, 5], [60, 0], [60, 4], [90, 0]], float)
    sid = "base"
    for k, x in (("CullBuildings", True), ("BuildingDistance", 3.0)):
        pointclouds.set_view_param(p, el, k, x)
    v = pointclouds.view_params(el, p)
    assert pointclouds.near(xy, pointclouds.left_out_shapes(p, sid, v)).tolist() == [
        True, True, False, False, False, False]  # fmt: skip
    pointclouds.set_view_param(p, el, "CullBuildings", False)
    pointclouds.set_view_param(p, el, "CullPlants", True)
    pointclouds.set_view_param(p, el, "PlantDistance", 1.0)
    v = pointclouds.view_params(el, p)
    near = pointclouds.near(xy, pointclouds.left_out_shapes(p, sid, v)).tolist()
    assert near[:4] == [False, False, False, True] and near[5] is False
    assert set(pointclouds.CULLS) >= {"CullBuildings", "BuildingDistance", "CullPlants", "PlantDistance"}
