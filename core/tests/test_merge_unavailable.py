"""RDG report (0.8.6): QGIS's Save failed with "ifcmerge not found; set RIDGE_IFCMERGE" after
Blender had saved the same file. Without ifcmerge, Save must offer a choice, never crash."""

import pytest
from conftest import EPSG, ORIGIN

from ridge_core import merge, plants
from ridge_core.project import RidgeProject


@pytest.fixture
def saved(tmp_path):
    p = RidgeProject.create("Merge test", EPSG, *ORIGIN, tile_size=50.0)
    plants.add_species(p, "Oak")
    path = tmp_path / "site.ifc"
    p.save(path)
    return path


def test_no_ifcmerge_means_a_choice_and_keep_mine_keeps_theirs_as_a_backup(saved, monkeypatch):
    qgis = merge.open_project(saved)
    blender = merge.open_project(saved)
    plants.add_species(blender, "Pine")
    assert merge.save(blender) == "written"  # Blender saves first
    plants.add_species(qgis, "Maple")
    monkeypatch.setenv("RIDGE_IFCMERGE", str(saved.parent / "no-such-ifcmerge"))
    with pytest.raises(merge.MergeUnavailable) as e:
        merge.save(qgis)
    assert isinstance(e.value, merge.MergeConflict) and "can't be combined" in str(e.value)
    assert {t.Name for t in RidgeProject.open(saved).model.by_type("IfcGeographicElementType")} >= {"Pine"}
    # keep mine: QGIS's version is saved, Blender's is kept as a backup
    backup = merge.overwrite(qgis)
    names = {t.Name for t in RidgeProject.open(saved).model.by_type("IfcGeographicElementType")}
    assert "Maple" in names and "Pine" not in names
    assert "Pine" in {t.Name for t in RidgeProject.open(backup).model.by_type("IfcGeographicElementType")}
    assert not merge.changed_on_disk(qgis, saved)  # the next Save is a plain one
