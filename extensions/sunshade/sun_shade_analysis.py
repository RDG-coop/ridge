# Ridge extension (0.7.0): RDG's Sun Shade Analysis add-on (0.7.1), unchanged here; extensions/sunshade/blender.py
# puts its panels under Ridge > Terrain Analysis and passes its results to QGIS.
# SPDX-License-Identifier: GPL-2.0-or-later
#
# Sun Shade Analysis
# A front end for VI-Suite's shadow map that prepares a separate, clean copy of the
# scene geometry, builds a gridded sensor on the visible ground, runs the analysis,
# and reports average daily sun hours with custom break points.

bl_info = {
    "name": "Sun Shade Analysis",
    "author": "Built with Claude for use with VI-Suite",
    "version": (0, 7, 1),
    "blender": (5, 0, 0),
    "location": "3D Viewport > Sidebar (N) > Sun Shade",
    "description": "Prepares geometry, runs a VI-Suite shadow map and reports daily sun hours",
    "category": "3D View",
}

import bpy
import bmesh
import datetime
import math
import os
import struct
import sys
import time
from collections import defaultdict

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import interpolate_bezier
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy_extras.io_utils import ExportHelper

COLL_NAME = "Sun Shade Analysis"
CASTER_MAT = "SSA Caster"
SENSOR_MAT = "SSA Sensor"
OUTLINE_MAT = "SSA Outline"
SENSOR_NAME = "SSA_Sensor"
RESULT_NAME = "SSA_Result"
OUTLINE_NAME = "SSA_Outlines"
NODE_TREE = "SSA VI-Suite Nodes"
MAX_CLASSES = 8
CONVERTIBLE = {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT'}

# Rough cost of one sun ray test inside VI-Suite, used only for the run-time estimate.
SECONDS_PER_RAY = 1.5e-6

MONTHS = [("1", "Jan", ""), ("2", "Feb", ""), ("3", "Mar", ""), ("4", "Apr", ""), ("5", "May", ""),
          ("6", "Jun", ""), ("7", "Jul", ""), ("8", "Aug", ""), ("9", "Sep", ""), ("10", "Oct", ""),
          ("11", "Nov", ""), ("12", "Dec", "")]


# ----------------------------------------------------------------------------
# Colour helpers
# ----------------------------------------------------------------------------

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    c = min(max(c, 0.0), 1.0)
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


def hex_lin(h):
    h = h.lstrip('#')
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))


# Defaults: <4 h dark blue, 4-6 h light blue, 6-8 h yellow, 8+ h orange-red, then extras.
DEFAULT_COLOURS = [hex_lin(h) for h in ("#2b3a8c", "#4aa8d8", "#f5d63d", "#e0542a",
                                         "#a51d2d", "#6b1d6e", "#2d7d46", "#808080")]
# Ramp used by "Reset Colours" for any number of classes.
RAMP = [hex_lin(h) for h in ("#2b3a8c", "#4aa8d8", "#9fd89a", "#f5d63d", "#f39c2c", "#e0542a", "#a51d2d")]


def ramp_colour(t):
    t = min(max(t, 0.0), 1.0) * (len(RAMP) - 1)
    i = min(int(t), len(RAMP) - 2)
    f = t - i
    return tuple(RAMP[i][k] * (1 - f) + RAMP[i + 1][k] * f for k in range(3))


# ----------------------------------------------------------------------------
# VI-Suite detection
# ----------------------------------------------------------------------------

_vi_cache = {"t": 0.0, "info": None}


def vi_suite_info(force=False):
    if not force and _vi_cache["info"] and time.time() - _vi_cache["t"] < 5:
        return _vi_cache["info"]

    import addon_utils
    info = {"found": False}

    for mod in addon_utils.modules(refresh=False):
        bi = getattr(mod, "bl_info", {}) or {}

        if bi.get("name") == "VI-Suite":
            name = mod.__name__
            enabled = addon_utils.check(name)[1]
            ver = ".".join(str(v) for v in bi.get("version", ()))
            build = name.split("_")[-1] if "beta" in name else ""
            ops = sys.modules.get(name + ".vi_operators")
            info = {"found": True, "name": name, "enabled": enabled, "version": ver, "build": build,
                    "patched": bool(ops and hasattr(ops, "_is_sensor"))}
            break

    _vi_cache.update(t=time.time(), info=info)
    return info


def vi_module(sub):
    info = vi_suite_info()
    if not info.get("found") or not info.get("enabled"):
        return None
    return sys.modules.get("{}.{}".format(info["name"], sub))


# ----------------------------------------------------------------------------
# Scene geolocation (Sun Position / BlenderGIS custom properties)
# ----------------------------------------------------------------------------

def scene_latlon(scene):
    if "latitude" in scene and "longitude" in scene:
        try:
            return float(scene["latitude"]), float(scene["longitude"]), "scene properties"
        except (TypeError, ValueError):
            pass

    sp = getattr(scene, "sun_pos_properties", None)
    if sp is not None and (sp.latitude or sp.longitude):
        return sp.latitude, sp.longitude, "Sun Position"

    return None


def scene_crs(scene):
    """Returns (crs_string or None, x offset, y offset) or None if no BlenderGIS offsets."""
    if "crs x" in scene and "crs y" in scene:
        try:
            return (str(scene["crs"]) if "crs" in scene else None, float(scene["crs x"]), float(scene["crs y"]))
        except (TypeError, ValueError):
            return None
    return None


# ----------------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------------

def _jd_to_datetime(jd):
    jd += 0.5
    z = int(jd)
    f = jd - z
    a = z if z < 2299161 else z + 1 + int((z - 1867216.25) / 36524.25) - int(int((z - 1867216.25) / 36524.25) / 4)
    b = a + 1524
    c = int((b - 122.1) / 365.25)
    d = int(365.25 * c)
    e = int((b - d) / 30.6001)
    day = b - d - int(30.6001 * e) + f
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    return datetime.datetime(year, month, int(day)) + datetime.timedelta(days=day - int(day))


def solar_event(year, which, lon):
    """Date of an equinox or solstice (Meeus mean formulas, 2000-3000), in local standard time."""
    y = (year - 2000) / 1000
    coeffs = {
        "SPRING_EQ": (2451623.80984, 365242.37404, 0.05169, -0.00411, -0.00057),
        "SUMMER_SOL": (2451716.56767, 365241.62603, 0.00325, 0.00888, -0.00030),
        "FALL_EQ": (2451810.21715, 365242.01767, -0.11575, 0.00337, 0.00078),
        "WINTER_SOL": (2451900.05952, 365242.74049, -0.06223, -0.00823, 0.00032)}[which]
    jde = sum(c * y ** i for i, c in enumerate(coeffs))
    utc = _jd_to_datetime(jde)
    return (utc + datetime.timedelta(hours=round(lon / 15))).date()


def safe_date(year, month, day):
    while day > 28:
        try:
            return datetime.date(year, month, day)
        except ValueError:
            day -= 1
    return datetime.date(year, month, day)


def doy_in(year, d):
    """Day of year of month/day d in the given (VI-Suite) calendar year."""
    return safe_date(year, d.month, d.day).timetuple().tm_yday


PERIOD_LABELS = {"RANGE": "Date range", "SUMMER_SOL": "Summer Solstice", "WINTER_SOL": "Winter Solstice",
                 "FALL_EQ": "Fall Equinox", "SPRING_EQ": "Spring Equinox"}


def period_dates(s, scene):
    """Returns (start date, end date) as real calendar dates for the current year."""
    year = datetime.date.today().year

    if s.period == "RANGE":
        return (safe_date(year, int(s.start_month), s.start_day), safe_date(year, int(s.end_month), s.end_day))

    d = solar_event(year, s.period, current_latlon(s, scene)[1])
    return d, d


def current_latlon(s, scene):
    if s.use_scene_location:
        sl = scene_latlon(scene)
        if sl:
            return sl[0], sl[1]
    return s.latitude, s.longitude


def hour_range(s):
    return (s.start_hour, s.end_hour) if s.use_hours else (0, 23)


def vi_altitude(doy, lst, lat, lon):
    """Solar altitude (radians), the same formula as VI-Suite's solarPosition() (ASHRAE 2005)."""
    lsm = round(lon / 15, 0) * 15
    b = 2 * math.pi * (doy - 81) / 364
    et = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    ast = lst + et / 60 - (lsm - lon) / 15 if lon > lsm else lst + et / 60 + (lsm - lon) / 15
    delta = math.radians(23.45 * math.sin(2 * math.pi * (284 + doy) / 365))
    h = math.radians(15 * (ast - 12))
    ll = math.radians(lat)
    return math.asin(math.cos(ll) * math.cos(delta) * math.cos(h) + math.sin(ll) * math.sin(delta))


def day_segments(s, scene):
    """(start doy, end doy) pairs in VI-Suite's calendar year. Ranges that wrap over New Year are
    split in two, because VI-Suite's shadow map cannot run across the year boundary."""
    year = scene.vi_params.year
    sd, ed = period_dates(s, scene)
    a, b = doy_in(year, sd), doy_in(year, ed)
    last = 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365
    return [(a, b)] if b >= a else [(a, min(last, 365)), (1, b)]


def segment_samples(year, sdoy, edoy, sh, eh, interval, lat, lon):
    """Replicates VI-Suite's shadow-map time sampling for one segment. Returns (sun-up samples, days)."""
    sdate = datetime.datetime(year, 1, 1) + datetime.timedelta(sdoy - 1)
    edate = datetime.datetime(year, 1, 1) + datetime.timedelta(edoy - 1)
    start = datetime.datetime(2018, sdate.month, sdate.day, sh)
    end = datetime.datetime(2018, edate.month, edate.day, eh)
    step = datetime.timedelta(hours=1 / interval)
    times = [start + step * t for t in range(int((end - start) / step) + interval) if sh <= (start + step * t).hour <= eh]
    up = sum(1 for t in times if vi_altitude(t.timetuple().tm_yday, t.hour + t.minute / 60, lat, lon) > 0)
    return up, len({(t.month, t.day) for t in times}) or 1, len(times)


def sun_samples(s, scene):
    """Returns (sun-up samples, days, average sun-up hours per day) for the chosen period."""
    sh, eh = hour_range(s)
    lat, lon = current_latlon(s, scene)
    up = days = total = 0

    for a, b in day_segments(s, scene):
        u, d, n = segment_samples(scene.vi_params.year, a, b, sh, eh, s.steps_per_hour, lat, lon)
        up, days, total = up + u, days + d, total + n

    return up, days, up / s.steps_per_hour / max(days, 1), total


# ----------------------------------------------------------------------------
# Collection and object helpers
# ----------------------------------------------------------------------------

def ssa_collection(scene, create=True):
    coll = bpy.data.collections.get(COLL_NAME)

    if coll is None and create:
        coll = bpy.data.collections.new(COLL_NAME)

    if coll is not None and create and coll.name not in scene.collection.children:
        scene.collection.children.link(coll)

    return coll


def results_collection(scene, create=True):
    parent = ssa_collection(scene, create=create)
    if parent is None:
        return None

    coll = next((c for c in parent.children if c.get("ssa_results")), None)

    if coll is None and create:
        coll = bpy.data.collections.new("Results")
        coll["ssa_results"] = True
        parent.children.link(coll)

    return coll


def ssa_objects(scene):
    coll = ssa_collection(scene, create=False)
    return list(coll.all_objects) if coll else []


def result_objects(scene):
    obs = [o for o in ssa_objects(scene) if o.get("ssa_role") == "result"]
    return sorted(obs, key=lambda o: o.get("ssa_run", {}).get("created", ""))


def active_result(context):
    """The result clicked in the Outliner, otherwise the newest result."""
    ob = context.active_object
    if ob is not None and ob.get("ssa_role") == "result":
        return ob
    obs = result_objects(context.scene)
    return obs[-1] if obs else None


def caster_objects(scene):
    return [o for o in ssa_objects(scene) if o.get("ssa_role") == "caster"]


def role_object(scene, role):
    for o in ssa_objects(scene):
        if o.get("ssa_role") == role:
            return o
    return None


def remove_object(ob):
    data = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)

    if data is not None and data.users == 0:
        if isinstance(data, bpy.types.Mesh):
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.GreasePencil):
            bpy.data.grease_pencils.remove(data)


def link_to_ssa(scene, ob, results=False):
    coll = results_collection(scene) if results else ssa_collection(scene)
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    coll.objects.link(ob)


def set_hidden(context, ob, state):
    try:
        ob.hide_set(state, view_layer=context.view_layer)
    except RuntimeError:
        pass


def get_material(name, colour, role=None):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = (*colour, 1.0)

    if mat.node_tree:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
            bsdf.inputs["Roughness"].default_value = 1.0

    if role is not None and hasattr(mat, "vi_params"):
        mat.vi_params.mattype = role

    return mat


def clean_name(name):
    return "SSA_" + name.replace("/", "_").replace("\\", "_")


# ----------------------------------------------------------------------------
# Mesh building with numpy
# ----------------------------------------------------------------------------

def mesh_arrays(ob_eval):
    me = ob_eval.to_mesh()
    try:
        nv, nf, nl, ne = len(me.vertices), len(me.polygons), len(me.loops), len(me.edges)
        co = np.empty(nv * 3, dtype=np.float64)
        ls = np.empty(nf, dtype=np.int64)
        lt = np.empty(nf, dtype=np.int64)
        vi = np.empty(nl, dtype=np.int64)
        me.vertices.foreach_get("co", co)
        me.polygons.foreach_get("loop_start", ls)
        me.polygons.foreach_get("loop_total", lt)
        me.loops.foreach_get("vertex_index", vi)
    finally:
        ob_eval.to_mesh_clear()
    return co.reshape(-1, 3), ls, lt, vi, ne


def pointcloud_positions(ob_eval):
    pc = ob_eval.data
    n = len(pc.points)
    if not n or "position" not in pc.attributes:
        return np.zeros((0, 3))
    co = np.empty(n * 3, dtype=np.float32)
    pc.attributes["position"].data.foreach_get("vector", co)
    return co.reshape(-1, 3).astype(np.float64)


# Corner offsets of each cube face, ordered so the face normal points outward
_VOX_FACES = [((1, 0, 0), [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]),
              ((-1, 0, 0), [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)]),
              ((0, 1, 0), [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)]),
              ((0, -1, 0), [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]),
              ((0, 0, 1), [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
              ((0, 0, -1), [(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)])]


def _set_menu(sock, value):
    try:
        sock.default_value = value
    except TypeError:
        pass


def points_volume_mesh(context, points, radius):
    """Points to Volume (density 20, voxel size 1.25 x radius, radius) followed by Volume to Mesh
    (same voxel size, threshold 0.01, adaptivity 1), evaluated with Geometry Nodes.
    Returns (co, loop_total, vertex_index, face count) or None."""
    voxel = 1.25 * radius
    me = bpy.data.meshes.new("SSA_tmp_points")
    me.vertices.add(len(points))
    me.vertices.foreach_set("co", points.astype(np.float32).ravel())
    ob = bpy.data.objects.new("SSA_tmp_points", me)
    context.scene.collection.objects.link(ob)
    ng = bpy.data.node_groups.new("SSA_tmp_points_to_mesh", "GeometryNodeTree")

    try:
        ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
        gi, go = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
        m2p = ng.nodes.new("GeometryNodeMeshToPoints")
        p2v = ng.nodes.new("GeometryNodePointsToVolume")
        v2m = ng.nodes.new("GeometryNodeVolumeToMesh")
        p2v.inputs["Density"].default_value = 20.0
        _set_menu(p2v.inputs["Resolution Mode"], "Size")
        p2v.inputs["Voxel Size"].default_value = voxel
        p2v.inputs["Radius"].default_value = radius
        _set_menu(v2m.inputs["Resolution Mode"], "Size")
        v2m.inputs["Voxel Size"].default_value = voxel
        v2m.inputs["Threshold"].default_value = 0.01
        v2m.inputs["Adaptivity"].default_value = 1.0
        ng.links.new(gi.outputs[0], m2p.inputs["Mesh"])
        ng.links.new(m2p.outputs[0], p2v.inputs["Points"])
        ng.links.new(p2v.outputs[0], v2m.inputs["Volume"])
        ng.links.new(v2m.outputs[0], go.inputs[0])
        ob.modifiers.new("SSA", 'NODES').node_group = ng
        dg = context.evaluated_depsgraph_get()
        dg.update()
        co, ls, lt, vi, ne = mesh_arrays(ob.evaluated_get(dg))
        return (co, lt, vi, len(lt)) if len(lt) else None
    except Exception as e:
        print("Sun Shade Analysis: points to volume failed:", e)
        return None
    finally:
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.meshes.remove(me)
        bpy.data.node_groups.remove(ng)


def voxelize_points(points, radius):
    """Turns world-space points into a closed voxel mesh: one cube (edge = 2 x radius) per occupied
    cell, keeping only the outside faces. Returns (co, loop_total, vertex_index, voxel count)."""
    size = 2.0 * radius
    if len(points) == 0 or size <= 0:
        return None

    ijk = np.unique(np.floor(points / size).astype(np.int64), axis=0)
    base = ijk.min(axis=0) - 1
    ijk = ijk - base
    dims = ijk.max(axis=0) + 2

    def key(a, d):
        return (a[:, 0] * d[1] + a[:, 1]) * d[2] + a[:, 2]

    keys = np.sort(key(ijk, dims))
    cdims = dims + 1
    quads = []

    for nrm, corners in _VOX_FACES:
        nk = key(ijk + np.array(nrm), dims)
        pos = np.searchsorted(keys, nk)
        pos[pos >= len(keys)] = 0
        exposed = keys[pos] != nk
        cells = ijk[exposed]
        if len(cells):
            quads.append(np.stack([key(cells + np.array(c), cdims) for c in corners], axis=1))

    quads = np.concatenate(quads)
    used, inv = np.unique(quads.ravel(), return_inverse=True)
    cz = used % cdims[2]
    cy = (used // cdims[2]) % cdims[1]
    cx = used // (cdims[2] * cdims[1])
    co = (np.stack([cx, cy, cz], axis=1) + base) * size
    return co.astype(np.float64), np.full(len(quads), 4, dtype=np.int64), inv.astype(np.int64), len(ijk)


def build_mesh(name, parts, owner_ids=None):
    """parts: list of (world co (n,3), loop_total, vertex_index). Returns a new Mesh."""
    cos, lts, vis, offs = [], [], [], 0

    for co, lt, vi in parts:
        cos.append(co)
        lts.append(lt)
        vis.append(vi + offs)
        offs += len(co)

    co = np.concatenate(cos) if cos else np.zeros((0, 3))
    lt = np.concatenate(lts) if lts else np.zeros(0, dtype=np.int64)
    vi = np.concatenate(vis) if vis else np.zeros(0, dtype=np.int64)
    ls = np.concatenate(([0], np.cumsum(lt)[:-1])) if len(lt) else lt
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.astype(np.float32).ravel())
    me.loops.add(len(vi))
    me.loops.foreach_set("vertex_index", vi.astype(np.int32))
    me.polygons.add(len(lt))
    me.polygons.foreach_set("loop_start", ls.astype(np.int32))
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    me.shade_flat()

    if owner_ids is not None and len(me.polygons) == len(owner_ids):
        att = me.attributes.new("ssa_owner", 'INT', 'FACE')
        att.data.foreach_set("value", owner_ids.astype(np.int32))

    return me


def gather_geometry(context, settings, points=None):
    """Collects world-space geometry of every visible object, including instances and
    modifier/geometry-node results. Returns {owner name: [(co, loop_total, vertex_index)]}.
    If a dict is passed as points, point clouds and points-only meshes are collected into it
    as {owner name: [world positions]}; otherwise they are ignored."""
    scene = context.scene
    dg = context.evaluated_depsgraph_get()
    ssa = set(o.name for o in ssa_objects(scene))
    exclude = {settings.boundary.name} if settings.boundary else set()
    groups, cache = defaultdict(list), {}

    for inst in dg.object_instances:
        ob = inst.object

        if ob.type not in CONVERTIBLE and ob.type != 'POINTCLOUD':
            continue

        owner = inst.parent.original if (inst.is_instance and inst.parent) else ob.original

        if owner.name in ssa or owner.name in exclude or ob.original.name in exclude:
            continue
        if not owner.visible_get(view_layer=context.view_layer):
            continue

        m = np.array(inst.matrix_world, dtype=np.float64)

        if ob.type == 'POINTCLOUD':
            if points is not None:
                pts = pointcloud_positions(ob)
                if len(pts):
                    points[owner.name].append(pts @ m[:3, :3].T + m[:3, 3])
            continue

        key = ob.data.as_pointer() if ob.data else id(ob)

        if key not in cache:
            try:
                cache[key] = mesh_arrays(ob)
            except RuntimeError:
                cache[key] = None

        arr = cache[key]

        if arr is None:
            continue

        co, ls, lt, vi, ne = arr

        if len(lt) == 0:
            # A mesh made only of loose vertices (e.g. imported LiDAR) is a point cloud
            if points is not None and ob.type == 'MESH' and ne == 0 and len(co):
                points[owner.name].append(co @ m[:3, :3].T + m[:3, 3])
            continue

        wco = co @ m[:3, :3].T + m[:3, 3]
        groups[owner.name].append((wco, lt, vi))

    return groups


def ground_bvh(groups):
    """BVH tree and bounds over the gathered geometry (everything visible when the sensor is built)."""
    parts = [p for plist in groups.values() for p in plist]
    if not parts:
        return None, None

    co = np.concatenate([p[0] for p in parts])
    polys, offs = [], 0

    for pco, lt, vi in parts:
        polys.extend((chunk + offs).tolist() for chunk in np.split(vi, np.cumsum(lt)[:-1]))
        offs += len(pco)

    mn, mx = co.min(axis=0), co.max(axis=0)
    tree = BVHTree.FromPolygons(co.tolist(), polys)
    return tree, (mn[0], mn[1], mx[0], mx[1], mn[2], mx[2])


def visible_point_clouds(context):
    ssa = set(o.name for o in ssa_objects(context.scene))
    n = 0
    for o in context.view_layer.objects:
        if o.name in ssa or not o.visible_get(view_layer=context.view_layer):
            continue
        if o.type == 'POINTCLOUD' or (o.type == 'MESH' and len(o.data.vertices) and not len(o.data.edges)
                                      and not len(o.data.polygons)):
            n += 1
    return n


def visible_source_count(context, s):
    ssa = set(o.name for o in ssa_objects(context.scene))
    skip = {s.boundary.name} if s.boundary else set()
    n = 0
    for o in context.view_layer.objects:
        if o.name in ssa or o.name in skip or not o.visible_get(view_layer=context.view_layer):
            continue
        if o.type in CONVERTIBLE or o.type == 'POINTCLOUD' or (o.type == 'EMPTY' and o.instance_type == 'COLLECTION'):
            n += 1
    return n


def curve_polygons(curve):
    """World-space XY polygons (one per spline) from a curve object."""
    polys, mw = [], curve.matrix_world

    for sp in curve.data.splines:
        pts = []

        if sp.type == 'BEZIER':
            bp = sp.bezier_points
            n, res = len(bp), max(sp.resolution_u, 4)
            segs = n if sp.use_cyclic_u else n - 1

            for i in range(segs):
                a, b = bp[i], bp[(i + 1) % n]
                pts.extend(interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, res + 1)[:-1])

            if not sp.use_cyclic_u and n:
                pts.append(bp[-1].co)
        else:
            pts = [p.co.xyz for p in sp.points]

        if len(pts) >= 3:
            polys.append(np.array([(mw @ Vector(p))[:2] for p in pts], dtype=np.float64))

    return polys


def points_in_polygons(px, py, polys):
    """Even-odd point-in-polygon test (holes supported when splines are nested)."""
    inside = np.zeros(px.shape, dtype=bool)

    for poly in polys:
        xs, ys = poly[:, 0], poly[:, 1]
        xj, yj = np.roll(xs, 1), np.roll(ys, 1)

        for k in range(len(xs)):
            xi, yi, xk, yk = xs[k], ys[k], xj[k], yj[k]
            if yi == yk:
                continue
            crosses = (yi > py) != (yk > py)
            xint = (xk - xi) * (py - yi) / (yk - yi) + xi
            inside ^= crosses & (px < xint)

    return inside


# ----------------------------------------------------------------------------
# Sensor grid
# ----------------------------------------------------------------------------

def build_sensor(context, s):
    """Builds a regular XY grid draped onto whatever geometry is visible now (the ground),
    clipped to the optional boundary curve."""
    scene = context.scene
    groups = gather_geometry(context, s)
    tree, tb = ground_bvh(groups)

    if tb is None:
        raise RuntimeError("Nothing visible to drape the sensor onto. Show the ground surfaces first")

    size = s.grid_size
    polys = curve_polygons(s.boundary) if s.boundary else []

    if s.boundary and not polys:
        raise RuntimeError("The boundary curve has no usable splines (needs at least 3 points)")

    if polys:
        allp = np.concatenate(polys)
        xmin, ymin = allp.min(axis=0)
        xmax, ymax = allp.max(axis=0)
    else:
        xmin, ymin, xmax, ymax = tb[:4]

    # Snap the grid to whole multiples of the cell size in real-world (CRS) coordinates
    crs = scene_crs(scene)
    cx, cy = (crs[1], crs[2]) if crs else (0.0, 0.0)
    ox = math.floor((xmin + cx) / size) * size - cx
    oy = math.floor((ymin + cy) / size) * size - cy
    nx = max(1, int(math.ceil((xmax - ox) / size)))
    ny = max(1, int(math.ceil((ymax - oy) / size)))

    if nx * ny > 4_000_000:
        raise RuntimeError("Grid would have {:,} cells. Increase the grid size.".format(nx * ny))

    ii, jj = np.meshgrid(np.arange(nx), np.arange(ny), indexing="xy")
    ccx = ox + (ii.ravel() + 0.5) * size
    ccy = oy + (jj.ravel() + 0.5) * size
    keep = points_in_polygons(ccx, ccy, polys) if polys else np.ones(ccx.shape, dtype=bool)
    ci, cj = ii.ravel()[keep], jj.ravel()[keep]

    # Corner vertices needed by the kept cells, dropped onto the terrain
    corner_ids = np.unique(np.concatenate([cj * (nx + 1) + ci, cj * (nx + 1) + ci + 1,
                                           (cj + 1) * (nx + 1) + ci + 1, (cj + 1) * (nx + 1) + ci]))
    ztop = tb[5] + 100.0
    down = Vector((0, 0, -1))
    zs = np.full(len(corner_ids), np.nan)

    for k, cid in enumerate(corner_ids):
        x = ox + (cid % (nx + 1)) * size
        y = oy + (cid // (nx + 1)) * size
        hit = tree.ray_cast(Vector((x, y, ztop)), down)
        if hit[0] is not None:
            zs[k] = hit[0].z

    lookup = {int(c): k for k, c in enumerate(corner_ids)}
    quads = np.stack([cj * (nx + 1) + ci, cj * (nx + 1) + ci + 1,
                      (cj + 1) * (nx + 1) + ci + 1, (cj + 1) * (nx + 1) + ci], axis=1)
    qk = np.vectorize(lookup.get)(quads) if len(quads) else quads
    valid = ~np.isnan(zs[qk]).any(axis=1) if len(qk) else np.zeros(0, dtype=bool)
    qk, ci, cj = qk[valid], ci[valid], cj[valid]

    if len(qk) == 0:
        raise RuntimeError("No grid cells landed on the visible geometry inside the boundary")

    used = np.unique(qk)
    remap = np.full(len(corner_ids), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    cids = corner_ids[used]
    co = np.stack([ox + (cids % (nx + 1)) * size, oy + (cids // (nx + 1)) * size, zs[used]], axis=1)
    me = build_mesh(SENSOR_NAME, [(co, np.full(len(qk), 4), remap[qk].ravel())])

    for nm, vals in (("ssa_i", ci), ("ssa_j", cj)):
        att = me.attributes.new(nm, 'INT', 'FACE')
        att.data.foreach_set("value", vals.astype(np.int32))

    old = role_object(scene, "sensor")
    if old:
        remove_object(old)

    ob = bpy.data.objects.new(SENSOR_NAME, me)
    link_to_ssa(scene, ob)
    ob["ssa_role"] = "sensor"
    ob["ssa_grid"] = {"ox": ox, "oy": oy, "nx": nx, "ny": ny, "size": size}
    ob["ssa_sources"] = sorted(groups.keys())
    me.materials.append(get_material(SENSOR_MAT, hex_lin("#c8c8c8"), role="1"))
    set_hidden(context, ob, True)
    return ob


# ----------------------------------------------------------------------------
# Results and classification
# ----------------------------------------------------------------------------

def parse_breaks(text):
    vals = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if part:
            try:
                vals.append(float(part))
            except ValueError:
                return None
    vals = sorted(set(vals))
    return vals[:MAX_CLASSES - 1]


def fmt_h(v):
    return "{:g}".format(round(v, 2))


def class_labels(breaks):
    if not breaks:
        return ["All"]
    labels = ["< {} h".format(fmt_h(breaks[0]))]
    labels += ["{}–{} h".format(fmt_h(a), fmt_h(b)) for a, b in zip(breaks[:-1], breaks[1:])]
    labels.append("{}+ h".format(fmt_h(breaks[-1])))
    return labels


def class_colour(s, i):
    return tuple(getattr(s, "colour_{}".format(i)))


def classify_result(s, ob, breaks):
    me = ob.data
    if "sun_hours" not in me.attributes:
        return
    n = len(me.polygons)
    hrs = np.empty(n, dtype=np.float32)
    me.attributes["sun_hours"].data.foreach_get("value", hrs)
    cls = np.searchsorted(np.array(breaks), hrs, side="right") if breaks else np.zeros(n, dtype=np.int64)
    labels = class_labels(breaks)

    while len(me.materials) < len(labels):
        me.materials.append(None)
    while len(me.materials) > len(labels):
        me.materials.pop()

    for i in range(len(labels)):
        me.materials[i] = get_material("SSA Class {}".format(i + 1), class_colour(s, i))

    me.polygons.foreach_set("material_index", cls.astype(np.int32))
    me.update()
    # Plan (map) area: every cell is one grid square seen from above, as in GIS
    size = float(ob["ssa_grid"]["size"]) if "ssa_grid" in ob else 1.0
    us = ob.users_scene[0].unit_settings.scale_length if ob.users_scene else 1.0
    areas = np.bincount(cls, minlength=len(labels)) * (size * (us or 1.0)) ** 2
    ob["ssa_areas"] = [float(x) for x in areas[:len(labels)]]


def apply_classes(context):
    s = context.scene.ssa
    breaks = parse_breaks(s.breaks)
    if breaks is None:
        return
    for ob in result_objects(context.scene):
        classify_result(s, ob, breaks)


def result_name(run):
    hrs = "{:02d}-{:02d}h".format(run["start_hour"], run["end_hour"] + 1)
    return "Sun {} {} {:g}m".format(run["short"], hrs, run["grid_size"])


def make_result(context, sensor, hours, pct, run):
    scene = context.scene
    s = scene.ssa
    name = result_name(run)
    me = sensor.data.copy()
    me.name = name

    for att in [a.name for a in me.attributes if not a.is_internal and not a.is_required]:
        if att in me.attributes:
            me.attributes.remove(me.attributes[att])

    # Grid cell indices from face centres (VI-Suite clears custom layers on the sensor)
    g = sensor["ssa_grid"]
    cen = np.empty(len(me.polygons) * 3, dtype=np.float64)
    me.polygons.foreach_get("center", cen)
    cen = cen.reshape(-1, 3)
    ci = np.floor((cen[:, 0] - g["ox"]) / g["size"]).astype(np.int32)
    cj = np.floor((cen[:, 1] - g["oy"]) / g["size"]).astype(np.int32)

    for nm, vals in (("ssa_i", ci), ("ssa_j", cj)):
        att = me.attributes.new(nm, 'INT', 'FACE')
        att.data.foreach_set("value", vals)

    me.materials.clear()
    me.shade_flat()
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co[2::3] += s.display_offset
    me.vertices.foreach_set("co", co)

    for nm, vals in (("sun_hours", hours), ("sunlit_pct", pct)):
        att = me.attributes.new(nm, 'FLOAT', 'FACE')
        att.data.foreach_set("value", vals.astype(np.float32))

    for other in result_objects(scene):
        set_hidden(context, other, True)

    ob = bpy.data.objects.new(name, me)
    link_to_ssa(scene, ob, results=True)
    ob["ssa_role"] = "result"
    ob["ssa_grid"] = sensor["ssa_grid"]
    ob["ssa_run"] = run
    breaks = parse_breaks(s.breaks)
    classify_result(s, ob, breaks if breaks is not None else [4, 6, 8])
    return ob


def upd_classes(self, context):
    apply_classes(context)


def upd_offset(self, context):
    pass


# ----------------------------------------------------------------------------
# Grease pencil outlines
# ----------------------------------------------------------------------------

def simplify_path(pts, tol):
    """Douglas-Peucker simplification of an (n, 3) polyline in plan (XY)."""
    if len(pts) < 3 or tol <= 0:
        return pts
    keep = np.zeros(len(pts), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]

    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        p, q = pts[a, :2], pts[b, :2]
        seg = q - p
        ln = np.hypot(*seg)
        mid = pts[a + 1:b, :2]
        rel = mid - p
        d = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / ln if ln > 1e-12 else np.hypot(rel[:, 0], rel[:, 1])
        k = int(np.argmax(d))
        if d[k] > tol:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]

    return pts[keep]


OUTLINE_DETAIL = {
    # up-face threshold, simplify tolerance, shortest stroke kept, ridge angle (deg, 0 = off)
    "LOW": (0.5, 0.75, 4.0, 0),
    "STANDARD": (0.5, 0.0, 0.0, 0),
    "HIGH": (0.5, 0.0, 0.0, 20),
}


def outline_polylines(scene, detail="STANDARD"):
    """Edges where an upward-facing caster face meets a non-upward face (roof edges),
    excluding faces of the objects the sensor was built from (the ground), chained into polylines."""
    strokes = []
    sensor = role_object(scene, "sensor")
    ground = set(sensor.get("ssa_sources", [])) if sensor else set()
    up_z, tol, min_len, ridge = OUTLINE_DETAIL.get(detail, OUTLINE_DETAIL["STANDARD"])

    for ob in caster_objects(scene):
        me = ob.data
        nf, nl, ne = len(me.polygons), len(me.loops), len(me.edges)
        if not nf:
            continue

        nrm = np.empty(nf * 3, dtype=np.float32)
        me.polygon_normals.foreach_get("vector", nrm)
        nrm = nrm.reshape(-1, 3)
        up = nrm[:, 2] > up_z

        owners = list(ob.get("ssa_owners", []))
        skip = ground | set(ob.get("ssa_point_owners", []))
        if skip and owners and "ssa_owner" in me.attributes:
            own = np.empty(nf, dtype=np.int32)
            me.attributes["ssa_owner"].data.foreach_get("value", own)
            is_skipped = np.array([nm in skip for nm in owners], dtype=bool)
            up &= ~is_skipped[own]

        lt = np.empty(nf, dtype=np.int64)
        me.polygons.foreach_get("loop_total", lt)
        ledge = np.empty(nl, dtype=np.int64)
        me.loops.foreach_get("edge_index", ledge)
        lup = np.repeat(up, lt)
        upcount = np.bincount(ledge[lup], minlength=ne)
        selmask = upcount == 1

        if ridge:
            # Also roof ridges, valleys and slope changes: two upward faces meeting at an angle
            lface = np.repeat(np.arange(nf), lt)
            e_up, f_up = ledge[lup], lface[lup]
            order = np.argsort(e_up, kind="stable")
            e_up, f_up = e_up[order], f_up[order]
            pair = np.nonzero((e_up[:-1] == e_up[1:]) & (upcount[e_up[:-1]] == 2))[0]
            dots = np.einsum("ij,ij->i", nrm[f_up[pair]], nrm[f_up[pair + 1]])
            selmask[e_up[pair][dots < math.cos(math.radians(ridge))]] = True

        sel = np.nonzero(selmask)[0]

        if not len(sel):
            continue

        ev = np.empty(ne * 2, dtype=np.int64)
        me.edges.foreach_get("vertices", ev)
        ev = ev.reshape(-1, 2)[sel]
        co = np.empty(len(me.vertices) * 3, dtype=np.float64)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        adj = defaultdict(list)

        for k, (a, b) in enumerate(ev):
            adj[a].append(k)
            adj[b].append(k)

        used = np.zeros(len(ev), dtype=bool)
        starts = [v for v in adj if len(adj[v]) != 2] + list(adj)

        for start in starts:
            for e0 in adj[start]:
                if used[e0]:
                    continue
                path, cur, ce = [start], start, e0

                while True:
                    used[ce] = True
                    a, b = ev[ce]
                    cur = b if a == cur else a
                    path.append(cur)
                    if len(adj[cur]) != 2:
                        break
                    ce = next((x for x in adj[cur] if not used[x]), None)
                    if ce is None:
                        break

                cyclic = len(path) > 3 and path[0] == path[-1]
                if cyclic:
                    path.pop()
                pts = co[path]
                if min_len and np.hypot(*np.diff(pts[:, :2], axis=0).T).sum() < min_len:
                    continue
                if tol:
                    pts = simplify_path(np.vstack([pts, pts[:1]]) if cyclic else pts, tol)
                    if cyclic:
                        pts = pts[:-1]
                    if len(pts) < 2:
                        continue
                strokes.append((pts, cyclic))

    return strokes


def outline_material(s):
    mat = bpy.data.materials.get(OUTLINE_MAT)

    if mat is None:
        mat = bpy.data.materials.new(OUTLINE_MAT)
        bpy.data.materials.create_gpencil_data(mat)

    mat.grease_pencil.show_stroke = True
    mat.grease_pencil.show_fill = False
    mat.grease_pencil.color = tuple(s.outline_colour)
    return mat


def build_outlines(context):
    scene = context.scene
    s = scene.ssa
    strokes = outline_polylines(scene, s.outline_detail)
    old = role_object(scene, "outline")

    if old:
        remove_object(old)

    if not strokes:
        return 0

    gp = bpy.data.grease_pencils.new(OUTLINE_NAME)
    layer = gp.layers.new("Outlines")
    frame = layer.frames.new(min(scene.frame_start, scene.frame_current, 0))
    dr = frame.drawing
    dr.add_strokes([len(p) for p, c in strokes])
    pos = np.concatenate([p for p, c in strokes])
    pos[:, 2] += s.outline_lift
    dr.attributes["position"].data.foreach_set("vector", pos.astype(np.float32).ravel())
    set_outline_radius(dr, s.outline_width / 2)

    for st, (p, c) in zip(dr.strokes, strokes):
        if c:
            st.cyclic = True

    gp.materials.append(outline_material(s))
    ob = bpy.data.objects.new(OUTLINE_NAME, gp)
    ob.show_in_front = s.outline_in_front
    link_to_ssa(scene, ob)
    ob["ssa_role"] = "outline"
    return len(strokes)


def set_outline_radius(drawing, radius):
    if "radius" not in drawing.attributes:
        drawing.attributes.new("radius", 'FLOAT', 'POINT')
    n = len(drawing.attributes["position"].data)
    drawing.attributes["radius"].data.foreach_set("value", np.full(n, radius, dtype=np.float32))


def upd_outline_style(self, context):
    scene = context.scene
    ob = role_object(scene, "outline")
    if ob is None:
        return
    outline_material(self)
    ob.show_in_front = self.outline_in_front
    for layer in ob.data.layers:
        for fr in layer.frames:
            set_outline_radius(fr.drawing, self.outline_width / 2)
    ob.data.update_tag() if hasattr(ob.data, "update_tag") else None


# ----------------------------------------------------------------------------
# GeoTIFF writer (uncompressed, single strip, no external libraries)
# ----------------------------------------------------------------------------

def write_geotiff(path, arr, pixel, ulx, uly, epsg=None, geographic=False, nodata=None):
    """arr: (rows, cols) float32, or (rows, cols, 4) uint8 RGBA."""
    rows, cols = arr.shape[:2]
    spp = 1 if arr.ndim == 2 else arr.shape[2]
    bps = 32 if arr.dtype == np.float32 else 8
    sfmt = 3 if arr.dtype == np.float32 else 1
    data = np.ascontiguousarray(arr).astype(arr.dtype.newbyteorder("<")).tobytes()

    tags = []  # (tag, type, values) type: 2 ASCII, 3 SHORT, 4 LONG, 12 DOUBLE
    tags.append((256, 4, [cols]))
    tags.append((257, 4, [rows]))
    tags.append((258, 3, [bps] * spp))
    tags.append((259, 3, [1]))
    tags.append((262, 3, [2 if spp >= 3 else 1]))
    tags.append((273, 4, [0]))  # strip offset, patched below
    tags.append((277, 3, [spp]))
    tags.append((278, 4, [rows]))
    tags.append((279, 4, [len(data)]))
    tags.append((284, 3, [1]))
    if spp == 4:
        tags.append((338, 3, [2]))
    tags.append((339, 3, [sfmt] * spp))
    tags.append((33550, 12, [pixel, pixel, 0.0]))
    tags.append((33922, 12, [0.0, 0.0, 0.0, ulx, uly, 0.0]))

    keys = [(1024, 0, 1, 2 if geographic else 1), (1025, 0, 1, 1)]
    if epsg:
        keys.append((2048 if geographic else 3072, 0, 1, int(epsg)))
    gkd = [1, 1, 0, len(keys)] + [v for k in keys for v in k]
    tags.append((34735, 3, gkd))
    if nodata is not None:
        tags.append((42113, 2, str(nodata)))
    tags.sort(key=lambda t: t[0])

    sizes = {2: 1, 3: 2, 4: 4, 12: 8}
    fmt = {3: "H", 4: "I", 12: "d"}
    ifd_off = 8
    ifd_len = 2 + 12 * len(tags) + 4
    extra_off = ifd_off + ifd_len
    extra = b""
    entries = []

    for tag, typ, vals in tags:
        if typ == 2:
            payload = vals.encode("ascii") + b"\0"
            count = len(payload)
        else:
            payload = struct.pack("<{}{}".format(len(vals), fmt[typ]), *vals)
            count = len(vals)
        entries.append([tag, typ, count, payload])

    # Lay out out-of-line values, then the image data
    for e in entries:
        if len(e[3]) > 4:
            if (extra_off + len(extra)) % 2:
                extra += b"\0"
            e.append(extra_off + len(extra))
            extra += e[3]
        else:
            e.append(None)

    data_off = extra_off + len(extra)
    if data_off % 2:
        extra += b"\0"
        data_off += 1

    out = bytearray(b"II*\0" + struct.pack("<I", ifd_off))
    out += struct.pack("<H", len(entries))

    for tag, typ, count, payload, off in entries:
        if tag == 273:
            payload = struct.pack("<I", data_off)
        if off is None:
            out += struct.pack("<HHI", tag, typ, count) + payload.ljust(4, b"\0")
        else:
            out += struct.pack("<HHII", tag, typ, count, off)

    out += struct.pack("<I", 0)
    out += extra
    out += data

    with open(path, "wb") as f:
        f.write(out)

    with open(os.path.splitext(path)[0] + ".tfw", "w") as f:
        f.write("{0}\n0.0\n0.0\n{1}\n{2}\n{3}\n".format(pixel, -pixel, ulx + pixel / 2, uly - pixel / 2))


def parse_epsg(crs):
    if not crs:
        return None
    digits = "".join(ch for ch in crs.split(":")[-1] if ch.isdigit())
    return int(digits) if digits else None


# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------

def poll_curve(self, ob):
    return ob.type == 'CURVE'


def _colour_prop(i):
    return FloatVectorProperty(name="Class {}".format(i + 1), subtype='COLOR', size=3, min=0.0, max=1.0,
                               default=DEFAULT_COLOURS[i], update=upd_classes)


class SSA_Settings(bpy.types.PropertyGroup):
    point_radius: FloatProperty(name="Points to Mesh Radius", default=0.3048, min=0.01, soft_max=10.0,
                                unit='LENGTH', description="Radius around each point when converting point clouds "
                                "to a solid mesh (Points to Volume, voxel size 1.25 x radius, then Volume to Mesh)")
    join_casters: BoolProperty(name="Join Shadow Casters", default=True,
                               description="Combine all shadow-casting geometry into one mesh (faster analysis)")
    boundary: PointerProperty(name="Boundary", type=bpy.types.Object, poll=poll_curve,
                              description="Optional curve outlining the area to analyse (closed shape, seen from above)")
    grid_size: FloatProperty(name="Grid Size", default=2.0, min=0.05, soft_max=50.0, unit='LENGTH',
                             description="Size of each sensor grid cell (one result per cell)")
    sample_height: FloatProperty(name="Sample Height", default=1.0, min=0.001, max=10.0, unit='LENGTH',
                                 description="Height above the ground at which sun is tested (VI-Suite offset)")
    use_scene_location: BoolProperty(name="Use Scene Geolocation", default=True,
                                     description="Read latitude/longitude from the scene (Sun Position or BlenderGIS)")
    latitude: FloatProperty(name="Latitude", default=42.31, min=-90, max=90, precision=4)
    longitude: FloatProperty(name="Longitude", default=-72.73, min=-180, max=180, precision=4)
    period: EnumProperty(name="Period", default="SPRING_EQ", items=[
        ("SPRING_EQ", "Spring Equinox", "March equinox of the current year"),
        ("SUMMER_SOL", "Summer Solstice", "June solstice of the current year"),
        ("FALL_EQ", "Fall Equinox", "September equinox of the current year"),
        ("WINTER_SOL", "Winter Solstice", "December solstice of the current year"),
        ("RANGE", "Specific Date Range", "Run between two dates")])
    start_month: EnumProperty(name="From", items=MONTHS, default="5")
    start_day: IntProperty(name="Day", default=1, min=1, max=31)
    end_month: EnumProperty(name="To", items=MONTHS, default="10")
    end_day: IntProperty(name="Day", default=1, min=1, max=31)
    use_hours: BoolProperty(name="Set specific hour ranges", default=False)
    start_hour: IntProperty(name="From", default=6, min=0, max=23, description="Start hour (local standard time)")
    end_hour: IntProperty(name="To", default=20, min=0, max=23, description="Last hour included (local standard time)")
    steps_per_hour: IntProperty(name="Steps per Hour", default=1, min=1, max=4,
                                description="Sun positions tested per hour (higher is slower)")
    breaks: StringProperty(name="Breaks", default="4, 6, 8", update=upd_classes,
                           description="Sun-hour break points, separated by commas")
    display_offset: FloatProperty(name="Display Offset", default=0.05, min=0.0, soft_max=2.0, unit='LENGTH',
                                  description="Lift of the result surface above the terrain, to avoid flicker")
    outline_width: FloatProperty(name="Line Width", default=0.4, min=0.001, soft_max=5.0, unit='LENGTH',
                                 update=upd_outline_style, description="Outline thickness in scene units")
    outline_colour: FloatVectorProperty(name="Colour", subtype='COLOR', size=4, min=0.0, max=1.0,
                                        default=(0.0, 0.0, 0.0, 1.0), update=upd_outline_style)
    outline_in_front: BoolProperty(name="Draw In Front", default=True, update=upd_outline_style)
    outline_detail: EnumProperty(name="Detail", default="STANDARD", items=[
        ("LOW", "Simplified", "Outer roof edges only, straightened, small pieces dropped"),
        ("STANDARD", "Standard", "Roof edges where roofs meet walls"),
        ("HIGH", "Detailed", "Also roof ridges, valleys and slope changes")])
    outline_lift: FloatProperty(name="Lift", default=0.1, min=0.0, soft_max=5.0, unit='LENGTH',
                                description="Raise outlines slightly above the roof edges")
    tif_content: EnumProperty(name="Content", default="HOURS", items=[
        ("HOURS", "Sun Hours (values)", "32-bit float sun hours per day, for analysis in GIS"),
        ("CLASSES", "Classes (colours)", "RGBA image coloured by the break-point classes")])
    show_advanced: BoolProperty(name="Advanced", default=False)


for _i in range(MAX_CLASSES):
    SSA_Settings.__annotations__["colour_{}".format(_i)] = _colour_prop(_i)


# ----------------------------------------------------------------------------
# Operators
# ----------------------------------------------------------------------------


class SSA_OT_prepare(bpy.types.Operator):
    bl_idname = "ssa.prepare"
    bl_label = "Build Casting Geometry"
    bl_description = ("Make a separate, clean copy of all visible geometry in the 'Sun Shade Analysis' "
                      "collection. Originals are not changed")

    def execute(self, context):
        scene, s = context.scene, context.scene.ssa
        t0 = time.time()

        for ob in caster_objects(scene):
            remove_object(ob)

        points = defaultdict(list)
        groups = gather_geometry(context, s, points)
        npts = nvox = 0

        for owner, plist in points.items():
            pts = np.concatenate(plist)
            vox = points_volume_mesh(context, pts, s.point_radius)
            if vox is None:
                # Fallback: simple cube voxels (edge 2 x radius) if the volume nodes are unavailable
                vox = voxelize_points(pts, s.point_radius)
                if vox:
                    vox = vox[:3] + (len(vox[1]),)
            if vox:
                groups[owner].append(vox[:3])
                npts, nvox = npts + len(pts), nvox + vox[3]

        if not groups:
            self.report({'ERROR'}, "No visible geometry found")
            return {'CANCELLED'}

        mat = get_material(CASTER_MAT, hex_lin("#9a9a9a"), role="0")
        names = list(groups.keys())
        items = [("SSA_Casters", names)] if s.join_casters else [(clean_name(n), [n]) for n in names]
        nfaces = 0

        for name, owners in items:
            parts = [(p, k) for k, n in enumerate(owners) for p in groups[n]]
            ids = np.concatenate([np.full(len(p[1]), k) for p, k in parts])
            me = build_mesh(name, [p for p, k in parts], ids)
            me.materials.append(mat)
            ob = bpy.data.objects.new(name, me)
            link_to_ssa(scene, ob)
            ob["ssa_role"] = "caster"
            ob["ssa_owners"] = owners
            ob["ssa_point_owners"] = [n for n in owners if n in points]
            set_hidden(context, ob, True)
            nfaces += len(me.polygons)

        s["prep_info"] = "{:,} source objects → {} mesh{} ({:,} faces)".format(
            len(groups), len(items), "" if len(items) == 1 else "es", nfaces)
        s["prep_has_points"] = bool(points)
        if points:
            s["prep_info"] += ", including {} point cloud{} ({:,} points → {:,} faces)".format(
                len(points), "" if len(points) == 1 else "s", npts, nvox)
        self.report({'INFO'}, "Prepared {} in {:.1f}s".format(s["prep_info"], time.time() - t0))
        return {'FINISHED'}


class SSA_OT_clear(bpy.types.Operator):
    bl_idname = "ssa.clear"
    bl_label = "Remove Analysis Geometry"
    bl_description = ("Delete the prepared casters, sensor and outlines. "
                      "Saved results and your original objects are kept")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        scene = context.scene
        for ob in ssa_objects(scene):
            if ob.get("ssa_role") != "result":
                remove_object(ob)
        coll = ssa_collection(scene, create=False)
        if coll and not coll.all_objects:
            for child in list(coll.children):
                bpy.data.collections.remove(child)
            bpy.data.collections.remove(coll)
        if "prep_info" in scene.ssa:
            del scene.ssa["prep_info"]
        return {'FINISHED'}


class SSA_OT_build_sensor(bpy.types.Operator):
    bl_idname = "ssa.build_sensor"
    bl_label = "Build Sensor Geometry"
    bl_description = ("Create a gridded light sensor draped onto everything visible now (show only the "
                      "ground first), clipped to the boundary curve")

    def execute(self, context):
        s = context.scene.ssa

        try:
            ob = build_sensor(context, s)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report({'INFO'}, "Sensor grid: {:,} cells on {} object{}".format(
            len(ob.data.polygons), len(ob["ssa_sources"]), "" if len(ob["ssa_sources"]) == 1 else "s"))
        return {'FINISHED'}


class SSA_OT_read_location(bpy.types.Operator):
    bl_idname = "ssa.read_location"
    bl_label = "Copy From Scene"
    bl_description = "Copy the scene's latitude and longitude into the manual fields"

    def execute(self, context):
        sl = scene_latlon(context.scene)
        if not sl:
            self.report({'WARNING'}, "No latitude/longitude found in the scene")
            return {'CANCELLED'}
        context.scene.ssa.latitude, context.scene.ssa.longitude = sl[0], sl[1]
        return {'FINISHED'}


class SSA_OT_reset_colours(bpy.types.Operator):
    bl_idname = "ssa.reset_colours"
    bl_label = "Reset Colours"
    bl_description = "Spread a blue-to-red colour ramp across the current classes"

    def execute(self, context):
        s = context.scene.ssa
        b = parse_breaks(s.breaks) or []
        n = len(b) + 1
        for i in range(n):
            setattr(s, "colour_{}".format(i), DEFAULT_COLOURS[i] if n == 4 else ramp_colour(i / max(n - 1, 1)))
        apply_classes(context)
        return {'FINISHED'}


def vi_node_tree():
    ng = bpy.data.node_groups.get(NODE_TREE)

    if ng is None or ng.bl_idname != 'ViN':
        ng = bpy.data.node_groups.new(NODE_TREE, 'ViN')
        ng.use_fake_user = True

    loc = next((n for n in ng.nodes if n.bl_idname == 'No_Loc'), None) or ng.nodes.new('No_Loc')
    ss = next((n for n in ng.nodes if n.bl_idname == 'No_Vi_SS'), None) or ng.nodes.new('No_Vi_SS')
    ss.location = (loc.location.x + 300, loc.location.y)

    if not ss.inputs[0].links:
        ng.links.new(loc.outputs[0], ss.inputs[0])

    return loc, ss


def run_vi_shadow(context, ss, op):
    """Runs VI-Suite's shadow map for node ss. In the UI this goes through the normal operator.
    Without a window (background mode), VI-Suite's invoke() is called directly."""
    if not bpy.app.background:
        with context.temp_override(node=ss):
            return bpy.ops.node.shad('INVOKE_DEFAULT')

    vo = vi_module("vi_operators")
    cls = vo.NODE_OT_Shadow

    class _Ctx:
        node = ss

        def __getattr__(self, name):
            return getattr(context, name)

    proxy = type("SSAShadow", (), {k: v for k, v in cls.__dict__.items()
                                    if callable(v) and not k.startswith("__")})()
    proxy.report = op.report
    return cls.invoke(proxy, _Ctx(), None)


class SSA_OT_run(bpy.types.Operator):
    bl_idname = "ssa.run"
    bl_label = "Run Analysis"
    bl_description = "Run the VI-Suite shadow map on the prepared geometry (Blender will be busy until it finishes)"

    def execute(self, context):
        scene, s = context.scene, context.scene.ssa
        info = vi_suite_info(force=True)

        if not info.get("enabled"):
            self.report({'ERROR'}, "VI-Suite is not installed and enabled")
            return {'CANCELLED'}
        if not bpy.data.filepath:
            self.report({'ERROR'}, "Save the .blend file first (VI-Suite writes its working files next to it)")
            return {'CANCELLED'}

        casters, sensor = caster_objects(scene), role_object(scene, "sensor")

        if not casters:
            self.report({'ERROR'}, "Build the casting geometry first (Step 1)")
            return {'CANCELLED'}
        if sensor is None:
            self.report({'ERROR'}, "Build the sensor geometry first (Step 2)")
            return {'CANCELLED'}

        svp = scene.vi_params
        lat, lon = current_latlon(s, scene)
        sd, ed = period_dates(s, scene)
        sh, eh = hour_range(s)

        if sh > eh:
            self.report({'ERROR'}, "The start hour is after the end hour")
            return {'CANCELLED'}

        loc, ss = vi_node_tree()
        if loc.loc != "0":
            loc.loc = "0"
        svp.latitude, svp.longitude = lat, lon
        ss.animmenu = 'Static'
        ss.starthour, ss.endhour = sh, eh
        ss.interval = s.steps_per_hour
        ss.cpoint = "0"
        ss.offset = s.sample_height
        ss.signore = True

        # Temporarily show only the analysis copies; everything else is hidden, then restored.
        run_set = set(casters) | {sensor}
        hidden = []

        for ob in context.view_layer.objects:
            if ob not in run_set and ob.visible_get(view_layer=context.view_layer):
                set_hidden(context, ob, True)
                hidden.append(ob.name)

        lc = context.view_layer.layer_collection.children.get(COLL_NAME)
        was_excluded = lc.exclude if lc else False
        if lc:
            lc.exclude = False
        for ob in run_set:
            set_hidden(context, ob, False)

        frames = (scene.frame_start, scene.frame_end)
        frame = scene.frame_current
        t0 = time.time()

        sunlit = np.zeros(len(sensor.data.polygons), dtype=np.float64)
        up_total = days_total = 0
        res = {'CANCELLED'}

        try:
            for a, b in day_segments(s, scene):
                ss.sdoy, ss.edoy = a, b
                res = run_vi_shadow(context, ss, self)
                att = sensor.data.attributes.get("sm{}".format(frame))

                if res != {'FINISHED'} or att is None:
                    res = {'CANCELLED'}
                    break

                pct = np.empty(len(sensor.data.polygons), dtype=np.float32)
                att.data.foreach_get("value", pct)
                up, days, _n = segment_samples(svp.year, a, b, sh, eh, s.steps_per_hour, lat, lon)
                sunlit += pct / 100.0 * up
                up_total, days_total = up_total + up, days_total + days
        except Exception as e:
            res = {'CANCELLED'}
            self.report({'ERROR'}, "VI-Suite error: {}".format(e))
        finally:
            scene.frame_start, scene.frame_end = frames
            for ob in run_set:
                set_hidden(context, ob, True)
            for name in hidden:
                ob = bpy.data.objects.get(name)
                if ob:
                    set_hidden(context, ob, False)
            if lc:
                lc.exclude = was_excluded

        if res != {'FINISHED'}:
            self.report({'ERROR'}, "The VI-Suite calculation did not finish. Check the Info editor for its message")
            return {'CANCELLED'}

        hpd = up_total / s.steps_per_hour / max(days_total, 1)
        pct = 100.0 * sunlit / max(up_total, 1)
        hours = sunlit / s.steps_per_hour / max(days_total, 1)
        if s.period == "RANGE":
            when = "{} – {}".format(sd.strftime("%b %d"), ed.strftime("%b %d"))
            short = "{}-{}".format(sd.strftime("%b%d"), ed.strftime("%b%d"))
        else:
            when = "{}, {}".format(PERIOD_LABELS[s.period], sd.strftime("%b %d %Y"))
            short = "{} {}".format(sd.strftime("%b%d"), PERIOD_LABELS[s.period].split()[-1])

        sl = scene_latlon(scene) if s.use_scene_location else None
        info = vi_suite_info()
        g = sensor["ssa_grid"]
        run = {
            "created": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "period_type": PERIOD_LABELS[s.period], "period": when, "short": short,
            "start_date": sd.isoformat(), "end_date": ed.isoformat(), "days": int(days_total),
            "start_hour": sh, "end_hour": eh, "steps_per_hour": s.steps_per_hour,
            "time_steps": int(sum(segment_samples(svp.year, a, b, sh, eh, s.steps_per_hour, lat, lon)[2]
                                  for a, b in day_segments(s, scene))),
            "sun_up_steps": int(up_total), "hpd": float(hpd),
            "lat": float(lat), "lon": float(lon), "location_source": sl[2] if sl else "manual",
            "grid_size": float(g["size"]), "sample_height": float(s.sample_height),
            "cells": len(sensor.data.polygons),
            "sensor_on": ", ".join(sensor.get("ssa_sources", [])), "boundary": s.boundary.name if s.boundary else "",
            "caster_faces": sum(len(o.data.polygons) for o in casters),
            "passes": len(day_segments(s, scene)), "seconds": float(time.time() - t0),
            "min": float(hours.min()), "max": float(hours.max()), "mean": float(hours.mean()),
            "vi_suite": "{} {}".format(info.get("version", ""), info.get("build", "")).strip(),
            "blend": os.path.basename(bpy.data.filepath)}
        ob = make_result(context, sensor, hours, pct, run)

        for o in context.view_layer.objects:
            o.select_set(False)
        context.view_layer.objects.active = ob
        ob.select_set(True)
        self.report({'INFO'}, "'{}' done in {:.0f}s".format(ob.name, time.time() - t0))
        return {'FINISHED'}


class SSA_OT_outlines(bpy.types.Operator):
    bl_idname = "ssa.outlines"
    bl_label = "Create Outlines"
    bl_description = "Draw the roof edges of all shadow casters (not the terrain) as a grease pencil overlay"

    def execute(self, context):
        if not caster_objects(context.scene):
            self.report({'ERROR'}, "Build the casting geometry first (Step 1)")
            return {'CANCELLED'}
        n = build_outlines(context)
        if not n:
            self.report({'WARNING'}, "No outline edges found")
            return {'CANCELLED'}
        self.report({'INFO'}, "{:,} outline strokes".format(n))
        return {'FINISHED'}


class SSA_OT_export_tif(bpy.types.Operator, ExportHelper):
    bl_idname = "ssa.export_tif"
    bl_label = "Export GeoTIFF"
    bl_description = "Export the selected result as a georeferenced GeoTIFF (plus .tfw world file)"
    filename_ext = ".tif"
    filter_glob: StringProperty(default="*.tif;*.tiff", options={'HIDDEN'})

    def invoke(self, context, event):
        ob = active_result(context)
        if ob is not None:
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in ob.name).strip("_")
            folder = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else os.path.expanduser("~")
            self.filepath = os.path.join(folder, safe + ".tif")
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        scene, s = context.scene, context.scene.ssa
        ob = active_result(context)

        if ob is None:
            self.report({'ERROR'}, "No results to export")
            return {'CANCELLED'}

        g = ob["ssa_grid"]
        nx, ny, size = int(g["nx"]), int(g["ny"]), float(g["size"])
        me = ob.data
        n = len(me.polygons)
        ci, cj, hrs = np.empty(n, np.int32), np.empty(n, np.int32), np.empty(n, np.float32)
        me.attributes["ssa_i"].data.foreach_get("value", ci)
        me.attributes["ssa_j"].data.foreach_get("value", cj)
        me.attributes["sun_hours"].data.foreach_get("value", hrs)
        rows = ny - 1 - cj
        crs = scene_crs(scene)
        cx, cy = (crs[1], crs[2]) if crs else (0.0, 0.0)
        epsg = parse_epsg(crs[0]) if crs else None
        geographic = epsg in (4326, 4269, 4258, 4283, 4617)
        ulx, uly = g["ox"] + cx, g["oy"] + ny * size + cy

        if s.tif_content == "HOURS":
            arr = np.full((ny, nx), -9999.0, dtype=np.float32)
            arr[rows, ci] = hrs
            write_geotiff(self.filepath, arr, size, ulx, uly, epsg, geographic, nodata=-9999)
        else:
            breaks = parse_breaks(s.breaks) or []
            cls = np.searchsorted(np.array(breaks), hrs, side="right") if breaks else np.zeros(n, np.int64)
            pal = np.array([[round(linear_to_srgb(c) * 255) for c in class_colour(s, i)] + [255]
                            for i in range(len(breaks) + 1)], dtype=np.uint8)
            arr = np.zeros((ny, nx, 4), dtype=np.uint8)
            arr[rows, ci] = pal[cls]
            write_geotiff(self.filepath, arr, size, ulx, uly, epsg, geographic)

        if not crs:
            self.report({'WARNING'}, "Exported in Blender coordinates: no BlenderGIS 'crs x'/'crs y' found")
        elif not epsg:
            self.report({'WARNING'}, "Exported with offsets, but no EPSG code was found in the scene 'crs'")
        else:
            self.report({'INFO'}, "Exported {} + .tfw (EPSG:{})".format(os.path.basename(self.filepath), epsg))
        return {'FINISHED'}


# ----------------------------------------------------------------------------
# Panels
# ----------------------------------------------------------------------------

class SSA_PT_base:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Sun Shade"
    needs_vi = True

    def draw(self, context):
        layout = self.layout
        if self.needs_vi:
            layout.enabled = vi_ready()
        self.draw_body(context, layout, context.scene.ssa)

    def draw_body(self, context, layout, s):
        pass


def vi_ready():
    return bool(vi_suite_info().get("enabled"))


def fmt_area(a):
    return "{:.2f} ha · {:.2f} ac".format(a / 1e4, a / 4046.856)


def wrapped(layout, context, text, icon='NONE', inset=60):
    """Labels wrapped to the current sidebar width."""
    import textwrap
    scale = context.preferences.system.ui_scale or 1.0
    width = context.region.width if context.region else 300
    chars = max(12, int((width - inset * scale) / (6.2 * scale)))
    col = layout.column(align=True)
    for i, line in enumerate(textwrap.wrap(text, chars) or [""]):
        col.label(text=line, icon=icon if i == 0 else 'BLANK1' if icon != 'NONE' else 'NONE')
    return col


class SSA_PT_main(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Sun Shade"
    bl_label = "Sun Shade Analysis"
    bl_order = 0

    def draw_header(self, context):
        self.layout.label(icon='LIGHT_SUN')

    def draw(self, context):
        layout = self.layout
        info = vi_suite_info()
        box = layout.box()

        if not info.get("found") or not info.get("enabled"):
            wrapped(box, context, "To operate, you must have VI-Suite installed and turned on.", icon='ERROR')
            if info.get("found"):
                wrapped(box, context, "VI-Suite {} is installed but turned off.".format(info["version"]), icon='INFO')
            return

        build = " ({})".format(info["build"]) if info["build"] else ""
        box.label(text="VI-Suite {}{}".format(info["version"], build), icon='CHECKMARK')
        wrapped(layout, context, "Tip: Ctrl+click a section header to open it and close the others.",
                icon='MOUSE_LMB')
        if not info["patched"]:
            wrapped(box, context, "Unpatched build: material-slot fixes missing", icon='ERROR')
        if not bpy.data.filepath:
            wrapped(box, context, "Save the .blend file before running", icon='INFO')


class SSA_PT_geometry(SSA_PT_base, bpy.types.Panel):
    bl_label = "Step 1: Prepare Shadow Casting Geometry"
    bl_order = 1

    def draw_body(self, context, layout, s):
        scene = context.scene
        box = layout.box()
        wrapped(box, context, "Uses everything visible right now, including the ground (it casts shadows too).",
                icon='INFO', inset=80)
        box.label(text="Visible objects: {:,}".format(visible_source_count(context, s)))
        npc = visible_point_clouds(context)
        if npc:
            box.label(text="Point clouds: {:,} (converted to a mesh)".format(npc), icon='POINTCLOUD_DATA')
        layout.prop(s, "join_casters")
        if npc or s.get("prep_has_points"):
            layout.prop(s, "point_radius")
        exists = bool(caster_objects(scene))
        layout.operator("ssa.prepare", icon='MESH_DATA',
                        text="Rebuild Casting Geometry" if exists else "Build Casting Geometry")

        if any(o.get("ssa_role") != "result" for o in ssa_objects(scene)):
            layout.operator("ssa.clear", icon='TRASH')

        if exists and "prep_info" in s:
            wrapped(layout, context, s["prep_info"], icon='INFO')


class SSA_PT_sensor(SSA_PT_base, bpy.types.Panel):
    bl_label = "Step 2: Prepare Sensor Geometry"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 2

    def draw_body(self, context, layout, s):
        box = layout.box()
        wrapped(box, context, "Uses everything visible right now. Show only the ground, then build.",
                icon='INFO', inset=80)
        box.label(text="Visible objects: {:,}".format(visible_source_count(context, s)))
        layout.prop(s, "boundary")
        layout.prop(s, "grid_size")
        layout.prop(s, "sample_height")
        sensor = role_object(context.scene, "sensor")
        layout.operator("ssa.build_sensor", icon='MESH_GRID',
                        text="Rebuild Sensor Geometry" if sensor else "Build Sensor Geometry")

        if sensor:
            g = sensor.get("ssa_grid", {})
            srcs = list(sensor.get("ssa_sources", []))
            wrapped(layout, context, "{:,} cells at {:g} units on {} object{}".format(
                len(sensor.data.polygons), g.get("size", 0), len(srcs), "" if len(srcs) == 1 else "s"), icon='INFO')


class SSA_PT_period(SSA_PT_base, bpy.types.Panel):
    bl_label = "Step 3: Location and Time Period"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 3

    def draw_body(self, context, layout, s):
        scene = context.scene
        sl = scene_latlon(scene)

        if sl:
            layout.prop(s, "use_scene_location")

        if sl and s.use_scene_location:
            wrapped(layout, context, "{:.4f}, {:.4f}  (from {})".format(sl[0], sl[1], sl[2]), icon='WORLD')
        else:
            if not sl:
                layout.label(text="No scene geolocation found", icon='INFO')
            row = layout.row(align=True)
            row.prop(s, "latitude")
            row.prop(s, "longitude")
            if sl:
                layout.operator("ssa.read_location", icon='IMPORT')

        layout.separator()
        layout.prop(s, "period", text="")

        if s.period == "RANGE":
            row = layout.row(align=True)
            row.prop(s, "start_month")
            row.prop(s, "start_day", text="")
            row = layout.row(align=True)
            row.prop(s, "end_month")
            row.prop(s, "end_day", text="")
        else:
            d = period_dates(s, scene)[0]
            layout.label(text="{}: {}".format(PERIOD_LABELS[s.period], d.strftime("%B %d, %Y")), icon='TIME')

        layout.prop(s, "use_hours")

        if s.use_hours:
            row = layout.row(align=True)
            row.prop(s, "start_hour")
            row.prop(s, "end_hour")
            wrapped(layout, context, "Hours are local standard time (no daylight saving)")

        layout.prop(s, "steps_per_hour")


class SSA_PT_run(SSA_PT_base, bpy.types.Panel):
    bl_label = "Step 4: Run Analysis"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 4

    def draw_body(self, context, layout, s):
        scene = context.scene
        sensor = role_object(scene, "sensor")
        up, days, hpd, total = sun_samples(s, scene)
        col = layout.column(align=True)
        col.label(text="{:,} time steps over {:,} day{}".format(total, days, "" if days == 1 else "s"))
        col.label(text="{:,} with the sun up · {:.2f} h possible sun/day".format(up, hpd))

        if sensor:
            est = len(sensor.data.polygons) * up * SECONDS_PER_RAY
            col.label(text="Estimated run time: {}".format(
                "under a minute" if est < 60 else "about {:.0f} min".format(est / 60)), icon='TIME')

        col = layout.column()
        col.scale_y = 1.4
        col.enabled = bool(sensor and caster_objects(scene) and bpy.data.filepath)
        col.operator("ssa.run", icon='LIGHT_SUN')


class SSA_PT_results(SSA_PT_base, bpy.types.Panel):
    bl_label = "Step 5: View Results"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 5
    needs_vi = False

    def draw_body(self, context, layout, s):
        ob = active_result(context)
        layout.prop(s, "breaks")
        breaks = parse_breaks(s.breaks)

        if breaks is None:
            wrapped(layout, context, "Use numbers separated by commas, e.g. 4, 6, 8", icon='ERROR')
            return

        labels = class_labels(breaks)
        areas = list(ob.get("ssa_areas", [])) if ob else []
        total = sum(areas) or 1.0

        if ob:
            wrapped(layout, context, ob.name, icon='OUTLINER_OB_MESH')

        col = layout.column(align=True)
        for i, lab in enumerate(labels):
            row = col.row(align=True)
            row.prop(s, "colour_{}".format(i), text="")
            row.label(text=lab)
            if i < len(areas):
                row.label(text="{} · {:.0f}%".format(fmt_area(areas[i]), 100 * areas[i] / total))

        layout.operator("ssa.reset_colours", icon='COLOR')

        if not ob:
            layout.label(text="Run the analysis to see results", icon='INFO')

        layout.prop(s, "display_offset")


class SSA_PT_outlines(SSA_PT_base, bpy.types.Panel):
    bl_label = "Outlines"
    bl_order = 6
    bl_options = {'DEFAULT_CLOSED'}
    needs_vi = False

    def draw_body(self, context, layout, s):
        layout.prop(s, "outline_detail")
        layout.prop(s, "outline_width")
        layout.prop(s, "outline_colour")
        layout.prop(s, "outline_lift")
        layout.prop(s, "outline_in_front")
        exists = role_object(context.scene, "outline") is not None
        layout.operator("ssa.outlines", icon='OUTLINER_OB_GREASEPENCIL',
                        text="Rebuild Outlines" if exists else "Create Outlines")


class SSA_PT_export(SSA_PT_base, bpy.types.Panel):
    bl_label = "Export"
    bl_order = 7
    bl_options = {'DEFAULT_CLOSED'}
    needs_vi = False

    def draw_body(self, context, layout, s):
        crs = scene_crs(context.scene)
        ob = active_result(context)

        if crs:
            wrapped(layout, context, "CRS {}  offset {:.1f}, {:.1f}".format(crs[0] or "?", crs[1], crs[2]),
                    icon='WORLD')
        else:
            wrapped(layout, context, "No BlenderGIS georeference found", icon='ERROR')

        layout.prop(s, "tif_content", text="")
        if ob:
            wrapped(layout, context, "From: " + ob.name, icon='OUTLINER_OB_MESH')
        row = layout.row()
        row.enabled = ob is not None
        row.operator("ssa.export_tif", icon='EXPORT')


class SSA_PT_viewer(SSA_PT_base, bpy.types.Panel):
    bl_label = "Results Information"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 8
    needs_vi = False

    def draw_body(self, context, layout, s):
        ob = context.active_object
        latest = False

        if ob is None or ob.get("ssa_role") != "result" or "ssa_run" not in ob:
            ob = active_result(context)
            latest = True

        if ob is None or "ssa_run" not in ob:
            wrapped(layout, context, "No results yet. Run the analysis first.", icon='INFO')
            return

        if latest:
            wrapped(layout, context, "Showing the latest result. Select another in the Outliner "
                    "(Sun Shade Analysis › Results) to see its details.", icon='INFO')

        r = ob["ssa_run"]
        hours = "Full day (00:00–24:00)" if (r["start_hour"], r["end_hour"]) == (0, 23) else \
            "{:02d}:00–{:02d}:00 standard time".format(r["start_hour"], r["end_hour"] + 1)

        def section(title, icon, rows):
            box = layout.box()
            box.label(text=title, icon=icon)
            col = box.column(align=True)
            for k, v in rows:
                row = col.row()
                row.label(text=k)
                row.label(text=str(v))

        wrapped(layout, context, ob.name, icon='OUTLINER_OB_MESH')
        section("Period", 'TIME', [
            ("Type", r["period_type"]), ("Dates", r["period"]), ("Days", r["days"]), ("Hours", hours),
            ("Steps per hour", r["steps_per_hour"]),
            ("Time steps", "{:,} ({:,} sun up)".format(r["time_steps"], r["sun_up_steps"])),
            ("Possible sun", "{:.2f} h/day".format(r["hpd"]))])
        section("Location", 'WORLD', [
            ("Latitude", "{:.4f}".format(r["lat"])), ("Longitude", "{:.4f}".format(r["lon"])),
            ("Source", r["location_source"])])
        section("Sensor", 'MESH_GRID', [
            ("Draped on", (r.get("sensor_on") or r.get("terrain") or "—")[:60]),
            ("Boundary", r["boundary"] or "none"),
            ("Grid size", "{:g}".format(r["grid_size"])), ("Sample height", "{:g}".format(r["sample_height"])),
            ("Cells", "{:,}".format(r["cells"])), ("Shadow caster faces", "{:,}".format(r["caster_faces"]))])
        section("Sun Hours per Day", 'LIGHT_SUN', [
            ("Minimum", "{:.2f}".format(r["min"])), ("Mean", "{:.2f}".format(r["mean"])),
            ("Maximum", "{:.2f}".format(r["max"]))])

        breaks = parse_breaks(context.scene.ssa.breaks) or []
        areas = list(ob.get("ssa_areas", []))
        total = sum(areas) or 1.0
        section("Area by Class", 'COLOR', [(lab, "{} · {:.0f}%".format(fmt_area(a), 100 * a / total))
                                           for lab, a in zip(class_labels(breaks), areas)] +
                [("Total", fmt_area(sum(areas)))])
        section("Run", 'INFO', [
            ("Created", r["created"]), ("Duration", "{:.0f} s".format(r["seconds"])),
            ("VI-Suite passes", r["passes"]), ("VI-Suite", r["vi_suite"]), ("File", r["blend"])])


# ----------------------------------------------------------------------------
# Registration
# ----------------------------------------------------------------------------

classes = (SSA_Settings, SSA_OT_prepare, SSA_OT_clear, SSA_OT_build_sensor, SSA_OT_read_location,
           SSA_OT_reset_colours, SSA_OT_run, SSA_OT_outlines, SSA_OT_export_tif,
           SSA_PT_main, SSA_PT_geometry, SSA_PT_sensor, SSA_PT_period, SSA_PT_run, SSA_PT_results,
           SSA_PT_outlines, SSA_PT_export, SSA_PT_viewer)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.ssa = PointerProperty(type=SSA_Settings)


def unregister():
    del bpy.types.Scene.ssa
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
