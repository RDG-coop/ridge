"""A Ridge project open in QGIS.

The session owns the Ridge project (an IFC file), the active state, and the
QGIS layers that show it. Layers are ordinary QGIS layers: you edit them with
QGIS's own tools. On save, the session compares each layer with what it
loaded and applies the differences to the IFC in the active state, runs the
update (regrade + re-drape), and saves with merge.

No Qt widgets here, so the whole session is testable headless.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import numpy as np
from qgis.core import QgsCoordinateReferenceSystem, QgsVectorLayer

from . import qgis_io
from .contour_compare import ContourCompareMixin
from .layers import GUID, ROLE, LayersMixin  # noqa: F401  (re-exported for the panel and tests)
from .reconcile import ReconcileMixin
from .ridge_core import log as ridge_log
from .ridge_core import merge, plants, states
from .ridge_core import pointclouds as pcs
from .ridge_core import team as _team
from .ridge_core.hostsession import HostSession
from .ridge_core.intake import context
from .ridge_core.project import RidgeProject
from .ridge_core.refresh import refresh as core_refresh
from .ridge_core.sampling import GradeSampler

_team.APP = "QGIS"  # (how the others see this app in Working Together, 0.21)


@dataclass
class NewProjectParams:
    """Everything needed to create a Ridge project from QGIS layers."""

    name: str
    path: str
    dem_path: str
    crs: QgsCoordinateReferenceSystem
    extent: tuple  # (xmin, ymin, xmax, ymax) in crs
    tile_size: float = 100.0
    tolerance: float = 0.25  # vertical, CRS units; 0 = exact (full resolution)
    survey_date: str = ""  # when the DEM's survey was flown or captured
    context_layers: list = field(default_factory=list)  # QgsVectorLayer
    plant_layer: QgsVectorLayer | None = None
    species_field: str = "Species"
    # accuracy zones (on by default): fine terrain only in the project area, else the property
    zoned: bool = True
    property_layer: QgsVectorLayer | None = None  # its outline; also added as a context layer
    area_layer: QgsVectorLayer | None = None  # optional project area; also added as context
    property_buffer: float = 0.0  # around the property line, treated as property (CRS units)
    zone_tolerances: dict | None = None  # {"property": 1.0, "background": 3.0}; project = tolerance
    vertical_datum: str = ""  # what elevations are measured from, e.g. "NAVD88" (recorded with the CRS)


class RidgeSession(ContourCompareMixin, HostSession, LayersMixin, ReconcileMixin):
    """A Ridge project open in QGIS: its IFC, active state and layers."""

    DRAWS_CLOUD_OPTIONS = False  # (0.42: how a cloud is drawn is set, and has its effect, in Blender only)

    def clouds_off(self) -> set:
        """Each cloud's eye, and every cloud while Point Clouds itself is switched off (0.105.25)."""
        from qgis.core import QgsProject

        from .ridge_core import pointclouds

        on, _ok = QgsProject.instance().readBoolEntry("ridge", "show_point_clouds", True)
        if self.project is not None and not on:
            return {el.GlobalId for el in pointclouds.point_clouds(self.project)}
        return super().clouds_off()

    def edits_waiting(self) -> bool:
        """Features drawn, changed or deleted in Ridge's layers that Refresh has not applied yet (0.53: Undo of
        Ridge's own steps does nothing while there are any)."""
        try:
            return bool(self.pending_edits())
        except Exception as e:  # never silently; with the layers unreadable nothing is stepped back under them
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "looking for edits not yet applied, before Undo")
            return True

    def __init__(self, log=print):
        self.project: RidgeProject | None = None
        self.sid = states.BASE
        self.log = log
        self.layers: dict[str, str] = {}  # role -> layer id
        self.phase_layers: dict[str, dict[str, str]] = {}  # pid -> {role -> layer id}
        self.loaded: dict[str, dict] = {}  # role -> {fid: (guid, wkb, attrs)}
        self.group_name = None
        self.saved_styles: dict[str, dict] = {}  # role -> {"xml": ..., "visible": bool}
        self.ifc_dirty = False  # IFC changed in memory since last save

    # ------------------------------------------------------------------ lifecycle

    @property
    def path(self):
        """The IFC path, or None."""
        return str(self.project.path) if self.project else None

    def collect_inputs(self, p: NewProjectParams) -> dict:
        """Main thread: read vector layers (QGIS layers are not thread-safe)."""
        layers = list(p.context_layers)
        for extra in (p.property_layer, p.area_layer):  # the outlines are kept as context too
            if extra is not None and extra.id() not in {lyr.id() for lyr in layers}:
                layers.append(extra)
        ctx = [(layer.name(), layer.source(), *qgis_io.read_layer(layer, p.crs)) for layer in layers]
        pl = qgis_io.read_layer(p.plant_layer, p.crs) if p.plant_layer is not None else None
        return {
            "params": p,
            "unit": qgis_io.crs_length_unit(p.crs),
            "epsg": qgis_io.epsg_of(p.crs),
            "context": ctx,
            "plants": pl,
            "property_name": p.property_layer.name() if p.property_layer is not None else None,
            "area_name": p.area_layer.name() if p.area_layer is not None else None,
        }

    def build_file(self, inputs: dict, progress=None) -> str:
        """Worker-safe: build and save the IFC from collected inputs. No QGIS layers: the work
        is Ridge Core's (ridge_core.intake.newproject), so a script or another app builds a
        project exactly the same way."""
        from .ridge_core.intake.newproject import ProjectBuilder

        return ProjectBuilder(inputs["params"], inputs, log=self.log).build(progress)

    def create(self, p: NewProjectParams) -> RidgeProject:
        """Synchronous create (tests, scripts). The panel runs the same steps in the background."""
        return self.open(self.build_file(self.collect_inputs(p)))

    def open(self, path) -> RidgeProject:
        """Open an IFC and show it (synchronous)."""
        self.close()
        self._latlon = None
        self.load_file(path)
        self.load_layers()
        return self.project

    def keep_edits(self) -> bool:
        """The layers' edits that Refresh has not applied, applied now to the iteration shown (0.105.51): before
        another iteration or phase is shown, or an iteration is made. Returns whether anything was applied."""
        from .ridge_core.hostsession import _any

        if self.project is None:
            return False
        if getattr(self, "_edits_applied", False):
            # (edits were applied and the layers not drawn from the project since: they still show what was
            # applied, and it would be read as waiting and applied twice. Found by the suite: a TIN's break)
            return False
        waiting = self.pending_edits()
        if not _any(waiting):
            return False
        ridge_log.started(f"keeping the layers' edits before another iteration is shown: {waiting}")
        self.apply_edits()
        self.ifc_dirty = True
        return True

    last_saved = None  # time of the last save (or the file's time when opened)
    eject_note = ""  # what the emergency export at the last Save said ("" when that preference is off)

    def load_file(self, path, progress=None):
        """Worker-safe: open the IFC and prepare terrain display files."""
        project = merge.open_project(path)
        # 0.105.50 (Fen's diagnostics, 261224: two projects each saved with the other's latitude
        # and longitude): they were worked out once and kept until `open`, and a project opened any other way
        # (a task, Reconnect, the QGIS project's own file) was saved with the one before's. Every way in is here
        self._latlon = None
        from .ridge_core import team

        team.follow_diagnostics(path)  # (0.35: the rolling diagnostics file, in Ridge Files beside the IFC)
        self.last_saved = os.path.getmtime(path)
        self.project, self.sid = project, states.BASE
        from .ridge_core import diagnostics

        diagnostics.opened(self, _qgis_said())  # (0.56.3: what was opened, and where)
        self.cad.refresh_cad()  # linked drawings read again where they changed (0.19)
        self.prepared = self.prepare_display(progress)
        return project

    def close(self):
        """Remove the Ridge tree and close the project."""
        self.recovery = None
        self.last_result = None
        self.remove_layers()
        if self.project is not None:
            merge.close(self.project)
        self.project = None
        self.drop_caches()

    def reload(self):
        """Re-read the IFC from disk."""
        sid = self.sid
        path = self.path
        self.open(path)
        if sid in {s["id"] for s in states.states(self.project)}:
            self.set_state(sid)

    def changed_on_disk(self) -> bool:
        """True if another app saved the IFC since this session opened it."""
        return self.project is not None and merge.changed_on_disk(self.project, self.project.path)

    # ------------------------------------------------------------------ states

    def add_tin_boundary(self, guid, layers) -> dict:
        """A TIN's boundary from QGIS layers: every polygon, and every closed line, becomes its
        edge. Open lines are left out and counted. Returns {"boundary": n, "skipped": n}."""
        from .ridge_core import tin

        p = self.project
        op = p.model.by_guid(guid)
        crs = QgsCoordinateReferenceSystem(f"EPSG:{p.epsg}")
        counts = {"boundary": 0, "skipped": 0}
        found = []
        for layer in layers:
            geoms, _recs, _ = qgis_io.read_layer(layer, crs)
            for g in geoms:
                for part in getattr(g, "geoms", [g]) if g is not None else []:
                    poly = tin.as_boundary(part)
                    if poly is None:
                        counts["skipped"] += 1
                        continue
                    found.append((layer.name(), p.geom_to_local(poly)))
        if found:  # Add or replace (RDG request 0.8.5): the new outline replaces a drawn one
            tin.remove_drawn_boundaries(p, op, self.sid)
        for name, poly in found:
            tin.add_boundary(p, op, poly, sid=self.sid, name=name)  # the name shows in the Boundary dropdown
            counts["boundary"] += 1
        if counts["boundary"]:
            self.ifc_dirty = True
        return counts

    def add_tin_inputs(self, guid, sources) -> dict:
        """Add a TIN's inputs from QGIS layers: [(layer, elevation field or None)]. Lines become
        breaks, points spot elevations, polygons the boundary. Elevations come from the
        geometry's Z unless a field is chosen. Returns counts per kind."""
        from .ridge_core import tin

        p = self.project
        op = p.model.by_guid(guid)
        crs = QgsCoordinateReferenceSystem(f"EPSG:{p.epsg}")
        counts = {"break": 0, "spot": 0, "boundary": 0, "skipped": 0, "filled": 0, "far": 0}
        ground = GradeSampler(p, self.sid)
        read = []
        for layer, zfield in sources:
            geoms, recs, _ = qgis_io.read_layer(layer, crs)
            if not zfield:  # a layer without any Z at all needs an elevation field: say so first
                has_z = False
                for g in geoms:
                    for part in getattr(g, "geoms", [g]) if g is not None else []:
                        if part.geom_type != "Polygon" and part.has_z:
                            has_z = True
                if geoms and not has_z and any(g is not None and g.geom_type != "Polygon" for g in geoms):
                    older = str(layer.customProperty("ridge/role") or "").startswith("context:")
                    raise tin.TinError(
                        f"“{layer.name()}” has no heights of its own: choose the field that holds the elevation"
                        + (
                            ". (Context brought in before Ridge 0.36 kept its plan only: if the file had heights, "
                            "add the file to QGIS again and tick it here instead.)"
                            if older
                            else ""
                        )
                    )
            read.append((layer, zfield, geoms, recs))
        for layer, zfield, geoms, recs in read:
            for g, r in zip(geoms, recs):
                if g is None:
                    continue
                z_attr = r.get(zfield) if zfield else None
                if zfield and (z_attr is None or not np.isfinite(float(z_attr)) or abs(float(z_attr)) > tin.NODATA_Z):
                    c = g.representative_point()
                    line = None
                    if g.geom_type == "LineString":
                        line = p.local_points(np.asarray(g.coords)[:, :2])
                    tin.note_import_problem(
                        p, op, p.to_local_xy(c.x, c.y), f"No elevation in “{zfield}”: left out", line
                    )
                    counts["skipped"] += 1
                    continue
                for part in getattr(g, "geoms", [g]):
                    kind = part.geom_type
                    if kind == "Polygon":
                        tin.add_boundary(p, op, p.geom_to_local(part), sid=self.sid)
                        counts["boundary"] += 1
                        continue
                    xyz = np.asarray(part.coords, float)
                    if z_attr is not None:
                        xyz = np.column_stack([xyz[:, :2], np.full(len(xyz), float(z_attr))])
                    else:
                        xyz = self._zeros_are_no_heights(xyz, ground)
                        xyz, filled = tin.clean_elevations(xyz)
                        if xyz is None:  # e.g. a stray CAD line with "no data" heights
                            c = part.representative_point()
                            tin.note_import_problem(
                                p,
                                op,
                                p.to_local_xy(c.x, c.y),
                                "No elevation: left out",
                                p.local_points(np.asarray(part.coords)[:, :2]),
                            )
                            counts["skipped"] += 1
                            continue
                        if filled:
                            c = part.representative_point()
                            tin.note_import_problem(
                                p, op, p.to_local_xy(c.x, c.y), f"{filled} vertices without elevation: filled in"
                            )
                            counts["filled"] += 1
                    xyz = p.local_points(xyz[:, :3])  # (with the map scale: 0.11.1)
                    zg = np.asarray(ground.sample(xyz[:, :2]), float)
                    off = np.abs(xyz[:, 2] - zg)
                    if np.isfinite(off).any() and float(np.nanmedian(off)) > self.far_from_ground():
                        # never silently: heights nowhere near the ground are nearly always the wrong
                        # field (Fen 261208: a field of ids taken as the elevation)
                        counts["far"] += 1
                        tin.note_import_problem(
                            p, op, xyz[0, :2], "Heights far from the ground: is this the elevation?", xyz
                        )
                    if kind == "Point":
                        tin.add_spot(p, op, xyz[0], sid=self.sid)
                        counts["spot"] += 1
                    else:  # a "line" of one point is the spot elevation it is (Fen 261203)
                        got, _el = tin.add_line(p, op, xyz, sid=self.sid, name=layer.name())
                        if got:
                            counts[got] += 1
                        if got == "spot":
                            tin.note_import_problem(
                                p, op, xyz[0, :2], "A line with one point: used as a spot elevation"
                            )
        self.ifc_dirty = True
        return counts

    def _zeros_are_no_heights(self, xyz, ground):
        """A height of exactly 0 where the ground is far from 0 is a missing height (CAD and survey files
        leave unset vertices at 0), made "not a number" so it is filled from its neighbors or the line left
        out, and said. (0.38, Fen 261208: his terrain had a wall down to 0 at "First Grading"'s stray
        vertices.) Where the ground itself is near 0, a 0 is a height like any other."""
        xyz = np.array(xyz, float)
        if xyz.shape[1] < 3:
            return xyz
        zero = xyz[:, 2] == 0.0
        if not zero.any():
            return xyz
        p = self.project
        loc = p.local_points(np.column_stack([xyz[zero, :2], np.zeros(int(zero.sum()))]))
        zg = np.asarray(ground.sample(loc[:, :2]), float)
        off = np.abs(loc[:, 2] - zg)
        rest = xyz[~zero, 2]
        rest = rest[np.isfinite(rest)]
        by_rest = len(rest) > 0 and float(np.median(np.abs(rest))) > self.far_from_ground()
        gone = np.where(np.isfinite(off), off > self.far_from_ground(), by_rest)
        idx = np.nonzero(zero)[0][gone]
        xyz[idx, 2] = np.nan
        return xyz

    def far_from_ground(self) -> float:
        """How far from the ground (project units) a TIN input's heights are before Ridge asks whether
        they are elevations at all: 15 m (about 50 ft)."""
        return 15.0 / self.project.length_unit.metres

    def tin_inputs_message(self, counts: dict) -> str:
        """What adding a TIN's inputs did, in a sentence or two (for the panel)."""
        text = (
            f"TIN inputs added: {counts['break']} breaks, {counts['spot']} spot elevations, "
            f"{counts['boundary']} boundaries."
        )
        if counts.get("skipped"):
            text += f" {counts['skipped']} without any elevation left out."
        if counts.get("filled"):
            text += f" {counts['filled']} with some missing heights filled in."
        if counts.get("far"):
            unit = self.project.length_unit.name
            text += (
                f" {counts['far']} have heights far from the ground (more than {self.far_from_ground():.0f} "
                f"{unit}): check that the elevation chosen is the right field."
            )
        if counts.get("skipped") or counts.get("filled") or counts.get("far"):
            text += " Their places are marked in the TIN's problems layer."
        return text + " Refresh to build the terrain."

    # state_name, set_state, new_state, promote and flatten_to are HostSession's: the same
    # in both apps. (The panel asks about pending edits itself before it switches state.)

    def show(self):
        """Redraw the active state: update the Ridge layers in place."""
        self.load_layers()

    # ------------------------------------------------------------------ layers

    def forget(self):
        """Drop the session without touching layers (QGIS is clearing the project)."""
        if self.project is not None:
            try:
                merge.close(self.project)
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "session.forget")
        self.project, self.layers, self.phase_layers, self.loaded, self.prepared = None, {}, {}, {}, None
        self.drop_caches()
        self.ifc_dirty = False

    def drop_caches(self) -> None:
        super().drop_caches()
        self.phase_layers = {}
        self.__dict__.pop("_phase_sync_keys", None)

    def sync_phase_layers(self, force: bool = False) -> list[str]:
        """Sync read-only layout groups and Map Themes for opted-in phases."""
        from . import phase_layers

        if self.project is None:
            return []
        out = phase_layers.sync_enabled(self, force=force)
        self.lines_on_top()
        if self.on_layers_changed:
            self.on_layers_changed()
        return out

    def rebuild_stale_layout_phases(self) -> list[str]:
        """Regrade any out-of-date opted-in layout phases/iterations in order, then re-sync their groups."""
        from . import phase_layers
        from .ridge_core import phases, regrade

        if self.project is None:
            return []
        enabled = set(phase_layers.enabled_phases(self.project))
        stale_sids = set(regrade.stale_states(self.project))
        targets = [
            t for t in phase_layers.layout_targets(self.project) if t["key"] in enabled and t["sid"] in stale_sids
        ]
        need_pids = {t["pid"] for t in targets}
        rebuilt = []
        for ph in phases.phases(self.project):
            pid = ph["id"]
            if pid in need_pids:
                regrade.regrade(self.project, pid)
                rebuilt.append(pid)
        if rebuilt:
            self.ifc_dirty = True
        self.sync_phase_layers(force=True)
        return [t["key"] for t in targets]

    def add_point_cloud(self, path, date="", note="", phase=""):
        """Register a point cloud file as a survey in the active state."""
        self.ifc_dirty = True
        el = pcs.register(self.project, path, date=date, note=note, phase=phase, sid=self.sid)
        return el

    def earthworks(self):
        """Cut and fill per grading source in the active state (project units cubed)."""
        from .ridge_core import earthworks

        return earthworks.summary(self.project, self.sid)

    def surveys(self):
        """Surveys visible in the active state, oldest first."""
        return pcs.surveys(self.project, self.sid)

    def import_layer_as_context(self, layer):
        """Add a QGIS vector layer to the IFC as a context layer (in the active state)."""
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.project.epsg}")
        geoms, recs, schema = qgis_io.read_layer(layer, crs)
        grade = GradeSampler(self.project, self.sid)
        els = context.import_layer(
            self.project, geoms, recs, layer.name(), schema, source=layer.source(), grade=grade
        )
        for el in els:
            states.mark_added_in_state(self.project, el, self.sid)
        self.ifc_dirty = True
        return len(els)

    def import_layer_as_plants(self, layer, species_field):
        """Add one plant per point of a QGIS layer; returns the count."""
        crs = QgsCoordinateReferenceSystem(f"EPSG:{self.project.epsg}")
        geoms, recs, _ = qgis_io.read_layer(layer, crs)
        grade = GradeSampler(self.project, self.sid)
        types = plants.species_types(self.project)
        n = 0
        for g, r in zip(geoms, recs):
            sp = str(r.get(species_field) or "Unknown")
            if sp not in types:
                types[sp] = plants.add_species(self.project, sp)
            for pt in getattr(g, "geoms", [g]):
                plants.place_plant(
                    self.project, types[sp], *self.project.to_local_xy(pt.x, pt.y), grade, sid=self.sid
                )
                n += 1
        self.ifc_dirty = True
        return n

    # ------------------------------------------------------------------ edits -> IFC

    # ------------------------------------------------------------------ update / save

    _latlon = None  # the project's centre (latitude, longitude), worked out when it is opened

    def note_site_latlon(self) -> bool:
        """The project's center as latitude and longitude, kept on the IfcSite (0.42, Fen 261209: for Sun Position
        in Blender, which can't convert the project's coordinate system, and to check in a map). Worked out here
        (when the project is opened or made). A file that has none is given it at once and is then a change to save
        (0.105.30); one that has it is written with the next Save: by itself not a change to save or to draw again.
        Returns whether the IFC has it now."""
        from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject

        from .ridge_core import log as ridge_log

        p = self.project
        if p is None:
            return False
        try:
            e, n = float(p.origin[0]), float(p.origin[1])
            tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem(f"EPSG:{p.epsg}"),
                                        QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())  # fmt: skip
            at = tr.transform(QgsPointXY(e, n))
            self._latlon = (float(at.y()), float(at.x()))
        except Exception as ex:  # never in the way of opening
            ridge_log.caught(ex, "working out the site's latitude and longitude")
            self._latlon = p.work_out_latlon()  # (0.105.30: the core's own way, where QGIS's failed)
        # 0.105.30 (Fen 261223: "is there any way to force QGIS to write it immediately?"; a project made fresh in
        # QGIS and opened next in Blender had none, and its solar clearing could not be worked out): a file with
        # none is given it now, and is a change to save; one that has it is left until a Save, as before
        if self._latlon is not None and p.site_latlon() is None and not getattr(p, "read_only", False):
            if p.set_site_latlon(*self._latlon):
                self.ifc_dirty = True
                ridge_log.note("The site's latitude and longitude written into the project (it had none): Save keeps "
                               "them, for Blender's sun")  # fmt: skip
        return p.site_latlon() is not None

    def _latlon_kept(self, project) -> None:
        """After a Save: the latitude and longitude are in the file, written again if they are not. 0.105.34 (Fen
        261223: "Why your first Save from QGIS didn't write the latitude"): a Save that meets another app's changes
        on disk combines the two, and where both changed the same thing keeps the other's; that morning Blender had
        the project in Bonsai mode, which writes the site its own way. Not reproduced: this is the way it could
        have gone, closed. Never in the way of a Save."""
        from .ridge_core import log as ridge_log

        try:
            if self._latlon is None or project.site_latlon() is not None:
                return
            project.set_site_latlon(*self._latlon)
            merge.save(project)
            ridge_log.note("The site's latitude and longitude were not in the file after the Save (the other "
                           "app's version was kept there): written again")  # fmt: skip
        except Exception as e:  # noqa: BLE001 (said: the Save itself is done)
            ridge_log.caught(e, "writing the site's latitude and longitude again after a Save")

    def _write_site_latlon(self, project) -> None:
        """At a Save (any thread: nothing of QGIS's is used here)."""
        if self._latlon is None:  # (0.105.50: not worked out for this project yet: the core's own way, any thread)
            self._latlon = project.work_out_latlon()
        if self._latlon is not None:
            project.set_site_latlon(*self._latlon)
        try:  # (0.43) the conversion to the office's coordinate system, kept for Blender and any computer
            from .ridge_core import officecrs

            officecrs.work_out_fit(project)
        except Exception as e:  # never in the way of a save
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "working out the conversion to the office's coordinate system")

    @ridge_log.hang_watched("Refresh")  # (0.105.39: a hang writes where it is in the code)
    def refresh(self, upstream=None) -> dict:
        """Apply edits, rebuild this phase's terrain, re-drape and redraw."""
        import time

        t0 = time.perf_counter()
        edits = self.apply_edits()
        self.alignments.pending_lines = {}  # (applied now: the stations read the IFC again)
        report = self.core_refresh(upstream=upstream)
        redrawn = self.redraw_needed(edits, report)
        if redrawn:
            self.load_layers()
        if report.get("water"):  # (0.98.0: worked out at Refresh, drawn again)
            self.load_water()
        self.refresh_sentence(edits, report, time.perf_counter() - t0, redrawn)
        return report

    def recompute(self, progress=None, upstream=None) -> dict:
        """Worker-safe part of Refresh (after apply_edits on the main thread). upstream:
        "previous" or "all" rebuilds the starting terrain first."""
        from .ridge_core.progress import Progress

        # (0.9.1, Fen: no recovery copy on every Refresh; the panel writes one when you pause)
        report = self.core_refresh(upstream=upstream, progress=Progress(progress, 0, 80), recovery=False)
        t = time.perf_counter()
        # (0.24.0) nothing the layers show changed: no contours and rasters made again, no layers reloaded
        self.skip_redraw = not self.redraw_needed(getattr(self, "last_edits", None), report)
        self.last_report = report
        if self.skip_redraw:
            if progress is not None:
                progress(100, "Nothing changed")
            return report
        self.prepared = self.prepare_display(progress)
        self.last_refresh_timings = {**self.last_refresh_timings, "QGIS contours and rasters": round(
            time.perf_counter() - t, 2)}  # fmt: skip
        return report

    def save(self) -> str:
        """Synchronous save (tests, scripts). The panel runs persist() in the background."""
        self.apply_edits()
        result = self.persist()
        self.load_layers()
        return result

    def write_as(self, path, progress=None):
        """Worker-safe Save as: update derived data, write the project to path (its DEM and
        point clouds still found from there) and carry on in it; prepare display files."""
        progress = progress or (lambda *a: None)
        from .ridge_core.progress import Progress

        progress(2, "Updating terrain and plants")
        core_refresh(self.project, sid=self.sid, progress=Progress(progress, 2, 40))
        progress(40, "Saving IFC as a new file")
        out = self.save_as(path)
        self.prepared = self.prepare_display(progress)
        return out

    @ridge_log.hang_watched("Save")
    def persist(self, progress=None, keep_mine: bool = False) -> str:
        """Worker-safe: update derived data, save with merge, prepare display files. keep_mine:
        the file changed on disk and can't be combined (merge.MergeUnavailable); save this
        version over it, the one on disk kept as a backup."""
        progress = progress or (lambda *a: None)
        from .ridge_core.progress import Progress

        project = self.project  # (the one being saved, even if the panel lets go of it meanwhile)
        if project is None:
            raise RuntimeError("No Ridge project is open to save")
        progress(2, "Updating terrain and plants")
        core_refresh(project, sid=self.sid, progress=Progress(progress, 2, 40))
        self._write_site_latlon(project)  # (0.42: its centre, for Blender's Sun Position)
        progress(40, "Saving IFC")
        ridge_log.started("Save: writing the IFC")  # (0.105.48: each of a save's steps in the diagnostics file)
        if keep_mine:
            merge.overwrite(project)
            result = "kept"
        else:
            result = merge.save(project)  # raises merge.MergeConflict
        self._latlon_kept(project)
        self.ifc_dirty = False
        self.last_saved = time.time()
        self.saved_over_recovery()  # (Fen 261213: the unsaved-work note stayed after saving)
        ridge_log.started("Save: preparing what QGIS draws")
        self.prepared = self.prepare_display(progress)
        from . import contours

        self.eject_note = self.emergency_export_after_save(contour_interval=contours.interval())  # "" unless on
        return result


def _qgis_said() -> str:
    """ "QGIS 4.4.0 (Qt 6.11.3)", for the diagnostics."""
    try:
        from qgis.core import Qgis
        from qgis.PyQt.QtCore import QT_VERSION_STR

        return f"QGIS {Qgis.QGIS_VERSION.split('-')[0]} (Qt {QT_VERSION_STR})"
    except Exception:  # noqa: BLE001 (a name only)
        return "QGIS"
