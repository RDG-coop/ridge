"""Cross-sections: the list, the office library's, each one's pieces and options, its picture and its users
(xsections.py, xsectionlib.py).

The session's part that was `HostSession.XsectionMixin` (moved in 0.105.7, the outside review of 0.102.0's R5: the
session composed of services); `session.xsections` in both apps.
"""

from __future__ import annotations

from . import log


class XsectionService:
    """Cross-sections' part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- the Cross-sections list (0.34, Fen 261207; panel.xsection_*, xsections.py)

    def xsection_library(self):
        """The office library's cross-sections (0.43), or None when no office folder is set."""
        from . import xsectionlib

        try:
            return xsectionlib.library()
        except Exception as e:  # never silently: said in the log, the project's own still listed
            log.caught(e, "reading the office library's cross-sections")
            return None

    def xsection_items(self):
        from . import panel

        return panel.xsection_items(self.project, self.xsection_library()) if self.project is not None else []

    def xsection_options(self, name):
        from . import panel

        return panel.xsection_options(self.project, name, self.xsection_library())

    def xsection_action(self, ident, action) -> str:
        """Save to office, Bring into project, Update from office (0.43). Returns what to say."""
        from . import panel, xsectionlib

        lib = self.xsection_library()
        if lib is None:
            raise xsectionlib.XsectionLibError("No office library folder is set (Planting › Advanced)")
        name = str(ident)[len(panel.OFFICE_ROW) :] if str(ident).startswith(panel.OFFICE_ROW) else str(ident)
        if action == "xsection_push":
            said = xsectionlib.push(self.project, name, lib)
        elif action == "xsection_pull":
            said = xsectionlib.pull(self.project, name, lib)
        else:
            raise ValueError(f"Not a cross-section action: {action}")
        self.session.ifc_dirty = True
        return said

    def _xs(self, name):
        from . import profiles, xsections

        prof = profiles.get(self.project, name) or profiles.preset(name, self.project)
        if prof is None:
            raise KeyError(f"There is no cross-section called “{name}”")
        return prof, xsections.recipe(self.project, prof)

    def _xs_save(self, name, r) -> str:
        from . import profiles, xsections

        r.points = r.points if r.points is not None and not r.pieces else None
        profiles.save(self.project, xsections.profile_of(self.project, name, r))
        self.session.ifc_dirty = True
        self.project.forget("stale")
        return name

    xsection_preview_size = "small"  # the profile preview's size in the panel (a view setting, each app's own)

    def xsection_picture(self, name):
        """The selected cross-section drawn in 2D (xsection_picture.Picture): the profile preview (0.37)."""
        from . import xsection_picture

        return xsection_picture.of(self.project, name)

    def xsection_users(self, name) -> int:
        from . import xsections

        return len(xsections.users(self.project, name))

    def add_xsection(self, from_name=None) -> str:
        """+: a copy of from_name (or a plain 6' base and 1:3 slopes) under a free name. Returns its name."""
        from . import profiles, xsections

        if from_name:
            _prof, r = self._xs(from_name)
            base = from_name
        else:
            r, base = xsections.default(self.project), "Cross-section"
        name = profiles.free_name(self.project, base if not from_name else f"{base} copy")
        while profiles.preset(name) is not None:
            name = profiles.free_name(self.project, name + " copy")
        return self._xs_save(name, xsections.Recipe.from_json(r.to_json()))

    def remove_xsection(self, name) -> int:
        """The bin (the app asks first when it is used). Returns how many used it."""
        from . import panel, profiles

        if str(name).startswith(panel.OFFICE_ROW):
            raise ValueError("That one is only in the office library: nothing in this project to delete")
        if name not in profiles.names(self.project):
            raise ValueError(f"“{name}” is a preset: it isn't stored in the project, so there is nothing to delete")
        n = profiles.remove(self.project, name)
        self.session.ifc_dirty = True
        return n

    def set_xsection_option(self, name, key, value) -> str:
        """One of its settings. Returns its name (changed when the name was)."""
        from . import profiles

        prof, r = self._xs(name)
        if key == "name":
            new = str(value or "").strip()
            if not new:
                raise ValueError("A cross-section needs a name")
            if new == name:
                return name
            if new in profiles.choices(self.project):
                raise ValueError(f"There is already a cross-section called “{new}”")
            if name not in profiles.names(self.project):
                self._xs_save(name, r)
            profiles.rename(self.project, name, new)
            self.session.ifc_dirty = True
            self.project.forget("stale")
            return new
        if key in ("cut_pct", "fill_pct"):
            v = float(value)
            if v <= 0:
                raise ValueError("A slope needs to be above 0%")
            setattr(r, key.replace("_pct", "_run"), 100.0 / v)
        elif key in ("cut_run", "fill_run"):
            if float(value) <= 0:
                raise ValueError("Cut and fill slopes need a run above 0 (1:3 is 3)")
            setattr(r, key, float(value))
        elif key in ("base_width", "crown_in", "cross_slope"):
            if key == "base_width" and float(value) < 0:
                raise ValueError("A base width can't be below 0")
            setattr(r, key, float(value))
            r.points = None
        elif key in ("cross_down", "slopes_as"):
            setattr(r, key, str(value))
        else:
            raise ValueError(f"{key!r} isn't a cross-section's setting")
        return self._xs_save(name, r)

    def xsection_piece_items(self, name):
        from . import panel

        return panel.xsection_piece_items(self.project, name) if name else []

    def xsection_piece_options(self, name, k):
        from . import panel

        return panel.xsection_piece_options(self.project, name, k)

    def add_xsection_piece(self, name, kind) -> int:
        from . import xsections

        _prof, r = self._xs(name)
        r.points = None
        r.pieces.append(xsections.new_piece(kind, self.project))
        self._xs_save(name, r)
        return len(r.pieces) - 1

    def remove_xsection_piece(self, name, k) -> int:
        _prof, r = self._xs(name)
        k = int(k)
        if 0 <= k < len(r.pieces):
            r.pieces.pop(k)
            self._xs_save(name, r)
        return max(min(k, len(r.pieces) - 1), 0)

    def move_xsection_piece(self, name, k, step) -> int:
        """▲ ▼: a piece earlier or later outward (its order is its place across). Returns where it is now."""
        _prof, r = self._xs(name)
        k, j = int(k), int(k) + int(step)
        if 0 <= k < len(r.pieces) and 0 <= j < len(r.pieces):
            r.pieces[k], r.pieces[j] = r.pieces[j], r.pieces[k]
            self._xs_save(name, r)
            return j
        return k

    def set_xsection_piece_option(self, name, k, key, value) -> int:
        from . import xsections

        _prof, r = self._xs(name)
        k = int(k)
        if not 0 <= k < len(r.pieces):
            raise ValueError("That piece is gone")
        p = r.pieces[k]
        if key in ("side", "at_next", "where", "assembly", "taper_at"):
            p[key] = str(value or "")
        elif key == "taper_over":
            if float(value) < 0:
                raise ValueError("That can't be below 0 (0 tapers all the way between the stations)")
            p[key] = float(value)
        elif key in {f for d in xsections.PIECE_DEFAULTS.values() for f in d}:
            v = float(value)
            if key in ("side_run",) and v <= 0:
                raise ValueError("A side slope needs a run above 0 (1:3 is 3)")
            if key not in ("shoulder_slope",) and v < 0:
                raise ValueError("That can't be below 0")
            p[key] = v
        else:
            raise ValueError(f"{key!r} isn't a piece's setting")
        self._xs_save(name, r)
        return k
