def test_the_filter_row_over_every_list():
    """Fen 261210: over every list, a type pulldown (the types in the list) and a search."""
    from ridge_core import panel
    from ridge_core.panel import Item

    rows = [Item("1", "Pickleball pad", None, "2 s", "Area", tag="A1"), Item("2", "Main path", None, "", "Linear",
            tag="L1"), Item("3", "Path edge", None, "", "Linear", tag="L2")]  # fmt: skip
    assert panel.filter_kinds(rows) == [("", "All types"), ("Area", "Area"), ("Linear", "Alignment")]
    assert [r.id for r in rows if panel.matches(r, "Linear")] == ["2", "3"]
    assert [r.id for r in rows if panel.matches(r, "", "path")] == ["2", "3"]
    assert [r.id for r in rows if panel.matches(r, "Linear", "edge")] == ["3"]
    assert [r.id for r in rows if panel.matches(r, "", "a1")] == ["1"]  # (its id too)
    assert panel.filter_kinds([]) == [("", "All types")]
