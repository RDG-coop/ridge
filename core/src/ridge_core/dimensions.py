"""Dimensions while drawing (0.17, Fen 261124: "where the dimensions of each side are visible and
pressing tab cycles through the dimensions so you can manually input them, as well as the angle"),
as CAD's dynamic input does it. The logic of Blender's drawing tool, here so it is tested without
a window (QGIS has its own: the Advanced Digitizing floater, which Ridge switches on).

Two shapes:
- **Line** (an Alignment, or a Pad's outline point by point): from the last point to the cursor, its
  Length and Angle (degrees counter-clockwise from east, as CAD measures it).
- **Rectangle**: from its first corner to the cursor, its Width, Depth and Angle (its turn).
- **Rectangle from three points** (0.25): one side by two clicks (its Length), then how far it
  reaches from that side (its Depth), on the cursor's side: a box at any angle.
- **Rectangle from its centre** (0.100.0, Fen 261220: Crop project, "draw a rectangle from a center point"):
  the centre, then a corner: its Width and Depth, square to the map.

Tab moves between the fields; typing puts a value in the active one and holds it there (the cursor
still sets the others, and which side a held length goes); Backspace takes a character off; a
click (or Enter) places the point with the held values. All lengths are in project units (feet)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

LINE, RECT, RECT3, CENTRED = "line", "rect", "rect3", "centred"
FIELDS = {LINE: ("Length", "Angle"), RECT: ("Width", "Depth", "Angle"), RECT3: ("Length", "Depth"),
          CENTRED: ("Width", "Depth")}  # fmt: skip


def rectangle_from_three(a, b, m, depth=None) -> list:
    """The Site A of the rectangle with one side from a to b, reaching as far from that side
    as m is (or depth), on m's side of it: QGIS's "rectangle from 3 points (distance)", so a box can
    sit at any angle (0.25, Fen 261204)."""
    a, b, m = (np.array(p, float)[:2] for p in (a, b, m))
    side = b - a
    length = float(np.hypot(*side))
    if length <= 0:
        return [tuple(a)] * 4
    u = side / length
    w = np.array([-u[1], u[0]])
    off = float((m - a) @ w)
    d = abs(off) if depth is None else abs(float(depth))
    reach = (1.0 if off >= 0 else -1.0) * d * w
    return [tuple(a), tuple(b), tuple(b + reach), tuple(a + reach)]


def _num(text):
    try:
        return float(text)
    except ValueError:
        return None


@dataclass
class DimInput:
    shape: str = LINE
    points: list = field(default_factory=list)  # placed points (x, y), project units
    cursor: tuple = (0.0, 0.0)
    active: int = 0  # the field Tab is on
    typed: str = ""  # what is being typed into the active field
    held: dict = field(default_factory=dict)  # {field: value} typed and held
    done: bool = False

    @property
    def fields(self):
        return FIELDS[self.shape]

    # ---- input

    def tab(self, back=False):
        """The next field (the typed value is held first)."""
        self._hold()
        self.active = (self.active + (-1 if back else 1)) % len(self.fields)

    def type(self, ch: str):
        if ch in "0123456789.-" and len(self.typed) < 16:
            self.typed += ch

    def backspace(self):
        if self.typed:
            self.typed = self.typed[:-1]
        else:
            self.held.pop(self.fields[self.active], None)  # (nothing typed: let the cursor set it again)

    def _hold(self):
        v = _num(self.typed) if self.typed else None
        if v is not None:
            if self.fields[self.active] != "Angle":
                v = abs(v) if self.shape in (RECT, CENTRED) else v
            self.held[self.fields[self.active]] = v
        self.typed = ""

    def click(self):
        """Place the point the dimensions show now. Returns True when the shape is finished (a
        rectangle's second corner)."""
        self._hold()
        if not self.points:
            self.points.append(tuple(map(float, self.cursor)))
        elif self.shape == RECT3:
            if len(self.points) == 1:
                self.points.append(tuple(self.preview()[1]))
                self.active = 1  # (its Depth next)
                self.held = {}
                return False
            self.points = [tuple(p) for p in self.preview()]
            self.done = True
        else:
            if self.shape in (RECT, CENTRED):
                self.points = [tuple(p) for p in self.preview()]
                self.done = True
            else:
                self.points.append(tuple(self.preview()[-1]))
        self.held = {}
        self.active = 0
        return self.done

    def undo(self):
        if self.points:
            self.points.pop()
        self.held, self.typed = {}, ""

    # ---- what is drawn

    def values(self) -> dict:
        """The fields' values now: held, typed (the active one) or from the cursor."""
        out = {}
        if not self.points:
            return out
        a = np.array(self.points[-1] if self.shape == LINE else self.points[0], float)
        m = np.array(self.cursor, float)
        if self.shape == RECT3:
            if len(self.points) == 1:
                out = {"Length": float(np.hypot(*(m - a))), "Depth": 0.0}
            else:
                b = np.array(self.points[1], float)
                c = rectangle_from_three(a, b, m)
                out = {"Length": float(np.hypot(*(b - a))), "Depth": float(np.hypot(*(np.array(c[2]) - b)))}
        elif self.shape == CENTRED:
            out = {"Width": 2.0 * abs(float(m[0] - a[0])), "Depth": 2.0 * abs(float(m[1] - a[1]))}
        elif self.shape == LINE:
            d = m - a
            out = {"Length": float(np.hypot(*d)), "Angle": math.degrees(math.atan2(d[1], d[0])) % 360.0}
        else:
            th = math.radians(self._value("Angle", 0.0))
            u, v = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)])
            d = m - a
            out = {"Width": abs(float(d @ u)), "Depth": abs(float(d @ v)), "Angle": self._value("Angle", 0.0)}
        for k in self.fields:
            if k in self.held:
                out[k] = self.held[k]
        if self.typed and _num(self.typed) is not None:
            out[self.fields[self.active]] = _num(self.typed)
        return out

    def _value(self, k, default):
        if self.typed and self.fields[self.active] == k and _num(self.typed) is not None:
            return _num(self.typed)
        return self.held.get(k, default)

    def preview(self) -> list:
        """The shape as it would be placed now: a line's points (with the next one), or a
        rectangle's Site A."""
        if not self.points:
            return [tuple(self.cursor)]
        v = self.values()
        if self.shape == RECT3:
            a, m = np.array(self.points[0], float), np.array(self.cursor, float)
            if len(self.points) == 1:  # its first side: toward the cursor, as long as held (or as far)
                d = m - a
                n = float(np.hypot(*d))
                return [tuple(a), tuple(a + (d / n) * v["Length"] if n > 0 else a)]
            if self.done:
                return [tuple(p) for p in self.points]
            return rectangle_from_three(a, self.points[1], m, v["Depth"])
        if self.shape == CENTRED:
            if self.done:
                return [tuple(p) for p in self.points]
            c = np.array(self.points[0], float)
            hw, hd = v["Width"] / 2.0, v["Depth"] / 2.0
            return [(c[0] - hw, c[1] - hd), (c[0] + hw, c[1] - hd), (c[0] + hw, c[1] + hd), (c[0] - hw, c[1] + hd)]
        if self.shape == LINE:
            a = np.array(self.points[-1], float)
            th = math.radians(v["Angle"])
            nxt = a + v["Length"] * np.array([math.cos(th), math.sin(th)])
            return [*self.points, tuple(nxt)]
        a = np.array(self.points[0], float)
        th = math.radians(v["Angle"])
        u, w = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)])
        d = np.array(self.cursor, float) - a
        su = 1.0 if d @ u >= 0 else -1.0  # (a held length goes the cursor's way)
        sv = 1.0 if d @ w >= 0 else -1.0
        b = a + su * v["Width"] * u
        c = b + sv * v["Depth"] * w
        return [tuple(a), tuple(b), tuple(c), tuple(a + sv * v["Depth"] * w)]

    def labels(self, unit="ft") -> list:
        """[(text, where (x, y), active)]: each side's length at its middle, the angle at the
        corner it turns from; the active field shows what is typed, in brackets."""
        if not self.points:
            return []
        v = self.values()
        pts = [np.array(p, float) for p in self.preview()]

        def text(k):
            if k == self.fields[self.active]:
                shown = self.typed if self.typed else _fmt(v[k], k)
                return f"[{shown}{'°' if k == 'Angle' else ' ' + unit}]"
            return f"{_fmt(v[k], k)}{'°' if k == 'Angle' else ' ' + unit}" + (" ●" if k in self.held else "")

        out = []
        if self.shape == CENTRED:
            a, b, c, _d = pts
            out.append((text("Width"), tuple((a + b) / 2), self.fields[self.active] == "Width"))
            out.append((text("Depth"), tuple((b + c) / 2), self.fields[self.active] == "Depth"))
        elif self.shape == RECT3:
            out.append((text("Length"), tuple((pts[0] + pts[1]) / 2), self.fields[self.active] == "Length"))
            if len(pts) == 4:
                out.append((text("Depth"), tuple((pts[1] + pts[2]) / 2), self.fields[self.active] == "Depth"))
        elif self.shape == LINE:
            a, b = pts[-2], pts[-1]
            out.append((text("Length"), tuple((a + b) / 2), self.fields[self.active] == "Length"))
            out.append((text("Angle"), tuple(a), self.fields[self.active] == "Angle"))
            for p, q in zip(pts[:-2], pts[1:-1]):  # the sides already placed: their lengths
                out.append((f"{_fmt(float(np.hypot(*(q - p))), 'Length')} {unit}", tuple((p + q) / 2), False))
        else:
            a, b, c, d = pts
            out.append((text("Width"), tuple((a + b) / 2), self.fields[self.active] == "Width"))
            out.append((text("Depth"), tuple((b + c) / 2), self.fields[self.active] == "Depth"))
            out.append((f"{_fmt(v['Width'], 'Width')} {unit}", tuple((c + d) / 2), False))
            out.append((f"{_fmt(v['Depth'], 'Depth')} {unit}", tuple((d + a) / 2), False))
            out.append((text("Angle"), tuple(a), self.fields[self.active] == "Angle"))
        return out

    def finished_points(self) -> list:
        """The points to keep: a rectangle's corners, or the line's placed points."""
        return [tuple(p) for p in self.points]


def _fmt(v, k):
    return f"{v:.1f}" if k == "Angle" else f"{v:.2f}"
