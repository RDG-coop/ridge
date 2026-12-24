"""Drawing with dimensions in Blender (0.17, Fen 261124): a Pad (a rectangle, or an outline point by
point), a Linear, or a plain curve, drawn on the ground in the 3D View with each side's length and
the angle shown by the cursor, as CAD's dynamic input does: Tab moves between them, type a value to
hold it, click (or Enter) to place the point.

- Left click: place a point (a rectangle: its first corner, then the opposite one).
- Tab / Shift+Tab: the next / previous dimension; type digits to set it; Backspace.
- Enter or Space: finish (a line or outline: with the points placed); right click finishes too.
- Ctrl+Z: take off the last point. Esc: cancel.

A Pad or Linear goes into Ridge's Areas or Linears object (Refresh grades it, as with any drawn
there); a plain curve is a new object, for "Add hardscape" or "Add Planting Area" from the selected
curve. The logic (what Tab and typing do) is ridge_core.dimensions."""

from __future__ import annotations

import blf
import bpy
import gpu
import numpy as np
from bpy.props import EnumProperty
from gpu_extras.batch import batch_for_shader

from .ridge_core import dimensions as dims
from .ridge_core import log as ridge_log
from .session import SESSION

INTO = (
    ("AREA", "Pad", "A Pad (Area) in Ridge's Areas object: Refresh grades it"),
    ("LINEAR", "Alignment", "An Alignment in Ridge's Alignments object: Refresh grades it"),
    (
        "WALL",
        "Retaining wall",
        "A retaining wall between the operations it divides: Refresh grades the ground beside it",
    ),
    ("CURVE", "Curve", "A plain curve, for Add hardscape or Add Planting Area from the selected curve"),
    ("PLANTING", "Planting Area", "A Planting Area, straight into its list (Fen 261125)"),
    ("HARDSCAPE", "Area hardscape", "An area hardscape (a patio), straight into its list"),
    ("HARDSCAPE_LINE", "Linear hardscape", "A linear hardscape (a path), straight into its list (0.96.0)"),
    ("ANALYSIS", "Analysis area", "The area of a new cut and fill analysis by elevation, straight into its list"),
    ("CLEARING", "Clearing", "A clearing's outline, straight into its list (0.100.0)"),
    ("CLOUD_HIDE", "Hidden area of a point cloud", "An area of the picked point cloud not drawn (0.105.49)"),
    ("CROP", "Crop project", "The rectangle Crop project crops to, then its new file (0.100.0)"),
    ("AREA_BREAK", "Break line inside an Area", "A break line inside the Area its Draw a break line started from"),
)
CROP: list = []  # (0.100.0) the rectangle Crop project drew (local), until its file is chosen
INSIDE = {
    "area": "",
    "above": 0.0,
    "where": "inside",
}  # (0.61.0) the Area a break line drawn inside goes in, and its height above it
SHAPES = (("RECT", "Rectangle", "Two corners, with its width, depth and turn"),
          ("LINE", "Point by point", "Each side's length and angle"),
          ("RECT3", "Rectangle from three points",
           "One side by two clicks, then how far it reaches: at any angle"),
          ("CENTRED", "Rectangle from its centre", "The centre, then a corner: its width and depth"))  # fmt: skip
CLOSED_INTO = ("AREA", "PLANTING", "HARDSCAPE", "ANALYSIS", "CLEARING", "CROP", "CLOUD_HIDE")
SHAPE_OF = {"RECT": dims.RECT, "LINE": dims.LINE, "RECT3": dims.RECT3, "CENTRED": dims.CENTRED}


def _is_ground(obj) -> bool:
    """Whether a ray's hit is the terrain (its own meshes, the cut's copies of them, the ground's solid)."""
    kind = str(obj.get("ridge_kind") or "") if obj is not None else ""
    if kind.startswith("terrain") or kind in ("ground_solid", "ground_ring"):
        return True
    return kind == "section_cut_copy" and str(obj.get("ridge_section_kind") or "").startswith("terrain")


def _ground(ctx, region, rv3d, mouse):
    """The point on the ground under the mouse (Blender units): where a ray from the view meets Ridge's terrain,
    passing through plants, walls and anything else on it (0.56.4, Fen 261213: "with the location hitting exactly
    where the cursor hits the terrain"); with no terrain under the mouse the first thing it meets; else the level
    of the project's origin."""
    from bpy_extras import view3d_utils

    o = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    d = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    try:
        dg = ctx.evaluated_depsgraph_get()
        start, first = o, None
        for _ in range(16):  # (through at most this many things standing on the ground)
            hit, loc, _n, _i, obj, _m = ctx.scene.ray_cast(dg, start, d)
            if not hit:
                break
            if first is None:
                first = np.array(loc[:], float)
            if _is_ground(getattr(obj, "original", obj)):
                return np.array(loc[:], float)
            start = loc + d * 1e-4
        if first is not None:
            return first
    except Exception as e:  # never silently: the level plane instead
        ridge_log.caught(e, "the drawing tool's ray")
    z0 = SESSION.project.origin[2] * SESSION.scale if SESSION.project is not None else 0.0
    if abs(d.z) < 1e-9:
        return np.array([o.x, o.y, z0])
    t = (z0 - o.z) / d.z
    return np.array([o.x + t * d.x, o.y + t * d.y, z0])


class RIDGE_OT_draw_dims(bpy.types.Operator):
    """Draw a Pad, an Alignment or a curve with its dimensions shown by the cursor: Tab between the sides and the angle, type to set them, click to place"""  # noqa: E501

    bl_idname = "ridge.draw_dims"
    bl_label = "Draw with dimensions"
    bl_options = {"REGISTER", "UNDO"}

    into: EnumProperty(name="Draw", items=INTO, default="AREA")
    shape: EnumProperty(name="Shape", items=SHAPES, default="RECT")

    @classmethod
    def poll(cls, ctx):
        return SESSION.project is not None and ctx.area is not None and ctx.area.type == "VIEW_3D"

    # ---- the drawing

    def _local(self, p):
        return (p[0] / SESSION.scale, p[1] / SESSION.scale)

    def _world(self, xy):
        sc = SESSION.scale
        x, y = xy
        z = self.z_of(xy)
        return (x * sc, y * sc, z)

    def z_of(self, xy):
        from .ridge_core.sampling import GradeSampler

        if self._grade is None:
            self._grade = GradeSampler(SESSION.project, SESSION.sid)
        z = float(np.asarray(self._grade.sample(np.atleast_2d(xy)))[0])
        oh, sc = SESSION.project.origin[2], SESSION.scale
        return ((z if np.isfinite(z) else 0.0) + oh) * sc + 0.02 * sc

    def _draw_3d(self, ctx):
        if bpy.context.region_data is None:
            return
        try:
            pts = [self._world(p) for p in self.dim.preview()]
            if len(pts) < 2:
                return
            if self.dim.shape in (dims.RECT, dims.RECT3, dims.CENTRED) or self.into in CLOSED_INTO:
                if len(pts) > 2:
                    pts = pts + pts[:1]  # (a polygon closes back to its start)
            shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
            batch = batch_for_shader(shader, "LINE_STRIP", {"pos": pts})
            gpu.state.blend_set("ALPHA")
            gpu.state.depth_test_set("NONE")
            shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
            shader.uniform_float("lineWidth", 2.0)
            shader.uniform_float("color", (1.0, 0.75, 0.1, 1.0))
            batch.draw(shader)
            gpu.state.blend_set("NONE")
        except Exception as e:  # never silently (and never stop the tool for a drawing problem)
            ridge_log.caught(e, "the drawing tool's lines")

    def _draw_2d(self, ctx):
        from bpy_extras.view3d_utils import location_3d_to_region_2d

        try:
            region, rv3d = bpy.context.region, bpy.context.region_data  # (the region being drawn)
            if rv3d is None:
                return
            font = 0
            size = 11 * bpy.context.preferences.system.ui_scale  # (compact, as the HUD)
            blf.size(font, size)
            for text, xy, active in self.dim.labels(self.unit):
                q = location_3d_to_region_2d(region, rv3d, self._world(xy))
                if q is None:
                    continue
                w, h = blf.dimensions(font, text)
                x, y = q.x + 6, q.y + 6
                shader = gpu.shader.from_builtin("UNIFORM_COLOR")
                quad = [(x - 3, y - 3), (x + w + 3, y - 3), (x + w + 3, y + h + 3), (x - 3, y + h + 3)]
                batch = batch_for_shader(shader, "TRI_FAN", {"pos": quad})
                gpu.state.blend_set("ALPHA")
                shader.uniform_float("color", (0.1, 0.1, 0.1, 0.8) if not active else (0.25, 0.18, 0.0, 0.9))
                batch.draw(shader)
                blf.position(font, x, y, 0)
                blf.color(font, *((1.0, 0.8, 0.2, 1.0) if active else (0.95, 0.95, 0.95, 1.0)))
                blf.draw(font, text)
            hint = "Tab: next dimension · type to set · click: place · Enter: finish · Esc: cancel"
            blf.size(font, size * 0.9)
            blf.position(font, 20, 30, 0)
            blf.color(font, 0.9, 0.9, 0.9, 0.9)
            blf.draw(font, hint)
            gpu.state.blend_set("NONE")
        except Exception as e:  # never silently
            ridge_log.caught(e, "the drawing tool's dimensions")

    # ---- the tool

    def invoke(self, ctx, event):
        from .ridge_core import panel

        self.dim = dims.DimInput(SHAPE_OF[self.shape])
        if self.into in ("LINEAR", "WALL"):
            self.dim.shape = dims.LINE
        self._grade = None
        self.unit = panel.unit_text(SESSION.project)
        # the 3D View's own region (the tool may start from the sidebar's menu)
        self._region = next((r for r in ctx.area.regions if r.type == "WINDOW"), ctx.region)
        self._rv3d = ctx.area.spaces.active.region_3d
        args = (ctx,)
        self._h3 = bpy.types.SpaceView3D.draw_handler_add(self._draw_3d, args, "WINDOW", "POST_VIEW")
        self._h2 = bpy.types.SpaceView3D.draw_handler_add(self._draw_2d, args, "WINDOW", "POST_PIXEL")
        ctx.window_manager.modal_handler_add(self)
        ctx.area.header_text_set("Ridge: draw with dimensions (Tab between them, type to set, Esc to cancel)")
        return {"RUNNING_MODAL"}

    def _end(self, ctx):
        for h in (getattr(self, "_h3", None), getattr(self, "_h2", None)):
            if h is not None:
                bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
        self._h3 = self._h2 = None
        if ctx.area:
            ctx.area.header_text_set(None)
            ctx.area.tag_redraw()

    def modal(self, ctx, event):
        if ctx.area is None:
            self._end(ctx)
            return {"CANCELLED"}
        ctx.area.tag_redraw()
        t, v = event.type, event.value
        if t in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}  # (the view still moves)
        if t == "MOUSEMOVE":
            r = self._region
            p = _ground(ctx, r, self._rv3d, (event.mouse_x - r.x, event.mouse_y - r.y))
            self.dim.cursor = self._local(p)
            return {"RUNNING_MODAL"}
        if v != "PRESS":
            return {"RUNNING_MODAL"}
        if t == "ESC":
            self._end(ctx)
            return {"CANCELLED"}
        if t == "TAB":
            self.dim.tab(back=event.shift)
        elif t == "BACK_SPACE":
            self.dim.backspace()
        elif t == "Z" and (event.ctrl or event.oskey):
            self.dim.undo()
        elif t == "LEFTMOUSE":
            r = self._region
            from . import lists

            if not lists.click_in_view(ctx, r, event):  # (0.105.39: nor a panel lying over the view)
                return {"PASS_THROUGH"}  # (a click in the sidebar or header: Blender's; the drawing goes on)
            if self.dim.click():
                return self._finish(ctx)
        elif t in {"RET", "NUMPAD_ENTER", "SPACE", "RIGHTMOUSE"}:
            if t in {"RET", "NUMPAD_ENTER"} and (self.dim.typed or self.dim.held) and self.dim.points:
                if self.dim.click():  # (Enter with a value typed: place that point)
                    return self._finish(ctx)
                return {"RUNNING_MODAL"}
            return self._finish(ctx)
        elif event.unicode and event.unicode in "0123456789.-":
            self.dim.type(event.unicode)
        return {"RUNNING_MODAL"}

    def _finish(self, ctx):
        self._end(ctx)
        pts = self.dim.finished_points()
        closed = self.into in CLOSED_INTO or self.dim.shape in (dims.RECT, dims.RECT3, dims.CENTRED)
        need = 3 if closed else 2
        if len(pts) < need:
            self.report({"WARNING"}, f"Nothing drawn: it needs {need} points at least")
            return {"CANCELLED"}
        try:
            msg = commit(ctx, self.into, pts, closed)
        except Exception as e:  # said, not silent
            ridge_log.caught(e, "the drawing tool")
            self.report({"ERROR"}, f"It couldn't be added: {e}")
            return {"CANCELLED"}
        self.report({"INFO"}, msg)
        return {"FINISHED"}


def commit(ctx, into, pts, closed) -> str:
    """Put what was drawn (local x, y) where it goes; returns what was done, in plain words."""

    sc = SESSION.scale
    if into == "PLANTING":  # straight into the Planting Areas list (Fen 261125: it didn't show up)
        import shapely

        from . import lists

        guid = SESSION.planting.add_planting_area(shapely.make_valid(shapely.Polygon(pts)), "Planting area")
        SESSION.build_view()
        lists.select("planting_areas", guid)
        return "Planting Area drawn: its level, density and mix are in its options"
    if into == "CROP":  # 0.100.0 (Fen 261220): the rectangle kept, then where the cropped project goes
        CROP[:] = [tuple(map(float, q[:2])) for q in pts]
        bpy.ops.ridge.crop_save("INVOKE_DEFAULT")
        return "Now choose the new file for the cropped project"
    if into == "CLOUD_HIDE":  # 0.105.49 (Fen 261224: "polygon(s) that hide areas of the point cloud")
        import shapely

        from . import lists

        return lists.cloud_hide(lists.current("point_clouds"), shapely.Polygon(pts))
    if into == "CLEARING":  # 0.100.0 (Site E, Fen 261220: "I dont see any shape to control clearing in Blender")
        import shapely

        from . import lists

        area = shapely.make_valid(shapely.Polygon(pts))
        if area.is_empty or area.area <= 0:
            raise ValueError("the outline had no size")
        guid = SESSION.clearings.add_clearing(area, "Clearing")
        lists._clearing_redraw()
        lists.sync_list("clearing")
        lists.select("clearing", guid)
        return ("Clearing drawn: its outline is in Terrain + Grading › Clearings (Tab to reshape it); its plant "
                "types and phase are in its options")  # fmt: skip
    if into == "ANALYSIS":  # 0.25 (Fen 261204): cut and fill by elevation's + › Draw on map
        import shapely

        from . import lists

        area = shapely.make_valid(shapely.Polygon(pts))
        if area.is_empty or area.area <= 0:
            raise ValueError("the box had no size")
        name = "Floodplain storage"
        guid = SESSION.analyses.add_analysis(name, area, None)
        lists.sync()
        if guid:
            lists.select("analyses", guid)
        return f"Analysis “{name}” added: Run analysis"
    if into == "HARDSCAPE":
        from . import lists

        guid = SESSION.hardscape.add_hardscape("Area", "Patio", "", [(float(x), float(y)) for x, y in pts])
        SESSION.build_view()
        lists.select("hardscape", guid)
        return "Area hardscape drawn: its layers are in its options"
    if into == "HARDSCAPE_LINE":  # 0.96.0 (Fen 261219: "the curve is placed in blender, but it never connects to
        # the hardscape list"): a path, straight into the list as an area hardscape is
        from . import lists

        guid = SESSION.hardscape.add_hardscape("Linear", "Path", "", [(float(x), float(y)) for x, y in pts])
        SESSION.build_view()
        lists.select("hardscape", guid)
        return "Linear hardscape drawn: its width and layers are in its options"
    if into == "AREA_BREAK":  # 0.61.0 (Fen 261214): straight into the Area, this high above it
        SESSION.add_area_inside(INSIDE["area"], "break", [(float(x), float(y)) for x, y in pts], INSIDE["above"],
                                INSIDE.get("where", "inside"))  # fmt: skip
        SESSION.build_view()
        return f"Break line drawn inside the Area, {INSIDE['above']:g} above it: Refresh to grade it"
    holder = _Z()
    zs = [RIDGE_OT_draw_dims.z_of(holder, p) for p in pts]
    if into in ("AREA", "LINEAR", "WALL"):
        from . import display, view

        # (0.105.34: an Area or Alignment is an object of its own)
        role = "areas" if into == "AREA" else "linears"
        obj = display.new_line_object(role, [(x * sc, y * sc, z) for (x, y), z in zip(pts, zs)], into == "AREA")
        view.link_only_to(obj, view.collection("group:terrain"))
        for q in obj.data.splines[0].points:
            q.select = True
        what = {"AREA": "Pad", "LINEAR": "Alignment", "WALL": "Retaining wall"}[into]
    else:
        cu = bpy.data.curves.new("Ridge drawn", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for q, (x, y), z in zip(sp.points, pts, zs):
            q.co = (x * sc, y * sc, z, 1.0)
        sp.use_cyclic_u = closed
        obj = bpy.data.objects.new("Ridge drawn", cu)
        ctx.scene.collection.objects.link(obj)
        what = "Curve"
    try:
        for o in ctx.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        ctx.view_layer.objects.active = obj
    except Exception as e:  # never silently
        ridge_log.caught(e, "selecting what was drawn")
    sides = np.hypot(*np.diff(np.array(pts + (pts[:1] if closed else []), float), axis=0).T)
    sizes = " × ".join(f"{s:.2f}" for s in sides[:2]) if into == "AREA" or closed else f"{sides.sum():.2f} long"
    if into == "CURVE":
        return f"Curve drawn ({sizes} ft): Add hardscape or a Planting Area from it"
    # straight into the IFC and the Operations list (Fen 261130: "nothing shows in the Operations list
    # until after a refresh"); the terrain waits for Refresh, as every change does
    from . import lists

    before = {it.id for it in SESSION.operation_items()}
    if into == "WALL":
        SESSION.alignments.pending_walls += 1  # (the line just drawn is a wall: HostSession.made_linear)
    SESSION.apply_edits()
    SESSION.build_view()
    lists.sync()
    new = [it.id for it in SESSION.operation_items() if it.id not in before]
    if new:
        lists.select("operations", new[-1])
    return f"{what} drawn ({sizes} ft): in Operations; Refresh to grade it"


class _Z:
    """(z_of without an operator: its own sampler, this once)"""

    def __init__(self):
        self._grade = None


class RIDGE_MT_draw_dims(bpy.types.Menu):
    bl_idname = "RIDGE_MT_draw_dims"
    bl_label = "Draw with dimensions"

    def draw(self, ctx):
        lay = self.layout
        lay.operator_context = "INVOKE_DEFAULT"
        for into, shape, text in (("AREA", "RECT", "Pad: rectangle"), ("AREA", "LINE", "Pad: point by point"),
                                  ("LINEAR", "LINE", "Alignment"), ("PLANTING", "RECT", "Planting Area: rectangle"),
                                  ("PLANTING", "LINE", "Planting Area: polygon"),
                                  ("HARDSCAPE", "RECT", "Area hardscape: rectangle"),
                                  ("HARDSCAPE", "LINE", "Area hardscape: polygon"),
                                  ("HARDSCAPE_LINE", "LINE", "Linear hardscape: a path"),
                                  ("CURVE", "RECT", "Curve: rectangle"),
                                  ("CURVE", "LINE", "Curve: point by point")):  # fmt: skip
            op = lay.operator("ridge.draw_dims", text=text)
            op.into, op.shape = into, shape


CLASSES = (RIDGE_OT_draw_dims, RIDGE_MT_draw_dims)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
