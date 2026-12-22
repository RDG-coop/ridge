"""Hardscapes meeting at a seam (0.46, Fen 261210): with Merge on, a gap no wider than the distance is filled and an
overlap given to the one higher in the list; a seam where they meet; each keeps its own material."""

import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import hardscape, seams, states


def test_a_gap_is_closed_and_an_overlap_shared_at_a_seam(flat):  # noqa: F811
    p = flat
    patio = hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    path = hardscape.add(p, hardscape.AREA, "Path", coords=[(20.4, 2), (40, 2), (40, 8), (20.4, 8)])  # 0.4 ft gap
    deck = hardscape.add(p, hardscape.AREA, "Deck", coords=[(-5, 5), (5, 5), (5, 15), (-5, 15)])  # overlaps the patio
    assert not seams.settings(p)[0]  # off at first
    assert hardscape.footprint(p, path, states.BASE).bounds[0] == pytest.approx(20.4)
    seams.set_settings(p, on=True)
    assert seams.settings(p) == (True, 0.5)
    fp_path = hardscape.footprint(p, path, states.BASE)
    assert fp_path.bounds[0] == pytest.approx(20.0, abs=1e-6)  # grown to meet the patio
    assert fp_path.area == pytest.approx(20.0 * 6.0, rel=1e-3)
    fp_patio = hardscape.footprint(p, patio, states.BASE)
    assert fp_patio.area == pytest.approx(200.0)  # the first keeps its own
    fp_deck = hardscape.footprint(p, deck, states.BASE)
    assert fp_deck.intersection(fp_patio).area == pytest.approx(0.0, abs=1e-6)  # the overlap went to the patio
    assert fp_deck.area == pytest.approx(100.0 - 25.0, rel=1e-3)
    lines = seams.seam_lines(p, states.BASE)
    assert sum(s.length for s in lines) == pytest.approx(6.0 + 5.0 + 5.0, abs=0.05)
    [s] = hardscape.solids(p, path, states.BASE)[:1]
    assert s.material == hardscape.layers(p, path)[0][0]  # its own material up to the seam
    seams.set_settings(p, distance=0.3)  # the path is now too far
    assert hardscape.footprint(p, path, states.BASE).bounds[0] == pytest.approx(20.4)
    seams.set_settings(p, on=False)
    assert seams.seam_lines(p, states.BASE) == []
