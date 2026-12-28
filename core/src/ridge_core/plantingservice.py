"""Planting Areas' part of the session: the areas as a list, their options, their plant mixes and a Forest's mix
(0.14).

The session's part that was `HostSession.PlantingAreaMixin` (moved in 0.105.0, the outside review of 0.102.0's R5: the
session composed of services); `session.planting` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class PlantingService:
    """Planting Areas (0.14) for both apps' sessions: the list, adding, options, painting, the
    plants' places (chosen here, the same in both apps), status."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    def planting_area_items(self):
        from . import panel

        return panel.planting_area_items(self.project, self.session.sid)

    def planting_area_options(self, guid):
        from . import panel

        if self.session._element(guid) is None:
            return None
        v = panel.planting_area_options(self.project, self.session.sid, guid, self.session.phase_id())
        from . import textures  # (0.95.0: its texture, last)

        v.fields.append((panel.FIELDS["Texture"][1], textures.of(self.project, "PlantingAreas", guid)))
        return v

    def set_terrain_texture(self, key) -> None:
        """Terrain › Texture (0.95.0): a texture, by the season, or none."""
        from . import textures

        textures.set_terrain(self.project, str(key or ""))
        self.session.ifc_dirty = True

    def set_anti_tiling(self, on) -> None:
        """Ridge's textures with their repeats broken up, or not (0.96.0)."""
        from . import textures

        textures.set_anti_tiling(self.project, bool(on))
        self.session.ifc_dirty = True

    def add_planting_area(self, poly, name="", mode="outline", **settings) -> str:
        """A new Planting Area over poly (shapely Polygon, local) in the current state."""
        from . import plantareas

        el = plantareas.add(self.project, poly, name, mode, self.session.sid, **settings)
        self.session.ifc_dirty = True
        return el.GlobalId

    def set_planting_area_option(self, guid, key, value) -> str:
        """Change one setting (or one mix slot); returns the GlobalId now holding it."""
        import json

        from . import panel, plantareas

        if key == "AreaTexture":  # 0.95.0: the ground's photo-real texture under it
            from . import textures

            textures.set_of(self.project, "PlantingAreas", guid, str(value or ""))
            self.session.ifc_dirty = True
            return guid
        if key == "AreaStatus":  # a dropdown (Fen 261130), not four buttons
            self.set_planting_area_status(guid, str(value))
            return guid
        if key in ("LandCover", "ExistingLandCover"):  # 0.33: soil carbon (kept on it, nothing redrawn)
            from . import soilcarbon

            # 0.105.27 (the design-state audit): in an iteration, that iteration's area only (a copy of it there)
            el = plantareas.edit(self.project, self.project.model.by_guid(guid), self.session.sid)
            if key == "LandCover":
                soilcarbon.set_area(self.project, el, cover=str(value or "auto"))
            else:
                soilcarbon.set_area(self.project, el, existing=str(value or ""))
            self.session.ifc_dirty = True
            return el.GlobalId
        el = self.project.model.by_guid(guid)
        if key == "Assembly":  # 0.26: its ground, a planting assembly (or none)
            from . import assemblies

            new = plantareas.edit(self.project, el, self.session.sid)
            if value:
                assemblies.assign(self.project, new, self.project.model.by_guid(str(value)))
            elif assemblies.of(new) is not None:
                ifcopenshell_api_unassign(self.project, new)
            self.session.ifc_dirty = True
            return new.GlobalId
        if key.startswith(("Plant", "Share")) and key[-1].isdigit():
            values = {"Mix": json.dumps(panel.planting_area_mix_with(el, key, value))}
        elif key in ("KeepClear",):
            values = {key: bool(value)}
        elif key == "Seed":
            values = {key: int(round(float(value)))}
        elif key in ("Mode", "Level", "EdgeFeatherSide"):
            values = {key: str(value)}
            if key == "Mode" and value == plantareas.PAINTED and not plantareas.params(el).get("Grid"):
                # painting starts from the outline: every cell inside it fully on
                values["Grid"] = json.dumps(plantareas.grid_from_outline(self.project, plantareas.outline(el)))
        else:
            values = {key: float(value)}
        new = plantareas.edit(self.project, el, self.session.sid, **values)
        self.session.ifc_dirty = True
        return new.GlobalId

    def reseed_planting_area(self, guid) -> str:
        from . import plantareas

        el = self.project.model.by_guid(guid)
        seed = int(plantareas.params(el)["Seed"] or 0) + 1
        return plantareas.edit(self.project, el, self.session.sid, Seed=seed).GlobalId

    def set_planting_area_outline(self, guid, poly) -> str:
        from . import plantareas

        new = plantareas.edit(self.project, self.project.model.by_guid(guid), self.session.sid, poly=poly)
        self.session.ifc_dirty = True
        return new.GlobalId

    def set_planting_area_weights(self, guid, weights) -> str:
        """The painted weights (rows × cols, 0–1), from Blender's weight paint."""
        from . import plantareas

        new = plantareas.set_weights(self.project, self.project.model.by_guid(guid), weights, self.session.sid)
        self.session.ifc_dirty = True
        return new.GlobalId

    def rename_planting_area(self, guid, name) -> bool:
        el = self.session._element(guid)
        if el is None or not name or name == el.Name:
            return False
        el.Name = name
        self.session.ifc_dirty = True
        return True

    def remove_planting_area(self, guid):
        from . import plantareas

        plantareas.remove(self.project, self.project.model.by_guid(guid), self.session.sid)
        self.session.ifc_dirty = True

    def area_mix_items(self, guid):
        from . import panel

        el = self.session._element(guid)
        return [] if el is None else panel.area_mix_items(self.project, el)

    def area_mix_options(self, guid, k):
        from . import panel

        el = self.session._element(guid)
        return panel.OptionsView() if el is None else panel.area_mix_options(self.project, el, k)

    def _mix_changed(self, guid, mx) -> str:
        import json

        from . import plantareas

        new = plantareas.edit(self.project, self.project.model.by_guid(guid), self.session.sid, Mix=json.dumps(mx))
        self.session.ifc_dirty = True
        return new.GlobalId

    def set_area_mix(self, guid, k, key, value) -> str:
        """One plant of a Planting Area's mix: its plant or its weight. Returns the area's GlobalId."""
        from . import plantareas

        mx = plantareas.mix(self.project.model.by_guid(guid))
        k = int(k)
        if not 0 <= k < len(mx):
            raise ValueError("That plant is no longer in the mix")
        mx[k][key] = float(value) if key == "share" else str(value)
        return self._mix_changed(guid, mx)

    def add_area_mix(self, guid, plant=None) -> tuple:
        """A plant more in the mix (the first of the project's not in it yet), weight 10, or the
        others' average. Returns (GlobalId, its index)."""
        from . import plantareas, plants

        mx = plantareas.mix(self.project.model.by_guid(guid))
        have = {m.get("plant") for m in mx}
        if plant is None:
            free = [t.GlobalId for t in plants.species_types(self.project).values() if t.GlobalId not in have]
            if not free:
                raise ValueError("Every plant of the project is in this mix already: add a plant in Planting first")
            plant = free[0]
        w = sum(float(m.get("share") or 0) for m in mx) / len(mx) if mx else 100.0
        mx.append({"plant": plant, "share": round(w, 2) or 10.0})
        return self._mix_changed(guid, mx), len(mx) - 1

    def remove_area_mix(self, guid, k) -> str:
        from . import plantareas

        mx = plantareas.mix(self.project.model.by_guid(guid))
        k = int(k)
        return self._mix_changed(guid, [m for i, m in enumerate(mx) if i != k])

    # ---- a Forest's mix (0.102.0, Fen 261220): a list of species and their shares

    def forest_mix_items(self, guid):
        from . import panel

        t = self.session._element(guid)
        return [] if t is None else panel.forest_mix_items(self.project, t)

    def forest_mix_options(self, guid, k):
        from . import panel

        t = self.session._element(guid)
        return panel.OptionsView() if t is None else panel.forest_mix_options(self.project, t, k)

    def set_forest_mix(self, guid, k, key, value) -> None:
        from . import plants

        t = self.project.model.by_guid(guid)
        pairs = plants.forest_pairs(self.project, t)
        k = int(k)
        if not 0 <= k < len(pairs):
            raise ValueError("That species is no longer in the mix")
        if key == "share":
            if float(value) < 0:
                raise ValueError("A share is 0 or more")
            pairs[k][1] = float(value)
        elif key == "plant":
            if any(g == str(value) for i, (g, _s) in enumerate(pairs) if i != k):
                raise ValueError("That species is in the mix already")
            pairs[k][0] = str(value)
        else:
            raise KeyError(key)
        plants.set_forest_pairs(self.project, t, pairs)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()

    def add_forest_mix(self, guid) -> int:
        """A species more in the Forest's mix (the first of the project's trees not in it, else any), at the others'
        average share. Returns its row."""
        from . import plants

        t = self.project.model.by_guid(guid)
        pairs = plants.forest_pairs(self.project, t)
        have = {g for g, _s in pairs}
        free = [s for s in plants.species_types(self.project).values()
                if s.GlobalId not in have and s != t and not plants.is_forest(s)]  # fmt: skip
        if not free:
            # (0.105.23, Fen 261222: "Im still getting that same error when I try to add a species to the forest
            # list"; "you had to make it first as a new species": with none left to add, + makes one, a tree with no
            # plants of its own, and adds it: named and given its look in its own row)
            free = [self.project.model.by_guid(self.session.plants.add_new_species(None))]
        free.sort(key=lambda s: (plants.plant_type(s) != "Tree", s.Name or ""))
        share = sum(float(s) for _g, s in pairs) / len(pairs) if pairs else 100.0
        pairs.append([free[0].GlobalId, round(share, 1) or 10.0])
        plants.set_forest_pairs(self.project, t, pairs)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()
        return len(pairs) - 1

    def remove_forest_mix(self, guid, k) -> None:
        from . import plants

        t = self.project.model.by_guid(guid)
        pairs = [p for i, p in enumerate(plants.forest_pairs(self.project, t)) if i != int(k)]
        plants.set_forest_pairs(self.project, t, pairs)
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()

    def even_forest_mix(self, guid) -> str:
        from . import plants

        t = self.project.model.by_guid(guid)
        pairs = plants.forest_pairs(self.project, t)
        if not pairs:
            return "The mix is empty"
        plants.set_forest_pairs(self.project, t, [[g, round(100.0 / len(pairs), 2)] for g, _s in pairs])
        self.session.ifc_dirty = True
        self.session.timeline.forget_life()
        return f"Each of its {len(pairs)} species {100.0 / len(pairs):.0f}%"

    def set_planting_area_status(self, guid, status) -> int:
        from . import plantareas

        n = plantareas.set_status(self.project, [self.project.model.by_guid(guid)], self.session.phase_id(), status)
        self.session.ifc_dirty = self.session.ifc_dirty or bool(n)
        return n

    def planting_area_scatters(self, sid=None):
        """[(element, plantareas.Scatter, status)] for every area shown in this state and phase
        (and [(element, message)] for any that can't be worked out). One sampler and one keep-clear
        outline for all."""
        from . import phases, plantareas, plants
        from .sampling import GradeSampler

        sid = self.session.sid if sid is None else sid
        els = plantareas.elements(self.project, sid)
        if not els:
            return [], []
        grade = GradeSampler(self.project, sid)
        clear = plantareas.keep_clear(self.project, sid, grade)
        pid = phases.phase_of_state(self.project, sid)
        ok, bad = [], []
        for el in els:
            status = plantareas.status_in(self.project, el, pid)
            if not plants.drawn(status):  # (0.102.0: gone in the phase of its Remove)
                continue
            try:
                ok.append((el, plantareas.scatter(self.project, el, sid, grade, clear), status))
            except plantareas.PlantingAreaError as e:
                bad.append((el, str(e)))
        return ok, bad


def ifcopenshell_api_unassign(project, el) -> None:
    """el no longer typed by its assembly (and no layers of its own)."""
    import ifcopenshell.api

    ifcopenshell.api.run("type.unassign_type", project.model, related_objects=[el])
