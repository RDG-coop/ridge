"""Merge-on-save.

When a project is opened, a copy of the file as loaded (the base snapshot) is
kept in the user's local Ridge cache (never beside the project). On save, if the file on disk has
changed since then (another app or person saved it), Ridge does a three-way
merge with ifcmerge: base snapshot, our version, and the version on disk.
Edits to different entities merge cleanly; edits to the same attribute of the
same entity are reported as conflicts and nothing is written.

ifcmerge (https://github.com/brunopostle/ifcmerge, GPL-3.0, run as a separate
program) is found via the RIDGE_IFCMERGE environment variable, a platform
binary of its Rust port vendored in ridge_core/vendor, or PATH. The Perl
version also works but needs the DateTime module installed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

import ifcopenshell

from . import log


class MergeConflict(RuntimeError):
    """Raised when another save changed the same thing; carries ifcmerge's report."""

    def __init__(self, report: dict):
        self.report = report
        n = len(report.get("conflicts", []))
        super().__init__(f"{n} conflicting change(s); nothing was saved")


class ReadOnly(RuntimeError):
    """Opened read-only (someone else has it open, 0.21): not saved until Edit anyway."""


class MergeUnavailable(MergeConflict):
    """The file changed on disk but the two versions can't be combined here (ifcmerge missing or
    unable to run). Nothing was saved; the host offers: keep mine (theirs kept as a backup,
    ``overwrite``), take theirs (reload), or cancel."""

    def __init__(self, why: str):
        super().__init__({"status": "unavailable", "message": why, "conflicts": []})
        self.args = (f"The file was changed elsewhere and the two versions can't be combined here: {why}",)


def file_hash(path) -> str:
    """SHA-256 of a file's content."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def user_cache_root() -> Path:
    """Per-user cache outside any project or synced folder (Drive, Dropbox, git)."""
    env = os.environ.get("RIDGE_CACHE_DIR")
    if env:
        return Path(env)
    import platform

    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Caches" / "Ridge"
    if system == "Windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Ridge" / "Cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "ridge"


def cache_dir(path) -> Path:
    """Cache folder for one project file: snapshots, display meshes and rasters.

    Kept in the user's local cache, keyed by the file's absolute path, so it is
    never written next to the project (where Google Drive or git would pick it up)."""
    p = Path(path).resolve()
    key = hashlib.sha1(str(p).encode()).hexdigest()[:10]
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in p.stem)[:40]
    d = user_cache_root() / f"{safe}-{key}"
    d.mkdir(parents=True, exist_ok=True)
    note = d / PROJECT_NOTE
    if not note.exists():  # (which file this folder is for: what tidy_cache goes by)
        try:
            note.write_text(str(p), encoding="utf-8")
        except OSError as e:
            log.caught(e, "merge.cache_dir note")
    return d


# ---------- the cache kept tidy (0.25) ----------
# The cache only ever grew: every project file ever opened keeps a folder (found 261204 on the test
# server, 1,706 folders and 21 GB), and inside a project's folder every drawn view of the terrain
# stays (Site B's: up to 800 MB). Tidied once a day at most, when a project is opened:
# * a folder whose project file is gone, untouched for GONE_DAYS, is removed (its backups with it);
# * a folder with no note of its file (made before 0.25), untouched for UNKNOWN_DAYS, likewise;
# * in every folder, what Ridge works out again when asked (DERIVED) and hasn't been used for
#   DERIVED_DAYS is removed. Backups, recovery files and what a session is using are never touched.
PROJECT_NOTE = "project.txt"
GONE_DAYS, UNKNOWN_DAYS, DERIVED_DAYS, SNAPSHOT_DAYS = 30, 180, 30, 120
DERIVED = ("*.2dm", "background-*.npz", "background-errors-*.json")
SNAPSHOTS = ("*.base",)  # what a session opened (for merging on Save): a session can stay open for weeks
_TIDIED = "tidied.txt"


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    except OSError:
        return 0


def _last_used(folder: Path) -> float:
    try:
        return max((f.stat().st_mtime for f in folder.rglob("*") if f.is_file()), default=folder.stat().st_mtime)
    except OSError:
        return 0.0


def cache_size() -> int:
    """The whole cache's size in bytes."""
    root = user_cache_root()
    return _size(root) if root.exists() else 0


def tidy_cache(now: float | None = None, force: bool = False, keep=()) -> dict:
    """Tidy the cache (see above). Once a day at most unless force. keep: project files in use now,
    whose folders are left alone whatever their age. Returns {"folders": removed, "files": removed,
    "bytes": freed} (zeros when it wasn't time yet)."""
    import time

    out = {"folders": 0, "files": 0, "bytes": 0}
    root = user_cache_root()
    if not root.exists():
        return out
    now = time.time() if now is None else now
    stamp = root / _TIDIED
    try:
        if not force and stamp.exists() and now - stamp.stat().st_mtime < 86400:
            return out
        stamp.write_text("Ridge tidied its cache", encoding="utf-8")
    except OSError as e:
        log.caught(e, "merge.tidy_cache stamp")
        return out
    day = 86400.0
    in_use = set()
    for k in keep:
        try:
            in_use.add(cache_dir(k).resolve())
        except OSError:
            continue
    for folder in root.iterdir():
        if not folder.is_dir() or folder.resolve() in in_use:
            continue
        idle = now - _last_used(folder)
        note = folder / PROJECT_NOTE
        try:
            project = Path(note.read_text(encoding="utf-8").strip()) if note.exists() else None
        except OSError:
            project = None
        gone = project is not None and not project.exists() and idle > GONE_DAYS * day
        unknown = project is None and idle > UNKNOWN_DAYS * day
        if gone or unknown:
            size = _size(folder)
            try:
                shutil.rmtree(folder)
                out["folders"] += 1
                out["bytes"] += size
            except OSError as e:
                log.caught(e, f"tidying the cache: {folder.name}")
            continue
        for pattern, days in [(p, DERIVED_DAYS) for p in DERIVED] + [(p, SNAPSHOT_DAYS) for p in SNAPSHOTS]:
            for f in folder.glob(pattern):
                try:
                    if f.is_file() and now - f.stat().st_mtime > days * day:
                        size = f.stat().st_size
                        f.unlink()
                        out["files"] += 1
                        out["bytes"] += size
                except OSError as e:
                    log.caught(e, f"tidying the cache: {f.name}")
    return out


def temp_path(final: Path) -> Path:
    """A unique temporary name beside `final`, so concurrent writers never share a file.
    Write there, then `Path.replace(final)` (atomic on one volume)."""
    final = Path(final)
    return final.with_name(f"{final.stem}.{uuid.uuid4().hex[:8]}.tmp{final.suffix}")


def take_snapshot(project, path):
    """Record the file as this session loaded it. Each session (each app
    window) keeps its own snapshot, so one app saving never hides its change
    from another."""
    if not getattr(project, "session", None):
        project.session = uuid.uuid4().hex[:8]
    snap = cache_dir(path) / f"{Path(path).name}.{project.session}.base"
    shutil.copyfile(path, snap)
    project.snapshot = snap
    project.base_fp = file_hash(snap)  # the file this session is based on (the others' log names theirs)
    project.base_time = _now_iso()
    project.base_counts = None  # (what Ridge manages, counted for a save's summary when first needed)
    try:  # (0.25: the cache kept tidy, once a day at most; never stopping an open or a save)
        project.cache_tidied = tidy_cache(keep=[path])
    except Exception as e:
        log.caught(e, "tidying the cache")


def _now_iso() -> str:
    import datetime

    return datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds")


def close(project):
    """Remove this session's snapshot, and let go of what the project remembered (0.9.1: its
    registries refer back to it, so a closed project and its model stayed in memory)."""
    team = getattr(project, "team", None)
    if team is not None:
        project.team = None
        try:
            team.leave()
        except Exception as e:  # never stop a close
            log.caught(e, "saying in People that you closed the project")
    snap = getattr(project, "snapshot", None)
    if snap and Path(snap).exists():
        Path(snap).unlink()
    if hasattr(project, "forget"):
        project.forget()


KEPT_WHEN_CLEARING = ("backups", "sources.json", "defaults.json")  # and anything named *.recovery.*


def clear_cache() -> int:
    """Delete Ridge's disposable cache (display meshes and rasters, old merge snapshots), which
    is rebuilt when needed. Returns the bytes freed.

    Not everything in the cache folder is disposable: backups of earlier saves, recovery
    copies of unsaved work and the places source files were last found on this computer are
    kept. (Before 0.8 nothing of that kind lived there, and Clear cache removed the folder whole.)"""
    root = user_cache_root()
    if not root.exists():
        return 0

    def kept(f: Path) -> bool:
        rel = f.relative_to(root).parts
        return any(part in KEPT_WHEN_CLEARING for part in rel) or ".recovery." in f.name

    freed = 0
    for f in sorted(root.rglob("*"), reverse=True):  # files before the folders that hold them
        if f.is_file() and not kept(f):
            freed += f.stat().st_size
            f.unlink()
        elif f.is_dir() and not any(f.iterdir()):
            f.rmdir()
    return freed


def find_ifcmerge() -> list[str]:
    """Command for running ifcmerge (environment, vendored binary, or PATH)."""
    env = os.environ.get("RIDGE_IFCMERGE")
    if env:
        return [env]
    import platform

    exe = ".exe" if os.name == "nt" else ""
    vendored = (
        Path(__file__).parent / "vendor" / f"ifcmerge-{platform.system().lower()}-{platform.machine().lower()}{exe}"
    )
    if vendored.exists():
        if os.name != "nt" and not os.access(vendored, os.X_OK):
            try:  # installing a plugin from a zip drops the executable bit
                vendored.chmod(vendored.stat().st_mode | 0o111)
            except OSError as e:
                log.caught(e, "merge.find_ifcmerge chmod")
        return [str(vendored)]
    found = shutil.which("ifcmerge")
    if found:
        return [found]
    raise FileNotFoundError("ifcmerge not found; set RIDGE_IFCMERGE")


def changed_on_disk(project, path) -> bool:
    """True if the file on disk differs from what this session opened."""
    snap = getattr(project, "snapshot", None)
    return bool(snap) and Path(path).exists() and Path(snap).exists() and file_hash(path) != file_hash(snap)


def check_writable(project) -> None:
    if getattr(project, "read_only", False):
        raise ReadOnly("Opened read-only (someone else has it open): use Edit anyway first, then Save")


def save(project, path=None) -> str:
    """Save with merge. Returns "written" or "merged". Where the two versions changed the same
    thing (0.21), theirs is kept, yours set aside in the project's Conflicts folder and listed
    (project.last_conflicts); raises MergeConflict only when that can't be done."""
    check_writable(project)
    path = Path(path or project.path)
    if project.path is not None and Path(project.path) == path:
        try:  # (0.105.24: the DEM kept with the project, once; never in the way of the Save)
            from . import log, sources

            said = sources.keep_dem(project)
            if said:
                log.note(said)
                project.kept_dem_said = said
        except Exception as e:  # noqa: BLE001
            from . import log

            log.caught(e, "keeping a copy of the DEM with the project")
    before = getattr(project, "base_fp", None)
    if not changed_on_disk(project, path):
        project.save(path)
        take_snapshot(project, path)
        _logged(project, path, "saved", before)
        _said_saved(project, path, "written")
        return "written"

    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "local.ifc"
        merged = Path(tmp) / "merged.ifc"
        project.model.write(str(local))
        base, theirs = Path(project.snapshot), path
        project.terrain_rebuilt_on_merge = False
        if _both_rebuilt_terrain(base, local, theirs):
            # (0.24.1) two rebuilt terrains are never merged: both people's operations are, and the
            # terrain is built again from them
            base, theirs = _copy_without_terrain(base, tmp, "base"), _copy_without_terrain(theirs, tmp, "theirs")
            _copy_without_terrain(local, tmp, None)
            _undo_drape(local, base)
            _undo_drape(theirs, base)  # (theirs is the copy made just above, not their file)
            project.terrain_rebuilt_on_merge = True
        project.last_conflicts = _merge(project, base, local, theirs, merged)
        model = ifcopenshell.open(str(merged))
        joined, clashes = consolidate_psets(model)
        if clashes:
            raise MergeConflict({"status": "conflict", "conflicts": clashes})
        if project.terrain_rebuilt_on_merge:
            _rebuild_terrain(model, path)
        if joined or project.terrain_rebuilt_on_merge:
            model.write(str(merged))
        tmp_target = path.with_name(f".{path.name}.merging")
        try:
            shutil.copyfile(merged, tmp_target)
            if path.exists():
                project.keep_backup(path)
            os.replace(tmp_target, path)  # the project file is never left half written
        finally:
            tmp_target.unlink(missing_ok=True)
    project.model = model
    project.path = path
    project.clear_recovery()
    take_snapshot(project, path)
    _logged(project, path, "saved", before, merged_in=True)
    _said_saved(project, path, "merged with the changes on disk")
    return "merged"


def _said_saved(project, path, how: str) -> None:
    """A line in the diagnostics at every Save (0.105.30, Fen 261223: a latitude that never reached the file, and
    nothing in either app's log to say whether its Save had run): the file, how, and whether it has its latitude."""
    try:
        at = project.latlon_text()
        log.note(f"Saved {Path(path).name} ({how}); latitude and longitude: {at or 'not in the file yet'}")
    except Exception as e:  # noqa: BLE001 (never in the way of a save)
        log.caught(e, "noting the save in the diagnostics")


# ---------- two rebuilt terrains (0.24.1) ----------
#
# The terrain a Refresh builds is derived data (CONTRIBUTING rule 4: the DEM and the operations
# are the truth), but it is stored in the shared file. When two people each change the grading
# and refresh, their two terrains differ entity by entity: on Fen's Site B project the second
# person could not save at all ("0 conflicting change(s)"), and on small projects the tiles were
# reported as conflicts no designer could settle, with one person's grading missing from the
# ground. So such a terrain is never merged. It is taken out of all three versions, what people
# authored is merged as ever, and the terrain is built again from the merged operations.


def _built_terrain(path) -> set:
    """What identifies the terrain Refresh built in the IFC at path: each such tile (status NEW)
    with the entity holding its shape. The same set in two versions means the same terrain."""
    from . import terrain
    from .project import RidgeProject

    p = RidgeProject(ifcopenshell.open(str(path)))
    try:
        return {(t.GlobalId, t.Representation.id() if t.Representation else 0) for t in terrain.surfaces(p, "NEW")}
    finally:
        p.release()


def _both_rebuilt_terrain(base: Path, local: Path, theirs: Path) -> bool:
    """Whether both versions rebuilt terrain since the version they share."""
    try:
        was = _built_terrain(base)
        return _built_terrain(local) != was and _built_terrain(theirs) != was
    except Exception as e:  # (a file this can't read: merged the plain way, which says what is wrong)
        from . import log

        log.caught(e, "looking for terrain rebuilt on both sides")
        return False


def _copy_without_terrain(src: Path, tmp, name: str | None) -> Path:
    """The IFC at src with the terrain Refresh built taken out (the tiles with status NEW, and
    each state's fingerprint, so that it is all built again), written to tmp/<name>.ifc, or over
    src itself when name is None. The survey's own tiles stay."""
    from . import states, terrain
    from .project import RidgeProject

    out = Path(tmp) / f"{name}.ifc" if name else Path(src)
    p = RidgeProject(ifcopenshell.open(str(src)))
    try:
        for tile in list(terrain.surfaces(p, "NEW")):
            ifcopenshell.api.run("root.remove_product", p.model, product=tile)
        reg = states.StateRegistry.of(p)
        for st in states.states(p):
            if reg.signature(st["id"]):
                reg.set_signature(st["id"], "")
        p.model.write(str(out))
    finally:
        p.release()
    return out


def _undo_drape(local: Path, base: Path) -> int:
    """In the IFC at local, put back at its old height everything that only moved up or down since
    base (same place in plan, nothing else about it changed): a Refresh re-drapes plants and
    objects onto the terrain it built, so two rebuilt terrains also mean the same plants "moved" in
    both versions, which the merge would report as conflicts in their positions. Their heights are
    derived; they are set again when the terrain is rebuilt. Returns how many were put back."""
    import ifcopenshell.util.placement as up

    mine, was = ifcopenshell.open(str(local)), ifcopenshell.open(str(base))
    back = []
    for old in was.by_type("IfcProduct"):
        if old.ObjectPlacement is None:
            continue
        try:
            el = mine.by_id(old.id())
        except RuntimeError:
            continue
        if el.is_a() != old.is_a() or el.ObjectPlacement is None or getattr(el, "GlobalId", 0) != old.GlobalId:
            continue
        a, b = up.get_local_placement(el.ObjectPlacement), up.get_local_placement(old.ObjectPlacement)
        if abs(a[2][3] - b[2][3]) < 1e-9 or abs(a[0][3] - b[0][3]) > 1e-6 or abs(a[1][3] - b[1][3]) > 1e-6:
            continue  # (not moved in height, or moved in plan: a real edit, left alone)
        same = all(
            x == y or (hasattr(x, "id") and hasattr(y, "id") and x.id() == y.id())
            for n, (x, y) in enumerate(zip(el, old))
            if el.attribute_name(n) not in ("ObjectPlacement", "Representation", "OwnerHistory")
        )
        if same:
            back.append(old.id())
    if back:
        copy_entities(mine, was, back, shared_below=was.get_max_id())
        mine.write(str(local))
    return len(back)


def _rebuild_terrain(model, path) -> None:
    """Build the merged model's terrain again from its (merged) operations, plants back on it."""
    from . import phases, regrade
    from .project import RidgeProject
    from .refresh import refresh

    p = RidgeProject(model, path)  # (its DEM is found from the project's place, as ever)
    try:
        regrade.regrade(p)  # every phase, every state: all of it is out of date
        for ph in phases.phases(p):  # plants and objects back on the ground, hardscape and alignments again
            refresh(p, sid=phases.base_of(p, ph["id"]))
    finally:
        p._model = None  # (let go of the wrapper, not of the model: the caller carries on with it)


# ---------- merging, conflicts kept apart (0.21, Fen 261202: "flag in the moment and also have a list") ----------

_BOTH = re.compile(r"entity #(\d+) attribute \[(\d+)\] conflict")
_GONE = re.compile(r"(\S+) deleted entity #(\d+) modified in (\S+)")


def _run_ifcmerge(base, local, theirs, merged):
    try:
        cmd = find_ifcmerge() + [str(base), str(local), str(theirs), str(merged)]
        return subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:  # missing (FileNotFoundError), not executable, blocked by the system
        raise MergeUnavailable(str(e)) from e


def _merge(project, base: Path, local: Path, theirs: Path, merged: Path) -> list[dict]:
    """ifcmerge base + local + theirs into merged. Where both changed the same thing, theirs is
    kept: yours is put back as it was (so the merge can go on), and your whole version is set
    aside in Conflicts first. Returns the conflicts ([] when none)."""
    found, aside, base_max = [], None, None
    for _try in range(6):
        run = _run_ifcmerge(base, local, theirs, merged)
        if run.returncode == 0 and merged.exists():
            if aside is not None:
                _write_conflicts(project, aside, found, theirs, base_max)
            return found
        text = (run.stderr or "") + "\n" + (run.stdout or "")
        both = [(int(i), int(a)) for i, a in _BOTH.findall(text)]
        gone = [(Path(w).name, int(i)) for w, i, _o in _GONE.findall(text)]
        if not both and not gone:
            try:
                report = json.loads(run.stdout or run.stderr)
            except json.JSONDecodeError:
                report = {"status": "failed", "message": text.strip(), "conflicts": []}
            raise MergeConflict(report)
        base_m = ifcopenshell.open(str(base))
        if aside is None:
            aside = _set_aside(project, local)
            base_max = base_m.get_max_id()
        rows = [(i, a, "both") for i, a in both]
        rows += [(i, None, "they removed" if w == Path(theirs).name else "you removed") for w, i in gone]
        local_m = ifcopenshell.open(str(local))
        copy_entities(local_m, base_m, sorted({i for i, _a, _k in rows}))
        local_m.write(str(local))
        found += [describe_conflict(base_m, i, a, k) for i, a, k in rows]
    if aside is not None:
        _write_conflicts(project, aside, found, theirs, base_max)
    raise MergeConflict({"status": "conflict", "message": "the two versions couldn't be combined",
                         "conflicts": found})  # fmt: skip


def _set_aside(project, local: Path) -> Path:
    """Your whole version, copied into the project's Conflicts folder before anything is put back."""
    from . import team as team_mod

    t = getattr(project, "team", None)
    who = t.name if t is not None else team_mod.my_name()
    import time

    stamp = time.strftime("%Y-%m-%d %H.%M.%S")
    d = team_mod.folder(project.path, team_mod.CONFLICTS) / f"{stamp} {team_mod._safe(who)}"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(local, d / "mine.ifc")
    return d


def _write_conflicts(project, aside: Path, found: list, theirs: Path, base_max=None) -> None:
    t = getattr(project, "team", None)
    other = "someone"
    if t is not None:
        fp = file_hash(theirs) if Path(theirs).exists() else ""
        hit = [e for e in t.saves_since("", None) if e.get("fingerprint") == fp]
        other = hit[-1]["name"] if hit else other
    for k, c in enumerate(found):
        c.update(id=f"{aside.name}/{k}", other=other, resolved="")
    (aside / "conflicts.json").write_text(json.dumps({"when": _now_iso(), "other": other, "base_max": base_max,
                                                      "conflicts": found}, indent=1), encoding="utf-8")  # fmt: skip
    if t is not None:
        t.note("conflict", f"{len(found)} kept as {other} had them; yours set aside", folder=aside.name)


def describe_conflict(model, ident: int, attr: int | None, how: str) -> dict:
    """A conflict in plain words: which element, what about it, what happened."""
    try:
        e = model.by_id(ident)
    except RuntimeError:
        e = None
    owner = _owner(model, e) if e is not None else None
    what = "it"
    if e is not None:
        cls = e.is_a()
        if cls in ("IfcCartesianPoint", "IfcLocalPlacement", "IfcAxis2Placement3D", "IfcDirection"):
            what = "its position"
        elif cls == "IfcPropertySingleValue":
            what = f"its {e.Name}"
        elif e.is_a("IfcPropertySet"):
            what = f"its {e.Name} properties"
        elif e.is_a("IfcRoot") and attr is not None:
            try:  # (ifcmerge counts attributes from 1)
                a = e.attribute_name(attr - 1)
            except Exception:
                a = ""
            plain = {"ObjectPlacement": "its position", "Representation": "its shape", "Name": "its name",
                     "Description": "its description", "ObjectType": "its type"}  # fmt: skip
            what = plain.get(a, f"its {a.lower()}" if a else "it")
        elif cls.startswith("Ifc") and ("Point" in cls or "Curve" in cls or "Face" in cls or "Representation" in cls):
            what = "its shape"
    name = (getattr(owner, "Name", None) or (owner.is_a()[3:] if owner is not None else "")) if owner else "something"
    text = {"both": f"{name}: you and they both changed {what}",
            "they removed": f"{name}: they removed it; you changed {what}",
            "you removed": f"{name}: you removed it; they changed {what}"}[how]  # fmt: skip
    return {"entity": ident, "attribute": attr, "how": how, "element": getattr(owner, "GlobalId", ""),
            "name": name, "what": what, "text": text}  # fmt: skip


def _owner(model, e, depth: int = 8):
    """The element (product, type, phase, state …) an entity belongs to."""
    seen, frontier = {e.id()}, [e]
    for _ in range(depth):
        nxt = []
        for x in frontier:
            if x.is_a("IfcRoot") and not x.is_a("IfcRelationship"):
                return x
            if x.is_a("IfcRelDefinesByProperties") or x.is_a("IfcRelAssociates"):
                objs = getattr(x, "RelatedObjects", None) or ()
                if objs:
                    return objs[0]
            for y in model.get_inverse(x):
                if y.id() not in seen:
                    seen.add(y.id())
                    nxt.append(y)
        frontier = nxt
        if not frontier:
            break
    return None


def copy_entities(target, source, ids, shared_below: int | None = None) -> int:
    """Entities `ids` of source written into target with the same ids: their attributes as in
    source; made anew (with their ids) where target lacks them, and so is anything they refer to
    that target lacks. Used to put yours back as it was (from the snapshot) and for Use mine.
    shared_below: only ids up to it mean the same thing in both files (the base's); anything newer
    that source refers to is made anew in target (two files' new entities can share an id)."""
    from . import pset_cache

    pset_cache.forget(target)  # (entities are rewritten by hand here: nothing remembered of them holds)
    want = set(int(i) for i in ids)
    done: dict = {}

    def bring(e):
        i = e.id()
        if i == 0:  # a plain value (IfcLabel …): made in target as it is
            return target.create_entity(e.is_a(), e.wrappedValue)
        if i in done:
            return done[i]
        shared = shared_below is None or i <= shared_below or i in want
        t = None
        if shared:
            try:
                t = target.by_id(i)
                if t.is_a() != e.is_a():
                    t = None
            except RuntimeError:
                t = None
        made = t is None
        if made:
            try:
                t = target.create_entity(e.is_a(), id=i) if shared else target.create_entity(e.is_a())
            except Exception:
                t = target.create_entity(e.is_a())
        done[i] = t
        if made or i in want:
            for k in range(len(e)):
                try:
                    t[k] = conv(e[k])
                except Exception as err:  # (a derived attribute: left)
                    log.caught(err, f"copying #{i}'s attribute {k}")
        return t

    def conv(v):
        if isinstance(v, ifcopenshell.entity_instance):
            return bring(v)
        if isinstance(v, (tuple, list)):
            return tuple(conv(x) for x in v)
        return v

    n = 0
    for i in sorted(want):
        try:
            bring(source.by_id(i))
            n += 1
        except RuntimeError:  # (not in source: nothing to copy)
            continue
    return n


def conflicts(project) -> list[dict]:
    """Every conflict in the project's Conflicts folder not yet settled, newest first."""
    from . import team as team_mod

    if not getattr(project, "path", None):
        return []
    d = team_mod.folder(project.path, team_mod.CONFLICTS, make=False)
    out = []
    for f in sorted(d.glob("*/conflicts.json"), reverse=True) if d.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c in data.get("conflicts", []):
            if not c.get("resolved"):
                out.append({**c, "when": data.get("when", ""), "other": data.get("other", "someone")})
    return out


def settle(project, cid: str, use_mine: bool) -> str:
    """A conflict settled: Use mine (your version of that thing put back, from what was set
    aside) or Keep theirs (it stays as it is). Returns what was done, in words."""
    from . import team as team_mod

    folder_name, _, k = cid.partition("/")
    d = team_mod.folder(project.path, team_mod.CONFLICTS, make=False) / folder_name
    f = d / "conflicts.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    c = data["conflicts"][int(k)]
    if use_mine:
        check_writable(project)
        mine = ifcopenshell.open(str(d / "mine.ifc"))
        try:
            gone_mine = mine.by_id(int(c["entity"])) is None
        except RuntimeError:
            gone_mine = True
        if gone_mine:  # you had removed it: removed here too
            try:
                el = project.model.by_id(int(c["entity"]))
                from ifcopenshell.util.element import remove_deep2

                remove_deep2(project.model, el)
            except RuntimeError:
                pass
        else:
            copy_entities(project.model, mine, [int(c["entity"])], shared_below=data.get("base_max"))
        project.forget()
    c["resolved"] = "mine" if use_mine else "theirs"
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")
    t = getattr(project, "team", None)
    said = f"{c['name']}: {'yours' if use_mine else 'theirs'} kept"
    if t is not None:
        t.note("conflict settled", said)
    return said


# ---------- the log of who did what (0.21) ----------


def _logged(project, path, event, before_fp, merged_in=False) -> None:
    t = getattr(project, "team", None)
    if t is None:
        return
    try:
        from . import team as team_mod

        after = team_mod.counts(project)
        was = getattr(project, "open_counts", None) or {}
        project.open_counts = after
        t.note(event, team_mod.summary(was, after), fingerprint=getattr(project, "base_fp", None),
               based_on=before_fp, merged=merged_in)  # fmt: skip
    except Exception as e:  # never stop a save for the log
        log.caught(e, "noting the save in People")


def join(project, path) -> None:
    """This app joins the people working on the IFC (at open): opened read-only when someone
    else has it open (Fen 261202), said in the status line."""
    from . import team as team_mod

    try:  # 0.33.1: "Site Ridge" is "Ridge Files"; the IFC's paths into it follow
        if team_mod.move_folder(project):
            project.moved_folder = True  # (the IFC changed: saved at the next save)
    except Exception as e:  # never silently, never in the way of opening
        log.caught(e, "renaming the project's folder to “Ridge Files”")
    try:
        t = team_mod.Team(path, getattr(project, "session", None))
    except OSError as e:  # (a folder Ridge can't write in: working alone, said)
        log.caught(e, "joining the project's People folder")
        project.team = None
        return
    project.team = t
    others = t.here()
    # read-only when another person has it open (your own other app merges at save as before)
    project.read_only = any(o.get("name") != t.name for o in others)
    t.read_only = project.read_only
    try:
        project.open_counts = team_mod.counts(project)
    except Exception as e:
        log.caught(e, "counting at open")
        project.open_counts = {}
    t.note("opened", ("read-only: " if project.read_only else "also open: ")
           + "; ".join(team_mod.describe(o) for o in others) if others else "")  # fmt: skip


def edit_anyway(project) -> None:
    project.read_only = False
    t = getattr(project, "team", None)
    if t is not None:
        t.read_only = False
        t.note("edit anyway", "opened read-only, then chose to edit")


def get_their_changes(project, source=None) -> dict:
    """Their saved version merged into what's open (yours kept, not saved until you Save): the
    file on disk, or source (a Drive copy). Returns {"conflicts": [...], "from": name}."""
    path = Path(project.path)
    source = Path(source) if source else path
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "local.ifc"
        merged = Path(tmp) / "merged.ifc"
        project.model.write(str(local))
        found = _merge(project, Path(project.snapshot), local, source, merged)
        model = ifcopenshell.open(str(merged))
        consolidate_psets(model)
    project.model = model
    project.last_conflicts = found
    if source == path:  # based on their file now: the next Save merges only what's changed since
        take_snapshot(project, path)
    t = getattr(project, "team", None)
    if t is not None:
        t.note("got their changes", f"from {source.name}" + (f"; {len(found)} conflicts" if found else ""))
    return {"conflicts": found, "from": source.name}


def overwrite(project, path=None) -> str:
    """Keep mine: save this session's version over a file that changed on disk. The version on
    disk is kept first as a backup (Settings › backups), so nothing is lost. Returns its path."""
    check_writable(project)
    path = Path(path or project.path)
    before = getattr(project, "base_fp", None)
    project.save(path)  # keeps the version it replaces as a backup
    take_snapshot(project, path)
    _logged(project, path, "saved", before)
    _said_saved(project, path, "over the version on disk, kept as a backup")
    project.clear_recovery()
    return str(project.backups()[0]) if project.backups() else ""


def consolidate_psets(model, prefix: str = "Ridge_") -> tuple[int, list[dict]]:
    """After a merge: join property sets of the same name on the same element.

    When two people each give an element its first property set of some name (say, each
    hides the same tree in their own iteration: two new Ridge_StateOverrides), the merge
    rightly keeps both, but readers look a set up by name and would see only one. Sets whose
    properties don't clash are joined into one. The same property with two different values
    is a real conflict. Returns (sets joined, conflicts)."""
    by_owner: dict = {}
    for rel in model.by_type("IfcRelDefinesByProperties"):
        pset = rel.RelatingPropertyDefinition
        if not pset.is_a("IfcPropertySet") or not (pset.Name or "").startswith(prefix):
            continue
        if len(rel.RelatedObjects) != 1:
            continue
        by_owner.setdefault((rel.RelatedObjects[0].id(), pset.Name), []).append((pset, rel))
    joined, clashes = 0, []
    for (owner_id, name), found in by_owner.items():
        if len(found) < 2:
            continue
        found.sort(key=lambda pr: pr[0].id())
        keep = found[0][0]
        props = {p.Name: p for p in keep.HasProperties}
        for pset, rel in found[1:]:
            extra = []
            for p in pset.HasProperties:
                mine = props.get(p.Name)
                if mine is None:
                    props[p.Name] = p
                    extra.append(p)
                elif getattr(mine, "NominalValue", None) != getattr(p, "NominalValue", None):
                    owner = model.by_id(owner_id)
                    clashes.append(
                        {
                            "entity": getattr(owner, "GlobalId", str(owner_id)),
                            "name": getattr(owner, "Name", None),
                            "attribute": f"{name}.{p.Name}",
                            "message": f"{name}.{p.Name} was changed in both versions",
                        }
                    )
            if clashes:
                continue
            keep.HasProperties = list(keep.HasProperties) + extra
            model.remove(rel)
            model.remove(pset)
            joined += 1
    return joined, clashes


def open_project(path):
    """Open a project and take this session's base snapshot for merging."""
    from .project import RidgeProject

    p = RidgeProject.open(path)
    take_snapshot(p, path)
    join(p, path)
    return p
