"""0.71.0 in QGIS: Structures."""

import importlib.util
from pathlib import Path

from test_session import _panel, session, site_layers  # noqa: F401 (the fixtures)


def test_label_structures_select_its_outline_and_layers_last(session, tmp_path):  # noqa: F811
    """Fen 261215: "Above the list, strutures should have a check box toggle called "label structures""; "a button to
    select all the objects in the selected building"; "change "its layers" to just layers and place at the bottom"."""
    from ridge_qgis.ridge_core import panel

    spec = importlib.util.spec_from_file_location("architects_ifc", Path(__file__).parents[2] / "core" / "tests"
                                                  / "architects_ifc.py")  # fmt: skip
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    s = session
    d = _panel(s)
    d.refresh_ui()
    oe, on, oh = s.project.origin
    mm = s.project.length_unit.metres * 1000.0
    (tmp_path / "arch").mkdir()
    path = mod._architects_ifc(tmp_path / "arch" / "House.ifc", (oe + 10.0) * mm, (on + 20.0) * mm, oh * mm)
    prov = d.lists["buildings"].provider
    b = prov.link_model(str(path))
    lyr = s.layer("buildings")
    assert lyr is not None and not lyr.labelsEnabled()  # (off at first)
    d.structure_labels_box.setChecked(True)
    assert lyr.labelsEnabled()
    s.load_buildings()
    assert s.layer("buildings").labelsEnabled()  # (and after the layer is loaded again)
    prov.action(b, "building_select")
    assert s.layer("buildings").selectedFeatureCount() == 1
    v = prov.options(b)
    assert [a for a, _l in v.buttons] == [
        "building_select",
        "linked_centre",
        "building_remove_part",
    ] and v.sublist == "linked_layers"
    assert panel.LABELS["linked_layers"] == "Layers"
    assert "Scale" in [f.key for f, _v in v.fields]


def test_a_plan_drawn_on_the_map_cuts_and_draws_its_lines(session):  # noqa: F811
    """Fen 261215: Plans under General, beneath Sections: drawn on the map, its elevation, what it cuts as lines."""
    import numpy as np
    from test_session import CX, CY

    from ridge_qgis.ridge_core import structures

    s = session
    d = _panel(s)
    d.refresh_ui()
    assert "plans" in d.lists and d.sections["plans"].isCheckable()
    p = s.project
    cx, cy = p.local_points(np.array([[CX, CY, 0.0]]))[0, :2]
    from ridge_qgis.ridge_core.sampling import GradeSampler

    z0 = float(GradeSampler(p, s.sid).sample(np.array([[cx, cy]]))[0])
    b = structures.new_building(p)
    v = np.array([[0, 0, 0], [10, 0, 0], [10, 8, 0], [0, 8, 0], [0, 0, 9], [10, 0, 9], [10, 8, 9], [0, 8, 9]], float)
    v += (cx - 5.0, cy - 4.0, z0 - 1.0)
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    structures.make_part(p, b, "WALL", "Box", v, f)
    corners = [p.to_map_xy(cx - 20, cy - 20), p.to_map_xy(cx + 20, cy - 20), p.to_map_xy(cx + 20, cy + 20),
               p.to_map_xy(cx - 20, cy + 20)]  # fmt: skip
    ident = d._kept_drawn("plans", "plan_draw", corners)
    assert ident and s.kept_used("plans") == ident and d.sections["plans"].isChecked()
    lyr = s.layer("plan_cut")
    assert lyr is not None
    assert "building" in {f["kind"] for f in lyr.getFeatures()}
    d.sections["plans"].setChecked(False)  # (switched off: nothing drawn)
    assert s.layer("plan_cut").featureCount() == 0
    v = d.lists["plans"].provider.options(ident)
    assert [f.key for f, _v in v.fields] == [
        "Elevation",
        "Depth",
        "Ghost",
        "GhostOpacity",
    ] and not v.buttons  # (its camera: Blender's)
