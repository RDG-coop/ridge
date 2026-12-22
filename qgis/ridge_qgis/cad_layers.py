"""Linked CAD drawings in QGIS (0.19, Fen 261201): each drawing a group "CAD: <name>" under Context,
holding up to three layers (Lines, Hatches, Annotations), each with a "layer" field: the drawing's
own layer, styled by category with that layer's color, lineweight and linetype from the drawing.
The drawing's layers switched off in Ridge's list are left out; hatches and annotations only when
the drawing's options say so. Read only: the layers are display, never edited back.
"""

from __future__ import annotations

import json

import shapely
from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsFillSymbol,
    QgsLayerTreeGroup,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProject,
    QgsProperty,
    QgsRendererCategory,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

from .compat import geom_from_wkb, label_property, make_field
from .ridge_core import cad
from .ridge_core.naming import Names

GROUP_MARK = "ridge/cad"
PARTS = (
    (cad.LINES, "Lines", "MultiLineString"),
    (cad.HATCH, "Hatches", "MultiPolygon"),
    (cad.NOTES, "Annotations", "Point"),
)
NOTE_LINES = "Annotation lines"
STYLE_TAG = "ridge/cad_look"


def role(guid, kind) -> str:
    return f"cad:{guid}:{kind}"


def _group(session, link) -> QgsLayerTreeGroup:
    """The drawing's group; made (and shown or hidden as the list's eye says) the first time only:
    after that it is as you leave it in QGIS (Fen 261201: "so it doesnt reset them each time")."""
    name = Names.cad(link.Name)
    root = QgsProject.instance().layerTreeRoot()
    g = next((x for x in root.findGroups(True) if x.customProperty(GROUP_MARK) == link.GlobalId), None)
    if g is None:
        parent = session._subgroup("group:context")
        g = parent.insertGroup(0, name)
        g.setCustomProperty(GROUP_MARK, link.GlobalId)
        g.setItemVisibilityChecked(not session.item_hidden("cad", link.GlobalId))
    elif g.name() != name:
        g.setName(name)
    return g


def remove_groups_except(guids: set):
    root = QgsProject.instance().layerTreeRoot()
    for g in root.findGroups(True):
        mark = g.customProperty(GROUP_MARK)
        if mark and mark not in guids and not g.findLayers():
            g.parent().removeChildNode(g)


def find_group(guid):
    root = QgsProject.instance().layerTreeRoot()
    return next((x for x in root.findGroups(True) if x.customProperty(GROUP_MARK) == guid), None)


def _look(pieces, one=None) -> dict:
    """{look name (cad.style_key): (layer, color, width mm, dash or None, polyline width map units)}.
    one: the drawing's one color (0.34), in place of each look's."""
    out = {}
    for el in pieces:
        i = cad.piece_info(el)
        out.setdefault(cad.style_key(i), (i["Layer"], one or i["Color"], i["WidthMm"], i["Dash"], i["WidthMap"]))
    return out


def _style(kind, looks):
    """A layer's style: one category per look of each drawing layer (its lineweight, linetype and
    color, or a line's own: Fen 261201), labeled with the drawing layer's name."""
    cats = []
    for key, (layer, colour, width, dash, wmap) in sorted(looks.items()):
        c = QColor(colour)
        if kind == cad.HATCH:
            sym = QgsFillSymbol.createSimple({"color": f"{c.red()},{c.green()},{c.blue()},90", "outline_style": "no"})
        elif kind == cad.NOTES:
            sym = QgsMarkerSymbol.createSimple({"name": "circle", "size": "0", "color": "0,0,0,0",
                                                "outline_style": "no"})  # fmt: skip
        else:
            props = {"color": colour, "width": f"{max(float(width), 0.05):g}", "capstyle": "round"}
            sym = QgsLineSymbol.createSimple(props)
            if wmap and wmap > 0:  # a polyline's own width: in the drawing's lengths
                sym.setWidth(float(wmap))
                sym.setWidthUnit(Qgis.RenderUnit.MapUnits)
            if dash:
                sl = sym.symbolLayer(0)
                sl.setUseCustomDashPattern(True)
                sl.setCustomDashVector([float(d) for d in dash])
                sl.setCustomDashPatternUnit(Qgis.RenderUnit.MapUnits)  # (the drawing's own lengths)
        cats.append(QgsRendererCategory(key, sym, layer))
    return QgsCategorizedSymbolRenderer("style", cats)


def _labels(layer):
    """Each text at its place, its size, turn and color as in the drawing."""
    s = QgsPalLayerSettings()
    s.fieldName = "text"
    s.isExpression = False
    fmt = QgsTextFormat()
    fmt.setSizeUnit(Qgis.RenderUnit.MapUnits)
    fmt.setSize(1.0)
    s.setFormat(fmt)
    s.placement = Qgis.LabelPlacement.OverPoint
    props = s.dataDefinedProperties()
    props.setProperty(label_property("Size"), QgsProperty.fromField("height"))
    props.setProperty(label_property("LabelRotation"), QgsProperty.fromExpression('-degrees("rotation")'))
    props.setProperty(label_property("Color"), QgsProperty.fromField("colour"))
    s.setDataDefinedProperties(props)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


def load(session, link) -> set:
    """The drawing's layers in its group, as its options and its list say. Returns the roles."""
    p = session.project
    pieces = [x for x in cad.pieces(p, link) if cad.shown(link, x)]
    roles = set()
    by_kind = {}
    for el in pieces:
        by_kind.setdefault(cad.piece_info(el)["Kind"], []).append(el)
    if not by_kind:
        return roles
    group = _group(session, link)
    for kind, label, geom in PARTS:
        els = by_kind.get(kind) or []
        if not els:
            continue
        looks = _look(els, cad.one_color(link))
        if kind == cad.NOTES:
            roles |= _load_notes(session, link, group, els, looks)
            continue
        fields = [make_field("layer", "str"), make_field("style", "str")]

        def feats(lyr, els=els, kind=kind):
            out = []
            for el in els:
                info = cad.piece_info(el)
                name = info["Layer"]
                lines = cad.piece_lines(p, el)
                if not lines:
                    continue
                if kind == cad.HATCH:
                    polys = [shapely.Polygon(p.map_points(xy)[:, :2]) for xy, _c in lines if len(xy) >= 3]
                    g = shapely.make_valid(shapely.MultiPolygon([q for q in polys if q.is_valid])) if polys else None
                    parts = [q for q in shapely.get_parts(g) if q.geom_type == "Polygon"] if g is not None else []
                    if not parts:
                        continue
                    g = shapely.MultiPolygon(parts)
                else:
                    g = shapely.MultiLineString([p.map_points(xy)[:, :2] for xy, _c in lines])
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([name, cad.style_key(info)])
                out.append(f)
            return out

        r = role(link.GlobalId, kind)
        lyr = session._sync_vector(r, geom, label, fields, feats, lambda layer: None, group)
        _restyle(lyr, kind, looks, cad.one_color(link))
        lyr.setReadOnly(True)
        roles.add(r)
    return roles


def _restyle(lyr, kind, looks, one=None):
    """Styled from the drawing only when the drawing's looks changed: a style changed by hand in QGIS
    is kept, through reloads and reopening (Fen 261201: "so it doesnt reset them each time"); it is
    what Blender follows. What was applied is remembered in the QGIS project as well as on the layer."""
    key = json.dumps(sorted(looks) + ([one] if one else []))  # (one color, 0.34: restyled when it's switched)
    entry = f"cadlook/{lyr.customProperty('ridge/role') or lyr.id()}".replace(":", "_")
    applied, _ok = QgsProject.instance().readEntry("ridge", entry, "")
    if lyr.customProperty(STYLE_TAG) == key or (applied == key and lyr.renderer().type() == "categorizedSymbol"):
        lyr.setCustomProperty(STYLE_TAG, key)
        return
    lyr.setRenderer(_style(kind, looks))
    lyr.setCustomProperty(STYLE_TAG, key)
    QgsProject.instance().writeEntry("ridge", entry, key)
    lyr.triggerRepaint()


def _load_notes(session, link, group, els, looks) -> set:
    p = session.project
    roles = set()
    lines = [(el, cad.piece_lines(p, el)) for el in els]
    if any(ls for _e, ls in lines):
        fields = [make_field("layer", "str"), make_field("style", "str")]

        def lfeats(lyr):
            out = []
            for el, ls in lines:
                if not ls:
                    continue
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiLineString([p.map_points(xy)[:, :2]
                                                                                    for xy, _c in ls]))))  # fmt: skip
                info = cad.piece_info(el)
                f.setAttributes([info["Layer"], cad.style_key(info)])
                out.append(f)
            return out

        r = role(link.GlobalId, "annotation_lines")
        lyr = session._sync_vector(r, "MultiLineString", NOTE_LINES, fields, lfeats, lambda layer: None, group)
        _restyle(lyr, cad.LINES, looks, cad.one_color(link))
        lyr.setReadOnly(True)
        roles.add(r)
    fields = [make_field("layer", "str"), make_field("text", "str"), make_field("height", "float"),
              make_field("rotation", "float"), make_field("colour", "str")]  # fmt: skip

    def tfeats(lyr):
        out = []
        for el in els:
            info = cad.piece_info(el)
            name, colour = info["Layer"], cad.one_color(link) or info["Color"]
            for x, y, h, rot, text in cad.piece_texts(el):
                e, n = p.to_map_xy(x, y)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.Point(e, n))))
                f.setAttributes([name, text, float(h * p.map_scale), float(rot), colour])
                out.append(f)
        return out

    r = role(link.GlobalId, cad.NOTES)
    lyr = session._sync_vector(r, "Point", "Annotations", fields, tfeats, lambda layer: None, group)
    if lyr.customProperty(STYLE_TAG) != "notes":
        lyr.setRenderer(_style(cad.NOTES, looks))
        _labels(lyr)
        lyr.setCustomProperty(STYLE_TAG, "notes")
    lyr.setReadOnly(True)
    roles.add(r)
    return roles


def load_all(session) -> tuple[set, set]:
    roles, guids = set(), set()
    for link in cad.links(session.project):
        guids.add(link.GlobalId)
        try:
            roles |= load(session, link)
        except Exception as e:  # one drawing that can't be drawn never stops the rest
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, f"drawing the linked drawing {link.Name}")
            roles |= {r for r in session.layers if r.startswith(f"cad:{link.GlobalId}:")}
    return roles, guids
