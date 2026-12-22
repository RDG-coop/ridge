"""Nothing private in the repository (AGENTS.md, rule 4), checked by a program, not by remembering.

Ridge's repository is public (RDG-coop/ridge, from 22 Dec 2026; Fen 261222: "Now that this plugin is public,
should there be any rules about private information ... to make sure no test files with client names or locations
make it into the repository?"). The rule was already written; this is what holds it. It reads every file git
tracks and says, in plain words, each thing that should not be there:

* **a client's or a project's data file**: a DEM, a point cloud, a project IFC, a .blend, a QGIS project, a
  shapefile, a drawing, a scan, a spreadsheet, an archive; and a picture anywhere but the icons and docs/images
  (a screenshot shows a site);
* **a path from someone's computer** (/Users/<their name>/..., C:\\Users\\<their name>\\..., a Google Drive
  account's folder): a made-up one (someone, <name>) is fine;
* **an email address** other than the project's own and the examples;
* **a project's code in a file name** (RDG's files are Name_<code>_<date>: the code is the client's);
* **a client's or a site's name**. The names themselves can't be written here (this file is public): each
  maintainer keeps them in a file of their own that git never takes, `.ridge-private-names` at the repository's
  top (or the file named by RIDGE_PRIVATE_NAMES), one name or phrase a line (whatever its capitals; a line that
  begins with = is looked for exactly as written, for a name that is also an ordinary phrase). With it the check
  looks for every one of them; without it, it says so and checks the rest.

Run by `python tools/check_private.py`, by `tools/check_docs.py` and so by the core suite and every build."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES_FILE = ".ridge-private-names"

# a site's own data: never in the repository, whatever it is called
DATA = (".tif", ".tiff", ".asc", ".img", ".vrt", ".las", ".laz", ".e57", ".ply", ".pts", ".xyz", ".gpkg", ".sqlite",
        ".shp", ".shx", ".dbf", ".prj", ".cpg", ".qgz", ".qgs", ".qlr", ".blend", ".blend1", ".dwg", ".dxf", ".rvt",
        ".skp", ".3dm", ".kml", ".kmz", ".gpx", ".geojson", ".csv", ".xls", ".xlsx", ".ods", ".pdf", ".zip", ".7z",
        ".tar", ".gz", ".ifc", ".ifczip", ".ifcxml")  # fmt: skip
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".tga", ".exr", ".hdr")
# where a file of those kinds is Ridge's own, made up or drawn for it
ALLOWED = (
    "core/tests/data/",  # made-up fixtures (tools/make_sample_site.py makes the site; nothing of a client's)
    "docs/images/",  # Ridge's own pictures (its social image): never a screenshot of a client's site
    "qgis/ridge_qgis/icons/",
    "blender/ridge_blender/icons/",
    "core/src/ridge_core/data/",  # tables Ridge ships (materials' carbon, plant defaults): public sources
    "extensions/",  # RDG's own add-ons, as they are published
)
OWN_EXAMPLES = ("tools/check_private.py", "core/tests/test_docs.py")  # (this check and its test: made-up ones)
PLACEHOLDERS = {
    "someone",
    "name",
    "user",
    "username",
    "you",
    "me",
    "runner",
    "<name>",
    "…",
    "...",
    "x",
    "shared",
    "claude",
    "root",
}  # (made-up ones, and a build machine's)
EMAILS_OK = ("users.noreply.github.com", "noreply@anthropic.com", "ridge@rdg.coop", "@example.", "a@b.org",
             "@b.org", "x-access-token")  # fmt: skip
USER_PATH = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\\\?Users\\\\?)([^/\\\s\"'`<>|)]+)")
DRIVE = re.compile(r"GoogleDrive-([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+)")
# RDG names a project's files Name_<code>_<yymmdd>, the code two letters of the client's first name and two of
# the last (capital, small, capital, small): a file name with one names a project
PROJECT_CODE = re.compile(r"_[A-Z][a-z][A-Z][a-z]_\d{6}")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
TEXT = (".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".json", ".cfg", ".ini", ".svg", ".html", ".css", ".qml",
        ".ui", ".sh", ".xml", "")  # fmt: skip


def tracked() -> list[str]:
    """Every file git tracks (the files on disk under the repository when this is not a checkout)."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        files = [f for f in out.decode("utf-8", "replace").split("\0") if f]
        if files:
            return files
    except (OSError, subprocess.CalledProcessError):
        pass
    skip = {".git", "dist", "__pycache__", ".pytest_cache", "ridge_core"}
    return [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
            if p.is_file() and not (set(p.relative_to(ROOT).parts[:-1]) & skip)]  # fmt: skip


def names() -> list[str] | None:
    """The private names this computer keeps (lower case), or None when it keeps no list."""
    path = Path(os.environ.get("RIDGE_PRIVATE_NAMES") or ROOT / NAMES_FILE)
    if not path.is_file():
        return None
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line if line.startswith("=") else line.lower() for line in lines if line and not line.startswith("#")]


def _has(name: str, text: str) -> bool:
    return name[1:] in text if name.startswith("=") else name in text.lower()


def problems(files: list[str] | None = None, read=None, private: list[str] | None = None) -> list[str]:
    """Every private thing found, in plain words (empty: none). files, read(path) -> text and private (the names)
    can be given, for the tests."""
    files = tracked() if files is None else files
    read = read or (lambda rel: (ROOT / rel).read_text(encoding="utf-8", errors="replace"))
    private = names() if private is None else private
    out = []
    for rel in files:
        low = rel.lower()
        ext = "." + low.rsplit(".", 1)[-1] if "." in low.rsplit("/", 1)[-1] else ""
        own = low.startswith(ALLOWED)
        if ext in DATA and not own:
            out.append(f"{rel}: a data file ({ext}) is in the repository: a site's files never are")
        if ext in PICTURES and not own:
            out.append(f"{rel}: a picture outside docs/images and the icons: a screenshot shows a site")
        for n in private or ():
            if _has(n, rel):
                out.append(f"{rel}: its name has a private name in it (one of {NAMES_FILE}'s)")
        if ext not in TEXT or rel in OWN_EXAMPLES:
            continue
        try:
            text = read(rel)
        except OSError:
            continue
        for k, line in enumerate(text.splitlines(), 1):
            for m in USER_PATH.finditer(line):
                who = m.group(1).strip("<>").lower()
                if who not in PLACEHOLDERS and not who.startswith(("<", "$", "{", "%")):
                    out.append(f"{rel}:{k}: a path from someone's computer ({m.group(0)})")
            for m in DRIVE.finditer(line):
                if not any(ok in m.group(1) for ok in EMAILS_OK):
                    out.append(f"{rel}:{k}: a Google Drive account's folder")
            for m in PROJECT_CODE.finditer(line):
                out.append(f"{rel}:{k}: a project's code in a file name ({m.group(0)})")
            for m in EMAIL.finditer(line):
                if not any(ok in m.group(0) for ok in EMAILS_OK):
                    out.append(f"{rel}:{k}: an email address ({m.group(0)})")
            for n in private or ():
                if _has(n, line):
                    out.append(f"{rel}:{k}: a private name (one of {NAMES_FILE}'s)")
    return sorted(set(out))


def main() -> int:
    found = problems()
    for p in found:
        print(p)
    if names() is None:
        print(f"(No {NAMES_FILE} on this computer: clients' and sites' names were not looked for. Maintainers "
              "keep one; see docs/MAINTAINING.md.)")  # fmt: skip
    if not found:
        print("Nothing private found in the repository.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
