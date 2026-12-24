"""Structures: every building, whatever made it; its parts, its options, the architects' IFC linked, light buildings
made full IFC (structures.py, linked.py).

The session's part that was `HostSession.StructureMixin` (moved in 0.105.5, the outside review of 0.102.0's R5: the
session composed of services); `session.structures` in both apps.
"""

from __future__ import annotations

from . import phases


class StructureService:
    """Structures's part of the session."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    # ---- Structures (0.33, Fen 261206): every building, whatever made it

    def building_items(self) -> list:
        from . import panel

        return panel.building_items(self.project, self.session.sid)  # (0.105.24: this design state's)

    def new_building(self, name: str = ""):
        """An empty building in the IFC (Structures' +). Returns its GlobalId."""
        from . import structures

        b = structures.new_building(self.project, name, self.session.sid)  # (0.105.24: in an iteration, its own)
        self._built_now(b)
        self.session.ifc_dirty = True
        return b.GlobalId

    def _built_now(self, b) -> None:
        """A building made or linked here is built in the phase shown (0.105.30, Fen 261223: "a building created in
        proposed phase, shows up in existing too"); one brought in from a scan stands from the start."""
        from . import fromscan

        fromscan.set_built_in(self.project, b, phases.phase_of_state(self.project, self.session.sid))

    def add_to_building(self, guid, element_guids) -> list[str]:
        """Put elements (their GlobalIds) in the building; what was done, said (never silently)."""
        from . import panel, structures

        if not guid:
            raise ValueError(panel.LABELS["structure_none"])
        b = self.project.model.by_guid(guid)
        els = []
        for g in element_guids:
            try:
                els.append(self.project.model.by_guid(g))
            except RuntimeError:
                pass
        if not els:
            return ["Nothing selected that is in the IFC: select walls, roofs or slabs first"]
        done, said = structures.add_to_building(self.project, b, els)
        if done:
            self.session.ifc_dirty = True
        out = [f"{done} put in {b.Name or 'the building'}"]
        out += [f"{n}: {w}" for n, w in said[:8]] + ([f"… and {len(said) - 8} more"] if len(said) > 8 else [])
        return out

    structure_labels_on = False  # (0.71.0, Fen 261215) Label structures: a view setting, each app keeps it
    structure_outline_on = True  # (0.91.0, Fen 261217) Show IFC outline: on by default, each app keeps it

    def make_building_parts(self, guid, what, shapes) -> list[str]:
        """Drawn shapes made building parts of the kind chosen (0.71.0): shapes [(name, verts local, faces)]. Returns
        their GlobalIds."""
        from . import panel, structures

        if not guid:
            raise ValueError(panel.LABELS["structure_none"])
        b = self.project.model.by_guid(guid)
        sid = self.session.sid  # (0.105.24: in an iteration, there only)
        out = [structures.make_part(self.project, b, what, name, v, f, sid).GlobalId for name, v, f in shapes]
        if out:
            self.session.ifc_dirty = True
        return out

    def set_building_shown(self, guid, on: bool) -> None:
        from . import structures

        structures.set_hidden(self.project, self.project.model.by_guid(guid), not on)
        self.session.ifc_dirty = True

    def link_model(self, path, name="") -> str:
        """Link an architect's IFC building (0.46). Returns its GlobalId."""
        from . import linked

        b = linked.link(self.project, path, name)
        self._built_now(b)  # (0.105.30: built in the phase shown)
        self.session.ifc_dirty = True
        return b.GlobalId

    def linked_layer_items(self, guid) -> list:
        from . import panel

        return panel.linked_layer_items(self.project, guid) if guid else []

    def set_linked_layer_shown(self, guid, layer, on) -> None:
        from . import linked

        linked.set_layer_shown(self.project, self.project.model.by_guid(guid), layer, bool(on))
        self.session.ifc_dirty = True

    def building_options(self, guid):
        from . import panel

        return panel.building_options(self.project, guid) if guid else None

    def set_building_option(self, guid, key, value) -> None:
        from . import fromscan, linked, panel

        if key in linked.DEFAULTS:  # (0.46: a linked model moved or turned)
            linked.set_param(self.project, self.project.model.by_guid(guid), key, value)
            self.session.ifc_dirty = True
            return
        b = self.project.model.by_guid(guid)
        if key == "BuildingBuilt":  # (0.105.30)
            fromscan.set_built_in(self.project, b, "" if value in (None, "", panel.EXISTING_BUILDING) else str(value))
            self.session.ifc_dirty = True
            return
        if key != "BuildingDemolished":
            raise KeyError(key)
        fromscan.set_demolished(self.project, b, "" if value in (None, "", panel.KEEP_BUILDING) else str(value))
        self.session.ifc_dirty = True

    def make_ifc(self, guids) -> tuple[list, str]:
        """Light buildings made full IFC (0.100.0, Fen 261220): ([the new buildings' GlobalIds], what was done)."""
        from . import fromscan

        out, n = [], 0
        for g in guids:
            b = self.project.model.by_guid(g)
            if not fromscan.is_light(b):
                out.append(g)
                continue
            out.append(fromscan.make_ifc(self.project, b).GlobalId)
            n += 1
        if n:
            self.session.ifc_dirty = True
        said = (f"{n} building{'s' if n != 1 else ''} made full IFC (walls, roof, windows and doors; unsaved until "
                "you Save)" if n else "Already full IFC: nothing to do")  # fmt: skip
        return out, said

    def linked_to_property_centre(self, guid) -> str:
        """A linked building put at the property's centre (0.70.0)."""
        from . import linked
        from .sampling import GradeSampler

        said = linked.to_property_centre(self.project, self.project.model.by_guid(guid),
                                         GradeSampler(self.project, self.session.sid))  # fmt: skip
        self.session.ifc_dirty = True
        return said

    def rename_building(self, guid, name) -> bool:
        name = str(name or "").strip()
        el = self.project.model.by_guid(guid)
        if not name or name == el.Name:
            return False
        el.Name = name
        self.session.ifc_dirty = True
        return True

    def remove_building(self, guid) -> None:
        """Out of the project, with its parts (one from Ridge Points: bringing the scan in again brings it back)."""
        from . import fromscan, structures

        b = self.project.model.by_guid(guid)
        # 0.105.55 (Fen 261224: deleted in a phase after the one it was created in, a thing "becomes demolished in
        # that phase, and still exists in prior phases"): a building removed in a later phase's Base is given
        # that phase as its Demolished in (its own, there since 0.105.30); in the phase it was built in, removed.
        from . import phases, states

        pid = self.session.phase_id()
        order = [p["id"] for p in phases.phases(self.project)]
        built = fromscan.built_in(self.project, b) or (order[0] if order else "")
        later = pid in order and built in order and order.index(pid) > order.index(built)
        if later and states.is_base(self.project, self.session.sid):
            # (a building's own Demolished in, there since 0.105.30, names the last phase it still stands in: "drawn
            # in that phase, gone after it". Gone from the phase shown, it is the phase before this one)
            fromscan.set_demolished(self.project, b, order[order.index(pid) - 1])
            self.session.ifc_dirty = True
            return
        # (0.105.24, the design-state audit: removed in an iteration, it is removed there only)
        if structures.remove_in_state(self.project, b, self.session.sid):
            fromscan._remove_building(self.project, b)
        self.session.ifc_dirty = True

    def remove_parts(self, guid, part_guids) -> str:
        """Parts of a building taken out (0.105.35: the button, and a part's object deleted in Blender). Returns
        what was done, one line; what can't be for a part is said in it, never silently."""
        from . import structures

        b = self.project.model.by_guid(guid)
        done, said = 0, []
        for g in dict.fromkeys(str(x) for x in part_guids if x):
            try:
                said.append(structures.remove_part(self.project, b, g, self.session.sid))
                done += 1
            except ValueError as e:
                said.append(str(e))
        if done:
            self.session.ifc_dirty = True
        if not said:
            return "Nothing selected: select the part of this building to take out, in Blender's view"
        return said[0] if len(said) == 1 else f"{done} of {len(said)} parts removed; " + "; ".join(sorted(set(said)))

    def restore_parts(self, guid) -> str:
        """A linked model's parts taken out here, drawn again."""
        from . import linked

        b = self.project.model.by_guid(guid)
        n = linked.restore_parts(self.project, b) if linked.is_linked(b) else 0
        if n:
            self.session.ifc_dirty = True
        return f"{n} part{'' if n == 1 else 's'} put back" if n else "No part of it was taken out"

    def buildings_to_draw(self) -> list:
        """[(building, its shapes)] standing in this state's phase and shown: what both apps draw (0.33: every
        building, Structures)."""
        from . import fromscan, structures

        pid = phases.phase_of_state(self.project, self.session.sid)
        sid = self.session.sid  # (0.105.24: its parts as this design state has them)
        return [(b, fromscan.shapes(self.project, b, sid)) for b in structures.buildings(self.project, sid)
                if fromscan.standing(self.project, b, pid) and not structures.hidden(b)]  # fmt: skip
