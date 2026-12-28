"""Every name a person sees for Ridge's groups and layers: one table for the panel, the QGIS
Layers panel and Blender's outliner, so the three can't drift apart (working principle 4).

Groups and layers are identified by a role ("group:terrain", "terrain:finished", "tin:<guid>"),
never by their name: names are for people and may change.
"""

from __future__ import annotations


class Names:
    """The names of Ridge's groups (QGIS groups, Blender collections) and layers."""

    # Top-level groups by role, in Layers-panel / outliner order (terrain last: drawn underneath)
    GROUPS = (
        ("group:context", "Context"),
        ("group:planting", "Planting"),
        ("group:hardscape", "Hardscape + Structures"),
        ("group:entourage", "Entourage + Objects"),
        ("group:surveys", "Point Clouds"),  # RDG request 0.8.6: "Point Clouds" everywhere (role id kept)
        ("group:terrain", "Terrain + Grading"),
    )

    # Layers (QGIS) and their Blender collections, by role
    LAYERS = {
        # RDG request (0.6.7): "Contours, Starting" / "Contours, Ending", and Ending (not
        # Finished) everywhere; roles keep their old ids
        "terrain:finished": "Terrain, Ending",
        "terrain:existing": "Terrain, Starting",
        "contours:finished": "Contours, Ending",
        "contours:existing": "Contours, Starting",
        "terrain:cutfill": "Cut and fill",
        "terrain:cutfill_outline": "Cut and fill outline",
        "terrain:new_contours": "New Contours",  # display only (0.18.6): the contours that changed
        "contours:overlay": "Contours Overlay",  # display only (0.18.8): another terrain's contours
        "terrain:slope": "Slope Analysis",  # display only (0.18.7): the ending terrain by slope class
        "terrain:wetness": "Wetness Index",  # display only (0.66.0): SAGA's, with Ridge's runoff weights
        "wetness:twi": "Wetness Index (with weights)",  # (0.68.0: each a layer of the Wetness Index group)
        "wetness:twi_plain": "Wetness Index (without weights)",
        "wetness:sti": "Soil-topographic Index",
        "wetness:weights": "Runoff weights",
        "wetness:groups": "Soil hydrologic groups",
        "areas": "Areas",  # was "pads" (RDG request 0.8.6: pads are Areas everywhere)
        "linears": "Alignments",  # (0.41, Fen 261209: Civil 3D's word; found by role, so older files follow)
        "targets": "Targets",  # target lines sides are graded to (0.8.8)
        "rail_preview": "Rail preview",  # display only (0.8.8)
        "stations": "Stations",  # display only (0.10.0): each Linear's ticks and stations
        "hardscape": "Hardscape",  # display only (0.12): each hardscape's outline, coloured by its top layer
        "hardscape_panels": "Paving panel lines",  # display only (0.67.0): where paving's panels meet
        "retaining_walls": "Retaining walls",  # display only (0.34): each cross-section wall's outline
        "station_labels": "Station labels",  # display only (0.10.0): their labels, off the line
        "vertex_labels": "Vertex labels",  # display only (0.61.0): the picked operation's vertices, as Blender's
        "profiles": "Profiles",  # display only (0.10.0): each Linear's designed line by station, in 3D
        "plants": "Plants",
        "plant_outlines": "Plant outlines",  # display only (0.104.1): each plant's plan outline, as a shape
        "plant_canopy": "Canopy outline",  # display only (0.105.26): the trees' crowns as one shape (QGIS)
        "plant_lines": "Plant lines",  # display only (0.104.1): its plan symbol's branches or spokes
        "planting_areas": "Planting areas",  # display only (0.14): each area's outline
        "planting_area_plants": "Planting area plants",  # display only (0.14): their plants, as points
        "soil_units": "Soil units",  # display only (0.27): each soil map unit's outline over the site
        "test_pits": "Test pits",  # display only (0.27)
        "soil_crossings": "Soil: where grading crosses a horizon",  # display only (0.27), dotted
        "soil_exposed": "Soil: cuts by horizon",  # display only (0.27): the cut ground, by the horizon it lies in
        "clearings": "Clearings",  # display only (0.31): each clearing's outline
        "cloud_hidden": "Hidden areas (point clouds)",  # (0.105.56) each cloud's hidden areas: edited there
        "solar_crowns": "Trees as the sun sees them",  # display only (0.105.17): crowns, cut and kept
        "protected_trees": "Protected trees",  # display only (0.105.44): a ring round each plant marked Never cut
        "solar_sun": "Hours of sun",  # display only (0.105.17): a solar clearing's hours-of-sun map, squares
        "solar_banana": "Solar banana",  # display only (0.105.15): the sun's path flat on the map, a solar clearing's
        "clearing_limits": "Limit of clearing",  # display only (0.105.15): round a solar clearing and its cut trees
        "snow": "Snow depth",  # display only (0.95.0): the snow on the season's day, feet
        "water": "Water",  # display only (0.95.0): each pond's water at its level, and the low spots it fills
        "water_flow": "Water flow",  # display only (0.95.0): where the water goes
        "wind": "Wind",  # display only (0.103.0): the wind studies' heat maps
        "buildings": "Buildings",  # display only (0.32): the buildings brought in from a scan, standing in the phase
        "scan_trunks": "Tree trunks (scan)",  # display only (0.33): Ridge Points' traced trunks
        "section_lines": "Section lines",  # display only (0.26): each section's line, ticks the way it faces
        "plan_cut": "Plan cut",  # display only (0.71.0): what the plan in use passes through, as lines
        "habitat": "Habitat pattern",  # display only (0.47): woodland edges, interior, vernal pool rings
        "hardscape_seams": "Hardscape seams",  # display only (0.46): where hardscapes meet, Merge on
        "spot_elevations": "Spot elevations",  # display only (0.45): circle and cross, the elevation beside it
        "dimensions": "Dimensions",  # display only (0.105.36): each dimension's lines, its distance on its line
        "leaders": "Leaders",  # display only (0.105.36): each leader's line and its text
        "ground_rings": "Ground round plants",  # display only (0.26): the mulch rings, an assembly each
        "analysis": "Terrain analysis",
    }

    # Groups inside a category group, holding layers that are switched on and off together
    PART_GROUPS = {
        "group:cutfill": "Cut and fill",  # the cut and fill depths and their outline (RDG 261120)
        "group:wetness": "Wetness Index",  # (0.68.0) its indices, its weights and the soils' groups
    }

    # The layers inside a terrain analysis's own group ("Terrain analysis: <name>")
    ANALYSIS_PARTS = {
        "area": "Area",
        "baseline": "Baseline",
        "sections": "Sections",
        "bands": "Cut and fill by band",
        "band_contours": "Band contours",  # the ending terrain at the band edges, thick black (0.18.7)
        "band_net": "Net by band",  # each band's net written where it lies (0.18.7)
    }

    # The layers inside a TIN's own group ("TIN: <name>")
    TIN_PARTS = {
        "break": "Breaks",
        "spot": "Spot elevations",
        "boundary": "Boundary",
        "problems": "Problems",
        "problem_lines": "Problem lines",
    }

    @classmethod
    def group(cls, role: str) -> str:
        return dict(cls.GROUPS)[role]

    @classmethod
    def part_group(cls, role: str) -> str:
        return cls.PART_GROUPS[role]

    @classmethod
    def group_roles(cls) -> list[str]:
        return [r for r, _ in cls.GROUPS]

    @classmethod
    def layer(cls, role: str) -> str:
        return cls.LAYERS[role]

    ENDING, STARTING = "Ending", "Starting"  # the two terrains of a phase, in toggles and lists

    @classmethod
    def phase_starting(cls, phase_name: str) -> str:
        """The DEM, named after the first phase it starts (RDG request 0.8.7): "Existing, starting"."""
        return f"{phase_name}, {cls.STARTING.lower()}"

    @classmethod
    def phase_ending(cls, phase_name: str) -> str:
        """An earlier phase's end result, as a starting terrain choice: "Existing, ending"."""
        return f"{phase_name}, {cls.ENDING.lower()}"

    @staticmethod
    def root(project_name: str, phase: str | None = None, state: str | None = None) -> str:
        """The top group: "Ridge: <project> [<phase>: <state>]"."""
        tail = f" [{phase}: {state}]" if phase and state else ""
        return f"Ridge: {project_name}{tail}"

    PHASE_LAYOUTS_GROUP = "Layout phases"

    @staticmethod
    def phase_group(phase_name: str, stale: bool = False, state_name: str | None = None) -> str:
        """A read-only phase (or unpromoted iteration) group in QGIS for Print Layouts."""
        base = f"Phase: {phase_name} — {state_name}" if state_name else f"Phase: {phase_name}"
        tail = " (stale)" if stale else ""
        return f"{base}{tail}"

    @staticmethod
    def phase_theme(phase_name: str, state_name: str | None = None) -> str:
        """A QGIS Map Theme created for a phase (or unpromoted iteration) layout group."""
        return f"Ridge: {phase_name} — {state_name}" if state_name else f"Ridge: {phase_name}"

    @staticmethod
    def tin(name: str | None, tag: str = "") -> str:
        """A TIN's group / collection, with its id (RDG request 0.8.6: the id shown in the view)."""
        return f"TIN {tag}: {name or 'TIN'}" if tag else f"TIN: {name or 'TIN'}"

    @staticmethod
    def area_inside(name: str | None, tag: str = "") -> str:
        """An Area's spots and break lines inside it: their group / collection (0.59.0; "TIN Inside Area" 0.80.0)."""
        return f"TIN Inside {tag}: {name or 'Area'}" if tag else f"TIN Inside: {name or 'Area'}"

    @staticmethod
    def design_sides(name: str | None, tag: str = "", area: bool = True) -> str:
        """A design's spots and break lines on its sides: their group / collection (0.80.0: "TIN Outside Area", and
        for an Alignment "TIN On Sides")."""
        what = "TIN Outside" if area else "TIN On Sides"
        return f"{what} {tag}: {name or ('Area' if area else 'Alignment')}" if tag else f"{what}: {name or ''}"

    @staticmethod
    def analysis(name: str | None) -> str:
        return f"Terrain analysis: {name or 'Analysis'}"

    @staticmethod
    def cad(name: str | None) -> str:
        """A linked drawing's group (QGIS) or collection (Blender), under Context (0.19)."""
        return f"CAD: {name or 'Drawing'}"

    @classmethod
    def analysis_part(cls, part: str) -> str:
        return cls.ANALYSIS_PARTS[part]

    @staticmethod
    def band_solid(kind: str, label: str) -> str:
        """Blender's per-band solids: "Cut 1044–1045", "Fill 1044–1045"."""
        return f"{kind} {label}"

    BY_BAND, BY_INTERVAL = "By elevation", "By section interval"  # a run's two sets of solids (0.19.2)

    @staticmethod
    def interval_solid(kind: str, start: str, end: str) -> str:
        """Blender's per-interval solids (0.19.2, Fen 261201): "Cut 0+00–0+50"."""
        return f"{kind} {start}–{end}"

    @classmethod
    def tin_part(cls, part: str, count: int | None = None) -> str:
        base = cls.TIN_PARTS[part]
        return f"{base} ({count})" if count is not None else base


NAME_LENGTH = 12  # a station's name: a short label (Fen 261122); panel.NAME_LENGTH (0.105.9: here, in the kernel)
