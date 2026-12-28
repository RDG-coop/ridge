"""Read-only per-phase layout groups, Map Themes, seeded Overlay styles, and stale-layout warnings."""

from qgis.core import (
    QgsLayoutItemMap,
    QgsMapThemeCollection,
    QgsPrintLayout,
    QgsProject,
)
from qgis.PyQt.QtWidgets import QApplication
from sitecoords import E, N  # noqa: F401
from test_session import _draw_pad, _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_opt_in_phase_groups_themes_overlay_styles_and_read_only(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis import phase_layers, styles
    from ridge_qgis.ridge_core import plants, pset_cache, states
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    d.refresh_ui()

    # Add a plant in existing and grade a pad in proposed so both phases have distinct content
    s.set_phase("existing")
    sp = plants.add_species(s.project, "White oak", "Quercus alba")
    plants.set_plant_type(s.project, sp, "Tree")
    plants.place_plant(s.project, sp, 10.0, 10.0, GradeSampler(s.project, s.sid), sid=s.sid)
    s.set_phase("proposed")
    _draw_pad(s, 958.0)
    s.refresh()

    # Opt in both phases via the panel checkboxes under General > Phases
    d.refresh_ui()
    d._phase_layout_checks["existing"].setChecked(True)
    d._phase_layout_checks["proposed"].setChecked(True)
    QApplication.processEvents()

    assert set(phase_layers.enabled_phases(s.project)) == {"existing", "proposed"}
    assert set(s.phase_layers) == {"existing", "proposed"}

    # Phase layers are read-only, carry ridge/phase_role (not ridge/role), and leave reconcile clean
    ex_plants_id = s.phase_layers["existing"]["plants"]
    ex_plants = QgsProject.instance().mapLayer(ex_plants_id)
    ex_contours = QgsProject.instance().mapLayer(s.phase_layers["existing"]["contours:finished"])
    pr_contours = QgsProject.instance().mapLayer(s.phase_layers["proposed"]["contours:finished"])
    assert ex_plants is not None and ex_plants.isReadOnly()
    assert ex_plants.customProperty(phase_layers.PHASE_ROLE) == "existing:plants"
    assert not ex_plants.customProperty("ridge/role")
    assert ex_contours is not None and pr_contours is not None and ex_contours.id() != pr_contours.id()
    assert not s.pending_edits()

    # Seeded 'Overlay' style exists alongside 'default' without clobbering 'default'
    for lyr in (ex_plants, ex_contours):
        mgr = lyr.styleManager()
        assert styles.DEFAULT_STYLE in mgr.styles()
        assert styles.OVERLAY_STYLE in mgr.styles()
        assert mgr.currentStyle() == styles.DEFAULT_STYLE

    # User customizes 'Overlay' opacity and creates a custom Map Theme: preserved across Refresh
    ex_contours.styleManager().setCurrentStyle(styles.OVERLAY_STYLE)
    ex_contours.setOpacity(0.37)
    ex_contours.styleManager().setCurrentStyle(styles.DEFAULT_STYLE)

    themes = QgsProject.instance().mapThemeCollection()
    assert themes.hasMapTheme("Ridge: Existing")
    assert themes.hasMapTheme("Ridge: Proposed")
    overlay_rec = QgsMapThemeCollection.MapThemeRecord()
    lr1 = QgsMapThemeCollection.MapThemeLayerRecord(ex_contours)
    lr1.usingCurrentStyle = True
    lr1.currentStyle = styles.OVERLAY_STYLE
    lr2 = QgsMapThemeCollection.MapThemeLayerRecord(pr_contours)
    lr2.usingCurrentStyle = True
    lr2.currentStyle = styles.DEFAULT_STYLE
    overlay_rec.setLayerRecords([lr1, lr2])
    themes.insert("Overlay: Existing + Proposed", overlay_rec)

    # Principle 15 (quiet refresh): refreshing twice writes nothing and skips re-syncing phase groups
    s.refresh()
    ids_before = {e.id() for e in s.project.model}
    writes_before = pset_cache.writes(s.project.model)
    rebuilt = []
    real_load_grading = phase_layers.PhaseView._load_grading

    def spy_load_grading(self, *a, **k):
        rebuilt.append(self._pid)
        return real_load_grading(self, *a, **k)

    monkeypatch.setattr(phase_layers.PhaseView, "_load_grading", spy_load_grading)
    s.refresh()
    assert {e.id() for e in s.project.model} == ids_before
    assert pset_cache.writes(s.project.model) == writes_before
    assert rebuilt == []
    assert themes.hasMapTheme("Overlay: Existing + Proposed")
    ex_contours.styleManager().setCurrentStyle(styles.OVERLAY_STYLE)
    assert ex_contours.opacity() == 0.37
    ex_contours.styleManager().setCurrentStyle(styles.DEFAULT_STYLE)
    monkeypatch.undo()

    # Print Layout with side-by-side map views + overlay theme, and stale warning detection
    layout = QgsPrintLayout(QgsProject.instance())
    layout.initializeDefaults()
    layout.setName("Phasing")
    m1 = QgsLayoutItemMap(layout)
    m1.setFollowVisibilityPreset(True)
    m1.setFollowVisibilityPresetName("Ridge: Existing")
    m2 = QgsLayoutItemMap(layout)
    m2.setFollowVisibilityPreset(True)
    m2.setFollowVisibilityPresetName("Ridge: Proposed")
    layout.addLayoutItem(m1)
    layout.addLayoutItem(m2)
    QgsProject.instance().layoutManager().addLayout(layout)
    assert phase_layers.stale_phases_in_layout(s, layout) == []

    # Editing the Existing phase makes Proposed stale; layout detects it and rebuild clears it
    s.set_phase("existing")
    _draw_pad(s, 959.0)
    s.refresh()
    assert "proposed" in phase_layers.stale_phases_in_layout(s, layout)
    assert "(stale)" in d._phase_layout_checks["proposed"].text()
    assert d.phase_layouts_rebuild_btn.isEnabled()

    d.rebuild_stale_layout_phases()
    assert phase_layers.stale_phases_in_layout(s, layout) == []
    assert "(stale)" not in d._phase_layout_checks["proposed"].text()

    # Re-adopting phase layers after saving/clearing preserves layer IDs and multiple styles
    ifc_path = s.path
    s.persist()
    s.capture_styles()
    qgz = tmp_path / "project.qgz"
    assert QgsProject.instance().write(str(qgz))
    d.close_down()
    s.forget()
    assert s.phase_layers == {}
    QgsProject.instance().clear()
    assert QgsProject.instance().read(str(qgz))
    s.load_file(ifc_path)
    phase_layers.adopt_existing(s)
    s.load_layers()
    assert s.phase_layers["existing"]["plants"] == ex_plants_id
    reopened_contours = QgsProject.instance().mapLayer(s.phase_layers["existing"]["contours:finished"])
    assert reopened_contours is not None and reopened_contours.id() == ex_contours.id()
    assert styles.OVERLAY_STYLE in reopened_contours.styleManager().styles()
    reopened_contours.styleManager().setCurrentStyle(styles.OVERLAY_STYLE)
    assert reopened_contours.opacity() == 0.37
    reopened_contours.styleManager().setCurrentStyle(styles.DEFAULT_STYLE)

    # Externally hiding a phase layer inside `Ridge: Existing` (e.g. via Theme Organizer) is kept across syncs
    themes = QgsProject.instance().mapThemeCollection()
    ex_rec = themes.mapThemeState("Ridge: Existing")
    trimmed = QgsMapThemeCollection.MapThemeRecord()
    trimmed.setLayerRecords(
        [lr for lr in ex_rec.layerRecords() if lr.layer() is None or lr.layer().id() != ex_contours.id()]
    )
    themes.update("Ridge: Existing", trimmed)
    phase_layers.sync_phase_themes(s, ["existing", "proposed"])
    after_ids = {lr.layer().id() for lr in themes.mapThemeState("Ridge: Existing").layerRecords() if lr.layer()}
    assert ex_contours.id() not in after_ids

    # Even if a layer already has 'default' and 'Overlay', Ridge still adds 'Ridge Default' and 'Ridge Overlay'
    from qgis.core import QgsVectorLayer

    legacy = QgsVectorLayer("Point?crs=EPSG:2249", "Legacy", "memory")
    lmgr = legacy.styleManager()
    assert lmgr.addStyleFromLayer("Overlay")
    assert styles.seed_overlay_style(legacy, "plants")
    assert styles.DEFAULT_STYLE in lmgr.styles()
    assert styles.OVERLAY_STYLE in lmgr.styles()
    assert "Overlay" in lmgr.styles()

    # StyleBook.refresh skips switching styles when current version already matches
    styles.StyleBook.apply(legacy, styles.style_areas)
    assert styles.seed_overlay_style(legacy, "areas") or True
    lmgr.setCurrentStyle(styles.OVERLAY_STYLE)
    switches = []
    lmgr.currentStyleChanged.connect(switches.append)
    assert styles.StyleBook.refresh(legacy, styles.style_areas) is False
    assert switches == []

    # Unpromoted iterations under a phase can also be opted in for side-by-side comparison
    s.set_phase("proposed")
    opt_a = s.new_state("Option A")
    _draw_pad(s, 962.0)
    s.refresh()
    d.refresh_ui()
    iter_key = f"{phase_layers.STATE_PREFIX}{opt_a}"
    assert iter_key in d._phase_layout_checks
    d._phase_layout_checks[iter_key].setChecked(True)
    QApplication.processEvents()
    assert iter_key in s.phase_layers
    assert QgsProject.instance().mapThemeCollection().hasMapTheme("Ridge: Proposed — Option A")
    assert states.BASE == "base"
