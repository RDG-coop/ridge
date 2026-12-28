"""The panel's words (0.105.10, out of panel.py): every label (`LABELS`) and every hover text (`TIPS`), by key, the
same in both apps.
"""

from __future__ import annotations

from ..naming import Names
from .layout import HUD_KEY, REDO_KEY, REFRESH_KEY, TABS_KEY, UNDO_KEY

LABELS = {
    "replace_dem": "Replace DEM…",  # 0.105.25 (Fen 261222: "can we refresh with a new DEM")
    "update_plugin": "Update…",  # 0.105.24 (Fen 261222: updates "right in Ridge")
    "check_updates": "Check for updates",
    "draw_order_follow": "Follow the Layers panel (QGIS)",
    "clearing_labels": "Labels",
    "cloud_hide_draw": "Hide an area: draw it",
    "cloud_hide_selected": "Hide an area: the selected shape",
    "cloud_show_last": "Show the last hidden area again",
    "cloud_show_all": "Show all of it again",
    "soils_show_all": "Show soils",  # 0.40: Soils' switch inside its own section (QGIS)
    "lib_assembly": "Edit…",  # 0.40: the pencil beside an Assembly pulldown: to the Lib tab, that one selected
    "lib_back": "Back",  # 0.40: from the Lib tab to where the pencil was
    "all_sections": "All sections",  # (0.105.40: QGIS too; a section shown alone)
    "top_year": "Year",  # 0.40: the Timeline's years, in the Ridge caret
    "top_section": "Section",  # 0.40: Section Views' switch, in the Ridge caret
    "top_work_area": "Work Area",  # 0.56.3 (Fen 261213): the Work Area's switch, just right of Section
    "top_plan": "Plan",  # 0.96.0 (Fen 261219): Plans' switch, beside Section and Work Area on their own row
    "top_season": "Season",  # 0.96.0: the season's day (month and day) beside the Year
    "station_table": "All stations as a table…",  # 0.43 (QGIS)
    "sections_menu": "Sections by the mouse",  # 0.43: the Ridge menu's Help (0.105.30: no key of its own)
    "tabs_pie": f"Pop-up menu ({TABS_KEY})",
    "species": "Species",  # 0.43: a plant's species in Bio, its pencil to Lib › Plants
    "lib_species": "Edit…",
    "species_search": "Search",
    "species_changed_only": "Only those changed here",
    "species_push": "Save to office",
    "species_pull": "Update from office",
    "xsection_push": "Save to office",  # 0.43: the office library standard for cross-sections
    "xsection_pull": "Bring into project",
    "xsection_update": "Update from office",
    "work_area_on": "Work Area",  # 0.43
    "work_area_set": "Set from selected",
    "work_area_clear": "Clear",
    "work_area_draw": "Draw new…",  # 0.43.1
    "material_add": "Add a material",  # 0.105.11 (the standard list's +)
    "slope_break_add": "Add a slope class",  # 0.105.12
    "xsection_add": "Add a cross-section",  # 0.105.13
    "cad_link": "Link a CAD drawing…",  # 0.105.12
    "soil_pit_click": "Test pit by a click on the map",  # 0.105.11 (Soils, the standard list's +)
    "soil_pit_selected": "Test pit at the selected point",
    "clearing_outline": "Over the selected shape",  # 0.105.9 (the standard list's +)
    "clearing_draw": "Draw its outline",  # 0.105.15
    "clearing_hardscape": "Over hardscape (experimental)",  # 0.105.28: a clearing a hardscape, following it
    "clearing_from_faces": "From selected faces",  # 0.105.23 (Blender: a roof's faces, in one step)
    "work_area_property": "From the property boundary",  # 0.44 (Fen 261210): the + of the Work Area list
    "work_area_set_new": "From what is selected",
    "sections_on": "Sections",  # (0.71.0: renamed) 0.33 (Fen 261206): the section tools as a whole, on or off
    "show_section": "Show",  # 0.34: a section's own switch (its heading's checkbox)
    "rail_scope": "Preview",  # 0.34 (Fen 261207): the rail preview for the selected operations, or every one shown
    "line_style": "Line style",  # 0.33 (Fen 261206): the linework hub
    "line_weights": "Line weights",
    "from_scan": "From Ridge Points",  # 0.32 (Fen 261206); renamed 0.33
    "scan_file": "File",
    "scan_within": "Bring in within",  # 0.33 (Fen 261206); 0.100.0: trees and buildings
    "scan_trees_as": "Trees come in as",  # 0.105.23 (Fen 261222: "a default that can be changed")
    "scan_within_all": "All of the scan",
    "scan_within_project": "The project area",  # 0.100.0 (Fen 261220: "the main project DEM area")
    "scan_within_ground": "All the ground Ridge uses",
    "scan_buildings_as": "Buildings as",  # 0.100.0 (Fen 261220: "a simple mesh vs IFC as the default")
    "scan_as_light": "Light (one mesh each)",
    "scan_as_ifc": "Full IFC",
    "building_make_ifc": "Make IFC",
    "crop_project": "Crop project…",  # 0.100.0 (Fen 261220)
    "forest_mix": "Its mix",  # 0.102.0 (Fen 261220)
    "scan_again": "Bring in again",
    "scan_remove": "Remove what was brought in…",
    "scan_forget": "Let go of the file",
    "forest_even": "Even out the shares",
    "scan_area": "Export project area for Ridge Points…",  # 0.100.0 (Ridge Points' reply, 261220)
    "scan_min_height": "Least height",
    "scan_min_confidence": "Least confidence",
    "scan_show": "Show scanned trees as",
    "scan_show_plants": "Plants",
    "scan_show_points": "Points",
    "scan_show_both": "Both",
    "models_kept": "Plant models",  # 0.33.1 (Fen 261206): where Blender keeps them
    "models_offload": "Keep them in Ridge Files",
    # 0.33 (Fen 261206): RDG's soil carbon study in the soil system; 0.42 (Fen 261209): "SOCMA should have its own
    # carrot menu under Soils. Lets call the soils carrot menu under the main soils 'Soils (SSURGO)'"
    "soil_carbon": "SOCMA",
    "soils_ssurgo": "Soils (SSURGO)",
    "soil_carbon_on": "Soil carbon",
    "soil_carbon_fallback": "Existing land cover where the map has none",
    "soil_carbon_fallback_none": "Not counted",
    "soil_carbon_table": "Bring in the study's table…",
    "soil_carbon_read": "Read the study's map now",
    "soil_carbon_no_table": "The study's table isn't in the office library yet",
    "structure_add": "Add selected to building",  # 0.33 (Fen 261206): Structures
    "structure_none": "Select a building in the list first",
    "scan_choose": "Choose…",
    "scan_none": "No file chosen",
    "top_new_phase": "Add a phase",  # 0.105.39 (Fen 261223): the + beside each pulldown at the top
    "top_new_state": "Add an iteration",
    "scan_all": "Bring in all",  # 0.105.39 (Fen 261223)
    "scan_trees": "Bring in trees",
    "scan_buildings_bring": "Bring in buildings",
    "scan_buildings": "Buildings",
    "scan_check": "Check these",
    "scan_none_to_check": "Nothing to check",
    "readout_on": "HUD",
    "readout_selected": "The selected object",
    "readout_project": "The whole project",
    "readout_level": "Carbon figures",
    "readout_text_size": "Text size",
    "readout_background": "Background",
    "readout_opacity": "Background opacity",
    "popup": "Click for options",  # (0.91.0: until then "Pop-up menu", Fen 261217's name for the tabs' menu)
    "popup_on": "Click an object for its options",
    "phase": "Phase",
    "dimension_click": "Click its two points",  # 0.105.36: dimensions and leaders
    "dimension_again": "Place again",
    "leader_click": "Click its point, then its text",
    "leader_again": "Place again",
    "note_free": "Make free",
    "spot_click": "Click a point on the map",  # 0.45: spot elevations
    "spot_click_terrain": "Click on the terrain",  # 0.56 (Blender; QGIS's is spot_click)
    "spot_cursor": "At the 3D cursor",
    "spot_on_selected": "On the vertex or station selected",
    "hardscape_merge": "Merge where they meet",  # 0.46
    "hardscape_faces": "Faces",  # 0.78.0
    "panel_tolerance": "Panel tolerance",  # 0.78.0
    "hardscape_merge_distance": "within",
    "linked_layers": "Layers",  # 0.46 (0.71.0, Fen 261215: "change "its layers" to just layers")
    "context_add_selected": "Add the layer selected in the Layers panel",  # 0.90.0 (Fen 261217)
    "context_new": "New context layer…",
    "structure_labels": "Label structures",
    "structure_outline": "Show IFC outline",  # 0.91.0 (Fen 261217)  # 0.71.0 (Fen 261215)
    "building_select": "Select its objects",  # 0.71.0 (Fen 261215)
    "building_remove_part": "Remove selected from building",  # 0.105.35 (Fen 261223)
    "building_restore_parts": "Put back removed parts",
    "link_model": "Link an architect's IFC…",
    "building_new": "New building (empty, in the IFC)",  # 0.105.11 (Structures, the standard list's +)
    "linked_centre": "Put at the property's centre",  # 0.70.0 (Fen 261215)
    "habitat_work_out": "Work out again",  # 0.47
    "habitat_effect": "Habitat: before and after",
    "solar_work_out": "Work out again",  # 0.93.0 (Fen 261217: Solar Clearing); 0.105.15: worked out by itself
    "phases": "Phases",  # 0.45: General's list
    "phase_layouts": "Layout views (QGIS)",
    "phase_layouts_update": "Update layout phases",
    "phase_layouts_rebuild": "Rebuild stale terrain",
    "states": "Iterations",  # 0.45: General's list
    "edit_phase": "Edit phase",  # (Fen 261130: its name and date)
    "delete_phase": "Delete phase",  # (Fen 261201: a trash can right of the edit icon)
    "delete_state": "Delete iteration",
    "phase_date": "Date",
    "state": "Iteration",
    "start": "Starting terrain",
    "new": "New project…",
    "open": "Open project…",
    "refresh": "Refresh",
    "undo": "Undo",
    "redo": "Redo",
    "undo_on": "Ridge joins Blender's Undo",
    "hud": "Click for options",  # (0.91.0; 0.29, Fen 261205: "The other thing is the pop up menu")
    "save": "Save IFC",
    "save_as": "Save IFC as…",
    "office_crs": "CAD coordinate system (EPSG)",  # 0.43 (ridge_core.officecrs)
    "cad_export": "Export linework (DXF)…",
    "imports": "Import",
    "ifc_import": "Import an IFC…",  # 0.94.0
    "cad_refresh": "Refresh export",
    "reload": "Reload",
    "close": "Close project",
    "promote": "Promote to Base",
    "flatten": "Export…",
    "update_start": "Update",
    "update_previous": "Rebuild the previous phase, then refresh this one",
    "update_all": "Rebuild all earlier phases, then refresh this one",
    "update_later": "Refresh this and all later phases",
    "new_phase": "New phase…",
    "new_state": "New iteration…",
    "show_terrain": "Show",
    "show_start": f"Show {Names.STARTING.lower()}",
    "show_end": f"Show {Names.ENDING.lower()}",
    "show_contours": "Show contours",
    "property_only": "Only on the property",
    "terrain_advanced": "Advanced (Terrain)",
    "terrain_operations": "Terrain Operations",
    "planting_areas_list": "Planting Areas",
    "hardscape_stations": "Stations",
    "inside_list": "TIN Inside Area",  # (0.80.0, Fen 261216: "TIN Inside Area"; "Inside" until then)
    "sides_list": "TIN Outside Area",  # (0.80.0) an Area's; an Alignment's is "TIN On Sides" (LABELS["sides_linear"])
    "sides_linear": "TIN On Sides",
    "area_mix": "Plants",
    # 0.105.28 (Fen 261222): raster layers of the QGIS project, draped on the ground; 0.105.39 (Fen 261223: "QGIS
    # Rasters should be its own carrot, could this also just be rasters"): named Rasters, a caret of its own
    "rasters": "Rasters",
    "rasters_update": "Update pictures",
    "cad": "CAD",  # linked drawings, under Context (0.19, Fen 261201)
    "conflicts": "Conflicts",  # Working Together (0.21, Fen 261202: "flag in the moment and also have a list")
    "your_name": "Your name",
    "firm_Name": "Firm",
    "firm_Address": "Address",
    "firm_Phone": "Phone",
    "firm_Email": "Email",
    "firm_Website": "Website",
    "firm_Author": "Author",
    "conflict_mine": "Use mine",
    "conflict_theirs": "Keep theirs",
    "edit_anyway": "Edit anyway",
    "get_changes": "Get their changes",
    "context_list": "QGIS",  # Context's layers from QGIS, under their own caret beside CAD's (Fen 261202)
    "set_balance_box": "Set balance box from selection",
    "balance_within": "Balance within box",
    "balance_preview": "Preview the four tries",
    "empty_state": "[Empty]",  # a new iteration with none of its phase's elements (0.19.1)
    "cad_layers": "Drawing layers",
    "cloud_hidden": "Hide Areas",
    "cad_reread": "Read the drawing again",
    "line_widths": "Line widths",
    "operations_list": "Operations",  # the list's own caret inside Terrain Operations (Fen 261123)
    "add_tin": "TIN…",
    "add_area": "Area",
    "add_linear": "Alignment",
    "add_wall": "Retaining wall",
    "use_as_defaults": "Use these as my defaults",
    "perf_test": "Run performance test",  # (0.82.0, Fen 261216)
    "perf_lidar": "Include lidar points",
    "perf_csv": "Save as spreadsheet…",
    "perf_stop": "Stop the performance test",
    "rail_preview": "Rail preview",
    "terrain_mode": "Terrain Mode",  # Fen 0.9.0
    "start_dem": "DEM (survey)",
    "terrain_precision": "Terrain Precision",
    "preset_save": "Save as preset…",
    "preset_apply": "Preset",
    "preset_choose": "Choose a preset…",
    "rebuild_due": "Changed: Refresh rebuilds this ground with it",  # (0.82.0: no Apply and rebuild terrain)
    "lidar_cloud": "Lidar points",  # 0.77.0
    "graded_ground": "Graded ground",  # (0.85.0, Fen 261217: options to trial side by side)
    "graded_ground_due": "Changed: Refresh meshes the graded ground this way",
    "graded_longest": "Longest edge",  # (0.86.0: Meshed once, quality)
    "graded_tolerance": "Graded ground tolerance",  # (0.87.0)
    "graded_band": "Band beside the design",  # (0.92.0)
    "show_boundaries": "Show boundaries",  # (0.81.0, Fen 261217) the project area and property in use, outlined
    "zone_property": "Property boundary",  # (0.80.0, Fen 261217: in Terrain Precision, under Lidar points)
    "zone_area": "Project area",
    "contour_snap": "Contour offset below level",  # 0.77.0 (Fen 261216)
    "rail_toggle": "Rail Preview",  # Fen 0.9.0: one toggle (Rough and Precise were alike)
    "station_labels": "Station Labels",  # Fen 261122: the stations' labels on and off
    "grading_limit": "Limit of Grading",  # 0.60.2 (Fen 261214): the overall limit of grading on and off
    "vertex_labels": "Vertex Labels",  # 0.33.4 (Fen 261207): each vertex's elevation and slopes, in purple
    "vertices": "Vertices",  # 0.33.4: a Linear's vertices, under its stations
    "vertex_even": "Straight grade between them",
    "canopy_outline": "Canopy outline",  # 0.105.26 (QGIS): the trees' crowns as one shape
    "plant_labels": "Show plant labels",  # Fen 261125/261201: the plants' labels on and off, above the list
    "plant_opacity": "Opacity",  # 0.105.22 (Fen 261222: "a universal opacity setting ... from 0 to 100")
    "plants_live": "Update as you change them",  # Fen 261130: in Planting's and Planting Areas' Advanced
    "landfx_import": "Import LandFX template…",  # 0.83.0: in Planting › Advanced
    "landfx_export": "Export plants for LandFX (.dxf)…",
    "plants_advanced": "Advanced",
    "plants_lib_advanced": "Advanced",
    "section_cut_plants": "Cut plants",  # 0.81.0 (Blender)
    "section_fill_plants": "Fill cut trunks",  # 0.105.18 (Blender)
    "timeline": "Timeline",
    "timeline_on": "Show growth",
    "timeline_max": "Years",
    "season": "Season",
    "model_library": "Plant model library",  # Blender (0.25): models worked on once, kept for everyone
    "plant_options": "Plant options",  # the picked plant's options, under a caret of their own (0.25)
    "plant_by_distance": "By distance",  # Blender: the distances and levels, closed until wanted (0.25)
    "plant_variety": "No two alike",  # Blender: each plant's own turn and size (0.25)
    "plant_models_light": "Complex models",  # Blender: lighter copies, seasons by material (0.25)
    "plant_library": "Plant Visualization",  # (was "Plant library" until 0.24.1, Fen 261204)
    "office_library": "Office plant library",  # 0.23 (Fen 261203): RDG's, on the shared drive
    "plant_filter": "Find plants",
    "library_choose": "…",
    "symbols_choose": "…",
    "plant_models": "Models",
    "grade_vertices": "Stations at every vertex",
    "grade_new_vertices": "Add stations to new vertices",
    "reverse_alignment": "Reverse direction",
    "area_inside": "Spots and break lines inside",  # 0.59.0 (Fen 261213: "TIN inside an Area")
    # 0.61.0 (Fen 261214: "Spots and break lines inside area didnt allow me to draw in Blender or QGIS"): each goes
    # straight into drawing
    "area_spot": "Add a spot",
    # 0.61.0 (Fen 261214): Blender's bar when the IFC was saved elsewhere (QGIS's message bar says it already)
    "disk_changed": "The file was saved elsewhere since you opened it",
    "disk_reload": "Reload",
    "disk_keep": "Keep working",
    "area_break": "Draw a break line",
    "profile_view": "Profile view…",  # QGIS: its own elevation profile along the Linear (Blender: later)
    "add_target": "Target line",
    "terrain_display": "Terrain display",
    "profile_new": "New…",  # Civil 3D's names (Fen 0.9.1): a profile is the vertical design
    "profile_edit": "Edit…",  # beside the Cross-section dropdown (Fen 261122), drawn as icons (FIELD_ICONS)
    "stations": "Stations",
    "station_add": "Add station…",
    "station_click": "Add by clicking",
    "station_remove": "Remove",
    "contour_interval": "Contour interval",
    "block_tiles": "Terrain display block (tiles per side)",
    "cutfill_section": "Cut and Fill Analysis",
    "analyses_section": "Cut and Fill by Elevation",
    "balance_section": "Balance Cut and Fill Volumes",
    "testing": "Testing",
    "ar": "Augmented Reality",  # 0.26 (Fen 261204)
    "ar_ifc": "Trimmed IFC for a site AR app…",
    "ar_usdz": "USDZ for iPhone or iPad…",
    "ar_size": "Size",
    "ar_usdz_from_blender": "The USDZ for Apple's own AR viewer is written from Blender (it holds the model as "
    "Blender draws it)",
    "ar_apps": "Site apps that read the IFC: GAMMA AR first, Trimble SiteVision second",
    "test_values": "Assign random believable values to plants",
    "view_check": "Check the view (Blender)",
    "vary_values": "Randomize each species around these defaults",
    # Planting's open menu, the plan first (0.22, Fen 261203)
    "landfx_plan": "Plants from a LandFX plan (.dwg or .dxf)…",
    "landfx_template": "Plant sizes from a Processed Template…",
    "landfx_exports": "Plant sizes from the four LandFX exports…",
    "cutfill_against": "Measured against",
    "balance_uses": "Uses",
    "cutfill": "Show cut and fill",
    "new_contours": "New Contours",
    "new_contours_on": "Show new contours",
    "new_contours_start": "From",
    "new_contours_end": "To",
    "new_contours_baseline": "Baseline contours",  # (0.88.0)
    "new_contours_variance": "Variance",
    "new_contours_moved": "Moved at least",
    "new_contours_extent": "Show extent of grading",  # 0.82.0 (Fen 261217): the Limit of Grading switch, here too
    "slope": "Slope Analysis",
    "wetness": "Wetness Index",
    "wetness_on": "Show the wetness index",
    "wetness_storm": "Design storm",
    "wetness_depth": "Storm depth",
    "wetness_show": "Show",
    "wetness_run": "Work it out",
    "wetness_export": "Export GeoTIFF…",
    "contours_overlay": "Contours Overlay",
    "soils": "Soils",  # 0.27 (Fen 261204)
    "soils_import": "Bring in the soil survey (SSURGO .gdb)…",
    "soils_from_qgis": "The soil survey is brought in from QGIS (it reads the state's SSURGO .gdb)",
    "soils_none": "No soils yet: bring in the soil survey, or add a test pit",
    "soil_crossings": "Lines where grading crosses a horizon",
    "soil_colour_cuts": "Color cuts by soil horizon",
    "earth_depth": "Earth depth",  # 0.33 (Fen 261206): with Soils off, the ground is still closed this deep
    "clearing": "Clearing",
    "clearing_add": "Add a clearing over the selected outline",
    "clearing_phase": "Phase",
    "soil_lines": "Show soil lines",  # 0.31 (Fen 261205): just under Soils' own checkbox
    "objects_labels": "Show labels",  # 0.58.0 (Fen 261213): above the Entourage list, off until asked for
    "soil_labels": "Show soil labels",
    "soils_key_detailed": "Other horizons",  # (0.35: those in no group; 0.33's "Detailed" listed every one)
    "soils_key": "Key",  # 0.31: every colour the soils use, each adjustable
    "soils_info": "Info",  # 0.31: all of Soils' text, at the bottom
    "soil_pit_here": "Add a test pit",
    "soil_blend": "Blend between soils over",
    "soil_volumes": "Cut by horizon",
    "sections": "Sections",  # 0.26 (Fen 261204; 0.71.0: "rename section views to "Sections"")
    "plans": "Plans",  # 0.71.0
    "plan_draw": "Draw new…",
    "water": "Water",
    "seasons": "Seasons",
    "textures": "Textures",
    "vehicles": "Vehicles",
    "vehicle_new": "New vehicle",
    "terrain_texture": "Texture",
    "terrain_material": "Material",
    "anti_tiling": "Break up the repeats",
    "season_looks_where": "Each season's material: Bio › Seasons › The ground through the year",
    "texture_fetch": "Download it",
    "texture_fetch_used": "Download every texture this project uses",
    "snow_fetch": "Get winter weather (Daymet)…",
    "snow_piles_clear": "Take the pile areas away",
    "snow_pile_draw": "Draw a pile area…",
    "snow_pile_selected": "A pile area from what is selected",
    "ponds": "Ponds",
    "wind": "Wind",
    "wind_studies": "Wind studies",
    "wind_summer": "Summer study (in leaf)",
    "wind_winter": "Winter study (bare)",
    "wind_year": "The whole year's study",
    "wind_find": "Find stations nearby",
    "wind_read": "Read the station's record",
    "wind_run": "Run the study",
    "pond_draw": "Draw round it…",
    "pond_selected": "From what is selected",
    "water_work_out": "Work out the water",
    "water_site": "Work out the whole site",
    "water_show": "Water from",
    "water_swmm": "Run SWMM (the storm over time)",
    "plan_work_area": "From the work area",
    "plan_selected": "From what is selected",
    "plan_camera": "Look down on it",
    "section_pdf": "Export PDF…",
    "section_dxf": "Export DXF…",
    "section_paper": "Paper",
    "section_flip": "Face the other side",
    "section_redraw": "Draw its line again",
    "section_profile": "Open in Elevation Profile",
    "section_cut": "Cut the view here",
    "section_uncut": "Stop cutting the view",
    "section_camera": "Look through the section camera",
    "assembly_duplicate": "Duplicate",  # 0.30 (Fen 261205): "creates a new one, if people want to fork"
    "assemblies": "Assemblies",  # 0.26 (Fen 261204): named build-ups, shared by what uses them
    "assembly": "Assembly",
    "assembly_own": "(its own layers)",
    "own_layers": "Its own layers",  # 0.43
    "assembly_from_own": "Make an assembly of its layers",  # 0.43: then edited in Lib > Assemblies
    "assembly_push": "Save (office)",  # 0.33 (Fen 261206: his words, buttons at the top of edit mode)
    "assembly_save": "Save (local)",
    "assembly_close": "Close without saving",
    "assembly_refresh": "Refresh from office",
    "assembly_pull": "Bring into the project",
    "assembly_edit": "Edit",
    "assembly_delete": "Delete",
    "assembly_layers": "Layers",
    "assembly_remove": "Remove from this project",
    "assembly_starter": "Add Ridge's starter set",
    "section_new_middle": "Through the middle of the model",
    "section_new_draw": "Draw its line",
    "section_new_cursor": "At the 3D cursor, across the view",
    "section_new_selected": "Along the selected line",
    "assembly_new_hardscape": "New hardscape assembly",
    "assembly_new_planting": "New planting assembly",
    "ground": "Ground treatment",
    "ground_radius": "Ground radius",
    "ground_none": "(none)",
    "elevation_colours": "Color by elevation",
    "elevation_advanced": "Elevation colors",
    "elevation_reset": "Ridge's colors again",
    "terrain_on": "Show terrain",
    "contour_labels": "Contour labels",
    "contours_major": "Major contours",
    "contours_minor": "Minor contours",
    "contour_labels_major": "Major labels",
    "contour_labels_minor": "Minor labels",
    "terrain_show": "Show",  # 0.29 (Fen 261205): a row like the others, Ending or Starting
    "terrain_show_end": Names.ENDING.split()[0],
    "terrain_show_start": Names.STARTING.split()[0],
    "analyses_on": "On: shown, and run again at each Refresh",
    "slope_on": "Show slopes",
    "slope_breaks": "Breaks",
    "cutfill_threshold": "Smallest change shown",
    "copy_diagnostics": "Copy diagnostics",
    "help_manual": "Manual",
    "check_project": "Check project",
    "check_fix": "Fix what Check project found",
    "help_whats_new": "What's new",
    "help_shortcuts": "Shortcuts",
    "help_report": "Report a problem",
    # the lists' toolbar (every list, both apps)
    "list_add": "Add",
    "list_open": "Open a file…",
    "list_up": "Move up",
    "list_down": "Move down",
    "list_remove": "Remove",
    # the Add terrain analysis dialog (both apps)
    "analysis_title": "New terrain analysis",
    "analysis_name": "Name",
    "analysis_area": "Area",
    "analysis_baseline": "Baseline (optional)",
    "analysis_feature": "Its feature",  # (Fen 261130: what the second dropdown is)
    "analysis_draw": "Draw on map",  # (Fen 261130: no layer needed first; 0.25: its own choice under +)
    "analysis_from_layer": "Select a layer…",  # 0.25 (Fen 261204): the + offers these two
}

# Hover text for every control (RDG rule 0.8.5: every button says what it does, and its shortcut).
PLANT_STATUS_TIP = (
    "Existing: there already. New: planted in this phase. Kill: left standing, dead (a snag). Remove: taken out"
)

TIPS = {
    "cloud_hide_draw": "Draw an outline, corner by corner: this point cloud's points inside it are not drawn. As "
    "many as you like; the scan's file is never changed",
    "cloud_hide_selected": "This point cloud's points inside the selected shape are not drawn (Blender: a closed "
    "curve or a mesh of yours; QGIS: a selected polygon in any layer). The shape itself is not kept: its outline is",
    "cloud_show_last": "The area hidden last is shown again",
    "cloud_show_all": "Every hidden area of this point cloud is shown again",
    "clearing_labels": "The clearings' labels in the view: a solar banana's months and hours. Off, none of them "
    "is drawn; the lines stay. The project's, in both apps",
    "draw_order_follow": "QGIS draws in the order of its Layers panel, as it does without Ridge: drag layers there "
    "to say what is over what. Ridge no longer puts its layers in the draw order below (the list is greyed), nor "
    "its grading lines and the work area's mask on top. Kept with this QGIS project",
    "replace_dem": "Another survey of the same ground in place of the project's DEM (a newer one, or the same one "
    "made again on another grid): Ridge says what it covers and how far its heights are from the ground now, then "
    "rebuilds the starting terrain from it and regrades every phase. The design is not changed. Locate DEM… is for "
    "the same file moved",
    "update_plugin": "Install the newer Ridge from RDG's plugin repository with this app's own updater (Blender: its "
    "extensions; QGIS: its plugin manager, on the Upgradeable tab). Save first: the app is restarted afterwards",
    "check_updates": "Once a day, in the background, read RDG's plugin repository's public listing to see whether a "
    "newer Ridge is there, and say so at the top of the panel. Nothing about you, this computer or the project is "
    "sent. Kept on this computer",
    "context_add_selected": "Adds the vector layer selected in QGIS's Layers panel to the project as context",
    "context_new": "Makes a new layer of points, lines or polygons to draw in; once its edits are saved it is a "
    "context layer of the project",
    # 0.89.1 (Fen 261217: "add tool tips for anything that doesnt have"): the buttons under a row's settings
    "detail_here": "Draws the plants within reach of the 3D cursor in full detail, whatever the display level",
    "export": "Writes the analysis as a report file (its table, its settings and what it was measured against)",
    "preview": "Shows the report here before it is written to a file",
    "run": "Works the analysis out now, against the terrain chosen above",
    "reseed": "Scatters the plants afresh: the same mix and spacing, other places",
    "unlock": "Lets these values be typed here; until then they are the plant schedule's",
    "material_preview": "Shows the material's pattern at true scale",
    "tin_downsample": "Turns the selected curves into polylines with a point every so often, so they can be breaks",
    "tin_inputs": "Adds breaks and spots to this TIN from the lines and points of layers you choose",
    "library_export": "Writes one of the office library's tables to a .csv file, to edit in a spreadsheet",
    "phase_layouts": "Keep read-only QGIS layer groups and Map Themes for the ticked phases and iterations, so Print "
    "Layouts can show multiple phases or options side by side or as overlays. Kept with this QGIS project",
    "phase_layouts_update": "Sync the ticked layout groups and their Ridge Map Themes now",
    "phase_layouts_rebuild": "Regrade any out-of-date layout phases/iterations, then sync their layout groups",
    "library_import": "Reads a .csv table back into the office library; rows with the same name are replaced",
    "library_landfx_tables": "Reads LandFX's exported tables into the office library (plant names and sizes)",
    "library_open": "Opens the office library's folder on this computer",
    "library_save": "Copies this project's species, with their values, into the office library",
    "library_schedule": "Reads a plant schedule (a spreadsheet of species and sizes) into the office library",
    "library_take_newer": "Replaces this project's values with the office library's where the library's are newer",
    "landfx_import": "Reads plant sizes from a LandFX Processed Template",
    "landfx_export": "Writes the plants as a .dxf LandFX can read (their places and species)",
    "perf_stop": "Stops after the mesh now being measured; what was measured so far stays in the table",
    "assemblies_filter": "Shows only the assemblies whose name or materials hold what you type",
    "season_date": "The day of the year shown, typed as a date (the slider below moves it too)",
    "rail_scope": "Rail preview for the operations selected in the list, or for every operation shown",
    "show_section": "This section on or off altogether (its settings are kept): off, nothing of it is shown and "
    "nothing of it is counted in the HUD. Hardscape off: the terrain whole under it. Terrain Operations off: "
    "the ground before the operations (the starting terrain). Terrain Analysis: its analyses off, and back on "
    "as they were",
    "xsection_push": "Write this cross-section to the office library (over the office's of this name), so other "
    "projects can use it",
    "xsection_pull": "Bring the office library's cross-section into this project (over this project's of that name)",
    "species_plant": "This plant's species: another one moves it to that species (where it stands and its own "
    "values stay). A Forest's tree moved to a species of its own is drawn as that species from then on",
    "species": "The species these plants are: what it is (sizes, ages, colors, model) is edited in Lib › Plants "
    "(the pencil)",
    "lib_species": "Open this species in the Lib tab (Back returns here)",
    "species_changed_only": "Only the species with values set in this project (marked •)",
    "species_push": "Write this species' values to the office plant library (the project's win where they differ)",
    "species_pull": "Take the office plant library's newer values for this species (values set here are kept)",
    "station_table": "Every station of this Alignment in one table: a row a station, a column a setting "
    "(elevation, slopes, cross-section, fillet …); each cell typed in is changed at once, as in the panel",
    "plans_on": "Cut the model at the plan whose dot is on: what it passes through drawn as lines",
    "work_area_on": "Draw the terrain, lines, points and context only inside the work area (display only: "
    "nothing is cut or left out of the design; off, everything is drawn)",
    "work_area_set": "The work area from what is selected: a closed shape in any layer or object (the property "
    "line, a polygon drawn for it). Kept with the project, so both apps show the same one",
    "work_area_clear": "No work area: everything is drawn",
    "material_add": "Add a material: a copy of the one selected, to change its look",
    "cad_link": "Link a DWG drawing: read from its file (never changed), and again whenever the file changes",
    "section_new_middle": "A section line through the middle of the model, across it: move and turn it after",
    "section_new_draw": "Draw the section's line: its two ends (QGIS: on the map; Blender: in the view)",
    "section_new_selected": "A section along the line selected (its first and last points)",
    "xsection_add": "A cross-section more: a copy of the one picked (or a plain 6 ft base with 1:3 slopes), under a "
    "free name; its base, pieces and slopes in its options",
    "slope_break_add": "A slope class more, steeper than the last: its break and color in its options",
    "soil_pit_click": "A test pit where you click (Blender: at the 3D cursor), starting as the soil survey's "
    "horizons there: type over them below",
    "soil_pit_selected": "A test pit at the point selected (in any layer), starting as the soil survey's "
    "horizons there",
    "clearing_draw": "Draw the clearing's outline, corner by corner (any shape): double-click, right-click or "
    "Enter to finish. Reshape it after: QGIS, its layer's own editing (Refresh applies it); Blender, Tab on it",
    "vehicle_new": "A new vehicle, a copy of the passenger car: change its name and lengths",
    "clearing_hardscape": "Experimental. A clearing for each hardscape of this iteration that has none yet: its "
    "outline is the hardscape's and 5 ft more (its Buffer, in its options), and follows it at every Refresh. Each is "
    "a row of its own: its checkbox switches it, and made Solar it has its own sun",
    "clearing_from_faces": "A solar clearing on the faces selected in Blender's view (one or more of a roof's, in "
    "Edit Mode or with its faces selected): its outline and its slope are theirs, and their building is not counted "
    "as its shade. QGIS has no faces to pick",
    "clearing_outline": "A clearing over an outline: Blender, the selected closed shape; QGIS, the selected polygon "
    "in any layer. The plant types it clears, and its phase, are in its options",
    "work_area_draw": "Draw the work area's outline: QGIS, click its corners on the map (double-click to finish); "
    "Blender, a rectangle to reshape in Edit Mode, then + › From what is selected",
    "work_area_property": "A work area from the property boundary: the polygons of the context layer named "
    "property (or boundary)",
    "work_area_set_new": "A work area from what is selected: a closed shape in any layer or object",
    "plans": "Plans (0.71.0): an outline and an elevation; the model cut there and looked down on",
    "terrain_texture": "The terrain's look: None (Ridge's plain color); Material (one material: Ridge's photo-real "
    "textures at their real size, or any material of yours in the .blend); By the season (a material for each: "
    "green-up, leaf fall, dormant, the thaw, on the dates in Bio › Seasons). Drawn in Blender's Material and "
    "Rendered views; Ridge's textures are downloaded the first time they are used",
    "terrain_material": "The terrain's material: one of Ridge's textures (laid at its real size) or one of your own "
    "materials in the .blend (the terrain has a UV map in metres, so a material mapped by UV keeps its size)",
    "season_material": "The terrain's material from this day on: Ridge's textures blend into the next over two "
    "weeks; a material of your own switches on the day",
    "anti_tiling": "Break up the repeats of Ridge's textures: each patch of ground takes the texture shifted and "
    "turned at random, blended softly into the plain one, so no grid of repeats shows",
    "texture_fetch": "Download this texture into the office library's Textures folder (Poly Haven, CC0; about 4 MB)",
    "texture_fetch_used": "Download every texture the project uses that isn't in the library yet",
    "snow_fetch": "Fetch the site's typical winter from Daymet (Oak Ridge National Laboratory): the snow on the "
    "ground each day of the last 10 years, its median kept with the project. It sends the site's latitude and "
    "longitude to daymet.ornl.gov, only when you press this",
    "snow_piles_clear": "Take every pile area away: the cleared snow is piled beside each hardscape again",
    "snow_pile_draw": "Draw an area the cleared snow is piled on (a rectangle)",
    "snow_pile_selected": "An area the cleared snow is piled on, from a closed shape selected in any layer or object",
    "pond_draw": "Draw round the pond (a rectangle): its water is the low spot inside, filled",
    "wind": "Wind over the site: NOAA's hourly record at the nearest station, and studies run by OpenFOAM",
    "wind_studies": "Each study a season of the site's wind, run by OpenFOAM, one case for each direction the wind "
    "rose says matters; its results in its options and drawn as a heat map (its eye)",
    "wind_summer": "A study of the summer months (May to September): the trees in leaf",
    "wind_winter": "A study of the winter months (December to March): the trees bare (evergreens in leaf); with wind "
    "chill",
    "wind_year": "A study of the whole year",
    "wind_find": "Find NOAA's stations nearest the site (sends NOAA nothing about the project: their list is read, "
    "then the nearest worked out here); the nearest with the most complete record is picked, another can be chosen",
    "wind_read": "Read the station's hourly record for the years given from NOAA (only the station's id and the "
    "years "
    "are sent), kept in Ridge's cache folder",
    "wind_run": "Run the study: OpenFOAM, one case for each direction (minutes each at Draft, an hour or more at "
    "Fine: run it overnight). Directions already run on the same design are not run again",
    "pond_selected": "A pond round what is selected: a closed shape in any layer or object (the basin's outline)",
    "water_show": "Where the water comes from: the whole site (the design storm falls everywhere; every low spot "
    "fills and spills on its own) or the ponds you draw (each its own storm or level, outlet and SWMM run)",
    "water_site": "The design storm on the whole site (Terrain Analysis › Wetness Index): every low spot fills from "
    "what runs into it, upstream first, and what it can't hold runs down into the next or off the site. No pond need "
    "be drawn",
    "water_work_out": "Work out every pond's water on the ground of the iteration shown: where each spills, the "
    "storm's "
    "level, its storage table, and where the water goes from it",
    "water_swmm": "Write the ponds as an EPA SWMM model and run it: the storm hour by hour through their outlets and "
    "over their banks (its highest water, its peak flows). The model is kept in the project's cache folder for EPA "
    "SWMM itself",
    "plan_draw": "Draw the plan's outline: QGIS, a rectangle dragged on the map; Blender, a rectangle drawn in the "
    "3D view",
    "plan_work_area": "A plan over the work area in use",
    "plan_selected": "A plan over what is selected: a closed shape in any layer or object",
    "plan_camera": "Look straight down on the plan through a camera of its own (Blender)",
    "sections_on": "The section tools as a whole: off, no section line, cut or camera is shown and the model is "
    "whole; on, each section as its own switches say",
    "line_style": "Styled: each kind of line in its color, weight and dashes, wider as the view zooms out. Plain: "
    "Blender's own thin lines, always visible",
    "line_weights": "Each kind of line's weight, for this project (everyone on it sees the same): in QGIS and on "
    "the page in mm, in Blender times Line widths",
    "scan_file": "Ridge Points' GeoPackage for this site (<site>_points.gpkg; <site>_pcc.gpkg from before its 0.7): "
    "what it found in the scan",
    "top_new_phase": "Add a phase (it starts from the ending terrain of the phase before it)",
    "top_new_state": "Add an iteration: a copy of an iteration to try changes in. It is based on the Base "
    "unless you choose another",
    "scan_all": "Everything Ridge Points found, in one go: its buildings, then its trees, each as the settings above "
    "say. Brought in again, what you changed here is left as it is",
    "scan_trees": "Each tree it found (within the outline, as tall and as sure as set above) as an existing plant "
    "(type Tree, species Unknown tree) at its trunk, with its height and canopy; brought in again, a tree you have "
    "not changed is updated and one you have is left as it is",
    "scan_buildings_bring": "Each building it found as an existing building: walls drawn from the outside in (6 in "
    "wood frame) up to the roof's underside, the roof's faces (8 in roofing) and the steps between them, windows "
    "and doors; brought in again, a building you have not changed is redrawn and one you have is left as it is. "
    "They are listed in Structures",
    "scan_buildings": "The buildings brought in from the scan; select one to see it and to have a phase demolish it",
    "scan_trees_as": "The species the scan's trees are brought in as: by default a Forest made for them (its mix in "
    "Lib › Plants); any species of the project can be chosen, and renamed like any other. Trees already brought in "
    "stay as they are",
    "scan_within": "Only the trees and buildings inside it are brought in: all the ground Ridge uses (the "
    "surroundings too; the default), the project area (the main DEM's ground), all of the scan, or a context "
    "layer's outline (the property, say). What is left out is said",
    "scan_buildings_as": "Light: each building one mesh, its outside alone: walls and roof with no thickness, "
    "meeting in one edge, one color (quick to bring in, draw and cut; Make IFC on a building later builds it "
    "whole). Full IFC: every wall, roof face, window and door its own "
    "IFC element, as Bonsai builds them",
    "forest_even": "Give every species of the mix the same share",
    "scan_again": "Read the file again and bring in its trees and buildings: the unchanged ones updated, new ones "
    "added, those now left out taken out, the ones changed here kept; one report",
    "scan_remove": "Take out every tree and building that came from Ridge Points (it asks first, with how many; "
    "those changed here can be kept). One step of Undo brings them back",
    "scan_forget": "No file chosen any more (what was brought in stays)",
    "crop_project": "Draw a rectangle from its centre, then choose a new file: the project cropped to it is written "
    "there (the ground, point clouds as cropped copies, plants, buildings and context outside taken out; design work "
    "kept and listed) and opened. This project and its files stay as they are",
    "scan_area": "The project area as a GeoPackage (<project>_area.gpkg, layer area): open it in QGIS and choose it "
    "as Ridge Points' Boundary, so it finds trees and buildings only there",
    "building_make_ifc": "Build the picked light buildings whole in IFC: each wall, roof face, window and door its "
    "own element (Bonsai edits them); their name, phase and source kept",
    "scan_min_height": "Trees shorter than this are left out",
    "scan_min_confidence": "Trees the scan was less sure of than this (0 to 1) are left out",
    "scan_show": "A tree brought in from the scan drawn as its plant (its points hidden), its points (its plant "
    "hidden), or both",
    "models_offload": "On (as it starts): each Complex plant model is kept once, with its pictures, in the “Ridge "
    "Files › Plant models” folder beside the IFC and this file links it, so the .blend stays small and the "
    "project's folder has everything; a .blend copied without its Ridge Files shows Simple models. Off: the models "
    "are kept in this .blend (each model once, however many species show it), for a .blend sent on its own",
    "soil_carbon_on": "Work out what the design does to the carbon held in the soil, long term, from RDG's study "
    "(Land Cover-Adjusted Soil Organic Carbon Mapping for Massachusetts): each phase's change in CO2e, with its 95% "
    "range, here and in the HUD",
    "soil_carbon_fallback": "What grows now where the study's map has nothing (outside Massachusetts, or before "
    "the map is read): counted as this, or not counted",
    "soil_carbon_table": "Choose the study's GeoPackage (mapunit_landcover_SOC_result_metadata.gpkg): its carbon "
    "for each soil and land cover is kept in the office library (SoilCarbon.csv), for every project",
    "soil_carbon_read": "Read the study's map of today's soil carbon over the soil units (streamed from its cloud "
    "bucket): each unit's land cover now. Done at Refresh when a unit has none yet",
    "structure_labels": "Each building's name on the map (QGIS) and in the 3D view (Blender)",
    "structure_outline": "On: each building's outline (the outside of its walls, as its IFC says) is drawn on the "
    "map. Off: only the building itself, so a plan cut through it shows its own lines",
    "search": "Type to find a section or a setting by its name or what it does; choose one to go to it",
    "building_select": "Select every part of this building: its objects in Blender, its outline in QGIS",
    "building_remove_part": "Take the parts selected in Blender's view out of this building, in the iteration "
    "shown. A linked model's file is never changed: the part is left out here, and stays out when the file is read "
    "again. Deleting a part's object in Blender does the same at Refresh",
    "building_restore_parts": "Draw the parts taken out of this linked model again",
    "structure_add": "Put the selected walls, roofs, slabs, windows and doors in the building selected in the list "
    "(in its storey); one already in another building is moved there, and said",
    "scan_check": "What the scan was unsure of: a tree or a building part found with low confidence. Look at each "
    "against the point cloud",
    "readout_on": "Write volumes and carbon in the bottom left of the view, kept up to date as you work",
    "readout_selected": "What the selected hardscape or Planting Area is made of: its area, the volume of each "
    "material, and the carbon of making them",
    "readout_project": "All hardscape and treated ground in this state: the volume of each material, the carbon "
    "of making them, and the grading's cut and fill with the carbon of moving it",
    "readout_level": "Which of the source's three figures the main number uses: its low, its typical (median) "
    "or its high. The low to high range is always written after it",
    "conflicts": "Where your save and someone else's changed the same thing: theirs was kept and yours set aside. "
    "Use mine puts yours back; Keep theirs (or the bin) takes it off the list",
    "your_name": "How the others see you in Working Together and in the project's log (on this computer)",
    "firm_Name": "Your firm's name, written into every IFC Ridge saves as its organization (kept for the whole "
    "office in the office library's folder when one is set, else on this computer)",
    "firm_Address": "The firm's address; separate its lines with ; (Street; Town, State ZIP)",
    "firm_Phone": "The firm's phone number",
    "firm_Email": "The firm's email address",
    "firm_Website": "The firm's website",
    "firm_Author": "Who is named as the file's author (each person's own, on this computer; empty: Your name)",
    "conflict_mine": "Put your version of this back (saved at the next Save)",
    "conflict_theirs": "Keep it as it is, and take it off this list",
    "set_balance_box": "The box Balance within box regrades: the selected polygon (QGIS) or closed curve (Blender)",
    "balance_preview": "The four tries side by side, each one's new contours and each foot's net cut and fill, "
    "worked out from the terrain before the tries: a page in your browser, nothing saved",
    "balance_within": "Regrade the ground in the box so each foot's cut and fill net out: four tries (Smoothed, "
    "Straight, Least earth moved, Wild card) added to Terrain Operations, the first switched on. Each is worked "
    "out at Refresh from the terrain as it stands there. Running it again replaces them",
    "cad_reread": "Read the linked drawing again now (it is also read whenever it changed, at each open)",
    "line_widths": "How wide a line of 1 mm (QGIS's widths) is drawn in Blender's 3D view, in project units",
    "add_tin": "A TIN from one or more layers (QGIS) or objects (Blender): lines become breaks, points spot "
    "elevations, polygons its boundary. Choose none to draw an empty one",
    "add_area": "An Area: draw a closed outline; its base is graded at its elevation (and slope), with the "
    "cross-section's cut and fill sides out to the ground",
    "add_wall": "A retaining wall (Fen 261211: its own kind beside Area and Alignment): draw a line between the "
    "operations it divides; each side keeps its own grade up to it, and it is built as a wall from the lower "
    "side's grade to the higher's. Its stations can set its top, foot and face; its ends step down or taper",
    "add_linear": "An Alignment: draw a line; the cross-section runs along it at the line's heights, sides to the ground "  # noqa: E501
    "or to a fixed width",
    "rail_preview": "Rail preview: draw each Area's and Alignment's rails (base edge, daylight line) as you edit, "
    "before a Refresh",
    "terrain_mode": "Draft: the terrain drawn lighter and graded a little more coarsely, for designing quickly. "
    "Exact: the finished terrain. Switching never loses anything: Refresh works the graded terrain out again "
    "in the mode chosen (Terrain Precision sets each)",
    "terrain_precision": "How the ground is built from the survey, for each mode and zone: a mesh (Grid, a TIN of "
    "the DEM, a smoothed TIN, or a TIN from lidar points), its tolerance (how far it may be from the DEM) and how "
    "much a smoothed TIN evens the DEM out. Exact's are what the stored ground is built with, the project area's the "
    "ground grading starts from too (a change is built at the next Refresh); Draft's how the terrain is drawn while "
    "designing. "
    "The DEM stays the record: under each zone, how far its ground is from it",
    "lidar_cloud": "The point cloud a TIN from lidar points is built from: its ground points (class 2). Add the "
    "lidar under Point Clouds first",
    "perf_test": "Every mesh, in Draft and in Exact, on a copy of the project as saved (never saved itself): how "
    "long the ground takes to build and refresh, how many triangles, how far from the DEM, how often the contours "
    "zig-zag and the cut and fill. A table, a spreadsheet, and the rows in Copy diagnostics. Takes a few minutes",
    "perf_lidar": "Also the TIN from lidar points (it reads the point cloud: minutes more)",
    "perf_csv": "Save the table as a spreadsheet (CSV)",
    "graded_ground": "How the ground your operations graded is meshed in the end. Meshed once: after them, each "
    "graded area is taken whole, its flat faces found, every edge thinned to where it "
    "bends, and triangulated once: far fewer triangles and slivers, heights within the project area's tolerance, "
    "design edges where they were drawn. Meshed once, quality: the same, then points are added: along a design's "
    "long straight edges (none longer than Longest edge) and where a triangle is still thin, outside the narrow "
    "strips between two lines side by side: a trial (on RDG's test site a few fewer slivers in Exact for a quarter "
    "more triangles, and no gain in Draft). Cumulative meshing: each operation's lines cut into the ground one after "
    "another, a point about every foot along each (as until 0.85). The operations grade the same whichever is "
    "chosen. Refresh applies a change.",
    "graded_band": "How far beside what your operations shape the natural ground is held as near the survey as the "
    "Graded ground tolerance: the survey's own points added where the ground misses them, so the ground a slope "
    "meets is as fine as the slope (with Meshed once; on ground the phase starts from the survey itself). 0: off",
    "graded_tolerance": "How near your design the ground your operations shape is held, in every phase after "
    "Existing: TIN operations are meshed to it, and Meshed once keeps designed ground within it. Smaller: more "
    "triangles, a finer surface and truer contours by the design. 0: as the project area (TIN operations at its "
    "tolerance). The rest of the project area keeps its own tolerance. Refresh applies a change.",
    "graded_longest": "With Meshed once, quality: no straight edge of a design is left longer than this; it is given "
    "evenly spaced points, so the ground beside it meets it in several places instead of fanning to its ends.",
    "show_boundaries": "Outline the project area as the terrain is tiled (orange) and the property with its buffer "
    "(blue): the bounds Terrain Precision builds with now",
    "zone_property": "The context layer that outlines the property (polygons or closed lines). Kept when chosen; the "
    "ground is rebuilt with it at the next Refresh",
    "zone_area": "Where the design happens, at full detail; none: round the terrain operations (grading outside it "
    "grows it). Kept when chosen; the ground is rebuilt with it at the next Refresh",
    "contour_snap": "How far below each level contours are traced, so ground lying at a level (a flat landing at "
    "1044.00) is wrapped by its contour, not grazed along its edge, as Civil 3D does. At most a twentieth of the "
    "interval; 0 traces exactly at the level",
    "preset_save": "Keep these Terrain Precision settings (both modes) under a name on this computer",
    "preset_apply": "Use a saved Terrain Precision preset",
    "station_labels": "Show or hide the stations' labels along every Alignment (the ticks stay)",
    "grading_limit": "Show or hide the overall limit of grading: the outline of where this phase's ground differs "
    "from the terrain New Contours compares with (by more than its variance), whatever changed it: TINs, walls, "
    "Areas and Alignments",
    "vertex_labels": "Label each vertex of every Alignment with its number, station, elevation and the slopes either "
    "side, in purple (off: its number and station, in gray)",
    "vertex_even": "Every vertex between From and To set on one straight grade, by distance (From and To stay)",
    "plant_labels": "Show or hide the plants' labels (their names) on the plan or in the view",
    "rasters": "A raster layer of the QGIS project (an aerial photo, a survey sheet, a web map) shown on Ridge's "
    "ground: tick it in QGIS and Ridge keeps a picture of it, as it is styled there, in Ridge Files › Rasters; "
    "Blender drapes the picture on the terrain. The raster itself stays where it is",
    "rasters_update": "Make the pictures again from the layers as they are styled now",
    "raster_eye": "Show or hide this raster on the ground",
    "canopy_outline": "Draw the trees' crowns on the plan as one shape: the edge of the canopy, with the clearings "
    "and gaps open inside it, in place of each tree's own outline (shrubs and smaller plants keep theirs)",
    "plant_opacity": "Every plant (the Plantings' and the Planting Areas') drawn this opaque: 100 % as they are, "
    "less to see through them. Only how they are drawn: nothing is written to the file",
    "timeline": "The plants on a date: their size by their age (planted at their Planted size in the phase they are "
    "New in, Existing ones mature), dead past their Death age. Not to scale: each phase gets the same room and "
    "the years after the last are squeezed. It starts at the current phase's date.",
    "timeline_on": "On: each plant drawn at its size on the timeline's date. Off: every plant at its mature size",
    "timeline_max": "How many years the timeline runs, from the first phase's date",
    "season": "The day of the year: leaves are out from each plant's Leaf out to its Leaf fall",
    "plant_library": "The picked species' name and type, and (in Blender) its models: with leaves, without leaves "
    "and dead, and a preview of its Billboard and Simple models",
    "section_fill_plants": "On: where the section's cut passes through a plant's trunk or a thick stem, its cut "
    "face is filled, wood-coloured (leaves are left as they are). Off to start: it takes a moment with many plants "
    "in the cut",
    "section_cut_plants": "On: a black line where the section's cut passes through each plant it crosses (the "
    "plants are trimmed to the cut either way). Off to start",
    "plants_lib_advanced": "The plant model library (its folder and models), the pictures' resolution, how each "
    "level of plant drawing performs, and each plant type's defaults",
    "office_library": "RDG's plant library on the shared drive: each species' mature size, growth and seasons "
    "(LandFX plans don't carry them), the planted sizes and growth rates for every project. Species new to a "
    "project take its values; a value set here in the project is never changed by it",
    "plant_filter": "Which plants the list shows: words of a name or code, a type, and all of them or only those "
    "set by hand, needing information, selected, or new in this phase",
    "library_choose": "Choose the office plant library's folder",
    "symbols_choose": "Choose the QGIS style database (.db) with the office's plan symbols",
    "plants_live": "On: plants and Planting Areas are redrawn as you change them. Off: they wait for Refresh "
    "(quick: no terrain is rebuilt). The same for both sections",
    "area_inside": "Shape the Area's base further with spot elevations and break lines inside it: each one's height "
    "is above the Area's base (it moves with the Area) unless its Relative is off. QGIS: draw in the Area's Inside "
    "layers (Spot elevations, Breaks), typing the height above the Area in 'above'. Blender: add vertices to its "
    "Spots, or curves, in its Inside collection. Refresh grades them",
    "disk_reload": "Open the file as it is on disk now (what you changed here and haven't saved is let go)",
    "disk_keep": "Put this away and keep working: Save merges your changes with the ones on disk",
    "area_spot": "Click inside the Area to place spot elevations, each this high above the Area's base (it moves "
    "with the Area). QGIS asks the height above for each; Blender for the next ones. Refresh grades them",
    "area_break": "Draw a break line inside the Area, point by point, at this height above the Area's base (it "
    "moves with the Area). QGIS asks the height above when it is finished; Blender before. Refresh grades it",
    "grade_vertices": "A station at every vertex, a grade point fixed by its slope from the one before, at the "
    "slopes the line has now (nothing moves). Then pick a station and change its Slope: every vertex after it moves "
    "with it, the slopes after it kept. Heights becomes Profile. Asks first when there are stations already",
    "reverse_alignment": "Station 0 at the other end (Fen 261215): the line runs the other way, every station stays "
    "where it is on the ground, numbered from the new start, and nothing it grades moves (left and right swapped to "
    "stay on the same side). Not for a retaining wall yet",
    "grade_new_vertices": "A station only at the vertices that have none (added since), at the slopes the line has "
    "there now; every other station as it is",
    "profile_view": "The Alignment side-on: the starting and ending terrain under it and its designed line (Heights: "
    "Profile), in QGIS's own elevation profile view",
    "rail_toggle": "Draw the rails of the selected operation(s) (several: Shift- or Ctrl-click in QGIS, tick them in "
    "Blender): the armature, the base edge and the daylight line, where the sides really meet the ground. It "
    "follows your edits and settings, and only an operation that changed is worked out again",
    "add_target": "A target line: draw a line the sides of an Area or an Alignment can grade to (choose it in their "
    "options, Sides: Target line)",
    "use_as_defaults": "Keep these zone settings (and, in Blender, how each zone is drawn) on this computer for new "
    "projects and scenes. Copy diagnostics shows them, to send to RDG for Ridge's own defaults",
    "profile_new": "Make a new cross-section (base width, cut and fill slopes) and use it here",
    "station_add": "Add a station by typing its number, or tie it to one of the line's vertices",
    "station_click": "Click on the line: near a vertex the station is tied to that vertex (it follows the vertex "
    "when the line is edited); anywhere else it stays at that station number",
    "station_remove": "Remove the selected station",
    "profile_edit": "Open this cross-section in the Lib tab (Back returns here): every Area and Alignment that uses it "  # noqa: E501
    "changes with it (in an iteration, a copy for this iteration)",
    "lib_assembly": "Open this assembly in the Lib tab (Back returns here)",
    "assembly_from_own": "Its layers become an assembly of their own (named after it), which it then follows; "
    "the assembly's layers are edited in Lib > Assemblies",
    "lib_back": "Back to where you were before the Lib tab",
    "all_sections": "Show every section of this tab again (Esc does the same). One section is shown alone after "
    "the search, the pop-up menu or a click for options went to it",
    "new": "Make a new Ridge project from a DEM or a point cloud",
    "open": "Open a Ridge project (an IFC file)",
    "save": "Refresh, then write the IFC (merging if another app saved it)",
    "office_crs": "The coordinate system the office's CAD work is in, by its EPSG code (3586). Empty: the "
    "project's own. The DXF is written in it and linked drawings are read in it, exactly; the project itself "
    "stays in its DEM's system",
    "ifc_import": "Bring an IFC made by other software into this project: its trees and shrubs become Ridge plants "
    "(one species per name), the rest is linked as one model in Structures (read from its file, never changed; its "
    "layers shown or hidden there). The report says where each category went",
    "cad_export": "Write this phase's finished linework (as of the last Refresh) to a DXF drawing for CAD: "
    "real-world coordinates with heights, on the office's CAD layers (CadLayers.csv in the office library). "
    "The file is remembered for this phase and iteration",
    "cad_refresh": "Write the DXF again to the file this phase and iteration were last exported to (it is "
    "overwritten)",
    "save_as": "Write the project to a new IFC file and carry on in that one (the DEM and point clouds stay "
    "where they are)",
    "close": "Close the Ridge project (asks first if there are unsaved changes)",
    "list_show_all": "Show all or none: hides everything in the list if anything shows, else shows it all",
    # 0.59.0 (Fen 261213: "an 'edit' button at the top of the list on the left side after the other icons, that put
    # the selected item into edit mode")
    "list_edit": "Edit the selected one: QGIS selects it, turns its layer's editing on and zooms to it; Blender "
    "selects it and goes into Edit Mode. A paving that follows an Area or an Alignment is drawn from it: that is "
    "what is edited",
    "soils_on": "Soils on or off, all at once: the soil units and test pits, their labels, the dotted lines "
    "where grading crosses a horizon, the soil in sections and under the terrain",
    "readout_text_size": "The size of the HUD's text, in points",
    "readout_background": "The color behind the HUD's text",
    "readout_opacity": "How solid the HUD's background is: 0 clear, 1 solid",
    "popup": f"Click for options ({HUD_KEY}): click anything Ridge drew and its settings come up by the cursor; a "
    "right click, Esc or any other key ends it",
    "popup_on": f"On ({HUD_KEY}): click a plant, Pad, Linear, station, vertex, hardscape or Planting Area and "
    "its options pop up at the cursor",
    "hud": f"Click for options ({HUD_KEY}): click a plant, Area, Alignment, station, vertex, hardscape or Planting "
    "Area and all its settings come up by the cursor (Enter applies); a right click, Esc or any other key ends it",
    "tabs_pie": f"Pop-up menu ({TABS_KEY}): the panel's tabs by the mouse, each with its sections; choosing a "
    "section shows it alone in the panel",
    "refresh": f"Refresh ({REFRESH_KEY}): apply edits, rebuild this phase's terrain from its operations "
    "and re-drape plants",
    "undo": "Undo the last step. Blender: its own Undo (Ctrl+Z), which takes Ridge's file with it, one step at a "
    f"time. QGIS ({UNDO_KEY}): Ridge's last change to the file (what is drawn and not yet applied by Refresh is "
    "undone with QGIS's own Ctrl+Z). A saved file, a DXF and the office library are not undone",
    "redo": f"Do the step again that Undo stepped back from (Blender: Ctrl+Shift+Z; QGIS: {REDO_KEY})",
    "undo_on": "Ctrl+Z steps Ridge's file back together with the scene, one step at a time. Off: Undo steps back "
    "only what is in Blender, and Ridge's file stays as it is",
    "reload": "Read the IFC again from disk, keeping your view and settings",
    "status": "Click for the details (and any choices to make)",
    "analysis_area": "The polygon (or closed line) the analysis covers: the layer it is in, then which of its "
    "features; or draw a box on the map",
    "analysis_feature": "Which feature of the layer above (the selected one is offered first)",
    "analysis_draw": "Draw the analysis's area on the map as a rectangle from three points: click one corner, "
    "the next (one side, at any angle), then how far it reaches. Esc or a right click cancels",
    "analysis_from_layer": "Take the analysis's area (and a baseline, if wanted) from a layer's feature",
    "analysis_baseline": "Sections are taken square to this line at the section interval; "
    "without one, the area's long axis is used",
    "cutfill_threshold": "Cut and fill smaller than this isn't colored (the terrain shows through); "
    "the colored areas get a solid outline. Display only: volumes count every change",
    "cutfill_units": "The unit of the smallest change shown",
    "cutfill_against": "The terrain this phase's ending terrain is compared with: the starting or ending "
    "terrain of any phase",
    "cutfill": "Color the terrain by cut (blue) and fill (brown) against the terrain chosen here",
    "new_contours": "The contours that changed from one terrain to another, thick and red (Fen 261130)",
    "new_contours_on": "Draw the To terrain's contours that moved (more than Moved at least) where the ground "
    "changed (more than the variance)",
    "new_contours_start": "The terrain before",
    "new_contours_end": "The terrain after",
    "new_contours_baseline": "The existing contours new ones are measured from and tied into. The From terrain's "
    "own contours: cut from its mesh, which is within its tolerance of the survey (feet sideways on gentle ground). "
    "A survey's own lines (a TIN operation whose break lines are contours): inside the ground they cover, the "
    "existing contours are those lines as drawn, in the DXF too, and each new contour ends on the survey's line of "
    "its height, in Draft and in Exact alike. The DEM's own contours: cut from the survey's cells themselves, never "
    "from a mesh. A line layer brought in as context: its lines, each at its height (their Z, or a field named for "
    "an elevation). Kept with the project.",
    "new_contours_variance": "How much the ground under a contour has to change for it to count as new (inches; cm "
    "in a metric project)",
    "analyses_on": "On: the analyses shown on the map (their band contours and each band's net), and each shown "
    f"one run again at every Refresh ({REFRESH_KEY}). Off: hidden, and run only with Run analysis",
    "terrain_on": "Off: the terrain and its contours hidden, so the analyses and the rest show on their own",
    "contour_labels": "Which contours carry their elevation",
    "contours_major": "The major contours: on or off, every how many feet (or meters), labeled with their "
    "elevation or not, and drawn beyond the property boundary or not",
    "contours_minor": "The minor contours (all the others): on or off, the contour interval itself, labeled "
    "or not, and drawn beyond the property boundary or not. A new interval applies the next time terrain is "
    "shown (Refresh)",
    "contours_labels_icon": "Label these contours with their elevation",
    "contours_outside_icon": "Draw these contours beyond the property boundary too",
    "contour_labels_major": "Label the major contours, and how often: every 5, 10, ... (project units)",
    "contour_labels_minor": "Label the contours between the major ones too, and how often",
    "soils_import": "Read the USDA's soil survey over this site from a state's gSSURGO geodatabase: each map "
    "unit's main component and its horizons, the depths to water and to bedrock or a restrictive layer. Reading "
    "it again replaces the survey's units; test pits stay",
    "soil_crossings": "Dotted lines on the graded ground where it passes the bottom of a horizon, the seasonal "
    "high water table (blue) or bedrock, and marks on the rail preview where a rail does",
    "soil_colour_cuts": "Where the grading cuts, color the ground by the horizon it now lies in (dark brown "
    "at the top, fading to dark gray; rock gray) instead of by depth of cut",
    "clearing": "Areas cleared at a phase: the plants of the types ticked whose trunk is inside are removed from "
    "that phase on (a plant given its own status there keeps it; one planted later stays), and the point clouds' "
    "vegetation of those types inside is not drawn (the scan files are never changed)",
    "objects_labels": "Each entourage item and object labeled with its name in the view (off: none)",
    "soil_lines": "The soil units' outlines and the test pits on the terrain (Soils stays on: sections, the cut by "
    "horizon and the key still use them)",
    "soil_labels": "Each soil unit's and test pit's name on the terrain",
    "soils_key": "Every color the soils are drawn in: each horizon, the rock, fill, ground with no soil known, and "
    "the lines. Pick one to change it; the project keeps it, so both apps and everyone on the project see it",
    "soils_info": "What the survey says about the picked soil unit or test pit, and what the grading cuts, horizon "
    "by horizon",
    "earth_depth": "How deep the ground is drawn under the terrain where no soil is known, and everywhere with Soils "
    "off: the ground always reads as a solid, never a sheet",
    "soil_blend": "The distance over which one soil unit turns into the next, half each side of the line "
    "between them: horizons, the water table and bedrock go from one soil's depths to the other's. 0: a sharp "
    "line, as the survey draws it",
    "soil_pit_here": "A test pit dug on site: its horizons replace the survey's for the soil unit it stands in "
    "(with several pits in one unit, each place takes the nearest). It starts as the survey's there, to correct",
    "section_pdf": "The section as a drawing: both terrains, cut and fill, hardscape with its layers, the "
    "plants within its depth. Saved as a PDF where you choose (it starts in the project's Ridge Files › Drawings), "
    "on the paper chosen above, then opened",
    "section_dxf": "The section's lines as a DXF for CAD, at their true size in the project's units (heights times "
    "the vertical exaggeration): the terrains, each hardscape's layers, the soil's horizons, the plants' outlines, "
    "a datum line with the stations. Saved where you choose",
    "section_paper": "The sheet the PDF is made on, wide side across: the ANSI and Arch sizes. A scale asked for "
    "(1 in = so many feet) is true on that sheet",
    "section_flip": "Look at the cut from the other side of the line",
    "section_redraw": "Click the line's two ends on the map again",
    "section_profile": "The line in QGIS's own Elevation Profile panel, with the section's depth as its tolerance",
    "section_cut": "Cut the model at the section line: the terrain, hardscape and soil end on it, and what "
    "stands wholly on your side of it (or beyond its depth) is switched off. Move, turn or stretch the section "
    "line and the cut follows. In every shading mode; nothing in the design changes",
    "section_uncut": "Show the whole model again",
    "section_camera": "An orthographic camera square to the cut, seeing as far as the section's depth: for "
    "the viewport and for renders",
    "assembly": "What it is built of: an assembly (a named build-up shared by everything in the project that "
    "uses it; edit it under Assemblies), or layers of its own",
    "assembly_push": "Save (office): keep the changes in this project and write the assembly to the office "
    "library, over the office's of the same name. It asks twice: everyone's projects are offered it from then on",
    "assembly_save": "Save (local): keep the changes in this project only (the office library's, if there is one, "
    "stays as it was)",
    "assembly_close": "Close without saving: drop the changes made since Edit",
    "assembly_refresh": "Refresh from office: the office library has a newer copy: take it (everything here that "
    "uses the assembly follows)",
    "assembly_pull": "Bring into the project: copy this office assembly into the project, to use and to edit here",
    "assembly_edit": "Edit: its name, type, description and layers, changed below and kept only when saved",
    "assembly_delete": "Delete it from this project (what uses it keeps its layers as its own)",
    "assembly_remove": "Take the assembly out of the project; what uses it keeps its layers as its own",
    "ground": "The ground treated round each of these plants (a mulch ring): a planting assembly. Empty: what "
    "its species, or its type, says",
    "ground_radius": "How far the ground treatment reaches from the plant. Where rings overlap they are "
    "counted once; inside a Planting Area the area's own ground wins",
    "elevation_colours": "Color the terrain by its elevation: from the lowest ground shown to the highest, "
    "blending evenly from one color to the next",
    "elevation_advanced": "The five colors, lowest ground to highest (kept with the project)",
    "contours_overlay": "Another terrain's contours over this one, plain black (the same choices as Measured "
    "against); drawn where that terrain differs from the one shown",
    "slope": "The terrain colored by its slope, a hard change of color at each break (Fen 261201)",
    "wetness": "Where water gathers on the ground as designed (Fen 261215): SAGA's Wetness Index on the ending "
    "terrain, each cell weighted by the share of the design storm that runs off it (hardscape, permeable paving, "
    "the soils' hydrologic groups: TR-55). Purple from 9, dark blue at 10, black from 11: wetter",
    "wetness_on": "Show the last result over the terrain (worked out in QGIS; Blender shows the saved result)",
    "wetness_storm": "The storm the runoff weights are worked out for: a 1 in storm, the 2-year or the 10-year "
    "24-hour storm, or a depth of its own (kept in the IFC)",
    "wetness_depth": "The design storm's depth, inches (with A depth of its own)",
    "wetness_show": "Topographic Wetness Index: where water gathers from upslope. Soil-topographic index: the same "
    "less the soil's transmissivity (Ksat × depth), where the ground can't carry it away underneath",
    "wetness_run": "Run SAGA's Wetness Index (SAGA Next Gen) on the ending terrain with Ridge's weights; the result "
    "is kept in the project's cache folder, not in the IFC",
    "wetness_export": "Write the result shown as a GeoTIFF",
    "slope_on": "Color the ending terrain by its slope (instead of its own look, or cut and fill)",
    "slope_breaks": "The slope classes: each up to its break, the last open-ended; kept in the IFC",
    "new_contours_extent": "Show the extent of grading with the new contours: where this phase's ground differs from "
    "the terrain New Contours compares with (the same switch as Limit of Grading under Terrain Operations)",
    "new_contours_moved": "A new contour is what of it no longer lies on the old one at its level, tied in where "
    "it leaves and rejoins it. With a distance here (feet; m in a metric project), a piece is new only if it "
    "strays at least that far from the old one somewhere (0: off)",
    "promote": "Promote to Base: make this iteration the Base of its phase; the old Base is kept as an iteration",
    "flatten": "Export: write a clean, standalone IFC of this iteration (no iterations or Ridge data) for "
    "consultants and other software",
    "start": "What this phase's terrain starts from: the DEM, or an earlier phase's ending terrain",
    "update_start": "Rebuild the starting terrain (the phase before, or every earlier phase), then "
    "refresh this phase on it, in one step",
    "hardscape_faces": "Flat faces: each flat part of a hardscape (a court's top, a straight run of path at one "
    "grade, a side) is one face, as Geometry Nodes' n-gons; in the IFC a polygonal face set. Triangles: every face "
    "split into triangles, as until 0.78",
    "panel_tolerance": "How closely paving and the design surfaces under it follow the design (inches): a design's "
    "points and a paving panel's edges only where its shape or grade changes by more than this",
    "hardscape_merge": "Hardscapes that touch, overlap or come within the distance meet at a seam: the gap filled, "
    "the overlap given to the one higher in the list; each keeps its own material up to the seam",
    "hardscape_merge_distance": "How far apart two hardscapes can be and still be merged (feet)",
    "dimension_click": "A dimension: click its first point, its second (at any angle), then where its line goes. A "
    "click on a vertex of an Area or Alignment, a plant or a building's corner snaps to it and follows it",
    "dimension_again": "Click its points again: the first, the second, then where its line goes. Its other "
    "settings stay",
    "leader_click": "A leader: click what it points at (it snaps to the design as a dimension does), then where "
    "its text goes; type the text in its settings",
    "leader_again": "Click its point and where its text goes again. Its text and other settings stay",
    "note_free": "Its snapped points left where they are now, following nothing",
    "spot_click": "A spot elevation where you click: it reads the hardscape or terrain there",
    "spot_click_terrain": "Spot elevations where you click on the terrain, one after another until Esc or a right "
    "click: each reads the hardscape or terrain there",
    "spot_cursor": "A spot elevation at the 3D cursor: it reads the hardscape or terrain there",
    "spot_on_selected": "A spot elevation on the vertex or station selected in Terrain Operations: it follows that "
    "point as the design changes",
    "linked_centre": "Move the building so its middle is at the middle of the property boundary, its ground floor "
    "(their model's level 0) on the ground there, when its file has no map position; Shift and Rotation then adjust",
    "building_new": "An empty building in the IFC: select walls and roofs and Add selected to building, or draw "
    "them with Bonsai in Blender",
    "link_model": "Link an architect's IFC building: read from their file, never copied or changed; placed where "
    "its map position puts it, moved and turned as one, its layers shown or hidden here",
    "habitat_work_out": "Work the habitat pattern out again for the iteration shown (after the design has changed)",
    "habitat_effect": "Woodland and interior with and without this clearing, and which of Forman's changes it is",
    # (0.105.43: a solar clearing measured by energy, under the site's own weather)
    "solar_weather": "Fetch the site's weather for this clearing's Sky (NASA POWER, or NREL with your key): its mean "
    "direct sun by month and hour, kept on this computer beside the project's other cached files. Only the site's "
    "latitude and longitude, rounded to a hundredth of a degree, are sent. A few seconds; Refresh then works the "
    "clearing out with it",
    "clearing_faces": "Take the faces selected in Blender's view (one or more of a roof's, in Edit Mode or marked "
    "selected) as this clearing: what they cover seen from above, on their plane; their building is not its shade",
    "solar_work_out": "Follow the sun over the clearing, month by month, and cut every tree whose crown "
    "is in its path. Ridge does this by itself when "
    "its months, hours or phase change: press this after moving its outline, or after the trees changed",
    "phase": "Phases hold their own iterations; each starts from the DEM or an earlier phase",
    "delete_phase": "Delete this phase and everything made in it (it asks first, saying what goes)",
    "delete_state": "Delete this iteration and what was added only there; those made from it stay (it asks "
    "first); a phase's Base goes only with its phase",
    "edit_phase": "This phase's name and date (the date is kept for a time slider later)",
    "phase_date": "The phase's date, YYYYMMDD (empty: none)",
    "state": "The iteration shown and edited: the Base, or one made from it",
    "new_phase": "Add a phase (it starts from the DEM or an earlier phase's ending terrain)",
    "new_state": "Add an iteration of this phase: a copy of the iteration shown, to try changes in",
    "show_terrain": "Which terrain is shown: the phase's starting terrain or its ending terrain (after its "
    "operations)",
    "show_contours": "Show or hide the contours of the terrain shown",
    "vary_values": "For testing the system: give every plant species its own values near its type's defaults "
    "(sizes and ages within 20%, dates within a couple of weeks, colors at random). An evergreen stays one",
    "ar_ifc": "The iteration as it is now as a small standalone IFC, georeferenced as the project is, holding only "
    "what is built (the ending terrain, hardscape, plants, objects): for an app that places a model on site by "
    "GPS or markers",
    "ar_size": "Tabletop: a model of what shows that sits on a table or the floor anywhere, at a scale. Full size: "
    "for standing on site, its origin at the 3D cursor's spot on the ground",
    "ar_usdz": "What shows in the 3D view as one file Apple's AR viewer opens (send it to the phone, tap it, "
    "choose AR). Its origin is the 3D cursor's spot on the ground, with an arrow to the north: stand there on "
    "site and turn the model to the compass. Pick a light way of drawing the plants first",
    "test_values": "For testing the system: give each plant species its own believable sizes, growth, leaf, bloom "
    "and fruit dates and colors (it changes the plants' values: undo by importing their data again)",
    "property_only": "Show contours in the property only, or everywhere the terrain reaches",
    "contour_interval": "Applies the next time terrain is shown (Refresh, Reload or an iteration switch)",
    "block_tiles": "Blender shows the terrain in blocks of N × N tiles; an edit rebuilds only the blocks it "
    "touches. Bigger blocks: fewer objects, slower redraw after an edit. Display only",
    "check_project": "Is the file healthy? The IFC schema, Ridge's own properties, the source files, nothing "
    "pointing at what was deleted, the ground, what Save tidies: a report in your browser",
    "check_fix": "Do now what every Save does to keep the file valid (a step of Undo); the rest is said with what to "
    "do",
    "help_manual": "Every tab, section and setting of the panel, with what each does: a page in your browser",
    "help_whats_new": "What changed in this version of Ridge and the ones before it: a page in your browser",
    "help_shortcuts": "The keys Ridge sets: a page in your browser",
    "help_report": "Report a problem on Ridge's GitHub: its form opens with the version filled in (paste Copy "
    "diagnostics there if they help)",
    "copy_diagnostics": "Copy what Ridge knows about this session (versions, project, recent messages) to "
    "the clipboard, for a bug report",
    "list_up": "Move the selected row up",
    "list_down": "Move the selected row down",
    "list_remove": "Remove the selected row from this iteration",
    "tin_check": "Compare the TIN's survey points with the terrain it starts from and report how far apart "
    "they are: a survey that sits consistently above or below usually means a different vertical "
    "datum or units. Changes nothing",
}
