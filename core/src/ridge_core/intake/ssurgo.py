"""Reading a soil survey (0.27, Fen 261204): USDA SSURGO as the states publish it, a File
Geodatabase (`gSSURGO_XX.gdb`). For the site's area this gives, for each map unit that reaches it,
what ridge_core.soils keeps: its outline, its main component (the one covering the most of the map
unit; the others by name and share), that component's horizons, and the map unit's depths to water
and to bedrock or a restrictive layer.

The tables read (all joined by keys): MUPOLYGON (outlines, MUKEY) → mapunit (muname, musym) →
component (compname, comppct_r) → chorizon (hzname, hzdept_r, hzdepb_r, sand, clay, organic
matter, ksat) → chtexturegrp (texdesc, the representative one); muaggatt (wtdepannmin,
wtdepaprjunmin, brockdepmin); corestrictions (reskind, resdept_r). Depths are centimeters there
and become project units here.

Reads through GDAL: `osgeo.ogr` where there is one (QGIS), else pyogrio (the tests, the command
line). Needs pyproj: not shipped to Blender (soils are brought in from QGIS)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely

from .. import soils

POLYGONS = "MUPOLYGON"


class SurveyError(ValueError):
    """Something a person can fix (not a soil survey, the site outside the survey …)."""


class _Gdb:
    """A geodatabase's tables as lists of dicts, through whichever GDAL binding is here."""

    def __init__(self, path):
        self.path = str(path)
        try:
            from osgeo import gdal, ogr

            gdal.UseExceptions()
            self.ds = ogr.Open(self.path)
            if self.ds is None:
                raise SurveyError(f"{Path(self.path).name} could not be opened as a geodatabase")
            self.names = {self.ds.GetLayer(i).GetName() for i in range(self.ds.GetLayerCount())}
        except ImportError:
            import pyogrio

            self.ds = None
            self.names = {n for n, _g in pyogrio.list_layers(self.path)}

    def crs_wkt(self, layer) -> str:
        if self.ds is not None:
            return self.ds.GetLayerByName(layer).GetSpatialRef().ExportToWkt()
        import pyogrio

        return pyogrio.read_info(self.path, layer=layer)["crs"]

    def rows(self, layer, where=None, bbox=None, geometry=False) -> list:
        if self.ds is not None:
            lyr = self.ds.GetLayerByName(layer)
            lyr.SetAttributeFilter(where)
            if bbox is not None:
                lyr.SetSpatialFilterRect(*bbox)
            out = []
            for f in lyr:
                r = f.items()
                if geometry:
                    g = f.GetGeometryRef()
                    r["geometry"] = shapely.from_wkb(bytes(g.ExportToWkb())) if g is not None else None
                out.append(r)
            lyr.SetAttributeFilter(None)
            lyr.SetSpatialFilter(None)
            return out
        from pyogrio.raw import read

        meta, _fids, geom, fields = read(self.path, layer=layer, where=where, bbox=bbox, read_geometry=geometry)
        names = list(meta["fields"])
        n = len(fields[0]) if len(fields) else 0
        out = [{k: _plain(col[i]) for k, col in zip(names, fields)} for i in range(n)]
        if geometry:
            for r, g in zip(out, shapely.from_wkb(geom)):
                r["geometry"] = g
        return out


def _plain(v):
    """A table value as plain Python (None for a missing number)."""
    if v is None:
        return None
    if isinstance(v, (float, np.floating)):
        return None if np.isnan(v) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    return v


def _get(row, key):
    """A column by name, whatever its capitals (MUKEY in the polygons, mukey in the tables)."""
    for k in (key, key.upper(), key.lower()):
        if k in row:
            return row[k]
    return None


def _in(keys) -> str:
    return ", ".join("'" + str(k).replace("'", "") + "'" for k in keys)


def site_area(project, margin: float = 0.0):
    """The site as a box (local): all of the project's terrain, out to the DEM's edge (Fen 261205:
    not the project area alone), a margin round it."""
    whole = soils.site_extent(project)
    if whole is None or whole.is_empty:
        raise SurveyError("The project has no terrain yet: soils are brought in over its terrain")
    return shapely.box(*whole.buffer(margin).bounds)


def read(path, project, area=None) -> list:
    """The survey over the site: [{"key", "symbol", "name", "area" (shapely, local, clipped to the
    site), "column" (soils.Column)}], one a map unit, the biggest first."""
    import pyproj

    gdb = _Gdb(path)
    need = {POLYGONS, "mapunit", "component", "chorizon"}
    if not need <= gdb.names:
        raise SurveyError(
            f"{Path(str(path)).name} is not a SSURGO geodatabase (it has no {', '.join(sorted(need - gdb.names))} "
            "table): download the state's gSSURGO .gdb from the USDA's Geospatial Data Gateway"
        )
    area = area if area is not None else site_area(project)
    theirs = pyproj.CRS.from_user_input(gdb.crs_wkt(POLYGONS))
    there = pyproj.Transformer.from_crs(project.epsg, theirs, always_xy=True)
    back = pyproj.Transformer.from_crs(theirs, project.epsg, always_xy=True)
    on_map = shapely.segmentize(project.geom_to_map(area), max(area.length / 200.0, 1.0))
    in_survey = shapely.transform(on_map, lambda c: np.column_stack(there.transform(c[:, 0], c[:, 1])))
    by_key = {}
    for r in gdb.rows(POLYGONS, bbox=in_survey.bounds, geometry=True):
        g = r.get("geometry")
        if g is None or g.is_empty or not g.intersects(in_survey):
            continue
        g = shapely.transform(g, lambda c: np.column_stack(back.transform(c[:, 0], c[:, 1])))
        g = shapely.intersection(shapely.make_valid(project.geom_to_local(shapely.force_2d(g))), area)
        if not g.is_empty and g.area > 0:
            by_key.setdefault(str(_get(r, "mukey")), []).append(g)
    if not by_key:
        raise SurveyError(f"{Path(str(path)).name} has no soil map units over this site: is it the right state's?")
    keys = _in(by_key)
    units = {str(_get(r, "mukey")): r for r in gdb.rows("mapunit", where=f"mukey IN ({keys})")}
    agg = {}
    if "muaggatt" in gdb.names:
        agg = {str(_get(r, "mukey")): r for r in gdb.rows("muaggatt", where=f"mukey IN ({keys})")}
    comps = {}
    for r in gdb.rows("component", where=f"mukey IN ({keys})"):
        comps.setdefault(str(_get(r, "mukey")), []).append(r)
    out = []
    for key, parts in by_key.items():
        polys = [p for g in parts for p in shapely.get_parts(g) if p.geom_type == "Polygon"]
        if not polys:
            continue
        mu = units.get(key, {})
        ranked = sorted(comps.get(key, []), key=lambda c: -(_get(c, "comppct_r") or 0))
        col = soils.Column(str(_get(mu, "muname") or f"Map unit {key}"))
        if ranked:
            main = ranked[0]
            col.component = str(_get(main, "compname") or "")
            col.share = _get(main, "comppct_r")
            col.others = ", ".join(f"{_get(c, 'compname')} {(_get(c, 'comppct_r') or 0):.0f}%" for c in ranked[1:])
            cokey = _get(main, "cokey")
            hz = sorted(gdb.rows("chorizon", where=f"cokey = '{cokey}'"), key=lambda h: _get(h, "hzdept_r") or 0)
            tex = {}
            if hz and "chtexturegrp" in gdb.names:
                for t in gdb.rows("chtexturegrp", where=f"chkey IN ({_in(_get(h, 'chkey') for h in hz)})"):
                    if str(_get(t, "rvindicator")).lower() == "yes" or _get(t, "chkey") not in tex:
                        tex[_get(t, "chkey")] = str(_get(t, "texdesc") or "")
            for h in hz:
                top, bottom = _get(h, "hzdept_r"), _get(h, "hzdepb_r")
                if top is None or bottom is None or bottom <= top:
                    continue
                col.horizons.append(soils.Horizon(
                    str(_get(h, "hzname") or "?"), soils.from_cm(project, top), soils.from_cm(project, bottom),
                    tex.get(_get(h, "chkey"), "").lower(), _get(h, "sandtotal_r"), _get(h, "claytotal_r"),
                    _get(h, "om_r"), _get(h, "ksat_r")))  # fmt: skip
            if "corestrictions" in gdb.names:
                res = [r for r in gdb.rows("corestrictions", where=f"cokey = '{cokey}'")
                       if _get(r, "resdept_r") is not None]  # fmt: skip
                if res:
                    first = min(res, key=lambda r: _get(r, "resdept_r"))
                    col.rock = soils.from_cm(project, _get(first, "resdept_r"))
                    col.rock_kind = str(_get(first, "reskind") or "Restrictive layer")
        a = agg.get(key, {})
        col.water = soils.from_cm(project, _get(a, "wtdepannmin"))
        col.water_spring = soils.from_cm(project, _get(a, "wtdepaprjunmin"))
        rock = soils.from_cm(project, _get(a, "brockdepmin"))
        if rock is not None and (col.rock is None or rock < col.rock):
            col.rock, col.rock_kind = rock, "Bedrock"
        out.append({"key": key, "symbol": str(_get(mu, "musym") or ""), "name": col.name,
                    "area": shapely.MultiPolygon(polys) if len(polys) > 1 else polys[0], "column": col})  # fmt: skip
    return sorted(out, key=lambda u: -u["area"].area)


def bring_in(project, path, area=None) -> dict:
    """Read the survey over the site into the project (the survey's units there before are
    replaced; test pits stay). Returns {"units", "replaced", "names", "source"}."""
    found = read(path, project, area)
    replaced = soils.remove_survey(project)
    source = Path(str(path)).stem
    for u in found:
        soils.add_unit(project, u["name"], u["area"], u["column"], u["key"], u["symbol"], source)
    return {"units": len(found), "replaced": replaced, "names": [u["name"] for u in found], "source": source}
