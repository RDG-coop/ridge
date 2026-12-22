"""Keeping the IFC valid for other software (buildingSMART's validation service, 261120).

RDG ran a Ridge file through buildingSMART's validation service. Ridge's own reading was never
affected, but other software expects these, so every save puts them right. Each step is safe to
run any number of times and changes nothing on a file that is already right.

* The header names the exchange (ReferenceView), Ridge as the originating system
  ("Company - Application - Version") and the file's own name.
* Every geometric representation context of the project carries the same georeferencing
  (GRF001): the plan context had none.
* A cut (IfcEarthworksCut, a feature that removes material) is attached to the terrain it cuts
  with IfcRelVoidsElement and is not placed in the site by itself (IfcFeatureElement
  NotContained, IfcEarthworksCut.VoidsElements).
* Lines have no point repeated straight after itself (GEM112).
* A triangulated face set marked closed really is closed: each edge used by exactly two
  triangles, once in each direction (GEM001); otherwise it is marked open.
* Shapes and colors nothing uses any more are removed (IfcShapeModel WR11, IFC106).
* Every element and annotation is placed in the site (SPS005, SPS007), including those of an
  iteration only (0.11: they used to be taken out of it; with no shape of their own they draw
  nothing). Cuts and anything that is part of another element are left as they are.

Units: new projects are drawn in international feet (0.11.1), whose names PJS001 accepts. Files
from before, drawn in US survey feet ("square / cubic US survey foot", which PJS001 rejects: the
names are right, buildingSMART's table only lists the international foot), are left as they are.
"""

from __future__ import annotations

from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid
import ifcopenshell.util.element
import numpy as np

from . import __version__
from . import log as ridge_log
from .pset_cache import cached_pset

ORGANISATION = "Regenerative Design Group"
VIEW = "ReferenceView"


def tidy(project, path=None) -> dict:
    """Every step below, before a save. Returns what was changed (counts), for tests and logs."""
    m = project.model
    steps = (
        ("header", lambda: header(m, path or project.path)),
        ("firm", lambda: _firm(project)),  # (0.104.2: the firm and the author, as set in General)
        ("georeferencing", lambda: share_georeferencing(m)),
        ("cuts", lambda: attach_cuts(project)),
        ("lines", lambda: dedupe_lines(m)),
        ("closed", lambda: check_closed(m)),
        ("orphans", lambda: remove_orphans(m)),
        ("contained", lambda: contain_all(project)),
        ("paths", lambda: no_computer_paths(project)),
    )
    done = {}
    for name, step in steps:  # each on its own: one failing never stops the others (or the save)
        try:
            done[name] = step()
        except Exception as e:
            ridge_log.caught(e, f"tidying the IFC before saving ({name})")
    return {k: v for k, v in done.items() if v}


def _firm(project) -> int:
    from . import firm

    return firm.write(project)


def no_computer_paths(project) -> int:
    """Context features that carry the whole path of the file they were read from keep only its name (0.56.3:
    written until then by QGIS's import, `context_read.source_name`), and a layer's own field holding a computer's
    folder path is emptied (`context_read.no_folders`). Returns how many values were changed; none the second
    time."""
    from .context_read import no_folders, source_name

    n = 0
    for pset in project.model.by_type("IfcPropertySet"):
        if pset.Name == "Ridge_Attributes":  # a layer's own fields (Fen 261213: "sure blank them")
            gone = {}
            for prop in pset.HasProperties or ():
                was = prop.NominalValue.wrappedValue if prop.NominalValue is not None else None
                if isinstance(was, str) and no_folders(was) != was:
                    gone[prop.Name] = ""
            if gone:
                for rel in pset.DefinesOccurrence or ():
                    for el in rel.RelatedObjects or ():
                        n += len(gone)
                        project.set_pset(
                            el, "Ridge_Attributes", dict(gone)
                        )  # (a copy: the call empties what it is given)
            continue
        if pset.Name != "Ridge_Source":
            continue
        for prop in pset.HasProperties or ():
            if prop.Name != "SourceFile" or prop.NominalValue is None:
                continue
            was = str(prop.NominalValue.wrappedValue or "")
            now = source_name(was)
            if now != was:
                for rel in pset.DefinesOccurrence or ():
                    for el in rel.RelatedObjects or ():
                        project.set_pset(el, "Ridge_Source", {"SourceFile": now})
                        n += 1
    return n


def contain_all(project) -> int:
    """Put every element and annotation that is in no spatial structure into the site (SPS005,
    SPS007), unless it is a cut (it voids the terrain) or part of another element (aggregated or
    nested). Returns how many."""
    m = project.model
    site = project.site
    if site is None:
        return 0
    loose = []
    for el in list(m.by_type("IfcElement")) + list(m.by_type("IfcAnnotation")):
        if el.is_a("IfcFeatureElement") or getattr(el, "ContainedInStructure", None):
            continue
        if getattr(el, "Decomposes", None) or getattr(el, "Nests", None) or getattr(el, "AdheresToElement", None):
            continue
        loose.append(el)
    if loose:
        ifcopenshell.api.run("spatial.assign_container", m, products=loose, relating_structure=site)
    return len(loose)


def header(model, path=None) -> int:
    h = model.header
    want = {
        "description": (f"ViewDefinition [{VIEW}]",),
        "originating_system": f"{ORGANISATION} - Ridge - {__version__}",
        "name": Path(path).name if path else "",
    }
    changed = 0
    if tuple(h.file_description.description) != want["description"]:
        h.file_description.description = want["description"]
        changed += 1
    for attr in ("originating_system", "name"):  # (0.104.2: the organization is the firm's: firm.write)
        if want[attr] and getattr(h.file_name, attr) != want[attr]:
            setattr(h.file_name, attr, want[attr])
            changed += 1
    return changed


def share_georeferencing(model) -> int:
    """The same map conversion on every context of the project (each its own copy, as an
    IfcMapConversion has one source context)."""
    convs = model.by_type("IfcMapConversion")
    if not convs:
        return 0
    first = convs[0]
    n = 0
    for ctx in model.by_type("IfcGeometricRepresentationContext"):
        if ctx.is_a("IfcGeometricRepresentationSubContext") or getattr(ctx, "HasCoordinateOperation", None):
            continue
        info = {k: v for k, v in first.get_info(recursive=False).items() if k not in ("id", "type")}
        copy = model.create_entity("IfcMapConversion", **info)
        copy.SourceCRS = ctx
        n += 1
    return n


def attach_cuts(project) -> int:
    """Each of Ridge's cuts voids the terrain tile it removes most from, and isn't in the
    site's containment (only elements that exist on their own are)."""
    n = 0
    for el in project.model.by_type("IfcEarthworksCut"):
        if cached_pset(el, "Ridge_Earthworks"):  # others' cuts: left as they are
            n += attach_cut(project, el)
    return n


def attach_cut(project, el) -> int:
    from . import earthworks

    m = project.model
    n = 0
    if getattr(el, "ContainedInStructure", None):
        ifcopenshell.api.run("spatial.unassign_container", m, products=[el])
        n += 1
    if getattr(el, "VoidsElements", None):
        return n
    host = earthworks.terrain_under(project, el)
    if host is None:  # said in the log; validation will name it too
        ridge_log.caught(RuntimeError(f"{el.Name}: no terrain tile under it"), "attaching a cut to the terrain")
        return n
    m.create_entity(
        "IfcRelVoidsElement",
        GlobalId=ifcopenshell.guid.new(),
        Name="Cut",
        RelatingBuildingElement=host,
        RelatedOpeningElement=el,
    )
    return n + 1


def _tolerance(model) -> float:
    ctx = next((c for c in model.by_type("IfcGeometricRepresentationContext") if c.Precision), None)
    return max(float(ctx.Precision) if ctx else 1e-5, 1e-6)


def dedupe_lines(model) -> int:
    """No point straight after a point at the same place (within the context's precision), in
    lines made of straight segments (arcs are left alone)."""
    tol = _tolerance(model)
    n = 0
    for curve in model.by_type("IfcIndexedPolyCurve"):
        pts = curve.Points
        if pts is None or len(model.get_inverse(pts)) > 1:
            continue  # a point list shared with another curve: leave it
        coords = np.asarray(pts.CoordList, float)
        segs = curve.Segments
        if segs is not None and len(segs) == 0:
            # 0.51 (second review; Site A had 13): files tidied before 0.51 can hold a line whose list of
            # segments is empty, which the schema forbids (a line all of whose points were at one place lost
            # every segment here). No list at all means "straight through every point", which is what it was.
            curve.Segments = segs = None
            n += 1
        if segs is not None and any(not s.is_a("IfcLineIndex") for s in segs):
            continue
        if segs is None:
            order = np.arange(len(coords))
            parts = [order]
        else:
            parts = [np.asarray(s.wrappedValue, int) - 1 for s in segs]
        new_parts, changed = [], False
        for idx in parts:
            if len(idx) < 2:
                new_parts.append(idx)
                continue
            step = np.linalg.norm(np.diff(coords[idx], axis=0), axis=1)
            keep = np.r_[True, step > tol]
            if not keep.all() and int(keep.sum()) >= 2:  # (a line all at one place is left as it is: 0.51)
                changed = True
                idx = idx[keep]
            new_parts.append(idx)
        if not changed:
            continue
        if segs is None:
            pts.CoordList = coords[new_parts[0]].tolist()
        else:
            curve.Segments = [model.createIfcLineIndex((idx + 1).tolist()) for idx in new_parts if len(idx) >= 2]
        n += 1
    return n


def is_closed(coords, triangles) -> bool:
    """Each edge used by exactly two triangles, once in each direction."""
    t = np.asarray(triangles, int)
    if not len(t):
        return False
    directed = np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    if len(np.unique(directed, axis=0)) != len(directed):
        return False  # an edge used twice in the same direction
    undirected = np.sort(directed, axis=1)
    _, counts = np.unique(undirected, axis=0, return_counts=True)
    return bool((counts == 2).all())


def check_closed(model) -> int:
    n = 0
    for fs in model.by_type("IfcTriangulatedFaceSet"):
        if fs.Closed and not is_closed(fs.Coordinates.CoordList, fs.CoordIndex):
            fs.Closed = False
            n += 1
    return n


def remove_orphans(model) -> int:
    """Shape representations no product, type or shape aspect uses, and colors and shading no
    style uses (left behind when a shape or a style was replaced)."""
    n = 0
    for rep in list(model.by_type("IfcShapeRepresentation")):
        if model.get_total_inverses(rep) == 0:
            ifcopenshell.util.element.remove_deep2(model, rep)
            n += 1
    for cls in ("IfcSurfaceStyleShading", "IfcSurfaceStyleRendering", "IfcColourRgb"):
        for e in list(model.by_type(cls, include_subtypes=False)):
            if model.get_total_inverses(e) == 0:
                model.remove(e)
                n += 1
    return n
