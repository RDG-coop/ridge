"""The standard list (0.71.0, Fen 261215: "re work area, section and other lists, if there could just be a standard
list that has all the standard features, that each list calls. And each list is only different if there are
exception additions or subtractions").

A list of things kept with the project is a `KeptList`: its rows, the picked row's options and buttons, the +'s
choices, rename, the bin, and (when `one_at_a_time`) its dot, the one used. Each list says only how it differs:
what its rows are, how one is added, what its options are. Both apps draw every list registered here the one same
way (Blender: lists.py's hooks; QGIS: dock._Kept), and nothing about it is written anywhere else.

Lists moved here so far: Plans and Work Areas (0.71.0), Sections (0.74.0), Ponds, Seasons and Textures (0.95.0 to
0.99.0), Wind studies (0.103.0), Clearings (0.105.9), Spot elevations and Habitat Pattern (0.105.10). The others
move a few at a time, each with a test that it still does all it did.
"""

from __future__ import annotations

from .panel import FIELDS, LABELS, TIPS, Item, OptionsView, unit_text

REGISTRY: dict = {}


def register(cls):
    REGISTRY[cls.key] = cls()
    return cls


def get(key):
    """The standard list of this key, or None (a list not moved here yet)."""
    return REGISTRY.get(key)


class KeptList:
    """A list of things kept with the project. Override what differs."""

    key = ""
    one_at_a_time = False  # its dot says which one is used, and only one is
    use_writes = True  # (0.74.0) the one used is kept in the IFC (Sections': a view setting, nothing written)
    eyes = False  # (0.74.0) each row has an eye: shown or hidden in the view (each app's own)
    moves = False  # (0.105.17) its rows are in an order that matters: up and down arrows (`move`)
    checks = False  # (0.105.18) each row has a checkbox of its own: whether it does its work (`check`)
    renamable = True
    adds: tuple = ()  # the +'s choices: action keys (LABELS and TIPS hold their words); each app asks what it needs
    fields: tuple = ()  # the picked row's options (Fields)

    # -- what every list has
    def items(self, s) -> list[Item]:
        return []

    def options(self, s, ident) -> OptionsView | None:
        v = OptionsView(length=unit_text(s.project))
        values = self.values(s, ident)
        if values is None:
            return None
        v.fields = [(f, values.get(f.key)) for f in self.fields]
        v.lines = self.lines(s, ident)
        v.buttons = [(a, LABELS[a]) for a in self.buttons(s, ident)]
        return v

    def values(self, s, ident) -> dict | None:
        return {}

    def lines(self, s, ident) -> list[str]:
        return []

    def buttons(self, s, ident) -> tuple:
        return ()

    def set_option(self, s, ident, key, value) -> None:
        raise KeyError(key)

    def rename(self, s, ident, name) -> bool:
        return False

    def remove(self, s, ident) -> bool:
        return False

    def used(self, s) -> str:
        return ""

    def used_said(self, s, on: bool) -> str:
        """What is said when the one used changes (its dot), with its switch on or off."""
        return ""

    def use(self, s, ident) -> None:
        pass

    def add(self, s, how: str, geom=None, name: str = "") -> str:
        """A new row from one of `adds` (geom: a local outline the app worked out, when the choice needs one).
        Returns its id."""
        raise KeyError(how)

    def action(self, s, ident, action) -> str:
        """One of its buttons. Returns what to say."""
        raise KeyError(action)

    def move(self, s, ident, step: int) -> bool:
        """A row up (-1) or down (+1), for a list whose `moves` is True. Returns whether it moved."""
        return False

    def check(self, s, ident, on: bool) -> str:
        """A row's checkbox ticked or cleared, for a list whose `checks` is True. Returns what to say."""
        return ""


@register
class Plans(KeptList):
    key = "plans"
    one_at_a_time = True
    adds = ("plan_draw", "plan_work_area", "plan_selected")
    fields = FIELDS["Plan"]

    def items(self, s):
        from . import plans

        if s.project is None:
            return []
        used = plans.active_id(s.project)
        return [Item(p["id"], p["name"], p["id"] == used, f"{p['elevation']:,.1f}", "plan", renamable=True,
                     error="" if p["geom"] is not None else "This outline couldn't be read: make it again")
                for p in plans.plans(s.project)]  # fmt: skip

    def values(self, s, ident):
        from . import plans

        p = plans.plan(s.project, ident)
        return None if p is None else {"Elevation": p["elevation"], "Depth": p["depth"], "Ghost": p["ghost"],
                                       "GhostOpacity": p["ghost_opacity"]}  # fmt: skip

    def lines(self, s, ident):
        from . import plans

        return plans.said(s.project, plans.plan(s.project, ident))

    def buttons(self, s, ident):
        return ("plan_camera",)

    def set_option(self, s, ident, key, value):
        from . import plans

        plans.set_value(s.project, ident, key, value)

    def rename(self, s, ident, name):
        from . import plans

        return plans.rename(s.project, ident, name)

    def remove(self, s, ident):
        from . import plans

        return plans.remove(s.project, ident)

    def used(self, s):
        from . import plans

        return plans.active_id(s.project) if s.project is not None else ""

    def use(self, s, ident):
        from . import plans

        plans.use(s.project, ident)

    def used_said(self, s, on):
        from . import plans

        p = plans.active(s.project)
        if p is None:
            return "No plan in use"
        return f"{p['name']}: " + " ".join(plans.said(s.project, p)) + ("" if on else " (Plans is switched off)")

    def add(self, s, how, geom=None, name=""):
        from . import plans, workarea
        from .sampling import GradeSampler

        if how == "plan_work_area":
            geom = workarea.outline(s.project)
            if geom is None:
                raise ValueError("No work area in use: pick one in Work Area first")
            name = name or "From the work area"
        elif geom is None:
            raise ValueError("Draw the plan's outline, or select a shape, first")
        return plans.add(s.project, geom, name, ground=GradeSampler(s.project, s.sid))


@register
class WorkAreas(KeptList):
    key = "work_areas"
    one_at_a_time = True
    adds = ("work_area_set_new", "work_area_draw", "work_area_property")

    def items(self, s):
        return s.workareas.work_area_items()

    def options(self, s, ident):
        return None

    def rename(self, s, ident, name):
        return s.workareas.rename_work_area(ident, name)

    def remove(self, s, ident):
        return s.workareas.remove_work_area(ident)

    def used(self, s):
        return s.workareas.work_area_used()

    def use(self, s, ident):
        s.workareas.use_work_area(ident)

    def used_said(self, s, on):
        return s.workareas.work_area_said(on)

    def add(self, s, how, geom=None, name=""):
        if how == "work_area_property":
            return s.workareas.add_work_area_from_property()
        if geom is None:
            raise ValueError("Draw the work area's outline, or select a shape, first")
        return s.workareas.add_work_area(geom, name)


@register
class Sections(KeptList):
    """Sections (0.26; on the standard list 0.74.0): its rows, options, rename and bin are the standard ones; each
    app's own (its line drawn, the cut, the camera, the drawing and QGIS's Elevation Profile) is that app's
    exception, the dot the one cutting."""

    key = "sections"
    one_at_a_time = True
    use_writes = False
    eyes = True
    adds = ("section_new_middle", "section_new_draw", "section_new_selected")

    def items(self, s):
        return s.sections.section_items()

    def options(self, s, ident):
        return s.sections.section_options(ident)

    def set_option(self, s, ident, key, value):
        s.sections.set_section_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.sections.rename_section(ident, name)

    def remove(self, s, ident):
        s.sections.remove_section(ident)
        return True

    def used(self, s):
        return str(getattr(getattr(s, "sections", None), "section_cutting", "") or "")

    def use(self, s, ident):
        s.sections.section_cutting = str(ident or "")

    def add(self, s, how, geom=None, name=""):
        if how == "section_new_middle":
            return s.sections.add_middle_section(name or None)
        if geom is None:
            raise ValueError("Draw the section's line, or select a line, first")
        import numpy as np

        pts = np.asarray(geom.coords if hasattr(geom, "coords") else geom, float)[:, :2]
        return s.sections.add_section(pts, None, name or None)


__all__ = ["KeptList", "REGISTRY", "get", "register", "TIPS"]


@register
class Ponds(KeptList):
    """Water (0.95.0, Fen 261218): ponds, filled by the design storm or to a level; Work out the water, Run SWMM."""

    key = "ponds"
    adds = ("pond_draw", "pond_selected")
    fields = FIELDS["Pond"]
    eyes = True  # (0.97.0, Fen 261219: "each 'type' of water needs to have an eye like the standard list")

    def items(self, s):
        from . import water

        if s.project is None:
            return []
        out = []  # (0.97.0: the whole site is Water from's other choice, no longer a row)
        for p in water.ponds(s.project, s.sid):  # (0.105.24: this design state's)
            w = s.water.water_of(p["id"])
            if w is not None and w.table:
                note = f"{w.level + s.project.origin[2]:,.1f}"
            else:
                note = "—"
            out.append(
                Item(
                    p["id"],
                    p["name"],
                    None,
                    note,
                    "pond",
                    renamable=True,
                    error="" if p["geom"] is not None else "This outline couldn't be read: draw it again",
                )
            )
        return out

    def values(self, s, ident):
        from . import water

        p = water.pond(s.project, ident, s.sid)
        if p is None:
            return None
        w = s.water.water_of(ident)
        level = p["level"]
        if level is None and w is not None and w.table:
            level = w.level + s.project.origin[2]
        invert = p["invert"]
        if invert is None and w is not None and w.table:
            invert = w.spill + s.project.origin[2]
        return {
            "WaterBy": p["by"],
            "WaterLevel": level,
            "Outlet": p["outlet"],
            "OutletInvert": invert,
            "OutletSize": p["size"],
            "StormType": water.storm_type(s.project),
        }

    def lines(self, s, ident):
        from . import swmm, water

        u = unit_text(s.project)
        w = s.water.water_of(ident)
        out = water.said(s.project, w, s.water.water_storm(), u)
        out += swmm.said(s.water.swmm_of(ident))
        if w is not None and w.table:
            out.append("Its storage, level by level (to its spill point):")
            out += ["  " + t for t in water.table_lines(s.project, w, u)]
        flows = [f for f in s.water.water_flows() if f.source == ident]
        out += [f"Its water goes {f.ends}" for f in flows]
        return out

    def buttons(self, s, ident):
        return ("water_work_out", "water_swmm")

    def set_option(self, s, ident, key, value):
        from . import water

        if key == "StormType":
            water.set_storm_type(s.project, value)
        else:
            water.set_value(s.project, ident, key, value, s.sid)

    def rename(self, s, ident, name):
        from . import water

        return water.rename(s.project, ident, name)

    def remove(self, s, ident):
        from . import water

        done = water.remove(s.project, ident, s.sid)
        if done:  # (0.97.0, Fen 261219: "When I try to use the can to delete one ... it doesnt delete": its water,
            # worked out before, stayed drawn)
            w = s.water.water_result()
            if w is not None:
                w.ponds = [p for p in w.ponds if p.id != str(ident)]
                w.flows = [f for f in w.flows if f.source != str(ident)]
            s.water._water_drawn = None
        return done

    def add(self, s, how, geom=None, name=""):
        from . import water

        if geom is None:
            raise ValueError("Draw round the pond, or select its outline, first")
        return water.add(s.project, geom, name, s.sid)

    def action(self, s, ident, action):
        if action == "water_site":
            return s.water.work_out_site_water()
        if action == "water_work_out":
            return s.water.work_out_water()
        if action == "water_swmm":
            return s.water.run_swmm()
        raise KeyError(action)


@register
class Seasons(KeptList):
    """Bio › Seasons (0.95.0, Fen 261218): fixed rows: Snow (its settings, Get winter weather; the + adds a pile
    area)."""

    key = "seasons"
    renamable = False
    adds = ("snow_pile_draw", "snow_pile_selected")
    fields = FIELDS["Snow"]

    def items(self, s):
        from . import snow, textures

        if s.project is None:
            return []
        on = snow.settings(s.project)["On"]
        t = textures.terrain(s.project)
        return [Item("snow", "Snow", None, "on" if on else "off", "snow"),
                Item("ground", "The ground through the year", None, "on" if t == textures.BY_SEASON else "off",
                     "ground")]  # fmt: skip

    def options(self, s, ident):
        if ident != "ground":
            return super().options(s, ident)
        from . import textures

        v = OptionsView(length=unit_text(s.project))
        st = textures.season_settings(s.project)
        import dataclasses

        v.fields = []
        for f in FIELDS["SeasonGround"]:
            val = st.get(f.key)
            if f.type == "choice" and val not in [c for c, _l in f.choices]:  # (0.96.0: an own material, by name)
                f = dataclasses.replace(f, choices=(*f.choices, (val, textures.ref_label(val))))
            v.fields.append((f, val))
        on = textures.terrain(s.project) == textures.BY_SEASON
        v.lines = [("The terrain follows these (Terrain › Texture: By the season)" if on else
                    "Used when Terrain › Texture is By the season (Blender)"),
                   "Ridge's looks blend into the next over the two weeks before its day; a material of your own "
                   "switches on its day. Snow lies over them all when Show snow is on"]  # fmt: skip
        return v

    def values(self, s, ident):
        from . import snow

        if ident != "snow":
            return None
        st = snow.settings(s.project)
        return {k: st[k] for k in ("On", "Source", "FirstSnow", "Melt", "PeakDepth", "PileWhere", "PileHeight",
                                   "WindFrom", "PlantsFrom", "PlantsRidge")}  # fmt: skip

    def lines(self, s, ident):
        from . import snow

        # (0.96.0: what the view worked out; the panel never works it out itself: Fen's log, 0.3 s each redraw)
        out = snow.lines(s.project, s.water.snow_known())
        n = len(snow.settings(s.project)["PileAreas"])
        if n:
            out.append(f"{n} pile area{'s' if n != 1 else ''} drawn")
        return out

    def buttons(self, s, ident):
        return ("snow_fetch", "snow_piles_clear") if ident == "snow" else ()

    def set_option(self, s, ident, key, value):
        from . import snow, textures

        if ident == "ground":
            textures.set_season(s.project, key, value)
            return
        snow.set_setting(s.project, key, value)
        s.water.forget_snow()

    def add(self, s, how, geom=None, name=""):
        from . import snow

        if geom is None:
            raise ValueError("Draw the pile area, or select its outline, first")
        snow.add_pile_area(s.project, geom)
        snow.set_setting(s.project, "PileWhere", "areas")
        s.water.forget_snow()
        return "snow"

    def action(self, s, ident, action):
        from . import snow

        if action == "snow_fetch":
            said = snow.get_winter_weather(s.project)
        elif action == "snow_piles_clear":
            snow.clear_pile_areas(s.project)
            snow.set_setting(s.project, "PileWhere", "beside")
            said = "Pile areas taken away: the cleared snow is piled beside each hardscape"
        else:
            raise KeyError(action)
        s.ifc_dirty = True
        s.water.forget_snow()
        return said


@register
class Textures(KeptList):
    """Lib › Textures (0.95.0, Fen 261218): Ridge's catalogue of photo-real textures; each row's Download, and where
    it is used."""

    key = "textures"
    renamable = False

    def items(self, s):
        from . import textures

        if s.project is None:
            return []
        out = []
        for e in textures.CATALOGUE:
            have = textures.maps(e.key) is not None
            out.append(Item(e.key, e.label, None, "yes" if have else "—", "texture"))
        return out

    def lines(self, s, ident):
        from . import textures

        e = textures.entry(ident)
        m = textures.maps(ident)
        where = {"ground": "the terrain and planting areas", "hardscape": "hardscape", "snow": "the snow"}[e.kind]
        out = [f"From {'Poly Haven' if e.source == 'polyhaven' else 'ambientCG'}: {e.ident} (CC0: free to use, no "
               f"credit needed)", f"For {where}"]  # fmt: skip
        if m is None:
            out.append(
                f"Not downloaded yet: Download it, or it comes the first time it is used ({textures.folder()})"
            )
        else:
            out.append(f"In {textures.path_of(ident)}: {m['size_m']:.1f} m across, its maps "
                       + ", ".join(k for k in textures.MAPS if k in m))  # fmt: skip
        if ident in textures.used(s.project):
            out.append("This project uses it")
        return out

    def buttons(self, s, ident):
        return ("texture_fetch", "texture_fetch_used")

    def action(self, s, ident, action):
        from . import textures

        if action == "texture_fetch":
            textures.fetch(ident)
            return f"{textures.entry(ident).label}: downloaded into {textures.folder()}"
        if action == "texture_fetch_used":
            keys = textures.used(s.project)
            for k in keys:
                textures.fetch(k)
            return f"{len(keys)} texture{'s' if len(keys) != 1 else ''} in the library" if keys else (
                "This project uses no texture yet")  # fmt: skip
        raise KeyError(action)


@register
class WindStudies(KeptList):
    """Wind (0.103.0, Fen 261220: "a Wind carrot menu under water"): studies of the site's wind, each a season, run
    by OpenFOAM; their results drawn as a heat map (each row's eye). The station and its record are every study's."""

    key = "wind_studies"
    adds = ("wind_summer", "wind_winter", "wind_year")
    fields = FIELDS["WindStudy"]
    eyes = True

    def items(self, s):
        from . import wind, windstudy

        if s.project is None:
            return []
        seasons = {k: label for k, label, _m in wind.SEASONS}
        out = []
        for r in windstudy.studies(s.project):
            done = windstudy.result(s.project, r["id"]) is not None
            it = Item(r["id"], r.get("Name") or "Wind", None, seasons.get(r.get("Season"), ""), "wind",
                      renamable=True)  # fmt: skip
            it.note = "run" if done else "not run yet"
            out.append(it)
        return out

    def options(self, s, ident):
        v = super().options(s, ident)
        if v is None:
            return None
        from dataclasses import replace

        found = list(s.wind.found) if hasattr(s, "wind") else []
        cur = s.wind.settings()["Station"]
        choices = [(st.id, f"{st.name} ({st.km:.0f} km)") for st in found]
        if cur and cur not in [c[0] for c in choices]:
            choices.insert(0, (cur, s.wind.settings()["StationName"] or cur))
        if not choices:
            choices = [("", "(Find stations nearby first)")]
        v.fields = [(replace(f, choices=tuple(choices)) if f.key == "Station" else f, val) for f, val in v.fields]
        return v

    def values(self, s, ident):
        from . import windstudy

        r = windstudy.study(s.project, ident)
        if r is None:
            return None
        w = s.wind.settings()
        return {"Show": r.get("Show") or "speed", "Season": r.get("Season"), "Detail": r.get("Detail"),
                "HeightFt": float(r.get("HeightFt") or 4.0), "Directions": r.get("Directions") or "",
                "Station": w["Station"], "FirstYear": w["FirstYear"], "LastYear": w["LastYear"],
                "Roughness": w["Roughness"]}  # fmt: skip

    def lines(self, s, ident):
        return s.wind.lines(ident)

    def buttons(self, s, ident):
        return ("wind_find", "wind_read", "wind_run")

    def set_option(self, s, ident, key, value):
        s.wind.set(ident, key, value)

    def rename(self, s, ident, name):
        from . import windstudy

        if not str(name).strip():
            return False
        windstudy.set_study(s.project, ident, "Name", str(name).strip())
        return True

    def remove(self, s, ident):
        from . import windstudy

        return windstudy.remove_study(s.project, ident)

    def add(self, s, how, geom=None, name=""):
        from . import windstudy

        return windstudy.add_study(s.project, how.split("_", 1)[1], name)

    def action(self, s, ident, action):
        if action == "wind_find":
            return s.wind.find_stations()
        if action == "wind_read":
            return s.wind.read_record()
        if action == "wind_run":
            return s.wind.run(ident)
        raise KeyError(action)


@register
class Vehicles(KeptList):
    """Lib › Vehicles (0.105.29, Fen 261222): the vehicles Alignments are checked for. Ridge's two (a passenger
    car, a fire apparatus) are there from the start; + adds one to change; the bin takes one off (the Alignments
    that had it have none)."""

    key = "vehicles"
    adds = ("vehicle_new",)

    def items(self, s):
        from . import vehicles
        from .panel import Item

        return [Item(v["id"], v["name"]) for v in vehicles.vehicles(s.project)]

    def options(self, s, ident):
        from . import panel

        return panel.vehicle_options(s.project, ident)

    def set_option(self, s, ident, key, value):
        from . import vehicles

        vehicles.set_value(s.project, ident, key, value)
        s.ifc_dirty = True

    def rename(self, s, ident, name):
        from . import vehicles

        changed = vehicles.rename(s.project, ident, name)
        s.ifc_dirty = s.ifc_dirty or changed
        return changed

    def remove(self, s, ident):
        from . import vehicles

        said = vehicles.remove(s.project, ident)
        s.ifc_dirty = True
        return said

    def add(self, s, how, geom=None, name=""):
        from . import vehicles

        if how not in self.adds:
            raise KeyError(how)
        ident = vehicles.add(s.project, name)
        s.ifc_dirty = True
        return ident


@register
class Clearings(KeptList):
    """Clearing (0.31, Fen 261205; the standard list 0.105.9, the outside review's R4): areas whose plants are taken
    out from a phase on, and Solar Clearing's trees cut for the sun (0.93.0). Its + takes an outline each app draws
    or picks (Blender: ridge.add_clearing; QGIS: the selected polygon)."""

    key = "clearing"
    eyes = True  # (0.105.17, Fen 261222: "their eye on and off independently, like terrain operations")
    moves = True  # (0.105.17: "the clearing list order should matter ... up and down arrows")
    checks = True  # (0.105.18, Fen 261222: "Switch as checkbox in the row, please tackle this too")
    # (0.105.15: drawn on the map, or over what is selected; 0.105.23: from the faces selected in Blender, a roof's)
    # (0.105.28, experimental: one for each hardscape, following it)
    adds = ("clearing_draw", "clearing_outline", "clearing_from_faces", "clearing_hardscape")

    def items(self, s):
        return s.clearings.clearing_items()

    def options(self, s, ident):
        return s.clearings.clearing_options(ident)

    def set_option(self, s, ident, key, value):
        return s.clearings.set_clearing_option(ident, key, value)  # (its new id, when it was copied into a state)

    def rename(self, s, ident, name):
        return s.clearings.rename_clearing(ident, name)

    def remove(self, s, ident):
        s.clearings.remove_clearing(ident)
        return True

    def move(self, s, ident, step):
        return s.clearings.move_clearing(ident, step)

    def check(self, s, ident, on):
        s.clearings.set_clearing_option(ident, "SwitchedOn", bool(on))
        return "Switched " + ("on" if on else "off") + ": Refresh to clear"

    def add(self, s, how, geom=None, name=""):
        if how not in self.adds:
            raise KeyError(how)
        if how == "clearing_hardscape":  # (0.105.28, experimental)
            from . import clearing

            made = s.clearings.add_over_hardscape()
            if not made:
                raise clearing.ClearingError("Every hardscape of this iteration has its clearing already (or "
                                             "there is no hardscape yet)")  # fmt: skip
            return made[0]
        if how == "clearing_from_faces":
            # 0.105.23 (Fen 261222: "To do the face of a building, would I just select the face in blender?"): a
            # solar clearing on the faces selected, in one step (before: a clearing drawn, made Solar, Placed set,
            # then Use selected faces)
            import shapely

            from . import clearing

            got = s.selected_faces()
            if not got or not got[0]:
                raise clearing.ClearingError(
                    "No faces selected: in Blender, select one or more faces of a roof (in Edit Mode, or with its "
                    "faces selected), then + › From selected faces. QGIS has no faces to pick: do this in Blender"
                )
            faces, building = got
            rings = [shapely.Polygon([(x, y) for x, y, _z in f]).buffer(0) for f in faces if len(f) >= 3]
            shape = shapely.union_all([r for r in rings if not r.is_empty]).convex_hull
            if shape.is_empty or shape.area <= 0:
                raise clearing.ClearingError("The faces selected are seen edge on from above: pick faces that face "
                                             "the sky")  # fmt: skip
            guid = s.clearings.add_clearing(shape, name or "Roof")
            s.clearings.set_clearing_option(guid, "Kind", clearing.KIND_SOLAR)
            s.clearings.use_faces(guid, faces, building)
            return guid
        if geom is None:
            raise ValueError("A clearing takes an outline: draw one, or select a polygon first")
        return s.clearings.add_clearing(geom, name)

    def action(self, s, ident, action):
        from . import panel

        if action == "solar_work_out":
            return s.clearings.work_out_solar(ident)
        if action == "solar_weather":  # (0.105.43: the site's weather, for a clearing measured by energy)
            return s.clearings.fetch_weather(ident)
        if action.startswith("solar_cut:"):
            on = s.clearings.solar_cut(ident, panel.solar_cut_key(action))
            return "Cut from its phase on" if on else "Kept"
        if action.startswith("clear_keep:"):  # (0.105.15: a plant an Area clearing keeps, or cuts after all)
            return "Kept" if s.clearings.keep_plant(ident, action[len("clear_keep:") :]) else "Cut from its phase on"
        if action == "habitat_effect":
            s.habitat.clearing_habitat_effect(ident)
            return "Its effect on the habitat pattern, worked out"
        if action == "clearing_faces":  # (0.105.22: a roof's faces, selected in Blender, as the clearing)
            from .clearing import ClearingError

            got = s.selected_faces()
            if not got or not got[0]:
                raise ClearingError(
                    "No faces selected: in Blender, select one or more faces of a roof (in Edit Mode, or with its "
                    "faces selected), then Use selected faces. QGIS has no faces to pick: do this in Blender"
                )
            faces, building = got
            s.clearings.use_faces(ident, faces, building)
            return f"Taken from {len(faces)} face{'s' if len(faces) != 1 else ''}" + (
                ": its building is not counted as its shade" if building else ""
            )
        raise KeyError(action)


@register
class Spots(KeptList):
    """Labels › Spot elevations (0.45, Fen 261210; the standard list 0.105.10): free, or tied to an operation's
    vertex or station. Its + is each app's own (a click on the map or the terrain, the 3D cursor, the vertex or
    station selected): `add` takes the place as geom (a point, local) or, in name's place, nothing."""

    key = "spots"
    adds = ("spot_click", "spot_on_selected")

    def items(self, s):
        return s.spots.spot_items()

    def options(self, s, ident):
        return s.spots.spot_options(ident)

    def set_option(self, s, ident, key, value):
        s.spots.set_spot_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.spots.rename_spot(ident, name)

    def remove(self, s, ident):
        s.spots.remove_spot(ident)
        return True

    def add(self, s, how, geom=None, name=""):
        if how == "spot_click":
            if geom is None:
                raise ValueError("A spot elevation takes a place: click one")
            return s.spots.add_spot(xy=(float(geom.x), float(geom.y)), name=name)
        if how == "spot_on_selected":  # (geom: (operation's GlobalId, its vertex or station))
            op, at = geom
            return s.spots.add_spot(op=op, at=at, name=name)
        raise KeyError(how)


class _Notes(KeptList):
    """Views › Dimensions and Leaders (0.105.36, Fen 261223): each a list of its own. Its + is each app's own
    (clicks on the map or the terrain): `add` takes the clicked points as geom, [(x, y), ...] local, or a dict
    {"points": [...], "tol": how near a click snaps}."""

    kind = ""

    def items(self, s):
        return s.annotations.items(self.kind)

    def options(self, s, ident):
        return s.annotations.options(ident)

    def set_option(self, s, ident, key, value):
        s.annotations.set_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.annotations.rename(ident, name)

    def remove(self, s, ident):
        s.annotations.remove(ident)
        return True

    def action(self, s, ident, action):
        return s.annotations.action(ident, action)

    @staticmethod
    def _clicks(geom):
        if geom is None:
            raise ValueError("Click its points on the map or the terrain")
        if isinstance(geom, dict):
            return list(geom.get("points") or ()), geom.get("tol")
        return list(geom), None


@register
class Dimensions(_Notes):
    key = "dimensions"
    kind = "dimension"
    adds = ("dimension_click",)

    def add(self, s, how, geom=None, name=""):
        if how != "dimension_click":
            raise KeyError(how)
        pts, tol = self._clicks(geom)
        return s.annotations.add_dimension(pts, tol, name=name)


@register
class Leaders(_Notes):
    key = "leaders"
    kind = "leader"
    adds = ("leader_click",)

    def add(self, s, how, geom=None, name=""):
        if how != "leader_click":
            raise KeyError(how)
        pts, tol = self._clicks(geom)
        return s.annotations.add_leader(pts, tol, name=name)


@register
class Habitat(KeptList):
    """Habitat Pattern (0.47; the standard list 0.105.10): Settings and summary, the woodland patches, the vernal
    pools; worked out on asking (its button). Nothing is added, renamed or removed: its rows are what was found."""

    key = "habitat"
    renamable = False

    def items(self, s):
        return s.habitat.habitat_items()

    def options(self, s, ident):
        return s.habitat.habitat_options(ident)

    def set_option(self, s, ident, key, value):
        s.habitat.set_habitat_option(ident, key, value)

    def action(self, s, ident, action):
        if action == "habitat_work_out":
            s.habitat.work_out_habitat()
            return "Habitat pattern worked out for the iteration shown"
        raise KeyError(action)


@register
class Materials(KeptList):
    """Lib › Materials (0.44, Fen 261210; the standard list 0.105.11): what assemblies' layers are made of, the
    project's and the office library's. Its + copies the one selected (geom: its name, or nothing for a plain new
    one). The bin says what it did (`remove` returns the words), or why it couldn't (ValueError: still used by
    layers; Ridge's own as it is)."""

    key = "materials"
    adds = ("material_add",)

    def items(self, s):
        return s.assemblies.material_items()

    def options(self, s, ident):
        return s.assemblies.material_options(ident)

    def set_option(self, s, ident, key, value):
        s.assemblies.set_material_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.assemblies.rename_material(ident, name)

    def remove(self, s, ident):
        return s.assemblies.remove_material(ident)

    def add(self, s, how, geom=None, name=""):
        if how != "material_add":
            raise KeyError(how)
        like = str(geom or "")
        return s.assemblies.add_material(like if like in [it.id for it in self.items(s)] else "")

    def action(self, s, ident, action):
        if action in ("material_push", "material_pull"):
            return s.assemblies.material_action(ident, action)
        raise KeyError(action)


@register
class Soils(KeptList):
    """Soils (0.27, Fen 261204; the standard list 0.105.11): the soil survey's units over the site, and the test pits
    dug on it; each with its eye. Its + is a test pit at a place each app asks for (a click, the selected point, the
    3D cursor): `add` takes the place as geom (a point, or an (x, y) pair, local). A unit is not renamed (the
    survey's); the bin says what it removed."""

    key = "soils"
    eyes = True
    adds = ("soil_pit_click", "soil_pit_selected")

    def items(self, s):
        return s.soils.soil_items()

    def options(self, s, ident):
        return s.soils.soil_options(ident)

    def set_option(self, s, ident, key, value):
        s.soils.set_soil_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.soils.rename_soil(ident, name)

    def remove(self, s, ident):
        return s.soils.remove_soil(ident)

    def add(self, s, how, geom=None, name=""):
        if how not in self.adds:
            raise KeyError(how)
        if geom is None:
            raise ValueError("A test pit takes a place: click one, or select a point first")
        x, y = (geom.x, geom.y) if hasattr(geom, "x") else geom
        return s.soils.add_test_pit(float(x), float(y), name or None)


@register
class Buildings(KeptList):
    """Structures (0.33, Fen 261206; the standard list 0.105.11): every building, whatever made it (Ridge Points,
    an architect's linked IFC, drawn here); each with its eye, kept in the IFC. Its + makes an empty one, or links
    an architect's IFC (geom: the file's path). The bin takes it out with its parts and says so."""

    key = "buildings"
    eyes = True
    adds = ("building_new", "link_model")

    def items(self, s):
        return s.structures.building_items()

    def options(self, s, ident):
        return s.structures.building_options(ident)

    def set_option(self, s, ident, key, value):
        s.structures.set_building_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.structures.rename_building(ident, name)

    def remove(self, s, ident):
        s.structures.remove_building(ident)
        return ("Building removed from the project, with its parts (one from Ridge Points comes back when buildings "
                "are brought in again)")  # fmt: skip

    def add(self, s, how, geom=None, name=""):
        if how == "building_new":
            return s.structures.new_building(name)
        if how == "link_model":
            if not geom:
                raise ValueError("Linking a building takes the architect's IFC file: choose one")
            return s.structures.link_model(str(geom), name)
        raise KeyError(how)

    def action(self, s, ident, action):
        if action == "linked_centre":
            return s.structures.linked_to_property_centre(ident)
        raise KeyError(action)


@register
class Analyses(KeptList):
    """Terrain Analysis (cut and fill per elevation band over an area; the standard list 0.105.12): each with its
    eye (the app's: its layers or collection) and, once run, how many bands. Its + takes the area each app asks for
    (a layer's feature, a rectangle drawn, an object picked): geom is the area, or (area, baseline), local."""

    key = "analyses"
    eyes = True
    adds = ("analysis_from_layer", "analysis_draw")

    def items(self, s):
        out = s.analyses.analysis_items()
        for it in out:
            res = s.analyses.analysis_result(it.id)
            it.info = f"{len(res.bands)} bands" if res is not None else ""
        return out

    def options(self, s, ident):
        return s.analyses.analysis_options(ident)

    def set_option(self, s, ident, key, value):
        s.analyses.set_analysis_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.analyses.rename_analysis(ident, name)

    def remove(self, s, ident):
        s.analyses.remove_analysis(ident)
        return True

    def add(self, s, how, geom=None, name=""):
        if how not in self.adds:
            raise KeyError(how)
        area, baseline = geom if isinstance(geom, tuple) else (geom, None)
        if area is None:
            raise ValueError("An analysis takes an area: choose or draw one")
        return s.analyses.add_analysis(name or "Analysis", area, baseline)


@register
class SlopeBreaks(KeptList):
    """Slope Analysis's classes (0.18.7, Fen 261201; the standard list 0.105.12): each break and its color, with its
    eye (its color, or see-through). A row is its place in the order, so a break changed can move it: `set_option`
    returns the row's new id. Not renamed; the last class can't go (ValueError)."""

    key = "slope_breaks"
    eyes = True
    renamable = False
    adds = ("slope_break_add",)

    def items(self, s):
        return s.slope.slope_items()

    def options(self, s, ident):
        return s.slope.slope_options(ident)

    def set_option(self, s, ident, key, value):
        return s.slope.set_slope_break(ident, key, value)

    def remove(self, s, ident):
        s.slope.remove_slope_break(ident)
        return True

    def add(self, s, how, geom=None, name=""):
        if how != "slope_break_add":
            raise KeyError(how)
        return s.slope.add_slope_break()


@register
class Cad(KeptList):
    """Linked CAD drawings (0.19, Fen 261201; the standard list 0.105.12): each read from its DWG, never changed,
    with its eye. Its + links a drawing (geom: the file's path). Not renamed (the drawing's name); the bin unlinks
    it and says the drawing itself is untouched."""

    key = "cad"
    eyes = True
    renamable = False
    adds = ("cad_link",)

    def items(self, s):
        return s.cad.cad_items()

    def options(self, s, ident):
        return s.cad.cad_options(ident)

    def set_option(self, s, ident, key, value):
        s.cad.set_cad_option(ident, key, value)

    def remove(self, s, ident):
        s.cad.remove_cad(ident)
        return "Drawing unlinked (the drawing itself is untouched; unsaved until you Save)"

    def add(self, s, how, geom=None, name=""):
        if how != "cad_link":
            raise KeyError(how)
        if not geom:
            raise ValueError("Linking a drawing takes its file: choose a DWG")
        return s.cad.link_cad(str(geom))

    def action(self, s, ident, action):
        if action == "cad_reread":
            return s.cad.reread_cad(ident)
        raise KeyError(action)


@register
class XSections(KeptList):
    """Lib › Cross-sections (0.34, Fen 261207; the standard list 0.105.13): the project's cross-sections and the
    office library's. A row is its name, so a rename (and `set_option` of its name) gives the row's new id. Its +
    copies the one picked (geom: its name) or makes a plain one. The bin says whether anything used it; an office
    row, a preset or a name taken is said (ValueError)."""

    key = "xsections"
    adds = ("xsection_add",)

    def items(self, s):
        return s.xsections.xsection_items()

    def options(self, s, ident):
        return s.xsections.xsection_options(ident)

    def set_option(self, s, ident, key, value):
        return s.xsections.set_xsection_option(ident, key, value)

    def rename(self, s, ident, name):
        return s.xsections.set_xsection_option(ident, "name", name) != ident

    def remove(self, s, ident):
        n = s.xsections.remove_xsection(ident)
        return f"Cross-section “{ident}” deleted" + (": Refresh to regrade" if n else "")

    def add(self, s, how, geom=None, name=""):
        if how != "xsection_add":
            raise KeyError(how)
        return s.xsections.add_xsection(str(geom) if geom else None)

    def action(self, s, ident, action):
        if str(action).startswith("xsection_"):
            return s.xsections.xsection_action(ident, action)
        raise KeyError(action)


@register
class DrawOrder(KeptList):
    """Interface › Draw order (0.105.26; the standard list 0.105.48, Fen 261224: "Seems like this draw order panel
    should just be a standard list too"): the major kinds of element, the top of the list drawn over what is below
    it. Its rows are Ridge's own: moved with the arrows, never added, renamed or removed."""

    key = "draw_order"
    moves = True
    renamable = False

    def items(self, s):
        from . import draworder

        if s.project is None:
            return []
        return [Item(k, label, kind="draw_order") for k, label in draworder.rows(s.project)]

    def options(self, s, ident):
        from . import draworder

        if s.project is None or ident not in draworder.LABELS:
            return None
        v = OptionsView(length=unit_text(s.project))
        v.lines = [draworder.said(s.project, ident)]
        return v

    def remove(self, s, ident):
        raise ValueError("The draw order's rows are Ridge's own: move one with the arrows")

    def move(self, s, ident, step):
        """Up the list (-1) is drawn over one more kind."""
        return s.move_draw_order(ident, step < 0)
