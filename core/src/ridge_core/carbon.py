"""Carbon (0.28, Fen 261205): what the design's materials cost in greenhouse gas, from the volumes
Ridge already knows: every hardscape and every treated ground is layers of named materials with a
thickness over an area.

A material's **factor** is what making it emits, in kg CO2e a kg (low, typical, high), with its
density (kg a cubic meter) to get from a volume to a weight, and, for wood, what it holds stored
(kg CO2e a cubic meter, negative: held out of the air). Carbon of a layer = volume × density ×
factor. This is the making of the material ("embodied carbon, cradle to gate"): not hauling it,
not laying it, not replacing it, and not what plants and soil take up over the years.

The factors here are from the **Carbon Conscience Dataset by Sasaki** (the workbook "Carbon Data
Set Landscape, Version 3, 2024", its Table 1c: landscape materials; licensed Creative Commons
Attribution-NonCommercial 4.0), copied from the workbook Fen sent on 5 Dec 2026 and matched by hand
to Ridge's material names (`SOURCE_ROW` says which of its rows each is, by its material number).
This is a trial, to show Sasaki how RDG would use it. Moving earth has a figure too (its rows 44:
equipment fuel a cubic meter moved), used for the grading's cut and fill.

A project can set its own factors (`Ridge_Project.CarbonFactors`, a JSON of the same shape), which
come before these."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .pset_cache import cached_pset

SOURCE = "Carbon Conscience Dataset by Sasaki (Version 3, 2024, Table 1c)"
LEVELS = (("low", "Low"), ("typical", "Typical"), ("high", "High"))

# Carbon Conscience's own rows: its material number -> (its name; low, typical (its median), high in
# kg CO2e/kg; density kg/m3; carbon stored kg CO2e/m3 or None)
ROWS = {
    "5.01": ("Concrete (1:2:4, type 1 or 2) (Typical - no SCM)", 0.179, 0.236, 0.324, 2226.21, None),
    "12.01": ("Asphaltic Concrete (HMA)", 0.0626, 0.08, 0.091, 1611.46, None),
    "6.01": ("Precast Concrete (Assume only type 1/ 2 cement) (Typical)", 0.22, 0.28, 0.4, 2449.42, None),
    "9.01": ("Aggregate Base (Crushed) (Typical)", 0.008, 0.014, 0.038, 1530.89, None),
    "10.02": ("Gravel/Rip-Rap (crushed) (Typical)", 0.009, 0.025, 0.041, 1530.89, None),
    "7.01": ("Sand (Mined, screened)", 0.002, 0.013, 0.024, 1616.83, None),
    "8.01": ("Soil (Mined, screened, amended)", 0.004, 0.026, 0.048, 1616.83, None),
    "23.01": ("Milled softwood (typical)", 0.11, 0.14, 0.22, 450.0, -823.5),
    "16.02": ("Steel (World Average BOH & EAF)", 1.528, 1.91, 2.292, 7850.0, None),
    "40.01": ("Wood Mulch", 0.0832, 0.104, 0.125, 238.0, -43.554),
    "45.02": ("Decomposed Compost Amendment", 0.0431, 0.0697, 0.0963, 434.0, -19.8555),
    "34.01": ("Geotextile (polypropylene fabric)", 2.35, 4.875, 7.4, 900.0, None),
}
# Ridge's material -> the row it is counted as (None: the table has none for it)
SOURCE_ROW = {
    "Concrete": "5.01",
    "Asphalt": "12.01",
    "Pavers": "6.01",  # (precast concrete pavers; brick 1.02 and stone 2.02 are other rows)
    "Stone dust": "9.01",
    "Gravel": "10.02",
    "Gravel base": "9.01",
    "Bedding sand": "7.01",
    "Sand": "7.01",
    "Wood decking": "23.01",
    "Steel": "16.02",
    "Topsoil": "8.01",
    "Amended soil": "8.01",
    "Mulch": "40.01",
    "Wood chips": "40.01",
    "Compost": "45.02",
    "Landscape fabric": "34.01",
    # 0.32: existing buildings' walls and roofs from a scan. No row fits: a framed wall is mostly air (counting its
    # volume as milled softwood would be several times too much) and shingles are not paving asphalt
    "Wood frame": None,
    "Roofing": None,
    # 0.105.42: the standard assemblies' materials. Precast concrete units as pavers; timber as milled softwood;
    # stone and brick have rows of their own in the source table that are not carried here yet: not counted, said
    "Concrete block": "6.01",
    "Segmental block": "6.01",
    "Permeable pavers": "6.01",
    "Timber": "23.01",
    "Crushed stone": "9.01",
    "Open-graded base": "9.01",
    "Bluestone": None,
    "Granite": None,
    "Fieldstone": None,
    "Brick": None,
}
# Moving earth (its row 44.02, "Earthwork (assume balanced cut/fill) 1.0 CM"): kg CO2e a cubic metre
# moved, low (sandy soil, efficient machines), typical, high
EARTHWORK = (0.304, 6.232, 12.16)
EARTHWORK_SOURCE = f"Earthwork, row 44.02: {SOURCE}"


def earthwork_kg(project, cut, fill) -> dict:
    """{level: kg CO2e} of moving the grading's earth. cut, fill: project units cubed. The earth
    moved is the larger of the two (their figure is for a balanced job, where the cut is the fill:
    what is cut and placed is moved once, not counted twice)."""
    m3 = max(abs(float(cut)), abs(float(fill))) * project.length_unit.metres**3
    return {level: m3 * f for (level, _label), f in zip(LEVELS, EARTHWORK, strict=True)}


@dataclass
class Factor:
    material: str
    low: float
    typical: float
    high: float
    density: float  # kg a cubic metre
    stored: float | None = None  # kg CO2e a cubic metre held in it (negative), or None
    source: str = ""

    def per_m3(self, level="typical") -> float:
        """kg CO2e to make a cubic meter of it."""
        return float(getattr(self, level)) * self.density


def factor(project, material) -> Factor | None:
    """A material's factor: the project's own if it set one, else Carbon Conscience's; None when
    there is none (it is then left out of the sums, and said to be)."""
    own = {}
    if project is not None:
        raw = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("CarbonFactors")
        own = json.loads(raw) if raw else {}
    if material in own:
        o = own[material]
        return Factor(material, float(o["low"]), float(o["typical"]), float(o["high"]), float(o["density"]),
                      o.get("stored"), o.get("source") or "This project's own figure")  # fmt: skip
    row = SOURCE_ROW.get(material)
    if row is None:
        return None
    name, lo, mid, hi, density, stored = ROWS[row]
    return Factor(material, lo, mid, hi, density, stored, f"{name} (row {row}): {SOURCE}")


def set_factor(project, material, low, typical, high, density, stored=None, source="") -> None:
    """A project's own figure for a material (it comes before Carbon Conscience's)."""
    raw = (cached_pset(project.ifc_project, "Ridge_Project") or {}).get("CarbonFactors")
    own = json.loads(raw) if raw else {}
    own[material] = {"low": float(low), "typical": float(typical), "high": float(high), "density": float(density),
                     "stored": stored, "source": source}  # fmt: skip
    project.set_pset(project.ifc_project, "Ridge_Project", {"CarbonFactors": json.dumps(own, sort_keys=True)})


@dataclass
class Takeoff:
    """Materials by volume and what making them emits. Volumes in project units cubed."""

    name: str = ""
    area: float = 0.0  # project units squared (0 where it has no meaning: a whole project)
    volumes: dict = field(default_factory=dict)  # material -> volume
    kg: dict = field(default_factory=dict)  # level -> kg CO2e (materials with a factor)
    stored: float = 0.0  # kg CO2e held in its wood (negative)
    uncounted: dict = field(default_factory=dict)  # material -> volume with no factor

    def add_layers(self, project, layers, area) -> None:
        """Layers [(material, inches)] over an area (project units squared)."""
        ft = 0.3048 / project.length_unit.metres  # project units in a foot
        m3 = project.length_unit.metres**3  # cubic metres in a project unit cubed
        for material, inches in layers:
            vol = float(area) * float(inches) / 12.0 * ft
            self.volumes[material] = self.volumes.get(material, 0.0) + vol
            f = factor(project, material)
            if f is None:
                self.uncounted[material] = self.uncounted.get(material, 0.0) + vol
                continue
            for level, _label in LEVELS:
                self.kg[level] = self.kg.get(level, 0.0) + vol * m3 * f.per_m3(level)
            if f.stored:
                self.stored += vol * m3 * f.stored

    def add(self, other: Takeoff) -> None:
        for m, v in other.volumes.items():
            self.volumes[m] = self.volumes.get(m, 0.0) + v
        for m, v in other.uncounted.items():
            self.uncounted[m] = self.uncounted.get(m, 0.0) + v
        for k, v in other.kg.items():
            self.kg[k] = self.kg.get(k, 0.0) + v
        self.stored += other.stored

    @property
    def volume(self) -> float:
        return float(sum(self.volumes.values()))


def weight_text(kg: float) -> str:
    """kg CO2e in words: kilograms, or tonnes from a thousand."""
    if abs(kg) >= 1000.0:
        return f"{kg / 1000.0:,.1f} t CO2e"
    return f"{kg:,.0f} kg CO2e"


def said(project, t: Takeoff, level="typical", most: int = 4) -> list:
    """A takeoff in lines for a readout: its volume by material, then its carbon."""
    from .analysis import volume_units

    conv, unit = volume_units(project)
    out = []
    if not t.volumes:
        return out
    parts = [f"{m} {conv(v):,.1f}" for m, v in sorted(t.volumes.items(), key=lambda kv: -kv[1])[:most]]
    more = f" (+{len(t.volumes) - most} more)" if len(t.volumes) > most else ""
    out.append(f"{conv(t.volume):,.1f} {unit}: {', '.join(parts)}{more}")
    if t.kg:
        lo, hi = t.kg.get("low", 0.0), t.kg.get("high", 0.0)
        out.append(f"Carbon to make it: {weight_text(t.kg.get(level, 0.0))} ({weight_text(lo)} to {weight_text(hi)})")
    if t.stored:
        out.append(f"Carbon held in it: {weight_text(-t.stored)}")
    if t.uncounted:
        out.append(f"No carbon figure yet for: {', '.join(sorted(t.uncounted))}")
    return out


def of_element(project, sid, el, grade=None) -> Takeoff | None:
    """What one hardscape or one Planting Area is made of. None: not something built of layers."""
    from . import assemblies, hardscape, plantareas

    if el in hardscape.elements(project, sid):
        from .sampling import GradeSampler

        grade = grade or GradeSampler(project, sid)
        for item, outline in hardscape.footprints(project, sid, grade):
            if item == el:
                t = Takeoff(el.Name or hardscape.tag_of(el), float(outline.area))
                t.add_layers(project, assemblies.layers_of(project, el), outline.area)
                return t
        return None
    if el.is_a("IfcWall") and (cached_pset(el, "Ridge_RetainingWall") or {}).get("Linear"):  # (0.34)
        from . import retaining

        for w in _walls(project, sid, grade):
            if retaining.guid_of(w.key()) == el.GlobalId:
                t = Takeoff(w.name, w.face_area)
                t.add_layers(project, retaining_layers(project, w), w.face_area)
                return t
        return None
    if el in plantareas.elements(project, sid):
        ground = assemblies.of(el)
        if ground is None:
            return None
        poly = plantareas.outline(el)
        t = Takeoff(el.Name or "Planting Area", float(poly.area))
        t.add_layers(project, assemblies.layers(project, ground), poly.area)
        return t
    return None


def of_project(project, sid) -> Takeoff:
    """Everything built of layers in a state: its hardscape, its Planting Areas' ground, and the
    ground treated round plants."""
    from . import assemblies, hardscape, plantareas
    from .sampling import GradeSampler

    total = Takeoff("Project")
    grade = GradeSampler(project, sid)
    for el, outline in hardscape.footprints(project, sid, grade):
        total.add_layers(project, assemblies.layers_of(project, el), outline.area)
    for el in plantareas.elements(project, sid):
        ground = assemblies.of(el)
        if ground is not None:
            total.add_layers(project, assemblies.layers(project, ground), plantareas.outline(el).area)
    for q in assemblies.ground_quantities(project, sid):
        total.add_layers(project, [(m, i) for m, i, _v in q["layers"]], q["area"])
    for w in _walls(project, sid, grade):  # (0.34) retaining walls from cross-sections
        total.add_layers(project, retaining_layers(project, w), w.face_area)
    return total


WALL_OWN = "Retaining wall (concrete)"  # a retaining wall with no assembly


def _walls(project, sid, grade):
    from . import retaining

    return retaining.all_walls(project, sid, grade)


def retaining_layers(project, w):
    from . import retaining

    return retaining.layers(project, w)


# ---------- the HUD's table (0.29, Fen 261205: "structured more like a small table": a row an assembly,
# the selected object's volume and carbon, the whole project's, grading its own row, totals at the bottom)

OWN_LAYERS = "Own layers"  # a hardscape with layers of its own and no assembly


def by_assembly(project, sid, grade=None, leave_out=()) -> list:
    """[(assembly name, element GlobalId or "", Takeoff)] of everything built of layers in a state.
    leave_out: the panel's sections switched off ("hardscape": paving and retaining walls;
    "planting_areas": the areas' ground; "planting": the ground round plants), not counted (0.37,
    Fen 261208: a section switched off "wouldnt appear in the hud numbers")."""
    from . import assemblies, hardscape, plantareas
    from .sampling import GradeSampler

    out = []
    off = set(leave_out or ())
    grade = grade or GradeSampler(project, sid)
    if "hardscape" not in off:
        for el, outline in hardscape.footprints(project, sid, grade):
            a = assemblies.of(el)
            t = Takeoff(el.Name or "", float(outline.area))
            t.add_layers(project, assemblies.layers_of(project, el), outline.area)
            if t.volumes:
                out.append((a.Name if a is not None else OWN_LAYERS, el.GlobalId, t))
    if "planting_areas" not in off:
        for el in plantareas.elements(project, sid):
            ground = assemblies.of(el)
            if ground is not None:
                area = plantareas.outline(el).area
                t = Takeoff(el.Name or "", float(area))
                t.add_layers(project, assemblies.layers(project, ground), area)
                out.append((ground.Name, el.GlobalId, t))
    if "planting" not in off:
        for q in assemblies.ground_quantities(project, sid):
            t = Takeoff(q["assembly"], q["area"])
            t.add_layers(project, [(m, i) for m, i, _v in q["layers"]], q["area"])
            out.append((q["assembly"], "", t))
    if "hardscape" not in off:
        from . import retaining

        for w in _walls(project, sid, grade):  # (0.34) each retaining wall, by its assembly
            t = Takeoff(w.name, w.face_area)
            t.add_layers(project, retaining_layers(project, w), w.face_area)
            out.append((w.assembly or WALL_OWN, retaining.guid_of(w.row_key()), t))  # (its row: 0.39)
    return out


def short_weight(kg: float) -> str:
    """A weight for a table's cell, its unit said in the heading's "CO2e": "1.2 t", "516 kg"."""
    return weight_text(kg).replace(" CO2e", "")


def table(project, parts, selected="", level="typical", grading=None, columns=("selected", "project")) -> dict:
    """The HUD's table. parts: by_assembly's. grading: (cut, fill) in project units cubed, or None.
    {"header": [..], "rows": [[..], ..], "notes": [..]}: every cell a string, "-" where there is
    nothing to say (no selection, or a material with no carbon figure: the notes say which)."""
    from .analysis import volume_units

    conv, unit = volume_units(project)
    sel_on, proj_on = "selected" in columns, "project" in columns
    header = ["Assembly"]
    if sel_on:
        header += [f"Selected {unit}", "Selected CO2e"]
    if proj_on:
        header += [f"Project {unit}", "Project CO2e"]
    groups: dict = {}
    for name, guid, t in parts:
        g = groups.setdefault(name, [Takeoff(name), Takeoff(name)])
        g[1].add(t)
        if selected and guid == selected:
            g[0].add(t)

    def cells(t: Takeoff):
        if not t.volumes:
            return ["-", "-"]
        return [f"{conv(t.volume):,.1f}", short_weight(t.kg[level]) if t.kg else "-"]

    rows, tot_sel, tot_all, uncounted = [], Takeoff(), Takeoff(), set()
    for name in sorted(groups, key=str.lower):
        sel, everything = groups[name]
        tot_sel.add(sel)
        tot_all.add(everything)
        uncounted |= set(everything.uncounted)
        rows.append([name, *(cells(sel) if sel_on else []), *(cells(everything) if proj_on else [])])
    notes = []
    cut = fill = 0.0
    if grading is not None and proj_on:
        cut, fill = grading
    earth_kg = earthwork_kg(project, cut, fill)[level] if cut + fill > 0 else 0.0
    if cut + fill > 0:
        moved = f"cut {conv(cut):,.1f} / fill {conv(fill):,.1f}"
        rows.append(["Grading", *(["-", "-"] if sel_on else []), moved, short_weight(earth_kg)])
        if abs(cut - fill) > 0.005 * max(cut, fill):
            what = "leaves the site" if cut > fill else "is brought in"
            notes.append(f"Grading: {conv(abs(cut - fill)):,.1f} {unit} {what}; hauling it is not counted")
    if rows:
        total = ["Total"]
        if sel_on:
            total += cells(tot_sel)
        if proj_on:
            kg = (tot_all.kg.get(level, 0.0) if tot_all.kg else 0.0) + earth_kg
            total += [f"{conv(tot_all.volume):,.1f}" if tot_all.volumes else "-", short_weight(kg) if kg else "-"]
        rows.append(total)
        if tot_all.stored or tot_sel.stored:  # held in wood, mulch, compost: said apart, never taken off
            held = ["Stored in materials"]
            if sel_on:
                held += ["", short_weight(-tot_sel.stored) if tot_sel.stored else "-"]
            if proj_on:
                held += ["", short_weight(-tot_all.stored) if tot_all.stored else "-"]
            rows.append(held)
    if uncounted:
        notes.append(f"No carbon figure yet for: {', '.join(sorted(uncounted))} (shown as -, or left out of a sum)")
    return {"header": header, "rows": rows, "notes": notes}
