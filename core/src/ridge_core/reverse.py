"""Reverse an Alignment's direction (0.64.0, Fen 261215: "can there be an option to reverse which direction they
start in? Keeping all the stations the same, just flipping the origin to the other side?").

Nothing on the ground moves: the line's points run the other way, so station 0 (its Start station) is at the other
end, and every station keeps its place on the ground, numbered from the new start. What was set by direction is
set again so it stays where it was:

* a station at a number: at its place from the other end; one at a vertex: its offset along the line the other way;
* each corner's fillet: held by the corner itself (a station's fillet held "from here on", which would now run the
  other way, becomes its corners' own);
* the cross-section: its left and right swapped (a mirrored copy where it isn't symmetric), the one at the start
  now the last station's, and a station put at the new end holding the one the start had;
* the profile (Heights: Profile): a slope "from the point before" moves to the station that is now before it, and
  where that can't say the same, the height it made;
* left and right: the line as the base's edge, the paving along it set to one side, its own stations; stairs' from
  and to.

Afterwards the design is compared with what it was (its base's outline and heights); if they differ the change is
taken back and said. Retaining walls are not reversed yet (their faces, ends and tapers by station)."""

from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import shapely

from . import kinds, log

SAME_FT = 0.01  # the design's heights the same within this (feet)


class ReverseError(kinds.OperationError):
    """It can't be reversed so that nothing moves (plain words)."""


def _swap_lr(v):
    return {"left": "right", "right": "left"}.get(v, v)


def snapshot(project, el, sid):
    """What the design is (to compare after): points inside its base, their heights, its base's outline."""
    from . import grading
    from .sampling import GradeSampler

    d = grading.Design(project, el, GradeSampler(project, sid).sample)
    region = d.region
    x0, y0, x1, y1 = region.bounds
    n = 40
    gx, gy = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    xy = xy[shapely.contains_xy(region.buffer(-0.05 * max(region.length / 200.0, 0.01)), xy[:, 0], xy[:, 1])]
    line = np.asarray(d.arm.line.coords, float)[:, :2]
    xy = np.vstack([xy, line]) if len(xy) else line
    return region, xy, np.asarray(d.base_z(xy), float), float(d.arm.line.length)


def differs(project, el, sid, before) -> str:
    """ "" when the design is what it was, else what differs (plain words)."""
    region0, xy, z0, _length = before
    region1, _xy, z1, _l = snapshot(project, el, sid)
    ft = 0.3048 / project.length_unit.metres
    extra = float(shapely.symmetric_difference(region0, region1).area)
    if extra > max(0.005 * float(region0.area), 0.5 * ft * ft):
        return f"its base would move ({extra:.1f} sq of its outline)"
    from . import grading
    from .sampling import GradeSampler

    z1 = np.asarray(grading.Design(project, el, GradeSampler(project, sid).sample).base_z(xy), float)
    ok = np.isfinite(z0) & np.isfinite(z1)
    if ok.any() and float(np.abs(z0[ok] - z1[ok]).max()) > SAME_FT * ft:
        return f"its heights would change (by up to {float(np.abs(z0[ok] - z1[ok]).max()):.2f})"
    return ""


def reverse(project, el, sid, profile_heights=False):
    """Reverse an Alignment in sid. profile_heights: every slope set by station kept as the height it makes (the
    second try, when moving the slopes along doesn't keep the profile). Returns the element holding it."""
    from . import grading, hardscape, profiles, stations, wallop
    from .sampling import GradeSampler

    if grading.kind_of(el) != grading.LINEAR:
        raise ReverseError("Only an Alignment has a direction")
    if wallop.is_wall(el):
        raise ReverseError("A retaining wall can't be reversed yet (its faces, ends and tapers go by its direction)")
    el = stations._holder(project, el, sid)
    prm = grading.params(el)
    ground = GradeSampler(project, sid).sample
    design = grading.Design(project, el, ground)
    lay = stations.layout(project, el)
    length = float(lay.length)
    start = stations.start_station(el)
    recs = stations.records(el)
    radii = stations.corner_radii(el, prm)
    ids = stations.ensure_vertex_ids(el)
    vrecs = stations.vertex_records(el)

    # the profile's heights at its stations, as they are (local)
    heights = {}
    if prm.get("ZMode") == "profile" and design.vprofile is not None:
        for p in design.vprofile.pvis:
            if p.key:
                heights[p.key] = float(p.elevation)
    order = [s.key for s in sorted((s for s in lay.stations if s.distance is not None), key=lambda s: s.distance)]

    # the cross-sections: each station's own, mirrored; the start's moves to the new end
    sec_names = {}

    def mirrored(name):
        if not name:
            return name
        if name in sec_names:
            return sec_names[name]
        prof = profiles.get(project, name) or profiles.preset(name, project)
        if prof is None:
            sec_names[name] = name
            return name
        if getattr(prof, "stops", None) or getattr(prof, "tapers", None):
            raise ReverseError(f"Its cross-section “{name}” has pieces that stop or taper by direction")
        right = prof.right or prof.left
        if tuple(right) == tuple(prof.left):
            sec_names[name] = name
            return name
        new = profiles.ensure(project, replace(prof, name=f"{name} (reversed)", left=tuple(right),
                                               right=tuple(prof.left)))  # fmt: skip
        sec_names[name] = new
        return new

    whole = prm.get("Profile") or ""
    last_with = next((recs[k].get("section") for k in reversed(order) if recs.get(k, {}).get("section")), "")
    new_whole = mirrored(last_with or whole)
    dist = {s.key: float(s.distance) for s in lay.stations if s.distance is not None}
    at_start = any(recs.get(k, {}).get("section") and dist[k] < 1e-6 for k in order)

    # the new records
    out = {}
    by = {k: (recs.get(k, {}).get("grade_by") or "") for k in order}
    for i, k in enumerate(order):
        r = dict(recs.get(k, {}))
        if r.get("kind") == stations.VERTEX:
            r["offset"] = -float(r.get("offset") or 0.0)
        else:
            s = float(r.get("station") or 0.0)
            r["station"] = start + (length - (s - start))
        r.pop("fillet", None)
        if r.get("section"):
            r["section"] = mirrored(r["section"])
        if prm.get("ZMode") == "profile":
            nxt = order[i + 1] if i + 1 < len(order) else None
            mine = by[k]
            if mine in ("elevation", "ground"):
                pass
            elif not profile_heights and nxt is not None and by.get(nxt) == "slope":
                r["grade_by"] = "slope"
                r["slope"] = -float(recs.get(nxt, {}).get("slope") or 0.0)
            elif mine == "slope":
                r["grade_by"] = "elevation"
                r["elevation"] = heights.get(k, 0.0)
                r.pop("slope", None)
        out[k] = r
    # fillets: each corner its own (from here on would now run the other way)
    new_vrecs = {}
    if radii:
        whole_r = float(prm.get("Fillet") or 0.0)
        for i, vid in enumerate(ids):
            r = radii[i] if i < len(radii) else None
            rec = dict(vrecs.get(vid, {}))
            if r is not None and abs(float(r) - whole_r) > 1e-9:
                rec["fillet"] = float(r)
            if rec != vrecs.get(vid, {}):
                new_vrecs[vid] = rec

    # write: the points the other way (their ids carried with them), then the records
    pts = np.asarray(prm["points"], float)[::-1]
    values = {"BaseLine": _swap_lr(prm.get("BaseLine") or "centre")}
    raw = prm.get("Handles") or ""
    if raw:
        try:
            rows = json.loads(raw)
            values["Handles"] = json.dumps([None if r is None else list(r[3:6]) + list(r[0:3]) for r in rows[::-1]])
        except ValueError as e:
            log.caught(e, f"{el.Name}'s handles, reversing")
    if new_whole != whole:
        values["Profile"] = new_whole
    if prm.get("ZMode") == "profile" and (prm.get("ProfileBase") or "") not in ("project", "keep"):
        values["StartFrom"] = "elevation"  # (a line from before 0.42: its start was the old end)
        values["StartElevation"] = float(design.vprofile.pvis[-1].elevation) if design.vprofile else 0.0
    el = grading.edit(project, el, sid, coords=pts, **values)
    project.set_pset(el, stations.PSET, {k: json.dumps(r, sort_keys=True) for k, r in out.items()})
    if new_vrecs:
        project.set_pset(el, stations.PSET, {v: json.dumps(r, sort_keys=True) for v, r in new_vrecs.items()})
    if (whole or last_with) and not at_start and whole != (last_with or whole):  # the start's, at the new end
        stations.add(project, el, sid, stations.NUMBER, station=start + length, name="Start (reversed)",
                     section=mirrored(whole) or "")  # fmt: skip
    project.forget("stale")

    # the paving along it: its side and its own stations
    tag = grading.tag_of(el)
    for h in hardscape.elements(project, sid):
        hp = hardscape.params(h)
        if hp.get("Follows") != tag:
            continue
        hv = {}
        if hp.get("Side") in ("left", "right"):
            hv["Side"] = _swap_lr(hp["Side"])
        sts = hardscape.stations(h)
        if sts:
            ft = 0.3048 / project.length_unit.metres
            hv["Stations"] = json.dumps(sorted(({**x, "station": length / ft - float(x.get("station") or 0.0)}
                                                for x in sts), key=lambda x: x["station"]))  # fmt: skip
        if hp["Shape"] == hardscape.STAIRS and (hp.get("FromStation") or hp.get("ToStation")):
            hv["FromStation"], hv["ToStation"] = hp.get("ToStation") or "", hp.get("FromStation") or ""
        if hv:
            hardscape.edit(project, h, sid, **hv)
    return el
