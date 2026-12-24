"""0.105.51 in QGIS (Fen 261224): a move not refreshed yet belongs to the iteration it was made in, whatever is
shown or made next."""

import pytest
from test_session import _feat, session, site_layers  # noqa: F401 (the fixtures)


def test_an_unrefreshed_move_goes_to_the_iteration_it_was_made_in(session):  # noqa: F811
    """Fen 261224: "could you take a deep look at how the iterations works ... It seems like sometimes theres an
    issue when I move something, and if I dont refresh, itll revert the move." With an edit waiting in a layer,
    showing another iteration was refused, and making a new one took the edit along into the new one (the one it
    was made in never had it). What waits is applied first, to the iteration shown."""
    from qgis.core import QgsGeometry, QgsPointXY

    from ridge_qgis.ridge_core import states

    s = session
    p = s.project
    base = s.sid
    oak = _feat(s.layer("plants"), species="Oak")
    guid = oak["ridge_guid"]
    el = p.model.by_guid(guid)
    oe = p.origin[0]

    def x(sid):
        return states.position(p, el, sid)[0] + oe

    x0 = oak.geometry().asPoint().x()
    it = s.new_state("Iteration A")

    def move(dx):
        lyr = s.layer("plants")
        f = next(q for q in lyr.getFeatures() if q["ridge_guid"] == guid)
        pt = f.geometry().asPoint()
        lyr.startEditing()
        lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + dx, pt.y())))

    # moved in the iteration, then Base shown without a Refresh: the move is the iteration's
    move(-30.0)
    assert any(any(v) for v in s.pending_edits().values())
    s.set_state(base)
    assert x(it) == pytest.approx(x0 - 30.0, abs=0.01) and x(base) == pytest.approx(x0, abs=0.01)
    assert not any(any(v) for v in s.pending_edits().values()) and s.ifc_dirty
    shown = next(q for q in s.layer("plants").getFeatures() if q["ridge_guid"] == guid)
    assert shown.geometry().asPoint().x() == pytest.approx(x0, abs=0.01)  # (Base is drawn as Base has it)
    # moved in Base, then an iteration made without a Refresh: Base has the move, and the new one is made from it
    move(12.0)
    new = s.new_state("Iteration B")
    assert x(base) == pytest.approx(x0 + 12.0, abs=0.01) and x(new) == pytest.approx(x0 + 12.0, abs=0.01)
    assert x(it) == pytest.approx(x0 - 30.0, abs=0.01)
    assert not any(any(v) for v in s.pending_edits().values())
    # and back: each iteration drawn as it has it
    s.set_state(it)
    shown = next(q for q in s.layer("plants").getFeatures() if q["ridge_guid"] == guid)
    assert shown.geometry().asPoint().x() == pytest.approx(x0 - 30.0, abs=0.01)
