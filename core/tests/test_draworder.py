"""The draw order of the major elements (0.105.26)."""

import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import draworder


def test_the_draw_order_is_ridges_own_until_it_is_changed_and_is_kept(flat):  # noqa: F811
    """Fen 261222: "terrain would be at the bottom, then hardscape, then contours lines, then plants and objects over
    the contours and buildings would be at the top with nothing over them"."""
    p = flat
    assert draworder.order(p) == ["terrain", "hardscape", "contours", "planting", "objects", "structures"]
    assert draworder.rows(p)[0] == ("structures", "Structures") and draworder.rows(p)[-1][0] == "terrain"
    assert draworder.over(p, "structures", "contours") and not draworder.over(p, "contours", "planting")
    assert draworder.above(p, "contours") == ["planting", "objects", "structures"]
    assert draworder.move(p, "contours", +1) and draworder.over(p, "contours", "planting")
    assert draworder.order(p) == ["terrain", "hardscape", "planting", "contours", "objects", "structures"]
    assert not draworder.move(p, "structures", +1) and not draworder.move(p, "terrain", -1)  # (at an end)
    assert draworder.move(p, "contours", -1) and draworder.order(p) == list(draworder.DEFAULT)
    with pytest.raises(ValueError):
        draworder.set_order(p, ["terrain", "contours"])
    with pytest.raises(KeyError):
        draworder.move(p, "clouds", 1)
    # a list from a file that does not name every kind: the missing ones take Ridge's place
    p.set_pset(p.ifc_project, "Ridge_Project", {"DrawOrder": '["structures", "terrain", "nothing"]'})
    assert draworder.order(p) == ["hardscape", "contours", "planting", "objects", "structures", "terrain"]
