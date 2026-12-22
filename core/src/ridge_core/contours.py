"""Contour classes: RDG's standard rule set, shared by QGIS (rule-based style) and Blender
(one collection per class), so both apps show the same contours by the same names.

Each contour line carries its elevation, ELEV; the classes pick lines by it:

    1' Contours    ELEV % 1 = 0 and not ELEV % 5 = 0     (on)
    2' Contours    ELEV % 2 = 0 and not ELEV % 5 = 0
    5' Contours    ELEV % 5 = 0                           (on)
    10' Contours   ELEV % 10 = 0
    50' Contours   ELEV % 50 = 0

Classes overlap on purpose (a 10' line is also a 5' line), exactly like the QGIS rules: switch
classes on and off to choose the contour levels shown. Contours are traced a hair below each
level (LEVEL_NUDGE), so ground lying exactly at a level (a flat area between two breaks at
the same height) is wrapped by its contour instead of being crossed at random.

0.70.0 (Fen 261215: "the contours are weird on flat hardscape at a contour's elevation", "we'd fixed this ...
shifting the contour cut just slightly downwards, which apparently Civil does"): the nudge alone was a ten-
thousandth, and where two designs meet (a landing at 1044.00 and the path beside it) the ground differs from the
level by a few thousandths, so the 1044 contour zig-zagged along the landing's edge. Ground within LEVEL_SNAP of a
level is now traced as lying on it (and so, with the nudge, just above it): the contour wraps the flat, as in
Civil 3D. Only where the line is drawn: no height is changed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FIELD = "ELEV"
LEVEL_NUDGE = 1e-4  # project units: contours are traced this far below each level
LEVEL_SNAP = 0.01  # project units: ground this near a level is traced as lying on it (0.70.0, Fen 261215)
SNAP_KEY = "ContourSnap"  # Ridge_Project: the person's own (0.77.0, Fen 261216: "expose that setting under Advanced
# Terrain"), in project units; LEVEL_SNAP when not set
SNAP_TIP = (
    "How far below each level contours are traced, so ground lying at a level (a flat landing at 1044.00) is "
    "wrapped by its contour instead of grazed along its edge, as Civil 3D does. Larger wraps more of a nearly flat "
    "area; 0 traces exactly at the level"
)


def snap(project) -> float:
    """How far below each level contours are traced, in project units (Advanced (Terrain); LEVEL_SNAP unless set)."""
    from .pset_cache import cached_pset

    if project is None:
        return LEVEL_SNAP
    v = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get(SNAP_KEY)
    try:
        return max(0.0, float(v)) if v is not None else LEVEL_SNAP
    except (TypeError, ValueError):
        return LEVEL_SNAP


def set_snap(project, value: float) -> None:
    v = float(value)
    if not 0.0 <= v <= 1.0:
        raise ValueError("The contour offset must be between 0 and 1")
    project.set_pset(project.ifc_project, "Ridge_Project", {SNAP_KEY: v})


@dataclass(frozen=True)
class ContourClass:
    every: float  # the interval the class shows
    exclude_every: float | None  # lines also in this coarser interval belong elsewhere
    default_on: bool

    def label(self, unit: str = "'") -> str:
        return f"{self.every:g}{unit} Contours"

    def expression(self) -> str:
        """The QGIS rule, in RDG's own form."""
        e = f'"{FIELD}" % {self.every:g} = 0'
        if self.exclude_every:
            return f'({e}) AND NOT ("{FIELD}" % {self.exclude_every:g} = 0)'
        return e

    def members(self, levels) -> np.ndarray:
        """Mask of the contour levels in this class."""
        lev = np.round(np.asarray(levels, float), 6)
        on = _multiple(lev, self.every)
        if self.exclude_every:
            on &= ~_multiple(lev, self.exclude_every)
        return on


def _multiple(lev, every):
    return np.isclose(np.mod(lev + every / 2, every) - every / 2, 0.0, atol=1e-6)


def is_major(levels, major: float) -> np.ndarray:
    """0.31 (Fen 261205): which contour levels are major (a multiple of the major interval); the rest are
    minor."""
    lev = np.asarray(levels, float)
    if major <= 0:
        return np.zeros(len(lev), bool)
    q = lev / float(major)
    return np.abs(q - np.round(q)) < 1e-6


ROWS = ("major", "minor")  # 0.31: the two kinds of contour the panel and both apps show


class ContourClasses:
    """RDG's standard contour classes, in drawing order (finest first)."""

    CLASSES = (
        ContourClass(1, 5, True),
        ContourClass(2, 5, False),
        ContourClass(5, None, True),
        ContourClass(10, None, False),
        ContourClass(50, None, False),
    )

    @classmethod
    def all(cls) -> tuple[ContourClass, ...]:
        return cls.CLASSES

    @staticmethod
    def unit_symbol(project) -> str:
        return " m" if project is not None and project.length_unit.is_metric else "'"

    @staticmethod
    def round_levels(levels, step: float) -> np.ndarray:
        """Levels traced a nudge below are reported as the level itself."""
        return np.round(np.asarray(levels, float) / step) * step
