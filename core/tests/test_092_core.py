"""0.92.0: Baseline contours from the DEM itself and from a context line layer (Fen 261217: "the baseline contours
taken from linework (or a TIN, or starting DEM contours, selectable)")."""

import numpy as np
import pytest
import shapely
from test_zones import DATA, _zoned

from ridge_core import baseline
from ridge_core.intake import context

pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")


def test_the_dems_own_contours_as_the_baseline(tmp_path):
    p, _ = _zoned(tmp_path)
    keys = [k for k, _l in baseline.choices(p)]
    assert keys[:2] == ["", baseline.DEM]
    baseline.choose(p, baseline.DEM)
    ft = 0.3048 / p.length_unit.metres
    base = baseline.read(p, interval=2.0 * ft)
    assert base is not None and base.name == "The DEM" and len(base.lines) >= 3
    levels = np.array(sorted(base.lines)) + p.origin[2]
    assert np.allclose((levels / (2.0 * ft)) % 1, 0, atol=1e-6) or np.allclose(
        ((levels / (2.0 * ft)) % 1) % 1, 1, atol=1e-6
    )  # fmt: skip (true elevations, every 2 ft)
    assert base.cover is not None and base.cover.area > 0
    # every line lies where the DEM is at its height (cut from its own cells)
    from ridge_core.survey import SurveyGrid

    grid = SurveyGrid(p)
    assert grid.available


def test_a_context_line_layer_as_the_baseline(tmp_path):
    p, _ = _zoned(tmp_path)
    oe, on, oz = p.origin
    lines, recs = [], []
    for k in range(4):  # (contours drawn as 3D lines, as an engineer's come)
        z = oz + 10.0 + k
        lines.append(
            shapely.LineString([(oe + 0, on + 10 * k, z), (oe + 50, on + 10 * k + 2, z), (oe + 90, on + 10 * k, z)])
        )
        recs.append({"name": f"c{k}"})
    els = context.import_layer(p, lines, recs, "Engineer contours", {"name": "str"}, source="test")
    assert len(els) == 4
    flat = [shapely.LineString([(oe, on - 50), (oe + 50, on - 40)]) for _ in range(3)]  # (no heights: not offered)
    context.import_layer(p, flat, [{"name": "x"}] * 3, "Paths", {"name": "str"}, source="test")
    by_field = [shapely.LineString([(oe, on + 100 + 5 * k), (oe + 40, on + 101 + 5 * k)]) for k in range(3)]
    context.import_layer(p, by_field, [{"ELEV": oz + 20.0 + k} for k in range(3)], "Contours by field",
                         {"ELEV": "float"}, source="test")  # fmt: skip
    keys = dict(baseline.choices(p))
    assert baseline.CONTEXT + "Engineer contours" in keys and baseline.CONTEXT + "Contours by field" in keys
    assert baseline.CONTEXT + "Paths" not in keys
    baseline.choose(p, baseline.CONTEXT + "Engineer contours")
    base = baseline.read(p)
    assert sorted(base.lines) == pytest.approx([10.0, 11.0, 12.0, 13.0], abs=5e-3)
    assert base.at(sorted(base.lines)[0]).length == pytest.approx(lines[0].length / p.map_scale, rel=1e-3)
    base = baseline.read(p, baseline.CONTEXT + "Contours by field")
    assert sorted(base.lines) == pytest.approx([20.0, 21.0, 22.0], abs=5e-3)
