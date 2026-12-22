"""0.64.0 in QGIS."""

import numpy as np
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


def _area(s, slope=2.0):
    from ridge_qgis.ridge_core import grading
    from ridge_qgis.ridge_core.sampling import GradeSampler

    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    z = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    el = grading.add_area(p, shapely.box(cx - 20, cy - 20, cx + 20, cy + 20), z, sid=s.sid, Slope=slope)
    s.refresh()
    s.load_layers()
    return el


def test_ending_contours_are_traced_on_the_triangles_where_the_ground_changed(session):  # noqa: F811
    """0.64.0 (Fen 261214, a screenshot: "the new contours are still very oddly formed around hardscape ...
    scalloped"): where the state changed the ground, the Ending contours QGIS shows are the ones on the terrain's
    own triangles (as Blender and the DXF trace them), not the raster's, whose cells sampled those triangles at
    their centers and made scallops."""
    from ridge_qgis.ridge_core import newcontours, terrain
    from ridge_qgis import raster

    s = session
    _area(s)
    p = s.project
    tiles = raster._own(p, s.sid)
    assert tiles
    pts, tris = terrain.merged_view(tiles)
    oh = p.origin[2]
    segs, _lev = terrain.contour_segments(pts, tris, 1.0, offset=-oh % 1.0)
    traced = shapely.union_all(newcontours.joined(segs))
    boxes = shapely.union_all([shapely.box(*terrain.read_surface(e).points[:, :2].min(axis=0),
                                           *terrain.read_surface(e).points[:, :2].max(axis=0))
                               for e in tiles.values()]).buffer(-1.0)  # fmt: skip
    # (0.70.0: natural ground's contours are smoothed; where the ground was designed they are exactly as traced)
    boxes = boxes.intersection(s.rails.designed_ground().buffer(-0.5))
    shown = s.layer("contours:finished")
    near = 0
    for f in shown.getFeatures():
        xy = np.asarray(shapely.get_coordinates(shapely.from_wkb(bytes(f.geometry().asWkb()))), float)
        lx, ly = p.to_local_xy(xy[:, 0], xy[:, 1])
        q = shapely.points(np.column_stack([lx, ly]))
        inside = shapely.contains(boxes, q)
        if inside.any():
            near += int(inside.sum())
            assert float(shapely.distance(traced, q[inside]).max()) < 0.002  # (the raster: 0.013 here)
    assert near > 10
