"""Spot elevations: the list, each spot's options, added, moved and removed; worked out each time, never stored
(spots.py).

The session's part that was `HostSession.SpotMixin` (moved in 0.105.7, the outside review of 0.102.0's R5: the
session composed of services); `session.spots` in both apps.
"""

from __future__ import annotations


class SpotService:
    """Spot elevations' part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- Labels › Spot elevations (0.45, Fen 261210; ridge_core.spots)

    def spot_marks(self) -> list:
        """Every spot worked out in the state shown (each app draws them: a circle with a cross, the number)."""
        from . import spots

        return spots.place(self.project, self.session.sid) if self.project is not None else []

    def spot_items(self):
        from . import panel

        return panel.spot_items(self.project, self.session.sid)

    def spot_options(self, guid):
        from . import panel

        return panel.spot_options(self.project, self.session.sid, guid)

    def add_spot(self, xy=None, op="", at="", name="") -> str:
        """A new spot: at a point (x, y local), or tied to a terrain operation's vertex (its number, from 1, or
        id) or station (its key). Returns its GlobalId."""
        from . import grading, spots, stations

        if xy is None and not op:
            raise ValueError("Put a spot at a point, or on a vertex or station of a terrain operation")
        tied = spots.FREE
        if op:
            el = grading.current_in(self.project, self.project.model.by_guid(op), self.session.sid)
            ids = stations.ensure_vertex_ids(el)
            if str(at).isdigit() and 1 <= int(at) <= len(ids):
                tied, at = spots.VERTEX, ids[int(at) - 1]
            elif at in ids:
                tied = spots.VERTEX
            elif any(x.key == at for x in stations.layout(self.project, el).stations):
                tied = spots.STATION
            else:
                raise ValueError("Choose a vertex or a station of that terrain operation")
        s = spots.Spot.create(self.project, name or spots.next_name(self.project), xy, tied, op, at)
        self.session.ifc_dirty = True
        return s.guid

    def set_spot_option(self, guid, key, value) -> None:
        from . import spots

        s = spots.Spot.get(self.project, guid)
        if key == "decimals":
            value = int(value)
        elif key == "tied" and value != spots.FREE and s.params["tied"] == spots.FREE:
            here = spots.place(self.project, self.session.sid, [s])[0]
            if here.xy is not None:  # (a free spot keeps its point, for when it is made free again)
                s.set(x=here.xy[0], y=here.xy[1])
        elif key == "tied" and value == spots.FREE:
            here = spots.place(self.project, self.session.sid, [s])[0]
            if here.xy is not None:  # (made free where it was)
                s.set(x=here.xy[0], y=here.xy[1])
        elif key == "op":
            s.set(at="")
        s.set(**{key: value})
        self.session.ifc_dirty = True

    def rename_spot(self, guid, name) -> bool:
        from . import spots

        ok = spots.Spot.get(self.project, guid).rename(name)
        self.session.ifc_dirty = self.session.ifc_dirty or ok
        return ok

    def remove_spot(self, guid) -> None:
        from . import spots

        spots.Spot.get(self.project, guid).remove()
        self.session.ifc_dirty = True

    def move_spot(self, guid, xy) -> None:
        """A free spot to another point (dragged in either app)."""
        from . import spots

        s = spots.Spot.get(self.project, guid)
        s.set(x=float(xy[0]), y=float(xy[1]), tied=spots.FREE)
        self.session.ifc_dirty = True
