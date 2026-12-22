"""What cuts the view, said once in the core (0.105.9, the outside review of 0.102.0's R8): a Work Area, a Plan and
a Section as blocks of planes; Blender applies them (section_solid.blocks)."""

import numpy as np
import shapely

from ridge_core import viewcut


def _pts(*xyz):
    return np.array(xyz, float)


def test_a_work_area_keeps_what_is_inside_its_outline_at_any_height():
    sq = shapely.box(0, 0, 10, 10)
    blks = viewcut.work_area(sq)
    assert blks and all(side == viewcut.END for blk in blks for side, _p in blk)
    keep = viewcut.kept(blks, _pts((5, 5, -100), (5, 5, 1000), (11, 5, 0), (-1, -1, 0)))
    assert keep.tolist() == [True, True, False, False]
    # an L, in convex pieces: a JOINT where two meet, and the notch not kept
    ell = shapely.Polygon([(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)])
    blks = viewcut.work_area(ell)
    assert len(blks) >= 2 and any(side == viewcut.JOINT for blk in blks for side, _p in blk)
    assert viewcut.kept(blks, _pts((2, 8, 0), (8, 2, 0), (8, 8, 0))).tolist() == [True, True, False]
    assert viewcut.work_area(None) == []


def test_a_plan_takes_away_what_is_above_it_and_below_its_depth():
    blks = viewcut.plan(shapely.box(0, 0, 10, 10), elevation=100.0, depth=5.0, scale=2.0)
    sides = {side for blk in blks for side, _p in blk}
    assert {viewcut.TOP, viewcut.BOTTOM} <= sides
    keep = viewcut.kept(blks, _pts((10, 10, 199), (10, 10, 201), (10, 10, 189), (10, 10, 191), (30, 10, 195)))
    assert keep.tolist() == [True, False, False, True, False]  # (scaled: 100 at 200, 5 deep, 10 wide at 20)
    assert not any(side == viewcut.BOTTOM for blk in viewcut.plan(shapely.box(0, 0, 1, 1), 5.0) for side, _p in blk)


def test_a_section_keeps_one_side_of_its_line_to_its_depth_and_bends():
    straight = viewcut.section([(0, 0), (10, 0)], facing_left=True, depth=3.0)
    assert len(straight) == 1 and {s for s, _p in straight[0]} == {viewcut.FRONT, viewcut.BACK, viewcut.END}
    keep = viewcut.kept(straight, _pts((5, 1, 0), (5, -1, 0), (5, 4, 0), (-1, 1, 0)))
    assert keep.tolist() == [True, False, False, False]
    right = viewcut.section([(0, 0), (10, 0)], facing_left=False)
    assert viewcut.kept(right, _pts((5, -50, 0), (5, 1, 0))).tolist() == [True, False]  # (no depth: all beyond)
    bent = viewcut.section([(0, 0), (10, 0), (10, 10)], facing_left=True, depth=2.0)
    assert len(bent) == 2 and all([s for s, _p in b].count(viewcut.JOINT) == 1 for b in bent)
    assert viewcut.section([(0, 0)], True) == []


def test_the_cuts_together_work_area_first():
    wa = viewcut.work_area(shapely.box(0, 0, 10, 10))
    sec = viewcut.section([(-5, 5), (15, 5)], facing_left=True, depth=2.0)
    pl = viewcut.plan(shapely.box(-20, -20, 20, 20), elevation=50.0)
    assert viewcut.combine(wa, [], []) == wa and viewcut.combine([], sec, []) == sec
    both = viewcut.combine(wa, sec, [])
    keep = viewcut.kept(both, _pts((5, 6, 0), (12, 6, 0), (5, 4, 0)))
    assert keep.tolist() == [True, False, False]  # (the section within the work area)
    far = viewcut.section([(50, 50), (60, 50)], facing_left=True, depth=1.0)
    assert viewcut.combine(wa, far, []) == wa  # (a section wholly outside: the work area alone, never everything)
    allthree = viewcut.combine(wa, sec, pl)
    assert viewcut.kept(allthree, _pts((5, 6, 49), (5, 6, 51))).tolist() == [True, False]
    assert viewcut.meets(wa[0], sec[0]) and not viewcut.meets(wa[0], far[0])
