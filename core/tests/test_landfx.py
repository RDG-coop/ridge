"""RDG's LandFX schedule processor in Ridge Core, and its values on Ridge's plants."""

import os
from pathlib import Path

import pytest

from ridge_core import landfx

DATA = os.environ.get("RIDGE_LANDFX_DATA")  # RDG's LandFX sheets (Land_FX_Points_Processor_Sheets.zip)


@pytest.mark.skipif(not DATA, reason="set RIDGE_LANDFX_DATA")
def test_processed_template_matches_rdgs_script(tmp_path):
    """The same Processed Template as RDG's own QGIS script (run here on the same four sheets)."""
    import importlib.util

    pytest.importorskip("xlrd")
    pytest.importorskip("xlwt")
    pytest.importorskip("qgis.core")
    d = Path(DATA)
    sheets = [
        # (LandFX's own sheet, kept outside the repository; whatever project's code is in its name)
        next(iter(sorted(d.glob("Plant Schedule*_260821.xls"))), d / "Plant Schedule_260821.xls"),
        d / "As Planted Sizes_260821.xls",
        d / "Growth Rates_260821.xls",
        d / "Height and Width Reference_260821.xls",
    ]
    spec = importlib.util.spec_from_file_location(
        "rdg_landfx", Path(__file__).parent / "data" / "landfx_schedule_processor_260821.py"
    )
    rdg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rdg)
    theirs = tmp_path / "theirs.xls"
    rdg.process(*map(str, sheets), str(theirs), feedback=None)
    want = landfx.read_template(theirs)
    rows = landfx.ScheduleProcessor(*sheets).rows()
    assert len(rows) == len(want) == 85
    for g, w in zip(rows, want):
        for k in landfx.PT_HEADERS:
            a, b = g[k], w[k]
            if isinstance(b, float) or isinstance(a, float):
                assert float(a or 0) == pytest.approx(float(b or 0)), (w["Symbol"], k)
            else:
                assert str(a) == str(b), (w["Symbol"], k)
    out = landfx.ScheduleProcessor.write_csv(rows, tmp_path / "pt.csv")
    assert landfx.read_template(out)[0]["Symbol"] == rows[0]["Symbol"]


def test_plant_sizes_go_on_plant_types_and_hand_edits_are_kept():
    """Values on the plant types (both apps see them); a hand edit is locked against re-imports."""
    from ridge_core import plants
    from ridge_core.project import RidgeProject

    p = RidgeProject.create("P", 6590, 0, 0, 0, tile_size=50)
    t = plants.add_species(p, "LAFX-TREE-SIMP-024")
    rows = [dict(zip(landfx.PT_HEADERS, ["LAFX-TREE-SIMP-024", "TREES", "AME AR2", "Amelanchier arborea",
                                         "Downy Serviceberry", 20, 20, 80, 12, 12, 48]))]  # fmt: skip
    data = landfx.PlantData(p)
    r = data.apply(rows)
    assert r["matched"] == 1
    v = data.values(t)
    assert v["MatureSpread"] == 20 and v["Botanical"] == "Amelanchier arborea" and v["PlantedAge"] == 48
    data.edit(t, "MatureSpread", 24)
    rows[0]["Mature Width"] = 30
    r = data.apply(rows)
    assert data.values(t)["MatureSpread"] == 24 and r["kept"] == 1
    data.unlock(t)
    data.apply(rows)
    assert data.values(t)["MatureSpread"] == 30
    assert landfx.symbol_of("LAFX-TREE-SIMP-020.001") == "LAFX-TREE-SIMP-020"
