import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import pads, plants, states, terrain
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler

TILE = 50.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Pads", EPSG, *ORIGIN, tile_size=TILE)
    for key, tin in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, tin, "EXISTING", TILE)
    oak = plants.add_species(p, "Oak")
    g = GradeSampler(p)
    p.tree = plants.place_plant(p, oak, -10, 0, g, fid=0)  # will sit on the pad
    return p


def grade_at(p, sid, xy=(0, 0)):
    return GradeSampler(p, sid).sample([xy])[0]


def test_pad_drives_terrain_and_plants(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-40, -20, 20, 20), 4.0)
    rep = refresh(p)
    assert rep["terrain"][states.BASE]["written"] > 0
    assert grade_at(p, states.BASE) == pytest.approx(4.0)
    assert plants.plant_xyz(p.tree)[2] == pytest.approx(4.0)  # re-draped onto the pad
    # nothing changed: second update writes nothing
    rep2 = refresh(p)
    assert rep2["terrain"][states.BASE]["written"] == 0
    # move the pad up: only its tiles rewritten
    pads.edit_pad(p, pad, elevation_local=6.0)
    rep3 = refresh(p)
    # (its tiles rewritten, or put back as they were where the lower cut no longer reaches)
    r1, r3 = rep["terrain"][states.BASE], rep3["terrain"][states.BASE]
    assert r3["written"] + r3["removed"] == r1["written"]
    assert grade_at(p, states.BASE) == pytest.approx(6.0)


def test_iterations_inherit_or_own_terrain(proj):
    p = proj
    pad = pads.add_pad(p, shapely.box(-40, -20, 20, 20), 4.0)
    same = states.create_state(p, "Same pads")
    lower = states.create_state(p, "Lower")
    refresh(p)
    assert grade_at(p, same) == pytest.approx(4.0)  # inherited, nothing stored
    pads.edit_pad(p, pad, elevation_local=1.0, sid=lower)  # copy-on-write
    refresh(p)
    assert grade_at(p, states.BASE) == pytest.approx(4.0)
    assert grade_at(p, lower) == pytest.approx(1.0)
    assert states.position(p, p.tree, lower)[2] == pytest.approx(1.0)
    assert plants.plant_xyz(p.tree)[2] == pytest.approx(4.0)
    # base regrades; the iteration keeps its own terrain, the inheritor follows
    pads.edit_pad(p, pad, elevation_local=5.0)
    refresh(p)
    assert grade_at(p, same) == pytest.approx(5.0)
    assert grade_at(p, lower) == pytest.approx(1.0)
    assert len(terrain.terrain_view(p, lower)) == len(terrain.terrain_view(p, states.BASE))


def test_terrain_groups(proj):
    p = proj
    pads.add_pad(p, shapely.box(-40, -20, 20, 20), 4.0)
    refresh(p)
    groups = {g.Name: g for g in p.model.by_type("IfcGroup")}
    members = lambda n: {e.GlobalId for r in groups[n].IsGroupedBy for e in r.RelatedObjects}
    prop, repl, unch = (members(pads.GROUPS[k]) for k in ("proposed", "replaced", "unchanged"))
    assert prop and repl and unch and not (repl & unch)
    assert len(prop) == len(repl)


def test_promote_after_regrade(proj, tmp_path):
    p = proj
    pad = pads.add_pad(p, shapely.box(-40, -20, 20, 20), 4.0)
    lower = states.create_state(p, "Lower")
    refresh(p)
    pads.edit_pad(p, pad, elevation_local=1.0, sid=lower)
    refresh(p)
    states.promote(p, lower)
    refresh(p)
    assert grade_at(p, states.BASE) == pytest.approx(1.0)
    former = states.state_by_name(p, "Former Base")
    assert grade_at(p, former) == pytest.approx(4.0)
    path = p.save(tmp_path / "p.ifc")
    q = RidgeProject.open(path)
    assert grade_at(q, states.BASE) == pytest.approx(1.0)
