"""The panel's layout (0.105.10, out of panel.py: the outside review of 0.102.0's R4, `panel` a package): its
sections and their rows, the tabs, the toolbar, the Ridge menu, the keys. Both apps draw from this; the words are in
texts.py, each feature's fields and views in the package itself.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------- layout ----------


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    rows: tuple
    hint: str = ""
    always_open: bool = False
    apps: tuple = ("qgis", "blender")  # the apps that draw this section (Tools: Blender only, Fen 261123)
    parent: str = ""  # drawn as a sub-section at the bottom of this section (no info icon of its own)


# 0.105.30 (Fen 261223: "CTRL+SHIFT+R isnt quite ergonomic. Is there anything with one less key, closer down to the
# bottom left of the keyboard, or using Alt (Option) instead?"; "Alt X for Refresh, Alt 3 for pop up menu, and Alt ~
# for the info menu ... noted around the doc in the help etc and changable in the settings"): two keys each, the left
# hand's; free in Blender 5.3's own keymap (read from its file) and, as far as is known, in QGIS. These are the keys
# Ridge sets; each app's own settings change them (KEYS_CHANGED_IN)
REFRESH_KEY = "Alt+X"  # (Ctrl+Shift+E until 0.105.30)
KEYS_CHANGED_IN = {
    "blender": "Edit › Preferences › Add-ons › Ridge › Keys (or Preferences › Keymap, searching for Ridge)",
    "qgis": "Settings › Keyboard Shortcuts, searching for Ridge",
}

SECTIONS = (
    Section(
        "general",
        "General",  # Fen 261123: a caret like every other section, in both apps
        (
            "project",  # the project's file name
            "status",  # General's info icon (0.18): what matters most now; hover or click for the details
            # 0.45 (Fen 261210: "Phases and Design states should now be lists ... which can be reordered, and have a
            # check mark that only allows one"): the pulldowns stay in the Ridge caret above the tabs
            # (0.56, Fen 261212: "can phases and design states under General have carrot menus so they can be
            # minimized?": each under a caret of its own, closed at first (0.105.31; open until then): GENERAL_CARETS)
            "phases",
            "slot:phase_layouts",
            "states",
        ),
    ),
    # who else has the IFC open, what each did, conflicts to look at (0.21, Fen 261202); a sub-section
    # at the bottom of General (0.22, Fen 261203: "just make it a sub-panel under General")
    Section(
        "team",
        "Working Together",
        ("team_people", "your_name", "conflicts"),
        hint="Everyone's file is in the project's People folder beside the IFC; conflicts set aside in Conflicts.",
    ),
    # 0.104.2 (Fen 261220: "please make the address and other info a setting in General"): the firm and the author,
    # written into every IFC Ridge saves (ridge_core.firm)
    Section(
        "firm",
        "Firm",
        ("about:firm", "firm_fields"),
        hint="Your firm and its contact details, and the author's name: written into every IFC Ridge saves.",
    ),
    # 0.31 (Fen 261205: "a carrot called Interface on the general panel, and Pop up menu and HUD are both
    # under there"): the pop-up menu (the click tool), then the HUD under its own caret
    Section(
        "interface",
        "Interface",
        (),
        hint="How Ridge talks to you in the view: the pop-up menu, Click for options, the HUD and its lines.",
    ),
    # 0.91.0 (Fen 261217: "Can we disambiguiate this": the pop-up menu and Click for options, each "Under interface
    # should have its own carrot menu", "Doesnt need a toggle, but the correct hotkey should be displayed", "Each item
    # under the interface should have a one sentence description of what it does down there")
    Section(
        "popup_menu",
        "Pop-up menu",
        ("about:popup_menu",),
        hint="The panel's tabs by the mouse, then a tab's sections.",
        parent="interface",
    ),
    Section(
        "click_options",
        "Click for options",
        ("about:click_options",),
        hint="Click what Ridge drew to see its settings by the cursor.",
        parent="interface",
    ),
    # the HUD (0.28, Fen 261205): a checkbox with a caret; on, the volumes and carbon of what is selected
    # and of the whole project are written in the bottom left of the view
    Section(
        "readout",
        "HUD",
        # 0.29 (Fen 261205): a table; its text size and background to play with; what it leaves out said
        # here, not in the view; and the pop-up menu (the click tool that was also called HUD) under it
        (
            "about:readout",
            "readout_selected",
            "readout_project",
            "readout_level",
            "readout_text_size",
            "readout_background",
            "readout_opacity",
            "readout_notes",
            "readout_source",
        ),
        hint="Volumes and carbon of the selected object and the whole project, in the bottom left of the view.",
        parent="interface",
    ),
    # 0.33 (Fen 261206: "If I can set them and tweek them we can update the defaults from there"): every kind of
    # line's weight (the linework hub), each app its own; Blender's Line style and Line widths
    Section(
        "lines",
        "Lines",
        ("about:lines", "slot:line_style", "line_weights"),
        hint="Every kind of line Ridge draws and its weight, for this project: in QGIS (and on the page) in mm, in "
        "Blender times Line widths.",
        parent="interface",
    ),
    # 0.105.26 (Fen 261222: "under general there could be a draw order list for major elements where the order
    # matters ... terrain would be at the bottom, then hardscape, then contours lines, then plants and objects over
    # the contours and buildings would be at the top with nothing over them"): `draworder`; each app's own rows
    Section(
        "draw_order",
        "Draw order",
        # (0.105.48: the standard list; QGIS's own switch to let its Layers panel's order be the draw order)
        ("about:draw_order", "slot:draw_order_follow", "draw_order"),
        hint="What is drawn over what: the top of the list is drawn over everything below it.",
        parent="interface",
    ),
    # (no status line under Show ending: Fen 261123; the Draft note is the Terrain Mode's hover text in QGIS)
    # Contours Overlay: another terrain's contours, before Advanced (0.18.8, Fen 261201)
    # contour labels at the bottom (0.18.8, Fen 261201: the major 5' and the minor 1')
    Section(
        "terrain",
        "Terrain",
        # Show contours and Only on the property as plain checkboxes under Show terrain, then the contour
        # labels (0.22, Fen 261203)
        (  # (0.35, Fen 261207: Show terrain is the checkbox on Terrain's own caret: HEADER_CHECKS)
            "contours_major",  # 0.31 (Fen 261205): each a row: shown, its interval, labels, beyond the property
            "contours_minor",
            "terrain_mode",
            "start",
            "display",
            "contours_overlay",
            "elevation_colours",  # 0.26 (Fen 261204): the terrain coloured by its elevation
            "terrain_texture",  # 0.95.0 (Fen 261218: "Terrain texture assignments under terrain"): Blender
            "terrain_precision",  # 0.77.0 (Fen 261216: "in its own carrot menu just above advanced")
            "terrain_advanced",
        ),
    ),
    Section("operations", "Terrain Operations", ("operations",)),  # its own section (Fen 261122)
    # 0.34 (Fen 261207): the project's cross-sections, a list with its own caret in Terrain Operations
    Section(
        "xsections",
        "Cross-sections",
        ("xsections",),
        hint="A cross-section is a base, pieces outward from it (a swale, a retaining wall, a curb, a shoulder), "
        "then the cut and fill slopes. Each Area, Alignment and station chooses one; a change changes them all.",
    ),  # (0.40, Fen 261209: a caret of its own in Geo, after Terrain Analysis)
    Section(
        "assemblies",
        "Assemblies",
        ("assemblies",),  # 0.26; 0.40 (Fen 261209): in the Lib tab, out of Hardscape's and Planting Areas' carets
        hint="Named build-ups (a path's layers, a wall, mulch): the project's and the office library's. Whatever "
        "uses one follows a change at Refresh.",
    ),
    # 0.44 (Fen 261210: "maybe there should be an other 'materials' carrot, so the materials can be set separately
    # and across the project"): what hardscape and walls are made of, their look and scale; in the Lib tab
    Section(
        "materials",
        "Materials",
        ("materials",),
        hint="What assemblies' layers are made of: each one's color, its pattern or a picture, and its scale (how "
        "many feet one repeat covers). The project's, Ridge's own and the office library's.",
    ),
    Section(
        "soils",
        "Soils",
        ("soils",),  # 0.27 the ground as a layer cake; 0.40 (Fen 261209): "its own carrot with socma"
        hint="Soil units and test pits with their horizons, and RDG's soil carbon study (SOCMA).",
    ),
    # 0.95.0 (Fen 261218: "Water can be under Geo as a new carrot"): ponds filled and spilled, the standard list
    # (listkinds.Ponds; ridge_core.water, ridge_core.swmm)
    Section(
        "water",
        "Water",
        ("water_show", "ponds"),  # (0.97.0: Water from, the whole site or the drawn ponds; the list for the drawn)
        hint="Ponds filled by the design storm or to a level: where each spills, where the water goes, and SWMM's "
        "storm over time.",
    ),
    # 0.103.0 (Fen 261220: "a Wind carrot menu under water"; docs/briefs/2026-12-20-claude-wind-plan.md): wind studies
    # of the site, the standard list (listkinds.WindStudies; ridge_core.wind, windfoam, windstudy)
    Section(
        "wind",
        "Wind",
        ("wind_studies",),
        hint="NOAA's hourly wind at the nearest station, and studies of the site run by OpenFOAM (overnight): the "
        "wind "
        "over the ground, buildings and trees, comfort and safety, wind chill, the plants' exposure.",
    ),
    # two sub-sections, each with a caret; under Terrain (RDG request 0.8.7)
    # New Contours: 0.18.6; Slope Analysis: 0.18.7 (Fen 261201)
    # 0.22 (Fen 261203): Cut and Fill by Elevation (inside Cut and Fill until 0.23.1: "I wasnt intending to
    # have it under cut and fill analysis"), then Balance Cut and Fill Volumes as
    # its own sub-section; each sub-section's checkbox between its caret and its name
    Section("grading", "Terrain Analysis", ("cutfill", "analyses", "balance", "new_contours", "slope", "wetness")),
    # 0.26 (Fen 261204: "Ive been wanting a cross section tool"): section lines, each a drawing (both apps),
    # QGIS's Elevation Profile, Blender's cut view and section camera
    Section(
        "sections",
        "Sections",  # (0.71.0, Fen 261215: "You can rename section views to "Sections"")
        # 0.81.0 (Fen 261217): Blender's "Cut plants" above the list (QGIS draws no plants in a section)
        # (0.105.18: and "Fill cut trunks")
        ("slot:section_cut_plants", "slot:section_fill_plants", "sections"),
        hint="A line across the site, the side it faces and how far it shows; the section is worked out "
        "from the design as it is now.",
    ),
    # 0.71.0 (Fen 261215: "under General, beneath Section Views as its own carrot menu called "Plans". If I could draw
    # a rectangle and assign it an elevation, it could cut a plan view through the plane looking down"): the standard
    # list (listkinds.Plans)
    Section(
        "plans",
        "Plans",
        ("plans",),
        hint="An outline and an elevation: the model cut there, looked down on. Display only: nothing is cut or "
        "left out of the design.",
    ),
    # 0.45 (Fen 261210: "below section views ... a carrot called "labels". First label to add is "spot
    # elevations""): points labelled with the elevation of what is on top there, worked out from the design
    Section(
        "labels",
        "Spot elevations",  # (0.105.36, Fen 261223: "change the name of "Labels" to spot elevations")
        ("spots",),
        hint="A circle with a cross and the elevation of the hardscape or terrain there, kept up to "
        "date as the design changes. Free, or tied to a terrain operation's vertex or station.",
    ),
    # 0.105.36 (Fen 261223: "add two more carrot menus under: Dimensions ... Leaders")
    Section(
        "dimensions",
        "Dimensions",
        ("dimensions",),
        hint="Click a first point and a second, at any angle, then where the dimension line goes. A point clicked "
        "on a vertex of an Area or Alignment, a plant or a building's corner stays on it and the distance follows "
        "the design. Text size, units and precision are each dimension's own.",
    ),
    Section(
        "leaders",
        "Leaders",
        ("leaders",),
        hint="A text with a line and an arrow to what it is about: click the point, then where the text goes. A "
        "point clicked on the design stays on it, and the text goes with it.",
    ),
    # 0.43 (Fen 261209: "Work area ... under the General tab, below section views, with a toggle"; display only)
    Section(
        "work_area",
        "Work Area",
        ("work_areas",),  # 0.44 (Fen 261210): a list, one used at a time
        hint="An outline (the property line, any shape) inside which the terrain, lines, points and context are "
        "drawn. Display only: nothing is cut or left out of the design.",
    ),
    Section("point_clouds", "Point Clouds", ("point_clouds",)),
    # 0.43 (Fen 261209: "Lib > Plants: what a species is ... Bio keeps the plants"): the species, edited here
    Section(
        "plant_species",
        "Plants",
        # 0.81.0 (Fen 261217): Plant Visualization under the species, the model library and defaults in Advanced
        # 0.83.0 (Fen 261217: "the office plant library section should go under Lib > Plants ... the library
        # assignment should just be at the top of the Plants panel in Lib > Plants"): at the top
        ("office_library", "plant_species", "plant_library", "plants_lib_advanced"),
        hint="What each species is: its sizes, ages, dates, colors, ground treatment and model. Its plants (where "
        "they are, their status by phase, their own planted size) are in Bio › Planting.",
    ),
    # 0.95.0 (Fen 261218: "Textures can be under Lib, and their applications would be throughout"): the standard list
    # (listkinds.Textures), its rows Ridge's catalogue
    Section(
        "textures",
        "Textures",
        ("textures",),
        hint="Photo-real textures (Poly Haven, CC0), downloaded once into the office library. Used by the terrain "
        "(Terrain), planting areas (Planting Areas), hardscape (Hardscape) and the snow; drawn in Blender.",
    ),
    # 0.105.29 (Fen 261222: "where do you propose to put this vehicle": Lib): the standard list (listkinds.Vehicles)
    Section(
        "vehicles",
        "Vehicles",
        ("vehicles",),
        hint="The vehicles an Alignment can be checked for: a passenger car (AASHTO's design vehicle P) and a fire "
        "apparatus (International Fire Code Appendix D, NFPA 1) come with Ridge; their lengths are changed here, "
        "and more are added. Set one on an Alignment (its options, Vehicle): with the rail preview on, the ground "
        "it covers is drawn and where it does not fit is said.",
    ),
    # 0.32 (Fen 261206: "a carrot menu under the point clouds menu"): what Ridge Points (Ridge-PCC until 0.7)
    # found in a scan, brought in: its trees as existing plants, its buildings as IFC buildings. 0.33 (Fen
    # 261206): renamed; which trees, and how they are shown; the buildings' list moved to Structures
    # 0.105.18 (Fen 261222: "break out the Ridge Points out of the Point Clouds and put it under General > Imports
    # and call it "Ridge Points" as a separate carrot from IFC"): under Import, its own caret
    Section(
        "from_scan",
        "Ridge Points",
        ("scan_file", "scan_trees_settings", "scan_bring", "scan_manage", "scan_area", "scan_check"),
        hint="The trees and buildings Ridge Points found in a scan (its <site>_points.gpkg), brought in as "
        "existing plants and existing buildings. Bring them in again after a new run: what you changed here is "
        "left as it is.",
        parent="imports",
    ),
    # 0.12 (Fen 261123): paths, roads, patios, curbs with real thickness (docs/briefs: design-hardscape)
    # 0.46 (Fen 261210): Merge, a switch and a distance just above the list
    # 0.78.0 (Fen 261216: "Id guess that would be controlled separately from the terrain precision"): how hardscape
    # is made of faces, and how closely it follows the design
    Section("hardscape", "Hardscape", ("hardscape_merge", "hardscape_faces", "panel_tolerance", "hardscape")),
    # 0.33 (Fen 261206): every building, whatever made it (Ridge Points, New building, an architect's IFC)
    Section(
        "structures",
        "Structures",
        # 0.71.0 (Fen 261215: "Above the list, strutures should have a check box toggle called "label structures"";
        # its layers at the bottom): Add selected to building is one of the building's buttons now, above its Layers
        ("structure_labels", "structure_outline", "buildings"),
        hint="Every building in the project: brought in from Ridge Points, made here with +, or from an "
        "architect's IFC. Select one to have a phase demolish it.",
    ),
    # the plants over the years and the seasons: its own section just above Planting (Fen 261201)
    Section("timeline", "Timeline", ("timeline",)),
    # 0.95.0 (Fen 261218): what the season does to the ground: snow (and its piles), the ground's look through the
    # year; the standard list (listkinds.Seasons), its rows fixed
    Section(
        "seasons",
        "Seasons",
        ("seasons",),
        hint="What the season's day does to the ground: snow, cleared from the hardscape and piled, and the ground's "
        "look through the year.",
    ),
    # Plant Labels (and Blender's Plants show) at the top, for every plant (Fen 261125)
    Section(
        "planting",
        "Planting",
        # the plants, the Plant library at the bottom, Advanced last
        # 0.23 (Fen 261203): a filter above the list (Type ▸ Species ▸ Plant), the office library below
        # 0.81.0 (Fen 261217): Plant Visualization moved to Lib › Plants
        # 0.83.0 (Fen 261217): the office library in Lib › Plants; No two alike, Complex models and LandFX in
        # Advanced (Blender's Place by clicking just under the list)
        ("plant_view", "plant_filter", "plants", "plants_advanced"),
        hint="Plants always sit on the ending terrain.",
    ),
    # its own section (Fen 261125: "Planting and Planting Areas as two totally separate carets")
    Section(
        "planting_areas",
        "Planting Areas",
        ("planting_areas", "plants_advanced"),  # (its Advanced last: Fen 261130)
        hint="Grass, groundcover and planted mixes over an outline or a painted grid; only the area is stored.",
    ),
    # 0.31 (Fen 261205: "lets proceed to build this, make it a new main panel under planting areas"): areas
    # cleared at a phase: the plants of the types chosen removed there, the point clouds' vegetation hidden
    Section(
        "clearing",
        "Clearing",
        ("slot:clearing_labels", "clearing"),  # (0.105.48: Labels, over the list)
        hint="An outline at a phase: the plants of the types chosen whose trunk is inside are removed from that "
        "phase on, and the point clouds' vegetation inside is not drawn.",
    ),
    # 0.47 (Fen 261210: "rolling in the ecological system you wrote up"; docs/briefs: ecology-proposal,
    # step 1): woodland patches and their interior, vernal pools and their checks; worked out on asking
    Section(
        "habitat",
        "Habitat Pattern",
        ("habitat",),
        hint="Woodland patches, their interior and shape, and vernal pools with Calhoun & Klemens's checks, for the "
        "iteration shown some years on. New England figures, each with its source. It reports; it does not score.",
    ),
    Section("objects", "Entourage and Objects", ("objects",)),
    Section("context", "Context", ("context", "slot:rasters", "cad")),  # CAD: linked drawings (0.19, Fen 261201)
    Section(
        "tools",
        "Tools",
        ("slot:tools",),
        hint="RDG's own Blender add-ons (extensions), such as Sun Shade.",
        apps=("blender",),  # Fen 261123: QGIS's scripts and models stay in QGIS's own folders
    ),
    # (Scripts + Models, QGIS's own scripts and models organized here from 0.16, is its own plugin since
    # 0.22, the Scripts and Models Organizer: Fen 261203; its own repository since 0.30, with nothing of it
    # left in Ridge: Fen 261205, github.com/fenjoh/models-scripts-organizer)
    # version first (Fen 261130); Testing: believable plant values (0.22, Fen 261203)
    # 0.26 (Fen 261204): the design taken to the site in augmented reality, a caret before Testing
    # 0.56 (Fen 261212: "Under General, at the bottom just above Advanced, can you add a carrot menu panel called
    # "Exports" and move the DXF export ... and the AR exports to their own carrot submenus under that"): closed at
    # first; each row a caret of its own (EXPORT_CARETS), closed at first too
    Section(
        "exports",
        "Exports",
        ("cad_export", "ar"),  # 0.41: the phase's linework as a DXF and where it goes; 0.26: augmented reality
        hint="What Ridge writes for other programs: linework for CAD (DXF) and the design for augmented reality.",
    ),
    # 0.94.0 (Fen 261218: "under General under export at the bottom we can have Import, and for now just import IFCs?
    # Id be curious how their categories land into ridge"): closed at first, its caret too
    Section(
        "imports",
        "Import",
        ("ifc_import",),
        hint="What Ridge brings in from other programs: an IFC (its plants as Ridge's, the rest linked), and "
        "Ridge Points' trees and buildings.",
    ),
    Section("advanced", "Advanced", ("version", "slot:settings", "crop_project", "testing", "diagnostics")),
)
# General's lists under carets of their own, open at first (0.56), and Exports' rows under theirs, closed at first:
# {row: the caret's label}
GENERAL_CARETS = {"phases": "Phases", "states": "Iterations"}
EXPORT_CARETS = {"cad_export": "Linework (DXF)", "ar": "AR"}
IMPORT_CARETS = {"ifc_import": "IFC"}  # (0.94.0)

# The icon bar at the top of the panel, in order (RDG requests 0.8.5, 0.8.7: Reload between Open
# and Save; Flatten, which writes a standalone IFC, is Export, between Save as and Close). Each app
# draws its own standard icon for each (QGIS theme icons, Blender's icons) with the tip as hover text.
# 0.40 (Fen 261209, docs/briefs: interface-groups): the sections in four tabs, each showing only its
# own; a sub-section goes with its parent. SECTIONS is put in this order (both apps draw in it).
TABS = (
    ("general", "General"),
    ("views", "Views"),
    ("geo", "Geo"),
    ("bio", "Bio"),
    ("anthro", "Anthro"),
    ("lib", "Lib"),
)  # fmt: skip (0.91.0: Views, Fen 261217)
TAB_SECTIONS = {
    # 0.58.0 (Fen 261213): "The timeline carrot panel under general can go at the top under Bio"; "Under General,
    # Work Area should be just under Section View"
    # 0.104.2 (the outside review of 0.102.0, Fen 261220): Point Clouds to Geo; Import and Exports together at the
    # bottom; the firm in General
    # 0.105.15 (Fen 261222: "in the general tab, Advanced should be at the bottom (always at the bottom)"; "in the
    # views tab, Context should go at the top; under Geo, Point Clouds should be at the bottom"; the order Blender
    # showed, which QGIS now shows too)
    "general": ("general", "team", "firm", "interface", "tools", "exports", "imports", "advanced"),
    # 0.91.0 (Fen 261217: "split out the following panels under General to a panel next to general": Sections, Plans,
    # Work Area, Labels, Context; "Views is good")
    # 0.105.18 (Fen 261222: "place point clouds under Views at the top of the list")
    "views": ("point_clouds", "context", "sections", "plans", "work_area", "labels", "dimensions", "leaders"),
    # (0.104.2: Point Clouds from General, after Soils: Terrain Operations stays just under Terrain, Fen 261122)
    "geo": ("terrain", "operations", "grading", "soils", "water", "wind"),
    "bio": ("timeline", "seasons", "planting", "planting_areas", "clearing", "habitat"),
    "anthro": ("hardscape", "structures", "objects"),
    # the library (Fen 261209: "lets call it Lib"): what is chosen from a pulldown elsewhere is kept and edited
    # here; the pencil beside the pulldown comes here with it selected, Back returns (LIB_OF, go_lib in each app)
    "lib": ("xsections", "assemblies", "materials", "plant_species", "textures", "vehicles"),
}  # fmt: skip
LIB_OF = {
    "profile_edit": "xsections",
    "lib_assembly": "assemblies",
    "lib_material": "materials",  # 0.44
    "lib_species": "plant_species",
}  # fmt: skip  (a field's pencil -> its Lib section)
TAB_TIPS = {
    "general": "The project itself: its phases and iterations, point clouds, people, the interface and settings",
    "views": "How you look at the project: point clouds, the GIS context, sections, plans, the work area and labels",
    "geo": "The ground: terrain, grading, cross-sections, analysis and soils",
    "bio": "Living things: plants, planting areas and clearing",
    "anthro": "What people build and bring: hardscape, structures, entourage and objects",
    "lib": "The library: cross-sections, assemblies, materials and plants, chosen from pulldowns elsewhere and "
    "edited here",
}
# The Ridge caret above the tabs (never part of a tab; in QGIS it stays open when a section opens): the icons and
# the status words; Phase and State side by side; the Timeline's Year and Section Views' switch.
TOP_TITLE = "Ridge"


# 0.105.24 (Fen 261222: "Everything in the Lib panel is independent of design states, everything else is by design
# state"; on what describes the site or the view: "keep the state independent"; "some kind of list of these ...
# Maybe there could be a table in the Manual"): what each section holds, by whether it follows the design state.
# The Manual prints it (`helpdocs.manual`); a section added to a tab without a line here fails the tests.
BY_STATE = "By iteration"
EVERY_STATE = "The same in every iteration"
LIBRARY = "Library: the same in every iteration"
STATE_SCOPE = {
    # General
    "general": (EVERY_STATE, "The project, its phases and its iterations themselves"),
    "team": (EVERY_STATE, "Who works on the project"),
    "firm": (EVERY_STATE, "The firm and the author"),
    "interface": (EVERY_STATE, "How Ridge looks and behaves on this computer and in this project"),
    "tools": (EVERY_STATE, "Tools; what they make follows the iteration it is made in"),
    "exports": (BY_STATE, "What is exported is the iteration shown"),
    "imports": (
        EVERY_STATE,
        "What is brought in (a scan's trees and buildings come into the iteration shown's phase)",
    ),
    "advanced": (EVERY_STATE, "Settings of the project and of this computer"),
    # Views: the site as surveyed, and tools for looking
    "point_clouds": (EVERY_STATE, "A fact of the site: the scans (what clearings hide of them is by iteration)"),
    "context": (EVERY_STATE, "A fact of the site: GIS layers and linked drawings, and how they are drawn"),
    "sections": (
        EVERY_STATE,
        "A tool for looking: the lines are the project's; what they cut is the iteration shown",
    ),
    "plans": (EVERY_STATE, "A tool for looking: as Sections"),
    "work_area": (EVERY_STATE, "A tool for looking"),
    "labels": (EVERY_STATE, "A tool for looking: the labels are the project's; their heights are the iteration's"),
    "dimensions": (
        EVERY_STATE,
        "A tool for looking: the dimensions are the project's; what they measure is the iteration's",
    ),  # fmt: skip
    "leaders": (
        EVERY_STATE,
        "A tool for looking: the leaders are the project's; where they point is the iteration's",
    ),
    # Geo
    "terrain": (
        EVERY_STATE,
        "A fact of the site: the DEM, its zones and Terrain Precision (the graded ground is each iteration's)",
    ),  # fmt: skip
    "operations": (BY_STATE, "Areas, Alignments, TINs and their settings and order (a name is one name everywhere)"),
    "grading": (EVERY_STATE, "The analyses' set-up is the project's; their results are each iteration's"),
    "soils": (EVERY_STATE, "A fact of the site: soil units and test pits"),
    "water": (BY_STATE, "Ponds and their water; the storm and its settings are the project's"),
    "wind": (
        EVERY_STATE,
        "The studies' set-up is the project's; a study's results are of the iteration it was run in",
    ),
    # Bio
    "timeline": (EVERY_STATE, "The year and the day shown"),
    "seasons": (EVERY_STATE, "The weather and the season's looks; snow lies on the iteration shown"),
    "planting": (BY_STATE, "Each plant: where it is, whether it is there, its species and its own size"),
    "planting_areas": (BY_STATE, "Each area: its outline, mix and settings"),
    "clearing": (BY_STATE, "Each clearing, its switch and its place in the list; the section's switch"),
    "habitat": (EVERY_STATE, "The pattern's settings are the project's; what it reports is the iteration shown"),
    # Anthro
    "hardscape": (BY_STATE, "Each hardscape: its line, settings, layers and stations"),
    "structures": (
        BY_STATE,
        "Each building: whether it is there, where it is, its parts' shapes (a linked "
        "architect's building is a linked file: placed once, for every iteration)",
    ),
    "objects": (
        BY_STATE,
        "Each object: where it is, its shape, whether it is there, whether it follows the ground "
        "(its Kind is the object's own: the same in every iteration)",
    ),
    # Lib
    "xsections": (LIBRARY, "Cross-sections"),
    "assemblies": (LIBRARY, "Assemblies"),
    "materials": (LIBRARY, "Materials"),
    "plant_species": (LIBRARY, "Species: what each is, its sizes, its model, a Forest's mix"),
    "textures": (LIBRARY, "Textures"),
    "vehicles": (LIBRARY, "Vehicles"),
}


def top_title() -> str:
    """The top caret's title in both apps (0.105.24, Fen 261222: "see where Ridge is titled at the absolute top?
    Could you add the version number after that, so I can always see what version is running?")."""
    from .. import __version__

    return f"{TOP_TITLE} {__version__}"


# (0.91.0: the search, Fen 261217; 0.96.0: the season beside the Year, Section, Work Area and Plan on their own row)
TOP_ROWS = ("toolbar", "phase_state", "year_season", "switches", "search")


def tab_of(key) -> str:
    """The tab a section is in (a sub-section: its parent's)."""
    while True:
        sec = next(x for x in SECTIONS if x.key == key)
        if not sec.parent:
            return next(t for t, keys in TAB_SECTIONS.items() if key in keys)
        key = sec.parent


def tab_sections(tab, app) -> tuple:
    """The top-level sections one tab shows in one app, in order."""
    return tuple(x for x in SECTIONS if not x.parent and app in x.apps and x.key in TAB_SECTIONS[tab])


TOOLBAR_LEFT = ("new", "open", "reload", "save", "save_as", "flatten", "close")
TOOLBAR_RIGHT = ("hud", "refresh")  # the HUD's toggle (0.16) left of Refresh
# 0.18.4 (Fen 261130): a bar of its own above General, always there, as tall as it needs: the icons
# at the left (the HUD first), the IFC's saved status in a few words after them, Refresh at the right
BAR_LEFT = ("hud", "new", "open", "reload", "save", "save_as", "flatten", "close")
BAR_RIGHT = ("undo", "redo", "refresh")  # 0.53 (Fen 261212): Undo and Redo just left of Refresh, in both apps
UNDO_KEY, REDO_KEY = (
    "Ctrl+Alt+Z",
    "Ctrl+Alt+Shift+Z",
)  # QGIS (its own Ctrl+Z is the layer's being edited); Blender: Ctrl+Z
TOOLBAR = ("refresh", "hud", "new", "open", "reload", "save", "save_as", "flatten", "close")
# 0.43 (Fen 261209): the Ridge menu in each app's top bar, described once: (heading, (entries)); an entry is an
# action's key (its label from LABELS), "tab:<key>" for a tab, or "-" for a line between. The same entries are the
# right-click menu's (on the map in QGIS, on objects in Blender's 3D View). menu_outline() is it as plain text.
MENU = (
    (
        "Project",
        ("new", "open", "reload", "-", "save", "save_as", "flatten", "-", "check_project", "check_fix", "-", "close"),
    ),  # (0.104.2: Check project, and Fix what it found)
    ("Go to", tuple(f"tab:{k}" for k, _l in TABS)),
    ("View", ("hud", "station_labels", "work_area_on", "sections_on")),
    ("Export", ("cad_export", "cad_refresh")),
    (
        "Help",
        (
            "help_manual",
            "help_whats_new",
            "help_shortcuts",
            "-",
            "sections_menu",
            "tabs_pie",
            "-",
            "help_report",
            "copy_diagnostics",
        ),
    ),  # (0.104.2: Manual, What's new, Shortcuts, Report a problem)
)
MENU_TOP = ("refresh", "undo", "redo")  # entries at the top of the menu itself, before the headings
CONTEXT_MENU = ("refresh", "hud", "station_labels", "-", *(f"tab:{k}" for k, _l in TABS))
TABS_KEY = "Alt+3"  # the pop-up menu: the tabs and their sections by the mouse (Ctrl+Shift+R until 0.105.30)


def menu_label(entry) -> str:
    from .texts import LABELS

    if entry.startswith("tab:"):
        return dict(TABS)[entry[4:]]
    return LABELS.get(entry, entry)


def menu_outline() -> str:
    """The Ridge menu as an indented plain-text bullet list (0.43: Fen asked for it, to edit)."""
    lines = ["- Ridge"]
    lines += [f"  - {menu_label(e)}" for e in MENU_TOP]
    for heading, entries in MENU:
        lines.append(f"  - {heading}")
        lines += [f"    - {menu_label(e)}" for e in entries if e != "-"]
    lines.append("- Right-click (on the map in QGIS, on an object in Blender)")
    lines += [f"  - {menu_label(e)}" for e in CONTEXT_MENU if e != "-"]
    return "\n".join(lines) + "\n"


SECTIONS_KEY = ""  # Ridge's sections by the mouse, numbered: no key since 0.105.30 (the pop-up menu lists them
# under their tabs); still in the Ridge menu's Help. It was Ctrl+Alt+R (Fen 261202; QGIS too 0.22: Fen 261203)
# Click for options (0.91.0, Fen 261217: "Ctrl Shift H available? Or Ctrl Shift T would be better"; until 0.91
# Ctrl+Alt+H, a switch): the key starts it; right click, Esc or any other key ends it
HUD_KEY = "Alt+`"  # (Ctrl+Shift+T until 0.105.30; the key under Esc)
ALL_SECTIONS_KEY = "Esc"  # (0.105.40: every section again, while one is shown alone)
STATE_TOOLS = ("new_state", "promote", "delete_state")  # icons to the right of the State dropdown
# A new iteration based on nothing of its phase (Fen 261201: "[Empty] in brackets so its clear its not
# a state"): the last choice of "Based on"
EMPTY_STATE = "__empty__"


def state_base_choices(state_list) -> list[tuple[str, str]]:
    """[(id, label)] a new iteration can be based on: each state of the phase, then [Empty]."""
    from .texts import LABELS

    return [(s["id"], s["name"]) for s in state_list] + [(EMPTY_STATE, LABELS["empty_state"])]


def _in_tab_order(sections) -> tuple:
    """The sections in their tabs' order (TAB_SECTIONS, the one place it is said: 0.104.2), each followed by its
    sub-sections in the order they are written; a section in no tab keeps its place at the end."""
    out, placed = [], set()

    def add(sec):
        out.append(sec)
        placed.add(sec.key)
        for child in sections:
            if child.parent == sec.key and child.key not in placed:
                add(child)

    by_key = {s.key: s for s in sections}
    for tab, _label in TABS:
        for key in TAB_SECTIONS.get(tab, ()):
            if key in by_key and key not in placed:
                add(by_key[key])
    for sec in sections:
        if sec.key not in placed:
            add(sec)
    return tuple(out)


SECTIONS = _in_tab_order(SECTIONS)
_NO_TAB = sorted(s.key for s in SECTIONS if not s.parent and not any(s.key in keys for keys in TAB_SECTIONS.values()))
assert not _NO_TAB, f"sections in no tab: {_NO_TAB}"  # (a new section must be put in a tab)
SECTION_KEYS = tuple(s.key for s in SECTIONS)

# 0.34 (Fen 261207: "Like section views has, can we have a ... checkbox toggle next to its top level carrot to turn
# on and off ... A master on and off switch for each"): what each section's own switch shows or hides, by role
# (naming.Names: a group, or a layer / Blender's objects of that kind). Terrain Analysis's switch turns its own
# analyses off (and back on as they were): ANALYSIS_SWITCHES. Terrain has Show terrain; Section Views its own.
# 0.42 (Fen 261209: "Terrain analysis should be checked off by default ... when a new project is made. If it was
# checked on when a project was saved it should stay on"): the sections whose switch is off until it is turned on
SWITCH_OFF_AT_FIRST = ("grading",)
SHOW_SWITCHES = {
    "operations": ("areas", "linears", "targets", "rail_preview", "stations", "station_labels", "profiles"),
    "grading": (),
    "point_clouds": ("group:surveys",),
    "hardscape": ("hardscape", "retaining_walls"),  # (0.35: a cross-section's retaining walls go with it)
    "structures": ("buildings",),
    "planting": ("plants", "ground_rings"),
    "planting_areas": ("planting_areas", "planting_area_plants"),
    "clearing": ("clearings",),
    "objects": ("group:entourage",),
    "context": ("group:context",),
    # 0.56 (Fen 261212: "the "Labels" carrot menu should also have a check box toggle Like the rest")
    "labels": ("spot_elevations",),
    "dimensions": ("dimensions",),  # (0.105.36)
    "leaders": ("leaders",),
    # 0.96.0 (Fen 261219: "Water needs a check box to turn it on and off"): its surfaces and flow lines
    "water": ("water", "water_flow"),
}

# A section whose caret's checkbox is one of its own settings, not a show/hide of roles (0.35, Fen 261207: "Terrain
# can also get a checkbox that would replace the show terrain check box under its carrot menu")
HEADER_CHECKS = {"terrain": "terrain_on"}
# Lists whose own caret also holds the picked item's settings, its buttons and, last, its Advanced; its sub-lists
# (Stations, Vertices) keep carets of their own after it (0.35, Fen 261207: "when the Operations carrot under
# terrain operations is closed, it should include the inputs and butts ... between operations and stations ...
# advances is a submenu of operations")
# 0.42 (Fen 261209: "Search list for CAD context drawing layers and Context list - all lists?"): the long lists
# have a search box over them in QGIS (Blender's lists have their own: the small arrow under a list)
SEARCH_LISTS = ("cad_layers", "context", "plants", "xsections", "assemblies", "assemblies_hardscape",
                "assemblies_planting", "cad", "plant_species")  # fmt: skip
# (0.42, Fen 261209, a screenshot: "the CAD settings should all go under the CAD carrot": the drawing's)
# (0.105.39, Fen 261223: "when I close the QGIS carrot in Blender, not all its settings are under the carrot, they
# should be": Context's QGIS layers too)
CARET_HOLDS_OPTIONS = ("operations", "cad", "context")
# Terrain Analysis's own, as each app has them
ANALYSIS_SWITCHES = ("cutfill", "analyses", "new_contours", "slope", "wetness")

# Buttons beside a field drawn as icons, not words (Fen 261123: a plus for New, a pencil for Edit),
# with each app's own standard icon; the label is the hover text.
FIELD_ICONS = {
    "profile_new": {"qgis": "/symbologyAdd.svg", "blender": "ADD"},
    "profile_edit": {"qgis": "/symbologyEdit.svg", "blender": "GREASEPENCIL"},
    "lib_assembly": {"qgis": "/symbologyEdit.svg", "blender": "GREASEPENCIL"},  # (0.40: to the Lib tab)
    "lib_material": {"qgis": "/symbologyEdit.svg", "blender": "GREASEPENCIL"},  # (0.44)
    # (0.105.23: a tree's Species is drawn in Blender, with its pencil to Lib › Plants)
    "lib_species": {"qgis": "/symbologyEdit.svg", "blender": "GREASEPENCIL"},
}


def units_line(project) -> str:
    """The project's coordinate system and length unit, as General shows them under its file name (0.104.2, the
    outside review of 0.102.0: they were only on hover in QGIS and not shown in Blender)."""
    if project is None:
        return ""
    unit = getattr(getattr(project, "length_unit", None), "name", "") or ""
    return f"EPSG:{project.epsg}" + (f" · {unit}" if unit else "")


def sections_for(app: str) -> tuple:
    """The sections one app draws ("qgis" or "blender"), in order (sub-sections included: each
    names its parent)."""
    return tuple(s for s in SECTIONS if app in s.apps)


def section(key) -> Section:
    return next(s for s in SECTIONS if s.key == key)
