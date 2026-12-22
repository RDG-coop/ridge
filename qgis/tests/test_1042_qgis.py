"""0.104.2 in QGIS (the outside review of 0.102.0, Fen 261220): the Firm in General, Help and Check project in the
Ridge menu, General's order."""

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_the_firm_typed_in_general_is_kept(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import firm, plantlibrary

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(plantlibrary, "folder_setting", lambda: "")
    d = _panel(session)
    assert set(d.firm_edits) == {"Name", "Address", "Phone", "Email", "Website", "Author"}
    assert d.sections["firm"].isAncestorOf(d.firm_edits["Name"])
    d.firm_edits["Name"].setText("Example Landscape Studio")
    d.firm_edits["Name"].editingFinished.emit()
    d.firm_edits["Phone"].setText("555-0100")
    d.firm_edits["Phone"].editingFinished.emit()
    assert firm.get()["Name"] == "Example Landscape Studio" and firm.get()["Phone"] == "555-0100"
    assert "EPSG:" in d.project_label.text()  # (General: the coordinate system and unit under the file name)


def test_help_and_check_project_in_the_ridge_menu(session, tmp_path, monkeypatch):  # noqa: F811
    from qgis.PyQt.QtGui import QDesktopServices
    from qgis.PyQt.QtWidgets import QMenu

    from ridge_qgis import ridge_menu
    from ridge_qgis.ridge_core import panel

    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString())))
    d = _panel(session)
    m = QMenu()
    for heading, entries in panel.MENU:
        ridge_menu.fill(d, m.addMenu(heading), entries)
    acts = {a.objectName(): a for sub in m.findChildren(QMenu) for a in sub.actions() if a.objectName()}
    for e in ("help_manual", "help_whats_new", "help_shortcuts", "help_report", "check_project", "check_fix"):
        assert f"ridge_menu_{e}" in acts, e
    acts["ridge_menu_help_manual"].trigger()
    acts["ridge_menu_help_report"].trigger()
    acts["ridge_menu_check_project"].trigger()
    assert (
        opened[0].startswith("file:") and opened[1].startswith("https://github.com/") and "check-project" in opened[2]
    )
    acts["ridge_menu_check_fix"].trigger()  # (said; a step of Undo when it changed anything)
    assert [s.key for s in panel.tab_sections("views", "qgis")][0] == "point_clouds"  # (0.105.18: Views, at the top)
    assert "point_clouds" in d.sections
