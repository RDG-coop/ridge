"""0.105.41 in QGIS (Fen 261223): an Area's cross-section's retaining wall, built round its edge."""

import numpy as np
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_an_areas_wall_is_outlined_and_is_a_row_of_the_hardscape_list(session):  # noqa: F811
    """Fen 261223: an Area with a cross-section that has a retaining wall: "that retaining wall doesnt show up in
    the actual grading after refresh?" After Refresh its outline is in the Retaining walls layer, round the Area's
    edge, and it is a row of the Hardscape list."""
    from ridge_qgis.ridge_core import grading, profiles, retaining, xsections
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    p = s.project
    r = xsections.default(p)
    r.base_width = 0.0
    r.pieces = [dict(xsections.new_piece("wall", p), where="both", side="both", height=3.0)]
    profiles.save(p, xsections.profile_of(p, "Retaining Wall Patio", r))
    g0 = float(GradeSampler(p, s.sid).sample(np.array([[-45.0, -32.0]]))[0])
    area = grading.add_area(p, np.array([[-60, -40], [-30, -40], [-30, -25], [-60, -25]], float), g0 + 3.0,
                            "Patio", sid=s.sid, profile=profiles.get(p, "Retaining Wall Patio"))  # fmt: skip
    grading.edit(p, area, s.sid, ZMode="plane", Elevation=g0 + 3.0)
    s.refresh()
    s.load_layers()
    area = next(e for e in grading.elements(p, grading.AREA, sid=s.sid) if e.Name == "Patio")
    (row,) = [x for x in retaining.rows(p, s.sid) if x.linear.GlobalId == area.GlobalId]
    feats = [f for f in s.layer("retaining_walls").getFeatures() if f["ridge_guid"] == row.id]
    assert feats and sum(f["length"] for f in feats) > 80.0  # (round the 30 x 15 edge: 90)
    box = feats[0].geometry().boundingBox()
    for f in feats[1:]:
        box.combineExtentWith(f.geometry().boundingBox())
    assert 30.0 < box.width() / p.map_scale < 33.0 and 15.0 < box.height() / p.map_scale < 18.0
    d = _panel(s)
    d.refresh_ui()
    names = [it.name for it in d.lists["hardscape"].provider.items()]
    assert f"{grading.tag_of(area)} Retaining wall 1 (edge)" in names
