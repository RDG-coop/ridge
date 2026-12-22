"""Section Views in QGIS (0.26, Fen 261204): a section line drawn by two clicks on the map, shown as a
layer with ticks the way it faces, its drawing as a PDF, and its line in the elevation profile."""

from test_session import _panel, _pump, session, site_layers  # noqa: F401 (the fixtures)


def test_a_section_line_drawn_its_layer_its_pdf_and_its_profile(session, monkeypatch):  # noqa: F811
    from qgis.PyQt.QtGui import QDesktopServices
    from ridge_qgis import panel_qt, profile_view
    from ridge_qgis.rect_tool import Line2Tool
    from ridge_qgis.ridge_core.sectionviews import SectionLine

    s = session
    d = _panel(s)
    lst = d.lists["sections"]
    prov = lst.provider
    assert prov.items() == [] and s.layer("section_lines") is None
    # two clicks on the map (the tool's own steps, as the tests of the rectangle do)
    ext = s.layer("terrain:finished").extent()
    cx, cy = ext.center().x(), ext.center().y()
    got = []
    from qgis.gui import QgsMapCanvas

    canvas = QgsMapCanvas()
    tool = Line2Tool(canvas, d, got.append)
    assert tool.click_at(cx - 60, cy) is False
    tool.move_to(cx, cy)
    assert tool.click_at(cx + 60, cy) is True and got == [[(cx - 60, cy), (cx + 60, cy)]]
    guid = prov.add_ends(got[0])
    sec = SectionLine.get(s.project, guid)
    assert abs(sec.length - 120.0) < 0.5 and sec.name == "Section 1"
    assert lst.current_id() == guid
    lyr = s.layer("section_lines")
    (f,) = list(lyr.getFeatures())
    assert f["name"] == "Section 1" and f["facing"] == "left" and not lyr.readOnly()  # (0.59.0: edited here too)
    # ticks at both ends, on the side it faces (drawn west to east, facing left: north)
    assert f.geometry().boundingBox().yMaximum() > cy + 1 and abs(f.geometry().boundingBox().yMinimum() - cy) < 0.01
    prov.action(guid, "section_flip")
    (f,) = list(s.layer("section_lines").getFeatures())
    assert f["facing"] == "right" and f.geometry().boundingBox().yMinimum() < cy - 1
    # its options change it; the eye hides its line
    prov.set_option(guid, "depth", 12.0)
    assert SectionLine.get(s.project, guid).params["depth"] == 12.0
    prov.set_shown(guid, False)
    assert s.layer("section_lines").featureCount() == 0
    prov.set_shown(guid, True)
    # its drawing: a PDF, opened
    opened = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toLocalFile()) or True)
    )
    pdf = prov.open_pdf(guid)
    assert opened == [str(pdf)] and pdf.read_bytes().startswith(b"%PDF") and pdf.stat().st_size > 2000
    # in QGIS's elevation profile: its line, its depth as the tolerance, the terrain under it
    prov.action(guid, "section_profile")
    view = profile_view._OPEN[guid]
    assert isinstance(view, profile_view.SectionProfileView) and view.windowTitle().endswith("Section 1")
    assert abs(view.canvas.profileCurve().length() - 120.0) < 0.5 and view.canvas.tolerance() == 12.0
    assert s.layer("terrain:finished") in view.canvas.layers()
    # drawn again: the same section, a new line
    prov.add_ends([(cx, cy - 30), (cx, cy + 30)], again=guid)
    assert abs(SectionLine.get(s.project, guid).length - 60.0) < 0.5 and len(prov.items()) == 1
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: True)
    prov.remove(guid)
    assert prov.items() == [] and s.layer("section_lines").featureCount() == 0
    _pump(0.05)


def test_the_trimmed_ifc_for_a_site_ar_app(session, tmp_path):  # noqa: F811
    """Augmented Reality (0.26, Fen 261204): the state as a small IFC of what is built. 0.56: under General ›
    Exports › AR."""
    import ifcopenshell
    from qgis.gui import QgsCollapsibleGroupBox

    d = _panel(session)
    box = d.findChild(QgsCollapsibleGroupBox, "ridge_section_ar")
    assert box is not None and box.title() == "AR" and d.sections["exports"].isAncestorOf(box)
    assert not d.sections["advanced"].isAncestorOf(box)
    out = d.export_ar_ifc(str(tmp_path / "site AR.ifc"))
    m = ifcopenshell.open(out)
    assert len(m.by_type("IfcAnnotation")) == 0 and len(m.by_type("IfcMapConversion")) >= 1
    assert any(el.PredefinedType == "TERRAIN" for el in m.by_type("IfcGeographicElement"))
