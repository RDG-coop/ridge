"""Work Areas: the list, one used, drawn and reshaped, or taken from the property (workarea.py); display only.

The session's part that was `HostSession.WorkAreaMixin` (moved in 0.105.6, the outside review of 0.102.0's R5: the
session composed of services); `session.workareas` in both apps.
"""

from __future__ import annotations


class WorkAreaService:
    """Work Areas's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- the work area (0.43, ridge_core.workarea): display only; whether it is on is each app's own
    def work_area(self):
        from . import workarea

        return workarea.outline(self.project)

    def set_work_area(self, geom_local, name: str = "") -> str:
        """Keep this outline (local coordinates) as a new work area, used now. Returns what the panel says."""
        from . import workarea

        workarea.set_outline(self.project, geom_local, name)
        self.session.ifc_dirty = True
        return workarea.said(self.project, True)

    def clear_work_area(self) -> None:
        from . import workarea

        workarea.clear(self.project)
        self.session.ifc_dirty = True

    # 0.71.0 (Fen 261215: "a standard list that has all the standard features, that each list calls"): every list of
    # listkinds goes through these, the same way in both apps

    def work_area_items(self) -> list:
        from . import panel

        return panel.work_area_items(self.project) if self.project is not None else []

    def add_work_area(self, geom_local, name: str = "") -> str:
        """A new work area from an outline (local coordinates), used now. Returns its id."""
        from . import workarea

        ident = workarea.add(self.project, geom_local, name)
        self.session.ifc_dirty = True
        return ident

    def reshape_work_area(self, ident, geom_local) -> bool:
        """A work area's outline replaced (0.79.0: its drawn rectangle reshaped). True when it changed."""
        from . import workarea

        if not workarea.reshape(self.project, ident, geom_local):
            return False
        self.session.ifc_dirty = True
        return True

    def add_work_area_from_property(self) -> str:
        """A new work area from the property boundary (a context layer), used now. Returns its id."""
        from . import workarea

        geom, layer = workarea.property_outline(self.project)
        return self.add_work_area(geom, layer)

    def remove_work_area(self, ident) -> bool:
        from . import workarea

        gone = workarea.remove(self.project, ident)
        self.session.ifc_dirty = self.session.ifc_dirty or gone
        return gone

    def rename_work_area(self, ident, name) -> bool:
        from . import workarea

        done = workarea.rename(self.project, ident, name)
        self.session.ifc_dirty = self.session.ifc_dirty or done
        return done

    def use_work_area(self, ident) -> None:
        """Use this one ("" none): only one at a time."""
        from . import workarea

        workarea.use(self.project, ident)
        self.session.ifc_dirty = True

    def work_area_used(self) -> str:
        from . import workarea

        return workarea.active_id(self.project) if self.project is not None else ""

    def work_area_said(self, on: bool) -> str:
        from . import workarea

        return (
            workarea.said(self.project, on, self.session.terrain_extent() if on else None)
            if self.project is not None
            else ""
        )
