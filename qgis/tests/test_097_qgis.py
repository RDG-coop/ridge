"""0.97.0 (Fen 261219) in QGIS."""

import pytest
from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_a_compound_coordinate_system_uses_its_map_projection():
    """Fen 261219: "CRS NAD83(NSRS2007) / Massachusetts Mainland (ftUS) + NAVD88 height (ftUS) has no EPSG code"
    (New Project stopped): a map projection with a height system has no one EPSG code; its map projection's is used."""
    from qgis.core import QgsCoordinateReferenceSystem

    from ridge_qgis import qgis_io

    plain = QgsCoordinateReferenceSystem("EPSG:3586")
    assert plain.isValid() and qgis_io.epsg_of(plain) == 3586
    compound = QgsCoordinateReferenceSystem.fromWkt(
        f'COMPOUNDCRS["{plain.description()} + NAVD88 height (ftUS)",{plain.toWkt()},'
        'VERTCRS["NAVD88 height (ftUS)",VDATUM["North American Vertical Datum 1988"],'
        'CS[vertical,1],AXIS["gravity-related height (H)",up,LENGTHUNIT["US survey foot",0.304800609601219]]]]'
    )
    assert compound.isValid() and not compound.authid().startswith("EPSG:3586")
    assert qgis_io.epsg_of(compound) == 3586
    assert qgis_io.crs_length_unit(compound) == qgis_io.crs_length_unit(plain)  # (US survey feet, both)
    with pytest.raises(ValueError, match="coordinate system"):
        qgis_io.epsg_of(QgsCoordinateReferenceSystem())


def test_the_panel_can_be_made_narrow(session):  # noqa: F811
    """Fen 261219 (QGIS 4.4): "the Ridge menu cannot be resized smaller than this, it needs to be fully resizable":
    neither the dock nor its scroll area asks for its contents' width; what doesn't fit scrolls sideways."""
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QApplication

    from ridge_qgis import dock

    d = _panel(session)
    d.refresh_ui()
    scroll = d.widget()
    assert d.minimumWidth() == dock.MIN_WIDTH and scroll.minimumWidth() == dock.MIN_WIDTH
    assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    d.show()
    d.resize(dock.MIN_WIDTH + 10, 600)
    QApplication.processEvents()
    assert d.width() <= dock.MIN_WIDTH + 10
    d.hide()
