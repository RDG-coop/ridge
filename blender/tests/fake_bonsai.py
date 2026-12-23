"""A stand-in for Bonsai, so Ridge's Bonsai mode runs in headless tests.

It mimics the small part of Bonsai's API Ridge uses: bonsai.tool.Ifc.get(),
get_path(), get_object(element), Project.get_project_props(), Blender.get_object_bim_props(obj) (0.104.0: found by
the strict mode, the fake had none, so Ridge's clean-up of deleted elements never ran in the tests), and the
bim.load_project / load_project_elements / save_project operators. Each IFC
product with geometry gets an empty object, as Bonsai would create.
"""

import sys
import types

import bpy
import ifcopenshell
import ifcopenshell.util.selector

STATE = {"file": None, "path": None, "objects": {}}


class _Ifc:
    @staticmethod
    def get():
        return STATE["file"]

    @staticmethod
    def get_path():
        return STATE["path"]

    @staticmethod
    def get_object(element):
        name = STATE["objects"].get(element.id())
        return bpy.data.objects.get(name) if name else None

    @staticmethod
    def unlink(obj=None, element=None):
        for k, v in list(STATE["objects"].items()):
            if obj is not None and v == obj.name:
                del STATE["objects"][k]


class _Blender:
    """Bonsai's tool.Blender: an object's IFC id (0 for an object that isn't the IFC's)."""

    @staticmethod
    def get_object_bim_props(obj):
        ids = [k for k, v in STATE["objects"].items() if v == obj.name]
        return types.SimpleNamespace(ifc_definition_id=ids[0] if ids else 0)


class _Props:
    filter_mode = "NONE"
    filter_query = ""


class _Project:
    props = _Props()

    @classmethod
    def get_project_props(cls):
        return cls.props


def _load(path, blacklist=""):
    f = ifcopenshell.open(path)
    STATE.update(file=f, path=path, objects={})
    skip = set(ifcopenshell.util.selector.filter_elements(f, blacklist)) if blacklist else set()
    col = bpy.data.collections.get("IfcProject/fake") or bpy.data.collections.new("IfcProject/fake")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    for el in list(f.by_type("IfcProduct")) + list(f.by_type("IfcTypeProduct")):
        if el in skip:
            continue
        obj = bpy.data.objects.new(f"{el.is_a()}/{el.Name}", None)
        col.objects.link(obj)
        STATE["objects"][el.id()] = obj.name


class BIM_OT_load_project(bpy.types.Operator):
    bl_idname = "bim.load_project"
    bl_label = "fake load"
    filepath: bpy.props.StringProperty()
    is_advanced: bpy.props.BoolProperty()
    should_start_fresh_session: bpy.props.BoolProperty(default=True)

    def execute(self, ctx):
        STATE["pending"] = self.filepath
        STATE["fresh_sessions"] = STATE.get("fresh_sessions", 0) + int(self.should_start_fresh_session)
        if not self.is_advanced:
            _load(self.filepath)
        return {"FINISHED"}


class IfcImportSettings:
    """Bonsai's import settings: frames the view at the end of a load (setup_viewport_camera)."""

    should_setup_viewport_camera = True

    @staticmethod
    def factory(context=None, path=None, logger=None):
        return IfcImportSettings()


class BIM_OT_load_project_elements(bpy.types.Operator):
    bl_idname = "bim.load_project_elements"
    bl_label = "fake load elements"

    def execute(self, ctx):
        props = _Project.props
        settings = IfcImportSettings.factory(ctx, STATE["pending"], None)
        _load(STATE["pending"], props.filter_query if props.filter_mode == "BLACKLIST" else "")
        if settings.should_setup_viewport_camera and STATE.get("camera_fails"):
            # as Bonsai 0.9 in Fen's file (261201): its select_all refused at the end of the load
            raise RuntimeError("Operator bpy.ops.object.select_all.poll() failed, context is incorrect")
        return {"FINISHED"}


class BIM_OT_save_project(bpy.types.Operator):
    bl_idname = "bim.save_project"
    bl_label = "fake save"

    def execute(self, ctx):
        STATE["file"].write(STATE["path"])
        return {"FINISHED"}


class IfcStore:
    """Bonsai's own store of the file it has loaded (the part Ridge uses: purge, 0.105.39)."""

    @staticmethod
    def purge():
        STATE["file"], STATE["path"], STATE["objects"] = None, None, {}


def install():
    tool = types.ModuleType("bonsai.tool")
    tool.Ifc, tool.Project, tool.Blender = _Ifc, _Project, _Blender
    pkg = types.ModuleType("bonsai")
    pkg.tool = tool
    bim = types.ModuleType("bonsai.bim")
    imp = types.ModuleType("bonsai.bim.import_ifc")
    imp.IfcImportSettings = IfcImportSettings
    bim.import_ifc, pkg.bim = imp, bim
    ifc = types.ModuleType("bonsai.bim.ifc")
    ifc.IfcStore = IfcStore
    bim.ifc = ifc
    sys.modules["bonsai"], sys.modules["bonsai.tool"] = pkg, tool
    sys.modules["bonsai.bim"], sys.modules["bonsai.bim.import_ifc"] = bim, imp
    sys.modules["bonsai.bim.ifc"] = ifc
    for cls in (BIM_OT_load_project, BIM_OT_load_project_elements, BIM_OT_save_project):
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass


def uninstall():
    for m in ("bonsai", "bonsai.tool", "bonsai.bim", "bonsai.bim.import_ifc", "bonsai.bim.ifc"):
        sys.modules.pop(m, None)
    for cls in (BIM_OT_load_project, BIM_OT_load_project_elements, BIM_OT_save_project):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
