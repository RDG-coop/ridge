"""Section views (0.26, Fen 261204: "Ive been wanting a cross section tool"; Civil 3D: a sample
line and its section view).

A **section line** is drawn across the site: a straight line with a **facing** (the side of the line
the section looks toward, "left" or "right" of its direction) and a **depth** (how far beyond the
line is shown: the plants and objects within it stand behind the cut; 0: everything beyond).
Only the line and those settings are stored, as an IfcAnnotation with Ridge_Section; everything a
section shows is worked out from the model each time (principle 9), so it is always the design as
it is now:

* `cut`: along the line, the ending terrain and the terrain it is measured against, the hardscape
  it crosses with its layers, the ground treated round plants, and the plants within its depth.
* `page`: that as a drawing (a PDF page, both apps).
* `planes` and `camera`: the cutting plane and the back plane, and where an orthographic camera
  stands to look square at the cut (Blender: the live clipped view and the section camera).

Other things lying under the ground are drawn through `Cut.strata` (0.27: the soil's horizons and
the water table)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import ifcopenshell.api
import numpy as np
import shapely

from .project import Chunk
from .pset_cache import cached_pset

KIND = "SectionView"
PSET = "Ridge_Section"
LEFT, RIGHT = "left", "right"
FACINGS = ((LEFT, "Left of the line"), (RIGHT, "Right of the line"))
# against: the terrain drawn dashed (ridge_core.compare's ids; "" = the one Show cut and fill uses)
NOT_SHOWN = "none"  # against: no cut and fill, the ending terrain alone (0.29, Fen 261205: the default)
# scale: project units (feet) to an inch on the 17 x 11 sheet, 0 = fitted to it; scale_bar: drawn or not;
# trees: "profile" (each species' outline) or "textured" (0.29, 0.30)
SCALES = (0.0, 5.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 100.0, 200.0)
TREES = (("profile", "Profile"), ("textured", "Textured"))
DEFAULTS = {"facing": LEFT, "depth": 30.0, "exaggeration": 1.0, "against": NOT_SHOWN, "scale": 0.0,
            "scale_bar": True, "trees": "profile",
            "paper": "ANSI B",  # (0.105.54: the sheet its drawing is made on, `svgpage.PAPERS`)
            # 0.34 (Fen 261207): the line's height in the 3D view above the highest ground under it ("so that I can
            # get it up and out of the way"), and a scale bar beside the cut ("default to 0-50-100-500 feet")
            "line_height": 0.5, "view_bar": True, "view_bar_marks": "0, 25, 50, 100",
            # 0.96.0 (Fen 261219: "like plans, have a "show the rest" option with an opacity"): Blender's view
            "ghost": False, "ghost_opacity": 20.0, "ghost_depth": 50.0}  # fmt: skip


def bar_marks(text) -> list:
    """The view's scale bar's marks from "0, 25, 50, 100": numbers, in order, from 0; [] if none can be read."""
    out = []
    for part in str(text or "").replace(";", ",").split(","):
        try:
            x = float(part.strip())
        except ValueError:
            continue
        if x >= 0:
            out.append(x)
    out = sorted(set(out))
    if out and out[0] > 0:
        out.insert(0, 0.0)
    return out if len(out) >= 2 else []


PX_PER_INCH = 96.0  # (report's sheet: 17 x 11 in at 96 px per inch)
FAR = 1.0e5  # "everything beyond the line" as a distance


class SectionError(ValueError):
    """Something a person can fix (a line with no length, a line off the terrain …)."""


class SectionLine:
    """One section line as stored in the IFC."""

    def __init__(self, project, el):
        self.project = project
        self.el = el

    @classmethod
    def create(cls, project, name, a, b, **params):
        """a, b: (x, y) local, the line's two ends."""
        m = project.model
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
        el.PredefinedType = "USERDEFINED"
        el.ObjectType = "Ridge section line"
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        project.assign_chunk(el, Chunk.TERRAIN)
        s = cls(project, el)
        s.set_params(dict(DEFAULTS, **params))
        s.set_line(a, b)
        return s

    @classmethod
    def all(cls, project) -> list:
        out = []
        for el in project.model.by_type("IfcAnnotation"):
            p = cached_pset(el, PSET)
            if p and p.get("RidgeKind") == KIND:
                out.append(cls(project, el))
        return out

    @classmethod
    def get(cls, project, guid):
        return cls(project, project.model.by_guid(guid))

    @property
    def guid(self) -> str:
        return self.el.GlobalId

    @property
    def name(self) -> str:
        return self.el.Name or "Section"

    def rename(self, name: str) -> bool:
        name = (name or "").strip()
        if not name or name == self.el.Name:
            return False
        self.el.Name = name
        return True

    @property
    def params(self) -> dict:
        p = cached_pset(self.el, PSET) or {}
        return dict(DEFAULTS, **json.loads(p.get("Params") or "{}"))

    def set_params(self, prm: dict):
        self.project._set_pset(self.el, PSET, {"RidgeKind": KIND, "Params": json.dumps(prm)})

    def set_param(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if key == "facing" and value not in (LEFT, RIGHT):
            raise SectionError("A section faces the left or the right of its line")
        if key == "depth":
            value = max(float(value), 0.0)
        if key == "exaggeration":
            value = min(max(float(value), 0.1), 20.0)
        if key == "scale":
            value = max(float(value or 0.0), 0.0)
        if key in ("scale_bar", "view_bar", "ghost"):
            value = bool(value)
        if key == "ghost_opacity":
            value = min(max(float(value), 0.0), 100.0)
        if key == "ghost_depth":  # (0.98.0: how far beyond the line the rest is drawn, project units)
            value = max(float(value), 0.0)
        if key == "line_height":
            value = float(value)
        if key == "view_bar_marks":
            if not bar_marks(value):
                raise SectionError("The scale bar's marks are numbers, such as 0, 25, 50, 100")
            value = ", ".join(f"{x:g}" for x in bar_marks(value))
        if key == "paper":
            from . import svgpage

            if value not in [n for n, _w, _h in svgpage.PAPERS]:
                raise SectionError("The paper is one of " + ", ".join(n for n, _w, _h in svgpage.PAPERS))
        if key == "trees" and value not in dict(TREES):
            raise SectionError("Trees are drawn as a profile or textured")
        prm = self.params
        prm[key] = value
        self.set_params(prm)

    def flip(self) -> str:
        new = RIGHT if self.params["facing"] == LEFT else LEFT
        self.set_param("facing", new)
        return new

    def remove(self):
        ifcopenshell.api.run("root.remove_product", self.project.model, product=self.el)

    # --- the line: an Axis, 2D, local coordinates. 0.31 (Fen 261205: "can a line be not totally straight,
    # ie. have angles in it?"): any number of points; its stations run along it, bends and all, and the
    # drawing unfolds it (a mark at each bend). A straight line is the two-point case.

    def set_line(self, a, b=None):
        """The line: its points ((n, 2) local), or its two ends a and b."""
        pts = np.asarray(a, float) if b is None else np.array([np.asarray(a, float)[:2], np.asarray(b, float)[:2]])
        pts = np.round(np.atleast_2d(pts)[:, :2], 3)
        keep = [0] + [k for k in range(1, len(pts)) if float(np.hypot(*(pts[k] - pts[k - 1]))) >= 0.01]
        pts = pts[keep]
        if len(pts) < 2:
            raise SectionError("A section line needs two different ends")
        m = self.project.model
        pl = m.createIfcCartesianPointList2D(pts.tolist())
        rep = m.createIfcShapeRepresentation(
            self.project.context("Axis"), "Axis", "Curve2D", [m.createIfcIndexedPolyCurve(pl, None, False)]
        )
        from .tin import _set_rep

        _set_rep(self.project, self.el, [rep])

    @property
    def points(self) -> np.ndarray:
        """The line's points, (n, 2) local: its start, any bends, its end."""
        for rep in self.el.Representation.Representations if self.el.Representation else []:
            if rep.RepresentationIdentifier == "Axis":
                return np.array(rep.Items[0].Points.CoordList, float)[:, :2]
        raise SectionError(f"“{self.name}” has no line")

    @property
    def ends(self) -> tuple:
        xy = self.points
        return xy[0], xy[-1]

    @property
    def line(self):
        return shapely.LineString(self.points)

    @property
    def length(self) -> float:
        xy = self.points
        return float(np.hypot(*np.diff(xy, axis=0).T).sum())

    @property
    def bends(self) -> list:
        """The stations of the line's bends (none on a straight line)."""
        xy = self.points
        return [float(x) for x in np.cumsum(np.hypot(*np.diff(xy, axis=0).T))[:-1]]

    def segments(self) -> list:
        """[(start, end, along, look, station at its start)] a straight piece of the line."""
        xy, out, st = self.points, [], 0.0
        side = 1.0 if self.params["facing"] == LEFT else -1.0
        for p, q in zip(xy[:-1], xy[1:], strict=True):
            n = float(np.hypot(*(q - p)))
            u = (q - p) / n
            out.append((p, q, u, side * np.array([-u[1], u[0]]), st))
            st += n
        return out

    def frame(self) -> tuple:
        """(a, along, look): the line's start, the unit vector from its start to its end, and the unit
        vector the section looks along (level, square to that, toward the side it faces). For a bent
        line, the straight line between its ends: where its camera looks from."""
        a, b = self.ends
        u = (b - a) / np.hypot(*(b - a))
        left = np.array([-u[1], u[0]])
        return a, u, left if self.params["facing"] == LEFT else -left

    @property
    def reach(self) -> float:
        """How far beyond the line is shown (FAR when the depth is 0: everything)."""
        d = float(self.params["depth"])
        return d if d > 0 else FAR

    def band(self):
        """The ground shown beyond the line: from the line as far as its depth, on the side it faces
        (mitred at its bends)."""
        r = self.reach if self.params["facing"] == LEFT else -self.reach
        return shapely.buffer(self.line, r, single_sided=True, join_style="mitre", mitre_limit=10.0)

    def planes(self) -> list:
        """[(nx, ny, nz, d)] in local coordinates: what is kept has nx·x + ny·y + nz·z + d >= 0 for
        each. The cutting plane (everything on the viewer's side goes), then, with a depth, the
        back plane. A bent line's are the straight line's between its ends (the quick draft cut)."""
        a, _u, look = self.frame()
        out = [(float(look[0]), float(look[1]), 0.0, -float(look @ a))]
        if float(self.params["depth"]) > 0:
            out.append((-float(look[0]), -float(look[1]), 0.0, float(look @ a) + float(self.params["depth"])))
        return out

    def camera(self, z_low: float, z_high: float) -> dict:
        """Where an orthographic camera stands to look square at the cut: {"at": (x, y, z) local,
        on the line's middle; "look": (x, y, 0); "width": what it must take in; "near", "far"}."""
        a, u, look = self.frame()
        b = self.ends[1]
        chord = float(np.hypot(*(b - a)))
        mid = a + u * chord / 2.0
        tall = max(z_high - z_low, 1.0)
        return {
            "at": (float(mid[0]), float(mid[1]), float((z_low + z_high) / 2.0)),
            "look": (float(look[0]), float(look[1]), 0.0),
            "width": float(max(chord, tall) * 1.08),
            "near": 0.0,
            "far": float(self.reach),
        }

    def locate(self, xy) -> tuple:
        """(station along the line, distance beyond it: negative on the viewer's side) of points. On a
        bent line, measured from the piece each point is nearest."""
        pts = np.atleast_2d(np.asarray(xy, float))[:, :2]
        best = np.full(len(pts), np.inf)
        st = np.zeros(len(pts))
        beyond = np.zeros(len(pts))
        segs = self.segments()
        for k, (p, q, u, look, s0) in enumerate(segs):
            n = float(np.hypot(*(q - p)))
            d = pts - p
            t = d @ u
            lo = -np.inf if k == 0 else 0.0  # (beyond the first and last pieces' ends: measured on along them)
            hi = np.inf if k == len(segs) - 1 else n
            tc = np.clip(t, lo, hi)
            foot = p + np.outer(tc, u)
            dist = np.hypot(*(pts - foot).T)
            near = dist < best - 1e-12
            best = np.where(near, dist, best)
            st = np.where(near, s0 + t, st)
            beyond = np.where(near, d @ look, beyond)
        return st, beyond

    def at(self, stations) -> np.ndarray:
        """The points of the line at stations along it, (n, 2)."""
        xy = self.points
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
        st = np.asarray(stations, float)
        return np.column_stack([np.interp(st, cum, xy[:, 0]), np.interp(st, cum, xy[:, 1])])


# ---------------------------------------------------------------------------- what a section shows


@dataclass
class Cut:
    """A section worked out: everything by station along the line (project units)."""

    section: SectionLine
    d: np.ndarray  # stations along the line
    z: np.ndarray  # the ending terrain there (NaN off the terrain)
    z_before: np.ndarray | None  # the terrain it is measured against, or None
    before_name: str = ""
    hardscape: list = field(default_factory=list)  # [{"name", "d0", "d1", "layers": [(material, in, rgb)]}]
    ground: list = field(default_factory=list)  # the same, for the ground treated round plants
    plants: list = field(default_factory=list)  # [{"d", "z", "height", "spread", "name", "type", "behind"}]
    strata: list = field(default_factory=list)  # [{"name", "top": z array, "bottom": z array, "rgb"}] in the ground
    lines: list = field(default_factory=list)  # [{"name", "z": z array, "colour", "dash"}] (0.27: the water table)
    notes: list = field(default_factory=list)
    bends: list = field(default_factory=list)  # stations of the line's bends (0.31): marked on the drawing
    buildings: list = field(default_factory=list)  # (0.105.55) what it sees and cuts of each: `_buildings`

    def z_range(self) -> tuple:
        zs = [self.z[np.isfinite(self.z)]]
        if self.z_before is not None:
            zs.append(self.z_before[np.isfinite(self.z_before)])
        for s in self.strata:  # (rock runs down without end: the sheet shows a little of it, not all)
            low = s["top"] - 1.0 if s.get("rock") else s["bottom"]
            zs.append(low[np.isfinite(low)])
        zs += [ln["z"][np.isfinite(ln["z"])] for ln in self.lines]
        zs = np.concatenate(zs) if zs else np.array([])
        if not len(zs):
            raise SectionError(f"“{self.section.name}” doesn't cross the terrain")
        top = float(zs.max())
        if self.plants:
            top = max(top, max(p["z"] + p["height"] for p in self.plants))
        for b in self.buildings:  # (0.105.55: its roofs are on the sheet too)
            tops = [r[:, 1].max() for r in b["seen"]] + [max(a[1], c[1]) for a, c in b["cut"]]
            top = float(max([top, *tops]))
        return float(zs.min()), top

    def areas(self) -> tuple:
        """(cut, fill) areas of the section between the two terrains (project units squared)."""
        if self.z_before is None:
            return 0.0, 0.0
        ok = np.isfinite(self.z) & np.isfinite(self.z_before)
        if ok.sum() < 2:
            return 0.0, 0.0
        dz = np.where(ok, self.z - self.z_before, 0.0)
        step = np.gradient(self.d)
        return float((np.clip(-dz, 0, None) * step).sum()), float((np.clip(dz, 0, None) * step).sum())


def _spans(line, geom, origin_along) -> list:
    """[(d0, d1)] where a line crosses a shape, as stations."""
    hit = shapely.intersection(line, geom)
    out = []
    for part in shapely.get_parts(hit):
        if part.geom_type != "LineString" or part.length <= 0:
            continue
        ds = sorted(float(origin_along(c)) for c in (part.coords[0], part.coords[-1]))
        out.append((ds[0], ds[1]))
    return sorted(out)


def cut(project, sid, sec: SectionLine, grid=None, life=None, samples: int = 600, hidden=frozenset()) -> Cut:
    """The section as it is now. grid: the DEM reader (ridge_core.survey.SurveyGrid) for the
    terrain it is measured against (None: the ending terrain alone). life: {plant GlobalId:
    plantlife.at} when the timeline is on (else each plant at its mature size). hidden: GlobalIds
    of plants and hardscape switched off in the view."""
    from . import assemblies, compare, hardscape, plantlife, plantmodels, plants, states
    from .sampling import GradeSampler

    n = int(min(max(sec.length / 0.5, 50), samples))
    d = np.unique(np.concatenate([np.linspace(0.0, sec.length, n + 1), sec.bends]))  # (each bend exactly)
    xy = sec.at(d)
    grade = GradeSampler(project, sid)
    z = np.asarray(grade.sample(xy), float)
    if not np.isfinite(z).any():
        raise SectionError(f"“{sec.name}” doesn't cross the terrain: draw it over the site")
    out = Cut(sec, d, z, None, bends=sec.bends)
    if grid is not None and sec.params["against"] != NOT_SHOWN:
        against = compare.resolve(project, sid, sec.params["against"])
        try:
            out.z_before = np.asarray(compare.sampler(project, sid, against, grid).sample(xy), float)
            out.before_name = compare.label(project, sid, against)
        except Exception as e:  # (said on the drawing: the section is still worth having)
            out.notes.append(f"The terrain it is measured against could not be read: {e}")
    line = sec.line

    def along(c):
        return float(shapely.line_locate_point(line, shapely.Point(np.asarray(c, float)[:2])))

    for el, outline in hardscape.footprints(project, sid, grade):
        if el.GlobalId in hidden:
            continue
        rows = assemblies.section_rows(project, assemblies.layers_of(project, el))
        for d0, d1 in _spans(line, outline, along):
            out.hardscape.append({"name": el.Name or hardscape.tag_of(el), "d0": d0, "d1": d1, "layers": rows})
    for name, g in assemblies.ground_rings(project, sid).items():
        rows = assemblies.section_rows(project, assemblies.find(project, name, assemblies.PLANTING))
        for d0, d1 in _spans(line, g, along):
            out.ground.append({"name": name, "d0": d0, "d1": d1, "layers": rows})
    reach = sec.reach
    for t in plants.species_types(project).values():
        els = [el for el in plants.plants_of(project, t, sid) if el.GlobalId not in hidden]
        if not els:
            continue
        pts = np.array([states.position(project, el, sid) for el in els], float)
        st, behind = sec.locate(pts[:, :2])
        mature = None
        forest = plants.is_forest(t)
        for k, el in enumerate(els):
            if not (0.0 <= st[k] <= sec.length and 0.0 <= behind[k] <= reach):
                continue
            turn = int(abs(pts[k, 0] * 7 + pts[k, 1] * 13))  # (which way a stand-in is turned: by where it stands)
            now = (life or {}).get(el.GlobalId)
            if now is not None:
                if now.get("dead"):
                    continue
                h, w = float(now["height"]), float(now["spread"])
            else:
                if mature is None:
                    mature = (float(plantlife.value(project, t, "MatureHeight")[0]),
                              float(plantlife.value(project, t, "MatureSpread")[0]))  # fmt: skip
                h, w = mature
            # 0.105.55 (Fen 261224: trees "assigned a model and working properly in my 3d view" drawn as stand-ins:
            # 690 of them a Forest's): a Forest's tree is drawn as the one of its species the view draws it as
            # (`plants.forest_pick`), with that species' outline. The Forest itself has no model.
            as_ = (plants.forest_pick(project, t, el.GlobalId) or t) if forest else t
            kind = plants.plant_type(as_)
            out.plants.append({"d": float(st[k]), "z": float(pts[k, 2]), "height": h, "spread": w,
                               "name": as_.Name or "", "type": kind,
                               "behind": float(behind[k]),
                               "profile": plantmodels.profile_for(as_, kind, h, w, turn)})  # fmt: skip
    out.plants.sort(key=lambda p: -p["behind"])  # (the farthest drawn first, the nearest over them)
    try:
        out.buildings = _buildings(project, sid, sec, hidden)
    except Exception as e:  # (said on the drawing: the section is still worth having)
        from . import log

        log.caught(e, "the buildings of a section")
        out.notes.append(f"The buildings could not be drawn: {e}")
    return out


def _buildings(project, sid, sec, hidden=()) -> list:
    """The buildings a section sees and cuts (0.105.55, Fen 261224: "the building doesnt show up at all"): each
    as {"name", "behind" (how far beyond the line its nearest part is), "seen": [outlines (n, 2) of (station,
    height)] of what stands beyond the line within its depth, "cut": [segments ((s0, z0), (s1, z1))] where the
    line passes through it}. From the parts' own shapes as this iteration has them (`fromscan.shapes`), every face
    laid onto the section's plane; a bent line is unfolded as the plants are (`SectionLine.locate`)."""
    from . import fromscan, structures

    out = []
    reach, length = sec.reach, sec.length
    frame = shapely.box(0.0, -1e7, length, 1e7)
    for b in structures.buildings(project, sid):
        if b.GlobalId in hidden:
            continue
        seen, cut, nearest = [], [], np.inf
        for part in fromscan.shapes(project, b, sid):
            if part.get("kind") == "opening" or not len(part["verts"]):
                continue
            v = np.asarray(part["verts"], float)
            st, beyond = sec.locate(v[:, :2])
            for f in part["faces"]:
                idx = [int(i) for i in f]
                if len(idx) < 3:
                    continue
                s, z, d = st[idx], v[idx, 2], beyond[idx]
                if d.max() < 0.0 or d.min() > reach or s.max() < 0.0 or s.min() > length:
                    continue  # (all of it on the viewer's side, past its depth, or off the line's ends)
                if d.min() < 0.0 < d.max():  # the line passes through this face: where it does
                    hits = []
                    for a in range(len(idx)):
                        c = (a + 1) % len(idx)
                        if (d[a] < 0.0) != (d[c] < 0.0):
                            t = d[a] / (d[a] - d[c])
                            hits.append((float(s[a] + t * (s[c] - s[a])), float(z[a] + t * (z[c] - z[a]))))
                    if len(hits) >= 2 and hits[0] != hits[1]:
                        cut.append((hits[0], hits[1]))
                if d.max() >= 0.0:  # what of it stands beyond the line: seen
                    face = shapely.Polygon(np.column_stack([s, z]))
                    if face.is_valid and face.area > 1e-6:
                        seen.append(face)
                        nearest = min(nearest, float(max(d.min(), 0.0)))
        if not seen and not cut:
            continue
        outline = shapely.union_all(seen).intersection(frame) if seen else shapely.Polygon()
        rings = [np.asarray(g.exterior.coords, float) for g in shapely.get_parts(outline)
                 if g.geom_type == "Polygon" and g.area > 1e-6]  # fmt: skip
        cut = [sg for sg in cut if max(sg[0][0], sg[1][0]) >= 0.0 and min(sg[0][0], sg[1][0]) <= length]
        out.append({"name": b.Name or "", "behind": 0.0 if not np.isfinite(nearest) else nearest, "seen": rings,
                    "cut": cut})  # fmt: skip
    out.sort(key=lambda b: -b["behind"])  # (the farthest first, as the plants are)
    return out


# ---------------------------------------------------------------------------- the drawing


def _nice(span: float, most: int = 10) -> float:
    """A round step (1, 2, 5 × 10ⁿ) that splits span into at most `most` parts."""
    raw = max(span, 1e-9) / most
    mag = 10 ** np.floor(np.log10(raw))
    return float(next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw))


def _hex(rgb) -> str:
    return "#" + "".join(f"{round(min(max(float(v), 0.0), 1.0) * 255):02x}" for v in rgb[:3])


def page(project, c: Cut, subtitle: str = "", unit: str = "ft"):
    """The section as one drawing (ridge_core.svgpage.SvgPage: an SVG, and a PDF with pdf_of)."""
    from . import svgpage
    from .svgpage import FAINT, GREY, INK, MARGIN

    sec = c.section
    prm = sec.params
    paper = prm.get("paper") or svgpage.PAPER
    W, H = svgpage.paper_px(paper)  # noqa: N806 (0.105.54: the sheet chosen; it was always 17 x 11 in)
    ex = float(prm["exaggeration"])
    facing = dict(FACINGS)[prm["facing"]].lower()
    deep = f"{prm['depth']:g} {unit} beyond it" if float(prm["depth"]) > 0 else "everything beyond it"
    pg = svgpage.SvgPage(f"Section: {sec.name}", subtitle, size=(W, H))
    zlo, zhi = c.z_range()
    pad = max((zhi - zlo) * 0.08, 1.0)
    zlo, zhi = zlo - pad, zhi + pad
    x0, y0, pw, ph = MARGIN + 70, MARGIN + 70, W - 2 * MARGIN - 90, H - 2 * MARGIN - 190
    hs = pw / max(sec.length, 1e-6)
    scale, scale_note = float(prm.get("scale") or 0.0), ""
    if scale > 0:  # a scale asked for (0.29, Fen 261205): so many units to an inch of the sheet
        want = PX_PER_INCH / scale
        if want <= hs + 1e-9:
            hs = want
        else:
            scale_note = f"too long for the sheet at 1 in = {scale:g} {unit}: fitted to it"
            scale = 0.0
    vs = hs * ex
    if (zhi - zlo) * vs > ph:  # too tall for the sheet at one scale: fitted to it, and said
        vs = ph / (zhi - zlo)
        hs = vs / ex
        if scale > 0:
            scale_note = f"too tall for the sheet at 1 in = {scale:g} {unit}: fitted to it"
            scale = 0.0
    width = sec.length * hs
    left = x0 + (pw - width) / 2.0
    base = y0 + (ph + (zhi - zlo) * vs) / 2.0  # (in the middle of the sheet's height)
    datum = float(project.origin[2])  # (heights are kept from the project's origin: labelled as elevations)

    def X(d):
        return left + d * hs

    def Y(z):
        return base - (z - zlo) * vs

    # the grid: elevations and stations
    zstep = _nice(zhi - zlo, 10)
    for ze in np.arange(np.ceil((zlo + datum) / zstep) * zstep, zhi + datum + 1e-9, zstep):
        pg.line(left, Y(ze - datum), left + width, Y(ze - datum), stroke=FAINT, width=0.6)
        pg.text(left - 6, Y(ze - datum) + 3, f"{ze:g}", size=9, anchor="end", fill=GREY)
    dstep = _nice(sec.length, 12)
    for dd in np.arange(0.0, sec.length + 1e-9, dstep):
        pg.line(X(dd), base, X(dd), base + 5, stroke=GREY, width=0.8)
        pg.text(X(dd), base + 17, svgpage.station(dd), size=9, anchor="middle", fill=GREY)
    pg.text(left - 46, base - (zhi - zlo) * vs / 2, f"Elevation ({unit})", size=10, fill=GREY, rotate=-90,
            anchor="middle")  # fmt: skip
    pg.line(left, base, left + width, base, stroke=GREY, width=0.8)
    for bd in c.bends:  # 0.31: where a bent line turns, a dashed line up the sheet and "Bend" (it is drawn unfolded)
        pg.line(X(bd), base, X(bd), Y(zhi), stroke=GREY, width=0.8, dash="4,3")
        pg.text(X(bd), Y(zhi) - 4, "Bend", size=9, anchor="middle", fill=GREY)

    step = float(np.median(np.diff(c.d))) if len(c.d) > 1 else 1.0
    ok = np.isfinite(c.z)
    under = c.z if c.z_before is None else np.where(np.isfinite(c.z_before), np.fmin(c.z, c.z_before), c.z)

    def strips(top, bottom, colour):
        """Between two lines of heights, a strip a sample (top above bottom only)."""
        good = np.isfinite(top) & np.isfinite(bottom) & (top - bottom > 1e-6)
        for di, t, b in zip(c.d[good], top[good], bottom[good]):
            pg.rect(X(di - step / 2), Y(t), step * hs + 0.4, (t - b) * vs, fill=colour)

    # the earth under the ground (what lies in it, 0.27: the soil's horizons), down to the sheet's foot
    floor = np.full_like(c.z, zlo)
    if c.strata:
        strips(under, floor, "#d9d4cc")  # (what the survey doesn't reach: plain, under the horizons)
        for s in c.strata:  # (each only where it is: NaN elsewhere, kept NaN)
            there = np.isfinite(s["top"]) & np.isfinite(s["bottom"])
            strips(np.where(there, np.fmin(s["top"], under), np.nan),
                   np.where(there, np.fmax(s["bottom"], floor), np.nan), _hex(s["rgb"]))  # fmt: skip
    else:
        strips(under, floor, "#e9e2d6")
    # cut and fill between the two terrains
    if c.z_before is not None:
        strips(c.z, c.z_before, svgpage.FILL_LIGHT)
        strips(c.z_before, c.z, svgpage.CUT_LIGHT)

    # what is built on the ground: hardscape and the treated ground, each layer at its true thickness
    inch = 1.0 / 12.0 if unit == "ft" else 0.0254
    labels = []
    for kind, rows_in in (("ground", c.ground), ("hardscape", c.hardscape)):
        for h in rows_in:
            inside = (c.d >= h["d0"]) & (c.d <= h["d1"]) & ok
            if not inside.any():
                continue
            top = np.where(inside, c.z, np.nan)
            for _m, inches, rgb in h["layers"]:
                bottom = top - inches * inch
                strips(top, bottom, _hex(rgb))
                top = bottom
            if kind == "hardscape":
                labels.append(((h["d0"] + h["d1"]) / 2.0, float(np.nanmax(c.z[inside])), h["name"]))

    # The buildings and the plants beyond the line, the farthest first and palest, each over what stands behind it.
    # 0.105.57 (Fen 261224: "the buildings cut are seethrough, the section should ideally see the back walls of the
    # building, not be transparent and see the trees behind"): one order for both, by how far beyond the line each
    # is nearest. Every building was drawn first, under every plant, so a tree behind a building, or behind the
    # far walls of one the line cuts, showed through it.
    far = max([b["behind"] for b in c.buildings] + [1.0])
    reach = float(prm["depth"]) if float(prm["depth"]) > 0 else max((p["behind"] for p in c.plants), default=1.0)

    def draw_building(b):
        near = 1.0 - min(b["behind"] / far, 1.0)
        for ring in b["seen"]:
            pg.polyline([(X(s), Y(z)) for s, z in ring], stroke=_hex((0.60 - 0.25 * near,) * 3), width=0.7,
                        fill=_hex((0.97 - 0.05 * near,) * 3))  # fmt: skip

    def draw_plant(p):
        near = 1.0 - min(p["behind"] / max(reach, 1e-6), 1.0)
        green = _hex((0.62 - 0.30 * near, 0.74 - 0.22 * near, 0.56 - 0.30 * near))
        cx, foot = X(p["d"]), Y(p["z"])
        ring = p.get("profile")
        if ring is None or len(ring) < 3:
            return
        # 0.30 (Fen 261205): each species' own outline from the side (its model's, kept in the IFC; a plain
        # one for its type until it has a model). Profile: a line drawing; Textured: filled with its green
        pts = [(cx + float(x) * hs, foot - float(z) * vs) for x, z in ring]
        pts.append(pts[0])
        if prm.get("trees", "profile") == "textured":
            pg.polyline(pts, stroke="#4f6b3f", width=0.5, fill=green)
        else:
            pale = _hex((1.0 - 0.10 * near, 1.0 - 0.10 * near, 1.0 - 0.10 * near))
            pg.polyline(pts, stroke=_hex((0.55 - 0.40 * near,) * 3), width=0.5 + 0.5 * near, fill=pale)

    # (at one distance a building is drawn after a plant: a tree at a wall is behind it)
    for _behind, _k, draw, what in sorted(
        [(-b["behind"], 1, draw_building, b) for b in c.buildings]
        + [(-p["behind"], 0, draw_plant, p) for p in c.plants],
        key=lambda q: (q[0], q[1]),
    ):
        draw(what)

    # the two terrains, over everything
    for zz, dash, colour, wd in ((c.z_before, "4,3", GREY, 1.0), (c.z, None, INK, 1.4)):
        if zz is None:
            continue
        run = []
        for di, zi in zip(c.d, zz):
            if np.isfinite(zi):
                run.append((X(di), Y(zi)))
            else:
                pg.polyline(run, stroke=colour, width=wd, dash=dash)
                run = []
        pg.polyline(run, stroke=colour, width=wd, dash=dash)
    # each horizon's top: a fine line where it is still in the ground, dotted where the grading took it away
    for s in c.strata:
        top = s["top"]
        if not np.isfinite(top).any() or np.nanmax(np.abs(top - under)) < 1e-6:
            continue  # (the first horizon's top is the ground itself)
        for kept, colour, wd, dash in ((True, "#b9a58c", 0.5, None), (False, "#6e4a2a", 0.9, "2,3")):
            run = []
            for di, zi, ui in zip(c.d, top, under):
                on = np.isfinite(zi) and ((zi <= ui + 1e-6) if kept else (zi > ui + 1e-6)) and abs(zi - ui) > 1e-6
                if on:
                    run.append((X(di), Y(zi)))
                else:
                    pg.polyline(run, stroke=colour, width=wd, dash=dash)
                    run = []
            pg.polyline(run, stroke=colour, width=wd, dash=dash)
    for b in c.buildings:  # (0.105.55: where the line passes through a building, heavy, over all else; its name)
        for (s0, z0), (s1, z1) in b["cut"]:
            pg.line(X(s0), Y(z0), X(s1), Y(z1), stroke=INK, width=1.8)
        if b["cut"] or b["seen"]:
            xs = [q[0] for sg in b["cut"] for q in sg] + [float(s) for r in b["seen"] for s in r[:, 0]]
            zs = [q[1] for sg in b["cut"] for q in sg] + [float(z) for r in b["seen"] for z in r[:, 1]]
            if b["name"]:
                labels.append(((min(xs) + max(xs)) / 2.0, max(zs), b["name"]))
    for ln in c.lines:  # (0.27: the water table, dotted)
        run = [(X(di), Y(zi)) for di, zi in zip(c.d, ln["z"]) if np.isfinite(zi)]
        pg.polyline(run, stroke=ln["colour"], width=1.2, dash=ln.get("dash"))
    last = -1e9
    for dd, zt, name in sorted(labels):
        if X(dd) - last < 60:
            continue
        pg.text(X(dd), Y(zt) - 8, name, size=9, anchor="middle", halo=True)
        last = X(dd)

    # the key, and what it is
    ky = base + 44
    kx = left
    key = [("line", INK, None, "Ending terrain")]
    if c.z_before is not None:
        key += [("line", GREY, "4,3", c.before_name or "Measured against"), ("box", svgpage.CUT_LIGHT, None, "Cut"),
                ("box", svgpage.FILL_LIGHT, None, "Fill")]  # fmt: skip
    seen = set()
    for h in [*c.hardscape, *c.ground]:
        for m, _i, rgb in h["layers"]:
            if m not in seen:
                seen.add(m)
                key.append(("box", _hex(rgb), None, m))
    for s in c.strata:
        key.append(("box", _hex(s["rgb"]), None, s["name"]))
    for ln in c.lines:
        key.append(("line", ln["colour"], ln.get("dash"), ln["name"]))
    for kind, colour, dash, label in key:
        if kx + 30 + svgpage.text_width(label, 10) > left + width and kx > left:
            kx, ky = left, ky + 18
        if kind == "line":
            pg.line(kx, ky - 4, kx + 22, ky - 4, stroke=colour, width=1.4, dash=dash)
        else:
            pg.rect(kx, ky - 10, 22, 11, fill=colour, stroke=GREY, width=0.5)
        pg.text(kx + 27, ky, label, size=10)
        kx += 27 + svgpage.text_width(label, 10) + 18
    said = [f"Looking to the {facing.split(' ')[0]} of the line, {deep}; {svgpage.station(sec.length)} long"]
    if scale > 0:
        said.append(f"1 in = {scale:g} {unit} on {svgpage.paper_label(paper)}")
    elif scale_note:
        said.append(scale_note)
    if prm.get("scale_bar", True):  # a scale bar under the section's right end (0.29)
        bar = _nice(sec.length / 4.0, 1)
        bx1 = left + width
        bx0 = bx1 - bar * hs
        # (0.105.54: just above the drawing's top right corner. It was under the right end, across the stations'
        # numbers and the key)
        by = Y(zhi) - 22
        pg.line(bx0, by, bx1, by, stroke=INK, width=1.6)
        for bx in (bx0, (bx0 + bx1) / 2.0, bx1):
            pg.line(bx, by - 4, bx, by + 4, stroke=INK, width=1.0)
        pg.text(bx0, by - 7, "0", size=9, anchor="middle", fill=GREY)
        pg.text(bx1, by - 7, f"{bar:g} {unit}", size=9, anchor="middle", fill=GREY)
    if abs(ex - 1.0) > 1e-6 or abs(vs / hs - ex) > 1e-6:
        said.append(f"heights drawn {vs / hs:g} times the lengths")
    cut_a, fill_a = c.areas()
    if c.z_before is not None:
        said.append(f"cut {cut_a:,.0f} sq {unit}, fill {fill_a:,.0f} sq {unit} in this section")
    pg.text(left, ky + 24, "; ".join(said), size=10, fill=GREY)
    for k, note in enumerate(c.notes):
        pg.text(left, ky + 40 + 14 * k, note, size=10, fill="#a33")
    return pg


def _register_kind():
    from . import kinds

    @kinds.register
    class SectionView(kinds.ElementKind):
        """A section line: where a section is cut, the side it faces and how far it shows."""

        key = KIND
        label = "Section line"
        ifc_class = "IfcAnnotation"
        pset = PSET
        carries_forward = False


_register_kind()
