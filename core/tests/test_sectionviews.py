"""Section views (0.26, Fen 261204: "Ive been wanting a cross section tool"): a stored line with the
side it faces and its depth; the section worked out from the design as it is now; its drawing; the
planes a 3D view is cut by and where the section camera stands."""

import numpy as np
import pytest
import shapely
from conftest import EPSG, ORIGIN

from ridge_core import assemblies as asm
from ridge_core import hardscape, pads, panel, plantlife, plants, report, sectionviews, states, terrain
from ridge_core.hostsession import HostSession
from ridge_core.project import RidgeProject
from ridge_core.refresh import refresh
from ridge_core.sampling import GradeSampler
from ridge_core.sectionviews import SectionLine
from ridge_core.survey import SurveyGrid

TILE = 100.0


@pytest.fixture
def proj(synthetic_dem):
    z, gt, nodata = synthetic_dem
    p = RidgeProject.create("Sections", EPSG, *ORIGIN, tile_size=TILE)
    for key, t in terrain.dem_to_tiles(z, gt, p, TILE, nodata=nodata).items():
        terrain.write_tile(p, key, t, "EXISTING", TILE)
    return p


def test_a_section_line_is_kept_in_the_ifc_and_says_what_it_cuts(proj, tmp_path):
    p = proj
    s = SectionLine.create(p, "A-A", (-60.0, 0.0), (80.0, 0.0), depth=25.0)
    assert s.el.is_a("IfcAnnotation") and s.length == pytest.approx(140.0)
    a, along, look = s.frame()
    assert tuple(along) == (1.0, 0.0) and tuple(look) == (0.0, 1.0)  # drawn west to east, facing left: north
    assert s.band().bounds == (-60.0, 0.0, 80.0, 25.0)
    cutting, back = s.planes()
    keep = lambda pl, x, y: pl[0] * x + pl[1] * y + pl[3] >= 0  # noqa: E731
    assert keep(cutting, 0, 5) and not keep(cutting, 0, -5)  # the viewer's side goes
    assert keep(back, 0, 20) and not keep(back, 0, 30)  # and what is beyond its depth
    cam = s.camera(300.0, 312.0)
    assert cam["at"] == (10.0, 0.0, 306.0) and cam["look"] == (0.0, 1.0, 0.0) and cam["far"] == 25.0
    assert s.flip() == sectionviews.RIGHT and tuple(s.frame()[2]) == (0.0, -1.0)
    s.set_param("depth", 0)
    assert len(s.planes()) == 1 and s.reach == sectionviews.FAR  # no depth: everything beyond the line
    with pytest.raises(sectionviews.SectionError):
        s.set_line((1, 1), (1, 1))
    # kept: read again from the saved file
    f = tmp_path / "s.ifc"
    p.save(f)
    q = RidgeProject.open(f)
    (again,) = SectionLine.all(q)
    assert (
        again.name == "A-A" and again.params["facing"] == sectionviews.RIGHT and again.length == pytest.approx(140.0)
    )


def test_the_section_as_the_design_is_now(proj):
    p = proj
    pads.add_pad(p, shapely.box(20, -15, 40, 15), 309.0 - p.origin[2])  # cut on the hill's side, fill below
    refresh(p)
    grade = GradeSampler(p, states.BASE)
    asm.add_starter(p)
    path = hardscape.add(p, hardscape.LINEAR, "Walk", coords=[(-30.0, -20.0, 0.0), (-30.0, 20.0, 0.0)], Width=6.0)
    asm.assign(p, path, asm.find(p, "Concrete walk"))
    oak = plants.add_species(p, "Quercus alba", "White oak", 40.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    plantlife.set_value(p, oak, "MatureHeight", 40.0)
    near = plants.place_plant(p, oak, -10.0, 8.0, grade)
    plants.place_plant(p, oak, 60.0, 40.0, grade)  # beyond its depth
    plants.place_plant(p, oak, 0.0, -8.0, grade)  # on the viewer's side
    asm.set_ground(p, oak, assembly="Mulch 3 in", radius=4.0)
    sec = SectionLine.create(p, "A-A", (-60.0, 0.0), (80.0, 0.0), depth=25.0)
    assert sectionviews.cut(p, states.BASE, sec, SurveyGrid(p)).z_before is None  # (0.29: not shown by default)
    sec.set_param("against", "")  # (as Show cut and fill)
    c = sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))
    assert len(c.d) == len(c.z) == len(c.z_before) and np.isfinite(c.z).all()
    on_pad = (c.d > 82) & (c.d < 98)  # stations 80 to 100 are x 20 to 40
    assert np.allclose(c.z[on_pad], 309.0 - p.origin[2], atol=0.05)
    cut_a, fill_a = c.areas()
    assert cut_a > 5 or fill_a > 5
    (walk,) = c.hardscape
    assert (
        walk["name"] == "Walk"
        and walk["d0"] == pytest.approx(27.0, abs=0.2)
        and walk["d1"] == pytest.approx(33.0, abs=0.2)
    )
    assert [m for m, _i, _c in walk["layers"]] == ["Concrete", "Gravel base"]
    (one,) = c.plants
    assert (
        one["d"] == pytest.approx(50.0)
        and one["behind"] == pytest.approx(8.0)
        and one["height"] == pytest.approx(40.0)
    )
    assert c.ground == []  # (its ring, 4 round a plant 8 away, doesn't reach the line)
    asm.set_ground(p, near, radius=10.0)
    c = sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))
    assert (
        c.ground
        and c.ground[0]["name"] == "Mulch 3 in"
        and c.ground[0]["d1"] - c.ground[0]["d0"] == pytest.approx(12.0, abs=0.3)
    )
    # hidden in the view: left out
    assert sectionviews.cut(p, states.BASE, sec, hidden={near.GlobalId}).plants == []
    # the drawing: a page, and a PDF
    pg = sectionviews.page(p, c, "Site  ·  Design")
    svg = pg.svg()
    assert (
        "Section: A-A" in svg and "Walk" in svg and "Ending terrain" in svg and "Concrete" in svg and "Mulch" in svg
    )
    assert "Looking to the left of the line, 25 ft beyond it; 1+40 long" in svg
    assert report.pdf_of([pg]).startswith(b"%PDF")
    # off the terrain: said, not drawn
    far = SectionLine.create(p, "Off", (5000.0, 0.0), (5100.0, 0.0))
    with pytest.raises(sectionviews.SectionError, match="doesn't cross the terrain"):
        sectionviews.cut(p, states.BASE, far)


def test_section_views_in_the_shared_panel(proj, tmp_path):
    class S(HostSession):
        def show(self):
            pass

    s = S()
    s.project, s.sid = proj, states.BASE
    assert "sections" in panel.SECTION_KEYS and s.sections.section_items() == []
    g = s.sections.add_section((-60.0, 0.0), (80.0, 0.0))
    g2 = s.sections.add_section((0.0, -50.0), (0.0, 50.0))
    items = s.sections.section_items()
    assert [(it.name, it.info) for it in items] == [("Section 1", "1+40"), ("Section 2", "1+00")]
    # 0.29 (Fen 261205): the depth just under the list, Flip section a switch, the drawing's own settings
    # and its button under their caret; Cut/Fill is "Not shown" unless chosen
    v = s.sections.section_options(g)
    assert [f.key for f, _v in v.fields] == ["depth", "flip", "against", "exaggeration", "scale", "scale_bar",
                                             "trees", "paper", "section_pdf", "section_dxf"]  # fmt: skip
    vals = {f.key: val for f, val in v.fields}
    assert vals["against"] == "none" and vals["flip"] is False and vals["scale"] == "0" and vals["scale_bar"]
    drawing = [f for f, _v in v.fields if f.group == panel.SECTION_DRAWING]
    assert (
        [f.key for f in drawing][0] == "against" and drawing[0].label == "Cut/Fill" and drawing[-1].type == "button"
    )
    assert [b for b, _l in v.buttons] == ["section_redraw", "section_profile"]
    s.app = "blender"
    # (0.58.0, Fen 261213: no Cut in viewport, Section on cuts; Exact cut always shown)
    assert [f.key for f, _v in s.sections.section_options(g).fields][:4] == ["depth", "flip", "camera", "exact"]
    assert s.sections.section_options(g).buttons == []
    s.sections.section_cutting = g
    assert "cut" not in dict(
        (f.key, val) for f, val in s.sections.section_options(g).fields
    )  # (cutting: no switch shown)
    assert s.sections.section_cut(g).z_before is None  # (not shown: the ending terrain alone)
    s.sections.set_section_option(g, "flip", True)
    assert dict((f.key, val) for f, val in s.sections.section_options(g).fields)["flip"] is True
    s.sections.set_section_option(g, "flip", False)
    s.sections.set_section_option(g, "scale", "20")
    page = s.sections.section_page(g)
    assert "1 in = 20" in page.svg() and "too long" not in page.svg()
    s.sections.set_section_option(g, "scale", "5")  # 140 ft at 5 ft an inch is 28 in: wider than the sheet
    assert "too long for the sheet at 1 in = 5" in s.sections.section_page(g).svg()
    s.sections.set_section_option(g, "depth", 12.5)
    assert dict((f.key, val) for f, val in s.sections.section_options(g).fields)["depth"] == 12.5
    assert "right" in s.sections.flip_section(g)
    assert (
        s.sections.rename_section(g, "Through the swale")
        and s.sections.section_items()[0].name == "Through the swale"
    )
    pdf = s.sections.section_pdf(g, tmp_path)
    assert pdf.name == "Section - Through the swale.pdf" and pdf.read_bytes().startswith(b"%PDF")
    s.sections.remove_section(g)
    assert [it.id for it in s.sections.section_items()] == [g2] and s.sections.section_cutting == ""


def test_a_species_profile_is_kept_in_the_ifc_and_drawn_in_sections(proj, tmp_path):
    """0.30 (Fen 261205): "give the option under the carrot for textured or profile trees. And ideally these
    2D section profiles untextured would also be the ones saved in the IFC and used in QGIS or elsewhere";
    "any reason not to just add them as the section/elevation views in IFC now?" """
    from ridge_core import plantmodels

    p = proj
    grade = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 40.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    plants.place_plant(p, oak, -10.0, 8.0, grade)
    # no model yet: a plain outline for its type, scaled to the plant
    assert plantmodels.profile(oak) is None
    stock = plantmodels.profile_for(oak, "Tree", 40.0, 30.0)
    assert stock[:, 1].max() == pytest.approx(40.0) and np.ptp(stock[:, 0]) == pytest.approx(30.0, abs=0.5)
    # a model: a cone of points; its outline from the side goes on the type as IFC's Profile representation
    rng = np.random.default_rng(1)
    z = rng.uniform(0.0, 20.0, 4000)
    r = (20.0 - z) / 4.0 * np.sqrt(rng.uniform(0, 1, 4000))
    a = rng.uniform(0, 2 * np.pi, 4000)
    plantmodels.set_model(p, oak, 20.0, 10.0, np.column_stack([r * np.cos(a), r * np.sin(a), z]))
    reps = {
        rm.MappedRepresentation.RepresentationIdentifier: rm.MappedRepresentation for rm in oak.RepresentationMaps
    }
    assert {"Body", "FootPrint", "Profile"} <= set(reps)
    assert reps["Profile"].ContextOfItems.TargetView == "ELEVATION_VIEW"
    ring = plantmodels.profile(oak)
    assert ring[:, 1].max() == pytest.approx(20.0, abs=0.3) and 8.0 < np.ptp(ring[:, 0]) <= 10.0
    assert ring[:, 1].min() == pytest.approx(0.0, abs=0.3)
    # it survives a save, and is drawn in the section: scaled to the plant, a line drawing or filled
    path = tmp_path / "p.ifc"
    p.save(path)
    again = RidgeProject.open(path)
    t2 = plants.species_types(again)["Quercus alba"]
    assert np.allclose(plantmodels.profile(t2), ring)
    sec = SectionLine.create(p, "A-A", (-60.0, 0.0), (80.0, 0.0), depth=25.0)
    c = sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))
    assert len(c.plants) == 1 and c.plants[0]["profile"][:, 1].max() == pytest.approx(c.plants[0]["height"])
    line = sectionviews.page(p, c).svg()
    sec.set_param("trees", "textured")
    filled = sectionviews.page(p, sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))).svg()
    assert line != filled and "#4f6b3f" in filled and "#4f6b3f" not in line


def test_a_section_line_can_bend(proj, tmp_path):
    """Fen 261205: "can a line be not totally straight, ie. have angles in it?" A line of any number
    of points: its stations run along it, bends and all; what it shows is measured from the piece each
    thing is nearest; the drawing is unfolded, with each bend marked."""
    p = proj
    grade = GradeSampler(p, states.BASE)
    oak = plants.add_species(p, "Quercus alba", "White oak", 40.0, 30.0)
    plants.set_plant_type(p, oak, "Tree")
    sec = SectionLine.create(p, "B-B", (-60.0, 0.0), (0.0, 0.0), depth=25.0)
    sec.set_line([(-60.0, 0.0), (0.0, 0.0), (0.0, -50.0)])  # east, then south (facing left: north, then east)
    assert sec.length == pytest.approx(110.0) and sec.bends == [pytest.approx(60.0)]
    assert [tuple(q) for q in sec.ends] == [(-60.0, 0.0), (0.0, -50.0)]
    st, beyond = sec.locate([(-30.0, 10.0), (10.0, -20.0), (-30.0, -10.0)])
    assert st[0] == pytest.approx(30.0) and beyond[0] == pytest.approx(10.0)  # beyond the first piece
    assert st[1] == pytest.approx(80.0) and beyond[1] == pytest.approx(10.0)  # beyond the second, east of it
    assert beyond[2] < 0  # on the viewer's side
    band = sec.band()
    assert band.contains(shapely.Point(-30, 10)) and band.contains(shapely.Point(10, -20))
    assert not band.contains(shapely.Point(-30, -10))
    plants.place_plant(p, oak, 10.0, -20.0, grade)  # beyond the bent piece: shown
    c = sectionviews.cut(p, states.BASE, sec, SurveyGrid(p))
    assert c.bends == [pytest.approx(60.0)] and 60.0 in [pytest.approx(x) for x in c.d]  # (sampled exactly there)
    assert len(c.plants) == 1 and c.plants[0]["d"] == pytest.approx(80.0)
    svg = sectionviews.page(p, c).svg()
    assert "Bend" in svg
    f = tmp_path / "bent.ifc"
    p.save(f)
    q = RidgeProject.open(f)
    assert len(SectionLine.get(q, sec.guid).points) == 3  # kept in the IFC: one polyline
    sec.set_line((-60.0, 0.0), (0.0, 0.0))  # (two ends: straight again)
    assert sec.bends == [] and len(sec.points) == 2
