"""The draw order of the major elements (0.105.26, Fen 261222: "under general there could be a draw order list for
major elements where the order matters. So for example terrain would be at the bottom, then hardscape, then contours
lines, then plants and objects over the contours and buildings would be at the top with nothing over them. Right now
contours come through buildings and its very confusing. And then ... certain context points could be brought all
the way to the front as exceptions, like the property boundary").

One list, bottom to top, kept with the project (Ridge_Project.DrawOrder; the same in every design state: a setting
of the view). Each app keeps to it in its own way:

* QGIS draws its layers in this order (`roles_of`: which layers are of which kind).
* Blender draws in three dimensions, where what is in front hides what is behind; the order says what a line drawn
  on the ground is hidden by when it lies inside something drawn above it (a contour inside a building's outline
  is not drawn: `above`).

A context layer ticked Always show above (`beneath.above`) is in front of all of it, whatever the order.
Display only.
"""

from __future__ import annotations

import json

from .pset_cache import cached_pset

KINDS = (  # (key, what the list shows), bottom to top: Ridge's own order
    ("terrain", "Terrain"),
    # (0.105.48, Fen 261224: "add the point clouds to the draw order, and put them between hardscape and terrain")
    ("pointclouds", "Point clouds"),
    ("hardscape", "Hardscape"),
    ("contours", "Contours"),
    ("planting", "Plants and planting areas"),
    ("objects", "Entourage and objects"),
    ("structures", "Structures"),
)
DEFAULT = tuple(k for k, _label in KINDS)
LABELS = dict(KINDS)


ROLES = {  # which of QGIS's layers (by their role) are of which kind; the terrain's are those named "terrain:..."
    "hardscape": ("hardscape_seams", "hardscape_panels", "hardscape", "retaining_walls"),
    "contours": ("terrain:new_contours", "contours:overlay", "contours:finished", "contours:existing"),
    "planting": (
        "plants",
        "plant_lines",
        "plant_canopy",
        "plant_outlines",
        "planting_area_plants",
        "planting_areas",
        "ground_rings",
        "scan_trunks",
    ),  # fmt: skip
    "structures": ("buildings",),
}


def kind_of_role(role: str) -> str:
    """The kind a layer of this role is of ("" for one of no kind: it is drawn over them all)."""
    role = str(role or "")
    for kind, roles in ROLES.items():
        if role in roles:
            return kind
    if role.startswith(("object", "entourage")):
        return "objects"
    if role.startswith("terrain:"):
        return "terrain"
    if role.startswith("survey:"):  # (0.105.48: a point cloud's layer)
        return "pointclouds"
    return ""


def order(project) -> list:
    """The kinds, bottom to top. One the project's list does not name (a file from before it) takes Ridge's place
    for it."""
    try:
        got = json.loads((cached_pset(project.ifc_project, "Ridge_Project") or {}).get("DrawOrder") or "[]")
    except (TypeError, ValueError):
        got = []
    out = [k for k in got if k in LABELS]
    out = list(dict.fromkeys(out))
    for k in DEFAULT:
        if k not in out:
            at = next((n for n, x in enumerate(out) if DEFAULT.index(x) > DEFAULT.index(k)), len(out))
            out.insert(at, k)
    return out


def set_order(project, kinds) -> bool:
    """Keep an order (bottom to top). Returns whether it changed."""
    new = [k for k in dict.fromkeys(kinds) if k in LABELS]
    if set(new) != set(DEFAULT):
        raise ValueError("The draw order names every kind once")
    if new == order(project):
        return False
    project.set_pset(
        project.ifc_project, "Ridge_Project", {"DrawOrder": "" if new == list(DEFAULT) else json.dumps(new)}
    )
    return True


def move(project, kind: str, step: int) -> bool:
    """A kind moved towards the top (+1) or the bottom (-1). Returns whether it moved."""
    now = order(project)
    if kind not in now:
        raise KeyError(kind)
    i = now.index(kind)
    j = i + (1 if step > 0 else -1)
    if not 0 <= j < len(now):
        return False
    now[i], now[j] = now[j], now[i]
    return set_order(project, now)


def above(project, kind: str) -> list:
    """The kinds drawn over this one."""
    now = order(project)
    return now[now.index(kind) + 1 :] if kind in now else []


def over(project, a: str, b: str) -> bool:
    """Whether kind a is drawn over kind b."""
    now = order(project)
    return a in now and b in now and now.index(a) > now.index(b)


def said(project, kind: str) -> str:
    """What a kind is drawn over and under, in words (the list's line for the row picked)."""
    now = order(project)
    if kind not in now:
        return ""
    i = now.index(kind)
    if i == 0:
        return f"{LABELS[kind]}: drawn under everything else in the list"
    if i == len(now) - 1:
        return f"{LABELS[kind]}: drawn over everything else in the list"
    return f"{LABELS[kind]}: drawn over {LABELS[now[i - 1]]}, under {LABELS[now[i + 1]]}"


def rows(project) -> list:
    """[(key, label)] as the list shows them: the top one first, as layers are listed."""
    return [(k, LABELS[k]) for k in reversed(order(project))]
