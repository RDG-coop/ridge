"""Soils (0.27, Fen 261204): the ground under the site as a layer cake: horizons as deep as the
soil survey goes, bedrock or a restrictive layer as its bottom where one is known, and the
seasonal high water table as a line of its own.

Where it comes from:

* **The soil survey** (USDA SSURGO; read in QGIS from the state's `.gdb`:
  ridge_core.intake.ssurgo). Each map unit that reaches the site is one **soil unit**: its outline
  (clipped to the site), its **main component** (the one covering the most of it; the others are
  listed by name and share), that component's horizons, and the map unit's depths to water and to
  bedrock or a restrictive layer.
* **Test pits** dug on site. A pit **replaces the survey's horizons for the soil unit it stands
  in**; with several pits in one unit, each place takes the nearest.

How it is kept (standard IFC first): a soil unit is an `IfcGeomodel` with its outline as a
FootPrint, a test pit an `IfcBorehole` placed where it was dug; each horizon is an
`IfcGeotechnicalStratum` aggregated under it, its name the horizon's ("Bw"), its description the
texture ("fine sandy loam"), its depths in `Ridge_Horizon`. **No solids are stored**: depths hang
from the ground, so everything drawn (sections, the skirt, the lines where grading crosses a
horizon, volumes by horizon) is worked out from the terrain each time (principle 9).

Depths are in the project's length unit, down from the ground **as surveyed** (the terrain a
design is measured against, ridge_core.compare.default: the soil survey describes the ground as it
was). There is no color in the survey: horizons are drawn dark brown at the top fading to dark
gray with depth (Fen)."""

from __future__ import annotations

from dataclasses import dataclass, field

import ifcopenshell.api
import ifcopenshell.util.element
import numpy as np
import shapely

from .project import Chunk
from .pset_cache import cached_pset

UNIT, PIT = "SoilUnit", "TestPit"
PSET, PIT_PSET, HZ_PSET = "Ridge_Soil", "Ridge_TestPit", "Ridge_Horizon"
TOP_RGB, DEEP_RGB = (0.26, 0.17, 0.10), (0.30, 0.30, 0.31)  # dark brown at the top, dark grey at depth
# 0.43: ground the soil survey says nothing about (Urban land, gravel pits, off the survey): its own name and colour,
# a light cool grey, so it isn't read as a soil
NO_SURVEY, NO_SURVEY_RGB = "No soil survey here", (0.62, 0.64, 0.70)
ROCK_RGB = (0.47, 0.47, 0.50)
WATER = "#2f6fd0"
WATER_DASH = "2,3"
RESTRICTIVE = "#3a3530"  # the line of a restrictive layer that is not rock
FADE_FT = 6.5  # the depth (feet) by which the brown has faded to grey (about 2 m: as deep as surveys go)
CM = 0.01  # metres
BLEND_FT = 25.0  # the width over which one soil unit turns into the next, unless the project sets another
ROCK_SHOWN_FT = 1.0  # how much of bedrock is drawn under the horizons, where there is bedrock


class SoilError(ValueError):
    """Something a person can fix (no soil units yet, a pit off the site …)."""


def _ft(project) -> float:
    """Project units in one foot."""
    return 0.3048 / project.length_unit.metres


def from_cm(project, cm):
    """Centimeters (the survey's unit) as project units, or None."""
    return None if cm is None else float(cm) * CM / project.length_unit.metres


@dataclass
class Horizon:
    name: str
    top: float  # depth below the ground, project units
    bottom: float
    texture: str = ""
    sand: float | None = None  # percent
    clay: float | None = None
    organic: float | None = None
    ksat: float | None = None  # micrometres a second, as the survey gives it

    @property
    def label(self) -> str:
        return f"{self.name} {self.texture}".strip()


@dataclass
class Column:
    """The ground at a place: horizons top down, and what is known under them."""

    name: str
    horizons: list = field(default_factory=list)
    water: float | None = None  # depth to the seasonal high water table (the year's shallowest), or None
    water_spring: float | None = None  # the same for April to June
    rock: float | None = None  # depth to bedrock or a restrictive layer, or None
    rock_kind: str = ""
    source: str = "survey"  # or "pit"
    guid: str = ""
    component: str = ""
    share: float | None = None
    others: str = ""

    @property
    def depth(self) -> float:
        """How deep the horizons go."""
        return max((h.bottom for h in self.horizons), default=0.0)

    @property
    def floor(self) -> float | None:
        """The depth at which the cake ends in rock: bedrock's. Another restrictive layer (dense
        till, a change of texture) is a line through the horizons, which carry on under it (the
        survey's Paxton: densic material at 2.2 ft, its Cd horizon from there to 5.4)."""
        return self.rock if self.rock is not None and "bedrock" in self.rock_kind.lower() else None

    def said(self, project) -> list:
        """What it is, in lines."""
        unit = unit_text(project)
        out = []
        if self.component:
            share = f" ({self.share:.0f}% of the map unit)" if self.share else ""
            out.append(f"Main component: {self.component}{share}")
        if self.others:
            out.append(f"Also in it: {self.others}")
        for h in self.horizons:
            out.append(f"{depth_text(project, h.top)} to {depth_text(project, h.bottom)} {unit}: {h.label}")
        water = f"{depth_text(project, self.water)} {unit} down" if self.water is not None else "not in the survey"
        out.append(f"Water table (seasonal high): {water}")
        if self.rock is not None:
            out.append(f"{self.rock_kind or 'Restrictive layer'}: {depth_text(project, self.rock)} {unit} down")
        else:
            out.append(f"No bedrock or restrictive layer within {depth_text(project, self.depth)} {unit}")
        return out


def unit_text(project) -> str:
    return "ft" if abs(_ft(project) - 1.0) < 0.01 else "m"


def depth_text(project, d) -> str:
    return f"{float(d):.1f}".rstrip("0").rstrip(".") if d is not None else "?"


# 0.33 (Fen 261206: "I was thinking it would be more simple, just which horizon, bedrock, water table, etc"): the
# key by master horizon, one colour a group; a horizon takes its group's colour unless given its own (Detailed)
GROUPS = {
    "O": ("O horizons (organic)", (0.17, 0.12, 0.08)),
    "A": ("A horizons (topsoil)", (0.29, 0.20, 0.12)),
    "E": ("E horizons (leached)", (0.62, 0.56, 0.47)),
    "B": ("B horizons (subsoil)", (0.52, 0.37, 0.22)),
    # 0.43 (Fen 261209: "blending into a soil horizon that just seems to have grey and nothing else"): C is
    # usually the deepest and thickest band, and its grey-tan read as plain grey under a viewport's light; now a
    # clear ochre, unlike both the brown B above it and the grey of ground with no survey
    "C": ("C horizons (parent material)", (0.72, 0.58, 0.32)),
    "H": ("Layers (H: not named by horizon)", (0.45, 0.39, 0.31)),
}


def group_of(h: Horizon) -> str | None:
    """Its master horizon (O, A, E, B, C; H for a survey's unnamed layers), or None: none of these. "2Cd" is a C,
    "BC" a B (its first letter), "Oa" an O."""
    name = str(getattr(h, "name", "") or "").lstrip("0123456789").strip()
    first = name[:1].upper()
    return first if first in GROUPS else None


def horizon_rgb(project, h: Horizon) -> tuple:
    """Its color in the project's key: its own (Detailed), else its group's (the group's own, else Ridge's), else
    dark brown at the top fading to dark gray with depth (the middle of the horizon)."""
    own = custom_colours(project).get(h.label)
    if own is not None:
        return own
    grp = group_of(h)
    if grp is not None:
        name, rgb = GROUPS[grp]
        return colour(project, name, rgb)
    t = min(max((h.top + h.bottom) / 2.0 / (FADE_FT * _ft(project)), 0.0), 1.0)
    return tuple(a + (b - a) * t for a, b in zip(TOP_RGB, DEEP_RGB, strict=True))


# ---------------------------------------------------------------------------- the key (0.31)
# Fen 261205: "a key for the different colors that exist in the soils, including fill, the waterline,
# horizons, etc. everything. And have the colors be adjustable there". The project keeps its own colours
# (Ridge_Project.SoilColours, by name), so both apps and everyone on the project see the same.

WATER_RGB = (0.18, 0.44, 0.82)
LINE_RGB = {
    "Horizon crossed": (0.18, 0.55, 0.22),  # (0.56.5: green, not contour brown)
    "Water table": WATER_RGB,
    "Rock reached": (0.30, 0.30, 0.32),
}
_CUSTOM: dict = {}  # the pset's text -> its colours, read once


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(round(min(max(c, 0.0), 1.0) * 255)):02x}" for c in rgb[:3])


def _rgb(text) -> tuple:
    t = str(text).lstrip("#")
    return tuple(int(t[k : k + 2], 16) / 255.0 for k in (0, 2, 4))


def custom_colours(project) -> dict:
    """{name: (r, g, b)} the project's own colors for the key."""
    import json

    raw = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("SoilColours") or ""
    got = _CUSTOM.get(raw)
    if got is None:
        try:
            got = {k: _rgb(v) for k, v in json.loads(raw or "{}").items()}
        except (ValueError, TypeError):  # (a damaged entry: Ridge's colours, never a failure to draw)
            got = {}
        _CUSTOM[raw] = got
    return got


def colour(project, name, default) -> tuple:
    """A key entry's color: the project's own, else `default`."""
    return custom_colours(project).get(name, tuple(default))


def set_colour(project, name, rgb) -> None:
    """The project's own color for a key entry (None: back to Ridge's)."""
    import json

    have = {k: _hex(v) for k, v in custom_colours(project).items()}
    if rgb is None:
        have.pop(name, None)
    else:
        have[name] = _hex(_rgb(rgb) if isinstance(rgb, str) else rgb)
    project.set_pset(project.ifc_project, "Ridge_Project", {"SoilColours": json.dumps(have, sort_keys=True)})


def key(project, detailed: bool = False) -> list:
    """[(name, (r, g, b), what)] every color the soils use, as drawn (0.33: simplest first): the horizons' groups
    the project's soils have (O, A, E, B, C ...), the rock, fill, ground with no soil known, the lines (the water
    table, a horizon crossed, rock reached). what: "group", "ground" or "line".

    0.35 (Fen 261207: "I thought we were just using the simple horizons and adjacent stuff, not that litany of
    detailed soild materials under detailed"): the key is the groups; each horizon's own row (0.33's Detailed, what
    "horizon") is listed only with detailed=True, which neither panel asks for, except a horizon that is in no
    group (a test pit's own name): it has no other row, so it keeps one. A color once set for a single horizon is
    still drawn (horizon_rgb)."""
    out, seen = [], set()

    def add(name, rgb, what):
        if name not in seen:
            seen.add(name)
            out.append((name, colour(project, name, rgb), what))

    rock, groups, horizons = set(), [], []
    for el in [*units(project), *pits(project)]:
        col = column_of(el)
        if col is None:
            continue
        for h in col.horizons:
            g = group_of(h)
            if g is not None and g not in groups:
                groups.append(g)
            horizons.append(h)
        if col.rock is not None:
            rock.add(col.rock_kind or "Bedrock")
    for g in sorted(groups, key=list(GROUPS).index):
        add(*GROUPS[g], "group")
    for name in sorted(rock) or ["Bedrock"]:
        add(name, ROCK_RGB, "ground")
    add("Fill", FILL_RGB, "ground")
    add("Earth", DEEP_RGB, "ground")
    add(NO_SURVEY, NO_SURVEY_RGB, "ground")
    for name, rgb in LINE_RGB.items():
        add(name, rgb, "line")
    for h in horizons:
        if not detailed and group_of(h) is not None:
            continue  # (its group's row is its color; one in no group, a test pit's "Dark loam", keeps a row)
        if h.label not in seen:
            seen.add(h.label)
            out.append((h.label, horizon_rgb(project, h), "horizon"))
    return out


# ---------------------------------------------------------------------------- in the IFC


def _write_horizons(project, parent, horizons) -> None:
    m = project.model
    for old in ifcopenshell.util.element.get_decomposition(parent):
        if old.is_a("IfcGeotechnicalStratum"):
            ifcopenshell.api.run("root.remove_product", m, product=old)
    made = []
    for h in sorted(horizons, key=lambda h: h.top):
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcGeotechnicalStratum", name=h.name,
                                  predefined_type="SOLID")  # fmt: skip
        el.Description = h.texture or None
        project.set_pset(el, HZ_PSET, {"Top": float(h.top), "Bottom": float(h.bottom), "Sand": h.sand,
                                       "Clay": h.clay, "OrganicMatter": h.organic, "Ksat": h.ksat})  # fmt: skip
        made.append(el)
    if made:
        ifcopenshell.api.run("aggregate.assign_object", m, products=made, relating_object=parent)


def _read_horizons(parent) -> list:
    out = []
    for el in ifcopenshell.util.element.get_decomposition(parent):
        if not el.is_a("IfcGeotechnicalStratum"):
            continue
        p = cached_pset(el, HZ_PSET) or {}
        out.append(Horizon(el.Name or "", float(p.get("Top") or 0.0), float(p.get("Bottom") or 0.0),
                           el.Description or "", p.get("Sand"), p.get("Clay"), p.get("OrganicMatter"),
                           p.get("Ksat")))  # fmt: skip
    return sorted(out, key=lambda h: h.top)


def _footprint(project, area):
    m = project.model
    curves = []
    for poly in shapely.get_parts(area):
        if poly.geom_type != "Polygon" or poly.is_empty:
            continue
        for ring in [poly.exterior, *poly.interiors]:
            xy = np.round(np.asarray(ring.coords)[:-1, :2], 3)
            if len(xy) < 3:
                continue
            pl = m.createIfcCartesianPointList2D(xy.tolist())
            idx = [*range(1, len(xy) + 1), 1]
            curves.append(m.createIfcIndexedPolyCurve(pl, [m.createIfcLineIndex(idx)], False))
    return m.createIfcShapeRepresentation(
        project.context("FootPrint"), "FootPrint", "GeometricCurveSet", [m.createIfcGeometricCurveSet(curves)]
    )


def _area_of(el):
    rings = []
    for rep in el.Representation.Representations if el.Representation else []:
        if rep.RepresentationIdentifier == "FootPrint":
            for c in rep.Items[0].Elements:
                rings.append(np.array(c.Points.CoordList, float)[:, :2])
    out = None
    for p in sorted((shapely.Polygon(r).buffer(0) for r in rings), key=lambda q: -q.area):
        out = p if out is None else out.symmetric_difference(p)  # (a ring inside another is a hole)
    return out


def add_unit(project, name, area, column: Column, key="", symbol="", source="") -> object:
    """A soil unit: its outline (a shapely polygon or multipolygon, local) and its column."""
    from .tin import _set_rep

    el = project.new_element("IfcGeomodel", name, Chunk.TERRAIN)
    el.ObjectType = "Ridge soil unit"  # (a geomodel has no predefined type to set beside it)
    project.set_pset(el, PSET, {
        "RidgeKind": UNIT, "MapUnitKey": str(key) or None, "Symbol": symbol or None,
        "Component": column.component or None, "ComponentShare": column.share, "Others": column.others or None,
        "WaterTable": column.water, "WaterTableSpring": column.water_spring, "Restriction": column.rock,
        "RestrictionKind": column.rock_kind or None, "Source": source or None,
    })  # fmt: skip
    _set_rep(project, el, [_footprint(project, area)])
    _write_horizons(project, el, column.horizons)
    project.forget("soils")
    return el


def add_pit(project, name, x, y, column: Column, date="", notes="") -> object:
    """A test pit dug at a place (local x, y): its own horizons, and its water and rock where met."""
    matrix = np.eye(4)
    matrix[0, 3], matrix[1, 3] = float(x), float(y)
    el = project.new_element("IfcBorehole", name, Chunk.TERRAIN, matrix=matrix)
    el.ObjectType = "Ridge test pit"
    project.set_pset(el, PIT_PSET, {
        "RidgeKind": PIT, "WaterTable": column.water, "Restriction": column.rock,
        "RestrictionKind": column.rock_kind or None, "Date": date or None, "Notes": notes or None,
    })  # fmt: skip
    _write_horizons(project, el, column.horizons)
    project.forget("soils")
    return el


def units(project) -> list:
    return [
        el for el in project.model.by_type("IfcGeomodel") if (cached_pset(el, PSET) or {}).get("RidgeKind") == UNIT
    ]


def pits(project) -> list:
    return [el for el in project.model.by_type("IfcBorehole")
            if (cached_pset(el, PIT_PSET) or {}).get("RidgeKind") == PIT]  # fmt: skip


def pit_xy(el) -> tuple:
    import ifcopenshell.util.placement

    m = ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement)
    return float(m[0, 3]), float(m[1, 3])


def column_of(el) -> Column:
    """The column a soil unit or a test pit holds."""
    if el.is_a("IfcBorehole"):
        p = cached_pset(el, PIT_PSET) or {}
        return Column(el.Name or "Test pit", _read_horizons(el), p.get("WaterTable"), None, p.get("Restriction"),
                      p.get("RestrictionKind") or "", "pit", el.GlobalId)  # fmt: skip
    p = cached_pset(el, PSET) or {}
    return Column(el.Name or "Soil", _read_horizons(el), p.get("WaterTable"), p.get("WaterTableSpring"),
                  p.get("Restriction"), p.get("RestrictionKind") or "", "survey", el.GlobalId,
                  p.get("Component") or "", p.get("ComponentShare"), p.get("Others") or "")  # fmt: skip


def set_pit(project, el, column: Column) -> None:
    project.set_pset(el, PIT_PSET, {"WaterTable": column.water, "Restriction": column.rock,
                                    "RestrictionKind": column.rock_kind or None})  # fmt: skip
    _write_horizons(project, el, column.horizons)
    project.forget("soils")


def remove(project, el) -> None:
    for h in ifcopenshell.util.element.get_decomposition(el):
        if h.is_a("IfcGeotechnicalStratum"):
            ifcopenshell.api.run("root.remove_product", project.model, product=h)
    ifcopenshell.api.run("root.remove_product", project.model, product=el)
    project.forget("soils")


def remove_survey(project) -> int:
    """Every soil unit taken out (before the survey is read again). Test pits stay."""
    n = 0
    for el in units(project):
        remove(project, el)
        n += 1
    return n


# ---------------------------------------------------------------------------- the ground at a place


class Ground:
    """The soil at any place on the site: which column applies where (a unit's own, or its nearest
    test pit's)."""

    made = 0  # how many have been made: each one's `serial` tells it from the one before a change

    def __init__(self, project):
        Ground.made += 1
        self.serial = Ground.made
        self.project = project
        self.areas, self.columns, self.pit_sets = [], [], []
        dug = [(el, pit_xy(el), column_of(el)) for el in pits(project)]
        for el in units(project):
            area = _area_of(el)
            if area is None or area.is_empty:
                continue
            mine = [(xy, col) for _pit, xy, col in dug if area.contains(shapely.Point(xy))]
            self.areas.append(area)
            self.columns.append(column_of(el))
            self.pit_sets.append(mine)
        self._flat = None
        self.blend = blend_width(project)
        self._signature = None

    @property
    def signature(self) -> str:
        """What this ground is made of, as text to compare (0.50): the soil areas, their columns, the pits and
        the blend. Two grounds made from the same soils have the same one, whenever they were made (`serial`
        changes each time one is made, changed or not)."""
        if self._signature is None:
            import hashlib

            h = hashlib.sha1()
            for area, col, mine in zip(self.areas, self.columns, self.pit_sets, strict=True):
                h.update(shapely.to_wkb(area))
                h.update(repr(col).encode())
                h.update(repr([(tuple(np.round(xy, 4)), c) for xy, c in mine]).encode())
            h.update(repr(self.blend).encode())
            self._signature = h.hexdigest()[:16]
        return self._signature

    def __bool__(self):
        return bool(self.areas)

    @property
    def all_columns(self) -> list:
        """Every column in use: [(index, Column)]; index is what `at` returns."""
        if self._flat is None:
            flat = []
            for k, col in enumerate(self.columns):
                if self.pit_sets[k]:
                    flat += [(k, j, c) for j, (_xy, c) in enumerate(self.pit_sets[k])]
                else:
                    flat.append((k, -1, col))
            self._flat = flat
        return [(i, c) for i, (_k, _j, c) in enumerate(self._flat)]

    extrapolate = False  # (0.69.0) the nearest unit's soil where none reaches: for the ground's solid only

    def at(self, xy) -> np.ndarray:
        """For each point, the index (into all_columns) of the column there; -1 where no soil
        unit reaches (with extrapolate, the nearest unit's within EXTRAPOLATE_FT)."""
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        out = np.full(len(xy), -1, int)
        self.all_columns  # noqa: B018 (builds the index)
        first = {}
        for i, (k, _j, _c) in enumerate(self._flat):
            first.setdefault(k, i)
        for k, area in enumerate(self.areas):
            todo = out < 0
            if not todo.any():
                break
            inside = np.zeros(len(xy), bool)
            inside[todo] = shapely.contains_xy(area, xy[todo, 0], xy[todo, 1])
            if not inside.any():
                continue
            dug = self.pit_sets[k]
            if len(dug) <= 1:
                out[inside] = first[k]
            else:  # several pits in one unit: each place takes the nearest
                p = np.array([q for q, _c in dug], float)
                d = np.hypot(xy[inside, None, 0] - p[None, :, 0], xy[inside, None, 1] - p[None, :, 1])
                out[inside] = first[k] + d.argmin(axis=1)
        left = out < 0
        if left.any():  # a point on the line between two units belongs to neither: it takes one of them
            near = shapely.points(xy[left])
            for k, area in enumerate(self.areas):
                hit = np.zeros(len(xy), bool)
                hit[left] = shapely.dwithin(area, near, 0.05) & (out[left] < 0)
                out[hit] = first[k]
        left = out < 0
        if left.any() and self.areas and self.extrapolate:  # (0.69.0, Fen 261215: the ground's solid, where the
            # survey has a gap, "extrapolate ... between the two neighboring datasets rather than nothing"): the
            # nearest unit's, within EXTRAPOLATE_FT
            pts = shapely.points(xy[left])
            d = np.vstack([shapely.distance(area, pts) for area in self.areas])
            k = d.argmin(axis=0)
            ok = d[k, np.arange(len(k))] <= EXTRAPOLATE_FT * _ft(self.project)
            idx = np.flatnonzero(left)[ok]
            out[idx] = [first[int(j)] for j in k[ok]]
        return out

    def column_at(self, x, y):
        i = int(self.at([(x, y)])[0])
        return self.all_columns[i][1] if i >= 0 else None

    def depths(self, xy, what: str) -> np.ndarray:
        """A depth under each point ("water", "rock", "floor" or "end"), blended; NaN where unknown."""
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        out = np.full(len(xy), np.nan)
        for h in self.here(xy):
            out[h.index] = getattr(h, what)
        return out

    def _neighbours(self, xy, idx):
        """For each point: (how much of its own column it is, 0.5 on the line between two soil units
        rising to 1 half the blend width inside its own; the index of the column across that line,
        or -1 where it is all its own)."""
        own = np.ones(len(xy))
        other = np.full(len(xy), -1, int)
        half = self.blend / 2.0
        if half <= 0 or len(self.areas) < 2:
            return own, other
        self.all_columns  # noqa: B018 (builds the index)
        unit_of = np.array([k for k, _j, _c in self._flat] + [-1])[idx]
        first = {}
        for i, (k, _j, _c) in enumerate(self._flat):
            first.setdefault(k, i)
        pts = shapely.points(xy)
        best = np.full(len(xy), np.inf)
        for k, area in enumerate(self.areas):
            near = (unit_of >= 0) & (unit_of != k)
            if not near.any():
                continue
            shapely.prepare(area)  # (0.31: only points within half the blend measured; most are far from it)
            near[near] = shapely.dwithin(area, pts[near], half)
            if not near.any():
                continue
            d = np.full(len(xy), np.inf)
            d[near] = shapely.distance(area, pts[near])
            closer = d < np.minimum(best, half)
            best[closer] = d[closer]
            other[closer] = first[k]
        mixed = other >= 0
        own[mixed] = 0.5 + best[mixed] / self.blend
        return own, other

    def here(self, xy) -> list:
        """The ground under points, a `Here` for each column that applies to some of them: its
        horizons' depths there (blended toward the soil unit next door near the line between
        them), and the depths to water, to a restrictive layer, to bedrock, and to where what is
        known ends."""
        xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
        idx = self.at(xy)
        own, other = self._neighbours(xy, idx)
        cols = dict(self.all_columns)
        show = ROCK_SHOWN_FT * _ft(self.project)
        out = []
        for i, col in cols.items():
            at = np.nonzero(idx == i)[0]
            if not len(at):
                continue
            n, nh = len(at), len(col.horizons)
            mine = np.array([h.bottom for h in col.horizons], float)
            bottom = np.repeat(mine[:, None], n, axis=1) if nh else np.zeros((0, n))
            water = np.full(n, np.nan if col.water is None else col.water)
            rock = np.full(n, np.nan if col.rock is None else col.rock)
            w = own[at]
            fade = np.ones(
                n
            )  # how much of its bedrock is there: all of it, but none at a line with a soil that has none
            for j in np.unique(other[at]):
                if j < 0:
                    continue
                sel = other[at] == j
                nb = cols[int(j)]
                theirs = np.array([h.bottom for h in nb.horizons], float)
                ws = w[sel]
                m = min(nh, len(theirs))
                for k in range(nh):
                    if k < m:  # the same place in both: between the two
                        bottom[k, sel] = ws * mine[k] + (1.0 - ws) * theirs[k]
                    else:  # a horizon the other soil has no match for: it thins to nothing at the line
                        above = bottom[k - 1, sel] if k else 0.0
                        bottom[k, sel] = above + (mine[k] - (mine[k - 1] if k else 0.0)) * (2.0 * ws - 1.0)
                if col.water is not None and nb.water is not None:
                    water[sel] = ws * col.water + (1.0 - ws) * nb.water
                if col.rock is not None and nb.rock is not None:
                    rock[sel] = ws * col.rock + (1.0 - ws) * nb.rock
                if col.floor is not None and nb.floor is None:
                    fade[sel] = 2.0 * ws - 1.0
            top = np.vstack([np.zeros((1, n)), bottom[:-1]]) if nh else bottom
            deepest = bottom[-1] if nh else np.zeros(n)
            # bedrock ends the horizons at its depth; toward a soil with no bedrock it gives way, so that at the
            # line the two soils end at the same depth
            floor = deepest + (rock - deepest) * fade if col.floor is not None else np.full(n, np.nan)
            end = np.where(np.isfinite(floor), floor + show * fade, deepest)
            out.append(Here(col, at, top, bottom, water, rock, floor, end))
        return out


@dataclass
class Here:
    """One column under some of a set of points: depths below the ground at each of them."""

    column: Column
    index: np.ndarray  # which of the points
    top: np.ndarray  # (horizons, points)
    bottom: np.ndarray
    water: np.ndarray  # NaN where not known
    rock: np.ndarray  # a restrictive layer of any kind
    floor: np.ndarray  # bedrock: where the horizons end in rock
    end: np.ndarray  # where what is known ends: the deepest horizon (or a little into bedrock, to show it)

    def bands(self) -> list:
        """[(top (n,), bottom (n,), rgb, name)] top down: each horizon (ended by bedrock where it
        comes first), then, where there is bedrock, the little of it that is shown."""
        out = []
        for k, h in enumerate(self.column.horizons):
            top, bottom = self.top[k], self.bottom[k]
            if np.isfinite(self.floor).any():
                top, bottom = np.fmin(top, self.floor), np.fmin(bottom, self.floor)
            out.append((top, bottom, h, h.label))
        if np.isfinite(self.floor).any():
            deepest = self.bottom[-1] if len(self.bottom) else np.zeros(len(self.index))
            if (self.floor > deepest + 1e-6).any():  # bedrock lies deeper than the horizons the survey describes
                gap = Horizon("Not described by the survey", self.column.depth, float(self.column.rock))
                out.append((np.fmin(deepest, self.floor), self.floor, gap, gap.label))
            out.append((self.floor, self.end, None, self.column.rock_kind or "Bedrock"))
        return out


EXTRAPOLATE_FT = 150.0  # (0.69.0) a place no soil unit covers takes the nearest unit's soil within this


def blend_width(project) -> float:
    """Over what distance one soil unit turns into the next (project units; Ridge_Project.SoilBlend;
    25 ft unless set; 0: a sharp line, as the survey draws it). Fen 261205: a seam showed between two
    units; "ideally we'd blend between them for some distance ... default say 25'"."""
    v = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("SoilBlend")
    return float(v) if v is not None else BLEND_FT * _ft(project)


def set_blend_width(project, value) -> None:
    project.set_pset(project.ifc_project, "Ridge_Project", {"SoilBlend": max(float(value), 0.0)})
    project.forget("soils")


def ground(project) -> Ground:
    return project.cached("soils", lambda: Ground(project))


# ---------------------------------------------------------------------------- in a section


def along(project, g: Ground, xy, z_ground, d=None) -> tuple:
    """What lies under a line of points whose ground (as surveyed) is z_ground: (strata, lines) as
    ridge_core.sectionviews.Cut holds them: a stratum a horizon of each column the line crosses
    (heights NaN where another column applies), bedrock from its depth down, and the water table.
    Near the line between two soil units the depths are blended (Ground.here)."""
    xy = np.atleast_2d(np.asarray(xy, float))
    z_ground = np.asarray(z_ground, float)
    n = len(xy)
    strata, lines, hard = [], [], {}
    water = np.full(n, np.nan)

    def spread(values, index):
        out = np.full(n, np.nan)
        out[index] = values
        return out

    for h in g.here(xy):
        col, zg = h.column, z_ground[h.index]
        for top, bottom, hz, name in h.bands():
            if hz is None:  # bedrock: from its top down past any sheet's foot
                deep = h.floor + 1000.0 * _ft(project)
                strata.append({"name": name, "top": spread(zg - h.floor, h.index),
                               "bottom": spread(zg - deep, h.index), "rgb": colour(project, name, ROCK_RGB),
                               "column": col.name, "rock": True})  # fmt: skip
            else:
                strata.append({"name": name, "top": spread(zg - top, h.index), "bottom": spread(zg - bottom, h.index),
                               "rgb": horizon_rgb(project, hz), "column": col.name})  # fmt: skip
        if col.floor is None and col.rock is not None:  # a restrictive layer that is not rock: a line of its own
            name = f"{col.rock_kind or 'Restrictive layer'} (restrictive)"
            hard.setdefault(name, np.full(n, np.nan))
            hard[name][h.index] = zg - h.rock
        water[h.index] = zg - h.water
    for name, zz in hard.items():
        lines.append({"name": name, "z": zz, "colour": RESTRICTIVE, "dash": "7,3"})
    if np.isfinite(water).any():
        lines.append({"name": "Water table (seasonal high)", "z": water,
                      "colour": _hex(colour(project, "Water table", WATER_RGB)), "dash": WATER_DASH})  # fmt: skip
    return strata, lines


# ---------------------------------------------------------------------------- what grading does to it


@dataclass
class CutReport:
    """What a phase's grading takes out of the ground, by horizon, and what it reaches."""

    rows: list  # [{"unit", "horizon", "volume" (project units cubed)}] top down within each unit
    below: float  # cut volume below the deepest surveyed horizon (or in rock)
    no_soil: float  # cut volume where no soil unit reaches
    fill: float
    flags: list  # plain lines: the cut reaches the water table / a restrictive layer
    unit: str = "ft"

    def said(self, conv=None, vol="cu ft", what="cut", nothing="The grading cuts into no soil horizon") -> list:
        """conv: a function from project units cubed to the volumes shown (analysis.volume_units)."""
        conv = conv or (lambda v: v)
        out = []
        for r in self.rows:
            if conv(r["volume"]) >= 0.05:
                out.append(f"{r['unit']}, {r['horizon']}: {conv(r['volume']):,.1f} {vol} {what}")
        if conv(self.below) >= 0.05:
            out.append(f"Below the surveyed horizons: {conv(self.below):,.1f} {vol} {what}")
        if conv(self.no_soil) >= 0.05:
            out.append(f"Where no soil unit reaches: {conv(self.no_soil):,.1f} {vol} {what}")
        if not out and nothing:
            out.append(nothing)
        if conv(self.fill) >= 0.05:
            out.append(f"Fill (brought in or moved): {conv(self.fill):,.1f} {vol}")
        return out + self.flags


def _points_and_change(project, sid, grid, against=None):
    """(points (n, 3) of the ending terrain where it differs from the surveyed ground, the change
    there (ending minus surveyed), the area a point stands for)."""
    from . import compare

    against = compare.resolve(project, sid, against or compare.default(project, sid))
    parts = compare.depths(project, sid, against, grid)
    if not parts:
        return np.zeros((0, 3)), np.zeros(0), 0.0
    pts = np.vstack([p for p, _d in parts.values()])
    dz = np.concatenate([d for _p, d in parts.values()])
    _, first = np.unique(np.round(pts[:, :2], 3), axis=0, return_index=True)  # (tile seams once, as volumes)
    return pts[first], dz[first], compare._cell_area(project, list(parts.values()))


def cut_report(project, sid, grid, against=None, dug=None) -> CutReport:
    """The cut of state sid by horizon: the grading's, or (dug given) that of something else dug
    into the ground: [(points (n, 2), from depth (n,), to depth (n,), area a point)], depths
    below the ground as surveyed (hardscape's build-up under the graded surface, `hardscape_dug`)."""
    g = ground(project)
    if dug is None:
        pts, dz, cell = _points_and_change(project, sid, grid, against)
        sets = [(pts[:, :2], np.zeros(len(pts)), np.clip(-dz, 0.0, None), cell)] if len(pts) else []
        fill = float(np.clip(dz, 0.0, None).sum() * cell) if len(pts) else 0.0
    else:
        sets = [(np.asarray(q, float)[:, :2], np.clip(np.asarray(a0, float), 0.0, None),
                 np.asarray(a1, float), float(a)) for q, a0, a1, a in dug]  # fmt: skip
        fill = 0.0
    vols, below, no_soil = {}, 0.0, 0.0
    wet_area, wet_deep, hard_area, wet_units, hard_units = 0.0, 0.0, 0.0, set(), set()
    for xy, d_from, d_to, a in sets:
        cutting = d_to - d_from > 1e-9
        if not cutting.any():
            continue
        xy, d_from, d_to = xy[cutting], d_from[cutting], d_to[cutting]
        seen = np.zeros(len(xy), bool)
        for h in g.here(xy) if g else []:
            col = h.column
            seen[h.index] = True
            d, d0 = d_to[h.index], d_from[h.index]
            counted = np.zeros(len(d))
            for top, bottom, hz, _name in h.bands():
                if hz is None:
                    continue  # (bedrock: what is cut of it is counted as below the horizons)
                part = np.clip(np.minimum(d, bottom) - np.maximum(d0, top), 0.0, None)
                counted += part
                key = (col.name, hz.label, hz.top)
                vols[key] = vols.get(key, 0.0) + float(part.sum() * a)
            below += float(np.clip(d - d0 - counted, 0.0, None).sum() * a)
            wet = np.isfinite(h.water) & (d > h.water)
            if wet.any():
                wet_area += float(wet.sum() * a)
                wet_deep = max(wet_deep, float((d[wet] - h.water[wet]).max()))
                wet_units.add(col.name)
            hard = np.isfinite(h.rock) & (d > h.rock)
            if hard.any():
                hard_area += float(hard.sum() * a)
                hard_units.add(f"{(col.rock_kind or 'restrictive layer').lower()} in {col.name}")
        no_soil += float((d_to - d_from)[~seen].sum() * a)
    unit = unit_text(project)
    flags = []
    if wet_area > 0:
        where = ", ".join(sorted(wet_units))
        flags.append(f"The cut reaches the seasonal high water table over {wet_area:,.0f} sq {unit} (as much as "
                     f"{depth_text(project, wet_deep)} {unit} below it) in {where}")  # fmt: skip
    if hard_area > 0:
        flags.append(f"The cut reaches {', '.join(sorted(hard_units))} over {hard_area:,.0f} sq {unit}")
    rows = [{"unit": k[0], "horizon": k[1], "volume": v}
            for k, v in sorted(vols.items(), key=lambda kv: (kv[0][0], kv[0][2]))]  # fmt: skip
    return CutReport(rows, below, no_soil, fill, flags, unit)


def hardscape_dug(project, sid, grid, spacing: float | None = None) -> list:
    """What the hardscape's build-ups dig, as cut_report's `dug`: under each hardscape that cuts
    the terrain, points a `spacing` apart, from the graded surface (as deep below the surveyed
    ground as it lies) down by the build-up's thickness."""
    from . import assemblies, compare, hardscape
    from .sampling import GradeSampler

    ft = _ft(project)
    spacing = spacing or 1.0 * ft
    grade = GradeSampler(project, sid)
    was = compare.sampler(project, sid, compare.default(project, sid), grid)
    out = []
    for el, outline in hardscape.footprints(project, sid, grade):
        prm = hardscape.params(el)
        if not prm.get("CutTerrain", True) or outline.is_empty:
            continue
        thick = (sum(t for _m, t in assemblies.layers_of(project, el)) - float(prm.get("Offset") or 0.0)) \
            * hardscape.INCH * ft  # fmt: skip
        if thick <= 0:
            continue
        x0, y0, x1, y1 = outline.bounds
        gx, gy = np.meshgrid(np.arange(x0 + spacing / 2, x1, spacing), np.arange(y0 + spacing / 2, y1, spacing))
        xy = np.column_stack([gx.ravel(), gy.ravel()])
        xy = xy[shapely.contains_xy(outline, xy[:, 0], xy[:, 1])]
        if not len(xy):
            continue
        zf, zs = np.asarray(grade.sample(xy), float), np.asarray(was.sample(xy), float)
        ok = np.isfinite(zf) & np.isfinite(zs)
        top = (zs - zf)[ok]  # how far below the surveyed ground the graded surface is (above it: negative)
        out.append((xy[ok], top, top + thick, outline.area / max(int(ok.sum()), 1)))
    return out


def exposed(project, g: Ground, xy, dug) -> tuple:
    """For points dug `dug` below the surveyed ground: (rgb (n, 3) of the horizon the new surface
    lies in, names (n,) of it); NaN color and "" where nothing is cut or no soil is known."""
    xy = np.atleast_2d(np.asarray(xy, float))
    dug = np.asarray(dug, float)
    rgb = np.full((len(xy), 3), np.nan)
    names = np.full(len(xy), "", dtype=object)
    for h in g.here(xy):
        d = dug[h.index]
        cut = d > 1e-6
        for top, bottom, hz, name in h.bands():
            hit = cut & (d >= top) & ((d < bottom) if hz is not None else True)
            if hz is None:
                hit &= np.isfinite(top)
            at = h.index[hit]
            rgb[at], names[at] = (colour(project, name, ROCK_RGB) if hz is None else horizon_rgb(project, hz)), name
    return rgb, names


def layers_at(project, g: Ground, xy) -> tuple:
    """At each point, the horizons going down, for coloring the cut ground (0.33, Fen 261206: the terrain itself
    colored between the lines where grading crosses a horizon): (bottoms (n, k): each band's bottom depth below
    the surveyed ground, +inf for a band a point doesn't have; rgb (n, k, 3): its color). k is the most bands any
    point has. A point with no soil: one band of plain earth, never ending. The color a cut shows at a point dug d
    deep is that of the first band whose bottom is deeper than d."""
    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    n = len(xy)
    per = []
    for h in g.here(xy) if g else []:
        bands = h.bands()
        per.append((h.index, [(np.asarray(b, float), colour(project, name, ROCK_RGB) if hz is None
                                else horizon_rgb(project, hz)) for _t, b, hz, name in bands]))  # fmt: skip
    k = max([len(b) for _i, b in per] + [1])
    bottoms = np.full((n, k), np.inf)
    rgb = np.empty((n, k, 3))
    rgb[:] = colour(project, NO_SURVEY, NO_SURVEY_RGB) if g else colour(project, "Earth", DEEP_RGB)
    for index, bands in per:
        for j, (b, c) in enumerate(bands):
            bottoms[index, j] = np.where(np.isfinite(b), b, np.inf)
            rgb[index, j] = c
        if bands:  # (past its last band: that band's colour, so a cut deeper than what is known keeps one)
            last = len(bands) - 1
            bottoms[index, last] = np.inf
            rgb[index, last + 1 :] = bands[-1][1]
    return bottoms, rgb


def _clip(poly, k: int, sign: float):
    """A convex polygon (a list of points, each a list of values) kept where sign * value k >= 0 (Sutherland and
    Hodgman): the points on the kept side, and a new point on each edge that crosses, every value carried along
    the edge."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        fa, fb = sign * a[k], sign * b[k]
        if fa >= 0.0:
            out.append(a)
        if (fa > 0.0 and fb < 0.0) or (fa < 0.0 and fb > 0.0):
            t = fa / (fa - fb)
            out.append([x + (y - x) * t for x, y in zip(a, b, strict=True)])
    return out


def cut_pieces(tris, dug, bottoms, rgb, threshold: float = 1e-4) -> tuple:
    """The cut ground as pieces, each in one soil horizon (0.50, Fen 261211; review of 0.48: the colors used to be
    chosen in the material from two values a band at every point, 18 on Site A, and Blender's viewport takes
    14: which reached it was the viewport's to say). The triangles of the ground are cut along the lines where the
    grading crosses from one horizon into the next, so every piece has one color, in any view.

    tris (n, 3, 3): the ground's triangles; dug (n, 3): how deep the grading cut at each corner; bottoms (n, 3, k):
    the bands' bottoms under the ground as surveyed there (soils.layers_at; inf: a band the corner lacks); rgb
    (n, 3, k, 3): the bands' colors. Returns (points (m, 3), triangles (t, 3), colors (t, 3)): only what is cut
    `threshold` deep or more. A piece takes its color from its triangle's first corner (one soil's bands)."""
    tris = np.asarray(tris, float)
    dug = np.asarray(dug, float)
    k = bottoms.shape[2] if len(tris) else 0
    if not len(tris) or not k:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros((0, 3))
    bot = np.where(np.isfinite(bottoms), bottoms, 1.0e6)
    band = np.argmax(dug[:, :, None] < bot, axis=2)  # each corner's band
    cut = dug >= threshold
    some = cut.any(axis=1)
    whole = cut.all(axis=1) & (band[:, 0] == band[:, 1]) & (band[:, 1] == band[:, 2])
    pts, faces, cols = [], [], []
    n0 = 0
    if whole.any():  # all three corners cut, in one band: the triangle as it is
        t = tris[whole]
        pts.append(t.reshape(-1, 3))
        faces.append(np.arange(len(t) * 3).reshape(-1, 3))
        cols.append(rgb[whole, 0][np.arange(int(whole.sum())), band[whole, 0]])
        n0 = len(t) * 3
    more_p, more_f, more_c = [], [], []
    for i in np.flatnonzero(some & ~whole):
        # each corner: x, y, z, then how far past the threshold it is cut, then how far past each band's bottom
        poly = [[*tris[i, c], dug[i, c] - threshold, *(dug[i, c] - bot[i, c])] for c in range(3)]
        poly = _clip(poly, 3, 1.0)
        for j in range(k):
            if len(poly) < 3:
                break
            piece = _clip(poly, 4 + j, -1.0) if j < k - 1 else poly  # (in band j: not past its bottom)
            poly = _clip(poly, 4 + j, 1.0) if j < k - 1 else []
            if len(piece) < 3:
                continue
            q = np.array([v[:3] for v in piece])
            a = q[1:-1] - q[0]
            b = q[2:] - q[0]
            if np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() < 1e-12:
                continue  # (no area: a corner exactly on the line)
            at = n0 + len(more_p)
            more_p += q.tolist()
            more_f += [(at, at + m, at + m + 1) for m in range(1, len(q) - 1)]
            more_c += [rgb[i, 0, j]] * (len(q) - 2)
    if more_p:
        pts.append(np.asarray(more_p, float))
        faces.append(np.asarray(more_f, np.int64))
        cols.append(np.asarray(more_c, float))
    if not pts:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.zeros((0, 3))
    return np.vstack(pts), np.vstack(faces), np.vstack(cols)


def exposed_areas(project, sid, grid, against=None, most: int = 150_000) -> list:
    """The cut ground as areas by the horizon it now lies in: [{"name", "rgb", "area" (a shapely
    geometry, local)}], a square a terrain point (the DEM's cell), merged a horizon. With more than
    `most` cut points, every nth is taken and its square made as much bigger."""
    g = ground(project)
    pts, dz, cell = _points_and_change(project, sid, grid, against)
    if not g or not len(pts):
        return []
    cut = dz < 0
    pts, dug = pts[cut], -dz[cut]
    if not len(pts):
        return []
    side = float(np.sqrt(cell))
    if len(pts) > most:
        step = int(np.ceil(np.sqrt(len(pts) / most)))
        lattice = np.round(pts[:, :2] / side).astype(np.int64)
        keep = ((lattice[:, 0] % step) == 0) & ((lattice[:, 1] % step) == 0)
        pts, dug, side = pts[keep], dug[keep], side * step
    rgb, names = exposed(project, g, pts[:, :2], dug)
    out = []
    for name in sorted({n for n in names if n}):
        here = names == name
        h = side / 2.0
        boxes = shapely.box(pts[here, 0] - h, pts[here, 1] - h, pts[here, 0] + h, pts[here, 1] + h)
        out.append({"name": name, "rgb": tuple(rgb[here][0]), "area": shapely.union_all(boxes)})
    return out


def crossings(project, sid, grid, against=None) -> list:
    """Where the graded surface crosses a horizon's bottom, the water table or rock: [{"name",
    "kind" ("horizon", "water" or "rock"), "lines": shapely geometry (local plan)}], found on the
    ending terrain's own points where it was cut."""
    g = ground(project)
    pts, dz, _cell = _points_and_change(project, sid, grid, against)
    if not g or not len(pts):
        return []
    dug = np.clip(-dz, 0.0, None)
    try:
        tri = _triangles(pts[:, :2])
    except Exception:  # (too few points, or all in a line)
        return []
    out = {}
    for h in g.here(pts[:, :2]):
        col = h.column
        if dug[h.index].max() <= 0:
            continue
        here = np.zeros(len(pts), bool)
        here[h.index] = True
        keep = here[tri].all(axis=1)
        if not keep.any():
            continue
        own = [b for b in h.bands() if b[2] is not None]  # (the last one's bottom is where the survey ends: no line)
        levels = [("horizon", f"Bottom of {name}", bottom) for _top, bottom, _hz, name in own[:-1]]
        if np.isfinite(h.water).any():
            levels.append(("water", "Water table (seasonal high)", h.water))
        if np.isfinite(h.rock).any():
            levels.append(("rock", col.rock_kind or "Restrictive layer", h.rock))
        for kind, name, depth in levels:
            past = np.full(len(pts), -1.0)  # how far below that depth each point was dug (0: on it)
            past[h.index] = dug[h.index] - depth
            if not (past[h.index] > 0).any():
                continue
            lines = level_lines(np.column_stack([pts[:, :2], past]), tri[keep], 0.0)
            if not shapely.is_empty(lines):
                key = (kind, name)
                out[key] = lines if key not in out else shapely.union(out[key], lines)
    return [{"name": name, "kind": kind, "lines": lines} for (kind, name), lines in sorted(out.items())]


def level_lines(pts, tris, level: float):
    """Where a surface of triangles (points (n, 3), triangles (m, 3)) is at a height: its lines
    (a shapely geometry, merged where they join)."""
    z = pts[:, 2][tris] - level  # (m, 3)
    segs = []
    for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):  # the corner on one side, the other two on the other
        alone = (z[:, a] > 0) != (z[:, b] > 0)
        alone &= (z[:, a] > 0) != (z[:, c] > 0)
        if not alone.any():
            continue
        pa, pb, pc = pts[tris[alone, a], :2], pts[tris[alone, b], :2], pts[tris[alone, c], :2]
        za, zb, zc = z[alone, a], z[alone, b], z[alone, c]
        with np.errstate(divide="ignore", invalid="ignore"):
            tb, tc = za / (za - zb), za / (za - zc)
        segs.append(np.stack([pa + (pb - pa) * tb[:, None], pa + (pc - pa) * tc[:, None]], axis=1))
    if not segs:
        return shapely.LineString()
    segs = np.concatenate(segs)
    segs = segs[np.isfinite(segs).all(axis=(1, 2))]
    segs = segs[np.hypot(*(segs[:, 0] - segs[:, 1]).T) > 1e-9]
    if not len(segs):
        return shapely.LineString()
    return shapely.line_merge(shapely.multilinestrings(np.round(segs, 4)))


def _levels_at(g: Ground, xy) -> list:
    """For each point, [(kind, depth)]: the bottoms of its horizons (but the last), bedrock or a
    restrictive layer, and the water table, as deep as each is there."""
    out = [[] for _ in range(len(xy))]
    for h in g.here(xy):
        bands = [b for b in h.bands() if b[2] is not None]
        for k, i in enumerate(h.index):
            lv = [("SoilCrossing", float(b[1][k])) for b in bands[:-1]]
            if np.isfinite(h.rock[k]):
                lv.append(("SoilCrossing", float(h.rock[k])))
            if np.isfinite(h.water[k]):
                lv.append(("WaterTable", float(h.water[k])))
            out[i] = lv
    return out


def rail_marks(project, g: Ground, line, z_ground, tick: float | None = None) -> dict:
    """Where a previewed rail (points (n, 3) local) passes a horizon's bottom, rock or the water
    table on its way down: {"SoilCrossing": [short (2, 3) pieces of the rail], "WaterTable": […]},
    each piece a mark on the rail there. z_ground: the surveyed ground under its points."""
    line = np.asarray(line, float)
    out = {"SoilCrossing": [], "WaterTable": []}
    if len(line) < 2 or not g:
        return out
    tick = tick if tick is not None else 1.5 * _ft(project)
    dug = np.asarray(z_ground, float) - line[:, 2]
    levels = _levels_at(g, line[:, :2])
    for k in range(len(line) - 1):
        if not (np.isfinite(dug[k]) and np.isfinite(dug[k + 1])):
            continue
        step = line[k + 1] - line[k]
        n = float(np.hypot(*step[:2]))
        for kind, depth in levels[k]:
            lo, hi = sorted((dug[k], dug[k + 1]))
            if lo < depth <= hi and n > 1e-9:
                t = (depth - dug[k]) / (dug[k + 1] - dug[k])
                at = line[k] + step * t
                half = step / n * tick / 2.0
                out[kind].append(np.array([at - half, at + half]))
    return out


def side_crossings(project, g: Ground, base, top, z_base_ground, z_top_ground) -> dict:
    """Where a previewed operation's side slopes pass a horizon's bottom, bedrock or the water
    table: {"SoilCrossing": [(n, 3) lines], "WaterTable": […]}. base, top: the foot and the head of
    the slope at matching places round the operation ((n, 3) each: the base edge and the daylight
    line); z_*_ground: the surveyed ground under them. The slope is taken as straight between the two."""
    base, top = np.asarray(base, float), np.asarray(top, float)
    out = {"SoilCrossing": [], "WaterTable": []}
    if len(base) != len(top) or len(base) < 2 or not g:
        return out
    d_base = np.asarray(z_base_ground, float) - base[:, 2]
    d_top = np.asarray(z_top_ground, float) - top[:, 2]
    levels = _levels_at(g, base[:, :2])
    runs = {}  # (kind, which level of its column) -> points with NaN where the slope doesn't reach it
    for k in range(len(base)):
        if not (np.isfinite(d_base[k]) and np.isfinite(d_top[k])) or d_base[k] <= d_top[k]:
            continue
        for nth, (kind, depth) in enumerate(levels[k]):
            if d_top[k] < depth < d_base[k]:
                t = (d_base[k] - depth) / (d_base[k] - d_top[k])
                pts = runs.setdefault((kind, nth), np.full((len(base), 3), np.nan))
                pts[k] = base[k] + (top[k] - base[k]) * t
    for (kind, _nth), pts in runs.items():
        ok = np.isfinite(pts[:, 0])
        start = None
        for k in range(len(pts) + 1):
            if k < len(pts) and ok[k]:
                start = k if start is None else start
            elif start is not None:
                if k - start >= 2:
                    out[kind].append(pts[start:k].copy())
                start = None
    return out


def _triangles(xy) -> np.ndarray:
    """The triangles between points ((m, 3) of their places in xy). Each corner is found among the points all
    at once (0.37, Fen 261208: "when I turn on lines where grading crosses, it takes quite a while": half a
    million triangles were looked up corner by corner, 8 s a time on his terrain)."""
    xy = np.asarray(xy, float)
    tris = shapely.delaunay_triangles(shapely.multipoints(xy))
    c = shapely.get_coordinates(shapely.get_parts(tris)).reshape(-1, 4, 2)[:, :3].reshape(-1, 2)
    if not len(c):
        return np.zeros((0, 3), int)
    key = np.round(xy, 6)
    key = key[:, 0] + 1j * key[:, 1]  # (complex numbers sort by x, then y: one number a point)
    order = np.argsort(key)
    want = np.round(c, 6)
    want = want[:, 0] + 1j * want[:, 1]
    at = np.clip(np.searchsorted(key[order], want), 0, len(key) - 1)
    if not np.array_equal(key[order][at], want):
        raise ValueError("a triangle's corner is not one of the points")
    return order[at].reshape(-1, 3).astype(int)


# ---------------------------------------------------------------------------- the skirt


def site_extent(project, sid="base"):
    """Everywhere the project has terrain (a shapely geometry, local): its graded tiles and the
    coarser ground round them out to the DEM's edge, each as far as its own points reach (Fen
    261205: the soils were brought in over the project area only, "smaller than the dem")."""
    from . import terrain, zones

    els = list(terrain.terrain_view(project, sid, "FINISHED").values()) + list(zones.zone_surfaces(project).values())
    boxes = []
    for el in els:
        pts = terrain.read_surface(el).points
        if len(pts):
            boxes.append(shapely.box(*pts[:, :2].min(axis=0), *pts[:, :2].max(axis=0)))
    if not boxes:
        return None
    ft = _ft(project)
    return shapely.union_all(boxes).buffer(0.5 * ft).buffer(-0.5 * ft)  # (hairline gaps between tiles closed)


THIN_FT = 1.0  # the plain earth drawn where no soil is known, so a cut still has a face


FILL_RGB = (223 / 255.0, 194 / 255.0, 125 / 255.0)  # fill placed on the ground (cutfill_colours.FILL_LIGHT)


def bottom_depth(project, g, xy) -> np.ndarray:
    """How deep what is known goes under each point (Ground.here's `end`); THIN_FT where no soil is
    known."""
    xy = np.atleast_2d(np.asarray(xy, float))[:, :2]
    out = np.full(len(xy), THIN_FT * _ft(project))
    for h in g.here(xy) if g else []:
        out[h.index] = np.maximum(h.end, 0.0)
    return out


def skirt(project, g, xy, z_ground, z_now=None, earth=None) -> dict:
    """The layer cake seen from the side along a line of points (the terrain's edge, a section
    line): {"quads": [(points (4, 3), rgb, name)], "water": [(a (3,), b (3,))], "bottom": z (n,)}:
    for each step of the line and each horizon under it, a wall panel; the wall **ends where what
    is known ends** (Fen 261205: no block down to a floor): the deepest horizon, or a little into
    bedrock where there is bedrock; a thin band of plain earth where no soil is known. "bottom" is
    the height of the wall's foot at each point (a cap closes the ground there). z_now: the ground
    as graded (panels start there where it is lower). Depths are blended between soil units. earth: how deep the
    plain earth goes where no soil is known (0.33: with Soils off, the ground is still closed this deep)."""
    xy = np.atleast_2d(np.asarray(xy, float))
    zg = np.asarray(z_ground, float)
    n = len(xy)
    top_now = zg if z_now is None else np.fmin(zg, np.asarray(z_now, float))
    per = [[] for _ in range(n)]  # for each point: [(top depth, bottom depth, rgb, name)]
    water = np.full(n, np.nan)
    for h in g.here(xy) if g else []:
        # (0.50: each band's color looked up once for the soil, not once for every point of the wall: on Site
        # A that was 113,000 lookups, each reading the project's colors again)
        bands = [(t, b, colour(project, name, ROCK_RGB) if hz is None else horizon_rgb(project, hz), name)
                 for t, b, hz, name in h.bands()]  # fmt: skip
        for k, i in enumerate(h.index):
            per[i] = [(float(t[k]), float(b[k]), rgb, name)
                      for t, b, rgb, name in bands if np.isfinite(t[k]) and np.isfinite(b[k])]  # fmt: skip
        water[h.index] = h.water
    thin = THIN_FT * _ft(project) if earth is None else float(earth)
    plain = NO_SURVEY if g else "Earth"
    plain_rgb = colour(project, NO_SURVEY, NO_SURVEY_RGB) if g else colour(project, "Earth", DEEP_RGB)
    for i in range(n):
        if not per[i]:
            per[i] = [(0.0, thin, plain_rgb, plain)]
    bottom = np.array([zg[i] - per[i][-1][1] for i in range(n)])
    quads, lines = [], []
    for k in range(n - 1):
        if not (np.isfinite(zg[k]) and np.isfinite(zg[k + 1])):
            continue
        a, b = per[k], per[k + 1]
        same = len(a) == len(b) and all(x[3] == y[3] for x, y in zip(a, b, strict=True))
        if not same:  # a step from one soil to another (or to none): each takes this step whole
            b = a
        for (ta, ba, rgb, name), (tb, bb, _rgb, _name) in zip(a, b, strict=True):
            za, zb = min(zg[k] - ta, top_now[k]), min(zg[k + 1] - tb, top_now[k + 1])
            # 0.33 (Fen 261206, Site B: planes above the cut ground): a band graded partly away is held under
            # the ground at both ends (its foot too), never pinned at its own depth above a deeper cut
            ya, yb = min(zg[k] - ba, top_now[k]), min(zg[k + 1] - bb, top_now[k + 1])
            if za <= ya + 1e-6 and zb <= yb + 1e-6:
                continue  # (graded away here)
            quads.append((np.array([[*xy[k], za], [*xy[k + 1], zb], [*xy[k + 1], yb],
                                    [*xy[k], ya]]), rgb, name))  # fmt: skip
        if z_now is not None:  # fill placed on the surveyed ground: the wall goes up to the graded ground
            na, nb = float(np.asarray(z_now, float)[k]), float(np.asarray(z_now, float)[k + 1])
            if np.isfinite(na) and np.isfinite(nb) and (na > zg[k] + 1e-6 or nb > zg[k + 1] + 1e-6):
                # 0.52 (Fen 261212; Site A, the ground cut by a work area or a section: open edges, slits,
                # points above the terrain): its top is the graded ground and its bottom the lower of that and
                # the surveyed ground, at each end. Where the step STARTS IN A CUT the band is a wedge from the
                # graded ground; it was drawn from the surveyed ground there, above the terrain, and its lower
                # edge was not the upper edge of the band under it (which starts at the graded ground).
                quads.append((np.array([[*xy[k], na], [*xy[k + 1], nb],
                                        [*xy[k + 1], min(nb, zg[k + 1])], [*xy[k], min(na, zg[k])]]),
                              colour(project, "Fill", FILL_RGB), "Fill"))  # fmt: skip
        wa, wb = water[k], water[k + 1] if np.isfinite(water[k + 1]) else water[k]
        if np.isfinite(wa) and zg[k] - wa > bottom[k]:
            lines.append((np.array([*xy[k], zg[k] - wa]), np.array([*xy[k + 1], zg[k + 1] - wb])))
    return {"quads": quads, "water": lines, "bottom": bottom}


def _register_kinds():
    from . import kinds

    @kinds.register
    class SoilUnit(kinds.ElementKind):
        """A soil map unit over the site: its outline and, aggregated under it, its horizons."""

        key = UNIT
        label = "Soil unit"
        ifc_class = "IfcGeomodel"
        pset = PSET
        carries_forward = True

    @kinds.register
    class TestPit(kinds.ElementKind):
        """A test pit dug on site: its own horizons, which replace the survey's round it."""

        key = PIT
        label = "Test pit"
        ifc_class = "IfcBorehole"
        pset = PIT_PSET
        carries_forward = True


_register_kinds()
