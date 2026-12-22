"""Check that the documents agree with the code (docs/MAINTAINING.md, "The docs checklist").

Run at every build, and by the core suite (core/tests/test_docs.py). It checks only what can be checked by
reading: that the version is the same everywhere, that the map of the code in AGENTS.md names every module and
nothing that is gone, that briefs are named as the contract says, and that no email address has crept in.
Whether a document says the right thing is still the maintainers' and contributors' job.

    python tools/check_docs.py     # prints each problem; exits 1 if there is any
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ("core/src/ridge_core", "blender/ridge_blender", "qgis/ridge_qgis")
REQUIRED = (
    "LICENSE",
    "NOTICE",
    "README.md",
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "docs/README.md",
    "docs/ARCHITECTURE.md",
    "docs/DECISIONS.md",
    "docs/CHANGELOG.md",
    "docs/STATUS.md",
    "docs/DEVELOPMENT.md",
    "docs/MAINTAINING.md",
    "docs/briefs/README.md",
    "docs/briefs/_TEMPLATE.md",
    ".github/pull_request_template.md",
)
BRIEF_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9.-]*\.md$")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def version() -> str:
    """The version in core/src/ridge_core/__init__.py (tools/build.py checks the other two agree)."""
    text = (ROOT / "core/src/ridge_core/__init__.py").read_text()
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def problems() -> list[str]:
    """Every disagreement found, in plain words (empty: none)."""
    out = [f"{rel} is missing" for rel in REQUIRED if not (ROOT / rel).exists()]
    if out:
        return out
    v = version()
    agents = _read("AGENTS.md")
    if f"Current version: **{v}**" not in agents:
        out.append(f"AGENTS.md: its 'Current version' line is not {v}")
    head = _read("docs/ARCHITECTURE.md").split("\n", 4)[:4]
    if not any(f"v{v} " in line or line.rstrip().endswith(f"v{v}") for line in head):
        out.append(f"docs/ARCHITECTURE.md: its header line is not v{v}")
    first = next((ln for ln in _read("docs/CHANGELOG.md").splitlines() if ln.startswith("## ")), "")
    if not first.startswith(f"## {v}"):
        out.append(f"docs/CHANGELOG.md: its newest section is not {v} ({first[3:40]!r})")
    if v not in _read("docs/STATUS.md"):
        out.append(f"docs/STATUS.md: says nothing of {v}")
    # the map of the code: every module named, nothing named that is gone
    named = set(re.findall(r"`([A-Za-z_0-9]+\.py)`", agents))
    have = set()
    for pkg in PACKAGES:
        base = ROOT / pkg
        for f in list(base.glob("*.py")) + list(base.glob("*/*.py")):
            if f.parent.name == "ridge_core" and pkg != PACKAGES[0]:
                continue  # (a plugin's bundled copy of the core)
            if "ridge_core" in f.relative_to(base).parts[:-1] or f.name == "__init__.py":
                continue
            have.add(f.name)
            if f.name not in named:
                out.append(f"AGENTS.md: the map of the code does not name {pkg}/{f.relative_to(base)}")
    everywhere = {f.name for f in ROOT.rglob("*.py") if ".git" not in f.parts}
    for name in sorted(named - everywhere):
        out.append(f"AGENTS.md: names {name}, which is not in the repository")
    # (0.104.0, the outside review of 0.102.0: §5.8c, §5.9.5c and §5.9.5d were each numbered twice) a section
    # number used once
    seen = {}
    for line in _read("docs/ARCHITECTURE.md").splitlines():
        m = re.match(r"#{2,4} (\d+(?:\.\d+)*[a-z]?)[. ]", line)
        if m:
            if m.group(1) in seen:
                out.append(f"docs/ARCHITECTURE.md: §{m.group(1)} is numbered twice ({seen[m.group(1)]!r}, {line!r})")
            seen.setdefault(m.group(1), line)
    # (0.105.10) the layers table in ARCHITECTURE §4 names each layer's modules as tools/layers.py has them
    import importlib.util

    spec = importlib.util.spec_from_file_location("ridge_layers", ROOT / "tools" / "layers.py")
    lay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lay)
    arch = _read("docs/ARCHITECTURE.md")
    for n, name in enumerate(lay.NAMES):
        if name == "features":  # (every module not named in another layer)
            continue
        row = next((ln for ln in arch.splitlines() if ln.startswith(f"| {n} {name} |")), "")
        shown = set(re.findall(r"`([a-z_0-9]+)`", row.rsplit("|", 2)[-2] if row.count("|") >= 3 else ""))
        want = set(getattr(lay, name.upper()))
        if shown != want:
            out.append(f"docs/ARCHITECTURE.md: the {name} layer's row does not name what tools/layers.py has "
                       f"(missing {sorted(want - shown)}, not there {sorted(shown - want)})")  # fmt: skip
    # briefs named as the contract says
    for f in sorted((ROOT / "docs/briefs").iterdir()):
        if f.name not in ("README.md", "_TEMPLATE.md") and not BRIEF_NAME.match(f.name):
            out.append(f"docs/briefs/{f.name}: not named YYYY-MM-DD-<author>-<topic>.md")
    # no email addresses (GitHub's noreply addresses are fine)
    for f in [ROOT / r for r in REQUIRED if r.endswith(".md")] + sorted((ROOT / "docs").rglob("*.md")):
        for m in EMAIL.finditer(f.read_text(encoding="utf-8")):
            if not m.group(0).endswith("users.noreply.github.com") and not m.group(0).startswith("noreply@"):
                out.append(f"{f.relative_to(ROOT)}: has an email address ({m.group(0)})")
    # nothing private anywhere in the repository (0.105.18: it is public; tools/check_private.py)
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import check_private

        out += check_private.problems()
    finally:
        sys.path.remove(str(ROOT / "tools"))
    return sorted(set(out))


def main() -> int:
    found = problems()
    for p in found:
        print(p)
    if not found:
        print(f"The documents agree with the code (Ridge {version()}).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
