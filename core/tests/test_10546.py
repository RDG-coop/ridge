"""0.105.46 (Fen 261224): the inside of a building a plan cuts, for a white ground under its plan."""

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)
from test_plans import _session

from ridge_core import structures
from ridge_core.sampling import GradeSampler


def _box(x0, y0, x1, y1, lo, hi):
    v = np.array([[x0, y0, lo], [x1, y0, lo], [x1, y1, lo], [x0, y1, lo],
                  [x0, y0, hi], [x1, y0, hi], [x1, y1, hi], [x0, y1, hi]], float)  # fmt: skip
    return v, [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]


def _area(g) -> float:
    rings = list(shapely.get_parts(g))
    return shapely.Polygon(rings[0].coords, [r.coords for r in rings[1:]]).area


def test_the_inside_of_a_building_a_plan_cuts_is_an_area_of_its_own(flat):  # noqa: F811
    """Fen 261224: "is it possible that when buildings are cut with a plan, that anywhere inside the building has
    the area below it blocked out? For IFC buildings from Architects, I would think it would do this because of the
    floors below the plan cut, but in QGIS, I see the terrain below. My goal is to have anywhere thats cut by a plan
    have a white background to block out the terrain below". The plan's cut says, first, the inside of each
    building: what its parts at the cut and below it cover (never the roof above, whose eaves reach past the walls)
    and what its cut walls close round (a building with no floor)."""
    s = _session(flat)
    z0 = float(np.asarray(GradeSampler(flat).sample(np.array([[10.0, 10.0]])), float)[0])
    # an architect's: four walls a part each, a floor slab under them, a roof wider than the walls above the cut
    house = structures.new_building(flat, "House")
    for k, (a, b, c, d) in enumerate(((5, 5, 25, 5.5), (5, 14.5, 25, 15), (5, 5, 5.5, 15), (24.5, 5, 25, 15))):
        structures.make_part(flat, house, "WALL", f"Wall {k}", *_box(a, b, c, d, z0, z0 + 9))
    structures.make_part(flat, house, "SLAB", "Floor", *_box(5, 5, 25, 15, z0 - 1, z0))
    structures.make_part(flat, house, "ROOF", "Roof", *_box(2, 2, 28, 18, z0 + 9, z0 + 10))
    # one with no floor (from a scan, brought in light): four upright faces that meet at their corners
    shed = structures.new_building(flat, "Shed")
    cs = [(40.0, 5.0), (50.0, 5.0), (50.0, 13.0), (40.0, 13.0)]
    for k in range(4):
        (ax, ay), (bx, by) = cs[k], cs[(k + 1) % 4]
        v = np.array([[ax, ay, z0], [bx, by, z0], [bx, by, z0 + 9], [ax, ay, z0 + 9]], float)
        structures.make_part(flat, shed, "WALL", f"Face {k}", v, [[0, 1, 2, 3]])
    ident = s.kept_add("plans", "plan_draw", shapely.box(0, 0, 60, 30))
    s.kept_set_option("plans", ident, "Elevation", float(flat.origin[2] + z0 + 4.0))
    lines = s.plan_cut_lines()
    assert lines[0][0] == "inside"  # (first: drawn under the rest)
    inside = sorted((g for k, g in lines if k == "inside"), key=_area)
    assert [k for k, _g in lines].index("building") >= len(inside)
    assert len(inside) == 2
    assert _area(inside[0]) == pytest.approx(80.0, abs=0.1)  # (the shed: what its walls close round)
    assert _area(inside[1]) == pytest.approx(200.0, abs=0.1)  # (the house: its floor, not its roof's 416)
    # seen only so far below the cut: a slab further down than that is not under the plan
    s.kept_set_option("plans", ident, "Depth", 0.5)
    structures.make_part(flat, house, "SLAB", "Terrace", *_box(25, 5, 35, 15, z0 - 3, z0 - 2))
    inside = sorted((g for k, g in s.plan_cut_lines() if k == "inside"), key=_area)
    assert _area(inside[-1]) == pytest.approx(200.0, abs=0.1)
    s.kept_set_option("plans", ident, "Depth", 10.0)
    inside = sorted((g for k, g in s.plan_cut_lines() if k == "inside"), key=_area)
    assert _area(inside[-1]) == pytest.approx(300.0, abs=0.1)
    # a plan above all of a building sees it below, within its depth; below all of it, nothing
    s.kept_set_option("plans", ident, "Elevation", float(flat.origin[2] + z0 - 20.0))
    assert not [g for k, g in s.plan_cut_lines() if k == "inside"]
