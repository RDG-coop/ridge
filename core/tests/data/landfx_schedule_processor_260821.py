# =============================================================================
# LANDFX SCHEDULE PROCESSOR
# -----------------------------------------------------------------------------
# Provider/Group : RDG
# Filename       : landfx_schedule_processor_260821.py
# Install folder : [QGIS profile]/processing/scripts/
#
# PURPOSE
#   Reads four LandFX-exported spreadsheets and produces a filled-out
#   Processed Template (PT) spreadsheet ready for use in Blender.
#
# INPUTS  (all .xls files)
#   1. Plant Schedule      (PS)  — master plant list with flags
#   2. As Planted Sizes    (AP)  — container size → planted width/height
#   3. Growth Rates        (GR)  — plant type + rate → years to maturity
#   4. Height/Width Ref    (HW)  — range column label → midpoint value in ft
#
# OUTPUT
#   One .xls file with columns:
#   Symbol | Type | Code | Botanical Name | Common Name |
#   Mature Height | Mature Width | Mature Age |
#   Planted Height | Planted Width | Planted Age
#
# HOW MATURE HEIGHT / WIDTH WORKS
#   Each PS row has a set of columns flagged with "X" for height ranges
#   (e.g. "10-15FT. HT.") and width ranges.  We look up each flagged
#   column's midpoint value from HW, then average them.
#
# HOW PLANTED WIDTH / HEIGHT WORKS
#   TREES   → Planted Width  comes from the CANOPY column (e.g. "15'")
#             Planted Height is scaled proportionally:
#               planted_h = planted_w / mature_w * mature_h
#   OTHERS  → Planted Width + Height come from AP, matched by Type + Size
#
# HOW MATURE AGE / PLANTED AGE WORKS
#   Mature Age  → look up GR by Type + whichever of Slow/Moderate/Fast is X
#   Planted Age → planted_w / mature_w * mature_age  (proportional)
#
# =============================================================================

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsMessageLog,
    Qgis,
)
from qgis.PyQt.QtCore import QCoreApplication
import re, xlrd, xlwt


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def strip_ft(val):
    """
    Convert a canopy string like "15'" or "22.5'" to a plain float.
    Returns empty string '' if the value doesn't match that pattern
    (e.g. '48" o.c.' for shrub spacing is intentionally ignored).
    """
    if not isinstance(val, str):
        return ""
    match = re.match(r"^([\d.]+)'$", val.strip())
    return float(match.group(1)) if match else ""


def normalise(s):
    """
    Lowercase + strip whitespace.
    Used to make dictionary key lookups case- and space-insensitive.
    Example: '  SHRUBS ' → 'shrubs'
    """
    return str(s).strip().lower()


# =============================================================================
# REFERENCE TABLE LOADERS
# Each function reads one spreadsheet and returns a Python dictionary
# so we can do fast lookups later.
# =============================================================================


def load_hw(path):
    """
    Load the Height/Width Reference spreadsheet.

    Returns two dicts:
      hw_h[column_label] = midpoint value in feet   (for height ranges)
      hw_w[column_label] = midpoint value in feet   (for width  ranges)

    The column_label keys match the PS header names exactly, e.g.
      '10 - 15FT. HT.'  or  '6 - 10FT. W.'
    """
    wb = xlrd.open_workbook(path)
    sh = wb.sheet_by_index(0)
    hw_h, hw_w = {}, {}

    for r in range(1, sh.nrows):  # row 0 is the header
        dimension = normalise(sh.cell_value(r, 0))  # 'height' or 'width'
        col_label = sh.cell_value(r, 1)  # keep original for matching
        value_ft = sh.cell_value(r, 4)  # the 'Value' column

        if dimension == "height":
            hw_h[col_label] = value_ft
        elif dimension == "width":
            hw_w[col_label] = value_ft

    return hw_h, hw_w


def load_ap(path):
    """
    Load the As Planted Sizes spreadsheet.

    Returns a dict keyed by (normalised_type, normalised_size):
      ap[('shrubs', '5 gal.')] = (width_ft, height_ft)

    Values are used for non-tree planted dimensions.
    Rows with blank width or height are stored as '' so we can
    leave those cells empty in the output rather than writing 0.
    """
    wb = xlrd.open_workbook(path)
    sh = wb.sheet_by_index(0)
    ap = {}

    for r in range(1, sh.nrows):
        plant_type = normalise(sh.cell_value(r, 0))
        size = normalise(sh.cell_value(r, 1))
        width = sh.cell_value(r, 2)  # may be '' if not filled in
        height = sh.cell_value(r, 3)

        if plant_type and size:
            ap[(plant_type, size)] = (width, height)

    return ap


def load_gr(path):
    """
    Load the Growth Rates spreadsheet.

    Returns a dict keyed by (normalised_type, normalised_rate):
      gr[('trees', 'slow')] = 150.0    ← years to reach maturity

    Both Type and Rate are normalised so capitalisation doesn't matter.
    """
    wb = xlrd.open_workbook(path)
    sh = wb.sheet_by_index(0)
    gr = {}

    for r in range(1, sh.nrows):
        plant_type = normalise(sh.cell_value(r, 0))
        rate = normalise(sh.cell_value(r, 1))  # 'slow','moderate','fast'
        years = sh.cell_value(r, 2)

        if plant_type and rate:
            gr[(plant_type, rate)] = years

    return gr


# =============================================================================
# COLUMN LABEL CONSTANTS
# These lists must match the header row in the Plant Schedule exactly.
# They define the order of the X-flag columns for height and width.
# =============================================================================

HEIGHT_COLUMNS = [
    "< 6IN. HT.",
    "6 - 18IN. HT.",
    "18 - 36IN. HT.",
    "3 - 6FT. HT.",
    "6 - 10FT. HT.",
    "10 - 15FT. HT.",
    "15 - 25FT. HT.",
    "25 - 40FT. HT.",
    "40 - 65FT. HT.",
    "> 65FT. HT.",
]

WIDTH_COLUMNS = [
    "< 1FT. W.",
    "1 - 3FT. W.",
    "3 - 6FT. W.",
    "6 - 10FT. W.",
    "10 - 15FT. W.",
    "15 - 25FT. W.",
    "25 - 40FT. W.",
    "40 - 65FT. W.",
    "65 - 90FT. W.",
]

# Output column headers — must match the Processed Template layout
PT_HEADERS = [
    "Symbol",
    "Type",
    "Code",
    "Botanical Name",
    "Common Name",
    "Mature Height",
    "Mature Width",
    "Mature Age",
    "Planted Height",
    "Planted Width",
    "Planted Age",
]


# =============================================================================
# CORE PROCESSING FUNCTION
# Called by the QGIS algorithm below, but also runnable standalone.
# =============================================================================


def process(ps_path, ap_path, gr_path, hw_path, out_path, feedback=None):
    """
    Main logic: read all four spreadsheets, compute every PT field,
    write the output .xls file.

    'feedback' is the QGIS progress/log object; if None (e.g. when
    running outside QGIS) log messages are printed to console instead.
    """

    def log(msg):
        if feedback:
            feedback.pushInfo(msg)
        else:
            print(msg)

    # ------------------------------------------------------------------
    # 1. Load all reference tables into memory
    # ------------------------------------------------------------------
    log("Loading Height/Width reference...")
    hw_h, hw_w = load_hw(hw_path)

    log("Loading As Planted Sizes...")
    ap = load_ap(ap_path)

    log("Loading Growth Rates...")
    gr = load_gr(gr_path)

    # ------------------------------------------------------------------
    # 2. Open the Plant Schedule and build a column-index lookup
    #    so we can find any column by its header name rather than
    #    hard-coding numbers that might break if columns shift.
    # ------------------------------------------------------------------
    log("Reading Plant Schedule...")
    ps_wb = xlrd.open_workbook(ps_path)
    ps_sh = ps_wb.sheet_by_index(0)

    # header row → dict:  'SYMBOL' → 0,  'TYPE' → 1,  etc.
    header_row = [ps_sh.cell_value(0, c) for c in range(ps_sh.ncols)]
    col = {name: idx for idx, name in enumerate(header_row)}

    # shorthand helper — col['SYMBOL'] gives us the column index
    def c(name):
        return col[name]

    # Pre-compute index lists for the X-flag columns
    ht_indices = [c(h) for h in HEIGHT_COLUMNS]
    wd_indices = [c(w) for w in WIDTH_COLUMNS]

    # ------------------------------------------------------------------
    # 3. Set up the output workbook
    # ------------------------------------------------------------------
    out_wb = xlwt.Workbook()
    out_sh = out_wb.add_sheet("Sheet1")

    for col_idx, header in enumerate(PT_HEADERS):
        out_sh.write(0, col_idx, header)

    # ------------------------------------------------------------------
    # 4. Process each plant row
    # ------------------------------------------------------------------
    unknown_count = 0  # counter for auto-naming blank Symbol rows
    out_row = 1  # start writing data on row 1 (row 0 = header)

    for r in range(1, ps_sh.nrows):
        row = [ps_sh.cell_value(r, ci) for ci in range(ps_sh.ncols)]

        # Read the key fields for this plant
        symbol = str(row[c("SYMBOL")]).strip()
        plant_type = str(row[c("TYPE")]).strip()  # e.g. 'TREES', 'SHRUBS'
        code = str(row[c("CODE")]).strip()
        botanical = str(row[c("BOTANICAL NAME")]).strip()
        common = str(row[c("COMMON NAME")]).strip()
        size = str(row[c("SIZE")]).strip()  # e.g. '5 gal.' or '2" Cal.'
        canopy_raw = str(row[c("CANOPY")]).strip()  # e.g. "15'" or '48" o.c.'

        # Skip rows that have no plant type (blank spacer rows)
        if not plant_type:
            continue

        # Auto-name if Symbol is blank
        if not symbol:
            unknown_count += 1
            symbol = f"Unknown{unknown_count}"

        # --------------------------------------------------------------
        # MATURE HEIGHT
        # Find every height column flagged 'X', look up its midpoint
        # from HW, then average.  If no flags, leave blank.
        # --------------------------------------------------------------
        flagged_ht_values = [
            hw_h[HEIGHT_COLUMNS[i]] for i, ci in enumerate(ht_indices) if row[ci] == "X" and HEIGHT_COLUMNS[i] in hw_h
        ]
        if flagged_ht_values:
            mature_height = round(sum(flagged_ht_values) / len(flagged_ht_values), 2)
        else:
            mature_height = ""

        # --------------------------------------------------------------
        # MATURE WIDTH
        # Same logic as mature height but using width columns.
        # --------------------------------------------------------------
        flagged_wd_values = [
            hw_w[WIDTH_COLUMNS[i]] for i, ci in enumerate(wd_indices) if row[ci] == "X" and WIDTH_COLUMNS[i] in hw_w
        ]
        if flagged_wd_values:
            mature_width = round(sum(flagged_wd_values) / len(flagged_wd_values), 2)
        else:
            mature_width = ""

        # --------------------------------------------------------------
        # MATURE AGE
        # One of the three growth rate columns will be flagged 'X'.
        # Look that rate up in GR using the plant type.
        # --------------------------------------------------------------
        if row[c("SLOW GROWTH RATE")] == "X":
            rate_key = "slow"
        elif row[c("MODERATE GROWTH RATE")] == "X":
            rate_key = "moderate"
        elif row[c("FAST GROWTH RATE")] == "X":
            rate_key = "fast"
        else:
            rate_key = None

        if rate_key:
            mature_age = gr.get((normalise(plant_type), rate_key), "")
        else:
            mature_age = ""

        # --------------------------------------------------------------
        # PLANTED WIDTH & PLANTED HEIGHT
        #
        # TREES:
        #   Planted Width  = canopy value stripped to plain feet
        #   Planted Height = scaled so the height/width ratio matches
        #                    the mature ratio:
        #                    planted_h = planted_w / mature_w * mature_h
        #
        # ALL OTHER TYPES (Shrubs, Evergreen Shrubs, Ferns, Perennials):
        #   Look up (Type, Size) in AP to get planted width and height.
        #   If the size isn't in AP (e.g. '---'), leave blank.
        # --------------------------------------------------------------
        if plant_type == "TREES":
            planted_width = strip_ft(canopy_raw)  # '' if not a clean feet value

            if planted_width != "" and mature_height != "" and mature_width not in ("", 0):
                planted_height = round(planted_width / mature_width * mature_height, 2)
            else:
                planted_height = ""

        else:
            ap_key = (normalise(plant_type), normalise(size))
            ap_entry = ap.get(ap_key, ("", ""))  # default to blanks if not found
            planted_width = ap_entry[0] if ap_entry[0] != "" else ""
            planted_height = ap_entry[1] if ap_entry[1] != "" else ""

        # --------------------------------------------------------------
        # PLANTED AGE
        # Proportional to how far the planted size is toward maturity:
        #   planted_age = planted_w / mature_w * mature_age
        # Left blank if any of the three inputs are missing.
        # --------------------------------------------------------------
        if planted_width not in ("", 0) and mature_width not in ("", 0) and mature_age not in ("",):
            planted_age = round((planted_width / mature_width) * mature_age, 1)
        else:
            planted_age = ""

        # --------------------------------------------------------------
        # Write the completed row to the output sheet
        # --------------------------------------------------------------
        out_values = [
            symbol,
            plant_type,
            code,
            botanical,
            common,
            mature_height,
            mature_width,
            mature_age,
            planted_height,
            planted_width,
            planted_age,
        ]
        for col_idx, val in enumerate(out_values):
            out_sh.write(out_row, col_idx, val)

        out_row += 1

    # ------------------------------------------------------------------
    # 5. Save the output file
    # ------------------------------------------------------------------
    out_wb.save(out_path)
    log(f"Complete — {out_row - 1} plant rows written to: {out_path}")


# =============================================================================
# QGIS PROCESSING ALGORITHM WRAPPER
# This is what makes the script appear in the Processing Toolbox under RDG.
# It defines the input/output parameters and calls process() above.
# =============================================================================


class LandfxScheduleProcessor(QgsProcessingAlgorithm):
    # Internal parameter name constants
    PS = "PLANT_SCHEDULE"
    AP = "AS_PLANTED_SIZES"
    GR = "GROWTH_RATES"
    HW = "HEIGHT_WIDTH_REF"
    OUT = "OUTPUT"

    def name(self):
        # Internal ID — no spaces or special characters
        return "landfx_schedule_processor"

    def displayName(self):
        # Label shown in the Processing Toolbox
        return "LandFX Schedule Processor"

    def group(self):
        # Folder/group name in the Toolbox
        return "RDG"

    def groupId(self):
        return "rdg"

    def shortHelpString(self):
        return (
            "Fills the Processed Template spreadsheet from four LandFX exports.\n\n"
            "Inputs:\n"
            "  • Plant Schedule (.xls)\n"
            "  • As Planted Sizes (.xls)\n"
            "  • Growth Rates (.xls)\n"
            "  • Height/Width Reference (.xls)\n\n"
            "Output:\n"
            "  • Processed Template (.xls) with mature + planted dimensions"
        )

    def tr(self, string):
        return QCoreApplication.translate("Processing", string)

    def createInstance(self):
        return LandfxScheduleProcessor()

    def initAlgorithm(self, config=None):
        """
        Define the five parameters the user will see in the dialog:
        four input file pickers and one output file picker.
        """
        self.addParameter(QgsProcessingParameterFile(self.PS, "Plant Schedule (.xls)", extension="xls"))

        self.addParameter(QgsProcessingParameterFile(self.AP, "As Planted Sizes (.xls)", extension="xls"))

        self.addParameter(QgsProcessingParameterFile(self.GR, "Growth Rates (.xls)", extension="xls"))

        self.addParameter(QgsProcessingParameterFile(self.HW, "Height / Width Reference (.xls)", extension="xls"))

        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.OUT, "Output — Processed Template", fileFilter="Excel files (*.xls)"
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        """
        Called by QGIS when the user clicks Run.
        Reads the parameter values and hands them to process().
        """
        ps_path = self.parameterAsFile(parameters, self.PS, context)
        ap_path = self.parameterAsFile(parameters, self.AP, context)
        gr_path = self.parameterAsFile(parameters, self.GR, context)
        hw_path = self.parameterAsFile(parameters, self.HW, context)
        out_path = self.parameterAsFileOutput(parameters, self.OUT, context)

        # Run the core logic (defined above)
        process(ps_path, ap_path, gr_path, hw_path, out_path, feedback)

        # Return the output path so QGIS can track it
        return {self.OUT: out_path}
