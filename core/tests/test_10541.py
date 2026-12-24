"""0.105.41 (Fen 261223): an Area builds the pieces of its cross-section round its edge, as an Alignment does."""

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)


def _walled(p, s, height=2.0, where="both", elevation=2.0, thickness=0.67):
    """A 20 x 15 Area at `elevation` above flat ground, its cross-section a retaining wall `height` high."""
    from ridge_core import grading, profiles, xsections

    area = grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), elevation, sid=s.sid)
    r = xsections.recipe(p, profiles.get(p, grading.params(area)["Profile"]) or profiles.preset("Daylight 1:3", p))
    r.base_width = 0.0
    r.pieces.append(dict(xsections.PIECE_DEFAULTS["wall"], kind="wall", side="both", where=where, at_next="stop",
                         height=height, thickness=thickness))  # fmt: skip
    profiles.save(p, xsections.profile_of(p, "Retaining Wall Patio", r))
    grading.edit(p, area, s.sid, Profile="Retaining Wall Patio", ZMode="plane", Elevation=elevation)
    return grading.elements(p, grading.AREA, sid=s.sid)[0]


def test_an_area_builds_the_retaining_wall_of_its_cross_section(flat):  # noqa: F811
    """Fen 261223: "I have an Area that has a cross section called Retaining wall patio assigned to it. That cross
    section has a two foot retaining wall. But that retaining wall doesnt show up in the actual grading after
    refresh?" A patio 2 ft above flat ground with a 2 ft wall: level to its edge, the wall's drop over its
    thickness, the ground beyond; no side slopes where the wall takes all of the height."""
    from test_grading import _session

    from ridge_core import grading, panel, retaining
    from ridge_core.sampling import GradeSampler

    p = flat
    s = _session(p)
    area = _walled(p, s)
    assert not any("does not build" in x for x in panel.operation_options(p, s.sid, area.GlobalId).lines)
    ground = GradeSampler(p, s.sid)
    d = grading.Design(p, area, ground.sample)
    g0 = float(ground.sample(np.array([[30.0, 27.0]]))[0])
    top = g0 + 2.0
    assert d.edge is not None and d.core.area == pytest.approx(300.0)
    assert d.region.area == pytest.approx((20 + 2 * 0.67) * (15 + 2 * 0.67), rel=1e-3)  # (grown by the wall, sharp)

    def z(x, y):
        return float(d.grade(np.array([[x, y]], float), ground.sample(np.array([[x, y]], float)))[0])

    assert z(30.0, 27.0) == pytest.approx(top) and z(39.9, 27.0) == pytest.approx(top)  # (the patio, to its edge)
    assert z(40.335, 27.0) == pytest.approx(top - 1.0, abs=0.02)  # (half way through the wall: half its drop)
    assert z(40.68, 27.0) == pytest.approx(g0, abs=0.02) and z(45.0, 27.0) == pytest.approx(g0)  # (its foot; beyond)
    assert z(30.0, 19.5) == pytest.approx(top - 2.0 * 0.5 / 0.67, abs=0.02)  # (another side: the same)
    assert z(40.4, 35.4) < top - 0.5  # (a corner: in the wall's thickness, sharp)
    # the lines the mesh breaks on: the Area's own edge at the patio's height, the wall's foot is the base's edge
    lines = d.section_lines(2.0)
    edge = lines["EdgeOfBase (edge)"]
    assert np.allclose(edge[:, 2], top) and np.allclose(edge[0, :2], edge[-1, :2])
    # the wall itself: one solid round the edge, its top at the patio, its foot at the ground, a row of Hardscape
    (row,) = [r for r in retaining.rows(p, s.sid) if r.linear.GlobalId == area.GlobalId]
    assert row.side == retaining.AREA_SIDE and row.section == "Retaining Wall Patio" and "Retaining wall" in row.name
    walls = retaining.walls(p, area, s.sid, ground)
    assert walls and all(w.side == retaining.AREA_SIDE for w in walls)
    total = sum(w.length for w in walls)
    assert total == pytest.approx(70.0, rel=0.03)  # (round the 20 x 15 edge)
    v = np.vstack([w.verts for w in walls])
    cap = 0.5
    assert v[:, 2].max() == pytest.approx(top + cap, abs=0.05) and v[:, 2].min() <= g0 + 0.05
    assert {w.linear.GlobalId for w in retaining.all_walls(p, s.sid, ground)} >= {area.GlobalId}


def test_an_areas_wall_too_low_for_the_fill_is_followed_by_the_side_slope(flat):  # noqa: F811
    """A patio 4 ft up with a 2 ft wall: the wall takes 2 ft, the fill slope the rest, from the wall's foot."""
    from test_grading import _session

    from ridge_core import grading
    from ridge_core.sampling import GradeSampler

    p = flat
    s = _session(p)
    area = _walled(p, s, height=2.0, elevation=4.0)
    ground = GradeSampler(p, s.sid)
    d = grading.Design(p, area, ground.sample)
    g0 = float(ground.sample(np.array([[30.0, 27.0]]))[0])

    def z(x):
        return float(d.grade(np.array([[x, 27.0]], float), ground.sample(np.array([[x, 27.0]], float)))[0])

    assert z(40.67 + 0.01) == pytest.approx(g0 + 2.0, abs=0.03)  # (the wall's foot: 2 ft down from 4)
    assert z(40.67 + 3.0) == pytest.approx(g0 + 1.0, abs=0.03)  # (1:3 from there)
    assert z(40.67 + 6.5) == pytest.approx(g0, abs=1e-6)  # (the ground)


def test_a_cut_and_fill_wall_round_an_area_in_cut_makes_no_step(flat):  # noqa: F811
    """Cut and fill (as on an Alignment, 0.45): where the ground beyond is higher there is no wall, and the cut slope
    starts at the base's edge; Cut only steps up."""
    from test_grading import _session

    from ridge_core import grading, retaining
    from ridge_core.sampling import GradeSampler

    p = flat
    s = _session(p)
    area = _walled(p, s, height=2.0, elevation=-3.0)
    ground = GradeSampler(p, s.sid)
    d = grading.Design(p, area, ground.sample)
    g0 = float(ground.sample(np.array([[30.0, 27.0]]))[0])

    def z(dd, x=None):
        x = 40.0 + dd if x is None else x
        return float(dd_.grade(np.array([[x, 27.0]], float), ground.sample(np.array([[x, 27.0]], float)))[0])

    dd_ = d
    assert z(0.67) == pytest.approx(g0 - 3.0, abs=0.03)  # (no step: level across where the wall would stand)
    assert z(0.67 + 3.0) == pytest.approx(g0 - 2.0, abs=0.03)  # (the cut slope from there)
    assert retaining.walls(p, area, s.sid, ground) == []  # (nothing to hold: no wall)
    area = _walled_again(p, s, area, "cut")
    dd_ = grading.Design(p, area, ground.sample)
    assert z(0.67) == pytest.approx(g0 - 1.0, abs=0.03)  # (Cut only: up 2 ft at the edge)
    assert z(0.67 + 3.0) == pytest.approx(g0, abs=0.03)
    assert retaining.walls(p, area, s.sid, ground)


def _walled_again(p, s, area, where):
    from ridge_core import grading, profiles, xsections

    r = xsections.recipe(p, profiles.get(p, "Retaining Wall Patio"))
    r.pieces[-1]["where"] = where
    profiles.save(p, xsections.profile_of(p, "Retaining Wall Patio", r))
    return grading.elements(p, grading.AREA, sid=s.sid)[0]


def test_the_graded_ground_has_the_areas_wall_in_it_and_its_rails_are_drawn(flat):  # noqa: F811
    """The terrain written at Refresh: level on the patio, the ground beyond the wall, the step between them within
    the wall's thickness; the rails (the preview and the Limit of Grading) worked out with the pieces in."""
    from test_grading import _session

    from ridge_core import grading, rails, regrade
    from ridge_core.sampling import GradeSampler

    p = flat
    s = _session(p)
    area = _walled(p, s)
    before = GradeSampler(p, s.sid)
    g0 = float(before.sample(np.array([[30.0, 27.0]]))[0])
    regrade.regrade(p)
    after = GradeSampler(p, s.sid)

    def z(x, y=27.0):
        return float(after.sample(np.array([[x, y]], float))[0])

    assert z(30.0) == pytest.approx(g0 + 2.0, abs=0.02) and z(39.8) == pytest.approx(g0 + 2.0, abs=0.02)
    assert z(40.9) == pytest.approx(g0, abs=0.03) and z(46.0) == pytest.approx(g0, abs=0.02)
    assert g0 - 0.03 <= z(40.335) <= g0 + 2.03  # (in the wall: between the two)
    assert z(30.0, 19.0) == pytest.approx(g0, abs=0.03) and z(19.0, 27.0) == pytest.approx(g0, abs=0.03)
    d = grading.Design(p, area, before.sample)
    r = rails.Rails.of(d, before.sample, spacing=2.0 * 1.0)
    lines = r.lines()
    assert lines and any(len(v) for v in lines.values())


def test_an_area_builds_a_curb_and_a_shoulder_round_its_edge_too(flat):  # noqa: F811
    """Every kind of piece, as on an Alignment: a 6 in curb then a 2 ft shoulder falling 4 %, then the slopes."""
    from test_grading import _session

    from ridge_core import grading, profiles, regrade, xsections
    from ridge_core.sampling import GradeSampler

    p = flat
    s = _session(p)
    area = grading.add_area(p, np.array([[20, 20], [40, 20], [40, 35], [20, 35]], float), 1.0, sid=s.sid)
    r = xsections.recipe(p, profiles.get(p, grading.params(area)["Profile"]) or profiles.preset("Daylight 1:3", p))
    r.base_width = 0.0
    r.pieces += [
        dict(xsections.new_piece("curb", p), side="both"),
        dict(xsections.new_piece("shoulder", p), side="both"),
    ]
    profiles.save(p, xsections.profile_of(p, "Curbed", r))
    grading.edit(p, area, s.sid, Profile="Curbed", ZMode="plane", Elevation=1.0)
    area = grading.elements(p, grading.AREA, sid=s.sid)[0]
    ground = GradeSampler(p, s.sid)
    d = grading.Design(p, area, ground.sample)
    g0 = float(ground.sample(np.array([[30.0, 27.0]]))[0])
    assert d.region.area == pytest.approx((20 + 2 * 2.5) * (15 + 2 * 2.5), rel=1e-3)  # (0.5 ft curb + 2 ft shoulder)

    def z(dd):
        q = np.array([[40.0 + dd, 27.0]], float)
        return float(d.grade(q, ground.sample(q))[0]) - g0

    assert z(-0.5) == pytest.approx(1.0) and z(0.25) == pytest.approx(1.5, abs=0.01)  # (on the curb: 6 in up)
    assert z(1.5) == pytest.approx(1.5 - 0.04 * 1.0, abs=0.01)  # (a foot onto the shoulder: 4 % down)
    assert z(2.5 + 1.5) == pytest.approx(1.42 - 0.5, abs=0.02)  # (then the 1:3 fill slope from its edge)
    lines = d.section_lines(2.0)
    assert len(lines) >= 3  # (the Area's own edge, the curb's face and top: lines the mesh breaks on)
    # written, and a second Refresh with nothing changed writes nothing
    from ridge_core import terrain

    regrade.regrade(p)

    def written():
        return {k: (e.id(), terrain.read_surface(e).points.tobytes())
                for k, e in terrain.terrain_view(p, s.sid, "FINISHED").items()}  # fmt: skip

    once = written()
    regrade.regrade(p)
    assert once and written() == once
