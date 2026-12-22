"""The Wetness Index: its settings in the IFC, its saved result in the cache folder, what it says (wetness.py).

The session's part that was `HostSession.WetnessMixin` (moved in 0.105.8, the outside review of 0.102.0's R5: the
session composed of services); `session.wetness` in both apps.
"""

from __future__ import annotations


class WetnessService:
    """The Wetness Index's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # Wetness Index (0.66.0, Fen 261215; ridge_core.wetness): its settings in the IFC, its result in the cache folder
    wetness_on = False

    def set_wetness(self, on=None, **values) -> None:
        """Show it or not (a view setting), and its settings (storm, depth_in, show: kept in the IFC)."""
        from . import wetness

        if on is not None:
            self.wetness_on = bool(on)
        have = wetness.settings(self.project)
        for k, v in values.items():
            if v is None or have.get(k) == v:  # (as it is: nothing written)
                continue
            wetness.set_setting(self.project, k, v)
            self.session.ifc_dirty = True

    def wetness_saved(self):
        """This state's last result (wetness.load), or None."""
        from . import wetness

        return wetness.load(self.project, self.session.sid) if self.project is not None else None

    def wetness_status(self) -> str:
        """What the panel says about it: its range and how much is wet, and what was assumed."""
        from . import wetness

        saved = self.wetness_saved()
        notes = [str(n) for n in saved["notes"]] if saved is not None and "notes" in saved else []
        return "; ".join([wetness.describe(saved), *notes])
