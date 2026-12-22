"""Cross-sections in the office library (0.43, Fen 261209: "the office library standard" for every Lib item: from the
office library, changed in this project, only in this project; Update from office; Save to office).

As the assemblies (assemblies.Library), the office keeps them as one plain file in the office library's folder,
``CrossSections.json``: {name: {"recipe": the recipe's JSON, "unit": the length unit its widths are in, "updated":
when it was saved there}}. A project never depends on it: a cross-section brought in is the project's own copy, and
nothing changes on its own. Its status is worked out by comparing (no flag to fall out of step):

* Local: only in this project (or the office has none of that name and it didn't come from there).
* Office: as the office library has it.
* Local, changed: it came from the office and was changed here since.
* Office has newer: the office's was saved since it came in.
* In the office library: one the project doesn't have (a row to bring in).

The office's widths are in the unit of the project that saved it; brought into a project in another unit, it is
refused with why (never silently scaled)."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from . import log
from .pset_cache import cached_pset

FILE = "CrossSections.json"
LOCAL, OFFICE, CHANGED, NEWER, OFFICE_ONLY = ("Local", "Office", "Local, changed", "Office has newer",
                                              "In the office library")  # fmt: skip
PSET = "Ridge_Profile"


class XsectionLibError(ValueError):
    pass


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def library(folder=None):
    """The office library's cross-sections, or None when no office folder is set."""
    if folder is None:
        from . import assemblies

        folder = assemblies.library_folder()
    return Library(folder) if folder else None


class Library:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.rows = {}
        self.load()

    def load(self) -> None:
        self.rows = {}
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:  # never silently: said, the office's left as it is
            log.note(f"{FILE} couldn't be read ({e}): the office library's cross-sections are left out")
            return
        for name, row in (data or {}).items():
            if isinstance(row, dict) and row.get("recipe"):
                self.rows[str(name)] = {"recipe": str(row["recipe"]), "unit": str(row.get("unit") or ""),
                                        "updated": str(row.get("updated") or "")}  # fmt: skip

    def names(self) -> list:
        return sorted(self.rows, key=str.lower)

    def write(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.rows, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.path)


def _recipe_text(project, name) -> str:
    from . import profiles, xsections

    prof = profiles.get(project, name) or profiles.preset(name, project)
    if prof is None:
        raise XsectionLibError(f"There is no cross-section called “{name}”")
    return xsections.recipe(project, prof).to_json()


def _same(a: str, b: str) -> bool:
    try:
        return json.loads(a) == json.loads(b)
    except ValueError:
        return a == b


def _came(project, name) -> dict:
    from . import profiles

    d = profiles._defs(project).get(name)
    return cached_pset(d[0], PSET) or {} if d else {}


def status(project, name, lib) -> str:
    row = lib.rows.get(name) if lib is not None else None
    if row is None:
        return LOCAL
    mine = _recipe_text(project, name)
    came = _came(project, name)
    if came.get("Source") != "office":
        return OFFICE if _same(mine, row["recipe"]) else LOCAL
    if _same(mine, row["recipe"]):
        return OFFICE
    if row["updated"] > str(came.get("OfficeUpdated") or ""):
        return NEWER
    return CHANGED


def push(project, name, lib) -> str:
    """The project's cross-section written to the office library (over the office's of that name)."""
    from . import profiles

    lib.load()  # (a colleague may have written since)
    had = name in lib.rows
    stamp = _stamp()
    lib.rows[name] = {"recipe": _recipe_text(project, name), "unit": project.length_unit.name, "updated": stamp}
    lib.write()
    if profiles.get(project, name) is None:  # (a preset: stored, so where it came from is kept)
        profiles.ensure(project, profiles.preset(name, project))
    _mark(project, name, stamp)
    return f"“{name}” {'replaced' if had else 'added'} in the office library"


def pull(project, name, lib) -> str:
    """The office library's cross-section brought into the project (over the project's of that name)."""
    from . import profiles, xsections

    lib.load()
    row = lib.rows.get(name)
    if row is None:
        raise XsectionLibError(f"The office library has no cross-section called “{name}”")
    if row["unit"] and row["unit"] != project.length_unit.name:
        mine = project.length_unit.name
        raise XsectionLibError(f"The office's “{name}” is in {row['unit']}s and this project is in {mine}s: "
                               "it isn't brought in (its widths would be wrong)")  # fmt: skip
    r = xsections.Recipe.from_json(row["recipe"])
    profiles.save(project, xsections.profile_of(project, name, r))
    _mark(project, name, row["updated"])
    return f"“{name}” brought in from the office library"


def _mark(project, name, stamp) -> None:
    from . import profiles

    d = profiles._defs(project).get(name)
    if d is not None:
        project.set_pset(d[0], PSET, {"Source": "office", "OfficeUpdated": stamp})


def newer(project, lib) -> list:
    from . import profiles

    return [n for n in profiles.names(project) if lib is not None and status(project, n, lib) == NEWER]
