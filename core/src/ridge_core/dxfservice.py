"""The DXF export: the open state's finished linework on the office's CAD layers, the file remembered for each phase
and state so Refresh writes it again (cadexport.py).

The session's part that was `HostSession.DxfMixin` (moved in 0.105.9, the outside review of 0.102.0's R5: the
session composed of services); `session.dxf` in both apps.
"""

from __future__ import annotations


class DxfService:
    """The DXF export's part of the session: the last export, said in the panel."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # The DXF export (0.41, Fen 261209; ridge_core.cadexport): the open state's finished linework on the
    # office's CAD layers; the file is remembered for this phase and state, so Refresh writes it again
    last_cad_export = None  # the last export's Result (its notes are shown in the panel)

    def cad_export_path(self):
        """Where this phase and state were last exported to (None: not yet)."""
        from . import cadexport

        return None if self.project is None else cadexport.kept_path(self.session)

    def cad_export_default(self):
        from . import cadexport

        return None if self.project is None else cadexport.default_path(self.session)

    def cad_export(self, path=None):
        """Write the DXF (path None: Refresh, to where it was last written). Returns the Result; what could
        not be done is raised as cadexport.CadExportError in plain words."""
        from . import cadexport

        res = cadexport.export(self.session, path)
        self.last_cad_export = res
        self.session.ifc_dirty = True  # (the path is kept in the IFC)
        return res

    def cad_export_status(self) -> str:
        """One line for the panel: where the drawing goes, or that it has not been exported."""
        path = self.cad_export_path()
        if path is None:
            return "Not exported yet for this phase"
        res = self.last_cad_export
        if res is not None and res.path == path:
            return res.summary()
        return f"Exports to {path.name}" + ("" if path.exists() else " (the file is not there now)")
