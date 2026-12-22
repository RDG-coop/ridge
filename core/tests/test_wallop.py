"""The Retaining Wall operation (0.45, Fen 261210 14:42/14:51): an Alignment used as a retaining wall between two
operations whose limits of grading overlap; each side keeps its own grade up to the wall, and the wall is built from
the lower side's grade to the higher's."""

import numpy as np
import pytest
import shapely
from test_grading import _session, proj, z_at  # noqa: F401 (the fixture)

from ridge_core import grading, operations, phases, regrade, retaining, states, wallop
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler


def _two_pads_and_a_wall(p):
    g = float(z_at(p, [[0.0, 0.0]])[0])
    high = grading.add_area(p, shapely.box(-30, -10, -12, 10), g + 4.0, name="Pickleball")
    low = grading.add_area(p, shapely.box(12, -10, 30, 10), g - 4.0, name="Path")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    return high, low, wall


def test_each_side_keeps_its_own_grade_up_to_the_wall(proj):  # noqa: F811
    p = proj
    high, low, wall = _two_pads_and_a_wall(p)
    assert wallop.is_wall(wall) and not wallop.is_wall(high)
    nb = wallop.neighbors(p, wall, states.BASE)
    assert nb["left"] == [high] and nb["right"] == [low]  # (the line runs north: the west is its left)
    assert wallop.problems(p, wall, states.BASE) == []
    refresh(p)
    from ridge_core import phases

    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    g = GradeSampler(p, states.BASE)
    # (0.48, Fen 261211: "The pad should go flat to the base of the retaining wall, and from the top of the
    # retaining wall the terrain should go straight across to the edge of the path above": each base carried to it)
    zg = float(z_at(p, [[0.0, 0.0]])[0])
    for x, el, base in ((-6.0, high, zg + 4.0), (6.0, low, zg - 4.0)):
        xy = np.array([[x, 0.0]])
        assert g.sample(xy)[0] == pytest.approx(base, abs=0.15), el.Name  # its base's grade, flat to the wall
    del start
    assert g.sample([[-1.0, 0.0]])[0] - g.sample([[1.0, 0.0]])[0] > 0.3  # a step at the wall
    beyond = np.array([[0.0, 30.0]])  # past its end: graded as before (the two operations as they run)
    assert np.isfinite(g.sample(beyond)[0])
    [w] = retaining.all_walls(p, states.BASE)
    assert w.linear == wall and w.thickness == pytest.approx(0.67, abs=0.01)
    assert _height_at(w, 0.0, p) == pytest.approx(8.0 + 0.5, abs=0.3)  # (base to base, plus its cap)


def test_the_walls_options_say_what_it_divides_and_when_it_is_out_of_order(proj):  # noqa: F811
    p = proj
    high, low, wall = _two_pads_and_a_wall(p)
    s = _session(p)
    v = s.operation_options(wall.GlobalId)
    assert [f.key for f, _v in v.fields] == list(wallop.OPTION_KEYS)
    assert any("On its left: A1" in t for t in v.lines) and any("On its right: A2" in t for t in v.lines)
    operations.move(p, wall, states.BASE, -2)  # first in the list: before the operations it divides
    assert any("Put it below" in t for t in wallop.problems(p, wall, states.BASE))
    grading.edit(p, wall, states.BASE, Role="grade")
    assert not wallop.is_wall(wall)


def test_an_alignment_is_made_a_wall_from_its_options(proj):  # noqa: F811
    p = proj
    high, low, wall = _two_pads_and_a_wall(p)
    grading.edit(p, wall, states.BASE, Role="grade")
    s = _session(p)
    s.set_operation_option(wall.GlobalId, "Role", "wall")
    s.set_operation_option(wall.GlobalId, "WallThickness", 1.0)
    el = p.model.by_guid(wall.GlobalId)
    assert wallop.is_wall(el) and grading.params(el)["WallThickness"] == pytest.approx(1.0)
    prev = s.rails.rail_preview(guids=[wall.GlobalId, high.GlobalId])
    # (no rails of its own; 0.55: its two faces, and how far it grades on each side)
    assert set(prev[wall.GlobalId]["lines"]) == {"Armature", "BaseEdge", "DaylightLine"}


# 0.48 (Fen 261211: "build those retaining wall features now so the retaining wall system is fully built"; agreed
# 261210 14:51: a station's top or foot, the face by station, each end's taper; a wall across a base said)


def _long_pads_and_a_wall(p):
    g = float(z_at(p, [[0.0, 0.0]])[0])
    high = grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="Pickleball")
    low = grading.add_area(p, shapely.box(3, -40, 30, 40), g - 4.0, name="Path")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    return g, high, low, wall


def _station(p, wall, d):
    from ridge_core import stations

    lay = stations.layout(p, wall)
    el, key = stations.add(p, wall, states.BASE, kind=stations.NUMBER, station=lay.start + d)
    return el, key


def _behind(p, y, x=-1.0):
    return float(GradeSampler(p, states.BASE).sample([[x, y]])[0])


def test_a_station_sets_the_walls_top_and_the_ground_meets_its_grade_again(proj):  # noqa: F811
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    before = _behind(p, 0.0)
    far = _behind(p, 0.0, x=-14.0)
    s = _session(p)
    wall, key = _station(p, wall, 20.0)  # (the middle)
    oz = p.origin[2]
    v = s.alignments.station_options(wall.GlobalId, key)
    rows = {f.key: (f, val) for f, val in v.fields}
    assert list(rows)[-4:] == ["wall_heights", "wall_top", "wall_foot", "wall_face"]
    assert "section" not in rows and "grade_by" not in rows  # (a wall grades nothing of its own)
    assert rows["wall_top"][0].inherited and rows["wall_top"][1] == pytest.approx(before + oz, abs=0.5)
    s.alignments.set_station_value(wall.GlobalId, key, "wall_top", before + oz + 2.0)  # 2 ft higher here
    wall = p.model.by_guid(wall.GlobalId)
    rows = {f.key: (f, val) for f, val in s.alignments.station_options(wall.GlobalId, key).fields}
    assert rows["wall_heights"][1] == "top" and not rows["wall_top"][0].inherited
    refresh(p)
    # (0.54: at the wall's back face its top; from there straight across to the pad's edge, 3 ft from the line)
    assert _behind(p, 0.0, x=-0.36) == pytest.approx(before + 2.0, abs=0.05)
    assert _behind(p, 0.0) == pytest.approx(before + 2.0 * (1 - 0.665 / 2.665), abs=0.1)
    assert _behind(p, 0.0, x=-3.5) == pytest.approx(before, abs=0.05)  # the pad itself: untouched
    assert _behind(p, 0.0, x=-14.0) == pytest.approx(far, abs=0.01)
    [w] = retaining.all_walls(p, states.BASE)
    s.alignments.set_station_value(wall.GlobalId, key, "wall_heights", "")  # (inherited again)
    refresh(p)
    assert _behind(p, 0.0) == pytest.approx(before, abs=0.05)
    assert w.height > 0


def test_a_station_sets_the_foot(proj):  # noqa: F811
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    front = _behind(p, 0.0, x=2.0)
    s = _session(p)
    wall, key = _station(p, wall, 20.0)
    rows = {f.key: (f, val) for f, val in s.alignments.station_options(wall.GlobalId, key).fields}
    inherited = rows["wall_foot"][1]
    assert inherited == pytest.approx(g - 4.0 + p.origin[2], abs=0.2)  # (the path's base, carried to the wall)
    s.alignments.set_station_value(wall.GlobalId, key, "wall_foot", inherited - 1.5)
    refresh(p)
    # (0.54: the foot at the wall's face, then straight across to the path's edge, 3 ft from the line)
    assert _behind(p, 0.0, x=0.36) == pytest.approx(front - 1.5, abs=0.05)
    assert _behind(p, 0.0, x=2.0) == pytest.approx(front - 1.5 * (1 - 1.665 / 2.665), abs=0.1)
    assert _behind(p, 0.0, x=3.5) == pytest.approx(front, abs=0.05)
    del front
    front = _behind(p, 0.0, x=2.0)


def test_the_face_set_at_a_station_stops_the_flipping(proj):  # noqa: F811
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    assert retaining.all_walls(p, states.BASE)  # (the high pad on the left: the face on the right, automatic)
    s = _session(p)
    wall, key = _station(p, wall, 0.0)
    # (the left is the higher side: only its cap)
    s.alignments.set_station_value(wall.GlobalId, key, "wall_face", "left")
    refresh(p)
    # (0.54, Fen 261212: where there is nothing to retain the wall disappears; until then it ran its whole drawn
    # length at its cap) and the ground is left as the two operations graded it
    assert retaining.all_walls(p, states.BASE) == []
    s.alignments.set_station_value(wall.GlobalId, key, "wall_face", "right")
    refresh(p)
    [w] = retaining.all_walls(p, states.BASE)
    assert _height_at(w, 0.0, p) > 7.0


def _ends(p, wall, **kw):
    grading.edit(p, wall, states.BASE, **kw)
    refresh(p)
    return retaining.all_walls(p, states.BASE)


def _height_at(w, y, p):
    """The wall's height above the ground in front of it near y (0.59.0: its body goes on below to a level bottom)."""
    v = w.verts
    near = v[np.abs(v[:, 1] - y) < 0.6]
    if not len(near):
        return 0.0
    foot = min(_behind(p, y, x=-0.36), _behind(p, y, x=0.36))
    return max(float(near[:, 2].max()) - foot, 0.0)


def test_at_each_end_the_two_sides_meet_at_a_height_each_at_its_own_slope(proj):  # noqa: F811
    """0.55 (Fen 261212): "There should ideally be a setting for the grade in front of the wall to taper up, and the
    grade behind the wall to taper down ... there would be a height where they meet at the end ... The ground
    always has to meet at the end of the retaining wall"; "by default lets say halfway and taper at a 1:3 slope
    (lets do it by the slope rather than distance)"; "One slope for in front, one for behind"."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)  # (the pads 8 ft apart in height; the wall from y -20 to 20)
    [w] = _ends(p, wall, WallCap=0.0)

    def back(y):
        return _behind(p, y, x=-0.36)

    def front(y):
        return _behind(p, y, x=0.36)

    # by default: they meet halfway, each at 1 in 3 (so over 12 ft: 4 ft of height each)
    assert back(-19.99) == pytest.approx(g, abs=0.05) and front(-19.99) == pytest.approx(g, abs=0.05)
    assert back(-14.0) == pytest.approx(g + 2.0, abs=0.05) and front(-14.0) == pytest.approx(g - 2.0, abs=0.05)
    assert back(-7.0) == pytest.approx(g + 4.0, abs=0.05) and front(-7.0) == pytest.approx(g - 4.0, abs=0.05)
    assert _height_at(w, 0.0, p) == pytest.approx(8.0, abs=0.1) and _height_at(w, -14.0, p) == pytest.approx(
        4.0, abs=0.3
    )
    assert _height_at(w, -19.9, p) < 0.3  # the wall runs out where the two sides meet
    # its own height and its own two slopes, at one end only
    [w] = _ends(p, wall, WallStartMeet=25.0, WallStartSlopeBehind=1.0, WallStartSlopeFront=4.0)
    # (1 in 1 is steep for a mesh refined at the terrain's own 1 ft spacing: within 0.1 ft just beside the end)
    assert back(-19.99) == pytest.approx(g - 2.0, abs=0.1) and front(-19.99) == pytest.approx(g - 2.0, abs=0.1)
    assert back(-17.0) == pytest.approx(g + 1.0, abs=0.06)  # 1 in 1: 3 ft up over 3 ft
    assert front(-16.0) == pytest.approx(g - 3.0, abs=0.06)  # 1 in 4: 1 ft down over 4 ft
    assert back(19.99) == pytest.approx(g, abs=0.05)  # (the other end as it was)
    # past its end: full height for its drawn length, the meeting beyond it by what the slopes need (12 ft)
    [past] = _ends(p, wall, WallStart="outside", WallStartMeet=50.0, WallStartSlopeBehind=3.0,
                   WallStartSlopeFront=3.0)  # fmt: skip
    assert past.verts[:, 1].min() == pytest.approx(-32.0, abs=0.2)
    assert _height_at(past, -19.5, p) == pytest.approx(8.0, abs=0.3)
    assert _height_at(past, -26.0, p) == pytest.approx(4.0, abs=0.4)
    assert back(-31.9) == pytest.approx(g, abs=0.1) and front(-31.9) == pytest.approx(g, abs=0.1)
    # a slope of 0: that side does not taper (the wall stops square on it)
    _ends(p, wall, WallStart="inside", WallStartSlopeBehind=0.0, WallStartSlopeFront=0.0)
    assert back(-19.5) == pytest.approx(g + 4.0, abs=0.06) and front(-19.5) == pytest.approx(g - 4.0, abs=0.06)


def test_a_stepped_top_is_level_and_steps_straight_down(proj):  # noqa: F811
    """0.55 (Fen 261212): "Steps should mean that the top of the wall is always flat and as it goes down, it steps
    down straight the distance of the step height"; "once the terrain behind cleared the next step down, it could
    step down"; "a pulldown at the top just above wall thickness that offers Stepped or Follow Grade with the
    latter being the default"; "If steps are turned off, the step height input shouldnt show"."""
    from ridge_core import panel

    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    s = _session(p)
    fields = {f.key: (f, v) for f, v in s.operation_options(wall.GlobalId).fields}
    assert list(fields)[:2] == ["WallTop", "WallType"] and fields["WallTop"][1] == "grade"  # (0.57.0: Type)
    shown = {k: v for k, (_f, v) in fields.items()}
    assert not panel.depends_met(fields["WallStepHeight"][0], shown)  # (Follows the grade: no step height shown)
    assert panel.depends_met(fields["WallStepHeight"][0], {**shown, "WallTop": "step"})
    [w] = _ends(p, wall, WallTop="step", WallStepHeight=1.0, WallCap=0.0)
    v = w.verts
    tops = np.unique(np.round(v[:, 2], 3))
    tops = tops[tops > g + 0.5]  # (above where the two sides meet: the tops)
    highest = tops.max()
    assert highest == pytest.approx(g + 4.0, abs=0.02)
    whole = (highest - tops) % 1.0
    assert np.all((whole < 0.02) | (whole > 0.98)), tops  # every level a whole number of steps below its highest
    # never below the ground it retains, and no more than a step above it
    for y in np.linspace(-19.0, 19.0, 39):
        near = v[np.abs(v[:, 1] - y) < 0.51]
        top = near[:, 2].max()
        ground = _behind(p, y, x=-0.36)
        assert ground - 0.35 <= top <= ground + 1.0 + 0.35, (y, top, ground)  # (the ground a foot along: 1 in 3)
    # the ground behind is NOT stepped
    ys = np.linspace(-19.9, -8.0, 120)
    z = np.asarray(GradeSampler(p, states.BASE).sample(np.column_stack([np.full(120, -0.36), ys])), float)
    assert np.abs(np.diff(z)).max() < 0.08
    # a wall from before 0.55 whose end "Steps down": its top is stepped
    grading.edit(p, wall, states.BASE, WallTop="grade", WallStart="step")
    assert wallop.settings(p, p.model.by_guid(wall.GlobalId))["top"] == "step"
    assert wallop.settings(p, p.model.by_guid(wall.GlobalId))["start"]["kind"] == "inside"


def test_the_walls_body_turns_its_corner(proj):  # noqa: F811
    """0.55 (Fen 261212): "The corner of the retaining wall ends up missing the corner". Its body was set out square
    to each stretch: at a bend the outside was cut short and the inside folded over itself. Both faces turn the
    corner on the corner's own line now, as the footprint cut into the terrain does."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-40, -40, -6, 40), g + 4.0, name="High")
    grading.add_area(p, shapely.box(8, -40, 40, 40), g - 4.0, name="Low")
    wall = grading.add_linear(p, np.array([[-3.0, -20.0, g], [3.0, 0.0, g], [-3.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall", WallThickness=1.0)
    refresh(p)
    [w] = retaining.all_walls(p, states.BASE)
    foot = shapely.LineString([(-3, -20), (3, 0), (-3, 20)]).buffer(0.5, cap_style="flat", join_style="mitre")
    corner = max(foot.exterior.coords, key=lambda c: c[0])  # the outside of the bend
    assert shapely.distance(shapely.Point(corner), shapely.MultiPoint(w.verts[:, :2])) < 0.02  # it reaches its corner
    assert np.all(shapely.distance(foot, shapely.points(w.verts[:, :2])) < 0.02)  # and nothing of it is outside


def test_a_wall_and_its_stations_have_a_fillet(proj):  # noqa: F811
    """0.55 (Fen 261212): "Both the individual stations and the overall wall should have a fillet option"."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-40, -40, -8, 40), g + 4.0, name="High")
    wall = grading.add_linear(p, np.array([[-3.0, -20.0, g], [3.0, 0.0, g], [-3.0, 20.0, g]]), name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall")
    s = _session(p)
    fields = {f.key: f for f, _v in s.operation_options(wall.GlobalId).fields}
    assert "Fillet" in fields and not fields["Fillet"].group  # (among its own settings, not under Advanced)
    assert len(wallop.line_of(wall)) == 3
    s.set_operation_option(wall.GlobalId, "Fillet", 6.0)
    wall = s._operation(wall.GlobalId)
    assert len(wallop.line_of(wall)) > 6  # its corner rounded
    wall, key = _station(p, wall, 10.0)
    keys = [f.key for f, _v in s.alignments.station_options(wall.GlobalId, key).fields]
    assert "st_fillet_by" in keys and "st_fillet" in keys
    assert keys[-4:] == ["wall_heights", "wall_top", "wall_foot", "wall_face"]
    refresh(p)
    assert retaining.all_walls(p, states.BASE)


def test_the_rail_preview_shows_a_walls_faces_and_how_far_it_grades(proj):  # noqa: F811
    """0.55 (Fen 261212: "Your rail preview idea is great, please implement!"): before Refresh, the wall's two faces
    at their heights and, on each side, the edge of what it will grade: the first base it meets."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    s = _session(p)
    lines = s.rails.rail_preview(guids=[wall.GlobalId])[wall.GlobalId]["lines"]
    faces = lines["BaseEdge"]
    assert len(faces) == 2
    assert np.allclose(sorted(float(np.median(f[:, 0])) for f in faces), [-0.335, 0.335], atol=0.01)
    zs = sorted(round(float(f[len(f) // 2, 2] - g), 1) for f in faces)
    assert zs == [-4.0, 4.0]  # (in the middle of its length: the two pads' grades)
    edges = [e for e in lines["DaylightLine"] if len(e) > 2]
    assert sorted(round(float(np.median(e[:, 0])), 1) for e in edges) == [-3.0, 3.0]  # the two pads' near edges


def test_a_wall_across_a_base_is_said(proj):  # noqa: F811
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -10, 10, 10), g + 4.0, name="Pickleball")
    grading.add_area(p, shapely.box(14, -10, 30, 10), g - 4.0, name="Path")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    said = wallop.problems(p, wall, states.BASE)
    assert any("crosses" in t and "base" in t for t in said)


def test_the_panel_and_the_core_name_the_same_ends():
    from ridge_core import panel

    assert (
        dict(panel.WALL_ENDS) == dict(wallop.ENDS) and panel.WALL_ENDS[0][0] == "inside"
    )  # (0.54: the default first)
    keys = {f.key for f in panel.FIELDS["Station"]}
    assert {"wall_heights", "wall_top", "wall_foot", "wall_face"} <= keys


def test_retaining_wall_is_its_own_kind_in_the_add_menu_and_the_list(proj):  # noqa: F811
    """Fen 261211: "add 'Retaining wall' along side Aligment, Area, etc in the main add menu"."""
    from ridge_core import panel

    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    s = _session(p)
    assert panel.LABELS["add_wall"] == "Retaining wall" and panel.TIPS["add_wall"]
    s.alignments.pending_walls += 1  # (the menu's Retaining wall, then a line drawn)
    el = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Alignment")
    s.alignments.made_linear(el)
    assert wallop.is_wall(p.model.by_guid(el.GlobalId)) and s.alignments.pending_walls == 0
    el2 = grading.add_linear(p, np.array([[5.0, -20.0, g], [5.0, 20.0, g]]), name="Alignment")
    s.alignments.made_linear(el2)  # (nothing asked for: an Alignment)
    assert not wallop.is_wall(p.model.by_guid(el2.GlobalId))
    kinds = {it.id: it.kind for it in panel.operation_items(p, states.BASE)}
    assert kinds[el.GlobalId] == "Wall" and kinds[el2.GlobalId] == "Linear"


def test_a_wall_is_written_only_when_it_changed_and_stray_copies_are_removed(proj):  # noqa: F811
    """0.50 (review 261211, on Site A): a Refresh with nothing changed made every wall's shape again (57
    entities out, 68 in: the file grew by 11 each time, its numbers changed, and the model counted as changed so
    Blender drew everything again); and Ridge for Blender wrote the wall it had drawn into the IFC as a new object
    at every Refresh and Save ("Retain (retaining wall)", ".001" …)."""
    from ridge_core import objects, pset_cache
    from ridge_core.project import Chunk

    p = proj
    high, _low, _wall = _two_pads_and_a_wall(p)
    refresh(p)
    [el] = retaining.elements(p)
    ids = {e.id() for e in p.model}
    writes = pset_cache.writes(p.model)
    assert retaining.write_bodies(p) == 1
    assert {e.id() for e in p.model} == ids and pset_cache.writes(p.model) == writes  # nothing touched
    refresh(p)
    assert {e.id() for e in p.model} == ids
    # it changed: written again, the old shape gone with it (no more entities than before)
    grading.edit(p, high, states.BASE, Elevation=float(grading.params(high)["Elevation"]) + 2.0)
    refresh(p)
    [el2] = retaining.elements(p)
    assert el2.GlobalId == el.GlobalId and {e.id() for e in p.model} != ids
    # (the old shape gone with it. 0.56: a higher wall has longer tapers and so more faces, so the file is not the
    # very size it was; what matters is that it does not grow at a Refresh with nothing changed)
    size = sum(1 for _ in p.model)
    assert abs(size - len(ids)) < 60
    refresh(p)
    assert sum(1 for _ in p.model) == size
    # the copies Blender wrote before 0.50: out at open, and only those
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]])
    t = np.array([[0, 1, 2], [0, 1, 3], [1, 2, 3], [0, 2, 3]])
    for name in ("Wall (retaining wall)", "Wall (retaining wall).001", "Wall (retaining wall).014"):
        objects.add_mesh_element(p, Chunk.HARDSCAPE, name, v, t, np.eye(4))
    kept = objects.add_mesh_element(p, Chunk.HARDSCAPE, "Garden wall", v, t, np.eye(4))
    assert retaining.remove_strays(p) == 3
    assert [e.Name for e in objects.mesh_elements(p)] == [kept.Name] and retaining.elements(p) == [el2]
    assert retaining.remove_strays(p) == 0


# ---- 0.54 (Fen 261212, after testing on Site A): the wall's faces are break lines; it changes only a band


def _tiles(p):
    """The finished terrain's tiles {key: Tin}."""
    from ridge_core.terrain import read_surface, terrain_view

    return {k: read_surface(el) for k, el in terrain_view(p, states.BASE).items()}


def _switch(p, el, on):
    operations.set_value(p, el, states.BASE, "enabled", bool(on))


def _across(p, y, xs):
    return np.asarray(GradeSampler(p, states.BASE).sample(np.column_stack([xs, np.full(len(xs), y)])), float)


def test_the_ground_is_flat_up_to_both_faces_and_drops_at_the_wall(proj):  # noqa: F811
    """Fen 261212: "the slope drops down into the back of the retaining wall on the high end and creates odd sloped
    grading at the low end": the wall only re-heighted the terrain's own points, so the drop was smeared over the
    triangles straddling it. Its two faces are break lines now: flat to a hair from each face, the whole drop
    within its thickness."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    t = 0.67
    for y in (-6.0, 0.0, 3.3, 6.1):  # (0.55: each end's taper is 12 ft here; between them)
        back = _across(p, y, [-2.9, -2.0, -1.0, -0.5, -t / 2 - 0.01])
        front = _across(p, y, [t / 2 + 0.01, 0.5, 1.0, 2.0, 2.9])
        # (within 0.05 ft, about half an inch: the mesh is refined to 0.02 ft at its own grid's points)
        assert np.allclose(back, g + 4.0, atol=0.05), (y, back)  # the pad's grade, flat to the back face
        assert np.allclose(front, g - 4.0, atol=0.05), (y, front)  # the path's, flat to the foot
        assert back[-1] == pytest.approx(g + 4.0, abs=0.01) and front[0] == pytest.approx(g - 4.0, abs=0.01)


def test_an_operation_that_wraps_round_the_wall_still_grades_its_own_side(proj):  # noqa: F811
    """Fen 261212: "That odd jagged bump out appears far to the left when the retaining wall grading is on." On
    Site A the Pickleball Path, the wall's neighbor on the right, comes round in a hairpin to its left; the
    wall graded everything within 150 ft of its left side again without the path (it was "on the right"), and the
    path's own grading there was gone. Which operation the wall holds back is decided point by point now: only
    where the way from the point to the operation's base crosses the wall."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High pad")
    path = grading.add_linear(
        p, np.array([[8.0, -45.0, g - 4.0], [8.0, 60.0, g - 4.0], [-60.0, 60.0, g - 4.0], [-60.0, -45.0, g - 4.0]]),
        name="Path with a hairpin")  # fmt: skip
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    assert path in wallop.neighbors(p, wall, states.BASE)["right"]
    xs, ys = np.linspace(-90, 40, 131), np.linspace(-70, 80, 151)
    xy = np.array([(x, y) for y in ys for x in xs])
    _switch(p, wall, False)
    refresh(p)
    without = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    _switch(p, wall, True)
    refresh(p)
    with_wall = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    moved = np.abs(with_wall - without) > 0.02
    assert moved.any()  # (beside the wall)
    # round the path's far leg (x -60) and its cross leg (y 60) nothing moved: the path grades its own side there
    far_leg = (xy[:, 0] < -45.0) | (xy[:, 1] > 45.0)
    assert not (moved & far_leg).any(), xy[moved & far_leg][:5]
    assert _behind(p, 0.0, x=-60.0) == pytest.approx(g - 4.0, abs=0.05)  # the far leg's base, as the path graded it
    assert _behind(p, 0.0, x=-15.0) == pytest.approx(g + 4.0, abs=0.02)  # the pad whole, up to the wall
    assert _behind(p, 0.0, x=-0.36) == pytest.approx(g + 4.0, abs=0.02)


def test_top_and_foot_offsets_move_the_wall_and_the_ground_beside_it(proj):  # noqa: F811
    """Fen 261212: "an option to offset the top of the retaining wall up or down from its default height ... for
    the whole wall under the main options", "which would affect the grading above and the same below for the
    bottom"."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    s = _session(p)
    [w0] = _ends(p, wall, WallCap=0.0)
    h0 = _height_at(w0, 0.0, p)
    s.set_operation_option(wall.GlobalId, "WallTopOffset", 1.0)
    s.set_operation_option(wall.GlobalId, "WallFootOffset", -0.5)
    wall = s._operation(wall.GlobalId)
    refresh(p)
    assert _behind(p, 0.0, x=-0.36) == pytest.approx(g + 4.0 + 1.0, abs=0.03)  # the ground behind, up with its top
    assert _behind(p, 0.0, x=0.36) == pytest.approx(
        g - 4.0 - 0.5, abs=0.03
    )  # the ground in front, down with its foot
    assert _behind(p, 0.0, x=-3.5) == pytest.approx(g + 4.0, abs=0.02) and _behind(p, 0.0, x=3.5) == pytest.approx(
        g - 4.0, abs=0.02
    )  # (the bases themselves untouched)
    [w1] = retaining.all_walls(p, states.BASE)
    assert _height_at(w1, 0.0, p) == pytest.approx(h0 + 1.5, abs=0.05)
    v = s.operation_options(wall.GlobalId)
    assert {f.key: val for f, val in v.fields}["WallTopOffset"] == pytest.approx(1.0)


def test_every_wall_option_is_kept_through_refresh_save_and_reopening(proj, tmp_path):  # noqa: F811
    """Fen 261212: "Start and end type reset after each refresh". Choosing one failed outright (the word was taken
    for a number) and the failure went unsaid."""
    from ridge_core.project import RidgeProject

    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    s = _session(p)
    want = {"WallTop": "step", "WallThickness": 1.0, "WallCap": 0.25, "WallTopOffset": 0.4, "WallFootOffset": -0.3,
            "WallStepHeight": 0.5, "Fillet": 2.0, "WallDaylight": 2.5,
            "WallGrades": "relative", "WallSlopeUpper": 2.0, "WallSlopeLower": 3.0,
            "WallType": "neighbors", "WallRetains": "right", "WallFreeTop": "even", "WallHeight": 4.0,  # (0.57.0)
            "WallEmbedment": 1.5, "WallBottom": "flat", "WallBottomStep": 0.5, "WallFootingDepth": 1.0,  # (0.59.0)
            "WallToe": 2.0, "WallHeel": 1.5, "WallBatter": 4.0, "WallBehindSection": "Crown",
            "WallFrontSection": "Swale",
            "WallTopStartZ": 101.5, "WallTopEndZ": 103.0, "WallBenchBehind": 2.0, "WallBenchBehindSlope": -2.0,
            "WallDaylightBehind": 2.0, "WallBenchFront": 1.5, "WallBenchFrontSlope": 3.0, "WallDaylightFront": 4.0,
            "WallStart": "outside", "WallStartMeet": 30.0, "WallStartSlopeBehind": 2.0, "WallStartSlopeFront": 4.0,
            "WallEnd": "inside", "WallEndMeet": 70.0, "WallEndSlopeBehind": 5.0, "WallEndSlopeFront": 1.5}  # fmt: skip
    assert set(want) == set(wallop.OPTION_KEYS)
    for k, v in want.items():
        s.set_operation_option(wall.GlobalId, k, v)

    def stored(project):
        el = next(e for e in grading.elements(project, sid=states.BASE) if wallop.is_wall(e))
        prm = grading.params(el)
        return {k: prm[k] for k in want}

    assert stored(p) == pytest.approx(want)
    refresh(p)
    assert stored(p) == pytest.approx(want)
    shown = {f.key: val for f, val in s.operation_options(wall.GlobalId).fields}
    assert shown == pytest.approx(want)
    path = tmp_path / "walls.ifc"
    p.save(path)
    assert stored(RidgeProject.open(path)) == pytest.approx(want)


def test_use_is_gone_from_walls_and_alignments(proj):  # noqa: F811
    """Fen 261212: "I dont see how the grade its own base is useful or applicable for a retaining wall". Retaining
    wall is its own kind in the + menu; the pulldown that switched an Alignment into one is gone from both."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    line = grading.add_linear(p, np.array([[40.0, -20.0, g], [40.0, 20.0, g]]), name="A path")
    s = _session(p)
    assert "Role" not in [f.key for f, _v in s.operation_options(wall.GlobalId).fields]
    keys = [f.key for f, _v in s.operation_options(line.GlobalId).fields]
    assert "Role" not in keys and not [k for k in keys if k.startswith("Wall")]
    from ridge_core import panel

    assert not [f.key for f in panel.FIELDS[grading.LINEAR] if "Role" in (f.depends or "")]


def test_new_walls_follow_the_grade_and_the_ground_never_steps(proj):  # noqa: F811
    """Fen 261212: "Steps werent working well, so Id prefer level to be the default", "ground can never step"."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    prm = grading.params(wall)
    assert prm["WallTop"] == "grade" and prm["WallStart"] == "inside" and prm["WallEnd"] == "inside"
    for top in ("grade", "step"):
        _ends(p, wall, WallTop=top, WallStepHeight=1.0)
        ys = np.linspace(-19.9, -8.0, 120)
        z = np.asarray(GradeSampler(p, states.BASE).sample(np.column_stack([np.full(120, -0.36), ys])), float)
        assert np.abs(np.diff(z)).max() < 0.08, top  # the retained ground: a ramp (1 in 3), no step
        assert z[-1] - z[0] > 3.5


@pytest.mark.parametrize("ends", ["inside", "stepped top", "outside"])
@pytest.mark.parametrize("shape", ["straight", "bent", "skew", "one side only", "three neighbors"])
def test_walls_of_every_shape_grade_cleanly(proj, shape, ends):  # noqa: F811
    """Bullet proof (Fen 261212: "Id really like this retaining wall feature solid, it will be used a lot"): each
    shape of wall by each kind of end. After Refresh: nothing said to be wrong, every tile a sound mesh (no
    triangle without area, none upside down, no point without a height), neighboring tiles meeting point for
    point, the ground flat from each face to its neighbor's base, and nothing moved further from the wall than
    its reach."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    high = grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High")
    if shape != "one side only":
        grading.add_area(p, shapely.box(3, -40, 30, 40), g - 4.0, name="Low")
    if shape == "three neighbors":
        grading.add_area(p, shapely.box(3, 45, 30, 60), g - 2.0, name="Landing")
        grading.add_linear(p, np.array([[12.0, -60.0, g - 3.0], [12.0, 70.0, g - 3.0]]), name="Field path")
    line = {"straight": [[0.0, -20.0], [0.0, 20.0]], "bent": [[1.5, -22.0], [-1.0, 0.0], [1.5, 21.0]],
            "skew": [[-1.5, -18.3], [1.7, 17.9]]}.get(shape, [[0.0, -20.0], [0.0, 20.0]])  # fmt: skip
    wall = grading.add_linear(p, np.array([[x, y, g] for x, y in line]), name="Wall")
    kind = "outside" if ends == "outside" else "inside"
    grading.edit(p, wall, states.BASE, Role="wall", WallStart=kind, WallEnd=kind,
                 WallTop="step" if ends == "stepped top" else "grade")  # fmt: skip
    _switch(p, wall, False)
    refresh(p)
    xs, ys = np.linspace(-60, 60, 121), np.linspace(-80, 80, 161)
    xy = np.array([(x, y) for y in ys for x in xs])
    without = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    _switch(p, wall, True)
    refresh(p)
    info = operations.info(p, wall)
    assert not info.get("error") and "could not be cut" not in str(info.get("note") or ""), info
    with_wall = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    assert np.isfinite(with_wall).all()
    moved = np.abs(with_wall - without) > 0.02
    assert moved.any()
    d = shapely.distance(shapely.LineString(wallop.line_of(wall)), shapely.points(xy[moved]))
    assert d.max() <= 150.0 + 1.0  # (never further than the wall can hold an operation back)
    # every tile a sound mesh, and tiles meeting point for point
    tiles = _tiles(p)
    assert tiles
    if tiles:
        edge = {}
        for key, tin in tiles.items():
            v, t = tin.points, tin.triangles
            assert np.isfinite(v).all()
            a, b, c = v[t[:, 0], :2], v[t[:, 1], :2], v[t[:, 2], :2]
            area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
            assert (area > 1e-9).all(), key
            for q in np.round(v, 3):
                edge.setdefault((q[0], q[1]), set()).add(round(float(q[2]), 2))
        assert not [k for k, zs in edge.items() if max(zs) - min(zs) > 0.02]  # one height where tiles share a point
    # flat from each face to its neighbor's base, at the wall's middle
    if shape == "straight":
        assert np.allclose(_across(p, 0.0, [-2.9, -1.0, -0.36]), g + 4.0, atol=0.02)
        assert np.allclose(_across(p, 0.0, [0.36, 1.0, 2.9]), g - 4.0, atol=0.02)
    del high


def test_the_ground_runs_square_out_to_the_first_base_and_stops(proj):  # noqa: F811
    """Fen 261212 (0.54.0, Site A): "Im still getting that strange extra grading near the path ... when the
    retaining wall is on"; and his rule for it: "can we just have it so those perpendicular paths that come off
    from the wall vertex just hit the first operations base rail and then stops, doesnt continue to subsequent
    rails? ... then we don't have to set a distance". 0.54 took the base nearest each point of the ground, up to
    50 ft off (there: a path's far leg, over the slopes between: 64 points 20 to 40 ft from the wall, up to 1.9
    ft). Here: a narrow base 5 ft off and a wide one 32 ft off on the same side; nothing beyond the first moves."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High pad")
    grading.add_area(p, shapely.box(32, -40, 60, 40), g - 4.0, name="A base 32 ft off")
    grading.add_area(p, shapely.box(5, -40, 9, 40), g - 1.0, name="The first base met")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    xs, ys = np.linspace(-60, 80, 141), np.linspace(-60, 60, 121)
    xy = np.array([(x, y) for y in ys for x in xs])
    _switch(p, wall, False)
    refresh(p)
    without = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    _switch(p, wall, True)
    refresh(p)
    with_wall = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    moved = np.abs(with_wall - without) > 0.02
    assert moved.any()
    assert xy[moved, 0].max() <= 9.0 + 1.0  # nothing beyond the first base (its far edge; a step of the grid)
    assert _behind(p, 0.0, x=0.36) == pytest.approx(g - 1.0, abs=0.05)  # its foot: the first base's grade
    assert np.allclose(_across(p, 0.0, [0.36, 2.0, 4.9]), g - 1.0, atol=0.05)  # flat from the wall to it


# ---- 0.56 (Fen 261212, testing 0.55 on Site A)


def test_round_a_pads_corner_the_wall_keeps_to_the_pad_beside_it(proj):  # noqa: F811
    """Fen 261212 (0.55): "at the corner of the wall there is a hole in the ground with strange mesh ... If i turn
    the camera under the ground, you can see at the corner of the wall it juts down quite a bit inexplicably."
    Round the outside of a bend the lines square out from the wall fan apart; a pad's corner in the gap between two
    of them was missed, and those lines ran on to a base far behind (on his file 20 and 49 ft off, where the
    neighbors were 1.4): the wall's foot took that base's grade, a foot lower, and the ground was pulled down to
    it. Here: a wall round a low pad's corner, a deeper pad further off behind it."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-60, -60, -45, 60), g - 9.0, name="Deep, far behind the corner")
    grading.add_area(p, shapely.box(0, 0, 30, 30), g - 3.0, name="Low pad")
    grading.add_area(p, shapely.box(-30, -30, 40, -8), g + 3.0, name="High, south")
    grading.add_area(p, shapely.box(-30, -8, -8, 40), g + 3.0, name="High, west")
    wall = grading.add_linear(p, np.array([[20.0, -2.0, g], [-2.0, -2.0, g], [-2.0, 20.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall")
    refresh(p)
    from ridge_core import phases

    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    shape = wallop.Shape(p, p.model.by_guid(wall.GlobalId), states.BASE, start)
    for side in ("left", "right"):
        far = shape.first[side]["far"]
        assert np.nanmax(far[np.isfinite(far)]) < 12.0, (side, np.round(far, 1).tolist())  # never the far pad
    mid = (shape.d > 14.0) & (shape.d < shape.d[-1] - 14.0)  # (between the two ends' tapers: round the corner)
    assert np.allclose(shape.plan.low[mid], g - 3.0, atol=0.05), np.round(shape.plan.low[mid] - g, 2).tolist()
    assert np.allclose(shape.plan.high[mid], g + 3.0, atol=0.05)
    # the ground beside the corner: nothing below the low pad
    xs = np.linspace(-6.0, 6.0, 49)
    xy = np.array([(x, y) for y in xs for x in xs])
    z = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    assert z.min() >= g - 3.0 - 0.05, round(float(z.min() - g), 2)


def test_where_it_meets_no_base_the_ground_slopes_to_the_ground_as_it_was(proj):  # noqa: F811
    """Fen 261212 (0.55, "Where no base: meets ground within" at 0): "at the ends of the walls, the mesh forms
    strangely ... if the wall ends low, should probably mirror the slope behind the wall (say 1:3) for the terrain
    going away from the wall too". Where the wall meets no base, and past its ends, the ground runs to the ground
    as it was at a slope (1 in 3 unless set): no distance to type, none to leave at 0."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    # (its foot 2 ft below the ground in front of it, where there is no operation: a gap to slope back from)
    grading.edit(p, wall, states.BASE, Role="wall", WallFootOffset=-2.0)
    assert grading.params(wall)["WallDaylight"] == 3.0 and "WallBlend" not in wallop.OPTION_KEYS
    from ridge_core import phases

    natural = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    refresh(p)
    xs = np.array([0.336, 1.336, 3.336, 6.336, 9.336])
    was = np.asarray(natural(np.column_stack([xs, np.zeros(len(xs))])), float)  # (the high pad's slope held back)
    now = _across(p, 0.0, xs + 0.02)
    assert now[0] == pytest.approx(was[0] - 2.0, abs=0.06)  # its foot
    foot = now[0]
    for out, a, b in zip(xs - 0.336, was, now):  # back up at 1 in 3 from its foot, to the ground as it was
        # (0.2: the mesh's own tolerance here. Until 0.56.2 a bump of up to 0.15 ft was left by design where the high
        # pad's held-back slope would have come to the ground, see wallop.own_side)
        assert b == pytest.approx(min(a, foot + out / 3.0), abs=0.2), (out, a, b)
    # its slope set: 1 in 1 is back at the ground three times sooner
    grading.edit(p, p.model.by_guid(wall.GlobalId), states.BASE, WallDaylight=1.0)
    refresh(p)
    steep = _across(p, 0.0, xs + 0.02)
    # (the mesh has a point every 2 ft: where the slope ends between two of them it is rounded by up to 0.15 ft)
    assert steep[1] == pytest.approx(steep[0] + 1.0, abs=0.12) and steep[2] == pytest.approx(was[2], abs=0.15)
    assert steep[3] == pytest.approx(was[3], abs=0.08)
    # past its end the same: nothing steps (a quarter foot apart, no steeper than 1 in 1). (This line runs 0.36 ft
    # from the wall's, 0.64 ft from the edge of a tile: until 0.56 the wall's outline was cut to a square 2.5 ft
    # wider than the tile, and a fan of triangles hung past the tile's edge, the ground 1.4 ft off 10 to 15 ft
    # past the wall's end.)
    ys = np.linspace(20.0, 40.0, 81)
    behind = np.asarray(GradeSampler(p, states.BASE).sample(np.column_stack([np.full(81, -0.36), ys])), float)
    assert np.abs(np.diff(behind)).max() < 0.25 * 1.2


def test_a_stepped_top_never_steps_on_a_corner(proj):  # noqa: F811
    """Fen 261212 (0.55): "when the wall is set to stepped, can we ensure that the wall corners never cut at a 45
    degree angle? Always at a 90 degree? ... the corner wall is cut at an impossible angle". Two levels met along
    the corner's own line. The higher is carried round the corner; every riser is square, on a straight stretch."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(0, 0, 30, 30), g - 3.0, name="Low pad")
    high = grading.add_linear(p, np.array([[40.0, -6.0, g + 3.0], [-6.0, -6.0, g + 1.0], [-6.0, 40.0, g - 1.0]]),
                              name="A path falling round the corner")  # fmt: skip
    wall = grading.add_linear(p, np.array([[24.0, -2.0, g], [-2.0, -2.0, g], [-2.0, 24.0, g]]), name="Wall")
    grading.edit(p, wall, states.BASE, Role="wall", WallTop="step", WallStepHeight=0.5, WallThickness=1.0)
    refresh(p)
    [w] = retaining.all_walls(p, states.BASE)
    v = w.verts
    corner = np.array([-2.0, -2.0])
    near = v[np.hypot(*(v[:, :2] - corner).T) < 1.0 + 1.0]  # (its thickness and a foot each way)
    tops = near[near[:, 2] > np.median(near[:, 2]), 2]
    assert np.ptp(tops) < 0.02, np.round(np.unique(np.round(tops, 2)) - g, 2).tolist()  # one level round the corner
    assert len(np.unique(np.round(v[v[:, 2] > g - 2.5, 2], 2))) > 2  # (and it does step, elsewhere)
    del high


def test_the_mesh_beside_the_wall_is_well_formed(proj):  # noqa: F811
    """Fen 261212 (0.55): "Any ideas on how to make the mesh more well formed?" Beside the wall and round its ends
    the terrain had long thin triangles running to the wall's end point. Every grid point where the wall changes
    the ground is in the mesh now, with rings of points round each end."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    line = shapely.LineString(wallop.line_of(p.model.by_guid(wall.GlobalId)))
    foot = line.buffer(0.335, cap_style="flat")
    longest = 0.0
    for tin in _tiles(p).values():
        v, t = tin.points, tin.triangles
        cen = v[t].mean(axis=1)[:, :2]
        d = shapely.distance(foot, shapely.points(cen))
        # beside the wall, between it and the pads' edges 3 ft off, along its length
        # (not in the 2.5 ft collar where two tiles lap, y = 0 here: a tile has no points of its own in its collar)
        band = (d > 0.05) & (d < 2.5) & (np.abs(cen[:, 1]) < 19.0) & (np.abs(cen[:, 1]) > 2.5)
        if not band.any():
            continue
        tri = v[t[band]][:, :, :2]
        edges = np.hypot(*(tri - np.roll(tri, 1, axis=1)).transpose(2, 0, 1))
        longest = max(longest, float(edges.max()))
    assert 0 < longest <= 4.5, longest  # (no triangle beside the wall runs further than a few of the grid's cells)


# ---------- 0.56.2: a wall like Site A' (a pad below, a path above that is later in the list), measured


def _pad_path_and_wall(p, line=None, drop=3.0, **wall_settings):
    """A pad, then a path higher up beside it whose fill slope comes down onto the pad's edge (the path is later
    in the list, so its slope lies over the pad), then a wall between them. Returns (the ground's height at the
    middle, the pad's level, the pad, the path, the wall)."""
    g = float(z_at(p, [[0.0, 0.0]])[0])
    pad = grading.add_area(p, shapely.box(3, -45, 40, 45), g - drop, name="Pad")
    path = grading.add_linear(p, np.array([[-5.0, -60.0, g + 1.0], [-5.0, 60.0, g + 1.0]]), name="Path", ZMode="keep")
    line = [[0.5, -12.0], [0.5, 12.0]] if line is None else line
    wall = grading.add_linear(p, np.array([[x, y, g] for x, y in line]), name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall", **wall_settings)
    return g, g - drop, pad, path, wall


def _graded_with_and_without(p, wall, xy):
    """(the ground at xy without the wall, with it, what the wall's own rule gives there from the first, the
    shape the regrade used)."""
    _switch(p, wall, False)
    refresh(p)
    without = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    made, init = [], wallop.Shape.__init__

    def keep(self, *a, **k):
        init(self, *a, **k)
        made.append(self)

    wallop.Shape.__init__ = keep
    try:
        _switch(p, wall, True)
        refresh(p)
    finally:
        wallop.Shape.__init__ = init
    shape = next(
        (s for s in made if getattr(s, "steps", None) is not None), made[0]
    )  # (the one the terrain was graded with)
    with_wall = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    return without, with_wall, shape.ground(xy, without), shape


def test_the_pad_is_flat_to_the_wall_where_the_paths_slope_had_come_down_onto_it(proj):  # noqa: F811
    """0.56.2, measured on Site A' wall (24.6 ft; the pickleball pad below, its path above and later in the
    list): the path's slope came down onto the pad's edge, and with the wall there the pad still was not flat
    beside it: 0.2 to 0.3 ft high for the first foot and a half inside the pad's edge (Fen 261211: "The pad
    should go flat to the base of the retaining wall"). The wall took the path's slope out by grading each point
    again alone and comparing that with the terrain, which never quite agree, so small differences were left on
    purpose and larger ones taken only in part; and near its ends (10 ft from each, on a 25 ft wall: everywhere)
    it held the path back only in part. It is taken out now from the terrain's own tiles as the path left them."""
    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p)
    ys = np.array([-4.0, -2.0, 0.0, 2.0, 4.0])
    xs = np.array([3.05, 3.5, 4.0, 5.0, 6.0, 8.0])  # inside the pad, from its edge beside the wall inward
    xy = np.array([(x, y) for y in ys for x in xs])
    near_end = np.array([(x, 10.0) for x in xs])  # 2 ft in from the wall's end
    without, with_wall, _rule, _shape = _graded_with_and_without(p, wall, np.vstack([xy, near_end]))
    lap = without[: len(xy)] - level
    assert (lap > 0.3).any(), lap  # (the path's slope does lie on the pad without the wall)
    flat = with_wall[: len(xy)]
    assert np.allclose(flat, level, atol=0.03), np.round(flat - level, 2).reshape(len(ys), len(xs))
    # along the end's taper the wall stands lower and lower and holds the path's slope back less and less:
    # 2 ft in from the end the pad is never above the ground as it was without the wall, never below itself
    end = with_wall[len(xy) :] - level
    was = without[len(xy) :] - level
    assert (end >= -0.03).all() and (end <= was + 0.03).all(), (end, was)


def test_round_a_walls_outside_corner_the_ground_reaches_the_base_beyond(proj):  # noqa: F811
    """0.61.0 (Fen 261214, Site A' wall by the pickleball path: "it doesnt pick up the path", "its still missing
    that corner"): round the outside of a corner the lines squared out from the two stretches fan apart; a point in
    the wedge between them took only the corner's mitre line's distance to the path, and past it was left as it
    was. Now it looks along its own way from the corner: the wedge is graded from the face to the path."""
    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p, line=[[0.5, -12.0], [0.5, 8.0], [12.0, 8.0]], drop=1.5)
    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    base = grading.Design(p, path, start).region
    corner = np.array([0.5 - 0.33, 8.0 + 0.33])  # (the corner's face on the path's side, about)
    # 65 degrees round from west toward north: off the corner's mitre, where the path lies farther than along it
    way = np.array([-np.cos(np.radians(65.0)), np.sin(np.radians(65.0))])
    ray = shapely.LineString([corner, corner + way * 100.0])
    to_path = shapely.distance(shapely.Point(corner), shapely.intersection(ray, base))
    mitre = shapely.LineString([corner, corner + np.array([-1.0, 1.0]) / np.sqrt(2.0) * 100.0])
    along_mitre = shapely.distance(shapely.Point(corner), shapely.intersection(mitre, base))
    assert to_path > along_mitre + 2.0  # (the case: past the mitre's distance, short of the path)
    wedge = np.array([corner + way * r for r in np.linspace(along_mitre + 1.5, to_path - 0.5, 3)])
    without, with_wall, rule, shape = _graded_with_and_without(p, wall, wedge)
    assert np.abs(with_wall - rule).max() < 0.1, (with_wall, rule)
    face = float(np.asarray(shape.faces_at(corner[None, :])[2])[0])
    path_z = float(grading.Design(p, path, start).grade(wedge[-1:] + way * 1.0, start(wedge[-1:]))[0])
    lo, hi = sorted((face, path_z))
    assert np.all((with_wall >= lo - 0.05) & (with_wall <= hi + 0.05)), (with_wall, face, path_z)  # (face to path)
    assert np.abs(with_wall - without).max() > 0.05 or abs(path_z - face) < 0.05, (with_wall, without)


def test_a_wall_like_site_a_is_graded_as_its_own_rule_says(proj):  # noqa: F811
    """0.56.2: the wall measured, as Site A' was. The terrain as graded against what the wall's own rule
    gives from the ground as it was without it, on a quarter-foot grid round the wall: they agree (the mesh
    realises the rule); nothing moves outside the wall's own band and the bases beside it; and the wall leaves
    no kink in the ground that was not there. A bent wall with a stepped top and a top offset, as his has."""
    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(
        p, line=[[-0.5, 14.0], [1.0, 2.0], [1.0, -10.0]], drop=1.5, WallTop="step", WallStepHeight=0.5,
        WallTopOffset=-0.5)  # fmt: skip
    xs, ys = np.arange(-30.0, 30.0, 0.25), np.arange(-35.0, 40.0, 0.25)
    xy = np.array([(x, y) for y in ys for x in xs])
    without, with_wall, rule, shape = _graded_with_and_without(p, wall, xy)
    info = operations.info(p, wall)
    assert not info.get("error") and not info.get("note"), info
    pts = shapely.points(xy)
    off_wall = shapely.distance(shape.footprint, pts) > 0.05  # (the drop itself is under the wall)
    err = np.abs(with_wall - rule)[off_wall]
    assert np.percentile(err, 99.9) < 0.1 and err.max() < 0.3, (np.percentile(err, 99.9), err.max())
    # nothing moves but beside the wall and in the bases next to it
    moved = np.abs(with_wall - without) > 0.03
    assert moved.any()
    far = shapely.distance(shapely.LineString(wallop.line_of(wall)), pts)
    outside = shapely.distance(shape.bases, pts) > 1e-6
    assert far[moved & outside].max() < 12.0, far[moved & outside].max()
    assert far[moved].max() < 20.0, far[moved].max()
    # no kink the wall made: each point against its four neighbours, away from the wall's own break lines
    z1, z0 = with_wall.reshape(len(ys), len(xs)), without.reshape(len(ys), len(xs))

    def kink(z):
        return np.abs(z[1:-1, 1:-1] - (z[:-2, 1:-1] + z[2:, 1:-1] + z[1:-1, :-2] + z[1:-1, 2:]) / 4)

    d = shapely.distance(shape.footprint, pts).reshape(len(ys), len(xs))[1:-1, 1:-1]
    # (a foot and a half off: at each end the two sides meet in one point, and the ground folds round it)
    new = (d > 1.5) & (kink(z1) > 0.08) & (kink(z1) > kink(z0) + 0.05)
    where = [
        (round(float(xs[j + 1]), 2), round(float(ys[i + 1]), 2), round(float(kink(z1)[i, j]), 2))
        for i, j in np.argwhere(new)
    ]
    assert not new.any(), where


def test_a_walls_top_stepped_or_following_the_grade_leaves_the_same_ground(proj):  # noqa: F811
    """0.56.2 (Fen 261213: "It may be either stepped or follow the terrain, Im not sure yet"): how the wall's top
    runs is the wall's body alone; the ground beside it is the same either way."""
    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p, WallTop="grade")
    xs, ys = np.arange(-12.0, 14.0, 0.5), np.arange(-20.0, 20.0, 0.5)
    xy = np.array([(x, y) for y in ys for x in xs])
    refresh(p)
    follows = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    tops = [float(s.verts[:, 2].max()) for s in wallop.solid(p, wall, states.BASE)]
    wall = grading.edit(p, wall, states.BASE, WallTop="step", WallStepHeight=0.5)
    refresh(p)
    stepped = np.asarray(GradeSampler(p, states.BASE).sample(xy), float)
    assert np.allclose(follows, stepped, atol=1e-6)
    assert tops and wallop.solid(p, wall, states.BASE)


def test_past_the_first_base_the_wall_touches_nothing_outside_a_base(proj):  # noqa: F811
    """0.56.2, Site A: inside the path's hairpin, 8 ft from the wall, the wall's rule asked for ground 0.45
    ft higher than it was (the last of the pad's cut slope, "held back" there), along a strip a foot wide that
    the mesh happened to have no point in; and 25 to 30 ft off, a tenth of a foot. Fen 261212: square out to the
    first base "and then stops". Past the first base on its side the wall gives a base its own grade back and
    changes nothing else."""
    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p)
    xs, ys = np.arange(-40.0, 45.0, 0.5), np.arange(-30.0, 30.0, 0.5)
    xy = np.array([(x, y) for y in ys for x in xs])
    without, with_wall, rule, shape = _graded_with_and_without(p, wall, xy)
    pts = shapely.points(xy)
    outside = shapely.distance(shape.bases, pts) > 1e-6
    dd, o, _zf, _zl, _zr = shape.faces_at(xy)
    far_l, _z = shape._first_at("left", dd)
    far_r, _z = shape._first_at("right", dd)
    far = np.where(o > 0, far_l, far_r)
    past = np.isfinite(far) & (np.abs(o) - shape.t / 2 > far + 1.0) & outside
    assert past.any()
    assert np.allclose(rule[past], without[past], atol=1e-9)  # the rule itself: untouched there
    assert np.allclose(with_wall[past], without[past], atol=0.03)  # and the terrain as graded


def test_the_diagnostics_say_what_was_opened_refreshed_and_walled(proj):  # noqa: F811
    """0.56.3 (Fen 261213: "I wonder if those diagnostics files can be really robust so you get lots of info"): one
    line at each opening, one at each Refresh with every operation's time, one for a retaining wall as graded."""
    from ridge_core import diagnostics, log

    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p)
    s = _session(p)
    log.clear()
    diagnostics.opened(s, "the tests")
    [line] = [x for x in log.recent() if "in the tests" in x]
    assert "File format 3" in line and "1 Retaining wall" in line and "1 area" in line.lower(), line
    report = s.core_refresh()
    said = s.refresh_sentence({}, report, 1.0, True)
    lines = log.recent(200)
    [did] = [x for x in lines if "Refresh: " in x]
    assert said in did and "tiles written" in did and "Wall" in did and "Pad" in did and " s" in did, did
    [walled] = [x for x in lines if "Retaining wall Wall:" in x]
    assert "24.0 long" in walled and "retains up to" in walled and "none further than" in walled, walled
    assert not [x for x in lines if "noting" in x], lines  # (nothing went wrong while noting)
    # a Refresh with nothing changed says so, in one line, with no operations gone through again
    report = s.core_refresh()
    s.refresh_sentence({}, report, 0.1, False)
    assert [x for x in log.recent(200) if "Refresh: Nothing changed" in x and "tiles" not in x]


def test_grades_above_and_below_relative_sets_the_top_and_foot_by_a_slope_from_each_base(proj):  # noqa: F811
    """0.56.4 (Fen 261213): "Make a header just above Start called 'Grades above and below', and it would have a
    Type pulldown with two options, fixed and relative. Fixed would just have the two existing options, top and
    foot offset ... Relative would have two new options: 'Grade down from upper, 1:', and 'Grade up from lower 1:'.
    These would take the upper and lower operations and run that entered grade up and down, and set the top and
    bottom of the retaining wall where those slopes meet the retaining wall alignment." 0 is level."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -5, 40), g + 4.0, name="Upper")
    grading.add_area(p, shapely.box(5, -40, 30, 40), g - 4.0, name="Lower")
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall")
    t = 0.67
    refresh(p)
    fixed = (_behind(p, 0.0, -t / 2 - 0.01), _behind(p, 0.0, t / 2 + 0.01))
    assert fixed[0] == pytest.approx(g + 4.0, abs=0.05) and fixed[1] == pytest.approx(g - 4.0, abs=0.05)
    # Relative, 1 in 2 down from the upper base and 1 in 4 up from the lower: each base is 5 ft from the line,
    # 5 - t/2 from the face
    run = 5.0 - t / 2
    wall = grading.edit(
        p,
        p.model.by_guid(wall.GlobalId),
        states.BASE,
        WallGrades="relative",
        WallSlopeUpper=2.0,
        WallSlopeLower=4.0,
        WallTopOffset=3.0,
    )  # fmt: skip  (an offset: not used by Relative)
    refresh(p)
    top, foot = _behind(p, 0.0, -t / 2 - 0.01), _behind(p, 0.0, t / 2 + 0.01)
    assert top == pytest.approx(g + 4.0 - run / 2.0, abs=0.06), (top - g, g + 4.0 - run / 2.0 - g)
    assert foot == pytest.approx(g - 4.0 + run / 4.0, abs=0.06), (foot - g, g - 4.0 + run / 4.0 - g)
    # the ground between each face and its base is that slope, straight
    mid = _behind(p, 0.0, -(t / 2 + run / 2))
    assert mid == pytest.approx((top + g + 4.0) / 2, abs=0.06)
    # the wall's body follows: its top is the upper side's grade at the wall plus its cap, its foot the lower's
    [body] = wallop.solid(p, p.model.by_guid(wall.GlobalId), states.BASE)
    zs = body.verts[:, 2]
    cap = wallop.settings(p, p.model.by_guid(wall.GlobalId))["cap"]
    # (0.59.0: its bottom level, at or below the foot: footing.py)
    assert zs.max() == pytest.approx(top + cap, abs=0.08) and zs.min() <= foot + 0.08
    # 0: level with each base, as Fixed with no offset
    grading.edit(p, p.model.by_guid(wall.GlobalId), states.BASE, WallSlopeUpper=0.0, WallSlopeLower=0.0)
    refresh(p)
    assert _behind(p, 0.0, -t / 2 - 0.01) == pytest.approx(g + 4.0, abs=0.05)
    assert _behind(p, 0.0, t / 2 + 0.01) == pytest.approx(g - 4.0, abs=0.05)
    # the panel: the heading just above Start; the offsets only with Fixed, the slopes only with Relative
    from ridge_core import panel

    keys = list(wallop.OPTION_KEYS)
    assert keys.index("WallGrades") < keys.index("WallStart") and keys.index("WallSlopeLower") < keys.index(
        "WallStart"
    )
    s = _session(p)
    shown = {f.key: f for f, _v in s.operation_options(wall.GlobalId).fields}
    assert shown["WallGrades"].heading == "Grades above and below"
    values = {"WallType": "neighbors", "WallGrades": "relative"}
    assert panel.depends_met(shown["WallSlopeUpper"], values) and not panel.depends_met(
        shown["WallTopOffset"], values
    )
    values = {"WallType": "neighbors", "WallGrades": "fixed"}
    assert panel.depends_met(shown["WallTopOffset"], values) and not panel.depends_met(
        shown["WallSlopeUpper"], values
    )


def test_a_retaining_wall_operations_wall_is_a_row_of_the_hardscape_list(proj):  # noqa: F811
    """0.56.4 (Fen 261213: "with the last instance, we had decided that when the retaining wall was made, the wall
    itself would show up in the hardscape list, so that its settings could be tweaked ... I dont see the walls in
    that list yet"). Walls of a cross-section had their rows since 0.39; a Retaining Wall operation's had none. Its
    row's settings are the operation's own: a change in either is a change in both. It is taken out with the
    operation, not from the list."""
    from ridge_core import panel, retaining

    p = proj
    g, level, pad, path, wall = _pad_path_and_wall(p)
    s = _session(p)
    refresh(p)
    rows = [i for i in panel.hardscape_items(p, s.sid) if i.kind == panel.WALL_ROW]
    assert len(rows) == 1 and "(retaining wall)" in rows[0].name and "Retaining Wall operation" in rows[0].note_tip
    ident = rows[0].id
    [body] = wallop.solid(p, p.model.by_guid(wall.GlobalId), states.BASE)
    assert retaining.guid_of(body.row_key()) == ident  # (its eye hides this solid)
    view = s.hardscape.hardscape_options(ident)
    shown = {f.key: val for f, val in view.fields}
    assert set(shown) == {*retaining.WALL_OPERATION_KEYS[:-1], "assembly"} and shown[
        "WallThickness"
    ] == pytest.approx(0.67)
    assert any("long" in line and "high" in line for line in view.lines), view.lines
    # changed here: the operation's own setting
    s.hardscape.set_hardscape_option(ident, "WallThickness", 1.25)
    s.hardscape.set_hardscape_option(ident, "WallTop", "step")
    s.hardscape.set_hardscape_option(ident, "assembly", "Fieldstone")
    assert grading.params(s._operation(wall.GlobalId))["WallAssembly"] == "Fieldstone"
    prm = grading.params(s._operation(wall.GlobalId))
    assert prm["WallThickness"] == pytest.approx(1.25) and prm["WallTop"] == "step"
    shown = {f.key: val for f, val in s.operation_options(wall.GlobalId).fields}
    assert shown["WallThickness"] == pytest.approx(1.25) and shown["WallTop"] == "step"
    refresh(p)
    [body] = wallop.solid(p, s._operation(wall.GlobalId), states.BASE)
    assert body.thickness == pytest.approx(1.25)
    with pytest.raises(ValueError, match="Terrain Operations"):
        s.hardscape.remove_hardscape(ident)
    with pytest.raises(ValueError, match="Terrain Operations"):
        # (its grading's settings: in Terrain Operations)
        s.hardscape.set_hardscape_option(ident, "WallDaylight", 2.0)


def _free_wall(p, **kw):
    """A Freestanding wall alone on the ground, from (0, -20) to (0, 20): its left is -x."""
    g = float(z_at(p, [[0.0, 0.0]])[0])
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    return grading.edit(p, wall, states.BASE, Role="wall", WallType="free", **kw)


def test_a_freestanding_wall_on_its_own_ground_fills_behind_to_its_top(proj):  # noqa: F811
    """0.57.0 (Fen 261213): "Freestanding ... would be needed if there are no operations above or below to work off
    of"; "I could theoretically draw a retaining wall on flat ground at 5' high and it would fill behind the wall";
    "the top comes first". With nothing beside it, it grades: its top 5 ft above the ground behind, the retained
    ground its cap below that, its foot on the ground in front, and the ground runs out to the ground as it was."""
    p = proj
    wall = _free_wall(p, WallRetains="left", WallHeight=5.0)
    t, cap = 0.67, 0.5
    back, front, mid, far = -(t / 2 + 0.01), t / 2 + 0.01, -(t / 2 + 6.75), -(t / 2 + 20.0)
    g_back, g_front, g_mid, g_far = (float(z_at(p, [[x, 0.0]])[0]) for x in (back, front, mid, far))  # (as it was)
    refresh(p)
    assert _behind(p, 0.0, back) == pytest.approx(g_back + 5.0 - cap, abs=0.08)
    assert _behind(p, 0.0, front) == pytest.approx(g_front, abs=0.08)
    # behind it the fill runs down to the ground at 1:3 (4.5 ft over 13.5 ft): halfway out, about half of it
    assert _behind(p, 0.0, mid) == pytest.approx(g_mid + 2.25, abs=0.3)
    assert _behind(p, 0.0, far) == pytest.approx(g_far, abs=0.05)
    # its body: the top 5 ft above the ground behind, the foot on the ground in front
    [body] = wallop.solid(p, p.model.by_guid(wall.GlobalId), states.BASE)
    assert body.verts[:, 2].max() == pytest.approx(g_back + 5.0, abs=0.15)
    # it needs no neighbor: nothing said against it
    assert wallop.problems(p, p.model.by_guid(wall.GlobalId), states.BASE) == []


def test_a_freestanding_wall_retains_either_side_with_benches_up_or_down(proj):  # noqa: F811
    """0.57.0 (Fen 261213: "The slopes should be able to be positive or negative for both"; benches with "basic
    options by default"): its right retained; behind, a 4 ft bench falling 5 % away from it; in front, a 2 ft bench
    rising 10 % away, then up to the ground (a cut)."""
    p = proj
    wall = _free_wall(p, WallRetains="right", WallHeight=4.0, WallFootOffset=-1.0, WallBenchBehind=4.0,
                      WallBenchBehindSlope=-5.0, WallBenchFront=2.0, WallBenchFrontSlope=10.0)  # fmt: skip
    t, cap = 0.67, 0.5
    back, front, x = t / 2 + 0.01, -(t / 2 + 0.01), -(t / 2 + 2.0 + 1.5)
    g_back, g_front, g_x = (float(z_at(p, [[q, 0.0]])[0]) for q in (back, front, x))  # (as it was)
    refresh(p)
    top = g_back + 4.0 - cap
    assert _behind(p, 0.0, back) == pytest.approx(top, abs=0.08)
    assert _behind(p, 0.0, t / 2 + 3.0) == pytest.approx(top - 0.05 * 3.0, abs=0.08)  # (on the bench, falling)
    foot = g_front - 1.0
    assert _behind(p, 0.0, front) == pytest.approx(foot, abs=0.08)
    assert _behind(p, 0.0, -(t / 2 + 1.5)) == pytest.approx(foot + 0.1 * 1.5, abs=0.08)  # (rising)
    # past the bench in front the ground climbs back to the ground as it was (the foot is below it)
    assert foot + 0.2 < _behind(p, 0.0, x) <= g_x + 0.05


def test_a_freestanding_walls_bench_as_a_cross_section_in_general_and_by_station(proj):  # noqa: F811
    """0.59.0 (Fen 261213: "Benches - ideally Id like to have custom cross sections for these as an option both in
    general and by station", "an option to just use basic options by default rather than a cross section"): behind
    it a cross-section's points out from its back (a 4 ft terrace, then 2 ft falling 10 %), then its fill slope to
    the ground; from a station on, the basic bench again."""
    from ridge_core import panel, profiles

    p = proj
    terrace = profiles.Profile("Terrace", base_width=0.0, cut_run=2.0, fill_run=2.0,
                               left=(("Flat", 4.0, 0.0), ("Lip", 2.0, -10.0)))  # fmt: skip
    profiles.save(p, terrace)
    wall = _free_wall(p, WallRetains="right", WallHeight=4.0, WallBehindSection="Terrace")
    t, cap = 0.67, 0.5
    back = t / 2 + 0.01
    g_back = float(z_at(p, [[back, 0.0]])[0])
    refresh(p)
    top = g_back + 4.0 - cap
    assert _behind(p, 0.0, back) == pytest.approx(top, abs=0.08)
    assert _behind(p, 0.0, t / 2 + 3.0) == pytest.approx(top, abs=0.08)  # (on the terrace: level)
    assert _behind(p, 0.0, t / 2 + 5.0) == pytest.approx(top - 0.1, abs=0.08)  # (a foot down the lip at 10 %)
    # the options: a Bench dropdown with the basic bench first; the basic bench's own fields hidden while it is set
    s = _session(p)
    v = s.operation_options(wall.GlobalId)
    f = {x.key: (x, val) for x, val in v.fields}
    assert f["WallBehindSection"][1] == "Terrace" and f["WallBehindSection"][0].choices[0] == (
        "",
        panel.BASIC_BENCH_LABEL,
    )
    vals = {k: val for k, (_x, val) in f.items()}
    assert not panel.depends_met(f["WallBenchBehind"][0], vals) and panel.depends_met(f["WallBenchFront"][0], vals)
    # by station: from 20 ft on, the basic bench (none here: flat at the top's height... to the ground)
    el, key = _station(p, s._operation(wall.GlobalId), 20.0)
    s.alignments.set_station_value(
        s._operation(wall.GlobalId).GlobalId, key, "wall_behind_section", wallop.BASIC_BENCH
    )
    refresh(p)
    rows = {x.key: val for x, val in panel._wall_station_rows(p, s._operation(wall.GlobalId), key, states.BASE)}
    assert rows["wall_behind_section"] == wallop.BASIC_BENCH
    names = wallop.benches(np.array([0.0, 10.0, 30.0]), wallop.pins(p, s._operation(wall.GlobalId)), "Terrace",
                           "behind")  # fmt: skip
    assert names.tolist() == ["Terrace", "Terrace", ""]


def test_a_walls_profile_top_and_bottom_of_wall_and_its_footing(proj):  # noqa: F811
    """0.59.0 (Fen 261213: "Top and Bottom of wall in a profile view sounds amazing"): along the wall, its Top of Wall
    (the retained side's grade plus its cap), its Bottom of Wall (the ground at its face) and its footing's bottom."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    el = grading.edit(p, p.model.by_guid(wall.GlobalId), states.BASE, WallEmbedment=1.5, WallBottom="flat")
    refresh(p)
    s = _session(p)
    got = wallop.profile_lines(p, el, states.BASE)
    mid = int(np.argmin(np.abs(got["line"][:, 1])))
    cap = wallop.settings(p, el)["cap"]
    assert got["Top of Wall"][mid] == pytest.approx(g + 4.0 + cap, abs=0.05)
    assert got["Bottom of Wall"][mid] == pytest.approx(g - 4.0, abs=0.05)
    assert np.nanmax(got["Footing"]) == pytest.approx(np.nanmin(got["Bottom of Wall"]) - 1.5, abs=1e-6)  # (flat)
    shown = s.alignments.wall_profile(el.GlobalId)
    assert set(shown) == {"Top of Wall", "Bottom of Wall", "Footing"} and all(len(v) >= 1 for v in shown.values())
    assert shown["Top of Wall"][0][:, 2].max() == pytest.approx(g + 4.0 + cap + p.origin[2], abs=0.05)
    v = s.operation_options(el.GlobalId)
    assert ("profile_view", "Profile view…") in [(a, b) for a, b in v.buttons]


def test_the_rail_previews_daylight_line_has_no_loop_inside_a_corner():
    """0.61.0 (Fen 261214: "still seeing odd edges in the rail preview for the wall", a close-up of the line inside the
    wall's corner): the line out from each face of a corner overshoots the other's and folds back on itself; the
    loop is cut where it crosses, the rest kept as it was."""
    import shapely

    # inside an L's corner: along y=0 to x=10 (overshooting to x=12), then back across and up x=10
    pts = np.array([[0, 0, 1.0], [5, 0, 1.0], [12, 0, 1.0], [10, -2, 1.0], [10, 5, 2.0], [10, 10, 2.0]])
    got = wallop.unloop(pts)
    assert shapely.LineString(got[:, :2]).is_simple
    assert got[:, :2].tolist() == [[0, 0], [5, 0], [10, 0], [10, 5], [10, 10]]
    straight = np.array([[0, 0, 0.0], [5, 0, 0.0], [10, 3, 0.0]])
    assert wallop.unloop(straight).tolist() == straight.tolist()


def test_a_walls_vertex_labels_say_top_of_wall_and_bottom_of_wall(proj):  # noqa: F811
    """0.61.0 (Fen 261214: "Re wall labels, see screenshot, this is what I see": "V1 1,046.32", the height of the line
    drawn): a wall's vertex labels give its Top of Wall and Bottom of Wall as built there, true elevations."""
    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    refresh(p)
    s = _session(p)
    el = p.model.by_guid(wall.GlobalId)
    got = s.alignments.vertex_labels(el.GlobalId)
    prof = wallop.profile_lines(p, el, states.BASE)
    assert len(got) == len(grading.params(el)["points"])
    ok = [q for q in got if "Top of Wall" in q["text"]]
    assert ok, [q["text"] for q in got]
    for q in ok:
        k = int(np.argmin(np.hypot(*(prof["line"] - q["xy"]).T)))
        oz = p.origin[2]
        assert f"Top of Wall {prof['Top of Wall'][k] + oz:,.2f}" in q["text"]
        assert f"Bottom of Wall {prof['Bottom of Wall'][k] + oz:,.2f}" in q["text"]
        assert q["z"] == pytest.approx(prof["Top of Wall"][k])


def test_a_freestanding_walls_top_even_from_its_start_to_its_end_or_as_drawn(proj):  # noqa: F811
    """0.57.0 (Fen 261213, "Along a slope, yes"): its top straight from the top typed at its start to the one at its
    end, without stations; or at the line's own heights."""
    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    oz = p.origin[2]
    wall = _free_wall(p, WallRetains="left", WallFreeTop="even", WallTopStartZ=g + oz + 3.0, WallTopEndZ=g + oz + 7.0)
    st = wallop.settings(p, wall)
    top = wallop.free_top(p, wall, np.array([0.0, 20.0, 40.0]), np.full(3, g), st)
    assert top == pytest.approx([g + 3.0, g + 5.0, g + 7.0], abs=1e-6)
    # at the heights drawn: the line's own (here it was drawn at g at its start and g + 6 at its end)
    wall = grading.edit(p, wall, states.BASE, coords=np.array([[0.0, -20.0, g], [0.0, 20.0, g + 6.0]]),
                        WallFreeTop="drawn")  # fmt: skip
    top = wallop.free_top(p, wall, np.array([0.0, 20.0, 40.0]), np.full(3, g))
    assert top == pytest.approx([g, g + 3.0, g + 6.0], abs=1e-6)
    refresh(p)
    t, cap = 0.67, 0.5
    assert _behind(p, 0.0, -(t / 2 + 0.01)) == pytest.approx(g + 3.0 - cap, abs=0.1)


def test_freestanding_is_a_type_just_below_top_and_its_options_shift(proj):  # noqa: F811
    """0.57.0 (Fen 261213): "at the top of the retaining wall options, just below the Top pulldown, there would be a
    'Type' pulldown and the options would shift depending on the type selected"."""
    from ridge_core import panel

    p = proj
    wall = _free_wall(p)
    keys = list(wallop.OPTION_KEYS)
    assert keys.index("WallType") == keys.index("WallTop") + 1
    s = _session(p)
    shown = {f.key: f for f, _v in s.operation_options(wall.GlobalId).fields}
    free, between = {"WallType": "free", "WallGrades": "fixed", "WallFreeTop": "ground"}, {"WallType": "neighbors"}
    for k in ("WallRetains", "WallFreeTop", "WallHeight", "WallBenchBehind", "WallDaylightFront", "WallFootOffset"):
        assert panel.depends_met(shown[k], free), k
    for k in ("WallRetains", "WallHeight", "WallBenchBehind", "WallDaylightFront"):
        assert not panel.depends_met(shown[k], between), k
    for k in ("WallGrades", "WallTopOffset", "WallDaylight"):
        assert panel.depends_met(shown[k], between) and not panel.depends_met(shown[k], free), k
    lines = s.operation_options(wall.GlobalId).lines
    assert any(x.startswith("Freestanding") for x in lines) and not any(x.startswith("On its") for x in lines)


def test_a_retaining_walls_embedment_level_bottom_footing_and_batter(proj):  # noqa: F811
    """0.59.0 (Fen 261213): "change our term from foundation depth to embedment depth", "from the lowest terrain point
    in front of the wall (the downhill side) to bottom of footing", "it would have to be flat at all places, so it
    would either have to be stepped or totally flat at the bottom", "a footing with toe and heel widths and depth",
    "add batter". The ground is not changed by any of it."""
    from ridge_core import footing
    from ridge_core.sampling import GradeSampler

    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    el = p.model.by_guid(wall.GlobalId)
    refresh(p)
    xy = np.array([(x, y) for x in np.arange(-30, 31, 3.0) for y in np.arange(-15, 16, 3.0)])
    ground = GradeSampler(p, states.BASE).sample(xy)
    from ridge_core import phases

    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    shape = wallop.Shape(p, el, states.BASE, start)
    front = np.asarray(shape.plan.low, float)
    lowest = float(np.nanmin(front))
    # a new wall: no footing, embedment 0, the bottom level in steps at or below the ground in front
    [w0] = wallop.solid(p, el, states.BASE)
    assert w0.verts[:, 2].min() == pytest.approx(lowest, abs=1e-6)
    # Flat, 2 ft of embedment: one level, 2 ft under the lowest ground in front
    el = grading.edit(p, el, states.BASE, WallEmbedment=2.0, WallBottom="flat")
    [w] = wallop.solid(p, el, states.BASE)
    assert w.verts[:, 2].min() == pytest.approx(lowest - 2.0, abs=1e-6)
    tops = w.verts[:, 2] > lowest - 1.0
    assert np.unique(np.round(w.verts[~tops, 2], 6)).tolist() == [round(lowest - 2.0, 6)]  # (one level)
    # a footing 1 ft deep reaching 2 ft in front and 1.5 behind: its bottom the same level, the wall standing on it
    el = grading.edit(p, el, states.BASE, WallFootingDepth=1.0, WallToe=2.0, WallHeel=1.5)
    [w] = wallop.solid(p, el, states.BASE)
    assert w.verts[:, 2].min() == pytest.approx(lowest - 2.0, abs=1e-6)
    t = wallop.settings(p, el)["thickness"]
    width = shapely.MultiPoint(
        w.verts[np.abs(w.verts[:, 2] - (lowest - 2.0)) < 1e-6][:, :2]
    ).minimum_rotated_rectangle
    sides = sorted(np.hypot(*np.diff(np.asarray(width.exterior.coords)[:3], axis=0).T))
    assert sides[0] == pytest.approx(t + 3.5, abs=0.05)  # (the wall's width and its toe and heel)
    # Stepped: level runs whole step heights apart, none above the ground in front less the embedment
    b = footing.bottom(front, 2.0, "stepped", 0.5)
    ok = np.isfinite(front)
    assert (b[ok] <= front[ok] - 2.0 + 1e-9).all() and np.allclose(((b[ok] - b[ok].max()) / 0.5) % 1.0, 0, atol=1e-6)
    # batter (0.61.0): the whole wall leans back into the ground it holds, its thickness kept, its foot as drawn
    el = grading.edit(p, el, states.BASE, WallFootingDepth=0.0, WallBatter=10.0)
    [wb] = wallop.solid(p, el, states.BASE)
    el = grading.edit(p, el, states.BASE, WallBatter=0.0)
    [wu] = wallop.solid(p, el, states.BASE)
    top = max(wu.verts[:, 2])
    top_b = shapely.MultiPoint(wb.verts[wb.verts[:, 2] > top - 1e-6][:, :2]).convex_hull
    top_u = shapely.MultiPoint(wu.verts[wu.verts[:, 2] > top - 1e-6][:, :2]).convex_hull
    assert top_b.area == pytest.approx(top_u.area, rel=0.05)  # (as thick at its top)
    assert top_b.centroid.distance(top_u.centroid) > 0.05  # (stood back)
    foot_b = wb.verts[np.abs(wb.verts[:, 2] - wb.verts[:, 2].min()) < 1e-6][:, :2]
    foot_u = wu.verts[np.abs(wu.verts[:, 2] - wu.verts[:, 2].min()) < 1e-6][:, :2]
    assert shapely.MultiPoint(foot_b).convex_hull.equals_exact(shapely.MultiPoint(foot_u).convex_hull, 1e-6)
    # none of it changes the ground; a wall from 0.57.0's foundation reads it as its embedment
    refresh(p)
    assert GradeSampler(p, states.BASE).sample(xy) == pytest.approx(ground, abs=1e-6)
    old = {"WallFoundation": 1.5}
    assert footing.settings(old, lambda k, lo=0.0: float(old.get(k, 0.0)))["embedment"] == pytest.approx(1.5)
    keys = list(wallop.OPTION_KEYS)
    assert keys.index("WallBatter") == keys.index("WallCap") + 1 and "WallEmbedment" in retaining.WALL_OPERATION_KEYS
    assert "WallEmbedment" not in str(wallop.signature(p, el, states.BASE))


def test_a_battered_wall_has_the_ground_behind_meet_its_top(proj):  # noqa: F811
    """0.61.0 (Fen 261214: "batter works but it doesnt regrade properly", the leaned face cutting through the ground it
    holds; option 1: "the face's foot stays where it is and its top leans back ... the slope behind is regraded"): on
    the side the wall holds the ground meets its back at its top, the lean further out, and runs on from there."""
    from ridge_core import footing, phases
    from ridge_core.sampling import GradeSampler

    p = proj
    g, high, low, wall = _long_pads_and_a_wall(p)
    el = grading.edit(p, p.model.by_guid(wall.GlobalId), states.BASE, WallBatter=25.0)
    sig0 = wallop.signature(p, grading.edit(p, el, states.BASE, WallBatter=0.0), states.BASE)
    el = grading.edit(p, el, states.BASE, WallBatter=25.0)
    assert wallop.signature(p, el, states.BASE) != sig0  # (the ground is regraded for it)
    refresh(p)
    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    shape = wallop.Shape(p, el, states.BASE, start)
    k = len(shape.d) // 2
    lean = float(shape._lean()[k])
    assert lean > 0.3
    held = "right" if shape.plan.low_left[k] else "left"
    f = shape.first[held]
    face, out = f["face"][k], f["out"][k]
    zf = float(shape.inherited[held][k])
    under = face + out * (0.5 * lean)  # (under the leaning wall: the ground at its back's top)
    beyond = face + out * (lean + 0.5)
    got = GradeSampler(p, states.BASE).sample(np.array([under, beyond]))
    assert got[0] == pytest.approx(zf, abs=0.1)
    # the solid's back at its top stands where the ground meets it
    [w] = wallop.solid(p, el, states.BASE)
    assert footing.lean_at(10.0, 0.0, 25.0) == pytest.approx(2.5)


def test_relative_grades_never_cut_into_another_operations_base(proj):  # noqa: F811
    """0.59.0 (Fen 261213: Relative grades at 1:3 "actually undermines the grading of the pathway above, which it should
    never do as a rule"). On his file the path's edge was pulled down 0.15 ft near the wall's corner: a triangle ran
    from a point on the wall's slope, just outside the path, to points inside it. Wherever a base near the wall has
    its own grade without the wall, it keeps it with the wall: each base's edge is a break line of the mesh."""
    from ridge_core import phases

    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    # a wall with a corner, as his: up the y axis, then off to the north-east; a path above it, 2 ft from its face,
    # turning its corner with it; the court beyond the path; the lower ground on the other side
    line = shapely.LineString([(0, -25), (0, 5), (14, 19)])
    path = line.offset_curve(-2.4).buffer(2.0, cap_style="flat", join_style="mitre").buffer(0)
    path = shapely.Polygon(path.exterior)
    court = line.offset_curve(-12.0).buffer(5.5, cap_style="flat", join_style="mitre")
    low = line.offset_curve(10.0).buffer(6.0, cap_style="flat", join_style="mitre")
    grading.add_area(p, court, g + 4.0, name="Court")
    grading.add_area(p, path, g + 3.6, name="Path")
    grading.add_area(p, low, g - 4.0, name="Lower")
    wall = grading.add_linear(p, np.array([(x, y, g) for x, y in line.coords]), name="Wall")
    wall = grading.edit(
        p, wall, states.BASE, Role="wall", WallGrades="relative", WallSlopeUpper=3.0, WallSlopeLower=3.0
    )
    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    shape = wallop.Shape(p, p.model.by_guid(wall.GlobalId), states.BASE, start)
    xs, ys = np.meshgrid(np.arange(-25, 30, 0.25), np.arange(-30, 35, 0.25))
    grid = np.column_stack([xs.ravel(), ys.ravel()])
    pts = {o.Name: (d, grid[shapely.contains_xy(b.buffer(-0.05), grid[:, 0], grid[:, 1])]) for o, d, b in shape.ops}
    operations.set_value(p, p.model.by_guid(wall.GlobalId), states.BASE, "enabled", False)
    refresh(p)
    without = {k: GradeSampler(p, states.BASE).sample(xy) for k, (_d, xy) in pts.items()}
    operations.set_value(p, p.model.by_guid(wall.GlobalId), states.BASE, "enabled", True)
    refresh(p)
    worst = {}
    for name, (design, xy) in pts.items():
        own = np.abs(without[name] - design.base_z(xy)) < 0.01  # (where it has its own grade without the wall)
        dz = np.abs(GradeSampler(p, states.BASE).sample(xy) - design.base_z(xy))[own]
        worst[name] = float(np.nanmax(dz)) if len(dz) else 0.0
    assert {"Path", "Lower"} <= set(worst) and max(worst.values()) < 0.03, worst


def test_the_rail_preview_is_not_drawn_across_a_neighbors_corner(proj):  # noqa: F811
    """0.59.0 (Fen 261213: "if you look at the rail previews of the wall, you can see that they get strange at the
    corners of the neighboring operations"): where the wall's square lines pass a base's corner, the point they meet
    jumps to another side of it, another base or none; the line where it grades to is broken there, never drawn
    across a base."""
    from ridge_core import phases

    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    grading.add_area(p, shapely.box(-30, -40, -3, 40), g + 4.0, name="High")
    grading.add_area(p, shapely.box(3, -40, 30, 8), g - 4.0, name="Low")  # (its corner beside the wall)
    grading.add_area(p, shapely.box(12, 8, 30, 40), g - 3.0, name="Further")  # (behind that corner)
    wall = grading.add_linear(p, np.array([[0.0, -20.0, g], [0.0, 20.0, g]]), name="Wall")
    wall = grading.edit(p, wall, states.BASE, Role="wall")
    start = regrade.StartingTerrain(p, phases.phase_of_state(p, states.BASE)).cell_ground()
    shape = wallop.Shape(p, p.model.by_guid(wall.GlobalId), states.BASE, start)
    lines = shape.preview()["DaylightLine"]
    bases = shapely.union_all([b for _o, _d, b in shape.ops]).buffer(-0.05)
    for ln in lines:
        segs = shapely.linestrings(np.stack([ln[:-1, :2], ln[1:, :2]], axis=1))
        assert not shapely.intersects(segs, bases).any() or len(ln) == 2  # (a tick across the wall at a taper)
        assert np.hypot(*np.diff(ln[:, :2], axis=0).T).max() < 3.5


def test_a_freestanding_walls_heights_drawn_or_even_take_a_top_offset(proj):  # noqa: F811
    """0.58.0 (Fen 261213): "At the heights drawn settings should have a top offset". Drawn or even, the whole top
    moves up or down by it; following the ground it has none (its height is that)."""
    from ridge_core import panel

    p = proj
    g = float(z_at(p, [[0.0, 0.0]])[0])
    wall = _free_wall(p, WallRetains="left", WallFreeTop="drawn", WallTopOffset=1.5)
    wall = grading.edit(p, wall, states.BASE, coords=np.array([[0.0, -20.0, g + 3.0], [0.0, 20.0, g + 3.0]]))
    st = wallop.settings(p, wall)
    assert st["top_offset"] == pytest.approx(1.5)
    shown = {f.key: f for f, _v in _session(p).operation_options(wall.GlobalId).fields}
    for top, on in (("drawn", True), ("even", True), ("ground", False)):
        assert panel.depends_met(shown["WallTopOffset"], {"WallType": "free", "WallFreeTop": top}) is on, top
    wall = grading.edit(p, wall, states.BASE, WallFreeTop="ground")
    assert wallop.settings(p, wall)["top_offset"] == 0.0
