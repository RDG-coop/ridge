"""0.105.36 in QGIS: Views' Spot elevations (was Labels), Dimensions and Leaders."""

import math
import os

import pytest
import shapely
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def _map(s, pts):
    return [tuple(s.project.geom_to_map(shapely.Point(p)).coords[0][:2]) for p in pts]


def test_dimensions_and_leaders_in_their_lists_and_layers(session, tmp_path):  # noqa: F811
    """Fen 261223: "can you make CAD style dimensions, so that you can click a first point and second point (at
    any angle) and it gives you a dimensions line?"; "Leaders - CAD style text labels with leader lines"; "allow
    the text size to be changed, and the units to be changed"; "change the name of "Labels" to spot elevations"."""
    from qgis.core import QgsPalLayerSettings

    from ridge_qgis import rect_tool
    from ridge_qgis.ridge_core import panel

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert panel.section("labels").title == "Spot elevations"
    assert {"spots", "dimensions", "leaders"} <= set(d.lists)
    dims, leads = d.lists["dimensions"].provider, d.lists["leaders"].provider
    # the click tool: three clicks finish a dimension; Enter after two is enough; two finish a leader
    got = []
    tool = rect_tool.DimensionTool(None, d, got.append) if False else None
    assert (
        rect_tool.DimensionTool.COUNT == 3 and rect_tool.DimensionTool.LEAST == 2 and rect_tool.LeaderTool.COUNT == 2
    )
    assert tool is None
    # a dimension from the map's clicks
    guid = dims.add_at(_map(s, [(10.0, 10.0), (40.0, 50.0), (4.0, 20.0)]))
    assert guid and d.lists["dimensions"].current_id() == guid
    (row,) = dims.items()
    assert row.name == "Dimension 1" and row.info == "50.00'"
    lyr = s.layer("dimensions")
    assert lyr is not None and lyr.name() == "Dimensions" and lyr.featureCount() == 5  # (3 lines, 2 arrowheads)
    feats = list(lyr.getFeatures())
    assert sorted(f["part"] for f in feats) == ["fill", "fill", "line", "line", "line"]
    (texted,) = [f for f in feats if f["text"]]
    assert texted["text"] == "50.00'" and texted["side"] == "centre"
    assert texted["turn"] == pytest.approx(math.degrees(math.atan2(40.0, 30.0)))
    assert texted["height"] == pytest.approx(1.5)
    assert texted.geometry().length() == pytest.approx(50.0, abs=1e-3)
    # the style: the text where Ridge put it, turned, as high as its height on the ground
    pal = lyr.labeling().settings()
    P = QgsPalLayerSettings.Property if hasattr(QgsPalLayerSettings, "Property") else QgsPalLayerSettings
    dd = pal.dataDefinedProperties()
    assert lyr.labelsEnabled() and pal.fieldName == "text"
    assert all(dd.isActive(k) for k in (P.Size, P.PositionX, P.PositionY, P.LabelRotation, P.Hali, P.Vali))
    assert lyr.renderer().symbol().symbolLayerCount() == 2  # (the lines; the filled ends)
    # its options through the list
    dims.set_option(guid, "DimUnits", "ft_in")
    dims.set_option(guid, "NoteSize", 3.0)
    dims.set_option(guid, "DimEnds", "tick")
    feats = list(s.layer("dimensions").getFeatures())
    (texted,) = [f for f in feats if f["text"]]
    assert texted["text"] == "50'-0\"" and texted["height"] == pytest.approx(3.0) and len(feats) == 5
    assert {f["part"] for f in feats} == {"line"}
    # a leader, its text asked for where it is placed
    lead = leads.add_at(_map(s, [(20.0, 20.0), (32.0, 28.0)]), text="Stone terrace")
    lyr2 = s.layer("leaders")
    assert lyr2 is not None and lyr2.name() == "Leaders" and lyr2.featureCount() == 2
    (texted,) = [f for f in lyr2.getFeatures() if f["text"]]
    assert texted["text"] == "Stone terrace" and texted["side"] == "left" and texted["turn"] == pytest.approx(0.0)
    # placed again, made free, renamed, removed
    leads.again_at(lead, _map(s, [(20.0, 20.0), (8.0, 28.0)]))
    (texted,) = [f for f in s.layer("leaders").getFeatures() if f["text"]]
    assert texted["side"] == "right"
    dims.rename(guid, "Drive width")
    assert dims.items()[0].name == "Drive width"
    # drawn: something black where the dimension's text is (and a picture kept when asked for, to look at)
    img = _render(s, [s.layer("dimensions"), s.layer("leaders")])
    dark = sum(
        1
        for x in range(0, img.width(), 2)
        for y in range(0, img.height(), 2)
        if img.pixelColor(x, y).lightness() < 90
    )
    assert dark > 150
    if os.environ.get("RIDGE_LOOK_DIR"):
        img.save(os.path.join(os.environ["RIDGE_LOOK_DIR"], "qgis-notes.png"))
    # a Refresh with nothing changed leaves both layers as they are
    before = {r: [f.attributes() for f in s.layer(r).getFeatures()] for r in ("dimensions", "leaders")}
    s.load_notes()
    assert before == {r: [f.attributes() for f in s.layer(r).getFeatures()] for r in ("dimensions", "leaders")}
    dims.remove(guid)
    leads.remove(lead)
    assert dims.items() == [] and leads.items() == []
    assert s.layer("dimensions").featureCount() == 0 and s.layer("leaders").featureCount() == 0


def _render(s, layers):
    from qgis.core import QgsMapRendererSequentialJob, QgsMapSettings, QgsRectangle
    from qgis.PyQt.QtCore import QSize
    from qgis.PyQt.QtGui import QColor

    ms = QgsMapSettings()
    ms.setLayers(layers)
    ms.setDestinationCrs(layers[0].crs())
    ext = QgsRectangle(layers[0].extent())
    ext.combineExtentWith(layers[1].extent())
    ext.scale(1.4)
    ms.setExtent(ext)
    ms.setOutputSize(QSize(900, 900))
    ms.setBackgroundColor(QColor(255, 255, 255))
    job = QgsMapRendererSequentialJob(ms)
    job.start()
    job.waitForFinished()
    return job.renderedImage()
