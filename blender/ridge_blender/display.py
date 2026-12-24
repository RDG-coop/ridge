"""Building the Ridge tree's contents in Blender (the display side of the session).

DisplayMixin.build_view shows the active state: terrain, plants, mesh elements,
Areas and Alignments (one curve object each, a spline per Area or Alignment), context outlines
and point clouds, updating existing objects in place.
The module-level builders below make the Blender data blocks.
"""

from __future__ import annotations

import hashlib

import bpy
import numpy as np

from . import view
from .ridge_core import contours as contours_core
from .ridge_core import grading, merge, plants, states, terrain
from .ridge_core import log as ridge_log
from .ridge_core import objects as ridge_objects
from .ridge_core.naming import Names
from .ridge_core.project import Chunk  # noqa: F401
from .ridge_core.pset_cache import cached_pset
from .view import GUID, KIND, SPECIES


def bonsai_tool():
    """Bonsai's tool module, or None if Bonsai is not available."""
    try:
        import bonsai.tool as tool

        return tool
    except Exception as ridge_error:
        ridge_log.caught(ridge_error, "display.bonsai_tool")
        return None


class DisplayMixin:
    """Builds the Ridge tree's contents (mixed into RidgeBlenderSession)."""

    def build_view(self):
        """Show the active state in the Ridge: <project> tree, updating objects in place. (Drawing
        changes nothing in the model, so each state's terrain is resolved once: terrain.viewing.)"""
        held = self._deleted_by_hand()  # (0.105.47: what was deleted by hand and waits for Refresh)
        self.building_view = True  # (what follows the scene's changes waits: the view is being made)
        # 0.90.0 (Fen 261217: "Edits not refreshed: 80 added" after the view stopped part way): until a view is drawn
        # whole, what Ridge drew and has not taken back yet is not told from what was added: none of it is added
        self.view_incomplete = True
        try:
            with terrain.viewing():
                out = self._build_view()
            self.view_incomplete = False
        finally:
            self.building_view = False
        self.view_drawn()  # (what it was drawn from: a Refresh that changes nothing leaves it alone)
        view.entourage_labels(bool(getattr(bpy.context.scene, "ridge_objects_labels", False)))  # (0.58.0)
        from . import deleted_view

        deleted_view.note(self)  # (0.105.39: what stands for a list's item, as Ridge has just drawn it)
        self._keep_deleted(held)
        self.view_of = (self.sid, self.phase_id())
        return out

    def _deleted_by_hand(self) -> tuple:
        """(the ids of the elements, [(list's key, item's id)]) whose object was deleted by hand since the view was
        last drawn, in the iteration and phase it was drawn for. 0.105.47 (Fen 261224: "When I have an item in
        entourage, and in Blender delete it from the Collections, it still shows in Ridge ... make sure all items
        that are deleted in Blender or QGIS interface are deleted from Ridge too"; it "stayed after Refresh"): a
        deletion by hand waits for Refresh, and anything that drew the view again before it (the season, an eye, a
        switch) drew the object again and the deletion was forgotten."""
        from . import deleted_view

        try:
            if getattr(self, "project", None) is None or getattr(self, "view_of", None) != (
                self.sid,
                self.phase_id(),
            ):
                return (), (), ()
            objs = bpy.data.objects
            gone = [g for g, name in self.mapping.items() if objs.get(name) is None or objs[name].get(GUID) != g]
            # (one still in the file under another name, moved out of the tree, is not deleted)
            there = view.objects_by_guid()
            lines = []  # (an Area's or an Alignment's object: each its own, known by its id)
            for role in ("areas", "linears"):
                ids = {o.get(GUID) for o in self._line_objects(role)}
                lines += [
                    (role, g) for g, _pts in self.loaded.get(f"bundle:{role}", {}).get("lines", []) if g not in ids
                ]
            items = tuple((k, i) for k, i, _n in deleted_view.deleted(self))
            return tuple(g for g in gone if g not in there), items, tuple(lines)
        except Exception as e:  # never silently, never in the way of the drawing
            ridge_log.caught(e, "reading what was deleted by hand before the view is drawn again")
            return (), (), ()

    def _keep_deleted(self, held) -> None:
        """What was deleted by hand before this drawing is taken out of the view again (and its cut's copies): it
        is still an edit waiting, counted as one and removed from the project at Refresh."""
        from . import deleted_view, section_solid

        guids, items, lines = held
        if not guids and not items and not lines:
            return
        try:
            names = [self.mapping[g] for g in guids if g in self.mapping]
            for role, g in lines:
                name = self.loaded.get(f"bundle:{role}", {}).get("objects", {}).get(g)
                names += [name] if name else []
            if items:
                names += [n for n, item in deleted_view.drawn_now().items() if item in items]
            for o in list(bpy.data.objects):
                if o.get(KIND) == section_solid.COPY and o.get(section_solid.SOURCE) in names:
                    bpy.data.objects.remove(o, do_unlink=True)
            for name in names:
                o = bpy.data.objects.get(name)
                if o is not None:
                    bpy.data.objects.remove(o, do_unlink=True)
            if names:
                ridge_log.note(f"{len(names)} object(s) deleted in the view not drawn again: removed at Refresh")
        except Exception as e:  # never silently
            ridge_log.caught(e, "keeping out of the view what was deleted by hand")

    def _build_view(self):
        from . import section_solid, ui

        ui.changed()
        self._grade = None
        p, sid, sc = self.project, self.sid, self.scale
        oh = p.origin[2]  # Blender Z is true elevation: local + origin height
        cols = view.ensure_tree(p, self.phase_name(), self.state_name())
        existing = view.objects_by_guid()
        keep = set()

        # hardscape (0.12): the terrain is cut out exactly under it, so nothing sits on the ground
        from . import hardscape_view

        try:
            HS_CUT["geom"], HS_CUT["key"] = hardscape_view.footprint_cut(self)
            HS_CUT["tile"] = terrain.tile_size(p)
        except Exception as e:  # never stop the view: the terrain is drawn whole
            ridge_log.caught(e, "the hardscape's outlines")
            HS_CUT["geom"], HS_CUT["key"] = None, ""

        # terrain (derived), in blocks of tiles: an edit rebuilds only the blocks it touches
        tcol = cols["group:terrain"]
        step = contour_interval()
        grid = self._survey_grid()
        cache = merge.cache_dir(p.path)
        views = {kind: terrain.terrain_view(p, sid, kind) for kind in ("FINISHED", "EXISTING")}
        start = views["EXISTING"]
        new_tiles = {e for k, e in views["FINISHED"].items() if not terrain.same(start.get(k), e)}
        has_proposed = bool(new_tiles)
        # cut and fill colours: against the terrain chosen in Grading Analysis (default: see compare)
        from .ridge_core import compare

        against = self.compare_against()
        _fin, _ref, cmp_keys = compare.differing(p, sid, against)
        cmp_keys = {k for k in cmp_keys if terrain.status_of(views["FINISHED"][k]) == "NEW"}
        want = getattr(bpy.context.scene, "ridge_terrain_view", "FINISHED")
        from . import switches

        if not switches.is_on("operations"):
            want = "EXISTING"  # (0.37, Fen 261208: Terrain Operations off shows the ungraded ground)
        show_contours = getattr(bpy.context.scene, "ridge_show_contours", True)
        terrain_on = getattr(bpy.context.scene, "ridge_terrain_on", True)  # Show terrain (0.18.11)
        for kind, part, cpart in (
            ("FINISHED", "terrain:finished", "contours:finished"),
            ("EXISTING", "terrain:existing", "contours:existing"),
        ):
            show = (kind == want) if has_proposed else kind == "EXISTING"
            if not show and not cols[part].objects:
                view.set_collection_visible(part, False)  # built only when shown (e.g. existing while
                view.set_collection_visible(cpart, False)  # proposed exists); hidden until then
                continue
            label = Names.layer(part)
            clabel = Names.layer(cpart)
            from .ridge_core.contours import ContourClasses

            ccols = view.contour_class_collections(cpart, ContourClasses.unit_symbol(p))
            full_view = views[kind]
            disp = self.terrain_display()
            bg = self.background_terrain(cache)
            # Fen 0.9.0: a zone is drawn from the DEM at its precision (a grid, or in Draft triangles too);
            # in Exact, triangles are the stored (IFC) surfaces themselves
            project_grid = bg is not None and (disp["project"]["mode"] == "grid" or disp["project"]["draft"])
            # RDG request 0.8.7: the project area as a DEM grid; graded tiles always show the design
            ifc_view = (
                {k: e for k, e in full_view.items() if terrain.status_of(e) != "EXISTING"}
                if project_grid
                else full_view
            )
            blocks = _blocks(ifc_view)
            wanted = set()
            for bkey, tiles in blocks.items():
                name = f"{label} {bkey[0]},{bkey[1]}"
                graded = kind == "FINISHED" and any(k in cmp_keys for k in tiles)
                depth = (
                    (
                        lambda tiles=tiles: {
                            k: d
                            for k, (_pts, d) in compare.depths(
                                p,
                                sid,
                                against,
                                grid,
                                keys=tiles,
                                threshold=self.cutfill_threshold_value(),
                                on_finished=True,  # a colour per vertex of the mesh drawn (Exact meshes)
                            ).items()
                        }
                    )
                    if graded
                    else None
                )
                extra = (
                    f":{against}:{self.cutfill_threshold_value():.4f}:"
                    + ",".join(str(_ref[k].id()) for k in sorted(tiles) if k in _ref)
                    if graded
                    else ""
                )
                obj = _terrain_object(
                    name, tiles, sc, cols[part], depth, oh, ring=_ring(full_view, tiles), extra_key=extra
                )
                obj[KIND] = "terrain:" + kind.lower()
                view.link_only_to(obj, cols[part])
                wanted.add(obj.name)
                if show and show_contours or cols[cpart].all_objects:
                    for o in _contour_objects(
                        f"{clabel} {bkey[0]},{bkey[1]}",
                        tiles,
                        sc,
                        ccols,
                        step,
                        zoff=oh,
                        grid=grid,
                        cache=cache,
                        session=self,
                    ):
                        wanted.add(o.name)
            from .ridge_core import zones as _zones

            if project_grid:
                from .ridge_core.background import MeshHeights, around, footprint

                v, t = bg.meshes()["project"]
                drop = {tuple(k) for k in ifc_view}
                # the graded tiles cut out exactly round their own outline (they reach a little past
                # their squares), a skirt along it (Fen: 0.9.2 gaps, 0.10.0 overlap); the grid's
                # corners along it take the tiles' heights, so the two meet (Fen 261123: a dark
                # wedge where the skirt showed through a step)
                seam = ""
                if ifc_view:
                    # (the cut remembered for the graded tiles shown: a switch back to a phase, or one
                    # that leaves them as they were, doesn't cut it again; Fen 261202)
                    cuts = self.__dict__.setdefault("_project_cuts", {})
                    ck = (bg.key(), bg.skirt(), tuple(sorted((tuple(k), e.id()) for k, e in ifc_view.items())))
                    if ck not in cuts:
                        while len(cuts) >= 6:
                            cuts.pop(next(iter(cuts)))
                        tp, tt = terrain.merged_view(ifc_view)
                        foot = footprint(tp, tt)
                        heights = MeshHeights(tp, tt, near=foot.boundary, reach=bg.skirt())
                        seam = hashlib.sha1(np.ascontiguousarray(tp, dtype=np.float64).tobytes()).hexdigest()[:8]
                        cuts[ck] = (*around(v, t, foot, bg.skirt(), heights), seam)
                    v, t, seam = cuts[ck]
                # (redrawn when the graded tiles change, not only which: its seam follows their heights)
                gkey = f"bg4:{bg.key()}:{seam}:" + hashlib.sha1(repr(sorted(drop)).encode()).hexdigest()[:10]
                obj = _array_terrain_object(f"{label} (project)", v, t, sc, cols[part], oh, gkey, bg.normals)
                obj[KIND] = "terrain:" + kind.lower()
                obj["ridge_zone"] = "project"
                wanted.add(obj.name)
                if show and show_contours or cols[cpart].all_objects:
                    memo = self.__dict__.setdefault("_project_contours", {})
                    snap = contours_core.snap(self.project)  # (0.77.0: the contour offset, a setting)
                    if (gkey, step, snap) not in memo:
                        while len(memo) >= 6:  # (a few kept: switching phases back and forth, Fen 261202)
                            memo.pop(next(iter(memo)))
                        # (natural ground: smoothed once here, kept with the lines; 0.70.0)
                        segs = terrain.contour_segments(v, t, step, snap=snap) if len(t) else None
                        memo[(gkey, step, snap)] = _smoothed(self, *segs, None) if segs is not None else None
                    seg = memo[(gkey, step, snap)]
                    for o in _contour_objects(
                        f"{clabel} (project)", {}, sc, ccols, step, zoff=oh, grid=None,
                        cache=None, segments=seg, extra_key=gkey, smooth=False,
                    ):  # fmt: skip
                        o["ridge_zone"] = "project"
                        wanted.add(o.name)
            for zname, zel in _zones.zone_surfaces(p).items():  # property and background
                ztiles = {("zone", zname): zel}
                from_dem = bg is not None and (disp[zname]["mode"] == "grid" or disp[zname]["draft"])
                if from_dem:  # from the DEM (once, cached)
                    v, t = bg.meshes()[zname]
                    obj = _array_terrain_object(
                        f"{label} ({zname})", v, t, sc, cols[part], oh, f"bg:{bg.key()}", bg.normals
                    )
                else:
                    obj = _terrain_object(f"{label} ({zname})", ztiles, sc, cols[part], None, oh)
                obj[KIND] = "terrain:" + kind.lower()
                obj["ridge_zone"] = zname
                view.link_only_to(obj, cols[part])
                wanted.add(obj.name)
                if show and show_contours or cols[cpart].all_objects:
                    gridded = from_dem
                    seg = bg.contours(step)[zname] if gridded else None
                    for o in _contour_objects(
                        f"{clabel} ({zname})", ztiles, sc, ccols, step, zoff=oh, grid=None, cache=cache, segments=seg,
                        extra_key=f"bg:{bg.key()}" if gridded else "",
                    ):  # fmt: skip
                        o["ridge_zone"] = zname
                        wanted.add(o.name)
            for col_name in (part, cpart):
                for obj in list(cols[col_name].all_objects):
                    # (0.56.1: the cut's copies of the terrain live in the terrain's collection and are the cut's
                    # to make and take away, section_solid; taken away here, the terrain was not to be seen)
                    if obj.name not in wanted and obj.get(KIND) != section_solid.COPY:
                        _remove_object(obj)
                keep.update(o.name for o in cols[col_name].all_objects)
            view.set_collection_visible(part, show and terrain_on)
            view.set_collection_visible(cpart, show and show_contours and terrain_on)
        self.apply_contour_extent()
        self._load_earthworks(cols["terrain:cutfill"], sc)
        view.set_collection_visible("terrain:cutfill", bool(getattr(bpy.context.scene, "ridge_cutfill", False)))
        try:  # New Contours (0.18.6)
            nc = draw_new_contours(self)
            if nc is not None:
                keep.add(nc.name)
        except Exception as e:
            ridge_log.caught(e, "New Contours")
        try:  # Contours Overlay (0.18.8)
            ov = draw_contours_overlay(self)
            if ov is not None:
                keep.add(ov.name)
        except Exception as e:
            ridge_log.caught(e, "Contours Overlay")

        # plants: one shared mesh per species; existing objects are moved, not recreated
        pcol = cols["group:planting"]
        self.mapping, self.loaded = {}, {}
        to_track = []
        species_mesh = {}
        plant_objs = []
        pid = self.phase_id()
        from .ridge_core import fromscan

        # 0.33 (Fen 261206): Show scanned trees as Points: their plants not drawn
        as_points = {e.GlobalId for e in fromscan.scanned(p, "tree")} if self.scan.scan_plants_hidden() else set()
        shown = [el for el in plants.plants(p) if states.visible(p, el, sid) and el.GlobalId not in as_points]
        every = plants.statuses(p, shown, pid)  # 0.13: status as events (0.104.1: all at once)
        # (0.105.18: each plant's species read once for them all, not asked of the IFC plant by plant: on Site E
        # the asking was a third of a second of every redraw)
        type_of = {}
        for t in plants.species_types(p).values():
            for e in plants.ifcopenshell.util.element.get_types(t):
                type_of[e.id()] = t
        for el in shown:
            status = every[el.GlobalId]
            if not plants.drawn(status):  # removed (0.102.0: in its own phase too)
                continue
            t = type_of.get(el.id()) or plants.ifcopenshell.util.element.get_type(el)
            name = t.Name if t else "Unknown"
            obj = existing.get(el.GlobalId)
            mesh = plant_mesh(t, sc, status, species_mesh)
            # a folder per plant (Fen 261130: not one folder of hundreds of plants)
            folder = view.sub_collection(f"plant:{t.GlobalId if t else 'unknown'}", name, pcol)
            if obj is None:
                obj = bpy.data.objects.new(f"{name} [{el.GlobalId[:6]}]", mesh)
                folder.objects.link(obj)
            else:
                if obj.data is not mesh:  # (the level changed, or its Complex model came)
                    obj.data = mesh
                if folder.objects.get(obj.name) is None:  # (users_collection looks through every collection)
                    view.link_only_to(obj, folder)
            x, y, z = states.position(p, el, sid)
            obj.location = (x * sc, y * sc, (z + oh) * sc)  # Blender Z is true elevation
            obj[KIND], obj[GUID], obj[SPECIES] = "plant", el.GlobalId, name
            obj["ridge_status"] = status
            # (Kill: a dead plant, drawn grey; Remove: to be taken out, drawn red, in Solid view's
            # object colour, until the dead model (its wood only) comes with the complex models)
            obj.color = {"Kill": (0.45, 0.42, 0.38, 1.0), "Remove": (0.85, 0.2, 0.15, 1.0)}.get(status, (1, 1, 1, 1))
            to_track.append((obj, el.GlobalId, "plant", "group:planting"))
            keep.add(obj.name)
            plant_objs.append(obj)
        # their size on the timeline's date and their leaves by the season (0.18.6); a Billboard faces the eye
        from . import plant_looks

        try:
            plant_looks.forget_facts()  # (drawn again: each plant's kind and status read again)
            plant_looks.restyle(self)  # (each by its own level by distance: 0.22, Fen 261203)
        except Exception as e:
            ridge_log.caught(e, "drawing the plants over the years")

        # mesh elements (hardscape, entourage)
        for el in ridge_objects.mesh_elements(p):
            if not states.visible(p, el, sid):
                continue
            chunk = ridge_objects.chunk_of(p, el)
            col = cols[view.CHUNK_GROUP.get(chunk, "group:entourage")]
            verts, tris = ridge_objects.mesh_of(el)
            h = ridge_objects.mesh_hash(verts, tris)
            obj = existing.get(el.GlobalId)
            if obj is None or obj.get(view.HASH) != h:
                me = build_mesh(el.Name or "Object", verts * sc, tris)
                if obj is None:
                    obj = bpy.data.objects.new(el.Name or "Object", me)
                    col.objects.link(obj)
                else:
                    old = obj.data
                    obj.data = me
                    if old is not None and old.users == 0:
                        bpy.data.meshes.remove(old)
                    obj.scale = (1, 1, 1)
            m = ridge_objects.placement_matrix(el).copy()
            pos = states.position(p, el, sid)
            m[:3, 3] = (np.array(pos) + (0.0, 0.0, oh)) * sc
            import mathutils

            # the IFC mesh has scale baked in; a kept Blender mesh keeps its own scale
            obj.matrix_basis = mathutils.Matrix(m.tolist()) @ mathutils.Matrix.Diagonal((*obj.scale, 1.0))
            obj[KIND], obj[GUID], obj[view.HASH] = "object", el.GlobalId, h
            # 0.44 (Fen 261210: entourage "not reliably staying stuck to the ground"): as the IFC says, so moving it
            # puts it on the ground at once, as plants are (only Refresh did, for an object drawn from the IFC)
            obj["ridge_follow_ground"] = ridge_objects.follows_ground(el, p, sid)  # (0.105.27: as this state has it)
            view.link_only_to(obj, col)
            to_track.append((obj, el.GlobalId, "object", view.role_of(col)))
            keep.add(obj.name)

        # hardscape (0.12): its layers as solids, textured at true scale
        try:
            hs_keep, self.hardscape_problems = hardscape_view.build(self, cols["group:hardscape"])
            keep.update(hs_keep)
            self.build_seams()  # (0.46: where hardscapes meet, drawn over the view)
            self.hardscape.hardscape_pending = False  # (its solids are as the IFC says now: nothing to preview)
            from . import textures_view  # (0.95.0: hardscape and planting areas in their textures)

            textures_view.update(self)
        except Exception as e:
            ridge_log.caught(e, "drawing the hardscape")
            self.hardscape_problems = []
        try:  # retaining walls from cross-sections (0.34, Fen 261207): solids
            from . import walls_view

            keep.update(walls_view.build(self, cols["group:hardscape"]))
        except Exception as e:  # derived display only: said, the rest still drawn
            ridge_log.caught(e, "drawing the retaining walls")

        # Planting Areas (0.14): their plants instanced on Ridge Core's points with Geometry Nodes
        from . import planting_view

        try:
            areas = view.sub_collection("planting_areas", "Planting Areas", pcol)
            pa_keep, self.planting_area_problems = planting_view.build(self, areas)
            keep.update(pa_keep)
        except Exception as e:
            ridge_log.caught(e, "drawing the Planting Areas")
            self.planting_area_problems = []

        # Areas and Linears: one curve object each, a spline per Area or Linear, like a shapefile
        # (RDG request 0.8.6; edits are told apart by ridge_core.bundles). Context outlines rebuilt.
        keep.update(self.build_grading_lines(tcol))
        # (0.51, principle 15: each layer's object is kept and its mesh made again only when its lines changed;
        # all were removed and made again at every redraw. Those of layers gone are removed.)
        shown = _context_objects(p, sid, sc, session=self)
        for obj in list(cols["group:context"].objects):
            if obj.get(KIND) == "context" and obj not in shown:
                _remove_object(obj)
        for o in shown:
            if o.name not in cols["group:context"].objects:
                view.link_only_to(o, cols["group:context"])
            keep.add(o.name)
        from . import cad_view

        try:  # linked drawings (0.19, Fen 261201)
            self.cad_terrain_key = _view_key(views["FINISHED"])
            keep.update(cad_view.build(self, self.cad_terrain_key, skip_hidden=True))
        except Exception as e:  # derived display only: said, the rest still drawn
            ridge_log.caught(e, "drawing the linked drawings")
        from . import tin_view

        tin_view.build(self, tcol, keep)
        from . import analysis_view

        try:  # each analysis's solids: this state's own result, or none (Fen 261201)
            # (Cut and Fill by Elevation's switch as the file keeps it: off unless turned on, 0.34)
            self.analyses.analyses_on = bool(getattr(bpy.context.scene, "ridge_analyses_on", False))
            analysis_view.sync(self)
        except Exception as e:  # derived display only: said, the rest still drawn
            ridge_log.caught(e, "the analyses' solids")

        try:  # (0.81.0) Show boundaries: the project area and property the terrain is built with
            from . import zone_view

            zone_view.draw(self)
        except Exception as e:  # derived display only: said, the rest still drawn
            ridge_log.caught(e, "the terrain's boundaries")
        # anything Ridge created before that is no longer in this state
        for obj, _col in view.tree_objects():
            if obj.get(KIND) in ("plant", "object", "pad") and obj.name not in keep and obj.get(GUID):  # pad: 0.8.5
                bpy.data.objects.remove(obj, do_unlink=True)
        try:  # the ground treated round plants (0.26): after the plants, on the ground as graded
            planting_view.show_ground(self)
        except Exception as e:  # derived display only: said, the rest still drawn
            ridge_log.caught(e, "drawing the ground treated round plants")
        try:  # soils (0.27): outlines, and what its switches ask for, worked out from the terrain just drawn
            # (0.35: the soils' switches are read by the ground stage, stage.settings, and nowhere else)
            if abs(bpy.context.scene.ridge_soil_blend - self.soils.soil_blend()) > 1e-6:  # (as the IFC has it)
                from . import props

                props._SYNC[0] = True
                try:
                    bpy.context.scene.ridge_soil_blend = self.soils.soil_blend()
                finally:
                    props._SYNC[0] = False
        except Exception as e:
            ridge_log.caught(e, "reading the soils' blend width")
        try:  # clearings (0.31): their outlines on the ground
            _clearing_outlines(self)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the clearings")
        try:  # (0.105.15) a solar clearing's solar banana, when asked for
            from . import solar_view

            solar_view.build(self)
            solar_view.build_sun_maps(self)  # (0.105.17)
            solar_view.build_crowns(self)
            solar_view.build_protected(self)  # (0.105.44: a ring round each protected tree)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the solar banana")
        try:  # (0.105.23) the Clearing section's switch as the file has it for this design state
            from . import switches

            if switches.is_on("clearing") != self.clearings.all_on():
                setattr(bpy.context.scene, switches.prop("clearing"), self.clearings.all_on())
        except Exception as e:  # never silently
            ridge_log.caught(e, "the Clearing section's switch")
        try:  # (0.105.22) Planting's Opacity, on plants drawn again too
            from . import plant_opacity

            plant_opacity.apply()
        except Exception as e:  # never silently
            ridge_log.caught(e, "the plants' opacity")
        try:  # buildings from a scan (0.32): those standing in this phase
            from . import scan_view

            scan_view.show(self)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the buildings")
        try:  # QGIS Rasters (0.105.28): each raster's picture draped on the ground
            from . import raster_view

            raster_view.build(self)
        except Exception as e:  # never silently
            ridge_log.caught(e, "draping the QGIS rasters")
        try:  # wind studies (0.103.0): each one run and shown, its heat map (drawn again only when it changed)
            from . import wind_view

            wind_view.build(self)
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the wind studies")
        try:  # section lines (0.26): one object each, moved in the view to move the section
            from . import section_view

            section_view.build(self)
        except Exception as e:
            ridge_log.caught(e, "drawing the section lines")
        self.build_habitat()  # (0.47: its lines and volumes on the ground as it is now; none for another state)
        view.drop_empty_subs(pcol)

        try:  # (0.90.0, Fen 261217: one cloud that can't be drawn never stops the rest of the view)
            self._load_point_clouds(cols["group:surveys"])
        except Exception as e:  # said, and the view carries on
            ridge_log.caught(e, "drawing the point clouds")

        bpy.context.view_layer.update()  # recalculate matrices before recording them
        for args in to_track:
            self._track(*args)
        self._hide_bonsai_objects()
        self.apply_layer_styles()
        from .session import _sync_state_prop

        _sync_state_prop()
        from . import lists, props

        props.sync_phase_props()
        try:
            with lists.one_pass():  # (each list's rows once for both)
                lists.apply_saved()  # shown and hidden as the IFC keeps them (0.18, the same as QGIS)
                lists.sync()
            lists.restore_selection()  # (0.35: the rows picked when the .blend was saved, once at each opening)
        except Exception as e:  # the panel's lists are a convenience: never stop a view rebuild
            print(f"Ridge: lists not updated: {e}")
        from . import switches

        switches.apply()  # each section's own switch, as the file keeps it (0.34)
        from . import stage

        # 0.35: the cut, the ground, the soils and the lines cut to the section, once, last, in the stage's one
        # order, with everything else of the view (and what is switched off) already as it will be
        stage.update(self, force=True)

    _background = None

    def terrain_display(self) -> dict:
        """How each zone is drawn: the Terrain Mode's precision (Fen 0.9.0; ridge_core.terrain_display):
        {zone: {"mode": "grid" or "triangles", "tolerance": t, "draft": bool}}."""
        prec, _region = self.precision.display_precision()
        draft = self.precision.terrain_mode() == "draft"
        return {z: {"mode": d["mesh"], "tolerance": float(d["tolerance"]), "draft": draft} for z, d in prec.items()}

    def background_terrain(self, cache):
        """The DEM drawn at each zone's precision (ridge_core.background), or None (then the IFC's
        simplified surfaces are drawn, and why is kept for the panel)."""
        from .ridge_core.background import BackgroundTerrain

        prec, region = self.precision.display_precision()
        from .ridge_core import terrain_display as _td

        want = {z: {"tolerance": float(d["tolerance"]), "mesh": d["mesh"], "smoothing": _td.smoothing_of(d)}
                for z, d in prec.items()}  # fmt: skip
        b = self._background
        if b is None or b.project is not self.project or b.precision != want or b.property_region is not region and (
                b.property_region is None or region is None or not b.property_region.equals(region)):  # fmt: skip
            b = self._background = BackgroundTerrain(self.project, cache_dir=cache, precision=want,
                                                     property_region=region)  # fmt: skip
            self.background_note = "" if b.available else f"Surroundings from the IFC: {b.why}"
        return b if not self.background_note else None

    background_note = ""

    def build_grading_lines(self, tcol=None) -> set:
        """The Areas and Alignments curve objects: one each, a spline per Area or Alignment, like a
        shapefile (RDG request 0.8.6; edits told apart by ridge_core.bundles). A hidden one (its eye
        in Terrain Operations, RDG 0.8.7) is left out here and in what edits are compared with, so
        it is never taken for a deleted one. Returns the objects' names."""
        p, sid, sc, oh = self.project, self.sid, self.scale, self.project.origin[2]
        tcol = tcol or view.collection("group:terrain")
        names = set()
        for kind, role in ((grading.AREA, "areas"), (grading.LINEAR, "linears")):
            els = [e for e in grading.elements(p, kind, sid) if self.line_shown(e.GlobalId)]
            shown = grading.display_points(p, els, sid)
            lines = [(el.GlobalId, shown[el.GlobalId]) for el in els]
            handles = {}  # 0.48 (Fen 261211): a Bezier's handles, drawn as a Bezier spline
            for el in els:
                hs = grading.handles_of(grading.params(el))
                if hs and any(h is not None for h in hs):
                    handles[el.GlobalId] = hs
            # 0.105.34 (Fen 261223: "Each Area as its own object in Blender (gizmo on each one)"): an object each,
            # with its id on it (`_line_objects`)
            labels_ = {el.GlobalId: (grading.tag_of(el), el.Name or Names.layer(role)) for el in els}
            objects = {}
            for o in _line_objects(role, lines, kind == grading.AREA, sc, oh, handles, labels_):
                o.show_in_front = True  # seen through the terrain (RDG request 0.8.7)
                view.link_only_to(o, tcol)
                names.add(o.name)
                objects[o[GUID]] = o.name
            self.loaded[f"bundle:{role}"] = {"kind": role, "lines": lines, "handles": handles, "objects": objects}
        # target lines (0.8.8): drawn on the ground (their heights don't matter)
        from .ridge_core import phases, regrade

        tels = grading.targets(p, sid)
        lines = []
        if tels:
            ground = regrade.StartingTerrain(p, phases.phase_of_state(p, sid)).sampler({})
            for el in tels:
                pts = grading.target_points(el).copy()
                z = ground(pts[:, :2])
                pts[:, 2] = np.where(np.isfinite(z), z, 0.0)
                lines.append((el.GlobalId, pts))
        o = _bundle_object(Names.layer("targets"), "targets", lines, False, sc, oh)

        o["ridge_tags"] = [(cached_pset(e, grading.TARGET_PSET) or {}).get("Id", "") for e in tels]
        o.show_in_front = True
        view.link_only_to(o, tcol)
        names.add(o.name)
        self.loaded["bundle:targets"] = {"kind": "targets", "lines": lines}
        names.add(self.build_rail_preview(tcol, stations=False).name)
        names |= {o.name for o in self.build_stations(tcol)}
        return names

    station_labels: list = []  # the stations' viewport labels (labels.py): [{kind, text, anchor, xyz, ahead}]
    graded_lines: list = []  # each Alignment as graded, world (n, 3) (0.44: drawn dotted by labels._draw_lines)

    habitat_world: list = []  # [(rgba, [(n, 3) world])] the habitat pattern's lines (0.47: labels._draw_lines)

    def build_habitat(self) -> None:
        """The habitat pattern as worked out: woodland edges green, interior dark green, pools blue; on the ground."""
        from .ridge_core.sampling import GradeSampler

        colours = {"woodland": (0.24, 0.55, 0.24, 1.0), "interior": (0.08, 0.31, 0.12, 1.0),
                   "pool": (0.18, 0.44, 0.82, 1.0), "edge_hard": (0.72, 0.28, 0.14, 1.0),
                   "edge_soft": (0.60, 0.74, 0.22, 1.0), "edge_open": (0.86, 0.74, 0.42, 1.0),
                   "corridor_strip": (0.06, 0.40, 0.20, 1.0), "corridor_line": (0.22, 0.58, 0.30, 1.0),
                   "corridor_stepping": (0.55, 0.76, 0.40, 1.0), "corridor_open": (0.86, 0.74, 0.42, 1.0),
                   "corridor_broken": (0.80, 0.20, 0.20, 1.0)}  # fmt: skip
        out = []
        try:
            lines = self.habitat.habitat_lines()
            if any(lines.values()):
                g = GradeSampler(self.project, self.sid)
                sc, oh = self.scale, self.project.origin[2]
                for kind, rings in lines.items():
                    world = []
                    for r in rings:
                        z = np.asarray(g.sample(r), float)
                        z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
                        world.append(np.column_stack([r * sc, (z + oh) * sc + 0.05]))
                    out.append((colours[kind], world))
        except Exception as ridge_error:  # never silently: logged, none drawn
            ridge_log.caught(ridge_error, "build_habitat")
        self.habitat_world = out
        try:  # (Fen 261210: "in Blender ... very translucent volumes" over the buffers and areas)
            from . import habitat_view

            kept = self.habitat._habitat
            hv = kept[1] if kept is not None and kept[0] == self.sid else None
            habitat_view.build(self, hv)
        except Exception as ridge_error:  # never silently
            ridge_log.caught(ridge_error, "drawing the habitat pattern's volumes")

    seam_lines_world: list = []  # where hardscapes meet, world (n, 3) (0.46: labels._draw_lines)

    def build_seams(self) -> None:
        """The seams where hardscapes meet (Merge on), on the finished grade plus a hair, for the overlay."""
        from .ridge_core.sampling import GradeSampler

        out = []
        try:
            lines = self.hardscape.seam_lines()
            if lines:
                g = GradeSampler(self.project, self.sid)
                sc, oh = self.scale, self.project.origin[2]
                for ln in lines:
                    z = np.asarray(g.sample(ln), float)
                    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
                    out.append(np.column_stack([ln * sc, (z + oh) * sc + 0.02]))
        except Exception as ridge_error:  # never silently: logged, none drawn
            ridge_log.caught(ridge_error, "build_seams")
        self.seam_lines_world = out
        self.build_panel_lines()

    panel_lines_world: list = []  # paving's panel lines on its top, world (n, 3) (0.70.0: labels._draw_lines)

    def build_panel_lines(self) -> None:
        """Paving's panel lines (0.70.0, Fen 261215: "I am not seeing the seam lines in either QGIS or Blender"): on
        its top plus a hair, for the overlay, as QGIS draws them in plan; none where Show panel lines is off."""
        from .ridge_core import hardscape
        from .ridge_core.sampling import GradeSampler

        out = []
        try:
            els = [e for e in hardscape.elements(self.project, self.sid)
                   if not self.item_hidden("hardscape", e.GlobalId)]  # fmt: skip
            if els:
                g = GradeSampler(self.project, self.sid)
                sc, oh = self.scale, self.project.origin[2]
                for el in els:
                    for ln in hardscape.panel_lines(self.project, el, self.sid, g, heights=True):
                        out.append(np.column_stack([ln[:, :2] * sc, (ln[:, 2] + oh) * sc + 0.02]))
        except Exception as ridge_error:  # never silently: logged, none drawn
            ridge_log.caught(ridge_error, "the paving's panel lines")
        self.panel_lines_world = out

    def build_hardscape(self) -> None:
        """Only the hardscape drawn again (0.46: its Merge switched)."""
        from . import hardscape_view

        self.hardscape_problems = hardscape_view.build(self, view.collection("group:hardscape"))[1]
        self.build_seams()
        from . import textures_view

        textures_view.update(self)

    spot_lines: list = []  # the spot elevations' circles and crosses, world (n, 3) (0.45: labels._draw_lines)
    spot_texts: list = []  # [(text, world xyz)] beside each (labels._draw)

    def build_spots(self) -> None:
        """Spot elevations (0.45, Fen 261210): a circle with a cross at each, its elevation beside it, drawn over the
        view (nothing in the .blend). Worked out from the design shown."""
        from .ridge_core import spots

        sc, oh = self.scale, self.project.origin[2]
        lines, texts = [], []
        try:
            marks = self.spots.spot_marks()
        except Exception as ridge_error:  # never silently: logged, nothing drawn
            ridge_log.caught(ridge_error, "build_spots")
            marks = []
        r = spots.symbol_radius(self.project)
        for m in marks:
            if m.xy is None or m.z is None:
                continue
            z = (m.z + oh) * sc
            for ln in spots.symbol_lines(m.xy, r):
                lines.append(np.array([(x * sc, y * sc, z) for x, y in ln], float))
            texts.append((m.text, ((m.xy[0] + r * 1.4) * sc, m.xy[1] * sc, z)))
        self.spot_lines, self.spot_texts = lines, texts
        self.build_notes()  # (0.105.36: Dimensions and Leaders, with the spots, whenever they are drawn again)

    note_lines: dict = {}  # {"dimension" | "leader": [world (n, 3) polylines]} (0.105.36: labels._draw_lines)
    note_fills: dict = {}  # {kind: [world (n, 3) closed shapes, filled]}: arrowheads and dots
    note_texts: dict = {}  # {kind: [(text, world xyz, angle, align, height in Blender units)]} (labels._draw)

    def build_notes(self) -> None:
        """Dimensions and Leaders (0.105.36, Fen 261223): their lines and text drawn over the view, at the height
        of the ground under them (nothing in the .blend). Worked out from the design shown."""
        from .ridge_core import annotate

        sc, oh = self.scale, self.project.origin[2]
        lines, fills, texts = {}, {}, {}
        for kind in (annotate.DIMENSION, annotate.LEADER):
            lines[kind], fills[kind], texts[kind] = [], [], []
            try:
                marks = self.annotations.marks(kind)
            except Exception as ridge_error:  # never silently: logged, nothing drawn
                ridge_log.caught(ridge_error, "build_notes")
                marks = []
            for m in marks:
                if m.problem or m.text_at is None:
                    continue
                z = ((m.z if m.z is not None else 0.0) + oh) * sc
                for ln in m.lines:
                    lines[kind].append(np.array([(x * sc, y * sc, z) for x, y in ln], float))
                for ln in m.filled:
                    fills[kind].append(np.array([(x * sc, y * sc, z) for x, y in ln], float))
                texts[kind].append((m.text, (m.text_at[0] * sc, m.text_at[1] * sc, z), m.angle, m.align, m.size * sc))
        self.note_lines, self.note_fills, self.note_texts = lines, fills, texts
        try:  # (0.105.45: each one's line in the view, to be clicked and moved)
            from . import note_view

            note_view.sync(self)
        except AttributeError as ridge_error:
            if "not allowed" not in str(ridge_error):  # (asked while Blender draws: made at the next drawing)
                ridge_log.caught(ridge_error, "the dimensions' and leaders' lines")
        except Exception as ridge_error:  # never silently: logged, the rest still drawn
            ridge_log.caught(ridge_error, "the dimensions' and leaders' lines")

    def build_stations(self, tcol=None) -> list:
        """Each Alignment's stations (0.10.0; Fen 261122), as QGIS draws them: ticks every 25 ft
        (longer every 100 ft, labeled) and each station a line across with its label, at the line's
        height as drawn. Two edge-only objects (ticks gray, stations blue); display only."""

        sc, oh = self.scale, self.project.origin[2]
        tcol = tcol or view.collection("group:terrain")
        hidden = set(self.hidden_lines)
        parts = {"ticks": ([], []), "marks": ([], [])}
        labels = []

        def across(part, xy, u, z, half, right=None):
            n = np.array([-u[1], u[0]])
            verts, edges = parts[part]
            c = np.asarray(xy, float)
            for q in (c - n * half, c + n * (half if right is None else right)):
                verts.append(((q[0]) * sc, (q[1]) * sc, (z + oh) * sc))
            edges.append((len(verts) - 2, len(verts) - 1))
            return np.r_[c + n * half, z]

        self.build_spots()  # (0.45: with the stations, whenever they are drawn again)
        try:
            marks = [m for m in self.alignments.station_marks(heights=True) if m["guid"] not in hidden]
        except Exception as ridge_error:  # never silently: logged, nothing drawn
            ridge_log.caught(ridge_error, "build_stations")
            marks = []
        import math

        for m in marks:
            for (_st, xy, u, major), z in zip(m["ticks"], m["tick_z"]):
                across("ticks", xy, u, float(z), m["half"] * (0.8 if major else 0.5))
            placed = [st for st in m["stations"] if st.xy is not None]
            for st, z, (left, right) in zip(placed, m["station_z"], m["station_span"]):
                xy, u = m["layout"].at(st.distance)  # (out to the rail preview's edges: Fen 261125)
                across("marks", xy, u, float(z), left, right)
            for q, z in zip(m["labels"], m["label_z"]):  # off the line (Fen 261122; stations.label_places)
                a = math.radians(q["angle"])
                at = np.r_[q["xy"], float(z) + oh]
                ahead = at + (math.cos(a), math.sin(a), 0.0)  # which way the text runs, for its angle on screen
                rec = {"kind": q["kind"], "text": q["text"], "anchor": q["anchor"],
                       "xyz": tuple(at * sc), "ahead": tuple(ahead * sc)}  # fmt: skip
                if q.get("at") is not None:  # the point it belongs to (0.44: its leader runs there)
                    rec["point"] = tuple(np.r_[q["at"], float(z) + oh] * sc)
                if q.get("station"):  # (0.43: hovered and clicked by itself, station_hover.py)
                    rec.update(guid=m["guid"], station=q["station"])
                    if q.get("ends"):  # (0.43.1: its whole line, for hover and the "?")
                        rec["ends"] = tuple(tuple(np.r_[e, float(z) + oh] * sc) for e in q["ends"])
                labels.append(rec)
        self.station_labels = labels
        # 0.44 (Fen 261210): each Alignment as graded (its corners rounded), drawn dotted black over the view
        self.graded_lines = [
            (np.asarray(m["effective_line"], float) + (0.0, 0.0, oh)) * sc
            for m in marks
            if m.get("effective_line") is not None and len(m["effective_line"]) > 1
        ]
        out = []
        # the ticks red like their Linear and its distance labels (Fen 261123), the stations blue
        for part, colour in (("ticks", (0.86, 0.10, 0.10, 1.0)), ("marks", (0.12, 0.35, 0.80, 1.0))):
            verts, edges = parts[part]
            me = bpy.data.meshes.new(f"{Names.layer('stations')}: {part}")
            me.from_pydata(verts, edges, [])
            obj = next(
                (o for o in bpy.data.objects if o.get(KIND) == "stations" and o.get("ridge_part") == part), None
            )
            obj = _put_data(obj, me, f"{Names.layer('stations')}: {part}", bpy.data.meshes, _same_edges)
            obj[KIND] = "stations"
            obj["ridge_part"] = part
            obj.show_in_front = True
            obj.color = colour
            obj.hide_select = True  # display only
            view.link_only_to(obj, tcol)
            out.append(obj)
        return out

    def build_rail_preview(self, tcol=None, edited=None, stations=True):
        """The rail preview (RDG request 0.8.8: on by default, a toggle): one curve object, a spline
        per rail of each Area and Alignment (base edge, top of slope), worked out without a Refresh.
        Display only: never read back as an edit. edited: lines being reshaped, not yet in the IFC."""
        sc, oh = self.scale, self.project.origin[2]
        tcol = tcol or view.collection("group:terrain")
        self._rail_drawn_key = self.rails.rail_preview_key(edited=edited)  # redrawn only when this changes
        prev = self.rails.rail_preview(edited=edited)  # (0.60.2: with it off, the limit of grading alone, if on)
        by_rail = {r: [] for r in RAIL_COLOURS}
        for item in prev.values():
            for rail, polylines in item["lines"].items():
                if rail == "Armature":  # (0.44: the line as graded is the Alignments' own, always shown)
                    continue
                by_rail.setdefault(rail, []).extend(line for line in polylines if len(line) >= 2)
        objs = []
        # 0.69.0 (Fen 261215: "the various rail preview and extent of cut overlays are not cut by section cuts.
        # Ideally they would be cut like the rest of the linework"): cut to the section's blocks, as the lines are
        from . import linestyle
        from .ridge_core import linework

        blocks = linestyle.section_blocks(self)
        self._rail_cut_key = linestyle._blocks_key(blocks)
        for rail, lines in by_rail.items():  # one object per rail, each its own colour (Fen 0.9.1)
            cu = bpy.data.curves.new(f"{Names.layer('rail_preview')}: {rail}", "CURVE")
            cu.dimensions = "3D"
            for line in lines:
                world = (np.asarray(line, float) + (0.0, 0.0, oh)) * sc
                pieces = [world]
                if blocks:
                    ca, cb = linework.clip(world[:-1], world[1:], blocks)
                    pieces = [np.vstack([p, q]) for p, q in zip(ca, cb) if np.linalg.norm(q - p) > 1e-9]
                for piece in pieces:
                    sp = cu.splines.new("POLY")
                    sp.points.add(len(piece) - 1)
                    sp.points.foreach_set("co", np.column_stack([piece, np.ones(len(piece))]).astype(np.float32)
                                          .ravel())  # fmt: skip
            obj = next((o for o in bpy.data.objects if o.get(KIND) == "rail_preview" and o.get("ridge_rail", "")
                        in (rail, "")), None)  # fmt: skip
            obj = _put_data(obj, cu, f"{Names.layer('rail_preview')}: {rail}", bpy.data.curves, _same_curves)
            obj[KIND] = "rail_preview"
            obj["ridge_rail"] = rail
            obj.show_in_front = True
            obj.color = RAIL_COLOURS.get(rail, (0.45, 0.45, 0.45, 1.0))
            obj.hide_select = True  # a preview: nothing to pick or edit
            view.link_only_to(obj, tcol)
            objs.append(obj)
        if stations:  # the stations reach the preview's edges (Fen 261125)
            self.build_stations(tcol)
        return objs[0] if objs else None

    def apply_contour_extent(self):
        """Contours beyond the property (0.31: each row's own toggle): hides those of a row whose toggle is off."""
        sc = bpy.context.scene
        for obj, _c in view.tree_objects():
            if obj.get("ridge_kind") == "contours" and obj.get("ridge_zone") == "background":
                row = obj.get(CONTOUR_CLASS) if obj.get(CONTOUR_CLASS) in ("major", "minor") else "minor"
                obj.hide_viewport = not bool(getattr(sc, f"ridge_contours_{row}_outside", True))

    def style_role(self, obj):
        """The layer (QGIS role) an object of the Ridge tree belongs to, for its color."""
        from .ridge_core import objects as ro

        kind = obj.get(KIND)
        if kind == "context":
            return f"context:{obj.get('ridge_layer')}"
        if kind in ("areas", "linears"):
            return kind
        if kind == "plant":
            return "plants"
        if kind == "object" and obj.get(GUID):
            try:
                el = self.project.model.by_guid(obj[GUID])
            except RuntimeError:
                return None
            chunk = ro.chunk_of(self.project, el)
            return f"objects:{chunk.name}:{ro.label_of(el)}" if chunk is not None else None
        return None

    def apply_layer_styles(self) -> int:
        """Draw objects as their layers are styled (ridge_core.layerstyles): lines in their color,
        width and dashes (0.19, Fen 261201: "the linework in Blender gets muddy because its all
        black"), Blender's own look for a layer if it has one, else QGIS's; other objects in their
        layer's color (Solid view, "Object" color). Visibility is not shared (RDG 0.6.7)."""
        from . import linestyle
        from .ridge_core import layerstyles as ls

        styles = ls.LayerStyles(self.project).all()
        own = ls.overrides(self.project).all()
        n = 0
        for obj, _c in view.tree_objects():
            role = self.style_role(obj)
            if not role:
                continue
            st = own.get(role) if own.get(role) is not None and own[role].line is not None else styles.get(role)
            if st is None or st.colour is None:
                continue
            if obj.get(linestyle.LINE_KIND) and st.line is not None:  # (0.33: a hub line: its look kept with it)
                src = linestyle._SOURCE.get(obj.name)
                if src is not None:
                    linestyle._SOURCE[obj.name] = (
                        src[0],
                        src[1],
                        src[2],
                        tuple(st.line),
                        float(st.width_mm or src[4]),
                    )
                linestyle.apply(obj, tuple(st.line), linestyle.weight_width(st.width_mm or 0.25, self.scale))
            elif obj.type == "CURVE" and st.line is not None:
                linestyle.apply(obj, tuple(st.line), linestyle.width_of(st.width_mm, bpy.context.scene, self.scale))
            else:
                obj.color = tuple(st.colour)
            n += 1
        return n

    cad_terrain_key = ""

    def restyle(self, key, ident=None) -> None:
        """Redraw only what a look or a drawing's setting changes (0.19.1, Fen 261201: Own took 20 s,
        the whole view rebuilt): one context layer's lines, or the linked drawings."""
        from . import cad_view

        if key == "context":
            col = view.collection("group:context")
            old = [o for o in col.objects if o.get(KIND) == "context" and o.get("ridge_layer") == ident]
            hidden = any(o.hide_get() for o in old)
            shown = _context_objects(self.project, self.sid, self.scale, only=ident, session=self)
            for obj in old:
                if obj not in shown:
                    _remove_object(obj)
            for o in shown:
                if o.name not in col.objects:
                    view.link_only_to(o, col)
                o.hide_set(hidden)
            self.apply_layer_styles()
            return
        cad_view.build(self, self.cad_terrain_key)

    point_budget = 3_000_000

    def _load_point_clouds(self, col):
        """Show each point cloud survey visible in this state at the point budget.
        Decimated points are cached, so reopening is quick."""
        from .ridge_core import pointclouds as pcs

        p, sc = self.project, self.scale
        addon = bpy.context.preferences.addons.get(__package__)
        if addon is not None and hasattr(addon.preferences, "point_budget"):
            self.point_budget = int(addon.preferences.point_budget)
        wanted = {}
        for el in pcs.point_clouds(p, self.sid):
            wanted[el.GlobalId] = el
        for obj in list(col.objects):
            if obj.get(KIND) == "pointcloud" and obj.get(GUID) not in wanted:
                _remove_object(obj)
        for obj in [o for o in bpy.data.objects if o.get(KIND) == TREE_CLOUD and o.get(GUID) not in wanted]:
            _remove_object(obj)  # (0.33: a removed cloud's trees' points too)
        self.point_cloud_messages = []
        for guid, el in wanted.items():
            info = pcs.info(el)
            obj = next((o for o in col.objects if o.get(GUID) == guid and o.get(KIND) == "pointcloud"), None)
            prm = pcs.view_params(el, p)  # how it's shown, from the IFC (0.18.6)
            ckey = repr([prm[k] for k in pcs.CULLS])
            near = []  # (0.79.0: buildings and plants left out, each as asked)
            if prm["CullBuildings"] or prm["CullPlants"]:
                try:
                    near = pcs.left_out_shapes(p, self.sid, prm)
                except Exception as e:  # never silently: all of it shown
                    ridge_log.caught(e, "the buildings and plants left out of a point cloud")
                ckey += "|near " + hashlib.sha1("".join(g.wkt for g in near).encode()).hexdigest()[:12]
            # 0.105.49 (Fen 261224: "an option under point clouds to add polygon(s) that hide areas of the point
            # cloud"): its own hidden areas, left out as the buildings and the plants are
            hidden = pcs.hidden_areas(el)
            if hidden:
                near = list(near) + hidden
                ckey += "|hidden " + pcs.hidden_key(el)
            ckey += _clearing_key(p, self.sid)  # (0.31: what the clearings take out, at this state's phase)
            hide = set().union(*self.scan.scan_hidden_trees().values())  # (0.33: Show scanned trees as Plants)
            ckey += f"|trees {hash(tuple(sorted(hide)))}"
            if obj is not None and obj.get("ridge_budget") == self.point_budget and obj.get("ridge_cull") == ckey:
                cloud_view(self, obj, prm)  # already shown at this budget
                continue
            path = pcs.locate(p, el)
            if path is None:
                self.point_cloud_messages.append(f"{info['FileName']}: file not found or changed")
                continue
            xyz, rgb, cls, tid = self._cached_points(path, info["Fingerprint"], self.point_budget)
            # 0.31 (Fen 261205): a clearing's vegetation not drawn from its phase on (the file never changed)
            from .ridge_core import clearing, phases

            def keep_only(keep):
                nonlocal xyz, rgb, cls, tid
                xyz, cls, tid = xyz[keep], cls[keep], tid[keep]
                rgb = rgb[keep] if rgb is not None else None

            if clearing.all_clearings(p) and cls is not None and len(cls) == len(xyz):
                # (0.105.15: with their heights, what stands in the sun's path to a solar clearing too)
                gone = clearing.point_mask(p, phases.phase_of_state(p, self.sid), xyz[:, :2], cls, z=xyz[:, 2])
                if gone.any():
                    keep_only(~gone)
            if clearing.all_clearings(p) and tid is not None and len(tid) == len(xyz):
                # 0.93.0 (Fen 261217, Solar Clearing): the trees a solar clearing cuts, by their TreeID
                gone = clearing.tree_mask(p, phases.phase_of_state(p, self.sid), guid, tid)
                if gone.any():
                    keep_only(~gone)
            if hide and tid.any():  # 0.33 (Fen 261206): a tree brought in as a plant, its points hidden
                gone = np.isin(tid, np.fromiter(hide, np.uint32))
                if gone.any():
                    keep_only(~gone)
            if prm["CullGround"] or prm["CullAbove"]:  # the ground, or what's high, left out (Fen 261130)
                # the ground under the points: worked out once for this terrain and these points (0.42, Fen
                # 261209: every change of the distance looked it up again under 2 million points, 15 s), kept
                # with the terrain's sampler, which is made again when the terrain changes
                grade = self.grade()
                kept = grade.__dict__.setdefault("_under_clouds", {})
                gkey = (guid, self.point_budget, len(xyz), _clearing_key(p, self.sid), hash(tuple(sorted(hide))))
                ground = kept.get(gkey)
                if ground is None:
                    # 0.51 (second review: 10.7 of Site A' 34 s to open, the ground looked up under 3
                    # million points every time the file is opened): kept beside the points' own cache, under
                    # the terrain it was read from (each tile's id: a tile graded again is a new one)
                    disk = self._ground_under_cache(info["Fingerprint"], grade, gkey)
                    ground = _read_ground_under(disk, len(xyz))
                if ground is None:
                    try:
                        ground = np.asarray(grade.sample(xyz[:, :2]), float)
                        _write_ground_under(disk, ground)
                    except Exception as e:  # never silently: all of it shown
                        ridge_log.caught(e, "the terrain under a point cloud")
                        ground = np.full(len(xyz), np.nan)
                if gkey not in kept:
                    kept.clear()  # (one cloud's at a time: 8 bytes a point)
                    kept[gkey] = ground
                keep_only(pcs.cull(xyz, ground, prm))
            if near:  # 0.79.0 (Fen 261216): on and near buildings, in and near plants' crowns, left out
                keep_only(~pcs.near(xyz[:, :2], near))
            label = f"{info['Name']} ({info.get('Date') or 'undated'})"
            trees = tid > 0
            rest = ~trees
            obj = _point_cloud_object(label, (xyz[rest] + (0.0, 0.0, p.origin[2])) * sc,
                                      rgb[rest] if rgb is not None else None, obj)  # fmt: skip
            if obj.name not in col.objects:
                col.objects.link(obj)
            obj[KIND], obj[GUID], obj["ridge_budget"] = "pointcloud", guid, self.point_budget
            obj["ridge_cull"] = ckey
            cloud_view(self, obj, prm)
            _tree_clouds(self, col, guid, label, xyz[trees], rgb[trees] if rgb is not None else None, tid[trees], prm)

    def reload_point_clouds(self):
        """The point clouds drawn again as their settings are now, and nothing else (0.42: a change of "leave out
        the ground" drew the whole view again)."""
        from . import view

        col = view.collection("group:surveys")
        if col is None or self.project is None:
            return self.build_view()
        self._load_point_clouds(col)
        return None

    def _ground_under_cache(self, fp, grade, gkey):
        """The file the ground under a cloud's points is kept in: named from the cloud, the points shown (gkey)
        and the terrain (every tile's place and id), so anything else is another file."""
        h = hashlib.sha1(repr(gkey[1:]).encode())
        view_ = getattr(grade, "view", None) or {}
        if not view_:  # (terrain not in tiles: nothing to name it by, so nothing is kept)
            return None
        for k in sorted(view_):
            h.update(f"{k}:{view_[k].GlobalId};".encode())
        return merge.cache_dir(self.project.path) / f"pcg-{fp[:16]}-{h.hexdigest()[:16]}.npy"

    def _cached_points(self, path, fp, budget):
        """(xyz, rgb or None, classification, TreeID) read once (0.33: the TreeID too; a cache without it read
        again)."""
        from .ridge_core import pointclouds as pcs

        cache = merge.cache_dir(self.project.path) / f"pc-{fp[:16]}-{budget}.npz"
        if cache.exists():
            z = np.load(cache)
            if "tid" in z.files:
                return z["xyz"], (z["rgb"] if z["rgb"].size else None), z["cls"], z["tid"]
        xyz, rgb, cls, tid = pcs.read_for_display(
            path, self.project.origin, budget=budget, scale=self.project.map_scale, tree_ids=True
        )
        np.savez(cache, xyz=xyz.astype(np.float32), rgb=rgb if rgb is not None else np.zeros(0), cls=cls, tid=tid)
        return xyz.astype(np.float32), rgb, cls, tid

    def add_point_cloud(self, path, date="", note="", phase=""):
        """Register a point cloud as a survey in the active state and show it."""
        from .ridge_core import pointclouds as pcs

        self.ifc_dirty = True
        el = pcs.register(self.project, path, date=date, note=note, phase=phase, sid=self.sid)
        self.build_view()
        return el

    def detail_here(self, centre, size_ft=100.0, budget=10_000_000):
        """Full-detail points in a square around a Blender location, for every cloud."""
        from .ridge_core import pointclouds as pcs

        p, sc = self.project, self.scale
        oh = p.origin[2]
        cx, cy = p.to_map_xy(centre[0] / sc, centre[1] / sc)
        b = (cx - size_ft / 2, cy - size_ft / 2, cx + size_ft / 2, cy + size_ft / 2)
        col = view.collection("group:surveys")
        for obj in list(col.objects):
            if obj.get(KIND) == "pointcloud:detail":
                _remove_object(obj)
        total = 0
        for el in pcs.point_clouds(p, self.sid):
            path = pcs.locate(p, el)
            if path is None:
                continue
            xyz, rgb, cls = pcs.read_for_display(path, p.origin, budget=budget, bounds=b, scale=p.map_scale)
            if len(xyz) == 0:
                continue
            obj = _point_cloud_object(f"{el.Name} detail", (xyz + (0.0, 0.0, oh)) * sc, rgb, None, radius_scale=0.5)
            col.objects.link(obj)
            obj[KIND], obj[GUID] = "pointcloud:detail", el.GlobalId
            total += len(xyz)
        return total

    def _survey_grid(self):
        """The source DEM reader, kept for the session (re-checked when the DEM file changes)."""
        from .ridge_core.survey import SurveyGrid, reference

        ref = reference(self.project) or {}
        # (the project itself too: Fen 261125, after Reconnect the same file's grid still held the
        # closed project, whose model was let go: "'NoneType' object has no attribute 'by_type'")
        key = (ref.get("SHA256"), str(self.project.path), id(self.project), id(self.project.model))
        if getattr(self, "_grid_key", None) != key or getattr(self._grid, "project", None) is not self.project:
            self._grid, self._grid_key = SurveyGrid(self.project), key
        return self._grid

    def _load_earthworks(self, col, sc):
        """Cut and fill solids (each earthworks element's 3D Body), blue and brown, translucent."""
        from .ridge_core import cutfill_colours as cc
        from .ridge_core import earthworks

        # (0.51, principle 15: a solid is kept while its Body in the IFC is the one it was drawn from; every one
        # was removed and made again at every redraw)
        had = {o.get("ridge_view_key"): o for o in col.objects if o.get(KIND) == "earthworks"}
        wanted = {}
        for el in earthworks.elements(self.project, self.sid):
            body = [r for r in states.representations(el) if r.RepresentationIdentifier == "Body"]
            if body:
                wanted[f"{el.GlobalId}:{self.project.model.file_pointer()}:{body[0].id()}:{sc}"] = (el, body)
        for obj in list(col.objects):
            if obj.get(KIND) != "earthworks" or obj.get("ridge_view_key") not in wanted:
                _remove_object(obj)
        for key, (el, body) in wanted.items():
            if key in had:
                continue
            fs = body[0].Items[0]
            v = (np.array(fs.Coordinates.CoordList, float) + (0.0, 0.0, self.project.origin[2])) * sc
            t = np.array(fs.CoordIndex, np.int64) - 1
            me = build_mesh(el.Name, v, t)
            cut = el.is_a("IfcEarthworksCut")
            me.materials.append(
                _translucent(
                    "Ridge cut" if cut else "Ridge fill",
                    (*[c / 255 for c in (cc.CUT_DEEP if cut else cc.FILL_DEEP)], 0.45),
                )
            )
            obj = bpy.data.objects.new(el.Name, me)
            obj[KIND], obj[GUID] = "earthworks", el.GlobalId
            obj["ridge_view_key"] = key
            col.objects.link(obj)

    def _track(self, obj, guid, kind, col_name):
        self.mapping[guid] = obj.name
        state = {
            "kind": kind,
            "collection": col_name,
            "matrix": [round(v, 6) for row in obj.matrix_basis for v in row],
        }
        if kind == "object":
            state["hash"] = obj.get(view.HASH)
        self.loaded[guid] = state

    def _hide_bonsai_objects(self):
        """In Bonsai mode, hide Bonsai's copies of everything Ridge draws or manages."""
        if self.mode != "bonsai":
            return
        tool = bonsai_tool()
        if tool is None:
            return
        p = self.project
        from .ridge_core import earthworks

        els = terrain.surfaces(p) + plants.plants(p) + grading.elements(p) + ridge_objects.mesh_elements(p)
        els += earthworks.elements(p)  # Ridge draws its own cut and fill solids
        from .ridge_core import hardscape

        els += hardscape.all_elements(p)  # (0.33.3: Fen's "Linear paving Test" showed twice, Bonsai's and Ridge's)
        els += [e for e in p.model.by_type("IfcAnnotation") if plants.cached_pset(e, "Ridge_Source")]
        els += [e for e in p.model.by_type("IfcAnnotation") if plants.cached_pset(e, "Ridge_Survey")]
        els += [e for e in p.model.by_type("IfcProduct") if e.Representation is None]
        els += [  # TINs and their inputs: Ridge draws them
            e
            for e in p.model.by_type("IfcAnnotation")
            if plants.cached_pset(e, "Ridge_TinInput") or plants.cached_pset(e, "Ridge_Operation")
        ]
        els += [t for t in p.model.by_type("IfcTypeProduct") if t.Name == states.HOLDER_NAME]
        # 0.38 (Fen 261208: retaining walls and outlines lying flat on the XY plane under the model): whatever
        # carries a Ridge property set is Ridge's to draw, whichever kind it is; no list to fall behind
        for rel in p.model.by_type("IfcRelDefinesByProperties"):
            d = rel.RelatingPropertyDefinition
            if d is not None and str(getattr(d, "Name", "") or "").startswith("Ridge_"):
                els += [e for e in rel.RelatedObjects if e.is_a("IfcProduct")]
        for cls in ("IfcGeomodel", "IfcBorehole", "IfcGeotechnicalStratum"):  # the soils: drawn from the terrain
            els += p.model.by_type(cls)
        for el in els:
            obj = tool.Ifc.get_object(el)
            if obj is not None:
                try:
                    obj.hide_set(True)
                except RuntimeError:
                    pass
                # (0.33.3: also switched off in viewports, so Alt+H, Unhide All, doesn't bring Bonsai's copy of the
                # terrain back over Ridge's: it hid the section cut and the soils, Fen 261207)
                obj.hide_viewport = True
                obj.hide_render = True
        # a holder Ridge replaced while Bonsai had the file open (an iteration's Area reshaped, or
        # upgraded from a pad) leaves Bonsai's object with no element: hidden by its name
        for obj in bpy.data.objects:
            if obj.name.split(".0")[0].endswith(f"/{states.HOLDER_NAME}") and not obj.hide_viewport:
                try:
                    obj.hide_set(True)
                except RuntimeError:
                    pass
                obj.hide_viewport = True
                obj.hide_render = True

    def plant_objects(self):
        """Plant objects in the Ridge tree."""
        return [o for o, c in view.tree_objects() if o.get(KIND) == "plant"]

    # ------------------------------------------------------------------ edits


def _view_key(tiles):
    h = hashlib.sha1()
    for k in sorted(tiles):
        h.update(f"{k}:{tiles[k].GlobalId};".encode())
    return h.hexdigest()[:12]


def build_mesh(name, points, triangles):
    """A Blender mesh from points and triangles, built in bulk."""
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(points))
    me.vertices.foreach_set("co", np.asarray(points, dtype=np.float32).ravel())
    tri = np.asarray(triangles, dtype=np.int32)
    me.loops.add(tri.size)
    me.loops.foreach_set("vertex_index", tri.ravel())
    me.polygons.add(len(tri))
    me.polygons.foreach_set("loop_start", np.arange(0, tri.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(tri), 3, dtype=np.int32))
    me.update(calc_edges=True)
    # every face flat (0.38, Fen 261208: "nothing should be set to smooth shading"): a mesh built this way is
    # smooth to Blender until told otherwise, so walls and solids read as rounded
    me.shade_flat()
    return me


# The hardscape's outlines (local) the terrain is cut out under, and a key that changes with them
# (set at the start of each view build: hardscape_view.footprint_cut)
HS_CUT = {"geom": None, "key": "", "tile": None}


def _hs_key(lo, hi, pad=1.0) -> str:
    """The part of the hardscape's cut that reaches a block of terrain (its corners lo, hi, local), as a
    key: a block the paving doesn't touch isn't drawn again when the paving changes, is hidden, or
    Hardscape is switched off (0.36: every block was)."""
    cut = HS_CUT["geom"]
    if cut is None:
        return ""
    import hashlib

    import shapely

    part = cut.intersection(shapely.box(lo[0] - pad, lo[1] - pad, hi[0] + pad, hi[1] + pad))
    if part.is_empty:
        return ""
    return hashlib.sha1(shapely.to_wkb(shapely.set_precision(part, 1e-3))).hexdigest()[:10]


def _tiles_hs_key(tiles) -> str:
    """_hs_key for a block of tiles, from the tiles' places in the grid (no mesh read: a tile holds the
    triangles whose middles lie in its square, so half a tile is allowed round it); the whole cut's key
    where a tile has no place of its own."""
    if HS_CUT["geom"] is None:
        return ""
    keys = [terrain.tile_key(e) for e in tiles.values()]
    size = HS_CUT.get("tile")
    if not keys or not size or any(k is None for k in keys):
        return HS_CUT["key"]
    ij = np.array(keys, float)
    return _hs_key(ij.min(axis=0) * size, (ij.max(axis=0) + 1.0) * size, pad=0.5 * size)


def _hardscape_cut(pts, tris, extra):
    if HS_CUT["geom"] is None:
        return pts, tris, extra
    from . import hardscape_view

    try:
        return hardscape_view.cut_mesh(pts, tris, HS_CUT["geom"], extra)
    except Exception as e:  # never stop the view: drawn whole
        ridge_log.caught(e, "cutting the terrain under the hardscape")
        return pts, tris, extra


def _terrain_object(label, tiles, scale, col, depth=None, zoff=0.0, ring=None, extra_key=""):
    """Terrain mesh for a block of tiles, rebuilt only when its tiles change.

    depth (cut/fill per tile point) adds a 'CutFill' color attribute. ring
    (neighboring tiles) is used only to compute normals, so smooth shading
    continues across block edges without a seam."""
    key = f"{_view_key(tiles)}:z1{extra_key}:{_tiles_hs_key(tiles)}"  # z1: Blender Z is true elevation; extra:
    # cut/fill reference; then the hardscape cut out of it (0.12)
    obj = bpy.data.objects.get(label)
    if obj is not None and obj.get("ridge_view_key") == key:
        return obj
    kept = _kept_mesh(label, key)  # 0.44 (Fen 261210: "20 seconds to switch between design states"): a state's mesh
    if kept is not None and obj is not None:  # of a moment ago, taken back instead of built again
        old = obj.data
        obj.data = kept
        _keep_mesh(label, obj.get("ridge_view_key"), old)
        obj["ridge_view_key"] = key
        apply_terrain_material(obj, bool(getattr(bpy.context.scene, "ridge_cutfill", False)))
        return obj
    if callable(depth):
        depth = depth()  # computed only when the block is actually rebuilt
    if depth is not None:
        pts, tris, dz = terrain.merged_view(tiles, depth)
    else:
        (pts, tris), dz = terrain.merged_view(tiles), None
    pts, tris, dz = _hardscape_cut(pts, tris, dz)
    me = build_mesh(label, (pts + (0.0, 0.0, zoff)) * scale, tris)
    # 0.38 (Fen 261208: "nothing should be set to smooth shading": a retaining wall's faces read as rounded
    # tubes): every face flat, as it is built. (Smooth since 0.3, with normals carried across block edges.)
    me.shade_flat()
    del ring
    if dz is not None:
        _cut_fill_colours(me, dz)
    if obj is None:
        obj = bpy.data.objects.new(label, me)
        col.objects.link(obj)
    else:
        old = obj.data
        obj.data = me
        _keep_mesh(label, obj.get("ridge_view_key"), old)
    obj["ridge_view_key"] = key
    apply_terrain_material(obj, bool(getattr(bpy.context.scene, "ridge_cutfill", False)))
    return obj


MESHES_KEPT = 3  # each terrain block's last few meshes, by what they were built from (0.44: a state switched back to)
_MESHES: dict = {}  # {label: {key: mesh name}}, oldest first


def _keep_mesh(label, key, me) -> None:
    """Keep a terrain block's mesh no longer shown (by its key), so switching back to its state takes it back; the
    oldest let go."""
    if me is None or me.users:
        return
    if not key:
        bpy.data.meshes.remove(me)
        return
    kept = _MESHES.setdefault(label, {})
    kept.pop(key, None)
    kept[key] = me.name
    while len(kept) > MESHES_KEPT:
        name = kept.pop(next(iter(kept)))
        gone = bpy.data.meshes.get(name)
        if gone is not None and not gone.users:
            bpy.data.meshes.remove(gone)


def _kept_mesh(label, key):
    name = _MESHES.get(label, {}).pop(key, None)
    me = bpy.data.meshes.get(name) if name else None
    return me if me is not None and not me.users else None


def forget_kept_meshes(remove: bool = True) -> None:
    """Every kept mesh let go (a project closed or opened: nothing of one is used by the next). remove=False:
    only forgotten, nothing taken out of Blender (after Undo, 0.52: Blender has just put its data back and what
    it says of a mesh's users cannot be relied on yet; a mesh in use was removed there, and Blender stopped)."""
    for kept in _MESHES.values() if remove else ():
        for name in kept.values():
            me = bpy.data.meshes.get(name)
            if me is not None and not me.users:
                bpy.data.meshes.remove(me)
    _MESHES.clear()


def _vertex_normals(pts, tris):
    """Area-weighted vertex normals of a triangle mesh."""
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    fn = np.cross(b - a, c - a)
    n = np.zeros_like(pts)
    for k in range(3):
        np.add.at(n, tris[:, k], fn)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return n


def _seamless_normals(me, pts, wider, tris=None):
    """Give a block mesh the normals of the wider surface (block plus neighbors). Points the wider
    surface hasn't (made where the hardscape was cut out, 0.12) keep the block's own."""
    wp, wt = terrain.merged_view(wider)
    wn = _vertex_normals(wp, wt)
    keys = np.round(np.vstack([pts[:, :2], wp[:, :2]]), 6)
    _, inv = np.unique(keys, axis=0, return_inverse=True)
    inv = inv.ravel()
    lookup = np.full(inv.max() + 1, -1, np.int64)
    lookup[inv[len(pts) :]] = np.arange(len(wp))
    at = lookup[inv[: len(pts)]]
    normals = wn[np.maximum(at, 0)]
    if (at < 0).any() and tris is not None:
        normals[at < 0] = _vertex_normals(pts, tris)[at < 0]
    me.normals_split_custom_set_from_vertices([tuple(v) for v in normals])


def _ring(view, tiles) -> dict:
    """Tiles of view adjacent to (but not in) a block."""
    keys = set(tiles)
    near = {(i + di, j + dj) for i, j in keys for di in (-1, 0, 1) for dj in (-1, 0, 1)}
    return {k: view[k] for k in near - keys if k in view}


# 0.58.0 (Fen 261213: "in Blender the Cut and Fill Analysis is very light and hard to see"): full colour at 2 ft (3
# until then), and the shallowest change already 40 % of the way from pale to full: on Site A most of the
# grading is under 2 ft, which drew as a wash over the grey terrain
CUT_FILL_RANGE_FT = 2.0  # full colour at this depth of cut or fill
CUT_FILL_FLOOR = 0.4
BLOCK_TILES = 8  # terrain display blocks are BLOCK_TILES x BLOCK_TILES tiles


def block_tiles() -> int:
    """Display block size in tiles per side (Advanced preference; default 8)."""
    for name, addon in bpy.context.preferences.addons.items():
        if name.split(".")[-1] in ("ridge", "ridge_blender") and hasattr(addon.preferences, "block_tiles"):
            return int(addon.preferences.block_tiles)
    return BLOCK_TILES


def _blocks(tiles: dict) -> dict:
    """Group a terrain view's tiles into display blocks: {(bi, bj): {tile key: element}}."""
    out, b = {}, block_tiles()
    for key, el in tiles.items():
        out.setdefault((key[0] // b, key[1] // b), {})[key] = el
    return out


def contour_interval() -> float:
    """Contour interval (project units) from the add-on preferences, default 1."""
    for name, addon in bpy.context.preferences.addons.items():
        if name.split(".")[-1] in ("ridge", "ridge_blender") and hasattr(addon.preferences, "contour_interval"):
            return float(addon.preferences.contour_interval)
    return 1.0


def _array_terrain_object(label, verts, tris, scale, col, zoff, key, normals=None):
    """Terrain mesh from arrays (the DEM grids), rebuilt only when key changes. normals(verts):
    the DEM's own normals, so its shading matches the meshes beside it (no seams)."""
    verts = np.asarray(verts, float)
    part = _hs_key(verts[:, :2].min(axis=0), verts[:, :2].max(axis=0)) if len(verts) else ""
    key = f"{key}:{part}"  # (the hardscape cut out of it, 0.12; 0.36: only what reaches this mesh)
    obj = bpy.data.objects.get(label)
    if obj is not None and obj.get("ridge_view_key") == key:
        return obj
    verts, tris, _x = _hardscape_cut(verts, tris, None)
    me = build_mesh(label, (np.asarray(verts) + (0.0, 0.0, zoff)) * scale, tris)
    me.shade_flat()  # (0.38: nothing smooth; `normals` is no longer used)
    del normals
    if obj is None:
        obj = bpy.data.objects.new(label, me)
        col.objects.link(obj)
    else:
        old = obj.data
        obj.data = me
        if old.users == 0:
            bpy.data.meshes.remove(old)
    obj["ridge_view_key"] = key
    apply_terrain_material(obj, False)
    return obj


CLEARING = "clearing_outline"
CLEARING_LIMIT = "clearing_limit"  # (0.105.15) a solar clearing's limit of clearing: drawn, never an edit
CLEARING_LINE = "clearing_line"  # (0.105.17) a clearing's outline as a styled line: drawn, never an edit


def _clearing_outlines(session) -> int:
    """Each clearing's outline on the graded ground (0.31): a dashed orange line, in Terrain + Grading."""
    import shapely

    from . import soil_view
    from .ridge_core import clearing

    have = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == CLEARING}
    from . import linestyle
    from .ridge_core.sampling import GradeSampler

    sampler = GradeSampler(session.project, session.sid) if session.project is not None else None

    def grade(xy):
        return sampler.sample(xy)

    limits = {(o.get(GUID), o.get("ridge_limit")): o for o in bpy.data.objects if o.get(KIND) == CLEARING_LIMIT}
    styled = {o.get(GUID): o for o in bpy.data.objects if o.get(KIND) == CLEARING_LINE}
    parent = view.collection("group:terrain")
    found = clearing.all_clearings(session.project) if parent is not None else []
    found = [el for el in found if session.clearings.shown(el)]  # (0.105.17: each row's eye)
    col = view.sub_collection("clearings", "Clearings", parent) if found else None
    n = 0
    for el in found:
        poly = shapely.segmentize(clearing.outline(el), 5.0 * soil_view.soils._ft(session.project))
        verts, edges = [], []
        plane = clearing.plane_of(el)  # (0.105.22: free floating or on a roof: drawn on its own plane)

        def on_it(xy, plane=plane):
            if plane is None:
                return grade(xy)
            xy = np.atleast_2d(np.asarray(xy, float))
            return xy[:, 0] * plane[0] + xy[:, 1] * plane[1] + plane[2]

        for ring in [poly.exterior, *poly.interiors]:
            if plane is None:
                pts = soil_view._on_ground(session, np.asarray(ring.coords)[:-1])
            else:
                xy = np.asarray(ring.coords)[:-1, :2]
                pts = np.column_stack([xy, on_it(xy) + session.project.origin[2]]) * session.scale
            n0 = len(verts)
            verts += pts.tolist()
            edges += [(n0 + k, n0 + (k + 1) % len(pts)) for k in range(len(pts))]
        obj = soil_view._mesh_object(session, f"Clearing {el.Name or ''}".strip(), CLEARING, verts, edges, [], col,
                                     soil_view._key(verts), (0.95, 0.45, 0.1, 1.0), el.GlobalId,
                                     have.pop(el.GlobalId, None))  # fmt: skip
        obj.show_in_front, obj.show_name = True, True
        obj.hide_select = False  # (0.100.0: picked from its list, reshaped with Tab, taken at Refresh)
        n += 1
        # 0.105.17 (Fen 261222: "the rails are just showing as wireframe, can you make them grease pencil colors
        # like the rail preview"): the clearing's own outline too, as a styled line over the wire that is reshaped
        ring = np.asarray(poly.exterior.coords)
        lo = linestyle.lines(session, f"Clearing outline {el.Name or ''}".strip(), "clearing", col,
                             polylines=[ring[:, :2]], old=styled.pop(el.GlobalId, None), ground=on_it,
                             tag={KIND: CLEARING_LINE, GUID: el.GlobalId})  # fmt: skip
        if lo is not None:
            lo.hide_select = lo.show_in_front = True  # (0.105.19: seen through the trees, as the rail preview is)
        # 0.105.15 (Fen 261222: "an outline where the solar banana 'daylights' the last bit of canopy"): a solar
        # clearing's limit of clearing, round it and the trees it cuts
        # 0.105.16 (Fen 261222: "the rails are just showing as wireframe, can you make them grease pencil colors like
        # the rail preview"): each limit a line of its own kind (ridge_core.linework), styled as the rail preview is
        for kind, label, lim in clearing.limits(session.project, el):
            step = 5.0 * soil_view.soils._ft(session.project)
            rings = [
                np.asarray(shapely.segmentize(g.exterior, step).coords)[:, :2] for g in shapely.get_parts(lim)
            ]  # fmt: skip (0.105.25: a ring each where trees stand apart)
            lo = linestyle.lines(session, f"{label} {el.Name or ''}".strip(),
                                 _limit_line(kind),
                                 col,
                                 polylines=rings, old=limits.pop((el.GlobalId, kind), None), ground=grade,
                                 tag={KIND: CLEARING_LIMIT, GUID: el.GlobalId, "ridge_limit": kind})  # fmt: skip
            if lo is not None:
                lo.hide_select = lo.show_in_front = True
    for obj in [*have.values(), *limits.values(), *styled.values()]:
        soil_view._remove(obj)
    return n


def _limit_line(kind: str) -> str:
    """The kind of line a solar clearing's limit is drawn as (Interface › Lines): the trees', the point cloud's,
    its Secondary sun's and each step of solar access (0.105.45)."""
    if kind.startswith("step:"):
        return "access_step_" + kind[len("step:") :]
    return {"trees": "clearing_limit", "second": "solar_secondary_limit"}.get(kind, "clearing_limit_cloud")


def clearing_object(ident):
    """A clearing's outline object in the view, or None (0.100.0)."""
    return next((o for o in bpy.data.objects if o.get(KIND) == CLEARING and o.get(GUID) == ident), None)


def take_clearing_edits(session) -> int:
    """Each clearing whose outline was reshaped in the view takes it (0.100.0, Site E, Fen 261220: "I dont see any
    shape to control clearing in Blender"): its points walked round in order, in plan. Returns how many."""
    import shapely

    from . import soil_view

    n = 0
    for o in [o for o in bpy.data.objects if o.get(KIND) == CLEARING and o.type == "MESH"]:
        me = o.data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        if soil_view._key(co.reshape(-1, 3).tolist()) == o.get("ridge_view_key") or len(me.vertices) < 3:
            continue
        nxt = {}
        for e in me.edges:
            a, b = e.vertices
            nxt.setdefault(a, []).append(b)
            nxt.setdefault(b, []).append(a)
        ring, prev, cur = [0], None, 0
        while True:
            step = next((q for q in nxt.get(cur, []) if q != prev), None)
            if step is None or step == 0 or len(ring) > len(me.vertices):
                break
            ring.append(step)
            prev, cur = cur, step
        world = [o.matrix_world @ me.vertices[i].co for i in ring]
        poly = shapely.make_valid(shapely.Polygon([(v.x / session.scale, v.y / session.scale) for v in world]))
        try:
            el = session.project.model.by_guid(o.get(GUID))
        except RuntimeError:
            continue
        if poly.is_empty or poly.area <= 0:
            continue
        session.clearings.set_clearing_outline(el.GlobalId, poly)  # (0.105.15: a solar one worked out again)
        o["ridge_view_key"] = ""  # (drawn again on the ground at Refresh)
        n += 1
    if n:
        session.ifc_dirty = True
    return n


def _clearing_key(project, sid) -> str:
    """What the clearings take out of the point clouds in state sid, as text (a change draws them again). As the
    core says it (0.105.15): while the clearings are held until Refresh it does not change, so nothing is drawn
    again for a setting that is still waiting."""
    from .ridge_core import clearing, phases

    if not clearing._applied(project):
        return ""
    pid = phases.phase_of_state(project, sid)
    cuts = sorted((k, tuple(sorted(v))) for k, v in clearing._solar_cuts(project).items())  # (0.93.0: their trees)
    return repr((pid, clearing.key(project, pid), cuts))


def _contour_objects(
    name,
    tiles,
    scale,
    class_cols,
    step,
    zoff=0.0,
    grid=None,
    cache=None,
    segments=None,
    extra_key="",
    session=None,
    smooth=True,
):
    """Contour lines for a block: one line object for the major contours and one for the minor (0.31, Fen 261205;
    until then one a class of RDG's 1', 2', 5', 10', 50'), each in its row's collection; drawn by the linework hub
    (0.33: lifted off the ground, so never hidden in it; cut to the section; Styled or Plain). With the major row
    off, the minor row has every contour, so the lines carry on where the majors were (Fen 261206).

    With grid (the source DEM), contours come from the full-resolution DEM with
    graded tiles patched in, so they are accurate on gentle slopes (where the
    0.25 ft simplified TIN would shift a contour sideways) and match QGIS.
    Results are cached in memory and on disk by tiles, DEM and interval."""
    from . import linestyle
    from .ridge_core.contours import ROWS, ContourClasses, is_major

    if session is None:
        from .session import SESSION as session
    major = major_interval()
    minor_all = not bool(getattr(bpy.context.scene, "ridge_contours_major", True))
    src = "dem" if grid is not None and grid.available else "ifc"
    over = _hardscape_lift(session)  # (0.58.0: over hardscape, above its top)
    hidden, hidden_key = _contours_hidden_under(session)  # (0.105.26: the draw order: under buildings, by default)
    extra_key = f"{extra_key}:{hidden_key}"
    keep, keep_key = _designed(session, tiles)  # (0.70.0: natural ground smoothed, the design never)
    # (0.77.0: the contour offset and the mesh the ground starts from)
    mesh = grid.mesh if src == "dem" else ""
    key = (f"{_view_key(tiles)}:{step:g}:{src}{mesh}:z1:c5:{major:g}:{int(minor_all)}{extra_key}:{over[1]}:{keep_key}"
           f":{contours_core.snap(session.project):g}")  # fmt: skip
    seg = lev = None
    out = []
    for row in ROWS:
        col = class_cols[row]
        oname = f"{name} {row}"
        obj = bpy.data.objects.get(oname)
        if obj is not None and obj.get("ridge_view_key") == key and oname in linestyle._SOURCE:
            if obj.name not in col.objects:
                view.link_only_to(obj, col)
            out.append(obj)
            continue
        if seg is None:
            if segments is not None:
                seg, lev = segments
            else:
                seg, lev = _contour_segments(
                    tiles, step, grid if src == "dem" else None, cache, key, contours_core.snap(session.project)
                )
            if smooth:
                seg, lev = _smoothed(session, seg, lev, keep)
            lev = ContourClasses.round_levels(lev, step)
        big = is_major(lev, major)
        pick = big if row == "major" else (np.ones(len(big), bool) if minor_all else ~big)
        part = np.asarray(seg, float)[pick] + (0.0, 0.0, zoff - session.project.origin[2])
        if hidden is not None and len(part):
            import shapely

            # 0.105.26 (Fen 261222: "Right now contours come through buildings and its very confusing"): a contour
            # is not drawn where it lies inside what the draw order puts over the contours (a building's outline)
            mid = part[:, :, :2].mean(axis=1)
            part = part[~shapely.contains_xy(hidden, mid[:, 0], mid[:, 1])]
        if over[1] != "[]" and len(part):
            # 0.58.0 (Fen 261213: "Ideally contours would show above hardscape"): where a contour runs under
            # hardscape it is drawn just above the hardscape's top
            lift, _key = over[0](part[:, :, :2].reshape(-1, 2))
            part = part.copy()
            part[:, :, 2] += lift.reshape(-1, 2)
        obj = linestyle.lines(session, oname, f"contour_{row}", col, segs=(part[:, 0], part[:, 1]), old=obj,
                              tag={"ridge_view_key": key, "ridge_kind": "contours", CONTOUR_CLASS: row})  # fmt: skip
        out.append(obj)
    return out


_HIDES: dict = {}  # what hides the contours, remembered while nothing is written (`_contours_hidden_under`)


def _contours_hidden_under(session):
    """(the ground covered by what the draw order puts over the contours, its key): the buildings' outlines while
    Structures is over Contours (Ridge's own order); (None, "") when nothing covers them. A hardscape over the
    contours is not here: the contours are lifted onto it (0.58.0)."""
    import hashlib

    import shapely

    from .ridge_core import draworder, fromscan, phases, pset_cache, structures

    p = session.project
    if p is None or not draworder.over(p, "structures", "contours"):
        return None, ""
    at = (id(p.model), pset_cache.writes(p.model), session.sid)
    if _HIDES.get("at") != at:
        parts = []
        pid = phases.phase_of_state(p, session.sid)
        for b in structures.buildings(p, session.sid):
            if structures.hidden(b) or not fromscan.standing(p, b, pid):
                continue
            try:
                g = fromscan.footprint(p, b, session.sid)
            except Exception as e:  # (one that can't be worked out hides nothing; said)
                ridge_log.caught(e, f"{b.Name}'s outline, to hide the contours under it")
                continue
            if g is None or g.is_empty:  # (a building made here has no walls' lines: the ground under its parts)
                under = [shapely.MultiPoint(np.asarray(sh["verts"], float)[:, :2]).convex_hull
                         for sh in fromscan.shapes(p, b, session.sid) if sh["kind"] != "opening"]  # fmt: skip
                g = shapely.union_all(under) if under else None
            if g is not None and not g.is_empty and g.area > 0:
                parts.append(g)
        cover = shapely.union_all(parts) if parts else None
        if cover is not None:
            shapely.prepare(cover)
        key = hashlib.sha1(cover.wkb).hexdigest()[:8] if cover is not None else ""
        _HIDES.clear()
        _HIDES.update(at=at, cover=cover, key=key)
    return _HIDES["cover"], _HIDES["key"]


def _designed(session, tiles):
    """(where this phase designed the ground within these tiles, its key): the contours outside it are smoothed
    (0.70.0, Fen 261215: "scalloped rough contours" on natural ground, as the DXF draws them). Only what lies in
    the block counts, so a change elsewhere doesn't draw its contours again. No tiles (the DEM's own ground round
    the graded tiles): all natural."""
    import shapely

    if not tiles:
        return None, "-"
    try:
        keep = session.rails.designed_ground()
        if keep is not None and not keep.is_empty:
            lo, hi = [], []
            for el in tiles.values():
                q = terrain.read_surface(el).points[:, :2]
                if len(q):
                    lo.append(q.min(axis=0))
                    hi.append(q.max(axis=0))
            keep = keep.intersection(shapely.box(*np.min(lo, axis=0), *np.max(hi, axis=0))) if lo else None
    except Exception as ridge_error:  # (never silently: then every contour smoothed)
        ridge_log.caught(ridge_error, "where the ground was designed (contours)")
        keep = None
    if keep is None or keep.is_empty:
        return None, "-"
    return keep, hashlib.sha1(shapely.set_precision(keep, 1e-3).wkb).hexdigest()[:10]


def _smoothed(session, seg, lev, keep):
    """The contour segments as drawn: natural ground smoothed (ridge_core.newcontours.smoothed_segments)."""
    from .ridge_core import newcontours

    if seg is None or not len(seg):
        return seg, lev
    try:
        ft = 0.3048 / session.project.length_unit.metres
        return newcontours.smoothed_segments(seg, lev, keep, ft)
    except Exception as ridge_error:  # (never silently: drawn as traced)
        ridge_log.caught(ridge_error, "smoothing the contours")
        return seg, lev


def _hardscape_lift(session):
    """(a function giving each point's lift over the hardscape, the key of what it is worked out from): see
    ridge_core.hardscape.contour_lift. The key is "[]" with no hardscape (nothing to do)."""
    from .ridge_core import hardscape

    try:
        _none, key = hardscape.contour_lift(session.project, session.sid, np.zeros((0, 2)))
    except Exception as ridge_error:  # (never silently: the contours drawn on the ground as before)
        ridge_log.caught(ridge_error, "contours over the hardscape")
        return (lambda xy: (np.zeros(len(xy)), "[]")), "[]"
    return (lambda xy: hardscape.contour_lift(session.project, session.sid, xy)), key


def major_interval() -> float:
    """The major contours' interval (0.31): Terrain's Major row."""
    return float(getattr(bpy.context.scene, "ridge_contours_major_every", 5.0) or 5.0)


CONTOUR_CLASS = "ridge_contour_class"


def _contour_segments(tiles, step, grid, cache, key, snap=None):
    """Contour segments for a block = its tiles' segments put together (each triangle
    belongs to one tile, so this is exact). Each tile's contours are cached on disk by
    the tile's id, interval and source, so unchanged tiles never recompute and finished
    and existing terrain share them."""
    segs, levs = [], []
    src = f"dem{grid.mesh}" if grid is not None else "ifc"  # (0.77.0: the mesh it starts from, and the offset)
    tag = "" if snap is None else f"-{snap:g}"
    for el in tiles.values():
        path = cache / f"ctile-{el.GlobalId}-{step:g}-{src}{tag}.npz" if cache is not None else None
        if path is not None and path.exists():
            z = np.load(path)
            segs.append(z["seg"])
            levs.append(z["lev"])
            continue
        if grid is not None and terrain.status_of(el) != "NEW":
            tin = grid.full_res_tile(el)
        else:
            tin = terrain.read_surface(el)
        seg, lev = terrain.contour_segments(tin.points, tin.triangles, step, snap=snap)
        seg, lev = seg.astype(np.float32), lev.astype(np.float32)
        if path is not None:
            np.savez(path, seg=seg, lev=lev)
        segs.append(seg)
        levs.append(lev)
    if not segs:
        return np.zeros((0, 2, 3)), np.zeros(0)
    return np.concatenate(segs).astype(float), np.concatenate(levs).astype(float)


def _translucent(name, rgba):
    mat = bpy.data.materials.get(name)
    if mat is not None:  # (its colour as Ridge's now: cut and fill were red and green before 0.22)
        _material(name, colour=rgba, recolour=True)
    if mat is None:
        mat = _material(name, colour=rgba)
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None and "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = rgba[3]
        mat.diffuse_color = rgba
        for attr, value in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            if hasattr(mat, attr):
                try:
                    setattr(mat, attr, value)
                    break
                except TypeError:
                    continue
    return mat


TERRAIN_COLOUR = (0.62, 0.6, 0.55)
CHANGE = 0.01  # smaller differences are rounding (coordinates are stored to 0.001), not grading


def _cut_fill_rgb(dz):
    """Blue for cut, brown for fill (0.22, Fen 261203: color-blind safe), clearly colored from the
    display threshold (smaller changes arrive as 0 and keep the terrain's own color), deepening to
    full at CUT_FILL_RANGE_FT: the same colors as QGIS and the reports (ridge_core.cutfill_colours;
    RDG report 0.6.6: no white wash)."""
    from .ridge_core import cutfill_colours

    dz = np.asarray(dz, float)
    rgb = cutfill_colours.rgb01(dz, CUT_FILL_RANGE_FT, CUT_FILL_FLOOR)
    return np.where((dz == 0)[:, None], np.array(TERRAIN_COLOUR), rgb)


CUT_FILL_BANDS = 6  # depth bands each way; Solid view shows one flat colour per band
BAND_ATTRIBUTE = "CutFillBand"


def _band_depths():
    """The depth each band stands for: band 0 unchanged, 1..N cut (shallow to deep), N+1..2N fill."""
    mid = (np.arange(CUT_FILL_BANDS) + 0.5) / CUT_FILL_BANDS * CUT_FILL_RANGE_FT
    return np.concatenate([[0.0], -mid, mid])


def cut_fill_bands(dz_faces):
    """Band number of each face from its depth of cut (-) or fill (+)."""
    dz = np.asarray(dz_faces, float)
    step = np.minimum((np.abs(dz) / CUT_FILL_RANGE_FT * CUT_FILL_BANDS).astype(np.int32), CUT_FILL_BANDS - 1) + 1
    return np.where(dz == 0, 0, np.where(dz < 0, step, step + CUT_FILL_BANDS)).astype(np.int32)


def _cut_fill_colours(me, dz):
    """Store the cut/fill display on a terrain mesh, two ways, because Blender's viewport modes
    read color from different places (RDG report 261120: in Solid view only the pad solids
    showed, the terrain stayed gray):

    - 'CutFill', a color per vertex, read by the material's nodes: the smooth gradient seen in
      Material Preview and Rendered view;
    - 'CutFillBand', a band number per face, which picks one of the banded materials whose
      plain viewport color is what Solid view draws."""
    cols = np.column_stack([_cut_fill_rgb(dz), np.ones(len(dz))]).astype(np.float32)
    attr = me.color_attributes.get("CutFill") or me.color_attributes.new("CutFill", "FLOAT_COLOR", "POINT")
    attr.data.foreach_set("color", cols.ravel())
    corners = np.zeros(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", corners)
    faces = np.asarray(dz, float)[corners].reshape(-1, 3)  # terrain meshes are all triangles
    changed = (faces != 0).any(axis=1)
    depth = np.where(changed, faces.sum(axis=1) / np.maximum((faces != 0).sum(axis=1), 1), 0.0)
    band = me.attributes.get(BAND_ATTRIBUTE) or me.attributes.new(BAND_ATTRIBUTE, "INT", "FACE")
    band.data.foreach_set("value", cut_fill_bands(depth))


def _material(name, attribute=None, colour=(0.62, 0.6, 0.55, 1.0), recolour=False):
    """A material of Ridge's (made once, then found by its name). recolour: an existing one takes
    the color given (Ridge's own colors that changed: cut and fill, 0.22)."""
    mat = bpy.data.materials.get(name)
    if (
        mat is not None
        and recolour
        and tuple(round(c, 4) for c in mat.diffuse_color) != tuple(round(c, 4) for c in colour)
    ):
        mat.diffuse_color = colour
        bsdf = mat.node_tree.nodes.get("Principled BSDF") if getattr(mat, "node_tree", None) else None
        if bsdf is not None and not attribute and not bsdf.inputs["Base Color"].is_linked:
            bsdf.inputs["Base Color"].default_value = colour
    if mat is None:
        mat = bpy.data.materials.new(name)
        if getattr(mat, "node_tree", None) is None:  # Blender < 5 needs nodes switched on
            mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if attribute and bsdf is not None:
            node = mat.node_tree.nodes.new("ShaderNodeAttribute")
            node.attribute_name = attribute
            mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        elif bsdf is not None:
            bsdf.inputs["Base Color"].default_value = colour
        mat.diffuse_color = colour
    return mat


TERRAIN_LOOKS = {  # Ridge's own terrain materials to choose from (Fen 261125), besides any in the file
    "Ridge terrain": (0.62, 0.6, 0.55, 1.0),
    "Ridge terrain: earth": (0.45, 0.33, 0.22, 1.0),
    "Ridge terrain: grass": (0.30, 0.42, 0.20, 1.0),
    "Ridge terrain: clay": (0.80, 0.55, 0.40, 1.0),
}


def terrain_material():
    """The terrain's material: the one chosen in Advanced (Terrain), else Ridge's gray (Fen 261125:
    "an option to select a different material for the terrain, so it's visually distinct")."""
    for name, colour in TERRAIN_LOOKS.items():
        _material(name, colour=colour)  # (Ridge's own, always there to choose from)
    chosen = getattr(bpy.context.scene, "ridge_terrain_material", None)
    return chosen if chosen is not None else _material("Ridge terrain")


SLOPE_MAT = "Ridge slope"


def slope_material():
    """Slope Analysis (0.18.7, Fen 261201): the terrain colored by its slope from each point's
    normal (slope % = tan(acos(|nz|)) × 100), through a color ramp of constant steps at the
    project's breaks: a hard change of color as a slope passes a break, never a fade."""
    from .ridge_core import slope
    from .session import SESSION

    b = slope.breaks(SESSION.project) if SESSION.project is not None else list(slope.DEFAULT)
    hidden = SESSION.slope.slope_hidden() if SESSION.project is not None else set()
    plain = "#" + "".join(f"{round(c * 255):02x}" for c in TERRAIN_COLOUR)
    b = [(u, plain if i in hidden else c) for i, (u, c) in enumerate(b)]  # (its eye off: the plain terrain)
    ups = [u for u, _c in b if u is not None]
    top = max(100.0, (ups[-1] * 2.0) if ups else 100.0)  # (the ramp's 0..1 is 0..top %)
    key = repr((b, top))
    mat = bpy.data.materials.get(SLOPE_MAT)
    if mat is not None and mat.get("ridge_key") == key:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(SLOPE_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    n, lk = nt.nodes, nt.links.new
    geo = n.new("ShaderNodeNewGeometry")
    sep = n.new("ShaderNodeSeparateXYZ")
    ab = n.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    ac = n.new("ShaderNodeMath")
    ac.operation = "ARCCOSINE"
    tn = n.new("ShaderNodeMath")
    tn.operation = "TANGENT"
    fac = n.new("ShaderNodeMath")  # slope fraction (tan) → 0..1 of the ramp: × 100 / top
    fac.operation = "MULTIPLY"
    fac.inputs[1].default_value = 100.0 / top
    fac.use_clamp = True
    ramp = n.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"  # hard breaks (Fen: "not fade")
    els = cr.elements
    while len(els) > 1:
        els.remove(els[-1])
    els[0].position = 0.0

    def lin(c):  # the colours are as seen (sRGB, as QGIS draws them); the ramp works in linear
        return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in slope.rgb(c))

    els[0].color = (*lin(b[0][1]), 1.0)
    for (u, _c), (_u2, c2) in zip(b, b[1:], strict=False):
        e = els.new(min(float(u) / top, 1.0))
        e.color = (*lin(c2), 1.0)
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 1.0
    out = n.new("ShaderNodeOutputMaterial")
    lk(geo.outputs["Normal"], sep.inputs["Vector"])
    lk(sep.outputs["Z"], ab.inputs[0])
    lk(ab.outputs["Value"], ac.inputs[0])
    lk(ac.outputs["Value"], tn.inputs[0])
    lk(tn.outputs["Value"], fac.inputs[0])
    lk(fac.outputs["Value"], ramp.inputs["Fac"])
    lk(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    lk(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat.diffuse_color = (*slope.rgb(b[0][1]), 1.0)
    mat["ridge_key"] = key
    return mat


ELEVATION_MAT = "Ridge elevation"


def terrain_z_range(surroundings: bool = False):
    """(lowest, highest) Z of the terrain objects shown, in Blender's units, or None without any. 0.81.0 (Fen 261217:
    "color by elevation doesnt seem to be working"): the surroundings left out (on Site A they ran from 300 to
    405 m, the site 315 to 333: the site was all one colour); they take the colours at the ends. Only surroundings
    shown: theirs."""
    low, high = None, None
    for obj in bpy.data.objects:
        if str(obj.get("ridge_kind") or "").startswith("terrain") and obj.type == "MESH" and len(obj.data.vertices):
            if obj.hide_viewport or not obj.visible_get():
                continue
            if not surroundings and obj.get("ridge_zone") == "background":
                continue
            co = np.empty(len(obj.data.vertices) * 3)
            obj.data.vertices.foreach_get("co", co)
            z = co[2::3] * obj.scale[2] + obj.location[2]
            low = float(z.min()) if low is None else min(low, float(z.min()))
            high = float(z.max()) if high is None else max(high, float(z.max()))
    return None if low is None else (low, high)


def elevation_material():
    """The terrain colored by its elevation (0.26, Fen 261204): each point's height, from the
    lowest ground shown to the highest, through the project's five colors, blending evenly. By
    its place in the world, so every terrain object shares one scale and nothing is stored on a mesh."""
    from .ridge_core import elevation
    from .session import SESSION

    stops = SESSION.elevation.elevation_stops() if SESSION.project is not None else list(elevation.DEFAULT)
    zr = terrain_z_range() or terrain_z_range(surroundings=True) or (0.0, 1.0)
    key = repr((stops, round(zr[0], 3), round(zr[1], 3)))
    mat = bpy.data.materials.get(ELEVATION_MAT)
    if mat is not None and mat.get("ridge_key") == key:
        return mat
    if mat is None:
        mat = bpy.data.materials.new(ELEVATION_MAT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    n, lk = nt.nodes, nt.links.new
    geo, sep, rng = n.new("ShaderNodeNewGeometry"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeMapRange")
    lk(geo.outputs["Position"], sep.inputs[0])
    lk(sep.outputs["Z"], rng.inputs["Value"])
    rng.clamp = True
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = zr[0], max(zr[1], zr[0] + 1e-6)
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "LINEAR"
    els = ramp.color_ramp.elements
    while len(els) > 1:
        els.remove(els[-1])
    for k, c in enumerate(stops):
        e = els[0] if k == 0 else els.new(k / (len(stops) - 1))
        e.position, e.color = k / (len(stops) - 1), (*elevation.rgb(c), 1.0)
    lk(rng.outputs[0], ramp.inputs[0])
    bsdf, out = n.new("ShaderNodeBsdfPrincipled"), n.new("ShaderNodeOutputMaterial")
    bsdf.inputs["Roughness"].default_value = 0.9
    lk(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    lk(bsdf.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (*elevation.colour_at(0.5, stops), 1.0)  # (Solid view shows one colour: the middle one)
    mat["ridge_key"] = key
    return mat


def apply_terrain_material_all(recut: bool = True):
    """The chosen material on every terrain object now (its picker changed). recut: a cutting section's
    copies are made again as the terrain looks now (0.37: they kept the look they were copied with); the
    ground stage, which colors before it cuts, passes False."""
    cut_fill = bool(getattr(bpy.context.scene, "ridge_cutfill", False))
    for obj in bpy.data.objects:
        if str(obj.get("ridge_kind") or "").startswith(("terrain", "background")) and obj.type == "MESH":
            apply_terrain_material(obj, cut_fill)
    if recut:
        from . import stage
        from .session import SESSION

        if SESSION.project is not None and SESSION.sections.section_cutting and not stage.busy():
            stage.update(SESSION)


def cut_fill_materials():
    """The banded cut/fill materials, in band order. Each reads the smooth 'CutFill' colors in
    its nodes and carries its band's color as the plain viewport color."""
    depths = _band_depths()
    rgb = _cut_fill_rgb(depths)
    out = []
    for i, (d, c) in enumerate(zip(depths, rgb)):
        name = "Ridge cut/fill" if i == 0 else f"Ridge {'cut' if d < 0 else 'fill'} {abs(d):.2f}"
        out.append(_material(name, "CutFill", colour=(float(c[0]), float(c[1]), float(c[2]), 1.0), recolour=True))
    return out


def apply_terrain_material(obj, cut_fill: bool):
    """Show cut/fill colors or plain terrain on a terrain object, in every viewport mode.

    0.50 (review 261211): only what differs is changed. Every update of the view used to take each terrain mesh's
    materials off and put them back, changed or not (something for a live viewport to react to each time), and
    asked Blender for an active color index of -1, which it refuses with a line in the console (two a mesh, every
    update). The cuts colored by soil horizon are a mesh of their own now (soil_view.colour_cuts): the terrain's
    material has nothing to do with them."""
    me = obj.data
    wet = False
    if bool(getattr(bpy.context.scene, "ridge_wetness", False)):  # (0.66.0) the Wetness Index QGIS saved
        from . import wetness_view
        from .session import SESSION

        try:
            wet = wetness_view.colour(obj, SESSION)
        except Exception as ridge_error:  # (said: the terrain as it is otherwise)
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "Wetness Index on the terrain")
    slopes = not wet and bool(getattr(bpy.context.scene, "ridge_slope", False))  # Slope Analysis first (0.18.7)
    show = not slopes and cut_fill and "CutFill" in me.color_attributes and BAND_ATTRIBUTE in me.attributes
    by_height = bool(getattr(bpy.context.scene, "ridge_elevation", False))  # (0.26; Slope Analysis first)
    show = show and not by_height
    if wet:
        from . import wetness_view

        want = [wetness_view.material()]
        show = False
    elif slopes:
        want = [slope_material()]
    elif by_height:
        want = [elevation_material()]
    elif show:
        want = list(cut_fill_materials())
    else:
        from . import textures_view  # (0.95.0: its photo-real texture, Terrain › Texture)
        from .session import SESSION

        chosen = textures_view.terrain_material(SESSION)
        want = [chosen or terrain_material()]
        if chosen is not None and "ridge_texture" not in chosen and chosen.name != textures_view.SEASON_MAT:
            textures_view.ensure_uv(obj, SESSION)  # (0.96.0: a material of the person's own keeps its real size)
    index = np.zeros(len(me.polygons), np.int32)
    if show:
        me.attributes[BAND_ATTRIBUTE].data.foreach_get("value", index)
    changed = False
    if [m for m in me.materials] != want:
        me.materials.clear()
        for mat in want:
            me.materials.append(mat)
        changed = True
    if len(me.polygons):
        have = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", have)
        if not np.array_equal(have, index):
            me.polygons.foreach_set("material_index", index)
            changed = True
    if changed:
        me.update()
    if "CutFill" in me.color_attributes:
        active = me.color_attributes["CutFill"] if show else None
        if me.color_attributes.active_color != active:
            me.color_attributes.active_color = active


def plant_mesh(t, scale, status="", cache=None, level=None, variant=None, name=None):
    """A plant's mesh at a level (Plants show, or a Planting Area's own Level: Fen 261130):
    Complex, its type's Complex model when it has one; Billboard, one plane with its image
    (0.18.6); else (and failing those) the type's IFC body (its Simple model, textured with its
    image when it has one, or Ridge's proxy). variant: "leaves", "bare" (no leaves: the season) or
    "dead" (a Killed plant is dead)."""
    from . import plant_looks
    from .session import SESSION

    level = level or getattr(bpy.context.scene, "ridge_plant_level", "SIMPLE")
    if level == "BY_DISTANCE":  # (until its distance is known: the middle level; plant_looks.update_lod)
        level = getattr(bpy.context.scene, "ridge_lod_mid_level", "SIMPLE")
    if status == "Kill" and not str(variant or "").startswith("dead"):
        variant = "dead2"
    variant = variant or "leaves"
    key = (name or (t.Name if t else "Unknown"), level, variant)  # (name: the kind's, when the caller has it)
    if cache is not None and key in cache:
        return cache[key]
    me = None
    look = plant_looks.image_variant(variant, t)  # (the simpler levels: the picture of that look)
    if variant in plant_looks.IN_COLOUR and level in plant_looks.OUTLINED:
        look = plant_looks.IN_COLOUR[variant]  # (0.26: an outlined plant in its bloom or fruit colour)
    if level == "COMPLEX":
        from . import plant_models

        if t is not None and SESSION.project is not None and plant_models.model_mesh(t) is None:
            plant_models.load_from_project(SESSION, t)  # (a colleague took it: in the project's folder)
        me = plant_models.model_mesh(t, status, variant)
        scene = bpy.context.scene
        if me is not None and getattr(scene, "ridge_complex_light", False) and not plant_looks._RENDER[0]:
            me = plant_models.light_mesh(me, scene.ridge_complex_light_keep)  # (0.25: lighter in the viewport)
    ok = t is not None and SESSION.project is not None
    if me is None and level == "BILLBOARD" and ok:
        me = plant_looks.billboard(SESSION, t, look)
    if me is None and level == "BILLBOARD_360" and ok:
        me = plant_looks.billboard_views(SESSION, t, "leaves")
    if me is None and level == "BILLBOARD_OUTLINE" and ok:
        me = plant_looks.billboard_outline(SESSION, t, look)
    if me is None:
        me = _species_mesh(t, scale)
        if ok and level == "SIMPLE_OUTLINE":
            me = plant_looks.outlined(me, SESSION, t, look)
        elif ok:
            me = plant_looks.textured(me, SESSION, t, look)
    if cache is not None:
        cache[key] = me
    return me


def _species_mesh(t, scale):
    """The type's IFC Body as a mesh, made once and remade when the Body changes (its Simple model
    replacing Ridge's proxy, 0.15)."""
    import hashlib

    name = f"Ridge species: {t.Name if t else 'Unknown'}"
    me = bpy.data.meshes.get(name)
    for rm in (t.RepresentationMaps or []) if t else []:
        rep = rm.MappedRepresentation
        if rep.RepresentationIdentifier != "Body":
            continue
        for item in rep.Items:
            if item.is_a("IfcTriangulatedFaceSet"):
                pts = np.array(item.Coordinates.CoordList) * scale
                tris = np.array(item.CoordIndex) - 1
                key = hashlib.sha1(np.round(pts, 4).tobytes() + np.asarray(tris, np.int64).tobytes()).hexdigest()[:12]
                if me is not None and me.get("ridge_body_key") == key:
                    return me
                new = build_mesh(name, pts, tris)
                new.shade_flat()
                new["ridge_body_key"] = key
                if me is not None:  # every plant of the type takes the new one
                    me.user_remap(new)
                    bpy.data.meshes.remove(me)
                    new.name = name
                return new
    if me is not None:
        return me
    return build_mesh(name, np.zeros((3, 3)), np.array([[0, 1, 2]]))


def _read_ground_under(path, n):
    """The kept ground heights under a cloud's n points, or None (no file, another count, unreadable)."""
    try:
        if path is not None and path.exists():
            z = np.load(path)
            if z.shape == (n,):
                return z.astype(float)
    except (OSError, ValueError) as e:  # never silently: looked up again
        ridge_log.caught(e, "reading the kept ground under a point cloud")
    return None


def _write_ground_under(path, ground) -> None:
    """Kept for the next time the file is opened; the same cloud's older ones (another terrain) removed."""
    if path is None:
        return
    try:
        stem = path.name.rsplit("-", 1)[0]
        for old in path.parent.glob(f"{stem}-*.npy"):
            old.unlink()
        np.save(path, np.asarray(ground, np.float32))
    except OSError as e:  # never silently; the view is drawn all the same
        ridge_log.caught(e, "keeping the ground under a point cloud")


def _same_curves(a, b) -> bool:
    """Two curves hold the same splines (kind, closed, every point and handle as Blender keeps them)."""
    if a is None or b is None or len(a.splines) != len(b.splines) or a.dimensions != b.dimensions:
        return False
    for x, y in zip(a.splines, b.splines):
        if x.type != y.type or x.use_cyclic_u != y.use_cyclic_u:
            return False
        if x.type == "BEZIER":
            if len(x.bezier_points) != len(y.bezier_points):
                return False
            for attr in ("co", "handle_left", "handle_right"):
                u, v = np.empty(len(x.bezier_points) * 3, np.float32), np.empty(len(y.bezier_points) * 3, np.float32)
                x.bezier_points.foreach_get(attr, u)
                y.bezier_points.foreach_get(attr, v)
                if not np.array_equal(u, v):
                    return False
            continue
        if len(x.points) != len(y.points):
            return False
        u, v = np.empty(len(x.points) * 4, np.float32), np.empty(len(y.points) * 4, np.float32)
        x.points.foreach_get("co", u)
        y.points.foreach_get("co", v)
        if not np.array_equal(u, v):
            return False
    return True


def _same_edges(a, b) -> bool:
    """Two meshes of loose edges hold the same points and edges."""
    if a is None or b is None or len(a.vertices) != len(b.vertices) or len(a.edges) != len(b.edges):
        return False
    u, v = np.empty(len(a.vertices) * 3, np.float32), np.empty(len(b.vertices) * 3, np.float32)
    a.vertices.foreach_get("co", u)
    b.vertices.foreach_get("co", v)
    if not np.array_equal(u, v):
        return False
    u, v = np.empty(len(a.edges) * 2, np.int32), np.empty(len(b.edges) * 2, np.int32)
    a.edges.foreach_get("vertices", u)
    b.edges.foreach_get("vertices", v)
    return bool(np.array_equal(u, v))


def _put_data(obj, data, name, pool, same):
    """An object Ridge draws given what it now shows (0.51, principle 15; review of 0.48, B5). The same as it
    holds: nothing is touched (no new datablock for Blender to work through, nothing selected or being edited
    lost). Different: the old data goes first, so the new takes the plain name; made while the old still
    existed, it was called "….001", the object after it, and the next redraw swapped the names back. Returns
    the object (new when there was none)."""
    if obj is not None and obj.data is not None and same(obj.data, data):
        pool.remove(data)
        return obj
    if obj is None:
        data.name = name
        return bpy.data.objects.new(name, data)
    old, obj.data = obj.data, data
    if old is not None and old.users == 0:
        pool.remove(old)
    data.name = name
    if obj.name != name and bpy.data.objects.get(name) is None:
        obj.name = name
    return obj


def _remove_object(obj):
    data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and getattr(data, "users", 1) == 0:
        for coll in (bpy.data.pointclouds, bpy.data.meshes, bpy.data.curves):
            try:
                coll.remove(data)
                break
            except (TypeError, RuntimeError, ReferenceError):
                continue


def _point_cloud_material():
    mat = bpy.data.materials.get("Ridge point cloud")
    if mat is None:
        mat = bpy.data.materials.new("Ridge point cloud")
        if getattr(mat, "node_tree", None) is None:  # Blender < 5 needs nodes switched on
            mat.use_nodes = True
        nt = mat.node_tree
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = "Col"
        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf is not None:
            nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


OVERLAY = "Contours Overlay"


def draw_contours_overlay(session):
    """Contours Overlay (0.18.8, Fen 261201): another terrain's contours, plain black edges like the
    normal contours, in the terrain's collection; gone while None."""
    obj = next((o for o in bpy.data.objects if o.get(KIND) == "contours_overlay"), None)
    segs, _lev = session.contours.contours_overlay_segments(contour_interval())
    if not len(segs):
        if obj is not None:
            _remove_object(obj)
        return None
    sc, oh = session.scale, session.project.origin[2]
    pts = ((segs + (0.0, 0.0, oh + 0.02)) * sc).reshape(-1, 3)
    me = bpy.data.meshes.new(OVERLAY)
    me.vertices.add(len(pts))
    me.vertices.foreach_set("co", pts.astype(np.float32).ravel())
    n = len(segs)
    me.edges.add(n)
    me.edges.foreach_set("vertices", np.arange(2 * n, dtype=np.int32))
    me.update()
    if obj is None:
        obj = bpy.data.objects.new(OVERLAY, me)
        view.link_only_to(obj, view.collection("group:terrain"))
    else:
        old = obj.data
        obj.data = me
        if old is not None and old.users == 0:
            bpy.data.meshes.remove(old)
    obj[KIND] = "contours_overlay"
    obj.color = (0.0, 0.0, 0.0, 1.0)
    return obj


NEW_CONTOURS = "New Contours"


def _joined_runs(pts) -> list:
    """Segments (n, 2, 3) one after another as runs of points: a segment that starts where the one before ended
    carries the run on."""
    runs, cur = [], []
    for a, b in pts:
        if cur and np.allclose(cur[-1], a, atol=1e-6):
            cur.append(b)
        else:
            if len(cur) >= 2:
                runs.append(np.array(cur))
            cur = [a, b]
    if len(cur) >= 2:
        runs.append(np.array(cur))
    return runs


def draw_new_contours(session):
    """New Contours (0.18.6, Fen 261130): the contours that changed, one curve object, thick and
    red, in the terrain's collection; gone while off."""
    name = NEW_CONTOURS
    obj = next((o for o in bpy.data.objects if o.get(KIND) == "new_contours"), None)
    segs, _lev = session.contours.new_contours()
    if not len(segs):
        if obj is not None:
            _remove_object(obj)
        return None
    sc, oh = session.scale, session.project.origin[2]
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.12 * sc  # (thick: about 3 inches round)
    segs = np.asarray(segs, float).copy()
    over = _hardscape_lift(session)  # (0.61.0, Fen 261214: "the contours to show above hardscape", these too)
    if over[1] != "[]":
        lift, _key = over[0](segs[:, :, :2].reshape(-1, 2))
        segs[:, :, 2] += lift.reshape(-1, 2)
    pts = (segs + (0.0, 0.0, oh + 0.05)) * sc
    for line in _joined_runs(pts):  # (0.60.2: whole lines, one spline each)
        sp = cu.splines.new("POLY")
        sp.points.add(len(line) - 1)
        sp.points.foreach_set("co", np.column_stack([line, np.ones(len(line))]).astype(np.float32).ravel())
    mat = bpy.data.materials.get("Ridge new contours") or bpy.data.materials.new("Ridge new contours")
    mat.diffuse_color = (0.9, 0.05, 0.05, 1.0)
    if getattr(mat, "node_tree", None) is None:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.9, 0.05, 0.05, 1.0)
    cu.materials.append(mat)
    if obj is None:
        obj = bpy.data.objects.new(name, cu)
        view.link_only_to(obj, view.collection("group:terrain"))
    else:
        old = obj.data
        obj.data = cu
        if old is not None and old.users == 0:
            bpy.data.curves.remove(old)
    obj[KIND] = "new_contours"
    obj.color = (0.9, 0.05, 0.05, 1.0)
    return obj


MESH_GN = "Ridge point cloud mesh"


def cloud_view(session, obj, prm) -> None:
    """A point cloud shown as the IFC says (0.18.6, Fen 261130): its points at their size, or a
    mesh made from them (Geometry Nodes: points to a volume, its surface a mesh, colored by the
    nearest point, or with a chosen material)."""
    sc = session.scale
    size = float(prm["PointSize"]) * sc
    if abs(float(getattr(obj, "ridge_point_size", 0.0)) - size) > 1e-9:
        obj.ridge_point_size = size  # (redraws its points)
    mod = obj.modifiers.get(MESH_GN)
    if prm["ShowAs"] != "mesh":
        if mod is not None:
            obj.modifiers.remove(mod)
        return
    ng = _cloud_mesh_group(obj.get(GUID) or obj.name)
    nodes = ng.nodes
    p2v = next(n for n in nodes if n.bl_idname == "GeometryNodePointsToVolume")
    by_size(p2v)
    voxel = mesh_voxel(obj, float(prm["VoxelSize"]) * sc)
    if voxel > float(prm["VoxelSize"]) * sc * 1.001:  # said under the list, with what was asked
        from .ridge_core import panel

        u = panel.unit_text(session.project)
        msg = (f"{obj.name}: mesh made with {voxel / sc:.1f} {u} voxels (not {float(prm['VoxelSize']):g} {u}) "
               "to keep it light")  # fmt: skip
        msgs = getattr(session, "point_cloud_messages", None)
        if isinstance(msgs, list) and msg not in msgs:
            msgs.append(msg)
    radius = max(float(prm["Radius"]) * sc, voxel)  # (smaller than a voxel: holes)
    for name, value in (("Voxel Size", voxel), ("Radius", radius), ("Density", 1.0)):
        if name in p2v.inputs:
            p2v.inputs[name].default_value = value
    v2m = next(n for n in nodes if n.bl_idname == "GeometryNodeVolumeToMesh")
    if "Threshold" in v2m.inputs:
        v2m.inputs["Threshold"].default_value = float(prm["Threshold"])
    sm = next(n for n in nodes if n.bl_idname == "GeometryNodeSetMaterial")
    mat = bpy.data.materials.get(prm["MeshMaterial"]) if prm["MeshMaterial"] else None
    sm.inputs["Material"].default_value = mat or _point_cloud_material()
    if mod is None:
        mod = obj.modifiers.new(MESH_GN, "NODES")
    if mod.node_group is not ng:
        mod.node_group = ng


# The mesh of a cloud is kept to about this many filled voxels (Fen 261201: his 2 million points at
# 1 ft made a mesh too big for memory: 1.2 m voxels already gave 4.5 million faces); past it the
# voxels are made larger, and the panel says so.
MESH_CELLS = 1_300_000


def mesh_voxel(obj, wanted: float) -> float:
    """The voxel size a cloud's mesh is made with: the one asked for, doubled until its points fill
    at most MESH_CELLS voxels. Remembered with the object for its point count and the size asked."""
    pc = getattr(obj, "data", None)
    n = len(pc.points) if pc is not None and hasattr(pc, "points") else 0
    key = f"{n}:{wanted:.6f}"
    if obj.get("ridge_mesh_key") == key:
        return float(obj["ridge_mesh_voxel"])
    voxel = wanted
    if n > MESH_CELLS:
        xyz = np.empty(n * 3, np.float32)
        pc.attributes["position"].data.foreach_get("vector", xyz)
        xyz = xyz.reshape(-1, 3)
        while len(np.unique(np.floor(xyz / voxel).astype(np.int64), axis=0)) > MESH_CELLS:
            voxel *= 2.0
    obj["ridge_mesh_key"], obj["ridge_mesh_voxel"] = key, voxel
    return voxel


def by_size(node) -> None:
    """Points to Volume by its Voxel Size, not by a number of voxels across. Blender 4.1+ made the
    mode an input ("Resolution Mode": Amount or Size); it was left at Amount, 64 voxels across the
    whole cloud, so Fen's (Fen 261201) became a few 13 m blocks whatever the Voxel Size said."""
    sock = node.inputs.get("Resolution Mode") if hasattr(node.inputs, "get") else None
    if sock is not None:
        sock.default_value = "Size"
        return
    try:  # (Blender before 4.1: a property of the node)
        node.resolution_mode = "VOXEL_SIZE"
    except (AttributeError, TypeError) as ridge_error:
        ridge_log.caught(ridge_error, "the point cloud mesh's voxel size")


MESH_GN_VERSION = 2  # 0.82.0: the colours sampled from a mesh of the points made in the same evaluation


def _cloud_mesh_group(tag):
    """The node group that shows a cloud as a mesh (one per cloud). 0.82.0 (Fen 261216: Blender 5.3 crashed toggling
    Sections and the Work Area with a cloud shown as Mesh, inside Sample Nearest's search of the cloud's points, which
    read points already freed): the colours are sampled from the points turned into a mesh's vertices within the same
    evaluation, a geometry of its own whose search is never shared with the cloud's copies or what was cut from them.
    A group made before is made again."""
    name = f"{MESH_GN}: {tag}"
    ng = bpy.data.node_groups.get(name)
    if ng is not None and ng.get("ridge_version") == MESH_GN_VERSION:
        return ng
    if ng is not None:
        bpy.data.node_groups.remove(ng)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng["ridge_version"] = MESH_GN_VERSION
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n, lk = ng.nodes, ng.links.new
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    p2v = n.new("GeometryNodePointsToVolume")
    v2m = n.new("GeometryNodeVolumeToMesh")
    # each vertex of the mesh coloured as its nearest point ("Col", what the material reads)
    near = n.new("GeometryNodeSampleNearest")
    col = n.new("GeometryNodeInputNamedAttribute")
    col.data_type = "FLOAT_COLOR"
    col.inputs["Name"].default_value = "Col"
    idx = n.new("GeometryNodeSampleIndex")
    idx.data_type = "FLOAT_COLOR"
    store = n.new("GeometryNodeStoreNamedAttribute")
    store.data_type = "FLOAT_COLOR"
    store.inputs["Name"].default_value = "Col"
    sm = n.new("GeometryNodeSetMaterial")
    lk(gi.outputs["Geometry"], p2v.inputs["Points"])
    lk(p2v.outputs["Volume"], v2m.inputs["Volume"])
    verts = n.new("GeometryNodePointsToVertices")  # (0.82.0: a geometry of this evaluation's own to search)
    lk(gi.outputs["Geometry"], verts.inputs["Points"])
    lk(verts.outputs["Mesh"], near.inputs["Geometry"])
    lk(verts.outputs["Mesh"], idx.inputs["Geometry"])
    lk(col.outputs["Attribute"], idx.inputs["Value"])
    lk(near.outputs["Index"], idx.inputs["Index"])
    lk(v2m.outputs["Mesh"], store.inputs["Geometry"])
    lk(idx.outputs["Value"], store.inputs["Value"])
    lk(store.outputs["Geometry"], sm.inputs["Geometry"])
    lk(sm.outputs["Geometry"], go.inputs["Geometry"])
    return ng


def set_point_size(obj) -> None:
    """Draw a point cloud's points at its Point size (0: automatic, from the point spacing)."""
    pc = getattr(obj, "data", None)
    if pc is None or not isinstance(pc, bpy.types.PointCloud) or "radius" not in pc.attributes:
        return
    size = float(getattr(obj, "ridge_point_size", 0.0) or 0.0)
    auto = float(obj.get("ridge_auto_radius", 0.0))
    radius = size / 2 if size > 0 else auto
    if radius <= 0:
        return
    rad = pc.attributes["radius"]
    rad.data.foreach_set("value", np.full(len(rad.data), radius, np.float32))
    pc.update_tag()


TREE_CLOUD = "pointcloud:tree"  # 0.33: one tree's points, an object of its own
TREE_ID = "ridge_tree_id"


def _tree_clouds(session, col, guid, label, xyz, rgb, tid, prm) -> int:
    """Ridge Points' labeled cloud: each tree's points an object of its own (Fen 261206: selecting by TreeID
    selects the whole tree), in a collection under the cloud's. Returns how many."""
    have = {o.get(TREE_ID): o for o in bpy.data.objects if o.get(KIND) == TREE_CLOUD and o.get(GUID) == guid}
    sub = None
    n = 0
    if len(tid):
        sub = view.sub_collection(f"trees:{guid}", f"{label} trees", col)
        order = np.argsort(tid, kind="stable")
        ids, starts = np.unique(tid[order], return_index=True)
        ends = np.r_[starts[1:], len(order)]
        oz, sc = session.project.origin[2], session.scale
        for t, a, b in zip(ids.tolist(), starts, ends):
            sel = order[a:b]
            obj = _point_cloud_object(f"Tree {t} points", (xyz[sel] + (0.0, 0.0, oz)) * sc,
                                      rgb[sel] if rgb is not None else None, have.pop(int(t), None))  # fmt: skip
            if obj.name not in sub.objects:
                sub.objects.link(obj)
            obj[KIND], obj[GUID], obj[TREE_ID] = TREE_CLOUD, guid, int(t)
            cloud_view(session, obj, prm)
            n += 1
    for obj in have.values():
        _remove_object(obj)
    return n


def _point_cloud_object(name, xyz, rgb, obj=None, radius_scale=1.0):
    """A native Blender point cloud with per-point color (scan RGB, or by height)."""
    n = len(xyz)
    pc = bpy.data.pointclouds.new(name)
    pc.resize(n)
    if n:  # (0.90.0, Fen 261217: a cloud with no points has no "position" at all; it stopped the whole view)
        pc.attributes["position"].data.foreach_set("vector", np.asarray(xyz, np.float32).ravel())
    if rgb is None or not n:  # no scan colour: shade by height
        z = np.asarray(xyz, float).reshape(-1, 3)[:, 2]
        t = (z - z.min()) / max(float(np.ptp(z)), 1e-6) if n else z
        rgb = np.column_stack([0.25 + 0.6 * t, 0.45 + 0.35 * t, 0.3 + 0.2 * (1 - t)])
    col = pc.attributes.new("Col", "FLOAT_COLOR", "POINT")
    col.data.foreach_set("color", np.column_stack([rgb, np.ones(n)]).astype(np.float32).ravel())
    for setter in (
        lambda: setattr(pc.color_attributes, "active_color", col),
        lambda: setattr(pc.attributes, "active", col),
    ):
        try:  # not every Blender version supports this for point clouds
            setter()
            break
        except (AttributeError, TypeError):
            continue
    span = np.ptp(xyz[:, :2], axis=0) if n else np.array([1.0, 1.0])
    spacing = float(np.sqrt(max(span[0] * span[1], 1e-6) / max(n, 1)))
    rad = pc.attributes["radius"] if "radius" in pc.attributes else pc.attributes.new("radius", "FLOAT", "POINT")
    auto = max(spacing * 0.6 * radius_scale, 0.003)
    rad.data.foreach_set("value", np.full(n, auto, np.float32))
    pc.materials.append(_point_cloud_material())
    if obj is None:
        obj = bpy.data.objects.new(name, pc)
    else:
        old = obj.data
        obj.data = pc
        obj.name = name
        if old is not None and old.users == 0:
            bpy.data.pointclouds.remove(old)
    obj["ridge_auto_radius"] = auto
    if getattr(obj, "ridge_point_size", 0.0):  # a size chosen in the Point Clouds options stays
        set_point_size(obj)
    return obj


PART_FT = 0.25  # a line of a symbol above the one under it (feet): less, and the two flicker where they overlap


def _bands(lines, off: float) -> list:
    """Each line as the two lines `off` either side of it (in plan; a closed one stays closed): [(n, 2)]."""
    import shapely

    out = []
    for pts in lines:
        xy = np.asarray(pts, float)[:, :2]
        if len(xy) < 2:
            continue
        line = shapely.LineString(xy)
        for d in (off, -off):
            got = shapely.offset_curve(line, d, join_style="mitre", mitre_limit=3.0)
            out += [np.asarray(g.coords, float) for g in shapely.get_parts(got) if g.geom_type == "LineString"
                    and len(g.coords) >= 2]  # fmt: skip
    return out


def _context_objects(project, sid, scale, only=None, session=None):
    """GIS context's outlines (display only; authored in QGIS): one line object per context layer, like one layer
    in QGIS (RDG report 0.6.6: a layer of 20 features showed as 20 objects), drawn by the linework hub (0.33, Fen
    261206: they went "under and over the surface", set on the ground only at their corners, as it was when they
    came in): draped on the ground this state shows, point by point, and lifted off it; cut to the section; in
    their layer's color, weight and dashes; 0.105.44: a layer QGIS draws by classes, or with symbols of several
    lines, an object for each line of each class."""
    from . import linestyle
    from .ridge_core import layerstyles, linework
    from .ridge_core.sampling import GradeSampler

    if session is None:
        from .session import SESSION as session
    layers = {}
    for el in project.model.by_type("IfcAnnotation"):
        src = plants.cached_pset(el, "Ridge_Source")
        if not src or not states.visible(project, el, sid):
            continue
        body = [r for r in states.representations(el) if r.RepresentationIdentifier == "Body"]
        if not body:
            continue
        name = src.get("Layer") or "Context"
        if only is not None and name != only:
            continue
        look = str(src.get(layerstyles.LOOK) or "")  # (0.105.44: the class QGIS draws it as; "": the layer's own)
        for curve in body[0].Items[0].Elements:
            pts = np.array(curve.Points.CoordList, float)
            idx = curve.Segments[0].wrappedValue if curve.Segments else list(range(1, len(pts) + 1))
            layers.setdefault((name, look), []).append(pts[np.array(idx) - 1])
    if not layers:
        return []
    grade = GradeSampler(project, sid)
    from .ridge_core import beneath

    shape = [None, False]  # (the design's cover, worked out once, when a layer is kept beneath it: 0.45)
    out = []
    lift = linework.lift(project)
    ft = 0.3048 / project.length_unit.metres
    drawn = {}  # {layer: the looks drawn of it}
    for (name, look), lines in layers.items():
        ground = grade.sample
        if beneath.below(project, f"context:{name}"):
            if not shape[1]:
                shape[:] = [beneath.cover(project, sid), True]
            ground = beneath.ground_beneath(project, sid, grade.sample, shape[0])
        role = f"context:{name}"
        st, own = layerstyles.line_look(project, role)
        # 0.105.44 (Fen 261223: context "line styles ... dont seem to come in looking right in Blender"): a feature
        # drawn in QGIS by a category or a rule, or with a symbol of several lines (a cased road) or of marks along
        # it, is drawn here as its class's lines, the lowest first, each a hair above the one under it. A look set
        # for the layer here in Blender is the layer's, whatever QGIS has
        parts = [] if own else layerstyles.class_parts(project, role, look)
        widest = max([float(q.width_mm or 0.0) for q in parts] or [0.0]) or None
        per_mm = float(getattr(bpy.context.scene, "ridge_line_scale", 0.5))
        for k, part in enumerate(parts or [st]):
            key = f"{look}~{k}" if parts else ""
            rgba = tuple(part.line) if part is not None and part.line is not None else None
            weight = float(part.width_mm) if part is not None and part.width_mm else None
            mine = lines
            above = float(parts[k + 1].width_mm or 0.0) if parts and k + 1 < len(parts) else 0.0
            if weight and 0.0 < above < weight:
                # a wider line under a narrower one (a road's casing under its fill) is drawn as the two bands that
                # show either side of it: lines drawn one on another come out in an order that changes with the
                # view (seen in a real window: the fill showed in patches), bands side by side do not
                mine = _bands(lines, (weight + above) / 4.0 * per_mm)
                weight = (weight - above) / 2.0
            dash = tuple(part.dash) if part is not None and part.dash else ()
            tag = {"ridge_kind": "context", "ridge_layer": name, "ridge_look": key}
            old = next((o for o in bpy.data.objects if o.get(KIND) == "context" and o.get("ridge_layer") == name
                        and str(o.get("ridge_look") or "") == key), None)  # fmt: skip
            # (each part on the widest part's ground, the upper ones two lifts above the one under: seen in a real
            # window, a fill a hair above its casing showed only in patches)
            over = (lambda xy, g=ground, dz=k * max(2.0 * lift, PART_FT * ft): g(xy) + dz) if k else ground
            title = name if not parts else f"{name} · {look}" + (f".{k}" if len(parts) > 1 else "")
            obj = linestyle.lines(session, title, "context", None, polylines=mine, rgba=rgba, weight=weight,
                                  ground=over, dash=dash, tag=tag, old=old, wide=True,
                                  every=beneath.resample(project, role),
                                  drape_weight=widest if parts else None)  # fmt: skip
            if obj is not None:
                # (0.105.23, Fen 261222: "always show above ... it would show through all the trees")
                obj.show_in_front = beneath.above(project, role)
                out.append(obj)
                drawn.setdefault(name, set()).add(key)
    for o in [o for o in bpy.data.objects if o.get(KIND) == "context" and o.get("ridge_layer") in drawn
              and str(o.get("ridge_look") or "") not in drawn[o.get("ridge_layer")]]:  # fmt: skip
        linestyle.remove(o)  # (a class no feature has any more, or a layer back to one look)
    return out


def _context_dash(project, layer):
    """A context layer's dashes in project units (its look's millimeters × Line widths), or None."""
    from .ridge_core import layerstyles

    st, _own = layerstyles.line_look(project, f"context:{layer}")
    if st is None or not st.dash:
        return None
    per_mm = float(getattr(bpy.context.scene, "ridge_line_scale", 0.5))
    return tuple(d * per_mm for d in st.dash)


# the rail preview's colours, as QGIS draws them (styles.style_rail_preview)
RAIL_COLOURS = {  # (0.43.1, Fen 261210: base rails red, daylight orange, the fillet preview black; linework)
    "BaseEdge": (0.85, 0.08, 0.08, 1.0),  # red
    "DaylightLine": (0.93, 0.55, 0.10, 1.0),  # orange
    "OverallLimit": (0.75, 0.38, 0.05, 1.0),  # 0.45: every limit of grading merged
    "VehiclePath": (0.05, 0.50, 0.55, 1.0),  # teal (0.105.29): the ground its vehicle's body covers
    "VehicleOver": (0.85, 0.10, 0.60, 1.0),  # magenta: where that is off the travelled way
    "SideEnd": (0.45, 0.10, 0.45, 1.0),  # purple: where a side stops short
    "SectionPoint": (0.16, 0.43, 0.78, 1.0),  # blue: a cross-section's inner points (a crown's edges …)
    "SoilCrossing": (0.18, 0.55, 0.22, 1.0),  # green (0.56.5): where a side slope passes a horizon's bottom or rock
    "WaterTable": (0.18, 0.44, 0.82, 1.0),  # blue (0.27): where it passes the seasonal high water table
}


def _bundle_object(name, role, lines, closed, scale, zoff=0.0, handles=None):
    """The Areas (or Alignments) curve object: one poly spline per line (0.48: a Bezier spline for a line with
    handles, its handles as kept), in order. An object already there keeps its materials and settings; its curve is
    new. 0.105.32 (Fen 261223, a picture: "the center point / origin, ie. where the gadget centers, is way off of
    where the actual 'area' operation is"): the object's origin is the middle of its lines (it was the world's
    zero, the project's origin), its points written from there; everything that reads them goes through the
    object's matrix, and what adds a spline to it writes through `bundle_local`."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    worlds = [(np.asarray(pts, float).reshape(-1, 3) + (0.0, 0.0, zoff)) * scale for _gid, pts in lines]
    every = np.vstack(worlds) if worlds and sum(len(w) for w in worlds) else None
    at = (every.min(axis=0) + every.max(axis=0)) / 2.0 if every is not None else np.zeros(3)
    for (gid, pts), world in zip(lines, worlds):
        hs = (handles or {}).get(gid)
        if hs:
            sp = cu.splines.new("BEZIER")
            sp.bezier_points.add(len(pts) - 1)
            for q, co, h in zip(sp.bezier_points, world - at, hs):
                q.handle_left_type = q.handle_right_type = "FREE"
                q.co = tuple(co)
                left, right = (np.zeros(3), np.zeros(3)) if h is None else (np.asarray(h[0], float),
                                                                             np.asarray(h[1], float))  # fmt: skip
                q.handle_left = tuple(co + left * scale)
                q.handle_right = tuple(co + right * scale)
            sp.use_cyclic_u = closed
            continue
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        sp.points.foreach_set("co", np.column_stack([world - at, np.ones(len(pts))]).astype(np.float32).ravel())
        sp.use_cyclic_u = closed
    obj = next((o for o in bpy.data.objects if o.get(KIND) == role and o.type == "CURVE"), None)
    obj = _put_data(obj, cu, name, bpy.data.curves, _same_curves)
    from mathutils import Matrix

    # (its world matrix set, not only its own: read at once by what compares its splines, before Blender's next
    # update of the scene would work it out)
    obj.matrix_world = Matrix.Translation(tuple(float(v) for v in at))
    obj[KIND] = role
    return obj


NEW_LINE = "ridge_new"  # on an Area's or Alignment's object started here and not yet applied by a Refresh


def _line_curve(name, pts, closed, scale, zoff, hs):
    """(a curve of one spline, its middle in the world): one Area's or Alignment's line, its points from its
    middle; a Bezier spline where it has handles (0.48), a poly spline otherwise."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    world = (np.asarray(pts, float).reshape(-1, 3) + (0.0, 0.0, zoff)) * scale
    at = (world.min(axis=0) + world.max(axis=0)) / 2.0 if len(world) else np.zeros(3)
    if hs:
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(len(world) - 1)
        for q, co, h in zip(sp.bezier_points, world - at, hs):
            q.handle_left_type = q.handle_right_type = "FREE"
            q.co = tuple(co)
            left, right = (np.zeros(3), np.zeros(3)) if h is None else (np.asarray(h[0], float),
                                                                         np.asarray(h[1], float))  # fmt: skip
            q.handle_left = tuple(co + left * scale)
            q.handle_right = tuple(co + right * scale)
    else:
        sp = cu.splines.new("POLY")
        sp.points.add(len(world) - 1)
        sp.points.foreach_set("co", np.column_stack([world - at, np.ones(len(world))]).astype(np.float32).ravel())
    sp.use_cyclic_u = closed
    return cu, at


def _line_objects(role, lines, closed, scale, zoff, handles, labels_) -> list:
    """The Areas' (or Alignments') objects: one curve object each, its line one spline, its origin its own middle,
    its GlobalId on it. 0.105.34 (Fen 261223: "Each Area as its own object in Blender (gizmo on each one)").

    Until then all Areas were one object and all Alignments another, like a shapefile (RDG request 0.8.6), and
    since a Blender spline carries no id, which spline was which Area was worked out after each edit by comparing
    them with what Ridge drew (`ridge_core.bundles`): the one place an Area could lose its id (0.105.31: moved far,
    it was a new one, with default settings, and its paving lost it) or an edit be taken for another line's. With
    its id on its object nothing is compared: an object is the Area it says it is.

    An object already there for a line keeps its materials and settings and, when its line is as it was, is not
    touched. One whose line is gone (deleted, hidden, not in this state) is removed. The one object of all of
    them, from a .blend saved before 0.105.34, is removed too. One started here and not yet applied (`NEW_LINE`)
    is left: Refresh makes it an Area."""
    from mathutils import Matrix

    here = {gid for gid, _pts in lines}
    have = {}
    for o in [o for o in bpy.data.objects if o.get(KIND) == role and o.type == "CURVE"]:
        gid = o.get(GUID)
        if gid in here and gid not in have:
            have[gid] = o
        elif gid or not o.get(NEW_LINE):  # (its line gone; a copy of one, applied by now; the old one object of all)
            _remove_object(o)
    out = []
    for gid, pts in lines:
        tag, name = labels_.get(gid, ("", role))
        title = f"{tag} {name}".strip()
        cu, at = _line_curve(title, pts, closed, scale, zoff, (handles or {}).get(gid))
        obj = _put_data(have.get(gid), cu, title, bpy.data.curves, _same_curves)
        # (its world matrix set, not only its own: read at once by what compares its spline, before Blender's next
        # update of the scene would work it out)
        obj.matrix_world = Matrix.Translation(tuple(float(v) for v in at))
        obj[KIND], obj[GUID] = role, gid
        obj["ridge_tags"] = [tag]  # drawn beside its line (labels.py)
        if obj.get(NEW_LINE):
            del obj[NEW_LINE]
        out.append(obj)
    return out


def new_line_object(role, world, closed, name=""):
    """An Area's or Alignment's object started here (the + buttons, drawing with dimensions): one spline through
    `world` ((n, 3), Blender's units), its origin its middle, marked `NEW_LINE` until a Refresh applies it."""
    from mathutils import Matrix

    world = np.asarray(world, float).reshape(-1, 3)
    at = (world.min(axis=0) + world.max(axis=0)) / 2.0
    title = name or ("New Area" if role == "areas" else "New Alignment")
    cu = bpy.data.curves.new(title, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(world) - 1)
    sp.points.foreach_set("co", np.column_stack([world - at, np.ones(len(world))]).astype(np.float32).ravel())
    sp.use_cyclic_u = closed
    obj = bpy.data.objects.new(title, cu)
    obj.matrix_world = Matrix.Translation(tuple(float(v) for v in at))
    obj[KIND], obj[NEW_LINE] = role, True
    obj.show_in_front = True
    return obj


def bundle_local(obj, world) -> tuple:
    """A world point (x, y, z) as the Areas or Alignments object has it (its origin is the middle of its lines,
    0.105.32): what a spline added to it is written with."""
    from mathutils import Vector

    v = obj.matrix_world.inverted() @ Vector(tuple(float(c) for c in world[:3]))
    return (v.x, v.y, v.z)


def _show(obj, visible: bool):
    try:
        obj.hide_set(not visible)
    except RuntimeError:  # not in the active view layer
        pass
    obj.hide_render = not visible
