"""Length units for Ridge projects.

IfcOpenShell's built-in unit table defines only the international foot
(0.3048 m). Most US state plane systems use the US survey foot
(1200/3937 m), so Ridge defines that unit explicitly when the project CRS
requires it. Mixing the two causes position errors of about 2 ppm, which is
roughly 1 ft at 500,000 ft from the false origin.
"""

from dataclasses import dataclass

US_SURVEY_FOOT_M = 1200.0 / 3937.0
INTERNATIONAL_FOOT_M = 0.3048


@dataclass(frozen=True)
class LengthUnit:
    """A length unit: name, size in meters, and how IFC defines it."""

    name: str  # human-readable name
    metres: float  # size of one unit in metres
    ifc_kind: str  # "SI" for metre, "CONVERSION" for feet

    @property
    def is_metric(self) -> bool:
        """True for meters."""
        return self.ifc_kind == "SI"


METRE = LengthUnit("metre", 1.0, "SI")
INTERNATIONAL_FOOT = LengthUnit("foot", INTERNATIONAL_FOOT_M, "CONVERSION")
US_SURVEY_FOOT = LengthUnit("US survey foot", US_SURVEY_FOOT_M, "CONVERSION")

_KNOWN = (METRE, INTERNATIONAL_FOOT, US_SURVEY_FOOT)


def unit_for_crs(epsg: int) -> LengthUnit:
    """Return the horizontal length unit of a projected CRS. Needs pyproj."""
    import pyproj

    crs = pyproj.CRS.from_epsg(epsg)
    if not crs.is_projected:
        raise ValueError(f"EPSG:{epsg} is not a projected CRS")
    factor = crs.axis_info[0].unit_conversion_factor
    for unit in _KNOWN:
        if abs(unit.metres - factor) < 1e-12:
            return unit
    raise ValueError(f"EPSG:{epsg} uses an unsupported length unit ({factor} m)")


def drawing_unit(map_unit: LengthUnit) -> LengthUnit:
    """The unit a new project is drawn in, for a CRS in map_unit: the CRS's own, except the US
    survey foot, which gives the international foot (0.11.1, Fen 261123: survey feet are being
    retired; buildingSMART's PJS001 accepts only the international foot). The project's
    IfcMapConversion.Scale records the difference (2 ppm)."""
    return INTERNATIONAL_FOOT if map_unit == US_SURVEY_FOOT else map_unit


def add_length_unit(model, unit: LengthUnit):
    """Create the IFC entity for a length unit. Returns the IfcNamedUnit."""
    import ifcopenshell.api

    if unit.is_metric:
        return ifcopenshell.api.run("unit.add_si_unit", model, unit_type="LENGTHUNIT")
    metre = model.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")
    measure = model.createIfcMeasureWithUnit(model.createIfcLengthMeasure(unit.metres), metre)
    dims = model.createIfcDimensionalExponents(1, 0, 0, 0, 0, 0, 0)
    return model.createIfcConversionBasedUnit(dims, "LENGTHUNIT", unit.name, measure)


def read_length_unit(named_unit) -> LengthUnit:
    """Inverse of add_length_unit: identify a LengthUnit from an IFC unit entity."""
    if named_unit.is_a("IfcSIUnit"):
        return METRE
    factor = named_unit.ConversionFactor.ValueComponent.wrappedValue
    for unit in _KNOWN:
        if abs(unit.metres - factor) < 1e-12:
            return unit
    return LengthUnit(named_unit.Name, factor, "CONVERSION")


def add_derived_unit(model, unit: LengthUnit, power: int):
    """The area (power 2) or volume (power 3) unit that goes with a length unit: square and
    cubic meters for meters, square and cubic feet (of the same foot) for feet, so quantities
    in the file read in the units the project is drawn in."""
    import ifcopenshell.api

    unit_type = {2: "AREAUNIT", 3: "VOLUMEUNIT"}[power]
    if unit.is_metric:
        return ifcopenshell.api.run("unit.add_si_unit", model, unit_type=unit_type)
    si_name = {2: "SQUARE_METRE", 3: "CUBIC_METRE"}[power]
    si = model.createIfcSIUnit(None, unit_type, None, si_name)
    kind = {2: model.createIfcAreaMeasure, 3: model.createIfcVolumeMeasure}[power]
    measure = model.createIfcMeasureWithUnit(kind(unit.metres**power), si)
    dims = model.createIfcDimensionalExponents(power, 0, 0, 0, 0, 0, 0)
    name = f"{ {2: 'square', 3: 'cubic'}[power] } {unit.name}"
    return model.createIfcConversionBasedUnit(dims, unit_type, name, measure)


def describe_crs(epsg: int) -> dict:
    """The names IFC records beside a CRS's EPSG code (IfcProjectedCRS attributes), from
    pyproj. Without pyproj (Blender) nothing is added: the EPSG code alone identifies the CRS."""
    try:
        import pyproj
    except ImportError:
        return {}
    crs = pyproj.CRS.from_epsg(epsg)
    out = {"Description": crs.name}
    if crs.datum is not None:
        out["GeodeticDatum"] = crs.datum.name
    op = crs.coordinate_operation
    if op is not None:
        out["MapProjection"] = op.method_name
        if op.name:
            out["MapZone"] = op.name
    return out


# Vertical datums offered in the New project dialog (the person can type any other). The datum is
# a label on the project's coordinate system saying what elevations are measured from.
VERTICAL_DATUMS = {
    "NAVD88": "North American Vertical Datum of 1988: current US surveys and nearly all lidar",
    "NGVD29": "National Geodetic Vertical Datum of 1929: older US surveys and many older FEMA flood maps",
    "Local (assumed)": "A site benchmark given an arbitrary elevation, as on some private surveys",
    "Unknown": "Not stated by the survey",
}


def suggest_vertical_datum(epsg: int) -> str:
    """A likely vertical datum for elevations in a CRS, to prefill the New project dialog:
    "NAVD88" for North American (NAD83) systems, else "" (the person types it). A horizontal
    CRS doesn't say what heights are measured from, so this is only a suggestion to confirm."""
    try:
        import pyproj

        datum = pyproj.CRS.from_epsg(epsg).datum
    except Exception as e:  # no pyproj, or an unknown code: no suggestion
        from . import log

        log.caught(e, f"suggesting a vertical datum for EPSG:{epsg}")
        return ""
    name = (datum.name if datum is not None else "").lower()
    return "NAVD88" if "nad83" in name or "north american datum 1983" in name else ""
