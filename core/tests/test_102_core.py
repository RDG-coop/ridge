"""0.102.0 (Fen 261220) in the core: Ridge Points' trees and buildings removed, brought in again, into a Forest."""

import ifcopenshell.validate
from test_100_core import _scan_site

from ridge_core import fromscan, plants, structures
from ridge_core.hostsession import HostSession


def _session(p, gp):
    s = HostSession()
    s.project, s.sid = p, "base-existing"
    s.scan.set_scan_file(gp)
    return s


def test_bring_in_again_takes_out_what_is_left_out_now(tmp_path):
    """Site D, Fen 261220: brought in again within the ground, "it still brought in all the buildings outside": they
    were the ones from before. Now what is left out this time is taken out, unless changed here; the report says which
    is which; the default is all the ground Ridge uses; the trees go into a Forest."""
    p, gp = _scan_site(tmp_path)
    assert fromscan.settings(p)["within"] == fromscan.WITHIN_GROUND
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    (trees, builds), said = s.scan.bring_in_scan_again()
    assert trees.added == 3 and builds.added == 3
    woods = next(t for t in plants.species_types(p).values() if t.Name == fromscan.FOREST_SPECIES)
    assert plants.is_forest(woods) and len(plants.plants_of(p, woods)) == 3
    moved = fromscan.scanned(p, "building")[-1]  # (changed here: renamed and moved)
    s.structures.rename_building(moved.GlobalId, "Our barn")
    import numpy as np

    from ridge_core import structures as st

    st.move(p, moved, 1.0, 0.0)
    fromscan.set_settings(p, within=fromscan.WITHIN_PROJECT)
    (trees, builds), said = s.scan.bring_in_scan_again()
    assert trees.removed == 2 and builds.removed == 1 and builds.updated == 1
    assert "1 changed here, so kept though left out now: Our barn" in said
    assert "changed here since" not in said  # (0.101's wrong word for those only left out)
    assert len(fromscan.scanned(p, "tree")) == 1 and len(structures.buildings(p)) == 2
    assert np is not None


def test_remove_what_was_brought_in_and_let_go_of_the_file(tmp_path):
    """Fen 261220: "if I brought in things from Ridge points, how do I remove that ridge points import?"."""
    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    keep = fromscan.scanned(p, "building")[0]
    from ridge_core import structures as st

    st.move(p, keep, 2.0, 0.0)
    came = s.scan.scan_came_in()
    assert came["trees"] == 3 and came["buildings"] == 3 and came["changed"] == [keep.Name]
    said = s.scan.remove_scan_all(keep_changed=True)
    assert "3 trees and 2 buildings" in said and keep.Name in said
    assert fromscan.scanned(p, "tree") == [] and [b.GlobalId for b in fromscan.scanned(p, "building")] == [
        keep.GlobalId]  # fmt: skip
    s.scan.remove_scan_all(keep_changed=False)
    assert fromscan.scanned(p, "building") == []
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [x for x in log.statements if x.get("level") == "Error"], log.statements[:3]
    s.scan.forget_scan_file()
    assert s.scan.scan_run is None and s.scan.scan_path == ""


def test_buildings_follow_buildings_as_unless_made_ifc_by_hand(tmp_path):
    """Site D, Fen 261220: buildings brought in full in 0.99 stayed full when brought in again; one made IFC with Make IFC
    stays so."""
    p, gp = _scan_site(tmp_path, n=2)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL, buildings_as="ifc")
    run = fromscan.open_run(gp)
    fromscan.bring_in_buildings(p, run)
    assert not any(fromscan.is_light(b) for b in fromscan.scanned(p, "building"))
    fromscan.set_settings(p, buildings_as="light")
    fromscan.bring_in_buildings(p, fromscan.open_run(gp))
    assert all(fromscan.is_light(b) for b in fromscan.scanned(p, "building"))
    first = fromscan.scanned(p, "building")[0]
    full = fromscan.make_ifc(p, first)
    fromscan.bring_in_buildings(p, fromscan.open_run(gp))
    kinds = {b.Name: fromscan.is_light(b) for b in fromscan.scanned(p, "building")}
    assert kinds[full.Name] is False and list(kinds.values()).count(True) == 1


def test_a_forests_tree_moved_to_a_species_of_its_own(tmp_path):
    """Fen 261220: Ridge Points' trees go into a Forest; one can be "pulled to Tree type": its species changed in its
    options (every species offered), where it stands kept; bringing in again leaves it as it is."""
    from ridge_core import states

    p, gp = _scan_site(tmp_path)
    fromscan.set_settings(p, within=fromscan.WITHIN_ALL)
    s = _session(p, gp)
    s.scan.bring_in_scan_again()
    oak = plants.add_species(p, "Red oak", "Quercus rubra")
    plants.set_plant_type(p, oak, "Tree")
    tree = fromscan.scanned(p, "tree")[0]
    at = states.position(p, tree, states.BASE)
    field = next(f for f, _v in s.plants._one_plant_options(tree.GlobalId).fields if f.key == "Species")
    assert oak.GlobalId in dict(field.choices)
    s.plants.set_plant_option(tree.GlobalId, "Species", oak.GlobalId)
    assert plants.ifcopenshell.util.element.get_type(tree) == oak
    assert states.position(p, tree, states.BASE) == at and tree in fromscan.scanned(p, "tree")
    (trees, _b), said = s.scan.bring_in_scan_again()
    assert plants.ifcopenshell.util.element.get_type(tree) == oak  # (changed here: left as it is)
    assert any(name == tree.Name for name, _why in trees.kept)


def test_a_removed_plant_is_gone_in_the_phase_of_its_remove():
    """Fen 261220: "trees killed or removed in a given phase dont show in that phase" (a Kill stays standing, dead)."""
    assert not plants.drawn("Remove") and not plants.drawn(plants.GONE)
    assert all(plants.drawn(s) for s in ("Existing", "New", "Kill"))


def test_flowing_water_has_smooth_edges_and_no_gaps():
    """Fen 261220 (water screenshots): "edges are blocky where it flows ... smooth" and "gaps": the flow's water
    unbroken along its way; its edge where its level meets the ground, on the ground."""
    import numpy as np
    from test_095_water_core import _site

    from ridge_core import states, water

    p = _site()
    w = water.whole_site(p, states.BASE, storm_in=60.0)
    lev, _src, _names, near = water.level_field(p, w, reach=True)
    g = w.grid
    assert w.flows
    for f in w.flows:
        cells = np.unique(g.index(water._smooth(np.asarray(f.line, float)[:, :2], g.cell / 3.0)))
        cells = cells[(cells >= 0) & np.isfinite(g.z.ravel()[cells])]
        assert np.isfinite(lev.ravel()[cells]).all()  # (no gaps: every cell its way runs through holds water)
    verts, tris, _cells = water.surface(g, lev, near)
    edge = np.zeros(len(verts), bool)
    e = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    u, cnt = np.unique(e, axis=0, return_counts=True)
    edge[u[cnt == 1].ravel()] = True
    ground = water._bilinear(g, verts[edge, :2])
    allc = g.centres(np.arange(g.shape[0] * g.shape[1]))
    lo, hi = allc.min(axis=0) + 1.5 * g.cell, allc.max(axis=0) - 1.5 * g.cell
    inner = ((verts[edge, :2] > lo) & (verts[edge, :2] < hi)).all(axis=1)  # (not where it leaves the area worked out)
    ok = np.isfinite(ground) & inner
    assert np.abs(verts[edge][ok, 2] - ground[ok]).max() < 0.2  # (the edge on the ground)
