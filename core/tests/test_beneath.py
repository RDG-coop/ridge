"""Context beneath the design (0.45, Fen 261210: "context layers (QGIS and CAD) should always show beneath IFC
elements ... This could also be a toggle check box for each context type")."""

import numpy as np
import pytest
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import beneath, hardscape, linework, panel, states
from ridge_core.sampling import GradeSampler


def test_kept_beneath_unless_unticked(flat):  # noqa: F811
    p = flat
    assert beneath.below(p, "context:Parcels") and beneath.below(p, "cad:abc:lines")
    assert beneath.set_below(p, "context:Parcels", False) and not beneath.below(p, "context:Parcels")
    assert not beneath.set_below(p, "context:Parcels", False)  # (no change)
    assert beneath.below(p, "context:Roads")
    beneath.set_below(p, "cad:abc:hatches", False)
    assert not beneath.below(p, "cad:abc:lines")  # (a drawing as one)
    beneath.set_below(p, "context:Parcels", True)
    assert beneath.below(p, "context:Parcels")
    keys = [f.key for f, _v in panel.context_options(p, "Parcels").fields]
    assert keys[0] == "KeepBelow"


def test_a_context_layer_always_shown_above_and_its_resample_length(flat):  # noqa: F811
    """0.105.23 (Fen 261222: "could there also be a toggle to 'always show above' ... it would show through all the
    trees"; "under dashed it should probably have a 'resample length' which is a length unit in feet"): each context
    layer's own, kept with the project, display only; above is off at first; the length is the 2 ft every line on
    the ground has had, until its layer says otherwise, and is under Dashes."""
    from test_grading import _session

    p = flat
    s = _session(p)
    ft = 0.3048 / p.length_unit.metres
    assert not beneath.above(p, "context:Parcels") and beneath.resample(p, "context:Parcels") == 2.0 * ft
    view = {f.key: v for f, v in s.context_options("Parcels").fields}
    assert view["AlwaysAbove"] is False and view["DrapeEvery"] == round(2.0 * ft, 2)
    keys = [f.key for f, _v in s.context_options("Parcels").fields]
    assert keys[:2] == ["KeepBelow", "AlwaysAbove"] and keys.index("DrapeEvery") == keys.index("LineDash") + 1
    s.ifc_dirty = False
    s.set_context_option("Parcels", "AlwaysAbove", True)
    s.set_context_option("Parcels", "DrapeEvery", 5.0 * ft)
    assert s.ifc_dirty and beneath.above(p, "context:Parcels") and not beneath.above(p, "context:Roads")
    assert beneath.resample(p, "context:Parcels") == pytest.approx(5.0 * ft)
    assert beneath.resample(p, "context:Roads") == 2.0 * ft
    s.set_context_option("Parcels", "DrapeEvery", 0.0)  # (out of range: the nearest allowed, never refused)
    assert beneath.resample(p, "context:Parcels") == pytest.approx(0.5 * ft)
    assert not beneath.set_above(p, "context:Parcels", True)  # (no change)
    # every field of a context layer has a group, so Blender makes a control for each (Beneath the design had none)
    listed = {f.key for group in panel.FIELDS.values() for f in group}
    assert set(keys) <= listed


def test_lines_go_under_the_hardscape_and_stay_over_the_ground(flat):  # noqa: F811
    p = flat
    hardscape.add(p, hardscape.AREA, "Patio", coords=[(0, 0), (20, 0), (20, 10), (0, 10)])
    g = GradeSampler(p, states.BASE)
    fn = beneath.ground_beneath(p, states.BASE, g.sample)
    xy = np.array([[10.0, 5.0], [40.0, 5.0]])
    z0, z = g.sample(xy), fn(xy)
    up = linework.lift(p)
    assert z[0] == pytest.approx(z0[0] - 2 * up)  # under the patio: below its top once lifted
    assert z[1] == pytest.approx(z0[1])  # beside it: the ground, lifted as before
    draped = linework.drape(p, [xy], fn)[0]
    inside = (draped[:, 0] > 0.5) & (draped[:, 0] < 19.5)
    assert (draped[inside, 2] < z0[0]).all() and (draped[draped[:, 0] > 21, 2] > z0[1]).all()
