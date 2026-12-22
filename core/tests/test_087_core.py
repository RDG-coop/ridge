"""0.87.0: a species' row in Planting sets how all its plants were planted; the Graded ground tolerance; a new
project's meshes are never a grid."""

import numpy as np
from test_grading import proj  # noqa: F401 (the fixture)
from test_plantbrowser import site  # noqa: F401 (the fixture)

from ridge_core import plantbrowser, terrain_display


def _field(view, key):
    return next(((f, v) for f, v in view.fields if f.key == key), None)


def test_a_species_row_sets_how_all_its_plants_were_planted(site):  # noqa: F811
    """Fen 261217: "it looks like the correct settings when I click on an individual plant, these same [settings]
    should be available for species too, as species might be planted in runs where all those settings would be the
    same"."""
    s, t, els = site
    oak = t["oak"].GlobalId
    oaks = [e for e in els if plantbrowser.ifcopenshell.util.element.get_type(e) == t["oak"]]
    assert len(oaks) == 3
    view = s.plants.plant_options(oak)
    f, v = _field(view, plantbrowser.RUN + "PlantedHeight")
    assert f.inherited and "(its species')" in f.label  # (none of them has its own: its species', grey)
    assert _field(view, plantbrowser.RUN + "PlantedDate") and _field(view, plantbrowser.RUN + "GroundTreatment")
    s.plants.set_plant_option(oak, plantbrowser.RUN + "PlantedHeight", 6.5)
    assert all(plantbrowser.plant_own(e).get("PlantedHeight") == 6.5 for e in oaks)
    f, v = _field(s.plants.plant_options(oak), plantbrowser.RUN + "PlantedHeight")
    assert v == 6.5 and f.own and "(its plants')" in f.label and f.buttons
    # one of them given another height: the row says so, and still sets them all
    s.plants.set_plant_option(oaks[0].GlobalId, "PlantedHeight", 9.0)
    f, v = _field(s.plants.plant_options(oak), plantbrowser.RUN + "PlantedHeight")
    assert "(mixed)" in f.label
    # ×: every one takes its species' again
    assert s.plants.plant_action(oak, plantbrowser.CLEAR + plantbrowser.RUN + "PlantedHeight")
    assert all("PlantedHeight" not in plantbrowser.plant_own(e) for e in oaks)
    f, v = _field(s.plants.plant_options(oak), plantbrowser.RUN + "PlantedHeight")
    assert f.inherited
    # another species' plants were never touched
    maple = [e for e in els if plantbrowser.ifcopenshell.util.element.get_type(e) == t["maple"]]
    assert all(not plantbrowser.plant_own(e) for e in maple)


def test_a_new_project_is_never_given_a_grid(proj, monkeypatch):  # noqa: F811
    """Fen 261217: "I want to make sure grid is not being defaulted to anywhere"."""
    p = proj
    monkeypatch.setattr(terrain_display, "user_defaults", lambda: {})
    assert terrain_display.precision(p)["exact"]["project"]["mesh"] == "grid"  # (a file from before 0.87: as built)
    terrain_display.new_project_meshes(p)
    prec = terrain_display.precision(p)
    assert {z["mesh"] for mode in prec.values() for z in mode.values()} == {"quality"}
    # this computer's own defaults still have their say
    monkeypatch.setattr(terrain_display, "user_defaults",
                        lambda: {"precision": {"exact": {"project": {"mesh": "triangles"}}}})  # fmt: skip
    terrain_display.set_precision(p, "exact", "project", "mesh", "triangles")
    terrain_display.new_project_meshes(p)
    assert terrain_display.precision(p)["exact"]["project"]["mesh"] == "triangles"


def test_the_graded_ground_tolerance(proj):  # noqa: F811
    """Fen 261217: "Can we have another setting for that as I think that will want to be much higher resolution":
    one number, for the ground the operations shape in every phase after Existing; not set, all is as it was."""
    from test_085_core import _graded, _view

    from ridge_core import finish, grading, regrade, states
    from ridge_core.refresh import refresh

    p = proj
    _graded(p)
    key0 = terrain_display.grading_key(p)
    assert terrain_display.graded_tolerance(p) == 0.0 and terrain_display.design_tolerance(p, states.BASE) == 0.0
    terrain_display.set_graded_tolerance(p, 0.1)
    assert terrain_display.grading_key(p) != key0  # (graded again with it)
    assert terrain_display.design_tolerance(p, states.BASE) == 0.1
    existing = next(s["id"] for s in states._registry(p) if s.get("phase") == "existing")
    assert terrain_display.design_tolerance(p, existing) == 0.0  # (the survey's own phase: the ground's tolerance)
    terrain_display.set_graded_ground(p, "once")
    refresh(p)
    rep = regrade.last_finish(p, states.BASE)
    assert rep["groups"] >= 1 and not rep["left"] and rep["moved"] <= finish.tolerance(p) * 1.05
    assert sum(len(t.triangles) for t in _view(p).values()) > 0
    terrain_display.set_graded_tolerance(p, 0.0)
    terrain_display.set_graded_ground(p, "operations")
    assert terrain_display.grading_key(p) == key0
    assert np.isfinite(grading.params(grading.elements(p)[0])["points"]).all()
