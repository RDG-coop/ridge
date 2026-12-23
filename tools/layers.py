"""Ridge Core's layers and what may import what (0.104.0, the outside review of 0.102.0, R3:
docs/briefs/2026-12-20-claude-review-0.102-plan.md).

Four layers, each importing only from its own or a lower one:

    0 kernel        the project and its file, units, properties, the registry of kinds, Undo, states and phases, the
                    log, progress
    1 terrain       the ground: surveys, tiles, zones, sampling, TINs, operations, the regrade and its finish, cut
                    and fill
    2 features      everything a design is made of and every analysis (grading, hardscape, plants, soils, water,
                    snow, wind, structures ...): the modules not named in another layer
    3 presentation  the panel, the standard lists, the session, reports, exports

`core/tests/test_layers.py` holds the core to it: today's upward imports are listed in `core/tests/layers_allowed.txt`
and may only go (a new one fails; one that is gone must be crossed off). An import inside a function counts.

    python tools/layers.py          the upward imports, the tangle (strongly connected modules) and each module's
                                    fan-out, as the review measured them (run again after each foundation build)
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core" / "src" / "ridge_core"

KERNEL = ("project", "units", "inputunits", "pset_cache", "profile", "kinds", "history", "states", "phases", "log",
          "progress", "util", "naming", "listorder", "edits")  # fmt: skip
TERRAIN = ("survey", "terrain", "zones", "sampling", "tin", "operations", "regrade", "refresh", "finish",
           "earthworks", "groundsource", "terrain_display", "facets", "background", "opresults", "contours",
           "pdaltools", "context_read")  # fmt: skip  (0.105.9: three that only ever read the ground, filed here)
PRESENTATION = ("panel", "listkinds", "hostsession", "report", "cadexport", "arexport", "diagnostics", "hud", "eject",
                "helpdocs", "checkproject", "hudservice", "togetherservice", "readoutservice",
                "timelineservice", "sectionservice", "analysisservice", "plantingservice", "scanservice",
                "soilservice", "assemblyservice", "hardscapeservice", "clearingservice", "habitatservice",
                "structureservice", "soilcarbonservice", "cadservice", "workareaservice",
                "libraryservice", "plantservice", "spotservice", "annotateservice", "xsectionservice",
                "alignmentservice", "contourservice", "slopeservice",
                "wetnessservice", "railservice", "elevationservice", "dxfservice",
                "precisionservice")  # fmt: skip
NAMES = ("kernel", "terrain", "features", "presentation")


def layer_of(module: str) -> int:
    top = module.split(".")[0]
    if top in KERNEL:
        return 0
    if top in TERRAIN:
        return 1
    if top in PRESENTATION:
        return 3
    return 2


def modules() -> list[str]:
    """Every module of the core (`intake.context` for a sub-package's)."""
    out = []
    for p in sorted(CORE.rglob("*.py")):
        rel = p.relative_to(CORE).with_suffix("")
        parts = [x for x in rel.parts if x != "__init__"]
        if parts:
            out.append(".".join(parts))
    return out


def imports(module: str) -> set[str]:
    """The core modules this one imports, anywhere in it (at the top or inside a function)."""
    path = CORE / (module.replace(".", "/") + ".py")
    if not path.exists():
        path = CORE / module.replace(".", "/") / "__init__.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    pkg = module.split(".")[:-1] if (CORE / (module.replace(".", "/") + ".py")).exists() else module.split(".")
    known = set(modules())
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:  # relative: from . import x / from .x import y
                base = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
                stem = ".".join([*base, node.module]) if node.module else ".".join(base)
                for alias in node.names:
                    cand = f"{stem}.{alias.name}" if stem else alias.name
                    if cand in known:
                        out.add(cand)
                    elif stem in known:
                        out.add(stem)
            elif node.module and node.module.startswith("ridge_core"):
                rest = node.module[len("ridge_core") :].lstrip(".")
                for alias in node.names:
                    cand = f"{rest}.{alias.name}" if rest else alias.name
                    out.add(cand if cand in known else rest)
    out.discard(module)
    return {m for m in out if m in known}


def graph() -> dict[str, set[str]]:
    return {m: imports(m) for m in modules()}


def upward(g=None) -> list[str]:
    """Every import of a module of a higher layer: "importer -> imported" lines, sorted."""
    g = g or graph()
    return sorted(f"{a} -> {b}" for a, bs in g.items() for b in bs if layer_of(b) > layer_of(a))


def tangle(g=None) -> list[set[str]]:
    """The strongly connected groups of more than one module (Tarjan's), largest first."""
    g = g or graph()
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]
    sys.setrecursionlimit(10000)

    def visit(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in g.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = set()
            while True:
                w = stack.pop()
                on.discard(w)
                comp.add(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(comp)

    for v in g:
        if v not in index:
            visit(v)
    return sorted(out, key=len, reverse=True)


def reach(g, start) -> set[str]:
    seen, todo = set(), [start]
    while todo:
        v = todo.pop()
        for w in g.get(v, ()):
            if w not in seen:
                seen.add(w)
                todo.append(w)
    return seen


if __name__ == "__main__":
    g = graph()
    up = upward(g)
    groups = tangle(g)
    print(f"{len(g)} modules; {sum(len(v) for v in g.values())} imports between them")
    print(f"upward imports: {len(up)}")
    for line in up:
        print("  " + line)
    print(f"tangled: {', '.join(str(len(c)) for c in groups) or 'none'} modules in one loop")
    fan = sorted(((len(reach(g, m)), m) for m in g), reverse=True)[:8]
    print("reaches the most: " + ", ".join(f"{m} {n}" for n, m in fan))
