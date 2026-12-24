"""0.104.2: the panel's General (the outside review of 0.102.0; Fen 261220)."""

from __future__ import annotations

import ifcopenshell
import ifcopenshell.validate
import pytest

from ridge_core import firm, housekeeping, plantlibrary
from ridge_core.project import RidgeProject

MADE_UP = {"Name": "Example Landscape Studio", "Address": "1 Sample Lane; Exampletown, ZZ 00000",
           "Phone": "555-0100", "Email": "office@example.com", "Website": "https://example.com"}  # fmt: skip


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(plantlibrary, "folder_setting", lambda: "")
    return tmp_path


def test_the_firm_and_the_author_are_written_into_every_saved_ifc(settings):
    """Fen 261220: "please make the address and other info a setting in General"."""
    p = RidgeProject.create("Firm", 6590, 0.0, 0.0, 100.0)
    path = settings / "site.ifc"
    p.save(path)
    f = ifcopenshell.open(path)
    assert not f.by_type("IfcActor") and tuple(f.header.file_name.organization or ()) in ((), ("",))  # (none set)
    for k, v in MADE_UP.items():
        assert "kept" in firm.set_value(k, v)
    firm.set_value(firm.AUTHOR, "A. Designer")
    p.save(path)
    f = ifcopenshell.open(path)
    assert f.header.file_name.organization == ("Example Landscape Studio",)
    assert f.header.file_name.author == ("A. Designer",)
    assert f.header.file_name.originating_system.startswith("Regenerative Design Group - Ridge - ")  # (Ridge's maker)
    again = RidgeProject.open(path)
    assert firm.in_file(again) == MADE_UP
    [rel] = f.by_type("IfcRelAssignsToActor")
    assert rel.RelatedObjects[0].is_a("IfcProject") and rel.ActingRole.UserDefinedRole == firm.ROLE
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, logger)
    assert not logger.statements, logger.statements[:3]
    # saved again unchanged: nothing written again; changed: the firm as it is now, the old one gone
    assert not housekeeping.tidy(again).get("firm")
    firm.set_value("Phone", "555-0199")
    assert housekeeping.tidy(again).get("firm")
    assert firm.in_file(again)["Phone"] == "555-0199"
    assert len(again.model.by_type("IfcOrganization")) == 2  # (the firm, and Ridge's own maker: IfcApplication's)
    assert len(again.model.by_type("IfcTelecomAddress")) == 1


def test_a_computer_without_the_firm_set_takes_nothing_out(settings, monkeypatch):
    p = RidgeProject.create("Firm", 6590, 0.0, 0.0, 100.0)
    for k, v in MADE_UP.items():
        firm.set_value(k, v)
    p.save(settings / "site.ifc")
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(settings / "another computer"))
    assert firm.get()["Name"] == ""
    p.save(settings / "site.ifc")
    assert firm.in_file(RidgeProject.open(settings / "site.ifc"))["Name"] == "Example Landscape Studio"


def test_the_office_types_the_firm_once_in_the_library_folder(settings, monkeypatch):
    office = settings / "office"
    office.mkdir()
    monkeypatch.setattr(plantlibrary, "folder_setting", lambda: str(office))
    assert "office library" in firm.set_value("Name", "Example Landscape Studio")
    assert (office / firm.FILE).is_file()
    firm.set_value(firm.AUTHOR, "A. Designer")  # (each person's own: on this computer)
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(settings / "a colleague's computer"))
    assert firm.get()["Name"] == "Example Landscape Studio" and firm.get()[firm.AUTHOR] == ""


def test_help_opens_a_manual_whats_new_shortcuts_and_a_report_form(settings):
    """The outside review of 0.102.0: no Help. Every page made from what Ridge holds; the report form carries the
    version, the app and the system, and nothing of the project or the person."""
    from urllib.parse import unquote

    from ridge_core import __version__, helpdocs, panel

    help_entries = dict(panel.MENU)["Help"]
    assert all(e in help_entries for e in helpdocs.ENTRIES)
    for app in ("qgis", "blender"):
        page = Path_of(helpdocs.url("help_manual", app)).read_text(encoding="utf-8")
        import html

        for _tab, label in panel.TABS:  # (every tab, every section, the firm's rows)
            assert f"<h2>{html.escape(label)}</h2>" in page
        assert "Report a problem" in page and html.escape(panel.TIPS["firm_Address"]) in page
    news = Path_of(helpdocs.url("help_whats_new", "qgis")).read_text(encoding="utf-8")
    assert news.count("<h2>") == helpdocs.VERSIONS_SHOWN and "<h2>0.10" in news
    keys = Path_of(helpdocs.url("help_shortcuts", "blender")).read_text(encoding="utf-8")
    assert panel.TABS_KEY in keys and panel.HUD_KEY in keys
    report = unquote(helpdocs.url("help_report", "qgis"))
    assert report.startswith(helpdocs.REPOSITORY + "/issues/new?") and __version__ in report and "qgis" in report
    assert str(settings) not in report


def test_check_project_says_what_is_wrong_and_fixes_only_what_save_does(settings, monkeypatch):
    """The outside review of 0.102.0: Check project. A healthy file passes every check; a property naming a deleted
    element, a property Ridge doesn't know, a shape nothing uses, ground waiting for a Refresh and a source not found
    are each said; Fix tidies what Save tidies and nothing else; a check that can't run is said, never a pass."""
    import shapely

    from ridge_core import checkproject, pads, phases, regrade, sources

    p = RidgeProject.create("Check", 6590, 0.0, 0.0, 100.0)
    for ph in phases.phases(p):  # (its ground built, as a project's first Refresh does)
        regrade.regrade(p, ph["id"])
    p.save(settings / "site.ifc")
    checks = checkproject.run(p)
    assert [c.state for c in checks] == [checkproject.OK] * 6, [(c.title, c.lines) for c in checks]
    assert checkproject.summary(checks) == "Check project: all 6 checks passed"

    site = p.model.by_type("IfcSite")[0]
    p.set_pset(site, "Ridge_Project", {"OfficeCrs": "0" * 22})  # (a declared property holding a missing id)
    p.model.create_entity("IfcShapeRepresentation", RepresentationIdentifier="Body", Items=[])
    import ifcopenshell.api

    pset = ifcopenshell.api.run("pset.add_pset", p.model, product=site, name="Ridge_Unknown")
    ifcopenshell.api.run("pset.edit_pset", p.model, pset=pset, properties={"Something": "x"})
    pads.add_pad(p, shapely.box(0, 0, 10, 10), 100.0)
    monkeypatch.setattr(sources, "missing", lambda project: [type("S", (), {"label": "DEM", "name": "site.tif"})()])
    monkeypatch.setattr(sources, "all_sources", lambda project: ["the DEM"])
    got = {c.title: c for c in checkproject.run(p)}
    assert got["Nothing pointing at what was deleted"].state == checkproject.WARN
    assert "0" * 22 in got["Nothing pointing at what was deleted"].lines[0]
    assert (
        got["Ridge's own properties"].state == checkproject.WARN
        and "Ridge_Unknown" in got["Ridge's own properties"].lines
    )
    assert got["What Save tidies"].state == checkproject.WARN
    assert got["The ground"].state == checkproject.WARN
    assert got["The source files"].state == checkproject.WARN and "site.tif" in got["The source files"].lines[0]
    assert "shapes and styles nothing used" in checkproject.fix(p)
    assert {c.title: c for c in checkproject.run(p)}["What Save tidies"].state == checkproject.OK
    assert "Check project" in Path_of(checkproject.page(p, checkproject.run(p), "qgis")).read_text(encoding="utf-8")
    monkeypatch.setattr(sources, "missing", lambda project: 1 / 0)  # (a check that fails to run)
    with __import__("ridge_core").log.expecting(ZeroDivisionError):
        got = {c.title: c for c in checkproject.run(p)}
    assert got["The source files"].state == checkproject.COULD_NOT


def Path_of(uri):
    """A file's address as its path (on Windows too: file:///C:/... is C:\\..., 0.105.40)."""
    from pathlib import Path
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    return Path(url2pathname(urlparse(uri).path))


def test_general_tidied_and_every_tab_in_the_order_it_is_written():
    """The outside review of 0.102.0 (Fen 261220): Point Clouds in Geo; Import and Exports together at General's
    bottom; the firm in General. A tab's sections come in TAB_SECTIONS' order, in both apps (SECTIONS follows it)."""
    from ridge_core import panel

    assert panel.TAB_SECTIONS["general"] == (
        "general",
        "team",
        "firm",
        "interface",
        "tools",
        "exports",
        "imports",
        "advanced",
    )  # fmt: skip  (0.105.15, Fen 261222: Advanced always last)
    assert panel.tab_of("point_clouds") == "views"  # (0.105.18)
    for tab, _label in panel.TABS:
        for app in ("qgis", "blender"):
            shown = [s.key for s in panel.tab_sections(tab, app)]
            assert shown == [k for k in panel.TAB_SECTIONS[tab] if k in shown]
    for sec in panel.SECTIONS:  # (a sub-section after its parent)
        if sec.parent:
            assert panel.SECTION_KEYS.index(sec.parent) < panel.SECTION_KEYS.index(sec.key)


def test_general_says_the_coordinate_system_and_the_unit():
    from ridge_core import panel

    p = RidgeProject.create("Units", 6590, 0.0, 0.0, 100.0)
    assert panel.units_line(p).startswith("EPSG:6590 · ") and panel.units_line(None) == ""
