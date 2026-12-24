"""Soil carbon (0.33, Fen 261206): what the design does to the carbon held in the soil, long term, from RDG's own
study, **Land Cover-Adjusted Soil Organic Carbon Mapping for Massachusetts** (SOCMA, RDG 2025).

The study gives, for every soil map unit (SSURGO mukey) and each of 17 land covers (MassGIS's 2016 land
cover), the soil organic carbon held in metric tons an acre, at 0-30 cm, 0-100 cm and the full depth; and,
for the 8 upland covers, what changing one cover into another multiplies the carbon at 0-100 cm by, with its
bootstrap 95% range (`CONVERSIONS`, its Land Cover SOC Conversion Table, copied here as sent).

How Ridge uses it (every assumption, said; ARCHITECTURE.md "Carbon" lists them too):

* **The table** (mukey x land cover) lives in the office library, `SoilCarbon.csv` (`import_study` writes it
  from the study's GeoPackage). Ridge's soil units carry their mukey (`Ridge_Soil.MapUnitKey`).
* **The existing land cover** of each soil unit, as shares (`Ridge_SoilCarbon.ExistingCover` on the unit):
  read in QGIS at Refresh from the study's own streamed map of today's carbon at 0-100 cm (`intake/socma.py`).
  The map holds carbon, not cover: each cell's cover is taken to be the one whose table value for that soil
  is nearest the map's (`infer`). Where the map has none, the project's fallback (`settings`); a Planting Area
  can say what is under it (its Existing land cover).
* **The design's land cover**, the first that applies (Fen 261206, `design_pieces`): sealed hardscape and
  buildings are Impervious; permeable hardscape is left out (flagged: to resolve); a Planting Area by its
  Land cover option, or by its plants (mostly grasses and forbs: Grassland; shrubs: Scrub/Shrub; trees:
  Deciduous or Evergreen Forest); a new tree's or shrub's mature canopy; ground graded or cleared and not
  covered by anything above: Developed Open Space (flagged: to resolve). Anything else: unchanged.
* **The change** in each piece: the table's carbon for the soil and the existing cover x (multiplier - 1),
  over its area, as CO2e (x 44/12). Long term: the study's figures are where the soil settles over decades,
  not what happens this year. Only the 0-100 cm figures have multipliers.
* **Grading disturbs** the top 30 cm where it cuts or fills: its carbon is said apart, as at risk (how much
  is lost depends on how the topsoil is kept), not added to the change.
* Not counted, and said: covers the study has no multipliers for (wetlands, bare land, shore, cranberry);
  places with no soil unit or no known existing cover. Massachusetts only.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely

from .pset_cache import cached_pset

SOURCE = "Land Cover-Adjusted Soil Organic Carbon Mapping for Massachusetts (SOCMA, RDG 2025)"
TABLE_FILE = "SoilCarbon.csv"
STUDY_TABLE = "mapunit_SOC_result_metadata_oct7"  # (the GeoPackage's table)
COG_100 = "/vsicurl/https://storage.googleapis.com/socma/current_soc_100cm_mt-acre_ma.tif"
PSET = "Ridge_SoilCarbon"
SETTINGS = "Ridge_SoilCarbonSettings"
CO2_PER_C = 44.0 / 12.0
ACRE_M2 = 4046.8564224
DEPTHS = ("30", "100", "999")

UPLAND = (
    "Impervious",
    "Developed Open Space",
    "Grassland",
    "Pasture/Hay",
    "Cultivated Land",
    "Scrub/Shrub",
    "Deciduous Forest",
    "Evergreen Forest",
)

_CONVERSIONS = """Impervious,Evergreen Forest,9.9,9.6,10.2
Impervious,Deciduous Forest,9.8,9.5,10.1
Impervious,Scrub/Shrub,7.7,7.5,7.9
Impervious,Pasture/Hay,5.4,5.2,5.6
Impervious,Cultivated Land,5.2,5.0,5.5
Impervious,Grassland,4.8,4.6,4.9
Impervious,Developed Open Space,3.9,3.8,4.0
Developed Open Space,Evergreen Forest,2.6,2.6,2.7
Developed Open Space,Deciduous Forest,2.6,2.5,2.7
Developed Open Space,Scrub/Shrub,2.1,2.0,2.1
Grassland,Deciduous Forest,2.0,2.0,2.0
Grassland,Evergreen Forest,2.0,2.0,2.0
Cultivated Land,Deciduous Forest,1.8,1.8,1.8
Cultivated Land,Evergreen Forest,1.8,1.8,1.8
Pasture/Hay,Deciduous Forest,1.8,1.8,1.8
Pasture/Hay,Evergreen Forest,1.8,1.8,1.8
Grassland,Scrub/Shrub,1.6,1.6,1.6
Developed Open Space,Pasture/Hay,1.4,1.4,1.5
Pasture/Hay,Scrub/Shrub,1.4,1.4,1.4
Cultivated Land,Scrub/Shrub,1.4,1.4,1.4
Developed Open Space,Cultivated Land,1.4,1.4,1.5
Developed Open Space,Grassland,1.3,1.2,1.3
Scrub/Shrub,Deciduous Forest,1.3,1.3,1.3
Scrub/Shrub,Evergreen Forest,1.3,1.3,1.3
Grassland,Pasture/Hay,1.1,1.1,1.1
Grassland,Cultivated Land,1.1,1.1,1.1
Evergreen Forest,Deciduous Forest,1.1,1.0,1.1
Cultivated Land,Pasture/Hay,1.0,1.0,1.0
Pasture/Hay,Cultivated Land,1.0,1.0,1.0
Deciduous Forest,Evergreen Forest,0.9,0.9,1.0
Cultivated Land,Grassland,0.9,0.9,0.9
Pasture/Hay,Grassland,0.9,0.9,0.9
Evergreen Forest,Scrub/Shrub,0.8,0.8,0.8
Deciduous Forest,Scrub/Shrub,0.8,0.8,0.8
Grassland,Developed Open Space,0.8,0.8,0.8
Scrub/Shrub,Cultivated Land,0.7,0.7,0.7
Cultivated Land,Developed Open Space,0.7,0.7,0.7
Scrub/Shrub,Pasture/Hay,0.7,0.7,0.7
Pasture/Hay,Developed Open Space,0.7,0.7,0.7
Scrub/Shrub,Grassland,0.6,0.6,0.6
Evergreen Forest,Pasture/Hay,0.6,0.6,0.6
Deciduous Forest,Pasture/Hay,0.6,0.5,0.6
Deciduous Forest,Cultivated Land,0.5,0.5,0.6
Evergreen Forest,Cultivated Land,0.5,0.5,0.6
Deciduous Forest,Grassland,0.5,0.5,0.5
Evergreen Forest,Grassland,0.5,0.5,0.5
Scrub/Shrub,Developed Open Space,0.5,0.5,0.5
Deciduous Forest,Developed Open Space,0.4,0.4,0.4
Evergreen Forest,Developed Open Space,0.4,0.4,0.4
Developed Open Space,Impervious,0.3,0.2,0.3
Grassland,Impervious,0.2,0.2,0.2
Cultivated Land,Impervious,0.2,0.2,0.2
Pasture/Hay,Impervious,0.2,0.2,0.2
Scrub/Shrub,Impervious,0.1,0.1,0.1
Deciduous Forest,Impervious,0.1,0.1,0.1
Evergreen Forest,Impervious,0.1,0.1,0.1"""
CONVERSIONS = {
    (a, b): (float(m), float(lo), float(hi))
    for a, b, m, lo, hi in (line.split(",") for line in _CONVERSIONS.splitlines())
}

# A Planting Area's Land cover option (Fen 261206; the mapping sent to RDG's colleagues to check)
AREA_COVERS = (
    ("auto", "From its plants"),
    ("lawn", "Lawn or turf"),
    ("meadow", "Meadow"),
    ("shrubs", "Shrubs"),
    ("deciduous", "Deciduous trees"),
    ("evergreen", "Evergreen trees"),
    ("food_forest", "Food forest, orchard"),
    ("vegetables", "Vegetable garden, annual crops"),
    ("hay", "Hay or grazing"),
    ("rain_garden", "Rain garden"),
    ("mulched", "Mulched bed"),
)
AREA_COVER = {
    "lawn": "Developed Open Space",
    "meadow": "Grassland",
    "shrubs": "Scrub/Shrub",
    "deciduous": "Deciduous Forest",
    "evergreen": "Evergreen Forest",
    "food_forest": "Deciduous Forest",
    "vegetables": "Cultivated Land",
    "hay": "Pasture/Hay",
    "rain_garden": "Grassland",
    "mulched": "Developed Open Space",
}
# what is a best guess for now (Fen 261206: "flag it to be resolved"; "lets map it later")
FLAGS = {
    "food_forest": "Food forest counted as Deciduous Forest for now (to map later)",
    "rain_garden": "Rain garden counted as Grassland (to check)",
    "mulched": "Mulched bed counted as Developed Open Space (to check)",
    "permeable": "Permeable paving left out, no change counted (to resolve)",
    "graded": "Graded and not planted counted as Developed Open Space (to resolve)",
    "cleared": "Cleared and not planted counted as Developed Open Space (to resolve)",
    "demolished": "A demolished building's footprint counted as Developed Open Space (to resolve)",
}
CAVEATS = (
    "Long term: where the soil settles over decades, not this year's change.",
    "Massachusetts only (the study's soils and land cover).",
    "At 0-100 cm, the depth the study's multipliers are for.",
    "Wetlands, bare land, shore and cranberry have no multipliers: left as they are.",
    "The study finds Cultivated Land holding more carbon than Developed Open Space, against what is expected "
    "(its report explains why); changes between the two follow its figures.",
)
PERMEABLE_WORDS = ("gravel", "stone dust", "permeable", "deck", "crushed stone", "pervious")


# ---------------------------------------------------------------------- the study's table


def import_study(gpkg, folder) -> int:
    """The study's mukey x land cover table (its GeoPackage, read with SQLite) written as SoilCarbon.csv in the
    office library's folder. Returns how many rows."""
    import sqlite3

    gpkg, folder = Path(gpkg), Path(folder)
    con = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        name = (
            STUDY_TABLE
            if STUDY_TABLE in tables
            else next((t for t in tables if t.startswith("mapunit_") and "soc" in t.lower()), None)
        )
        if name is None:
            raise ValueError(f"{gpkg.name} isn't the study's table (no mapunit_…SOC… table in it)")
        rows = con.execute(
            f'SELECT mukey, landcover, soc_mtAcre0_30, soc_mtAcre0_100, soc_mtAcre0_999 FROM "{name}"'
        ).fetchall()
    finally:
        con.close()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / TABLE_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mukey", "landcover", "soc_0_30", "soc_0_100", "soc_0_999"])
        for r in rows:
            w.writerow([r[0], r[1], *(round(float(v), 4) if v is not None else "" for v in r[2:])])
    Table._cache.clear()
    return len(rows)


class Table:
    """The office library's SoilCarbon.csv: {(mukey, cover): (t C/acre at 0-30, 0-100, full depth)}."""

    _cache: dict = {}

    def __init__(self, folder):
        self.path = Path(folder) / TABLE_FILE if folder else None
        self.rows: dict = {}
        self.by_key: dict = {}
        if self.path is None or not self.path.exists():
            return
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                vals = tuple(float(r[k]) if r.get(k) not in (None, "") else np.nan
                             for k in ("soc_0_30", "soc_0_100", "soc_0_999"))  # fmt: skip
                self.rows[(str(r["mukey"]), r["landcover"])] = vals
                self.by_key.setdefault(str(r["mukey"]), {})[r["landcover"]] = vals

    @classmethod
    def of(cls, folder) -> Table:
        p = Path(folder) / TABLE_FILE if folder else None
        stamp = (str(p), p.stat().st_mtime) if p is not None and p.exists() else (str(p), None)
        if stamp not in cls._cache:
            cls._cache.clear()
            cls._cache[stamp] = cls(folder)
        return cls._cache[stamp]

    def __bool__(self) -> bool:
        return bool(self.rows)

    def soc(self, mukey, cover, depth="100") -> float | None:
        v = self.rows.get((str(mukey), cover))
        if v is None:
            return None
        x = v[DEPTHS.index(depth)]
        return None if np.isnan(x) else float(x)

    def infer(self, mukey, soc100) -> str | None:
        """The cover whose figure for this soil is nearest a map's carbon at 0-100 cm (uplands first in a tie)."""
        covers = self.by_key.get(str(mukey))
        if not covers or soc100 is None or not np.isfinite(soc100):
            return None
        best = min(covers.items(), key=lambda kv: (abs(kv[1][1] - soc100), kv[0] not in UPLAND, kv[0]))
        return best[0]


def table(project=None) -> Table:
    from . import assemblies

    return Table.of(assemblies.library_folder())


def multiplier(a, b) -> tuple | None:
    """(multiplier, low, high) for changing cover a into b at 0-100 cm; (1, 1, 1) unchanged; None when the
    study has none (a or b not an upland cover)."""
    if a == b:
        return (1.0, 1.0, 1.0)
    return CONVERSIONS.get((a, b))


# ---------------------------------------------------------------------- settings and stored values


def settings(project) -> dict:
    v = cached_pset(project.ifc_project, SETTINGS) or {}
    return {"on": bool(v.get("On")), "fallback": str(v.get("Fallback") or "")}


def set_settings(project, on=None, fallback=None) -> None:
    if fallback not in (None, "") and fallback not in UPLAND:
        raise ValueError(f"{fallback!r} isn't one of the study's upland land covers")
    now = settings(project)
    project.set_pset(project.ifc_project, SETTINGS, {
        "On": now["on"] if on is None else bool(on),
        "Fallback": now["fallback"] if fallback is None else str(fallback),
    })  # fmt: skip


def existing_cover(unit) -> dict:
    """A soil unit's existing land cover as shares {cover: share} (as read from the study's map), {} unknown."""
    try:
        return {
            k: float(v) for k, v in json.loads((cached_pset(unit, PSET) or {}).get("ExistingCover") or "{}").items()
        }
    except (TypeError, ValueError):
        return {}


def set_existing_cover(project, unit, shares: dict, said="") -> None:
    total = sum(shares.values()) or 1.0
    project.set_pset(unit, PSET, {
        "ExistingCover": json.dumps({k: round(v / total, 4) for k, v in sorted(shares.items()) if v > 0}),
        "ReadFrom": said or None,
    })  # fmt: skip


def covers_from_map(project, tbl: Table, xy, soc100) -> dict:
    """{soil unit: {cover: cells}} from map samples: points (local) and their carbon at 0-100 cm."""
    from . import soils

    out = {}
    xy, soc100 = np.asarray(xy, float).reshape(-1, 2), np.asarray(soc100, float).ravel()
    pts = shapely.points(xy)
    for u in soils.units(project):
        area = soils._area_of(u)
        key = (cached_pset(u, soils.PSET) or {}).get("MapUnitKey")
        if area is None or not key:
            continue
        inside = shapely.contains(area, pts)
        tally = {}
        for v in soc100[inside]:
            c = tbl.infer(key, v)
            if c is not None:
                tally[c] = tally.get(c, 0) + 1
        if tally:
            out[u] = tally
    return out


def area_cover(el) -> str:
    """A Planting Area's Land cover option (AREA_COVERS' keys)."""
    v = str((cached_pset(el, PSET) or {}).get("DesignCover") or "auto")
    return v if v in dict(AREA_COVERS) else "auto"


def area_existing(el) -> str:
    """What a Planting Area says is under it now ('' = the study's map)."""
    v = str((cached_pset(el, PSET) or {}).get("ExistingCover") or "")
    return v if v in UPLAND else ""


def set_area(project, el, cover=None, existing=None) -> None:
    if cover is not None and cover not in dict(AREA_COVERS):
        raise ValueError(f"{cover!r} isn't a land cover choice")
    if existing not in (None, "") and existing not in UPLAND:
        raise ValueError(f"{existing!r} isn't one of the study's upland land covers")
    vals = {}
    if cover is not None:
        vals["DesignCover"] = cover
    if existing is not None:
        vals["ExistingCover"] = existing or None
    project.set_pset(el, PSET, vals)


# ---------------------------------------------------------------------- the design's land cover


@dataclass
class Piece:
    shape: object  # shapely, local
    cover: str | None  # None: left out (no change counted)
    what: str  # where it came from, said
    flag: str = ""  # FLAGS key
    existing: str = ""  # what is under it, when its element says (a Planting Area)
    graded: bool = False


def _plants_cover(project, el) -> tuple:
    """A Planting Area by its plants: the type most of its mix is (shares), as a cover."""
    from . import plantareas, plants

    shares = {}
    for m in plantareas.mix(el):
        try:
            t = project.model.by_guid(m.get("plant"))
        except (RuntimeError, TypeError):
            continue
        kind = plants.plant_type(t)
        if kind == "Tree" and _evergreen(project, t):
            kind = "Evergreen"
        shares[kind] = shares.get(kind, 0.0) + float(m.get("share") or 0.0)
    if not shares:
        return "Grassland", ""  # (a Planting Area with no mix yet: meadow)
    top = max(shares.items(), key=lambda kv: kv[1])[0]
    return {"Tree": "Deciduous Forest", "Evergreen": "Evergreen Forest", "Shrub": "Scrub/Shrub"}.get(
        top, "Grassland"
    ), ""


def _evergreen(project, t) -> bool:
    from . import plantlife

    try:
        a = plantlife.day_of_year(plantlife.value(project, t, "LeafOut")[0])
        b = plantlife.day_of_year(plantlife.value(project, t, "LeafFall")[0])
        return plantlife._evergreen(a, b)
    except Exception:
        return False


def _permeable(project, el) -> bool:
    """Its top layer (what the rain meets: a gravel base under pavers doesn't count) or its name says so."""
    from . import assemblies

    try:
        layers = assemblies.layers_of(project, el)
        names = str(layers[0][0]).lower() if layers else ""
    except Exception:
        names = ""
    names += " " + str(el.Name or "").lower()
    return any(w in names for w in PERMEABLE_WORDS)


def _earthworks_shape(el):
    """Where an earthworks element lies, in plan (its body's triangles; its footprint when it has none)."""
    from . import states

    for rep in states.representations(el):
        if rep.RepresentationIdentifier == "Body":
            fs = rep.Items[0]
            v = np.asarray(fs.Coordinates.CoordList, float)[:, :2]
            t = np.asarray(fs.CoordIndex, int) - 1
            tris = [shapely.Polygon(v[k]) for k in t if shapely.Polygon(v[k]).area > 1e-9]
            return shapely.union_all(tris).buffer(0) if tris else None
    for rep in states.representations(el):
        if rep.RepresentationIdentifier == "FootPrint":
            pts = np.asarray(rep.Items[0].Elements[0].Points.CoordList, float)
            return shapely.Polygon(pts).buffer(0) if len(pts) >= 3 else None
    return None


def design_pieces(project, sid) -> list[Piece]:
    """The design's land cover in state sid, where it differs from the existing state's (its elements new
    here), first that applies first; each piece already cut by those before it."""
    from . import (
        clearing,
        earthworks,
        fromscan,
        hardscape,
        phases,
        plantareas,
        plantbrowser,
        plantlife,
        plants,
        states,
        structures,
    )
    from .sampling import GradeSampler

    pid = phases.phase_of_state(project, sid)
    first = phases.phases(project)[0]["id"]
    ex_sid = phases.base_of(project, first)
    raw = []
    # 1. hardscape and buildings
    before = {e.GlobalId for e in hardscape.elements(project, ex_sid)} if ex_sid != sid else set()
    grade = GradeSampler(project, sid)
    for el, poly in hardscape.footprints(project, sid, grade):
        if el.GlobalId in before:
            continue
        if _permeable(project, el):
            raw.append(Piece(poly, None, el.Name or "Hardscape", "permeable"))
        else:
            raw.append(Piece(poly, "Impervious", el.Name or "Hardscape"))
    for b in structures.buildings(project, sid):
        fp = fromscan.footprint(project, b, sid)
        if fp is None or fp.is_empty:
            continue
        up_now, up_first = fromscan.standing(project, b, pid), fromscan.standing(project, b, first)
        demolished = fromscan.demolished_in(project, b)
        gone_now = bool(demolished) and not up_now  # (0.105.55: gone from the phase it is demolished in)
        if structures.origin(b) == "scan":
            if gone_now:
                raw.append(Piece(fp, "Developed Open Space", b.Name or "Building", "demolished"))
            continue  # (standing: in the study's map already)
        if up_now and up_first and pid == first:
            continue
        if up_now:
            raw.append(Piece(fp, "Impervious", b.Name or "Building"))
    # 2. Planting Areas new in this phase
    for el in plantareas.elements(project, sid):
        if plantareas.status_in(project, el, pid) in ("Existing", plants.GONE):
            continue
        key = area_cover(el)
        cover, flag = (AREA_COVER[key], key if key in FLAGS else "") if key != "auto" else _plants_cover(project, el)
        raw.append(Piece(plantareas.outline(el), cover, el.Name or "Planting Area", flag, area_existing(el)))
    # 3. new trees' and shrubs' mature canopies
    for el in plants.plants(project):
        if not states.visible(project, el, sid) or plants.status_in(project, el, pid) != "New":
            continue
        t = plants.ifcopenshell.util.element.get_type(el)
        kind = plants.plant_type(t) if t is not None else ""
        if kind not in ("Tree", "Shrub"):
            continue
        spread = plantbrowser.own_values(el).get("MatureSpread") or plantlife.value(project, t, "MatureSpread")[0]
        x, y, _z = states.position(project, el, sid)
        cover = (
            "Scrub/Shrub"
            if kind == "Shrub"
            else ("Evergreen Forest" if _evergreen(project, t) else "Deciduous Forest")
        )
        raw.append(Piece(shapely.Point(x, y).buffer(max(float(spread), 0.1) / 2.0, 16), cover, el.Name or kind))
    # 4. graded, then cleared, and nothing above
    ex_works = {e.GlobalId for e in earthworks.elements(project, ex_sid)} if ex_sid != sid else set()
    for el in earthworks.elements(project, sid):
        if el.GlobalId in ex_works:
            continue
        shp = _earthworks_shape(el)
        if shp is not None and not shp.is_empty:
            raw.append(Piece(shp, "Developed Open Space", el.Name or "Grading", "graded", graded=True))
    for el in clearing.all_clearings(project):
        ph = clearing.phase_of(el)
        if ph and ph in phases.start_chain(project, pid) and ph != first:
            raw.append(Piece(clearing.outline(el), "Developed Open Space", el.Name or "Clearing", "cleared"))
    out, taken = [], None
    for pc in raw:
        shp = shapely.make_valid(pc.shape)
        if taken is not None:
            shp = shp.difference(taken)
        whole = shapely.make_valid(pc.shape)
        taken = whole if taken is None else taken.union(whole)
        if shp.is_empty or shp.area <= 1e-6:
            continue
        pc.shape = shp
        out.append(pc)
    return out


# ---------------------------------------------------------------------- the change


@dataclass
class Change:
    """What the design does to the soil's carbon, long term (t CO2e; more held in the soil is positive)."""

    mid: float = 0.0
    low: float = 0.0
    high: float = 0.0
    disturbed: float = 0.0  # t CO2e in the top 30 cm where the grading cuts or fills (at risk)
    acres: dict = field(default_factory=dict)  # design cover -> acres changed to it
    unknown_acres: float = 0.0  # no soil unit, or its existing cover not known
    fixed_acres: float = 0.0  # covers with no multiplier: left as they are
    flags: set = field(default_factory=set)
    missing: str = ""  # why nothing could be worked out ("" when it could)


def _acres(project, area) -> float:
    return float(area) * project.length_unit.metres**2 / ACRE_M2


def change(project, sid, tbl: Table | None = None) -> Change:
    from . import soils

    out = Change()
    tbl = tbl if tbl is not None else table(project)
    if not tbl:
        out.missing = "The study's table isn't in the office library yet: bring it in (Soil carbon › the table)"
        return out
    units = []
    for u in soils.units(project):
        area = soils._area_of(u)
        key = (cached_pset(u, soils.PSET) or {}).get("MapUnitKey")
        if area is not None and key:
            units.append((u, shapely.make_valid(area), str(key)))
    if not units:
        out.missing = "No soil units with a map unit key: bring in the soil survey first (Soils)"
        return out
    fallback = settings(project)["fallback"]
    lo = mid = hi = 0.0
    for pc in design_pieces(project, sid):
        if pc.flag:
            out.flags.add(pc.flag)
        rest = pc.shape
        for u, area, key in units:
            part = pc.shape.intersection(area)
            if part.is_empty:
                continue
            rest = rest.difference(area)
            acres = _acres(project, part.area)
            shares = (
                {pc.existing: 1.0} if pc.existing else (existing_cover(u) or ({fallback: 1.0} if fallback else {}))
            )
            if not shares:
                out.unknown_acres += acres
                continue
            if pc.graded:
                for c, s in shares.items():
                    v30 = tbl.soc(key, c, "30")
                    if v30 is not None:
                        out.disturbed += v30 * acres * s * CO2_PER_C
            if pc.cover is None:
                continue
            for c, s in shares.items():
                m = multiplier(c, pc.cover)
                base = tbl.soc(key, c, "100")
                if m is None or base is None:
                    out.fixed_acres += acres * s
                    continue
                k = base * acres * s * CO2_PER_C
                mid, lo, hi = mid + k * (m[0] - 1), lo + k * (m[1] - 1), hi + k * (m[2] - 1)
            out.acres[pc.cover] = out.acres.get(pc.cover, 0.0) + acres
        if not rest.is_empty and rest.area > 1e-6:
            out.unknown_acres += _acres(project, rest.area)
    out.mid, out.low, out.high = mid, min(lo, hi), max(lo, hi)
    return out


def tonnes(t: float) -> str:
    return f"{t:+,.1f} t" if abs(t) < 100 else f"{t:+,.0f} t"


def lines(project, c: Change, label: str = "") -> list[str]:
    """The change said in plain words (the panel's and the HUD's)."""
    if c.missing:
        return [c.missing]
    head = f"{label}: " if label else ""
    out = [f"{head}{tonnes(c.mid)} CO2e held in the soil, long term ({tonnes(c.low)} to {tonnes(c.high)}, 95%)"]
    if c.acres:
        out.append("Changed to: " + ", ".join(f"{k} {v:,.2f} ac" for k, v in sorted(c.acres.items())))
    if c.disturbed:
        out.append(f"The grading disturbs the top 30 cm holding {c.disturbed:,.1f} t CO2e: kept if the topsoil is "
                   "kept and spread again")  # fmt: skip
    if c.unknown_acres > 0.005:
        out.append(f"{c.unknown_acres:,.2f} ac not counted: no soil unit there, or what grows there now isn't known")
    if c.fixed_acres > 0.005:
        out.append(f"{c.fixed_acres:,.2f} ac left as they are: wetland, bare land or shore (no multipliers)")
    out += [FLAGS[f] for f in sorted(c.flags)]
    return out


def by_phase(project, tbl: Table | None = None) -> list[tuple[str, Change]]:
    """[(phase name, its change)] for every phase after the first (the existing one)."""
    from . import phases

    tbl = tbl if tbl is not None else table(project)
    out = []
    for ph in phases.phases(project)[1:]:
        out.append((ph["name"], change(project, phases.base_of(project, ph["id"]), tbl)))
    return out
