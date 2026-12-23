"""0.105.32 in QGIS (Fen 261223: "Id like project to terrain to be the default height setting")."""

from qgis.core import QgsFeature, QgsGeometry
from test_session import PAD, session, site_layers  # noqa: F401 (the fixtures)


def test_a_line_drawn_in_qgis_is_projected_to_the_terrain(session):  # noqa: F811
    """An Alignment drawn in its layer, and an Area drawn with no elevation typed, have Heights "Project to terrain"
    (they were Keep Z and a level plane). An Area with an elevation typed is a plane at it, as before."""
    from ridge_qgis.ridge_core import grading

    s = session
    x, y = (PAD[0] + PAD[2]) / 2, PAD[3] + 60
    ll = s.layer("linears")
    ll.startEditing()
    f = QgsFeature(ll.fields())
    f.setGeometry(QgsGeometry.fromWkt(f"LINESTRING Z({x - 40} {y} 0, {x + 40} {y} 0)"))
    f["name"] = "Drive"
    ll.addFeature(f)
    al = s.layer("areas")
    al.startEditing()
    for name, dx, elev in (("Free", 0, None), ("Level", 80, 1040.0)):
        f = QgsFeature(al.fields())
        f.setGeometry(QgsGeometry.fromWkt(
            f"POLYGON(({x + dx} {y + 30}, {x + dx + 30} {y + 30}, {x + dx + 30} {y + 60}, {x + dx} {y + 60}, "
            f"{x + dx} {y + 30}))"))  # fmt: skip
        f["name"] = name
        if elev is not None:
            f["elevation"] = elev
        al.addFeature(f)
    s.save()
    by_name = {e.Name: grading.params(e) for e in grading.elements(s.project, sid=s.sid)}
    assert by_name["Drive"]["ZMode"] == "project" and by_name["Free"]["ZMode"] == "project"
    assert by_name["Level"]["ZMode"] == "plane"
    assert by_name["Level"]["Elevation"] + s.project.origin[2] == 1040.0
