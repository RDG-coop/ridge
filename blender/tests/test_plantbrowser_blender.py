"""The plant browser in Blender (0.23, Fen 261203): the same Find / Type / Show, Type ▸ Species ▸ Plant
and office plant library as QGIS, from the shared panel."""

import bpy
from test_blender import addon, opened  # noqa: F401 (the fixtures)


def test_the_browser_and_the_office_library(opened, tmp_path, monkeypatch):  # noqa: F811
    from test_blender import _Layout

    from ridge_blender import lists, ui
    from ridge_blender.ridge_core import plantlibrary, plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office library"))
    s = opened
    oak = plants.add_species(s.project, "Quercus alba", "Quercus alba")
    plants.set_plant_type(s.project, oak, "Tree")
    g = GradeSampler(s.project, s.sid)
    mine = [plants.place_plant(s.project, oak, -50.0 + 6 * k, -60.0, g, sid=states.BASE) for k in range(3)]
    s.build_view()
    lists.sync()
    wm = bpy.context.window_manager

    def idents():
        return [r.ident for r in wm.ridge_list_plants]

    assert idents()[0] == "type:Tree" and oak.GlobalId not in idents()  # (0.29: only the types at first)
    bpy.ops.ridge.list_caret(key="plants", ident="type:Tree")
    assert idents()[:2] == ["type:Tree", oak.GlobalId]
    rows = {r.ident: r for r in wm.ridge_list_plants}
    assert rows[oak.GlobalId].has_eye and not rows["type:Tree"].has_eye
    # 0.24.1 (Fen 261204: "the arrows feel janky"): picking the species only selects it (its plants
    # selected in the view); its caret button opens it, and closes it again
    assert (rows["type:Tree"].level, rows["type:Tree"].caret) == (0, "open")
    assert (rows[oak.GlobalId].level, rows[oak.GlobalId].caret) == (1, "closed")
    before = idents()
    assert lists.select("plants", oak.GlobalId) and idents() == before
    assert {o.get("ridge_guid") for o in bpy.context.selected_objects} == {p.GlobalId for p in mine}
    bpy.ops.ridge.list_caret(key="plants", ident=oak.GlobalId)
    assert [p.GlobalId for p in mine] == idents()[2:5]
    opened_rows = {r.ident: r for r in wm.ridge_list_plants}
    assert opened_rows[oak.GlobalId].caret == "open" and opened_rows[mine[0].GlobalId].level == 2
    assert lists.current("plants") == oak.GlobalId  # the picked row stays picked
    bpy.ops.ridge.list_caret(key="plants", ident=oak.GlobalId)
    assert idents() == before
    bpy.ops.ridge.list_caret(key="plants", ident=oak.GlobalId)
    # the row is drawn as a tree: indented, a caret button, its level's icon

    drawn = []
    row = next(r for r in wm.ridge_list_plants if r.ident == mine[0].GlobalId)
    lists.RIDGE_UL_items.draw_item(None, bpy.context, _Layout(drawn), None, row, 0, None, "")
    assert not [x for x in drawn if x[0] == "operator" and x[1] == "ridge.list_caret"]  # a plant: no caret
    drawn = []
    row = next(r for r in wm.ridge_list_plants if r.ident == oak.GlobalId)
    lists.RIDGE_UL_items.draw_item(None, bpy.context, _Layout(drawn), None, row, 0, None, "")
    assert [x for x in drawn if x[0] == "operator" and x[1] == "ridge.list_caret"]
    assert {o.get("ridge_guid") for o in bpy.context.selected_objects} == {p.GlobalId for p in mine}
    # a plant: its own options; the Plant library still shows its species
    assert lists.select("plants", mine[0].GlobalId)
    assert lists.current("plant_library") == oak.GlobalId
    lists.set_option("plants", mine[0].GlobalId, "PlantedDate", "2029-05-01")
    assert "✎" in {r.ident: r for r in wm.ridge_list_plants}[mine[0].GlobalId].prefix
    # the filter
    lists.set_option("plant_filter", "filter", "PlantOfType", "Forb")
    assert idents() == [] or "type:Tree" not in idents()
    lists.set_option("plant_filter", "filter", "PlantOfType", "")
    # the office library: its folder set, this project's species saved into it
    lists.set_option("office_library", "library", "LibraryFolder", str(tmp_path / "Office library"))
    bpy.ops.ridge.list_action(key="office_library", action="library_save")
    assert plantlibrary.PlantLibrary.open(tmp_path / "Office library").find("Quercus alba")
    # the panel draws the filter and the list (no ▲ ▼); the office library is Lib › Plants' (0.83.0, Fen 261217)
    log = []
    ui.RIDGE_PT_planting.draw(type("P", (), {"layout": _Layout(log)})(), bpy.context)
    assert not [x for x in log if x[0] == "operator" and x[1] == "ridge.list_move"]
    assert ("label", "Office plant library") not in log
    log = []
    ui.RIDGE_PT_plant_species.draw(type("P", (), {"layout": _Layout(log)})(), bpy.context)
    assert ("label", "Office plant library") in log


def test_a_model_for_a_whole_type_with_exceptions(opened):  # noqa: F811
    """Fen 261204: "we should be able to set a model by overall type too. So when I click on
    'trees' ... that selection apply to all trees (unless specific trees have exceptions)", and the
    section is called Plant Visualization."""
    from test_blender import _Layout
    from test_plant_looks_blender import _tree

    from ridge_blender import lists, plant_models, ui
    from ridge_blender.ridge_core import panel as core_panel
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    assert core_panel.LABELS["plant_library"] == "Plant Visualization"
    s = opened
    g = GradeSampler(s.project, s.sid)
    species = {}
    for k, name in enumerate(("Quercus alba", "Acer rubrum", "Betula nigra")):
        t = plants.add_species(s.project, name, name)
        plants.set_plant_type(s.project, t, "Tree")
        plants.place_plant(s.project, t, -50.0 + 8 * k, -60.0, g, sid=states.BASE)
        species[name] = t
    shrub = plants.add_species(s.project, "Ilex glabra", "Ilex glabra")
    plants.set_plant_type(s.project, shrub, "Shrub")
    s.build_view()
    lists.sync()
    # one species has a model of its own
    own = _tree("Own oak model")
    plant_models.use_selected(s, species["Quercus alba"].GlobalId, [own], render=False)
    oak_mesh = plant_models.model_mesh(species["Quercus alba"])
    oak_faces = len(oak_mesh.polygons)
    assert plant_models.has_own_model(species["Quercus alba"])
    # the Trees row picked: Plant Visualization offers one model for all trees
    assert lists.select("plants", "type:Tree") and lists.picked_plant_type() == "Tree"
    log = []
    ui._plant_library(_Layout(log), bpy.context)
    labels = [x[1] for x in log if x[0] == "label"]
    assert "Plant Visualization" in labels and "All trees" in labels
    assert [x for x in log if x[0] == "operator" and x[1] == "ridge.use_selected_model"]
    model = _tree("A tree for all")
    r = plant_models.use_selected_for_type(s, "Tree", [model], render=False)
    assert sorted(r["given"]) == ["Acer rubrum", "Betula nigra"] and r["kept"] == ["Quercus alba"]
    for name in ("Acer rubrum", "Betula nigra"):
        me = plant_models.model_mesh(species[name])
        assert (
            me is not None
            and me.get(plant_models.FROM_TYPE) == "Tree"
            and not plant_models.has_own_model(species[name])
        )
    assert plant_models.model_mesh(species["Quercus alba"]) is oak_mesh and len(oak_mesh.polygons) == oak_faces
    assert plant_models.model_mesh(shrub) is None  # another type: untouched
    # the type's model given again replaces the ones it gave, never an exception
    r = plant_models.use_selected_for_type(s, "Tree", [model], render=False)
    assert sorted(r["given"]) == ["Acer rubrum", "Betula nigra"] and r["kept"] == ["Quercus alba"]


def test_a_plant_picked_in_the_view_is_picked_in_the_list(opened):  # noqa: F811
    """Fen 261204: "especially in blender but both, can selecting a plant in the viewport select it
    in the plant list?" Its type and species open and its own row is picked, where its options
    (its planting date, its status) are; the list following the view never selects back."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants

    s = opened
    lists.sync()
    objs = s.plant_objects()
    for o in objs:
        o.select_set(False)
    obj = objs[-1]
    guid = obj["ridge_guid"]
    t = __import__("ifcopenshell").util.element.get_type(s.project.model.by_guid(guid))
    s.plants.plant_browser.open_type = s.plants.plant_browser.open_species = None  # its type closed: no row for it
    lists.sync_list("plants")
    assert guid not in [r.ident for r in bpy.context.window_manager.ridge_list_plants]
    assert not lists.follow_view_selection() or bpy.context.view_layer.objects.active is obj  # (nothing active yet)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    assert lists.follow_view_selection()
    assert lists.current("plants") == guid
    assert (
        s.plants.plant_browser.open_type == plants.plant_type(t) and s.plants.plant_browser.open_species == t.GlobalId
    )
    assert [o for o in objs if o.select_get()] == [obj]  # the view's selection is as the user made it
    assert not lists.follow_view_selection()  # already picked: nothing to do
    other = next(o for o in objs if o is not obj)
    other.select_set(True)
    bpy.context.view_layer.objects.active = other
    assert lists.follow_view_selection() and lists.current("plants") == other["ridge_guid"]
    assert {o.name for o in objs if o.select_get()} == {obj.name, other.name}  # both still selected
    bpy.context.view_layer.objects.active = next(
        o for o in bpy.context.view_layer.objects if o.get("ridge_kind") != "plant"
    )
    assert not lists.follow_view_selection()  # (not a plant: the list keeps its pick)


def test_picking_a_species_stays_on_the_species(opened):  # noqa: F811
    """Fen 261205: "When I select say a species, it automatically drops the carrot and selected one of
    the plants, its not letting me change the settings for that species." Picking the species selects
    its plants in the view (one of them active); Blender then told the list the active object changed,
    and the list went to that plant."""
    from ridge_blender import lists
    from ridge_blender.ridge_core import plants, states
    from ridge_blender.ridge_core.sampling import GradeSampler

    s = opened
    oak = plants.add_species(s.project, "Quercus alba", "Quercus alba")
    plants.set_plant_type(s.project, oak, "Tree")
    g = GradeSampler(s.project, s.sid)
    for k in range(3):
        plants.place_plant(s.project, oak, -50.0 + 6 * k, -60.0, g, sid=states.BASE)
    s.build_view()
    lists.sync()
    assert [r.ident for r in bpy.context.window_manager.ridge_list_plants][0].startswith("type:")
    bpy.ops.ridge.list_caret(key="plants", ident="type:Tree")
    assert lists.select("plants", oak.GlobalId)
    lists.follow_view_selection()  # (as Blender calls it when the active object changes)
    assert lists.current("plants") == oak.GlobalId
    assert s.plants.plant_browser.open_species != oak.GlobalId  # (its caret was not pressed)
