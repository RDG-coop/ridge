"""0.105.34 in QGIS (Fen 261223: "Why your first Save from QGIS didn't write the latitude")."""

import pytest
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_latitude_is_in_the_file_after_a_save_that_lost_it(session, monkeypatch):  # noqa: F811
    """A Save that combines this app's version with another's keeps the other's where both changed the same thing.
    If that takes the latitude out (not reproduced: the way it could have gone on the morning Blender had the
    project in Bonsai mode), QGIS writes it again at once, and says so."""
    from ridge_qgis import session as session_mod
    from ridge_qgis.ridge_core import log, merge

    s = session
    d = _panel(s)
    d.refresh_ui()
    lat, lon = s._latlon
    real = merge.save
    calls, lose = [], [True]

    def losing(project, path=None):
        got = real(project, path)
        calls.append(got)
        if lose[0]:  # (as a merge that kept the other app's site: no latitude in what is on disk now)
            lose[0] = False
            project.site.RefLatitude = project.site.RefLongitude = None
            project.save(project.path)
            merge.take_snapshot(project, project.path)
        return got

    monkeypatch.setattr(session_mod.merge, "save", losing)
    s.ifc_dirty = True
    s.persist()
    assert len(calls) == 2  # (saved, found missing, saved again)
    assert merge.open_project(s.path).site_latlon() == pytest.approx((lat, lon), abs=1e-6)
    assert any("written again" in m for m in log.recent())
    # a Save that kept it: one save, nothing said again
    calls.clear()
    s.ifc_dirty = True
    s.persist()
    assert len(calls) == 1
