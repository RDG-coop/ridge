"""0.105.42 (Fen 261223): Ridge's standard assemblies given to a project; a light building's shell is in
test_100_core.py."""

from test_hardscape import flat  # noqa: F401 (the fixture)


def test_a_project_is_given_ridges_standard_assemblies_once(flat):  # noqa: F811
    """Fen 261223: "Re assemblies library, can ridge have it come preloaded with standard assemblies, even if its
    not connected to an office folder?"; "just propose a starter set and starter materials for now, and we can
    refine". At its first Refresh a project gets the standard set (paving, walls, planting), with no office folder;
    once: one deleted since stays deleted, one the project already has by name is left as it is."""
    from test_grading import _session

    from ridge_core import assemblies, carbon, hardscape, panel

    p = flat
    s = _session(p)
    mine = assemblies.create(p, assemblies.HARDSCAPE, "Concrete walk", [("Concrete", 5.0)])  # (its own, by that name)
    assert len(assemblies.all_assemblies(p)) == 1
    s.core_refresh()
    names = {t.Name for t in assemblies.all_assemblies(p)}
    assert names == set(assemblies.STARTER) and len(names) > 25
    assert assemblies.layers(p, mine) == [("Concrete", 5.0)]  # (the project's own kept)
    for use in (assemblies.HARDSCAPE, assemblies.WALL, assemblies.PLANTING):
        assert len(assemblies.all_assemblies(p, use)) >= 4, use
    # every material of the set is one Ridge knows: its look, and whether its carbon is counted
    for _use, layers in assemblies.STARTER.values():
        for material, inches in layers:
            assert material in hardscape.MATERIALS and material in carbon.SOURCE_ROW and inches > 0, material
    # offered where an assembly is chosen
    walls = dict(panel.assembly_field(p, assemblies.WALL).choices)
    assert "Dry-laid stone wall" in walls.values() and "Concrete walk" not in walls.values()
    # once: one deleted stays deleted
    assemblies.remove(p, assemblies.find(p, "Timber wall"))
    s.core_refresh()
    assert assemblies.find(p, "Timber wall") is None and assemblies.ensure_standard(p) == 0
