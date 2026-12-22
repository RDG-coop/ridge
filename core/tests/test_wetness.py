"""Wetness Index (0.66.0, Fen 261215): the runoff weights, the soils' hydrologic groups, the soil-topographic index,
the settings kept in the IFC, the look."""

import numpy as np
import pytest
import shapely
from test_grading import proj  # noqa: F401 (the fixture)

from ridge_core import hardscape, soils, states, wetness


def test_runoff_by_tr55():
    """TR-55: Q = (P − 0.2S)² / (P + 0.8S), S = 1000/CN − 10; nothing runs off below the initial abstraction."""
    assert float(wetness.runoff_fraction(98.0, 3.0)) == pytest.approx(0.923, abs=0.001)
    assert float(wetness.runoff_fraction(80.0, 3.0)) == pytest.approx(0.417, abs=0.01)  # (permeable: about 0.4)
    assert float(wetness.runoff_fraction(61.0, 1.0)) == 0.0  # (group B open space: a 1 in storm soaks in)
    assert wetness.runoff_fraction([39, 61, 74, 80], 4.5).tolist() == sorted(wetness.runoff_fraction(
        [39, 61, 74, 80], 4.5).tolist())  # fmt: skip


def test_hydrologic_groups_from_ksat_and_depths(proj):  # noqa: F811
    p = proj
    ft = 0.3048 / p.length_unit.metres
    hz = lambda k: soils.Horizon("A", 0.0, 2.0 * ft, ksat=k)  # noqa: E731
    assert wetness.hydrologic_group(soils.Column("Sand", [hz(60.0)]), p) == "A"
    assert wetness.hydrologic_group(soils.Column("Loam", [hz(20.0)]), p) == "B"
    assert wetness.hydrologic_group(soils.Column("Silt", [hz(3.0)]), p) == "C"
    assert wetness.hydrologic_group(soils.Column("Clay", [hz(0.5)]), p) == "D"
    assert wetness.hydrologic_group(soils.Column("Shallow", [hz(60.0)], rock=1.0 * ft), p) == "D"  # (rock at 30 cm)
    assert wetness.hydrologic_group(soils.Column("Wet", [hz(60.0)], water=1.0 * ft), p) == "D"
    assert wetness.hydrologic_group(soils.Column("Unknown", [soils.Horizon("A", 0.0, 1.0)]), p) == ""
    t = wetness.transmissivity(soils.Column("Loam", [hz(10.0)]), p)  # 10 µm/s × 0.61 m
    assert t == pytest.approx(10e-6 * 86400 * 0.6096, rel=1e-3)


def test_weights_from_paving_soils_and_the_storm(proj):  # noqa: F811
    """Paving sheds most of the storm, permeable paving less, open ground by its soil's group (B where unknown)."""
    p = proj
    ft = 0.3048 / p.length_unit.metres
    soils.add_unit(p, "Clay", shapely.box(0, -50, 50, 50), soils.Column("Clay", [soils.Horizon("A", 0.0, 3.0 * ft,
                                                                                              ksat=0.5)]))  # fmt: skip
    hardscape.add(p, hardscape.AREA, "Court", coords=[(-40, -10), (-20, -10), (-20, 10), (-40, 10)])
    gravel = hardscape.add(p, hardscape.AREA, "Gravel path", coords=[(-15, -10), (-5, -10), (-5, 10), (-15, 10)])
    hardscape.set_layers(p, gravel, [("Gravel", 4.0)])
    g = wetness.grids(p, states.BASE, np.array([[-30.0, 0.0], [-10.0, 0.0], [25.0, 0.0], [-30.0, 40.0]]))
    assert g["cn"].tolist() == [98.0, 80.0, 80.0, 61.0]
    assert g["group"].tolist()[2:] == ["D", "B"]
    assert g["weight"][0] > g["weight"][1] > 0 and any("group B" in n for n in g["notes"])
    # (0.68.0, Fen 261215, the TWI from -88.4: ground that soaks up a whole storm counted for nothing)
    g1 = wetness.grids(p, states.BASE, np.array([[25.0, 0.0]]), p_in=0.5)
    assert float(g1["weight"][0]) == wetness.MIN_WEIGHT and g1["code"].tolist() == [4.0]
    wetness.set_setting(p, "storm", "1in")
    assert wetness.storm_depth_in(p) == 1.0 and wetness.settings(p)["storm"] == "1in"
    wetness.set_setting(p, "storm", "custom")
    wetness.set_setting(p, "depth_in", 2.5)
    assert wetness.storm_depth_in(p) == 2.5
    with pytest.raises(ValueError):
        wetness.set_setting(p, "storm", "hurricane")


def test_soil_topographic_index_and_the_look():
    sti = wetness.soil_topographic(np.array([9.0, 9.0, 9.0]), np.array([1.0, np.e, np.nan]))
    assert sti[0] == pytest.approx(9.0) and sti[1] == pytest.approx(8.0) and np.isnan(sti[2])
    c = wetness.rgba(np.array([5.0, 9.0, 10.0, 12.0, np.nan]))
    assert c[0, 3] == 0 and c[-1, 3] == 0  # (dry and unknown: see-through)
    assert c[1, :3] == pytest.approx([0x6A / 255, 0x3D / 255, 1.0]) and c[1, 3] == 1.0
    assert c[3, :3] == pytest.approx([0, 0, 0])
