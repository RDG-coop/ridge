"""Source files (the DEM, point clouds): the IFC holds nothing about any one computer, and a
file that has moved is found again by name and fingerprint, or the app says it is missing."""

import ifcopenshell.util.element
import pytest
from conftest import EPSG, ORIGIN

from ridge_core import sources, survey
from ridge_core.hostsession import HostSession
from ridge_core.project import FORMAT_VERSION, RidgeProject


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("RIDGE_CACHE_DIR", str(tmp_path / "cache"))


def _dem(path, content=b"elevations " * 1000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def proj(tmp_path):
    """A saved project referring to Lidar/dem.tif beside it (any file will do as the DEM here)."""
    p = RidgeProject.create("Sources", EPSG, *ORIGIN)
    p.save(tmp_path / "Project" / "site.ifc")
    dem = _dem(tmp_path / "Project" / "Lidar" / "dem.tif")
    survey.write_reference(p, dem, (0, 0, 10, 10), (0, 1, 0, 0, 0, -1), 0.25, 100.0)
    p.save()
    return p


def test_the_ifc_holds_no_path_from_this_computer(proj, tmp_path):
    ref = survey.reference(proj)
    assert ref["RelativePath"].replace("\\", "/") == "Lidar/dem.tif" and ref["FileName"] == "dem.tif"
    assert "Path" not in ref
    assert str(tmp_path) not in proj.path.read_text(
        encoding="utf-8"
    )  # not in the property set, not in the document reference
    assert survey.locate_dem(proj) == tmp_path / "Project" / "Lidar" / "dem.tif"


def test_a_dem_moved_inside_the_project_folder_is_found_again(proj, tmp_path):
    folder = tmp_path / "Project"
    (folder / "Lidar").rename(folder / "Survey data")
    q = RidgeProject.open(proj.path)
    assert survey.locate_dem(q) == folder / "Survey data" / "dem.tif"
    assert sources.missing(q) == []


def test_the_whole_project_folder_can_be_moved(proj, tmp_path):
    (tmp_path / "Project").rename(tmp_path / "Somewhere else")
    q = RidgeProject.open(tmp_path / "Somewhere else" / "site.ifc")
    assert survey.locate_dem(q) == tmp_path / "Somewhere else" / "Lidar" / "dem.tif"


def test_a_different_file_with_the_same_name_is_never_used(proj, tmp_path):
    folder = tmp_path / "Project"
    (folder / "Lidar" / "dem.tif").unlink()
    _dem(folder / "Old" / "dem.tif", b"a different survey " * 500)
    q = RidgeProject.open(proj.path)
    assert survey.locate_dem(q) is None
    [gone] = sources.missing(q)
    assert gone.label == "DEM"
    [line] = sources.status_text(q)
    assert "dem.tif" in line and "Locate" in line  # said in plain words, with what to do
    with pytest.raises(ValueError, match="content is different"):
        sources.relocate(q, gone, folder / "Old" / "dem.tif")


def test_locate_points_the_project_at_a_dem_kept_elsewhere_and_remembers_it(proj, tmp_path):
    drive = tmp_path / "Drive" / "Surveys"
    drive.mkdir(parents=True)
    (tmp_path / "Project" / "Lidar" / "dem.tif").rename(drive / "dem.tif")
    q = RidgeProject.open(proj.path)
    assert survey.locate_dem(q) is None  # outside the project folder: not searched
    sources.relocate(q, sources.dem_source(q), drive / "dem.tif")
    assert survey.locate_dem(q) == drive / "dem.tif"
    ref = survey.reference(q)
    assert ref["RelativePath"].replace("\\", "/") == "../Drive/Surveys/dem.tif" and "Path" not in ref
    # remembered for this computer even if the relative path stops working (the project moves alone)
    q.save()
    moved = tmp_path / "Elsewhere" / "deep" / "site.ifc"
    moved.parent.mkdir(parents=True)
    q.path.rename(moved)
    r = RidgeProject.open(moved)
    assert survey.locate_dem(r) is None  # a different project location: its own memory, so say it is missing
    assert survey.locate_dem(RidgeProject.open(_back(moved, q.path))) == drive / "dem.tif"


def _back(moved, original):
    moved.rename(original)
    return original


def test_collect_files_gathers_the_sources_beside_the_ifc(proj, tmp_path):
    """Into the project's own folder beside the IFC ("<name> Ridge/Sources", 0.21: Fen 261202)."""
    drive = tmp_path / "Drive"
    drive.mkdir()
    (tmp_path / "Project" / "Lidar" / "dem.tif").rename(drive / "dem.tif")
    sources.relocate(proj, sources.dem_source(proj), drive / "dem.tif")
    report = sources.collect(proj)
    assert report == {"copied": ["dem.tif"], "already": [], "missing": []}
    assert survey.reference(proj)["RelativePath"].replace("\\", "/") == "Ridge Files/Sources/dem.tif"
    assert survey.locate_dem(proj) == tmp_path / "Project" / "Ridge Files" / "Sources" / "dem.tif"
    assert (drive / "dem.tif").exists()  # the original is left where it was
    assert sources.collect(proj) == {"copied": [], "already": ["dem.tif"], "missing": []}


def test_full_paths_in_older_files_are_removed_when_opened_but_still_work_here(proj, tmp_path):
    """0.7.0 wrote the DEM's full path on the Mac that made the file (with the account's email
    address in it) into the IFC. Opening the file takes it out; on this computer the file is
    still found, because the place is remembered in the Ridge cache instead."""
    drive = tmp_path / "Drive"
    drive.mkdir()
    dem = (tmp_path / "Project" / "Lidar" / "dem.tif").rename(drive / "dem.tif")
    proj.set_pset(proj.ifc_project, "Ridge_Survey", {"Path": str(dem), "RelativePath": ""})
    doc = proj.ifc_project.HasAssociations[0].RelatingDocument
    doc.Location = str(dem)
    proj.set_pset(proj.ifc_project, "Ridge_Project", {"FormatVersion": 1})
    proj.save()
    # (an IFC writes a backslash twice: on Windows the folder is read with them single again; 0.105.40)
    assert str(drive) in proj.path.read_text(encoding="utf-8").replace("\\\\", "\\")

    q = RidgeProject.open(proj.path)
    assert "Path" not in survey.reference(q)
    assert ifcopenshell.util.element.get_pset(q.ifc_project, "Ridge_Project")["FormatVersion"] == FORMAT_VERSION
    q.save()
    assert str(drive) not in q.path.read_text(encoding="utf-8")
    assert survey.locate_dem(RidgeProject.open(q.path)) == dem


def test_the_dem_is_found_in_a_project_that_also_has_a_point_cloud(proj, monkeypatch):
    """Caught by rebuilding RDG's Site C project: with a point cloud survey in the project the
    DEM was reported missing (its check compared against the cloud's fingerprint), and the
    terrain was then rebuilt from the simplified IFC copy: 19 yd3 of cut where the survey gives 257."""
    from ridge_core import pointclouds
    from ridge_core.project import Chunk

    cloud = proj.new_element("IfcAnnotation", "Barn scan", Chunk.TERRAIN, object_type="Ridge point cloud")
    proj.set_pset(
        cloud, "Ridge_PointCloud", {"FileName": "barn.copc.laz", "Fingerprint": "not-the-dem", "RelativePath": ""}
    )
    monkeypatch.setattr(pointclouds, "point_clouds", lambda project, sid=None: [cloud])
    assert survey.locate_dem(proj) is not None
    assert [s.label for s in sources.missing(proj)] == ["Point cloud: Barn scan"]
    sources.require_dem(proj)  # found: nothing to say


def test_a_rebuild_is_refused_when_the_dem_is_missing_and_nothing_changes(proj):
    """Decided 261119. Until 0.8.0 a rebuild without the DEM carried on from the simplified copy
    in the IFC: on RDG's Site C project that gave 19 yd3 of cut where the survey gives 257,
    and replaced every full-accuracy tile, without a word."""
    import shapely

    from ridge_core import pads, regrade, states, terrain

    pads.add_pad(proj, shapely.box(-5, -5, 5, 5), 1.0)
    survey.locate_dem(proj).unlink()
    proj.forget()
    before = proj.model.to_string()
    with pytest.raises(sources.SourceMissing, match="Locate DEM"):
        regrade.regrade(proj, "proposed")
    assert proj.model.to_string() == before  # nothing was changed
    assert terrain.surfaces(proj, "NEW") == []
    # a project with nothing to rebuild is not held up: opening, editing and saving still work
    proj.set_pset(proj.ifc_project, "Ridge_Survey", {"FileName": None, "RelativePath": None, "SHA256": None})
    proj.forget()
    assert regrade.regrade(proj, "proposed")[states.BASE] is not None


def test_a_missing_dem_at_a_terrain_rebuild_is_said_in_words(proj):
    """0.105.23 (Fen 261222, adding an alignment in Blender: "RuntimeError: The source DEM was not found (or has
    changed), so the terrain can't be rebuilt"): the zones' own check said that, as an error of the code. It says the
    file and what to do, as the regrade does, and is shown as its words."""
    from ridge_core import log, zones

    survey.locate_dem(proj).unlink()
    proj.forget()
    with pytest.raises(sources.SourceMissing, match="Locate DEM") as got:
        zones.preflight(proj)
    assert log.said(got.value) and "RuntimeError" not in str(got.value)


def test_a_dem_written_into_is_said_so_and_can_be_used_anyway(proj, monkeypatch):
    """0.105.23 (Fen 261222: "Got this error again ... Its weird nothing should have happened to the DEM. And its not
    clear where I reconnect it"): a DEM that is where the project expects it, with content other than what the project
    was built from (a program wrote statistics into it), is said to be there and changed, not "not found"; Use this
    DEM anyway takes it, when its grid is the project's, and the terrain can be rebuilt. A missing one is said missing."""
    from ridge_core import zones

    dem = survey.locate_dem(proj)
    source = sources.dem_source(proj)
    assert sources.trouble(proj, source)[0] == ""
    with open(dem, "ab") as f:  # (written into: the same grid, another fingerprint)
        f.write(b"\0" * 16)
    proj.forget()
    assert sources.trouble(proj, sources.dem_source(proj)) == ("changed", dem)
    text, missing = sources.dem_status(proj)
    assert missing and "is there, but its content" in text and "Use this DEM anyway" in text
    with pytest.raises(sources.SourceMissing, match="Use this DEM anyway"):
        zones.preflight(proj)
    with pytest.raises(ValueError, match="can't be read as a DEM"):  # (this test's file is no raster)
        sources.accept_changed(proj, sources.dem_source(proj), dem)
    grid = [(0, 1, 0, 0, 0, -1)]
    monkeypatch.setattr(survey, "DemReader", lambda path: type("R", (), {"geotransform": grid[0]})())
    grid[0] = (50, 1, 0, 0, 0, -1)  # (another survey's corner: refused)
    with pytest.raises(ValueError, match="another survey"):
        sources.accept_changed(proj, sources.dem_source(proj), dem)
    grid[0] = (0, 1, 0, 0, 0, -1)
    said = sources.accept_changed(proj, sources.dem_source(proj), dem)
    proj.forget()
    assert "from now on" in said and survey.locate_dem(proj) == dem
    zones.preflight(proj)  # (nothing to say)
    dem.unlink()
    proj.forget()
    assert sources.trouble(proj, sources.dem_source(proj)) == ("missing", None)
    assert "isn't where the project expects it" in sources.dem_status(proj)[0]


def test_a_phase_left_alone_for_want_of_the_dem_is_not_out_of_date_for_ever(proj):
    """0.105.24 (Fen 261222: "my file keeps saying refresh is needed, but when I refresh is says nothing needs
    refreshed"; Site E: its DEM not on that computer, its Existing phase with no terrain operation). A state with no
    operation switched on has nothing to rebuild and is left as it is when the DEM is away (0.105.16); it was never
    noted as dealt with, so its phase stayed out of date and every Refresh said nothing changed. After a Refresh no
    phase is out of date."""
    from ridge_core import regrade

    survey.locate_dem(proj).unlink()
    proj.forget()
    assert regrade.stale(proj), "the project starts with nothing refreshed"
    report = regrade.regrade(proj)
    assert report and all(r["skipped"] for r in report.values())
    assert regrade.stale(proj) == []
    assert all(r["skipped"] for r in regrade.regrade(proj).values()) and regrade.stale(proj) == []


def test_the_same_ground_made_again_as_another_file_can_be_located(proj, tmp_path, monkeypatch):
    """0.105.23 (Fen 261222: "deleted the old ridge points file, and reran it. So there is a new ground DEM in there
    that should be the same. But when I try it I get this error ... Seems like this is something we need to
    resolve"): Locate DEM… pointed at a file of another name and other content is refused in words that say it can
    be used anyway (`ContentDiffers`); taken so, it is the project's DEM from then on, found again at once."""
    s = HostSession()
    s.project = proj
    survey.locate_dem(proj).unlink()
    again = tmp_path / "Project" / "Lidar" / "ground_again.tif"
    again.write_bytes(b"the same ground, made again")
    proj.forget()
    with pytest.raises(sources.ContentDiffers, match="can be used anyway"):
        s.locate_dem(again)
    assert survey.locate_dem(proj) is None
    # 0.105.24 (Fen 261222, 0.105.23 on a Mac: "When I try to add the new dem, I get these errors and it still wont
    # refresh": the choice was a popup that went with the mouse): the file chosen is kept and offered in the panel,
    # by name, in the DEM's own line, until it is used or another is chosen
    assert s.dem_offer() == "ground_again.tif" and "Use ground_again.tif anyway" in s.dem_status()[0]
    other = tmp_path / "Project" / "other.tif"
    other.write_bytes(b"another file")
    with pytest.raises(sources.ContentDiffers):
        s.locate_dem(other)
    assert s.dem_offer() == "other.tif"
    with pytest.raises(sources.ContentDiffers):
        s.locate_dem(again)
    monkeypatch.setattr(survey, "DemReader", lambda path: type("R", (), {"geotransform": (0, 1, 0, 0, 0, -1)})())
    assert "ground_again.tif" in s.use_dem_anyway() and s.dem_offer() == ""
    proj.forget()
    assert survey.locate_dem(proj) == again and "Chosen" not in s.dem_status()[0]
    again.write_bytes(b"the same ground, made a third time")  # (and once more, by the first way)
    proj.forget()
    monkeypatch.setattr(survey, "DemReader", lambda path: type("R", (), {"geotransform": (0, 1, 0, 0, 0, -1)})())
    said = s.locate_dem(again, anyway=True)
    proj.forget()
    assert "ground_again.tif" in said and survey.locate_dem(proj) == again and s.ifc_dirty
    assert sources.dem_status(proj) == ("DEM: ground_again.tif (undated), in “Lidar” beside the project", False)
    with pytest.raises(FileNotFoundError):
        s.locate_dem(tmp_path / "nothing.tif", anyway=True)


def test_the_dem_is_kept_with_the_project_at_a_save(proj, tmp_path):
    """0.105.24 (Fen 261222: "since the DEM is so central, should a copy be stored in the Ridge Files folder?";
    "Agree to make that default"): at a Save the DEM is copied once into Ridge Files > Sources and the project
    pointed at the copy; the original is left; deleted afterwards (a Ridge Points folder made again), the project
    still has its DEM. A second Save copies nothing more."""
    from ridge_core import merge, team

    original = survey.locate_dem(proj)
    merge.save(proj)
    kept = tmp_path / "Project" / team.FOLDER / team.SOURCES / "dem.tif"
    assert kept.is_file() and original.is_file() and "kept with the project" in proj.kept_dem_said
    proj.forget()
    assert survey.locate_dem(proj) == kept
    assert survey.reference(proj)["RelativePath"].replace("\\", "/") == f"{team.FOLDER}/{team.SOURCES}/dem.tif"
    original.unlink()  # (the folder it came from deleted)
    proj.forget()
    assert survey.locate_dem(proj) == kept and sources.dem_status(proj)[1] is False
    proj.kept_dem_said = ""
    merge.save(proj)
    assert proj.kept_dem_said == "" and sources.keep_dem(proj) == ""
