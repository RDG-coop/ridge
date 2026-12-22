"""Materials (0.44, Fen 261210: "Would like to display different materials for the hardscapes - right now they are
preset by you ... maybe there should be an other 'materials' carrot, so the materials can be set separately and across
the project ... with the same list features, relationship to the office folder, etc. If the material selector can
have a little material preview too with scale ... and the material should be able to set the scale of the material").

A material's **look**: its color (what QGIS fills with and IFC viewers show), its pattern (Ridge's own: noise, stones,
bricks, boards; or a picture), the picture (an image file), and its scale: how many feet one repeat of the pattern or
picture covers on the ground. Blender draws it at that scale; QGIS fills with its color.

* **Built in**: Ridge's starter materials (hardscape.MATERIALS, with the planting ones), each with its look.
* **The project's**: a material whose look was changed, or one made here, is kept with the project
  (``Ridge_Materials``: one property per material, named by it, holding its look as JSON), so two people's changes
  merge. Its IfcMaterial (made when a layer uses it) carries its color.
* **The office library**: ``Materials.csv`` in the office library folder, its pictures in ``Materials/`` beside it;
  pushed to and pulled from, as assemblies are (status by comparing).

Pure Python; ``swatch`` paints a preview (numpy) both apps show.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import numpy as np

from .pset_cache import cached_pset

PSET = "Ridge_Materials"
FILE = "Materials.csv"
PICTURES = "Materials"  # the office library's folder of pictures
COLUMNS = ("Material", "Category", "Color", "Pattern", "ScaleFt", "Picture", "Updated")
PATTERNS = (("noise", "Speckled"), ("voronoi", "Stones"), ("brick", "Bricks"), ("boards", "Boards"),
            ("picture", "A picture"))  # fmt: skip
GREY = (0.6, 0.6, 0.6)


def _builtin() -> dict:
    from . import assemblies, hardscape  # noqa: F401 (assemblies adds the planting ones)

    return hardscape.MATERIALS


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, float(c))) * 255)):02x}" for c in rgb[:3])


def _rgb(text) -> tuple:
    t = str(text or "").strip().lstrip("#")
    if len(t) != 6:
        raise ValueError(f"“{text}” isn't a color (#rrggbb)")
    return tuple(int(t[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _stored(project) -> dict:
    ps = (cached_pset(project.ifc_project, PSET) or {}) if project is not None else {}
    out = {}
    for k, v in ps.items():
        if k == "id" or not v:
            continue
        try:
            out[k] = json.loads(v)
        except (TypeError, ValueError):
            continue
    return out


def look(project, name: str) -> dict:
    """A material's look: {"name", "category", "rgb", "pattern", "size" (feet a repeat), "picture" (file name or ""),
    "own" (the project's own, not as Ridge starts it)}."""
    base = dict(_builtin().get(name) or {"category": "", "rgb": GREY, "pattern": "noise", "size": 0.5})
    own = _stored(project).get(name)
    out = {"name": name, "category": base.get("category") or "", "rgb": tuple(base.get("rgb") or GREY),
           "pattern": base.get("pattern") or "noise", "size": float(base.get("size") or 0.5), "picture": "",
           "own": own is not None}  # fmt: skip
    if own:
        if own.get("color"):
            try:
                out["rgb"] = _rgb(own["color"])
            except ValueError:
                pass
        for k in ("category", "pattern", "picture"):
            if k in own:
                out[k] = str(own[k] or "")
        if own.get("size"):
            out["size"] = float(own["size"])
        if out["pattern"] == "picture" and not out["picture"]:
            out["pattern"] = base.get("pattern") or "noise"
    return out


def names(project) -> list:
    """Every material there is: Ridge's own, the project's, and any the project's layers use, by name."""
    have = set(_builtin()) | set(_stored(project))
    if project is not None:
        have |= {m.Name for m in project.model.by_type("IfcMaterial") if m.Name}
    return sorted(have, key=str.lower)


def set_look(project, name, **values) -> dict:
    """Change a material's look (color "#rrggbb", pattern, picture, size in feet, category); kept with the project.
    Returns its look."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("A material needs a name")
    own = dict(_stored(project).get(name) or {})
    for k, v in values.items():
        if v is None:
            continue
        if k == "color":
            own["color"] = _hex(_rgb(v))
        elif k == "size":
            if float(v) <= 0:
                raise ValueError("The scale is how many feet one repeat covers: more than 0")
            own["size"] = float(v)
        elif k == "pattern":
            if v not in dict(PATTERNS):
                raise ValueError(f"No such pattern: {v}")
            own["pattern"] = v
        elif k in ("picture", "category"):
            own[k] = str(v)
        else:
            raise ValueError(f"A material has no {k}")
    if "color" not in own:  # (kept whole, so the office library and another file read it the same)
        own["color"] = _hex(look(project, name)["rgb"])
    project.set_pset(project.ifc_project, PSET, {name: json.dumps(own, sort_keys=True)})
    _recolour(project, name)
    return look(project, name)


def add(project, name: str, like: str = "") -> str:
    """A new material (its look as `like`'s, or plain grey). Returns its name (made unique)."""
    base = str(name or "").strip() or "New material"
    have = set(names(project))
    out, n = base, 2
    while out in have:
        out, n = f"{base} {n}", n + 1
    src = look(project, like) if like else {"rgb": GREY, "pattern": "noise", "size": 0.5, "category": "",
                                            "picture": ""}  # fmt: skip
    project.set_pset(project.ifc_project, PSET, {out: json.dumps(
        {"color": _hex(src["rgb"]), "pattern": src["pattern"], "size": src["size"], "category": src["category"],
         "picture": src.get("picture") or ""}, sort_keys=True)})  # fmt: skip
    return out


def remove(project, name) -> bool:
    """A material the project made or changed: its own look taken away (a built-in one goes back to Ridge's)."""
    if name not in _stored(project):
        return False
    project.set_pset(project.ifc_project, PSET, {name: None})
    _recolour(project, name)
    return True


def rename(project, old, new) -> bool:
    """A project's own material renamed, and the layers that use it follow (their IfcMaterial renamed)."""
    new = str(new or "").strip()
    if not new or new == old or new in names(project):
        return False
    own = _stored(project).get(old)
    if own is None:
        own = {"color": _hex(look(project, old)["rgb"]), "pattern": look(project, old)["pattern"],
               "size": look(project, old)["size"]}  # fmt: skip
    project.set_pset(project.ifc_project, PSET, {new: json.dumps(own, sort_keys=True), old: None})
    for m in project.model.by_type("IfcMaterial"):
        if m.Name == old:
            m.Name = new
    return True


def users(project, name) -> int:
    """How many assemblies' layers use it."""
    from . import assemblies

    return sum(1 for t in assemblies.all_assemblies(project) for m, _i in assemblies.layers(project, t) if m == name)


def _recolour(project, name) -> None:
    """The IfcMaterial's color (what IFC viewers show), when there is one."""
    rgb = look(project, name)["rgb"]
    for m in project.model.by_type("IfcMaterial"):
        if m.Name != name:
            continue
        for rep in getattr(m, "HasRepresentation", None) or []:
            for r in rep.Representations or []:
                for item in r.Items or []:
                    for st in getattr(item, "Styles", None) or []:
                        for s in getattr(st, "Styles", None) or []:
                            col = getattr(s, "SurfaceColour", None)
                            if col is not None:
                                col.Red, col.Green, col.Blue = (float(c) for c in rgb)


def picture_path(project, look_or_name):
    """The picture's file (a Path) where this computer has it: the office library's Materials folder, else the
    project's Ridge Files; None when there is none or it isn't found."""
    lk = look(project, look_or_name) if isinstance(look_or_name, str) else look_or_name
    pic = str(lk.get("picture") or "")
    if not pic:
        return None
    p = Path(pic)
    if p.is_absolute():
        return p if p.exists() else None
    from . import assemblies

    for folder in (assemblies.library_folder(),):
        if folder is not None and (Path(folder) / PICTURES / pic).exists():
            return Path(folder) / PICTURES / pic
    files = getattr(project, "files_folder", None)
    if callable(files):
        try:
            f = Path(files()) / PICTURES / pic
            if f.exists():
                return f
        except Exception:  # noqa: BLE001 (no Ridge Files folder: not found)
            return None
    return None


# ---------------------------------------------------------------------- the preview


def swatch(project, name, px: int = 96, feet: float | None = None, picture=None) -> np.ndarray:
    """A square preview of the material at its scale (Fen: "a little material preview too with scale"): (px, px, 4)
    RGBA uint8, `feet` across (two repeats, at least two feet), a scale bar along its foot. picture: the picture's
    pixels (h, w, 3 or 4, uint8) when it has one (each app reads the file)."""
    lk = look(project, name)
    size = max(float(lk["size"]), 1e-3)
    span = float(feet) if feet else max(2.0, 2.0 * size)
    span = _nice(span)
    yy, xx = np.mgrid[0:px, 0:px].astype(float) / px * span  # feet
    base = np.array(lk["rgb"], float)
    u, v = xx / size, yy / size
    pat = lk["pattern"]
    rng = np.random.default_rng(abs(hash(name)) % (2**32))
    if pat == "picture" and picture is not None and len(picture):
        pic = np.asarray(picture)
        h, w = pic.shape[:2]
        iy = ((v % 1.0) * h).astype(int).clip(0, h - 1)
        ix = ((u % 1.0) * w).astype(int).clip(0, w - 1)
        rgb = pic[iy, ix, :3].astype(float) / 255.0
    elif pat in ("brick", "boards"):
        bw, rh = (8.0, 1.0) if pat == "boards" else (1.0, 0.5)
        row = np.floor(v / rh)
        uu = u / bw + 0.5 * (row % 2)
        mortar = ((uu % 1.0) < 0.02) | (((v / rh) % 1.0) < 0.04)
        shade = 0.85 + 0.15 * ((np.floor(uu) + row) % 2)
        rgb = base[None, None, :] * shade[..., None]
        rgb[mortar] = base * 0.6
    elif pat == "voronoi":
        k = 24
        pts = rng.random((k, 2))
        fu, fv = u % 1.0, v % 1.0
        d = np.full(u.shape, np.inf)
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                for p in pts:
                    d = np.minimum(d, np.hypot(fu - p[0] - ox, fv - p[1] - oy))
        t = (d / max(float(d.max()), 1e-9))[..., None]
        rgb = base * (0.75 + 0.4 * (1.0 - t))
    else:
        cells = 16
        g = rng.random((cells + 1, cells + 1))
        iu = ((u % 1.0) * cells).astype(int)
        iv = ((v % 1.0) * cells).astype(int)
        rgb = base * (0.78 + 0.37 * g[iv, iu])[..., None]
    img = np.clip(rgb, 0.0, 1.0)
    out = np.empty((px, px, 4), np.uint8)
    out[..., :3] = (img * 255).astype(np.uint8)
    out[..., 3] = 255
    out = out[::-1].copy()  # (row 0 at the top)
    _bar(out, span)
    return out


def _nice(x: float) -> float:
    for n in (1, 2, 4, 5, 10, 20, 25, 50, 100):
        if n >= x:
            return float(n)
    return float(np.ceil(x / 100.0) * 100.0)


def _bar(img, span) -> None:
    """A scale bar along the swatch's foot: half its width, black and white blocks (each a quarter of the bar)."""
    px = img.shape[0]
    y0, y1 = px - 6, px - 3
    x0, x1 = 4, 4 + px // 2
    img[y0 - 1 : y1 + 1, x0 - 1 : x1 + 1, :3] = 0
    q = (x1 - x0) // 4
    for k in range(4):
        img[y0:y1, x0 + k * q : x0 + (k + 1) * q, :3] = 255 if k % 2 else 30


def swatch_caption(project, name, feet: float | None = None) -> str:
    """What the preview's bar measures and the scale, in words."""
    lk = look(project, name)
    span = _nice(float(feet) if feet else max(2.0, 2.0 * float(lk["size"])))
    return f"Bar {span / 2:g} ft · one repeat {lk['size']:g} ft"


# ---------------------------------------------------------------------- the office library


class Library:
    """The office library's materials (Materials.csv): {name: {"category", "color", "pattern", "size", "picture",
    "updated"}}."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.rows = {}
        self.load()

    def load(self) -> None:
        self.rows = {}
        if not self.path.exists():
            return
        from . import log

        with open(self.path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                name = (r.get("Material") or "").strip()
                if not name:
                    continue
                try:
                    size = float(r.get("ScaleFt") or 0.5)
                    color = _hex(_rgb(r.get("Color") or "#999999"))
                except ValueError:
                    log.note(f"{FILE}: “{name}” has a color or a scale Ridge can't read: row left out")
                    continue
                self.rows[name] = {"category": (r.get("Category") or "").strip(), "color": color,
                                   "pattern": (r.get("Pattern") or "noise").strip().lower() or "noise",
                                   "size": size, "picture": (r.get("Picture") or "").strip(),
                                   "updated": (r.get("Updated") or "").strip()}  # fmt: skip

    def write(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(COLUMNS)
        for name in sorted(self.rows, key=str.lower):
            a = self.rows[name]
            w.writerow([name, a["category"], a["color"], a["pattern"], f"{float(a['size']):g}", a["picture"],
                        a["updated"]])  # fmt: skip
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(buf.getvalue(), encoding="utf-8")
        tmp.replace(self.path)


def library():
    """The office library's materials, or None when no office library folder is set."""
    from . import assemblies

    f = assemblies.library_folder()
    return Library(f) if f is not None else None


def _row(project, name) -> dict:
    lk = look(project, name)
    return {"category": lk["category"], "color": _hex(lk["rgb"]), "pattern": lk["pattern"], "size": lk["size"],
            "picture": lk["picture"]}  # fmt: skip


def status(project, name, lib) -> str:
    """ "office" (only there), "same", "changed" (the project's differs), or "" (not in the office library)."""
    if lib is None or name not in lib.rows:
        return ""
    a = {k: v for k, v in lib.rows[name].items() if k != "updated"}
    return "same" if a == _row(project, name) else "changed"


def push(project, name, lib) -> str:
    """Write this material's look to the office library (its picture copied to the library's Materials folder)."""
    import datetime
    import shutil

    row = _row(project, name)
    src = picture_path(project, name)
    if row["picture"] and src is not None and src.parent != lib.folder / PICTURES:
        (lib.folder / PICTURES).mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, lib.folder / PICTURES / src.name)
        row["picture"] = src.name
    row["updated"] = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    lib.rows[name] = row
    lib.write()
    return f"“{name}” written to the office library"


def pull(project, name, lib) -> str:
    """Take the office library's look of this material into the project."""
    a = lib.rows.get(name)
    if a is None:
        raise ValueError(f"The office library has no material “{name}”")
    set_look(project, name, color=a["color"], pattern=a["pattern"], size=a["size"], picture=a["picture"],
             category=a["category"])  # fmt: skip
    return f"“{name}” as the office library has it"
