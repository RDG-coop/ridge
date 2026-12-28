"""Default styles. Users can restyle freely: Ridge keeps a layer's style when it rebuilds the
layer, and reapplies its own only when Ridge's style for that layer changes (each style has a
version; RDG report 0.6.6: a new cut/fill style never reached an existing layer)."""

from qgis.core import (
    Qgis,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProperty,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

from .compat import enabled_property, label_show_property, symbol_property
from .ridge_core import log as ridge_log
from .ridge_core.linework import CONTOUR_RGB

CONTOUR_QT = ",".join(str(round(c * 255)) for c in CONTOUR_RGB)  # (0.58.0) every contour's dark brown

STYLE_TAG = "ridge/style"
QGIS_DEFAULT_STYLE = "default"
DEFAULT_STYLE = "Ridge Default"
OVERLAY_STYLE = "Ridge Overlay"


def ensure_default_style(layer) -> str:
    """Ensure `layer` has a `Ridge Default` named style and return its name.

    On a fresh single-style layer (`['default']`), renames `default` to `Ridge Default`.
    If other styles already exist alongside `default`, adds `Ridge Default` from `default`
    so existing user styles and Map Themes stay intact.
    """
    mgr = layer.styleManager() if hasattr(layer, "styleManager") else None
    if mgr is None:
        return DEFAULT_STYLE
    names = mgr.styles()
    if DEFAULT_STYLE in names:
        return DEFAULT_STYLE
    if names == [QGIS_DEFAULT_STYLE] and mgr.renameStyle(QGIS_DEFAULT_STYLE, DEFAULT_STYLE):
        return DEFAULT_STYLE
    base = mgr.style(QGIS_DEFAULT_STYLE) if QGIS_DEFAULT_STYLE in names else None
    if base is not None and mgr.addStyle(DEFAULT_STYLE, base):
        return DEFAULT_STYLE
    if mgr.addStyleFromLayer(DEFAULT_STYLE):
        return DEFAULT_STYLE
    return mgr.currentStyle() or DEFAULT_STYLE


def in_default_style(layer, fn):
    """Run fn while `layer` has Ridge's default named style active, restoring any other
    named style (e.g. 'Ridge Overlay' or a user style) afterwards so it is never overwritten."""
    mgr = layer.styleManager() if hasattr(layer, "styleManager") else None
    if mgr is not None:
        target = ensure_default_style(layer)
        cur = mgr.currentStyle()
        if cur and cur != target and target in mgr.styles():
            mgr.setCurrentStyle(target)
            try:
                return fn()
            finally:
                mgr.setCurrentStyle(cur)
    return fn()


def versioned(n: int):
    """Mark a style function's version: bump it when the style changes, so existing layers
    get the new style once."""

    def deco(fn):
        fn.version = n
        return fn

    return deco


class StyleBook:
    """Applies Ridge's styles and remembers which one (and which version) a layer has."""

    @staticmethod
    def tag(fn) -> str:
        return f"{fn.__name__}:{getattr(fn, 'version', 1)}"

    @classmethod
    def apply(cls, layer, fn):
        ensure_default_style(layer)
        fn(layer)
        label_font(layer)
        layer.setCustomProperty(STYLE_TAG, cls.tag(fn))

    @classmethod
    def is_current(cls, layer, fn) -> bool:
        return layer.customProperty(STYLE_TAG) == cls.tag(fn)

    @classmethod
    def refresh(cls, layer, fn) -> bool:
        """Restyle when Ridge's style changed since it was applied. True if restyled."""
        if cls.is_current(layer, fn):
            mgr = layer.styleManager() if hasattr(layer, "styleManager") else None
            cur = mgr.currentStyle() if mgr is not None else ""
            if not cur or cur in (DEFAULT_STYLE, QGIS_DEFAULT_STYLE):
                label_font(layer)  # (0.105.50: labels Arial; nothing when it is)
            return False
        in_default_style(layer, lambda: cls.apply(layer, fn))
        return True


LABEL_FONT = "Arial"  # 0.105.50 (Fen 261224: "use Open Sans font for all labels ... Or even better Arial")


def label_font(layer) -> bool:
    """Every label of a layer of Ridge's in LABEL_FONT. Returns whether anything changed. Only the family: its
    size, weight and color are as the style, or the person, set them. Never in the way of drawing the layer."""
    try:
        from qgis.core import QgsRuleBasedLabeling

        lab = layer.labeling() if hasattr(layer, "labeling") else None
        if lab is None:
            return False

        def fixed(settings):
            new = QgsPalLayerSettings(settings)
            fmt = new.format()
            font = fmt.font()
            if font.family() == LABEL_FONT:
                return None
            font.setFamily(LABEL_FONT)
            fmt.setFont(font)
            new.setFormat(fmt)
            return new

        if isinstance(lab, QgsVectorLayerSimpleLabeling):
            new = fixed(lab.settings())
            if new is None:
                return False
            layer.setLabeling(QgsVectorLayerSimpleLabeling(new))
            return True
        if isinstance(lab, QgsRuleBasedLabeling):
            root = lab.rootRule().clone()
            changed = False
            for rule in root.descendants():
                if rule.settings() is None:
                    continue
                new = fixed(rule.settings())
                if new is not None:
                    rule.setSettings(new)
                    changed = True
            if changed:
                layer.setLabeling(QgsRuleBasedLabeling(root))
            return changed
    except Exception as e:  # noqa: BLE001 (said: the layer keeps the font it has)
        from .ridge_core import log as ridge_log

        ridge_log.caught(e, "the labels' font")
    return False


def _label(layer, expression, size=8, color="#2f4f3a"):
    s = QgsPalLayerSettings()
    s.fieldName = expression
    s.isExpression = True
    fmt = QgsTextFormat()
    fmt.setSize(size)
    fmt.setColor(QColor(color))
    s.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


# A plant's mark at its middle by its status (Fen 261125: "an empty circle in the middle for
# Existing and a plus sign for New"): QGIS's marker shape names.
# Existing (planted in an earlier phase) a plus, as plans draw existing trees; New a small circle
# (0.22, Fen 261203: "any trees that are from a previous phase should be a plus sign")
STATUS_MARKS = {"Existing": "cross", "New": "circle", "Kill": "cross2", "Remove": "cross2"}
MARK_SIZE = 1.5  # map units (feet): what the middle mark was until 0.29, whatever the plant
# 0.29 (Fen 261205: "the trunks are far too big ... the total canopy width in feet divided by 10, which would
# give the inches, then multiple the inches x2 for the diameter of the trunk circle"): a 30 ft canopy, a 3 in
# trunk, a 6 in mark. Feet over 10 are inches, twice that over 12 are feet again: the canopy's width over 60,
# in any unit. Never smaller than a quarter of the old mark, so a small shrub's can still be seen.
MARK_MIN = MARK_SIZE / 4.0
MARK_SIZE_EXPRESSION = f'max({MARK_MIN}, coalesce("canopy", 0) / 60.0)'  # (0.104.1: the outline's width, a field)


def mark_size(canopy_width: float) -> float:
    """The middle mark's diameter for a canopy this wide (map units), as MARK_SIZE_EXPRESSION works it out."""
    return max(MARK_MIN, float(canopy_width) / 60.0)


STATUS_MARK_COLOURS = {"Kill": "140,90,40", "Remove": "190,40,40"}
PLANT_FILL = {"color": "120,170,90,70", "outline_color": "60,110,50", "outline_width": "0.35"}
PLANT_LINE = {"line_color": "60,110,50", "line_width": "0.25"}


def style_plants(layer):
    """A mark at each plant's middle by its status (a plus Existing, a small circle New, an x Kill or Remove; sized in
    map units from its canopy), labeled with its species and elevation (Plant Labels switches them off). Its plan
    outline and its branches or spokes are drawn by the Plant outlines and Plant lines layers (0.104.1)."""
    from qgis.core import QgsSimpleMarkerSymbolLayer

    mark = QgsSimpleMarkerSymbolLayer.create({"name": "circle", "color": "0,0,0,0", "outline_color": "40,80,35",
                                              "outline_width": "0.3", "size": str(MARK_SIZE)})  # fmt: skip
    # in map units (Fen 261203: "the canopy symbol stays the correct scaled size, but the small circle in
    # the middle changes size, it shouldnt change")
    mark.setSizeUnit(Qgis.RenderUnit.MapUnits)
    mark.setDataDefinedProperty(symbol_property("Size"), QgsProperty.fromExpression(MARK_SIZE_EXPRESSION))
    cases = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in STATUS_MARKS.items())
    mark.setDataDefinedProperty(symbol_property("Name"),
                                QgsProperty.fromExpression(f'CASE "status" {cases} ELSE \'circle\' END'))  # fmt: skip
    colours = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in STATUS_MARK_COLOURS.items())
    stroke = f"CASE \"status\" {colours} ELSE '40,80,35' END"
    mark.setDataDefinedProperty(symbol_property("StrokeColor"), QgsProperty.fromExpression(stroke))
    from qgis.core import QgsSingleSymbolRenderer

    # (a renderer of its own: the layer may be drawn by the office's symbols, by category, 0.105.26)
    layer.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol([mark])))
    _label(layer, "\"species\" || '\\n' || format_number(\"elevation\", 1) || '\\''")


# 0.22: the middle mark in map units, a plus for Existing; 0.21: its plan symbol's lines; 0.18.2: the middle
# marks half as big (Fen 261125)
# 0.29: the middle mark sized from the canopy
# 0.104.1: the outline and lines in their own layers, the mark sized from the canopy field
# 0.105.26: a renderer of its own (the layer may have been drawn by the office's symbols)
style_plants.version = 8


OFFICE_TAG = "ridge/office_symbols"  # on the Plants layer: the office's symbols it is drawn with (their key)


def office_plant_symbols(layer, db, names) -> bool:
    """The Plants layer drawn with the office's own plan symbols (0.105.26, Fen 261222: "Our firm has a styles
    database ... a lot of great parametric tree styles ... these should be able to be scaled so their diameter is
    set by the correct diameter of the tree"): each plant whose `office_symbol` names one is drawn with it, sized in
    map units to its crown (the symbol's largest part as wide as the crown, its other parts in proportion), Ridge's
    status mark over it; a plant with none is drawn as before. db: the office's style database (None: none); names:
    the symbols the plants use. Done again only when either changes. Returns whether the layer was restyled."""
    import os

    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsStyle

    names = sorted(set(names or ()))
    key = f"{db}:{os.path.getmtime(db):.0f}:{','.join(names)}" if db and names and os.path.exists(db) else ""
    if (layer.customProperty(OFFICE_TAG) or "") == key and (key or StyleBook.is_current(layer, style_plants)):
        return False

    def apply_office():
        nonlocal key
        StyleBook.apply(layer, style_plants)  # (Ridge's own: what a plant with no office symbol is drawn with)
        if key:
            style = QgsStyle()
            if not style.load(str(db)):
                ridge_log.note(f"The office's style database could not be read: {db}")
                key = ""
            else:
                plain = layer.renderer().symbol()
                cats = []
                for name in names:
                    sym = style.symbol(name)
                    if sym is None or sym.symbolLayerCount() == 0:
                        continue
                    parts = [sym.symbolLayer(i) for i in range(sym.symbolLayerCount())]
                    big = max((float(p.size()) for p in parts if hasattr(p, "size")), default=0.0) or 1.0
                    for p in parts:
                        if not hasattr(p, "setSizeUnit"):
                            continue
                        p.setSizeUnit(Qgis.RenderUnit.MapUnits)
                        share = float(p.size()) / big
                        size = QgsProperty.fromExpression(f'{share:.6f} * coalesce("canopy", 0)')
                        p.setDataDefinedProperty(symbol_property("Size"), size)
                    sym.appendSymbolLayer(plain.symbolLayer(0).clone())  # (its status: a plus, a circle, an x)
                    cats.append(QgsRendererCategory(name, sym, name))
                if cats:
                    cats.append(QgsRendererCategory("", plain.clone(), "Ridge's own symbol"))
                    layer.setRenderer(QgsCategorizedSymbolRenderer("office_symbol", cats))
                else:
                    key = ""
        layer.setCustomProperty(OFFICE_TAG, key)
        layer.triggerRepaint()

    in_default_style(layer, apply_office)
    return True


CANOPY_FILL = {"color": "120,170,90,45", "outline_color": "45,95,40", "outline_width": "0.6"}


def style_plant_canopy(layer):
    """The canopy's outline (0.105.26): the trees' crowns as one shape, its edge drawn a little heavier than a
    plant's own outline."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(dict(CANOPY_FILL)))
    layer.setReadOnly(True)


style_plant_canopy.version = 1


def style_plant_outlines(layer):
    """Each plant's plan outline (its Complex model's outline seen from above, else a circle its spread wide)."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(dict(PLANT_FILL)))
    layer.setReadOnly(True)


style_plant_outlines.version = 1


def style_plant_lines(layer):
    """Each plant's plan symbol's lines: its branches or spokes (0.21, Fen 261202)."""
    layer.renderer().setSymbol(QgsLineSymbol.createSimple(dict(PLANT_LINE)))
    layer.setReadOnly(True)


style_plant_lines.version = 1


# An Area or a Linear hidden with the eye in Terrain Operations (RDG request 0.8.7): its guid is in
# the layer variable ridge_hidden. Drawing and labels skip it; the feature stays in the layer, so
# Ridge never takes a hidden one for a deleted one.
SHOWN = "NOT array_contains(string_to_array(coalesce(@ridge_hidden, ''), ','), \"ridge_guid\")"


def _hideable(layer):
    for sl in layer.renderer().symbol().symbolLayers():
        sl.setDataDefinedProperty(enabled_property(), QgsProperty.fromExpression(SHOWN))
    lab = layer.labeling()
    if lab is not None:
        s = lab.settings()
        props = s.dataDefinedProperties()
        props.setProperty(label_show_property(), QgsProperty.fromExpression(SHOWN))
        s.setDataDefinedProperties(props)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(s))


def _is_hideable(layer) -> bool:
    sym = layer.renderer().symbol() if hasattr(layer.renderer(), "symbol") else None
    if sym is None:
        return False
    return all(
        sl.dataDefinedProperties().isActive(enabled_property())
        and sl.dataDefinedProperties().property(enabled_property()).expressionString() == SHOWN
        for sl in sym.symbolLayers()
    )


def set_hidden(layer, guids) -> None:
    """Hide these features (by guid) on the map; see SHOWN. A layer styled before the eye
    existed (an 0.8.6 project) is made hideable first (Fen 0.8.8: the eye didn't hide Areas)."""
    from qgis.core import QgsExpressionContextUtils

    if not _is_hideable(layer):
        _hideable(layer)
    QgsExpressionContextUtils.setLayerVariable(layer, "ridge_hidden", ",".join(sorted(guids)))
    layer.triggerRepaint()


def style_areas(layer):
    """Orange fill, labeled with the id, name and elevation (RDG request 0.8.6: the id on the map)."""
    sym = QgsFillSymbol.createSimple(
        {"color": "230,150,60,60", "outline_color": "200,110,30", "outline_width": "0.6"}
    )
    layer.renderer().setSymbol(sym)
    _label(layer, "\"id\" || '  ' || \"name\" || ' ' || format_number(\"elevation\", 1) || '\\''", color="#a05a10")
    _hideable(layer)


style_areas.version = 2  # 0.9.0: layers styled before the eye existed are restyled


def style_linears(layer):
    """The Alignment's line in black (0.43.1, Fen 261210: "Black for the cetnterline of the alignment"), labeled
    with its id and name."""
    sym = QgsLineSymbol.createSimple({"color": "0,0,0", "width": "0.7"})  # (0.44: a dark line, Fen 261210)
    layer.renderer().setSymbol(sym)
    _label(layer, '"id" || \'  \' || "name"', color="#202020")
    _hideable(layer)


style_linears.version = 4  # 0.9.0: see style_areas; 0.43.1: black; 0.44 heavier


def style_targets(layer):
    """A dashed purple line with its id: where sides are graded to (0.8.8)."""
    sym = QgsLineSymbol.createSimple({"color": "130,70,170", "width": "0.6", "line_style": "dash"})
    layer.renderer().setSymbol(sym)
    _label(layer, "\"id\" || '  ' || coalesce(\"name\", '')", color="#5a2d82")


def style_rail_preview(layer):
    """The rail preview (0.8.8): base edges orange and dashed, daylight lines red, side ends thin.
    Any other rail is still drawn (gray): a rail never disappears for want of a color (0.9.1:
    the daylight line, renamed, vanished from layers styled before)."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    from .ridge_core import linework

    def look(rail):  # 0.43.1 (Fen 261210): the rail preview's colours and weights, as Blender draws them
        k = linework.KINDS[linework.RAIL_KINDS[rail]]
        props = {"color": ",".join(str(int(round(c * 255))) for c in k.rgb), "width": f"{k.mm:g}"}
        if k.dash:
            props.update(line_style="dot") if k.dash[0] < 1.0 else props.update(line_style="dash")
        return props

    cats = []
    for rail, props in (
        ("BaseEdge", look("BaseEdge")),
        ("DaylightLine", look("DaylightLine")),
        ("OverallLimit", look("OverallLimit")),  # 0.45: every operation's limit of grading merged
        ("VehiclePath", look("VehiclePath")),  # 0.105.29: the ground its vehicle's body covers
        ("VehicleOver", look("VehicleOver")),  # where that is off the travelled way
        ("SideEnd", {"color": "200,40,40", "width": "0.3", "line_style": "dot"}),
        ("SectionPoint", {"color": "40,110,200", "width": "0.4", "line_style": "dash"}),  # a crown's edges …
        ("SoilCrossing", {"color": "46,140,56", "width": "0.6", "line_style": "dot"}),  # 0.27: a horizon passed
        ("WaterTable", {"color": "47,111,208", "width": "0.6", "line_style": "dot"}),  # 0.27: the water table passed
        ("", {"color": "110,110,110", "width": "0.4"}),  # anything else
    ):
        cats.append(QgsRendererCategory(rail, QgsLineSymbol.createSimple(props), rail or "Other"))
    layer.setRenderer(QgsCategorizedSymbolRenderer("rail", cats))


style_rail_preview.version = (
    9  # 0.10.0 SectionPoint; 0.27 soil; 0.43.1 colours; 0.44 solid; 0.45 overall; 0.56.5; 0.105.29 a vehicle's path
)


def style_stations(layer):
    """Stations along Alignments (0.10.0): gray ticks every 25 ft, longer ones labeled every 100 ft,
    and each station a blue line across with its label (Fen 261122)."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    cats = []
    for kind, props, label in (
        ("tick", {"color": "90,90,90", "width": "0.25"}, "Every 25 ft"),
        ("major", {"color": "60,60,60", "width": "0.45"}, "Every 100 ft"),
        ("station", {"color": "30,90,200", "width": "0.7"}, "Station"),
        ("", {"color": "110,110,110", "width": "0.3"}, "Other"),
    ):
        cats.append(QgsRendererCategory(kind, QgsLineSymbol.createSimple(props), label))
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", cats))
    layer.setLabelsEnabled(False)  # the labels are their own layer, off the line (Station labels)


style_stations.version = 2  # 0.10.0: labels moved to Station labels


def style_station_labels(layer):
    """The stations' labels (Fen 261122): a tick's station in black, parallel to the tick just past
    its end; a station's id, station, name and summary on separate lines, in blue, beside it.
    The points themselves aren't drawn. 0.44 (Fen 261210: "sometimes the station labels get jumbled. Can they be
    setup so they dont overlap, and so they have a leader from the top line of text ... to the station itself? If the
    top line ... could be a tad bigger and bold"): a station's and a vertex's labels are placed by QGIS's own
    labeling around their point, apart where there is room, each with a leader to its top line, which is bold."""
    from qgis.core import QgsCallout, QgsRuleBasedLabeling, QgsSimpleLineCallout

    from .compat import label_property

    sym = QgsMarkerSymbol.createSimple({"name": "circle", "size": "0", "color": "0,0,0,0", "outline_style": "no"})
    layer.renderer().setSymbol(sym)
    colour = QgsProperty.fromExpression(
        "CASE WHEN \"kind\" = 'station' THEN '#1e4f9a' WHEN \"kind\" = 'vertex' THEN '#555555' "
        "WHEN \"kind\" = 'vertex_detail' THEN '#7b2fa8' ELSE '#000000' END"
    )

    def settings():
        s = QgsPalLayerSettings()
        fmt = QgsTextFormat()
        fmt.setSize(8)
        fmt.setColor(QColor("#000000"))
        s.setFormat(fmt)
        s.displayAll = True  # every label, even where they crowd
        return s

    tick = settings()  # a tick's station along it, as before
    tick.fieldName = "label"
    tick.placement = Qgis.LabelPlacement.OverPoint
    tick.multilineAlign = Qgis.LabelMultiLineAlignment.Center
    props = tick.dataDefinedProperties()
    props.setProperty(label_property("LabelRotation"), QgsProperty.fromField("angle"))
    props.setProperty(label_property("OffsetQuad"), QgsProperty.fromField("quad"))
    props.setProperty(label_property("Color"), colour)
    tick.setDataDefinedProperties(props)

    near = settings()  # a station's or a vertex's: beside its point, apart, a leader to its top line
    near.fieldName = "html"
    fmt = near.format()
    fmt.setAllowHtmlFormatting(True)
    near.setFormat(fmt)
    near.placement = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    near.dist = 1.2
    near.multilineAlign = Qgis.LabelMultiLineAlignment.Left
    props = near.dataDefinedProperties()
    props.setProperty(label_property("Color"), colour)
    # (to the right first: the top line's left end is then next to the point, where its leader goes)
    props.setProperty(label_property("PredefinedPositionOrder"), QgsProperty.fromValue("BR,R,TR,B,T,BL,L,TL"))
    props.setProperty(
        label_property("Priority"), QgsProperty.fromExpression("CASE WHEN \"kind\" = 'station' THEN 9 ELSE 4 END")
    )  # (stations first)
    near.setDataDefinedProperties(props)
    if hasattr(near, "placementSettings") and hasattr(Qgis, "LabelOverlapHandling"):  # (3.26+)
        near.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
    call = QgsSimpleLineCallout()
    call.setEnabled(True)
    call.setLabelAnchorPoint(getattr(QgsCallout, "LabelTopLeft", None)
                             or QgsCallout.LabelAnchorPoint.LabelTopLeft)  # fmt: skip
    call.lineSymbol().setColor(QColor("#1e4f9a"))
    call.lineSymbol().setWidth(0.2)
    near.setCallout(call)

    vertex = QgsPalLayerSettings(near)  # a vertex's: gives way where it would cover another (its station's label
    if hasattr(Qgis, "LabelOverlapHandling"):  # names the vertex too); a station's never does
        vertex.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.PreventOverlap)
    vertex.displayAll = False
    root = QgsRuleBasedLabeling.Rule(None)
    for filt, st in (("\"kind\" = 'tick'", tick), ("\"kind\" = 'station'", near),
                     ("\"kind\" IN ('vertex', 'vertex_detail')", vertex)):  # fmt: skip
        rule = QgsRuleBasedLabeling.Rule(st)
        rule.setFilterExpression(filt)
        root.appendChild(rule)
    layer.setLabeling(QgsRuleBasedLabeling(root))
    layer.setLabelsEnabled(True)


style_station_labels.version = 4  # 0.33.4: Vertex Labels in purple; 0.44: apart, leaders, the top line bold


def style_profiles(layer):
    """Each Alignment's line as graded (0.44, Fen 261210: "the functional alignment (ie. after fillet, etc) a dotted
    black line"): its corners rounded, at its heights (Heights: Profile, its profile's; 0.10.0), in the profile view
    too. Over the line as drawn (the Alignments layer, solid black)."""
    from qgis.core import QgsVectorLayerElevationProperties  # noqa: F401 (3.26+)

    from .ridge_core import linework

    k = linework.KINDS["alignment_graded"]
    props = {"color": ",".join(str(int(round(c * 255))) for c in k.rgb), "width": f"{k.mm:g}", "line_style": "dot"}
    layer.renderer().setSymbol(QgsLineSymbol.createSimple(props))
    props = layer.elevationProperties()
    props.setClamping(Qgis.AltitudeClamping.Absolute)
    if hasattr(props, "setShowByDefaultInElevationProfilePlots"):
        props.setShowByDefaultInElevationProfilePlots(True)


style_profiles.version = 2  # 0.44: every Alignment as graded, dotted black


def style_hardscape(layer):
    """Hardscape outlines (0.12), filled with their top layer's color (the "color" field), a thin
    dark outline: what the paving is at a glance."""
    from qgis.core import QgsProperty, QgsSymbolLayer

    sym = QgsFillSymbol.createSimple(
        {"color": "170,170,170,220", "outline_color": "60,60,60", "outline_width": "0.3"}
    )
    sym.symbolLayer(0).setDataDefinedProperty(
        QgsSymbolLayer.Property.PropertyFillColor, QgsProperty.fromField("colour")
    )
    layer.renderer().setSymbol(sym)


style_hardscape.version = 1


def style_retaining_walls(layer):
    """Retaining walls from cross-sections (0.34): concrete gray, a dark outline, the wall's own width."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "150,150,150,235", "outline_color": "40,40,40", "outline_width": "0.4"}
    ))  # fmt: skip


style_retaining_walls.version = 1


def style_planting_areas(layer):
    """Planting Area outlines (0.14): a light green fill, a dashed green outline."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "150,200,120,70", "outline_color": "60,120,40", "outline_width": "0.35", "outline_style": "dash"}
    ))  # fmt: skip


style_planting_areas.version = 1


def style_ground_rings(layer):
    """The ground treated round plants (0.26): each assembly in its top layer's color, a thin outline."""
    from qgis.core import QgsProperty, QgsSymbolLayer

    sym = QgsFillSymbol.createSimple({"color": "115,84,56,170", "outline_color": "70,50,35", "outline_width": "0.2"})
    sym.symbolLayer(0).setDataDefinedProperty(
        QgsSymbolLayer.Property.PropertyFillColor, QgsProperty.fromField("colour")
    )
    layer.renderer().setSymbol(sym)


style_ground_rings.version = 1


def style_planting_area_plants(layer):
    """The Planting Areas' plants (0.14): small green dots, one per plant (grass blades too)."""
    layer.renderer().setSymbol(QgsMarkerSymbol.createSimple(
        {"name": "circle", "size": "0.6", "color": "70,140,50", "outline_style": "no"}
    ))  # fmt: skip


style_planting_area_plants.version = 1


def style_context(layer):
    """Outline-only polygons."""
    geom = layer.geometryType()
    if geom == Qgis.GeometryType.Polygon:
        sym = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "70,70,70", "outline_width": "0.4"})
        layer.renderer().setSymbol(sym)


def style_mesh(layer):
    """Elevation coloring for mesh terrain."""
    settings = layer.rendererSettings()
    if layer.dataProvider() is not None and layer.dataProvider().datasetGroupCount() > 0:
        try:
            settings.setActiveScalarDatasetGroup(0)
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "styles.style_mesh")
    layer.setRendererSettings(settings)


def _block_range(layer, extent, most=2000):
    """(lowest, highest) of a raster's cells within extent, read from the cells themselves, or None (0.81.0: QGIS's
    band statistics for an extent came back as the whole raster's on the first call, a cache). At most `most`
    cells a side (a coarser read of a larger window)."""
    import numpy as np

    pr = layer.dataProvider()
    box = extent.intersect(layer.extent())
    if box.isEmpty():
        return None
    w = max(1, min(most, int(round(box.width() / max(layer.rasterUnitsPerPixelX(), 1e-12)))))
    h = max(1, min(most, int(round(box.height() / max(layer.rasterUnitsPerPixelY(), 1e-12)))))
    block = pr.block(1, box, w, h)
    if not hasattr(block, "as_numpy"):  # (before QGIS 3.30: its statistics)
        return None
    z = np.asarray(block.as_numpy(use_masking=True), float)
    z = np.ma.masked_invalid(z)
    if z.count() == 0:
        return None
    return float(z.min()), float(z.max())


def elevation_range(layers, extent=None):
    """(lowest, highest) elevation over terrain layers (mesh or raster), or None. extent (a QgsRectangle in the
    layers' coordinates, 0.81.0): a raster's within it only."""
    from qgis.core import QgsMeshDatasetIndex, QgsMeshLayer, QgsRasterBandStats

    low, high = None, None
    for layer in layers:
        try:
            if isinstance(layer, QgsMeshLayer):
                meta = layer.datasetGroupMetadata(QgsMeshDatasetIndex(0, 0))
                a, b = meta.minimum(), meta.maximum()
            else:
                try:
                    flags = QgsRasterBandStats.Stats.Min | QgsRasterBandStats.Stats.Max
                except AttributeError:  # (QGIS 3.34)
                    flags = QgsRasterBandStats.Min | QgsRasterBandStats.Max
                got = _block_range(layer, extent) if extent is not None else None
                if got is None:
                    st = layer.dataProvider().bandStatistics(1, flags)
                    got = (st.minimumValue, st.maximumValue)
                a, b = got
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "styles.elevation_range")
            continue
        if a is None or b is None or a != a or b != b:
            continue
        low = a if low is None else min(low, a)
        high = b if high is None else max(high, b)
    return None if low is None else (float(low), float(high))


def style_elevation(layer, ramp):
    """A terrain layer colored by its elevation (0.26, Fen 261204): ramp is [(elevation,
    "#rrggbb")], blended evenly between entries (ridge_core.elevation.ramp)."""
    from qgis.core import (
        QgsColorRampShader,
        QgsMeshLayer,
        QgsRasterShader,
        QgsSingleBandPseudoColorRenderer,
    )
    from qgis.PyQt.QtGui import QColor

    try:
        kind = QgsColorRampShader.Type.Interpolated
    except AttributeError:  # (QGIS 3.34)
        kind = QgsColorRampShader.Interpolated
    shader = QgsColorRampShader(ramp[0][0], ramp[-1][0])
    shader.setColorRampType(kind)
    shader.setColorRampItemList([QgsColorRampShader.ColorRampItem(z, QColor(c), f"{z:.1f}") for z, c in ramp])
    if isinstance(layer, QgsMeshLayer):
        settings = layer.rendererSettings()
        scalar = settings.scalarSettings(0)
        scalar.setColorRampShader(shader)
        scalar.setClassificationMinimumMaximum(ramp[0][0], ramp[-1][0])
        settings.setScalarSettings(0, scalar)
        settings.setActiveScalarDatasetGroup(0)
        layer.setRendererSettings(settings)
    else:
        rs = QgsRasterShader()
        rs.setRasterShaderFunction(shader)
        layer.setRenderer(QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, rs))
        bilinear(layer)
    layer.setCustomProperty("ridge_elevation", "1")
    layer.triggerRepaint()


def style_terrain_plain(layer):
    """A terrain layer as Ridge first drew it (Color by elevation off)."""
    from qgis.core import QgsMeshLayer, QgsMeshRendererScalarSettings

    if not layer.customProperty("ridge_elevation"):
        return
    if isinstance(layer, QgsMeshLayer):
        settings = layer.rendererSettings()
        settings.setScalarSettings(0, QgsMeshRendererScalarSettings())
        layer.setRendererSettings(settings)
        style_mesh(layer)
    else:
        style_terrain_raster(layer)
    layer.removeCustomProperty("ridge_elevation")
    layer.triggerRepaint()


def style_terrain_raster(layer):
    """Hillshade with bilinear (2x2 kernel) resampling; restyle freely in Layer Properties."""
    from qgis.core import QgsHillshadeRenderer

    r = QgsHillshadeRenderer(layer.dataProvider(), 1, 315.0, 45.0)
    r.setMultiDirectional(True)
    layer.setRenderer(r)
    bilinear(layer)


def bilinear(layer):
    """Bilinear (2x2 kernel) resampling, zoomed in and out, for smooth terrain display."""
    from qgis.core import QgsBilinearRasterResampler

    rf = layer.resampleFilter()
    if rf is not None:
        rf.setZoomedInResampler(QgsBilinearRasterResampler())
        rf.setZoomedOutResampler(QgsBilinearRasterResampler())


def style_objects(layer):
    """Brown footprints, labeled with the object name."""
    sym = QgsFillSymbol.createSimple({"color": "150,120,90,90", "outline_color": "110,80,50", "outline_width": "0.5"})
    layer.renderer().setSymbol(sym)
    _label(layer, '"name"', color="#5a4020")


@versioned(3)  # (0.58.0: one dark brown)
def style_contours(layer):
    """RDG's standard contour rules (1', 2', 5', 10', 50' contours on the ELEV field; 1' and 5'
    on by default), labeled every 5'. Switch rules on and off to choose the levels shown."""
    from qgis.core import QgsLineSymbol, QgsRuleBasedRenderer

    from .ridge_core.contours import FIELD, ContourClasses

    unit = " m" if layer.crs().mapUnits() == Qgis.DistanceUnit.Meters else "'"
    look = {
        1: (CONTOUR_QT, "0.15"),
        2: (CONTOUR_QT, "0.2"),
        5: (CONTOUR_QT, "0.4"),
        10: (CONTOUR_QT, "0.5"),
        50: (CONTOUR_QT, "0.7"),
    }  # fmt: skip  (0.58.0: one dark brown)
    root = QgsRuleBasedRenderer.Rule(None)
    for c in ContourClasses.all():
        colour, width = look.get(int(c.every), (CONTOUR_QT, "0.3"))
        sym = QgsLineSymbol.createSimple({"color": colour, "width": width})
        rule = QgsRuleBasedRenderer.Rule(sym, 0, 0, c.expression(), c.label(unit))
        rule.setActive(c.default_on)
        root.appendChild(rule)
    layer.setRenderer(QgsRuleBasedRenderer(root))
    s = QgsPalLayerSettings()
    s.fieldName = f'CASE WHEN "{FIELD}" % 5 = 0 THEN format_number("{FIELD}", 0) END'
    s.isExpression = True
    s.placement = Qgis.LabelPlacement.Line
    fmt = QgsTextFormat()
    fmt.setSize(7)
    fmt.setColor(QColor("#785528"))
    s.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


def contour_rows(
    layer,
    major_every=5.0,
    major=True,
    minor=True,
    major_outside=True,
    minor_outside=True,
    prop_wkt=None,
    weights=None,
):
    """0.31 (Fen 261205): the contours as two rows, Major (a multiple of its interval) and Minor (the rest),
    each shown or not and, with its "beyond the property" off, drawn only where it touches the property."""
    from qgis.core import QgsLineSymbol, QgsRuleBasedRenderer

    from .ridge_core.contours import FIELD

    big = f'abs("{FIELD}" / {float(major_every)} - round("{FIELD}" / {float(major_every)})) < 0.0001'
    inside = f"intersects($geometry, geom_from_wkt('{prop_wkt}'))" if prop_wkt else None
    root = QgsRuleBasedRenderer.Rule(None)
    w = weights or {}

    # 0.33 (Fen 261206): with the major row off, the minor row has every contour (one continuous set); the weights
    # the project's (ridge_core.linework: the linework hub)
    def apply_rows():
        for name, expr, colour, width, on, outside in (
            # (0.58.0, Fen 261213: one dark brown, the major thicker: linework.CONTOUR_RGB)
            ("Major contours", big, CONTOUR_QT, str(w.get("contour_major", 0.4)), major, major_outside),
            ("Minor contours", f"NOT ({big})" if major else "TRUE", CONTOUR_QT, str(w.get("contour_minor", 0.15)),
             minor, minor_outside),
        ):  # fmt: skip
            if not outside and inside:
                expr = f"({expr}) AND {inside}"
            sym = QgsLineSymbol.createSimple({"color": colour, "width": width})
            rule = QgsRuleBasedRenderer.Rule(sym, 0, 0, expr, name)
            rule.setActive(bool(on))
            root.appendChild(rule)
        layer.setRenderer(QgsRuleBasedRenderer(root))
        layer.triggerRepaint()

    in_default_style(layer, apply_rows)


def contour_labels(layer, major=True, minor=False, every=5, minor_every=1):
    """Which contours carry their elevation (0.18.8, Fen 261201): the major (every 5', or the interval
    chosen: 0.29) and the minor (those between, at their own interval), each on or off. Set over the
    style's own labels, every time."""
    from .ridge_core.contours import FIELD

    lab = layer.labeling()
    s = lab.settings() if lab is not None else QgsPalLayerSettings()
    text = f'format_number("{FIELD}", 0)'

    def at(step):
        return f'abs("{FIELD}" / {step} - round("{FIELD}" / {step})) < 0.0001'

    is_major, is_minor = at(every), at(minor_every)
    if major and minor:
        s.fieldName = f"CASE WHEN {is_major} OR {is_minor} THEN {text} END"
    elif major:
        s.fieldName = f"CASE WHEN {is_major} THEN {text} END"
    elif minor:
        s.fieldName = f"CASE WHEN {is_minor} AND NOT ({is_major}) THEN {text} END"
    s.isExpression = True

    def apply_labels():
        layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
        layer.setLabelsEnabled(bool(major or minor))
        layer.triggerRepaint()

    in_default_style(layer, apply_labels)


@versioned(5)
def style_cut_fill(layer, depth=3.0):
    """Blue for cut, brown for fill (0.22, Fen 261203: color-blind safe, they were red and green):
    clearly colored from the threshold up (changes below it are left out of the raster, so the
    terrain shows through: no white wash), deepening to full color at +/- depth. Nearest-cell
    drawing keeps the edge crisp."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer

    from .ridge_core import cutfill_colours as cc

    ramp = QgsColorRampShader(-depth, depth)
    ramp.setColorRampType(QgsColorRampShader.Type.Interpolated)
    ramp.setColorRampItemList(
        [
            QgsColorRampShader.ColorRampItem(-depth, QColor(*cc.CUT_DEEP), f"cut {depth:g}"),
            QgsColorRampShader.ColorRampItem(-1e-4, QColor(*cc.CUT_LIGHT), "cut"),
            QgsColorRampShader.ColorRampItem(1e-4, QColor(*cc.FILL_LIGHT), "fill"),
            QgsColorRampShader.ColorRampItem(depth, QColor(*cc.FILL_DEEP), f"fill {depth:g}"),
        ]
    )
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(-depth)  # the legend reads cut 3 … fill 3, not "nan"
    renderer.setClassificationMax(depth)
    layer.setRenderer(renderer)
    layer.setOpacity(0.8)


@versioned(2)
def style_cut_fill_outline(layer):
    """The edge of each cut and fill area: solid blue (cut) or brown (fill) lines, no fill."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    from .ridge_core import cutfill_colours as cc

    cats = []
    for value, label, color in ((-1, "Cut", cc.csv_of(cc.CUT_DEEP)), (1, "Fill", cc.csv_of(cc.FILL_DEEP))):
        sym = QgsFillSymbol.createSimple(
            {"color": "0,0,0,0", "outline_color": color, "outline_width": "0.5", "style": "no"}
        )
        cats.append(QgsRendererCategory(value, sym, label))
    layer.setRenderer(QgsCategorizedSymbolRenderer("sign", cats))


def style_slope(layer, breaks=None, hidden=()):
    """Slope Analysis (0.18.7, Fen 261201): each slope class its own color, a hard change at each
    break (a discrete ramp: no fade)."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer

    from .ridge_core import slope

    breaks = breaks or list(slope.DEFAULT)
    ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Type.Discrete)
    items = []
    for i, (u, c) in enumerate(breaks):
        colour = QColor(c)
        if i in hidden:  # (its eye off: Fen 261201) see-through
            colour.setAlpha(0)
        items.append(QgsColorRampShader.ColorRampItem(float("inf") if u is None else float(u), colour,
                                                      slope.label(breaks, i)))  # fmt: skip
    ramp.setColorRampItemList(items)
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    ups = [u for u, _c in breaks if u is not None]
    renderer.setClassificationMin(0.0)
    renderer.setClassificationMax(float(ups[-1] * 2 if ups else 100.0))
    layer.setRenderer(renderer)
    layer.setOpacity(0.85)


def style_wetness(layer):
    """Wetness Index (0.66.0, Fen 261214, as his own map shows it): see-through below 6, purple (#6a3dff) at 9,
    dark blue (#1800c8) at 10, black at 11 and over: a single band pseudocolor, its colors blended between."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer

    from .ridge_core import wetness

    ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Type.Interpolated)
    items = []
    for value, colour, alpha in wetness.RAMP:
        c = QColor(colour)
        c.setAlpha(int(alpha))
        items.append(QgsColorRampShader.ColorRampItem(float(value), c, f"{value:g}"))
    ramp.setColorRampItemList(items)
    ramp.setClip(False)
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(float(wetness.RAMP[0][0]))
    renderer.setClassificationMax(float(wetness.RAMP[-1][0]))
    layer.setRenderer(renderer)


def style_wetness_weights(layer):
    """The Wetness Index's runoff weights (0.68.0): see-through where little runs off, dark blue where all of it."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer

    from .ridge_core import wetness

    ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Type.Interpolated)
    items = []
    for value, colour, alpha in wetness.WEIGHT_RAMP:
        c = QColor(colour)
        c.setAlpha(int(alpha))
        items.append(QgsColorRampShader.ColorRampItem(float(value), c, f"{value:g}"))
    ramp.setColorRampItemList(items)
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(0.0)
    renderer.setClassificationMax(1.0)
    layer.setRenderer(renderer)


style_wetness_weights.version = 1


def style_soil_groups(layer):
    """The soils' hydrologic groups (0.68.0): A sandy yellow (soaks up most), B green, C orange, D brown (sheds)."""
    from qgis.core import QgsPalettedRasterRenderer

    classes = [QgsPalettedRasterRenderer.Class(1.0, QColor(240, 220, 120, 170), "A: soaks up most"),
               QgsPalettedRasterRenderer.Class(2.0, QColor(140, 190, 100, 170), "B"),
               QgsPalettedRasterRenderer.Class(3.0, QColor(225, 150, 70, 170), "C"),
               QgsPalettedRasterRenderer.Class(4.0, QColor(140, 90, 60, 170), "D: sheds most (or wet)")]  # fmt: skip
    layer.setRenderer(QgsPalettedRasterRenderer(layer.dataProvider(), 1, classes))


style_soil_groups.version = 1


def style_contours_overlay(layer):
    """Contours Overlay (0.18.8, Fen 261201): plain black, as thick as the normal 1' contours."""
    from qgis.core import QgsSingleSymbolRenderer

    layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"color": "0,0,0", "width": "0.15"})))


def style_new_contours(layer):
    """New Contours (0.18.6, Fen 261130): thick red lines."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    sym = QgsLineSymbol.createSimple({"color": "220,0,0", "width": "0.9", "capstyle": "round"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))


@versioned(2)
def style_breaks(layer):
    """TIN break lines: bright red (#ff0000), a little heavier than contours."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    sym = QgsLineSymbol.createSimple({"color": "255,0,0", "width": "0.5"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))


def style_spots(layer):
    """TIN spot elevations: small crosses."""
    from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer

    sym = QgsMarkerSymbol.createSimple({"name": "cross2", "color": "180,90,20", "size": "2.2"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))


def style_problems(layer):
    """Places a TIN's preprocessing fixed or skipped: red circles, labeled on hover."""
    from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer

    sym = QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": "0,0,0,0", "outline_color": "220,30,30", "outline_width": "0.6", "size": "5"}
    )
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    layer.setMapTipTemplate('[% "problem" %]')
    layer.setDisplayExpression('"problem"')


def style_problem_lines(layer):
    """Input lines involved in a TIN's problems: thick red."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    sym = QgsLineSymbol.createSimple({"line_color": "220,30,30", "line_width": "0.8"})
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    layer.setMapTipTemplate('[% "name" %]: [% "problem" %]')


def style_tin_boundary(layer):
    """TIN boundary: dashed outline, no fill."""
    from qgis.core import QgsFillSymbol, QgsSingleSymbolRenderer

    sym = QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "180,90,20", "outline_style": "dash", "outline_width": "0.4"}
    )
    layer.setRenderer(QgsSingleSymbolRenderer(sym))


@versioned(1)
def style_analysis_area(layer):
    """The analysis area: a dark outline, no fill."""
    sym = QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "40,40,40", "outline_width": "0.6", "style": "no"}
    )
    from qgis.core import QgsSingleSymbolRenderer

    layer.setRenderer(QgsSingleSymbolRenderer(sym))


@versioned(1)
def style_analysis_baseline(layer):
    """The baseline: blue (dashed when it is the area's long axis, not drawn)."""
    from qgis.core import QgsLineSymbol, QgsRuleBasedRenderer

    root = QgsRuleBasedRenderer.Rule(None)
    for expr, dash, label in (
        ("\"source\" = 'drawn'", "solid", "Baseline"),
        ("\"source\" <> 'drawn'", "dash", "Baseline (the area's long axis)"),
    ):
        sym = QgsLineSymbol.createSimple({"line_color": "16,96,192", "line_width": "0.7", "line_style": dash})
        root.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, expr, label))
    layer.setRenderer(QgsRuleBasedRenderer(root))


@versioned(2)
def style_analysis_sections(layer):
    """Sections: thin gray lines labeled with their number, as in the report (RDG 261120);
    the station (distance along the baseline) is in the attribute table."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    layer.setRenderer(
        QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"line_color": "120,120,120", "line_width": "0.2"}))
    )
    _label(layer, '"number"', size=7, color="#555555")


@versioned(3)
def style_analysis_bands(layer):
    """Cut and fill per band, blue and brown shaded by depth as in the report (0.18.8, Fen 261201):
    pale where it takes a sliver of the band's height, full color where it takes all of it."""
    from qgis.core import QgsRuleBasedRenderer

    from .ridge_core.report import CUT_RAMP, FILL_RAMP, SHADES, shade

    root = QgsRuleBasedRenderer.Rule(None)
    for kind, ramp in (("cut", CUT_RAMP), ("fill", FILL_RAMP)):
        for k in range(SHADES):
            sym = QgsFillSymbol.createSimple({"color": shade(ramp, k), "outline_style": "no"})
            sym.setOpacity(0.85)
            label = f"{kind.capitalize()}: " + (
                "a sliver of the band" if k == 0 else "its whole height" if k == SHADES - 1 else f"{k + 1}/{SHADES}"
            )
            root.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, f'"kind" = \'{kind}\' AND "depth" = {k}', label))
    layer.setRenderer(QgsRuleBasedRenderer(root))


def style_analysis_band_contours(layer):
    """The ending terrain's contours at the band edges (0.18.7, Fen 261201): thick black, each
    labeled with its elevation."""
    from qgis.core import QgsLineSymbol, QgsSingleSymbolRenderer

    layer.setRenderer(
        QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({"line_color": "0,0,0", "line_width": "0.8"}))
    )
    _label(layer, 'format_number("elevation", 0)', size=8, color="#000000")
    s = layer.labeling().settings()
    s.placement = Qgis.LabelPlacement.Line if hasattr(Qgis, "LabelPlacement") else s.placement
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))


def style_analysis_band_net(layer):
    """Each band's net cut or fill written where that band's cut and fill lie (0.18.7, Fen
    261201): bold, on a white halo, no marker."""
    from qgis.core import QgsMarkerSymbol, QgsSingleSymbolRenderer, QgsTextBufferSettings

    layer.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({"name": "circle", "size": "0",
                                                                             "color": "0,0,0,0",
                                                                             "outline_style": "no"})))  # fmt: skip
    s = QgsPalLayerSettings()
    s.fieldName = "label"
    fmt = QgsTextFormat()
    fmt.setSize(9)
    fmt.setColor(QColor("#000000"))
    font = fmt.font()
    font.setBold(True)
    fmt.setFont(font)
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(1.2)
    buf.setColor(QColor("#ffffff"))
    fmt.setBuffer(buf)
    s.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


def layer_style(role, layer):
    """A layer's look as a ridge_core LayerStyle (fill, line color and width in mm) from its
    symbol (the first symbol of categorized or rule-based styles), or None."""
    from qgis.core import QgsRenderContext

    from .ridge_core.layerstyles import LayerStyle

    r = layer.renderer() if hasattr(layer, "renderer") else None
    if r is None:
        return None
    try:
        syms = r.symbols(QgsRenderContext())
    except Exception:
        syms = []
    if not syms:
        return None
    sym = syms[0]

    def rgba(c):
        return (round(c.redF(), 4), round(c.greenF(), 4), round(c.blueF(), 4), round(c.alphaF() * sym.opacity(), 4))

    kind = sym.type()
    fill = line = width = None
    sl = sym.symbolLayer(0) if sym.symbolLayerCount() else None
    if kind == Qgis.SymbolType.Fill:
        fill = rgba(sym.color())
        if sl is not None and hasattr(sl, "strokeColor"):
            line = rgba(sl.strokeColor())
            width = float(sl.strokeWidth()) if hasattr(sl, "strokeWidth") else None
            width = _in_mm(width, sl.strokeWidthUnit() if hasattr(sl, "strokeWidthUnit") else None)
        if fill[3] == 0:
            fill = None
    elif kind == Qgis.SymbolType.Line:
        line = rgba(sym.color())
        width = _in_mm(float(sym.width()), sl.widthUnit() if sl is not None and hasattr(sl, "widthUnit") else None)
    else:
        fill = rgba(sym.color())
    return LayerStyle(role, fill, line, width, _dash(sl, width))


def _in_mm(width, unit):
    """A line's width in millimetres, whatever unit QGIS has it in (0.105.39, Fen 261223: context "line styles ...
    dont seem to come in looking right in Blender": a width set in points or pixels was kept as so many
    millimetres, so a 2 point line came in near three times as heavy). Points, pixels and inches are paper
    lengths; a width in map units or meters at scale has none (it depends on the zoom) and is kept as it is."""
    if width is None or unit is None:
        return width
    per = {Qgis.RenderUnit.Points: 25.4 / 72.0, Qgis.RenderUnit.Pixels: 25.4 / 96.0, Qgis.RenderUnit.Inches: 25.4}
    return round(float(width) * per.get(unit, 1.0), 4)


# Qt's pen styles as dash patterns, in line widths (QPen: dash 4, gap 2; dot 1, gap 2)
PEN_DASHES = {
    "DashLine": (4, 2),
    "DotLine": (1, 2),
    "DashDotLine": (4, 2, 1, 2),
    "DashDotDotLine": (4, 2, 1, 2, 1, 2),
}


def _dash(sl, width):
    """A simple line's dashes in millimeters (0.19, Fen 261201: Blender draws them), or None."""
    if sl is None or not hasattr(sl, "penStyle"):
        return None
    w = max(float(width or 0.26), 0.1)
    try:
        if sl.useCustomDashPattern():
            vec = [float(v) for v in sl.customDashVector()]
            unit = sl.customDashPatternUnit()
            if unit == Qgis.RenderUnit.Millimeters:
                return tuple(vec) if vec else None
            return None  # (map units or pixels: not a paper length)
        name = sl.penStyle().name if hasattr(sl.penStyle(), "name") else str(sl.penStyle())
        name = str(name).split(".")[-1]
        pattern = PEN_DASHES.get(name)
        return tuple(v * w for v in pattern) if pattern else None
    except Exception:  # (an unusual symbol layer: drawn solid)
        return None


def _line_parts(sym) -> list:
    """A line symbol as the lines it is drawn with, bottom first: [(rgba, width in mm, dashes in mm or None)]. A
    simple line as it is; marks set along a line, or hash strokes, as dots of the mark's size at their spacing
    (0.105.44: as near as a line can say it). Layers of other kinds, and ones switched off, are left out."""
    out = []
    if sym is None or sym.type() not in (Qgis.SymbolType.Line, Qgis.SymbolType.Fill):
        return out
    opacity = float(sym.opacity())

    def rgba(c):
        return (round(c.redF(), 4), round(c.greenF(), 4), round(c.blueF(), 4), round(c.alphaF() * opacity, 4))

    for k in range(sym.symbolLayerCount()):
        sl = sym.symbolLayer(k)
        if sl is None or not sl.enabled():
            continue
        try:
            kind = sl.layerType()
            if kind == "SimpleFill":  # (an outline's layer: Blender draws a polygon's outline; its stroke)
                name = sl.strokeStyle().name if hasattr(sl.strokeStyle(), "name") else str(sl.strokeStyle())
                if str(name).split(".")[-1] == "NoPen":
                    continue
                width = _in_mm(float(sl.strokeWidth()), sl.strokeWidthUnit())
                pattern = PEN_DASHES.get(str(name).split(".")[-1])
                w = max(float(width or 0.26), 0.1)
                out.append((rgba(sl.strokeColor()), width, tuple(v * w for v in pattern) if pattern else None))
            elif kind == "SimpleLine":
                name = sl.penStyle().name if hasattr(sl.penStyle(), "name") else str(sl.penStyle())
                if str(name).split(".")[-1] == "NoPen":
                    continue
                width = _in_mm(float(sl.width()), sl.widthUnit())
                out.append((rgba(sl.color()), width, _dash(sl, width)))
            elif kind in ("MarkerLine", "HashLine"):
                sub = sl.subSymbol()
                gap = _in_mm(float(sl.interval()), sl.intervalUnit())
                if kind == "MarkerLine":
                    # (the marks' own symbol, or its first layer: some QGIS builds hand the symbol back untyped)
                    mark = sub if hasattr(sub, "size") else sub.symbolLayer(0)
                    size = _in_mm(float(mark.size()), mark.sizeUnit())
                    across = size
                else:
                    size = _in_mm(
                        float(sub.width()), sub.symbolLayer(0).widthUnit() if sub.symbolLayerCount() else None
                    )
                    across = _in_mm(float(sl.hashLength()), sl.hashLengthUnit())
                size, across = max(float(size), 0.1), max(float(across), 0.1)
                out.append((rgba(sub.color()), across, (size, max(float(gap) - size, size))))
        except Exception as e:  # (an unusual symbol layer: left out, said)
            from .ridge_core import log

            log.caught(e, "reading a line symbol's layer for Blender")
    return out


def feature_looks(role, layer):
    """A line layer's looks by class, for Blender (0.105.44, Fen 261223: context "line styles ... dont seem to come
    in looking right in Blender"): ([LayerStyle] a part of a class each, {feature's ridge_guid: its class}). A
    layer of one plain line has neither: its own look says it all (`layer_style`). One symbol of several lines (a
    cased road) is one class every feature has; categories and rules are a class each, the features by the legend
    entry they are drawn with."""
    from qgis.core import QgsRenderContext

    from .ridge_core.layerstyles import LayerStyle, part_role

    r = layer.renderer() if hasattr(layer, "renderer") else None
    if r is None or layer.geometryType() not in (Qgis.GeometryType.Line, Qgis.GeometryType.Polygon):
        return [], {}
    single = r.type() == "singleSymbol"
    try:
        # (the legend's entries are kept while their symbols are read, and each symbol copied: one held after its
        # entry has gone is a crash)
        items = [] if single else list(r.legendSymbolItems())
        classes = (
            [("", r.symbol().clone())]
            if single
            else [(it.ruleKey(), it.symbol().clone()) for it in items if it.symbol() is not None]
        )
    except Exception:  # (a renderer with no legend: the layer's own look)
        return [], {}
    looks, index = [], {}
    for n, (key, sym) in enumerate(classes):
        parts = _line_parts(sym)
        if single and len(parts) <= 1:
            return [], {}  # (one plain line, or nothing Ridge can say: the layer's own look, as before)
        if not parts:
            continue
        index[key] = str(n)
        looks += [LayerStyle(part_role(role, str(n), i), None, rgba, width, dash)
                  for i, (rgba, width, dash) in enumerate(parts)]  # fmt: skip
    by = {}
    if single:
        by = {str(f["ridge_guid"]): "0" for f in layer.getFeatures()} if looks else {}
        return looks, by
    from qgis.core import QgsExpressionContextUtils

    ctx = QgsRenderContext()
    ctx.expressionContext().appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    r.startRender(ctx, layer.fields())
    try:
        for f in layer.getFeatures():
            ctx.expressionContext().setFeature(f)
            hit = next((k for k in r.legendKeysForFeature(f, ctx) if k in index), None)
            if hit is not None:
                by[str(f["ridge_guid"])] = index[hit]
    finally:
        r.stopRender(ctx)
    return looks, by


def category_styles(prefix, layer):
    """One LayerStyle per category of a categorized layer (a linked drawing's layers, 0.19):
    role prefix + the category's value."""
    from .ridge_core.layerstyles import LayerStyle

    r = layer.renderer()
    if r is None or r.type() != "categorizedSymbol":
        return []
    out = []
    for cat in r.categories():
        sym = cat.symbol()
        if sym is None or sym.type() != Qgis.SymbolType.Line:
            continue
        c = sym.color()
        line = (round(c.redF(), 4), round(c.greenF(), 4), round(c.blueF(), 4), 1.0)
        sl = sym.symbolLayer(0) if sym.symbolLayerCount() else None
        out.append(LayerStyle(prefix + str(cat.value()), None, line, float(sym.width()), _dash(sl, sym.width())))
    return out


def style_result_raster(layer):
    """A result raster (e.g. sun hours): a pseudocolour ramp from blue (little) to yellow (much)."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer, QgsStyle

    prov = layer.dataProvider()
    stats = prov.bandStatistics(1)
    ramp = QgsStyle.defaultStyle().colorRamp("Viridis") or QgsStyle.defaultStyle().colorRamp("Spectral")
    shader = QgsColorRampShader(stats.minimumValue, stats.maximumValue, ramp)
    shader.classifyColorRamp(7)
    rs = QgsRasterShader()
    rs.setRasterShaderFunction(shader)
    r = QgsSingleBandPseudoColorRenderer(prov, 1, rs)
    r.setClassificationMin(stats.minimumValue)
    r.setClassificationMax(stats.maximumValue)
    layer.setRenderer(r)


def style_section_lines(layer):
    """Section lines (0.26): a heavy dash-dot line, as a section is marked on a plan, labeled with its name."""
    layer.renderer().setSymbol(QgsLineSymbol.createSimple(
        {"line_color": "190,30,45", "line_width": "0.7", "line_style": "dash dot"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    try:
        pal.placement = Qgis.LabelPlacement.Line
    except AttributeError:  # (QGIS 3.34)
        pal.placement = QgsPalLayerSettings.Line
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_section_lines.version = 1


def style_notes(layer):
    """Dimensions and Leaders (0.105.36): thin black lines; the features that are an arrowhead or a dot (part
    "fill") filled; the text of each drawn where Ridge worked it out (its place, its turn and its height on the
    ground, each from the feature), as CAD's model-space text: the same size on the ground at any zoom."""
    from qgis.core import (
        QgsFillSymbol,
        QgsGeometryGeneratorSymbolLayer,
        QgsLineSymbol,
        QgsProperty,
        QgsTextBufferSettings,
        QgsUnitTypes,
    )

    sym = QgsLineSymbol.createSimple({"color": "0,0,0", "width": "0.2"})
    gen = QgsGeometryGeneratorSymbolLayer.create(
        {"geometryModifier": "if(\"part\" = 'fill', make_polygon($geometry), NULL)"}
    )
    try:
        gen.setSymbolType(Qgis.SymbolType.Fill)
    except AttributeError:  # (QGIS 3.34)
        from qgis.core import QgsSymbol

        gen.setSymbolType(QgsSymbol.Fill)
    gen.setSubSymbol(QgsFillSymbol.createSimple({"color": "0,0,0", "outline_color": "0,0,0",
                                                 "outline_width": "0.1"}))  # fmt: skip
    sym.appendSymbolLayer(gen)
    layer.renderer().setSymbol(sym)
    pal = QgsPalLayerSettings()
    pal.fieldName = "text"
    try:
        pal.placement = Qgis.LabelPlacement.Horizontal
    except AttributeError:  # (QGIS 3.34)
        pal.placement = QgsPalLayerSettings.Horizontal
    fmt = pal.format()
    fmt.setSize(1.0)
    try:
        fmt.setSizeUnit(Qgis.RenderUnit.MapUnits)
    except AttributeError:  # (QGIS 3.34)
        fmt.setSizeUnit(QgsUnitTypes.RenderMapUnits)
    fmt.setColor(QColor(0, 0, 0))
    buf = QgsTextBufferSettings()
    buf.setEnabled(False)
    fmt.setBuffer(buf)
    pal.setFormat(fmt)
    props = pal.dataDefinedProperties()
    P = QgsPalLayerSettings.Property if hasattr(QgsPalLayerSettings, "Property") else QgsPalLayerSettings
    # (the font's size is the height of its capitals divided by about 0.72: the height asked for is the letters')
    props.setProperty(P.Size, QgsProperty.fromExpression('"height" / 0.72'))
    props.setProperty(P.PositionX, QgsProperty.fromField("text_x"))
    props.setProperty(P.PositionY, QgsProperty.fromField("text_y"))
    props.setProperty(P.LabelRotation, QgsProperty.fromExpression(NOTE_TURN))
    props.setProperty(
        P.Hali,
        QgsProperty.fromExpression(
            "case when \"side\" = 'left' then 'Left' when \"side\" = 'right' then 'Right' else 'Center' end"
        ),
    )
    props.setProperty(P.Vali, QgsProperty.fromExpression("if(\"side\" = 'centre', 'Bottom', 'Half')"))
    pal.setDataDefinedProperties(props)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


# QGIS turns a label clockwise for a positive angle (3.x and 4); Ridge's turn is counter-clockwise from east
NOTE_TURN = '-"turn"'
style_notes.version = 1


def style_spot_elevations(layer):
    """Spot elevations (0.45): a small circle with a cross, as in RDG's DWG plans, the elevation to its right."""
    from qgis.core import QgsMarkerSymbol, QgsSimpleMarkerSymbolLayer

    sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": "0,0,0,0", "outline_color": "0,0,0",
                                        "outline_width": "0.25", "size": "2.4"})  # fmt: skip
    cross = QgsSimpleMarkerSymbolLayer.create({"name": "cross", "color": "0,0,0", "outline_color": "0,0,0",
                                               "outline_width": "0.25", "size": "2.4"})  # fmt: skip
    sym.appendSymbolLayer(cross)
    layer.renderer().setSymbol(sym)
    pal = QgsPalLayerSettings()
    pal.fieldName = "elevation"
    try:
        pal.placement = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    except AttributeError:  # (QGIS 3.34)
        pal.placement = QgsPalLayerSettings.OrderedPositionsAroundPoint
    pal.dist = 1.0
    fmt = pal.format()
    fmt.setSize(8.0)
    pal.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_spot_elevations.version = 1


def style_seams(layer):
    """Where hardscapes meet (0.46): a thin dark gray line."""
    layer.renderer().setSymbol(QgsLineSymbol.createSimple({"line_color": "60,60,60", "line_width": "0.25"}))


style_seams.version = 1


# what a plan's cut fills (0.105.45): a closed line, its inside; a line and the lines inside it (its holes: the
# rooms inside a ring of walls built as one part), its inside less theirs; an open line, nothing
PLAN_FILL = (
    "with_variable('g', $geometry, "
    "if(num_geometries(@g) > 1, "
    "difference(make_polygon(geometry_n(@g, 1)), collect_geometries(array_foreach("
    "generate_series(2, num_geometries(@g)), make_polygon(geometry_n(@g, @element))))), "
    "if(is_closed(@g), make_polygon(geometry_n(@g, 1)), NULL)))"
)


def style_plan_cut(layer):
    """The plan's cut (0.71.0): what it passes through, by what it is: buildings black, hardscape dark grey, the
    ground's line at that height brown. 0.105.39 (Fen 261223: "the floor plan of the architects provided building
    is doubling when I turn on Plan mode"): a wall cut through is the outline of its cut, its two faces and its
    ends, and drawn as heavy lines alone that read as every wall drawn twice. What is cut through is filled, as a
    plan is drawn (a wall a dark band, a deck or a paving a tone), its outline fine."""
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsFillSymbol,
        QgsGeometryGeneratorSymbolLayer,
        QgsRendererCategory,
    )

    cats = []
    # (0.105.46, Fen 261224: "anywhere thats cut by a plan have a white background to block out the terrain
    # below": the inside of each building, white, no line of its own, under the rest: the layer's first features)
    looks = (("inside", "", "", "255,255,255,255", "Inside the buildings"),
             ("building", "0,0,0", "0.25", "45,45,45,230", "Buildings cut"),
             ("hardscape", "70,70,70", "0.25", "120,120,120,110", "Hardscape cut"),
             ("ground", "120,84,40", "0.35", "", "The ground at the cut"))  # fmt: skip
    for kind, colour, width, fill, label in looks:
        sym = QgsLineSymbol.createSimple(
            {"line_color": colour, "line_width": width} if colour else {"line_style": "no"}
        )
        if fill:
            gen = QgsGeometryGeneratorSymbolLayer.create({"geometryModifier": PLAN_FILL})
            try:
                gen.setSymbolType(Qgis.SymbolType.Fill)
            except AttributeError:  # (QGIS 3.34)
                from qgis.core import QgsSymbol

                gen.setSymbolType(QgsSymbol.Fill)
            gen.setSubSymbol(QgsFillSymbol.createSimple({"color": fill, "outline_style": "no"}))
            sym.insertSymbolLayer(0, gen)  # (under its outline)
        cats.append(QgsRendererCategory(kind, sym, label))
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", cats))


style_plan_cut.version = 4


def style_panel_lines(layer):
    """Paving's panel lines (0.67.0): thin mid grey, finer than where two pavings meet."""
    layer.renderer().setSymbol(QgsLineSymbol.createSimple({"line_color": "110,110,110", "line_width": "0.15"}))


style_panel_lines.version = 1


def style_habitat(layer):
    """Habitat pattern (0.47): woodland outlines green, their interior dark green dashed, vernal pools and rings blue;
    edges by what they face (hard rust, soft yellow-green, open straw); corridors dashed by kind."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    cats = []
    for kind, props, label in (
        ("woodland", {"color": "60,140,60", "width": "0.5"}, "Woodland edge"),
        ("interior", {"color": "20,80,30", "width": "0.4", "line_style": "dash"}, "Interior"),
        ("pool", {"color": "47,111,208", "width": "0.4", "line_style": "dot"}, "Vernal pool and its rings"),
        ("edge_hard", {"color": "184,72,36", "width": "0.9"}, "Edge: hard (built)"),
        ("edge_soft", {"color": "153,189,56", "width": "0.9"}, "Edge: soft (shrubs)"),
        ("edge_open", {"color": "220,189,107", "width": "0.9"}, "Edge: open"),
        (
            "corridor_stepping",
            {"color": "77,168,117", "width": "1.2", "line_style": "dash"},
            "Corridor: stepping stones",
        ),
        ("corridor_open", {"color": "220,189,107", "width": "1.2", "line_style": "dash"}, "Corridor: open gap"),
        ("corridor_broken", {"color": "204,51,51", "width": "1.2", "line_style": "dash"}, "Corridor: broken"),
    ):
        cats.append(QgsRendererCategory(kind, QgsLineSymbol.createSimple(props), label))
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", cats))


style_habitat.version = 2


def style_soil_units(layer):
    """Soil units (0.27): no fill, a dashed brown outline, each labeled with its name."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "120,80,40", "outline_width": "0.4", "outline_style": "dash"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_soil_units.version = 1


def style_test_pits(layer):
    """Test pits (0.27): a red square with a cross, labeled with its name."""
    layer.renderer().setSymbol(QgsMarkerSymbol.createSimple(
        {"name": "cross_fill", "color": "200,40,40", "outline_color": "90,20,20", "size": "3.2"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_test_pits.version = 1


def style_soil_crossings(layer):
    """Where grading crosses a horizon (0.27): dotted lines; a horizon's bottom green (0.56.5), the water
    table blue, bedrock or a restrictive layer dark gray."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    cats = []
    kinds = (("horizon", "46,140,56", "Bottom of a horizon"), ("water", "47,111,208", "Water table"),
             ("rock", "70,70,75", "Bedrock or a restrictive layer"))  # fmt: skip
    for kind, colour, label in kinds:
        sym = QgsLineSymbol.createSimple({"color": colour, "width": "0.6", "line_style": "dot"})
        cats.append(QgsRendererCategory(kind, sym, label))
    layer.setRenderer(QgsCategorizedSymbolRenderer("kind", cats))


style_soil_crossings.version = 2


def line_weight(layer, mm) -> None:
    """Every symbol of a line or outline layer drawn this wide (0.33: the linework hub's weight for its kind).
    A categorised layer's symbols are copies QGIS hands out: each is cloned, changed and given back (changing the
    copy itself crashes QGIS)."""

    def weigh(sym) -> bool:
        changed = False
        for lay in sym.symbolLayers():
            for setter, getter in (("setWidth", "width"), ("setStrokeWidth", "strokeWidth")):
                if hasattr(lay, setter) and abs(getattr(lay, getter)() - float(mm)) > 1e-9:
                    getattr(lay, setter)(float(mm))
                    changed = True
        return changed

    r = layer.renderer()
    changed = False
    if hasattr(r, "categories"):
        for i, cat in enumerate(r.categories()):
            sym = cat.symbol().clone()
            if weigh(sym):
                r.updateCategorySymbol(i, sym)
                changed = True
    elif hasattr(r, "symbol") and r.symbol() is not None:
        changed = weigh(r.symbol())
    if changed:
        layer.triggerRepaint()


def colour_soil_crossings(layer, project) -> None:
    """The crossing lines in the colors of the project's Soils key (0.31)."""
    from qgis.PyQt.QtGui import QColor

    from .ridge_core import soils

    r = layer.renderer()
    if not hasattr(r, "categories"):
        return
    names = {"horizon": "Horizon crossed", "water": "Water table", "rock": "Rock reached"}
    changed = False
    for i, cat in enumerate(r.categories()):
        name = names.get(cat.value())
        if name is None:
            continue
        rgb = soils.colour(project, name, soils.LINE_RGB[name])
        want = QColor.fromRgbF(*rgb)
        if cat.symbol().color().name() != want.name():
            sym = cat.symbol().clone()
            sym.setColor(want)
            r.updateCategorySymbol(i, sym)
            changed = True
    if changed:
        layer.triggerRepaint()


def style_soil_exposed(layer):
    """The cut ground by the horizon it lies in (0.27): each area in its horizon's color, no outline."""
    from qgis.core import QgsSymbolLayer

    sym = QgsFillSymbol.createSimple({"color": "90,60,40,255", "outline_style": "no"})
    sym.symbolLayer(0).setDataDefinedProperty(
        QgsSymbolLayer.Property.PropertyFillColor, QgsProperty.fromField("colour")
    )
    layer.renderer().setSymbol(sym)


style_soil_exposed.version = 1


def _line_rgb(key) -> str:
    from .ridge_core import linework

    return ",".join(str(int(round(c * 255))) for c in linework.KINDS[key].rgb)


def style_cloud_hidden(layer):
    """A point cloud's hidden areas (0.105.56): a dashed grey outline over a faint fill, each with its name."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "120,120,120,35", "outline_color": "90,90,90,255", "outline_width": "0.5", "outline_style": "dash"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_cloud_hidden.version = 1


def style_clearings(layer):
    """Clearings (0.31): no fill, an outline in its kind of line's color (0.105.19: solid, its weight Interface ›
    Lines'), each labeled with its name."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": _line_rgb("clearing"), "outline_width": "1.75"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_clearings.version = 2

CLEARING_LIMITS = (
    ("Limit of clearing: trees", "clearing_limit"),
    ("Limit of clearing: point cloud", "clearing_limit_cloud"),
    ("Secondary: limit of clearing", "solar_secondary_limit"),
    *[(f"Solar access {pct}%", f"access_step_{pct}") for pct in (100, 90, 80, 70)],  # (0.105.45: its steps)
)  # fmt: skip  (0.105.45: the Secondary's)


def style_clearing_limits(layer):
    """The limits of clearing (0.105.15): no fill, a line round a solar clearing and what it cuts; 0.105.19: the
    trees' orange and the point cloud's blue, as Blender draws them."""
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory

    cats = [QgsRendererCategory(label, QgsFillSymbol.createSimple(
                {"color": "0,0,0,0", "outline_color": _line_rgb(key), "outline_width": "1.75"}), label)
            for label, key in CLEARING_LIMITS]  # fmt: skip
    layer.setRenderer(QgsCategorizedSymbolRenderer("label", cats))
    pal = QgsPalLayerSettings()  # (which it is: the trees', the point cloud's)
    pal.fieldName = "label"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_clearing_limits.version = 4


def weigh_clearing_limits(layer, project) -> None:
    """Each limit as wide as its kind of line is set (Interface › Lines; 0.105.19)."""
    from .ridge_core import linework

    r = layer.renderer() if layer is not None else None
    if r is None or not hasattr(r, "categories"):
        return
    keys, changed = dict(CLEARING_LIMITS), False
    for i, cat in enumerate(r.categories()):
        key = keys.get(str(cat.value()))
        if key is None:
            continue
        mm, sym = float(linework.kind(project, key).mm), cat.symbol().clone()
        if abs(sym.symbolLayer(0).strokeWidth() - mm) > 1e-9:
            sym.symbolLayer(0).setStrokeWidth(mm)
            r.updateCategorySymbol(i, sym)
            changed = True
    if changed:
        layer.triggerRepaint()


def style_solar_banana(layer):
    """The solar banana flat on the map (0.105.15): thin lines, dashed, each with its month or hour. 0.105.20 (Fen
    261222): a month's line in its month's color, summer to winter ("colour"), as Blender's banana; the labels along
    the lines, as large as the clearing's Label size says ("size", times QGIS's usual 10 points)."""
    from .compat import label_property, symbol_property

    symbol = QgsLineSymbol.createSimple({"line_color": "255,184,25", "line_width": "0.35", "line_style": "dash"})
    colour = QgsProperty.fromExpression("coalesce(\"colour\", '#FFB819')")
    symbol.symbolLayer(0).setDataDefinedProperty(symbol_property("StrokeColor"), colour)
    layer.renderer().setSymbol(symbol)
    pal = QgsPalLayerSettings()
    pal.fieldName = "label"
    # (0.105.20: along each line. The default, round a point, drew none of the months and hours on a line layer:
    # seen in QGIS 4.2's own renderer on the made-up site)
    try:
        pal.placement = Qgis.LabelPlacement.Line
    except AttributeError:  # QGIS 3.34
        pal.placement = QgsPalLayerSettings.Line
    fmt = pal.format()
    fmt.setSize(10.0)
    pal.setFormat(fmt)
    props = pal.dataDefinedProperties()
    props.setProperty(label_property("Size"), QgsProperty.fromExpression('10 * coalesce("size", 1)'))
    pal.setDataDefinedProperties(props)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_solar_banana.version = 2


def style_buildings(layer):
    """Buildings from a scan (0.32): a warm gray fill, a dark outline, each labeled with its name."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "190,180,170,200", "outline_color": "60,55,50", "outline_width": "0.5"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "name"
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_buildings.version = 1


def style_water(layer):
    """Water (0.95.0): a blue, a little see-through, labeled with its level."""
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"color": "40,110,190,170", "outline_color": "20,70,140", "outline_width": "0.3"}
    ))  # fmt: skip
    pal = QgsPalLayerSettings()
    pal.fieldName = "concat(name, ' ', format_number(level, 2))"
    pal.isExpression = True
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


style_water.version = 1


def style_wind(layer):
    """Wind (0.103.0): each square its own color (its "colour" field: what its study's Show says), no outline."""
    from qgis.core import QgsProperty, QgsSymbolLayer

    sym = QgsFillSymbol.createSimple({"color": "200,200,200,200", "outline_style": "no"})
    prop = getattr(getattr(QgsSymbolLayer, "Property", None), "FillColor", None)
    if prop is None:  # (QGIS 3.34: the older name)
        prop = QgsSymbolLayer.PropertyFillColor
    sym.symbolLayer(0).setDataDefinedProperty(prop, QgsProperty.fromField("colour"))
    layer.renderer().setSymbol(sym)


style_wind.version = 1


def style_water_flow(layer):
    """Water flow (0.95.0): where the water goes, a bright blue line with arrows down it."""
    from qgis.core import QgsLineSymbol

    sym = QgsLineSymbol.createSimple({"color": "15,105,240", "width": "0.7"})
    try:
        from qgis.core import QgsMarkerLineSymbolLayer, QgsMarkerSymbol

        arrows = QgsMarkerLineSymbolLayer.create({"interval": "6", "placement": "interval"})
        arrows.setSubSymbol(QgsMarkerSymbol.createSimple({"name": "arrowhead", "color": "15,105,240", "size": "2.2",
                                                           "outline_color": "15,105,240"}))  # fmt: skip
        sym.appendSymbolLayer(arrows)
    except Exception as e:  # (an older QGIS: the line alone, said in the log)
        from .ridge_core import log

        log.caught(e, "the water flow's arrows")
    layer.renderer().setSymbol(sym)


style_water_flow.version = 1


def style_snow(layer):
    """Snow depth (0.95.0): see-through where there is none, pale blue-white at a few inches, white at a foot,
    a cold blue in the drifts and piles."""
    from qgis.core import QgsColorRampShader, QgsRasterShader, QgsSingleBandPseudoColorRenderer

    ramp = QgsColorRampShader()
    ramp.setColorRampType(QgsColorRampShader.Type.Interpolated)
    items = []
    for value, colour, alpha in ((0.0, "#e8f0ff", 0), (0.25, "#e8f0ff", 150), (1.0, "#ffffff", 220),
                                 (3.0, "#a8c8f0", 235), (6.0, "#5a88c8", 245)):  # fmt: skip
        c = QColor(colour)
        c.setAlpha(alpha)
        items.append(QgsColorRampShader.ColorRampItem(value, c, f"{value:g} ft"))
    ramp.setColorRampItemList(items)
    ramp.setClip(False)
    shader = QgsRasterShader()
    shader.setRasterShaderFunction(ramp)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, shader)
    renderer.setClassificationMin(0.0)
    renderer.setClassificationMax(6.0)
    layer.setRenderer(renderer)


def seed_overlay_style(layer, role: str) -> bool:
    """Add a 'Ridge Overlay' named style to `layer.styleManager()` if not already present.

    Leaves the active style unchanged and never overwrites user edits to 'Ridge Overlay'.
    """
    mgr = layer.styleManager() if hasattr(layer, "styleManager") else None
    if mgr is None:
        return False
    base = ensure_default_style(layer)
    if OVERLAY_STYLE in mgr.styles():
        return False
    cur = mgr.currentStyle() or base
    base_style = mgr.style(base) if base in mgr.styles() else None
    added = (
        mgr.addStyle(OVERLAY_STYLE, base_style) if base_style is not None else mgr.addStyleFromLayer(OVERLAY_STYLE)
    )
    if not added:
        return False
    mgr.setCurrentStyle(OVERLAY_STYLE)
    try:
        from qgis.core import QgsSingleSymbolRenderer

        if role.startswith("terrain:") and role not in ("terrain:cutfill_outline", "terrain:new_contours"):
            layer.setOpacity(0.45 if role == "terrain:finished" else 0.5)
        elif role == "contours:finished":
            layer.setRenderer(
                QgsSingleSymbolRenderer(
                    QgsLineSymbol.createSimple({"color": "110,115,120", "width": "0.25", "line_style": "dash"})
                )
            )
            layer.setLabelsEnabled(False)
        elif role in ("plants", "plant_outlines", "plant_canopy", "planting_area_plants"):
            layer.setOpacity(0.55)
            if hasattr(layer, "setLabelsEnabled"):
                layer.setLabelsEnabled(False)
        elif hasattr(layer, "geometryType"):
            gt = layer.geometryType()
            if gt == Qgis.GeometryType.Polygon:
                layer.setRenderer(
                    QgsSingleSymbolRenderer(
                        QgsFillSymbol.createSimple(
                            {
                                "color": "120,125,130,30",
                                "outline_color": "95,100,105",
                                "outline_width": "0.35",
                                "outline_style": "dash",
                            }
                        )
                    )
                )
                layer.setOpacity(0.75)
                layer.setLabelsEnabled(False)
            elif gt == Qgis.GeometryType.Line:
                layer.setRenderer(
                    QgsSingleSymbolRenderer(
                        QgsLineSymbol.createSimple({"color": "105,110,115", "width": "0.3", "line_style": "dash"})
                    )
                )
                layer.setOpacity(0.75)
                layer.setLabelsEnabled(False)
            else:
                layer.setOpacity(0.55)
                layer.setLabelsEnabled(False)
    finally:
        mgr.setCurrentStyle(cur)
    return True
