"""Assemblies and materials: named build-ups of layers and the materials they are made of, the office library's
and the project's, edited in Lib (assemblies.py, materials.py).

The session's part that was `HostSession.AssemblyMixin` (moved in 0.105.4, the outside review of 0.102.0's R5: the
session composed of services); `session.assemblies` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class AssemblyService:
    """Lib's assemblies and materials, a part of the session: the list's filter and the assembly being edited."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- assemblies (0.26, Fen 261204; ridge_core.assemblies): named build-ups, the office library's
    assembly_made = ""  # the GlobalId of the assembly Duplicate just made (the app picks it in the list)

    def assembly_of_selected(self, guid) -> str:
        """The GlobalId of the assembly the selected hardscape, Planting Area or plant's ground is built
        with ("" none): the one picked by default wherever assemblies are listed (0.30, Fen 261205)."""
        from . import assemblies

        el = self.session._element(guid) if guid and self.project is not None else None
        w = self.session.hardscape.wall_row(guid) if guid and self.project is not None else None
        if w is not None:  # (0.39) a retaining wall's row: its piece's assembly (0.56.4: or the operation's own)
            name = str(w.values.get("WallAssembly" if w.operation else "assembly") or "")
            t = assemblies.find(self.project, name, assemblies.WALL) if name else None
            return t.GlobalId if t is not None else ""
        t = assemblies.of(el) if el is not None else None
        return t.GlobalId if t is not None else ""

    assembly_use = ""  # the list's filter: "" all, "hardscape", "planting" (a view setting)
    assembly_search = ""

    def assembly_library(self):
        """The office library's assemblies, or None when no office folder is set."""
        from . import assemblies

        folder = assemblies.library_folder()
        if folder is None:
            return None
        try:
            return assemblies.Library(folder)
        except OSError as e:  # (the drive is away: the project's own assemblies still work)
            log.caught(e, "reading the office library's assemblies")
            return None

    # ---- materials (0.44, Fen 261210; ridge_core.materials): Lib › Materials
    def _material_lib(self):
        from . import materials

        try:
            return materials.library()
        except Exception as e:  # never silently: the project's still listed
            log.caught(e, "reading the office library's materials")
            return None

    def material_items(self) -> list:
        from . import panel

        return panel.material_items(self.project, self._material_lib()) if self.project is not None else []

    def material_options(self, name):
        from . import panel

        return panel.material_options(self.project, name, self._material_lib())

    def set_material_option(self, name, key, value):
        from . import materials

        materials.set_look(self.project, name, **{key: value})
        self.session.ifc_dirty = True
        self.session.materials_changed = getattr(self.session, "materials_changed", 0) + 1

    def add_material(self, like: str = "") -> str:
        from . import materials

        name = materials.add(self.project, f"{like} (copy)" if like else "New material", like)
        self.session.ifc_dirty = True
        return name

    def remove_material(self, name) -> str:
        """A project's own look taken away (a built-in one goes back to Ridge's). Returns what to say."""
        from . import materials

        if materials.users(self.project, name) and name not in materials._builtin():
            raise ValueError(f"“{name}” is used by {materials.users(self.project, name)} layer(s): give them another "
                             "material first")  # fmt: skip
        if not materials.remove(self.project, name):
            raise ValueError(f"“{name}” is Ridge's own as it is: nothing to take away")
        self.session.ifc_dirty = True
        self.session.materials_changed = getattr(self.session, "materials_changed", 0) + 1
        return f"“{name}” removed" if name not in materials._builtin() else f"“{name}” back to Ridge's own look"

    def rename_material(self, old, new) -> bool:
        from . import materials

        done = materials.rename(self.project, old, new)
        self.session.ifc_dirty = self.session.ifc_dirty or done
        return done

    def material_action(self, name, action) -> str:
        from . import materials

        lib = self._material_lib()
        if lib is None:
            raise ValueError("No office library folder is set (Bio › Planting › Plant library)")
        if action == "material_push":
            return materials.push(self.project, name, lib)
        if action == "material_pull":
            said = materials.pull(self.project, name, lib)
            self.session.ifc_dirty = True
            self.session.materials_changed = getattr(self.session, "materials_changed", 0) + 1
            return said
        raise ValueError(f"No such action: {action}")

    def material_swatch(self, name, picture=None):
        """(RGBA pixels (n, n, 4), caption) of a material's preview."""
        from . import materials

        return materials.swatch(self.project, name, picture=picture), materials.swatch_caption(self.project, name)

    def assembly_items(self):
        from . import panel

        return panel.assembly_items(self.project, self.assembly_library(), self.assembly_use, self.assembly_search,
                                    self.assembly_editing, self.assembly_draft)  # fmt: skip

    def assembly_options(self, ident):
        from . import panel

        if not ident:
            return None
        return panel.assembly_options(self.project, ident, self.assembly_library(), self.assembly_editing,
                                      self.assembly_draft, self.assembly_dirty())  # fmt: skip

    def assembly_section(self, ident) -> list:
        """[(material, inches, (r, g, b))] top down for the picked assembly's cross-section."""
        from . import assemblies, panel

        if not ident:
            return []
        if str(ident).startswith(panel.OFFICE_ROW):
            lib = self.assembly_library()
            row = lib.rows.get(str(ident)[len(panel.OFFICE_ROW) :]) if lib is not None else None
            return assemblies.section_rows(self.project, row["layers"]) if row else []
        if self.assembly_editing == ident and self.assembly_draft is not None:  # (0.33: the draft as it is now)
            return assemblies.section_rows(self.project, self.assembly_draft["layers"])
        return assemblies.section_rows(self.project, self.project.model.by_guid(ident))

    def add_assembly(self, use, name=None) -> str:
        from . import assemblies

        base = name or f"New {assemblies.USE_NAMES[use].lower()} assembly"
        name, k = base, 2
        while assemblies.find(self.project, name) is not None:
            name, k = f"{base} {k}", k + 1
        lay = [("Concrete", 4.0), ("Gravel base", 4.0)] if use == assemblies.HARDSCAPE else [("Mulch", 3.0)]
        t = assemblies.create(self.project, use, name, lay)
        self.session.ifc_dirty = True
        return t.GlobalId

    def add_starter_assemblies(self) -> str:
        from . import assemblies

        n = assemblies.add_starter(self.project)
        if n:
            self.session.ifc_dirty = True
        return f"{n} starter assemblies added" if n else "The project already has Ridge's starter assemblies"

    def set_assembly_option(self, ident, key, value) -> None:
        from . import assemblies, panel

        if (
            self.assembly_editing == ident
            and self.assembly_draft is not None
            and key in ("Name", "Use", "Description")
        ):
            d = self.assembly_draft  # 0.33: an edit goes into the draft until Save
            if key == "Name":
                name = str(value or "").strip()
                if not name:
                    raise assemblies.AssemblyError("An assembly needs a name")
                d["name"] = name
            elif key == "Use":
                if str(value) not in assemblies.USES:
                    raise assemblies.AssemblyError("An assembly is for hardscape or for planting")
                d["use"] = str(value)
            else:
                d["description"] = str(value or "").strip()
            return
        t = self.project.model.by_guid(ident)
        if key == "Name":
            assemblies.rename(self.project, t, value)
        elif key == "Description":
            t.Description = str(value or "").strip() or None
        elif key == "Use":  # its type: hardscape or planting (another IFC class, so only while nothing uses it)
            use = str(value)
            if use not in assemblies.USES:
                raise assemblies.AssemblyError("An assembly is for hardscape or for planting")
            if use != assemblies.info(t)["Use"]:
                if assemblies.users_of(self.project, t):
                    raise assemblies.AssemblyError(f"“{t.Name}” is in use: duplicate it, and change the copy's type")
                import ifcopenshell.api

                t = ifcopenshell.api.run("root.reassign_class", self.project.model, product=t,
                                         ifc_class=assemblies.USES[use])  # fmt: skip
                self.project._set_pset(t, assemblies.PSET, {"Use": use})
        elif key.startswith("Layer"):
            assemblies.set_layers(self.project, t, panel.hardscape_layers_with(self.project, t, key, value))
            self.session.hardscape.hardscape_pending = True  # (what uses it is drawn again at Refresh)
        else:
            raise KeyError(key)
        self.session.ifc_dirty = True

    assembly_editing = ""  # 0.31: the assembly whose layers are open for editing ("" none)
    assembly_draft = None  # 0.33 (Fen 261206): what the edited one will be, kept until Save or Close without saving

    def _draft_of(self, guid):
        from . import assemblies

        t = self.project.model.by_guid(guid)
        return {"name": t.Name, "use": assemblies.info(t)["Use"], "description": (t.Description or "").strip(),
                "layers": [tuple(x) for x in assemblies.layers(self.project, t)]}  # fmt: skip

    def assembly_dirty(self) -> bool:
        """The edited assembly has changes not saved."""
        if not self.assembly_editing or self.assembly_draft is None:
            return False
        try:
            return self._draft_of(self.assembly_editing) != self.assembly_draft
        except RuntimeError:  # (gone)
            return False

    def assembly_may_show(self, ident) -> tuple:
        """(the assembly to show, what to say): while one is edited with changes not saved, it stays shown
        (Fen 261206: "If I edit one and then click another ..."), and it's said: save or close it first."""
        if self.assembly_dirty() and ident != self.assembly_editing:
            name = self.assembly_draft["name"]
            return self.assembly_editing, f"“{name}” has changes not saved: Save or Close without saving first"
        return ident, ""

    def assembly_picked(self, ident) -> None:
        """Another assembly clicked (the person's click, not a list filling again): an edit with nothing changed
        is closed quietly."""
        from . import assemblies, panel

        if not (self.assembly_editing and ident and ident != self.assembly_editing and not self.assembly_dirty()):
            return
        if str(ident).startswith(panel.OFFICE_ROW):
            use = (self.assembly_library().rows.get(str(ident)[len(panel.OFFICE_ROW) :]) or {}).get("use") \
                if self.assembly_library() is not None else None  # fmt: skip
        else:
            use = assemblies.info(self.project.model.by_guid(ident))["Use"]
        if use == assemblies.info(self.project.model.by_guid(self.assembly_editing))["Use"]:  # (its own list)
            self.assembly_editing, self.assembly_draft = "", None

    def _layers_now(self, guid) -> list:
        from . import assemblies

        if self.assembly_editing == guid and self.assembly_draft is not None:
            return list(self.assembly_draft["layers"])
        return list(assemblies.layers(self.project, self.project.model.by_guid(guid)))

    def _assembly_layers_set(self, t, lay) -> None:
        from . import assemblies

        if self.assembly_editing == t.GlobalId and self.assembly_draft is not None:
            self.assembly_draft["layers"] = [tuple(x) for x in lay]  # (0.33: in the draft until Save)
            return
        assemblies.set_layers(self.project, t, lay)
        self.session.hardscape.hardscape_pending = True  # (what uses it is drawn again at Refresh)
        self.session.ifc_dirty = True

    def assembly_layer_items(self, guid) -> list:
        from . import panel

        return panel.assembly_layer_items(self.project, self.project.model.by_guid(guid), self._layers_now(guid)) \
            if guid else []  # fmt: skip

    def assembly_layer_options(self, guid, k):
        from . import panel

        return panel.assembly_layer_options(self.project, self.project.model.by_guid(guid), k, self._layers_now(guid))

    def set_assembly_layer(self, guid, k, key, value) -> None:
        """A layer's Material or Thickness (0.31)."""
        from . import assemblies

        t = self.project.model.by_guid(guid)
        lay = self._layers_now(guid)
        k = int(k)
        m, x = lay[k]
        if key == "Material":
            lay[k] = (str(value), x)
        elif key == "Thickness":
            if float(value) <= 0:
                raise assemblies.AssemblyError("A layer is thicker than nothing")
            lay[k] = (m, float(value))
        else:
            raise KeyError(key)
        self._assembly_layers_set(t, lay)

    def add_assembly_layer(self, guid) -> int:
        """A layer added at the bottom, like the one above it. Returns its index."""

        t = self.project.model.by_guid(guid)
        lay = self._layers_now(guid)
        lay.append(lay[-1] if lay else ("Gravel base", 4.0))
        self._assembly_layers_set(t, lay)
        return len(lay) - 1

    def remove_assembly_layer(self, guid, k) -> str:
        from . import assemblies

        t = self.project.model.by_guid(guid)
        lay = self._layers_now(guid)
        if len(lay) <= 1:
            raise assemblies.AssemblyError("An assembly needs at least one layer")
        m, _x = lay.pop(int(k))
        self._assembly_layers_set(t, lay)
        return f"{m} taken out of “{t.Name}”"

    def move_assembly_layer(self, guid, k, step) -> int:
        """A layer moved up (-1) or down (+1). Returns where it is now."""

        t = self.project.model.by_guid(guid)
        lay = self._layers_now(guid)
        k, j = int(k), int(k) + int(step)
        if not 0 <= j < len(lay):
            return k
        lay[k], lay[j] = lay[j], lay[k]
        self._assembly_layers_set(t, lay)
        return j

    def _save_draft(self) -> str:
        """The draft written to the project (Save (local)): its name, type, description and layers. Returns what
        to say. Edit mode ends."""
        from . import assemblies

        d, guid = self.assembly_draft, self.assembly_editing
        t = self.project.model.by_guid(guid)
        was = self._draft_of(guid)
        if d["name"] != was["name"]:
            assemblies.rename(self.project, t, d["name"])
        if d["description"] != was["description"]:
            t.Description = d["description"] or None
        if d["layers"] != was["layers"]:
            assemblies.set_layers(self.project, t, d["layers"])
            self.session.hardscape.hardscape_pending = True  # (what uses it is drawn again at Refresh)
        self.assembly_editing, self.assembly_draft = "", None
        if d["use"] != was["use"]:
            self.set_assembly_option(guid, "Use", d["use"])
        self.session.ifc_dirty = True
        return f"“{d['name']}” saved in this project"

    def assembly_action(self, ident, action) -> str:
        """An assembly's button: bring it in, push it (the app has asked twice), refresh it, remove it.
        Returns what to say."""
        from . import assemblies, panel

        lib = self.assembly_library()
        if action == "assembly_edit":  # 0.33 (Fen 261206): edit mode: a draft, saved or dropped
            if self.assembly_dirty() and self.assembly_editing != ident:
                raise assemblies.AssemblyError(f"“{self.assembly_draft['name']}” has changes not saved: Save or "
                                               "Close without saving first")  # fmt: skip
            self.assembly_editing, self.assembly_draft = str(ident), self._draft_of(ident)
            return f"Editing “{self.assembly_draft['name']}”: Save (local) or Save (office) keeps the changes"
        if action == "assembly_close":
            name = self.assembly_draft["name"] if self.assembly_draft else ""
            dropped = self.assembly_dirty()
            self.assembly_editing, self.assembly_draft = "", None
            return f"Closed “{name}” without saving" + (": its changes dropped" if dropped else "")
        if action in ("assembly_save", "assembly_push") and self.assembly_editing == ident and self.assembly_draft:
            said = self._save_draft()
            if action == "assembly_save":
                return said
        if action == "assembly_from_own":  # 0.43: a hardscape's own layers (ident) made an assembly it follows
            from . import hardscape

            el = self.project.model.by_guid(str(ident))
            lay = hardscape.layers(self.project, el)
            if not lay:
                raise assemblies.AssemblyError("It has no layers of its own to make an assembly of")
            base = f"{el.Name or 'Hardscape'} layers"
            name, n = base, 2
            while assemblies.find(self.project, name) is not None:
                name, n = f"{base} {n}", n + 1
            t = assemblies.create(self.project, assemblies.HARDSCAPE, name, lay)
            self.session.hardscape.set_hardscape_option(el.GlobalId, "Assembly", t.GlobalId)
            self.session.last_assembly = t.GlobalId  # (the app opens it in Lib > Assemblies)
            return f"“{name}” made from its layers: edit it in Lib > Assemblies"
        if action == "assembly_delete":
            action = "assembly_remove"
        if action == "assembly_pull":
            t = assemblies.pull(self.project, lib, str(ident)[len(panel.OFFICE_ROW) :])
            self.session.ifc_dirty = True
            return f"“{t.Name}” brought into the project"
        t = self.project.model.by_guid(ident)
        if action == "assembly_push":
            if lib is None:
                raise assemblies.AssemblyError("No office library folder is set (Planting › Advanced)")
            said = assemblies.push(self.project, t, lib)
        elif action == "assembly_refresh":
            assemblies.pull(self.project, lib, t.Name)
            self.session.hardscape.hardscape_pending = True
            said = f"“{t.Name}” is the office library's again"
        elif action == "assembly_duplicate":  # a new one like it, to change without touching what uses this one
            base, name, k = f"{t.Name} copy", f"{t.Name} copy", 2
            while assemblies.find(self.project, name) is not None:
                name, k = f"{base} {k}", k + 1
            new = assemblies.create(self.project, assemblies.info(t)["Use"], name, assemblies.layers(self.project, t))
            new.Description = t.Description
            self.assembly_made = new.GlobalId
            said = f"“{name}” made from “{t.Name}”: nothing uses it yet"
        elif action == "assembly_remove":
            if self.assembly_editing == ident:
                self.assembly_editing = ""
            name, n = t.Name, assemblies.remove(self.project, t)
            said = f"“{name}” removed" + (f"; {n} kept its layers as their own" if n else "")
        else:
            raise KeyError(action)
        self.session.ifc_dirty = True
        return said
