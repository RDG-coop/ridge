"""Sun Shade Analysis inside Ridge for Blender (RDG's add-on, needing VI-Suite).

Its panels move under Ridge › Tools, the steps as sub-panels of Sun Shade Analysis. With a
Ridge project open, its location comes from the project (CRS and origin, no BlenderGIS
needed) and every run also writes the sun hours as a GeoTIFF beside the IFC, recorded in it,
so QGIS loads it as a layer (RDG request 0.7.0).
Without VI-Suite its panels say so (VI-Suite is a separate download, about 260 MB).
"""

from __future__ import annotations

import os

import bpy
import numpy as np

from . import sun_shade_analysis as ssa

PARENT = "RIDGE_PT_tools"  # Ridge's Tools panel; the steps are sub-panels of Sun Shade Analysis


def _parent() -> str:
    """Ridge's Tools panel as it is registered (0.105.25: its name carries the sections' order)."""
    try:
        from ...ui import panel_id

        return panel_id(PARENT)
    except ImportError:  # (the extension on its own, without Ridge round it)
        return PARENT
_ORIGINAL = {}


def ridge_session():
    from ...session import SESSION

    return SESSION if SESSION.project is not None else None


def _scene_crs(scene):
    """The project's CRS and origin when a Ridge project is open (Blender X/Y are local × scale)."""
    s = ridge_session()
    if s is not None:
        oe, on, _ = s.project.origin
        return (f"EPSG:{s.project.epsg}", oe * s.scale, on * s.scale)
    return _ORIGINAL["scene_crs"](scene)


def export_hours(ob, path):
    """The sun hours of a result object as a GeoTIFF in the project's CRS (cells in CRS units)."""
    s = ridge_session()
    g = ob["ssa_grid"]
    nx, ny, size = int(g["nx"]), int(g["ny"]), float(g["size"])
    me = ob.data
    n = len(me.polygons)
    ci, cj, hrs = np.empty(n, np.int32), np.empty(n, np.int32), np.empty(n, np.float32)
    me.attributes["ssa_i"].data.foreach_get("value", ci)
    me.attributes["ssa_j"].data.foreach_get("value", cj)
    me.attributes["sun_hours"].data.foreach_get("value", hrs)
    arr = np.full((ny, nx), -9999.0, dtype=np.float32)
    arr[ny - 1 - cj, ci] = hrs
    sc, ms = s.scale, s.project.map_scale  # Blender metres to local units, local to map (0.11.1)
    ulx, uly = s.project.to_map_xy(g["ox"] / sc, (g["oy"] + ny * size) / sc)
    ssa.write_geotiff(str(path), arr, size / sc * ms, ulx, uly, s.project.epsg, False, nodata=-9999)
    return path


class _RunInRidge:
    """After each run: the result to a GeoTIFF beside the IFC, recorded for QGIS."""

    @staticmethod
    def execute(op, context):
        r = _ORIGINAL["run"](op, context)
        s = ridge_session()
        if s is None or "FINISHED" not in r:
            return r
        from ...ridge_core.resultrasters import ResultRasters

        ob = ssa.active_result(context)
        if ob is None:
            return r
        rr = ResultRasters(s.project)
        folder = rr.folder()
        folder.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in ob.name).strip("_") or "sun_hours"
        path = folder / f"{safe}.tif"
        try:
            export_hours(ob, path)
            rr.add(f"Sun hours: {ob.name}", path, kind="sun_hours", unit="hours/day")
            s.ifc_dirty = True
            op.report({"INFO"}, f"Sun hours saved for QGIS: {path.name} (Save to record it in the IFC)")
        except Exception as e:  # the analysis itself worked: say what didn't
            op.report({"WARNING"}, f"The result couldn't be written for QGIS: {e}")
        return r


def register():
    _ORIGINAL["scene_crs"] = ssa.scene_crs
    ssa.scene_crs = _scene_crs
    _ORIGINAL["run"] = ssa.SSA_OT_run.execute
    ssa.SSA_OT_run.execute = _RunInRidge.execute
    ssa.SSA_PT_main.bl_category = "Ridge"
    ssa.SSA_PT_main.bl_parent_id = _parent()
    ssa.SSA_PT_main.bl_options = {"DEFAULT_CLOSED"}
    for cls in ssa.classes:
        if issubclass(cls, bpy.types.Panel):
            cls.bl_category = "Ridge"
            if cls is not ssa.SSA_PT_main:
                # RDG report (0.8.0): the steps showed as eight sections of the Ridge tab itself.
                # They belong inside Sun Shade Analysis, which sits under Terrain Analysis.
                cls.bl_parent_id = ssa.SSA_PT_main.__name__
                cls.bl_options = set(getattr(cls, "bl_options", set())) | {"DEFAULT_CLOSED"}
    ssa.register()


def unregister():
    # 0.82.0 (Fen's diagnostics 261216: "type object 'Scene' has no attribute 'ssa'" at unload, from the script's own
    # unregister): its setting removed only if it is there, then each class only if registered; the script itself
    # is RDG's, kept as it is
    if hasattr(bpy.types.Scene, "ssa"):
        del bpy.types.Scene.ssa
    for cls in reversed(ssa.classes):
        if getattr(cls, "is_registered", True):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:  # (not registered after all: nothing to undo)
                pass
    if "scene_crs" in _ORIGINAL:
        ssa.scene_crs = _ORIGINAL.pop("scene_crs")
    if "run" in _ORIGINAL:
        ssa.SSA_OT_run.execute = _ORIGINAL.pop("run")


__all__ = ["register", "unregister", "export_hours", "os"]
