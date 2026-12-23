"""Dependencies inside QGIS's Python.

QGIS ships numpy and GDAL. Ridge also needs IfcOpenShell (which brings
shapely). They are installed with pip into a Ridge-owned folder in the QGIS
profile, never into the QGIS application itself, and that folder is put on
sys.path when the plugin loads. Removing the folder undoes the install.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

from .ridge_core import log as ridge_log

REQUIREMENTS = [
    "ifcopenshell>=0.9,<0.10",  # match the Bonsai 0.9 line
    "pydelatin>=0.2.8",  # terrain simplification for large DEMs
    "pythoncdt>=2.1",  # constrained triangulation for TIN operations
    "xlrd>=2.0",  # LandFX .xls schedules (GDAL reads them too, when it can)
]
# 0.95.0: installed after the rest, only as built wheels (never compiled here); one that has no build for this
# computer is left out and said, and Ridge works without it (SWMM: Geo › Water's Run SWMM saves the model instead)
OPTIONAL = [
    "pyswmm>=2.2,<3",  # EPA SWMM (public domain) through pyswmm (BSD-2): the ponds' storm over time
]


def deps_dir() -> Path:
    """Ridge's dependency folder in the QGIS profile."""
    try:
        from qgis.core import QgsApplication

        base = Path(QgsApplication.qgisSettingsDirPath())
    except Exception:
        base = Path.home() / ".ridge"
    d = base / "python" / "ridge_deps"
    d.mkdir(parents=True, exist_ok=True)
    return d


# Libraries QGIS ships itself. Ridge never puts its own copy of these in front of QGIS's: QGIS's
# pandas, pyarrow and shapely are built for QGIS's numpy, and a newer numpy ahead of them crashed
# QGIS at its start screen (issue #28, QGIS 4.4 on a Mac).
QGIS_OWN = ("numpy", "shapely")


def activate():
    """Put the dependency folder on sys.path, AFTER QGIS's own folders (0.44, issue #28): what QGIS
    already has is always QGIS's; the folder only adds what QGIS lacks (IfcOpenShell and the rest)."""
    d = str(deps_dir())
    if d in sys.path:
        sys.path.remove(d)
    sys.path.append(d)


def qgis_versions() -> dict:
    """The versions of QGIS_OWN that QGIS's Python has without Ridge's folder ({name: version})."""
    d = str(deps_dir())
    out = {}
    for p in [x for x in sys.path if x != d]:
        for n in QGIS_OWN:
            if n in out:
                continue
            try:
                import importlib.metadata as md

                dist = next(iter(md.distributions(name=n, path=[p])), None)
                if dist is not None:
                    out[n] = dist.version
            except Exception as ridge_error:
                ridge_log.caught(ridge_error, "deps.qgis_versions")
    return out


def constraints_file() -> Path | None:
    """A pip constraints file pinning QGIS_OWN to QGIS's own versions, so pip puts no other numpy
    or shapely in Ridge's folder (issue #28). None when QGIS has none of them."""
    have = qgis_versions()
    if not have:
        return None
    f = deps_dir().parent / "ridge_deps_constraints.txt"
    f.write_text("".join(f"{n}=={v}\n" for n, v in sorted(have.items())), encoding="utf-8")
    return f


def missing() -> list[str]:
    """Dependencies that cannot be imported."""
    activate()
    out = []
    for mod in ("ifcopenshell", "shapely", "numpy", "pydelatin", "pythoncdt"):
        try:
            importlib.import_module(mod)
        except Exception:
            out.append(mod)
    return out


def _python_candidates():
    exe = Path(sys.executable)
    names = ["python3", "python3.exe", "python.exe", "python"]
    roots = [
        Path(sys.prefix) / "bin",
        Path(sys.prefix),
        exe.parent,
        exe.parent / "bin",
        Path(sys.base_prefix) / "bin",
        Path(sys.base_prefix),
    ]
    seen = []
    if "python" in exe.name.lower():
        seen.append(exe)
    for r in roots:
        for n in names:
            c = r / n
            if c.exists() and c not in seen:
                seen.append(c)
    return seen


def find_python() -> Path | None:
    """A Python executable matching the running interpreter's version."""
    want = f"{sys.version_info.major}.{sys.version_info.minor}"
    for c in _python_candidates():
        try:
            out = subprocess.run(
                [str(c), "-c", "import sys;print('%d.%d'%sys.version_info[:2])"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if out.stdout.strip() == want:
                return c
        except Exception as ridge_error:
            ridge_log.caught(ridge_error, "deps.find_python")
            continue
    return None


def install(log=print) -> bool:
    """Install requirements into deps_dir(). Returns True on success."""
    target = deps_dir()
    args = ["-m", "pip", "install", "--upgrade", "--target", str(target), "--no-warn-script-location", *REQUIREMENTS]
    pins = constraints_file()
    if pins is not None:  # (QGIS's own numpy and shapely, never a newer copy: issue #28)
        args[4:4] = ["--constraint", str(pins)]
        log("Keeping QGIS's own " + ", ".join(pins.read_text(encoding="utf-8").split()))
    py = find_python()
    if py is not None:
        log(f"Installing with {py} into {target}")
        run = subprocess.run([str(py), *args], capture_output=True, text=True)
        log(run.stdout[-3000:] + run.stderr[-3000:])
        ok = run.returncode == 0
    else:
        log("No matching python executable found; running pip inside QGIS")
        import runpy

        old = sys.argv
        try:
            sys.argv = ["pip", *args[2:]]
            runpy.run_module("pip", run_name="__main__")
            ok = True
        except SystemExit as e:
            ok = e.code in (0, None)
        finally:
            sys.argv = old
    activate()
    importlib.invalidate_caches()
    if ok:
        install_optional(log)
    return ok and not missing()


def install_optional(log=print) -> bool:
    """OPTIONAL into deps_dir(), built wheels only (0.95.0). Returns True when they all installed; a failure is said
    in the log, never in the way."""
    py = find_python()
    if py is None:
        log("No matching python executable found: the optional dependencies are left out")
        return False
    args = ["-m", "pip", "install", "--upgrade", "--target", str(deps_dir()), "--no-warn-script-location",
            "--only-binary=:all:", *OPTIONAL]  # fmt: skip
    pins = constraints_file()
    if pins is not None:
        args[4:4] = ["--constraint", str(pins)]
    run = subprocess.run([str(py), *args], capture_output=True, text=True)
    log(run.stdout[-2000:] + run.stderr[-2000:])
    if run.returncode != 0:
        log("SWMM (pyswmm) has no build for this computer: Run SWMM saves the model for EPA SWMM instead")
    activate()
    importlib.invalidate_caches()
    return run.returncode == 0


def versions() -> dict:
    """Versions of Ridge's dependencies, for diagnostics."""
    out = {"python": sys.version.split()[0], "executable": sys.executable}
    for mod in ("ifcopenshell", "shapely", "numpy", "pydelatin", "pythoncdt"):
        try:
            m = importlib.import_module(mod)
            out[mod] = getattr(m, "version", None) or getattr(m, "__version__", "?")
        except Exception as e:
            out[mod] = f"missing ({e.__class__.__name__})"
    out["pydelatin_selftest"] = delatin_selftest()
    try:
        from osgeo import gdal

        out["gdal"] = gdal.__version__
    except Exception:
        out["gdal"] = "missing"
    return out


def delatin_selftest() -> str:
    """Simplify a small known surface and report how this pydelatin build orders
    rows, and whether the result meets the tolerance."""
    try:
        import numpy as np

        from .ridge_core import survey

        yy, xx = np.mgrid[0:40, 0:50]
        z = (np.sin(xx / 6.0) * 3 + yy * 0.2 + (xx * yy) / 400.0).astype(np.float32)
        D = survey._delatin()
        if D is None:
            return "pydelatin not importable"
        tin = D(z, max_error=0.25)
        v, how = survey._orient(np.asarray(tin.vertices, dtype=float), z)
        if v is None:
            return how
        v2, t, method = survey.simplify_block(z.astype(float), 0.25)
        err = survey.tin_max_error(v2, t, z.astype(float))
        return f"ok: {how}; {len(t)} triangles; max error {err:.3f}; method {method}"
    except Exception as e:
        return f"failed: {e.__class__.__name__}: {e}"
