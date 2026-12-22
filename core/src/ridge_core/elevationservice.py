"""Color by elevation: the terrain's colours at its elevations, kept in the IFC; on or off is each app's view setting
(elevation.py).

The session's part that was `HostSession.ElevationMixin` (moved in 0.105.9, the outside review of 0.102.0's R5: the
session composed of services); `session.elevation` in both apps.
"""

from __future__ import annotations


class ElevationService:
    """Color by elevation's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- the terrain coloured by its elevation (0.26, Fen 261204; ridge_core.elevation)
    elevation_on = False  # (a view setting, like Show contours: not in the IFC)

    def elevation_stops(self) -> list:
        from . import elevation

        return elevation.stops(self.project)

    def set_elevation_stop(self, index, colour) -> list:
        from . import elevation

        out = elevation.set_stop(self.project, index, colour)
        self.session.ifc_dirty = True
        return out

    def reset_elevation_stops(self) -> list:
        from . import elevation

        out = elevation.reset(self.project)
        self.session.ifc_dirty = True
        return out
