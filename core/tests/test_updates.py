"""The update check (0.105.24): what a listing says, when it is read, and that it never waits or fails aloud."""

import json

import pytest

from ridge_core import merge, updates

BLENDER = json.dumps({"version": "v1", "data": [{"id": "frisbee", "version": "9.0.0"},
                                                 {"id": "ridge", "version": "0.105.30"}]})  # fmt: skip
QGIS = '<plugins><pyqgis_plugin name="Other" version="3.0"></pyqgis_plugin>' \
       '<pyqgis_plugin name="Ridge" version="0.105.30"><description>x</description></pyqgis_plugin></plugins>'  # fmt: skip


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.setattr(merge, "user_cache_root", lambda: tmp_path)
    updates.forget()
    yield tmp_path
    updates.forget()


def test_ridges_version_is_read_from_each_apps_listing():
    assert updates.parse("blender", BLENDER) == "0.105.30" and updates.parse("qgis", QGIS) == "0.105.30"
    assert updates.parse("blender", json.dumps({"data": []})) == "" and updates.parse("qgis", "<plugins/>") == ""
    assert updates.newer("0.105.30", "0.105.24") and updates.newer("0.106.0", "0.105.99")
    assert not updates.newer("0.105.24", "0.105.24") and not updates.newer("0.105.9", "0.105.24")
    assert not updates.newer("", "0.105.24")


def test_a_newer_version_is_said_and_the_listing_is_read_once_a_day(here):
    """Fen 261222: "check if there's an update": said when the listing has a later version; the listing read at most
    once a day, remembered on this computer; nothing said when it is the one running."""
    asked = []

    def fetch(url):
        asked.append(url)
        return BLENDER

    t0 = 1_000_000.0
    assert updates.said("blender", "0.105.24", background=False, fetch=fetch, now=t0) == "Ridge 0.105.30 is available"
    assert asked == [updates.LISTINGS["blender"]]
    assert updates.said("blender", "0.105.24", background=False, fetch=fetch, now=t0 + 3600) != "" and len(asked) == 1
    updates.forget()  # (another session, the same day: from the file, the listing not read)
    assert updates.said("blender", "0.105.24", background=False, fetch=fetch, now=t0 + 7200) != "" and len(asked) == 1
    assert updates.said("blender", "0.105.30", background=False, fetch=fetch, now=t0 + 7300) == ""  # (up to date)
    updates.said("blender", "0.105.24", background=False, fetch=fetch, now=t0 + updates.EVERY + 1)
    assert len(asked) == 2
    assert json.loads((here / "updates.json").read_text(encoding="utf-8"))["blender"]["latest"] == "0.105.30"


def test_no_network_says_nothing_and_switched_off_asks_nothing(here):
    def down(url):
        raise OSError("no network")

    assert updates.said("qgis", "0.105.24", background=False, fetch=down, now=5.0e6) == ""
    asked = []
    updates.set_enabled(False)
    updates.forget()
    assert (
        updates.said("qgis", "0.105.24", background=False, fetch=lambda u: asked.append(u) or QGIS, now=9.0e6) == ""
    )
    assert not asked and not updates.enabled()
    updates.set_enabled(True)
    assert updates.said("qgis", "0.105.24", background=False, fetch=lambda u: QGIS, now=9.0e6) != ""
