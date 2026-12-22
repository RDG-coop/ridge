"""Plant models (0.15, Fen 261123): a type's Complex model (Blender) and the Simple one the IFC
holds: three crossed planes and a plan disc, the model's size; scaled to LandFX's mature height,
else the type's default (0.18.6: Tree 50 ft, Shrub 8 ft, Perennial 2 ft)."""

import numpy as np
from conftest import EPSG, ORIGIN

from ridge_core import panel, plantmodels, plants
from ridge_core.project import RidgeProject


def test_the_simple_model_replaces_the_body_in_place_and_plants_keep_it(tmp_path):
    import ifcopenshell.util.shape  # noqa: F401

    from ridge_core.sampling import GradeSampler  # noqa: F401

    p = RidgeProject.create("Models", EPSG, *ORIGIN, tile_size=50.0)
    t = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    plants.set_plant_type(p, t, "Tree")
    assert plantmodels.target_height(p, t) == 50.0  # in feet (Fen 261130's defaults)
    plants.set_plant_type(p, t, "Shrub")
    assert plantmodels.target_height(p, t) == 8.0
    plants.set_plant_type(p, t, "Tree")

    class Flat:
        def sample(self, xy):
            return np.zeros(len(xy))

    pl = plants.place_plant(p, t, 0.0, 0.0, Flat())
    plantmodels.set_model(p, t, 30.0, 22.0)
    assert plantmodels.has_model(t)
    [body] = [
        rm.MappedRepresentation
        for rm in t.RepresentationMaps
        if rm.MappedRepresentation.RepresentationIdentifier == "Body"
    ]
    pts = np.array(body.Items[0].Coordinates.CoordList)
    assert np.isclose(pts[:, 2].max(), 30.0) and np.isclose(np.abs(pts[:, :2]).max(), 11.0)
    # the plant still maps the type's Body (changed in place)
    reps = [r for r in pl.Representation.Representations if r.RepresentationIdentifier == "Body"]
    assert reps and reps[0].Items[0].MappingSource.MappedRepresentation == body
    lines = panel.plant_options(p, t.GlobalId).lines
    assert any(line.startswith("Complex model: 30.0 ft tall, 22.0 ft wide") for line in lines)
    p.save(tmp_path / "m.ifc")
    q = RidgeProject.open(tmp_path / "m.ifc")
    assert plantmodels.has_model(q.model.by_guid(t.GlobalId))


def test_simple_mesh_is_three_crossed_planes_and_a_disc_a_third_up():
    pts, tris = plantmodels.simple_mesh(6.0, 4.0)
    assert len(pts) == 12 + 17 and len(tris) == 12 + 32
    assert pts[:, 2].min() == 0.0 and pts[:, 2].max() == 6.0
    assert np.allclose(pts[12:, 2], 2.0)  # (Fen 261125: "1/3 of the way up", not at the ground)


def _a_tree(height=30.0, crown=10.0, trunk=0.6, n=40_000, seed=1):
    """A made-up model: a thin trunk to half its height, a round crown above it."""
    rng = np.random.default_rng(seed)
    k = n // 5
    a = rng.uniform(0, 2 * np.pi, k)
    stem = np.column_stack([trunk / 2 * np.cos(a), trunk / 2 * np.sin(a), rng.uniform(0, height * 0.6, k)])
    d = rng.normal(size=(n - k, 3))
    d /= np.linalg.norm(d, axis=1)[:, None]
    ball = d * crown * rng.uniform(0.8, 1.0, (n - k, 1)) ** 0.3
    ball[:, 2] = ball[:, 2] * (height - 2 * crown) / (2 * crown) * 0 + ball[:, 2] + height - crown
    return np.vstack([stem, ball])


def test_the_simple_model_follows_the_complex_models_outline():
    """Fen 261125: "the Simple models are wrong: they are full rectangles, and the plan disc is at
    the ground instead of 1/3 of the way up … outlines should follow the actual leaves, branches
    and trunk"."""
    import shapely

    pts = _a_tree()
    v, t, ring = plantmodels.silhouettes(pts)
    assert v[:, 2].min() >= -1e-9 and np.isclose(v[:, 2].max(), pts[:, 2].max(), atol=0.05)
    # each upright plane: narrow at the trunk (not the crown's width all the way down)
    h3 = v[-1, 2]  # (the plan shape is last)
    assert abs(h3 - pts[:, 2].max() / 3) < 0.1
    upright = v[np.abs(v[:, 2] - h3) > 1e-6]
    low = upright[upright[:, 2] < 5.0]
    assert len(low) and np.abs(low[:, :2]).max() < 2.0
    wide = upright[upright[:, 2] > 18.0]
    assert np.abs(wide[:, :2]).max() > 8.0
    # its area: much less than the full rectangle's (30 × 20 per plane)
    tri = v[t]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2
    assert area < 0.75 * (3 * 30 * 20 + np.pi * 10**2)
    # the plan shape a third of the way up, and its outline round the crown
    assert np.isclose(v[:, 2], h3).sum() >= 3
    plan = shapely.Polygon(ring)
    assert plan.is_valid and 250 < plan.area < 330  # (a circle 10 ft round: 314)
    assert len(ring) < 200  # (kept light)


def test_set_model_from_points_stores_the_outline_as_the_footprint():
    p = RidgeProject.create("Models", EPSG, *ORIGIN, tile_size=50.0)
    t = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    assert len(plantmodels.footprint(t)) == 24  # (the made-up circle)
    plantmodels.set_model(p, t, 30.0, 20.0, points=_a_tree())
    ring = plantmodels.footprint(t)
    assert ring is not None and 8 < np.abs(ring).max() < 11
    import ifcopenshell.validate

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [e for e in log.statements if "FootPrint" in str(e) or "IndexedPolyCurve" in str(e)]


def test_landfx_mature_height_wins():
    from ridge_core.landfx import PlantData

    p = RidgeProject.create("Models", EPSG, *ORIGIN, tile_size=50.0)
    t = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    PlantData(p).edit(t, "MatureHeight", 45.0)
    assert plantmodels.target_height(p, t) == 45.0


def test_the_simple_model_textured_from_one_image_in_standard_ifc():
    """0.18.6 (Fen 261130: billboards textured from the complex model, efficient and readable):
    one image per kind, a cell per plane and one from above; the IFC Body carries it."""
    import ifcopenshell.validate

    p = RidgeProject.create("Models", EPSG, *ORIGIN, tile_size=50.0)
    t = plants.add_species(p, "Oak", botanical_name="Quercus alba")
    plantmodels.set_model(p, t, 30.0, 20.0, points=_a_tree())
    body = next(i for rm in t.RepresentationMaps for i in rm.MappedRepresentation.Items
                if i.is_a("IfcTriangulatedFaceSet"))  # fmt: skip
    pts = np.asarray(body.Coordinates.CoordList)
    tris = np.asarray(body.CoordIndex) - 1
    L = plantmodels.atlas_extent(pts)
    uv = plantmodels.atlas_uv(pts, tris, L)
    assert uv.min() >= 0 and uv.max() <= 1
    flat = np.isclose(pts[:, 2], pts[:, 2].max() / 3) & (np.abs(pts[:, 2] - pts[:, 2].max() / 3) < 1e-6)
    assert (uv[flat, 0] >= 0.75 - 1e-9).all()  # the plan disc in the top cell
    side = pts[:, 2] > 0.6 * pts[:, 2].max()
    assert (uv[side, 0] < 0.75).all()
    plantmodels.set_texture(p, t, "Models plants/Oak.png")
    assert plantmodels.texture_of(t) == "Models plants/Oak.png"
    assert len(p.model.by_type("IfcIndexedTriangleTextureMap")) == 1
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(p.model, log)
    assert not [e for e in log.statements if "Texture" in str(e) or "Style" in str(e)], log.statements[:3]
    plantmodels.set_model(p, t, 30.0, 20.0, points=_a_tree())  # a new model: its old image goes
    assert not p.model.by_type("IfcIndexedTriangleTextureMap") and not p.model.by_type("IfcImageTexture")
    pts, tris, uv = plantmodels.billboard_mesh(L)
    assert np.isclose(pts[:, 2].max(), L) and uv[:, 0].max() == 0.25


def test_plan_symbols_to_choose_from():
    """Fen 261202 ("experiment with a few options"): a kind's plan symbol is its outline, the outline
    in scallops, with its main branches seen from above (kept with the outline in its FootPrint), with
    spokes, or a circle; chosen per kind."""
    import shapely

    p = RidgeProject.create("Plan", EPSG, *ORIGIN)
    t = plants.add_species(p, "Oak")
    rng = np.random.default_rng(1)
    pts = np.column_stack([rng.normal(0, 6, 4000), rng.normal(0, 6, 4000), rng.uniform(0, 30, 4000)])
    branches = [np.array([[0.0, 0.0], [8.0, 2.0]]), np.array([[0.0, 0.0], [-6.0, 5.0]])]
    plantmodels.set_model(p, t, 30.0, 25.0, points=pts, plan_lines=branches)
    ring = plantmodels.footprint(t)
    assert len(ring) >= 8 and [len(b) for b in plantmodels.branch_lines(t)] == [2, 2]
    assert plantmodels.plan_style(t) == "outline"
    lines = plantmodels.branch_lines(t)
    shapes = {s: plantmodels.plan_symbol(s, ring, lines, 25.0) for s, _ in plantmodels.PLAN_STYLES}
    outline = shapely.Polygon(ring)
    assert shapes["outline"][0].equals_exact(outline.buffer(0), 1e-6) and shapes["outline"][1] is None
    cloud = shapes["cloud"][0]
    assert cloud.symmetric_difference(outline).area > 0.02 * outline.area and 0.7 < cloud.area / outline.area < 1.5
    assert shapes["branches"][1].geom_type in ("MultiLineString", "LineString")
    assert len(shapely.get_parts(shapes["spokes"][1])) == 8
    c = shapes["circle"][0]
    assert abs(c.area - np.pi * np.max(np.hypot(*ring.T)) ** 2) / c.area < 0.02
    v = panel.plant_library_options(p, t.GlobalId)
    assert [f.key for f, _ in v.fields][-1] == "PlanSymbol"
