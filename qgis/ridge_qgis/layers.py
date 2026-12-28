"""The Ridge group and its layers in QGIS (the display side of the session).

Layers are created once and then updated in place (contents, or the terrain
raster's source), so visibility, styling and order stay as the user left them.
"""

from __future__ import annotations

import json
import os
import weakref
from pathlib import Path

import numpy as np
import shapely
import shapely.affinity
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsLayerTreeGroup,
    QgsMeshLayer,
    QgsPoint,
    QgsPointCloudLayer,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)

from . import mesh, styles
from .compat import geom_from_wkb, make_field, to_python
from .ridge_core import contours as contours_core
from .ridge_core import grading, plants, states, terrain
from .ridge_core import log as ridge_log
from .ridge_core import objects as ridge_objects
from .ridge_core import pointclouds as pcs
from .ridge_core.intake import context
from .ridge_core.naming import Names
from .ridge_core.project import Chunk
from .ridge_core.pset_cache import cached_pset

ROLE = "ridge/role"
GUID = "ridge_guid"


def _without_heights(g):
    """A line or point with no heights, as one of a layer that has them: every height "not a number".
    (0.38, Fen 261208: shapely's force_3d refuses NaN, so 0.36 failed here and a context layer holding lines
    with heights and lines without was never drawn: "they would disappear".)"""

    def one(part):
        xy = np.asarray(part.coords, float)[:, :2]
        xyz = np.column_stack([xy, np.full(len(xy), np.nan)])
        return shapely.Point(xyz[0]) if part.geom_type == "Point" else shapely.LineString(xyz)

    if g.geom_type in ("Point", "LineString", "LinearRing"):
        return one(g)
    parts = [one(q) for q in g.geoms]
    return shapely.MultiPoint(parts) if g.geom_type == "MultiPoint" else shapely.MultiLineString(parts)


def QgsWkbTypes_name(layer) -> str:
    """'point' | 'linestring' | 'polygon' for comparing layer geometry kinds."""
    from qgis.core import QgsWkbTypes

    return QgsWkbTypes.displayString(QgsWkbTypes.flatType(layer.wkbType())).lower().replace("multi", "")


def _curve_geometry(project, prm, closed: bool):
    """An Area's outline (a CurvePolygon) or an Alignment's line (a CompoundCurve Z) as QGIS draws it (0.84.0, #48):
    straight between its points, an arc where its handles follow a circle, and a few arcs along any other curve
    (`arcs.to_parts`)."""
    from qgis.core import QgsGeometry

    from .ridge_core import arcs

    # (0.105.31: a Bezier from Blender as a few arcs within an inch of it; it was drawn straight between its points)
    parts = arcs.to_parts(prm["points"], grading.handles_of(prm), closed=closed, fit=arcs.fit_for(project))
    parts = [(k, project.map_points(np.asarray(g, float))) for k, g in parts]
    return QgsGeometry.fromWkt(arcs.to_wkt(parts, closed=closed, z=not closed))


def _role_key(role: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in role)


FOLLOW_ENTRY = "draw_order_follow_layers"


SHOWN_ONLY_EDITING = ("cloud_hidden",)  # roles whose layer is out of sight unless it is being edited (0.105.57)


def show_layer(lyr, on: bool) -> None:
    """A layer's tick in the Layers panel (whether it is drawn on the map)."""
    node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
    if node is not None and node.itemVisibilityChecked() != bool(on):
        node.setItemVisibilityChecked(bool(on))


def show_for_editing(lyr) -> None:
    """A layer that is out of sight unless edited, shown as its editing starts (`SHOWN_ONLY_EDITING`)."""
    if lyr is not None and lyr.customProperty(ROLE) in SHOWN_ONLY_EDITING:
        show_layer(lyr, True)


def follows_layers_panel() -> bool:
    """Whether QGIS draws in its Layers panel's order, not Ridge's draw order (0.105.48; kept with the QGIS
    project)."""
    return bool(QgsProject.instance().readBoolEntry("ridge", FOLLOW_ENTRY, False)[0])


def set_follows_layers_panel(on: bool) -> None:
    QgsProject.instance().writeEntryBool("ridge", FOLLOW_ENTRY, bool(on))


_ORDER_HOOK: dict = {}  # {"root": the layer tree hooked, "session": a weak reference to the session open}


def _order_again(*_a) -> None:
    """A layer moved or added in the panel: the grading lines put back on top, once QGIS is done with the change."""
    from qgis.PyQt.QtCore import QTimer

    def later():
        ref = _ORDER_HOOK.get("session")
        s = ref() if ref is not None else None
        if s is None or getattr(s, "project", None) is None:
            return
        try:
            s.lines_on_top()
        except Exception as ridge_error:  # never silently, never in the way
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "putting the grading lines on top")

    QTimer.singleShot(0, later)


def label_html(q) -> str:
    """A station's or a vertex's label as QGIS's HTML labels draw it (0.44, Fen 261210): its top line (its id) a tad
    bigger and bold, the rest below it."""
    import html

    lines = q["text"].split("\n")
    if q["kind"] == "vertex":
        head, _sp, rest = q["text"].partition("  ")
        lines = [head] + ([rest] if rest else [])
    top = f'<b><span style="font-size:9.6pt">{html.escape(lines[0])}</span></b>'
    return "<p>" + "</p><p>".join([top] + [html.escape(x) for x in lines[1:]]) + "</p>"  # (a paragraph a line)


class LayersMixin:
    """Builds and updates Ridge's QGIS layer tree (mixed into RidgeSession)."""

    GROUP_MARK = "ridge/group"

    def _root_group(self) -> QgsLayerTreeGroup:
        """The project's Ridge group, found by a hidden marker (not its name, which
        shows the active state and changes).

        0.105.39 (Fen 261223, a QGIS project made on a colleague's computer: "somehow two Ridge projects got
        opened at the same time in QGIS?": two "Ridge: ..." groups for one project): the marker is the project's
        whole path, which is another path on every computer, so its group was not known here and a second was made
        for whatever was drawn anew. A group marked with this project's file name at another path is this
        project's: it is marked with the path here, and any others of the same file are put into it."""
        from .ridge_core import util

        root = QgsProject.instance().layerTreeRoot()
        here, name = str(self.project.path), util.file_name(str(self.project.path))
        mine = [g for g in root.findGroups(True) if g.customProperty(self.GROUP_MARK)
                and util.file_name(str(g.customProperty(self.GROUP_MARK))) == name]  # fmt: skip
        if not mine:
            g = root.insertGroup(0, f"Ridge: {self.project.ifc_project.Name}")
            g.setCustomProperty(self.GROUP_MARK, here)
            return g
        # the one with the most in it is kept (an older one made elsewhere holds the project's layers; a second
        # made here holds only what was drawn since)
        keep = max(mine, key=lambda g: len(g.findLayers()))
        keep.setCustomProperty(self.GROUP_MARK, here)
        for other in mine:
            if other is not keep:
                try:
                    self._merge_group(keep, other)
                except Exception as e:  # never silently; two groups are better than none
                    from .ridge_core import log as ridge_log

                    ridge_log.caught(e, "putting a second Ridge group into the first")
        return keep

    def _merge_group(self, keep, other) -> None:
        """Everything in the group `other` moved into `keep`: a sub-group into the one of the same mark there (made
        when there is none), a layer beside the others; then `other` is taken away. The layers themselves are not
        touched: only where they sit in the Layers panel."""
        marks = (self.SUBGROUP_MARK, self.PART_GROUP_MARK)

        def mark_of(g):
            return next(((m, g.customProperty(m)) for m in marks if g.customProperty(m)), None)

        def into(dst, src):
            for child in list(src.children()):
                if isinstance(child, QgsLayerTreeGroup):
                    want = mark_of(child)
                    same = next((c for c in dst.children() if isinstance(c, QgsLayerTreeGroup)
                                 and ((want is not None and mark_of(c) == want)
                                      or (want is None and c.name() == child.name()))), None)  # fmt: skip
                    if same is None:
                        dst.addChildNode(child.clone())
                    else:
                        into(same, child)
                else:
                    dst.addChildNode(child.clone())
                src.removeChildNode(child)

        into(keep, other)
        parent = other.parent()
        if parent is not None:
            parent.removeChildNode(other)

    def _capture_style_entry(self, key: str, lid: str, qp, root) -> None:
        from qgis.core import QgsMapLayerStyle

        lyr = qp.mapLayer(lid)
        if lyr is None:
            return
        st = QgsMapLayerStyle()
        st.readFromLayer(lyr)
        node = root.findLayer(lid)
        entry = {"xml": st.xmlData(), "visible": bool(node and node.itemVisibilityChecked())}
        mgr = lyr.styleManager() if hasattr(lyr, "styleManager") else None
        if mgr is not None and mgr.styles():
            cur = mgr.currentStyle()
            items = {}
            for name in mgr.styles():
                if name == cur:
                    items[name] = st.xmlData()
                else:
                    named = mgr.style(name)
                    if named is not None:
                        items[name] = named.xmlData()
            entry["styles"] = {"current": cur, "items": items}
            qp.writeEntry("ridge", f"styles/{_role_key(key)}", json.dumps(entry["styles"]))
        self.saved_styles[key] = entry
        qp.writeEntry("ridge", f"style/{_role_key(key)}", st.xmlData())
        qp.writeEntry("ridge", f"visible/{_role_key(key)}", "1" if entry["visible"] else "0")

    def capture_styles(self):
        """Store each Ridge layer's style(s) and visibility in the QGIS project, so
        they survive closing and reopening it. (State switches don't need this:
        layers are updated in place.)"""
        qp = QgsProject.instance()
        root = qp.layerTreeRoot()
        for role, lid in self.layers.items():
            self._capture_style_entry(role, lid, qp, root)
        for pid, by_role in getattr(self, "phase_layers", {}).items():
            for role, lid in by_role.items():
                self._capture_style_entry(f"phase:{pid}:{role}", lid, qp, root)

    def _restore_style(self, layer, key) -> tuple[bool, bool | None]:
        """Apply remembered style(s) (including multiple named styles) to a newly created layer."""
        from qgis.core import QgsMapLayerStyle

        entry = self.saved_styles.get(key)
        qp = QgsProject.instance()
        if entry is None:
            rk = _role_key(key)
            xml, ok = qp.readEntry("ridge", f"style/{rk}", "")
            raw_multi, ok_multi = qp.readEntry("ridge", f"styles/{rk}", "")
            if (ok and xml) or (ok_multi and raw_multi):
                vis, _ = qp.readEntry("ridge", f"visible/{rk}", "1")
                entry = {"xml": xml, "visible": vis == "1"}
                if ok_multi and raw_multi:
                    try:
                        entry["styles"] = json.loads(raw_multi)
                    except ValueError:
                        pass
        if not entry:
            return False, None
        multi = entry.get("styles")
        mgr = layer.styleManager() if hasattr(layer, "styleManager") else None
        if multi and mgr is not None and multi.get("items"):
            applied = False
            for name, sxml in multi["items"].items():
                st = QgsMapLayerStyle(sxml)
                if name in mgr.styles():
                    mgr.setCurrentStyle(name)
                    applied = bool(st.writeToLayer(layer)) or applied
                else:
                    mgr.addStyle(name, st)
                    applied = True
            cur = multi.get("current")
            if cur and cur in mgr.styles():
                mgr.setCurrentStyle(cur)
            return applied, entry["visible"]
        st = QgsMapLayerStyle(entry["xml"])
        return bool(st.writeToLayer(layer)), entry["visible"]

    def remove_layers(self):
        """Remove Ridge's layers and group (closing the project)."""
        qp = QgsProject.instance()
        if self.layers or getattr(self, "phase_layers", None):
            self.capture_styles()
        from . import phase_layers

        phase_layers.remove_all(self)
        group = None
        if self.project is not None:
            root = qp.layerTreeRoot()
            group = next(
                (g for g in root.findGroups(True) if g.customProperty(self.GROUP_MARK) == str(self.project.path)),
                None,
            )
        for lid in self.layers.values():
            if qp.mapLayer(lid) is not None:
                qp.removeMapLayer(lid)
        self.layers, self.loaded = {}, {}
        if group is not None and not group.children():
            group.parent().removeChildNode(group)

    def _role_prop(self) -> str:
        return ROLE

    def _role_value(self, role: str) -> str:
        return role

    def _style_key(self, role: str) -> str:
        return role

    def _plant_life(self, shown) -> dict:
        return self.timeline.plant_life(shown)

    def layer(self, role):
        """The QGIS layer for a role, or None."""
        lid = self.layers.get(role)
        return QgsProject.instance().mapLayer(lid) if lid else None

    def layers_of_role(self, role) -> list:
        """Every layer in the QGIS project carrying a role (one, unless a copy was left behind: a layer
        kept from an earlier session, or duplicated)."""
        prop, val = self._role_prop(), self._role_value(role)
        return [lyr for lyr in QgsProject.instance().mapLayers().values() if lyr.customProperty(prop) == val]

    def remove_role(self, role) -> int:
        """Remove every layer of a role (Fen 261203: New Contours switched off stayed on the map: a
        second copy of the layer, not the one Ridge tracked, was left). Returns how many."""
        gone = self.layers_of_role(role)
        for lyr in gone:
            QgsProject.instance().removeMapLayer(lyr.id())
        self.layers.pop(role, None)
        self.loaded.pop(role, None)
        return len(gone)

    def _add(self, layer, role, group, visible=True):
        """Add a NEW layer (first time this role appears)."""
        applied, remembered_visible = self._restore_style(layer, self._style_key(role))
        if remembered_visible is not None:
            visible = remembered_visible
        layer.setCustomProperty(self._role_prop(), self._role_value(role))
        # Ridge rebuilds these layers from the IFC: QGIS needn't warn that closing loses them
        layer.setCustomProperty("skipMemoryLayersCheck", 1)
        QgsProject.instance().addMapLayer(layer, False)
        node = self._insert(group, layer, role)
        node.setItemVisibilityChecked(visible)
        self.layers[role] = layer.id()
        return layer

    def _memory(self, geom: str, name: str, fields):
        crs = f"EPSG:{self.project.epsg}"
        lyr = QgsVectorLayer(f"{geom}?crs={crs}", name, "memory")
        lyr.dataProvider().addAttributes(fields)
        lyr.updateFields()
        return lyr

    def _sync_vector(self, role, geom, name, fields, features_fn, style_fn, group):
        """Update a vector layer in place if it exists and matches; otherwise create it.
        In-place updates keep visibility, styling, order and selection of the layer."""
        lyr = self.layer(role)
        names = [f.name() for f in fields]
        types = [f.type() for f in fields]
        try:
            return self._sync_vector_now(role, lyr, geom, name, fields, names, types, features_fn, style_fn, group)
        except Exception:
            # Fen 261203: a layer that stopped loading half way read as hundreds of deletions at
            # the next Refresh. A layer that didn't load is never compared with what it held.
            self.loaded.pop(role, None)
            raise

    def _sync_vector_now(self, role, lyr, geom, name, fields, names, types, features_fn, style_fn, group):
        from qgis.core import QgsWkbTypes

        ro = bool(getattr(self, "_read_only_view", False))
        if (
            lyr is not None
            and lyr.fields().names() == names
            and [f.type() for f in lyr.fields()] == types
            and QgsWkbTypes_name(lyr) == geom.lower().replace("multi", "").rstrip("z")
            and (not role.startswith("context:") or QgsWkbTypes.hasZ(lyr.wkbType()) == geom.endswith("Z"))
        ):
            # 0.56.3 (the review of 0.56): a layer with edits Refresh has not applied yet is left as it is. Any
            # panel action that drew the layers again (some forty do) rolled it back and filled it from the IFC:
            # a plant just moved was back where it had been, the layer out of editing, and nothing said. Once
            # Refresh has applied the edits (`apply_edits`, `adopt_new_grading`) the layer is drawn from the IFC.
            if (
                not ro
                and not getattr(self, "_edits_applied", False)
                and role in self.loaded
                and any(self._diff(role))
            ):
                self.__dict__.setdefault("_kept_with_edits", []).append(lyr.name())
                return lyr
            feats = features_fn(lyr)  # (worked out before the layer is emptied)
            for old in self.layers_of_role(role):  # a copy left behind draws the old lines (Fen 261203)
                if old.id() != lyr.id():
                    QgsProject.instance().removeMapLayer(old.id())
            if not lyr.isEditable() and _same_features(lyr, feats):
                # 0.60.0 (Fen 261213: "Redraw only what changed, in both apps"): the layer as it is, not emptied
                # and filled again (its features, their ids, the selection kept; nothing repainted)
                styles.StyleBook.refresh(lyr, style_fn)
                if ro:
                    lyr.setReadOnly(True)
                    styles.seed_overlay_style(lyr, role)
                self._remember(role, lyr)
                self.__dict__.setdefault("_layers_kept_same", []).append(role)
                return lyr
            if lyr.isEditable():
                lyr.rollBack()
            lyr.dataProvider().truncate()
            lyr.dataProvider().addFeatures(feats)
            lyr.updateExtents()
            styles.StyleBook.refresh(lyr, style_fn)  # only if Ridge's style for it changed
            if ro:
                lyr.setReadOnly(True)
                styles.seed_overlay_style(lyr, role)
            lyr.triggerRepaint()
        else:
            new = self._memory(geom, name, fields)
            feats = features_fn(new)  # (worked out before the old layer goes)
            for old in self.layers_of_role(role):  # (and any copy of it left behind: Fen 261203)
                QgsProject.instance().removeMapLayer(old.id())
            lyr = new
            lyr.dataProvider().addFeatures(feats)
            styles.StyleBook.apply(lyr, style_fn)
            self._add(lyr, role, group)
            styles.StyleBook.refresh(lyr, style_fn)  # a remembered style from an older Ridge: replaced
            if ro:
                lyr.setReadOnly(True)
                styles.seed_overlay_style(lyr, role)
        self._remember(role, lyr)
        return lyr

    def _sync_terrain(self, role, label, src, fmt, visible_default, group):
        lyr = self.layer(role)
        provider = "gdal" if fmt == "raster" else "mdal"
        ro = bool(getattr(self, "_read_only_view", False))
        if lyr is not None and lyr.providerType() == provider:
            if lyr.name() != label:
                lyr.setName(label)
            if lyr.source() != str(src):
                from qgis.core import QgsDataProvider

                lyr.setDataSource(str(src), label, provider, QgsDataProvider.ProviderOptions())
                if fmt == "raster":
                    styles.in_default_style(lyr, lambda: styles.bilinear(lyr))
            if ro:
                styles.seed_overlay_style(lyr, role)
            lyr.triggerRepaint()
            return lyr
        if lyr is not None:
            QgsProject.instance().removeMapLayer(lyr.id())
        if fmt == "raster":
            lyr = QgsRasterLayer(str(src), label)
            styles.ensure_default_style(lyr)
            styles.style_terrain_raster(lyr)
        else:
            lyr = QgsMeshLayer(str(src), label, "mdal")
            styles.ensure_default_style(lyr)
            lyr.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{self.project.epsg}"))
            styles.style_mesh(lyr)
        lyr = self._add(lyr, role, group, visible=visible_default)
        if ro:
            styles.seed_overlay_style(lyr, role)
        return lyr

    on_layers_changed = None  # set by the panel: e.g. refresh the map canvas

    # Sub-groups by role (names from ridge_core.naming, shared with Blender and the panel).
    # Order in the Layers panel, top to bottom: terrain last, so it draws underneath
    SUBGROUPS = tuple(Names.group_roles())
    # Within a group, top to bottom (Fen 261201: "terrain rasters at the bottom, analysis in the middle,
    # and contours, rails, areas/linears, etc at the top"): the design's lines, the TINs, the contours,
    # the analyses, the cut and fill and slope colours, the terrain itself
    ORDER = (
        "plan_cut",  # 0.71.0: the plan's cut, over everything of its group
        # 0.70.0 (Fen 261215: "I am not seeing the seam lines in either QGIS or Blender"): the lines drawn on paving
        # over the paving's fill; ranked 0 like anything unknown, they went in under it and could not be seen
        "hardscape_seams",
        "hardscape_panels",
        "hardscape",
        "vertex_labels",
        "station_labels",
        "stations",
        "profiles",
        "rail_preview",
        "targets",
        "linears",
        "areas",
        "tin",  # each TIN's group (and a TIN's layers)
        "contours:overlay",
        "terrain:new_contours",
        "contours:finished",
        "contours:existing",
        "analysis",  # each terrain analysis's group
        "terrain:slope",
        "group:wetness",
        "group:cutfill",  # the cut and fill and its outline
        "terrain:cutfill_outline",
        "terrain:cutfill",
        "terrain:finished",
        "terrain:existing",
        "plant_lines",  # 0.104.1: the plants' plan symbols as shapes, under their marks and everything of Planting
        "plant_outlines",
        "plant_canopy",  # (0.105.26)
    )
    RANK = {role: n for n, role in enumerate(ORDER)}
    # Inside a terrain analysis's group: the labels and band edges over the bands (Fen 261201)
    ANALYSIS_ORDER = ("band_net", "band_contours", "sections", "baseline", "area", "bands")
    SUBGROUP_MARK = "ridge/subgroup"

    def _subgroup(self, role) -> QgsLayerTreeGroup:
        """A category sub-group of the Ridge group, found by a hidden marker (its role)."""
        root = self._root_group()
        old_names = {Names.group(r): r for r in self.SUBGROUPS}  # markers before 0.6.7 were names
        for g in root.children():
            if not isinstance(g, QgsLayerTreeGroup):
                continue
            mark = g.customProperty(self.SUBGROUP_MARK)
            if mark in old_names:
                g.setCustomProperty(self.SUBGROUP_MARK, old_names[mark])
                mark = old_names[mark]
            if mark == role:
                if g.name() != Names.group(role):
                    g.setName(Names.group(role))
                return g
        pos = sum(
            1
            for c in root.children()
            if isinstance(c, QgsLayerTreeGroup)
            and c.customProperty(self.SUBGROUP_MARK) in self.SUBGROUPS[: self.SUBGROUPS.index(role)]
        )
        g = root.insertGroup(pos, Names.group(role))
        g.setCustomProperty(self.SUBGROUP_MARK, role)
        return g

    PART_GROUP_MARK = "ridge/partgroup"
    CUTFILL_ROLES = ("terrain:cutfill", "terrain:cutfill_outline")

    def _part_group(self, role, parent_role, create=True):
        """A group inside a category group for layers shown together (cut and fill with its
        outline), found by a hidden marker; made above the terrain layers the first time."""
        root = self._find_group() or QgsProject.instance().layerTreeRoot()
        for g in root.findGroups(True):
            if g.customProperty(self.PART_GROUP_MARK) == role:
                if g.name() != Names.part_group(role):
                    g.setName(Names.part_group(role))
                return g
        if not create:
            return None
        parent = self._subgroup(parent_role)
        g = self.insert_group(parent, Names.part_group(role), self.RANK.get(role, 0))
        g.setCustomProperty(self.PART_GROUP_MARK, role)
        return g

    def _gather(self, roles, group):
        """Move layers made by an older Ridge (loose in the category group) into their group."""
        root = QgsProject.instance().layerTreeRoot()
        for role in roles:
            lyr = self.layer(role)
            node = root.findLayer(lyr.id()) if lyr is not None else None
            if node is None or node.parent() is group:
                continue
            group.addChildNode(node.clone())
            node.parent().removeChildNode(node)

    def _find_group(self):
        from .ridge_core import util

        root = QgsProject.instance().layerTreeRoot()
        here, name = str(self.project.path), util.file_name(str(self.project.path))
        found = [g for g in root.findGroups(True) if g.customProperty(self.GROUP_MARK)]
        # (0.105.39: at this path, or the same file at another computer's path: `_root_group`)
        return next((g for g in found if g.customProperty(self.GROUP_MARK) == here), None) or next(
            (g for g in found if util.file_name(str(g.customProperty(self.GROUP_MARK))) == name), None
        )

    def role_rank(self, role: str) -> int:
        """Where a layer of this role goes in its group (ORDER; anything else at the top)."""
        if role.startswith("analysis:"):  # inside its analysis's group
            part = role.rsplit(":", 1)[-1]
            return self.ANALYSIS_ORDER.index(part) if part in self.ANALYSIS_ORDER else 0
        return self.RANK.get("tin" if role.startswith(("tin:", "tinproblems:", "inside:", "sides:")) else role, 0)

    def node_rank(self, node) -> int:
        """Where a layer or a group goes in its group."""
        from .analysis_layers import GROUP_MARK as ANALYSIS_MARK
        from .tin_layers import GROUP_MARK as TIN_MARK

        lyr = getattr(node, "layer", lambda: None)()
        if lyr is not None:
            return self.role_rank(lyr.customProperty(ROLE) or "")
        if not isinstance(node, QgsLayerTreeGroup):
            return 0
        if node.customProperty(TIN_MARK):
            return self.RANK["tin"]
        if node.customProperty(ANALYSIS_MARK):
            return self.RANK["analysis"]
        part = node.customProperty(self.PART_GROUP_MARK)
        return self.RANK.get(part, 0) if part else 0

    def position(self, group, rank) -> int:
        """Where something of this rank goes in a group: below everything ranked the same or above."""
        pos = 0
        for n, child in enumerate(group.children()):
            if self.node_rank(child) <= rank:
                pos = n + 1
        return pos

    def _insert(self, group, layer, role):
        """Add a new layer to its group (created if needed), in ORDER among the others there.
        Only new layers are placed: Ridge layers can be moved anywhere afterwards."""
        if isinstance(group, str):
            group = self._subgroup(group)
        return group.insertLayer(self.position(group, self.role_rank(role)), layer)

    def insert_group(self, parent, name, rank) -> QgsLayerTreeGroup:
        """A new group in its place among the others (a TIN's, an analysis's, cut and fill)."""
        return parent.insertGroup(self.position(parent, rank), name)

    ORDER_MARK = "ridge/layer_order"
    ORDER_VERSION = 1

    def arrange(self) -> None:
        """Ridge's layers put in ORDER once per project (Fen 261201: earlier versions put a new
        analysis above the contours, and its band contours under its bands). Afterwards only new
        layers are placed, so layers moved by hand stay where they are put."""
        root = self._find_group()
        if root is None or (root.customProperty(self.ORDER_MARK) or 0) >= self.ORDER_VERSION:
            return
        for g in [*reversed(root.findGroups(True)), root]:  # (inner groups first: their parents copy them)
            kids = g.children()
            ranks = [self.node_rank(c) for c in kids]
            if ranks == sorted(ranks):
                continue
            order = sorted(range(len(kids)), key=lambda k: ranks[k])  # (stable: ties keep their order)
            clones = [kids[k].clone() for k in order]
            for n, c in enumerate(clones):
                g.insertChildNode(n, c)
            for c in kids:
                g.removeChildNode(c)
        root.setCustomProperty(self.ORDER_MARK, self.ORDER_VERSION)

    def load_layers(self):
        """Show the active state. Existing Ridge layers are updated in place;
        only layers appearing for the first time are created. (Drawing changes nothing in the
        model, so each state's terrain is resolved once: terrain.viewing.)"""
        self._kept_with_edits = []
        try:
            with terrain.viewing():
                out = self._load_layers()
        finally:
            self._edits_applied = False  # (what Refresh applied has been drawn: from here edits wait again)
        if self._kept_with_edits:  # never silently (0.56.3)
            names = ", ".join(sorted(set(self._kept_with_edits)))
            said = f"{names}: left as drawn, with edits Refresh has not applied yet. Refresh to apply them"
            self.layers_kept_said = said
            from .ridge_core import log as ridge_log

            ridge_log.note(said)
            if callable(getattr(self, "log", None)):
                self.log(said)
        try:  # 0.81.0: Show boundaries (nothing done when it is as it was)
            from . import zone_bounds

            zone_bounds.apply(self)
        except Exception as ridge_error:  # never silently, never in the way of the layers
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "drawing the terrain's boundaries")
        try:  # 0.43: the work area's mask on top (one place; nothing done when it is as it was)
            from . import work_area

            work_area.apply(self)
        except Exception as ridge_error:  # never silently, never in the way of the layers
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "drawing the work area")
        try:  # read-only layout phase groups (opt-in per phase)
            from . import phase_layers

            phase_layers.sync_enabled(self)
        except Exception as ridge_error:  # never silently, never in the way of the active workspace
            from .ridge_core import log as ridge_log

            ridge_log.caught(ridge_error, "drawing the layout phase groups")
        self.lines_on_top()
        self.view_drawn()  # (what the layers were drawn from: a Refresh that changes nothing leaves them)
        return out

    LINES_ON_TOP = (
        "leaders",  # (0.105.36)
        "dimensions",
        "spot_elevations",
        "rail_preview",
        "profiles",
        "linears",
        "areas",
        "targets",
        "stations",
        "station_labels",
        "vertex_labels",
        # 0.61.0 (Fen 261214: "I want the contours to show above hardscape"): the contours, under the grading lines
        "terrain:new_contours",
        "contours:overlay",
        "contours:finished",
        "contours:existing",
    )

    PAVING = ("hardscape_seams", "hardscape_panels", "hardscape", "retaining_walls")  # (drawn under the rest: 0.82.0)

    def lines_on_top(self) -> None:
        """The grading lines drawn over everything else (0.44, Fen 261210: "alignment lines and rail previews
        should come to the top of the display. When the hardscape is turned on they're not visible"): QGIS draws
        in the Layers panel's order unless a layer order is set, and Terrain + Grading is last (its terrain under
        everything). The order is the panel's own, with the work area's mask first and these lines next; worked
        out again whenever Ridge draws its layers or a layer is moved in the panel."""
        from . import work_area

        root = QgsProject.instance().layerTreeRoot()
        if follows_layers_panel():
            # 0.105.48 (Fen 261224: "a toggle to just have the QGIS layer order drive the draw order"): no order of
            # Ridge's: QGIS draws as its Layers panel lists them
            if root.hasCustomLayerOrder():
                root.setHasCustomLayerOrder(False)
            return
        _ORDER_HOOK["session"] = weakref.ref(self)  # (one hook for the project's tree, to whichever session is open)
        if _ORDER_HOOK.get("root") is not root:
            root.addedChildren.connect(_order_again)
            _ORDER_HOOK["root"] = root
        alive = QgsProject.instance().mapLayers()
        tree = [alive[i] for i in root.findLayerIds() if i in alive]  # (never a layer QGIS is letting go of)
        mask = [lyr for lyr in tree if lyr in work_area.mask_layers()]
        ids = {lyr.id() for lyr in tree}
        lines = [
            lyr for role in self.LINES_ON_TOP for lyr in [self.layer(role)] if lyr is not None and lyr.id() in ids
        ]
        rest = [lyr for lyr in tree if lyr not in mask and lyr not in lines]
        # 0.105.45 (Fen 261223, an aerial photo added under everything in the Layers panel: "for some reason all of
        # ridge draws below it, even with the ortho being at the bottom ... Id like to be able to work over the
        # ortho"): a layer that is not Ridge's and lies under all of Ridge's in the panel was taken with the
        # terrain's layers, and went wherever Terrain is in the draw order (over the plants and the contours, when
        # Terrain was moved up). What the person put under Ridge is drawn under all of Ridge, whatever that order
        from . import phase_layers

        ridges = [
            k
            for k, lyr in enumerate(tree)
            if str(lyr.customProperty(ROLE) or "") or str(lyr.customProperty(phase_layers.PHASE_ROLE) or "")
        ]
        last = max(ridges) if ridges else -1
        beneath_all = [lyr for k, lyr in enumerate(tree) if k > last and lyr in rest]
        rest = [lyr for lyr in rest if lyr not in beneath_all]
        phase_tree = [lyr for lyr in rest if str(lyr.customProperty(phase_layers.PHASE_ROLE) or "")]
        rest = [lyr for lyr in rest if lyr not in phase_tree]
        # 0.45 (Fen 261210: "context layers (QGIS and CAD) should always show beneath IFC elements"): those kept
        # beneath the design go just above Ridge's terrain (or last), whatever their place in the panel
        from .ridge_core import beneath

        def role_of(lyr):
            return str(lyr.customProperty(ROLE) or "")

        # 0.105.23 (Fen 261222: "a toggle to 'always show above' ... it would always draw at the top of the order"):
        # those go over everything but the work area's mask (whatever Beneath the design says)
        above = [lyr for lyr in rest if role_of(lyr).startswith(("context:", "cad:"))
                 and beneath.above(self.project, role_of(lyr))]  # fmt: skip
        rest = [lyr for lyr in rest if lyr not in above]
        under = [lyr for lyr in rest if role_of(lyr).startswith(("context:", "cad:"))
                 and beneath.below(self.project, role_of(lyr))]  # fmt: skip
        rest = [lyr for lyr in rest if lyr not in under]
        # 0.82.0 (Fen 261217: "in QGIS also entourage and objects should always be drawn over hardscape too"; "In QGIS
        # it was drawing below the hardscape, so they become faint"): the paving and its lines go just above the
        # terrain and what is kept beneath the design, so everything else (contours, plants, entourage, objects)
        # draws over it, wherever it sits in the panel
        paving = [lyr for lyr in rest if role_of(lyr) in self.PAVING]
        rest = [lyr for lyr in rest if lyr not in paving]
        # 0.105.26 (Fen 261222: "a draw order list for major elements ... Right now contours come through buildings
        # and its very confusing"): the major elements in the project's draw order (`draworder`), the top first: the
        # contours no longer over everything; the terrain's own layers (and what is kept beneath the design, just
        # over them) where Terrain is in the list; whatever is of no kind over all of them, as before
        from .ridge_core import draworder

        contours = [lyr for lyr in lines if role_of(lyr) in draworder.ROLES["contours"]]
        lines = [lyr for lyr in lines if lyr not in contours]
        # (0.105.48, Fen 261224: "add the point clouds to the draw order, and put them between hardscape and
        # terrain": they were of no kind, over everything)
        clouds = [lyr for lyr in rest if draworder.kind_of_role(role_of(lyr)) == "pointclouds"]
        rest = [lyr for lyr in rest if lyr not in clouds]
        at = next((k for k, lyr in enumerate(rest) if role_of(lyr).startswith("terrain:")), len(rest))
        of = {"terrain": under + rest[at:], "hardscape": paving, "contours": contours, "pointclouds": clouds}
        upper = rest[:at]
        for kind in ("planting", "objects", "structures"):
            of[kind] = [lyr for lyr in upper if draworder.kind_of_role(role_of(lyr)) == kind]
        other = [lyr for lyr in upper if not any(lyr in of[k] for k in ("planting", "objects", "structures"))]
        ranked = [lyr for kind in reversed(draworder.order(self.project)) for lyr in of[kind]]
        ordered_phases = phase_layers.order_layers(self, phase_tree)
        order = mask + above + lines + other + ranked + ordered_phases + beneath_all
        if (
            not lines
            and not under
            and not paving
            and not above
            and not contours
            and not clouds
            and not ordered_phases
        ):
            return
        if not root.hasCustomLayerOrder() or [x.id() for x in root.customLayerOrder()] != [x.id() for x in order]:
            root.setCustomLayerOrder(order)
            root.setHasCustomLayerOrder(True)

    def _load_layers(self):
        p = self.project
        group = self._find_group()
        name = Names.root(p.ifc_project.Name, self.phase_name(), self.state_name())
        if group is not None:
            group.setName(name)
        self.group_name = name
        sub = {r: r for r in self.SUBGROUPS}  # group roles; groups are made only when a layer is new
        oe, on, oh = p.origin
        roles = {
            "areas",
            "linears",
            "targets",
            "rail_preview",
            "stations",
            "station_labels",
            "vertex_labels",
            "profiles",
            "plants",
            "plant_outlines",
            "plant_lines",
            "plant_canopy",
            "terrain:finished",
            "terrain:existing",
        }

        self._load_grading(sub["group:terrain"], oe, on, oh)
        roles |= self._load_tin_inputs()
        from .analysis_layers import load_all as _load_analyses

        aroles, self._analysis_guids = _load_analyses(self)
        roles |= aroles
        self._load_plants(sub["group:planting"], oe, on, oh)
        for name in context.layers(p):
            try:  # (one context layer that can't be drawn never stops the rest, the terrain included)
                if self._load_context(sub["group:context"], name):
                    roles.add(f"context:{name}")
            except Exception as e:
                ridge_log.caught(e, f"drawing the context layer {name}")
                roles.add(f"context:{name}")  # (its layer, if any, kept as it was)
        from . import cad_layers

        croles, self._cad_guids = cad_layers.load_all(self)  # linked drawings (0.19, Fen 261201)
        roles |= croles
        for chunk, grole in ((Chunk.HARDSCAPE, "group:hardscape"), (Chunk.ENTOURAGE, "group:entourage")):
            roles |= self._load_objects(sub[grole], chunk, oe, on)
        if self.load_hardscape(sub["group:hardscape"]) is not None:
            roles.add("hardscape")
            # (0.67.0: its seams and panel lines, made with it, kept with it: they were removed again here)
            roles |= {r for r in ("hardscape_seams", "hardscape_panels") if self.layer(r) is not None}
        if self.load_retaining_walls(sub["group:hardscape"]) is not None:  # 0.34
            roles.add("retaining_walls")
        roles |= self.load_planting_areas(sub["group:planting"])
        roles |= self.load_clearings(sub["group:planting"])  # 0.31
        try:  # (0.105.44: protected trees, marked whether or not there is any clearing)
            roles |= self._load_protected(sub["group:planting"])
        except Exception as e:  # never silently, never in the way of the rest
            from .ridge_core import log

            log.caught(e, "marking the protected trees")
        roles |= self.load_buildings(sub["group:hardscape"])  # 0.32
        try:  # (0.105.56: the point clouds' hidden areas, an editable layer)
            roles |= self.load_cloud_hidden()
        except Exception as e:  # never silently, never in the way of the rest
            ridge_log.caught(e, "drawing the point clouds' hidden areas")
        roles |= self.load_ground_rings(sub["group:planting"])
        roles |= self.load_section_lines(sub["group:terrain"])
        try:  # (0.103.0) the wind studies' heat maps
            roles |= self.load_wind(sub["group:terrain"])
        except Exception as e:  # never silently
            ridge_log.caught(e, "drawing the wind studies")
        try:  # (0.71.0: the plan's cut, as its switch has it; kept through a full load)
            from qgis.core import QgsProject

            on = bool(QgsProject.instance().readBoolEntry("ridge", "plans_on", False)[0])
            if self.load_plan_cut(on) is not None:
                roles.add("plan_cut")
        except Exception as e:  # never silently: the rest still loaded
            ridge_log.caught(e, "drawing the plan's cut")
        roles |= self.load_spot_elevations(sub["group:terrain"])  # (0.45)
        roles |= self.load_notes(sub["group:terrain"])  # (0.105.36: Dimensions and Leaders)
        try:  # soils (0.27): derived display only; said, the rest still drawn
            roles |= self.load_soils(sub["group:terrain"])
        except Exception as e:
            ridge_log.caught(e, "drawing the soils")
            roles |= {r for r in ("soil_units", "test_pits", "soil_crossings", "soil_exposed") if self.layer(r)}
        roles |= self._load_point_clouds(sub["group:surveys"])
        roles |= self._load_result_rasters(sub["group:terrain"])

        prepared = getattr(self, "prepared", None) or self.prepare_display()
        self.prepared = None
        tg = sub["group:terrain"]
        for kind in ("FINISHED", "EXISTING"):
            src, fmt = prepared[kind]
            role = "terrain:" + kind.lower()
            self._sync_terrain(role, Names.layer(role), src, fmt, kind == "FINISHED", tg)
        extras = (
            ("CONTOURS_FINISHED", "contours:finished", styles.style_contours, True),
            ("CONTOURS_EXISTING", "contours:existing", styles.style_contours, False),
            ("CUTFILL", "terrain:cutfill", styles.style_cut_fill, False),
            ("CUTFILL_OUTLINE", "terrain:cutfill_outline", styles.style_cut_fill_outline, False),
        )
        for key, role, style_fn, visible in extras:
            if prepared.get(key):
                together = role in self.CUTFILL_ROLES  # cut and fill with its outline: one group
                into = self._part_group("group:cutfill", tg) if together else tg
                self._sync_file_layer(role, Names.layer(role), prepared[key], style_fn, visible, into)
                roles.add(role)
        if any(r in roles for r in self.CUTFILL_ROLES):
            self._gather(self.CUTFILL_ROLES, self._part_group("group:cutfill", tg))
        self.apply_contour_labels()
        if self.load_new_contours(tg) is not None:
            roles.add("terrain:new_contours")
        try:
            if self.load_contours_overlay(tg) is not None:
                roles.add("contours:overlay")
        except Exception as e:  # derived display only: said, never stops a Refresh
            ridge_log.caught(e, "Contours Overlay")
        try:
            if self.load_slope(tg) is not None:
                roles.add("terrain:slope")
        except Exception as e:  # derived display only: said, never stops a Refresh
            ridge_log.caught(e, "Slope Analysis")
        try:
            roles |= self.load_wetness(tg)
        except Exception as e:  # derived display only: said, never stops a Refresh
            ridge_log.caught(e, "Wetness Index")
            roles |= {r for r in self.WETNESS_ROLES if self.layer(r) is not None}

        for role, lid in list(self.layers.items()):  # layers that no longer exist
            lyr = QgsProject.instance().mapLayer(lid)
            if role not in roles:
                if lyr is not None:
                    QgsProject.instance().removeMapLayer(lid)
                del self.layers[role]
                self.loaded.pop(role, None)

        for grole in self.SUBGROUPS:  # every group, even empty: somewhere to put entourage (RDG 0.6.7)
            self._subgroup(grole)
        from .tin_layers import TinLayers

        TinLayers.remove_groups_except(getattr(self, "_tin_guids", set()))
        from .analysis_layers import AnalysisLayers

        AnalysisLayers.remove_groups_except(getattr(self, "_analysis_guids", set()))
        cad_layers.remove_groups_except(getattr(self, "_cad_guids", set()))
        try:
            self.arrange()  # (once per project: layers from earlier versions put in order)
        except Exception as e:  # the order is a convenience: said, never stops showing the state
            ridge_log.caught(e, "putting the layers in order")
        QgsProject.instance().writeEntry("ridge", "project_path", str(p.path))
        qgz = QgsProject.instance().fileName()
        if qgz:  # (0.105.37: its path from the QGIS project too, for another computer)
            from .ridge_core import util

            try:
                QgsProject.instance().writeEntry("ridge", "project_rel",
                                                 util.portable_rel(str(p.path), os.path.dirname(qgz)))  # fmt: skip
            except ValueError:  # (another drive)
                QgsProject.instance().writeEntry("ridge", "project_rel", "")
        self.apply_contour_extent()
        if self.on_layers_changed:
            self.on_layers_changed()

    def apply_contour_labels(self):
        """The contour layers labeled as Terrain's Contour labels say (0.18.8)."""
        for role in ("contours:finished", "contours:existing"):
            lyr = self.layer(role)
            if lyr is not None:
                from . import contours

                # (0.31: the major's at its interval, the minor's on every other contour)
                styles.contour_labels(lyr, self.contours.contour_labels_major, self.contours.contour_labels_minor,
                                      self.contours.contour_labels_major_every, contours.interval())  # fmt: skip

    def load_contours_overlay(self, group=None):
        """Contours Overlay (0.18.8, Fen 261201): the chosen terrain's contours, plain black, as thick
        as the normal 1' contours; no layer while it's None."""
        from . import contours

        role = "contours:overlay"
        if not self.contours.contours_overlay:
            lyr = self.layer(role)
            if lyr is not None:
                QgsProject.instance().removeMapLayer(lyr.id())
                self.layers.pop(role, None)
            return None
        segs, levels = self.contours_overlay_segments(contours.interval())
        p = self.project
        oh = p.origin[2]
        fields = [make_field("ELEV", "float")]

        def feats(lyr):
            out = []
            lines = {}
            for sg, lev in zip(segs, levels, strict=True):
                lines.setdefault(round(float(lev), 4), []).append(sg[:, :2])
            for lev, parts in lines.items():
                merged = shapely.line_merge(shapely.MultiLineString(parts))
                for g in shapely.get_parts(merged):
                    xy = np.asarray(g.coords)
                    mx, my = p.to_map_xy(xy[:, 0], xy[:, 1])
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(np.column_stack([mx, my])))))
                    f.setAttributes([round(lev + oh, 3)])
                    out.append(f)
            return out

        return self._sync_vector(role, "LineString", Names.layer(role), fields, feats, styles.style_contours_overlay,
                                 group or self._subgroup("group:terrain"))  # fmt: skip

    def load_slope(self, group=None):
        """Slope Analysis (0.18.7, Fen 261201): the ending terrain's slope in its classes, a hard
        change at each break; no layer while it's off."""
        from qgis.core import QgsDataProvider

        from . import raster
        from .ridge_core import slope

        role = "terrain:slope"
        lyr = self.layer(role)
        fin = self.layer("terrain:finished")
        if not self.slope.slope_on or fin is None or fin.providerType() != "gdal":
            if lyr is not None:
                QgsProject.instance().removeMapLayer(lyr.id())
                self.layers.pop(role, None)
            return None
        path = raster.slope_file(self.project, fin.source())
        if path is None:
            return None
        label = Names.layer(role)
        if lyr is None:
            lyr = QgsRasterLayer(str(path), label)
            self._add(lyr, role, group or self._subgroup("group:terrain"), visible=True)
        elif lyr.source() != str(path):
            lyr.setDataSource(str(path), label, "gdal", QgsDataProvider.ProviderOptions())
        # (the project's own: every time)
        styles.style_slope(lyr, slope.breaks(self.project), self.slope.slope_hidden())
        lyr.triggerRepaint()
        return lyr

    WETNESS_ROLES = ("wetness:twi", "wetness:twi_plain", "wetness:sti", "wetness:weights", "wetness:groups",
                     "terrain:wetness")  # fmt: skip

    def load_wetness(self, group=None) -> set:
        """Wetness Index (0.66.0; 0.68.0, Fen 261215: "Ideally each would be in the layers including the weights"):
        the last result for the terrain as it is now, each part a layer of the Wetness Index group (the index
        chosen in Show visible, the others there to switch on); none while it's off or there is none. Never worked
        out by a Refresh (SAGA takes its time). Returns the roles shown."""
        from qgis.core import QgsDataProvider

        from . import wetness_qgis
        from .ridge_core import wetness

        have = (wetness_qgis.current_files(self.project, self.sid) or {}) if self.wetness.wetness_on else {}
        shown = wetness.settings(self.project)["show"]
        root = QgsProject.instance().layerTreeRoot()
        out = set()
        for role in self.WETNESS_ROLES:
            key = role.partition(":")[2]
            lyr = self.layer(role)
            path = have.get(key)
            if path is None:
                if lyr is not None:
                    QgsProject.instance().removeMapLayer(lyr.id())
                    self.layers.pop(role, None)
                continue
            label = Names.layer(role)
            if lyr is None:
                lyr = QgsRasterLayer(str(path), label)
                self._add(lyr, role, self._part_group("group:wetness", "group:terrain"), visible=key == shown)
            elif lyr.source() != str(path):
                lyr.setDataSource(str(path), label, "gdal", QgsDataProvider.ProviderOptions())
            node = root.findLayer(lyr.id())
            if node is not None and node.itemVisibilityChecked() != (key == shown):
                node.setItemVisibilityChecked(key == shown)
            style = {"weights": styles.style_wetness_weights, "groups": styles.style_soil_groups}
            style.get(key, styles.style_wetness)(lyr)
            lyr.triggerRepaint()
            out.add(role)
        if not out:
            g = self._part_group("group:wetness", "group:terrain", create=False)
            if g is not None and not g.children():
                g.parent().removeChildNode(g)
        return out

    def load_new_contours(self, group=None):
        """New Contours (0.18.6, Fen 261130): the contours that changed, thick and red; no layer
        while they're off."""
        if not self.contours.new_contours_on:
            self.remove_role("terrain:new_contours")
            return None
        try:
            segs, levels = self.contours.new_contours(sid=self.sid)
        except Exception as e:  # never silently
            ridge_log.caught(e, "New Contours")
            raise
        p = self.project
        oh = p.origin[2]
        fields = [make_field("ELEV", "float")]

        def feats(lyr):
            out = []
            for sg, lev in zip(segs, levels, strict=True):
                mx, my = p.to_map_xy(sg[:, 0], sg[:, 1])
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(np.column_stack([mx, my])))))
                f.setAttributes([round(float(lev) + oh, 3)])
                out.append(f)
            return out

        if group is None:
            group = self._subgroup("group:terrain")
        return self._sync_vector("terrain:new_contours", "LineString", Names.layer("terrain:new_contours"), fields,
                                 feats, styles.style_new_contours, group)  # fmt: skip

    contours_property_only = False  # Terrain's "contours in the property only" toggle (this app only)

    def apply_contour_extent(self):
        """0.31 (Fen 261205): the contour layers drawn as Terrain's Major and Minor rows say: each shown or
        not, at the major interval, and beyond the property or not (a row's toggle off: only the lines that
        touch the property boundary). Labels as the rows say, too."""
        from .ridge_core import zones

        prop = None
        c = self.contours
        if self.project is not None and not (c.contours_major_outside and c.contours_minor_outside):
            area = zones.get(self.project)["property"]
            prop = self.project.geom_to_map(area).wkt if area is not None else None
        for role in ("contours:finished", "contours:existing"):
            lyr = self.layer(role)
            if lyr is None or lyr.type() != lyr.LayerType.Vector:
                continue
            if lyr.providerType() == "ogr" and lyr.subsetString():
                lyr.setSubsetString("")  # (the 0.30 way of keeping to the property: taken off)
            from .ridge_core import linework

            w = {k: v.mm for k, v in linework.kinds(self.project).items()} if self.project is not None else None
            styles.contour_rows(lyr, c.contour_labels_major_every, c.contours_major, c.contours_minor,
                                c.contours_major_outside, c.contours_minor_outside, prop, w)  # fmt: skip
        self.apply_contour_labels()

    def _sync_file_layer(self, role, label, path, style_fn, visible_default, group):
        """A derived layer read from a cache file (contours, cut/fill): source swapped in place."""
        from qgis.core import QgsDataProvider

        lyr = self.layer(role)
        provider = "gdal" if str(path).endswith(".tif") else "ogr"
        ro = bool(getattr(self, "_read_only_view", False))
        if lyr is not None and lyr.providerType() == provider:
            if lyr.name() != label:
                lyr.setName(label)
            if lyr.source() != str(path):
                lyr.setDataSource(str(path), label, provider, QgsDataProvider.ProviderOptions())
            styles.StyleBook.refresh(lyr, style_fn)  # only if Ridge's style for it changed
            if ro:
                styles.seed_overlay_style(lyr, role)
            lyr.triggerRepaint()
            return lyr
        if lyr is not None:
            QgsProject.instance().removeMapLayer(lyr.id())
        lyr = QgsRasterLayer(str(path), label) if provider == "gdal" else QgsVectorLayer(str(path), label, "ogr")
        styles.StyleBook.apply(lyr, style_fn)
        self._add(lyr, role, group, visible=visible_default)
        styles.StyleBook.refresh(lyr, style_fn)  # a remembered style from an older Ridge: replaced
        if ro:
            styles.seed_overlay_style(lyr, role)
        return lyr

    def prepare_display(self, progress=None, sid=None) -> dict:
        """Worker-safe: write (or reuse cached) terrain display files for the active state:
        terrain rasters (or meshes), contours of each, and a cut/fill depth raster."""
        from . import contours, raster

        sid = self.sid if sid is None else sid
        raster.begin_update()  # the graded tiles are found once per update, then shared
        out = {}
        for i, kind in enumerate(("FINISHED", "EXISTING")):
            cb = (lambda pct, i=i: progress(80 + 6 * i + pct / 20, "Preparing terrain display")) if progress else None
            path = raster.terrain_raster_file(self.project, sid, kind, cb)
            out[kind] = (path, "raster") if path else (mesh.terrain_mesh_file(self.project, sid, kind), "mesh")
            if path:
                if progress:
                    progress(92 + 3 * i, "Contours, " + ("Ending" if kind == "FINISHED" else "Starting"))
                try:
                    step = contours.interval()
                    if kind == "FINISHED":  # contour only the graded area
                        ex = raster.terrain_raster_file(self.project, sid, "EXISTING")
                        base = contours.contour_file(ex, step, snap=contours_core.snap(self.project)) if ex else None
                        out["CONTOURS_FINISHED"] = contours.contour_file_tin(
                            self.project,
                            sid,
                            path,
                            step,
                            base,
                            smooth=True,
                            designed=self.rails.designed_ground(sid=sid),
                        )  # (0.70.0: natural ground smoothed, the design as traced)
                        continue
                    out[f"CONTOURS_{kind}"] = contours.contour_file(path, step, snap=contours_core.snap(self.project))
                except Exception as e:  # derived display only: never let it stop a Refresh or Save
                    self.log(f"Contours ({kind.lower()}) could not be generated: {e}")
        if progress:
            progress(97, "Cut and fill")
        out["CUTFILL"] = raster.cut_fill_file(self.project, sid, self.compare_to, self.cutfill_threshold_value())
        out["CUTFILL_OUTLINE"] = raster.cut_fill_outline_file(out["CUTFILL"]) if out["CUTFILL"] else None
        if progress:
            progress(100, "Done")
        return out

    def load_plants(self):
        """The Plants layer again (a plant's eye, its status, Plant Labels: 0.18.1)."""
        oe, on, oh = self.project.origin
        self._load_plants("group:planting", oe, on, oh)

    def _load_plants(self, group, oe, on, oh):
        p, sid = self.project, self.sid
        fields = [
            make_field(GUID, "str"),
            make_field("species", "str"),
            make_field("elevation", "float"),
            make_field("spread", "float"),
            make_field("type", "str"),  # Tree, Shrub, Forb, Grass (0.13, 0.21)
            make_field("status", "str"),  # in this phase: Existing, New, Kill, Remove (0.13; set from the panel)
            # (0.104.1, the outside review of 0.102.0: its plan outline and lines are shapes in their own layers,
            # Plant outlines and Plant lines, not text read again at every draw: ten times quicker to draw); how
            # wide the outline is, for the middle mark's size
            make_field("canopy", "float"),
            # (0.105.26, Fen 261222: the office's own plan symbols: the one this plant is drawn with, "" Ridge's)
            make_field("office_symbol", "str"),
        ]
        from .ridge_core import plansymbols

        # (0.105.30: the file chosen on this computer, else the office library's folder)
        office = self.library.symbols_source() if getattr(self, "library", None) is not None else ""
        office_db = plansymbols.database(office)
        office_of, office_used = {}, set()
        canopy_on, crowns = bool(self.plants.canopy_outline_on), []  # (0.105.26: the trees' crowns as one shape)
        symbol_fields = [make_field(GUID, "str"), make_field("status", "str")]
        shapes = {}  # {GlobalId: (status, outline, lines)} on the map, as the plants' features are worked out
        pid = self.phase_id()
        from .ridge_core import plantmodels

        rings = {}  # a type's outline round its plant (project units), worked out once
        mature = {}
        from .ridge_core import plantlife

        def ring_of(t, spread):
            key = t.GlobalId if t is not None else ""
            if key not in rings:
                ring = plantmodels.footprint(t) if t is not None and plantmodels.has_model(t) else None
                if ring is None:  # a circle its spread wide (Fen 261125: the model's outline when it has one)
                    a = np.linspace(0, 2 * np.pi, 33)[:-1]
                    ring = np.column_stack([np.cos(a), np.sin(a)]) * float(spread) / 2
                rings[key] = ring
            return rings[key]

        symbols = {}

        def symbol_of(t, spread):
            """Its type's plan symbol at its mature size (worked out once)."""
            key = t.GlobalId if t is not None else ""
            if key not in symbols:
                style = plantmodels.plan_style(t) if t is not None else "outline"
                lines = plantmodels.branch_lines(t) if style == "branches" else ()
                symbols[key] = plantmodels.plan_symbol(style, ring_of(t, spread), lines, spread)
            return symbols[key]

        def to_map(g, x, y):
            return shapely.transform(g, lambda c: np.column_stack(p.to_map_xy(x + c[:, 0], y + c[:, 1])))

        def own_r(t, spread):
            r0 = ring_of(t, spread)
            return float(np.max(np.hypot(r0[:, 0], r0[:, 1]))) if len(r0) else 1.0

        def feats(lyr):
            out = []
            from .ridge_core import fromscan

            # 0.33 (Fen 261206): Show scanned trees as Points: their plants not drawn
            as_points = {e.GlobalId for e in fromscan.scanned(p, "tree")} if self.scan.scan_plants_hidden() else set()
            shown = [el for el in plants.plants(p) if states.visible(p, el, sid) and el.GlobalId not in as_points]
            try:  # each plant's size on the timeline's date (0.18.6, Fen 261130)
                life = self._plant_life(shown)
            except Exception as e:  # never silently: drawn at its mature size
                ridge_log.caught(e, "the plants on the timeline's date")
                life = {}
            every = plants.statuses(p, shown, pid)  # (0.104.1: all at once)
            for el in shown:
                status = every[el.GlobalId]
                if not plants.drawn(status):  # removed (0.102.0: in its own phase too)
                    continue
                t = plants.ifcopenshell.util.element.get_type(el)
                if t is not None and self.item_hidden("plants", t.GlobalId):  # its eye (0.18.1)
                    continue
                x, y, z = states.position(p, el, sid)
                key = t.GlobalId if t is not None else ""
                if key not in mature:  # its mature width: its own, else its type's default (0.18.6)
                    mature[key] = float(plantlife.value(p, t, "MatureSpread")[0]) if t is not None else 10.0
                spread = mature[key]
                ring = ring_of(t, spread)
                st = life.get(el.GlobalId)
                if st is not None and len(ring):  # its outline at its size then
                    pt = plants.cached_pset(t, "Ridge_PlantType") or {}
                    if plantmodels.has_model(t):  # its model keeps its shape, scaled by its height (as Blender)
                        mh = float(pt.get("ModelHeight") or 0.0)
                        k = st["height"] / mh if mh > 0 else 1.0
                    else:
                        own = 2 * float(np.max(np.hypot(ring[:, 0], ring[:, 1])))
                        k = st["spread"] / own if own > 0 else 1.0
                    ring = ring * k
                    spread = float(spread) * k if plantmodels.has_model(t) else st["spread"]
                # its plan symbol (0.21, Fen 261202): the outline, in scallops, with branches or spokes, or a circle
                kk = float(np.max(np.hypot(ring[:, 0], ring[:, 1]))) / max(own_r(t, spread), 1e-9) if len(ring) else 1
                poly, lines = symbol_of(t, spread)
                poly = shapely.affinity.scale(poly, kk, kk, origin=(0, 0)) if poly is not None else None
                lines = shapely.affinity.scale(lines, kk, kk, origin=(0, 0)) if lines is not None else None
                outline = to_map(poly, x, y) if poly is not None and not poly.is_empty else None
                drawn = to_map(lines, x, y) if lines is not None and not lines.is_empty else None
                canopy = float(outline.bounds[2] - outline.bounds[0]) if outline is not None else 0.0
                if key not in office_of:
                    office_of[key] = plansymbols.symbol_for(p, t, office) if office_db is not None else ""
                mine = office_of[key]
                if canopy_on and outline is not None and t is not None and plants.plant_type(t) == "Tree":
                    crowns.append(outline)  # (a part of the canopy: neither its own outline nor a symbol)
                    outline = drawn = None
                    mine = ""
                elif mine:  # (the office's symbol is its outline: Ridge's own is not drawn under it)
                    outline = drawn = None
                    office_used.add(mine)
                shapes[el.GlobalId] = (status, outline, drawn)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.Point(*p.to_map_xy(x, y)))))
                f.setAttributes([el.GlobalId, t.Name if t else "", round(z + oh, 2), float(spread),
                                 plants.plant_type(t) if t else "", status, round(canopy, 3),
                                 mine])  # fmt: skip
                out.append(f)
            return out

        def worked_out():
            """The plants' shapes, worked out with their points (or alone, when the Plants layer is kept as it is
            with edits Refresh has not applied)."""
            if not shapes:
                from qgis.core import QgsFields

                qf = QgsFields()
                for fld in fields:
                    qf.append(fld)
                feats(type("Fields", (), {"fields": staticmethod(lambda: qf)})())
            return shapes

        def outline_feats(lyr):
            out = []
            for guid, (status, outline, _lines) in worked_out().items():
                if outline is not None:
                    f = QgsFeature(lyr.fields())
                    parts = list(getattr(outline, "geoms", [outline]))
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(parts))))
                    f.setAttributes([guid, status])
                    out.append(f)
            return out

        def canopy_feats(lyr):
            worked_out()
            if not crowns:
                return []
            whole = shapely.union_all([c if c.is_valid else c.buffer(0) for c in crowns])
            parts = [g for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon" and not g.is_empty]
            f = QgsFeature(lyr.fields())
            f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(parts))))
            f.setAttributes([len(crowns), round(float(whole.area), 1)])
            return [f]

        def line_feats(lyr):
            out = []
            for guid, (status, _outline, drawn) in worked_out().items():
                if drawn is not None:
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiLineString(
                        list(getattr(drawn, "geoms", [drawn]))))))  # fmt: skip
                    f.setAttributes([guid, status])
                    out.append(f)
            return out

        lyr = self._sync_vector("plants", "Point", Names.layer("plants"), fields, feats, styles.style_plants, group)
        self._sync_vector("plant_outlines", "MultiPolygon", Names.layer("plant_outlines"), symbol_fields,
                          outline_feats, styles.style_plant_outlines, group)  # fmt: skip
        self._sync_vector("plant_lines", "MultiLineString", Names.layer("plant_lines"), symbol_fields, line_feats,
                          styles.style_plant_lines, group)  # fmt: skip
        self._sync_vector("plant_canopy", "MultiPolygon", Names.layer("plant_canopy"),
                          [make_field("trees", "int"), make_field("area", "float")], canopy_feats,
                          styles.style_plant_canopy, group)  # fmt: skip
        if lyr is not None:
            try:  # (0.105.26) the office's plan symbols, sized to each crown; none: Ridge's own again
                if not office_used:
                    worked_out()  # (the layer kept as it was: which symbols its plants use, worked out here)
                styles.office_plant_symbols(lyr, str(office_db) if office_db is not None else None, office_used)
            except Exception as e:  # never silently: Ridge's own symbols stay
                ridge_log.caught(e, "drawing the plants with the office's plan symbols")
        if lyr is not None:  # Plant Labels (Fen 261125)
            lyr.setLabelsEnabled(bool(self.plants.plant_labels_on))

    # The grading layers' fields (RDG request 0.8.6: pads are Areas; Linears are new). Everything
    # else about an Area or a Linear is in its options in the panel.
    AREA_FIELDS = (("id", "str"), ("name", "str"), ("elevation", "float"), ("slope", "float"),
                   ("direction", "float"))  # fmt: skip
    LINEAR_FIELDS = (("id", "str"), ("name", "str"))
    TARGET_FIELDS = (("id", "str"), ("name", "str"))

    def _load_grading(self, group, oe, on, oh, extras=True):
        """The Areas (polygons) and Alignments (lines, with their heights) of the active state."""
        p, sid = self.project, self.sid

        def area_feats(lyr):
            out = []
            for el in grading.elements(p, grading.AREA, sid):
                prm = grading.params(el)
                f = QgsFeature(lyr.fields())
                f.setGeometry(_curve_geometry(p, prm, closed=True))  # (0.84: its arcs as arcs, #48)
                f.setAttributes([el.GlobalId, grading.tag_of(el), el.Name, round(prm["Elevation"] + oh, 3),
                                 float(prm["Slope"]), float(prm["Direction"])])  # fmt: skip
                out.append(f)
            return out

        def linear_feats(lyr):
            out = []
            for el in grading.elements(p, grading.LINEAR, sid):
                prm = grading.params(el)
                f = QgsFeature(lyr.fields())
                f.setGeometry(_curve_geometry(p, prm, closed=False))
                f.setAttributes([el.GlobalId, grading.tag_of(el), el.Name])
                out.append(f)
            return out

        def fields(spec):
            return [make_field(GUID, "str")] + [make_field(n, t) for n, t in spec]

        # 0.84.0 (#48, Fen 261217): curve layers, so an arc drawn in QGIS stays an arc (an older Polygon or
        # LineStringZ layer is made again as one of these at the next load)
        self._sync_vector("areas", "CurvePolygon", Names.layer("areas"), fields(self.AREA_FIELDS), area_feats,
                          styles.style_areas, group)  # fmt: skip
        self._sync_vector("linears", "CompoundCurveZ", Names.layer("linears"), fields(self.LINEAR_FIELDS),
                          linear_feats, styles.style_linears, group)  # fmt: skip

        def target_feats(lyr):  # target lines sides grade to (0.8.8)

            out = []
            for el in grading.targets(p, sid):
                f = QgsFeature(lyr.fields())
                line = shapely.LineString(p.map_points(grading.target_points(el)[:, :2]))
                f.setGeometry(geom_from_wkb(shapely.to_wkb(line)))
                f.setAttributes([el.GlobalId, (cached_pset(el, grading.TARGET_PSET) or {}).get("Id", ""), el.Name])
                out.append(f)
            return out

        self._sync_vector("targets", "LineString", Names.layer("targets"), fields(self.TARGET_FIELDS), target_feats,
                          styles.style_targets, group)  # fmt: skip
        if extras:
            self.load_rail_preview(group, stations=False)
            self.load_stations(group)

    def load_rail_preview(self, group=None, edited=None, stations=True):
        """The rail preview layer (RDG request 0.8.8: on by default, a toggle): each Area's and
        Alignment's base edge and top of slope, worked out without a Refresh. Display only: never
        read back as edits (it isn't in self.loaded). edited: lines being edited, not yet in the IFC."""
        from qgis.core import QgsProject

        if group is None:
            lyr = self.layer("areas") or self.layer("linears")
            node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
            group = node.parent() if node is not None else None
        prev = self.rails.rail_preview(edited=edited)  # (0.60.2: with it off, the limit of grading alone, if on)

        def feats(lyr):
            out = []
            for item in prev.values():
                for rail, lines in item["lines"].items():
                    if rail == "Armature":  # (0.44: the line as graded is the Alignments' own, always shown)
                        continue
                    for line in lines:
                        if len(line) < 2:
                            continue
                        f = QgsFeature(lyr.fields())
                        f.setGeometry(
                            geom_from_wkb(shapely.to_wkb(shapely.LineString(self.project.map_points(line[:, :2]))))
                        )
                        f.setAttributes([item["tag"], rail])
                        out.append(f)
            return out

        fields = [make_field("id", "str"), make_field("rail", "str")]
        lyr = self._sync_vector("rail_preview", "LineString", Names.layer("rail_preview"), fields, feats,
                                styles.style_rail_preview, group)  # fmt: skip
        self.loaded.pop("rail_preview", None)  # display only: never an edit
        lyr.setReadOnly(True)
        if stations:  # the stations reach the preview's edges (Fen 261125)
            self.load_stations()
        self.lines_on_top()  # (a layer made now goes over the rest too)
        return lyr

    def reload_grading_lines(self):
        """Only the Areas, Alignments (their profile heights) and their stations drawn again (0.33.4): a station's or
        a vertex's change, without loading every layer (Fen 261207: 5 seconds a change)."""
        from qgis.core import QgsProject

        lyr = self.layer("areas") or self.layer("linears")
        node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
        self._load_grading(node.parent() if node is not None else None, *self.project.origin)
        self.load_stations()
        if self.on_layers_changed:
            self.on_layers_changed()

    def load_stations(self, group=None):
        """Each Alignment's stations (0.10.0; Fen 261122): a tick every 25 ft, labeled every 100 ft,
        and each station across the line with its label. Display only: never read as an edit."""
        from qgis.core import QgsProject

        if group is None:
            lyr = self.layer("linears")
            node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
            group = node.parent() if node is not None else None
        hidden = set(getattr(self, "hidden_lines", set()) or set())
        marks = [m for m in self.alignments.station_marks(sid=self.sid) if m["guid"] not in hidden]

        def across(xy, u, half, right=None):
            n = np.array([-u[1], u[0]])
            c = np.asarray(xy, float)
            ends = self.project.map_points(np.array([c - n * half, c + n * (half if right is None else right)]))
            return shapely.LineString(ends[:, :2])

        def feats(lyr):
            out = []
            for m in marks:
                for _st, xy, u, major in m["ticks"]:
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(across(xy, u, m["half"] * (0.8 if major else 0.5)))))
                    f.setAttributes([m["tag"], m["guid"], "major" if major else "tick"])
                    out.append(f)
                placed = [s for s in m["stations"] if s.xy is not None]
                for s, (left, right) in zip(placed, m["station_span"], strict=True):
                    xy, u = m["layout"].at(s.distance)
                    f = QgsFeature(lyr.fields())  # (out to the rail preview's edges: Fen 261125)
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(across(xy, u, left, right))))
                    f.setAttributes([m["tag"], m["guid"], "station"])
                    out.append(f)
            return out

        quadrant = {"start": 5, "end": 3, "above": 1, "below": 7}  # QGIS's quadrants: right, left, above, below

        points = []  # 0.43: each station where it is, for its label on hover and a click (station_hover.py)

        def label_feats(lyr):
            out = []
            for m in marks:
                for q in m["labels"]:
                    if q.get("station") and q.get("at") is not None:
                        mx, my = self.project.map_points(np.array([q["at"]]))[0][:2]
                        ends = q.get("ends") or (q["at"], q["at"])  # (0.43.1: its whole line)
                        e = self.project.map_points(np.array(ends, float))
                        points.append((float(mx), float(my), m["guid"], q["station"], q["text"],
                                       tuple(map(float, e[0][:2])), tuple(map(float, e[1][:2]))))  # fmt: skip
                    f = QgsFeature(lyr.fields())
                    at = q["xy"] if q["kind"] == "tick" or q.get("at") is None else q["at"]  # (0.44: at its point)
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.Point(self.project.map_points(at)))))
                    f.setAttributes([m["tag"], m["guid"], q["kind"], q["text"], -float(q["angle"]),
                                     quadrant[q["anchor"]], label_html(q)])  # fmt: skip
                    out.append(f)
            return out

        fields = [make_field("id", "str"), make_field("ridge_guid", "str"), make_field("kind", "str")]
        lyr = self._sync_vector("stations", "LineString", Names.layer("stations"), fields, feats,
                                styles.style_stations, group)  # fmt: skip
        lfields = fields + [make_field("label", "str"), make_field("angle", "float"), make_field("quad", "int"),
                            make_field("html", "str")]  # fmt: skip
        labels = self._sync_vector("station_labels", "Point", Names.layer("station_labels"), lfields, label_feats,
                                   styles.style_station_labels, group)  # fmt: skip
        self.station_points = points
        self.load_vertex_labels(group)  # (0.61.0)
        for role, layer in (("stations", lyr), ("station_labels", labels)):
            self.loaded.pop(role, None)  # display only: never an edit
            layer.setReadOnly(True)
        self.show_station_labels()

        def profile_feats(lyr):  # each Linear's line as graded in 3D (0.44: every one, dotted black; profile view)
            out = []
            for m in marks:
                line = m.get("effective_line")
                if line is None or len(line) < 2:
                    continue
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(self.project.map_points(line)))))
                f.setAttributes([m["tag"], m["guid"], "profile"])
                out.append(f)
            return out

        prof = self._sync_vector("profiles", "LineStringZ", Names.layer("profiles"), fields, profile_feats,
                                 styles.style_profiles, group)  # fmt: skip
        self.loaded.pop("profiles", None)
        prof.setReadOnly(True)
        return lyr

    def load_retaining_walls(self, group=None):
        """Each retaining wall of a cross-section (0.34), outlined: display only, worked out from the Alignments
        and their cross-sections (changed in the Cross-sections list)."""
        from .ridge_core import retaining
        from .ridge_core.sampling import GradeSampler

        try:
            walls = retaining.all_walls(self.project, self.sid, GradeSampler(self.project, self.sid))
        except Exception as e:  # never silently, never in the way of the rest
            from .ridge_core import log

            log.caught(e, "working out the retaining walls")
            walls = []
        if not walls and self.layer("retaining_walls") is None:
            return None

        def feats(lyr):
            out = []
            for w in walls:
                if self.item_hidden("hardscape", retaining.guid_of(w.row_key())):  # (its row's eye: 0.39)
                    continue
                g = self.project.geom_to_map(w.outline)
                parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]
                if not parts:
                    continue
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(parts))))
                f.setAttributes([w.name, retaining.guid_of(w.row_key()), w.assembly, round(w.height, 2),
                                 round(w.length, 1)])  # fmt: skip
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("assembly", "str"),
                  make_field("height", "float"), make_field("length", "float")]  # fmt: skip
        lyr = self._sync_vector("retaining_walls", "MultiPolygon", Names.layer("retaining_walls"), fields, feats,
                                styles.style_retaining_walls, group)  # fmt: skip
        self.loaded.pop("retaining_walls", None)  # display only: never read as an edit
        lyr.setReadOnly(True)
        return lyr

    def load_hardscape(self, group=None):
        """Each hardscape's outline (0.12), colored by its top layer. A hardscape that follows an Area or an
        Alignment, or is a line with a width, is changed from its options and from what it follows. 0.105.53 (Fen
        261224: "Still not seeing the hardscape edit options for items that arent attached to an alignment/area"):
        an Area hardscape with its own outline is the person's shape: the layer can be edited when there is one,
        and its reshaped outline is taken at Refresh (`reconcile._apply_hardscape_edits`); a change to any other
        is said and drawn again as it was."""
        from .ridge_core import hardscape
        from .ridge_core.sampling import GradeSampler

        if group is None:  # (made the first time a layer is new)
            group = "group:hardscape"
        els = hardscape.elements(self.project, self.sid)
        if not els and self.layer("hardscape") is None:
            return None
        els = [e for e in els if not self.item_hidden("hardscape", e.GlobalId)]  # (its eye: 0.18)
        grade = GradeSampler(self.project, self.sid)

        def feats(lyr):
            out = []
            for el in els:
                try:
                    poly = hardscape.footprint(self.project, el, self.sid, grade)
                except hardscape.HardscapeError:
                    continue
                lay = hardscape.layers(self.project, el)
                top = lay[0][0] if lay else ""
                from .ridge_core import materials

                r, g, b = materials.look(self.project, top)["rgb"]  # (0.44: the project's own look first)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(self.project.geom_to_map(poly), "geoms", [self.project.geom_to_map(poly)])
                     if q.geom_type == "Polygon"]))))  # fmt: skip
                f.setAttributes([hardscape.tag_of(el), el.GlobalId, el.Name or "", top,
                                 f"{int(r * 255)},{int(g * 255)},{int(b * 255)},220"])  # fmt: skip
                out.append(f)
            return out

        fields = [make_field("id", "str"), make_field("ridge_guid", "str"), make_field("name", "str"),
                  make_field("material", "str"), make_field("colour", "str")]  # fmt: skip
        lyr = self._sync_vector("hardscape", "MultiPolygon", Names.layer("hardscape"), fields, feats,
                                styles.style_hardscape, group)  # fmt: skip
        own = any(hardscape.own_outline(e) for e in els) and not getattr(self, "_read_only_view", False)
        if not own:
            self.loaded.pop("hardscape", None)  # all worked out: never read as an edit
        lyr.setReadOnly(not own)
        self.load_seams(group)
        self.load_panel_lines(group, els, grade)
        return lyr

    def load_plan_cut(self, on: bool = True):
        """The plan in use, cut (0.71.0, Fen 261215): what its level passes through inside its outline, as lines
        (buildings, hardscape, the ground's line at that height). Display only; empty when Plans is off."""
        lines = self.plan_cut_lines() if on else []
        if not lines and self.layer("plan_cut") is None:
            return None

        def feats(lyr):
            out = []
            for kind, ln in lines:
                f = QgsFeature(lyr.fields())
                parts = list(shapely.get_parts(self.project.geom_to_map(ln)))
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiLineString(parts))))
                f.setAttributes([kind, len(parts)])
                out.append(f)
            return out

        # (0.105.45: a MultiLineString layer: an area cut through with holes in it is its outline and theirs. The
        # second field is there so a layer of the old kind, of single lines, is made again)
        lyr = self._sync_vector("plan_cut", "MultiLineString", Names.layer("plan_cut"),
                                [make_field("kind", "str"), make_field("rings", "int")], feats,
                                styles.style_plan_cut, "group:terrain")  # fmt: skip
        self.loaded.pop("plan_cut", None)
        lyr.setReadOnly(True)
        return lyr

    def load_panel_lines(self, group=None, els=None, grade=None):
        """Paving's panel lines (0.67.0, Fen 261215: "I would like the seam lines in QGIS too, its important in 2D"):
        thin grey lines where its panels meet. Display only."""
        from .ridge_core import hardscape

        if group is None:
            group = "group:hardscape"
        if els is None:
            els = [e for e in hardscape.elements(self.project, self.sid)
                   if not self.item_hidden("hardscape", e.GlobalId)]  # fmt: skip
        lines = []
        for el in els:
            lines += hardscape.panel_lines(self.project, el, self.sid, grade)
        if not lines and self.layer("hardscape_panels") is None:
            return None

        def feats(lyr):
            out = []
            for ln in lines:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(self.project.geom_to_map(ln))))
                f.setAttributes(["panel"])
                out.append(f)
            return out

        lyr = self._sync_vector("hardscape_panels", "LineString", Names.layer("hardscape_panels"),
                                [make_field("kind", "str")], feats, styles.style_panel_lines, group)  # fmt: skip
        self.loaded.pop("hardscape_panels", None)
        lyr.setReadOnly(True)
        self._over("hardscape_panels", "hardscape")
        return lyr

    def _over(self, role, under) -> None:
        """A layer of role moved just above the layer of under where it is below it in their group (0.70.0: the
        paving's lines made by 0.67 to 0.69 sat under its fill)."""
        a, b = self.layer(role), self.layer(under)
        if a is None or b is None:
            return
        root = QgsProject.instance().layerTreeRoot()
        na, nb = root.findLayer(a.id()), root.findLayer(b.id())
        if na is None or nb is None or na.parent() is not nb.parent():
            return
        kids = na.parent().children()
        if kids.index(na) < kids.index(nb):
            return
        group = na.parent()
        clone = na.clone()
        group.insertChildNode(kids.index(nb), clone)
        group.removeChildNode(na)

    def load_seams(self, group=None):
        """Where hardscapes meet (0.46, Merge on): a thin dark line each. Display only."""
        if group is None:
            group = "group:hardscape"
        lines = self.hardscape.seam_lines(sid=self.sid)
        if not lines and self.layer("hardscape_seams") is None:
            return None

        def feats(lyr):
            out = []
            for ln in lines:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(self.project.map_points(ln)))))
                f.setAttributes(["seam"])
                out.append(f)
            return out

        lyr = self._sync_vector("hardscape_seams", "LineString", Names.layer("hardscape_seams"),
                                [make_field("kind", "str")], feats, styles.style_seams, group)  # fmt: skip
        self.loaded.pop("hardscape_seams", None)
        lyr.setReadOnly(True)
        self._over("hardscape_seams", "hardscape")
        return lyr

    def load_habitat(self, group=None):
        """The habitat pattern as worked out (0.47): woodland outlines, their interior, vernal pools and their rings.
        Display only; none until it is worked out."""
        if group is None:
            group = "group:planting"
        lines = self.habitat.habitat_lines()
        if not any(lines.values()) and self.layer("habitat") is None:
            return None

        def feats(lyr):
            out = []
            for kind, rings in lines.items():
                for r in rings:
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(self.project.map_points(r)))))
                    f.setAttributes([kind])
                    out.append(f)
            return out

        lyr = self._sync_vector("habitat", "LineString", Names.layer("habitat"), [make_field("kind", "str")], feats,
                                styles.style_habitat, group)  # fmt: skip
        self.loaded.pop("habitat", None)
        lyr.setReadOnly(True)
        return lyr

    def load_planting_areas(self, group=None) -> set:
        """Each Planting Area's outline and its plants as points (0.14). Display only: an area is
        changed from its options; its plants are where Ridge Core puts them (the same as in Blender).
        Returns the roles loaded."""
        from .ridge_core import plantareas

        if group is None:
            group = "group:planting"
        els = plantareas.elements(self.project, self.sid)
        if not els and self.layer("planting_areas") is None:
            return set()
        ok, bad = self.planting.planting_area_scatters(sid=self.sid)
        ok = [x for x in ok if not self.item_hidden("planting_areas", x[0].GlobalId)]  # (its eye: 0.18)
        self.planting_area_problems = bad
        levels = dict(plantareas.LEVELS)

        def outlines(lyr):
            out = []
            for el, s, status in ok:
                g = self.project.geom_to_map(plantareas.outline(el))
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]))))  # fmt: skip
                prm = plantareas.params(el)
                f.setAttributes([plantareas.tag_of(el), el.GlobalId, el.Name or "", levels.get(prm["Level"], ""),
                                 len(s), status])  # fmt: skip
                out.append(f)
            return out

        def points(lyr):
            out = []
            for el, s, _status in ok:
                if not len(s) or not s.names:  # (Draft: grass, its outline is enough in plan)
                    continue
                xy = self.project.map_points(np.column_stack([s.xy, s.z]))
                names = [plantareas.plant_name(self.project, g) for g in s.names]
                tag = plantareas.tag_of(el)
                for k in range(len(xy)):
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(QgsGeometry(QgsPoint(float(xy[k, 0]), float(xy[k, 1]), float(xy[k, 2]))))
                    f.setAttributes([tag, names[s.kind[k]] if s.kind[k] >= 0 else "Draft blade",
                                     float(s.scale[k])])  # fmt: skip
                    out.append(f)
            return out

        fields = [make_field("id", "str"), make_field("ridge_guid", "str"), make_field("name", "str"),
                  make_field("level", "str"), make_field("plants", "int"), make_field("status", "str")]  # fmt: skip
        lyr = self._sync_vector("planting_areas", "MultiPolygon", Names.layer("planting_areas"), fields, outlines,
                                styles.style_planting_areas, group)  # fmt: skip
        self.loaded.pop("planting_areas", None)
        lyr.setReadOnly(True)
        pf = [make_field("area", "str"), make_field("plant", "str"), make_field("scale", "float")]
        pts = self._sync_vector("planting_area_plants", "PointZ", Names.layer("planting_area_plants"), pf, points,
                                styles.style_planting_area_plants, group)  # fmt: skip
        self.loaded.pop("planting_area_plants", None)
        pts.setReadOnly(True)
        return {"planting_areas", "planting_area_plants"}

    def load_section_lines(self, group=None) -> set:
        """Each section's line (0.26, Fen 261204) with a tick at each end the way it faces, as a
        section is marked on a plan. Display only: a section is changed from its options (its line
        drawn again there). Returns the roles loaded."""
        from .ridge_core.sectionviews import SectionLine

        if group is None:
            group = "group:terrain"
        secs = [d for d in SectionLine.all(self.project) if not self.item_hidden("sections", d.guid)]
        if not secs and self.layer("section_lines") is None:
            return set()

        def features(lyr):
            out = []
            for d in secs:
                n, segs = d.length, d.segments()
                xy = d.points  # (0.31: bends and all; each end's tick square to its own piece)
                t0 = segs[0][3] * min(max(n * 0.06, 2.0), d.reach)
                t1 = segs[-1][3] * min(max(n * 0.06, 2.0), d.reach)
                # (0.59.0: the line itself first, each end's tick a part of its own: an edit reads the first part)
                g = self.project.geom_to_map(
                    shapely.MultiLineString([xy, [xy[0], xy[0] + t0], [xy[-1], xy[-1] + t1]])
                )
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([d.name, d.guid, d.params["facing"], float(d.params["depth"]), float(n)])
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("facing", "str"),
                  make_field("depth", "float"), make_field("length", "float")]  # fmt: skip
        lyr = self._sync_vector("section_lines", "MultiLineString", Names.layer("section_lines"), fields, features,
                                styles.style_section_lines, group)  # fmt: skip
        # 0.59.0 (Fen 261213: "there's no way to edit [section lines, spot elevations]" in QGIS): editable; its edits
        # are the sections' (reconcile._apply_section_spot_edits)
        lyr.setReadOnly(False)
        return {"section_lines"}

    def load_notes(self, group=None, kinds=None) -> set:
        """Dimensions and Leaders (0.105.36, Fen 261223): each kind a line layer of its own, display only: every
        dimension's or leader's lines as features, its arrowheads and dots closed lines that are filled, and one
        feature of each carrying its text with where the text goes, its turn and its height on the ground (the
        style places the label there itself). Worked out from the design shown each time. One that can't be placed
        is left out (its row says why). Returns the roles loaded."""
        import math

        from .ridge_core import annotate

        if group is None:
            group = "group:terrain"
        roles = set()
        for kind, role in ((annotate.DIMENSION, "dimensions"), (annotate.LEADER, "leaders")):
            if kinds is not None and kind not in kinds:
                continue
            marks = [m for m in self.annotations.marks(kind) if not m.problem and m.text_at is not None]
            if not marks and self.layer(role) is None:
                continue

            def features(lyr, marks=marks):
                out = []
                for m in marks:
                    at = self.project.geom_to_map(shapely.Point(m.text_at))
                    parts = [("line", ln) for ln in m.lines] + [("fill", ln) for ln in m.filled]
                    for k, (part, ln) in enumerate(parts):
                        g = self.project.geom_to_map(shapely.LineString(ln))
                        f = QgsFeature(lyr.fields())
                        f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                        first = k == 0  # (the first line carries the text)
                        f.setAttributes([m.name, m.guid, part, m.text if first else None,
                                         float(at.x) if first else None, float(at.y) if first else None,
                                         math.degrees(m.angle) if first else None, m.align if first else None,
                                         float(m.size) if first else None, m.what])  # fmt: skip
                        out.append(f)
                return out

            fields = [make_field("name", "str"), make_field("note_id", "str"), make_field("part", "str"),
                      make_field("text", "str"), make_field("text_x", "float"), make_field("text_y", "float"),
                      make_field("turn", "float"), make_field("side", "str"), make_field("height", "float"),
                      make_field("snapped_to", "str")]  # fmt: skip
            self._sync_vector(role, "LineString", Names.layer(role), fields, features, styles.style_notes, group)
            roles.add(role)
        return roles

    def load_spot_elevations(self, group=None) -> set:
        """Spot elevations (0.45, Fen 261210): a circle with a cross and the elevation beside it, as in RDG's plans;
        worked out from the design shown each time. A spot that can't be placed is left out of the layer (its row in
        Labels says why). Returns the roles loaded."""
        if group is None:
            group = "group:terrain"
        marks = [m for m in self.spots.spot_marks() if m.xy is not None]
        if not marks and self.layer("spot_elevations") is None:
            return set()

        def features(lyr):
            out = []
            for m in marks:
                g = self.project.geom_to_map(shapely.Point(m.xy))
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([m.name, m.guid, m.text, m.what, m.problem])
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("elevation", "str"),
                  make_field("tied_to", "str"), make_field("problem", "str")]  # fmt: skip
        lyr = self._sync_vector("spot_elevations", "Point", Names.layer("spot_elevations"), fields, features,
                                styles.style_spot_elevations, group)  # fmt: skip
        lyr.setReadOnly(False)  # (0.59.0: a spot moved here is free where it was put; a new point a new spot)
        return {"spot_elevations"}

    def load_soils(self, group=None) -> set:
        """Soils (0.27, Fen 261204), all display only: the soil units' outlines, the test pits, and,
        each with its switch on, the dotted lines where grading crosses a horizon and the cut ground
        colored by the horizon it lies in. Returns the roles loaded."""
        from .ridge_core import soils

        if group is None:
            group = "group:terrain"
        p = self.project
        units, dug = soils.units(p), soils.pits(p)
        roles = set()

        def unit_features(lyr):
            out = []
            for el in units:
                if self.item_hidden("soils", el.GlobalId):
                    continue
                area = soils._area_of(el)
                if area is None or area.is_empty:
                    continue
                col = soils.column_of(el)
                gm = p.geom_to_map(area)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(gm, "geoms", [gm]) if q.geom_type == "Polygon"]))))  # fmt: skip
                f.setAttributes([el.Name or "", el.GlobalId, col.component, col.water, col.rock,
                                 "; ".join(h.label for h in col.horizons)])  # fmt: skip
                out.append(f)
            return out

        def pit_features(lyr):
            out = []
            for el in dug:
                if self.item_hidden("soils", el.GlobalId):
                    continue
                e, n = p.to_map_xy(*soils.pit_xy(el))
                f = QgsFeature(lyr.fields())
                f.setGeometry(QgsGeometry.fromWkt(f"POINT({e} {n})"))
                f.setAttributes([el.Name or "", el.GlobalId])
                out.append(f)
            return out

        if units or self.layer("soil_units") is not None:
            fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("component", "str"),
                      make_field("water", "float"), make_field("rock", "float"),
                      make_field("horizons", "str")]  # fmt: skip
            lyr = self._sync_vector("soil_units", "MultiPolygon", Names.layer("soil_units"), fields, unit_features,
                                    styles.style_soil_units, group)  # fmt: skip
            self.loaded.pop("soil_units", None)
            lyr.setReadOnly(True)
            from .ridge_core import linework

            styles.line_weight(lyr, linework.kind(p, "soil_line").mm)  # (0.33: the linework hub's weight)
            roles.add("soil_units")
        if dug or self.layer("test_pits") is not None:
            fields = [make_field("name", "str"), make_field("ridge_guid", "str")]
            lyr = self._sync_vector("test_pits", "Point", Names.layer("test_pits"), fields, pit_features,
                                    styles.style_test_pits, group)  # fmt: skip
            self.loaded.pop("test_pits", None)
            lyr.setReadOnly(True)
            roles.add("test_pits")
        roles |= self.load_soil_results(group)
        root = QgsProject.instance().layerTreeRoot()
        # Soils' own checkbox (0.29) and Show soil lines (0.31): the layers there, not shown; Show soil labels
        shown = bool(self.soils.soils_on) and bool(self.soils.soil_lines)
        for role in ("soil_units", "test_pits"):
            lyr = self.layer(role)
            node = root.findLayer(lyr.id()) if lyr is not None else None
            if node is not None and node.itemVisibilityChecked() != shown:
                node.setItemVisibilityChecked(shown)
            if lyr is not None and lyr.labelsEnabled() != bool(self.soils.soil_labels):
                lyr.setLabelsEnabled(bool(self.soils.soil_labels))
                lyr.triggerRepaint()
        return roles

    def load_soil_results(self, group=None) -> set:
        """What the grading does to the soil, drawn (each with its switch on; emptied with it off)."""
        if group is None:
            group = "group:terrain"
        p = self.project
        roles = set()
        lines = self.soils.soil_crossing_lines() if self.soils.soil_crossings else []
        areas = self.soils.soil_exposed_areas() if self.soils.soil_colour_cuts else []

        def line_features(lyr):
            out = []
            for c in lines:
                f = QgsFeature(lyr.fields())
                parts = [q for q in shapely.get_parts(p.geom_to_map(c["lines"])) if q.geom_type == "LineString"]
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.multilinestrings(parts))))
                f.setAttributes([c["name"], c["kind"]])
                out.append(f)
            return out

        def area_features(lyr):
            out = []
            for a in areas:
                gm = p.geom_to_map(a["area"])
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(gm, "geoms", [gm]) if q.geom_type == "Polygon"]))))  # fmt: skip
                r, g, b = (round(v * 255) for v in a["rgb"])
                f.setAttributes([a["name"], f"{r},{g},{b},255"])
                out.append(f)
            return out

        if lines or self.layer("soil_crossings") is not None:
            fields = [make_field("name", "str"), make_field("kind", "str")]
            lyr = self._sync_vector("soil_crossings", "MultiLineString", Names.layer("soil_crossings"), fields,
                                    line_features, styles.style_soil_crossings, group)  # fmt: skip
            self.loaded.pop("soil_crossings", None)
            lyr.setReadOnly(True)
            styles.colour_soil_crossings(lyr, p)  # (0.31: the colours of the project's key)
            from .ridge_core import linework

            styles.line_weight(lyr, linework.kind(p, "soil_crossing").mm)  # (0.33: the linework hub's weight)
            roles.add("soil_crossings")
        if areas or self.layer("soil_exposed") is not None:
            fields = [make_field("horizon", "str"), make_field("colour", "str")]
            lyr = self._sync_vector("soil_exposed", "MultiPolygon", Names.layer("soil_exposed"), fields,
                                    area_features, styles.style_soil_exposed, group)  # fmt: skip
            self.loaded.pop("soil_exposed", None)
            lyr.setReadOnly(True)
            roles.add("soil_exposed")
        return roles

    def load_ground_rings(self, group=None) -> set:
        """The ground treated round plants (0.26, Fen 261204): a feature an assembly, its rings merged
        (overlaps once, the Planting Areas taken out), with its area and what it is built of. Display
        only: it follows the plants and their ground settings. Returns the roles loaded."""
        from .ridge_core import assemblies

        if group is None:
            group = "group:planting"
        rings = assemblies.ground_rings(self.project, self.sid)
        if not rings and self.layer("ground_rings") is None:
            return set()

        def features(lyr):
            out = []
            for name, g in sorted(rings.items()):
                gm = self.project.geom_to_map(g)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(gm, "geoms", [gm]) if q.geom_type == "Polygon"]))))  # fmt: skip
                t = assemblies.find(self.project, name, assemblies.PLANTING)
                r, gr, b = (round(v * 255) for v in assemblies.ground_colour(self.project, name))
                f.setAttributes([name, assemblies.summary(self.project, t), float(g.area), f"{r},{gr},{b},170"])
                out.append(f)
            return out

        fields = [make_field("assembly", "str"), make_field("layers", "str"), make_field("area", "float"),
                  make_field("colour", "str")]  # fmt: skip
        lyr = self._sync_vector("ground_rings", "MultiPolygon", Names.layer("ground_rings"), fields, features,
                                styles.style_ground_rings, group)  # fmt: skip
        self.loaded.pop("ground_rings", None)
        lyr.setReadOnly(True)
        return {"ground_rings"}

    picked_operation = None  # (0.61.0) the Operations list's row: its vertices labelled

    def load_vertex_labels(self, group=None):
        """The picked Area's, station-less Alignment's or retaining wall's vertices labelled, as Blender does since
        0.58.0 (0.61.0, Fen 261214: "I dont see vertex labels on areas in QGIS, I do in blender"): each its number and
        height (a wall's Top of Wall and Bottom of Wall), in the Station labels' look, shown with Station Labels on.
        Display only."""
        from qgis.core import QgsProject

        if group is None:
            lyr = self.layer("station_labels") or self.layer("linears")
            node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
            group = node.parent() if node is not None else None
        guid = self.picked_operation
        rows = []
        if guid:
            try:
                rows = [q for q in (self.alignments.vertex_labels(guid) or []) if q.get("xy") is not None]
            except Exception as e:  # never silently, never in the way
                from .ridge_core import log as ridge_log

                ridge_log.caught(e, "vertex labels")

        def feats(lyr):
            out = []
            for i, q in enumerate(rows):
                f = QgsFeature(lyr.fields())
                xyz = (q["xy"][0], q["xy"][1], q["z"] if q["z"] is not None else 0.0)
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.Point(self.project.map_points(np.array(xyz))))))
                item = {"kind": "vertex", "text": q["text"]}
                f.setAttributes([f"V{i + 1}", guid, "vertex", q["text"], 0.0, 5, label_html(item)])
                out.append(f)
            return out

        fields = [make_field("id", "str"), make_field("ridge_guid", "str"), make_field("kind", "str"),
                  make_field("label", "str"), make_field("angle", "float"), make_field("quad", "int"),
                  make_field("html", "str")]  # fmt: skip
        lyr = self._sync_vector("vertex_labels", "Point", Names.layer("vertex_labels"), fields, feats,
                                styles.style_station_labels, group)  # fmt: skip
        self.loaded.pop("vertex_labels", None)  # display only: never an edit
        lyr.setReadOnly(True)
        node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id())
        if node is not None:
            node.setItemVisibilityChecked(bool(self.station_labels_on))
        return lyr

    def show_station_labels(self):
        """The Station Labels toggle (Fen 261122): the labels layer on or off in the Layers panel."""
        from qgis.core import QgsProject

        for role in ("station_labels", "vertex_labels"):  # (0.61.0: the vertices' too)
            lyr = self.layer(role)
            node = QgsProject.instance().layerTreeRoot().findLayer(lyr.id()) if lyr is not None else None
            if node is not None:
                node.setItemVisibilityChecked(bool(self.station_labels_on))

    def _load_tin_inputs(self) -> set:
        """Each TIN's layers in its own group (see tin_layers.TinLayers)."""
        from .tin_layers import tins_in_state

        roles, self._tin_guids = set(), set()
        for t in tins_in_state(self):
            roles |= t.load()
            self._tin_guids.add(t.op.GlobalId)
        return roles

    def _load_context(self, group, name) -> bool:
        p, sid = self.project, self.sid
        all_els = context.features(p, name)
        if not all_els:
            return False
        els = [e for e in all_els if states.visible(p, e, sid)]
        schema = json.loads(context.cached_pset(all_els[0], "Ridge_Source")["FieldSchema"])
        # one QGIS layer holds one geometry type: take the family of all features (files from
        # before 0.6.6 may read some closed lines back as polygons: shown as their outlines)
        # (with the heights its lines and points came with, 0.36: a TIN takes them, Fen 261208)
        geoms = {el.GlobalId: context.feature_geometry_map(p, el, heights=True) for el in all_els}
        geoms = {k: g for k, g in geoms.items() if not g.is_empty}
        with_z = any(g.has_z for g in geoms.values())
        fams = {context.geometry_kind(g) for g in geoms.values()}
        if len(fams) > 1 and "Point" in fams:  # (a line of one click, kept as its point: not drawn in a line layer)
            fams.discard("Point")
            geoms = {k: g for k, g in geoms.items() if context.geometry_kind(g) != "Point"}
        multi = any(g.geom_type.startswith("Multi") for g in geoms.values())
        if fams == {"Point"}:
            gtype = "MultiPoint" if multi else "Point"
        elif fams == {"Polygon"}:
            gtype = "MultiPolygon"
        else:
            gtype = "MultiLineString" if multi or "Polygon" in fams else "LineString"
        flat = gtype
        if with_z and fams != {"Polygon"}:
            gtype += "Z"  # (one layer, one kind: lines without heights in it get none, shown as nan)
        kinds = {"int64": "int", "int32": "int", "float64": "float", "bool": "bool"}
        # (0.50, review 261211: a context layer that came with a column named as Ridge's own id column got that
        # column twice, never matched the layer QGIS held, and was made again, in a new color, at every Refresh)
        cols = [k for k in schema if k != GUID]
        fields = [make_field(GUID, "str")] + [make_field(k, kinds.get(schema[k], "str")) for k in cols]

        def feats(lyr):
            out = []
            for el in els:
                g = geoms.get(el.GlobalId)
                if g is None:
                    continue
                if "Line" in gtype and context.geometry_kind(g) == "Polygon":
                    g = g.boundary
                if gtype.startswith("Multi") and not g.geom_type.startswith("Multi"):
                    g = getattr(shapely, flat)([g])
                if gtype.endswith("Z") and not g.has_z:
                    g = _without_heights(g)
                rec = context.feature_record(el)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([el.GlobalId] + [rec.get(k) for k in cols])
                out.append(f)
            return out

        lyr = self._sync_vector(f"context:{name}", gtype, name, fields, feats, styles.style_context, group)
        lyr.setCustomProperty("ridge/schema", json.dumps(schema))
        return True

    def _load_objects(self, group, chunk, oe, on) -> set:
        """Footprints of mesh elements (e.g. added in Blender), one layer per object type,
        so they show here and can be moved or deleted. Returns the roles used."""
        import shapely as _sh

        p, sid = self.project, self.sid
        fields = [make_field(GUID, "str"), make_field("name", "str"), make_field("ifc_class", "str")]
        by_type = {}
        for el in ridge_objects.mesh_elements(p):
            if ridge_objects.chunk_of(p, el) == chunk and states.visible(p, el, sid):
                by_type.setdefault(ridge_objects.label_of(el), []).append(el)
        roles = set()
        for label, els in sorted(by_type.items()):

            def feats(lyr, els=els):
                out = []
                for el in els:
                    g = self._footprint(el)
                    if g is None:
                        continue
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(_sh.to_wkb(p.geom_to_map(g))))
                    f.setAttributes([el.GlobalId, el.Name or "", el.is_a()])
                    out.append(f)
                return out

            role = f"objects:{chunk.name}:{label}"
            self._sync_vector(role, "MultiPolygon", label, fields, feats, styles.style_objects, group)
            roles.add(role)
        self.objects_labels_shown()
        return roles

    objects_labels = False  # 0.58.0 (Fen 261213): Entourage's Show labels, off until asked for

    def objects_labels_shown(self) -> None:
        """The entourage and objects layers labeled with their names, or not (0.58.0: Show labels)."""
        on = bool(self.objects_labels)
        for role in [r for r in getattr(self, "layers", {}) if str(r).startswith("objects:")]:
            lyr = self.layer(role)
            if lyr is not None and lyr.labelsEnabled() != on:
                lyr.setLabelsEnabled(on)
                lyr.triggerRepaint()

    def _footprint(self, el):
        """Plan footprint of a mesh element in local coordinates, in the active state."""
        import shapely as _sh

        verts, tris = ridge_objects.mesh_of(el)
        if len(tris) == 0:
            return None
        m = ridge_objects.placement_matrix(el).copy()
        m[:3, 3] = states.position(self.project, el, self.sid)
        w = (np.column_stack([verts, np.ones(len(verts))]) @ m.T)[:, :2]
        polys = [_sh.Polygon(w[t]) for t in tris]
        polys = [g for g in polys if g.is_valid and g.area > 1e-9]
        if not polys:
            return None
        g = _sh.union_all(polys).buffer(0)
        return g if g.geom_type == "MultiPolygon" else _sh.MultiPolygon([g])

    def _load_result_rasters(self, group) -> set:
        """Rasters tools made for the project (e.g. Sun Shade's sun hours from Blender), recorded in
        the IFC: each a layer in Terrain + Grading (RDG request 0.7.0)."""
        from qgis.core import QgsRasterLayer

        from .ridge_core.resultrasters import ResultRasters

        rr = ResultRasters(self.project)
        roles = set()
        for name in rr.all():
            role = f"result:{name}"
            path = rr.path(name)
            if path is None or not path.exists():
                self.log(f"{name}: its file wasn't found ({path}); run it again in Blender, then Save")
                continue
            roles.add(role)
            lyr = self.layer(role)
            if lyr is not None and lyr.source() == str(path):
                continue
            if lyr is not None:
                QgsProject.instance().removeMapLayer(lyr.id())
            lyr = QgsRasterLayer(str(path), name)
            if not lyr.isValid():
                self.log(f"{name}: QGIS couldn't open {path.name}")
                continue
            styles.style_result_raster(lyr)
            self._add(lyr, role, group)
        return roles

    def _load_point_clouds(self, group) -> set:
        """One QGIS point cloud layer per survey (QGIS streams COPC at any size)."""
        roles = set()
        for el in pcs.point_clouds(self.project, self.sid):
            info = pcs.info(el)
            role = f"survey:{el.GlobalId}"
            path = pcs.locate(self.project, el)
            if path is None:
                self.log(f"Point cloud {info['FileName']} not found (or changed); skipped")
                continue
            roles.add(role)
            path = self._cleared(path, el)  # 0.31: without what the clearings take out
            existing = self.layer(role)
            if existing is not None and existing.source() != str(path):
                from qgis.core import QgsDataProvider

                cleared_now = "cleared_" in Path(str(path)).name
                existing.setDataSource(str(path), existing.name(), "copc" if cleared_now or info.get("COPC")
                                       else "pdal", QgsDataProvider.ProviderOptions())  # fmt: skip
            if self.layer(role) is not None:
                self._tree_points(self.layer(role), el.GlobalId)
                continue
            provider = "copc" if info.get("COPC") or "cleared_" in Path(str(path)).name else "pdal"
            lyr = QgsPointCloudLayer(str(path), f"{info['Name']} ({info.get('Date') or 'undated'})", provider)
            if not lyr.isValid():
                self.log(f"QGIS could not open {path.name} with its '{provider}' point cloud provider")
                continue
            self._add(lyr, role, group)
            self._tree_points(lyr, el.GlobalId)
        return roles

    def _tree_points(self, lyr, guid="") -> None:
        """0.33 (Fen 261206): Show scanned trees as Plants: the points of the trees brought in left out (a
        filter on the layer; only on Ridge Points' labeled clouds, whose points carry their TreeID). 0.93.0: and
        the trees a solar clearing cuts, from its phase on."""
        from .ridge_core import clearing, fromscan, phases

        try:
            names = {a.name() for a in lyr.attributes().attributes()}
        except Exception:  # (an older QGIS: no attributes to read)
            names = set()
        if "TreeID" not in names:
            return
        hide = set().union(*self.scan.scan_hidden_trees().values())
        if guid and clearing.all_clearings(self.project):
            hide |= clearing.tree_ids(self.project, phases.phase_of_state(self.project, self.sid), guid)
        want = fromscan.tree_filter(hide)
        if lyr.subsetString() != want and not lyr.setSubsetString(want):
            self.log(f"{lyr.name()}: its trees' points couldn't be left out (QGIS refused the filter)")

    def refresh_point_clouds(self) -> set:
        """The point clouds again (0.31: a clearing changed what they leave out)."""
        roles = self._load_point_clouds(self._subgroup("group:surveys"))
        return roles | self.load_cloud_hidden(self._subgroup("group:surveys"))

    def load_cloud_hidden(self, group=None) -> set:
        """The point clouds' hidden areas (0.105.56, Fen 261224: "a list ... you can add and subtract items from
        either by drawing, or by selecting a polygon. And they should be editable"): each an outline in one layer,
        which is edited: reshaped, it is that area's outline; deleted, the area is shown again; a polygon drawn
        in it hides one more (`reconcile._apply_cloud_hidden_edits`). Made only once an area is hidden."""
        if group is None:
            group = "group:surveys"
        clouds = pcs.point_clouds(self.project, self.sid)
        rows = [(el, k, g) for el in clouds for k, g in enumerate(pcs.hidden_areas(el))]
        if not rows and self.layer("cloud_hidden") is None:
            return set()

        def feats(lyr):
            out = []
            for el, k, g in rows:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon([self.project.geom_to_map(g)]))))
                f.setAttributes([f"Area {k + 1}", f"{el.GlobalId}:{k}", el.Name or ""])
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("cloud", "str")]
        lyr = self._sync_vector("cloud_hidden", "MultiPolygon", Names.layer("cloud_hidden"), fields, feats,
                                styles.style_cloud_hidden, group)  # fmt: skip
        lyr.setReadOnly(False)
        # 0.105.57 (Fen 261224: "The point cloud hidden areas polygons should default to not visibile in QGIS
        # layers, and should only be made visible if editing"): out of sight whenever it is drawn, unless it is
        # in editing; the list's Edit shows it (`show_for_editing`), and Refresh, taking its edits, hides it again
        show_layer(lyr, lyr.isEditable())
        return {"cloud_hidden"}

    def _cleared(self, path, el):
        """The scan as this state's phase has it (0.31): a copy without the vegetation the clearings take
        out, made with PDAL once for what it depends on (the scan and the clearings); the scan itself when
        nothing is cleared. Never silently: when PDAL can't run, said, and the whole scan shown."""
        from . import pdal
        from .ridge_core import clearing, merge, phases

        pid = phases.phase_of_state(self.project, self.sid)
        k = clearing.key(self.project, pid)
        # 0.105.49 (Fen 261224: "an option under point clouds to add polygon(s) that hide areas of the point
        # cloud"): the cloud's own hidden areas, left out of the same copy
        hidden = pcs.hidden_areas(el)
        if hidden:
            k = f"{k or 'whole'}_h{pcs.hidden_key(el)}"
        if not k:
            return path
        info = pcs.info(el)
        folder = merge.cache_dir(self.project.path)
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"cleared_{str(info.get('Fingerprint') or el.GlobalId)[:12]}_{k}.copc.laz"
        if out.exists():
            return out
        try:
            with ridge_log.timed("a cleared copy of a point cloud"):
                pipe = clearing.pdal_pipeline(self.project, pid, path, out, folder, hidden=hidden)
                if pipe is None:
                    return path
                pdal.tools(log=self.log).run(pipe, f"Clearing {info.get('Name')}")
            return out
        except Exception as e:  # never silently: the whole scan shown, and why
            self.log(
                f"{info.get('Name')}: the points cleared or hidden couldn't be taken out ({e}); the whole scan is "
                "shown"
            )
            return path

    def load_snow(self, group=None) -> set:
        """Bio › Seasons › Snow (0.95.0): the snow's depth on the season's day (feet), a raster in the cache folder;
        none while Show snow is off or there's no snow that day."""
        from qgis.core import QgsDataProvider

        from . import raster
        from .ridge_core import merge
        from .ridge_core import snow as snow_core

        sn = self.water.snow_result()
        lyr = self.layer("snow")
        if sn is None or not sn.depth.any() or self.project.path is None:
            if lyr is not None:
                QgsProject.instance().removeMapLayer(lyr.id())
                self.layers.pop("snow", None)
            return set()
        g = sn.grid
        ft = snow_core._ft(self.project)
        a = np.where(sn.depth > 0.02 * ft, sn.depth / ft, raster.NODATA)[::-1].astype(np.float32)
        folder = merge.cache_dir(self.project.path) / "snow"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"snow_{self.sid}_{sn.day}.tif"
        s = self.project.map_scale
        ex, ny = self.project.to_map_xy(g.x0, g.y0 + a.shape[0] * g.cell)
        raster._write_tif(path, a, (ex, g.cell * s, 0.0, ny, 0.0, -g.cell * s), self.project.epsg)
        label = Names.layer("snow")
        if lyr is None:
            lyr = QgsRasterLayer(str(path), label)
            self._add(lyr, "snow", group or self._subgroup("group:terrain"), visible=True)
        elif lyr.source() != str(path):
            lyr.setDataSource(str(path), label, "gdal", QgsDataProvider.ProviderOptions())
        styles.style_snow(lyr)
        lyr.triggerRepaint()
        return {"snow"}

    def load_water(self, group=None) -> set:
        """Geo › Water (0.95.0): each pond's water and the low spots its overflow fills, and (0.97.0) the water in
        each channel it flows down (polygons, with their level), and where the water goes (lines). Display only,
        from what was worked out last; nothing when nothing was."""
        d = self.water.water_drawing()
        if not (d["surfaces"] or d["channels"]) and self.layer("water") is None:
            return set()
        group = group or self._subgroup("group:terrain")
        oz = self.project.origin[2]

        def polys(lyr):
            out = []
            shapes = [(outline, level, name) for name, _v, _t, outline, level in d["surfaces"]]
            shapes += [(outline, float(np.nanmax(v[:, 2])), f"Channel, {q:,.1f} cu ft/s at its peak")
                       for v, _t, outline, q in d["channels"]]  # fmt: skip
            for poly, z, name in shapes:
                g = self.project.geom_to_map(poly)
                parts = [q for q in shapely.get_parts(g) if q.geom_type == "Polygon"]
                if not parts:
                    continue
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(parts))))
                f.setAttributes([name, round(float(z + oz), 3)])
                out.append(f)
            return out

        def lines(lyr):
            out = []
            for line in d["flows"]:
                xy = np.column_stack(self.project.to_map_xy(line[:, 0], line[:, 1]))
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(xy))))
                f.setAttributes([round(float(line[0, 2] + oz), 3)])
                out.append(f)
            return out

        a = self._sync_vector("water", "MultiPolygon", Names.layer("water"),
                              [make_field("name", "str"), make_field("level", "float")], polys, styles.style_water,
                              group)  # fmt: skip
        b = self._sync_vector("water_flow", "LineString", Names.layer("water_flow"), [make_field("from", "float")],
                              lines, styles.style_water_flow, group)  # fmt: skip
        for lyr in (a, b):
            lyr.setReadOnly(True)
        return {"water", "water_flow"}

    def load_wind(self, group=None) -> set:
        """Geo › Wind (0.103.0): each study run and shown (its eye), its points as squares in the color of what its
        Show says (windstudy.colours: the same as Blender's). Display only."""
        from .ridge_core import windstudy

        shown = []
        for row in windstudy.studies(self.project):
            if self.item_hidden("wind_studies", row["id"]):
                continue
            res = self.wind.result(row["id"])
            if res is not None and len(res.points):
                shown.append((row, res))
        if not shown and self.layer("wind") is None:
            return set()
        group = group or self._subgroup("group:terrain")

        def squares(lyr):
            out = []
            for row, res in shown:
                rgba, _legend = windstudy.colours(res, row.get("Show") or "speed")
                half = windstudy.spacing(self.project, row["id"]) / 2.0
                p = np.asarray(res.points, float)
                ex, ny = self.project.to_map_xy(p[:, 0], p[:, 1])
                ex, ny = np.asarray(ex, float), np.asarray(ny, float)
                for k in range(len(p)):
                    sq = shapely.box(ex[k] - half, ny[k] - half, ex[k] + half, ny[k] + half)
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(sq)))
                    c = rgba[k]
                    f.setAttributes([row.get("Name") or "Wind", round(float(res.mph[k]), 2),
                                     ",".join(str(int(round(255 * float(x)))) for x in c)])  # fmt: skip
                    out.append(f)
            return out

        lyr = self._sync_vector("wind", "Polygon", Names.layer("wind"),
                                [make_field("study", "str"), make_field("mph", "float"), make_field("colour", "str")],
                                squares, styles.style_wind, group)  # fmt: skip
        lyr.setReadOnly(True)
        return {"wind"}

    def load_clearings(self, group=None) -> set:
        """The clearings' outlines (0.31, Fen 261205). 0.105.15 (Fen 261222: "these should always be editable,
        adding, removing points"): the layer is edited as any other, Refresh applies it (reconcile's
        `_apply_clearing_edits`): an outline reshaped, a new polygon a new clearing, a name typed, one deleted."""
        from .ridge_core import clearing

        if group is None:
            group = "group:planting"
        # (0.105.37: one of a later phase than the one shown is not drawn; it is in the list still)
        pid = self.phase_id()
        found = [el for el in clearing.all_clearings(self.project) if self.clearings.in_phase(el, pid=pid)]
        if not found and self.layer("clearings") is None:
            return set()

        def features(lyr):
            out = []
            for el in found:
                g = self.project.geom_to_map(clearing.outline(el))
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]))))  # fmt: skip
                f.setAttributes([el.Name or "", el.GlobalId, ", ".join(clearing.types_of(el))])
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("clears", "str")]
        lyr = self._sync_vector("clearings", "MultiPolygon", Names.layer("clearings"), fields, features,
                                styles.style_clearings, group)  # fmt: skip
        lyr.setReadOnly(bool(getattr(self, "_read_only_view", False)))
        from .ridge_core import linework

        styles.in_default_style(lyr, lambda: styles.line_weight(lyr, linework.kind(self.project, "clearing").mm))
        # 0.105.15 (Fen 261222: "an outline where the solar banana 'daylights' the last bit of canopy"): each solar
        # clearing's limit of clearing; display only
        # (0.105.17: each row's eye hides what is drawn for it; its outline stays in the layer, which is edited)
        seen = [el for el in found if self.clearings.shown(el, pid=pid)]
        roles = {"clearings"} | self._load_solar_banana(seen, group) | self._load_sun_maps(group)
        roles |= self._load_crowns(seen, group)
        # (0.105.25: a limit can be several rings, where trees it cuts stand apart: a feature each)
        limits = [(el, label, part) for el in seen for _kind, label, lim in clearing.limits(self.project, el)
                  for part in shapely.get_parts(lim)]  # fmt: skip
        if not limits and self.layer("clearing_limits") is None:
            return roles

        def limit_features(lyr):
            out = []
            for el, label, lim in limits:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(self.project.geom_to_map(lim))))
                f.setAttributes([el.Name or "", el.GlobalId, label])
                out.append(f)
            return out

        self._sync_vector("clearing_limits", "Polygon", Names.layer("clearing_limits"),
                          [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("label", "str")],
                          limit_features,
                          styles.style_clearing_limits, group)  # fmt: skip
        lim_lyr = self.layer("clearing_limits")
        styles.in_default_style(lim_lyr, lambda: styles.weigh_clearing_limits(lim_lyr, self.project))
        return roles | {"clearing_limits"}

    def _load_protected(self, group) -> set:
        """A gold disc under each protected tree of the state shown (0.105.44, Fen 261222: protected trees "easy to
        spot in both apps"), as wide as its crown at maturity. Display only."""
        from .ridge_core import clearing

        rows = clearing.protected_plants(self.project, self.sid)
        if not rows and self.layer("protected_trees") is None:
            return set()

        def discs(lyr):
            out = []
            for el, x, y, r in rows:
                f = QgsFeature(lyr.fields())
                g = self.project.geom_to_map(shapely.Point(x, y).buffer(r, 16))
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([el.Name or "", "Protected (never cut)", "242,184,13,150"])
                out.append(f)
            return out

        lyr = self._sync_vector("protected_trees", "Polygon", Names.layer("protected_trees"),
                                [make_field("name", "str"), make_field("is", "str"), make_field("colour", "str")],
                                discs, styles.style_wind, group)  # fmt: skip
        lyr.setReadOnly(True)
        return {"protected_trees"}

    def _load_crowns(self, found, group) -> set:
        """The trees as the sun sees them (0.105.17): each crown a circle as wide as the work-out takes it, red the
        ones cut, green the ones kept. Display only."""
        from .ridge_core import clearing

        rows = [(el, r) for el in found if clearing.kind_of(el) == clearing.KIND_SOLAR and clearing.crowns_shown(el)
                for r in clearing.crowns(el)]  # fmt: skip
        if not rows and self.layer("solar_crowns") is None:
            return set()

        def circles(lyr):
            out = []
            for el, (_key, cut, x, y, _zc, hz, r) in rows:
                f = QgsFeature(lyr.fields())
                g = self.project.geom_to_map(shapely.Point(x, y).buffer(r, 12))
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([el.Name or "", "cut" if cut else "kept", round(2.0 * hz, 1),
                                 "217,31,26,110" if cut else "38,140,51,110"])  # fmt: skip
                out.append(f)
            return out

        lyr = self._sync_vector("solar_crowns", "Polygon", Names.layer("solar_crowns"),
                                [make_field("clearing", "str"), make_field("is", "str"),
                                 make_field("crown_height", "float"), make_field("colour", "str")], circles,
                                styles.style_wind, group)  # fmt: skip
        lyr.setReadOnly(True)
        return {"solar_crowns"}

    def _load_sun_maps(self, group) -> set:
        """Each solar clearing's hours-of-sun map that is asked for (0.105.17): a square a point in the color of its
        hours (solarclearing.sun_colours: the same as Blender's). Display only."""
        from .ridge_core import solarclearing

        maps = self.clearings.sun_maps(sid=self.sid, pid=self.phase_id())
        if not maps and self.layer("solar_sun") is None:
            return set()

        def squares(lyr):
            out = []
            for el, m in maps:
                p, half = np.asarray(m["points"], float), float(m["step"]) / 2.0
                rgba = solarclearing.sun_colours(m["hours"])
                for k in range(len(p)):
                    sq = self.project.geom_to_map(shapely.box(p[k, 0] - half, p[k, 1] - half, p[k, 0] + half,
                                                              p[k, 1] + half))  # fmt: skip
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(sq)))
                    f.setAttributes([el.Name or "", round(float(m["hours"][k]), 2),
                                     ",".join(str(int(round(255 * float(x)))) for x in rgba[k])])  # fmt: skip
                    out.append(f)
            return out

        lyr = self._sync_vector("solar_sun", "Polygon", Names.layer("solar_sun"),
                                [make_field("clearing", "str"), make_field("hours", "float"),
                                 make_field("colour", "str")], squares, styles.style_wind, group)  # fmt: skip
        lyr.setReadOnly(True)
        return {"solar_sun"}

    def _load_solar_banana(self, found, group) -> set:
        """Each solar clearing's banana flat on the map, when asked for (0.105.15, Fen 261222: "in QGIS some kind of
        flat approximation ... like my 'rail preview' style"); display only."""
        from .ridge_core import clearing, solarclearing

        rows = []
        for el in found:
            if clearing.kind_of(el) != clearing.KIND_SOLAR:
                continue
            try:
                if clearing.banana_shown(el):
                    rows += [(el, r) for r in solarclearing.banana_plan(self.project, el)]
                if clearing.secondary_banana_shown(el):  # (0.105.40: the Secondary sun's lines; 0.105.45: their
                    # own switch)
                    rows += [(el, r) for r in solarclearing.banana_plan(self.project, el, secondary=True)]
            except Exception as e:  # never silently: none for this one, said
                ridge_log.caught(e, f"working out the solar banana of “{el.Name}”")
        if not rows and self.layer("solar_banana") is None:
            return set()

        def features(lyr):
            out = []
            for el, r in rows:
                f = QgsFeature(lyr.fields())
                g = self.project.geom_to_map(shapely.LineString(r["line"]))
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g)))
                f.setAttributes([el.Name or "", el.GlobalId, r["kind"], r["label"], r["colour"], float(r["size"])])
                out.append(f)
            return out

        # (0.105.20: each month's line its color, its label the clearing's Label size)
        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("kind", "str"),
                  make_field("label", "str"), make_field("colour", "str"), make_field("size", "float")]  # fmt: skip
        self._sync_vector("solar_banana", "LineString", Names.layer("solar_banana"), fields, features,
                          styles.style_solar_banana, group)  # fmt: skip
        from .ridge_core import linework

        ban_lyr = self.layer("solar_banana")
        styles.in_default_style(
            ban_lyr, lambda: styles.line_weight(ban_lyr, linework.kind(self.project, "solar_banana").mm)
        )
        self.clearing_labels_now()
        return {"solar_banana"}

    def clearing_labels_now(self) -> None:
        """The banana's months and hours labelled or not, as Clearing's Labels says (0.105.48)."""
        lyr = self.layer("solar_banana")
        if lyr is None:
            return
        on = self.clearings.labels_shown()
        if bool(lyr.labelsEnabled()) != on:
            lyr.setLabelsEnabled(on)
            lyr.triggerRepaint()

    def load_buildings(self, group=None) -> set:
        """The buildings (0.32, Fen 261206; 0.33 every building, Structures), standing in this state's phase and
        shown: their outlines (the walls' outside faces), with what they are. Display only: changed from their
        options."""
        from .ridge_core import fromscan

        if group is None:
            group = "group:hardscape"
        found = self.structures.buildings_to_draw(sid=self.sid)
        if not found and self.layer("buildings") is None:
            return set()

        def features(lyr):
            out = []
            for b, parts in found:
                # (0.105.50, Site E, Fen 261224: "when I ... change the iterations, in QGIS only the clearing
                # moves": the outline was always Base's)
                fp = fromscan.footprint(self.project, b, self.sid)
                if fp is None or fp.is_empty:
                    continue
                g = self.project.geom_to_map(fp)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.MultiPolygon(
                    [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]))))  # fmt: skip
                n = {k: len({p["guid"] for p in parts if p["kind"] == k}) for k in ("window", "door")}
                f.setAttributes([b.Name or "", b.GlobalId, n["window"], n["door"]])
                out.append(f)
            return out

        fields = [make_field("name", "str"), make_field("ridge_guid", "str"), make_field("windows", "int"),
                  make_field("doors", "int")]  # fmt: skip
        lyr = self._sync_vector("buildings", "MultiPolygon", Names.layer("buildings"), fields, features,
                                styles.style_buildings, group)  # fmt: skip

        # 0.91.0 (Fen 261217: "I also cant move a building in QGIS, the layer is locked"): moved or turned here, the
        # whole building moves at Refresh (reconcile._apply_building_moves); its outline's shape is the building's
        def _bld_look():
            lyr.setLabelsEnabled(bool(self.structures.structure_labels_on))  # (0.71.0: Label structures)
            lyr.setOpacity(1.0 if self.structures.structure_outline_on else 0.0)  # (0.91.0: Show IFC outline)

        styles.in_default_style(lyr, _bld_look)
        if getattr(self, "_read_only_view", False):
            lyr.setReadOnly(True)
        lyr.triggerRepaint()
        return {"buildings"}

    # Ridge's own read-only layers (worked out, never edited): not watched for edits
    # (Fen 261201: Contours Overlay's lines read as 4321 edits waiting for a Refresh; New Contours alike)
    # (0.103.0: "wind", the wind studies' heat maps, display only)
    DERIVED_ROLES = (
        "analysis:",
        "tinproblems:",
        "result:",
        "contours:overlay",
        "terrain:new_contours",
        "cad:",
        "wind",
        "solar_banana",  # (0.105.15: many lines of one clearing, never an edit)
        "solar_sun",  # (0.105.17: its hours-of-sun map)
        "solar_crowns",
        "protected_trees",  # (0.105.44: a disc under each protected tree, never an edit)
        "clearing_limits",
        "plant_canopy",  # (0.105.26: the trees' crowns as one shape, never an edit)
        "dimensions",  # (0.105.36: several lines of one dimension, never an edit)
        "leaders",
    )

    def _remember(self, role, lyr):
        if getattr(self, "_read_only_view", False) or role.startswith(self.DERIVED_ROLES):
            self.loaded.pop(role, None)
            return
        self.loaded[role] = {f.id(): self._sig(f) for f in lyr.getFeatures()}

    @staticmethod
    def _sig(f):
        g = f.geometry()
        wkb = bytes(g.asWkb()) if g is not None and not g.isEmpty() else b""
        attrs = {f.fields().at(i).name(): to_python(v) for i, v in enumerate(f.attributes())}
        return attrs.get(GUID) or "", wkb, attrs


def _same_features(lyr, feats) -> bool:
    """Whether the layer holds just these features (each its geometry and attributes, in any order): 0.60.0."""
    from .compat import to_python

    if lyr.featureCount() != len(feats):
        return False

    def sig(f):
        g = f.geometry()
        wkb = bytes(g.asWkb()) if g is not None and not g.isEmpty() else b""
        return wkb, tuple(repr(to_python(v)) for v in f.attributes())

    try:
        return sorted(sig(f) for f in lyr.getFeatures()) == sorted(sig(f) for f in feats)
    except Exception:  # noqa: BLE001 (a value that can't be compared: filled again, as before)
        return False
