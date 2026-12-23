"""The HUD's part of the session: what a click on the view picked, its basic settings, a change (0.16, Fen
261124).

The session's part that was `HostSession.HudMixin` (moved in 0.105, the outside review of 0.102.0's R5: the
session composed of services); `session.hud` in both apps.
"""

from __future__ import annotations

import time  # noqa: F401

import numpy as np  # noqa: F401

from . import log, phases, states  # noqa: F401
from .pset_cache import cached_pset  # noqa: F401


class HudService:
    """The HUD (0.16, Fen 261124) for both apps: what a click picked, its basic settings, a change."""

    def __init__(self, session):
        self.session = session

    @property
    def project(self):
        return self.session.project

    def hud_target(self, guid, xy=None, tolerance=0.0):
        """What a click on element guid at xy (local, or None) picked: a plant (its kind's
        settings), one of an Alignment's stations or a Pad's or Alignment's vertex when the click is
        within tolerance (project units) of one, else the element itself. None: nothing Ridge shows."""
        import ifcopenshell.util.element

        from . import grading, hardscape, hud, plantareas, plants, stations

        el = self.session._element(guid)
        if el is None:
            return None
        if el in plants.plants(self.project):
            t = ifcopenshell.util.element.get_type(el)
            if t is None:
                return None
            name = plantareas.plant_name(self.project, t.GlobalId)
            return hud.Target("plants", t.GlobalId, f"Plant: {name}", plant=guid)
        kind = grading.kind_of(el)
        if kind in (grading.AREA, grading.LINEAR):
            label = f"{'Pad' if kind == grading.AREA else 'Linear'} {grading.tag_of(el)} {el.Name or ''}".strip()
            if xy is not None and tolerance > 0:
                if kind == grading.LINEAR:
                    try:
                        sts = [s for s in stations.layout(self.project, el).stations if s.xy is not None]
                    except Exception as e:  # never silently: the Linear itself still comes up
                        log.caught(e, "hud stations")
                        sts = []
                    i = hud.nearest([s.xy[:2] for s in sts], xy, tolerance)
                    if i is not None:
                        s = sts[i]
                        return hud.Target(
                            "stations", f"{guid}#{s.key}", f"Station {s.ident} {s.name or ''} on {label}".strip()
                        )
                pts = np.asarray(grading.params(el)["points"], float)
                i = hud.nearest(pts[:, :2], xy, tolerance)
                if i is not None:
                    return hud.Target(hud.VERTEX, f"{guid}#{i}", f"Vertex {i + 1} of {label}")
            return hud.Target("operations", guid, label)
        if el in hardscape.all_elements(self.project):
            return hud.Target("hardscape", guid, f"Hardscape {hardscape.tag_of(el)} {el.Name or ''}".strip())
        if el in plantareas.all_elements(self.project):
            return hud.Target(
                "planting_areas", guid, f"Planting Area {plantareas.tag_of(el)} {el.Name or ''}".strip()
            )
        return None

    def hud_station_target(self, guid, key):
        """The "?" pop-up's target for one station of an Alignment (0.43.1: picked anywhere along its line)."""
        from . import grading, hud, stations

        el = self.session._element(guid)
        if el is None:
            return None
        st = next((x for x in stations.layout(self.project, el).stations if x.key == key), None)
        if st is None:
            return None
        label = f"Linear {grading.tag_of(el)} {el.Name or ''}".strip()
        return hud.Target("stations", f"{guid}#{key}", f"Station {st.ident} {st.name or ''} on {label}".strip())

    def hud_options(self, target):
        """The target's settings: all of them since 0.105.30 (until then nothing Advanced)."""
        from . import hud

        if target is None or self.session._element(target.guid) is None:
            return None
        k = target.key
        if k == "plants":
            v = self.session.plants.plant_options(target.ident)
            if v is not None and target.plant:  # its Status: the clicked plant's own
                from . import plants

                el = self.project.model.by_guid(target.plant)
                now = plants.status_in(self.project, el, self.session.phase_id())
                v.fields = [(f, now if f.key == "PlantStatus" else val) for f, val in v.fields]
        elif k == "operations":
            v = self.session.operation_options(target.ident)
        elif k == "stations":
            v = self.session.alignments.station_options(target.guid, target.part)
        elif k == hud.VERTEX:
            return hud.vertex_view(self.project, self.session.sid, target.guid, target.part)
        elif k == "hardscape":
            v = self.session.hardscape.hardscape_options(target.ident)
        elif k == "planting_areas":
            v = self.session.planting.planting_area_options(target.ident)
        else:
            return None
        return hud.whole(v)  # (0.105.30: every option, not the short form)

    def hud_set(self, target, key, value):
        """Change one of the target's settings; returns the target now (an iteration's copy keeps
        being the one shown)."""
        from dataclasses import replace

        from . import hud

        k = target.key
        if k == "plants":
            self.session.plants.set_plant_option(target.ident, key, value, [target.plant] if target.plant else None)
            return target
        if k == "operations":
            return replace(target, ident=self.session.set_operation_option(target.ident, key, value))
        if k == "stations":
            new = self.session.alignments.set_station_value(target.guid, target.part, key, value)
            return replace(target, ident=f"{new}#{target.part}")
        if k == hud.VERTEX:
            new = hud.set_vertex(self.project, self.session.sid, target.guid, target.part, float(value))
            self.session.ifc_dirty = True
            return replace(target, ident=f"{new}#{target.part}")
        if k == "hardscape":
            return replace(target, ident=self.session.hardscape.set_hardscape_option(target.ident, key, value))
        if k == "planting_areas":
            return replace(target, ident=self.session.planting.set_planting_area_option(target.ident, key, value))
        raise ValueError(f"The HUD can't change a {k}")

    def hud_action(self, target, action) -> str:
        """A status button on the HUD (plants: the clicked plant itself; a Planting Area: it)."""
        from . import plants

        status = next(s for s in plants.STATUSES if s.lower() == action[len("status_") :])
        if target.key == "planting_areas":
            self.session.planting.set_planting_area_status(target.ident, status)
        elif target.key == "plants" and target.plant:
            self.session.plants.set_plant_status([target.plant], status)
        return f"{status} from this phase on"
