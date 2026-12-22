"""Ridge for QGIS loads before its libraries are installed (GitHub issue #2).

A colleague's fresh QGIS had no IfcOpenShell: the plugin failed to load with
"No module named 'ifcopenshell'" instead of offering the Install button. These tests load the
plugin in a separate Python where IfcOpenShell, pydelatin and pythoncdt can't be imported."""

import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = textwrap.dedent(
    """
    import importlib.abc, os, sys

    BLOCKED = {"ifcopenshell", "pydelatin", "pythoncdt"}

    class Block(importlib.abc.MetaPathFinder):  # as if these were never installed
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in BLOCKED:
                raise ModuleNotFoundError(f"No module named '{name}'")
            return None

    blocker = Block()
    sys.meta_path.insert(0, blocker)
    sys.path.insert(0, sys.argv[1])
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from qgis.core import QgsApplication

    app = QgsApplication([], True)
    app.initQgis()
    from qgis.PyQt.QtWidgets import QMainWindow

    class Iface:
        def __init__(self):
            self.w = QMainWindow()

        def mainWindow(self):
            return self.w

        def __getattr__(self, name):  # every other QGIS call does nothing here
            return lambda *a, **k: None

    import ridge_qgis
    from ridge_qgis import deps

    plugin = ridge_qgis.classFactory(Iface())
    plugin.initGui()
    dock = plugin.dock
    assert deps.missing(), "the libraries should look missing in this test"
    assert dock.deps_box is not None and dock.session is None
    assert "ifcopenshell" in dock.deps_label.text()
    print("LOADED")

    # Install works (here: the block is lifted): the full panel builds in place.
    def fake_install(log=print):
        sys.meta_path.remove(blocker)
        log("installed (test)")
        return True

    deps.install = fake_install
    deps.missing = lambda: []
    assert dock.install_deps() is True
    assert hasattr(dock, "refresh_btn") and not dock._setup_only
    assert "installed (test)" in dock.logview.toPlainText()
    print("STARTED")
    dock.close_down()
    plugin.unload()
    """
)


def _run(tmp_path, script):
    import ridge_qgis

    f = tmp_path / "load_without_deps.py"
    f.write_text(script)
    home = tmp_path / "home"  # a fresh QGIS profile, so no Ridge dependency folder exists
    home.mkdir()
    env = {**__import__("os").environ, "HOME": str(home), "QT_QPA_PLATFORM": "offscreen"}
    return subprocess.run(
        [sys.executable, str(f), str(Path(ridge_qgis.__file__).parent.parent)],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )


def test_plugin_loads_without_ifcopenshell_and_offers_install(tmp_path):
    r = _run(tmp_path, SCRIPT)
    out = r.stdout + r.stderr
    assert "LOADED" in r.stdout, out[-4000:]
    assert "STARTED" in r.stdout, out[-4000:]


# ---------------------------------------------------------------- issue #28: QGIS 4.4 crashed at its start screen
# The crash report: a Python listener on the map's "drawing starts" signal, running on a broken Python,
# with a numpy loaded from the user's folder in front of QGIS's own (QGIS's pandas, pyarrow and
# shapely are built for QGIS's numpy). Ridge put its dependency folder FIRST on sys.path, and pip put
# the newest numpy in it.


def test_ridges_folder_comes_after_qgis_own_numpy(tmp_path, monkeypatch):
    import numpy

    from ridge_qgis import deps

    ours = tmp_path / "ridge_deps"
    ours.mkdir()
    monkeypatch.setattr(deps, "deps_dir", lambda: ours)
    monkeypatch.setattr(sys, "path", list(sys.path))
    deps.activate()
    deps.activate()  # (twice, as the plugin does: still once, still last)
    assert sys.path.count(str(ours)) == 1
    qgis_numpy = str(Path(numpy.__file__).parent.parent)
    home = [i for i, p in enumerate(sys.path) if p and Path(p).resolve() == Path(qgis_numpy).resolve()]
    assert home, "QGIS's numpy folder should be on the path"
    assert sys.path.index(str(ours)) > home[0], "Ridge's folder must never come before QGIS's numpy"


def test_install_keeps_qgis_own_numpy(tmp_path, monkeypatch):
    import numpy

    from ridge_qgis import deps

    ours = tmp_path / "profile" / "python" / "ridge_deps"
    ours.mkdir(parents=True)
    monkeypatch.setattr(deps, "deps_dir", lambda: ours)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(deps, "find_python", lambda: Path(sys.executable))
    monkeypatch.setattr(deps, "missing", lambda: [])
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, "", ""

    def run(cmd, **k):
        seen["cmd"] = cmd
        return Done()

    monkeypatch.setattr(deps.subprocess, "run", run)
    said = []
    assert deps.install(log=said.append) is True
    cmd = seen["cmd"]
    assert "--constraint" in cmd, cmd
    pins = Path(cmd[cmd.index("--constraint") + 1]).read_text()
    assert f"numpy=={numpy.__version__}" in pins
    assert any("Keeping QGIS's own" in s for s in said), said


def test_the_maps_timing_listeners_leave_with_the_panel(qgis_app):
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtWidgets import QMainWindow

    from ridge_qgis.dock import RidgeDock

    canvas = QgsMapCanvas()
    win = QMainWindow()

    class Iface:
        def mapCanvas(self):
            return canvas

        def mainWindow(self):
            return win

        def __getattr__(self, name):
            return lambda *a, **k: None

    before = (canvas.receivers(canvas.renderStarting), canvas.receivers(canvas.mapCanvasRefreshed))
    dock = RidgeDock(Iface(), win)
    import gc

    gc.collect()  # (a listener made inside a function and dropped would be gone now)
    canvas.renderStarting.emit()
    canvas.mapCanvasRefreshed.emit()  # the panel's own methods run: nothing freed is called
    assert dock._map_started == 0.0
    assert canvas.receivers(canvas.renderStarting) == before[0] + 1
    dock.close_down()
    assert (canvas.receivers(canvas.renderStarting), canvas.receivers(canvas.mapCanvasRefreshed)) == before
    canvas.renderStarting.emit()  # nothing of Ridge's runs after the panel has gone
