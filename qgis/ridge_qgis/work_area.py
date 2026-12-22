"""The work area in QGIS (0.43, Fen 261209; ridge_core.workarea): display only, drawn in one place.

QGIS can't clip the map canvas to a shape, so the work area is ONE mask layer at the top of Ridge's group: the
world outside the outline filled with the map's background color, and the outline's edge. Everything of Ridge's
under it (terrain, lines, points, context) shows only inside. Nothing is changed in any layer; switched off or
cleared, the mask layer is removed. Whether it is on is kept with the QGIS project ("ridge", "work_area_on"), as
Section Views' switch is.
"""

from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsProject,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

ROLE = "work_area_mask"
ENTRY = "work_area_on"
KEY = "ridge_work_area_key"


def is_on() -> bool:
    on, _ok = QgsProject.instance().readBoolEntry("ridge", ENTRY, False)
    return bool(on)


def set_on(on: bool) -> None:
    QgsProject.instance().writeEntryBool("ridge", ENTRY, bool(on))


def mask_layers() -> list:
    from .layers import ROLE as ROLE_KEY

    return [lyr for lyr in QgsProject.instance().mapLayers().values() if lyr.customProperty(ROLE_KEY) == ROLE]


def _remove() -> int:
    gone = mask_layers()
    for lyr in gone:
        QgsProject.instance().removeMapLayer(lyr.id())
    return len(gone)


def apply(session) -> int:
    """The mask as the project and the switch have it now. Returns 1 when a mask is drawn, 0 when not."""
    import shapely

    from .layers import ROLE as ROLE_KEY
    from .ridge_core import workarea

    p = session.project if session is not None else None
    geom = workarea.outline(p) if (p is not None and is_on()) else None
    if geom is None:
        _remove()
        return 0
    bg = QgsProject.instance().backgroundColor()
    key = f"{p.epsg}|{bg.name()}|{shapely.to_wkt(geom, rounding_precision=4)}"
    have = mask_layers()
    if len(have) == 1 and have[0].customProperty(KEY) == key:
        return 1  # (as it is: nothing done again)
    _remove()
    # (in map coordinates: the outline's points through the project's own conversion)
    mapped = shapely.transform(geom, lambda xy: _to_map(p, xy))
    x0, y0, x1, y1 = mapped.bounds
    far = max(x1 - x0, y1 - y0) * 50.0 + 1.0e5
    outside = shapely.box(x0 - far, y0 - far, x1 + far, y1 + far).difference(mapped)
    lyr = QgsVectorLayer(f"Polygon?crs=EPSG:{p.epsg}", "Work area", "memory")
    pr = lyr.dataProvider()
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(outside.wkt))
    pr.addFeatures([f])
    lyr.updateExtents()
    sym = QgsFillSymbol.createSimple({
        "color": f"{bg.red()},{bg.green()},{bg.blue()},255", "outline_color": "240,140,25,255",
        "outline_width": "0.6", "outline_width_unit": "MM",
    })  # fmt: skip
    lyr.setRenderer(QgsSingleSymbolRenderer(sym))
    lyr.setCustomProperty(ROLE_KEY, ROLE)
    lyr.setCustomProperty(KEY, key)
    lyr.setCustomProperty("skipMemoryLayersCheck", 1)
    not_identifiable(lyr)  # (a click goes through to what is under)
    QgsProject.instance().addMapLayer(lyr, False)
    try:
        group = session._root_group()
    except Exception:  # noqa: BLE001 (no Ridge group yet: at the top of the map)
        group = QgsProject.instance().layerTreeRoot()
    group.insertLayer(0, lyr)
    return 1


def not_identifiable(lyr) -> None:
    """The layer left out of Identify. Fen 261210 (QGIS 4.4): ``flags() & ~Identifiable`` is a plain int there,
    which setFlags refuses; the flag is taken off as a number and given back as QGIS's own flags type."""
    from qgis.core import QgsMapLayer

    flags, ident = lyr.flags(), QgsMapLayer.LayerFlag.Identifiable
    try:
        lyr.setFlags(flags & ~ident)
        return
    except TypeError:
        pass
    value = int(getattr(flags, "value", flags)) & ~int(getattr(ident, "value", ident))
    for kind in (getattr(QgsMapLayer, "LayerFlags", None), QgsMapLayer.LayerFlag):
        if kind is None:
            continue
        try:
            lyr.setFlags(kind(value))
            return
        except (TypeError, ValueError):
            continue
    from .ridge_core import log as ridge_log

    ridge_log.note("The Work Area's mask couldn't be left out of Identify: a click on it identifies the mask")


def _to_map(p, xy):
    import numpy as np

    out = np.empty_like(xy)
    for i, (x, y) in enumerate(xy):
        out[i] = p.to_map_xy(float(x), float(y))
    return out


def set_from_selected(session, iface) -> str:
    """The work area from the selected features of the active vector layer (polygons, or closed lines), in the
    project's coordinate system. Returns what to say; raises ValueError in plain words."""
    local, name = outline_of(session, iface)
    return session.workareas.set_work_area(local, name)


def outline_of(session, iface) -> tuple:
    """The selected features of the active vector layer as one outline (local), and the layer's name (0.71.0: Plans'
    From what is selected too). Raises ValueError in plain words."""
    import shapely
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform

    lyr = iface.activeLayer() if iface is not None else None
    feats = list(lyr.selectedFeatures()) if isinstance(lyr, QgsVectorLayer) else []
    if not feats:
        raise ValueError("Select a closed shape first (the property line, any polygon) in a layer, then + › From "
                         "what is selected")  # fmt: skip
    p = session.project
    tr = QgsCoordinateTransform(lyr.crs(), QgsCoordinateReferenceSystem(f"EPSG:{p.epsg}"), QgsProject.instance())
    parts = []
    for f in feats:
        g = QgsGeometry(f.geometry())
        if g.isNull():
            continue
        g.transform(tr)
        parts.append(shapely.from_wkt(g.asWkt()))
    if not parts:
        raise ValueError("The selected features have no shape")
    mapped = shapely.union_all(parts)
    local = shapely.transform(mapped, lambda xy: _to_local(p, xy))
    return shapely.force_2d(local), lyr.name()


def _to_local(p, xy):
    import numpy as np

    out = np.empty_like(xy)
    for i, (x, y) in enumerate(xy):
        out[i] = p.to_local_xy(float(x), float(y))
    return out
