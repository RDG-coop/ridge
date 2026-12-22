"""Grading profiles: a base and sides, cut and fill slopes separate (design: docs/briefs: design-grading-engine).

A profile is the cross-section a grading operation (an Area or an Alignment) uses: a flat **base**
(its width; an Alignment's base is centered on its armature, an Area's is an optional bench outside
its edge) and **sides** that rise at 1:run in cut and fall at 1:run in fill (Civil 3D's grading
criteria: cut and fill slopes separate). Profiles have names and are shared: many operations can
use one.

In the IFC (4.3's own profile system) each profile is two ``IfcOpenCrossProfileDef``, "<name>
(cut)" and "<name> (fill)": widths (the half base, then the side), slopes (0, then the side's
angle) and a **tag** on each point, "Armature", "BaseEdge" and "TopOfSlope". Points with the same
tag joined along an armature are the rails (Civil 3D: point codes joined into feature lines). The
inputs (base width, runs, side width) are on the cut profile's ``Ridge_Profile``.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace

import numpy as np

from .pset_cache import cached_pset

TAGS = ("Armature", "BaseEdge", "TopOfSlope")
PSET = "Ridge_Profile"
SIDE_WIDTH = 50.0  # the side's width recorded in the IFC when it daylights (a design limit, not a result)


@dataclass(frozen=True)
class Profile:
    name: str
    base_width: float = 0.0  # full width; a Linear's base is centred on the armature
    cut_run: float = 3.0  # cut side: 1 up in cut_run across
    fill_run: float = 3.0  # fill side: 1 down in fill_run across
    side_width: float = 0.0  # 0: the sides daylight; > 0: they stop at this width (Linear's Fixed width)
    # 0.10.0 (part B): named points on each side, from the line outward: ((tag, width, slope %), ...);
    # none: a flat base of base_width (one point, EdgeOfBase); right none: the same as left
    left: tuple = ()
    right: tuple = ()
    # 0.34 (xsections.py): the recipe it was compiled from (JSON), the (side, tag) of pieces that stop at the
    # next station, and its retaining walls ((side, tag, where, piece index), ...)
    recipe: str = field(default="", compare=False)
    stops: frozenset = frozenset()
    walls: tuple = ()
    tapers: tuple = ()  # (0.39) (side, tag, distance, "end" | "start"): pieces that taper over a distance

    def with_base_width(self, width: float) -> Profile:
        """The same cross-section at another base width (its points' widths scaled to it)."""
        if not self.left or self.base_width <= 0:
            return replace(self, base_width=float(width))
        f = float(width) / self.base_width
        scale = lambda pts: tuple((t, w * f, s) for t, w, s in pts)  # noqa: E731
        return replace(self, base_width=float(width), left=scale(self.left), right=scale(self.right))

    def curve(self, side: str = "cut") -> np.ndarray:
        """The profile as a connected curve (h across, v up) from the armature outward: the half
        base, then the side to the width shown (the side width, or 3 × the run for a daylighting
        side). Mirrored for the other side of an Alignment."""
        run = self.cut_run if side == "cut" else self.fill_run
        w = self.side_width or 3.0 * run
        sign = 1.0 if side == "cut" else -1.0
        h0 = self.base_width / 2.0
        return np.array([[0.0, 0.0], [h0, 0.0], [h0 + w, sign * w / run]])

    def surface(self, d: np.ndarray, edge_z: np.ndarray, ground: np.ndarray) -> np.ndarray:
        """Heights at horizontal distance d beyond the base edge (edge height edge_z), against the
        ground: cut keeps the lower of the ground and the rising cut side, fill the higher of the
        ground and the falling fill side (daylight); with a side width, nothing beyond it changes."""
        cut = edge_z + d / max(self.cut_run, 1e-6)
        fill = edge_z - d / max(self.fill_run, 1e-6)
        z = np.where(ground > edge_z, np.minimum(ground, cut), np.maximum(ground, fill))
        if self.side_width > 0:
            z = np.where(d > self.side_width, ground, z)
        return z

    def reach(self, dz: float) -> float:
        """How far beyond the base edge the sides can reach for a height difference dz."""
        if self.side_width > 0:
            return self.side_width
        return max(self.cut_run, self.fill_run) * abs(dz)


# Presets (Fen 261122: crown and swale included; a cross-section editor comes later). Always in the
# Cross-section dropdown; stored in the IFC once chosen.
PRESETS = (
    Profile("Crown 6', 2%", 6.0, 3.0, 3.0, left=(("EdgeOfPath", 3.0, -2.0),)),
    Profile("Cross slope 6', 2%", 6.0, 3.0, 3.0, left=(("EdgeOfPath", 3.0, 2.0),),
            right=(("EdgeOfPath", 3.0, -2.0),)),
    Profile("Swale 2' bottom, 1' deep, 1:3", 8.0, 3.0, 3.0,
            left=(("SwaleBottom", 1.0, 0.0), ("SwaleTop", 3.0, 100.0 / 3.0))),
)  # fmt: skip


def preset(name: str, project=None) -> Profile | None:
    """A preset, as a recipe (0.34): its tags those of a cross-section made in the list."""
    p = next((p for p in PRESETS if p.name == name), None)
    return compiled(project, p) if p is not None else None


def compiled(project, prof: Profile) -> Profile:
    """A cross-section through its recipe (0.34): its own, or its points read as one (xsections.infer)."""
    from . import xsections

    return xsections.profile_of(project, prof.name, xsections.recipe(project, prof))


def daylight(run: float, name: str | None = None) -> Profile:
    """The profile a 0.8.5 pad becomes: no base, cut and fill at the pad's one slope."""
    return Profile(name or f"Daylight 1:{run:g}", 0.0, float(run), float(run))


# ---------- in the IFC ----------


def _defs(project) -> dict:
    """{name: (cut def, fill def or None)} of the project's profiles."""
    out = {}
    for d in project.model.by_type("IfcOpenCrossProfileDef"):
        p = cached_pset(d, PSET)
        if p and p.get("Name"):
            out.setdefault(p["Name"], [d, None])[0] = d
    for d in project.model.by_type("IfcOpenCrossProfileDef"):
        nm = d.ProfileName or ""
        if nm.endswith(" (fill)") and nm[: -len(" (fill)")] in out:
            out[nm[: -len(" (fill)")]][1] = d
    return {k: tuple(v) for k, v in out.items()}


def names(project) -> list[str]:
    return sorted(_defs(project))


def choices(project) -> list[str]:
    """The Cross-section dropdown: the project's, then the presets it hasn't stored yet."""
    have = names(project)
    return have + [p.name for p in PRESETS if p.name not in have]


def get(project, name: str) -> Profile | None:
    d = _defs(project).get(name)
    if d is None:
        return None
    p = cached_pset(d[0], PSET)
    pts = json.loads(p["Points"]) if p.get("Points") else {}
    side = lambda k: tuple((str(t), float(w), float(sl)) for t, w, sl in pts.get(k) or ())  # noqa: E731
    stored = Profile(
        name,
        float(p.get("BaseWidth") or 0.0),
        float(p.get("CutRun") or 3.0),
        float(p.get("FillRun") or 3.0),
        float(p.get("SideWidth") or 0.0),
        side("left"),
        side("right"),
        recipe=p.get("Recipe") or "",
    )
    if stored.side_width > 0:  # (a Linear's Fixed width from before 0.10: kept as it is)
        return stored
    return compiled(project, stored)


def save(project, prof: Profile) -> Profile:
    """Write (or update) a profile by name, as IFC 4.3 open cross profiles (see the module text)."""
    m = project.model
    if prof.recipe:  # (a recipe that no longer says what prof is, after replace(...): read from its points instead)
        from . import xsections

        again = xsections.profile_of(project, prof.name, xsections.recipe(project, prof))
        if (again.left, again.right, again.base_width, again.cut_run, again.fill_run) != (
            prof.left,
            prof.right,
            prof.base_width,
            prof.cut_run,
            prof.fill_run,
        ):
            prof = replace(prof, recipe="", stops=frozenset(), walls=(), tapers=())
    have = _defs(project).get(prof.name)
    side = prof.side_width or SIDE_WIDTH
    pts = prof.left or (("BaseEdge", max(prof.base_width / 2.0, 0.0), 0.0),)
    tags = ["Armature", *[t for t, _w, _s in pts[:-1]], "BaseEdge", "TopOfSlope"]
    for k, (kind, run) in enumerate((("cut", prof.cut_run), ("fill", prof.fill_run))):
        widths = [max(w, 0.0) for _t, w, _s in pts] + [side]
        slopes = [math.atan(sl / 100.0) for _t, _w, sl in pts] + [
            (1.0 if kind == "cut" else -1.0) * math.atan(1.0 / max(run, 1e-6))
        ]
        d = have[k] if have else None
        if d is None:
            name = f"{prof.name} ({kind})"
            d = m.createIfcOpenCrossProfileDef("CURVE", name, True, widths, slopes, tags, None)
        else:
            d.Widths, d.Slopes, d.Tags = widths, slopes, tags
        if kind == "cut":
            project.set_pset(
                d,
                PSET,
                {
                    "Name": prof.name,
                    "BaseWidth": float(prof.base_width),
                    "CutRun": float(prof.cut_run),
                    "FillRun": float(prof.fill_run),
                    "SideWidth": float(prof.side_width),
                    "Recipe": prof.recipe or None,
                    "Points": json.dumps(
                        {"left": [list(q) for q in prof.left], "right": [list(q) for q in prof.right]}
                    )
                    if prof.left
                    else None,
                },
            )
    project.forget("profiles")
    return prof


def free_name(project, name: str) -> str:
    """name, or "name (2)", "name (3)" … the first no profile has."""
    if get(project, name) is None:
        return name
    n = 2
    while get(project, f"{name} ({n})") is not None:
        n += 1
    return f"{name} ({n})"


def rename(project, old: str, new: str) -> None:
    """Rename a profile, and every Area and Alignment that uses it with it (the shape is unchanged)."""
    if old == new:
        return
    d = _defs(project).get(old)
    if d is None:
        raise KeyError(f"No profile called {old}")
    if get(project, new) is not None:
        raise ValueError(f"There is already a profile called {new}")
    from . import grading

    users = grading.profile_users(project, old)
    project.set_pset(d[0], PSET, {"Name": new})
    d[0].ProfileName = f"{new} (cut)"
    if d[1] is not None:
        d[1].ProfileName = f"{new} (fill)"
    for el in users:
        project.set_pset(el, grading.PSETS[grading.kind_of(el)], {"Profile": new})
    _stations_say(project, old, new)
    project.forget("profiles")


def _stations_say(project, old: str, new: str) -> None:
    """Every station that starts the cross-section old now starts new ("": none) (0.34: a rename or a delete)."""
    from . import grading, stations

    for el in grading.elements(project, grading.LINEAR):
        for key, rec in stations.records(el).items():
            if (rec or {}).get("section") == old:
                rec = dict(rec, section=new) if new else {k: v for k, v in rec.items() if k != "section"}
                project.set_pset(el, stations.PSET, {key: json.dumps(rec, sort_keys=True)})


def remove(project, name: str) -> int:
    """A cross-section taken out of the project (0.34). Its Areas and Alignments get the default one, its
    stations none. Returns how many Areas and Alignments used it."""
    from . import grading, xsections

    users = xsections.users(project, name)
    for el in grading.profile_users(project, name):
        k = grading.kind_of(el)
        project.set_pset(el, grading.PSETS[k], {"Profile": ensure(project, grading.default_profile(project, k))})
    _stations_say(project, name, "")
    import ifcopenshell.api

    for d in _defs(project).get(name, ()):
        if d is None:
            continue
        for inv in list(project.model.get_inverse(d)):
            if inv.is_a("IfcProfileProperties") or inv.is_a("IfcPropertySetDefinition"):
                ifcopenshell.api.run("pset.remove_pset", project.model, product=d, pset=inv)
        project.model.remove(d)
    project.forget("profiles")
    project.forget("stale")
    return len(users)


def ensure(project, prof: Profile) -> str:
    """The name of a stored profile equal to prof (made if there is none). Returns its name."""
    have = get(project, prof.name)
    if have is None or have != prof:
        if have is not None:  # the same name with other values: a new name, never overwrite
            prof = replace(prof, name=free_name(project, prof.name))
        save(project, prof)
    return prof.name
