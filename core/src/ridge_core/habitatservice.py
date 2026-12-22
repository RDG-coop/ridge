"""Habitat Pattern: worked out on asking and kept until the state or its settings change; reports, never scores
(habitat.py).

The session's part that was `HostSession.HabitatMixin` (moved in 0.105.5, the outside review of 0.102.0's R5: the
session composed of services); `session.habitat` in both apps.
"""

from __future__ import annotations

import numpy as np


class HabitatService:
    """Habitat Pattern's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- Habitat Pattern (0.47; ridge_core.habitat): worked out on asking, kept until the state, its settings or
    # Work out again change it

    _habitat = None  # (sid, the view)

    def habitat_view(self, force=False):
        from . import habitat

        if self.project is None:
            return None
        if force or self._habitat is None or self._habitat[0] != self.session.sid:
            if not force and self._habitat is None:
                return None  # (not asked yet: the list says so; nothing slow on opening the panel)
            self._habitat = (self.session.sid, habitat.view(self.project, self.session.sid))
        return self._habitat[1]

    def work_out_habitat(self):
        """The habitat pattern for the state shown (Work out again). Returns the view."""
        self._habitat = None
        return self.habitat_view(force=True)

    def habitat_items(self):
        from . import panel

        return panel.habitat_items(self.project, self.habitat_view())

    def habitat_options(self, ident):
        from . import panel

        return panel.habitat_options(self.project, ident, self.habitat_view())

    def set_habitat_option(self, ident, key, value) -> None:
        from . import habitat

        habitat.set_setting(self.project, key, value)
        self.session.ifc_dirty = True
        if self._habitat is not None:
            self.work_out_habitat()

    def clearing_habitat_effect(self, guid) -> list:
        """A clearing's woodland and interior before and after (its button). Kept for its options."""
        from . import habitat

        lines = habitat.clearing_effect(self.project, self.project.model.by_guid(guid), self.session.sid)
        if not hasattr(self, "_habitat_effects") or self._habitat_effects is None:
            self._habitat_effects = {}
        self._habitat_effects[(guid, self.session.sid)] = lines
        return lines

    def habitat_lines(self) -> dict:
        """What the apps draw ({kind: [(n, 2) local rings]}): woodland outlines, interiors, pool rings."""
        import shapely

        hv = self._habitat[1] if self._habitat is not None and self._habitat[0] == self.session.sid else None
        out = {"woodland": [], "interior": [], "pool": [], "edge_hard": [], "edge_soft": [], "edge_open": [],
               "corridor_strip": [], "corridor_line": [], "corridor_stepping": [], "corridor_open": [],
               "corridor_broken": []}  # fmt: skip
        if hv is None:
            return out

        def rings(g):
            for part in shapely.get_parts(g):
                if part.geom_type == "Polygon" and not part.is_empty:
                    for r in (part.exterior, *part.interiors):
                        yield np.asarray(r.coords, float)[:, :2]

        for p in hv["patches"]:
            out["woodland"] += list(rings(p.outline))
            out["interior"] += list(rings(p.interior))
        for q in hv["pools"]:
            for g in (q.outline, q.envelope, q.critical):
                out["pool"] += list(rings(g))
        for es in (hv.get("edges") or {}).values():
            for e in es:
                out["edge_" + e.kind].append(np.asarray(e.line.coords, float)[:, :2])
        for c in hv.get("corridors") or []:
            out["corridor_" + c.kind].append(np.asarray(c.line.coords, float)[:, :2])
        return out
