"""Labels placed where they don't overlap (0.44, Fen 261210: "sometimes the station labels get jumbled")."""

from ridge_core import labelplace


def _overlap(a, b):
    return labelplace._overlap(a.box(), b.box())


def test_labels_at_nearly_the_same_point_are_put_apart_with_leaders():
    """His Iteration 3 screenshot: S6, S7, S8 and S9 within a few feet of each other, their four lines of text on top
    of one another. Each gets a spot of its own around its point; its leader runs from its point to its top line."""
    box = (70.0, 48.0)  # four lines of text
    pts = [(200.0, 200.0), (204.0, 203.0), (207.0, 199.0), (210.0, 205.0), (400.0, 400.0)]
    out = labelplace.place([(p, box) for p in pts])
    for i in range(len(out)):
        for j in range(i + 1, len(out)):
            assert _overlap(out[i], out[j]) == 0.0, (i, j)
    assert not out[4].moved  # one on its own stays where it first goes: above and to the right
    assert out[4].x > 400.0 and out[4].y > 400.0
    a, b = labelplace.leader(pts[1], out[1], 12.0)
    assert a == pts[1] and b[1] == out[1].y + out[1].h - 6.0 and b[0] in (out[1].x, out[1].x + out[1].w)


def test_a_label_keeps_clear_of_what_is_already_on_the_screen():
    out = labelplace.place([((100.0, 100.0), (40.0, 12.0))], taken=[(100.0, 100.0, 200.0, 200.0)])
    assert labelplace._overlap(out[0].box(), (100.0, 100.0, 200.0, 200.0)) == 0.0
