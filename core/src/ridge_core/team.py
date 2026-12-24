"""Working together on one project (0.21, Fen 261202): who has it open, what each person did, and
the project's own folder.

**The project folder.** Beside "Site.ifc", one folder "Ridge Files" ("Site Ridge" until 0.33.1, Fen 261206:
"rather than calling the folder by the filename plus ridge ... just called it Ridge Files") holds what Ridge
keeps for the
project and shares through Google Drive with it: People (one small file per person and app),
Conflicts (your version set aside whenever a merge kept someone else's), Plant images, Plant models
(the detailed models, so a colleague's Blender has them too), Emergency export, Sources (Collect
files). Recovery copies and save backups stay on each computer (large, private, written often).

**One file per person** (Fen: "a log file that sits along the main IFC ... this is logged"). Two
people writing one file on Google Drive at once leave two files ("x (1)"), so each person (and app,
and computer) writes only its own file in People and reads the others'. A file says who, where
(the phase and design state), since when, when last seen (each app looks in every minute or two),
and its log: opened, saved (with the saved file's fingerprint and the one it was based on, and what
changed), merged, conflicts, closed. Those entries are what git commits need, so a move to GitHub
(or local history) can turn them into history.

**Presence.** Someone seen in the last STALE_MIN minutes has it open; a file not seen since (a
crash, a sleeping laptop) is ignored, so nothing locks anyone out. Opening a file someone else has
open opens it read-only (Fen: "recommends a read only open with an override"): Edit anyway undoes it.

**Their saves.** When someone saves, the others are told ("Alex saved at 3:02: 12 plants added")
and offered Get their changes, once the IFC on this computer is the one they logged (Drive may
bring the small file first: "still arriving").

Everything here is about people and computers, so none of it goes in the IFC.
"""

from __future__ import annotations

import datetime
import getpass
import json
import os
import platform
import re
import uuid
from pathlib import Path

from . import log

APP = "Ridge"  # set by each app at start: "QGIS", "Blender"
STALE_MIN = 10.0  # a person not seen for this long no longer has it open
BEAT_S = 90.0  # how often an app says it's still there (and looks at the others)
LOG_KEEP = 500  # entries kept in one's own file
VERSION = 1

PEOPLE, CONFLICTS, IMAGES, MODELS, EXPORT, SOURCES = (
    "People", "Conflicts", "Plant images", "Plant models", "Emergency export", "Sources")  # fmt: skip


# ---------- the project folder ----------


FOLDER = "Ridge Files"


def old_folder(ifc_path) -> Path:
    """The folder's name until 0.33.1: "Site.ifc" → "Site Ridge"."""
    p = Path(ifc_path)
    return p.parent / f"{p.stem} Ridge"


def folder(ifc_path, sub: str | None = None, make: bool = True) -> Path:
    """The project's own folder beside its IFC ("Ridge Files"), or one of its folders."""
    d = Path(ifc_path).parent / FOLDER
    if sub:
        d = d / sub
    if make:
        d.mkdir(parents=True, exist_ok=True)
    return d


def move_folder(project) -> str:
    """0.33.1: "Site Ridge" renamed "Ridge Files" (once, when there is no "Ridge Files" yet), and the paths the
    IFC keeps relative to it (its plants' pictures, its DEM) written with the new name. Returns what was done,
    said ("" when nothing)."""
    path = getattr(project, "path", None)
    if not path:
        return ""
    old, new = old_folder(path), folder(path, make=False)
    said = ""
    if old.is_dir() and not new.exists():
        try:
            old.rename(new)
            said = f"“{old.name}” is now “{new.name}” (Ridge 0.33.1)"
        except OSError as e:  # never silently: the old one is still read below
            log.caught(e, f"renaming “{old.name}” to “{new.name}”")
            return ""
    elif old.is_dir():
        log.note(f"Both “{old.name}” and “{new.name}” are beside the IFC: Ridge uses “{new.name}”; "
                 f"move anything still needed out of “{old.name}”")  # fmt: skip
    n = _rewrite_paths(project, old.name + "/", FOLDER + "/") if new.exists() else 0
    if n:
        said = (said + "; " if said else "") + f"{n} path{'s' if n != 1 else ''} in the IFC now point into “{FOLDER}”"
    if said:
        log.note(said)
    return said


def _rewrite_paths(project, before: str, after: str) -> int:
    """Strings in the IFC that start with `before` (a texture's URL, a document's location, a property)."""
    m = project.model
    n = 0
    for ent, attr in (("IfcImageTexture", "URLReference"), ("IfcDocumentReference", "Location")):
        for e in m.by_type(ent):
            v = getattr(e, attr, None)
            if isinstance(v, str) and v.replace("\\", "/").startswith(before):
                setattr(e, attr, after + v.replace("\\", "/")[len(before) :])
                n += 1
    for pv in m.by_type("IfcPropertySingleValue"):
        nv = pv.NominalValue
        v = getattr(nv, "wrappedValue", None) if nv is not None else None
        if isinstance(v, str) and v.replace("\\", "/").startswith(before):
            nv.wrappedValue = after + v.replace("\\", "/")[len(before) :]
            n += 1
    if n:
        from . import pset_cache

        pset_cache.forget(m)  # (property values changed underneath it)
    return n


# ---------- who I am ----------


def _settings_file() -> Path:
    from .merge import user_cache_root

    return user_cache_root() / "person.json"


def my_name() -> str:
    """Your name as the others see it: set in Advanced (Your name), else RIDGE_USER, else your
    login name."""
    try:
        name = json.loads(_settings_file().read_text(encoding="utf-8")).get("name", "")
    except (OSError, ValueError):
        name = ""
    name = name or os.environ.get("RIDGE_USER", "") or getpass.getuser() or "Someone"
    return name.strip()[:40] or "Someone"


def set_my_name(name: str) -> None:
    name = str(name or "").strip()[:40]
    f = _settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        cur = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    cur["name"] = name
    f.write_text(json.dumps(cur), encoding="utf-8")


def computer() -> str:
    return (platform.node() or "computer").split(".")[0][:30]


def _safe(s: str) -> str:
    return re.sub(r"[^\w .-]", "_", s).strip() or "someone"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _iso(t: datetime.datetime) -> str:
    return t.isoformat(timespec="milliseconds")


def _parse(s) -> datetime.datetime | None:
    try:
        t = datetime.datetime.fromisoformat(str(s))
        return t if t.tzinfo else t.replace(tzinfo=datetime.UTC)
    except (TypeError, ValueError):
        return None


def clock(s) -> str:
    """ "3:02 pm" today, "Dec 2, 3:02 pm" another day (local time)."""
    t = _parse(s)
    if t is None:
        return "?"
    t = t.astimezone()
    hm = t.strftime("%I:%M %p").lstrip("0").lower()
    return hm if t.date() == datetime.date.today() else f"{t:%b} {t.day}, {hm}"


DIAGNOSTICS = "Diagnostics"


def diagnostics_file(ifc_path, app: str | None = None) -> Path:
    """This person's and app's rolling diagnostics file for a project (0.35; log.follow writes it)."""
    ifc = Path(ifc_path)
    who = f"{_safe(my_name())} ({_safe(app or APP)} on {_safe(computer())})"
    return folder(ifc, DIAGNOSTICS) / f"{who} - {_safe(ifc.stem)}.txt"


def follow_diagnostics(ifc_path) -> None:
    """Start the rolling diagnostics file of the project being opened (never in the way of opening)."""
    try:
        log.follow(diagnostics_file(ifc_path))
        from . import __version__

        log.note(f"Opened {Path(ifc_path).name} in {APP} (Ridge {__version__})")
    except Exception as e:  # noqa: BLE001 never silently: said, and the log stays in memory
        log.follow(None)
        log.caught(e, "starting the rolling diagnostics file in Ridge Files")


# ---------- a person's file ----------


class Team:
    """This app's place among the people working on one IFC."""

    def __init__(self, ifc_path, session: str | None = None, name: str | None = None, app: str | None = None):
        self.ifc = Path(ifc_path)
        self.session = session or uuid.uuid4().hex[:8]
        self.name = name or my_name()
        self.app = app or APP
        self.computer = computer()
        self.opened = _iso(_now())
        self.where = ""
        self.read_only = False
        self._log: list = []
        # (0.33.1: the IFC's name in it, as "Ridge Files" can hold several IFCs' people)
        who = f"{_safe(self.name)} ({_safe(self.app)} on {_safe(self.computer)})"
        self._file = folder(self.ifc, PEOPLE) / f"{who} - {_safe(self.ifc.stem)}.json"
        before = folder(self.ifc, PEOPLE) / f"{who}.json"  # (its name until 0.33.1)
        try:  # (one's earlier log, from the last time in this app on this computer)
            src = self._file if self._file.exists() else before
            old = json.loads(src.read_text(encoding="utf-8"))
            if old.get("file", self.ifc.name) != self.ifc.name:
                old = {}
            self._log = list(old.get("log", []))[-LOG_KEEP:]
        except (OSError, ValueError):
            self._log = []
        self.open = True

    # writing one's own file
    def _write(self) -> None:
        data = {
            "version": VERSION, "name": self.name, "app": self.app, "computer": self.computer,
            "session": self.session, "file": self.ifc.name, "open": self.open, "opened": self.opened,
            "seen": _iso(_now()), "where": self.where, "read_only": self.read_only,
            "log": self._log[-LOG_KEEP:],
        }  # fmt: skip
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            with open(self._file, "w", encoding="utf-8") as f:  # (in place: Drive keeps one file)
                json.dump(data, f, indent=1)
        except OSError as e:  # never silently: said, and the work goes on
            log.caught(e, "writing your entry in the project's People folder")

    def note(self, event: str, summary: str = "", **extra) -> dict:
        """One entry in one's log (opened, saved, merged, conflict, closed, read-only, …)."""
        entry = {"time": _iso(_now()), "event": event, "session": self.session, "where": self.where,
                 **({"summary": summary} if summary else {}), **extra}  # fmt: skip
        self._log.append(entry)
        self._write()
        return entry

    def beat(self, where: str | None = None) -> None:
        """Still here (and where): written every BEAT_S seconds by the app."""
        if where is not None:
            self.where = where
        self._write()

    def leave(self) -> None:
        self.open = False
        self.note("closed")

    # reading the others
    def people(self) -> list[dict]:
        """Everyone's file but this app's own: [{name, app, computer, open (seen lately and not
        closed), where, opened, seen, read_only, log}]."""
        out = []
        for f in sorted(folder(self.ifc, PEOPLE).glob("*.json")):
            if f == self._file:
                continue
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # (half-synced: read at the next look)
            seen = _parse(d.get("seen"))
            fresh = seen is not None and (_now() - seen).total_seconds() < STALE_MIN * 60
            if d.get("file", self.ifc.name) != self.ifc.name:
                continue  # (another IFC's person: "Ridge Files" can be shared by several IFCs in one folder)
            d["here"] = bool(d.get("open")) and fresh
            out.append(d)
        return out

    def here(self) -> list[dict]:
        return [d for d in self.people() if d["here"]]

    def history(self, limit: int = 200) -> list[dict]:
        """Everyone's log, newest first: [{time, name, app, event, summary, …}]."""
        rows = [{**e, "name": self.name, "app": self.app} for e in self._log]
        for d in self.people():
            rows += [{**e, "name": d.get("name", "?"), "app": d.get("app", "?")} for e in d.get("log", [])]
        rows.sort(key=lambda e: e.get("time", ""), reverse=True)
        return rows[:limit]

    def saves_since(self, since_iso: str, base_fp: str | None) -> list[dict]:
        """Others' saves after since_iso whose file isn't the one this session is based on."""
        since = _parse(since_iso)
        out = []
        for d in self.people():
            for e in d.get("log", []):
                if e.get("event") != "saved":
                    continue
                t = _parse(e.get("time"))
                if t is None or (since is not None and t <= since) or e.get("fingerprint") == base_fp:
                    continue
                out.append({**e, "name": d.get("name", "?"), "app": d.get("app", "?")})
        out.sort(key=lambda e: e.get("time", ""))
        return out


def describe(person: dict) -> str:
    """ "Alex in Blender (Phase 1 › Base) since 2:14 pm" """
    where = f" ({person['where']})" if person.get("where") else ""
    return f"{person.get('name', '?')} in {person.get('app', '?')}{where} since {clock(person.get('opened'))}"


def peek(ifc_path) -> list[dict]:
    """Who has this IFC open now (before opening it), without writing anything."""
    d = folder(ifc_path, PEOPLE, make=False)
    if not d.is_dir():
        return []
    t = Team.__new__(Team)
    t.ifc, t._file = Path(ifc_path), Path("/nonexistent")
    return t.here()


# ---------- what changed (a save's summary) ----------


def counts(project) -> dict:
    """{kind label: how many} of what Ridge manages: compared at a save with the open, for a
    summary ("12 Plants added")."""
    from . import kinds

    out = {}
    for k in kinds.REGISTRY.all():
        if k.key in ("TerrainSurface", "TinInput"):
            continue
        try:
            n = len(k.all(project))
        except Exception as e:  # (one kind that can't be counted leaves the others)
            log.caught(e, f"counting {k.key} for the save's summary")
            continue
        if n:
            out[k.label or k.key] = n
    return out


def summary(before: dict, after: dict) -> str:
    parts = []
    for k in sorted(set(before) | set(after)):
        d = after.get(k, 0) - before.get(k, 0)
        if d:
            parts.append(f"{abs(d)} {k} {'added' if d > 0 else 'removed'}")
    return ", ".join(parts) or "changes"


# ---------- Google Drive's own copies ----------

DRIVE_COPY = re.compile(r"^(?P<stem>.+?)(?: \((?P<n>\d+)\)| \(conflicted copy[^)]*\)| \(\d+\) \(conflicted[^)]*\))$")


def drive_copies(ifc_path) -> list[Path]:
    """Copies Google Drive (or Dropbox) made of the IFC when two saves met ("Site (1).ifc",
    "Site (conflicted copy …).ifc"): offered to merge in, never left unseen."""
    p = Path(ifc_path)
    out = []
    for f in p.parent.glob(f"{p.stem} (*){p.suffix}"):
        m = DRIVE_COPY.match(f.stem)
        if m and m.group("stem") == p.stem:
            out.append(f)
    return sorted(out)
