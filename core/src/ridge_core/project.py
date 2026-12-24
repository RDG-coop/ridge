"""Ridge project: one IFC 4.3 file with georeferencing, units, and chunks.

Ridge Core has no Blender or QGIS imports. Host adapters call into this.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from enum import Enum
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np

from . import __version__
from .pset_cache import cached_pset
from .units import (
    LengthUnit,
    add_derived_unit,
    add_length_unit,
    describe_crs,
    drawing_unit,
    read_length_unit,
    unit_for_crs,
)

SCHEMA = "IFC4X3_ADD2"

# The Ridge file format. Raised when the way Ridge stores something in the IFC changes;
# RidgeProject.upgrade() brings older files up to date when they are opened.
#   1: phases and states as JSON text on the IfcProject (Ridge 0.6.3 to 0.7.0)
#   2: phases are IfcTasks and states IfcGroups, each with its own identity; overrides one
#      property per state; object types; areas and volumes in the project's own units (0.8.0)
FORMAT_VERSION = 3  # 3 (0.8.6): pads became Areas, operations have short ids (Ridge_Operation.Id)
BACKUPS_KEPT = 5


class Chunk(str, Enum):
    """Logical chunks. Every Ridge element belongs to exactly one."""

    MAIN = "Main"  # project setup, context, armatures
    TERRAIN = "Terrain + Grading"
    HARDSCAPE = "Hardscape + Structures"
    PLANTING = "Planting"
    ENTOURAGE = "Entourage + Objects"
    DRAWINGS = "Design Drawings"


class NewerFileError(RuntimeError):
    """The file was saved by a newer Ridge than this one."""


class NotRidgeError(ValueError):
    """An IFC no Ridge made (0.94.0): never opened as a project (Ridge would write its own into it)."""


def is_ridge_model(model) -> bool:
    """Did Ridge make it: any of Ridge's property sets in it."""
    return any((ps.Name or "").startswith("Ridge_") for ps in model.by_type("IfcPropertySet"))


def _check_complete(path) -> None:
    """A written IFC ends with its closing line; one that doesn't was cut short (a full disk)."""
    size = Path(path).stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - 256))
        tail = f.read()
    if size == 0 or b"END-ISO-10303-21;" not in tail:
        raise OSError(
            f"The file written for {Path(path).name} is incomplete (is the disk full?); nothing was changed"
        )


def write_in_place(src, dst, note=None) -> None:
    """dst's bytes replaced by src's, in place (dst stays the same file: a cloud drive keeps its
    revisions). note: a file saying the copy is under way (removed when it's done), so an
    interrupted copy can be finished from src (RidgeProject.finish_interrupted_save)."""
    from .merge import file_hash

    src, dst = Path(src), Path(dst)
    if note is not None:
        Path(note).write_text(
            json.dumps({"target": str(dst), "copy": str(src), "hash": file_hash(src)}), encoding="utf-8"
        )
    mode = "r+b" if dst.exists() else "wb"
    with open(src, "rb") as a, open(dst, mode) as b:
        shutil.copyfileobj(a, b, 4 * 1024 * 1024)
        b.truncate()
        b.flush()
        os.fsync(b.fileno())
    if note is not None:
        Path(note).unlink(missing_ok=True)


class RidgeProject:
    """Thin wrapper over an ifcopenshell.file with Ridge conventions."""

    def __init__(self, model: ifcopenshell.file, path: Path | None = None):
        from . import pset_cache
        from .terrain import forget_surfaces

        forget_surfaces(model)  # (a file that was let go may have been at the same place in memory)
        self._model = model
        pset_cache.watch(model, fresh=True)  # its property sets are read once and remembered (0.24.0)
        pset_cache.forget(model)  # (the same place in memory may have held another file)
        self._cache: dict = {}
        self.path = Path(path) if path else None
        self.snapshot: Path | None = None  # merge-on-save: the file as this session opened it
        self.session: str | None = None  # merge-on-save: this session's id
        self.op_info: dict = {}  # timings and reports of the last regrade, by operation GlobalId

    # ---------- the IFC model and what is remembered about it ----------

    @property
    def model(self) -> ifcopenshell.file:
        """The IFC file in memory."""
        return self._model

    @model.setter
    def model(self, model: ifcopenshell.file):
        """Replacing the model (a merge, a reload) forgets everything remembered about the old one."""
        from . import pset_cache
        from .terrain import forget_surfaces

        for m in (getattr(self, "_model", None), model):  # (TINs read from either: read again)
            if m is not None:
                forget_surfaces(m)
        old = getattr(self, "_model", None)
        if old is not None and old is not model:
            pset_cache.unwatch(old)
        self._model = model
        pset_cache.watch(model, fresh=True)  # its property sets are read once and remembered (0.24.0)
        pset_cache.forget(model)
        self._cache.clear()

    def cached(self, key: str, build):
        """A value worked out from the model once and remembered until forget(key) (or the
        model is replaced). Registries and tile indexes use this instead of ad hoc attributes."""
        if key not in self._cache:
            self._cache[key] = build()
        return self._cache[key]

    def recall(self, key: str, default=None):
        """A remembered value, or default."""
        return self._cache.get(key, default)

    def keep(self, key: str, value) -> None:
        """Remember a value until forget(key) (or the model is replaced)."""
        self._cache[key] = value

    def release(self) -> None:
        """Let go of the model and everything remembered, once the project is closed (0.9.1: a
        closed project could stay referenced from Blender's side, keeping its whole model, about
        70 MB each time a project was opened)."""
        self._cache.clear()
        self.model = None

    def forget(self, *keys: str) -> None:
        """Drop remembered values (all of them when no key is given)."""
        if not keys:
            self._cache.clear()
        for k in keys:
            self._cache.pop(k, None)

    # ---------- construction ----------

    @classmethod
    def create(
        cls,
        name: str,
        epsg: int,
        origin_e: float,
        origin_n: float,
        origin_h: float = 0.0,
        tile_size: float = 100.0,
        unit: LengthUnit | None = None,
        vertical_datum: str | None = None,
    ) -> RidgeProject:
        """Create a new project, drawn in the CRS's own length unit, or in international feet when
        the CRS is in US survey feet (0.11.1, Fen 261123: survey feet are being retired, and
        buildingSMART's rule PJS001 accepts only the international foot). IfcMapConversion's
        Scale then records the 2 ppm between the two, and every crossing between map and local
        coordinates applies it (to_local_xy, to_map_xy, local_gt).

        The local origin (origin_e, origin_n, origin_h) is given in CRS
        coordinates. It should lie near the site so local coordinates stay
        small, keeping single-precision hosts (Blender) accurate. `unit` is the CRS's unit (hosts
        like QGIS may supply it: no pyproj there).
        """
        map_unit = unit or unit_for_crs(epsg)
        unit = drawing_unit(map_unit)
        model = ifcopenshell.api.run("project.create_file", version=SCHEMA)
        project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name=name)

        length = add_length_unit(model, unit)
        area, volume = add_derived_unit(model, unit, 2), add_derived_unit(model, unit, 3)
        ifcopenshell.api.run("unit.assign_unit", model, units=[length, area, volume])

        model3d = ifcopenshell.api.run("context.add_context", model, context_type="Model")
        for ident, target in (("Body", "MODEL_VIEW"), ("Axis", "GRAPH_VIEW"), ("FootPrint", "PLAN_VIEW")):
            ifcopenshell.api.run(
                "context.add_context",
                model,
                context_type="Model",
                context_identifier=ident,
                target_view=target,
                parent=model3d,
            )
        plan = ifcopenshell.api.run("context.add_context", model, context_type="Plan")
        ifcopenshell.api.run(
            "context.add_context",
            model,
            context_type="Plan",
            context_identifier="Annotation",
            target_view="PLAN_VIEW",
            parent=plan,
        )

        self = cls(model)
        self._set_georeferencing(epsg, map_unit, origin_e, origin_n, origin_h, vertical_datum, unit)

        site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
        ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=site)

        for chunk in Chunk:
            group = ifcopenshell.api.run("group.add_group", model, name=f"Ridge: {chunk.value}")
            self._set_pset(group, "Ridge_Chunk", {"Key": chunk.name})

        self.set_pset(
            project,
            "Ridge_Project",
            {
                "RidgeVersion": __version__,
                "FormatVersion": FORMAT_VERSION,
                "EPSG": epsg,
                "TileSize": float(tile_size),
                "CoordinateDecimals": self.COORD_DECIMALS,
            },
        )
        self.upgrade()
        return self

    @property
    def format_version(self) -> int:
        """The Ridge file format this file is in (see FORMAT_VERSION)."""
        return int((cached_pset(self.ifc_project, "Ridge_Project") or {}).get("FormatVersion", 1))

    def upgrade(self) -> bool:
        """Bring a file from an older Ridge up to date. Returns True if anything changed.

        Each step is written so that running it on an up-to-date file does nothing. A file
        from a newer Ridge than this one is refused rather than half understood."""
        from . import objects, phases, sources, states

        found = self.format_version
        if found > FORMAT_VERSION:
            raise NewerFileError(
                f"This project was saved by a newer Ridge (file format {found}; this Ridge reads up to "
                f"{FORMAT_VERSION}). Update Ridge in this app to open it."
            )
        changed = phases.ensure(self)
        from . import plants as _plants

        r = _plants.regroup_by_species(self)  # plant kinds one per species (0.23); nothing when they are
        changed = changed or any(r.values())
        from . import retaining as _retaining

        changed = bool(_retaining.remove_strays(self)) or changed  # 0.50: copies of drawn walls, out
        if found < FORMAT_VERSION:
            from . import grading, pads

            if found < 2:
                states.upgrade_overrides(self)
                objects.upgrade_types(self)
                sources.upgrade(self)
                self._upgrade_units()
            pads.upgrade(self)  # format 3: pads are Areas
            grading.ensure_tags(self)
            self.set_pset(self.ifc_project, "Ridge_Project", {"FormatVersion": FORMAT_VERSION})
            changed = True
        return self.stamp() or changed

    def stamp(self) -> bool:
        """Record Ridge (and its version) as the application that wrote the file. True if changed."""
        m = self.model
        app = next((a for a in m.by_type("IfcApplication") if a.ApplicationIdentifier == "Ridge"), None)
        pset = cached_pset(self.ifc_project, "Ridge_Project") or {}
        if app is not None and app.Version == __version__ and pset.get("RidgeVersion") == __version__:
            return False
        if app is None:
            org = m.createIfcOrganization("RDG", "Regenerative Design Group", None, None, None)
            app = m.createIfcApplication(org, __version__, "Ridge", "Ridge")
        app.Version = __version__
        self.set_pset(self.ifc_project, "Ridge_Project", {"RidgeVersion": __version__})
        return True

    def _upgrade_units(self) -> None:
        """Areas and volumes in the project's own units (format 1 declared meters in feet projects),
        converting the quantities already stored."""
        unit = self.length_unit
        assignment = self.ifc_project.UnitsInContext
        units = list(assignment.Units)
        if unit.is_metric or not any(u.is_a("IfcSIUnit") and u.UnitType == "VOLUMEUNIT" for u in units):
            return
        keep = [
            u for u in units if (u.UnitType if u.is_a("IfcNamedUnit") else None) not in ("AREAUNIT", "VOLUMEUNIT")
        ]
        assignment.Units = keep + [add_derived_unit(self.model, unit, 2), add_derived_unit(self.model, unit, 3)]
        for q in self.model.by_type("IfcQuantityVolume"):
            q.VolumeValue = q.VolumeValue / unit.metres**3
        for q in self.model.by_type("IfcQuantityArea"):
            q.AreaValue = q.AreaValue / unit.metres**2

    def _set_georeferencing(self, epsg, unit: LengthUnit, e, n, h, vertical_datum=None, drawn: LengthUnit = None):
        """unit: the CRS's (the map unit); drawn: the project's own, when it differs."""
        m = self.model
        ifcopenshell.api.run("georeference.add_georeferencing", m)
        conversion = m.by_type("IfcMapConversion")[0]
        crs = conversion.TargetCRS
        crs.Name = f"EPSG:{epsg}"
        crs.MapUnit = add_length_unit(m, unit)
        for attr, value in describe_crs(epsg).items():  # names for people and other software
            setattr(crs, attr, value)
        if vertical_datum:
            crs.VerticalDatum = vertical_datum
        conversion.Eastings = float(e)
        conversion.Northings = float(n)
        conversion.OrthogonalHeight = float(h)
        conversion.XAxisAbscissa = 1.0
        conversion.XAxisOrdinate = 0.0
        # project units to map units: 1.0 when they are the same; 0.999998 for international feet
        # drawn in a US-survey-foot CRS (applied to X and Y; heights are not scaled in IFC 4.3)
        conversion.Scale = 1.0 if drawn is None else drawn.metres / unit.metres

    # ---------- persistence ----------

    @classmethod
    def open(cls, path) -> RidgeProject:
        """Open an existing Ridge project file (rounding older files' coordinates once; a save
        that was cut short finished first)."""
        cls.finish_interrupted_save(path)
        model = ifcopenshell.open(str(path))
        if not is_ridge_model(model):  # 0.94.0: an outside IFC (buildingSMART's samples crashed here)
            raise NotRidgeError(
                f"{Path(path).name} is an IFC that Ridge didn't make ({model.schema}), so it isn't opened as a Ridge "
                "project (Ridge would write its own into it). Open or start a Ridge project, then bring it in with "
                "General › Import › IFC: its plants become Ridge's, the rest is linked in Structures."
            )
        p = cls(model, path)
        p.round_coordinates()
        p.upgrade()
        return p

    COORD_DECIMALS = 3

    def round_coordinates(self) -> bool:
        """Store coordinates to 0.001 project units (a third of a millimeter in feet).

        Writing full 17-digit numbers is most of the time it takes to save a large
        project; 0.001 is far inside terrain tolerances and identical everywhere, so
        shared tile edges still match exactly. Done once per file, then marked."""
        import numpy as np

        done = (cached_pset(self.ifc_project, "Ridge_Project") or {}).get("CoordinateDecimals")
        if done == self.COORD_DECIMALS:
            return False
        for cls_name in ("IfcCartesianPointList3D", "IfcCartesianPointList2D"):
            for pl in self.model.by_type(cls_name):
                pl.CoordList = np.round(np.array(pl.CoordList, float), self.COORD_DECIMALS).tolist()
        self._set_pset(self.ifc_project, "Ridge_Project", {"CoordinateDecimals": self.COORD_DECIMALS})
        from .terrain import forget_surfaces

        forget_surfaces(self.model)  # (TINs changed in place: read again)
        return True

    def save(self, path=None):
        """Write the project to path (or its current path), safely, as a revision of the same file.

        The whole file is written first in Ridge's own folder (not beside the project: a cloud
        drive never sees it), checked complete, and then copied INTO the existing file: the file
        stays the same file, so Google Drive and the like keep it as one file with revisions
        (Fen 261202: swapping a new file in made Drive see "a new file each time"). The version
        being replaced is kept as a backup first (the last BACKUPS_KEPT; see backups()), and a note
        says a copy is under way: if that copy is ever cut short (power lost mid-save), opening the
        project puts the complete version back (finish_interrupted_save)."""
        path = Path(path) if path else self.path
        if path is None:
            raise ValueError("No path given")
        path.parent.mkdir(parents=True, exist_ok=True)
        history = getattr(self, "history", None)
        if history is not None:  # (0.53: what was changed and not yet a step of Undo is one, before the tidy-up)
            history.mark(history.hint or "Changes saved")
        self.tidy(path)
        if history is not None:
            # (what the tidy-up changed is undone with the step before it, never a step of its own)
            history.absorb()
        tmp = self._cache_dir(path) / f"{path.name}.saving"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.model.write(str(tmp))
            _check_complete(tmp)
            if path.exists():
                self.keep_backup(path)
            write_in_place(tmp, path, note=self._cache_dir(path) / f"{path.name}.saving.json")
        finally:
            tmp.unlink(missing_ok=True)
        self.path = path
        self.clear_recovery()
        return path

    @classmethod
    def finish_interrupted_save(cls, path) -> bool:
        """A save of the project at path that was cut short mid-copy: its complete version put
        back (in place). Returns True if it did (the app says so)."""
        from .merge import cache_dir, file_hash

        path = Path(path)
        note = cache_dir(path) / f"{path.name}.saving.json"
        if not note.exists():
            return False
        try:
            info = json.loads(note.read_text(encoding="utf-8"))
            done = Path(info["copy"])
        except (ValueError, KeyError):
            note.unlink(missing_ok=True)
            return False
        if path.exists() and file_hash(path) == info.get("hash"):
            note.unlink(missing_ok=True)  # (it finished after all)
            return False
        if not done.exists() or file_hash(done) != info.get("hash"):
            note.unlink(missing_ok=True)
            return False
        write_in_place(done, path, note=None)
        note.unlink(missing_ok=True)
        done.unlink(missing_ok=True)
        from . import log

        log.note(f"The last save of {path.name} was cut short: its complete version was put back")
        return True

    def tidy(self, path=None) -> dict:
        """What other software expects of the file, put right before each save (header, shared
        georeferencing, cuts attached to the terrain, no repeated points, honest closed solids,
        nothing left unused): see ridge_core.housekeeping. A failure here never stops a save."""
        from . import housekeeping

        try:
            return housekeeping.tidy(self, path)
        except Exception as e:
            from . import log

            log.caught(e, "tidying the IFC for other software before saving")
            return {}

    # ---------- backups and crash recovery (both kept in the Ridge cache, never beside the project) ----------

    def cache_folder(self) -> Path:
        """Ridge's cache folder for this project's file on this computer (never beside the file, never the IFC)."""
        return self._cache_dir()

    def _cache_dir(self, path=None) -> Path:
        from .merge import cache_dir

        return cache_dir(path or self.path)

    def keep_backup(self, path: Path) -> Path:
        """Copy the project file at path into the Ridge cache's backups (the last BACKUPS_KEPT are
        kept). Returns the copy."""
        folder = self._cache_dir(path) / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        copy = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{path.name}"
        shutil.copy2(path, copy)
        for old in sorted(folder.glob(f"*-{path.name}"))[:-BACKUPS_KEPT]:
            old.unlink(missing_ok=True)
        return copy

    def backups(self) -> list[Path]:
        """Earlier saved versions of this project, newest first."""
        if self.path is None:
            return []
        return sorted((self._cache_dir() / "backups").glob(f"*-{self.path.name}"), reverse=True)

    def _recovery_path(self, path=None) -> Path:
        """This session's own recovery copy: each open session (each app) has its own, so one
        app saving never removes the unsaved work of another that crashed."""
        import uuid

        if not self.session:
            self.session = uuid.uuid4().hex[:8]
        path = Path(path or self.path)
        return self._cache_dir(path) / f"{path.name}.{self.session}.recovery.ifc"

    @classmethod
    def _recovery_copies(cls, path) -> list[Path]:
        """Every session's recovery copy for the project at path, newest first."""
        path = Path(path)
        found = cls(None, path)._cache_dir(path).glob(f"{path.name}.*.recovery.ifc")  # type: ignore[arg-type]
        return sorted(found, key=lambda f: f.stat().st_mtime, reverse=True)

    def write_recovery(self) -> Path | None:
        """Write a recovery copy of the unsaved model (after each Refresh). The project file
        itself is not touched; a normal save removes the copy. Beside it goes a note of which
        version of the project file the work was based on, so it is only ever offered back
        when restoring it cannot overwrite anyone else's save."""
        if self.path is None:
            return None
        from .merge import file_hash

        target = self._recovery_path()
        tmp = target.with_name(target.name + ".writing")
        try:
            self.model.write(str(tmp))
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        based_on = self.snapshot if self.snapshot and Path(self.snapshot).exists() else self.path
        note = {"based_on": file_hash(based_on) if Path(based_on).exists() else None, "time": time.time()}
        target.with_suffix(".json").write_text(json.dumps(note), encoding="utf-8")
        return target

    def clear_recovery(self) -> None:
        """Forget the recovery copy (the work it held is saved, or was discarded)."""
        if self.path is not None:
            rec = self._recovery_path()
            rec.unlink(missing_ok=True)
            rec.with_suffix(".json").unlink(missing_ok=True)

    @classmethod
    def recovery_status(cls, path) -> dict | None:
        """Unsaved work left by a session that ended without saving, for the project at path:
        {"path": the recovery copy, "time": when it was written, "safe": bool}, or None.

        "safe" means the project file is still exactly the version that work was based on, so
        restoring it loses nothing. If someone has saved the project since, it is not safe:
        the app says so and leaves the copy where it is rather than overwrite their save."""
        from .merge import file_hash

        path = Path(path)
        copies = cls._recovery_copies(path) if path.exists() else []
        if not copies:
            return None
        rec = copies[0]
        note_file = rec.with_suffix(".json")
        if not note_file.exists():
            return None
        try:
            note = json.loads(note_file.read_text(encoding="utf-8"))
        except ValueError:
            note = {}
        return {
            "path": rec,
            "time": note.get("time") or rec.stat().st_mtime,
            "safe": bool(note.get("based_on")) and note.get("based_on") == file_hash(path),
        }

    @classmethod
    def recovery_for(cls, path) -> Path | None:
        """The recovery copy for the project at path when it is safe to restore, else None."""
        status = cls.recovery_status(path)
        return status["path"] if status and status["safe"] else None

    @classmethod
    def restore_recovery(cls, path) -> Path:
        """Put the recovered work in place of the project file at path (the person agreed).
        The file being replaced is kept as a backup first. Returns path, ready to open."""
        path = Path(path)
        rec = cls.recovery_for(path)
        if rec is None:
            raise FileNotFoundError(f"No unsaved work that can be safely restored for {path.name}")
        cls(None, path).keep_backup(path)  # type: ignore[arg-type]
        write_in_place(rec, path)  # (the same file, a new revision: Fen 261202)
        rec.unlink(missing_ok=True)
        cls.discard_recovery(path)
        return path

    def set_aside_recovery(self, until=None) -> list[Path]:
        """Put the recovery copies written up to `until` (a time; all when None) among this project's
        backups, where Restore a backup finds them, and out of the recovery note. Returns the copies kept."""
        folder = self._cache_dir() / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        kept = []
        for rec in self._recovery_copies(self.path):
            if until is not None and rec.stat().st_mtime > until + 1:
                continue
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(rec.stat().st_mtime))
            dest = folder / f"{stamp}-unsaved-{self.path.name}"
            shutil.move(rec, dest)
            rec.with_suffix(".json").unlink(missing_ok=True)
            kept.append(dest)
        return kept

    @classmethod
    def discard_recovery(cls, path) -> None:
        """Throw the recovery copies for the project at path away (the person declined them,
        or one has just been restored)."""
        for rec in cls._recovery_copies(path):
            rec.unlink(missing_ok=True)
            rec.with_suffix(".json").unlink(missing_ok=True)

    # ---------- queries ----------

    @property
    def ifc_project(self):
        """The IfcProject."""
        return self.model.by_type("IfcProject")[0]

    @property
    def site(self):
        """The IfcSite everything is contained in."""
        return self.model.by_type("IfcSite")[0]

    # The site's latitude and longitude (0.42, Fen 261209: Sun Position's location "automatically assigned to the
    # center of the project", and shown to check in a map): IFC's own place for them, IfcSite.RefLatitude and
    # RefLongitude. QGIS works them out (it can convert the project's coordinate system; Blender can't) and writes
    # them; both apps read them.
    @staticmethod
    def _dms(value: float) -> tuple:
        sign = -1 if value < 0 else 1
        v = abs(float(value))
        d = int(v)
        m = int((v - d) * 60)
        sec = (v - d - m / 60.0) * 3600.0
        s = int(sec)
        millionths = int(round((sec - s) * 1e6))
        if millionths >= 1_000_000:
            s, millionths = s + 1, 0
        return tuple(sign * x for x in (d, m, s, millionths))

    @staticmethod
    def _degrees(dms) -> float:
        d, m, s, *rest = [float(x) for x in dms]
        return d + m / 60.0 + (s + (rest[0] if rest else 0.0) / 1e6) / 3600.0

    def site_latlon(self):
        """(latitude, longitude) in degrees (WGS 84), or None when the file has none yet."""
        site = self.site
        if not site.RefLatitude or not site.RefLongitude:
            return None
        return self._degrees(site.RefLatitude), self._degrees(site.RefLongitude)

    def set_site_latlon(self, lat: float, lon: float) -> bool:
        """Write them, if they differ (by more than a hundredth of a second) from what is there. Returns whether
        anything was written."""
        have = self.site_latlon()
        if have is not None and abs(have[0] - lat) < 3e-6 and abs(have[1] - lon) < 3e-6:
            return False
        self.site.RefLatitude, self.site.RefLongitude = self._dms(lat), self._dms(lon)
        return True

    def work_out_latlon(self):
        """(latitude, longitude) of the project's origin from its coordinate system, or None where that can't be
        converted here (pyproj is in QGIS's Python and where a project is made, not in Blender's). 0.105.30 (Fen
        261223: a project made fresh in QGIS had none in Blender, and a solar clearing could not be worked out)."""
        try:
            from pyproj import Transformer

            lon, lat = Transformer.from_crs(f"EPSG:{self.epsg}", "EPSG:4326", always_xy=True).transform(
                float(self.origin[0]), float(self.origin[1]))  # fmt: skip
        except Exception:  # noqa: BLE001 (no pyproj here, or a system it does not know: none, said by the caller)
            return None
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None
        return float(lat), float(lon)

    def keep_latlon(self) -> bool:
        """The file given its latitude and longitude when it has none and they can be worked out here. Returns
        whether they were written (the caller marks the project changed)."""
        if self.site_latlon() is not None:
            return False
        at = self.work_out_latlon()
        return bool(at) and self.set_site_latlon(*at)

    def latlon_text(self) -> str:
        """One line to paste into a map: "42.360100, -72.519900" ("" when not known yet)."""
        at = self.site_latlon()
        return f"{at[0]:.6f}, {at[1]:.6f}" if at else ""

    @property
    def epsg(self) -> int:
        """The project CRS's EPSG code."""
        name = self.model.by_type("IfcProjectedCRS")[0].Name
        return int(name.split(":")[1])

    @property
    def length_unit(self) -> LengthUnit:
        """The project length unit (e.g. US survey foot)."""
        units = self.ifc_project.UnitsInContext.Units
        # (is_a first: asking a unit without a UnitType, the currency, for one made IfcOpenShell look
        # through the whole file; 0.5 s on a big project, at every panel redraw: Fen 261203)
        length = next(u for u in units if u.is_a("IfcNamedUnit") and u.UnitType == "LENGTHUNIT")
        return read_length_unit(length)

    def _unit_metres(self, unit_type: str) -> float:
        for u in self.ifc_project.UnitsInContext.Units:
            if u.is_a("IfcNamedUnit") and u.UnitType == unit_type:
                return 1.0 if u.is_a("IfcSIUnit") else float(u.ConversionFactor.ValueComponent.wrappedValue)
        return 1.0

    @property
    def volume_unit_m3(self) -> float:
        """Cubic meters in one of the file's volume units (what IFC quantities are stored in)."""
        return self._unit_metres("VOLUMEUNIT")

    def to_file_volume(self, volume_project_units3: float) -> float:
        """A volume in project length units cubed, in the file's declared volume unit."""
        return volume_project_units3 * self.length_unit.metres**3 / self.volume_unit_m3

    @property
    def origin(self) -> tuple[float, float, float]:
        """(easting, northing, height) of the local origin in CRS units."""
        c = self.model.by_type("IfcMapConversion")[0]
        return (c.Eastings, c.Northings, c.OrthogonalHeight)

    @property
    def map_scale(self) -> float:
        """Map units in one project unit, across (IfcMapConversion.Scale): 1.0, or 0.999998 for a
        project in international feet on a US-survey-foot CRS (0.11.1). Heights are not scaled."""
        return self.cached("map_scale", lambda: float(self.model.by_type("IfcMapConversion")[0].Scale or 1.0))

    def to_local_xy(self, e, n):
        """Map (CRS) eastings and northings to local x and y (numbers or arrays)."""
        oe, on, _oh = self.origin
        k = 1.0 / self.map_scale
        return (e - oe) * k, (n - on) * k

    def to_map_xy(self, x, y):
        """Local x and y to map (CRS) eastings and northings (numbers or arrays)."""
        oe, on, _oh = self.origin
        s = self.map_scale
        return x * s + oe, y * s + on

    def map_points(self, pts) -> np.ndarray:
        """Local points, (n, 2) or (n, 3) (or one point), to map: x and y with the map scale, z plus
        the origin's height (heights are not scaled)."""
        a = np.array(pts, float)
        flat = a.ndim == 1
        a = np.atleast_2d(a)
        e, n = self.to_map_xy(a[..., 0], a[..., 1])
        a[..., 0], a[..., 1] = e, n
        if a.shape[-1] > 2:
            a[..., 2] += self.origin[2]
        return a[0] if flat else a

    def local_points(self, pts) -> np.ndarray:
        """Map points, (n, 2) or (n, 3) (or one point), to local (the inverse of map_points)."""
        a = np.array(pts, float)
        flat = a.ndim == 1
        a = np.atleast_2d(a)
        x, y = self.to_local_xy(a[..., 0], a[..., 1])
        a[..., 0], a[..., 1] = x, y
        if a.shape[-1] > 2:
            a[..., 2] -= self.origin[2]
        return a[0] if flat else a

    def geom_to_map(self, g):
        """A shapely geometry from local to map coordinates (x and y only)."""
        import shapely

        return shapely.transform(g, lambda c: self.map_points(c))

    def geom_to_local(self, g):
        """A shapely geometry from map to local coordinates (x and y only)."""
        import shapely

        return shapely.transform(g, lambda c: self.local_points(c))

    def local_gt(self, gt) -> tuple:
        """A raster's GDAL geotransform (map units) as one that gives local x and y directly, for
        code that works out cell positions: local = gt[0] + (col + 0.5) * gt[1], and back."""
        oe, on, _oh = self.origin
        k = 1.0 / self.map_scale
        x0, dx, rx, y0, ry, dy = gt
        return ((x0 - oe) * k, dx * k, rx * k, (y0 - on) * k, ry * k, dy * k)

    @property
    def local_origin(self) -> tuple[float, float, float]:
        """The origin to pass with a local_gt: (0, 0, height of the origin)."""
        return (0.0, 0.0, self.origin[2])

    def local_affine(self) -> list:
        """shapely.affinity.affine_transform's matrix taking map geometry to local."""
        oe, on, _oh = self.origin
        k = 1.0 / self.map_scale
        return [k, 0.0, 0.0, k, -oe * k, -on * k]

    def map_affine(self) -> list:
        """shapely.affinity.affine_transform's matrix taking local geometry to map."""
        oe, on, _oh = self.origin
        s = self.map_scale
        return [s, 0.0, 0.0, s, oe, on]

    def context(self, identifier="Body", context_type="Model"):
        """A representation subcontext, e.g. Body or FootPrint."""
        for ctx in self.model.by_type("IfcGeometricRepresentationSubContext"):
            if ctx.ContextIdentifier == identifier and ctx.ContextType == context_type:
                return ctx
        raise KeyError(identifier)

    def chunk_group(self, chunk: Chunk):
        """The IfcGroup for a chunk."""

        def index():
            out = {}
            for group in self.model.by_type("IfcGroup"):
                pset = cached_pset(group, "Ridge_Chunk")
                if pset and pset.get("Key"):
                    out[pset["Key"]] = group
            return out

        try:
            return self.cached("chunk_groups", index)[chunk.name]
        except KeyError:
            self.forget("chunk_groups")
            raise KeyError(chunk) from None

    def to_local(self, e, n, h=0.0):
        """Map coordinates to local project coordinates."""
        x, y = self.to_local_xy(e, n)
        return (x, y, h - self.origin[2])

    def to_map(self, x, y, z=0.0):
        """Local project coordinates to map coordinates."""
        e, n = self.to_map_xy(x, y)
        return (e, n, z + self.origin[2])

    # ---------- helpers for element modules ----------

    def set_pset(self, product, name, props: dict):
        """Set properties in a property set of product, creating the set if needed. Properties
        not named are left alone; a value of None removes that property. The set is product's
        own: a set of that name its type has is never the one written (0.26: a plant's own ground
        treatment changed its whole species')."""
        pset = cached_pset(product, name, should_inherit=False)
        if pset:
            pset_entity = self.model.by_id(pset["id"])
        else:
            pset_entity = ifcopenshell.api.run("pset.add_pset", self.model, product=product, name=name)
        ifcopenshell.api.run("pset.edit_pset", self.model, pset=pset_entity, properties=props)

    _set_pset = set_pset  # the name used before 0.8

    @staticmethod
    def pset_values(product, name) -> dict:
        """The values in a property set of product, by property name, and nothing else.

        IfcOpenShell's get_pset adds its own "id" entry (the set's entity number) to what it
        returns, which silently replaces a property that is itself called "id": the usual
        name of the first field of a GIS layer. Use this wherever the property names are not
        Ridge's own (imported attributes)."""
        for rel in getattr(product, "IsDefinedBy", None) or []:
            if not rel.is_a("IfcRelDefinesByProperties"):
                continue
            pset = rel.RelatingPropertyDefinition
            if pset.is_a("IfcPropertySet") and pset.Name == name:
                return {
                    p.Name: (p.NominalValue.wrappedValue if p.NominalValue is not None else None)
                    for p in pset.HasProperties
                    if p.is_a("IfcPropertySingleValue")
                }
        return {}

    def remove_pset(self, product, name) -> bool:
        """Remove a property set from product. True if there was one. Product's own, as set_pset
        writes it: never a set of that name its type has (review 261205)."""
        pset = cached_pset(product, name, should_inherit=False)
        if not pset:
            return False
        ifcopenshell.api.run("pset.remove_pset", self.model, product=product, pset=self.model.by_id(pset["id"]))
        return True

    def new_element(
        self,
        ifc_class: str,
        name: str,
        chunk: Chunk | None = None,
        *,
        predefined_type: str | None = None,
        object_type: str | None = None,
        matrix=None,
        contained: bool = True,
    ):
        """Create an element the way every Ridge element starts: in the site, placed (at the
        local origin, or at matrix in project units), and in its chunk. Element modules add
        their geometry and property sets, then states.mark_added_in_state()."""
        m = self.model
        kwargs = {"predefined_type": predefined_type} if predefined_type else {}
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class=ifc_class, name=name, **kwargs)
        if object_type:
            el.PredefinedType = "USERDEFINED"
            el.ObjectType = object_type
        if contained:
            ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=self.site)
        if matrix is None:
            ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        else:
            ifcopenshell.api.run("geometry.edit_object_placement", m, product=el, matrix=matrix, is_si=False)
        if chunk is not None:
            self.assign_chunk(el, chunk)
        return el

    def assign_chunk(self, product, chunk: Chunk):
        """Put an element in a chunk's group."""
        ifcopenshell.api.run("group.assign_group", self.model, products=[product], group=self.chunk_group(chunk))
