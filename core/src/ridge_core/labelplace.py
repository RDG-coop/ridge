"""Labels put where they don't overlap (0.44, Fen 261210: "sometimes the station labels get jumbled. Can they be setup
so they dont overlap, and so they have a leader from the top line of text ... to the station itself?").

On the screen, in pixels, for each redraw: each label has a point it belongs to and a box (its width and height).
Labels are placed one after another (the most important first): each takes the first spot around its point, nearer
before further, where its box meets none already placed and none of the points; when nothing is free it goes where it
meets the fewest. Blender draws with it (labels.py); QGIS does the same with its own labeling engine (styles).
Pure Python, no app imports.
"""

from __future__ import annotations

from dataclasses import dataclass

# Around the point, in the order tried: above and to the right first (where a leader from the top line reads well),
# then the other sides. (dx, dy) multiply the step; y up.
DIRECTIONS = ((1, 1), (-1, 1), (1, 0), (-1, 0), (1, -1), (-1, -1), (0, 1), (0, -1))


@dataclass
class Placed:
    """A label's box once placed: lower-left corner (x, y), its size, and whether it moved off its first spot."""

    x: float
    y: float
    w: float
    h: float
    moved: bool = False

    def box(self, pad: float = 0.0) -> tuple:
        return (self.x - pad, self.y - pad, self.x + self.w + pad, self.y + self.h + pad)


def _overlap(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _corner(px, py, w, h, dx, dy, d) -> tuple:
    """The box's lower-left corner for a spot d out from the point in direction (dx, dy)."""
    x = px + d if dx > 0 else (px - d - w if dx < 0 else px - w / 2.0)
    y = py + d if dy > 0 else (py - d - h if dy < 0 else py - h / 2.0)
    return x, y


def place(labels, step: float = 6.0, rings: int = 6, pad: float = 2.0, taken=()) -> list:
    """labels: [((x, y) its point, (w, h) its box)], most important first. taken: boxes already on the screen
    ((x0, y0, x1, y1)) to keep clear of. Returns a Placed for each, in the same order."""
    boxes = [tuple(b) for b in taken]
    points = [(float(p[0]), float(p[1])) for p, _s in labels]
    dots = [(x - 2.0, y - 2.0, x + 2.0, y + 2.0) for x, y in points]  # (no label over another's point)
    out = []
    for (p, (w, h)), _dot in zip(labels, dots):
        px, py = float(p[0]), float(p[1])
        best = None
        for ring in range(1, rings + 1):
            d = step * ring
            for dx, dy in DIRECTIONS:
                x, y = _corner(px, py, w, h, dx, dy, d)
                cand = (x, y, x + w, y + h)
                hit = sum(_overlap(cand, b) for b in boxes) + sum(_overlap(cand, q) for q in dots)
                if best is None or hit < best[0]:
                    best = (hit, x, y, ring > 1 or (dx, dy) != DIRECTIONS[0])
                if hit == 0.0:
                    break
            if best[0] == 0.0:
                break
        _hit, x, y, moved = best
        placed = Placed(x, y, float(w), float(h), moved)
        boxes.append(placed.box(pad))
        out.append(placed)
    return out


def leader(point, placed: Placed, first_line_h: float) -> tuple:
    """The leader's two ends: from the point to the nearest end of the label's top line (the station's id), at the
    middle of that line's height."""
    px, py = float(point[0]), float(point[1])
    y = placed.y + placed.h - first_line_h / 2.0
    x = placed.x if abs(placed.x - px) <= abs(placed.x + placed.w - px) else placed.x + placed.w
    return (px, py), (x, y)
