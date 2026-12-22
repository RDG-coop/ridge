"""Soils in QGIS (0.27, Fen 261204): the survey brought in from a geodatabase laid out as SSURGO's,
the Soils caret in Terrain (the units, a test pit, the switches, the cut by horizon), its layers."""

import numpy as np
import shapely
from test_session import _panel, _pump, session, site_layers  # noqa: F401 (the fixtures)

FT = 30.48


def _survey(path, project):
    """A small survey over the session's site: its west half one soil, its east half another."""
    import pyproj
    from osgeo import ogr, osr

    srs = osr.SpatialReference()
    srs.ImportFromEPSG(5070)
    to = pyproj.Transformer.from_crs(project.epsg, 5070, always_xy=True)

    def box(x0, y0, x1, y1):
        g = project.geom_to_map(shapely.segmentize(shapely.box(x0, y0, x1, y1), 50.0))
        return shapely.transform(g, lambda c: np.column_stack(to.transform(c[:, 0], c[:, 1])))

    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))

    def table(name, rows, geom=None):
        lyr = ds.CreateLayer(name, srs if geom else None, ogr.wkbPolygon if geom else ogr.wkbNone)
        for k, v in rows[0].items():
            lyr.CreateField(ogr.FieldDefn(k, ogr.OFTString if isinstance(v, str) else ogr.OFTReal))
        for i, r in enumerate(rows):
            f = ogr.Feature(lyr.GetLayerDefn())
            for k, v in r.items():
                if v is not None:
                    f.SetField(k, v)
            if geom:
                f.SetGeometry(ogr.CreateGeometryFromWkb(shapely.to_wkb(geom[i])))
            lyr.CreateFeature(f)

    table("MUPOLYGON", [{"MUKEY": "101"}, {"MUKEY": "102"}], [box(-3000, -3000, 0, 3000), box(0, -3000, 3000, 3000)])
    table("mapunit", [{"mukey": "101", "musym": "PaB", "muname": "Paxton fine sandy loam"},
                      {"mukey": "102", "musym": "HkC", "muname": "Hinckley loamy sand"}])  # fmt: skip
    table("component", [{"mukey": "101", "cokey": "c1", "compname": "Paxton", "comppct_r": 85.0},
                        {"mukey": "101", "cokey": "c2", "compname": "Woodbridge", "comppct_r": 10.0},
                        {"mukey": "102", "cokey": "c3", "compname": "Hinckley", "comppct_r": 90.0}])  # fmt: skip
    table("chorizon", [
        {"cokey": "c1", "chkey": "h1", "hzname": "Ap", "hzdept_r": 0.0, "hzdepb_r": 0.75 * FT},
        {"cokey": "c1", "chkey": "h2", "hzname": "Bw", "hzdept_r": 0.75 * FT, "hzdepb_r": 2.5 * FT},
        {"cokey": "c3", "chkey": "h3", "hzname": "A", "hzdept_r": 0.0, "hzdepb_r": 0.5 * FT},
        {"cokey": "c3", "chkey": "h4", "hzname": "C", "hzdept_r": 0.5 * FT, "hzdepb_r": 5.0 * FT}])  # fmt: skip
    table("chtexturegrp", [{"chkey": "h1", "rvindicator": "Yes", "texdesc": "Fine sandy loam"},
                           {"chkey": "h4", "rvindicator": "Yes", "texdesc": "Gravelly sand"}])  # fmt: skip
    table("muaggatt", [{"mukey": "101", "wtdepannmin": 2.0 * FT}, {"mukey": "102", "wtdepannmin": None}])
    ds = None  # noqa: F841 (closed: written)


def test_the_soil_survey_the_soils_caret_and_its_layers(session, tmp_path, monkeypatch):  # noqa: F811
    from qgis.gui import QgsCollapsibleGroupBox
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel, soils

    s = session
    d = _panel(s)
    box = d.findChild(QgsCollapsibleGroupBox, "ridge_caret_soils")
    # 0.42 (Fen 261209): the checkbox for all soils on the Soils caret itself; inside it Soils (SSURGO) and SOCMA
    assert box is not None and box.title() == "Soils (SSURGO)" and not box.isCheckable()
    assert d.sections["soils"].isCheckable() and d.sections["soils"].isAncestorOf(d.soil_carbon_box)
    assert d.soil_carbon_box.title() == "SOCMA" and not box.isAncestorOf(d.soil_carbon_box)
    lst = d.lists["soils"]
    assert lst.provider.items() == [] and d.soil_said.text() == panel.LABELS["soils_none"]
    gdb = tmp_path / "gSSURGO_XX.gpkg"
    _survey(gdb, s.project)
    msg = d.import_soils(str(gdb))
    assert msg.startswith("2 soil units brought in from gSSURGO_XX")
    names = {it.name for it in lst.provider.items()}
    assert names == {"Paxton fine sandy loam", "Hinckley loamy sand"}
    lyr = s.layer("soil_units")
    assert lyr.featureCount() == 2 and lyr.readOnly()
    assert {f["component"] for f in lyr.getFeatures()} == {"Paxton", "Hinckley"}
    unit = next(it.id for it in lst.provider.items() if it.name.startswith("Paxton"))
    lst.select_id(unit)
    d.show_soils()
    assert "0 to 0.8 ft: Ap fine sandy loam" in d.soil_said.text().split("\n")  # (0.31: in Info, at the bottom)
    # 0.31 (Fen 261205): Show soil lines and labels just under Soils' own checkbox; the Key's colours
    d.soil_show["soil_labels"].setChecked(False)
    assert not s.layer("soil_units").labelsEnabled()
    d.soil_show["soil_lines"].setChecked(False)
    from qgis.core import QgsProject

    node = QgsProject.instance().layerTreeRoot().findLayer(s.layer("soil_units").id())
    assert not node.itemVisibilityChecked()
    d.soil_show["soil_lines"].setChecked(True)
    d.soil_show["soil_labels"].setChecked(True)
    assert node.itemVisibilityChecked() and s.layer("soil_units").labelsEnabled()
    form = d.soil_key_form
    labels = [(form.itemAt(k, form.ItemRole.LabelRole) or form.itemAt(k, form.ItemRole.SpanningRole)).widget().text()
              for k in range(form.rowCount())]  # fmt: skip
    # 0.33 (Fen 261206): the groups first (one colour a kind of horizon), each horizon under Detailed
    assert "A horizons (topsoil)" in labels and "Water table" in labels
    # 0.35 (Fen 261207: "not that litany of detailed soild materials"): the groups and the rest, no row a horizon
    assert "Ap fine sandy loam" not in labels and "<b>Detailed</b>" not in labels and "Water table" in labels
    # brought in again: replaced, not doubled
    assert "replacing the 2 read before" in d.import_soils(str(gdb)) and s.layer("soil_units").featureCount() == 2
    unit = next(it.id for it in lst.provider.items() if it.name.startswith("Paxton"))  # (new units: new ids)

    # a test pit in the west half: it starts as the survey's there, and replaces it once typed over
    pit = lst.provider.add_at(-40.0, 10.0)
    assert lst.current_id() == pit and s.layer("test_pits").featureCount() == 1
    lst.provider.set_option(pit, "Horizon1", "Dark loam")
    assert soils.ground(s.project).column_at(-100.0, -50.0).horizons[0].name == "Dark loam"

    # graded: a pad cut into the ground in the east half; the caret says what it cuts, the switches draw it
    from ridge_qgis.ridge_core import pads
    from ridge_qgis.ridge_core.sampling import GradeSampler

    z = float(GradeSampler(s.project, s.sid).sample(np.array([[60.0, 0.0]]))[0])
    pads.add_pad(s.project, shapely.box(45, -15, 75, 15), z - 4.0, sid=s.sid)
    s.refresh()
    d.refresh_ui()
    said = d.soil_said.text().split("\n")
    assert said[0] == "TP-1:"  # (0.31: Info starts with the picked soil, then what the grading cuts)
    assert any(x.startswith("Hinckley loamy sand, A: ") for x in said) and any("C gravelly sand" in x for x in said)
    assert s.layer("soil_crossings") is None and s.layer("soil_exposed") is None  # off until asked for
    d.soil_switches["soil_crossings"].setChecked(True)
    cross = s.layer("soil_crossings")
    assert cross.featureCount() >= 1 and {f["kind"] for f in cross.getFeatures()} == {"horizon"}
    d.soil_switches["soil_colour_cuts"].setChecked(True)
    shown = s.layer("soil_exposed")
    assert {f["horizon"] for f in shown.getFeatures()} >= {"C gravelly sand"}
    assert all(f["colour"].count(",") == 3 for f in shown.getFeatures())
    d.soil_switches["soil_crossings"].setChecked(False)
    assert s.layer("soil_crossings").featureCount() == 0

    # a section through it shows the cake in its drawing
    g = s.sections.add_section((-80.0, 0.0), (100.0, 0.0))
    c = s.sections.section_cut(g)
    assert {"Dark loam", "A", "C gravelly sand"} <= {x["name"] for x in c.strata}

    # the eye hides a unit's outline; the bin removes a pit
    lst.provider.set_shown(unit, False)
    assert s.layer("soil_units").featureCount() == 1
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: True)
    lst.provider.remove(pit)
    assert s.layer("test_pits").featureCount() == 0 and len(lst.provider.items()) == 2
    _pump(0.05)


def test_new_project_offers_the_soil_survey(session):  # noqa: F811
    from ridge_qgis.dialogs import NewProjectDialog

    d = NewProjectDialog(None)
    assert d.soils.filePath() == "" and "optional" in d.soils.toolTip().lower()


def test_the_buttons_themselves_ask_where(session, tmp_path, monkeypatch):  # noqa: F811
    """Fen 261204: "Bring in the soil survey" failed with "False: No such file or directory". A
    button's click hands its handler False, which was taken for the path, so nothing was asked.
    The AR button had the same fault. Clicked as a person clicks them, each asks first."""
    from qgis.PyQt.QtWidgets import QFileDialog, QPushButton
    from ridge_qgis.ridge_core import panel, soils

    s = session
    d = _panel(s)
    gdb = tmp_path / "gSSURGO_XX.gpkg"
    _survey(gdb, s.project)
    asked = []
    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: asked.append("dir") or str(gdb))
    )
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: asked.append("save") or (str(tmp_path / "ar.ifc"), "")))  # fmt: skip
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    buttons[panel.LABELS["soils_import"]].click()
    assert asked == ["dir"] and len(soils.units(s.project)) == 2
    buttons[panel.LABELS["ar_ifc"]].click()
    assert asked == ["dir", "save"] and (tmp_path / "ar.ifc").exists()
    # cancelled: nothing happens, nothing is said to have gone wrong
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: ""))
    buttons[panel.LABELS["soils_import"]].click()
    assert len(soils.units(s.project)) == 2
