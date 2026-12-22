"""Cross-sections as recipes (0.34, Fen 261207: "a Cross-sections caret ... above Advanced in Terrain Operations").

A cross-section is a **base** (its width, a crown in inches, a cross slope falling left or right), then
**pieces in order** outward from the base's edge (a swale, a retaining wall, a curb, a shoulder; each on
the left, the right or both sides), then the **cut and fill slopes** to the ground. Fen's words:

* swale: bottom width, side slope (1:run), depth;
* retaining wall: height, thickness, cap above the back side's ground, in cut, fill or both; a real
  IfcWall with an assembly, worked out again at each Refresh (walls.py);
* curb: height (inches) and width; shoulder: width and slope (%).
* each piece "At the next station": Stop (default) or Taper to nothing; tapering shrinks only that piece.

The recipe is kept as JSON on the cross-section (``Ridge_Profile.Recipe``) and compiled into the named
points (tag, width, slope %) the grading has used since 0.10 (sections.py): nothing about how an Alignment is
graded or blended by station changed. A cross-section from before 0.34 (points only) is read as a recipe:
its first point each side is the base (crown and cross slope from the two slopes), each further point a
shoulder; one that can't be read that way (a base wider on one side) keeps its points as they were.
Every length is in the project's units; crown and curb height in inches.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

KINDS = ("swale", "wall", "curb", "shoulder")
KIND_NAMES = {"swale": "Swale", "wall": "Retaining wall", "curb": "Curb", "shoulder": "Shoulder"}
SIDES = (("both", "Both sides"), ("left", "Left"), ("right", "Right"))
AT_NEXT = (("stop", "Stop"), ("taper", "Taper to nothing"))
WALL_WHERE = (("both", "Cut and fill"), ("cut", "Cut only"), ("fill", "Fill only"))
SLOPES_AS = (("ratio", "Rise:run"), ("percent", "Percent"))
CROSS_DOWN = (("left", "Left side down"), ("right", "Right side down"))
FACE_FT = 0.05  # a curb's or wall's upright face is drawn this wide (the grading needs a width): 0.6 in

# each kind's own settings and their defaults, in feet (lengths) or their own units (in, %, 1:run)
PIECE_DEFAULTS = {
    "swale": {"bottom_width": 2.0, "side_run": 3.0, "depth": 1.0},
    "wall": {
        "height": 3.0,
        "thickness": 0.67,
        "cap": 0.5,
        "foundation": 0.0,  # (0.57.0; read as its embedment: 0.59.0)
        "batter": 0.0,
        "embedment": 0.0,  # 0.59.0 (footing.py): below the lowest ground in front, its level bottom and footing
        "bottom": "stepped",
        "bottom_step": 1.0,
        "footing_depth": 0.0,
        "toe": 0.0,
        "heel": 0.0,
        "where": "both",
        "assembly": "",
    },
    "curb": {"curb_height_in": 6.0, "curb_width": 0.5},
    "shoulder": {"shoulder_width": 2.0, "shoulder_slope": -4.0},
}
LENGTHS = {"bottom_width", "depth", "height", "thickness", "cap", "foundation", "curb_width", "embedment",
           "bottom_step", "footing_depth", "toe", "heel",
           "shoulder_width", "base_width",
           "taper_over"}  # fmt: skip
# taper_over, taper_at (0.39, Fen 261208): a tapering piece tapers over this distance (0: all the way from the
# station before), ending at the next station or starting at its own
COMMON = {"side": "both", "at_next": "stop", "taper_over": 0.0, "taper_at": "end"}
TAPER_AT = (("end", "Ending at the next station"), ("start", "Starting at its own station"))
WALL_MATERIAL = "Concrete"  # a wall with no assembly: solid concrete, its thickness


def _ft(project) -> float:
    """Project units in a foot."""
    return 0.3048 / project.length_unit.metres if project is not None else 1.0


@dataclass
class Recipe:
    base_width: float = 6.0
    crown_in: float = 0.0  # the base's middle this much above its edges (negative: below)
    cross_slope: float = 0.0  # % across the whole base
    cross_down: str = "left"
    slopes_as: str = "ratio"
    cut_run: float = 3.0
    fill_run: float = 3.0
    pieces: list = field(default_factory=list)  # [{"kind": .., "side": .., "at_next": .., its own settings}]
    points: dict | None = None  # (kept from before 0.34 when it can't be read as a recipe)

    def to_json(self) -> str:
        d = {k: getattr(self, k) for k in ("base_width", "crown_in", "cross_slope", "cross_down", "slopes_as",
                                           "cut_run", "fill_run", "pieces")}  # fmt: skip
        if self.points is not None:
            d["points"] = self.points
        return json.dumps(d, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Recipe:
        d = json.loads(text)
        r = cls(**{k: d[k] for k in ("base_width", "crown_in", "cross_slope", "cross_down", "slopes_as", "cut_run",
                                     "fill_run", "pieces") if k in d})  # fmt: skip
        r.points = d.get("points")
        r.pieces = [dict(p) for p in r.pieces]
        return r


def new_piece(kind: str, project=None) -> dict:
    if kind not in KINDS:
        raise ValueError(f"A piece is one of {', '.join(KIND_NAMES.values())}")
    ft = _ft(project)
    out = {"kind": kind, **COMMON}
    for k, v in PIECE_DEFAULTS[kind].items():
        out[k] = v * ft if k in LENGTHS else v
    return out


def default(project=None) -> Recipe:
    ft = _ft(project)
    return Recipe(base_width=6.0 * ft)


# ---------- compiled into the grading's points


@dataclass(frozen=True)
class Compiled:
    left: tuple
    right: tuple
    stops: frozenset  # (side, tag) of the pieces that stop at the next station
    walls: tuple  # (side, tag, where, piece index)
    tapers: tuple = ()  # (side, tag, distance, "end" | "start"): tapering pieces that taper over a distance


def _side_points(project, r: Recipe, side: str):
    ft = _ft(project)
    inch = ft / 12.0
    half = max(float(r.base_width), 0.0) / 2.0
    crown = -float(r.crown_in) * inch / half * 100.0 if half > 0 else 0.0
    cross = float(r.cross_slope) * (1.0 if (r.cross_down == "right") == (side == "left") else -1.0)
    pts = [("EdgeOfBase", half, crown + cross)]
    stops, walls, count, tapers = set(), [], {}, []
    face = FACE_FT * ft
    for i, p in enumerate(r.pieces):
        if p.get("side", "both") not in ("both", side):
            continue
        kind = p["kind"]
        count[kind] = count.get(kind, 0) + 1
        tag = f"{KIND_NAMES[kind].replace(' ', '')}{count[kind]}"
        if kind == "swale":
            run, depth = max(float(p["side_run"]), 1e-3), max(float(p["depth"]), 0.0)
            new = [(tag + "In", depth * run, -100.0 / run), (tag, max(float(p["bottom_width"]), 0.0), 0.0),
                   (tag + "Out", depth * run, 100.0 / run)]  # fmt: skip
        elif kind == "wall":
            t = max(float(p["thickness"]), face)
            h = max(float(p["height"]), 0.0)
            # 0.45 (Fen 261210): Cut only steps up (holding the cut); Fill only and Cut and fill step down (holding
            # the fill), Cut and fill only where the ground is lower (grading.Design._wall_signer), its top at the
            # base
            sign = 1.0 if p.get("where") == "cut" else -1.0
            new = [(tag, t, sign * h / t * 100.0)]
            walls.append((side, tag, p.get("where", "both"), i))
        elif kind == "curb":
            h = max(float(p["curb_height_in"]), 0.0) * inch
            w = max(float(p["curb_width"]), face * 2)
            new = [(tag + "Face", face, h / face * 100.0), (tag, w - face, 0.0)]
        else:
            new = [(tag, max(float(p["shoulder_width"]), 0.0), float(p["shoulder_slope"]))]
        pts.extend(new)
        if p.get("at_next", "stop") == "stop":
            stops.update((side, t) for t, _w, _s in new)
        elif float(p.get("taper_over") or 0.0) > 0:
            at = "start" if p.get("taper_at") == "start" else "end"
            tapers += [(side, t, float(p["taper_over"]), at) for t, _w, _s in new]
    return tuple(pts), stops, walls, tapers


def compile_recipe(project, r: Recipe) -> Compiled:
    if r.points is not None:  # (kept as it was: from before 0.34)
        side = lambda k: tuple((str(t), float(w), float(s)) for t, w, s in r.points.get(k) or ())  # noqa: E731
        left = side("left")
        return Compiled(left, side("right") or left, frozenset(), ())
    left, sl, wl, tl = _side_points(project, r, "left")
    right, sr, wr, tr = _side_points(project, r, "right")
    if len(left) == 1 and len(right) == 1 and abs(left[0][2]) < 1e-12 and abs(right[0][2]) < 1e-12:
        return Compiled((), (), frozenset(), ())  # a plain flat base: graded as before 0.10
    return Compiled(left, right, frozenset(sl | sr), tuple(wl + wr), tuple(tl + tr))


def profile_of(project, name: str, r: Recipe):
    """The grading's Profile of a recipe."""
    from . import profiles

    c = compile_recipe(project, r)
    return profiles.Profile(name, float(r.base_width), float(r.cut_run), float(r.fill_run), 0.0, c.left, c.right,
                            recipe=r.to_json(), stops=c.stops, walls=c.walls, tapers=c.tapers)  # fmt: skip


def infer(project, prof) -> Recipe:
    """A cross-section from before 0.34 read as a recipe (the module text)."""
    left = tuple(prof.left)
    right = tuple(prof.right) or left
    r = Recipe(base_width=float(prof.base_width), cut_run=float(prof.cut_run), fill_run=float(prof.fill_run))
    if not left:
        return r
    (_tl, wl, sl), (_tr, wr, sr) = left[0], right[0]
    if abs(wl - wr) > 1e-9:
        r.points = {"left": [list(q) for q in left], "right": [list(q) for q in right]}
        return r
    ft = _ft(project)
    r.base_width = 2.0 * wl
    k, x = -(sl + sr) / 2.0, (sr - sl) / 2.0  # the crown's slope (down outward) and the cross slope (left down)
    r.crown_in = round(k / 100.0 * wl / (ft / 12.0), 6) + 0.0
    r.cross_slope, r.cross_down = (round(abs(x), 6) + 0.0, "left" if x >= 0 else "right")
    rest_l, rest_r = list(left[1:]), list(right[1:])
    while rest_l or rest_r:
        a = rest_l.pop(0) if rest_l else None
        b = rest_r.pop(0) if rest_r else None
        if a is not None and b is not None and abs(a[1] - b[1]) < 1e-9 and abs(a[2] - b[2]) < 1e-9:
            r.pieces.append({"kind": "shoulder", "side": "both", "at_next": "taper",
                             "shoulder_width": a[1], "shoulder_slope": a[2]})  # fmt: skip
            continue
        for q, side in ((a, "left"), (b, "right")):
            if q is not None:
                r.pieces.append({"kind": "shoulder", "side": side, "at_next": "taper",
                                 "shoulder_width": q[1], "shoulder_slope": q[2]})  # fmt: skip
    return r


def recipe(project, prof) -> Recipe:
    """A cross-section's recipe: its own, or read from its points (from before 0.34)."""
    if getattr(prof, "recipe", ""):
        return Recipe.from_json(prof.recipe)
    return infer(project, prof)


# ---------- the panel's words


def piece_name(p: dict) -> str:
    return KIND_NAMES.get(p.get("kind"), "?")


def piece_note(project, p: dict) -> str:
    side = dict(SIDES).get(p.get("side", "both"), "")
    if p.get("at_next", "stop") == "stop":
        return side
    over = float(p.get("taper_over") or 0.0)
    return f"{side}, tapers" if over <= 0 else f"{side}, tapers over {over:g}"


def users(project, name: str) -> list:
    """What uses a cross-section: its Areas and Alignments (every state), and the stations that start it."""
    from . import grading, stations

    out = list(grading.profile_users(project, name))
    for el in grading.elements(project):
        if grading.kind_of(el) != grading.LINEAR:
            continue
        if any((rec or {}).get("section") == name for rec in stations.records(el).values()):
            if el not in out:
                out.append(el)
    return out
