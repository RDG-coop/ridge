"""Assemblies in QGIS (0.26, Fen 261204): the list under Hardscape and under Planting Areas with a
filter and the picked one's cross-section, pushing to the office library asked twice, and the ground
treated round plants as a layer."""

from test_session import _panel, _pump, session, site_layers  # noqa: F401 (the fixtures)


def _names(lst):
    """The rows' names (0.33: each row reads "Name (its layers)")."""
    out = []
    for k in range(lst.tree.topLevelItemCount()):
        text = lst.tree.topLevelItem(k).text(1).strip()
        out.append(text.split(" (")[0].rstrip(" •"))
    return out


def test_the_assemblies_lists_and_the_ground_round_plants(session, tmp_path, monkeypatch):  # noqa: F811
    from ridge_qgis import panel_qt
    from ridge_qgis.ridge_core import assemblies, plantlibrary, plants
    from ridge_qgis.ridge_core.sampling import GradeSampler

    monkeypatch.setenv(plantlibrary.ENV, str(tmp_path / "Office library"))
    s = session
    grade = GradeSampler(s.project, s.sid)
    oak = s.project.model.by_guid(s.plants.add_plant_kind("Quercus alba", "Tree"))
    for k in range(3):
        plants.place_plant(s.project, oak, 4.0 * k, 0.0, grade, sid=s.sid)
    s.load_layers()
    d = _panel(s)
    hard, plant = d.lists["assemblies_hardscape"], d.lists["assemblies_planting"]
    assert _names(hard) == [] and _names(plant) == []
    hard.provider.add_starter()
    assert "Concrete walk" in _names(hard) and "Mulch 3 in" in _names(plant)
    assert "Mulch 3 in" not in _names(hard) and "Concrete walk" not in _names(plant)  # (each caret its own use)

    # the filter: by name or by material
    hard.provider.search = "gravel"
    hard.refresh()
    got = _names(hard)
    assert got and all("ravel" in n or "ravel" in assemblies.summary(s.project, assemblies.find(s.project, n))
                       for n in got)  # fmt: skip
    hard.provider.search = ""
    hard.refresh()

    # picked: its cross-section drawn, its layers named
    walk = assemblies.find(s.project, "Concrete walk")
    hard.select_id(walk.GlobalId)
    _pump(0.1)
    pic = hard.provider.picture.pixmap()
    assert pic is not None and pic.width() == 256 and not hard.provider.picture.isHidden()
    # 0.30 (Fen 261205): its layers are named on its own row, in grey after its name; no text under the picture
    assert hard.provider.said.text() == "" and hard.provider.said.isHidden()
    row = next(it for it in s.assemblies.assembly_items() if it.id == walk.GlobalId)
    assert row.suffix.startswith(" (Concrete 4 in") and row.info
    # 0.33 (Fen 261206): one column, "Name (its layers)"; the row's icons Duplicate and Delete; picked, its
    # information read only and Edit between the list and it; in Edit, Close without saving / Save (local) /
    # Save (office) at the top, its layers a real list, changes kept only when saved
    assert hard.tree.isColumnHidden(5) and hard.tree.isColumnHidden(2) and not hard.tree.isColumnHidden(6)
    from qgis.PyQt.QtWidgets import QPushButton, QToolButton

    item = next(hard.tree.topLevelItem(k) for k in range(hard.tree.topLevelItemCount())
                if hard.tree.topLevelItem(k).data(1, 256) == walk.GlobalId)  # fmt: skip
    assert item.text(1).startswith("Concrete walk (Concrete 4 in")
    icons = hard.tree.itemWidget(item, 6).findChildren(QToolButton)
    assert [b.objectName() for b in icons] == ["ridge_row_assembly_duplicate", "ridge_row_assembly_delete"]

    def top():
        from qgis.PyQt.QtWidgets import QWidget

        bars = [w for w in hard.findChildren(QWidget, "ridge_buttons_top") if not w.isHidden()]
        return {b.objectName(): b for b in bars[-1].findChildren(QPushButton)} if bars else {}

    assert list(top()) == ["ridge_assembly_edit"]
    top()["ridge_assembly_edit"].click()
    _pump(0.1)
    hard = d.lists["assemblies_hardscape"]
    assert s.assemblies.assembly_editing == walk.GlobalId, d.status_text.text() if hasattr(d, "status_text") else ""
    assert list(top()) == ["ridge_assembly_close", "ridge_assembly_save", "ridge_assembly_push"]
    layers = hard.sub
    assert layers is not None and [it.name for it in layers.provider.items()] == ["Concrete", "Gravel base"]
    assert "move_up" in layers.buttons or "up" in layers.buttons or len(layers.buttons) >= 4
    layers.provider.add()
    layers.provider.move("2", -1)
    assert [it.name for it in s.assemblies.assembly_layer_items(walk.GlobalId)] == [
        "Concrete",
        "Gravel base",
        "Gravel base",
    ]
    assert assemblies.layers(s.project, walk) == [("Concrete", 4.0), ("Gravel base", 4.0)]  # (a draft until saved)
    layers.provider.remove("1")
    assert len(s.assemblies.assembly_layer_items(walk.GlobalId)) == 2
    top()["ridge_assembly_close"].click()
    _pump(0.1)
    hard = d.lists["assemblies_hardscape"]

    # pushing to the office library asks twice; saying no to either leaves the library alone
    asked = []
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: asked.append(q) or len(asked) != 2)
    hard.provider.action(walk.GlobalId, "assembly_push")
    assert len(asked) == 2 and "Concrete walk" not in s.assemblies.assembly_library().rows
    asked.clear()
    monkeypatch.setattr(panel_qt, "ask", lambda parent, q: asked.append(q) or True)
    hard.provider.action(walk.GlobalId, "assembly_push")
    assert len(asked) == 2 and "Concrete walk" in s.assemblies.assembly_library().rows

    # the ground round plants: off until asked for; then a layer in the Planting group, an assembly a feature
    assert s.layer("ground_rings") is None
    assert s.timeline.set_type_default("Tree", "GroundTreatment", "Mulch 3 in") == "ground"
    s.timeline.set_type_default("Tree", "GroundRadius", 3.0)
    d.show_ground_rings()
    lyr = s.layer("ground_rings")
    feats = list(lyr.getFeatures())
    assert len(feats) == 1 and feats[0]["assembly"] == "Mulch 3 in"
    one = 3.14159 * 9.0
    assert one < feats[0]["area"] < 3 * one  # three rings 4 apart with a radius of 3: overlapping, counted once
    plant.select_id(assemblies.find(s.project, "Mulch 3 in").GlobalId)
    _pump(0.1)
    assert "cu yd" in plant.provider.said.text()
    s.timeline.set_type_default("Tree", "GroundTreatment", assemblies.NONE)
    d.show_ground_rings()
    assert s.layer("ground_rings").featureCount() == 0
