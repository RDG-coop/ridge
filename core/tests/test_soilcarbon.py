"""Soil carbon (0.33, Fen 261206): RDG's own study (SOCMA) brought into the soil system: the study's table in the
office library, each soil unit's existing land cover from its map, the design's land cover (the mapping sent to
RDG's colleagues), the long-term change in CO2e with its 95% range, what grading disturbs, what is left out."""

import sqlite3

import pytest
import shapely
from conftest import EPSG, ORIGIN
from ridge_core import phases, plantareas, plantlibrary, soilcarbon, soils
from ridge_core.project import RidgeProject

ACRE_FT2 = 43560.0


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    p = RidgeProject.create("Carbon", EPSG, *ORIGIN, tile_size=100.0)
    return p


def _study(path):
    """A made-up study GeoPackage (the real one is RDG's): two soils, each with three covers."""
    con = sqlite3.connect(path)
    con.execute(f"CREATE TABLE {soilcarbon.STUDY_TABLE} (fid INTEGER PRIMARY KEY, mukey TEXT, muname TEXT, "
                "landcover TEXT, soc_mtAcre0_30 REAL, soc_mtAcre0_100 REAL, soc_mtAcre0_999 REAL)")  # fmt: skip
    rows = [("100", "Paxton", "Grassland", 30.0, 60.0, 70.0), ("100", "Paxton", "Impervious", 5.0, 12.0, 14.0),
            ("100", "Paxton", "Deciduous Forest", 50.0, 100.0, 120.0),
            ("100", "Paxton", "Palustrine Emergent Wetland (C-CAP)", 90.0, 200.0, 300.0)]  # fmt: skip
    con.executemany(f"INSERT INTO {soilcarbon.STUDY_TABLE} (mukey, muname, landcover, soc_mtAcre0_30, "
                    "soc_mtAcre0_100, soc_mtAcre0_999) VALUES (?, ?, ?, ?, ?, ?)", rows)  # fmt: skip
    con.commit()
    con.close()
    return path


def _side(p):
    """The side of a square of an acre, in project units."""
    return (ACRE_FT2**0.5) * 0.3048 / p.length_unit.metres


def test_the_change_from_grassland(proj, tmp_path):
    p = proj
    n = soilcarbon.import_study(_study(tmp_path / "study.gpkg"), tmp_path / "Office")
    assert n == 4 and (tmp_path / "Office" / soilcarbon.TABLE_FILE).exists()
    tbl = soilcarbon.table(p)
    assert tbl.soc("100", "Grassland") == 60.0 and tbl.soc("100", "Grassland", "30") == 30.0
    assert tbl.infer("100", 58.0) == "Grassland" and tbl.infer("100", 105.0) == "Deciduous Forest"
    assert soilcarbon.multiplier("Grassland", "Deciduous Forest") == (2.0, 2.0, 2.0)
    assert soilcarbon.multiplier("Grassland", "Bare Land") is None
    s = _side(p) * 3
    unit = soils.add_unit(p, "Paxton", shapely.box(0, 0, s, s), soils.Column("Paxton", []), key="100")
    # nothing known yet: said, and nothing made up
    sid = phases.base_of(p, phases.phases(p)[-1]["id"])
    a = plantareas.add(p, shapely.box(0, 0, _side(p), _side(p)), "Woods", sid=sid)
    soilcarbon.set_area(p, a, cover="deciduous")
    c = soilcarbon.change(p, sid, tbl)
    assert c.mid == 0.0 and c.unknown_acres == pytest.approx(1.0, rel=1e-3)
    assert "not counted" in " ".join(soilcarbon.lines(p, c))
    # the map says the unit is grassland: an acre of it to woods doubles its 60 t C: +60 t C = +220 t CO2e
    shares = soilcarbon.covers_from_map(p, tbl, [(1.0, 1.0), (2.0, 2.0), (s - 1, s - 1)], [59.0, 61.0, 101.0])
    assert shares == {unit: {"Grassland": 2, "Deciduous Forest": 1}} or list(shares.values()) == [
        {"Grassland": 2, "Deciduous Forest": 1}
    ]
    soilcarbon.set_existing_cover(p, unit, {"Grassland": 1.0}, "test")
    c = soilcarbon.change(p, sid, tbl)
    assert c.mid == pytest.approx(60.0 * 44 / 12, rel=1e-3) and c.low <= c.mid <= c.high
    assert c.acres == {"Deciduous Forest": pytest.approx(1.0, rel=1e-3)}
    said = soilcarbon.lines(p, c, "Proposed")
    assert said[0].startswith("Proposed: +220 t CO2e held in the soil, long term")
    # a lawn instead: Grassland to Developed Open Space x 0.8: -12 t C
    soilcarbon.set_area(p, a, cover="lawn")
    c = soilcarbon.change(p, sid, tbl)
    assert c.mid == pytest.approx(60.0 * (0.8 - 1) * 44 / 12, rel=1e-3)
    # a food forest: Deciduous Forest for now, and said
    soilcarbon.set_area(p, a, cover="food_forest")
    c = soilcarbon.change(p, sid, tbl)
    assert "food_forest" in c.flags and any("map later" in x for x in soilcarbon.lines(p, c))
    # the Planting Area says what is under it: what it says wins
    soilcarbon.set_area(p, a, cover="deciduous", existing="Deciduous Forest")
    assert soilcarbon.change(p, sid, tbl).mid == 0.0
    # by phase, and the switch
    assert [name for name, _c in soilcarbon.by_phase(p, tbl)] == [ph["name"] for ph in phases.phases(p)[1:]]
    soilcarbon.set_settings(p, on=True, fallback="Grassland")
    assert soilcarbon.settings(p) == {"on": True, "fallback": "Grassland"}
    with pytest.raises(ValueError):
        soilcarbon.set_settings(p, fallback="Moon")


def test_no_table_is_said(proj):
    c = soilcarbon.change(proj, "base", soilcarbon.Table(None))
    assert "office library" in soilcarbon.lines(proj, c)[0]


def test_hardscape_and_buildings_in_the_mapping(proj, tmp_path):
    """Sealed paving and a new building: Impervious; a gravel path: left out, flagged to resolve."""
    from ridge_core import hardscape, structures

    p = proj
    soilcarbon.import_study(_study(tmp_path / "study.gpkg"), tmp_path / "Office")
    tbl = soilcarbon.table(p)
    s = _side(p)
    unit = soils.add_unit(
        p, "Paxton", shapely.box(-10 * s, -10 * s, 10 * s, 10 * s), soils.Column("P", []), key="100"
    )
    soilcarbon.set_existing_cover(p, unit, {"Grassland": 1.0})
    sid = phases.base_of(p, phases.phases(p)[-1]["id"])
    ring = [(0, 0), (s, 0), (s, s), (0, s)]
    hardscape.add(p, "Area", "Patio", coords=ring, sid=sid)
    hardscape.add(p, "Area", "Gravel path", coords=[(x + 3 * s, y) for x, y in ring], sid=sid)
    pieces = soilcarbon.design_pieces(p, sid)
    got = {pc.what: (pc.cover, pc.flag) for pc in pieces}
    assert got["Patio"] == ("Impervious", "") and got["Gravel path"] == (None, "permeable")
    c = soilcarbon.change(p, sid, tbl)
    assert c.mid < 0 and "permeable" in c.flags
    assert any("Permeable paving left out" in x for x in soilcarbon.lines(p, c))
    b = structures.new_building(p, "Studio")
    assert b is not None  # (no walls yet: no footprint, nothing counted)
    assert len(soilcarbon.design_pieces(p, sid)) == 2


def test_the_panel_and_the_hud(proj, tmp_path):
    """Soils › Soil carbon: off says nothing; on, each phase's change and the caveats; a Planting Area's Land cover
    in its options; the HUD's row."""
    from ridge_core import panel
    from ridge_core.hostsession import HostSession

    s = HostSession()
    s.project = p = proj
    s.sid = phases.base_of(p, phases.phases(p)[-1]["id"])
    v = s.soilcarbon.soil_carbon_view()
    assert v["on"] is False and v["lines"] == [] and v["table"] == panel.LABELS["soil_carbon_no_table"]
    said = s.soilcarbon.import_soil_carbon_table(_study(tmp_path / "study.gpkg"))
    assert "4 rows" in said
    side = _side(p)
    unit = soils.add_unit(p, "Paxton", shapely.box(0, 0, 3 * side, 3 * side), soils.Column("P", []), key="100")
    soilcarbon.set_existing_cover(p, unit, {"Grassland": 1.0})
    a = plantareas.add(p, shapely.box(0, 0, side, side), "Woods", sid=s.sid)
    assert "LandCover" not in [f.key for f, _v in panel.planting_area_options(p, s.sid, a.GlobalId).fields]
    s.soilcarbon.set_soil_carbon(on=True)
    keys = {f.key: val for f, val in panel.planting_area_options(p, s.sid, a.GlobalId).fields}
    assert keys["LandCover"] == "auto" and keys["ExistingLandCover"] == ""
    s.planting.set_planting_area_option(a.GlobalId, "LandCover", "deciduous")
    v = s.soilcarbon.soil_carbon_view()
    assert any("+220 t CO2e" in line for line in v["lines"]) and v["lines"][-1] == soilcarbon.CAVEATS[-1]
    s.readout.readout_selected, s.readout.readout_project = False, True
    rows = s.readout._readout_work("")
    assert rows[-1][0] == "Soil, long term (t CO2e)" and rows[-1][-1].startswith("+220.0")
