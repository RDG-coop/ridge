"""Whether a newer Ridge is in RDG's plugin repository (0.105.24, Fen 261222: "is there a way that the plugin itself
in both apps can check if there's an update"; "roll that release updates right in Ridge into the next build").

Each app's own updater installs from RDG's repository (Blender's extensions, QGIS's plugin manager); Ridge only says
that there is something to install, and starts that updater when asked.

* What is read: the repository's public listing for the app (`LISTINGS`), nothing else. Nothing about the person,
  the computer or the project is sent: a plain request under a generic name.
* When: at most once a day (`EVERY`), remembered in Ridge's folder on this computer (`updates.json`), asked in the
  background so nothing waits for it. With no network it says nothing and tries again the next day.
* Off: Advanced > Check for updates (kept on this computer).
"""

from __future__ import annotations

import json
import re
import threading
import time

LISTINGS = {
    "blender": "https://rdg-coop.github.io/RDG-Plugins/blender/index.json",
    "qgis": "https://rdg-coop.github.io/RDG-Plugins/qgis/plugins.xml",
}
EVERY = 24 * 3600.0  # seconds between two looks at the listing
TIMEOUT = 8.0
_STATE: dict = {}  # app -> {"latest": str, "checked": float}; filled from the file and by the background look
_LOCK = threading.Lock()


def parse(app: str, text: str) -> str:
    """Ridge's version in a listing's text ("" when it isn't listed)."""
    if app == "blender":
        for row in json.loads(text).get("data", []):
            if str(row.get("id")) == "ridge":
                return str(row.get("version") or "")
        return ""
    m = re.search(r'<pyqgis_plugin\s+name="Ridge"\s+version="([^"]+)"', text)
    return m.group(1) if m else ""


def _key(version: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(version))[:4])


def newer(listed: str, mine: str) -> bool:
    """Whether the listed version is later than the one running."""
    return bool(listed) and _key(listed) > _key(mine)


def _file():
    from .merge import user_cache_root

    return user_cache_root() / "updates.json"


def _read() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    try:
        path = _file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError:
        pass  # (a convenience: with nowhere to remember it, it looks again next time)


def enabled() -> bool:
    return bool(_read().get("enabled", True))


def set_enabled(on: bool) -> None:
    data = _read()
    data["enabled"] = bool(on)
    _write(data)


def _fetch(url: str) -> str:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "ridge-update-check"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (a fixed https address of RDG's)
        return r.read().decode("utf-8", "replace")


def look(app: str, fetch=_fetch, now=None) -> str:
    """Read the listing now and remember what it says. Returns Ridge's version there ("" when it could not be read:
    said in the log, never an error for the person)."""
    from . import log

    now = time.time() if now is None else now
    try:
        latest = parse(app, fetch(LISTINGS[app]))
    except Exception as e:  # noqa: BLE001 (no network, a listing that changed: nothing to say to the person)
        log.note(f"The update check could not read RDG's plugin listing ({type(e).__name__}); it tries again later")
        latest = ""
    with _LOCK:
        data = _read()
        row = dict(data.get(app) or {})
        row["checked"] = now
        if latest:
            row["latest"] = latest
        data[app] = row
        _write(data)
        _STATE[app] = row
    return latest


def available(app: str, mine: str, background: bool = True, fetch=_fetch, now=None) -> str:
    """The newer version to say ("" when there is none known). Never waits: what was last read is answered, and
    when that is older than a day the listing is read again in the background (or at once, for the tests)."""
    if not enabled():
        return ""
    now = time.time() if now is None else now
    row = _STATE.get(app)
    if row is None:
        row = _STATE[app] = dict(_read().get(app) or {})
    import os

    quiet = fetch is _fetch and "PYTEST_CURRENT_TEST" in os.environ  # (the suites never reach for the network)
    if now - float(row.get("checked") or 0.0) >= EVERY and not row.get("looking") and not quiet:
        row["looking"] = True
        if background:
            threading.Thread(target=look, args=(app, fetch), daemon=True).start()
        else:
            look(app, fetch, now)
            row = _STATE[app]
    latest = str(row.get("latest") or "")
    return latest if newer(latest, mine) else ""


def said(app: str, mine: str, **kw) -> str:
    """The line the top of the panel shows, or ""."""
    v = available(app, mine, **kw)
    return f"Ridge {v} is available" if v else ""


def forget() -> None:
    """What this session remembers (the tests; the file on the computer stays)."""
    _STATE.clear()
