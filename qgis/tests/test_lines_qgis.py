"""Lines under Interface in QGIS (0.33, Fen 261206): each kind of line's weight in mm, kept by the project, the
layers drawn with it; with Major contours off, the minor ones carry on where the majors were."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_line_weights_are_set_here_and_drawn(session):  # noqa: F811
    from ridge_qgis.ridge_core import linework

    s = session
    d = _panel(s)
    d.refresh_ui()
    spin = d.line_weight_boxes["contour_major"]
    assert spin.value() == linework.KINDS["contour_major"].mm
    d.set_line_weight("contour_major", 0.8)
    assert linework.kind(s.project, "contour_major").mm == 0.8
    d.refresh_ui()
    assert d.line_weight_boxes["contour_major"].value() == 0.8
    lyr = s.layer("contours:finished")
    if lyr is not None:
        rules = {r.label(): r for r in lyr.renderer().rootRule().children()}
        assert abs(rules["Major contours"].symbol().width() - 0.8) < 1e-9
        s.contours.contours_major = False
        s.apply_contour_extent()
        rules = {r.label(): r for r in lyr.renderer().rootRule().children()}
        assert rules["Minor contours"].filterExpression() in ("TRUE", "(TRUE) AND " + rules["Minor contours"]
                                                              .filterExpression()[13:])  # fmt: skip
        s.contours.contours_major = True
