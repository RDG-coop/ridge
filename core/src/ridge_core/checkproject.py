"""Check project (0.104.2; the outside review of 0.102.0: "nothing tells the designer the file itself is
healthy"): what is wrong with the open project's IFC, in plain words, and Fix where that is safe.

The checks, each said whether it passed:
* **The IFC schema**, as buildingSMART's validation checks it (IfcOpenShell's validator, its WHERE rules included).
* **Ridge's own properties** as its profile declares them (`profile.undeclared`).
* **The source files** (the DEM, the point clouds) found on this computer (`sources.missing`).
* **Nothing pointing at what was deleted**: a Ridge property holding an element's id that is no longer in the file.
* **The ground waiting for a Refresh** (`regrade.stale`).
* **What Save tidies** (shapes and styles nothing uses, closed solids that aren't): said, and done by Fix.

Fix does only what every Save does (`housekeeping.tidy`); everything else is said with what to do. A check that
fails to run is said as such, never as a pass.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from . import log

OK, WARN, PROBLEM, COULD_NOT = "ok", "warning", "problem", "could not check"
GUID = re.compile(r"^[0-9A-Za-z_$]{22}$")
SHOWN = 12  # the first few of a long list said; the count says the rest
WORDS = {"georeferencing": "the map conversion shared", "cuts": "cuts attached", "lines": "repeated points taken out",
         "closed": "solids marked closed that weren't", "orphans": "shapes and styles nothing used",
         "contained": "elements put in the site", "paths": "computer paths taken out"}  # fmt: skip


@dataclass
class Check:
    title: str
    state: str
    lines: list = field(default_factory=list)


def run(project) -> list[Check]:
    """Every check, in order."""
    out = []
    for title, fn in (("The IFC schema", _schema), ("Ridge's own properties", _profile),
                      ("The source files", _sources), ("Nothing pointing at what was deleted", _dangling),
                      ("The ground", _ground), ("What Save tidies", _tidy)):  # fmt: skip
        try:
            out.append(fn(project, title))
        except Exception as e:  # never silently: a check that didn't run is said
            log.caught(e, f"Check project: {title}")
            out.append(Check(title, COULD_NOT, [f"{type(e).__name__}: {e}"]))
    return out


def summary(checks) -> str:
    bad = [c for c in checks if c.state != OK]
    if not bad:
        return f"Check project: all {len(checks)} checks passed"
    return "Check project: " + "; ".join(f"{c.title.lower()}: {c.state}" for c in bad)


def fix(project) -> str:
    """What Save does to keep the file valid, done now (said in words)."""
    from . import housekeeping

    done = housekeeping.tidy(project)
    done.pop("header", None)  # (the file's name and Ridge's version: written at every save, not a fix)
    done.pop("firm", None)
    if not done:
        return "Nothing to fix that Ridge can fix by itself"
    return "Fixed: " + ", ".join(f"{WORDS.get(k, k)} ({v})" for k, v in done.items()) + " (kept at the next Save)"


def page(project, checks, app: str) -> str:
    """The report as a page in the browser (Ridge's cache): its address."""
    from . import helpdocs

    colour = {OK: "#2a7a2a", WARN: "#a06000", PROBLEM: "#b02020", COULD_NOT: "#666"}
    parts = [f"<p>{html.escape(summary(checks))}.</p>"]
    for c in checks:
        parts.append(f"<h2>{html.escape(c.title)}: <span style='color:{colour[c.state]}'>{c.state}</span></h2>")
        if c.lines:
            parts.append("<ul>" + "".join(f"<li>{html.escape(str(x))}</li>" for x in c.lines) + "</ul>")
    return helpdocs._page(f"check-project-{app}.html", "Ridge: Check project", "\n".join(parts)).as_uri()


# ---------- the checks ----------


def _few(items, what) -> list:
    items = list(items)
    more = len(items) - SHOWN
    return items[:SHOWN] + ([f"... and {more} more {what}"] if more > 0 else [])


def _schema(project, title) -> Check:
    import logging

    import ifcopenshell.validate

    class Collect(logging.Handler):
        def __init__(self):
            super().__init__()
            self.lines = []

        def emit(self, record):
            self.lines.append(record.getMessage().splitlines()[0][:200])

    logger = logging.getLogger("ridge.checkproject.schema")
    logger.propagate = False
    handler = Collect()
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    ifcopenshell.validate.validate(project.model, logger, express_rules=False)
    if not handler.lines:
        return Check(title, OK, ["The file is valid IFC 4.3: other software reads it as Ridge wrote it"])
    return Check(title, PROBLEM, [f"{len(handler.lines)} problem(s); the first:"] + _few(handler.lines, "problems"))


def _profile(project, title) -> Check:
    from . import profile

    bad = profile.undeclared(project.model)
    if not bad:
        return Check(title, OK, ["Every Ridge property is one Ridge knows"])
    return Check(title, WARN, ["Properties this Ridge doesn't know (written by a newer Ridge, or by hand):"]
                 + _few(bad, "properties"))  # fmt: skip


def _sources(project, title) -> Check:
    from . import sources

    every = sources.all_sources(project)
    missing = sources.missing(project)
    if not every:
        return Check(title, OK, ["The project refers to no source files"])
    if not missing:
        return Check(title, OK, [f"All {len(every)} found on this computer"])
    where = "General › Point Clouds, or the DEM's row in Terrain, can point Ridge at it"
    return Check(title, WARN, [f"{s.label} ({s.name}) is not found: {where}" for s in missing])


def _dangling(project, title) -> Check:
    m = project.model
    ids = {e.GlobalId for e in m.by_type("IfcRoot")}
    gone = []
    for pset in m.by_type("IfcPropertySet"):
        if not (pset.Name or "").startswith("Ridge_"):
            continue
        for p in pset.HasProperties or ():
            v = getattr(getattr(p, "NominalValue", None), "wrappedValue", None)
            if isinstance(v, str) and GUID.match(v) and v not in ids:
                owner = next((r.RelatedObjects[0] for r in pset.DefinesOccurrence or () if r.RelatedObjects), None)
                who = f"{owner.is_a()} “{owner.Name or ''}”" if owner is not None else "a property set"
                gone.append(f"{who}: {pset.Name}.{p.Name} points at {v}, no longer in the file")
    if not gone:
        return Check(title, OK, ["Every element Ridge's properties name is in the file"])
    return Check(title, WARN, _few(gone, "references") + ["Ridge passes each over; set it again in its options"])


def _ground(project, title) -> Check:
    from . import phases, regrade

    out = regrade.stale(project, max_age=0.0)
    if not out:
        return Check(title, OK, ["Every phase's ground is as its operations say"])
    names = {p["id"]: p["name"] for p in phases.phases(project)}
    return Check(title, WARN, [f"{names.get(pid, pid)}: changed since its last Refresh (Refresh builds it)"
                               for pid in out])  # fmt: skip


def _tidy(project, title) -> Check:
    from . import housekeeping

    m = project.model
    unused = sum(1 for r in m.by_type("IfcShapeRepresentation") if m.get_total_inverses(r) == 0)
    sets = m.by_type("IfcTriangulatedFaceSet")
    not_closed = sum(1 for fs in sets if fs.Closed and not housekeeping.is_closed(fs.Coordinates.CoordList,
                                                                                   fs.CoordIndex))  # fmt: skip
    if not unused and not not_closed:
        return Check(title, OK, ["Nothing to tidy"])
    lines = []
    if unused:
        lines.append(f"{unused} shape(s) nothing uses (left when a shape was replaced)")
    if not_closed:
        lines.append(f"{not_closed} solid(s) marked closed that aren't")
    return Check(title, WARN, lines + ["Fix, or the next Save, tidies them"])
