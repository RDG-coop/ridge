"""A cross-section drawn in 2D on a grid: the "profile preview" (0.37, Fen 261207: "a 2D picture of the
selected cross-section on a grid"; 261208: QGIS in the panel, Blender "a picture ... dont want in the
viewport ... a size for this too, maybe small and large").

`picture` works the drawing out from a recipe (xsections.Recipe): the base and each piece as lines across the
section, true to scale (no vertical stretch), the cut and fill slopes as dashed stubs beyond the last piece.
`raster` paints it into a square image both apps show (QGIS as a pixmap, Blender as a panel picture), so the
two look the same. `caption` says in words what the grid and the dashes are. Pure numpy: no QGIS, no Blender.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import xsections

SIZES = (("small", "Small"), ("large", "Large"))
PIXELS = 512  # the image is this many pixels square
STUB_FT = 3.0  # how far the cut and fill slopes are drawn beyond the last piece (along the ground, feet)

# what each line is drawn in (r, g, b: 0 to 255)
COLOURS = {
    "base": (40, 40, 40),
    "swale": (36, 104, 168),
    "wall": (110, 110, 118),
    "curb": (150, 90, 30),
    "shoulder": (120, 96, 60),
    "cut": (176, 48, 48),
    "fill": (46, 128, 70),
    "centre": (150, 150, 150),
}
FILLS = {"wall": (196, 196, 202)}  # what a solid piece is filled with, under its outline
BACKGROUND = (248, 247, 243)
GRID = (222, 220, 214)
GRID_HEAVY = (190, 188, 180)
DASHED = ("cut", "fill", "centre")


@dataclass
class Picture:
    lines: list = field(default_factory=list)  # [(kind, [(x, z), ...])]: x across (left negative), z up
    fills: list = field(default_factory=list)  # [(kind, [(x, z), ...])]: closed outlines filled in (a wall)
    grid: float = 1.0  # one grid square, in project units
    heavy: int = 5  # every this many squares a heavier line
    width: float = 0.0  # across everything that is built (without the slopes' stubs)
    low: float = 0.0  # its lowest and highest points, from the Linear's own height
    high: float = 0.0
    unit: str = "ft"

    def bounds(self) -> tuple:
        pts = np.array([q for _k, ln in self.lines for q in ln], float).reshape(-1, 2)
        if not len(pts):
            return (-1.0, -1.0, 1.0, 1.0)
        return (float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max()))


def _kind_of(tag: str) -> str:
    low = tag.lower()
    for kind, name in (("swale", "swale"), ("wall", "retainingwall"), ("curb", "curb"), ("shoulder", "shoulder")):
        if low.startswith(name):
            return kind
    return "base"


def picture(project, recipe) -> Picture:
    """The drawing of a recipe (or of a cross-section kept as points from before 0.34)."""
    c = xsections.compile_recipe(project, recipe)
    ft = xsections._ft(project)
    half = max(float(recipe.base_width), 0.0) / 2.0
    sides = {"left": c.left or (("EdgeOfBase", half, 0.0),), "right": c.right or (("EdgeOfBase", half, 0.0),)}
    pic = Picture(unit=_unit(project))
    xs, zs = [0.0], [0.0]
    wall_piece = {(sd, tag): recipe.pieces[i] for sd, tag, _where, i in getattr(c, "walls", ()) or ()
                  if i < len(recipe.pieces)}  # fmt: skip
    for side, sign in (("left", -1.0), ("right", 1.0)):
        x, z = 0.0, 0.0
        held = 0.0  # (0.45) how far Cut and fill walls dropped: the cut slope starts that much higher, at their top
        run_kind, run = None, []
        for tag, w, slope in sides[side]:
            kind = _kind_of(str(tag))
            nx, nz = x + sign * float(w), z + float(w) * float(slope) / 100.0
            if kind == "wall":
                # the wall itself, not the graded step across its thickness (0.38, Fen 261208: "it appears to
                # be terrain at an angle ... Can you show the retaining wall in these profiles?"): from its
                # foot (the lower ground) to the higher ground plus its cap, the face that shows leaning back
                # by its batter; the ground meets it on each side
                if len(run) > 1:
                    pic.lines.append((run_kind, run))
                run_kind, run = None, []
                piece = wall_piece.get((side, str(tag)), {})
                if piece.get("where", "both") == "both":
                    held += z - nz
                lo, hi = min(z, nz), max(z, nz) + max(float(piece.get("cap", 0.0) or 0.0), 0.0)
                lean = min(max(float(piece.get("batter", 0.0) or 0.0), 0.0) / 100.0 * (hi - lo), 0.9 * abs(nx - x))
                toward = 1.0 if nx > x else -1.0
                top_a, top_b = (x + toward * lean, nx) if nz >= z else (x, nx - toward * lean)
                box = [(x, lo), (nx, lo), (top_b, hi), (top_a, hi), (x, lo)]
                pic.lines.append(("wall", box))
                pic.fills.append(("wall", box))
                zs.append(hi)
            else:
                if kind != run_kind:
                    if len(run) > 1:
                        pic.lines.append((run_kind, run))
                    run_kind, run = kind, [(x, z)]
                run.append((nx, nz))
            x, z = nx, nz
            xs.append(x)
            zs.append(z)
        if len(run) > 1:
            pic.lines.append((run_kind, run))
        stub = STUB_FT * ft
        cut_run, fill_run = max(float(recipe.cut_run), 0.0), max(float(recipe.fill_run), 0.0)
        # the sides beyond the last piece: up to the ground in cut, down to it in fill (rise 1 in run)
        zc = z + held  # (a Cut and fill wall: the cut from its top, the base's level)
        pic.lines.append(("cut", [(x, zc), (x + sign * stub, zc + (stub / cut_run if cut_run > 1e-9 else stub))]))
        pic.lines.append(("fill", [(x, z), (x + sign * stub, z - (stub / fill_run if fill_run > 1e-9 else stub))]))
    pic.width = max(xs) - min(xs)
    pic.low, pic.high = min(zs), max(zs)
    tall = max(pic.high - pic.low, 0.5 * ft)
    pic.lines.append(("centre", [(0.0, pic.low - 0.6 * tall - 0.5 * ft), (0.0, pic.high + 0.6 * tall + 0.5 * ft)]))
    # a grid square is one unit; a wide section's squares are 5 (then 10) so they stay readable
    x0, _z0, x1, _z1 = pic.bounds()
    span = max(x1 - x0, 1e-6)
    pic.grid = 1.0
    while span / pic.grid > 60:
        pic.grid *= 5.0 if round(np.log10(pic.grid) % 1, 6) == 0 else 2.0
    return pic


def _unit(project) -> str:
    if project is None:
        return "ft"
    return "m" if project.length_unit.is_metric else "ft"


def caption_lines(pic: Picture) -> list:
    """What the picture shows, as short lines (0.38: one long line was cut off in both panels)."""
    g = f"{pic.grid:g} {pic.unit}"
    deep = pic.high - pic.low
    out = [
        f"Grid {g} (heavier every {pic.heavy}), true to scale",
        f"{pic.width:.1f} {pic.unit} across, {deep:.2f} {pic.unit} low to high",
        "Dashed: cut slope (red), fill slope (green)",
    ]
    if pic.fills:
        out.append("Gray: a retaining wall, as built")
    return out


def caption(pic: Picture) -> str:
    """The same in one piece."""
    return ". ".join(caption_lines(pic)) + "."


def _frame(pic: Picture, size: int) -> tuple:
    """(scale px per unit, x of the left edge, z of the bottom edge): everything fits with a margin, true to
    scale, in the middle of the square."""
    x0, z0, x1, z1 = pic.bounds()
    span = max(x1 - x0, z1 - z0, 1e-6) * 1.08
    scale = size / span
    cx, cz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
    return scale, cx - span / 2.0, cz - span / 2.0


def raster(pic: Picture, size: int = PIXELS) -> np.ndarray:
    """The picture as an image: (size, size, 4) uint8, row 0 at the top."""
    img = np.empty((size, size, 4), np.uint8)
    img[:, :, :3] = BACKGROUND
    img[:, :, 3] = 255
    scale, left, bottom = _frame(pic, size)

    def px(x):
        return (np.asarray(x, float) - left) * scale

    def py(z):
        return size - 1 - (np.asarray(z, float) - bottom) * scale

    # the grid: lines at whole multiples of the grid from the Linear's own point (0, 0)
    span = size / scale
    for axis in (0, 1):
        start = left if axis == 0 else bottom
        first = int(np.floor(start / pic.grid))
        for k in range(first, first + int(span / pic.grid) + 2):
            v = k * pic.grid
            p = int(round(float(px(v) if axis == 0 else py(v))))
            if not 0 <= p < size:
                continue
            colour = GRID_HEAVY if k % pic.heavy == 0 else GRID
            if axis == 0:
                img[:, p, :3] = colour
            else:
                img[p, :, :3] = colour
    for kind, ln in pic.fills:
        _fill(img, np.column_stack([px([q[0] for q in ln]), py([q[1] for q in ln])]), FILLS.get(kind, GRID_HEAVY))
    order = sorted(pic.lines, key=lambda kl: 0 if kl[0] in DASHED else 1)  # (the built lines over the dashed)
    for kind, ln in order:
        pts = np.column_stack([px([q[0] for q in ln]), py([q[1] for q in ln])])
        _stroke(img, pts, COLOURS.get(kind, COLOURS["base"]), 1.2 if kind in DASHED else 2.4,
                dash=(9.0, 7.0) if kind in DASHED else None)  # fmt: skip
    return img


def _fill(img, pts, colour) -> None:
    """A closed outline (pixels) filled in: every pixel whose middle lies inside (even-odd)."""
    size = img.shape[0]
    x0, y0 = np.floor(pts.min(axis=0)).astype(int)
    x1, y1 = np.ceil(pts.max(axis=0)).astype(int)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, size - 1), min(y1, size - 1)
    if x1 < x0 or y1 < y0:
        return
    gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
    inside = np.zeros(gx.shape, bool)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        if abs(by - ay) < 1e-12:
            continue
        crosses = (ay > gy) != (by > gy)
        at = ax + (gy - ay) * (bx - ax) / (by - ay)
        inside ^= crosses & (gx < at)
    img[gy[inside], gx[inside], :3] = colour


def _stroke(img, pts, colour, half_width, dash=None) -> None:
    """A polyline painted into img (pixels): every pixel within half_width of it; dash: (on, off) lengths."""
    size = img.shape[0]
    done = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        length = float(np.hypot(*(b - a)))
        if length < 1e-9:
            continue
        n = max(int(length * 2.0), 2)
        t = np.linspace(0.0, 1.0, n)
        along = done + t * length
        done += length
        if dash is not None:
            t = t[(along % (dash[0] + dash[1])) < dash[0]]
        q = a[None, :] + (b - a)[None, :] * t[:, None]
        r = int(np.ceil(half_width))
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if dx * dx + dy * dy > half_width * half_width + 0.5:
                    continue
                x = np.round(q[:, 0]).astype(int) + dx
                y = np.round(q[:, 1]).astype(int) + dy
                ok = (x >= 0) & (x < size) & (y >= 0) & (y < size)
                img[y[ok], x[ok], :3] = colour


def of(project, name: str) -> Picture:
    """The picture of a cross-section by its name (a project's own, or a preset)."""
    from . import profiles

    prof = profiles.get(project, name) or profiles.preset(name, project)
    if prof is None:
        raise KeyError(f"There is no cross-section called “{name}”")
    return picture(project, xsections.recipe(project, prof))
