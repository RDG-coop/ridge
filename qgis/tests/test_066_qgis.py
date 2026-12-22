"""0.66.0 in QGIS: the Wetness Index (Fen 261215: "Option A is great")."""

from unittest import mock

import numpy as np
import pytest
import shapely
from test_session import CX, CY, _panel, session, site_layers  # noqa: F401 (the fixtures)


class _Def:
    def __init__(self, name):
        self._n = name

    def name(self):
        return self._n


class _FakeSaga:
    """SAGA Next Gen's Wetness Index as Processing lists it (its parameters' names)."""

    def id(self):
        return "sagang:sagawetnessindex"

    def displayName(self):
        return "Saga wetness index"

    def parameterDefinitions(self):
        return [_Def(n) for n in ("DEM", "WEIGHT", "SUCTION", "AREA_TYPE", "SLOPE_TYPE", "TWI", "AREA", "SLOPE")]

    def outputDefinitions(self):
        return [_Def(n) for n in ("TWI", "AREA", "SLOPE", "AREA_MOD")]


def _fake_run(seen):
    def run(alg_id, params, feedback=None):
        from osgeo import gdal

        seen.append((alg_id, dict(params)))
        src = gdal.Open(params["DEM"])
        wds = gdal.Open(params["WEIGHT"]) if "WEIGHT" in params else None
        w = (wds.GetRasterBand(1).ReadAsArray().astype(float) if wds is not None
             else np.full((src.RasterYSize, src.RasterXSize), 0.5))  # fmt: skip
        drv = gdal.GetDriverByName("GTiff")
        out = drv.Create(params["TWI"], src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Float32)
        out.SetGeoTransform(src.GetGeoTransform())
        out.SetProjection(src.GetProjection())
        out.GetRasterBand(1).WriteArray((6.0 + 5.0 * w).astype(np.float32))  # (a stand-in: wetter where it runs off)
        out = None
        return {"TWI": params["TWI"]}

    return run


def _paving(s):
    from ridge_qgis.ridge_core import hardscape

    cx, cy = s.project.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    hardscape.add(s.project, hardscape.AREA, "Court", coords=[(cx - 10, cy - 10), (cx + 10, cy - 10),
                                                               (cx + 10, cy + 10), (cx - 10, cy + 10)], sid=s.sid)  # fmt: skip
    s.hardscape.hardscape_pending = True
    s.ifc_dirty = True
    s.refresh()
    s.load_layers()
    return cx, cy


def test_wetness_index_runs_saga_with_ridges_weights_and_shows_the_result(session):  # noqa: F811
    """0.66.0: Work it out runs SAGA's Wetness Index on the ending terrain with Ridge's Weights grid (the design
    storm's runoff: the court sheds about 0.9 of a 3 in storm, open ground of no known soil, group B, about 0.06);
    the layer is styled as Fen's map (see-through below 6, black from 11); the result is kept for Blender (not in
    the IFC); Export writes a GeoTIFF."""
    from osgeo import gdal
    from ridge_qgis import wetness_qgis
    from ridge_qgis.ridge_core import wetness

    s = session
    cx, cy = _paving(s)
    d = _panel(s)
    d.inline_tasks = True  # (0.68.0: it runs as a background task, with the progress bar)
    seen = []
    with mock.patch.object(wetness_qgis, "algorithm", return_value=_FakeSaga()), \
            mock.patch.object(wetness_qgis, "_processing_run", side_effect=_fake_run(seen)):  # fmt: skip
        d.run_wetness()
    assert len(seen) == 2 and seen[0][0] == "sagang:sagawetnessindex"  # (0.68.0: with the weights and without)
    assert "WEIGHT" not in seen[1][1]
    params = seen[0][1]
    # (0.87.0: a new project's ground is Quality TIN, which QGIS reads through a .vrt of its tiles)
    assert params["DEM"].endswith((".tif", ".vrt")) and params["WEIGHT"].endswith(".tif")
    ds = gdal.Open(params["WEIGHT"])
    gt = ds.GetGeoTransform()
    w = ds.GetRasterBand(1).ReadAsArray()
    e, n = s.project.to_map_xy(np.array([cx]), np.array([cy]))
    c, r = int((e[0] - gt[0]) / gt[1]), int((n[0] - gt[3]) / gt[5])
    assert w[r, c] == pytest.approx(float(wetness.runoff_fraction(98.0, 3.0)), abs=1e-4)
    assert float(np.median(w)) == pytest.approx(max(float(wetness.runoff_fraction(61.0, 3.0)), wetness.MIN_WEIGHT),
                                                abs=1e-4)  # fmt: skip
    # (0.68.0, Fen 261215: "Ideally each would be in the layers including the weights") each its own layer, in a group
    for role in ("wetness:twi", "wetness:twi_plain", "wetness:sti", "wetness:weights", "wetness:groups"):
        assert s.layer(role) is not None and s.layer(role).isValid(), role
    from qgis.core import QgsProject

    root = QgsProject.instance().layerTreeRoot()
    node = root.findLayer(s.layer("wetness:twi").id())
    assert node.parent().name() == "Wetness Index" and node.itemVisibilityChecked()
    assert not root.findLayer(s.layer("wetness:weights").id()).itemVisibilityChecked()
    d.wet_show.setCurrentIndex(d.wet_show.findData("weights"))  # Show: Weights
    assert root.findLayer(s.layer("wetness:weights").id()).itemVisibilityChecked()
    assert not root.findLayer(s.layer("wetness:twi").id()).itemVisibilityChecked()
    d.wet_show.setCurrentIndex(d.wet_show.findData("twi"))
    lyr = s.layer("wetness:twi")
    assert d.wetness_box.isChecked()
    items = lyr.renderer().shader().rasterShaderFunction().colorRampItemList()
    assert [round(i.value) for i in items] == [6, 9, 10, 11] and items[0].color.alpha() == 0
    saved = wetness.load(s.project, s.sid)
    assert saved is not None and saved["twi"].shape == w.shape
    assert "group B" in d.wet_said.text()
    out = s.project.path.parent / "wet.tif"
    with mock.patch("ridge_qgis.dock.QFileDialog.getSaveFileName", return_value=(str(out), "")):
        d.export_wetness()
    assert out.exists()
    # the setting is the project's (in the IFC); another storm: worked out again (its weights differ)
    d.wet_storm.setCurrentIndex(d.wet_storm.findData("10yr"))
    assert wetness.settings(s.project)["storm"] == "10yr"
    assert s.layer("wetness:twi") is None  # (no result for that storm yet)
    assert s.layer("wetness:twi_plain") is not None  # (that one doesn't depend on the storm)


def test_wetness_index_without_saga_says_how_to_install_it(session):  # noqa: F811
    """0.66.0: without SAGA Next Gen, Work it out says what to install, and nothing is shown."""
    from ridge_qgis import wetness_qgis

    s = session
    d = _panel(s)
    d.inline_tasks = True
    said = []
    with mock.patch.object(wetness_qgis, "algorithm", return_value=None), \
            mock.patch.object(type(d), "result", lambda self, kind, msg: said.append((kind, msg))):  # fmt: skip
        d.run_wetness()
    assert said and said[-1][0] == "ERROR" and "SAGA Next Gen" in said[-1][1]
    assert s.layer("wetness:twi") is None
