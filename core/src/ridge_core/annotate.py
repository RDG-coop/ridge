"""Dimensions and Leaders (0.105.36, Fen 261223: "can you make CAD style dimensions, so that you can click a first
point and second point (at any angle) and it gives you a dimensions line? Ideally if you click a point on a ridge
object, it would stay snapped to that"; "Leaders - CAD style text labels with leader lines. On both, please allow
the text size to be changed, and the units to be changed (dimensions)").

Each is an IfcAnnotation (ObjectType "Ridge dimension" / "Ridge leader") with its settings in Ridge_Dimension /
Ridge_Leader. Display only: nothing is graded or measured from them.

* **A point** of either is free (x, y local) or **snapped** to something of the design, and then follows it: a
  vertex or station of an Area or Alignment (by its id, as a spot elevation is tied), a plant, or a building (the
  point kept as it lies from the middle of the building's outline, so it moves with the building; not turned with
  it). `snap` finds what a click is on. A point whose thing is gone says so and is not drawn, never guessed.
* **A dimension** measures between two points, in plan: aligned (along the line between them, at any angle),
  horizontal or vertical. Its line stands off the points by its offset (the third click); its ends are arrows,
  ticks or dots; its text is the distance in the units and precision chosen, or what is typed ("<>" in the typed
  text stands for the distance).
* **A leader** is an arrow at its point, a line to a short landing, and its text beside the landing. Where the text
  stands is kept as it lies from the point, so the whole label follows the point.

Nothing drawn is stored: `place` works the lines and the text out each time, in the state shown, as plain
polylines both apps and the DXF draw.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import ifcopenshell.api

from .project import Chunk
from .pset_cache import cached_pset

DIMENSION, LEADER = "dimension", "leader"
PSETS = {DIMENSION: "Ridge_Dimension", LEADER: "Ridge_Leader"}
OBJECT_TYPES = {DIMENSION: "Ridge dimension", LEADER: "Ridge leader"}
WORDS = {DIMENSION: "Dimension", LEADER: "Leader"}

FREE, VERTEX, STATION, PLANT, BUILDING = "free", "vertex", "station", "plant", "building"
POINT = {"x": 0.0, "y": 0.0, "tied": FREE, "op": "", "at": ""}

ALIGNED, HORIZONTAL, VERTICAL = "aligned", "horizontal", "vertical"
STYLES = ((ALIGNED, "Aligned"), (HORIZONTAL, "Horizontal"), (VERTICAL, "Vertical"))
ARROW, TICK, DOT, NONE = "arrow", "tick", "dot", "none"
DIM_ENDS = ((ARROW, "Arrows"), (TICK, "Ticks"), (DOT, "Dots"))
LEADER_ENDS = ((ARROW, "Arrow"), (DOT, "Dot"), (NONE, "None"))
# the units a dimension can be written in (CAD's: decimal, architectural, and the metric ones)
UNITS = (
    ("project", "Project units"),
    ("ft_in", "Feet and inches"),
    ("ft", "Decimal feet"),
    ("in", "Inches"),
    ("m", "Metres"),
    ("cm", "Centimetres"),
    ("mm", "Millimetres"),
)
TEXT_FT = 1.5  # the text's height on the ground: about 3/32" on a sheet at 1" = 20'
SNAP_FT = 1.5  # how near a click must be to a point of the design to snap to it, when the app gives no tolerance
PLACEHOLDER = "<>"  # in a dimension's typed text: the distance

DEFAULTS = {
    DIMENSION: {
        "a": POINT,
        "b": POINT,
        "style": ALIGNED,
        "offset": None,
        "units": "project",
        "decimals": 2,
        "size": None,
        "ends": ARROW,
        "text": "",
    },  # fmt: skip
    # (0.105.45: lx, ly: where its text begins, from its elbow; None: a short landing beside the elbow, as before)
    LEADER: {"a": POINT, "dx": 0.0, "dy": 0.0, "lx": None, "ly": None, "text": "", "size": None, "ends": ARROW},
}


def _ft(project) -> float:
    """A foot in the project's units."""
    return 0.3048 / project.length_unit.metres


def default_size(project) -> float:
    return round(TEXT_FT * _ft(project), 3)


@dataclass
class Placed:
    """One dimension or leader worked out in a state: its lines, its text and where the text goes."""

    guid: str
    name: str
    kind: str
    lines: list = field(default_factory=list)  # polylines [(x, y), ...], local
    filled: list = field(default_factory=list)  # closed polygons to fill (arrowheads, dots), local
    text: str = ""
    text_at: tuple | None = None  # (x, y) local: a dimension's text sits centred above it, a leader's beside it
    angle: float = 0.0  # the text's turn, radians counter-clockwise from east (always readable from the south)
    align: str = "centre"  # "centre" (above text_at), "left" or "right" (the text's own side at text_at)
    size: float = 1.0  # the text's height, the project's units
    z: float | None = None  # local: the ground (or hardscape) under it, None when off the terrain
    problem: str = ""
    what: str = ""  # what its points are on, in words
    value: float | None = None  # a dimension's distance, the project's units
    # 0.105.45 (Fen 261223: "an actual line that shows up in blender, and that can be TAB edited"): the points an
    # app gives a line to be moved by, local, ON the lines drawn: a dimension's first point, the two ends of its
    # dimension line, its second point; a leader's tip, its elbow, where its text begins (`reshaped`)
    handle: list = field(default_factory=list)


class Note:
    """One dimension or leader as stored in the IFC."""

    def __init__(self, project, el, kind):
        self.project, self.el, self.kind = project, el, kind

    @classmethod
    def create(cls, project, kind, name, **values) -> Note:
        m = project.model
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcAnnotation", name=name)
        el.PredefinedType = "USERDEFINED"
        el.ObjectType = OBJECT_TYPES[kind]
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        project.assign_chunk(el, Chunk.TERRAIN)
        n = cls(project, el, kind)
        n.set_params(dict(DEFAULTS[kind]))
        n.set(**values)
        return n

    @classmethod
    def all(cls, project, kind) -> list[Note]:
        out = []
        for el in project.model.by_type("IfcAnnotation"):
            p = cached_pset(el, PSETS[kind])
            if p and p.get("RidgeKind") == kind:
                out.append(cls(project, el, kind))
        return out

    @classmethod
    def get(cls, project, guid) -> Note:
        el = project.model.by_guid(guid)
        for kind, pset in PSETS.items():
            if cached_pset(el, pset):
                return cls(project, el, kind)
        raise ValueError("That is not a dimension or a leader")

    @property
    def guid(self) -> str:
        return self.el.GlobalId

    @property
    def name(self) -> str:
        return self.el.Name or WORDS[self.kind]

    def rename(self, name) -> bool:
        name = (name or "").strip()
        if not name or name == self.el.Name:
            return False
        self.el.Name = name
        return True

    @property
    def params(self) -> dict:
        p = cached_pset(self.el, PSETS[self.kind]) or {}
        prm = dict(DEFAULTS[self.kind], **json.loads(p.get("Params") or "{}"))
        for k in ("a", "b"):
            if k in prm:
                prm[k] = dict(POINT, **(prm[k] or {}))
        if prm.get("size") is None:
            prm["size"] = default_size(self.project)
        if self.kind == DIMENSION and prm.get("offset") is None:
            prm["offset"] = 3.0 * float(prm["size"])
        return prm

    def set_params(self, prm: dict) -> None:
        self.project._set_pset(self.el, PSETS[self.kind], {"RidgeKind": self.kind, "Params": json.dumps(prm)})

    def set(self, **values) -> None:
        prm = self.params
        for k, v in values.items():
            if k not in DEFAULTS[self.kind]:
                raise KeyError(k)
            prm[k] = v
        prm["size"] = float(min(max(float(prm["size"]), 0.01), 1e4))
        if prm["ends"] not in [e for e, _l in (DIM_ENDS if self.kind == DIMENSION else LEADER_ENDS)]:
            raise ValueError("Choose one of the ends listed")
        if self.kind == DIMENSION:
            if prm["style"] not in (ALIGNED, HORIZONTAL, VERTICAL):
                raise ValueError("A dimension is aligned, horizontal or vertical")
            if prm["units"] not in [u for u, _l in UNITS]:
                raise ValueError("Choose one of the units listed")
            prm["decimals"] = int(min(max(int(prm["decimals"]), 0), 4))
            prm["offset"] = float(prm["offset"])
        self.set_params(prm)

    def remove(self) -> None:
        ifcopenshell.api.run("root.remove_product", self.project.model, product=self.el)


def next_name(project, kind) -> str:
    names = {n.name for n in Note.all(project, kind)}
    k = len(names) + 1
    while f"{WORDS[kind]} {k}" in names:
        k += 1
    return f"{WORDS[kind]} {k}"


# ------------------------------------------------------------------ points: free, or snapped to the design


def _building_middle(project, b, sid=None):
    from . import fromscan

    try:
        g = fromscan.footprint(project, b, sid)
    except Exception:  # noqa: BLE001 (a linked model not found, a building with nothing in it: no outline)
        return None, None
    if g is None or g.is_empty:
        return None, None
    c = g.envelope.centroid
    return (float(c.x), float(c.y)), g


def point_at(project, pt: dict, sid) -> tuple[tuple | None, str, str]:
    """Where a point is in state sid: ((x, y) or None, what it is on in words, the problem if any)."""
    from . import spots, states

    tied = pt.get("tied", FREE)
    if tied == FREE:
        return (float(pt["x"]), float(pt["y"])), "", ""
    if tied in (VERTEX, STATION):
        return spots.tied_point(project, pt, sid)
    try:
        el = project.model.by_guid(pt["op"])
    except RuntimeError:
        el = None
    if tied == PLANT:
        if el is None or not states.visible(project, el, sid):
            return None, "", "The plant it was on is gone: place it again"
        x, y, _z = states.position(project, el, sid)
        return (float(x), float(y)), el.Name or "a plant", ""
    if tied == BUILDING:
        mid, _g = _building_middle(project, el, sid) if el is not None else (None, None)
        if mid is None:
            return None, "", "The building it was on is gone: place it again"
        try:
            dx, dy = (float(v) for v in str(pt["at"]).split(","))
        except ValueError:
            return None, el.Name or "", "Where it was on the building is not readable: place it again"
        return (mid[0] + dx, mid[1] + dy), el.Name or "a building", ""
    return None, "", "It was on something Ridge does not know: place it again"


def snap(project, sid, xy, tol=None) -> dict:
    """What a click at xy (local) is on: the nearest point of the design within tol (the project's units) as a
    point's settings, or the click itself as a free point. Looked for: every vertex of the Areas and Alignments
    shown, every plant, every corner of every building's outline."""
    from . import grading, plants, states, stations, structures

    x, y = float(xy[0]), float(xy[1])
    tol = SNAP_FT * _ft(project) if tol is None else float(tol)
    best = (tol, None)

    def near(px, py, make):
        nonlocal best
        d = math.hypot(px - x, py - y)
        if d <= best[0]:
            best = (d, make)

    for el in grading.elements(project, sid=sid):
        pts = grading.params(el)["points"]
        for k, p in enumerate(pts):
            near(float(p[0]), float(p[1]), ("vertex", el, k))
    for el in plants.plants(project):
        if not states.visible(project, el, sid):
            continue
        px, py, _z = states.position(project, el, sid)
        near(float(px), float(py), ("plant", el, None))
    for b in structures.buildings(project, sid):
        mid, g = _building_middle(project, b, sid)
        if mid is None:
            continue
        polys = list(getattr(g, "geoms", [g]))
        for poly in polys:
            ring = getattr(poly, "exterior", None)
            for px, py, *_r in list(ring.coords)[:-1] if ring is not None else []:
                near(float(px), float(py), ("building", b, (float(px) - mid[0], float(py) - mid[1])))
    make = best[1]
    if make is None:
        return dict(POINT, x=x, y=y)
    what, el, extra = make
    if what == "vertex":
        ids = stations.ensure_vertex_ids(el)
        p = grading.params(el)["points"][extra]
        return dict(POINT, x=float(p[0]), y=float(p[1]), tied=VERTEX, op=el.GlobalId, at=ids[extra])
    if what == "plant":
        px, py, _z = states.position(project, el, sid)
        return dict(POINT, x=float(px), y=float(py), tied=PLANT, op=el.GlobalId)
    mid, _g = _building_middle(project, el, sid)
    return dict(POINT, x=mid[0] + extra[0], y=mid[1] + extra[1], tied=BUILDING, op=el.GlobalId,
                at=f"{extra[0]:.4f},{extra[1]:.4f}")  # fmt: skip


def freed(project, pt: dict, sid) -> dict:
    """A point made free where it is now (its thing gone: where it was when it was placed)."""
    xy, _what, _problem = point_at(project, pt, sid)
    x, y = xy if xy is not None else (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)))
    return dict(POINT, x=float(x), y=float(y))


# ------------------------------------------------------------------ the distance in words


def _fraction(inches: float, denom: int) -> tuple[int, int, int]:
    """Inches as (whole, numerator, denominator), rounded to 1/denom and reduced."""
    n = round(inches * denom)
    whole, num = divmod(n, denom)
    g = math.gcd(num, denom) if num else 1
    return int(whole), int(num // g), int(denom // g)


def length_text(project, d: float, units: str = "project", decimals: int = 2) -> str:
    """A distance (the project's units) as a dimension writes it. Feet and inches round to the inch, the half, the
    quarter, the eighth or the sixteenth as decimals goes from 0 to 4; the others to that many decimal places."""
    decimals = int(min(max(int(decimals), 0), 4))
    metres = float(d) * project.length_unit.metres
    foot = project.length_unit.metres if not project.length_unit.is_metric else 0.3048
    if units == "project":
        return f"{float(d):.{decimals}f}" + (" m" if project.length_unit.is_metric else "'")
    if units == "ft":
        return f"{metres / foot:.{decimals}f}'"
    if units == "in":
        return f'{metres / foot * 12.0:.{decimals}f}"'
    if units == "ft_in":
        denom = 2**decimals
        whole, num, den = _fraction(metres / foot * 12.0, denom)
        feet, inch = divmod(whole, 12)
        part = f"{inch}" + (f" {num}/{den}" if num else "")
        return f"{feet}'-{part}\""
    scale = {"m": 1.0, "cm": 100.0, "mm": 1000.0}[units]
    return f"{metres * scale:.{decimals}f} {units}"


# ------------------------------------------------------------------ the lines


def _unit(dx, dy):
    d = math.hypot(dx, dy)
    return (dx / d, dy / d) if d > 1e-12 else (1.0, 0.0)


def _circle(c, r, n=12) -> list:
    return [
        (c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n + 1)
    ]


def _end(kind, tip, along, size) -> tuple[list, list]:
    """An end's lines and filled shapes at tip; `along` is the unit direction from the tip into the line."""
    ux, uy = along
    nx, ny = -uy, ux
    if kind == ARROW:  # a closed arrowhead, three times as long as wide (CAD's)
        ln, w = size, size / 6.0
        tri = [tip, (tip[0] + ux * ln + nx * w, tip[1] + uy * ln + ny * w),
               (tip[0] + ux * ln - nx * w, tip[1] + uy * ln - ny * w), tip]  # fmt: skip
        return [], [tri]
    if kind == TICK:  # the architectural tick: a short stroke at 45 degrees through the point
        h = size * 0.5
        dx, dy = (ux + nx) * h * math.sqrt(0.5), (uy + ny) * h * math.sqrt(0.5)
        return [[(tip[0] - dx, tip[1] - dy), (tip[0] + dx, tip[1] + dy)]], []
    if kind == DOT:
        return [], [_circle(tip, size * 0.2)]
    return [], []


def readable(angle: float) -> float:
    """A text's turn kept readable from the bottom or the right of the sheet: between -90 (not included) and 90."""
    a = math.atan2(math.sin(angle), math.cos(angle))
    if a > math.pi / 2 + 1e-9:
        a -= math.pi
    elif a <= -math.pi / 2 + 1e-9:
        a += math.pi
    return a


def dimension_lines(a, b, prm) -> dict:
    """A dimension between a and b (local x, y): {"lines", "filled", "text_at", "angle", "value", "ends"}."""
    size, off, style = float(prm["size"]), float(prm["offset"]), prm["style"]
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    if style == HORIZONTAL:
        y0 = (max(ay, by) if off >= 0 else min(ay, by)) + off
        p1, p2 = (ax, y0), (bx, y0)
    elif style == VERTICAL:
        x0 = (max(ax, bx) if off >= 0 else min(ax, bx)) + off
        p1, p2 = (x0, ay), (x0, by)
    else:
        ux, uy = _unit(bx - ax, by - ay)
        p1, p2 = (ax - uy * off, ay + ux * off), (bx - uy * off, by + ux * off)
    value = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    ux, uy = _unit(p2[0] - p1[0], p2[1] - p1[1])
    lines, filled = [[p1, p2]], []
    gap, beyond = 0.3 * size, 0.5 * size
    for pt, on in ((a, p1), (b, p2)):  # the extension lines: a gap at the point, a little past the dimension line
        d = math.hypot(on[0] - pt[0], on[1] - pt[1])
        if d <= gap:
            continue
        ex, ey = _unit(on[0] - pt[0], on[1] - pt[1])
        lines.append([(pt[0] + ex * gap, pt[1] + ey * gap), (on[0] + ex * beyond, on[1] + ey * beyond)])
    for tip, along in ((p1, (ux, uy)), (p2, (-ux, -uy))):
        ln, fl = _end(prm["ends"], tip, along, size)
        lines += ln
        filled += fl
    angle = readable(math.atan2(uy, ux))
    # the text above the line as it is read: the line's left when read left to right
    nx, ny = -math.sin(angle), math.cos(angle)
    mid = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
    text_at = (mid[0] + nx * 0.35 * size, mid[1] + ny * 0.35 * size)
    return {"lines": lines, "filled": filled, "text_at": text_at, "angle": angle, "value": value, "ends": (p1, p2),
            "handle": [(ax, ay), p1, p2, (bx, by)]}  # fmt: skip


def leader_lines(tip, prm) -> dict:
    """A leader from tip to its text: {"lines", "filled", "text_at", "align"}."""
    size = float(prm["size"])
    dx, dy = float(prm["dx"]), float(prm["dy"])
    elbow = (float(tip[0]) + dx, float(tip[1]) + dy)
    side = 1.0 if dx >= 0 else -1.0
    land = (elbow[0] + side * size, elbow[1])
    lx, ly = prm.get("lx"), prm.get("ly")
    if lx is not None and ly is not None and math.hypot(float(lx), float(ly)) > 1e-9:
        # (0.105.45, Fen 261223: "move the arrow head and the text location independently ... the elbow where the
        # arrow line meets the leader and the text location"): its text begins where it was put, from the elbow
        land = (elbow[0] + float(lx), elbow[1] + float(ly))
        side = 1.0 if (float(lx) > 1e-9 or (abs(float(lx)) <= 1e-9 and dx >= 0)) else -1.0
    lines, filled = [[tuple(tip), elbow, land]] if math.hypot(dx, dy) > 1e-9 else [[elbow, land]], []
    if math.hypot(dx, dy) > 1e-9:
        ln, fl = _end(prm["ends"], (float(tip[0]), float(tip[1])), _unit(dx, dy), size)
        lines += ln
        filled += fl
    text_at = (land[0] + side * 0.4 * size, land[1])
    return {"lines": lines, "filled": filled, "text_at": text_at, "align": "left" if side > 0 else "right",
            "handle": [(float(tip[0]), float(tip[1])), elbow, land]}  # fmt: skip


def dimension_text(project, prm, value) -> str:
    measured = length_text(project, value, prm["units"], prm["decimals"])
    typed = str(prm.get("text") or "").strip()
    if not typed:
        return measured
    return typed.replace(PLACEHOLDER, measured)


def place(project, sid, kind, notes=None, grade=None) -> list[Placed]:
    """Every dimension or leader (or those given) worked out in state sid."""
    from . import spots
    from .sampling import GradeSampler

    notes = Note.all(project, kind) if notes is None else notes
    if not notes:
        return []
    grade = grade or GradeSampler(project, sid)
    out = []
    for n in notes:
        prm = n.params
        got = Placed(n.guid, n.name, kind, size=float(prm["size"]))
        keys = ("a", "b") if kind == DIMENSION else ("a",)
        pts, whats = [], []
        for k in keys:
            xy, what, problem = point_at(project, prm[k], sid)
            if problem or xy is None:
                got.problem = problem or "One of its points can't be found: place it again"
                break
            pts.append(xy)
            whats.append(what)
        if got.problem:
            out.append(got)
            continue
        got.what = " to ".join(w or "a free point" for w in whats) if any(whats) else ""
        zs = [spots.top_at(project, sid, xy, grade) for xy in pts]
        zs = [z for z in zs if z is not None]
        got.z = max(zs) if zs else None
        if kind == DIMENSION:
            if math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) < 1e-9:
                got.problem = "Its two points are on one spot: place it again"
                out.append(got)
                continue
            d = dimension_lines(pts[0], pts[1], prm)
            got.lines, got.filled, got.text_at, got.angle = d["lines"], d["filled"], d["text_at"], d["angle"]
            got.value = d["value"]
            got.handle = [tuple(q) for q in d["handle"]]
            got.text = dimension_text(project, prm, d["value"])
        else:
            d = leader_lines(pts[0], prm)
            got.lines, got.filled, got.text_at, got.align = d["lines"], d["filled"], d["text_at"], d["align"]
            got.handle = [tuple(q) for q in d["handle"]]
            got.text = str(prm.get("text") or "").strip() or n.name
        out.append(got)
    return out


def reshaped(project, sid, note, was, now, tol=None, eps=None) -> dict:
    """A dimension's or a leader's line moved by hand (0.105.45): `was` its handle as drawn (`Placed.handle`),
    `now` the same points where they were put. Returns the settings to set ({} when nothing moved). A point it
    measures or points at that was moved snaps to the design as a click does (`snap`), and is free where it is near
    nothing; one not moved keeps what it is tied to. A dimension: either end of its dimension line moved puts the
    line through it (its offset). A leader: its elbow and where its text begins stay where they are on the ground
    whichever of the three is moved."""
    eps = 1e-4 * _ft(project) if eps is None else eps
    was = [(float(p[0]), float(p[1])) for p in was]
    now = [(float(p[0]), float(p[1])) for p in now]
    if len(was) != len(now):
        raise ValueError("Its line has lost or gained a point: undo that, or place it again")
    moved = [math.hypot(n[0] - w[0], n[1] - w[1]) > eps for w, n in zip(was, now, strict=True)]
    if not any(moved):
        return {}
    prm = note.params
    out = {}
    if note.kind == DIMENSION:
        if len(now) != 4:
            raise ValueError("A dimension's line has four points")
        for key, k in (("a", 0), ("b", 3)):
            if moved[k]:
                out[key] = snap(project, sid, now[k], tol)
        a = (out["a"]["x"], out["a"]["y"]) if "a" in out else now[0]
        b = (out["b"]["x"], out["b"]["y"]) if "b" in out else now[3]
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-9:
            raise ValueError("Its two points are on one spot")
        through = now[1] if moved[1] else now[2] if moved[2] else None
        if through is not None:
            out["offset"] = offset_from(a, b, through, prm["style"])
        return out
    if len(now) != 3:
        raise ValueError("A leader's line has three points")
    tip = now[0]
    if moved[0]:
        out["a"] = snap(project, sid, now[0], tol)
        tip = (out["a"]["x"], out["a"]["y"])
    out.update(dx=now[1][0] - tip[0], dy=now[1][1] - tip[1], lx=now[2][0] - now[1][0], ly=now[2][1] - now[1][1])
    return out


def offset_from(a, b, c, style=ALIGNED) -> float:
    """The offset that puts a dimension's line through c (the third click), for points a and b."""
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    if style == HORIZONTAL:
        return float(c[1]) - (max(ay, by) if float(c[1]) >= (ay + by) / 2.0 else min(ay, by))
    if style == VERTICAL:
        return float(c[0]) - (max(ax, bx) if float(c[0]) >= (ax + bx) / 2.0 else min(ax, bx))
    ux, uy = _unit(bx - ax, by - ay)
    return (float(c[0]) - ax) * -uy + (float(c[1]) - ay) * ux
