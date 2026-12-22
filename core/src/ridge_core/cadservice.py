"""Linked CAD drawings: the list under Context, each drawing's layers and their options, read again when the file
changes (cad.py).

The session's part that was `HostSession.CadLinkMixin` (moved in 0.105.6, the outside review of 0.102.0's R5: the
session composed of services); `session.cad` in both apps.
"""

from __future__ import annotations


class CadService:
    """Linked CAD drawings's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    cad_messages = ()  # what the last reading of the drawings said (shown under the list)

    def cad_items(self):
        from . import panel

        hidden = {k.split(":", 1)[1] for k in self.session.view_hidden() if k.startswith("cad:")}
        return panel.cad_items(self.project, hidden)

    def _cad(self, guid):
        return self.project.model.by_guid(guid)

    def link_cad(self, path) -> str:
        """Link a DWG (read only) and read it. Returns the link's GlobalId."""
        from . import cad, officecrs

        el = cad.link_drawing(self.project, path)
        self.session.ifc_dirty = True
        office = officecrs.code(self.project)
        if office is not None:  # (0.43, Fen 261209: "on Autocad import we'd also have to assign a CRS": the
            cad.set_param(self.project, el, "Crs", str(office))  # office's, changed on the link if it is another)
        try:
            r = cad.refresh(self.project, el, force=True)
        except Exception:
            cad.unlink(self.project, el)  # (nothing half-linked left behind)
            raise
        self.cad_messages = [self._cad_said(el, r)]
        if office is not None:
            self.cad_messages.append(f"{el.Name}: read as EPSG:{office}, the office's coordinate system")
        return el.GlobalId

    @staticmethod
    def _cad_said(el, r) -> str:
        if r.get("missing"):
            return f"{el.Name}: drawing not found on this computer (its last copy shows)"
        if r.get("changed"):
            return f"{el.Name}: {CadService.CAD_CHANGED}"
        if not r.get("read"):
            return ""
        c = r.get("counts") or {}
        text = (
            f"{el.Name}: read ({c.get('lines', 0):,} lines, {c.get('hatch', 0):,} hatches, "
            f"{c.get('annotations', 0):,} notes on {r.get('layers', 0)} layers)"
        )
        if r.get("layers_off"):  # (0.25: its layers on and off as the drawing has them)
            n = r["layers_off"]
            text += f"; {n} layer{'s' if n != 1 else ''} off, as in the drawing"
        if r.get("xrefs"):
            text += f"; XREFs left out: {', '.join(r['xrefs'])}"
        return text

    CAD_CHANGED = "its drawing has changed since it was read: Read the drawing again to bring it in"

    def refresh_cad(self, force: bool = False) -> list:
        """Every linked drawing looked at (at each open and Refresh). 0.43 (Fen 261209): one whose file changed
        is NOT read by itself: it is said, and "Read the drawing again" brings it in (force: read them all).
        Returns what was said; a drawing that can't be read is said, never stops the rest."""
        from . import cad, log

        said = []
        for el in cad.links(self.project):
            try:
                r = cad.refresh(self.project, el, force=force, only_check=not force)
            except Exception as e:
                log.caught(e, f"reading the drawing {el.Name}")
                said.append(f"{el.Name}: couldn't be read ({e}); its last copy shows")
                continue
            if r.get("read"):
                self.session.ifc_dirty = True
            text = self._cad_said(el, r)
            if text:
                said.append(text)
        self.cad_messages = said
        return said

    def remove_cad(self, guid) -> None:
        from . import cad

        cad.unlink(self.project, self._cad(guid))
        self.session.ifc_dirty = True

    def cad_options(self, guid):
        from . import panel

        return panel.cad_options(self.project, self._cad(guid))

    def set_cad_option(self, guid, key, value) -> bool:
        """A drawing's setting. Its placement changed: read again from the drawing (refused, in
        words, when the drawing can't be found). Returns whether the copy was read again."""
        from . import cad, panel

        el = self._cad(guid)
        if key == "KeepBelow":  # (0.45: kept beneath the design; display only)
            from . import beneath

            self.session.ifc_dirty = (
                beneath.set_below(self.project, f"cad:{guid}", bool(value)) or self.session.ifc_dirty
            )
            return False
        old = cad.params(el).get(key)
        cad.set_param(self.project, el, key, value)
        self.session.ifc_dirty = True
        if key in panel.PLACEMENT_KEYS and cad.params(el).get(key) != old:
            if cad.locate(self.project, el) is None:
                cad.set_param(self.project, el, key, old)
                raise FileNotFoundError(f"{el.Name}'s drawing isn't on this computer: it's placed again by "
                                        "reading it, so find it first (Locate…)")  # fmt: skip
            r = cad.refresh(self.project, el, force=True)
            self.cad_messages = [self._cad_said(el, r)]
            return True
        return False

    def reread_cad(self, guid) -> str:
        from . import cad

        el = self._cad(guid)
        r = cad.refresh(self.project, el, force=True)
        self.session.ifc_dirty = self.session.ifc_dirty or bool(r.get("read"))
        text = self._cad_said(el, r)
        self.cad_messages = [text]
        return text

    def cad_layer_items(self, guid):
        from . import panel

        return panel.cad_layer_items(self.project, self._cad(guid))

    def set_cad_layer_shown(self, guid, layer, on: bool) -> None:
        from . import cad

        cad.set_layer_shown(self.project, self._cad(guid), layer, on)
        self.session.ifc_dirty = True

    def cad_layer_options(self, guid, layer):
        from . import panel

        return panel.cad_layer_options(self.project, self._cad(guid), layer)

    def set_cad_layer_option(self, guid, layer, key, value) -> None:
        from . import cad

        el = self._cad(guid)
        look = next((x for x in cad.layer_names(self.project, el) if x[0] == layer), None)
        self.session.set_line_look(f"cad:{guid}:{layer}", key, value, look[1] if look else "#000000",
                           look[2] if look else 0.25)  # fmt: skip
