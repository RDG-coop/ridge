"""Core helpers for QGIS multi-phase layout views: naming, panel slots, and per-phase plant dates."""

from ridge_core import panel
from ridge_core.naming import Names


def test_phase_layout_naming_and_panel_entries():
    assert Names.phase_group("Existing") == "Phase: Existing"
    assert Names.phase_group("Proposed", stale=True) == "Phase: Proposed (stale)"
    assert Names.phase_group("Proposed", state_name="Option A") == "Phase: Proposed — Option A"
    assert Names.phase_group("Proposed", stale=True, state_name="Option A") == "Phase: Proposed — Option A (stale)"
    assert Names.phase_theme("Proposed") == "Ridge: Proposed"
    assert Names.phase_theme("Proposed", state_name="Option A") == "Ridge: Proposed — Option A"
    assert "slot:phase_layouts" in panel.section("general").rows
    for key in ("phase_layouts", "phase_layouts_update", "phase_layouts_rebuild"):
        assert key in panel.LABELS and key in panel.TIPS


def test_stale_states_tracks_iterations_individually():
    from shapely.geometry import Polygon

    from ridge_core import pads, phases, regrade, states
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Test", 6590, 0.0, 0.0)
    phases.ensure(p)
    opt_a = states.create_state(p, "Option A", "base")
    reg = states.StateRegistry.of(p)
    # Mark Base as up-to-date by matching its input signature, leaving Option A out of date
    base_sig = regrade._inputs_signature(p, "base", regrade.StartingTerrain(p, "proposed").signature())
    reg.set_signature("base", base_sig)
    # Add an enabled grading area on Option A so its signature differs from empty stored
    op = pads.add_pad(p, Polygon([(0, 0), (10, 0), (10, 10), (0, 10)]), 950.0, sid=opt_a)
    assert op is not None
    p.forget("stale")
    assert opt_a in regrade.stale_states(p)
    assert "base" not in regrade.stale_states(p)
    assert "proposed" in regrade.stale(p)
    # Regression guard: _cover_if_changed must run cleanly with seen is None
    assert isinstance(regrade._cover_if_changed(p, ["proposed"]), bool)


def test_plant_life_for_phase_uses_each_phases_own_date():
    from ridge_core import phases, plantlife, plants, states
    from ridge_core.hostsession import HostSession
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("Test", 6590, 0.0, 0.0)
    phases.ensure(p)
    phases.set_phase_date(p, "existing", "20260101")
    phases.set_phase_date(p, "proposed", "20360101")
    sp = plants.add_species(p, "Red oak", "Quercus rubra")
    plants.set_plant_type(p, sp, "Tree")
    plantlife.set_value(p, sp, "MatureSpread", 40.0)
    plantlife.set_value(p, sp, "MatureAge", 20.0)
    plantlife.set_value(p, sp, "PlantedWidth", 4.0)
    plantlife.set_value(p, sp, "PlantedAge", 2.0)

    class _Sampler:
        def sample(self, _xy):
            return [0.0]

    el = plants.place_plant(p, sp, 10.0, 10.0, _Sampler(), sid="base-existing")
    plants.set_status(p, [el], "existing", "New")
    s = HostSession()
    s.project = p
    s.sid = "base-existing"

    at_ex = s.timeline.plant_life_for_phase([el], "existing")
    at_pr = s.timeline.plant_life_for_phase([el], "proposed")
    assert at_ex[el.GlobalId]["spread"] < at_pr[el.GlobalId]["spread"]
