"""Terrain analyses in Blender: the area and baseline taken from selected objects, and after a
run, one solid per elevation band and kind ("Cut 1044–1045", "Fill 1044–1045"), in place in
a collection "Terrain analysis: <name>" inside Terrain + Grading, so the volumes can be checked
location by location (RDG request 0.6.7). Each solid carries its volume.
"""

from __future__ import annotations

import bpy
import numpy as np
import shapely

from . import view
from .ridge_core.analysis import AnalysisDefinition, cut_fill_thickness
from .ridge_core.naming import Names

KIND = "analysis_solid"
VOLUME = "ridge_volume"  # project units cubed
VOLUME_TEXT = "ridge_volume_display"


def collection_for(definition: AnalysisDefinition, create=True):
    role = f"analysis:{definition.guid}"
    col = view.collection(role)
    if col is None and create:
        col = bpy.data.collections.new(Names.analysis(definition.name))
        col[view.ROLE] = role
        parent = view.collection("group:terrain")
        if parent is not None:
            parent.children.link(col)
    if col is not None and col.name != Names.analysis(definition.name):
        col.name = Names.analysis(definition.name)
    return col


def layer_collection(definition):
    col = collection_for(definition, create=False)

    def find(lc):
        if lc.collection == col:
            return lc
        for c in lc.children:
            r = find(c)
            if r is not None:
                return r
        return None

    return find(bpy.context.view_layer.layer_collection) if col is not None else None


def remove_collection(definition):
    col = collection_for(definition, create=False)
    if col is None:
        return
    clear(definition)
    bpy.data.collections.remove(col)


def _empty_out(col) -> None:
    for child in list(col.children):
        _empty_out(child)
        bpy.data.collections.remove(child)
    for obj in list(col.objects):
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.meshes.remove(data)


def clear(definition) -> None:
    """The solids of an analysis taken away (its collection kept: its eye is the panel's)."""
    col = collection_for(definition, create=False)
    if col is not None:
        _empty_out(col)
    BUILT.pop(definition.guid, None)


def part(col, name):
    """A run's set of solids, a collection inside the analysis's: By elevation, By section interval."""
    sub = next((c for c in col.children if c.get("ridge_part") == name), None)
    if sub is None:
        sub = bpy.data.collections.new(name)
        sub["ridge_part"] = name
        col.children.link(sub)
    return sub


def solids(definition, which=Names.BY_BAND) -> list:
    """The solids of one set (Names.BY_BAND or Names.BY_INTERVAL)."""
    col = collection_for(definition, create=False)
    sub = next((c for c in col.children if c.get("ridge_part") == which), None) if col is not None else None
    return list(sub.objects) if sub is not None else []


BUILT = {}  # analysis id: the result its solids show, so a rebuild redraws only what changed


def sync(session) -> None:
    """Each analysis's solids show the active design state's own result (Fen 261201: "analysis
    should be state dependent too"), rebuilt when the result changed (a Refresh runs it again),
    none when it hasn't been run in this state; all hidden while Cut and Fill by Elevation is off."""
    for d in AnalysisDefinition.all(session.project):
        res = session.analyses.analysis_result(d.guid)
        if res is None:
            if BUILT.get(d.guid) is not None or collection_for(d, create=False) is not None:
                clear(d)
            continue
        if BUILT.get(d.guid) is not res:
            BandSolids(session, res).build()
    show_all(session)


def show_all(session) -> None:
    """Cut and Fill by Elevation's own switch (0.34, Fen 261207: "When I turn off cut and fill by elevation ... the
    actual objects don't turn off ... refreshing if its turned off should never turn it back on"): every analysis's
    collection switched off in the viewport while it is off. (Each analysis's eye is its own, in the view layer:
    both must be on for its solids to show.)"""
    on = bool(getattr(getattr(session, "analyses", None), "analyses_on", True))
    for d in AnalysisDefinition.all(session.project):
        col = collection_for(d, create=False)
        if col is not None and col.hide_viewport == on:
            col.hide_viewport = not on
            col.hide_render = not on


class BandSolids:
    """Solids of each band's cut and fill: every DEM cell's column, clipped to the band."""

    def __init__(self, session, result):
        self.s = session
        self.r = result
        self.scale = session.scale
        self.oh = session.project.origin[2]

    def build(self) -> list:
        """By elevation: one Cut and one Fill solid per band; By section interval (0.19.2, Fen 261201):
        one Cut and one Fill solid per interval between two sections, all bands. Each carries its
        volume. Returns the band solids."""
        clear(self.r.definition)
        col = part(collection_for(self.r.definition), Names.BY_BAND)
        BUILT[self.r.definition.guid] = self.r
        surf, bands = self.r.surfaces, self.r.bands
        xy, jj, ii = surf.cell_centres()
        zf, zr = surf.zf[jj, ii], surf.zr[jj, ii]
        cut, fill = cut_fill_thickness(bands, zf, zr)
        lower = np.minimum(zf, zr)
        conv, unit = self.r.convert(self.s.project)
        out = []
        for k in range(len(bands)):
            for kind, thick in (("Cut", cut[:, k]), ("Fill", fill[:, k])):
                sel = thick > 1e-9
                if not sel.any():
                    continue
                bottom = np.maximum(lower[sel], bands.low[k])
                obj = self._prisms(Names.band_solid(kind, bands.label(k)), xy[sel], bottom, bottom + thick[sel], kind)
                vol = float(thick[sel].sum() * surf.cell_area)
                obj[VOLUME] = vol
                obj[VOLUME_TEXT] = f"{conv(vol):,.2f} {unit}"
                obj["ridge_band"] = bands.label(k)
                col.objects.link(obj)
                out.append(obj)
        self._intervals(xy, cut.sum(axis=1), fill.sum(axis=1), zf, zr, conv, unit)
        return out

    def _intervals(self, xy, cut, fill, zf, zr, conv, unit) -> list:
        from .ridge_core.analysis import cell_intervals
        from .ridge_core.report import station

        col = part(collection_for(self.r.definition), Names.BY_INTERVAL)
        st, k = cell_intervals(self.r)
        out = []
        for i in range(max(len(st) - 1, 0)):
            here = k == i
            for kind, thick, bottom in (("Cut", cut, zf), ("Fill", fill, zr)):  # (from the lower ground up)
                sel = here & (thick > 1e-9)
                if not sel.any():
                    continue
                name = Names.interval_solid(kind, station(st[i]), station(st[i + 1]))
                obj = self._prisms(name, xy[sel], bottom[sel], bottom[sel] + thick[sel], kind)
                vol = float(thick[sel].sum() * self.r.surfaces.cell_area)
                obj[VOLUME] = vol
                obj[VOLUME_TEXT] = f"{conv(vol):,.2f} {unit}"
                obj["ridge_interval"] = f"{station(st[i])}–{station(st[i + 1])}"
                col.objects.link(obj)
                out.append(obj)
        return out

    def _prisms(self, name, xy, bottom, top, kind):
        """One mesh of boxes (8 vertices, 6 faces each), in Blender units, Z true elevation."""
        n = len(xy)
        hx, hy = abs(self.r.surfaces.dx) / 2, abs(self.r.surfaces.dy) / 2
        corners = np.array([[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]])
        v = np.empty((n, 8, 3))
        v[:, :4, :2] = xy[:, None, :] + corners[None]
        v[:, 4:, :2] = v[:, :4, :2]
        v[:, :4, 2] = bottom[:, None]  # true elevations already (Blender Z is true elevation)
        v[:, 4:, 2] = top[:, None]
        v *= self.scale
        quads = np.array([[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
        faces = (np.arange(n)[:, None, None] * 8 + quads[None]).reshape(-1, 4)
        me = bpy.data.meshes.new(name)
        me.vertices.add(n * 8)
        me.vertices.foreach_set("co", v.reshape(-1).astype(np.float32))
        me.loops.add(len(faces) * 4)
        me.loops.foreach_set("vertex_index", faces.reshape(-1).astype(np.int32))
        me.polygons.add(len(faces))
        me.polygons.foreach_set("loop_start", (np.arange(len(faces)) * 4).astype(np.int32))
        me.polygons.foreach_set("loop_total", np.full(len(faces), 4, np.int32))
        me.update()
        me.validate()
        me.shade_flat()  # (0.38: nothing smooth)
        from .display import _translucent
        from .ridge_core import cutfill_colours as cc

        me.materials.append(
            _translucent(
                "Ridge cut" if kind == "Cut" else "Ridge fill",
                (*[c / 255 for c in (cc.CUT_DEEP if kind == "Cut" else cc.FILL_DEEP)], 0.45),
            )
        )
        obj = bpy.data.objects.new(name, me)
        obj[view.KIND] = KIND
        return obj


def selected_geometry(ctx, want: str):
    """The active object's outline in local plan coordinates: "area" (a closed curve or a
    mesh's footprint) or "baseline" (an open curve's points), or None with the reason."""
    obj = ctx.active_object
    if obj is None:
        return None, "Select an object first (a closed curve or a mesh for the area, a curve for the baseline)"
    return object_geometry(obj, want)


def usable(obj, want: str) -> bool:
    """For the Add terrain analysis pickers: curves (and meshes, for the area)."""
    return obj.type == "CURVE" or (want == "area" and obj.type == "MESH")


def object_geometry(obj, want: str):
    """An object's outline ("area") or line ("baseline") in local plan coordinates, or
    (None, why)."""
    from .session import SESSION

    sc = SESSION.scale  # Blender X/Y are local coordinates times the scale
    mw = obj.matrix_world
    if obj.type == "CURVE" and obj.data.splines:
        sp = obj.data.splines[0]
        pts = [mw @ (p.co.xyz if hasattr(p.co, "xyz") else p.co) for p in (sp.bezier_points or sp.points)]
        xy = np.array([(p.x, p.y) for p in pts]) / sc
        if want == "area":
            if len(xy) < 3:
                return None, "The curve needs at least three points"
            return shapely.Polygon(xy).buffer(0), ""
        return shapely.LineString(xy), ""
    if obj.type == "MESH" and want == "area":
        me = obj.data
        polys = []
        for f in me.polygons:
            pts = [mw @ me.vertices[i].co for i in f.vertices]
            polys.append(shapely.Polygon([(p.x / sc, p.y / sc) for p in pts]).buffer(0))
        if not polys:
            return None, "The mesh has no faces"
        return shapely.union_all(polys).buffer(0), ""
    return None, f"A {obj.type.lower()} can't be used as the {want}"


def selected_volumes(ctx, project) -> str:
    """The selected cut and fill solids' volume in the project's units (yd³ in a feet project),
    totalled: "Selected: Cut 1043–1044: 79.35 yd³", or "Selected 3 solids: cut 120.4, fill 76.1 yd³".
    (Fen 261202: Blender's 3D Print Toolbox showed 60.67 with a feet sign: cubic meters.)"""
    if project is None:
        return ""
    from .ridge_core.analysis import volume_units

    picked = [o for o in getattr(ctx, "selected_objects", None) or () if VOLUME in o]
    if not picked:
        return ""
    conv, unit = volume_units(project)
    if len(picked) == 1:
        o = picked[0]
        return f"Selected: {o.name}: {conv(float(o[VOLUME])):,.2f} {unit}"
    cut = sum(float(o[VOLUME]) for o in picked if o.name.startswith("Cut"))
    fill = sum(float(o[VOLUME]) for o in picked if o.name.startswith("Fill"))
    net = conv(fill - cut)
    return f"Selected {len(picked)} solids: cut {conv(cut):,.2f}, fill {conv(fill):,.2f}, net {net:+,.2f} {unit}"
