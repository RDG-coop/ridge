"""Habitat pattern, a first round (0.47, Fen 261210: "rolling in the ecological system you wrote up";
docs/briefs: ecology-proposal, its Order, step 1). Region: New England; every figure says its source.

Worked out each time from the design (nothing stored but the settings, `Ridge_Habitat` on the IfcProject), for a
design state at a number of years after its phase (the Timeline's growth):

* **Cover**: woodland canopy (trees at least CANOPY_FT tall, their crowns as grown; planting areas whose trees are
  that tall by then), shrub (smaller trees and shrubs), built (hardscape, buildings, the grading's bases). Canopy
  gaps narrower than Gap are closed (one patch across them).
* **Patches**: each piece of woodland, less what is built: its area; its **interior** (the part further than the
  edge depth from its edge, 100 ft to start: tens of metres for light and wind, "about 23% of forest in the
  northeastern US is within 30 m of an edge", NOAA repository 57185); its shape (compactness 4πA/P², 1 a circle;
  elongation, the long side of its narrowest box over the short).
* **A clearing's before and after**: woodland and interior with and without it, and which of Forman's changes it is
  (Land Mosaics 1995, as the proposal sets them out: perforation, dissection, fragmentation, shrinkage, attrition).
* **Vernal pools** (Calhoun & Klemens 2002, Best Development Practices, Northeast): the features of a chosen context
  layer; the envelope (0 to 100 ft) and the critical terrestrial habitat (100 to 750 ft); the rules Ridge can check:
  nothing built, cleared or graded in the envelope; under 25% of the critical habitat developed; and the habitat
  condition Calhoun & Klemens rank pools by (75% or more of the envelope and 50% or more of the critical habitat
  undeveloped). The pools' biological value needs a field survey: Ridge doesn't guess it.

Ridge reports; it does not score a design or say which species are there."""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

import numpy as np
import shapely

from . import log
from .pset_cache import cached_pset

PSET = "Ridge_Habitat"
DEFAULTS = {
    "EdgeDepth": 100.0,
    "Years": 20.0,
    "Gap": 15.0,
    "PoolLayer": "",
    "CanopyHeight": 20.0,
    "Reach": 600.0,
    "CorridorWidth": 50.0,
}  # feet, years
ACRE_SQFT = 43560.0
ENVELOPE_FT, CRITICAL_FT, DEVELOPED_MAX = 100.0, 750.0, 0.25
CONDITION_ENVELOPE, CONDITION_CRITICAL = 0.75, 0.50
POOL_SOURCE = "Calhoun & Klemens 2002, Best Development Practices (Northeast)"
EDGE_SOURCE = "edge effects reach tens of metres (NOAA repository 57185, northeastern US forests)"
MIN_PATCH_SQFT = 2000.0  # (a crown or two is not a patch)


def settings(project) -> dict:
    p = cached_pset(project.ifc_project, PSET) or {}
    out = dict(DEFAULTS)
    for k, v in DEFAULTS.items():
        if p.get(k) not in (None, ""):
            out[k] = str(p[k]) if isinstance(v, str) else float(p[k])
    return out


def set_setting(project, key, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    v = str(value or "") if isinstance(DEFAULTS[key], str) else max(float(value), 0.0)
    project.set_pset(project.ifc_project, PSET, {key: v})


def _ft(project) -> float:
    return 0.3048 / project.length_unit.metres


def _acres(project, area) -> float:
    return float(area) / (ACRE_SQFT * _ft(project) ** 2)


# ---------- cover


@dataclass
class Cover:
    woodland: object  # shapely (Multi)Polygon, local
    shrub: object
    built: object
    when: datetime.date
    notes: list = field(default_factory=list)


def _when(project, sid, years) -> datetime.date:
    from . import phases, plantlife

    pid = phases.phase_of_state(project, sid)
    d = next((d for p, _n, d in plantlife.phase_dates(project) if p == pid), None)
    d = d or datetime.date.today()
    return d + datetime.timedelta(days=round(365.25 * years))


def _built(project, sid):
    from . import fromscan, grading, hardscape, operations, structures

    parts = []
    for _el, poly in hardscape.footprints(project, sid):
        parts.append(poly)
    for b in structures.buildings(project, sid):
        if structures.hidden(b):
            continue
        try:
            g = fromscan.footprint(project, b, sid)
        except Exception as e:  # (one that can't be outlined builds nothing here; noted)
            log.caught(e, f"habitat: {b.Name}'s outline")
            continue
        if g is not None and not g.is_empty:
            parts.append(g)
    flat = lambda xy: np.zeros(len(xy))  # noqa: E731 (a base's outline doesn't need the ground)
    for el in grading.elements(project, sid=sid):
        if not operations.enabled(project, el, sid):
            continue
        try:
            r = grading.Design(project, el, flat).region
        except Exception as e:
            log.caught(e, f"habitat: {el.Name}'s base")
            continue
        if r is not None and not r.is_empty:
            parts.append(r)
    return shapely.union_all(parts) if parts else shapely.Polygon()


def cover(project, sid, without=None) -> Cover:
    """The cover in state sid at its Years after the phase. without: a clearing whose removals are ignored (its
    "before")."""
    import ifcopenshell.util.element

    from . import clearing, phases, plantareas, plantlife, plants, states

    st = settings(project)
    ft = _ft(project)
    when = _when(project, sid, st["Years"])
    pid = phases.phase_of_state(project, sid)
    tall = st["CanopyHeight"] * ft
    canopy, shrub = [], []
    els = [p for p in plants.plants(project) if states.visible(project, p, sid)]
    prepared = plantlife.prepare(project, els)
    skip = set()
    if without is not None:
        poly = clearing.outline(without)
        kinds = set(clearing.types_of(without))
        for p in els:
            t = ifcopenshell.util.element.get_type(p)
            if t is not None and plants.plant_type(t) in kinds:
                x, y, _z = states.position(project, p, states.BASE)
                if poly.contains(shapely.Point(float(x), float(y))):
                    skip.add(p.GlobalId)
    for p, prep in zip(els, prepared):
        if prep is None:
            continue
        status = plants.status_in(project, p, pid)
        if status in ("Remove", plants.GONE) and p.GlobalId not in skip:
            continue
        t = ifcopenshell.util.element.get_type(p)
        kind = plants.plant_type(t) if t is not None else ""
        if kind not in ("Tree", "Shrub"):
            continue
        s = plantlife.at(prep, when)
        if s["dead"] or s["spread"] <= 0:
            continue
        x, y, _z = states.position(project, p, sid)
        crown = shapely.Point(float(x), float(y)).buffer(s["spread"] / 2.0, quad_segs=6)
        (canopy if kind == "Tree" and s["height"] >= tall else shrub).append(crown)
    for el in plantareas.elements(project, sid):
        try:
            poly = plantareas.outline(el)
        except Exception as e:
            log.caught(e, f"habitat: {el.Name}'s outline")
            continue
        heights = []
        types = plants.species_types(project)
        for row in plantareas.mix(el):
            name = str(row.get("plant") or "")
            t = types.get(name) or next((x for x in types.values() if x.GlobalId == name or x.Name == name), None)
            if t is None:
                continue
            h = float(plantlife.value(project, t, "MatureHeight")[0])
            heights.append((plants.plant_type(t), h))
        if any(k == "Tree" and h >= tall for k, h in heights):
            canopy.append(poly)
        elif any(k in ("Tree", "Shrub") for k, _h in heights):
            shrub.append(poly)
    built = _built(project, sid)
    gap = st["Gap"] * ft / 2.0
    wood = shapely.union_all(canopy) if canopy else shapely.Polygon()
    if not wood.is_empty and gap > 0:
        wood = wood.buffer(gap, quad_segs=4).buffer(-gap, quad_segs=4)
    wood = shapely.make_valid(wood.difference(built)) if not built.is_empty else wood
    sh = shapely.union_all(shrub) if shrub else shapely.Polygon()
    return Cover(wood, sh.difference(wood) if not sh.is_empty else sh, built, when)


# ---------- patches


@dataclass
class Patch:
    ident: str
    outline: object
    interior: object
    area_ac: float
    interior_ac: float
    compactness: float
    elongation: float

    @property
    def interior_share(self) -> float:
        return self.interior_ac / self.area_ac if self.area_ac else 0.0


def patches(project, wood) -> list[Patch]:
    st = settings(project)
    ft = _ft(project)
    depth = st["EdgeDepth"] * ft
    parts = [g for g in shapely.get_parts(wood) if g.geom_type == "Polygon" and g.area >= MIN_PATCH_SQFT * ft * ft]
    parts.sort(key=lambda g: -g.area)
    out = []
    for k, g in enumerate(parts, 1):
        inner = g.buffer(-depth)
        box = g.minimum_rotated_rectangle
        xy = np.asarray(box.exterior.coords)[:4] if box.geom_type == "Polygon" else np.zeros((4, 2))
        a, b = np.hypot(*(xy[1] - xy[0])), np.hypot(*(xy[2] - xy[1]))
        elong = max(a, b) / max(min(a, b), 1e-9)
        out.append(Patch(f"W{k}", g, inner, _acres(project, g.area), _acres(project, inner.area),
                         float(4 * np.pi * g.area / max(g.length, 1e-9) ** 2), float(elong)))  # fmt: skip
    return out


# ---------- a clearing's before and after


CHANGES = {
    "perforation": "Perforation: an opening inside the woodland, interior lost all round it",
    "dissection": "Dissection: a strip through the woodland, two patches with a gap between",
    "fragmentation": "Fragmentation: the woodland broken into several pieces",
    "shrinkage": "Shrinkage: the edge trimmed back (the least interior lost for the area)",
    "attrition": "Attrition: a small patch gone (a stepping stone lost)",
    "none": "No woodland changed",
}


def change_of(before: list[Patch], after: list[Patch], opening) -> str:
    """Which of Forman's changes a clearing is (the proposal's names)."""
    hit = [p for p in before if p.outline.intersects(opening)]
    if not hit:
        return "none"
    n_after = [q for q in after if any(q.outline.intersects(p.outline) for p in hit)]
    if not n_after:
        return "attrition"
    if len(n_after) > len(hit):
        box = opening.minimum_rotated_rectangle
        xy = np.asarray(box.exterior.coords)[:4]
        a, b = np.hypot(*(xy[1] - xy[0])), np.hypot(*(xy[2] - xy[1]))
        thin = max(a, b) / max(min(a, b), 1e-9) >= 4.0
        return "dissection" if thin and len(n_after) == len(hit) + 1 else "fragmentation"
    big = max(hit, key=lambda p: p.outline.area)
    inside = big.outline.exterior.distance(opening) > 0 and shapely.Polygon(big.outline.exterior).contains(opening)
    return "perforation" if inside else "shrinkage"


def clearing_effect(project, el, sid) -> list[str]:
    """Lines for a clearing's options: woodland and interior before and after, and the change it is."""
    from . import clearing, phases

    pid = clearing.phase_of(el)
    sid2 = sid if phases.phase_of_state(project, sid) == pid else phases.base_of(project, pid)
    try:
        after = cover(project, sid2)
        before = cover(project, sid2, without=el)
    except Exception as e:  # said, never in the way of its options
        log.caught(e, "habitat: a clearing's before and after")
        return [f"Habitat: couldn't be worked out ({e})"]
    pb, pa = patches(project, before.woodland), patches(project, after.woodland)
    wb, wa = sum(p.area_ac for p in pb), sum(p.area_ac for p in pa)
    ib, ia = sum(p.interior_ac for p in pb), sum(p.interior_ac for p in pa)
    st = settings(project)
    kind = change_of(pb, pa, clearing.outline(el))
    return [f"Woodland {wb:,.2f} → {wa:,.2f} ac; interior (over {st['EdgeDepth']:g} ft from an edge) "
            f"{ib:,.2f} → {ia:,.2f} ac ({ia - ib:+,.2f})", CHANGES[kind],
            f"At {st['Years']:g} years after its phase; New England figures (Habitat pattern, Bio)"]  # fmt: skip


# ---------- vernal pools


@dataclass
class Pool:
    ident: str
    name: str
    outline: object  # the pool (its depression)
    envelope: object  # 0-100 ft
    critical: object  # 100-750 ft
    checks: list  # [(rule, passed, why)]
    condition: str  # "Meets" / "Does not meet" Calhoun & Klemens's habitat condition


def pools(project, sid, cov: Cover | None = None) -> list[Pool]:
    from . import clearing, context_read, phases

    st = settings(project)
    layer = st["PoolLayer"]
    if not layer:
        return []
    ft = _ft(project)
    cov = cov or cover(project, sid)
    pid = phases.phase_of_state(project, sid)
    chain = set(phases.start_chain(project, pid))
    cleared = [clearing.outline(c) for c in clearing.all_clearings(project) if clearing.phase_of(c) in chain]
    developed = shapely.union_all([cov.built, *cleared]) if cleared else cov.built
    out = []
    for k, el in enumerate(context_read.features(project, layer), 1):
        g = context_read.feature_geometry_map(project, el)
        if g is None or g.is_empty:
            continue
        pool = project.geom_to_local(shapely.force_2d(g))
        if pool.geom_type in ("Point", "MultiPoint"):
            pool = pool.buffer(10.0 * ft)  # (a pool given as a point: a small depression round it)
        env = pool.buffer(ENVELOPE_FT * ft).difference(pool)
        crit = pool.buffer(CRITICAL_FT * ft).difference(pool.buffer(ENVELOPE_FT * ft))
        in_env = developed.intersection(env).area if not developed.is_empty else 0.0
        in_crit = developed.intersection(crit).area if not developed.is_empty else 0.0
        share_env = in_env / env.area if env.area else 0.0
        share_crit = in_crit / crit.area if crit.area else 0.0
        checks = [
            ("Nothing built, cleared or graded in the pool or its 100 ft envelope", in_env <= 1e-6 * ft * ft and
             (developed.is_empty or not developed.intersects(pool)),
             f"{share_env:.0%} of the envelope developed"),
            ("Under 25% of the critical terrestrial habitat (100 to 750 ft) developed", share_crit < DEVELOPED_MAX,
             f"{share_crit:.0%} developed"),
        ]  # fmt: skip
        good = (1 - share_env) >= CONDITION_ENVELOPE and (1 - share_crit) >= CONDITION_CRITICAL
        name = str(getattr(el, "Name", "") or f"Pool {k}")
        out.append(Pool(f"VP{k}", name, pool, env, crit, checks, "Meets" if good else "Does not meet"))
    return out


def pool_lines(p: Pool) -> list[str]:
    out = [("✓ " if ok else "✗ ") + f"{rule}: {why}" for rule, ok, why in p.checks]
    out.append(f"Habitat condition (75% of the envelope and 50% of the critical habitat undeveloped): {p.condition}")
    out.append("Biological value (indicator species, egg masses) needs a field survey: not worked out here")
    out.append(f"Source: {POOL_SOURCE}")
    return out


# ---------- the whole view


def view(project, sid) -> dict:
    """{"cover": Cover, "patches": [Patch], "pools": [Pool], "lines": [summary]}."""
    st = settings(project)
    cov = cover(project, sid)
    ps = patches(project, cov.woodland)
    try:
        pl = pools(project, sid, cov)
    except Exception as e:  # said, never in the way
        log.caught(e, "habitat: vernal pools")
        pl = []
    eds = {p.ident: edges(project, p, cov) for p in ps}
    try:
        cors = corridors(project, ps, cov, pl)
    except Exception as e:  # said, never in the way
        log.caught(e, "habitat: corridors")
        cors = []
    total = sum(p.area_ac for p in ps)
    inner = sum(p.interior_ac for p in ps)
    lines = [f"At {cov.when:%Y} ({st['Years']:g} years after the phase): {len(ps)} woodland patch"
             f"{'es' if len(ps) != 1 else ''}, {total:,.2f} ac; interior {inner:,.2f} ac "
             f"(over {st['EdgeDepth']:g} ft from an edge)",
             f"Edge depth: {EDGE_SOURCE}. Region: New England"]  # fmt: skip
    if st["PoolLayer"] and not pl:
        lines.append(f"No vernal pools found in the layer “{st['PoolLayer']}”")
    for p in pl:
        bad = sum(1 for _r, ok, _w in p.checks if not ok)
        said = "all checks met" if not bad else f"{bad} check{'s' if bad > 1 else ''} not met"
        lines.append(f"{p.ident} {p.name}: {said}")
    if cors:
        q = {k: sum(1 for c in cors if c.quality == k) for k in QUALITY}
        lines.append(f"Corridors (patches within {st['Reach']:g} ft, pools within {POOL_LINK_FT:,.0f} ft): "
                     + ", ".join(f"{n} {k.lower()}" for k, n in q.items() if n))  # fmt: skip
    return {"cover": cov, "patches": ps, "pools": pl, "lines": lines, "edges": eds, "corridors": cors}


# The pattern as translucent volumes (Blender; Fen 261210: "in 3D, maybe very translucent volumes that are overlaid
# the different buffers and areas"): each area a solid on the ground, its top following the ground at a height.
# kind: (height in feet, or "canopy" for the Canopy from setting; how far in a grid the top follows the ground, ft)
# Fen 261210 21:05: "maybe they should go above the canopy a distance, maybe fading out? So that its easy to see":
# "canopy" is the Canopy from setting plus ABOVE; the apps fade each from its foot (FADE, 1) to its top (0).
ABOVE = 30.0
VOLUMES = {
    "woodland": ("canopy", 40.0),
    "interior": ("canopy", 40.0),
    "pool": (2.0, 10.0),
    "envelope": (20.0, 25.0),
    "critical": (10.0, 50.0),
    "edge_hard": (8.0, 20.0),
    "edge_soft": (8.0, 20.0),
    "edge_open": (8.0, 20.0),
    "corridor_strip": (15.0, 25.0),
    "corridor_line": (15.0, 25.0),
    "corridor_stepping": (15.0, 25.0),
    "corridor_open": (15.0, 25.0),
    "corridor_broken": (15.0, 25.0),
}
EDGE_CURTAIN = 2.0  # ft: an edge drawn as a low, thin curtain (8 ft) standing on the woodland's outline


@dataclass
class Volume:
    kind: str  # a key of VOLUMES
    ident: str  # W1, VP1 …
    verts: object  # (n, 3) local, project units
    tris: object  # (m, 3)


def volumes(project, hv: dict, z_of) -> list[Volume]:
    """The habitat view hv (`view`) as volumes on the ground z_of ((n, 2) → z, NaN off the terrain). The interior
    stands a little lower than its woodland, so the two tops don't fight."""
    ft = _ft(project)
    st = settings(project)
    out = []

    def add(kind, ident, geom, scale=1.0):
        h, cell = VOLUMES[kind]
        h = (st["CanopyHeight"] + ABOVE if h == "canopy" else h) * ft * scale
        got = draped_solid(geom, z_of, h, cell * ft, lift=1.0 * ft)
        if got is not None:
            out.append(Volume(kind, ident, *got))

    for p in hv.get("patches", []):
        add("woodland", p.ident, p.outline)
        add("interior", p.ident, p.interior, 0.9)
    for q in hv.get("pools", []):
        add("pool", q.ident, q.outline)
        add("envelope", q.ident, q.envelope.difference(q.outline))
        add("critical", q.ident, q.critical)
    for ident, es in (hv.get("edges") or {}).items():
        for e in es:
            add("edge_" + e.kind, ident, e.line.buffer(EDGE_CURTAIN * ft / 2.0, cap_style="flat"))
    for c in hv.get("corridors") or []:
        add("corridor_" + c.kind, c.ident, c.strip)
    return out


def draped_solid(geom, z_of, height: float, cell: float, underside: bool = True, lift: float = 0.0):
    """A closed-looking solid over geom: its underside on the ground, its top height above it, cut in cells of
    cell so both follow the ground; walls round every ring. (verts (n, 3), tris (m, 3)) or None (nothing there)."""
    import numpy as np

    from .workarea import triangles

    if geom is None or geom.is_empty or geom.area <= 0:
        return None
    x0, y0, x1, y1 = geom.bounds
    xs = np.arange(x0, x1 + cell, cell)
    ys = np.arange(y0, y1 + cell, cell)
    boxes = [shapely.box(a, b, a + cell, b + cell) for a in xs[:-1] for b in ys[:-1]] or [shapely.box(x0, y0, x1, y1)]
    pieces = shapely.intersection(np.asarray(boxes, object), geom)
    pts, faces, index = [], [], {}
    for piece in pieces:
        for part in shapely.get_parts(piece):
            if part.geom_type != "Polygon" or part.area <= 1e-9:
                continue
            v, tri = triangles(part)
            ids = []
            for x, y in v:
                k = (round(x, 4), round(y, 4))
                if k not in index:
                    index[k] = len(pts)
                    pts.append((x, y))
                ids.append(index[k])
            ids = np.asarray(ids, int)
            faces.extend(ids[tri].tolist())
    if not faces:
        return None
    xy = np.asarray(pts, float)
    tris = np.asarray(faces, int)
    walls = []  # (a, b) pairs of xy along every ring, cut at cell
    for part in shapely.get_parts(geom):
        if part.geom_type != "Polygon":
            continue
        for ring in (part.exterior, *part.interiors):
            r = np.asarray(shapely.segmentize(ring, cell).coords, float)[:, :2]
            walls.append(r)
    ring_xy = np.vstack(walls) if walls else np.zeros((0, 2))
    every = np.vstack([xy, ring_xy])
    z = np.asarray(z_of(every), float)
    if not np.isfinite(z).any():
        return None
    z = np.where(np.isfinite(z), z, np.nanmean(z))
    n = len(xy)
    top = np.column_stack([xy, z[:n] + height])
    bottom = np.column_stack([xy, z[:n] + lift])  # (lift: clear of the ground between the cells' corners, where
    # an underside on it shows through as blotches: the 0.47 picture)
    verts = [top, bottom]
    tri_all = [tris, tris[:, ::-1] + n] if underside else [tris]
    k = 2 * n
    zr = z[n:]
    i = 0
    for r in walls:
        m = len(r)
        zz = zr[i : i + m]
        i += m
        lo = np.column_stack([r, zz])
        hi = np.column_stack([r, zz + height])
        verts += [lo, hi]
        a = np.arange(m - 1)
        tri_all.append(np.column_stack([k + a, k + a + 1, k + m + a + 1]))
        tri_all.append(np.column_stack([k + a, k + m + a + 1, k + m + a]))
        k += 2 * m
    return np.vstack(verts), np.vstack(tri_all).astype(int)


def fade(verts, z_of, height: float):
    """Each vertex's share of the volume's look (1 at the ground, 0 at its top): the apps fade it out upward."""
    import numpy as np

    v = np.asarray(verts, float)
    if not len(v) or height <= 0:
        return np.ones(len(v))
    z = np.asarray(z_of(v[:, :2]), float)
    z = np.where(np.isfinite(z), z, np.nanmin(v[:, 2]))
    return np.clip(1.0 - (v[:, 2] - z) / height, 0.0, 1.0)


# ---------- edges and corridors (Fen 261210 21:05: "illustrate edge condition and different types of corridors
# from patch to patch")

EDGE_KINDS = {
    "hard": "Hard: faces built ground (paving, buildings, graded bases)",
    "soft": "Soft: faces shrubs, a feathered edge",
    "open": "Open: faces open ground (meadow, lawn, field)",
}
EDGE_STEP, EDGE_PROBE = 10.0, 15.0  # ft: the outline looked at every EDGE_STEP, this far outside it


@dataclass
class Edge:
    kind: str  # a key of EDGE_KINDS
    line: object  # shapely LineString, local


def edges(project, patch: Patch, cov: Cover) -> list[Edge]:
    """The patch's outline in runs by what lies just outside it: built (hard), shrubs (soft) or open."""
    import numpy as np

    ft = _ft(project)
    step, probe = EDGE_STEP * ft, EDGE_PROBE * ft
    built = cov.built.buffer(2.0 * ft) if not cov.built.is_empty else cov.built
    out = []
    for part in shapely.get_parts(patch.outline):
        if part.geom_type != "Polygon":
            continue
        for ring in (part.exterior, *part.interiors):
            r = np.asarray(shapely.segmentize(ring, step).coords, float)[:, :2]
            if len(r) < 3:
                continue
            a, b = r[:-1], r[1:]
            mid = (a + b) / 2.0
            d = b - a
            n = np.column_stack([-d[:, 1], d[:, 0]])
            n /= np.maximum(np.hypot(n[:, 0], n[:, 1]), 1e-12)[:, None]
            p1, p2 = mid + n * probe, mid - n * probe
            in1 = shapely.contains_xy(part, p1[:, 0], p1[:, 1])
            out_pt = np.where(in1[:, None], p2, p1)  # (whichever side is outside)
            kinds = np.full(len(mid), "open", object)
            if not cov.shrub.is_empty:
                kinds[shapely.contains_xy(cov.shrub, out_pt[:, 0], out_pt[:, 1])] = "soft"
            if not built.is_empty:
                kinds[shapely.contains_xy(built, out_pt[:, 0], out_pt[:, 1])] = "hard"
            start = 0
            for i in range(1, len(kinds) + 1):
                if i == len(kinds) or kinds[i] != kinds[start]:
                    pts = np.vstack([a[start:i], b[i - 1 : i]])
                    out.append(Edge(str(kinds[start]), shapely.LineString(pts)))
                    start = i
    # a ring whose first and last runs are of one kind: one run
    return out


def edge_lengths(project, es: list[Edge]) -> dict:
    """{kind: feet} of a patch's edges."""
    ft = _ft(project)
    out = {k: 0.0 for k in EDGE_KINDS}
    for e in es:
        out[e.kind] += e.line.length / ft
    return out


CORRIDOR_KINDS = {  # (Fen 261210 21:14: Forman's and Klemens's notes on corridor width and distance → quality)
    "strip": "Strip corridor",  # wide enough for interior all the way (Forman)
    "line": "Line corridor",  # continuous, but all edge (Forman)
    "stepping": "Stepping stones",  # broken by gaps, mostly shrubs and trees between
    "open": "Open gap",  # mostly open ground
    "broken": "Broken",  # a good share built: a barrier to most woodland species
}
QUALITY = ("Good", "Fair", "Poor")
CORRIDOR_SOURCE = (
    "Forman, Land Mosaics (1995): line and strip corridors, the narrowest width and the gaps decide; "
    "longer corridors need to be wider (USDA National Agroforestry Center, buffer guide 2.9)"
)
POOL_SOURCE = ("Calhoun & Klemens (2002): pools are used as clusters; wood frog juveniles travel about 1,550 ft, so "
               "pools that near are linked through the woods between them")  # fmt: skip
BROKEN_SHARE, STEPPING_SHARE = 0.25, 0.5
POOL_LINK_FT = 1550.0
STATION_FT = 10.0  # the corridor looked at across every this far along it
LONG_GAP_FT = 100.0  # a gap longer than this makes stepping stones poor (Ridge's start; to tune)
LONG_FOR_WIDTH = 10.0  # longer than this many times its narrowest width: poorer (Ridge's start; to tune)


@dataclass
class Corridor:
    ident: str  # C1 …, or P1 … between pools
    a: str  # patch or pool idents
    b: str
    line: object  # the shortest line between them
    strip: object  # as drawn: its narrowest width (at least Corridor width) wide, outside both ends
    length_ft: float
    kind: str  # a key of CORRIDOR_KINDS
    cover_share: float  # shrub or canopy along it (over Corridor width)
    built_share: float
    narrowest_ft: float = 0.0  # the narrowest continuous cover across it (0: a gap)
    gap_ft: float = 0.0  # its length with no cover across it, in all
    longest_gap_ft: float = 0.0
    quality: str = "Poor"
    why: list = field(default_factory=list)


def _across(line, green, built, step, half):
    """Along line every step: the width of the cover the line is in, measured square across (half each way at
    most); built at that point or not. (widths (n,), built (n,) bool)"""
    import numpy as np

    n = max(int(line.length // step), 1)
    ds = (np.arange(n) + 0.5) * line.length / n
    (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
    d = np.array([x1 - x0, y1 - y0], float)
    d /= max(np.hypot(*d), 1e-12)
    nrm = np.array([-d[1], d[0]])
    widths, hard = np.zeros(n), np.zeros(n, bool)
    for k, t in enumerate(ds):
        c = np.array([x0, y0]) + d * t
        pt = shapely.Point(*c)
        if not built.is_empty and built.intersects(pt):
            hard[k] = True
            continue
        if green.is_empty or not green.intersects(pt):
            continue
        cut = shapely.LineString([c - nrm * half, c + nrm * half]).intersection(green)
        for piece in shapely.get_parts(cut):
            if piece.distance(pt) < 1e-6:
                widths[k] = piece.length
                break
    return widths, hard


def _rate(c: Corridor, edge_depth_ft: float, least_ft: float) -> None:
    """Its kind, quality and why, from the narrowest width, the gaps, the built share and the length."""
    why = []
    if c.built_share >= BROKEN_SHARE or c.kind == "broken":
        c.kind, c.quality = "broken", "Poor"
        why.append(f"{c.built_share:.0%} of it is built: a barrier to most woodland species")
    elif c.gap_ft <= 0 and c.narrowest_ft >= 2 * edge_depth_ft:
        c.kind, c.quality = "strip", "Good"
        why.append(f"At least {c.narrowest_ft:,.0f} ft wide all the way: twice the edge depth, so interior runs "
                   "through it")  # fmt: skip
    elif c.gap_ft <= 0:
        c.kind = "line"
        c.quality = "Fair" if c.narrowest_ft >= least_ft else "Poor"
        why.append(f"Continuous but {c.narrowest_ft:,.0f} ft at its narrowest: all edge (under twice the "
                   f"{edge_depth_ft:g} ft edge depth); edge species use it, interior species less")  # fmt: skip
    elif c.cover_share >= STEPPING_SHARE:
        c.kind = "stepping"
        c.quality = "Fair" if c.longest_gap_ft <= LONG_GAP_FT else "Poor"
        why.append(f"Gaps of {c.gap_ft:,.0f} ft in all (the longest {c.longest_gap_ft:,.0f} ft) between shrubs and "
                   "trees: stepping stones")  # fmt: skip
    else:
        c.kind, c.quality = "open", "Poor"
        why.append(f"{1 - c.cover_share:.0%} open ground: only species that cross open ground use it")
    width = max(c.narrowest_ft, least_ft)
    if c.quality != "Poor" and c.length_ft > LONG_FOR_WIDTH * width:
        c.quality = QUALITY[QUALITY.index(c.quality) + 1]
        why.append(f"Long for its width ({c.length_ft:,.0f} ft over {width:,.0f} ft): a longer corridor needs to "
                   "be wider")  # fmt: skip
    if c.narrowest_ft and c.narrowest_ft < least_ft:
        why.append(f"Narrower than {least_ft:g} ft (Corridor width) at {c.narrowest_ft:,.0f} ft")
    c.why = why


def _link(project, ident, a, b, ga, gb, cov, green, st):
    from shapely.ops import nearest_points

    ft = _ft(project)
    least = max(st["CorridorWidth"], 1.0) * ft
    pa, pb = nearest_points(ga, gb)
    d = pa.distance(pb)
    if d > 0:  # (facing edges side by side: the link from the middle of where they face, not a corner)
        near = gb.boundary.intersection(ga.buffer(d * 1.001 + 1e-6, quad_segs=8))
        if not near.is_empty:
            pb = nearest_points(gb.boundary, near.centroid)[0]
            pa = nearest_points(ga, pb)[0]
    line = shapely.LineString([pa, pb])
    if line.length <= 0:
        return None
    ends = shapely.union(ga, gb)
    band = line.buffer(least / 2.0, cap_style="flat").difference(ends)
    area = band.area
    built = band.intersection(cov.built).area / area if area > 0 and not cov.built.is_empty else 0.0
    cover_ = band.intersection(green).area / area if area > 0 and not green.is_empty else 0.0
    half = max(4.0 * st["EdgeDepth"] * ft, least)
    widths, hard = _across(line, shapely.union(green, ends), cov.built, STATION_FT * ft, half)
    step = line.length / len(widths) / ft
    gaps = (widths <= 0) & ~hard
    longest, run = 0, 0
    for g in gaps:
        run = run + 1 if g else 0
        longest = max(longest, run)
    c = Corridor(ident, a, b, line, None, line.length / ft, "open", cover_, built,
                 narrowest_ft=float(widths.min()) / ft if len(widths) else 0.0, gap_ft=float(gaps.sum()) * step,
                 longest_gap_ft=longest * step)  # fmt: skip
    if hard.any() and built < BROKEN_SHARE:
        c.built_share = max(built, float(hard.mean()))
    _rate(c, st["EdgeDepth"], st["CorridorWidth"])
    w = max(c.narrowest_ft, st["CorridorWidth"]) * ft
    c.strip = line.buffer(w / 2.0, cap_style="flat").difference(ends)
    return c


def corridors(project, ps: list[Patch], cov: Cover, pls: list | None = None) -> list[Corridor]:
    """The links between neighbouring patches: each pair within Reach, unless a third patch lies nearer to both
    (it's the way through); and between vernal pools within POOL_LINK_FT (Calhoun & Klemens's clusters). Each
    the shortest line between them, rated by the cover across it (`_rate`)."""
    st = settings(project)
    ft = _ft(project)
    reach = st["Reach"] * ft
    n = len(ps)
    dist = {}
    for i in range(n):
        for j in range(i + 1, n):
            dist[(i, j)] = dist[(j, i)] = ps[i].outline.distance(ps[j].outline)
    parts = [g for g in (cov.shrub, cov.woodland) if g is not None and not g.is_empty]
    green = shapely.union_all(parts) if parts else shapely.Polygon()
    out = []
    for i in range(n):
        for j in range(i + 1, n):
            d = dist[(i, j)]
            if d <= 0 or d > reach:
                continue
            if any(dist[(i, k)] < d and dist[(j, k)] < d for k in range(n) if k not in (i, j)):
                continue
            c = _link(project, "", ps[i].ident, ps[j].ident, ps[i].outline, ps[j].outline, cov, green, st)
            if c is not None:
                out.append(c)
    out.sort(key=lambda c: c.length_ft)
    for k, c in enumerate(out, 1):
        c.ident = f"C{k}"
    links = []
    pls = pls or []
    for i in range(len(pls)):
        for j in range(i + 1, len(pls)):
            a, b = pls[i], pls[j]
            if 0 < a.outline.distance(b.outline) <= POOL_LINK_FT * ft:
                c = _link(project, "", a.ident, b.ident, a.outline, b.outline, cov, green, st)
                if c is not None:
                    links.append(c)
    links.sort(key=lambda c: c.length_ft)
    for k, c in enumerate(links, 1):
        c.ident = f"P{k}"
    return out + links


def corridor_lines(c: Corridor) -> list[str]:
    pools = c.ident.startswith("P")
    return [f"{c.a} to {c.b}: {c.length_ft:,.0f} ft across; {CORRIDOR_KINDS[c.kind].lower()}; quality {c.quality}",
            f"Narrowest cover across it {c.narrowest_ft:,.0f} ft; gaps {c.gap_ft:,.0f} ft in all; "
            f"{c.cover_share:.0%} shrub or canopy, {c.built_share:.0%} built",
            *c.why, POOL_SOURCE if pools else CORRIDOR_SOURCE]  # fmt: skip
