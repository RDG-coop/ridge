"""One QGIS application for every QGIS test module (a second one crashes QGIS)."""

import sys
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# (0.97.0) Ridge's own textures folder for this run alone: the suites run side by side, and a texture another suite
# writes into the shared one turned a list's "Not downloaded yet" into "In …" between two refreshes of this panel
if "RIDGE_TEXTURES" not in os.environ:
    import tempfile

    os.environ["RIDGE_TEXTURES"] = tempfile.mkdtemp(prefix="ridge-qgis-textures-")


@pytest.fixture(scope="session")
def qgis_app():
    from qgis.core import QgsApplication

    app = QgsApplication.instance()
    if app is None:
        app = QgsApplication([], True)
        app.setPrefixPath("/usr", True)
        app.initQgis()
    yield app


@pytest.fixture(autouse=True)
def _close_panels(monkeypatch):
    """Every panel a test makes stops listening to the QGIS project when the test ends (as
    unloading the plugin does), so nothing it queued runs during the next test. A panel made
    with RidgeDock(...) directly, not through a helper, was left listening and aborted a later
    test inside Qt (test_panel_background_task, then the QGIS-project save test)."""
    try:
        from ridge_qgis.dock import RidgeDock
    except ImportError:
        yield
        return
    made = []
    real_init = RidgeDock.__init__

    def init(self, *a, **k):
        real_init(self, *a, **k)
        made.append(self)

    monkeypatch.setattr(RidgeDock, "__init__", init)
    yield
    while made:
        made.pop().close_down()


@pytest.fixture(autouse=True)
def _new_projects_exact(monkeypatch):
    """A new project starts in Draft from 0.38 (Fen 261208). These tests were written on Exact terrain and
    go on measuring it; test_a_new_project_starts_in_draft checks the default itself."""
    from ridge_qgis.ridge_core.intake import newproject

    monkeypatch.setattr(newproject, "NEW_PROJECT_MODE", "exact")


@pytest.fixture(autouse=True)
def _no_blocking_message_boxes(monkeypatch):
    """A message box waits for a click nobody can give in a headless run, so a test that showed
    one used to hang (CI ran for over 30 minutes). Here a box returns at once: questions answer
    No, notices OK. An error box a test didn't expect fails that test with the error's text.
    Tests that expect a box patch QMessageBox themselves, which replaces this."""
    from qgis.PyQt.QtWidgets import QMessageBox

    errors = []

    def critical(_parent, _title, text, *a, **k):
        errors.append(text)
        return QMessageBox.StandardButton.Ok

    def notice(*a, **k):
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", critical)
    monkeypatch.setattr(QMessageBox, "warning", notice)
    monkeypatch.setattr(QMessageBox, "information", notice)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)

    def shown(box):  # a box built and shown with exec() (the error report): counted, never waited on
        if box.icon() == QMessageBox.Icon.Critical:
            errors.append(box.text() + "\n" + (box.detailedText() or "")[-1500:])
        return QMessageBox.StandardButton.Ok

    # (0.11.1: the error report's own box waited for a click and a full run hung for 25 minutes)
    monkeypatch.setattr(QMessageBox, "exec", shown)
    yield
    assert not errors, "Ridge showed an error box: " + " | ".join(errors)


_STATUS = [0]


def pytest_sessionfinish(session, exitstatus):
    _STATUS[0] = int(exitstatus)


def pytest_unconfigure(config):
    """Once pytest has said everything, leave without Python's and Qt's clean-up (0.23): with dozens of
    panels made by the tests and no event loop to finish their pending deletes, the two clean-ups met in
    the wrong order and the process crashed after every test had passed. QGIS itself runs an event loop
    and deletes Ridge's panel when the plugin unloads."""
    import os
    import sys

    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_STATUS[0])


SLOT_ERRORS: list = []  # an error raised in a Qt slot (a timer, a button): PyQt aborts the whole run on one


@pytest.fixture(autouse=True)
def _slot_errors_fail_the_test(monkeypatch):
    """0.59.0: a Python error in a slot while a test pumped events aborted QGIS with no traceback (once, under the
    full run's load: not repeatable alone). With a hook of our own PyQt reports it instead: the traceback printed
    and the test that was running failed with it."""
    import traceback

    SLOT_ERRORS.clear()

    def hook(kind, value, tb):
        SLOT_ERRORS.append("".join(traceback.format_exception(kind, value, tb)))
        sys.__stderr__.write(SLOT_ERRORS[-1])

    monkeypatch.setattr(sys, "excepthook", hook)
    yield
    errors = list(SLOT_ERRORS)
    SLOT_ERRORS.clear()
    assert not errors, "an error in a Qt slot during the test:\n" + errors[0]
