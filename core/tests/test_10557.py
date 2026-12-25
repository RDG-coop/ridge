"""0.105.57 (Fen 261224): in a section, a building hides what stands behind it."""

import numpy as np
from test_fromscan import E0, H0, N0, site  # noqa: F401 (the fixture)

from ridge_core import fromscan, plants, states, terrain
from ridge_core.fromscan_sample import sample
from ridge_core.hostsession import HostSession


def test_a_building_in_a_section_hides_the_trees_behind_it(site, tmp_path):  # noqa: F811
    """Fen 261224: "In the sections, the buildings cut are seethrough, the section should ideally see the back walls
    of the building, not be transparent and see the trees behind." Every building was drawn first, under every
    plant. Buildings and plants are drawn in one order, the farthest first: a tree behind a building the line
    cuts is drawn before it (and so under it), a tree in front of a far building after it."""
    p = site
    z, gt = np.full((40, 40), 300.0), (E0 - 200.0, 10.0, 0.0, N0 + 200.0, 0.0, -10.0)
    for key, tin in terrain.dem_to_tiles(z, gt, p, 100.0, nodata=-9999.0).items():
        terrain.write_tile(p, key, tin, "EXISTING", 100.0)
    fromscan.bring_in_buildings(p, fromscan.open_run(sample(tmp_path / "site_points.gpkg", E0, N0, H0, version=5)))
    b = fromscan.buildings(p)[0]
    x0, y0, x1, y1 = fromscan.footprint(p, b).bounds
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0

    class Level:
        def sample(self, xy):
            return [0.0] * len(xy)

    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    behind = plants.place_plant(p, oak, cx, y1 + 30.0, Level())  # (beyond the building, seen from the south)
    s = HostSession()
    s.project, s.sid = p, states.BASE

    def order(y):
        """The drawing's filled shapes in the order drawn: "building" or "plant" each."""
        g = s.sections.add_section((x0 - 20.0, y), (x1 + 20.0, y))
        s.sections.set_section_option(g, "depth", 300.0)
        c = s.sections.section_cut(g)
        assert [q for q in c.plants if abs(q["d"] - (cx - x0 + 20.0)) < 1.0], "the tree is in the section"
        rings = {len(r) for q in c.buildings for r in q["seen"]}
        profile = {len(q["profile"]) + 1 for q in c.plants}
        out = []
        for kind, a in s.sections.section_page(g).ops:
            if kind == "poly" and a[4] != "none":
                out.append("building" if len(a[0]) in rings and len(a[0]) not in profile else
                           "plant" if len(a[0]) in profile else "")  # fmt: skip
        return [k for k in out if k], c

    # the line through the building: the tree behind it is drawn first, the building over it
    drawn, c = order(cy)
    assert (c.buildings[-1]["cut"] or c.buildings[0]["cut"]) and drawn.index("plant") < drawn.index("building")
    # the line beyond the building, the tree still beyond the line: the building is on the viewer's side
    drawn, c = order(y1 + 10.0)
    assert "plant" in drawn and "building" not in drawn
    # a tree in front of the building, both beyond the line: the building first, the tree over it
    plants.place_plant(p, oak, cx, y0 - 10.0, Level())
    drawn, c = order(y0 - 20.0)
    assert drawn.index("building") < len(drawn) - 1 - drawn[::-1].index("plant")  # (a plant is drawn after it)
    assert drawn[0] == "plant"  # (the far tree, behind the building: first)
    assert behind is not None
