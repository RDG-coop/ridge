"""0.105.18 (Fen 261222: "having that operation rock solid would be ideal"): what fills a solid's cut face
(cutface.fill), held to closed solids, hollow ones, solids passing through each other, outlines that touch, and a
made-up gable house with its roof's snow; and how each kind of thing shows in a cut, said once (cutface.HOW)."""

import math

import bpy
import numpy as np
import pytest
from test_blender import addon  # noqa: F401 (the fixture)


def _box(x0, x1, y0, y1, z0, z1, inward=False):
    v = [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, [tuple(reversed(q)) for q in f] if inward else f


def _object(name, parts):
    verts, faces = [], []
    for v, f in parts:
        n = len(verts)
        verts += [tuple(map(float, p)) for p in v]
        faces += [tuple(i + n for i in q) for q in f]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


def _cut(obj, plane):
    """(the cut mesh's open edges [(a, b)], the area of its faces lying in the plane)."""
    import bmesh
    from ridge_blender import section_solid

    me, cuts = section_solid._slice(obj, [(0, plane)], cap=True)
    assert me is not None and cuts
    n = np.array(plane[:3])
    bm = bmesh.new()
    bm.from_mesh(me)
    opened = [(np.array(e.verts[0].co), np.array(e.verts[1].co)) for e in bm.edges if len(e.link_faces) != 2]
    area = sum(f.calc_area() for f in bm.faces if all(abs(np.array(v.co) @ n + plane[3]) < 1e-4 for v in f.verts))
    bm.free()
    bpy.data.meshes.remove(me)
    return opened, area


def _outline_area(obj, plane) -> float:
    """The area the cut's own outline encloses, worked out another way (shapely, from the cut's segments)."""
    import shapely
    from ridge_blender import section_solid

    me, cuts = section_solid._slice(obj, [(0, plane)], cap=False)
    bpy.data.meshes.remove(me)
    n = np.array(plane[:3])
    ux = np.cross(n, (0.0, 0.0, 1.0))
    seg = np.array([tuple(p) for p in cuts[0]], float).reshape(-1, 2, 3)
    flat = np.stack([seg @ ux, seg[:, :, 2]], axis=2)
    lines = shapely.unary_union(shapely.linestrings(np.round(flat, 5)))
    return float(shapely.unary_union(shapely.get_parts(shapely.polygonize([lines]))).area)


def test_a_solids_cut_face_is_whole_whatever_the_solid(addon):  # noqa: F811
    made = []
    try:
        box = _object("Box", [_box(0, 2, 0, 2, 0, 2)])
        made.append(box)
        for ang in (0.0, 90.0, 33.0):
            a = math.radians(ang)
            n = (math.cos(a), math.sin(a), 0.0)
            opened, area = _cut(box, (*n, -(n[0] + n[1])))  # (through its middle)
            assert not opened and area > 3.9
        assert _cut(box, (0.0, 1.0, 0.0, -1.0))[1] == pytest.approx(4.0, abs=1e-4)
        # a hollow solid (a shell inside a shell): the hollow stays a hollow
        hollow = _object("Hollow", [_box(0, 4, 0, 4, 0, 4), _box(1, 3, 1, 3, 1, 3, inward=True)])
        made.append(hollow)
        opened, area = _cut(hollow, (0.0, 1.0, 0.0, -2.0))
        assert not opened and area == pytest.approx(16.0 - 4.0, abs=1e-4)
        # two solids in one mesh passing through each other (two walls at a corner): filled where either is
        cross = _object("Corner", [_box(0, 6, 0, 1, 0, 3), _box(0, 1, -2, 4, 0, 3)])
        made.append(cross)
        opened, area = _cut(cross, (1.0, 0.0, 0.0, -0.5))  # (along the second wall, through the first's end)
        assert area == pytest.approx(
            6.0 * 3.0, abs=1e-3
        )  # (the second wall's whole length, not a hole where both are)
        # two solids side by side in one mesh, the cut through both: two faces
        pair = _object("Pair", [_box(0, 1, 0, 2, 0, 1), _box(3, 5, 0, 2, 0, 2)])
        made.append(pair)
        opened, area = _cut(pair, (0.0, 1.0, 0.0, -1.0))
        assert not opened and area == pytest.approx(1.0 + 4.0, abs=1e-4)
    finally:
        for o in made:
            me = o.data
            bpy.data.objects.remove(o)
            bpy.data.meshes.remove(me)


def test_a_gable_house_and_its_roofs_snow_cut_any_way(addon):  # noqa: F811
    """Fen 261222, Site D: "some of the section cuts still dont mesh properly". Measured on this made-up house
    before: the house 3 edges of its cut left open, the snow on its roof 85 to 103. Now none of the house's; the
    snow's only where it is nothing thick (at the eaves: its top on its bottom)."""
    from ridge_blender.ridge_core import roofsnow
    from test_cutface_house import gable_house

    w, t, top = gable_house(0.5)
    sv, st = roofsnow.layer(w, t, 1.0, 1.0)
    made = []
    try:
        house = _object("House", [(w.tolist(), [tuple(q) for q in t.tolist()])])
        snow = _object("Roof snow", [(sv.tolist(), [tuple(q) for q in st.tolist()])])
        made += [house, snow]
        for ang in (90.0, 0.0, 37.0):
            a = math.radians(ang)
            n = (math.cos(a), math.sin(a), 0.0)
            plane = (*n, -(n[0] * 10.3 + n[1] * 14.7))
            opened, area = _cut(house, plane)
            if ang == 90.0:  # (across the ridge: the two slopes 12 x 0.5 each, the two side walls 1 x 10.4 each,
                # less the corner of each wall that stands in the roof; filled once where both are)
                assert area == pytest.approx(12.0 + 20.8 - 0.2, abs=0.02)
            assert area > 12.0, ang
            for p, q in opened:  # (an edge the fill split where two solids cross lies on the faces' own edges)
                assert abs(p @ np.array(plane[:3]) + plane[3]) < 1e-3, (ang, p, q)
            _opened, area = _cut(snow, plane)
            assert area == pytest.approx(_outline_area(snow, plane), rel=0.01) and area > 5.0, ang
    finally:
        for o in made:
            me = o.data
            bpy.data.objects.remove(o)
            bpy.data.meshes.remove(me)


def test_how_each_kind_shows_in_a_cut_is_said_once(addon):  # noqa: F811
    from ridge_blender import cutface, section_solid

    assert section_solid.CAPPED is cutface.FILLED
    assert cutface.how("snow") == cutface.how("hardscape:paving") == cutface.FILLED_HOW
    assert cutface.how("ground_solid") == cutface.BUILT and cutface.how("plant") == cutface.OPEN
    assert cutface.how(None) == cutface.OPEN and cutface.how("terrain:finished") == cutface.OPEN


def test_a_cut_plants_trunk_is_filled_and_its_leaves_are_not(addon):  # noqa: F811
    """0.105.18 (Fen 261222: "ideally tree trunks would be filled, or any thick woody trunk or stem ... optionally"):
    loose segments where a cut passes through a plant: a trunk's ring and a branch's are filled, each whole (two
    that cross, both); a leaf's card, which closes on nothing, is left."""
    from ridge_blender import cutface

    def ring(cx, cz, r, n=24):
        a = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
        p = np.column_stack([cx + r * np.cos(a), np.zeros(n), cz + r * np.sin(a)])
        return p, np.roll(p, -1, axis=0)

    ta, tb = ring(0.0, 5.0, 1.0)  # a trunk, 2 ft across
    ba, bb = ring(4.0, 9.0, 0.25)  # a branch apart from it
    la = np.array([[6.0, 0.0, 10.0], [6.5, 0.0, 10.2]])  # a leaf's card: one run, open at both ends
    lb = np.array([[6.5, 0.0, 10.2], [7.0, 0.0, 10.1]])
    v, t = cutface.fill_segments(np.vstack([ta, ba, la]), np.vstack([tb, bb, lb]), (0.0, 1.0, 0.0))
    assert len(t) and np.abs(v[:, 1]).max() < 1e-9

    def area(v, t):
        p = v[t]
        return float(np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() / 2.0)

    want = 0.5 * 24 * np.sin(2 * np.pi / 24) * (1.0**2 + 0.25**2)  # (the two 24-sided rings)
    assert area(v, t) == pytest.approx(want, rel=1e-6)
    assert v[t].mean(axis=1)[:, 0].max() < 4.5  # (nothing where the leaf is)
    # nothing but leaves: nothing filled
    v2, t2 = cutface.fill_segments(la, lb, (0.0, 1.0, 0.0))
    assert not len(t2)
