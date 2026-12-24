"""The draw order of the major elements (0.105.26)."""

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import draworder


def test_the_draw_order_is_ridges_own_until_it_is_changed_and_is_kept(flat):  # noqa: F811
    """Fen 261222: "terrain would be at the bottom, then hardscape, then contours lines, then plants and objects over
    the contours and buildings would be at the top with nothing over them"."""
    p = flat
    assert draworder.order(p) == [
        "terrain",
        "pointclouds",
        "hardscape",
        "contours",
        "planting",
        "objects",
        "structures",
    ]
    assert draworder.rows(p)[0] == ("structures", "Structures") and draworder.rows(p)[-1][0] == "terrain"
    assert draworder.over(p, "structures", "contours") and not draworder.over(p, "contours", "planting")
    assert draworder.above(p, "contours") == ["planting", "objects", "structures"]
    assert draworder.move(p, "contours", +1) and draworder.over(p, "contours", "planting")
    assert draworder.order(p) == [
        "terrain",
        "pointclouds",
        "hardscape",
        "planting",
        "contours",
        "objects",
        "structures",
    ]
    assert not draworder.move(p, "structures", +1) and not draworder.move(p, "terrain", -1)  # (at an end)
    assert draworder.move(p, "contours", -1) and draworder.order(p) == list(draworder.DEFAULT)
    with pytest.raises(ValueError):
        draworder.set_order(p, ["terrain", "contours"])
    with pytest.raises(KeyError):
        draworder.move(p, "clouds", 1)
    # a list from a file that does not name every kind: the missing ones take Ridge's place
    p.set_pset(p.ifc_project, "Ridge_Project", {"DrawOrder": '["structures", "terrain", "nothing"]'})
    assert draworder.order(p) == [
        "pointclouds",
        "hardscape",
        "contours",
        "planting",
        "objects",
        "structures",
        "terrain",
    ]


def test_point_clouds_are_in_the_draw_order_between_the_terrain_and_the_hardscape(flat):  # noqa: F811
    """Fen 261224: "add the point clouds to the draw order, and put them between hardscape and terrain". A project
    whose order was kept before there were point clouds in it has them just over the terrain's place in Ridge's
    own order: under the hardscape."""
    import json

    p = flat
    now = draworder.order(p)
    assert now.index("terrain") < now.index("pointclouds") < now.index("hardscape")
    assert ("pointclouds", "Point clouds") in draworder.rows(p)
    assert draworder.kind_of_role("survey:abc") == "pointclouds" and draworder.kind_of_role("terrain:x") == "terrain"
    old = ["terrain", "hardscape", "planting", "contours", "objects", "structures"]  # (kept by 0.105.26 to .47)
    p.set_pset(p.ifc_project, "Ridge_Project", {"DrawOrder": json.dumps(old)})
    now = draworder.order(p)
    assert now == ["terrain", "pointclouds", "hardscape", "planting", "contours", "objects", "structures"]
    assert draworder.said(p, "pointclouds") == "Point clouds: drawn over Terrain, under Hardscape"
    assert draworder.said(p, "terrain").endswith("under everything else in the list")


def test_the_draw_order_is_a_standard_list_moved_by_its_arrows(flat):  # noqa: F811
    """Fen 261224: "Seems like this draw order panel should just be a standard list too". Its rows are the kinds,
    the top first; an arrow moves one; nothing is added, renamed or removed."""
    from ridge_core import listkinds, states
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project, s.sid = flat, states.BASE
    kind = listkinds.get("draw_order")
    assert kind.moves and not kind.renamable and kind.adds == () and not kind.one_at_a_time
    rows = s.kept_items("draw_order")
    assert [r.id for r in rows] == list(reversed(draworder.DEFAULT)) and rows[0].name == "Structures"
    assert s.kept_move("draw_order", "contours", -1)  # (up the list: over the plants)
    assert draworder.over(flat, "contours", "planting") and s.ifc_dirty
    assert [r.id for r in s.kept_items("draw_order")].index("contours") == 2
    assert not s.kept_move("draw_order", "structures", -1)  # (the top already)
    assert s.kept_options("draw_order", "contours").lines == [
        "Contours: drawn over Plants and planting areas, under Entourage and objects"
    ]
    with pytest.raises(ValueError):
        s.kept_remove("draw_order", "contours")
    assert not s.kept_rename("draw_order", "contours", "Lines")
    assert s.kept_move("draw_order", "contours", 1) and draworder.order(flat) == list(draworder.DEFAULT)
