"""The standard list (ridge_core.listkinds; the outside review of 0.102.0's R4): what every list moved onto it
keeps to, checked for all of them at once, so the next one moved is held to the same (0.105.13)."""

import pytest
from conftest import EPSG, ORIGIN

from ridge_core import listkinds, panel, states
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject

KEYS = sorted(listkinds.REGISTRY)


@pytest.fixture
def s():
    session = HostSession()
    session.project, session.sid = RidgeProject.create("Lists", EPSG, *ORIGIN), states.BASE
    return session


def test_the_standard_lists_are_the_ones_expected():
    assert KEYS == ["analyses", "buildings", "cad", "clearing", "dimensions", "draw_order", "habitat", "leaders", "materials",
                    "plans", "ponds", "seasons", "sections", "slope_breaks", "soils", "spots", "textures",
                    "vehicles", "wind_studies", "work_areas", "xsections"]  # fmt: skip
    assert all(listkinds.get(k).key == k for k in KEYS) and listkinds.get("operations") is None


@pytest.mark.parametrize("key", KEYS)
def test_a_standard_list_keeps_to_the_standard(s, key):
    """Its + choices have their words and hover texts; on a project with nothing in it, its rows are a list (of
    panel Items), no row has no options, and a + choice or a button it doesn't know is refused (KeyError), never
    taken for another."""
    kind = listkinds.get(key)
    for how in kind.adds:
        assert panel.LABELS[how] and panel.TIPS[how], how
    rows = s.kept_items(key)
    assert isinstance(rows, list) and all(isinstance(r, panel.Item) and r.id and r.name for r in rows)
    assert s.kept_options(key, "") is None
    with pytest.raises(KeyError):
        s.kept_add(key, "no such way to add")
    with pytest.raises(KeyError):
        s.kept_action(key, rows[0].id if rows else "x", "no such button")
    assert isinstance(kind.one_at_a_time, bool) and isinstance(kind.eyes, bool) and isinstance(kind.renamable, bool)
    if kind.one_at_a_time:
        assert s.kept_used(key) in ("", *[r.id for r in rows])


def test_no_project_no_rows():
    s = HostSession()
    assert all(s.kept_items(k) == [] and s.kept_options(k, "x") is None for k in KEYS)


def test_every_section_says_whether_it_follows_the_design_state():
    """0.105.24 (Fen 261222: "Everything in the Lib panel is independent of design states, everything else is by
    design state"; "I guess we should have some kind of list of these ... a table in the Manual"): every section of
    every tab has its line; Lib's are all the library; no other is; the Manual prints the table."""
    from ridge_core import helpdocs

    shown = [k for keys in panel.TAB_SECTIONS.values() for k in keys]
    assert set(shown) == set(panel.STATE_SCOPE), set(shown) ^ set(panel.STATE_SCOPE)
    for key in shown:
        scope, what = panel.STATE_SCOPE[key]
        assert scope in (panel.BY_STATE, panel.EVERY_STATE, panel.LIBRARY) and what
        assert (scope == panel.LIBRARY) == (key in panel.TAB_SECTIONS["lib"]), key
    for key in (
        "operations",
        "planting",
        "planting_areas",
        "clearing",
        "hardscape",
        "structures",
        "objects",
        "water",
    ):
        assert panel.STATE_SCOPE[key][0] == panel.BY_STATE
    text = helpdocs.manual("blender")
    assert "Iterations: what follows them" in text and "<td>Structures</td><td>By iteration</td>" in text
