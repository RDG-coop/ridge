"""0.105.40 in the core: rules found by the suite's first run on Windows."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# RDG's own scripts, kept as they were written (AGENTS.md: `extensions/`)
VERBATIM = ("extensions",)


def _unsaid(path: Path) -> list:
    """The text reads and writes in a file that do not say their encoding: [(line, what)]."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(n, ast.Call) or "encoding" in {k.arg for k in n.keywords}:
            continue
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name in ("read_text", "write_text"):
            out.append((n.lineno, name))
        elif name == "open":
            mode = n.args[1].value if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) else None
            for k in n.keywords:
                if k.arg == "mode" and isinstance(k.value, ast.Constant):
                    mode = k.value.value
            plain = isinstance(n.func, ast.Name)  # (open(path): text unless its mode says bytes)
            if (mode is not None and "b" not in str(mode)) or (plain and len(n.args) == 1 and not n.keywords):
                out.append((n.lineno, "open"))
    return out


def test_every_text_file_is_read_and_written_as_utf8():
    """The core suite's first run on Windows (0.105.39's check): a file read without its encoding said is read
    there as cp1252, and one written is written so: the report's "320–321" came back as two other letters, and a
    text with a letter cp1252 has not got cannot be written at all. Every text read and write in the three
    packages says UTF-8."""
    bad = []
    for folder in ("core/src/ridge_core", "qgis/ridge_qgis", "blender/ridge_blender"):
        for f in sorted((ROOT / folder).rglob("*.py")):
            rel = f.relative_to(ROOT).as_posix()
            if "/ridge_core/" in rel and not rel.startswith("core/src/"):
                continue  # (the copies of the core the build puts inside each plugin)
            if any(part in VERBATIM for part in f.relative_to(ROOT / folder).parts):
                continue
            bad += [f"{rel}:{line} {what}" for line, what in _unsaid(f)]
    assert not bad, "text read or written without encoding=\"utf-8\":\n" + "\n".join(bad)
