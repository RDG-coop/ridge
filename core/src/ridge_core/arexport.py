"""The design taken to the site in augmented reality (0.26, Fen 261204: "get our model onto
augmented reality on the ipad / iphone"; accuracy "only needs to be experiential, ±5 feet").

Two files, for two ways of standing in the design:

* **A USDZ** for Apple's own AR viewer (Files or Messages on an iPhone or iPad: tap the file, then
  AR). Blender writes it (ridge_blender.ar): the model as it shows there, in meters, its origin at a
  **standing point** on the ground with an arrow pointing north, so on site you stand at that
  point, put the model down at your feet and turn it until the arrow points north. No app, no
  account; placed by hand, so it is as good as where you stand and how you turn it.
* **A trimmed IFC** for site apps that place a model by GPS or a marker (`site_ifc`, both apps):
  GAMMA AR first (it reads IFC, places by markers or two known points, free to try), Trimble
  SiteVision second (survey-grade GPS, a subscription and Trimble's antenna). The file is the
  state as it is now, standalone, georeferenced as the project is, holding only what is built:
  the ending terrain, hardscape, plants and objects; no drawings, analyses, operations, point
  clouds or the terrain it replaced.

Neither has been tried on a device from here: the files are checked (valid IFC; a USDZ Blender
reads back), the rest is for the site."""

from __future__ import annotations

from pathlib import Path

from . import plants, states, terrain

APPS = "GAMMA AR (reads IFC; markers or two known points), or Trimble SiteVision (GPS; a subscription)"
PHONE_TRIANGLES = 500_000  # about what Apple's viewer still moves smoothly on a recent phone
# 0.47 (Fen 261210: "the USDZ didnt seem to work ... I'd love to get at least a tabletop version going"): the
# USDZ full size on site, or a model for a table at a scale. Apple's viewer stands a model on its lowest point (the
# bottom of its bounding box), not on its origin, so a full-size model on sloping ground floats by however far its
# lowest point lies below where you stand; a tabletop model sits on the table whatever its origin.
SIZES = (("200", "Tabletop 1:200"), ("100", "Tabletop 1:100"), ("500", "Tabletop 1:500"),
         ("full", "Full size, on site"))  # fmt: skip
FLOAT_WARN_FT = 1.0


def size_scale(key: str) -> float:
    """The model's scale for a size key ("full": 1)."""
    return 1.0 if key == "full" else 1.0 / float(key)


def site_ifc(project, sid, path) -> dict:
    """Write state sid as a trimmed standalone IFC for a site AR app. Returns {"path", "kept":
    {what: how many}, "dropped": {what: how many}, "bytes"}."""
    from . import phases

    copy = states.flatten(project, sid)
    m = copy.model
    dropped = {}

    def drop(el, what):
        phases.remove_element(copy, el)
        dropped[what] = dropped.get(what, 0) + 1

    for el in list(m.by_type("IfcAnnotation")):  # context drawings, operations, analyses, section lines, surveys
        drop(el, "drawings and settings")
    shown = {el.id() for el in terrain.terrain_view(copy, states.BASE, "FINISHED").values()}
    for el in list(terrain.surfaces(copy)):
        if el.id() not in shown:
            drop(el, "terrain the design replaced")
    for el in list(m.by_type("IfcEarthworksElement")):
        drop(el, "earthworks")
    for rel in list(m.by_type("IfcRelationship")):  # (a group or a list left with nothing in it)
        for attr in ("RelatedObjects", "RelatedElements"):
            if hasattr(rel, attr) and not getattr(rel, attr):
                m.remove(rel)
                break
    copy.forget()
    kept = {
        "terrain tiles": len(terrain.surfaces(copy)),
        "plants": len(plants.plants(copy)),
        "hardscape": len(m.by_type("IfcPavement")),
        "objects": sum(
            1 for el in m.by_type("IfcElement")
            if not el.is_a("IfcGeographicElement") and not el.is_a("IfcPavement")
        ),
    }  # fmt: skip
    path = Path(path)
    copy.save(path)
    return {"path": path, "kept": kept, "dropped": dropped, "bytes": path.stat().st_size}


def said(result) -> str:
    """What was written, in a line."""
    kept = ", ".join(f"{n} {what}" for what, n in result["kept"].items() if n)
    mb = result["bytes"] / 1e6
    return f"{result['path'].name} written ({mb:.1f} MB): {kept or 'nothing built yet'}. Open it in {APPS}"


def standing_marker(radius: float = 0.5) -> tuple:
    """(points, faces) of the mark at the standing point, in meters, flat on the ground: a ring to
    stand in and an arrow pointing north (+Y), so the model can be turned to the compass on site."""
    import math

    pts, faces = [], []
    n = 24
    for k in range(n):
        a = 2 * math.pi * k / n
        pts.append((radius * math.cos(a), radius * math.sin(a), 0.0))
        pts.append((radius * 0.82 * math.cos(a), radius * 0.82 * math.sin(a), 0.0))
    for k in range(n):
        o0, i0, o1, i1 = 2 * k, 2 * k + 1, 2 * ((k + 1) % n), 2 * ((k + 1) % n) + 1
        faces.append((o0, o1, i1, i0))
    b = len(pts)
    w = radius * 0.16
    pts += [(-w, radius * 1.1, 0.0), (w, radius * 1.1, 0.0), (w, radius * 2.4, 0.0), (-w, radius * 2.4, 0.0),
            (-w * 3, radius * 2.4, 0.0), (w * 3, radius * 2.4, 0.0), (0.0, radius * 3.2, 0.0)]  # fmt: skip
    faces += [(b, b + 1, b + 2, b + 3), (b + 4, b + 5, b + 6)]
    return pts, faces
