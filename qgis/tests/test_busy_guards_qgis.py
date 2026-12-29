"""Main-thread UI/timer handlers must never touch the IFC model while a QgsTask is running."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _make_stub_session(calls: list[str]):
    def _boom(name: str):
        def fn(*_a, **_kw):
            calls.append(name)
            raise AssertionError(f"{name} was called while a background task was running")

        return fn

    return SimpleNamespace(
        project=object(),
        path="/tmp/fake.ifc",
        sid="base",
        ifc_dirty=False,
        recovery={"when": "just now"},
        readout=SimpleNamespace(
            readout_on=True,
            readout_text_size=10.0,
            readout_background=(0, 0, 0),
            readout_opacity=0.8,
            readout_notes=(),
            readout_lines=_boom("readout_lines"),
        ),
        together=SimpleNamespace(team_tick=_boom("team_tick"), team=_boom("team")),
        timeline=SimpleNamespace(set_timeline=_boom("set_timeline")),
        dxf=SimpleNamespace(
            cad_export_path=_boom("cad_export_path"),
            cad_export_status=_boom("cad_export_status"),
            last_cad_export=None,
        ),
        plants=SimpleNamespace(
            plant_to_follow=_boom("plant_to_follow"),
            reveal_plant=_boom("reveal_plant"),
        ),
        hud=SimpleNamespace(
            hud_set=_boom("hud_set"),
            hud_action=_boom("hud_action"),
            hud_target=_boom("hud_target"),
            hud_station_target=_boom("hud_station_target"),
        ),
        pending_edits=_boom("pending_edits"),
        adopt_new_grading=_boom("adopt_new_grading"),
        grading_waiting=_boom("grading_waiting"),
        edited_lines=_boom("edited_lines"),
        status_line=_boom("status_line"),
        can_undo=_boom("can_undo"),
        can_redo=_boom("can_redo"),
        undo_tip=_boom("undo_tip"),
        load_plants=_boom("load_plants"),
        load_snow=_boom("load_snow"),
        office_crs=_boom("office_crs"),
        office_crs_said=_boom("office_crs_said"),
        export_warning=_boom("export_warning"),
        flatten_to=_boom("flatten_to"),
        layer=lambda _role: None,
    )


def _run_busy_guard_checks(qgis_app) -> None:
    from qgis.core import QgsPointXY
    from qgis.gui import QgsMapCanvas
    from qgis.PyQt.QtWidgets import QMainWindow

    from ridge_qgis.dock import RidgeDock
    from ridge_qgis.hud_qt import HudBox, HudTool
    from ridge_qgis.list_providers import _Plants

    class _FakeIface:
        def __init__(self):
            self._win = QMainWindow()
            self._canvas = QgsMapCanvas()

        def mainWindow(self):
            return self._win

        def mapCanvas(self):
            return self._canvas

        def activeLayer(self):
            return None

        def messageBar(self):
            return None

        def __getattr__(self, _name):
            return lambda *a, **k: None

    calls: list[str] = []
    iface = _FakeIface()
    dock = RidgeDock(iface=iface)
    dock.session = _make_stub_session(calls)

    # _set_busy(True) disables top-bar project/undo/HUD controls cleanly and restores on False
    dock._set_busy(True, "Saving")
    assert dock._busy_now is True
    for name in (
        "refresh_btn",
        "save_btn",
        "save_as_btn",
        "flatten_btn",
        "close_btn",
        "reload_btn",
        "new_btn",
        "open_btn",
        "hud_btn",
        "undo_btn",
        "redo_btn",
    ):
        assert getattr(dock, name).isEnabled() is False

    # None of the timer/UI/signal handlers may touch session.project / model while _busy_now is True
    dock._update_pending()
    dock._update_status()
    dock.update_badges()
    dock._team_tick()
    assert dock.show_readout() == []
    dock._show_undo()
    dock._status_action("recover")
    dock._timeline_set(pos=0.5)
    dock._timeline_redraw()
    dock.reload()
    dock.close_project()
    dock.new_project()
    dock.open_project("/tmp/nonexistent.ifc")
    dock.flatten()

    provider = _Plants(dock)
    assert provider.follow_map_selection() is False

    box = HudBox(dock)
    box._set("Height", 1.0)
    box._act("promote")
    tool = HudTool(dock)
    assert tool.click(QgsPointXY(0.0, 0.0)) is None

    assert calls == []

    # Releasing _set_busy(False) restores UI controls cleanly
    dock.session = None
    dock._set_busy(False)
    assert dock._busy_now is False
    assert dock.new_btn.isEnabled() is True
    assert dock.open_btn.isEnabled() is True
    assert dock.hud_btn.isEnabled() is True
    assert dock.save_btn.isEnabled() is False

    tool.box.close()
    box.close()
    dock.close_down()
    dock.deleteLater()
    iface._canvas.deleteLater()
    iface._win.deleteLater()


def test_background_task_guards_skip_main_thread_model_access(qgis_app):
    """While _busy_now is True, timers/status/HUD/selection callbacks never read project.model."""
    _run_busy_guard_checks(qgis_app)


if __name__ == "__main__":
    from qgis.core import QgsApplication

    from ridge_qgis import deps

    # Standalone QGIS CLI on macOS cannot dlopen external ifcopenshell wheels due to Team ID
    # code signing; provide a stub module only in direct CLI execution so full RidgeDock builds.
    if deps.missing():
        import importlib.abc
        import importlib.machinery
        import types

        class _StubFinder(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname.split(".")[0] in {"ifcopenshell", "shapely"}:
                    return importlib.machinery.ModuleSpec(fullname, _StubLoader(), is_package=True)
                return None

        class _StubLoader(importlib.abc.Loader):
            def create_module(self, spec):
                mod = types.ModuleType(spec.name)
                mod.__path__ = []
                if spec.name == "ifcopenshell.api":
                    mod.post_listeners = {}
                    mod.pre_listeners = {}
                return mod

            def exec_module(self, module):
                pass

        sys.meta_path.insert(0, _StubFinder())
        deps.missing = lambda: []

    app = QgsApplication([], True)
    app.initQgis()
    _run_busy_guard_checks(app)
    app.exitQgis()
    print("OK")
