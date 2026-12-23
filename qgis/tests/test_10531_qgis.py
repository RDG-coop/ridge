"""0.105.31 in QGIS: a Bezier made in Blender, with QGIS open on the same project (Fen 261223: "I can edit a curve
alignment with Bezier, but when it refreshes, it fully resets the curve to straight again")."""

import os

import numpy as np
import pytest
from test_session import PAD, session, site_layers  # noqa: F401 (the fixtures)

needs_merge = pytest.mark.skipif(not os.environ.get("RIDGE_IFCMERGE"), reason="needs ifcmerge")


def _handles(project, guid):
    from ridge_qgis.ridge_core import grading

    return grading.handles_of(grading.params(project.model.by_guid(guid)))


@needs_merge
def test_a_bezier_made_elsewhere_survives_qgis_saving_the_same_project(session):  # noqa: F811
    """Tried for Fen's report (QGIS and Blender both had his project open): the Bezier saved from the other app is
    kept by QGIS's Save and by the other app's next one. It held; kept as a test."""
    from ridge_qgis.ridge_core import grading, merge

    s = session
    p = s.project
    x, y = (PAD[0] + PAD[2]) / 2, PAD[3] + 60
    pts = p.local_points(np.array([[x - 60, y], [x - 20, y + 10], [x + 20, y - 10], [x + 60, y]]))
    z = np.full(len(pts), 0.0)
    el = grading.add_linear(p, np.column_stack([pts, z]), name="Drive", sid=s.sid)
    guid = el.GlobalId
    s.ifc_dirty = True
    s.save()
    assert not _handles(s.project, guid)
    # Blender, with the same file open: the line made a Bezier, saved
    other = merge.open_project(s.path)
    oe = other.model.by_guid(guid)
    hs = tuple(((-8.0, -6.0, 0.0), (8.0, 6.0, 0.0)) for _ in range(4))
    grading.edit(other, oe, s.sid, Handles=grading.handles_text(hs))
    merge.save(other)
    assert _handles(merge.open_project(s.path), guid)
    # QGIS, still open with the line as it was: a Save of its own (the latitude, anything)
    s.ifc_dirty = True
    assert s.save() == "merged"
    on_disk = merge.open_project(s.path)
    assert _handles(on_disk, guid), "QGIS's Save took the Bezier's handles away"
    # and Blender saving again after that
    grading.edit(other, other.model.by_guid(guid), s.sid, Offset=0.5)
    merge.save(other)
    assert _handles(merge.open_project(s.path), guid) and _handles(other, guid)


@needs_merge
def test_a_line_drawn_in_qgis_then_made_a_bezier_elsewhere_is_not_put_back_by_qgis(session):  # noqa: F811
    """The same, for a line first drawn in QGIS: neither QGIS's Refresh, its Save nor a reload puts it back as it
    drew it. It held; kept as a test."""
    from qgis.core import QgsFeature, QgsGeometry

    from ridge_qgis.ridge_core import grading, merge

    s = session
    x, y = (PAD[0] + PAD[2]) / 2, PAD[3] + 60
    ll = s.layer("linears")
    ll.startEditing()
    f = QgsFeature(ll.fields())
    f.setGeometry(QgsGeometry.fromWkt(
        f"LINESTRING Z({x - 60} {y} 0, {x - 20} {y + 10} 0, {x + 20} {y - 10} 0, {x + 60} {y} 0)"))  # fmt: skip
    f["name"] = "Drive"
    ll.addFeature(f)
    s.save()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    guid = lin.GlobalId
    # Blender: a Bezier, and one point moved, saved
    other = merge.open_project(s.path)
    oe = other.model.by_guid(guid)
    pts = grading.params(oe)["points"].copy()
    pts[1, :2] += (0.0, 12.0)
    hs = tuple(((-8.0, -6.0, 0.0), (8.0, 6.0, 0.0)) for _ in range(4))
    grading.edit(other, oe, s.sid, coords=pts, Handles=grading.handles_text(hs))
    merge.save(other)
    want = grading.params(merge.open_project(s.path).model.by_guid(guid))["points"][1, :2].copy()
    for how in ("refresh", "save", "reload", "save again"):
        if how == "refresh":
            s.apply_edits()
            s.refresh() if hasattr(s, "refresh") else None
        elif how == "reload":
            s.reload()
        else:
            s.ifc_dirty = True
            s.save()
        disk = merge.open_project(s.path).model.by_guid(guid)
        assert grading.handles_of(grading.params(disk)), how
        assert np.allclose(grading.params(disk)["points"][1, :2], want, atol=1e-3), how
    disk = merge.open_project(s.path).model.by_guid(guid)
    assert grading.handles_of(grading.params(disk)), "the Bezier made elsewhere was put back straight by QGIS"
    assert np.allclose(grading.params(disk)["points"][1, :2], want, atol=1e-3)


def test_a_blender_bezier_is_drawn_as_arcs_in_qgis_and_comes_back_as_it_was(session):  # noqa: F811
    """ "How would this be handled in QGIS, as I know QGIS doesnt have bezier? Can it be made into arcs which QGIS
    does handle?" A Bezier from Blender was drawn in QGIS straight between its points, so the map showed a line
    that was not where the ground is graded. It is drawn as a few arcs within an inch of the curve. Left alone in
    QGIS it stays Blender's own Bezier, to the digit, through a Save and through an edit of another part of the
    line; a stretch reshaped in QGIS becomes the arcs drawn."""
    from qgis.core import QgsGeometry

    from ridge_qgis.ridge_core import arcs, grading

    s = session
    p = s.project
    x, y = (PAD[0] + PAD[2]) / 2, PAD[3] + 60
    pts = p.local_points(np.array([[x - 90, y], [x - 30, y + 20], [x + 30, y - 10], [x + 110, y]]))
    hs = (((0.0, 0.0, 0.0), (25.0, 30.0, 0.0)), ((-20.0, 5.0, 0.0), (15.0, -25.0, 0.0)),
          ((-30.0, -10.0, 0.0), (0.0, 0.0, 0.0)), None)  # fmt: skip
    el = grading.add_linear(p, np.column_stack([pts, np.zeros(4)]), name="Drive", sid=s.sid,
                            Handles=grading.handles_text(hs))  # fmt: skip
    guid = el.GlobalId
    s.ifc_dirty = True
    s.save()
    was = grading.params(s.project.model.by_guid(guid))
    was_pts, was_hs = was["points"].copy(), grading.handles_of(was)
    assert was_hs and len(was_pts) == 4
    s.load_layers()
    ll = s.layer("linears")
    [feat] = list(ll.getFeatures())
    g = feat.geometry()
    wkt = g.asWkt(17)
    assert "CircularString" in wkt and 6 <= g.constGet().nCoordinates() <= 40  # (a few arcs, never hundreds)
    # along the curve the ground is graded along, within an inch on the map
    zero = np.zeros(3)
    fine = np.vstack([
        arcs._cubic(was_pts[i], np.asarray(was_hs[i][1] if was_hs[i] else zero, float),
                    np.asarray(was_hs[i + 1][0] if was_hs[i + 1] else zero, float), was_pts[i + 1],
                    np.linspace(0, 1, 1500))
        for i in range(3)
    ])  # fmt: skip
    curve = p.map_points(fine)[:, :2]
    dense = np.array([(q.x(), q.y()) for q in g.constGet().curveToLine().points()])  # (QGIS's own tracing)
    far = max(np.hypot(*(curve - q).T).min() for q in dense)
    assert far < 2.0 * arcs.fit_for(p) * p.map_scale + 0.05, far
    assert not s.pending_edits().get("linears")  # (drawn: nothing taken for an edit)
    # a Save in QGIS with nothing touched: Blender's Bezier as it was
    s.ifc_dirty = True
    s.save()
    now = grading.params(s.project.model.by_guid(guid))
    assert np.allclose(now["points"], was_pts) and grading.handles_of(now) == was_hs
    # its last point (a straight end) moved in QGIS: the two Bezier stretches to the digit, the point moved
    ll = s.layer("linears")
    [feat] = list(ll.getFeatures())
    geom = feat.geometry()
    last = geom.constGet().nCoordinates() - 1
    end = geom.vertexAt(last)
    ll.startEditing()
    geom.moveVertex(end.x() + 15.0, end.y() + 25.0, last)
    ll.changeGeometry(feat.id(), QgsGeometry(geom))
    s.save()
    now = grading.params(s.project.model.by_guid(guid))
    got = grading.handles_of(now)
    assert len(now["points"]) == 4 and np.allclose(now["points"][:3, :2], was_pts[:3, :2], atol=1e-6)
    assert np.hypot(*(now["points"][3, :2] - was_pts[3, :2])) > 5.0
    assert np.allclose(got[0][1], was_hs[0][1]) and np.allclose(got[1][0], was_hs[1][0])
    assert np.allclose(got[1][1], was_hs[1][1]) and np.allclose(got[2][0], was_hs[2][0])
    # an arc end inside the first stretch dragged in QGIS: that stretch is the arcs drawn; the second its Bezier
    s.load_layers()
    ll = s.layer("linears")
    [feat] = list(ll.getFeatures())
    geom = feat.geometry()
    v = geom.vertexAt(2)  # (the end of the first stretch's first arc)
    ll.startEditing()
    geom.moveVertex(v.x(), v.y() + 6.0, 2)
    ll.changeGeometry(feat.id(), QgsGeometry(geom))
    s.save()
    now = grading.params(s.project.model.by_guid(guid))
    got = grading.handles_of(now)
    assert len(now["points"]) > 4  # (the first stretch's arcs' ends are points of the line now)
    k = int(np.argmin(np.hypot(*(now["points"][:, :2] - was_pts[1, :2]).T)))
    assert np.allclose(got[k][1], was_hs[1][1]) and np.allclose(got[k + 1][0], was_hs[2][0])  # (the second: whole)
    s.load_layers()
    assert "CircularString" in next(s.layer("linears").getFeatures()).geometry().asWkt()
