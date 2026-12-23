"""The HUD's readout in QGIS (0.28, Fen 261205): a checkbox with a caret at the bottom of General;
on, the volumes and carbon of the selected object and of the whole project are written in the bottom
left of the map."""

from test_session import _panel, _pump, session, site_layers  # noqa: F401 (the fixtures)


def test_the_hud_sub_section_and_what_it_writes(session):  # noqa: F811
    from qgis.gui import QgsCollapsibleGroupBox, QgsMapCanvas
    from qgis.PyQt.QtWidgets import QCheckBox, QComboBox
    from ridge_qgis import readout_qt
    from ridge_qgis.ridge_core import assemblies, hardscape

    s = session
    d = _panel(s)
    # the sub-section: the last thing in General, a checkbox with a caret on its title line
    box = d.sections["readout"]
    assert (
        isinstance(box, QgsCollapsibleGroupBox) and box.title() == "HUD" and box.isCheckable() and not box.isChecked()
    )
    # 0.31 (Fen 261205): under Interface, after the Pop-up menu; 0.40 (Fen 261209): Interface is a caret of its
    # own in the General tab, no longer inside General
    from ridge_qgis.ridge_core import panel

    assert not d.sections["general"].isAncestorOf(d.sections["interface"]) and panel.tab_of("readout") == "general"
    inner = d.sections["interface"].layout()  # (0.33: Lines after it, the last)
    # (0.105.26: Draw order after Lines, the last)
    assert inner.itemAt(inner.count() - 1).widget() is d.sections["draw_order"]
    assert inner.itemAt(inner.count() - 2).widget() is d.sections["lines"]
    assert inner.itemAt(inner.count() - 3).widget() is box
    assert box.findChild(QCheckBox, "ridge_readout_selected").isChecked()
    assert box.findChild(QComboBox, "ridge_readout_level").currentData() == "typical"
    assert "Carbon Conscience Dataset by Sasaki" in box.findChild(type(d.team_label), "ridge_readout_source").text()

    assert d.show_readout() == []  # off: nothing written
    box.setChecked(True)
    assert s.readout.readout_on and d.show_readout() == [["Nothing built of layers yet, and no grading"]]

    assemblies.add_starter(s.project)
    hid = s.hardscape.add_hardscape(
        hardscape.AREA, "Terrace", coords=[(0, 0, 0), (20, 0, 0), (20, 10, 0), (0, 10, 0), (0, 0, 0)]
    )
    hid = s.hardscape.set_hardscape_option(hid, "Assembly", assemblies.find(s.project, "Concrete walk").GlobalId)
    # 0.29 (Fen 261205): a small table: the assembly, the selected one's volume and carbon, the project's
    lines = d.show_readout()
    assert lines[0][0] == "Assembly" and lines[1] == ["Concrete walk", "-", "-", "4.9", "1.0 t"]
    d.selected_guid = lambda: hid
    lines = d.show_readout()
    assert lines[1] == ["Concrete walk", "4.9", "1.0 t", "4.9", "1.0 t"] and lines[-1][0] == "Total"
    box.findChild(QCheckBox, "ridge_readout_selected").setChecked(False)
    assert d.show_readout()[0] == ["Assembly", "Project yd³", "Project CO2e"]
    box.findChild(QComboBox, "ridge_readout_level").setCurrentIndex(2)
    assert s.readout.readout_level == "high" and d.show_readout()[1][-1] == "1.5 t"
    box.findChild(QCheckBox, "ridge_readout_selected").setChecked(True)
    lines = d.show_readout()
    # its text size and background, to play with; the pop-up menu (the click tool) under the HUD
    from qgis.PyQt.QtWidgets import QDoubleSpinBox

    box.findChild(QDoubleSpinBox, "ridge_readout_text_size").setValue(18)
    box.findChild(QDoubleSpinBox, "ridge_readout_opacity").setValue(0.5)
    assert s.readout.readout_text_size == 18 and s.readout.readout_opacity == 0.5
    assert "font-size: 18pt" in readout_qt.style(
        s.readout.readout_text_size, s.readout.readout_background, s.readout.readout_opacity
    )
    # (0.91.0, Fen 261217: Click for options under its own caret, no switch: its key starts it)
    assert d.sections["click_options"].title() == "Click for options"
    assert d.hud_btn.toolTip().startswith("Click for options")
    assert d.sections["interface"].findChild(QCheckBox, "ridge_popup_on") is None

    # the label on the map: bottom left, there only while it has something to say
    canvas = QgsMapCanvas()
    canvas.resize(600, 400)
    canvas.show()  # (a widget never shown is sent no resize events)
    _pump(0.05)
    r = readout_qt.Readout(canvas)
    r.show(lines)
    lab = r.label
    assert not lab.isHidden() and "Concrete walk" in lab.text() and "<table" in lab.text() and lab.x() == r.MARGIN
    assert lab.y() + lab.height() == 400 - r.MARGIN
    canvas.resize(600, 300)
    _pump(0.05)
    assert lab.y() + lab.height() == 300 - r.MARGIN  # (it stays in the corner as the map is resized)
    r.show([])
    assert lab.isHidden()
    r.remove()
    box.setChecked(False)
    assert not s.readout.readout_on and d.show_readout() == []
