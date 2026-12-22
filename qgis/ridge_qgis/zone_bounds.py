"""Show boundaries in QGIS (0.81.0, Fen 261217: "an overlay that shows the bounds of the project area and property
that are being used ... "show boundaries"? Defaulted to off"): one line layer at the top of Ridge's group, the project
area as the terrain is tiled (orange) and the property with its buffer (blue) (ridge_core.zones.boundaries). Display
only; whether it is on is kept with the QGIS project ("ridge", "show_boundaries"), as the work area's switch is."""

from __future__ import annotations

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsLineSymbol,
    QgsProject,
    QgsRendererCategory,
    QgsVectorLayer,
)

ROLE = "zone_bounds"
ENTRY = "show_boundaries"
KEY = "ridge_zone_bounds_key"
COLOURS = {"project": "255,115,0,255", "property": "0,140,255,255"}  # (as Blender draws them)


def is_on() -> bool:
    on, _ok = QgsProject.instance().readBoolEntry("ridge", ENTRY, False)
    return bool(on)


def set_on(on: bool) -> None:
    QgsProject.instance().writeEntryBool("ridge", ENTRY, bool(on))


def layers() -> list:
    from .layers import ROLE as ROLE_KEY

    return [lyr for lyr in QgsProject.instance().mapLayers().values() if lyr.customProperty(ROLE_KEY) == ROLE]


def _remove() -> None:
    for lyr in layers():
        QgsProject.instance().removeMapLayer(lyr.id())


def apply(session) -> int:
    """The outlines as the project and the switch have them now. Returns how many are drawn."""
    import shapely

    from .layers import ROLE as ROLE_KEY
    from .ridge_core import zones
    from .work_area import _to_map, not_identifiable

    p = session.project if session is not None else None
    if p is None or not is_on():
        _remove()
        return 0
    bounds = zones.boundaries(p)
    key = f"{p.epsg}|" + repr([(r, shapely.to_wkt(g, rounding_precision=2)) for r, _l, g in bounds])
    have = layers()
    if len(have) == 1 and have[0].customProperty(KEY) == key:
        return len(bounds)
    _remove()
    if not bounds:
        return 0
    lyr = QgsVectorLayer(f"MultiLineString?crs=EPSG:{p.epsg}", "Terrain boundaries", "memory")
    pr = lyr.dataProvider()
    from qgis.PyQt.QtCore import QMetaType

    try:
        fld = QgsField("zone", QMetaType.Type.QString)
    except (AttributeError, TypeError):  # (QGIS 3.34)
        from qgis.PyQt.QtCore import QVariant

        fld = QgsField("zone", QVariant.String)
    pr.addAttributes([fld, QgsField("name", fld.type())])
    lyr.updateFields()
    feats = []
    for role, label, geom in bounds:
        mapped = shapely.transform(geom.boundary, lambda xy: _to_map(p, xy))
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromWkt(mapped.wkt))
        f.setAttributes([role, label])
        feats.append(f)
    pr.addFeatures(feats)
    lyr.updateExtents()
    cats = []
    for role, label, _g in bounds:
        # (0.82.0, Fen 261217: "larger so I can see them better")
        sym = QgsLineSymbol.createSimple({"color": COLOURS.get(role, "0,0,0,255"), "width": "1.4",
                                          "width_unit": "MM", "line_style": "dash"})  # fmt: skip
        cats.append(QgsRendererCategory(role, sym, label))
    lyr.setRenderer(QgsCategorizedSymbolRenderer("zone", cats))
    lyr.setCustomProperty(ROLE_KEY, ROLE)
    lyr.setCustomProperty(KEY, key)
    lyr.setCustomProperty("skipMemoryLayersCheck", 1)
    not_identifiable(lyr)
    QgsProject.instance().addMapLayer(lyr, False)
    try:
        group = session._root_group()
    except Exception:  # noqa: BLE001 (no Ridge group yet: at the top of the map)
        group = QgsProject.instance().layerTreeRoot()
    group.insertLayer(0, lyr)
    return len(bounds)
