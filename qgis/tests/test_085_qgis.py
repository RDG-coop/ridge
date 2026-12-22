"""0.85.0 in QGIS: Graded ground, a pulldown in Terrain Precision (Fen 261217: "if we can add the options as
pulldowns ... so that I can trial them side by side")."""

from test_session import _draw_pad, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_graded_ground_in_qgis(session):  # noqa: F811
    from ridge_qgis.ridge_core import regrade, terrain, terrain_display

    s = session
    _draw_pad(s)
    d = _panel(s)
    combo = d.graded_combo
    assert [combo.itemData(i) for i in range(combo.count())] == ["once", "quality", "operations"]  # (0.90.0)
    d.refresh_ui()
    assert d.graded_longest_spin.isHidden()  # (0.86.0: Longest edge, with quality only)
    assert combo.currentData() == "once"  # (0.90.0: a new project starts Meshed once)
    # (0.92.0: its band beside the design adds the survey's points: here Meshed once alone)
    s.precision.set_graded_band(0.0)
    combo.setCurrentIndex(combo.findData("operations"))  # (Cumulative meshing, to compare with)
    combo.activated.emit(combo.currentIndex())
    s.save()  # (Refresh)
    d.refresh_ui()
    combo = d.graded_combo
    assert combo.currentData() == "operations" and d.graded_note.isHidden()
    before = sum(len(terrain.read_surface(e).triangles) for e in terrain.terrain_view(s.project, s.sid).values())
    combo.setCurrentIndex(combo.findData("once"))
    combo.activated.emit(combo.currentIndex())
    assert terrain_display.graded_ground(s.project) == "once"
    assert d.graded_note.text() == "Changed: Refresh meshes the graded ground this way"
    s.save()  # (Refresh)
    d.refresh_ui()
    rep = regrade.last_finish(s.project, s.sid)
    assert rep is not None and rep["groups"] >= 1 and not rep["left"]
    after = sum(len(terrain.read_surface(e).triangles) for e in terrain.terrain_view(s.project, s.sid).values())
    assert after < before and d.graded_note.text().startswith("Meshed once: ")
    # 0.86.0: Meshed once, quality, and its Longest edge
    combo = d.graded_combo  # (the panel may have been built again at Refresh)
    combo.setCurrentIndex(combo.findData("quality"))
    combo.activated.emit(combo.currentIndex())
    assert not d.graded_longest_spin.isHidden() and d.graded_longest_spin.value() == s.precision.graded_longest()
    d.graded_longest_spin.setValue(10.0)
    assert s.precision.graded_longest() == 10.0
    s.save()
    d.refresh_ui()
    rep = regrade.last_finish(s.project, s.sid)
    assert rep is not None and not rep["left"] and d.graded_note.text().startswith("Meshed once, quality: ")
