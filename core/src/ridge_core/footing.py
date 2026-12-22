"""A retaining wall's bottom, footing and batter (0.59.0, Fen 261213), for both kinds of wall: the Retaining Wall
operation (wallop.solid) and a cross-section's wall piece (retaining._one_wall).

* **Embedment depth**: from the lowest ground in front of the wall (the downhill side, its Bottom of Wall) down to
  the bottom of its footing (or of the wall, with no footing). "Depth of embedment ... from the lowest terrain point
  in front of the wall (the downhill side) to bottom of footing".
* **The bottom is level**: "it would have to be flat at all places, so it would either have to be stepped or
  totally flat". **Flat**: one level for the whole wall (the lowest ground in front, less the embedment). **Stepped**
  (the default): level runs, each a whole number of step heights below the highest, never above the ground in front
  less the embedment; a riser where it steps, the lower run carried over the step.
* **Footing**: its depth (thickness), its toe (how far it reaches past the face, in front) and its heel (past the
  back). The wall stands on it. None (depth 0) by default.
* **Batter**: the face (the lower side's) leans back into the wall, this many feet across for each 100 up; its top
  never thinner than a tenth of the wall.

Display and quantities only: none of it changes the graded ground.
"""

from __future__ import annotations

import numpy as np

BOTTOMS = (("stepped", "Stepped"), ("flat", "Flat"))


def bottom(front, embedment: float, mode: str, step: float) -> np.ndarray:
    """The level bottom along a wall (local heights per sample): front the ground in front at each sample (NaN where
    there is none), less the embedment; Flat: its lowest, everywhere; Stepped: in steps of `step` down from the
    highest, each at or below the ground in front less the embedment there."""
    front = np.asarray(front, float)
    need = front - float(embedment)
    ok = np.isfinite(need)
    if not ok.any():
        return need
    low = float(np.min(need[ok]))
    if mode == "flat" or step <= 0:
        return np.full(len(front), low)
    high = float(np.max(need[ok]))
    lev = high - np.ceil((high - need) / step - 1e-6) * step  # (a whole number of steps below the highest)
    return np.where(ok, np.minimum(lev, need), low)


def rows(top, bottom_, top_stepped: bool) -> list:
    """The wall's rows along it, with a riser wherever a level steps: [(sample, top, bottom)]. Between two samples a
    stepped top holds the higher of the two, the bottom the lower (the step stands on the side that keeps the wall
    whole: never above the ground in front, never below its top); at a sample whose two sides differ, two rows."""
    n = len(top)
    if n == 0:
        return []
    top, bottom_ = np.asarray(top, float), np.asarray(bottom_, float)

    def between(k):  # the interval from k to k + 1
        t = max(top[k], top[k + 1]) if top_stepped else None
        return t, min(bottom_[k], bottom_[k + 1])

    out = []
    for k in range(n):
        left = between(k - 1) if k > 0 else None
        right = between(k) if k < n - 1 else None
        sides = [s for s in (left, right) if s is not None]
        seen = []
        for t, b in sides:
            row = (k, top[k] if t is None else t, b)
            if not seen or abs(seen[-1][1] - row[1]) > 1e-9 or abs(seen[-1][2] - row[2]) > 1e-9:
                seen.append(row)
        out += seen
    return out


def batter_tops(inner, outer, top, base, batter_pct, low_inner, whole=False):
    """Where the faces stand at the top, the lower side's leaning back by the batter (feet across per 100 up).
    whole: the whole wall leans, its thickness kept and its foot where it was drawn: the Retaining Wall operation,
    which grades the ground behind to meet its top (0.61.0, Fen 261214: "The face's foot stays where it is and its
    top leans back ... the slope behind is regraded"). Otherwise (a cross-section's wall, Fen 261208: "its back and
    its foot stay") the face alone, never to within a tenth of the wall's thickness of the other face."""
    inner, outer = np.asarray(inner, float), np.asarray(outer, float)
    across = outer - inner
    thick = np.maximum(np.hypot(*across.T), 1e-9)
    low_inner = np.asarray(low_inner, bool)
    lean = lean_at(top, base, batter_pct)
    if whole:
        shift = across * (lean / thick * np.where(low_inner, 1.0, -1.0))[:, None]
        return inner + shift, outer + shift
    lean = np.minimum(lean, 0.9 * thick) / thick
    return (inner + across * np.where(low_inner, lean, 0.0)[:, None],
            outer - across * np.where(low_inner, 0.0, lean)[:, None])  # fmt: skip


def lean_at(top, base, batter_pct):
    """How far the wall's top stands back from its foot: the batter (feet across per 100 up) over its height."""
    rise = np.maximum(np.asarray(top, float) - np.asarray(base, float), 0.0)
    return np.asarray(batter_pct, float) / 100.0 * rise


def settings(prm, num) -> dict:
    """A wall's bottom, footing and batter from its settings (num(key, lo) reads a length, at least lo). The
    embedment of a wall from 0.57.0 is its Foundation depth."""
    embedment = num("WallEmbedment") or num("WallFoundation")  # (a wall from 0.57.0: its Foundation depth)
    mode = str(prm.get("WallBottom") or "stepped")
    return {"embedment": embedment, "bottom": mode if mode in ("stepped", "flat") else "stepped",
            "bottom_step": num("WallBottomStep", 0.1), "footing_depth": num("WallFootingDepth"),
            "toe": num("WallToe"), "heel": num("WallHeel"),
            "batter": float(prm.get("WallBatter") or 0.0)}  # fmt: skip
