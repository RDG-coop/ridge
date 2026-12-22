"""Terrain analyses in QGIS: each analysis's layers in its own group "Terrain analysis: <name>"
inside Terrain + Grading (Area, Baseline, and after a run, Sections and Cut and fill by band),
and the report bound into one PDF with Qt's own PDF writer.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely
from qgis.core import QgsFeature, QgsLayerTreeGroup, QgsProject

from . import styles
from .compat import geom_from_wkb, make_field
from .ridge_core.analysis import AnalysisDefinition
from .ridge_core.naming import Names

GROUP_MARK = "ridge/analysis"


class AnalysisLayers:
    """The layers of one analysis (display only: the area and baseline are set from a
    selected feature, so they can be drawn with any QGIS tool in any layer)."""

    def __init__(self, session, definition: AnalysisDefinition):
        self.s = session
        self.d = definition
        self.to_map = session.project.map_points  # local to map, with the map scale (0.11.1)

    @property
    def name(self) -> str:
        return Names.analysis(self.d.name)

    def find_group(self) -> QgsLayerTreeGroup | None:
        root = QgsProject.instance().layerTreeRoot()
        return next((g for g in root.findGroups(True) if g.customProperty(GROUP_MARK) == self.d.guid), None)

    def group(self) -> QgsLayerTreeGroup:
        g = self.find_group()
        if g is None:
            g = self.s.insert_group(self.s._subgroup("group:terrain"), self.name, self.s.RANK["analysis"])
            g.setCustomProperty(GROUP_MARK, self.d.guid)
        elif g.name() != self.name:
            g.setName(self.name)
        return g

    def shown(self) -> bool:
        g = self.find_group()
        return g is None or g.itemVisibilityChecked()

    def set_shown(self, on: bool):
        g = self.find_group()
        if g is not None:
            g.setItemVisibilityChecked(on)

    @staticmethod
    def remove_groups_except(guids: set):
        root = QgsProject.instance().layerTreeRoot()
        for g in root.findGroups(True):
            mark = g.customProperty(GROUP_MARK)
            if mark and mark not in guids and not g.findLayers():
                g.parent().removeChildNode(g)

    # ------------------------------------------------------------------ layers

    def _role(self, part):
        return f"analysis:{self.d.guid}:{part}"

    def load(self) -> set:
        group = self.group()
        roles = set()
        area, base, drawn = self.d.area, self.d.baseline, self.d.drawn_baseline is not None

        def area_feats(lyr):
            if area is None:
                return []
            f = QgsFeature(lyr.fields())
            f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.transform(area, self.to_map))))
            f.setAttributes([self.d.name])
            return [f]

        def base_feats(lyr):
            if base is None:
                return []
            f = QgsFeature(lyr.fields())
            f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.transform(base, self.to_map))))
            f.setAttributes(["drawn" if drawn else "automatic (the area's long axis)"])
            return [f]

        parts = [
            ("area", "Polygon", [make_field("name", "str")], area_feats, styles.style_analysis_area),
            ("baseline", "LineString", [make_field("source", "str")], base_feats, styles.style_analysis_baseline),
        ]
        res = self.s.analyses.analysis_result(self.d.guid)
        if res is not None:
            parts += [
                ("sections", "MultiLineString",
                 [make_field("number", "int"), make_field("station", "str"), make_field("distance", "float")],
                 self._section_feats(res), styles.style_analysis_sections),
                ("bands", "MultiPolygon", [make_field("band", "str"), make_field("kind", "str"),
                 make_field("volume", "float"), make_field("unit", "str"), make_field("depth", "int")],
                 self._band_feats(res),
                 styles.style_analysis_bands),
            ]  # fmt: skip
            # on the map without the report (0.18.7, Fen 261201): the band edges thick black, each net written
            view = self._map_view(res)
            parts += [
                ("band_contours", "MultiLineString", [make_field("elevation", "float")],
                 self._contour_feats(view), styles.style_analysis_band_contours),
                ("band_net", "Point", [make_field("band", "str"), make_field("net", "float"),
                 make_field("cut", "float"), make_field("fill", "float"), make_field("unit", "str"),
                 make_field("label", "str")],
                 self._net_feats(view), styles.style_analysis_band_net),
            ]  # fmt: skip
        for part, geom, fields, feats, style in parts:
            role = self._role(part)
            lyr = self.s._sync_vector(role, geom, Names.analysis_part(part), fields, feats, style, group)
            lyr.setReadOnly(True)
            roles.add(role)
        return roles

    def _map_view(self, res):
        from .ridge_core.analysis import map_view

        try:
            return map_view(res, self.s.project)
        except Exception as e:  # derived display only: said, the rest still drawn
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "the analysis's band contours and labels")
            return {"contours": [], "labels": []}

    def _contour_feats(self, view):
        def feats(lyr):
            out = []
            for level, lines in view["contours"]:
                parts = [g for g in shapely.get_parts(lines) if g.geom_type == "LineString"]
                if not parts:
                    continue
                f = QgsFeature(lyr.fields())
                g = shapely.transform(shapely.MultiLineString(parts), self.to_map)
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([round(float(level), 3)])
                out.append(f)
            return out

        return feats

    def _net_feats(self, view):
        def feats(lyr):
            out = []
            for pt, text, band, net, cut, fill, unit in view["labels"]:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.transform(pt, self.to_map))))
                f.setAttributes([band, round(float(net), 2), round(float(cut), 2), round(float(fill), 2), unit, text])
                out.append(f)
            return out

        return feats

    def _section_feats(self, res):
        from .ridge_core.report import station

        def feats(lyr):
            out = []
            for number, sec in enumerate(res.section_list, 1):  # the report's section numbers
                if sec.line is None or sec.line.is_empty:
                    continue
                f = QgsFeature(lyr.fields())
                g = shapely.transform(shapely.MultiLineString(list(shapely.get_parts(sec.line))), self.to_map)
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([number, station(sec.station), float(sec.station)])
                out.append(f)
            return out

        return feats

    def _band_feats(self, res):
        """Each band's cut and fill, shaded by depth as in the report (0.18.8, Fen 261201): pale
        where the cut or fill takes a sliver of the band's height, full color where it takes all
        of it (report.SHADES steps)."""
        from .ridge_core.report import SHADES, AnalysisReport

        rep = AnalysisReport(res, self.s.project)

        def feats(lyr):
            out = []
            rows = res.grid.rows(rep.conv)
            for k in range(len(res.bands)):
                height = float(res.bands.high[k] - res.bands.low[k]) or 1.0
                c, f_, tc, tf = res.grid_method.band_cells(k)
                for xy, t, kind, vol in ((c, tc, "cut", rows[k]["cut"]), (f_, tf, "fill", rows[k]["fill"])):
                    if not len(xy):
                        continue
                    step = np.minimum((np.clip(t / height, 0.0, 1.0) * SHADES).astype(int), SHADES - 1)
                    for sh in range(SHADES):
                        g = rep._cells(xy[step == sh])
                        if g.is_empty:
                            continue
                        g = shapely.MultiPolygon([p for p in shapely.get_parts(g) if p.geom_type == "Polygon"])
                        if g.is_empty:
                            continue
                        feat = QgsFeature(lyr.fields())
                        feat.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.transform(g, self.to_map))))
                        feat.setAttributes([res.bands.label(k), kind, round(float(vol), 2), rep.vol, sh])
                        out.append(feat)
            return out

        return feats


def load_all(session) -> tuple[set, set]:
    """(layer roles, analysis ids) for every analysis in the project."""
    roles, guids = set(), set()
    on = bool(getattr(getattr(session, "analyses", None), "analyses_on", False))
    for d in AnalysisDefinition.all(session.project):
        layers = AnalysisLayers(session, d)
        roles |= layers.load()
        guids.add(d.guid)
        # (0.70.0, Fen 261215: "Even when terrain analysis is fully turned off, the Cut and Fill by elevation
        # boundary and blue line still show": shown only while its switch is on, after every load too)
        hidden = getattr(session, "item_hidden", lambda *_a: False)("analyses", d.guid)
        layers.set_shown(on and not hidden)
    return roles, guids


class PdfBinder:
    """SVG pages bound into one PDF (tabloid, landscape) with Qt's PDF writer."""

    def __init__(self, path):
        self.path = Path(path)

    def bind(self, svgs) -> Path:
        from qgis.PyQt.QtCore import QMarginsF, QRectF
        from qgis.PyQt.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
        from qgis.PyQt.QtSvg import QSvgRenderer

        w = QPdfWriter(str(self.path))
        w.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.Tabloid), QPageLayout.Orientation.Landscape, QMarginsF(0, 0, 0, 0)
            )
        )
        w.setResolution(96)
        painter = QPainter(w)
        try:
            for i, svg in enumerate(svgs):
                if i:
                    w.newPage()
                r = QSvgRenderer(str(svg))
                page = w.pageLayout().paintRectPixels(w.resolution())
                r.render(painter, QRectF(0, 0, page.width(), page.height()))
        finally:
            painter.end()
        return self.path
