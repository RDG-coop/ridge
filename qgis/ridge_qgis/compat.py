"""Small shims so one code base runs on QGIS 4 (Qt6) and QGIS 3.34+ (Qt5).

Rule for the rest of the plugin: import Qt only via qgis.PyQt and always use
fully scoped enum names (Qt.AlignmentFlag.AlignLeft), which both support.
Only the few APIs that genuinely differ go through this module.
"""

from qgis.core import QgsField, QgsSymbolLayer

_FIELD_KINDS = {
    "str": ("QString", "String"),
    "int": ("LongLong", "LongLong"),
    "float": ("Double", "Double"),
    "bool": ("Bool", "Bool"),
}


def make_field(name: str, kind: str) -> QgsField:
    """QgsField of kind 'str' | 'int' | 'float' | 'bool'."""
    meta_name, variant_name = _FIELD_KINDS[kind]
    try:
        from qgis.PyQt.QtCore import QMetaType

        return QgsField(name, getattr(QMetaType.Type, meta_name))  # QGIS >= 3.38 / 4
    except TypeError:
        from qgis.PyQt.QtCore import QVariant

        return QgsField(name, getattr(QVariant, variant_name))  # QGIS 3.34


def size_property():
    """The marker-size data-defined property key in this QGIS version."""
    prop = getattr(QgsSymbolLayer, "Property", None)
    if prop is not None and hasattr(prop, "Size"):
        return prop.Size  # QGIS 4
    return QgsSymbolLayer.PropertySize  # QGIS 3


def enabled_property():
    """The symbol-layer "enabled" data-defined property key in this QGIS version."""
    prop = getattr(QgsSymbolLayer, "Property", None)
    if prop is not None and hasattr(prop, "LayerEnabled"):
        return prop.LayerEnabled  # QGIS 4
    return QgsSymbolLayer.PropertyLayerEnabled  # QGIS 3


def label_show_property():
    """The label "show" data-defined property key in this QGIS version."""
    from qgis.core import QgsPalLayerSettings

    prop = getattr(QgsPalLayerSettings, "Property", None)
    if prop is not None and hasattr(prop, "Show"):
        return prop.Show
    return QgsPalLayerSettings.Show


def symbol_property(name: str):
    """A symbol-layer data-defined property key by name ("Name", "FillColor", "StrokeColor")."""
    prop = getattr(QgsSymbolLayer, "Property", None)
    if prop is not None and hasattr(prop, name):
        return getattr(prop, name)  # QGIS 4
    return getattr(QgsSymbolLayer, f"Property{name}")  # QGIS 3


def label_property(name: str):
    """A label data-defined property key by name ("LabelRotation", "OffsetQuad", "Color")."""
    from qgis.core import QgsPalLayerSettings

    prop = getattr(QgsPalLayerSettings, "Property", None)
    if prop is not None and hasattr(prop, name):
        return getattr(prop, name)
    return getattr(QgsPalLayerSettings, name)


def is_null(v) -> bool:
    """True for None or a NULL QVariant."""
    if v is None:
        return True
    is_null_fn = getattr(v, "isNull", None)
    try:
        return bool(is_null_fn()) if callable(is_null_fn) else False
    except TypeError:
        return False


def to_python(v):
    """Attribute value from QGIS to plain Python (None for NULL)."""
    if is_null(v):
        return None
    for attr in ("toPyDateTime", "toPyDate"):
        f = getattr(v, attr, None)
        if callable(f):
            return f().isoformat()
    return v


def geom_from_wkb(wkb: bytes):
    """QgsGeometry from WKB bytes (fromWkb is an instance method)."""
    from qgis.core import QgsGeometry

    g = QgsGeometry()
    g.fromWkb(wkb)
    return g


def _layer_type(name: str):
    """A layer type by name ("PointCloud", "Vector"): Qgis.LayerType (QGIS 3.30+ and 4), else the
    old QgsMapLayerType ("PointCloudLayer", "VectorLayer")."""
    from qgis.core import Qgis

    lt = getattr(Qgis, "LayerType", None)
    if lt is not None and hasattr(lt, name):
        return getattr(lt, name)
    from qgis.core import QgsMapLayerType

    return getattr(QgsMapLayerType, f"{name}Layer")


def is_point_cloud(layer) -> bool:
    return layer.type() == _layer_type("PointCloud")


def is_vector(layer) -> bool:
    return layer.type() == _layer_type("Vector")
