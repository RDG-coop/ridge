"""Source files: finding the DEM and point clouds a project refers to.

Surveys are large and stay in their own files; the IFC only refers to them. The reference
that travels with the IFC is a **path relative to the IFC**, the **file name** and a
**fingerprint** of the content: nothing about any one computer. (Before 0.8 the IFC also
held the full path on the computer that made it, which included the user's account name.)

A source is looked for, in order:

1. at its relative path;
2. beside the IFC, by name;
3. where it was last found **on this computer** (remembered in the Ridge cache, never in
   the IFC);
4. anywhere in the project folder (the IFC's folder and below), by name.

Every candidate is checked against the fingerprint, so a different file that happens to
have the same name is never used. When the file is found somewhere other than its relative
path, that place is remembered for this computer. If it is found nowhere, the app says so
and offers **Locate…** (relocate() below); nothing falls back silently.

``collect()`` copies every source into a ``Sources`` folder beside the IFC and points the
references there, so the project folder can be moved or handed over whole.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import log
from .pset_cache import cached_pset
from .util import from_rel, portable_rel

COLLECT_FOLDER = "Sources"
SEARCH_DEPTH = 4  # folders below the IFC's own that are searched by name
SEARCH_LIMIT = 20000  # directory entries looked at before the search gives up
NOT_FOUND_FOR = 10.0  # seconds a "not found" is trusted before looking again


@dataclass
class Source:
    """One referenced file: where its reference lives in the IFC and how to check a candidate."""

    key: str  # stable id on this project ("dem", or a point cloud's GlobalId)
    label: str  # for people: "DEM", "Point cloud: Barn scan"
    owner: object  # the IFC entity carrying the property set
    pset: str  # "Ridge_Survey" or "Ridge_PointCloud"
    check: object  # fn(path) -> bool: is this the same content the IFC refers to?

    @property
    def ref(self) -> dict:
        return cached_pset(self.owner, self.pset) or {}

    @property
    def name(self) -> str:
        return self.ref.get("FileName") or ""


def all_sources(project) -> list[Source]:
    """Every file the project refers to."""
    from . import pointclouds, survey

    out = []
    ref = survey.reference(project)
    if ref and ref.get("FileName"):
        want = ref.get("SHA256")
        # want=want: bound now. (Without it the DEM's check compared against whatever `want` meant
        # after the loop below, a point cloud's fingerprint, and the DEM was never "found" in a
        # project that also had a point cloud. Caught by the Site C rebuild check.)
        check = lambda p, want=want: survey.sha256(p) == want  # noqa: E731
        out.append(Source("dem", "DEM", project.ifc_project, "Ridge_Survey", check))
    for el in pointclouds.point_clouds(project):
        want = (cached_pset(el, "Ridge_PointCloud") or {}).get("Fingerprint")
        out.append(
            Source(
                el.GlobalId,
                f"Point cloud: {el.Name}",
                el,
                "Ridge_PointCloud",
                lambda p, want=want: pointclouds.fingerprint(p) == want,
            )
        )
    return out


def dem_source(project) -> Source | None:
    return next((s for s in all_sources(project) if s.key == "dem"), None) if _has_dem(project) else None


def _has_dem(project) -> bool:
    from . import survey

    return bool((survey.reference(project) or {}).get("FileName"))


# ---------- what this computer remembers (in the Ridge cache) ----------


def _memory_file(project) -> Path | None:
    if project.path is None:
        return None
    from .merge import cache_dir

    return cache_dir(project.path) / "sources.json"


def _memory(project) -> dict:
    f = _memory_file(project)
    if f is None or not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError as e:
        log.caught(e, "reading where source files were last found on this computer")
        return {}


def remember(project, key: str, path) -> None:
    """Remember, for this computer only, where a source file is."""
    f = _memory_file(project)
    if f is None:
        return
    mem = _memory(project)
    if mem.get(key) != str(path):
        mem[key] = str(path)
        f.write_text(json.dumps(mem, indent=1), encoding="utf-8")


# ---------- finding ----------


def _folder(project) -> Path | None:
    return Path(project.path).resolve().parent if project.path is not None else None


def _search(folder: Path, name: str):
    """Files called name in folder and up to SEARCH_DEPTH folders below it (hidden folders skipped)."""
    want, seen = name.lower(), 0
    base_depth = len(folder.parts)
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__MACOSX"]
        if len(Path(root).parts) - base_depth >= SEARCH_DEPTH:
            dirs[:] = []
        seen += len(dirs) + len(files)
        for f in files:
            if f.lower() == want:
                yield Path(root) / f
        if seen > SEARCH_LIMIT:
            log.note(f"Stopped looking for {name} under {folder}: the folder is very large. Use Locate…", "WARNING")
            return


def find(project, source: Source) -> Path | None:
    """Where a source file is on this computer, or None. The answer is remembered for the
    session while the file stays as it is (its size and time), so asking again costs nothing."""
    cached = project.recall(f"source:{source.key}")
    if cached is not None:
        path, stamp = cached
        if path is None:  # looked for and not found a moment ago: panels ask on every redraw
            if time.monotonic() - stamp < NOT_FOUND_FOR:
                return None
        elif _stamp(path) == stamp:
            return path
    ref, folder = source.ref, _folder(project)
    candidates: list[tuple[Path, bool]] = []  # (path, is it the relative path?)
    if folder is not None and ref.get("RelativePath"):
        candidates.append((from_rel(folder, ref["RelativePath"]), True))  # (0.105.37: either kind of slash)
    if folder is not None and source.name:
        candidates.append((folder / source.name, False))
    remembered = _memory(project).get(source.key)
    if remembered:
        candidates.append((Path(remembered), False))
    if ref.get("Path"):  # a file from before 0.8 not yet upgraded
        candidates.append((Path(ref["Path"]), False))
    tried = set()

    def good(p: Path) -> bool:
        p = Path(p)
        if str(p) in tried or not p.is_file():
            return False
        tried.add(str(p))
        return bool(source.check(p))

    found = next(((p, rel) for p, rel in candidates if good(p)), None)
    if found is None and folder is not None and source.name:
        found = next(((p, False) for p in _search(folder, source.name) if good(p)), None)
    if found is None:
        project.keep(f"source:{source.key}", (None, time.monotonic()))
        return None
    path, at_relative_path = found
    if not at_relative_path:
        remember(project, source.key, path)
    project.keep(f"source:{source.key}", (path, _stamp(path)))
    return path


def _stamp(path):
    try:
        st = Path(path).stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def missing(project) -> list[Source]:
    """The sources that can't be found on this computer."""
    return [s for s in all_sources(project) if find(project, s) is None]


# ---------- pointing a reference somewhere else ----------


def _relative(project, path: Path) -> str:
    folder = _folder(project)
    if folder is None:
        return ""
    try:
        return portable_rel(Path(path).resolve(), folder)
    except ValueError:  # another drive on Windows: no relative path exists
        return ""


def _point_at(project, source: Source, path: Path) -> None:
    """Make the IFC's reference lead to path (relative to the IFC when it can be)."""
    rel = _relative(project, path)
    project.set_pset(source.owner, source.pset, {"RelativePath": rel, "FileName": Path(path).name, "Path": None})
    for assoc in getattr(source.owner, "HasAssociations", None) or []:
        if assoc.is_a("IfcRelAssociatesDocument") and assoc.RelatingDocument.is_a("IfcDocumentReference"):
            doc = assoc.RelatingDocument
            if doc.Name in (source.name, Path(path).name) or len(source.owner.HasAssociations) == 1:
                doc.Location, doc.Name = rel or Path(path).name, Path(path).name
    remember(project, source.key, path)
    project.forget(f"source:{source.key}")


def save_as(project, path) -> Path:
    """Write the project to a new IFC file (Save as), so its DEM and point clouds are still
    found from there: each one found now is pointed at from the new file's folder. Files
    that can't be found now keep the reference they had (and are reported, as always, by
    dem_status and missing). Returns the new path; the project carries on from it."""
    path = Path(path).resolve()
    found = {s.key: find(project, s) for s in all_sources(project)}
    project.path = path  # relative paths are worked out from the new folder from here on
    for s in all_sources(project):
        if found.get(s.key) is not None:
            _point_at(project, s, found[s.key])
    from . import merge

    project.save(path)
    merge.take_snapshot(project, path)
    return path


def trouble(project, source: Source) -> tuple:
    """Why a source file can't be used here (0.105.23, Fen 261222: "nothing should have happened to the DEM. And its
    not clear where I reconnect it"): ("", path) found; ("changed", path) a file of its name is where the project
    expects it but its content is not what the project was built from (another program wrote into it, or it is
    another file); ("missing", None) no file of its name is there."""
    if find(project, source) is not None:
        return "", find(project, source)
    ref, folder = source.ref, _folder(project)
    places = []
    if folder is not None and ref.get("RelativePath"):
        places.append(from_rel(folder, ref["RelativePath"]))
    if folder is not None and source.name:
        places.append(folder / source.name)
    if _memory(project).get(source.key):
        places.append(Path(_memory(project)[source.key]))
    there = next((p for p in places if p.is_file()), None)
    return ("changed", there) if there is not None else ("missing", None)


def accept_changed(project, source: Source, path) -> str:
    """Use a file whose content differs from what the project was built from (the person's own choice): for a DEM,
    only when its grid is the one the project expects (its size and its place), where that can be read here; its
    fingerprint is then taken anew. Returns what to say. Raises ValueError, in words, when the grid differs."""
    from . import survey

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not a file")
    checked = "its grid could not be read here, so it was not compared"
    if source.key == "dem":
        try:
            try:
                reader = survey.DemReader(path)
            except ImportError:
                raise
            except Exception as e:  # noqa: BLE001 (whatever the reader says of a file it can't open)
                raise ValueError(f"{path.name} can't be read as a DEM here ({e}). Choose the original file") from e
            want = json.loads(source.ref.get("GeoTransform") or "null")
            if want and not all(abs(a - b) < 1e-6 for a, b in zip(reader.geotransform, want, strict=False)):
                raise ValueError(
                    f"{path.name} is not laid out as the DEM this project was built from (its corner or its cell "
                    "size differs): it is another survey. Choose the original file"
                )
            checked = "its grid is the one the project expects"
        except ImportError:  # (no GDAL or rasterio here, as in Blender)
            pass
    project.set_pset(source.owner, source.pset, {"SHA256": survey.sha256(path)})
    _point_at(project, source, path)
    return f"{path.name} is the project's {source.label} from now on ({checked}). Refresh to rebuild the terrain"


class ContentDiffers(ValueError):
    """The file pointed at is not the one the project was built from (its content differs): the person may take it
    anyway (`relocate(anyway=True)`)."""


def relocate(project, source: Source, path, anyway: bool = False) -> Path:
    """The person pointed at the file (Locate…). Refused, in plain words, if it isn't the same
    content the project was built from: a different DEM would silently change the terrain. anyway (0.105.23, Fen
    261222: Ridge Points run again made the same ground as a new file, under another name, and Locate DEM refused
    it: "Seems like this is something we need to resolve"): taken on the person's word (`accept_changed`: a DEM's
    grid compared with the project's where it can be read)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not a file")
    if not source.check(path):
        if anyway:
            accept_changed(project, source, path)
            return path
        raise ContentDiffers(
            f"{path.name} is not the file this project was built from as its {source.label} (its content is "
            "different: another file, or the same survey made again). If it is the same ground, it can be used "
            "anyway."
        )
    _point_at(project, source, path)
    return path


def collect(project, folder_name: str = COLLECT_FOLDER) -> dict:
    """Copy every source file into a folder beside the IFC and point the references there.
    Returns {"copied": [names], "already": [names], "missing": [labels]}. The originals are
    left where they are."""
    base = _folder(project)
    if base is None:
        raise ValueError("Save the project first: its source files are collected beside it")
    from . import team

    # (0.21: in the project's own folder beside the IFC, "Site Ridge/Sources")
    own = folder_name == COLLECT_FOLDER
    target = team.folder(project.path, team.SOURCES, make=False) if own else base / folder_name
    report = {"copied": [], "already": [], "missing": []}
    for source in all_sources(project):
        path = find(project, source)
        if path is None:
            report["missing"].append(source.label)
            continue
        dest = target / path.name
        if dest.resolve() == Path(path).resolve():
            report["already"].append(path.name)
        else:
            target.mkdir(parents=True, exist_ok=True)
            if not (dest.exists() and source.check(dest)):
                shutil.copy2(path, dest)
            report["copied"].append(path.name)
        _point_at(project, source, dest)
    return report


KEEP_MAX = 2 * 1024**3  # bytes: a DEM larger than this is not copied by itself (said; Collect files copies it)


def keep_dem(project) -> str:
    """The project's DEM kept with the project (0.105.24, Fen 261222, whose DEM was Ridge Points' own output, deleted
    and made again: "since the DEM is so central, should a copy be stored in the Ridge Files folder?"; "Agree to
    make that default"): copied once into Ridge Files › Sources beside the IFC, and the project pointed at the
    copy, at a Save. The original stays where it is. Returns what to say ("" when there was nothing to do: no DEM
    here, already there, or the project not saved yet). Point clouds are not copied (Collect files does)."""
    from . import team

    source = dem_source(project)
    if source is None or project.path is None:
        return ""
    path = find(project, source)
    if path is None:
        return ""
    target = team.folder(project.path, team.SOURCES, make=False)
    if Path(path).resolve().parent == target.resolve():
        return ""
    if Path(path).stat().st_size > KEEP_MAX:
        return (f"The DEM ({Path(path).name}) is over 2 GB and was not copied into the project's folder: Collect "
                "files (Advanced, Terrain) does it")  # fmt: skip
    dest = target / Path(path).name
    target.mkdir(parents=True, exist_ok=True)
    if not (dest.exists() and source.check(dest)):
        shutil.copy2(path, dest)
    _point_at(project, source, dest)
    return f"The DEM is now kept with the project: a copy of {dest.name} in {team.FOLDER} › {team.SOURCES}"


def dem_status(project, date: str = "") -> tuple[str, bool]:
    """(the panel's line about the DEM, whether it is missing on this computer)."""
    source = dem_source(project)
    if source is None:
        return "This project has no DEM reference.", False
    line = f"DEM: {source.name} ({date or 'undated'})"
    # (0.105.24, Fen 261222: "is there a way to relocated the missing DEM? That shows me what the old file name
    # was"): the folder it is expected in, beside the project's file
    rel = str(source.ref.get("RelativePath") or "").replace("\\", "/")
    where = rel.rsplit("/", 1)[0] if "/" in rel else ""
    if where:
        line += f", in “{where}” beside the project"
    why, _path = trouble(project, source)
    if not why:
        return line, False
    if why == "changed":  # (0.105.23: which of the two it is, said)
        return (
            line + " is there, but its content is not what this project was built from (another program may have "
            "written into it). Terrain can't be rebuilt until it is settled: Use this DEM anyway, or Locate DEM… "
            "to point Ridge at the original."
        ), True
    return (
        line + " isn't where the project expects it on this computer and wasn't found in the project folder. "
        "Terrain can't be rebuilt until it is: use Locate DEM… to point Ridge at the file."
    ), True


class SourceMissing(RuntimeError):
    """A source file the work needs isn't on this computer (the message says what to do)."""

    said = True  # (0.105.23: shown as its words, `log.said`)


def require_dem(project) -> None:
    """Refuse, in plain words, to rebuild terrain when the project's DEM can't be found here.

    Until 0.8.0 a rebuild carried on from the simplified copy of the survey kept in the IFC.
    That copy is within tolerance of the survey for looking at, but it is not the survey:
    rebuilt from it, RDG's Site C project reported 19 yd3 of cut where the DEM gives 257,
    and replaced every full-accuracy tile. The DEM is the terrain truth (rule 4), so a
    rebuild waits for it. Projects with no DEM reference (their IFC tiles are the survey, at
    full resolution) are not affected, nor is opening, viewing, editing or saving."""
    source = dem_source(project)
    if source is None or find(project, source) is not None:
        return
    if trouble(project, source)[0] == "changed":  # (0.105.23)
        raise SourceMissing(
            f"The terrain can't be rebuilt: the project's DEM ({source.name}) is there, but its content is not what "
            "this project was built from (another program may have written into it, or it is another file). Nothing "
            "was changed. In Geo › Terrain › Advanced (Terrain): Use this DEM anyway, or Locate DEM… to point Ridge "
            "at the original; then Refresh."
        )
    raise SourceMissing(
        f"The terrain can't be rebuilt: the project's DEM ({source.name}) isn't where the project expects it "
        "on this computer and wasn't found in the project folder (or it is a different file with the same "
        "name). Nothing was changed. Use Locate DEM… in Geo › Terrain › Advanced (Terrain) to point Ridge at it, "
        "then Refresh."
    )


def status_text(project) -> list[str]:
    """One plain line per source file for the panel: found, or not found and what to do."""
    lines = []
    for source in all_sources(project):
        path = find(project, source)
        if path is not None:
            lines.append(f"{source.label}: {source.name}")
        else:
            lines.append(
                f"{source.label}: {source.name} isn't on this computer where the project expects it, and "
                "wasn't found in the project folder. Use Locate… to point Ridge at it."
            )
    return lines


def upgrade(project) -> int:
    """Format 1 -> 2: take the full paths out of the IFC. Each is remembered for this computer
    first (so nothing breaks where the file already is), and the standard document reference
    is given the relative path or the bare file name. Returns how many references were cleaned."""
    n = 0
    for source in all_sources(project):
        full = source.ref.get("Path")
        if not full:
            continue
        if Path(full).is_file():
            remember(project, source.key, full)
        project.set_pset(source.owner, source.pset, {"Path": None})
        for assoc in getattr(source.owner, "HasAssociations", None) or []:
            if assoc.is_a("IfcRelAssociatesDocument") and assoc.RelatingDocument.is_a("IfcDocumentReference"):
                doc = assoc.RelatingDocument
                if doc.Location and os.path.isabs(doc.Location):
                    doc.Location = source.ref.get("RelativePath") or source.name
        n += 1
    return n
