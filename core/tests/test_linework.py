"""Linework (0.33, Fen 261206): one list of every kind of line, its weights kept by the project, lines draped on
the ground shown and lifted off it, and cut to a section's blocks."""

import numpy as np
import pytest

from ridge_core import linework
from ridge_core.project import RidgeProject


@pytest.fixture
def project():
    from ridge_core.units import US_SURVEY_FOOT

    return RidgeProject.create("Lines", 6590, 0.0, 0.0, 0.0, tile_size=100.0, unit=US_SURVEY_FOOT)


def test_every_kind_has_a_weight_in_both_apps_and_the_project_keeps_its_own(project):
    for k in linework.KINDS.values():
        assert k.mm > 0 and k.blender > 0 and len(k.rgb) == 3 and k.label
    major = linework.kind(project, "contour_major")
    linework.set_weight(project, "contour_major", "blender", 2.5)
    assert linework.kind(project, "contour_major").blender == 2.5
    assert linework.kind(project, "contour_major").mm == major.mm  # (the other app's untouched)
    linework.set_weight(project, "contour_major", "blender", None)
    assert linework.kind(project, "contour_major") == major and linework.weights_set(project) == {}
    with pytest.raises(ValueError):
        linework.set_weight(project, "contour_major", "mm", 0)
    with pytest.raises(KeyError):
        linework.kind(project, "nothing")


def test_a_line_on_the_ground_follows_it_between_its_corners_and_sits_just_above(project):
    """Fen 261206 (screenshot 7): context lines going under and over the ground: a line was set on the ground
    at its corners only, so between them it cut through every rise."""

    def ground(xy):  # a ridge across the line: 10 ft high at x = 50
        return 10.0 - np.abs(xy[:, 0] - 50.0) * 0.2

    (pts,) = linework.drape(project, [np.array([[0.0, 0.0], [100.0, 0.0]])], ground)
    up = linework.lift(project)
    assert len(pts) > 40  # (made dense: every 2 ft)
    assert np.allclose(pts[:, 2], ground(pts[:, :2]) + up)
    assert pts[:, 2].max() == pytest.approx(10.0 + up)  # (over the ridge, not through it)
    assert 0 < up < 0.5


def test_a_wide_line_on_a_slope_is_set_on_the_highest_ground_across_its_width(project):
    """0.105.23 (Fen 261222, a property boundary drawn 5 mm wide in red, in bits: "when I try to make the property
    boundary a specific style in Blender it comes out really odd"). A line is drawn as a flat ribbon of its width;
    along a slope the ground beside its middle is higher than under it, and that half was under the ground. With
    half its width given, every point is on the highest of the ground under its middle and its two edges; a thin
    line is where it was; and its points are as far apart as asked (Resample length)."""

    def ground(xy):  # a hillside rising to the north, 1 in 2: the line runs along it
        return xy[:, 1] * 0.5

    line = [np.array([[0.0, 10.0], [100.0, 10.0]])]
    up = linework.lift(project)
    (thin,) = linework.drape(project, line, ground)
    (wide,) = linework.drape(project, line, ground, half=1.25)
    # (the highest ground across it, and half its width above that)
    assert np.allclose(thin[:, 2], 5.0 + up) and np.allclose(wide[:, 2], 5.0 + 1.25 * 0.5 + up + 1.25)
    for side in (1.25, -1.25, 0.0):  # (its edges and its middle: none under the ground)
        assert (wide[:, 2] >= ground(wide[:, :2] + (0.0, side)) - 1e-9).all()
    (bent,) = linework.drape(project, [np.array([[0.0, 0.0], [50.0, 0.0], [50.0, 50.0]])], ground, half=2.0)
    assert (bent[:, 2] >= ground(bent[:, :2]) + up - 1e-9).all()  # (round a corner too)
    (few,) = linework.drape(project, line, ground, every=25.0)
    assert len(few) == 5 and len(thin) > 40


def test_a_point_off_the_ground_keeps_its_own_height_or_its_neighbours(project):
    def ground(xy):
        return np.where(xy[:, 0] < 50, 5.0, np.nan)

    (pts,) = linework.drape(project, [np.array([[0.0, 0.0, 9.0], [100.0, 0.0, 9.0]])], ground, every=10.0)
    assert np.allclose(pts[pts[:, 0] < 50, 2], 5.0 + linework.lift(project))
    assert np.allclose(pts[pts[:, 0] >= 50, 2], 9.0 + linework.lift(project))


def test_lines_are_cut_to_a_bent_sections_blocks():
    """Fen 261206: lines "extend beyond the section cut, so that crop isnt working"."""
    a = np.array([[-10.0, 5.0, 0.0], [5.0, -10.0, 0.0]])
    b = np.array([[30.0, 5.0, 0.0], [5.0, 30.0, 0.0]])
    # two square blocks, as a bent section's pieces: [0, 10] x [0, 10] and [10, 20] x [0, 10]
    sq = [(1, 0, 0, 0), (-1, 0, 0, 10), (0, 1, 0, 0), (0, -1, 0, 10)]
    blocks = [sq, [(1, 0, 0, -10), (-1, 0, 0, 20), (0, 1, 0, 0), (0, -1, 0, 10)]]
    ca, cb = linework.clip(a, b, blocks)
    got = sorted((round(p[0], 6), round(p[1], 6), round(q[0], 6), round(q[1], 6)) for p, q in zip(ca, cb))
    assert got == [(0.0, 5.0, 10.0, 5.0), (5.0, 0.0, 5.0, 10.0), (10.0, 5.0, 20.0, 5.0)]
    ua, ub = linework.clip(a, b, None)
    assert len(ua) == 2  # (no section: nothing cut)


def test_dashes_and_segments():
    line = [np.array([[0.0, 0, 0], [10.0, 0, 0]])]
    d = linework.dashed(line, (1.0, 1.0), per_mm=1.0)
    assert len(d) == 5
    a, b = linework.segments(d)
    assert len(a) == len(b) == 5 and np.allclose(b[:, 0] - a[:, 0], 1.0)


def test_blenders_own_weights_as_fen_set_them():
    """Fen 261207: "Blender line weight defaults, please reset them to: Line widths 0.1, Section Line 0.5, Section
    cut outlines 0.5, Water table 0.5"."""
    from ridge_core import linework

    k = linework.KINDS
    assert (k["section_line"].blender, k["section_outline"].blender, k["water_table"].blender) == (0.5, 0.5, 0.5)
    assert linework.BLENDER_LINE_WIDTHS == 0.1
