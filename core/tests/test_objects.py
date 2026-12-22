"""Objects (hardscape, entourage): a kind from a short list decides the IFC class, always an
existing IFC 4.3 one; geometry is stored once on an IFC type and shared by identical objects."""

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.util.element
import ifcopenshell.validate
import numpy as np
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import kinds, objects, phases, states
from ridge_core.project import FORMAT_VERSION, Chunk, RidgeProject

TETRA = ([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)])
BIG = ([(0, 0, 0), (2, 0, 0), (0, 2, 0), (0, 0, 2)], TETRA[1])


def at(x, y, z=0.0):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


@pytest.fixture
def proj():
    return RidgeProject.create("Objects", EPSG, *ORIGIN)


def test_every_kind_is_a_real_ifc_class_with_a_valid_predefined_type():
    schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name("IFC4X3_ADD2")
    for k in objects.OBJECT_KINDS:
        if k.ifc_class is None:
            assert k.key == objects.OTHER
            continue
        assert not schema.declaration_by_name(k.ifc_class).is_abstract()
        assert not schema.declaration_by_name(k.ifc_class + "Type").is_abstract()
        if k.predefined_type:
            values = schema.declaration_by_name(k.ifc_class + "TypeEnum").enumeration_items()
            assert k.predefined_type in values, (k.key, k.predefined_type)
            assert (k.predefined_type == "USERDEFINED") == bool(k.object_type)
    assert [key for key, _ in objects.object_kinds()][-1] == objects.OTHER  # Other is always last


def test_kind_is_guessed_from_the_name_and_sets_the_ifc_class(proj):
    assert objects.guess_kind("Bench.002") == "seating" and objects.guess_kind("Boulder 3") == "stone"
    assert objects.guess_kind("Bollard light") == "light" and objects.guess_kind("Lightning rod") == objects.OTHER
    assert objects.guess_kind("Thing") == objects.OTHER
    bench = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Bench.001", *TETRA, at(1, 2))
    sign = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Trail sign", *TETRA, at(3, 2))
    rock = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Boulder", *TETRA, at(5, 2))
    thing = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Thing", *TETRA, at(7, 2))
    shed = objects.add_mesh_element(proj, Chunk.HARDSCAPE, "Thing", *TETRA, at(9, 2), kind="structure")
    plain = objects.add_mesh_element(proj, Chunk.HARDSCAPE, "Slab", *TETRA, at(11, 2))
    assert [e.is_a() for e in (bench, sign, rock, thing, shed, plain)] == [
        "IfcFurniture",
        "IfcSign",
        "IfcGeographicElement",
        "IfcFurnishingElement",  # Other: the chunk's generic class, as before
        "IfcBuildingElementProxy",
        "IfcBuildingElementProxy",
    ]
    assert ifcopenshell.util.element.get_predefined_type(bench) == "CHAIR"
    assert ifcopenshell.util.element.get_predefined_type(rock) == "STONE"  # USERDEFINED: the type's name for it
    assert objects.kind_of(bench) == "seating" and objects.kind_label(thing) == "Other"
    assert set(objects.mesh_elements(proj)) == {bench, sign, rock, thing, shed, plain}
    assert kinds.of(bench).key == "Object" and kinds.of(rock).key == "Object"  # a stone is not a plant or terrain
    from ridge_core import plants, terrain

    assert plants.plants(proj) == [] and terrain.surfaces(proj) == []
    assert objects.chunk_of(proj, rock) == Chunk.ENTOURAGE
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(proj.model, log, express_rules=True)
    assert log.statements == []


def test_identical_objects_share_one_type_and_one_geometry(proj):
    a = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Bench.001", *TETRA, at(0, 0))
    b = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Bench.002", *TETRA, at(5, 0))
    c = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Bench.003", *BIG, at(9, 0))
    ta, tb, tc = (ifcopenshell.util.element.get_type(e) for e in (a, b, c))
    assert ta == tb and ta != tc and ta.is_a("IfcFurnitureType") and ta.Name == "Bench" == tc.Name
    assert len(proj.model.by_type("IfcTriangulatedFaceSet")) == 2  # one per distinct mesh, not per object
    for el, mesh in ((a, TETRA), (b, TETRA), (c, BIG)):
        v, t = objects.mesh_of(el)
        assert np.allclose(v, mesh[0]) and (t == np.array(mesh[1])).all()
        assert el.Representation.Representations[0].Items[0].is_a("IfcMappedItem")
    # reshaping one leaves the other alone; the unused type is cleaned up when the last one goes
    objects.set_mesh(proj, b, *BIG)
    assert np.allclose(objects.mesh_of(a)[0], TETRA[0]) and np.allclose(objects.mesh_of(b)[0], BIG[0])
    assert ifcopenshell.util.element.get_type(b) == tc
    objects.set_mesh(proj, a, *BIG)
    assert len(proj.model.by_type("IfcFurnitureType")) == 1
    assert len(proj.model.by_type("IfcTriangulatedFaceSet")) == 1


def test_changing_the_kind_changes_the_class_and_keeps_everything_else(proj):
    el = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Thing", *TETRA, at(4, 5, 6))
    guid = el.GlobalId
    it = states.create_state(proj, "Iteration 1")
    states.move(proj, el, it, [7.0, 8.0, 9.0])
    objects.set_follows_ground(proj, el, True)
    el = objects.set_kind(proj, el, "fence")
    assert el.is_a("IfcRailing") and el.GlobalId == guid and proj.model.by_guid(guid) == el
    assert ifcopenshell.util.element.get_predefined_type(el) == "FENCE"
    assert objects.kind_of(el) == "fence" and objects.follows_ground(el)
    assert np.allclose(objects.placement_matrix(el)[:3, 3], (4, 5, 6))
    assert states.position(proj, el, it) == [7.0, 8.0, 9.0]
    assert phases.phase_of(proj, el) == "proposed" and objects.chunk_of(proj, el) == Chunk.ENTOURAGE
    assert np.allclose(objects.mesh_of(el)[0], TETRA[0])
    assert not proj.model.by_type("IfcFurnishingElementType")  # the old type went with its last object
    el = objects.set_kind(proj, el, objects.OTHER)
    assert el.is_a("IfcFurnishingElement") and el.GlobalId == guid
    with pytest.raises(KeyError):
        objects.set_kind(proj, el, "spaceship")


def test_an_object_added_in_an_iteration_is_hidden_from_other_software_until_promoted(proj):
    it = states.create_state(proj, "Iteration 1")
    el = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Bench", *TETRA, at(1, 1), sid=it)
    # no shape of its own (nothing drawn); in the site all the same (buildingSMART SPS005, 0.11)
    assert el.Representation is None and ifcopenshell.util.element.get_container(el) == proj.site
    assert states.visible(proj, el, it) and not states.visible(proj, el, states.BASE)
    assert np.allclose(objects.mesh_of(el)[0], TETRA[0])  # its geometry is on its type
    assert not [t for t in proj.model.by_type("IfcTypeProduct") if t.Name == states.HOLDER_NAME]
    states.promote(proj, it)
    assert el.Representation is not None and states.visible(proj, el, states.BASE)
    assert np.allclose(objects.mesh_of(el)[0], TETRA[0])


def _legacy_object(proj, name, sid=states.BASE):
    """An object as Ridge 0.7 wrote it: the generic class, its own mesh, no kind, no type."""
    m = proj.model
    el = proj.new_element("IfcFurnishingElement", name, Chunk.ENTOURAGE, matrix=at(2, 3))
    ifcopenshell.api.run("geometry.assign_representation", m, product=el, representation=objects._shape(proj, *TETRA))
    proj.set_pset(
        el, "Ridge_Object", {"RidgeKind": "Object", "MeshHash": objects.mesh_hash(*TETRA), "TypeLabel": name}
    )
    states.mark_added_in_state(proj, el, sid)
    return el.GlobalId


def test_objects_from_before_types_are_converted_when_the_file_is_opened(proj, tmp_path):
    it = states.create_state(proj, "Iteration 1")
    bench, rock, later = (
        _legacy_object(proj, "Bench"),
        _legacy_object(proj, "Rock"),
        _legacy_object(proj, "Sign", it),
    )
    proj.set_pset(proj.ifc_project, "Ridge_Project", {"FormatVersion": 1})
    proj.save(tmp_path / "old.ifc")
    q = RidgeProject.open(tmp_path / "old.ifc")
    assert q.format_version == FORMAT_VERSION
    b, r, s = (q.model.by_guid(g) for g in (bench, rock, later))
    assert b.is_a("IfcFurniture") and r.is_a("IfcGeographicElement") and s.is_a("IfcSign")
    for el in (b, r, s):
        assert ifcopenshell.util.element.get_pset(ifcopenshell.util.element.get_type(el), "Ridge_ObjectType")
        assert np.allclose(objects.mesh_of(el)[0], TETRA[0])
        assert np.allclose(objects.placement_matrix(el)[:3, 3], (2, 3, 0))
    assert states.visible(q, b, states.BASE) and not states.visible(q, s, states.BASE) and states.visible(q, s, it)
    assert s.Representation is None  # still hidden from other software
    assert not [t for t in q.model.by_type("IfcTypeProduct") if t.Name == states.HOLDER_NAME]
    assert len(q.model.by_type("IfcTriangulatedFaceSet")) == 3  # one per type (three classes); none left behind
    assert not q.upgrade()  # nothing more to do the second time


def test_a_changed_hash_is_not_yet_a_changed_shape():
    """RDG, testing 0.8.0: a 26,768-vertex rock showed as "edits not refreshed" every time the
    project was opened. One coordinate sat on a rounding boundary, and Blender's single-precision
    copy of it hashed differently. same_mesh is the check behind a changed hash."""
    verts = np.array([[0.123454, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    tris = np.array(TETRA[1])
    through_blender = verts.copy()
    through_blender[0, 0] += 2e-6  # the size of what was seen: 0.123454 becomes 0.123456
    assert objects.mesh_hash(verts, tris) != objects.mesh_hash(through_blender, tris)  # the hash does differ
    assert objects.same_mesh(verts, tris, through_blender, tris)
    moved = verts.copy()
    moved[0, 2] += 0.01
    assert not objects.same_mesh(verts, tris, moved, tris)  # a real edit, however small on screen
    assert not objects.same_mesh(verts, tris, verts[:3], tris[:1])
    assert not objects.same_mesh(verts, tris, verts, tris[:, ::-1])


def test_a_person_is_a_human(proj):
    """Fen 261210: placing people as entourage, "the IFC type options doesnt have an option for 'Human'". IFC has no
    class for people: its generic element named HUMAN, guessed from names like "Lowpoly Male Walking.046"."""
    assert objects.guess_kind("Lowpoly Male Walking.046") == "human"
    assert objects.guess_kind("Woman") == "human" and objects.guess_kind("Manhole") == objects.OTHER
    assert ("human", "Human") in objects.object_kinds()
    man = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Walking Man", *TETRA, at(1, 2))
    shed = objects.add_mesh_element(proj, Chunk.ENTOURAGE, "Shed", *TETRA, at(3, 2))
    import ifcopenshell.util.element as ue

    t = ue.get_type(man)
    assert man.is_a("IfcBuildingElementProxy") and t.PredefinedType == "USERDEFINED" and t.ElementType == "HUMAN"
    assert objects.kind_of(man) == "human" and objects.kind_of(shed) == "structure"
