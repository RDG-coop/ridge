"""Soil carbon in QGIS (0.33, Fen 261206): Soils › Soil carbon: the study's table into the office library, the
study's map read over the soil units (a made-up GeoTIFF here; the real one is streamed), each phase's change."""

import sqlite3

import numpy as np
import shapely
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _study(path):
    from ridge_qgis.ridge_core import soilcarbon

    con = sqlite3.connect(path)
    con.execute(f"CREATE TABLE {soilcarbon.STUDY_TABLE} (fid INTEGER PRIMARY KEY, mukey TEXT, landcover TEXT, "
                "soc_mtAcre0_30 REAL, soc_mtAcre0_100 REAL, soc_mtAcre0_999 REAL)")  # fmt: skip
    con.executemany(f"INSERT INTO {soilcarbon.STUDY_TABLE} (mukey, landcover, soc_mtAcre0_30, soc_mtAcre0_100, "
                    "soc_mtAcre0_999) VALUES (?, ?, ?, ?, ?)",
                    [("100", "Grassland", 30, 60, 70), ("100", "Deciduous Forest", 50, 100, 120)])  # fmt: skip
    con.commit()
    con.close()
    return path


def _map(path, project, value):
    """A GeoTIFF of carbon at 0-100 cm over the project's origin, in its own CRS."""
    from osgeo import gdal, osr

    oe, on, _oz = project.origin
    ds = gdal.GetDriverByName("GTiff").Create(str(path), 60, 60, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((oe - 300, 10, 0, on + 300, 0, -10))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(int(project.epsg))
    ds.SetProjection(srs.ExportToWkt())
    a = np.full((60, 60), value, np.float32)
    a[:, :20] = 101.0  # (a strip of woods)
    ds.GetRasterBand(1).WriteArray(a)
    ds = None
    return path


def test_soil_carbon_in_qgis(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis.ridge_core import plantlibrary, soilcarbon, soils

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    s = session
    d = _panel(s)
    d.refresh_ui()
    assert d.soil_carbon_on.text() == "Soil carbon" and not d.soil_carbon_on.isChecked()
    assert "isn't in the office library" in d.soil_carbon_said.text()
    assert "rows kept in the office library" in d.import_soil_carbon_table(str(_study(tmp_path / "s.gpkg")))
    unit = soils.add_unit(s.project, "Paxton", shapely.box(-200, -200, 200, 200), soils.Column("P", []), key="100")
    said = d.read_soil_carbon_map(str(_map(tmp_path / "soc.tif", s.project, 59.0)))
    assert "for 1 soil unit" in said[0]
    shares = soilcarbon.existing_cover(unit)
    assert set(shares) == {"Grassland", "Deciduous Forest"} and shares["Grassland"] > shares["Deciduous Forest"]
    d.soil_carbon_on.setChecked(True)
    assert soilcarbon.settings(s.project)["on"] and "Source: Land Cover-Adjusted" in d.soil_carbon_said.text()
    d.soil_carbon_fallback.setCurrentIndex(d.soil_carbon_fallback.findData("Grassland"))
    d.soil_carbon_fallback.activated.emit(d.soil_carbon_fallback.currentIndex())
    assert soilcarbon.settings(s.project)["fallback"] == "Grassland"
    # a map that can't be read: said, nothing made up
    bad = d.read_soil_carbon_map(str(tmp_path / "missing.tif"))
    assert "couldn't be read" in bad[0]
