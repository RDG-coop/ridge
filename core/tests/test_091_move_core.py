"""0.91.0: a building moved and turned as one (Fen 261217: "I also cant move a building in QGIS, the layer is
locked")."""

import math

import numpy as np
import pytest
import shapely
from test_fromscan import _house, site  # noqa: F401 (the fixture)

from ridge_core import fromscan, structures
from ridge_core.fromscan_sample import write_gpkg


def test_a_building_moves_and_turns_as_one(site, tmp_path):  # noqa: F811
    p = site
    gp = tmp_path / "site_pcc.gpkg"
    write_gpkg(gp, [], *_house())
    fromscan.bring_in_buildings(p, fromscan.open_run(gp), as_="ifc")
    b = fromscan.scanned(p, "building")[0]
    before = fromscan.footprint(p, b)
    c = before.centroid
    n = structures.move(p, b, 12.0, -5.0, math.radians(30.0), (c.x, c.y))
    assert n >= 4  # (its walls, roof, and its openings and what fills them)
    after = fromscan.footprint(p, b)
    want = shapely.affinity.translate(shapely.affinity.rotate(before, 30.0, origin=(c.x, c.y)), 12.0, -5.0)
    assert after.area == pytest.approx(before.area, rel=1e-3)  # (placements are stored rounded)
    assert after.symmetric_difference(want).area < 1e-3 * before.area
    # the windows and doors went with their walls
    shapes = fromscan.shapes(p, b)
    for sh in shapes:
        xy = np.asarray(sh["verts"], float)[:, :2]
        assert shapely.contains_xy(want.buffer(2.0), xy[:, 0], xy[:, 1]).all(), sh["name"]
