"""Plants: the plants list (LandFX's names, the browser), a plant's and a species' options, Lib › Plants, statuses,
test values, LandFX drawings in and out (plants.py, plantbrowser.py, landfx.py).

The session's part that was `HostSession.PlantMixin` (moved in 0.105.6, the outside review of 0.102.0's R5: the
session composed of services); `session.plants` in both apps.
"""

from __future__ import annotations

from . import log, states


class PlantService:
    """Plants' part of the session (plants_pending: a change waiting for Refresh; the list's view settings)."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- plants: LandFX data (the Botanical Name browser, both apps)

    # The plant browser (0.23, Fen 261203): Type ▸ Species ▸ Plant, with a filter (ridge_core.plantbrowser).
    # A row's id says its level: "type:Tree", a species' GlobalId, a plant's GlobalId.
    _plant_browser = None
    _plant_browser_of = None

    @property
    def plant_browser(self):
        from . import plantbrowser

        # (one a project: another project opened starts with only its types, its filter empty)
        if self._plant_browser is None or self._plant_browser_of is not self.project:
            self._plant_browser = plantbrowser.Browser()
            self._plant_browser_of = self.project
        return self._plant_browser

    def plant_items(self):
        from . import plantbrowser

        return plantbrowser.items(self.project, self.session.sid, self.session.phase_id(), self.plant_browser)

    def plant_filter_options(self):
        from . import plantbrowser

        return plantbrowser.filter_options(self.plant_browser)

    def set_plant_filter(self, key, value) -> None:
        from . import plantbrowser

        plantbrowser.set_filter(self.plant_browser, key, value)

    def set_selected_plants(self, guids) -> bool:
        """The plants selected on the map or in the view (for Show: Selected). True when that changes
        what the list shows."""
        new = set(guids or ())
        if new == self.plant_browser.selected:
            return False
        self.plant_browser.selected = new
        return self.plant_browser.show == "selected"

    _list_selected = frozenset()  # the plants the list itself selected in the view (a species' or a type's)

    def list_selected_plants(self, guids) -> None:
        """The list selected these in the view or on the map (a row picked selects its plants)."""
        import time

        self._list_selected = frozenset(guids or ())
        self._list_selected_at = time.monotonic()

    FOLLOW_AFTER = 0.6  # seconds after the list selected plants itself before one of them picked is followed

    def plant_to_follow(self, selected, active=None):
        """The plant whose own row the list should go to, for what is selected in the view or on the
        map; None to stay where it is. The list goes to a plant only when the user picked it there:
        never for the selection the list made itself (0.29, Fen 261205: "When I select say a species,
        it automatically drops the carrot and selected one of the plants": picking a species selected
        its plants, and the list then followed the view to one of them)."""
        sel = frozenset(selected or ())
        # 0.31 (Fen 261205: "every time I click a plant or type or species in the list, all the plants in the
        # viewport flicker on and off and its take about a second"): what the view could select of the list's
        # selection (a hidden plant can't be) is the list's own too; followed, the list picked one of its
        # plants, which selected only that one, and back
        if not sel:
            return None
        if sel <= self._list_selected:
            # 0.105.23 (Fen 261222: "when I select an individual tree in the forest, it doesnt go to the same tree in
            # the Planting list"): the forest's row was picked, so all its trees were the list's own selection, and
            # one of them clicked was taken for the list's doing. One plant, of several the list selected, picked
            # a moment after the list made its selection, is the person's own click
            import time

            since = time.monotonic() - getattr(self, "_list_selected_at", 0.0)
            own_click = len(sel) == 1 and len(self._list_selected) > 1 and since > self.FOLLOW_AFTER
            if not own_click:
                return None
        if active in sel:
            return active
        return next(iter(sel)) if len(sel) == 1 else None

    def reveal_plant_row(self, ident) -> bool:
        """A species' or a plant's row brought into the list (its type opened; a plant's species too), for
        a row the app picks itself: a species just added, a plant picked in the view. True when the rows
        change. (0.29: the list starts with only the types.)"""
        from . import plants

        lvl = self.plant_row_level(ident)
        if lvl == "plant":
            return self.reveal_plant(ident)
        if lvl != "species":
            return False
        kind = plants.plant_type(self.project.model.by_guid(ident))
        if self.plant_browser.open_type == kind:
            return False
        self.plant_browser.open_type, self.plant_browser.open_species = kind, None
        return True

    def all_species_ids(self) -> list:
        """Every species' GlobalId, whether its row is in the list now or not (the list's main eye hides and
        shows them all, open or closed)."""
        from . import plants

        return [t.GlobalId for t in plants.species_types(self.project).values()] if self.project is not None else []

    def reveal_plant(self, guid) -> bool:
        """The plant picked on the map or in the view gets its row in the list (its type and
        species opened). True when the list's rows change (the app draws it again)."""
        from . import plantbrowser

        if self.project is None:
            return False
        return plantbrowser.reveal(self.plant_browser, self.project, guid)

    def pick_plant_row(self, ident) -> bool:
        """A row of the plants list picked: a type opens or closes, a species opens (one at a time).
        True when the list's rows change (the app draws it again)."""
        from . import plantbrowser

        if self.project is None:
            return False
        return plantbrowser.pick(self.plant_browser, self.project, ident)

    def toggle_plant_row(self, ident) -> bool:
        """A row's caret clicked: it opens or closes (the only thing that does, 0.24.1). True when
        the list's rows change."""
        from . import plantbrowser

        if self.project is None:
            return False
        return plantbrowser.toggle(self.plant_browser, self.project, ident)

    def plant_row_level(self, ident) -> str:
        """ "type", "species", "plant" or ""."""
        from . import plantbrowser

        return plantbrowser.level_of(self.project, ident) if self.project is not None else ""

    def species_of_row(self, ident):
        """The GlobalId of the species a plants-list row stands for (its plant's, for a plant), or None
        (a type row): what the Plant library below the list shows."""
        from . import plantbrowser

        if self.project is None:
            return None
        t = plantbrowser.species_of(self.project, ident)
        if t is None and str(ident or "").startswith(plantbrowser.TYPE_ROW):
            # (0.105.21, Fen 261222: a Forests heading of one forest stood for none, and its mix showed empty)
            from . import plants

            kind = str(ident)[len(plantbrowser.TYPE_ROW) :]
            of = [x for x in plants.species_types(self.project).values()
                  if (plants.is_forest(x) if kind == plants.FOREST else plants.plant_type(x) == kind
                      and not plants.is_forest(x))]  # fmt: skip
            t = of[0] if len(of) == 1 else None
        return t.GlobalId if t is not None else None

    def plant_options(self, guid):
        from . import panel, plantbrowser, plants

        lvl = self.plant_row_level(guid)
        if lvl == "type":  # 0.83.0 (Fen 261217): a type's row in Planting: its plants' status; its defaults in Lib
            from collections import Counter

            pid = self.session.phase_id()
            els = plantbrowser.plants_of_row(self.project, guid, self.session.sid)
            now, _tip = panel.status_summary(Counter(plants.statuses(self.project, els, pid).values()))
            view = panel.OptionsView(length=panel.unit_text(self.project))
            view.fields = [(panel.FIELDS["PlantStatus"][0], now if now in plants.STATUSES else panel.MIXED)]
            view.lines = ["Its defaults (what its species take when they don't say): Lib › Plants"]
            return view
        if lvl == "plant":
            view = self._one_plant_options(guid)
            try:  # 0.26 (Fen 261204): the ground treated round it (a mulch ring): one plant's own
                view.fields = [*view.fields, *panel.ground_fields(self.project, self.project.model.by_guid(guid))]
            except Exception as e:
                log.caught(e, "a plant's ground treatment")
        else:  # 0.43: a species' row in Bio: its plants' status and its species (with the pencil to Lib › Plants)
            view = panel.species_bio_options(self.project, guid, self.session.phase_id(), self.session.sid)
            try:  # 0.87.0 (Fen 261217): how its plants were planted, set for all of them at once
                # 0.105.25 (Fen 261222, Site E, a Forest of 2,697 trees picked: "Slow: working out the panel's
                # options ... took 1.7 s" at every redraw): each plant's whole options were built to read a few
                # planted fields of them: its species' pulldown, the office library's sizes, its wind lines, 2,697
                # times. Only what is read is made, and the library's sizes once
                # Plants that are alike (their species, phase, status and own values) have the same fields:
                # worked out for one of each kind
                from . import assemblies, phases
                from .pset_cache import cached_pset

                def alike(el, t):
                    own = cached_pset(el, "Ridge_Plant") or {}
                    ground = cached_pset(el, assemblies.GROUND, should_inherit=False) or {}
                    # (of its own values only what its fields read: a scanned tree's own height and source
                    # differ tree by tree and are no part of them)
                    over = plantbrowser.own_values(el)
                    mine = {**plantbrowser.plant_own(el), "PlantedSize": own.get("PlantedSize"),
                            **{k: over[k] for k in plantbrowser.PLANTED if k in over}}  # fmt: skip
                    return (t.GlobalId if t is not None else "", phases.phase_of(self.project, el),
                            tuple(sorted((k, str(v)) for k, v in mine.items())),
                            tuple(sorted((k, str(v)) for k, v in ground.items() if k != "id")),
                            tuple(sorted(plants._events(el).items())))  # fmt: skip

                each, sizes = {}, {}
                for el in plantbrowser.plants_of_row(self.project, guid, self.session.sid):
                    t = plants.ifcopenshell.util.element.get_type(el)
                    key = alike(el, t)
                    if key in each:
                        continue
                    kind = plants.plant_type(t)
                    if kind not in sizes:
                        sizes[kind] = self._library_sizes(kind)
                    one = plantbrowser.plant_fields(self.project, el, None, sizes[kind])
                    each[key] = [*one, *panel.ground_fields(self.project, el)]
                view.fields = [*view.fields, *plantbrowser.run_fields(list(each.values()))]
            except Exception as e:
                log.caught(e, "a species' planted settings")
        said = self.plant_season_said(guid)
        if said:  # 0.26 (Fen 261204: bloom "is hard to debug"): what it is doing on the season's day
            view.lines = [*view.lines, said]
        return view

    # ---- Lib › Plants (0.43, Fen 261209): what a species is, edited there; Bio keeps its plants
    species_search = ""
    species_changed_only = False

    def species_items(self) -> list:
        from . import panel

        if self.project is None:
            return []
        lib = self.session.library.plant_library(quiet=True)
        return panel.species_items(self.project, self.species_search, self.species_changed_only, lib,
                                   self.species_open_type)  # fmt: skip

    species_open_type = None  # 0.83.0: the one type open in Lib › Plants' list

    def toggle_species_row(self, ident) -> bool:
        """A type's caret in Lib › Plants (one open at a time). Returns whether it is a type row."""
        from . import plantbrowser

        if not str(ident).startswith(plantbrowser.TYPE_ROW):
            return False
        kind = str(ident)[len(plantbrowser.TYPE_ROW) :]
        self.species_open_type = None if self.species_open_type == kind else kind
        return True

    def add_new_species(self, row=None) -> str:
        """+ on a plants list (0.105.21, Fen 261222: "under the plants list, there is no plus sign to add a species. I
        think here a species can be added and just have zero trees that are assigned to it"): a species with no plants
        yet, of the picked row's type (a Tree when none), named so as to be found ("New tree", "New tree 2"). It is
        opened and picked in Lib › Plants; it can then be given its look and added to a Forest's mix. Returns its
        GlobalId."""
        from . import plantbrowser, plants

        kind = "Tree"
        if row:
            r = str(row)
            if r.startswith(plantbrowser.TYPE_ROW):
                kind = r[len(plantbrowser.TYPE_ROW) :]
            else:
                t = plantbrowser.species_of(self.project, r)
                if t is not None:
                    kind = plants.FOREST if plants.is_forest(t) else plants.plant_type(t)
        if kind not in (*plants.PLANT_TYPES, plants.FOREST):
            kind = "Tree"
        names = {t.Name for t in plants.species_types(self.project).values()}
        base = f"New {kind.lower()}"
        free = (f"{base} {k}" for k in range(2, 10_000) if f"{base} {k}" not in names)
        name = base if base not in names else next(free)
        t = plants.add_species(self.project, name)
        plants.set_plant_type(self.project, t, kind)
        self.session.ifc_dirty = True
        self.reveal_species(t.GlobalId)
        return t.GlobalId

    def reveal_species(self, ident) -> None:
        """Lib › Plants' list opened at this species' type (0.83.0: the pencil beside a plant's species comes here
        with it selected, its type closed or not)."""
        from . import plants

        if self.project is None or not ident:
            return
        try:
            el = self.project.model.by_guid(str(ident))
        except RuntimeError:
            return
        if el is not None and el.is_a("IfcTypeObject"):
            self.species_open_type = plants.list_type(el)  # (0.102.0: a Forest under Forests)

    def species_options(self, guid):
        from . import panel, plantbrowser

        if str(guid).startswith(plantbrowser.TYPE_ROW):  # (0.83.0) a type's row: its defaults, edited here
            view = panel.type_defaults_options(self.project, str(guid)[len(plantbrowser.TYPE_ROW) :])
            view.fields = [f for f in view.fields if f[0].key != "DefaultsType"]
            view.lines = ["What its species take when they don't say"]
            return view
        view = panel.species_lib_options(self.project, guid, self.session.library.plant_library(quiet=True))
        try:  # its ground (a mulch ring) is the species'
            view.fields = [*view.fields, *panel.ground_fields(self.project, self.project.model.by_guid(guid))]
        except Exception as e:
            log.caught(e, "a species' ground treatment")
        try:  # (0.105.27) its own choice of the office's plan symbols, when the office library has them
            got = panel.office_symbol_field(self.project.model.by_guid(guid), self.session.library.symbols_source())
            if got is not None:
                view.fields = [*view.fields, got]
        except Exception as e:
            log.caught(e, "a species' office symbol")
        said = self.plant_season_said(guid)
        if said:
            view.lines = [*view.lines, said]
        return view

    def set_species_option(self, guid, key, value):
        return self.set_plant_option(guid, key, value)

    def set_species_filter(self, key, value) -> None:
        if key == "search":
            self.species_search = str(value or "")
        elif key == "changed_only":
            self.species_changed_only = bool(value)

    def species_action(self, guid, action) -> str:
        """Lib › Plants' buttons: Save to office, Update from office, × (a value back), Unlock."""
        from . import plantlibrary

        if action in ("species_push", "species_pull"):
            lib = self.session.library.plant_library()
            t = self.project.model.by_guid(guid)
            if action == "species_push":
                rep = plantlibrary.save_species(self.project, lib, [t])
                return f"“{plantlibrary.species_name(t)}” into the office library: {rep.text()}"
            got = plantlibrary.apply(self.project, lib, [t], update=True)
            self.session.ifc_dirty = self.session.ifc_dirty or bool(got["values"])
            self.session.timeline.forget_life()
            return f"The office library's newer values taken: {got['values']} values"
        return self.plant_action(guid, action)

    def plant_season_said(self, guid) -> str:
        """A species' or a plant's season on the timeline's day, in words (plantlife.season_said);
        "" for anything else, or when it can't be worked out."""
        from . import plantbrowser, plantlife

        try:
            els = plantbrowser.plants_of_row(self.project, guid, self.session.sid)[:1]
            if not els:
                return ""
            pr = self.session.timeline.prepared_life(els).get(els[0].GlobalId)
            if pr is None:
                return ""
            day = self.session.timeline.season_day
            return plantlife.season_said(pr, plantlife.at(pr, self.session.timeline.timeline_date(), day), day)
        except Exception as e:  # (a line of help: never in the way of the options)
            log.caught(e, "saying a plant's season")
            return ""

    def set_plant_in(self, guids, where: str) -> int:
        """Plants made a Forest's ("forest") or their own species' ("own") (0.105.23): out of a Forest, each goes to
        the species it was drawn as there; into one, to the project's Forest (the first by name). Returns how many
        moved."""
        from . import plants

        get_type = plants.ifcopenshell.util.element.get_type
        forests = sorted((t for t in plants.species_types(self.project).values() if plants.is_forest(t)),
                         key=lambda t: t.Name or "")  # fmt: skip
        n = 0
        for g in guids:
            el = self.project.model.by_guid(str(g))
            t = get_type(el)
            if where == "own" and t is not None and plants.is_forest(t):
                to = plants.forest_pick(self.project, t, el.GlobalId)
                if to is None:  # (a Forest with no mix: the project's first tree species, else one made for it)
                    trees = sorted((x for x in plants.species_types(self.project).values()
                                    if not plants.is_forest(x) and plants.plant_type(x) == "Tree"),
                                   key=lambda x: x.Name or "")  # fmt: skip
                    to = trees[0] if trees else self.project.model.by_guid(self.add_new_species(None))
                n += self.move_to_species([el.GlobalId], to.GlobalId)
            elif where == "forest" and (t is None or not plants.is_forest(t)):
                if not forests:
                    raise ValueError("The project has no Forest yet: add one with + in Lib › Plants (Type: Forest)")
                n += self.move_to_species([el.GlobalId], forests[0].GlobalId)
        return n

    def move_to_species(self, guids, species_guid) -> int:
        """Plants moved to another species (0.102.0, Fen 261220: Ridge Points' trees "pulled to Tree type")."""
        from . import plants

        t = self.project.model.by_guid(str(species_guid))
        if t is None or not t.is_a("IfcTypeObject"):
            raise ValueError("Pick a species of the project")
        els = [e for e in (self.project.model.by_guid(str(g)) for g in guids) if e is not None]
        # (0.105.27, the design-state audit: in an iteration, that iteration's plants only: a copy of each there)
        els = [plants.own(self.project, e, self.session.sid) for e in els
               if plants.ifcopenshell.util.element.get_type(e) != t]  # fmt: skip
        n = plants.set_species(self.project, els, t)
        if n:
            self.session.ifc_dirty = True
            self.session.timeline.forget_life()
        return n

    def _library_sizes(self, kind) -> list:
        """The office library's planted sizes for a type of plant (Tree, Shrub ...)."""
        from . import plantlibrary

        lib = self.session.library.plant_library(quiet=True)
        want = plantlibrary._type_key(kind)
        return sorted({str(r.get("Size")) for r in (lib.sizes if lib else ())
                       if r.get("Size") and plantlibrary._type_key(r.get("Type")) == want})  # fmt: skip

    def _one_plant_options(self, guid):
        from . import panel, plantbrowser, plantlibrary, plants

        el = self.project.model.by_guid(guid)
        t = plants.ifcopenshell.util.element.get_type(el)
        sizes = self._library_sizes(plants.plant_type(t))
        view = panel.OptionsView(length=panel.unit_text(self.project))
        view.fields = plantbrowser.plant_fields(self.project, el, self.session.phase_id(), sizes)
        if t is not None:  # 0.43: its species, with the pencil to Lib › Plants (0.105.21: above its status)
            view.fields.insert(0, (panel.species_field(self.project, t, every=True), t.GlobalId))
            if plants.plant_type(t) == "Tree":  # (0.105.23: Type above them: in a Forest, or its own species)
                view.fields.insert(0, (panel.FIELDS["PlantIn"][0], "forest" if plants.is_forest(t) else "own"))
        own = plants.cached_pset(el, "Ridge_Plant") or {}
        # 0.105.17 (Fen 261222: "Protected trees. A 'never cut' mark on a plant"): a solar clearing lists it and
        # never chooses it
        never = panel.FIELDS["PlantOwn"][2]
        view.fields.append((never, bool(own.get("NeverCut"))))
        x, y, z = states.position(self.project, el, self.session.sid)
        e, n = self.project.to_map_xy(x, y)
        view.lines = [" · ".join(v for v in (plantlibrary.species_name(t) if t is not None else "",
                                              str(own.get("LandFXSymbol") or "")) if v),
                      f"At {float(e):.1f}, {float(n):.1f} (ground {float(z):.1f})"]  # fmt: skip
        try:  # (0.103.0, Fen 261220: "Might affect plants too") its exposure in the wind studies run
            view.lines += self.session.wind.plant_lines(x, y, t)
        except Exception as ex:  # (said in the log only)
            from . import log

            log.caught(ex, "a plant's wind exposure")
        return view

    plant_labels_on = False  # the plants' labels drawn (a view setting, not in the IFC); off at first (Fen 261203)
    # plants and Planting Areas redrawn as they change, or at Refresh (Fen 261130: a toggle in their
    # Advanced; no terrain is rebuilt either way)
    plants_live = True
    plants_pending = False

    def set_plants_live(self, on: bool) -> None:
        self.plants_live = bool(on)

    def plants_changed(self) -> bool:
        """After a plant or Planting Area change: True when it's to be redrawn now; else it waits
        for Refresh (said on the sections)."""
        if self.plants_live:
            return True
        self.plants_pending = True
        return False

    def set_plant_labels(self, on: bool) -> None:
        self.plant_labels_on = bool(on)

    # 0.105.26 (Fen 261222: "in the 2D representation in QGIS could there be a canopy outline. That would basically
    # 'dissolve' all the trees and just show an outline where there are clearings"): the trees' crowns drawn as one
    # shape in plan (QGIS), their own outlines left out; a view setting, not in the IFC; off at first
    canopy_outline_on = False

    def set_canopy_outline(self, on: bool) -> None:
        self.canopy_outline_on = bool(on)

    def plants_of_type(self, guid) -> list:
        """The GlobalIds of a plants-list row's plants in this state (picking it in the list selects
        them: Fen 261125): a type's, a species', or the one plant's (0.23)."""
        from . import plantbrowser

        if self.project is None:
            return []
        return [p.GlobalId for p in plantbrowser.plants_of_row(self.project, guid, self.session.sid)]

    def assign_test_values(self, seed=None) -> str:
        """Advanced › Testing (0.22, Fen 261203): believable values for every plant species."""
        from . import plantlife

        n = plantlife.assign_test_values(self.project, seed)
        self.session.ifc_dirty = True
        return f"Believable values given to {n} plant species"

    def vary_plant_values(self, percent=20.0, seed=None) -> str:
        """Planting's Advanced (0.25, Fen 261204): every species its own values near its type's defaults."""
        from . import plantlife

        n = plantlife.vary_from_defaults(self.project, percent, seed)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()
        return f"{n} plant species given their own values, within {percent:g}% of their type's defaults"

    def set_plant_option(self, guid, key, value, selected=None):
        """One of a plant type's options. Status (Fen 261125: a dropdown, not four buttons) is for
        the selected plants (selected: their GlobalIds from the map or the view), else all of
        the type's; Mixed changes nothing."""
        from . import plantlife
        from .landfx import PlantData

        if key == "PlantStatus":
            from . import panel

            if value == panel.MIXED:
                return
            self.set_plant_status(list(selected) if selected else self.plants_of_type(guid), str(value))
            return
        from . import plantbrowser

        if str(key).startswith(plantbrowser.RUN):  # (0.87.0) a species' row: for every one of its plants here
            k = str(key)[len(plantbrowser.RUN) :]
            for el in plantbrowser.plants_of_row(self.project, guid, self.session.sid):
                self.set_plant_option(el.GlobalId, k, value)
            return
        if key in ("GroundTreatment", "GroundRadius"):  # (0.26: a species' or one plant's ground)
            self.session.timeline._set_ground(self.project.model.by_guid(guid), key, value)
            return
        lvl = self.plant_row_level(guid)
        if lvl == "type":  # a type row's fields are its defaults
            from . import plantbrowser

            self.session.timeline.set_type_default(str(guid)[len(plantbrowser.TYPE_ROW) :], key, value)
            return
        if lvl == "plant" and key == "PlantIn":  # (0.105.23) out of its Forest, or into the project's
            self.set_plant_in(list(selected) if selected else [guid], str(value))
            return
        if lvl == "plant" and key == "Species":  # (0.102.0) moved to another species, with the others picked
            self.move_to_species(list(selected) if selected else [guid], str(value))
            return
        if lvl == "species" and key == "Species":
            # (0.105.21, Fen 261222: a tree of a Forest switched to a Tree from its species' row): the species' plants
            # picked (on the map or in the view) moved to the one chosen, else all of them; the same one: nothing
            if str(value) == str(guid):
                return
            from . import plants

            def of_it(g):
                try:
                    el = self.project.model.by_guid(str(g))
                except RuntimeError:
                    return False
                return (
                    el is not None and getattr(plants.ifcopenshell.util.element.get_type(el), "GlobalId", "") == guid
                )

            picked = [g for g in (selected or ()) if of_it(g)]
            mine = picked or self.plants_of_type(guid)  # (none picked: its plants shown in this state, as Status)
            if mine:
                self.move_to_species(mine, str(value))
            return
        if lvl == "plant" and key == "NeverCut":  # (0.105.17) never cut by a solar clearing
            from . import plants

            mine = plants.own(self.project, self.project.model.by_guid(guid), self.session.sid)  # (0.105.27)
            self.project.set_pset(mine, "Ridge_Plant", {"NeverCut": bool(value)})
            self.session.ifc_dirty = True
            self.session.clearings.clearings_pending = True
            return
        if lvl == "plant":  # one plant's own planted size and date (0.23)
            from . import plantbrowser, plants

            # (0.105.27, the design-state audit: changed in an iteration, it is that iteration's plant alone)
            mine = plants.own(self.project, self.project.model.by_guid(guid), self.session.sid)
            plantbrowser.set_plant_value(self.project, mine, key, value,
                                         self.session.library.plant_library(quiet=True))  # fmt: skip
            self.session.ifc_dirty = True
            self.session.timeline.forget_life()
            return
        t = self.project.model.by_guid(guid)
        if key == "RidgeType":  # Tree, Shrub, Forb, Grass (0.13, 0.21); Forest (0.100.0)
            from . import plants

            plants.set_plant_type(self.project, t, str(value))
        elif key == "WindTolerance":  # (0.103.0) against its plants' exposure in a wind study
            from . import wind

            if str(value) not in wind.TOLERANCE:
                raise ValueError(f"Wind tolerance is one of {', '.join(wind.TOLERANCE)}")
            self.project._set_pset(t, "Ridge_PlantType", {"WindTolerance": str(value)})
        elif key == "OfficeSymbol":  # (0.105.27) the office's plan symbol its plants are drawn with in QGIS
            from . import plansymbols

            plansymbols.set_own(self.project, t, str(value or ""))
        elif key == "PlanSymbol":  # how its plants are drawn in plan (0.21, Fen 261202)
            from . import plantmodels

            if str(value) not in dict(plantmodels.PLAN_STYLES):
                raise ValueError(f"A plan symbol is one of {', '.join(dict(plantmodels.PLAN_STYLES))}")
            self.project._set_pset(t, "Ridge_PlantType", {"PlanSymbol": str(value)})
        elif key == "Name":  # the Plant library (0.18.6): its name
            if not str(value).strip():
                raise ValueError("A plant needs a name")
            # (0.105.23: where its standard names were only its old name, or one Ridge gave it for want of one, they
            # go with it: a real botanical name, or LandFX's, stays)
            from . import plantlibrary
            from .pset_cache import cached_pset

            was, new = str(t.Name or ""), str(value).strip()
            veg = cached_pset(t, "Pset_VegetationCommon") or {}
            follow = {k: new for k in ("BotanicalName", "LocalName")
                      if str(veg.get(k) or "") in (was, *plantlibrary.PLACEHOLDER_NAMES) and veg.get(k)}  # fmt: skip
            t.Name = new
            if follow:
                self.project._set_pset(t, "Pset_VegetationCommon", follow)
        elif key in plantlife.KEYS or key == plantlife.HABIT:  # its sizes, ages and leaf dates (0.18.6)
            plantlife.set_value(self.project, t, key, value)
        else:
            PlantData(self.project).edit(t, key, value)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()

    def set_plant_status(self, guids, status) -> int:
        """Status as an event (0.13, Fen 261123): from the current phase on, these plants are
        Existing, New, Kill (dead, staying) or Remove (taken out: gone in the later phases)."""
        from . import plants

        els = [self.project.model.by_guid(g) for g in guids]
        self.session.timeline.forget_life()
        n = 0
        if status == "Existing":
            # 0.105.53 (Fen 261224: "if the tree is marked existing, it goes into the Existing phase and follows
            # these rules"): a plant marked Existing while a later phase is shown is the first phase's, inherited
            # there, not one planted later. One an iteration changed stays where it is (only standard ones).
            from . import phases, states

            first = phases.phases(self.project)[0]["id"] if phases.phases(self.project) else None
            if first is not None and self.session.phase_id() != first:
                for el in els:
                    if phases.phase_of(self.project, el) not in (None, first) and states.is_standard(
                        self.project, el
                    ):
                        phases.assign(self.project, el, first)
                        n += 1
                if n:
                    from . import log

                    log.did(
                        f"{n} plant{'' if n == 1 else 's'} marked Existing put in the "
                        f"{phases.phases(self.project)[0]['name']} phase (existing plants are that phase's)"
                    )
        n += plants.set_status(self.project, els, self.session.phase_id(), status)
        self.session.ifc_dirty = self.session.ifc_dirty or bool(n)
        return n

    def export_landfx_dxf(self, path, scale=1.0, offset=(0.0, 0.0)) -> str:
        """The plants back to LandFX (0.15, Fen 261123): a DXF to Insert or XREF into the LandFX
        drawing, in plain words what was written."""
        from . import landfx_dwg

        r = landfx_dwg.export_dxf(
            self.project, path, self.session.sid, self.session.phase_id(), scale=scale, offset=offset
        )
        msg = f"{r['written']} plants written for LandFX to {__import__('pathlib').Path(path).name}"
        if r["removed"]:
            msg += f"; {r['removed']} Removed left out"
        if r["no_landfx"]:
            msg += f"; {r['no_landfx']} of kinds LandFX never had left out (import them from the drawing first)"
        return msg + ". In AutoCAD: Insert (or XREF) it into the LandFX drawing"

    def import_landfx_dwg(self, path, scale=1.0, offset=(0.0, 0.0)) -> str:
        """A LandFX planting plan's plants (0.13, Fen 261123), in plain words what was done."""
        from . import landfx_dwg

        found, notes = landfx_dwg.read(path)
        if not found:
            return f"No LandFX plants in {__import__('pathlib').Path(path).name}"
        r = landfx_dwg.place(self.project, found, self.session.sid, scale=scale, offset=offset)
        self.session.ifc_dirty = self.session.ifc_dirty or bool(r["placed"])
        msg = f"{r['placed']} plants of {r['types']} kinds placed from the drawing ({r['types_new']} new kinds)"
        if r.get("concept"):
            msg += f"; {r['concept']} of them LandFX concept plants (flagged Concept)"
        if r["off_site"]:
            msg += (f"; {r['off_site']} more than 2,000 ft off the site were left out (is the drawing in the "
                    f"project's coordinates?)")  # fmt: skip
        if notes["origin"]:
            msg += f"; {notes['origin']} at the drawing's origin (a legend's) left out"
        if notes.get("via") == "dwg2dxf":  # (Fen 261203: his LibreDWG's listing was broken)
            msg += ". Read through LibreDWG's dwg2dxf: its dwgread listing was broken"
        filled = self.session.library.library_fill()  # (the office library's values for the species: 0.23)
        if filled:
            msg += f". {filled}"
        return msg

    def plant_action(self, guid, action) -> str:
        """A button of a plants-list row's options: × (clear:<key>) takes a value set by hand back to
        the office library's, LandFX's or its type's default; a plant's own back to its species'.
        Returns what was done, in words ("" when nothing)."""
        from . import plantbrowser

        if str(action).startswith(plantbrowser.CLEAR):
            key = str(action)[len(plantbrowser.CLEAR) :]
            lvl = self.plant_row_level(guid)
            if key.startswith(plantbrowser.RUN):  # (0.87.0) a species' row: every one of its plants' own value
                key = key[len(plantbrowser.RUN) :]
                from . import plants

                for el in plantbrowser.plants_of_row(self.project, guid, self.session.sid):
                    if key in plantbrowser.own_values(el) or plantbrowser.plant_own(el).get(key) is not None:
                        el = plants.own(self.project, el, self.session.sid)  # (0.105.27: this state's alone)
                    plantbrowser.set_plant_value(self.project, el, key, "")
                self.session.ifc_dirty = True
                self.session.timeline.forget_life()
                return "Its species' value again, for all its plants"
            if lvl == "plant":
                from . import plants

                mine = plants.own(self.project, self.project.model.by_guid(guid), self.session.sid)  # (0.105.27)
                plantbrowser.set_plant_value(self.project, mine, key, "")
                said = "Its species' value again"
            elif lvl == "species":
                from . import plantlibrary, plantlife

                t = self.project.model.by_guid(guid)
                plantlife.set_value(self.project, t, key, "")
                lib = self.session.library.plant_library(quiet=True)
                got = plantlibrary.apply(self.project, lib, [t]) if lib is not None else {"values": 0}
                said = "The office library's value again" if got["values"] else "Its type's default again"
            else:
                return ""
            self.session.ifc_dirty = True
            self.session.timeline.forget_life()
            return said
        if action == "unlock":
            self.session.library.unlock_plant(guid)
            return "The schedule's values again"
        return ""

    def remove_plant_kind_question(self, guid) -> str:
        """What the plants list's bin asks first (plain words: how many plants go with it)."""
        from .landfx import PlantData

        lvl = self.plant_row_level(guid)
        if lvl == "type":
            return ""
        if lvl == "plant":
            return "Remove this plant in this iteration?"
        t = self.session._element(guid)
        name = str(PlantData(self.project).values(t).get("Botanical") or t.Name or "this plant")
        n = len(self.plants_of_type(guid))
        return f"Remove {name} and its {n} plant{'s' if n != 1 else ''} in this iteration?"

    def remove_plant_kind(self, guid) -> str:
        """The plants list's bin (Fen 261202: "the delete plants doesn't work when pressing that trash
        icon"): a plant's plants removed in this state, and the plant itself when nothing else uses
        it (no plants in other states, no Planting Area's mix). Returns what was done, in words."""
        import ifcopenshell.api

        from . import plantareas, plants

        lvl = self.plant_row_level(guid)
        if lvl == "type":
            return "Pick a species or a plant to remove (a whole type isn't removed at once)"
        if lvl == "plant":  # one plant (0.23)
            plants.remove_plant(self.project, self.project.model.by_guid(guid), self.session.sid)
            self.session.ifc_dirty = True
            self.session.timeline.forget_life()
            return "1 plant removed"
        t = self.session._element(guid)
        if t is None:
            return ""
        gone = 0
        for p in plants.plants_of(self.project, t, self.session.sid):
            plants.remove_plant(self.project, p, self.session.sid)
            gone += 1
        self.session.ifc_dirty = True
        sids = [st["id"] for st in states.states(self.project)]
        mine = [p for p in plants.plants(self.project) if plants.ifcopenshell.util.element.get_type(p) == t]
        left = [p for p in mine if any(states.visible(self.project, p, x) for x in sids)]
        mixes = [a.Name or "a Planting Area" for a in plantareas.all_elements(self.project)
                 if any(m.get("plant") == guid for m in plantareas.mix(a))]  # fmt: skip
        said = f"{gone} plant{'s' if gone != 1 else ''} removed"
        if mixes:
            return said + f"; the plant stays in the list (it is in {', '.join(sorted(set(mixes)))}'s mix)"
        if left:
            return said + f"; the plant stays in the list ({len(left)} of its plants are in other iterations)"
        for p in mine:  # (removed in every state: kept only for iterations, and there are none)
            ifcopenshell.api.run("root.remove_product", self.project.model, product=p)
        ifcopenshell.api.run("root.remove_product", self.project.model, product=t)
        return said + ", and the plant from the list"

    def add_plant_kind(self, name, plant_type="Tree") -> str:
        """A new plant kind (Fen 261125: "+" for a normal plant); returns its GlobalId. An existing
        kind of that name is used as it is."""
        from . import plants

        t = plants.species_types(self.project).get(name)
        if t is None:
            t = plants.add_species(self.project, name, name)
            plants.set_plant_type(self.project, t, plant_type)
            self.session.ifc_dirty = True
        return t.GlobalId

    def point_cloud_options(self, guid):
        from . import panel

        return panel.point_cloud_options(
            self.project, self.project.model.by_guid(guid), self.session.DRAWS_CLOUD_OPTIONS
        )

    def hide_cloud_area(self, guid, outline) -> str:
        """An area of a point cloud hidden (0.105.49): its points inside the outline (local) are not drawn. Returns
        what to say; the app draws the cloud again."""
        from . import pointclouds

        n = pointclouds.hide_area(self.project, self.project.model.by_guid(guid), outline)
        self.session.ifc_dirty = True
        return f"Hidden: {n} area{'s' if n != 1 else ''} of this point cloud (its file is as it was)"

    # 0.105.56 (Fen 261224: "can you expand the hide features. Can this be under a carrot menu 'Hide Areas', and
    # have this be a list with our standard list functions that you can add and subtract items from either by
    # drawing, or by selecting a polygon. And they should be editable"): a point cloud's hidden areas as rows.
    # A row's id is "<the cloud's id>:<its number from 0>": the areas have no ids of their own (one outline each,
    # kept together on the cloud).

    def cloud_hidden_items(self, guid) -> list:
        from . import hardscape, panel, pointclouds

        el = self.session._element(guid)
        if el is None:
            return []
        # (its size in square feet or meters: a hidden area is a roof or a car, not acres)
        unit = "ft" if abs(hardscape._ft(self.project) - 1.0) < 0.01 else "m"
        return [panel.Item(f"{guid}:{k}", f"Area {k + 1}", info=f"{q.area:,.0f} sq {unit}", kind="cloud_hidden")
                for k, q in enumerate(pointclouds.hidden_areas(el))]  # fmt: skip

    def _cloud_hidden(self, ident):
        guid, _sep, k = str(ident).rpartition(":")
        el = self.session._element(guid)
        if el is None or not k.isdigit():
            raise ValueError("That hidden area is not there any more")
        return el, int(k)

    def cloud_hidden_outline(self, ident):
        """A hidden area's outline (a local Polygon), or None when it is not there any more."""
        from . import pointclouds

        try:
            el, k = self._cloud_hidden(ident)
        except ValueError:
            return None
        polys = pointclouds.hidden_areas(el)
        return polys[k] if k < len(polys) else None

    def remove_cloud_hidden(self, ident) -> str:
        """One hidden area shown again (its row's bin). Returns what to say; the app draws the cloud again."""
        from . import pointclouds

        el, k = self._cloud_hidden(ident)
        left = pointclouds.remove_hidden(self.project, el, k)
        self.session.ifc_dirty = True
        return f"That area is shown again; {left} still hidden" if left else "That area is shown again: none hidden"

    def reshape_cloud_hidden(self, ident, outline) -> bool:
        """A hidden area takes the outline it was reshaped to. Returns whether it changed."""
        from . import pointclouds

        el, k = self._cloud_hidden(ident)
        polys = pointclouds.hidden_areas(el)
        if k < len(polys) and outline is not None and polys[k].equals_exact(outline, 1e-6):
            return False
        pointclouds.set_hidden(self.project, el, k, outline)
        self.session.ifc_dirty = True
        return True

    def show_cloud_areas(self, guid, every: bool = True) -> str:
        """The area hidden last, or every one, shown again (0.105.49). Returns what to say."""
        from . import pointclouds

        el = self.project.model.by_guid(guid)
        if every:
            n = pointclouds.show_all(self.project, el)
            said = f"All of it shown again ({n} hidden area{'s' if n != 1 else ''} let go)" if n else ""
        else:
            left = pointclouds.show_last(self.project, el)
            said = f"The last hidden area is shown again; {left} still hidden"
        if not said:
            raise ValueError("No area of this point cloud is hidden")
        self.session.ifc_dirty = True
        return said

    def set_point_cloud_option(self, guid, key, value) -> None:
        """How a point cloud is shown (0.18.6), kept in the IFC; the app redraws it."""
        from . import pointclouds

        pointclouds.set_view_param(self.project, self.project.model.by_guid(guid), key, value)
        self.session.ifc_dirty = True

    def plant_from_model(self, object_name: str) -> str:
        """A plant kind for a model added to the scene (Fen 261130: "right click ... only gives me
        the option to add as an entourage and context, not a plant"): named from the model
        (Botaniq's names give the species and type). Returns its GlobalId; its Complex model is
        taken by the app."""
        from . import plantmodels, plants

        botanical, kind = plantmodels.name_from_model(object_name)
        t = plants.species_types(self.project).get(botanical)
        if t is None:
            t = plants.add_species(self.project, botanical, botanical)
            plants.set_plant_type(self.project, t, kind)
            self.session.ifc_dirty = True
        return t.GlobalId
