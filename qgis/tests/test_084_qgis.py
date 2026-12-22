"""0.84.0 in QGIS: arcs stay arcs (#48; Fen 261217: "In QGIS if I make an arc line, and then it goes into ridge, its
arc becomes a series of hundreds of vertexes. I would like to preserve the arc editability")."""

import math

import numpy as np
from qgis.core import QgsFeature, QgsGeometry, QgsWkbTypes
from test_session import PAD, _draw_pad, session, site_layers  # noqa: F401 (the fixtures)


def _arc_wkt(cx, cy, r, z="0"):
    """A line, then a half circle, as QGIS's Add Circular String gives it on a curve layer."""
    return (f"COMPOUNDCURVE Z(({cx + r + 20} {cy} {z}, {cx + r} {cy} {z}), "
            f"CIRCULARSTRING Z({cx + r} {cy} {z}, {cx} {cy + r} {z}, {cx - r} {cy} {z}))")  # fmt: skip


def test_an_arc_drawn_in_qgis_stays_an_arc(session):  # noqa: F811
    from ridge_qgis.ridge_core import armature, grading

    s = session
    ll = s.layer("linears")
    assert QgsWkbTypes.isCurvedType(ll.wkbType()) and QgsWkbTypes.hasZ(ll.wkbType())
    assert QgsWkbTypes.isCurvedType(s.layer("areas").wkbType())
    cx, cy, r = (PAD[0] + PAD[2]) / 2, PAD[3] + 40, 25.0
    ll.startEditing()
    f = QgsFeature(ll.fields())
    f.setGeometry(QgsGeometry.fromWkt(_arc_wkt(cx, cy, r)))
    f["name"] = "Curved swale"
    ll.addFeature(f)
    s.save()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    prm = grading.params(lin)
    assert len(prm["points"]) == 4  # (its first point, the arc's start, middle and end: never hundreds)
    hs = grading.handles_of(prm)
    traced = armature.bezier(prm["points"], hs, closed=False)[1:]  # (the arc, from its start)
    k = s.project.map_scale
    centre = s.project.local_points(np.array([[cx, cy]]))[0]
    rr = np.hypot(traced[3:, 0] - centre[0], traced[3:, 1] - centre[1]) * k
    assert np.abs(rr - r).max() < r * 3e-4
    assert np.isfinite(prm["points"][:, 2]).all()  # (heights from the ground, as for any line drawn with none)
    # drawn again in its layer as an arc, editable as one
    s.load_layers()
    [g] = [x.geometry() for x in s.layer("linears").getFeatures()]
    wkt = g.asWkt()
    assert "CircularString" in wkt and g.constGet().nCoordinates() < 10
    # moving the line's first point in QGIS keeps the arc
    ll = s.layer("linears")
    [feat] = list(ll.getFeatures())
    ll.startEditing()
    moved = wkt.replace(wkt[wkt.index("((") + 2 : wkt.index(",")].split()[0], str(cx + r + 30), 1)
    ll.changeGeometry(feat.id(), QgsGeometry.fromWkt(moved))
    s.save()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    prm = grading.params(lin)
    assert len(prm["points"]) == 4 and sum(h is not None for h in grading.handles_of(prm)) == 3
    s.load_layers()
    assert "CircularString" in next(s.layer("linears").getFeatures()).geometry().asWkt()


def test_an_area_with_a_rounded_end(session):  # noqa: F811
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_pad(s)  # (a plain polygon: still read, now kept as a curve layer's)
    [pad] = grading.elements(s.project, grading.AREA, s.sid)
    assert len(grading.params(pad)["points"]) == 4 and not grading.handles_of(grading.params(pad))
    x0, y0, x1, y1 = PAD
    ym = (y0 + y1) / 2
    rr = (y1 - y0) / 2
    pl = s.layer("areas")
    [f] = list(pl.getFeatures())
    pl.startEditing()
    rounded = (f"CURVEPOLYGON(COMPOUNDCURVE(({x0} {y0}, {x1} {y0}), CIRCULARSTRING({x1} {y0}, {x1 + rr} {ym}, "
               f"{x1} {y1}), ({x1} {y1}, {x0} {y1}, {x0} {y0})))")  # fmt: skip
    pl.changeGeometry(f.id(), QgsGeometry.fromWkt(rounded))
    s.save()
    [pad] = grading.elements(s.project, grading.AREA, s.sid)
    prm = grading.params(pad)
    assert len(prm["points"]) == 5 and grading.handles_of(prm)
    s.load_layers()
    g = next(s.layer("areas").getFeatures()).geometry()
    assert "CircularString" in g.asWkt()
    assert math.isclose(g.area(), (x1 - x0) * (y1 - y0) + math.pi * rr * rr / 2, rel_tol=1e-3)
