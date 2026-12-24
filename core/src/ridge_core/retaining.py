"""Retaining walls from cross-sections (0.34, Fen 261207: "Option B - this is right. And it can have assemblies").

A cross-section's retaining wall (xsections.py) is a step in the graded surface as wide as the wall is thick.
Here that step becomes the wall itself: along the Alignment, from the lower ground at its foot up to the
higher (the ground it holds back) plus its cap. Worked out again at every Refresh from the graded design,
never edited by hand (one-way derived data):

* ``walls(project, el, sid, grade)``: each wall of an Alignment as a closed mesh, its outline, its length and
  volume, and the assembly it is built of (an IfcWallType, assemblies.py; none: solid concrete);
* ``write_bodies(project)``: each Base Alignment's walls as **IfcWall** elements (one per Alignment, side and
  wall), their Body a closed IfcTriangulatedFaceSet and their FootPrint an outline, typed by their assembly,
  for other IFC viewers and the HUD's volumes and carbon. Their GlobalIds come from the Alignment, the side
  and the wall, so the same wall keeps its id from one Refresh to the next (and merges).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

import ifcopenshell.api
import ifcopenshell.guid
import numpy as np
import shapely

from . import log, states
from .pset_cache import cached_pset

PSET = "Ridge_RetainingWall"
OBJECT_TYPE = "Ridge retaining wall"
_NS = uuid.UUID("6f1d4d2e-7a3c-4c51-9a0e-2b7b0c34a1e5")


@dataclass
class Wall:
    linear: object  # the Linear (IfcAnnotation) it belongs to
    side: str  # "left" or "right" of the Linear's line
    tag: str  # "RetainingWall1" …
    name: str
    assembly: str  # its assembly's name ("" none: solid concrete)
    verts: np.ndarray  # (n, 3) local
    tris: np.ndarray  # (m, 3) facing out
    outline: object  # shapely Polygon (local plan)
    length: float
    thickness: float  # project units
    height: float  # its mean height, foot to top (project units)

    @property
    def volume(self) -> float:
        v = self.verts[self.tris]
        return float(abs(np.einsum("ij,ij->i", v[:, 0], np.cross(v[:, 1], v[:, 2])).sum()) / 6.0)

    @property
    def face_area(self) -> float:
        """Its face's area (its volume over its thickness): what its layers are spread over."""
        return self.volume / max(self.thickness, 1e-9)

    def key(self) -> str:
        return f"{self.linear.GlobalId}:{self.side}:{self.tag}"

    def row_key(self) -> str:
        """Its row's key in the Hardscape list: one row a wall, however many runs it is built in."""
        return f"{self.linear.GlobalId}:{self.side}:{self.tag.split('.')[0]}"


@dataclass
class Row:
    """A retaining wall as the Hardscape list shows it (0.39, Fen 261208: "the retaining walls under
    hardscape"): known from its Linear's cross-sections alone, nothing worked out."""

    linear: object
    side: str
    tag: str
    name: str
    section: str  # the cross-section its piece is stored on (the first along the Linear that has it)
    piece: int  # that piece's place in the cross-section's pieces
    values: dict  # the piece itself
    others: tuple = ()  # other cross-sections further along that have the wall too (each its own settings)
    operation: bool = False  # 0.56.4: the wall of a Retaining Wall operation (its settings are the operation's own)
    paving: str = ""  # 0.105.17: the paving (its GlobalId) this wall holds up where it was graded over

    def key(self) -> str:
        return f"{self.linear.GlobalId}:{self.side}:{self.tag}"

    @property
    def id(self) -> str:
        return guid_of(self.key())


AREA_SIDE = "edge"  # (0.105.41) the side an Area's wall is on: round its edge


def _name(el, tag, side) -> str:
    from . import grading, xsections

    return f"{grading.tag_of(el)} {xsections.KIND_NAMES['wall']} {tag[len('RetainingWall') :]} ({side})"


def _found(project, el, prof=None, secs=None) -> dict:
    """{(side, tag): [(distance, piece, cross-section name, piece index)]}: where along an Alignment each wall's
    piece is given, in order."""
    from . import grading, profiles, sections, xsections

    if prof is None:
        prm = grading.params(el)
        prof = profiles.get(project, prm["Profile"]) or profiles.preset(prm["Profile"], project)
    if prof is None:
        return {}
    if grading.kind_of(el) == grading.AREA:  # (0.105.41) an Area: the walls of its own cross-section, round its edge
        sec = sections.Section.of(prof)
        side = "left" if len(sec.left) >= len(sec.right) else "right"
        r = xsections.recipe(project, prof)
        return {(AREA_SIDE, tag): [(0.0, r.pieces[i] if i < len(r.pieces) else {}, prof.name, i)]
                for sd, tag, _where, i in sec.walls if sd == side}  # fmt: skip
    secs = secs or sections.of(project, el, prof)
    found = {}
    for d0, sec, _label in secs.entries:
        p = _profile_at(project, el, d0, prof)
        r = xsections.recipe(project, p) if p is not None else None
        for side, tag, _where, i in sec.walls:
            piece = r.pieces[i] if r is not None and i < len(r.pieces) else {}
            found.setdefault((side, tag), []).append((d0, piece, p.name if p is not None else "", i))
    return found


def rows(project, sid) -> list[Row]:
    """Every wall of the state's Alignments, a row each (a wall on both sides: two rows, one piece), and of its
    Areas (0.105.41: round an Area's edge, one row)."""
    from . import grading, log, wallop

    out = []
    for el in [
        *grading.elements(project, grading.LINEAR, sid=sid),
        *grading.elements(project, grading.AREA, sid=sid),
    ]:
        if wallop.is_wall(el):
            # 0.56.4 (Fen 261213: "when the retaining wall was made, the wall itself would show up in the hardscape
            # list, so that its settings could be tweaked"): a Retaining Wall operation's wall, a row of its own
            tag = f"Wall{grading.tag_of(el)}"
            prm = grading.params(el)
            values = {k: prm.get(k) for k in WALL_OPERATION_KEYS}
            out.append(Row(el, "centre", tag, f"{el.Name or grading.tag_of(el)} (retaining wall)", "", -1, values,
                           operation=True))  # fmt: skip
            continue
        try:
            found = _found(project, el)
        except Exception as e:  # noqa: BLE001 never silently; never stops the rest
            log.caught(e, f"listing {el.Name}'s retaining walls")
            continue
        for (side, tag), at in sorted(found.items()):
            _d, piece, name, i = at[0]
            others = tuple(dict.fromkeys(n for _d2, _p, n, _i in at[1:] if n != name))
            out.append(Row(el, side, tag, _name(el, tag, side), name, i, dict(piece), others))
    try:  # (0.105.17: the walls that hold pavings up where they were graded over, a row each, from the last regrade)
        from . import pavinghold

        pavings = {e.GlobalId[:8]: e.GlobalId for e in hardscape_elements(project, sid)}
        for w in pavinghold.walls(project, sid):
            out.append(Row(w.linear, w.side, w.tag, w.name, "", -1, {}, paving=pavings.get(w.side, "")))
    except Exception as e:  # noqa: BLE001 never silently; never stops the rest
        log.caught(e, "listing the walls that hold pavings up")
    return out


def hardscape_elements(project, sid) -> list:
    from . import hardscape

    return hardscape.elements(project, sid)


# a Retaining Wall operation's settings its Hardscape row shows and changes (the rest are in Terrain Operations)
WALL_OPERATION_KEYS = ("WallThickness", "WallCap", "WallEmbedment", "WallTop", "WallStepHeight", "WallAssembly")


def row(project, sid, ident):
    """The wall with this row id, or None."""
    return next((r for r in rows(project, sid) if r.id == ident), None)


def guid_of(key: str) -> str:
    return ifcopenshell.guid.compress(uuid.uuid5(_NS, key).hex)


def _strip(inner, outer, top, bottom, inner_top=None, outer_top=None):
    """A wall run as a closed mesh: per sample its inner and outer face at the top and the bottom.
    inner_top, outer_top: where the faces stand at the top (a battered face leans; default: upright)."""
    n = len(inner)
    inner_top = inner if inner_top is None else inner_top
    outer_top = outer if outer_top is None else outer_top
    v = np.vstack([np.column_stack([inner_top, top]), np.column_stack([outer_top, top]),
                   np.column_stack([inner, bottom]), np.column_stack([outer, bottom])])  # fmt: skip
    it, ot, ib, ob = 0, n, 2 * n, 3 * n
    f = []
    for i in range(n - 1):
        j = i + 1
        f += [[it + i, ot + i, ot + j], [it + i, ot + j, it + j]]  # the top
        f += [[ib + i, ib + j, ob + j], [ib + i, ob + j, ob + i]]  # the bottom
        f += [[it + i, it + j, ib + j], [it + i, ib + j, ib + i]]  # the inner face
        f += [[ot + i, ob + i, ob + j], [ot + i, ob + j, ot + j]]  # the outer face
    f += [[it, ib, ob], [it, ob, ot]]  # the ends
    e = n - 1
    f += [[it + e, ot + e, ob + e], [it + e, ob + e, ib + e]]
    f = np.array(f, int)
    # each face out: turned where it looks into the solid (the side the line is on decides the winding)
    c = v.mean(axis=0)
    tri = v[f]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    vol = np.einsum("ij,ij->i", tri[:, 0] - c, nrm).sum()
    return v, (f[:, ::-1] if vol < 0 else f)


ARC_DEG = 10.0  # round an outside bend, a wall's face is set out every this many degrees


def _samples(line, cum, u, d):
    """Where a wall's faces are set out along an Alignment: (distance, point on the line, the way across, kind,
    turn). Along each stretch: square to it, at the distances d (kind 0). At each bend, more (0.38, Fen
    261208: "the retaining wall gets crossed at the corners"): the ways across turning from one stretch's
    to the next (kind 1: a face outside the bend goes round it at its distance, as the graded ground does),
    and one along the bend's bisector, longer by 1 / cos(half the turn) (kind 2: where the two stretches'
    faces meet inside the bend). turn: +1 a left bend, -1 a right one. `_unfolded` picks which a face uses."""
    k = np.clip(np.searchsorted(cum, d, side="right") - 1, 0, len(u) - 1)
    rows = [(float(di), 3.0, line[ki] + u[ki] * (di - cum[ki]), np.array([-u[ki, 1], u[ki, 0]]), 0, 0.0)
            for di, ki in zip(d, k)]  # fmt: skip
    for v in range(1, len(line) - 1):
        n1, n2 = np.array([-u[v - 1, 1], u[v - 1, 0]]), np.array([-u[v, 1], u[v, 0]])
        turn = float(np.degrees(np.arccos(float(np.clip(n1 @ n2, -1.0, 1.0)))))
        if turn < 1.0:
            continue
        way = float(np.sign(u[v - 1, 0] * u[v, 1] - u[v - 1, 1] * u[v, 0])) or 1.0
        a1 = np.arctan2(n1[1], n1[0])
        da = (np.arctan2(n2[1], n2[0]) - a1 + np.pi) % (2 * np.pi) - np.pi
        for t in np.linspace(0.0, 1.0, max(int(np.ceil(turn / ARC_DEG)), 1) + 1):
            a = a1 + da * t
            rows.append((float(cum[v]), 1.0 + t, line[v], np.array([np.cos(a), np.sin(a)]), 1, way))
        b = n1 + n2
        if b @ b > 1e-6:  # (not a full turn back)
            rows.append((float(cum[v]), 1.5, line[v], b * 2.0 / float(b @ b), 2, way))
    # in order along the line; at a bend: its own samples in turning order, then the stretch after it
    rows.sort(key=lambda r: (r[0], r[1]))
    return (np.array([r[0] for r in rows]), np.array([r[2] for r in rows]), np.array([r[3] for r in rows]),
            np.array([r[4] for r in rows]), np.array([r[5] for r in rows]))  # fmt: skip


MITRE_REACH = 1.0 / float(np.cos(np.radians(75.0)))  # (a turn of 150 degrees: as sections.MITRE_COS)


def _unfolded(centre, p, nv, kind, turn, sign, off) -> np.ndarray:
    """Which samples a face at distance off (an array) on one side (sign) is set out at: those where it
    stands at its distance from the Alignment. Inside a bend the stretches' own samples near it fold (the face
    there is nearer the Alignment than its distance) and the bisector's is the corner; outside a bend the
    bisector's is left out and the turning ones go round."""
    pts = p + sign * nv * off[:, None]
    near = shapely.distance(centre, shapely.points(pts))
    ok = near >= off * (1.0 - 1e-3) - 1e-6
    inside = sign * turn > 0
    # (0.41: a bend's own corner point only where it too stands at the face's distance. On a tight curve, or
    # a hairpin with a small fillet, the face is further off than the curve's radius: each little bend's corner
    # point lay beyond the curve's centre, and the wall ran on past its corner and across itself)
    # (0.41, Fen 261209: sharp outside too. Where a bend's corner point serves, outside it, the ways
    # across that turned round the bend are left out; a hairpin with no fillet still goes round)
    reach = np.hypot(nv[:, 0], nv[:, 1])  # 1 across a stretch; 1 / cos(half the turn) at a corner point
    sharp = (kind == 2) & ok & (inside | (reach <= MITRE_REACH))
    out = np.where(kind == 2, sharp, ok)
    corner = p[sharp & ~inside]
    if len(corner):
        turning = np.flatnonzero((kind == 1) & ~inside)
        hit = (np.abs(p[turning][:, None, :] - corner[None, :, :]).max(axis=2) < 1e-9).any(axis=1)
        out[turning[hit]] = False
    return out


def _one_wall(el, side, tag, piece, run, inner, outer, zi, zo, near, far, cap, batter, kind, pieces, n, below=None):
    """One stretch of a wall as a Wall: its top over the higher ground plus its cap, down to the lower; the face that
    shows (the lower ground's side) leaning back into it by its batter (0.38). 0.59.0 (footing.py): below the lower
    ground, its level bottom (stepped or flat) at its embedment, standing on its footing. below: {"embed": per sample,
    "mode", "step", "deep", "toe", "heel"}, or None (it stops at the ground)."""
    from . import footing

    if len(run) < 2:
        return None
    top = np.maximum(zi, zo) + cap[run]
    ground = np.minimum(zi, zo)
    deep = 0.0
    if below is None:
        stem = ground
    else:
        stem = footing.bottom(ground, float(np.max(below["embed"][run])), below["mode"], below["step"])
        deep = below["deep"]
        stem = stem + deep
    rows = footing.rows(top, stem, False)  # (a riser where the bottom steps)
    at = np.array([r[0] for r in rows])
    top_r, stem_r = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    low_inner = (zi <= zo)[at]
    inner_r, outer_r = inner[at], outer[at]
    inner_top, outer_top = footing.batter_tops(inner_r, outer_r, top_r, stem_r, batter[run][at] * 100.0, low_inner)
    v, f = _strip(inner_r, outer_r, top_r, stem_r, inner_top, outer_top)
    if deep > 1e-9:  # its footing: the wall's width and its toe (in front) and heel (behind), its depth thick
        across = outer_r - inner_r
        u = across / np.maximum(np.hypot(*across.T), 1e-9)[:, None]
        toe, heel = below["toe"], below["heel"]
        left = inner_r - u * np.where(low_inner, toe, heel)[:, None]
        right = outer_r + u * np.where(low_inner, heel, toe)[:, None]
        fv, ff = _strip(left, right, stem_r, stem_r - deep)
        v, f = np.vstack([v, fv]), np.vstack([f, ff + len(v)])
    across = outer - inner
    thick = np.hypot(*across.T)
    poly = shapely.Polygon(np.vstack([inner, outer[::-1]])).buffer(0)
    straight = kind[run] == 0
    label = tag if pieces <= 2 else f"{tag}.{n}"
    length = float(np.sum(np.hypot(*np.diff(inner, axis=0).T)))
    thickness = float(np.mean((far - near)[straight])) if straight.any() else float(np.mean(thick))
    assembly = str(piece.get("assembly") or "")
    height = float(np.mean(top - ground))
    return Wall(el, side, label, _name(el, tag, side), assembly, v, f, poly, length, thickness, height)


def walls(project, el, sid, grade=None, spacing=None) -> list[Wall]:
    """An Alignment's retaining walls (none when its cross-sections have none); an Area's, round its edge
    (0.105.41: its edge is the line, the outside its right)."""
    from . import grading, profiles, sections, xsections

    area = grading.kind_of(el) == grading.AREA
    if grading.kind_of(el) != grading.LINEAR and not area:
        return []
    if grade is None:
        from .sampling import GradeSampler

        grade = GradeSampler(project, sid)
    prm = grading.params(el)
    prof = profiles.get(project, prm["Profile"]) or profiles.preset(prm["Profile"], project)
    if prof is None:
        return []
    if area:
        found = {("right", tag): at for (_side, tag), at in _found(project, el, prof).items()}
        if not found:
            return []
        design = grading.Design(project, el, grade.sample, sid=sid)
        if design.edge is None:
            return []
        secs, line = design.edge, design.ring
    else:
        secs = sections.of(project, el, prof)
        found = _found(project, el, prof, secs)
        if not found:
            return []
        design = grading.Design(project, el, grade.sample)
        if design.sections is None:
            return []
        line = design.arm.points[:, :2]
    cum, u = sections._frame(line)
    ft = 0.3048 / project.length_unit.metres
    step = float(spacing or ft * 1.0)
    d = np.unique(np.concatenate([np.arange(0.0, cum[-1], step), [cum[-1]], [e[0] for e in secs.entries],
                                  [max(e[0] - 1e-3 * ft, 0.0) for e in secs.entries]]))  # fmt: skip
    d, p, nrm, kind, turn = _samples(line, cum, u, d)
    centre = shapely.LineString(line)
    out = []
    for (side, tag), at in sorted(found.items()):
        sign = 1.0 if side == "left" else -1.0
        ws, _ss, masks = secs._points(d, side)
        before = np.full(len(d), np.nan)
        width = np.zeros(len(d))
        shown = AREA_SIDE if area else side  # (the side its name and key say)
        for w, m, tags in zip(ws, masks, secs._tags(side)):
            if tag in tags:
                j = tags.index(tag)
                before[m] = w[:, :j].sum(axis=1)
                width[m] = w[:, j]
        starts = np.array([a[0] for a in at])
        pick = np.clip(np.searchsorted(starts, d, side="right") - 1, 0, len(at) - 1)
        cap = np.array([float(at[i][1].get("cap", 0.0)) for i in pick])
        batter = np.array([float(at[i][1].get("batter", 0.0) or 0.0) for i in pick]) / 100.0
        # 0.59.0: its embedment (0.57.0's foundation depth read as it), level bottom and footing (footing.py)
        embed = np.array([float(at[i][1].get("embedment", 0.0) or at[i][1].get("foundation", 0.0) or 0.0)
                          for i in pick])  # fmt: skip
        here = np.isfinite(before) & (width > xsections.FACE_FT * ft * 0.5)
        if not here.any():
            continue
        piece = at[0][1]

        def num(k, default=0.0, piece=piece):
            return float(piece.get(k, default) or default)

        below = {"embed": embed, "mode": str(piece.get("bottom") or "stepped"), "step": num("bottom_step", ft),
                 "deep": num("footing_depth"), "toe": num("toe"), "heel": num("heel")}  # fmt: skip
        runs = np.split(np.arange(len(d)), np.nonzero(np.diff(here.astype(int)))[0] + 1)
        for run in runs:
            if len(run) < 2 or not here[run[0]]:
                continue
            # at a bend the faces neither cross (inside) nor leave a notch (outside): 0.38
            near, far = before[run] + 1e-4 * ft, before[run] + width[run] - 1e-4 * ft
            flat = (_unfolded(centre, p[run], nrm[run], kind[run], turn[run], sign, near)
                    & _unfolded(centre, p[run], nrm[run], kind[run], turn[run], sign, far))  # fmt: skip
            run = run[flat]
            near, far = near[flat], far[flat]
            if len(run) < 2:
                continue
            inner = p[run] + sign * nrm[run] * near[:, None]
            outer = p[run] + sign * nrm[run] * far[:, None]
            keep = np.concatenate([[True], (np.hypot(*np.diff(inner, axis=0).T) > 1e-9)
                                   | (np.hypot(*np.diff(outer, axis=0).T) > 1e-9)])  # fmt: skip
            run, inner, outer = run[keep], inner[keep], outer[keep]
            if len(run) < 2:
                continue
            zi, zo = design.base_z(inner), design.base_z(outer)
            if not (np.all(np.isfinite(zi)) and np.all(np.isfinite(zo))):
                continue
            near_k, far_k = near[keep], far[keep]
            blocks = [np.arange(len(run))]
            if str(piece.get("where", "both")) == "both":  # (0.45) Cut and fill: a wall only where it holds the fill
                holds = np.abs(zi - zo) > 0.05 * ft
                blocks = [b for b in np.split(np.arange(len(run)), np.nonzero(np.diff(holds.astype(int)))[0] + 1)
                          if len(b) >= 2 and holds[b[0]]]  # fmt: skip
            for b in blocks:
                w = _one_wall(el, shown, tag, piece, run[b], inner[b], outer[b], zi[b], zo[b], near_k[b], far_k[b],
                              cap, batter, kind, len(runs) + len(blocks) - 1, len(out) + 1,
                              below)  # fmt: skip
                if w is not None:
                    out.append(w)
    return out


def _profile_at(project, el, d0, prof):
    """The cross-section starting at distance d0 (the Alignment's own at 0, else a station's)."""
    from . import profiles, stations

    if d0 <= 1e-9:
        lay = stations.layout(project, el)
        recs = stations.records(el)
        for s in lay.stations:
            if s.distance is not None and s.distance < 1e-6 and (recs.get(s.key) or {}).get("section"):
                name = recs[s.key]["section"]
                return profiles.get(project, name) or profiles.preset(name, project)
        return prof
    lay = stations.layout(project, el)
    recs = stations.records(el)
    for s in lay.stations:
        if s.distance is not None and abs(s.distance - d0) < 1e-6:
            name = (recs.get(s.key) or {}).get("section")
            if name:
                return profiles.get(project, name) or profiles.preset(name, project)
    return None


def all_walls(project, sid, grade=None) -> list[Wall]:
    """Every Alignment's walls in a state (an Alignment whose walls can't be worked out: said, skipped)."""
    from . import grading, log, operations

    out = []
    for el in [
        *grading.elements(project, grading.LINEAR, sid=sid),
        *grading.elements(project, grading.AREA, sid=sid),
    ]:
        if not operations.enabled(project, el, sid):
            continue
        try:
            from . import wallop

            mine = wallop.solid(project, el, sid, grade) if wallop.is_wall(el) else walls(project, el, sid, grade)
            out.extend(mine)
        except Exception as e:  # noqa: BLE001 never silently; never stops the rest
            log.caught(e, f"working out {el.Name}'s retaining walls")
    try:  # (0.105.16) the walls that hold pavings up at their edges, from the last regrade
        from . import pavinghold

        out.extend(pavinghold.walls(project, sid))
    except Exception as e:  # noqa: BLE001 never silently; never stops the rest
        log.caught(e, "working out the walls that hold pavings up")
    return out


def layers(project, w: Wall) -> list:
    """What a wall is built of [(material, inches)], its assembly's layers spread to its thickness."""
    from . import assemblies

    inches = w.thickness / (0.3048 / project.length_unit.metres) * 12.0
    t = assemblies.find(project, w.assembly, assemblies.WALL) if w.assembly else None
    lay = assemblies.layers(project, t) if t is not None else []
    total = sum(float(i) for _m, i in lay)
    if not lay or total <= 0:
        from . import xsections

        return [(xsections.WALL_MATERIAL, inches)]
    return [(m, float(i) * inches / total) for m, i in lay]


# ---------- in the IFC


def elements(project) -> list:
    return [e for e in project.model.by_type("IfcWall") if (cached_pset(e, PSET) or {}).get("Linear")]


def _shape_key(w) -> str:
    """What a wall's stored shape was made from: its points, triangles and outline (0.50)."""
    import hashlib

    h = hashlib.sha1()
    h.update(np.round(np.asarray(w.verts, float), 4).tobytes())
    h.update(np.asarray(w.tris, np.int64).tobytes())
    if w.outline.geom_type == "Polygon":
        h.update(np.round(np.asarray(w.outline.exterior.coords, float)[:-1, :2], 4).tobytes())
    return h.hexdigest()[:16]


def write_bodies(project, grade=None) -> int:
    """Each Base Alignment's walls as IfcWall (the module text); walls no longer there removed. Returns how many.

    0.50 (review 261211): a wall is written only when it changed. It used to be made again at every Refresh:
    new entity numbers each time (two people's files differing over nothing), a few entities left behind, and
    the model counted as changed, so a Refresh with nothing changed drew everything again. Its shape's key is
    kept on it (`Shape`); the same key, name and figures: nothing is touched."""
    from . import assemblies

    m = project.model
    now = all_walls(project, states.BASE, grade)
    keep = set()
    for w in now:
        gid = guid_of(w.key())
        keep.add(gid)
        try:
            el = m.by_guid(gid)
        except RuntimeError:
            el = None
        if el is None:
            el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcWall", name=w.name)
            el.GlobalId = gid
            el.PredefinedType = "USERDEFINED"
            el.ObjectType = OBJECT_TYPE
            ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=project.site)
            ifcopenshell.api.run("geometry.edit_object_placement", m, product=el)
        if el.Name != w.name:
            el.Name = w.name
        key = _shape_key(w)
        had = cached_pset(el, PSET) or {}
        if had.get("Shape") != key or el.Representation is None:
            old = el.Representation
            pl = m.createIfcCartesianPointList3D(np.round(w.verts, 4).tolist())
            fs = m.createIfcTriangulatedFaceSet(pl, None, True, (w.tris + 1).tolist(), None)
            body = m.createIfcShapeRepresentation(project.context("Body"), "Body", "Tessellation", [fs])
            c = np.asarray(w.outline.exterior.coords, float)[:-1, :2] if w.outline.geom_type == "Polygon" else None
            reps = [body]
            if c is not None and len(c) >= 3:
                pl2 = m.createIfcCartesianPointList2D(np.round(c, 4).tolist())
                idx = list(range(1, len(c) + 1)) + [1]
                curve = m.createIfcIndexedPolyCurve(pl2, [m.createIfcLineIndex(idx)], False)
                fp = m.createIfcGeometricCurveSet([curve])
                reps.append(m.createIfcShapeRepresentation(project.context("FootPrint"), "FootPrint",
                                                           "GeometricCurveSet", [fp]))  # fmt: skip
            el.Representation = m.createIfcProductDefinitionShape(None, None, reps)
            if old is not None:
                # The last shape gone with its points. (0.50: the shape first, then what it held; the other way
                # round, as before, each was still in use when asked to go, and all of it stayed in the file.)
                reps_old = list(old.Representations)
                m.remove(old)
                for r in reps_old:
                    ifcopenshell.api.run("geometry.remove_representation", m, representation=r)
        want = {"Linear": w.linear.GlobalId, "Side": w.side, "Tag": w.tag, "Height": round(w.height, 4),
                "Thickness": round(w.thickness, 4), "Length": round(w.length, 4), "Volume": round(w.volume, 4),
                "Shape": key}  # fmt: skip
        if any(had.get(k) != v for k, v in want.items()):
            project.set_pset(el, PSET, want)
        t = assemblies.find(project, w.assembly, assemblies.WALL) if w.assembly else None
        if t is not None and assemblies.of(el) is not t:
            assemblies.assign(project, el, t)
    for el in elements(project):
        if el.GlobalId not in keep:
            ifcopenshell.api.run("root.remove_product", m, product=el)
    return len(now)


STRAY = re.compile(r" \(retaining wall\)(\.\d+)?$")


def remove_strays(project) -> int:
    """0.50 (review 261211): from 0.34 to 0.48 Ridge for Blender read the wall it had drawn as an object the user
    had made, and wrote it into the IFC at every Refresh and Save ("<Alignment> (retaining wall)", ".001" ...: a
    mesh object, not a Ridge wall). Those copies are taken out when a file is opened. Returns how many."""
    import ifcopenshell.util.element

    from . import objects, phases

    n = 0
    for el in list(objects.mesh_elements(project)):
        if not STRAY.search(el.Name or "") or (cached_pset(el, PSET) or {}).get("Linear"):
            continue
        t = ifcopenshell.util.element.get_type(el)
        phases.remove_element(project, el)
        objects._drop_type_if_unused(project, t)
        n += 1
    if n:
        log.note(f"{n} stray wall cop{'y' if n == 1 else 'ies'} removed (written by Ridge for Blender before 0.50)")
    return n
