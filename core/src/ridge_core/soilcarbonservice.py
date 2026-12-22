"""Soil carbon: SOCMA's table brought in, the soils' carbon worked out again only when the model changed, and the
readout's line (soilcarbon.py).

The session's part that was `HostSession.SoilCarbonMixin` (moved in 0.105.5, the outside review of 0.102.0's R5: the
session composed of services); `session.soilcarbon` in both apps.
"""

from __future__ import annotations


class SoilCarbonService:
    """Soil carbon's part of the session: what it worked out is let go with the project."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- Soil carbon (0.33, Fen 261206: SOCMA in the soil system)

    def soil_carbon_view(self) -> dict:
        """Worked out again only when the model changed (Blender draws its panel many times a second; a whole
        site's change takes a second or so)."""
        from . import panel, pset_cache, soilcarbon

        if self.project is None:
            return {"on": False, "fallback": "", "choices": (), "table": "", "lines": []}
        tbl = soilcarbon.table(self.project)
        key = (
            id(self.project.model),
            pset_cache.writes(self.project.model),
            self.session.edit_count,
            id(tbl),
            self.session.sid,
        )
        kept = getattr(self, "_soil_carbon_view", None)
        if kept is None or kept[0] != key:
            kept = self._soil_carbon_view = (key, panel.soil_carbon_view(self.project))
        return kept[1]

    def set_soil_carbon(self, on=None, fallback=None) -> None:
        from . import soilcarbon

        soilcarbon.set_settings(self.project, on=on, fallback=fallback)
        self.session.ifc_dirty = True

    def import_soil_carbon_table(self, gpkg) -> str:
        """The study's GeoPackage → SoilCarbon.csv in the office library (raises, said, when none is set)."""
        from . import assemblies, soilcarbon

        folder = assemblies.library_folder()
        if folder is None:
            raise ValueError("Set the office library's folder first (Planting › Office library)")
        n = soilcarbon.import_study(gpkg, folder)
        return f"The study's table: {n:,} rows kept in the office library ({folder / soilcarbon.TABLE_FILE})"

    def soil_carbon_readout(self) -> list:
        """The HUD's soil carbon row: [label, value] for this state, or [] when it is off or can't be told."""
        from . import soilcarbon

        if self.project is None or not soilcarbon.settings(self.project)["on"]:
            return []
        c = soilcarbon.change(self.project, self.session.sid)
        if c.missing:
            return []
        return ["Soil, long term (t CO2e)", f"{c.mid:+,.1f} ({c.low:+,.1f} to {c.high:+,.1f})"]
