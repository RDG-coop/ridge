"""A TIN's layers in QGIS: its own group "TIN: <name>" inside Terrain + Grading (RDG request
0.6.7), holding Breaks, Spot elevations and Boundary (editable), and Problems and Problem
lines when the last build fixed anything (read-only). Names come from ridge_core.naming; the
group is found by a hidden marker (the TIN's GlobalId), so renaming the TIN renames it.
"""

from __future__ import annotations

import shapely
from qgis.core import QgsFeature, QgsLayerTreeGroup, QgsProject

from . import styles
from .compat import geom_from_wkb, make_field
from .ridge_core import operations, tin
from .ridge_core.naming import Names

GROUP_MARK = "ridge/tin"
GUID = "ridge_guid"


class TinLayers:
    """The layers of one TIN in the active state."""

    def __init__(self, session, op):
        self.s = session
        self.op = op
        self.p = session.project
        self.sid = session.sid
        self.to_map = self.p.map_points  # local to map, with the map scale (0.11.1)

    # ------------------------------------------------------------------ the group

    @property
    def name(self) -> str:
        from .ridge_core.grading import tag_of

        return Names.tin(self.op.Name, tag_of(self.op))

    def find_group(self) -> QgsLayerTreeGroup | None:
        root = QgsProject.instance().layerTreeRoot()
        return next((g for g in root.findGroups(True) if g.customProperty(GROUP_MARK) == self.op.GlobalId), None)

    def group(self) -> QgsLayerTreeGroup:
        """The TIN's group (made at the top of Terrain + Grading the first time)."""
        g = self.find_group()
        if g is None:
            g = self.s.insert_group(self.s._subgroup("group:terrain"), self.name, self.s.RANK["tin"])
            g.setCustomProperty(GROUP_MARK, self.op.GlobalId)
        elif g.name() != self.name:
            g.setName(self.name)
        return g

    def shown(self) -> bool:
        g = self.find_group()
        return g is None or g.itemVisibilityChecked()

    def set_shown(self, on: bool):
        g = self.find_group()
        if g is not None:
            g.setItemVisibilityChecked(on)

    @staticmethod
    def remove_groups_except(guids: set):
        """Groups of TINs no longer in this state (their layers are already gone)."""
        root = QgsProject.instance().layerTreeRoot()
        for g in root.findGroups(True):
            mark = g.customProperty(GROUP_MARK)
            if mark and mark not in guids and not g.findLayers():
                g.parent().removeChildNode(g)

    # ------------------------------------------------------------------ the layers

    def load(self) -> set:
        """Create or update the TIN's layers. Returns their roles."""
        ins = tin.input_elements(self.p, self.op, self.sid)
        group = self.group()
        roles = set()
        base = [make_field(GUID, "str"), make_field("name", "str")]
        parts = (
            (
                "break",
                "LineStringZ",
                # the line's height, or "varies" (Fen 261203: "the elevation column showing the actual
                # elevations"); typing a number sets the whole line
                base + [make_field("elevation", "str"), make_field("curve", "str")],
                styles.style_breaks,
            ),
            ("spot", "PointZ", base + [make_field("elevation", "float")], styles.style_spots),
            ("boundary", "Polygon", base + [make_field("source", "str")], styles.style_tin_boundary),
        )
        for part, geom, fields, style in parts:
            role = f"tin:{self.op.GlobalId}:{part}"
            lyr = self.s._sync_vector(
                role, geom, Names.tin_part(part), fields, self._features(ins, part), style, group
            )
            if lyr.name() != Names.tin_part(part):
                lyr.setName(Names.tin_part(part))
            self._adopt(lyr, group)
            roles.add(role)
        roles |= self._load_problems(group)
        return roles

    def _adopt(self, lyr, group):
        """Layers from before 0.6.7 sat loose in Terrain + Grading: move them into the group
        (layers someone moved elsewhere stay where they are)."""
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(lyr.id())
        terrain = self.s._subgroup("group:terrain")
        if node is not None and node.parent() is terrain:
            group.addChildNode(node.clone())
            terrain.removeChildNode(node)

    def _features(self, ins, part):

        def feats(lyr):
            out = []
            for el in ins:
                if tin.role(el) != part:
                    continue
                f = QgsFeature(lyr.fields())
                if part == "break":
                    pts = tin.distinct_points(self.to_map(tin.break_points(el)))
                    if len(pts) < 2:  # (a one-point "line" from before 0.22: the TIN uses it as a spot)
                        continue
                    g = shapely.LineString(pts)
                    elev = tin.line_elevation(pts)
                    attrs = [
                        el.GlobalId,
                        el.Name,
                        None if elev is None else (elev if isinstance(elev, str) else f"{elev:g}"),
                        "Bezier" if tin.bezier_of(el) is not None else "Polyline",
                    ]
                elif part == "spot":
                    xyz = self.to_map(tin.spot_point(el))
                    g = shapely.Point(xyz)
                    attrs = [el.GlobalId, el.Name, round(float(xyz[2]), 3)]
                else:
                    b = tin.boundary_polygon(el)
                    if b is None:
                        continue
                    g = shapely.transform(b, self.to_map)
                    attrs = [el.GlobalId, el.Name, "automatic" if tin.is_automatic(el) else "drawn"]
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g, include_srid=False)))
                f.setAttributes(attrs)
                out.append(f)
            return out

        return feats

    def _load_problems(self, group) -> set:
        """Where the last build (or the import) fixed or skipped something: red circles, and
        the input lines involved copied out (the TIN keeps its own copies)."""
        probs = tin.problems(self.p, self.op)
        if not probs:
            return set()

        def pfeats(lyr):
            out = []
            for pr in probs:
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.Point(self.to_map((pr["x"], pr["y"]))))))
                f.setAttributes([pr["kind"], None if pr.get("dz") is None else round(float(pr["dz"]), 3)])
                out.append(f)
            return out

        roles = set()
        role = f"tinproblems:{self.op.GlobalId}"
        name = Names.tin_part("problems", len(probs))
        lyr = self.s._sync_vector(
            role,
            "Point",
            name,
            [make_field("problem", "str"), make_field("height_difference", "float")],
            pfeats,
            styles.style_problems,
            group,
        )
        lyr.setName(name)
        lyr.setReadOnly(True)
        self._adopt(lyr, group)
        roles.add(role)
        plines = tin.problem_lines(self.p, self.op, self.sid)
        if plines:

            def lfeats(lyr):
                out = []
                for lname, xy, kinds in plines:
                    f = QgsFeature(lyr.fields())
                    f.setGeometry(geom_from_wkb(shapely.to_wkb(shapely.LineString(self.to_map(xy)))))
                    f.setAttributes([lname, kinds])
                    out.append(f)
                return out

            lrole = f"tinproblems:{self.op.GlobalId}:lines"
            lname = Names.tin_part("problem_lines", len(plines))
            llyr = self.s._sync_vector(
                lrole,
                "LineString",
                lname,
                [make_field("name", "str"), make_field("problem", "str")],
                lfeats,
                styles.style_problem_lines,
                group,
            )
            llyr.setName(lname)
            llyr.setReadOnly(True)
            self._adopt(llyr, group)
            roles.add(lrole)
        return roles


class AreaInsideLayers(TinLayers):
    """An Area's spots and break lines inside it (0.59.0, Fen 261213: "TIN inside an Area"): a group "Inside:
    <Area>" with Spot elevations and Breaks, each at its true height, its height above the Area in "above" (type a
    number to set it for all its points) and whether it moves with the Area in "relative". No boundary: the Area's
    outline is. 0.80.0: the same for a design's sides ("TIN Outside Area", "TIN On Sides"), their heights above its
    slopes, in layers "sides:<id>:<part>"."""

    where = "inside"
    prefix = "inside"

    @property
    def name(self) -> str:
        from .ridge_core import areatin
        from .ridge_core.grading import tag_of

        if self.where == "sides":
            return Names.design_sides(self.op.Name, tag_of(self.op), area=areatin.is_area(self.op))
        return Names.area_inside(self.op.Name, tag_of(self.op))

    def load(self) -> set:
        from .ridge_core import areatin

        ins = areatin.inputs(self.p, self.op, self.sid, self.where)
        group = self.group()
        roles = set()
        base = [make_field(GUID, "str"), make_field("name", "str"), make_field("above", "str"),
                make_field("relative", "bool")]  # fmt: skip
        parts = (("break", "LineStringZ", styles.style_breaks), ("spot", "PointZ", styles.style_spots))
        for part, geom, style in parts:
            role = f"{self.prefix}:{self.op.GlobalId}:{part}"
            lyr = self.s._sync_vector(role, geom, Names.tin_part(part), base, self._area_features(ins, part), style,
                                      group)  # fmt: skip
            if lyr.name() != Names.tin_part(part):
                lyr.setName(Names.tin_part(part))
            unit = "m" if self.p.length_unit.is_metric else "ft"
            what = "its slopes" if self.where == "sides" else "the Area"
            alias = f"Height ({unit}, + above {what}, − below)"  # (0.68.0, Fen 261215: units; "just be height")
            i = lyr.fields().indexOf("above")
            if i >= 0 and lyr.attributeAlias(i) != alias:
                lyr.setFieldAlias(i, alias)
            roles.add(role)
        return roles

    def _area_features(self, ins, part):
        from .ridge_core import areatin

        def feats(lyr):
            out = []
            bz = areatin._base(self.p, self.op, self.sid, self.where)
            for el in ins:
                if tin.role(el) != part:
                    continue
                pts = self.to_map(areatin.shown_z(self.p, el, self.sid, bz))
                g = shapely.LineString(pts) if part == "break" else shapely.Point(pts[0])
                up = areatin.above(self.p, el, self.sid, bz)
                f = QgsFeature(lyr.fields())
                f.setGeometry(geom_from_wkb(shapely.to_wkb(g, include_srid=False)))
                shown_up = None if up is None else (up if isinstance(up, str) else f"{up:g}")
                f.setAttributes([el.GlobalId, el.Name, shown_up, areatin.relative(el)])
                out.append(f)
            return out

        return feats


class DesignSidesLayers(AreaInsideLayers):
    """A design's spots and break lines on its sides (0.80.0)."""

    where = "sides"
    prefix = "sides"


def tins_in_state(session):
    """[TinLayers] for the TINs of the active state, the Areas with spots and break lines inside (0.59.0), and the
    designs with them on their sides (0.80.0)."""
    from .ridge_core import areatin

    out = []
    for op in operations.operations(session.project, session.sid):
        if operations.kind(op) == operations.TIN:
            out.append(TinLayers(session, op))
        elif areatin.is_area(op) and areatin.has_inside(op):
            out.append(AreaInsideLayers(session, op))
        if areatin.is_design(op) and areatin.has_sides(op):
            out.append(DesignSidesLayers(session, op))
    return out
