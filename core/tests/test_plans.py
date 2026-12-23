"""Plans (0.71.0, Fen 261215) and the standard list (listkinds) they are the first of."""

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import listkinds, panel, plans, states, structures


def _session(p):
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project, s.sid = p, states.BASE
    return s


def test_a_plan_is_a_standard_list_row_with_its_elevation_and_depth(flat):  # noqa: F811
    """Fen 261215: "If I could draw a rectangle and assign it an elevation, it could cut a plan view through the plane
    looking down. It would want to have a list and be setup just like work areas or section Views"."""
    s = _session(flat)
    k = listkinds.get("plans")
    assert k is not None and k.one_at_a_time and k.adds == ("plan_draw", "plan_work_area", "plan_selected")
    ident = s.kept_add("plans", "plan_draw", shapely.box(0, 0, 40, 30), "Ground floor")
    assert s.ifc_dirty and s.kept_used("plans") == ident  # (a new one is used)
    p = plans.plan(flat, ident)
    g = float(np.asarray(__import__("ridge_core.sampling", fromlist=["GradeSampler"]).GradeSampler(flat).sample(
        np.array([[20.0, 15.0]])), float)[0])  # fmt: skip
    assert p["elevation"] == pytest.approx(g + flat.origin[2] + 4.0, abs=1e-3)  # (4 ft above the ground)
    v = s.kept_options("plans", ident)
    assert [f.key for f, _v in v.fields] == ["Elevation", "Depth", "Ghost", "GhostOpacity"] and v.buttons[0][
        0
    ] == "plan_camera"
    s.kept_set_option("plans", ident, "Elevation", 1234.5)
    s.kept_set_option("plans", ident, "Depth", 10.0)
    assert plans.plan(flat, ident)["elevation"] == 1234.5 and plans.plan(flat, ident)["depth"] == 10.0
    items = s.kept_items("plans")
    assert [(it.id, it.name, it.on) for it in items] == [(ident, "Ground floor", True)]
    assert s.kept_rename("plans", ident, "Upper floor") and plans.plan(flat, ident)["name"] == "Upper floor"
    with pytest.raises(ValueError, match="work area"):
        s.kept_add("plans", "plan_work_area")
    s.workareas.add_work_area(shapely.box(5, 5, 25, 25), "Yard")
    second = s.kept_add("plans", "plan_work_area")
    assert plans.plan(flat, second)["geom"].equals(shapely.box(5, 5, 25, 25)) and s.kept_used("plans") == second
    assert s.kept_remove("plans", second) and s.kept_used("plans") == ""
    assert panel.section("plans").title == "Plans" and panel.tab_of("plans") == "views"  # (0.91.0)
    assert panel.section("sections").title == "Sections"  # (Fen 261215: "rename section views to "Sections"")


def test_a_plans_cut_passes_through_a_building_and_the_ground(flat):  # noqa: F811
    """What QGIS draws: the walls' outline at the plan's level, the ground's line at that height, inside its outline."""
    s = _session(flat)
    b = structures.new_building(flat)
    z0 = float(np.asarray(__import__("ridge_core.sampling", fromlist=["GradeSampler"]).GradeSampler(flat).sample(
        np.array([[10.0, 10.0]])), float)[0])  # fmt: skip
    v = np.array([[0, 0, 0], [10, 0, 0], [10, 8, 0], [0, 8, 0], [0, 0, 9], [10, 0, 9], [10, 8, 9], [0, 8, 9]], float)
    v[:, 2] += z0
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.make_part(flat, b, "WALL", "Box", v + (5.0, 5.0, 0.0), f)
    ident = s.kept_add("plans", "plan_draw", shapely.box(0, 0, 30, 30))
    lines = s.plan_cut_lines()
    kinds = {k for k, _ln in lines}
    assert "building" in kinds
    walls = shapely.union_all([ln for k, ln in lines if k == "building"])
    assert walls.length == pytest.approx(36.0, abs=0.01)  # (the box's outline at 4 ft above the ground)
    # 0.105.24 (Fen 261222: "an audit of the system ... that checks if any systems are not respond to the design
    # states"): the part moved in an iteration: the plan cuts it there where it was put, and in Base where it was;
    # the part itself is drawn by state too (`fromscan.shapes(sid=)`)
    from ridge_core import fromscan, states

    base = s.sid
    part = structures.parts(b)[0]
    it = states.create_state(flat, "Option B", parent=base)
    structures.reshape_in_state(flat, part, it, v + (105.0, 5.0, 0.0), f)

    def cut_at(sid):
        s.sid = sid
        return shapely.union_all([ln for k, ln in s.plan_cut_lines() if k == "building"])

    assert cut_at(base).length == pytest.approx(36.0, abs=0.01) and cut_at(base).bounds[0] == pytest.approx(5.0)
    assert cut_at(it).is_empty  # (out of the plan's outline there: at x 105)
    assert np.asarray(fromscan.shapes(flat, b, it)[0]["verts"])[:, 0].min() == pytest.approx(105.0)
    assert np.asarray(fromscan.shapes(flat, b, base)[0]["verts"])[:, 0].min() == pytest.approx(5.0)
    assert np.asarray(fromscan.shapes(flat, b)[0]["verts"])[:, 0].min() == pytest.approx(5.0)  # (no state: Base's)
    # a whole building moved in an iteration (0.105.24): moved there only; in a Base, everywhere that follows it
    other = states.create_state(flat, "Option C", parent=base)
    assert structures.move(flat, b, 0.0, 40.0, sid=other) == 1
    low = lambda sid: np.asarray(fromscan.shapes(flat, b, sid)[0]["verts"])[:, :2].min(axis=0)  # noqa: E731
    assert low(other) == pytest.approx([5.0, 45.0]) and low(base) == pytest.approx([5.0, 5.0])
    assert low(it) == pytest.approx([105.0, 5.0]) and len(fromscan.shapes(flat, b, other)) == 1
    # a building made in an iteration is of it only; one removed in an iteration is removed there only (0.105.24)
    s.sid = other
    shed = s.structures.new_building("Shed")
    names = lambda sid: [i.name for i in panel.building_items(flat, sid)]  # noqa: E731
    assert "Shed" in names(other) and "Shed" not in names(base) and "Shed" not in names(it)
    s.structures.remove_building(b.GlobalId)  # (Base's building, removed in Option C)
    assert b.Name not in names(other) and b.Name in names(base) and b.Name in names(it)
    assert not [x for x, _p in s.structures.buildings_to_draw() if x == b]
    s.structures.remove_building(shed)  # (made here: gone from the file)
    assert all(x.GlobalId != shed for x in structures.buildings(flat))
    s.sid = base
    assert [x for x, _p in s.structures.buildings_to_draw() if x == b]
    s.kept_set_option("plans", ident, "Elevation", z0 + flat.origin[2] + 20.0)  # (above the box: nothing of it)
    assert not [k for k, _ln in s.plan_cut_lines() if k == "building"]
    s.kept_use("plans", "")
    assert s.plan_cut_lines() == []


def test_work_areas_are_the_standard_list_too(flat):  # noqa: F811
    s = _session(flat)
    ident = s.kept_add("work_areas", "work_area_draw", shapely.box(0, 0, 10, 10), "Yard")
    assert [it.id for it in s.kept_items("work_areas")] == [ident] and s.kept_used("work_areas") == ident
    assert s.kept_rename("work_areas", ident, "Front") and s.kept_items("work_areas")[0].name == "Front"
    s.kept_use("work_areas", "")
    assert s.kept_used("work_areas") == ""
    assert s.kept_remove("work_areas", ident) and not s.kept_items("work_areas")


def test_sections_are_the_standard_list(flat):  # noqa: F811
    """0.74.0 (Fen 261215: "a standard list that has all the standard features, that each list calls"): Sections'
    rows, options, rename, bin and the one cutting go through the standard list; which one cuts is a view setting
    (nothing written)."""
    s = _session(flat)
    k = listkinds.get("sections")
    assert k is not None and k.one_at_a_time and k.eyes and not k.use_writes
    ident = s.sections.add_section((0.0, 0.0), (30.0, 0.0), "Across")
    assert [it.id for it in s.kept_items("sections")] == [ident]
    assert s.kept_options("sections", ident) is not None
    assert s.kept_rename("sections", ident, "Through the yard")
    assert s.kept_items("sections")[0].name == "Through the yard"
    s.ifc_dirty = False
    s.kept_use("sections", ident)
    assert s.sections.section_cutting == ident and s.kept_used("sections") == ident and not s.ifc_dirty
    assert s.kept_remove("sections", ident) and not s.kept_items("sections") and s.sections.section_cutting == ""
