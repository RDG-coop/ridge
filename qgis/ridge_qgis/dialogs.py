"""Dialogs."""

from __future__ import annotations

from qgis.core import Qgis, QgsProject, QgsRectangle, QgsVectorLayer
from qgis.gui import QgsCollapsibleGroupBox, QgsFieldComboBox, QgsFileWidget, QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

TRIANGLE_WARNING = 6_000_000


class NewProjectDialog(QDialog):
    """Collects NewProjectParams. Layers are taken from the current QGIS project."""

    WHOLE_DEM = 2  # index in the Working area dropdown

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.setWindowTitle("New Ridge project")
        self.setMinimumWidth(480)
        form = QFormLayout()

        self.name = QLineEdit(QgsProject.instance().baseName() or "Ridge project")
        self.name.setToolTip("The project's name, as it shows in the panel and in the IFC")
        form.addRow("Project name", self.name)

        self.path = QgsFileWidget()
        self.path.setToolTip("Where the project's IFC file is saved")
        self.path.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self.path.setFilter("IFC files (*.ifc)")
        # QgsFileWidget stretches vertically on macOS (a tall gap in the form): keep it one line high
        self.path.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        form.addRow("Save as (.ifc)", self.path)

        self.dem = QgsMapLayerComboBox()
        self.dem.setToolTip(
            "The raster of ground heights the existing terrain is built from; it is referenced, not copied"
        )
        self.dem.setFilters(Qgis.LayerFilter.RasterLayer)
        form.addRow("Existing terrain (DEM)", self.dem)
        # or start from a point cloud: its ground becomes the DEM (RDG request 0.7.0)

        self.point_cloud_path = ""
        self.from_cloud = QPushButton("…or make the DEM from a point cloud")
        self.from_cloud.setToolTip(
            "Its ground points (classified, or found with PDAL) become the DEM, in the project's CRS; "
            "the point cloud is added to the project as a survey"
        )
        self.from_cloud.clicked.connect(self._dem_from_cloud)
        form.addRow("", self.from_cloud)

        self.survey_date = QLineEdit("")
        self.survey_date.setToolTip(
            "When the DEM's survey was flown or measured (kept with the terrain; may be left empty)"
        )
        self.survey_date.setPlaceholderText("e.g. 2023-04-15 (when the DEM's survey was captured)")
        form.addRow("DEM survey date", self.survey_date)

        self.extent = QComboBox()
        self.extent.setToolTip(
            "How much of the DEM the project takes in. Current map view: what the map shows now. Selected "
            "context and plant layers + margin: just round those layers. Whole DEM: all of it"
        )
        self.extent.addItems(["Current map view", "Selected context and plant layers + margin", "Whole DEM"])
        self.extent.setCurrentIndex(self.WHOLE_DEM)  # RDG request 261120: the usual choice
        form.addRow("Working area", self.extent)
        # accuracy zones: fine terrain where the design is, lighter beyond
        self.zoned = QCheckBox("Zoned terrain (recommended)")
        self.zoned.setChecked(True)
        self.zoned.setToolTip(
            "Fine terrain in the project area (or, if none is chosen, round the terrain operations), 1 ft on the "
            "rest of the property, 3 ft beyond: small files, quick to open. Untick for survey accuracy "
            "everywhere. Changeable later in Survey: Terrain; nothing is lost."
        )
        form.addRow("Terrain detail", self.zoned)
        self.property_layer = QgsMapLayerComboBox()
        self.property_layer.setFilters(Qgis.LayerFilter.PolygonLayer | Qgis.LayerFilter.LineLayer)
        self.property_layer.setAllowEmptyLayer(True, "(choose the property boundary)")
        self.property_layer.setLayer(_likely_property_layer())
        self.property_layer.setToolTip("Polygons or closed lines. Added to the project as a context layer.")
        form.addRow("Property boundary", self.property_layer)
        self.area_layer = QgsMapLayerComboBox()
        self.area_layer.setFilters(Qgis.LayerFilter.PolygonLayer | Qgis.LayerFilter.LineLayer)
        self.area_layer.setAllowEmptyLayer(True, "(none: made round the terrain operations, 25 ft out)")
        self.area_layer.setLayer(None)
        self.area_layer.setToolTip(
            "Optional. Where the design happens, at full detail. Grading outside it grows it automatically."
        )
        form.addRow("Project area (optional)", self.area_layer)
        self.zoned.toggled.connect(lambda on: (self.property_layer.setEnabled(on), self.area_layer.setEnabled(on)))

        # Advanced: every setting the zones need, at their defaults
        self.advanced = QgsCollapsibleGroupBox("Advanced")
        adv = QFormLayout(self.advanced)
        self.margin = QDoubleSpinBox()
        self.margin.setToolTip("Extra ground kept round the extent chosen above, in project units")
        self.margin.setRange(0, 100000)
        self.margin.setValue(250)
        self.margin.setSuffix(" (CRS units)")
        adv.addRow("Working area margin", self.margin)

        self.tile = QDoubleSpinBox()
        self.tile.setToolTip(
            "The size of the squares the terrain is stored in; smaller squares rebuild faster after a "
            "small change, larger ones make a lighter file"
        )
        self.tile.setRange(10, 10000)
        self.tile.setValue(100)
        self.tile.setSuffix(" (CRS units)")  # units on every input (Fen 0.9.0)
        adv.addRow("Terrain tile size", self.tile)

        self.tolerance = QDoubleSpinBox()
        self.tolerance.setDecimals(3)
        self.tolerance.setRange(0.0, 10.0)
        self.tolerance.setSingleStep(0.05)
        from .ridge_core.terrain_display import NEW_PROJECT_FT as _new  # (0.90.0: Fen's defaults)

        self.tolerance.setValue(_new["exact"]["project"]["tolerance"])
        self.tolerance.setSuffix(" (CRS units)")
        self.tolerance.setToolTip(
            "Existing terrain in the project area stays within this vertical distance of the DEM "
            "(CRS units). 0 keeps every DEM cell (very large files). Graded areas are "
            "always full resolution."
        )
        adv.addRow("Project area tolerance", self.tolerance)
        self.tolerance.valueChanged.connect(self._estimate)
        self.prop_tolerance = _spin(
            _new["exact"]["property"]["tolerance"],
            "Existing terrain on the rest of the property stays within this of the DEM.",
        )
        self.prop_tolerance.setSuffix(" (CRS units)")
        adv.addRow("Property tolerance", self.prop_tolerance)
        self.back_tolerance = _spin(
            _new["exact"]["background"]["tolerance"],
            "Existing terrain beyond the property stays within this of the DEM.",
        )
        self.back_tolerance.setSuffix(" (CRS units)")
        adv.addRow("Surroundings tolerance", self.back_tolerance)
        self.buffer = QDoubleSpinBox()
        self.buffer.setRange(0, 10000)
        self.buffer.setValue(0)
        self.buffer.setSuffix(" (CRS units)")
        self.buffer.setToolTip(
            "Treat this much beyond the property line as property (and, with no project area, as "
            "project area): useful when grading or views reach a little past the line."
        )
        adv.addRow("Buffer around property line", self.buffer)
        from .ridge_core.units import VERTICAL_DATUMS

        self.vertical_datum = QComboBox()  # the usual datums to pick from, or type another
        self.vertical_datum.setEditable(True)
        self.vertical_datum.addItems(list(VERTICAL_DATUMS))
        for i, about in enumerate(VERTICAL_DATUMS.values()):
            self.vertical_datum.setItemData(i, about, Qt.ItemDataRole.ToolTipRole)
        self.vertical_datum.setCurrentText("")
        self.vertical_datum.setToolTip(
            "A label saying what the DEM's elevations are measured from (NAVD88 for nearly all US "
            "lidar). Ridge suggests it from the DEM's coordinate system; pick another or type your "
            "own. It is recorded in the IFC so surveyors and other software know. It changes no numbers."
        )
        self._datum_chosen = False
        self.vertical_datum.activated.connect(lambda _i: setattr(self, "_datum_chosen", True))
        self.vertical_datum.lineEdit().textEdited.connect(lambda _t: setattr(self, "_datum_chosen", True))
        adv.addRow("Vertical datum", self.vertical_datum)
        self.dem.layerChanged.connect(lambda _layer: self._suggest_vertical_datum())
        self._suggest_vertical_datum()
        self.advanced.setCollapsed(True)

        self.context = QListWidget()
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and layer.isSpatial():
                item = QListWidgetItem(layer.name())
                item.setData(Qt.ItemDataRole.UserRole, layer.id())
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
                self.context.addItem(item)
        rows = max(3, min(self.context.count(), 6))
        self.context.setFixedHeight(rows * (self.context.sizeHintForRow(0) if self.context.count() else 18) + 6)
        holder = QVBoxLayout()
        holder.setContentsMargins(0, 0, 0, 0)
        holder.addWidget(self.context)
        picks = QHBoxLayout()  # (Fen 261203: "can there be a select all and select none option?")
        self.select_all = QPushButton("Select all")
        self.select_all.setToolTip("Ticks every layer in the list above")
        self.select_none = QPushButton("Select none")
        self.select_none.setToolTip("Unticks every layer in the list above")
        self.select_all.clicked.connect(lambda: self._tick_all(True))
        self.select_none.clicked.connect(lambda: self._tick_all(False))
        picks.addWidget(self.select_all)
        picks.addWidget(self.select_none)
        picks.addStretch(1)
        holder.addLayout(picks)
        form.addRow("Context layers", holder)

        self.plants = QgsMapLayerComboBox()
        self.plants.setToolTip("A point layer of existing plants to bring in, one plant a point (optional)")
        self.plants.setFilters(Qgis.LayerFilter.PointLayer)
        self.plants.setAllowEmptyLayer(True)
        self.plants.setLayer(None)
        form.addRow("Plants (points)", self.plants)
        self.species = QgsFieldComboBox()
        self.species.setToolTip("The field of that layer holding each plant's species name")
        self.plants.layerChanged.connect(self.species.setLayer)
        form.addRow("Species field", self.species)
        # 0.27 (Fen 261204): the soil survey over the site, an optional step (it can be brought in later too)
        self.soils = QgsFileWidget()
        self.soils.setStorageMode(QgsFileWidget.StorageMode.GetDirectory)
        self.soils.setDialogTitle("The state's gSSURGO geodatabase (a folder ending .gdb)")
        self.soils.setToolTip(
            "Optional: the USDA's soil survey for the state (gSSURGO_XX.gdb). Ridge reads the soil map units over "
            "the site and their horizons; Terrain › Soils brings it in later just as well"
        )
        self.soils.setMaximumHeight(self.name.sizeHint().height() + 6)
        form.addRow("Soil survey (optional)", self.soils)

        self.estimate = QLabel("")
        self.estimate.setWordWrap(True)
        for w in (self.dem.layerChanged, self.extent.currentIndexChanged, self.margin.valueChanged):
            w.connect(self._estimate)
        self.context.itemChanged.connect(self._estimate)
        self.zoned.toggled.connect(self._estimate)
        self.property_layer.layerChanged.connect(self._estimate)
        self.area_layer.layerChanged.connect(self._estimate)
        self.plants.layerChanged.connect(self._estimate)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(6)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.advanced)
        lay.addWidget(self.estimate)
        lay.addStretch(1)
        lay.addWidget(buttons)
        self._estimate()
        self.context.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # a collapsed group box only gives up its height once shown: fit the dialog then,
        # and again whenever Advanced opens or closes
        self.advanced.collapsedStateChanged.connect(lambda _c: QTimer.singleShot(0, self._fit))

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        self.resize(max(self.width(), self.minimumWidth()), self.minimumSizeHint().height())

    def _tick_all(self, on):
        """Tick (or untick) every context layer."""
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for i in range(self.context.count()):
            self.context.item(i).setCheckState(state)

    def context_layers(self):
        """Layers ticked as context."""
        out = []
        for i in range(self.context.count()):
            item = self.context.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                lyr = QgsProject.instance().mapLayer(item.data(Qt.ItemDataRole.UserRole))
                if lyr is not None and lyr != self.plants.currentLayer():
                    out.append(lyr)
        return out

    def working_extent(self):
        """The working area in the DEM's CRS, or None."""
        dem = self.dem.currentLayer()
        if dem is None:
            return None
        crs = dem.crs()
        choice = self.extent.currentIndex()
        if choice == self.WHOLE_DEM:
            r = dem.extent()
        elif choice == 0:
            canvas = self.iface.mapCanvas() if self.iface else None
            if canvas is None:
                return None
            from qgis.core import QgsCoordinateTransform

            r = QgsCoordinateTransform(
                canvas.mapSettings().destinationCrs(), crs, QgsProject.instance()
            ).transformBoundingBox(canvas.extent())
        else:
            layers = self.context_layers() + ([self.plants.currentLayer()] if self.plants.currentLayer() else [])
            if not layers:
                return None
            from qgis.core import QgsCoordinateTransform

            r = QgsRectangle()
            r.setNull()
            for lyr in layers:
                e = QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance()).transformBoundingBox(lyr.extent())
                r.combineExtentWith(e)
            r.grow(self.margin.value())
        r = r.intersect(dem.extent())
        return (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())

    def _estimate(self, *_):
        dem, ext = self.dem.currentLayer(), self.working_extent()
        self.triangle_estimate = 0
        if dem is None or ext is None:
            self.estimate.setText("Choose a DEM and a working area.")
            return
        from .qgis_io import dem_cell_count

        full = 2 * dem_cell_count(dem.source(), ext)
        # measured on lidar ground DEMs: about 10% of cells at 0.25 ft, more at tighter tolerances
        tol = self.tolerance.value() if hasattr(self, "tolerance") else 0.25
        frac = 1.0 if tol <= 0 else min(1.0, 0.095 * (0.25 / tol) ** 1.2)
        w, h = ext[2] - ext[0], ext[3] - ext[1]
        fine = self._fine_extent(dem.crs(), ext) if self.zoned.isChecked() else None
        if fine is not None:  # zoned: fine only in the project area (or property), light beyond
            share = min(1.0, fine / max(w * h, 1.0))
            tris = int(full * frac * share + full * 0.004)
            where = "project area" if self.area_layer.currentLayer() else "property"
        else:
            tris = int(full * frac)
        self.triangle_estimate = tris
        how = f"zoned, fine detail in the {where}" if fine is not None else "at this tolerance"
        msg = (
            f"Working area {w:,.0f} x {h:,.0f}: {full:,} triangles at full DEM resolution; "
            f"about {tris:,} {how} (~{tris * 52 / 1e6:,.0f} MB of IFC). Estimate only."
        )
        if tris > TRIANGLE_WARNING:
            mb = tris * 54 / 1e6
            msg += (
                f" That is large (about {mb:,.0f} MB of IFC). Consider a smaller area; you will be asked to confirm."
            )
        self.estimate.setText(msg)

    def _fine_extent(self, crs, ext):
        """Area of the project area (or property) layer's extent within the working area, or None."""
        from qgis.core import QgsCoordinateTransform

        lyr = self.area_layer.currentLayer() or self.property_layer.currentLayer()
        if lyr is None:
            return None
        r = QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance()).transformBoundingBox(lyr.extent())
        r.grow(self.buffer.value())
        r = r.intersect(QgsRectangle(*ext))
        return max(r.width() * r.height(), 0.0)

    def _dem_from_cloud(self, _checked=False, cloud_dialog=None):
        """Make a ground DEM from a point cloud and choose it as the DEM."""
        from qgis.core import QgsRasterLayer
        from qgis.PyQt.QtWidgets import QMessageBox, QProgressDialog

        from . import pdal

        d = cloud_dialog or PointCloudDemDialog(self)
        if cloud_dialog is None and not d.exec():
            return None
        src = d.path.filePath()
        if not src:
            return None
        from pathlib import Path

        target = QgsProject.instance().crs()
        ifc = self.path.filePath()
        folder = Path(ifc).parent if ifc else Path(src).parent
        out = folder / f"{Path(src).name.split('.')[0]}_ground_dem.tif"
        bar = QProgressDialog("Making the ground DEM…", None, 0, 100, self)
        bar.setWindowTitle("Ridge")
        bar.setMinimumDuration(0)

        def progress(pct, text=None):
            bar.setValue(int(pct))
            if text:
                bar.setLabelText(f"{text}  {int(pct)}%")
            from qgis.PyQt.QtWidgets import QApplication

            QApplication.processEvents()

        try:
            r = pdal.ground_dem_from_cloud(src, out, target, d.z_scale(), d.resolution.value(), progress)
        except Exception as e:
            bar.close()
            QMessageBox.warning(self, "Ridge", f"No DEM was made from the point cloud:\n\n{e}")
            return None
        bar.close()
        lyr = QgsRasterLayer(str(out), Path(out).stem)
        if not lyr.isValid():
            QMessageBox.warning(self, "Ridge", f"The ground DEM was written ({out}) but QGIS couldn't open it.")
            return None
        QgsProject.instance().addMapLayer(lyr)
        self.dem.setLayer(lyr)
        self.point_cloud_path = src
        how = "its classified ground" if r["classified"] else "ground found with PDAL (none was classified)"
        self.survey_date.setPlaceholderText(f"Ground DEM from {Path(src).name}: {r['ground_points']:,} points, {how}")
        return r

    def _suggest_vertical_datum(self):
        """Prefill the vertical datum from the DEM's CRS, unless the person has typed their own."""
        from . import qgis_io
        from .ridge_core.units import suggest_vertical_datum

        dem = self.dem.currentLayer()
        if dem is None or self._datum_chosen:
            return
        try:
            epsg = qgis_io.epsg_of(dem.crs())
        except ValueError:  # a CRS without an EPSG code: nothing to suggest, the person types it
            epsg = None
        self.vertical_datum.setCurrentText(suggest_vertical_datum(epsg) if epsg else "")

    def params(self):
        """The dialog's choices as NewProjectParams."""
        from .session import NewProjectParams

        dem = self.dem.currentLayer()
        path = self.path.filePath()
        if path and not path.lower().endswith(".ifc"):
            path += ".ifc"
        return NewProjectParams(
            name=self.name.text().strip() or "Ridge project",
            path=path,
            dem_path=dem.source(),
            crs=dem.crs(),
            extent=self.working_extent(),
            tile_size=self.tile.value(),
            tolerance=self.tolerance.value(),
            survey_date=self.survey_date.text().strip(),
            context_layers=self.context_layers(),
            plant_layer=self.plants.currentLayer(),
            species_field=self.species.currentField() or "Species",
            zoned=self.zoned.isChecked(),
            property_layer=self.property_layer.currentLayer() if self.zoned.isChecked() else None,
            area_layer=self.area_layer.currentLayer() if self.zoned.isChecked() else None,
            property_buffer=self.buffer.value(),
            zone_tolerances={"property": self.prop_tolerance.value(), "background": self.back_tolerance.value()},
            vertical_datum=self.vertical_datum.currentText().strip(),
        )

    def accept(self):
        outline = self.property_layer.currentLayer() or self.area_layer.currentLayer()
        if self.zoned.isChecked() and outline is None:
            from qgis.PyQt.QtWidgets import QMessageBox

            QMessageBox.warning(
                self,
                "Ridge",
                "Choose the property boundary layer for zoned terrain, or untick Zoned terrain "
                "to keep all terrain at survey accuracy.",
            )
            return
        super().accept()


def _spin(value, tip):
    w = QDoubleSpinBox()
    w.setDecimals(3)
    w.setRange(0.0, 50.0)
    w.setSingleStep(0.25)
    w.setValue(value)
    w.setToolTip(tip + " Vertical, in CRS units.")
    return w


def _likely_property_layer():
    """The project's likeliest property boundary layer (by name), or None."""
    for layer in QgsProject.instance().mapLayers().values():
        n = layer.name().lower()
        if isinstance(layer, QgsVectorLayer) and any(k in n for k in ("property", "boundary", "parcel")):
            return layer
    return None


class NameDialog(QDialog):
    """Ask for a name (and optionally a parent state)."""

    def __init__(self, title, label, default="", choices=None, parent=None, choice_label="Based on"):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        self.text = QLineEdit(default)
        form.addRow(label, self.text)
        self.choice = None
        if choices:
            self.choice = QComboBox()
            for sid, name in choices:
                self.choice.addItem(name, sid)
            form.addRow(choice_label, self.choice)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        form.addRow(b)


class SurveyDialog(QDialog):
    """Date, note and phase for a new survey (e.g. a laser scan)."""

    def __init__(self, filename, parent=None):
        super().__init__(parent)
        import datetime

        self.setWindowTitle(f"Add survey: {filename}")
        form = QFormLayout(self)
        self.date = QLineEdit(datetime.date.today().isoformat())
        self.note = QLineEdit("")
        self.note.setToolTip("Anything worth remembering about this survey (who made it, how)")
        self.phase = QLineEdit("Existing conditions")
        self.phase.setToolTip("The phase the survey shows the site in")
        form.addRow("Survey date", self.date)
        form.addRow("Note", self.note)
        form.addRow("Phase", self.phase)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        form.addRow(b)


def tin_source_layers() -> list:
    """The layers a TIN can take its breaks, spots and boundary from: the QGIS project's own vector layers,
    and Ridge's context and linked CAD layers (0.23.1, Fen 261203: "when Im trying to put TIN inputs in i get
    no options": since 0.22 a layer pulled into Ridge leaves the Layers panel, so its features are only in
    Ridge's context layer). Ridge's other layers (its terrain, grading, plants) are left out."""
    out = []
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer, QgsVectorLayer):
            continue
        role = str(layer.customProperty("ridge/role") or "")
        if role and not role.startswith(("context:", "cad:")):
            continue
        out.append(layer)
    return out


def elevation_name(name: str) -> bool:
    """Whether a field's name says it holds elevations ("ELEV", "Contour", "z", "Height_ft"; not "fid",
    "size" or "zone")."""
    import re

    low = name.lower()
    words = [w for w in re.split(r"[^a-z]+", low) if w]
    return "z" in words or any(w.startswith(k) for w in words for k in ("elev", "contour", "height", "hgt", "zval"))


class TinInputsDialog(QDialog):
    """Choose layers to add to a TIN: lines become breaks, points spot elevations, polygons
    the boundary. Elevations come from each feature's Z unless a field is chosen."""

    def __init__(self, parent=None, name: str | None = "", boundary_only=False):
        """boundary_only: the "Add TIN boundary…" form, listing polygon and line layers; each
        polygon or closed line becomes the TIN's edge (RDG request 261120)."""
        from qgis.core import QgsWkbTypes
        from qgis.PyQt.QtWidgets import QGridLayout, QLabel, QLineEdit

        super().__init__(parent)
        self.boundary_only = boundary_only
        self.setWindowTitle("Ridge: TIN boundary" if boundary_only else "Ridge: TIN inputs")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = None
        if name is not None:
            self.name_edit = QLineEdit(name)
            self.name_edit.setToolTip("The name it has in the project; empty: the source layer's name")
            self.name_edit.setPlaceholderText("the source layer's name")
            form.addRow("TIN name", self.name_edit)
        lay.addLayout(form)
        info = QLabel(
            "Tick the layer holding the TIN's edge. Each polygon or closed line becomes the boundary: the "
            "TIN reshapes the ground inside it only (holes let the starting terrain through). It replaces "
            "the edge Ridge works out by itself from the breaks and spots. Its elevations are not used."
            if boundary_only
            else "Lines become breaks (contours too), points become spot elevations, polygons the boundary "
            "(holes let the starting terrain through). Elevations come from the geometry's Z unless you "
            "choose the field that holds them. Tick none for an empty TIN to draw its breaks and spots in."
        )
        info.setWordWrap(True)
        lay.addWidget(info)
        grid = QGridLayout()
        grid.addWidget(QLabel("<b>Layer</b>"), 0, 0)
        grid.addWidget(QLabel("<b>Elevation</b>"), 0, 1)
        self.rows = []
        n = 1
        for layer in tin_source_layers():
            if boundary_only and layer.geometryType() not in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line):
                continue
            role = str(layer.customProperty("ridge/role") or "")
            check = QCheckBox(layer.name() + (" (Ridge context)" if role.startswith("context:") else
                                              " (linked CAD)" if role.startswith("cad:") else ""))  # fmt: skip
            combo = QComboBox()
            combo.setToolTip("Where this layer's heights come from: its own Z, or a number field (contour elevation)")
            has_z = QgsWkbTypes.hasZ(layer.wkbType())
            if boundary_only:
                closed = layer.geometryType() == Qgis.GeometryType.Polygon
                combo.addItem("(boundary)" if closed else "(closed lines become the boundary)", None)
                combo.setEnabled(False)
            elif layer.geometryType() != Qgis.GeometryType.Polygon:
                combo.addItem("Geometry Z" if has_z else "(choose a field)", None)
                for f in layer.fields():
                    if f.isNumeric():
                        combo.addItem(f.name(), f.name())
                if not has_z:  # only a field named as an elevation is chosen for you (Fen 261208: the first
                    # numeric field, "fid", was taken silently and the TIN built hundreds of feet off)
                    k = next((k for k in range(1, combo.count()) if elevation_name(combo.itemText(k))), 0)
                    combo.setCurrentIndex(k)
            else:
                combo.addItem("(boundary)", None)
                combo.setEnabled(False)
            grid.addWidget(check, n, 0)
            grid.addWidget(combo, n, 1)
            self.rows.append((layer, check, combo))
            n += 1
        lay.addLayout(grid)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def name(self) -> str:
        """The name typed, else the source layer's name (several: joined with +)."""
        typed = self.name_edit.text().strip() if self.name_edit else ""
        if typed:
            return typed
        names = [lyr.name() for lyr, _f in self.sources()]
        return " + ".join(names) if names else "TIN"

    def sources(self):
        """[(layer, elevation field or None)] for the ticked layers."""
        return [(lyr, combo.currentData()) for lyr, check, combo in self.rows if check.isChecked()]


class ProfileDialog(QDialog):
    """New profile… / Edit profile… (panel.PROFILE_FIELDS, the same fields as Blender's)."""

    def __init__(self, values: dict, new: bool, parent=None, length: str = "ft"):
        from qgis.PyQt.QtWidgets import QDoubleSpinBox, QLabel, QLineEdit

        from .ridge_core import panel

        super().__init__(parent)
        self.setWindowTitle("Ridge: new cross-section" if new else "Ridge: edit cross-section")
        lay = QVBoxLayout(self)
        users = int(values.get("users") or 0)
        if not new and users > 1:
            note = QLabel(f"{users} Areas and Alignments use this cross-section: they all change.")
            note.setWordWrap(True)
            lay.addWidget(note)
        form = QFormLayout()
        self.widgets = {}
        for f in panel.PROFILE_FIELDS:
            if f.type == "str":
                w = QLineEdit("" if new else str(values.get(f.key) or ""))
                w.setPlaceholderText("e.g. Swale 1:4")
            else:
                w = QDoubleSpinBox()
                w.setRange(f.min, f.max)
                w.setSingleStep(f.step)
                w.setDecimals(f.decimals)
                w.setValue(float(values.get(f.key) or 0.0))
            w.setToolTip(f.tip)
            form.addRow(panel.field_label(f, length), w)
            self.widgets[f.key] = w
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self) -> dict:
        return {k: (w.text().strip() if hasattr(w, "text") and not hasattr(w, "value") else w.value())
                for k, w in self.widgets.items()}  # fmt: skip


class StationDialog(QDialog):
    """Add station… on an Alignment (panel.STATION_FIELDS, the same fields as Blender's): only the
    chosen kind's fields are shown."""

    def __init__(self, fields, new: bool, parent=None, length: str = "ft"):
        from .ridge_core import panel

        super().__init__(parent)
        self.setWindowTitle("Ridge: add station" if new else "Ridge: edit station")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.widgets, self.rows, self.fields = {}, {}, [f for f, _v in fields]
        for f, v in fields:
            if f.type == "choice":
                w = QComboBox()
                for value, label in f.choices:
                    w.addItem(label, value)
                i = w.findData(v)
                w.setCurrentIndex(max(i, 0))
            elif f.type == "str":
                w = QLineEdit(str(v or ""))
            else:
                w = QDoubleSpinBox()
                w.setRange(f.min, f.max)
                w.setSingleStep(f.step)
                w.setDecimals(f.decimals)
                w.setValue(float(v or 0.0))
            w.setToolTip(f.tip)
            label = QLabel(panel.field_label(f, length))
            form.addRow(label, w)
            self.widgets[f.key] = w
            self.rows[f.key] = (label, w)
        lay.addLayout(form)
        self.widgets["kind"].currentIndexChanged.connect(self._kind)
        self._kind()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _kind(self, *_args):
        from .ridge_core import panel

        now = {"kind": self.widgets["kind"].currentData()}
        for f in self.fields:  # only the fields of the kind chosen (Fen 261122: only what matters)
            on = panel.depends_met(f, now)
            for w in self.rows[f.key]:
                w.setVisible(on)
        self.adjustSize()

    def values(self) -> dict:
        out = {}
        for k, w in self.widgets.items():
            if isinstance(w, QComboBox):
                out[k] = w.currentData()
            elif isinstance(w, QLineEdit):
                out[k] = w.text().strip()
            else:
                out[k] = w.value()
        return out


class AnalysisDialog(QDialog):
    """New terrain analysis: a name, the area (a polygon feature of any layer) and an optional
    baseline (a line feature), picked with QGIS's own layer and feature pickers. The selected
    feature of the active layer is offered first. RDG report (0.6.7): + did nothing without a
    selection (the warning only reached the log)."""

    def __init__(self, parent=None, active_layer=None):
        super().__init__(parent)
        from qgis.core import QgsMapLayerProxyModel
        from qgis.gui import QgsFeaturePickerWidget

        from .ridge_core import panel

        self.setWindowTitle(panel.LABELS["analysis_title"])
        form = QFormLayout(self)
        self.name = QLineEdit("Floodplain storage")
        form.addRow(panel.LABELS["analysis_name"], self.name)

        def picker(filters, allow_empty):
            layer = QgsMapLayerComboBox()
            layer.setFilters(filters)
            layer.setAllowEmptyLayer(allow_empty)
            feat = QgsFeaturePickerWidget()
            feat.setAllowNull(allow_empty)
            layer.layerChanged.connect(lambda lyr: (feat.setLayer(lyr), self._check()))
            feat.featureChanged.connect(lambda _f: self._check())
            return layer, feat

        Filter = getattr(Qgis, "LayerFilter", None)
        poly = Filter.PolygonLayer if Filter else QgsMapLayerProxyModel.PolygonLayer
        line = Filter.LineLayer if Filter else QgsMapLayerProxyModel.LineLayer
        self.area_layer, self.area_feature = picker(poly | line, False)
        self.base_layer, self.base_feature = picker(line, True)
        # (Fen 261130: "what are the second pulldowns?": the layer, then which of its features)
        for key, lw, fw in (
            ("analysis_area", self.area_layer, self.area_feature),
            ("analysis_baseline", self.base_layer, self.base_feature),
        ):
            lab = QLabel(panel.LABELS[key])
            lab.setToolTip(panel.TIPS[key])
            lw.setToolTip(panel.TIPS[key])
            form.addRow(lab, lw)
            sub = QLabel(panel.LABELS["analysis_feature"])
            sub.setToolTip(panel.TIPS["analysis_feature"])
            fw.setToolTip(panel.TIPS["analysis_feature"])
            form.addRow(sub, fw)
        self.base_layer.setLayer(None)
        self.why = QLabel("")
        self.why.setWordWrap(True)
        form.addRow(self.why)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        # start from the selection, if a polygon is selected
        if active_layer is not None and hasattr(active_layer, "selectedFeatures"):
            sel = active_layer.selectedFeatures()
            if sel and active_layer.geometryType() in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line):
                self.area_layer.setLayer(active_layer)
                self.area_feature.setLayer(active_layer)
                self.area_feature.setFeature(sel[0].id())
        if self.area_feature.layer() is None and self.area_layer.currentLayer() is not None:
            self.area_feature.setLayer(self.area_layer.currentLayer())
        self._check()

    def _geometry(self, feat_widget, kinds):
        import shapely

        f = feat_widget.feature()
        if f is None or not f.isValid() or f.geometry().isEmpty():
            return None
        g = shapely.force_2d(shapely.from_wkt(f.geometry().asWkt()))
        if "Polygon" in kinds and g.geom_type in ("LineString", "MultiLineString"):
            rings = [p for p in shapely.get_parts(g) if p.is_closed]  # closed lines count as areas
            g = shapely.union_all([shapely.Polygon(r.coords) for r in rings]) if rings else g
        return g if g.geom_type in kinds else None

    def area(self):
        return self._geometry(self.area_feature, ("Polygon", "MultiPolygon"))

    def baseline(self):
        return self._geometry(self.base_feature, ("LineString", "MultiLineString"))

    def _check(self):
        if not hasattr(self, "buttons"):  # still being built (pickers announce their first layer)
            return
        ok = self.area() is not None
        if self.area_layer.currentLayer() is None:
            why = "Draw the area as a polygon in any layer first, then choose it here."
        elif not ok:
            why = "Choose the area's feature (a polygon, or a closed line)."
        else:
            why = ""
        self.why.setText(why)
        self.why.setVisible(bool(why))

    def accept(self):
        """OK checks what was chosen (the picker loads features in the background) and says
        what's missing instead of closing."""
        self._check()
        if self.area() is None or not self.name.text().strip():
            self.why.setText(self.why.text() or "Give the analysis a name.")
            self.why.setVisible(True)
            return
        super().accept()


class EntourageDialog(QDialog):
    """Add entourage in QGIS: a placeholder block over a polygon (or a square round a point),
    with a height; swap it for a real model in Blender. RDG request (0.6.7)."""

    def __init__(self, parent=None, active_layer=None, metric=False):
        super().__init__(parent)
        from qgis.core import QgsMapLayerProxyModel
        from qgis.gui import QgsFeaturePickerWidget

        self.setWindowTitle("Add entourage")
        form = QFormLayout(self)
        self.name = QLineEdit("Placeholder")
        self.name.setToolTip("Its type: blocks with the same name share a layer (e.g. Boulder, Bench)")
        form.addRow("Name", self.name)
        from .panel_qt import choice_box
        from .ridge_core import panel
        from .ridge_core.objectkinds import guess_kind

        kind = panel.FIELDS["Object"][0]
        self.kind = choice_box(kind.choices, guess_kind(self.name.text()))
        self.kind.setToolTip(kind.tip)
        self._kind_chosen = False  # until the person picks one, it follows the name
        self.kind.activated.connect(lambda _n: setattr(self, "_kind_chosen", True))
        self.name.textChanged.connect(self._guess_kind)
        form.addRow(kind.label, self.kind)
        Filter = getattr(Qgis, "LayerFilter", None)
        kinds = (
            (Filter.PolygonLayer | Filter.PointLayer)
            if Filter
            else (QgsMapLayerProxyModel.PolygonLayer | QgsMapLayerProxyModel.PointLayer)
        )
        self.layer = QgsMapLayerComboBox()
        self.layer.setToolTip("The layer holding the outline; the feature is chosen below")
        self.layer.setFilters(kinds)
        self.feature = QgsFeaturePickerWidget()
        self.layer.layerChanged.connect(lambda lyr: (self.feature.setLayer(lyr), self._check()))
        self.feature.featureChanged.connect(lambda _f: self._check())
        box = QVBoxLayout()
        box.addWidget(self.layer)
        box.addWidget(self.feature)
        form.addRow("Outline", box)
        unit = "m" if metric else "ft"
        self.height = _spin(1.0 if metric else 3.0, "How tall the placeholder block is")
        self.height.setSuffix(f" {unit}")
        form.addRow("Height", self.height)
        self.width = _spin(1.0 if metric else 3.0, "For a point: the width of the square block round it")
        self.width.setSuffix(f" {unit}")
        form.addRow("Width (points)", self.width)
        self.why = QLabel("")
        self.why.setWordWrap(True)
        form.addRow(self.why)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        if active_layer is not None and hasattr(active_layer, "selectedFeatures") and active_layer.selectedFeatures():
            if active_layer.geometryType() in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Point):
                self.layer.setLayer(active_layer)
                self.feature.setLayer(active_layer)
                self.feature.setFeature(active_layer.selectedFeatures()[0].id())
        if self.feature.layer() is None and self.layer.currentLayer() is not None:
            self.feature.setLayer(self.layer.currentLayer())
        self._check()

    def _guess_kind(self, text):
        from .ridge_core.objectkinds import guess_kind

        if not self._kind_chosen:
            self.kind.setCurrentIndex(max(self.kind.findData(guess_kind(text)), 0))

    def kind_key(self) -> str:
        """The chosen kind (ridge_core.objectkinds)."""
        return self.kind.currentData()

    def outline(self):
        """The block's plan outline (a polygon, map coordinates), or None."""
        import shapely

        f = self.feature.feature()
        if f is None or not f.isValid() or f.geometry().isEmpty():
            return None
        g = shapely.force_2d(shapely.from_wkt(f.geometry().asWkt()))
        if g.geom_type in ("Point", "MultiPoint"):
            c = g.centroid
            return shapely.box(c.x, c.y, c.x, c.y).buffer(self.width.value() / 2, cap_style="square")
        if g.geom_type in ("Polygon", "MultiPolygon"):
            return max(shapely.get_parts(g), key=lambda q: q.area)
        return None

    def _check(self):
        if not hasattr(self, "buttons"):
            return
        ok = self.outline() is not None
        why = "" if ok else "Draw a polygon (or a point) in any layer first, then choose it here."
        self.why.setText(why)
        self.why.setVisible(bool(why))

    def accept(self):
        self._check()
        if self.outline() is None:
            self.why.setVisible(True)
            return
        super().accept()


class PointCloudDemDialog(QDialog):
    """Point cloud › ground DEM settings: the file, meters-to-feet heights, cell size."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Make the DEM from a point cloud")
        form = QFormLayout(self)
        self.path = QgsFileWidget()
        self.path.setToolTip("The point cloud (.las, .laz, .copc.laz) whose ground points the DEM is made from")
        self.path.setFilter("Point clouds (*.las *.laz *.copc.laz)")
        form.addRow("Point cloud", self.path)
        self.feet = QCheckBox("Heights are in meters: scale them to feet (× 3.28084)")
        self.feet.setToolTip(
            "Reprojecting changes X and Y but not Z. Lidar usually comes in meters: tick this when the "
            "project is in feet and the cloud's heights are in meters (RDG's lidar models do the same)."
        )
        form.addRow("", self.feet)
        self.resolution = _spin(1.0, "The DEM's cell size, in project units")
        self.resolution.setSuffix(" (project units)")
        form.addRow("Cell size", self.resolution)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        form.addRow(b)

    def z_scale(self) -> float:
        from .ridge_core.lidar import FEET_PER_METRE

        return FEET_PER_METRE if self.feet.isChecked() else 1.0


class PhaseDialog(QDialog):
    """A phase's name and date (Fen 261130: for a time slider later). The date can be left off."""

    def __init__(self, name, date, parent=None):
        from qgis.PyQt.QtCore import QDate
        from qgis.PyQt.QtWidgets import QCheckBox, QDateEdit, QDialogButtonBox, QFormLayout, QHBoxLayout, QLineEdit

        from .ridge_core import panel

        super().__init__(parent)
        self.setWindowTitle(panel.LABELS["edit_phase"])
        form = QFormLayout(self)
        self.name = QLineEdit(name)
        form.addRow("Name", self.name)
        self.has_date = QCheckBox()
        self.has_date.setToolTip(
            "On: the phase has a date (the timeline and the plants' ages count from it). Off: none"
        )
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyyMMdd")  # (Fen 261130)
        self.date.setDate(QDate.fromString(date, "yyyyMMdd") if date else QDate.currentDate())
        self.has_date.setChecked(bool(date))
        self.date.setEnabled(bool(date))
        self.has_date.toggled.connect(self.date.setEnabled)
        row = QHBoxLayout()
        row.addWidget(self.has_date)
        row.addWidget(self.date, 1)
        self.date.setToolTip(panel.TIPS["phase_date"])
        form.addRow(panel.LABELS["phase_date"], row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def date_text(self) -> str:
        return self.date.date().toString("yyyyMMdd") if self.has_date.isChecked() else ""
