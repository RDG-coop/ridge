"""Assemblies (0.26, Fen 261204): named build-ups shared by what uses them, the office library's
copy, the cross-section, and the ground treated round plants."""

import numpy as np
import pytest
import shapely

from ridge_core import assemblies as asm
from ridge_core import hardscape, plantareas, plants, states
from ridge_core.project import RidgeProject


@pytest.fixture
def proj():
    return RidgeProject.create("Site", 2249, 700000.0, 2900000.0)


class Flat:
    def sample(self, pts):
        return [0.0 for _ in pts]


def _path(p, name="Path"):
    return hardscape.add(p, hardscape.LINEAR, name, coords=[(0.0, 0.0, 0.0), (40.0, 0.0, 0.0)])


def test_an_assembly_is_shared_by_what_uses_it(proj):
    p = proj
    walk = asm.create(p, asm.HARDSCAPE, "Concrete walk", [("Concrete", 4.0), ("Gravel base", 4.0)])
    assert walk.is_a("IfcPavementType") and asm.info(walk)["Use"] == asm.HARDSCAPE
    assert asm.layers(p, walk) == [("Concrete", pytest.approx(4.0)), ("Gravel base", pytest.approx(4.0))]
    assert asm.thickness(p, walk) == pytest.approx(8.0)
    assert asm.summary(p, walk) == "8 in: Concrete 4 in / Gravel base 4 in"
    a, b = _path(p, "A"), _path(p, "B")
    own = hardscape.layers(p, a)
    assert own and asm.of(a) is None and asm.layers_of(p, a) == own  # layers of its own, as before 0.26
    asm.assign(p, a, walk)
    asm.assign(p, b, walk)
    assert asm.of(a) == walk and set(asm.users_of(p, walk)) == {a, b}
    assert asm.layers_of(p, a) == asm.layers(p, walk) and hardscape.layers(p, a) == asm.layers(p, walk)
    # editing the assembly changes everything in the project that uses it
    asm.set_layers(p, walk, [("Concrete", 5.0), ("Gravel base", 6.0)])
    for el in (a, b):
        assert hardscape.layers(p, el) == [("Concrete", pytest.approx(5.0)), ("Gravel base", pytest.approx(6.0))]
    # one path made its own: it keeps what it showed and stops following
    kept = asm.make_unique(p, b)
    assert kept == asm.layers(p, walk) and asm.of(b) is None
    asm.set_layers(p, walk, [("Concrete", 6.0), ("Gravel base", 8.0)])
    assert hardscape.layers(p, b)[0][1] == pytest.approx(5.0) and hardscape.layers(p, a)[0][1] == pytest.approx(6.0)
    # names are one each; a planting assembly can't go on a path
    with pytest.raises(asm.AssemblyError, match="already an assembly"):
        asm.create(p, asm.HARDSCAPE, "concrete walk", [("Concrete", 4.0)])
    mulch = asm.create(p, asm.PLANTING, "Mulch 3 in", [("Mulch", 3.0)])
    assert mulch.is_a("IfcGeographicElementType")
    with pytest.raises(asm.AssemblyError, match="planting assembly"):
        asm.assign(p, a, mulch)
    assert [t.Name for t in asm.all_assemblies(p)] == ["Concrete walk", "Mulch 3 in"]
    assert [t.Name for t in asm.all_assemblies(p, asm.PLANTING)] == ["Mulch 3 in"]
    # removed: what used it keeps its layers as its own
    assert asm.remove(p, walk) == 1 and asm.of(a) is None
    assert hardscape.layers(p, a) == [("Concrete", pytest.approx(6.0)), ("Gravel base", pytest.approx(8.0))]
    assert asm.add_starter(p) == len(asm.STARTER) - 1 and asm.add_starter(p) == 0  # (Mulch 3 in was there)
    area = plantareas.add(p, shapely.box(0, 10, 20, 30), "Bed")
    asm.assign(p, area, asm.find(p, "Planting bed"))
    assert asm.layers_of(p, area) == [("Mulch", pytest.approx(3.0)), ("Amended soil", pytest.approx(12.0))]


def test_the_project_file_stays_valid_ifc(proj, tmp_path):
    import ifcopenshell.validate

    p = proj
    walk = asm.create(p, asm.HARDSCAPE, "Concrete walk", [("Concrete", 4.0), ("Gravel base", 4.0)])
    asm.assign(p, _path(p), walk)
    f = tmp_path / "a.ifc"
    p.save(f)
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ifcopenshell.open(str(f)), logger)
    assert [s["message"] for s in logger.statements] == []
    again = RidgeProject.open(f)  # and it reads back the same
    t = asm.find(again, "Concrete walk")
    assert asm.summary(again, t) == "8 in: Concrete 4 in / Gravel base 4 in" and len(asm.users_of(again, t)) == 1


def test_the_office_library_and_where_an_assembly_stands(proj, tmp_path):
    p = proj
    lib = asm.Library(tmp_path / "Office")
    assert lib.names() == []
    walk = asm.create(p, asm.HARDSCAPE, "Concrete walk", [("Concrete", 4.0), ("Gravel base", 4.0)])
    assert asm.status(p, walk, lib) == asm.LOCAL  # an edit stays in the project until it is pushed
    assert "added in the office library" in asm.push(p, walk, lib)
    assert (tmp_path / "Office" / asm.FILE).read_text(encoding="utf-8").splitlines()[0] == ",".join(asm.COLUMNS)
    assert asm.status(p, walk, lib) == asm.OFFICE and asm.Library(tmp_path / "Office").names() == ["Concrete walk"]
    asm.set_layers(p, walk, [("Concrete", 5.0), ("Gravel base", 4.0)])
    assert asm.status(p, walk, lib) == asm.CHANGED
    assert asm.Library(tmp_path / "Office").rows["Concrete walk"]["layers"][0] == (
        "Concrete",
        4.0,
    )  # office untouched
    # a colleague's project: takes the office's, then the office gets a newer one
    q = RidgeProject.create("Other", 2249, 700000.0, 2900000.0)
    theirs = asm.pull(q, asm.Library(tmp_path / "Office"), "Concrete walk")
    assert asm.layers(q, theirs)[0] == ("Concrete", pytest.approx(4.0)) and asm.status(q, theirs, lib) == asm.OFFICE
    path = _path(q)
    asm.assign(q, path, theirs)
    import time

    time.sleep(1.1)
    assert "replaced in the office library" in asm.push(p, walk, lib)  # (5 in now)
    lib_q = asm.Library(tmp_path / "Office")
    assert asm.status(q, theirs, lib_q) == asm.NEWER and asm.newer(q, lib_q) == ["Concrete walk"]
    asm.pull(q, lib_q, "Concrete walk")  # refreshed: what uses it follows
    assert (
        hardscape.layers(q, path)[0] == ("Concrete", pytest.approx(5.0))
        and asm.status(q, theirs, lib_q) == asm.OFFICE
    )
    with pytest.raises(asm.AssemblyError, match="no assembly called"):
        asm.pull(q, lib_q, "Not there")
    asm.rename(q, theirs, "Our walk")  # another name is its own again
    assert asm.status(q, theirs, lib_q) == asm.LOCAL


def test_its_cross_section_as_a_picture(proj):
    p = proj
    t = asm.create(p, asm.PLANTING, "Mulch over fabric", [("Mulch", 3.0), ("Landscape fabric", 0.05)])
    rows = asm.section_rows(p, t)
    assert [(m, i) for m, i, _c in rows] == [("Mulch", pytest.approx(3.0)), ("Landscape fabric", pytest.approx(0.05))]
    px = asm.section_pixels(rows, 200, 100)
    assert px.shape == (100, 200, 4) and px.dtype == np.uint8 and (px[..., 3] == 255).all()
    mid = px[:, 100, :3]
    mulch = tuple(round(v * 255) for v in rows[0][2])
    fabric = tuple(round(v * 255) for v in rows[1][2])
    n_mulch = int((mid == mulch).all(axis=1).sum())
    n_fabric = int((mid == fabric).all(axis=1).sum())
    assert n_mulch > 40 and 3 <= n_fabric <= 6  # (a film is still seen)
    assert tuple(px[50, 3, :3]) == (96, 84, 70)  # the ground beside it


def test_the_ground_round_plants(proj):
    """Fen 261204: "each tree would have the option to have a mulch ring"; a type's default, a
    species' or one plant's own; overlapping rings count once; a Planting Area's own ground wins."""
    p = proj
    mulch = asm.create(p, asm.PLANTING, "Mulch 3 in", [("Mulch", 3.0)])
    chips = asm.create(p, asm.PLANTING, "Wood chip ring", [("Wood chips", 4.0)])
    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    fern = plants.add_species(p, "Fern")
    plants.set_plant_type(p, fern, "Forb")
    a = plants.place_plant(p, oak, 0.0, 0.0, Flat())
    b = plants.place_plant(p, oak, 4.0, 0.0, Flat())  # rings of 3 overlap
    c = plants.place_plant(p, oak, 100.0, 0.0, Flat())
    plants.place_plant(p, fern, 50.0, 50.0, Flat())
    assert asm.ground_rings(p, states.BASE) == {} and asm.ground_of(p, a) == ("", 0.0, "")  # off until asked for
    asm.set_ground(p, "Tree", assembly="Mulch 3 in", radius=3.0)
    assert asm.ground_of(p, "Tree") == ("Mulch 3 in", 3.0, "type") and asm.ground_of(p, a) == (
        "Mulch 3 in",
        3.0,
        "type",
    )
    rings = asm.ground_rings(p, states.BASE)
    assert set(rings) == {"Mulch 3 in"}
    one = shapely.Point(0, 0).buffer(3.0, quad_segs=12).area
    assert one * 2 < rings["Mulch 3 in"].area < one * 3  # a and b overlap: counted once
    # one plant its own radius; a species its own assembly; one plant none at all
    asm.set_ground(p, c, radius=6.0)
    assert asm.ground_of(p, c) == ("Mulch 3 in", 6.0, "own")
    asm.set_ground(p, fern, assembly="Wood chip ring", radius=1.0)
    assert asm.ground_of(p, fern) == ("Wood chip ring", 1.0, "own")
    asm.set_ground(p, b, assembly=asm.NONE)
    rings = asm.ground_rings(p, states.BASE)
    assert set(rings) == {"Mulch 3 in", "Wood chip ring"}
    big = shapely.Point(100, 0).buffer(6.0, quad_segs=12).area
    assert rings["Mulch 3 in"].area == pytest.approx(one + big, rel=1e-6)
    # a Planting Area's own ground wins: the ring inside it isn't counted
    plantareas.add(p, shapely.box(94, -6, 100, 6), "Bed")
    rings = asm.ground_rings(p, states.BASE)
    assert rings["Mulch 3 in"].area == pytest.approx(one + big / 2, rel=0.02)
    # drawn: a surface on the ground an app can show, as big as the rings, in its top layer's colour
    meshes = asm.ground_meshes(p, states.BASE)
    assert set(meshes) == set(rings)
    for name, (pts, tris, colour) in meshes.items():
        ab, ac = pts[tris[:, 1], :2] - pts[tris[:, 0], :2], pts[tris[:, 2], :2] - pts[tris[:, 0], :2]
        area = 0.5 * abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]).sum()
        assert abs(area - rings[name].area) < 0.03 * rings[name].area, name
        assert np.isfinite(pts).all() and len(colour) == 3
    q = {x["assembly"]: x for x in asm.ground_quantities(p, states.BASE)}
    area = q["Mulch 3 in"]["area"]
    assert q["Mulch 3 in"]["layers"][0] == ("Mulch", pytest.approx(3.0), pytest.approx(area * 0.25))
    assert (
        asm.ground_said(p, states.BASE)[0].startswith("Mulch 3 in: ")
        and "cu yd" in asm.ground_said(p, states.BASE)[0]
    )
    with pytest.raises(asm.AssemblyError, match="no planting assembly"):
        asm.set_ground(p, "Tree", assembly="Concrete walk")
    asm.set_ground(p, "Tree", assembly="")
    assert set(asm.ground_rings(p, states.BASE)) == {"Wood chip ring"}
    del mulch, chips


def test_assemblies_in_the_shared_panel(proj, tmp_path, monkeypatch):
    """The list (the project's, then the office's), an assembly's options and buttons, a hardscape's
    Assembly choice, and a plant's ground treatment: described once for both apps."""
    from ridge_core import panel, plantlibrary
    from ridge_core.hostsession import HostSession

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office"))

    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = proj, states.BASE
    lib = asm.Library(tmp_path / "Office")
    lib.rows["Office drive"] = {
        "use": asm.HARDSCAPE,
        "layers": [("Asphalt", 3.0), ("Gravel base", 8.0)],
        "updated": "20260101000000",
    }
    lib.write()
    guid = s.assemblies.add_assembly(asm.HARDSCAPE)
    s.assemblies.add_assembly(asm.PLANTING)
    rows = s.assemblies.assembly_items()
    # 0.33 (Fen 261206: "the name and then the layers can be in one column with just the layers in parentheses
    # after the name"): its thickness first, its layers after its name (not part of it); where it stands on hover
    assert [(r.name, r.info, r.suffix) for r in rows] == [
        ("New hardscape assembly", "8 in", " (Concrete 4 in, Gravel base 4 in)"),
        ("New planting assembly", "3 in", " (Mulch 3 in)"),
        ("Office drive", "11 in", " (Asphalt 3 in, Gravel base 8 in)")]  # fmt: skip
    assert rows[0].label == "New hardscape assembly (Concrete 4 in, Gravel base 4 in)"
    assert asm.LOCAL in rows[0].note_tip and asm.OFFICE_ONLY in rows[2].note_tip
    assert "assemblies" not in panel.NOTE_HEADERS
    s.assemblies.assembly_use = asm.PLANTING
    assert [r.name for r in s.assemblies.assembly_items()] == ["New planting assembly"]
    s.assemblies.assembly_use, s.assemblies.assembly_search = "", "asphalt"  # (found by a material too)
    assert [r.name for r in s.assemblies.assembly_items()] == ["Office drive"]
    s.assemblies.assembly_search = ""
    # selected: its information, read only, and Edit (no pencil in the row: Duplicate and Delete only)
    v = s.assemblies.assembly_options(guid)
    assert not v.fields and [a for a, _l in v.buttons_top] == ["assembly_edit"] and not v.sublist
    assert "Concrete 4 in" in v.lines and "Nothing uses it yet" in v.lines
    row = next(r for r in s.assemblies.assembly_items() if r.id == guid)
    assert [a for a, _ic, _tip in row.actions] == ["assembly_duplicate", "assembly_delete"]
    # Edit: Close without saving, Save (local), Save (office) at the top; its fields and layers changed in a draft
    assert "Editing" in s.assemblies.assembly_action(guid, "assembly_edit")
    v = s.assemblies.assembly_options(guid)
    assert [a for a, _l in v.buttons_top] == ["assembly_close", "assembly_save", "assembly_push"]
    assert [f.key for f, _v in v.fields] == ["Name", "Use", "Description"] and v.sublist == "assembly_layers"
    assert [(it.name, it.info) for it in s.assemblies.assembly_layer_items(guid)] == [
        ("Concrete", "4 in"),
        ("Gravel base", "4 in"),
    ]
    k = s.assemblies.add_assembly_layer(guid)
    assert k == 2 and [it.name for it in s.assemblies.assembly_layer_items(guid)][-1] == "Gravel base"
    s.assemblies.set_assembly_layer(guid, k, "Material", "Bedding sand")
    s.assemblies.set_assembly_layer(guid, k, "Thickness", 2.0)
    assert s.assemblies.move_assembly_layer(guid, k, -1) == 1
    assert [it.name for it in s.assemblies.assembly_layer_items(guid)] == ["Concrete", "Bedding sand", "Gravel base"]
    assert {f.key for f, _v in s.assemblies.assembly_layer_options(guid, 1).fields} == {"Material", "Thickness"}
    # (the draft)
    assert [r[0] for r in s.assemblies.assembly_section(guid)] == ["Concrete", "Bedding sand", "Gravel base"]
    assert asm.layers(proj, proj.model.by_guid(guid)) == [("Concrete", 4.0), ("Gravel base", 4.0)]  # (not yet)
    assert s.assemblies.assembly_dirty() and s.assemblies.assembly_options(guid).lines
    # another clicked while there are changes not saved: this one stays, and it's said
    other = next(r.id for r in s.assemblies.assembly_items() if r.name == "New planting assembly")
    show, said = s.assemblies.assembly_may_show(other)
    assert show == guid and "Save or Close without saving first" in said
    # Close without saving: dropped
    assert "changes dropped" in s.assemblies.assembly_action(guid, "assembly_close")
    assert asm.layers(proj, proj.model.by_guid(guid)) == [("Concrete", 4.0), ("Gravel base", 4.0)]
    # again, and Save (local): kept in the project
    s.assemblies.assembly_action(guid, "assembly_edit")
    s.assemblies.add_assembly_layer(guid)
    s.assemblies.set_assembly_layer(guid, 2, "Material", "Bedding sand")
    s.assemblies.set_assembly_layer(guid, 2, "Thickness", 2.0)
    assert "Bedding sand taken out" in s.assemblies.remove_assembly_layer(guid, 2)
    s.assemblies.set_assembly_option(guid, "Description", "Draft words")
    assert "saved in this project" in s.assemblies.assembly_action(guid, "assembly_save")
    assert not s.assemblies.assembly_editing and proj.model.by_guid(guid).Description == "Draft words"
    assert s.assemblies.assembly_may_show(other) == (other, "")
    # (an edit with nothing changed: closed when another is clicked)
    s.assemblies.assembly_action(guid, "assembly_edit")
    s.assemblies.assembly_picked(other)  # (in the other list, planting: this edit stays)
    assert s.assemblies.assembly_editing == guid
    second = s.assemblies.add_assembly(asm.HARDSCAPE)
    s.assemblies.assembly_picked(second)  # (in its own list: closed)
    assert not s.assemblies.assembly_editing
    asm.remove(proj, proj.model.by_guid(second))
    s.assemblies.assembly_action(guid, "assembly_edit")
    s.assemblies.set_assembly_option(guid, "Description", "The office's standard walk")
    s.assemblies.assembly_action(guid, "assembly_save")
    assert s.assemblies.assembly_items()[0].note_tip.startswith("The office's standard walk")
    # Duplicate: a new one like it, to fork; its type changed while nothing uses it
    assert "made from" in s.assemblies.assembly_action(guid, "assembly_duplicate")
    copy = asm.find(proj, "New hardscape assembly copy")
    assert (
        copy is not None
        and s.assemblies.assembly_made == copy.GlobalId
        and asm.layers(proj, copy) == asm.layers(proj, proj.model.by_guid(guid))
    )
    s.assemblies.set_assembly_option(copy.GlobalId, "Use", asm.PLANTING)
    copy = asm.find(proj, "New hardscape assembly copy")
    assert asm.info(copy)["Use"] == asm.PLANTING and copy.is_a(asm.USES[asm.PLANTING])
    asm.remove(proj, copy)
    s.assemblies.set_assembly_option(guid, "Name", "RDG walk")
    s.assemblies.set_assembly_option(guid, "Layer1Thickness", 5.0)
    s.assemblies.set_assembly_option(guid, "Layer3", "Bedding sand")  # a third layer
    assert (
        asm.summary(proj, proj.model.by_guid(guid)) == "11 in: Concrete 5 in / Gravel base 4 in / Bedding sand 2 in"
    )
    assert [r[0] for r in s.assemblies.assembly_section(guid)] == ["Concrete", "Gravel base", "Bedding sand"]
    office = panel.OFFICE_ROW + "Office drive"
    assert [a for a, _l in s.assemblies.assembly_options(office).buttons] == ["assembly_pull"]
    assert [a for a, _ic, _t in next(r for r in s.assemblies.assembly_items() if r.id == office).actions] == [
        "assembly_pull"
    ]
    assert [r[0] for r in s.assemblies.assembly_section(office)] == ["Asphalt", "Gravel base"]
    assert "brought into the project" in s.assemblies.assembly_action(office, "assembly_pull")
    drive = asm.find(proj, "Office drive")
    assert asm.status(proj, drive, s.assemblies.assembly_library()) == asm.OFFICE
    assert "added in the office library" in s.assemblies.assembly_action(guid, "assembly_push")
    # a hardscape: an assembly, or layers of its own
    hid = s.hardscape.add_hardscape(hardscape.LINEAR, "Path", coords=[(0.0, 0.0, 0.0), (30.0, 0.0, 0.0)])
    f, value = s.hardscape.hardscape_options(hid).fields[0]
    assert f.key == "Assembly" and value == "" and (guid, "RDG walk") in f.choices
    assert not any(f.key == "Layer1" for f, _v in s.hardscape.hardscape_options(hid).fields)  # (0.43: in Lib only)
    assert [a for a, _l in s.hardscape.hardscape_options(hid).buttons] == ["assembly_from_own"]
    hid = s.hardscape.set_hardscape_option(hid, "Assembly", guid)
    v = s.hardscape.hardscape_options(hid)
    assert v.fields[0][1] == guid and not any(f.key.startswith("Layer") for f, _v in v.fields)
    # (0.31, Fen 261205: its build-up said, without "(edit it under Assemblies)")
    assert any(line.startswith("11 in: ") for line in v.lines) and not any("edit it under" in x for x in v.lines)
    # (what the assemblies list picks for the selected hardscape)
    assert s.assemblies.assembly_of_selected(hid) == guid
    with pytest.raises(asm.AssemblyError, match="in use: duplicate it"):
        s.assemblies.set_assembly_option(guid, "Use", asm.PLANTING)
    hid = s.hardscape.set_hardscape_option(hid, "Assembly", "")
    assert hardscape.layers(proj, proj.model.by_guid(hid))[0] == ("Concrete", pytest.approx(5.0))
    # 0.43: its own layers made an assembly of their own, which it follows
    said = s.assemblies.assembly_action(hid, "assembly_from_own")
    mine = asm.of(proj.model.by_guid(hid))
    assert mine is not None and mine.Name == "Path layers" and "Lib > Assemblies" in said
    assert asm.layers(proj, mine)[0] == ("Concrete", pytest.approx(5.0)) and s.last_assembly == mine.GlobalId
    assert not s.hardscape.hardscape_options(hid).buttons
    assert "removed" in s.assemblies.assembly_action(guid, "assembly_remove")
    # a plant type's, a species' ground
    assert "starter assemblies added" in s.assemblies.add_starter_assemblies()
    oak = plants.add_species(proj, "Oak")
    plants.set_plant_type(proj, oak, "Tree")
    plants.place_plant(proj, oak, 0.0, 0.0, Flat())
    assert s.timeline.set_type_default("Tree", "GroundTreatment", "Mulch 3 in") == "ground"
    s.timeline.set_type_default("Tree", "GroundRadius", 3.0)
    fields = {f.key: (f, v) for f, v in s.plants.species_options(oak.GlobalId).fields}  # (0.43: in Lib › Plants)
    assert fields["GroundTreatment"][1] == "Mulch 3 in" and fields["GroundRadius"][1] == 3.0
    assert "(its type's)" in fields["GroundTreatment"][0].label
    s.plants.set_plant_option(oak.GlobalId, "GroundRadius", 5.0)
    assert asm.ground_of(proj, oak) == ("Mulch 3 in", 5.0, "own")
    assert s.hardscape.ground_said()[0].startswith("Mulch 3 in: 78 sq ft")  # (a ring of 5: about 78.5 sq ft)
    kinds = {f.key for f, _v in panel.type_defaults_options(proj, "Tree").fields}
    assert {"GroundTreatment", "GroundRadius"} <= kinds


def test_one_plants_own_ground_leaves_its_species_alone(proj):
    """0.26: a plant given its own radius changed every plant of its species (the property set was
    found on its type and written there). A set written on an element is the element's own."""
    p = proj
    asm.add_starter(p)
    oak = plants.add_species(p, "Quercus alba")
    a = plants.place_plant(p, oak, -10.0, 8.0, Flat())
    b = plants.place_plant(p, oak, 0.0, -8.0, Flat())
    asm.set_ground(p, oak, assembly="Mulch 3 in", radius=4.0)
    asm.set_ground(p, a, radius=10.0)
    assert asm.ground_of(p, a) == ("Mulch 3 in", 10.0, "own")
    assert asm.ground_of(p, b) == ("Mulch 3 in", 4.0, "species") and asm.ground_of(p, oak)[1] == 4.0
