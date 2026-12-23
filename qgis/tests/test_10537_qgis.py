"""0.105.37 in QGIS: a QGIS project made on another computer finds its Ridge project; a later phase's clearing."""

import shutil

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_qgis_project_made_on_another_computer_finds_its_ridge_project(session, tmp_path):  # noqa: F811
    """Fen 261223: "do you see any other issues with sharing files between different people that are on different
    computers? Paths?": the QGIS project keeps the IFC's whole path, another path on every computer. Not there, it
    is looked for from the QGIS project's own folder, and what is found is kept."""
    from qgis.core import QgsProject

    s = session
    d = _panel(s)
    site = tmp_path / "Shared drives" / "Team" / "Site A"
    (site / "3D").mkdir(parents=True)
    (site / "Maps").mkdir()
    ifc = site / "3D" / "site.ifc"
    shutil.copyfile(s.project.path, ifc)
    prj = QgsProject.instance()
    was_name = prj.fileName()
    was_path, _ok = prj.readEntry("ridge", "project_path", "")
    try:
        prj.setFileName(str(site / "Maps" / "site.qgz"))
        prj.writeEntry("ridge", "project_path", "H:\\Shared drives\\Team\\Site A\\3D\\site.ifc")
        prj.writeEntry("ridge", "project_rel", "")
        assert d._project_path() == (str(ifc), True)
        assert prj.readEntry("ridge", "project_path", "")[0] == str(ifc)  # (kept: found once)
        prj.writeEntry("ridge", "project_path", "H:\\Elsewhere\\other.ifc")
        assert d._project_path() == ("H:\\Elsewhere\\other.ifc", True)  # (not here: said as before, Locate…)
        prj.writeEntry("ridge", "project_rel", "..\\3D\\site.ifc")  # (as an older Ridge on Windows would keep it)
        assert d._project_path() == (str(ifc), True)
    finally:
        prj.setFileName(was_name)
        prj.writeEntry("ridge", "project_path", was_path)
        prj.removeEntry("ridge", "project_rel")


def test_a_clearing_of_a_later_phase_is_not_in_the_layer_of_an_earlier_one(session):  # noqa: F811
    """Fen 261223: "I have a clearing thats in the proposed phase, but when Im viewing existing, I still see it"."""
    import shapely

    from ridge_qgis.ridge_core import phases

    s = session
    ids = [q["id"] for q in phases.phases(s.project)]
    later = ids[1] if len(ids) > 1 else phases.add_phase(s.project, "Proposed")
    s.set_phase(later)
    guid = s.clearings.add_clearing(shapely.box(5, 5, 25, 25), "Proposed roof")
    s.load_clearings()

    def drawn():
        lyr = s.layer("clearings")
        return [] if lyr is None else [f for f in lyr.getFeatures() if f["ridge_guid"] == guid]

    assert drawn()
    s.set_phase(ids[0])
    s.load_clearings()
    assert not drawn() and not s.pending_edits()  # (not drawn; and never read as a clearing deleted)
    s.set_phase(later)
    s.load_clearings()
    assert drawn()
