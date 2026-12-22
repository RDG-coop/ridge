"""Adding Blender objects to the Ridge project: right-click › Add to Ridge, the + of the
Entourage and Objects list, or dragging an object into an Entourage or Hardscape collection
(picked up at the next Refresh or Save).

RDG report (0.6.7): a rock added in Blender couldn't be made entourage: there was no menu
entry, and dragging it into the Entourage collection only took effect after a Ridge Refresh
or Save (Blender's own Save didn't save the IFC, see save_ifc_with_blend). Meshes, curves,
text and empties placing a collection (asset library objects) are all accepted.
"""

from __future__ import annotations

import bpy
from bpy.props import EnumProperty

from .enum_items import kept
from .session import SESSION

AUTO = "auto"
KIND_PROP = "ridge_object_kind"  # on a Blender object: the kind chosen for it when it was added


@kept
def _kind_items(self, ctx):
    from .ridge_core.objectkinds import object_kinds

    return [(AUTO, "From its name", "Ridge works the kind out from each object's name")] + [
        (key, label, "") for key, label in object_kinds()
    ]


TARGETS = (
    ("group:entourage", "Entourage + Objects", "Rocks, benches, furniture, vehicles, people"),
    ("group:hardscape", "Hardscape + Structures", "Walls, paving, buildings"),
)


def in_ridge(o) -> bool:
    """Whether Ridge shows this object in the open state (Fen 261210: people deleted in Iteration 2 kept the id of
    their element, and Add to Ridge refused them as "already in Ridge"). An id the IFC no longer has, or whose element
    the open state doesn't show, is a leftover."""
    from . import view

    guid = o.get(view.GUID)
    return bool(guid) and SESSION.mapping.get(guid) == o.name


def _forget_ids(o) -> None:
    """A leftover's Ridge ids taken off: it is added as a new element."""
    from . import view

    for k in (view.GUID, view.KIND, view.HASH):
        if k in o:
            del o[k]


def refused(chosen) -> str:
    """Why nothing of what is selected can be added to Ridge, in plain words, each object named."""
    from . import view

    if not chosen:
        return "Nothing is selected: click the object to add (it shows highlighted), then add it"
    said = []
    for o in chosen[:5]:
        if in_ridge(o):
            said.append(f"{o.name} is already in Ridge")
        elif not view.has_geometry(o):
            said.append(f"{o.name} has no geometry Ridge can keep (it is a {o.type.lower().replace('_', ' ')})")
    more = f" (and {len(chosen) - 5} more)" if len(chosen) > 5 else ""
    return "; ".join(said) + more + ". Select a mesh, a curve, text, or an asset placed as a collection"


class RIDGE_OT_add_to_ridge(bpy.types.Operator):
    """Add the selected objects to the Ridge project (stored in the IFC; shown in QGIS as outlines)"""

    bl_idname = "ridge.add_to_ridge"
    bl_label = "Add to Ridge"
    bl_options = {"REGISTER", "UNDO"}
    target: EnumProperty(name="As", items=[(r, n, d) for r, n, d in TARGETS], default="group:entourage")
    kind: EnumProperty(
        name="Kind",
        description="What it is. This sets its IFC class (a sign is an IfcSign, a fence an IfcRailing …); "
        "“Other” is always fine, and it can be changed later in the list's options",
        items=_kind_items,
    )

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None

    def invoke(self, ctx, event):
        """Ask for the kind, with Ridge's guess from the first object's name already chosen:
        Enter accepts it."""
        from .ridge_core.objectkinds import OTHER, guess_kind

        picked = [o for o in ctx.selected_objects if not in_ridge(o)]
        guesses = {guess_kind(o.name) for o in picked}
        self.kind = guesses.pop() if len(guesses) == 1 and guesses != {OTHER} else AUTO
        return ctx.window_manager.invoke_props_dialog(self)

    def draw(self, ctx):
        self.layout.prop(self, "kind")

    def execute(self, ctx):
        from . import view
        from .ops import _fail, _ok
        from .progress_ui import StatusProgress

        col = view.collection(self.target)
        if col is None:
            return _fail(self, "The Ridge tree isn't loaded: open the project first")
        # 0.43 (Fen 261209: "a simple cube that I added" was refused, with a message that fitted nothing he could
        # see): the object worked on when nothing is highlighted as selected (just added, or clicked last) counts
        # too, and what is refused is named with why
        chosen = list(ctx.selected_objects)
        active = getattr(ctx, "active_object", None)
        if not chosen and active is not None:
            chosen = [active]
        picked = [o for o in chosen if not in_ridge(o)]
        usable = [o for o in picked if view.has_geometry(o)]
        skipped = [o.name for o in picked if o not in usable]
        if not usable:
            return _fail(self, refused(chosen))
        for o in usable:
            _forget_ids(o)  # (a leftover of a deleted element: added as new)
            for c in list(o.users_collection):
                c.objects.unlink(o)
            col.objects.link(o)
            if self.kind and self.kind != AUTO:
                o[KIND_PROP] = self.kind  # read when Refresh stores it in the IFC (edits.apply_edits)
        with StatusProgress(ctx, "Adding to Ridge") as progress:
            r = SESSION.refresh(progress=progress)
        added = r["edits"].get("added", 0)
        name = dict((t[0], t[1]) for t in TARGETS)[self.target]
        msg = f"Added {added} to {name} (shown in QGIS as outlines after Save)"
        if skipped:
            msg += f"; skipped (no geometry): {', '.join(skipped[:5])}"
        return _ok(self, msg)


class RIDGE_OT_add_to_ridge_entourage(bpy.types.Operator):
    """Add the selected objects to Entourage + Objects (the + of the list)"""

    bl_idname = "ridge.add_to_ridge_entourage"
    bl_label = "Add the selected objects to Entourage + Objects"

    def execute(self, ctx):
        return bpy.ops.ridge.add_to_ridge("INVOKE_DEFAULT", target="group:entourage")


class RIDGE_OT_add_context_hint(bpy.types.Operator):
    """Context layers come from GIS data, added in QGIS"""

    bl_idname = "ridge.add_context_hint"
    bl_label = "Context layers are added in QGIS"

    def execute(self, ctx):
        from .ops import _ok

        return _ok(self, "Context layers come from GIS data: add them in QGIS (Context › +), then Reload here")


class RIDGE_MT_add_to_ridge(bpy.types.Menu):
    bl_idname = "RIDGE_MT_add_to_ridge"
    bl_label = "Add to Ridge"

    def draw(self, ctx):
        for role, name, _d in TARGETS:
            self.layout.operator("ridge.add_to_ridge", text=name).target = role
        # a model as a plant of its own (Fen 261130: Botaniq's trees, flowers …)
        self.layout.operator("ridge.add_as_plant", text="Plant (its Complex model)", icon="OUTLINER_OB_POINTCLOUD")


def _context_menu(self, ctx):
    if SESSION.project is not None:
        self.layout.separator()
        self.layout.menu("RIDGE_MT_add_to_ridge")


CLASSES = [RIDGE_OT_add_to_ridge, RIDGE_OT_add_to_ridge_entourage, RIDGE_OT_add_context_hint, RIDGE_MT_add_to_ridge]


def register():
    from . import ui

    ui.watch(CLASSES)
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_object_context_menu.append(_context_menu)
    bpy.types.OUTLINER_MT_object.append(_context_menu)


def unregister():
    bpy.types.VIEW3D_MT_object_context_menu.remove(_context_menu)
    bpy.types.OUTLINER_MT_object.remove(_context_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
