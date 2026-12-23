"""Photo-real textures (0.95.0, Fen 261218: "Re textures, great can you build?"; "Textures can be under Lib, and their
applications would be throughout. Terrain texture assignments under terrain, planting areas under planting, hardscape
under hardscape"; "Download on first use").

**Where they come from**: Poly Haven (polyhaven.com) and ambientCG (ambientcg.com), both CC0 (no rights reserved: fine
with Ridge's GPL, and with sharing renders). Ridge's own catalogue (`CATALOGUE`) names one texture for each look it
uses; any other of theirs can be brought in by its id. Each is downloaded once, at `RESOLUTION`, when it is first
used (`fetch`), into the office library's Textures folder (`folder`: beside the office plant library, so everyone at
the office shares one copy; else Ridge's own folder on this computer), its maps (color, normal, roughness,
displacement) and its real size (`meta.json`), never into the project.

**Where they are used** (Blender draws them; QGIS lists and downloads them), kept with the project
(``Ridge_Textures``):

* the **terrain**: one look, or **by the season**: lawn from green-up, leaf litter from leaf fall, dormant grass from
  dormancy, mud at the thaw (each date with the project, `SEASON_DATES`), blended over `BLEND_DAYS` at each change
  (`season_weights`); the snow on it is the Snow texture;
* each **planting area** and each **hardscape**: a texture of its own, over its colour.

**Blender's own materials** (0.96.0, Fen 261219: "lean on Blender materials ... None, Set materials, By Season, each
season a material"): wherever the terrain takes a look, the look is a *reference* (`is_material`): a key of Ridge's
catalogue (drawn as a ready-made material at its real size, its repeats broken up: `Settings`, "AntiTiling"), or
"material:<name>", a material of the person's own in the .blend, used as it is (the terrain is given a UV map in
metres, so a material mapped by UV keeps its real size). Ridge's looks blend into each other at the season's change;
an own material switches on its day.

Nothing of a texture is in the IFC but its key and where it is used."""

from __future__ import annotations

import json
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .pset_cache import cached_pset

PSET = "Ridge_Textures"
RESOLUTION = "1k"
BLEND_DAYS = 14


@dataclass(frozen=True)
class Entry:
    key: str
    label: str
    kind: str  # "ground", "hardscape", "snow"
    source: str  # "polyhaven" or "ambientcg"
    ident: str  # its id there


CATALOGUE = (
    Entry("lawn", "Lawn", "ground", "polyhaven", "leafy_grass"),
    Entry("meadow", "Meadow (sparse grass)", "ground", "polyhaven", "sparse_grass"),
    Entry("dormant", "Dormant grass", "ground", "polyhaven", "withered_grass"),
    Entry("leaf_litter", "Leaf litter", "ground", "polyhaven", "forest_leaves_02"),
    Entry("forest_floor", "Forest floor", "ground", "polyhaven", "forest_floor"),
    Entry("soil", "Soil", "ground", "polyhaven", "farm_soil"),
    Entry("mud", "Mud", "ground", "polyhaven", "brown_mud"),
    Entry("mulch", "Mulch (wood chips)", "ground", "polyhaven", "aerial_wood_snips"),
    Entry("snow", "Snow", "snow", "polyhaven", "snow_02"),
    Entry("concrete", "Concrete", "hardscape", "polyhaven", "concrete_pavement"),
    Entry("pavers", "Concrete pavers", "hardscape", "polyhaven", "concrete_pavers"),
    Entry("brick", "Brick paving", "hardscape", "polyhaven", "brick_pavement"),
    Entry("asphalt", "Asphalt", "hardscape", "polyhaven", "asphalt_02"),
    Entry("gravel", "Gravel", "hardscape", "polyhaven", "gravel_floor"),
    Entry("stone_dust", "Stone dust", "hardscape", "polyhaven", "stony_dirt_path"),
    Entry("slate", "Slate (flagstone)", "hardscape", "polyhaven", "slate_driveway"),
    Entry("cobble", "Cobblestone", "hardscape", "polyhaven", "cobblestone_floor_01"),
    Entry("decking", "Wood decking", "hardscape", "polyhaven", "wood_floor_deck"),
)
BY_KEY = {e.key: e for e in CATALOGUE}
SEASON_LOOKS = (("GreenUp", "lawn"), ("LeafFall", "leaf_litter"), ("Dormant", "dormant"), ("Thaw", "mud"))
SEASON_DATES = {"GreenUp": "0420", "LeafFall": "1020", "Dormant": "1110", "Thaw": "0320"}
BY_SEASON = "season"  # the terrain's look by the season
MATERIAL = "material"  # (0.96.0) Terrain › Texture: one material (Ridge's texture, or the person's own)
OWN = "material:"  # (0.96.0) a reference to a material of the person's own, by name
DEFAULT_LOOK = "lawn"
MAPS = ("color", "normal", "roughness", "displacement")
POLYHAVEN_API = "https://api.polyhaven.com"
AMBIENTCG_API = "https://ambientcg.com/api/v2/full_json"


class TextureError(ValueError):
    """Something the person can fix (no internet, an id that doesn't exist)."""


# ---------------------------------------------------------------------------- the library


def folder() -> Path:
    """Where the textures are kept: the office library's Textures folder, else Ridge's own on this computer."""
    from . import plantlibrary

    office = plantlibrary.folder_setting()
    if office and Path(office).is_dir():
        return Path(office) / "Textures"
    return Path(os.environ.get("RIDGE_TEXTURES") or Path.home() / ".ridge" / "textures")


def entry(key: str) -> Entry:
    if key in BY_KEY:
        return BY_KEY[key]
    if ":" in key:  # ("polyhaven:<id>" or "ambientcg:<id>": one brought in by its id)
        src, _, ident = key.partition(":")
        if src in ("polyhaven", "ambientcg") and ident:
            return Entry(key, ident.replace("_", " "), "any", src, ident)
    raise TextureError(f"No texture {key!r}")


def path_of(key: str, base: Path | None = None) -> Path:
    e = entry(key)
    return Path(base or folder()) / f"{e.source}_{e.ident}_{RESOLUTION}"


def maps(key: str, base: Path | None = None) -> dict | None:
    """{map: file} and "size_m" (its real width, metres) of a texture downloaded, or None when it isn't yet."""
    d = path_of(key, base)
    meta = d / "meta.json"
    if not meta.is_file():
        return None
    try:
        m = json.loads(meta.read_text(encoding="utf-8"))
    except ValueError:
        return None
    out = {k: d / v for k, v in m.get("maps", {}).items() if (d / v).is_file()}
    if "color" not in out:
        return None
    out["size_m"] = float(m.get("size_m") or 2.0)
    return out


def _get(url: str, timeout: float = 60.0) -> bytes:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Ridge"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError) as e:
        raise TextureError(f"Couldn't download {url.split('/')[2]} ({e}): try again when online") from e


def _polyhaven(e: Entry, d: Path, get) -> dict:
    files = json.loads(get(f"{POLYHAVEN_API}/files/{e.ident}"))
    info = json.loads(get(f"{POLYHAVEN_API}/info/{e.ident}"))
    names = {"color": "Diffuse", "normal": "nor_gl", "roughness": "Rough", "displacement": "Displacement"}
    out = {}
    for m, k in names.items():
        f = (files.get(k) or {}).get(RESOLUTION) or {}
        f = f.get("jpg") or f.get("png")
        if not f:
            continue
        name = f"{m}{Path(f['url']).suffix}"
        (d / name).write_bytes(get(f["url"]))
        out[m] = name
    dims = info.get("dimensions") or [2000, 2000]
    return {"maps": out, "size_m": float(dims[0]) / 1000.0, "name": info.get("name") or e.ident,
            "authors": list((info.get("authors") or {}).keys())}  # fmt: skip


def _ambientcg(e: Entry, d: Path, get) -> dict:
    data = json.loads(get(f"{AMBIENTCG_API}?id={e.ident}&include=downloadData,dimensionsData"))
    found = data.get("foundAssets") or []
    if not found:
        raise TextureError(f"ambientCG has no {e.ident}")
    a = found[0]
    dls = a["downloadFolders"]["default"]["downloadFiletypeCategories"]["zip"]["downloads"]
    want = f"{RESOLUTION.upper()}-JPG"
    dl = next((x for x in dls if x["attribute"] == want), None)
    if dl is None:
        raise TextureError(f"ambientCG has no {want} of {e.ident}")
    z = d / "download.zip"
    z.write_bytes(get(dl["downloadLink"], timeout=300.0))
    out = {}
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            low = n.lower()
            tags = (("_color", "color"), ("_normalgl", "normal"), ("_roughness", "roughness"),
                    ("_displacement", "displacement"))  # fmt: skip
            m = next((name for tag, name in tags if tag in low), None)
            if m and low.endswith((".jpg", ".png")):
                name = f"{m}{Path(n).suffix.lower()}"
                (d / name).write_bytes(zf.read(n))
                out[m] = name
    z.unlink(missing_ok=True)
    size = float(a.get("dimensionX") or 200) / 100.0 if a.get("dimensionX") else 2.0  # (cm)
    return {"maps": out, "size_m": size, "name": a.get("displayName") or e.ident, "authors": ["ambientCG"]}


def fetch(key: str, base: Path | None = None, get=None) -> dict:
    """Download a texture once (its maps and real size) into the library; what is there already is used. get: a
    stand-in for the download (tests). Returns maps()."""
    have = maps(key, base)
    if have is not None:
        return have
    e = entry(key)
    d = path_of(key, base)
    d.mkdir(parents=True, exist_ok=True)
    get = get or _get
    meta = (_polyhaven if e.source == "polyhaven" else _ambientcg)(e, d, get)
    if "color" not in meta["maps"]:
        raise TextureError(f"{e.label}: no color map came with it")
    meta.update({"source": e.source, "id": e.ident, "licence": "CC0", "resolution": RESOLUTION})
    (d / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return maps(key, base)


# ---------------------------------------------------------------------------- where they are used


def is_material(ref: str) -> bool:
    """A reference to a material of the person's own (not one of Ridge's textures)."""
    return str(ref or "").startswith(OWN)


def material_name(ref: str) -> str:
    return str(ref)[len(OWN) :] if is_material(ref) else ""


def ref_label(ref: str) -> str:
    """What a look is called in the panel: Ridge's texture by its label, an own material by its name."""
    if is_material(ref):
        return material_name(ref)
    try:
        return entry(str(ref or "")).label
    except TextureError:
        return "—"


def _check_ref(ref: str) -> None:
    if is_material(ref):
        if not material_name(ref).strip():
            raise TextureError("A material needs a name")
    else:
        entry(ref)


def _store(project) -> dict:
    p = cached_pset(project.ifc_project, PSET) or {}
    out = {"Terrain": str(p.get("Terrain") or ""), "TerrainMaterial": str(p.get("TerrainMaterial") or ""),
           "AntiTiling": p.get("AntiTiling") is not False, "Hardscape": {}, "PlantingAreas": {}}  # fmt: skip
    for k in ("Hardscape", "PlantingAreas"):
        try:
            out[k] = dict(json.loads(p.get(k) or "{}"))
        except ValueError:
            out[k] = {}
    for k, v in SEASON_DATES.items():
        out[k] = str(p.get(k) or v)
    for k, v in SEASON_LOOKS:
        out[k + "Look"] = str(p.get(k + "Look") or v)
    return out


def terrain(project) -> str:
    """The terrain's texture: a reference (Ridge's key or an own material), BY_SEASON, or "" (Ridge's plain look)."""
    return _store(project)["Terrain"]


def terrain_mode(project) -> str:
    """Terrain › Texture (0.96.0): "" (none), MATERIAL or BY_SEASON."""
    t = terrain(project)
    return t if t in ("", BY_SEASON) else MATERIAL


def terrain_ref(project) -> str:
    """The terrain's one material (Terrain › Texture: Material): the one in use, else the one last chosen."""
    s = _store(project)
    t = s["Terrain"]
    return t if t not in ("", BY_SEASON) else (s["TerrainMaterial"] or DEFAULT_LOOK)


def set_terrain(project, key: str) -> None:
    """A reference, BY_SEASON, "" (none) or MATERIAL (the material last chosen, else Ridge's lawn)."""
    if key == MATERIAL:
        key = terrain_ref(project)
    if key not in ("", BY_SEASON):
        _check_ref(key)
    vals = {"Terrain": key}
    if key not in ("", BY_SEASON):
        vals["TerrainMaterial"] = key  # (remembered when the terrain is set to none or the season and back)
    project.set_pset(project.ifc_project, PSET, vals)


def anti_tiling(project) -> bool:
    """Ridge's textures with their repeats broken up (0.96.0, Fen 261219: "the material tiling repeats and looks
    artificial"): on unless turned off."""
    return bool(_store(project)["AntiTiling"])


def set_anti_tiling(project, on: bool) -> None:
    project.set_pset(project.ifc_project, PSET, {"AntiTiling": bool(on)})


def of(project, where: str, guid: str) -> str:
    """The texture of a hardscape ("Hardscape") or a planting area ("PlantingAreas"), "" for none."""
    return str(_store(project)[where].get(guid) or "")


def set_of(project, where: str, guid: str, key: str) -> None:
    if where not in ("Hardscape", "PlantingAreas"):
        raise KeyError(where)
    if key:
        entry(key)
    m = _store(project)[where]
    if key:
        m[guid] = key
    else:
        m.pop(guid, None)
    project.set_pset(project.ifc_project, PSET, {where: json.dumps(m, sort_keys=True)})


def listed(project=None) -> list:
    """Every texture Ridge offers (its catalogue)."""
    return list(CATALOGUE)


def choices(kind: str | None = None, none: str = "None (its own color)") -> tuple:
    """((key, label), ...) for a pulldown: none first."""
    return (("", none),) + tuple((e.key, e.label) for e in CATALOGUE if kind is None or e.kind == kind)


def season_settings(project) -> dict:
    s = _store(project)
    return {k: s[k] for k in [*SEASON_DATES, *(k + "Look" for k, _v in SEASON_LOOKS)]}


def set_season(project, key: str, value: str) -> None:
    from . import plantlife

    if key in SEASON_DATES:
        plantlife.day_of_year(str(value))
    elif key.endswith("Look") and key[:-4] in SEASON_DATES:
        _check_ref(str(value))
    else:
        raise KeyError(key)
    project.set_pset(project.ifc_project, PSET, {key: str(value)})


def season_weights(project, day: int) -> dict:
    """{texture key: weight} of the terrain's look on a day of the year: the season's look, blended into the next
    over BLEND_DAYS before each change (0.96.0: an own material switches on its day, with no blend). Weights add
    to 1."""
    from . import plantlife

    s = _store(project)
    marks = sorted((plantlife.day_of_year(s[k]), s[k + "Look"]) for k, _v in SEASON_LOOKS)
    day = int(day)
    cur = max((m for m in marks if m[0] <= day), default=marks[-1])
    nxt = min((m for m in marks if m[0] > day), default=marks[0])
    left = (nxt[0] - day) % 365
    if left < BLEND_DAYS and nxt[1] != cur[1] and not is_material(cur[1]) and not is_material(nxt[1]):
        t = 1.0 - left / BLEND_DAYS
        return {cur[1]: 1.0 - t, nxt[1]: t} if t < 1.0 else {nxt[1]: 1.0}
    return {cur[1]: 1.0}


def used(project) -> list:
    """The keys of Ridge's textures the project uses (so they can be fetched before they are drawn)."""
    s = _store(project)
    out = []
    t = s["Terrain"]
    if t == BY_SEASON:
        out += [s[k + "Look"] for k, _v in SEASON_LOOKS]
    elif t:
        out.append(t)
    out += list(s["Hardscape"].values()) + list(s["PlantingAreas"].values())
    return [k for k in dict.fromkeys(out) if not is_material(k)]
