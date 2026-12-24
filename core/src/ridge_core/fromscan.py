"""From Ridge Points (0.32, renamed 0.33): what the point cloud plugin found in a scan, brought into the IFC.

Ridge Points (github.com/RDG-coop/ridge-points; Ridge-PCC until its 0.7) finds trees and buildings in lidar
scans and writes ordinary files: a GeoPackage, `<site>_points.gpkg` (`<site>_pcc.gpkg` before contract 5;
both read), and beside each scan a labeled cloud, `<source>_points.copc.laz`, whose points carry the
TreeID of the tree they belong to (its docs/CONTRACT.md). Ridge reads them; neither imports the other's
code. The GeoPackage is read here with SQLite alone (no GDAL), so both apps can bring it in.

* **Trees** (layer `trees`): each an Existing plant of type Tree, species "Unknown tree", at its trunk,
  its height and canopy its own values (plantbrowser.OwnValues), its trunk diameter kept; 0.33 (Fen
  261206): only those inside a chosen outline, as tall as a least height and as sure as a least
  confidence; how it was found (`method`) and its traced trunks (`trunks`, as lines) kept with it.
* **Buildings** (`buildings`, `building_walls`, `building_roofs`, `building_openings`): IFC's own
  building, the way Bonsai's tools build one, so Bonsai edits them: an IfcBuilding under the site with
  one IfcBuildingStorey; an IfcWall a wall line (its line is the wall's **outside face** and its
  thickness goes inward, Fen 261206: "oriented from the outside in so that changes in thickness dont
  change the location to the exterior"), typed by an "Existing wall" assembly (an IfcWallType with a
  material layer set; the wall has its usage), corners joined; contract 5's wall faces (the wall from
  the ground to the roof's underside along it, gable ends to their peak) give each wall its outline in
  elevation, pushed inward by its thickness; the steps between roof levels are short walls of their own;
  an IfcRoof of IfcSlab (ROOF) faces typed by "Existing roof"; windows and doors in IfcOpeningElements
  voiding their wall. Every element's Pset_*Common.Status is EXISTING. Inside walls are left out (Fen
  261206). A design can demolish a building at a phase (Ridge_Building's events, as a plant's Remove).

Each thing brought in carries Ridge_FromScan: which file and run, its id there, its confidence, and a
fingerprint of what it was when brought in. Bringing the file in again updates what nobody changed,
leaves alone (and lists) what someone has, and lists what the new run no longer has (never deleted).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np
import shapely

from .pset_cache import cached_pset

PSET = "Ridge_FromScan"
BUILDING_PSET = "Ridge_Building"
# Ridge Points' (Ridge-PCC's) contract versions Ridge reads: the major (`contract_version`); any minor of one
# (`contract_minor`, from 6.0) is read, and what Ridge doesn't know in it is passed over (Ridge Points' contract 6.0,
# 261220: its docs/briefs/2026-12-20-fenjoh-contract-6-for-ridge.md)
CONTRACTS = (1, 2, 3, 4, 5, 6)
PLUGIN = "Ridge Points"
# the labelled clouds beside each scan: Ridge Points 0.8.7.5 and later name them `<source>_classified.copc.laz`
# (`<site>_airborne_classified.copc.laz` for the airborne one) and `<code>_scan_final.copc.laz` (0.104.0, the outside
# review of 0.102.0: Ridge still looked only for the older names, and found no cloud for a current run); the older
# `_points` and `_pcc` still read
CLOUD_SUFFIXES = ("_classified.copc.laz", "_scan_final.copc.laz", "_points.copc.laz", "_pcc.copc.laz")
CLOUD_GLOBS = ("*_airborne_classified.copc.laz", "*_scan_final.copc.laz")  # (by site or run, not scan)
# contract 6: the labelled clouds by their roles in the run's own list of outputs (never by their names); the ground
# scans' every-point cloud (`cloud_ground_all_points`) is left out, as the contract says: `cloud_ground` is the one
CLOUD_ROLES = ("cloud_air", "cloud_ground")
SPECIES = "Unknown tree"  # (before 0.102.0: the scanned trees' species, a Tree)
CHANGED_KEPT = "changed here since they were brought in, left as they are"
FOREST_SPECIES = "Forest (Ridge Points)"  # 0.102.0 (Fen 261220: "thats where the ridge points go into by default")
WALL, ROOF = "Existing wall", "Existing roof"
DEFAULT_WALL_IN, DEFAULT_ROOF_IN = 6.0, 8.0  # Fen 261206: "just the defaults is fine"
CHECK_BELOW = 0.5  # what is less sure than this is marked "check this"
UNITS = {"us survey foot": 1200.0 / 3937.0, "foot": 0.3048, "international foot": 0.3048, "metre": 1.0, "meter": 1.0}


class ScanFileError(ValueError):
    pass


# ---------------------------------------------------------------------------- reading the GeoPackage


def _geometry(blob):
    """A GeoPackage geometry (its header, then WKB) as shapely, or None."""
    if blob is None:
        return None
    b = bytes(blob)
    if b[:2] != b"GP":
        return shapely.from_wkb(b)
    flags = b[3]
    env = (flags >> 1) & 0x07
    size = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(env, 0)
    return shapely.from_wkb(b[8 + size :])


@dataclass
class ScanRun:
    """One GeoPackage of Ridge Points', read: its run's facts and its layers' rows."""

    path: Path
    info: dict
    layers: dict = field(default_factory=dict)  # name -> [row dict, with "geom"]

    @property
    def version(self) -> int:
        try:
            return int(self.info.get("contract_version") or 1)
        except (TypeError, ValueError):
            return 0

    @property
    def minor(self) -> int:
        """The contract's minor version (6.0 on); 0 before it had one."""
        try:
            return int(self.info.get("contract_minor") or 0)
        except (TypeError, ValueError):
            return 0

    def outputs(self) -> list:
        """The run's own list of the files it made (contract 6): [{"role", "path", "bytes", "sha256"}], path relative
        to this GeoPackage's folder. [] for an older run, or a list Ridge can't read."""
        try:
            got = json.loads(self.info.get("outputs") or "[]")
        except (TypeError, ValueError):
            return []
        return [o for o in got if isinstance(o, dict)] if isinstance(got, list) else []

    def output(self, role) -> Path | None:
        """The file the run made in a role (contract 6), when it is there; else None."""
        for o in self.outputs():
            if o.get("role") == role and o.get("path"):
                f = self.path.parent.joinpath(*str(o["path"]).split("/"))
                if f.is_file():
                    return f
        return None

    @property
    def unit_m(self) -> float:
        """Meters in one of the file's units (its heights and widths too)."""
        name = str(self.info.get("units") or "").strip().lower()
        if name not in UNITS:
            raise ScanFileError(f"{self.path.name}: its units (“{self.info.get('units')}”) aren't ones Ridge knows")
        return UNITS[name]

    @property
    def epsg(self) -> int | None:
        import re

        m = re.search(r"(\d{4,6})", str(self.info.get("crs") or ""))
        return int(m.group(1)) if m else None

    @property
    def label(self) -> str:
        run, made_by = self.info.get("run_at") or "?", self.info.get("plugin_version") or "?"
        return f"{self.path.name}, run {run} ({PLUGIN} {made_by})"

    def rows(self, name) -> list:
        return self.layers.get(name, [])

    @property
    def contents(self) -> str:
        """What it found, in a few words."""
        n, b = len(self.rows("trees")), len(self.rows("buildings"))
        return f"{n} tree{'s' if n != 1 else ''}, {b} building{'s' if b != 1 else ''}"


LAYERS = (
    "trees",
    "trunks",
    "buildings",
    "building_walls",
    "building_wall_faces",
    "building_roof_steps",
    "building_roofs",
    "building_openings",
)


def open_run(path) -> ScanRun:
    """Read a Ridge Points GeoPackage. Says plainly what is wrong with one Ridge can't read. A file holding
    several runs (one row each in run_info) is read as its last."""
    path = Path(path)
    if not path.exists():
        raise ScanFileError(f"{path} isn't there")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "run_info" not in tables:
            raise ScanFileError(f"{path.name} isn't a {PLUGIN} file (it has no run_info)")
        con.row_factory = sqlite3.Row
        runs = [dict(r) for r in con.execute("SELECT * FROM run_info")]
        if not runs:
            raise ScanFileError(f"{path.name} has no run recorded")
        info = runs[-1]
        geom_cols = {}
        if "gpkg_geometry_columns" in tables:
            geom_cols = {
                r["table_name"]: r["column_name"]
                for r in con.execute("SELECT table_name, column_name FROM gpkg_geometry_columns")
            }
        run = ScanRun(path, info)
        if run.version not in CONTRACTS:
            raise ScanFileError(
                f"{path.name} was written by a {PLUGIN} this Ridge doesn't know (its contract "
                f"version {info.get('contract_version')}; Ridge reads {', '.join(map(str, CONTRACTS))}). "
                f"Update Ridge, or run an older {PLUGIN}"
            )
        for name in LAYERS:
            if name not in tables:
                continue
            gc = geom_cols.get(name, "geom")
            out = []
            for r in con.execute(f'SELECT * FROM "{name}"'):
                d = dict(r)
                d["geom"] = _geometry(d.pop(gc, None))
                out.append(d)
            run.layers[name] = out
        return run
    finally:
        con.close()


def _check_crs(project, run) -> None:
    if run.epsg is not None and int(run.epsg) != int(project.epsg):
        raise ScanFileError(
            f"{run.path.name} is in EPSG:{run.epsg} and the project in EPSG:{project.epsg}: run "
            f"{PLUGIN} on the scan in the project's coordinate system"
        )


def _num(v, default=None):
    try:
        return default if v is None else float(v)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------- what was brought in


@dataclass
class Brought:
    """What bringing a file in did, said in plain words (never silently)."""

    what: str
    added: int = 0
    updated: int = 0
    kept: list = field(default_factory=list)  # (name, why): changed here since, so left alone
    missing: list = field(default_factory=list)  # names the new run no longer has (left in place)
    to_check: int = 0
    unstacked: int = 0  # (0.105.35) trees found standing on one spot, put back where the scan has them
    skipped: list = field(default_factory=list)  # (id, why)
    left: dict = field(default_factory=dict)  # why -> how many: not brought in, as asked (0.33)
    notes: list = field(default_factory=list)  # anything else to say (0.100.0)
    removed: int = 0  # brought in before and left out now: taken out (0.102.0)

    @property
    def left_out(self) -> int:
        return sum(self.left.values())

    def said(self) -> list:
        out = [
            f"{self.what}: {self.added} added, {self.updated} updated"
            + (f", {self.removed} taken out (brought in before, left out now)" if self.removed else "")
        ]
        if self.left:
            out.append(f"{self.left_out} left out, as asked: " + ", ".join(f"{n} {w}" for w, n in self.left.items()))
        if self.to_check:
            out.append(f"{self.to_check} marked “check this” (the scan was less sure of them)")
        if self.unstacked:
            out.append(f"{self.unstacked} that stood on one spot put back where the scan has them")
        by_why: dict = {}  # (0.102.0: each reason its own line; Site D's said "changed here" of ones only left out)
        for n, w in self.kept:
            by_why.setdefault(w, []).append(n)
        for w, names in by_why.items():
            out.append(f"{len(names)} {w}: " + ", ".join(names[:8]) + ("…" if len(names) > 8 else ""))
        if self.missing:
            out.append(
                f"{len(self.missing)} no longer in this run, left in place: "
                + ", ".join(self.missing[:8])
                + ("…" if len(self.missing) > 8 else "")
            )
        if self.skipped:
            out.append(f"{len(self.skipped)} skipped: " + "; ".join(f"{i}: {w}" for i, w in self.skipped[:5]))
        return out + list(self.notes)


def scanned(project, kind=None) -> list:
    """Every element brought in from a scan (kind: "tree", "building")."""
    out = []
    for cls in ("IfcGeographicElement", "IfcBuilding"):
        for el in project.model.by_type(cls):
            p = cached_pset(el, PSET)
            if p and (kind is None or p.get("Kind") == kind):
                out.append(el)
    return out


def to_check(project) -> list:
    """[(element, why)] brought in from a scan and less sure than CHECK_BELOW."""
    out = []
    for el in scanned(project):
        p = cached_pset(el, PSET) or {}
        c = _num(p.get("Confidence"))
        if c is not None and c < CHECK_BELOW:
            out.append((el, f"confidence {c:.2f}"))
        if p.get("CheckParts"):
            out.append((el, str(p["CheckParts"])))
    return out


# ---------------------------------------------------------------------- a scanned tree's own crown (0.105.27)

CROWN_MIN_POINTS = 12  # fewer points of a tree in the cloud: no crown kept (its plant's rounded crown stands in)
CROWN_BUDGET = 3_000_000  # points read from a cloud for the crowns


def _crown_directions() -> np.ndarray:
    """The directions a crown is measured in: straight up and down, and twelve round at each of five tilts."""
    out = [(0.0, 0.0, 1.0), (0.0, 0.0, -1.0)]
    for tilt in (-60.0, -30.0, 0.0, 30.0, 60.0):
        c, s = np.cos(np.radians(tilt)), np.sin(np.radians(tilt))
        for a in np.arange(12) * (2 * np.pi / 12):
            out.append((c * np.cos(a), c * np.sin(a), s))
    return np.array(out, float)


def crown_points(pts) -> np.ndarray:
    """A tree's points ((n, 3)) as the few that span them: the furthest one in each of 62 directions. Their convex
    hull lies inside the tree's own and reaches as far as it in every one of those directions."""
    p = np.asarray(pts, float)
    idx = np.unique(np.argmax(p @ _crown_directions().T, axis=0))
    return p[idx]


def crown_of(el):
    """A scanned tree's own crown: points ((n, 3)) relative to where it stands (x, y) and the ground there (z), in
    project units; None when none was kept."""
    text = (cached_pset(el, PSET) or {}).get("Crown")
    if not text:
        return None
    try:
        got = np.asarray(json.loads(text), float)
    except ValueError:
        return None
    return got if got.ndim == 2 and got.shape[1] == 3 and len(got) >= 4 else None


def keep_crowns(project, again: bool = False, mark: bool = False) -> tuple:
    """Each scanned tree's own crown, from its points in the project's point clouds (0.105.27, Fen 261222, of the
    plants' rounded crowns in a solar clearing: "convex hull might be better to get a good wrap of the canopy"):
    the points of each tree (the cloud's TreeID, the plant's id in Ridge Points) that span it, kept on the plant,
    relative to where it stands and the ground there. A solar clearing shades by it when the cloud is off; with
    the cloud on its points do. Reads every cloud of the project, switched off or not. again: those that have one
    too. Returns (how many were kept, notes)."""
    from . import pointclouds, states
    from .sampling import GradeSampler

    want = {}
    for el in scanned(project, "tree"):
        p = cached_pset(el, PSET) or {}
        if p.get("SourceId") in (None, "") or (p.get("Crown") and not again):  # ("[]": looked for, none found)
            continue
        try:
            want[int(p["SourceId"])] = el
        except ValueError:
            continue
    notes, kept = [], 0
    if not want:
        return 0, notes
    grade = None
    for cloud in pointclouds.point_clouds(project):
        if not want:
            break
        path = pointclouds.locate(project, cloud)
        if path is None:
            notes.append(f"{cloud.Name}: its file was not found; its trees' crowns were not read")
            continue
        try:
            xyz, _rgb, _cls, tid = pointclouds.read_for_display(path, project.origin, CROWN_BUDGET,
                                                                scale=project.map_scale, tree_ids=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001 (said: that cloud's crowns left out)
            notes.append(f"{cloud.Name}: its points could not be read ({e}); its trees' crowns were not read")
            continue
        keep = np.isin(tid, list(want))
        if not keep.any():
            continue
        xyz, tid = xyz[keep], tid[keep]
        order = np.argsort(tid, kind="stable")
        xyz, tid = xyz[order], tid[order]
        ids, starts = np.unique(tid, return_index=True)
        ends = list(starts[1:]) + [len(tid)]
        grade = grade or GradeSampler(project, states.BASE)
        for t, a, b in zip(ids, starts, ends):
            el = want.get(int(t))
            if el is None or b - a < CROWN_MIN_POINTS:
                continue
            x, y, _z = states.position(project, el, states.BASE)
            z = float(np.asarray(grade.sample(np.array([[x, y]])), float)[0])
            if not np.isfinite(z):
                continue
            pts = crown_points(xyz[a:b]) - (x, y, z)
            if len(pts) < 4 or float(np.ptp(pts, axis=0).min()) <= 0:
                continue
            project.set_pset(el, PSET, {"Crown": json.dumps(np.round(pts, 2).tolist())})
            want.pop(int(t))
            kept += 1
    if mark:  # (looked for and not found: not looked for at every Refresh; `again` looks once more)
        for el in want.values():
            project.set_pset(el, PSET, {"Crown": "[]"})
    return kept, notes


def _stamp(project, el, kind, run, sid, conf, fingerprint, extra=None) -> None:
    project.set_pset(
        el,
        PSET,
        {
            "Kind": kind,
            "Source": run.path.name,
            "Run": str(run.info.get("run_at") or ""),
            "SourceId": str(sid),
            "Confidence": conf,
            "Fingerprint": fingerprint,
            **(extra or {}),
        },
    )


def _hash(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------- trees


def _tree_now(project, el) -> str:
    """A tree's fingerprint as it is now: where it stands, its species, its own values."""
    from . import plantbrowser, states

    x, y, _z = states.position(project, el, states.BASE)
    t = ifcopenshell.util.element.get_type(el)
    return _hash(round(float(x), 2), round(float(y), 2), t.GlobalId if t else "", plantbrowser.own_values(el))


def _stacked(project, have: dict) -> set:
    """The scanned trees that stand on one spot with another (0.105.35, Fen 261223: "some kind of like weird
    layered plant ... all the plant sizes are overlaid"; 648 of 693 trees on the project's origin: Blender had read
    trees a section trimmed as moved). Two trees on one spot is never where a person put them: bringing in again
    puts each back where the scan has it, and says how many. {tree id}."""
    from . import states

    at = {}
    for tid, el in have.items():
        x, y, _z = states.position(project, el, states.BASE)
        at.setdefault((round(float(x), 2), round(float(y), 2)), []).append(tid)
    return {tid for group in at.values() if len(group) > 1 for tid in group}


class _At:
    """A ground reader that gives one height (where a tree stands)."""

    def __init__(self, z):
        self.z = z

    def sample(self, xy):
        return np.full(len(np.atleast_2d(xy)), self.z)


SHOW = ("plants", "points", "both")  # a scanned tree drawn as its plant, its points, or both (Fen 261206)
# 0.100.0 (Fen 261220: "the scan was much larger than the DEM that Ridge was using"; "limit it to just the main
# project DEM area as one of the options"): what is brought in, trees and buildings alike; else a layer's name
WITHIN_PROJECT, WITHIN_GROUND, WITHIN_ALL = "@project", "@ground", "@all"
BUILDINGS_AS = ("light", "ifc")  # 0.100.0: one light element of walls and one of roof each, or full IFC
SETTINGS = "Ridge_FromScanSettings"


def settings(project) -> dict:
    """What is brought in and how scanned trees are shown: {within, min_height, min_confidence, show, buildings_as}.
    within: WITHIN_PROJECT (the default, 0.100.0), WITHIN_GROUND, WITHIN_ALL or a context layer's name."""
    v = cached_pset(project.model.by_type("IfcProject")[0], SETTINGS) or {}
    show = str(v.get("TreesShow") or "both")
    as_ = str(v.get("BuildingsAs") or "light")
    return {
        "within": str(v.get("TreesWithin") or "") or WITHIN_GROUND,  # (0.102.0: all the ground, by default)
        "buildings_as": as_ if as_ in BUILDINGS_AS else "light",
        "min_height": _num(v.get("TreesMinHeight"), 0.0),
        "min_confidence": _num(v.get("TreesMinConfidence"), 0.0),
        "show": show if show in SHOW else "both",
        "trees_as": str(v.get("TreesAs") or ""),  # (0.105.23: the species' id; "": the scan's own Forest)
        # 0.105.39 (Fen 261223: "There appears to be trunk data importing with the Ridge Points import ... I cant
        # seem to turn them off. We dont need this trunk data, so it shouldnt come in"): Ridge Points' traced
        # trunks are not brought in, and those a tree has from before are not drawn, unless this is set (in the
        # IFC alone: no panel has it)
        "trunks": str(v.get("TreesTrunks") or "").lower() in ("1", "true", "yes"),
    }


def tree_species(project, make=True):
    """The species scanned trees come in as (0.105.23, Fen 261222: "rather than having ridge points come in as a
    special unknown species, there should just be a default that can be changed"): the one chosen (Trees come in as),
    found by its id, so it is renamed, given a type and a model like any other; by default a Forest made for them
    the first time (0.102.0), remembered by its id from then on. None when there is none yet and `make` is False."""
    from . import plants

    st = settings(project)
    if st["trees_as"]:
        try:
            t = project.model.by_guid(st["trees_as"])
            if t.is_a("IfcTypeObject"):
                return t
        except RuntimeError:
            pass  # (deleted since: the default again)
    t = next((x for x in plants.species_types(project).values() if x.Name == FOREST_SPECIES), None)
    if t is None and not make:
        return None
    if t is None:
        t = plants.add_species(project, FOREST_SPECIES, FOREST_SPECIES)
        plants.set_plant_type(project, t, plants.FOREST)
    set_settings(project, trees_as=t.GlobalId)
    return t


def set_settings(project, within=None, min_height=None, min_confidence=None, show=None, buildings_as=None,
                 trees_as=None, trunks=None) -> None:  # fmt: skip
    """Change any of them (None: as it is)."""
    if trees_as:
        try:
            ok = project.model.by_guid(str(trees_as)).is_a("IfcTypeObject")
        except RuntimeError:
            ok = False
        if not ok:
            raise ValueError("Trees come in as a species of the project")
    if show is not None and show not in SHOW:
        raise ValueError(f"show is one of {', '.join(SHOW)}, not {show!r}")
    if buildings_as is not None and buildings_as not in BUILDINGS_AS:
        raise ValueError(f"buildings come in as one of {', '.join(BUILDINGS_AS)}, not {buildings_as!r}")
    now = settings(project)
    want = {
        "TreesWithin": now["within"] if within is None else str(within),
        "TreesMinHeight": now["min_height"] if min_height is None else max(0.0, float(min_height)),
        "TreesMinConfidence": now["min_confidence"]
        if min_confidence is None
        else min(1.0, max(0.0, float(min_confidence))),
        "TreesShow": now["show"] if show is None else show,
        "BuildingsAs": now["buildings_as"] if buildings_as is None else buildings_as,
        "TreesAs": now["trees_as"] if trees_as is None else str(trees_as),
        "TreesTrunks": "true" if (now["trunks"] if trunks is None else bool(trunks)) else None,
    }
    project.set_pset(project.model.by_type("IfcProject")[0], SETTINGS, want)


def area(project, within):
    """What is brought in, as an outline (local), or None for everything (0.100.0): the project area (the main DEM's
    tiles), all the ground Ridge uses (the surroundings' too), or a context layer's outline."""
    within = within or WITHIN_PROJECT
    if within == WITHIN_ALL:
        return None
    if within in (WITHIN_PROJECT, WITHIN_GROUND):
        from . import zones
        from .terrain import read_surface

        fine = zones.fine_region(project)
        parts = [fine] if fine is not None and not fine.is_empty else []
        if within == WITHIN_GROUND:
            for el in zones.zone_surfaces(project).values():
                pts = read_surface(el).points
                if len(pts) >= 3:
                    parts.append(shapely.MultiPoint(pts[:, :2]).convex_hull)
        return shapely.union_all(parts) if parts else None  # (no ground yet: all of it, said by the caller)
    return _outline(project, within)


def _within_words(within) -> str:
    return {WITHIN_PROJECT: "the project area", WITHIN_GROUND: "the ground Ridge uses"}.get(
        within or WITHIN_PROJECT, f"“{within}”"
    )


def _outline(project, layer):
    """The context layer's outline (local), or None for all; said plainly when it has none."""
    if not layer:
        return None
    from . import zones

    got = zones.outline_from_layer(project, layer)
    if got is None or got.is_empty:
        raise ScanFileError(f"“{layer}” has no outline to bring the trees in within: choose another, or All")
    return got


# 0.100.0 (Ridge Points' reply of 261220, its docs/briefs/2026-12-20-fenjoh-categories-file-for-ridge.md): where its
# file is, newest naming first: the project folder's "Ridge Points Categories_<code>_<YYMMDD>.gpkg" (one a day: the
# latest date), then Lidar_<code>/<code>_<from>_trees_and_buildings.gpkg (0.8.7.5 to 0.8.7.7), then <code>_points.gpkg
CATEGORIES = "Ridge Points Categories_*.gpkg"
TO_RIDGE = "Ridge Points to Ridge_*.gpkg"  # (contract 6.0, Ridge Points 0.8.8: the file's name now)
WHERE = (
    (".", TO_RIDGE),
    (".", CATEGORIES),
    ("Lidar_*", "*_trees_and_buildings.gpkg"),
    (".", "*_trees_and_buildings.gpkg"),
    (".", "*_points.gpkg"),
    ("Lidar_*", "*_points.gpkg"),
    (".", "*_pcc.gpkg"),
    ("Lidar_*", "*_pcc.gpkg"),
)


def _dated(path) -> tuple:
    """A file's date for choosing the latest: the YYMMDD at the end of its name, else when it was written."""
    import re

    m = re.search(r"_(\d{6})$", Path(path).stem)
    return (m.group(1) if m else "", Path(path).stat().st_mtime)


def find_file(folder):
    """Ridge Points' GeoPackage for a project folder (or the folder it is in), or None: its newest naming first
    (WHERE), the latest of each."""
    folder = Path(folder)
    for sub, pattern in WHERE:
        here = [folder] if sub == "." else sorted(q for q in folder.glob(sub) if q.is_dir())
        got = [f for d in here for f in d.glob(pattern) if f.is_file()]
        if got:
            return max(got, key=_dated)
    return None


def find_run_beside(path):
    """Ridge Points' file for a GeoPackage chosen that isn't one (0.100.0, Site D: its scan paths,
    `<code>_scan_paths.gpkg`, picked by hand): found from its folder, else from the project folder above it
    (`find_file`: the Categories file there, or one in `Lidar_<code>/`). None when there is none."""
    path = Path(path)
    for folder in (path.parent, path.parent.parent):  # (its own folder, then the project's)
        got = find_file(folder)
        if got is not None and got != path:
            return got
    return None


def labelled_clouds(run) -> list[Path]:
    """The labeled clouds of the run, those that are there: each point's TreeID says the tree it belongs to. The run's
    own list of outputs when it has one (contract 6: the roles cloud_air and cloud_ground); else beside each scan
    (`<source>_classified.copc.laz` from Ridge Points 0.8.7.5; the older `_points`, `_pcc`), and the airborne and
    final clouds named by the site or the run."""
    if run.outputs():  # (contract 6: the run says what it made; nothing is looked for by name)
        return [f for f in (run.output(role) for role in CLOUD_ROLES) if f is not None]
    out = []
    try:
        sources = json.loads(run.info.get("sources") or "[]")
    except (TypeError, ValueError):
        sources = []
    for src in sources:
        f = Path(str((src or {}).get("file") or ""))
        stem = f.name
        for ext in (".copc.laz", ".laz", ".las"):
            if stem.lower().endswith(ext):
                stem = stem[: -len(ext)]
                break
        for folder in (f.parent, run.path.parent):
            got = next((folder / (stem + sfx) for sfx in CLOUD_SUFFIXES if (folder / (stem + sfx)).exists()), None)
            if got is not None and got not in out:
                out.append(got)
                break
    for pattern in CLOUD_GLOBS:  # (the airborne cloud, named by the site; the run's final scan)
        for got in sorted(run.path.parent.glob(pattern)):
            if got not in out:
                out.append(got)
    return out


def trunks_shown(project) -> bool:
    """Whether the traced trunks are brought in and drawn (0.105.39: not unless the project says so)."""
    return bool(settings(project)["trunks"])


def trunks(el) -> list:
    """A scanned tree's traced stems: [[[x, y, z], ...], ...] (local), [] when it has none."""
    try:
        return json.loads((cached_pset(el, PSET) or {}).get("Trunks") or "[]")
    except (TypeError, ValueError):
        return []


def tree_ids(project, source: str) -> set:
    """The TreeIDs of the trees brought in from this GeoPackage (its file name): the points a plant stands for."""
    out = set()
    for el in scanned(project, "tree"):
        p = cached_pset(el, PSET) or {}
        if p.get("Source") == source:
            try:
                out.add(int(p.get("SourceId")))
            except (TypeError, ValueError):
                pass
    return out


LISTED_MOST = 50  # trees named one by one in a filter; more as ranges


def tree_filter(ids) -> str:
    """A point cloud filter leaving out these trees' points (QGIS's point cloud expressions; "" for none)."""
    ids = sorted({int(i) for i in ids or () if int(i) > 0})
    if len(ids) <= LISTED_MOST:
        return f"TreeID NOT IN ({','.join(map(str, ids))})" if ids else ""
    # 0.99.0 (Fen 261220: 6,521 trees; "QGIS refused the filter"): a long list as the ranges between the trees
    # (Ridge Points numbers its trees in a row, so a few terms)
    runs, a = [], ids[0]
    for prev, i in zip(ids, ids[1:] + [None]):
        if i != prev + 1:
            runs.append((a, prev))
            a = i
    keep = [f"TreeID < {runs[0][0]}"]
    keep += [f"(TreeID > {b} AND TreeID < {c})" for (_, b), (c, _) in zip(runs, runs[1:]) if c > b + 1]
    keep.append(f"TreeID > {runs[-1][1]}")
    return " OR ".join(keep)


def _sized(project, el, vals, kept=None) -> None:
    """A scanned tree given the scan's height and width, as its size at the first phase (0.105.53). The Mature
    height and spread an older Ridge gave it as its own go: its species' are what it grows to. kept: the phases'
    dates and the species' values, read once for all the trees of a bringing-in (0.105.54: each tree read them
    again, and wrote itself four times: 1,500 trees took two thirds longer)."""
    from . import plantbrowser

    plantbrowser.set_sizes_now(project, el, vals.get("HeightNow"), vals.get("WidthNow"), kept)


def bring_in_trees(project, run, grade=None, within=None, min_height=None, min_confidence=None,
                   progress=None) -> Brought:  # fmt: skip
    """The scan's trees as Existing plants in the starting state (see the module's notes). within (a local
    outline), min_height (project units) and min_confidence: those asked for, else the project's settings.
    progress: fn(fraction 0..1) (0.99.0: 6,500 trees take a minute or two)."""
    from . import phases, plants, states
    from .sampling import GradeSampler

    _check_crs(project, run)
    kept = {}  # (what sizing each tree needs of the project, read once: `_sized`)
    k = run.unit_m / project.length_unit.metres  # the file's lengths in project units
    st = settings(project)
    words = "the outline"  # (one given)
    if within is None:
        within, words = area(project, st["within"]), _within_words(st["within"])
    if within is not None:
        shapely.prepare(within)
    min_height = st["min_height"] if min_height is None else float(min_height)
    min_confidence = st["min_confidence"] if min_confidence is None else float(min_confidence)
    u = "m" if project.length_unit.is_metric else "ft"
    out = Brought("Trees")
    if within is None and st["within"] != WITHIN_ALL:
        out.notes.append("The project has no ground yet: all of the scan brought in")
    species = tree_species(project)  # (0.105.23: the one chosen; by default a Forest, its mix in Lib › Plants)
    have = {
        (cached_pset(el, PSET) or {}).get("SourceId"): el
        for el in scanned(project, "tree")
        if (cached_pset(el, PSET) or {}).get("Source") == run.path.name
    }
    stems = {}
    oz = project.origin[2]
    for r in run.rows("trunks") if settings(project)["trunks"] else ():  # (0.105.39: not unless asked for)
        g = r.get("geom")
        if g is None or g.is_empty or not g.has_z:
            continue
        co = np.asarray(g.coords, float)
        x, y = project.to_local_xy(co[:, 0], co[:, 1])
        line = np.column_stack([x, y, co[:, 2] * k - oz]).round(3).tolist()  # (0.105.15: the file's unit, then local)
        stems.setdefault(str(r.get("tree_id")), []).append(line)
    grade = grade or GradeSampler(project, states.BASE)
    first = phases.phases(project)[0]["id"]
    # 0.105.52 (Fen 261224: "whenever buildings and trees are brought in from Ridge Points, they should be placed in
    # the Existing phase, unless otherwise noted"): they were given the status Existing but put in the phase of the
    # state "base" (Proposed, in a project of two phases), and were not there when the Existing phase was shown.
    # They are the first phase's, and carry into the later ones as everything built does
    first_base = phases.base_of(project, first)
    to_first = 0
    seen, excluded = set(), set()
    rows = list(run.rows("trees"))
    # 0.99.0: the new trees placed all at once (plants.place_plants), the ground under them all read in one go
    new_at = []
    ok_rows = []
    for r in rows:
        g = r.get("geom")
        tid = str(r.get("tree_id"))
        if g is None or g.is_empty or tid in have:
            continue
        if within is not None and not within.covers(shapely.Point(project.to_local_xy(float(g.x), float(g.y)))):
            continue  # (left out below: no ground read for it)
        ok_rows.append(r)
    if ok_rows:
        xy = np.array([project.to_local_xy(float(r["geom"].x), float(r["geom"].y)) for r in ok_rows], float)
        zs = np.asarray(grade.sample(xy), float)
        for r, (x, y), z in zip(ok_rows, xy, zs, strict=True):
            new_at.append((r, float(x), float(y), float(z)))
    ground = {str(r.get("tree_id")): z for r, _x, _y, z in new_at}
    stacked = _stacked(project, have)
    pending = []
    total = max(len(rows), 1)
    for n, r in enumerate(rows):
        if progress and n % 200 == 0:
            progress(0.8 * n / total)
        tid = str(r.get("tree_id"))
        g = r.get("geom")
        if g is None or g.is_empty:
            out.skipped.append((tid, "no trunk point"))
            continue
        x, y = project.to_local_xy(float(g.x), float(g.y))
        h, conf = (_num(r.get("height")) or 0.0) * k, _num(r.get("confidence"))
        why = None
        if within is not None and not within.covers(shapely.Point(x, y)):
            why = "outside " + words
        elif min_height and h < min_height:
            why = f"shorter than {min_height:g} {u}"
        elif min_confidence and (conf if conf is not None else 1.0) < min_confidence:
            why = f"less sure than {min_confidence:g}"
        if why:
            out.left[why] = out.left.get(why, 0) + 1
            excluded.add(tid)
            continue
        seen.add(tid)
        z = ground.get(tid)
        if z is None:
            z = float(np.asarray(grade.sample(np.array([[x, y]])), float)[0])
        if not np.isfinite(z):  # (no terrain there: the ground the scan measured at the trunk)
            z = _num(r.get("ground_z"), oz / k) * k - oz
        # (0.105.53, Fen 261224: "they can grow relative to the mature height and width of the species assigned to
        # them": the scan's height and width are the tree's at the first phase, `plantbrowser.set_size_now`. Until
        # then they were its own Mature height and spread: full grown, whatever its species)
        vals = {"HeightNow": _num(r.get("height")), "WidthNow": _num(r.get("canopy_width"))}
        vals = {key: v * k for key, v in vals.items() if v is not None and v > 0}
        extra = {
            "Dbh": (_num(r.get("dbh")) or 0.0) * k or None,
            "CrownBase": (_num(r.get("crown_base")) or 0) * k or None,
            "TrunkFound": r.get("trunk_found"),
            "Method": r.get("method") or None,
            "Trunks": json.dumps(stems[tid]) if tid in stems else None,
        }
        el = have.get(tid)
        if el is not None:
            p = cached_pset(el, PSET) or {}
            if tid in stacked:  # (0.105.35: never a person's move; back where the scan has it, the rest as it is)
                states.move(project, el, states.BASE, (x, y, z))
                project.set_pset(el, PSET, {"Fingerprint": _tree_now(project, el)})
                out.unstacked += 1
                continue
            if p.get("Fingerprint") != _tree_now(project, el):
                out.kept.append((el.Name or f"Tree {tid}", CHANGED_KEPT))
                continue
            states.move(project, el, states.BASE, (x, y, z))
            out.updated += 1
            # (one brought in before 0.105.52, as the scan has it: put in the first phase with the new ones)
            if phases.phase_of(project, el) not in (None, first) and states.is_standard(project, el):
                phases.assign(project, el, first)
                to_first += 1
        else:
            pending.append((tid, x, y, z, vals, extra, conf))  # (placed together below)
            continue
        _sized(project, el, vals, kept)
        _stamp(project, el, "tree", run, tid, conf, _tree_now(project, el), extra)
        if conf is not None and conf < CHECK_BELOW:
            out.to_check += 1
    if pending:
        made = plants.place_plants(project, species, [(x, y, z) for _t, x, y, z, *_r in pending],
                                   names=[f"Tree {t} (scan)" for t, *_r in pending], sid=first_base)  # fmt: skip
        plants.set_status(project, made, first, "Existing")
        for n, (el, (tid, _x, _y, _z, vals, extra, conf)) in enumerate(zip(made, pending, strict=True)):
            if progress and n % 200 == 0:
                progress(0.8 + 0.2 * n / len(pending))
            _sized(project, el, vals, kept)
            _stamp(project, el, "tree", run, tid, conf, _tree_now(project, el), extra)
            if conf is not None and conf < CHECK_BELOW:
                out.to_check += 1
        out.added += len(made)
    if to_first:
        name = phases.phases(project)[0]["name"]
        out.notes.append(f"{to_first} tree{'s' if to_first != 1 else ''} brought in before put in the {name} phase "
                         "(the first phase: they were in a later one)")  # fmt: skip
    out.missing = [el.Name or "?" for t, el in have.items() if t not in seen and t not in excluded]
    # 0.102.0 (Fen 261220, Site D: brought in again within the ground, the ones outside stayed): what came from this
    # file before and is left out now is taken out, unless it was changed here (then kept, and said)
    gone = []
    for t, el in have.items():
        if t not in excluded:
            continue
        if (cached_pset(el, PSET) or {}).get("Fingerprint") != _tree_now(project, el):
            out.kept.append((el.Name or "?", "changed here, so kept though left out now"))
        else:
            gone.append(el)
    if gone:
        _remove_plants(project, gone)
        out.removed += len(gone)
    return out


# ---------------------------------------------------------------------------- buildings


def _assembly(project, name, use, inches):
    from . import assemblies

    t = assemblies.find(project, name)
    if t is None:
        t = assemblies.create(project, use, name, [("Wood frame" if use == assemblies.WALL else "Roofing", inches)])
        if use == assemblies.ROOF:
            t.PredefinedType = "ROOF"
        else:
            t.PredefinedType = "STANDARD"
    return t


def _status(project, el, cls) -> None:
    common = {
        "IfcWall": "Pset_WallCommon",
        "IfcSlab": "Pset_SlabCommon",
        "IfcRoof": "Pset_RoofCommon",
        "IfcWindow": "Pset_WindowCommon",
        "IfcDoor": "Pset_DoorCommon",
    }.get(cls)
    if common:
        project.set_pset(el, common, {"Status": "EXISTING"})


def _contain(project, el, storey) -> None:
    ifcopenshell.api.run("spatial.assign_container", project.model, products=[el], relating_structure=storey)


ROOF_STEP = "Roof step"  # a wall's ObjectType: a step between roof levels (contract 5)


def is_roof_step(el) -> bool:
    return el.is_a("IfcWall") and getattr(el, "ObjectType", None) == ROOF_STEP


def _face_rep(m, body, face, thick):
    """A wall's body from its outline in elevation (along, up from its base), pushed inward (+Y) by thick: the
    profile in the wall's XZ plane (its Y up the wall, so the extrusion's +Z is the wall's +Y)."""
    pts = [(float(s_), -float(h)) for s_, h in face]
    pts.append(pts[0])
    curve = m.createIfcIndexedPolyCurve(m.createIfcCartesianPointList2D(pts), None, False)
    prof = m.createIfcArbitraryClosedProfileDef("AREA", None, curve)
    pos = m.createIfcAxis2Placement3D(
        m.createIfcCartesianPoint((0.0, 0.0, 0.0)),
        m.createIfcDirection((0.0, 1.0, 0.0)),
        m.createIfcDirection((1.0, 0.0, 0.0)),
    )
    solid = m.createIfcExtrudedAreaSolid(prof, pos, m.createIfcDirection((0.0, 0.0, 1.0)), float(thick))
    return m.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])


def _profile(project, poly, a, u, base, oz, k=1.0):
    """A wall face (a 3D polygon in map coordinates) as [(along, up)] from a and the wall's base, or None."""
    co = np.asarray(poly.exterior.coords, float)
    if co.shape[1] < 3:
        return None
    co = co[:-1]
    x, y = project.to_local_xy(co[:, 0], co[:, 1])
    along = (np.column_stack([x, y]) - np.asarray(a, float)) @ np.asarray(u, float)
    up = co[:, 2] * k - oz - base  # (k: the file's unit in the project's)
    out = []
    for q in zip(np.round(along, 4), np.round(up, 4)):
        if not out or q != out[-1]:
            out.append(q)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    if len(out) < 3 or shapely.Polygon(out).area < 1e-4:
        return None
    return [(float(p), float(q)) for p, q in out]


def build_building(project, name, walls, roofs=(), openings=(), ground_z=0.0, wall_type=None, roof_type=None):
    """An IfcBuilding from shapes in local project units (the IFC side, from any input):
    walls: [{"a": (x, y), "b": (x, y), "base": z, "top": z, "thickness": t, "id": n}], each along its outside
    face with the building on its left; a wall may carry "face": [(along, up), ...], its outline in elevation
    from a (up from its base: a gable end to its peak), and "step": True for a step between roof levels (a
    short wall of its own, not part of the outline and not joined at corners);
    roofs: [{"points": [(x, y, z), ...], "thickness": t, "id": n}];
    openings: [{"wall": id, "a": (x, y), "b": (x, y), "sill": z, "head": z, "kind": "window"|"door"|"opening"}].
    Returns the IfcBuilding."""
    from . import assemblies

    m = project.model
    body = project.context("Body")
    ft_in = project.length_unit.metres / 0.0254  # inches in one project unit
    b = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuilding", name=name)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[b], relating_object=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=b)
    storey = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuildingStorey", name="Ground")
    storey.Elevation = float(ground_z)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[storey], relating_object=b)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=storey)
    si = project.length_unit.metres  # (IfcOpenShell's wall shapes take metres)
    made = {}
    prev = None
    for w in walls:
        thick = float(w["thickness"])
        wt = wall_type or _assembly(project, WALL, assemblies.WALL, DEFAULT_WALL_IN)
        if wall_type is None and abs(thick * ft_in - DEFAULT_WALL_IN) > 0.75:  # (a measured thickness: its own type)
            wt = _assembly(project, f"{WALL} {thick * ft_in:.0f} in", assemblies.WALL, round(thick * ft_in))
        step = bool(w.get("step"))
        el = ifcopenshell.api.run(
            "root.create_entity",
            m,
            ifc_class="IfcWall",
            name=f"{'Roof step' if step else 'Wall'} {w.get('id', len(made) + 1)}",
            predefined_type="USERDEFINED" if step else "NOTDEFINED",
        )
        ifcopenshell.api.run("type.assign_type", m, related_objects=[el], relating_type=wt)
        if step:  # (after its type: assigning one sets the wall's own type back)
            el.PredefinedType, el.ObjectType = "USERDEFINED", ROOF_STEP
        a, bb = np.asarray(w["a"], float), np.asarray(w["b"], float)
        length = float(np.hypot(*(bb - a)))
        u = (bb - a) / length
        mat = np.eye(4)
        mat[:3, 0] = (u[0], u[1], 0.0)
        mat[:3, 1] = (-u[1], u[0], 0.0)
        mat[:3, 3] = (a[0], a[1], float(w["base"]))
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=el, matrix=mat, is_si=False)
        usage = ifcopenshell.util.element.get_material(el, should_skip_usage=False)
        if usage is not None and usage.is_a("IfcMaterialLayerSetUsage"):
            usage.DirectionSense, usage.OffsetFromReferenceLine = "POSITIVE", 0.0  # outside face, inward to +Y
        if w.get("face"):  # (contract 5: its outline in elevation, pushed inward by its thickness)
            rep = _face_rep(m, body, w["face"], thick)
        else:
            rep = ifcopenshell.api.run(
                "geometry.add_wall_representation",
                m,
                context=body,
                length=length * si,
                height=(float(w["top"]) - float(w["base"])) * si,
                thickness=thick * si,
                direction_sense="POSITIVE",
                offset=0.0,
            )
        ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=rep)
        axis = project.context("Axis")
        if axis is not None:
            arep = m.createIfcShapeRepresentation(
                axis,
                "Axis",
                "Curve2D",
                [
                    m.createIfcPolyline(
                        [m.createIfcCartesianPoint((0.0, 0.0)), m.createIfcCartesianPoint((length, 0.0))]
                    )
                ],
            )
            ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=arep)
        _contain(project, el, storey)
        _status(project, el, "IfcWall")
        if step:
            made[f"step {w.get('id')}"] = (el, a, u, thick, float(w["base"]))
            continue
        if prev is not None and np.allclose(prev[1], a, atol=0.05):  # (end meets start: a corner joined)
            ifcopenshell.api.run(
                "geometry.connect_path",
                m,
                relating_element=prev[0],
                related_element=el,
                relating_connection="ATEND",
                related_connection="ATSTART",
            )
        prev = (el, bb)
        made[w.get("id", len(made) + 1)] = (el, a, u, thick, float(w["base"]))
    first = next((v for key, v in made.items() if not str(key).startswith("step ")), None)
    if (
        prev is not None
        and first is not None
        and first[0] is not prev[0]
        and np.allclose(prev[1], first[1], atol=0.05)
    ):
        ifcopenshell.api.run(
            "geometry.connect_path",
            m,
            relating_element=prev[0],
            related_element=first[0],
            relating_connection="ATEND",
            related_connection="ATSTART",
        )
    if roofs:
        roof = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcRoof", name="Roof")
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=roof)
        _contain(project, roof, storey)
        _status(project, roof, "IfcRoof")
        rt = roof_type or _assembly(project, ROOF, assemblies.ROOF, DEFAULT_ROOF_IN)
        thick = DEFAULT_ROOF_IN / ft_in
        faces = []
        for f in roofs:
            pts = np.asarray(f["points"], float)
            if len(pts) < 3:
                continue
            if shapely.Polygon(pts[:, :2]).exterior.is_ccw is False:
                pts = pts[::-1]
            n = len(pts)
            low = pts - (0.0, 0.0, float(f.get("thickness") or thick))
            verts = [tuple(q) for q in pts] + [tuple(q) for q in low]
            fc = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
            fc += [[k, n + k, n + (k + 1) % n, (k + 1) % n] for k in range(n)]
            slab = ifcopenshell.api.run(
                "root.create_entity",
                m,
                ifc_class="IfcSlab",
                name=f"Roof face {f.get('id', len(faces) + 1)}",
                predefined_type="ROOF",
            )
            ifcopenshell.api.run("type.assign_type", m, related_objects=[slab], relating_type=rt)
            ifcopenshell.api.run("geometry.edit_object_placement", m, product=slab)
            rep = ifcopenshell.api.run(
                "geometry.add_mesh_representation", m, context=body, vertices=[verts], faces=[fc], unit_scale=1.0
            )  # (verts already in the project's units)
            ifcopenshell.api.run("geometry.assign_representation", m, product=slab, representation=rep)
            _status(project, slab, "IfcSlab")
            faces.append(slab)
        if faces:
            ifcopenshell.api.run("aggregate.assign_object", m, products=faces, relating_object=roof)
    for o in openings:
        host = made.get(o.get("wall"))
        if host is None:
            continue
        wall, a, u, thick, base = host
        c, d = np.asarray(o["a"], float), np.asarray(o["b"], float)
        s0, s1 = sorted(((c - a) @ u, (d - a) @ u))
        sill, head = float(o["sill"]) - base, float(o["head"]) - base
        width, height = s1 - s0, head - sill
        if width <= 0 or height <= 0:
            continue
        op = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcOpeningElement", name="Opening")
        # (the opening's own axes: along the wall, then across it from the outside face inward)
        mat = np.array(ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement), float)
        local = np.eye(4)
        local[:3, 3] = (s0, -thick * 0.25, sill)
        ifcopenshell.api.run("geometry.edit_object_placement", m, product=op, matrix=mat @ local, is_si=False)
        rep = ifcopenshell.api.run(
            "geometry.add_wall_representation",
            m,
            context=body,
            length=width * si,
            height=height * si,
            thickness=thick * 1.5 * si,
        )
        ifcopenshell.api.run("geometry.assign_representation", m, product=op, representation=rep)
        ifcopenshell.api.run("feature.add_feature", m, feature=op, element=wall)
        kind = str(o.get("kind") or "opening")
        if kind in ("window", "door"):
            cls = "IfcWindow" if kind == "window" else "IfcDoor"
            fill = ifcopenshell.api.run("root.create_entity", m, ifc_class=cls, name=kind.capitalize())
            fill.OverallWidth, fill.OverallHeight = float(width), float(height)
            local2 = np.eye(4)
            local2[:3, 3] = (s0, thick * 0.5, sill)
            ifcopenshell.api.run("geometry.edit_object_placement", m, product=fill, matrix=mat @ local2, is_si=False)
            rep = ifcopenshell.api.run(
                "geometry.add_wall_representation",
                m,
                context=body,
                length=width * si,
                height=height * si,
                thickness=min(thick * 0.2, 0.25) * si,
            )
            ifcopenshell.api.run("geometry.assign_representation", m, product=fill, representation=rep)
            ifcopenshell.api.run("feature.add_filling", m, opening=op, element=fill)
            _contain(project, fill, storey)
            _status(project, fill, cls)
    return b


def _building_now(project, b) -> str:
    """A building's fingerprint as it is now: each part's place, shape and type."""
    parts = []
    for el in sorted(ifcopenshell.util.element.get_decomposition(b), key=lambda e: e.GlobalId):
        if not el.is_a("IfcProduct") or el.is_a("IfcBuildingStorey"):
            continue
        pl = (
            np.round(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), 2).tolist()
            if el.ObjectPlacement
            else None
        )
        reps = []
        for r in el.Representation.Representations if el.Representation else []:
            reps.append([_shape(i) for i in r.Items])
        t = ifcopenshell.util.element.get_type(el)
        parts.append((el.is_a(), pl, reps, t.GlobalId if t else ""))
    return _hash(parts)


def _shape(item, depth=0):
    if depth > 6:
        return item.is_a()
    out = [item.is_a()]
    for v in item:
        if isinstance(v, ifcopenshell.entity_instance):
            out.append(_shape(v, depth + 1))
        elif isinstance(v, tuple):
            out.append(
                [
                    _shape(q, depth + 1)
                    if isinstance(q, ifcopenshell.entity_instance)
                    else (np.round(q, 2).tolist() if isinstance(q, (tuple, float)) else q)
                    for q in v
                ][:400]
            )
        elif isinstance(v, float):
            out.append(round(v, 3))
        else:
            out.append(v)
    return out


def _remove_plants(project, els) -> None:
    """Scanned trees taken out of the project altogether (never a state's hiding: Ridge Points' trees are context).
    0.102.0: all at once: IfcOpenShell's remove_product, one tree at a time, rewrote the species' and the planting
    group's lists of thousands each time (Site E: 6,521 trees, 100 s)."""
    remove_products(project, els)


def remove_products(project, els) -> None:
    """Products removed in one go: each relationship that names them rewritten once (and removed when it names no
    one else, with its property set), then each one, its placement and its shape."""
    import ifcopenshell.util.element as ue

    m = project.model
    els = list(els)
    if not els:
        return
    ids = {e.id() for e in els}
    rels = {}
    for e in els:
        for inv in m.get_inverse(e):
            if inv.is_a("IfcRelationship"):
                rels[inv.id()] = inv
    dead = []
    for rel in rels.values():
        empty = False
        for i in range(len(rel)):
            v = rel[i]
            if isinstance(v, tuple) and v and isinstance(v[0], ifcopenshell.entity_instance):
                keep = [x for x in v if x.id() not in ids]
                if len(keep) != len(v):
                    if keep:
                        rel[i] = keep
                    else:
                        empty = True
            elif isinstance(v, ifcopenshell.entity_instance) and v.id() in ids:
                empty = True
        if empty:
            dead.append(rel)
    # (what others share is never taken with them: a drawing context left with no shape, a style, a material, a type)
    shared = set()
    for cls in ("IfcRepresentationContext", "IfcPresentationStyle", "IfcMaterialDefinition", "IfcTypeObject",
                "IfcRepresentationMap", "IfcSurfaceStyle", "IfcProfileDef"):  # fmt: skip
        try:
            shared.update(m.by_type(cls))
        except RuntimeError:  # (a class this schema hasn't)
            pass
    for rel in dead:
        pdef = rel.RelatingPropertyDefinition if rel.is_a("IfcRelDefinesByProperties") else None
        m.remove(rel)
        if pdef is not None and pdef not in shared and not m.get_total_inverses(pdef):
            ue.remove_deep2(m, pdef, do_not_delete=shared)
    for e in els:
        pl, rep = e.ObjectPlacement, e.Representation
        m.remove(e)
        for x in (rep, pl):
            if x is not None and not m.get_total_inverses(x):
                ue.remove_deep2(m, x, do_not_delete=shared)
    from . import pset_cache

    pset_cache.forget(m)  # (what was read of them let go)


def what_came_in(project) -> dict:
    """What came from Ridge Points (0.102.0): {"trees": [...], "buildings": [...], "changed": [(element, kind)]}:
    the changed ones are those changed here since they were brought in."""
    out = {"trees": [], "buildings": [], "changed": []}
    for el in scanned(project, "tree"):
        out["trees"].append(el)
        if (cached_pset(el, PSET) or {}).get("Fingerprint") != _tree_now(project, el):
            out["changed"].append((el, "tree"))
    for b in scanned(project, "building"):
        out["buildings"].append(b)
        if (cached_pset(b, PSET) or {}).get("Fingerprint") != _building_now(project, b):
            out["changed"].append((b, "building"))
    return out


def remove_all(project, keep_changed: bool = True) -> dict:
    """Remove what was brought in (0.102.0, Fen 261220: "how do I remove that ridge points import?"): every tree and
    building from Ridge Points; those changed here kept when keep_changed. Returns {"trees", "buildings": how many
    taken out, "kept": [names]}."""
    got = what_came_in(project)
    changed = {el.GlobalId for el, _k in got["changed"]}
    keep = changed if keep_changed else set()
    trees = [el for el in got["trees"] if el.GlobalId not in keep]
    builds = [b for b in got["buildings"] if b.GlobalId not in keep]
    _remove_plants(project, trees)
    for b in builds:
        _remove_building(project, b)
    return {"trees": len(trees), "buildings": len(builds),
            "kept": [el.Name or "?" for el, _k in got["changed"] if el.GlobalId in keep]}  # fmt: skip


def _remove_building(project, b) -> None:
    """A building and all its parts removed in one go (0.102.0: remove_products; one part at a time was most of the
    100 s Site D took to bring 52 buildings in again)."""
    parts = ifcopenshell.util.element.get_decomposition(b)
    holes = [r.RelatedOpeningElement for w in parts for r in (getattr(w, "HasOpenings", None) or ())]
    fills = [r.RelatedBuildingElement for h in holes for r in (h.HasFillings or ())]
    every = {e.id(): e for e in (*parts, *holes, *fills, b)}
    remove_products(project, list(every.values()))


def _step(project, r, centre, oz, k=1.0):
    """A step between roof levels (a vertical 3D polygon) as a short wall, the building's middle on its left."""
    g = r.get("geom")
    if g is None or g.is_empty:
        return None
    poly = max(shapely.get_parts(g), key=lambda q: q.area)
    co = np.asarray(poly.exterior.coords, float)
    if co.shape[1] < 3:
        return None
    x, y = project.to_local_xy(co[:, 0], co[:, 1])
    xy = np.column_stack([x, y])
    d = xy - xy.mean(axis=0)
    u = np.linalg.svd(d, full_matrices=False)[2][0] if len(d) > 1 else np.array([1.0, 0.0])
    t = d @ u
    a, b = xy.mean(axis=0) + u * t.min(), xy.mean(axis=0) + u * t.max()
    if centre is not None:
        c = np.asarray(project.to_local_xy(centre.x, centre.y), float)
        if (b - a)[0] * (c - a)[1] - (b - a)[1] * (c - a)[
            0
        ] < 0:  # (the building's middle on its left: the thickness goes that way)
            a, b, u = b, a, -u
    if np.hypot(*(b - a)) < 1e-3:
        return None
    base = float(co[:, 2].min() * k - oz)
    prof = _profile(project, poly, a, u, base, oz, k)
    if prof is None:
        return None
    return {
        "a": tuple(a),
        "b": tuple(b),
        "base": base,
        "top": float(co[:, 2].max() * k - oz),
        "thickness": DEFAULT_WALL_IN * 0.0254 / project.length_unit.metres,
        "id": int(r.get("step_id") or 0),
        "face": prof,
        "step": True,
    }


def bring_in_buildings(project, run, within=None, as_=None, progress=None) -> Brought:
    """The scan's buildings (see the module's notes): light (one element of walls and one of roof each,
    `build_light`) or full IFC (`build_building`), as the settings say (as_: "light" or "ifc"); only those inside
    `area` (within: an outline, else the settings'). A building brought in before stays light or IFC as it is.
    progress: fn(fraction 0..1) (0.100.0)."""
    _check_crs(project, run)
    k = run.unit_m / project.length_unit.metres
    oz = project.origin[2]
    # 0.105.15 (Fen 261222, Site E: "the building came up far below the terrain"): a height in the file is in the
    # file's unit; it was taken as the project's (a file in metres, a project in feet: a house 400 m up stood at
    # 400 ft). `local`: a height of the file's as a local one of the project's; `ozf`: the origin in the file's unit.
    ozf = oz / k

    def local(z):
        return z * k - oz

    out = Brought("Buildings")
    st = settings(project)
    words = _within_words(st["within"]) if within is None else "the outline"
    within = area(project, st["within"]) if within is None else within
    if within is None and st["within"] != WITHIN_ALL:
        out.notes.append("The project has no ground yet: all of the scan brought in")
    if within is not None:
        shapely.prepare(within)
    as_ = as_ or st["buildings_as"]
    excluded = set()
    have = {
        (cached_pset(el, PSET) or {}).get("SourceId"): el
        for el in scanned(project, "building")
        if (cached_pset(el, PSET) or {}).get("Source") == run.path.name
    }
    walls, roofs, opens = {}, {}, {}
    for r in run.rows("building_walls"):
        walls.setdefault(str(r.get("building_id")), []).append(r)
    for r in run.rows("building_roofs"):
        roofs.setdefault(str(r.get("building_id")), []).append(r)
    for r in run.rows("building_openings"):
        opens.setdefault(str(r.get("building_id")), []).append(r)
    faces, steps = {}, {}  # (contract 5)
    for r in run.rows("building_wall_faces"):
        faces[(str(r.get("building_id")), str(r.get("wall_id")))] = r.get("geom")
    for r in run.rows("building_roof_steps"):
        steps.setdefault(str(r.get("building_id")), []).append(r)
    seen = set()
    rows = list(run.rows("buildings"))
    for n, r in enumerate(rows):
        if progress and n % 20 == 0:
            progress(n / max(len(rows), 1))
        bid = str(r.get("building_id"))
        g0 = r.get("geom")
        if within is not None and g0 is not None and not g0.is_empty:
            c0 = g0.representative_point()
            if not within.covers(shapely.Point(project.to_local_xy(float(c0.x), float(c0.y)))):
                why = "outside " + words
                out.left[why] = out.left.get(why, 0) + 1
                excluded.add(bid)
                continue
        seen.add(bid)
        ground = local(_num(r.get("ground_z"), ozf))
        ws, check = [], []
        for w in sorted(walls.get(bid, []), key=lambda q: int(q.get("wall_id") or 0)):
            g = w.get("geom")
            if g is None or g.is_empty:
                continue
            cs = np.asarray(g.coords)[:, :2]
            a = project.to_local_xy(*cs[0])
            b = project.to_local_xy(*cs[-1])
            thick = (_num(w.get("thickness")) or DEFAULT_WALL_IN * 0.0254 / run.unit_m) * k
            base = local(_num(w.get("base_z"), ozf))
            top = local(max(_num(w.get("top_z"), ozf), _num(w.get("peak_z"), ozf) or ozf))
            wall = {
                "a": a,
                "b": b,
                "base": base,
                "top": top,
                "thickness": thick,
                "id": int(w.get("wall_id") or len(ws) + 1),
            }
            fg = faces.get((bid, str(w.get("wall_id"))))
            if fg is not None and not fg.is_empty:
                ab = np.asarray(b, float) - np.asarray(a, float)
                prof = _profile(
                    project, max(shapely.get_parts(fg), key=lambda q: q.area), a, ab / np.hypot(*ab), base, oz, k
                )
                if prof is not None:
                    wall["face"] = prof
                else:
                    check.append(f"wall {w.get('wall_id')}'s face (drawn to its top instead)")
            ws.append(wall)
            c = _num(w.get("confidence"))
            if c is not None and c < CHECK_BELOW:
                check.append(f"wall {w.get('wall_id')}")
        if not ws:  # (no walls seen: the footprint, as walls of the default thickness to the eaves)
            g = r.get("geom")
            poly = max(shapely.get_parts(g), key=lambda q: q.area) if g is not None and not g.is_empty else None
            if poly is None:
                out.skipped.append((bid, "no footprint and no walls"))
                continue
            ring = shapely.Polygon(poly.exterior)
            if not ring.exterior.is_ccw:
                ring = ring.reverse()
            pts = np.asarray(ring.exterior.coords)[:-1, :2]
            ten_ft = 10.0 * 0.3048 / project.length_unit.metres  # (a wall's height when the file says none)
            top = local(_num(r.get("eave_z"), _num(r.get("roof_z"), (oz + ground + ten_ft) / k)))
            for i in range(len(pts)):
                a = project.to_local_xy(*pts[i])
                b = project.to_local_xy(*pts[(i + 1) % len(pts)])
                ws.append(
                    {
                        "a": a,
                        "b": b,
                        "base": ground,
                        "top": top,
                        "id": i + 1,
                        "thickness": DEFAULT_WALL_IN * 0.0254 / project.length_unit.metres,
                    }
                )
            check.append("walls drawn from the roof outline (no walls seen)")
        centre = r.get("geom").centroid if r.get("geom") is not None and not r.get("geom").is_empty else None
        for st in steps.get(bid, []):
            got = _step(project, st, centre, oz, k)
            if got is None:
                out.skipped.append((f"{bid}/step {st.get('step_id')}", "a roof step too small to draw"))
            else:
                ws.append(got)
        rs = []
        for f in roofs.get(bid, []):
            g = f.get("geom")
            if g is None or g.is_empty:
                continue
            poly = max(shapely.get_parts(g), key=lambda q: q.area)
            co = np.asarray(poly.exterior.coords)[:-1]
            if co.shape[1] < 3:
                out.skipped.append((f"{bid}/{f.get('face_id')}", "a roof face without elevations"))
                continue
            x, y = project.to_local_xy(co[:, 0], co[:, 1])
            rs.append({"points": np.column_stack([x, y, co[:, 2] * k - oz]).tolist(), "id": f.get("face_id")})
            c = _num(f.get("confidence"))
            if c is not None and c < CHECK_BELOW:
                check.append(f"roof face {f.get('face_id')}")
        os_ = []
        for o in opens.get(bid, []):
            g = o.get("geom")
            if g is None or g.is_empty:
                continue
            cs = np.asarray(g.coords)[:, :2]
            os_.append(
                {
                    "wall": int(o.get("wall_id") or 0),
                    "a": project.to_local_xy(*cs[0]),
                    "b": project.to_local_xy(*cs[-1]),
                    "sill": local(_num(o.get("sill_z"), ozf)),
                    "head": local(_num(o.get("head_z"), ozf)),
                    "kind": o.get("kind"),
                }
            )
            c = _num(o.get("confidence"))
            if o.get("kind") == "door" and (c is None or c < CHECK_BELOW):
                check.append(f"door {o.get('opening_id')}")
        old = have.get(bid)
        events, gone = None, ""
        light = as_ == "light"
        if old is not None:
            if (cached_pset(old, PSET) or {}).get("Fingerprint") != _building_now(project, old):
                out.kept.append((old.Name or f"Building {bid}", CHANGED_KEPT))
                continue
            events = (cached_pset(old, BUILDING_PSET) or {}).get("Events")
            gone = demolished_in(project, old)  # (0.105.55: kept across bringing it in again)
            name = old.Name
            # (0.102.0, Fen 261220: Site D's full IFC buildings of 0.99 stayed full: one made IFC with Make IFC stays
            # IFC; any other follows Buildings as)
            light = as_ == "light" and not (cached_pset(old, BUILDING_PSET) or {}).get("MadeIfc")
            _remove_building(project, old)
            out.updated += 1
        else:
            name = f"Building {bid} (scan)"
            out.added += 1
        if light:
            b = build_light(project, name, ws, rs, os_, ground)
        else:
            b = build_building(project, name, ws, rs, os_, ground)
        if gone:
            project.set_pset(b, BUILDING_PSET, {"GoneIn": gone, "Events": "{}"})
        elif events:
            project.set_pset(b, BUILDING_PSET, {"Events": events})
        conf = _num(r.get("confidence"))
        _stamp(
            project,
            b,
            "building",
            run,
            bid,
            conf,
            _building_now(project, b),
            {"CheckParts": ", ".join(check) or None, "FootprintFrom": r.get("footprint_from")},
        )
        if check or (conf is not None and conf < CHECK_BELOW):
            out.to_check += 1
    out.missing = [el.Name or "?" for t, el in have.items() if t not in seen and t not in excluded]
    for t, el in have.items():  # (0.102.0: as the trees: left out now, taken out unless changed here)
        if t not in excluded:
            continue
        if (cached_pset(el, PSET) or {}).get("Fingerprint") != _building_now(project, el):
            out.kept.append((el.Name or "?", "changed here, so kept though left out now"))
        else:
            _remove_building(project, el)
            out.removed += 1
    if progress:
        progress(1.0)
    return out


# ---------------------------------------------------------------------------- light buildings (0.100.0)

LIGHT_WALLS, LIGHT_ROOF = "Ridge light walls", "Ridge light roof"  # the two elements' ObjectType (until 0.105.42)
LIGHT_SHELL = "Ridge light shell"  # (0.105.42) the one element of a light building: its outside, no thickness


def is_light(b) -> bool:
    """A building brought in light: its walls and its roof each one element (Make IFC turns it into full IFC)."""
    return bool((cached_pset(b, BUILDING_PSET) or {}).get("Light"))


def _wall_prism(w):
    """A wall as a closed prism: its outline in elevation (its face, else base to top), pushed inward (left of a to
    b) by its thickness. (verts, faces) in local coordinates."""
    a, b = np.asarray(w["a"], float), np.asarray(w["b"], float)
    length = float(np.hypot(*(b - a)))
    if length < 1e-6:
        return None
    u = (b - a) / length
    inward = np.array([-u[1], u[0]])
    prof = w.get("face") or [(0.0, 0.0), (length, 0.0), (length, float(w["top"]) - float(w["base"])),
                             (0.0, float(w["top"]) - float(w["base"]))]  # fmt: skip
    prof = np.asarray(prof, float)
    sx, sy = prof[:, 0], prof[:, 1]
    if 0.5 * float(np.dot(sx, np.roll(sy, -1)) - np.dot(sy, np.roll(sx, -1))) < 0:
        prof = prof[::-1]
    n = len(prof)
    if n < 3:
        return None
    outer = np.column_stack([a[0] + u[0] * prof[:, 0], a[1] + u[1] * prof[:, 0], float(w["base"]) + prof[:, 1]])
    inner = outer + np.array([*(inward * float(w["thickness"])), 0.0])
    verts = np.vstack([outer, inner])
    faces = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
    faces += [[k, n + k, n + (k + 1) % n, (k + 1) % n][::-1] for k in range(n)]
    return verts, faces


def _roof_slab(f, thick):
    pts = np.asarray(f["points"], float)
    if len(pts) < 3:
        return None
    if shapely.Polygon(pts[:, :2]).exterior.is_ccw is False:
        pts = pts[::-1]
    n = len(pts)
    low = pts - (0.0, 0.0, float(f.get("thickness") or thick))
    faces = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
    faces += [[k, n + k, n + (k + 1) % n, (k + 1) % n] for k in range(n)]
    return np.vstack([pts, low]), faces


def _wall_face(w, lift: float = 0.0):
    """A wall's outside face alone (0.105.42): its outline in elevation (its face, else base to top) as one flat
    polygon along a to b, no thickness. lift: its top raised this much (a wall's outline stops at the roof's
    underside; the shell's roof is its top surface alone, so the two meet in one edge). (verts, faces), local."""
    a, b = np.asarray(w["a"], float), np.asarray(w["b"], float)
    length = float(np.hypot(*(b - a)))
    if length < 1e-6:
        return None
    u = (b - a) / length
    prof = w.get("face") or [(0.0, 0.0), (length, 0.0), (length, float(w["top"]) - float(w["base"])),
                             (0.0, float(w["top"]) - float(w["base"]))]  # fmt: skip
    prof = np.asarray(prof, float)
    if len(prof) < 3:
        return None
    up = prof[:, 1] + np.where(prof[:, 1] > prof[:, 1].min() + 1e-6, float(lift), 0.0)
    verts = np.column_stack([a[0] + u[0] * prof[:, 0], a[1] + u[1] * prof[:, 0], float(w["base"]) + up])
    return verts, [list(range(len(verts)))]


def _roof_face(f):
    """A roof face's top surface alone (0.105.42): one polygon, no thickness. (verts, faces), local."""
    pts = np.asarray(f["points"], float)
    if len(pts) < 3:
        return None
    if shapely.Polygon(pts[:, :2]).exterior.is_ccw is False:
        pts = pts[::-1]
    return pts, [list(range(len(pts)))]


def _face_set(m, parts, closed: bool = True):
    """Parts [(verts, faces)] as one IfcPolygonalFaceSet (written directly: thousands are made at once); closed:
    whether they are closed solids (a light building's shell is not: its outside alone)."""
    vs, fs, off = [], [], 0
    for v, f in parts:
        vs.append(np.asarray(v, float))
        fs.extend([[i + off + 1 for i in face] for face in f])
        off += len(v)
    co = np.round(np.vstack(vs), 4).tolist()
    return m.createIfcPolygonalFaceSet(
        m.createIfcCartesianPointList3D([tuple(p) for p in co]), bool(closed),
        [m.createIfcIndexedPolygonalFace(tuple(face)) for face in fs], None,
    )  # fmt: skip


def build_light(project, name, walls, roofs=(), openings=(), ground_z=0.0):
    """A building brought in light (0.100.0, Fen 261220: "they could just come in as a mesh"; "light elements"): an
    IfcBuilding holding one element, its shell: each wall's outside face and each roof face's top, no thickness, one
    IfcPolygonalFaceSet. 0.105.42 (Fen 261223: "when I imported I selected simple mesh, but ... it seems to be
    creating complex thick walls and roofs with different materials. In the 'simple' setting, it can just be one
    simple exterior mesh with no thickness, and the walls and roofs merged at a clean edge"): until then two
    elements, its walls as closed prisms and its roof as slabs, in two colors. A wall's outline stops at the roof's
    underside, so its top is raised by the roof's thickness: wall and roof meet in one edge. What it was made from
    is kept with it (Ridge_Building.Light), so Make IFC can build it whole later (`make_ifc`)."""
    m = project.model
    body = project.context("Body")
    b = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuilding", name=name)
    ifcopenshell.api.run("aggregate.assign_object", m, products=[b], relating_object=project.site)
    ifcopenshell.api.run("geometry.edit_object_placement", m, product=b)
    ft_in = project.length_unit.metres / 0.0254
    thick = [float(f.get("thickness") or DEFAULT_ROOF_IN / ft_in) for f in roofs]
    lift = float(np.mean(thick)) if thick else 0.0
    parts = [q for q in (_wall_face(w, lift) for w in walls) if q is not None]
    parts += [q for q in (_roof_face(f) for f in roofs) if q is not None]
    if parts:
        el = ifcopenshell.api.run("root.create_entity", m, ifc_class="IfcBuildingElementProxy", name="Shell")
        el.ObjectType = LIGHT_SHELL
        el.ObjectPlacement = m.createIfcLocalPlacement(
            b.ObjectPlacement, m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)
        )
        rep = m.createIfcShapeRepresentation(body, "Body", "Tessellation", [_face_set(m, parts, closed=False)])
        el.Representation = m.createIfcProductDefinitionShape(None, None, [rep])
        ifcopenshell.api.run("spatial.assign_container", m, products=[el], relating_structure=b)
        project.set_pset(el, "Pset_BuildingElementProxyCommon", {"Status": "EXISTING"})
    keep = {"walls": list(walls), "roofs": list(roofs), "openings": list(openings), "ground": float(ground_z)}
    project.set_pset(b, BUILDING_PSET, {"Light": json.dumps(keep, default=float)})
    return b


def make_ifc(project, b):
    """A light building made full IFC (0.100.0, Fen 261220: "a way to convert specific buildings to IFC after at my
    discretion"): built again whole from what it was made from (walls, roof faces, windows and doors), its name,
    where it came from and its demolition kept. Returns the new IfcBuilding (b itself when it isn't light)."""
    if not is_light(b):
        return b
    data = json.loads((cached_pset(b, BUILDING_PSET) or {})["Light"])
    nb = build_building(project, b.Name, data["walls"], data["roofs"], data["openings"], data.get("ground", 0.0))
    events = (cached_pset(b, BUILDING_PSET) or {}).get("Events")
    gone = demolished_in(project, b)
    project.set_pset(
        nb, BUILDING_PSET, {"Events": "{}" if gone else (events or "{}"), "GoneIn": gone or None, "MadeIfc": True}
    )  # fmt: skip (stays IFC)
    src = dict(cached_pset(b, PSET) or {})
    src.pop("id", None)
    _remove_building(project, b)
    if src:
        src["Fingerprint"] = _building_now(project, nb)
        project.set_pset(nb, PSET, src)
    return nb


def buildings(project) -> list:
    return list(project.model.by_type("IfcBuilding"))


def demolish(project, b, pid) -> None:
    """A design demolishes the building in phase pid (Fen 261206: "lets assume it can"): gone from it on
    (`set_demolished`)."""
    set_demolished(project, b, pid)


def standing(project, b, pid) -> bool:
    """Whether a building stands in phase pid: built by then (0.105.30) and not demolished by then. 0.105.55 (Fen
    261224: "Demolished in phase X means that it should be gone in phase X, it should not be drawn in Phase X"):
    gone from the phase it is demolished in on, as every built thing is (`demolished_in`)."""
    gone = demolished_in(project, b)
    if gone and not _before(project, pid, gone):
        return False
    return not _before(project, pid, built_in(project, b))


def _before(project, pid, other) -> bool:
    """Whether phase pid comes before phase other in the project's order (False for a phase not there)."""
    from . import phases

    order = [p["id"] for p in phases.phases(project)]
    return bool(other) and pid in order and other in order and order.index(pid) < order.index(other)


def built_in(project, b) -> str:
    """The phase a building is built in ("": it stands from the first phase on, as every building did until
    0.105.30; Fen 261223: "a building created in proposed phase shows up in existing too")."""
    from . import phases

    pid = str((cached_pset(b, BUILDING_PSET) or {}).get("BuiltIn") or "")
    order = [p["id"] for p in phases.phases(project)]
    return pid if pid in order and order.index(pid) > 0 else ""  # (the first phase: from the start)


def set_built_in(project, b, pid: str) -> None:
    """Built in phase pid ("" or the first phase: it stands from the start). Never after the phase that demolishes
    it: refused, in words."""
    pid = str(pid or "")
    gone = demolished_in(project, b)
    if pid and gone and not _before(project, pid, gone):  # (0.105.55: it is gone from that phase on)
        raise ValueError("It is demolished by that phase: change Demolished in first")
    project.set_pset(b, BUILDING_PSET, {"BuiltIn": pid or None})


def _wall_length(el) -> float | None:
    for rep in el.Representation.Representations if el.Representation else []:
        if rep.RepresentationIdentifier == "Axis":
            for it in rep.Items:
                if it.is_a("IfcPolyline"):
                    co = np.asarray([q.Coordinates for q in it.Points], float)
                    return float(np.hypot(*(co[-1, :2] - co[0, :2])))
    return None


def footprint(project, b, sid=None):
    """A building's outline in plan (local), from its walls' outside faces (their lines joined into a ring;
    the hull of their corners when they don't close). sid (0.105.24, the design-state audit): in an iteration where
    its parts were moved or reshaped, the hull of its parts as they are there (its walls' lines are Base's)."""
    from . import linked, states

    if linked.is_linked(b):  # (0.46)
        return linked.footprint(project, b)
    if sid is not None and not states.is_base(project, sid) and any(
        not states.is_standard(project, el) or states.has_overrides(el)
        for el in ifcopenshell.util.element.get_decomposition(b) if el.is_a("IfcElement")
    ):  # fmt: skip
        return _parts_outline(project, b, sid)  # (0.105.39: as its parts are, apart where they are apart)
    if is_light(b):  # (0.100.0: from the walls it was made from)
        data = json.loads((cached_pset(b, BUILDING_PSET) or {})["Light"])
        lines = [shapely.LineString([w["a"], w["b"]]) for w in data["walls"] if not w.get("step")]
        rings = list(shapely.get_parts(shapely.polygonize(list(shapely.set_precision(lines, 0.01))))) if lines else []
        if rings:
            return max(rings, key=lambda q: q.area)
        pts = [p for w in data["walls"] for p in (w["a"], w["b"])]
        return shapely.MultiPoint(pts).convex_hull if len(pts) >= 3 else None
    segs, pts = [], []
    for el in ifcopenshell.util.element.get_decomposition(b):
        if el.is_a("IfcWall") and el.ObjectPlacement is not None and not is_roof_step(el):
            m = np.asarray(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), float)
            a = m[:2, 3]
            pts.append(tuple(a))
            n = _wall_length(el)
            if n:
                segs.append(shapely.LineString([a, a + m[:2, 0] * n]))
    # (their ends meet only to within rounding: snapped to a hundredth of a unit first)
    rings = list(shapely.get_parts(shapely.polygonize(list(shapely.set_precision(segs, 0.01))))) if segs else []
    if rings:
        return max(rings, key=lambda q: q.area)
    if len(pts) < 3:
        # 0.105.30 (Fen 261223: "the new building I added ... arent showing in QGIS": a concept volume, a mesh added
        # to a building made here, has no wall to take an outline from): what its parts cover, seen from above
        return _parts_outline(project, b, sid)
    return shapely.MultiPoint(pts).convex_hull


PLAN_FACES_MOST = 4000  # a part with more faces than this is outlined by its hull (a part is rarely so many)


def plan_shape(verts, faces):
    """What a part covers seen from above: its faces laid flat and joined, so an L-shaped deck is an L and a ring
    has its hole (0.105.39; it was the hull of its corners). Upright faces cover nothing. A part of very many faces
    (`PLAN_FACES_MOST`), or one whose faces can't be joined, is its hull. None when it covers nothing."""
    v = np.asarray(verts, float)[:, :2]
    if len(v) < 3:
        return None
    hull = shapely.MultiPoint(v).convex_hull
    if hull.geom_type != "Polygon" or hull.area <= 0:
        return None
    faces = list(faces)
    if len(faces) > PLAN_FACES_MOST:
        return hull
    flat = []
    for f in faces:
        idx = [int(i) for i in f]
        if len(idx) < 3:
            continue
        ring = v[idx]
        x, y = ring[:, 0], ring[:, 1]
        if abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) < 1e-9:
            continue  # (seen edge on)
        flat.append(shapely.Polygon(ring))
    if not flat:
        return None
    try:
        got = shapely.union_all(shapely.make_valid(np.array(flat, dtype=object)))
    except Exception:  # noqa: BLE001 (faces that can't be joined: its hull, as before)
        return hull
    got = shapely.union_all([q for q in shapely.get_parts(got) if q.geom_type == "Polygon" and q.area > 0])
    return got if not got.is_empty else hull


def _parts_outline(project, b, sid=None):
    """The ground a building's parts cover, from their own shapes: each part as it is seen from above
    (`plan_shape`), joined. 0.105.39 (Fen 261223: "there are two separate objects, not touching, in one structure
    called Decks ... the outline created does a kind of Convex hull of both, making one big structure that doesnt
    exist. Outlines should be true outlines and shouldnt merge separate objects within a structure"): parts that
    do not touch stay apart, a MultiPolygon. None when it has no part with a shape."""
    got = []
    for s in shapes(project, b, sid):
        if s["kind"] == "opening" or not len(s["verts"]):
            continue
        h = plan_shape(s["verts"], s["faces"])
        if h is not None:
            got.append(h)
    if not got:
        return None
    return shapely.union_all(got)


def demolished_in(project, b) -> str:
    """The phase a building is gone from ("" when it stays). 0.105.55 (Fen 261224: "Demolished in phase X means
    that it should be gone in phase X, it should not be drawn in Phase X"): kept as `GoneIn`. Until then a
    building's demolition was an event, "Remove" in the phase that takes it down, "drawn in that phase, gone after
    it": a project saved so is read as gone from the phase after that one (none after it: it stays), which is
    what it showed, so no saved project's buildings change."""
    from . import phases, plants

    ps = cached_pset(b, BUILDING_PSET) or {}
    if ps.get("GoneIn"):
        return str(ps["GoneIn"])
    old = next((pid for pid, s in plants._events(b, BUILDING_PSET).items() if s == "Remove"), "")
    if not old:
        return ""
    order = [p["id"] for p in phases.phases(project)]
    return order[order.index(old) + 1] if old in order and order.index(old) + 1 < len(order) else ""


def set_demolished(project, b, pid: str) -> None:
    """Gone from phase pid on, or kept (""). Only a phase after the one it is built in: refused, in words. The
    older event, if it has one, is taken off (`demolished_in`)."""
    from . import phases

    pid = str(pid or "")
    order = [p["id"] for p in phases.phases(project)]
    built = built_in(project, b) or (order[0] if order else "")
    if pid and not _before(project, built, pid):
        raise ValueError("It can only be demolished in a phase after the one it is built in: change Created in first")
    project.set_pset(b, BUILDING_PSET, {"GoneIn": pid or None, "Events": "{}"})


# ---------------------------------------------------------------------------- drawing

PART_KINDS = {
    "IfcWindow": "window",
    "IfcDoor": "door",
    "IfcOpeningElement": "opening",
    "IfcSlab": "roof",
    "IfcWall": "wall",
}


def _item_mesh(it):
    """One shape item as (vertices, faces) in its element's frame: the two kinds Ridge writes."""
    if it.is_a("IfcPolygonalFaceSet"):
        v = np.asarray(it.Coordinates.CoordList, float)
        return v, [[i - 1 for i in f.CoordIndex] for f in it.Faces]
    if it.is_a("IfcExtrudedAreaSolid") and it.SweptArea.is_a("IfcArbitraryClosedProfileDef"):
        c = it.SweptArea.OuterCurve
        pts = c.Points.CoordList if c.is_a("IfcIndexedPolyCurve") else [p.Coordinates for p in c.Points]
        p2 = np.asarray(pts, float)[:, :2]
        if len(p2) > 1 and np.allclose(p2[0], p2[-1]):
            p2 = p2[:-1]
        n = len(p2)
        pos = ifcopenshell.util.placement.get_axis2placement(it.Position) if it.Position else np.eye(4)
        d = np.asarray(it.ExtrudedDirection.DirectionRatios, float) * float(it.Depth)
        lo = np.c_[p2, np.zeros(n)]
        hi = lo + d
        v = np.vstack([lo, hi])
        v = (pos @ np.c_[v, np.ones(len(v))].T).T[:, :3]
        faces = [list(range(n - 1, -1, -1)), list(range(n, 2 * n))]
        faces += [[k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n)]
        return v, faces
    return None


def shapes(project, b, sid=None) -> list[dict]:
    """A building's parts to draw, in the project's local coordinates (both apps draw from these):
    [{guid, name, kind (wall, roof, step, window, door, opening, other), verts, faces}]. Openings are what
    the walls are cut by. A part of a shape Ridge doesn't write (an architect's, Bonsai's) is drawn from
    IfcOpenShell's own geometry (0.33: any building, Structures). sid (0.105.24, Fen 261222: "they dont seem to be
    responding to design states"): the design state shown: a part made or reshaped in an iteration is drawn only
    there, and the one it took the place of is not; None: the parts every state starts from (Base)."""
    from . import linked, states

    if linked.is_linked(b):  # (0.46: an architect's model, read from their file)
        return linked.shapes(project, b)
    parts = ifcopenshell.util.element.get_decomposition(b)
    holes = [r.RelatedOpeningElement for w in parts for r in (getattr(w, "HasOpenings", None) or ())]
    fills = [r.RelatedBuildingElement for h in holes for r in (h.HasFillings or ())]
    out = []
    for el in {e.id(): e for e in (*parts, *holes, *fills)}.values():  # (once each: the decomposition may list them)
        if not el.is_a("IfcElement"):
            continue
        kind = "step" if is_roof_step(el) else next((k for c, k in PART_KINDS.items() if el.is_a(c)), "other")
        if el.is_a("IfcBuildingElementProxy") and el.ObjectType in (LIGHT_WALLS, LIGHT_ROOF):
            kind = "wall" if el.ObjectType == LIGHT_WALLS else "roof"  # (0.100.0: a light building's)
        elif el.is_a("IfcBuildingElementProxy") and el.ObjectType == LIGHT_SHELL:
            kind = "shell"  # (0.105.42: its outside alone, one part)
        if el.ObjectPlacement is None:
            continue
        if sid is None:
            if el.Representation is None:  # (one that exists only in an iteration)
                continue
        elif not states.visible(project, el, sid):
            continue
        reps = states.representations(el)
        if not reps:
            continue
        m = np.asarray(ifcopenshell.util.placement.get_local_placement(el.ObjectPlacement), float)
        mine = []
        for rep in reps:
            if rep.RepresentationIdentifier != "Body":
                continue
            for it in rep.Items:
                got = _item_mesh(it)
                if got is None:
                    mine = None  # (a shape of another kind: the element drawn whole, below)
                    break
                v, f = got
                v = (m @ np.c_[v, np.ones(len(v))].T).T[:, :3]
                mine.append({"guid": el.GlobalId, "name": el.Name or kind, "kind": kind, "verts": v, "faces": f})
            if mine is None:
                break
        if mine is None:
            mine = _geom_mesh(project, el, kind)
        out.extend(mine)
    return out


def _geom_mesh(project, el, kind) -> list:
    """An element drawn from IfcOpenShell's geometry (in the project's units, local); [] (and logged) when it
    can't be."""
    import ifcopenshell.geom

    from . import log

    try:
        gs = ifcopenshell.geom.settings()
        gs.set("use-world-coords", True)
        g = ifcopenshell.geom.create_shape(gs, el).geometry
    except Exception as e:  # (never silently: said in the log, the rest drawn)
        log.note(f"{el.Name or el.is_a()} could not be drawn: {e}")
        return []
    v = np.asarray(g.verts, float).reshape(-1, 3) / project.length_unit.metres
    f = np.asarray(g.faces, int).reshape(-1, 3).tolist()
    return [{"guid": el.GlobalId, "name": el.Name or kind, "kind": kind, "verts": v, "faces": f}] if f else []


def _said_parts(parts, n) -> str:
    """What a building that is not Light holds, in words. 0.105.30 (Fen's concept volume read "0 walls, 0 roof
    faces, 0 windows, 0 doors", as if it were empty): a building of other parts only says those."""
    other = len({p["guid"] for p in parts if p["kind"] == "other"})
    walls = (f"{n['wall']} walls, {n['roof']} roof faces"
             + (f", {n['step']} steps between roof levels" if n["step"] else "")
             + f", {n['window']} windows, {n['door']} doors")  # fmt: skip
    if not other:
        return "Nothing in it yet: Add selected to building puts the selected objects in it" if not parts else walls
    objects = f"{other} object{'' if other == 1 else 's'} added to it (a volume: no walls or roof of its own)"
    return objects if not any(n.values()) else f"{walls}; {objects}"


def building_lines(project, b) -> list[str]:
    """What a building is, said: its walls, roof faces, windows and doors; what to check."""
    v = cached_pset(b, PSET) or {}
    fp = footprint(project, b)
    u = "ft" if not project.length_unit.is_metric else "m"
    if is_light(b):  # (0.100.0)
        data = json.loads((cached_pset(b, BUILDING_PSET) or {})["Light"])
        walls = [w for w in data["walls"] if not w.get("step")]
        kinds = [str(o.get("kind")) for o in data["openings"]]
        out = [f"Light: {len(walls)} walls, {len(data['roofs'])} roof faces"
               + (f"; {fp.area:,.0f} sq {u} outside" if fp is not None else "")
               + (f"; Make IFC adds its {kinds.count('window')} windows and {kinds.count('door')} doors"
                  if kinds else "")]  # fmt: skip
    else:
        parts = shapes(project, b)
        n = {k: len({p["guid"] for p in parts if p["kind"] == k}) for k in ("wall", "roof", "window", "door", "step")}
        out = []
    out += (
        []
        if is_light(b)
        else [_said_parts(parts, n) + (f"; {fp.area:,.0f} sq {u} outside" if fp is not None else "")]
    )
    if v.get("FootprintFrom"):
        out.append(f"Outline from: {v['FootprintFrom']}")
    if v.get("CheckParts"):
        out.append(f"Check: {v['CheckParts']} (the scan was unsure)")
    if v:
        out.append(f"From {v.get('Source') or '?'}, run {v.get('Run') or '?'}")
    else:
        from . import structures

        out.append("Made here (New building)" if structures.origin(b) == "here" else "From the IFC")
    return out


# ---------------------------------------------------------------------------- the area for Ridge Points (0.100.0)


def export_area(project, path, within=WITHIN_PROJECT):
    """The project area as a GeoPackage for Ridge Points' Boundary (its reply of 261220: "Ridge can add its Export
    project area now: <project>_area.gpkg, layer area, opened in QGIS and chosen as the Boundary"): one polygon,
    in the project's coordinate system, so Ridge Points looks only there. Written with SQLite alone (Blender has no
    GDAL). Returns (path, its area in acres)."""
    import struct

    poly = area(project, within)
    if poly is None or poly.is_empty:
        raise ScanFileError("The project has no ground yet: there is no area to export")
    e, n = project.to_map_xy(*np.asarray(shapely.get_coordinates(poly)).T)
    parts = []  # (in map coordinates)
    for g in shapely.get_parts(poly):
        rings = [g.exterior, *g.interiors]
        rs = []
        for r in rings:
            c = np.asarray(r.coords)
            ee, nn = project.to_map_xy(c[:, 0], c[:, 1])
            rs.append(list(zip(np.asarray(ee, float), np.asarray(nn, float), strict=True)))
        parts.append(shapely.Polygon(rs[0], rs[1:]))
    geom = shapely.MultiPolygon(parts) if len(parts) > 1 else parts[0]
    srs = int(project.epsg)
    lo = (float(np.min(e)), float(np.min(n)), float(np.max(e)), float(np.max(n)))
    blob = b"GP" + bytes([0, 0b00000011]) + struct.pack("<i", srs) + struct.pack("<4d", lo[0], lo[2], lo[1], lo[3])
    blob += shapely.to_wkb(geom, output_dimension=2)
    acres = poly.area * project.length_unit.metres**2 / 4046.8564224
    path = Path(path)
    if path.suffix.lower() != ".gpkg":
        path = path.with_suffix(".gpkg")
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA application_id = 1196444487")  # ("GPKG")
        con.execute("PRAGMA user_version = 10400")
        con.execute("CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY, "
                    "organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL, "
                    "definition TEXT NOT NULL, description TEXT)")  # fmt: skip
        wkt = ""
        try:
            import pyproj

            wkt = pyproj.CRS.from_epsg(srs).to_wkt("WKT1_GDAL")
        except Exception:  # noqa: BLE001 (no pyproj, as in Blender: the code is enough for QGIS)
            wkt = "undefined"
        con.executemany("INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)", [
            ("Undefined cartesian SRS", -1, "NONE", -1, "undefined", None),
            ("Undefined geographic SRS", 0, "NONE", 0, "undefined", None),
            ("WGS 84", 4326, "EPSG", 4326, 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,'
             '298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]', None),
            (f"EPSG:{srs}", srs, "EPSG", srs, wkt, None)])  # fmt: skip
        con.execute("CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, "
                    "identifier TEXT UNIQUE, description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT "
                    "(strftime('%Y-%m-%dT%H:%M:%fZ','now')), min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, "
                    "srs_id INTEGER)")  # fmt: skip
        con.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, description, min_x, min_y, max_x, "
                    "max_y, srs_id) VALUES ('area', 'features', 'area', 'The Ridge project area, for Ridge Points', "
                    "?, ?, ?, ?, ?)", (*lo, srs))  # fmt: skip
        con.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, "
                    "geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT "
                    "NULL, CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name))")  # fmt: skip
        con.execute("INSERT INTO gpkg_geometry_columns VALUES ('area', 'geom', ?, ?, 0, 0)",
                    ("MULTIPOLYGON" if len(parts) > 1 else "POLYGON", srs))  # fmt: skip
        con.execute("CREATE TABLE area (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom BLOB, name TEXT, acres REAL)")
        con.execute(
            "INSERT INTO area (geom, name, acres) VALUES (?, ?, ?)", (blob, "Ridge project area", round(acres, 3))
        )
        con.commit()
    finally:
        con.close()
    return path, acres
