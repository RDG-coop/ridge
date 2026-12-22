"""The Ridge Profile: the declared record of Ridge's own property sets (see also conftest's
every_ridge_property_is_declared, which checks every write in every core test)."""

import ifcopenshell
import ifcopenshell.validate
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import pads, plants, profile, refresh, states, terrain
from ridge_core.project import RidgeProject


def test_the_profile_is_well_formed():
    names = [p.name for p in profile.PSETS]
    assert len(names) == len(set(names)) and all(n.startswith("Ridge_") for n in names)
    schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name("IFC4X3_ADD2")
    for pset in profile.PSETS:
        assert pset.about and (pset.props or pset.open), pset.name
        for cls in pset.applies_to:
            schema.declaration_by_name(cls)  # raises if it is not an IFC 4.3 class
        for p in pset.props:
            assert p.role in (profile.AUTHORED, profile.DERIVED) and p.about, (pset.name, p.name)


def test_a_project_holds_nothing_the_profile_does_not_declare(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Profile", EPSG, *ORIGIN, tile_size=50.0)
    for key, t in terrain.dem_to_tiles(z, gt, p, 50.0, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", 50.0)
    pads.add_pad(p, shapely.box(-20, -20, 20, 20), 305.0)
    it = states.create_state(p, "Iteration 1")
    plants.place_plant(p, plants.add_species(p, "Oak"), 5, 5, terrain_sampler(p), sid=it)
    refresh.refresh(p)
    assert profile.undeclared(p.model) == []
    p.set_pset(p.ifc_project, "Ridge_Project", {"FormatVersion": 2})
    p.model.createIfcPropertySet(ifcopenshell.guid.new(), None, "Ridge_Mystery", None, [])
    assert profile.undeclared(p.model) == ["Ridge_Mystery"]


def terrain_sampler(p):
    from ridge_core.sampling import GradeSampler

    return GradeSampler(p)


def test_the_profile_exports_as_standard_property_set_templates(tmp_path):
    path = profile.write_templates(tmp_path / "ridge_profile.ifc")
    m = ifcopenshell.open(path)
    templates = {t.Name: t for t in m.by_type("IfcPropertySetTemplate")}
    assert set(templates) == {p.name for p in profile.PSETS}
    pad = templates["Ridge_Pad"]
    assert "IfcAnnotation" in pad.ApplicableEntity
    slope = next(t for t in pad.HasPropertyTemplates if t.Name == "Slope")
    assert slope.PrimaryMeasureType == "IfcReal" and slope.AccessState == "READWRITE"  # authored
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(m, log, express_rules=True)
    assert log.statements == []
