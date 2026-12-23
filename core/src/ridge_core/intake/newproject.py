"""Creating a new Ridge project from a DEM and GIS layers.

``ProjectBuilder`` does the whole job from plain data (paths, numbers, shapely geometries):
choose the local origin, build the survey terrain in its accuracy zones, import context
layers, place plants, record the first fingerprints and save. Ridge for QGIS reads its
layers into that plain data on the main thread and then runs this in a background task;
a script, a test or (later) Ridge for Blender can run it the same way. Before 0.8 this
lived in the QGIS plugin, against the rule that logic belongs in Ridge Core.

params: an object with name, path, dem_path, extent (xmin, ymin, xmax, ymax in the CRS),
  tile_size, tolerance, survey_date, species_field, zoned, property_buffer, zone_tolerances
  and vertical_datum (Ridge for QGIS's NewProjectParams).
inputs: {"epsg", "unit" (LengthUnit), "context": [(name, source, geometries, records, schema)],
  "plants": (geometries, records, schema) or None, "property_name", "area_name"}.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely

from .. import plants, survey, zones
from ..project import RidgeProject
from ..refresh import refresh
from ..sampling import GradeSampler
from . import context

NEW_PROJECT_MODE = "draft"  # the Terrain Mode a new project starts in (0.38, Fen 261208)


class ProjectBuilder:
    """Builds and saves one new project (see the module docstring)."""

    def __init__(self, params, inputs: dict, log=print):
        self.params, self.inputs, self.log = params, inputs, log

    def build(self, progress=None) -> str:
        """Build the IFC and save it at params.path. progress: fn(percent, text). Returns the path."""
        p, inputs = self.params, self.inputs
        progress = progress or (lambda *a: None)
        progress(2, "Reading DEM")
        if p.tolerance > 0 and survey._delatin() is None:
            raise RuntimeError(
                "Terrain simplification (pydelatin) is not installed, so the terrain would be stored at full "
                "resolution (about 25 times larger). Click 'Install Ridge dependencies' in the Ridge panel and "
                "restart QGIS, or set the terrain tolerance to 0 to deliberately keep full resolution."
            )
        reader = survey.DemReader(p.dem_path)
        c, r, w, h = reader.window_for(p.extent)
        mid = reader.read(c + w // 2 - 25, r + h // 2 - 25, 50, 50)
        cx, cy = (p.extent[0] + p.extent[2]) / 2, (p.extent[1] + p.extent[3]) / 2
        origin = (round(cx, -1), round(cy, -1), round(float(np.nanmedian(mid)), -1))
        proj = RidgeProject.create(
            p.name,
            inputs["epsg"],
            *origin,
            tile_size=p.tile_size,
            unit=inputs["unit"],
            vertical_datum=getattr(p, "vertical_datum", "") or None,
        )
        proj.path = Path(p.path)  # lets the DEM be referenced by relative path
        # a new project starts in Draft (0.38, Fen 261208: "Can the Terrain be set to Draft by default"); a
        # project that never chose a mode stays as it was, Exact
        from .. import terrain_display

        terrain_display.set_terrain_mode(proj, NEW_PROJECT_MODE)
        self._set_up_zones(proj, origin)
        terrain_display.new_project_meshes(proj)  # (0.87.0: Quality TIN, never a grid, unless my defaults say)
        stats = survey.build_existing(
            proj,
            p.dem_path,
            p.extent,
            p.tile_size,
            p.tolerance,
            survey_date=p.survey_date or None,
            progress=lambda pct, text: progress(5 + 0.55 * pct, text),
        )
        full = 2 * stats["cells"]
        self.log(
            f"terrain: {stats['tiles']} tiles, {stats['triangles']:,} triangles "
            f"({100 * stats['triangles'] / max(full, 1):.1f}% of {full:,} at full resolution; "
            f"within {p.tolerance:g} of the DEM)"
        )
        if stats["full_tiles"]:
            reasons = "; ".join(f"{n} x {r}" for r, n in stats["fallback_reasons"].items())
            self.log(f"terrain: {stats['full_tiles']} of {stats['tiles']} tiles kept at full resolution ({reasons})")
        grade = GradeSampler(proj)
        progress(62, "Importing context layers")
        for name, source, geoms, recs, schema in inputs["context"]:
            context.import_layer(proj, geoms, recs, name, schema, source=source, grade=grade)
            self.log(f"context {name}: {len(geoms)} features")
        if inputs["plants"] is not None:
            progress(70, "Placing plants")
            geoms, recs, _ = inputs["plants"]
            types = {}
            for i, (g, r) in enumerate(zip(geoms, recs)):
                sp = str(r.get(p.species_field) or "Unknown")
                types.setdefault(sp, plants.add_species(proj, sp))
                for pt in getattr(g, "geoms", [g]):
                    plants.add_plant(proj, types[sp], pt.x, pt.y, grade, fid=i)
            self.log(f"plants: {len(geoms)} of {len(types)} species")
        progress(74, "Recording grading state")
        refresh(proj)  # records grading fingerprints; nothing to regrade yet
        progress(75, "Saving IFC")
        # 0.105.26 (Fen 261222: "you'll be saving the dem used in the Ridge Files folder from now on right?"): a new
        # project has its DEM beside it from its first file on (a Save kept it only from the next one)
        try:
            from .. import sources

            proj.path = Path(p.path)
            said = sources.keep_dem(proj)
            if said:
                self.log(said)
        except Exception as e:  # noqa: BLE001 (never in the way of making the project: said)
            self.log(f"The DEM could not be copied into the project's folder ({e}); Collect files does it later")
        # 0.105.30 (Fen 261223: "the project was made fresh in QGIS, why wasnt it assigned then?"): its latitude and
        # longitude from its first file on (they were written only by a later Save in QGIS)
        if not proj.keep_latlon():
            self.log("The site's latitude and longitude could not be worked out here; QGIS writes them at its Save")
        proj.save(p.path)
        return p.path

    def _set_up_zones(self, proj, origin):
        """Accuracy zones for a new project, from the chosen outlines. Says so clearly when zones
        were asked for and there is no outline, rather than quietly tiling everything."""
        p, inputs = self.params, self.inputs
        tolerances = {"project": p.tolerance, **(p.zone_tolerances or {})}
        if not getattr(p, "zoned", True):
            zones.set_zones(proj, all_fine=True, tolerances=tolerances)
            return

        def geoms(name):
            return next((g for n, _s, g, _r, _sc in inputs.get("context", []) if n == name), [])

        prop = area = None
        if inputs.get("property_name"):
            prop = zones.outline_from_geometries(
                geoms(inputs["property_name"]), origin, inputs["property_name"], proj.map_scale
            )
        else:
            prop = self._property_from_layers(proj)
        if inputs.get("area_name"):
            area = zones.outline_from_geometries(
                geoms(inputs["area_name"]), origin, inputs["area_name"], proj.map_scale
            )
        if prop is None and area is None:
            raise zones.NoPropertyOutline(
                "Zoned terrain needs the property boundary: choose its layer in the New project dialog "
                "(polygons or closed lines), or untick Zoned terrain to keep everything at survey accuracy."
            )
        zones.set_zones(
            proj, property=prop, project_area=area, tolerances=tolerances, buffer=p.property_buffer, all_fine=False
        )

    def _property_from_layers(self, proj):
        """The property boundary (local) from a context layer named like 'property' or 'boundary'."""
        for name, _source, geoms, _recs, _schema in self.inputs.get("context", []):
            if "property" in name.lower() or "boundary" in name.lower():
                polys = [g for g in geoms if g is not None and g.geom_type in ("Polygon", "MultiPolygon")]
                if polys:
                    return shapely.transform(
                        shapely.union_all(polys).buffer(0),
                        lambda c: np.column_stack(proj.to_local_xy(c[:, 0], c[:, 1])),
                    )
        return None
