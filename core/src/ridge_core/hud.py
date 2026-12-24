"""The HUD (0.16, Fen 261124): click something in the map or the 3D view, and its basic settings come
up next to the cursor, to change there and then without finding it in the panel.

Described once here for both apps: what a click picked (a Target: a plant, a Pad or Linear, one of
a Linear's stations or vertices, a hardscape item, a Planting Area), the settings it shows (the
item's own options as the panel has them, without anything Advanced), and changing one. Each app
only draws it (QGIS: a small floating box; Blender: a popup panel)."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from . import panel

VERTEX = "vertex"


# The panel section that holds each kind of thing a click picks (0.105.40, Fen 261223: click for options shows the
# thing's section alone in the panel, in both apps). A station and a vertex have none of their own.
SECTION_OF = {"plants": "planting", "operations": "operations", "stations": "operations", "hardscape": "hardscape",
              "planting_areas": "planting_areas"}  # fmt: skip


@dataclass(frozen=True)
class Target:
    """What a click picked: the list it belongs to (panel list keys, or "vertex") and its id there
    (a plant kind's GlobalId for a plant; "guid#key" for a station, "guid#index" for a vertex)."""

    key: str
    ident: str
    title: str = ""
    plant: str = ""  # a plant: the one clicked (its status buttons change it)

    @property
    def guid(self) -> str:
        return self.ident.split("#", 1)[0]

    @property
    def part(self) -> str:
        return self.ident.split("#", 1)[1] if "#" in self.ident else ""


def is_advanced(f) -> bool:
    return "advanced" in (f.group or "").lower()


def basic(view):
    """view without anything Advanced: the HUD's fields; its summary and first line kept, and only
    the status buttons (the rest stay in the panel)."""
    if view is None:
        return None
    return replace(
        view,
        fields=[(f, v) for f, v in view.fields if not is_advanced(f)],
        lines=list(view.lines[:1]),
        buttons=[(a, label) for a, label in view.buttons if a.startswith("status_")],
        sublist="",
    )


def whole(view):
    """view with every field and line, Advanced too (0.105.30, Fen 261223: "For info mode, Id always like to see all
    the options"; it was `basic`); the buttons still only the status ones, and no list inside it: those need the
    panel's own rows (Blender's box draws the panel's rows themselves, QGIS's box only fields)."""
    if view is None:
        return None
    return replace(view, buttons=[(a, label) for a, label in view.buttons if a.startswith("status_")], sublist="")


def vertex_view(project, sid, guid, index):
    """One vertex of a Pad or Alignment: its height (true elevation) when the line keeps its own
    heights (Keep Z); otherwise a line saying where its heights come from."""
    from . import grading

    el = project.model.by_guid(guid)
    prm = grading.params(el)
    pts = np.asarray(prm["points"], float)
    v = panel.OptionsView(length=panel.unit_text(project))
    i = int(index)
    if not 0 <= i < len(pts):
        v.lines.append("That vertex is no longer there")
        return v
    z = float(pts[i, 2]) + float(project.origin[2])
    zmode = str(prm.get("ZMode") or "")
    if zmode == "keep":
        v.fields.append((panel.Field("Z", "Height", "float", "This vertex's height (true elevation)", -1e5, 1e5,
                                     0.1, 2, unit=v.length), round(z, 3)))  # fmt: skip
        v.lines.append(f"Vertex {i + 1} of {len(pts)} on {grading.tag_of(el)} {el.Name or ''}".strip())
    else:
        how = {"plane": "its elevation and slope", "project": "the terrain under it, plus the offset",
               "profile": "its profile: change them at its stations"}.get(zmode, "its settings")  # fmt: skip
        v.lines.append(
            f"Vertex {i + 1}: {z:.2f} {v.length}. Its height comes from {how} (Heights: Keep Z to type it)"
        )
    return v


def set_vertex(project, sid, guid, index, z_true) -> str:
    """Give one vertex a height (true elevation); returns the GlobalId now holding the change."""
    from . import grading

    el = project.model.by_guid(guid)
    pts = np.array(grading.params(el)["points"], float)
    pts[int(index), 2] = float(z_true) - float(project.origin[2])
    return grading.edit(project, el, sid, coords=pts).GlobalId


def nearest(points_xy, xy, tolerance):
    """The index of the point of points_xy nearest xy, if within tolerance (else None)."""
    pts = np.asarray(points_xy, float).reshape(-1, 2)
    if not len(pts):
        return None
    d = np.hypot(pts[:, 0] - xy[0], pts[:, 1] - xy[1])
    i = int(np.argmin(d))
    return i if d[i] <= tolerance else None
