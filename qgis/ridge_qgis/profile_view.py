"""Profile view (0.10.0; Fen 261122: "use whats readily available"): QGIS's own elevation profile
canvas (QgsElevationProfileCanvas, the one behind View ▸ Elevation Profile) drawn along an Alignment: the
starting and ending terrain under it and its designed line by station. Editing stays in the panel
(the stations' grade points); this shows the result. Blender's own profile view is for later."""

from __future__ import annotations

from qgis.core import QgsCoordinateReferenceSystem, QgsGeometry, QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDockWidget, QVBoxLayout, QWidget

_OPEN = {}  # the views shown (kept so they aren't garbage-collected), by Linear


def layers_for(session) -> list:
    """What the view draws, top first: the designed lines, then the ending and starting terrain."""
    out = []
    for role in ("profiles", "terrain:finished", "terrain:existing"):
        lyr = session.layer(role)
        if lyr is None:
            continue
        if role.startswith("terrain") and hasattr(lyr, "elevationProperties"):
            props = lyr.elevationProperties()
            if hasattr(props, "setEnabled"):  # a raster: its band is the height
                props.setEnabled(True)
        out.append(lyr)
    return out


class ProfileView(QDockWidget):
    def __init__(self, dock, guid):
        from qgis.gui import QgsElevationProfileCanvas

        super().__init__(f"Ridge profile view: {self._title(dock, guid)}", dock)
        self.setObjectName("ridge_profile_view")
        self.dock, self.guid = dock, guid
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        self.canvas = QgsElevationProfileCanvas(w)
        lay.addWidget(self.canvas)
        self.setWidget(w)
        self.update_view()

    @staticmethod
    def _title(dock, guid):
        from .ridge_core import grading

        el = dock.session.project.model.by_guid(guid)
        return f"{grading.tag_of(el)} {el.Name or ''}".strip()

    def curve(self):
        """The Alignment's line in map coordinates, as graded (its fillet)."""
        from .ridge_core import stations

        s = self.dock.session
        lay = stations.layout(s.project, s.project.model.by_guid(self.guid))
        pts = ", ".join(f"{e} {n}" for e, n in s.project.map_points(lay.line))
        return QgsGeometry.fromWkt(f"LINESTRING({pts})")

    def layers(self) -> list:
        return layers_for(self.dock.session)

    def tolerance(self) -> float:
        return 1.0  # the designed line lies along the curve: drawn within this

    def update_view(self):
        s = self.dock.session
        self.canvas.setProject(QgsProject.instance())
        self.canvas.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{s.project.epsg}"))
        self.canvas.setLayers(self.layers())
        self.canvas.setProfileCurve(self.curve().constGet().clone())
        self.canvas.setTolerance(self.tolerance())
        self.canvas.refresh()
        self.canvas.zoomFull()


class SectionProfileView(ProfileView):
    """The same canvas along a section line (0.26, Fen 261204: "could open in QGIS's section
    feature"): the two terrains, and the plants within the section's depth (its tolerance)."""

    @staticmethod
    def _title(dock, guid):
        from .ridge_core.sectionviews import SectionLine

        return SectionLine.get(dock.session.project, guid).name

    def _section(self):
        from .ridge_core.sectionviews import SectionLine

        return SectionLine.get(self.dock.session.project, self.guid)

    def curve(self):
        g = self.dock.session.project.geom_to_map(self._section().line)
        return QgsGeometry.fromWkt(g.wkt)

    def tolerance(self) -> float:
        d = float(self._section().params["depth"])
        return d if d > 0 else 1.0

    def layers(self) -> list:
        s = self.dock.session
        plants = s.layer("plants")
        return ([plants] if plants is not None else []) + [x for x in layers_for(s) if x is not s.layer("profiles")]


WALL_LINES = {"Top of Wall": "150,30,30", "Bottom of Wall": "30,80,170", "Footing": "120,120,120"}


class WallProfileView(ProfileView):
    """A retaining wall's profile (0.59.0, Fen 261213: "Top and Bottom of wall in a profile view sounds amazing"):
    along the wall, its Top of Wall (red), its Bottom of Wall (blue: the ground at its face) and the bottom of its
    footing (gray, dashed), over the two terrains."""

    def wall_layer(self):
        from qgis.core import (
            Qgis,
            QgsCategorizedSymbolRenderer,
            QgsFeature,
            QgsLineSymbol,
            QgsRendererCategory,
            QgsVectorLayer,
        )

        s = self.dock.session
        lyr = QgsVectorLayer(f"LineStringZ?crs=EPSG:{s.project.epsg}&field=line:string", "Wall profile", "memory")
        feats = []
        for name, parts in s.alignments.wall_profile(self.guid).items():
            for pts in parts:
                xy = s.project.map_points(pts[:, :2])
                f = QgsFeature(lyr.fields())
                coords = ", ".join(f"{e} {n} {z}" for (e, n), z in zip(xy, pts[:, 2]))
                f.setGeometry(QgsGeometry.fromWkt(f"LINESTRINGZ({coords})"))
                f.setAttributes([name])
                feats.append(f)
        lyr.dataProvider().addFeatures(feats)
        cats = []
        for name, rgb in WALL_LINES.items():
            sym = QgsLineSymbol.createSimple({"color": rgb, "width": "0.6",
                                              "line_style": "dash" if name == "Footing" else "solid"})  # fmt: skip
            cats.append(QgsRendererCategory(name, sym, name))
        lyr.setRenderer(QgsCategorizedSymbolRenderer("line", cats))
        props = lyr.elevationProperties()
        props.setClamping(Qgis.AltitudeClamping.Absolute)
        if hasattr(props, "setRespectLayerSymbology"):
            props.setRespectLayerSymbology(True)
        self._wall = lyr  # (kept alive with the view)
        return lyr

    def layers(self) -> list:
        s = self.dock.session
        return [self.wall_layer()] + [x for x in layers_for(s) if x is not s.layer("profiles")]


def open_for(dock, guid, kind=None):
    """Open (or bring up to date) the profile view of an Alignment (or, kind SectionProfileView, of a
    section line)."""
    if kind is None:  # (0.59.0: a retaining wall's own)
        from .ridge_core import wallop

        el = dock.session.project.model.by_guid(guid)
        kind = WallProfileView if wallop.is_wall(el) else ProfileView
    view = _OPEN.get(guid)
    if view is None:
        view = kind(dock, guid)
        _OPEN[guid] = view
        iface = getattr(dock, "iface", None)
        if iface is not None:
            iface.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, view)
    else:
        view.update_view()
    view.show()
    view.raise_()
    return view
