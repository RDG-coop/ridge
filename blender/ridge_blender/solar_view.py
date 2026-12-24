"""The solar banana of a solar clearing in Blender (0.105.15, Fen 261222: "a toggle called 'show solar banana' that
would show the 'cutting object' that the sun creates down to the area on the ground ... label the times and months,
so it's easy to see in Blender what dates are being calculated and where"; "the rays ... from each corner").

What it is, is worked out in the core (`solarclearing.banana`): an arc a month, a line an hour of solar time, and rays
from the clearing's corners to the ends and the noon of its first and last month. Here it is one mesh a clearing,
each triangle in its month's color (0.105.20), its lines an object of their own, and its labels kept on it (the
month at the morning end of its arc, the hour along the highest arc), drawn as text over the view as the
operations' names are (`label_points`, `labels._draw`): no objects of their own. Display only: never selected,
never read as an edit; made again only when it changed."""

from __future__ import annotations

import json

import bpy
import numpy as np

from . import view
from .ridge_core import log as ridge_log

KIND, GUID = "ridge_kind", "ridge_guid"
BANANA = "solar_banana"
BANANA_LINES = "solar_banana_lines"  # (0.105.19)
SECOND_LINES = "solar_secondary_lines"  # (0.105.40: the Secondary sun's lines, of the lines' kind "solar_secondary")
LABEL = "solar_banana_label"  # (the empties a first draft made: taken away when met)
TEXT = "ridge_labels"
COLOUR = (1.0, 0.72, 0.1, 1.0)


SIZE = "ridge_label_size"  # (0.105.20: its labels' size, times the others')


# how strongly a part of the banana is drawn by the share of the sun's energy that comes from there (0.105.45): four
# steps, the faintest for the least
ENERGY_ALPHA = {1: 0.05, 2: 0.13, 3: 0.24, 4: 0.38}


def _energy_level(e) -> int:
    return int(min(max(np.ceil(float(e) * 4.0 - 1e-9), 1), 4))


def _banana_material(hexed: str = "#FFD126", level: int = 0):
    """See-through: the banana's own (0.105.18), in a month's color (0.105.20, Fen 261222: "gradiate from Yellow for
    the summer solstice to blue for the winter solstice ... maybe just month by month"); one a color, shared."""
    name = f"Ridge solar banana {hexed.upper()}" + (f" energy {level}" if level else "")
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    alpha = ENERGY_ALPHA.get(level, 0.22)
    rgb = tuple(int(hexed.lstrip("#")[k : k + 2], 16) / 255.0 for k in (0, 2, 4))
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, alpha)  # (Solid view shows this one)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Alpha"].default_value = alpha
        bsdf.inputs["Roughness"].default_value = 1.0
    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    mat.use_backface_culling = False
    return mat


def build(session) -> int:
    """Every solar clearing's banana that is asked for, drawn; the others' taken away. Returns how many are drawn."""
    from . import linestyle, soil_view
    from .ridge_core import clearing, solarclearing
    from .ridge_core.sampling import GradeSampler

    meshes = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == BANANA}
    drawn = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == BANANA_LINES}
    stale = [o for o in bpy.data.objects if o.get(KIND) == LABEL]
    project = session.project
    parent = view.collection("group:terrain") if project is not None else None
    found = []
    if parent is not None:
        found = [el for el in clearing.all_clearings(project) if clearing.kind_of(el) == clearing.KIND_SOLAR
                 and clearing.banana_shown(el) and session.clearings.shown(el)]  # fmt: skip
    col = view.sub_collection("clearings", "Clearings", parent) if found else None
    n = 0
    for el in found:
        try:
            grade = GradeSampler(project, session.sid)
            b = solarclearing.banana(project, el, ground=lambda xy, g=grade: g.sample(xy))
        except Exception as e:  # never silently: no banana for this one, said
            ridge_log.caught(e, f"working out the solar banana of “{el.Name}”")
            continue
        oz, sc = project.origin[2], session.scale

        def place(p, oz=oz, sc=sc):
            return ((np.asarray(p, float) + (0.0, 0.0, oz)) * sc).tolist()

        # 0.105.19: its shape alone here (Fen 261222: "the yellow volume should include all the edges of the clearing
        # area"); its lines are an object of their own, of the lines' kind "solar_banana" (Interface › Lines)
        surf = b["surface"]
        verts = [place(p) for p in surf["points"]]
        faces = [tuple(t) for t in surf["tris"]]
        name = f"Solar banana {el.Name or ''}".strip()
        key = soil_view._key(verts, faces, surf["months"])
        obj = soil_view._mesh_object(session, name, BANANA, verts, [], faces, col, key, COLOUR, el.GlobalId,
                                     meshes.pop(el.GlobalId, None))  # fmt: skip
        _colour_by_month(obj, surf["months"], b["colours"], surf.get("energy"))
        obj.hide_select, obj.hide_render = True, True
        polylines = [a["points"] for a in b["arcs"]] + [h["points"] for h in b["hours"]] + b["rays"]
        tag = {KIND: BANANA_LINES, GUID: el.GlobalId}
        lo = linestyle.lines(session, f"{name} lines", "solar_banana", col, polylines=polylines, ground=False,
                             old=drawn.pop(el.GlobalId, None), tag=tag)  # fmt: skip
        if lo is not None:
            lo.show_in_front = lo.hide_render = True
        said = json.dumps([[lab["text"], [round(float(v), 4) for v in place(lab["at"])]] for lab in b["labels"]])
        if obj.get(TEXT) != said:  # (the months and hours, drawn as text over the view: labels._draw)
            obj[TEXT] = said
        if obj.get(SIZE) != float(b["label_size"]):
            obj[SIZE] = float(b["label_size"])
        n += 1
    for o in drawn.values():
        linestyle.remove(o)
    for o in [*meshes.values(), *stale]:
        soil_view._remove(o)
    _build_secondary(session, parent)
    return n


def _build_secondary(session, parent) -> int:
    """Each solar clearing's Secondary sun, as lines alone (0.105.40, Fen 261223: "they dont impact the clearing or
    the solar banana, but they draw a separate second preview line ... I could see the January through december, but
    then also ... another line transposed for say May Thru Sept"): the same lines as the banana's (a month's arcs,
    the hours, the few that go up), for the Secondary's months and hours, in a color of their own. Returns how many
    are drawn; the others' are taken away."""
    from . import linestyle
    from .ridge_core import clearing, solarclearing
    from .ridge_core.sampling import GradeSampler

    drawn = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == SECOND_LINES}
    project = session.project
    found = []
    if parent is not None:
        found = [el for el in clearing.all_clearings(project) if clearing.kind_of(el) == clearing.KIND_SOLAR
                 and clearing.secondary_banana_shown(el) and session.clearings.shown(el)]  # fmt: skip
    col = view.sub_collection("clearings", "Clearings", parent) if found else None
    n = 0
    for el in found:
        try:
            grade = GradeSampler(project, session.sid)
            b = solarclearing.banana(project, el, ground=lambda xy, g=grade: g.sample(xy), secondary=True)
        except Exception as e:  # never silently: no line for this one, said
            ridge_log.caught(e, f"working out the Secondary sun of “{el.Name}”")
            continue
        polylines = [a["points"] for a in b["arcs"]] + [h["points"] for h in b["hours"]] + b["rays"]
        lo = linestyle.lines(session, f"Solar secondary {el.Name or ''} lines".replace("  ", " "), "solar_secondary",
                             col, polylines=polylines, ground=False, old=drawn.pop(el.GlobalId, None),
                             tag={KIND: SECOND_LINES, GUID: el.GlobalId})  # fmt: skip
        if lo is not None:
            lo.show_in_front = lo.hide_render = True
            n += 1
    for o in drawn.values():
        linestyle.remove(o)
    return n


def _colour_by_month(obj, months, colours, energy=None) -> None:
    """Each triangle its month's material (0.105.20): one slot a month there is, each a shared material of its color;
    nothing written when it is so already. energy (0.105.45, a clearing measured by solar access): each triangle's
    share of the most energy the sun gives from anywhere, 0 to 1: drawn stronger the more it is."""
    me = obj.data
    if energy is not None and len(energy) == len(months):
        months = [(m, _energy_level(e)) for m, e in zip(months, energy, strict=True)]
    else:
        months = [(m, 0) for m in months]
    order = sorted(set(months))
    mats = [_banana_material(colours[m] if m in colours else colours[str(m)], lv) for m, lv in order]
    if [m.name for m in me.materials] != [m.name for m in mats]:
        me.materials.clear()
        for m in mats:
            me.materials.append(m)
    want = np.array([order.index(m) for m in months], np.int32)
    have = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", have)
    if len(have) == len(want) and not np.array_equal(have, want):
        me.polygons.foreach_set("material_index", want)
        me.update()


CROWNS = "solar_crowns"


def build_crowns(session) -> int:
    """The trees as the sun sees them, for each solar clearing that asks (0.105.17, Fen 261222: "a toggle to preview
    the way the trees are simplified for the calc so I can confirm it looks right"): three rings a crown, red the
    ones cut, green the ones kept, each a line of its own kind (ridge_core.linework). Returns how many are drawn."""
    from . import linestyle
    from .ridge_core import clearing, solarclearing

    have = {(o.get(GUID), o.get("ridge_cut")): o for o in bpy.data.objects if o.get(KIND) == CROWNS}
    project = session.project
    parent = view.collection("group:terrain") if project is not None else None
    found = []
    if parent is not None:
        found = [el for el in clearing.all_clearings(project) if clearing.kind_of(el) == clearing.KIND_SOLAR
                 and clearing.crowns_shown(el) and session.clearings.shown(el)]  # fmt: skip
    col = view.sub_collection("clearings", "Clearings", parent) if found else None
    n = 0
    for el in found:
        rows = clearing.crowns(el)
        for cut, kind, word in ((True, "clearing_crown_cut", "cut"), (False, "clearing_crown_kept", "kept")):
            lines = [ring for _k, c, x, y, zc, hz, r in rows if c is cut
                     for ring in solarclearing.crown_lines(x, y, zc, hz, r)]  # fmt: skip
            old = have.pop((el.GlobalId, word), None)
            if not lines:
                if old is not None:
                    linestyle.remove(old)
                continue
            obj = linestyle.lines(session, f"Crowns {word} {el.Name or ''}".strip(), kind, col, polylines=lines,
                                  old=old, ground=False, dash=(), clip=False,
                                  tag={KIND: CROWNS, GUID: el.GlobalId, "ridge_cut": word})  # fmt: skip
            if obj is not None:
                obj.hide_select = True
                n += 1
    for o in have.values():
        linestyle.remove(o)
    return n


PROTECTED = "protected_trees"


def build_protected(session) -> int:
    """A ring on the ground round each protected tree of the state shown (0.105.44, Fen 261222: protected trees
    "easy to spot in both apps"): one object of lines, of the lines' kind "protected_tree" (Interface › Lines), in
    Planting; taken away when there is none. Returns how many trees are ringed."""
    import math

    from . import linestyle
    from .ridge_core import clearing

    old = next((o for o in bpy.data.objects if o.get(KIND) == PROTECTED), None)
    project = session.project
    rows = clearing.protected_plants(project, session.sid) if project is not None else []
    parent = view.collection("group:planting") if rows else None
    if not rows or parent is None:
        if old is not None:
            linestyle.remove(old)
        return 0
    a = np.linspace(0.0, 2.0 * math.pi, 37)
    rings = [np.column_stack([x + r * np.cos(a), y + r * np.sin(a)]) for _el, x, y, r in rows]
    obj = linestyle.lines(session, "Protected trees", "protected_tree", parent, polylines=rings, old=old,
                          ground=session.grade().sample, dash=(), tag={KIND: PROTECTED})  # fmt: skip
    if obj is not None:
        obj.hide_select = True
        obj.show_in_front = True
    return len(rows)


SUN_MAP = "solar_sun_map"
SUN_ATTR = "ridge_sun"


def _sun_material():
    name = "Ridge hours of sun"
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_type = "GEOMETRY"
    attr.attribute_name = SUN_ATTR
    if bsdf is not None:
        nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(attr.outputs["Alpha"], bsdf.inputs["Alpha"])
        bsdf.inputs["Roughness"].default_value = 0.9
    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


_EXACT: dict = {}  # clearing GlobalId -> (what it was made for, hours): the exact map, kept until that changes


def exact_hours(session, el, points) -> np.ndarray:
    """The hours of direct sun a day at each point ((n, 3) local), by following every ray of the sun through the
    view as Blender draws it now (0.105.17, Fen 261222: "can you build both in this next build and I can compare?";
    Sun Shade's way, VI-Suite's shadow map, with no copy of the scene and no VI-Suite): `Scene.ray_cast` against
    every mesh shown, each tree's and building's own, the ground too; nothing let through; what is hidden is not
    there. Ridge's own flat drawings over the clearing (this map, the crowns, the banana, its outline) are put out
    of the way while the rays are followed. Kept until the project, the months or the season's month change."""
    import datetime

    from mathutils import Vector

    from .ridge_core import clearing, pset_cache, solarclearing

    which, _after = clearing.sun_map_of(el)
    day = int(getattr(session.timeline, "season_day", 172))
    month = (datetime.date(2001, 1, 1) + datetime.timedelta(days=day - 1)).month
    key = (pset_cache.writes(session.project.model), which, month if which == "month" else 0, len(points),
           float(np.asarray(points, float).sum()))  # fmt: skip
    got = _EXACT.get(el.GlobalId)
    if got is not None and got[0] == key:
        return got[1]
    dirs, each, n_months = solarclearing.sun_rays(session.project, el, which, month)
    sc, oz = session.scale, session.project.origin[2]
    scene = bpy.context.scene
    own = (SUN_MAP, CROWNS, BANANA, BANANA_LINES, "clearing_outline", "clearing_limit", "clearing_line")
    mine = [o for o in bpy.data.objects if o.get(KIND) in own and not o.hide_viewport]
    for o in mine:
        o.hide_viewport = True
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        deps.update()
        hours = np.zeros(len(points))
        lift = 0.5 * 0.3048 / session.project.length_unit.metres  # (half a foot more: clear of the ground's own face)
        for k, p in enumerate(np.asarray(points, float)):
            origin = Vector((p[0] * sc, p[1] * sc, (p[2] + lift + oz) * sc))
            lit = 0.0
            for d, h in zip(dirs, each, strict=True):
                if not scene.ray_cast(deps, origin, Vector((float(d[0]), float(d[1]), float(d[2]))))[0]:
                    lit += float(h)
            hours[k] = lit / n_months
    finally:
        for o in mine:
            o.hide_viewport = False
    _EXACT.clear()
    _EXACT[el.GlobalId] = (key, hours)
    return hours


def _on_ground(session, el, xy, fallback) -> np.ndarray:
    """The height of each corner of a map's squares (0.105.23, Fen 261222, a picture: "it looks a bit strange": each
    square was level at its middle's height, so on a slope half of every square was under the ground, in stripes):
    the ground's own height there (a clearing off the ground: its plane's), a little above it; squares that meet
    share their corners' heights, so the map is one carpet."""
    from .ridge_core import clearing
    from .ridge_core.sampling import GradeSampler

    ft = 0.3048 / session.project.length_unit.metres
    plane = clearing.plane_of(el)
    if plane is not None:
        z = xy[:, 0] * plane[0] + xy[:, 1] * plane[1] + plane[2]
    else:
        z = np.asarray(GradeSampler(session.project, session.sid).sample(xy), float)
    return np.where(np.isfinite(z), z + 0.5 * ft, fallback)


def build_sun_maps(session) -> int:
    """Each solar clearing's hours-of-sun map that is asked for (0.105.17, Fen 261222: "Hours-of-sun heat map on the
    ground ... quick and almost realtime"): a square a point, in the color of its hours (solarclearing.sun_colours),
    a little above the ground; made again only when it changed, taken away when not wanted. Returns how many."""
    import hashlib

    from .ridge_core import clearing, solarclearing

    have = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == SUN_MAP}
    project = session.project
    maps = session.clearings.sun_maps() if project is not None else []
    parent = view.collection("group:terrain") if maps else None
    col = view.sub_collection("clearings", "Clearings", parent) if parent is not None else None
    n = 0
    for el, m in maps if col is not None else []:
        p, half = np.asarray(m["points"], float), float(m["step"]) / 2.0
        hours = m["hours"]
        if clearing.sun_map_exact(el):  # (0.105.17: Exact: the rays followed through the view itself)
            try:
                hours = exact_hours(session, el, p)
            except Exception as e:  # never silently: the quick map, said
                ridge_log.caught(e, f"the exact hours-of-sun map of “{el.Name}” (the quick one is shown)")
        rgba = solarclearing.sun_colours(hours)
        key = hashlib.sha1(np.ascontiguousarray(p, np.float32).tobytes() + np.round(rgba, 3).tobytes()
                           + repr(half).encode()).hexdigest()[:12]  # fmt: skip
        name = f"Hours of sun {el.Name or ''}".strip()
        obj = have.pop(el.GlobalId, None)
        if obj is None or obj.get("ridge_view_key") != key:
            corners = np.array([[-half, -half], [half, -half], [half, half], [-half, half]])
            verts = np.concatenate([np.column_stack([p[:, 0] + dx, p[:, 1] + dy, p[:, 2]]) for dx, dy in corners])
            verts[:, 2] = _on_ground(session, el, verts[:, :2], np.tile(p[:, 2], 4))
            k = np.arange(len(p))
            faces = np.stack([k, k + len(p), k + 2 * len(p), k + 3 * len(p)], axis=1)
            verts = (verts + (0.0, 0.0, project.origin[2])) * session.scale
            me = bpy.data.meshes.new(name)
            me.from_pydata(verts.tolist(), [], faces.tolist())
            att = me.color_attributes.new(SUN_ATTR, "FLOAT_COLOR", "CORNER")
            att.data.foreach_set("color", np.repeat(rgba, 4, axis=0).astype(np.float32).ravel())
            me.materials.append(_sun_material())
            if obj is None:
                obj = bpy.data.objects.new(name, me)
                obj[KIND], obj[GUID] = SUN_MAP, el.GlobalId
            else:
                was, obj.data = obj.data, me
                if was.users == 0:
                    bpy.data.meshes.remove(was)
            obj["ridge_view_key"] = key
        if obj.name != name and bpy.data.objects.get(name) is None:
            obj.name = name
        obj.hide_select, obj.hide_render = True, True
        if col.objects.get(obj.name) is None:
            view.link_only_to(obj, col)
        n += 1
    for o in have.values():
        me = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    return n


def label_points() -> list:
    """[(text, (x, y, z) in the view)] of every banana shown: its months and hours (headless: tested)."""
    return [(t, at) for t, at, _size in labels_to_draw()]


def labels_to_draw() -> list:
    """[(text, (x, y, z) in the view, size: times the other labels')] of every banana shown (0.105.20, Fen 261222:
    "Can you have an input that makes the labels bigger?": each clearing's Label size)."""
    out = []
    from .session import SESSION

    if SESSION.project is None or not SESSION.clearings.labels_shown():  # (0.105.48: Clearing's Labels, off)
        return out
    for o in bpy.data.objects:
        if o.get(KIND) != BANANA or o.hide_get() or o.hide_viewport:
            continue
        try:
            size = float(o.get(SIZE) or 1.0)
            out += [(str(t), tuple(at), size) for t, at in json.loads(o.get(TEXT) or "[]")]
        except (ValueError, TypeError):
            continue
    return out
