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
