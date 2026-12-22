"""Soil carbon in Blender (0.33, Fen 261206): Soils › Soil carbon: the switch and the fallback written in the IFC
(QGIS reads the same), the study's table into the office library, each phase's change said; the HUD's row."""

import sqlite3

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_soil_carbon_in_blender(opened, tmp_path, monkeypatch):  # noqa: F811
    import shapely

    from ridge_blender import lists, props
    from ridge_blender.ridge_core import panel, plantareas, plantlibrary, soilcarbon, soils

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    s = opened
    gp = tmp_path / "study.gpkg"
    con = sqlite3.connect(gp)
    con.execute(f"CREATE TABLE {soilcarbon.STUDY_TABLE} (fid INTEGER PRIMARY KEY, mukey TEXT, landcover TEXT, "
                "soc_mtAcre0_30 REAL, soc_mtAcre0_100 REAL, soc_mtAcre0_999 REAL)")  # fmt: skip
    con.executemany(f"INSERT INTO {soilcarbon.STUDY_TABLE} (mukey, landcover, soc_mtAcre0_30, soc_mtAcre0_100, "
                    "soc_mtAcre0_999) VALUES (?, ?, ?, ?, ?)",
                    [("100", "Grassland", 30, 60, 70), ("100", "Deciduous Forest", 50, 100, 120)])  # fmt: skip
    con.commit()
    con.close()
    assert bpy.ops.ridge.soil_carbon_table(filepath=str(gp)) == {"FINISHED"}
    assert soilcarbon.table(s.project)
    sc = bpy.context.scene
    assert sc.ridge_soil_carbon_on is False
    sc.ridge_soil_carbon_on = True
    sc.ridge_soil_carbon_fallback = "Grassland"
    assert soilcarbon.settings(s.project) == {"on": True, "fallback": "Grassland"}
    assert props._FALLBACKS[1:] == soilcarbon.UPLAND
    u = soils.add_unit(s.project, "Paxton", shapely.box(-500, -500, 500, 500), soils.Column("P", []), key="100")
    assert u is not None
    a = plantareas.add(s.project, shapely.box(0, 0, 100, 100), "Woods", sid=s.sid)
    s.planting.set_planting_area_option(a.GlobalId, "LandCover", "deciduous")
    v = s.soilcarbon.soil_carbon_view()
    assert v["on"] and any("held in the soil, long term" in x for x in v["lines"])
    assert panel.LABELS["soil_carbon"] == "SOCMA" and lists is not None
