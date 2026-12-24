"""Each terrain operation's id drawn in the viewport (RDG request 0.8.6: "that Id should be
labeled on the object in the view"): beside each Area's and Alignment's spline and in the middle
of each TIN's objects. The same ids as the list's ID column and the QGIS map labels."""

from __future__ import annotations

import bpy
import numpy as np

from .view import KIND

# 0.105.50 (Fen 261224: "can you use Open Sans font for all labels? Its more universal. Or even better Arial"):
# every label drawn over the view is in Arial, where this computer has it (a Mac and Windows do; elsewhere the
# font metric-compatible with it, or Blender's own). Read once; -1 from Blender is "could not be loaded".
LABEL_FONT = "Arial"
_FONT_FILES = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",  # macOS
    "/Library/Fonts/Arial.ttf",
    "%WINDIR%/Fonts/arial.ttf",  # Windows
    "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",  # Linux, where it was installed
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",  # (metric-compatible with Arial)
    "/usr/share/fonts/liberation-sans/LiberationSans-Regular.ttf",
)


def label_font_file() -> str:
    """The font file the labels are drawn with ("" for Blender's own font: no Arial on this computer)."""
    import os

    for name in _FONT_FILES:
        path = os.path.expandvars(name)
        if os.path.isfile(path):
            return path
    return ""


def label_font() -> int:
    """Blender's id of the labels' font: Arial once loaded, else 0 (Blender's own). Never in the way of drawing."""
    if label_font.id is None:
        label_font.id, label_font.file = 0, ""
        try:
            import blf

            path = label_font_file()
            if path:
                fid = blf.load(path)
                if fid is not None and fid >= 0:
                    label_font.id, label_font.file = int(fid), path
        except Exception as e:  # noqa: BLE001 (said: Blender's own font)
            from .ridge_core import log as ridge_log

            ridge_log.caught(e, "loading the labels' font")
    return label_font.id


label_font.id, label_font.file = None, ""  # (on the function: nothing of a project's is kept here)

_HANDLE = []
_WARNED = []
LINEAR_RED = (0.86, 0.10, 0.10, 1.0)  # Fen 261123: a Linear and its distance labels in red (stations blue)


def linear_lines() -> list:
    """[(n, 3) world points] of each Alignment's line, as its curve object draws it (headless: tested)."""
    out = []
    for obj in bpy.data.objects:
        # (0.105.31, Fen 261223: "when terrain operations are toggled off, the alignment is still visible": the
        # section's switch hides the object in the viewport, which the eye's own test does not see)
        if obj.get(KIND) != "linears" or obj.type != "CURVE" or obj.hide_get() or obj.hide_viewport:
            continue
        mw = np.array(obj.matrix_world)
        for sp in obj.data.splines:
            pts = sp.bezier_points if sp.type == "BEZIER" else sp.points
            co = np.array([tuple(q.co)[:3] for q in pts], float)
            if len(co) > 1:
                out.append((np.c_[co, np.ones(len(co))] @ mw.T)[:, :3])
    return out


def rail_preview_lines(by_rail=False):
    """[(n, 3) world points] of the shown Rail Preview's lines (headless: tested); by_rail: {rail: [lines]}."""
    out, rails = [], {}
    for obj in bpy.data.objects:
        if obj.get(KIND) != "rail_preview" or obj.type != "CURVE" or obj.hide_get() or obj.hide_viewport:
            continue
        mw = np.array(obj.matrix_world)
        for sp in obj.data.splines:
            co = np.array([tuple(q.co)[:3] for q in sp.points], float)
            if len(co) > 1:
                w = (np.c_[co, np.ones(len(co))] @ mw.T)[:, :3]
                out.append(w)
                rails.setdefault(str(obj.get("ridge_rail", "")), []).append(w)
    return rails if by_rail else out


def _look(kind):
    """(rgba, width px, dash in world units or None) of a line kind (0.43.1, Fen 261210: the rail preview's
    colors, as QGIS draws them: ridge_core.linework)."""
    from .ridge_core import linework

    k = linework.KINDS[kind]
    dash = None
    if k.dash:
        from .session import SESSION

        ft = 1.0 if SESSION.project is None or not SESSION.project.length_unit.is_metric else 0.3048
        dash = tuple(d * 2.0 * ft * float(getattr(SESSION, "scale", 1.0)) for d in k.dash)  # (about a foot a dot)
    return (*k.rgb, 1.0), float(k.blender), dash


def _dashed(lines, dash):
    if not dash:
        return lines
    from .ridge_core.layerstyles import dash_pieces

    return [q for p in lines for q in dash_pieces(np.asarray(p, float), dash) if len(q) >= 2]


def spot_marks():
    """(the spot elevations' circles and crosses as lines, their numbers as (text, xyz)): none of either while
    Labels' own checkbox is off (0.56, Fen 261212: "the "Labels" carrot menu should also have a check box toggle
    Like the rest")."""
    from . import switches
    from .session import SESSION

    if not switches.is_on("labels"):
        return [], []
    return list(getattr(SESSION, "spot_lines", None) or []), list(getattr(SESSION, "spot_texts", None) or [])


NOTE_SECTIONS = {"dimension": "dimensions", "leader": "leaders"}  # each kind's section, for its switch


def note_marks():
    """(lines, filled shapes, texts) of the Dimensions and Leaders (0.105.36), each kind only while its own
    section's checkbox is on."""
    from . import switches
    from .session import SESSION

    lines, fills, texts = [], [], []
    for kind, section in NOTE_SECTIONS.items():
        if not switches.is_on(section):
            continue
        lines += list((getattr(SESSION, "note_lines", None) or {}).get(kind, ()))
        fills += list((getattr(SESSION, "note_fills", None) or {}).get(kind, ()))
        texts += list((getattr(SESSION, "note_texts", None) or {}).get(kind, ()))
    return lines, fills, texts


def _fill_notes(fills) -> None:
    """Arrowheads and dots, filled black (each a fan from its first point)."""
    import gpu
    from gpu_extras.batch import batch_for_shader

    pos = []
    for co in fills:
        pts = [tuple(float(v) for v in q) for q in co[:-1]]
        for k in range(1, len(pts) - 1):
            pos += [pts[0], pts[k], pts[k + 1]]
    if not pos:
        return
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.uniform_float("color", (0.0, 0.0, 0.0, 1.0))
    batch_for_shader(shader, "TRIS", {"pos": pos}).draw(shader)


def note_text_places(region, rv3d, texts) -> list:
    """[(text, x, y, angle, pixels)] for the notes' texts: each as big on the screen as its height on the ground
    is there, turned as its line is seen, placed as CAD does (a dimension's centred above its line, a leader's
    beside its landing). One too small to read, or behind the view, is left out."""
    import math

    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    out = []
    for text, xyz, angle, align, height in texts:
        at = location_3d_to_region_2d(region, rv3d, xyz)
        ca, sa = math.cos(angle), math.sin(angle)
        along = location_3d_to_region_2d(region, rv3d, (xyz[0] + ca * height, xyz[1] + sa * height, xyz[2]))
        up = location_3d_to_region_2d(region, rv3d, (xyz[0] - sa * height, xyz[1] + ca * height, xyz[2]))
        if at is None or along is None or up is None:
            continue
        run = math.hypot(along.x - at.x, along.y - at.y)
        # (its letters face the screen: in a tilted view the ground's "up" is foreshortened and the text would
        # shrink to nothing, so it is as big as the larger of the two ways its height is seen)
        px = max(math.hypot(up.x - at.x, up.y - at.y), run)
        if px < 4.0 or run < 1e-6 or px > 2000.0:
            continue
        turn = math.atan2(along.y - at.y, along.x - at.x)
        if math.cos(turn) < 0:  # (seen from the north: turned to read left to right, its side swapped)
            turn += math.pi
            align = {"left": "right", "right": "left"}.get(align, align)
        size = px / 0.72  # (capital letters are about 0.72 of the font's size)
        blf.size(label_font(), size)
        w, _h = blf.dimensions(label_font(), text)
        ux, uy = math.cos(turn), math.sin(turn)
        vx, vy = -uy, ux
        if align == "centre":
            x, y = at.x - ux * w / 2.0, at.y - uy * w / 2.0
        elif align == "right":
            x, y = at.x - ux * w - vx * px / 2.0, at.y - uy * w - vy * px / 2.0
        else:
            x, y = at.x - vx * px / 2.0, at.y - vy * px / 2.0
        out.append((text, x, y, turn, size))
    return out


def _draw_lines():
    """The Alignments drawn over the view in red, thick enough to see (Fen 261123: "the armatures are a
    bit hard to see in Blender, especially the linear"), and the Rail Preview in red too, thinner
    (Fen 261123: it was black and hard to see). Their curve objects stay as before."""
    import gpu
    from gpu_extras.batch import batch_for_shader

    try:
        from .ridge_core import linework
        from .session import SESSION

        rgba, w, _d = _look("alignment")  # 0.43.1 (Fen 261210): the Alignment's line in black
        groups = [(linear_lines(), w, rgba)]
        g_rgba, g_w, g_dash = _look("alignment_graded")  # 0.44: as graded (corners rounded), dotted black
        from . import switches

        graded = list(getattr(SESSION, "graded_lines", None) or []) if switches.is_on("operations") else []
        groups.append((_dashed(graded, g_dash), g_w, g_rgba))  # (0.105.31: none with Terrain Operations off)
        for rail, lines in rail_preview_lines(by_rail=True).items():  # each rail its own colour, weight, dots
            kind = linework.RAIL_KINDS.get(rail)
            if kind is None:
                groups.append((lines, 1.6, LINEAR_RED))
                continue
            rgba, w, dash = _look(kind)
            groups.append((_dashed(lines, dash), w, rgba))
        groups.append((spot_marks()[0], 1.4, (0.0, 0.0, 0.0, 1.0)))  # (0.45)
        note_lines, note_fills, _texts = note_marks()  # (0.105.36: Dimensions and Leaders)
        groups.append((note_lines + note_fills, 1.4, (0.0, 0.0, 0.0, 1.0)))
        groups.append((list(getattr(SESSION, "seam_lines_world", None) or []), 1.2, (0.23, 0.23, 0.23, 1.0)))  # 0.46
        # 0.70.0: the paving's panel lines, finer and lighter than where two pavings meet (as in QGIS)
        groups.append((list(getattr(SESSION, "panel_lines_world", None) or []), 1.0, (0.43, 0.43, 0.43, 1.0)))
        for colour, lines in getattr(SESSION, "habitat_world", None) or []:  # 0.47: the habitat pattern
            groups.append((list(lines), 1.6, colour))
        # hardscape changed, not yet refreshed (Fen 261125)
        if getattr(getattr(SESSION, "hardscape", None), "hardscape_pending", False):
            groups.append((list(getattr(SESSION, "hardscape_preview_lines", None) or []), 2.0, LINEAR_RED))
    except Exception:  # never let a drawing break the viewport
        return
    if not any(lines for lines, _w, _c in groups):
        return
    try:
        region = bpy.context.region
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        shader.uniform_float("viewportSize", (region.width, region.height))
        gpu.state.depth_test_set("NONE")  # (in front of the terrain, like the curve)
        gpu.state.blend_set("ALPHA")
        for lines, width, colour in groups:
            shader.uniform_float("color", colour)
            shader.uniform_float("lineWidth", width)
            for co in lines:
                seg = np.repeat(co, 2, axis=0)[1:-1]
                batch_for_shader(shader, "LINES", {"pos": seg.astype(np.float32).tolist()}).draw(shader)
        _fill_notes(note_fills)
        gpu.state.blend_set("NONE")
    except Exception as ridge_error:  # said once in the log; the curve itself still shows
        if not _WARNED:
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "drawing the Alignments in red")
            _WARNED.append(True)


def label_points() -> list:
    """[(text, (x, y, z) world)] for every operation's id (computed for each redraw; no state)."""
    out = []
    for obj in bpy.data.objects:
        role = obj.get(KIND)
        if role not in ("areas", "linears", "targets") or obj.type != "CURVE":
            continue
        if obj.hide_viewport or obj.hide_get():  # (0.105.31: no id of a line that is switched off or hidden)
            continue
        tags = list(obj.get("ridge_tags", []))
        mw = np.array(obj.matrix_world)
        for k, sp in enumerate(obj.data.splines):
            if k >= len(tags) or not tags[k]:
                continue
            pts = sp.bezier_points if sp.type == "BEZIER" else sp.points
            co = np.array([tuple(q.co)[:3] for q in pts], float)
            if not len(co):
                continue
            # an Area's id in its middle; a Linear's at the middle of its line
            at = co.mean(axis=0) if role == "areas" else co[len(co) // 2]
            out.append((tags[k], tuple((mw @ np.r_[at, 1.0])[:3])))
    from .ridge_core.grading import tag_of
    from .session import SESSION

    if SESSION.project is None or SESSION.busy:  # (a background Refresh has the IFC)
        return out
    for col in bpy.data.collections:
        guid = col.get("ridge_tin")
        if not guid or not col.all_objects:
            continue
        try:
            tag = tag_of(SESSION.project.model.by_guid(guid))
        except RuntimeError:
            continue
        corners = [np.array(o.matrix_world) @ np.r_[c[:], 1.0] for o in col.all_objects for c in o.bound_box]
        if tag and corners:
            out.append((tag, tuple(np.mean(corners, axis=0)[:3])))
    return out


# The labels' usual sizes in pixels, as they were before 0.18 (Fen 261125: "lets go back to what they
# were by default").
OP_SIZE = 13.0  # an operation's id (A1, L2)
STATION_SIZE = 5.0  # stations, distances, vertices (0.44: 12 to 10; 0.58.0, Fen 261213: "1/2 the current size")
ZOOM_REFERENCE = 100.0  # the view distance (m) at which zooming leaves the labels at their size
ZOOM_RANGE = (0.4, 3.0)  # the most zooming shrinks or grows them


def zoom_factor(view_distance: float, zoom: float) -> float:
    """How much zooming scales the labels (Fen 261125: "smaller when zoomed out, larger when zoomed
    in"): 1 at ZOOM_REFERENCE, growing as the view closes in; zoom 0 keeps them one size."""
    if zoom <= 0 or not view_distance or view_distance <= 0:
        return 1.0
    lo, hi = ZOOM_RANGE
    return min(max((ZOOM_REFERENCE / view_distance) ** zoom, lo), hi)


def label_size(base: float = STATION_SIZE, rv3d=None) -> float:
    """A label's size in pixels: its usual size times Label size (Advanced), times how far the view
    is zoomed (Grow when zoomed in), on the screen's own scale."""
    scene = bpy.context.scene
    size = float(getattr(scene, "ridge_label_size", 1.0) or 1.0)
    zoom = float(getattr(scene, "ridge_label_zoom", 0.0) or 0.0)
    dist = getattr(rv3d, "view_distance", 0.0) if rv3d is not None else 0.0
    return base * size * ui_scale() * zoom_factor(dist, zoom)


def banana_label_base(rv3d=None) -> float:
    """A solar banana's labels' size in pixels before its clearing's Label size: the operations' names' size, never
    smaller for zooming out."""
    return max(label_size(OP_SIZE, rv3d), OP_SIZE * ui_scale())


def ui_scale() -> float:
    """Blender's Resolution Scale (Preferences > Interface), which its own text follows."""
    return max(float(getattr(bpy.context.preferences.system, "ui_scale", 1.0) or 1.0), 0.5)


def _draw():
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    ctx = bpy.context
    region, rv3d = ctx.region, ctx.region_data
    if region is None or rv3d is None:
        return
    try:
        points = label_points()
    except Exception:  # never let a label break the viewport
        return
    font = label_font()
    blf.size(font, label_size(OP_SIZE, rv3d))
    blf.color(font, 0.95, 0.55, 0.15, 1.0)
    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 0.0, 0.0, 0.0, 0.8)
    for text, xyz in points:
        at = location_3d_to_region_2d(region, rv3d, xyz)
        if at is not None:
            blf.position(font, at.x + 6, at.y + 6, 0)
            blf.draw(font, text)
    blf.disable(font, blf.SHADOW)
    try:  # spot elevations' numbers, black beside their circle (0.45)
        spots = spot_marks()[1]
    except Exception:
        spots = []
    if spots:
        blf.size(font, label_size(STATION_SIZE, rv3d))
        blf.color(font, 0.0, 0.0, 0.0, 1.0)
        for text, xyz in spots:
            at = location_3d_to_region_2d(region, rv3d, xyz)
            if at is not None:
                blf.position(font, at.x + 4, at.y - 4, 0)
                blf.draw(font, text)
    try:  # Dimensions' and Leaders' text (0.105.36): on the ground's scale, turned with its line
        notes = note_text_places(region, rv3d, note_marks()[2])
    except Exception:
        notes = []
    if notes:
        blf.color(font, 0.0, 0.0, 0.0, 1.0)
        blf.enable(font, blf.ROTATION)
        for text, x, y, turn, size in notes:
            blf.size(font, size)
            blf.rotation(font, turn)
            blf.position(font, x, y, 0)
            blf.draw(font, text)
        blf.rotation(font, 0.0)
        blf.disable(font, blf.ROTATION)
    if getattr(ctx.scene, "ridge_structure_labels", False):  # (0.71.0, Fen 261215: "label structures")
        from .session import SESSION

        blf.size(font, label_size(OP_SIZE, rv3d))
        blf.color(font, 0.12, 0.10, 0.08, 1.0)
        for text, xyz in list(getattr(SESSION, "building_label_texts", None) or []):
            at = location_3d_to_region_2d(region, rv3d, xyz)
            if at is not None:
                w = blf.dimensions(font, text)[0]
                blf.position(font, at.x - w / 2, at.y + 6, 0)
                blf.draw(font, text)
    _draw_contour_labels(region, rv3d)
    _draw_plant_labels(region, rv3d)
    _draw_station_labels(region, rv3d)
    _draw_banana_labels(region, rv3d)


CONTOUR_BROWN = (0.47, 0.33, 0.16, 1.0)  # QGIS's contour labels' colour
LABEL_EVERY_FT = 150.0  # one label a contour about this often
_CONTOUR_CACHE = {}


def contour_label_points() -> list:
    """[(text, xyz)] of the contours shown (Terrain's Contour labels, 0.18.8, Fen 261201): the major
    (every 5') and, when asked, the minor ones, one label about every 150 ft along each."""
    from .session import SESSION

    c = SESSION.contours
    if SESSION.project is None or not (c.contour_labels_major or c.contour_labels_minor):
        return []
    sc = SESSION.scale
    every = LABEL_EVERY_FT * 0.3048 / SESSION.project.length_unit.metres * sc
    out = []
    for o in bpy.data.objects:
        if o.get(KIND) != "contours" or o.type != "MESH" or not o.visible_get():
            continue
        me = o.data
        key = (me.name, len(me.vertices), round(every, 4))
        got = _CONTOUR_CACHE.get(o.name)
        if got is None or got[0] != key:
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            ev = np.empty(len(me.edges) * 2, np.int32)
            me.edges.foreach_get("vertices", ev)
            mid = co[ev.reshape(-1, 2)].mean(axis=1) if len(ev) else np.zeros((0, 3))
            mw = np.array(o.matrix_world)
            mid = (np.c_[mid, np.ones(len(mid))] @ mw.T)[:, :3] if len(mid) else mid
            level = np.round(mid[:, 2] / sc, 1) if len(mid) else np.zeros(0)
            cell = np.floor(mid[:, :2] / every).astype(np.int64) if len(mid) else np.zeros((0, 2), np.int64)
            _u, first = np.unique(np.column_stack([np.round(level * 10).astype(np.int64), cell]), axis=0,
                                  return_index=True)  # fmt: skip
            got = (key, mid[first], level[first])
            _CONTOUR_CACHE[o.name] = got
        for xyz, lev in zip(got[1], got[2], strict=True):
            if SESSION.contours.contour_label_wanted(round(float(lev))):
                out.append((f"{round(float(lev)):d}", tuple(float(v) for v in xyz)))
    seen, uniq = set(), []
    for text, xyz in out:  # (two classes' objects share their 5' lines: one label each)
        k = (text, round(xyz[0] / every), round(xyz[1] / every))
        if k not in seen:
            seen.add(k)
            uniq.append((text, xyz))
    return uniq


def _draw_contour_labels(region, rv3d):
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    try:
        points = contour_label_points()
    except Exception:  # never let a label break the viewport
        return
    font = label_font()
    blf.size(font, label_size(STATION_SIZE, rv3d) * 0.9)
    blf.color(font, *CONTOUR_BROWN)
    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 1.0, 1.0, 1.0, 0.8)
    for text, xyz in points[:4000]:
        at = location_3d_to_region_2d(region, rv3d, xyz)
        if at is not None and 0 <= at.x <= region.width and 0 <= at.y <= region.height:
            w, h = blf.dimensions(font, text)
            blf.position(font, at.x - w / 2, at.y - h / 2, 0)
            blf.draw(font, text)
    blf.disable(font, blf.SHADOW)


PLANT_GREEN = (0.18, 0.31, 0.23, 1.0)  # QGIS's plant labels' colour


def plant_label_points() -> list:
    """[(text, xyz)] of the plants shown: each one's name just above it (Plant Labels, Fen 261125)."""
    from .session import SESSION

    if not SESSION.plants.plant_labels_on or SESSION.project is None:
        return []
    from . import ui

    # worked out when something changed, not at every frame (Fen 261203: 2,160 plants)
    return ui.memo(("plant_label_points", id(SESSION.project)), _plant_label_points)


def _plant_label_points() -> list:
    from .session import SESSION

    out = []
    for o in SESSION.plant_objects():
        if o.hide_get() or not o.visible_get():
            continue
        top = max((c[2] for c in o.bound_box), default=0.0) * o.scale[2]
        loc = o.matrix_world.translation
        out.append((str(o.get("ridge_species") or o.name), (loc.x, loc.y, loc.z + top)))
    return out


def _draw_banana_labels(region, rv3d):
    """A solar banana's months and hours (0.105.15, Fen 261222: "label the times and months"; "lets do it
    properly": text over the view, not objects)."""
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    try:
        from . import solar_view

        points = solar_view.labels_to_draw()
    except Exception:  # never let a label break the viewport
        return
    if not points:
        return
    font = label_font()
    # (0.105.23, Fen 261222: "label size doesnt seem to make the labels visible": they were the stations' small size,
    # shrunk again when zoomed out as a banana always is seen: a few pixels. The operations' size, never shrunk)
    base = banana_label_base(rv3d)
    blf.color(font, 1.0, 0.72, 0.1, 1.0)
    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 0.0, 0.0, 0.0, 0.8)
    for text, xyz, size in points:  # (0.105.20: each clearing's Label size)
        at = location_3d_to_region_2d(region, rv3d, xyz)
        if at is not None:
            blf.size(font, base * size)
            blf.position(font, at.x + 5, at.y + 5, 0)
            blf.draw(font, text)
    blf.disable(font, blf.SHADOW)


def _draw_plant_labels(region, rv3d):
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    try:
        points = plant_label_points()
    except Exception:  # never let a label break the viewport
        return
    font = label_font()
    blf.size(font, label_size(STATION_SIZE, rv3d))
    blf.color(font, *PLANT_GREEN)
    for text, xyz in points:
        at = location_3d_to_region_2d(region, rv3d, xyz)
        if at is not None:
            w, _h = blf.dimensions(font, text)
            blf.position(font, at.x - w / 2, at.y + 4, 0)
            blf.draw(font, text)


def _draw_station_labels(region, rv3d):
    """The stations' labels as QGIS draws them (Fen 261122): a tick's station (in red, the Alignment's
    color: Fen 261123), along the
    tick just past its end; a station's lines (id, station, name, summary) in blue, just above it."""
    import math

    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    from .session import SESSION

    font, size = 0, label_size(STATION_SIZE, rv3d)
    blf.size(font, size)
    blf.color(font, 0.0, 0.0, 0.0, 1.0)  # the section's scale bar's numbers (0.34)
    for q in getattr(SESSION, "section_bar_labels", None) or []:
        at = location_3d_to_region_2d(region, rv3d, q["xyz"])
        if at is not None:
            w, _h = blf.dimensions(font, q["text"])
            blf.position(font, at.x - w / 2, at.y + 4, 0)
            blf.draw(font, q["text"])
    from . import station_hover

    shown = getattr(SESSION, "station_labels", None) or []
    if not SESSION.station_labels_on:  # the Station Labels toggle (Fen 261122)
        # 0.43 (Fen 261209: "turn the station labels off but if I hover over a station i get the label for just
        # that station"): only the one under the mouse
        shown = [q for q in shown if station_hover.is_hovered(q)]
    if SESSION.station_labels_on:  # (0.58.0) the picked Area's or station-less Alignment's vertices
        shown = [*shown, *picked_vertex_labels()]
    blocks = []  # stations and vertices: placed together, apart (0.44)
    for q in shown:
        at = location_3d_to_region_2d(region, rv3d, q["xyz"])
        if at is None:
            continue
        if q["kind"] == "tick":
            ahead = location_3d_to_region_2d(region, rv3d, q["ahead"])
            if ahead is None:
                continue
            a = math.atan2(ahead.y - at.y, ahead.x - at.x)
            w, h = blf.dimensions(font, q["text"])
            if a > math.radians(100) or a <= math.radians(-80):  # never upside down (upright reads upward)
                a += math.pi if a <= 0 else -math.pi
                start = q["anchor"] == "end"  # turned round: the other end at the point
            else:
                start = q["anchor"] == "start"
            shift = 0.0 if start else -w  # the end of the text at the point
            x = at.x + shift * math.cos(a) + (h / 2) * math.sin(a)
            y = at.y + shift * math.sin(a) - (h / 2) * math.cos(a)
            blf.color(font, *LINEAR_RED)  # a Linear's distance labels in red, like it (Fen 261123)
            blf.enable(font, blf.ROTATION)
            blf.rotation(font, a)
            blf.position(font, x, y, 0)
            blf.draw(font, q["text"])
            blf.disable(font, blf.ROTATION)
        elif q["kind"] in ("vertex_detail", "vertex", "station"):
            pt = location_3d_to_region_2d(region, rv3d, q["point"]) if q.get("point") else None
            blocks.append((q, pt if pt is not None else at))  # (placed round its own point: 0.44)
    _draw_blocks(font, size, blocks)


_VERTEX_MEMO: dict = {}  # (guid, state, the panel's generation) -> the labels (one entry: the picked operation's)


def picked_vertex_labels() -> list:
    """0.58.0 (Fen 261213: "If station labels is on an an area, or alignment, is selected that doesnt have stations,
    there should be vertex labels with the Vertex number and elevation"): the picked operation's vertices as the
    station labels' blocks, worked out once until something changes."""
    from . import lists, ui
    from .session import SESSION

    if SESSION.project is None:
        return []
    try:
        guid = lists.current("operations")
    except Exception:  # (no list yet)
        return []
    if not guid:
        return []
    key = (guid, SESSION.sid, ui.GENERATION[0])
    if key not in _VERTEX_MEMO:
        sc, oh = SESSION.scale, SESSION.project.origin[2]
        out = []
        for q in SESSION.alignments.vertex_labels(guid) or ():
            if q["z"] is None:
                continue
            xyz = (q["xy"][0] * sc, q["xy"][1] * sc, (q["z"] + oh) * sc)
            out.append({"kind": "vertex", "text": q["text"], "anchor": "start", "xyz": xyz, "point": xyz})
        _VERTEX_MEMO.clear()
        _VERTEX_MEMO[key] = out
    return _VERTEX_MEMO[key]


STATION_BLUE = (0.12, 0.31, 0.60, 1.0)
VERTEX_GREY = (0.25, 0.25, 0.25, 1.0)
FIRST_LINE = 1.2  # the top line (the station's or vertex's id) this much bigger, and bold (0.44, Fen 261210)


def _block_lines(q) -> list:
    """A label's lines, top first: a vertex's "V3  50.34 ft" is its id, then its station."""
    if q["kind"] == "vertex":
        head, _sp, rest = q["text"].partition("  ")
        return [head] + ([rest] if rest else [])
    return q["text"].split("\n")


def _draw_blocks(font, size, blocks) -> None:
    """The stations' and vertices' labels (0.44, Fen 261210: "sometimes the station labels get jumbled. Can they be
    setup so they dont overlap, and so they have a leader from the top line of text ... to the station itself? If
    the top line of text ... could be a tad bigger and bold"): stations first, then vertices, each placed where it
    meets no other (ridge_core.labelplace), its top line bigger and bold, a leader from its point to that line."""
    import blf

    from .ridge_core import labelplace

    if not blocks:
        return
    order = sorted(range(len(blocks)), key=lambda i: blocks[i][0]["kind"] != "station")
    big = size * FIRST_LINE
    shapes = []
    for i in order:
        lines = _block_lines(blocks[i][0])
        blf.size(font, big)
        w0, _h = blf.dimensions(font, lines[0])
        blf.size(font, size)
        w = max([w0 + 1.0] + [blf.dimensions(font, ln)[0] for ln in lines[1:]])
        shapes.append((lines, w, big + 2.0 + (len(lines) - 1) * (size + 2.0)))
    spots = labelplace.place([((blocks[i][1].x, blocks[i][1].y), (w, h)) for i, (_l, w, h) in zip(order, shapes)],
                             step=max(size * 0.5, 4.0))  # fmt: skip
    leaders = []
    for i, (lines, _w, _h), spot in zip(order, shapes, spots):
        q, at = blocks[i]
        colour = STATION_BLUE if q["kind"] == "station" else (VERTEX_PURPLE if q["kind"] == "vertex_detail"
                                                               else VERTEX_GREY)  # fmt: skip
        top = spot.y + spot.h
        blf.color(font, *colour)
        blf.size(font, big)
        for dx in (0.0, 0.7):  # bold: the line drawn twice, a hair apart
            blf.position(font, spot.x + dx, top - big, 0)
            blf.draw(font, lines[0])
        blf.size(font, size)
        for k, line in enumerate(lines[1:], 1):
            blf.position(font, spot.x, top - big - 2.0 - k * (size + 2.0) + 2.0, 0)
            blf.draw(font, line)
        leaders.append((labelplace.leader((at.x, at.y), spot, big + 2.0), colour))
    _draw_leaders(leaders)


def _draw_leaders(leaders) -> None:
    """Thin lines in the view's pixels, each from a point to its label."""
    try:
        import gpu
        from gpu_extras.batch import batch_for_shader

        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")
        gpu.state.line_width_set(1.0)
        for (a, b), colour in leaders:
            shader.uniform_float("color", (*colour[:3], 0.8))
            batch_for_shader(shader, "LINES", {"pos": [a, b]}).draw(shader)
        gpu.state.blend_set("NONE")
    except Exception as ridge_error:  # said once; the labels themselves are drawn
        if not _WARNED:
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "drawing the labels' leaders")
            _WARNED.append(True)


VERTEX_PURPLE = (0.48, 0.18, 0.66, 1.0)  # Vertex Labels (0.33.4), as QGIS's #7b2fa8


def register():
    if not bpy.app.background and not _HANDLE:
        _HANDLE.append(bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL"))
        _HANDLE.append(bpy.types.SpaceView3D.draw_handler_add(_draw_lines, (), "WINDOW", "POST_VIEW"))


def unregister():
    while _HANDLE:
        bpy.types.SpaceView3D.draw_handler_remove(_HANDLE.pop(), "WINDOW")
