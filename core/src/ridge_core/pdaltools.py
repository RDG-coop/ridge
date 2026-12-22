"""Finding and running PDAL, without asking for a path.

RDG request (0.7.0): the lidar scripts asked for the PDAL path on every run, defaulting to one
Mac's MacPorts path. Ridge looks for PDAL itself, in this order:

1. PDAL's Python bindings (``import pdal``), when the app's Python has them;
2. the ``pdal`` command: a path saved once in Ridge's settings, then PATH, then the app's own
   folders (QGIS ships PDAL tools), then the usual install places (MacPorts, Homebrew,
   OSGeo4W, conda environments).

When none is found it says so in plain words, with how to install PDAL and how to tell Ridge
where it is (once). Pipelines are plain PDAL JSON; both routes run the same JSON.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


class PdalNotFound(RuntimeError):
    """No way to run PDAL here; the message says what to do."""


class PdalFailed(RuntimeError):
    """A pipeline ran and failed; the message has PDAL's own words."""


HOW_TO_INSTALL = (
    "Ridge needs PDAL (free point cloud software) for this step and couldn't find it.\n"
    "• macOS: install it with Homebrew (brew install pdal) or MacPorts (sudo port install pdal).\n"
    "• Windows: install it with OSGeo4W (choose the pdal package) or conda (conda install -c conda-forge pdal).\n"
    "Then run this again: Ridge finds it by itself. If it is somewhere unusual, set its path once in "
    "Ridge › Tools and Advanced › PDAL (find it with 'which pdal' on macOS, 'where pdal' on Windows)."
)


class PdalTools:
    """How PDAL is run on this computer (bindings or the pdal command)."""

    def __init__(self, saved_path: str = "", app_prefix: str = "", log=None):
        self.saved_path = (saved_path or "").strip()
        self.app_prefix = app_prefix or ""
        self.log = log or (lambda *_a: None)
        self._exe = None
        self._bindings = None

    # ------------------------------------------------------------------ finding

    @property
    def bindings(self) -> bool:
        if self._bindings is None:
            try:
                import pdal  # noqa: F401

                self._bindings = True
            except ImportError:
                self._bindings = False
        return self._bindings

    def candidates(self) -> list:
        """Places a pdal command may be, most specific first."""
        home = Path.home()
        out = []
        if self.saved_path:
            out.append(self.saved_path)
        w = shutil.which("pdal")
        if w:
            out.append(w)
        pre = self.app_prefix
        if pre:
            out += [
                os.path.join(pre, "bin", "pdal"),
                os.path.join(pre, "bin", "pdal.exe"),
                os.path.join(pre, "MacOS", "pdal"),
                os.path.join(os.path.dirname(pre), "MacOS", "pdal"),
                os.path.normpath(os.path.join(pre, "..", "MacOS", "bin", "pdal")),
            ]
        out += [
            "/opt/local/bin/pdal",  # MacPorts
            "/opt/homebrew/bin/pdal",  # Homebrew (Apple silicon)
            "/usr/local/bin/pdal",  # Homebrew (Intel), source builds
            "/usr/bin/pdal",
            r"C:\OSGeo4W\bin\pdal.exe",
            r"C:\OSGeo4W64\bin\pdal.exe",
            os.path.join(sys.prefix, "bin", "pdal"),
            os.path.join(sys.prefix, "Library", "bin", "pdal.exe"),
        ]
        for root in ("miniconda3", "miniforge3", "mambaforge", "anaconda3", "micromamba", ".conda"):
            out += sorted(glob.glob(str(home / root / "envs" / "*" / "bin" / "pdal")))
            out += sorted(glob.glob(str(home / root / "envs" / "*" / "Library" / "bin" / "pdal.exe")))
            out.append(str(home / root / "bin" / "pdal"))
        return list(dict.fromkeys(out))

    @property
    def executable(self) -> str | None:
        if self._exe is None:
            self._exe = next((c for c in self.candidates() if os.path.isfile(c) and os.access(c, os.X_OK)), "")
        return self._exe or None

    @property
    def available(self) -> bool:
        return self.bindings or self.executable is not None

    def describe(self) -> str:
        if self.bindings:
            return "PDAL's Python bindings"
        if self.executable:
            return f"the pdal command at {self.executable}"
        return "not found"

    def require(self):
        if not self.available:
            raise PdalNotFound(HOW_TO_INSTALL)

    # ------------------------------------------------------------------ running

    def run(self, pipeline: list | dict, label: str = "PDAL") -> int:
        """Run a pipeline (list of stages, or {"pipeline": [...]}). Returns the point count
        when known (bindings), else -1. Raises PdalNotFound / PdalFailed."""
        self.require()
        spec = pipeline if isinstance(pipeline, dict) else {"pipeline": pipeline}
        text = json.dumps(spec)
        self.log(f"{label}: running with {self.describe()}")
        if self.bindings:
            import pdal

            try:
                p = pdal.Pipeline(text)
                n = p.execute()
            except RuntimeError as e:
                raise PdalFailed(f"{label} failed: {e}") from e
            return int(n)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write(text)
            path = fh.name
        try:
            r = subprocess.run([self.executable, "pipeline", path], capture_output=True, text=True)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if r.returncode != 0:
            err = "\n".join(line for line in (r.stderr or r.stdout or "").splitlines() if line.strip())[-1500:]
            raise PdalFailed(f"{label} failed (PDAL said):\n{err}")
        return -1

    def info(self, path) -> dict:
        """pdal info --summary of a file (bounds, count, srs)."""
        self.require()
        if self.bindings:
            import pdal

            p = pdal.Pipeline(json.dumps({"pipeline": [str(path)]}))
            p.execute()
            return json.loads(p.metadata) if isinstance(p.metadata, str) else p.metadata
        r = subprocess.run([self.executable, "info", "--summary", str(path)], capture_output=True, text=True)
        if r.returncode != 0:
            raise PdalFailed(f"Couldn't read {Path(path).name}: {r.stderr.strip()[-500:]}")
        return json.loads(r.stdout)

    @staticmethod
    def bounds(info: dict):
        """(xmin, ymin, zmin, xmax, ymax, zmax) from pdal info output."""
        s = info.get("summary") or info.get("metadata", {}).get("summary") or info
        b = s.get("bounds", {})
        return b["minx"], b["miny"], b["minz"], b["maxx"], b["maxy"], b["maxz"]
