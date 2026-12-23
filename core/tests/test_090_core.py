"""0.90.0: Ridge keeps the Python errors in its own code that the app showed; Terrain Precision's defaults for a
new project; Graded ground's names; Holds its ground beside a retaining wall."""

import sys

from ridge_core import log


def test_an_error_in_ridges_code_is_kept_with_its_traceback(tmp_path):
    """Fen 261217: "lets have ridge catch python errors too just in case" (a Python error in QGIS, seen only in
    QGIS's own log)."""
    shown = []
    before = sys.excepthook
    sys.excepthook = lambda *a: shown.append(a)
    try:
        remove = log.install_hook("test_090_core")
        log.follow(tmp_path / "diag.txt")

        def boom():
            raise RuntimeError("wrapped C/C++ object of type QToolButton has been deleted")

        try:
            boom()
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        assert len(shown) == 1  # (the app's own hook still shows it)
        assert "QToolButton" in log.errors()[0] and "Traceback" in log.errors()[0]
        assert any("Python error: RuntimeError" in line for line in log.recent())
        assert "boom" in (tmp_path / "diag.txt").read_text(encoding="utf-8")
        # an error in someone else's code is the app's alone
        n = len(log.errors())
        try:
            exec(compile("raise ValueError('not ours')", "/elsewhere/plugin.py", "exec"), {})
        except ValueError:
            kind, err, tb = sys.exc_info()
            assert not log.uncaught(kind, err, tb.tb_next, "test_090_core")
        assert len(log.errors()) == n and len(shown) == 1
        remove()
        assert sys.excepthook is not None and not hasattr(sys.excepthook, "ridge_before")
    finally:
        log.follow(None)
        sys.excepthook = before


def test_a_new_projects_terrain_precision_is_fens(tmp_path, monkeypatch):
    """Fen 261217 (a screenshot of what he wants, then "can you make property smoothing 1 and surroundings smoothing
    2?"; "Meshed once can just be the default for new projects")."""

    from ridge_core import terrain_display as td
    from ridge_core.project import RidgeProject
    from conftest import EPSG, ORIGIN

    monkeypatch.setattr(td, "user_defaults", lambda: {})
    p = RidgeProject.create("New", EPSG, *ORIGIN, tile_size=50.0)
    assert td.graded_ground(p) == "operations"  # (a file with none stored: as it was graded)
    td.new_project_meshes(p)
    prec = td.precision(p)
    assert {z["mesh"] for m in prec.values() for z in m.values()} == {"quality"}
    assert prec["draft"]["project"]["tolerance"] == 0.20 and prec["draft"]["project"]["smoothing"] == 0.0
    assert prec["exact"]["project"]["smoothing"] == 0.0
    assert prec["exact"]["property"]["smoothing"] == 1.0 and prec["exact"]["background"]["smoothing"] == 2.0
    assert td.graded_ground(p) == "once"
    # Graded ground: Meshed once first, the old way named Cumulative meshing, last
    assert [k for k, _l in td.GRADED_GROUND] == ["once", "quality", "operations"]
    assert dict(td.GRADED_GROUND)["operations"] == "Cumulative meshing"
    # a project's Exact tolerances are its zones' (the New project dialog starts at Fen's: NEW_PROJECT_FT)
    assert td.NEW_PROJECT_FT["exact"]["project"]["tolerance"] == 0.10
    assert td.NEW_PROJECT_FT["exact"]["property"]["tolerance"] == 0.50
    assert td.NEW_PROJECT_FT["exact"]["background"]["tolerance"] == 1.00
