"""0.105.50 (Site E, Fen 261224): a roof's clearing that had lost its building finds it again, and is not its own
shade."""

import numpy as np
import shapely
from test_grading import _session
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import clearing, solarclearing, structures
from ridge_core.sampling import GradeSampler


def test_a_roofs_clearing_with_no_building_finds_the_one_its_faces_are_of(flat):  # noqa: F811
    """Fen 261224 (three iterations, the building and its roof's clearing in another place in each): "the 'clearing
    area' is also acting very strangely, see screenshot, its huge". In the two iterations the clearing's copy had no
    building (OnBuilding empty), so the building under it was counted as its shade (half and more of the year's
    sun) and every tree in reach was cut for a share of the sun that could not be had. At Refresh a clearing taken
    from faces with no building is given the one whose own points its faces' corners are; it is then never its own
    shade, follows it, and is worked out again."""
    p = flat
    p.set_site_latlon(42.4, -72.6)
    s = _session(p)
    z0 = float(np.asarray(GradeSampler(p).sample(np.array([[15.0, 10.0]])), float)[0])
    b = structures.new_building(p, "House")
    lo, hi = z0, z0 + 14.0
    v = np.array([[0, 0, lo], [30, 0, lo], [30, 20, lo], [0, 20, lo],
                  [0, 0, hi], [30, 0, hi], [30, 20, hi], [0, 20, hi]], float)  # fmt: skip
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.make_part(p, b, "WALL", "Box", v, f)
    other = structures.new_building(p, "Barn")  # (one beside it: not the one)
    structures.make_part(p, other, "WALL", "Box", v + (60.0, 0.0, 0.0), f)
    guid = s.clearings.add_clearing(shapely.box(0, 0, 5, 5), "Roof")
    s.kept_set_option("clearing", guid, "Kind", "solar")
    roof = [v[[4, 5, 6, 7]].tolist()]
    s.clearings.use_faces(guid, roof, "")  # (as the file had it: taken from faces, whose building was not said)
    el = p.model.by_guid(guid)
    assert clearing.on_building(el) == "" and clearing.faces_of(el)[1] is None
    before = solarclearing.work_out(p, el, s.sid)
    assert before.buildings >= 1 and before.behind_buildings > 0.2  # (its own building, in its own light)
    assert clearing.building_under(p, el, s.sid) == b.GlobalId
    s.ifc_dirty = False
    s.clearings.follow_buildings()
    el = p.model.by_guid(guid)
    assert clearing.on_building(el) == b.GlobalId and clearing.faces_of(el)[1] is not None and s.ifc_dirty
    assert clearing.stale(el)  # (worked out again at Refresh)
    after = solarclearing.work_out(p, el, s.sid)
    assert after.behind_buildings < before.behind_buildings and after.behind_buildings < 0.05
    # found once: nothing more to do, and one that lies on no building is left alone
    s.ifc_dirty = False
    s.clearings.follow_buildings()
    assert not s.ifc_dirty
    loose = s.clearings.add_clearing(shapely.box(100, 100, 105, 105), "Loose")
    s.kept_set_option("clearing", loose, "Kind", "solar")
    s.clearings.use_faces(
        loose, [[(100, 100, hi + 30), (105, 100, hi + 30), (105, 105, hi + 30), (100, 105, hi + 30)]], ""
    )
    assert clearing.building_under(p, p.model.by_guid(loose), s.sid) == ""
    s.clearings.follow_buildings()
    assert clearing.on_building(p.model.by_guid(loose)) == ""
