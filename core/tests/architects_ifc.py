"""A made-up architect's IFC (0.46): a wall and a chair on their own layers, the chair's hidden. Kept apart
so the apps' tests can load it by path without the core tests' fixtures."""

import ifcopenshell
import ifcopenshell.api
import numpy as np


def _architects_ifc(path, eastings, northings, height, glass=False):
    """A tiny architect's model in millimetres: two walls on A-WALL, a table on A-FURN (hidden in their file)."""
    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="House")
    mm = ifcopenshell.api.run("unit.add_si_unit", f, unit_type="LENGTHUNIT", prefix="MILLI")
    ifcopenshell.api.run("unit.assign_unit", f, units=[mm])
    ctx = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                                target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    crs = f.createIfcProjectedCRS(Name="EPSG:6590")
    f.createIfcMapConversion(ctx, crs, eastings, northings, height, 1.0, 0.0, 1.0)
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    ifcopenshell.api.run("aggregate.assign_object", f, products=[site], relating_object=proj)
    walls_layer = ifcopenshell.api.run("layer.add_layer", f, name="A-WALL")
    furn = f.createIfcPresentationLayerWithStyle("A-FURN", None, [], None, False, False, False, None)
    for k, (x, y) in enumerate(((0.0, 0.0), (0.0, 4.0))):  # (the API takes metres)
        w = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcWall", name=f"Wall {k + 1}")
        ifcopenshell.api.run("spatial.assign_container", f, products=[w], relating_structure=site)
        m = np.eye(4)
        m[:3, 3] = (x, y, 0.0)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=w, matrix=m, is_si=True)
        rep = ifcopenshell.api.run("geometry.add_wall_representation", f, context=body, length=6.0,
                                   height=3.0, thickness=0.2)  # fmt: skip
        ifcopenshell.api.run("geometry.assign_representation", f, product=w, representation=rep)
        ifcopenshell.api.run("layer.assign_layer", f, items=[rep], layer=walls_layer)
        if glass and k == 1:  # (0.73.0: the architect's own material, see-through)
            st = ifcopenshell.api.run("style.add_style", f, name="Glass")
            colour = {"Name": None, "Red": 0.2, "Green": 0.5, "Blue": 0.8}
            ifcopenshell.api.run("style.add_surface_style", f, style=st, ifc_class="IfcSurfaceStyleRendering",
                                 attributes={"SurfaceColour": colour, "Transparency": 0.75,
                                             "ReflectanceMethod": "NOTDEFINED"})  # fmt: skip
            ifcopenshell.api.run("style.assign_representation_styles", f, shape_representation=rep, styles=[st])
    t = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcFurniture", name="Table")
    ifcopenshell.api.run("spatial.assign_container", f, products=[t], relating_structure=site)
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=t)
    rep = ifcopenshell.api.run("geometry.add_wall_representation", f, context=body, length=1.0, height=0.75,
                               thickness=1.0)  # fmt: skip
    ifcopenshell.api.run("geometry.assign_representation", f, product=t, representation=rep)
    furn.AssignedItems = [rep]
    f.write(str(path))
    return path
