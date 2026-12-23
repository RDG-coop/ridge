"""0.91.0: the Views tab, the tab that needs attention, the search, the pop-up menu's two tiers, Interface's
carets, Show IFC outline (Fen 261217)."""

from ridge_core import panel


def test_views_is_a_tab_beside_general():
    """Fen 261217: "split out the following panels under General to a panel next to general": Sections, Plans, Work
    Area, Labels, Context; "Views is good"."""
    assert [k for k, _l in panel.TABS][:2] == ["general", "views"]
    # (0.105.15, Fen 261222: "in the views tab, Context should go at the top")
    assert panel.TAB_SECTIONS["views"] == ("point_clouds", "context", "sections", "plans", "work_area", "labels",
                                            "dimensions", "leaders")  # fmt: skip
    for k in panel.TAB_SECTIONS["views"]:
        assert k not in panel.TAB_SECTIONS["general"] and panel.tab_of(k) == "views"
    # (0.104.2: in Geo; 0.105.18, Fen 261222: "place point clouds under Views at the top of the list")
    assert panel.TAB_SECTIONS["views"][0] == "point_clouds" and "views" in panel.TAB_TIPS


def test_the_tab_that_needs_attention():
    """Fen 261217: "If the 'needs attention' warning is up at the top, can the text of the tab that the attention is
    needed under be bold?\""""
    team = {"kind": "warning", "text": "The file was saved elsewhere since you opened it", "details": []}
    line = panel.status_line(team=team)
    assert panel.bar_status(line) == "Needs attention" and panel.attention_tab(line) == "general"
    line = panel.status_line(recovery={"title": "Ridge closed without saving this project", "text": "x"})
    assert panel.attention_tab(line) == "general"
    assert panel.attention_tab(panel.status_line(dirty=True)) == ""
    assert panel.attention_tab(panel.status_line(pending={"plants": 2})) == ""  # (Refresh needed: no tab)


def test_the_search_finds_sections_and_settings():
    """Fen 261217: "a search bar ... that could search for features and bring up a list below if found, and then
    clicking the items brings you to it"."""
    for app in ("qgis", "blender"):
        found = panel.search("smoothing", app)
        assert found and found[0].text == "Smoothing" and found[0].section == "terrain"
        assert found[0].where.startswith("Geo › Terrain")
        found = panel.search("work area", app)
        assert found[0].section == "work_area" and found[0].row == "" and found[0].where == "Views › Work Area"
        assert any(f.text == "Show IFC outline" for f in panel.search("outline", app)) == (app == "qgis")
    assert panel.search("", "qgis") == [] and panel.search("zzzz nothing", "qgis") == []
    assert len(panel.search("e", "qgis", most=7)) == 7
    assert "search" in panel.TOP_ROWS and panel.TIPS["search"]


def test_the_pop_up_menu_has_each_tabs_sections():
    """Fen 261217: "when you click on one of them, a second tier menu comes up of all the carrot panels under that
    tab"."""
    tabs = panel.popup_tabs("qgis")
    assert [t for t, _l, _s in tabs] == [k for k, _l in panel.TABS]
    views = dict((t, s) for t, _l, s in tabs)["views"]
    assert [k for k, _t in views] == ["point_clouds", "context", "sections", "plans", "work_area", "labels",
                                      "dimensions", "leaders"]  # fmt: skip
    assert panel.TABS_KEY == "Alt+3" and "Pop-up menu" in panel.LABELS["tabs_pie"]


def test_interface_has_a_caret_and_a_sentence_for_each():
    """Fen 261217: each of the pop-up menu and Click for options "Under interface should have its own carrot menu",
    "Doesnt need a toggle, but the correct hotkey should be displayed"; "Each item under the interface should have a
    one sentence description"."""
    subs = [x for x in panel.SECTIONS if x.parent == "interface"]
    assert [x.key for x in subs][:2] == ["popup_menu", "click_options"]
    assert panel.section("interface").rows == ()
    for x in subs:
        about = [r for r in x.rows if r.startswith("about:")]
        assert about, x.key
        assert panel.about(about[0]).endswith(".") and panel.about(about[0]).count(".") >= 1
    assert panel.HUD_KEY == "Alt+`" and panel.HUD_KEY in panel.about("about:click_options")
    assert panel.TABS_KEY in panel.about("about:popup_menu")
    assert panel.LABELS["hud"] == panel.LABELS["popup"] == "Click for options"


def test_show_ifc_outline_is_under_label_structures():
    """Fen 261217: "a toggle under 'label structures' called 'show IFC outline' and have it selected by default"."""
    rows = panel.section("structures").rows
    assert rows.index("structure_outline") == rows.index("structure_labels") + 1
    assert panel.LABELS["structure_outline"] == "Show IFC outline"
    from ridge_core.structureservice import StructureService

    assert StructureService.structure_outline_on is True


def test_every_section_is_in_a_tab():
    """0.105.11: a new section must be put in a tab (AGENTS, the panel's rule): said when the panel is read, and
    here; every sub-section's parent is a section."""
    in_tabs = {k for keys in panel.TAB_SECTIONS.values() for k in keys}
    assert not [s.key for s in panel.SECTIONS if not s.parent and s.key not in in_tabs]
    assert not [k for k in in_tabs if k not in panel.SECTION_KEYS]
    assert all(s.parent in panel.SECTION_KEYS for s in panel.SECTIONS if s.parent)
