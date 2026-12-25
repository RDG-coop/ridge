"""Headless QGIS tests for Ridge for QGIS.

    QT_QPA_PLATFORM=offscreen RIDGE_SITE_DATA=/path/to/site python -m pytest tests

Runs a real QGIS (3.34+) with no window: loads the site's DEM and Shapefiles
as QGIS layers, creates a Ridge project through the plugin's session, edits
layers the way a user would, saves, and checks the IFC with Ridge Core.
"""

import glob
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from sitecoords import E, N  # (the test site, by distance from its corner)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,  # noqa: E402
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtWidgets import QLabel, QPushButton

DATA = os.environ.get("RIDGE_SITE_DATA")
pytestmark = pytest.mark.skipif(not DATA, reason="set RIDGE_SITE_DATA")
PAD = (E(540), N(725), E(610), N(775))


@pytest.fixture
def site_layers(qgis_app):
    qp = QgsProject.instance()
    qp.clear()
    dem = QgsRasterLayer(glob.glob(os.path.join(DATA, "*.tif"))[0], "DEM")
    qp.addMapLayer(dem)
    vecs = {}
    for shp in sorted(glob.glob(os.path.join(DATA, "*.shp"))):
        lyr = QgsVectorLayer(shp, Path(shp).stem, "ogr")
        assert lyr.isValid()
        qp.addMapLayer(lyr)
        vecs[Path(shp).stem] = lyr
    return dem, vecs


@pytest.fixture
def session(site_layers, tmp_path):
    from ridge_qgis.session import NewProjectParams, RidgeSession

    dem, vecs = site_layers
    plants = vecs.pop("Plants")
    ext = [E(668) - 150, N(563) - 150, E(945) + 150, N(862) + 150]
    s = RidgeSession(log=lambda *a: None)
    s.create(
        NewProjectParams(
            name="QGIS test",
            path=str(tmp_path / "site.ifc"),
            dem_path=dem.source(),
            crs=dem.crs(),
            extent=tuple(ext),
            tile_size=100.0,
            survey_date="2023-04-15",
            context_layers=list(vecs.values()),
            plant_layer=plants,
            species_field="Species",
        )
    )
    s.rails.set_rail_preview("precise")  # (the tests were written with these on: 0.70.0 starts them off)
    s.rails.set_grading_limit(True)
    s.alignments.set_station_labels(True)
    yield s
    s.close()


def _feat(layer, guid=None, species=None):
    for f in layer.getFeatures():
        if (guid and f["ridge_guid"] == guid) or (species and f["species"] == species):
            return f
    raise KeyError(guid or species)


def test_create_and_layers(session):
    s = session
    from ridge_qgis.ridge_core.units import INTERNATIONAL_FOOT

    assert s.project.epsg == 6590 and s.project.length_unit == INTERNATIONAL_FOOT  # on a survey-foot CRS (0.11.1)
    roles = set(s.layers)
    assert {"plants", "areas", "linears", "terrain:finished", "terrain:existing"} <= roles
    assert any(r.startswith("context:Buildings") for r in roles)
    assert s.layer("plants").featureCount() == 5
    fin, ex = s.layer("terrain:finished"), s.layer("terrain:existing")
    assert (
        fin.isValid() and fin.type() == fin.type().RasterLayer
        if hasattr(fin.type(), "RasterLayer")
        else fin.isValid()
    )
    root = QgsProject.instance().layerTreeRoot()
    assert root.findLayer(fin.id()).isVisible() and not root.findLayer(ex.id()).isVisible()  # one terrain shown
    # context attributes made it into the QGIS layer
    prop = s.layer("context:Estimated Property Boundary_260924")
    assert prop.featureCount() == 1 and "SITE_ADDR" in prop.fields().names()


def test_edit_plants_and_pad_then_save(session):
    from ridge_qgis.ridge_core import pads, plants, states
    from ridge_qgis.ridge_core.project import RidgeProject
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    lyr = s.layer("plants")
    oak = _feat(lyr, species="Oak")
    mulberry_guid = _feat(lyr, species="Mulberry")["ridge_guid"]
    pt = oak.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(oak.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 20, pt.y() - 5)))
    lyr.deleteFeature(_feat(lyr, species="Mulberry").id())
    new = QgsFeature(lyr.fields())
    new.setGeometry(QgsGeometry.fromPointXY(QgsPointXY((PAD[0] + PAD[2]) / 2, (PAD[1] + PAD[3]) / 2)))
    new["species"] = "Serviceberry"
    lyr.addFeature(new)
    pl = s.layer("areas")
    pl.startEditing()
    pf = QgsFeature(pl.fields())
    pf.setGeometry(
        QgsGeometry.fromWkt(
            f"POLYGON(({PAD[0]} {PAD[1]},{PAD[2]} {PAD[1]},{PAD[2]} {PAD[3]},{PAD[0]} {PAD[3]},{PAD[0]} {PAD[1]}))"
        )
    )
    pf["name"] = "House pad"
    pf["elevation"] = 958.0
    pf["slope"] = 0.0
    pl.addFeature(pf)
    assert s.pending_edits()["plants"] == (1, 1, 1)

    s.save()
    q = RidgeProject.open(s.path)
    oe, on, oh = q.origin
    names = sorted(e.Name.rsplit(" ", 1)[0] for e in plants.plants(q) if states.visible(q, e, states.BASE))
    assert names == ["Dogwood", "Oak", "Pear", "Pine", "Serviceberry"]
    assert q.model.by_guid(oak["ridge_guid"]) is not None
    x, y, z = plants.plant_xyz(q.model.by_guid(oak["ridge_guid"]))
    assert (x + oe, y + on) == pytest.approx((pt.x() + 20, pt.y() - 5))
    sb = next(e for e in plants.plants(q) if e.Name.startswith("Serviceberry"))
    assert plants.plant_xyz(sb)[2] + oh == pytest.approx(958.0)  # sits on the new pad
    assert len(pads.pads(q)) == 1
    assert GradeSampler(q).sample([((PAD[0] + PAD[2]) / 2 - oe, (PAD[1] + PAD[3]) / 2 - on)])[
        0
    ] + oh == pytest.approx(958.0)
    # layers were rebuilt from the saved file
    assert s.layer("plants").featureCount() == 5 and not s.pending_edits()
    assert s.layer("areas").featureCount() == 1


def test_iteration_from_qgis(session):
    from ridge_qgis.ridge_core import plants, states
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    base_oak = _feat(s.layer("plants"), species="Oak")
    p0 = base_oak.geometry().asPoint()
    sid = s.new_state("Iteration A")
    lyr = s.layer("plants")
    f = _feat(lyr, species="Oak")
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(p0.x() - 30, p0.y())))
    s.save()
    q = RidgeProject.open(s.path)
    oe, on, _ = q.origin
    el = q.model.by_guid(base_oak["ridge_guid"])
    assert plants.plant_xyz(el)[0] + oe == pytest.approx(p0.x())  # base unchanged
    assert states.position(q, el, states.state_by_name(q, "Iteration A"))[0] + oe == pytest.approx(p0.x() - 30)
    s.set_state(states.BASE)
    assert _feat(s.layer("plants"), species="Oak").geometry().asPoint().x() == pytest.approx(p0.x())
    flat = s.flatten_to(str(Path(s.path).with_name("flat.ifc")), sid)
    assert Path(flat).exists()


@pytest.mark.skipif(not os.environ.get("RIDGE_IFCMERGE"), reason="needs ifcmerge")
def test_two_sessions_merge(session):
    """QGIS session saves while a second session (e.g. Blender) has saved meanwhile."""
    from ridge_qgis.ridge_core import merge, plants
    from ridge_qgis.ridge_core.project import RidgeProject
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    other = merge.open_project(s.path)  # stands in for Blender
    pine = next(e for e in plants.plants(other) if e.Name.startswith("Pine"))
    x, y, _ = plants.plant_xyz(pine)
    plants.move_plant(other, pine, x + 10, y, GradeSampler(other))
    merge.save(other)
    assert s.changed_on_disk()
    lyr = s.layer("plants")
    f = _feat(lyr, species="Pear")
    pt = f.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x(), pt.y() + 12)))
    assert s.save() == "merged"
    q = RidgeProject.open(s.path)
    oe, on, _ = q.origin
    assert plants.plant_xyz(q.model.by_guid(pine.GlobalId))[0] == pytest.approx(x + 10)  # theirs
    assert plants.plant_xyz(q.model.by_guid(f["ridge_guid"]))[1] + on == pytest.approx(pt.y() + 12)  # ours


def test_dock_builds_headless(session):
    from ridge_qgis.dock import RidgeDock

    d = RidgeDock(iface=None)
    d.session = session
    d.refresh_ui()
    assert d.state_combo.count() == 1 and d.refresh_btn.isEnabled() and d.phase_combo.count() == 2
    d.copy_diagnostics()


def test_terrain_raster_is_lossless(session):
    """Every TIN vertex appears in the raster at its exact elevation."""
    from osgeo import gdal

    from ridge_qgis.ridge_core import states, terrain

    s = session
    src = s.layer("terrain:finished").source()
    ds = gdal.Open(src)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    band = ds.GetRasterBand(1)
    z = np.frombuffer(band.ReadRaster(buf_type=gdal.GDT_Float32), dtype=np.float32).reshape(
        ds.RasterYSize, ds.RasterXSize
    )
    oe, on, oh = s.project.origin
    view = terrain.terrain_view(s.project, states.BASE)
    pts = np.vstack([terrain.read_surface(e).points for e in list(view.values())[:10]])
    c = np.floor((pts[:, 0] + oe - x0) / dx).astype(int)
    r = np.floor((pts[:, 1] + on - y0) / dy).astype(int)
    np.testing.assert_allclose(z[r, c], pts[:, 2] + oh, atol=1e-3)  # float32 at ~1000 ft: ~1e-4 ft


def test_panel_background_task(session, qgis_app):
    """Save through the panel's real QgsTask path, pumping the event loop."""
    import time

    from qgis.PyQt.QtCore import QCoreApplication

    from ridge_qgis.dock import RidgeDock

    d = RidgeDock(iface=None)
    d.session = session
    lyr = session.layer("plants")
    f = _feat(lyr, species="Pine")
    pt = f.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 7, pt.y())))
    d.save()
    t0 = time.time()
    while getattr(d, "_busy_now", False) and time.time() - t0 < 120:
        QCoreApplication.processEvents()
        time.sleep(0.05)
    assert not d._busy_now
    assert not session.pending_edits()
    assert _feat(session.layer("plants"), species="Pine").geometry().asPoint().x() == pytest.approx(pt.x() + 7)


def test_create_through_panel_background_task(site_layers, qgis_app, tmp_path):
    """Create a project via the panel's real QgsTask path; logging happens on the worker thread."""
    import time

    from qgis.PyQt.QtCore import QCoreApplication

    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.session import NewProjectParams

    dem, vecs = site_layers
    plants = vecs.pop("Plants")
    d = RidgeDock(iface=None)
    s = d._session()
    prm = NewProjectParams(
        name="Task test",
        path=str(tmp_path / "t.ifc"),
        dem_path=dem.source(),
        crs=dem.crs(),
        extent=(E(518), N(413), E(1095), N(1012)),
        tile_size=100.0,
        context_layers=list(vecs.values()),
        plant_layer=plants,
        species_field="Species",
    )
    inputs = s.collect_inputs(prm)

    def work(progress):
        path = s.build_file(inputs, progress)  # calls s.log() from the worker thread
        s.load_file(path, progress)
        return path

    d._run("Creating", work, done=lambda _: s.load_layers())
    t0 = time.time()
    while getattr(d, "_busy_now", False) and time.time() - t0 < 200:
        QCoreApplication.processEvents()
        time.sleep(0.05)
    QCoreApplication.processEvents()
    assert not d._busy_now
    assert s.layer("plants").featureCount() == 5
    assert any("terrain:" in line for line in d.logbuf)  # worker log reached the panel safely
    # 0.105.26 (Fen 261222: "you'll be saving the dem used in the Ridge Files folder from now on right?"): a new
    # project's DEM is beside it from its first file on, the project pointed at the copy, the original where it was
    from pathlib import Path

    from ridge_qgis.ridge_core import sources

    kept = sources.find(s.project, sources.dem_source(s.project))
    assert kept is not None and Path(kept).parent.name == "Sources" and tmp_path in Path(kept).parents
    assert Path(kept).name == Path(dem.source()).name and Path(dem.source()).exists()
    assert Path(kept).resolve() != Path(dem.source()).resolve()
    s.close()


def test_styles_survive_state_switch(session):
    from qgis.PyQt.QtGui import QColor

    s = session
    lyr = s.layer("plants")
    lyr.renderer().symbol().setColor(QColor(200, 20, 20))
    fin = s.layer("terrain:finished")
    assert type(fin.resampleFilter().zoomedInResampler()).__name__ == "QgsBilinearRasterResampler"
    sid = s.new_state("Styled")  # rebuilds all layers
    assert s.layer("plants").renderer().symbol().color().name() == "#c81414"
    s.set_state("base")
    assert s.layer("plants").renderer().symbol().color().name() == "#c81414"


def test_refuses_to_build_full_resolution_silently(site_layers, tmp_path, monkeypatch):
    """Without pydelatin, a tolerance > 0 must stop with a clear message, not make a huge file."""
    from ridge_qgis.ridge_core import survey
    from ridge_qgis.session import NewProjectParams, RidgeSession

    monkeypatch.setattr(survey, "_delatin", lambda: None)
    dem, vecs = site_layers
    s = RidgeSession(log=lambda *a: None)
    prm = NewProjectParams(
        name="x",
        path=str(tmp_path / "x.ifc"),
        dem_path=dem.source(),
        crs=dem.crs(),
        extent=(E(518), N(413), E(1095), N(1012)),
        tolerance=0.25,
    )
    with pytest.raises(RuntimeError, match="pydelatin"):
        s.build_file(s.collect_inputs(prm))
    assert not (tmp_path / "x.ifc").exists()


def test_dependency_check_includes_pydelatin():
    from ridge_qgis import deps

    assert any(r.startswith("pydelatin") for r in deps.REQUIREMENTS)


def _panel(session):
    from ridge_qgis.dock import RidgeDock

    d = RidgeDock(iface=None)
    d.inline_tasks = True  # run tasks inline in tests
    d.session = session
    session.on_layers_changed = d._repaint
    d.refresh_ui()
    return d


def test_state_switch_updates_layers_in_place(session):
    """Same layers, same visibility, new contents."""
    s = session
    d = _panel(s)
    root = QgsProject.instance().layerTreeRoot()
    ids_before = dict(s.layers)
    root.findLayer(s.layers["context:Road_261010"]).setItemVisibilityChecked(False)  # user hides one
    sid = s.new_state("Iteration B")
    lyr = s.layer("plants")
    f = _feat(lyr, species="Oak")
    p0 = f.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(p0.x() + 25, p0.y())))
    s.refresh()
    d._state_chosen(d.state_combo.findData("base"))  # via the panel
    assert s.sid == "base"
    assert dict(s.layers) == ids_before  # nothing recreated
    assert not root.findLayer(s.layers["context:Road_261010"]).itemVisibilityChecked()  # user's choice kept
    assert root.findLayer(s.layers["plants"]).itemVisibilityChecked()
    assert _feat(s.layer("plants"), species="Oak").geometry().asPoint().x() == pytest.approx(p0.x())
    d._state_chosen(d.state_combo.findData(sid))
    assert _feat(s.layer("plants"), species="Oak").geometry().asPoint().x() == pytest.approx(p0.x() + 25)
    groups = [g for g in root.findGroups(True) if g.customProperty("ridge/group")]
    assert len(groups) == 1 and groups[0].name().endswith("[Proposed: Iteration B]")


def test_clearing_qgis_project_resets_panel(session, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox

    s = session
    d = _panel(s)
    assert d.save_btn.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    QgsProject.instance().clear()  # File > New / Close
    assert s.project is None
    assert not d.save_btn.isEnabled() and d.project_label.text() == "No Ridge project open"


def test_saving_qgis_project_saves_ifc_and_offers_reconnect(session, tmp_path, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox

    from ridge_qgis.ridge_core import plants
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    d = _panel(s)
    lyr = s.layer("plants")
    f = _feat(lyr, species="Pine")
    p0 = f.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(p0.x() + 9, p0.y())))
    qgz = str(tmp_path / "map.qgz")
    assert QgsProject.instance().write(qgz)  # File > Save (QGIS project)
    q = RidgeProject.open(s.path)
    oe, _, _ = q.origin
    assert plants.plant_xyz(q.model.by_guid(f["ridge_guid"]))[0] + oe == pytest.approx(p0.x() + 9)
    assert d.ifc_status.text().endswith("✓")  # 0.8.7: the mark at the end
    # reopen the QGIS project later: the panel offers to reconnect
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    QgsProject.instance().clear()
    assert QgsProject.instance().read(qgz)
    d.refresh_ui()
    assert d.reconnect_btn.isVisible() or not d.reconnect_btn.isHidden()
    loads = []
    real_load = s.load_file
    monkeypatch.setattr(s, "load_file", lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    d.reconnect()
    _pump(0.3)  # the automatic reconnect queued when the project opened runs now
    assert len(loads) == 1  # 0.7.0 bug: it loaded the IFC a second time after Reconnect was pressed
    assert s.project is not None and s.layer("plants").featureCount() == 5
    assert (
        len([g for g in QgsProject.instance().layerTreeRoot().findGroups(True) if g.customProperty("ridge/group")])
        == 1
    )  # no duplicate group


SCAN = os.environ.get("RIDGE_SCAN")


def _pump(seconds=1.0):
    import time

    from qgis.PyQt.QtCore import QCoreApplication

    t = time.time()
    while time.time() - t < seconds:
        QCoreApplication.processEvents()
        time.sleep(0.02)


def test_blender_objects_show_and_move_in_qgis(session):
    """A boulder added in Blender (simulated with Ridge Core) appears as a footprint and can be moved."""
    import numpy as np

    from ridge_qgis.ridge_core import objects as ro
    from ridge_qgis.ridge_core.project import Chunk, RidgeProject

    s = session
    v = np.array([[-2, -2, 0], [2, -2, 0], [2, 2, 0], [-2, 2, 0], [0, 0, 3]], float)
    t = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4], [0, 2, 1], [0, 3, 2]])
    m = np.eye(4)
    m[:3, 3] = (-150.0, -40.0, 10.0)
    el = ro.add_mesh_element(s.project, Chunk.ENTOURAGE, "Boulder", v, t, m)
    s.load_layers()
    lyr = s.layer("objects:ENTOURAGE:Boulder")
    # 16 sq ft drawn (international feet) is 15.99994 sq ft in the CRS's survey feet (0.11.1)
    assert lyr.featureCount() == 1 and abs(next(lyr.getFeatures()).geometry().area() - 16.0) < 1e-3
    f = next(lyr.getFeatures())
    lyr.startEditing()
    lyr.translateFeature(f.id(), 12.0, -3.0)
    s.save()
    q = RidgeProject.open(s.path)
    mm = ro.placement_matrix(q.model.by_guid(el.GlobalId))
    assert (mm[0, 3], mm[1, 3]) == pytest.approx((-138.0, -43.0))


def test_drop_a_layer_into_the_ridge_group(session, site_layers, monkeypatch):
    from qgis.PyQt.QtWidgets import QInputDialog

    s = session
    d = _panel(s)
    road = QgsVectorLayer(glob.glob(os.path.join(DATA, "Road*.shp"))[0], "Trails (dropped)", "ogr")
    QgsProject.instance().addMapLayer(road, False)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Context (GIS layer with its attributes)", True))
    group = d._ridge_group()
    group.addLayer(road)  # the user drags it into the Ridge group
    _pump(0.5)
    assert "context:Trails (dropped)" in s.layers  # Ridge's own layer now holds it
    # 0.22 (Fen 261203, #13): pulled into Ridge, it leaves the Layers panel (no copy twice); its file stays
    path = glob.glob(os.path.join(DATA, "Road*.shp"))[0]
    assert not [
        x
        for x in QgsProject.instance().mapLayers().values()
        if x.name() == "Trails (dropped)" and x.providerType() == "ogr"
    ]
    assert os.path.exists(path)
    assert s.ifc_dirty


@pytest.mark.skipif(not SCAN, reason="set RIDGE_SCAN")
def test_point_cloud_survey_in_qgis(session, tmp_path):
    from ridge_qgis.ridge_core import pointclouds as pcs
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    scan = os.path.join(os.path.dirname(s.path), "barn.copc.laz")
    shutil.copyfile(SCAN, scan)
    s.add_point_cloud(scan, "2026-10-10", "Barn scan", "Existing conditions")
    s.load_layers()
    roles = [r for r in s.layers if r.startswith("survey:")]
    assert len(roles) == 1
    lyr = s.layer(roles[0])
    assert lyr.isValid() and lyr.pointCount() == 15_509_915 and "(2026-10-10)" in lyr.name()
    s.save()
    q = RidgeProject.open(s.path)
    sv = pcs.surveys(q)
    assert [x["Kind"] for x in sv] == ["DEM", "PointCloud"]  # the terrain DEM is a survey too
    assert sv[1]["Date"] == "2026-10-10" and sv[1]["Phase"] == "Existing conditions"
    # its options: how it's shown, the same as in Blender, kept in the IFC (0.18.6, Fen 261130)
    d = _panel(s)
    prov = d.lists["point_clouds"].provider
    guid = sv[1]["GlobalId"]
    # 0.42 (Fen 261209: "do they have any effect in QGIS? If not maybe they should be in blender only"): no
    # settings here, and a line saying where they are; what Blender set is still kept in the IFC
    v = prov.options(guid)
    assert v.fields == [] and any("is set in Blender" in t for t in v.lines)
    prov.set_option(guid, "ShowAs", "mesh")
    assert pcs.view_params(s.project.model.by_guid(guid))["ShowAs"] == "mesh"


def test_opening_a_qgis_project_reopens_ridge(session, tmp_path, monkeypatch):
    from qgis.PyQt.QtWidgets import QMessageBox

    s = session
    d = _panel(s)
    qgz = str(tmp_path / "auto.qgz")
    assert QgsProject.instance().write(qgz)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    QgsProject.instance().clear()
    assert s.project is None
    assert QgsProject.instance().read(qgz)  # File > Open
    _pump(2.0)
    assert s.project is not None and s.layer("plants").featureCount() == 5


def _grid_ground(s):
    """The project's zones as Grid, as every new project's were until 0.87.0 (now Quality TIN): for the tests of
    what only a Grid does."""
    for mode in ("draft", "exact"):
        for zone in ("project", "property", "background"):
            s.precision.set_terrain_precision(mode, zone, "mesh", "grid")


def _draw_pad(s, elevation=958.0):
    pl = s.layer("areas")
    pl.startEditing()
    pf = QgsFeature(pl.fields())
    pf.setGeometry(
        QgsGeometry.fromWkt(
            f"POLYGON(({PAD[0]} {PAD[1]},{PAD[2]} {PAD[1]},{PAD[2]} {PAD[3]},{PAD[0]} {PAD[3]},{PAD[0]} {PAD[1]}))"
        )
    )
    pf["name"], pf["elevation"], pf["slope"] = "House pad", elevation, 0.0
    pl.addFeature(pf)
    s.save()


def test_layer_tree_order_and_layers_move_freely(session):
    """Terrain + Grading is last (draws underneath), terrain rasters last within it; a Ridge
    layer the user moves elsewhere stays there (it is recognised by its tag, not its group)."""
    s = session
    root = QgsProject.instance().layerTreeRoot()
    group = next(g for g in root.findGroups(True) if g.customProperty("ridge/group"))
    names = [c.name() for c in group.children()]
    assert names[-1] == "Terrain + Grading" and names.index("Context") < names.index("Planting")
    tg = next(c for c in group.children() if c.name() == "Terrain + Grading")
    order = [c.layer().customProperty("ridge/role") for c in tg.children()]
    assert order.index("areas") < order.index("terrain:finished") < order.index("terrain:existing")
    assert order[-1] == "terrain:existing"
    assert s.layer("terrain:finished").name() == "Terrain, Ending"  # RDG request (0.6.7): Ending, not Finished
    assert s.layer("terrain:existing").name() == "Terrain, Starting"
    # move plants to the top level, outside the Ridge group: it stays, and keeps working
    node = root.findLayer(s.layers["plants"])
    clone = node.clone()
    root.insertChildNode(0, clone)
    node.parent().removeChildNode(node)
    s.load_layers()
    assert root.findLayer(s.layers["plants"]).parent() == root
    assert s.layer("plants").featureCount() == 5


def test_existing_and_proposed_buttons_switch_contours_too(session):
    s = session
    d = _panel(s)
    vis = lambda role: QgsProject.instance().layerTreeRoot().findLayer(s.layers[role]).itemVisibilityChecked()
    d._terrain("existing")
    assert vis("terrain:existing") and vis("contours:existing")
    assert not vis("terrain:finished") and not vis("contours:finished")
    d._terrain("finished")
    assert vis("terrain:finished") and vis("contours:finished") and not vis("contours:existing")


def test_terrain_detail_dropdown_and_property_picker(session):
    """Zoned / Survey accuracy is one choice; the status line says which in words."""
    from ridge_qgis.ridge_core import zones

    s = session
    d = _panel(s)
    d.refresh_ui()
    names = [d.property_combo.itemText(i) for i in range(d.property_combo.count())]
    assert "Estimated Property Boundary_260924" in names[:2]  # likeliest boundary layer first
    d.detail_combo.setCurrentIndex(d.detail_combo.findData("survey"))
    d._detail_chosen(0)
    assert zones.get(s.project)["all_fine"] and d.zone_info.text().startswith("Survey accuracy")
    assert d.detail_combo.currentData() == "survey"
    d.property_combo.setCurrentIndex(d.property_combo.findData("Estimated Property Boundary_260924"))
    d.detail_combo.setCurrentIndex(d.detail_combo.findData("zoned"))
    d._detail_chosen(0)
    assert d.zone_info.text().startswith("Zoned") and d.detail_combo.currentData() == "zoned"
    prop = zones.get(s.project)["property"]
    assert abs(prop.centroid.x) < 5000  # local coordinates


def test_right_click_add_and_remove(session, monkeypatch):
    from qgis.PyQt.QtWidgets import QInputDialog, QMessageBox

    s = session
    d = _panel(s)
    for name in ("critical", "warning", "information"):  # any message box is a test failure, not a hang
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: (_ for _ in ()).throw(AssertionError(a[2:])))
    monkeypatch.setattr(d, "_report", lambda e: (_ for _ in ()).throw(e))
    road = QgsVectorLayer(glob.glob(os.path.join(DATA, "Road*.shp"))[0], "Trails", "ogr")
    QgsProject.instance().addMapLayer(road)  # at the top level, not in the Ridge group
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Context (GIS layer with its attributes)", True))
    road_id = road.id()
    d._offer_import(road)  # what "Add to Ridge project" calls
    assert "context:Trails" in s.layers
    # Fen 261203: "the original layer is deleted from the QGIS layers so there isn't duplicates" (its file stays)
    assert QgsProject.instance().mapLayer(road_id) is None
    assert os.path.exists(glob.glob(os.path.join(DATA, "Road*.shp"))[0])
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    d._remove_from_project(s.layer("context:Trails"), "context:Trails")
    assert "context:Trails" not in s.layers


def test_a_new_empty_layer_is_added_once_something_is_drawn_in_it(session, monkeypatch):
    """Fen 261130: "I was adding a new polyline layer into the project, but ... it wasnt showing up".
    Made in the Ridge group it came in at once, empty, and what he drew in it after never did. An empty
    layer is offered once its first edits are saved."""
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY
    from qgis.PyQt.QtWidgets import QInputDialog

    s = session
    d = _panel(s)
    monkeypatch.setattr(d, "_report", lambda e: (_ for _ in ()).throw(e))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Context (GIS layer with its attributes)", True))
    crs = QgsProject.instance().crs().authid()
    lyr = QgsVectorLayer(f"LineString?crs={crs}", "New scratch layer", "memory")
    QgsProject.instance().addMapLayer(lyr)
    d._offer_import(lyr)
    assert "context:New scratch layer" not in s.layers  # (empty: not yet)
    x0, y0 = s.project.to_map_xy(0.0, 0.0)
    lyr.startEditing()
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x0, y0), QgsPointXY(x0 + 30, y0 + 10)]))
    lyr.addFeature(f)
    lyr.commitChanges()  # (editing stops: offered now)
    from qgis.PyQt.QtCore import QCoreApplication

    for _ in range(5):
        QCoreApplication.processEvents()
    assert "context:New scratch layer" in s.layers
    assert s.layer("context:New scratch layer").featureCount() == 1


def test_plus_on_point_clouds_opens_a_file_when_none_is_open(session, monkeypatch):
    """Fen 261130: "When I click the + button in lidar clouds nothing happens" (none was open)."""
    s = session
    d = _panel(s)
    opened = []
    monkeypatch.setattr(d, "add_point_cloud", lambda *a, **k: opened.append(1))
    d.lists["point_clouds"].provider.add(d)
    assert opened


def test_object_layers_by_type(session):
    import numpy as np

    from ridge_qgis.ridge_core import objects as ro
    from ridge_qgis.ridge_core.project import Chunk

    s = session
    v = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0], [0, 0, 1]], float)
    t = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4], [0, 2, 1], [0, 3, 2]])
    for i, name in enumerate(["Bench", "Bench.001", "Boulder"]):
        m = np.eye(4)
        m[:3, 3] = (-150.0 + 10 * i, -40.0, 0.0)
        ro.add_mesh_element(s.project, Chunk.ENTOURAGE, name, v, t, m)
    s.load_layers()
    assert s.layer("objects:ENTOURAGE:Bench").featureCount() == 2
    assert s.layer("objects:ENTOURAGE:Boulder").featureCount() == 1
    root = QgsProject.instance().layerTreeRoot()
    assert root.findLayer(s.layers["objects:ENTOURAGE:Bench"]).parent().name() == "Entourage + Objects"


def test_contours_existing_and_proposed(session):
    s = session
    ex = s.layer("contours:existing")
    assert ex is not None and ex.featureCount() > 20  # plenty of 1 ft lines (38 on the made-up site)
    elevs = [f["ELEV"] for f in ex.getFeatures()]
    assert all(abs(e - round(e)) < 1e-6 for e in elevs)  # 1 ft interval
    # 0.31 (Fen 261205): Major and Minor, as Terrain's two rows (until 0.31 RDG's 1', 2', 5', 10', 50' rules)
    rules = {r.label(): (r.filterExpression(), r.active()) for r in ex.renderer().rootRule().children()}
    assert (
        set(rules) == {"Major contours", "Minor contours"}
        and rules["Major contours"][1]
        and rules["Minor contours"][1]
    )
    assert "/ 5.0" in rules["Major contours"][0] and rules["Minor contours"][0].startswith("NOT")
    root = QgsProject.instance().layerTreeRoot()
    assert root.findLayer(s.layers["contours:finished"]).parent().name() == "Terrain + Grading"
    _draw_pad(s, 958.0)
    pro = s.layer("contours:finished")
    assert any(abs(f["ELEV"] - 958.0) < 1e-6 for f in pro.getFeatures())  # the pad edge shows at 958
    assert pro.source() != ex.source()


def test_cut_fill_raster_and_volumes(session):
    from osgeo import gdal

    s = session
    assert "terrain:cutfill" not in s.layers  # nothing graded yet
    _draw_pad(s, 958.0)
    lyr = s.layer("terrain:cutfill")
    assert lyr is not None and lyr.isValid()
    ds = gdal.Open(lyr.source())
    a = np.frombuffer(ds.GetRasterBand(1).ReadRaster(buf_type=gdal.GDT_Float32), np.float32)
    a = a[a != -9999.0]
    assert (a < 0).any() and (a > 0).any()  # both cut and fill
    # RDG report (0.6.2): a pale wash over whole graded tiles. Rounding differences (coordinates are
    # stored to 0.001) are not cut or fill: only real changes are drawn
    assert (np.abs(a) >= 0.01).all()
    rows = s.earthworks()
    assert len(rows) == 1 and rows[0]["name"] == "House pad" and rows[0]["cut"] > 0 and rows[0]["fill"] > 0
    d = _panel(s)
    assert "House pad" in d.earthworks_label.text()
    # RDG requests (0.6.6/0.6.7): no white background (changes below the threshold, 1 inch by
    # default, are left out so the terrain shows through), a solid outline, an "against" choice
    from qgis.core import QgsRasterLayer

    from ridge_qgis.styles import StyleBook, style_cut_fill

    thr = s.cutfill_threshold_value()
    assert thr == pytest.approx(1 / 12, rel=1e-4)
    assert (np.abs(a) >= thr).all()
    assert StyleBook.is_current(lyr, style_cut_fill)
    items = lyr.renderer().shader().rasterShaderFunction().colorRampItemList()
    assert all(i.color.alpha() == 255 for i in items)  # never fading to white or clear
    outline = s.layer("terrain:cutfill_outline")
    assert outline is not None and outline.featureCount() > 0
    assert {f["sign"] for f in outline.getFeatures()} <= {-1, 1}
    # RDG request (0.8.5): each phase's starting and ending terrain; the volumes on hover, no text below
    assert [d.against_combo.itemData(k) for k in range(d.against_combo.count())][:2] == ["start:existing", "existing"]
    assert d.against_combo.currentText() == "Existing, Ending Terrain" and "cut" in d.against_combo.toolTip()
    d.against_combo.setCurrentIndex(d.against_combo.findData("start:existing"))
    d._against_chosen(0)
    assert s.compare_to == "start:existing" and isinstance(s.layer("terrain:cutfill"), QgsRasterLayer)
    assert d._layer_visible("terrain:cutfill") and "Existing, Starting Terrain" in d.against_combo.toolTip()
    # the smallest change shown: 1 inch, in inches by default
    assert d.threshold_units.currentText() == "inches" and d.threshold_spin.value() == pytest.approx(1.0)
    # a larger threshold: fewer cells coloured
    n0 = (np.abs(a) > 0).sum()
    d.threshold_units.setCurrentIndex(d.threshold_units.findData("ft"))
    d._show_threshold()
    assert d.threshold_spin.value() == pytest.approx(1 / 12, abs=0.01)  # the same 1 inch, in feet
    d.threshold_spin.setValue(1.0)  # 1 ft
    ds2 = gdal.Open(s.layer("terrain:cutfill").source())
    a2 = np.frombuffer(ds2.GetRasterBand(1).ReadRaster(buf_type=gdal.GDT_Float32), np.float32)
    assert (a2[a2 != -9999.0] != 0).sum() < n0 and (np.abs(a2[a2 != -9999.0]) >= 1.0).all()


def test_an_old_ridge_style_is_replaced_once(session):
    """RDG report (0.6.6): the cut/fill layer kept its old white style after an update."""
    from ridge_qgis.styles import STYLE_TAG, StyleBook, style_cut_fill

    s = session
    _draw_pad(s, 958.0)
    lyr = s.layer("terrain:cutfill")
    lyr.setCustomProperty(STYLE_TAG, "style_cut_fill:1")  # styled by an older Ridge
    lyr.setOpacity(0.33)
    s.load_layers()
    assert StyleBook.is_current(lyr, style_cut_fill) and lyr.opacity() == pytest.approx(0.8)
    lyr.setOpacity(0.5)  # the user's own change: kept from now on
    s.load_layers()
    assert lyr.opacity() == pytest.approx(0.5)


def test_context_list_shows_context_layers(session):
    """RDG report (0.6.6): the Context list was empty in both apps."""
    from ridge_qgis.ridge_core import panel
    from ridge_qgis.ridge_core.intake import context

    s = session
    names = context.layers(s.project)
    assert names and [i.name for i in panel.context_items(s.project)] == names
    d = _panel(s)
    lst = d.lists["context"]
    assert lst.tree.topLevelItemCount() == len(names)
    # the eye shows or hides the layer
    row = lst.tree.topLevelItem(0)
    lst._clicked(row, 2)
    assert not d._layer_visible(f"context:{names[0]}")
    lst._clicked(lst.tree.topLevelItem(0), 2)
    assert d._layer_visible(f"context:{names[0]}")


def test_tin_group_rename_eye_and_automatic_boundary(session):
    """RDG requests (0.6.7): each TIN's layers in a group named after it; rename in the list; an
    eye (shown) next to the check (runs); red breaks; the boundary used is kept as a polygon."""
    from qgis.core import QgsLayerTreeGroup
    from qgis.PyQt.QtCore import Qt

    from ridge_qgis.ridge_core import operations, tin
    from ridge_qgis.ridge_core.naming import Names
    from ridge_qgis.tin_layers import GROUP_MARK

    s = session
    s.set_phase("existing")
    guid = s.add_tin("Survey")
    lyr = _line_layer(
        "Survey",
        [
            [(CX - 40, CY - 30, 940.0), (CX + 40, CY - 30, 940.0)],
            [(CX - 40, CY + 30, 944.0), (CX + 40, CY + 30, 944.0)],
        ],
    )
    s.add_tin_inputs(guid, [(lyr, None)])
    s.refresh()
    s.load_layers()
    root = QgsProject.instance().layerTreeRoot()
    g = next(g for g in root.findGroups(True) if g.customProperty(GROUP_MARK) == guid)
    assert isinstance(g, QgsLayerTreeGroup) and g.name() == "TIN T1: Survey"  # its id (RDG request 0.8.6)
    assert {n.name() for n in g.findLayers()} >= {Names.tin_part(p) for p in ("break", "spot", "boundary")}
    breaks = s.layer(f"tin:{guid}:break")
    assert breaks.renderer().symbol().color().name() == "#ff0000"
    # the automatic boundary is on record and shown
    op = s.project.model.by_guid(guid)
    auto = [e for e in tin.input_elements(s.project, op, s.sid) if tin.role(e) == "boundary"]
    assert len(auto) == 1 and tin.is_automatic(auto[0])
    bl = s.layer(f"tin:{guid}:boundary")
    assert bl.featureCount() == 1 and next(bl.getFeatures())["source"] == "automatic"
    s.refresh()  # rebuilding doesn't change it, and it isn't an input
    assert len([e for e in tin.input_elements(s.project, op, s.sid) if tin.role(e) == "boundary"]) == 1
    # editing it makes it a drawn boundary
    tin.set_boundary(s.project, auto[0], tin.boundary_polygon(auto[0]).buffer(-2))
    assert not tin.is_automatic(auto[0])
    # rename and the eye in the list
    d = _panel(s)
    lst = d.lists["operations"]
    row = lst.tree.topLevelItem(0)
    assert row.text(1) == "Survey" and row.text(4) == "T1" and row.flags() & Qt.ItemFlag.ItemIsEditable
    row.setText(1, "Survey 2024")
    _pump(0.2)
    assert op.Name == "Survey 2024" and g.name() == "TIN T1: Survey 2024"
    assert lst.tree.topLevelItem(0).text(1) == "Survey 2024"
    lst._clicked(lst.tree.topLevelItem(0), 2)
    assert not g.itemVisibilityChecked() and operations.enabled(s.project, op, s.sid)  # hidden, still runs


def test_later_phases_refresh_from_the_update_menu(session):
    """RDG report (0.6.6): "out of date" stayed after Update all (it was about a later phase)."""
    from ridge_qgis.ridge_core import pads as rpads
    from ridge_qgis.ridge_core import panel

    s = session
    _draw_pad(s, 958.0)  # Proposed
    s.set_phase("existing")
    guid = s.add_tin("Survey")
    lyr = _line_layer("Survey", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 941.0), (CX, CY + 30, 942.0)]])
    s.add_tin_inputs(guid, [(lyr, None)])
    s.refresh()
    assert "proposed" in rpads.stale(s.project)
    text = panel.stale_text(s.project, "existing")
    assert "up to date" in text and "Proposed" in text and "Refresh this and all later phases" in text
    s.recompute(upstream="later")
    assert rpads.stale(s.project) == [] and panel.stale_text(s.project, "existing") == ""


def test_dem_survey_date(session):
    from ridge_qgis.ridge_core import pointclouds as pcs

    assert pcs.surveys(session.project)[0]["Date"] == "2023-04-15"


_KEEP = []


def test_ridge_mark_follows_layers_moved_out_of_the_group(session):
    """RDG report (0.6.1): moving a Ridge layer outside the Ridge group lost its Ridge icon."""
    from qgis.core import QgsLayerTreeModel
    from qgis.gui import QgsLayerTreeView

    from ridge_qgis.dock import RidgeDock

    root = QgsProject.instance().layerTreeRoot()
    view = QgsLayerTreeView()
    model = QgsLayerTreeModel(root)
    view.setModel(model)

    class Iface:
        def layerTreeView(self):
            return view

        def mapCanvas(self):
            return None

        def messageBar(self):
            return None

        def mainWindow(self):
            return None

    d = RidgeDock(iface=Iface())
    d.inline_tasks = True
    d.session = session
    d._add_indicators()
    lid = session.layers["plants"]
    assert view.indicators(root.findLayer(lid))
    node = root.findLayer(lid)
    root.insertChildNode(0, node.clone())  # what dragging it out of the group does
    node.parent().removeChildNode(node)
    _pump(0.3)
    assert root.findLayer(lid).parent() == root
    assert view.indicators(root.findLayer(lid))
    d.iface = None  # the test's view goes away; the dock must not reach for it
    _KEEP.append((view, model))  # Qt objects outlive the test (deleting them mid-run crashes)


def test_new_project_dialog_has_zones_by_default(site_layers):
    """RDG request (0.6.1): the property boundary and an optional project area in the New project
    dialog, zones on by default, tolerances and buffer under Advanced."""
    from ridge_qgis.dialogs import NewProjectDialog

    dem, vecs = site_layers
    d = NewProjectDialog(None)
    d.dem.setLayer(dem)
    d.extent.setCurrentIndex(2)  # whole DEM
    assert d.zoned.isChecked() and d.advanced.isCollapsed()
    assert d.property_layer.currentLayer().name() == "Estimated Property Boundary_260924"
    assert d.area_layer.currentLayer() is None
    d.buffer.setValue(25)
    d._estimate()
    assert "zoned" in d.estimate.text()
    prm = d.params()
    assert prm.zoned and prm.property_layer.name().startswith("Estimated Property")
    assert prm.property_buffer == 25  # (0.90.0: the zones' tolerances below are Fen's)
    assert prm.zone_tolerances == {"property": 0.5, "background": 1.0}


def _params(site_layers, tmp_path, **kw):
    from ridge_qgis.session import NewProjectParams

    dem, vecs = site_layers
    base = dict(
        name="Zoned",
        path=str(tmp_path / "zoned.ifc"),
        dem_path=dem.source(),
        crs=dem.crs(),
        extent=(E(300), N(300), E(1400), N(1300)),
        tile_size=100.0,
        context_layers=[vecs["Buildings_261010"]],
    )
    return NewProjectParams(**{**base, **kw})


def test_create_with_property_project_area_and_buffer(site_layers, tmp_path):
    from ridge_qgis.ridge_core import zones
    from ridge_qgis.session import RidgeSession

    dem, vecs = site_layers
    area = QgsVectorLayer("Polygon?crs=EPSG:6590", "Work area", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(E(518), N(660), E(750), N(860))))
    area.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(area)
    s = RidgeSession(log=lambda *a: None)
    s.create(
        _params(
            site_layers,
            tmp_path,
            property_layer=vecs["Estimated Property Boundary_260924"],
            area_layer=area,
            property_buffer=25.0,
            zone_tolerances={"property": 1.5, "background": 4.0},
        )
    )
    zs = zones.get(s.project)
    assert zs["buffer"] == 25.0 and zs["tolerances"] == {"project": 0.25, "property": 1.5, "background": 4.0}
    oe, on, _ = s.project.origin
    assert zs["project_area"].bounds[0] == pytest.approx(E(518) - oe, abs=0.01)
    assert s.precision.zone_summary().startswith("Zoned: project area")
    from ridge_qgis.ridge_core.intake import context

    assert {"Estimated Property Boundary_260924", "Work area"} <= set(context.layers(s.project))
    s.close()


def test_zoned_create_without_an_outline_is_a_clear_error(site_layers, tmp_path):
    from ridge_qgis.ridge_core import zones
    from ridge_qgis.session import RidgeSession

    s = RidgeSession(log=lambda *a: None)
    with pytest.raises(zones.NoPropertyOutline, match="property boundary"):
        s.create(_params(site_layers, tmp_path))
    s.create(_params(site_layers, tmp_path, zoned=False))  # survey accuracy everywhere, on purpose
    assert zones.get(s.project)["all_fine"]
    s.close()


def test_panel_project_area_and_advanced_settings(session):
    from ridge_qgis.ridge_core import panel, zones
    from ridge_qgis.ridge_core import terrain_display as td

    s = session
    lyr = QgsVectorLayer("Polygon?crs=EPSG:6590", "Garden area", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(E(700), N(650), E(800), N(750))))
    lyr.dataProvider().addFeatures([f])
    s.import_layer_as_context(lyr)
    d = _panel(s)
    d.refresh_ui()
    # 0.82.0 (Fen 261216: no "Apply and rebuild terrain"): each pick and setting kept at once, a note under each zone
    # whose ground waits for it, and Refresh rebuilds the ground with it
    d._zone_pick("property", "Estimated Property Boundary_260924")
    d._zone_pick("area", "Garden area")
    oe, on, _ = s.project.origin
    assert zones.get(s.project)["project_area"].bounds[0] == pytest.approx(E(700) - oe, abs=0.01)
    assert (
        "project" in s.precision.terrain_rebuild_due() and d.prec_due["project"].text() == panel.LABELS["rebuild_due"]
    )
    s.core_refresh()
    d.refresh_ui()
    assert s.precision.terrain_rebuild_due() == [] and not d.prec_due["project"].isVisible()
    assert d.zone_info.text().startswith("Zoned: project area")
    d.zone_spins["property"].setValue(2.0)
    d.zone_spins["buffer"].setValue(30.0)
    zs = zones.get(s.project)
    assert zs["tolerances"]["property"] == 2.0 and zs["buffer"] == 30.0  # (kept at once)
    assert s.precision.terrain_rebuild_due() == ["property"]
    s.core_refresh()
    d.refresh_ui()
    assert d.zone_spins["property"].value() == 2.0  # the panel shows what is stored
    assert td.built(s.project)["property"]["tolerance"] == 2.0
    d._zone_pick("area", "__none__")
    assert zones.get(s.project)["project_area"] is None


def _line_layer(name, lines, z_field=None):
    """A memory layer of 3D lines [(x, y, z) ...] in map coordinates (or 2D with a z field)."""
    from qgis.core import QgsField

    kind = "LineString" if z_field else "LineStringZ"
    lyr = QgsVectorLayer(f"{kind}?crs=EPSG:6590", name, "memory")
    if z_field:
        from ridge_qgis.compat import make_field

        lyr.dataProvider().addAttributes([make_field(z_field, "float")])
        lyr.updateFields()
    feats = []
    for line in lines:
        f = QgsFeature(lyr.fields())
        if z_field:
            f.setGeometry(QgsGeometry.fromWkt("LineString (" + ", ".join(f"{x} {y}" for x, y, _ in line) + ")"))
            f.setAttributes([line[0][2]])
        else:
            f.setGeometry(QgsGeometry.fromWkt("LineStringZ (" + ", ".join(f"{x} {y} {z}" for x, y, z in line) + ")"))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    del QgsField
    return lyr


CX, CY = E(800), N(700)  # inside the test project's tiles


def test_phases_in_the_panel(session):
    """RDG request (0.6.3): Phase above State; each phase has its own states; Existing and Proposed to start."""
    s = session
    d = _panel(s)
    assert [d.phase_combo.itemText(i) for i in range(d.phase_combo.count())] == ["Existing", "Proposed"]
    assert d.phase_combo.currentData() == "proposed"
    d.phase_combo.setCurrentIndex(0)
    d._phase_chosen(0)
    assert s.phase_id() == "existing" and s.state_name() == "Base"
    assert [d.state_combo.itemText(i) for i in range(d.state_combo.count())] == ["Base"]
    group = next(g for g in QgsProject.instance().layerTreeRoot().findGroups(True) if g.customProperty("ridge/group"))
    assert group.name().endswith("[Existing: Base]")
    assert d.start_combo.currentData() == "survey"
    # the panel scrolls inside itself (RDG report: opening sections pushed QGIS off the screen)
    from qgis.PyQt.QtWidgets import QScrollArea

    assert isinstance(d.widget(), QScrollArea)
    # Ridge's layers are rebuilt from the IFC: QGIS mustn't warn that closing loses them
    assert all(
        QgsProject.instance().mapLayer(lid).customProperty("skipMemoryLayersCheck") == 1
        for role, lid in s.layers.items()
        if QgsProject.instance().mapLayer(lid).providerType() == "memory"
    )
    # RDG request (0.8.5): the file name, no folder (0.104.2: then its coordinate system and unit)
    assert d.project_label.text().startswith("<b>site.ifc</b>  EPSG:")


def test_tin_from_a_layer_in_the_existing_phase(session):
    from ridge_qgis.ridge_core import operations, phases, states
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    s.set_phase("existing")
    oh = s.project.origin[2]
    lines = [[(CX + dx, CY - 40, 941.0), (CX + dx, CY + 40, 941.0)] for dx in (-40, -15, 15, 40)]
    lyr = _line_layer("Survey lines", lines)
    guid = s.add_tin("Survey")
    counts = s.add_tin_inputs(guid, [(lyr, None)])
    assert counts["break"] == 4
    rep = s.refresh()
    info = operations.info(s.project, s.project.model.by_guid(guid))
    assert not info.get("error"), (info, rep)
    oe, on, _ = s.project.origin
    z = GradeSampler(s.project, s.sid).sample([(CX - oe + 0.3, CY - on + 0.3)])[0] + oh
    assert z == pytest.approx(941.0, abs=0.01)
    assert f"tin:{guid}:break" in s.layers and s.layer(f"tin:{guid}:break").featureCount() == 4
    # the panel's list shows it, with its time
    d = _panel(s)
    lst = d.lists["operations"]
    assert lst.tree.topLevelItemCount() == 1 and lst.tree.topLevelItem(0).text(1) == "Survey"
    assert lst.tree.topLevelItem(0).text(0).endswith(("ms", " s"))
    # Proposed starts from it and is now out of date
    assert "proposed" in [x for x in __import__("ridge_qgis.ridge_core.pads", fromlist=["x"]).stale(s.project)]
    s.set_phase("proposed")
    s.refresh()
    zp = GradeSampler(s.project, s.sid).sample([(CX - oe + 0.3, CY - on + 0.3)])[0] + oh
    assert zp == pytest.approx(941.0, abs=0.01)
    assert phases.phase_of_state(s.project, states.BASE) == "proposed"
    # switching it off in the operations list
    s.set_phase("existing")
    d = _panel(s)
    row = d.lists["operations"].tree.topLevelItem(0)
    from qgis.PyQt.QtCore import Qt

    row.setCheckState(3, Qt.CheckState.Unchecked)  # the check (runs); column 2 is the eye
    assert not operations.enabled(s.project, s.project.model.by_guid(guid), s.sid)


def test_tin_breaks_edit_in_their_layer_and_elevation_fields(session):
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    lyr = _line_layer("Contours 2D", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 940.0)]], z_field="ELEV")
    guid = s.add_tin("Contours")
    s.add_tin_inputs(guid, [(lyr, "ELEV")])
    s.load_layers()
    op = s.project.model.by_guid(guid)
    el = tin.input_elements(s.project, op)[0]
    assert tin.break_points(el)[:, 2] == pytest.approx(940.0 - s.project.origin[2])
    # type a new elevation for the break in its layer
    blyr = s.layer(f"tin:{guid}:break")
    blyr.startEditing()
    f = next(blyr.getFeatures())
    blyr.changeAttributeValue(f.id(), blyr.fields().indexOf("elevation"), 942.5)
    s.apply_edits()
    assert tin.break_points(el)[:, 2] == pytest.approx(942.5 - s.project.origin[2])


def test_site_b_one_point_lines_become_spots_and_the_breaks_layer_loads(session):
    """Fen 261203 (Site B): point features in "First Grading" and "Garage Grading" came in as
    one-point breaks; the Breaks layer then failed with "GEOSException: point array must contain 0
    or >1 elements", and the half-loaded layer read as 268 deletions at the next Refresh."""
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    one = [(CX + 5, CY + 5, 941.0)]
    lyr = _line_layer("First Grading", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 940.0)], one * 2])
    guid = s.add_tin("First Grading")
    counts = s.add_tin_inputs(guid, [(lyr, None)])
    assert (counts["break"], counts["spot"]) == (1, 1)
    op = s.project.model.by_guid(guid)
    # a point pasted into the Breaks layer: a spot too, never a one-point line
    s.load_layers()
    blyr = s.layer(f"tin:{guid}:break")
    blyr.startEditing()
    f = QgsFeature(blyr.fields())
    f.setGeometry(QgsGeometry.fromWkt(f"LineStringZ ({CX + 9} {CY + 9} 942)"))
    blyr.addFeature(f)
    s.apply_edits()
    roles = sorted(tin.role(e) for e in tin.input_elements(s.project, op) if not tin.is_automatic(e))
    assert roles == ["break", "spot", "spot"]
    s.load_layers()
    assert s.layer(f"tin:{guid}:break").featureCount() == 1
    assert s.layer(f"tin:{guid}:spot").featureCount() == 2


def test_a_tin_layer_that_fails_to_load_is_not_read_as_deletions(session, monkeypatch):
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    lines = [[(CX + dx, CY - 40, 941.0), (CX + dx, CY + 40, 941.0)] for dx in (-40, 0, 40)]
    guid = s.add_tin("Survey")
    s.add_tin_inputs(guid, [(_line_layer("Survey lines", lines), None)])
    s.load_layers()
    real = tin.line_elevation
    calls = {"n": 0}

    def fails_on_the_second(pts):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated failure while loading")
        return real(pts)

    monkeypatch.setattr(tin, "line_elevation", fails_on_the_second)
    with pytest.raises(RuntimeError):
        s.load_layers()
    monkeypatch.setattr(tin, "line_elevation", real)
    s.apply_edits()  # nothing was edited: nothing deleted
    op = s.project.model.by_guid(guid)
    assert sum(tin.role(e) == "break" for e in tin.input_elements(s.project, op)) == 3


def test_breaks_elevation_column_shows_the_height_or_varies(session):
    """Fen 261203: "I like that idea of the elevation column showing the actual elevations"."""
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    lines = [[(CX - 30, CY, 940.0), (CX + 30, CY, 940.0)], [(CX - 30, CY + 20, 940.0), (CX + 30, CY + 20, 944.0)]]
    guid = s.add_tin("Grading")
    s.add_tin_inputs(guid, [(_line_layer("Grading", lines), None)])
    s.load_layers()
    blyr = s.layer(f"tin:{guid}:break")
    shown = sorted(str(f["elevation"]) for f in blyr.getFeatures())
    assert shown == ["940", "varies"]
    # "varies" left alone while the line is moved: its heights stay its own
    op = s.project.model.by_guid(guid)
    sloped = next(f for f in blyr.getFeatures() if f["elevation"] == "varies")
    el = s.project.model.by_guid(sloped["ridge_guid"])
    blyr.startEditing()
    blyr.changeAttributeValue(sloped.id(), blyr.fields().indexOf("name"), "Renamed")
    s.apply_edits()
    z = tin.break_points(el)[:, 2] + s.project.origin[2]
    assert z.min() == pytest.approx(940.0) and z.max() == pytest.approx(944.0)
    # a number typed over "varies" sets the whole line
    s.load_layers()
    blyr = s.layer(f"tin:{guid}:break")
    f = next(f for f in blyr.getFeatures() if f["elevation"] == "varies")
    blyr.startEditing()
    blyr.changeAttributeValue(f.id(), blyr.fields().indexOf("elevation"), "943")
    s.apply_edits()
    els = [e for e in tin.input_elements(s.project, op) if tin.role(e) == "break"]
    assert any(np.allclose(tin.break_points(e)[:, 2] + s.project.origin[2], 943.0) for e in els)


def test_a_failed_operation_shows_an_error_box_after_refresh(session, monkeypatch):
    """Fen 261203: "It appears that the terrain operations are failing ... but Im not seeing an error.
    ... it should throw an error in the same manner as the refresh errors"."""
    from qgis.PyQt.QtWidgets import QMessageBox

    s = session
    s.set_phase("existing")
    guid = s.add_tin("First Grading")  # nothing in it
    d = _panel(s)
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()) or QMessageBox.StandardButton.Ok)
    d.refresh_project()
    assert shown and "1 terrain operation failed" in shown[0] and "First Grading" in shown[0]
    assert s.project.model.by_guid(guid) is not None


def test_new_contours_switched_off_leave_no_copy_on_the_map(session):
    """Fen 261203: "sometimes when I turn off an option like 'new contours' they dont actually stop
    displaying in the view" (a copy of the layer, kept from before, stayed)."""
    from ridge_qgis.layers import ROLE

    s = session
    s.contours.set_new_contours(on=True)
    lyr = s.load_new_contours()
    copy = lyr.clone()  # as a project saved and opened again can leave one
    copy.setCustomProperty(ROLE, "terrain:new_contours")
    QgsProject.instance().addMapLayer(copy)
    s.contours.set_new_contours(on=False)
    s.load_new_contours()
    assert s.layers_of_role("terrain:new_contours") == []


def test_ridge_sections_menu_in_qgis(session):
    """Fen 261203: the menu of sections by the mouse, in QGIS too (Ctrl+Alt+R, Control+Option+R on a Mac)."""
    d = _panel(session)
    menu = d.sections_menu(at=False)
    titles = [a.text() for a in menu.actions()]
    assert titles[0] == "&1  General" and any("Planting" in t for t in titles)
    assert any("Working Together" in t for t in titles)  # (0.40: a caret of its own, in the General tab)
    d.open_section("terrain")
    d.open_section("planting")
    # (0.58.0: opening a section closes only those of its own tab: Terrain, in Geo, is left as it was)
    assert not d.sections["planting"].isCollapsed() and not d.sections["terrain"].isCollapsed()
    assert all(d.sections[k].isCollapsed() for k in ("planting_areas", "clearing") if k in d.sections)
    assert d.tab() == "bio"  # (0.40: its tab picked with it)


def test_the_ridge_caret_and_the_tabs_in_qgis(session):
    """0.40 (Fen 261209): four tabs (General, Geo, Bio, Anthro), each showing only its sections; above them one
    "Ridge" caret: the icons and status, Phase and State side by side, the Year and Section Views' switch. It is
    not part of the accordion: opening a section leaves it open."""
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    assert [d.tabs.tabText(i) for i in range(d.tabs.count())] == ["General", "Views", "Geo", "Bio", "Anthro", "Lib"]
    assert d.top_box.title() == panel.top_title() and "ridge_top" == d.top_box.objectName()
    for w in (d.toolbar_widget, d.phase_combo, d.state_combo, d.top_year, d.top_section, d.top_work_area):
        assert d.top_box.isAncestorOf(w)
    assert not d.sections["general"].isAncestorOf(d.phase_combo)
    assert d.sections["general"].isAncestorOf(d.new_phase_btn)  # (its buttons stay in General)
    # the order Fen gave, and each tab's sections only
    assert [x.key for x in panel.tab_sections("general", "qgis")] == [
        "general",
        "team",
        "firm",
        "interface",
        "exports",
        "imports",
        "advanced",
    ]  # fmt: skip  (0.104.2: Point Clouds in Geo; 0.105.15, Fen 261222: "advanced should be at the bottom (always)")
    # (0.91.0, Fen 261217: Sections, Plans, Work Area, Labels and Context in the Views tab; 0.58.0: Work Area just
    # under Section View; 0.71.0: Plans)
    # (0.105.15, Fen 261222: "in the views tab, context should go at the top")
    # (0.105.18, Fen 261222: "place point clouds under Views at the top of the list")
    assert [x.key for x in panel.tab_sections("views", "qgis")] == ["point_clouds", "context", "sections", "plans",
                                                                     "work_area", "labels", "dimensions",
                                                                     "leaders"]  # fmt: skip
    # (0.58.0, Fen 261213: "timeline ... would be under the bio tab and be the top carrot above Planting")
    assert [x.key for x in panel.tab_sections("bio", "qgis")][:3] == ["timeline", "seasons", "planting"]
    assert [x.key for x in panel.tab_sections("geo", "qgis")] == [
        "terrain",
        "operations",
        "grading",
        "soils",
        "water",  # (0.95.0)
        "wind",  # (0.103.0)
    ]
    assert [x.key for x in panel.tab_sections("lib", "qgis")] == [
        "xsections",
        "assemblies",
        "materials",
        "plant_species",
        "textures",
        "vehicles",
    ]  # fmt: skip  (0.105.29)
    assert [x.key for x in panel.tab_sections("bio", "qgis")] == [
        "timeline",
        "seasons",  # (0.95.0)
        "planting",
        "planting_areas",
        "clearing",
        "habitat",
    ]
    assert [x.key for x in panel.tab_sections("anthro", "qgis")] == ["hardscape", "structures", "objects"]
    for tab, _label in panel.TABS:
        d.show_tab(tab)
        QApplication.processEvents()
        shown = [k for k, box in d.sections.items() if not panel.section(k).parent and box.isVisible()]
        assert shown == [x.key for x in panel.tab_sections(tab, "qgis")], tab
    # Soils: a section of its own, with the soil carbon study inside it
    assert d.sections["soils"].isAncestorOf(d.lists["soils"]) and d.sections["soils"].isAncestorOf(d.soil_carbon_on)
    assert not d.sections["terrain"].isAncestorOf(d.lists["soils"])
    # the Ridge caret stays open when a section opens; its Year and Section are the Timeline's and Section Views'
    d.open_section("operations")
    assert d.tab() == "geo" and not d.top_box.isCollapsed()
    d.top_year.setValue(12.0)
    assert s.timeline.timeline_view()["years"] == 12.0 and d.tl_years.value() == 12.0
    d.top_section.setChecked(True)
    assert s.sections.sections_on is True and d.sections["sections"].isChecked()
    d.sections["sections"].setChecked(False)
    assert s.sections.sections_on is False and not d.top_section.isChecked()
    # 0.56.3 (Fen 261213: "add one to toggle work area just to the right of the section one"): the Work Area's
    # switch beside it, the two following each other
    from ridge_qgis import work_area

    row = d.top_section.parentWidget().layout() if d.top_section.parentWidget() else None
    assert d.top_work_area.text() == "Work Area" and d.top_work_area.toolTip() == panel.TIPS["work_area_on"]
    assert d.top_work_area.x() > d.top_section.x() and row is not None  # (to its right, in the same row)
    was = work_area.is_on()
    d.top_work_area.setChecked(not was)
    assert work_area.is_on() is (not was) and d.sections["work_area"].isChecked() is (not was)
    d.sections["work_area"].setChecked(was)
    assert work_area.is_on() is was and d.top_work_area.isChecked() is was
    # Lib (Fen 261209): the pencil beside a pulldown comes here with that one selected; Back returns
    from ridge_qgis.ridge_core import assemblies, profiles, xsections

    profiles.save(s.project, xsections.profile_of(s.project, "Walled", xsections.default(s.project)))
    t = assemblies.create(s.project, assemblies.HARDSCAPE, "Test paving", [("Concrete", 4.0)])
    d.refresh_ui()
    d.show_tab("geo")
    d.sections["operations"].setCollapsed(False)
    assert not d.back_btn.isVisible()
    assert d.go_lib("xsections", "Walled") is True
    assert d.tab() == "lib" and d.lists["xsections"].current_id() == "Walled" and d.back_btn.isVisible()
    assert "Geo" in d.back_btn.text()
    d.lib_back()
    assert d.tab() == "geo" and not d.sections["operations"].isCollapsed() and not d.back_btn.isVisible()
    assert d.go_lib("assemblies", t.GlobalId) is True
    assert d.tab() == "lib" and d.lists["assemblies_hardscape"].current_id() == t.GlobalId
    assert d.sections["assemblies"].isAncestorOf(d.lists["assemblies_hardscape"])
    assert not d.sections["hardscape"].isAncestorOf(d.lists["assemblies_hardscape"])
    d.lib_back()
    assert d.tab() == "geo"
    d.hide()


def test_tin_edits_in_a_state_based_on_another_leave_that_one_alone(session):
    """Fen 261201: "I made a new state based on the other state. But when I changed the objects that
    came in the new state, it also changed the respective object in the old state" (a TIN, QGIS; it
    didn't happen again). A break edited in a state based on another is copied there: the first
    state, and Base, keep theirs."""
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    base = s.sid
    lyr = _line_layer("Contours 2D", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 940.0)]], z_field="ELEV")
    guid = s.add_tin("Contours")
    s.add_tin_inputs(guid, [(lyr, "ELEV")])
    first = s.new_state("Option A")
    op = s.project.model.by_guid(guid)
    blyr = s.layer(f"tin:{guid}:break")
    blyr.startEditing()  # a break edited in Option A (a copy there; Base keeps its own)
    f = next(blyr.getFeatures())
    blyr.changeAttributeValue(f.id(), blyr.fields().indexOf("elevation"), 945.0)
    s.apply_edits()
    oh = s.project.origin[2]

    def z(sid):
        [el] = [e for e in tin.input_elements(s.project, op, sid) if tin.role(e) == "break"]
        return float(tin.break_points(el)[0, 2] + oh)

    assert z(base) == pytest.approx(940.0) and z(first) == pytest.approx(945.0)
    second = s.new_state("Option B")  # based on Option A
    assert z(second) == pytest.approx(945.0)  # it comes with Option A's break
    blyr = s.layer(f"tin:{guid}:break")
    blyr.startEditing()
    f = next(blyr.getFeatures())
    blyr.changeAttributeValue(f.id(), blyr.fields().indexOf("elevation"), 950.0)
    s.apply_edits()
    assert z(second) == pytest.approx(950.0)
    assert z(first) == pytest.approx(945.0) and z(base) == pytest.approx(940.0)  # theirs unchanged
    s.set_state(first)
    g = next(s.layer(f"tin:{guid}:break").getFeatures()).geometry()
    assert g.vertexAt(0).z() == pytest.approx(945.0, abs=0.01)  # the layer shows Option A's own


def test_curves_from_blender_are_read_only_until_converted(session):
    from ridge_qgis.ridge_core import tin

    s = session
    s.set_phase("existing")
    guid = s.add_tin("Curves")
    op = s.project.model.by_guid(guid)
    oe, on, oh = s.project.origin
    bez = [
        ((CX - oe, CY - on, 0.0), (CX - oe - 5, CY - on, 0.0), (CX - oe + 5, CY - on, 0.0)),
        ((CX - oe + 30, CY - on + 10, 2.0), (CX - oe + 25, CY - on + 10, 2.0), (CX - oe + 35, CY - on + 10, 2.0)),
    ]
    el = tin.add_break(s.project, op, None, sid=s.sid, bezier=bez)
    s.load_layers()
    blyr = s.layer(f"tin:{guid}:break")
    f = next(blyr.getFeatures())
    assert f["curve"] == "Bezier"
    before = tin.break_points(el).copy()
    blyr.startEditing()
    blyr.changeAttributeValue(f.id(), blyr.fields().indexOf("elevation"), 960.0)
    s.apply_edits()
    assert np.allclose(tin.break_points(el), before)  # unchanged: curves are edited in Blender
    assert s.downsample_curves(guid) == 1
    assert tin.bezier_of(el) is None and np.allclose(tin.break_points(el), before)


def test_save_after_a_ridge_layer_was_removed(session):
    """RDG report (0.6.3): saving failed with "'NoneType' object has no attribute 'getFeatures'"
    when one of Ridge's layers was no longer in the QGIS project."""
    s = session
    n_plants = s.layer("plants").featureCount()
    QgsProject.instance().removeMapLayer(s.layers["plants"])
    assert s.pending_edits() == {}
    s.save()
    from ridge_qgis.ridge_core import plants

    assert len(plants.plants(s.project)) == n_plants  # never read as "all deleted"
    s.load_layers()
    assert s.layer("plants") is not None  # back on the next load


def test_panel_layout_round_2(session):
    """RDG requests (0.6.3): no duplicate "Ridge" title; results in the log at the bottom (not a
    box at the top); lists without a gap under their options, QGIS's own icons, drag to reorder."""
    from qgis.PyQt.QtCore import Qt

    from ridge_qgis.ridge_core import operations, pads

    s = session
    d = _panel(s)
    assert d.project_box.title() == "General"  # a caret like the rest (Fen 261123; untitled before)
    d.result("ERROR", "Something went wrong")
    assert not d.result_label.isVisible() and "Something went wrong" in d.logview.toPlainText()
    pad = pads.add_pad(s.project, __import__("shapely").box(-10, -10, 10, 10), 5.0, sid=s.sid)  # an Area
    guid = s.add_tin("Survey")
    d.refresh_ui()
    lst = d.lists["operations"]
    assert [lst.tree.topLevelItem(k).text(1) for k in range(2)][1] == "Survey"
    assert not lst.buttons["add"].icon().isNull() and lst.buttons["add"].text() == ""
    assert lst.tree.height() < 200  # a few rows, not a fixed tall area
    # (0.35: an operation's settings are inside the Operations caret, lst.in_caret)
    assert lst.in_caret.itemAt(lst.in_caret.count() - 1).widget() is not None  # no stretch
    # drag the TIN to the top (what a drop calls)
    rows = [lst.tree.topLevelItem(k) for k in range(2)]
    lst.tree.takeTopLevelItem(1)
    lst.tree.insertTopLevelItem(0, rows[1])
    lst._dropped()
    assert [e.GlobalId for e in operations.operations(s.project, s.sid)] == [guid, pad.GlobalId]
    assert lst.tree.topLevelItem(0).text(1) == "Survey"
    assert lst.tree.topLevelItem(0).flags() & Qt.ItemFlag.ItemIsDragEnabled


def test_scratch_icon_is_removed_from_ridge_layers(session):
    """RDG report (0.6.3): Ridge's layers still showed QGIS's "temporary scratch layer" icon."""
    from qgis.core import QgsLayerTreeModel
    from qgis.gui import QgsLayerTreeView, QgsLayerTreeViewIndicator

    from ridge_qgis.project_events import hide_scratch_indicator

    root = QgsProject.instance().layerTreeRoot()
    view = QgsLayerTreeView()
    model = QgsLayerTreeModel(root)
    view.setModel(model)
    node = root.findLayer(session.layers["areas"])
    ind = QgsLayerTreeViewIndicator(view)  # what QGIS adds to every memory layer
    ind.setIcon(QgsApplication.getThemeIcon("/mIndicatorMemory.svg"))
    ind.setToolTip("<b>Temporary scratch layer only!</b>")
    other = QgsLayerTreeViewIndicator(view)
    other.setToolTip("Ridge: stored in site.ifc")
    view.addIndicator(node, ind)
    view.addIndicator(node, other)
    hide_scratch_indicator(view, node)
    assert view.indicators(node) == [other]
    _KEEP.append((view, model, ind, other))


def test_mixed_closed_lines_and_polygons_in_a_context_layer(session):
    """RDG report (0.6.5): "Layer Wetlands Survey: Could not add feature with geometry type Polygon
    to layer of type LineString" (closed lines read back as polygons)."""
    from qgis.core import QgsFeature

    s = session
    lyr = QgsVectorLayer(f"LineString?crs=EPSG:{s.project.epsg}", "Wetlands Survey", "memory")
    feats = []
    for pts in (
        [(CX, CY), (CX + 30, CY), (CX + 30, CY + 30), (CX, CY)],  # closed
        [(CX + 40, CY), (CX + 70, CY + 5)],  # open
    ):
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in pts]))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    s.import_layer_as_context(lyr)
    s.load_layers()
    out = s.layer("context:Wetlands Survey")
    assert out is not None and out.featureCount() == 2
    assert QgsWkbTypes_name_of(out) == "linestring"


def QgsWkbTypes_name_of(layer):
    from ridge_qgis.layers import QgsWkbTypes_name

    return QgsWkbTypes_name(layer)


def test_tin_named_after_its_source_layer(session):
    """RDG request (0.6.6): TINs are named after their source layer (0.8.6: the kind is an icon in
    the list, no longer a "TIN: " prefix); the starting terrain is "DEM" (0.8.7: named after the
    first phase's start, "Existing, starting")."""
    from ridge_qgis.dialogs import TinInputsDialog

    s = session
    lyr = _line_layer("Survey Contours", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 940.0)]])
    d = TinInputsDialog(None, name="")
    for layer, check, _combo in d.rows:
        check.setChecked(layer is lyr)
    assert d.name() == "Survey Contours"
    guid = s.add_tin(d.name())
    assert any(i.label == "Survey Contours" and i.kind == "TIN" for i in s.operation_items())
    s.set_phase("existing")
    from ridge_qgis.ridge_core import panel

    assert panel.start_choices(s.project, "existing") == [("survey", "DEM (survey)")]  # Fen 0.9.0
    _KEEP.append(d)
    assert guid


def test_tin_inputs_offer_ridges_context_layers(session):
    """Fen 261203 (0.23): "when Im trying to put TIN inputs in i get no options": since 0.22 a layer pulled
    into Ridge leaves the Layers panel, and the TIN inputs form listed only layers outside Ridge. Its
    context layers are offered (with their fields), and picking one never removes it."""
    from qgis.core import QgsProject

    from ridge_qgis.dialogs import TinInputsDialog

    s = session
    d = _panel(s)
    src = _line_layer("Survey Contours", [[(CX - 30, CY - 30, 0.0), (CX + 30, CY - 30, 0.0)],
                                          [(CX - 30, CY + 30, 0.0), (CX + 30, CY + 30, 0.0)]], z_field="ELEV")  # fmt: skip
    for k, f in enumerate(src.getFeatures()):
        src.dataProvider().changeAttributeValues({f.id(): {0: 940.0 + 2 * k}})
    QgsProject.instance().addMapLayer(src)
    s.import_layer_as_context(src)
    src_id = src.id()
    d.remove_pulled_in([src])  # (as Add context does: Fen 261203, no duplicates)
    s.load_layers()
    ctx = s.layer("context:Survey Contours")
    assert ctx is not None and QgsProject.instance().mapLayer(src_id) is None
    dlg = TinInputsDialog(None, name="")
    rows = {lyr.id(): (check, combo) for lyr, check, combo in dlg.rows}
    assert ctx.id() in rows and rows[ctx.id()][0].text() == "Survey Contours (Ridge context)"
    check, combo = rows[ctx.id()]
    assert combo.currentData() == "ELEV"  # (its elevation field picked by its name)
    assert not [lyr for lyr, *_ in dlg.rows if str(lyr.customProperty("ridge/role") or "").startswith("terrain")]
    check.setChecked(True)
    guid = s.add_tin(dlg.name())
    counts = s.add_tin_inputs(guid, dlg.sources())
    assert counts["break"] == 2
    d.remove_pulled_in([lyr for lyr, _z in dlg.sources()])
    assert QgsProject.instance().mapLayer(ctx.id()) is not None  # (Ridge's own layer stays)
    _KEEP.append(dlg)


def _line_layer_with_ids(name, lines, with_z):
    """Lines with a numeric "fid" field, as an engineer's shapefile has (and nothing holding heights)."""
    from ridge_qgis.compat import make_field

    lyr = QgsVectorLayer(f"{'LineStringZ' if with_z else 'LineString'}?crs=EPSG:6590", name, "memory")
    lyr.dataProvider().addAttributes([make_field("fid", "float")])
    lyr.updateFields()
    feats = []
    for k, line in enumerate(lines):
        f = QgsFeature(lyr.fields())
        pts = ", ".join((f"{x} {y} {z}" if with_z else f"{x} {y}") for x, y, z in line)
        f.setGeometry(QgsGeometry.fromWkt(("LineStringZ (" if with_z else "LineString (") + pts + ")"))
        f.setAttributes([250.0 + k])
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def test_survey_lines_brought_in_as_context_keep_their_heights_for_a_tin(session):
    """Fen 261208: "Im putting in the same survey lines that Ive always put in and the outputs are very
    odd": contour labels of 255 to 435 on ground at 550 to 620. The lines had been brought in as Ridge
    context, which kept their plan only, so the TIN inputs form saw no heights and silently took the
    first numeric field, "fid". A context layer keeps its lines' own heights, and they are what a TIN takes."""
    from ridge_qgis.dialogs import TinInputsDialog
    from ridge_qgis.ridge_core import tin

    s = session
    d = _panel(s)
    src = _line_layer_with_ids("Survey Original", [[(CX - 30, CY - 30, 940.0), (CX + 30, CY - 30, 941.5)],
                                                   [(CX - 30, CY + 30, 944.0), (CX + 30, CY + 30, 944.0)]], True)  # fmt: skip
    s.import_layer_as_context(src)
    d.remove_pulled_in([src])
    s.load_layers()
    ctx = s.layer("context:Survey Original")
    from qgis.core import QgsWkbTypes

    assert QgsWkbTypes.hasZ(ctx.wkbType())
    zs = sorted(v.z() for f in ctx.getFeatures() for v in f.geometry().vertices())
    assert zs == pytest.approx([940.0, 941.5, 944.0, 944.0])
    dlg = TinInputsDialog(None, name="")
    check, combo = next((c, b) for lyr, c, b in dlg.rows if lyr.id() == ctx.id())
    assert combo.currentText() == "Geometry Z" and combo.currentData() is None
    check.setChecked(True)
    guid = s.add_tin(dlg.name())
    counts = s.add_tin_inputs(guid, dlg.sources())
    assert counts["break"] == 2
    op = s.project.model.by_guid(guid)
    z = np.concatenate([tin.break_points(e)[:, 2] for e in tin.input_elements(s.project, op)]) + s.project.origin[2]
    assert sorted(z) == pytest.approx([940.0, 941.5, 944.0, 944.0], abs=1e-3)
    # saved and opened again, the heights are still there
    s.apply_edits()
    s.load_layers()
    ctx = s.layer("context:Survey Original")
    assert sorted(v.z() for f in ctx.getFeatures() for v in f.geometry().vertices()) == pytest.approx(zs)
    _KEEP.append(dlg)


def test_context_lines_some_with_heights_some_without_still_load_and_zeros_are_no_heights(session):
    """Fen 261208 (0.37): "There are two shp files that I added, but when they loaded into Ridge they would
    disappear, first grading and garage grading". His diagnostics: "While drawing the context layer First
    Grading...: ValueError: It is not allowed to set the Z coordinate to NaN" (layers.py:1397), at every
    redraw: 0.36 gave a line without heights a NaN height by a call that refuses NaN, so a layer holding
    lines with heights and lines without (a line all at 0) was never drawn. And his terrain had a spike
    down to 0 where such a file has a stray vertex at 0: a height of exactly 0 far from the ground is a
    missing height, filled in from its neighbours and said."""
    from ridge_qgis.ridge_core import tin

    s = session
    d = _panel(s)
    src = _line_layer_with_ids(
        "First Grading",
        [
            [(CX - 30, CY - 30, 940.0), (CX, CY - 30, 0.0), (CX + 30, CY - 30, 942.0)],  # one stray 0
            [(CX - 30, CY + 30, 0.0), (CX + 30, CY + 30, 0.0)],  # no heights at all
        ],
        True,
    )
    s.import_layer_as_context(src)
    d.remove_pulled_in([src])
    s.load_layers()
    ctx = s.layer("context:First Grading")
    assert ctx is not None and ctx.featureCount() == 2  # (drawn: it was not)
    zs = [[v.z() for v in f.geometry().vertices()] for f in ctx.getFeatures()]
    flat = next(z for z in zs if len(z) == 2)
    assert all(np.isnan(v) for v in flat)
    assert sorted(next(z for z in zs if len(z) == 3)) == pytest.approx([0.0, 940.0, 942.0])  # (kept as it came)
    guid = s.add_tin("Grading")
    counts = s.add_tin_inputs(guid, [(ctx, None)])
    assert counts["break"] == 1 and counts["skipped"] == 1 and counts["filled"] == 1
    op = s.project.model.by_guid(guid)
    z = np.concatenate([tin.break_points(e)[:, 2] for e in tin.input_elements(s.project, op)]) + s.project.origin[2]
    assert z.min() > 900.0 and sorted(z) == pytest.approx([940.0, 941.0, 942.0], abs=1e-3)
    assert "filled in" in s.tin_inputs_message(counts)


def test_tin_inputs_never_take_a_field_that_is_not_an_elevation(session):
    """Fen 261208: with no heights in a layer the form chose its first numeric field ("fid") by itself. Only
    a field named as an elevation is chosen for you; otherwise the form waits for a choice, and adding says
    which layer has none. Heights far from the ground are said as well."""
    from ridge_qgis.dialogs import TinInputsDialog
    from ridge_qgis.ridge_core import tin

    s = session
    flat = _line_layer_with_ids("Engineer lines", [[(CX - 30, CY - 30, 0), (CX + 30, CY - 30, 0)]], False)
    dlg = TinInputsDialog(None, name="")
    check, combo = next((c, b) for lyr, c, b in dlg.rows if lyr.id() == flat.id())
    assert combo.currentText() == "(choose a field)" and combo.currentData() is None
    check.setChecked(True)
    guid = s.add_tin(dlg.name())
    with pytest.raises(tin.TinError, match="choose the field"):
        s.add_tin_inputs(guid, dlg.sources())
    # chosen on purpose, a field of ids is taken, and Ridge says the heights are nowhere near the ground
    counts = s.add_tin_inputs(guid, [(flat, "fid")])
    assert counts["break"] == 1 and counts["far"] == 1
    assert "far from the ground" in s.tin_inputs_message(counts)
    _KEEP.append(dlg)


def test_new_project_dialog_is_compact(site_layers):
    """RDG report (0.6.3): a tall empty gap around "Save as" in the New project dialog."""
    from qgis.PyQt.QtWidgets import QSizePolicy

    from ridge_qgis.dialogs import NewProjectDialog

    d = NewProjectDialog(None)
    assert d.path.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed
    assert d.context.height() <= 6 * max(d.context.sizeHintForRow(0), 18) + 10
    d.show()
    _pump(0.3)
    tall = d.height()
    d.advanced.setCollapsed(False)
    _pump(0.3)
    assert d.height() > tall + 100  # the collapsed Advanced box no longer reserves its space
    d.advanced.setCollapsed(True)
    _pump(0.3)
    assert d.height() == tall
    d.close()
    _KEEP.append(d)  # Qt objects outlive the test (deleting them mid-run crashes)


CONTOURS = os.environ.get("RIDGE_CONTOURS_DATA")  # RDG's sample of Site C (a DEM and two contour shapefiles)


def _one(folder, pattern):
    """The one file in folder matching pattern (the sample's own names are not written here: they name a client)."""
    import glob

    found = sorted(glob.glob(os.path.join(folder, pattern)))
    assert found, f"no {pattern} in {folder}"
    return found[0]


@pytest.mark.skipif(not CONTOURS, reason="set RIDGE_CONTOURS_DATA to RDG's Site C sample folder")
def test_site_c_survey_and_sixty_percent_contours(qgis_app, tmp_path):
    """RDG reports (0.6.3/0.6.4): survey contours failed to triangulate ("Intersection of constraint
    edges…", then "Duplicate vertex detected"); importing the 60% contours failed with "Only finite
    values are allowed" (a stray CAD line with no-data heights). Never fail; mark what was fixed."""
    from qgis.core import QgsFeature

    from ridge_qgis.ridge_core import operations, tin
    from ridge_qgis.ridge_core.sampling import GradeSampler
    from ridge_qgis.session import NewProjectParams, RidgeSession

    qp = QgsProject.instance()
    qp.clear()
    dem = QgsRasterLayer(_one(CONTOURS, "*Lidar_DEM*.tif"), "DEM")
    survey = QgsVectorLayer(_one(CONTOURS, "Survey_Contours*.shp"), "Survey", "ogr")
    sixty = QgsVectorLayer(_one(CONTOURS, "Sixty_Percent_Contours*.shp"), "Sixty", "ogr")
    for lyr in (dem, survey, sixty):
        assert lyr.isValid()
        qp.addMapLayer(lyr)
    e = survey.extent()
    prop = QgsVectorLayer(f"Polygon?crs={survey.crs().authid()}", "Property", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromRect(e.buffered(60)))
    prop.dataProvider().addFeatures([f])
    qp.addMapLayer(prop)
    s = RidgeSession(log=lambda *a: None)
    big = e.buffered(250)
    s.create(
        NewProjectParams(
            name="Site C",
            path=str(tmp_path / "site_c.ifc"),
            dem_path=dem.source(),
            crs=dem.crs(),
            extent=(big.xMinimum(), big.yMinimum(), big.xMaximum(), big.yMaximum()),
            property_layer=prop,
        )
    )
    s.set_phase("existing")
    guid = s.add_tin("Survey")
    assert s.add_tin_inputs(guid, [(survey, None)])["break"] == 98
    s.refresh()
    op = s.project.model.by_guid(guid)
    info = operations.info(s.project, op)
    assert not info.get("error"), info.get("error")
    # the TIN honours the contours: finished grade at contour vertices = the contour's height
    oe, on, oh = s.project.origin
    pts = []
    for feat in survey.getFeatures():
        pts += [(v.x(), v.y(), v.z()) for v in feat.geometry().vertices()]
    pts = np.array(pts)[::25]
    z = GradeSampler(s.project, s.sid).sample(pts[:, :2] - [oe, on]) + oh
    assert np.nanmedian(np.abs(z - pts[:, 2])) < 0.3
    # the 60% contours: the stray line without heights is left out and marked, not an error
    g2 = s.add_tin("Sixty percent")
    c2 = s.add_tin_inputs(g2, [(sixty, None)])
    assert c2["skipped"] == 1 and c2["break"] == 32
    s.load_layers()
    probs = s.layer(f"tinproblems:{g2}")
    assert probs is not None and probs.featureCount() == 1 and probs.readOnly()
    plines = s.layer(f"tinproblems:{g2}:lines")  # the stray line itself, copied out for checking
    assert plines is not None and plines.featureCount() == 1
    s.refresh()
    assert not operations.info(s.project, s.project.model.by_guid(g2)).get("error")
    # simplified lines build too
    operations.set_value(s.project, op, s.sid, "params", {"simplify": True})
    s.refresh()
    assert not operations.info(s.project, op).get("error")
    assert all(np.isfinite([p["x"] for p in tin.problems(s.project, op)]))
    s.close()


def test_qgis_contours_wrap_flat_ground_at_a_level(qgis_app, tmp_path):
    """RDG report (0.6.6): contours wandered across flat ground lying exactly at their level."""
    import shapely
    from osgeo import gdal, ogr, osr

    from ridge_qgis import contours

    xs, ys = np.meshgrid(np.arange(41.0), np.arange(41.0))
    d = np.maximum(np.abs(xs - 20), np.abs(ys - 20))
    z = np.where(d <= 8, 945.0, 945.0 - (d - 8) * 0.25).astype(np.float32)
    path = tmp_path / "plateau.tif"
    ds = gdal.GetDriverByName("GTiff").Create(str(path), 41, 41, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((0.0, 1.0, 0.0, 41.0, 0.0, -1.0))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(6492)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(z)
    ds = None
    out = contours.contour_file(path, 1.0)
    src = ogr.Open(str(out))
    lines = [
        shapely.from_wkb(bytes(f.GetGeometryRef().ExportToWkb()))
        for f in src.GetLayer(0)
        if abs(f.GetField("ELEV") - 945.0) < 1e-6
    ]
    assert lines
    centre = shapely.Point(20.5, 20.5)  # cell centres: x + 0.5, 41 - y - 0.5
    for g in lines:
        for x, y in g.coords:
            r = max(abs(x - centre.x), abs(y - centre.y))
            assert 8 - 1e-6 <= r <= 9.5  # along the plateau's edge, never across it


def test_terrain_analysis_per_elevation_band(session, tmp_path):
    """RDG request (0.6.7): cut and fill per foot of elevation in an area (floodplain storage):
    sections across a baseline, an exact grid check, layers, and a PDF/SVG/CSV report."""
    import shapely
    from qgis.core import QgsVectorLayer

    from ridge_qgis.ridge_core.analysis import AnalysisDefinition

    s = session
    _draw_pad(s, 958.0)
    oe, on, _ = s.project.origin
    x0, y0, x1, y1 = PAD
    area = shapely.box(x0 - 80, y0 - 80, x1 + 80, y1 + 80)
    # + takes the selected polygon (any layer): a scratch layer with the area drawn in it
    lyr = QgsVectorLayer(f"Polygon?crs=EPSG:{s.project.epsg}", "Flood area", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(area.wkt))
    lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    guid = s.analyses.add_analysis("Floodplain storage", shapely.transform(area, lambda c: c - [oe, on]))
    d = _panel(s)
    prov = d.lists["analyses"].provider
    assert [i.name for i in prov.items()] == ["Floodplain storage"]
    prov.set_option(guid, "interval", 5.0)
    prov.action(guid, "run")
    res = s.analyses.analysis_result(guid)
    assert res is not None and len(res.bands) >= 2 and res.section_list
    c, fl, _n = res.sections.totals()
    gc, gf, _gn = res.grid.totals()
    assert c > 0 and fl > 0 and c == pytest.approx(gc, rel=0.15) and fl == pytest.approx(gf, rel=0.15)
    names = {s.layer(f"analysis:{guid}:{p}").name() for p in ("area", "baseline", "sections", "bands")}
    assert names == {"Area", "Baseline", "Sections", "Cut and fill by band"}
    root = QgsProject.instance().layerTreeRoot()
    assert root.findLayer(s.layers[f"analysis:{guid}:area"]).parent().name() == "Terrain analysis: Floodplain storage"
    bands = s.layer(f"analysis:{guid}:bands")
    assert {f["kind"] for f in bands.getFeatures()} == {"cut", "fill"}
    assert len({f["depth"] for f in bands.getFeatures()}) >= 2  # shaded by depth, as the report (Fen 261201)
    lines = s.analyses.analysis_options(guid).lines
    assert any(line.startswith("Sections: cut") for line in lines) and any("Grid check" in line for line in lines)
    files = prov.export(guid, str(tmp_path))
    pdf = files[0]
    assert pdf.suffix == ".pdf" and pdf.stat().st_size > 5000
    assert pdf.read_bytes().count(b"/Type /Page") - pdf.read_bytes().count(b"/Type /Pages") >= 3
    assert any(f.suffix == ".csv" for f in files)
    # a preview, nothing saved (Fen 261130): the PDF in a temporary folder, and a page for a browser
    prev = prov.preview(guid, open_it=False)
    assert prev.suffix == ".pdf" and prev.stat().st_size > 5000 and str(tmp_path) not in str(prev)
    _f, page = s.analyses.preview_analysis(guid)
    assert page.read_text().count("<img") >= 3
    assert AnalysisDefinition.all(s.project)[0].params["interval"] == 5.0  # stored in the IFC
    assert s.pending_edits() == {}  # its layers are Ridge's own, not edits waiting for a Refresh
    outline = s.layer("terrain:cutfill_outline")
    assert {f["sign"] for f in outline.getFeatures()} == {-1, 1}  # cut outlined too, not only fill
    # each design state its own results (Fen 261201): none in a new state until run there
    base, n = s.sid, bands.featureCount()
    s.new_state("Analysis elsewhere")
    assert s.layer(f"analysis:{guid}:bands") is None and s.layer(f"analysis:{guid}:area") is not None
    s.set_state(base)
    assert s.layer(f"analysis:{guid}:bands").featureCount() == n
    # on the map without the report (0.18.7, Fen 261201): the band edges thick black, each band's net written
    edges = s.layer(f"analysis:{guid}:band_contours")
    assert edges.featureCount() >= 1 and all(abs(f["elevation"] - round(f["elevation"])) < 1e-6
                                             for f in edges.getFeatures())  # fmt: skip
    net = s.layer(f"analysis:{guid}:band_net")
    texts = [f["label"] for f in net.getFeatures()]
    assert texts and all(": net " in t and t.endswith("yd³") for t in texts) and net.labelsEnabled()
    assert len(texts) == len([r for r in res.sections.rows() if r["cut"] or r["fill"]])
    # on: Refresh runs it again (Ctrl+Shift+E in that mode); off: hidden, not run
    assert not d.analyses_on_box.isChecked() and not s.analyses.analyses_on  # 0.38 (Fen 261208): off until asked for
    d.analyses_on_box.setChecked(True)
    assert d.analyses_on_box.isChecked() and s.analyses.analyses_on
    before = s.analyses.analysis_result(guid)
    s.refresh()
    assert s.analyses.analysis_result(guid) is not before
    d.analyses_on_box.setChecked(False)
    assert not root.findGroup("Terrain analysis: Floodplain storage").itemVisibilityChecked()
    before = s.analyses.analysis_result(guid)
    s.refresh()
    assert s.analyses.analysis_result(guid) is before
    d.analyses_on_box.setChecked(True)


def _poly_layer(name, polys, crs="EPSG:6590"):
    lyr = QgsVectorLayer(f"Polygon?crs={crs}", name, "memory")
    feats = []
    for p in polys:
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromWkt(p.wkt))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def test_add_analysis_dialog_picks_area_and_baseline(session):
    """RDG report (0.6.7): + under Cut and fill by elevation did nothing without a selected polygon
    (the warning only reached the log). It opens a dialog with QGIS's layer and feature pickers."""
    import shapely

    from ridge_qgis.dock import _Analyses

    s = session
    oe, on, _ = s.project.origin
    area = shapely.box(oe - 60, on - 60, oe + 60, on + 60)
    lyr = _poly_layer("Flood area", [area])
    d = _panel(s)
    prov = _Analyses(d)
    dlg = prov.dialog()
    dlg.area_layer.setLayer(lyr)
    dlg.area_feature.setLayer(lyr)
    dlg.area_feature.setFeature(next(lyr.getFeatures()).id())
    for _ in range(50):  # the feature picker loads features in the background
        if dlg.area() is not None:
            break
        _pump(0.05)
    assert dlg.area() is not None
    n = len(s.analyses.analysis_items())
    prov.add(None, dialog=dlg)
    assert len(s.analyses.analysis_items()) == n + 1
    assert s.analyses.analysis_items()[-1].name == "Floodplain storage"
    # Fen 261130: the second dropdowns are the layer's features, labelled; or draw a box instead
    from ridge_qgis.dialogs import QLabel

    texts = [w.text() for w in prov.dialog().findChildren(QLabel)]
    assert texts.count("Its feature") == 2
    # 0.25 (Fen 261204): the + offers Select a layer… or Draw on map; drawing is a rectangle from
    # three points, so the box can sit at an angle (it was a button in the dialog, square to the map)
    assert not hasattr(prov.dialog(), "draw_button")
    from ridge_qgis.rect_tool import Rect3Tool

    from qgis.gui import QgsMapCanvas

    got = []
    canvas = QgsMapCanvas()
    tool = Rect3Tool(canvas, d, got.append)
    assert not tool.click_at(oe - 50, on - 40) and not tool.click_at(oe + 50, on - 40)  # one side
    tool.move_to(oe, on + 40)
    assert tool.click_at(oe, on + 40) and len(got[0]) == 4  # how far it reaches: drawn
    prov.add_corners("Drawn", got[0])
    turned = []  # at an angle: a side running north-east, 100 long, reaching 80
    tool = Rect3Tool(canvas, d, turned.append)
    tool.click_at(oe, on)
    tool.click_at(oe + 60, on + 80)
    tool.click_at(oe - 64, on + 48)
    assert shapely.Polygon(turned[0]).area == pytest.approx(8000, rel=1e-6)
    assert shapely.Polygon(turned[0]).minimum_rotated_rectangle.area == pytest.approx(8000, rel=1e-6)
    assert shapely.Polygon(turned[0]).envelope.area > 8000 * 1.5  # (not square to the map)
    a = s.analyses.analysis_items()[-1]
    assert a.name == "Drawn"
    from ridge_qgis.ridge_core.analysis import AnalysisDefinition

    assert AnalysisDefinition.get(s.project, a.id).area.area == pytest.approx(8000, rel=1e-3)


def test_entourage_in_qgis_placeholder_move_turn_and_draw(session):
    """RDG requests (0.6.7): add entourage in QGIS (a placeholder block with a height), move and turn
    its outline (the 3D object follows, its shape stays Blender's), and an Entourage group always."""
    import numpy as np
    import shapely

    from ridge_qgis.dock import _Objects
    from ridge_qgis.ridge_core import objects as ro
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    names = [g.name() for g in s._root_group().children() if hasattr(g, "children")]
    assert "Entourage + Objects" in names  # even before any entourage exists
    oe, on, _ = s.project.origin
    lyr = _poly_layer("Bench outline", [shapely.box(oe - 100, on - 30, oe - 94, on - 28)])
    d = _panel(s)
    prov = _Objects(d)
    dlg = prov.dialog()
    dlg.layer.setLayer(lyr)
    dlg.feature.setLayer(lyr)
    dlg.feature.setFeature(next(lyr.getFeatures()).id())
    for _ in range(50):
        if dlg.outline() is not None:
            break
        _pump(0.05)
    dlg.name.setText("Bench")
    dlg.height.setValue(2.5)
    prov.add(None, dialog=dlg)
    el = next(e for e in ro.mesh_elements(s.project) if ro.label_of(e) == "Bench")
    v, t = ro.mesh_of(el)
    assert np.ptp(v[:, 2]) == pytest.approx(2.5) and len(t) >= 10
    blyr = s.layer("objects:ENTOURAGE:Bench")
    assert blyr is not None and blyr.featureCount() == 1
    # turn it 90° about its centre with the same edit QGIS's Rotate tool makes
    f = next(blyr.getFeatures())
    g = shapely.from_wkt(f.geometry().asWkt())
    c = g.centroid
    from shapely import affinity

    turned = affinity.rotate(g, 90, origin=c)
    blyr.startEditing()
    blyr.changeGeometry(f.id(), QgsGeometry.fromWkt(turned.wkt))
    s.save()
    q = RidgeProject.open(s.path)
    m = ro.placement_matrix(q.model.by_guid(el.GlobalId))
    assert np.degrees(np.arctan2(m[1, 0], m[0, 0])) == pytest.approx(90.0, abs=0.5)
    assert (m[0, 3] + oe, m[1, 3] + on) == pytest.approx((c.x, c.y), abs=0.01)
    # an outline drawn straight into an entourage layer becomes a placeholder too
    blyr = s.layer("objects:ENTOURAGE:Bench")
    blyr.startEditing()
    nf = QgsFeature(blyr.fields())
    nf.setGeometry(QgsGeometry.fromWkt(shapely.box(oe - 80, on - 30, oe - 76, on - 26).wkt))
    blyr.addFeature(nf)
    s.save()
    assert sum(ro.label_of(e) == "Bench" for e in ro.mesh_elements(s.project)) == 2


def test_lists_have_headers_and_the_same_buttons(session):
    """RDG request (0.6.7): every list with + − ▲ ▼ and drag, column headers like QGIS's own lists
    (faint lines, movable columns); the order is kept in the IFC."""
    from ridge_qgis.ridge_core import panel

    d = _panel(session)
    for key, lst in d.lists.items():
        # RDG request (0.8.5): + and Open where the list has them, ▲ ▼, and the bin, on every list
        tools = panel.LIST_TOOLS[lst.key]  # (two lists of one kind: the assemblies under two carets, 0.26)
        want = {"remove", "up", "down"} | {k for k in ("add", "open") if tools.get(k)}
        # sorted: by group and name 0.16; the plants tree 0.23; section lines and assemblies by name 0.26
        if lst.key in (
            "scripts",
            "models",
            "plants",
            "sections",
            "assemblies",
            "soils",
            "buildings",  # (clearings have their arrows from 0.105.17: the order they clear in)
            "xsections",
            "plant_species",  # (0.43: Lib › Plants, by name)
            "work_areas",  # (0.44: in the order made)
            "plans",  # (0.71.0: in the order made)
            "ponds",  # (0.95.0: in the order made)
            "wind_studies",  # (0.103.0: in the order made)
            "seasons",  # (0.95.0: fixed rows)
            "textures",  # (0.95.0: Ridge's catalogue)
            "vehicles",  # (0.105.29: a list with no order)
            "materials",  # (0.44: by name)
            "spots",  # (0.45: in the order made)
            "dimensions",  # (0.105.36: in the order made)
            "leaders",
        ):  # (0.34: cross-sections by name, as in each dropdown)
            want -= {"up", "down"}
        if lst.key == "habitat":  # (0.47: worked out, not drawn: nothing to remove or order)
            want -= {"remove", "up", "down"}
        if lst.key == "draw_order":  # (0.105.48: Ridge's own kinds: moved, never removed)
            want -= {"remove"}
        if hasattr(lst.provider, "set_shown"):  # show all / none on lists with eyes (Fen 261125)
            want.add("show_all")
        from ridge_qgis.panel_qt import EDIT_ROLES

        if lst.key in EDIT_ROLES:  # (0.59.0: the Edit button, where the item is a feature of a layer)
            want.add("edit")
        assert set(lst.buttons) == want, key
        assert all(b.toolTip() for b in lst.buttons.values()), key
        assert not lst.tree.isHeaderHidden() and lst.tree.header().sectionsMovable()
        assert lst.tree.headerItem().text(1) == "Name"
    assert d.lists["operations"].tree.headerItem().text(0) == "Time"


def test_advanced_tin_settings_are_grouped(session):
    """RDG request (0.6.7): everything but Simplify lines under "Advanced (TIN)"; the old Advanced
    is "Advanced (Terrain)"."""
    from qgis.gui import QgsCollapsibleGroupBox

    from ridge_qgis.panel_qt import options_form
    from ridge_qgis.ridge_core import panel

    s = session
    guid = s.add_tin("Survey")
    view = panel.operation_options(s.project, s.sid, guid)
    w = options_form(view, lambda k, v: None)
    boxes = w.findChildren(QgsCollapsibleGroupBox)
    assert [b.title() for b in boxes] == ["Advanced (TIN)"] and boxes[0].isCollapsed()
    inside = {lab.text() for lab in boxes[0].findChildren(QLabel)}
    # (0.9.0: units on every input)
    assert {"Resample spacing (ft)", "Wrap gaps up to (ft)", "Buffer (ft)", "Add points to flat triangles"} <= inside
    assert "Simplify lines" in inside  # RDG request (0.8.5): everything under Advanced (TIN)
    labels = [lab.text() for lab in w.findChildren(QLabel)]
    assert labels[0].startswith("0 breaks") and "Boundary" in labels  # the summary first, then Boundary
    d = _panel(s)
    titles = [b.title() for b in d.findChildren(QgsCollapsibleGroupBox)]
    assert "Advanced (Terrain)" in titles


def test_progress_shows_a_real_percentage(session):
    """RDG report (0.6.7): the bar was solid blue with no percentage. The label says what is
    happening and how far, from Ridge Core's own reporting."""
    d = _panel(session)
    seen = []
    d._set_busy(True, "Refreshing")
    assert d.progress.maximum() == 100 and d.progress_label.text().endswith("0%")

    def progress(pct, text=None):
        d._last_progress_text = text or d._last_progress_text
        d._on_progress(pct)
        seen.append(d.progress_label.text())

    session.recompute(progress)
    d._set_busy(False)
    assert any(t.startswith("Rebuilding terrain") or t.startswith("Checking") for t in seen)
    assert seen[-1].endswith("100%") and all(t.rstrip("%").split()[-1].isdigit() for t in seen)


def test_layer_colours_are_saved_for_blender(session):
    """RDG request (0.6.7): QGIS's colors and line styles show the same in Blender: stored as IFC
    presentation styles when saving (visibility stays separate in each app)."""
    from qgis.core import QgsFillSymbol

    from ridge_qgis.ridge_core.layerstyles import LayerStyles

    s = session
    lyr = s.layer("areas")
    lyr.renderer().setSymbol(
        QgsFillSymbol.createSimple({"color": "10,200,30,128", "outline_color": "200,0,0", "outline_width": "0.7"})
    )
    s.save()
    st = LayerStyles(s.project).get("areas")
    assert st is not None and st.line[:3] == pytest.approx((200 / 255, 0, 0), abs=0.01)
    assert st.width_mm == pytest.approx(0.7) and st.fill[1] == pytest.approx(200 / 255, abs=0.01)


@pytest.mark.skipif(not (os.environ.get("RIDGE_STATE_LIDAR") and os.environ.get("RIDGE_PDAL_HOME")),
                    reason="set RIDGE_STATE_LIDAR and RIDGE_PDAL_HOME")  # fmt: skip
def test_new_project_dem_from_a_point_cloud(site_layers, tmp_path):
    """RDG request (0.7.0): start a project from a point cloud: its ground becomes the DEM."""
    from qgis.PyQt.QtCore import QSettings

    from ridge_qgis import pdal
    from ridge_qgis.dialogs import NewProjectDialog, PointCloudDemDialog

    QSettings().setValue(pdal.SETTING, os.path.join(os.environ["RIDGE_PDAL_HOME"], "bin", "pdal"))
    d = NewProjectDialog(None)
    d.path.setFilePath(str(tmp_path / "from_cloud.ifc"))
    c = PointCloudDemDialog(d)
    c.path.setFilePath(os.environ["RIDGE_STATE_LIDAR"])
    c.resolution.setValue(5.0)
    r = d._dem_from_cloud(cloud_dialog=c)
    assert r is not None and r["ground_points"] > 10000 and r["classified"]
    assert d.dem.currentLayer() is not None and d.dem.currentLayer().isValid()
    assert d.point_cloud_path == os.environ["RIDGE_STATE_LIDAR"]
    stem = os.path.basename(os.environ["RIDGE_STATE_LIDAR"]).split(".")[0]
    assert (tmp_path / f"{stem}_ground_dem.tif").exists()


def test_results_from_blender_load_in_qgis(session, tmp_path):
    """RDG request (0.7.0): Sun Shade's sun hours (made in Blender) load in QGIS automatically."""
    from osgeo import gdal

    from ridge_qgis.ridge_core.resultrasters import ResultRasters

    s = session
    rr = ResultRasters(s.project)
    rr.folder().mkdir(parents=True, exist_ok=True)
    path = rr.folder() / "june.tif"
    oe, on, _ = s.project.origin
    ds = gdal.GetDriverByName("GTiff").Create(str(path), 4, 3, 1, gdal.GDT_Float32)
    ds.SetGeoTransform((oe, 2.0, 0, on + 6, 0, -2.0))
    ds.GetRasterBand(1).WriteArray(np.arange(12, dtype=np.float32).reshape(3, 4))
    ds = None
    rr.add("Sun hours: June", path, kind="sun_hours")
    s.load_layers()
    lyr = s.layer("result:Sun hours: June")
    assert lyr is not None and lyr.isValid() and lyr.name() == "Sun hours: June"


# ---- RDG's test of 0.8.1 (261120) ----


def test_tin_buttons_sit_above_advanced(session):
    """Fen 261123: with a TIN picked, Add breaks… and Check against terrain come above Advanced
    (TIN); Advanced is always at the bottom."""
    from qgis.gui import QgsCollapsibleGroupBox
    from qgis.PyQt.QtWidgets import QPushButton

    s = session
    d = _panel(s)
    guid = s.add_tin("Survey")
    d.refresh_ui()
    lst = d.lists["operations"]
    assert lst.select_id(guid)
    lay = lst.in_caret  # (0.35: inside the Operations caret)
    items = [lay.itemAt(k).widget() for k in range(lay.count())]
    names = [w.title() if isinstance(w, QgsCollapsibleGroupBox) else w.text() if isinstance(w, QPushButton) else ""
             for w in items]  # fmt: skip
    assert names[-1] == "Advanced (TIN)"
    assert names.index("Check against terrain") < names.index("Advanced (TIN)")


def test_operations_list_has_its_own_caret_and_no_summary_line(session):
    """Fen 261123: the Terrain Operations list sits under a caret, "Operations", with the picked
    item's options below it; no summary line under Rail Preview / Station Labels."""
    from ridge_qgis.ridge_core import pads, panel

    s = session
    d = _panel(s)
    pad = pads.add_pad(s.project, __import__("shapely").box(-10, -10, 10, 10), 5.0, sid=s.sid)
    d.refresh_ui()
    lst = d.lists["operations"]
    assert lst.caret_box is not None and lst.caret_box.title() == "Operations"
    assert lst.caret_box.isAncestorOf(lst.tree) and not lst.caret_box.isAncestorOf(lst.options)
    assert lst.select_id(pad.GlobalId)
    assert not panel.operation_options(s.project, s.sid, pad.GlobalId).summary
    texts = [w.text() for w in lst.options.findChildren(QLabel)]
    assert not any("cross-section" in t and "base" in t for t in texts)


def test_tools_and_advanced_are_two_sections(session):
    """RDG request 261120: Tools and Advanced as two separate carets, Advanced last. Since 0.11
    (Fen 261123) Tools is Blender's only (Sun Shade): QGIS's scripts and models stay in QGIS's own
    folders, so QGIS has no Tools section and PDAL's setting is in Advanced."""
    from ridge_qgis.ridge_core import panel

    # (0.40: the last of the General tab; 0.104.2: Import and Exports together below Advanced)
    assert panel.TAB_SECTIONS["general"][-4:] == ("tools", "exports", "imports", "advanced")  # (0.105.15)
    assert "tools" not in [s.key for s in panel.sections_for("qgis")]
    assert "tools" in [s.key for s in panel.sections_for("blender")]
    d = _panel(session)
    assert "tools" not in d.sections and "advanced" in d.sections
    assert d.sections["advanced"].isAncestorOf(d.settings_box)
    # 0.45 (Fen 261210): no "Set where PDAL is…" in Advanced (Ridge finds it by itself); Copy diagnostics says where
    assert not hasattr(d, "pdal_label") and not hasattr(d, "set_pdal")
    assert not [b for b in d.settings_box.findChildren(QPushButton) if "PDAL" in b.text()]
    assert d.pdal_said()


def test_general_has_a_caret_and_is_part_of_the_accordion(session):
    """Fen 261123: the main panel is "General", with a caret, and opening another section closes it
    (as every other section does)."""
    from qgis.gui import QgsCollapsibleGroupBox

    d = _panel(session)
    d.show()  # (a hidden group box doesn't report its caret)
    g = d.sections["general"]
    assert isinstance(g, QgsCollapsibleGroupBox) and g.title() == "General" and not g.isCollapsed()
    assert list(d.sections)[0] == "general"
    # (0.40: a section of General's own tab; 0.58.0: Timeline is Bio's; 0.91.0: Context is Views')
    d.sections["team"].setCollapsed(False)  # (0.104.2: Point Clouds is Geo's)
    assert g.isCollapsed()
    g.setCollapsed(False)
    assert d.sections["team"].isCollapsed()
    d.hide()


def test_new_project_defaults_to_the_whole_dem_and_offers_vertical_datums(site_layers):
    """RDG request 261120: Whole DEM is the default working area; the vertical datum is a
    dropdown of the usual datums (still typeable), suggested from the DEM's CRS."""
    from qgis.PyQt.QtWidgets import QComboBox

    from ridge_qgis.dialogs import NewProjectDialog

    dem, _vecs = site_layers
    d = NewProjectDialog(None)
    d.dem.setLayer(dem)
    assert d.extent.currentIndex() == d.WHOLE_DEM and d.extent.currentText() == "Whole DEM"
    r = d.working_extent()
    assert r is not None and r[2] - r[0] == pytest.approx(dem.extent().width())
    box = d.vertical_datum
    assert isinstance(box, QComboBox) and box.isEditable()
    assert [box.itemText(i) for i in range(box.count())][:2] == ["NAVD88", "NGVD29"]
    assert box.currentText() == "NAVD88"  # suggested: the DEM is in a NAD83 system
    box.setCurrentText("Site benchmark 100.00")  # anything else can be typed
    assert d.params().vertical_datum == "Site benchmark 100.00"


def test_tin_boundary_from_a_closed_line(session):
    """RDG question (261119) and request (261120): "Add TIN boundary…" takes a custom edge from a
    layer. Polygons and closed lines become the boundary; open lines are left out and counted."""
    from ridge_qgis.ridge_core import operations, panel, tin
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    s.set_phase("existing")
    oe, on, oh = s.project.origin
    before = GradeSampler(s.project, s.sid).sample([(CX - oe + 30.3, CY - on + 0.3)])[0] + oh
    lines = [[(CX + dx, CY - 40, 941.0), (CX + dx, CY + 40, 941.0)] for dx in (-40, -15, 15, 40)]
    guid = s.add_tin("Edged")
    s.add_tin_inputs(guid, [(_line_layer("Edged lines", lines), None)])
    square = [(CX - 20, CY - 20, 0), (CX + 20, CY - 20, 0), (CX + 20, CY + 20, 0), (CX - 20, CY + 20, 0)]
    edge = _line_layer("Edge", [square + [square[0]], [(CX - 60, CY, 0), (CX + 60, CY, 0)]])
    counts = s.add_tin_boundary(guid, [edge])
    assert counts == {"boundary": 1, "skipped": 1}  # the closed line; the open one is left out
    op = s.project.model.by_guid(guid)
    mine = [e for e in tin.input_elements(s.project, op, s.sid) if tin.role(e) == "boundary"]
    assert len(mine) == 1 and not tin.is_automatic(mine[0])
    assert tin.boundary_polygon(mine[0]).area == pytest.approx(1600.0, rel=1e-6)
    rep = s.refresh()
    assert not operations.info(s.project, op).get("error"), rep
    inside = GradeSampler(s.project, s.sid).sample([(CX - oe + 0.3, CY - on + 0.3)])[0] + oh
    outside = GradeSampler(s.project, s.sid).sample([(CX - oe + 30.3, CY - on + 0.3)])[0] + oh
    assert inside == pytest.approx(941.0, abs=0.01)
    assert outside == pytest.approx(before, abs=0.25)  # beyond the edge: still the starting ground
    # RDG request (0.8.5): the boundary is a dropdown: Automatic, the layer in use, Add or replace…
    view = panel.operation_options(s.project, s.sid, guid)
    f, value = next((f, v) for f, v in view.fields if f.key == "boundary")
    assert [label for _v, label in f.choices] == [
        "Automatic", "Edge", "Draw a boundary…", "Add or replace TIN boundary…"]  # fmt: skip
    assert value == mine[0].GlobalId
    again = s.add_tin_boundary(guid, [edge])  # Add or replace: the new outline replaces the old one
    assert again["boundary"] == 1
    assert len([e for e in tin.input_elements(s.project, op, s.sid) if tin.role(e) == "boundary"]) == 1
    s.set_operation_option(guid, "boundary", tin.BOUNDARY_AUTO)  # back to Automatic
    assert not [e for e in tin.input_elements(s.project, op, s.sid) if tin.role(e) == "boundary"]


def test_cut_and_fill_layers_share_a_group(session):
    """RDG request 261120: the cut and fill layer and its outline sit together in one group."""
    from qgis.core import QgsLayerTreeGroup

    s = session
    _draw_pad(s, 958.0)
    root = QgsProject.instance().layerTreeRoot()
    nodes = [root.findLayer(s.layer(r).id()) for r in ("terrain:cutfill", "terrain:cutfill_outline")]
    group = nodes[0].parent()
    assert isinstance(group, QgsLayerTreeGroup) and nodes[1].parent() is not None
    assert nodes[1].parent().name() == group.name() == "Cut and fill"
    assert group.customProperty(s.PART_GROUP_MARK) == "group:cutfill"
    assert group.parent().customProperty(s.SUBGROUP_MARK) == "group:terrain"
    # layers made by an older Ridge, loose in Terrain + Grading, are gathered on the next load
    loose = nodes[1].clone()
    group.parent().addChildNode(loose)
    group.removeChildNode(nodes[1])
    s.load_layers()
    assert root.findLayer(s.layer("terrain:cutfill_outline").id()).parent().name() == "Cut and fill"
    assert len([g for g in root.findGroups(True) if g.customProperty(s.PART_GROUP_MARK)]) == 1
    # the panel's switch shows them even when the group itself was switched off
    d = _panel(s)
    group = root.findLayer(s.layer("terrain:cutfill").id()).parent()
    group.setItemVisibilityChecked(False)
    d._show_layers(("terrain:cutfill", "terrain:cutfill_outline"), True)
    assert group.itemVisibilityChecked() and d._layer_visible("terrain:cutfill")


def test_panel_reworked_0_8_5(session, tmp_path):
    """RDG requests (0.8.5): icons at the top (New, Open, Save, Save as, Close; Refresh at the right),
    the file name, one status line that opens its details, Phase and State with their icons; in
    Terrain, Show ending ▾ with the contours and property-only toggles, then Advanced, then Terrain
    Operations; every button has hover text; the log is in Advanced."""
    from qgis.PyQt.QtWidgets import QAbstractButton

    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    for b in (d.new_btn, d.open_btn, d.save_btn, d.save_as_btn, d.close_btn, d.refresh_btn,
              d.new_phase_btn, d.new_state_btn, d.promote_btn, d.flatten_btn):  # fmt: skip
        assert b.toolTip() and b.text() == "" or not b.icon().isNull(), b.toolTip()
    assert panel.REFRESH_KEY in d.refresh_btn.toolTip()
    assert d.project_box.findChildren(QAbstractButton)  # (the always-open top has no caret)
    # the status line: click for the details
    d.result("ERROR", "Something went wrong\nwith details")
    t = d.ifc_status.text()  # 0.8.7: the caret first, the state's mark at the end
    assert t.startswith("▸ Something went wrong") and t.endswith("⚠") and not d.status_details.isVisible()
    d.ifc_status.click()
    assert d.status_details.isVisibleTo(d) and "Something went wrong" in d.status_text.text()
    assert "Something went wrong" in d.logview.toPlainText()
    assert d.sections["advanced"].isAncestorOf(d.logview)  # the log lives in Advanced
    # Show starting / Show ending, contours following
    d._terrain("existing")
    assert d.show_combo.currentText() == panel.LABELS["terrain_show_start"]  # (0.29: "Show": Ending or Starting)
    assert d._layer_visible("terrain:existing") and d._layer_visible("contours:existing")
    major, minor = d.contour_rows["major"][0], d.contour_rows["minor"][0]  # (0.31: a row each)
    major.setChecked(False)
    minor.setChecked(False)
    assert not d._layer_visible("contours:existing")
    d._terrain("finished")
    assert d._layer_visible("terrain:finished") and not d._layer_visible("contours:finished")
    major.setChecked(True)
    minor.setChecked(True)
    # Show terrain (Fen 261201): off hides the terrain and its contours, so the analyses show alone
    # (0.35, Fen 261207: it is the checkbox on Terrain's own caret)
    assert d.terrain_on_box.isChecked() and d.terrain_on_box is d.sections["terrain"]
    assert d.terrain_on_box.toolTip() == panel.TIPS["terrain_on"]
    d.terrain_on_box.setChecked(False)
    for role in ("terrain:existing", "contours:existing", "terrain:finished", "contours:finished"):
        assert not d._layer_visible(role), role
    d._terrain("existing")  # switching Start/End leaves them hidden
    assert not d._layer_visible("terrain:existing")
    d.terrain_on_box.setChecked(True)
    d._terrain("finished")
    assert d._layer_visible("terrain:finished") and d._layer_visible("contours:finished")
    # 0.31 (Fen 261205): each row beyond the property or not; shown or not; at its interval
    lyr = s.layer("contours:finished")
    rules = lambda: {r.label(): r for r in lyr.renderer().rootRule().children()}  # noqa: E731
    assert set(rules()) == {"Major contours", "Minor contours"}
    d.contour_rows["minor"][3].setChecked(False)  # minor: only on the property
    assert "intersects" in rules()["Minor contours"].filterExpression()
    assert "intersects" not in rules()["Major contours"].filterExpression()
    d.contour_rows["minor"][3].setChecked(True)
    assert "intersects" not in rules()["Minor contours"].filterExpression()
    d.contour_rows["minor"][0].setChecked(False)
    assert not rules()["Minor contours"].active() and rules()["Major contours"].active()
    d.contour_rows["minor"][0].setChecked(True)
    d.contour_rows["major"][1].setValue(10.0)
    assert s.contours.contour_labels_major_every == 10.0 and "/ 10.0" in rules()["Major contours"].filterExpression()
    d.contour_rows["major"][1].setValue(5.0)
    # every list button and every section control says what it does
    for lst in d.lists.values():
        assert all(b.toolTip() for b in lst.buttons.values())
    for w in (
        d.show_combo,
        *d.contour_rows["major"],
        *d.contour_rows["minor"],
        d.against_combo,
        d.threshold_spin,
        d.threshold_units,
    ):
        assert w.toolTip()


def test_save_as_carries_on_in_the_new_file(session, tmp_path):
    """RDG request (0.8.5): Save IFC as… writes a new file, its DEM still found from there."""
    from ridge_qgis.ridge_core import sources

    s = session
    d = _panel(s)
    new = tmp_path / "elsewhere" / "copy.ifc"
    new.parent.mkdir()
    d.save_as(str(new))
    assert s.project.path == new.resolve() and new.exists()
    assert d.project_label.text().startswith("<b>copy.ifc</b>")
    assert not sources.missing(s.project)  # the DEM is still found, from the new folder
    from ridge_qgis.ridge_core.project import RidgeProject

    q = RidgeProject.open(new)
    assert not sources.missing(q)


def test_save_as_button_and_menu_save(session, tmp_path, monkeypatch):
    """Fen 261210: Save IFC as… did nothing from the panel's button or the Ridge menu. A click hands the
    method Qt's "checked" (False), which Save as took for the file name, so it quietly stopped."""
    from ridge_qgis import dock as dock_mod
    from ridge_qgis import ridge_menu

    s = session
    d = _panel(s)
    new = tmp_path / "from_button.ifc"
    monkeypatch.setattr(dock_mod.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(new), "")))
    d.save_as_btn.click()
    assert new.exists() and s.project.path == new.resolve()
    again = tmp_path / "from_menu.ifc"
    monkeypatch.setattr(dock_mod.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(again), "")))
    ridge_menu._do(d, "save_as")()
    assert again.exists() and s.project.path == again.resolve()


def test_areas_and_linears_0_8_6(session, monkeypatch):
    """RDG requests (0.8.6): pads are Areas; Alignments are new; + offers TIN, Area and Alignment; each
    operation has an id (between Time and Name, and on the map) and a kind icon; choosing one in
    the list selects it on the map; profiles are made and edited from the options."""
    from qgis.core import QgsWkbTypes
    from qgis.PyQt.QtWidgets import QMenu

    from ridge_qgis import dialogs
    from ridge_qgis.ridge_core import grading, panel, profiles
    from ridge_qgis.ridge_core.naming import Names
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    assert s.layer("areas").name() == "Areas" and s.layer("linears").name() == "Alignments"  # (0.41: the shown word)
    assert QgsWkbTypes.hasZ(s.layer("linears").wkbType())  # a Linear's heights are on its vertices
    assert Names.group("group:surveys") == "Point Clouds"
    _draw_pad(s)  # an Area now
    # a Linear drawn with no heights takes the terrain's
    ll = s.layer("linears")
    ll.startEditing()
    lf = QgsFeature(ll.fields())
    x0, y0 = PAD[0] - 10, PAD[1] - 15
    lf.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 60} {y0} 0)"))
    lf["name"] = "Swale"
    ll.addFeature(lf)
    s.save()
    oe, on, oh = s.project.origin
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.tag_of(area) == "A1" and grading.tag_of(lin) == "L1"
    pts = grading.params(lin)["points"]
    ground = GradeSampler(s.project, s.sid).sample(pts[:, :2])
    assert pts[:, 2] == pytest.approx(ground, abs=0.5)
    assert [f["id"] for f in s.layer("areas").getFeatures()] == ["A1"]
    assert s.layer("areas").labelsEnabled() and '"id"' in s.layer("areas").labeling().settings().fieldName
    # moving the Linear's end in plan keeps its heights
    ll = s.layer("linears")
    f = next(ll.getFeatures())
    ll.startEditing()
    ll.changeGeometry(f.id(), QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 70} {y0} 0)"))
    s.save()
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.params(lin)["points"][0, 2] == pytest.approx(pts[0, 2])
    # the panel: + menu, the id column and icons, selecting
    d = _panel(s)
    lst = d.lists["operations"]
    shown = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, *a: shown.extend(a.text() for a in menu.actions()))
    lst.buttons["add"].click()
    assert shown == [
        panel.LABELS["add_tin"],
        panel.LABELS["add_area"],
        panel.LABELS["add_linear"],
        panel.LABELS["add_wall"],  # (0.48, Fen 261211: Retaining wall beside Alignment)
        panel.LABELS["add_target"],
    ]  # fmt: skip (0.8.8: target lines too)
    rows = {lst.tree.topLevelItem(k).text(4): lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())}
    assert set(rows) == {"A1", "L1"} and lst.tree.header().visualIndex(4) == 1
    assert lst.tree.headerItem().text(4) == "ID" and not rows["A1"].icon(1).isNull()
    assert rows["A1"].text(1) == "House pad"  # no "Area: " prefix: the icon says it
    # Fen (0.8.8): a click goes to the layer only; the map's selection is left alone
    lst.tree.setCurrentItem(rows["L1"])
    assert s.layer("linears").selectedFeatureCount() == 0 and s.layer("areas").selectedFeatureCount() == 0
    lst.tree.setCurrentItem(rows["A1"])
    assert s.layer("areas").selectedFeatureCount() == 0
    # (0.34, Fen 261207) a cross-section made in the Cross-sections list and chosen in the options
    xs = d.lists["xsections"].provider
    name = xs.add()
    xs.rename(name, "Gentle")
    xs.set_option("Gentle", "fill_run", 6.0)
    d.lists["operations"].provider.set_option(area.GlobalId, "Profile", "Gentle")
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    assert grading.params(area)["Profile"] == "Gentle" and profiles.get(s.project, "Gentle").fill_run == 6.0
    # 0.33.3 (Fen 261207): the Linear's every vertex a grade point by slope, from its options
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    d.lists["operations"].provider.action(lin.GlobalId, "grade_vertices")
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    assert grading.params(lin)["ZMode"] == "profile"
    # (0.34: the start by elevation)
    assert all("Slope" in it.name for it in s.alignments.station_items(lin.GlobalId)[1:])
    # 0.33.4 (Fen 261207): its vertices, a list under its stations; a vertex's slope typed there
    lin = grading.elements(s.project, grading.LINEAR, s.sid)[0]
    grading.edit(s.project, lin, s.sid, ZMode="keep")
    vx = d.lists["operations"].provider.sublist(lin.GlobalId, "vertices")
    assert [it.tag for it in vx.items()][:2] == ["V1", "V2"]
    vx.set_option("2", "v_slope", 4.0)
    _pump(0.3)  # (its redraw, before this test's panel goes)
    [lin] = grading.elements(s.project, grading.LINEAR, s.sid)
    r = __import__("ridge_qgis.ridge_core.vertexgrade", fromlist=["rows"]).rows(s.project, lin, s.sid)
    assert r[1].slope_in == pytest.approx(4.0)


_LAYERS_PANEL = []


def test_selecting_in_a_list_selects_in_the_layers_panel(session, monkeypatch):
    """RDG report (0.8.6): clicking an operation logged "QgsLayerTreeModel.node2index(): argument 1
    has unexpected type 'QgsVectorLayer'" and selected nothing. With QGIS's own Layers panel."""
    from qgis.core import QgsLayerTreeModel, QgsProject
    from qgis.gui import QgsLayerTreeView
    from qgis.PyQt.QtCore import Qt

    from ridge_qgis.ridge_core import grading

    s = session
    _draw_pad(s)
    s.save()
    if not _LAYERS_PANEL:  # one for the whole run: deleting a layer tree view while QGIS runs crashes it
        model = QgsLayerTreeModel(QgsProject.instance().layerTreeRoot())
        view = QgsLayerTreeView()
        view.setModel(model)
        _LAYERS_PANEL.extend([model, view])
    view = _LAYERS_PANEL[1]

    class Iface:
        def layerTreeView(self):
            return view

    d = _panel(s)
    d.iface = Iface()
    lst = d.lists["operations"]
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    row = next(lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())
               if lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) == area.GlobalId)  # fmt: skip
    from ridge_qgis import panel_qt

    problems = []
    monkeypatch.setattr(panel_qt.ridge_log, "caught", lambda e, doing: problems.append((doing, e)))
    lst.tree.clearSelection()  # the only row is already chosen: choose it again, as a click does
    lst.tree.setCurrentItem(row)
    assert not problems  # nothing went to "Handled problems"
    # Fen (0.8.8): the layer is made current in the Layers panel; the map's selection is left alone
    assert view.currentLayer() == s.layer("areas") and s.layer("areas").selectedFeatureCount() == 0


def test_save_after_blender_saved_without_ifcmerge_offers_keep_mine(session, monkeypatch):
    """RDG report (0.8.6): after Blender saved the file, QGIS's Save stopped with "ifcmerge not
    found; set RIDGE_IFCMERGE". Now: Keep mine / Take theirs / Cancel; Keep mine saves."""
    from qgis.PyQt.QtWidgets import QMessageBox

    from ridge_qgis.ridge_core import merge, plants
    from ridge_qgis.ridge_core.project import RidgeProject

    s = session
    other = merge.open_project(s.project.path)  # Blender
    plants.add_species(other, "Pine")
    merge.save(other)
    plants.add_species(s.project, "Maple")
    s.ifc_dirty = True
    monkeypatch.setenv("RIDGE_IFCMERGE", "/no/such/ifcmerge")
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()) or 0)
    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda box: next(b for b in box.buttons() if b.text() == "Keep mine"))  # fmt: skip
    d = _panel(s)
    d.save()
    _pump(0.5)
    assert shown and "can't be combined" in shown[0]
    names = {t.Name for t in RidgeProject.open(s.project.path).model.by_type("IfcGeographicElementType")}
    assert "Maple" in names  # Keep mine saved
    assert "Pine" in {t.Name for t in RidgeProject.open(s.project.backups()[0]).model.by_type(
        "IfcGeographicElementType")}  # fmt: skip


def test_panel_round_0_8_7(session, monkeypatch):
    """RDG requests (0.8.7): Reload and Export in the top bar; Terrain Analysis under Terrain; a
    drawn Area is listed at once; the eye hides an Area's line; the kind icon edits it; info
    lines are one line with the rest on hover."""
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import grading, panel

    s = session
    d = _panel(s)
    assert panel.TOOLBAR_LEFT == ("new", "open", "reload", "save", "save_as", "flatten", "close")
    assert "flatten" not in panel.STATE_TOOLS and panel.LABELS["flatten"] == "Export…"
    keys = [x.key for x in panel.SECTIONS if not x.parent]  # (the top-level ones: 0.34's Cross-sections is inside)
    assert keys.index("operations") == keys.index("terrain") + 1  # Fen 261122: its own section
    assert keys.index("grading") == keys.index("operations") + 1
    assert not d.status_details.isVisible() and d.ifc_status.text().startswith("▸")
    # an Area drawn in the layer shows in the list straight away (no Refresh)
    lyr = s.layer("areas")
    lyr.startEditing()
    f = QgsFeature(lyr.fields())
    f.setGeometry(QgsGeometry.fromRect(QgsRectangle(PAD[0], PAD[1], PAD[0] + 20, PAD[1] + 20)))
    f["name"] = "Terrace"
    lyr.addFeature(f)
    d._update_pending()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    lst = d.lists["operations"]
    assert lst.current_id() == area.GlobalId and s.layer("areas").isEditable()
    assert not s.pending_edits().get("areas", (0, 0, 0))[0]
    # the eye hides it on the map (but it stays in the layer, so it isn't deleted)
    row = lst.tree.currentItem()
    lst._clicked(row, 2)
    assert not s.line_shown(area.GlobalId)
    from qgis.core import QgsExpressionContextUtils

    assert area.GlobalId in QgsExpressionContextUtils.layerScope(s.layer("areas")).variable("ridge_hidden")
    assert s.layer("areas").featureCount() == 1 and not any(s.pending_edits().get("areas", (0, 0, 0)))
    # the kind icon edits it
    lst._edit(lst.tree.currentItem())
    assert s.layer("areas").isEditable() and s.layer("areas").selectedFeatureCount() == 1
    # info lines: one line, the rest on hover
    lab = panel_qt.OneLine("A long line " * 20)
    lab.resize(120, 20)
    assert lab.wordWrap() is False and lab.toolTip().startswith("A long line") and "…" in QLabel.text(lab)


def test_rail_preview_targets_and_exact_mesh_0_8_8(session):
    """RDG requests (0.8.8): rails drawn without a Refresh (on by default, a toggle), following a
    line as it is reshaped; target lines sides can grade to; graded surfaces built on the rails."""
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_pad(s)  # an Area
    s.save()
    d = _panel(s)  # 0.9.0: the selected operation is previewed (the list chooses its first row)
    prev = s.layer("rail_preview")
    rails = {f["rail"] for f in prev.getFeatures()}
    assert {"BaseEdge", "DaylightLine"} <= rails and prev.readOnly()
    assert "rail_preview" not in s.pending_edits()  # never read as an edit
    n0 = [f.geometry().length() for f in prev.getFeatures() if f["rail"] == "BaseEdge"][0]
    # reshaping the Area: its preview follows before any Refresh
    lyr = s.layer("areas")
    f = next(lyr.getFeatures())
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromRect(QgsRectangle(PAD[0], PAD[1], PAD[0] + 90, PAD[1] + 90)))
    d._update_rail_preview()
    n1 = [g.geometry().length() for g in s.layer("rail_preview").getFeatures() if g["rail"] == "BaseEdge"][0]
    assert n1 != pytest.approx(n0)
    lyr.rollBack()
    # off and on again (0.9.0: Rail Preview Rough / Precise under the list)
    d.set_rail_preview(s.rails.rail_preview_mode)
    # (0.60.2: off, only the overall limit of grading is left, its switch its own)
    assert {g["rail"] for g in s.layer("rail_preview").getFeatures()} <= {"OverallLimit"}
    d.set_rail_preview("precise")
    assert s.layer("rail_preview").featureCount() > 0
    # a target line, drawn in its layer; an Area's sides graded to it
    t = s.layer("targets")
    t.startEditing()
    tf = QgsFeature(t.fields())
    tf.setGeometry(QgsGeometry.fromWkt(f"LINESTRING({PAD[0] - 40} {PAD[1] - 40}, {PAD[0] + 80} {PAD[1] - 40})"))
    t.addFeature(tf)
    s.save()
    [tl] = grading.targets(s.project, s.sid)
    assert [f["id"] for f in s.layer("targets").getFeatures()] == ["G1"]
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    view = s.operation_options(area.GlobalId)
    field = next(f for f, _v in view.fields if f.key == "TargetLine")
    assert (tl.GlobalId, "G1 Target") in field.choices
    s.set_operation_option(area.GlobalId, "Sides", "line")
    s.set_operation_option(area.GlobalId, "TargetLine", tl.GlobalId)
    s.save()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    from ridge_qgis.ridge_core import operations

    assert not operations.info(s.project, area).get("error")
    assert grading.params(area)["Mesh"] == "sharp"


def test_sharp_mesh_tiles_fill_the_terrain_raster_0_9_0(session):
    """Fen (0.8.8): lines across the Areas in QGIS. A Sharp (exact) tile's points are not one per
    DEM cell, so only the points on cell centres (the tile's edge rows) reached the raster."""
    import numpy as np
    from osgeo import gdal

    from ridge_qgis import raster
    from ridge_qgis.ridge_core import grading, survey, terrain

    s = session
    _draw_pad(s)
    s.refresh()
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    assert grading.params(area)["Mesh"] == "sharp"
    new = raster._own(s.project, s.sid)
    assert new
    ref = survey.reference(s.project)
    for el in new.values():
        pts = terrain.read_surface(el).points
        c0, r0, a, _ = raster._grid_of_tile(s.project, el, ref)
        assert np.isfinite(a).mean() > 0.95, (len(pts), a.shape)
    tif = raster.terrain_raster_file(s.project, s.sid, "FINISHED")
    ds = gdal.Open(str(tif))
    assert ds is not None


def _render(layer, rect, size=40):
    from qgis.core import QgsMapRendererSequentialJob, QgsMapSettings
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QColor

    ms = QgsMapSettings()
    ms.setLayers([layer])
    ms.setDestinationCrs(layer.crs())
    ms.setExtent(rect)
    ms.setOutputSize(QSize(size, size))
    ms.setBackgroundColor(QColor(255, 255, 255))
    job = QgsMapRendererSequentialJob(ms)
    job.start()
    job.waitForFinished()
    img = job.renderedImage()
    return img.pixelColor(size // 2, size // 2).getRgb()[:3]


def test_the_eye_hides_an_area_drawn_with_an_older_style_0_9_0(session):
    """Fen (0.8.8): the eye in Terrain Operations didn't show or hide pads. An Areas layer styled
    by Ridge before the eye existed kept that style; the eye now makes it hideable, and the
    style is renewed. Checked by drawing the layer, not only by its settings."""
    from qgis.core import QgsFillSymbol

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import grading

    s = session
    _draw_pad(s)
    lyr = s.layer("areas")
    lyr.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "230,150,60,255"}))  # as 0.8.6 left it
    rect = QgsRectangle(PAD[0] + 20, PAD[1] + 15, PAD[2] - 20, PAD[3] - 15)
    assert _render(lyr, rect) != (255, 255, 255)
    [area] = grading.elements(s.project, grading.AREA, s.sid)
    d = _panel(s)
    d.lists["operations"].provider.set_shown(area.GlobalId, False)
    assert _render(lyr, rect) == (255, 255, 255)
    d.lists["operations"].provider.set_shown(area.GlobalId, True)
    assert _render(lyr, rect) != (255, 255, 255)
    assert styles.StyleBook.tag(styles.style_areas).endswith(":2")


def test_rail_preview_rough_precise_for_the_selected_operations_0_9_0(session):
    """Fen (0.8.8): Rail Preview Rough / Precise under the operations list, for the selected
    operation(s), several with Shift-click; the preview follows a change of settings (it didn't
    follow Sides); clicking in the list goes to the layer; Tab toggles editing on the map."""
    from qgis.PyQt.QtCore import QItemSelectionModel, Qt

    from ridge_qgis.ridge_core import grading

    s = session
    _draw_pad(s)
    pl = s.layer("areas")
    pl.startEditing()
    pf = QgsFeature(pl.fields())
    x, y = PAD[2] + 60, PAD[1]
    pf.setGeometry(QgsGeometry.fromRect(QgsRectangle(x, y, x + 40, y + 40)))
    pf["name"], pf["elevation"], pf["slope"] = "Second pad", 955.0, 0.0
    pl.addFeature(pf)
    s.save()
    d = _panel(s)
    lst = d.lists["operations"]
    assert set(d.rail_buttons) == {"precise"} and d.rail_buttons["precise"].isChecked()  # one toggle (0.9.1)
    a1, a2 = grading.elements(s.project, grading.AREA, s.sid)

    def tags():  # (0.60.2: the overall limit of grading, "All", is there whatever is picked)
        return {f["id"] for f in s.layer("rail_preview").getFeatures()} - {"All"}

    def row(guid):
        return next(lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())
                    if lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) == guid)  # fmt: skip

    lst.tree.setCurrentItem(row(a1.GlobalId))
    assert tags() == {grading.tag_of(a1)}
    lst.tree.selectionModel().select(
        lst.tree.indexFromItem(row(a2.GlobalId)), QItemSelectionModel.SelectionFlag.Select
    )
    assert tags() == {grading.tag_of(a1), grading.tag_of(a2)}  # both, with Shift/Ctrl-click (0.60.2: the limit apart)
    assert s.rails.rail_preview_mode == "precise" and tags()

    def tos(guid):
        tag = grading.tag_of(s.project.model.by_guid(guid))
        return [
            f.geometry()
            for f in s.layer("rail_preview").getFeatures()
            if f["id"] == tag and f["rail"] == "DaylightLine"
        ][0]

    before = tos(a1.GlobalId).area() if tos(a1.GlobalId).isGeosValid() else tos(a1.GlobalId).length()
    lst.provider.set_option(a1.GlobalId, "Sides", "fixed")
    lst.provider.set_option(a1.GlobalId, "SideWidth", 2.0)
    after = tos(a1.GlobalId).length()
    assert after != pytest.approx(before)  # followed the change of Sides
    d.set_rail_preview("precise")  # clicked again: off
    assert s.rails.rail_preview_mode == "off" and not tags()
    # Tab on the map: editing on and off for the current Ridge layer, edits kept
    assert d.toggle_editing(pl) and pl.isEditable()
    assert not d.toggle_editing(pl) and not pl.isEditable()
    assert not d.toggle_editing(s.layer("rail_preview"))  # a preview isn't edited


def test_terrain_mode_and_precision_0_9_0(session, monkeypatch, tmp_path):
    """Fen (0.8.8 review): Terrain Mode Draft / Exact at the top of Terrain; under Advanced terrain,
    Terrain Precision with a heading for Draft and for Exact, each zone's tolerance (ft) and mesh
    type and the property buffer; presets; units on every input."""
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))
    from qgis.PyQt.QtWidgets import QMessageBox

    s = session
    _draw_pad(s)
    d = _panel(s)
    d.refresh_ui()
    assert d.mode_combo.currentData() == "exact"
    # (0.79.0, Fen 261216: each zone its own title, so its rows say only what they are; Draft only for the project
    # area: "if Draft mode only applies to the project area, maybe it just needs that one settings")
    label, _f = d.prec_labels[("exact", "property", "buffer")]
    assert label.text() == "Buffer around property line (ft)"
    assert d.prec_labels[("exact", "background", "tolerance")][0].text() == "Tolerance (ft)"
    assert ("draft", "property", "buffer") not in d.prec_labels
    assert d.contour_label.text() == "Contour interval (ft)"
    d.prec_widgets[("draft", "project", "tolerance")].setValue(8.0)
    assert s.precision.terrain_precision()["draft"]["project"]["tolerance"] == 8.0
    d.mode_combo.setCurrentIndex(d.mode_combo.findData("draft"))
    d.set_terrain_mode("draft")
    assert s.precision.terrain_mode() == "draft" and "Draft" in d.mode_combo.toolTip()
    s.refresh()
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No)
    d.flatten()  # warned first, and No stops it
    assert asked and "Draft" in asked[0]
    d._save_preset_named("Quick")
    assert d.preset_combo.findData("Quick") >= 0


def test_draft_is_drawn_coarser_in_qgis_0_9_1(session):
    """Fen (0.9.0): "making the draft tolerances super high did not seem to change the background
    or contours at all in QGIS". In Draft, QGIS now draws and contours the terrain from the DEM
    coarsened to each zone's Draft tolerance."""
    import numpy as np
    from osgeo import gdal

    from ridge_qgis import raster

    s = session
    _grid_ground(s)  # (QGIS draws Draft's ground coarser from the DEM for a Grid; a TIN mesh's is drawn as stored)
    exact = raster.terrain_raster_file(s.project, s.sid, "EXISTING")
    s.precision.set_terrain_mode("draft")
    for z in ("project", "property", "background"):
        s.precision.set_terrain_precision("draft", z, "tolerance", 20.0)
    draft = raster.terrain_raster_file(s.project, s.sid, "EXISTING")
    assert draft != exact and "draft" in str(draft)
    a = gdal.Open(str(exact)).ReadAsArray().astype(float)
    b = gdal.Open(str(draft)).ReadAsArray().astype(float)
    ok = (a > -1e30) & (b > -1e30)
    assert a.shape == b.shape and np.abs(a[ok] - b[ok]).max() > 0.01  # coarser: different heights
    s.precision.set_terrain_mode("exact")
    assert raster.terrain_raster_file(s.project, s.sid, "EXISTING") == exact


def test_closing_qgis_project_during_a_save_waits_for_it_0_9_1(session):
    """Fen (0.9.0): "'NoneType' object has no attribute 'path'" on Save, and the project closed.
    If QGIS's project is cleared while a save runs, Ridge now lets go of its project only after
    the save; and Copy diagnostics stays usable with no project open."""
    s = session
    d = _panel(s)
    d._busy_now = True
    d._project_cleared()
    assert s.project is not None and d._forget_after_task
    d._busy_now = False
    d._set_busy(False)
    assert d.sections["advanced"].isEnabled()
    s.persist()  # still saves


# Each layer style as it was last changed, with its version (0.9.2). A layer keeps the style it was
# given until the style's version goes up, so changing a style without bumping it leaves Fen's
# existing layers with the old one (0.9.0: the eye didn't hide Areas; 0.9.1: the daylight line
# vanished from the rail preview). If this fails: bump the style's version, then update its line.
STYLES = {
    "style_plants": (8, "2b62dd7edb"), "style_plant_canopy": (1, "4adf41a489"), "style_plant_outlines": (1, "a1a93ba1ac"), "style_plant_lines": (1, "fcb282344d"), "style_areas": (2, "cf95b62490"), "style_linears": (4, "172b66d877"),
    "style_targets": (1, "19f5ad18be"), "style_rail_preview": (9, "a2b5b842bd"),
    "style_stations": (2, "52bbfd49f5"), "style_station_labels": (4, "56416984d6"),
    "style_profiles": (2, "1685e19a73"), "style_hardscape": (1, "ff36b47595"),
    "style_retaining_walls": (1, "041818a4b8"), "style_planting_areas": (1, "5f3e449824"),
    "style_ground_rings": (1, "e7718cc3dc"), "style_planting_area_plants": (1, "aa5a578e4c"),
    "style_context": (1, "d6b238649c"), "style_mesh": (1, "056cf5e408"), "style_elevation": (1, "d00b74cd0f"),
    "style_terrain_plain": (1, "5cc7e0db8c"), "style_terrain_raster": (1, "5ff216290b"),
    "style_objects": (1, "1eb3794d5e"), "style_contours": (1, "ba36e09654"), "style_cut_fill": (1, "0da5dc1efb"),
    "style_cut_fill_outline": (1, "2bc9df646e"), "style_slope": (1, "75eddfb7ef"), "style_wetness": (1, "39559ed19b"), "style_wetness_weights": (1, "dabd976c2a"), "style_soil_groups": (1, "968d6ab14c"), "style_panel_lines": (1, "8bffa14d13"), "style_plan_cut": (2, "a57147353c"),
    "style_contours_overlay": (1, "2d55843492"), "style_new_contours": (1, "c74ce387af"),
    "style_breaks": (1, "725bfc53d6"), "style_spots": (1, "13733a1a8a"), "style_problems": (1, "f88a54b13c"),
    "style_problem_lines": (1, "d7a19298e2"), "style_tin_boundary": (1, "b6251ade1d"),
    "style_analysis_area": (1, "9de3eab62e"), "style_analysis_baseline": (1, "fb8c58d276"),
    "style_analysis_sections": (1, "2da23e7e3b"), "style_analysis_bands": (1, "6cc4670fa3"),
    "style_analysis_band_contours": (1, "7cb1ae3145"), "style_analysis_band_net": (1, "f5aca8678f"),
    "style_result_raster": (1, "275b668e5c"), "style_section_lines": (1, "bee2744e1d"),
    "style_soil_units": (1, "0cb0022d12"), "style_test_pits": (1, "a3f66003a6"),
    "style_soil_crossings": (1, "ac6f5b8a9a"), "style_soil_exposed": (1, "988753f3e9"),
    "style_clearings": (1, "a6ebaf1bc5"), "style_buildings": (1, "4897bb9443"),
    "style_cloud_hidden": (1, "0a79f3692d"),  # (0.105.56: a point cloud's hidden areas)
    "style_clearing_limits": (1, "28c10107db"), "style_solar_banana": (2, "edebf957a6"),  # (0.105.15; 0.105.20)
    "style_spot_elevations": (1, "49ebfa8ed6"), "style_seams": (1, "869617dc64"), "style_habitat": (2, "8857ca7ead"),
    "style_wind": (1, "4ae2033d88"), "style_notes": (1, "47a1eb34b9"),  # (0.105.36)
    "style_water": (1, "9a6a888dc7"), "style_water_flow": (1, "1514973a74"), "style_snow": (1, "6de02a4b6c"),
}  # fmt: skip  # fmt: skip


def test_a_changed_style_has_a_new_version_0_9_2():
    import ast
    import hashlib

    from ridge_qgis import styles

    src = open(styles.__file__).read()
    now = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef) and n.name.startswith("style_"):
            body = ast.get_source_segment(src, n)
            now[n.name] = (
                getattr(getattr(styles, n.name), "version", 1),
                hashlib.sha1(body.encode()).hexdigest()[:10],
            )
    changed = [k for k in now if k in STYLES and now[k][1] != STYLES[k][1] and now[k][0] <= STYLES[k][0]]
    assert not changed, (
        f"style changed without a new version: {changed} (bump it; then record {[now[k] for k in changed]})"
    )
    assert set(now) == set(STYLES), f"styles added or removed: record them: {set(now) ^ set(STYLES)}"


def test_with_no_project_open_general_works_and_titles_show_as_written(qgis_app):
    """Fen 261125 (0.17.0 on his Mac): with no project open, General was greyed out, so he couldn't
    make a new project (since 0.11, General is one of the sections, and the sections that need a
    project were all switched off). And "Scripts & Models" showed as "Scripts_Models": Qt takes a
    title's & as a shortcut marker."""
    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.ridge_core import panel

    d = RidgeDock(iface=None)
    d.refresh_ui()
    assert d.session is None or d.session.project is None
    assert d.sections["general"].isEnabled() and d.new_btn.isEnabled()
    assert d.sections["advanced"].isEnabled()
    assert not d.sections["terrain"].isEnabled()  # (these need a project)
    for sec in panel.sections_for("qgis"):
        box = d.sections[sec.key]
        assert box.title().replace("&&", "&") == sec.title, sec.key
        assert "&" not in box.title().replace("&&", ""), sec.key


def test_info_icons_on_every_title_line_and_generals_icons_at_the_right(qgis_app, monkeypatch):
    """Fen 261125: an i beside each caret (hover: the section's status; a warning sign and a few
    words when something needs doing, instead of notices in the body); General's icons on its own
    title line, at the right, Refresh first and Close last; Planting Areas its own section."""
    from ridge_qgis import dock as dock_mod
    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.ridge_core import landfx_dwg, panel

    monkeypatch.setattr(landfx_dwg, "dwgread_path", lambda: None)
    d = RidgeDock(iface=None)
    d.resize(420, 900)
    d.show()
    d.refresh_ui()
    assert set(d.badges) == {sec.key for sec in panel.sections_for("qgis") if not sec.parent}
    g = d.sections["general"]
    g.setCollapsed(True)
    assert d.badges["general"].isVisible()
    g.setCollapsed(False)
    gb = d.badges["general"]
    assert gb.text().startswith("⚠") and "LibreDWG" in gb.text() and "brew install libredwg" in gb.toolTip()
    assert "planting_areas" in d.sections and "planting_areas" in d.lists
    assert d.badges["planting"].text() == "ⓘ" and "Plants always sit" in d.badges["planting"].toolTip()
    assert not [w for w in d.sections["planting"].findChildren(dock_mod.QLabel) if "Plants always" in w.text()]
    gb.act("copy:brew install libredwg")
    assert dock_mod.QApplication.clipboard().text() == "brew install libredwg"
    # 0.105.32 (Fen 261223: "a second button to copy the windows URL"): the address its Windows zip comes from
    from ridge_qgis.ridge_core import landfx_dwg

    gb.act(f"copy:{landfx_dwg.INSTALL_WINDOWS}")
    assert dock_mod.QApplication.clipboard().text() == "https://github.com/LibreDWG/libredwg/releases"
    d.hide()


def test_the_icons_have_a_bar_of_their_own_above_general(qgis_app, monkeypatch):
    """Fen 261130: the icons on General's title line were still cut off: "maybe there is just a bar
    their height just above the general tab that always stays there ... all left aligned with the
    refresh at the right ... and the saved status minor text to the right of the left buttons"."""
    from ridge_qgis import badges
    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.ridge_core import landfx_dwg, panel

    monkeypatch.setattr(landfx_dwg, "dwgread_path", lambda: None)
    d = RidgeDock(iface=None)
    d.resize(520, 900)
    d.show()
    d.refresh_ui()
    bar, g = d.toolbar_widget, d.sections["general"]
    assert bar.parent() is not g and bar.isVisible()
    assert bar.mapTo(d, bar.rect().bottomLeft()).y() <= g.mapTo(d, g.rect().topLeft()).y()  # above General
    right = (d.undo_btn, d.redo_btn, d.refresh_btn)  # (0.53: Undo and Redo just left of Refresh)
    left = [b for b in bar.buttons if b not in right]
    assert d.undo_btn.x() < d.redo_btn.x() < d.refresh_btn.x()
    assert left[0] is d.hud_btn and left[-1] is d.close_btn
    for b in bar.buttons:
        assert b.iconSize().height() <= badges.ICON_PX and b.height() <= bar.height()  # nothing cut off
    assert d.refresh_btn.x() > max(b.x() for b in left)  # at the right
    assert d.bar_status.x() > d.close_btn.x()  # the status after the icons
    g.setCollapsed(True)
    assert bar.isVisible()
    assert panel.bar_status(panel.status_line(dirty=True)) == "Not saved"
    assert panel.bar_status(panel.status_line(pending={"plants": 2})) == "Refresh needed"
    d.hide()


def test_advanced_shows_the_version_first(qgis_app):
    """Fen 261130: "under Advanced panel could it list the current version of ridge on the top"."""
    from ridge_qgis.dock import QLabel, RidgeDock
    from ridge_qgis.ridge_core import __version__, panel

    d = RidgeDock(iface=None)
    assert panel.section("advanced").rows[0] == "version"
    labs = [w.text() for w in d.sections["advanced"].findChildren(QLabel)]
    assert f"Ridge {__version__}" in labs


def test_layer_order_terrain_bottom_analyses_middle_lines_top(session):
    """Fen 261201: "when I run a cut fill by elevation analysis, it always needs to show up higher in
    the layer than the terrain starting and ending. And ... the Band Contours need to be at the top
    so they show over the cut and fill bands ... Generally it would be terrain rasters at the bottom,
    analysis in the middle, and contours, rails areas/linears, etc at the top". New layers are placed
    so; a project from an earlier version is put in order once (then layers moved by hand stay)."""
    import shapely

    from ridge_qgis.analysis_layers import GROUP_MARK

    s = session
    _draw_pad(s, 958.0)
    oe, on, _ = s.project.origin
    x0, y0, x1, y1 = PAD
    guid = s.analyses.add_analysis("Order", shapely.transform(shapely.box(x0 - 80, y0 - 80, x1 + 80, y1 + 80),
                                                     lambda c: c - [oe, on]))  # fmt: skip
    s.analyses.run_analysis(guid)
    s.slope.slope_on = True
    s.load_layers()
    tg = s._subgroup("group:terrain")

    def names(g):
        return [c.name() for c in g.children()]

    def check():
        order = names(tg)
        ag = next(c for c in tg.children() if c.customProperty(GROUP_MARK) == guid)
        at = order.index(ag.name())
        assert order.index("Areas") < order.index("Contours, Ending") < at, order
        assert at < order.index("Slope Analysis") < order.index("Terrain, Ending") < order.index("Terrain, Starting")
        inner = names(ag)
        assert inner.index("Net by band") < inner.index("Band contours") < inner.index("Cut and fill by band"), inner
        assert [s.node_rank(c) for c in tg.children()] == sorted(s.node_rank(c) for c in tg.children())

    check()
    # as 0.18.10 left it: the analysis at the top, its band contours under its bands
    ag = next(c for c in tg.children() if c.customProperty(GROUP_MARK) == guid)
    tg.insertChildNode(0, ag.clone())
    tg.removeChildNode(ag)
    ag = tg.children()[0]
    bands = next(c for c in ag.children() if c.name() == "Cut and fill by band")
    ag.insertChildNode(0, bands.clone())
    ag.removeChildNode(bands)
    s._find_group().setCustomProperty(s.ORDER_MARK, 0)
    s.load_layers()
    check()
    assert s.layer(f"analysis:{guid}:bands").featureCount() > 0  # (the moved layers still there)
    # put in order once: a layer moved by hand afterwards stays
    first = tg.children()[0]
    tg.insertChildNode(len(tg.children()), first.clone())
    tg.removeChildNode(first)
    moved = names(tg)
    s.load_layers()
    assert names(tg) == moved


def test_cut_and_fill_by_elevation_is_its_own_section(session):
    """Fen 261203 (after 0.23): "the cut and fill and cut fill by elevation got put into one menu. IT should be
    out next to the other main ones". Cut and Fill by Elevation sits in Terrain Analysis beside Cut and Fill
    Analysis, not inside it."""
    d = _panel(session)
    box, cf = d.analyses_box, d.cutfill_box
    assert box.parentWidget() is cf.parentWidget() and not cf.isAncestorOf(box)
    assert box.title() == "Cut and Fill by Elevation"


# ---- 0.23.2 (review of 0.23.1 and Fen 261204) ----


def test_qgis_save_leaves_both_files_saved(session, tmp_path):
    """Fen 261204: Cmd+S saved, but the QGIS title kept its asterisk until Save was clicked again.
    Saving the IFC (and noting layer styles) changes the QGIS project just after QGIS wrote it.
    QGIS's own save now ends with both files written and the project clean, without a second
    IFC save."""
    s = session
    d = _panel(s)
    prj = QgsProject.instance()
    qgz = tmp_path / "site.qgz"
    prj.setFileName(str(qgz))
    assert prj.write()
    lyr = s.layer("plants")
    f = _feat(lyr, species="Pine")
    pt = f.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 7, pt.y())))
    saves = []
    real = s.persist
    s.persist = lambda *a, **k: (saves.append(1), real(*a, **k))[1]
    try:
        before = os.path.getmtime(s.path)
        prj.setDirty(True)
        assert prj.write()  # QGIS's own Save: projectSaved, so Ridge saves the IFC too
        d._qgis_project_saved() if not saves else None  # (no iface in a test: the panel isn't wired to the signal)
        assert saves == [1] and os.path.getmtime(s.path) >= before
        assert not s.ifc_dirty and not s.pending_edits()
        assert not prj.isDirty()  # no asterisk left
        assert qgz.exists()
        prj.setDirty(True)  # nothing of Ridge's changed this time: the project alone is saved, no IFC save
        d._qgis_project_saved()
        assert saves == [1] and not prj.isDirty()
        # 0.42 (Fen 261209: "the QGIS file still shows with a * and I cant tell if it saved?"): Ridge's own
        # tidying just after the save marks the project changed again; settled, and said in the panel
        said = []
        d.result = lambda kind, text: said.append(text)
        prj.setDirty(True)
        d._qgis_project_saved()
        assert any(t.startswith("IFC and QGIS project saved ") for t in said)
        prj.setDirty(True)  # (as Ridge's redraw after the save does)
        d._settle_qgis_project()
        assert not prj.isDirty() and saves == [1] and len(said) == 2
        prj.setDirty(True)
        s.ifc_dirty = True  # a real change meanwhile: the asterisk is true, nothing is written
        d._settle_qgis_project()
        assert prj.isDirty()
        s.ifc_dirty = False
        prj.setDirty(False)
    finally:
        s.persist = real
        prj.setFileName("")


def test_the_second_write_of_the_qgis_project_goes_through_qgis_own_save(session, tmp_path):
    """Fen 261208: "The project file on the disk has been modified externally..." came up again and again
    on a brand new project nobody else had open. Since 0.23.2 Ridge wrote the QGIS project itself once the
    IFC was saved, which happens a moment after QGIS's own Save has finished and noted the file's time: at
    the next Save QGIS found a newer file than the one it wrote. That later write is now QGIS's own Save
    (which notes the time); only a write made while QGIS's Save is still running is Ridge's own."""
    s = session
    d = _panel(s)
    prj = QgsProject.instance()
    prj.setFileName(str(tmp_path / "site.qgz"))
    assert prj.write()
    asked, written = [], []

    class _Action:
        def trigger(self):
            asked.append(1)
            prj.write()

    class _Iface:
        def actionSaveProject(self):
            return _Action()

    real_iface, d.iface = d.iface, _Iface()
    real_write = prj.write
    try:
        # later (the IFC was saved in the background): QGIS's own Save does it
        prj.setDirty(True)
        d._write_qgis_project()
        assert asked == [1] and not prj.isDirty() and not d._resaving
        # nothing to write: nothing asked
        d._write_qgis_project()
        assert asked == [1]
        # while QGIS's Save is running (nothing of Ridge's to save first): written at once, inside it
        prj.setDirty(True)
        s.ifc_dirty = s.view_dirty = False
        d._qgis_project_saved()
        assert asked == [1] and not prj.isDirty()
    finally:
        d.iface = real_iface
        prj.setFileName("")
    del written, real_write


def test_a_section_switched_off_is_off_altogether_in_qgis(session):
    """Fen 261208: "Kill switch, should totally turn it off, so it wouldnt appear in the hud numbers. Yes
    terrain operations off should show the ungraded ground": the session is told which sections are off
    (the HUD leaves them out), and Terrain Operations off shows the starting terrain, on again the one
    shown before."""
    s = session
    d = _panel(s)
    d.refresh_ui()
    boxes = d._switch_boxes
    d.sections["grading"].setChecked(True)  # (0.42: Terrain Analysis is off at first; on, for this test)
    assert not s.readout.sections_off
    boxes["hardscape"].setChecked(False)
    assert s.readout.section_off("hardscape")
    boxes["hardscape"].setChecked(True)
    assert not s.readout.sections_off
    d._terrain("finished")
    assert d._layer_visible("terrain:finished") and d.show_combo.currentData() == "finished"
    boxes["operations"].setChecked(False)
    try:
        assert s.readout.section_off("operations") and d.show_combo.currentData() == "existing"
        assert d._layer_visible("terrain:existing") and not d._layer_visible("terrain:finished")
        s.load_layers()
        d.apply_section_switches()
        assert d._layer_visible("terrain:existing") and not d._layer_visible("terrain:finished")
    finally:
        boxes["operations"].setChecked(True)
    assert d.show_combo.currentData() == "finished"
    assert d._layer_visible("terrain:finished") and not d._layer_visible("terrain:existing")


def test_the_profile_preview_under_a_cross_sections_pieces_in_qgis(session):
    """Fen 261207: a "profile preview" caret under Pieces: the selected cross-section drawn in 2D on a grid;
    261208: in QGIS's panel, small or large."""
    from qgis.PyQt.QtCore import QSettings
    from qgis.PyQt.QtWidgets import QComboBox, QWidget

    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    QSettings().remove(panel_qt.PREVIEW_SIZE)
    lst = d.lists["xsections"]
    lst.refresh()
    lst.select_id("Crown 6', 2%")
    boxes = [b for b in lst.findChildren(QWidget, "ridge_section_xsection_preview") if b.isVisibleTo(lst)]
    assert len(boxes) == 1 and boxes[0].title() == panel.LABELS["xsection_preview"]
    pic = boxes[0].findChild(QLabel, "ridge_xsection_preview")
    px = panel_qt.PREVIEW_PX
    assert pic.pixmap() is not None and pic.pixmap().width() == px["small"] == pic.pixmap().height()
    img = pic.pixmap().toImage()
    seen = {img.pixelColor(x, y).name() for x in range(0, px["small"], 3) for y in range(0, px["small"], 3)}
    assert len(seen) > 4  # (the grid, the base, the dashed slopes: a drawing, not a blank)
    size = boxes[0].findChild(QComboBox, "ridge_xsection_preview_size")
    assert [size.itemText(k) for k in range(size.count())] == ["Small", "Large"]
    size.setCurrentIndex(1)
    size.activated.emit(1)
    assert pic.pixmap().width() == px["large"] and s.xsections.xsection_preview_size == "large"
    lst.select_id("Swale 2' bottom, 1' deep, 1:3")  # (another one: its own picture, the size kept)
    pic2 = [p for p in lst.findChildren(QLabel, "ridge_xsection_preview") if p.isVisibleTo(lst)][-1]
    assert pic2 is not pic and pic2.pixmap().width() == px["large"]
    QSettings().remove(panel_qt.PREVIEW_SIZE)


def test_a_new_project_starts_in_draft_with_sections_and_by_elevation_off(site_layers, tmp_path, monkeypatch):
    """Fen 261208: "Can the Section view be turned totally off by default", "Can the Terrain be set to Draft
    by default", "Cut and Fill By Elevation is another one that should be off by default"."""
    from ridge_qgis.ridge_core import panel
    from ridge_qgis.ridge_core.intake import newproject
    from ridge_qgis.session import NewProjectParams, RidgeSession

    monkeypatch.setattr(newproject, "NEW_PROJECT_MODE", "draft")  # (Ridge's own; the other tests run on Exact)
    dem, vecs = site_layers
    vecs.pop("Plants")
    s = RidgeSession(log=lambda *a: None)
    ext = (E(668) - 150, N(563) - 150, E(945) + 150, N(862) + 150)
    s.create(NewProjectParams(name="New", path=str(tmp_path / "new.ifc"), dem_path=dem.source(), crs=dem.crs(),
                              extent=ext, tile_size=100.0, survey_date="2023-04-15",
                              context_layers=list(vecs.values())))  # fmt: skip
    try:
        assert s.precision.terrain_mode() == "draft" and not s.analyses.analyses_on
        d = _panel(s)
        d.refresh_ui()
        box = d.sections["sections"]
        assert not s.sections.sections_on and not box.isChecked() and d._switch_boxes["hardscape"].isChecked()
        assert d.lists["sections"].provider.add_middle()  # a section added: its switch comes on (its line is seen)
        assert s.sections.sections_on and box.isChecked() and d._layer_visible("section_lines")
        del panel
    finally:
        s.close()


def test_refresh_reloads_layers_only_when_something_changed(session):
    """Review of 0.23.1 (261204): on Site B a Refresh with nothing changed took 14 to 17 s in
    QGIS, rebuilding every layer (the plants alone 6 to 7 s) and the contours. Now nothing is
    reloaded and the panel says so; an edit still reloads."""
    s = session
    d = _panel(s)
    assert isinstance(type(s).ifc_dirty, property)  # (the edit counter, not hidden by a class attribute)
    d.refresh_project()  # (whatever the fixture left to do)
    loads, prepared = [], []
    real_load, real_prep = s._load_layers, s.prepare_display
    s._load_layers = lambda: (loads.append(1), real_load())[1]
    s.prepare_display = lambda *a, **k: (prepared.append(1), real_prep(*a, **k))[1]
    try:
        d.refresh_project()
        assert loads == [] and prepared == [] and s.last_refresh_said.startswith("Nothing changed (")
        assert s.refresh()["terrain"] and loads == []  # (the script path too)
        lyr = s.layer("plants")
        f = _feat(lyr, species="Pine")
        pt = f.geometry().asPoint()
        lyr.startEditing()
        lyr.changeGeometry(f.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 7, pt.y())))
        d.refresh_project()
        assert loads and prepared and "view redrawn" in s.last_refresh_said
    finally:
        s._load_layers, s.prepare_display = real_load, real_prep


def test_the_terrain_coloured_by_its_elevation(session):  # noqa: F811
    """Fen 261204: "a toggle to visualize the terrain by elevation ... continuous, blending cleanly";
    the site's own lowest to highest; its colors under an Advanced caret; off puts the terrain back."""
    from qgis.core import QgsMeshLayer

    from ridge_qgis import styles
    from ridge_qgis.ridge_core import elevation

    s = session
    d = _panel(s)
    layers = [lyr for lyr in (s.layer(r) for r in d.TERRAIN_ROLES) if lyr is not None]
    assert layers and not d.elevation_box.isVisibleTo(d)
    # (0.105.25: the range the colours use: the site's own, within its extent (0.81.0), not the whole raster's. This
    # test compared with the whole raster's and has failed in QGIS 4 since 0.105.19, where the cells can be read)
    low, high = styles.elevation_range(layers, d._site_extent()) or styles.elevation_range(layers)
    assert high > low
    d.elevation_btn.setChecked(True)
    assert s.elevation.elevation_on and all(lyr.customProperty("ridge_elevation") for lyr in layers)

    def items(lyr):
        if isinstance(lyr, QgsMeshLayer):
            return lyr.rendererSettings().scalarSettings(0).colorRampShader().colorRampItemList()
        return lyr.renderer().shader().rasterShaderFunction().colorRampItemList()

    got = items(layers[0])
    assert [round(i.value, 3) for i in got] == [round(z, 3) for z, _c in elevation.ramp(low, high)]
    assert [i.color.name() for i in got] == list(elevation.DEFAULT)
    assert d.elevation_form is not None
    s.elevation.set_elevation_stop(0, "#0000ff")
    d.apply_elevation()
    assert items(layers[0])[0].color.name() == "#0000ff"
    s.elevation.reset_elevation_stops()
    d.refresh_ui()  # (the layers and the panel drawn again: still coloured)
    layers = [lyr for lyr in (s.layer(r) for r in d.TERRAIN_ROLES) if lyr is not None]
    assert all(lyr.customProperty("ridge_elevation") for lyr in layers)
    d.elevation_btn.setChecked(False)
    assert not s.elevation.elevation_on and not any(lyr.customProperty("ridge_elevation") for lyr in layers)


def test_each_section_has_its_own_switch_in_qgis(session):
    """Fen 261207: "A master on and off switch for each" section: off, what it shows is hidden in the Layers panel
    (and stays so after the layers load again); Terrain Analysis's analyses off and back on as they were."""
    from qgis.core import QgsProject

    s = session
    d = _panel(s)
    box = d.sections["planting"]
    assert box.isCheckable() and box.isChecked()
    box.setChecked(False)
    root = QgsProject.instance().layerTreeRoot()
    node = root.findLayer(s.layer("plants").id())
    assert not node.itemVisibilityChecked()
    s.load_layers()
    d._repaint()
    node = root.findLayer(s.layer("plants").id())
    assert not node.itemVisibilityChecked()
    box.setChecked(True)
    assert root.findLayer(s.layer("plants").id()).itemVisibilityChecked()
    d.sections["grading"].setChecked(True)  # (0.42: Terrain Analysis is off at first)
    d.slope_box.setChecked(True)
    d.sections["grading"].setChecked(False)
    assert not d.slope_box.isChecked()
    d.sections["grading"].setChecked(True)
    assert d.slope_box.isChecked()
    d.slope_box.setChecked(False)


def test_the_cross_sections_list_and_its_retaining_walls_in_qgis(session, monkeypatch):
    """0.34 (Fen 261207): a Cross-sections caret in Terrain Operations: a list (+ copies the selected one, the bin
    asks when it is used), its settings and its pieces in order; a wall outlined on the map after Refresh."""
    import numpy as np

    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import grading, profiles, retaining
    from ridge_qgis.ridge_core.sampling import GradeSampler

    s = session
    d = _panel(s)
    assert "xsections" in d.lists
    xs = d.lists["xsections"].provider
    names = [it.name for it in xs.items()]
    assert "Crown 6', 2%" in names
    d.lists["xsections"].select_id("Crown 6', 2%")
    name = xs.add()
    assert name == "Crown 6', 2% copy"
    xs.rename(name, "Walled path")
    pieces = xs.sublist("Walled path", "xsection_pieces")
    shown = []
    from qgis.PyQt.QtWidgets import QMenu

    monkeypatch.setattr(QMenu, "exec", lambda menu, *a: shown.extend(a.text() for a in menu.actions()))
    pieces.add()
    assert shown == ["Swale", "Retaining wall", "Curb", "Shoulder"]
    pieces._add("shoulder")
    pieces._add("wall")
    assert [it.name for it in pieces.items()] == ["Shoulder", "Retaining wall"]
    pieces.move("1", -1)
    assert [it.name for it in pieces.items()] == ["Retaining wall", "Shoulder"]
    pieces.set_option("0", "side", "left")
    pieces.set_option("0", "where", "cut")
    oe, on, _ = s.project.origin
    xy = np.array([[E(800) - oe, N(700) - on], [E(880) - oe, N(700) - on]])
    z = GradeSampler(s.project, s.sid).sample(xy)
    lin = grading.add_linear(s.project, np.column_stack([xy, z - 4.0]), "Cut path", ZMode="keep",
                             profile=profiles.get(s.project, "Walled path"), sid=s.sid)  # fmt: skip
    s.refresh()
    lyr = s.layer("retaining_walls")
    assert lyr is not None and lyr.featureCount() == 1
    assert retaining.walls(s.project, lin, s.sid)[0].height > 2.5
    # the bin: asked first (it is used); no keeps it
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: False)
    xs.remove("Walled path")
    assert "Walled path" in profiles.names(s.project)
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: True)
    xs.remove("Walled path")
    assert "Walled path" not in profiles.names(s.project)
    d.hide()


def test_the_panels_checkboxes_and_switches_are_kept_with_the_qgis_project(session):
    """0.35 (Fen 261207: "each time I open the file, certain things turn on every time even after I turned them
    off"): the sections' switches were read only when the panel was made, and its other checkboxes never kept."""
    from qgis.core import QgsProject

    s = session
    d = _panel(s)
    qp = QgsProject.instance()
    checks = d._kept_checks()
    assert len(checks) >= 4 and d.recovery_check not in checks.values()
    key, box = next((k, b) for k, b in checks.items() if b.isEnabled())
    was = box.isChecked()
    box.setChecked(not was)
    assert qp.readBoolEntry("ridge", f"check/{key}", was)[0] == (not was)  # (written as it is ticked)
    # the project opened later (the panel already there): what it keeps is read then
    qp.writeEntryBool("ridge", f"check/{key}", was)
    qp.writeEntryBool("ridge", "show_planting", False)
    assert d.sections["planting"].isChecked()
    d._project_read()
    assert not d.sections["planting"].isChecked()
    d._repaint()
    assert box.isChecked() == was
    node = qp.layerTreeRoot().findLayer(s.layer("plants").id())
    assert not node.itemVisibilityChecked()
    qp.writeEntryBool("ridge", "show_planting", True)
    d.hide()


def test_a_sections_info_icon_stands_after_its_checkbox_and_title(session):
    """0.35 (Fen 261207, screenshot 1: "adding the check boxes threw off the information icons to the texts
    right"): the icon was placed as if the heading had no checkbox, so it sat on the title's last letters."""
    from ridge_qgis.badges import CARET_PX

    s = session
    d = _panel(s)
    d.show()
    from qgis.PyQt.QtGui import QFontMetrics

    for key in ("operations", "planting"):
        box, badge = d.sections[key], d.badges[key]
        assert box.isCheckable()
        line = next(t for t in d._title_lines if t.box is box)
        line.place()
        f = box.font()
        f.setBold(True)
        text_end = CARET_PX + QFontMetrics(f).horizontalAdvance(box.title())
        assert badge.x() >= text_end + 14  # (room for the checkbox's own width before the title)
    d.hide()


def test_the_dxf_export_and_its_refresh_in_qgis(session, tmp_path):
    """0.41 (Fen 261209): "A DXF ... export, which exports the finished linework for the given phase to a set
    file, and the file path stays so we can 'refresh' it which overwrites the file": two buttons in General,
    the line under them saying where it goes, what was left out in its hover text."""
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis.ridge_core import cadexport, panel

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    d._update_status()
    assert d.cad_export_btn.text() == panel.LABELS["cad_export"] == "Export linework (DXF)…"
    assert (
        d.cad_refresh_btn.text() == "Refresh export" and not d.cad_refresh_btn.isEnabled()
    )  # nothing to refresh yet
    assert d.cad_export_label.text() == "Not exported yet for this phase"
    assert d.sections["exports"].isAncestorOf(d.cad_export_btn)  # (0.56: General › Exports › Linework (DXF))
    out = tmp_path / "drawings" / "site.dxf"
    d.cad_export(path=str(out))
    got = cadexport.read_dxf(out)
    assert got["entities"] and any(name.startswith("L-TOPO-") for name in got["layers"])
    assert d.cad_refresh_btn.isEnabled() and "site.dxf" in d.cad_export_label.text()
    assert "Not drawn by this version yet" in d.cad_export_label.toolTip()
    out.unlink()
    d.cad_export(refresh=True)  # written again to the same file, nothing asked
    assert out.exists() and cadexport.read_dxf(out)["layers"] == got["layers"]


def test_the_office_coordinate_system_box_in_qgis(session, tmp_path):
    """0.43 (Fen 261209: "on Autocad import we'd also have to assign a CRS. As well as the autocad export ...
    I want this perfect not an inch off"): the office's EPSG code typed under the DXF rows; the DXF is then in it,
    the line under the box says how exactly, and the fit Blender needs is kept with the project."""
    from pyproj import Transformer
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis.ridge_core import cadexport, officecrs

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    d._update_status()
    p = s.project
    assert d.sections["exports"].isAncestorOf(d.office_crs_edit)  # (0.56: with the DXF rows, under Exports)
    from qgis.core import QgsCoordinateReferenceSystem
    from qgis.gui import QgsProjectionSelectionWidget

    # 0.44 (Fen 261210: "CAD Coordinate system should have pulldown from the QGIS options"): QGIS's own picker
    assert isinstance(d.office_crs_edit, QgsProjectionSelectionWidget)
    assert not d.office_crs_edit.crs().isValid() and "project's own" in d.office_crs_label.text()
    plain = tmp_path / "plain.dxf"
    d.cad_export(path=str(plain))
    here = next(pt for e in cadexport.read_dxf(plain)["entities"] for pt in e["points"])
    other = 26986 if int(p.epsg) != 26986 else 2249
    d.office_crs_edit.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{other}"))  # (chosen in the picker)
    assert s.office_crs() == str(other) and d.office_crs_edit.crs().authid() == f"EPSG:{other}"
    assert f"EPSG:{other}" in d.office_crs_label.text() and officecrs.fit(p)["epsg"] == other
    out = tmp_path / "office.dxf"
    d.cad_export(path=str(out))
    there = next(pt for e in cadexport.read_dxf(out)["entities"] for pt in e["points"])
    x, y = Transformer.from_crs(int(p.epsg), other, always_xy=True).transform(here[0], here[1])
    assert there[:2] == pytest.approx([x, y], abs=1e-3)
    d._update_status()  # (shown again: no change made by it)
    assert s.office_crs() == str(other)
    d.office_crs_edit.setCrs(QgsCoordinateReferenceSystem())  # "The project's own"
    assert s.office_crs() == "" and officecrs.fit(p) is None


def test_a_point_cloud_in_another_system_is_offered_converted(session, tmp_path, monkeypatch):
    """0.43 (Fen 261209: "the system should be resilient to these issues ... maybe ridge does the reprojection?"):
    adding a cloud in another system asks to convert a copy beside it (PDAL), then adds the copy; No adds nothing
    and says so. The original is not changed."""
    import numpy as np
    import pyproj
    from qgis.PyQt.QtWidgets import QMessageBox

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core" / "tests"))
    from fake_cloudcrs import FakePdal, _cloud
    from ridge_qgis import dialogs, pdal
    from ridge_qgis.ridge_core import pointclouds

    s = session
    d = _panel(s)
    p = s.project
    other = 26986 if int(p.epsg) != 26986 else 2249
    e0, n0 = p.to_map_xy(0.0, 0.0)
    tr = pyproj.Transformer.from_crs(int(p.epsg), other, always_xy=True)
    x, y = tr.transform(np.array([e0, e0 + 50.0]), np.array([n0, n0 + 50.0]))
    src = tmp_path / "scan.las"
    _cloud(src, other, np.column_stack([x, y, [270.0, 275.0]]))
    before = src.read_bytes()

    class Accept:
        def __init__(self, *a, **k):
            from types import SimpleNamespace

            self.date, self.note, self.phase = (SimpleNamespace(text=lambda: "") for _ in range(3))

        def exec(self):
            return True

    monkeypatch.setattr(dialogs, "SurveyDialog", Accept)
    said = []
    d.log = said.append
    fake = FakePdal()
    monkeypatch.setattr(pdal, "tools", lambda log=None: fake)
    answers = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: answers.pop(0)))
    n0_clouds = len(pointclouds.point_clouds(p))
    d._ask_survey_and_add(str(src))
    assert len(pointclouds.point_clouds(p)) == n0_clouds and not fake.runs
    assert any("another coordinate system" in line for line in said)
    answers.append(QMessageBox.StandardButton.Yes)
    d._ask_survey_and_add(str(src))
    clouds = pointclouds.point_clouds(p)
    assert len(clouds) == n0_clouds + 1 and len(fake.runs) == 1
    copy = tmp_path / f"scan_EPSG{int(p.epsg)}.laz"
    assert copy.exists() and src.read_bytes() == before
    assert any(f"EPSG:{other}" in line and "original is not changed" in line for line in said)


def test_the_work_area_in_qgis_is_one_mask_layer(session, tmp_path):
    """0.43 (Fen 261209: "Work area ... under the General tab, below section views, with a toggle"): from a selected
    closed shape; one mask layer at the top of Ridge's group (the world outside it in the background colour);
    nothing done again when it is as it was; switched off or cleared, the mask is gone and nothing else changed."""
    import shapely
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis import work_area
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    p = s.project
    # (0.71.0: Plans beneath Sections, then Work Area)
    assert panel.TAB_SECTIONS["views"].index("work_area") == panel.TAB_SECTIONS["views"].index("sections") + 2
    box = d.sections["work_area"]
    assert box.isCheckable() and not box.isChecked() and box.isAncestorOf(d.lists["work_areas"])
    d._update_status()
    assert "No work area" in d.work_area_label.text()
    layers_before = {lyr.id() for lyr in QgsProject.instance().mapLayers().values()}
    # a property line drawn as a polygon in a layer of its own, selected
    e0, n0 = p.to_map_xy(0.0, 0.0)
    prop = QgsVectorLayer(f"Polygon?crs=EPSG:{p.epsg}", "Property", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(shapely.box(e0 - 80, n0 - 60, e0 + 80, n0 + 60).wkt))
    prop.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(prop)
    prop.selectAll()

    class Iface:
        def activeLayer(self):
            return prop

        def messageBar(self):
            return None

        def mapCanvas(self):
            return None

    d.iface = Iface()
    d.work_area_set()
    assert box.isChecked() and work_area.is_on()
    assert s.workareas.work_area().area == pytest.approx(160 * 120, rel=1e-4)
    masks = work_area.mask_layers()
    assert len(masks) == 1
    group = s._root_group()
    assert group.children()[0].layer() is masks[0]  # (on top of Ridge's layers)
    mask = next(iter(masks[0].getFeatures())).geometry()
    assert not mask.contains(QgsGeometry.fromPointXY(_pt(e0, n0)))  # (the inside left clear)
    assert mask.contains(QgsGeometry.fromPointXY(_pt(e0 + 200, n0)))
    assert "drawn only inside it" in d.work_area_label.text()
    # a reload of the layers: the same mask, not a new one
    first = masks[0].id()
    s.load_layers()
    assert [lyr.id() for lyr in work_area.mask_layers()] == [first]
    box.setChecked(False)
    assert not work_area.mask_layers() and not work_area.is_on()
    assert s.workareas.work_area() is not None  # (kept: switched on again it comes back)
    box.setChecked(True)
    assert len(work_area.mask_layers()) == 1
    d.work_area_clear()
    assert s.workareas.work_area() is None and not work_area.mask_layers()
    box.setChecked(False)
    QgsProject.instance().removeMapLayer(prop.id())
    assert {lyr.id() for lyr in QgsProject.instance().mapLayers().values()} == layers_before


def _pt(x, y):
    from qgis.core import QgsPointXY

    return QgsPointXY(x, y)


def test_cross_sections_in_the_office_library_in_qgis(session, tmp_path, monkeypatch):
    """0.43 (Fen 261209): Save to office, Bring into project, Update from office, in Lib > Cross-sections."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel, plantlibrary, profiles, xsectionlib, xsections

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    monkeypatch.setattr(panel_qt, "ask", lambda *a, **k: True)
    s = session
    d = _panel(s)
    d.show()
    p = s.project
    r = xsections.default(p)
    profiles.save(p, xsections.profile_of(p, "Path 6", r))
    d.refresh_ui()
    lst = d.lists["xsections"]
    lst.provider.action("Path 6", "xsection_push")
    assert "Path 6" in xsectionlib.library().rows
    lib = xsectionlib.library()
    lib.rows["Trail 4"] = dict(lib.rows["Path 6"])
    lib.write()
    d.refresh_ui()
    QApplication.processEvents()
    ids = [lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) for k in range(lst.tree.topLevelItemCount())]
    assert panel.OFFICE_ROW + "Trail 4" in ids
    lst.provider.action(panel.OFFICE_ROW + "Trail 4", "xsection_pull")
    assert profiles.get(p, "Trail 4") is not None and lst.current_id() == "Trail 4"
    lst.provider.remove(panel.OFFICE_ROW + "Path 6")  # (nothing of the project's: said, nothing deleted)
    assert profiles.get(p, "Path 6") is not None


def test_lib_plants_in_qgis(session, tmp_path, monkeypatch):
    """0.43 (Fen 261209: "Lib > Plants: what a species is ... Bio keeps the plants ... with a species pulldown and
    pencil")."""
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import panel, plantlibrary, plants

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))
    monkeypatch.setattr(panel_qt, "ask", lambda *a, **k: True)
    s = session
    d = _panel(s)
    d.show()
    t = next(iter(plants.species_types(s.project).values()))
    d.refresh_ui()
    lst = d.lists["plant_species"]
    assert d.sections["plant_species"].isAncestorOf(lst) and panel.tab_of("plant_species") == "lib"
    # (0.83.0, Fen 261217: "make the list like the Plantings list"): Type ▸ Species, a type's caret opens it
    kind = plants.plant_type(t)
    assert lst.tree.topLevelItemCount() == len(plants.PLANT_TYPES)
    assert lst.provider.toggle(f"type:{kind}")
    lst.refresh()
    assert lst.tree.topLevelItemCount() > len(plants.PLANT_TYPES)
    lst.provider.set_option(t.GlobalId, "MatureHeight", 75.0)
    d.species_changed_only.setChecked(True)
    assert lst.tree.topLevelItemCount() == 2  # (its type, and it)
    d.species_changed_only.setChecked(False)
    assert lst.provider.toggle(f"type:{kind}")  # (closed again: the pencil below opens it)
    lst.refresh()
    lst.provider.action(t.GlobalId, "species_push")
    assert s.library.plant_library().find(plantlibrary.species_name(t)) is not None
    # from Bio: the pencil beside the species comes here with it selected
    assert d.go_lib("plant_species", t.GlobalId) is True
    assert d.tab() == "lib" and lst.current_id() == t.GlobalId


def test_the_ridge_menu_in_qgis(session):
    """0.43 (Fen 261209): the Ridge menu (the same entries as Blender's, ridge_core.panel.MENU), the map's
    right-click entries, the tabs by the mouse."""
    from qgis.PyQt.QtWidgets import QMenu
    from ridge_qgis import ridge_menu
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.show()
    m = ridge_menu.build(d)
    names = [a.objectName() for a in m.actions() if a.objectName()]
    assert names == ["ridge_menu_refresh", "ridge_menu_undo", "ridge_menu_redo"]  # (0.53)
    subs = {a.text(): a.menu() for a in m.actions() if a.menu() is not None}
    assert list(subs) == [h for h, _e in panel.MENU]
    every = [a.objectName()[len("ridge_menu_") :] for sub in subs.values() for a in sub.actions() if a.objectName()]
    assert every == [e for _h, es in panel.MENU for e in es if e != "-"]  # (every entry has its action in QGIS)
    # a tab from the menu
    tab = next(a for a in subs["Go to"].actions() if a.text() == "Bio")
    tab.trigger()
    assert d.tab() == "bio"
    # the map's right-click menu
    cm = QMenu()
    assert ridge_menu.context(d, cm) == len([e for e in panel.CONTEXT_MENU if e != "-"])
    # the tabs by the mouse
    pm = ridge_menu.tabs_by_mouse(d, at=False)
    assert [a.text() for a in pm.actions()] == [label for _k, label in panel.TABS]
    # (0.91.0: each tab a menu of its sections, its first entry the tab itself)
    general = next(a.menu() for a in pm.actions() if a.menu() is not None and a.menu().title() == "General")
    next(a for a in general.actions() if a.text() == "Show General").trigger()
    assert d.tab() == "general"
    # a switch from the menu: Station Labels
    was = s.station_labels_on
    sw = next(a for a in subs["View"].actions() if a.objectName() == "ridge_menu_station_labels")
    sw.trigger()
    assert getattr(d, "station_labels_button", None) is None or s.station_labels_on != was


def test_lib_plants_bin_in_qgis(session, monkeypatch):
    """0.43: Lib › Plants' bin is the plants list's (it asks first)."""
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import plants

    monkeypatch.setattr(panel_qt, "ask", lambda *a, **k: True)
    s = session
    d = _panel(s)
    d.show()
    t = next(iter(plants.species_types(s.project).values()))
    d.lists["plant_species"].provider.remove(t.GlobalId)
    assert t.GlobalId not in {x.GlobalId for x in plants.species_types(s.project).values()}


def test_the_work_areas_mask_on_a_qgis_that_refuses_plain_numbers_for_flags(qgis_app):
    """Fen 261210 (QGIS 4.4.0, macOS): switching the Work Area on said "QgsMapLayer.setFlags(): argument 1 has
    unexpected type 'int'" and drew no mask: there ``flags() & ~Identifiable`` is a plain number. The flag is taken
    off whichever way the QGIS in use takes it."""
    from qgis.core import QgsMapLayer, QgsVectorLayer
    from ridge_qgis import work_area

    class Strict:  # (QGIS 4.4's way: an int refused)
        def __init__(self):
            self.lyr = QgsVectorLayer("Polygon?crs=EPSG:3857", "x", "memory")

        def flags(self):
            return int(getattr(self.lyr.flags(), "value", self.lyr.flags()))

        def setFlags(self, f):  # noqa: N802 (Qt's name)
            if isinstance(f, int) and not isinstance(f, QgsMapLayer.LayerFlag):
                raise TypeError("QgsMapLayer.setFlags(): argument 1 has unexpected type 'int'")
            self.lyr.setFlags(f)

    st = Strict()
    work_area.not_identifiable(st)
    assert not (st.lyr.flags() & QgsMapLayer.LayerFlag.Identifiable)
    plain = QgsVectorLayer("Polygon?crs=EPSG:3857", "y", "memory")
    work_area.not_identifiable(plain)
    assert not (plain.flags() & QgsMapLayer.LayerFlag.Identifiable)


def test_general_shows_phase_and_state_with_their_pulldowns_and_the_dxf_rows(session):
    """Fen 261210 (QGIS 4.4, a screenshot): General showed only the phase and state icons, no label, no pulldown,
    and none of the DXF rows. Each is there and shown, in order: label, pulldown, icons."""
    from qgis.core import Qgis
    from qgis.PyQt.QtWidgets import QApplication

    s = session
    d = _panel(s)
    d.resize(520, 900)
    d.show()
    d.show_tab("general")
    box = d.sections["general"]
    box.setCollapsed(False)
    QApplication.processEvents()
    print("QGIS", Qgis.version())
    # 0.105.31 (Fen 261223): Phases and Design states are closed at first (test_stations.py); opened, their lists show
    from qgis.gui import QgsCollapsibleGroupBox

    for key in ("phases", "states"):
        caret = d.findChild(QgsCollapsibleGroupBox, f"ridge_general_{key}")
        caret.setCollapsed(False)  # (QGIS remembers how a caret was left: another test may have opened it)
    QApplication.processEvents()
    for w in (d.lists["phases"], d.lists["states"]):
        assert w.isVisibleTo(box), w.objectName()
        assert w.width() > 20, (w.objectName(), w.width())
    said = d.general_rows_said()
    assert "phases_list shown" in said and "states_list shown" in said and "cad_export_btn hidden" in said
    # 0.56 (Fen 261212): the DXF rows are under Exports › Linework (DXF), both closed at first; opened, they show
    # (and General closes: one section open at a time)
    ex = d.sections["exports"]
    ex.setCollapsed(False)
    d.cad_export_box.setCollapsed(False)
    QApplication.processEvents()
    for w in (d.cad_export_btn, d.office_crs_edit):
        assert w.isVisibleTo(ex), w.objectName()
        assert w.width() > 20, (w.objectName(), w.width())
    assert not d.phase_combo_general.isVisibleTo(box)  # (0.45: the lists instead; the pulldowns are above the tabs)
    assert "cad_export_btn shown" in d.general_rows_said()


def test_the_rail_preview_and_the_alignment_in_fens_colours(session):
    """Fen 261210: "Solid red for the base rails ... base rail red a slightly thicker line weight". 0.44 (Fen
    261210): "the main alignment ... a dark black line ... and the functional alignment (ie. after fillet, etc) a
    dotted black line ... the rail preview just needs to show the base and daylight rails", the daylight line "can
    just be solid orange"."""
    from qgis.core import QgsVectorLayer
    from ridge_qgis import styles

    from qgis.PyQt.QtCore import Qt

    lyr = QgsVectorLayer("LineString?crs=EPSG:3857&field=rail:string", "rails", "memory")
    styles.style_rail_preview(lyr)
    look = {}
    for c in lyr.renderer().categories():
        sym = c.symbol()
        look[c.value()] = (sym.color().getRgb()[:3], sym.width(), sym.symbolLayer(0).penStyle())
    base, day = look["BaseEdge"], look["DaylightLine"]
    assert "Armature" not in look
    assert base[0][0] > 200 and base[0][1] < 40
    assert day[0][0] > 220 and 120 < day[0][1] < 160  # orange
    assert base[1] > day[1]
    assert base[2] == Qt.PenStyle.SolidLine and day[2] == Qt.PenStyle.SolidLine
    al = QgsVectorLayer("LineString?crs=EPSG:3857&field=id:string&field=name:string", "lin", "memory")
    styles.style_linears(al)
    assert al.renderer().symbol().color().name() == "#000000"
    graded = QgsVectorLayer("LineStringZ?crs=EPSG:3857&field=id:string", "profiles", "memory")
    styles.style_profiles(graded)
    sym = graded.renderer().symbol()
    assert sym.color().name() == "#000000" and sym.symbolLayer(0).penStyle() == Qt.PenStyle.DotLine
    assert sym.width() < al.renderer().symbol().width()


def test_every_alignment_drawn_as_graded_and_the_lines_over_the_hardscape(session):
    """0.44 (Fen 261210): an Alignment as graded (its corners rounded) is drawn for every Alignment, not only those
    with Heights: Profile; "alignment lines and rail previews should come to the top of the display. When the
    hardscape is turned on they're not visible below the hardscape": they are drawn over every other layer, under
    only the work area's mask."""
    from qgis.core import QgsProject
    from ridge_qgis.ridge_core import grading

    s = session
    ll = s.layer("linears")
    ll.startEditing()
    lf = QgsFeature(ll.fields())
    x0, y0 = PAD[0] - 10, PAD[1] - 15
    lf.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({x0} {y0} 0, {x0 + 100} {y0} 0, {x0 + 100} {y0 + 80} 0)"))
    ll.addFeature(lf)
    s.save()
    [el] = grading.elements(s.project, grading.LINEAR, s.sid)
    s.set_operation_option(el.GlobalId, "Fillet", 20.0)
    s.load_layers()
    graded = list(s.layer("profiles").getFeatures())
    assert len(graded) == 1
    g = graded[0].geometry()
    assert g.length() < 180.0 - 1.0  # its corner rounded: shorter than the line as drawn (100 + 80)
    root = QgsProject.instance().layerTreeRoot()
    assert root.hasCustomLayerOrder()
    order = [lyr.id() for lyr in root.customLayerOrder()]
    hard = [lyr.id() for lyr in QgsProject.instance().mapLayers().values() if lyr.name().startswith("Hardscape")]
    for role in ("rail_preview", "linears", "profiles", "stations", "station_labels"):
        lyr = s.layer(role)
        assert lyr is not None and all(order.index(lyr.id()) < order.index(h) for h in hard if h in order), role
        assert order.index(lyr.id()) < order.index(s.layer("terrain:finished").id())


def test_a_work_area_drawn_on_the_map_in_qgis(session):
    """0.43.1 (Fen 261210: "Under work area, can we have an option to make a new one from drawing it too?"): its
    corners clicked, finished with a double-click (fewer than three: nothing, said)."""
    from qgis.gui import QgsMapCanvas
    from ridge_qgis import work_area

    s = session
    d = _panel(s)
    d.show()
    canvas = QgsMapCanvas()

    class Iface:
        def mapCanvas(self):
            return canvas

        def messageBar(self):
            return None

    d.iface = Iface()
    e0, n0 = s.project.to_map_xy(0.0, 0.0)
    tool = d.work_area_draw()
    assert canvas.mapTool() is tool
    tool.click_at(e0, n0)
    tool.click_at(e0 + 50, n0)
    assert not tool.finish()  # (two corners: nothing)
    assert s.workareas.work_area() is None
    tool = d.work_area_draw()
    for x, y in ((e0, n0), (e0 + 50, n0), (e0 + 50, n0 + 40), (e0, n0 + 40)):
        tool.click_at(x, y)
    assert tool.finish()
    # (kept to 4 decimals)
    assert s.workareas.work_area().area == pytest.approx(2000.0, rel=1e-4) and work_area.is_on()
    assert canvas.mapTool() is not tool
    d.work_area_clear()
    d.sections["work_area"].setChecked(False)
    d.iface = None


def test_work_areas_a_list_one_used_at_a_time_in_qgis(session):
    """0.44 (Fen 261210): "under work areas, would like to make them a list ... using our standard list features.
    Obviously only one would be on at a time, so there would be a checkbox next to each that would only allow one
    selection ... a plus sign (giving the options for how to draw (set from selected, draw new, property line) and a
    delete trash can"; "An option under work area should be to make the work area from the property boundary"."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QApplication
    from ridge_qgis import work_area

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    lst = d.lists["work_areas"]
    assert lst.provider.items() == []
    d.work_area_from_property()  # the site's "Estimated Property Boundary" context layer
    [one] = lst.provider.items()
    assert "Property Boundary" in one.name and one.on and work_area.is_on() and work_area.mask_layers()
    first = s.workareas.work_area().area
    import shapely

    s.workareas.add_work_area(shapely.box(-20, -20, 20, 20), "Court")
    d._work_area_made("")
    items = lst.provider.items()
    assert [it.on for it in items] == [False, True] and s.workareas.work_area().area == pytest.approx(1600.0)
    # the first one's tick: it is used, the other's tick goes
    row = next(lst.tree.topLevelItem(k) for k in range(lst.tree.topLevelItemCount())
               if lst.tree.topLevelItem(k).data(1, Qt.ItemDataRole.UserRole) == items[0].id)  # fmt: skip
    row.setCheckState(3, Qt.CheckState.Checked)
    QApplication.processEvents()
    assert [it.on for it in lst.provider.items()] == [True, False] and s.workareas.work_area().area == pytest.approx(
        first
    )
    lst.provider.rename(items[1].id, "Pickleball")
    assert [it.name for it in lst.provider.items()][1] == "Pickleball"
    lst.provider.remove(items[0].id)  # the one used: none is, and the mask goes
    assert s.workareas.work_area() is None and not work_area.mask_layers()
    assert [it.name for it in lst.provider.items()] == ["Pickleball"]


def test_lib_materials_in_qgis(session, tmp_path):
    """0.44 (Fen 261210): Lib › Materials: the list, a material's look (color, pattern, scale), its preview to scale;
    the hardscape filled in its color; + copies the one selected."""
    from qgis.PyQt.QtWidgets import QApplication, QLabel
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.show()
    QApplication.processEvents()
    lst = d.lists["materials"]
    assert panel.tab_of("materials") == "lib" and d.sections["materials"].isAncestorOf(lst)
    names = [it.name for it in lst.provider.items()]
    assert "Pavers" in names
    lst.select_id("Pavers")
    QApplication.processEvents()
    lst._selected_now(sync=False)
    QApplication.processEvents()
    pics = [w for w in lst.findChildren(QLabel) if w.objectName() == "ridge_material_swatch"]
    caps = [w.text() for w in lst.findChildren(QLabel) if w.objectName() == "ridge_material_caption"]
    assert pics and not pics[0].pixmap().isNull() and caps and "one repeat" in caps[0]
    lst.provider.set_option("Pavers", "size", 2.0)
    lst.provider.set_option("Pavers", "color", "#224466")
    from ridge_qgis.ridge_core import materials

    assert materials.look(s.project, "Pavers")["size"] == 2.0
    new = lst.provider.add()
    assert new == "Pavers (copy)" and materials.look(s.project, new)["size"] == 2.0
    d.hide()


def test_a_materials_preview_due_after_the_project_closed_does_nothing(session):
    """0.47 full run: Lib › Materials redraws its preview a moment after a change (a timer); when the project closed
    in that moment, the redraw read the closed project and raised in Qt's event loop, which aborts the process (it
    took down the next test, test_soils_qgis). It now does nothing when no project is open."""
    import sys

    from qgis.PyQt.QtWidgets import QApplication

    s = session
    d = _panel(s)
    lst = d.lists["materials"]
    lst.select_id("Pavers")
    QApplication.processEvents()
    raised = []
    hook, sys.excepthook = sys.excepthook, lambda *a: raised.append(a[1])
    try:
        lst.provider.set_option("Pavers", "size", 3.0)  # (the preview's redraw is due)
        project, s.project = s.project, None  # (closed in that moment)
        for _ in range(5):
            QApplication.processEvents()
    finally:
        sys.excepthook = hook
        s.project = project
    assert not raised, raised


def test_a_context_layer_with_a_column_named_as_ridges_id_is_not_made_again_at_each_refresh(
    session, site_layers, tmp_path
):
    """0.50 (review 261211, Site A' contours): a layer that came with a `ridge_guid` column (it was once
    a Ridge layer) got that column twice, never matched the layer QGIS held, and was made again at every Refresh:
    a new layer, in a new color, and its color written to the IFC each time."""
    from qgis.core import QgsCoordinateTransformContext, QgsField, QgsVectorFileWriter
    from qgis.PyQt.QtCore import QVariant

    s = session
    road = QgsVectorLayer(glob.glob(os.path.join(DATA, "Road*.shp"))[0], "src", "ogr")
    from qgis.core import QgsWkbTypes

    kind = QgsWkbTypes.displayString(road.wkbType())
    mem = QgsVectorLayer(f"{kind}?crs={road.crs().authid()}", "once", "memory")
    mem.dataProvider().addAttributes([QgsField("ridge_guid", QVariant.String), QgsField("name", QVariant.String)])
    mem.updateFields()
    feats = []
    for i, f in enumerate(road.getFeatures()):
        g = QgsFeature(mem.fields())
        g.setGeometry(f.geometry())
        g.setAttributes([f"old{i}", "line"])
        feats.append(g)
    mem.dataProvider().addFeatures(feats)
    assert mem.featureCount() == len(feats)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    out = str(tmp_path / "once.gpkg")
    QgsVectorFileWriter.writeAsVectorFormatV3(mem, out, QgsCoordinateTransformContext(), opts)
    mem = QgsVectorLayer(out, "Once a Ridge layer", "ogr")
    assert mem.isValid() and "ridge_guid" in mem.fields().names()
    assert s.import_layer_as_context(mem) == len(feats) > 0
    n_old = 0
    for el in s.project.model.by_type("IfcAnnotation"):  # as files from before 0.50 hold it
        src = s.project.pset_values(el, "Ridge_Source")
        if src and src.get("Layer") == "Once a Ridge layer":
            schema = {"ridge_guid": "str", **json.loads(src["FieldSchema"])}
            s.project.set_pset(el, "Ridge_Source", {"FieldSchema": json.dumps(schema)})
            n_old += 1
    assert n_old == len(feats)
    s.refresh()
    role = "context:Once a Ridge layer"
    assert role in s.layers, [r for r in s.layers if r.startswith("context:")]
    s.refresh()  # (the layer's own look is written once it exists)
    held = s.layers[role]
    assert s.layer(role).fields().names().count("ridge_guid") == 1
    n = len(list(s.project.model))
    s.load_layers()  # (the layers drawn again, as at a Refresh that changed something)
    s.refresh()
    assert s.layers[role] == held  # the same layer, not a new one
    assert len(list(s.project.model)) == n


def test_a_reload_of_the_layers_keeps_an_edit_refresh_has_not_applied(qgis_app, session):
    """0.56.3 (the review of 0.56, F3). A plant moved on the map, then any panel action that draws the layers
    again before Refresh (adding a TIN, linking a drawing, an option that redraws: some forty of them): the layer
    was rolled back, emptied and filled from the IFC, and the move was gone, the layer out of editing, nothing
    said. A layer with edits waiting is now left as it is until Refresh applies them, and that is said."""
    s = session
    said = []
    s.log = lambda *a: said.append(" ".join(str(x) for x in a))
    lyr = s.layer("plants")
    oak = _feat(lyr, species="Oak")
    pt = oak.geometry().asPoint()
    lyr.startEditing()
    lyr.changeGeometry(oak.id(), QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 20, pt.y() - 5)))
    assert s.pending_edits()["plants"] == (0, 1, 0)
    s.load_layers()  # (what those panel actions call)
    lyr = s.layer("plants")
    now = _feat(lyr, species="Oak").geometry().asPoint()
    assert now.x() == pytest.approx(pt.x() + 20) and now.y() == pytest.approx(pt.y() - 5)  # still moved
    assert lyr.isEditable() and s.pending_edits()["plants"] == (0, 1, 0)  # still waiting for Refresh
    assert any("Plants" in x and "Refresh" in x for x in said), said
    # Refresh applies it, and then the layer is drawn from the IFC as always
    s.apply_edits()
    s.load_layers()
    lyr = s.layer("plants")
    now = _feat(lyr, species="Oak").geometry().asPoint()
    assert now.x() == pytest.approx(pt.x() + 20) and not s.pending_edits()


def test_a_copy_of_a_plant_pasted_on_the_map_is_a_new_plant(qgis_app, session):
    """0.56.3 (the review of 0.56, F4). QGIS's paste and "copy and move feature" copy every attribute, Ridge's id
    with them. The copy, 30 ft from its original, was read as the original moved: nothing was added, the
    original was moved to where the copy lay, and the copy was gone after the redraw. Of two features with one
    id, the one that was there before is the element; the other is a new one."""
    from ridge_qgis.ridge_core import plants

    s = session
    lyr = s.layer("plants")
    oak = _feat(lyr, species="Oak")
    pt = oak.geometry().asPoint()
    count = len([f for f in lyr.getFeatures()])
    lyr.startEditing()
    copy = QgsFeature(lyr.fields())
    copy.setAttributes(oak.attributes())  # (ridge_guid too)
    copy.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(pt.x() + 30, pt.y())))
    lyr.addFeature(copy)
    assert s.pending_edits()["plants"] == (1, 0, 0)  # one added, none changed
    s.apply_edits()
    s.load_layers()
    lyr = s.layer("plants")
    oaks = sorted(round(f.geometry().asPoint().x() - pt.x(), 1) for f in lyr.getFeatures() if f["species"] == "Oak")
    assert oaks == [0.0, 30.0], oaks  # the original where it was, and the new one
    assert len([f for f in lyr.getFeatures()]) == count + 1
    guids = [f["ridge_guid"] for f in lyr.getFeatures()]
    assert len(set(guids)) == len(guids) and plants  # each its own id


def test_feet_or_inches_beside_each_length(qgis_app, session, monkeypatch):
    """0.56.5 (Fen 261213: "for all linear inputs that would be in ft/in, can the units be selectable between feet
    and inches with a pulldown to the right of the input?"; "choice is remembered with the project"). The value
    is stored in feet; with inches chosen it is shown and typed times 12, and the choice is the project's."""
    from qgis.PyQt.QtWidgets import QComboBox, QDoubleSpinBox

    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import inputunits, panel

    s = session
    d = _panel(s)
    view = panel.OptionsView(length="ft")
    f = panel.Field("WallThickness", "Wall thickness", "float", "", 0.1, 20, 0.05, 2, unit="L")
    view.fields = [(f, 0.67)]
    got = []
    form = panel_qt.options_form(view, lambda k, v: got.append((k, v)))
    spin, box = form.findChild(QDoubleSpinBox), form.findChild(QComboBox, "ridge_unit_WallThickness")
    assert box is not None and [box.itemText(i) for i in range(box.count())] == ["ft", "in"]
    assert spin.value() == pytest.approx(0.67) and box.currentText() == "ft"
    errors = []  # (0.58.0: the redraw a unit's choice schedules failed every time; in a test run it aborted QGIS)
    monkeypatch.setattr(sys, "excepthook", lambda *a: errors.append(a[1]))
    box.activated.emit(1)  # inches chosen: kept with the project
    _pump(0.05)
    assert errors == []
    assert inputunits.unit_of(s.project, "WallThickness") == "in" and s.hardscape.input_unit("WallThickness") == "in"
    form = panel_qt.options_form(view, lambda k, v: got.append((k, v)))
    spin = form.findChild(QDoubleSpinBox)
    assert spin.value() == pytest.approx(8.04, abs=0.01) and spin.maximum() == pytest.approx(240.0)
    spin.setValue(9.0)  # 9 inches typed: 0.75 ft stored
    assert got[-1] == ("WallThickness", pytest.approx(0.75))
    s.hardscape.set_input_unit("WallThickness", "ft")
    assert inputunits.unit_of(s.project, "WallThickness") == "ft"
    del d
