"""The RDG plant library (0.23, Fen 261203): species and the office's rules in CSV tables, copied into
projects, a Plant Schedule appended to it."""

import os
from pathlib import Path

import pytest
from conftest import EPSG, ORIGIN

from ridge_core import plantlibrary as pl
from ridge_core import plantlife, plants
from ridge_core.project import RidgeProject

LANDFX = os.environ.get("RIDGE_LANDFX_DATA")


@pytest.fixture
def lib(tmp_path):
    return pl.PlantLibrary.open(tmp_path / "Plant library")


def test_a_new_library_is_four_tables_and_species_match_by_botanical_name(lib):
    assert sorted(p.name for p in lib.folder.glob("*.csv")) == sorted(pl.TABLES.values())
    rep = lib.merge([{"Botanical": "Cornus sericea", "Type": "Shrub", "MatureHeight": "8"},
                     {"Botanical": "Cornus sericea 'Arctic Fire'", "MatureHeight": "4"}])  # fmt: skip
    assert len(rep.added) == 2  # a cultivar is its own species
    assert lib.find("  cornus   SERICEA ")["MatureHeight"] == "8"
    assert lib.find("Cornus sericea ‘Arctic Fire’")["MatureHeight"] == "4"  # (curly quotes)
    # blanks filled; a difference kept as the library has it, and said
    rep = lib.merge([{"Botanical": "Cornus sericea", "MatureHeight": "9", "MatureSpread": "10"}])
    assert rep.filled == [("Cornus sericea", ["MatureSpread"])]
    assert rep.differ == [("Cornus sericea", "MatureHeight", "8", "9")]
    assert lib.find("Cornus sericea")["MatureHeight"] == "8"


def test_saving_keeps_a_backup_and_reads_back(lib):
    lib.merge([{"Botanical": "Acer rubrum", "Type": "Tree", "MatureHeight": "50", "LeafOut": "0425"}])
    lib.save("species")
    lib.merge([{"Botanical": "Betula nigra", "Type": "Tree"}])
    lib.save("species")
    assert len(list((lib.folder / "Backups").glob("Species *.csv"))) >= 1
    again = pl.PlantLibrary.open(lib.folder)
    assert again.find("Acer rubrum")["LeafOut"] == "0425" and again.find("Betula nigra")


def test_a_csv_round_trip_through_excel(lib, tmp_path):
    """Fen 261203: "Yes love that round trip option"."""
    lib.merge([{"Botanical": "Acer rubrum", "Type": "Tree"}])
    out = lib.export("species", tmp_path / "out" / "species.csv")
    text = out.read_text(encoding="utf-8").replace(
        "Acer rubrum,,,Tree,", "Acer rubrum,Red maple,,Tree,55"
    )  # edited in Excel
    out.write_text(text, encoding="utf-8")
    rep = lib.import_csv("species", out)
    assert lib.find("Acer rubrum")["Common"] == "Red maple" and lib.find("Acer rubrum")["MatureHeight"] == "55"
    assert rep.filled
    with pytest.raises(pl.LibraryError):
        bad = tmp_path / "bad.csv"
        bad.write_text("Size,Width\n5 gal.,2\n", encoding="utf-8")
        lib.import_csv("species", bad)


@pytest.mark.skipif(not LANDFX, reason="set RIDGE_LANDFX_DATA")
def test_the_office_tables_and_a_plant_schedule_appended(lib):
    """Fen 261203: "As planted sizes and growth rates can be the same for all projects for now"; "export
    the whole Plant Schedule, select the file with Ridge, and ridge would pull the needed ones and append
    them to the main library itself"."""
    d = Path(LANDFX)
    counts = lib.import_landfx_tables(next(d.glob("As Planted*")), next(d.glob("Growth Rates*")),
                                      next(d.glob("Height and Width*")))  # fmt: skip
    assert counts["sizes"] > 3 and counts["rates"] >= 3 and counts["ranges"] > 10
    assert lib.planted_size("SHRUBS", "5 gal.") is not None and lib.planted_size("Shrub", "5 gal") is not None
    rep = lib.merge_schedule(next(d.glob("Plant Schedule*")))
    assert len(rep.added) > 10
    tree = next(r for r in lib.species.values() if r["Type"] == "Tree" and r["MatureHeight"])
    assert float(tree["MatureHeight"]) > 10 and tree["GrowthRate"] in pl.RATES_KNOWN
    again = lib.merge_schedule(next(d.glob("Plant Schedule*")))  # the same file again: nothing new
    assert not again.added and not again.differ


def test_a_project_takes_the_librarys_values_and_keeps_its_own(tmp_path, lib):
    p = RidgeProject.create("Lib", EPSG, *ORIGIN)
    t = plants.add_species(p, "Spicebush", botanical_name="Lindera benzoin")
    plants.set_plant_type(p, t, "Shrub")
    assert pl.needs(p, t) == ["MatureHeight", "MatureSpread", "MatureAge"]
    lib.merge([{"Botanical": "Lindera benzoin", "Type": "Shrub", "MatureHeight": "8", "MatureSpread": "9",
                "MatureAge": "12", "BloomColour": "#f2d16b", "LeafFall": "1020"}])  # fmt: skip
    assert pl.apply(p, lib)["species"] == 1
    ft = 0.3048 / p.length_unit.metres
    assert plantlife.value(p, t, "MatureHeight") == (pytest.approx(8 * ft), False)
    assert plantlife.value(p, t, "LeafFall")[0] == "1020" and pl.needs(p, t) == []
    # set by hand in the project: the library never overwrites it, and offers what changed there
    plantlife.set_value(p, t, "MatureHeight", 6 * ft)
    lib.find("Lindera benzoin")["MatureSpread"] = "11"
    pl.apply(p, lib)
    assert plantlife.value(p, t, "MatureHeight")[0] == pytest.approx(6 * ft)
    assert [(x.Name, keys) for x, keys in pl.newer(p, lib)] == [("Spicebush", ["MatureSpread"])]
    # and back into the library: the project's own win there (it was asked for)
    pl.save_species(p, lib, [t])
    assert float(lib.find("Lindera benzoin")["MatureHeight"]) == pytest.approx(6)
