"""The office's plan symbols for plants (0.105.26): found in the office library, listed, chosen for a species."""

import sqlite3

from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import plansymbols, plants


def _style_db(path):
    """A QGIS style database as the Style Manager saves one, with a few made-up symbols."""
    con = sqlite3.connect(path)
    con.executescript(
        "create table symbol(id integer primary key, name text unique, xml text, favorite integer);"
        "create table tag(id integer primary key, name text);"
        "create table tagmap(tag_id integer, symbol_id integer);"
    )
    marker = '<symbol type="marker" name="{}"><layer class="SvgMarker"/></symbol>'
    for k, (name, tag) in enumerate((("Deciduous-07", "Tree"), ("Evergreen-03", "Tree"), ("Shrub-02", "Shrub"),
                                     ("Deciduous-01", "Tree"), ("North arrow", "Icon")), 1):  # fmt: skip
        con.execute("insert into symbol values (?, ?, ?, 0)", (k, name, marker.format(name)))
        con.execute("insert or ignore into tag values (?, ?)", (hash(tag) % 1000, tag))
        con.execute("insert into tagmap values (?, ?)", (hash(tag) % 1000, k))
    con.execute("insert into symbol values (9, 'A fill', ?, 0)", ('<symbol type="fill" name="A fill"/>',))
    con.commit()
    con.close()
    return path


def test_the_offices_symbols_are_found_listed_and_chosen_by_kind(flat, tmp_path):  # noqa: F811
    """Fen 261222: "Our firm has a styles database ... Id love for the way trees and plants are made visibile to use
    these"; Deciduous-07, Evergreen-03 and Shrub-02 the defaults. The database is the office's, found in the office
    library's folder; the plant symbols in it are those tagged Tree, Shrub or Plant; a species is drawn with its
    own choice, else its kind's default; with no database, or for a kind with no default, as before."""
    p = flat
    lib = tmp_path / "Office library"
    (lib / "Styles").mkdir(parents=True)
    plansymbols.forget()
    assert plansymbols.database(lib) is None and plansymbols.names(lib) == [] and plansymbols.choices(lib) == []
    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    assert plansymbols.symbol_for(p, oak, lib) == ""  # (no database: Ridge's own plan symbol)
    _style_db(lib / "Styles" / "Office styles.db")
    (lib / "notes.db").write_bytes(b"not a database")
    plansymbols.forget()
    assert plansymbols.database(lib).name == "Office styles.db"
    assert plansymbols.names(lib) == ["Deciduous-01", "Deciduous-07", "Evergreen-03", "Shrub-02"]
    assert plansymbols.kind_of(p, oak) == "deciduous" and plansymbols.symbol_for(p, oak, lib) == "Deciduous-07"
    pine = plants.add_species(p, "Pine")
    plants.set_plant_type(p, pine, "Tree")
    for key in ("LeafOut", "LeafFall"):  # (an evergreen: no leaf dates)
        from ridge_core import plantlife

        plantlife.set_value(p, pine, key, plantlife.NO_DATE)
    assert plansymbols.symbol_for(p, pine, lib) == "Evergreen-03"
    bush = plants.add_species(p, "Bush")
    plants.set_plant_type(p, bush, "Shrub")
    fern = plants.add_species(p, "Fern")
    plants.set_plant_type(p, fern, "Forb")
    assert plansymbols.symbol_for(p, bush, lib) == "Shrub-02" and plansymbols.symbol_for(p, fern, lib) == ""
    plansymbols.set_own(p, oak, "Deciduous-01")
    assert plansymbols.symbol_for(p, oak, lib) == "Deciduous-01"
    plansymbols.set_own(p, oak, plansymbols.NONE)
    assert plansymbols.symbol_for(p, oak, lib) == ""
    plansymbols.set_own(p, oak, "Gone from the database")
    assert plansymbols.symbol_for(p, oak, lib) == "Deciduous-07"  # (its kind's default again)
    assert [v for v, _l in plansymbols.choices(lib)][:3] == ["", plansymbols.NONE, "Deciduous-01"]


def test_a_species_own_office_symbol_is_chosen_in_lib_plants(flat, tmp_path, monkeypatch):  # noqa: F811
    """0.105.27: the species' Office symbol pulldown in Lib › Plants: offered only when the office library holds a
    style database; its choices are the database's plant symbols; choosing one, or none, is kept on the species."""
    from test_grading import _session

    from ridge_core import plantlibrary

    p = flat
    lib = tmp_path / "Office library"
    lib.mkdir()
    monkeypatch.setenv(plantlibrary.ENV, str(lib))
    plansymbols.forget()
    s = _session(p)
    oak = plants.add_species(p, "Oak")
    plants.set_plant_type(p, oak, "Tree")
    assert "OfficeSymbol" not in [f.key for f, _v in s.plants.species_options(oak.GlobalId).fields]
    _style_db(lib / "Office styles.db")
    plansymbols.forget()
    got = {f.key: (f, v) for f, v in s.plants.species_options(oak.GlobalId).fields}
    field, value = got["OfficeSymbol"]
    assert value == "" and [c[0] for c in field.choices][:3] == ["", plansymbols.NONE, "Deciduous-01"]
    s.plants.set_species_option(oak.GlobalId, "OfficeSymbol", "Deciduous-01")
    assert plansymbols.symbol_for(p, oak, lib) == "Deciduous-01"
    assert (
        dict((f.key, v) for f, v in s.plants.species_options(oak.GlobalId).fields)["OfficeSymbol"] == "Deciduous-01"
    )
    s.plants.set_species_option(oak.GlobalId, "OfficeSymbol", plansymbols.NONE)
    assert plansymbols.symbol_for(p, oak, lib) == ""
    plansymbols.forget()
