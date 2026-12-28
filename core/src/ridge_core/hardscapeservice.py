"""Hardscape: the list, adding, options, its own stations, retaining walls as rows, seams and the preview of what
waits for Refresh (hardscape.py, retaining.py, seams.py).

The session's part that was `HostSession.HardscapeMixin` (moved in 0.105.4, the outside review of 0.102.0's R5: the
session composed of services); `session.hardscape` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class HardscapeService:
    """Hardscape (0.12) for both apps' sessions: the list, adding, options, removing."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    hardscape_pending = False

    # ---- its own stations (0.18, Fen 261125)

    def hardscape_station_items(self, guid):
        from . import panel

        el = self.session._element(guid)
        return [] if el is None else panel.hardscape_station_items(self.project, el)

    def hardscape_station_options(self, guid, key):
        from . import panel

        el = self.session._element(guid)
        return None if el is None else panel.hardscape_station_options(self.project, el, key)

    def _hs_stations_changed(self, el, sts) -> str:
        from . import hardscape

        new = hardscape.set_stations(self.project, el, sts, self.session.sid)
        self.session.ifc_dirty = True
        self.hardscape_pending = True
        return new.GlobalId

    def add_hardscape_station(self, guid, station=None) -> tuple:
        """A new station (at station ft, else halfway past the last one). Returns (GlobalId, key)."""
        from . import hardscape

        el = self.project.model.by_guid(guid)
        line = hardscape.axis_line(self.project, el, self.session.sid)
        if line is None:
            raise ValueError("Only a Linear hardscape has stations")
        length = line.length / (0.3048 / self.project.length_unit.metres)
        sts = hardscape.stations(el)
        if station is None:
            last = float(sts[-1]["station"]) if sts else 0.0
            station = round((last + length) / 2.0, 2)
        before = {x["key"] for x in sts}
        new = self._hs_stations_changed(el, [*sts, {"station": float(station)}])
        key = next(x["key"] for x in hardscape.stations(self.project.model.by_guid(new)) if x["key"] not in before)
        return new, key

    def set_hardscape_station(self, guid, key, field, value) -> str:
        from . import hardscape

        el = self.project.model.by_guid(guid)
        sts = hardscape.stations(el)
        for x in sts:
            if x["key"] == key:
                x[field] = None if field == "width" and not float(value or 0) else float(value)
        return self._hs_stations_changed(el, sts)

    def remove_hardscape_station(self, guid, key) -> str:
        from . import hardscape

        el = self.project.model.by_guid(guid)
        return self._hs_stations_changed(el, [x for x in hardscape.stations(el) if x["key"] != key])

    def hardscape_preview(self) -> list:
        """[(n, 3) local points]: every shown hardscape's outline on the grade, the red preview of a
        change not yet refreshed (Fen 261125: "a red preview line like the rail previews")."""
        from . import hardscape
        from .sampling import GradeSampler

        if self.project is None:
            return []
        grade = GradeSampler(self.project, self.session.sid)
        out = []
        for el, poly in hardscape.footprints(self.project, self.session.sid, grade):
            if self.session.item_hidden("hardscape", el.GlobalId):
                continue
            for part in getattr(poly, "geoms", [poly]):
                for ring in [part.exterior, *part.interiors]:
                    xy = np.asarray(ring.coords, float)[:, :2]
                    z = np.asarray(grade.sample(xy), float)
                    z = np.where(np.isfinite(z), z, np.nanmean(z) if np.isfinite(z).any() else 0.0)
                    out.append(np.column_stack([xy, z + 0.1]))
        return out

    def ground_said(self) -> list:
        from . import assemblies

        return assemblies.ground_said(self.project, self.session.sid)

    def hardscape_items(self):
        from . import panel

        return panel.hardscape_items(self.project, self.session.sid)

    def hardscape_options(self, guid):
        from . import panel

        if self.session._element(guid) is None or self.wall_row(guid) is not None:
            return panel.wall_options(self.project, self.session.sid, guid) if self.project is not None else None
        v = panel.hardscape_options(self.project, self.session.sid, guid)
        from . import textures  # (0.95.0: its texture, last)

        # (0.105.54: the phase it is in, to change; a session that is not a HostSession has none to offer)
        ask = getattr(self.session, "phase_field", None)
        phase = ask(self.session._element(guid)) if ask is not None else None
        if phase is not None:
            v.fields.append(phase)
        v.fields.append((panel.FIELDS["Texture"][0], textures.of(self.project, "Hardscape", guid)))
        return v

    def wall_row(self, ident):
        """The retaining wall this Hardscape row is (retaining.Row), or None: a paving, or nothing (0.39)."""
        from . import hardscape, retaining

        if self.project is None or not ident:
            return None
        el = self.session._element(ident)
        if el is not None and el in hardscape.elements(self.project, self.session.sid):
            return None
        return retaining.row(self.project, self.session.sid, ident)

    def input_unit(self, key) -> str:
        """How this length field is typed: "ft" or "in" ("m" or "cm") (0.56.5, Fen 261213)."""
        from . import inputunits

        return inputunits.unit_of(self.project, key)

    def set_input_unit(self, key, unit) -> None:
        """Type this length field in unit from now on, in both apps, for everyone (kept with the project)."""
        from . import inputunits

        if self.project is not None and inputunits.set_unit(self.project, key, unit):
            self.session.ifc_dirty = True

    def set_wall_option(self, ident, key, value) -> str:
        """A wall's setting changed in the Hardscape list: stored on its cross-section's piece (every Linear
        using that cross-section follows). Returns the row's id (the same)."""
        from . import panel

        w = self.wall_row(ident)
        if w is None:
            raise ValueError("That retaining wall is gone (its cross-section no longer has it)")
        if w.paving:  # (0.105.17) a wall that holds a paving up: nothing of its own
            raise ValueError("This wall is made by its paving's “Where graded over”: change it there")
        if w.operation:  # (0.56.4) a Retaining Wall operation's wall: its own settings
            from . import retaining

            key = "WallAssembly" if key == "assembly" else key  # (its row shows it as a piece's assembly is)
            if key not in retaining.WALL_OPERATION_KEYS:
                raise ValueError(f"{key!r} isn't set here: see the wall's options in Terrain Operations")
            self.session.set_operation_option(w.linear.GlobalId, key, value)
            return ident
        if key not in panel.WALL_ROW_KEYS:
            raise ValueError(f"{key!r} isn't a retaining wall's setting")
        self.session.xsections.set_xsection_piece_option(w.section, w.piece, key, value)
        return ident

    def hardscape_merge(self) -> tuple[bool, float]:
        """(on, distance ft): hardscapes meeting at seams (0.46)."""
        from . import seams

        return seams.settings(self.project)

    def set_hardscape_merge(self, on=None, distance=None) -> None:
        from . import seams

        seams.set_settings(self.project, on, distance)
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (drawn again at Refresh, as any hardscape change)

    def seam_lines(self, sid=None) -> list:
        """The seams where hardscapes meet ([(n, 2) local]; none with Merge off)."""
        import numpy as np

        from . import seams

        if self.project is None or not seams.settings(self.project)[0]:
            return []
        sid = self.session.sid if sid is None else sid
        return [np.asarray(s.coords, float)[:, :2] for s in seams.seam_lines(self.project, sid)]

    def add_stairs_between(self, op_guid, a, b) -> str:
        """Stairs in an Alignment between two of its stations (keys a and b; 0.46). Returns their GlobalId."""
        from . import grading

        el = grading.current_in(self.project, self.project.model.by_guid(op_guid), self.session.sid)
        if grading.kind_of(el) != grading.LINEAR:
            raise ValueError("Stairs in an Alignment: select an Alignment and two of its stations")
        if not a or not b or a == b:
            raise ValueError("Select two stations of the Alignment: the stairs run between them")
        return self.add_hardscape("Stairs", f"{grading.tag_of(el)} stairs", grading.tag_of(el), None,
                                  FromStation=a, ToStation=b)  # fmt: skip

    def add_hardscape(self, shape, name="", follows="", coords=None, **settings) -> str:
        """A new hardscape in the current state; returns its GlobalId."""
        from . import hardscape

        el = hardscape.add(self.project, shape, name, follows, coords, self.session.sid, **settings)
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (Fen 261125: hardscape changes wait for Refresh, previewed in red)
        return el.GlobalId

    def set_hardscape_option(self, guid, key, value) -> str:
        """Change one setting (or one layer slot); returns the GlobalId now holding it (an
        iteration's copy)."""
        from . import hardscape, panel

        if key == "HardscapeTexture":  # 0.95.0: its photo-real texture (kept by the project, not on it)
            from . import textures

            textures.set_of(self.project, "Hardscape", guid, str(value or ""))
            self.session.ifc_dirty = True
            return guid

        if self.wall_row(guid) is not None:  # (0.39) a retaining wall's row: its cross-section's piece
            return self.set_wall_option(guid, key, value)
        el = self.project.model.by_guid(guid)
        if key == panel.PHASE_KEY:  # (0.105.54) put in another phase: there from that phase on
            if self.session.set_phase_of(el, str(value)):
                self.hardscape_pending = True
            return guid
        if key == "Assembly":  # 0.26: an assembly (it follows it), or layers of its own (what it showed)
            from . import assemblies

            new = hardscape.edit(self.project, el, self.session.sid)
            if value:
                assemblies.assign(self.project, new, self.project.model.by_guid(str(value)))
            else:
                assemblies.make_unique(self.project, new)
        elif key.startswith("Layer"):
            lay = panel.hardscape_layers_with(self.project, el, key, value)
            new = hardscape.edit(self.project, el, self.session.sid, layers_in=lay)
        else:
            if key in ("Width", "Offset", "Spacing", "Rise", "Run", "Depth"):
                value = float(value)
            elif key == "TopElevation":  # (0.46: stairs' top, a true elevation; 0: the ground)
                value = float(value or 0.0)
            elif key in ("CutTerrain", "ShowPanels"):
                value = bool(value)
            elif key == "HoldsGround":  # (0.105.16: a choice; a checkbox's True or False from before)
                value = hardscape.hold_mode(value)
            else:
                value = str(value)
            new = hardscape.edit(self.project, el, self.session.sid, **{key: value})
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (Fen 261125: hardscape changes wait for Refresh, previewed in red)
        return new.GlobalId

    def set_hardscape_line(self, guid, coords) -> str:
        from . import hardscape

        new = hardscape.edit(self.project, self.project.model.by_guid(guid), self.session.sid, coords=coords)
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (Fen 261125: hardscape changes wait for Refresh, previewed in red)
        return new.GlobalId

    def rename_hardscape(self, guid, name) -> bool:
        if self.wall_row(guid) is not None:  # (named by its Linear, its number and its side)
            return False
        el = self.session._element(guid)
        if el is None or not name or name == el.Name:
            return False
        el.Name = name
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (Fen 261125: hardscape changes wait for Refresh, previewed in red)
        return True

    def remove_hardscape(self, guid):
        from . import hardscape

        w = self.wall_row(guid)
        if w is not None and w.operation:  # (0.56.4) the wall of a Retaining Wall operation: taken out there
            raise ValueError(f"This is the Retaining Wall operation {w.linear.Name or ''}'s wall: remove the "
                             "operation under Terrain Operations")  # fmt: skip
        if w is not None and w.paving:  # (0.105.17) made by its paving's setting
            raise ValueError("This wall holds a paving up where it was graded over: set the paving's “Where graded "
                             "over” to “Holds its ground” or “Bends to the ground” to take it away")  # fmt: skip
        if w is not None:  # (0.39) never taken out from here: other Linears may use the same cross-section
            raise ValueError(f"A retaining wall is a piece of its cross-section (“{w.section}”): take it out under "
                             "Cross-sections ▸ Pieces, or give this Alignment another cross-section")  # fmt: skip
        hardscape.remove(self.project, self.project.model.by_guid(guid), self.session.sid)
        self.session.ifc_dirty = True
        self.hardscape_pending = True  # (Fen 261125: hardscape changes wait for Refresh, previewed in red)

    def hardscape_solids(self):
        """[(element, [hardscape.Solid])] of everything shown in this state (and what went wrong
        with any that can't be worked out: [(element, message)])."""
        from . import hardscape
        from .sampling import GradeSampler

        grade = GradeSampler(self.project, self.session.sid)
        ok, bad = [], []
        for el in hardscape.elements(self.project, self.session.sid):
            try:
                ok.append((el, hardscape.solids(self.project, el, self.session.sid, grade)))
            except hardscape.HardscapeError as e:
                bad.append((el, str(e)))
        return ok, bad
