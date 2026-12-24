"""Refresh: regenerate everything derived from what you've authored.

Terrain first (from the phase's operations: TINs and pads), then anything draped on it
(plants, ground-following objects). Only changed tiles are rewritten, and states whose
inputs are unchanged are skipped. Both hosts' Refresh command ends here.

Refresh works on one phase (the one being edited). Later phases are left as they are
and show as out of date (regrade.stale) until refreshed themselves; earlier phases are
rebuilt first only when asked (upstream "previous" or "all").
"""

from __future__ import annotations

from contextlib import contextmanager

from . import log, objects, phases, plants, states
from . import regrade as regrading
from .progress import Progress


@contextmanager
def _step(what: str):
    """One of Refresh's late steps: said to the diagnostics file before it starts, and how long it took when that
    was more than a second. 0.105.48 (Fen 261224: "a long hang when saving a QGIS file"): its file had "Started:
    Save" and, 92 seconds later, "Saved", with the progress bar at "Putting plants and objects on the terrain":
    everything from there to the end of Refresh was one step, and nothing said which part of it took the time."""
    log.started(what)
    with log.timed(f"Refresh: {what}", slow=1.0):
        yield


def refresh(
    project, sid: str | None = None, upstream: str | None = None, phase: str | None = None, progress=None
) -> dict:
    """Regrade the phase of sid (or `phase`; every phase if neither is given), then re-drape.
    progress: fn(percent, text) or a Progress, told how far it has got.

    Returns {"terrain": {sid: stats}, "redraped": {state name: n}, "stale": [phase ids]}."""
    progress = Progress.of(progress)
    pid = phase or (phases.phase_of_state(project, sid) if sid else None)
    from . import terrain_display

    # (0.79.0, Fen 261216: the Existing phase kept its grid after the mesh changed) Terrain Precision is the whole
    # site's: graded with other settings than now, every phase is regraded, not only this one
    graded_with = terrain_display.grading_key(project)
    if upstream is None and terrain_display.graded_with(project) != graded_with:
        upstream = "all"  # (a file graded before 0.79 too, once: it may hold an earlier phase graded otherwise)
    report = {
        "terrain": regrading.regrade(project, pid, upstream=upstream, progress=progress.part(0, 0.9)),
        "redraped": {},
    }
    terrain_display.set_graded_with(project, graded_with)
    progress(0.9, "Putting plants and objects on the terrain")
    for s in states.states(project):
        if s["id"] not in report["terrain"]:
            continue  # another phase: untouched
        # objects arrive at whatever height they were modelled: always put ground-following ones on
        # grade (instant when there are none)
        with _step(f"objects put on the ground ({s['name']})"):
            objects.redrape(project, s["id"])
        t = report["terrain"].get(s["id"], {})
        if t.get("skipped") and not t.get("written") and not t.get("removed"):
            continue  # terrain unchanged: plants are already on grade (placed on it when added)
        with _step(f"plants put on the ground ({s['name']})"):
            report["redraped"][s["name"]] = plants.redrape(project, s["id"])
    from . import stations

    with _step("the alignments written"):
        report["alignments"] = stations.write_alignments(project)  # derived: each Linear's IfcAlignment
    from . import hardscape

    with _step("the hardscape's bodies written"):
        report["hardscape"] = hardscape.write_bodies(project)  # derived: each Base hardscape's Body (0.12)
    from . import retaining

    with _step("the retaining walls' bodies written"):
        report["walls"] = retaining.write_bodies(project)  # derived: each Base Linear's retaining walls (0.34)
    with _step("which phases are stale"):
        report["stale"] = regrading.stale(project)
    progress.done("Terrain refreshed")
    return report
