"""0.60.1 in QGIS: a TIN whose boundary is in more than one piece."""

import numpy as np
import shapely
from test_session import CX, CY, session, site_layers  # noqa: F401 (the fixtures)


def test_a_tin_boundary_in_two_pieces_is_shown_and_kept(session):  # noqa: F811
    """0.60.1 (Fen 261214, "90 Percent Grading": a drawn boundary in two pieces stopped Blender opening the file):
    in QGIS both pieces are in the TIN's Boundary layer, nothing is counted as an edit, and a Refresh keeps the
    boundary as it was."""
    from ridge_qgis.ridge_core import tin

    s = session
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    guid = s.add_tin("Ninety")
    op = p.model.by_guid(guid)
    for x in (-20, 20):
        tin.add_break(p, op, [[cx + x, cy - 20, 0.0], [cx + x, cy + 20, 0.0]], sid=s.sid)
    two = shapely.MultiPolygon(
        [shapely.box(cx - 30, cy - 30, cx + 30, cy + 30), shapely.box(cx + 40, cy - 5, cx + 50, cy + 5)]
    )
    tin.add_boundary(p, op, two, sid=s.sid)
    s.refresh()
    s.load_layers()
    lyr = s.layer(f"tin:{guid}:boundary")
    assert lyr is not None
    (f,) = list(lyr.getFeatures())
    assert f.geometry().isMultipart() and f.geometry().constGet().partCount() == 2
    assert not s.pending_edits()
    s.refresh()
    (b,) = [e for e in tin.input_elements(p, p.model.by_guid(guid), s.sid) if tin.role(e) == "boundary"]
    assert tin.boundary_polygon(b).symmetric_difference(two).area < 0.01
